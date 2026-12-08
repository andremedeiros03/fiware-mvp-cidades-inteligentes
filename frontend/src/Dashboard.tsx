import { useQuery } from '@tanstack/react-query'
import { api, type Current } from './services/api'
import { Heading, Status } from './components'
import { formatDate, formatNumber, metricFields, panel, secondary } from './presentation'

export default function Dashboard() {
  const query = useQuery({ queryKey: ['current'], queryFn: () => api<Current>('/analytics/current') })
  const data = query.data
  const refresh = () => void query.refetch()
  return <section className="space-y-5">
    <Heading title="Visão geral" description="Indicadores do último snapshot da simulação no Orion-LD."
      action={<button className={secondary} onClick={refresh} disabled={query.isFetching}>Atualizar</button>} />
    {query.isPending && <Status message="Consultando o Orion-LD…" />}
    {query.error && <Status message={query.error.message} error retry={refresh} />}
    {data && <>
      <div className={`${panel} flex flex-wrap justify-between gap-3 text-sm`}>
        <p>Última observação <strong className="ml-2 text-teal-200">{formatDate(data.observation_timestamps.at(-1))}</strong> · Fortaleza</p>
        <p>{data.ok && data.synchronized_snapshot ? 'Snapshot sincronizado' : 'Snapshot incompleto ou não sincronizado'}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {[...metricFields.map(metric => ({
          label: metric.label, value: formatNumber(data[metric.key], metric.unit), color: metric.color,
        })), { label: 'Sensores com observação', value: `${data.total_sensors} / ${data.expected_sensors}`, color: '#e2e8f0' },
        { label: 'Corredores observados', value: data.total_corridors, color: '#e2e8f0' }].map(metric =>
          <div className={panel} key={metric.label}>
            <p className="text-sm text-slate-300">{metric.label}</p>
            <p className="mt-3 text-2xl font-semibold tabular-nums" style={{ color: metric.color }}>{metric.value}</p>
          </div>)}
      </div>
      {data.corridors.length === 0 ? <Status message="Nenhum corredor retornou observações." /> :
        <div className={panel}><h2 className="mb-3 text-lg font-semibold">Condições por corredor</h2>
          <div className="overflow-x-auto" tabIndex={0} aria-label="Tabela de condições por corredor">
            <table className="w-full min-w-[730px] text-left text-sm">
              <thead className="text-slate-300"><tr>
                {['Corredor', 'Sensores', ...metricFields.map(metric => metric.label)].map(label =>
                  <th scope="col" key={label} className="py-3 pr-4 font-medium">{label}</th>)}
              </tr></thead>
              <tbody>{data.corridors.map(corridor => <tr key={corridor.corridor} className="border-t border-slate-800">
                <th scope="row" className="py-4 pr-4 font-medium">{corridor.road_name}</th>
                <td>{corridor.total_sensors}</td>
                {metricFields.map(metric => <td key={metric.key}>{formatNumber(corridor[metric.key], metric.unit)}</td>)}
              </tr>)}</tbody>
            </table>
          </div>
        </div>}
    </>}
  </section>
}
