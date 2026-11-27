import { useEffect, useState } from 'react'
import { Activity, Radio, ShieldAlert } from 'lucide-react'

type HealthState = 'checking' | 'ok' | 'error'

export default function App() {
  const [health, setHealth] = useState<HealthState>('checking')

  useEffect(() => {
    let cancelled = false
    fetch('/api/health')
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return res.json() as Promise<{ status?: string }>
      })
      .then((data) => {
        if (!cancelled) {
          setHealth(data.status === 'ok' ? 'ok' : 'error')
        }
      })
      .catch(() => {
        if (!cancelled) setHealth('error')
      })
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <header className="border-b border-slate-800 bg-slate-900/80 px-6 py-3 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <ShieldAlert className="h-5 w-5 text-amber-400" />
          <span className="font-semibold tracking-wide text-sm uppercase text-slate-100">
            AEGIS-EU
          </span>
          <span className="text-slate-500">|</span>
          <span className="text-sm text-slate-300">
            Kakhovka Dam Breach → Kherson, 6 Jun 2023
          </span>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span className="rounded border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 font-medium text-amber-300">
            SYNTHETIC DATA
          </span>
          <span className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-300">
            <Activity className="h-3.5 w-3.5 text-emerald-400" />
            API:{' '}
            <strong
              className={
                health === 'ok'
                  ? 'text-emerald-400'
                  : health === 'checking'
                    ? 'text-slate-400'
                    : 'text-rose-400'
              }
            >
              {health.toUpperCase()}
            </strong>
          </span>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center p-6">
        <div className="max-w-lg w-full rounded-lg border border-slate-800 bg-slate-900/60 p-6 space-y-3">
          <div className="flex items-center gap-2 text-sm font-medium text-slate-200">
            <Radio className="h-4 w-4 text-sky-400" />
            Operator Console Scaffold Ready
          </div>
          <p className="text-sm text-slate-400 leading-relaxed">
            Phase 0 scaffolding is online. Backend health check via Vite{' '}
            <code className="text-slate-200 bg-slate-800 px-1.5 py-0.5 rounded text-xs">
              /api/health
            </code>{' '}
            reported <strong className="text-slate-200">{health}</strong>.
          </p>
        </div>
      </main>
    </div>
  )
}
