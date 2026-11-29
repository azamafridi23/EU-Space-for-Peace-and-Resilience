"""Startup loader and validator for precomputed Kherson sector files."""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import rasterio
import rasterio.features as rf
import rasterio.transform as rt
import shapely
from scipy import ndimage
from shapely.geometry import Point, shape

from app.schemas import (
    CheckinChannel,
    CheckinStatus,
    FacilityType,
    Metrics,
    PersonHazardEvidence,
    Responder,
    SectorInfo,
    VulnerabilityTag,
)

METRIC_CRS = "EPSG:32636"
WGS84_CRS = "EPSG:4326"
NEAR_ZONE_M = 300.0

AlertSourceType = Literal["official", "sensor", "citizen_app", "social_media"]
AlertHazardType = Literal["flood", "fire"]


@dataclass(frozen=True)
class SimulatedAlert:
    """Simulated incoming multi-source alert loaded from alerts.json."""

    alert_id: str
    source_type: AlertSourceType
    hazard_type: AlertHazardType
    text: str
    lat: float
    lon: float
    radius_m: float
    received_min_before_now: int
    synthetic: bool
    placement_rule: str
    expected_verdict: str | None
    utm_x: float
    utm_y: float


@dataclass(frozen=True)
class PersonRecord:
    """Immutable scripted resident record loaded from registered_people.json."""

    person_id: str
    name: str
    age: int
    vulnerability_tags: tuple[VulnerabilityTag, ...]
    walking_speed_mps: float
    lat: float
    lon: float
    position_accuracy_m: float
    checkin_status: CheckinStatus
    checkin_channel: CheckinChannel
    minutes_silent: int
    synthetic: bool


@dataclass(frozen=True)
class PersonStatic:
    """Precomputed spatial and graph-snap attributes for a resident."""

    person_id: str
    in_zone: bool
    hazard_evidence: PersonHazardEvidence | None
    hazard_factor: float
    t_impact_min: float
    t_evacuate_min: float
    node_id: int
    snap_m: float
    utm_x: float
    utm_y: float


@dataclass(frozen=True)
class ResponderStatic:
    """Precomputed road-node snap and UTM coordinates for a responder unit."""

    unit_id: str
    node_id: int
    snap_m: float
    utm_x: float
    utm_y: float


@dataclass(frozen=True)
class FacilityStatic:
    """Precomputed facility metadata and snapped road-graph node."""

    facility_id: str
    name: str
    type: FacilityType
    node_id: int
    snap_m: float


@dataclass(frozen=True)
class SectorData:
    """All immutable Kherson sector datasets loaded once at server startup."""

    sector: SectorInfo
    hazard_geojson: dict[str, Any]
    blocked_roads_geojson: dict[str, Any]
    facilities_geojson: dict[str, Any]
    metrics_base: Metrics
    people: tuple[PersonRecord, ...]
    person_by_id: dict[str, PersonRecord]
    person_static: dict[str, PersonStatic]
    responders_initial: tuple[Responder, ...]
    responder_static: dict[str, ResponderStatic]
    facilities: tuple[FacilityStatic, ...]
    graph: nx.MultiDiGraph
    safe_graph: nx.MultiDiGraph
    blocked_edges: frozenset[tuple[int, int, int]]
    grid_transform: rasterio.Affine
    t_impact_arr: np.ndarray
    s1_before_db: np.ndarray
    s1_after_db: np.ndarray
    urban_mask: np.ndarray
    dem_m: np.ndarray
    spill_level_m: np.ndarray
    reference_flood_mask: np.ndarray
    both_union_wgs84: Any
    radar_union_wgs84: Any
    terrain_union_wgs84: Any
    all_hazard_wgs84: Any
    alerts: tuple[SimulatedAlert, ...]
    alert_by_id: dict[str, SimulatedAlert]
    startup_load_ms: float


