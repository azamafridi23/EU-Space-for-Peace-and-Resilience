# Phase 1 Implementation Guide: Offline Seed Pipeline (Kherson)

> **Audience:** an AI coding agent implementing Phase 1 in this repository. Your changes will be reviewed against this guide, `docs/1_mvp_specification.md` (the spec) and `AGENTS.md`.

## 0. Before you start

1. Read `AGENTS.md`, then all of `docs/1_mvp_specification.md`, focusing on §4, §6, §8, §9, §10 and §15. Then read `backend/scripts/verify_kherson_flood.py`: it already handles CDSE auth and Process API calls, so reuse its approach.
2. The **non-negotiables in `AGENTS.md` apply**: no fabricated APIs or results, touch only what Phase 1 needs, stop and report when something is ambiguous.
3. **Never print, log or write the CDSE credentials.** Load them from `.env` (`client_id`, `client_secret`) with `python-dotenv`.
4. Library APIs: the versions are pinned (`osmnx 2.2.0`, `geopandas 1.2.0`, `rasterio 1.5.2`). Check signatures with `help()` / `uv run python -c ...` before relying on them. osmnx 2.x uses `bbox=(west, south, east, north)`.
5. Add the one missing dependency: `uv add scipy` (used for `ndimage` morphology/labelling and for osmnx's nearest-node lookup on a projected graph). Add nothing else unless it's strictly needed. If you do, say why in your report.

## 1. Goal and deliverables

Implement `backend/scripts/seed_kherson.py`. One command, `uv run python backend/scripts/seed_kherson.py`, must produce every file the backend needs, in `backend/data/kherson/`:

| File | Content |
| :--- | :--- |
| `sector.json` | Spec §8 schema, with `normal_level_m`, `peak_level_m` and scene timestamps filled |
| `s1_before.png`, `s1_after.png` | Grey-scale VV overlays (RGBA, NaN → transparent), corners = `sector.json.overlay_corners` |
| `hazard.geojson` | Polygons with `evidence` ∈ `radar`/`terrain`/`both` and `t_impact_min` (EPSG:4326) |
| `t_impact.tif` | Float32 GeoTIFF on the S1 grid; minutes after `scenario_now`; nodata `-1` outside the hazard; DEFLATE compressed |
| `evac_dist_m.tif` | Float32 GeoTIFF on the S1 grid; straight-line metres to mainland safe ground (spec §9); DEFLATE compressed |
| `roads.graphml` | OSM drive graph (EPSG:4326, unprojected) |
| `blocked_roads.geojson` | LineStrings of edges flooded at `scenario_now`: `{u, v, key, t_flood_min: 0}` |
| `facilities.geojson` | Points (schema in §5 step 6) |
| `registered_people.json` | 150 synthetic people (spec §8 schema) |
| `responders.json` | 8 synthetic responders (spec §8 schema) |
| `metrics.json` | Spec §8 keys plus the extras in §5 step 9 |
| `reference_flood.geojson` | **Only if** a UNOSAT file exists locally (see step 9) |

Also deliver:
- `backend/tests/test_seed_data.py`: fast, offline checks on the committed outputs (§6).
- Doc updates (§7).

Raw downloads and caches go in `backend/data/raw/` (git-ignored), never in `kherson/`.

## 2. Fixed decisions (do not re-decide)

These are settled; the spec references are where they come from.

| Topic | Decision |
| :--- | :--- |
| Grid | Process API with `bbox = [32.55, 46.58, 32.70, 46.68]` (EPSG:4326), `width=1150`, `height=1110` (~10 m). Every raster (S1, DEM, masks, `t_impact.tif`) uses this exact grid/transform |
| Metric work | Areas and distances in **EPSG:32636** (UTM 36N). Never compute km² or metres in degrees |
| S1 scenes | Pinned (§4): before `2023-05-28T15:36:57Z`, after `2023-06-09T15:36:57Z`. Use a narrow `timeRange` (e.g. ±45 min around each timestamp), `acquisitionMode: IW`, `polarization: DV`, `backCoeff: SIGMA0_ELLIPSOID`, `orthorectify: true`, VV in dB as in the verify script. Confirm each timestamp with the CDSE Catalog API (`https://sh.dataspace.copernicus.eu/api/v1/catalog/1.0.0/search`) and write the confirmed values to `sector.json` |
| DEM | **Updated 27 Nov 2026, see spec §4.** CDSE refuses `COPERNICUS_30` for our account (403), and its default is GLO-90. Instead:<br>1. Read the native GLO-30 COG from the public AWS Open Data mirror (no credentials): `https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N46_00_E032_00_DEM/Copernicus_DSM_COG_10_N46_00_E032_00_DEM.tif`.<br>2. Cache the bbox window as `backend/data/raw/kherson/dem_glo30_native.tif`.<br>3. `rasterio.warp.reproject` it with `Resampling.bilinear` onto the fixed S1 grid.<br>The tile is EPSG:4326 float32 with nodata unset, so treat NaN as nodata. **Only** if the mirror is unreachable, fall back to CDSE `{"type": "dem", "dataFilter": {"demInstance": "COPERNICUS_90"}, "processing": {"upsampling": "BILINEAR"}}`, log `DEM source = GLO-90 (fallback)`, and record the source in `sector.json` |
| Water rule | `VV < -18 dB` |
| Time model | Spec §4/§8: `rise_start 2023-06-06T04:00+03:00`, `peak_time 2023-06-08T03:00+03:00` (47 h), `scenario_now 2023-06-06T12:00+03:00` (default; see step 7 for tuning) |
| Blocked roads | Option (a): an edge is blocked iff it intersects a hazard cell with `t_impact_min == 0` at `scenario_now` |
| Permanent water | The river/channels from the *before* scene are **not** hazard, so bridges aren't blocked just for crossing the river |
| Determinism | `numpy.random.default_rng(42)`; same inputs → byte-identical JSON outputs |

## 3. Clarifications this guide adds to the spec

Apply these to the spec in the same change (small edits to §6, §8, §10). They keep Phase 1 and Phase 2 consistent.

1. **Connectivity and timing via "spill level" (priority-flood).** A cell floods when the water level reaches the *lowest ridge on its path from the river*, not just its own elevation. Compute a per-cell spill level `e` once (step 4). Then "connected to the river and below level L" is simply `e <= L`, and timing uses `e` instead of raw DEM.
2. **Nearest responder** = shortest **safe-graph** path length (blocked edges removed) from the responder's node to the person's node. Candidates: `status == AVAILABLE`, `osnma_status == AUTHENTICATED`, and `type != "boat"` (boats are not road-routed; they're the fallback for "No safe road route — boat unit needed"). Phase 2's `router.py` must use the same definition.
3. **`registered_people.json` stores the scripted check-in outcome** (`checkin_status`, `checkin_channel`, `minutes_silent`). The backend shows everyone as `NOT_ASKED` until `POST /api/checkin` (Phase 2).
4. **Hero ranks #1 by construction (dominance):**
   - `P-001` has the maximum value of every triage factor: a hazard factor ≥ every other person's (in practice `terrain` = 0.7, since no right-bank residential centroid is in `R`), `wheelchair` (Phase 2 must give it vulnerability 1.0), `NO_RESPONSE`, survivability gap, and `minutes_silent = 22`.
   - Every other `NO_RESPONSE` person has `minutes_silent` in `[4, 20]`.
   - So she outranks everyone under any positive weights, without Phase 1 needing triage code.
5. **Small dry holes (< 0.5 ha) inside the hazard are filled** during cleaning. They're DEM/radar noise, and leaving them would give misleading "nearest point outside the hazard" results for `T_evacuate`.
6. **`facilities.geojson` schema** and the **extra `metrics.json` keys** in §5 steps 6 and 9.

## 4. Script structure

A single file `backend/scripts/seed_kherson.py`:
- constants at the top (bbox, grid, scene times, event times, thresholds, `RNG_SEED`);
- one function per step below, and a `main()` that runs them in order;
- a concise log line per step with its key numbers.

CLI:
- `--refresh`: ignore the caches in `backend/data/raw/` and re-download;
- `--scenario-now ISO8601`: override the default.

Cache every network result in `backend/data/raw/kherson/`:
- S1 before/after and DEM GeoTIFFs;
- `catalog.json`;
- `osm_drive.graphml`;
- `osm_buildings.gpkg`, `osm_facilities.gpkg`, `osm_dnipro.gpkg`.

A second run with warm caches must make **no network calls**. Writing PNGs with rasterio creates `*.aux.xml` sidecars: set `GDAL_PAM_ENABLED=NO` or delete them so they don't end up in `kherson/`.

## 5. Steps (each has a verification check)

### Step 1: Fetch rasters
1. Get the S1 before/after VV (dB, float32, NaN nodata) and the DEM as GeoTIFFs on the fixed grid.
2. Write `s1_before.png` and `s1_after.png`: scale dB −25…0 → 0…255 grey, alpha 0 where NaN.
3. Confirm the scene datetimes via the Catalog API.

**Verify:**
- the raster transform equals the bbox grid;
- valid fraction > 0.9 for both scenes;
- DEM range is plausible (roughly −5…80 m) with no all-NaN rows;
- the DEM source is logged (`GLO-30 (AWS mirror)`, or `GLO-90 (CDSE fallback)`) and written to `sector.json` `event.dem_source`;
- on the S1 grid the DEM's median is ~2.3 m and its max ~68 m (values from a GLO-30 check on 27 Nov 2026).

### Step 2: OSM inputs (one fetch each, cached)
- **Drive graph:** `ox.graph_from_bbox(bbox=(32.55, 46.58, 32.70, 46.68), network_type="drive")`, then keep the largest strongly connected component.
- **Buildings:** `features_from_bbox(..., tags={"building": True})` → polygons only. "Residential" = all buildings **except** these `building` values: `industrial, commercial, retail, warehouse, church, cathedral, chapel, mosque, synagogue, school, university, kindergarten, hospital, garage, garages, shed, roof, hut, service, transformer_tower, construction, ruins`.
- **Facilities:** `tags={"amenity": ["hospital", "clinic", "school"]}`. Do **not** use `amenity=shelter`: in OSM it's mostly bus or picnic shelters.
- **Dnipro main channel:** `tags={"waterway": "river"}`, filtered to `name` containing `Дніпро` (or `name:en == "Dnipro"`).

**Verify:** print the counts. The graph must be non-empty and the Dnipro line found. Write a projected copy of the graph in memory (`ox.project_graph(G, to_crs="EPSG:32636")`) for all distance work, but save `roads.graphml` unprojected.

### Step 3: Right (city) bank polygon
1. Line-merge the Dnipro geometry and extend both ends straight to the bbox edges.
2. Split the bbox polygon with it (`shapely.ops.split`).
3. The **right bank** is the part containing Kherson city centre (approx. lon 32.617, lat 46.635).

Save it as `backend/data/raw/kherson/city_bank.geojson` (debug only). If the split doesn't produce exactly 2 parts, **stop and report** rather than hand-drawing a line. A possible fallback for the user to approve: UNOSAT's `WV3_20230607_AreaOfInterest_KhersonCityBoundary.shp` (in the same folder as the step 9 reference).

**Verify:** the city centre, Korabel/Ostriv districts and the port area are on the right bank; Oleshky/Hola Prystan are not.

### Step 4: Masks, spill level, calibration
1. **Permanent water** `P`:
   - start from `before < -18` (valid pixels);
   - apply `binary_opening` (3×3);
   - keep connected components ≥ 5 ha (in pixels: use the UTM pixel area ≈ 100 m², compute it, don't hard-code it).
2. **Radar new water** `R`:
   - start from `(after < -18) & (before >= -18)` (valid pixels);
   - apply `binary_opening` (3×3);
   - remove components < 0.5 ha.
3. **Spill level `e`** (priority-flood, 4-connected; Python `heapq` is fine for ~1.3 M cells):
   ```python
   # seeds: all P pixels at e = normal_level; dem NaN -> not floodable (inf) unless seed
   e = np.full(dem.shape, np.inf); heap = []
   for i in seed_indices: e[i] = normal_level; heap.append((normal_level, i))
   heapq.heapify(heap)
   while heap:
       z, i = heapq.heappop(heap)
       if z > e[i]: continue
       for n in neighbours4(i):
           zn = max(dem[n], z)          # dem[n] = inf if NaN
           if zn < e[n]: e[n] = zn; heapq.heappush(heap, (zn, n))
   ```
   `normal_level_m` = median DEM over `P`, computed before the flood fill.
4. **~~Calibrate `peak_level_m`~~ (SUPERSEDED 27 Nov 2026).** Use `peak_level_m = normal_level_m + 5.37` (gauge rise; spec §6.3). Do not run the IoU search to choose the level. Instead compute and log:
   - `radar_recall_city_bank` (cleaned right-bank `R` with `e <= peak`);
   - the city-bank area with `e <= peak` (excluding `P`).

   Optionally log the ICEYE 7 June right-bank flood area next to it as a sanity line, never to choose anything. The old instructions below are kept only for the record:
   - For `L` from `normal_level_m` to `normal_level_m + 12 m` in steps of `0.05 m`, compute the IoU between `(e <= L) & ~P` and `R`.
   - Evaluate only over **open pixels**: valid, not `P`, and not within 10 m of an OSM building (rasterise the buffered buildings).
   - Pick the arg-max as `peak_level_m` and record the IoU as `terrain_calibration_iou`.
   - Log the IoU curve's peak and its neighbours.
5. **Evidence:**
   - `below = (e <= peak_level_m) & ~P`;
   - `T` = `below & ~R`, then `binary_closing` (3×3), then remove components < 0.5 ha;
   - hazard `H = R | T`; fill holes < 0.5 ha (e.g. `rasterio.features.sieve` on the `uint8` mask, or label `~H` and fill small components);
   - per pixel: `both = H & R & below`, `radar = H & R & ~below`, `terrain = H & ~R`.

**Verify:**
- Log the raw and cleaned new-water km² (both banks and right bank). Spec §4's pinned-pair baseline is 18.2 / 2.4 km² raw. **If raw differs by more than 25 %, stop and report.** Update the `AGENTS.md` "Verified data facts" line with your run's numbers.
- `radar_recall_city_bank` is reported. Spot check: ~1.0 at the gauge level.
- `peak_level_m > normal_level_m`.

### Step 5: Time to impact
Hours after `rise_start` at which a cell floods: `t_cell_h = 47 × clip((e − normal) / (peak − normal), 0, 1)`.

`t_impact_min = max(0, (rise_start + t_cell_h − scenario_now) in minutes)` for hazard pixels:
- `e <= normal` → 0;
- hazard pixels with `e > peak_level_m` (radar-only) → minutes from `scenario_now` to `peak_time`.

Write `t_impact.tif` (nodata −1 outside `H`).

Polygonise the evidence classes:
1. Label connected regions per class (`ndimage.label`).
2. Take the min `t_impact` per label (`ndimage.minimum`).
3. Run `rasterio.features.shapes` on the label raster.
4. Simplify by ~0.0001° (topology-preserving).
5. Write `hazard.geojson` with `{evidence, t_impact_min}`, coordinates rounded to 6 decimals, and `t_impact_min` rounded to 1 decimal.

**Verify:**
- `t_impact` ≥ 0 everywhere in `H`;
- there are some 0 values (flooded now) and some > 0;
- log the % of hazard area flooded at `scenario_now`;
- no hazard polygon has an invalid geometry.

### Step 6: Roads and facilities
- **Blocked roads:**
  1. Polygonise `H & (t_impact == 0)`.
  2. Spatially join the graph edges (`ox.graph_to_gdfs`, which fills missing geometries) with predicate `intersects`.
  3. Write `blocked_roads.geojson` with `{u, v, key, t_flood_min: 0}`.
- **Facilities:** amenity features on the right bank whose centroid is **outside `H` buffered by 100 m**, snapped to a graph node that has at least one non-blocked incident edge. Properties: `{"facility_id": "F-01", "name": <OSM name or "Unnamed <type>">, "type": "hospital"|"clinic"|"school", "osm_id": "...", "source": "OSM", "status_verified": false}`. Schools stand in for shelters; the UI will say "school (assumed shelter)". Sort `facility_id` by type (hospital first), then by `osm_id`.

**Verify:**
- blocked-edge count and km are logged and > 0;
- no blocked edge lies only on permanent water;
- ≥ 1 hospital/clinic and ≥ 1 school remain.

### Step 7: Responders, hero, people
**Responders** (8, spec §8 schema, `synthetic: true`, all `AVAILABLE`):
- **Candidate nodes:** right bank, ≥ 50 m outside `H`, in the largest strongly connected component of the safe graph.
- **Placement:**
  - `R-01`–`R-03` `ambulance`: nodes nearest the 3 hospitals/clinics closest to the hazard;
  - `R-04`, `R-05` `boat`: candidate nodes nearest the hazard edge;
  - `R-06`, `R-07` `warden`: rng-chosen candidates;
  - `R-08` `ngo_team`: node nearest a school.
- **OSNMA:** `R-03` = `FAILED`, `R-07` = `UNAVAILABLE`, all others `AUTHENTICATED`.
- **Position accuracy:** HAS-equipped vehicles (ambulance, boat) `0.3` m; wardens and NGO teams on handheld receivers `3.0`–`5.0` m.
- **`kineis_iot_online`:** `true` except `R-07`.
- **Coordinates:** the snapped node's lon/lat.

**Hero `P-001`** (Olena Koval, 78, `["wheelchair", "lives_alone"]`, 0.45 m/s, accuracy 6.0, `NO_RESPONSE`, `none`, 22 min):
1. **Candidates:** residential buildings on the right bank whose centroid pixel is in `H` (any evidence; spec §6.7) and `10 <= t_impact <= 60` (widened from 15–45 on 27 Nov 2026), with the building ≤ 100 m from its nearest drive-graph node. Assert that the hero's hazard factor is ≥ every other person's (radar/both = 1.0, terrain = 0.7, near-zone = 0.4, otherwise 0).
2. **`T_evacuate`** = `evac_dist_m.tif` at the centroid ÷ 0.45 m/s ÷ 60. Keep candidates with `T_evacuate > t_impact`. To build `evac_dist_m.tif`:
   - safe = the largest 4-connected component of `~H & ~P & valid` within the right bank;
   - `scipy.ndimage.distance_transform_edt(~safe, sampling=(pixel_height_m, pixel_width_m))`;
   - restrict to the right bank.

   Dry islands inside `H` and the river edge are **not** safe ground (spec §9).
3. For each candidate (in a deterministic order: `t_impact` then `osm_id`):
   - snap it to the nearest node;
   - find the nearest responder (§3 item 2);
   - **red** = shortest path by `length` on the full graph, responder → person, and count blocked edges on it (for each consecutive node pair use the min-length parallel edge key);
   - **green** = safe-graph path responder → person → nearest facility (by safe-graph distance from the person).
   - Accept the first candidate where red crosses ≥ 1 blocked edge and green exists.
4. **`scenario_now` search (updated 27 Nov 2026):** run steps 5–7 for each whole hour from `2023-06-06T08:00+03:00` to `2023-06-07T09:00+03:00`, and use the **earliest** hour where a hero passes. Log each hour's candidate counts after each filter. Write the chosen value to `sector.json`. If no hour passes, **stop and report**. Don't loosen any other rule. `--scenario-now` overrides the search for debugging only.

**Other 149 people** (one per building, no building reused, hero's building excluded, all on the right bank):

| Group | Count | `NO_RESPONSE` | `NEED_HELP` | `SAFE` |
| :--- | :--- | :--- | :--- | :--- |
| Centroid in `H` | 55 | 14 (so 15 silent in `H` with the hero) | 6 | 35 |
| Within 300 m of `H` (near-zone) | 20 | 3 | 2 | 15 |
| Elsewhere on the right bank | 74 | 5 | 0 | 69 |

- **Check-in fields:**
  - `NO_RESPONSE`: channel `none`, `minutes_silent` = rng integer in `[4, 20]`;
  - replies: `minutes_silent` 0, channel `cell_sms` 70 % / `kineis` 15 % / `warden` 15 %.
- **Age** 18–92. Tags are drawn from age: `elderly` if ≥ 70; then independent draws for `wheelchair` 6 %, `lives_alone` 25 %, `oxygen_dependent` 3 %, `dialysis` 3 %, `child_care` 12 % (age < 60 only), `aid_worker` 4 % (age < 60 only).
- **Walking speed (m/s):** the minimum that applies of: 1.2 base, `elderly` 0.8, `child_care` 0.9, `oxygen_dependent` 0.6, `dialysis` 0.7, `wheelchair` 0.5. Only the hero has 0.45.
- **Accuracy** = rng in `[3.0, 10.0]` m, rounded to 0.1.
- **Names:** synthetic, from short Ukrainian first-name and surname lists.
- **IDs:** `P-002`…`P-150`.
- Every person has `synthetic: true`.

**Verify:**
- 150 people, unique ids and buildings, all on the right bank;
- 15 `NO_RESPONSE` inside `H`;
- the hero passes all the checks above;
- no other `NO_RESPONSE` person has `minutes_silent >= 22`.

### Step 8: `sector.json`
Spec §8 schema:
- `overlay_corners` = TL, TR, BR, BL of the bbox;
- `event` gets the computed `normal_level_m` / `peak_level_m` (2 decimals), the confirmed scene timestamps and the final `scenario_now`;
- keep the `sources` list from the spec.

### Step 9: Metrics and reference
- **`reference_flood.geojson` / `reference_iou`:**
  - **Reference file:** exactly `backend/data/raw/unosat/FL20230606UKR_SHP/ICEYE_20230607_FloodExtent_KhersonskaOblast_UKR.shp` (spec §4). The folder has 60+ layers, so read only this one. Don't glob, and don't swap in a different layer.
  - **If it exists:** clip it to the bbox, then write it as `reference_flood.geojson` (EPSG:4326, coordinates rounded to 6 decimals, `{"source": "UNOSAT FL20230606UKR", "sensor": "ICEYE", "date": "2023-06-07"}`). Set `reference_iou` = IoU(`H` minus permanent water, reference) in UTM, and also log the IoU on the right bank only.
  - **If it's missing:** `reference_iou: null` and no file. **Do not download it** (the user places it), and don't fabricate it.
  - Expect a modest IoU: the reference is near the crest (spec §15). **Never use the reference to calibrate anything.**
- **`metrics.json`:** the spec keys plus the extras below. Round km² to 2 decimals and shares to 3.

  | Key | Value |
  | :--- | :--- |
  | `impact_area_km2` | Area of `H`, both banks |
  | `radar_confirmed_share` | Area of (`radar` + `both`) ÷ area of `H` |
  | `people_in_zone` | People in `H` or within 300 m of it |
  | `unreachable_high_priority` | `null` (computed by the backend in Phase 2) |
  | `verified_units` | Count of responders with `AUTHENTICATED` |
  | extra: `impact_area_city_bank_km2` | Area of `H` on the right bank |
  | extra: `flooded_now_share` | Share of `H` with `t_impact == 0` |
  | extra: `blocked_roads_count`, `blocked_roads_km` | From step 6 |
  | extra: `radar_recall_city_bank` | From step 4 (replaces `terrain_calibration_iou`) |

### Step 10: Quick-look image for a human check
Write `backend/data/raw/kherson/debug_quicklook.png` (rasterio only; no matplotlib):
- the after-scene grey as background;
- `radar`/`both` in red, `terrain` in orange, flooded-now darker;
- blocked roads rasterised in magenta;
- people as small dots, the hero and her red/green routes highlighted (rasterise the route lines).

Report its path. The user checks it by eye: the hazard should sit along the Dnipro's low-lying districts, and the blocked roads should look plausible.

## 6. Tests: `backend/tests/test_seed_data.py`

Offline, fast (< 10 s), and reading only `backend/data/kherson/`. Check that:
1. all required files exist, and every JSON or GeoJSON file parses;
2. `sector.json` has every §8 key, and `normal_level_m < peak_level_m`;
3. every hazard feature has `evidence` ∈ {radar, terrain, both}, `t_impact_min >= 0`, and a valid geometry;
4. there are 150 people and 8 responders, all with `synthetic is True` and unique ids, and every enum value matches spec §8;
5. `P-001` is Olena Koval, 78, has `wheelchair`, is `NO_RESPONSE` with `minutes_silent == 22`, and every other `NO_RESPONSE` person has `minutes_silent < 22`;
6. **routing invariant:** load `roads.graphml`, remove blocked edges, and recompute the hero's nearest responder (§3 item 2). The red path (full graph) crosses ≥ 1 blocked edge; the green path → person → nearest facility exists, crosses 0 blocked edges and ends at a facility node;
7. `metrics.json` has all keys, numbers are non-negative, and `0 <= radar_confirmed_share <= 1`.

Keep the helpers small and local to the test. Don't create `backend/app/router.py` (Phase 2).

## 7. Docs to update (required by `AGENTS.md`)

- **`README.md`:** the seed command, a note that the first run needs network access and `.env` while later runs use the caches, `--refresh`, `--scenario-now`, the output list, and the new test.
- **`PROGRESS.md`:** tick the completed Phase 1 items, update "Current Phase" / "Next Up", add a Changelog entry with the key numbers.
- **`AGENTS.md`:** update "Verified data facts" only if step 4's re-check changes the numbers (give the new values and the date).
- **Spec:** the §3 clarifications.
- **`docs/3_phase1_seed_pipeline.md`:** an explainer in the same format as `docs/2_phase0_scaffolding.md`, using **only numbers from the actual run**. Its "Honest limits" section must match spec §15.
- **File size:** check every file in `backend/data/kherson/` is < 50 MB.

## 8. Do not

- Call CDSE or Overpass from anything except the seed script, or add runtime network calls to the backend.
- Hard-code any output number (areas, shares, levels, `T_impact`, hero `T_evacuate`). Constants are inputs only.
- Place people or responders on the left bank, or write `"synthetic": false` for them.
- Use the words "EWSS check-in/ack", "spoof-proof", "AI prediction", or sub-metre accuracy for citizens, in code comments or docs.
- Start Phase 2 work: `backend/app/triage.py`, `router.py`, endpoints.
- Commit. The user commits after review.

## 9. Report back (in your final message)

1. The files created or changed.
2. The full log of a clean run with key numbers:
   - new-water km², raw and cleaned (both banks and right bank), vs. the spec's 18.2 / 2.4 raw;
   - `normal_level_m`, `peak_level_m`, `radar_recall_city_bank`, the city-bank area below the peak, and the chosen `scenario_now` with the per-hour search log;
   - flooded-now share;
   - blocked-road count and km;
   - facility counts;
   - hero `t_impact`, `T_evacuate`, responder id, red blocked-edge count, green length;
   - all of `metrics.json`.
3. The timings of a warm-cache run (it must make no network calls).
4. `uv run pytest backend/tests` output.
5. Any deviation from this guide and why, plus anything you were unsure about.
6. A suggested commit message (ending with the project's attribution line).
