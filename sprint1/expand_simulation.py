"""Publish and validate the independent seven-day Zona Sul scenario."""
import argparse
from collections import Counter
from datetime import datetime, timedelta
from itertools import islice
import json
import math
import os
import subprocess
from threading import Event
import time

import paho.mqtt.client as mqtt
import requests

from backend.services.coverage_service import SCENARIOS
from sprint1.common import API_KEY, CRATE, ORION, TENANT, load_inventory, observation_id, request
from sprint1.simulate import scenario

VERSION = "zona-sul-v1"
_, INVENTORY_PATH, PROVIDER, START, _ = SCENARIOS[VERSION]
START_TIME = datetime.fromisoformat(f"{START}T00:00:00-03:00")
SMOKE_START = datetime.fromisoformat("2026-12-08T01:00:00-03:00")
STEPS = 7 * 288
STEP = timedelta(minutes=5)
BACKOFF_SECONDS = (0, 1, 2, 4, 8, 15, 20)


def milliseconds(dt):
    return int(dt.timestamp() * 1000)


def observation_keys(rows):
    counts = observed_counts(rows)
    if any(count > 1 for count in counts.values()):
        raise RuntimeError("Observação duplicada no cenário expandido.")
    return set(counts)


def observed_counts(rows):
    return Counter((sensor.removeprefix("urn:ngsi-ld:TrafficFlowObserved:"), int(timestamp))
                   for sensor, timestamp in rows)


def persistence(start, end, *, with_counts=False):
    _, response = request("POST", f"{CRATE}/_sql", {
        "stmt": """SELECT entity_id, dateobserved FROM mttransito.ettrafficflowobserved
                   WHERE dataprovider = ? AND dateobserved >= ? AND dateobserved < ? LIMIT 30000""",
        "args": [PROVIDER, milliseconds(start), milliseconds(end)],
    })
    sql = f"""SELECT entityid, (extract(epoch from dateobserved::timestamptz)*1000)::bigint
              FROM transito.trafficflowobserved WHERE dataprovider = '{PROVIDER}'
              AND dateobserved::timestamptz >= '{start.isoformat()}'
              AND dateobserved::timestamptz < '{end.isoformat()}'"""
    result = subprocess.run(["docker", "exec", "postgres-db", "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
                             "-U", os.getenv("POSTGRES_USER", "draco_user"),
                             "-d", os.getenv("POSTGRES_DB", "fiware_data"), "-c", sql],
                            check=True, capture_output=True, text=True, timeout=45)
    convert = observed_counts if with_counts else observation_keys
    return convert(response["rows"]), convert(line.split("|") for line in result.stdout.splitlines())


def observation_idempotency_key(key):
    sensor, timestamp = key
    return f"{VERSION}/{sensor}/{timestamp}"


def read_persistence(start, end, expected, retry_incomplete):
    for delay in BACKOFF_SECONDS:
        if delay:
            time.sleep(delay)
        try:
            databases = persistence(start, end, with_counts=True)
        except (OSError, subprocess.SubprocessError, RuntimeError):
            # Retry reads only. A missing response is never permission to send.
            if delay == BACKOFF_SECONDS[-1]:
                raise
            continue
        if not retry_incomplete or any(set(counts) - expected or any(n > 1 for n in counts.values()) for counts in databases):
            return databases
        if all(set(counts) == expected for counts in databases):
            return databases
    return databases


