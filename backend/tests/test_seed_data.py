"""Offline validation tests for precomputed Kherson seed outputs."""

from __future__ import annotations

import json
import math
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import rasterio
import rasterio.transform as rt
import shapely
from shapely.geometry import Point, shape

KHERSON_DIR = Path(__file__).resolve().parent.parent / "data" / "kherson"
METRIC_CRS = "EPSG:32636"
NEAR_ZONE_M = 300.0

REQUIRED_FILES = [
    "sector.json",
    "s1_before.png",
    "s1_after.png",
    "s1_vv_db.tif",
    "urban_mask.tif",
    "dem_spill.tif",
    "hazard.geojson",
    "t_impact.tif",
    "evac_dist_m.tif",
    "roads.graphml",
    "blocked_roads.geojson",
    "facilities.geojson",
    "registered_people.json",
    "responders.json",
    "alerts.json",
    "metrics.json",
]

VALID_VULN_TAGS = {
    "wheelchair",
    "elderly",
    "lives_alone",
    "oxygen_dependent",
    "dialysis",
    "child_care",
    "aid_worker",
}
VALID_CHECKIN_STATUS = {"NOT_ASKED", "SAFE", "NEED_HELP", "NO_RESPONSE"}
VALID_CHECKIN_CHANNEL = {"cell_sms", "kineis", "warden", "none"}
VALID_RESPONDER_TYPE = {"ambulance", "boat", "warden", "ngo_team"}
VALID_OSNMA = {"AUTHENTICATED", "FAILED", "UNAVAILABLE"}
VALID_RESPONDER_STATUS = {"AVAILABLE", "DISPATCHED"}


def _load_json(name: str):
    return json.loads((KHERSON_DIR / name).read_text(encoding="utf-8"))


def _min_edge_key(G: nx.MultiDiGraph, u: int, v: int) -> int:
    edata = G[u][v]
    return int(min(edata.keys(), key=lambda k: (float(edata[k].get("length", math.inf)), int(k))))


def test_required_files_exist_and_parse() -> None:
    for fname in REQUIRED_FILES:
        fpath = KHERSON_DIR / fname
        assert fpath.exists(), f"Missing required file: {fname}"
        assert fpath.stat().st_size < 50 * 1024 * 1024, f"{fname} exceeds 50 MB"

    assert list(KHERSON_DIR.glob("*.aux.xml")) == []

    for json_name in [
        "sector.json",
        "hazard.geojson",
        "blocked_roads.geojson",
        "facilities.geojson",
        "registered_people.json",
        "responders.json",
        "metrics.json",
    ]:
        parsed = _load_json(json_name)
        assert parsed is not None

    ref_path = KHERSON_DIR / "reference_flood.geojson"
    if ref_path.exists():
        ref_fc = _load_json("reference_flood.geojson")
        assert ref_fc["type"] == "FeatureCollection"

    for png_name in ("s1_before.png", "s1_after.png"):
        with rasterio.open(KHERSON_DIR / png_name) as src:
            assert (src.width, src.height, src.count) == (1150, 1110, 4)

    for tif_name in ("t_impact.tif", "evac_dist_m.tif"):
        with rasterio.open(KHERSON_DIR / tif_name) as src:
            assert (src.width, src.height, src.count) == (1150, 1110, 1)
            assert src.nodata == -1.0

    with rasterio.open(KHERSON_DIR / "s1_vv_db.tif") as src:
        assert (src.width, src.height, src.count) == (1150, 1110, 2)
        assert src.dtypes == ("int16", "int16")
        assert src.nodata == -32768.0

    with rasterio.open(KHERSON_DIR / "urban_mask.tif") as src:
        assert (src.width, src.height, src.count) == (1150, 1110, 1)
        assert src.dtypes == ("uint8",)
        arr_u = src.read(1)
        assert set(np.unique(arr_u)).issubset({0, 1})
        assert int(np.count_nonzero(arr_u == 1)) > 0

    with rasterio.open(KHERSON_DIR / "dem_spill.tif") as src:
        assert (src.width, src.height, src.count) == (1150, 1110, 2)
        assert src.dtypes == ("int16", "int16")
        assert src.nodata == -32768.0

    alerts = _load_json("alerts.json")
    assert isinstance(alerts, list) and len(alerts) == 6
    assert [a["alert_id"] for a in alerts] == ["A-01", "A-02", "A-03", "A-04", "A-05", "A-06"]
    for a in alerts:
        assert a["synthetic"] is True
        assert a["source_type"] in {"official", "sensor", "citizen_app", "social_media"}
        assert a["hazard_type"] in {"flood", "fire"}
        assert a["radius_m"] > 0
        assert isinstance(a["placement_rule"], str) and len(a["placement_rule"]) > 0


