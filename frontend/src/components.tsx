import type { ReactNode } from 'react'
import { panel, secondary } from './presentation'

export function Heading({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="flex flex-wrap items-end justify-between gap-4">
    <div><h1 className="text-3xl font-bold tracking-tight sm:text-4xl">{title}</h1>
      <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-300">{description}</p></div>
    {action}
  </div>
}

export function Status({ message, error, retry }: { message: string; error?: boolean; retry?: () => void }) {
  return <div className={`${panel} text-sm ${error ? 'text-amber-200' : 'text-slate-300'}`} role={error ? 'alert' : 'status'}>
    <p>{message}</p>
    {retry && <button type="button" className={`${secondary} mt-3`} onClick={retry}>Tentar novamente</button>}
  </div>
}
