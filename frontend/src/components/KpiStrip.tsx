import { AlertTriangle, Layers, ShieldCheck, Users } from 'lucide-react'
import { formatKm2 } from '../format'
import type { Counts, Metrics } from '../types'

interface KpiStripProps {
  metrics: Metrics | null
  counts: Counts | null
  respondersCount: number
}

export function KpiStrip({ metrics, counts, respondersCount }: KpiStripProps) {
  const hasScan = metrics !== null
  const hasCheckin = counts !== null

  const peopleInZone = hasCheckin
    ? String(counts.in_zone)
    : hasScan
      ? String(metrics.people_in_zone)
      : '—'

  const unreachableHighPriority = hasCheckin
    ? String(counts.unreachable_high_priority)
    : '—'

  const verifiedUnits =
    hasScan && respondersCount > 0
      ? `${metrics.verified_units} of ${respondersCount}`
      : '—'

  return (
    <section className="grid grid-cols-4 gap-3 border-b border-slate-800 bg-slate-900/60 px-4 py-2 shrink-0">
      <div className="flex items-center justify-between rounded-md border border-slate-800/90 bg-slate-950/70 px-3 py-1.5">
        <div>
          <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
            Impact area
          </div>
          <div className="mt-0.5 flex items-baseline gap-2">
            <span className="text-lg font-semibold text-slate-100">
              {hasScan ? `${formatKm2(metrics.impact_area_km2)} km²` : '—'}
            </span>
            {hasScan && (
              <span className="text-xs text-slate-400">
                ({formatKm2(metrics.impact_area_city_bank_km2)} km² city bank)
              </span>
            )}
          </div>
        </div>
        <Layers className="h-4 w-4 text-rose-400 shrink-0" />
      </div>

      <div className="flex items-center justify-between rounded-md border border-slate-800/90 bg-slate-950/70 px-3 py-1.5">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              People in zone
            </span>
            <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.2 text-[10px] font-semibold tracking-wide text-amber-300">
              SYNTHETIC DATA
            </span>
          </div>
          <div className="mt-0.5 flex items-baseline gap-2">
            <span className="text-lg font-semibold text-slate-100">
              {peopleInZone}
            </span>
            {hasScan && (
              <span className="text-xs text-slate-400">
                in flood or ≤ 300 m
              </span>
            )}
          </div>
        </div>
        <Users className="h-4 w-4 text-amber-400 shrink-0" />
      </div>

      <div className="flex items-center justify-between rounded-md border border-slate-800/90 bg-slate-950/70 px-3 py-1.5">
        <div>
          <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
            Unreachable high-priority
          </div>
          <div className="mt-0.5 flex items-baseline gap-2">
            <span
              className={`text-lg font-semibold ${
                hasCheckin && counts.unreachable_high_priority > 0
                  ? 'text-rose-400'
                  : 'text-slate-100'
              }`}
            >
              {unreachableHighPriority}
            </span>
            {hasCheckin && (
              <span className="text-xs text-slate-400">no reply · highest risk</span>
            )}
          </div>
        </div>
        <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />
      </div>

      <div
        className="flex items-center justify-between rounded-md border border-slate-800/90 bg-slate-950/70 px-3 py-1.5 cursor-help"
        title="Galileo OSNMA authenticated receivers"
      >
        <div>
          <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
            Verified units
          </div>
          <div className="mt-0.5 flex items-baseline gap-2">
            <span className="text-lg font-semibold text-emerald-400">
              {verifiedUnits}
            </span>
            {hasScan && (
              <span className="text-xs text-slate-400">OSNMA authenticated</span>
            )}
          </div>
        </div>
        <ShieldCheck className="h-4 w-4 text-emerald-400 shrink-0" />
      </div>
    </section>
  )
}
