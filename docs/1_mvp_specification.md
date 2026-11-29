# LIFELINE EU: MVP Specification

> Read `0_project_description.md` first for the what and why. This file defines **exactly what to build** for the 48-hour demo.

## 1. Goal

A **3-minute live demo** of one complete loop on a real disaster: **hazard map → ranked rescue queue → red vs. green route**, driven by an operator in a 4-step web console. Reliability beats breadth: every on-screen element must work every time.

## 2. Hard Rules (Do Not Break)

1. **One sector only:** Kherson after the Kakhovka dam breach. No sector switcher.
2. **Precompute all satellite processing offline.** A seed script writes static files; the backend only loads them and runs triage and routing. **No live Copernicus/CDSE calls while the app runs.**
3. **No hard-coded metrics.** Every number in the UI (area, percentages, counts, ETAs) comes from computed data. If a value is missing, hide it rather than inventing it.
4. **Synthetic people data**, labelled "SYNTHETIC" in the UI and marked `"synthetic": true` in the data.
5. **Galileo is simulated** and must be described accurately in labels and copy:
   - EWSS *broadcasts the warning* (one-way). Never "EWSS check-in" or "EWSS acknowledgement". Replies come via `cell_sms`, `kineis` or `warden`.
   - OSNMA status belongs to **responder/convoy receivers** only and is shown as a trust signal. Never "spoof-proof".
   - Citizens' positions show a **3–10 m** accuracy radius. Never "±0.2 m HAS" for citizens.
6. **Explainable triage:** every score comes with its per-factor breakdown. Call it a "priority score", not "AI prediction".

## 3. Scope

| Tier | Items |
| :--- | :--- |
| **MUST** | Warning button; precomputed hazard scan with evidence tags; triage queue with survivability gap; red vs. green routing; 4-step operator flow; computed KPIs |
| **SHOULD** | Simple citizen phone card (reply Safe / Need Help / Signal lost → live re-score); `POST /api/citizen-status` |
| **STRETCH** (max one) | AI agent layer: Alert Verification Agent → Operator Gate 1 → Supervisor Agent + Flood Response Specialist → Operator Gate 2, with deterministic tools and rule-based fallbacks |
| **OUT** | Second sector; live satellite calls; real SMS/Kinéis/Galileo integration; auth; native mobile apps; ML model training |

## 4. Locked Scenario Data

