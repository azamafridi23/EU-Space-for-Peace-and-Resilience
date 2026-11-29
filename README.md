# LIFELINE EU

> **12th CASSINI Hackathon** (*EU Space for Peace and Resilience*) — **Challenge #2: Space-enabled crisis response and civil resilience** (Turin, Italy, 27–29 November 2026). *Team ARIADNE. A lifeline is the rope thrown to someone in danger: LIFELINE EU uses EU space data to reach the people who need help first.*

An operator console for civil protection agencies and humanitarian NGOs that connects satellite flood detection, vulnerable-resident check-ins, and damage-aware responder routing on a single historical disaster: the **Kakhovka dam breach → Kherson, Ukraine (6 June 2023)** (`bbox = [32.55, 46.58, 32.70, 46.68]`).

## Three Questions Answered

1. **What happened, and where?** Precomputed Copernicus Sentinel-1 radar change detection (`VV < -18 dB`) combined with the Copernicus GLO-30 Digital Elevation Model (DEM) maps flooded areas by evidence type (`radar`, `terrain`, `both`), identifies flooded road segments, and estimates time-to-impact ($T_{\text{impact}}$) per cell.
2. **Who needs help first?** After a simulated one-way Galileo EWSS area warning and multi-channel replies (`cell_sms`, `kineis`, `warden`), an explainable rule-based **priority score** ranks registered vulnerable residents in the zone—highlighting silent residents and anyone with a **survivability gap** ($T_{\text{evacuate}} > T_{\text{impact}}$).
3. **How do we reach them?** Compares the standard shortest route (red, crossing flooded roads) against a safe detour (green, avoiding roads flooded at `scenario_now` and continuing to an open medical/shelter facility) for the nearest responder unit with an `AUTHENTICATED` Galileo OSNMA status.

## Tech Stack

- **Backend:** Python `3.14` (`uv`), FastAPI, Uvicorn, Pydantic, NumPy, Rasterio, GeoPandas, Shapely, OSMnx, NetworkX, openEO, plus LangChain (`langchain 1.5.2`, `langgraph 1.2.24`, `langchain-anthropic 1.7.13` with `claude-opus-5-5` and deterministic `rules` fallback). Runs on `http://localhost:8000`.
- **Frontend:** Node `v25+`, React 19, Vite 8, TypeScript, Tailwind CSS v4, MapLibre GL JS (`react-map-gl`), `lucide-react`. Runs on `http://localhost:5173` and proxies `/api` and `/static` to `http://127.0.0.1:8000`.

## Setup

1. **Environment variables:**
   ```bash
   cp .env.example .env
   ```
   - `client_id` and `client_secret`: Copernicus Data Space Ecosystem (CDSE) Sentinel Hub credentials, used **only** by offline satellite seed scripts (never by the running web app).
   - `ANTHROPIC_API_KEY` *(optional)*: used **only** by `backend/app/agents/llm.py` when running **AI Agents** mode with Claude Opus 5.5 (`engine: "llm"`). If omitted—or if you start the backend with `AEGIS_AGENTS_MODE=rules`—every agent endpoint runs completely offline in deterministic rule-based fallback mode (`engine: "rules"`).

2. **Install dependencies:**
   ```bash
   uv sync
   cd frontend && npm install
   ```

## Run Commands

### Live Demo (Two Terminals)

1. **Terminal 1 — Backend API (`http://localhost:8000`):**
   ```bash
   uv run uvicorn app.main:app --reload --app-dir backend --port 8000
   ```
2. **Terminal 2 — Frontend console (`http://localhost:5173`, proxies `/api` and `/static` to `:8000`):**
   ```bash
   cd frontend && npm run dev
   ```
