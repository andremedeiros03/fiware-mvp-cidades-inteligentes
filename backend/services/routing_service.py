
import argparse
import json
import math

import networkx as nx
import osmnx as ox

from shapely.geometry import mapping

from backend.config import GRAPH_PATH, SEGMENTS_PATH

from backend.services.orion_service import (
    get_current_traffic,
)


MIN_SPEED_KPH = 5.0
MAX_SNAP_DISTANCE_M = 250.0


def load_graph():
    """Carrega o grafo viario da Sprint 1."""

    if not GRAPH_PATH.exists():
        raise FileNotFoundError(
            f"Grafo nao encontrado: {GRAPH_PATH}"
        )

    return ox.io.load_graphml(GRAPH_PATH)


def apply_traffic_weights(graph, traffic):
    """Atualiza os pesos das arestas monitoradas."""

    if not traffic["ok"]:
        raise RuntimeError(
            "Consulta incompleta ao Orion-LD."
        )

    observations = traffic["observations"]

    if (
        len(traffic["observation_timestamps"]) != 1
        or any(not obs["observed_at"] for obs in observations)
    ):
        raise RuntimeError(
            "Observacoes de trafego nao sincronizadas."
        )

    monitored = {}

    for obs in observations:

        edge = tuple(obs["edge"])

        if not graph.has_edge(*edge):
            raise ValueError(
                f"Aresta monitorada ausente: {edge}"
            )

        if obs["data_provider"] != "simulador-sprint1":
            raise ValueError(
                "Origem dos dados inesperada."
            )

        monitored[edge] = obs

    updated = 0
    invalid_speeds = []

    for u, v, key, data in graph.edges(
        keys=True, data=True
    ):

        length = float(data["length"])

        reference_speed = float(data["speed_kph"])

        if (
            not math.isfinite(reference_speed)
            or reference_speed <= 0
            or not math.isfinite(length)
            or length < 0
        ):
            raise ValueError(
                f"Peso de referencia invalido: {(u, v, key)}"
            )

        data["reference_time_s"] = (
            length * 3.6 / reference_speed
        )

        data["dynamic_time_s"] = data[
            "reference_time_s"
        ]

        data["effective_speed_kph"] = reference_speed

        data["traffic_source"] = "reference"

        observation = monitored.get((u, v, key))

        if observation is None:
            continue

        speed = observation["speed_kph"]

        if (
            speed is None
            or not isinstance(speed, (int, float))
            or not math.isfinite(speed)
            or speed < 0
        ):
            invalid_speeds.append(
                observation["sensor_id"]
            )
            continue

        effective_speed = max(
            MIN_SPEED_KPH,
            float(speed)
        )

        data["dynamic_time_s"] = (
            length * 3.6 / effective_speed
        )

        data["effective_speed_kph"] = effective_speed

        data["traffic_source"] = "observed"

        data["observed_speed_kph"] = speed

        data["congested"] = observation["congested"]

        updated += 1

    return {
        "total_edges": graph.number_of_edges(),
        "updated_edges": updated,
        "reference_edges": (
            graph.number_of_edges() - updated
        ),
        "invalid_speed_sensors": invalid_speeds,
    }


def snap_node(graph, coordinates):
    """Localiza o no mais proximo da coordenada."""

    latitude, longitude = coordinates

    if not (
        math.isfinite(latitude)
        and math.isfinite(longitude)
    ):
        raise ValueError("Coordenadas invalidas.")

    with SEGMENTS_PATH.open(encoding="utf-8") as file:
        inventory = json.load(file)

    west, south, east, north = inventory["bbox_wsen"]

    if not (
        west <= longitude <= east
        and south <= latitude <= north
    ):
        raise ValueError(
            "Coordenada fora da regiao piloto."
        )

    node, distance = ox.distance.nearest_nodes(
        graph,
        X=longitude,
        Y=latitude,
        return_dist=True
    )

    if distance > MAX_SNAP_DISTANCE_M:
        raise ValueError(
            f"Coordenada distante da malha: {distance:.1f} m"
        )

    return int(node), round(float(distance), 2)


