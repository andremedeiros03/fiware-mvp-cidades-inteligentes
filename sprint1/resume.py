
import argparse
import json
import os
import time
import math

from datetime import datetime, timedelta, timezone

from sprint1.common import (
    load_inventory,
    observation_id,
    request,
    CRATE,
    API_KEY,
)

from sprint1.simulate import scenario


LOCAL_TZ = timezone(timedelta(hours=-3))
EXPECTED_STEPS = 288


def timestamp_ms(value):
    dt = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    return int(dt.timestamp() * 1000)


def get_existing_timestamps(segment, start_ms, expected):

    entity_id = observation_id(segment)

    sql = """
        SELECT dateobserved, time_index, dataprovider
        FROM mttransito.ettrafficflowobserved
        WHERE entity_id = ?
          AND (dateobserved >= ? OR time_index >= ?)
        ORDER BY dateobserved
    """

    _, result = request(
        "POST",
        f"{CRATE}/_sql",
        {
            "stmt": sql,
            "args": [entity_id, start_ms, start_ms],
        }
    )

    timestamps = set()

    for observed, indexed, provider in result["rows"]:

        if provider != "simulador-sprint1":
            raise RuntimeError(
                f"Provedor inesperado: {entity_id}"
            )

        if observed != indexed:
            raise RuntimeError(
                f"Timestamps inconsistentes: {entity_id}"
            )

        if observed not in expected:
            raise RuntimeError(
                f"Registro fora do periodo: {entity_id}"
            )

        if observed in timestamps:
            raise RuntimeError(
                f"Registro duplicado: {entity_id}"
            )

        timestamps.add(observed)

    return timestamps


def build_recovery_plan(start, seed):

    inventory = load_inventory()
    segments = inventory["segments"]

    expected = {
        int(
            (start + timedelta(minutes=5 * i))
            .timestamp() * 1000
        )
        for i in range(EXPECTED_STEPS)
    }

    start_ms = int(start.timestamp() * 1000)

    existing = {}
    report = []

    for segment in segments:

        sensor_id = segment["sensor_id"]

        timestamps = get_existing_timestamps(
            segment, start_ms, expected
        )

        missing = expected - timestamps

        # Evita republicar observacoes antigas sobre
        # estados mais recentes do mesmo sensor.
        if timestamps and missing:
            if min(missing) < max(timestamps):
                raise RuntimeError(
                    f"Lacuna interna detectada: {sensor_id}"
                )

        existing[sensor_id] = timestamps

        report.append({
            "sensor": sensor_id,
            "existing": len(timestamps),
            "missing": len(missing),
        })

    pending = []

    # Reproduz integralmente o estado aleatorio original.
    # Somente as publicacoes ausentes entram na fila.
    for t, readings in scenario(
        segments, start, EXPECTED_STEPS, seed
    ):

        for segment, payload in readings:

            sensor_id = segment["sensor_id"]

            ts = timestamp_ms(
                payload["TimeInstant"]
            )

            if ts not in existing[sensor_id]:

                pending.append(
                    (segment, payload)
                )

    summary = {
        "start": start.isoformat(),
        "seed": seed,
        "sensors": len(segments),
        "expected": len(segments) * EXPECTED_STEPS,
        "existing": sum(
            len(v) for v in existing.values()
        ),
        "pending": len(pending),
        "details": report,
    }

    return pending, summary


def validate_orion_snapshot(pending):

    from backend.services.orion_service import (
        get_current_traffic,
    )

    traffic = get_current_traffic()

    if not traffic["ok"]:
        raise RuntimeError(
            "Nao foi possivel consultar todos os sensores."
        )

    current = {
        item["segment_id"]: timestamp_ms(
            item["observed_at"]
        )
        for item in traffic["observations"]
    }

    first_pending = {}

    for segment, payload in pending:

        segment_id = segment["id"]

        first_pending.setdefault(
            segment_id,
            timestamp_ms(payload["TimeInstant"])
        )

    for segment_id, ts in first_pending.items():

        if segment_id not in current:
            raise RuntimeError(
                f"Segmento ausente no Orion: {segment_id}"
            )

        if current[segment_id] > ts:
            raise RuntimeError(
                f"Orion possui estado mais recente: "
                f"{segment_id}"
            )


def publish_pending(pending, spacing):

    import paho.mqtt.client as mqtt

    if not pending:
        print("Nenhuma publicacao pendente.")
        return

    validate_orion_snapshot(pending)

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2
    )

    client.connect(
        os.getenv("MQTT_HOST", "localhost"),
        int(os.getenv("MQTT_PORT", "1883"))
    )

    client.loop_start()

    count = 0

    try:

        for segment, payload in pending:

            topic = (
                f"/json/{API_KEY}/"
                f"{segment['sensor_id']}/attrs"
            )

            result = client.publish(
                topic,
                json.dumps(payload),
                qos=1
            )

            result.wait_for_publish(timeout=20)

            if not result.is_published():
                raise RuntimeError(
                    "MQTT nao confirmou publicacao."
                )

            count += 1

            if (
                count == 1
                or count % 180 == 0
                or count == len(pending)
            ):
                print(
                    payload["TimeInstant"],
                    f"{count}/{len(pending)} confirmadas",
                    flush=True
                )

            time.sleep(spacing)

    finally:

        client.disconnect()
        client.loop_stop()

    print(
        f"{count} publicacoes recuperadas. "
        "Execute a validacao da persistencia."
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--inicio", required=True
    )

    parser.add_argument(
        "--semente", type=int, required=True
    )

    parser.add_argument(
        "--spacing", type=float, default=0.5
    )

    parser.add_argument(
        "--apply", action="store_true"
    )

    args = parser.parse_args()

    start = datetime.fromisoformat(args.inicio)

    if start.tzinfo is None:
        parser.error("Informe o fuso horario.")

    start = start.astimezone(LOCAL_TZ)

    if any([
        start.hour,
        start.minute,
        start.second,
        start.microsecond
    ]):
        parser.error("Informe o inicio do dia.")

    if (
        not math.isfinite(args.spacing)
        or args.spacing < 0
    ):
        parser.error("Spacing invalido.")

    pending, summary = build_recovery_plan(
        start, args.semente
    )

    print(json.dumps(summary, indent=2))

    if not args.apply:
        print("DRY RUN: nenhuma publicacao realizada.")
        return

    publish_pending(pending, args.spacing)


if __name__ == "__main__":
    main()
