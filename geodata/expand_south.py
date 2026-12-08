"""Build the Zona Sul inventory in a separate, versioned output directory."""
import argparse
import json
import math
from xml.etree import ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import networkx as nx
import osmnx as ox
import requests
from shapely import transform
from shapely.geometry import Point, box, mapping
from shapely.ops import unary_union
from pyproj import Transformer

from geodata.network import (OUT, ROOT, collection, edge_geometry, feature, fingerprint,
                             load_config, names, normalized, select_segments, write_json)

SOUTH = OUT / "zona-sul-v1"
IBGE = "https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_de_setores_censitarios__divisoes_intramunicipais/censo_2022/bairros/gpkg/UF/RN/RN_bairros_CD2022.gpkg"
ADDED = {
    "roberto-freire": ["roberto freire"],
    "ayrton-senna": ["ayrton senna", "airton senna"],
    "integracao": ["avenida da integracao", "avenida integracao"],
    "jaguarari": ["jaguarari"],
    "mor-gouveia": ["mor gouveia"],
    "omar-ogrady": ["omar o'grady", "omar o’grady", "omar ogrady", "prolongamento da prudente"],
    "rota-do-sol": ["rota do sol", "rn-063", "rn 063"],
    "br-101-sul": ["br-101", "br 101"],
    "praia-ponta-negra": ["praia de ponta negra"],
    "pinheirais": ["dos pinheirais"],
    "engenheiro-elmo": ["engenheiro elmo"],
    "industriario-joao-motta": ["joao francisco da motta", "joao francisco da mota"],
    "industrial-joao-motta": ["industrial joao motta"],
    "abel-cabral": ["abel cabral"],
    "deputado-antonio-florencio": ["antonio florencio"],
    "nascimento-de-castro": ["nascimento de castro"],
    "amizade": ["avenida da amizade"],
    "itaipu": ["avenida itaipu"],
}


def boundaries(source):
    municipal = gpd.read_file(source)
    south = municipal.loc[municipal["CD_SUBDIST"].astype(str) == "24081020507"].to_crs(4326)
    expected = {"lagoa nova", "candelaria", "capim macio", "neopolis", "nova descoberta", "pitimbu", "ponta negra"}
    if {normalized(name) for name in south["NM_BAIRRO"]} != expected:
        raise ValueError("A fonte IBGE não contém o conjunto esperado de bairros da R.A. Sul.")
    return {row.NM_BAIRRO: row.geometry for row in south.itertuples()}


def technical_area(administrative, pilot_bbox):
    to_m = Transformer.from_crs(4326, 32725, always_xy=True).transform
    to_wgs = Transformer.from_crs(32725, 4326, always_xy=True).transform
    projected = transform(administrative.union(box(*pilot_bbox)), to_m, interleaved=False)
    return transform(projected.buffer(350, quad_segs=4), to_wgs, interleaved=False)


