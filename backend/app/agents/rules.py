"""Deterministic verdict scoring, duplicate clustering, incident merging, and unit allocation.

Every number, verdict, rank, ETA, and responder assignment in Phase 4b comes from
the pure functions in this module. Agents orchestrate tool calls and write plain-language
explanations; they never override these rules.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Sequence

import geopandas as gpd
from shapely.geometry import Point

from app.agents.schemas import (
    AlertSourceType,
    AlertVerdict,
    CredibilityFactor,
    MergedIncident,
    PeopleAtRiskResult,
    PlanDraft,
    PlanStep,
    RecommendedAction,
    ReferenceMapResult,
    RelatedReportsResult,
    RoutedToHumanItem,
    SatelliteEvidenceResult,
    SupervisorStepDraft,
    TerrainFloodResult,
    VerificationNote,
)
from app.agents.tools import (
    RELATED_ALERT_RADIUS_M,
    compute_nearest_boat,
    compute_plan_route,
    compute_priority_queue,
)
from app.data import METRIC_CRS, WGS84_CRS, SectorData, SimulatedAlert
from app.schemas import Responder, TriageItem

SOURCE_WEIGHTS: dict[AlertSourceType, float] = {
    "official": 1.0,
    "sensor": 0.8,
    "citizen_app": 0.6,
    "social_media": 0.3,
}

MONTHS_SHORT = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def format_evidence_age(s1_after_iso: str) -> str:
    dt = datetime.fromisoformat(s1_after_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    month = MONTHS_SHORT[dt.month - 1]
    return f"Sentinel-1 after-image {dt.day} {month} {dt:%H:%M} UTC"


def evaluate_alert_rules(
    alert: SimulatedAlert,
    sat: SatelliteEvidenceResult,
    ter: TerrainFloodResult,
    ref: ReferenceMapResult,
    rel: RelatedReportsResult,
    ppl: PeopleAtRiskResult,
) -> tuple[
    AlertVerdict,
    float,
    list[CredibilityFactor],
    float,
    float,
    RecommendedAction,
    list[str],
]:
    """Compute rule-based verdict, credibility score + factor breakdown, severity, and rank score."""
    if alert.hazard_type != "flood":
        verdict: AlertVerdict = "OUT_OF_SCOPE"
        sat_val = 0.0
        src_val = SOURCE_WEIGHTS[alert.source_type]
        corr_val = min(rel.independent_sources_count / 2.0, 1.0)
        contra_val = 0.0
    else:
        if (
            sat.new_water_share >= 0.2
            or (ter.in_hazard and ter.flooded_now)
            or ref.overlap_share >= 0.3
        ):
            verdict = "CORROBORATED"
        elif (
            sat.radar_blind_share < 0.3
            and (not ter.in_hazard)
            and sat.after_median_db >= -18.0
            and ref.overlap_share == 0.0
        ):
            verdict = "CONTRADICTED"
        else:
            verdict = "UNCONFIRMED"

        if sat.new_water_share >= 0.2:
            sat_val = 1.0
        elif ref.overlap_share >= 0.3:
            sat_val = 0.8
        elif ter.in_hazard:
            sat_val = 0.6
        else:
            sat_val = 0.0

        src_val = SOURCE_WEIGHTS[alert.source_type]
        corr_val = min(rel.independent_sources_count / 2.0, 1.0)
        contra_val = 1.0 if verdict == "CONTRADICTED" else 0.0

    factors = [
        CredibilityFactor(
            factor="satellite",
            value=round(sat_val, 3),
            weight=0.45,
            contribution=round(0.45 * sat_val, 3),
        ),
        CredibilityFactor(
            factor="source",
            value=round(src_val, 3),
            weight=0.25,
            contribution=round(0.25 * src_val, 3),
        ),
        CredibilityFactor(
            factor="corroboration",
            value=round(corr_val, 3),
            weight=0.20,
            contribution=round(0.20 * corr_val, 3),
        ),
        CredibilityFactor(
            factor="contradiction",
            value=round(contra_val, 3),
            weight=-0.50,
            contribution=round(-0.50 * contra_val, 3),
        ),
    ]

    raw_sum = sum(f.contribution for f in factors)
    credibility_score = round(min(max(raw_sum, 0.0), 1.0), 3)

    vuln_term = min(1.0, ppl.vulnerable_count / 5.0)
    flooded_bonus = (
        0.3 if (alert.hazard_type == "flood" and ter.in_hazard and ter.flooded_now) else 0.0
    )
    severity = round(min(1.0, vuln_term + flooded_bonus), 3)

    inbox_rank_score = round(credibility_score * (0.5 + 0.5 * severity), 3)

    default_action_map: dict[AlertVerdict, RecommendedAction] = {
        "CORROBORATED": "approve_incident",
        "UNCONFIRMED": "request_more_info",
        "CONTRADICTED": "dismiss",
        "OUT_OF_SCOPE": "route_to_human",
    }
    rec_action = default_action_map[verdict]

    honesty_notes: list[str] = []
    if sat.hours_after_scenario_time > 0:
        honesty_notes.append(
            "Replay: this image was taken after the scenario time. "
            "In a live event, radar evidence arrives at the next satellite pass."
        )
    if sat.radar_blind_share >= 0.3:
        honesty_notes.append("Built-up area: radar can miss water between buildings.")
    if verdict == "OUT_OF_SCOPE":
        honesty_notes.append(
            f"Out of scope: no {alert.hazard_type} specialist agent is registered yet; route to human."
        )

    return (
        verdict,
        credibility_score,
        factors,
        severity,
        inbox_rank_score,
        rec_action,
        honesty_notes,
    )


def build_rules_verification_note(
    alert: SimulatedAlert,
    verdict: AlertVerdict,
    rec_action: RecommendedAction,
    sat: SatelliteEvidenceResult,
    ter: TerrainFloodResult,
    ref: ReferenceMapResult,
    rel: RelatedReportsResult,
    ppl: PeopleAtRiskResult,
) -> VerificationNote:
    """Deterministic plain-language explanation used in rules mode or on LLM fallback."""
    if verdict == "OUT_OF_SCOPE":
        text = (
            f"Simulated {alert.hazard_type} alert from {alert.source_type} is outside the flood "
            f"specialist's scope ({ppl.registered_count} registered resident(s) within "
            f"{alert.radius_m:.0f} m). Route to a human coordinator while the fire specialist "
            "remains on the roadmap."
        )
        return VerificationNote(explanation=text, recommended_action="route_to_human")

    if verdict == "CORROBORATED":
        ev_parts: list[str] = []
        if sat.new_water_share >= 0.2:
            ev_parts.append(
                f"Sentinel-1 radar shows {sat.new_water_share * 100:.0f}% new water "
                f"(VV {sat.before_median_db:.1f} -> {sat.after_median_db:.1f} dB)"
            )
        if ter.in_hazard and ter.flooded_now:
            ev_parts.append("the Copernicus elevation flood model marks the area flooded now")
        if ref.overlap_share >= 0.3:
            ev_parts.append(f"UNOSAT ICEYE reference overlap is {ref.overlap_share * 100:.0f}%")
        corr_clause = (
            f", with {len(rel.nearby_alerts)} nearby corroborating report(s)"
            if rel.nearby_alerts
            else ""
        )
        text = (
            f"Corroborated {alert.source_type} flood report{corr_clause}: "
            + "; ".join(ev_parts)
            + f". {ppl.vulnerable_count} vulnerable resident(s) are registered within {alert.radius_m:.0f} m."
        )
        return VerificationNote(explanation=text, recommended_action=rec_action)

    if verdict == "CONTRADICTED":
        text = (
            f"Contradicted by open-ground evidence: Sentinel-1 after-pass backscatter stays dry "
            f"(median {sat.after_median_db:.1f} dB >= -18 dB, radar blind share {sat.radar_blind_share * 100:.0f}%), "
            f"the point sits outside the flood zone with spill level {ter.spill_level_m} m above the "
            f"{ter.peak_level_m} m crest, and UNOSAT reference overlap is 0%."
        )
        return VerificationNote(explanation=text, recommended_action=rec_action)

    if ter.in_hazard:
        terrain_clause = "the point is inside the modelled flood zone but not yet flooded at scenario time"
    elif ter.spill_level_m is not None:
        terrain_clause = (
            f"the point is outside the modelled flood zone (spill level {ter.spill_level_m} m "
            f"vs. {ter.peak_level_m} m crest)"
        )
    else:
        terrain_clause = "no elevation evidence is available at the point"
    blind_clause = (
        f"; {sat.radar_blind_share * 100:.0f}% of the area is built-up, where radar can miss "
        "water between buildings"
        if sat.radar_blind_share >= 0.3
        else ""
    )
    text = (
        f"Unconfirmed: Sentinel-1 shows {sat.new_water_share * 100:.1f}% new water "
        f"(VV {sat.before_median_db:.1f} -> {sat.after_median_db:.1f} dB), {terrain_clause}, "
        f"and UNOSAT reference overlap is {ref.overlap_share * 100:.0f}%{blind_clause}. "
        "Field confirmation or more information from the caller is needed."
    )
    return VerificationNote(explanation=text, recommended_action=rec_action)


def reconcile_llm_verification_note(
    verdict: AlertVerdict,
    default_action: RecommendedAction,
    llm_note: VerificationNote,
    honesty_notes: list[str],
) -> tuple[VerificationNote, list[str]]:
    """Ensure LLM recommended_action cannot contradict the deterministic verdict."""
    notes_out = list(honesty_notes)
    rec = llm_note.recommended_action

    invalid_for_verdict = (
        (verdict == "CORROBORATED" and rec in ("dismiss", "route_to_human"))
        or (verdict == "OUT_OF_SCOPE" and rec != "route_to_human")
        or (verdict == "CONTRADICTED" and rec == "approve_incident")
    )
    if invalid_for_verdict:
        notes_out.append(
            f"Rule guard retained recommended action '{default_action}' for verdict {verdict} "
            f"(agent suggested '{rec}')."
        )
        return (
            VerificationNote(
                explanation=llm_note.explanation,
                recommended_action=default_action,
            ),
            notes_out,
        )
    return llm_note, notes_out


def assign_alert_groups(alerts: Sequence[SimulatedAlert]) -> dict[str, str]:
    """Connected-components clustering of same-hazard alerts within 300 m."""
    parent = {a.alert_id: a.alert_id for a in alerts}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a_id: str, b_id: str) -> None:
        ra, rb = find(a_id), find(b_id)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for i, a in enumerate(alerts):
        for b in alerts[i + 1 :]:
            if a.hazard_type == b.hazard_type:
                dist = math.hypot(a.utm_x - b.utm_x, a.utm_y - b.utm_y)
                if dist <= RELATED_ALERT_RADIUS_M:
                    union(a.alert_id, b.alert_id)

    return {a.alert_id: f"G-{find(a.alert_id)}" for a in alerts}


def merge_approved_incidents(
    alerts: Sequence[SimulatedAlert],
    group_by_alert: dict[str, str],
    approved_groups: set[str],
) -> list[MergedIncident]:
    """Merge approved alert groups whose radii overlap (same hazard_type) into I-1, I-2, ..."""
    approved_alerts = [
        a for a in alerts if group_by_alert.get(a.alert_id) in approved_groups
    ]
    if not approved_alerts:
        return []

    n = len(approved_alerts)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            ai, aj = approved_alerts[i], approved_alerts[j]
            if ai.hazard_type != aj.hazard_type:
                continue
            d_m = math.hypot(ai.utm_x - aj.utm_x, ai.utm_y - aj.utm_y)
            if d_m <= ai.radius_m + aj.radius_m:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[max(ri, rj)] = min(ri, rj)

    clusters: dict[int, list[SimulatedAlert]] = {}
    for idx, a in enumerate(approved_alerts):
        clusters.setdefault(find(idx), []).append(a)

    incidents: list[MergedIncident] = []
    for inc_num, (_, members) in enumerate(
        sorted(clusters.items(), key=lambda kv: min(m.alert_id for m in kv[1])),
        start=1,
    ):
        members_sorted = sorted(members, key=lambda m: m.alert_id)
        cx_utm = sum(m.utm_x for m in members_sorted) / len(members_sorted)
        cy_utm = sum(m.utm_y for m in members_sorted) / len(members_sorted)
        center_wgs = (
            gpd.GeoSeries([Point(cx_utm, cy_utm)], crs=METRIC_CRS)
            .to_crs(WGS84_CRS)
            .iloc[0]
        )
        enclosing_r = max(
            math.hypot(m.utm_x - cx_utm, m.utm_y - cy_utm) + m.radius_m
            for m in members_sorted
        )
        # Operational search radius covers at least 500 m around an approved flood incident
        # so nearby streets in the same flooded neighbourhood are triaged together.
        op_radius_m = round(
            max(enclosing_r, 500.0 if members_sorted[0].hazard_type == "flood" else enclosing_r),
            1,
        )
        g_ids = sorted({group_by_alert[m.alert_id] for m in members_sorted})
        incidents.append(
            MergedIncident(
                incident_id=f"I-{inc_num}",
                hazard_type=members_sorted[0].hazard_type,
                lat=round(float(center_wgs.y), 6),
                lon=round(float(center_wgs.x), 6),
                radius_m=op_radius_m,
                alert_ids=[m.alert_id for m in members_sorted],
                group_ids=g_ids,
            )
        )
    return incidents


def build_rules_plan_draft(
    sector_data: SectorData,
    incidents: Sequence[MergedIncident],
    triage_queue: Sequence[TriageItem],
    responders: Sequence[Responder],
) -> PlanDraft:
    """Deterministic specialist + supervisor plan builder for rules mode or LLM fallback."""
    draft_steps: list[SupervisorStepDraft] = []
    routed_to_human: list[RoutedToHumanItem] = []
    seen_people: set[str] = set()
    sim_responders = list(responders)

    for inc in incidents:
        if inc.hazard_type != "flood":
            routed_to_human.append(
                RoutedToHumanItem(
                    incident_id=inc.incident_id,
                    hazard_type=inc.hazard_type,
                    reason=(
                        f"No specialist agent registered for '{inc.hazard_type}' incidents; "
                        "escalated to human operations desk."
                    ),
                )
            )
            continue

        pq = compute_priority_queue(
            sector_data,
            triage_queue,
            inc.lat,
            inc.lon,
            inc.radius_m,
            limit=8,
        )
        for q_item in pq.items:
            if q_item.person_id in seen_people:
                continue
            seen_people.add(q_item.person_id)

            route_info = compute_plan_route(
                sector_data,
                sim_responders,
                q_item.person_id,
                unit_id=None,
            )
            reasons_txt = ", ".join(q_item.top_reasons) if q_item.top_reasons else "in flood zone"
            if route_info.reachable_by_road and route_info.unit_id is not None:
                chosen_uid = route_info.unit_id
                sim_responders = [
                    r.model_copy(update={"status": "DISPATCHED"})
                    if r.unit_id == chosen_uid
                    else r
                    for r in sim_responders
                ]
                draft_steps.append(
                    SupervisorStepDraft(
                        incident_id=inc.incident_id,
                        person_id=q_item.person_id,
                        action="dispatch_road_unit",
                        unit_id=chosen_uid,
                        reason=(
                            f"Priority #{q_item.rank} (score {q_item.score:.2f}: {reasons_txt}); "
                            f"OSNMA-authenticated {chosen_uid} reaches resident via flood-safe route."
                        ),
                    )
                )
            else:
                boat_res = compute_nearest_boat(sector_data, sim_responders, q_item.person_id)
                boat_note = (
                    f"nearest authenticated boat {boat_res.suggested_boat.unit_id} "
                    f"({boat_res.suggested_boat.straight_line_m:.0f} m)"
                    if boat_res.suggested_boat
                    else "water-rescue team required"
                )
                draft_steps.append(
                    SupervisorStepDraft(
                        incident_id=inc.incident_id,
                        person_id=q_item.person_id,
                        action="request_boat",
                        unit_id=None,
                        reason=(
                            f"Priority #{q_item.rank} (score {q_item.score:.2f}: {reasons_txt}); "
                            f"flooded streets block safe road access — {boat_note}."
                        ),
                    )
                )

    flood_cnt = sum(1 for i in incidents if i.hazard_type == "flood")
    road_cnt = sum(1 for s in draft_steps if s.action == "dispatch_road_unit")
    boat_cnt = sum(1 for s in draft_steps if s.action == "request_boat")
    human_clause = (
        f" {len(routed_to_human)} non-flood incident(s) were escalated to human coordination."
        if routed_to_human
        else ""
    )
    summary = (
        f"AI-assisted response plan across {flood_cnt} approved flood incident(s): "
        f"{road_cnt} conflict-free OSNMA-authenticated road dispatch(es) and "
        f"{boat_cnt} boat rescue request(s), ordered by rule-based priority score.{human_clause}"
    )
    return PlanDraft(
        summary=summary,
        steps=draft_steps,
        routed_to_human=routed_to_human,
    )


def allocate_plan_steps(
    sector_data: SectorData,
    incidents: Sequence[MergedIncident],
    triage_queue: Sequence[TriageItem],
    responders: Sequence[Responder],
    draft: PlanDraft,
) -> tuple[list[PlanStep], list[RoutedToHumanItem], list[str]]:
    """Validate IDs, enforce conflict-free unit assignment, and recompute all numbers from tools."""
    notes: list[str] = []
    valid_incident_ids = {inc.incident_id for inc in incidents}
    flood_incident_ids = {inc.incident_id for inc in incidents if inc.hazard_type == "flood"}
    default_flood_inc_id = next(iter(sorted(flood_incident_ids)), None)

    queue_rank_by_id = {item.person_id: idx for idx, item in enumerate(triage_queue)}
    queue_item_by_id = {item.person_id: item for item in triage_queue}

    # Ensure non-flood incidents are always present in routed_to_human
    routed_map: dict[str, RoutedToHumanItem] = {}
    for inc in incidents:
        if inc.hazard_type != "flood":
            routed_map[inc.incident_id] = RoutedToHumanItem(
                incident_id=inc.incident_id,
                hazard_type=inc.hazard_type,
                reason=(
                    f"No specialist agent available for '{inc.hazard_type}'; "
                    "routed to human operator."
                ),
            )
    for r_item in draft.routed_to_human:
        if r_item.incident_id in valid_incident_ids:
            inc_obj = next(i for i in incidents if i.incident_id == r_item.incident_id)
            routed_map[r_item.incident_id] = RoutedToHumanItem(
                incident_id=r_item.incident_id,
                hazard_type=inc_obj.hazard_type,
                reason=r_item.reason,
            )

    # Filter and deduplicate proposed steps
    valid_drafts: list[SupervisorStepDraft] = []
    seen_pids: set[str] = set()
    for raw_step in draft.steps:
        if raw_step.person_id not in queue_item_by_id:
            notes.append(
                f"Dropped step for '{raw_step.person_id}': unknown or not in active rescue queue."
            )
            continue
        if raw_step.person_id in seen_pids:
            notes.append(f"Dropped duplicate proposal for resident '{raw_step.person_id}'.")
            continue
        inc_id = raw_step.incident_id
        if inc_id not in flood_incident_ids:
            if default_flood_inc_id is None:
                notes.append(
                    f"Dropped step for '{raw_step.person_id}': no approved flood incident."
                )
                continue
            notes.append(
                f"Reassigned step for '{raw_step.person_id}' from unknown incident '{inc_id}' to '{default_flood_inc_id}'."
            )
            inc_id = default_flood_inc_id
        seen_pids.add(raw_step.person_id)
        valid_drafts.append(
            SupervisorStepDraft(
                incident_id=inc_id,
                person_id=raw_step.person_id,
                action=raw_step.action,
                unit_id=raw_step.unit_id,
                reason=raw_step.reason,
            )
        )

    # Order strictly by priority-queue rank
    valid_drafts.sort(key=lambda s: queue_rank_by_id[s.person_id])

    working_responders = list(responders)
    allocated_steps: list[PlanStep] = []

    for step_num, d_step in enumerate(valid_drafts, start=1):
        q_item = queue_item_by_id[d_step.person_id]
        step_id = f"S-{step_num}"

        if d_step.action == "monitor":
            allocated_steps.append(
                PlanStep(
                    step_id=step_id,
                    incident_id=d_step.incident_id,
                    person_id=q_item.person_id,
                    person_name=q_item.name,
                    action="monitor",
                    unit_id=None,
                    unit_type=None,
                    eta_min=None,
                    eta_total_min=None,
                    eta_assumption="25 km/h average road speed (assumed)",
                    blocked_crossed=0,
                    destination_facility=None,
                    suggested_boat_unit=None,
                    reason=d_step.reason,
                    status="proposed",
                )
            )
            continue

        # Code, not the agent, picks the unit: the nearest still-available OSNMA-authenticated
        # road unit in priority order. An agent-suggested unit is only recorded in a note;
        # the operator can still change the unit at the plan-review gate.
        route_res = compute_plan_route(
            sector_data,
            working_responders,
            q_item.person_id,
            unit_id=None,
        )
        reason_text = d_step.reason
        if (
            d_step.unit_id is not None
            and route_res.reachable_by_road
            and route_res.unit_id is not None
            and route_res.unit_id != d_step.unit_id
        ):
            notes.append(
                f"Re-allocated '{q_item.person_id}': agent suggested '{d_step.unit_id}', "
                f"code assigned nearest available unit '{route_res.unit_id}' "
                f"(ETA {route_res.eta_min} min)."
            )
            if d_step.unit_id in reason_text:
                reason_text = (
                    f"{reason_text} [Allocation: nearest available unit {route_res.unit_id} "
                    f"assigned instead of {d_step.unit_id}.]"
                )

        if route_res.reachable_by_road and route_res.unit_id is not None:
            chosen_uid = route_res.unit_id
            working_responders = [
                r.model_copy(update={"status": "DISPATCHED"})
                if r.unit_id == chosen_uid
                else r
                for r in working_responders
            ]
            allocated_steps.append(
                PlanStep(
                    step_id=step_id,
                    incident_id=d_step.incident_id,
                    person_id=q_item.person_id,
                    person_name=q_item.name,
                    action="dispatch_road_unit",
                    unit_id=chosen_uid,
                    unit_type=route_res.unit_type,
                    eta_min=route_res.eta_min,
                    eta_total_min=route_res.eta_total_min,
                    eta_assumption=route_res.eta_assumption,
                    blocked_crossed=route_res.blocked_crossed,
                    destination_facility=route_res.destination_facility,
                    suggested_boat_unit=None,
                    reason=reason_text,
                    status="proposed",
                )
            )
        else:
            boat_info = compute_nearest_boat(sector_data, working_responders, q_item.person_id)
            reason_out = d_step.reason
            if d_step.unit_id is not None:
                notes.append(
                    f"Re-allocated '{q_item.person_id}': agent suggested '{d_step.unit_id}', "
                    "but no flood-safe road route exists; boat request instead."
                )
            if route_res.reason and route_res.reason not in reason_out:
                reason_out = f"{reason_out} ({route_res.reason})"
            allocated_steps.append(
                PlanStep(
                    step_id=step_id,
                    incident_id=d_step.incident_id,
                    person_id=q_item.person_id,
                    person_name=q_item.name,
                    action="request_boat",
                    unit_id=None,
                    unit_type=None,
                    eta_min=None,
                    eta_total_min=None,
                    eta_assumption=route_res.eta_assumption,
                    blocked_crossed=route_res.blocked_crossed,
                    destination_facility=None,
                    suggested_boat_unit=boat_info.suggested_boat,
                    reason=reason_out,
                    status="proposed",
                )
            )

    return allocated_steps, list(routed_map.values()), notes
