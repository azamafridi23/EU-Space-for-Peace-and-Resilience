import { useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import {
  Building2,
  Check,
  ChevronDown,
  Flame,
  Info,
  Map as MapIcon,
  Mountain,
  Satellite,
  Users,
  Waves,
  XCircle,
} from 'lucide-react'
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

type ChipTone = 'good' | 'warn' | 'neutral'

function Chip({ icon, tone, children }: { icon: ReactNode; tone: ChipTone; children: ReactNode }) {
  const cls =
    tone === 'good'
      ? 'border-sky-500/35 bg-sky-500/10 text-sky-200'
      : tone === 'warn'
        ? 'border-amber-500/35 bg-amber-500/10 text-amber-200'
        : 'border-slate-700 bg-slate-900 text-slate-300'
  return (
    <span className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10.5px] font-medium ${cls}`}>
      {icon}
      {children}
    </span>
  )
}

/** Short evidence chips built from the tool numbers (no LLM text). */
function EvidenceChips({ alert, similarCount }: { alert: VerifiedAlertItem; similarCount: number }) {
  if (alert.hazard_type !== 'flood') {
    return (
      <div className="flex flex-wrap gap-1">
        <Chip icon={<Flame className="h-3 w-3" />} tone="neutral">
          No {alert.hazard_type} agent yet → human desk
        </Chip>
      </div>
    )
  }
  const radarShare = alert.satellite.new_water_share
  const radarPct = Math.round(radarShare * 100)
  const radarText = radarShare > 0 && radarShare < 0.01 ? '<1' : String(radarPct)
  const mapPct = Math.round(alert.reference.overlap_share * 100)
  const t = alert.terrain
  const terrainText = t.in_hazard
    ? t.flooded_now
      ? 'Flooded now'
      : `Water in ~${Math.round(t.t_impact_min ?? 0)} min`
    : 'Above flood level'
  return (
    <div className="flex flex-wrap gap-1">
      <Chip icon={<Satellite className="h-3 w-3" />} tone={radarPct >= 20 ? 'good' : 'neutral'}>
        Radar {radarText}% new water
      </Chip>
      <Chip icon={<Mountain className="h-3 w-3" />} tone={t.in_hazard ? 'good' : 'neutral'}>
        {terrainText}
      </Chip>
      <Chip icon={<MapIcon className="h-3 w-3" />} tone={mapPct >= 30 ? 'good' : 'neutral'}>
        Map {mapPct}%
      </Chip>
      {alert.satellite.radar_blind_share >= 0.3 && (
        <Chip icon={<Building2 className="h-3 w-3" />} tone="warn">
          Built-up: radar limited
        </Chip>
      )}
      {alert.people.vulnerable_count > 0 && (
        <Chip icon={<Users className="h-3 w-3" />} tone="warn">
          {alert.people.vulnerable_count} vulnerable
        </Chip>
      )}
      {similarCount > 0 && (
        <Chip icon={<Waves className="h-3 w-3" />} tone="neutral">
          +{similarCount} similar report{similarCount === 1 ? '' : 's'}
        </Chip>
      )}
    </div>
  )
}

export function AlertInbox({
  alerts,
  selectedAlertId,
  busy,
  onSelectAlert,
  onDecision,
}: AlertInboxProps) {
  const [openIds, setOpenIds] = useState<Set<string>>(() => new Set())
  const toggle = (id: string) =>
    setOpenIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const groupedCards = useMemo(() => {
    const primaries = alerts.filter((a) => a.duplicate_of === null)
    return primaries.map((primary) => ({
      primary,
      duplicates: alerts.filter((a) => a.duplicate_of === primary.alert_id),
    }))
  }, [alerts])

  const replayNote = alerts.flatMap((a) => a.honesty_notes).find((n) => n.startsWith('Replay'))

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-1.5 px-0.5">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
          Incoming alerts ({groupedCards.length})
        </span>
        <div className="flex items-center gap-1">
          <span className="rounded border border-indigo-500/40 bg-indigo-500/10 px-1.5 py-0.5 text-[9.5px] font-semibold tracking-wide text-indigo-300">
            SIMULATED ALERTS
          </span>
          {replayNote && (
            <span
              title={replayNote}
              className="inline-flex cursor-help items-center gap-0.5 rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[9.5px] font-semibold tracking-wide text-amber-300"
            >
              REPLAY IMAGERY
              <Info className="h-2.5 w-2.5" />
            </span>
          )}
        </div>
      </div>

      {groupedCards.map(({ primary, duplicates }) => {
        const isSelected =
          selectedAlertId === primary.alert_id ||
          duplicates.some((d) => d.alert_id === selectedAlertId)
        const isOpen = openIds.has(primary.alert_id)
        const isLowPriority =
          primary.verdict === 'CONTRADICTED' || primary.verdict === 'OUT_OF_SCOPE'
        const beforeDay = formatShortSceneDay(primary.satellite.image_before)
        const afterDay = formatShortSceneDay(primary.satellite.image_after)

        return (
          <div
            key={primary.group_id}
            onClick={() => onSelectAlert(primary.alert_id)}
            className={`rounded-lg border p-2.5 text-xs space-y-1.5 cursor-pointer transition-colors ${
              isSelected
                ? 'border-sky-400/70 bg-slate-800/90 shadow-md'
                : 'border-slate-800 bg-slate-950/75 hover:border-slate-700'
            } ${primary.decision === 'dismissed' ? 'opacity-55' : isLowPriority && !isSelected && !isOpen ? 'opacity-75' : ''}`}
          >
            {/* Verdict · source · time · credibility */}
            <div className="flex items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-1.5">
                <span
                  className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${verdictBadgeStyle(primary.verdict)}`}
                >
                  {formatAlertVerdictLabel(primary.verdict)}
                </span>
                <span className="truncate text-[11px] text-slate-400">
                  {formatAlertSourceLabel(primary.source_type)} · {primary.received_min_before_now}m ago
                </span>
              </div>
              <span
                className="shrink-0 text-[10.5px] text-slate-400"
                title="Rule-based credibility score (0–1), computed by code from the evidence"
              >
                credibility{' '}
                <strong className="font-mono text-[12px] text-slate-100">
                  {primary.credibility_score.toFixed(2)}
                </strong>
              </span>
            </div>

            {/* The report itself, two lines max */}
            <p className="line-clamp-2 leading-snug text-slate-200">&ldquo;{primary.text}&rdquo;</p>

            <EvidenceChips alert={primary} similarCount={duplicates.length} />

            {/* Gate 1 decision + details toggle */}
            <div className="flex items-center gap-1.5 pt-0.5">
              <button
                type="button"
                disabled={busy}
                onClick={(e) => {
                  e.stopPropagation()
                  onDecision(primary.alert_id, 'approve')
                }}
                className={`inline-flex items-center justify-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                  primary.decision === 'approved'
                    ? 'bg-emerald-500 text-slate-950'
                    : 'border border-emerald-500/40 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25'
                } disabled:cursor-not-allowed disabled:opacity-50`}
              >
                <Check className="h-3.5 w-3.5" />
                {primary.decision === 'approved' ? 'Approved' : 'Approve'}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={(e) => {
                  e.stopPropagation()
                  onDecision(primary.alert_id, 'dismiss')
                }}
                className={`inline-flex items-center justify-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${
                  primary.decision === 'dismissed'
                    ? 'bg-slate-700 text-slate-100'
                    : 'border border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200'
                } disabled:cursor-not-allowed disabled:opacity-50`}
              >
                <XCircle className="h-3.5 w-3.5" />
                {primary.decision === 'dismissed' ? 'Dismissed' : 'Dismiss'}
              </button>
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={(e) => {
                  e.stopPropagation()
                  toggle(primary.alert_id)
                }}
                className="ml-auto inline-flex items-center gap-0.5 rounded px-1.5 py-1 text-[11px] font-medium text-sky-300 hover:text-sky-200"
              >
                {isOpen ? 'Hide' : 'Details'}
                <ChevronDown className={`h-3.5 w-3.5 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
              </button>
            </div>

            {isOpen && (
              <div className="space-y-2 border-t border-slate-800 pt-2" onClick={(e) => e.stopPropagation()}>
                {/* Agent explanation */}
                <div>
                  <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
                    Agent explanation
                  </div>
                  <p className="text-[11px] leading-relaxed text-slate-200">{primary.explanation}</p>
                </div>

                {/* Rule-based credibility score breakdown */}
                <div className="rounded border border-slate-800/90 bg-slate-900/75 p-2 space-y-1">
                  <div className="flex items-center justify-between text-[10.5px] text-slate-400">
                    <span>Rule-based credibility score</span>
                    <span>
                      severity <strong className="text-slate-200">{primary.severity.toFixed(2)}</strong>
                    </span>
                  </div>
                  {primary.credibility_factors.map((f) => {
                    const maxMag = MAX_FACTOR_MAGNITUDE[f.factor] ?? 0.5
                    const pct = Math.min(100, Math.round((Math.abs(f.contribution) / maxMag) * 100))
                    const isNeg = f.contribution < 0
                    return (
                      <div key={f.factor} className="grid grid-cols-[108px_1fr_44px] items-center gap-2 text-[10.5px]">
                        <span className="truncate text-slate-400">{formatCredibilityFactorLabel(f.factor)}</span>
                        <div className="h-1.5 overflow-hidden rounded-full bg-slate-800">
                          <div
                            className={`h-full rounded-full ${isNeg ? 'bg-rose-400' : 'bg-sky-400'}`}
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

                {/* Raw evidence numbers */}
                <div className="rounded border border-slate-800 bg-slate-950/90 px-2.5 py-1.5 text-[10.5px] text-slate-300 space-y-0.5">
                  <div>
                    <span className="text-slate-400">Radar:</span> Sentinel-1 VV{' '}
                    <strong className="font-mono">
                      {primary.satellite.before_median_db.toFixed(1)} → {primary.satellite.after_median_db.toFixed(1)} dB
                    </strong>{' '}
                    ({beforeDay} → {afterDay}) · new water {Math.round(primary.satellite.new_water_share * 100)}% ·
                    built-up {Math.round(primary.satellite.radar_blind_share * 100)}%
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
                    <span className="text-slate-400">Reference:</span> UNOSAT ICEYE overlap{' '}
                    {Math.round(primary.reference.overlap_share * 100)}% · {primary.evidence_age}
                  </div>
                </div>

                {/* Grouped similar reports */}
                {duplicates.map((dup) => (
                  <div
                    key={dup.alert_id}
                    onClick={() => onSelectAlert(dup.alert_id)}
                    className="cursor-pointer rounded border border-slate-800 bg-slate-900/90 px-2.5 py-1.5 text-[11px] space-y-0.5"
                  >
                    <div className="text-[10px] font-semibold text-sky-300">
                      Similar report · {dup.alert_id} ({formatAlertSourceLabel(dup.source_type)},{' '}
                      {dup.received_min_before_now}m ago)
                    </div>
                    <div className="text-slate-300">&ldquo;{dup.text}&rdquo;</div>
                  </div>
                ))}

                {/* Honesty notes */}
                {primary.honesty_notes.length > 0 && (
                  <div className="space-y-0.5 text-[10.5px] italic text-slate-400">
                    {primary.honesty_notes.map((note) => (
                      <div key={note}>{note}</div>
                    ))}
                  </div>
                )}

                <div className="text-[10px] text-slate-500">Report IDs: {primary.merged_alert_ids.join(', ')}</div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
