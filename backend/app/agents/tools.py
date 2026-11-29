"""Deterministic verification and response tools over precomputed Kherson SectorData.

Every tool is implemented first as a pure Python function returning a Pydantic
model with `source` and `notes`, then wrapped as a LangChain `@tool` reading
`runtime.context` (`AgentContext`) so the LLM never receives raw data arrays.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Sequence

import geopandas as gpd
import numpy as np
import rasterio.features as rf
import rasterio.transform as rt
import shapely
from langchain.tools import ToolRuntime, tool
from shapely.geometry import Point

from app.agents.schemas import (
    MergedIncident,
    NearestBoatResult,
    PeopleAtRiskResult,
    PlanRouteSummaryResult,
    PriorityQueueResult,
    QueuePersonSummary,
    ReferenceMapResult,
    RelatedAlertItem,
    RelatedReportsResult,
    ResponderPoolResult,
    SatelliteEvidenceResult,
    SituationSummaryResult,
    TerrainFloodResult,
    TraceAgentName,
    TraceEntry,
)
from app.data import METRIC_CRS, WGS84_CRS, SectorData
from app.router import (
    ELIGIBLE_ROAD_TYPES,
    InvalidUnitError,
    RoutingState,
    _nearest_authenticated_boat,
    plan_dispatch,
)
from app.schemas import Counts, Person, Responder, TriageItem

WATER_THRESHOLD_DB = -18.0
RELATED_ALERT_RADIUS_M = 300.0


@dataclass
class AgentContext:
    """Read-only runtime context injected into LangChain tools via ToolRuntime."""

    sector_data: SectorData
    responders: tuple[Responder, ...]
    people_scored: tuple[Person, ...] = ()
    triage_queue: tuple[TriageItem, ...] = ()
    counts: Counts | None = None
    incident: MergedIncident | None = None
    start_perf: float = field(default_factory=time.perf_counter)
    trace_sink: list[TraceEntry] = field(default_factory=list)
    active_agent: TraceAgentName = "verification"

    def record_tool_trace(self, summary: str) -> None:
        elapsed = round((time.perf_counter() - self.start_perf) * 1000.0, 1)
        self.trace_sink.append(
            TraceEntry(
                t_ms=elapsed,
                agent=self.active_agent,
                event="tool_call",
                summary=summary,
            )
        )


def _utm_point(lon: float, lat: float) -> Point:
    return gpd.GeoSeries([Point(lon, lat)], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]


def _circle_pixel_mask(
    sector_data: SectorData,
    lon: float,
    lat: float,
    radius_m: float,
) -> np.ndarray:
    pt_utm = _utm_point(lon, lat)
    circle_wgs = (
        gpd.GeoSeries([pt_utm.buffer(max(radius_m, 15.0))], crs=METRIC_CRS)
        .to_crs(WGS84_CRS)
        .iloc[0]
    )
    h, w = sector_data.urban_mask.shape
    return rf.rasterize(
        [(circle_wgs, 1)],
        out_shape=(h, w),
        transform=sector_data.grid_transform,
        all_touched=True,
        fill=0,
        dtype="uint8",
    ).astype(bool)


# ---------------------------------------------------------------------------
# Pure Python Verification Tools (5)
# ---------------------------------------------------------------------------


def compute_satellite_before_after(
    sector_data: SectorData,
    lat: float,
    lon: float,
    radius_m: float,
) -> SatelliteEvidenceResult:
    mask = _circle_pixel_mask(sector_data, lon, lat, radius_m)
    before_arr = sector_data.s1_before_db
    after_arr = sector_data.s1_after_db
    valid = mask & np.isfinite(before_arr) & np.isfinite(after_arr)

    if int(np.count_nonzero(valid)) == 0:
        before_med = 0.0
        after_med = 0.0
        new_water_share = 0.0
    else:
        b_vals = before_arr[valid]
        a_vals = after_arr[valid]
        before_med = round(float(np.median(b_vals)), 2)
        after_med = round(float(np.median(a_vals)), 2)
        new_water = (a_vals < WATER_THRESHOLD_DB) & (b_vals >= WATER_THRESHOLD_DB)
        new_water_share = round(float(np.mean(new_water)), 3)

    n_mask = int(np.count_nonzero(mask))
    radar_blind_share = (
        round(float(np.mean(sector_data.urban_mask[mask] == 1)), 3) if n_mask > 0 else 0.0
    )

    ev = sector_data.sector.event
    after_dt = datetime.fromisoformat(ev.s1_after.replace("Z", "+00:00")).astimezone(timezone.utc)
    scen_dt = datetime.fromisoformat(ev.scenario_now).astimezone(timezone.utc)
    hours_after = round((after_dt - scen_dt).total_seconds() / 3600.0, 1)

    notes: list[str] = []
    if hours_after > 0:
        notes.append(
            "Replay: this image was taken after the scenario time. "
            "In a live event, radar evidence arrives at the next satellite pass."
        )
    if radar_blind_share >= 0.3:
        notes.append("Built-up area: radar can miss water between buildings.")

    return SatelliteEvidenceResult(
        lat=round(lat, 6),
        lon=round(lon, 6),
        radius_m=round(radius_m, 1),
        before_median_db=before_med,
        after_median_db=after_med,
        new_water_share=new_water_share,
        radar_blind_share=radar_blind_share,
        image_before=ev.s1_before,
        image_after=ev.s1_after,
        hours_after_scenario_time=hours_after,
        source=f"Copernicus Sentinel-1 IW VV ({ev.s1_before} vs {ev.s1_after})",
        notes=notes,
    )


def compute_terrain_flood_check(
    sector_data: SectorData,
    lat: float,
    lon: float,
) -> TerrainFloodResult:
    h, w = sector_data.t_impact_arr.shape
    r_px, c_px = rt.rowcol(sector_data.grid_transform, lon, lat)
    in_bounds = 0 <= int(r_px) < h and 0 <= int(c_px) < w

    pt_wgs = Point(lon, lat)
    if not sector_data.both_union_wgs84.is_empty and shapely.contains(
        sector_data.both_union_wgs84, pt_wgs
    ):
        ev_cls: str | None = "both"
    elif not sector_data.radar_union_wgs84.is_empty and shapely.contains(
        sector_data.radar_union_wgs84, pt_wgs
    ):
        ev_cls = "radar"
    elif not sector_data.terrain_union_wgs84.is_empty and shapely.contains(
        sector_data.terrain_union_wgs84, pt_wgs
    ):
        ev_cls = "terrain"
    else:
        ev_cls = None

    peak_m = round(float(sector_data.sector.event.peak_level_m), 2)
    if not in_bounds:
        return TerrainFloodResult(
            lat=round(lat, 6),
            lon=round(lon, 6),
            in_hazard=False,
            evidence_class=None,
            t_impact_min=None,
            flooded_now=False,
            elevation_m=None,
            spill_level_m=None,
            peak_level_m=peak_m,
            above_peak_level=True,
            source=f"Copernicus DEM {sector_data.sector.event.dem_source} spill model",
            notes=["Point lies outside precomputed sector raster bounds."],
        )

    rr, cc = int(r_px), int(c_px)
    raw_t = float(sector_data.t_impact_arr[rr, cc])
    elev_val = float(sector_data.dem_m[rr, cc])
    spill_val = float(sector_data.spill_level_m[rr, cc])

    in_hazard = ev_cls is not None or raw_t >= 0.0
    if in_hazard and ev_cls is None:
        ev_cls = "terrain"

    t_impact_min = round(raw_t, 1) if raw_t >= 0.0 else None
    flooded_now = bool(in_hazard and raw_t == 0.0)
    elev_out = round(elev_val, 2) if np.isfinite(elev_val) else None
    spill_out = round(spill_val, 2) if np.isfinite(spill_val) else None
    above_peak = bool(spill_out is not None and spill_out > peak_m)

    notes: list[str] = []
    if flooded_now:
        notes.append("Modelled floodwater has already reached this location at scenario time.")
    elif in_hazard and t_impact_min is not None:
        notes.append(f"Modelled water arrives in approximately {t_impact_min:.0f} min.")
    elif above_peak:
        notes.append(
            f"Spill level ({spill_out} m) exceeds projected flood crest ({peak_m} m)."
        )

    return TerrainFloodResult(
        lat=round(lat, 6),
        lon=round(lon, 6),
        in_hazard=in_hazard,
        evidence_class=ev_cls,
        t_impact_min=t_impact_min,
        flooded_now=flooded_now,
        elevation_m=elev_out,
        spill_level_m=spill_out,
        peak_level_m=peak_m,
        above_peak_level=above_peak,
        source=f"Copernicus DEM {sector_data.sector.event.dem_source} + linear 47 h rise",
        notes=notes,
    )


def compute_reference_map_check(
    sector_data: SectorData,
    lat: float,
    lon: float,
    radius_m: float,
) -> ReferenceMapResult:
    mask = _circle_pixel_mask(sector_data, lon, lat, radius_m)
    n_px = int(np.count_nonzero(mask))
    overlap = (
        round(float(np.mean(sector_data.reference_flood_mask[mask])), 3) if n_px > 0 else 0.0
    )
    ref_name = sector_data.metrics_base.reference_name
    notes = [
        "Validation reference acquired 7 Jun 2023 12:18-13:01 UTC "
        "(~21 h after scenario time, ~11 h before the 8 Jun crest)."
    ]
    return ReferenceMapResult(
        lat=round(lat, 6),
        lon=round(lon, 6),
        radius_m=round(radius_m, 1),
        overlap_share=overlap,
        reference_name=ref_name,
        source=ref_name,
        notes=notes,
    )


def compute_related_reports(
    sector_data: SectorData,
    alert_id: str,
) -> RelatedReportsResult:
    target = sector_data.alert_by_id.get(alert_id)
    if target is None:
        return RelatedReportsResult(
            alert_id=alert_id,
            hazard_type="flood",
            nearby_alerts=[],
            independent_sources_count=0,
            source="Simulated incoming alert stream",
            notes=[f"Unknown alert_id '{alert_id}'."],
        )

    nearby: list[RelatedAlertItem] = []
    for other in sector_data.alerts:
        if other.alert_id == target.alert_id or other.hazard_type != target.hazard_type:
            continue
        dist_m = math.hypot(other.utm_x - target.utm_x, other.utm_y - target.utm_y)
        if dist_m <= RELATED_ALERT_RADIUS_M:
            nearby.append(
                RelatedAlertItem(
                    alert_id=other.alert_id,
                    source_type=other.source_type,
                    distance_m=round(dist_m, 1),
                    text=other.text,
                )
            )
    nearby.sort(key=lambda item: (item.distance_m, item.alert_id))

    # Count corroborating reports from distinct source types (or distinct nearby reports)
    distinct_other_sources = {
        item.source_type for item in nearby if item.source_type != target.source_type
    }
    indep_count = max(len(distinct_other_sources), len(nearby))

    notes: list[str] = []
    if nearby:
        ids_str = ", ".join(f"{n.alert_id} ({n.source_type}, {n.distance_m:.0f} m)" for n in nearby)
        notes.append(f"Corroborated by nearby {target.hazard_type} report(s): {ids_str}.")

    return RelatedReportsResult(
        alert_id=target.alert_id,
        hazard_type=target.hazard_type,
        nearby_alerts=nearby,
        independent_sources_count=indep_count,
        source="Simulated incoming alert stream (<= 300 m cluster)",
        notes=notes,
    )


def compute_people_at_risk(
    sector_data: SectorData,
    lat: float,
    lon: float,
    radius_m: float,
) -> PeopleAtRiskResult:
    pt_utm = _utm_point(lon, lat)
    reg_count = 0
    vuln_count = 0
    in_zone_count = 0
    for p in sector_data.people:
        ps = sector_data.person_static[p.person_id]
        if math.hypot(ps.utm_x - pt_utm.x, ps.utm_y - pt_utm.y) <= radius_m:
            reg_count += 1
            if len(p.vulnerability_tags) > 0:
                vuln_count += 1
            if ps.in_zone:
                in_zone_count += 1

    return PeopleAtRiskResult(
        lat=round(lat, 6),
        lon=round(lon, 6),
        radius_m=round(radius_m, 1),
        registered_count=reg_count,
        vulnerable_count=vuln_count,
        in_zone_count=in_zone_count,
        source="Synthetic civil protection vulnerability registry (SYNTHETIC DATA)",
        notes=["All resident records are synthetic."],
    )


# ---------------------------------------------------------------------------
# Pure Python Response Tools (5 — wrap existing triage & routing functions)
# ---------------------------------------------------------------------------


def compute_situation_summary(
    sector_data: SectorData,
    counts: Counts | None,
    triage_queue: Sequence[TriageItem],
) -> SituationSummaryResult:
    m = sector_data.metrics_base
    unreach = counts.unreachable_high_priority if counts is not None else m.unreachable_high_priority
    in_zone = counts.in_zone if counts is not None else m.people_in_zone
    return SituationSummaryResult(
        impact_area_km2=m.impact_area_km2,
        impact_area_city_bank_km2=m.impact_area_city_bank_km2,
        blocked_roads_count=m.blocked_roads_count,
        blocked_roads_km=m.blocked_roads_km,
        people_in_zone=in_zone,
        unreachable_high_priority=unreach,
        triage_queue_count=len(triage_queue),
        verified_units=m.verified_units,
        source="Sector metrics.json + active triage counts",
        notes=[],
    )


def compute_priority_queue(
    sector_data: SectorData,
    triage_queue: Sequence[TriageItem],
    lat: float,
    lon: float,
    radius_m: float,
    limit: int = 8,
) -> PriorityQueueResult:
    pt_utm = _utm_point(lon, lat)
    matched: list[QueuePersonSummary] = []
    total_in_radius = 0
    safe_limit = max(1, min(int(limit), 25))

    for rank_idx, item in enumerate(triage_queue, start=1):
        ps = sector_data.person_static[item.person_id]
        if math.hypot(ps.utm_x - pt_utm.x, ps.utm_y - pt_utm.y) <= radius_m:
            total_in_radius += 1
            if len(matched) < safe_limit:
                top_reasons = [
                    f"{r.factor}=+{r.contribution:.2f}"
                    for r in item.reasons
                    if r.contribution > 0
                ][:3]
                matched.append(
                    QueuePersonSummary(
                        rank=rank_idx,
                        person_id=item.person_id,
                        name=item.name,
                        age=item.age,
                        vulnerability_tags=list(item.vulnerability_tags),
                        score=item.score,
                        status=item.status,
                        checkin_status=item.checkin_status,
                        t_evacuate_min=item.t_evacuate_min,
                        t_impact_min=item.t_impact_min,
                        top_reasons=top_reasons,
                    )
                )

    return PriorityQueueResult(
        lat=round(lat, 6),
        lon=round(lon, 6),
        radius_m=round(radius_m, 1),
        total_in_radius=total_in_radius,
        items=matched,
        source="Rule-based priority score (run_triage + active citizen-status overrides)",
        notes=["Ordered by rule-based priority score with transparent factor weights."],
    )


def compute_plan_route(
    sector_data: SectorData,
    responders: Sequence[Responder],
    person_id: str,
    unit_id: str | None = None,
) -> PlanRouteSummaryResult:
    if person_id not in sector_data.person_static:
        return PlanRouteSummaryResult(
            person_id=person_id,
            reachable_by_road=False,
            unit_id=None,
            unit_type=None,
            green_leg_to_person_m=None,
            green_total_m=None,
            red_length_m=None,
            blocked_crossed=0,
            eta_min=None,
            eta_total_min=None,
            eta_assumption="25 km/h average road speed (assumed)",
            destination_facility=None,
            reason=f"Unknown person_id '{person_id}'.",
            suggested_boat_unit=None,
            source="OSM drive graph + blocked_roads.geojson (plan_dispatch)",
            notes=[f"Unknown person_id '{person_id}'."],
        )

    r_state = RoutingState(
        graph=sector_data.graph,
        safe_graph=sector_data.safe_graph,
        blocked_edges=sector_data.blocked_edges,
        responders=responders,
        responder_static=sector_data.responder_static,
        person_static=sector_data.person_static,
        facilities=sector_data.facilities,
    )
    notes: list[str] = []
    try:
        res = plan_dispatch(person_id, r_state, unit_id=unit_id)
    except InvalidUnitError as exc:
        p_static = sector_data.person_static[person_id]
        return PlanRouteSummaryResult(
            person_id=person_id,
            reachable_by_road=False,
            unit_id=None,
            unit_type=None,
            green_leg_to_person_m=None,
            green_total_m=None,
            red_length_m=None,
            blocked_crossed=0,
            eta_min=None,
            eta_total_min=None,
            eta_assumption="25 km/h average road speed (assumed)",
            destination_facility=None,
            reason=str(exc),
            suggested_boat_unit=_nearest_authenticated_boat(
                p_static, responders, sector_data.responder_static
            ),
            source="OSM drive graph + blocked_roads.geojson (plan_dispatch)",
            notes=[str(exc)],
        )

    green_total_m = (
        float(res.green_route["properties"]["length_m"])
        if res.green_route is not None
        else None
    )
    red_len_m = (
        float(res.red_route["properties"]["length_m"])
        if res.red_route is not None
        else None
    )
    if res.skipped_unverified:
        skipped_str = ", ".join(u.unit_id for u in res.skipped_unverified)
        notes.append(f"Skipped closer unauthenticated unit(s): {skipped_str}.")

    return PlanRouteSummaryResult(
        person_id=person_id,
        reachable_by_road=res.green_route is not None and res.unit_id is not None,
        unit_id=res.unit_id,
        unit_type=res.unit_type,
        green_leg_to_person_m=res.green_leg_to_person_m,
        green_total_m=green_total_m,
        red_length_m=red_len_m,
        blocked_crossed=res.blocked_crossed,
        eta_min=res.eta_min,
        eta_total_min=res.eta_total_min,
        eta_assumption=res.eta_assumption,
        destination_facility=res.destination_facility,
        reason=res.reason,
        suggested_boat_unit=res.suggested_boat_unit,
        source="OSM drive graph + blocked_roads.geojson (plan_dispatch)",
        notes=notes,
    )


def compute_responder_pool(responders: Sequence[Responder]) -> ResponderPoolResult:
    road_ids = [
        r.unit_id
        for r in responders
        if r.status == "AVAILABLE"
        and r.osnma_status == "AUTHENTICATED"
        and r.type in ELIGIBLE_ROAD_TYPES
    ]
    boat_ids = [
        r.unit_id
        for r in responders
        if r.status == "AVAILABLE"
        and r.osnma_status == "AUTHENTICATED"
        and r.type == "boat"
    ]
    return ResponderPoolResult(
        responders=list(responders),
        available_authenticated_road_ids=road_ids,
        available_authenticated_boat_ids=boat_ids,
        source="Responder pool with simulated Galileo OSNMA status",
        notes=["Only OSNMA AUTHENTICATED road units are eligible for road dispatch."],
    )


def compute_nearest_boat(
    sector_data: SectorData,
    responders: Sequence[Responder],
    person_id: str,
) -> NearestBoatResult:
    if person_id not in sector_data.person_static:
        return NearestBoatResult(
            person_id=person_id,
            suggested_boat=None,
            source="Responder pool boat fallback",
            notes=[f"Unknown person_id '{person_id}'."],
        )
    boat = _nearest_authenticated_boat(
        sector_data.person_static[person_id],
        responders,
        sector_data.responder_static,
    )
    return NearestBoatResult(
        person_id=person_id,
        suggested_boat=boat,
        source="Responder pool OSNMA-authenticated rescue boats",
        notes=[],
    )


# ---------------------------------------------------------------------------
# LangChain @tool wrappers (10 tools reading ToolRuntime[AgentContext])
# ---------------------------------------------------------------------------


@tool
def satellite_before_after(
    lat: float,
    lon: float,
    radius_m: float,
    runtime: ToolRuntime[AgentContext],
) -> str:
    """Return Sentinel-1 VV before/after backscatter medians (dB), new-water share, and urban radar-blind share within radius_m of (lat, lon).

    Live mode: query the latest Sentinel-1 pass over the point via the Copernicus Sentinel Hub Catalog/Process API, or the CEMS Global Flood Monitoring layer.
    """
    res = compute_satellite_before_after(runtime.context.sector_data, lat, lon, radius_m)
    runtime.context.record_tool_trace(
        f"{runtime.context.active_agent} · satellite_before_after({lat:.4f},{lon:.4f}) -> "
        f"new_water_share={res.new_water_share:.2f}, radar_blind_share={res.radar_blind_share:.2f}"
    )
    return res.model_dump_json()


@tool
def terrain_flood_check(
    lat: float,
    lon: float,
    runtime: ToolRuntime[AgentContext],
) -> str:
    """Return flood-zone membership, evidence class, t_impact_min, flooded_now flag, and DEM/spill elevation vs. peak_level_m at (lat, lon).

    Live mode: evaluate the same Copernicus GLO-30 DEM spill surface against the live river-gauge water level.
    """
    res = compute_terrain_flood_check(runtime.context.sector_data, lat, lon)
    runtime.context.record_tool_trace(
        f"{runtime.context.active_agent} · terrain_flood_check({lat:.4f},{lon:.4f}) -> "
        f"in_hazard={res.in_hazard}, flooded_now={res.flooded_now}, spill={res.spill_level_m}m"
    )
    return res.model_dump_json()


@tool
def reference_map_check(
    lat: float,
    lon: float,
    radius_m: float,
    runtime: ToolRuntime[AgentContext],
) -> str:
    """Return overlap share within radius_m of (lat, lon) against the UNOSAT ICEYE 7 June flood extent reference map.

    Live mode: intersect against Copernicus Emergency Management Service (CEMS) Rapid Mapping flood products when an activation exists.
    """
    res = compute_reference_map_check(runtime.context.sector_data, lat, lon, radius_m)
    runtime.context.record_tool_trace(
        f"{runtime.context.active_agent} · reference_map_check({lat:.4f},{lon:.4f}) -> "
        f"overlap_share={res.overlap_share:.2f}"
    )
    return res.model_dump_json()


@tool
def related_reports(
    alert_id: str,
    runtime: ToolRuntime[AgentContext],
) -> str:
    """Return other incoming alerts within 300 m of alert_id that share the same hazard type, plus their source types.

    Live mode: query the live incoming civil-protection and citizen alert stream within a spatial-temporal window.
    """
    res = compute_related_reports(runtime.context.sector_data, alert_id)
    runtime.context.record_tool_trace(
        f"{runtime.context.active_agent} · related_reports({alert_id}) -> "
        f"{len(res.nearby_alerts)} nearby"
    )
    return res.model_dump_json()


@tool
def people_at_risk(
    lat: float,
    lon: float,
    radius_m: float,
    runtime: ToolRuntime[AgentContext],
) -> str:
    """Return counts of registered residents, vulnerable residents, and in-zone residents within radius_m of (lat, lon).

    Live mode: query the civil protection agency's encrypted vulnerable-resident registry under emergency activation.
    """
    res = compute_people_at_risk(runtime.context.sector_data, lat, lon, radius_m)
    runtime.context.record_tool_trace(
        f"{runtime.context.active_agent} · people_at_risk({lat:.4f},{lon:.4f}, r={radius_m:.0f}m) -> "
        f"registered={res.registered_count}, vulnerable={res.vulnerable_count}"
    )
    return res.model_dump_json()


@tool
def situation_summary(runtime: ToolRuntime[AgentContext]) -> str:
    """Return sector-wide flooded area, blocked roads, people in zone, and unreachable high-priority count.

    Live mode: aggregate live sector flood telemetry, road closures, and active emergency check-in counts.
    """
    ctx = runtime.context
    res = compute_situation_summary(ctx.sector_data, ctx.counts, ctx.triage_queue)
    ctx.record_tool_trace(
        f"{ctx.active_agent} · situation_summary -> queue={res.triage_queue_count}, "
        f"verified_units={res.verified_units}"
    )
    return res.model_dump_json()


@tool
def priority_queue(
    lat: float,
    lon: float,
    radius_m: float,
    limit: int,
    runtime: ToolRuntime[AgentContext],
) -> str:
    """Return ranked triage queue items within radius_m of (lat, lon) (up to limit), with rule-based scores and top factor reasons.

    Live mode: query the live triage engine combining incoming SMS, Kinéis IoT SOS packets, and warden field reports.
    """
    ctx = runtime.context
    res = compute_priority_queue(ctx.sector_data, ctx.triage_queue, lat, lon, radius_m, limit)
    ctx.record_tool_trace(
        f"{ctx.active_agent} · priority_queue({lat:.4f},{lon:.4f}, r={radius_m:.0f}m) -> "
        f"{len(res.items)} of {res.total_in_radius} queued residents"
    )
    return res.model_dump_json()


@tool
def plan_route(
    person_id: str,
    runtime: ToolRuntime[AgentContext],
    unit_id: str | None = None,
) -> str:
    """Compute flood-safe green route vs. normal red route summary (lengths, blocked roads crossed, ETA, destination facility) for person_id and optional unit_id.

    Live mode: route over the road graph updated with live roadblock sensors and responder Galileo HAS/OSNMA positions.
    """
    ctx = runtime.context
    res = compute_plan_route(ctx.sector_data, ctx.responders, person_id, unit_id=unit_id)
    ctx.record_tool_trace(
        f"{ctx.active_agent} · plan_route({person_id}, unit={unit_id or 'auto'}) -> "
        f"unit={res.unit_id}, eta={res.eta_min} min, reachable={res.reachable_by_road}"
    )
    return res.model_dump_json()


@tool
def responder_pool(runtime: ToolRuntime[AgentContext]) -> str:
    """Return all responder units with their availability status, vehicle type, and Galileo OSNMA authentication status.

    Live mode: read live responder telemetry via terrestrial radio and Kinéis satellite IoT trackers with Galileo OSNMA status flags.
    """
    ctx = runtime.context
    res = compute_responder_pool(ctx.responders)
    ctx.record_tool_trace(
        f"{ctx.active_agent} · responder_pool -> "
        f"{len(res.available_authenticated_road_ids)} road, {len(res.available_authenticated_boat_ids)} boat available"
    )
    return res.model_dump_json()


@tool
def nearest_boat(
    person_id: str,
    runtime: ToolRuntime[AgentContext],
) -> str:
    """Return the nearest available OSNMA-authenticated rescue boat (and straight-line distance) for a cut-off resident.

    Live mode: query live positions of OSNMA-authenticated water-rescue units.
    """
    ctx = runtime.context
    res = compute_nearest_boat(ctx.sector_data, ctx.responders, person_id)
    boat_id = res.suggested_boat.unit_id if res.suggested_boat else "none"
    ctx.record_tool_trace(f"{ctx.active_agent} · nearest_boat({person_id}) -> {boat_id}")
    return res.model_dump_json()


VERIFICATION_TOOLS = [
    satellite_before_after,
    terrain_flood_check,
    reference_map_check,
    related_reports,
    people_at_risk,
]

FLOOD_RESPONSE_TOOLS = [
    situation_summary,
    priority_queue,
    plan_route,
    responder_pool,
    nearest_boat,
]
