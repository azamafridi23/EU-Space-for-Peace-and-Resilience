# Phase 2 Explainer: Backend Triage, Routing & Operator API

## 1. What this phase was

Phase 2 built the in-memory Python decision engine and REST API (`backend/app/`) that loads the precomputed Kherson flood files once at startup and powers the 4-step crisis loop. In the demo flow, it directly answers **Question 2 (*"Who needs help first?"*)** through an explainable priority score and **Question 3 (*"How do we reach them?"*)** by comparing normal GPS routing against a flood-safe detour for the nearest OSNMA-authenticated responder.

## 2. How it works

Think of the backend as two pure calculators sitting behind a privacy lock: one calculator ranks residents by transparent emergency rules (**triage**), and the other finds safe road paths around flooded streets (**routing**). Nothing is fetched from the internet at runtime—every raster, polygon, and road edge is indexed in memory when the server boots (`453.9 ms`).

```mermaid
flowchart LR
    Startup["Startup Loader (data.py, 454 ms)"] -->|"Pre-indexed rasters, polygons & graphs"| State["DemoState (routes.py)"]
    State -->|"1. GET /api/sector/kherson"| Privacy["Positions Only (NOT_ASKED)"]
    State -->|"2. POST /api/scan"| Scan["Hazard + 16 Blocked Roads + Metrics"]
    State -->|"3. POST /api/checkin"| Triage["Explainable Priority Queue (26 residents; P-001 #1 at 0.964)"]
    State -->|"4. POST /api/dispatch"| Router["Red vs. Green Route (R-06 -> P-001 -> F-10 in 6.5 ms)"]
```

Step-by-step walk-through with the actual numbers from our run:

1. **Startup pre-indexing (`453.9 ms`):**
   - **FastAPI `lifespan`** (a startup hook that runs once before the server accepts requests) loads `sector.json`, `metrics.json`, the GeoJSON layers, `t_impact.tif`, `evac_dist_m.tif`, and `roads.graphml`.
   - Every resident, responder, and facility is snapped once to its nearest road intersection in metric UTM coordinates (`EPSG:32636`). For Olena Koval (`P-001`), her building pin sits **`36.9 m`** from her road node.
   - For residents in the `300 m` near-zone buffer outside the flood polygons (where `t_impact.tif` is `-1`), a precomputed **Euclidean distance transform** (nearest-cell lookup grid) assigns the nearest flood pixel's arrival time.
   - Building `G_safe` removes the **`16` already-flooded road edges** (`4.39 km`) from the `2,340`-node, `6,437`-edge Kherson drive network.
2. **Step 1 (`GET /api/sector/kherson`) — GDPR privacy gate:**
   - Before an emergency check-in is activated, the API strips names, ages, and medical/mobility tags, returning only coordinates, accuracy radii (`3–10 m`), and `checkin_status: "NOT_ASKED"` for all `150` synthetic residents.
3. **Step 2 (`POST /api/scan`) — Hazard & road verification:**
   - Returns the `603` hazard polygons, `16` blocked road LineStrings, Sentinel-1 before/after PNG URLs (`/static/kherson/...`), and precomputed `metrics.json` (`impact_area_km2 = 65.94`, `impact_area_city_bank_km2 = 14.39`, `reference_iou_city_bank = 0.736`).
4. **Step 3 (`POST /api/checkin`) — Explainable triage (`triage.py`):**
   - Unlocks the simulated multi-channel check-in replies (`119` `SAFE`, `8` `NEED_HELP`, `23` `NO_RESPONSE` across the sector; `76` residents inside or within `300 m` of the flood).
   - Computes five `0–1` factors per resident, multiplies each by its transparent weight (`survivability_gap × 2.0`, `hazard × 1.5`, `vulnerability × 1.5`, `no_reply × 1.0`, `silence × 1.0`), adds bias `-3.0` to get a linear sum (**logit**), and squashes it into `0–1` via the **sigmoid** curve $\sigma(z) = 1 / (1 + e^{-z})$.
   - **Olena Koval (`P-001`) ranks `#1`** out of `26` queued residents with **`score = 0.964`**, `status = "UNREACHABLE_HIGH_PRIORITY"`, and `uncertainty = "HIGH"`:
     - `survivability_gap = 1.0` (`+2.0`): `T_evacuate = 105.5 min > T_impact = 58.5 min`
     - `vulnerability = 1.0` (`+1.5`): `wheelchair` (`1.0`) + `lives_alone` (`0.4`)
     - `hazard = 0.7` (`+1.05`): inside `terrain` flood polygon
     - `no_reply = 1.0` (`+1.0`): `NO_RESPONSE`
     - `silence = 0.733` (`+0.733`): `22 / 30 min` silent
   - Summary counts: `124` `SAFE_CONFIRMED`, `4` `UNREACHABLE_HIGH_PRIORITY`, `22` `AT_RISK_REACHABLE`.
