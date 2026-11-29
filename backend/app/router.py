"""Pure damage-aware responder routing on preloaded NetworkX MultiDiGraphs."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import AbstractSet, Any, Mapping, Sequence

import networkx as nx

from app.data import FacilityStatic, PersonStatic, ResponderStatic
from app.schemas import (
    DestinationFacility,
    DispatchResponse,
    Responder,
    ResponderType,
    SkippedUnverifiedUnit,
    SuggestedBoatUnit,
)

ELIGIBLE_ROAD_TYPES: frozenset[ResponderType] = frozenset(
    {"ambulance", "warden", "ngo_team"}
)
ROAD_SPEED_KMH: float = 25.0
ETA_ASSUMPTION: str = "25 km/h average road speed (assumed)"
NO_SAFE_ROUTE_REASON: str = "No safe road route — boat unit needed"
NO_ELIGIBLE_UNIT_REASON: str = "No available OSNMA-authenticated road responder"


class InvalidUnitError(ValueError):
    """Raised when an explicitly requested responder unit_id is unavailable or ineligible."""


@dataclass(frozen=True)
class RoutingState:
    """Read-only routing inputs passed into plan_dispatch (no file I/O, no graph copy)."""

    graph: nx.MultiDiGraph
    safe_graph: nx.MultiDiGraph
    blocked_edges: AbstractSet[tuple[int, int, int]]
    responders: Sequence[Responder]
    responder_static: Mapping[str, ResponderStatic]
    person_static: Mapping[str, PersonStatic]
    facilities: Sequence[FacilityStatic]


def min_edge_key(G: nx.MultiDiGraph, u: int, v: int) -> int:
    """Return the parallel edge key between (u, v) with minimum length."""
    edata = G[u][v]
    return int(
        min(edata.keys(), key=lambda k: (float(edata[k].get("length", math.inf)), int(k)))
    )


def _path_length_m(G: nx.MultiDiGraph, node_path: Sequence[int]) -> float:
    total = 0.0
    for u, v in zip(node_path[:-1], node_path[1:]):
        k = min_edge_key(G, u, v)
        total += float(G[u][v][k].get("length", 0.0))
    return total


def _path_coords(G: nx.MultiDiGraph, node_path: Sequence[int]) -> list[list[float]]:
    coords: list[list[float]] = []
    for u, v in zip(node_path[:-1], node_path[1:]):
        k = min_edge_key(G, u, v)
        geom = G[u][v][k].get("geometry")
        if geom is not None:
            seg = [[round(float(x), 6), round(float(y), 6)] for x, y in geom.coords]
        else:
            seg = [
                [round(float(G.nodes[u]["x"]), 6), round(float(G.nodes[u]["y"]), 6)],
                [round(float(G.nodes[v]["x"]), 6), round(float(G.nodes[v]["y"]), 6)],
            ]
        if coords:
            coords.extend(seg[1:])
        else:
            coords.extend(seg)
    return coords


def _route_feature(
    G: nx.MultiDiGraph,
    node_path: Sequence[int],
    length_m: float,
    extra_props: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": {"length_m": length_m, **(extra_props or {})},
        "geometry": {
            "type": "LineString",
            "coordinates": _path_coords(G, node_path),
        },
    }


def _nearest_authenticated_boat(
    p_static: PersonStatic,
    responders: Sequence[Responder],
    responder_static: Mapping[str, ResponderStatic],
) -> SuggestedBoatUnit | None:
    best: tuple[float, str] | None = None
    for r in responders:
        if r.status == "AVAILABLE" and r.osnma_status == "AUTHENTICATED" and r.type == "boat":
            rs = responder_static[r.unit_id]
            d_m = math.hypot(rs.utm_x - p_static.utm_x, rs.utm_y - p_static.utm_y)
            cand = (d_m, r.unit_id)
            if best is None or cand < best:
                best = cand
    if best is None:
        return None
    return SuggestedBoatUnit(unit_id=best[1], straight_line_m=round(best[0], 1))


def plan_dispatch(
    person_id: str,
    state: RoutingState,
    unit_id: str | None = None,
) -> DispatchResponse:
    """Plan red (full graph) and green (safe graph) rescue routes for person_id."""
    p_static = state.person_static[person_id]
    p_node = p_static.node_id

    if unit_id is not None:
        matched = next((r for r in state.responders if r.unit_id == unit_id), None)
        if matched is None:
            raise InvalidUnitError(f"Unknown responder unit '{unit_id}'.")
        if matched.type not in ELIGIBLE_ROAD_TYPES:
            raise InvalidUnitError(
                f"Unit '{unit_id}' ({matched.type}) is not an eligible road responder."
            )
        if matched.osnma_status != "AUTHENTICATED":
            raise InvalidUnitError(
                f"Unit '{unit_id}' is not OSNMA-authenticated (status: {matched.osnma_status})."
            )
        if matched.status != "AVAILABLE":
            raise InvalidUnitError(
                f"Unit '{unit_id}' is not AVAILABLE (current status: {matched.status})."
            )

    avail_road = [
        r
        for r in state.responders
        if r.status == "AVAILABLE" and r.type in ELIGIBLE_ROAD_TYPES
    ]
    eligible_auth = [r for r in avail_road if r.osnma_status == "AUTHENTICATED"]

    if not eligible_auth:
        return DispatchResponse(
            unit_id=None,
            unit_type=None,
            red_route=None,
            green_route=None,
            green_leg_to_person_m=None,
            blocked_crossed=0,
            eta_min=None,
            eta_total_min=None,
            eta_assumption=ETA_ASSUMPTION,
            destination_facility=None,
            person_snap_m=p_static.snap_m,
            skipped_unverified=[],
            reason=NO_ELIGIBLE_UNIT_REASON,
            suggested_boat_unit=_nearest_authenticated_boat(
                p_static, state.responders, state.responder_static
            ),
        )

    # One reverse Dijkstra on G_safe finds shortest safe-graph distance r_node -> p_node.
    safe_dist_to_person: dict[int, float] = dict(
        nx.single_source_dijkstra_path_length(
            state.safe_graph.reverse(copy=False), p_node, weight="length"
        )
    )

    best_safe_resp: tuple[float, str, Responder] | None = None
    if unit_id is not None:
        explicit_resp = next(r for r in eligible_auth if r.unit_id == unit_id)
        explicit_node = state.responder_static[unit_id].node_id
        d_explicit = safe_dist_to_person.get(explicit_node)
        if d_explicit is not None:
            best_safe_resp = (float(d_explicit), unit_id, explicit_resp)
    else:
        for r in eligible_auth:
            r_node = state.responder_static[r.unit_id].node_id
            d_safe = safe_dist_to_person.get(r_node)
            if d_safe is not None:
                cand = (float(d_safe), r.unit_id, r)
                if best_safe_resp is None or cand[:2] < best_safe_resp[:2]:
                    best_safe_resp = cand

    # Forward Dijkstra on G_safe from p_node finds nearest reachable destination facility.
    safe_dist_from_person: dict[int, float] = dict(
        nx.single_source_dijkstra_path_length(state.safe_graph, p_node, weight="length")
    )
    best_fac: tuple[float, str, FacilityStatic] | None = None
    for fac in state.facilities:
        d_fac = safe_dist_from_person.get(fac.node_id)
        if d_fac is not None:
            cand_f = (float(d_fac), fac.facility_id, fac)
            if best_fac is None or cand_f[:2] < best_fac[:2]:
                best_fac = cand_f

    if unit_id is not None and (best_safe_resp is None or best_fac is None):
        raise InvalidUnitError(
            f"Unit '{unit_id}' has no flood-safe road route to resident '{person_id}'."
        )

    # Fallback when person is cut off from eligible responders or facilities on G_safe.
    if best_safe_resp is None or best_fac is None:
        full_dist_to_person: dict[int, float] = dict(
            nx.single_source_dijkstra_path_length(
                state.graph.reverse(copy=False), p_node, weight="length"
            )
        )
        best_full_resp: tuple[float, str, Responder] | None = None
        for r in eligible_auth:
            r_node = state.responder_static[r.unit_id].node_id
            d_full = full_dist_to_person.get(r_node)
            if d_full is not None:
                cand_full = (float(d_full), r.unit_id, r)
                if best_full_resp is None or cand_full[:2] < best_full_resp[:2]:
                    best_full_resp = cand_full

        # The red route is shown for context only: no road unit is dispatched here, so
        # unit_id stays null and the road unit is named only inside the red route's
        # properties. The operator is pointed to suggested_boat_unit instead.
        red_feature: dict[str, Any] | None = None
        blocked_crossed = 0
        if best_full_resp is not None:
            _, _, chosen_r = best_full_resp
            r_node = state.responder_static[chosen_r.unit_id].node_id
            red_nodes = nx.shortest_path(state.graph, r_node, p_node, weight="length")
            red_len_m = round(_path_length_m(state.graph, red_nodes), 1)
            red_feature = _route_feature(
                state.graph,
                red_nodes,
                red_len_m,
                {"unit_id": chosen_r.unit_id, "unit_type": chosen_r.type},
            )
            blocked_crossed = sum(
                1
                for u, v in zip(red_nodes[:-1], red_nodes[1:])
                if (int(u), int(v), min_edge_key(state.graph, u, v)) in state.blocked_edges
            )

        return DispatchResponse(
            unit_id=None,
            unit_type=None,
            red_route=red_feature,
            green_route=None,
            green_leg_to_person_m=None,
            blocked_crossed=blocked_crossed,
            eta_min=None,
            eta_total_min=None,
            eta_assumption=ETA_ASSUMPTION,
            destination_facility=None,
            person_snap_m=p_static.snap_m,
            skipped_unverified=[],
            reason=NO_SAFE_ROUTE_REASON,
            suggested_boat_unit=_nearest_authenticated_boat(
                p_static, state.responders, state.responder_static
            ),
        )

    chosen_safe_dist, chosen_uid, chosen_resp = best_safe_resp
    chosen_fac = best_fac[2]
    r_node = state.responder_static[chosen_uid].node_id

    # Closer available road units skipped because OSNMA is not AUTHENTICATED.
    skipped: list[SkippedUnverifiedUnit] = []
    for r in avail_road:
        if r.osnma_status != "AUTHENTICATED":
            u_node = state.responder_static[r.unit_id].node_id
            d_unv = safe_dist_to_person.get(u_node)
            if d_unv is not None and d_unv < chosen_safe_dist:
                skipped.append(
                    SkippedUnverifiedUnit(
                        unit_id=r.unit_id,
                        type=r.type,
                        osnma_status=r.osnma_status,
                        safe_distance_m=round(float(d_unv), 1),
                    )
                )
    skipped.sort(key=lambda u: (u.safe_distance_m, u.unit_id))

    # Red route on full graph G
    red_nodes = nx.shortest_path(state.graph, r_node, p_node, weight="length")
    red_len_m = round(_path_length_m(state.graph, red_nodes), 1)
    red_feature = _route_feature(state.graph, red_nodes, red_len_m)
    blocked_crossed = sum(
        1
        for u, v in zip(red_nodes[:-1], red_nodes[1:])
        if (int(u), int(v), min_edge_key(state.graph, u, v)) in state.blocked_edges
    )

    # Green route on safe graph G_safe: responder -> person -> destination facility
    green_leg1 = nx.shortest_path(state.safe_graph, r_node, p_node, weight="length")
    green_leg2 = nx.shortest_path(state.safe_graph, p_node, chosen_fac.node_id, weight="length")
    green_nodes = green_leg1 + green_leg2[1:]

    raw_leg1_m = _path_length_m(state.safe_graph, green_leg1)
    raw_leg2_m = _path_length_m(state.safe_graph, green_leg2)
    leg_to_person_m = round(raw_leg1_m, 1)
    total_green_m = round(raw_leg1_m + raw_leg2_m, 1)
    green_feature = _route_feature(state.safe_graph, green_nodes, total_green_m)

    eta_min = round(leg_to_person_m / 1000.0 / ROAD_SPEED_KMH * 60.0, 1)
    eta_total_min = round(total_green_m / 1000.0 / ROAD_SPEED_KMH * 60.0, 1)

    return DispatchResponse(
        unit_id=chosen_uid,
        unit_type=chosen_resp.type,
        red_route=red_feature,
        green_route=green_feature,
        green_leg_to_person_m=leg_to_person_m,
        blocked_crossed=blocked_crossed,
        eta_min=eta_min,
        eta_total_min=eta_total_min,
        eta_assumption=ETA_ASSUMPTION,
        destination_facility=DestinationFacility(
            facility_id=chosen_fac.facility_id,
            name=chosen_fac.name,
            type=chosen_fac.type,
        ),
        person_snap_m=p_static.snap_m,
        skipped_unverified=skipped,
    )
