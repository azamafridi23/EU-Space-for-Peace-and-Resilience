# Phase 3 Explainer: Frontend Map & 4-Step Operator Flow

## 1. What this phase was

Phase 3 built the single-screen dark-theme operator console (`frontend/src/`) that turns the backend's precomputed flood data, triage engine, and damage-aware router into a live 3-minute crisis workflow. In the demo flow, it brings all three questions onto one screen: **Question 1 (*"What happened, where?"*)** on the satellite-and-hazard map, **Question 2 (*"Who needs help first?"*)** in the explainable right-hand rescue queue, and **Question 3 (*"How do we reach them?"*)** via side-by-side red vs. green routes and the dispatch card.

## 2. How it works

Think of the frontend as a strict **step-gated control board** paired with a **layered tactical map**. The browser holds no pre-baked numbers and performs no geospatial math of its own: each operator click calls one backend endpoint, stores the returned JSON in a **React `useReducer` state machine** (a predictable state transition function where only valid step actions advance the screen), and renders the unlocked map layers and cards.

```mermaid
flowchart LR
    Mount["Page Load\nPOST /api/reset + header sync"] --> S0["IDLE\nStandby"]
    S0 -->|"1. Simulate Warning\nGET /api/sector/kherson"| S1["WARNING_RECEIVED\n150 grey pins (NOT_ASKED)\n8 responders · 95 facilities"]
    S1 -->|"2. Scan & Verify Sector\nPOST /api/scan"| S2["HAZARD_CONFIRMED\nSentinel-1 VV + radar/terrain polygons\n16 blocked roads · KPIs + UNOSAT IoU"]
    S2 -->|"3. Confirm & Send Warning\nPOST /api/checkin"| S3["CHECK_IN_ACTIVE\nColoured triage pins + 26-person queue\nOlena Koval #1 (score 0.96)"]
    S3 -->|"4. Dispatch Nearest Unit\nPOST /api/dispatch"| S4["RESCUE_DISPATCHED\nRed dashed vs. Green safe route\nR-06 -> P-001 -> F-10 (or boat card)"]
    S4 -.->|"Reset (any step)\nPOST /api/reset"| S0
```

Step-by-step walk-through of what happens on screen with the real numbers from our Kherson dataset:

