from backend.services import tools_service as tools


def test_local_snapshot_timestamps(monkeypatch):
    original = {'observation_timestamps': ['2026-12-04T02:55:00.000Z'],
                'observations': [{'observed_at': '2026-12-04T02:55:00.000Z'}]}
    schema, _, desc = tools.REGISTRY['get_current_traffic']
    monkeypatch.setitem(tools.REGISTRY, 'get_current_traffic', (schema, lambda: original, desc))
    result = tools.execute_tool('get_current_traffic', {})
    assert result['ok'] is True
    data = result['data']
    assert data['observation_timestamps_local'] == ['2026-12-03T23:55:00-03:00']
    assert data['observations'][0]['observed_at_local'] == '2026-12-03T23:55:00-03:00'
    assert data['observation_timestamps'] == original['observation_timestamps']
    assert 'observed_at_local' not in original['observations'][0]
    assert 'observation_timestamps_local' not in original


def test_historical_result_unchanged():
    data = {'start': '2026-11-27T00:00:00-03:00', 'buckets': []}
    assert tools.add_local_snapshot_times(data) == data


def test_missing_timestamp_preserved():
    data = {'observation_timestamps': [], 'observations': [{'observed_at': None}]}
    result = tools.add_local_snapshot_times(data)
    assert result['observation_timestamps_local'] == []
    assert result['observations'][0]['observed_at_local'] is None
import pytest

from backend.services import history_service as history, tools_service as snapshot_tools


def test_current_analysis_retries_before_using_history(monkeypatch):
    data = {"ok": True, "total_sensors": 75, "expected_sensors": 75, "corridors": []}
    stamp = "2026-12-12T07:35:00Z"
    replies = iter([
        {**data, "synchronized_snapshot": False, "observation_timestamps": ["2026-12-12T07:30:00Z", stamp]},
        {**data, "synchronized_snapshot": True, "observation_timestamps": [stamp], "source": "Orion-LD"},
    ])
    delays = []
    monkeypatch.setattr(snapshot_tools, "analyze_current_traffic", lambda: next(replies))
    monkeypatch.setattr(snapshot_tools, "sleep", delays.append)
    monkeypatch.setattr(snapshot_tools, "scenario_catalog", lambda: [])
    monkeypatch.setattr(snapshot_tools, "get_latest_complete_snapshot", lambda: pytest.fail("Fallback indevido."))
    result = snapshot_tools.current_analysis_tool()
    assert (result["source"], result["snapshot_timestamp"]) == ("Orion-LD", stamp)
    assert delays == [0.35]


def test_current_analysis_labels_complete_historical_fallback(monkeypatch):
    delays = []
    calls = []
    stamp = "2026-12-12T07:30:00+00:00"

    def unsynchronized():
        calls.append(1)
        return {"ok": True, "synchronized_snapshot": False}

    monkeypatch.setattr(snapshot_tools, "analyze_current_traffic", unsynchronized)
    monkeypatch.setattr(snapshot_tools, "sleep", delays.append)
    monkeypatch.setattr(snapshot_tools, "scenario_catalog", lambda: [])
    monkeypatch.setattr(snapshot_tools, "get_latest_complete_snapshot", lambda: {
        "source": "CrateDB", "expected_sensors": 2, "observation_timestamps": [stamp], "errors": [], "ok": True,
        "observations": [
            {"corridor": "eixo", "speed_kph": speed, "reference_speed_kph": 60,
             "occupancy": 0.2, "intensity": 4, "congested": False, "observed_at": stamp}
            for speed in (30, 50)
        ],
    })
    result = snapshot_tools.execute_tool("analyze_current_traffic", {})
    assert result["ok"]
    data = result["data"]
    assert data["analysis_type"] == "historical_snapshot"
    assert data["source"] == "CrateDB" and data["snapshot_timestamp"] == stamp
    assert data["observation_timestamps_local"] == ["2026-12-12T04:30:00-03:00"]
    assert data["total_sensors"] == 2 and data["avg_speed_kph"] == 40
    assert data["synchronized_snapshot"] and data["fallback_reason"]
    assert len(calls) == 3 and delays == [0.35, 0.7]


@pytest.mark.parametrize("samples", [[], [("a", 0)], [("a", 0), ("a", 0)], [("a", 0), ("b", 300000)]])
def test_historical_fallback_rejects_missing_duplicate_or_mixed_records(monkeypatch, samples):
    monkeypatch.setattr(history, "inventory", lambda _: {
        "version": "zona-sul-v1", "segments": [{"sensor_id": "a"}, {"sensor_id": "b"}],
    })
    rows = [{"entity_id": "urn:ngsi-ld:TrafficFlowObserved:" + sensor, "dateobserved": timestamp}
            for sensor, timestamp in samples]

    def query(sql, args):
        assert "COUNT(DISTINCT entity_id)" in sql and "ORDER BY dateobserved DESC LIMIT 1" in sql
        assert args == ["simulador-zona-sul-v1", "urn:ngsi-ld:TrafficFlowObserved:a",
                        "urn:ngsi-ld:TrafficFlowObserved:b", 2, 2, 2]
        return rows

    monkeypatch.setattr(history, "query_crate", query)
    with pytest.raises(RuntimeError, match="histórico"):
        history.get_latest_complete_snapshot()
