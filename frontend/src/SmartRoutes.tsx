import { useMutation } from '@tanstack/react-query'
import type { FeatureCollection, LineString } from 'geojson'
import { geoJSON } from 'leaflet'
import { useEffect, useState, type FormEvent } from 'react'
import { CircleMarker, Polyline, Popup, useMap, useMapEvents } from 'react-leaflet'
import { api, post } from './services/api'
import { Heading, Status } from './components'
import { button, field, formatDate, formatNumber, mapPosition, panel, secondary } from './presentation'
import { BaseMap } from './TrafficMap'
import { CoverageLayers } from './Coverage'
import { isInRoutingArea, useCoverage } from './coverageData'

interface Point { latitude: number; longitude: number; snap_distance_m?: number }
interface RouteOption {
  distance_m: number
  reference_time_min: number
  dynamic_time_min: number
  dynamic_time_s: number
  monitored_distance_pct: number
  monitored_distance_m?: number
  geojson: FeatureCollection<LineString>
}
interface Comparison {
  source: string
  origin: Point
  destination: Point
  observation_timestamps: string[]
  time_saved_s: number
  time_saved_pct?: number | null
  route_changed: boolean
  routes: Record<RouteKey, RouteOption>
}
type RouteKey = 'shortest' | 'reference' | 'dynamic'
const alternatives = [
  { key: 'shortest', label: 'Menor distância', color: '#fbbf24', dash: '2 8', weight: 8 },
  { key: 'reference', label: 'Rota de referência', color: '#60a5fa', dash: '10 7', weight: 6 },
  { key: 'dynamic', label: 'Rota dinâmica', color: '#2dd4bf', dash: undefined, weight: 4 },
] as const
const pointLabels = { origin: 'Origem', destination: 'Destino' }
type Endpoint = keyof typeof pointLabels

function RouteMapEvents({ result, pick }: { result?: Comparison; pick: (point: Point) => void }) {
  const map = useMap()
  useMapEvents({ click: event => pick({ latitude: event.latlng.lat, longitude: event.latlng.lng }) })
  useEffect(() => {
    if (!result) return
    const bounds = geoJSON(result.routes.dynamic.geojson).getBounds()
    alternatives.forEach(({ key }) => {
      const routeBounds = geoJSON(result.routes[key].geojson).getBounds()
      if (routeBounds.isValid()) bounds.extend(routeBounds)
    })
    bounds.extend([result.origin.latitude, result.origin.longitude])
    bounds.extend([result.destination.latitude, result.destination.longitude])
    map.fitBounds(bounds, { padding: [24, 24], maxZoom: 16 })
  }, [map, result])
  return null
}

function pointText(point: Point) {
  return `${point.latitude.toFixed(6)}, ${point.longitude.toFixed(6)}`
}

function parsePoint(text: string): Point | undefined {
  const pieces = text.split(',').map(piece => piece.trim())
  if (pieces.length !== 2 || pieces.some(piece => !piece)) return
  const [latitude, longitude] = pieces.map(Number)
  if (Number.isFinite(latitude) && Math.abs(latitude) <= 90 && Number.isFinite(longitude) && Math.abs(longitude) <= 180) {
    return { latitude, longitude }
  }
}

