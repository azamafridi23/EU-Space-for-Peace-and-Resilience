# Progress

- **Last Updated:** 2026-11-27
- **Current Phase:** Phase 1 — Offline Seed Pipeline: Kherson (Fri night, ~3–4 h, highest risk)
- **Next Up (code):** (1) write `backend/scripts/seed_kherson.py`, starting from `backend/scripts/verify_kherson_flood.py` (pinned Sentinel-1 pair + bilinear DEM + radar/terrain masks + `t_impact.tif`); (2) download and cache Kherson `roads.graphml`, `blocked_roads.geojson`, and `facilities.geojson`; (3) place 150 synthetic people (hero `P-001` by constraint search), 8 responders, and compute `metrics.json`.
- **Next Up (admin, user):** At the 18:10 briefing, confirm the judging criteria, whether pre-weekend code is allowed, and Kinéis sandbox access. Confirm all teammates are registered under `Italy` on TAIKAI. Download the UNOSAT Kherson flood extent (`FL20230606UKR`). Confirm the Kherson gauge hours (6 June 04:00 at 0.31 m, 8 June 03:00 at 5.68 m) from a source we can read (ResearchGate 373313347 blocked automated fetches; Truth Hounds rate-limited).

---

## Demo Plan (decided 2026-11-27)

**Framing:** One loop on one real disaster: *"What happened → who needs help first → how do we reach them"*, shown as a 4-step operator console in a 3-minute pitch.

| | Decision | Status |
| :--- | :--- | :--- |
| **Scenario** | Kakhovka dam breach → Kherson, 6 June 2023, bbox `[32.55, 46.58, 32.70, 46.68]`, one sector only | Locked; Sentinel-1 signal verified (~21.5 km² new water) |
| **Hazard** | Sentinel-1 radar mask + Copernicus DEM terrain mask, tagged by evidence; $T_{\text{impact}}$ from a rising-water-level model | Not built |
| **Confidence** | Computed only: radar-confirmed share + IoU vs. UNOSAT reference. No hard-coded numbers | Not built |
| **Triage** | Explainable rule-based priority score with survivability gap | Not built |
| **Routing** | Red (full graph) vs. green (blocked edges removed) for the nearest OSNMA-trusted responder | Not built |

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
- [ ] Sentinel-1 before/after VV (dB) as GeoTIFF + PNG overlays with corner coordinates
- [ ] Radar new-water mask (VV < −18 dB after, not before; cleaned) → `evidence = "radar"`
- [ ] DEM terrain mask (peak level calibrated to the radar extent) → `evidence = "terrain"`
- [ ] Time-to-impact raster (`t_impact.tif`, minutes after `scenario_now`, linear 47 h rise) and `t_impact_min` on hazard polygons
- [ ] Kherson road graph via Overpass (`network_type="drive"`) → `roads.graphml`; blocked roads (flooded at `scenario_now`) → `blocked_roads.geojson`
- [ ] Facilities (hospitals, shelters outside the hazard) → `facilities.geojson`
- [ ] Synthetic registry (150 people, right bank) + 8 responders; hero `P-001` placed by search (spec §6.7: T_impact 15–45 min, survivability gap, red crosses a blocked edge, green exists, ranks #1)
- [ ] `metrics.json` (impact km², radar-confirmed share, people in zone; IoU vs. UNOSAT if available)
- [ ] Quick visual check: hazard sits along the Dnipro's low-lying districts; blocked roads look plausible

## Phase 2 — Backend: Triage & Routing (Sat morning, ~3 h)
- [ ] Load all `data/kherson/` files at startup; Pydantic schemas match the spec
- [ ] `triage.py`: in-zone join, $T_{\text{impact}}$ lookup, $T_{\text{evac}}$, factor scores with reasons, status + uncertainty
- [ ] `router.py`: nearest OSNMA-authenticated responder; red vs. green routes; ETA at 25 km/h; "no safe road route" case
- [ ] Endpoints: `/api/sector/kherson`, `/api/scan`, `/api/checkin`, `/api/dispatch`, `/api/reset`
- [ ] Tests: hero ranks #1; the green route avoids every blocked edge; dispatch < 200 ms

## Phase 3 — Frontend: Map & 4-Step Flow (Sat afternoon/evening, ~4–5 h)
- [ ] `HeaderBar` (fixed event title, Simulate Warning, Reset) + `KpiStrip` (API values only)
- [ ] `TacticalMap`: dark basemap, Sentinel-1 overlay + opacity slider, hazard by evidence, blocked roads, people with accuracy radius, responders, routes
- [ ] `TriageQueue`: filters, cards with the "why" breakdown, Dispatch button
- [ ] `App.tsx` state machine `IDLE → WARNING_RECEIVED → HAZARD_CONFIRMED → CHECK_IN_ACTIVE → RESCUE_DISPATCHED`; Reset works
- [ ] "SYNTHETIC DATA" badge visible
- [ ] **Sat ~22:00 checkpoint:** all MUST acceptance criteria in the spec pass

## Phase 4 — SHOULD / STRETCH (only after the checkpoint passes)
- [ ] SHOULD: citizen phone card (EWSS alert text; replies labelled by channel; "Signal lost") + `POST /api/citizen-status` live re-score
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
