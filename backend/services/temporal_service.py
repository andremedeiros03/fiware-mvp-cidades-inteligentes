
"""Analises temporais dos dados sinteticos de mobilidade."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from statistics import mean

from backend.config import CRATE_TABLE
from backend.services.coverage_service import SCENARIOS, inventory, scenario_period_valid
from backend.services.history_service import (
    query_crate,
    get_segment_metadata,
)


LOCAL_TZ = timezone(timedelta(hours=-3))
STEP = timedelta(minutes=5)
MAX_PERIOD = timedelta(days=31)


def parse_period(start, end):

    def parse(value):
        dt = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if dt.tzinfo is None:
            raise ValueError("Informe o fuso horario.")

        dt = dt.astimezone(LOCAL_TZ)

        if dt.minute % 5 or dt.second or dt.microsecond:
            raise ValueError(
                "Use horarios alinhados a cinco minutos."
            )

        return dt

    start_dt = parse(start)
    end_dt = parse(end)

    if end_dt <= start_dt:
        raise ValueError("Periodo invalido.")

    if end_dt - start_dt > MAX_PERIOD:
        raise ValueError("Limite de 31 dias por consulta.")

    return start_dt, end_dt


def timestamp_ms(dt):
    return int(dt.timestamp() * 1000)


def select_sensors(corridor=None, scenario=None, neighborhood=None):

    if scenario in (None, "piloto-v1"):
        metadata = get_segment_metadata()
    else:
        path = SCENARIOS[scenario][1]
        metadata = {s["id"]: s for s in inventory(path)["segments"]}

    sensors = {
        f"urn:ngsi-ld:TrafficFlowObserved:{s['sensor_id']}": s
        for s in metadata.values()
        if (corridor is None or s["corridor"] == corridor)
        and (neighborhood is None or s.get("neighborhood") == neighborhood)
    }

    if not sensors:
        raise ValueError("Corredor invalido ou sem sensores.")

    return sensors


def bucket_key(dt, mode):

    if mode == "hourly":
        return dt.strftime("%H:00")

    if mode == "daily":
        return dt.date().isoformat()

    if mode == "weekday_weekend":
        return (
            "weekday"
            if dt.weekday() < 5
            else "weekend"
        )

    raise ValueError("Modo de analise invalido.")


def load_observations(start, end, sensors, provider="simulador-sprint1"):

    ids = list(sensors)
    placeholders = ", ".join("?" for _ in ids)

    sql = f"""
        SELECT
            entity_id,
            dateobserved,
            averagevehiclespeed,
            occupancy,
            intensity,
            congested
        FROM {CRATE_TABLE}
        WHERE entity_id IN ({placeholders})
          AND dataprovider = ?
          AND dateobserved >= ?
          AND dateobserved < ?
        ORDER BY dateobserved, entity_id
        LIMIT {len(ids) * 288 + 1}
    """

    cursor = start
    seen = set()
    observations = []

    # Consultas em blocos de ate 24 horas.
    while cursor < end:

        chunk_end = min(
            cursor + timedelta(days=1),
            end
        )

        rows = query_crate(
            sql,
            [
                *ids,
                provider,
                timestamp_ms(cursor),
                timestamp_ms(chunk_end),
            ]
        )

        expected_chunk = (
            int((chunk_end - cursor) / STEP)
            * len(ids)
        )

        if len(rows) > expected_chunk:
            raise RuntimeError(
                "Quantidade inesperada de observacoes."
            )

        for row in rows:

            ts = row["dateobserved"]

            key = (row["entity_id"], ts)

            if key in seen:
                raise RuntimeError(
                    "Observacao duplicada no historico."
                )

            if ts % 300000 != 0:
                raise RuntimeError(
                    "Timestamp fora da grade de cinco minutos."
                )

            if not (
                timestamp_ms(cursor)
                <= ts
                < timestamp_ms(chunk_end)
            ):
                raise RuntimeError(
                    "Timestamp fora do intervalo."
                )

            seen.add(key)
            observations.append(row)

        cursor = chunk_end

    return observations


def average(values):

    valid = [
        value for value in values
        if value is not None
    ]

    return round(mean(valid), 3) if valid else None


def coverage(observed, expected):

    return {
        "total_observations": observed,
        "expected_observations": expected,
        "missing_observations": expected - observed,
        "coverage_pct": (
            round(observed / expected * 100, 4)
            if expected else None
        ),
        "coverage_complete": (
            observed == expected
            if expected else None
        ),
    }


def summarize(records, expected):

    known_congestion = [
        r for r in records
        if isinstance(r["congested"], bool)
    ]

    congested = sum(
        r["congested"] is True
        for r in known_congestion
    )

    valid_samples = len(known_congestion)

    return {
        **coverage(len(records), expected),

        "total_sensors": len({
            r["entity_id"] for r in records
        }),

        "avg_speed_kph": average([
            r["averagevehiclespeed"]
            for r in records
        ]),

        "avg_occupancy_pct": average([
            r["occupancy"] * 100
            for r in records
            if r["occupancy"] is not None
        ]),

        "avg_intensity": average([
            r["intensity"]
            for r in records
        ]),

        "congested_observations": congested,

        "valid_congestion_samples": valid_samples,

        "congestion_pct": (
            round(
                congested / valid_samples * 100,
                2
            )
            if valid_samples else None
        ),
    }


def analyze_temporal(start, end, mode, corridor=None, *, scenario=None, neighborhood=None):

    start_dt, end_dt = parse_period(start, end)

    if scenario is not None and not scenario_period_valid(scenario, start_dt, end_dt):
        raise ValueError("Período fora da validade do cenário.")

    if scenario is None and neighborhood is None:
        sensors = select_sensors(corridor)
        records = load_observations(start_dt, end_dt, sensors)
    else:
        sensors = select_sensors(corridor, scenario, neighborhood)
        records = load_observations(start_dt, end_dt, sensors, SCENARIOS[scenario or "piloto-v1"][2])


    groups = defaultdict(list)
    expected = defaultdict(int)

    # Calcula a cobertura esperada independentemente
    # dos registros efetivamente encontrados.
    cursor = start_dt

    while cursor < end_dt:

        key = bucket_key(cursor, mode)

        expected[key] += len(sensors)

        cursor += STEP

    for record in records:

        dt = datetime.fromtimestamp(
            record["dateobserved"] / 1000,
            tz=LOCAL_TZ
        )

        key = bucket_key(dt, mode)

        groups[key].append(record)

    keys = sorted(expected)

    if mode == "weekday_weekend":
        keys = ["weekday", "weekend"]

    buckets = []

    for key in keys:

        buckets.append({
            "period": key,
            **summarize(
                groups[key],
                expected[key]
            ),
        })

    return {
        "source": "CrateDB",
        "synthetic_data": True,
        "analysis_type": mode,
        "timezone": "UTC-03:00",
        "start": start_dt.isoformat(),
        "end_exclusive": end_dt.isoformat(),
        "corridor": corridor,
        "scenario": scenario or "piloto-v1",
        "neighborhood": neighborhood,
        "expected_sensors": len(sensors),

        **summarize(
            records,
            sum(expected.values())
        ),

        "aggregation_method": (
            "Media aritmetica das observacoes validas. "
            "Congestionamento calculado sobre registros "
            "com atributo booleano valido."
        ),

        "coverage_note": (
            "Cobertura calculada para a grade esperada "
            "de cinco minutos dos sensores selecionados. "
            "Dados sinteticos, nao previsao de trafego real."
        ),

        "buckets": buckets,
    }


def analyze_hourly_traffic(start, end, corridor=None, **filters):

    return analyze_temporal(
        start,
        end,
        "hourly",
        corridor,
        **filters,
    )


def analyze_daily_traffic(start, end, corridor=None, **filters):

    return analyze_temporal(
        start,
        end,
        "daily",
        corridor,
        **filters,
    )


def compare_weekday_weekend(start, end, corridor=None, **filters):

    return analyze_temporal(
        start,
        end,
        "weekday_weekend",
        corridor,
        **filters,
    )


def find_best_travel_period(start, end, corridor=None, **filters):

    start_dt, end_dt = parse_period(start, end)

    # Compara horas representadas por dias completos.
    if any([
        start_dt.hour,
        start_dt.minute,
        end_dt.hour,
        end_dt.minute,
    ]):
        raise ValueError(
            "Informe limites de dias completos."
        )

    result = analyze_hourly_traffic(
        start,
        end,
        corridor,
        **filters,
    )

    eligible = [
        b for b in result["buckets"]
        if b["coverage_complete"]
        and b["valid_congestion_samples"] > 0
        and b["valid_congestion_samples"]
        == b["expected_observations"]
    ]

    def rate(bucket):
        return Fraction(
            bucket["congested_observations"],
            bucket["valid_congestion_samples"]
        )

    best_rate = (
        min(map(rate, eligible))
        if eligible else None
    )

    worst_rate = (
        max(map(rate, eligible))
        if eligible else None
    )

    result["analysis_type"] = "best_travel_period"

    result["best_hours"] = [
        b["period"]
        for b in eligible
        if rate(b) == best_rate
    ]

    result["worst_hours"] = [
        b["period"]
        for b in eligible
        if rate(b) == worst_rate
    ]

    result["excluded_hours"] = [
        b["period"]
        for b in result["buckets"]
        if b not in eligible
    ]

    result["ranking_criterion"] = (
        "Menor proporcao de observacoes congestionadas "
        "entre horas com cobertura completa. "
        "Todos os empates sao preservados."
    )

    return result