def graph_from_osm_tiles(area):
    """Fallback to OSM's map API with small, locally cached extracts."""
    west, south, east, north = area.bounds
    cols = math.ceil((east - west) / 0.022)
    rows = math.ceil((north - south) / 0.022)
    elements = {}
    excluded = {"abandoned", "bridleway", "bus_guideway", "construction", "corridor", "cycleway",
                "elevator", "footway", "path", "pedestrian", "planned", "platform", "proposed", "raceway",
                "steps", "track", "trail", "via_ferrata"}
    for i in range(cols):
        for j in range(rows):
            bounds = (west + i*(east-west)/cols, south + j*(north-south)/rows,
                      west + (i+1)*(east-west)/cols, south + (j+1)*(north-south)/rows)
            if not area.intersects(box(*bounds)):
                continue
            cache = SOUTH / f"osm-tile-{i}-{j}.xml"
            if not cache.is_file():
                response = requests.get("https://www.openstreetmap.org/api/0.6/map",
                                        params={"bbox": ",".join(f"{n:.7f}" for n in bounds)}, timeout=50)
                response.raise_for_status()
                ET.fromstring(response.content)
                cache.write_bytes(response.content)
            for element in ET.parse(cache).getroot():
                if element.tag == "way":
                    tags = {tag.attrib["k"]: tag.attrib["v"] for tag in element if tag.tag == "tag"}
                    if not tags.get("highway") or tags["highway"] in excluded or tags.get("area") == "yes":
                        continue
                    if tags.get("motor_vehicle", tags.get("vehicle", tags.get("access"))) in {"no", "private"}:
                        continue
                if element.tag in ("node", "way"):
                    elements[(element.tag, element.attrib["id"])] = element
            print(f"Extrato OSM {i+1}/{cols}, {j+1}/{rows}", flush=True)
    root = ET.Element("osm", version="0.6", generator="Natal Smart Traffic")
    root.extend(elements.values())
    path = SOUTH / "drive.osm"
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    graph = ox.graph.graph_from_xml(path, simplify=False, retain_all=True)
    graph = ox.truncate.truncate_graph_polygon(graph, area, truncate_by_edge=True)
    return ox.simplification.simplify_graph(graph, node_attrs_include=["highway"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=OUT / "RN_bairros_CD2022.gpkg")
    parser.add_argument("--graph", type=Path, help="GraphML já extraído, para repetir a seleção sem rede.")
    parser.add_argument("--overpass", default="https://overpass.kumi.systems/api")
    parser.add_argument("--osm-tiles", action="store_true", help="Usa extratos da API OSM com cache local.")
    parser.add_argument("--corridors-only", action="store_true", help="Atualiza somente a camada cartográfica de corredores.")
    args = parser.parse_args()
    cfg = load_config()
    neighborhoods = boundaries(args.source)
    administrative = unary_union(list(neighborhoods.values()))
    area = technical_area(administrative, cfg["bbox_wsen"])
    SOUTH.mkdir(parents=True, exist_ok=True)
    graph_path = SOUTH / "natal.graphml"
    inventory_path = SOUTH / "road_segments.json"
    if args.corridors_only:
        graph = ox.io.load_graphml(graph_path)
        frozen = json.loads(inventory_path.read_text(encoding="utf-8"))
        if frozen["graph_sha256"] != fingerprint(graph_path):
            raise ValueError("O GraphML não corresponde ao inventário congelado.")
        export_corridors(graph, cfg["corridors"], set(frozen["corridors"]), list(neighborhoods.items()))
        return
    if inventory_path.is_file():
        raise SystemExit("Inventário zona-sul-v1 já congelado. Use --corridors-only para redesenhar a camada.")
    write_json(SOUTH / "boundaries.geojson", collection([
        feature(mapping(administrative), {"kind": "administrative", "source": IBGE}),
        feature(mapping(area), {"kind": "routing", "buffer_m": 350}),
        *(feature(mapping(geometry), {"kind": "neighborhood", "name": name}) for name, geometry in neighborhoods.items()),
    ]))
    ox.settings.use_cache = True
    ox.settings.cache_folder = ROOT / "cache"
    ox.settings.overpass_url = args.overpass
    ox.settings.requests_timeout = 120
    ox.settings.overpass_rate_limit = False
    if args.graph or graph_path.is_file():
        graph = ox.io.load_graphml(args.graph or graph_path)
    elif args.osm_tiles:
        graph = graph_from_osm_tiles(area)
    else:
        graph = ox.graph.graph_from_polygon(area, network_type="drive", retain_all=False)
    graph = graph.subgraph(max(nx.strongly_connected_components(graph), key=len)).copy()
    if not all(any(polygon.covers(Point(data["x"], data["y"])) for _, data in graph.nodes(data=True))
               for polygon in neighborhoods.values()):
        raise ValueError("A componente fortemente conectada não alcança os sete bairros.")
    ox.routing.add_edge_speeds(graph, fallback=cfg["fallback_speed_kph"])
    ox.routing.add_edge_travel_times(graph)
    ox.io.save_graphml(graph, filepath=graph_path)
    generate_inventory(graph, graph_path, cfg, list(neighborhoods.items()))


def generate_inventory(graph, graph_path, cfg, neighborhoods):
    def neighborhood(coordinates):
        p = Point(coordinates)
        return next((name for name, polygon in neighborhoods if polygon.covers(p)), None)

    cfg["corridors"] += [{"id": name, "aliases": aliases} for name, aliases in ADDED.items()]
    cfg["segments_per_corridor"] = 5
    # Exclude duplicate reciprocal carriageways before spatial sampling.
    sample = graph.copy()
    seen = set()
    for u, v, key, data in list(sample.edges(keys=True, data=True)):
        identity = (min(u, v), max(u, v), str(data.get("osmid")))
        if identity in seen:
            sample.remove_edge(u, v, key)
        seen.add(identity)
        if not data.get("name") and data.get("ref"):
            data["name"] = data["ref"]
    segments, report = select_segments(sample, cfg)
    original = {entry["id"] for entry in cfg["corridors"][:5]}
    eligible = [entry["corridor"] for entry in report if entry["selected"] >= 3 and entry["corridor"] not in original]
    active = original | set(eligible[:10])
    segments = [segment for segment in segments if segment["corridor"] in active]
    for segment in segments:
        segment["id"] = "s4-" + segment["id"]
        segment["sensor_id"] = "s4-sensor-" + segment["id"].removeprefix("s4-")
        segment["neighborhood"] = neighborhood(segment["sensor_location"])
    signals = {}
    per_corridor = {}
    candidates = []
    for segment in segments:
        for node in segment["edge"][:2]:
            data = graph.nodes[node]
            tagged = "traffic_signals" in str(data.get("highway", ""))
            if tagged or len(set(graph.predecessors(node)) | set(graph.successors(node))) >= 3:
                candidates.append((not tagged, -segment["length_m"], node, segment))
    for virtual, _, node, segment in sorted(candidates, key=lambda row: row[:3]):
        corridor = segment["corridor"]
        if node in signals or per_corridor.get(corridor, 0) >= 4:
            continue
        location = [float(graph.nodes[node]["x"]), float(graph.nodes[node]["y"])]
        signals[node] = {"id": f"s4-semaforo-{node}", "node": int(node), "corridor": corridor,
                         "road_segment_id": segment["id"], "location": location,
                         "neighborhood": neighborhood(location), "osm_tagged_signal": not virtual}
        per_corridor[corridor] = per_corridor.get(corridor, 0) + 1
    corridors = sorted({segment["corridor"] for segment in segments})
    write_json(SOUTH / "road_segments.json", {
        "version": "zona-sul-v1", "generated_at": datetime.now(timezone.utc).isoformat(),
        "graph_sha256": fingerprint(graph_path), "source": "OpenStreetMap contributors",
        "segments": segments, "signals": list(signals.values()), "coverage": report,
        "bbox_wsen": list(technical_area(unary_union([p for _, p in neighborhoods]), cfg["bbox_wsen"]).bounds),
        "region": "Zona Sul de Natal", "neighborhoods": sorted(name for name, _ in neighborhoods),
        "corridors": corridors, "nodes": len(graph), "edges": graph.number_of_edges(),
        "network_length_m": sum(float(data["length"]) for _, _, data in graph.edges(data=True)),
        "monitored_length_m": sum(segment["length_m"] for segment in segments),
    })
    export_corridors(graph, cfg["corridors"][:5], set(corridors), neighborhoods)
    write_json(SOUTH / "signals.geojson", collection([
        feature({"type": "Point", "coordinates": s["location"]}, s) for s in signals.values()
    ]))
    print(f"{len(graph)} nós, {graph.number_of_edges()} arestas, {len(corridors)} corredores, {len(segments)} sensores, {len(signals)} semáforos")
    print(report)


def export_corridors(graph, legacy, active, neighborhoods):
    candidates = [(entry["id"], entry["aliases"]) for entry in legacy] + list(ADDED.items())
    aliases = [(key, tuple(map(normalized, names))) for key, names in candidates if key in active]
    features = []
    seen = set()
    for u, v, _, data in graph.edges(keys=True, data=True):
        options = names(data)
        normalized_names = [normalized(name) for name in options]
        corridor = next((key for key, terms in aliases
                         if any(term in name for term in terms for name in normalized_names)), None)
        identity = (min(u, v), max(u, v), str(data.get("osmid")))
        if corridor is None or identity in seen:
            continue
        seen.add(identity)
        line = edge_geometry(graph, u, v, data)
        center = line.interpolate(0.5, normalized=True)
        neighborhood = next((name for name, polygon in neighborhoods if polygon.covers(center)), None)
        features.append(feature(mapping(line), {"corridor": corridor, "name": " / ".join(options),
                                                "neighborhood": neighborhood}))
    write_json(SOUTH / "monitored_roads.geojson", collection(features))


if __name__ == "__main__":
    main()
