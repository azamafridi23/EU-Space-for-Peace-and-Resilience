import { useCallback, useEffect, useMemo, useReducer } from 'react'
import { AlertTriangle, X } from 'lucide-react'
import {
  ApiError,
  getAgentsStatus,
  getKhersonSector,
  postAgentsPlan,
  postAgentsVerify,
  postCheckin,
  postCitizenStatus,
  postDispatch,
  postIncidentDecision,
  postPlanExecute,
  postPlanStepDecision,
  postReset,
  postScan,
} from './api'
import { AgentsPanel } from './components/AgentsPanel'
import { HeaderBar } from './components/HeaderBar'
import { KpiStrip } from './components/KpiStrip'
import { MobileDrawer } from './components/MobileDrawer'
import { TacticalMap } from './components/TacticalMap'
import { TriageQueue } from './components/TriageQueue'
import { formatChannelLabel } from './format'
import type {
  AgentEngine,
  AgentStatusResponse,
  CheckinResponse,
  CitizenStatusRequest,
  CitizenStatusResponse,
  CitizenStatusUpdateSummary,
  ConsoleMode,
  Counts,
  DispatchResponse,
  ExecutePlanResponse,
  FacilityFeatureProperties,
  GeoJsonFeatureCollection,
  IncidentDecisionResponse,
  Metrics,
  OperatorState,
  Person,
  PersonRecord,
  PlanResponse,
  PlanStep,
  Responder,
  ScanResponse,
  SectorInfo,
  SectorResponse,
  TriageItem,
  TraceEntry,
  VerifiedAlertItem,
  VerifyResponse,
} from './types'
import { isUnlockedPerson } from './types'

interface AppState {
  mode: ConsoleMode
  phase: OperatorState
  busy: boolean
  // Which AI agent call is running (drives the working panel and the map pulse).
  agentOp: 'verify' | 'plan' | null
  agentOpStartedAt: number | null
  dispatchingPersonId: string | null
  error: string | null
  headerSector: SectorInfo | null
  agentEngine: AgentEngine
  agentModel: string
  people: PersonRecord[]
  responders: Responder[]
  facilities: GeoJsonFeatureCollection<FacilityFeatureProperties> | null
  scanData: ScanResponse | null
  metrics: Metrics | null
  counts: Counts | null
  triageQueue: TriageItem[]
  verifiedAlerts: VerifiedAlertItem[] | null
  agentPlan: PlanResponse | null
  verifyTrace: TraceEntry[]
  planTrace: TraceEntry[]
  selectedAlertId: string | null
  selectedPersonId: string | null
  phoneOpen: boolean
  lastStatusUpdate: CitizenStatusUpdateSummary | null
  toastMessage: string | null
  toastSeq: number
  dispatches: Record<string, DispatchResponse>
  s1Mode: 'after' | 'before'
  s1Opacity: number
  flyToSeq: number
  flyToAlertSeq: number
  fitRoutesSeq: number
  resetSeq: number
}

type AppAction =
  | { type: 'SET_MODE'; mode: ConsoleMode }
  | {
      type: 'REQUEST_START'
      personId?: string
      agentOp?: 'verify' | 'plan'
      startedAt?: number
    }
  | { type: 'REQUEST_ERROR'; message: string }
  | { type: 'DISMISS_ERROR' }
  | {
      type: 'INIT_HEADER_SUCCESS'
      sector: SectorInfo
      agentStatus: AgentStatusResponse
    }
  | { type: 'SIMULATE_WARNING_SUCCESS'; payload: SectorResponse }
  | { type: 'SCAN_SUCCESS'; payload: ScanResponse }
  | { type: 'CHECKIN_SUCCESS'; payload: CheckinResponse }
  | {
      type: 'CITIZEN_STATUS_SUCCESS'
      payload: CitizenStatusResponse
      toastMessage: string
    }
  | {
      type: 'DISPATCH_SUCCESS'
      personId: string
      payload: DispatchResponse
    }
  | { type: 'AGENTS_VERIFY_SUCCESS'; payload: VerifyResponse }
  | { type: 'AGENTS_DECISION_SUCCESS'; payload: IncidentDecisionResponse }
  | { type: 'AGENTS_PLAN_SUCCESS'; payload: PlanResponse }
  | { type: 'AGENTS_STEPS_UPDATED'; steps: PlanStep[] }
  | { type: 'AGENTS_EXECUTE_SUCCESS'; payload: ExecutePlanResponse }
  | { type: 'SELECT_PERSON'; personId: string }
  | { type: 'SELECT_ALERT'; alertId: string }
  | { type: 'OPEN_PHONE'; personId: string }
  | { type: 'CLOSE_PHONE' }
  | { type: 'CLEAR_TOAST' }
  | { type: 'SET_S1_MODE'; mode: 'after' | 'before' }
  | { type: 'SET_S1_OPACITY'; opacity: number }
  | { type: 'RESET_SUCCESS' }

