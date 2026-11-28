export type VulnerabilityTag =
  | 'wheelchair'
  | 'elderly'
  | 'lives_alone'
  | 'oxygen_dependent'
  | 'dialysis'
  | 'child_care'
  | 'aid_worker'

export type CheckinStatus = 'NOT_ASKED' | 'SAFE' | 'NEED_HELP' | 'NO_RESPONSE'
export type CheckinChannel = 'cell_sms' | 'kineis' | 'warden' | 'none'
export type CitizenReplyStatus = 'SAFE' | 'NEED_HELP' | 'SIGNAL_LOST'
export type ReplyChannel = 'cell_sms' | 'kineis' | 'warden'
export type ResponderType = 'ambulance' | 'boat' | 'warden' | 'ngo_team'
export type OsnmaStatus = 'AUTHENTICATED' | 'FAILED' | 'UNAVAILABLE'
export type ResponderStatus = 'AVAILABLE' | 'DISPATCHED'
export type HazardEvidence = 'radar' | 'terrain' | 'both'
export type PersonHazardEvidence = 'radar' | 'terrain' | 'both' | 'near_zone'
export type FacilityType = 'hospital' | 'clinic' | 'school'
export type TriageStatus =
  | 'SAFE_CONFIRMED'
  | 'UNREACHABLE_HIGH_PRIORITY'
  | 'AT_RISK_REACHABLE'
export type UncertaintyLevel = 'HIGH' | 'LOW'
export type FactorName =
  | 'hazard'
  | 'vulnerability'
  | 'silence'
  | 'no_reply'
  | 'need_help'
  | 'survivability_gap'

export type OperatorState =
  | 'IDLE'
  | 'WARNING_RECEIVED'
  | 'HAZARD_CONFIRMED'
  | 'CHECK_IN_ACTIVE'
  | 'RESCUE_DISPATCHED'

export type QueueFilter = 'all' | 'medical' | 'silent' | 'gap'

export interface GeoJsonGeometry {
  type: string
  coordinates: unknown
}

export interface GeoJsonFeature<P = Record<string, unknown>> {
  type: 'Feature'
  properties: P
  geometry: GeoJsonGeometry
}

export interface GeoJsonFeatureCollection<P = Record<string, unknown>> {
  type: 'FeatureCollection'
  features: Array<GeoJsonFeature<P>>
}

export interface PersonPublic {
  person_id: string
  lat: number
  lon: number
  position_accuracy_m: number
  checkin_status: 'NOT_ASKED'
  synthetic: boolean
}

export interface Person {
  person_id: string
  name: string
  age: number
  vulnerability_tags: VulnerabilityTag[]
  walking_speed_mps: number
  lat: number
  lon: number
  position_accuracy_m: number
  checkin_status: CheckinStatus
  checkin_channel: CheckinChannel
  minutes_silent: number
  signal_lost: boolean
  synthetic: boolean
  triage_status: TriageStatus
  in_zone: boolean
  score: number
}

export type PersonRecord = Person | PersonPublic

export function isUnlockedPerson(person: PersonRecord): person is Person {
  return 'name' in person
}

export interface Responder {
  unit_id: string
  type: ResponderType
  lat: number
  lon: number
  position_accuracy_m: number
  osnma_status: OsnmaStatus
  kineis_iot_online: boolean
  status: ResponderStatus
  synthetic: boolean
}

export interface Metrics {
  impact_area_km2: number
  radar_confirmed_share: number
  reference_name: string
  reference_iou: number | null
  reference_iou_city_bank: number | null
  people_in_zone: number
  unreachable_high_priority: number | null
  verified_units: number
  impact_area_city_bank_km2: number
  flooded_now_share: number
  blocked_roads_count: number
  blocked_roads_km: number
  radar_recall_city_bank: number
}

export interface Counts {
  total: number
  in_zone: number
  safe_confirmed: number
  need_help: number
  no_response: number
  unreachable_high_priority: number
  at_risk_reachable: number
}