def test_sector_schema_and_levels() -> None:
    sector = _load_json("sector.json")
    for key in ("sector_id", "name", "bbox", "overlay_corners", "event"):
        assert key in sector
    assert sector["sector_id"] == "kherson"
    assert len(sector["bbox"]) == 4
    assert len(sector["overlay_corners"]) == 4

    ev = sector["event"]
    for key in (
        "date",
        "breach_time",
        "rise_start",
        "peak_time",
        "hours_to_peak",
        "scenario_now",
        "normal_level_m",
        "peak_level_m",
        "dem_source",
        "s1_before",
        "s1_after",
        "sources",
    ):
        assert key in ev
    assert isinstance(ev["normal_level_m"], (int, float))
    assert isinstance(ev["peak_level_m"], (int, float))
    assert ev["normal_level_m"] < ev["peak_level_m"]


def test_hazard_features_valid() -> None:
    hazard = _load_json("hazard.geojson")
    assert hazard["type"] == "FeatureCollection"
    assert len(hazard["features"]) > 0
    for feat in hazard["features"]:
        props = feat["properties"]
        assert props["evidence"] in {"radar", "terrain", "both"}
        assert props["t_impact_min"] >= 0
        geom = shape(feat["geometry"])
        assert geom.is_valid and not geom.is_empty


