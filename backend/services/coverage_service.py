import json
from datetime import date, datetime, time, timedelta
from functools import lru_cache

import osmnx as ox
from shapely.geometry import box, mapping, shape

from backend.config import ACTIVE_GEODATA_DIR, ACTIVE_GRAPH_PATH, ACTIVE_SEGMENTS_PATH, EXPANSION_DIR, SEGMENTS_PATH

SCENARIOS = {
    "piloto-v1": ("Região piloto", SEGMENTS_PATH, "simulador-sprint1", "2026-11-27", "2026-12-03"),
    "zona-sul-v1": ("Zona Sul de Natal", EXPANSION_DIR / "road_segments.json", "simulador-zona-sul-v1",
                    "2026-12-10", "2026-12-16"),
}


def inventory(path):
    return json.loads(path.read_text(encoding="utf-8"))


def scenario_catalog():
    result = []
    for key, (label, path, provider, start, end) in SCENARIOS.items():
        if not path.is_file():
            continue
        segments = inventory(path)["segments"]
        result.append({"id": key, "label": label, "version": key, "provider": provider,
                       "start": start, "end": end, "expected_observations": len(segments) * 7 * 288,
                       "corridors": {s["corridor"]: s["name"] for s in segments},
                       "neighborhoods": sorted({s["neighborhood"] for s in segments if s.get("neighborhood")})})
    return result


def scenario_period_valid(scenario, start, end):
    first, through = map(date.fromisoformat, SCENARIOS[scenario][3:])
    return start.date() >= first and end <= datetime.combine(through + timedelta(days=1), time.min, tzinfo=start.tzinfo)


@lru_cache(maxsize=1)
def coverage(revision):
    del revision
    data = inventory(ACTIVE_SEGMENTS_PATH)
    path = EXPANSION_DIR / "boundaries.geojson"
    boundaries = inventory(path)["features"] if path.is_file() else []
    expanded = ACTIVE_GEODATA_DIR == EXPANSION_DIR
    if not expanded:
        boundaries = [f for f in boundaries if f["properties"]["kind"] != "routing"]
        boundaries.append({"type": "Feature", "properties": {"kind": "routing"},
                           "geometry": mapping(box(*data["bbox_wsen"]))})
    if expanded:
        nodes, edges, length = data["nodes"], data["edges"], data["network_length_m"]
    else:
        graph = ox.io.load_graphml(ACTIVE_GRAPH_PATH)
        nodes, edges = graph.number_of_nodes(), graph.number_of_edges()
        length = sum(float(edge["length"]) for _, _, edge in graph.edges(data=True))
    monitored = sum(s["length_m"] for s in data["segments"])
    return {"region": data.get("region", "Região piloto de Natal"), "version": data.get("version", "piloto-v1"),
            "generated_at": data["generated_at"], "neighborhoods": data.get("neighborhoods", []),
            "corridors": {s["corridor"]: s["name"] for s in data["segments"]},
            "sensors": len(data["segments"]), "signals": len(data["signals"]), "nodes": nodes, "edges": edges,
            "network_length_m": length, "monitored_length_m": monitored,
            "monitored_pct": 100 * monitored / length if length else None,
            "boundaries": {"type": "FeatureCollection", "features": boundaries}}


def routing_area():
    data = coverage(ACTIVE_SEGMENTS_PATH.stat().st_mtime_ns)
    return next(shape(f["geometry"]) for f in data["boundaries"]["features"] if f["properties"]["kind"] == "routing")


def segment_jurisdictions():
    path = ACTIVE_GEODATA_DIR / "jurisdictions.json"
    return inventory(path).get("segments", {}) if path.is_file() else {}
