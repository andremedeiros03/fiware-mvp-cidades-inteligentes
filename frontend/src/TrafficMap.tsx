import { useQuery } from '@tanstack/react-query'
import type { FeatureCollection, LineString, Point } from 'geojson'
import { useState, type ReactNode } from 'react'
import { CircleMarker, GeoJSON, MapContainer, Polyline, Popup, TileLayer } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { api } from './services/api'
import { Heading, Status } from './components'
import { corridorLabels, field, formatDate, formatNumber, mapPosition, panel, secondary } from './presentation'
import { CoverageLayers, CoveragePanel } from './Coverage'
import { boundaryColors, useCoverage } from './coverageData'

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
  corridor: string
  neighborhood?: string | null
}
interface Observation {
  segment_id: string
  speed_kph: number | null
  occupancy: number | null
  intensity: number | null
  congested: boolean | null
  observed_at: string | null
}
interface Signal { id: string; corridor: string; road_segment_id: string; neighborhood?: string | null; osm_tagged_signal: boolean }
const trafficColors = { congested: '#fb7185', free: '#2dd4bf', unknown: '#94a3b8', signal: '#facc15' }

function trafficCondition(observation?: Observation) {
  if (observation?.congested === true) return { color: trafficColors.congested, label: 'Congestionado' }
  if (observation?.congested === false) return { color: trafficColors.free, label: 'Sem congestionamento' }
  return { color: trafficColors.unknown, label: 'Sem classificação' }
}