def test_people_and_responders_schemas_and_hero() -> None:
    people = _load_json("registered_people.json")
    responders = _load_json("responders.json")
    hazard_fc = _load_json("hazard.geojson")

    assert len(people) == 150
    assert len(responders) == 8

    person_ids = [p["person_id"] for p in people]
    assert len(set(person_ids)) == 150

    for p in people:
        assert p["synthetic"] is True
        assert set(p["vulnerability_tags"]).issubset(VALID_VULN_TAGS)
        assert p["checkin_status"] in VALID_CHECKIN_STATUS
        assert p["checkin_channel"] in VALID_CHECKIN_CHANNEL
        assert 3.0 <= p["position_accuracy_m"] <= 10.0

    resp_ids = [r["unit_id"] for r in responders]
    assert len(set(resp_ids)) == 8
    for r in responders:
        assert r["synthetic"] is True
        assert r["type"] in VALID_RESPONDER_TYPE
        assert r["osnma_status"] in VALID_OSNMA
        assert r["status"] in VALID_RESPONDER_STATUS
        assert isinstance(r["kineis_iot_online"], bool)

    hero = people[0]
    assert hero["person_id"] == "P-001"
    assert hero["name"] == "Olena Koval"
    assert hero["age"] == 78
    assert "wheelchair" in hero["vulnerability_tags"]
    assert hero["checkin_status"] == "NO_RESPONSE"
    assert hero["minutes_silent"] == 22

    for other in people[1:]:
        if other["checkin_status"] == "NO_RESPONSE":
            assert other["minutes_silent"] < 22

    # Verify hero survivability gap from t_impact.tif and evac_dist_m.tif
    with (
        rasterio.open(KHERSON_DIR / "t_impact.tif") as t_src,
        rasterio.open(KHERSON_DIR / "evac_dist_m.tif") as e_src,
    ):
        r_px, c_px = rt.rowcol(t_src.transform, hero["lon"], hero["lat"])
        hero_t_impact = float(t_src.read(1)[r_px, c_px])
        hero_evac_m = float(e_src.read(1)[r_px, c_px])
        hero_t_evac = hero_evac_m / hero["walking_speed_mps"] / 60.0
        assert 10.0 <= hero_t_impact <= 60.0
        assert hero_t_evac > hero_t_impact

    # Verify hero hazard factor >= every other person's hazard factor
    radar_both_union = shapely.unary_union(
        [
            shape(f["geometry"])
            for f in hazard_fc["features"]
            if f["properties"]["evidence"] in ("radar", "both")
        ]
    )
    terrain_union = shapely.unary_union(
        [
            shape(f["geometry"])
            for f in hazard_fc["features"]
            if f["properties"]["evidence"] == "terrain"
        ]
    )
    hazard_union_utm = (
        gpd.GeoSeries(
            [shapely.unary_union([shape(f["geometry"]) for f in hazard_fc["features"]])],
            crs="EPSG:4326",
        )
        .to_crs(METRIC_CRS)
        .iloc[0]
    )

    pts_wgs = shapely.points([p["lon"] for p in people], [p["lat"] for p in people])
    pts_utm = gpd.GeoSeries(pts_wgs, crs="EPSG:4326").to_crs(METRIC_CRS).to_numpy()
    in_rb = (
        shapely.contains(radar_both_union, pts_wgs)
        if not radar_both_union.is_empty
        else np.zeros(len(people), dtype=bool)
    )
    in_ter = (
        shapely.contains(terrain_union, pts_wgs)
        if not terrain_union.is_empty
        else np.zeros(len(people), dtype=bool)
    )
    near_z = shapely.distance(hazard_union_utm, pts_utm) <= NEAR_ZONE_M

    h_factors = np.where(in_rb, 1.0, np.where(in_ter, 0.7, np.where(near_z, 0.4, 0.0)))
    assert float(h_factors[0]) >= float(np.max(h_factors[1:]))