5. **Step 4 (`POST /api/dispatch`) — Damage-aware routing (`router.py`, `6.52 ms` median):**
   - Runs **Dijkstra's shortest-path algorithm** once on a zero-copy reversed view of `G_safe` from the resident's node to find every responder's exact flood-free driving distance, filtering to `AVAILABLE` non-boat units whose simulated **Galileo OSNMA** (Open Service Navigation Message Authentication) receiver status is `AUTHENTICATED`.
   - Any closer unit with `FAILED` or `UNAVAILABLE` OSNMA is skipped and listed in `skipped_unverified` as `"UNVERIFIED"`.
   - For `P-001`, nearest trusted road unit **`R-06`** (`warden`) is selected:
     - **Red route (standard GPS on full graph):** `5,955.1 m`, driving straight across **`1` flooded road segment**.
     - **Green route (flood-safe graph):** **`6,113.1 m`** to reach Olena (**`eta_min = 14.7 min`** at `25 km/h`, arriving ~44 minutes before floodwater reaches her street), then onward to hospital **`F-10`** (`11,902.0 m` total, `eta_total_min = 28.6 min`, `0` flooded roads crossed).
   - If flooded streets completely sever a resident from road access, the router returns `unit_id: null` (no road unit is sent), `green_route: null`, `reason: "No safe road route — boat unit needed"`, the blocked red route for visual context, and the nearest authenticated boat in `suggested_boat_unit`. In the current data this happens for one queued resident, `P-046` (boat `R-05` suggested).

## 3. How it was implemented

### Files created or updated

- [`backend/app/schemas.py`](../backend/app/schemas.py): Pydantic v2 request/response contracts with `Literal[...]` enums and `extra="forbid"`.
- [`backend/app/data.py`](../backend/app/data.py): Startup validator and indexer producing an immutable `SectorData` object (rasters, nearest-hazard EDT indices, UTM node snaps, `G` and `G_safe`). Fails startup naming the exact file if any input is missing or malformed.
- [`backend/app/triage.py`](../backend/app/triage.py): Pure functions (`evaluate_person`, `run_triage`) with zero I/O, explicit weight dictionaries, per-factor `reasons`, and `NEED_HELP`-before-`NO_RESPONSE` tie-breaking.
- [`backend/app/router.py`](../backend/app/router.py): Pure `plan_dispatch` function using two single-source Dijkstras on `G_safe` (reversed to responders, forward to facilities), min-length parallel edge selection, `skipped_unverified` tracking, and boat fallback.
- [`backend/app/routes.py`](../backend/app/routes.py) & [`backend/app/main.py`](../backend/app/main.py): FastAPI `lifespan` loader, `threading.Lock`-guarded `DemoState`, `409` step-order guards, `404` unknown-person guard, **idempotent** repeat dispatch (returning the stored dispatch without double-consuming responders), and `POST /api/reset`.
- [`backend/tests/conftest.py`](../backend/tests/conftest.py), [`backend/tests/test_triage.py`](../backend/tests/test_triage.py), [`backend/tests/test_router.py`](../backend/tests/test_router.py), [`backend/tests/test_api.py`](../backend/tests/test_api.py): `10` new automated tests (`18` total across `backend/tests/`).

### Key design decisions

- **Pre-snapping & raster indexing at startup (`data.py`):** Projecting coordinates and snapping `150` residents, `8` responders, and `95` facilities to UTM road nodes once at startup (`453.9 ms`) keeps per-click dispatch at **`6.52 ms` median** (`6.68 ms` max)—more than `30×` faster than the `200 ms` target.
- **Privacy-by-design state gate (`PersonPublic` vs. `Person`):** Separating `PersonPublic` from `Person` enforces GDPR data-minimisation in the schema itself: names, ages, and vulnerability tags cannot leak before `POST /api/checkin`.
- **Single reverse Dijkstra on `G_safe.reverse(copy=False)`:** Instead of running separate path searches from every responder or copying the graph per request, a zero-copy reverse view computes all responder safe distances in one pass, so any closer `UNVERIFIED` unit can be listed at no extra cost (none is closer for Olena, so her `skipped_unverified` is empty).

