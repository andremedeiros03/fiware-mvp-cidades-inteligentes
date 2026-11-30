"""Demonstra roteamento dinamico usando snapshots historicos, sem escrita no FIWARE."""
import argparse
import json
import math
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

import networkx as nx

from backend.services.routing_service import (
    load_graph, apply_traffic_weights, calculate_path,
)
from backend.services.temporal_service import (
    parse_period, select_sensors, load_observations,
)

LOCAL_TZ = timezone(timedelta(hours=-3))
START = '2026-11-27T00:00:00-03:00'
END = '2026-12-04T00:00:00-03:00'


def snapshot_traffic(timestamp, rows, sensors):
    utc = datetime.fromtimestamp(timestamp / 1000, timezone.utc)
    stamp = utc.isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    observations = []
    for row in rows:
        sensor_id = row['entity_id']
        observations.append({
            'sensor_id': sensor_id,
            'edge': sensors[sensor_id]['edge'],
            'speed_kph': row['averagevehiclespeed'],
            'congested': row['congested'],
            'observed_at': stamp,
            # load_observations filters this provider in its SQL query.
            'data_provider': 'simulador-sprint1',
        })
    return {'ok': True, 'observation_timestamps': [stamp],
            'observations': observations}


def eligible(rows, sensors):
    return (len(rows) == len(sensors)
            and {r['entity_id'] for r in rows} == set(sensors)
            and all(isinstance(r['congested'], bool)
                    and isinstance(r['averagevehiclespeed'], (int, float))
                    and not isinstance(r['averagevehiclespeed'], bool)
                    and math.isfinite(r['averagevehiclespeed'])
                    and r['averagevehiclespeed'] >= 0 for r in rows))


def edge_path(graph, nodes, weight):
    return tuple((u, v, min(graph[u][v], key=lambda k: graph[u][v][k][weight]))
                 for u, v in zip(nodes, nodes[1:]))


def reference_candidates(graph, sensors):
    monitored = {tuple(segment['edge']) for segment in sensors.values()}
    nodes = sorted({node for u, v, _ in monitored for node in (u, v)})
    candidates = defaultdict(list)
    for origin in nodes:
        for destination in nodes:
            if origin == destination:
                continue
            try:
                path = nx.shortest_path(graph, origin, destination,
                                        weight='reference_time_s', method='dijkstra')
            except nx.NetworkXNoPath:
                continue
            edges = edge_path(graph, path, 'reference_time_s')
            if monitored.intersection(edges):
                candidates[origin].append((destination, edges))
    return candidates


def route_edges(route):
    return [f['properties']['edge_id'] for f in route['geojson']['features']]


def find_in_snapshot(graph, candidates):
    ranked = []
    for origin, destinations in candidates.items():
        distances = nx.single_source_dijkstra_path_length(
            graph, origin, weight='dynamic_time_s')
        for destination, edges in destinations:
            if destination not in distances:
                continue
            if not any(graph[u][v][k]['traffic_source'] == 'observed'
                       and graph[u][v][k].get('congested') is True
                       for u, v, k in edges):
                continue
            reference_dynamic_time = sum(graph[u][v][k]['dynamic_time_s']
                                         for u, v, k in edges)
            savings = reference_dynamic_time - distances[destination]
            if savings > 0.01:
                ranked.append((savings, origin, destination))
    # Confirm using the exact production routing implementation.
    for _, origin, destination in sorted(ranked, reverse=True):
        reference = calculate_path(graph, origin, destination, 'reference_time_s')
        dynamic = calculate_path(graph, origin, destination, 'dynamic_time_s')
        saved = round(reference['dynamic_time_s'] - dynamic['dynamic_time_s'], 2)
        if saved > 0 and reference['congested_edges'] > 0 and route_edges(reference) != route_edges(dynamic):
            shortest = calculate_path(graph, origin, destination, 'length')
            return origin, destination, saved, {'shortest': shortest, 'reference': reference, 'dynamic': dynamic}
    return None


def coordinates(graph, node):
    return {'node': int(node), 'latitude': float(graph.nodes[node]['y']),
            'longitude': float(graph.nodes[node]['x'])}


def run_demo(max_snapshots=10):
    start, end = parse_period(START, END)
    sensors = select_sensors()
    groups = defaultdict(list)
    for row in load_observations(start, end, sensors):
        groups[row['dateobserved']].append(row)
    snapshots = [(t, rows) for t, rows in groups.items() if eligible(rows, sensors)]
    snapshots.sort(key=lambda item: (-sum(r['congested'] for r in item[1]), item[0]))
    print('Snapshots completos com velocidades validas:', len(snapshots))
    base_graph = load_graph()
    candidates = None
    for rank, (timestamp, rows) in enumerate(snapshots[:max_snapshots], 1):
        local = datetime.fromtimestamp(timestamp / 1000, LOCAL_TZ).isoformat()
        traffic = snapshot_traffic(timestamp, rows, sensors)
        graph = base_graph.copy()
        coverage = apply_traffic_weights(graph, traffic)
        if coverage['updated_edges'] != len(sensors) or coverage['invalid_speed_sensors']:
            raise RuntimeError('Cobertura das arestas monitoradas inesperada.')
        if candidates is None:
            candidates = reference_candidates(graph, sensors)
            print('Pares candidatos:', sum(map(len, candidates.values())))
        print(f'Snapshot {rank}: {local}; congestionados: {sum(r["congested"] for r in rows)}/{len(sensors)}', flush=True)
        match = find_in_snapshot(graph, candidates)
        if match is None:
            continue
        origin, destination, saved, routes = match
        return {
            'source': 'OpenStreetMap + CrateDB',
            'synthetic_data': True,
            'analysis_type': 'historical_route_demo',
            'observation_timestamps': traffic['observation_timestamps'],
            'observed_at_local': local,
            'start': START, 'end_exclusive': END,
            'complete_valid_snapshots': len(snapshots),
            'snapshots_examined': rank,
            'candidate_pairs': sum(map(len, candidates.values())),
            'congested_sensors': sum(r['congested'] for r in rows),
            'expected_sensors': len(sensors),
            'origin': coordinates(graph, origin),
            'destination': coordinates(graph, destination),
            'coverage': coverage,
            'time_saved_s': saved,
            'time_saved_min': round(saved / 60, 2),
            'route_changed': True,
            'recommended': 'dynamic',
            'routes': routes,
            'selection_note': 'Primeiro snapshot elegivel com ganho positivo entre pares de nos de arestas monitoradas; nao representa uma busca global de toda a cidade.',
            'limitations': 'Trafego sintetico historico; arestas nao monitoradas usam velocidade de referencia. Nao e previsao nem garantia de tempo real.',
        }
    print('Nenhuma rota alternativa com ganho positivo encontrada nos snapshots examinados.')
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--max-snapshots', type=int, default=10)
    parser.add_argument('--output', type=Path, default=Path('historical_route_demo.json'))
    args = parser.parse_args()
    if args.max_snapshots < 1:
        parser.error('--max-snapshots deve ser positivo')
    result = run_demo(args.max_snapshots)
    if result is None:
        return 2
    # Do not overwrite an earlier evidence file silently.
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(result, file, indent=2, ensure_ascii=False, allow_nan=False)
    summary = {k: v for k, v in result.items() if k != 'routes'}
    summary['routes'] = {name: {k: v for k, v in route.items()
                               if k not in ('nodes', 'geojson')}
                         for name, route in result['routes'].items()}
    print(json.dumps(summary, indent=2, ensure_ascii=True, allow_nan=False))
    print('Evidencia completa:', args.output.resolve())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