export default function SmartRoutes({ csrf }: { csrf: string }) {
  const coverage = useCoverage()
  const [target, setTarget] = useState<Endpoint>('origin')
  const [coordinates, setCoordinates] = useState({ origin: '', destination: '' })
  const [validation, setValidation] = useState('')
  const [selected, setSelected] = useState<RouteKey | 'all'>('all')
  const comparison = useMutation({
    mutationFn: (points: { origin: Point; destination: Point } | 'demo') => points === 'demo'
      ? api<Comparison>('/demo/historical-route')
      : post<Comparison>('/routes/compare', csrf, points),
    onSuccess: (result, input) => {
      if (input === 'demo') setCoordinates({ origin: pointText(result.origin), destination: pointText(result.destination) })
      setSelected('all')
    },
  })
  const result = comparison.data
  const endpoints = Object.keys(pointLabels) as Endpoint[]
  function update(endpoint: Endpoint, text: string) {
    setCoordinates(previous => ({ ...previous, [endpoint]: text }))
    const point = parsePoint(text)
    setValidation(point && coverage.data && !isInRoutingArea(coverage.data, point.latitude, point.longitude)
      ? `${pointLabels[endpoint]} fora da área de roteamento. Selecione um ponto dentro da borda azul.` : '')
    comparison.reset()
  }
  function compare(event: FormEvent) {
    event.preventDefault()
    const origin = parsePoint(coordinates.origin)
    const destination = parsePoint(coordinates.destination)
    if (!origin || !destination) {
      setValidation('Selecione os dois pontos no mapa ou digite latitude, longitude em graus decimais.')
      return
    }
    if (coverage.data && [origin, destination].some(point => !isInRoutingArea(coverage.data!, point.latitude, point.longitude))) {
      setValidation('Origem e destino devem estar dentro da borda azul da área de roteamento.')
      return
    }
    setValidation('')
    comparison.mutate({ origin, destination })
  }

  return <section className="space-y-5">
    <Heading title="Rotas inteligentes" description="Compare três percursos na região piloto. Os tempos são estimados com base em tráfego simulado e nas velocidades de referência das vias." />
    <form onSubmit={compare} className={`${panel} space-y-4`}>
      <fieldset disabled={comparison.isPending} className="grid gap-3 sm:grid-cols-2">
        <legend className="mb-3 text-sm text-slate-300">Escolha o ponto a marcar no mapa ou informe latitude, longitude.</legend>
        {endpoints.map(endpoint => <div key={endpoint} className="flex flex-wrap items-end gap-2">
          <label className="grid flex-1 gap-1 text-sm" htmlFor={endpoint}>{pointLabels[endpoint]}
            <input id={endpoint} className={field} value={coordinates[endpoint]} onChange={event => update(endpoint, event.target.value)}
              placeholder="-5.820513, -35.207869" />
          </label>
          <button type="button" className={secondary} aria-pressed={target === endpoint} onClick={() => setTarget(endpoint)}>Marcar {pointLabels[endpoint].toLowerCase()}</button>
        </div>)}
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={comparison.isPending}>Comparar rotas</button>
        <button type="button" className={secondary} disabled={comparison.isPending} onClick={() => {
          setCoordinates({ origin: coordinates.destination, destination: coordinates.origin })
          setValidation('')
          comparison.reset()
        }}>Inverter origem e destino</button>
        <button type="button" className={secondary} disabled={comparison.isPending} onClick={() => {
          setCoordinates({ origin: '', destination: '' })
          setTarget('origin')
          setValidation('')
          comparison.reset()
        }}>Limpar seleção</button>
        <button type="button" className={secondary} disabled={comparison.isPending} onClick={() => {
          setValidation('')
          comparison.mutate('demo')
        }}>Usar coordenadas e resultado da demonstração</button>
      </div>
    </form>
    {validation && <Status message={validation} error />}
    {comparison.isPending && <Status message={comparison.variables === 'demo' ? 'Carregando evidência histórica…' : 'Calculando as três alternativas…'} />}
    {comparison.error && <Status message={comparison.error.message} error />}
    <BaseMap label="Mapa de seleção e comparação das rotas">
      {coverage.data && <CoverageLayers data={coverage.data} autoFit={!result} />}
      <RouteMapEvents result={result} pick={point => {
        if (comparison.isPending) return
        update(target, pointText(point))
        if (target === 'origin') setTarget('destination')
      }} />
      {result && alternatives.filter(item => selected === 'all' || item.key === selected).map(item =>
        <Polyline key={item.key} positions={result.routes[item.key].geojson.features.map(feature => feature.geometry.coordinates.map(mapPosition))}
          bubblingMouseEvents={false} pathOptions={{ color: item.color, weight: item.weight, dashArray: item.dash, lineCap: 'butt' }}>
          <Popup>{item.label}</Popup>
        </Polyline>)}
      {endpoints.map(endpoint => {
        const point = result?.[endpoint] ?? parsePoint(coordinates[endpoint])
        if (!point) return null
        return <CircleMarker key={endpoint} center={[point.latitude, point.longitude]} radius={7} bubblingMouseEvents={false}
          pathOptions={{ color: '#0f172a', fillColor: endpoint === 'origin' ? '#fff' : '#fda4af', fillOpacity: 1 }}>
          <Popup>{pointLabels[endpoint]}</Popup>
        </CircleMarker>
      })}
    </BaseMap>
    {result && <>
      <div className={panel}>
        <h2 className="text-lg font-semibold">{comparison.variables === 'demo' ? 'Demonstração histórica · evidência arquivada' : 'Resultado com o snapshot do Orion-LD'}</h2>
        <p className="mt-2 text-sm text-slate-300">{result.source} · {formatDate(result.observation_timestamps.at(-1))} · Fortaleza</p>
        <p className="mt-2 text-sm text-teal-200">Economia da dinâmica sobre a referência em condições simuladas <strong>{formatNumber(result.time_saved_s, ' s')}</strong>
          {result.routes.reference.dynamic_time_s > 0 && ` (${formatNumber(result.time_saved_pct ?? 100 * result.time_saved_s / result.routes.reference.dynamic_time_s, '%')})`}
          {' · '}{result.route_changed ? 'Houve mudança de trajeto' : 'Referência e dinâmica coincidem'}</p>
        {result.origin.snap_distance_m != null && <p className="mt-2 text-sm text-slate-300">Distância de ajuste ao nó viário
          {' · '}Origem {formatNumber(result.origin.snap_distance_m, ' m')}{' · '}Destino {formatNumber(result.destination.snap_distance_m, ' m')}</p>}
        <button type="button" className={`${secondary} mt-3`} aria-pressed={selected === 'all'} onClick={() => setSelected('all')}>Mostrar todas</button>
      </div>
      <div className="grid gap-3 lg:grid-cols-3">
        {alternatives.map(item => {
          const route = result.routes[item.key]
          return <article className={panel} key={item.key}>
            <h3 className="font-semibold" style={{ color: item.color }}>{item.label}</h3>
            <dl className="mt-3 space-y-2 text-sm">
              <div><dt className="text-slate-300">Distância</dt><dd>{formatNumber(route.distance_m / 1000, ' km')}</dd></div>
              <div><dt className="text-slate-300">Tempo estimado com tráfego</dt><dd>{formatNumber(route.dynamic_time_min, ' min')}</dd></div>
              <div><dt className="text-slate-300">Tempo em velocidade de referência</dt><dd>{formatNumber(route.reference_time_min, ' min')}</dd></div>
              <div><dt className="text-slate-300">Distância monitorada</dt><dd>{formatNumber(route.monitored_distance_m ?? route.distance_m * route.monitored_distance_pct / 100, ' m')} · {formatNumber(route.monitored_distance_pct, '%')}</dd></div>
            </dl>
            <button type="button" className={`${secondary} mt-3`} aria-pressed={selected === item.key}
              onClick={() => setSelected(item.key)}>Exibir no mapa</button>
          </article>
        })}
      </div>
    </>}
  </section>
}