3. **4-Step Demo Click Path** (open `http://localhost:5173` on a `1440×900` or `1280×720` display):
   - **Step 1 — Simulate Warning** (header or right-panel action gate): loads the Kherson sector (`Scenario time: 6 Jun 2023, 18:00 (Kyiv time)`), 150 synthetic resident positions (`NOT_ASKED`, personal details locked), 8 responder units with Galileo OSNMA badges, and 95 unverified medical/shelter facilities.
   - **Step 2 — Scan & Verify Sector**: overlays precomputed Sentinel-1 VV radar imagery (Before/After toggle + opacity slider), flood polygons styled by evidence (solid red for Sentinel-1 radar, diagonal hatch for elevation-model prediction), 16 flooded road segments, KPI strip values, and the UNOSAT ICEYE validation status bar.
   - **Step 3 — Confirm & Send Warning**: simulates a one-way Galileo EWSS area broadcast and multi-channel replies (`via SMS`, `via Kinéis tracker`, `via warden`), colours map pins by triage status, and populates the 26-person Priority Rescue Queue (`Olena Koval` ranks `#1` at `0.96` with survivability gap `Needs ≈ 105 min to reach dry ground · water arrives ≈ 60 min` and per-factor "Why ranked here" bars). Use the filter chips (`All`, `Wheelchair / Med`, `Silent`, `Can't Outrun`) or click any card/pin to fly to a resident.
   - **Step 4 — Dispatch Nearest Unit**: computes and fits both the dashed red shortest route (crossing flooded streets) and the solid green flood-safe detour (`R-06` → resident → facility `F-10`). Dispatching `P-046` demonstrates the amber **"No safe road route — boat unit needed"** fallback (`R-05` suggested). Click **Reset** in the header at any point to clear backend and client state back to standby.
   - **SHOULD — Simulated Citizen Phone & Live Re-score** (available in Steps 3 & 4): click **📱 Open phone** on any queue card, pick any in-zone resident from the **📱 Resident phone** dropdown above the queue (including `SAFE_CONFIRMED` residents such as `P-008` Dmytro Tkachuk, the recommended demo person), or use a resident pin popup on the map. The floating phone card shows the area-wide one-way Galileo EWSS warning broadcast (`Received via Galileo EWSS (one-way broadcast) · simulated`) and lets you send `"I'm safe"` or `"I need help"` over a chosen return channel (`SMS`, `Kinéis tracker`, or `Local warden`) or click `"Simulate: signal lost"`—live-updating the resident's priority score, queue rank, map pin colour, and KPIs without a page reload.
   - **STRETCH — AI Agents Mode (`Manual | AI Agents` switch in header):** toggle **AI Agents** in the top bar (shows `AI: Claude Opus 5.5` or `AI offline: rule-based fallback`):
     1. **Simulate Warning**: loads the Kherson sector, synthetic residents, responders, and facilities.
     2. **Receive & Verify Alerts**: runs the Alert Verification Agent in parallel across `6` simulated multi-source alerts (`A-01`..`A-06`), displaying verdict badges (`Corroborated`, `Unconfirmed`, `Contradicted`, `Out of scope`), rule-based credibility bars, Sentinel-1 / GLO-30 / UNOSAT evidence lines, replay honesty notes, and verdict-coloured map markers + radius circles.
     3. **Human Gate 1 — Approve Incident**: click **Approve** on `A-02` (which also approves grouped duplicate `A-03` within `140 m`).
     4. **Send Warning & Build Plan**: triggers check-ins and runs the **Supervisor Agent → Flood Response Specialist → Deterministic Allocator**, producing `3` conflict-free rescue steps (`S-1` Olena Koval → `R-06`, `S-2` Valentyna Bondarenko → `request_boat` suggesting `R-05`, `S-3` Oleksandr Lysenko → `R-01`) and a collapsible **Show agent reasoning** log.
     5. **Human Gate 2 — Review & Execute**: click **Accept** / **Reject** (or reassign an eligible OSNMA-authenticated unit from the unit dropdown under **Details**), then click **Dispatch accepted** to dispatch units and render red vs. green routes on the map.

### Verification & Offline Scripts

- **Backend tests (`32` offline tests across `test_health.py`, `test_seed_data.py`, `test_triage.py`, `test_router.py`, `test_api.py`, `test_citizen_status.py`, `test_agent_tools.py`, `test_agent_verification.py`, `test_agent_response.py`):**
  ```bash
  uv run pytest backend/tests
  ```
- **Frontend typecheck, production build & lint:**
  ```bash
  cd frontend && npm run build && npm run lint
  ```
