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
