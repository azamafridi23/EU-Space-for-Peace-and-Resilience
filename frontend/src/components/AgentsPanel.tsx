import { useMemo, useState } from 'react'
import { Bot, Radar, Radio, Send } from 'lucide-react'
import { EWSS_ACTION_TOOLTIP } from '../format'
import type {
  AgentEngine,
  DispatchResponse,
  OperatorState,
  PersonRecord,
  PlanResponse,
  Responder,
  TraceEntry,
  VerifiedAlertItem,
} from '../types'
import { isUnlockedPerson } from '../types'
import { AgentActivityLog } from './AgentActivityLog'
import { AgentWorking } from './AgentWorking'
import { AlertInbox } from './AlertInbox'
import { DispatchPanel } from './DispatchPanel'
import { PlanReview } from './PlanReview'

interface AgentsPanelProps {
  phase: OperatorState
  busy: boolean
  agentOp: 'verify' | 'plan' | null
  agentOpStartedAt: number | null
  agentEngine: AgentEngine
  agentModel: string
  people: PersonRecord[]
  responders: Responder[]
  verifiedAlerts: VerifiedAlertItem[] | null
  plan: PlanResponse | null
  traces: TraceEntry[]
  selectedAlertId: string | null
  selectedPersonId: string | null
  dispatches: Record<string, DispatchResponse>
  toastMessage: string | null
  onSimulateWarning: () => void
  onReceiveAndVerify: () => void
  onIncidentDecision: (alertId: string, decision: 'approve' | 'dismiss') => void
  onSendWarningAndPlan: () => void
  onStepDecision: (
    stepId: string,
    status: 'accepted' | 'rejected',
    unitId?: string | null,
  ) => void
  onAcceptAllSteps: () => void
  onExecutePlan: () => void
  onSelectAlert: (alertId: string) => void
  onSelectPerson: (personId: string) => void
  onOpenPhone: (personId: string) => void
}