- **Offline seed pipeline (generates `backend/data/kherson/`):**
  ```bash
  uv run python backend/scripts/seed_kherson.py
  uv run python backend/scripts/seed_alerts.py
  ```
  - The **first run** of `seed_kherson.py` requires network access and `.env` (`client_id` / `client_secret`) to download and cache CDSE Sentinel-1 GeoTIFFs, the AWS Open Data GLO-30 DEM window, and OpenStreetMap layers under `backend/data/raw/kherson/` (git-ignored). **Subsequent runs** read only from `backend/data/raw/kherson/` with zero network calls (~23 s). `seed_alerts.py` reads `backend/data/kherson/` offline and writes `alerts.json`.
  - Flags: `--refresh` ignores `backend/data/raw/kherson/` caches and re-downloads; `--scenario-now ISO8601` overrides the hourly `scenario_now` search (`2023-06-06T08:00+03:00` .. `2023-06-07T09:00+03:00`) for debugging.
  - Outputs written to `backend/data/kherson/`: `sector.json`, `s1_before.png`, `s1_after.png`, `hazard.geojson`, `t_impact.tif`, `evac_dist_m.tif`, `s1_vv_db.tif`, `urban_mask.tif`, `dem_spill.tif`, `alerts.json`, `roads.graphml`, `blocked_roads.geojson`, `facilities.geojson`, `registered_people.json`, `responders.json`, `metrics.json`, and `reference_flood.geojson` (when the UNOSAT shapefile is present in `backend/data/raw/unosat/`), plus visual check `backend/data/raw/kherson/debug_quicklook.png`.
- **Sentinel-1 flood signal check (pre-Phase-1 verification script):**
  ```bash
  uv run python backend/scripts/verify_kherson_flood.py . backend/data/raw/kherson_check
  ```

## Operator Flow API (`http://localhost:8000`)

All sector datasets (`backend/data/kherson/`) load once into memory at FastAPI startup; the running server makes zero external network calls.

| Endpoint | Purpose & Guards |
| :--- | :--- |
| `GET /api/health` | Liveness check (`{"status": "ok"}`). |
| `GET /api/sector/kherson` | **Step 1 — Warning:** returns `sector`, `people` (positions + `NOT_ASKED` only before check-in; full records + triage status after), `responders`, and `facilities`. Never mutates state. |
| `POST /api/scan` | **Step 2 — Scan & Verify:** unlocks `hazard` and `blocked_roads` GeoJSONs, Sentinel-1 `/static/kherson/s1_{before,after}.png` overlay metadata, and `metrics`. |
| `POST /api/checkin` | **Step 3 — Check-in & Triage:** unlocks check-in replies, computes the explainable ranked `triage_queue`, `counts`, and updated `metrics` (`409` if called before `/api/scan`). |
| `POST /api/citizen-status` | **SHOULD — Citizen Phone Reply:** body `{"person_id": "P-008", "status": "NEED_HELP", "channel": "kineis"}` (`status` ∈ `SAFE \| NEED_HELP \| SIGNAL_LOST`; `channel` ∈ `cell_sms \| kineis \| warden` required for `SAFE`/`NEED_HELP`, omitted or `null` for `SIGNAL_LOST` else `422`; `409` before check-in, `404` on unknown ID). Applies an in-memory override, re-runs triage, and returns `{person, triage_queue, counts, metrics, previous_rank, new_rank}`. |
| `POST /api/dispatch` | **Step 4 — Dispatch:** body `{"person_id": "P-001", "unit_id"?: "R-06"}`. Selects nearest `AVAILABLE` `AUTHENTICATED` non-boat responder on the safe graph (or validates an explicit `unit_id`), returning `red_route`, `green_route`, `blocked_crossed`, `eta_min`, `eta_total_min`, `destination_facility`, and `skipped_unverified` (`409` before check-in, `404` on unknown ID, `422` on ineligible `unit_id`; idempotent on repeat calls). If no safe road route exists, it returns `unit_id: null`, `green_route: null`, the reason "No safe road route — boat unit needed" and a `suggested_boat_unit`. |
| `GET /api/agents/status` | **STRETCH — Agent Engine Status:** returns `{engine: "llm" \| "rules", model: "claude-opus-5-5", api_key_present: bool}`. |
| `POST /api/agents/verify` | **STRETCH — Alert Verification Agent:** auto-unlocks scan if needed, verifies all `6` simulated alerts (`A-01`..`A-06`), and returns ranked `alerts`, `engine`, `model`, and `trace`. |
| `POST /api/agents/incidents/{alert_id}/decision` | **STRETCH — Human Gate 1:** body `{"decision": "approve" \| "dismiss"}` (`409` before `/verify`, `422` if approving `OUT_OF_SCOPE`). Applies the decision across the alert's duplicate group (`G-...`). |
| `POST /api/agents/plan` | **STRETCH — Supervisor + Flood Specialist:** requires `>= 1` approved incident and check-in unlocked (`409` otherwise). Merges approved groups into incidents and returns conflict-free `steps`, `summary`, `routed_to_human`, `allocation_notes`, `engine`, and `trace`. |
| `POST /api/agents/plan/steps/{step_id}` | **STRETCH — Human Gate 2 (Step Review):** body `{"status": "accepted" \| "rejected", "unit_id"?: "R-08"}` (`409` before `/plan`, `422` on unavailable/unauthenticated/conflicting `unit_id`). |
| `POST /api/agents/plan/execute` | **STRETCH — Execute Plan:** dispatches all `"accepted"` road steps via the router (`409` before `/plan`) and returns `{executed_step_ids, dispatches, steps, responders}`. |
| `POST /api/reset` | Resets scan, check-in, citizen-status overrides, agent inbox/plan state, and responder `DISPATCHED` states back to `IDLE` (`{"ok": true}`). |

