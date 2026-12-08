import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, type Metrics } from './services/api'
import { Heading, Status } from './components'
import { button, corridorLabels, field, formatNumber, metricFields, panel } from './presentation'

interface Bucket extends Metrics { period: string; total_observations: number }
interface HistoryResult {
  coverage_pct: number | null
  total_observations: number
  expected_observations: number
  missing_observations: number
  coverage_complete: boolean
  buckets: Bucket[]
}
interface Ranking extends HistoryResult {
  best_hours: string[]
  worst_hours: string[]
  excluded_hours: string[]
}
const demonstrationWeek = { start: '2026-11-27', end: '2026-12-03', corridor: '', neighborhood: '', scenario: 'piloto-v1' }
interface Scenario {
  id: string; label: string; start: string; end: string
  corridors: Record<string, string>; neighborhoods: string[]
}
type Filters = typeof demonstrationWeek
type Granularity = 'hourly' | 'daily'
const periodLabels: Record<string, string> = { weekday: 'Dias úteis', weekend: 'Fins de semana' }

function exclusiveDate(date: string) {
  const next = new Date(date + 'T00:00:00Z')
  next.setUTCDate(next.getUTCDate() + 1)
  return next.toISOString().slice(0, 10)
}

function Chart({ buckets, metric }: { buckets: Bucket[]; metric: typeof metricFields[number] }) {
  return <article className={panel}>
    <h2 className="mb-3 font-semibold">{metric.label}</h2>
    {buckets.every(bucket => bucket[metric.key] == null) ? <p className="text-sm text-slate-300">Indicador indisponível neste período.</p> :
      <div className="h-52 min-w-0">
        <ResponsiveContainer>
          <LineChart data={buckets} margin={{ left: 0, right: 12, top: 4, bottom: 4 }}>
            <CartesianGrid stroke="#273449" strokeDasharray="3 3" />
            <XAxis dataKey="period" tick={{ fill: '#cbd5e1', fontSize: 11 }} minTickGap={22} />
            <YAxis width={40} tick={{ fill: '#cbd5e1', fontSize: 11 }} />
            <Tooltip contentStyle={{ background: '#0f172a', borderColor: '#475569', color: '#e2e8f0' }}
              labelStyle={{ color: '#e2e8f0' }} itemStyle={{ color: '#e2e8f0' }}
              formatter={value => [formatNumber(typeof value === 'number' ? value : null, metric.unit), metric.label]} />
            <Line dataKey={metric.key} name={metric.label} type="linear" stroke={metric.color} strokeWidth={2} dot={{ r: 2 }} activeDot={{ r: 5 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>}
    {buckets.some(bucket => bucket[metric.key] != null) && <p className="mt-2 text-xs text-slate-400">Unidade {metric.unit.trim()}</p>}
  </article>
}

function MetricsTable({ buckets, comparison }: { buckets: Bucket[]; comparison?: boolean }) {
  return <div className="overflow-x-auto" tabIndex={0} aria-label="Tabela de indicadores históricos">
    <table className="w-full min-w-[650px] text-left text-sm">
      <thead><tr>{['Período', ...metricFields.map(metric => metric.label)].map(label =>
        <th scope="col" key={label} className="py-2 pr-3 font-medium text-slate-300">{label}</th>)}</tr></thead>
      <tbody>{buckets.map(bucket => <tr key={bucket.period} className="border-t border-slate-800">
        <th scope="row" className="py-3 pr-3 font-medium">{comparison ? periodLabels[bucket.period] : bucket.period}</th>
        {metricFields.map(metric => <td key={metric.key} className="pr-3">{formatNumber(bucket[metric.key], metric.unit)}</td>)}
      </tr>)}</tbody>
    </table>
  </div>
}

export default function History() {
  const [draft, setDraft] = useState<Filters>(demonstrationWeek)
  const [filters, setFilters] = useState<Filters>(demonstrationWeek)
  const [granularity, setGranularity] = useState<Granularity>('hourly')
  const [validation, setValidation] = useState('')
  const scenarios = useQuery({ queryKey: ['scenarios'], queryFn: () => api<Scenario[]>('/traffic/current?view=scenarios') })
  const chosen = scenarios.data?.find(item => item.id === draft.scenario)
  const params = new URLSearchParams({
    start: filters.start + 'T00:00:00-03:00',
    end: exclusiveDate(filters.end) + 'T00:00:00-03:00',
  })
  if (filters.corridor) params.set('corridor', filters.corridor)
  if (filters.neighborhood) params.set('neighborhood', filters.neighborhood)
  params.set('scenario', filters.scenario)
  const series = useQuery({
    queryKey: ['history', granularity, filters],
    queryFn: () => api<HistoryResult>(`/analytics/${granularity}?${params}`),
  })
  const ranking = useQuery({
    queryKey: ['best-period', filters],
    queryFn: () => api<Ranking>(`/analytics/best-period?${params}`),
  })
  const weekly = useQuery({
    queryKey: ['weekday-weekend', filters],
    queryFn: () => api<HistoryResult>(`/analytics/weekday-weekend?${params}`),
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!draft.start || !draft.end || draft.start > draft.end ||
      Date.parse(exclusiveDate(draft.end)) - Date.parse(draft.start) > 31 * 86400000) {
      setValidation('Escolha um intervalo válido de até 31 dias, incluindo a data final.')
      return
    }
    if (chosen && (draft.start < chosen.start || draft.end > chosen.end)) {
      setValidation(`Selecione datas entre ${chosen.start} e ${chosen.end} para este cenário.`)
      return
    }
    setValidation('')
    setFilters(draft)
  }

  return <section className="space-y-5">
    <Heading title="Análises históricas" description="O calendário pertence à simulação e pode conter datas futuras. As séries usam dateObserved no CrateDB, em America/Fortaleza (UTC−03:00)." />
    {scenarios.error && <Status message={scenarios.error.message} error retry={() => void scenarios.refetch()} />}
    <form className={`${panel} flex flex-wrap items-end gap-4`} onSubmit={submit}>
      <label className="grid gap-1 text-sm">Cenário<select className={field} value={draft.scenario} onChange={event => {
        const scenario = scenarios.data?.find(item => item.id === event.target.value)
        if (scenario) setDraft({ scenario: scenario.id, start: scenario.start, end: scenario.end, corridor: '', neighborhood: '' })
      }}>
        {(scenarios.data ?? [{ id: 'piloto-v1', label: 'Região piloto' }]).map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
      </select></label>
      <label className="grid gap-1 text-sm">Data inicial<input className={field} type="date" min={chosen?.start} max={chosen?.end} required
        value={draft.start} onChange={event => setDraft({ ...draft, start: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">Data final (inclusive)<input className={field} type="date" min={chosen?.start} max={chosen?.end} required
        value={draft.end} onChange={event => setDraft({ ...draft, end: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">Corredor<select className={field} value={draft.corridor} onChange={event => setDraft({ ...draft, corridor: event.target.value })}>
        <option value="">Todos os corredores</option>
        {Object.entries(chosen?.corridors ?? corridorLabels).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
      </select></label>
      {!!chosen?.neighborhoods.length && <label className="grid gap-1 text-sm">Bairro<select className={field} value={draft.neighborhood}
        onChange={event => setDraft({ ...draft, neighborhood: event.target.value })}>
        <option value="">Todos os bairros</option>{chosen.neighborhoods.map(name => <option key={name}>{name}</option>)}
      </select></label>}
      <button className={button}>Aplicar filtros</button>
    </form>
    {validation && <Status message={validation} error />}
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-sm text-slate-300">{scenarios.data?.find(item => item.id === filters.scenario)?.label ?? 'Região piloto'}
        {' · '}{filters.start} a {filters.end}{filters.neighborhood && ` · ${filters.neighborhood}`}</p>
      <label className="flex items-center gap-2 text-sm">Agrupar por <select className={field} value={granularity}
        onChange={event => setGranularity(event.target.value === 'daily' ? 'daily' : 'hourly')}>
        <option value="hourly">Hora do dia</option><option value="daily">Dia</option>
      </select></label>
    </div>
    {series.isPending && <Status message="Consultando a série histórica…" />}
    {series.error && <Status message={series.error.message} error retry={() => void series.refetch()} />}
    {series.data && <p className="text-sm text-slate-300" role="status">
      {formatNumber(series.data.total_observations)} de {formatNumber(series.data.expected_observations)} observações
      {' · '}Cobertura {formatNumber(series.data.coverage_pct, '%')}
      {!series.data.coverage_complete && ` · ${formatNumber(series.data.missing_observations)} ausentes`}
    </p>}
    {series.data && (series.data.total_observations === 0 ? <Status message="Nenhuma observação neste recorte." /> : <>
      <div className="grid gap-3 lg:grid-cols-2">
        {metricFields.map(metric => <Chart key={metric.key} buckets={series.data.buckets} metric={metric} />)}
      </div>
      <details className={panel}><summary className="cursor-pointer font-semibold">Consultar valores dos gráficos</summary>
        <MetricsTable buckets={series.data.buckets} />
      </details>
    </>)}
    <div className="grid gap-3 xl:grid-cols-[minmax(210px,1fr)_minmax(0,3fr)]">
      <section className={panel}>
        <h2 className="mb-3 text-lg font-semibold">Melhores horários</h2>
        {ranking.isPending && <p role="status">Calculando ranking…</p>}
        {ranking.error && <Status message={ranking.error.message} error retry={() => void ranking.refetch()} />}
        {ranking.data && (ranking.data.best_hours.length ? <dl className="grid gap-2 text-sm">
          <div><dt>Melhores</dt><dd className="font-semibold text-teal-200">{ranking.data.best_hours.join(', ')}</dd></div>
          <div><dt>Piores</dt><dd>{ranking.data.worst_hours.join(', ') || '—'}</dd></div>
          <div><dt>Excluídos por cobertura ou classificação</dt><dd>{ranking.data.excluded_hours.join(', ') || 'Nenhum'}</dd></div>
        </dl> : <p className="text-sm text-slate-300">Sem horas elegíveis para o ranking.</p>)}
      </section>
      <section className={panel}>
        <h2 className="mb-3 text-lg font-semibold">Dias úteis e fins de semana</h2>
        {weekly.isPending && <p role="status">Comparando os grupos…</p>}
        {weekly.error && <Status message={weekly.error.message} error retry={() => void weekly.refetch()} />}
        {weekly.data && (weekly.data.total_observations > 0 ? <MetricsTable buckets={weekly.data.buckets} comparison /> :
          <p className="text-sm text-slate-300">Nenhuma observação para comparar.</p>)}
      </section>
    </div>
  </section>
}
