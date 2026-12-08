import { useQuery } from '@tanstack/react-query'
import type { FeatureCollection, MultiPolygon, Polygon } from 'geojson'
import { api } from './services/api'

export interface Coverage {
  region: string
  version: string
  generated_at: string
  neighborhoods: string[]
  corridors: Record<string, string>
  sensors: number
  signals: number
  nodes: number
  edges: number
  network_length_m: number
  monitored_length_m: number
  monitored_pct: number | null
  boundaries: FeatureCollection<Polygon | MultiPolygon, { kind: 'administrative' | 'routing' | 'neighborhood'; name?: string }>
}

export const boundaryColors = { administrative: '#d8b4fe', routing: '#38bdf8', neighborhood: '#f8fafc' }

export function useCoverage() {
  return useQuery({ queryKey: ['coverage'], queryFn: () => api<Coverage>('/traffic/current?view=coverage') })
}

function containsRing(ring: number[][], x: number, y: number) {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [ax, ay] = ring[i]
    const [bx, by] = ring[j]
    if ((ay > y) !== (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) inside = !inside
  }
  return inside
}

export function isInRoutingArea(data: Coverage, latitude: number, longitude: number) {
  const geometry = data.boundaries.features.find(f => f.properties.kind === 'routing')?.geometry
  if (!geometry) return false
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
  return polygons.some(([outer, ...holes]) => containsRing(outer, longitude, latitude) &&
    !holes.some(hole => containsRing(hole, longitude, latitude)))
}
