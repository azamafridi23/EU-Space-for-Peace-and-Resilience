# Phase 4b Explainer: AI Agent Layer — Verification, Supervisor & Flood Specialist (STRETCH Tier)

## 1. What this phase was

Phase 4b added an optional **AI Agents mode** (`Manual | AI Agents` switch in the header) that sits on top of our deterministic flood data, triage engine, and road router without changing the manual 4-step console. In the demo flow, it connects all three crisis questions end to end—**1. What happened, where?** (*Alert Verification Agent* cross-checking noisy multi-source reports against satellite, terrain, and reference maps), **2. Who needs help first?** (*Supervisor* + *Flood Response Specialist* querying our rule-based priority queue inside operator-approved incidents), and **3. How do we reach them?** (conflict-free responder allocation with two explicit human approval gates before any vehicle moves).

## 2. How it works

### Core principle: AI agents orchestrate and explain; deterministic tools compute

During a fast-moving flood, emergency operations rooms are flooded with conflicting calls, social-media rumours, and sensor alarms. Operators do not want a black-box model guessing who gets rescued or inventing ETAs—they want **triage assistance** that gathers physical evidence, explains *why* a report is corroborated or unconfirmed, drafts a conflict-free rescue plan from verified responder telemetry, and waits for human sign-off.

Every step in Phase 4b follows a strict division of labour:
- **Deterministic Python tools and rules** compute every physical measurement, alert verdict (`CORROBORATED`, `UNCONFIRMED`, `CONTRADICTED`, `OUT_OF_SCOPE`), rule-based credibility score, priority score, conflict-free unit assignment, route geometry, and ETA.
- **Claude Opus 5.5 (`claude-opus-5-5`) via LangChain `create_agent`** calls those tools, cross-references the returned numbers, and writes plain-language explanations and step rationales—or, if no API key or internet connection is present, a deterministic `rules` engine produces the exact same verdicts, scores, and conflict-free plan in under `50 ms`.

```mermaid
flowchart LR
    Alerts["6 Simulated Alerts\n(official, citizen_app,\nsocial_media)"] --> Verify["Alert Verification Agent\n(6x parallel tool checks +\ndeterministic verdict & score)"]
    Verify --> Gate1{"Human Gate 1\nApprove / Dismiss\nAlert Inbox"}
    Gate1 -->|"Approved groups\nmerged -> Incidents"| Sup["Supervisor Agent\n(create_agent)"]
    Sup -->|"flood incident"| Flood["Flood Response Agent\n(@tool sub-agent)"]
    Sup -->|"other hazard"| Human["route_to_human\n(no specialist yet)"]
    Flood --> Alloc["Deterministic Allocator\n(conflict-free OSNMA units,\nrouter ETAs & destinations)"]
    Alloc --> Gate2{"Human Gate 2\nAccept / Modify / Reject\nPlan Steps"}
    Gate2 -->|"Execute accepted"| Dispatch["Existing Router Dispatch\nRed vs. Green Routes"]
```

### Step-by-step walk-through with real numbers from our Kherson run

1. **Incoming multi-source alerts (`alerts.json`, `6` simulated reports):**
   - When the operator clicks **`Receive & Verify Alerts`**, the backend ensures the sector scan is unlocked and runs the **Alert Verification Agent** across all `6` alerts in parallel (`asyncio.gather`, bounded to concurrency `6`).
   - For each alert, `5` read-only verification tools inspect the precomputed rasters and registries around `(lat, lon, radius_m)`:
     - `satellite_before_after`: reads `s1_vv_db.tif` (`2023-05-28` vs. `2023-06-09` VV backscatter in dB) and `urban_mask.tif` (`10 m` buffer around OpenStreetMap building footprints, `12.1%` of bbox), reporting median dB drop, `new_water_share`, `radar_blind_share`, and `hours_after_scenario_time = 72.6 h`.
     - `terrain_flood_check`: checks `hazard.geojson`, `t_impact.tif`, and `dem_spill.tif` (GLO-30 elevation + priority-flood spill level `e` vs. `peak_level_m = 5.37 m`).
     - `reference_map_check`: computes areal overlap with the independent `UNOSAT FL20230606UKR` ICEYE flood polygon (`7 June 2023`).
     - `related_reports`: counts distinct corroborating alert `source_type`s within `300 m`.
     - `people_at_risk`: counts registered and vulnerable residents within `max(radius_m, 400 m)`.
   - **Rule-based verdict & credibility score** (`rules.py`) then classify each alert and group duplicates within `300 m`:

