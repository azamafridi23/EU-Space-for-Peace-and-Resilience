"""Offline unit tests for all 10 deterministic verification & response tools."""

from __future__ import annotations

from app.agents.tools import (
    FLOOD_RESPONSE_TOOLS,
    VERIFICATION_TOOLS,
    compute_nearest_boat,
    compute_people_at_risk,
    compute_plan_route,
    compute_priority_queue,
    compute_reference_map_check,
    compute_related_reports,
    compute_responder_pool,
    compute_satellite_before_after,
    compute_situation_summary,
    compute_terrain_flood_check,
)
from app.data import SectorData
from app.triage import run_triage


def test_tool_docstrings_include_live_mode() -> None:
    for t in (*VERIFICATION_TOOLS, *FLOOD_RESPONSE_TOOLS):
        assert t.description, f"Missing docstring on tool {t.name}"
        assert "Live mode:" in t.description, f"Missing 'Live mode:' in {t.name} docstring"


def test_verification_tools_on_known_alerts(sector_data: SectorData) -> None:
    a01 = sector_data.alert_by_id["A-01"]
    a02 = sector_data.alert_by_id["A-02"]
    a04 = sector_data.alert_by_id["A-04"]
    a05 = sector_data.alert_by_id["A-05"]

    # A-01: radar-confirmed flood near river
    sat_a01 = compute_satellite_before_after(sector_data, a01.lat, a01.lon, a01.radius_m)
    assert sat_a01.new_water_share >= 0.2
    assert sat_a01.hours_after_scenario_time > 0

    # A-02: flooded now in terrain evidence
    ter_a02 = compute_terrain_flood_check(sector_data, a02.lat, a02.lon)
    assert ter_a02.in_hazard is True
    assert ter_a02.flooded_now is True
    assert ter_a02.t_impact_min == 0.0
    assert ter_a02.evidence_class == "terrain"

    # A-02 and A-03 are related duplicates within 300 m
    rel_a02 = compute_related_reports(sector_data, "A-02")
    assert any(n.alert_id == "A-03" for n in rel_a02.nearby_alerts)

    # People at risk around A-02 includes vulnerable residents
    ppl_a02 = compute_people_at_risk(sector_data, a02.lat, a02.lon, a02.radius_m)
    assert ppl_a02.registered_count >= 1
    assert ppl_a02.vulnerable_count >= 1

    # A-04: built-up blind spot outside hazard
    sat_a04 = compute_satellite_before_after(sector_data, a04.lat, a04.lon, a04.radius_m)
    ter_a04 = compute_terrain_flood_check(sector_data, a04.lat, a04.lon)
    assert sat_a04.radar_blind_share >= 0.3
    assert ter_a04.in_hazard is False

    # A-05: open upland above peak level and dry on radar
    sat_a05 = compute_satellite_before_after(sector_data, a05.lat, a05.lon, a05.radius_m)
    ter_a05 = compute_terrain_flood_check(sector_data, a05.lat, a05.lon)
    ref_a05 = compute_reference_map_check(sector_data, a05.lat, a05.lon, a05.radius_m)
    assert ter_a05.in_hazard is False
    assert ter_a05.above_peak_level is True
    assert ter_a05.spill_level_m is not None and ter_a05.spill_level_m > ter_a05.peak_level_m
    assert sat_a05.after_median_db >= -18.0
    assert sat_a05.new_water_share == 0.0
    assert ref_a05.overlap_share == 0.0


def test_response_tools_wrap_triage_and_routing(sector_data: SectorData) -> None:
    _, queue, counts = run_triage(sector_data.people, sector_data.person_static)
    responders = list(sector_data.responders_initial)

    sit = compute_situation_summary(sector_data, counts, queue)
    assert sit.impact_area_km2 == sector_data.metrics_base.impact_area_km2
    assert sit.triage_queue_count == len(queue)
    assert sit.unreachable_high_priority == counts.unreachable_high_priority

    p001 = sector_data.person_by_id["P-001"]
    pq = compute_priority_queue(sector_data, queue, p001.lat, p001.lon, 500.0, limit=8)
    assert len(pq.items) >= 1
    assert pq.items[0].person_id == "P-001"
    assert pq.items[0].rank == 1
    assert pq.items[0].score == 0.964

    rt_p001 = compute_plan_route(sector_data, responders, "P-001")
    assert rt_p001.reachable_by_road is True
    assert rt_p001.unit_id == "R-06"
    assert rt_p001.blocked_crossed >= 1
    assert rt_p001.destination_facility is not None

    rt_p046 = compute_plan_route(sector_data, responders, "P-046")
    assert rt_p046.reachable_by_road is False
    boat_p046 = compute_nearest_boat(sector_data, responders, "P-046")
    assert boat_p046.suggested_boat is not None
    assert boat_p046.suggested_boat.unit_id in {"R-04", "R-05"}

    pool = compute_responder_pool(responders)
    assert "R-06" in pool.available_authenticated_road_ids
    assert "R-03" not in pool.available_authenticated_road_ids
