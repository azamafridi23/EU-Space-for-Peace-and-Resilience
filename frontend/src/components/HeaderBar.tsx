import { Bot, Clock, Cpu, Radio, RotateCcw, ShieldAlert } from 'lucide-react'
import {
  formatEngineBadgeLabel,
  formatScenarioTime,
  SCENARIO_TIME_TOOLTIP,
} from '../format'
import type {
  AgentEngine,
  ConsoleMode,
  OperatorState,
  SectorInfo,
} from '../types'

interface HeaderBarProps {
  sector: SectorInfo | null
  phase: OperatorState
  mode: ConsoleMode
  agentEngine: AgentEngine
  agentModel: string
  hasVerifiedAlerts: boolean
  hasAgentPlan: boolean
  busy: boolean
  onModeChange: (mode: ConsoleMode) => void
  onSimulateWarning: () => void
  onReset: () => void
}

function manualBannerText(phase: OperatorState): {
  badge: string
  text: string
} {
  switch (phase) {
    case 'IDLE':
      return {
        badge: 'Standby',
        text: 'Awaiting upstream warning — click Simulate Warning to begin',
      }
    case 'WARNING_RECEIVED':
      return {
        badge: 'Step 1/4',
        text: 'Dam breached upstream, water rising — no targeted warning sent yet',
      }
    case 'HAZARD_CONFIRMED':
      return {
        badge: 'Step 2/4',
        text: 'Flood extent and blocked roads verified — ready to send targeted warning',
      }
    case 'CHECK_IN_ACTIVE':
      return {
        badge: 'Step 3/4',
        text: 'EWSS warning broadcast (one-way) sent — replies collected, select a resident to dispatch',
      }
    case 'RESCUE_DISPATCHED':
      return {
        badge: 'Step 4/4',
        text: 'Rescue route active — select any queued resident to inspect or dispatch',
      }
  }
}

function agentsBannerText(
  phase: OperatorState,
  hasVerifiedAlerts: boolean,
  hasAgentPlan: boolean,
): { badge: string; text: string } {
  if (phase === 'IDLE') {
    return {
      badge: 'Standby',
      text: 'AI Agents mode — click Simulate Warning to load sector',
    }
  }
  if (!hasVerifiedAlerts) {
    return {
      badge: 'Step 1/4',
      text: 'Sector loaded — click Receive & verify alerts to corroborate incoming reports',
    }
  }
  if (!hasAgentPlan) {
    return {
      badge: 'Gate 1 · 2/4',
      text: 'Approve corroborated incidents, then click Send warning & build plan',
    }
  }
  if (phase === 'RESCUE_DISPATCHED') {
    return {
      badge: 'Step 4/4',
      text: 'Accepted plan steps executed — click any step to inspect routes',
    }
  }
  return {
    badge: 'Gate 2 · 3/4',
    text: 'Review AI-assisted plan — accept, modify, or reject steps, then execute',
  }
}

export function HeaderBar({
  sector,
  phase,
  mode,
  agentEngine,
  agentModel,
  hasVerifiedAlerts,
  hasAgentPlan,
  busy,
  onModeChange,
  onSimulateWarning,
  onReset,
}: HeaderBarProps) {
  const banner =
    mode === 'agents'
      ? agentsBannerText(phase, hasVerifiedAlerts, hasAgentPlan)
      : manualBannerText(phase)
  const scenarioLabel = formatScenarioTime(sector?.event.scenario_now)
  const engineLabel = formatEngineBadgeLabel(agentEngine, agentModel)

  return (
    <header className="border-b border-slate-800 bg-slate-900/95 px-4 py-2 flex items-center justify-between gap-3 shrink-0">
      <div className="flex items-center gap-2.5 min-w-0">
        <div className="flex items-center gap-2 shrink-0">
          <ShieldAlert className="h-5 w-5 text-amber-400" />
          <span className="font-bold tracking-wider text-sm uppercase text-slate-100">
            LIFELINE EU
          </span>
        </div>
        <span className="text-slate-700">|</span>
        <span className="text-sm font-medium text-slate-200 truncate">
          {sector?.name ?? 'Kherson Crisis Sector'}
        </span>
        <span
          className="hidden 2xl:inline-flex items-center gap-1.5 rounded border border-slate-700/80 bg-slate-800/80 px-2 py-0.5 text-xs text-slate-300 shrink-0 cursor-help"
          title={SCENARIO_TIME_TOOLTIP}
        >
          <Clock className="h-3.5 w-3.5 text-sky-400" />
          <span>Scenario time: {scenarioLabel}</span>
        </span>
      </div>

      <div className="flex items-center gap-2 rounded-md border border-slate-800 bg-slate-950/80 px-2.5 py-1 text-xs min-w-0">
        <span className="rounded bg-sky-500/15 border border-sky-500/30 px-1.5 py-0.5 font-semibold text-sky-300 shrink-0">
          {banner.badge}
        </span>
        <span className="text-slate-300 truncate">{banner.text}</span>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        {/* Mode Switch: Manual | AI Agents */}
        <div
          role="group"
          aria-label="Console mode"
          className="inline-flex rounded-md border border-slate-700 bg-slate-950 p-0.5 text-xs"
        >
          <button
            type="button"
            onClick={() => onModeChange('manual')}
            className={`rounded px-2.5 py-1 font-medium transition-colors ${
              mode === 'manual'
                ? 'bg-slate-800 text-slate-100 shadow-xs'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            Manual
          </button>
          <button
            type="button"
            onClick={() => onModeChange('agents')}
            className={`inline-flex items-center gap-1 rounded px-2.5 py-1 font-medium transition-colors ${
              mode === 'agents'
                ? 'bg-indigo-500/25 text-indigo-200 border border-indigo-500/40'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Bot className="h-3.5 w-3.5" />
            AI Agents
          </button>
        </div>

        {mode === 'agents' && (
          <span
            className={`hidden lg:inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium ${
              agentEngine === 'llm'
                ? 'border-indigo-500/40 bg-indigo-950/60 text-indigo-200'
                : 'border-amber-500/35 bg-amber-950/40 text-amber-200'
            }`}
            title="Agents orchestrate tool calls and write explanations; verdicts, scores, ETAs, and routes come from deterministic tools."
          >
            {agentEngine === 'llm' ? (
              <Bot className="h-3 w-3 text-indigo-300" />
            ) : (
              <Cpu className="h-3 w-3 text-amber-300" />
            )}
            {engineLabel}
          </span>
        )}

        <button
          type="button"
          onClick={onSimulateWarning}
          disabled={phase !== 'IDLE' || busy}
          className="inline-flex items-center gap-1.5 rounded-md bg-amber-500 px-2.5 py-1.5 text-xs font-semibold text-slate-950 shadow-sm hover:bg-amber-400 disabled:cursor-not-allowed disabled:bg-slate-800 disabled:text-slate-500 transition-colors"
        >
          <Radio className="h-3.5 w-3.5" />
          Simulate Warning
        </button>
        <button
          type="button"
          onClick={onReset}
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset
        </button>
      </div>
    </header>
  )
}