### Commands to run and how it was verified

```bash
# Run full offline backend test suite
uv run pytest backend/tests

# Start backend server on http://localhost:8000
uv run uvicorn app.main:app --reload --app-dir backend --port 8000
```

Verified via `uv run pytest backend/tests` (`18 passed` in `~2.0 s` inside a network-disabled sandbox, proving zero network calls) and full 4-step `TestClient` flow and latency benchmarks.

## 4. Honest limits

Matching [`docs/1_mvp_specification.md` §15](1_mvp_specification.md) plus Phase 2's scoring and routing assumptions:

- **Hand-set triage weights (not machine learning):** The factor weights (`2.0`, `1.5`, `1.5`, `1.0`, `1.0`), vulnerability tag table, and `-3.0` bias are transparent domain heuristics, **not** an "AI prediction" or statistically calibrated survival model. Calibrating weights with civil protection operations teams on post-incident records is on the roadmap.
- **Simulated Galileo services & OSNMA scope:** The one-way EWSS warning broadcast, the reply channels (`cell_sms`, `kineis`, `warden`), HAS responder accuracy (`0.3 m`), and OSNMA statuses are simulated. Crucially, real OSNMA lets a responder's receiver verify that Galileo navigation messages are authentic—it does **not** prove to our server that a compromised radio couldn't transmit false coordinates; we treat it strictly as a receiver trust signal (`AUTHENTICATED` vs. `UNVERIFIED`).
- **Constant `25 km/h` road speed & static road blocking:** ETAs divide road distance by a uniform `25 km/h` assumption without turn penalties, traffic, or debris slowdown, and blocked roads reflect `t_impact_min == 0` at `scenario_now` rather than dynamically blocking streets that flood mid-drive.
- **Inherited terrain, radar, and synthetic-data limits (spec §15):** Post-crest 9 June Sentinel-1 urban blindness (`terrain` weight `0.7`), 30 m surface DEM (rooftops/trees), linear 47 h water rise, flat `5.37 m` gauge peak, straight-line evacuation distance to mainland safe ground, synthetic residents/responders (`P-001` placed by constraint search), and single-operator in-memory demo state.

## 5. How to explain it in the pitch

**Pitch script (2–3 sentences):**
> "Once the flood zone is confirmed, LIFELINE EU unlocks emergency check-ins for the `76` registered vulnerable residents inside it and ranks the `26` who need help or haven't answered using an explainable priority score—putting 78-year-old wheelchair user Olena Koval `#1` at `0.964` because her `106-minute` evacuation time exceeds her `59-minute` flood arrival window. With one click, our routing engine picks the nearest unit whose receiver reports OSNMA-authenticated Galileo signals (`R-06`), shows how normal GPS would drive into a flooded street, and computes a flood-free `6.1 km` rescue route (`~15 min` ETA) onward to hospital `F-10` in `6.5 milliseconds`."

**Likely judge questions:**

1. **"Is your priority score powered by AI, and how do you justify the weights?"**
   *Answer:* Deliberately no—emergency coordinators will not dispatch scarce ambulances on a black-box neural network they can't audit. It is a transparent, rule-based priority score where every card shows the exact additive contribution of five factors (survivability gap, vulnerability, hazard evidence, silence duration, and non-response). Today the weights are hand-set; in deployment they are configurable per agency protocol and can be calibrated on historical exercise data.
2. **"Does Galileo OSNMA make your responders 'spoof-proof'?"**
   *Answer:* No, and we never claim "spoof-proof". OSNMA cryptographically authenticates the Galileo navigation data at the responder's GNSS receiver, alerting the unit if a spoofer broadcasts fake satellite navigation messages. We surface that receiver status as an operational trust signal (`AUTHENTICATED` vs. `UNVERIFIED`) when choosing which unit to dispatch.
3. **"Holding vulnerable people's medical tags in a web app sounds risky under GDPR—how do you handle privacy?"**
   *Answer:* Health and mobility tags are special-category data under GDPR Article 9. The civil protection agency stays the data controller on EU-hosted infrastructure, and its data protection officer sets the legal basis (for example, vital interests). Even in our prototype API, `GET /api/sector/kherson` enforces data minimisation: before an emergency check-in is formally activated, personal names, ages, and medical/mobility tags are locked on the server and never sent to the client.