| Item | Value |
| :--- | :--- |
| Event | Kakhovka dam breach, **6 June 2023**, ~02:54 EEST (UTC+3): seismic signal reported by NORSAR (Wikipedia gives a 02:00–02:54 window) |
| Kherson water timing (gauge) | Rise start **2023-06-06T04:00+03:00** (Kherson gauge still at the pre-flood 0.31 m); crest **2023-06-08T03:00+03:00** at 5.68 m (UN OCHA Flash Update #6 / IOM give a ~5.6 m peak on 8 June). The 8 June peak date is confirmed by several sources; the 04:00 / 03:00 hours and the 0.31 m / 5.68 m readings come from one paper (ResearchGate 373313347, also quoted by Truth Hounds) that we have **not read directly yet**; confirm before the pitch. Rise window: **47 h** |
| Scenario clock ("now") | `scenario_now` = the moment the operator sees the console. Demo parameter. Rule: the **earliest whole hour from 2023-06-06T08:00+03:00 to 2023-06-07T09:00+03:00** at which the hero conditions (§6.7) hold. The seed script searches hourly, never hand-picks, and logs the result. This is a demo choice, not a historical claim, and the UI shows it as "Scenario time" |
| Sector bbox `[min_lon, min_lat, max_lon, max_lat]` | `[32.55, 46.58, 32.70, 46.68]` (~11.5 × 11 km, Kherson city + Dnipro floodplain) |
| Sentinel-1 | Collection `sentinel-1-grd`, IW, VV, `SIGMA0_ELLIPSOID`, orthorectified, ~10 m (1150 × 1110 px) |
| Before / after | **Pinned scenes on the same ascending relative orbit:** before `2023-05-28T15:36:57Z`, after `2023-06-09T15:36:57Z` (from the CDSE Catalog, 27 Nov 2026). The verification run used the unpinned windows, which picked a before scene on a different track (`2023-06-02T15:45:09Z`). Same-track pairs avoid false change from the incidence angle. The 6 June 04:05Z pass comes before the water reached Kherson, and there is no pass on 7–8 June |
| Water rule | VV < **−18 dB** |
| Verified result | **Pinned pair, raw threshold (27 Nov 2026):** 18.2 km² of new water in the bbox, but only **2.4 km² on the right (city) bank**, and ~0.6 km² after the 3×3 opening. Most new water is on the left-bank floodplain. On the city bank, radar is nearly blind: the scene is post-crest, and buildings cause double-bounce. **Superseded:** the earlier "~21.5 km² / ~11 km² city bank" (different before scene; the city-bank figure doesn't reproduce). The bank split was checked: UNOSAT's Kherson city boundary lies entirely inside our right-bank polygon. The seed run's own numbers replace these |
| DEM | **Copernicus DEM GLO-30**, native 1″ COG tile `Copernicus_DSM_COG_10_N46_00_E032_00_DEM.tif` from the public Copernicus DEM mirror on AWS Open Data (`https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N46_00_E032_00_DEM/Copernicus_DSM_COG_10_N46_00_E032_00_DEM.tif`, no credentials; the tile covers the whole bbox). Resampled with Rasterio `Resampling.bilinear` onto the 10 m Sentinel-1 grid. **Not via CDSE** (checked 27 Nov 2026): `demInstance: "COPERNICUS_30"` returns 403 `COMMON_INSUFFICIENT_PERMISSIONS` for our account, and omitting `demInstance` returns **GLO-90** (identical to `COPERNICUS_90`), which is also what `verify_kherson_flood.py` used. Fallback if the mirror is down: CDSE `{"type": "dem", "dataFilter": {"demInstance": "COPERNICUS_90"}, "processing": {"upsampling": "BILINEAR"}}`, labelled GLO-90 everywhere. GLO-30 vs. GLO-90 in the bbox: median abs. difference 0.22 m, p95 1.79 m |
| Validation reference | UNOSAT activation `FL20230606UKR`, layer `ICEYE_20230607_FloodExtent_KhersonskaOblast_UKR` (ICEYE SAR, 7 June 2023 12:18–13:01 UTC, ~21 h after `scenario_now` and ~11 h before the Kherson crest at 8 June 03:00 EEST = 00:00 UTC; "new water" only, river bed excluded; "not yet field validated"). ~60 km² inside the bbox (both banks). From `FL20230606UKR_SHP.zip` (https://unosat.org/static/unosat_filesystem/3617/FL20230606UKR_SHP.zip, 45.7 MB). The bundle has no 10 June layer, and its Sentinel-1 layer for 9 June doesn't cover Kherson |
| Roads | OSM drive network for the bbox via `osmnx.graph_from_bbox(..., network_type="drive")` (Overpass) |
| People placement | Right (city) bank only, weighted toward low-lying districts |

CDSE credentials are in `.env` as `client_id` and `client_secret` (OAuth2 client-credentials at `https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token`; Process API at `https://sh.dataspace.copernicus.eu/api/v1/process`). Used only by the seed script.

## 5. Tech Stack

- **Backend:** Python 3.14, FastAPI, Uvicorn, Pydantic, NumPy, Rasterio, GeoPandas, Shapely, OSMnx, NetworkX. Port `8000`.
- **Frontend:** React + Vite + TypeScript + Tailwind CSS, MapLibre GL JS via `react-map-gl`, `lucide-react` icons, CARTO dark-matter basemap (`https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json`, no API key). Port `5173`; Vite proxies `/api` and `/static` to `8000`.
- **No database:** files loaded into memory at startup; demo state held in memory and reset via `/api/reset`.

## 6. Offline Seed Pipeline (`backend/scripts/seed_kherson.py`)

Produces everything in `backend/data/kherson/`:

1. Fetch the pinned Sentinel-1 before/after scenes (§4) as VV (dB) **GeoTIFF**, and the DEM resampled bilinearly onto the same grid. Record the acquisition timestamps in `sector.json`. Export `s1_before.png` / `s1_after.png` overlays and their 4 corner coordinates.
2. **Radar mask:** `after < -18 && before >= -18` → morphological opening → drop blobs < ~0.5 ha → candidate radar polygons.
3. **Terrain mask and evidence:** compute a 4-connected priority-flood **spill level** `e` seeded from permanent water (before-scene water ≥ 5 ha) at `normal_level_m`, so "connected to the river and below level `L`" is `e <= L` (a cell floods when the water clears the lowest ridge along its path from the river). **`peak_level_m` = `normal_level_m` + gauge rise (5.68 − 0.31 = 5.37 m)**, the Kherson gauge's measured rise from pre-flood to crest (§4). This puts amplitude and timing on the same record. Only the gauge *difference* is used, so the gauge and DEM datums never mix. Radar is **not** used to calibrate the level. On the city bank it sees only ~0.6 km² of water (post-crest, urban double-bounce), and a whole-bbox IoU fit peaks at a physically impossible ~1.15 m. Instead, radar is **evidence** (`both`/`radar`) and a **check**: `radar_recall_city_bank` = the share of cleaned city-bank radar new water with `e <= peak_level_m`. Independent sanity check, never used to choose: city-bank area below the level vs. the ICEYE 7 June flood on the city bank (~11.5 km²). Clean the terrain mask with a 3×3 morphological closing, drop blobs < ~0.5 ha, fill small interior dry holes (< ~0.5 ha) in the combined hazard so `T_evacuate` is not skewed by noise, and simplify polygon edges (~10 m) to hide the 30 m DEM's blockiness. Evidence per cell: radar and below the level → `"both"`; radar only → `"radar"`; below the level, connected, missed by radar → `"terrain"`.
4. **Time to impact (relative to `scenario_now`):** `normal_level_m` = median DEM over permanent water (water in the before scene). Between `rise_start` and `peak_time` (§4, 47 h) the level rises linearly from `normal_level_m` to `peak_level_m`. For each hazard cell, `t_impact_min` = minutes from `scenario_now` until the rising level passes the cell's **spill level `e`**, clamped to ≥ 0 (`e <= normal_level_m` → 0). **0 means already flooded at `scenario_now`.** Hazard cells with `e > peak_level_m` (radar-only cells, where DSM noise and rooftops are common) get the time from `scenario_now` to `peak_time`. Outputs: `t_impact.tif` (nodata `-1` outside the hazard), and on each hazard polygon the minimum `t_impact_min` over its cells. From the gauge, only timing and the rise *difference* are used; its absolute levels (gauge datum) are never mixed with DEM heights.
5. **Roads:** download and cache `roads.graphml` (largest strongly connected component of the OSM drive graph, saved unprojected in EPSG:4326). **Blocked roads (option a: flooded at `scenario_now`)** = drive edges that intersect hazard cells with `t_impact_min == 0` → `blocked_roads.geojson`. Permanent river water from the before scene is excluded from the hazard so river bridges are not marked blocked unless flooded approaches intersect hazard cells. Hazard edges that are not flooded yet stay routable; the map can show their `t_flood_min` (amber, optional).
6. **Facilities:** right-bank OSM `amenity` ∈ `hospital | clinic | school` (schools stand in as assumed shelters; `amenity=shelter` is excluded) whose centroid is > 100 m outside the hazard, snapped to a graph node with ≥ 1 non-blocked incident edge → `facilities.geojson`.
7. **Synthetic people and responders:** 150 people on right-bank OSM residential buildings (1 per building); 15 silent inside the hazard; 8 responders. **Hero `P-001` (Olena Koval, 78, wheelchair user, walking speed 0.45 m/s, silent 22 min) is placed by the seed script.** It searches residential buildings inside the hazard (any evidence; in practice `terrain`, because no right-bank residential centroid falls in the radar mask) for one where *all* of these hold, and fails loudly if none does:
   - `t_impact_min` at the building is between 10 and 60 (not flooded yet, but soon). This was widened from 15–45 on 27 Nov 2026 because no hour passed once the snap rule below was added;
   - her building is ≤ 100 m from its nearest drive-graph node, so the route visibly ends at her pin (a 453 m gap appeared without this rule);
   - `T_evacuate > T_impact` (survivability gap);
   - the red route from the nearest eligible responder (§10) crosses ≥ 1 blocked edge;
   - a green route exists and ends at a facility;
   - she ranks #1 after check-in by dominance construction: her hazard factor is **≥ every other person's** (asserted by the seed script and the test), `wheelchair` (vulnerability = 1.0), `NO_RESPONSE`, survivability gap, and `minutes_silent = 22` while every other `NO_RESPONSE` person has `minutes_silent` in `[4, 20]`. Even with the `need_help` factor (`1.0`, §9), her logit is `1.05 + 1.5 + 0.733 + 1.0 + 2.0 − 3 = 3.283` (`score = 0.964`), while the theoretical maximum for any `NEED_HELP` resident (`minutes_silent = 0`) is `1.5 + 1.5 + 1.0 + 2.0 − 3 = 3.0 < 3.283`.

   Her age, tags, speed and silence are synthetic inputs. Her `T_impact` and `T_evacuate` are **outputs** of the pipeline and backend, so the pitch quotes the numbers the console shows rather than a script.
8. **Metrics:** compute `metrics.json` (Section 8). IoU with the UNOSAT reference if available, otherwise `null`.

## 7. Operator Flow & API

States: `IDLE → WARNING_RECEIVED → HAZARD_CONFIRMED → CHECK_IN_ACTIVE → RESCUE_DISPATCHED` (Reset returns to `IDLE`).

| Step | Operator action | Endpoint | Returns |
| :--- | :--- | :--- | :--- |
| 1 Warning | `Simulate Warning` | `GET /api/sector/kherson` | `sector`, `people` (positions only, status `NOT_ASKED` before check-in; full records + `triage_status`, `in_zone`, `score` after), `responders`, `facilities` |
| 2 Verify | `Scan & Verify Sector` | `POST /api/scan` | `hazard` (GeoJSON), `blocked_roads` (GeoJSON), `overlays {before_url, after_url, corners}`, `metrics` |
| 3 Check-in | `Confirm & Send Warning` | `POST /api/checkin` | `people` (with `triage_status`, `in_zone`, `score`), `triage_queue` (ranked), `counts`, `metrics` (with `unreachable_high_priority` filled) |
| 4 Dispatch | `Dispatch Nearest Unit` on a card | `POST /api/dispatch {person_id}` | `unit_id`, `unit_type`, `red_route`, `green_route` (GeoJSON Features), `green_leg_to_person_m`, `blocked_crossed`, `eta_min`, `eta_total_min`, `eta_assumption`, `destination_facility`, `person_snap_m`, `skipped_unverified`, optional `reason` / `suggested_boat_unit` |
| — | Reset | `POST /api/reset` | `{ok: true}` |
| SHOULD | Citizen phone card reply | `POST /api/citizen-status {person_id, status, channel?}` | `{person, triage_queue, counts, metrics, previous_rank, new_rank}` |

Order & error guards: `POST /api/checkin` before `POST /api/scan` returns `409`; `POST /api/dispatch` and `POST /api/citizen-status` before `POST /api/checkin` return `409`; unknown `person_id` returns `404`; `POST /api/citizen-status` validates `status ∈ SAFE | NEED_HELP | SIGNAL_LOST` and requires `channel ∈ cell_sms | kineis | warden` for `SAFE`/`NEED_HELP` while requiring `channel` omitted/`null` for `SIGNAL_LOST` (`422` otherwise). Per-person overrides persist across `GET /api/sector/kherson` and repeat `POST /api/checkin` calls without cancelling existing dispatches, and are cleared by `POST /api/reset`. `GET /api/sector/kherson` never mutates state, and dispatching the same `person_id` twice is idempotent. Also `GET /api/health`. Static overlays are served from `/static/kherson/...`.

## 8. Data Schemas

**`sector.json`**
```json
{"sector_id": "kherson", "name": "Kakhovka Dam Breach → Kherson, 6 Jun 2023",
 "bbox": [32.55, 46.58, 32.70, 46.68],
 "overlay_corners": [[32.55, 46.68], [32.70, 46.68], [32.70, 46.58], [32.55, 46.58]],
 "event": {"date": "2023-06-06",
           "breach_time": "2023-06-06T02:54:00+03:00",
           "rise_start": "2023-06-06T04:00:00+03:00",
           "peak_time": "2023-06-08T03:00:00+03:00",
           "hours_to_peak": 47,
           "scenario_now": "2023-06-06T12:00:00+03:00",
           "normal_level_m": null, "peak_level_m": null,
           "dem_source": "GLO-30 (AWS Open Data mirror)",
           "s1_before": "2023-05-28T15:36:57Z", "s1_after": "2023-06-09T15:36:57Z",
           "sources": ["NORSAR seismic detection (breach time)",
                       "ResearchGate 373313347 / Truth Hounds (Kherson gauge 0.31 m → 5.68 m)",
                       "UN OCHA Flash Update #6, 14 Jun 2023 (5.6 m peak on 8 June)"]}}
```
`normal_level_m` and `peak_level_m` are in the DEM datum and filled by the pipeline. JSON has no comments, so sources go in `sources` (full URLs in `README.md`).

**Person (`registered_people.json`)**
```json
{"person_id": "P-001", "name": "Olena Koval", "age": 78,
 "vulnerability_tags": ["wheelchair", "lives_alone"], "walking_speed_mps": 0.45,
 "lat": 46.62, "lon": 32.60, "position_accuracy_m": 6.0,
 "checkin_status": "NO_RESPONSE", "checkin_channel": "none", "minutes_silent": 22,
 "synthetic": true}
```
- `vulnerability_tags` ∈ `wheelchair`, `elderly`, `lives_alone`, `oxygen_dependent`, `dialysis`, `child_care`, `aid_worker`
- `checkin_status` ∈ `NOT_ASKED`, `SAFE`, `NEED_HELP`, `NO_RESPONSE` (`registered_people.json` stores the scripted post-check-in outcome; the backend exposes everyone as `NOT_ASKED` until `POST /api/checkin`)
- `checkin_channel` ∈ `cell_sms`, `kineis`, `warden`, `none`
- Unlocked `Person` API records and `TriageItem` entries also carry `signal_lost: bool` (`false` unless overridden via `POST /api/citizen-status` with `status = "SIGNAL_LOST"`).

**Citizen status update (`POST /api/citizen-status`)**
```json
// Request (CitizenStatusRequest)
{"person_id": "P-008", "status": "NEED_HELP", "channel": "kineis"}

// Response (CitizenStatusResponse)
{"person": {...}, "triage_queue": [...], "counts": {...}, "metrics": {...},
 "previous_rank": null, "new_rank": 2}
```
- `status` ∈ `SAFE`, `NEED_HELP`, `SIGNAL_LOST`; `channel` ∈ `cell_sms`, `kineis`, `warden` (required for `SAFE`/`NEED_HELP`, omitted or `null` for `SIGNAL_LOST`). `previous_rank` and `new_rank` are 1-based positions in `triage_queue` (`null` when not in the queue).
- Effects: `SAFE`/`NEED_HELP` set that status and channel with `minutes_silent = 0`. `SIGNAL_LOST` sets `NO_RESPONSE`, channel `none`, `signal_lost = true`, and **keeps the existing `minutes_silent` if the person was already `NO_RESPONSE`** (never replied, or already lost); it starts at `0` only for someone who had replied. Losing a signal never makes a person look less urgent.

**Responder (`responders.json`)**
```json
{"unit_id": "R-03", "type": "ambulance", "lat": 46.65, "lon": 32.61,
 "position_accuracy_m": 0.3, "osnma_status": "AUTHENTICATED",
 "kineis_iot_online": true, "status": "AVAILABLE", "synthetic": true}
```
- `type` ∈ `ambulance`, `boat`, `warden`, `ngo_team`
- `osnma_status` ∈ `AUTHENTICATED`, `FAILED`, `UNAVAILABLE`
- `status` ∈ `AVAILABLE`, `DISPATCHED`

**Hazard feature properties (`hazard.geojson`):** `{"evidence": "radar" | "terrain" | "both", "t_impact_min": 25}` (minimum over the polygon; minutes after `scenario_now`, 0 = already flooded)

**Blocked road properties (`blocked_roads.geojson`):** `{"u": 123, "v": 456, "key": 0, "t_flood_min": 0}` (graph edge ids; every edge in this file is flooded at `scenario_now`)

**Facility feature properties (`facilities.geojson`):** `{"facility_id": "F-01", "name": "Kherson City Clinical Hospital", "type": "hospital" | "clinic" | "school", "osm_id": "way/...", "source": "OSM", "status_verified": false}` (Point geometry at snapped graph node; `school` stands in as assumed shelter)

**`metrics.json`**
```json
{"impact_area_km2": 0.0, "radar_confirmed_share": 0.0,
 "reference_name": "UNOSAT FL20230606UKR (ICEYE, 7 Jun 2023)", "reference_iou": null, "reference_iou_city_bank": null,
 "people_in_zone": 0, "unreachable_high_priority": null, "verified_units": 0,
 "impact_area_city_bank_km2": 0.0, "flooded_now_share": 0.0,
 "blocked_roads_count": 0, "blocked_roads_km": 0.0, "radar_recall_city_bank": 0.0}
```
(The zeros are placeholders; `unreachable_high_priority` is `null` on disk and computed by the backend at check-in. `reference_iou` covers both banks and is flattered by the open left-bank floodplain, so the UI's "Agreement with UNOSAT" shows **`reference_iou_city_bank`**, labelled "city bank".)

## 9. Triage Logic (`backend/app/triage.py`)

- **In zone:** person inside a hazard polygon, or within **300 m** of one.
- **T_impact:** `t_impact_min` at the person's location, in minutes after `scenario_now` (0 if already flooded). For near-zone people outside the polygons, use the nearest hazard cell's value.
- **T_evacuate:** straight-line distance to the nearest **mainland safe ground** ÷ `walking_speed_mps`, in minutes (network distance optional later).
  - **Mainland safe ground** = the largest 4-connected component of dry land (`~hazard & ~permanent_water & valid`) on the right bank.
  - Dry islands inside the hazard (often DSM rooftops) and the river edge don't count as safe.
  - The seed script precomputes this distance as `evac_dist_m.tif` (float32, metres, S1 grid; 0 on mainland safe ground; Euclidean distance transform with metric pixel spacing). The backend reads the value at the person's location, so Phase 1 and Phase 2 can't disagree.
- **Factors** (each 0–1):
  - `hazard`: `radar` or `both` polygon = `1.0`, `terrain` polygon = `0.7`, near-zone (≤ 300 m) = `0.4`, out of zone = `0.0`.
  - `vulnerability`: max over `vulnerability_tags` (`wheelchair 1.0`, `oxygen_dependent 1.0`, `dialysis 0.9`, `elderly 0.6`, `child_care 0.5`, `lives_alone 0.4`, `aid_worker 0.3`; empty = `0.0`).
  - `silence` = `min(minutes_silent / 30, 1)`.
  - `no_reply` = `1` if `NO_RESPONSE` else `0`.
  - `need_help` = `1` if `NEED_HELP` else `0`.
  - `survivability_gap` = `1` if `T_evacuate > T_impact` else `0`.
- **Score:** `sigmoid(w · factors + b)`. Weights: `hazard 1.5, vulnerability 1.5, silence 1.0, no_reply 1.0, need_help 1.0, survivability_gap 2.0`, `b = -3` (rounded to 3 decimals). Hand-set and tunable; return each factor's contribution (`w · value`, rounded to 3 decimals) as `reasons` ordered by contribution descending. Adding `need_help = 1.0` ensures calling for help scores equally to immediate silence (`minutes_silent = 0`) rather than dropping a resident's priority, while prolonged silence adds `silence` on top—preserving `P-001`'s `0.964` `#1` dominance (`logit = 3.283 > 3.0` max possible `NEED_HELP` logit).
- **Status:** `SAFE_CONFIRMED` (replied `SAFE`, or outside the zone); `UNREACHABLE_HIGH_PRIORITY` (in zone, `NO_RESPONSE`, and score ≥ 0.7 or survivability gap); otherwise `AT_RISK_REACHABLE`.
- **Queue membership & sort:** `triage_queue` contains every **in-zone** person whose status is not `SAFE_CONFIRMED`, sorted by `score` descending, then `NEED_HELP` before `NO_RESPONSE`, then `person_id`.
- **Uncertainty:** `HIGH` when `NO_RESPONSE` (state unknown, including `signal_lost = true`), else `LOW`.
- **Queue item:** `{person_id, name, age, vulnerability_tags, score, status, uncertainty, reasons: [{factor, value, contribution}], t_evacuate_min, t_impact_min, minutes_silent, checkin_channel, checkin_status, signal_lost, lat, lon, hazard_evidence}` (`T_impact` / `T_evacuate` rounded to 1 decimal; `hazard_evidence` ∈ `radar | terrain | both | near_zone`).

## 10. Routing Logic (`backend/app/router.py`)

- Pick the nearest `AVAILABLE` responder with `osnma_status == "AUTHENTICATED"` and `type != "boat"` measured by shortest **safe-graph** path length (blocked edges removed) from the responder's node to the person's node (ties break on `unit_id`); boats are not road-routed and serve as the fallback for `"No safe road route — boat unit needed"`; non-authenticated available road units with a shorter safe distance than the chosen unit are returned in `skipped_unverified` as `"UNVERIFIED"`.
- **Blocked edges** = the edges in `blocked_roads.geojson`, i.e. flooded at `scenario_now` (§6.5). Edges inside the hazard that will flood later stay routable, so a green route can reach people in the zone before the water does.
- **Red route:** shortest path (by length) on the full graph, responder → person (GeoJSON Feature with `{length_m}`). Report `blocked_crossed` using the min-length parallel edge key per consecutive node pair.
- **Green route:** shortest path on the graph with blocked edges removed, responder → person → nearest facility (by safe-graph distance from the person, any facility type), returned as a single GeoJSON Feature (`{length_m}`) plus `green_leg_to_person_m` and `destination_facility {facility_id, name, type}`.
- **ETA:** `eta_min` (responder → person) and `eta_total_min` (responder → person → facility) = route length ÷ assumed **25 km/h** (1 decimal), accompanied by `eta_assumption: "25 km/h average road speed (assumed)"` and `person_snap_m`.
- If no green route exists, return `green_route: null`, `reason: "No safe road route — boat unit needed"`, the red route from the nearest available authenticated road responder on the full graph, and the nearest available `AUTHENTICATED` boat (straight-line metres) as `suggested_boat_unit`. If no eligible road responder is available at all, return `unit_id: null` with a `reason`.
- Dispatched units become `DISPATCHED` until `POST /api/reset`. Target response time: under 200 ms (graph preloaded).

## 11. UI Layout

```
+--------------------------------------------------------------------------+
| HEADER: event name (fixed) | step status banner | [Simulate Warning] [Reset] |
| KPIs: Impact km² | People in zone | Unreachable high-priority | Verified units |
+---------------------------------------------+----------------------------+
| MAP (MapLibre, dark)                        | ACTION GATE: current step  |
| Layers: S1 before/after overlay + opacity   | button                     |
|   Hazard: solid red = radar,                +----------------------------+
|           hatched = terrain                 | FILTERS: All | Wheelchair/ |
|   Blocked roads (red) | Facilities          | Med | Silent | Can't Outrun|
|   People pins by status + accuracy radius   +----------------------------+
|   Responders (OSNMA badge)                  | PRIORITY RESCUE QUEUE      |
|   Red dashed = normal route                 | card: name, age, tags,     |
|   Green solid = safe route                  | score, "why" breakdown,    |
|   [MobileDrawer: simulated phone, bottom-R] | T_evac vs T_impact, silent |
| Status bar: Radar-confirmed XX% |          | min, 📱 Open phone,        |
|   Agreement with UNOSAT XX% (if available)  | [Dispatch]                 |
+---------------------------------------------+----------------------------+
```
A visible "SYNTHETIC DATA" badge sits next to people counts. Clicking a queue card centres the map on that person. In `CHECK_IN_ACTIVE` and `RESCUE_DISPATCHED`, clicking **📱 Open phone** on a queue card or any unlocked resident pin popup (including `SAFE_CONFIRMED`) opens `MobileDrawer.tsx` (`~272 px` wide, `max 430 px` tall) over the bottom-right of the map above the status bar, displaying `"SIMULATED PHONE · SYNTHETIC RESIDENT"`, the area-wide one-way Galileo EWSS alert bubble (with no reply buttons inside it), current status, return-channel selector (`SMS` / `Kinéis tracker` / `Local warden`), `"I'm safe"`, `"I need help"`, `"Simulate: signal lost"`, the rank-change result line, and a ~4 s toast at the top of the right panel. The header shows "Scenario time" (`scenario_now` from `sector.json`); every `T_impact` is relative to it. Show `T_impact` as approximate (e.g. "≈ 25 min", rounded to 5 min) with the tooltip "model estimate: linear rise, 30 m DEM".

## 12. Folder Structure

```
backend/
  app/           main.py, data.py, schemas.py, routes.py, triage.py, router.py
  app/agents/    __init__.py, schemas.py, llm.py, tools.py, rules.py, verification.py, specialists.py, supervisor.py, api.py
  scripts/       seed_kherson.py, seed_alerts.py, verify_kherson_flood.py
  tests/         conftest.py, test_health.py, test_seed_data.py, test_triage.py, test_router.py, test_api.py,
                 test_citizen_status.py, test_agent_tools.py, test_agent_verification.py, test_agent_response.py
  data/kherson/  sector.json, s1_before.png, s1_after.png, hazard.geojson, t_impact.tif, evac_dist_m.tif,
                 s1_vv_db.tif, urban_mask.tif, dem_spill.tif, alerts.json,
                 roads.graphml, blocked_roads.geojson, facilities.geojson,
                 registered_people.json, responders.json, reference_flood.geojson, metrics.json
frontend/
  src/           App.tsx, api.ts, types.ts, format.ts
  src/components/  HeaderBar.tsx, KpiStrip.tsx, TacticalMap.tsx, MapLegend.tsx, TriageQueue.tsx, DispatchPanel.tsx,
                   MobileDrawer.tsx, AlertInbox.tsx, PlanReview.tsx, AgentActivityLog.tsx, AgentsPanel.tsx
.env (secrets, untracked)   .env.example   .gitignore   pyproject.toml   uv.lock   .python-version
AGENTS.md   CLAUDE.md   PROGRESS.md   README.md   docs/
```

## 13. Build Priority

1. Seed pipeline (riskiest; everything depends on its files).
2. Backend triage + routing + endpoints, with small tests.
3. Frontend map + 4-step flow.
4. SHOULD tier (citizen phone card), then at most one STRETCH item.

## 14. Acceptance Criteria (Definition of Done)

- [ ] Steps 1 → 4 click through without errors; Reset returns to a clean state.
- [ ] The hazard shows radar and terrain evidence differently; the Sentinel-1 overlay lines up with the basemap.
- [ ] All KPIs and status-bar values come from `metrics.json` or backend computation; no hard-coded numbers.
- [ ] Olena (`P-001`) ranks #1 after check-in, and her card shows a survivability gap and a reason breakdown.
- [ ] Her red route crosses at least one blocked road (flooded at `scenario_now`); the green route crosses none and ends at a facility.
- [ ] No UI text claims EWSS replies, "spoof-proof" positions, or sub-metre accuracy for citizens.
- [ ] The app runs fully offline from precomputed files (except basemap tiles).
- [ ] No secrets are committed (`.env` ignored; `.env.example` present).

## 15. Known Limitations (state them if judges ask; never hide them in the UI)

| Area | Limitation | Why we accept it for the demo |
| :--- | :--- | :--- |
| Radar timing and urban blindness | The only usable after scene is 9 June 15:37 UTC, about 1.5 days **after** the crest, while the water was falling. On the city bank, buildings' double-bounce hides flooded streets, so radar confirms only ~0.6 km² there and no residential building. The hazard in the city is therefore almost entirely `terrain` (predicted), and `peak_level_m` comes from the gauge, not from radar | No Sentinel-1 pass over Kherson on 7–8 June. This is the pitch point: radar sees the open floodplain, and the elevation model fills in the city where radar is blind. The UNOSAT reference (ICEYE, 7 June) is close to the crest and shows ~60 km² of new water in the bbox, vs. 18.2 km² (raw) from our 9 June radar. Expect a modest `reference_iou` and explain it as timing plus sensor resolution, not as an error to tune away. Never calibrate against the reference, or the IoU becomes circular |
| Rise model | A linear rise between two gauge timestamps. The real hydrograph probably rose fastest in the first hours. Gauge hours come from one paper we have not read directly yet | Simple, explainable and sourced. Shown as an estimate ("≈", rounded, tooltip) |
| DEM | GLO-30 is a 30 m **surface** model (rooftops, trees) with metre-level vertical error. Over a ~47 h rise, 25 min is only a few cm of water, so per-street `T_impact` is far less precise than the number suggests | Terrain evidence is hatched, gets hazard weight 0.7 and is labelled "predicted". Bilinear resampling and mask cleaning reduce visual blockiness, not error |
| Blocked roads | Fixed at `scenario_now` (option a). A route can cross an edge that floods *during* the drive (at 25 km/h a 5 km route takes ~12 min) | Keeps routing static and under 200 ms. Possible later step: block edges with `t_flood_min` < ETA to that edge |
| Peak level | `peak_level_m` = DEM river surface + the gauge rise (5.37 m). It assumes a flat water surface across the 11 km bbox, and the gauge readings come from one paper we haven't read directly (OCHA corroborates a ~5.6 m crest). Because the DEM is a surface model, built-up blocks read too high, so flooding in the city is under-, not over-stated | Measured and explainable; radar recall on the city bank is reported as a check |
| Evacuation time | Straight-line walk to mainland safe ground; ignores the street network and water already on the way | Spec'd as optional later (network distance) |
| Hero placement | The seed script chooses `P-001`'s location so that she illustrates the survivability gap | All people are synthetic and labelled; her numbers are computed, not typed in |
| Scenario clock | `scenario_now` is a chosen demo time, not the time a real warning was issued | Labelled "Scenario time" in the UI |
| Radar replay vs. scenario clock | The `2023-06-09T15:36:57Z` Sentinel-1 after-scene was acquired `72.6 h` after `scenario_now` (`2023-06-06T18:00:00+03:00`). This applies to **both** the manual `Scan & Verify Sector` step and the AI Agents `satellite_before_after` check | Explicitly labelled `"Replay"` in the map overlay caption, tool outputs, and verified alert cards (`hours_after_scenario_time = 72.6`); in a live deployment, radar evidence arrives at the next orbital pass |
| Simulated alerts | `alerts.json` holds `6` scripted multi-source reports (`"synthetic": true`) covering flood and out-of-scope fire cases | Badged `"SIMULATED ALERTS"` alongside `"SYNTHETIC DATA"` in `AlertInbox` |
| LLM availability & latency | Live Claude Opus 5.5 calls require `ANTHROPIC_API_KEY` and external API reachability (~6 s parallel verification, ~28 s supervisor + specialist planning) | Every agent node falls back automatically to deterministic `rules` mode (`<50 ms`) on missing key, `AEGIS_AGENTS_MODE=rules`, timeout, API error, or refusal; `Manual` mode stays available in the header |

## 16. AI Agent Layer (`backend/app/agents/`, STRETCH)

### 16.1 Architecture & Human Gates

An optional `AI Agents` mode (`Manual | AI Agents` switch in `HeaderBar`) layers explainable multi-source alert verification and multi-step rescue planning onto the existing Kherson datasets, triage engine, and road router:

1. **Alert Verification Agent (`verification.py`):** runs in parallel (`asyncio.gather`, concurrency `6`) across the `6` simulated alerts in `alerts.json`. Five read-only tools inspect each alert's location; deterministic code (`rules.py`) computes the verdict, credibility score, severity, duplicate grouping (`<= 300 m`, same `hazard_type`), and inbox rank; `claude-opus-5-5` (`effort="low"`, `ProviderStrategy(VerificationNote)`) writes the plain-language `explanation` and `recommended_action` (with deterministic rule fallback).
2. **Human Gate 1 — Incident Approval (`AlertInbox.tsx`):** the operator approves or dismisses alert groups (`POST /api/agents/incidents/{alert_id}/decision`). Approved alerts of the same `hazard_type` whose circles overlap (centre distance `<= r_a + r_b`) merge into incidents `I-1`, `I-2`, … (centre = mean of the alert centres; flood `radius_m = max(enclosing radius, 500 m)`).
3. **Supervisor + Specialist Registry (`supervisor.py`, `specialists.py`):** built with LangChain `create_agent` ("subagents as tools" pattern on LangGraph) and `claude-opus-5-5`. `SPECIALIST_BUILDERS` registers `flood_response` (`effort="low"`, `ProviderStrategy(FloodProposal)`), while unsupported hazards invoke `route_to_human`. The Supervisor (`effort="medium"`, `ProviderStrategy(PlanDraft)`) synthesizes a draft plan, after which deterministic `allocate_plan_steps()` validates every `person_id`, orders steps by priority rank, **assigns units itself** (the nearest still-available OSNMA-authenticated road unit, in priority order; an agent-suggested unit is only recorded in `allocation_notes`), and fills every metric (`eta_min`, `eta_total_min`, `blocked_crossed`, `destination_facility`, `suggested_boat_unit`) straight from `router.plan_dispatch`.
4. **Human Gate 2 — Plan Review & Execution (`PlanReview.tsx`):** the operator accepts, rejects, or modifies individual steps (`POST /api/agents/plan/steps/{step_id}` validates custom `unit_id`s and returns `422` on ineligible/dispatched units), then executes accepted steps (`POST /api/agents/plan/execute`) via `DemoState.dispatch`.

### 16.2 Agent Tools & Live-Mode Equivalents (`tools.py`)

Every tool returns `source` and `notes: list[str]` and documents its operational live adapter:

| Group | Tool | Demo Replay Source (`backend/data/kherson/`) | Operational Live Equivalent |
| :--- | :--- | :--- | :--- |
| **Verification** | `satellite_before_after(lat, lon, radius_m)` | `s1_vv_db.tif` (`28 May` vs. `9 Jun` VV dB) + `urban_mask.tif` (`10 m` OSM building buffer) | CDSE Sentinel Hub Process API on latest Sentinel-1/-2 pass + pass age |
| **Verification** | `terrain_flood_check(lat, lon)` | `hazard.geojson`, `t_impact.tif`, `dem_spill.tif` (`GLO-30` elevation + spill level `e` vs. `peak_level_m = 5.37 m`) | Pre-tiled Copernicus GLO-30 / LiDAR DTM + live river-gauge rise curve |
| **Verification** | `reference_map_check(lat, lon, radius_m)` | Rasterized `reference_flood.geojson` (`UNOSAT ICEYE`, `7 Jun 2023`) | Copernicus EMS Rapid Mapping / Global Flood Monitoring WFS/STAC |
| **Verification** | `related_reports(alert_id)` | In-memory `alerts.json` within `300 m` | Live 112 CAD / citizen-app / sensor event stream |
| **Verification** | `people_at_risk(lat, lon, radius_m)` | `registered_people.json` within `radius_m` | Civil-protection vulnerable-resident registry spatial query |
| **Response** | `situation_summary()` | `metrics.json` + live `DemoState` triage counts | Sector KPI aggregator over live hazard & check-in state |
| **Response** | `priority_queue(lat, lon, radius_m, limit)` | `DemoState` `triage_queue` filtered to incident radius | Live rule-based `triage.py` queue over SMS / Kinéis / warden check-ins |
| **Response** | `plan_route(person_id, unit_id?)` | `router.plan_dispatch` (non-mutating preview on `roads.graphml` minus `blocked_roads.geojson`) | Live road-closure graph + responder GNSS / OSNMA telemetry |
| **Response** | `responder_pool()` | `DemoState` `responders` (`AVAILABLE` / `DISPATCHED`, `osnma_status`) | Live fleet AVL + Galileo OSNMA / HAS receiver status feed |
| **Response** | `nearest_boat(person_id)` | Nearest `AVAILABLE` `AUTHENTICATED` boat (`straight_line_m`) | Live marine / amphibious unit tracker |

### 16.3 Deterministic Verdicts, Credibility & Ranking (`rules.py`)

- **Verdict rules (evaluated in order; LLM cannot override):**
  1. `hazard_type != "flood"` → `OUT_OF_SCOPE` (`recommended_action = "route_to_human"`).
  2. `new_water_share >= 0.20` or (`terrain.in_hazard` and `terrain.flooded_now`) or `reference.overlap_share >= 0.30` → `CORROBORATED` (`"approve_incident"`).
  3. `radar_blind_share < 0.30` and not `terrain.in_hazard` and after-image median VV `>= -18 dB` and `reference.overlap_share == 0` → `CONTRADICTED` (`"dismiss"`).
  4. Otherwise → `UNCONFIRMED` (`"request_more_info"`; when `radar_blind_share >= 0.30`, appends `"Built-up area: radar can miss water between buildings."`).
- **Credibility score (`[0, 1]`, 3 decimals):** `clamp(0.45 * satellite + 0.25 * source + 0.20 * corroboration - 0.50 * contradiction, 0, 1)`; every factor is returned with its contribution. For `OUT_OF_SCOPE`, `satellite = 0`:
  - `satellite`: `1.0` if `new_water_share >= 0.20`; else `0.8` if `reference.overlap_share >= 0.30`; else `0.6` if `terrain.in_hazard`; else `0.0`.
  - `source`: `official = 1.0`, `sensor = 0.8`, `citizen_app = 0.6`, `social_media = 0.3`.
  - `corroboration`: `min(n / 2, 1.0)`, where `n` = same-hazard reports within `300 m`.
  - `contradiction`: `1.0` when `CONTRADICTED`, else `0.0`.
- **Severity & Inbox Rank:** `severity = min(1, vulnerable_count / 5 + (0.3 if in_hazard and flooded_now else 0))`; `inbox_rank_score = round(credibility_score * (0.5 + 0.5 * severity), 3)`. `OUT_OF_SCOPE` items sort after flood alerts so they remain visible without crowding corroborated flood reports.

### 16.4 Agent Endpoints (`api.py`)

| Endpoint | Purpose & Guards |
| :--- | :--- |
| `GET /api/agents/status` | Returns `{engine: "llm" \| "rules", model: "claude-opus-5-5", api_key_present: bool}`. |
| `POST /api/agents/verify` | Requires the sector scan (`409` otherwise), verifies all `6` alerts, and returns `{alerts, engine, model, trace}`. |
| `POST /api/agents/incidents/{alert_id}/decision` | Body `{"decision": "approve" \| "dismiss"}` (`409` before `/verify`, `404` unknown alert). Updates the entire duplicate group (`G-...`). An approved `OUT_OF_SCOPE` alert becomes an incident that the Supervisor routes to a human. |
| `POST /api/agents/plan` | Requires `>= 1` approved incident and check-in unlocked (`409` otherwise). Runs Supervisor → Flood Response Specialist → `allocate_plan_steps()` and returns `{incidents, summary, steps, routed_to_human, allocation_notes, engine, model, trace}`. |
| `POST /api/agents/plan/steps/{step_id}` | Body `{"status": "accepted" \| "rejected", "unit_id"?: "..."}` (`409` before `/plan`, `404` unknown step, `422` if `unit_id` conflicts or fails `router.plan_dispatch`). Recomputes step metrics from the router when `unit_id` changes. |
| `POST /api/agents/plan/execute` | Dispatches every `"accepted"` `dispatch_road_unit` step via `DemoState.dispatch(person_id, unit_id)` (`409` before `/plan`; `409` "Plan is out of date" with nothing dispatched if any accepted unit is no longer `AVAILABLE` or the resident was already dispatched with another unit) and returns `{executed_step_ids, dispatches, steps, responders}`. Cleared on `POST /api/reset`. |
