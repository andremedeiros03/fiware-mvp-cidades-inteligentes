
import argparse
import json

from collections import defaultdict
from statistics import mean

from backend.services.history_service import (
    get_traffic_summary,
)

from backend.services.orion_service import (
    get_current_traffic,
)


CORRIDOR_NAMES = {
    "salgado-filho": "Avenida Senador Salgado Filho",
    "prudente": "Avenida Prudente de Morais",
    "nevaldo-rocha": "Avenida Nevaldo Rocha",
    "antonio-basilio": "Avenida Antônio Basílio",
    "romualdo-galvao": "Avenida Romualdo Galvão",
}


def safe_mean(values):
    """Calcula a média ignorando valores ausentes."""

    valid = [v for v in values if v is not None]

    return round(mean(valid), 3) if valid else None


def percentage(numerator, denominator):
    """Calcula um percentual com proteção contra divisão por zero."""

    if denominator == 0:
        return None

    return round(numerator / denominator * 100, 2)


def group_by_corridor(records):
    """Agrupa observações pelos corredores viários."""

    groups = defaultdict(list)

    for record in records:
        corridor = record.get("corridor") or "unknown"
        groups[corridor].append(record)

    return groups


def analyze_current_traffic(corridor_filter=None, neighborhood=None):
    """Analisa o último estado disponível no Orion-LD."""

    return summarize_snapshot(get_current_traffic(), corridor_filter, neighborhood)


def summarize_snapshot(traffic, corridor_filter=None, neighborhood=None):
    """Aplica os mesmos indicadores a observações de um snapshot."""
    selected = [obs for obs in traffic["observations"]
                if (corridor_filter is None or obs["corridor"] == corridor_filter)
                and (neighborhood is None or obs.get("neighborhood") == neighborhood)]

    groups = group_by_corridor(
        selected
    )

    corridors = []

    for corridor, observations in groups.items():

        speeds = [
            obs["speed_kph"]
            for obs in observations
        ]

        occupancies = [
            obs["occupancy"] * 100
            for obs in observations
            if obs["occupancy"] is not None
        ]

        speed_ratios = [
            obs["speed_kph"] /
            obs["reference_speed_kph"] * 100

            for obs in observations

            if obs["speed_kph"] is not None
            and obs["reference_speed_kph"] is not None
            and obs["reference_speed_kph"] > 0
        ]

        known_congestion = [
            obs for obs in observations
            if isinstance(obs["congested"], bool)
        ]

        congested = sum(
            obs["congested"] is True
            for obs in known_congestion
        )

        avg_ratio = safe_mean(speed_ratios)

        corridors.append({
            "corridor": corridor,
            "road_name": CORRIDOR_NAMES.get(
                corridor, observations[0].get("road_name") or corridor
            ),
            "total_sensors": len(observations),
            "avg_speed_kph": safe_mean(speeds),
            "avg_occupancy_pct": safe_mean(occupancies),
            "avg_intensity": safe_mean([obs.get("intensity") for obs in observations]),
            "reference_speed_pct": avg_ratio,
            "speed_reduction_pct": (
                round(100 - avg_ratio, 2)
                if avg_ratio is not None else None
            ),
            "congested_segments": congested,
            "known_congestion_samples": len(
                known_congestion
            ),
            "congestion_pct": percentage(
                congested,
                len(known_congestion)
            ),
        })

    corridors.sort(
        key=lambda item: (
            item["congestion_pct"]
            if item["congestion_pct"] is not None
            else -1
        ),
        reverse=True
    )

    return {
        "source": traffic.get("source", "Orion-LD"),
        "analysis_type": "current",
        "synthetic_data": True,
        "total_sensors": len(selected),
        "expected_sensors": traffic["expected_sensors"],
        "total_corridors": len(corridors),
        "avg_speed_kph": safe_mean([obs["speed_kph"] for obs in selected]),
        "avg_occupancy_pct": safe_mean([
            obs["occupancy"] * 100 for obs in selected
            if obs["occupancy"] is not None
        ]),
        "avg_intensity": safe_mean([obs.get("intensity") for obs in selected]),
        "congestion_pct": percentage(
            sum(c["congested_segments"] for c in corridors),
            sum(c["known_congestion_samples"] for c in corridors),
        ),
        "observation_timestamps": traffic[
            "observation_timestamps"
        ],
        "synchronized_snapshot": (
            len(traffic["observation_timestamps"]) == 1
            and all(
                obs["observed_at"] is not None
                for obs in traffic["observations"]
            )
        ),
        "ok": traffic["ok"],
        "errors": traffic["errors"],
        "corridors": corridors,
    }


def analyze_historical_traffic(start, end):
    """Analisa os indicadores históricos por corredor."""

    history = get_traffic_summary(start, end)

    groups = group_by_corridor(history["sensors"])

    corridors = []

    for corridor, sensors in groups.items():

        total = sum(
            sensor["total"]
            for sensor in sensors
        )

        congested_samples = sum(
            sensor["congested_samples"] or 0
            for sensor in sensors
        )

        valid_samples = sum(
            sensor["valid_congestion_samples"]
            for sensor in sensors
        )

        timestamps = sum(
            sensor["distinct_timestamps"]
            for sensor in sensors
        )

        speed_ratios = [
            sensor["avg_speed"] /
            sensor["reference_speed_kph"] * 100

            for sensor in sensors

            if sensor["avg_speed"] is not None
            and sensor["reference_speed_kph"] is not None
            and sensor["reference_speed_kph"] > 0
        ]

        corridors.append({
            "corridor": corridor,
            "road_name": CORRIDOR_NAMES.get(
                corridor, corridor
            ),
            "total_sensors": len({
                sensor["entity_id"]
                for sensor in sensors
            }),
            "total_observations": total,
            "duplicate_observations": total - timestamps,
            "avg_speed_kph": safe_mean([
                sensor["avg_speed"]
                for sensor in sensors
            ]),
            "avg_occupancy_pct": safe_mean([
                sensor["avg_occupancy"] * 100
                for sensor in sensors
                if sensor["avg_occupancy"] is not None
            ]),
            "reference_speed_pct": safe_mean(
                speed_ratios
            ),
            "congested_observations": congested_samples,
            "valid_congestion_samples": valid_samples,
            "congestion_pct": percentage(
                congested_samples,
                valid_samples
            ),
        })

    corridors.sort(
        key=lambda item: (
            item["congestion_pct"]
            if item["congestion_pct"] is not None
            else -1
        ),
        reverse=True
    )

    return {
        "source": "CrateDB",
        "analysis_type": "historical",
        "synthetic_data": True,
        "start": start,
        "end_exclusive": end,
        "total_sensors": history["total_sensors"],
        "total_observations": history[
            "total_observations"
        ],
        "total_corridors": len(corridors),
        "corridors": corridors,
    }


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--modo",
        choices=["current", "historical"],
        default="current"
    )

    parser.add_argument("--inicio")
    parser.add_argument("--fim")

    args = parser.parse_args()

    if args.modo == "current":

        result = analyze_current_traffic()

    else:

        if not args.inicio or not args.fim:
            parser.error(
                "O modo historical exige --inicio e --fim."
            )

        result = analyze_historical_traffic(
            args.inicio,
            args.fim
        )

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=True
    ))
