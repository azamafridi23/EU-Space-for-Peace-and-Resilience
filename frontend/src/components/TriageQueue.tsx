import { useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Navigation,
  Radar,
  Radio,
  Send,
} from 'lucide-react'
import {
  EWSS_ACTION_TOOLTIP,
  FACTOR_MAX_WEIGHTS,
  formatChannelLabel,
  formatFactorLabel,
  formatScore,
  formatTEvacuate,
  formatTImpact,
  formatTriageStatusLabel,
  formatVulnerabilityTag,
  KINEIS_TOOLTIP,
  T_EVACUATE_TOOLTIP,
  T_IMPACT_TOOLTIP,
} from '../format'
import type {
  DispatchResponse,
  OperatorState,
  PersonRecord,
  QueueFilter,
  Responder,
  TriageItem,
} from '../types'
import { isUnlockedPerson } from '../types'
import { DispatchPanel } from './DispatchPanel'

interface TriageQueueProps {
  phase: OperatorState
  busy: boolean
  dispatchingPersonId: string | null
  people: PersonRecord[]
  triageQueue: TriageItem[]
  responders: Responder[]
  selectedPersonId: string | null
  dispatches: Record<string, DispatchResponse>
  toastMessage: string | null
  onSimulateWarning: () => void
  onScan: () => void
  onCheckin: () => void
  onSelectPerson: (personId: string) => void
  onOpenPhone: (personId: string) => void
  onDispatch: (personId: string) => void
}

function isMedicalOrWheelchair(item: TriageItem): boolean {
  return item.vulnerability_tags.some(
    (t) => t === 'wheelchair' || t === 'oxygen_dependent' || t === 'dialysis',
  )
}

function hasSurvivabilityGap(item: TriageItem): boolean {
  return item.t_evacuate_min > item.t_impact_min
}

