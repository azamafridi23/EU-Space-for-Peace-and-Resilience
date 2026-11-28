import { useMemo } from 'react'
import { Check, Flame, Waves, XCircle } from 'lucide-react'
import {
  formatAlertSourceLabel,
  formatAlertVerdictLabel,
  formatCredibilityFactorLabel,
  formatShortSceneDay,
} from '../format'
import type { AlertVerdict, VerifiedAlertItem } from '../types'

interface AlertInboxProps {
  alerts: VerifiedAlertItem[]
  selectedAlertId: string | null
  busy: boolean
  onSelectAlert: (alertId: string) => void
  onDecision: (alertId: string, decision: 'approve' | 'dismiss') => void
}

function verdictBadgeStyle(verdict: AlertVerdict): string {
  switch (verdict) {
    case 'CORROBORATED':
      return 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
    case 'UNCONFIRMED':
      return 'bg-amber-500/20 text-amber-300 border-amber-500/40'
    case 'CONTRADICTED':
      return 'bg-rose-500/20 text-rose-300 border-rose-500/40'
    case 'OUT_OF_SCOPE':
      return 'bg-slate-700/40 text-slate-300 border-slate-600/60'
  }
}

const MAX_FACTOR_MAGNITUDE: Record<string, number> = {
  satellite: 0.45,
  source: 0.25,
  corroboration: 0.2,
  contradiction: 0.5,
}