def integrity(expected, counts):
    return {
        "persisted": sum(counts.values()), "distinct_keys": len(counts),
        "duplicates": sum(n - 1 for n in counts.values()),
        "missing_keys": sorted(map(observation_idempotency_key, expected - counts.keys())),
        "unexpected_keys": sorted(map(observation_idempotency_key, counts.keys() - expected)),
        "coverage_pct": round(100 * len(expected & counts.keys()) / len(expected), 6),
    }


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def connect():
    username, password = os.getenv("MQTT_USERNAME"), os.getenv("MQTT_PASSWORD")
    if not username or not password:
        raise RuntimeError("Variáveis MQTT_USERNAME e MQTT_PASSWORD ausentes.")
    accepted = Event()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    client.username_pw_set(username, password)

    def on_connect(_client, _userdata, _flags, reason, _properties):
        if not reason.is_failure:
            accepted.set()

    client.on_connect = on_connect
    client.connect(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883")))
    client.loop_start()
    if not accepted.wait(10):
        client.disconnect()
        client.loop_stop()
        raise RuntimeError("Sem confirmação de autenticação MQTT.")
    return client


def reserve_steps(batch):
    """Reserve timestamps before sending, even if neither database has caught up."""
    journal = INVENTORY_PATH.parent / "publication-journal"
    journal.mkdir(exist_ok=True)
    for timestamp, _ in batch:
        marker = journal / f"{milliseconds(timestamp)}.attempted"
        if marker.exists():
            raise RuntimeError("Intervalo já tentado. Aguarde a validação dos dois bancos sem republicação.")
    for timestamp, _ in batch:
        marker = journal / f"{milliseconds(timestamp)}.attempted"
        try:
            with marker.open("x", encoding="utf-8") as file:
                file.write(VERSION)
        except FileExistsError as error:
            raise RuntimeError("Outro simulador já reservou este intervalo.") from error


def unpublished_steps(batch, existing):
    journal = INVENTORY_PATH.parent / "publication-journal"
    existing_times = {timestamp for _, timestamp in existing}
    return [(dt, readings) for dt, readings in batch if milliseconds(dt) not in existing_times
            and not (journal / f"{milliseconds(dt)}.attempted").exists()]


def publish_batch(client, pending, spacing, window):
    for dt, readings in pending:
        # Reserve only the step about to be attempted so an interruption does
        # not make subsequent steps in the same batch ineligible.
        reserve_steps([(dt, readings)])
        for offset in range(0, len(readings), window):
            outgoing = [client.publish(f"/json/{API_KEY}/{s['sensor_id']}/attrs", json.dumps(payload), qos=1)
                        for s, payload in readings[offset:offset + window]]
            for message in outgoing:
                message.wait_for_publish(20)
                if not message.is_published():
                    raise RuntimeError("Publicação MQTT sem confirmação. Passo preservado para diagnóstico.")
            if spacing:
                time.sleep(spacing)


def summarize_scope(expected, counts, segments):
    expected_per_sensor = Counter(sensor for sensor, _ in expected)
    present_per_sensor = Counter(sensor for sensor, _ in expected & counts.keys())
    corridors = {}
    sensors = {}
    for segment in segments:
        sensor, corridor = segment["sensor_id"], segment["corridor"]
        want, have = expected_per_sensor[sensor], present_per_sensor[sensor]
        sensors[sensor] = {"corridor": corridor, "expected": want, "persisted": have,
                           "coverage_pct": round(100 * have / want, 6)}
        a = corridors.setdefault(corridor, {"expected": 0, "persisted": 0})
        a["expected"] += want
        a["persisted"] += have
    for a in corridors.values():
        a["coverage_pct"] = round(100 * a["persisted"] / a["expected"], 6)
    return {"by_sensor": sensors, "by_corridor": corridors}


def run(smoke, batch_steps, spacing, window, verify_only, until_step=None):
    begun = time.monotonic()
    segments = load_inventory(INVENTORY_PATH.parent)["segments"]
    if not all(s["sensor_id"].startswith("s4-sensor-") for s in segments):
        raise RuntimeError("Inventário fora do namespace do cenário expandido.")
    full_count = 2 if smoke else STEPS
    count = until_step or full_count
    smoke_receipt = INVENTORY_PATH.parent / "smoke-verified.json"
    if not smoke and not verify_only and not smoke_receipt.is_file():
        raise RuntimeError("A simulação completa exige um teste reduzido validado primeiro.")
    timeline = scenario(segments, SMOKE_START if smoke else START_TIME, count, 42)
    client = None
    all_expected = set()
    datasets = {"cratedb": Counter(), "postgresql": Counter()}
    consecutive_degraded = 0
    mode = "smoke" if smoke else "official"
    try:
        while batch := list(islice(timeline, batch_steps)):
            start, end = batch[0][0], batch[-1][0] + STEP
            expected = {(s["sensor_id"], milliseconds(dt)) for dt, readings in batch for s, _ in readings}
            databases = read_persistence(start, end, expected, False)
            anomalies = any(set(data) - expected or any(n > 1 for n in data.values()) for data in databases)
            pending = [] if verify_only or anomalies else unpublished_steps(batch, set(databases[0]) | set(databases[1]))
            if pending:
                if client is None:
                    client = connect()
                publish_batch(client, pending, spacing, window)
                databases = read_persistence(start, end, expected, True)

            all_expected.update(expected)
            by_db = {}
            for (name, accumulated), actual in zip(datasets.items(), databases, strict=True):
                accumulated.update(actual)
                by_db[name] = integrity(expected, actual)
            if not verify_only:
                checkpoint = {"scenario": VERSION, "start": start.isoformat(), "end_exclusive": end.isoformat(),
                              "expected": len(expected), "new_steps": len(pending), "databases": by_db}
                save_json(INVENTORY_PATH.parent / "checkpoints" / mode / f"{milliseconds(start)}-{milliseconds(end)}.json", checkpoint)
            if not verify_only or pending:
                print(f"{end.isoformat()} · esperado {len(all_expected)}/{count * len(segments)} · "
                      f"CrateDB {len(datasets['cratedb'])} · PostgreSQL {len(datasets['postgresql'])}", flush=True)
            unsafe = any(value["duplicates"] or value["unexpected_keys"] for value in by_db.values())
            missing = max(len(value["missing_keys"]) for value in by_db.values())
            if pending:
                consecutive_degraded = consecutive_degraded + 1 if missing else 0
            if not verify_only and (unsafe or (pending and (missing > max(2, len(expected) * 0.02) or consecutive_degraded >= 3))):
                raise RuntimeError("Integridade fora do limite operacional. Consulte o último checkpoint antes de retomar.")
    finally:
        if client is not None:
            client.disconnect()
            client.loop_stop()
    report = {
        "scenario": VERSION, "synthetic_data": True, "steps_audited": count,
        "expected": len(all_expected), "sensors": len(segments),
        "duration_s": round(time.monotonic() - begun, 2),
        "complete": count == full_count and all(set(data) == all_expected and sum(data.values()) == len(all_expected)
                                                for data in datasets.values()),
        "databases": {name: {**integrity(all_expected, data), **summarize_scope(all_expected, data, segments)}
                      for name, data in datasets.items()},
    }
    if not verify_only:
        if count == full_count:
            # Read the complete window again; a delayed asynchronous delivery
            # can close an earlier gap while unrelated steps are publishing.
            _, report = run(smoke, batch_steps, spacing, window, True, count)
            report["duration_s"] = round(time.monotonic() - begun, 2)
        save_json(INVENTORY_PATH.parent / f"{mode}-integrity.json", report)
    return segments, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--until-step", type=int, help="Limita o prefixo auditado ou publicado para ensaio reduzido.")
    parser.add_argument("--batch-steps", type=int, default=48)
    parser.add_argument("--spacing", type=float, default=0.1, help="Intervalo entre grupos de publicações e entre passos.")
    parser.add_argument("--window", type=int, default=2, help="Quantidade de publicações entre pausas.")
    args = parser.parse_args()
    if not 1 <= args.batch_steps <= 288 or args.window < 1 or not math.isfinite(args.spacing) or args.spacing < 0:
        parser.error("Lote deve ter de 1 a 288 passos e intervalo deve ser não negativo.")
    if args.until_step is not None and not 1 <= args.until_step <= (2 if args.smoke else STEPS):
        parser.error("Quantidade inválida de passos para o cenário.")
    segments, report = run(args.smoke, args.batch_steps, args.spacing, args.window, args.verify_only, args.until_step)
    if args.verify_only:
        print(json.dumps(report, ensure_ascii=False))
        return
    if not report["complete"]:
        print("Relatório de integridade salvo. Cobertura integral ainda não validada.", flush=True)
        return
    expected_timestamp = (SMOKE_START if args.smoke else START_TIME) + (2 if args.smoke else STEPS) * STEP - STEP
    for segment in segments:
        response = requests.get(f"{ORION}/ngsi-ld/v1/entities/{observation_id(segment)}",
                                headers={"NGSILD-Tenant": TENANT}, timeout=10)
        response.raise_for_status()
        entity = response.json()
        observed = entity["https://smartdatamodels.org/dateObserved"]["value"]
        provider = entity["https://smartdatamodels.org/dataProvider"]["value"]
        if datetime.fromisoformat(observed.replace("Z", "+00:00")) != expected_timestamp or provider != PROVIDER:
            raise RuntimeError("Snapshot do Orion não corresponde à última observação publicada.")
    receipt = {"scenario": VERSION, "sensors": len(segments), "observations_per_database": report["expected"],
               "orion_latest": expected_timestamp.isoformat(), "duration_s": report["duration_s"]}
    name = "smoke-verified.json" if args.smoke else "scenario-verified.json"
    save_json(INVENTORY_PATH.parent / name, receipt)
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
