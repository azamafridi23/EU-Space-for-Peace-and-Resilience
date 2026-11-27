import { useCallback, useEffect, useReducer } from 'react'
import { AlertTriangle, X } from 'lucide-react'
import {
  ApiError,
  getKhersonSector,
  postCheckin,
  postDispatch,
  postReset,
  postScan,
} from './api'
import { HeaderBar } from './components/HeaderBar'
import { KpiStrip } from './components/KpiStrip'
import { TacticalMap } from './components/TacticalMap'
import { TriageQueue } from './components/TriageQueue'
import type {
  CheckinResponse,
  Counts,
  DispatchResponse,
  FacilityFeatureProperties,
  GeoJsonFeatureCollection,
  Metrics,
  OperatorState,
  PersonRecord,
  Responder,
  ScanResponse,
  SectorInfo,
  SectorResponse,
  TriageItem,
} from './types'

interface AppState {
  phase: OperatorState
  busy: boolean
  dispatchingPersonId: string | null
  error: string | null
  headerSector: SectorInfo | null
  people: PersonRecord[]
  responders: Responder[]
  facilities: GeoJsonFeatureCollection<FacilityFeatureProperties> | null
  scanData: ScanResponse | null
  metrics: Metrics | null
  counts: Counts | null
  triageQueue: TriageItem[]
  selectedPersonId: string | null
  dispatches: Record<string, DispatchResponse>
  s1Mode: 'after' | 'before'
  s1Opacity: number
  flyToSeq: number
  fitRoutesSeq: number
  resetSeq: number
}

type AppAction =
  | { type: 'REQUEST_START'; personId?: string }
  | { type: 'REQUEST_ERROR'; message: string }
  | { type: 'DISMISS_ERROR' }
  | { type: 'INIT_HEADER_SUCCESS'; sector: SectorInfo }
  | { type: 'SIMULATE_WARNING_SUCCESS'; payload: SectorResponse }
  | { type: 'SCAN_SUCCESS'; payload: ScanResponse }
  | { type: 'CHECKIN_SUCCESS'; payload: CheckinResponse }
  | {
      type: 'DISPATCH_SUCCESS'
      personId: string
      payload: DispatchResponse
    }
  | { type: 'SELECT_PERSON'; personId: string }
  | { type: 'SET_S1_MODE'; mode: 'after' | 'before' }
  | { type: 'SET_S1_OPACITY'; opacity: number }
  | { type: 'RESET_SUCCESS' }

const INITIAL_STATE: AppState = {
  phase: 'IDLE',
  busy: false,
  dispatchingPersonId: null,
  error: null,
  headerSector: null,
  people: [],
  responders: [],
  facilities: null,
  scanData: null,
  metrics: null,
  counts: null,
  triageQueue: [],
  selectedPersonId: null,
  dispatches: {},
  s1Mode: 'after',
  s1Opacity: 0.6,
  flyToSeq: 0,
  fitRoutesSeq: 0,
  resetSeq: 0,
}

function reducer(state: AppState, action: AppAction): AppState {
  switch (action.type) {
    case 'REQUEST_START':
      return {
        ...state,
        busy: true,
        dispatchingPersonId: action.personId ?? null,
        error: null,
      }

    case 'REQUEST_ERROR':
      return {
        ...state,
        busy: false,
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
        phase: 'HAZARD_CONFIRMED',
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
        phase: 'CHECK_IN_ACTIVE',
        busy: false,
        people: action.payload.people,
        triageQueue: action.payload.triage_queue,
        counts: action.payload.counts,
        metrics: action.payload.metrics,
        selectedPersonId: topPersonId,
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

    case 'SELECT_PERSON':
      return {
        ...state,
        selectedPersonId: action.personId,
        flyToSeq: state.flyToSeq + 1,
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
        headerSector: state.headerSector,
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

export function App() {
  const [state, dispatch] = useReducer(reducer, INITIAL_STATE)

  useEffect(() => {
    let cancelled = false
    async function syncBackendOnMount() {
      dispatch({ type: 'REQUEST_START' })
      try {
        await postReset()
        const sectorResp = await getKhersonSector()
        if (!cancelled) {
          dispatch({ type: 'INIT_HEADER_SUCCESS', sector: sectorResp.sector })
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

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-slate-950 text-slate-100">
      <HeaderBar
        sector={state.headerSector}
        phase={state.phase}
        busy={state.busy}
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
        <TacticalMap
          sector={state.headerSector}
          people={state.people}
          responders={state.responders}
          facilities={state.facilities}
          scanData={state.scanData}
          metrics={state.metrics}
          selectedPersonId={state.selectedPersonId}
          selectedDispatch={selectedDispatch}
          s1Mode={state.s1Mode}
          s1Opacity={state.s1Opacity}
          flyToSeq={state.flyToSeq}
          fitRoutesSeq={state.fitRoutesSeq}
          resetSeq={state.resetSeq}
          onS1ModeChange={(mode) => dispatch({ type: 'SET_S1_MODE', mode })}
          onS1OpacityChange={(opacity) =>
            dispatch({ type: 'SET_S1_OPACITY', opacity })
          }
          onSelectPerson={handleSelectPerson}
        />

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
          onSimulateWarning={() => void handleSimulateWarning()}
          onScan={() => void handleScan()}
          onCheckin={() => void handleCheckin()}
          onSelectPerson={handleSelectPerson}
          onDispatch={(personId) => void handleDispatch(personId)}
        />
      </main>
    </div>
  )
}

export default App