const INITIAL_STATE: AppState = {
  mode: 'manual',
  phase: 'IDLE',
  busy: false,
  agentOp: null,
  agentOpStartedAt: null,
  dispatchingPersonId: null,
  error: null,
  headerSector: null,
  agentEngine: 'rules',
  agentModel: 'claude-opus-5-5',
  people: [],
  responders: [],
  facilities: null,
  scanData: null,
  metrics: null,
  counts: null,
  triageQueue: [],
  verifiedAlerts: null,
  agentPlan: null,
  verifyTrace: [],
  planTrace: [],
  selectedAlertId: null,
  selectedPersonId: null,
  phoneOpen: false,
  lastStatusUpdate: null,
  toastMessage: null,
  toastSeq: 0,
  dispatches: {},
  s1Mode: 'after',
  s1Opacity: 0.6,
  flyToSeq: 0,
  flyToAlertSeq: 0,
  fitRoutesSeq: 0,
  resetSeq: 0,
}

function reducer(state: AppState, action: AppAction): AppState {
  switch (action.type) {
    case 'SET_MODE':
      return {
        ...state,
        mode: action.mode,
      }

    case 'REQUEST_START':
      return {
        ...state,
        busy: true,
        agentOp: action.agentOp ?? state.agentOp,
        agentOpStartedAt: action.startedAt ?? state.agentOpStartedAt,
        dispatchingPersonId: action.personId ?? null,
        error: null,
      }

    case 'REQUEST_ERROR':
      return {
        ...state,
        busy: false,
        agentOp: null,
        agentOpStartedAt: null,
        dispatchingPersonId: null,
        error: action.message,
      }

    case 'DISMISS_ERROR':
      return {
        ...state,
        error: null,
      }

    case 'INIT_HEADER_SUCCESS':
      return {
        ...state,
        busy: false,
        headerSector: action.sector,
        agentEngine: action.agentStatus.engine,
        agentModel: action.agentStatus.model,
      }

    case 'SIMULATE_WARNING_SUCCESS':
      return {
        ...state,
        phase: 'WARNING_RECEIVED',
        busy: false,
        headerSector: action.payload.sector,
        people: action.payload.people,
        responders: action.payload.responders,
        facilities: action.payload.facilities,
      }

    case 'SCAN_SUCCESS':
      return {
        ...state,
        phase:
          state.phase === 'CHECK_IN_ACTIVE' ||
          state.phase === 'RESCUE_DISPATCHED'
            ? state.phase
            : 'HAZARD_CONFIRMED',
        busy: false,
        scanData: action.payload,
        metrics: action.payload.metrics,
      }

    case 'CHECKIN_SUCCESS': {
      const topPersonId =
        action.payload.triage_queue.length > 0
          ? action.payload.triage_queue[0].person_id
          : null
      return {
        ...state,
        phase:
          state.phase === 'RESCUE_DISPATCHED'
            ? 'RESCUE_DISPATCHED'
            : 'CHECK_IN_ACTIVE',
        busy: false,
        people: action.payload.people,
        triageQueue: action.payload.triage_queue,
        counts: action.payload.counts,
        metrics: action.payload.metrics,
        selectedPersonId: state.selectedPersonId ?? topPersonId,
      }
    }

    case 'CITIZEN_STATUS_SUCCESS': {
      const updatedPerson = action.payload.person
      const nextPeople = state.people.map((p) =>
        p.person_id === updatedPerson.person_id ? updatedPerson : p,
      )
      return {
        ...state,
        busy: false,
        people: nextPeople,
        triageQueue: action.payload.triage_queue,
        counts: action.payload.counts,
        metrics: action.payload.metrics,
        lastStatusUpdate: {
          personId: updatedPerson.person_id,
          previousRank: action.payload.previous_rank,
          newRank: action.payload.new_rank,
        },
        toastMessage: action.toastMessage,
        toastSeq: state.toastSeq + 1,
      }
    }

    case 'DISPATCH_SUCCESS': {
      const dispatchedUnitId = action.payload.unit_id
      const updatedResponders =
        dispatchedUnitId === null
          ? state.responders
          : state.responders.map((r) =>
              r.unit_id === dispatchedUnitId
                ? { ...r, status: 'DISPATCHED' as const }
                : r,
            )
      const hasAnyRoute =
        action.payload.red_route !== null || action.payload.green_route !== null

      return {
        ...state,
        phase: 'RESCUE_DISPATCHED',
        busy: false,
        dispatchingPersonId: null,
        responders: updatedResponders,
        selectedPersonId: action.personId,
        dispatches: {
          ...state.dispatches,
          [action.personId]: action.payload,
        },
        fitRoutesSeq: hasAnyRoute ? state.fitRoutesSeq + 1 : state.fitRoutesSeq,
      }
    }

    case 'AGENTS_VERIFY_SUCCESS':
      return {
        ...state,
        busy: false,
        agentOp: null,
        agentOpStartedAt: null,
        agentEngine: action.payload.engine,
        agentModel: action.payload.model,
        verifiedAlerts: action.payload.alerts,
        verifyTrace: action.payload.trace,
        agentPlan: null,
        planTrace: [],
        selectedAlertId:
          action.payload.alerts.length > 0
            ? action.payload.alerts[0].alert_id
            : null,
      }

    case 'AGENTS_DECISION_SUCCESS':
      return {
        ...state,
        busy: false,
        verifiedAlerts: action.payload.alerts,
      }

    case 'AGENTS_PLAN_SUCCESS': {
      const firstStepPerson =
        action.payload.steps.length > 0
          ? action.payload.steps[0].person_id
          : state.selectedPersonId
      return {
        ...state,
        busy: false,
        agentOp: null,
        agentOpStartedAt: null,
        agentEngine: action.payload.engine,
        agentModel: action.payload.model,
        agentPlan: action.payload,
        planTrace: action.payload.trace,
        selectedPersonId: firstStepPerson,
      }
    }

    case 'AGENTS_STEPS_UPDATED':
      return {
        ...state,
        busy: false,
        agentPlan: state.agentPlan
          ? { ...state.agentPlan, steps: action.steps }
          : null,
      }

    case 'AGENTS_EXECUTE_SUCCESS': {
      const mergedDispatches = {
        ...state.dispatches,
        ...action.payload.dispatches,
      }
      const firstDispatchedPid = Object.keys(action.payload.dispatches)[0]
      const targetPid = firstDispatchedPid ?? state.selectedPersonId
      const targetDisp = targetPid ? mergedDispatches[targetPid] : undefined
      const hasAnyRoute =
        targetDisp != null &&
        (targetDisp.red_route !== null || targetDisp.green_route !== null)

      return {
        ...state,
        phase:
          action.payload.executed_step_ids.length > 0
            ? 'RESCUE_DISPATCHED'
            : state.phase,
        busy: false,
        responders: action.payload.responders,
        dispatches: mergedDispatches,
        selectedPersonId: targetPid,
        agentPlan: state.agentPlan
          ? { ...state.agentPlan, steps: action.payload.steps }
          : null,
        fitRoutesSeq: hasAnyRoute ? state.fitRoutesSeq + 1 : state.fitRoutesSeq,
      }
    }

    case 'SELECT_PERSON': {
      const hasRoutes =
        state.dispatches[action.personId]?.red_route != null ||
        state.dispatches[action.personId]?.green_route != null
      return {
        ...state,
        selectedPersonId: action.personId,
        flyToSeq: hasRoutes ? state.flyToSeq : state.flyToSeq + 1,
        fitRoutesSeq: hasRoutes ? state.fitRoutesSeq + 1 : state.fitRoutesSeq,
      }
    }

    case 'SELECT_ALERT':
      return {
        ...state,
        selectedAlertId: action.alertId,
        flyToAlertSeq: state.flyToAlertSeq + 1,
      }

    case 'OPEN_PHONE':
      return {
        ...state,
        selectedPersonId: action.personId,
        phoneOpen: true,
        flyToSeq: state.flyToSeq + 1,
      }

    case 'CLOSE_PHONE':
      return {
        ...state,
        phoneOpen: false,
      }

    case 'CLEAR_TOAST':
      return {
        ...state,
        toastMessage: null,
      }

    case 'SET_S1_MODE':
      return {
        ...state,
        s1Mode: action.mode,
      }

    case 'SET_S1_OPACITY':
      return {
        ...state,
        s1Opacity: action.opacity,
      }

    case 'RESET_SUCCESS':
      return {
        ...INITIAL_STATE,
        mode: state.mode,
        headerSector: state.headerSector,
        agentEngine: state.agentEngine,
        agentModel: state.agentModel,
        resetSeq: state.resetSeq + 1,
      }
  }
}