| Rank | Alert & Group | Source & Report | Verdict | Credibility | Inbox Rank | Key Evidence Returned by Tools |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **#1** | `A-02` (`G-A-02`, primary) | `citizen_app` — Korabel / Ostriv low-lying residential streets (`r = 320 m`) | `CORROBORATED` | `0.61` | `0.61` | S1 `new_water_share = 0.169`, `in_hazard = true` (`flooded_now = true`, spill `1.59 m`), UNOSAT overlap `0.744`, corroborated by `A-03` (`140 m` away), `4` vulnerable residents nearby (`severity = 1.0`) |
| **#2** | `A-03` (`G-A-02`, duplicate of `A-02`) | `social_media` — Ostriv courtyard flooding (`r = 320 m`) | `CORROBORATED` | `0.535` | `0.535` | Grouped under `G-A-02` (`140 m` from `A-02`); approving `A-02` approves both |
| **#3** | `A-01` (`G-A-01`) | `official` — Regional civil protection duty desk: Dnipro quay overtopped (`r = 200 m`) | `CORROBORATED` | `0.70` | `0.455` | S1 VV `-11.04 → -16.41 dB` (`new_water_share = 0.265`, `radar_blind_share = 0.004`), spill `1.53 m`, `0` nearby residents (`severity = 0.30` floor) |
| **#4** | `A-04` (`G-A-04`) | `citizen_app` — Built-up urban block report (`r = 150 m`) | `UNCONFIRMED` | `0.15` | `0.075` | `new_water_share = 0.005`, `radar_blind_share = 0.453` (`≥ 0.30` built-up buildings mask radar; never dismissed as false!) |
| **#5** | `A-05` (`G-A-05`) | `social_media` — Upland northern junction (`r = 150 m`) | `CONTRADICTED` | `0.00` | `0.00` | `new_water_share = 0.0`, `radar_blind_share = 0.055`, DEM spill `48.72 m > 5.37 m` peak (`above_peak_level = true`) |
| **#6** | `A-06` (`G-A-06`) | `citizen_app` — Smoke near transformer (`hazard_type = "fire"`) | `OUT_OF_SCOPE` | `0.15` | `0.075` | Listed last and kept visible with `"Out of scope: no fire specialist agent is registered yet; route to human."` |

2. **Human Gate 1 — Operator Incident Approval:**
   - Approving `A-02` (`POST /api/agents/incidents/A-02/decision {"decision": "approve"}`) approves duplicate group `G-A-02` (`A-02` + `A-03`).

