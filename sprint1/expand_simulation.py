"""Publish and validate the independent seven-day Zona Sul scenario."""
import argparse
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


def milliseconds(dt):
    return int(dt.timestamp() * 1000)


def observation_keys(rows):
    keys = set()
    for sensor, timestamp in rows:
        key = (sensor.removeprefix("urn:ngsi-ld:TrafficFlowObserved:"), int(timestamp))
        if key in keys:
            raise RuntimeError("Observação duplicada no cenário expandido.")
        keys.add(key)
    return keys


def persistence(start, end):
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
    return observation_keys(response["rows"]), observation_keys(line.split("|") for line in result.stdout.splitlines())


def require_match(start, end, expected=None, attempts=10):
    for attempt in range(attempts):
        crate, postgres = persistence(start, end)
        if crate == postgres and (expected is None or crate == expected):
            return crate
        if attempt + 1 < attempts:
            time.sleep(5)
    raise RuntimeError(f"Persistência divergente. CrateDB={len(crate)} PostgreSQL={len(postgres)} "
                       f"esperado={len(expected) if expected is not None else 'indefinido'}.")


def connect():
    username, password = os.getenv("MQTT_USERNAME"), os.getenv("MQTT_PASSWORD")
    if not username or not password:
        raise RuntimeError("Variáveis MQTT_USERNAME e MQTT_PASSWORD ausentes.")
    accepted = Event()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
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


def run(smoke, batch_steps, spacing, window, verify_only):
    segments = load_inventory(INVENTORY_PATH.parent)["segments"]
    if not all(s["sensor_id"].startswith("s4-sensor-") for s in segments):
        raise RuntimeError("Inventário fora do namespace do cenário expandido.")
    count = 2 if smoke else STEPS
    smoke_receipt = INVENTORY_PATH.parent / "smoke-verified.json"
    if not smoke and not verify_only and not smoke_receipt.is_file():
        raise RuntimeError("A simulação completa exige um teste reduzido validado primeiro.")
    timeline = scenario(segments, SMOKE_START if smoke else START_TIME, count, 42)
    client = None
    total = 0
    try:
        while batch := list(islice(timeline, batch_steps)):
            start, end = batch[0][0], batch[-1][0] + STEP
            expected = {(s["sensor_id"], milliseconds(dt)) for dt, readings in batch for s, _ in readings}
            existing = require_match(start, end, expected if verify_only else None)
            if not existing <= expected:
                raise RuntimeError("Persistência contém registros fora do inventário ou da grade.")
            if existing != expected:
                # Fully validated steps are safe to skip. A partial step could
                # still have messages in flight; replay would risk duplicates.
                pending = []
                for dt, readings in batch:
                    keys = {(s["sensor_id"], milliseconds(dt)) for s, _ in readings}
                    persisted = existing & keys
                    if persisted and persisted != keys:
                        raise RuntimeError("Passo parcialmente persistido. Nenhum reenvio foi efetuado.")
                    if not persisted:
                        pending.append((dt, readings))
                reserve_steps(pending)
                if client is None:
                    client = connect()
                for _, readings in pending:
                    outgoing = []
                    for s, payload in readings:
                        outgoing.append(client.publish(f"/json/{API_KEY}/{s['sensor_id']}/attrs",
                                                       json.dumps(payload), qos=1))
                        if spacing and len(outgoing) % window == 0:
                            time.sleep(spacing)
                    for message in outgoing:
                        message.wait_for_publish(20)
                        if not message.is_published():
                            raise RuntimeError("Publicação MQTT sem confirmação.")
                    if outgoing and spacing:
                        time.sleep(spacing)
                require_match(start, end, expected)
            total += len(expected)
            print(f"{end.isoformat()} · {total}/{count * len(segments)} em ambos os bancos", flush=True)
    finally:
        if client is not None:
            client.disconnect()
            client.loop_stop()
    return segments, total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--batch-steps", type=int, default=48)
    parser.add_argument("--spacing", type=float, default=0.1, help="Intervalo entre grupos de publicações e entre passos.")
    parser.add_argument("--window", type=int, default=2, help="Quantidade de publicações entre pausas.")
    args = parser.parse_args()
    if not 1 <= args.batch_steps <= 288 or args.window < 1 or not math.isfinite(args.spacing) or args.spacing < 0:
        parser.error("Lote deve ter de 1 a 288 passos e intervalo deve ser não negativo.")
    begun = time.monotonic()
    segments, total = run(args.smoke, args.batch_steps, args.spacing, args.window, args.verify_only)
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
    receipt = {"scenario": VERSION, "sensors": len(segments), "observations_per_database": total,
               "orion_latest": expected_timestamp.isoformat(), "duration_s": round(time.monotonic() - begun, 2)}
    name = "smoke-verified.json" if args.smoke else "scenario-verified.json"
    (INVENTORY_PATH.parent / name).write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