1. **Clean startup sync (`IDLE`):**
   - Because the FastAPI backend remembers its state across browser refreshes, opening or reloading the page immediately calls `POST /api/reset` followed by `GET /api/sector/kherson` **for the header only** (`Kherson — Kakhovka Dam Breach` and `Scenario time: 6 Jun 2023, 18:00 (Kyiv time)`, parsed directly from the ISO string so the browser's local timezone never shifts the clock).
   - All four KPIs display `—`, the **SYNTHETIC DATA** badge is visible in the KPI strip, and **MapLibre GL** (an open-source GPU vector/raster map engine) fits the Kherson bounding box `[32.55, 46.58, 32.70, 46.68]`.
2. **Step 1 — Simulate Warning (`WARNING_RECEIVED`):**
   - Clicking **Simulate Warning** loads **GeoJSON** features (a standard JSON format for map points, lines, and polygons) for `95` medical/school facilities, `8` responder markers with **Galileo OSNMA** badges (`Authenticated` in green vs. `Unverified` in amber), and `150` grey resident pins (`NOT_ASKED`).
   - Clicking any resident pin before check-in shows only their ID and GNSS fix uncertainty (`position ±3–10 m`)—names, ages, and vulnerability tags are still locked on the server.
   - Around each resident pin, a translucent sky-blue circle shows their physical accuracy radius in metres using **Web Mercator zoom interpolation** (converting ground metres at Kherson's `46.63° N` latitude into screen pixels as you zoom from city view down to street level).
3. **Step 2 — Scan & Verify Sector (`HAZARD_CONFIRMED`):**
   - Clicking **Scan & Verify Sector** adds three bottom-to-top map layers:
     1. **Sentinel-1 VV radar image** (`/static/kherson/s1_after.png` or `s1_before.png`) with a **Before (`28 May, 15:36 UTC`) / After (`9 Jun, 15:36 UTC`)** toggle and an opacity slider (`60%` default).
     2. **Flood hazard polygons (`603` features)** split visually by evidence: **solid red** for `Confirmed (Sentinel-1 radar)` (`radar` and `both`) and **diagonal orange hatching** (drawn onto an off-screen HTML `<canvas>` pattern) for `Predicted (elevation model)` (`terrain`). Clicking any polygon shows its evidence source and formatted arrival time (`Flooded at scenario time` when `t_impact_min == 0`, `≈ N min` rounded to 5 minutes under 2 hours, or `≈ N h` at 2 hours and above).
     3. **Blocked roads (`16` flooded segments)** drawn with a dark casing and bright red centreline so they stand out clearly as impassable streets.
   - The KPI strip updates from `metrics`: **Impact area `65.9 km²` (`14.4 km² city bank`)**, **People in zone `76`**, and **Verified units `6 of 8`**. The map status bar displays **Radar-confirmed `10%` of hazard area** and **Agreement with UNOSAT (city bank, IoU) `0.736`** (with hover tooltip showing `0.893` across both banks).
4. **Step 3 — Confirm & Send Warning (`CHECK_IN_ACTIVE`):**
   - Simulates the one-way Galileo EWSS area warning broadcast and multi-channel check-in replies (`via SMS`, `via Kinéis tracker`, `via warden`).
   - Map pins recolour by triage status (`4` red `UNREACHABLE_HIGH_PRIORITY`, `22` amber `AT_RISK_REACHABLE`, `124` green `SAFE_CONFIRMED`). Residents who explicitly replied `NEED_HELP` also receive a **high-contrast white ring stroke** so status is never conveyed by colour alone.
   - The right panel reveals `26 people need attention · 14 silent` (counting silent residents inside the flood/near zone on the client rather than sector-wide `counts.no_response = 23`), four filter chips (`All (26)`, `Wheelchair / Med`, `Silent`, `Can't Outrun`), and the ranked cards.
   - **Olena Koval (`P-001`, 78 y, `Wheelchair`, `Lives alone`)** sits at **`#1`** with **`Priority score 0.96`**, `Status unknown (no reply)`, **`Needs ≈ 105 min to reach dry ground · water arrives ≈ 60 min`**, the red **`Can't outrun the water`** badge, and five proportional contribution bars (`+2.00`, `+1.50`, `+1.05`, `+1.00`, `+0.73`).
5. **Step 4 — Dispatch Nearest Unit (`RESCUE_DISPATCHED`):**
   - Clicking **Dispatch Nearest Unit** on Olena's card selects trusted warden unit **`R-06`**, fits the map camera to both routes, and draws:
     - **Dashed rose-red line:** normal shortest-path GPS route (`5.96 km`), crossing **`1` flooded road(s)**.
     - **Solid emerald-green line:** flood-safe route (`6.11 km`, **`ETA ≈ 15 min`** at `25 km/h`) continuing onward to hospital **`F-10`** (**`≈ 29 min` total to facility**).
   - Clicking **Dispatch Nearest Unit** on **`P-046`** (whose street network is completely cut off by flooded roads) renders the amber **"No safe road route — boat unit needed"** panel suggesting authenticated rescue boat **`R-05`** with its straight-line distance, draws the blocked red route for visual context, and leaves all road units `AVAILABLE`.

## 3. How it was implemented

### Files created or updated

- [`frontend/src/types.ts`](../frontend/src/types.ts): Exact TypeScript interfaces and literal unions mirroring [`backend/app/schemas.py`](../backend/app/schemas.py), plus `isUnlockedPerson` type guard, `OperatorState`, and `QueueFilter`.
- [`frontend/src/api.ts`](../frontend/src/api.ts): Typed `fetch` wrappers for the 6 backend endpoints (`getHealth`, `getKhersonSector`, `postScan`, `postCheckin`, `postDispatch`, `postReset`) and `ApiError(status, detail)` via the **Vite dev proxy** (which forwards `/api` and `/static` from `:5173` to FastAPI on `:8000`).
- [`frontend/src/format.ts`](../frontend/src/format.ts): Pure formatting helpers (`formatTImpact`, `formatTEvacuate`, `formatEta`, `formatScore`, `formatKm2`, `formatSharePercent`, string-parsed Kyiv `formatScenarioTime`, `FACTOR_MAX_WEIGHTS`, and spec-compliant wording labels).
- [`frontend/src/components/HeaderBar.tsx`](../frontend/src/components/HeaderBar.tsx): Brand title, sector name, Kyiv scenario clock + demo-time tooltip, live step banner (`Standby` / `Step 1/4` .. `Step 4/4`), `Simulate Warning`, and `Reset`.
- [`frontend/src/components/KpiStrip.tsx`](../frontend/src/components/KpiStrip.tsx): 4 API-driven KPI cards with `—` placeholders prior to unlock and the always-visible `SYNTHETIC DATA` badge next to *People in zone*.
- [`frontend/src/components/MapLegend.tsx`](../frontend/src/components/MapLegend.tsx): Collapsible bottom-left legend covering radar vs. elevation-model flood evidence, blocked roads, resident pin colours + white `NEED_HELP` stroke, unverified facilities, OSNMA badges, and red/green routes.
- [`frontend/src/components/DispatchPanel.tsx`](../frontend/src/components/DispatchPanel.tsx): Selected resident's dispatch summary (unit, OSNMA badge, ETA + assumption tooltip, unverified facility note, flooded roads crossed, `skipped_unverified` list, `> 50 m` road-snap note, and the amber boat-needed fallback card).
- [`frontend/src/components/TriageQueue.tsx`](../frontend/src/components/TriageQueue.tsx): Step action gate, client-derived silent-in-zone counter, 4 filter chips, ranked resident cards with per-factor contribution bars, and per-card dispatch state.
- [`frontend/src/components/TacticalMap.tsx`](../frontend/src/components/TacticalMap.tsx): CARTO dark-matter MapLibre canvas with 5-second / `onError` offline fallback, `<canvas>` diagonal hatch pattern registration, 7 ordered layers, click popups, `flyTo` on card click, and `fitBounds` on route dispatch and reset.
- [`frontend/src/App.tsx`](../frontend/src/App.tsx) & [`frontend/src/index.css`](../frontend/src/index.css): `useReducer` state machine, mount-time reset + header sync, button-disable guards, dismissible error banner, and dark-console popup CSS.
- [`docs/1_mvp_specification.md`](1_mvp_specification.md), [`README.md`](../README.md), [`PROGRESS.md`](../PROGRESS.md): Added `format.ts`, `MapLegend.tsx`, and `DispatchPanel.tsx` to spec §12, documented the two-terminal demo flow, and updated project progress.

### Key design decisions

- **Mount-time `POST /api/reset` + header-only `GET /api/sector/kherson`:** Prevents stale backend state after a browser refresh while still showing the real event name and scenario clock in `IDLE`.
- **Resilient offline basemap fallback:** If CARTO's vector tile style fails (`onError`) or does not load within `5 s` (e.g., venue Wi-Fi drops during the pitch), `TacticalMap` switches automatically to an inline dark `#090d16` MapLibre style and re-registers the `'hatch'` canvas pattern on `styledata` / `styleimagemissing`. The local Sentinel-1 PNGs, flood polygons, roads, pins, and routes continue rendering cleanly.
- **Zero hard-coded metrics or demo IDs:** Every number, rank, coordinate, and unit ID comes dynamically from the API responses; grepping `frontend/src` for dataset constants (`65.9`, `14.4`, `0.736`, `58.5`, `105.5`, `R-06`, `F-10`, `P-001`) returns zero matches.

- **MapLibre worker served as a static file (review fix, 27 Nov):** the first version rendered a blank map. MapLibre does all vector work (basemap tiles, GeoJSON layers) in a Web Worker it locates next to its own module. Vite's dev pre-bundling moves MapLibre to `node_modules/.vite/deps/`, and Vite injects `/@vite/client` into any JS it serves from `node_modules`, which crashes inside a worker. Only the Sentinel-1 image and HTML markers showed. Fix: a tiny plugin in `vite.config.ts` copies `maplibre-gl/dist/maplibre-gl-worker.mjs` into `public/` on every dev start and build (git-ignored), and `TacticalMap.tsx` calls `setWorkerUrl()` with that path. Verified in headless Chrome for both `vite dev` and the production build: all layers render, with no console errors.
- **Review polish:** the legend starts collapsed (it covered the Ostriv flood area and Olena's pin); the red route is drawn above the green one so the dashed "normal GPS" line stays visible where they overlap; the Unreachable KPI subtitle reads "no reply · highest risk" instead of the misleading "silent in zone".

### Commands to run and automated verification

```bash
# Terminal 1 — Backend
uv run uvicorn app.main:app --reload --app-dir backend --port 8000

# Terminal 2 — Frontend
cd frontend && npm run dev

# Build, lint, and backend test checks
cd frontend && npm run build && npm run lint
uv run pytest backend/tests
```

Verified automatically via:
- `cd frontend && npm run build && npm run lint` → `tsc -b && vite build` succeeded in `180 ms`; `oxlint` reported `0 warnings and 0 errors`.
- `uv run pytest backend/tests` → `18 passed` in `2.08 s` (zero backend files touched).
- Live `curl` walkthrough through the Vite `:5173` proxy (`GET /`, `GET /api/health`, `POST /api/reset`, `GET /api/sector/kherson`, `POST /api/scan`, `POST /api/checkin`, `POST /api/dispatch` for `P-001` and `P-046`, `GET /static/kherson/s1_after.png`) → all returned HTTP `200`.
- Grep audits across `frontend/src` for forbidden Galileo/AI wording and hard-coded dataset numbers → `0` matches.

### Manual Browser Demo Checklist (for Sat ~22:00 Checkpoint Sign-Off)

Run both servers (`:8000` and `:5173`), open `http://localhost:5173` in Chrome/Firefox at **`1440×900`** (and resize once to **`1280×720`**), and verify each item:

- [ ] **1. Full 4-step click path + Reset:** Click **Simulate Warning → Scan & Verify Sector → Confirm & Send Warning → Dispatch Nearest Unit** (on #1). Every step transitions cleanly with zero console or red-banner errors, and clicking **Reset** returns to `IDLE` (`Standby`, `—` KPIs, clean map fitted to sector bbox).
- [ ] **2. Radar vs. terrain styling & Sentinel-1 alignment:** After **Scan & Verify Sector**, confirm `Confirmed (Sentinel-1 radar)` polygons appear solid red while `Predicted (elevation model)` polygons appear diagonally hatched, and toggle the **Sentinel-1 radar (VV)** Before/After buttons + opacity slider to verify the dark river channel lines up with the Dnipro on the CARTO basemap.
- [ ] **3. Every KPI & status bar number matches the API:** Check *Impact area* (`65.9 km²`, `(14.4 km² city bank)`), *People in zone* (`76` + `SYNTHETIC DATA` badge), *Unreachable high-priority* (`—` before check-in, `4` after), *Verified units* (`6 of 8`), and the bottom status bar (`Radar-confirmed 10% of hazard area` and `Agreement with UNOSAT (city bank, IoU) 0.736`).
- [ ] **4. Hero `P-001` (Olena Koval) ranks #1 for the right reasons:** Confirm Olena is `#1` (`Priority score 0.96`, `Unreachable · High priority`, `Status unknown (no reply)`), displays `Needs ≈ 105 min to reach dry ground · water arrives ≈ 60 min` with the red `Can't outrun the water` badge, and shows all 5 factor bars led by `Can't outrun the water (+2.00)` and `Vulnerability (+1.50)`.
- [ ] **5. Red vs. green route contrast on `P-001`:** After dispatching Olena, zoom along her routes: confirm the dashed rose-red route crosses a bright-red blocked road segment (`Normal GPS route crosses 1 flooded road(s)`), while the solid green route (`R-06`, `ETA ≈ 15 min`) avoids every blocked road and continues to medical facility `F-10` (`≈ 29 min total to facility`).
- [ ] **6. Boat-fallback card on `P-046`:** Scroll the queue (or filter) to `P-046`, click **Dispatch Nearest Unit**, and confirm the amber **"No safe road route — boat unit needed"** panel appears suggesting boat `R-05` with straight-line metres, the blocked red route renders on the map, and no road unit is marked `en route`.
- [ ] **7. Clean page reload:** Advance halfway through the flow (e.g., Step 3), press browser Refresh (`Cmd+R`), and confirm the app resets cleanly to `IDLE` with header title and `6 Jun 2023, 18:00 (Kyiv time)` intact.
- [ ] **8. Offline basemap fallback (Wi-Fi off / DevTools block):** In browser DevTools → Network, block `basemaps.cartocdn.com` (or turn Wi-Fi off while keeping localhost running) and reload: confirm the `"Basemap offline · satellite & vector layers active"` badge appears within ~5 seconds and Step 1 → Step 4 still renders the Sentinel-1 PNGs, hatched/solid flood polygons, blocked roads, pins, and routes cleanly.

## 4. Honest limits

Consistent with [`docs/1_mvp_specification.md` §15](1_mvp_specification.md) and `AGENTS.md`:

- **Simulated Galileo & multi-channel communications:** The one-way EWSS warning broadcast, citizen replies (`via SMS`, `via Kinéis tracker`, `via warden`), responder HAS accuracy (`±0.3 m`), and OSNMA statuses (`Authenticated` / `Unverified`) are simulated in precomputed JSON. OSNMA authenticates navigation messages at the receiver and is never described as "spoof-proof"; citizens carry standard `±3–10 m` smartphone GNSS accuracy circles, never HAS.
- **Synthetic people & unverified OpenStreetMap facilities:** All `150` residents and `8` responders are synthetic (`SYNTHETIC DATA` badge always visible). Real hospital, clinic, and school points come from OpenStreetMap without live operational telemetry, so every facility popup and dispatch card explicitly notes `status not verified` and labels schools `school (assumed shelter)`.
- **Transparent rule-based priority score, not AI:** Queue order comes from a deterministic weighted formula (`survivability_gap`, `hazard`, `vulnerability`, `no_reply`, `silence`)—never labelled an "AI prediction".
- **Desktop console scope & single-operator state:** Layout targets `1440×900` / `1280×720` operations-room projectors (citizen mobile drawer `MobileDrawer.tsx` and live `/api/citizen-status` re-scoring belong to Phase 4 SHOULD tier), and backend state lives in a single in-memory `DemoState` process.

## 5. How to explain it in the pitch

**Pitch script (2–3 sentences):**
> "Here is the live operator console on Kherson at 18:00 on 6 June 2023. One click verifies the flood from Copernicus Sentinel-1 radar and elevation data—separating radar-confirmed water in solid red from terrain-predicted urban flooding in diagonal hatch, validated at `0.74` city-bank IoU against UNOSAT's ICEYE map—and flags `16` flooded streets. Broadcasting a one-way Galileo EWSS alert and collecting SMS, Kinéis, and warden replies surfaces `26` residents needing rescue led by wheelchair user Olena Koval, who needs `105 minutes` to evacuate before water arrives in `60`; one more click dispatches OSNMA-authenticated unit `R-06` along a green detour around the flooded road that normal GPS drives straight into."

**Likely judge questions:**

1. **"What happens in a real crisis operations centre if internet access to map tiles goes down?"**
   *Answer:* We built for that directly: if the external basemap fails or times out after 5 seconds, the console automatically switches to an offline dark canvas while keeping the local precomputed Sentinel-1 radar imagery, flood polygons, road network, resident pins, and responder routes fully interactive.
2. **"Why are some flood polygons solid red and others hatched?"**
   *Answer:* Coordinators need to know what was directly observed versus modelled. Solid red polygons were detected directly by Sentinel-1 SAR backscatter (`VV < -18 dB`), whereas hatched orange polygons are low-lying urban streets predicted by our Copernicus 30 m elevation spill model where C-band radar suffers urban double-bounce—and that distinction also feeds directly into the priority score (`1.0` vs. `0.7` hazard weight).
3. **"Does Galileo EWSS let citizens send an SOS reply back through the satellite?"**
   *Answer:* No—Galileo EWSS is strictly a one-way satellite-to-smartphone broadcast channel for alerting people inside the hazard polygon when cell towers are overloaded. In LIFELINE EU, check-in replies return over surviving SMS, Kinéis satellite IoT trackers carried by field teams/wardens, or door-to-door wardens, while residents who don't reply at all are automatically surfaced as `Status unknown (no reply)` so silence is never mistaken for safety.