def _require_file(data_dir: Path, filename: str) -> Path:
    fpath = data_dir / filename
    if not fpath.is_file():
        raise RuntimeError(f"Missing required sector file '{filename}' in {data_dir}")
    return fpath


def _load_json_file(data_dir: Path, filename: str) -> Any:
    fpath = _require_file(data_dir, filename)
    try:
        return json.loads(fpath.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Invalid JSON in '{filename}': {exc}") from exc


def _load_raster_file(data_dir: Path, filename: str) -> tuple[np.ndarray, rasterio.Affine]:
    fpath = _require_file(data_dir, filename)
    try:
        with rasterio.open(fpath) as src:
            if src.count < 1:
                raise ValueError("expected at least 1 raster band")
            arr = src.read(1).astype(np.float32)
            return arr, src.transform
    except Exception as exc:
        raise RuntimeError(f"Invalid raster '{filename}': {exc}") from exc


def load_sector_data(data_dir: Path) -> SectorData:
    """Load, validate, and pre-index every Kherson file once at startup."""
    t0 = time.perf_counter()

    # Check static PNG overlays exist up front so /api/scan never points at 404s.
    _require_file(data_dir, "s1_before.png")
    _require_file(data_dir, "s1_after.png")

    raw_sector = _load_json_file(data_dir, "sector.json")
    try:
        sector = SectorInfo.model_validate(raw_sector)
    except Exception as exc:
        raise RuntimeError(f"Invalid schema in 'sector.json': {exc}") from exc

    raw_metrics = _load_json_file(data_dir, "metrics.json")
    try:
        metrics_base = Metrics.model_validate(raw_metrics)
    except Exception as exc:
        raise RuntimeError(f"Invalid schema in 'metrics.json': {exc}") from exc

    hazard_geojson = _load_json_file(data_dir, "hazard.geojson")
    if not isinstance(hazard_geojson, dict) or hazard_geojson.get("type") != "FeatureCollection":
        raise RuntimeError("Invalid GeoJSON FeatureCollection in 'hazard.geojson'")

    blocked_roads_geojson = _load_json_file(data_dir, "blocked_roads.geojson")
    if (
        not isinstance(blocked_roads_geojson, dict)
        or blocked_roads_geojson.get("type") != "FeatureCollection"
    ):
        raise RuntimeError("Invalid GeoJSON FeatureCollection in 'blocked_roads.geojson'")

    facilities_geojson = _load_json_file(data_dir, "facilities.geojson")
    if (
        not isinstance(facilities_geojson, dict)
        or facilities_geojson.get("type") != "FeatureCollection"
    ):
        raise RuntimeError("Invalid GeoJSON FeatureCollection in 'facilities.geojson'")

    raw_people = _load_json_file(data_dir, "registered_people.json")
    if not isinstance(raw_people, list) or len(raw_people) == 0:
        raise RuntimeError("Invalid or empty list in 'registered_people.json'")

    raw_responders = _load_json_file(data_dir, "responders.json")
    if not isinstance(raw_responders, list) or len(raw_responders) == 0:
        raise RuntimeError("Invalid or empty list in 'responders.json'")

    try:
        responders_initial = tuple(Responder.model_validate(r) for r in raw_responders)
    except Exception as exc:
        raise RuntimeError(f"Invalid responder entry in 'responders.json': {exc}") from exc

    try:
        people_list: list[PersonRecord] = []
        for p in raw_people:
            people_list.append(
                PersonRecord(
                    person_id=str(p["person_id"]),
                    name=str(p["name"]),
                    age=int(p["age"]),
                    vulnerability_tags=tuple(p["vulnerability_tags"]),
                    walking_speed_mps=float(p["walking_speed_mps"]),
                    lat=float(p["lat"]),
                    lon=float(p["lon"]),
                    position_accuracy_m=float(p["position_accuracy_m"]),
                    checkin_status=p["checkin_status"],
                    checkin_channel=p["checkin_channel"],
                    minutes_silent=int(p["minutes_silent"]),
                    synthetic=bool(p["synthetic"]),
                )
            )
        people = tuple(people_list)
    except Exception as exc:
        raise RuntimeError(f"Invalid person entry in 'registered_people.json': {exc}") from exc

    t_impact_arr, t_transform = _load_raster_file(data_dir, "t_impact.tif")
    evac_dist_arr, e_transform = _load_raster_file(data_dir, "evac_dist_m.tif")
    if t_impact_arr.shape != evac_dist_arr.shape or not np.allclose(
        tuple(t_transform)[:6], tuple(e_transform)[:6], atol=1e-9
    ):
        raise RuntimeError(
            "Grid mismatch between 't_impact.tif' and 'evac_dist_m.tif'"
        )
    height, width = t_impact_arr.shape

    if not (t_impact_arr >= 0.0).any():
        raise RuntimeError("No valid hazard pixels found in 't_impact.tif'")

    # Load Phase 4b evidence rasters (s1_vv_db.tif, urban_mask.tif, dem_spill.tif) and alerts.json.
    s1_vv_path = _require_file(data_dir, "s1_vv_db.tif")
    try:
        with rasterio.open(s1_vv_path) as src:
            if src.count != 2 or src.dtypes[0] != "int16":
                raise ValueError("expected 2 int16 bands")
            if (src.height, src.width) != (height, width) or not np.allclose(
                tuple(src.transform)[:6], tuple(t_transform)[:6], atol=1e-9
            ):
                raise ValueError("grid mismatch with t_impact.tif")
            b1 = src.read(1)
            b2 = src.read(2)
            s1_before_db = np.where(b1 == -32768, np.nan, b1.astype(np.float32) / 100.0)
            s1_after_db = np.where(b2 == -32768, np.nan, b2.astype(np.float32) / 100.0)
    except Exception as exc:
        raise RuntimeError(f"Invalid raster 's1_vv_db.tif': {exc}") from exc

    urban_path = _require_file(data_dir, "urban_mask.tif")
    try:
        with rasterio.open(urban_path) as src:
            if src.count != 1 or src.dtypes[0] != "uint8":
                raise ValueError("expected 1 uint8 band")
            if (src.height, src.width) != (height, width) or not np.allclose(
                tuple(src.transform)[:6], tuple(t_transform)[:6], atol=1e-9
            ):
                raise ValueError("grid mismatch with t_impact.tif")
            urban_mask = src.read(1)
    except Exception as exc:
        raise RuntimeError(f"Invalid raster 'urban_mask.tif': {exc}") from exc

    dem_spill_path = _require_file(data_dir, "dem_spill.tif")
    try:
        with rasterio.open(dem_spill_path) as src:
            if src.count != 2 or src.dtypes[0] != "int16":
                raise ValueError("expected 2 int16 bands")
            if (src.height, src.width) != (height, width) or not np.allclose(
                tuple(src.transform)[:6], tuple(t_transform)[:6], atol=1e-9
            ):
                raise ValueError("grid mismatch with t_impact.tif")
            d_raw = src.read(1)
            sp_raw = src.read(2)
            dem_m = np.where(d_raw == -32768, np.nan, d_raw.astype(np.float32) / 100.0)
            spill_level_m = np.where(
                sp_raw == -32768, np.nan, sp_raw.astype(np.float32) / 100.0
            )
    except Exception as exc:
        raise RuntimeError(f"Invalid raster 'dem_spill.tif': {exc}") from exc

    raw_alerts = _load_json_file(data_dir, "alerts.json")
    if not isinstance(raw_alerts, list) or len(raw_alerts) == 0:
        raise RuntimeError("Invalid or empty list in 'alerts.json'")
    try:
        a_pts_utm = (
            gpd.GeoSeries(
                shapely.points([float(a["lon"]) for a in raw_alerts], [float(a["lat"]) for a in raw_alerts]),
                crs=WGS84_CRS,
            )
            .to_crs(METRIC_CRS)
            .to_numpy()
        )
        alerts_list: list[SimulatedAlert] = []
        for idx, a in enumerate(raw_alerts):
            st = a["source_type"]
            ht = a["hazard_type"]
            if st not in ("official", "sensor", "citizen_app", "social_media"):
                raise ValueError(f"Unsupported alert source_type '{st}'")
            if ht not in ("flood", "fire"):
                raise ValueError(f"Unsupported alert hazard_type '{ht}'")
            alerts_list.append(
                SimulatedAlert(
                    alert_id=str(a["alert_id"]),
                    source_type=st,
                    hazard_type=ht,
                    text=str(a["text"]),
                    lat=float(a["lat"]),
                    lon=float(a["lon"]),
                    radius_m=float(a["radius_m"]),
                    received_min_before_now=int(a["received_min_before_now"]),
                    synthetic=bool(a["synthetic"]),
                    placement_rule=str(a.get("placement_rule", "")),
                    expected_verdict=(
                        str(a["expected_verdict"]) if a.get("expected_verdict") is not None else None
                    ),
                    utm_x=float(a_pts_utm[idx].x),
                    utm_y=float(a_pts_utm[idx].y),
                )
            )
        alerts = tuple(alerts_list)
        alert_by_id = {a.alert_id: a for a in alerts}
    except Exception as exc:
        raise RuntimeError(f"Invalid alert entry in 'alerts.json': {exc}") from exc

    ref_flood_path = data_dir / "reference_flood.geojson"
    if ref_flood_path.is_file():
        ref_fc = _load_json_file(data_dir, "reference_flood.geojson")
        ref_feats = ref_fc.get("features") if isinstance(ref_fc, dict) else None
        if ref_feats:
            reference_flood_mask = rf.rasterize(
                [(shape(f["geometry"]), 1) for f in ref_feats],
                out_shape=(height, width),
                transform=t_transform,
                fill=0,
                dtype="uint8",
            ).astype(bool)
        else:
            reference_flood_mask = np.zeros((height, width), dtype=bool)
    else:
        reference_flood_mask = np.zeros((height, width), dtype=bool)

    # Precompute nearest valid hazard-pixel indices for near-zone points where t_impact < 0.
    _, nearest_hazard_idx = ndimage.distance_transform_edt(
        t_impact_arr < 0.0, return_indices=True
    )

    # Load road graph once and build projected copy solely for nearest-node snapping.
    graph_path = _require_file(data_dir, "roads.graphml")
    try:
        G = ox.load_graphml(graph_path)
        G_proj = ox.project_graph(G, to_crs=METRIC_CRS)
    except Exception as exc:
        raise RuntimeError(f"Invalid graph in 'roads.graphml': {exc}") from exc

    try:
        blocked_edges = frozenset(
            (
                int(feat["properties"]["u"]),
                int(feat["properties"]["v"]),
                int(feat["properties"]["key"]),
            )
            for feat in blocked_roads_geojson["features"]
        )
    except Exception as exc:
        raise RuntimeError(f"Invalid edge properties in 'blocked_roads.geojson': {exc}") from exc

    G_safe = G.copy()
    G_safe.remove_edges_from(blocked_edges)

    # Build hazard unions by evidence class for exact polygon & 300 m near-zone lookups.
    try:
        both_geoms = [
            shape(f["geometry"])
            for f in hazard_geojson["features"]
            if f["properties"]["evidence"] == "both"
        ]
        radar_geoms = [
            shape(f["geometry"])
            for f in hazard_geojson["features"]
            if f["properties"]["evidence"] == "radar"
        ]
        terrain_geoms = [
            shape(f["geometry"])
            for f in hazard_geojson["features"]
            if f["properties"]["evidence"] == "terrain"
        ]
    except Exception as exc:
        raise RuntimeError(f"Invalid feature geometry/properties in 'hazard.geojson': {exc}") from exc

    both_union = shapely.unary_union(both_geoms) if both_geoms else shapely.GeometryCollection()
    radar_union = shapely.unary_union(radar_geoms) if radar_geoms else shapely.GeometryCollection()
    terrain_union = (
        shapely.unary_union(terrain_geoms) if terrain_geoms else shapely.GeometryCollection()
    )
    all_hazard_wgs84 = shapely.unary_union([both_union, radar_union, terrain_union])
    all_hazard_utm = (
        gpd.GeoSeries([all_hazard_wgs84], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]
    )

    # Snap people to nearest road nodes and precompute static triage inputs.
    p_pts_wgs84 = shapely.points([p.lon for p in people], [p.lat for p in people])
    p_pts_utm = gpd.GeoSeries(p_pts_wgs84, crs=WGS84_CRS).to_crs(METRIC_CRS).to_numpy()
    p_xs = [float(pt.x) for pt in p_pts_utm]
    p_ys = [float(pt.y) for pt in p_pts_utm]
    p_nodes_arr = np.asarray(ox.distance.nearest_nodes(G_proj, p_xs, p_ys), dtype=np.int64)

    in_both = (
        shapely.contains(both_union, p_pts_wgs84)
        if not both_union.is_empty
        else np.zeros(len(people), dtype=bool)
    )
    in_radar = (
        shapely.contains(radar_union, p_pts_wgs84)
        if not radar_union.is_empty
        else np.zeros(len(people), dtype=bool)
    )
    in_terrain = (
        shapely.contains(terrain_union, p_pts_wgs84)
        if not terrain_union.is_empty
        else np.zeros(len(people), dtype=bool)
    )
    dists_to_hazard_m = shapely.distance(all_hazard_utm, p_pts_utm)

    rows_arr, cols_arr = rt.rowcol(
        t_transform, [p.lon for p in people], [p.lat for p in people]
    )

    person_static: dict[str, PersonStatic] = {}
    person_by_id: dict[str, PersonRecord] = {}
    for idx, p in enumerate(people):
        person_by_id[p.person_id] = p
        nid = int(p_nodes_arr[idx])
        ux, uy = p_xs[idx], p_ys[idx]
        snap_m = math.hypot(float(G_proj.nodes[nid]["x"]) - ux, float(G_proj.nodes[nid]["y"]) - uy)

        if bool(in_both[idx]):
            ev_cls: PersonHazardEvidence | None = "both"
            h_factor = 1.0
            in_z = True
        elif bool(in_radar[idx]):
            ev_cls = "radar"
            h_factor = 1.0
            in_z = True
        elif bool(in_terrain[idx]):
            ev_cls = "terrain"
            h_factor = 0.7
            in_z = True
        elif float(dists_to_hazard_m[idx]) <= NEAR_ZONE_M:
            ev_cls = "near_zone"
            h_factor = 0.4
            in_z = True
        else:
            ev_cls = None
            h_factor = 0.0
            in_z = False

        r_px = min(max(int(rows_arr[idx]), 0), height - 1)
        c_px = min(max(int(cols_arr[idx]), 0), width - 1)

        raw_t = float(t_impact_arr[r_px, c_px])
        if raw_t < 0.0:
            nr = int(nearest_hazard_idx[0, r_px, c_px])
            nc = int(nearest_hazard_idx[1, r_px, c_px])
            raw_t = float(t_impact_arr[nr, nc])

        raw_evac_m = max(0.0, float(evac_dist_arr[r_px, c_px]))
        raw_t_evac = raw_evac_m / p.walking_speed_mps / 60.0

        person_static[p.person_id] = PersonStatic(
            person_id=p.person_id,
            in_zone=in_z,
            hazard_evidence=ev_cls,
            hazard_factor=h_factor,
            t_impact_min=round(raw_t, 1),
            t_evacuate_min=round(raw_t_evac, 1),
            node_id=nid,
            snap_m=round(snap_m, 1),
            utm_x=ux,
            utm_y=uy,
        )

    # Snap responders to nearest road nodes once.
    r_pts_wgs84 = shapely.points([r.lon for r in responders_initial], [r.lat for r in responders_initial])
    r_pts_utm = gpd.GeoSeries(r_pts_wgs84, crs=WGS84_CRS).to_crs(METRIC_CRS).to_numpy()
    r_xs = [float(pt.x) for pt in r_pts_utm]
    r_ys = [float(pt.y) for pt in r_pts_utm]
    r_nodes_arr = np.asarray(ox.distance.nearest_nodes(G_proj, r_xs, r_ys), dtype=np.int64)

    responder_static: dict[str, ResponderStatic] = {}
    for idx, r in enumerate(responders_initial):
        nid = int(r_nodes_arr[idx])
        ux, uy = r_xs[idx], r_ys[idx]
        snap_m = math.hypot(float(G_proj.nodes[nid]["x"]) - ux, float(G_proj.nodes[nid]["y"]) - uy)
        responder_static[r.unit_id] = ResponderStatic(
            unit_id=r.unit_id,
            node_id=nid,
            snap_m=round(snap_m, 1),
            utm_x=ux,
            utm_y=uy,
        )

    # Snap facilities to nearest road nodes once.
    try:
        fac_feats = facilities_geojson["features"]
        f_lons = [float(f["geometry"]["coordinates"][0]) for f in fac_feats]
        f_lats = [float(f["geometry"]["coordinates"][1]) for f in fac_feats]
        f_pts_utm = (
            gpd.GeoSeries(shapely.points(f_lons, f_lats), crs=WGS84_CRS)
            .to_crs(METRIC_CRS)
            .to_numpy()
        )
        f_xs = [float(pt.x) for pt in f_pts_utm]
        f_ys = [float(pt.y) for pt in f_pts_utm]
        f_nodes_arr = np.asarray(ox.distance.nearest_nodes(G_proj, f_xs, f_ys), dtype=np.int64)

        fac_list: list[FacilityStatic] = []
        for idx, feat in enumerate(fac_feats):
            props = feat["properties"]
            nid = int(f_nodes_arr[idx])
            ux, uy = f_xs[idx], f_ys[idx]
            snap_m = math.hypot(
                float(G_proj.nodes[nid]["x"]) - ux, float(G_proj.nodes[nid]["y"]) - uy
            )
            ftype = props["type"]
            if ftype not in ("hospital", "clinic", "school"):
                raise ValueError(f"Unsupported facility type '{ftype}'")
            fac_list.append(
                FacilityStatic(
                    facility_id=str(props["facility_id"]),
                    name=str(props["name"]),
                    type=ftype,
                    node_id=nid,
                    snap_m=round(snap_m, 1),
                )
            )
        facilities = tuple(fac_list)
    except Exception as exc:
        raise RuntimeError(f"Invalid facility feature in 'facilities.geojson': {exc}") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return SectorData(
        sector=sector,
        hazard_geojson=hazard_geojson,
        blocked_roads_geojson=blocked_roads_geojson,
        facilities_geojson=facilities_geojson,
        metrics_base=metrics_base,
        people=people,
        person_by_id=person_by_id,
        person_static=person_static,
        responders_initial=responders_initial,
        responder_static=responder_static,
        facilities=facilities,
        graph=G,
        safe_graph=G_safe,
        blocked_edges=blocked_edges,
        grid_transform=t_transform,
        t_impact_arr=t_impact_arr,
        s1_before_db=s1_before_db,
        s1_after_db=s1_after_db,
        urban_mask=urban_mask,
        dem_m=dem_m,
        spill_level_m=spill_level_m,
        reference_flood_mask=reference_flood_mask,
        both_union_wgs84=both_union,
        radar_union_wgs84=radar_union,
        terrain_union_wgs84=terrain_union,
        all_hazard_wgs84=all_hazard_wgs84,
        alerts=alerts,
        alert_by_id=alert_by_id,
        startup_load_ms=elapsed_ms,
    )
