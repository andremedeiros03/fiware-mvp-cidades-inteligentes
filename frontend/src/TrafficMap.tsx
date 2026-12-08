import { useQuery } from '@tanstack/react-query'
import type { FeatureCollection, LineString, Point } from 'geojson'
import type { ReactNode } from 'react'
import { CircleMarker, GeoJSON, MapContainer, Polyline, Popup, TileLayer } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { api } from './services/api'
import { Heading, Status } from './components'
import { corridorLabels, formatDate, formatNumber, mapPosition, panel } from './presentation'

export function BaseMap({ children, label }: { children: ReactNode; label: string }) {
  return <div role="region" aria-label={label} className="isolate overflow-hidden rounded-2xl border border-slate-700">
    <MapContainer center={[-5.819, -35.209]} zoom={14} scrollWheelZoom={false} className="traffic-map">
      <TileLayer attribution={'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" maxZoom={19} />
      {children}
    </MapContainer>
  </div>
}

interface Segment {
  id: string
  sensor_id: string
  name: string
  length_m: number
  geometry: LineString
  sensor_location: number[]
}
interface Observation {
  segment_id: string
  speed_kph: number | null
  occupancy: number | null
  intensity: number | null
  congested: boolean | null
  observed_at: string | null
}
interface Signal { id: string; corridor: string; road_segment_id: string }
const trafficColors = { congested: '#fb7185', free: '#2dd4bf', unknown: '#94a3b8', signal: '#facc15' }

function trafficCondition(observation?: Observation) {
  if (observation?.congested === true) return { color: trafficColors.congested, label: 'Congestionado' }
  if (observation?.congested === false) return { color: trafficColors.free, label: 'Sem congestionamento' }
  return { color: trafficColors.unknown, label: 'Sem classificação' }
}

export default function TrafficMap() {
  const segments = useQuery({ queryKey: ['segments'], queryFn: () => api<{segments: Segment[]}>('/traffic/current?view=segments') })
  const corridors = useQuery({ queryKey: ['corridors'], queryFn: () => api<FeatureCollection<LineString>>('/traffic/current?view=corridors') })
  const signals = useQuery({ queryKey: ['signals'], queryFn: () => api<FeatureCollection<Point, Signal>>('/traffic/current?view=signals') })
  const snapshot = useQuery({ queryKey: ['snapshot'], queryFn: () => api<{observations: Observation[]}>('/traffic/current') })
  const observations = new Map(snapshot.data?.observations.map(observation => [observation.segment_id, observation]))
  const layers = [
    { name: 'Segmentos e sensores', query: segments, count: segments.data?.segments.length },
    { name: 'Corredores', query: corridors, count: corridors.data?.features.length },
    { name: 'Semáforos virtuais', query: signals, count: signals.data?.features.length },
    { name: 'Condições de tráfego', query: snapshot, count: snapshot.data?.observations.length },
  ]

  return <section className="space-y-5">
    <Heading title="Mapa de Natal" description="Rede piloto, sensores simulados e semáforos virtuais. As cores dos segmentos acompanham a classificação do snapshot do Orion-LD." />
    <BaseMap label="Mapa dos corredores monitorados">
      {corridors.data && <GeoJSON data={corridors.data} style={{ color: '#60a5fa', weight: 10, opacity: 0.65 }} />}
      {segments.data?.segments.map(segment => {
        const observation = observations.get(segment.id)
        const condition = trafficCondition(observation)
        return <Polyline key={segment.id} positions={segment.geometry.coordinates.map(mapPosition)}
          pathOptions={{ color: condition.color, weight: 5 }}>
          <Popup><strong>{segment.name}</strong><br />Segmento {segment.id}<br />
            {formatNumber(segment.length_m, ' m')} · {condition.label}</Popup>
        </Polyline>
      })}
      {segments.data?.segments.map(segment => {
        const observation = observations.get(segment.id)
        const condition = trafficCondition(observation)
        return <CircleMarker key={segment.sensor_id} center={mapPosition(segment.sensor_location)} radius={7}
          pathOptions={{ color: '#0f172a', fillColor: condition.color, fillOpacity: 1, weight: 2 }}>
          <Popup><strong>{segment.name}</strong><br />Sensor {segment.sensor_id}<br />
            {condition.label}<br />Velocidade {formatNumber(observation?.speed_kph, ' km/h')}<br />
            Ocupação {formatNumber(observation?.occupancy == null ? null : observation.occupancy * 100, '%')}<br />
            Intensidade {formatNumber(observation?.intensity, ' veíc./5 min')}<br />
            Observado em {formatDate(observation?.observed_at ?? undefined)}</Popup>
        </CircleMarker>
      })}
      {signals.data?.features.map(signal => <CircleMarker key={signal.properties.id}
        center={mapPosition(signal.geometry.coordinates)} radius={5}
        pathOptions={{ color: '#0f172a', fillColor: trafficColors.signal, fillOpacity: 1, weight: 1 }}>
        <Popup><strong>Semáforo virtual</strong><br />{signal.properties.id}<br />
          {corridorLabels[signal.properties.corridor] ?? signal.properties.corridor}<br />
          Segmento {signal.properties.road_segment_id}</Popup>
      </CircleMarker>)}
    </BaseMap>
    <ul className={`${panel} flex flex-wrap gap-x-6 gap-y-3 text-sm`}>
      {[['Corredor', '#60a5fa'], ['Sem congestionamento', trafficColors.free], ['Congestionado', trafficColors.congested],
        ['Sem classificação', trafficColors.unknown], ['Semáforo virtual', trafficColors.signal]].map(([label, color]) =>
        <li key={label} className="flex items-center gap-2"><span className="h-3 w-3 rounded-full" style={{ background: color }} />{label}</li>)}
    </ul>
    {layers.map(({ name, query, count }) => query.isPending ?
      <Status key={name} message={`Carregando ${name.toLowerCase()}…`} /> : query.error ?
        <Status key={name} message={`${name} · ${query.error.message}`} error retry={() => void query.refetch()} /> :
        count === 0 && <Status key={name} message={`${name} · Nenhum dado disponível.`} />)}
  </section>
}
