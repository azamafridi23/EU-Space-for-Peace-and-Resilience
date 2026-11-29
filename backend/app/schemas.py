"""Pydantic v2 request and response schemas for the LIFELINE EU operator API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

VulnerabilityTag = Literal[
    "wheelchair",
    "elderly",
    "lives_alone",
    "oxygen_dependent",
    "dialysis",
    "child_care",
    "aid_worker",
]
CheckinStatus = Literal["NOT_ASKED", "SAFE", "NEED_HELP", "NO_RESPONSE"]
CheckinChannel = Literal["cell_sms", "kineis", "warden", "none"]
CitizenReplyStatus = Literal["SAFE", "NEED_HELP", "SIGNAL_LOST"]
ReplyChannel = Literal["cell_sms", "kineis", "warden"]
ResponderType = Literal["ambulance", "boat", "warden", "ngo_team"]
OsnmaStatus = Literal["AUTHENTICATED", "FAILED", "UNAVAILABLE"]
ResponderStatus = Literal["AVAILABLE", "DISPATCHED"]
HazardEvidence = Literal["radar", "terrain", "both"]
PersonHazardEvidence = Literal["radar", "terrain", "both", "near_zone"]
FacilityType = Literal["hospital", "clinic", "school"]
TriageStatus = Literal["SAFE_CONFIRMED", "UNREACHABLE_HIGH_PRIORITY", "AT_RISK_REACHABLE"]
UncertaintyLevel = Literal["HIGH", "LOW"]
FactorName = Literal[
    "hazard",
    "vulnerability",
    "silence",
    "no_reply",
    "need_help",
    "survivability_gap",
]


class PersonPublic(BaseModel):
    """Positions-only citizen record returned before an emergency check-in is activated."""

    model_config = ConfigDict(extra="forbid")

    person_id: str
    lat: float
    lon: float
    position_accuracy_m: float
    checkin_status: Literal["NOT_ASKED"]
    synthetic: bool


class Person(BaseModel):
    """Full synthetic resident record unlocked after check-in, including triage status."""

    model_config = ConfigDict(extra="forbid")

    person_id: str
    name: str
    age: int
    vulnerability_tags: list[VulnerabilityTag]
    walking_speed_mps: float
    lat: float
    lon: float
    position_accuracy_m: float
    checkin_status: CheckinStatus
    checkin_channel: CheckinChannel
    minutes_silent: int
    signal_lost: bool = False
    synthetic: bool
    triage_status: TriageStatus
    in_zone: bool
    score: float


class Responder(BaseModel):
    """Synthetic field responder unit with simulated Galileo OSNMA receiver status."""

    model_config = ConfigDict(extra="forbid")

    unit_id: str
    type: ResponderType
    lat: float
    lon: float
    position_accuracy_m: float
    osnma_status: OsnmaStatus
    kineis_iot_online: bool
    status: ResponderStatus
    synthetic: bool


class Metrics(BaseModel):
    """Precomputed sector impact and validation metrics, updated at check-in."""

    model_config = ConfigDict(extra="forbid")

    impact_area_km2: float
    radar_confirmed_share: float
    reference_name: str
    reference_iou: float | None
    reference_iou_city_bank: float | None
    people_in_zone: int
    unreachable_high_priority: int | None
    verified_units: int
    impact_area_city_bank_km2: float
    flooded_now_share: float
    blocked_roads_count: int
    blocked_roads_km: float
    radar_recall_city_bank: float


class Counts(BaseModel):
    """Summary counts across the 150 registered residents after check-in."""

    model_config = ConfigDict(extra="forbid")

    total: int
    in_zone: int
    safe_confirmed: int
    need_help: int
    no_response: int
    unreachable_high_priority: int
    at_risk_reachable: int


class Reason(BaseModel):
    """Single rule-based factor contribution in the explainable priority score."""

    model_config = ConfigDict(extra="forbid")

    factor: FactorName
    value: float
    contribution: float


class TriageItem(BaseModel):
    """Ranked rescue queue entry with per-factor priority score breakdown."""

    model_config = ConfigDict(extra="forbid")

    person_id: str
    name: str
    age: int
    vulnerability_tags: list[VulnerabilityTag]
    score: float
    status: TriageStatus
    uncertainty: UncertaintyLevel
    reasons: list[Reason]
    t_evacuate_min: float
    t_impact_min: float
    minutes_silent: int
    checkin_channel: CheckinChannel
    checkin_status: CheckinStatus
    signal_lost: bool = False
    lat: float
    lon: float
    hazard_evidence: PersonHazardEvidence


class SectorEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    breach_time: str
    rise_start: str
    peak_time: str
    hours_to_peak: int
    scenario_now: str
    normal_level_m: float
    peak_level_m: float
    dem_source: str
    s1_before: str
    s1_after: str
    sources: list[str]


class SectorInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sector_id: str
    name: str
    bbox: list[float]
    overlay_corners: list[list[float]]
    event: SectorEvent


class OverlaysInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    before_url: str
    after_url: str
    corners: list[list[float]]


class DestinationFacility(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facility_id: str
    name: str
    type: FacilityType


class SkippedUnverifiedUnit(BaseModel):
    """Closer responder skipped because its Galileo OSNMA status is not AUTHENTICATED."""

    model_config = ConfigDict(extra="forbid")

    unit_id: str
    type: ResponderType
    osnma_status: OsnmaStatus
    trust_label: Literal["UNVERIFIED"] = "UNVERIFIED"
    safe_distance_m: float


class SuggestedBoatUnit(BaseModel):
    """Fallback boat unit suggested when flooded streets cut off every safe road route."""

    model_config = ConfigDict(extra="forbid")

    unit_id: str
    straight_line_m: float


class DispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_id: str


class DispatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit_id: str | None
    unit_type: ResponderType | None
    red_route: dict[str, Any] | None
    green_route: dict[str, Any] | None
    green_leg_to_person_m: float | None
    blocked_crossed: int
    eta_min: float | None
    eta_total_min: float | None
    eta_assumption: str
    destination_facility: DestinationFacility | None
    person_snap_m: float
    skipped_unverified: list[SkippedUnverifiedUnit]
    reason: str | None = None
    suggested_boat_unit: SuggestedBoatUnit | None = None


class SectorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sector: SectorInfo
    people: list[Person | PersonPublic]
    responders: list[Responder]
    facilities: dict[str, Any]


class ScanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hazard: dict[str, Any]
    blocked_roads: dict[str, Any]
    overlays: OverlaysInfo
    metrics: Metrics


class CheckinResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    people: list[Person]
    triage_queue: list[TriageItem]
    counts: Counts
    metrics: Metrics


class CitizenStatusRequest(BaseModel):
    """Simulated citizen reply or device signal loss submitted from the phone card."""

    model_config = ConfigDict(extra="forbid")

    person_id: str
    status: CitizenReplyStatus
    channel: ReplyChannel | None = None

    @model_validator(mode="after")
    def _validate_channel_for_status(self) -> CitizenStatusRequest:
        if self.status in ("SAFE", "NEED_HELP") and self.channel is None:
            raise ValueError(
                f"channel is required when status is '{self.status}' "
                "(expected 'cell_sms', 'kineis', or 'warden')."
            )
        if self.status == "SIGNAL_LOST" and self.channel is not None:
            raise ValueError(
                "channel must be omitted or null when status is 'SIGNAL_LOST'."
            )
        return self


class CitizenStatusResponse(BaseModel):
    """Updated triage queue, counts, metrics, and 1-based rank delta after a citizen reply."""

    model_config = ConfigDict(extra="forbid")

    person: Person
    triage_queue: list[TriageItem]
    counts: Counts
    metrics: Metrics
    previous_rank: int | None
    new_rank: int | None


class ResetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
