import type { LatLngTuple } from 'leaflet'
import type { Metrics } from './services/api'

export const panel = 'rounded-2xl border border-slate-800 bg-slate-900/90 p-5'
export const button = 'inline-flex items-center justify-center gap-2 rounded-xl bg-teal-300 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-teal-200'
export const secondary = 'inline-flex items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2.5 text-sm hover:bg-slate-800'
export const field = 'rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100'
export const metricFields = [
  { key: 'avg_speed_kph', label: 'Velocidade média', unit: ' km/h', color: '#5eead4' },
  { key: 'avg_occupancy_pct', label: 'Ocupação média', unit: '%', color: '#93c5fd' },
  { key: 'avg_intensity', label: 'Intensidade média', unit: ' veíc./5 min', color: '#c4b5fd' },
  { key: 'congestion_pct', label: 'Congestionamento', unit: '%', color: '#fda4af' },
] as const satisfies readonly { key: keyof Metrics; label: string; unit: string; color: string }[]

export function formatNumber(value: number | null | undefined, unit = '') {
  return value == null ? '—' : value.toLocaleString('pt-BR', { maximumFractionDigits: 2 }) + unit
}

export function formatDate(timestamp?: string) {
  if (!timestamp) return 'Indisponível'
  return new Date(timestamp).toLocaleString('pt-BR', { timeZone: 'America/Fortaleza' })
}

export function mapPosition(coordinates: number[]): LatLngTuple {
  return [coordinates[1], coordinates[0]]
}

export const corridorLabels: Record<string, string> = {
  'salgado-filho': 'Av. Senador Salgado Filho',
  prudente: 'Av. Prudente de Morais',
  'nevaldo-rocha': 'Av. Nevaldo Rocha',
  'antonio-basilio': 'Av. Antônio Basílio',
  'romualdo-galvao': 'Av. Romualdo Galvão',
}
