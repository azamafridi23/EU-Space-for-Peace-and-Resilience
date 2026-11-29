"""Pydantic schemas for Phase 4b agent tools, structured LLM outputs, and /api/agents/*."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas import (
    DestinationFacility,
    DispatchResponse,
    Responder,
    ResponderType,
    SuggestedBoatUnit,
)

AgentEngine = Literal["llm", "rules"]
AlertSourceType = Literal["official", "sensor", "citizen_app", "social_media"]
AlertHazardType = Literal["flood", "fire"]
AlertVerdict = Literal["CORROBORATED", "UNCONFIRMED", "CONTRADICTED", "OUT_OF_SCOPE"]
RecommendedAction = Literal[
    "approve_incident",
    "request_more_info",
    "dismiss",
    "route_to_human",
]
OperatorAlertDecision = Literal["pending", "approved", "dismissed"]
PlanActionType = Literal["dispatch_road_unit", "request_boat", "monitor"]
PlanStepStatus = Literal["proposed", "accepted", "rejected", "executed"]
TraceAgentName = Literal["verification", "supervisor", "flood_response"]
TraceEventType = Literal["tool_call", "llm", "fallback", "decision"]
CredibilityFactorName = Literal[
    "satellite",
    "source",
    "corroboration",
    "contradiction",
]


# ---------------------------------------------------------------------------
# Tool return models (every tool carries source + notes)
# ---------------------------------------------------------------------------


class SatelliteEvidenceResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float
    lon: float
    radius_m: float
    before_median_db: float
    after_median_db: float
    new_water_share: float
    radar_blind_share: float
    image_before: str
    image_after: str
    hours_after_scenario_time: float
    source: str
    notes: list[str]


class TerrainFloodResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float
    lon: float
    in_hazard: bool
    evidence_class: str | None
    t_impact_min: float | None
    flooded_now: bool
    elevation_m: float | None
    spill_level_m: float | None
    peak_level_m: float
    above_peak_level: bool
    source: str
    notes: list[str]


class ReferenceMapResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float
    lon: float
    radius_m: float
    overlap_share: float
    reference_name: str
    source: str
    notes: list[str]


class RelatedAlertItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    source_type: AlertSourceType
    distance_m: float
    text: str


class RelatedReportsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    hazard_type: AlertHazardType
    nearby_alerts: list[RelatedAlertItem]
    independent_sources_count: int
    source: str
    notes: list[str]


class PeopleAtRiskResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float
    lon: float
    radius_m: float
    registered_count: int
    vulnerable_count: int
    in_zone_count: int
    source: str
    notes: list[str]


class SituationSummaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    impact_area_km2: float
    impact_area_city_bank_km2: float
    blocked_roads_count: int
    blocked_roads_km: float
    people_in_zone: int
    unreachable_high_priority: int | None
    triage_queue_count: int
    verified_units: int
    source: str
    notes: list[str]


class QueuePersonSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rank: int
    person_id: str
    name: str
    age: int
    vulnerability_tags: list[str]
    score: float
    status: str
    checkin_status: str
    t_evacuate_min: float
    t_impact_min: float
    top_reasons: list[str]


class PriorityQueueResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float
    lon: float
    radius_m: float
    total_in_radius: int
    items: list[QueuePersonSummary]
    source: str
    notes: list[str]


class PlanRouteSummaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_id: str
    reachable_by_road: bool
    unit_id: str | None
    unit_type: ResponderType | None
    green_leg_to_person_m: float | None
    green_total_m: float | None
    red_length_m: float | None
    blocked_crossed: int
    eta_min: float | None
    eta_total_min: float | None
    eta_assumption: str
    destination_facility: DestinationFacility | None
    reason: str | None
    suggested_boat_unit: SuggestedBoatUnit | None
    source: str
    notes: list[str]


class ResponderPoolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    responders: list[Responder]
    available_authenticated_road_ids: list[str]
    available_authenticated_boat_ids: list[str]
    source: str
    notes: list[str]


class NearestBoatResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_id: str
    suggested_boat: SuggestedBoatUnit | None
    source: str
    notes: list[str]


# ---------------------------------------------------------------------------
# Structured LLM output models (used with ProviderStrategy)
# ---------------------------------------------------------------------------


class VerificationNote(BaseModel):
    """Structured explanation produced by the Alert Verification Agent."""

    model_config = ConfigDict(extra="forbid")

    explanation: str
    recommended_action: RecommendedAction


class FloodDraftItem(BaseModel):
    """Single rescue proposal from the Flood Response specialist agent."""

    model_config = ConfigDict(extra="forbid")

    person_id: str
    action: PlanActionType
    unit_id: str | None = None
    reason: str


class FloodProposal(BaseModel):
    """Structured response from the Flood Response specialist agent."""

    model_config = ConfigDict(extra="forbid")

    proposals: list[FloodDraftItem]


class SupervisorStepDraft(BaseModel):
    """Single step proposed by the Supervisor before deterministic allocation."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    person_id: str
    action: PlanActionType
    unit_id: str | None = None
    reason: str