export function TriageQueue({
  phase,
  busy,
  dispatchingPersonId,
  people,
  triageQueue,
  responders,
  selectedPersonId,
  dispatches,
  toastMessage,
  onSimulateWarning,
  onScan,
  onCheckin,
  onSelectPerson,
  onOpenPhone,
  onDispatch,
}: TriageQueueProps) {
  const [activeFilter, setActiveFilter] = useState<QueueFilter>('all')

  const silentInZoneCount = useMemo(
    () =>
      people.filter(
        (p) =>
          isUnlockedPerson(p) &&
          p.in_zone &&
          p.checkin_status === 'NO_RESPONSE',
      ).length,
    [people],
  )

  const rankByPersonId = useMemo(() => {
    const map = new Map<string, number>()
    triageQueue.forEach((item, index) => {
      map.set(item.person_id, index + 1)
    })
    return map
  }, [triageQueue])

  const filterCounts = useMemo(
    () => ({
      all: triageQueue.length,
      medical: triageQueue.filter(isMedicalOrWheelchair).length,
      silent: triageQueue.filter((i) => i.checkin_status === 'NO_RESPONSE')
        .length,
      gap: triageQueue.filter(hasSurvivabilityGap).length,
    }),
    [triageQueue],
  )

  const filteredQueue = useMemo(() => {
    switch (activeFilter) {
      case 'medical':
        return triageQueue.filter(isMedicalOrWheelchair)
      case 'silent':
        return triageQueue.filter((i) => i.checkin_status === 'NO_RESPONSE')
      case 'gap':
        return triageQueue.filter(hasSurvivabilityGap)
      case 'all':
        return triageQueue
    }
  }, [triageQueue, activeFilter])

  // Every in-zone resident, including SAFE_CONFIRMED ones who are not in the queue,
  // so the operator can open any resident's simulated phone without hunting pins.
  const inZoneResidents = useMemo(
    () =>
      people
        .filter((p): p is Extract<PersonRecord, { name: string }> =>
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
    const fromQueue = triageQueue.find((i) => i.person_id === selectedPersonId)
    if (fromQueue) return fromQueue.name
    const fromPeople = people.find((p) => p.person_id === selectedPersonId)
    return fromPeople && isUnlockedPerson(fromPeople) ? fromPeople.name : null
  }, [triageQueue, people, selectedPersonId])

  const showQueue =
    phase === 'CHECK_IN_ACTIVE' || phase === 'RESCUE_DISPATCHED'

  return (
    <aside className="w-[410px] shrink-0 border-l border-slate-800 bg-slate-900/80 flex flex-col h-full overflow-hidden">
      {/* Live re-score toast */}
      {toastMessage && (
        <div
          role="status"
          className="border-b border-sky-500/40 bg-sky-950/90 px-3.5 py-2 text-xs font-medium text-sky-200 shrink-0"
        >
          {toastMessage}
        </div>
      )}

      {/* Action Gate */}
      <div className="border-b border-slate-800 bg-slate-950/70 p-3.5 space-y-2 shrink-0">
        {phase === 'IDLE' && (
          <>
            <div className="text-xs text-slate-300 leading-relaxed">
              Receive district-level Kakhovka dam breach warning for the Kherson
              sector. No public alert is sent yet.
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

        {phase === 'WARNING_RECEIVED' && (
          <>
            <div className="text-xs text-slate-300 leading-relaxed">
              Verify flood extent from precomputed Sentinel-1 radar + Copernicus
              elevation model and identify already-flooded roads.
            </div>
            <button
              type="button"
              onClick={onScan}
              disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 rounded-md bg-sky-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
            >
              <Radar className="h-4 w-4" />
              Scan &amp; Verify Sector
            </button>
          </>
        )}

        {phase === 'HAZARD_CONFIRMED' && (
          <>
            <div className="text-xs text-slate-300 leading-relaxed">
              Trigger Galileo EWSS warning broadcast (one-way) to the hazard
              area and collect replies via SMS, Kinéis tracker, or wardens.
            </div>
            <button
              type="button"
              onClick={onCheckin}
              disabled={busy}
              title={EWSS_ACTION_TOOLTIP}
              className="w-full inline-flex items-center justify-center gap-2 rounded-md bg-rose-500 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-400 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
            >
              <Send className="h-4 w-4" />
              Confirm &amp; Send Warning
            </button>
          </>
        )}

        {showQueue && (
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-200">
              Priority Rescue Queue
            </span>
            <span className="text-slate-300">
              <strong>{triageQueue.length}</strong> people need attention ·{' '}
              <strong className="text-rose-400">{silentInZoneCount}</strong>{' '}
              silent
            </span>
          </div>
        )}

        {showQueue && inZoneResidents.length > 0 && (
          <label className="flex items-center gap-2 text-[11px] text-slate-400">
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
              <option value="">Open any in-zone resident's phone…</option>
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

      {/* Selected Dispatch Panel */}
      {showQueue && selectedDispatch && selectedPersonName && (
        <div className="border-b border-slate-800 bg-slate-950/50 p-3 shrink-0">
          <DispatchPanel
            personName={selectedPersonName}
            dispatch={selectedDispatch}
            responders={responders}
          />
        </div>
      )}

      {/* Filter Chips */}
      {showQueue && (
        <div className="border-b border-slate-800 bg-slate-900 px-3 py-2 flex flex-wrap gap-1.5 shrink-0">
          {(
            [
              ['all', 'All', filterCounts.all],
              ['medical', 'Wheelchair / Med', filterCounts.medical],
              ['silent', 'Silent', filterCounts.silent],
              ['gap', "Can't Outrun", filterCounts.gap],
            ] as const
          ).map(([key, label, count]) => {
            const active = activeFilter === key
            return (
              <button
                key={key}
                type="button"
                onClick={() => setActiveFilter(key)}
                className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
                  active
                    ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                    : 'bg-slate-800/80 text-slate-400 border border-slate-700/70 hover:text-slate-200'
                }`}
              >
                {label} ({count})
              </button>
            )
          })}
        </div>
      )}

      {/* Queue Body */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
        {!showQueue && (
          <div className="rounded-md border border-slate-800/80 bg-slate-950/40 p-4 text-xs text-slate-400 leading-relaxed">
            {phase === 'IDLE' &&
              'Standby mode. Simulate an upstream warning to load registered positions (identities stay locked until emergency check-in is activated).'}
            {phase === 'WARNING_RECEIVED' &&
              '150 synthetic resident positions loaded as NOT_ASKED (names and vulnerability tags remain locked). Run Scan & Verify Sector to map flood evidence and blocked streets.'}
            {phase === 'HAZARD_CONFIRMED' &&
              'Hazard area and blocked streets confirmed on map. Click Confirm & Send Warning to broadcast the one-way Galileo EWSS alert and rank residents needing rescue.'}
          </div>
        )}

        {showQueue && filteredQueue.length === 0 && (
          <div className="rounded-md border border-slate-800 bg-slate-950/40 p-4 text-xs text-slate-400 text-center">
            No residents match this filter.
          </div>
        )}

        {showQueue &&
          filteredQueue.map((item) => {
            const rank = rankByPersonId.get(item.person_id) ?? 0
            const isSelected = selectedPersonId === item.person_id
            const itemDispatch = dispatches[item.person_id]
            const isDispatching = dispatchingPersonId === item.person_id
            const gap = hasSurvivabilityGap(item)

            return (
              <div
                key={item.person_id}
                onClick={() => onSelectPerson(item.person_id)}
                className={`rounded-lg border p-3 text-xs transition-colors cursor-pointer space-y-2 ${
                  isSelected
                    ? 'border-sky-400/70 bg-slate-800/90 shadow-md'
                    : 'border-slate-800 bg-slate-950/75 hover:border-slate-700'
                }`}
              >
                {/* Top row: rank, name, age, priority score */}
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] font-bold text-slate-200">
                        #{rank}
                      </span>
                      <span className="font-semibold text-sm text-slate-100 truncate">
                        {item.name}
                      </span>
                      <span className="text-slate-400 shrink-0">
                        · {item.age} y
                      </span>
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-[10px] uppercase tracking-wider text-slate-400">
                      Priority score
                    </div>
                    <div className="text-sm font-bold text-slate-100">
                      {formatScore(item.score)}
                    </div>
                  </div>
                </div>

                {/* Status & uncertainty badges */}
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      item.status === 'UNREACHABLE_HIGH_PRIORITY'
                        ? 'bg-rose-500/20 text-rose-300 border border-rose-500/35'
                        : 'bg-amber-500/20 text-amber-300 border border-amber-500/35'
                    }`}
                  >
                    {formatTriageStatusLabel(item.status)}
                  </span>
                  {item.checkin_status === 'NEED_HELP' && (
                    <span className="rounded bg-white/15 border border-white/40 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                      Replied NEED HELP
                    </span>
                  )}
                  {item.uncertainty === 'HIGH' && (
                    <span className="rounded bg-slate-800 border border-slate-700 px-1.5 py-0.5 text-[10px] text-slate-300">
                      Status unknown (no reply)
                    </span>
                  )}
                </div>

                {/* Vulnerability tag chips */}
                {item.vulnerability_tags.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {item.vulnerability_tags.map((tag) => (
                      <span
                        key={tag}
                        className="rounded bg-slate-800/90 border border-slate-700/80 px-1.5 py-0.5 text-[10px] text-slate-300"
                      >
                        {formatVulnerabilityTag(tag)}
                      </span>
                    ))}
                  </div>
                )}

                {/* Survivability timing comparison */}
                <div className="rounded border border-slate-800/90 bg-slate-900/90 px-2.5 py-1.5 space-y-1">
                  <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11px] text-slate-200">
                    <span
                      className="underline decoration-dotted cursor-help"
                      title={T_EVACUATE_TOOLTIP}
                    >
                      Needs{' '}
                      <strong>{formatTEvacuate(item.t_evacuate_min)}</strong> to
                      reach dry ground
                    </span>
                    <span className="text-slate-500">·</span>
                    <span
                      className="underline decoration-dotted cursor-help"
                      title={T_IMPACT_TOOLTIP}
                    >
                      water arrives{' '}
                      <strong>{formatTImpact(item.t_impact_min)}</strong>
                    </span>
                  </div>
                  {gap && (
                    <div className="inline-flex items-center gap-1 rounded bg-rose-500/20 border border-rose-500/40 px-1.5 py-0.5 text-[10px] font-semibold text-rose-300">
                      <AlertTriangle className="h-3 w-3" />
                      Can&apos;t outrun the water
                    </div>
                  )}
                </div>

                {/* Check-in channel / silence line + Open phone link */}
                <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400">
                  {item.checkin_status === 'NO_RESPONSE' ? (
                    <span>
                      {item.signal_lost
                        ? 'Signal lost: device no longer reachable, status unknown'
                        : `Silent ${item.minutes_silent} min`}
                    </span>
                  ) : (
                    <span
                      title={
                        item.checkin_channel === 'kineis'
                          ? KINEIS_TOOLTIP
                          : undefined
                      }
                    >
                      Replied {formatChannelLabel(item.checkin_channel)}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation()
                      onOpenPhone(item.person_id)
                    }}
                    className="shrink-0 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10.5px] font-medium text-sky-300 hover:border-sky-500/50 hover:text-sky-200 transition-colors"
                  >
                    📱 Open phone
                  </button>
                </div>

                {/* Explainable Why breakdown bars */}
                <div className="space-y-1 pt-0.5">
                  <div className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                    Why ranked here
                  </div>
                  {item.reasons.map((r) => {
                    const maxW = FACTOR_MAX_WEIGHTS[r.factor]
                    const pct =
                      maxW > 0
                        ? Math.min(100, Math.round((r.contribution / maxW) * 100))
                        : 0
                    return (
                      <div
                        key={r.factor}
                        className="grid grid-cols-[128px_1fr_40px] items-center gap-2 text-[11px]"
                      >
                        <span className="text-slate-300 truncate">
                          {formatFactorLabel(r.factor, item.minutes_silent)}
                        </span>
                        <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              r.factor === 'survivability_gap' && r.value > 0
                                ? 'bg-rose-400'
                                : 'bg-sky-400'
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="text-right font-mono text-[10px] text-slate-400">
                          +{r.contribution.toFixed(2)}
                        </span>
                      </div>
                    )
                  })}
                </div>

                {/* Dispatch action button */}
                <div className="pt-1">
                  {itemDispatch && itemDispatch.unit_id !== null ? (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        onSelectPerson(item.person_id)
                      }}
                      className="w-full inline-flex items-center justify-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-semibold text-emerald-300 hover:bg-emerald-500/25 transition-colors"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Unit {itemDispatch.unit_id} en route
                    </button>
                  ) : itemDispatch && itemDispatch.green_route === null ? (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        onSelectPerson(item.person_id)
                      }}
                      className="w-full inline-flex items-center justify-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-semibold text-amber-300 hover:bg-amber-500/25 transition-colors"
                    >
                      <AlertTriangle className="h-3.5 w-3.5" />
                      {itemDispatch.suggested_boat_unit !== null
                        ? 'Boat unit needed'
                        : (itemDispatch.reason ?? 'No unit available')}
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={busy || isDispatching}
                      onClick={(e) => {
                        e.stopPropagation()
                        onDispatch(item.person_id)
                      }}
                      className="w-full inline-flex items-center justify-center gap-1.5 rounded-md bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
                    >
                      <Navigation className="h-3.5 w-3.5" />
                      {isDispatching ? 'Dispatching…' : 'Dispatch Nearest Unit'}
                    </button>
                  )}
                </div>
              </div>
            )
          })}
      </div>
    </aside>
  )
}
