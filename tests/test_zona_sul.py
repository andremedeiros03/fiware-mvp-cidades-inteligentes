from datetime import datetime
import json

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box

from backend.main import app, require_permission
from backend.services import coverage_service as geo, temporal_service as temporal
from geodata.expand_south import technical_area
from sprint1 import expand_simulation as simulation, provision


def test_technical_area_includes_both_inputs():
    administrative = box(-35.23, -5.87, -35.20, -5.83)
    pilot = (-35.25, -5.84, -35.21, -5.80)
    routed = technical_area(administrative, pilot)
    assert routed.covers(administrative)
    assert routed.covers(box(*pilot))
    assert routed.area > administrative.union(box(*pilot)).area


def test_scenario_counts_use_only_inventory_and_provider(monkeypatch, tmp_path):
    path = tmp_path / "segments.json"
    path.write_text(json.dumps({"segments": [
        {"id": str(i), "sensor_id": f"s4-sensor-{i}", "corridor": "freire", "neighborhood": borough}
        for i, borough in enumerate(["Capim Macio", "Ponta Negra", "Capim Macio"])
    ]}), encoding="utf-8")
    monkeypatch.setitem(geo.SCENARIOS, "zona-sul-v1", ("Sul", path, "s4-provider", "2026-12-09", "2026-12-15"))
    captured = []

    def load(start, end, sensors, provider):
        captured.append((len(sensors), provider))
        return []

    monkeypatch.setattr(temporal, "load_observations", load)
    result = temporal.analyze_daily_traffic("2026-12-09T00:00:00-03:00", "2026-12-10T00:00:00-03:00",
                                            scenario="zona-sul-v1", neighborhood="Capim Macio")
    assert captured == [(2, "s4-provider")]
    assert result["expected_observations"] == 576
    assert result["missing_observations"] == 576
    assert result["coverage_pct"] == 0
    with pytest.raises(ValueError, match="validade"):
        temporal.analyze_daily_traffic("2026-12-08T00:00:00-03:00", "2026-12-09T00:00:00-03:00",
                                       scenario="zona-sul-v1")


def test_coverage_contract_retains_keyrock_guard():
    with TestClient(app) as client:
        assert client.get("/traffic/current", params={"view": "coverage"}).status_code == 401
        assert client.get("/traffic/current", params={"view": "scenarios"}).status_code == 401
        assert client.get("/traffic/current", params={"view": "jurisdictions"}).status_code == 401
    app.dependency_overrides[require_permission] = lambda: {"roles": [{"name": "citizen"}]}
    try:
        with TestClient(app) as client:
            assert client.get("/traffic/current", params={"view": "unsupported"}).status_code == 422
    finally:
        app.dependency_overrides.pop(require_permission)


def test_simulator_refuses_duplicate_and_uncertain_replay(monkeypatch, tmp_path):
    point = datetime.fromisoformat("2026-12-09T00:00:00-03:00")
    monkeypatch.setattr(simulation, "INVENTORY_PATH", tmp_path / "road_segments.json")
    simulation.reserve_steps([(point, [])])
    with pytest.raises(RuntimeError, match="já tentado"):
        simulation.reserve_steps([(point, [])])
    with pytest.raises(RuntimeError, match="duplicada"):
        simulation.observation_keys([("sensor", 1), ("urn:ngsi-ld:TrafficFlowObserved:sensor", 1)])


def test_resume_skips_attempted_and_partial_steps_but_sends_independent_steps(monkeypatch, tmp_path):
    from datetime import timedelta
    from collections import Counter

    start = datetime.fromisoformat("2026-12-10T00:00:00-03:00")
    monkeypatch.setattr(simulation, "INVENTORY_PATH", tmp_path / "road_segments.json")
    segment = {"id": "s4-a", "sensor_id": "s4-sensor-a", "corridor": "freire", "reference_speed_kph": 40}
    slots = [(start + timedelta(minutes=i * 5), [(segment, {})]) for i in range(4)]
    simulation.reserve_steps([slots[0]])
    before = {("s4-sensor-a", simulation.milliseconds(slots[1][0]))}
    assert simulation.unpublished_steps(slots, before) == slots[2:]
    data = simulation.integrity(
        before | {("s4-sensor-a", simulation.milliseconds(slots[2][0]))},
        Counter({next(iter(before)): 2}),
    )
    assert data["duplicates"] == 1 and data["coverage_pct"] == 50
    assert data["missing_keys"] == [f"zona-sul-v1/s4-sensor-a/{simulation.milliseconds(slots[2][0])}"]


def test_diagnostic_mode_preserves_files_and_does_not_publish(monkeypatch, tmp_path):
    from collections import Counter

    path = tmp_path / "road_segments.json"
    monkeypatch.setattr(simulation, "INVENTORY_PATH", path)
    monkeypatch.setattr(simulation, "load_inventory", lambda _: {"segments": [
        {"id": "s4-a", "sensor_id": "s4-sensor-a", "corridor": "freire", "reference_speed_kph": 40},
    ]})
    monkeypatch.setattr(simulation, "persistence", lambda *args, **kwargs: (Counter(), Counter()))
    monkeypatch.setattr(simulation, "connect", lambda: pytest.fail("Diagnóstico abriu MQTT."))
    _, report = simulation.run(False, 1, 0, 1, True, 1)
    assert not list(tmp_path.iterdir())
    assert report["expected"] == 1
    assert report["databases"]["cratedb"]["missing_keys"] and not report["complete"]


def test_provision_expansion_does_not_replace_existing_signal_plan(monkeypatch):
    simulation_signal = {"id": "s4-semaforo-1", "corridor": "freire", "location": [-35.2, -5.8],
                         "road_segment_id": "s4-osm-1-2-0", "osm_tagged_signal": True}
    calls = []

    def request(method, url, body=None, headers=None, accept=()):
        calls.append((method, url, body))
        if method == "GET":
            return 200, {provision.NS + "signalPlan": {"value": "pico"}}
        return (204 if url.endswith("/attrs") else 409), None

    monkeypatch.setattr(provision, "request", request)
    provision.create_expansion_entity(provision.signal_entity(simulation_signal))
    assert calls[-1][2]["greenDuration"]["value"] == 30
    assert "signalPlan" not in calls[-1][2]
