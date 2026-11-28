import { useState } from 'react'
import {
  Activity,
  Bot,
  ChevronDown,
  ChevronRight,
  Cpu,
  Radar,
  Waves,
} from 'lucide-react'
import type { TraceAgentName, TraceEntry } from '../types'

interface AgentActivityLogProps {
  traces: TraceEntry[]
}

function AgentIcon({ agent }: { agent: TraceAgentName }) {
  switch (agent) {
    case 'verification':
      return <Radar className="h-3 w-3 text-sky-400 shrink-0" />
    case 'supervisor':
      return <Bot className="h-3 w-3 text-indigo-400 shrink-0" />
    case 'flood_response':
      return <Waves className="h-3 w-3 text-emerald-400 shrink-0" />
  }
}

export function AgentActivityLog({ traces }: AgentActivityLogProps) {
  const [open, setOpen] = useState(false)

  if (traces.length === 0) return null

  return (
    <div className="border-t border-slate-800 bg-slate-950/90 shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full px-3 py-2 flex items-center justify-between text-[11px] font-medium text-slate-300 hover:bg-slate-900/80 transition-colors"
      >
        <span className="inline-flex items-center gap-1.5">
          <Activity className="h-3.5 w-3.5 text-indigo-400" />
          <span>Show agent reasoning</span>
          <span className="rounded bg-slate-800 px-1.5 py-0.2 text-[10px] text-slate-400">
            {traces.length} events
          </span>
        </span>
        {open ? (
          <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
        )}
      </button>

      {open && (
        <div className="max-h-44 overflow-y-auto border-t border-slate-800/80 px-3 py-2 space-y-1.5 text-[10.5px]">
          {traces.map((entry, idx) => (
            <div
              key={`${entry.t_ms}-${idx}`}
              className="flex items-start gap-1.5 text-slate-300 leading-snug"
            >
              <span className="mt-0.5">
                {entry.event === 'fallback' ? (
                  <Cpu className="h-3 w-3 text-amber-400 shrink-0" />
                ) : (
                  <AgentIcon agent={entry.agent} />
                )}
              </span>
              <span className="font-mono text-[10px] text-slate-500 shrink-0">
                {Math.round(entry.t_ms)}ms
              </span>
              <span className="min-w-0 break-words">{entry.summary}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
