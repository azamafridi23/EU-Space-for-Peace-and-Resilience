import { useEffect, useState } from 'react'
import { Bot, Loader2 } from 'lucide-react'
import type { AgentEngine } from '../types'

interface AgentWorkingProps {
  op: 'verify' | 'plan'
  startedAt: number | null
  engine: AgentEngine
  model: string
}

// What each call does. The backend answers once at the end, so these are listed
// as the work in progress, not as a fake step-by-step progress bar.
const COPY: Record<AgentWorkingProps['op'], { title: string; steps: string[]; usual: string }> = {
  verify: {
    title: 'Verification agent is checking the alerts',
    steps: [
      'Loads Copernicus evidence: radar, elevation model, flood maps',
      'Checks every alert in parallel',
      'Code scores each one; the agent explains the verdict',
    ],
    usual: 'usually 5–10 s',
  },
  plan: {
    title: 'Supervisor is building the response plan',
    steps: [
      'Reads the approved incidents',
      'Flood agent ranks residents and plans safe routes',
      'Code assigns the nearest authenticated units',
    ],
    usual: 'usually 20–30 s',
  },
}

function formatModelName(model: string): string {
  if (model === 'claude-opus-5-5') return 'Claude Opus 5.5'
  return model
}

export function AgentWorking({ op, startedAt, engine, model }: AgentWorkingProps) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 250)
    return () => window.clearInterval(id)
  }, [])

  const copy = COPY[op]
  const elapsed = startedAt === null ? 0 : Math.max(0, (now - startedAt) / 1000)
  const engineLabel =
    engine === 'llm' ? `${formatModelName(model)} · ${copy.usual}` : 'Rule-based mode · about a second'

  return (
    <div className="space-y-2.5" role="status" aria-live="polite">
      <div className="rounded-lg border border-indigo-500/40 bg-indigo-950/30 p-3.5 text-xs space-y-3">
        <div className="flex items-start gap-3">
          <div className="relative shrink-0">
            <span className="absolute inset-0 rounded-full bg-indigo-500/40 animate-ping" aria-hidden="true" />
            <div className="relative flex h-9 w-9 items-center justify-center rounded-full bg-indigo-500 text-white">
              <Bot className="h-5 w-5" />
            </div>
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-[13px] font-semibold text-slate-100">{copy.title}</div>
            <div className="mt-0.5 text-[11px] text-slate-400">{engineLabel}</div>
          </div>
          <div className="shrink-0 text-right">
            <div className="font-mono text-base font-semibold tabular-nums text-indigo-200">
              {elapsed.toFixed(0)} s
            </div>
            <div className="text-[10px] text-slate-500">elapsed</div>
          </div>
        </div>

        <ul className="space-y-1.5">
          {copy.steps.map((step) => (
            <li key={step} className="flex items-center gap-2 text-[11.5px] text-slate-300">
              <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-300" aria-hidden="true" />
              {step}
            </li>
          ))}
        </ul>
      </div>

      {/* Placeholder cards so the panel never looks frozen */}
      {[0, 1, 2].map((i) => (
        <div
          key={i}
          aria-hidden="true"
          className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-2 animate-pulse"
        >
          <div className="flex items-center justify-between">
            <div className="h-3.5 w-24 rounded bg-slate-800" />
            <div className="h-3.5 w-16 rounded bg-slate-800" />
          </div>
          <div className="h-3 w-11/12 rounded bg-slate-800/80" />
          <div className="flex gap-1.5">
            <div className="h-4 w-16 rounded bg-slate-800/80" />
            <div className="h-4 w-20 rounded bg-slate-800/80" />
            <div className="h-4 w-14 rounded bg-slate-800/80" />
          </div>
        </div>
      ))}
    </div>
  )
}
