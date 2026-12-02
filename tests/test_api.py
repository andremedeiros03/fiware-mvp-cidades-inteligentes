
import pytest
from fastapi.testclient import TestClient

from backend import main


client = TestClient(main.app)

@pytest.fixture(autouse=True)
def isolate_business_tests():
    from backend.services.security_service import require_permission
    main.app.dependency_overrides[require_permission] = lambda: {"id": "test-user"}
    try:
        yield
    finally:
        main.app.dependency_overrides.pop(require_permission, None)



def test_health():

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_agent_endpoint_exists():

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/agent/chat" in response.json()["paths"]


def test_agent_empty_question():

    response = client.post(
        "/agent/chat",
        json={"question": ""}
    )

    assert response.status_code == 422


def test_agent_whitespace_question():

    response = client.post(
        "/agent/chat",
        json={"question": "   "}
    )

    assert response.status_code == 422


def test_agent_long_question():

    response = client.post(
        "/agent/chat",
        json={"question": "a" * 4001}
    )

    assert response.status_code == 422


def test_agent_success(monkeypatch):

    def fake_agent(question):

        return {
            "answer": "Avenida Nevaldo Rocha.",
            "question": question,
            "synthetic_data": True,
            "tools_used": ["analyze_current_traffic"],
        }

    monkeypatch.setattr(
        main,
        "run_agent",
        fake_agent,
    )

    response = client.post(
        "/agent/chat",
        json={"question": "Qual corredor está congestionado?"}
    )

    assert response.status_code == 200

    result = response.json()

    assert result["synthetic_data"] is True

    assert result["tools_used"] == [
        "analyze_current_traffic"
    ]


def test_agent_unavailable(monkeypatch):

    def fake_agent(question):
        raise RuntimeError("Servico indisponivel.")

    monkeypatch.setattr(
        main,
        "run_agent",
        fake_agent,
    )

    response = client.post(
        "/agent/chat",
        json={"question": "Analise o trafego."}
    )

    assert response.status_code == 503


def test_invalid_route_coordinates():

    response = client.post(
        "/routes/compare",
        json={
            "origin": {
                "latitude": 999,
                "longitude": -35.207869,
            },
            "destination": {
                "latitude": -5.807503,
                "longitude": -35.203107,
            },
        }
    )

    assert response.status_code == 422


# Testes da integracao temporal e do Gemini (sem chamadas externas).
TEMPORAL_ENDPOINTS = [
    ("/analytics/hourly", "analyze_hourly_traffic"),
    ("/analytics/daily", "analyze_daily_traffic"),
    ("/analytics/best-period", "find_best_travel_period"),
    ("/analytics/weekday-weekend", "compare_weekday_weekend"),
]
START = "2026-11-27T00:00:00-03:00"
END = "2026-12-04T00:00:00-03:00"


@pytest.mark.parametrize("path, service", TEMPORAL_ENDPOINTS)
def test_temporal_success(monkeypatch, path, service):
    def fake_service(start, end, corridor):
        assert (start, end, corridor) == (START, END, "nevaldo-rocha")
        return {"synthetic_data": True, "total_observations": 100,
                "coverage_complete": False, "buckets": []}

    monkeypatch.setattr(main, service, fake_service)
    monkeypatch.setattr(main, "get_segment_metadata", lambda: {
        "sensor": {"corridor": "nevaldo-rocha"}
    })
    response = client.get(path, params={"start": START, "end": END,
                                        "corridor": "nevaldo-rocha"})
    assert response.status_code == 200
    assert response.json()["coverage_complete"] is False
    assert response.json()["total_observations"] == 100


@pytest.mark.parametrize("path, service", TEMPORAL_ENDPOINTS)
def test_temporal_no_corridor(monkeypatch, path, service):
    def fake_service(start, end, corridor):
        assert corridor is None
        return {"synthetic_data": True}
    monkeypatch.setattr(main, service, fake_service)
    assert client.get(path, params={"start": START, "end": END}).status_code == 200


@pytest.mark.parametrize("start, end", [
    (END, START),
    ("2026-11-27T00:00:00", END),
    ("2026-11-27T00:02:00-03:00", END),
    ("2026-10-01T00:00:00-03:00", END),
    ("invalido", END),
])
def test_temporal_invalid_period(start, end):
    response = client.get("/analytics/hourly", params={"start": start, "end": end})
    assert response.status_code == 422


def test_temporal_missing_params():
    assert client.get("/analytics/hourly").status_code == 422


def test_best_period_requires_full_days():
    response = client.get("/analytics/best-period", params={
        "start": "2026-11-27T01:00:00-03:00", "end": END
    })
    assert response.status_code == 422


def test_temporal_unknown_corridor(monkeypatch):
    monkeypatch.setattr(main, "get_segment_metadata", lambda: {
        "sensor": {"corridor": "nevaldo-rocha"}
    })
    response = client.get("/analytics/daily", params={
        "start": START, "end": END, "corridor": "inexistente"
    })
    assert response.status_code == 422


def test_temporal_crate_unavailable(monkeypatch):
    def fail(*args):
        raise main.requests.ConnectionError("CrateDB indisponivel")
    monkeypatch.setattr(main, "analyze_daily_traffic", fail)
    assert client.get("/analytics/daily", params={
        "start": START, "end": END
    }).status_code == 503


@pytest.mark.parametrize("code, expected", [
    (429, 429), (401, 503), (403, 503), (404, 503),
    (503, 503), (504, 504), (500, 502), (400, 502),
])
def test_gemini_api_error(monkeypatch, code, expected):
    def fail(question):
        raise main.gemini_errors.APIError(code, {"error": {
            "code": code, "message": "private-upstream-detail"
        }})
    monkeypatch.setattr(main, "run_agent", fail)
    response = client.post("/agent/chat", json={"question": "Analise o trafego."})
    assert response.status_code == expected
    assert "private-upstream-detail" not in response.text


@pytest.mark.parametrize("error_type, expected", [
    (main.httpx.ReadTimeout, 504), (main.httpx2.ReadTimeout, 504),
    (main.httpx.ConnectError, 502), (main.httpx2.ConnectError, 502),
])
def test_agent_transport_error(monkeypatch, error_type, expected):
    def fail(question):
        raise error_type("falha de transporte")
    monkeypatch.setattr(main, "run_agent", fail)
    response = client.post("/agent/chat", json={"question": "Analise o trafego."})
    assert response.status_code == expected