export function AlertInbox({
  alerts,
  selectedAlertId,
  busy,
  onSelectAlert,
  onDecision,
}: AlertInboxProps) {
  const groupedCards = useMemo(() => {
    const primaries = alerts.filter((a) => a.duplicate_of === null)
    return primaries.map((primary) => ({
      primary,
      duplicates: alerts.filter((a) => a.duplicate_of === primary.alert_id),
    }))
  }, [alerts])

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-1.5 px-0.5">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
          Alert Verification Inbox ({groupedCards.length} groups · {alerts.length}{' '}
          reports)
        </span>
        <div className="flex items-center gap-1">
          <span className="rounded border border-indigo-500/40 bg-indigo-500/10 px-1.5 py-0.2 text-[9.5px] font-semibold tracking-wide text-indigo-300">
            SIMULATED ALERTS
          </span>
          <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.2 text-[9.5px] font-semibold tracking-wide text-amber-300">
            SYNTHETIC DATA
          </span>
        </div>
      </div>

      {groupedCards.map(({ primary, duplicates }) => {
        const isSelected =
          selectedAlertId === primary.alert_id ||
          duplicates.some((d) => d.alert_id === selectedAlertId)
        const beforeDay = formatShortSceneDay(primary.satellite.image_before)
        const afterDay = formatShortSceneDay(primary.satellite.image_after)

        return (
          <div
            key={primary.group_id}
            onClick={() => onSelectAlert(primary.alert_id)}
            className={`rounded-lg border p-3 text-xs space-y-2 cursor-pointer transition-colors ${
              isSelected
                ? 'border-sky-400/70 bg-slate-800/90 shadow-md'
                : 'border-slate-800 bg-slate-950/75 hover:border-slate-700'
            } ${primary.decision === 'dismissed' ? 'opacity-60' : ''}`}
          >
            {/* Header: ID, hazard, source, verdict badge */}
            <div className="flex items-start justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-100">
                  {primary.merged_alert_ids.join(' + ')}
                </span>
                <span className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] font-medium text-slate-300">
                  {primary.hazard_type === 'fire' ? (
                    <Flame className="h-3 w-3 text-orange-400" />
                  ) : (
                    <Waves className="h-3 w-3 text-sky-400" />
                  )}
                  {primary.hazard_type}
                </span>
                <span className="text-[11px] text-slate-400">
                  {formatAlertSourceLabel(primary.source_type)} ·{' '}
                  {primary.received_min_before_now}m ago
                </span>
              </div>

              <span
                className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${verdictBadgeStyle(primary.verdict)}`}
              >
                {formatAlertVerdictLabel(primary.verdict)}
              </span>
            </div>

            {/* Alert report text */}
            <p className="text-slate-200 leading-snug">
              &ldquo;{primary.text}&rdquo;
            </p>

            {/* Grouped duplicate reports */}
            {duplicates.map((dup) => (
              <div
                key={dup.alert_id}
                onClick={(e) => {
                  e.stopPropagation()
                  onSelectAlert(dup.alert_id)
                }}
                className="rounded border border-slate-800 bg-slate-900/90 px-2.5 py-1.5 text-[11px] space-y-0.5"
              >
                <div className="text-[10px] font-semibold text-sky-300">
                  Grouped corroborating report · {dup.alert_id} (
                  {formatAlertSourceLabel(dup.source_type)}, {dup.received_min_before_now}m
                  ago)
                </div>
                <div className="text-slate-300">&ldquo;{dup.text}&rdquo;</div>
              </div>
            ))}

            {/* Rule-based credibility score + severity + vulnerable people */}
            <div className="rounded border border-slate-800/90 bg-slate-900/75 p-2 space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <span className="text-slate-300">
                  Rule-based credibility score:{' '}
                  <strong className="text-slate-100">
                    {primary.credibility_score.toFixed(2)}
                  </strong>
                </span>
                <span className="text-slate-400">
                  Severity{' '}
                  <strong className="text-slate-200">
                    {primary.severity.toFixed(2)}
                  </strong>{' '}
                  ·{' '}
                  <strong className="text-amber-300">
                    {primary.people.vulnerable_count}
                  </strong>{' '}
                  vulnerable nearby
                </span>
              </div>

              <div className="space-y-1">
                {primary.credibility_factors.map((f) => {
                  const maxMag = MAX_FACTOR_MAGNITUDE[f.factor] ?? 0.5
                  const pct = Math.min(
                    100,
                    Math.round((Math.abs(f.contribution) / maxMag) * 100),
                  )
                  const isNeg = f.contribution < 0
                  return (
                    <div
                      key={f.factor}
                      className="grid grid-cols-[108px_1fr_44px] items-center gap-2 text-[10.5px]"
                    >
                      <span className="text-slate-400 truncate">
                        {formatCredibilityFactorLabel(f.factor)}
                      </span>
                      <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            isNeg ? 'bg-rose-400' : 'bg-sky-400'
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <span className="text-right font-mono text-[10px] text-slate-400">
                        {f.contribution >= 0 ? '+' : ''}
                        {f.contribution.toFixed(2)}
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>

            {/* Agent explanation */}
            <p className="text-[11px] text-slate-200 leading-relaxed">
              {primary.explanation}
            </p>

            {/* Evidence panel */}
            <div className="rounded border border-slate-800 bg-slate-950/90 px-2.5 py-1.5 text-[10.5px] text-slate-300 space-y-0.5">
              <div>
                <span className="text-slate-400">Radar:</span> Sentinel-1 VV{' '}
                <strong className="font-mono">
                  {primary.satellite.before_median_db.toFixed(1)} →{' '}
                  {primary.satellite.after_median_db.toFixed(1)} dB
                </strong>{' '}
                (before {beforeDay} / after {afterDay}) · new water{' '}
                {Math.round(primary.satellite.new_water_share * 100)}% · blind{' '}
                {Math.round(primary.satellite.radar_blind_share * 100)}%
              </div>
              <div>
                <span className="text-slate-400">Terrain:</span>{' '}
                {primary.terrain.in_hazard
                  ? `${primary.terrain.evidence_class ?? 'hazard'} zone · ${
                      primary.terrain.flooded_now
                        ? 'flooded now'
                        : `arrives ≈ ${Math.round(primary.terrain.t_impact_min ?? 0)} min`
                    }`
                  : `outside flood zone (spill ${primary.terrain.spill_level_m ?? '—'} m vs crest ${primary.terrain.peak_level_m} m)`}
              </div>
              <div>
                <span className="text-slate-400">Reference:</span> UNOSAT ICEYE
                overlap {Math.round(primary.reference.overlap_share * 100)}% ·{' '}
                {primary.evidence_age}
              </div>
            </div>

            {/* Honesty notes */}
            {primary.honesty_notes.length > 0 && (
              <div className="space-y-0.5 text-[10.5px] italic text-slate-400">
                {primary.honesty_notes.map((note) => (
                  <div key={note}>{note}</div>
                ))}
              </div>
            )}

            {/* Human Gate 1 buttons: Approve as incident / Dismiss */}
            <div className="pt-1 flex items-center gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={(e) => {
                  e.stopPropagation()
                  onDecision(primary.alert_id, 'approve')
                }}
                className={`flex-1 inline-flex items-center justify-center gap-1 rounded-md px-2.5 py-1.5 text-[11px] font-semibold transition-colors ${
                  primary.decision === 'approved'
                    ? 'bg-emerald-500 text-slate-950'
                    : 'border border-emerald-500/40 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25'
                } disabled:cursor-not-allowed disabled:opacity-50`}
              >
                <Check className="h-3.5 w-3.5" />
                {primary.decision === 'approved'
                  ? 'Approved incident'
                  : 'Approve as incident'}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={(e) => {
                  e.stopPropagation()
                  onDecision(primary.alert_id, 'dismiss')
                }}
                className={`inline-flex items-center justify-center gap-1 rounded-md px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                  primary.decision === 'dismissed'
                    ? 'bg-slate-700 text-slate-100'
                    : 'border border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200'
                } disabled:cursor-not-allowed disabled:opacity-50`}
              >
                <XCircle className="h-3.5 w-3.5" />
                {primary.decision === 'dismissed' ? 'Dismissed' : 'Dismiss'}
              </button>
            </div>
          </div>
        )
      })}
    </div>
  )
}
