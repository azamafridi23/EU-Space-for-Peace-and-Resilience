"""Unit and performance tests for damage-aware routing (backend/app/router.py)."""

from __future__ import annotations

import statistics
import time

import networkx as nx
from shapely.geometry import shape

from app.data import FacilityStatic, PersonStatic, ResponderStatic, SectorData
from app.router import (
    InvalidUnitError,
    NO_ELIGIBLE_UNIT_REASON,
    NO_SAFE_ROUTE_REASON,
    RoutingState,
    min_edge_key,
    plan_dispatch,
)
from app.routes import DemoState
from app.schemas import Responder


def _routing_state_from_sector(sector_data: SectorData) -> RoutingState:
    return RoutingState(
        graph=sector_data.graph,
        safe_graph=sector_data.safe_graph,
        blocked_edges=sector_data.blocked_edges,
        responders=sector_data.responders_initial,
        responder_static=sector_data.responder_static,
        person_static=sector_data.person_static,
        facilities=sector_data.facilities,
    )


def test_hero_dispatch_invariants_and_eta_formula(sector_data: SectorData) -> None:
    r_state = _routing_state_from_sector(sector_data)
    res = plan_dispatch("P-001", r_state)

    # Recompute expected unit & facility directly from safe_graph to cross-check without hard-coding
    hero_node = sector_data.person_static["P-001"].node_id
    rev_dists = nx.single_source_dijkstra_path_length(
        sector_data.safe_graph.reverse(copy=False), hero_node, weight="length"
    )
    eligible = [
        r
        for r in sector_data.responders_initial
        if r.status == "AVAILABLE" and r.osnma_status == "AUTHENTICATED" and r.type != "boat"
    ]
    expected_uid = min(
        eligible,
        key=lambda r: (rev_dists[sector_data.responder_static[r.unit_id].node_id], r.unit_id),
    ).unit_id

    fwd_dists = nx.single_source_dijkstra_path_length(
        sector_data.safe_graph, hero_node, weight="length"
    )
    expected_fac = min(
        sector_data.facilities,
        key=lambda f: (fwd_dists[f.node_id], f.facility_id),
    )

    assert res.unit_id == expected_uid == "R-06"
    assert res.destination_facility is not None
    assert res.destination_facility.facility_id == expected_fac.facility_id == "F-10"
    assert res.blocked_crossed >= 1
    assert res.red_route is not None
    assert res.green_route is not None
    assert res.green_leg_to_person_m is not None
    assert res.reason is None

    # ETA formula check
    assert res.eta_min == round(res.green_leg_to_person_m / 1000.0 / 25.0 * 60.0, 1)
    green_total_m = float(res.green_route["properties"]["length_m"])
    assert res.eta_total_min == round(green_total_m / 1000.0 / 25.0 * 60.0, 1)

    # Verify green route geometry is valid, crosses 0 blocked edges, and ends at F-10's coordinates
    green_geom = shape(res.green_route["geometry"])
    assert green_geom.is_valid and not green_geom.is_empty
    fac_node = expected_fac.node_id
    end_lon, end_lat = res.green_route["geometry"]["coordinates"][-1]
    assert end_lon == round(float(sector_data.graph.nodes[fac_node]["x"]), 6)
    assert end_lat == round(float(sector_data.graph.nodes[fac_node]["y"]), 6)

    resp_node = sector_data.responder_static[res.unit_id].node_id
    leg1 = nx.shortest_path(sector_data.safe_graph, resp_node, hero_node, weight="length")
    leg2 = nx.shortest_path(sector_data.safe_graph, hero_node, fac_node, weight="length")
    full_green_nodes = leg1 + leg2[1:]
    assert all(
        (int(u), int(v), min_edge_key(sector_data.safe_graph, u, v)) not in sector_data.blocked_edges
        for u, v in zip(full_green_nodes[:-1], full_green_nodes[1:])
    )


def test_dispatched_unit_marked_and_not_reused(sector_data: SectorData) -> None:
    demo = DemoState(sector_data)
    demo.mark_scan()
    checkin = demo.run_checkin()

    first = demo.dispatch("P-001")
    assert first.unit_id == "R-06"
    assert demo.responder_status["R-06"] == "DISPATCHED"

    other_id = next(item.person_id for item in checkin.triage_queue if item.person_id != "P-001")
    second = demo.dispatch(other_id)
    assert second.unit_id != "R-06"

    # Once R-06 (6.11 km) and R-01 (6.25 km) are DISPATCHED, dispatching P-001 on a fresh state
    # chooses R-08 (8.81 km) and reports closer R-03 (FAILED, 7.29 km) in skipped_unverified.
    modified_responders = [
        r.model_copy(update={"status": "DISPATCHED"}) if r.unit_id in ("R-06", "R-01") else r
        for r in sector_data.responders_initial
    ]
    r_state = RoutingState(
        graph=sector_data.graph,
        safe_graph=sector_data.safe_graph,
        blocked_edges=sector_data.blocked_edges,
        responders=modified_responders,
        responder_static=sector_data.responder_static,
        person_static=sector_data.person_static,
        facilities=sector_data.facilities,
    )
    res_skip = plan_dispatch("P-001", r_state)
    assert res_skip.unit_id == "R-08"
    assert [u.unit_id for u in res_skip.skipped_unverified] == ["R-03"]
    assert res_skip.skipped_unverified[0].trust_label == "UNVERIFIED"
    assert res_skip.skipped_unverified[0].osnma_status == "FAILED"


