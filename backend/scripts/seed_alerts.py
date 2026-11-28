"""Deterministic alert generator for Phase 4b AI Agent verification inbox.

Reads the precomputed files in `backend/data/kherson/` (plus cached residential
building centroids if present, falling back to `urban_mask.tif`) and selects 6
simulated incoming alerts (`A-01` .. `A-06`) by explicit spatial rules covering
every verification verdict (`CORROBORATED`, `UNCONFIRMED`, `CONTRADICTED`,
`OUT_OF_SCOPE`) plus a duplicate report pair (`A-02` + `A-03`).

Usage:
    uv run python backend/scripts/seed_alerts.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import rasterio
import rasterio.features as rf
import rasterio.transform as rt
import shapely
from shapely.geometry import Point, shape

PROJECT_ROOT = Path(__file__).resolve().parents[2]
KHERSON_DIR = PROJECT_ROOT / "backend" / "data" / "kherson"
RAW_BLDG_PATH = PROJECT_ROOT / "backend" / "data" / "raw" / "kherson" / "osm_buildings.gpkg"

WGS84_CRS = "EPSG:4326"
METRIC_CRS = "EPSG:32636"
WATER_THRESHOLD_DB = -18.0


def _circle_Stats(
    lon: float,
    lat: float,
    radius_m: float,
    transform: rasterio.Affine,
    s1_before_db: np.ndarray,
    s1_after_db: np.ndarray,
    urban_mask: np.ndarray,
    ref_mask: np.ndarray,
) -> dict[str, float]:
    pt_utm = gpd.GeoSeries([Point(lon, lat)], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]
    circle_wgs = gpd.GeoSeries([pt_utm.buffer(radius_m)], crs=METRIC_CRS).to_crs(WGS84_CRS).iloc[0]
    h, w = urban_mask.shape
    mask = rf.rasterize(
        [(circle_wgs, 1)],
        out_shape=(h, w),
        transform=transform,
        all_touched=True,
        fill=0,
        dtype="uint8",
    ).astype(bool)
    valid = mask & np.isfinite(s1_before_db) & np.isfinite(s1_after_db)
    n_px = int(np.count_nonzero(valid))
    if n_px == 0:
        return {
            "new_water_share": 0.0,
            "radar_blind_share": 0.0,
            "after_median_db": 0.0,
            "ref_overlap": 0.0,
        }
    new_w = (s1_after_db[valid] < WATER_THRESHOLD_DB) & (
        s1_before_db[valid] >= WATER_THRESHOLD_DB
    )
    return {
        "new_water_share": float(np.mean(new_w)),
        "radar_blind_share": float(np.mean(urban_mask[mask] == 1)),
        "after_median_db": float(np.median(s1_after_db[valid])),
        "ref_overlap": float(np.mean(ref_mask[mask])),
    }


def main() -> None:
    sector = json.loads((KHERSON_DIR / "sector.json").read_text(encoding="utf-8"))
    peak_level_m = float(sector["event"]["peak_level_m"])

    hazard_fc = json.loads((KHERSON_DIR / "hazard.geojson").read_text(encoding="utf-8"))
    people = json.loads((KHERSON_DIR / "registered_people.json").read_text(encoding="utf-8"))
    ref_path = KHERSON_DIR / "reference_flood.geojson"
    ref_fc = json.loads(ref_path.read_text(encoding="utf-8")) if ref_path.exists() else None

    with rasterio.open(KHERSON_DIR / "s1_vv_db.tif") as src:
        tr = src.transform
        height, width = src.height, src.width
        b1_raw = src.read(1)
        b2_raw = src.read(2)
        s1_before = np.where(b1_raw == -32768, np.nan, b1_raw.astype(np.float32) / 100.0)
        s1_after = np.where(b2_raw == -32768, np.nan, b2_raw.astype(np.float32) / 100.0)

    with rasterio.open(KHERSON_DIR / "urban_mask.tif") as src:
        urban_mask = src.read(1)

    with rasterio.open(KHERSON_DIR / "t_impact.tif") as src:
        t_impact = src.read(1)

    with rasterio.open(KHERSON_DIR / "evac_dist_m.tif") as src:
        evac_dist = src.read(1)

    with rasterio.open(KHERSON_DIR / "dem_spill.tif") as src:
        spill_raw = src.read(2)
        spill_m = np.where(spill_raw == -32768, np.nan, spill_raw.astype(np.float32) / 100.0)

    right_bank_mask = evac_dist >= 0.0

    ref_mask = np.zeros((height, width), dtype=bool)
    if ref_fc and ref_fc.get("features"):
        ref_shapes = [(shape(f["geometry"]), 1) for f in ref_fc["features"]]
        ref_mask = rf.rasterize(
            ref_shapes,
            out_shape=(height, width),
            transform=tr,
            fill=0,
            dtype="uint8",
        ).astype(bool)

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
    all_hazard_wgs = shapely.unary_union([radar_both_union, terrain_union])
    all_hazard_utm = gpd.GeoSeries([all_hazard_wgs], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]

    people_pts_utm = (
        gpd.GeoSeries([Point(p["lon"], p["lat"]) for p in people], crs=WGS84_CRS)
        .to_crs(METRIC_CRS)
        .to_numpy()
    )
    p001_utm = people_pts_utm[0]
    p046_idx = next(i for i, p in enumerate(people) if p["person_id"] == "P-046")
    p046_utm = people_pts_utm[p046_idx]

    # Precompute pixel centre coordinates on a stride-2 grid for fast deterministic candidate search
    rows_grid, cols_grid = np.meshgrid(
        np.arange(10, height - 10, 2), np.arange(10, width - 10, 2), indexing="ij"
    )
    rr_flat = rows_grid.ravel()
    cc_flat = cols_grid.ravel()
    xs_wgs, ys_wgs = rt.xy(tr, rr_flat, cc_flat, offset="center")
    lons_flat = np.asarray(xs_wgs, dtype=np.float64)
    lats_flat = np.asarray(ys_wgs, dtype=np.float64)
    pts_wgs_flat = shapely.points(lons_flat, lats_flat)
    pts_utm_flat = gpd.GeoSeries(pts_wgs_flat, crs=WGS84_CRS).to_crs(METRIC_CRS).to_numpy()

    rb_flat = right_bank_mask[rr_flat, cc_flat]
    in_h_flat = shapely.contains(all_hazard_wgs, pts_wgs_flat)
    dist_h_flat = shapely.distance(all_hazard_utm, pts_utm_flat)

    # --- A-01: official, flood, near the river on the city bank, inside the hazard -> CORROBORATED ---
    in_rb_radar = rb_flat & shapely.contains(radar_both_union, pts_wgs_flat) & (
        t_impact[rr_flat, cc_flat] == 0.0
    )
    a01_cand_idxs = np.where(in_rb_radar)[0]
    # Prefer riverfront east of Ostriv (> 800 m from P-001) with strong radar new_water_share
    a01_chosen: tuple[float, float] | None = None
    for idx in a01_cand_idxs:
        if float(pts_utm_flat[idx].distance(p001_utm)) < 1200.0:
            continue
        lon_c, lat_c = round(float(lons_flat[idx]), 6), round(float(lats_flat[idx]), 6)
        st = _circle_Stats(
            lon_c, lat_c, 200.0, tr, s1_before, s1_after, urban_mask, ref_mask
        )
        if st["new_water_share"] >= 0.25:
            a01_chosen = (lat_c, lon_c)
            break
    if a01_chosen is None:
        raise RuntimeError("Could not place A-01 by rule")

    # --- A-02: citizen_app, flood, residential building in Ostriv/Korabel with t_impact == 0,
    #           inside terrain evidence -> CORROBORATED ---
    a02_chosen: tuple[float, float] | None = None
    if RAW_BLDG_PATH.exists():
        bldgs = gpd.read_file(RAW_BLDG_PATH)
        res = bldgs[bldgs["is_residential"]].copy()
        res_utm = res.to_crs(METRIC_CRS).geometry.centroid
        res_wgs = gpd.GeoSeries(res_utm, crs=METRIC_CRS).to_crs(WGS84_CRS)
        b_lons = res_wgs.x.to_numpy()
        b_lats = res_wgs.y.to_numpy()
        b_rr, b_cc = rt.rowcol(tr, b_lons, b_lats)
        b_rr = np.clip(b_rr, 0, height - 1)
        b_cc = np.clip(b_cc, 0, width - 1)
        b_in_ter = shapely.contains(terrain_union, res_wgs.to_numpy())
        b_cond = (
            (b_lons < 32.595)
            & (b_lats < 46.620)
            & right_bank_mask[b_rr, b_cc]
            & (t_impact[b_rr, b_cc] == 0.0)
            & b_in_ter
        )
        b_dists = res_utm.distance(p001_utm).to_numpy()
        b_idxs = np.where(b_cond)[0]
        b_idxs = b_idxs[np.argsort(b_dists[b_idxs])]
        if len(b_idxs) > 0:
            pick = int(b_idxs[0])
            a02_chosen = (round(float(b_lats[pick]), 6), round(float(b_lons[pick]), 6))
    if a02_chosen is None:
        # Pure Kherson-output fallback using urban_mask == 1 in Ostriv/Korabel
        ostriv_cond = (
            rb_flat
            & (lons_flat < 32.595)
            & (lats_flat < 46.620)
            & (urban_mask[rr_flat, cc_flat] == 1)
            & (t_impact[rr_flat, cc_flat] == 0.0)
            & shapely.contains(terrain_union, pts_wgs_flat)
        )
        o_idxs = np.where(ostriv_cond)[0]
        o_dists = np.array([float(pts_utm_flat[i].distance(p001_utm)) for i in o_idxs])
        pick_o = int(o_idxs[int(np.argmin(o_dists))])
        a02_chosen = (round(float(lats_flat[pick_o]), 6), round(float(lons_flat[pick_o]), 6))

    a02_utm = gpd.GeoSeries([Point(a02_chosen[1], a02_chosen[0])], crs=WGS84_CRS).to_crs(
        METRIC_CRS
    ).iloc[0]
    a01_utm = gpd.GeoSeries([Point(a01_chosen[1], a01_chosen[0])], crs=WGS84_CRS).to_crs(
        METRIC_CRS
    ).iloc[0]

    # --- A-03: social_media, flood, within 150 m of A-02 (duplicate report) -> CORROBORATED ---
    dup_cond = (
        rb_flat
        & (t_impact[rr_flat, cc_flat] == 0.0)
        & shapely.contains(terrain_union, pts_wgs_flat)
    )
    a03_chosen: tuple[float, float] | None = None
    best_p046_dist = math.inf
    for idx in np.where(dup_cond)[0]:
        d_a02 = float(pts_utm_flat[idx].distance(a02_utm))
        if 75.0 <= d_a02 <= 140.0:
            d_p046 = float(pts_utm_flat[idx].distance(p046_utm))
            if d_p046 < best_p046_dist:
                best_p046_dist = d_p046
                a03_chosen = (round(float(lats_flat[idx]), 6), round(float(lons_flat[idx]), 6))
    if a03_chosen is None:
        raise RuntimeError("Could not place A-03 within 150 m of A-02")
    a03_utm = gpd.GeoSeries([Point(a03_chosen[1], a03_chosen[0])], crs=WGS84_CRS).to_crs(
        METRIC_CRS
    ).iloc[0]

    # --- A-04: citizen_app, flood, built-up (urban_mask=1) on city bank, outside hazard & <=300 m -> UNCONFIRMED ---
    unconf_cond = (
        rb_flat
        & (~in_h_flat)
        & (t_impact[rr_flat, cc_flat] < 0.0)
        & (urban_mask[rr_flat, cc_flat] == 1)
        & (dist_h_flat >= 80.0)
        & (dist_h_flat <= 260.0)
    )
    a04_chosen: tuple[float, float] | None = None
    for idx in np.where(unconf_cond)[0]:
        pt_u = pts_utm_flat[idx]
        if min(pt_u.distance(a01_utm), pt_u.distance(a02_utm), pt_u.distance(a03_utm)) <= 450.0:
            continue
        lon_c, lat_c = round(float(lons_flat[idx]), 6), round(float(lats_flat[idx]), 6)
        st = _circle_Stats(
            lon_c, lat_c, 150.0, tr, s1_before, s1_after, urban_mask, ref_mask
        )
        if (
            st["radar_blind_share"] >= 0.45
            and st["new_water_share"] < 0.05
            and st["ref_overlap"] == 0.0
        ):
            a04_chosen = (lat_c, lon_c)
            break
    if a04_chosen is None:
        raise RuntimeError("Could not place A-04 by rule")
    a04_utm = gpd.GeoSeries([Point(a04_chosen[1], a04_chosen[0])], crs=WGS84_CRS).to_crs(
        METRIC_CRS
    ).iloc[0]

    # --- A-05: social_media, flood, open (urban_mask=0) outside hazard, e > peak_level_m, dry radar -> CONTRADICTED ---
    contra_cond = (
        rb_flat
        & (~in_h_flat)
        & (t_impact[rr_flat, cc_flat] < 0.0)
        & (urban_mask[rr_flat, cc_flat] == 0)
        & (spill_m[rr_flat, cc_flat] > peak_level_m + 6.0)
        & (dist_h_flat > 600.0)
    )
    a05_chosen: tuple[float, float] | None = None
    for idx in np.where(contra_cond)[0]:
        pt_u = pts_utm_flat[idx]
        if (
            min(
                pt_u.distance(a01_utm),
                pt_u.distance(a02_utm),
                pt_u.distance(a03_utm),
                pt_u.distance(a04_utm),
            )
            <= 500.0
        ):
            continue
        lon_c, lat_c = round(float(lons_flat[idx]), 6), round(float(lats_flat[idx]), 6)
        st = _circle_Stats(
            lon_c, lat_c, 150.0, tr, s1_before, s1_after, urban_mask, ref_mask
        )
        if (
            st["radar_blind_share"] < 0.10
            and st["new_water_share"] == 0.0
            and st["after_median_db"] >= -16.0
            and st["ref_overlap"] == 0.0
        ):
            a05_chosen = (lat_c, lon_c)
            break
    if a05_chosen is None:
        raise RuntimeError("Could not place A-05 by rule")
    a05_utm = gpd.GeoSeries([Point(a05_chosen[1], a05_chosen[0])], crs=WGS84_CRS).to_crs(
        METRIC_CRS
    ).iloc[0]

    # --- A-06: citizen_app, fire, any city-bank point -> OUT_OF_SCOPE ---
    fire_cond = rb_flat & (~in_h_flat) & (dist_h_flat > 800.0) & (urban_mask[rr_flat, cc_flat] == 1)
    a06_chosen: tuple[float, float] | None = None
    for idx in np.where(fire_cond)[0]:
        pt_u = pts_utm_flat[idx]
        if (
            min(
                pt_u.distance(a01_utm),
                pt_u.distance(a02_utm),
                pt_u.distance(a03_utm),
                pt_u.distance(a04_utm),
                pt_u.distance(a05_utm),
            )
            > 600.0
        ):
            a06_chosen = (round(float(lats_flat[idx]), 6), round(float(lons_flat[idx]), 6))
            break
    if a06_chosen is None:
        raise RuntimeError("Could not place A-06 by rule")

    alerts: list[dict[str, Any]] = [
        {
            "alert_id": "A-01",
            "source_type": "official",
            "hazard_type": "flood",
            "text": "Regional civil protection duty desk: Dnipro quay overtopped along low-lying city-bank riverfront; water advancing inland.",
            "lat": a01_chosen[0],
            "lon": a01_chosen[1],
            "radius_m": 200,
            "received_min_before_now": 26,
            "synthetic": True,
            "expected_verdict": "CORROBORATED",
            "placement_rule": "City-bank pixel inside radar/both flood polygon with t_impact == 0 and new_water_share >= 0.25 within 200 m",
        },
        {
            "alert_id": "A-02",
            "source_type": "citizen_app",
            "hazard_type": "flood",
            "text": "Water is coming into the houses on our street in Ostriv/Korabel, my elderly neighbour uses a wheelchair and cannot evacuate alone.",
            "lat": a02_chosen[0],
            "lon": a02_chosen[1],
            "radius_m": 320,
            "received_min_before_now": 12,
            "synthetic": True,
            "expected_verdict": "CORROBORATED",
            "placement_rule": "Residential building in Ostriv/Korabel on city bank with t_impact == 0 inside terrain flood polygon nearest to P-001 cluster",
        },
        {
            "alert_id": "A-03",
            "source_type": "social_media",
            "hazard_type": "flood",
            "text": "Street video from southwest Korabel block showing rising floodwater across residential courtyard and access lane.",
            "lat": a03_chosen[0],
            "lon": a03_chosen[1],
            "radius_m": 320,
            "received_min_before_now": 9,
            "synthetic": True,
            "expected_verdict": "CORROBORATED",
            "placement_rule": "Flooded terrain-evidence city-bank point 75..140 m from A-02 (duplicate report in same neighbourhood)",
        },
        {
            "alert_id": "A-04",
            "source_type": "citizen_app",
            "hazard_type": "flood",
            "text": "Caller two streets uphill from the shoreline reports dampness near courtyard drain; unclear whether floodwater has reached this block.",
            "lat": a04_chosen[0],
            "lon": a04_chosen[1],
            "radius_m": 150,
            "received_min_before_now": 16,
            "synthetic": True,
            "expected_verdict": "UNCONFIRMED",
            "placement_rule": "Built-up city-bank point (urban_mask == 1, radar_blind_share >= 0.45) outside hazard polygon but 80..260 m from flood boundary",
        },
        {
            "alert_id": "A-05",
            "source_type": "social_media",
            "hazard_type": "flood",
            "text": "Viral post claiming open upland road junction in northern Kherson is submerged under deep river water.",
            "lat": a05_chosen[0],
            "lon": a05_chosen[1],
            "radius_m": 150,
            "received_min_before_now": 6,
            "synthetic": True,
            "expected_verdict": "CONTRADICTED",
            "placement_rule": "Open city-bank point (urban_mask == 0, radar_blind_share < 0.10) outside hazard where spill_level_m > peak_level_m + 6 m and Sentinel-1 after VV >= -16 dB",
        },
        {
            "alert_id": "A-06",
            "source_type": "citizen_app",
            "hazard_type": "fire",
            "text": "Smoke plume spotted over industrial yard in northern Kherson; possible transformer fire.",
            "lat": a06_chosen[0],
            "lon": a06_chosen[1],
            "radius_m": 200,
            "received_min_before_now": 4,
            "synthetic": True,
            "expected_verdict": "OUT_OF_SCOPE",
            "placement_rule": "City-bank industrial/built-up point > 800 m outside flood hazard reported as fire",
        },
    ]

    out_path = KHERSON_DIR / "alerts.json"
    out_path.write_text(json.dumps(alerts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[seed_alerts] Wrote {len(alerts)} alerts to {out_path}")
    for a in alerts:
        print(
            f"  {a['alert_id']} ({a['source_type']}, {a['hazard_type']}): "
            f"({a['lat']}, {a['lon']}) r={a['radius_m']}m -> expected {a['expected_verdict']}"
        )


if __name__ == "__main__":
    main()
