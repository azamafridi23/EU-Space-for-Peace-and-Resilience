import { useState } from 'react'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  Hospital,
  Info,
  ListChecks,
  Navigation,
  ShieldCheck,
  Ship,
  XCircle,
} from 'lucide-react'
import {
  formatEta,
  formatFacilityType,
  formatPlanActionLabel,
  formatResponderTypeLabel,
} from '../format'
import type { PlanResponse, PlanStep, Responder } from '../types'

interface PlanReviewProps {
  plan: PlanResponse
  responders: Responder[]
  selectedPersonId: string | null
  busy: boolean
  onSelectPerson: (personId: string) => void
  onOpenPhone: (personId: string) => void
  onStepDecision: (
    stepId: string,
    status: 'accepted' | 'rejected',
    unitId?: string | null,
  ) => void
  onAcceptAll: () => void
  onExecute: () => void
}

function stepStatusBadge(status: PlanStep['status']): { label: string; cls: string } {
  switch (status) {
    case 'proposed':
      return { label: 'Proposed', cls: 'bg-sky-500/15 text-sky-300 border-sky-500/35' }
    case 'accepted':
      return { label: 'Accepted', cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40' }
    case 'rejected':
      return { label: 'Rejected', cls: 'bg-slate-800 text-slate-400 border-slate-700' }
    case 'executed':
      return { label: 'Dispatched', cls: 'bg-indigo-500/25 text-indigo-200 border-indigo-500/45' }
  }
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

/** One-line summary of a step, built from the tool-computed numbers. */
function StepLine({ step }: { step: PlanStep }) {
  if (step.action === 'dispatch_road_unit' && step.unit_id) {
    return (
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11.5px] text-slate-200">
        <span className="inline-flex items-center gap-1 font-semibold text-emerald-300">
          <ShieldCheck className="h-3.5 w-3.5" />
          {step.unit_id}
          {step.unit_type ? ` ${formatResponderTypeLabel(step.unit_type)}` : ''}
        </span>
        {step.eta_min !== null && (
          <>
            <span className="text-slate-500">·</span>
            <span className="cursor-help font-semibold" title={step.eta_assumption}>
              ETA {formatEta(step.eta_min)}
            </span>
          </>
        )}
        <span className="text-slate-500">·</span>
        <span className="text-slate-300">
          {step.blocked_crossed > 0
            ? `avoids ${plural(step.blocked_crossed, 'flooded road')}`
            : 'clear road route'}
        </span>
      </div>
    )
  }
  if (step.action === 'request_boat') {
    return (
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11.5px] text-slate-200">
        <span className="inline-flex items-center gap-1 font-semibold text-amber-200">
          <Ship className="h-3.5 w-3.5 text-sky-400" />
          Boat {step.suggested_boat_unit ? step.suggested_boat_unit.unit_id : 'needed'}
        </span>
        <span className="text-slate-500">·</span>
        <span className="text-slate-300">no safe road route</span>
      </div>
    )
  }
  return <div className="text-[11.5px] text-slate-300">{formatPlanActionLabel(step.action)}</div>
}

