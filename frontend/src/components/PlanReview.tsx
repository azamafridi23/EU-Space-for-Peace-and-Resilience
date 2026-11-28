import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Hospital,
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
import type {
  PlanResponse,
  PlanStep,
  Responder,
} from '../types'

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

function stepStatusBadge(status: PlanStep['status']): {
  label: string
  cls: string
} {
  switch (status) {
    case 'proposed':
      return {
        label: 'Proposed',
        cls: 'bg-sky-500/15 text-sky-300 border-sky-500/35',
      }
    case 'accepted':
      return {
        label: 'Accepted',
        cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
      }
    case 'rejected':
      return {
        label: 'Rejected',
        cls: 'bg-slate-800 text-slate-400 border-slate-700',
      }
    case 'executed':
      return {
        label: 'Executed',
        cls: 'bg-indigo-500/25 text-indigo-200 border-indigo-500/45',
      }
  }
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
  const eligibleRoadUnits = responders.filter(
    (r) =>
      r.status === 'AVAILABLE' &&
      r.osnma_status === 'AUTHENTICATED' &&
      r.type !== 'boat',
  )

  const acceptedCount = plan.steps.filter((s) => s.status === 'accepted').length
  const proposedCount = plan.steps.filter((s) => s.status === 'proposed').length

  return (
    <div className="space-y-2.5">
      {/* AI-assisted summary card */}
      <div className="rounded-lg border border-indigo-500/35 bg-indigo-950/25 p-3 text-xs space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold uppercase tracking-wider text-[10.5px] text-indigo-300">
            AI-Assisted Response Plan ({plan.steps.length} steps)
          </span>
          <span className="text-[10px] text-slate-400">
            Human approval required
          </span>
        </div>
        <p className="text-slate-200 leading-relaxed">{plan.summary}</p>

        {/* Bulk human-gate actions */}
        {plan.steps.length > 0 && (
          <div className="pt-1 flex items-center gap-2">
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
              Execute accepted steps ({acceptedCount})
            </button>
          </div>
        )}
      </div>

      {/* Incidents escalated to human */}
      {plan.routed_to_human.map((item) => (
        <div
          key={item.incident_id}
          className="rounded-md border border-amber-500/40 bg-amber-950/30 p-2.5 text-[11px] text-amber-200 flex items-start gap-2"
        >
          <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold">
              {item.incident_id} ({item.hazard_type}) — Routed to human operator
            </div>
            <div className="text-slate-300">{item.reason}</div>
          </div>
        </div>
      ))}

      {/* Deterministic allocation notes (if any) */}
      {plan.allocation_notes.length > 0 && (
        <div className="rounded-md border border-slate-800 bg-slate-950/70 px-2.5 py-2 text-[10.5px] text-slate-400 space-y-0.5">
          {plan.allocation_notes.map((n) => (
            <div key={n}>• {n}</div>
          ))}
        </div>
      )}

      {/* Ordered plan steps */}
      {plan.steps.map((step) => {
        const isSelected = selectedPersonId === step.person_id
        const badge = stepStatusBadge(step.status)
        const isExecuted = step.status === 'executed'

        return (
          <div
            key={step.step_id}
            onClick={() => onSelectPerson(step.person_id)}
            className={`rounded-lg border p-3 text-xs space-y-2 cursor-pointer transition-colors ${
              isSelected
                ? 'border-sky-400/70 bg-slate-800/90 shadow-md'
                : 'border-slate-800 bg-slate-950/75 hover:border-slate-700'
            } ${step.status === 'rejected' ? 'opacity-55' : ''}`}
          >
            {/* Header row */}
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-100">
                    {step.step_id}
                  </span>
                  <span className="font-semibold text-sm text-slate-100 truncate">
                    {step.person_name}
                  </span>
                  <span className="text-slate-400 text-[11px]">
                    ({step.person_id} · {step.incident_id})
                  </span>
                </div>
              </div>
              <span
                className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${badge.cls}`}
              >
                {badge.label}
              </span>
            </div>

            {/* Action + Unit + OSNMA + ETA */}
            <div className="rounded border border-slate-800 bg-slate-900/80 px-2.5 py-1.5 space-y-1 text-[11px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-slate-200">
                  {formatPlanActionLabel(step.action)}
                </span>
                {step.unit_id && (
                  <span className="inline-flex items-center gap-1 rounded border border-emerald-500/35 bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                    <ShieldCheck className="h-3 w-3" />
                    {step.unit_id}
                    {step.unit_type
                      ? ` · ${formatResponderTypeLabel(step.unit_type)}`
                      : ''}{' '}
                    · Authenticated
                  </span>
                )}
                {step.action === 'request_boat' && step.suggested_boat_unit && (
                  <span className="inline-flex items-center gap-1 rounded border border-amber-500/35 bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
                    <Ship className="h-3 w-3 text-sky-400" />
                    Boat {step.suggested_boat_unit.unit_id} (
                    {Math.round(step.suggested_boat_unit.straight_line_m)} m)
                  </span>
                )}
              </div>

              {step.eta_min !== null && (
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-slate-300">
                  <span
                    className="font-semibold text-emerald-300 underline decoration-dotted cursor-help"
                    title={step.eta_assumption}
                  >
                    ETA {formatEta(step.eta_min)}
                  </span>
                  {step.eta_total_min !== null && (
                    <span
                      className="text-slate-400 cursor-help"
                      title={step.eta_assumption}
                    >
                      ({formatEta(step.eta_total_min)} total to facility)
                    </span>
                  )}
                  <span className="text-slate-500">·</span>
                  <span>
                    normal GPS crosses{' '}
                    <strong className="text-rose-400">
                      {step.blocked_crossed}
                    </strong>{' '}
                    flooded road(s)
                  </span>
                </div>
              )}

              {step.action === 'request_boat' && (
                <div className="text-slate-400">
                  No safe road route · normal GPS crosses{' '}
                  <strong className="text-rose-400">
                    {step.blocked_crossed}
                  </strong>{' '}
                  flooded road(s)
                </div>
              )}

              {step.destination_facility && (
                <div className="flex items-center gap-1.5 text-slate-300">
                  <Hospital className="h-3.5 w-3.5 text-sky-400 shrink-0" />
                  <span className="truncate">
                    {step.destination_facility.name}{' '}
                    <span className="text-slate-400">
                      ({formatFacilityType(step.destination_facility.type)} ·
                      status not verified)
                    </span>
                  </span>
                </div>
              )}
            </div>

            {/* Specialist / Supervisor reason + Open phone */}
            <div className="flex items-start justify-between gap-2 text-[11px] text-slate-300">
              <span className="leading-snug">{step.reason}</span>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onOpenPhone(step.person_id)
                }}
                className="shrink-0 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] font-medium text-sky-300 hover:border-sky-500/50"
              >
                📱 Phone
              </button>
            </div>

            {/* Human Gate 2 controls: Accept / Modify unit / Reject */}
            {isExecuted ? (
              <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Dispatched — click card to inspect red/green route on map
              </div>
            ) : (
              <div
                className="pt-1 flex flex-wrap items-center gap-1.5"
                onClick={(e) => e.stopPropagation()}
              >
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

                {step.action === 'dispatch_road_unit' && (
                  <select
                    aria-label={`Modify responder unit for ${step.step_id}`}
                    disabled={busy}
                    value={step.unit_id ?? ''}
                    onChange={(e) => {
                      if (e.target.value) {
                        onStepDecision(step.step_id, 'accepted', e.target.value)
                      }
                    }}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-200 disabled:opacity-50"
                  >
                    {step.unit_id &&
                      !eligibleRoadUnits.some(
                        (u) => u.unit_id === step.unit_id,
                      ) && (
                        <option value={step.unit_id}>
                          Modify: {step.unit_id}
                        </option>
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
                  disabled={busy}
                  onClick={() => onStepDecision(step.step_id, 'rejected')}
                  className={`ml-auto inline-flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-medium transition-colors ${
                    step.status === 'rejected'
                      ? 'bg-slate-700 text-slate-100'
                      : 'border border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200'
                  } disabled:opacity-50`}
                >
                  <XCircle className="h-3 w-3" />
                  Reject
                </button>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
