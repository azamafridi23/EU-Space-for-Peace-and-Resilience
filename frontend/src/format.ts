import type {
  AgentEngine,
  AlertSourceType,
  AlertVerdict,
  CheckinChannel,
  CredibilityFactorName,
  FacilityType,
  FactorName,
  HazardEvidence,
  PersonHazardEvidence,
  PlanActionType,
  ReplyChannel,
  ResponderType,
  SectorInfo,
  TriageStatus,
  VulnerabilityTag,
} from './types'

export const FACTOR_MAX_WEIGHTS: Record<FactorName, number> = {
  hazard: 1.5,
  vulnerability: 1.5,
  silence: 1.0,
  no_reply: 1.0,
  need_help: 1.0,
  survivability_gap: 2.0,
}

export const T_IMPACT_TOOLTIP =
  'Model estimate: linear water rise, 30 m elevation model'

export const T_EVACUATE_TOOLTIP =
  "Straight-line walk to dry mainland at this person's walking speed"

export const SCENARIO_TIME_TOOLTIP =
  'Labelled demo time during the rising flood, not a historical alert time'

export const EWSS_ACTION_TOOLTIP =
  'EWSS warning broadcast to the hazard area; replies arrive via SMS, Kinéis tracker or wardens'

export const KINEIS_TOOLTIP =
  'Kinéis satellite IoT tracker (commercial, not part of the EU Space Programme)'

const MONTHS = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
] as const

export function formatApproxMinutes(
  minutes: number | null | undefined,
  zeroLabel: string,
): string {
  if (minutes == null || Number.isNaN(minutes)) return '—'
  if (minutes <= 0) return zeroLabel
  if (minutes < 120) {
    const rounded5 = Math.max(5, Math.round(minutes / 5) * 5)
    return `≈ ${rounded5} min`
  }
  const roundedHours = Math.round(minutes / 60)
  return `≈ ${roundedHours} h`
}

export function formatTImpact(minutes: number | null | undefined): string {
  return formatApproxMinutes(minutes, 'flooded now')
}

export function formatTEvacuate(minutes: number | null | undefined): string {
  return formatApproxMinutes(minutes, '0 min')
}

export function formatEta(minutes: number | null | undefined): string {
  if (minutes == null || Number.isNaN(minutes)) return '—'
  return `≈ ${Math.max(1, Math.round(minutes))} min`
}

export function formatScore(score: number | null | undefined): string {
  if (score == null || Number.isNaN(score)) return '—'
  return score.toFixed(2)
}

export function formatSharePercent(share: number | null | undefined): string {
  if (share == null || Number.isNaN(share)) return '—'
  return `${Math.round(share * 100)}`
}

export function formatKm2(km2: number | null | undefined): string {
  if (km2 == null || Number.isNaN(km2)) return '—'
  return km2.toFixed(1)
}

export function formatScenarioTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso)
  if (!match) return iso
  const year = match[1]
  const monthIdx = Number(match[2]) - 1
  const day = Number(match[3])
  const hh = match[4]
  const mm = match[5]
  const month = MONTHS[monthIdx] ?? match[2]
  return `${day} ${month} ${year}, ${hh}:${mm} (Kyiv time)`
}

export function formatSceneDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso)
  if (!match) return iso
  const monthIdx = Number(match[2]) - 1
  const day = Number(match[3])
  const hh = match[4]
  const mm = match[5]
  const month = MONTHS[monthIdx] ?? match[2]
  return `${day} ${month}, ${hh}:${mm} UTC`
}

export function formatFactorLabel(
  factor: FactorName,
  minutesSilent: number,
): string {
  switch (factor) {
    case 'survivability_gap':
      return "Can't outrun the water"
    case 'hazard':
      return 'In flood zone'
    case 'vulnerability':
      return 'Vulnerability'
    case 'need_help':
      return 'Asked for help'
    case 'no_reply':
      return 'No reply'
    case 'silence':
      return `Silent for ${minutesSilent} min`
  }
}

export function formatChannelLabel(channel: CheckinChannel): string {
  switch (channel) {
    case 'cell_sms':
      return 'via SMS'
    case 'kineis':
      return 'via Kinéis tracker'
    case 'warden':
      return 'via warden'
    case 'none':
      return 'no reply'
  }
}

export function formatReplySentLabel(
  channel: ReplyChannel | CheckinChannel,
): string {
  switch (channel) {
    case 'cell_sms':
      return 'Sent via SMS (cell network)'
    case 'kineis':
      return 'Sent via Kinéis satellite tracker'
    case 'warden':
      return 'Reported by local warden'
    case 'none':
      return 'No return channel'
  }
}