export function PlanReview({
  plan,
  responders,
  selectedPersonId,
  busy,
  onSelectPerson,
  onOpenPhone,
  onStepDecision,
  onAcceptAll,
  onExecute,
}: PlanReviewProps) {
  const [openSteps, setOpenSteps] = useState<Set<string>>(() => new Set())
  const [summaryOpen, setSummaryOpen] = useState(false)
  const toggleStep = (id: string) =>
    setOpenSteps((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const eligibleRoadUnits = responders.filter(
    (r) => r.status === 'AVAILABLE' && r.osnma_status === 'AUTHENTICATED' && r.type !== 'boat',
  )
  const acceptedCount = plan.steps.filter((s) => s.status === 'accepted').length
  const proposedCount = plan.steps.filter((s) => s.status === 'proposed').length
  const roadCount = plan.steps.filter((s) => s.action === 'dispatch_road_unit').length
  const boatCount = plan.steps.filter((s) => s.action === 'request_boat').length

  const headline = [
    plural(plan.steps.length, 'step'),
    roadCount > 0 ? plural(roadCount, 'road team') : null,
    boatCount > 0 ? plural(boatCount, 'boat request') : null,
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <div className="space-y-2">
      {/* Plan summary: one line from code, agent text on demand */}
      <div className="rounded-lg border border-indigo-500/35 bg-indigo-950/25 p-2.5 text-xs space-y-2">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
              AI-assisted response plan
            </div>
            <div className="mt-0.5 text-[13px] font-semibold text-slate-100">{headline}</div>
          </div>
          <button
            type="button"
            aria-expanded={summaryOpen}
            onClick={() => setSummaryOpen((v) => !v)}
            className="shrink-0 inline-flex items-center gap-0.5 rounded px-1.5 py-1 text-[11px] font-medium text-sky-300 hover:text-sky-200"
          >
            {summaryOpen ? 'Hide' : 'Details'}
            <ChevronDown className={`h-3.5 w-3.5 transition-transform ${summaryOpen ? 'rotate-180' : ''}`} />
          </button>
        </div>

        {/* Out-of-scope incidents: one compact line each */}
        {plan.routed_to_human.map((item) => (
          <div
            key={item.incident_id}
            title={item.reason}
            className="flex items-center gap-1.5 rounded border border-amber-500/35 bg-amber-950/30 px-2 py-1 text-[11px] text-amber-200"
          >
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
            {item.hazard_type} incident {item.incident_id} → human desk (no specialist yet)
          </div>
        ))}

        {summaryOpen && (
          <div className="space-y-1.5 border-t border-indigo-500/20 pt-2">
            <p className="leading-relaxed text-slate-200">{plan.summary}</p>
            {plan.allocation_notes.length > 0 && (
              <div className="space-y-0.5 text-[10.5px] text-slate-400">
                <div className="flex items-center gap-1 font-semibold text-slate-300">
                  <Info className="h-3 w-3" /> Code adjustments to the agent&apos;s draft
                </div>
                {plan.allocation_notes.map((n) => (
                  <div key={n}>• {n}</div>
                ))}
              </div>
            )}
          </div>
        )}

        {plan.steps.length > 0 && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy || proposedCount === 0}
              onClick={onAcceptAll}
              className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1.5 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-500/25 disabled:cursor-not-allowed disabled:opacity-45 transition-colors"
            >
              <ListChecks className="h-3.5 w-3.5" />
              Accept all ({proposedCount})
            </button>
            <button
              type="button"
              disabled={busy || acceptedCount === 0}
              onClick={onExecute}
              className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-md bg-emerald-500 px-3 py-1.5 text-[11px] font-semibold text-slate-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-45 transition-colors"
            >
              <Navigation className="h-3.5 w-3.5" />
              Dispatch accepted ({acceptedCount})
            </button>
          </div>
        )}
        <div className="text-[10px] text-slate-500">Human approval required before anything is dispatched.</div>
      </div>

      {/* One compact card per step */}
      {plan.steps.map((step, idx) => {
        const isSelected = selectedPersonId === step.person_id
        const isOpen = openSteps.has(step.step_id)
        const badge = stepStatusBadge(step.status)
        const isExecuted = step.status === 'executed'

        return (
          <div
            key={step.step_id}
            onClick={() => onSelectPerson(step.person_id)}
            className={`rounded-lg border p-2.5 text-xs space-y-1.5 cursor-pointer transition-colors ${
              isSelected
                ? 'border-sky-400/70 bg-slate-800/90 shadow-md'
                : 'border-slate-800 bg-slate-950/75 hover:border-slate-700'
            } ${step.status === 'rejected' ? 'opacity-55' : ''}`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-1.5">
                <span
                  className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-100"
                  title="Order follows the rule-based priority score"
                >
                  #{idx + 1}
                </span>
                <span className="truncate text-[13px] font-semibold text-slate-100">{step.person_name}</span>
              </div>
              <span className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${badge.cls}`}>
                {badge.label}
              </span>
            </div>

            <StepLine step={step} />

            <div className="flex flex-wrap items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
              {isExecuted ? (
                <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-emerald-300">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Dispatched · route on map
                </span>
              ) : (
                <>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onStepDecision(step.step_id, 'accepted')}
                    className={`inline-flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                      step.status === 'accepted'
                        ? 'bg-emerald-500 text-slate-950'
                        : 'border border-emerald-500/40 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25'
                    } disabled:opacity-50`}
                  >
                    <Check className="h-3 w-3" />
                    Accept
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onStepDecision(step.step_id, 'rejected')}
                    className={`inline-flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-medium transition-colors ${
                      step.status === 'rejected'
                        ? 'bg-slate-700 text-slate-100'
                        : 'border border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200'
                    } disabled:opacity-50`}
                  >
                    <XCircle className="h-3 w-3" />
                    Reject
                  </button>
                </>
              )}
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => toggleStep(step.step_id)}
                className="ml-auto inline-flex items-center gap-0.5 rounded px-1.5 py-1 text-[11px] font-medium text-sky-300 hover:text-sky-200"
              >
                {isOpen ? 'Hide' : 'Details'}
                <ChevronDown className={`h-3.5 w-3.5 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
              </button>
            </div>

            {isOpen && (
              <div className="space-y-1.5 border-t border-slate-800 pt-2 text-[11px]" onClick={(e) => e.stopPropagation()}>
                <div>
                  <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
                    Why this step
                  </div>
                  <p className="leading-snug text-slate-300">{step.reason}</p>
                </div>

                {step.eta_total_min !== null && (
                  <div className="cursor-help text-slate-400" title={step.eta_assumption}>
                    {formatEta(step.eta_total_min)} total including transfer to the facility ·{' '}
                    {step.eta_assumption}
                  </div>
                )}
                {step.action === 'request_boat' && step.suggested_boat_unit && (
                  <div className="text-slate-400">
                    Nearest authenticated boat {step.suggested_boat_unit.unit_id} ·{' '}
                    {Math.round(step.suggested_boat_unit.straight_line_m)} m straight line · normal GPS
                    crosses {plural(step.blocked_crossed, 'flooded road')}
                  </div>
                )}
                {step.destination_facility && (
                  <div className="flex items-center gap-1.5 text-slate-300">
                    <Hospital className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                    <span className="truncate">
                      {step.destination_facility.name}{' '}
                      <span className="text-slate-400">
                        ({formatFacilityType(step.destination_facility.type)} · status not verified)
                      </span>
                    </span>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  {!isExecuted && step.action === 'dispatch_road_unit' && (
                    <select
                      aria-label={`Change responder unit for step ${idx + 1}`}
                      disabled={busy}
                      value={step.unit_id ?? ''}
                      onChange={(e) => {
                        if (e.target.value) onStepDecision(step.step_id, 'accepted', e.target.value)
                      }}
                      className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-200 disabled:opacity-50"
                    >
                      {step.unit_id && !eligibleRoadUnits.some((u) => u.unit_id === step.unit_id) && (
                        <option value={step.unit_id}>Change unit: {step.unit_id}</option>
                      )}
                      {eligibleRoadUnits.map((u) => (
                        <option key={u.unit_id} value={u.unit_id}>
                          Unit {u.unit_id} ({formatResponderTypeLabel(u.type)})
                        </option>
                      ))}
                    </select>
                  )}
                  <button
                    type="button"
                    onClick={() => onOpenPhone(step.person_id)}
                    className="rounded border border-slate-700 bg-slate-900 px-1.5 py-1 text-[10.5px] font-medium text-sky-300 hover:border-sky-500/50"
                  >
                    📱 Resident phone
                  </button>
                  <span className="ml-auto text-[10px] text-slate-500">
                    {step.person_id} · {step.incident_id}
                  </span>
                </div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