function formatApiError(err: unknown): string {
  if (err instanceof ApiError) {
    return err.status > 0 ? `HTTP ${err.status}: ${err.detail}` : err.detail
  }
  return err instanceof Error ? err.message : 'Unexpected request error'
}

function buildToastMessage(
  req: CitizenStatusRequest,
  res: CitizenStatusResponse,
): string {
  const rankLabel =
    res.new_rank !== null ? `now #${res.new_rank}` : 'outside hazard zone'
  if (req.status === 'NEED_HELP' && req.channel) {
    return `${res.person.name}: replied NEED HELP ${formatChannelLabel(req.channel)} → ${rankLabel}`
  }
  if (req.status === 'SAFE' && req.channel) {
    return `${res.person.name}: replied SAFE ${formatChannelLabel(req.channel)} → confirmed safe`
  }
  return `${res.person.name}: signal lost (status unknown) → ${rankLabel}`
}

export function App() {
  const [state, dispatch] = useReducer(reducer, INITIAL_STATE)

  useEffect(() => {
    let cancelled = false
    async function syncBackendOnMount() {
      dispatch({ type: 'REQUEST_START' })
      try {
        await postReset()
        const [sectorResp, agentStatus] = await Promise.all([
          getKhersonSector(),
          getAgentsStatus(),
        ])
        if (!cancelled) {
          dispatch({
            type: 'INIT_HEADER_SUCCESS',
            sector: sectorResp.sector,
            agentStatus,
          })
        }
      } catch (err) {
        if (!cancelled) {
          dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
        }
      }
    }
    void syncBackendOnMount()
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!state.toastMessage) return
    const timer = window.setTimeout(() => {
      dispatch({ type: 'CLEAR_TOAST' })
    }, 4000)
    return () => window.clearTimeout(timer)
  }, [state.toastMessage, state.toastSeq])

  const handleSimulateWarning = useCallback(async () => {
    dispatch({ type: 'REQUEST_START' })
    try {
      const payload = await getKhersonSector()
      dispatch({ type: 'SIMULATE_WARNING_SUCCESS', payload })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [])

  const handleScan = useCallback(async () => {
    dispatch({ type: 'REQUEST_START' })
    try {
      const payload = await postScan()
      dispatch({ type: 'SCAN_SUCCESS', payload })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [])

  const handleCheckin = useCallback(async () => {
    dispatch({ type: 'REQUEST_START' })
    try {
      const payload = await postCheckin()
      dispatch({ type: 'CHECKIN_SUCCESS', payload })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [])

  const handleReceiveAndVerify = useCallback(async () => {
    dispatch({ type: 'REQUEST_START', agentOp: 'verify', startedAt: Date.now() })
    try {
      if (state.scanData === null) {
        const scanPayload = await postScan()
        dispatch({ type: 'SCAN_SUCCESS', payload: scanPayload })
        dispatch({ type: 'REQUEST_START' })
      }
      const verifyPayload = await postAgentsVerify()
      dispatch({ type: 'AGENTS_VERIFY_SUCCESS', payload: verifyPayload })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [state.scanData])

  const handleIncidentDecision = useCallback(
    async (alertId: string, decision: 'approve' | 'dismiss') => {
      dispatch({ type: 'REQUEST_START' })
      try {
        const payload = await postIncidentDecision(alertId, decision)
        dispatch({ type: 'AGENTS_DECISION_SUCCESS', payload })
      } catch (err) {
        dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
      }
    },
    [],
  )

  const handleSendWarningAndPlan = useCallback(async () => {
    dispatch({ type: 'REQUEST_START', agentOp: 'plan', startedAt: Date.now() })
    try {
      if (state.counts === null) {
        const checkinPayload = await postCheckin()
        dispatch({ type: 'CHECKIN_SUCCESS', payload: checkinPayload })
        dispatch({ type: 'REQUEST_START' })
      }
      const planPayload = await postAgentsPlan()
      dispatch({ type: 'AGENTS_PLAN_SUCCESS', payload: planPayload })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [state.counts])

  const handleStepDecision = useCallback(
    async (
      stepId: string,
      status: 'accepted' | 'rejected',
      unitId?: string | null,
    ) => {
      dispatch({ type: 'REQUEST_START' })
      try {
        const payload = await postPlanStepDecision(stepId, {
          status,
          ...(unitId ? { unit_id: unitId } : {}),
        })
        dispatch({ type: 'AGENTS_STEPS_UPDATED', steps: payload.steps })
      } catch (err) {
        dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
      }
    },
    [],
  )

  const handleAcceptAllSteps = useCallback(async () => {
    if (!state.agentPlan) return
    const proposed = state.agentPlan.steps.filter(
      (s) => s.status === 'proposed',
    )
    if (proposed.length === 0) return
    dispatch({ type: 'REQUEST_START' })
    try {
      let latestSteps = state.agentPlan.steps
      for (const step of proposed) {
        const res = await postPlanStepDecision(step.step_id, {
          status: 'accepted',
        })
        latestSteps = res.steps
      }
      dispatch({ type: 'AGENTS_STEPS_UPDATED', steps: latestSteps })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [state.agentPlan])

  const handleExecutePlan = useCallback(async () => {
    dispatch({ type: 'REQUEST_START' })
    try {
      const payload = await postPlanExecute()
      dispatch({ type: 'AGENTS_EXECUTE_SUCCESS', payload })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [])

  const handleCitizenStatus = useCallback(
    async (req: CitizenStatusRequest) => {
      dispatch({ type: 'REQUEST_START' })
      try {
        const payload = await postCitizenStatus(req)
        dispatch({
          type: 'CITIZEN_STATUS_SUCCESS',
          payload,
          toastMessage: buildToastMessage(req, payload),
        })
      } catch (err) {
        dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
      }
    },
    [],
  )

  const handleDispatch = useCallback(async (personId: string) => {
    dispatch({ type: 'REQUEST_START', personId })
    try {
      const payload = await postDispatch(personId)
      dispatch({ type: 'DISPATCH_SUCCESS', personId, payload })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [])

  const handleSelectPerson = useCallback((personId: string) => {
    dispatch({ type: 'SELECT_PERSON', personId })
  }, [])

  const handleSelectAlert = useCallback((alertId: string) => {
    dispatch({ type: 'SELECT_ALERT', alertId })
  }, [])

  const handleOpenPhone = useCallback((personId: string) => {
    dispatch({ type: 'OPEN_PHONE', personId })
  }, [])

  const handleClosePhone = useCallback(() => {
    dispatch({ type: 'CLOSE_PHONE' })
  }, [])

  const handleReset = useCallback(async () => {
    dispatch({ type: 'REQUEST_START' })
    try {
      await postReset()
      dispatch({ type: 'RESET_SUCCESS' })
    } catch (err) {
      dispatch({ type: 'REQUEST_ERROR', message: formatApiError(err) })
    }
  }, [])

  const selectedDispatch = state.selectedPersonId
    ? state.dispatches[state.selectedPersonId]
    : undefined

  const canOpenPhone =
    state.phase === 'CHECK_IN_ACTIVE' || state.phase === 'RESCUE_DISPATCHED'

  const selectedUnlockedPerson = useMemo<Person | null>(() => {
    if (!state.selectedPersonId) return null
    const match = state.people.find(
      (p) => p.person_id === state.selectedPersonId,
    )
    return match && isUnlockedPerson(match) ? match : null
  }, [state.people, state.selectedPersonId])

  const combinedTraces = useMemo(
    () => [...state.verifyTrace, ...state.planTrace],
    [state.verifyTrace, state.planTrace],
  )

  const mapAlerts = useMemo(
    () =>
      state.mode === 'agents' && state.verifiedAlerts !== null
        ? state.verifiedAlerts
        : [],
    [state.mode, state.verifiedAlerts],
  )

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-slate-950 text-slate-100">
      <HeaderBar
        sector={state.headerSector}
        phase={state.phase}
        mode={state.mode}
        agentEngine={state.agentEngine}
        agentModel={state.agentModel}
        hasVerifiedAlerts={state.verifiedAlerts !== null}
        hasAgentPlan={state.agentPlan !== null}
        busy={state.busy}
        onModeChange={(mode) => dispatch({ type: 'SET_MODE', mode })}
        onSimulateWarning={() => void handleSimulateWarning()}
        onReset={() => void handleReset()}
      />

      {state.error && (
        <div
          role="alert"
          className="border-b border-rose-500/40 bg-rose-950/80 px-4 py-2 text-xs text-rose-200 flex items-center justify-between gap-3 shrink-0"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />
            <span>{state.error}</span>
          </div>
          <button
            type="button"
            onClick={() => dispatch({ type: 'DISMISS_ERROR' })}
            className="rounded p-0.5 text-rose-300 hover:bg-rose-900/60 hover:text-white"
            aria-label="Dismiss error"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      <KpiStrip
        metrics={state.metrics}
        counts={state.counts}
        respondersCount={state.responders.length}
      />

      <main className="flex-1 flex min-h-0 overflow-hidden">
        <div className="relative flex-1 h-full min-w-0 flex">
          <TacticalMap
            sector={state.headerSector}
            people={state.people}
            responders={state.responders}
            facilities={state.facilities}
            scanData={state.scanData}
            metrics={state.metrics}
            selectedPersonId={state.selectedPersonId}
            selectedDispatch={selectedDispatch}
            alerts={mapAlerts}
            selectedAlertId={state.selectedAlertId}
            s1Mode={state.s1Mode}
            s1Opacity={state.s1Opacity}
            flyToSeq={state.flyToSeq}
            flyToAlertSeq={state.flyToAlertSeq}
            planningPulse={state.mode === 'agents' && state.busy && state.agentOp === 'plan'}
            fitRoutesSeq={state.fitRoutesSeq}
            resetSeq={state.resetSeq}
            canOpenPhone={canOpenPhone}
            onS1ModeChange={(mode) => dispatch({ type: 'SET_S1_MODE', mode })}
            onS1OpacityChange={(opacity) =>
              dispatch({ type: 'SET_S1_OPACITY', opacity })
            }
            onSelectPerson={handleSelectPerson}
            onSelectAlert={handleSelectAlert}
            onOpenPhone={handleOpenPhone}
          />

          {canOpenPhone && state.phoneOpen && selectedUnlockedPerson && (
            <MobileDrawer
              key={selectedUnlockedPerson.person_id}
              person={selectedUnlockedPerson}
              sector={state.headerSector}
              busy={state.busy}
              hasBottomStatusBar={state.metrics !== null}
              dispatchResult={selectedDispatch}
              lastUpdate={state.lastStatusUpdate}
              onSubmitStatus={(req) => void handleCitizenStatus(req)}
              onClose={handleClosePhone}
            />
          )}
        </div>

        {state.mode === 'manual' ? (
          <TriageQueue
            key={state.resetSeq}
            phase={state.phase}
            busy={state.busy}
            dispatchingPersonId={state.dispatchingPersonId}
            people={state.people}
            triageQueue={state.triageQueue}
            responders={state.responders}
            selectedPersonId={state.selectedPersonId}
            dispatches={state.dispatches}
            toastMessage={state.toastMessage}
            onSimulateWarning={() => void handleSimulateWarning()}
            onScan={() => void handleScan()}
            onCheckin={() => void handleCheckin()}
            onSelectPerson={handleSelectPerson}
            onOpenPhone={handleOpenPhone}
            onDispatch={(personId) => void handleDispatch(personId)}
          />
        ) : (
          <AgentsPanel
            key={state.resetSeq}
            phase={state.phase}
            busy={state.busy}
            agentOp={state.busy ? state.agentOp : null}
            agentOpStartedAt={state.agentOpStartedAt}
            agentEngine={state.agentEngine}
            agentModel={state.agentModel}
            people={state.people}
            responders={state.responders}
            verifiedAlerts={state.verifiedAlerts}
            plan={state.agentPlan}
            traces={combinedTraces}
            selectedAlertId={state.selectedAlertId}
            selectedPersonId={state.selectedPersonId}
            dispatches={state.dispatches}
            toastMessage={state.toastMessage}
            onSimulateWarning={() => void handleSimulateWarning()}
            onReceiveAndVerify={() => void handleReceiveAndVerify()}
            onIncidentDecision={(alertId, dec) =>
              void handleIncidentDecision(alertId, dec)
            }
            onSendWarningAndPlan={() => void handleSendWarningAndPlan()}
            onStepDecision={(stepId, st, uid) =>
              void handleStepDecision(stepId, st, uid)
            }
            onAcceptAllSteps={() => void handleAcceptAllSteps()}
            onExecutePlan={() => void handleExecutePlan()}
            onSelectAlert={handleSelectAlert}
            onSelectPerson={handleSelectPerson}
            onOpenPhone={handleOpenPhone}
          />
        )}
      </main>
    </div>
  )
}

export default App
