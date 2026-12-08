import { lazy, Suspense, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { NavLink, Route, Routes } from 'react-router-dom'
import { Activity, ArrowRight, BarChart3, Bot, LayoutDashboard, LogOut, Map, Route as RouteIcon, ShieldCheck, TrafficCone } from 'lucide-react'
import { api, ApiError, login, logout, type Identity } from './services/api'
import { Status } from './components'
import { button, panel, secondary } from './presentation'
import Dashboard from './Dashboard'
import Diagnostics from './Diagnostics'

const TrafficMap = lazy(() => import('./TrafficMap'))
const SmartRoutes = lazy(() => import('./SmartRoutes'))
const History = lazy(() => import('./History'))
const Assistant = lazy(() => import('./Assistant'))
const navigation = [
  { to: '/', label: 'Visão geral', icon: LayoutDashboard },
  { to: '/mapa', label: 'Mapa de Natal', icon: Map },
  { to: '/rotas', label: 'Rotas inteligentes', icon: RouteIcon },
  { to: '/historico', label: 'Análises históricas', icon: BarChart3 },
  { to: '/assistente', label: 'Assistente de IA', icon: Bot },
]

function Brand() {
  return <div className="flex items-center gap-3">
    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-teal-300/10 text-teal-200"><TrafficCone size={24} /></span>
    <div><p className="font-bold">Natal Smart Traffic</p><p className="text-xs text-slate-400">UFRN / IMD</p></div>
  </div>
}

export default function App() {
  const cache = useQueryClient()
  const session = useQuery({
    queryKey: ['session'],
    queryFn: () => api<Identity>('/auth/me').catch(error => {
      if (error instanceof ApiError && error.status === 401) return null
      throw error
    }),
    refetchInterval: 60000,
  })
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const identity = session.data

  async function leave() {
    if (!identity) return
    setBusy(true)
    setNotice('')
    try {
      const result = await logout(identity.csrf_token)
      await cache.cancelQueries()
      cache.setQueryData(['session'], null)
      cache.removeQueries({ predicate: query => query.queryKey[0] !== 'session' })
      setNotice(result.revocation_confirmed ? 'Sessão encerrada. Você pode entrar com outra conta.' :
        'Sessão do navegador encerrada. A revogação no Keyrock ficou sem confirmação.')
    } catch {
      setNotice('Falha ao encerrar a sessão. Tente novamente.')
    } finally {
      setBusy(false)
    }
  }

  if (session.isPending || session.isError || !identity) {
    return <main className="grid min-h-screen place-items-center bg-[radial-gradient(ellipse_at_top,#123443,transparent_65%)] p-6">
      <section className={`${panel} w-full max-w-md shadow-2xl sm:p-8`}>
        <Brand />
        <h1 className="mt-8 text-3xl font-bold tracking-tight">Mobilidade urbana em Natal</h1>
        <p className="mt-3 text-sm leading-relaxed text-slate-300">Acesse o monitoramento da simulação, compare percursos e explore os dados históricos da região piloto.</p>
        <div className="mt-6 border-t border-slate-800 pt-6">
          {session.isPending ? <p role="status">Verificando sessão…</p> : session.isError ?
            <Status message="Falha ao verificar a sessão no FastAPI e Keyrock." error retry={() => void session.refetch()} /> :
            <button className={`${button} w-full`} onClick={login}>Entrar com Keyrock <ArrowRight size={18} /></button>}
          {notice && <p role="status" className="mt-4 text-sm text-slate-300">{notice}</p>}
        </div>
      </section>
    </main>
  }

  const manager = identity.roles.includes('traffic_manager')
  const links = manager ? [...navigation, { to: '/diagnostico', label: 'Diagnóstico', icon: ShieldCheck }] : navigation
  return <div className="min-h-screen lg:grid lg:grid-cols-[235px_minmax(0,1fr)]">
    <aside className="border-b border-slate-800 bg-slate-950 px-4 py-5 lg:border-r lg:px-5">
      <Brand />
      <nav aria-label="Navegação principal" className="mt-5 flex flex-wrap gap-1 lg:sticky lg:top-6 lg:mt-8 lg:flex-col">
        {links.map(item => <NavLink key={item.to} to={item.to} end={item.to === '/'}
          className={({ isActive }) => `flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm ${isActive ?
            'bg-teal-300/10 font-semibold text-teal-200' : 'text-slate-300 hover:bg-slate-900'}`}>
          <item.icon size={17} />{item.label}
        </NavLink>)}
      </nav>
    </aside>
    <div className="min-w-0">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-4 py-4 sm:px-8">
        <span className="flex items-center gap-2 text-sm text-slate-300"><Activity size={16} className="text-teal-300" /> Dados sintéticos · demonstração acadêmica</span>
        <div className="flex flex-wrap items-center gap-3">
          <div><p className="text-sm font-semibold">{identity.username}</p><p className="text-xs text-slate-300">{manager ? 'Gestor de tráfego' : identity.roles.includes('citizen') ? 'Cidadão' : identity.roles.join(', ')}</p></div>
          <button className={secondary} onClick={() => void leave()} disabled={busy}><LogOut size={16} /> Sair</button>
        </div>
      </header>
      <main className="mx-auto max-w-[1450px] p-4 sm:p-8" key={identity.id}>
        {notice && <p role="status" className="mb-4 text-sm text-amber-200">{notice}</p>}
        <Suspense fallback={<Status message="Carregando módulo…" />}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/mapa" element={<TrafficMap />} />
            <Route path="/rotas" element={<SmartRoutes csrf={identity.csrf_token} />} />
            <Route path="/historico" element={<History />} />
            <Route path="/assistente" element={<Assistant csrf={identity.csrf_token} />} />
            <Route path="/diagnostico" element={manager ? <Diagnostics /> : <Status message="Diagnóstico disponível para gestores de tráfego." error />} />
            <Route path="*" element={<Status message="Página não encontrada." />} />
          </Routes>
        </Suspense>
      </main>
    </div>
  </div>
}