def calculate_path(graph, origin, destination, weight):
    """Calcula um caminho e seus indicadores."""

    nodes = nx.shortest_path(
        graph,
        source=origin,
        target=destination,
        weight=weight,
        method="dijkstra",
    )

    distance = 0.0
    reference_time = 0.0
    dynamic_time = 0.0
    monitored_distance = 0.0
    monitored_edges = 0
    congested_edges = 0

    features = []

    for u, v in zip(nodes[:-1], nodes[1:]):

        key, data = min(
            graph[u][v].items(),
            key=lambda item: item[1][weight]
        )

        length = float(data["length"])

        distance += length

        reference_time += data["reference_time_s"]

        dynamic_time += data["dynamic_time_s"]

        if data["traffic_source"] == "observed":
            monitored_edges += 1
            monitored_distance += length

            if data.get("congested") is True:
                congested_edges += 1

        geometry = data.get("geometry")

        if geometry is not None:

            geometry = mapping(geometry)

        else:

            geometry = {
                "type": "LineString",
                "coordinates": [
                    [graph.nodes[u]["x"], graph.nodes[u]["y"]],
                    [graph.nodes[v]["x"], graph.nodes[v]["y"]],
                ],
            }

        features.append({
            "type": "Feature",
            "geometry": geometry,
            "properties": {
                "edge_id": f"osm-{u}-{v}-{key}",
                "road_name": data.get("name"),
                "length_m": length,
                "speed_kph": data["effective_speed_kph"],
                "reference_time_s": round(
                    data["reference_time_s"], 3
                ),
                "dynamic_time_s": round(
                    data["dynamic_time_s"], 3
                ),
                "traffic_source": data["traffic_source"],
                "congested": data.get("congested"),
            },
        })

    return {
        "criterion": weight,
        "nodes": [int(node) for node in nodes],
        "distance_m": round(distance, 2),
        "reference_time_s": round(reference_time, 2),
        "dynamic_time_s": round(dynamic_time, 2),
        "reference_time_min": round(
            reference_time / 60, 2
        ),
        "dynamic_time_min": round(
            dynamic_time / 60, 2
        ),
        "monitored_edges": monitored_edges,
        "congested_edges": congested_edges,
        "monitored_distance_pct": (
            round(monitored_distance / distance * 100, 2)
            if distance else 0
        ),
        "geojson": {
            "type": "FeatureCollection",
            "features": features,
        },
    }


def compare_routes(origin, destination):
    """Compara rotas convencionais e dinamicas."""

    graph = load_graph()

    traffic = get_current_traffic()

    coverage = apply_traffic_weights(
        graph,
        traffic
    )

    origin_node, origin_snap = snap_node(
        graph,
        origin
    )

    destination_node, destination_snap = snap_node(
        graph,
        destination
    )

    if origin_node == destination_node:
        raise ValueError(
            "Origem e destino correspondem ao mesmo no."
        )

    shortest = calculate_path(
        graph,
        origin_node,
        destination_node,
        "length"
    )

    reference = calculate_path(
        graph,
        origin_node,
        destination_node,
        "reference_time_s"
    )

    dynamic = calculate_path(
        graph,
        origin_node,
        destination_node,
        "dynamic_time_s"
    )

    saved_seconds = max(
        0.0,
        reference["dynamic_time_s"] -
        dynamic["dynamic_time_s"]
    )

    reference_edges = [
        f["properties"]["edge_id"]
        for f in reference["geojson"]["features"]
    ]

    dynamic_edges = [
        f["properties"]["edge_id"]
        for f in dynamic["geojson"]["features"]
    ]

    return {
        "source": "OpenStreetMap + Orion-LD",
        "synthetic_data": True,
        "observation_timestamps": traffic[
            "observation_timestamps"
        ],
        "origin": {
            "latitude": origin[0],
            "longitude": origin[1],
            "node": origin_node,
            "snap_distance_m": origin_snap,
        },
        "destination": {
            "latitude": destination[0],
            "longitude": destination[1],
            "node": destination_node,
            "snap_distance_m": destination_snap,
        },
        "coverage": coverage,
        "time_saved_s": round(saved_seconds, 2),
        "time_saved_min": round(saved_seconds / 60, 2),
        "route_changed": reference_edges != dynamic_edges,
        "recommended": "dynamic",
        "routes": {
            "shortest": shortest,
            "reference": reference,
            "dynamic": dynamic,
        },
    }


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--origem",
        nargs=2,
        type=float,
        required=True
    )

    parser.add_argument(
        "--destino",
        nargs=2,
        type=float,
        required=True
    )

    args = parser.parse_args()

    try:

        result = compare_routes(
            args.origem,
            args.destino
        )

        print(json.dumps(
            result,
            indent=2,
            ensure_ascii=True,
            allow_nan=False
        ))

    except nx.NetworkXNoPath:
        parser.exit(
            1,
            "Nao existe caminho entre os nos selecionados.\n"
        )
