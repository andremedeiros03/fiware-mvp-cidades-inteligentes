import { geoJSON } from 'leaflet'
import { useEffect } from 'react'
import { GeoJSON, useMap } from 'react-leaflet'
import { formatNumber, panel } from './presentation'
import { boundaryColors, type Coverage } from './coverageData'

export function CoverageLayers({ data, visible = true, neighborhood = '', focus = 0, autoFit = true }: {
  data: Coverage; visible?: boolean; neighborhood?: string; focus?: number; autoFit?: boolean
}) {
  const map = useMap()
  useEffect(() => {
    if (!autoFit) return
    const target = data.boundaries.features.find(f => neighborhood ? f.properties.name === neighborhood : f.properties.kind === 'routing')
    if (target) map.fitBounds(geoJSON(target).getBounds(), { padding: [20, 20] })
  }, [data, map, neighborhood, focus, autoFit])
  if (!visible) return null
  return <>{data.boundaries.features.filter(f => f.properties.kind !== 'neighborhood' || f.properties.name === neighborhood)
    .map(f => <GeoJSON key={f.properties.name ?? f.properties.kind} data={f}
      interactive={false} style={{ color: boundaryColors[f.properties.kind], weight: 2, fillOpacity: 0.09,
        dashArray: f.properties.kind === 'administrative' ? '9 6' : undefined }} />)}</>
}

export function CoveragePanel({ data }: { data: Coverage }) {
  const metrics = [
    ['Corredores', Object.keys(data.corridors).length], ['Sensores simulados', data.sensors], ['Semáforos virtuais', data.signals],
    ['Nós', data.nodes], ['Arestas direcionadas', data.edges], ['Malha direcionada', formatNumber(data.network_length_m / 1000, ' km')],
    ['Extensão monitorada', formatNumber(data.monitored_length_m / 1000, ' km')], ['Cobertura por extensão', formatNumber(data.monitored_pct, '%')],
  ]
  return <section className={panel}>
    <h2 className="text-lg font-semibold">{data.region}</h2>
    {data.neighborhoods.length > 0 && <p className="mt-1 text-sm text-slate-300">{data.neighborhoods.join(' · ')}</p>}
    <dl className="my-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
      {metrics.map(([label, value]) => <div key={label}><dt className="text-xs text-slate-300">{label}</dt><dd className="font-semibold text-teal-200">{value}</dd></div>)}
    </dl>
    <p className="text-xs text-slate-300">Inventário {data.version} · {new Date(data.generated_at).toLocaleDateString('pt-BR', { timeZone: 'America/Fortaleza' })}.
      Cobertura por extensão = soma dos trechos monitorados dividida pela extensão das arestas direcionadas do grafo.
      Vias sem observação usam velocidades e pesos de referência.</p>
  </section>
}