export default function TrafficMap() {
  const coverage = useCoverage()
  const jurisdictions = useQuery({
    queryKey: ['segment-jurisdictions'],
    queryFn: () => api<Record<string, {municipality: string | null; length_m: number}[]>>('/traffic/current?view=jurisdictions'),
    enabled: coverage.data?.version === 'zona-sul-v1',
  })
  const locationLabel = (id: string) => jurisdictions.data?.[id]?.map(part =>
    `${part.municipality ?? 'Limite não classificado'} · ${formatNumber(part.length_m, ' m')}`).join(' / ')
  const [visible, setVisible] = useState({ area: true, corridors: true, segments: true, sensors: true, signals: true })
  const [neighborhood, setNeighborhood] = useState('')
  const [corridor, setCorridor] = useState('')
  const [focus, setFocus] = useState(0)
  const segments = useQuery({ queryKey: ['segments'], queryFn: () => api<{segments: Segment[]}>('/traffic/current?view=segments') })
  const corridors = useQuery({ queryKey: ['corridors'], queryFn: () => api<FeatureCollection<LineString, {corridor: string; neighborhood?: string | null}>>('/traffic/current?view=corridors') })
  const signals = useQuery({ queryKey: ['signals'], queryFn: () => api<FeatureCollection<Point, Signal>>('/traffic/current?view=signals') })
  const snapshot = useQuery({ queryKey: ['snapshot'], queryFn: () => api<{observations: Observation[]}>('/traffic/current') })
  const observations = new Map(snapshot.data?.observations.map(observation => [observation.segment_id, observation]))
  const included = (item: {corridor: string; neighborhood?: string | null}) =>
    (!corridor || item.corridor === corridor) && (!neighborhood || item.neighborhood === neighborhood)
  const filteredCorridors: FeatureCollection<LineString> = {
    type: 'FeatureCollection', features: corridors.data?.features.filter(f => included(f.properties)) ?? [],
  }
  const layers = [
    { name: 'Segmentos e sensores', query: segments, count: segments.data?.segments.length },
    { name: 'Corredores', query: corridors, count: corridors.data?.features.length },
    { name: 'Semáforos virtuais', query: signals, count: signals.data?.features.length },
    { name: 'Condições de tráfego', query: snapshot, count: snapshot.data?.observations.length },
  ]

  return <section className="space-y-5">
    <Heading title="Mapa de Natal" description="Rede viária, sensores simulados e semáforos virtuais. As cores dos segmentos acompanham a classificação do snapshot do Orion-LD." />
    {coverage.isPending && <Status message="Carregando limites e métricas da cobertura…" />}
    {coverage.error && <Status message={coverage.error.message} error retry={() => void coverage.refetch()} />}
    {coverage.data && <CoveragePanel data={coverage.data} />}
    <div className={`${panel} flex flex-wrap items-end gap-4`}>
      <label className="grid gap-1 text-sm">Bairro<select className={field} value={neighborhood} onChange={event => setNeighborhood(event.target.value)}>
        <option value="">Todos os bairros</option>{coverage.data?.neighborhoods.map(name => <option key={name}>{name}</option>)}
      </select></label>
      <label className="grid gap-1 text-sm">Corredor<select className={field} value={corridor} onChange={event => setCorridor(event.target.value)}>
        <option value="">Todos os corredores</option>{Object.entries(coverage.data?.corridors ?? corridorLabels).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select></label>
      <button type="button" className={secondary} disabled={!coverage.data} onClick={() => { setNeighborhood(''); setFocus(focus + 1) }}>Centralizar cobertura</button>
      <fieldset className="flex w-full flex-wrap gap-3 text-sm"><legend className="mb-2">Camadas</legend>
        {([
          ['area', 'Áreas de cobertura'], ['corridors', 'Corredores'], ['segments', 'Segmentos'],
          ['sensors', 'Sensores'], ['signals', 'Semáforos'],
        ] as const).map(([key, label]) => <label key={key} className="flex items-center gap-1">
          <input type="checkbox" checked={visible[key]} onChange={event => setVisible({ ...visible, [key]: event.target.checked })} />{label}
        </label>)}
      </fieldset>
    </div>
    <BaseMap label="Mapa dos corredores monitorados">
      {coverage.data && <CoverageLayers data={coverage.data} visible={visible.area} neighborhood={neighborhood} focus={focus} />}
      {visible.corridors && corridors.data && <GeoJSON key={`${corridor}|${neighborhood}`}
        data={filteredCorridors}
        style={{ color: '#818cf8', weight: 10, opacity: 0.65 }} />}
      {visible.segments && segments.data?.segments.filter(included).map(segment => {
        const observation = observations.get(segment.id)
        const condition = trafficCondition(observation)
        return <Polyline key={segment.id} positions={segment.geometry.coordinates.map(mapPosition)}
          pathOptions={{ color: condition.color, weight: 5 }}>
          <Popup><strong>{segment.name}</strong><br />Segmento {segment.id}<br />
            {locationLabel(segment.id) && <>{locationLabel(segment.id)}<br /></>}
            {formatNumber(segment.length_m, ' m')} · {condition.label}</Popup>
        </Polyline>
      })}
      {visible.sensors && segments.data?.segments.filter(included).map(segment => {
        const observation = observations.get(segment.id)
        const condition = trafficCondition(observation)
        return <CircleMarker key={segment.sensor_id} center={mapPosition(segment.sensor_location)} radius={7}
          pathOptions={{ color: condition.color, fillColor: '#f8fafc', fillOpacity: 1, weight: 3 }}>
          <Popup><strong>{segment.name}</strong><br />Sensor {segment.sensor_id}<br />
            {locationLabel(segment.id) && <>{locationLabel(segment.id)}<br /></>}
            {condition.label}<br />Velocidade {formatNumber(observation?.speed_kph, ' km/h')}<br />
            Ocupação {formatNumber(observation?.occupancy == null ? null : observation.occupancy * 100, '%')}<br />
            Intensidade {formatNumber(observation?.intensity, ' veíc./5 min')}<br />
            Observado em {formatDate(observation?.observed_at ?? undefined)}</Popup>
        </CircleMarker>
      })}
      {visible.signals && signals.data?.features.filter(f => included(f.properties)).map(signal => <CircleMarker key={signal.properties.id}
        center={mapPosition(signal.geometry.coordinates)} radius={5}
        pathOptions={{ color: '#0f172a', fillColor: trafficColors.signal, fillOpacity: 1, weight: 1 }}>
        <Popup><strong>Semáforo virtual</strong><br />{signal.properties.id}<br />
          {coverage.data?.corridors[signal.properties.corridor] ?? corridorLabels[signal.properties.corridor] ?? signal.properties.corridor}<br />
          {signal.properties.osm_tagged_signal ? 'Local com semáforo catalogado no OSM' : 'Cruzamento escolhido para a simulação'}<br />
          Segmento {signal.properties.road_segment_id}</Popup>
      </CircleMarker>)}
    </BaseMap>
    <ul className={`${panel} flex flex-wrap gap-x-6 gap-y-3 text-sm`}>
      {[['Limite administrativo', boundaryColors.administrative], ['Área técnica de roteamento', boundaryColors.routing],
        ['Corredor monitorado', '#818cf8'], ['Sem congestionamento', trafficColors.free], ['Congestionado', trafficColors.congested],
        ['Sem classificação', trafficColors.unknown], ['Sensor simulado', '#f8fafc'], ['Semáforo virtual', trafficColors.signal]].map(([label, color]) =>
        <li key={label} className="flex items-center gap-2"><span className="h-3 w-3 rounded-full" style={{ background: color }} />{label}</li>)}
    </ul>
    {layers.map(({ name, query, count }) => query.isPending ?
      <Status key={name} message={`Carregando ${name.toLowerCase()}…`} /> : query.error ?
        <Status key={name} message={`${name} · ${query.error.message}`} error retry={() => void query.refetch()} /> :
        count === 0 && <Status key={name} message={`${name} · Nenhum dado disponível.`} />)}
  </section>
}
