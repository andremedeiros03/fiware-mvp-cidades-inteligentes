
import argparse
import json
from datetime import datetime, timezone

import requests

from backend.config import (
    CRATE_SQL_URL,
    CRATE_TABLE,
    REQUEST_TIMEOUT,
    SEGMENTS_PATH,
    ACTIVE_SEGMENTS_PATH,
)
from backend.services.coverage_service import SCENARIOS, inventory


def query_crate(sql, args=None):
    """Executa uma consulta parametrizada no CrateDB."""

    response = requests.post(
        CRATE_SQL_URL,
        json={
            "stmt": sql,
            "args": args or []
        },
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()
    data = response.json()

    return [
        dict(zip(data["cols"], row))
        for row in data["rows"]
    ]


def get_latest_complete_snapshot():
    """Lê somente um instante completo do provedor e inventário ativos."""
    active = inventory(ACTIVE_SEGMENTS_PATH)
    provider = SCENARIOS[active.get("version", "piloto-v1")][2]
    segments = {
        f"urn:ngsi-ld:TrafficFlowObserved:{segment['sensor_id']}": segment
        for segment in active["segments"]
    }
    count = len(segments)
    if not count or count != len(active["segments"]):
        raise RuntimeError("Inventário ativo vazio ou com sensores duplicados.")
    placeholders = ", ".join("?" for _ in segments)
    rows = query_crate(f"""
        WITH eligible AS (
            SELECT entity_id, dateobserved, time_index, averagevehiclespeed, occupancy, intensity, congested
            FROM {CRATE_TABLE}
            WHERE dataprovider = ? AND entity_id IN ({placeholders}) AND dateobserved IS NOT NULL
        ), latest AS (
            SELECT dateobserved FROM eligible
            GROUP BY dateobserved
            HAVING COUNT(*) = ? AND COUNT(DISTINCT entity_id) = ?
                AND COUNT(CASE WHEN time_index = dateobserved AND averagevehiclespeed >= 0
                    AND occupancy BETWEEN 0 AND 1 AND intensity >= 0 AND congested IS NOT NULL
                    THEN 1 END) = ?
            ORDER BY dateobserved DESC LIMIT 1
        )
        SELECT entity_id, dateobserved, averagevehiclespeed, occupancy, intensity, congested
        FROM eligible WHERE dateobserved IN (SELECT dateobserved FROM latest)
    """, [provider, *segments, count, count, count])
    if not rows:
        raise RuntimeError("Nenhum snapshot histórico completo do inventário ativo.")
    timestamps = {row["dateobserved"] for row in rows}
    if len(rows) != count or {row["entity_id"] for row in rows} != set(segments) or len(timestamps) != 1:
        raise RuntimeError("Snapshot histórico incompleto, duplicado ou dessincronizado.")
    stamp = datetime.fromtimestamp(timestamps.pop() / 1000, timezone.utc).isoformat(timespec="milliseconds")
    observations = []
    for row in rows:
        segment = segments[row["entity_id"]]
        observations.append({
            "corridor": segment["corridor"], "road_name": segment["name"],
            "reference_speed_kph": segment["reference_speed_kph"],
            "speed_kph": row["averagevehiclespeed"], "occupancy": row["occupancy"],
            "intensity": row["intensity"], "congested": row["congested"], "observed_at": stamp,
        })
    return {"source": "CrateDB", "expected_sensors": count, "observations": observations,
            "observation_timestamps": [stamp], "ok": True, "errors": []}


def parse_timestamp(value):
    """Converte uma data ISO 8601 em timestamp de milissegundos."""

    dt = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if dt.tzinfo is None:
        raise ValueError("Informe o fuso horario da data.")

    return int(dt.timestamp() * 1000)


def get_segment_metadata():
    """Carrega o inventario geográfico da Sprint 1."""

    with SEGMENTS_PATH.open(encoding="utf-8") as file:
        data = json.load(file)

    return {
        f"urn:ngsi-ld:RoadSegment:{segment['id']}": segment
        for segment in data["segments"]
    }


def get_traffic_summary(start, end):
    """Retorna indicadores históricos por sensor e segmento."""

    start_ms = parse_timestamp(start)
    end_ms = parse_timestamp(end)

    if end_ms <= start_ms:
        raise ValueError("A data final deve ser posterior à inicial.")

    sql = f"""
        SELECT
            entity_id,
            refroadsegment,
            COUNT(*) AS total,
            COUNT(DISTINCT dateobserved) AS distinct_timestamps,
            AVG(averagevehiclespeed) AS avg_speed,
            MIN(averagevehiclespeed) AS min_speed,
            MAX(averagevehiclespeed) AS max_speed,
            AVG(occupancy) AS avg_occupancy,
            AVG(intensity) AS avg_intensity,
            COUNT(congested) AS valid_congestion_samples,
            SUM(
                CASE WHEN congested = true
                THEN 1 ELSE 0 END
            ) AS congested_samples
        FROM {CRATE_TABLE}
        WHERE entity_id LIKE ?
          AND dataprovider = ?
          AND dateobserved >= ?
          AND dateobserved < ?
        GROUP BY entity_id, refroadsegment
        ORDER BY entity_id
    """

    rows = query_crate(
        sql,
        [
            "%s1-sensor-%",
            "simulador-sprint1",
            start_ms,
            end_ms
        ]
    )

    metadata = get_segment_metadata()

    for row in rows:
        segment = metadata.get(row["refroadsegment"], {})

        row["corridor"] = segment.get("corridor")
        row["road_name"] = segment.get("name")
        row["reference_speed_kph"] = segment.get(
            "reference_speed_kph"
        )

        valid = row["valid_congestion_samples"]

        row["congestion_percentage"] = (
            round(row["congested_samples"] / valid * 100, 2)
            if valid else None
        )

        for field in [
            "avg_speed",
            "min_speed",
            "max_speed",
            "avg_occupancy",
            "avg_intensity"
        ]:
            if row[field] is not None:
                row[field] = round(row[field], 3)

    return {
        "source": "CrateDB",
        "synthetic_data": True,
        "start": start,
        "end_exclusive": end,
        "total_sensors": len({
            row["entity_id"] for row in rows
        }),
        "total_observations": sum(
            row["total"] for row in rows
        ),
        "sensors": rows
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("--inicio", required=True)
    parser.add_argument("--fim", required=True)

    args = parser.parse_args()

    result = get_traffic_summary(
        args.inicio,
        args.fim
    )

    print(json.dumps(result, indent=2, ensure_ascii=True))
