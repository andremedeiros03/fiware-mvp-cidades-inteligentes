from datetime import timedelta

import pytest

from backend.services import temporal_service as temporal

START = '2026-11-27T00:00:00-03:00'
END = '2026-11-28T00:00:00-03:00'
SENSOR = 'urn:ngsi-ld:TrafficFlowObserved:s1-test'
OTHER = 'urn:ngsi-ld:TrafficFlowObserved:s1-other'


def row(dt, sensor=SENSOR, congested=False, speed=40, occupancy=0.2):
    return dict(entity_id=sensor, dateobserved=temporal.timestamp_ms(dt),
                averagevehiclespeed=speed, occupancy=occupancy,
                intensity=80, congested=congested)


@pytest.fixture
def inventory(monkeypatch):
    monkeypatch.setattr(temporal, 'get_segment_metadata', lambda: {
        'a': {'sensor_id': 's1-test', 'corridor': 'nevaldo-rocha'},
        'b': {'sensor_id': 's1-other', 'corridor': 'prudente'},
    })


def mock_rows(monkeypatch, rows):
    def query(sql, args):
        ids = args[:-3]
        assert args[-3] == 'simulador-sprint1'
        return [r for r in rows if r['entity_id'] in ids
                and args[-2] <= r['dateobserved'] < args[-1]]
    monkeypatch.setattr(temporal, 'query_crate', query)


@pytest.mark.parametrize('start,end', [
    ('2026-11-27T00:00:00', END),
    ('2026-11-27T00:01:00-03:00', END),
    ('2026-11-27T00:00:01-03:00', END),
    (END, START), (START, START),
    ('2026-01-01T00:00:00-03:00', '2026-02-02T00:00:00-03:00'),
])
def test_invalid_period(start, end):
    with pytest.raises(ValueError):
        temporal.parse_period(start, end)


def test_utc_conversion():
    start, end = temporal.parse_period('2026-11-28T02:55:00Z',
                                       '2026-11-28T03:05:00Z')
    assert start.isoformat() == '2026-11-27T23:55:00-03:00'
    assert end.isoformat() == '2026-11-28T00:05:00-03:00'


def test_sensor_selection(inventory):
    assert len(temporal.select_sensors()) == 2
    assert list(temporal.select_sensors('nevaldo-rocha')) == [SENSOR]
    with pytest.raises(ValueError):
        temporal.select_sensors('unknown')


def test_hourly_missing_and_local_midnight(monkeypatch, inventory):
    start, end = temporal.parse_period('2026-11-28T02:55:00Z',
                                       '2026-11-28T03:10:00Z')
    mock_rows(monkeypatch, [row(start, congested=True),
                           row(start + temporal.STEP, congested=None),
                           row(end)])  # end-exclusive
    result = temporal.analyze_hourly_traffic(start.isoformat(), end.isoformat(), 'nevaldo-rocha')
    by_hour = {b['period']: b for b in result['buckets']}
    assert result['expected_observations'] == 3
    assert result['total_observations'] == 2
    assert result['missing_observations'] == 1
    assert result['coverage_pct'] == 66.6667
    assert by_hour['23:00']['congestion_pct'] == 100
    assert by_hour['00:00']['congestion_pct'] is None
    assert by_hour['00:00']['coverage_complete'] is False
    assert result['avg_occupancy_pct'] == 20.0


def test_empty_buckets(monkeypatch, inventory):
    mock_rows(monkeypatch, [])
    result = temporal.analyze_daily_traffic(START, END)
    assert result['expected_observations'] == 576
    assert result['total_observations'] == 0
    assert result['coverage_pct'] == 0
    assert result['congestion_pct'] is None
    assert result['buckets'][0]['avg_speed_kph'] is None


def test_weekday_weekend(monkeypatch, inventory):
    start, _ = temporal.parse_period(START, END)
    mock_rows(monkeypatch, [row(start, congested=True),
                           row(start + timedelta(days=1), congested=False)])
    result = temporal.compare_weekday_weekend(START, '2026-11-29T00:00:00-03:00', 'nevaldo-rocha')
    weekday, weekend = result['buckets']
    assert weekday['period'] == 'weekday' and weekday['congestion_pct'] == 100
    assert weekend['period'] == 'weekend' and weekend['congestion_pct'] == 0
    assert weekday['expected_observations'] == weekend['expected_observations'] == 288


def test_weekend_not_in_requested_period(monkeypatch, inventory):
    mock_rows(monkeypatch, [])
    result = temporal.compare_weekday_weekend(START, END, 'nevaldo-rocha')
    assert result['buckets'][1]['expected_observations'] == 0
    assert result['buckets'][1]['coverage_pct'] is None
    assert result['buckets'][1]['coverage_complete'] is None


def test_rank_ties_and_exclusions(monkeypatch, inventory):
    start, _ = temporal.parse_period(START, END)
    records = []
    for hour in range(24):
        for tick in range(12):
            if hour == 9 and tick == 0:
                continue
            congested = (None if hour == 10 and tick == 0 else
                         True if hour == 18 else
                         False if hour in (2, 22) else tick == 0)
            records.append(row(start + timedelta(hours=hour, minutes=5*tick), congested=congested))
    mock_rows(monkeypatch, records)
    result = temporal.find_best_travel_period(START, END, 'nevaldo-rocha')
    assert result['best_hours'] == ['02:00', '22:00']
    assert result['worst_hours'] == ['18:00']
    assert result['excluded_hours'] == ['09:00', '10:00']
    assert result['missing_observations'] == 1


def test_ranking_no_eligible_hours(monkeypatch, inventory):
    mock_rows(monkeypatch, [])
    result = temporal.find_best_travel_period(START, END)
    assert result['best_hours'] == result['worst_hours'] == []
    assert len(result['excluded_hours']) == 24


def test_ranking_requires_complete_days():
    with pytest.raises(ValueError, match='dias completos'):
        temporal.find_best_travel_period('2026-11-27T01:00:00-03:00', END)


@pytest.mark.parametrize('kind,match', [
    ('duplicate', 'duplicada'), ('off_grid', 'grade'),
    ('outside', 'intervalo'), ('overflow', 'Quantidade'),
])
def test_reject_inconsistent_records(monkeypatch, kind, match):
    start, _ = temporal.parse_period(START, END)
    end = start + timedelta(minutes=10)
    normal = row(start)
    rows = {
        'duplicate': [normal, dict(normal)],
        'off_grid': [row(start + timedelta(seconds=1))],
        'outside': [row(end)],
        'overflow': [normal, normal, normal],
    }[kind]
    monkeypatch.setattr(temporal, 'query_crate', lambda sql, args: rows)
    with pytest.raises(RuntimeError, match=match):
        temporal.load_observations(start, end, {SENSOR: {}})