3. **Supervisor → Flood Response Specialist → Deterministic Allocation:**
   - Clicking **`Send Warning & Build Plan`** unlocks check-ins (if not yet sent), merges `G-A-02` into flood incident **`I-1`** (`radius_m = 500 m` operational search floor), and invokes the **Supervisor Agent**.
   - Because `I-1` has `hazard_type == "flood"`, the Supervisor delegates to the registered `flood_response` sub-agent tool (had an out-of-scope hazard reached planning, it would call `route_to_human` instead).
   - Inside `I-1`'s `500 m` radius sit `3` queued residents: **`P-001` Olena Koval** (`score = 0.964`), **`P-046` Valentyna Bondarenko** (`score = 0.521`), and **`P-034` Oleksandr Lysenko** (`score = 0.306`).
   - After the specialist and supervisor propose steps, **`allocate_plan_steps()`** validates every ID against the real triage queue and responder pool, enforces **one `AVAILABLE` `AUTHENTICATED` road unit per step**, and overwrites all ETAs, blocked-road counts, and destinations straight from `router.plan_dispatch`:
     - **`S-1` (`P-001` Olena Koval):** `dispatch_road_unit` → **`R-06`** (`warden`, `AUTHENTICATED`), `eta_min = 14.7 min` (`28.6 min` total to hospital `F-10`), avoiding `1` flooded road crossed by standard GPS.
     - **`S-2` (`P-046` Valentyna Bondarenko):** `request_boat` → `unit_id = null`, `blocked_crossed = 2`, `suggested_boat_unit = R-05` (`5,685.8 m` straight-line). *(In our live Claude Opus 5.5 test run, the LLM placed boat `R-05` directly into `unit_id`; `allocate_plan_steps()` automatically caught that `R-05` is a boat rather than a road unit, cleared `unit_id` to `null`, preserved `suggested_boat_unit = R-05`, and logged the adjustment in `allocation_notes`.)*
     - **`S-3` (`P-034` Oleksandr Lysenko):** `dispatch_road_unit` → **`R-01`** (`ambulance`, `eta_min = 14.2 min`), `blocked_crossed = 0`, destination `F-10`, in both `rules` and `llm` mode. *(In an earlier live run, Opus 5.5 suggested the slower `R-08` (`20.4 min`) here. `allocate_plan_steps()` now always assigns the nearest still-available authenticated unit in priority order and records any different agent suggestion in `allocation_notes`, so the agent never chooses the unit.)*

