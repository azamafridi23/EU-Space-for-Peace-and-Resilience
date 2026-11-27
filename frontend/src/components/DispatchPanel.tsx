import {
  AlertTriangle,
  Hospital,
  Navigation,
  ShieldAlert,
  ShieldCheck,
  Ship,
} from 'lucide-react'
import {
  formatEta,
  formatFacilityType,
  formatResponderTypeLabel,
} from '../format'
import type { DispatchResponse, Responder } from '../types'

interface DispatchPanelProps {
  personName: string
  dispatch: DispatchResponse
  responders: Responder[]
}

export function DispatchPanel({
  personName,
  dispatch,
  responders,
}: DispatchPanelProps) {
  if (dispatch.green_route === null) {
    const isBoatCase = dispatch.suggested_boat_unit !== null
    return (
      <div className="rounded-md border border-amber-500/40 bg-amber-950/35 p-3 text-xs space-y-2">
        <div className="flex items-center gap-2 font-semibold text-amber-300">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
          <span>{dispatch.reason ?? 'No safe road route — boat unit needed'}</span>
        </div>
        <div className="text-slate-300">
          Target resident: <strong className="text-slate-100">{personName}</strong>
        </div>
        {isBoatCase && dispatch.suggested_boat_unit && (() => {
          const boat = responders.find(
            (r) => r.unit_id === dispatch.suggested_boat_unit?.unit_id,
          )
          const boatAuthLabel =
            boat == null || boat.osnma_status === 'AUTHENTICATED'
              ? 'OSNMA Authenticated'
              : 'OSNMA Unverified'
          return (
            <div className="flex items-center gap-2 rounded border border-amber-500/30 bg-slate-950/70 px-2.5 py-1.5 text-amber-200">
              <Ship className="h-4 w-4 text-sky-400 shrink-0" />
              <span>
                Suggested boat:{' '}
                <strong>{dispatch.suggested_boat_unit.unit_id}</strong> (
                {Math.round(dispatch.suggested_boat_unit.straight_line_m)} m
                straight-line · {boatAuthLabel})
              </span>
            </div>
          )
        })()}
        {dispatch.red_route !== null && (
          <div className="text-[11px] text-slate-400">
            No road unit dispatched. Normal GPS route shown on map crosses{' '}
            <strong className="text-rose-300">{dispatch.blocked_crossed}</strong>{' '}
            flooded road(s).
          </div>
        )}
      </div>
    )
  }

  const matchedUnit = responders.find((r) => r.unit_id === dispatch.unit_id)
  const isAuthenticated =
    matchedUnit == null || matchedUnit.osnma_status === 'AUTHENTICATED'

  return (
    <div className="rounded-md border border-emerald-500/35 bg-emerald-950/25 p-3 text-xs space-y-2">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-emerald-300">
          <Navigation className="h-3.5 w-3.5 shrink-0" />
          <span>
            {dispatch.unit_id}{' '}
            {dispatch.unit_type
              ? `· ${formatResponderTypeLabel(dispatch.unit_type)}`
              : ''}
          </span>
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
            isAuthenticated
              ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
              : 'bg-amber-500/20 text-amber-300 border border-amber-500/30'
          }`}
        >
          {isAuthenticated ? (
            <>
              <ShieldCheck className="h-3 w-3" />
              Authenticated
            </>
          ) : (
            <>
              <ShieldAlert className="h-3 w-3" />
              Unverified
            </>
          )}
        </span>
      </div>

      <div className="text-slate-300 flex flex-wrap items-center gap-x-2 gap-y-1">
        <span>
          En route to <strong className="text-slate-100">{personName}</strong>:
        </span>
        <span
          className="font-semibold text-emerald-300 underline decoration-dotted cursor-help"
          title={dispatch.eta_assumption}
        >
          ETA {formatEta(dispatch.eta_min)}
        </span>
        <span
          className="text-slate-400 cursor-help"
          title={dispatch.eta_assumption}
        >
          ({formatEta(dispatch.eta_total_min)} total to facility)
        </span>
      </div>

      {dispatch.destination_facility && (
        <div className="flex items-start gap-1.5 text-slate-300">
          <Hospital className="h-3.5 w-3.5 text-sky-400 shrink-0 mt-0.5" />
          <span>
            Destination:{' '}
            <strong className="text-slate-100">
              {dispatch.destination_facility.name}
            </strong>{' '}
            <span className="text-slate-400">
              ({formatFacilityType(dispatch.destination_facility.type)} · status
              not verified)
            </span>
          </span>
        </div>
      )}

      <div className="text-slate-300">
        Normal GPS route crosses{' '}
        <strong className="text-rose-400">{dispatch.blocked_crossed}</strong>{' '}
        flooded road(s).
      </div>

      {dispatch.skipped_unverified.length > 0 && (
        <div className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-1 text-[11px] text-amber-200">
          Skipped closer unit(s):{' '}
          {dispatch.skipped_unverified
            .map((u) => `${u.unit_id} (Unverified)`)
            .join(', ')}
        </div>
      )}

      {dispatch.person_snap_m > 50 && (
        <div className="text-[11px] text-slate-400">
          Route ends {Math.round(dispatch.person_snap_m)} m from the person
          (nearest drivable road)
        </div>
      )}
    </div>
  )
}