export interface Reason {
  factor: FactorName
  value: number
  contribution: number
}

export interface TriageItem {
  person_id: string
  name: string
  age: number
  vulnerability_tags: VulnerabilityTag[]
  score: number
  status: TriageStatus
  uncertainty: UncertaintyLevel
  reasons: Reason[]
  t_evacuate_min: number
  t_impact_min: number
  minutes_silent: number
  checkin_channel: CheckinChannel
  checkin_status: CheckinStatus
  signal_lost: boolean
  lat: number
  lon: number
  hazard_evidence: PersonHazardEvidence
}

export interface SectorEvent {
  date: string
  breach_time: string
  rise_start: string
  peak_time: string
  hours_to_peak: number
  scenario_now: string
  normal_level_m: number
  peak_level_m: number
  dem_source: string
  s1_before: string
  s1_after: string
  sources: string[]
}

export interface SectorInfo {
  sector_id: string
  name: string
  bbox: [number, number, number, number]
  overlay_corners: [
    [number, number],
    [number, number],
    [number, number],
    [number, number],
  ]
  event: SectorEvent
}

export interface OverlaysInfo {
  before_url: string
  after_url: string
  corners: [
    [number, number],
    [number, number],
    [number, number],
    [number, number],
  ]
}

export interface DestinationFacility {
  facility_id: string
  name: string
  type: FacilityType
}

export interface SkippedUnverifiedUnit {
  unit_id: string
  type: ResponderType
  osnma_status: OsnmaStatus
  trust_label: 'UNVERIFIED'
  safe_distance_m: number
}

export interface SuggestedBoatUnit {
  unit_id: string
  straight_line_m: number
}

export interface RouteProperties {
  length_m: number
  unit_id?: string
  unit_type?: ResponderType
}

export interface RouteFeature {
  type: 'Feature'
  properties: RouteProperties
  geometry: {
    type: 'LineString'
    coordinates: Array<[number, number]>
  }
}

export interface DispatchRequest {
  person_id: string
}

export interface DispatchResponse {
  unit_id: string | null
  unit_type: ResponderType | null
  red_route: RouteFeature | null
  green_route: RouteFeature | null
  green_leg_to_person_m: number | null
  blocked_crossed: number
  eta_min: number | null
  eta_total_min: number | null
  eta_assumption: string
  destination_facility: DestinationFacility | null
  person_snap_m: number
  skipped_unverified: SkippedUnverifiedUnit[]
  reason: string | null
  suggested_boat_unit: SuggestedBoatUnit | null
}

export interface HazardFeatureProperties {
  evidence: HazardEvidence
  t_impact_min: number
}

export interface BlockedRoadProperties {
  u: number
  v: number
  key: number
  t_flood_min: number
}

export interface FacilityFeatureProperties {
  facility_id: string
  name: string
  type: FacilityType
  osm_id: string
  source: string
  status_verified: boolean
}

export interface SectorResponse {
  sector: SectorInfo
  people: PersonRecord[]
  responders: Responder[]
  facilities: GeoJsonFeatureCollection<FacilityFeatureProperties>
}

export interface ScanResponse {
  hazard: GeoJsonFeatureCollection<HazardFeatureProperties>
  blocked_roads: GeoJsonFeatureCollection<BlockedRoadProperties>
  overlays: OverlaysInfo
  metrics: Metrics
}

export interface CheckinResponse {
  people: Person[]
  triage_queue: TriageItem[]
  counts: Counts
  metrics: Metrics
}

export interface CitizenStatusRequest {
  person_id: string
  status: CitizenReplyStatus
  channel?: ReplyChannel | null
}

export interface CitizenStatusResponse {
  person: Person
  triage_queue: TriageItem[]
  counts: Counts
  metrics: Metrics
  previous_rank: number | null
  new_rank: number | null
}

export interface CitizenStatusUpdateSummary {
  personId: string
  previousRank: number | null
  newRank: number | null
}

export interface ResetResponse {
  ok: boolean
}

export interface HealthResponse {
  status: string
}
