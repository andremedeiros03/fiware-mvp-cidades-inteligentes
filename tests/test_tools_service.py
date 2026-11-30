
from backend.services import tools_service as tools


def test_registered_tools():

    expected = {
        "analyze_current_traffic",
        "analyze_historical_traffic",
        "get_current_traffic",
        "compare_routes",
        "analyze_hourly_traffic",
        "analyze_daily_traffic",
        "find_best_travel_period",
        "compare_weekday_weekend",
    }

    registered = {
        tool["function"]["name"]
        for tool in tools.TOOLS
    }

    assert registered == expected


def test_unauthorized_tool():

    result = tools.execute_tool(
        "delete_database",
        {}
    )

    assert result["ok"] is False


def test_invalid_coordinates():

    result = tools.execute_tool(
        "compare_routes",
        {
            "origin_latitude": 999,
            "origin_longitude": -35.207869,
            "destination_latitude": -5.807503,
            "destination_longitude": -35.203107,
        }
    )

    assert result["ok"] is False


def test_invalid_historical_period():

    result = tools.execute_tool(
        "analyze_historical_traffic",
        {
            "start": "2026-11-28T00:00:00-03:00",
            "end": "2026-11-27T00:00:00-03:00",
        }
    )

    assert result["ok"] is False


def test_historical_period_limit():

    result = tools.execute_tool(
        "analyze_historical_traffic",
        {
            "start": "2026-01-01T00:00:00-03:00",
            "end": "2026-03-01T00:00:00-03:00",
        }
    )

    assert result["ok"] is False


def test_unexpected_arguments():

    result = tools.execute_tool(
        "analyze_current_traffic",
        {"unexpected": True}
    )

    assert result["ok"] is False


def test_enrich_analysis():

    data = {
        "corridors": [
            {
                "corridor": "nevaldo-rocha",
                "congestion_pct": 100,
                "avg_speed_kph": 34.933,
                "avg_occupancy_pct": 27.8,
            },
            {
                "corridor": "antonio-basilio",
                "congestion_pct": 0,
                "avg_speed_kph": 33.2,
                "avg_occupancy_pct": 6.167,
            },
            {
                "corridor": "salgado-filho",
                "congestion_pct": 0,
                "avg_speed_kph": 58.667,
                "avg_occupancy_pct": 6.133,
            },
        ]
    }

    result = tools.enrich_analysis(data)

    assert result["most_congested_corridor"] == (
        "nevaldo-rocha"
    )

    assert result["lowest_absolute_speed_corridor"] == (
        "antonio-basilio"
    )

    assert result["highest_absolute_speed_corridor"] == (
        "salgado-filho"
    )

    nevaldo = result["corridors"][0]

    assert nevaldo[
        "other_corridors_avg_speed_kph"
    ] == 45.934

    assert nevaldo[
        "other_corridors_avg_occupancy_pct"
    ] == 6.15


def test_incomplete_current_data(monkeypatch):

    monkeypatch.setattr(
        tools,
        "analyze_current_traffic",
        lambda: {"ok": False}
    )

    result = tools.execute_tool(
        "analyze_current_traffic",
        {}
    )

    assert result["ok"] is False


def test_enrich_no_congestion():
    result = tools.enrich_analysis({"corridors": [
        {"corridor": "a", "congestion_pct": 0, "avg_speed_kph": 30, "avg_occupancy_pct": 5},
        {"corridor": "b", "congestion_pct": 0, "avg_speed_kph": 30, "avg_occupancy_pct": 5},
    ]})
    assert result["no_congestion_detected"] is True
    assert result["most_congested_corridors"] == []
    assert result["most_congested_corridor"] is None
    assert result["lowest_absolute_speed_corridors"] == ["a", "b"]
    assert result["lowest_absolute_speed_corridor"] is None


def test_enrich_congestion_ties_and_missing_values():
    result = tools.enrich_analysis({"corridors": [
        {"corridor": "a", "congestion_pct": 20, "avg_speed_kph": 30, "avg_occupancy_pct": 5},
        {"corridor": "b", "congestion_pct": 20, "avg_speed_kph": 40, "avg_occupancy_pct": None},
        {"corridor": "c", "congestion_pct": None, "avg_speed_kph": None, "avg_occupancy_pct": None},
    ]})
    assert result["most_congested_corridors"] == ["a", "b"]
    assert result["most_congested_corridor"] is None
    assert result["no_congestion_detected"] is False
    assert result["corridors"][0]["other_corridors_avg_occupancy_pct"] is None
