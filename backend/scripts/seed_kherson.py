"""Offline seed pipeline for the Kherson Kakhovka dam breach demo sector.

Generates all precomputed static rasters, GeoJSON layers, road network,
synthetic resident/responder registries, and validation metrics in
`backend/data/kherson/`. Caches raw downloads in `backend/data/raw/kherson/`
so subsequent runs require zero network calls.

Usage (from project root):
    uv run python backend/scripts/seed_kherson.py [--refresh] [--scenario-now ISO8601]
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# Prevent GDAL from writing *.aux.xml sidecar files next to PNG outputs.
os.environ["GDAL_PAM_ENABLED"] = "NO"

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import rasterio
import rasterio.features as rf
import rasterio.transform as rt
import rasterio.warp as rw
import rasterio.windows as rwin
import shapely
import shapely.ops
from dotenv import dotenv_values
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.errors import NotGeoreferencedWarning
from rasterio.io import MemoryFile
from scipy import ndimage
from shapely.geometry import (
    LineString,
    MultiLineString,
    MultiPolygon,
    Point,
    Polygon,
    box,
    mapping,
    shape,
)

warnings.filterwarnings("ignore", category=NotGeoreferencedWarning)

# ---------------------------------------------------------------------------
# Constants (fixed inputs per docs/1_mvp_specification.md & Phase 1 guide)
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "backend" / "data" / "raw" / "kherson"
OUT_DIR = PROJECT_ROOT / "backend" / "data" / "kherson"
UNOSAT_SHP = (
    PROJECT_ROOT
    / "backend"
    / "data"
    / "raw"
    / "unosat"
    / "FL20230606UKR_SHP"
    / "ICEYE_20230607_FloodExtent_KhersonskaOblast_UKR.shp"
)

SECTOR_ID = "kherson"
SECTOR_NAME = "Kakhovka Dam Breach \u2192 Kherson, 6 Jun 2023"
BBOX: tuple[float, float, float, float] = (32.55, 46.58, 32.70, 46.68)  # west, south, east, north
WIDTH = 1150
HEIGHT = 1110
GRID_TRANSFORM = rt.from_bounds(*BBOX, WIDTH, HEIGHT)
WGS84_CRS = "EPSG:4326"
METRIC_CRS = "EPSG:32636"  # UTM zone 36N

S1_BEFORE_TARGET = "2023-05-28T15:36:57Z"
S1_AFTER_TARGET = "2023-06-09T15:36:57Z"
SCENE_WINDOW_MIN = 45
WATER_THRESHOLD_DB = -18.0
PINNED_RAW_BASELINE_TOTAL_KM2 = 18.2
PINNED_RAW_BASELINE_CITY_KM2 = 2.4

EVENT_DATE = "2023-06-06"
BREACH_TIME = "2023-06-06T02:54:00+03:00"
RISE_START = "2023-06-06T04:00:00+03:00"
PEAK_TIME = "2023-06-08T03:00:00+03:00"
HOURS_TO_PEAK = 47
GAUGE_RISE_M = 5.37  # Kherson gauge rise: 5.68 m - 0.31 m

SCENARIO_SEARCH_START = "2023-06-06T08:00:00+03:00"
SCENARIO_SEARCH_END = "2023-06-07T09:00:00+03:00"

SOURCES = [
    "NORSAR seismic detection (breach time)",
    "ResearchGate 373313347 / Truth Hounds (Kherson gauge 0.31 m \u2192 5.68 m)",
    "UN OCHA Flash Update #6, 14 Jun 2023 (5.6 m peak on 8 June)",
]
REFERENCE_NAME = "UNOSAT FL20230606UKR (ICEYE, 7 Jun 2023)"

PERMANENT_WATER_MIN_HA = 5.0
BLOB_MIN_HA = 0.5
SIMPLIFY_DEG = 0.0001
FACILITY_HAZARD_BUFFER_M = 100.0
RESPONDER_HAZARD_BUFFER_M = 50.0
NEAR_ZONE_M = 300.0

HERO_SPEED_MPS = 0.45
HERO_T_IMPACT_MIN = 10.0
HERO_T_IMPACT_MAX = 60.0
HERO_SILENT_MIN = 22
HERO_MAX_SNAP_M = 100.0  # hero's building centroid -> nearest drive-graph node (route must end near her pin)

RNG_SEED = 42

CDSE_TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
)
CDSE_PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
CDSE_CATALOG_URL = "https://sh.dataspace.copernicus.eu/api/v1/catalog/1.0.0/search"
AWS_GLO30_COG_URL = (
    "https://copernicus-dem-30m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_10_N46_00_E032_00_DEM/"
    "Copernicus_DSM_COG_10_N46_00_E032_00_DEM.tif"
)
DEM_SOURCE_GLO30 = "GLO-30 (AWS Open Data mirror)"
DEM_SOURCE_GLO90_FALLBACK = "GLO-90 (CDSE fallback)"

OVERPASS_ENDPOINTS = [
    "https://lz4.overpass-api.de/api",
    "https://overpass.kumi.systems/api",
    "https://overpass-api.de/api",
]

EVALSCRIPT_VV_DB = """//VERSION=3
function setup(){return {input:["VV","dataMask"],output:{bands:1,sampleType:"FLOAT32"}};}
function evaluatePixel(s){return [s.dataMask ? 10*Math.log10(Math.max(s.VV,1e-6)) : NaN];}"""

EVALSCRIPT_DEM = """//VERSION=3
function setup(){return {input:["DEM"],output:{bands:1,sampleType:"FLOAT32"}};}
function evaluatePixel(s){return [s.DEM];}"""

NON_RESIDENTIAL_BUILDINGS = {
    "industrial",
    "commercial",
    "retail",
    "warehouse",
    "church",
    "cathedral",
    "chapel",
    "mosque",
    "synagogue",
    "school",
    "university",
    "kindergarten",
    "hospital",
    "garage",
    "garages",
    "shed",
    "roof",
    "hut",
    "service",
    "transformer_tower",
    "construction",
    "ruins",
}

UKR_FIRST_NAMES = [
    "Mykola",
    "Tetiana",
    "Oleksandr",
    "Nataliia",
    "Serhii",
    "Iryna",
    "Volodymyr",
    "Svitlana",
    "Andrii",
    "Oksana",
    "Vasyl",
    "Liudmyla",
    "Yurii",
    "Halyna",
    "Dmytro",
    "Valentyna",
    "Viktor",
    "Nadiia",
    "Petro",
    "Kateryna",
    "Bohdan",
    "Larysa",
    "Taras",
    "Mariia",
    "Ihor",
    "Hanna",
    "Maksym",
    "Yuliia",
    "Pavlo",
    "Vira",
]

UKR_SURNAMES = [
    "Shevchenko",
    "Bondarenko",
    "Tkachenko",
    "Kovalenko",
    "Boyko",
    "Kravchenko",
    "Oliinyk",
    "Shevchuk",
    "Polishchuk",
    "Bondar",
    "Tkachuk",
    "Moroz",
    "Marchenko",
    "Lysenko",
    "Rudenko",
    "Savchenko",
    "Petrenko",
    "Klymenko",
    "Pavlenko",
    "Melnyk",
    "Kuzmenko",
    "Ponomarenko",
    "Vasylenko",
    "Levchenko",
    "Kharchenko",
]

STRUCT4 = ndimage.generate_binary_structure(2, 1)
STRUCT3X3 = np.ones((3, 3), dtype=bool)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clean_aux_xml(directory: Path) -> None:
    for p in directory.glob("*.aux.xml"):
        p.unlink(missing_ok=True)


def _round_coords(coords: Any, precision: int = 6) -> Any:
    if isinstance(coords, (int, float)):
        return round(float(coords), precision)
    if isinstance(coords, (list, tuple)):
        return [_round_coords(c, precision) for c in coords]
    return coords


def _extract_polygons(geom: shapely.Geometry) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return [p for p in geom.geoms if not p.is_empty]
    if hasattr(geom, "geoms"):
        out: list[Polygon] = []
        for g in geom.geoms:
            out.extend(_extract_polygons(g))
        return out
    return []


def _geom_to_geojson_dict(geom: shapely.Geometry, precision: int = 6) -> dict[str, Any]:
    raw = mapping(geom)
    rounded = {"type": raw["type"], "coordinates": _round_coords(raw["coordinates"], precision)}
    chk = shape(rounded)
    if not chk.is_valid:
        fixed = shapely.make_valid(chk)
        parts = _extract_polygons(fixed) if raw["type"] in ("Polygon", "MultiPolygon") else [fixed]
        merged = shapely.unary_union(parts)
        raw2 = mapping(merged)
        rounded = {"type": raw2["type"], "coordinates": _round_coords(raw2["coordinates"], precision)}
    return rounded


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_iso_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc)


def _format_iso_utc(ts: str) -> str:
    dt = _parse_iso_utc(ts)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _time_window(center_iso: str, minutes: int) -> tuple[str, str]:
    dt = _parse_iso_utc(center_iso)
    delta = timedelta(minutes=minutes)
    return (
        (dt - delta).strftime("%Y-%m-%dT%H:%M:%SZ"),
        (dt + delta).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def _get_cdse_token() -> str:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        raise RuntimeError(f"Missing {env_path}; needed for uncached CDSE downloads.")
    cfg = dotenv_values(env_path)
    client_id = (cfg.get("client_id") or "").strip()
    client_secret = (cfg.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise RuntimeError("Missing client_id or client_secret in .env")

    body = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        }
    ).encode("utf-8")
    req = urllib.request.Request(CDSE_TOKEN_URL, data=body)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"CDSE OAuth failed with HTTP {exc.code}") from exc
    return str(payload["access_token"])


def _cdse_post_json(url: str, token: str, payload: dict[str, Any], timeout: int = 120) -> bytes:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"CDSE request to {url} failed (HTTP {exc.code}): {detail}") from exc


def _overpass_call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    last_exc: Exception | None = None
    for idx, endpoint in enumerate(list(OVERPASS_ENDPOINTS)):
        ox.settings.overpass_url = endpoint
        ox.settings.requests_timeout = 45
        ox.settings.overpass_rate_limit = False
        try:
            res = fn(*args, **kwargs)
            if idx != 0:
                OVERPASS_ENDPOINTS.insert(0, OVERPASS_ENDPOINTS.pop(idx))
            return res
        except Exception as exc:
            last_exc = exc
            print(f"[Step 2] Overpass endpoint {endpoint} failed ({exc}); trying next mirror...")
    assert last_exc is not None
    raise last_exc


def _filter_min_size(mask: np.ndarray, min_pixels: int) -> np.ndarray:
    labels, n_labels = ndimage.label(mask, structure=STRUCT4)
    if n_labels == 0:
        return np.zeros_like(mask, dtype=bool)
    counts = np.bincount(labels.ravel())
    keep = counts >= min_pixels
    keep[0] = False
    return keep[labels]


def _fill_small_interior_holes(
    hazard: np.ndarray, perm_water: np.ndarray, max_hole_pixels: int
) -> np.ndarray:
    inv = ~hazard
    labels, n_labels = ndimage.label(inv, structure=STRUCT4)
    if n_labels == 0:
        return hazard.copy()
    border_labels = set(np.unique(labels[0, :]))
    border_labels.update(np.unique(labels[-1, :]))
    border_labels.update(np.unique(labels[:, 0]))
    border_labels.update(np.unique(labels[:, -1]))
    border_labels.discard(0)

    perm_labels = set(np.unique(labels[perm_water]))
    perm_labels.discard(0)

    counts = np.bincount(labels.ravel())
    fill_label = np.zeros(n_labels + 1, dtype=bool)
    for lbl in range(1, n_labels + 1):
        if lbl in border_labels or lbl in perm_labels:
            continue
        if 0 < counts[lbl] < max_hole_pixels:
            fill_label[lbl] = True
    return (hazard | fill_label[labels]) & (~perm_water)


def _polygonize_mask(mask: np.ndarray) -> shapely.Geometry:
    polys: list[Polygon] = []
    for geom_dict, val in rf.shapes(
        mask.astype(np.uint8), mask=mask, connectivity=4, transform=GRID_TRANSFORM
    ):
        if int(val) == 1:
            g = shape(geom_dict)
            if not g.is_valid:
                g = shapely.make_valid(g)
            polys.extend(_extract_polygons(g))
    if not polys:
        return Polygon()
    return shapely.unary_union(polys)


# ---------------------------------------------------------------------------
# Step 1: Fetch rasters & confirm scene datetimes
# ---------------------------------------------------------------------------


def step1_fetch_rasters(
    refresh: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, str, str, str]:
    before_tif = RAW_DIR / "s1_before_vv_db.tif"
    after_tif = RAW_DIR / "s1_after_vv_db.tif"
    dem_native_tif = RAW_DIR / "dem_glo30_native.tif"
    dem_fallback_tif = RAW_DIR / "dem_glo90_fallback.tif"
    dem_meta_json = RAW_DIR / "dem_meta.json"
    catalog_json = RAW_DIR / "catalog.json"

    need_s1 = refresh or not all(p.exists() for p in (before_tif, after_tif, catalog_json))
    has_dem_cache = (not refresh) and dem_meta_json.exists() and (
        dem_native_tif.exists() or dem_fallback_tif.exists()
    )

    token: str | None = None

    def ensure_token() -> str:
        nonlocal token
        if token is None:
            token = _get_cdse_token()
        return token

    def fetch_cdse_geotiff(data_item: dict[str, Any], evalscript: str, out_path: Path) -> None:
        payload = {
            "input": {"bounds": {"bbox": list(BBOX)}, "data": [data_item]},
            "output": {
                "width": WIDTH,
                "height": HEIGHT,
                "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}],
            },
            "evalscript": evalscript,
        }
        tiff_bytes = _cdse_post_json(CDSE_PROCESS_URL, ensure_token(), payload, timeout=120)
        with MemoryFile(tiff_bytes) as mem, mem.open() as src:
            arr = src.read(1).astype(np.float32)
            if (src.width, src.height) != (WIDTH, HEIGHT):
                raise RuntimeError(
                    f"Unexpected dimensions {(src.width, src.height)} != {(WIDTH, HEIGHT)}"
                )
            if not np.allclose(tuple(src.transform)[:6], tuple(GRID_TRANSFORM)[:6], atol=1e-9):
                raise RuntimeError(
                    f"Unexpected raster transform {src.transform} != {GRID_TRANSFORM}"
                )
        with rasterio.open(
            out_path,
            "w",
            driver="GTiff",
            width=WIDTH,
            height=HEIGHT,
            count=1,
            dtype="float32",
            crs=CRS.from_string(WGS84_CRS),
            transform=GRID_TRANSFORM,
            nodata=np.nan,
            compress="deflate",
        ) as dst:
            dst.write(arr, 1)

    if need_s1:
        tok = ensure_token()

        def confirm_scene(target_iso: str) -> tuple[str, dict[str, Any]]:
            frm, to = _time_window(target_iso, SCENE_WINDOW_MIN)
            cat_payload = {
                "collections": ["sentinel-1-grd"],
                "bbox": list(BBOX),
                "datetime": f"{frm}/{to}",
                "limit": 10,
            }
            raw_bytes = _cdse_post_json(CDSE_CATALOG_URL, tok, cat_payload, timeout=60)
            cat_data = json.loads(raw_bytes.decode("utf-8"))
            feats = cat_data.get("features") or []
            if not feats:
                raise RuntimeError(
                    f"CDSE Catalog returned 0 Sentinel-1 scenes in {frm}/{to} for {target_iso}"
                )
            target_dt = _parse_iso_utc(target_iso)
            best_feat = min(
                feats,
                key=lambda f: abs(
                    (_parse_iso_utc(f["properties"]["datetime"]) - target_dt).total_seconds()
                ),
            )
            confirmed = _format_iso_utc(best_feat["properties"]["datetime"])
            return confirmed, cat_data

        s1_before_confirmed, cat_before = confirm_scene(S1_BEFORE_TARGET)
        s1_after_confirmed, cat_after = confirm_scene(S1_AFTER_TARGET)
        _write_json(
            catalog_json,
            {
                "s1_before_confirmed": s1_before_confirmed,
                "s1_after_confirmed": s1_after_confirmed,
                "before_catalog": cat_before,
                "after_catalog": cat_after,
            },
        )

        def s1_data_item(target_iso: str) -> dict[str, Any]:
            frm, to = _time_window(target_iso, SCENE_WINDOW_MIN)
            return {
                "type": "sentinel-1-grd",
                "dataFilter": {
                    "timeRange": {"from": frm, "to": to},
                    "acquisitionMode": "IW",
                    "polarization": "DV",
                    "mosaickingOrder": "mostRecent",
                },
                "processing": {
                    "backCoeff": "SIGMA0_ELLIPSOID",
                    "orthorectify": True,
                },
            }

        fetch_cdse_geotiff(s1_data_item(s1_before_confirmed), EVALSCRIPT_VV_DB, before_tif)
        fetch_cdse_geotiff(s1_data_item(s1_after_confirmed), EVALSCRIPT_VV_DB, after_tif)

    if not has_dem_cache:
        try:
            with rasterio.open(f"/vsicurl/{AWS_GLO30_COG_URL}") as cog_src:
                raw_win = rwin.from_bounds(*BBOX, transform=cog_src.transform)
                col_off = max(0, int(math.floor(raw_win.col_off)) - 2)
                row_off = max(0, int(math.floor(raw_win.row_off)) - 2)
                col_end = min(
                    cog_src.width, int(math.ceil(raw_win.col_off + raw_win.width)) + 2
                )
                row_end = min(
                    cog_src.height, int(math.ceil(raw_win.row_off + raw_win.height)) + 2
                )
                win = rwin.Window(col_off, row_off, col_end - col_off, row_end - row_off)
                win_arr = cog_src.read(1, window=win).astype(np.float32)
                win_transform = cog_src.window_transform(win)
                win_crs = cog_src.crs or CRS.from_string(WGS84_CRS)
            with rasterio.open(
                dem_native_tif,
                "w",
                driver="GTiff",
                width=int(win.width),
                height=int(win.height),
                count=1,
                dtype="float32",
                crs=win_crs,
                transform=win_transform,
                nodata=np.nan,
                compress="deflate",
            ) as dst:
                dst.write(win_arr, 1)
            dem_fallback_tif.unlink(missing_ok=True)
            _write_json(dem_meta_json, {"dem_source": DEM_SOURCE_GLO30})
        except Exception as exc:
            print(f"[Step 1] AWS GLO-30 mirror unreachable ({exc}); DEM source = GLO-90 (fallback)")
            dem_fallback_item = {
                "type": "dem",
                "dataFilter": {"demInstance": "COPERNICUS_90"},
                "processing": {"upsampling": "BILINEAR"},
            }
            fetch_cdse_geotiff(dem_fallback_item, EVALSCRIPT_DEM, dem_fallback_tif)
            dem_native_tif.unlink(missing_ok=True)
            _write_json(dem_meta_json, {"dem_source": DEM_SOURCE_GLO90_FALLBACK})

    cat_meta = json.loads(catalog_json.read_text(encoding="utf-8"))
    s1_before_confirmed = str(cat_meta["s1_before_confirmed"])
    s1_after_confirmed = str(cat_meta["s1_after_confirmed"])
    dem_source = str(json.loads(dem_meta_json.read_text(encoding="utf-8"))["dem_source"])

    def read_cached_s1_tif(path: Path) -> np.ndarray:
        with rasterio.open(path) as src:
            if (src.width, src.height) != (WIDTH, HEIGHT):
                raise RuntimeError(f"Cached {path.name} shape mismatch")
            if not np.allclose(tuple(src.transform)[:6], tuple(GRID_TRANSFORM)[:6], atol=1e-9):
                raise RuntimeError(f"Cached {path.name} transform mismatch")
            return src.read(1).astype(np.float32)

    before = read_cached_s1_tif(before_tif)
    after = read_cached_s1_tif(after_tif)

    if dem_source == DEM_SOURCE_GLO30 and dem_native_tif.exists():
        dem = np.full((HEIGHT, WIDTH), np.nan, dtype=np.float32)
        with rasterio.open(dem_native_tif) as src:
            src_arr = src.read(1).astype(np.float32)
            rw.reproject(
                source=src_arr,
                destination=dem,
                src_transform=src.transform,
                src_crs=src.crs or CRS.from_string(WGS84_CRS),
                src_nodata=np.nan,
                dst_transform=GRID_TRANSFORM,
                dst_crs=CRS.from_string(WGS84_CRS),
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
    else:
        dem = read_cached_s1_tif(dem_fallback_tif)

    valid_before = float(np.isfinite(before).mean())
    valid_after = float(np.isfinite(after).mean())
    if valid_before <= 0.9 or valid_after <= 0.9:
        raise RuntimeError(
            f"Sentinel-1 valid fraction too low: before={valid_before:.3f}, after={valid_after:.3f}"
        )
    dem_min = float(np.nanmin(dem))
    dem_med = float(np.nanmedian(dem))
    dem_max = float(np.nanmax(dem))
    dem_nans = int(np.isnan(dem).sum())
    if np.all(np.isnan(dem), axis=1).any():
        raise RuntimeError("DEM contains all-NaN row(s)")
    if not (-15.0 <= dem_min <= 15.0 and 20.0 <= dem_max <= 120.0):
        raise RuntimeError(f"Implausible DEM range: {dem_min:.2f}..{dem_max:.2f} m")

    def write_s1_png(arr: np.ndarray, out_png: Path) -> None:
        valid = np.isfinite(arr)
        grey = (
            np.clip((np.nan_to_num(arr, nan=-25.0) + 25.0) / 25.0 * 255.0, 0.0, 255.0)
            .round()
            .astype(np.uint8)
        )
        alpha = np.where(valid, 255, 0).astype(np.uint8)
        rgba = np.stack([grey, grey, grey, alpha], axis=0)
        with rasterio.open(
            out_png,
            "w",
            driver="PNG",
            width=WIDTH,
            height=HEIGHT,
            count=4,
            dtype="uint8",
        ) as dst:
            dst.write(rgba)

    write_s1_png(before, OUT_DIR / "s1_before.png")
    write_s1_png(after, OUT_DIR / "s1_after.png")
    _clean_aux_xml(OUT_DIR)

    fetched_any = need_s1 or (not has_dem_cache)
    print(
        f"[Step 1] Rasters ready ({'fetched' if fetched_any else 'cached'}): "
        f"before={s1_before_confirmed} (valid={valid_before:.3f}), "
        f"after={s1_after_confirmed} (valid={valid_after:.3f}), "
        f"DEM source={dem_source}, range={dem_min:.2f}..{dem_max:.2f} m "
        f"(median={dem_med:.2f} m, NaNs={dem_nans})"
    )
    return before, after, dem, s1_before_confirmed, s1_after_confirmed, dem_source


# ---------------------------------------------------------------------------
# Step 2: OSM inputs (cached)
# ---------------------------------------------------------------------------


def step2_fetch_osm(
    refresh: bool,
) -> tuple[nx.MultiDiGraph, nx.MultiDiGraph, gpd.GeoDataFrame, gpd.GeoDataFrame, gpd.GeoDataFrame]:
    ox.settings.use_cache = False

    graph_cache = RAW_DIR / "osm_drive.graphml"
    bldg_cache = RAW_DIR / "osm_buildings.gpkg"
    fac_cache = RAW_DIR / "osm_facilities.gpkg"
    dnipro_cache = RAW_DIR / "osm_dnipro.gpkg"

    if refresh or not graph_cache.exists():
        G_raw = _overpass_call(ox.graph_from_bbox, bbox=BBOX, network_type="drive")
        G = ox.truncate.largest_component(G_raw, strongly=True)
        ox.save_graphml(G, graph_cache)
    else:
        G = ox.load_graphml(graph_cache)

    if len(G.nodes) == 0 or len(G.edges) == 0:
        raise RuntimeError("OSM drive graph is empty")

    shutil.copyfile(graph_cache, OUT_DIR / "roads.graphml")
    G_proj = ox.project_graph(G, to_crs=METRIC_CRS)

    if refresh or not bldg_cache.exists():
        raw_b = _overpass_call(ox.features_from_bbox, bbox=BBOX, tags={"building": True})
        raw_b = raw_b[raw_b.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
        raw_b = raw_b.reset_index()
        raw_b["osm_id"] = raw_b["element"].astype(str) + "/" + raw_b["id"].astype(str)
        b_tag = raw_b["building"].fillna("yes").astype(str).str.strip().str.lower()
        raw_b["building"] = b_tag
        raw_b["is_residential"] = ~b_tag.isin(NON_RESIDENTIAL_BUILDINGS)
        buildings_gdf = gpd.GeoDataFrame(
            raw_b[["osm_id", "building", "is_residential", "geometry"]],
            crs=WGS84_CRS,
        ).sort_values("osm_id", ignore_index=True)
        buildings_gdf.to_file(bldg_cache, driver="GPKG")
    else:
        buildings_gdf = gpd.read_file(bldg_cache)
        buildings_gdf["is_residential"] = buildings_gdf["is_residential"].astype(bool)

    if refresh or not fac_cache.exists():
        raw_f = _overpass_call(
            ox.features_from_bbox, bbox=BBOX, tags={"amenity": ["hospital", "clinic", "school"]}
        ).reset_index()
        raw_f["osm_id"] = raw_f["element"].astype(str) + "/" + raw_f["id"].astype(str)
        raw_f["amenity"] = raw_f["amenity"].astype(str).str.strip().str.lower()
        raw_f = raw_f[raw_f["amenity"].isin(["hospital", "clinic", "school"])].copy()
        if "name" in raw_f.columns:
            raw_f["name"] = raw_f["name"].fillna("").astype(str).str.strip()
        else:
            raw_f["name"] = ""
        facilities_gdf = gpd.GeoDataFrame(
            raw_f[["osm_id", "amenity", "name", "geometry"]],
            crs=WGS84_CRS,
        ).sort_values("osm_id", ignore_index=True)
        facilities_gdf.to_file(fac_cache, driver="GPKG")
    else:
        facilities_gdf = gpd.read_file(fac_cache)
        facilities_gdf["name"] = facilities_gdf["name"].fillna("").astype(str)

    if refresh or not dnipro_cache.exists():
        raw_w = _overpass_call(
            ox.features_from_bbox, bbox=BBOX, tags={"waterway": "river"}
        ).reset_index()
        raw_w = raw_w[raw_w.geometry.geom_type.isin(["LineString", "MultiLineString"])].copy()
        raw_w["osm_id"] = raw_w["element"].astype(str) + "/" + raw_w["id"].astype(str)
        name_col = raw_w["name"].fillna("").astype(str) if "name" in raw_w.columns else None
        name_en_col = (
            raw_w["name:en"].fillna("").astype(str) if "name:en" in raw_w.columns else None
        )
        cond = np.zeros(len(raw_w), dtype=bool)
        if name_col is not None:
            cond |= name_col.str.contains("\u0414\u043d\u0456\u043f\u0440\u043e", na=False).to_numpy()
        if name_en_col is not None:
            cond |= (name_en_col == "Dnipro").to_numpy()
        raw_w = raw_w[cond].copy()
        raw_w["name_str"] = name_col.loc[raw_w.index] if name_col is not None else ""
        raw_w["name_en_str"] = name_en_col.loc[raw_w.index] if name_en_col is not None else ""
        dnipro_gdf = gpd.GeoDataFrame(
            raw_w[["osm_id", "name_str", "name_en_str", "geometry"]],
            crs=WGS84_CRS,
        ).sort_values("osm_id", ignore_index=True)
        if len(dnipro_gdf) == 0:
            raise RuntimeError("No OSM Dnipro river features found in bbox")
        dnipro_gdf.to_file(dnipro_cache, driver="GPKG")
    else:
        dnipro_gdf = gpd.read_file(dnipro_cache)

    if len(dnipro_gdf) == 0:
        raise RuntimeError("Cached OSM Dnipro river layer is empty")

    n_res = int(buildings_gdf["is_residential"].sum())
    print(
        f"[Step 2] OSM ready: drive_nodes={len(G.nodes)}, drive_edges={len(G.edges)}, "
        f"buildings={len(buildings_gdf)} (residential={n_res}), "
        f"amenities={len(facilities_gdf)}, dnipro_ways={len(dnipro_gdf)}"
    )
    return G, G_proj, buildings_gdf, facilities_gdf, dnipro_gdf


# ---------------------------------------------------------------------------
# Step 3: Right (city) bank polygon
# ---------------------------------------------------------------------------


def _extend_linestring_ends(line: LineString, ext_deg: float = 0.5) -> LineString:
    coords = list(line.coords)
    if len(coords) < 2:
        raise RuntimeError("Dnipro LineString has fewer than 2 coordinates")

    def unit_vec(p_from: tuple[float, float], p_to: tuple[float, float]) -> tuple[float, float]:
        dx = p_to[0] - p_from[0]
        dy = p_to[1] - p_from[1]
        norm = math.hypot(dx, dy)
        return (0.0, 0.0) if norm == 0.0 else (dx / norm, dy / norm)

    idx_start = 1
    while idx_start < len(coords) - 1 and coords[idx_start] == coords[0]:
        idx_start += 1
    ux0, uy0 = unit_vec(coords[idx_start], coords[0])
    new_start = (coords[0][0] + ux0 * ext_deg, coords[0][1] + uy0 * ext_deg)

    idx_end = len(coords) - 2
    while idx_end > 0 and coords[idx_end] == coords[-1]:
        idx_end -= 1
    ux1, uy1 = unit_vec(coords[idx_end], coords[-1])
    new_end = (coords[-1][0] + ux1 * ext_deg, coords[-1][1] + uy1 * ext_deg)

    return LineString([new_start, *coords, new_end])


def _extract_main_dnipro_line(dnipro_gdf: gpd.GeoDataFrame) -> LineString:
    merged = shapely.line_merge(shapely.unary_union(dnipro_gdf.geometry.values))
    if isinstance(merged, LineString):
        return merged
    if not isinstance(merged, MultiLineString):
        raise RuntimeError(f"Unexpected merged Dnipro geometry type: {merged.geom_type}")

    segs = list(merged.geoms)
    seg_graph = nx.Graph()
    snap_key = lambda pt: (round(pt[0], 6), round(pt[1], 6))
    for idx, seg in enumerate(segs):
        c = list(seg.coords)
        k0, k1 = snap_key(c[0]), snap_key(c[-1])
        if k0 == k1:
            continue
        length = seg.length
        if not seg_graph.has_edge(k0, k1) or seg_graph[k0][k1]["length"] < length:
            seg_graph.add_edge(k0, k1, seg_idx=idx, length=length)

    best_span = -1.0
    best_path_nodes: list[tuple[float, float]] | None = None
    for comp_nodes in nx.connected_components(seg_graph):
        sub = seg_graph.subgraph(comp_nodes)
        nodes_list = list(sub.nodes)
        for i in range(len(nodes_list)):
            for j in range(i + 1, len(nodes_list)):
                u, v = nodes_list[i], nodes_list[j]
                span = math.hypot(u[0] - v[0], u[1] - v[1])
                if span > best_span:
                    best_span = span
                    best_path_nodes = nx.shortest_path(sub, u, v, weight=lambda a, b, d: 1.0)

    if not best_path_nodes or len(best_path_nodes) < 2:
        raise RuntimeError("Could not chain continuous main channel from MultiLineString Dnipro ways")

    chained_coords: list[tuple[float, float]] = []
    for a, b in zip(best_path_nodes[:-1], best_path_nodes[1:]):
        edge_data = seg_graph[a][b]
        seg_coords = list(segs[edge_data["seg_idx"]].coords)
        if snap_key(seg_coords[0]) != a:
            seg_coords.reverse()
        if chained_coords:
            chained_coords.extend(seg_coords[1:])
        else:
            chained_coords.extend(seg_coords)
    return LineString(chained_coords)


def step3_right_bank(dnipro_gdf: gpd.GeoDataFrame) -> Polygon:
    bbox_poly = box(*BBOX)
    main_line = _extract_main_dnipro_line(dnipro_gdf)
    cut_line = _extend_linestring_ends(main_line, ext_deg=0.5)
    parts = shapely.ops.split(bbox_poly, cut_line)
    polys = [g for g in parts.geoms if isinstance(g, (Polygon, MultiPolygon))]
    if len(polys) != 2:
        raise RuntimeError(
            f"Dnipro bbox split produced {len(polys)} polygon parts instead of 2; "
            "stopping rather than hand-drawing a line."
        )

    city_centre = Point(32.617, 46.635)
    korabel_ostriv = Point(32.585, 46.615)
    river_port = Point(32.608, 46.623)
    oleshky_side = Point(32.690, 46.610)

    if polys[0].contains(city_centre):
        right_bank, left_bank = polys[0], polys[1]
    elif polys[1].contains(city_centre):
        right_bank, left_bank = polys[1], polys[0]
    else:
        raise RuntimeError("Neither split polygon contains Kherson city centre (32.617, 46.635)")

    if not (right_bank.contains(korabel_ostriv) and right_bank.contains(river_port)):
        raise RuntimeError("Right bank check failed: Korabel/Ostriv or port not on right bank")
    if right_bank.contains(oleshky_side) or not left_bank.contains(oleshky_side):
        raise RuntimeError("Right bank check failed: Oleshky floodplain fell on right bank")

    debug_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"bank": "right_city"},
                "geometry": _geom_to_geojson_dict(right_bank),
            }
        ],
    }
    _write_json(RAW_DIR / "city_bank.geojson", debug_fc)

    rb_area_km2 = (
        float(gpd.GeoSeries([right_bank], crs=WGS84_CRS).to_crs(METRIC_CRS).area.iloc[0]) / 1e6
    )
    print(f"[Step 3] Right (city) bank polygon verified: area={rb_area_km2:.2f} km2 (2-part split)")
    return right_bank


# ---------------------------------------------------------------------------
# Step 4: Masks, spill level, gauge-rise peak, and evac_dist_m.tif
# ---------------------------------------------------------------------------


def step4_masks_and_evac_dist(
    before: np.ndarray,
    after: np.ndarray,
    dem: np.ndarray,
    right_bank: Polygon,
) -> dict[str, Any]:
    west, south, east, north = BBOX
    mid_lon = 0.5 * (west + east)
    mid_lat = 0.5 * (south + north)
    axis_pts = gpd.GeoSeries(
        [
            Point(west, mid_lat),
            Point(east, mid_lat),
            Point(mid_lon, south),
            Point(mid_lon, north),
        ],
        crs=WGS84_CRS,
    ).to_crs(METRIC_CRS)
    pixel_width_m = float(axis_pts.iloc[0].distance(axis_pts.iloc[1])) / WIDTH
    pixel_height_m = float(axis_pts.iloc[2].distance(axis_pts.iloc[3])) / HEIGHT

    bbox_utm_area_m2 = float(
        gpd.GeoSeries([box(*BBOX)], crs=WGS84_CRS).to_crs(METRIC_CRS).area.iloc[0]
    )
    px_area_m2 = bbox_utm_area_m2 / (WIDTH * HEIGHT)
    px_area_km2 = px_area_m2 / 1e6
    min_px_5ha = int(math.ceil(PERMANENT_WATER_MIN_HA * 10_000.0 / px_area_m2))
    min_px_05ha = int(math.ceil(BLOB_MIN_HA * 10_000.0 / px_area_m2))

    right_bank_mask = rf.rasterize(
        [(right_bank, 1)],
        out_shape=(HEIGHT, WIDTH),
        transform=GRID_TRANSFORM,
        dtype="uint8",
    ).astype(bool)

    valid = np.isfinite(before) & np.isfinite(after)

    # 1. Permanent water P
    p_raw = valid & (before < WATER_THRESHOLD_DB)
    p_open = ndimage.binary_opening(p_raw, structure=STRUCT3X3)
    P = _filter_min_size(p_open, min_px_5ha)
    if not P.any():
        raise RuntimeError("Permanent water mask P is empty")

    # 2. Radar new water R
    r_raw = valid & (after < WATER_THRESHOLD_DB) & (before >= WATER_THRESHOLD_DB)
    r_open = ndimage.binary_opening(r_raw, structure=STRUCT3X3)
    R = _filter_min_size(r_open, min_px_05ha)

    raw_new_km2 = float(r_raw.sum()) * px_area_km2
    raw_new_rb_km2 = float((r_raw & right_bank_mask).sum()) * px_area_km2
    clean_r_km2 = float(R.sum()) * px_area_km2
    clean_r_rb_km2 = float((R & right_bank_mask).sum()) * px_area_km2

    # Spec §4 pinned-pair baseline re-check (18.2 / 2.4 km2 raw, +/-25% gate)
    if abs(raw_new_km2 - PINNED_RAW_BASELINE_TOTAL_KM2) / PINNED_RAW_BASELINE_TOTAL_KM2 > 0.25:
        raise RuntimeError(
            f"Raw new-water area ({raw_new_km2:.2f} km2) differs by >25% from "
            f"spec baseline {PINNED_RAW_BASELINE_TOTAL_KM2} km2"
        )
    if abs(raw_new_rb_km2 - PINNED_RAW_BASELINE_CITY_KM2) / PINNED_RAW_BASELINE_CITY_KM2 > 0.25:
        raise RuntimeError(
            f"Raw city-bank new-water area ({raw_new_rb_km2:.2f} km2) differs by >25% from "
            f"spec baseline {PINNED_RAW_BASELINE_CITY_KM2} km2"
        )

    # 3. Spill level e (4-connected priority-flood)
    normal_level_m = float(np.nanmedian(dem[P]))
    dem_list = np.where(np.isfinite(dem), dem, math.inf).ravel().tolist()
    n_cells = HEIGHT * WIDTH
    e_list = [math.inf] * n_cells
    seed_indices = np.flatnonzero(P).tolist()
    heap: list[tuple[float, int]] = []
    for idx in seed_indices:
        e_list[idx] = normal_level_m
        heap.append((normal_level_m, idx))
    heapq.heapify(heap)

    w = WIDTH
    max_row_start = (HEIGHT - 1) * w
    while heap:
        z, idx = heapq.heappop(heap)
        if z > e_list[idx]:
            continue
        col = idx % w
        if idx >= w:
            nb = idx - w
            zn = dem_list[nb] if dem_list[nb] > z else z
            if zn < e_list[nb]:
                e_list[nb] = zn
                heapq.heappush(heap, (zn, nb))
        if idx < max_row_start:
            nb = idx + w
            zn = dem_list[nb] if dem_list[nb] > z else z
            if zn < e_list[nb]:
                e_list[nb] = zn
                heapq.heappush(heap, (zn, nb))
        if col > 0:
            nb = idx - 1
            zn = dem_list[nb] if dem_list[nb] > z else z
            if zn < e_list[nb]:
                e_list[nb] = zn
                heapq.heappush(heap, (zn, nb))
        if col < w - 1:
            nb = idx + 1
            zn = dem_list[nb] if dem_list[nb] > z else z
            if zn < e_list[nb]:
                e_list[nb] = zn
                heapq.heappush(heap, (zn, nb))

    e = np.array(e_list, dtype=np.float64).reshape((HEIGHT, WIDTH))

    # 4. Gauge-rise peak level & city-bank radar recall check
    peak_level_m = normal_level_m + GAUGE_RISE_M
    if not (peak_level_m > normal_level_m):
        raise RuntimeError("peak_level_m <= normal_level_m")

    below = (e <= peak_level_m) & (~P)
    r_rb = R & right_bank_mask
    n_r_rb = int(np.count_nonzero(r_rb))
    radar_recall_city_bank = (
        float(np.count_nonzero(r_rb & below)) / float(n_r_rb) if n_r_rb > 0 else 0.0
    )
    city_bank_below_peak_km2 = float(np.count_nonzero(below & right_bank_mask)) * px_area_km2

    # 5. Evidence masks (do NOT fill islands >= 0.5 ha in H)
    t_cand = below & (~R)
    t_closed = ndimage.binary_closing(t_cand, structure=STRUCT3X3) & (~P)
    T = _filter_min_size(t_closed, min_px_05ha)
    H = _fill_small_interior_holes(R | T, P, min_px_05ha)

    both_mask = H & R & below
    radar_mask = H & R & (~below)
    terrain_mask = H & (~R)

    # 6. Mainland safe ground & evac_dist_m.tif
    dry_rb = (~H) & (~P) & valid & right_bank_mask
    dry_labels, n_dry = ndimage.label(dry_rb, structure=STRUCT4)
    if n_dry == 0:
        raise RuntimeError("No mainland dry component found on right bank")
    dry_counts = np.bincount(dry_labels.ravel())
    dry_counts[0] = 0
    mainland_safe = dry_labels == int(np.argmax(dry_counts))

    edt_m = ndimage.distance_transform_edt(
        ~mainland_safe, sampling=(pixel_height_m, pixel_width_m)
    ).astype(np.float32)
    evac_dist_m = np.where(right_bank_mask, edt_m, np.float32(-1.0))

    with rasterio.open(
        OUT_DIR / "evac_dist_m.tif",
        "w",
        driver="GTiff",
        width=WIDTH,
        height=HEIGHT,
        count=1,
        dtype="float32",
        crs=CRS.from_string(WGS84_CRS),
        transform=GRID_TRANSFORM,
        nodata=-1.0,
        compress="deflate",
    ) as dst:
        dst.write(evac_dist_m, 1)

    iceye_note = ""
    if UNOSAT_SHP.exists():
        ref_clip = gpd.clip(gpd.read_file(UNOSAT_SHP).to_crs(WGS84_CRS), right_bank)
        ref_rb_km2 = float(ref_clip.to_crs(METRIC_CRS).area.sum()) / 1e6
        iceye_note = f" (sanity: ICEYE 7 Jun city-bank={ref_rb_km2:.2f} km2)"

    print(
        f"[Step 4] Masks & gauge peak: px={pixel_width_m:.2f}x{pixel_height_m:.2f} m | "
        f"new_water raw={raw_new_km2:.2f} km2 (city={raw_new_rb_km2:.2f} km2), "
        f"cleaned_R={clean_r_km2:.2f} km2 (city={clean_r_rb_km2:.2f} km2) | "
        f"normal={normal_level_m:.2f} m, peak={peak_level_m:.2f} m, "
        f"radar_recall_city_bank={radar_recall_city_bank:.3f}, "
        f"city_bank_below_peak={city_bank_below_peak_km2:.2f} km2{iceye_note}"
    )

    # Pre-polygonise simplified class geometries once (shapes depend only on masks, not scenario_now)
    labeled_shapes: list[tuple[str, int, np.ndarray, dict[str, Any]]] = []
    for cls_name, cls_mask in (
        ("both", both_mask),
        ("radar", radar_mask),
        ("terrain", terrain_mask),
    ):
        labels, n_labels = ndimage.label(cls_mask, structure=STRUCT4)
        if n_labels == 0:
            continue
        for geom_dict, val in rf.shapes(
            labels.astype(np.int32),
            mask=cls_mask,
            connectivity=4,
            transform=GRID_TRANSFORM,
        ):
            lbl = int(val)
            simp = shape(geom_dict).simplify(SIMPLIFY_DEG, preserve_topology=True)
            if not simp.is_valid:
                simp = shapely.make_valid(simp)
            polys = _extract_polygons(simp)
            if not polys:
                continue
            merged_poly = polys[0] if len(polys) == 1 else MultiPolygon(polys)
            geom_json = _geom_to_geojson_dict(merged_poly, precision=6)
            chk_geom = shape(geom_json)
            if not chk_geom.is_valid or chk_geom.is_empty:
                raise RuntimeError(f"Invalid simplified hazard geometry in class {cls_name}")
            labeled_shapes.append((cls_name, lbl, labels, geom_json))

    hazard_union_wgs84 = shapely.unary_union([shape(g) for _, _, _, g in labeled_shapes])
    radar_both_wgs84 = shapely.unary_union(
        [shape(g) for c, _, _, g in labeled_shapes if c in ("radar", "both")]
    )
    terrain_wgs84 = shapely.unary_union(
        [shape(g) for c, _, _, g in labeled_shapes if c == "terrain"]
    )
    h_exact_wgs84 = _polygonize_mask(H)
    h_exact_utm = gpd.GeoSeries([h_exact_wgs84], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]
    p_exact_wgs84 = _polygonize_mask(P)

    return {
        "P": P,
        "R": R,
        "T": T,
        "H": H,
        "both_mask": both_mask,
        "radar_mask": radar_mask,
        "terrain_mask": terrain_mask,
        "e": e,
        "evac_dist_m": evac_dist_m,
        "normal_level_m": normal_level_m,
        "peak_level_m": peak_level_m,
        "radar_recall_city_bank": radar_recall_city_bank,
        "city_bank_below_peak_km2": city_bank_below_peak_km2,
        "raw_new_km2": raw_new_km2,
        "raw_new_rb_km2": raw_new_rb_km2,
        "clean_r_km2": clean_r_km2,
        "clean_r_rb_km2": clean_r_rb_km2,
        "labeled_shapes": labeled_shapes,
        "hazard_union_wgs84": hazard_union_wgs84,
        "radar_both_wgs84": radar_both_wgs84,
        "terrain_wgs84": terrain_wgs84,
        "h_exact_utm": h_exact_utm,
        "p_exact_wgs84": p_exact_wgs84,
    }


# ---------------------------------------------------------------------------
# Step 5: Time to impact & hazard.geojson
# ---------------------------------------------------------------------------


def _compute_t_impact_array(masks: dict[str, Any], scenario_now: str) -> tuple[np.ndarray, float]:
    H: np.ndarray = masks["H"]
    e: np.ndarray = masks["e"]
    normal_level_m: float = masks["normal_level_m"]
    peak_level_m: float = masks["peak_level_m"]

    rise_dt = datetime.fromisoformat(RISE_START)
    peak_dt = datetime.fromisoformat(PEAK_TIME)
    now_dt = datetime.fromisoformat(scenario_now)

    elapsed_min = (now_dt - rise_dt).total_seconds() / 60.0
    min_to_peak = max(0.0, (peak_dt - now_dt).total_seconds() / 60.0)

    t_impact = np.full((HEIGHT, WIDTH), -1.0, dtype=np.float32)
    t_cell_h = float(HOURS_TO_PEAK) * np.clip(
        (e - normal_level_m) / (peak_level_m - normal_level_m), 0.0, 1.0
    )
    linear_min = np.maximum(0.0, t_cell_h * 60.0 - elapsed_min)

    in_h_below = H & (e <= peak_level_m)
    in_h_normal = H & (e <= normal_level_m)
    in_h_above = H & (e > peak_level_m)

    t_impact[in_h_below] = linear_min[in_h_below].astype(np.float32)
    t_impact[in_h_normal] = 0.0
    t_impact[in_h_above] = np.float32(min_to_peak)
    return t_impact, min_to_peak


def step5_time_to_impact(
    masks: dict[str, Any],
    scenario_now: str,
) -> tuple[np.ndarray, dict[str, Any]]:
    H: np.ndarray = masks["H"]
    t_impact, min_to_peak = _compute_t_impact_array(masks, scenario_now)

    h_vals = t_impact[H]
    if (h_vals < 0.0).any():
        raise RuntimeError("Found negative t_impact inside hazard H")
    if not (h_vals == 0.0).any() or not (h_vals > 0.0).any():
        raise RuntimeError(
            "Expected both flooded-now (t_impact==0) and future-flooded (t_impact>0) pixels in H"
        )

    with rasterio.open(
        OUT_DIR / "t_impact.tif",
        "w",
        driver="GTiff",
        width=WIDTH,
        height=HEIGHT,
        count=1,
        dtype="float32",
        crs=CRS.from_string(WGS84_CRS),
        transform=GRID_TRANSFORM,
        nodata=-1.0,
        compress="deflate",
    ) as dst:
        dst.write(t_impact, 1)

    # Compute min t_impact per connected label cache
    min_cache: dict[tuple[str, int], float] = {}
    seen_class_labels: dict[str, np.ndarray] = {}
    for cls_name, _, labels_arr, _ in masks["labeled_shapes"]:
        if cls_name not in seen_class_labels:
            seen_class_labels[cls_name] = labels_arr
    for cls_name, labels_arr in seen_class_labels.items():
        n_lbl = int(labels_arr.max())
        if n_lbl > 0:
            mins = ndimage.minimum(t_impact, labels=labels_arr, index=np.arange(1, n_lbl + 1))
            for idx in range(n_lbl):
                min_cache[(cls_name, idx + 1)] = float(mins[idx])

    features: list[dict[str, Any]] = []
    for cls_name, lbl, _, geom_json in masks["labeled_shapes"]:
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "evidence": cls_name,
                    "t_impact_min": round(min_cache[(cls_name, lbl)], 1),
                },
                "geometry": geom_json,
            }
        )

    features.sort(
        key=lambda f: (
            f["properties"]["evidence"],
            f["properties"]["t_impact_min"],
            shape(f["geometry"]).bounds,
        )
    )
    hazard_fc = {"type": "FeatureCollection", "features": features}
    _write_json(OUT_DIR / "hazard.geojson", hazard_fc)

    flooded_pct = 100.0 * float((h_vals == 0.0).sum()) / float(h_vals.size)
    print(
        f"[Step 5] Time to impact ({scenario_now}): hazard_polygons={len(features)}, "
        f"flooded_at_scenario_now={flooded_pct:.1f}% of H pixels, "
        f"time_to_peak={min_to_peak:.0f} min"
    )
    return t_impact, hazard_fc


# ---------------------------------------------------------------------------
# Step 6: Roads and facilities
# ---------------------------------------------------------------------------


def _evaluate_roads_and_facilities(
    G: nx.MultiDiGraph,
    G_proj: nx.MultiDiGraph,
    edges_gdf: gpd.GeoDataFrame,
    facilities_gdf: gpd.GeoDataFrame,
    fac_utm_centroids: gpd.GeoSeries,
    right_bank_utm: shapely.Geometry,
    masks: dict[str, Any],
    t_impact: np.ndarray,
) -> dict[str, Any] | None:
    H: np.ndarray = masks["H"]
    h_exact_utm: shapely.Geometry = masks["h_exact_utm"]
    flooded_now_mask = H & (t_impact == 0.0)
    if not flooded_now_mask.any():
        return None

    flooded_polys: list[Polygon] = []
    for geom_dict, val in rf.shapes(
        flooded_now_mask.astype(np.uint8),
        mask=flooded_now_mask,
        connectivity=4,
        transform=GRID_TRANSFORM,
    ):
        if int(val) == 1:
            flooded_polys.extend(_extract_polygons(shape(geom_dict)))
    if not flooded_polys:
        return None

    flooded_gdf = gpd.GeoDataFrame(geometry=flooded_polys, crs=WGS84_CRS)
    joined = gpd.sjoin(edges_gdf, flooded_gdf, how="inner", predicate="intersects")
    raw_blocked = {(int(u), int(v), int(k)) for u, v, k in joined.index}

    # Elevated OSM bridges (bridge=yes/viaduct/trestle) span above the river;
    # Sentinel-1 before-scene backscatter off the bridge deck (VV >= -18 dB)
    # masks the river pixels directly underneath from P. Per spec §6.5, block a
    # bridge edge only when at least one ground-level approach node is flooded.
    has_bridge_col = "bridge" in edges_gdf.columns
    blocked_keys_set: set[tuple[int, int, int]] = set()
    for u, v, k in raw_blocked:
        if has_bridge_col:
            bval = edges_gdf.loc[(u, v, k), "bridge"]
            is_bridge = bval is not None and not (isinstance(bval, float) and math.isnan(bval)) and str(bval).strip().lower() not in ("", "no", "false", "nan")
            if is_bridge:
                ru, cu = rt.rowcol(GRID_TRANSFORM, float(G.nodes[u]["x"]), float(G.nodes[u]["y"]))
                rv, cv = rt.rowcol(GRID_TRANSFORM, float(G.nodes[v]["x"]), float(G.nodes[v]["y"]))
                u_flooded = (0 <= int(ru) < HEIGHT and 0 <= int(cu) < WIDTH and bool(flooded_now_mask[int(ru), int(cu)]))
                v_flooded = (0 <= int(rv) < HEIGHT and 0 <= int(cv) < WIDTH and bool(flooded_now_mask[int(rv), int(cv)]))
                if not (u_flooded or v_flooded):
                    continue
        blocked_keys_set.add((u, v, k))

    blocked_keys = sorted(blocked_keys_set)
    if not blocked_keys:
        return None

    G_safe = G.copy()
    G_safe.remove_edges_from(blocked_keys)

    h_buf100_utm = h_exact_utm.buffer(FACILITY_HAZARD_BUFFER_M)
    open_incident_nodes = sorted(
        n for n in G_proj.nodes if (G_safe.in_degree(n) + G_safe.out_degree(n)) >= 1
    )
    if not open_incident_nodes:
        return None
    G_open_sub = G_proj.subgraph(open_incident_nodes)

    type_order = {"hospital": 0, "clinic": 1, "school": 2}
    raw_fac_records: list[dict[str, Any]] = []
    for idx, row in facilities_gdf.iterrows():
        c_utm = fac_utm_centroids.iloc[idx]
        if not right_bank_utm.contains(c_utm) or h_buf100_utm.contains(c_utm):
            continue
        ftype = str(row["amenity"])
        raw_name = str(row["name"]).strip()
        fname = raw_name if raw_name else f"Unnamed {ftype}"
        snapped_node = int(ox.distance.nearest_nodes(G_open_sub, c_utm.x, c_utm.y))
        raw_fac_records.append(
            {
                "type_rank": type_order[ftype],
                "osm_id": str(row["osm_id"]),
                "name": fname,
                "type": ftype,
                "node_id": snapped_node,
                "lon": round(float(G.nodes[snapped_node]["x"]), 6),
                "lat": round(float(G.nodes[snapped_node]["y"]), 6),
                "dist_to_h_m": float(h_exact_utm.distance(c_utm)),
            }
        )

    raw_fac_records.sort(key=lambda r: (r["type_rank"], r["osm_id"]))
    for i, rec in enumerate(raw_fac_records, start=1):
        rec["facility_id"] = f"F-{i:02d}"

    return {
        "blocked_keys": blocked_keys,
        "blocked_set": set(blocked_keys),
        "G_safe": G_safe,
        "fac_records": raw_fac_records,
    }


def step6_roads_and_facilities(
    edges_gdf: gpd.GeoDataFrame,
    masks: dict[str, Any],
    eval_road: dict[str, Any],
) -> dict[str, Any]:
    blocked_keys: list[tuple[int, int, int]] = eval_road["blocked_keys"]
    p_union: shapely.Geometry = masks["p_exact_wgs84"]

    blocked_features: list[dict[str, Any]] = []
    for u, v, k in blocked_keys:
        edge_geom = edges_gdf.loc[(u, v, k), "geometry"]
        if not p_union.is_empty and p_union.covers(edge_geom):
            raise RuntimeError(f"Blocked edge {(u, v, k)} lies solely on permanent water")
        blocked_features.append(
            {
                "type": "Feature",
                "properties": {"u": u, "v": v, "key": k, "t_flood_min": 0},
                "geometry": _geom_to_geojson_dict(edge_geom, precision=6),
            }
        )

    _write_json(
        OUT_DIR / "blocked_roads.geojson",
        {"type": "FeatureCollection", "features": blocked_features},
    )

    blocked_edges_utm = edges_gdf.loc[blocked_keys].to_crs(METRIC_CRS)
    blocked_roads_km = round(float(blocked_edges_utm.length.sum() / 1000.0), 2)

    fac_records: list[dict[str, Any]] = eval_road["fac_records"]
    n_med = sum(1 for r in fac_records if r["type"] in ("hospital", "clinic"))
    n_sch = sum(1 for r in fac_records if r["type"] == "school")
    if n_med < 1 or n_sch < 1:
        raise RuntimeError(
            f"Insufficient safe right-bank facilities: hospitals/clinics={n_med}, schools={n_sch}"
        )

    fac_features = [
        {
            "type": "Feature",
            "properties": {
                "facility_id": rec["facility_id"],
                "name": rec["name"],
                "type": rec["type"],
                "osm_id": rec["osm_id"],
                "source": "OSM",
                "status_verified": False,
            },
            "geometry": {"type": "Point", "coordinates": [rec["lon"], rec["lat"]]},
        }
        for rec in fac_records
    ]
    _write_json(
        OUT_DIR / "facilities.geojson",
        {"type": "FeatureCollection", "features": fac_features},
    )

    print(
        f"[Step 6] Roads & facilities: blocked_edges={len(blocked_keys)} ({blocked_roads_km:.2f} km), "
        f"facilities={len(fac_records)} (hospitals/clinics={n_med}, schools={n_sch})"
    )
    return {
        **eval_road,
        "edges_gdf": edges_gdf,
        "blocked_roads_count": len(blocked_keys),
        "blocked_roads_km": blocked_roads_km,
    }


# ---------------------------------------------------------------------------
# Step 7: Scenario clock search, responders, hero P-001, and 149 other people
# ---------------------------------------------------------------------------


def _min_edge_key(G: nx.MultiDiGraph, u: int, v: int) -> int:
    edata = G[u][v]
    return int(min(edata.keys(), key=lambda k: (float(edata[k].get("length", math.inf)), int(k))))


def _path_linestring_coords(G: nx.MultiDiGraph, node_path: list[int]) -> list[tuple[float, float]]:
    coords: list[tuple[float, float]] = []
    for u, v in zip(node_path[:-1], node_path[1:]):
        k = _min_edge_key(G, u, v)
        geom = G[u][v][k].get("geometry")
        if geom is not None:
            seg = [(float(x), float(y)) for x, y in geom.coords]
        else:
            seg = [
                (float(G.nodes[u]["x"]), float(G.nodes[u]["y"])),
                (float(G.nodes[v]["x"]), float(G.nodes[v]["y"])),
            ]
        if coords:
            coords.extend(seg[1:])
        else:
            coords.extend(seg)
    return coords


def _place_responders(
    G: nx.MultiDiGraph,
    G_proj: nx.MultiDiGraph,
    G_safe: nx.MultiDiGraph,
    fac_records: list[dict[str, Any]],
    h_exact_utm: shapely.Geometry,
    right_bank_utm: shapely.Geometry,
    rng: np.random.Generator,
) -> tuple[list[dict[str, Any]], dict[str, int]] | None:
    G_safe_scc = ox.truncate.largest_component(G_safe, strongly=True)
    scc_nodes = set(G_safe_scc.nodes)
    h_buf50_utm = h_exact_utm.buffer(RESPONDER_HAZARD_BUFFER_M)

    candidate_nodes: list[int] = []
    cand_pts_utm: dict[int, Point] = {}
    for n in sorted(scc_nodes):
        pt_utm = Point(float(G_proj.nodes[n]["x"]), float(G_proj.nodes[n]["y"]))
        if right_bank_utm.contains(pt_utm) and not h_buf50_utm.contains(pt_utm):
            candidate_nodes.append(int(n))
            cand_pts_utm[int(n)] = pt_utm

    if len(candidate_nodes) < 8:
        return None

    med_facs = sorted(
        [f for f in fac_records if f["type"] in ("hospital", "clinic")],
        key=lambda f: (f["dist_to_h_m"], f["facility_id"]),
    )
    school_facs = sorted(
        [f for f in fac_records if f["type"] == "school"],
        key=lambda f: (f["dist_to_h_m"], f["facility_id"]),
    )
    if len(med_facs) < 3 or len(school_facs) < 1:
        return None

    used_resp_nodes: set[int] = set()

    def nearest_unused_candidate(x_utm: float, y_utm: float) -> int:
        best_n = min(
            (n for n in candidate_nodes if n not in used_resp_nodes),
            key=lambda n: (
                math.hypot(cand_pts_utm[n].x - x_utm, cand_pts_utm[n].y - y_utm),
                n,
            ),
        )
        used_resp_nodes.add(best_n)
        return best_n

    r01_node = nearest_unused_candidate(
        float(G_proj.nodes[med_facs[0]["node_id"]]["x"]),
        float(G_proj.nodes[med_facs[0]["node_id"]]["y"]),
    )
    r02_node = nearest_unused_candidate(
        float(G_proj.nodes[med_facs[1]["node_id"]]["x"]),
        float(G_proj.nodes[med_facs[1]["node_id"]]["y"]),
    )
    r03_node = nearest_unused_candidate(
        float(G_proj.nodes[med_facs[2]["node_id"]]["x"]),
        float(G_proj.nodes[med_facs[2]["node_id"]]["y"]),
    )

    by_hazard_dist = sorted(
        (n for n in candidate_nodes if n not in used_resp_nodes),
        key=lambda n: (float(h_exact_utm.distance(cand_pts_utm[n])), n),
    )
    r04_node = by_hazard_dist[0]
    used_resp_nodes.add(r04_node)
    r05_node = by_hazard_dist[1]
    used_resp_nodes.add(r05_node)

    remaining_cands = np.array(
        [n for n in candidate_nodes if n not in used_resp_nodes], dtype=np.int64
    )
    warden_picks = rng.choice(remaining_cands, size=2, replace=False)
    r06_node = int(warden_picks[0])
    r07_node = int(warden_picks[1])
    used_resp_nodes.update((r06_node, r07_node))

    r08_node = nearest_unused_candidate(
        float(G_proj.nodes[school_facs[0]["node_id"]]["x"]),
        float(G_proj.nodes[school_facs[0]["node_id"]]["y"]),
    )

    responder_specs = [
        ("R-01", "ambulance", r01_node, 0.3, "AUTHENTICATED", True),
        ("R-02", "ambulance", r02_node, 0.3, "AUTHENTICATED", True),
        ("R-03", "ambulance", r03_node, 0.3, "FAILED", True),
        ("R-04", "boat", r04_node, 0.3, "AUTHENTICATED", True),
        ("R-05", "boat", r05_node, 0.3, "AUTHENTICATED", True),
        ("R-06", "warden", r06_node, round(float(rng.uniform(3.0, 5.0)), 1), "AUTHENTICATED", True),
        ("R-07", "warden", r07_node, round(float(rng.uniform(3.0, 5.0)), 1), "UNAVAILABLE", False),
        ("R-08", "ngo_team", r08_node, round(float(rng.uniform(3.0, 5.0)), 1), "AUTHENTICATED", True),
    ]

    responders: list[dict[str, Any]] = []
    resp_node_by_id: dict[str, int] = {}
    for uid, utype, rnode, acc, osnma, kineis in responder_specs:
        resp_node_by_id[uid] = rnode
        responders.append(
            {
                "unit_id": uid,
                "type": utype,
                "lat": round(float(G.nodes[rnode]["y"]), 6),
                "lon": round(float(G.nodes[rnode]["x"]), 6),
                "position_accuracy_m": acc,
                "osnma_status": osnma,
                "kineis_iot_online": kineis,
                "status": "AVAILABLE",
                "synthetic": True,
            }
        )
    return responders, resp_node_by_id


def search_scenario_and_hero(
    G: nx.MultiDiGraph,
    G_proj: nx.MultiDiGraph,
    buildings_gdf: gpd.GeoDataFrame,
    facilities_gdf: gpd.GeoDataFrame,
    right_bank: Polygon,
    masks: dict[str, Any],
    scenario_override: str | None,
) -> tuple[str, np.ndarray, dict[str, Any], dict[str, Any]]:
    edges_gdf = ox.graph_to_gdfs(G, nodes=False, fill_edge_geometry=True)
    fac_utm_centroids = facilities_gdf.to_crs(METRIC_CRS).geometry.centroid
    right_bank_utm = gpd.GeoSeries([right_bank], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]

    # Precompute right-bank residential buildings & snapped road nodes once
    res_gdf = buildings_gdf[buildings_gdf["is_residential"]].copy().reset_index(drop=True)
    res_utm_centroids = res_gdf.to_crs(METRIC_CRS).geometry.centroid
    res_wgs84 = gpd.GeoSeries(res_utm_centroids, crs=METRIC_CRS).to_crs(WGS84_CRS)
    rb_contains = shapely.contains(right_bank, res_wgs84.to_numpy())
    res_gdf = res_gdf[rb_contains].copy().reset_index(drop=True)
    res_wgs84 = res_wgs84[rb_contains].reset_index(drop=True)

    lons = np.round(res_wgs84.x.to_numpy(), 6)
    lats = np.round(res_wgs84.y.to_numpy(), 6)
    pts_wgs84 = shapely.points(lons, lats)
    pts_utm_arr = gpd.GeoSeries(pts_wgs84, crs=WGS84_CRS).to_crs(METRIC_CRS).to_numpy()
    snapped_nodes = np.asarray(
        ox.distance.nearest_nodes(
            G_proj,
            [p.x for p in pts_utm_arr],
            [p.y for p in pts_utm_arr],
        ),
        dtype=np.int64,
    )
    snap_dist_m = np.array(
        [
            math.hypot(
                float(G_proj.nodes[int(n)]["x"]) - p.x, float(G_proj.nodes[int(n)]["y"]) - p.y
            )
            for n, p in zip(snapped_nodes, pts_utm_arr)
        ],
        dtype=np.float64,
    )

    rows_arr, cols_arr = rt.rowcol(GRID_TRANSFORM, lons, lats)
    rows_np = np.asarray(rows_arr, dtype=np.int64)
    cols_np = np.asarray(cols_arr, dtype=np.int64)
    in_grid = (rows_np >= 0) & (rows_np < HEIGHT) & (cols_np >= 0) & (cols_np < WIDTH)

    H: np.ndarray = masks["H"]
    evac_dist_m: np.ndarray = masks["evac_dist_m"]
    hazard_union_wgs84: shapely.Geometry = masks["hazard_union_wgs84"]
    in_h_poly = shapely.contains(hazard_union_wgs84, pts_wgs84)

    if scenario_override is not None:
        candidate_hours = [scenario_override]
    else:
        start_dt = datetime.fromisoformat(SCENARIO_SEARCH_START)
        end_dt = datetime.fromisoformat(SCENARIO_SEARCH_END)
        n_hours = int((end_dt - start_dt).total_seconds() // 3600) + 1
        candidate_hours = [
            (start_dt + timedelta(hours=h)).isoformat() for h in range(n_hours)
        ]

    for hour_iso in candidate_hours:
        t_impact, _ = _compute_t_impact_array(masks, hour_iso)
        eval_road = _evaluate_roads_and_facilities(
            G,
            G_proj,
            edges_gdf,
            facilities_gdf,
            fac_utm_centroids,
            right_bank_utm,
            masks,
            t_impact,
        )
        if eval_road is None:
            print(f"[Step 7 search] {hour_iso}: blocked_edges=0 -> skip")
            continue

        rng_try = np.random.default_rng(RNG_SEED)
        placed = _place_responders(
            G,
            G_proj,
            eval_road["G_safe"],
            eval_road["fac_records"],
            masks["h_exact_utm"],
            right_bank_utm,
            rng_try,
        )
        if placed is None:
            print(f"[Step 7 search] {hour_iso}: insufficient responder candidates -> skip")
            continue
        responders, resp_node_by_id = placed

        # Filter 1-3: in H (both pixel and polygon), HERO_T_IMPACT_MIN <= t_impact <= HERO_T_IMPACT_MAX, T_evac > t_impact,
        # nearest drive-graph node within HERO_MAX_SNAP_M of her building
        n_in_t_window = 0
        n_surv_gap = 0
        n_snap_ok = 0
        cands: list[tuple[float, str, int, float]] = []
        for idx in range(len(res_gdf)):
            if not (in_grid[idx] and in_h_poly[idx]):
                continue
            r_px, c_px = int(rows_np[idx]), int(cols_np[idx])
            if not H[r_px, c_px]:
                continue
            ti = float(t_impact[r_px, c_px])
            if not (HERO_T_IMPACT_MIN <= ti <= HERO_T_IMPACT_MAX):
                continue
            n_in_t_window += 1
            te = float(evac_dist_m[r_px, c_px]) / HERO_SPEED_MPS / 60.0
            if te <= ti:
                continue
            n_surv_gap += 1
            if snap_dist_m[idx] > HERO_MAX_SNAP_M:
                continue
            n_snap_ok += 1
            cands.append((ti, str(res_gdf.iloc[idx]["osm_id"]), idx, te))

        cands.sort(key=lambda x: (x[0], x[1]))

        G_safe: nx.MultiDiGraph = eval_road["G_safe"]
        blocked_set: set[tuple[int, int, int]] = eval_road["blocked_set"]
        fac_records: list[dict[str, Any]] = eval_road["fac_records"]

        eligible_resps = [
            r
            for r in responders
            if r["status"] == "AVAILABLE"
            and r["osnma_status"] == "AUTHENTICATED"
            and r["type"] != "boat"
        ]
        safe_dists_from_resp = {
            r["unit_id"]: nx.single_source_dijkstra_path_length(
                G_safe, resp_node_by_id[r["unit_id"]], weight="length"
            )
            for r in eligible_resps
        }
        G_safe_rev = G_safe.reverse(copy=False)
        safe_dists_to_fac = {
            f["facility_id"]: nx.single_source_dijkstra_path_length(
                G_safe_rev, f["node_id"], weight="length"
            )
            for f in fac_records
        }

        n_resp_reach = 0
        n_red_blocked = 0
        chosen_hero: dict[str, Any] | None = None
        for ti, osm_id, idx, te in cands:
            p_node = int(snapped_nodes[idx])
            best_resp: tuple[float, str] | None = None
            for r in eligible_resps:
                uid = r["unit_id"]
                d = safe_dists_from_resp[uid].get(p_node)
                if d is not None:
                    cand_r = (float(d), uid)
                    if best_resp is None or cand_r < best_resp:
                        best_resp = cand_r
            if best_resp is None:
                continue
            n_resp_reach += 1
            _, best_uid = best_resp
            r_node = resp_node_by_id[best_uid]

            try:
                red_nodes = nx.shortest_path(G, r_node, p_node, weight="length")
            except nx.NetworkXNoPath:
                continue
            blocked_crossed = sum(
                1
                for u, v in zip(red_nodes[:-1], red_nodes[1:])
                if (int(u), int(v), _min_edge_key(G, u, v)) in blocked_set
            )
            if blocked_crossed < 1:
                continue
            n_red_blocked += 1

            best_fac: tuple[float, str, int] | None = None
            for f in fac_records:
                fid = f["facility_id"]
                d_fac = safe_dists_to_fac[fid].get(p_node)
                if d_fac is not None:
                    cand_f = (float(d_fac), fid, int(f["node_id"]))
                    if best_fac is None or cand_f < best_fac:
                        best_fac = cand_f
            if best_fac is None:
                continue

            _, best_fid, fac_node = best_fac
            green_leg1 = nx.shortest_path(G_safe, r_node, p_node, weight="length")
            green_leg2 = nx.shortest_path(G_safe, p_node, fac_node, weight="length")
            green_nodes = green_leg1 + green_leg2[1:]
            green_len_m = float(
                nx.path_weight(G_safe, green_leg1, weight="length")
                + nx.path_weight(G_safe, green_leg2, weight="length")
            )
            chosen_hero = {
                "bldg_idx": idx,
                "osm_id": osm_id,
                "lon": float(lons[idx]),
                "lat": float(lats[idx]),
                "t_impact_min": ti,
                "t_evacuate_min": te,
                "snap_dist_m": float(snap_dist_m[idx]),
                "responder_id": best_uid,
                "facility_id": best_fid,
                "blocked_crossed": blocked_crossed,
                "red_nodes": red_nodes,
                "green_nodes": green_nodes,
                "green_len_km": green_len_m / 1000.0,
            }
            break

        status_tag = "PASS" if chosen_hero is not None else "no_winner"
        print(
            f"[Step 7 search] {hour_iso}: blocked_edges={len(eval_road['blocked_keys'])}, "
            f"in_H_t_window={n_in_t_window}, surv_gap={n_surv_gap}, snap_ok={n_snap_ok}, "
            f"safe_resp={n_resp_reach}, red_blocked={n_red_blocked} -> {status_tag}"
        )

        if chosen_hero is not None:
            precomp = {
                "edges_gdf": edges_gdf,
                "right_bank_utm": right_bank_utm,
                "res_gdf": res_gdf,
                "lons": lons,
                "lats": lats,
                "pts_wgs84": pts_wgs84,
                "pts_utm_arr": pts_utm_arr,
                "rows_np": rows_np,
                "cols_np": cols_np,
                "in_grid": in_grid,
                "in_h_poly": in_h_poly,
                "responders": responders,
                "chosen_hero": chosen_hero,
                "rng": rng_try,
            }
            return hour_iso, t_impact, eval_road, precomp

    raise RuntimeError("No scenario_now hour in search range produced a valid Hero P-001!")


def step7_finalize_people_and_responders(
    right_bank: Polygon,
    masks: dict[str, Any],
    precomp: dict[str, Any],
) -> dict[str, Any]:
    rng: np.random.Generator = precomp["rng"]
    responders: list[dict[str, Any]] = precomp["responders"]
    chosen_hero: dict[str, Any] = precomp["chosen_hero"]
    res_gdf: gpd.GeoDataFrame = precomp["res_gdf"]
    lons: np.ndarray = precomp["lons"]
    lats: np.ndarray = precomp["lats"]
    pts_utm_arr: np.ndarray = precomp["pts_utm_arr"]
    rows_np: np.ndarray = precomp["rows_np"]
    cols_np: np.ndarray = precomp["cols_np"]
    in_grid: np.ndarray = precomp["in_grid"]
    in_h_poly: np.ndarray = precomp["in_h_poly"]

    _write_json(OUT_DIR / "responders.json", responders)

    H: np.ndarray = masks["H"]
    hazard_union_wgs84: shapely.Geometry = masks["hazard_union_wgs84"]
    radar_both_wgs84: shapely.Geometry = masks["radar_both_wgs84"]
    terrain_wgs84: shapely.Geometry = masks["terrain_wgs84"]
    hazard_poly_utm = (
        gpd.GeoSeries([hazard_union_wgs84], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]
    )

    hero_idx = int(chosen_hero["bldg_idx"])
    dists_to_h_m = shapely.distance(hazard_poly_utm, pts_utm_arr)
    in_h_px = np.zeros(len(res_gdf), dtype=bool)
    in_h_px[in_grid] = H[rows_np[in_grid], cols_np[in_grid]]

    pool_in_h: list[int] = []
    pool_near_h: list[int] = []
    pool_elsewhere: list[int] = []
    for idx in range(len(res_gdf)):
        if idx == hero_idx or not in_grid[idx]:
            continue
        if in_h_poly[idx] and in_h_px[idx]:
            pool_in_h.append(idx)
        elif (not in_h_poly[idx]) and (not in_h_px[idx]):
            if 0.0 < dists_to_h_m[idx] <= NEAR_ZONE_M:
                pool_near_h.append(idx)
            elif dists_to_h_m[idx] > NEAR_ZONE_M:
                pool_elsewhere.append(idx)

    if len(pool_in_h) < 55 or len(pool_near_h) < 20 or len(pool_elsewhere) < 74:
        raise RuntimeError(
            f"Insufficient residential building pools: in_H={len(pool_in_h)} (need 55), "
            f"near_H={len(pool_near_h)} (need 20), elsewhere={len(pool_elsewhere)} (need 74)"
        )

    pick_in_h = rng.choice(np.array(pool_in_h, dtype=np.int64), size=55, replace=False).tolist()
    pick_near_h = rng.choice(np.array(pool_near_h, dtype=np.int64), size=20, replace=False).tolist()
    pick_else = rng.choice(np.array(pool_elsewhere, dtype=np.int64), size=74, replace=False).tolist()

    statuses_in_h = rng.permutation(["NO_RESPONSE"] * 14 + ["NEED_HELP"] * 6 + ["SAFE"] * 35).tolist()
    statuses_near_h = rng.permutation(["NO_RESPONSE"] * 3 + ["NEED_HELP"] * 2 + ["SAFE"] * 15).tolist()
    statuses_else = rng.permutation(["NO_RESPONSE"] * 5 + ["SAFE"] * 69).tolist()

    sampled = (
        list(zip(pick_in_h, statuses_in_h))
        + list(zip(pick_near_h, statuses_near_h))
        + list(zip(pick_else, statuses_else))
    )

    people: list[dict[str, Any]] = [
        {
            "person_id": "P-001",
            "name": "Olena Koval",
            "age": 78,
            "vulnerability_tags": ["wheelchair", "lives_alone"],
            "walking_speed_mps": HERO_SPEED_MPS,
            "lat": chosen_hero["lat"],
            "lon": chosen_hero["lon"],
            "position_accuracy_m": 6.0,
            "checkin_status": "NO_RESPONSE",
            "checkin_channel": "none",
            "minutes_silent": HERO_SILENT_MIN,
            "synthetic": True,
        }
    ]

    name_pairs = [
        f"{fn} {sn}"
        for fn in UKR_FIRST_NAMES
        for sn in UKR_SURNAMES
        if f"{fn} {sn}" != "Olena Koval"
    ]
    chosen_names = rng.choice(np.array(name_pairs, dtype=object), size=149, replace=False).tolist()

    for p_num, ((b_idx, c_status), full_name) in enumerate(zip(sampled, chosen_names), start=2):
        age = int(rng.integers(18, 93))
        tags: list[str] = []
        if age >= 70:
            tags.append("elderly")
        if float(rng.random()) < 0.06:
            tags.append("wheelchair")
        if float(rng.random()) < 0.25:
            tags.append("lives_alone")
        if float(rng.random()) < 0.03:
            tags.append("oxygen_dependent")
        if float(rng.random()) < 0.03:
            tags.append("dialysis")
        if age < 60:
            if float(rng.random()) < 0.12:
                tags.append("child_care")
            if float(rng.random()) < 0.04:
                tags.append("aid_worker")

        speed = 1.2
        if "elderly" in tags:
            speed = min(speed, 0.8)
        if "child_care" in tags:
            speed = min(speed, 0.9)
        if "oxygen_dependent" in tags:
            speed = min(speed, 0.6)
        if "dialysis" in tags:
            speed = min(speed, 0.7)
        if "wheelchair" in tags:
            speed = min(speed, 0.5)

        if c_status == "NO_RESPONSE":
            channel = "none"
            silent_min = int(rng.integers(4, 21))
        else:
            channel = str(rng.choice(["cell_sms", "kineis", "warden"], p=[0.70, 0.15, 0.15]))
            silent_min = 0

        acc = round(float(rng.uniform(3.0, 10.0)), 1)
        people.append(
            {
                "person_id": f"P-{p_num:03d}",
                "name": str(full_name),
                "age": age,
                "vulnerability_tags": tags,
                "walking_speed_mps": speed,
                "lat": float(lats[b_idx]),
                "lon": float(lons[b_idx]),
                "position_accuracy_m": acc,
                "checkin_status": str(c_status),
                "checkin_channel": channel,
                "minutes_silent": silent_min,
                "synthetic": True,
            }
        )

    # Verify Step 7 invariants including hazard-factor dominance
    used_bldg_indices = [hero_idx] + [b for b, _ in sampled]
    if len(people) != 150 or len(set(used_bldg_indices)) != 150:
        raise RuntimeError("People count or unique building invariant violated")
    if not all(right_bank.contains(Point(p["lon"], p["lat"])) for p in people):
        raise RuntimeError("Found person outside right (city) bank polygon")
    if not all(right_bank.contains(Point(r["lon"], r["lat"])) for r in responders):
        raise RuntimeError("Found responder outside right (city) bank polygon")

    def hazard_factor_of(p: dict[str, Any]) -> float:
        pt = Point(p["lon"], p["lat"])
        if not radar_both_wgs84.is_empty and radar_both_wgs84.contains(pt):
            return 1.0
        if not terrain_wgs84.is_empty and terrain_wgs84.contains(pt):
            return 0.7
        pt_utm = gpd.GeoSeries([pt], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]
        if hazard_poly_utm.distance(pt_utm) <= NEAR_ZONE_M:
            return 0.4
        return 0.0

    hero_hf = hazard_factor_of(people[0])
    max_other_hf = max(hazard_factor_of(p) for p in people[1:])
    if hero_hf < max_other_hf:
        raise RuntimeError(
            f"Hero hazard factor ({hero_hf}) < another person's hazard factor ({max_other_hf})"
        )

    silent_in_h = sum(
        1
        for p in people
        if p["checkin_status"] == "NO_RESPONSE"
        and hazard_union_wgs84.contains(Point(p["lon"], p["lat"]))
    )
    if silent_in_h != 15:
        raise RuntimeError(f"Expected 15 NO_RESPONSE inside H, got {silent_in_h}")
    if any(
        p["minutes_silent"] >= HERO_SILENT_MIN
        for p in people[1:]
        if p["checkin_status"] == "NO_RESPONSE"
    ):
        raise RuntimeError("Found non-hero NO_RESPONSE person with minutes_silent >= 22")

    _write_json(OUT_DIR / "registered_people.json", people)

    print(
        f"[Step 7] Registry ready: responders={len(responders)}, people={len(people)} "
        f"(silent_in_H={silent_in_h}) | Hero P-001 (hf={hero_hf:.1f} >= max_other={max_other_hf:.1f}): "
        f"t_impact={chosen_hero['t_impact_min']:.1f} min, "
        f"T_evac={chosen_hero['t_evacuate_min']:.1f} min, snap={chosen_hero['snap_dist_m']:.0f} m, "
        f"unit={chosen_hero['responder_id']}, "
        f"red_blocked={chosen_hero['blocked_crossed']}, green={chosen_hero['green_len_km']:.2f} km "
        f"-> {chosen_hero['facility_id']}"
    )
    return {
        "responders": responders,
        "people": people,
        "hero_info": chosen_hero,
        "hazard_poly_utm": hazard_poly_utm,
    }


# ---------------------------------------------------------------------------
# Step 8: sector.json
# ---------------------------------------------------------------------------


def step8_sector_json(
    normal_level_m: float,
    peak_level_m: float,
    dem_source: str,
    s1_before_confirmed: str,
    s1_after_confirmed: str,
    scenario_now: str,
) -> dict[str, Any]:
    west, south, east, north = BBOX
    sector = {
        "sector_id": SECTOR_ID,
        "name": SECTOR_NAME,
        "bbox": [west, south, east, north],
        "overlay_corners": [
            [west, north],
            [east, north],
            [east, south],
            [west, south],
        ],
        "event": {
            "date": EVENT_DATE,
            "breach_time": BREACH_TIME,
            "rise_start": RISE_START,
            "peak_time": PEAK_TIME,
            "hours_to_peak": HOURS_TO_PEAK,
            "scenario_now": scenario_now,
            "normal_level_m": round(normal_level_m, 2),
            "peak_level_m": round(peak_level_m, 2),
            "dem_source": dem_source,
            "s1_before": s1_before_confirmed,
            "s1_after": s1_after_confirmed,
            "sources": SOURCES,
        },
    }
    _write_json(OUT_DIR / "sector.json", sector)
    print(
        f"[Step 8] sector.json written: scenario_now={scenario_now}, "
        f"normal_level_m={sector['event']['normal_level_m']}, "
        f"peak_level_m={sector['event']['peak_level_m']}, dem_source={dem_source}"
    )
    return sector


# ---------------------------------------------------------------------------
# Step 9: Metrics and UNOSAT reference
# ---------------------------------------------------------------------------


def step9_metrics_and_reference(
    masks: dict[str, Any],
    t_impact: np.ndarray,
    road_info: dict[str, Any],
    right_bank_utm: shapely.Geometry,
    people_info: dict[str, Any],
) -> dict[str, Any]:
    H: np.ndarray = masks["H"]
    P: np.ndarray = masks["P"]
    both_mask: np.ndarray = masks["both_mask"]
    radar_mask: np.ndarray = masks["radar_mask"]

    h_exact_utm: shapely.Geometry = masks["h_exact_utm"]
    p_utm = gpd.GeoSeries([masks["p_exact_wgs84"]], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]
    radar_both_utm = (
        gpd.GeoSeries([_polygonize_mask(both_mask | radar_mask)], crs=WGS84_CRS)
        .to_crs(METRIC_CRS)
        .iloc[0]
    )
    flooded_now_utm = (
        gpd.GeoSeries([_polygonize_mask(H & (t_impact == 0.0))], crs=WGS84_CRS)
        .to_crs(METRIC_CRS)
        .iloc[0]
    )

    h_area_m2 = float(h_exact_utm.area)
    impact_area_km2 = round(h_area_m2 / 1e6, 2)
    impact_area_city_bank_km2 = round(
        float(h_exact_utm.intersection(right_bank_utm).area) / 1e6, 2
    )
    radar_confirmed_share = round(float(radar_both_utm.area) / h_area_m2, 3)
    flooded_now_share = round(float(flooded_now_utm.area) / h_area_m2, 3)

    reference_iou: float | None = None
    reference_iou_city_bank: float | None = None
    ref_out_path = OUT_DIR / "reference_flood.geojson"
    if UNOSAT_SHP.exists():
        ref_gdf = gpd.read_file(UNOSAT_SHP)
        if ref_gdf.crs is None or ref_gdf.crs.to_epsg() != 4326:
            ref_gdf = ref_gdf.to_crs(WGS84_CRS)
        clipped = gpd.clip(ref_gdf, box(*BBOX))
        ref_polys: list[Polygon] = []
        for g in clipped.geometry.values:
            if g is not None and not g.is_empty:
                vg = g if g.is_valid else shapely.make_valid(g)
                ref_polys.extend(_extract_polygons(vg))

        ref_union_wgs84 = shapely.unary_union(ref_polys) if ref_polys else Polygon()
        ref_features: list[dict[str, Any]] = []
        if not ref_union_wgs84.is_empty:
            ref_features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "source": "UNOSAT FL20230606UKR",
                        "sensor": "ICEYE",
                        "date": "2023-06-07",
                    },
                    "geometry": _geom_to_geojson_dict(ref_union_wgs84, precision=6),
                }
            )
        _write_json(ref_out_path, {"type": "FeatureCollection", "features": ref_features})

        ref_utm = (
            gpd.GeoSeries([ref_union_wgs84], crs=WGS84_CRS).to_crs(METRIC_CRS).iloc[0]
        )
        h_minus_p_utm = h_exact_utm.difference(p_utm) if not p_utm.is_empty else h_exact_utm
        inter_m2 = float(h_minus_p_utm.intersection(ref_utm).area)
        union_m2 = float(h_minus_p_utm.union(ref_utm).area)
        reference_iou = round(inter_m2 / union_m2, 3) if union_m2 > 0 else 0.0

        h_rb = h_minus_p_utm.intersection(right_bank_utm)
        ref_rb = ref_utm.intersection(right_bank_utm)
        rb_union_m2 = float(h_rb.union(ref_rb).area)
        rb_iou = float(h_rb.intersection(ref_rb).area) / rb_union_m2 if rb_union_m2 > 0 else 0.0
        reference_iou_city_bank = round(rb_iou, 3)
        ref_km2 = float(ref_utm.area) / 1e6
        print(
            f"[Step 9] UNOSAT reference clipped: ref_area={ref_km2:.2f} km2, "
            f"IoU(both_banks)={reference_iou:.3f}, IoU(right_bank)={rb_iou:.3f}"
        )
    else:
        ref_out_path.unlink(missing_ok=True)
        print("[Step 9] UNOSAT reference shapefile not present; reference_iou=null")

    people: list[dict[str, Any]] = people_info["people"]
    responders: list[dict[str, Any]] = people_info["responders"]
    hazard_poly_utm: shapely.Geometry = people_info["hazard_poly_utm"]

    people_pts_utm = (
        gpd.GeoSeries([Point(p["lon"], p["lat"]) for p in people], crs=WGS84_CRS)
        .to_crs(METRIC_CRS)
        .to_numpy()
    )
    in_zone_mask = shapely.contains(hazard_poly_utm, people_pts_utm) | (
        shapely.distance(hazard_poly_utm, people_pts_utm) <= NEAR_ZONE_M
    )
    people_in_zone = int(np.count_nonzero(in_zone_mask))
    verified_units = sum(1 for r in responders if r["osnma_status"] == "AUTHENTICATED")

    metrics = {
        "impact_area_km2": impact_area_km2,
        "radar_confirmed_share": radar_confirmed_share,
        "reference_name": REFERENCE_NAME,
        "reference_iou": reference_iou,
        "reference_iou_city_bank": reference_iou_city_bank,
        "people_in_zone": people_in_zone,
        "unreachable_high_priority": None,
        "verified_units": verified_units,
        "impact_area_city_bank_km2": impact_area_city_bank_km2,
        "flooded_now_share": flooded_now_share,
        "blocked_roads_count": road_info["blocked_roads_count"],
        "blocked_roads_km": road_info["blocked_roads_km"],
        "radar_recall_city_bank": round(float(masks["radar_recall_city_bank"]), 3),
    }
    _write_json(OUT_DIR / "metrics.json", metrics)
    print(f"[Step 9] metrics.json written: {json.dumps(metrics)}")
    return metrics


# ---------------------------------------------------------------------------
# Step 10: Quick-look image for visual inspection
# ---------------------------------------------------------------------------


def step10_quicklook(
    G: nx.MultiDiGraph,
    after: np.ndarray,
    masks: dict[str, Any],
    t_impact: np.ndarray,
    road_info: dict[str, Any],
    people_info: dict[str, Any],
) -> Path:
    grey = (
        np.clip((np.nan_to_num(after, nan=-25.0) + 25.0) / 25.0 * 255.0, 0.0, 255.0)
        .round()
        .astype(np.float32)
    )
    r_ch = grey.copy()
    g_ch = grey.copy()
    b_ch = grey.copy()

    H: np.ndarray = masks["H"]
    radar_or_both = masks["both_mask"] | masks["radar_mask"]
    terrain_only = masks["terrain_mask"]
    flooded_now = H & (t_impact == 0.0)

    def blend(mask: np.ndarray, color: tuple[float, float, float], alpha: float) -> None:
        r_ch[mask] = (1.0 - alpha) * r_ch[mask] + alpha * color[0]
        g_ch[mask] = (1.0 - alpha) * g_ch[mask] + alpha * color[1]
        b_ch[mask] = (1.0 - alpha) * b_ch[mask] + alpha * color[2]

    blend(radar_or_both & (~flooded_now), (235.0, 55.0, 55.0), 0.55)
    blend(radar_or_both & flooded_now, (150.0, 15.0, 20.0), 0.70)
    blend(terrain_only & (~flooded_now), (245.0, 155.0, 35.0), 0.50)
    blend(terrain_only & flooded_now, (175.0, 90.0, 10.0), 0.65)

    edges_gdf: gpd.GeoDataFrame = road_info["edges_gdf"]
    blocked_geoms = [edges_gdf.loc[k, "geometry"] for k in road_info["blocked_keys"]]
    if blocked_geoms:
        blocked_px = rf.rasterize(
            [(g, 1) for g in blocked_geoms],
            out_shape=(HEIGHT, WIDTH),
            transform=GRID_TRANSFORM,
            all_touched=True,
            dtype="uint8",
        ).astype(bool)
        r_ch[blocked_px] = 255.0
        g_ch[blocked_px] = 0.0
        b_ch[blocked_px] = 255.0

    hero_info = people_info["hero_info"]
    red_coords = _path_linestring_coords(G, hero_info["red_nodes"])
    green_coords = _path_linestring_coords(G, hero_info["green_nodes"])

    if len(green_coords) >= 2:
        green_px = rf.rasterize(
            [(LineString(green_coords), 1)],
            out_shape=(HEIGHT, WIDTH),
            transform=GRID_TRANSFORM,
            all_touched=True,
            dtype="uint8",
        ).astype(bool)
        green_thick = ndimage.binary_dilation(green_px, structure=STRUCT3X3)
        r_ch[green_thick] = 30.0
        g_ch[green_thick] = 245.0
        b_ch[green_thick] = 110.0

    if len(red_coords) >= 2:
        red_px = rf.rasterize(
            [(LineString(red_coords), 1)],
            out_shape=(HEIGHT, WIDTH),
            transform=GRID_TRANSFORM,
            all_touched=True,
            dtype="uint8",
        ).astype(bool)
        r_ch[red_px] = 255.0
        g_ch[red_px] = 80.0
        b_ch[red_px] = 80.0

    def stamp_dot(lon: float, lat: float, rad: int, color: tuple[float, float, float]) -> None:
        rr, cc = rt.rowcol(GRID_TRANSFORM, lon, lat)
        r0, r1 = max(0, int(rr) - rad), min(HEIGHT, int(rr) + rad + 1)
        c0, c1 = max(0, int(cc) - rad), min(WIDTH, int(cc) + rad + 1)
        r_ch[r0:r1, c0:c1] = color[0]
        g_ch[r0:r1, c0:c1] = color[1]
        b_ch[r0:r1, c0:c1] = color[2]

    for p in people_info["people"][1:]:
        stamp_dot(p["lon"], p["lat"], 2, (80.0, 225.0, 255.0))
    stamp_dot(hero_info["lon"], hero_info["lat"], 5, (255.0, 240.0, 0.0))

    rgb = np.stack(
        [
            np.clip(r_ch, 0, 255).round().astype(np.uint8),
            np.clip(g_ch, 0, 255).round().astype(np.uint8),
            np.clip(b_ch, 0, 255).round().astype(np.uint8),
        ],
        axis=0,
    )
    out_quicklook = RAW_DIR / "debug_quicklook.png"
    with rasterio.open(
        out_quicklook,
        "w",
        driver="PNG",
        width=WIDTH,
        height=HEIGHT,
        count=3,
        dtype="uint8",
    ) as dst:
        dst.write(rgb)
    _clean_aux_xml(RAW_DIR)
    print(f"[Step 10] Quick-look saved: {out_quicklook}")
    return out_quicklook


# ---------------------------------------------------------------------------
# Step 11: Agent evidence rasters (s1_vv_db.tif, urban_mask.tif, dem_spill.tif)
# ---------------------------------------------------------------------------


def step11_evidence_rasters(
    before: np.ndarray,
    after: np.ndarray,
    dem: np.ndarray,
    masks: dict[str, Any],
    buildings_gdf: gpd.GeoDataFrame,
) -> None:
    def to_int16_scaled(arr: np.ndarray) -> np.ndarray:
        finite = np.isfinite(arr)
        scaled = np.where(finite, np.round(arr * 100.0), -32768.0)
        clipped = np.where(finite, np.clip(scaled, -32767.0, 32767.0), -32768.0)
        return clipped.astype(np.int16)

    s1_b1 = to_int16_scaled(before)
    s1_b2 = to_int16_scaled(after)
    s1_out = OUT_DIR / "s1_vv_db.tif"
    with rasterio.open(
        s1_out,
        "w",
        driver="GTiff",
        width=WIDTH,
        height=HEIGHT,
        count=2,
        dtype="int16",
        crs=CRS.from_string(WGS84_CRS),
        transform=GRID_TRANSFORM,
        nodata=-32768,
        compress="deflate",
    ) as dst:
        dst.write(s1_b1, 1)
        dst.write(s1_b2, 2)

    bldg_buf_wgs84 = (
        buildings_gdf.to_crs(METRIC_CRS).geometry.buffer(10.0).to_crs(WGS84_CRS)
    )
    bldg_shapes = [(geom, 1) for geom in bldg_buf_wgs84 if geom is not None and not geom.is_empty]
    urban_mask = rf.rasterize(
        bldg_shapes,
        out_shape=(HEIGHT, WIDTH),
        transform=GRID_TRANSFORM,
        fill=0,
        dtype="uint8",
    )
    urban_out = OUT_DIR / "urban_mask.tif"
    with rasterio.open(
        urban_out,
        "w",
        driver="GTiff",
        width=WIDTH,
        height=HEIGHT,
        count=1,
        dtype="uint8",
        crs=CRS.from_string(WGS84_CRS),
        transform=GRID_TRANSFORM,
        compress="deflate",
    ) as dst:
        dst.write(urban_mask, 1)

    dem_b1 = to_int16_scaled(dem)
    spill_b2 = to_int16_scaled(masks["e"])
    dem_spill_out = OUT_DIR / "dem_spill.tif"
    with rasterio.open(
        dem_spill_out,
        "w",
        driver="GTiff",
        width=WIDTH,
        height=HEIGHT,
        count=2,
        dtype="int16",
        crs=CRS.from_string(WGS84_CRS),
        transform=GRID_TRANSFORM,
        nodata=-32768,
        compress="deflate",
    ) as dst:
        dst.write(dem_b1, 1)
        dst.write(spill_b2, 2)

    _clean_aux_xml(OUT_DIR)
    urban_share = float(np.mean(urban_mask == 1))
    print(
        f"[Step 11] Evidence rasters written: s1_vv_db.tif ({s1_out.stat().st_size / 1e6:.2f} MB), "
        f"urban_mask.tif ({urban_out.stat().st_size / 1e6:.2f} MB, urban_share={urban_share:.3f}), "
        f"dem_spill.tif ({dem_spill_out.stat().st_size / 1e6:.2f} MB)"
    )


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Kherson offline crisis dataset.")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore raw caches in backend/data/raw/kherson/ and re-download.",
    )
    parser.add_argument(
        "--scenario-now",
        default=None,
        help="Override the hourly scenario_now search with an explicit ISO8601 timestamp.",
    )
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    before, after, dem, s1_before_ts, s1_after_ts, dem_source = step1_fetch_rasters(
        args.refresh
    )
    G, G_proj, buildings_gdf, facilities_gdf, dnipro_gdf = step2_fetch_osm(args.refresh)
    right_bank = step3_right_bank(dnipro_gdf)
    masks = step4_masks_and_evac_dist(before, after, dem, right_bank)

    chosen_scenario_now, _, eval_road, precomp = search_scenario_and_hero(
        G, G_proj, buildings_gdf, facilities_gdf, right_bank, masks, args.scenario_now
    )
    t_impact, _ = step5_time_to_impact(masks, chosen_scenario_now)
    road_info = step6_roads_and_facilities(precomp["edges_gdf"], masks, eval_road)
    people_info = step7_finalize_people_and_responders(right_bank, masks, precomp)
    step8_sector_json(
        masks["normal_level_m"],
        masks["peak_level_m"],
        dem_source,
        s1_before_ts,
        s1_after_ts,
        chosen_scenario_now,
    )
    step9_metrics_and_reference(
        masks, t_impact, road_info, precomp["right_bank_utm"], people_info
    )
    step10_quicklook(G, after, masks, t_impact, road_info, people_info)
    step11_evidence_rasters(before, after, dem, masks, buildings_gdf)
    _clean_aux_xml(OUT_DIR)


if __name__ == "__main__":
    main()