def test_no_green_route_and_no_eligible_unit_on_tiny_graph() -> None:
    G = nx.MultiDiGraph()
    G.add_node(1, x=32.60, y=46.63)  # road responder node
    G.add_node(2, x=32.61, y=46.62)  # person node (isolated when edge 1->2 blocked)
    G.add_node(3, x=32.62, y=46.64)  # facility node
    G.add_edge(1, 2, key=0, length=500.0)
    G.add_edge(2, 3, key=0, length=600.0)

    blocked = frozenset({(1, 2, 0)})
    G_safe = G.copy()
    G_safe.remove_edges_from(blocked)

    responders = [
        Responder(
            unit_id="R-01",
            type="ambulance",
            lat=46.63,
            lon=32.60,
            position_accuracy_m=0.3,
            osnma_status="AUTHENTICATED",
            kineis_iot_online=True,
            status="AVAILABLE",
            synthetic=True,
        ),
        Responder(
            unit_id="R-04",
            type="boat",
            lat=46.625,
            lon=32.605,
            position_accuracy_m=0.3,
            osnma_status="AUTHENTICATED",
            kineis_iot_online=True,
            status="AVAILABLE",
            synthetic=True,
        ),
    ]
    r_static = {
        "R-01": ResponderStatic(unit_id="R-01", node_id=1, snap_m=0.0, utm_x=0.0, utm_y=1000.0),
        "R-04": ResponderStatic(unit_id="R-04", node_id=1, snap_m=0.0, utm_x=300.0, utm_y=400.0),
    }
    p_static = {
        "P-ISO": PersonStatic(
            person_id="P-ISO",
            in_zone=True,
            hazard_evidence="terrain",
            hazard_factor=0.7,
            t_impact_min=0.0,
            t_evacuate_min=50.0,
            node_id=2,
            snap_m=12.3,
            utm_x=0.0,
            utm_y=0.0,
        )
    }
    facs = [
        FacilityStatic(
            facility_id="F-01", name="Test Hospital", type="hospital", node_id=3, snap_m=0.0
        )
    ]

    state = RoutingState(
        graph=G,
        safe_graph=G_safe,
        blocked_edges=blocked,
        responders=responders,
        responder_static=r_static,
        person_static=p_static,
        facilities=facs,
    )
    res = plan_dispatch("P-ISO", state)
    assert res.green_route is None
    assert res.reason == NO_SAFE_ROUTE_REASON
    # No road unit is sent when there is no safe road route; the red route only names
    # the road unit it was drawn from, for context.
    assert res.unit_id is None
    assert res.unit_type is None
    assert res.red_route is not None
    assert res.red_route["properties"]["unit_id"] == "R-01"
    assert res.blocked_crossed == 1
    assert res.suggested_boat_unit is not None
    assert res.suggested_boat_unit.unit_id == "R-04"
    assert res.suggested_boat_unit.straight_line_m == 500.0

    # Also check no-eligible-unit case (road responder already DISPATCHED)
    dispatched_only = [responders[0].model_copy(update={"status": "DISPATCHED"}), responders[1]]
    state_none = RoutingState(
        graph=G,
        safe_graph=G_safe,
        blocked_edges=blocked,
        responders=dispatched_only,
        responder_static=r_static,
        person_static=p_static,
        facilities=facs,
    )
    res_none = plan_dispatch("P-ISO", state_none)
    assert res_none.unit_id is None
    assert res_none.green_route is None
    assert res_none.reason == NO_ELIGIBLE_UNIT_REASON
    assert res_none.suggested_boat_unit is not None
    assert res_none.suggested_boat_unit.unit_id == "R-04"


def test_dispatch_median_latency_under_200ms(sector_data: SectorData) -> None:
    durations_ms: list[float] = []
    for _ in range(5):
        fresh_state = _routing_state_from_sector(sector_data)
        t0 = time.perf_counter()
        res = plan_dispatch("P-001", fresh_state)
        durations_ms.append((time.perf_counter() - t0) * 1000.0)
        assert res.green_route is not None

    median_ms = statistics.median(durations_ms)
    assert median_ms < 200.0, f"Median dispatch took {median_ms:.1f} ms (>= 200 ms)"


def test_explicit_unit_id_selection_and_validation(sector_data: SectorData) -> None:
    import pytest

    r_state = _routing_state_from_sector(sector_data)
    # R-01 is an AVAILABLE AUTHENTICATED ambulance (not the closest unit R-06, which is a warden)
    res_r01 = plan_dispatch("P-001", r_state, unit_id="R-01")
    assert res_r01.unit_id == "R-01"
    assert res_r01.unit_type == "ambulance"
    assert res_r01.green_route is not None
    assert res_r01.eta_min is not None

    # Unauthenticated unit R-03 -> InvalidUnitError
    with pytest.raises(InvalidUnitError, match="OSNMA-authenticated"):
        plan_dispatch("P-001", r_state, unit_id="R-03")

    # Boat unit R-04 -> InvalidUnitError
    with pytest.raises(InvalidUnitError, match="eligible road responder"):
        plan_dispatch("P-001", r_state, unit_id="R-04")

    # Unknown unit -> InvalidUnitError
    with pytest.raises(InvalidUnitError, match="Unknown responder"):
        plan_dispatch("P-001", r_state, unit_id="R-99")

    # Cut-off person P-046 with explicit road unit -> InvalidUnitError
    with pytest.raises(InvalidUnitError, match="no flood-safe road route"):
        plan_dispatch("P-046", r_state, unit_id="R-01")