export function AgentsPanel({
  phase,
  busy,
  agentOp,
  agentOpStartedAt,
  agentEngine,
  agentModel,
  people,
  responders,
  verifiedAlerts,
  plan,
  traces,
  selectedAlertId,
  selectedPersonId,
  dispatches,
  toastMessage,
  onSimulateWarning,
  onReceiveAndVerify,
  onIncidentDecision,
  onSendWarningAndPlan,
  onStepDecision,
  onAcceptAllSteps,
  onExecutePlan,
  onSelectAlert,
  onSelectPerson,
  onOpenPhone,
}: AgentsPanelProps) {
  const [viewTab, setViewTab] = useState<'inbox' | 'plan'>('inbox')

  const effectiveTab: 'inbox' | 'plan' =
    plan !== null && viewTab === 'plan'
      ? 'plan'
      : plan !== null && viewTab === 'inbox'
        ? 'inbox'
        : plan !== null
          ? 'plan'
          : 'inbox'

  const approvedGroupCount = useMemo(() => {
    if (!verifiedAlerts) return 0
    const groups = new Set(
      verifiedAlerts
        .filter((a) => a.decision === 'approved')
        .map((a) => a.group_id),
    )
    return groups.size
  }, [verifiedAlerts])

  const inZoneResidents = useMemo(
    () =>
      people
        .filter(
          (p): p is Extract<PersonRecord, { name: string }> =>
            isUnlockedPerson(p) && p.in_zone,
        )
        .sort((a, b) => a.name.localeCompare(b.name)),
    [people],
  )

  const selectedDispatch = selectedPersonId
    ? dispatches[selectedPersonId]
    : undefined
  const selectedPersonName = useMemo(() => {
    if (!selectedPersonId) return null
    const fromPlan = plan?.steps.find((s) => s.person_id === selectedPersonId)
    if (fromPlan) return fromPlan.person_name
    const fromPeople = people.find((p) => p.person_id === selectedPersonId)
    return fromPeople && isUnlockedPerson(fromPeople) ? fromPeople.name : null
  }, [plan, people, selectedPersonId])

  return (
    <aside className="w-[420px] shrink-0 border-l border-slate-800 bg-slate-900/80 flex flex-col h-full overflow-hidden">
      {/* Live re-score toast */}
      {toastMessage && (
        <div
          role="status"
          className="border-b border-sky-500/40 bg-sky-950/90 px-3.5 py-2 text-xs font-medium text-sky-200 shrink-0"
        >
          {toastMessage}
        </div>
      )}

      {/* AI Agents Action Gate */}
      <div className="border-b border-slate-800 bg-slate-950/70 p-3.5 space-y-2 shrink-0">
        {phase === 'IDLE' && (
          <>
            <div className="text-xs text-slate-300 leading-relaxed">
              Load Kherson sector positions, responders, and facilities before
              receiving incoming field alerts.
            </div>
            <button
              type="button"
              onClick={onSimulateWarning}
              disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 rounded-md bg-amber-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
            >
              <Radio className="h-4 w-4" />
              Simulate Warning
            </button>
          </>
        )}

        {phase !== 'IDLE' && verifiedAlerts === null && (
          <>
            <div className="text-xs text-slate-300 leading-relaxed">
              Scan Copernicus Sentinel-1 + DEM flood evidence and run the Alert
              Verification Agent across all incoming reports.
            </div>
            <button
              type="button"
              onClick={onReceiveAndVerify}
              disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 rounded-md bg-indigo-500 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-400 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
            >
              <Radar className="h-4 w-4" />
              {busy ? 'Verifying alerts…' : 'Receive & verify alerts'}
            </button>
          </>
        )}

        {phase !== 'IDLE' && verifiedAlerts !== null && (
          <>
            <div className="text-xs text-slate-300 leading-relaxed">
              <strong>Human Gate 1:</strong> approve corroborated incidents
              below ({approvedGroupCount} group(s) approved), then broadcast the
              one-way EWSS warning and run the Supervisor + Flood Specialist.
            </div>
            <button
              type="button"
              onClick={() => {
                setViewTab('plan')
                onSendWarningAndPlan()
              }}
              disabled={busy || approvedGroupCount === 0}
              title={EWSS_ACTION_TOOLTIP}
              className="w-full inline-flex items-center justify-center gap-2 rounded-md bg-rose-500 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-400 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
            >
              <Send className="h-4 w-4" />
              {busy
                ? 'Running Supervisor & Specialist…'
                : plan
                  ? `Rebuild plan (${approvedGroupCount} approved)`
                  : 'Send warning & build plan'}
            </button>
          </>
        )}

        {inZoneResidents.length > 0 && (
          <label className="flex items-center gap-2 text-[11px] text-slate-400 pt-0.5">
            <span className="shrink-0">📱 Resident phone</span>
            <select
              value=""
              disabled={busy}
              aria-label="Open any in-zone resident's simulated phone"
              onChange={(e) => {
                if (e.target.value) onOpenPhone(e.target.value)
              }}
              className="min-w-0 flex-1 rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-[11px] text-slate-200 disabled:opacity-50"
            >
              <option value="">Open any in-zone resident&apos;s phone…</option>
              {inZoneResidents.map((p) => (
                <option key={p.person_id} value={p.person_id}>
                  {p.name} · {p.person_id} ·{' '}
                  {p.checkin_status === 'SAFE'
                    ? 'replied safe'
                    : p.checkin_status === 'NEED_HELP'
                      ? 'asked for help'
                      : 'no reply'}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {/* View Switcher once both Inbox and Plan exist */}
      {verifiedAlerts !== null && plan !== null && (
        <div className="border-b border-slate-800 bg-slate-900 px-3 py-1.5 grid grid-cols-2 gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => setViewTab('inbox')}
            className={`rounded px-2.5 py-1 text-[11px] font-medium transition-colors ${
              effectiveTab === 'inbox'
                ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                : 'bg-slate-800/80 text-slate-400 border border-slate-700/70 hover:text-slate-200'
            }`}
          >
            1. Verified Alerts ({verifiedAlerts.length})
          </button>
          <button
            type="button"
            onClick={() => setViewTab('plan')}
            className={`inline-flex items-center justify-center gap-1 rounded px-2.5 py-1 text-[11px] font-medium transition-colors ${
              effectiveTab === 'plan'
                ? 'bg-indigo-500/25 text-indigo-200 border border-indigo-500/40'
                : 'bg-slate-800/80 text-slate-400 border border-slate-700/70 hover:text-slate-200'
            }`}
          >
            <Bot className="h-3 w-3" />
            2. Response Plan ({plan.steps.length})
          </button>
        </div>
      )}

      {/* Selected Executed Dispatch Card */}
      {selectedDispatch && selectedPersonName && (
        <div className="border-b border-slate-800 bg-slate-950/50 p-3 shrink-0">
          <DispatchPanel
            personName={selectedPersonName}
            dispatch={selectedDispatch}
            responders={responders}
          />
        </div>
      )}

      {/* Scrollable Body */}
      <div className="flex-1 overflow-y-auto p-3">
        {agentOp !== null && (
          <AgentWorking
            op={agentOp}
            startedAt={agentOpStartedAt}
            engine={agentEngine}
            model={agentModel}
          />
        )}

        {agentOp === null && verifiedAlerts === null && (
          <div className="rounded-md border border-slate-800/80 bg-slate-950/40 p-4 text-xs text-slate-400 leading-relaxed">
            {phase === 'IDLE'
              ? 'Standby mode in AI Agents view. Click Simulate Warning to load the Kherson sector, then verify incoming multi-source alerts.'
              : 'Click Receive & verify alerts above to corroborate incoming official, citizen, and social-media reports against Copernicus Sentinel-1 radar, the GLO-30 flood model, and the UNOSAT reference map.'}
          </div>
        )}

        {agentOp === null && verifiedAlerts !== null && (plan === null || effectiveTab === 'inbox') && (
          <AlertInbox
            alerts={verifiedAlerts}
            selectedAlertId={selectedAlertId}
            busy={busy}
            onSelectAlert={onSelectAlert}
            onDecision={onIncidentDecision}
          />
        )}

        {agentOp === null && plan !== null && effectiveTab === 'plan' && (
          <PlanReview
            plan={plan}
            responders={responders}
            selectedPersonId={selectedPersonId}
            busy={busy}
            onSelectPerson={onSelectPerson}
            onOpenPhone={onOpenPhone}
            onStepDecision={onStepDecision}
            onAcceptAll={onAcceptAllSteps}
            onExecute={onExecutePlan}
          />
        )}
      </div>

      {/* Collapsible Agent Activity Log */}
      <AgentActivityLog traces={traces} />
    </aside>
  )
}
