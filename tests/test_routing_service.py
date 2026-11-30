
import networkx as nx
import pytest

from backend.services.routing_service import (
    apply_traffic_weights,
    calculate_path,
)


def create_test_graph():

    graph = nx.MultiDiGraph()

    graph.add_node(1, x=-35.210, y=-5.810)
    graph.add_node(2, x=-35.200, y=-5.810)
    graph.add_node(3, x=-35.205, y=-5.815)

    graph.add_edge(
        1, 2, key=0,
        length=1000,
        speed_kph=50
    )

    graph.add_edge(
        1, 3, key=0,
        length=600,
        speed_kph=50
    )

    graph.add_edge(
        3, 2, key=0,
        length=600,
        speed_kph=50
    )

    return graph


def create_traffic(speed, congested):

    timestamp = "2026-11-28T02:55:00Z"

    return {
        "ok": True,
        "observation_timestamps": [timestamp],
        "observations": [
            {
                "edge": [1, 2, 0],
                "sensor_id": "test-sensor",
                "speed_kph": speed,
                "congested": congested,
                "data_provider": "simulador-sprint1",
                "observed_at": timestamp,
            }
        ]
    }


def test_congestion_changes_route():

    graph = create_test_graph()

    traffic = create_traffic(10, True)

    coverage = apply_traffic_weights(
        graph, traffic
    )

    reference = calculate_path(
        graph, 1, 2, "reference_time_s"
    )

    dynamic = calculate_path(
        graph, 1, 2, "dynamic_time_s"
    )

    assert coverage["updated_edges"] == 1

    assert reference["nodes"] == [1, 2]
    assert dynamic["nodes"] == [1, 3, 2]

    assert reference["dynamic_time_s"] == pytest.approx(360)

    assert dynamic["dynamic_time_s"] == pytest.approx(86.4)

    assert dynamic["distance_m"] == 1200


def test_free_traffic_preserves_route():

    graph = create_test_graph()

    traffic = create_traffic(50, False)

    apply_traffic_weights(graph, traffic)

    reference = calculate_path(
        graph, 1, 2, "reference_time_s"
    )

    dynamic = calculate_path(
        graph, 1, 2, "dynamic_time_s"
    )

    assert reference["nodes"] == [1, 2]
    assert dynamic["nodes"] == [1, 2]

    assert dynamic["dynamic_time_s"] == pytest.approx(72)


def test_unmonitored_edges_keep_reference():

    graph = create_test_graph()

    traffic = create_traffic(10, True)

    coverage = apply_traffic_weights(
        graph, traffic
    )

    assert coverage["total_edges"] == 3
    assert coverage["updated_edges"] == 1
    assert coverage["reference_edges"] == 2

    edge = graph[1][3][0]

    assert edge["traffic_source"] == "reference"

    assert edge["dynamic_time_s"] == edge["reference_time_s"]


def test_zero_speed_uses_minimum():

    graph = create_test_graph()

    traffic = create_traffic(0, True)

    apply_traffic_weights(graph, traffic)

    edge = graph[1][2][0]

    assert edge["effective_speed_kph"] == 5

    assert edge["dynamic_time_s"] == pytest.approx(720)