Example 4-step `curl` walkthrough (with the backend running on `:8000`):

```bash
# 1. Load Kherson sector (positions only, checkin_status = NOT_ASKED)
curl -s http://localhost:8000/api/sector/kherson | head -c 300

# 2. Scan & verify hazard + blocked roads
curl -s -X POST http://localhost:8000/api/scan | head -c 300

# 3. Trigger warning & multi-channel check-in -> ranked rescue queue
curl -s -X POST http://localhost:8000/api/checkin | head -c 400

# 3b. (SHOULD) Simulate resident P-008 calling for help via Kinéis tracker -> enters queue at #2
curl -s -X POST http://localhost:8000/api/citizen-status \
  -H "Content-Type: application/json" \
  -d '{"person_id": "P-008", "status": "NEED_HELP", "channel": "kineis"}' | head -c 400

# 3c. (SHOULD) Simulate signal lost on P-008 -> status unknown (uncertainty HIGH)
curl -s -X POST http://localhost:8000/api/citizen-status \
  -H "Content-Type: application/json" \
  -d '{"person_id": "P-008", "status": "SIGNAL_LOST"}' | head -c 400

# 4. Dispatch nearest OSNMA-authenticated responder to hero P-001 (Olena Koval)
curl -s -X POST http://localhost:8000/api/dispatch \
  -H "Content-Type: application/json" \
  -d '{"person_id": "P-001"}' | head -c 400

# Reset back to clean IDLE state
curl -s -X POST http://localhost:8000/api/reset
```

Example AI Agents `curl` walkthrough (works in both `llm` mode and offline `AEGIS_AGENTS_MODE=rules` mode):

```bash
# 1. Check active engine ("llm" with ANTHROPIC_API_KEY, otherwise "rules")
curl -s http://localhost:8000/api/agents/status

# 2. Verify all 6 simulated multi-source alerts (auto-runs sector scan if needed)
curl -s -X POST http://localhost:8000/api/agents/verify | head -c 400

# 3. Gate 1: Approve flood alert A-02 (also approves duplicate A-03 in group G-A-02)
curl -s -X POST http://localhost:8000/api/agents/incidents/A-02/decision \
  -H "Content-Type: application/json" \
  -d '{"decision": "approve"}' | head -c 300

# 4. Trigger warning check-ins & build conflict-free Supervisor + Flood Specialist plan
curl -s -X POST http://localhost:8000/api/checkin > /dev/null
curl -s -X POST http://localhost:8000/api/agents/plan | head -c 500

# 5. Gate 2: Accept step S-1 (Olena Koval -> R-06) and execute accepted dispatches
curl -s -X POST http://localhost:8000/api/agents/plan/steps/S-1 \
  -H "Content-Type: application/json" \
  -d '{"status": "accepted"}' | head -c 300
curl -s -X POST http://localhost:8000/api/agents/plan/execute | head -c 400
```