export interface EwssAlertContent {
  headline: string
  bodyLines: readonly [string, string, string]
  issuedLine: string
}

export function formatEwssAlert(
  sector: SectorInfo | null | undefined,
): EwssAlertContent {
  const sectorName = sector?.name ?? 'Kherson Sector'
  const issuedTime = formatScenarioTime(sector?.event.scenario_now)
  return {
    headline: `⚠ FLOOD WARNING — ${sectorName}`,
    bodyLines: [
      'Water is rising along the Dnipro after the Kakhovka dam breach.',
      'Move to higher ground or upper floors now. Do not walk or drive through water.',
      'If you need help, reply by SMS, press SOS on your Kinéis tracker, or tell your local warden.',
    ],
    issuedLine: `Issued ${issuedTime}`,
  }
}

export function formatVulnerabilityTag(tag: VulnerabilityTag): string {
  switch (tag) {
    case 'wheelchair':
      return 'Wheelchair'
    case 'oxygen_dependent':
      return 'Oxygen'
    case 'dialysis':
      return 'Dialysis'
    case 'elderly':
      return 'Elderly'
    case 'lives_alone':
      return 'Lives alone'
    case 'child_care':
      return 'Child care'
    case 'aid_worker':
      return 'Aid worker'
  }
}

export function formatFacilityType(type: FacilityType): string {
  switch (type) {
    case 'school':
      return 'school (assumed shelter)'
    case 'hospital':
      return 'hospital'
    case 'clinic':
      return 'clinic'
  }
}

export function formatEvidenceLabel(
  evidence: HazardEvidence | PersonHazardEvidence,
): string {
  switch (evidence) {
    case 'radar':
    case 'both':
      return 'Confirmed (Sentinel-1 radar)'
    case 'terrain':
      return 'Predicted (elevation model)'
    case 'near_zone':
      return 'Near flood zone (≤ 300 m)'
  }
}

export function formatTriageStatusLabel(status: TriageStatus): string {
  switch (status) {
    case 'UNREACHABLE_HIGH_PRIORITY':
      return 'Unreachable · High priority'
    case 'AT_RISK_REACHABLE':
      return 'At risk · Reachable'
    case 'SAFE_CONFIRMED':
      return 'Safe confirmed'
  }
}

export function formatResponderTypeLabel(type: ResponderType): string {
  switch (type) {
    case 'ambulance':
      return 'Ambulance'
    case 'boat':
      return 'Rescue boat'
    case 'warden':
      return 'Civil warden'
    case 'ngo_team':
      return 'NGO field team'
  }
}

export function formatShortSceneDay(iso: string | null | undefined): string {
  if (!iso) return '—'
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  if (!match) return iso
  const monthIdx = Number(match[2]) - 1
  const day = Number(match[3])
  const month = MONTHS[monthIdx] ?? match[2]
  return `${day} ${month}`
}

export function formatAlertVerdictLabel(verdict: AlertVerdict): string {
  switch (verdict) {
    case 'CORROBORATED':
      return 'Corroborated'
    case 'UNCONFIRMED':
      return 'Unconfirmed'
    case 'CONTRADICTED':
      return 'Contradicted'
    case 'OUT_OF_SCOPE':
      return 'Out of scope'
  }
}

export function formatAlertSourceLabel(source: AlertSourceType): string {
  switch (source) {
    case 'official':
      return 'Official authority'
    case 'sensor':
      return 'Field sensor'
    case 'citizen_app':
      return 'Citizen app'
    case 'social_media':
      return 'Social media'
  }
}

export function formatCredibilityFactorLabel(
  factor: CredibilityFactorName,
): string {
  switch (factor) {
    case 'satellite':
      return 'Satellite / DEM'
    case 'source':
      return 'Source reliability'
    case 'corroboration':
      return 'Nearby reports'
    case 'contradiction':
      return 'Open-ground dry'
  }
}

export function formatPlanActionLabel(action: PlanActionType): string {
  switch (action) {
    case 'dispatch_road_unit':
      return 'Dispatch road unit'
    case 'request_boat':
      return 'Request rescue boat'
    case 'monitor':
      return 'Monitor'
  }
}

export function formatEngineBadgeLabel(
  engine: AgentEngine,
  model: string,
): string {
  if (engine === 'rules') {
    return 'AI offline: rule-based fallback'
  }
  if (model === 'claude-opus-5-5') {
    return 'AI: Claude Opus 5.5'
  }
  return `AI: ${model}`
}