4. **Human Gate 2 — Plan Review & Execution:**
   - The operator accepts, rejects, or reassigns individual steps (e.g. changing a step's unit via the validated dropdown, which returns HTTP `422` if an unauthenticated or unavailable unit is tested) and clicks **`Execute Accepted Steps`**.
   - Accepted road-dispatch steps call `DemoState.dispatch(person_id, unit_id=...)`, marking those units `DISPATCHED` and rendering the dashed red vs. solid green routes on the tactical map.

### Tools as Swappable Data Sources: Demo Replay vs. Live Feeds

Every agent tool has a fixed input/output Pydantic schema so the agent graph does not care whether its backing store is a local GeoTIFF from June 2023 or an operational European API. What changes in production is only the data adapter inside `tools.py`:

| Data / Signal | Real-Time in Operations? | Typical Operational Latency | Demo Replay Source (`backend/data/kherson/`) | Live Operational Source (Production Adapter) |
| :--- | :--- | :--- | :--- | :--- |
| **Galileo EWSS** (outbound warning) | **Yes — live broadcast** | Seconds (satellite navigation message) | Simulated area broadcast at `scenario_now` | Galileo Emergency Warning Satellite Service uplink via national civil protection authority |
| **Galileo OSNMA & HAS** (responder telemetry) | **Yes — live GNSS stream** | Continuous (`1 Hz` receiver fix) | `responders.json` (`AUTHENTICATED` / `FAILED` / `UNAVAILABLE`, `0.2–0.3 m` accuracy) | Live responder vehicle GNSS receiver telemetry over TETRA / LTE / satellite |
| **Kinéis IoT & SMS check-ins** | **Near-real-time** | Seconds (SMS) to **minutes** (Kinéis LEO pass) | `registered_people.json` + live `POST /api/citizen-status` phone card | Kinéis API webhook + national SMS gateway + warden field app |
| **River level gauges** | **Yes — live telemetry** | `5–15 min` telemetry interval | Locked Kherson gauge rise (`+5.37 m` over `47 h` linear curve) | National hydrometeorological / EFAS live gauge API feeding dynamic `peak_level_m` |
| **Copernicus DEM (GLO-30)** | **Static baseline** (pre-loaded) | `0 ms` (already tiled locally per region) | `dem_spill.tif` (`30 m` GLO-30 resampled to `10 m` S1 grid) | Pre-tiled regional Copernicus GLO-30 / national LiDAR DTM |
| **Copernicus Sentinel-1 SAR / Sentinel-2** | **No — orbital pass** | **Next satellite pass**, product delivered **within hours** | `s1_vv_db.tif` (`28 May` vs. `9 Jun 2023`, flagged `"Replay: +72.6 h"`) | CDSE Sentinel Hub Process API querying the latest acquired pass + acquisition age |
| **CEMS Rapid Mapping / GFM** | **Event / pass-driven** | Hours after tasking or SAR pass | `reference_flood.geojson` (`UNOSAT ICEYE`, `7 Jun 2023`) | Copernicus Emergency Management Service (CEMS) Global Flood Monitoring (GFM) & Rapid Mapping WFS/STAC |

## 3. How it was implemented

### Files created or updated

- **Offline data & startup loader:**
  - [`backend/scripts/seed_kherson.py`](../backend/scripts/seed_kherson.py): Added `step11_evidence_rasters` writing `s1_vv_db.tif` (`4.0 MB`, 2-band `int16` dB × 100), `urban_mask.tif` (`53 KB`, `uint8` 10 m building buffer), and `dem_spill.tif` (`2.1 MB`, 2-band `int16` elevation + spill level × 100) while leaving all `13` existing files in `backend/data/kherson/` **100% byte-identical**.
  - [`backend/scripts/seed_alerts.py`](../backend/scripts/seed_alerts.py): Deterministic generator writing `backend/data/kherson/alerts.json` (`6` simulated alerts `A-01`..`A-06` verified against the seeded rasters).
  - [`backend/app/data.py`](../backend/app/data.py): Extended `SectorData` to load the three new GeoTIFFs, `alerts.json`, and a rasterized UNOSAT reference mask at startup.
- **Routing hook & Agent backend (`backend/app/agents/`):**
  - [`backend/app/router.py`](../backend/app/router.py) & [`backend/app/routes.py`](../backend/app/routes.py): Added optional `unit_id: str | None = None` to `plan_dispatch` and `DemoState.dispatch` (`InvalidUnitError` when ineligible/dispatched; `None` path untouched) plus a reset hook so `POST /api/reset` clears agent state too.
  - [`backend/app/agents/schemas.py`](../backend/app/agents/schemas.py): Strict Pydantic v2 schemas for all `10` tool outputs, `ProviderStrategy` LLM outputs (`VerificationNote`, `FloodProposal`, `PlanDraft`), trace entries, inbox items, and `/api/agents/*` requests/responses.
  - [`backend/app/agents/llm.py`](../backend/app/agents/llm.py): Mode resolver (`AEGIS_AGENTS_MODE` + `ANTHROPIC_API_KEY` check), `ChatAnthropic(model="claude-opus-5-5", output_config={"effort": ...}, default_request_timeout=45.0, max_retries=1)`, and refusal stop-reason detection.
  - [`backend/app/agents/tools.py`](../backend/app/agents/tools.py): `5` verification tools and `5` flood-response tools implemented as pure functions wrapped in LangChain `@tool` decorators reading `ToolRuntime[AgentContext]`, each carrying a `"Live mode:"` docstring.
  - [`backend/app/agents/rules.py`](../backend/app/agents/rules.py): Deterministic verdict classifier, credibility & severity scorer, `300 m` duplicate grouper, incident merger, rule-based explanations, and `allocate_plan_steps()` conflict-free allocator.
  - [`backend/app/agents/verification.py`](../backend/app/agents/verification.py): Per-alert `create_agent` using `ProviderStrategy(VerificationNote)` with JSON-parse and `rules` fallbacks, executed concurrently via `asyncio.gather` (`Semaphore(6)`).
  - [`backend/app/agents/specialists.py`](../backend/app/agents/specialists.py) & [`backend/app/agents/supervisor.py`](../backend/app/agents/supervisor.py): Specialist registry (`SPECIALIST_BUILDERS = {"flood": make_flood_response_tool}`) wrapping the Flood Response `create_agent` as a supervisor `@tool` ("subagents as tools" pattern instead of the archived `langgraph-supervisor` package), `route_to_human` tool, Supervisor `create_agent` with `ProviderStrategy(PlanDraft)`, and `allocate_plan_steps()`.
  - [`backend/app/agents/api.py`](../backend/app/agents/api.py) & [`backend/app/main.py`](../backend/app/main.py): Stateful `AgentDemoState` and `6` endpoints under `/api/agents/*` (`status`, `verify`, `incidents/{alert_id}/decision`, `plan`, `plan/steps/{step_id}`, `plan/execute`).
- **Frontend UI (`frontend/src/`):**
  - [`frontend/src/components/HeaderBar.tsx`](../frontend/src/components/HeaderBar.tsx): Added `Manual | AI Agents` segmented switch and live engine badge (`AI: Claude Opus 5.5` vs. `AI offline: rule-based fallback`).
  - [`frontend/src/components/AlertInbox.tsx`](../frontend/src/components/AlertInbox.tsx), [`frontend/src/components/PlanReview.tsx`](../frontend/src/components/PlanReview.tsx), [`frontend/src/components/AgentActivityLog.tsx`](../frontend/src/components/AgentActivityLog.tsx), [`frontend/src/components/AgentsPanel.tsx`](../frontend/src/components/AgentsPanel.tsx): Full two-gate right-panel workflow with `SIMULATED ALERTS` + `SYNTHETIC DATA` badges, credibility factor bars, satellite/terrain/UNOSAT evidence panel, honesty notes, unit override dropdown (showing HTTP `422` reasons on invalid units), and collapsible trace log.
  - [`frontend/src/components/TacticalMap.tsx`](../frontend/src/components/TacticalMap.tsx), [`frontend/src/components/MapLegend.tsx`](../frontend/src/components/MapLegend.tsx), [`frontend/src/App.tsx`](../frontend/src/App.tsx): Added verdict-coloured alert pins and zoom-interpolated radius circles on the map, S1 9 June replay caption, and seamless mode switching without losing backend state.

### Commands to run and automated verification

```bash
# Regenerate Step 11 evidence rasters (warm cache, offline) & simulated alerts
uv run python backend/scripts/seed_kherson.py
uv run python backend/scripts/seed_alerts.py

# Run all 32 offline backend tests (forces AEGIS_AGENTS_MODE=rules + GenericFakeChatModel tests)
uv run pytest backend/tests

# Typecheck, bundle, and lint frontend
cd frontend && npm run build && npm run lint

# Optional: force deterministic rule-based fallback even when ANTHROPIC_API_KEY is set
AEGIS_AGENTS_MODE=rules uv run uvicorn app.main:app --reload --app-dir backend --port 8000
```

Verified automatically via:
- `shasum -a 256` before/after warm-cache `seed_kherson.py` → all `13` pre-existing files in `backend/data/kherson/` **100% byte-identical**.
- `uv run pytest backend/tests` → **`32 passed`** in `7.03 s` completely offline (covering all `10` tools, verification rules, fake-LLM verdict-override immunity, supervisor/flood specialist wiring, conflict-free unit allocation, `409`/`422` guards, and full manual-flow regression).
- `cd frontend && npm run build && npm run lint` → Vite built in `226 ms`; `oxlint` reported **`0 warnings and 0 errors`** across `17` files.
- Full end-to-end **live `claude-opus-5-5` (`llm` mode)** `curl` flow through the Vite proxy (`http://localhost:5173`): `POST /api/agents/verify` succeeded in **`5.62 s`** (`engine: "llm"`, `0` fallbacks across `6` parallel alerts) and `POST /api/agents/plan` succeeded in **`28.14 s`** (`engine: "llm"`, `0` fallbacks, Supervisor → `flood_response` sub-agent → deterministic `allocate_plan_steps()` → `POST /api/agents/plan/execute` dispatching `R-06` to `P-001`).

### Manual Browser Checklist (Visual Sign-Off on `http://localhost:5173`)

Chrome remote debugging (`DevToolsActivePort`) was unavailable during automated verification, so run this quick visual check in your browser at **`1280×720`** (or `1440×900`):

- [ ] **1. Switch to `AI Agents` mode:** In the top header, toggle **`AI Agents`** and confirm the engine badge reads **`AI: Claude Opus 5.5`** (with `ANTHROPIC_API_KEY` set) or **`AI offline: rule-based fallback`**.
- [ ] **2. Gate 1 — Receive & Verify Alerts:** Click **`Simulate Warning`**, then **`Receive & Verify Alerts`**. Confirm:
  - `6` alert cards appear in `AlertInbox` with **`SIMULATED ALERTS`** and **`SYNTHETIC DATA`** badges (`A-02` + grouped duplicate `A-03` at the top as `Corroborated`, `A-01` `Corroborated`, `A-04` `Unconfirmed` with the built-up radar-blindness note, `A-05` `Contradicted`, and `A-06` fire `Out of scope` at the bottom);
  - Verdict-coloured circles and alert pins appear on the map, and clicking a card flies the map to that alert;
  - Every card displays the replay honesty note (`Replay: this image was taken after the scenario time...`).
- [ ] **3. Approve `A-02` & Build Plan:** Click **`Approve as incident`** on `A-02` (confirm `A-03` updates with its group), then click **`Send Warning & Build Plan`**. Confirm `PlanReview` displays `3` steps (`S-1` Olena Koval with `R-06`, `S-2` Valentyna Bondarenko `request_boat` suggesting `R-05`, and `S-3` Oleksandr Lysenko with `R-01`) plus the collapsible **`Agent Activity Log`**.
- [ ] **4. Gate 2 — Accept & Execute:** Click **`Accept all`** (or accept `S-1`) and click **`Execute Accepted Steps`**. Confirm the dashed red and solid green routes draw on the map for Olena (`R-06 → P-001 → F-10`) and **`Reset`** returns both Manual and AI Agents modes cleanly to `IDLE`.

## 4. Honest limits

- **9 June Sentinel-1 image is a post-scenario replay (`+72.6 h`):** Our scenario clock is `6 June 2023, 18:00 EEST`, whereas the first Sentinel-1 pass over Kherson after the breach was `9 June 2023, 15:37 UTC` (`72.6 h` later, ~1.5 days after crest). This replay gap applies to **both** the manual `Scan & Verify Sector` step and the AI Agents `satellite_before_after` tool, and is surfaced explicitly in the UI caption and on every verified alert card.
- **Simulated multi-source alerts:** `alerts.json` contains `6` scripted synthetic alerts (`"synthetic": true`, badged `SIMULATED ALERTS`) crafted to demonstrate corroboration, duplicate grouping, urban radar blindness, high-ground contradiction, and out-of-scope hazard routing.
- **Fire specialist is roadmap (`OUT_OF_SCOPE`):** `A-06` (transformer smoke) is deliberately not handled by flood rasters; instead of guessing, the system marks it `OUT_OF_SCOPE` and keeps it visible for human fire-dispatch routing (a future `fire_response` specialist would plug into `SPECIALIST_BUILDERS` backed by Copernicus EFFIS and Sentinel-2 SWIR).
- **LLM latency & external API dependency:** Live Claude Opus 5.5 calls take `~5.6 s` for 6-way parallel alert verification and `~28 s` for two-tier Supervisor + Specialist planning. Any missing key, network drop, timeout (`45 s`), or safety refusal triggers an automatic deterministic `rules` fallback (`<50 ms`) with zero broken UI states.
- **Stateless HTTP gates vs. persistent checkpointers:** Because our demo state lives in FastAPI memory (`DemoState` / `AgentDemoState`), Gate 1 and Gate 2 are clean separate REST endpoints (`/verify` → `/decision` → `/plan` → `/execute`). In a multi-operator production deployment, the same LangGraph agents would pair with LangChain's `HumanInTheLoopMiddleware` backed by a persistent Postgres checkpointer.

## 5. How to explain it in the pitch

**Pitch script (3 sentences):**
> "In a real flood, civil protection rooms drown in noisy 112 calls, social posts, and sensor alarms—so our **AI Agents mode** adds an explainable triage-and-planning co-pilot with **two hard human gates**. First, our Alert Verification Agent checks six incoming reports in parallel against Copernicus Sentinel-1 backscatter and our GLO-30 elevation model—flagging urban radar blindness as *unconfirmed* rather than dismissing callers, and marking an upland rumour as *contradicted* (its flood spill level is 48.7 m, far above the 5.4 m crest). Once the operator approves the flood incident, a Supervisor delegates to our Flood Response Specialist to draft a conflict-free rescue plan using only OSNMA-authenticated units—putting Olena first with warden `R-06` and flagging `P-046` for rescue boat `R-05`—before a single vehicle is dispatched."

**Likely judge questions:**

1. **"Can this run in real time during an actual disaster?"**
   *Answer:* Yes, with each space asset operating at its real physical cadence. Galileo EWSS warnings, responder OSNMA/HAS telemetry, SMS/Kinéis check-ins, and river gauges stream in seconds to minutes, while the Copernicus DEM is pre-tiled locally (`0 ms`). Copernicus Sentinel-1 radar is **not** live video—it updates on the next orbital pass (delivered within hours, or via CEMS Rapid Mapping / Global Flood Monitoring). Our agent tools are built as swappable data adapters: in Kherson demo mode they read precomputed replay rasters, and in live mode the exact same tool signatures query Sentinel Hub, CEMS, live gauges, and Kinéis feeds—always reporting the exact age of each satellite pass so operators never mistake an older pass for live imagery.
2. **"Is the AI deciding who gets rescued or inventing routes?"**
   *Answer:* Never. Agents **orchestrate and explain**; deterministic Python tools compute every verdict, credibility score, priority score, route, and ETA, and code (not the LLM) assigns each responder unit: the nearest still-available OSNMA-authenticated unit, in priority order. Even if the LLM hallucinates a person ID or suggests a different, unauthenticated or already-used unit, our deterministic post-allocator (`allocate_plan_steps`) drops or overrides it against the live triage queue and NetworkX router and records the change in `allocation_notes`—and nothing executes until a human operator approves both Gate 1 (incidents) and Gate 2 (plan steps).
3. **"What happens if the AI API goes offline, times out, or gets something wrong during an emergency?"**
   *Answer:* Every agent node has a built-in deterministic rule-based fallback (`rules` mode), and the top header also keeps the full 4-step `Manual` console one click away. If `ANTHROPIC_API_KEY` is missing, the network drops, or the model times out, the backend automatically switches to `rules` mode (`AI offline: rule-based fallback` badge) and computes the same verdicts and scores and assigns units with the same nearest-available rule (the explanations become templates instead of LLM sentences) in about `50 ms`.
4. **"How do you verify a flood alert without wrongly dismissing real victims on city streets?"**
   *Answer:* By combining Sentinel-1 radar change, GLO-30 priority-flood spill elevation, and an OpenStreetMap building-density mask (`urban_mask.tif`). If radar sees new open water or the street sits inside the connected flood zone, the alert is **Corroborated**. If the point sits well above peak flood level (`48.7 m` vs. `5.37 m` on `A-05`) with clear radar visibility, it is **Contradicted**. Crucially, when radar shows no water inside a dense built-up block (`radar_blind_share ≥ 30%` on `A-04`), radar double-bounce off walls can hide flooded streets—so our rule marks it **Unconfirmed** (`request_more_info`), never dismissing a potentially flooded caller.
