import { useQuery } from '@tanstack/react-query'
import { api } from './services/api'
import { Heading, Status } from './components'
import { panel } from './presentation'

export default function Diagnostics() {
  const query = useQuery({
    queryKey: ['diagnostics'],
    queryFn: () => api<{service: string; version: string; security: string}>('/admin/diagnostics'),
  })
  return <section className="space-y-5">
    <Heading title="Diagnóstico" description="Informações administrativas da aplicação para gestores de tráfego." />
    {query.isPending && <Status message="Consultando diagnóstico…" />}
    {query.error && <Status message={query.error.message} error retry={() => void query.refetch()} />}
    {query.data && <dl className={`${panel} grid gap-4 sm:grid-cols-3`}>
      <div><dt className="text-slate-300">Serviço</dt><dd>{query.data.service}</dd></div>
      <div><dt className="text-slate-300">Versão</dt><dd>{query.data.version}</dd></div>
      <div><dt className="text-slate-300">Autorização</dt><dd>{query.data.security}</dd></div>
    </dl>}
  </section>
}