## Scope & Simulation Honesty

- **Offline satellite processing:** All Copernicus Sentinel-1 and DEM rasters are processed offline into `backend/data/kherson/`. The running console makes **no** live CDSE calls.
- **Synthetic people & responders:** All registered people and responder units are synthetic (`"synthetic": true` in data and badged `SYNTHETIC DATA` in the UI) and placed on the right (city) bank of Kherson.
- **Accurate Galileo representation (simulated):**
  - **EWSS** broadcasts warnings **one-way**; citizen replies arrive via `cell_sms`, `kineis`, or `warden`.
  - **OSNMA** is a navigation-message authentication trust signal on responder/convoy receivers (never described as "spoof-proof").
  - **HAS** (~20 cm accuracy) applies to equipped responder vehicles only; citizen positions carry a 3–10 m GNSS accuracy radius.
- **Explainable triage & AI-assisted planning:** Priority scores and alert credibility scores use transparent rule weights and per-factor contributions. In **AI Agents** mode, agents orchestrate tools and explain findings (`corroborated / unconfirmed / contradicted / out of scope`), deterministic Python code computes every verdict, score, route, and conflict-free unit assignment across two human approval gates, and the `9 June 2023` Sentinel-1 radar scene is explicitly flagged as a post-scenario replay (`+72.6 h` after `scenario_now`).

## Scenario & Data Sources

- **Copernicus Data Space Ecosystem (CDSE):** Sentinel-1 IW GRD (`SIGMA0_ELLIPSOID`, pinned ascending scenes `2023-05-28T15:36:57Z` and `2023-06-09T15:36:57Z`) via Sentinel Hub Process API (`https://sh.dataspace.copernicus.eu/api/v1/process`).
- **Copernicus DEM GLO-30:** tile `N46_00_E032_00` from the public Copernicus DEM mirror on AWS Open Data (`https://copernicus-dem-30m.s3.amazonaws.com/`). CDSE's Process API denies GLO-30 to our account and defaults to GLO-90. Credit: Copernicus DEM, produced using Copernicus WorldDEM™ (© DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018), provided under COPERNICUS by the European Union and ESA.
- **Validation reference:** UNOSAT activation `FL20230606UKR`, layer `ICEYE_20230607_FloodExtent_KhersonskaOblast_UKR` (ICEYE SAR, 7 June 2023), from `https://unosat.org/static/unosat_filesystem/3617/FL20230606UKR_SHP.zip`. Place the unzipped `FL20230606UKR_SHP/` folder in `backend/data/raw/unosat/` (git-ignored). Credit UNOSAT when showing it.
- **Breach timing (~02:54 EEST, 6 June 2023):** NORSAR seismic detection (`https://www.norsar.no/`).
- **Kherson flood peak & gauge timing:** UN OCHA Ukraine *Kakhovka Dam — Flash Update #6* (14 June 2023, ~5.6 m peak on 8 June, `https://www.unocha.org/`) and ResearchGate publication `373313347` (`https://www.researchgate.net/publication/373313347`, also cited by Truth Hounds, for the 6 June 04:00 EEST 0.31 m → 8 June 03:00 EEST 5.68 m gauge window).
- **Road network & facilities:** OpenStreetMap contributors via Overpass API / OSMnx (`https://www.openstreetmap.org/copyright`).

## Documentation

- [Project Description](docs/0_project_description.md)
- [MVP Specification](docs/1_mvp_specification.md)
- [Phase 0 Explainer — Scaffolding](docs/2_phase0_scaffolding.md)
- [Phase 1 Explainer — Offline Seed Pipeline](docs/3_phase1_seed_pipeline.md)
- [Phase 2 Explainer — Backend Triage, Routing & API](docs/4_phase2_backend.md)
- [Phase 3 Explainer — Frontend Map & 4-Step Operator Flow](docs/5_phase3_frontend.md)
- [Phase 4a Explainer — Citizen Phone Card & Live Re-score](docs/6_phase4a_citizen_phone_card.md)
- [Phase 4b Explainer — AI Agent Layer](docs/7_phase4b_ai_agents.md)