def test_hero_routing_invariant() -> None:
    G = ox.load_graphml(KHERSON_DIR / "roads.graphml")
    G_proj = ox.project_graph(G, to_crs=METRIC_CRS)

    blocked_fc = _load_json("blocked_roads.geojson")
    blocked_edges = {
        (int(f["properties"]["u"]), int(f["properties"]["v"]), int(f["properties"]["key"]))
        for f in blocked_fc["features"]
    }
    assert len(blocked_edges) > 0

    G_safe = G.copy()
    G_safe.remove_edges_from(blocked_edges)

    people = _load_json("registered_people.json")
    hero = next(p for p in people if p["person_id"] == "P-001")
    responders = _load_json("responders.json")
    facilities_fc = _load_json("facilities.geojson")

    def snap_utm(lon: float, lat: float) -> int:
        pt_utm = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(METRIC_CRS).iloc[0]
        return int(ox.distance.nearest_nodes(G_proj, pt_utm.x, pt_utm.y))

    hero_node = snap_utm(hero["lon"], hero["lat"])
    hero_utm = gpd.GeoSeries([Point(hero["lon"], hero["lat"])], crs="EPSG:4326").to_crs(METRIC_CRS).iloc[0]
    hero_snap_m = Point(G_proj.nodes[hero_node]["x"], G_proj.nodes[hero_node]["y"]).distance(hero_utm)
    assert hero_snap_m <= 100.0, f"P-001's route would end {hero_snap_m:.0f} m from her pin"

    eligible = [
        r
        for r in responders
        if r["status"] == "AVAILABLE"
        and r["osnma_status"] == "AUTHENTICATED"
        and r["type"] != "boat"
    ]
    assert len(eligible) > 0

    best_resp: tuple[float, str, int] | None = None
    for r in eligible:
        r_node = snap_utm(r["lon"], r["lat"])
        try:
            d = float(nx.shortest_path_length(G_safe, r_node, hero_node, weight="length"))
        except nx.NetworkXNoPath:
            continue
        cand = (d, r["unit_id"], r_node)
        if best_resp is None or cand < best_resp:
            best_resp = cand

    assert (
        best_resp is not None
    ), "No eligible authenticated road responder can reach P-001 on safe graph"
    _, _, resp_node = best_resp

    red_path = nx.shortest_path(G, resp_node, hero_node, weight="length")
    red_blocked_crossed = sum(
        1
        for u, v in zip(red_path[:-1], red_path[1:])
        if (int(u), int(v), _min_edge_key(G, u, v)) in blocked_edges
    )
    assert red_blocked_crossed >= 1

    fac_nodes = {
        f["properties"]["facility_id"]: snap_utm(*f["geometry"]["coordinates"])
        for f in facilities_fc["features"]
    }
    best_fac: tuple[float, str, int] | None = None
    for fid, fnode in sorted(fac_nodes.items()):
        try:
            d_fac = float(nx.shortest_path_length(G_safe, hero_node, fnode, weight="length"))
        except nx.NetworkXNoPath:
            continue
        cand_f = (d_fac, fid, fnode)
        if best_fac is None or cand_f < best_fac:
            best_fac = cand_f

    assert best_fac is not None, "No facility reachable from P-001 on safe graph"
    _, _, chosen_fac_node = best_fac

    green_leg1 = nx.shortest_path(G_safe, resp_node, hero_node, weight="length")
    green_leg2 = nx.shortest_path(G_safe, hero_node, chosen_fac_node, weight="length")
    green_path = green_leg1 + green_leg2[1:]

    assert green_path[-1] in set(fac_nodes.values())
    # Independent of how G_safe was built: no green-route node may sit on a cell that
    # t_impact.tif marks as already flooded at scenario_now (t_impact == 0).
    with rasterio.open(KHERSON_DIR / "t_impact.tif") as t_src:
        t_arr = t_src.read(1)
        for n in green_path:
            r_px, c_px = rt.rowcol(t_src.transform, G.nodes[n]["x"], G.nodes[n]["y"])
            if 0 <= r_px < t_arr.shape[0] and 0 <= c_px < t_arr.shape[1]:
                assert t_arr[r_px, c_px] != 0.0, f"Green route node {n} is on a flooded cell"


def test_metrics_schema_and_bounds() -> None:
    metrics = _load_json("metrics.json")
    expected_keys = {
        "impact_area_km2",
        "radar_confirmed_share",
        "reference_name",
        "reference_iou",
        "reference_iou_city_bank",
        "people_in_zone",
        "unreachable_high_priority",
        "verified_units",
        "impact_area_city_bank_km2",
        "flooded_now_share",
        "blocked_roads_count",
        "blocked_roads_km",
        "radar_recall_city_bank",
    }
    assert expected_keys.issubset(metrics.keys())
    assert metrics["unreachable_high_priority"] is None

    for num_key in (
        "impact_area_km2",
        "radar_confirmed_share",
        "people_in_zone",
        "verified_units",
        "impact_area_city_bank_km2",
        "flooded_now_share",
        "blocked_roads_count",
        "blocked_roads_km",
        "radar_recall_city_bank",
    ):
        assert metrics[num_key] is not None and metrics[num_key] >= 0

    assert 0.0 <= metrics["radar_confirmed_share"] <= 1.0
    assert 0.0 <= metrics["flooded_now_share"] <= 1.0
    assert 0.0 <= metrics["radar_recall_city_bank"] <= 1.0
    for iou_key in ("reference_iou", "reference_iou_city_bank"):
        if metrics[iou_key] is not None:
            assert 0.0 <= metrics[iou_key] <= 1.0
