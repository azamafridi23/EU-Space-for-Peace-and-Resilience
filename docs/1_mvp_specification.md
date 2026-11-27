# AEGIS-EU: MVP Specification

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
| **STRETCH** (max one) | Convoy "Track & Protect" search zone; Sentinel-2 layer; 3D camera fly-to; LLM one-line triage summary |
| **OUT** | Second sector; live satellite calls; real SMS/Kinéis/Galileo integration; auth; native mobile apps; ML model training |

## 4. Locked Scenario Data

| Item | Value |
| :--- | :--- |
| Event | Kakhovka dam breach, **6 June 2023**, ~02:54 EEST (UTC+3): seismic signal reported by NORSAR (Wikipedia gives a 02:00–02:54 window) |
| Kherson water timing (gauge) | Rise start **2023-06-06T04:00+03:00** (Kherson gauge still at the pre-flood 0.31 m); crest **2023-06-08T03:00+03:00** at 5.68 m (UN OCHA Flash Update #6 / IOM give a ~5.6 m peak on 8 June). The 8 June peak date is confirmed by several sources; the 04:00 / 03:00 hours and the 0.31 m / 5.68 m readings come from one paper (ResearchGate 373313347, also quoted by Truth Hounds) that we have **not read directly yet**; confirm before the pitch. Rise window: **47 h** |
| Scenario clock ("now") | `scenario_now` = the moment the operator sees the console. Demo parameter, default **2023-06-06T12:00+03:00** (8 h into the rise), tuned in Phase 1 so that some roads are already flooded and the hero conditions (§6.7) hold. This is a demo choice, not a historical claim, and the UI shows it as "Scenario time" |
| Sector bbox `[min_lon, min_lat, max_lon, max_lat]` | `[32.55, 46.58, 32.70, 46.68]` (~11.5 × 11 km, Kherson city + Dnipro floodplain) |
| Sentinel-1 | Collection `sentinel-1-grd`, IW, VV, `SIGMA0_ELLIPSOID`, orthorectified, ~10 m (1150 × 1110 px) |
| Before / after | **Pinned scenes on the same ascending relative orbit:** before `2023-05-28T15:36:57Z`, after `2023-06-09T15:36:57Z` (from the CDSE Catalog, 27 Nov 2026). The verification run used the unpinned windows, which picked a before scene on a different track (`2023-06-02T15:45:09Z`). Same-track pairs avoid false change from the incidence angle. The 6 June 04:05Z pass comes before the water reached Kherson, and there is no pass on 7–8 June |
| Water rule | VV < **−18 dB** |
| Verified result (27 Nov 2026) | ~21.5 km² new water in bbox; ~11 km² on the right (city) bank; radar flagged only ~28% of low-lying (< 5 m) city-bank land. Measured with the `2023-06-02` before scene; **re-check with the pinned pair in Phase 1** (numbers may shift slightly) |
| DEM | Copernicus DEM GLO-30 via the Sentinel Hub Process API (`type: "dem"`), resampled **bilinearly** onto the 10 m Sentinel-1 grid (`processing.upsampling: "BILINEAR"`; if the API rejects it, fetch at 30 m and resample with Rasterio `Resampling.bilinear`) |
| Validation reference | UNOSAT flood extent, Kherson Oblast, event `FL20230606UKR`, 10 June 2023 (use CEMS instead if an activation is found) |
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
3. **Terrain mask and evidence:** choose the water level `peak_level_m` (DEM datum) whose DEM-flooded area (cells connected to the river) best matches the radar extent in open areas. The after scene is from 9 June, about 1.5 days after the crest, while the water was falling, so this level is a **lower bound** on the true peak. Clean the terrain mask with a morphological closing, drop blobs < ~0.5 ha and simplify polygon edges (~10 m) to hide the 30 m DEM's blockiness. Evidence per cell: radar and below the level → `"both"`; radar only → `"radar"`; below the level, connected, missed by radar → `"terrain"`.
4. **Time to impact (relative to `scenario_now`):** `normal_level_m` = median DEM over permanent water (water in the before scene). Between `rise_start` and `peak_time` (§4, 47 h) the level rises linearly from `normal_level_m` to `peak_level_m`. For each hazard cell, `t_impact_min` = minutes from `scenario_now` until the level passes the cell's elevation, clamped to ≥ 0. **0 means already flooded at `scenario_now`.** Hazard cells whose DEM value is above `peak_level_m` (radar-only cells, where DSM noise and rooftops are common) get the time to peak. Outputs: `t_impact.tif`, and on each hazard polygon the minimum `t_impact_min` over its cells. Only the gauge's *timing* is used; its absolute levels (gauge datum) are not mixed with DEM heights.
5. **Roads:** download and cache `roads.graphml`. **Blocked roads (option a: flooded at `scenario_now`)** = drive edges that intersect cells with `t_impact_min == 0` → `blocked_roads.geojson`. Hazard edges that are not flooded yet stay routable; the map can show their `t_flood_min` (amber, optional).
6. **Facilities:** OSM hospitals/clinics + shelters/schools outside the hazard → `facilities.geojson`.
7. **Synthetic people and responders:** 150 people on OSM residential buildings; ~15 silent inside the hazard; 8 responders. **Hero `P-001` (Olena Koval, 78, wheelchair user, walking speed 0.45 m/s, silent 22 min) is placed by the seed script.** It searches residential buildings inside the hazard for one where *all* of these hold, and fails loudly if none does:
   - `t_impact_min` at the building is between 15 and 45 (not flooded yet, but soon);
   - `T_evacuate > T_impact` (survivability gap);
   - the red route from the nearest authenticated responder crosses ≥ 1 blocked edge;
   - a green route exists and ends at a facility;
   - she ranks #1 after check-in.

   Her age, tags, speed and silence are synthetic inputs. Her `T_impact` and `T_evacuate` are **outputs** of the pipeline and backend, so the pitch quotes the numbers the console shows rather than a script.
8. **Metrics:** compute `metrics.json` (Section 8). IoU with the UNOSAT reference if available, otherwise `null`.

## 7. Operator Flow & API

States: `IDLE → WARNING_RECEIVED → HAZARD_CONFIRMED → CHECK_IN_ACTIVE → RESCUE_DISPATCHED` (Reset returns to `IDLE`).

| Step | Operator action | Endpoint | Returns |
| :--- | :--- | :--- | :--- |
| 1 Warning | `Simulate Warning` | `GET /api/sector/kherson` | `sector`, `people` (positions only, status `NOT_ASKED`), `responders`, `facilities` |
| 2 Verify | `Scan & Verify Sector` | `POST /api/scan` | `hazard` (GeoJSON), `blocked_roads` (GeoJSON), `overlays {before_url, after_url, corners}`, `metrics` |
| 3 Check-in | `Confirm & Send Warning` | `POST /api/checkin` | `people` with check-in results, `triage_queue` (ranked), `counts` |
| 4 Dispatch | `Dispatch Nearest Unit` on a card | `POST /api/dispatch {person_id}` | `unit_id`, `red_route`, `green_route` (GeoJSON LineStrings), `blocked_crossed` (count), `eta_min`, `destination_facility` |
| — | Reset | `POST /api/reset` | `{ok: true}` |
| SHOULD | Citizen phone card reply | `POST /api/citizen-status {person_id, status, channel}` | Updated `triage_queue` |

Also `GET /api/health`. Static overlays are served from `/static/kherson/...`.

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
- `checkin_status` ∈ `NOT_ASKED`, `SAFE`, `NEED_HELP`, `NO_RESPONSE`
- `checkin_channel` ∈ `cell_sms`, `kineis`, `warden`, `none`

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

**`metrics.json`**
```json
{"impact_area_km2": 0.0, "radar_confirmed_share": 0.0,
 "reference_name": "UNOSAT FL20230606UKR", "reference_iou": null,
 "people_in_zone": 0, "unreachable_high_priority": 0, "verified_units": 0}
```
(The zeros are placeholders; all values are filled by the pipeline or backend.)

## 9. Triage Logic (`backend/app/triage.py`)

- **In zone:** person inside a hazard polygon, or within **300 m** of one.
- **T_impact:** `t_impact_min` at the person's location, in minutes after `scenario_now` (0 if already flooded). For near-zone people outside the polygons, use the nearest hazard cell's value.
- **T_evacuate:** straight-line distance to the nearest point outside the hazard ÷ `walking_speed_mps`, in minutes (network distance optional later).
- **Factors** (each 0–1): `hazard` (radar or both = 1.0, terrain = 0.7, near-zone = 0.4), `vulnerability` (max over tags), `silence` = `min(minutes_silent / 30, 1)`, `no_reply` = 1 if `NO_RESPONSE`, `survivability_gap` = 1 if `T_evacuate > T_impact`.
- **Score:** `sigmoid(w · factors + b)`. Start with weights `hazard 1.5, vulnerability 1.5, silence 1.0, no_reply 1.0, survivability_gap 2.0`, `b = -3`. Hand-set and tunable; return each factor's contribution as `reasons`.
- **Status:** `SAFE_CONFIRMED` (replied SAFE, or outside the zone); `UNREACHABLE_HIGH_PRIORITY` (in zone, `NO_RESPONSE`, and score ≥ 0.7 or survivability gap); otherwise `AT_RISK_REACHABLE`. `NEED_HELP` always ranks above `NO_RESPONSE` at an equal score.
- **Uncertainty:** `HIGH` when `NO_RESPONSE` (state unknown), else `LOW`.
- **Queue item:** `{person_id, name, age, vulnerability_tags, score, status, uncertainty, reasons: [{factor, value, contribution}], t_evacuate_min, t_impact_min, minutes_silent, checkin_channel}`

## 10. Routing Logic (`backend/app/router.py`)

- Pick the nearest `AVAILABLE` responder with `osnma_status == "AUTHENTICATED"`; show others as "UNVERIFIED".
- **Blocked edges** = the edges in `blocked_roads.geojson`, i.e. flooded at `scenario_now` (§6.5). Edges inside the hazard that will flood later stay routable, so a green route can reach people in the zone before the water does.
- **Red route:** shortest path (by length) on the full graph, responder → person. Report how many blocked edges it crosses.
- **Green route:** shortest path on the graph with blocked edges removed, responder → person → nearest facility.
- **ETA:** route length ÷ assumed **25 km/h** (state the assumption in the UI tooltip).
- If no green route exists, return `green_route: null` and the reason; the UI shows "No safe road route — boat unit needed".
- Target response time: under 200 ms (graph preloaded).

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
| Status bar: Radar-confirmed XX% |          | T_evac vs T_impact, silent |
|   Agreement with UNOSAT XX% (if available)  | min, [Dispatch]            |
+---------------------------------------------+----------------------------+
| SHOULD: Citizen phone card drawer (EWSS alert text; replies labelled     |
| "sent via SMS / Kinéis tracker"; "Signal lost" button)                   |
+--------------------------------------------------------------------------+
```
A visible "SYNTHETIC DATA" badge sits next to people counts. Clicking a queue card centres the map on that person. The header shows "Scenario time" (`scenario_now` from `sector.json`); every `T_impact` is relative to it. Show `T_impact` as approximate (e.g. "≈ 25 min", rounded to 5 min) with the tooltip "model estimate: linear rise, 30 m DEM".

## 12. Folder Structure

```
backend/
  app/        main.py, schemas.py, routes.py, triage.py, router.py
  scripts/    seed_kherson.py
  tests/      test_triage.py, test_router.py
  data/kherson/  sector.json, s1_before.png, s1_after.png, hazard.geojson, t_impact.tif,
                 roads.graphml, blocked_roads.geojson, facilities.geojson,
                 registered_people.json, responders.json, reference_flood.geojson, metrics.json
frontend/
  src/        App.tsx, api.ts, types.ts
  src/components/  HeaderBar.tsx, KpiStrip.tsx, TacticalMap.tsx, TriageQueue.tsx, MobileDrawer.tsx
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
| Radar timing | The only usable after scene is 9 June 15:37 UTC, about 1.5 days **after** the crest, while the water was falling. The radar extent under-states the peak, and the calibrated `peak_level_m` is a lower bound | No Sentinel-1 pass over Kherson on 7–8 June. UNOSAT's reference (10 June) is also post-peak, so the comparison is fair |
| Rise model | A linear rise between two gauge timestamps. The real hydrograph probably rose fastest in the first hours. Gauge hours come from one paper we have not read directly yet | Simple, explainable and sourced. Shown as an estimate ("≈", rounded, tooltip) |
| DEM | GLO-30 is a 30 m **surface** model (rooftops, trees) with metre-level vertical error. Over a ~47 h rise, 25 min is only a few cm of water, so per-street `T_impact` is far less precise than the number suggests | Terrain evidence is hatched, gets hazard weight 0.7 and is labelled "predicted". Bilinear resampling and mask cleaning reduce visual blockiness, not error |
| Blocked roads | Fixed at `scenario_now` (option a). A route can cross an edge that floods *during* the drive (at 25 km/h a 5 km route takes ~12 min) | Keeps routing static and under 200 ms. Possible later step: block edges with `t_flood_min` < ETA to that edge |
| Evacuation time | Straight-line walk to the hazard edge; ignores the street network and water already on the way | Spec'd as optional later (network distance) |
| Hero placement | The seed script chooses `P-001`'s location so that she illustrates the survivability gap | All people are synthetic and labelled; her numbers are computed, not typed in |
| Scenario clock | `scenario_now` is a chosen demo time, not the time a real warning was issued | Labelled "Scenario time" in the UI |
