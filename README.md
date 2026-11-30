<div align="center">

# LIFELINE EU

**From hundreds of requests to a verified rescue plan in seconds.**

An operator console for civil protection agencies and humanitarian NGOs, built on Copernicus and Galileo.

**Team ARIADNE** · 12th CASSINI Hackathon *(EU Space for Peace and Resilience)* · **Challenge #2: Space-enabled crisis response and civil resilience** · Turin, 27–29 November 2026

[**▶ Live demo**](https://aegis-eu-demo-1047660479056.europe-west1.run.app/) · [**Project report (PDF)**](presentation/LIFELINE-EU-Report.pdf) · [**Pitch deck (PDF)**](presentation/LIFELINE%20EU%20Pitch%20Deck-%20V2%20PDF.pdf) · [**Architecture animation**](presentation/lifeline-agent-flow-light-1080p.mp4)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="presentation/lifeline-agent-flow-dark-1280.gif">
  <img src="presentation/lifeline-agent-flow-light-1280.gif" alt="Animated architecture: incoming alerts are checked by verification agents, approved by an operator, routed by a supervisor to a flood specialist agent that uses Copernicus and Galileo tools, reviewed by an operator, then dispatched to OSNMA-authenticated rescue units" width="100%">
</picture>

<sub>One alert, then a surge: verification agents scale out, humans approve at two gates, and deterministic tools compute every verdict, score and route.</sub>

</div>

---

## Contents

- [The problem](#the-problem)
- [What LIFELINE EU does](#what-lifeline-eu-does)
- [Features](#features)
- [Architecture](#architecture)
- [EU space technologies](#eu-space-technologies)
- [Results on a real disaster](#results-on-a-real-disaster)
- [Presentation materials](#presentation-materials)
- [Getting started](#getting-started)
- [Demo walkthrough](#demo-walkthrough)
- [API reference](#api-reference)
- [Testing and offline scripts](#testing-and-offline-scripts)
- [Scope and simulation honesty](#scope-and-simulation-honesty)
- [Data sources](#data-sources)
- [Team](#team)
- [Documentation](#documentation)

---

## The problem

When a disaster strikes, emergency centres receive hundreds of requests at once: 112 calls, citizen apps, social media and sensors. Many are duplicates and some are wrong. Operators check each one by hand against maps and reports, then plan by hand: who goes first, which team, which road is still open. Every minute spent checking and planning is a minute in which people wait.

Floods alone caused 47% of the EU’s €822 bn of weather- and climate-related losses between 1980 and 2024 (European Environment Agency), and the same overload hits wildfires and earthquakes.

## What LIFELINE EU does

LIFELINE EU answers three questions on one real, historical disaster: the **Kakhovka dam breach → Kherson, Ukraine (6 June 2023)**, sector `bbox = [32.55, 46.58, 32.70, 46.68]`.

| # | Question | What the operator gets |
| :-: | :--- | :--- |
| 1 | **What happened, and where?** | Flood hazard area from Copernicus Sentinel-1 radar change detection (`VV < −18 dB`) and the Copernicus GLO-30 elevation model, styled by evidence (`radar`, `terrain`, `both`); flooded road segments; estimated time-to-impact ($T_{\text{impact}}$) per cell. |
| 2 | **Who needs help first?** | After a simulated one-way Galileo EWSS warning and replies over `cell_sms`, `kineis` or `warden`, an explainable rule-based **priority score** ranks vulnerable residents, highlighting silent residents and anyone with a **survivability gap** ($T_{\text{evacuate}} > T_{\text{impact}}$). |
| 3 | **How do we reach them?** | The standard shortest route (red, crossing flooded roads) next to a safe detour (green, avoiding roads flooded at `scenario_now` and continuing to an open medical/shelter facility) for the nearest responder with an `AUTHENTICATED` Galileo OSNMA status. |

The name: a lifeline is the rope thrown to someone in danger. LIFELINE EU uses EU space data to reach the people who need help first.

## Features

**Operator console (Manual mode)**
- 🛰️ **Satellite flood overlay:** Sentinel-1 before/after imagery with a toggle and opacity slider; flood polygons styled by evidence (solid for radar, hatched for elevation-model prediction); 16 blocked road segments.
- 📊 **KPI strip and validation bar:** hazard area, people in zone, silent residents and OSNMA-verified units, plus agreement with the UNOSAT reference map, all computed from data (no hard-coded metrics).
- 📋 **Priority rescue queue:** ranked residents with per-factor “Why ranked here” bars and filter chips (`All`, `Wheelchair / Med`, `Silent`, `Can't Outrun`).
- 🧭 **Safe routing:** red “normal GPS” route vs. green flood-safe route, ETA, destination facility, and a **boat fallback** when no safe road route exists.
- 📱 **Simulated citizen phone:** shows the one-way EWSS broadcast and lets a resident reply “I'm safe” / “I need help” over SMS, Kinéis or a local warden, or lose signal, re-scoring the queue live.

**AI Agents mode**
- 🤖 **Alert verification agent:** checks each simulated multi-source alert against radar, terrain, the UNOSAT reference map and nearby reports, and labels it `corroborated`, `unconfirmed`, `contradicted` or `out of scope` with a rule-based credibility score.
- 🧑‍⚖️ **Human gate 1:** the operator approves or dismisses each incident (duplicates are grouped).
- 🧠 **Supervisor → flood specialist agent:** routes incidents by hazard type and drafts a conflict-free rescue plan; a deterministic allocator assigns the nearest available OSNMA-authenticated unit.
- ✅ **Human gate 2:** the operator accepts, rejects or reassigns each step, then dispatches.
- 🔍 **Show agent reasoning:** a collapsible log of every tool call and explanation.
- 🔌 **Works offline:** without an API key the same flow runs in deterministic `rules` mode.

## Architecture

<p align="center">
  <img src="presentation/lifeline-agent-flow-light-phase2.png" alt="Architecture still: surge of alerts handled by parallel verification agents, two operator gates, supervisor and flood specialist agent with Copernicus and Galileo tools, and OSNMA-authenticated rescue units" width="100%">
</p>

```text
 Incoming requests ──► Verification agent ──► Operator ──► Supervisor agent ──► Operator ──► Dispatch
 (112, app, social,     (one run per alert)    Gate 1      └► Flood specialist   Gate 2     (OSNMA-authenticated
  sensors, Kinéis)              │                              │                          units + safe routes)
                                ▼                              ▼
                  Evidence tools (deterministic)     Planning tools (deterministic)
                  radar · terrain · UNOSAT map ·     priority score · safe router ·
                  related reports · people at risk   responder pool · nearest boat
                                ▲                              ▲
                                └──────── Precomputed Kherson data ────────┘
                  Offline seed pipeline: Sentinel-1 (CDSE) + DEM GLO-30 + OpenStreetMap
                  → hazard map · time-to-impact grid · blocked roads   (no satellite calls at runtime)
```

**Design principle:** AI agents orchestrate and explain; deterministic Python tools compute every verdict, credibility score, priority score, ETA and route; two human approval gates sit between verification, planning and dispatch.

| Layer | Stack |
| :--- | :--- |
| **Backend** | Python `3.14` (`uv`), FastAPI, Uvicorn, Pydantic, NumPy, Rasterio, GeoPandas, Shapely, OSMnx, NetworkX, openEO |
| **Agents** | LangChain `1.5.2`, LangGraph `1.2.24`, `langchain-anthropic 1.7.13` with `claude-opus-5-5`; deterministic `rules` fallback |
| **Frontend** | React 19, Vite 8, TypeScript, Tailwind CSS v4, MapLibre GL JS (`react-map-gl`), `lucide-react` |
| **Deployment** | Docker image on Google Cloud Run (see [`Dockerfile`](Dockerfile)) |

## EU space technologies

| Technology | How LIFELINE EU uses it | In the prototype |
| :--- | :--- | :--- |
| **Copernicus Sentinel-1** | Radar before (28 May) and after (9 Jun 2023) shows new water through cloud and at night; maps the flood and checks alerts. | Real data, processed offline |
| **Copernicus DEM GLO-30** | Shows which streets lie below the flood level (including city areas radar sees poorly) and when water reaches them. | Real data |
| **Reference flood maps** | UNOSAT’s independent map (7 Jun 2023) validates our flood area and gives a second check on alerts; Copernicus EMS rapid maps fill this role in production. | Real data |
| **Galileo OSNMA** | Authenticated positions for rescue vehicles; only authenticated units are dispatched. A trust signal, not a guarantee. | Simulated |
| **Galileo HAS** | ~20 cm positioning for equipped responder vehicles. Citizens’ phones use a 3–10 m accuracy radius. | Simulated |
| **Galileo EWSS** | Broadcasts the public warning to phones in the area (one-way). Replies come back via SMS, Kinéis or wardens. | Simulated |

## Results on a real disaster

Kakhovka dam breach → Kherson, scenario time 6 June 2023, 18:00 (Kyiv). All values come from [`backend/data/kherson/metrics.json`](backend/data/kherson/metrics.json) or measured runs.

| Metric | Value |
| :--- | :--- |
| Flood hazard area | **65.94 km²** (14.39 km² on the city bank) |
| Agreement with UNOSAT flood map (IoU) | **0.893** overall · 0.736 city bank |
| Blocked roads at demo time | **16** segments (4.39 km) |
| Synthetic residents in the flood zone | **76** of 150 |
| OSNMA-authenticated responder units | **6** of 8 |
| Speed in AI Agents mode | ~6 s to verify 6 alerts · ~30 s to draft a plan · < 0.2 s per safe route |

The hero resident `P-001` (Olena Koval) ranks **#1** with a factor-by-factor explanation; the red route crosses a blocked road while the green route crosses none and ends at a facility.

## Presentation materials

Everything for the pitch lives in [`presentation/`](presentation/):

| File | What it is |
| :--- | :--- |
| [`LIFELINE-EU-Report.pdf`](presentation/LIFELINE-EU-Report.pdf) | **2-page project report** with architecture figure, results and demo link |
| [`lifeline-eu-report.html`](presentation/lifeline-eu-report.html) | Source of the report (edit, then re-print to PDF) |
| [`LIFELINE EU Pitch Deck- V2 PDF.pdf`](presentation/LIFELINE%20EU%20Pitch%20Deck-%20V2%20PDF.pdf) | **Final pitch deck** (PDF, viewable on GitHub) |
| [`LIFELINE EU Pitch Deck - FINAL.pptx`](presentation/LIFELINE%20EU%20Pitch%20Deck%20-%20FINAL.pptx) | Final pitch deck (editable PowerPoint) |
| [`lifeline-agent-flow.html`](presentation/lifeline-agent-flow.html) | **Interactive architecture animation**: open in a browser; light/dark, 0.75× speed, *One alert* / *Surge* / *Full flow* modes |
| `lifeline-agent-flow-{light,dark}-1080p.mp4` | Animation as 1080p video, for slides |
| `lifeline-agent-flow-{light,dark}-1280.gif` | Animation as GIF (used at the top of this README) |
| `lifeline-agent-flow-{light,dark}-phase1.png` / `-phase2.png` | Still frames: one alert, and the surge |
| [`old versions/`](presentation/old%20versions/) | Earlier AEGIS-EU diagram versions, kept for reference |

To rebuild the report PDF after editing its HTML (from `presentation/`):

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-pdf-header-footer \
  --print-to-pdf="$PWD/LIFELINE-EU-Report.pdf" "file://$PWD/lifeline-eu-report.html"
```

## Getting started

### Prerequisites
- Python `3.14` with [`uv`](https://docs.astral.sh/uv/)
- Node `v25+` and npm

### 1. Environment variables

```bash
cp .env.example .env
```

| Variable | Needed for | If missing |
| :--- | :--- | :--- |
| `client_id`, `client_secret` | Copernicus Data Space Ecosystem (CDSE) credentials, used **only** by the offline seed scripts | Not needed to run the app: precomputed data is committed |
| `ANTHROPIC_API_KEY` *(optional)* | **AI Agents** mode with Claude Opus 5.5 (`engine: "llm"`), used only by `backend/app/agents/llm.py` | Every agent endpoint runs offline in deterministic `rules` mode. Force this with `AEGIS_AGENTS_MODE=rules`. |

### 2. Install dependencies

```bash
uv sync
cd frontend && npm install
```

### 3. Run locally (two terminals)

```bash
# Terminal 1 — backend API on http://localhost:8000
uv run uvicorn app.main:app --reload --app-dir backend --port 8000

# Terminal 2 — operator console on http://localhost:5173 (proxies /api and /static to :8000)
cd frontend && npm run dev
```

Open `http://localhost:5173` on a `1440×900` or `1280×720` display.

## Demo walkthrough

### Manual mode — 4 steps
1. **Simulate Warning:** loads the Kherson sector (`Scenario time: 6 Jun 2023, 18:00 (Kyiv time)`), 150 synthetic resident positions (`NOT_ASKED`, personal details locked), 8 responder units with Galileo OSNMA badges, and 95 unverified medical/shelter facilities.
2. **Scan & Verify Sector:** overlays Sentinel-1 VV radar imagery (Before/After toggle + opacity slider), flood polygons styled by evidence (solid red for radar, diagonal hatch for elevation-model prediction), 16 flooded road segments, KPI values, and the UNOSAT validation status bar.
3. **Confirm & Send Warning:** simulates a one-way Galileo EWSS broadcast and multi-channel replies (`via SMS`, `via Kinéis tracker`, `via warden`), colours map pins by triage status, and fills the 26-person Priority Rescue Queue. `Olena Koval` ranks `#1` at `0.96` with survivability gap `Needs ≈ 105 min to reach dry ground · water arrives ≈ 60 min`.
4. **Dispatch Nearest Unit:** draws the dashed red shortest route (crossing flooded streets) and the solid green flood-safe detour (`R-06` → resident → facility `F-10`). Dispatching `P-046` shows the amber **“No safe road route — boat unit needed”** fallback (`R-05` suggested). **Reset** in the header clears everything back to standby.

**Simulated citizen phone (Steps 3 & 4):** click **📱 Open phone** on a queue card, pick a resident from the **📱 Resident phone** dropdown (e.g. `P-008` Dmytro Tkachuk), or use a map pin popup. Send `"I'm safe"` / `"I need help"` over `SMS`, `Kinéis tracker` or `Local warden`, or click `"Simulate: signal lost"`; the priority score, rank, pin colour and KPIs update live.

### AI Agents mode
Switch **Manual | AI Agents** in the header (shows `AI: Claude Opus 5.5` or `AI offline: rule-based fallback`).
1. **Simulate Warning:** loads sector, residents, responders and facilities.
2. **Receive & Verify Alerts:** runs the verification agent in parallel over `6` simulated alerts (`A-01`..`A-06`) with verdict badges, credibility bars, Sentinel-1 / GLO-30 / UNOSAT evidence, replay notes and verdict-coloured map markers.
3. **Human Gate 1:** click **Approve** on `A-02` (also approves duplicate `A-03` within `140 m`).
4. **Send Warning & Build Plan:** runs **Supervisor → Flood Specialist → Deterministic Allocator**, producing `3` conflict-free steps (`S-1` Olena Koval → `R-06`, `S-2` Valentyna Bondarenko → `request_boat` suggesting `R-05`, `S-3` Oleksandr Lysenko → `R-01`) and a collapsible **Show agent reasoning** log.
5. **Human Gate 2:** **Accept** / **Reject** each step (or reassign an eligible OSNMA-authenticated unit under **Details**), then **Dispatch accepted** to render red vs. green routes.

## API reference

The backend (`http://localhost:8000`) loads all sector data from `backend/data/kherson/` into memory at startup and makes **no** external network calls while running.

| Endpoint | Purpose & guards |
| :--- | :--- |
| `GET /api/health` | Liveness check (`{"status": "ok"}`). |
| `GET /api/sector/kherson` | **Step 1:** returns `sector`, `people` (positions + `NOT_ASKED` before check-in; full records + triage status after), `responders`, `facilities`. Never mutates state. |
| `POST /api/scan` | **Step 2:** unlocks `hazard` and `blocked_roads` GeoJSONs, Sentinel-1 `/static/kherson/s1_{before,after}.png` overlay metadata, and `metrics`. |
| `POST /api/checkin` | **Step 3:** unlocks check-in replies; returns the ranked `triage_queue`, `counts` and `metrics` (`409` before `/api/scan`). |
| `POST /api/citizen-status` | **Citizen reply:** body `{"person_id": "P-008", "status": "NEED_HELP", "channel": "kineis"}` (`status` ∈ `SAFE \| NEED_HELP \| SIGNAL_LOST`; `channel` ∈ `cell_sms \| kineis \| warden`, required for `SAFE`/`NEED_HELP`, omitted or `null` for `SIGNAL_LOST`, else `422`; `409` before check-in, `404` on unknown ID). Re-runs triage and returns `{person, triage_queue, counts, metrics, previous_rank, new_rank}`. |
| `POST /api/dispatch` | **Step 4:** body `{"person_id": "P-001", "unit_id"?: "R-06"}`. Picks the nearest `AVAILABLE` `AUTHENTICATED` non-boat responder on the safe graph (or validates `unit_id`); returns `red_route`, `green_route`, `blocked_crossed`, `eta_min`, `eta_total_min`, `destination_facility`, `skipped_unverified` (`409` before check-in, `404` unknown ID, `422` ineligible unit; idempotent). With no safe road route: `unit_id: null`, `green_route: null`, reason “No safe road route — boat unit needed” and `suggested_boat_unit`. |
| `GET /api/agents/status` | Agent engine: `{engine: "llm" \| "rules", model: "claude-opus-5-5", api_key_present: bool}`. |
| `POST /api/agents/verify` | Verification agent: auto-unlocks scan if needed, verifies the `6` simulated alerts, returns ranked `alerts`, `engine`, `model`, `trace`. |
| `POST /api/agents/incidents/{alert_id}/decision` | **Human Gate 1:** body `{"decision": "approve" \| "dismiss"}` (`409` before `/verify`, `422` approving `OUT_OF_SCOPE`). Applies across the duplicate group (`G-...`). |
| `POST /api/agents/plan` | Supervisor + flood specialist: needs `>= 1` approved incident and check-in (`409` otherwise). Returns conflict-free `steps`, `summary`, `routed_to_human`, `allocation_notes`, `engine`, `trace`. |
| `POST /api/agents/plan/steps/{step_id}` | **Human Gate 2:** body `{"status": "accepted" \| "rejected", "unit_id"?: "R-08"}` (`409` before `/plan`, `422` on unavailable/unauthenticated/conflicting unit). |
| `POST /api/agents/plan/execute` | Dispatches all accepted road steps (`409` before `/plan` or if the plan is out of date); returns `{executed_step_ids, dispatches, steps, responders}`. |
| `POST /api/reset` | Resets scan, check-in, citizen overrides, agent state and responder `DISPATCHED` states (`{"ok": true}`). |

<details>
<summary><b>Example <code>curl</code> walkthroughs</b></summary>

Manual 4-step flow (backend on `:8000`):

```bash
# 1. Load Kherson sector (positions only, checkin_status = NOT_ASKED)
curl -s http://localhost:8000/api/sector/kherson | head -c 300

# 2. Scan & verify hazard + blocked roads
curl -s -X POST http://localhost:8000/api/scan | head -c 300

# 3. Trigger warning & multi-channel check-in -> ranked rescue queue
curl -s -X POST http://localhost:8000/api/checkin | head -c 400

# 3b. Simulate resident P-008 calling for help via Kinéis tracker -> enters queue at #2
curl -s -X POST http://localhost:8000/api/citizen-status \
  -H "Content-Type: application/json" \
  -d '{"person_id": "P-008", "status": "NEED_HELP", "channel": "kineis"}' | head -c 400

# 3c. Simulate signal lost on P-008 -> status unknown (uncertainty HIGH)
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

AI Agents flow (works in `llm` mode and offline `AEGIS_AGENTS_MODE=rules` mode):

```bash
# 1. Check active engine ("llm" with ANTHROPIC_API_KEY, otherwise "rules")
curl -s http://localhost:8000/api/agents/status

# 2. Verify all 6 simulated multi-source alerts (auto-runs sector scan if needed)
curl -s -X POST http://localhost:8000/api/agents/verify | head -c 400

# 3. Gate 1: approve flood alert A-02 (also approves duplicate A-03 in group G-A-02)
curl -s -X POST http://localhost:8000/api/agents/incidents/A-02/decision \
  -H "Content-Type: application/json" \
  -d '{"decision": "approve"}' | head -c 300

# 4. Trigger warning check-ins & build the Supervisor + Flood Specialist plan
curl -s -X POST http://localhost:8000/api/checkin > /dev/null
curl -s -X POST http://localhost:8000/api/agents/plan | head -c 500

# 5. Gate 2: accept step S-1 (Olena Koval -> R-06) and execute accepted dispatches
curl -s -X POST http://localhost:8000/api/agents/plan/steps/S-1 \
  -H "Content-Type: application/json" \
  -d '{"status": "accepted"}' | head -c 300
curl -s -X POST http://localhost:8000/api/agents/plan/execute | head -c 400
```

</details>

## Testing and offline scripts

```bash
# Backend tests (34 offline tests: health, seed data, triage, router, API,
# citizen status, agent tools, agent verification, agent response)
uv run pytest backend/tests

# Frontend typecheck, production build and lint
cd frontend && npm run build && npm run lint

# Offline seed pipeline (regenerates backend/data/kherson/)
uv run python backend/scripts/seed_kherson.py
uv run python backend/scripts/seed_alerts.py

# Sentinel-1 flood signal check (pre-Phase-1 verification script)
uv run python backend/scripts/verify_kherson_flood.py . backend/data/raw/kherson_check
```

<details>
<summary><b>Seed pipeline details</b></summary>

- The **first run** of `seed_kherson.py` needs network access and `.env` (`client_id` / `client_secret`) to download and cache CDSE Sentinel-1 GeoTIFFs, the AWS Open Data GLO-30 DEM window and OpenStreetMap layers under `backend/data/raw/kherson/` (git-ignored). **Later runs** read only from that cache with zero network calls (~23 s). `seed_alerts.py` reads `backend/data/kherson/` offline and writes `alerts.json`.
- Flags: `--refresh` ignores the caches and re-downloads; `--scenario-now ISO8601` overrides the hourly `scenario_now` search (`2023-06-06T08:00+03:00` .. `2023-06-07T09:00+03:00`) for debugging.
- Outputs in `backend/data/kherson/`: `sector.json`, `s1_before.png`, `s1_after.png`, `hazard.geojson`, `t_impact.tif`, `evac_dist_m.tif`, `s1_vv_db.tif`, `urban_mask.tif`, `dem_spill.tif`, `alerts.json`, `roads.graphml`, `blocked_roads.geojson`, `facilities.geojson`, `registered_people.json`, `responders.json`, `metrics.json`, and `reference_flood.geojson` (when the UNOSAT shapefile is in `backend/data/raw/unosat/`), plus the visual check `backend/data/raw/kherson/debug_quicklook.png`.

</details>

## Scope and simulation honesty

- **Offline satellite processing:** all Copernicus Sentinel-1 and DEM rasters are processed offline into `backend/data/kherson/`. The running console makes **no** live CDSE calls; the imagery is a replay of June 2023.
- **Synthetic people and responders:** all residents and responder units are synthetic (`"synthetic": true` in data, `SYNTHETIC DATA` badge in the UI) and placed on the right (city) bank of Kherson.
- **Galileo is simulated and described accurately:**
  - **EWSS** broadcasts warnings **one-way**; citizen replies arrive via `cell_sms`, `kineis` or `warden`.
  - **OSNMA** is a navigation-message authentication trust signal on responder/convoy receivers (never “spoof-proof”).
  - **HAS** (~20 cm) applies to equipped responder vehicles only; citizen positions carry a 3–10 m accuracy radius.
- **Explainable triage and AI-assisted planning:** priority and credibility scores use transparent rule weights with per-factor contributions. Agents orchestrate tools and explain findings; deterministic code computes every verdict, score, route and unit assignment across two human approval gates. The `9 June 2023` Sentinel-1 scene is flagged as a post-scenario replay (`+72.6 h` after `scenario_now`).
- **Known limits:** radar sees little new water inside the city (urban double-bounce, post-crest), so terrain fills the gap; the DEM includes buildings; one test sector only. See spec §15.

## Data sources

- **Copernicus Data Space Ecosystem (CDSE):** Sentinel-1 IW GRD (`SIGMA0_ELLIPSOID`, pinned ascending scenes `2023-05-28T15:36:57Z` and `2023-06-09T15:36:57Z`) via the Sentinel Hub Process API (`https://sh.dataspace.copernicus.eu/api/v1/process`).
- **Copernicus DEM GLO-30:** tile `N46_00_E032_00` from the public Copernicus DEM mirror on AWS Open Data (`https://copernicus-dem-30m.s3.amazonaws.com/`); CDSE’s Process API denies GLO-30 to our account and defaults to GLO-90. Credit: Copernicus DEM, produced using Copernicus WorldDEM™ (© DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018), provided under COPERNICUS by the European Union and ESA.
- **Validation reference:** UNOSAT activation `FL20230606UKR`, layer `ICEYE_20230607_FloodExtent_KhersonskaOblast_UKR` (ICEYE SAR, 7 June 2023), from `https://unosat.org/static/unosat_filesystem/3617/FL20230606UKR_SHP.zip`. Place the unzipped `FL20230606UKR_SHP/` folder in `backend/data/raw/unosat/` (git-ignored). Credit UNOSAT when showing it.
- **Breach timing (~02:54 EEST, 6 June 2023):** NORSAR seismic detection (`https://www.norsar.no/`).
- **Kherson flood peak and gauge timing:** UN OCHA Ukraine *Kakhovka Dam — Flash Update #6* (14 June 2023, ~5.6 m peak on 8 June, `https://www.unocha.org/`) and ResearchGate publication `373313347` (`https://www.researchgate.net/publication/373313347`, also cited by Truth Hounds) for the 6 June 04:00 EEST 0.31 m → 8 June 03:00 EEST 5.68 m gauge window.
- **Road network and facilities:** OpenStreetMap contributors via Overpass API / OSMnx (`https://www.openstreetmap.org/copyright`).
- **Market figures (pitch):** MarketsandMarkets, Incident and Emergency Management Market ($137 bn in 2024 → $196 bn by 2030); European Environment Agency, economic losses from weather- and climate-related extremes 1980–2024 (€822 bn, 2024 prices).

## Team

**Team ARIADNE**

| Member | Role | Background |
| :--- | :--- | :--- |
| **Azam Afridi** | Development | BSc in Artificial Intelligence (GIKI); Erasmus Mundus studies in Linguistic Data Science |
| **Asim Nabil** | Planning & technical work | MSc in Clinical Psychology (University of Rajshahi); Erasmus Mundus studies in Linguistic Data Science |
| **Umberto Boldrin** | Business planning | Final-year Advertising & Marketing student, IUSVE, Venice |

## Documentation

- [Project description](docs/0_project_description.md)
- [MVP specification](docs/1_mvp_specification.md) (source of truth for scope and contracts)
- [Phase 0 — Scaffolding](docs/2_phase0_scaffolding.md)
- [Phase 1 — Offline seed pipeline](docs/3_phase1_seed_pipeline.md)
- [Phase 2 — Backend triage, routing and API](docs/4_phase2_backend.md)
- [Phase 3 — Frontend map and 4-step operator flow](docs/5_phase3_frontend.md)
- [Phase 4a — Citizen phone card and live re-score](docs/6_phase4a_citizen_phone_card.md)
- [Phase 4b — AI agent layer](docs/7_phase4b_ai_agents.md)
- [Viva and Q&A preparation](docs/8_viva_prep.md)
- [Progress log](PROGRESS.md)