class RoutedToHumanItem(BaseModel):
    """Incident handed directly to a human operator when no specialist exists."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    hazard_type: AlertHazardType
    reason: str


class PlanDraft(BaseModel):
    """Structured response from the Supervisor Agent."""

    model_config = ConfigDict(extra="forbid")

    summary: str
    steps: list[SupervisorStepDraft]
    routed_to_human: list[RoutedToHumanItem]


# ---------------------------------------------------------------------------
# Trace, Inbox, Plan, and API contracts
# ---------------------------------------------------------------------------


class TraceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    t_ms: float
    agent: TraceAgentName
    event: TraceEventType
    summary: str


class CredibilityFactor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factor: CredibilityFactorName
    value: float
    weight: float
    contribution: float


class VerifiedAlertItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    group_id: str
    duplicate_of: str | None
    merged_alert_ids: list[str]
    source_type: AlertSourceType
    hazard_type: AlertHazardType
    text: str
    lat: float
    lon: float
    radius_m: float
    received_min_before_now: int
    synthetic: bool
    verdict: AlertVerdict
    credibility_score: float
    credibility_factors: list[CredibilityFactor]
    severity: float
    inbox_rank_score: float
    rank: int
    recommended_action: RecommendedAction
    explanation: str
    evidence_age: str
    honesty_notes: list[str]
    satellite: SatelliteEvidenceResult
    terrain: TerrainFloodResult
    reference: ReferenceMapResult
    related: RelatedReportsResult
    people: PeopleAtRiskResult
    decision: OperatorAlertDecision


class MergedIncident(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_id: str
    hazard_type: AlertHazardType
    lat: float
    lon: float
    radius_m: float
    alert_ids: list[str]
    group_ids: list[str]


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_id: str
    incident_id: str
    person_id: str
    person_name: str
    action: PlanActionType
    unit_id: str | None
    unit_type: ResponderType | None
    eta_min: float | None
    eta_total_min: float | None
    eta_assumption: str
    blocked_crossed: int
    destination_facility: DestinationFacility | None
    suggested_boat_unit: SuggestedBoatUnit | None = None
    reason: str
    status: PlanStepStatus


class AgentStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine: AgentEngine
    model: str
    api_key_present: bool


class VerifyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alerts: list[VerifiedAlertItem]
    engine: AgentEngine
    model: str
    trace: list[TraceEntry]


class IncidentDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "dismiss"]


class IncidentDecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group_id: str
    affected_alert_ids: list[str]
    decision: OperatorAlertDecision
    alerts: list[VerifiedAlertItem]


class PlanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incidents: list[MergedIncident]
    summary: str
    steps: list[PlanStep]
    routed_to_human: list[RoutedToHumanItem]
    allocation_notes: list[str]
    engine: AgentEngine
    model: str
    trace: list[TraceEntry]


class StepDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["accepted", "rejected"]
    unit_id: str | None = None


class StepDecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: PlanStep
    steps: list[PlanStep]


class ExecutePlanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    executed_step_ids: list[str]
    dispatches: dict[str, DispatchResponse]
    steps: list[PlanStep]
    responders: list[Responder]
