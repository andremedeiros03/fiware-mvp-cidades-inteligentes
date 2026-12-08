export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}
export interface Identity { id: string; username: string; roles: string[]; csrf_token: string }
export interface Metrics {
  avg_speed_kph: number | null
  avg_occupancy_pct: number | null
  avg_intensity: number | null
  congestion_pct: number | null
}
export interface Corridor extends Metrics { corridor: string; road_name: string; total_sensors: number }
export interface Current extends Metrics {
  total_sensors: number
  expected_sensors: number
  total_corridors: number
  synchronized_snapshot: boolean
  observation_timestamps: string[]
  ok: boolean
  corridors: Corridor[]
}
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch('/api' + path, { ...init, credentials: 'same-origin', cache: 'no-store' })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = typeof body?.detail === 'string' ? body.detail : `HTTP ${response.status}`
    throw new ApiError(response.status, detail)
  }
  return response.json() as Promise<T>
}
export const login = () => { window.location.assign('http://localhost:8000/auth/login') }
export const logout = (csrf: string) => api<{session_closed: boolean; revocation_confirmed: boolean}>('/auth/logout', {method:'POST', headers:{'X-CSRF-Token':csrf}})
export function post<T>(path: string, csrf: string, body: object) {
  return api<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
    body: JSON.stringify(body),
  })
}
