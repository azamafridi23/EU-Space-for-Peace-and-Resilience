# Progress

- **Last Updated:** 2026-11-28
- **Current Phase:** Phase 4 — SHOULD complete (`phase4` branch); STRETCH choice pending
- **Next Up (code):** Visually verify the simulated phone flow on `http://localhost:5173` (checklist in `docs/6_phase4a_citizen_phone_card.md`), then choose at most one STRETCH item (suggested: Sentinel-2 before/after optical layer).
- **Next Up (admin, user):** At the 18:10 briefing, confirm the judging criteria, whether pre-weekend code is allowed, and Kinéis sandbox access. Confirm all teammates are registered under `Italy` on TAIKAI. Confirm the Kherson gauge hours (6 June 04:00 at 0.31 m, 8 June 03:00 at 5.68 m) from a source we can read (ResearchGate 373313347 blocked automated fetches; Truth Hounds rate-limited).

---

## Demo Plan (decided 2026-11-27)

**Framing:** One loop on one real disaster: *"What happened → who needs help first → how do we reach them"*, shown as a 4-step operator console in a 3-minute pitch.

| | Decision | Status |
| :--- | :--- | :--- |
| **Scenario** | Kakhovka dam breach → Kherson, 6 June 2023, bbox `[32.55, 46.58, 32.70, 46.68]`, one sector only | Seeded (`scenario_now = 2023-06-06T18:00:00+03:00`; 18.28 km² raw S1 new water) |
| **Hazard** | Sentinel-1 radar mask + Copernicus GLO-30 spill-level terrain mask (+5.37 m gauge rise), tagged by evidence; $T_{\text{impact}}$ from linear 47 h rise | Precomputed (`65.94 km²` total, `14.39 km²` city bank) |
| **Confidence** | Computed only: radar-confirmed share + IoU vs. UNOSAT ICEYE reference. No hard-coded numbers | Precomputed (`radar_confirmed_share = 0.101`, `reference_iou = 0.893`, `radar_recall_city_bank = 1.0`) |
| **Triage** | Explainable rule-based priority score with survivability gap | Built & tested (`P-001` ranks #1 at `0.964`, `26` queued, `4` `UNREACHABLE_HIGH_PRIORITY`) |
| **Routing** | Red (full graph) vs. green (blocked edges removed) for the nearest OSNMA-trusted responder | Built & tested (`R-06 → P-001 → F-10`, `eta_min = 14.7 min`, median `6.5 ms`) |

**Scope tiers:** MUST = warning, hazard scan, triage, routing, 4-step flow · SHOULD = citizen phone card · STRETCH (max one) = convoy search zone / Sentinel-2 / 3D camera / LLM summary.

**Dropped (not in the demo):**
- Turin as a demo sector: no event in current imagery. Italy stays on the business slide as the pilot market.
- Live CDSE calls during the demo: everything is precomputed.
- Hard-coded "94% confidence": replaced by computed metrics.
- Galileo overclaims (EWSS replies, ±0.2 m for citizens, "spoof-proof"): see the constraints in `AGENTS.md`.
- Makefile tooling: plain `uv run` / `npm run` commands instead.

**Decision points & timeline (CET):**
- **Fri night:** If the Kherson data pipeline is blocked, switch to Emilia-Romagna (May 2023) with the same pipeline. Don't build both.
- **Sat ~22:00:** checkpoint. If MUST isn't done, no SHOULD/STRETCH work.
- **Sun 12:00:** code freeze. **Sun 14:00:** TAIKAI published (hard deadline 15:00). **Sun 15:05:** pitch.

---

## Phase -1 — Pre-Hackathon Preparation
- [x] Review the 12th CASSINI Hackathon (playbook, challenges, schedule) and choose Challenge #2
- [x] Validate the idea against competing Challenge #2 projects and real-world products (Everbridge, Crisis24, International SOS, Garmin inReach)
- [x] Create CDSE account and OAuth client; verify Sentinel-1, Sentinel-2 and DEM via the Process API
- [x] Verify openEO / ESA APEx access and the FlyPix AI account
- [x] Verify the local geo stack (OSMnx, NetworkX, GeoPandas, Rasterio, FastAPI) and Node/npm
- [x] Correct the Galileo claims (EWSS one-way, HAS for responders only, OSNMA as a trust signal)
- [x] Lock the demo scenario and verify the Sentinel-1 flood signal over Kherson
- [x] Cut the scope into MUST / SHOULD / STRETCH tiers
- [x] Write `docs/0_project_description.md`, `docs/1_mvp_specification.md`, `AGENTS.md`, `PROGRESS.md`
- [ ] Confirm team members and roles (data/backend, frontend, business/pitch)
- [ ] Confirm all teammates are registered under the `Italy` location on TAIKAI

## Phase 0 — Scaffolding (Fri evening, ~20 min)
- [x] Create the repo layout, `git init`, `.gitignore` (`.env`, `.venv`, `node_modules`, `dist`, `__pycache__`, `backend/data/raw/`), `.env.example`
- [x] Set up `uv` (Python 3.14) and add the backend dependencies
- [x] Scaffold Vite + React + TS + Tailwind; install `maplibre-gl`, `react-map-gl`, `lucide-react`; configure the `/api` + `/static` proxy
- [x] `GET /api/health` returns OK; the Vite page loads
- [x] Write the first `README.md` with run commands

## Phase 1 — Offline Seed Pipeline: Kherson (Fri night, ~3–4 h, highest risk)
- [x] Sentinel-1 before/after VV (dB) as GeoTIFF + PNG overlays with corner coordinates
- [x] Radar new-water mask (VV < −18 dB after, not before; cleaned) → `evidence = "radar"` / `"both"`
- [x] DEM terrain mask (priority-flood spill level, peak = river DEM + 5.37 m gauge rise) → `evidence = "terrain"`
- [x] Time-to-impact raster (`t_impact.tif`, minutes after `scenario_now`, linear 47 h rise), `evac_dist_m.tif`, and `t_impact_min` on hazard polygons
- [x] Kherson road graph via Overpass (`network_type="drive"`) → `roads.graphml`; blocked roads (flooded at `scenario_now`) → `blocked_roads.geojson`
- [x] Facilities (hospitals, clinics, schools outside the hazard) → `facilities.geojson`
- [x] Synthetic registry (150 people, right bank) + 8 responders; hero `P-001` placed by search (spec §6.7: T_impact 10–60 min, ≤ 100 m from a road node, survivability gap, red crosses a blocked edge, green exists, ranks #1)
- [x] `metrics.json` (impact km², radar-confirmed share, people in zone; IoU vs. UNOSAT ICEYE)
- [x] Quick visual check: hazard sits along the Dnipro's low-lying districts; blocked roads look plausible

## Phase 2 — Backend: Triage & Routing (Sat morning, ~3 h)
- [x] Load all `data/kherson/` files at startup; Pydantic schemas match the spec
- [x] `triage.py`: in-zone join, $T_{\text{impact}}$ lookup, $T_{\text{evac}}$, factor scores with reasons, status + uncertainty
- [x] `router.py`: nearest OSNMA-authenticated responder; red vs. green routes; ETA at 25 km/h; "no safe road route" case
- [x] Endpoints: `/api/sector/kherson`, `/api/scan`, `/api/checkin`, `/api/dispatch`, `/api/reset`
- [x] Tests: hero ranks #1; the green route avoids every blocked edge; dispatch < 200 ms

## Phase 3 — Frontend: Map & 4-Step Flow (Sat afternoon/evening, ~4–5 h)
- [x] `HeaderBar` (fixed event title, Simulate Warning, Reset) + `KpiStrip` (API values only)
- [x] `TacticalMap`: dark basemap, Sentinel-1 overlay + opacity slider, hazard by evidence, blocked roads, people with accuracy radius, responders, routes
- [x] `TriageQueue`: filters, cards with the "why" breakdown, Dispatch button
- [x] `App.tsx` state machine `IDLE → WARNING_RECEIVED → HAZARD_CONFIRMED → CHECK_IN_ACTIVE → RESCUE_DISPATCHED`; Reset works
- [x] "SYNTHETIC DATA" badge visible
- [ ] **Sat ~22:00 checkpoint:** all MUST acceptance criteria in the spec pass

## Phase 4 — SHOULD / STRETCH (only after the checkpoint passes)
- [x] SHOULD: citizen phone card (EWSS alert text; replies labelled by channel; "Signal lost") + `POST /api/citizen-status` live re-score
- [ ] STRETCH (pick at most one): convoy search zone / Sentinel-2 layer / 3D fly-to / LLM triage summary

## Phase 5 — Pitch, Freeze & Submission (Sun 10:00–14:00)
- [ ] Pitch deck: problem, live demo, EU Space architecture, business model (Italy pilot market), roadmap, team
- [ ] Slides for judge questions: GDPR & security, real-world competitors, "is the triage really AI?"
- [ ] Rehearse the 3-minute pitch with the live demo 3×
- [ ] 🔒 Code freeze at 12:00
- [ ] Record a 60–90 s backup video + screenshots
- [ ] Push to GitHub (no secrets; `.env.example` present)
- [ ] TAIKAI page: `Italy` tag, `Challenge #2`, EU Space technologies section, video, **Publish by 14:00**

---

## Changelog
- **2026-11-28:** Phase 4a review fixes:
  - `SIGNAL_LOST` now keeps the existing `minutes_silent` for people who never replied, so it never lowers urgency (Olena stays #1 at `0.964` with 22 min silent), with a new regression test (`24` tests pass);
  - added a **📱 Resident phone** dropdown above the queue to open any in-zone resident's phone (demo: `P-008` Dmytro → `#2` after "I need help" via Kinéis), verified in headless Chrome at 1280×720 with no console errors;
  - added the judge Q&A on why a silent resident who asks for help can move down the queue;
  - `.gitignore` now uses the `phase*_implementation.log` pattern.
- **2026-11-28:** Completed **Phase 4a — Citizen Phone Card & Live Re-score (SHOULD tier)** ([docs/6_phase4a_citizen_phone_card.md](docs/6_phase4a_citizen_phone_card.md)) on branch `phase4`: added `need_help` (`1.0` weight) to `triage.py`, `signal_lost` + `CitizenStatusRequest`/`CitizenStatusResponse` to `schemas.py`, per-person overrides + `POST /api/citizen-status` in `routes.py`, `MobileDrawer.tsx` (`~272 px` simulated phone over bottom-right map with one-way Galileo EWSS alert bubble, SMS/Kinéis/warden return-channel selector, and signal-lost action), and live right-panel toast (`App.tsx`, `TriageQueue.tsx`, `TacticalMap.tsx`). Verified via `23` passing `pytest` tests (`test_citizen_status.py`), `npm run build` (`211 ms`) + `oxlint` (`0 warnings, 0 errors`), wording grep (`0` matches), and live `:5173` proxy `curl` flow (`P-008` Dmytro Tkachuk moves from `SAFE_CONFIRMED` not-in-queue → `#2` at `score = 0.875` on `NEED_HELP`/`kineis`, and `UNREACHABLE_HIGH_PRIORITY` `uncertainty = HIGH` with `unreachable_high_priority = 5` on `SIGNAL_LOST`, while `P-001` stays `#1` at `0.964` throughout).
- **2026-11-27:** Completed **Phase 3 — Frontend: Map & 4-Step Flow** ([docs/5_phase3_frontend.md](docs/5_phase3_frontend.md)): built strict TypeScript contracts and API client (`types.ts`, `api.ts`, `format.ts`), operator UI components (`HeaderBar.tsx`, `KpiStrip.tsx`, `MapLegend.tsx`, `DispatchPanel.tsx`, `TriageQueue.tsx`, `TacticalMap.tsx`), and the 5-state `useReducer` console (`App.tsx`) with mount-time backend reset sync and offline CARTO basemap fallback. Verified via `npm run build` (`180 ms`), `oxlint` (`0 warnings, 0 errors`), `pytest` (`18 passed`), full 4-step + `P-046` boat-fallback `curl` proxy checks through `:5173`, and zero matches on forbidden wording or hard-coded metric literals.
- **2026-11-27:** Completed **Phase 2 — Backend: Triage & Routing** ([docs/4_phase2_backend.md](docs/4_phase2_backend.md)): implemented startup loader (`data.py`, `453.9 ms`), Pydantic v2 contracts (`schemas.py`), pure explainable priority scoring (`triage.py`), damage-aware OSNMA-filtered routing (`router.py`), and stateful `/api/*` endpoints with 409/404 guards (`routes.py`, `main.py`), verified by `18` offline tests (`~2.0 s`). Measured results: hero `P-001` ranks `#1` (`score = 0.964`, `T_impact = 58.5 min`, `T_evacuate = 105.5 min`, `UNREACHABLE_HIGH_PRIORITY`); `26` residents queued (`4` `UNREACHABLE_HIGH_PRIORITY`, `22` `AT_RISK_REACHABLE`, `124` `SAFE_CONFIRMED`); `P-001` dispatch selects `R-06` (`6,113.1 m` safe leg / `14.7 min` ETA at 25 km/h, `11,902.0 m` total / `28.6 min` → `F-10`, vs. `5,955.1 m` red route crossing `1` blocked edge) in `6.52 ms` median (`6.68 ms` max).
- **2026-11-27:** Completed **Phase 1 — Offline Seed Pipeline: Kherson** ([docs/3_phase1_seed_pipeline.md](docs/3_phase1_seed_pipeline.md)): built `backend/scripts/seed_kherson.py` and `backend/tests/test_seed_data.py` (`8 passed` in `1.46 s`; warm-cache rerun `22.6 s` with zero network calls). Key run numbers: pinned S1 raw new water `18.28 km²` (`2.39 km²` city bank), cleaned `R` `6.65 km²` (`0.32 km²` city bank); `normal_level_m = 0.00 m`, `peak_level_m = 5.37 m` (AWS GLO-30 + 5.37 m gauge rise), `radar_recall_city_bank = 1.000`; combined hazard `65.94 km²` (`14.39 km²` city bank), independent UNOSAT ICEYE `reference_iou = 0.893` (`0.736` city bank); hourly search picked `scenario_now = 2023-06-06T18:00:00+03:00` (`61.5%` flooded now, `16` blocked road edges / `4.39 km`, `95` facilities); hero `P-001` (`t_impact = 58.5 min`, `T_evacuate = 105.5 min`, 37 m from her route's end node, responder `R-06` reaches her in ~15 min on the safe route, red crosses `1` blocked edge, green `11.90 km` → `F-10`). Review fixes: the hero must be ≤ 100 m from a road node (she was 453 m away), so the hero `T_impact` window widened from 15–45 to 10–60 min; the green-route test now checks nodes against `t_impact.tif`; explainer overclaims corrected.
- **2026-11-27:** Completed **Phase 0 — Scaffolding** ([docs/2_phase0_scaffolding.md](docs/2_phase0_scaffolding.md)): initialized Python 3.14 `uv` workspace with geospatial + FastAPI stack (`backend/app/main.py` with `GET /api/health` and `/static` mount, plus `pytest` checks), scaffolded Vite + React + TypeScript + Tailwind CSS v4 + MapLibre GL frontend with `/api` and `/static` proxies, verified both servers and builds, and wrote `README.md`.
- **2026-11-27:** Resolved pre-Phase-1 spec gaps:
  - blocked roads = edges flooded at a labelled `scenario_now` (option a), so green routes can reach people in the zone;
  - linear 47 h rise model anchored to the Kherson gauge timing;
  - Sentinel-1 scenes pinned to the same ascending track (after = 9 June, post-crest);
  - hero `P-001` placed by constraint search, with her times computed rather than scripted;
  - bilinear DEM resampling with mask cleaning, and the `"both"` evidence defined;
  - added spec §15 Known Limitations.
- **2026-11-27:** Wrote `docs/` (project description, MVP spec), `AGENTS.md` and `PROGRESS.md` for the build directory.
- **2026-11-27:** Cut scope into MUST / SHOULD / STRETCH tiers with a weekend time budget, a Saturday 22:00 checkpoint and a Sunday 12:00 code freeze; dropped the second sector, live CDSE calls during the demo, and Makefile tooling.
- **2026-11-27:** Locked the demo scenario to Kakhovka → Kherson (6 June 2023) and verified Sentinel-1 (VV < −18 dB): ~21.5 km² new water in the bbox, ~11 km² on the city bank, ~28% of low-lying city-bank land flagged by radar. Replaced the hard-coded "94% confidence" with computed metrics (radar-confirmed share, IoU vs. UNOSAT).
- **2026-11-27:** Corrected Galileo claims across the planning docs (EWSS one-way, SAR Return Link for beacons only, HAS for responders, OSNMA as a trust signal); added judge Q&A prep (competitors, GDPR, triage wording).
- **2026-11-26:** Verified CDSE OAuth + Process API (Sentinel-1, Sentinel-2, DEM), openEO/APEx access, and the local geo stack (OSMnx road graph, Rasterio DEM read).
