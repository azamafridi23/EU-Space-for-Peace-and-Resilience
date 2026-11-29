# Phase 3 Implementation Guide: Frontend Map & 4-Step Operator Flow

> **Audience:** an AI coding agent implementing Phase 3 in this repository. Your changes will be reviewed against this guide, `docs/1_mvp_specification.md` (the spec) and `AGENTS.md`. This phase ends at the **Sat ~22:00 MUST checkpoint**, so reliability beats polish.

## 0. Before you start

1. Read `AGENTS.md`, then the spec, especially:
   - §2 (hard rules), §7 (API), §11 (UI layout), §14 (acceptance criteria), §15 (limitations).
2. Read the backend contract **as built**:
   - `backend/app/schemas.py`: every response type;
   - `backend/app/routes.py`: step guards, idempotent dispatch, reset;
   - `README.md`: API section;
   - `docs/4_phase2_backend.md`.

   The backend is committed and reviewed. **Do not change any backend file.** If the contract seems wrong, stop and report.
3. Read the existing frontend: `frontend/src/App.tsx` (Phase 0 health-check shell), `main.tsx`, `index.css` (Tailwind v4 + MapLibre CSS already imported), `vite.config.ts` (proxies `/api` and `/static` to `127.0.0.1:8000`).
4. Use the installed stack only:
   - React 19, TypeScript, Tailwind v4, `maplibre-gl` 6, `react-map-gl` 8 (import from **`react-map-gl/maplibre`**), `lucide-react`.
   - **Add no npm packages.** If you believe one is required, stop and report.
5. The **non-negotiables in `AGENTS.md` apply**: no fabricated APIs, touch only what Phase 3 needs, stop when something is ambiguous.

## 1. Goal and deliverables

A single-screen operator console that runs the 3-minute demo: **Simulate Warning → Scan & Verify → Confirm & Send Warning → Dispatch**, with Reset. Every number on screen comes from the API.

| File | Content |
| :--- | :--- |
| `frontend/src/types.ts` (new) | TypeScript types mirroring `backend/app/schemas.py` **exactly**: field names, `null`ability, literal unions |
| `frontend/src/api.ts` (new) | Typed `fetch` wrappers for the 6 endpoints, plus an `ApiError` carrying the HTTP status and the backend's `detail` |
| `frontend/src/format.ts` (new) | Display helpers (§5): time rounding, percentages, km², scenario-time formatting |
| `frontend/src/App.tsx` (rewrite) | State machine (§3), data holding, layout |
| `frontend/src/components/HeaderBar.tsx` | Event title, scenario time, step banner, Simulate Warning / Reset, SYNTHETIC DATA badge |
| `frontend/src/components/KpiStrip.tsx` | 4 KPIs (§6) |
| `frontend/src/components/TacticalMap.tsx` | Map and all layers (§4) |
| `frontend/src/components/TriageQueue.tsx` | Action gate, filters, cards, dispatch result (§7) |
| `frontend/src/components/MapLegend.tsx`, `DispatchPanel.tsx` (new, small) | Legend and dispatch-result card. Add both to spec §12's component list |

**Not in this phase:** `MobileDrawer.tsx` (citizen phone card, SHOULD tier, Phase 4), `/api/citizen-status`, any STRETCH item, a UNOSAT reference layer.

## 2. Fixed decisions

| Topic | Decision |
| :--- | :--- |
| Viewport | Desktop/projector first: must look right at **1440×900** and still work at **1280×720**. No phone layout. Right panel ~400 px wide; the map fills the rest |
| Theme | Dark only (an operations console on a projector). Tailwind slate palette, like the Phase 0 shell |
| Backend sync on load | On app mount: `POST /api/reset`, then `GET /api/sector/kherson` **for the header only** (event name, scenario time). The backend keeps its state across browser reloads, so without the reset a reloaded page could be out of sync |
| Wording (spec §2.5, `AGENTS.md`) | "EWSS warning broadcast (one-way)". Replies "via SMS" / "via Kinéis tracker" / "via warden". OSNMA badge reads "Authenticated" or "**Unverified**", never "spoof-proof". "Priority score", never "AI". Terrain = "Predicted (elevation model)", radar = "Confirmed (Sentinel-1 radar)". Facilities: "status not verified"; schools "school (assumed shelter)" |
| Numbers | **No hard-coded metrics.** Missing → show `—` and hide its label suffix; never invent. The only literal numbers allowed are display rules (rounding steps, map styling, the 120-min hours threshold) |
| Basemap | CARTO dark-matter style `https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json`. **Offline fallback:** if the style fails to load (`onError` or timeout ~5 s), switch to an inline style with just a dark `background` layer. The Sentinel-1 overlay and data layers still give full context. Show a small "Basemap offline" note |
| Errors | Every API call: disable the triggering button while pending (no double clicks); on failure show a dismissible red banner with the backend's `detail`, and keep the current state. A 409 means a step-order bug: show it, don't crash |
| State updates | Keep server responses in state as returned. Derive everything else (filters, counts shown, map GeoJSON) with `useMemo` |

## 3. State machine (`App.tsx`)

Use `useReducer` with states `IDLE → WARNING_RECEIVED → HAZARD_CONFIRMED → CHECK_IN_ACTIVE → RESCUE_DISPATCHED`.

| State | Action-gate button (top of right panel) | API call on click | Next state | What appears |
| :--- | :--- | :--- | :--- | :--- |
| `IDLE` | **Simulate Warning** (also in the header) | `GET /api/sector/kherson` | `WARNING_RECEIVED` | People (grey, positions only), responders, facilities. Banner: dam breached upstream, water rising, no targeted warning sent yet |
| `WARNING_RECEIVED` | **Scan & Verify Sector** | `POST /api/scan` | `HAZARD_CONFIRMED` | S1 overlay + slider, hazard polygons, blocked roads, KPIs Impact/People in zone/Verified units, status bar |
| `HAZARD_CONFIRMED` | **Confirm & Send Warning** (tooltip: "EWSS warning broadcast to the hazard area; replies arrive via SMS, Kinéis tracker or wardens") | `POST /api/checkin` | `CHECK_IN_ACTIVE` | Pins coloured by triage status, queue, Unreachable KPI |
| `CHECK_IN_ACTIVE` | (none: dispatch from cards) | `POST /api/dispatch` per card | `RESCUE_DISPATCHED` on first success | Red/green routes, dispatch panel |
| `RESCUE_DISPATCHED` | (none) | more dispatches allowed | stays | Routes of the **selected** dispatched person |
| any | **Reset** (header) | `POST /api/reset`, then clear all client state | `IDLE` | Clean map |

A step banner in the header shows "Step n/4", a one-line description of the current state, and the scenario time.

## 4. Map (`TacticalMap.tsx`)

`Map` from `react-map-gl/maplibre`. Initial view: fit `sector.bbox`. Layer order, bottom to top:

1. **Sentinel-1 overlay** (after scan):
   - `image` source with `url` from `overlays.after_url` / `before_url` and `coordinates = overlays.corners` (order TL, TR, BR, BL, as given);
   - a raster layer with `raster-opacity` bound to a slider (default 0.6);
   - a Before/After toggle;
   - label the control "Sentinel-1 radar (VV)" plus the scene dates from `sector.event.s1_before` / `s1_after`.
2. **Hazard** (`hazard` GeoJSON):
   - `radar` and `both` → **solid** red fill (opacity ~0.45) + outline;
   - `terrain` → **hatched** fill via `fill-pattern`. Create the pattern once in `onLoad`: draw diagonal lines on an 8×8 or 16×16 `<canvas>` and call `map.addImage('hatch', imageData)`. Re-add it if the style reloads (basemap fallback);
   - a thin outline for all.

   Popup on click: evidence label and "Water arrives ≈ X" from `t_impact_min` (§5; `0` → "Flooded at scenario time").
3. **Blocked roads** (`blocked_roads`): solid bright red lines (~3 px) with a darker casing underneath, so they read as roads.
4. **Facilities** (`facilities` GeoJSON): small blue circles (hospital/clinic) and teal (school). Popup: name, type label, "status not verified".
5. **Routes** for the selected dispatch:
   - **red route** dashed (`line-dasharray`), ~4 px, labelled "Normal GPS route (crosses flooded road)";
   - **green route** solid, ~5 px;
   - on a new dispatch, `fitBounds` to both routes with padding.
6. **People:** one GeoJSON source built in the client from the `people` array.
   - **Accuracy radius:** a semi-transparent circle layer whose radius is in **metres**. Pixels per metre at zoom z = 2^z / (156543.03 · cos(lat)). Use an `interpolate`/`exponential 2` zoom expression multiplied by `['get', 'position_accuracy_m']`, computing the cos-term from the sector's centre latitude.
   - **Pin colour** by state:
     - before check-in: grey (`NOT_ASKED`);
     - after: `UNREACHABLE_HIGH_PRIORITY` red, `AT_RISK_REACHABLE` amber, `SAFE_CONFIRMED` green;
     - selected person: white ring.
   - **Don't use colour alone:** `NEED_HELP` pins get a white stroke, and the legend explains it.
   - Popup: before check-in, only `person_id` + "position ±X m". After: name, status, check-in channel label.
7. **Responders:** react-map-gl `Marker`s (only 8) with a lucide icon per type:
   - ambulance `Ambulance`, boat `Ship`, warden `UserRound`, ngo_team `Users`, or the closest available icons (check they exist in the installed `lucide-react`);
   - a small badge: `ShieldCheck` green "Authenticated" or `ShieldAlert` amber "Unverified";
   - a dimmed style when `DISPATCHED`.
   - Tooltip: unit id, type, OSNMA status, "Kinéis IoT online/offline", "position ±X m".

**Legend** (`MapLegend.tsx`, bottom-left of the map): every symbol above, with the §2 wording.

**Status bar** (bottom of the map, after scan):
- "Radar-confirmed **{radar_confirmed_share}%** of hazard area";
- "Agreement with UNOSAT (city bank, IoU) **{reference_iou_city_bank}**", with tooltip `reference_name` + "7 June ICEYE map; both-banks IoU {reference_iou}". Hide this item if `reference_iou_city_bank` is `null`.

**Clicking a queue card** selects the person: fly to them (`flyTo`, zoom ~15) and show that person's routes if dispatched.

## 5. Formatting rules (`format.ts`)

- **`T_impact`** (spec §11): `0` → "flooded now"; `< 120` min → "≈ N min", rounded to the nearest **5 min**; `≥ 120` min → "≈ N h", rounded to the nearest hour. Always with the tooltip "Model estimate: linear water rise, 30 m elevation model". Queue items #2–#4 have T_impact of 21–33 h, so the hours rule matters.
- **`T_evacuate`:** same rounding, with the tooltip "Straight-line walk to dry mainland at this person's walking speed".
- **ETA:** "≈ N min", **1 decimal → whole minutes**, with the tooltip = `eta_assumption` from the response, verbatim.
- **Score:** 2 decimals ("priority score 0.96"). Reason bars scale `contribution` against the largest possible contribution (`hazard 1.5`, `vulnerability 1.5`, `silence 1.0`, `no_reply 1.0`, `survivability_gap 2.0`; mirror the backend's `FACTOR_WEIGHTS` in one constant).
- **Percentages** from shares: `share × 100`, 0 decimals. **km²:** 1 decimal.
- **Scenario time:** parse `sector.event.scenario_now` **from the string** (it carries `+03:00`) and display "6 Jun 2023, 18:00 (Kyiv time)". Don't convert to the browser's timezone.
- **Factor names in plain words:** `survivability_gap` → "Can't outrun the water", `hazard` → "In flood zone", `vulnerability` → "Vulnerability", `no_reply` → "No reply", `silence` → "Silent for N min".

## 6. Header & KPIs

- **`HeaderBar`:**
  - "LIFELINE EU" + `sector.name`;
  - "Scenario time: …" (labelled as a demo scenario time; tooltip "Labelled demo time during the rising flood, not a historical alert time");
  - the step banner;
  - Simulate Warning (enabled only in `IDLE`) and Reset;
  - the **SYNTHETIC DATA** badge next to the people KPI (spec §11), always visible.
- **`KpiStrip`:**

  | KPI | Value | When shown |
  | :--- | :--- | :--- |
  | Impact area | `impact_area_km2` km², with "({impact_area_city_bank_km2} km² city bank)" | after scan |
  | People in zone | `counts.in_zone` after check-in, else `metrics.people_in_zone`, + SYNTHETIC DATA badge | after scan |
  | Unreachable high-priority | `counts.unreachable_high_priority` | after check-in, otherwise `—` |
  | Verified units | `metrics.verified_units` of `responders.length`, tooltip "Galileo OSNMA authenticated receivers" | after scan |

  Before the value is available, every KPI shows `—`.

## 7. Right panel: action gate, filters, queue, dispatch (`TriageQueue.tsx`, `DispatchPanel.tsx`)

1. **Action gate:** the current step's button (§3) with a one-line explanation. During `CHECK_IN_ACTIVE`/`RESCUE_DISPATCHED`: a summary line, e.g. "{queue length} people need attention · {silent in zone} silent". **Silent in zone** = people with `in_zone && checkin_status === "NO_RESPONSE"`, derived on the client. Don't use `counts.no_response`, which covers all 150 people.
2. **Filters** (spec §11), as chips with counts:
   - All;
   - Wheelchair / Medical: tags `wheelchair`, `oxygen_dependent` or `dialysis`;
   - Silent: `NO_RESPONSE`;
   - Can't Outrun: `t_evacuate_min > t_impact_min`.
3. **Cards** (`triage_queue` order, never re-sorted):
   - rank, name, age, tag chips;
   - status badge, with "uncertainty HIGH" shown as "Status unknown (no reply)";
   - priority score;
   - "**Needs ≈ X to reach dry ground · water arrives ≈ Y**", with a red "Can't outrun the water" badge when there's a gap;
   - "Silent N min" or "Replied via {channel}";
   - the **"Why" breakdown**: one bar per reason, largest first, with the contribution value.
   - **Dispatch** button. Disabled while pending; after success it reads "Unit {unit_id} en route".
   - Clicking a card body selects the person (§4).
4. **`DispatchPanel`** (shown for the selected dispatched person):
   - unit id + type + OSNMA badge;
   - "ETA ≈ N min" (tooltip `eta_assumption`), then total to destination;
   - destination name + type label;
   - "Normal GPS route crosses **{blocked_crossed}** flooded road(s)";
   - if `skipped_unverified` is non-empty: "Skipped closer unit(s): R-xx (Unverified)";
   - if `person_snap_m > 50`: a small note "Route ends {person_snap_m} m from the person (nearest drivable road)".
   - **No safe road route** (`green_route === null`): an amber card "No safe road route — boat unit needed", the suggested boat (`suggested_boat_unit.unit_id`, straight-line distance), and the red route drawn for context. **Do not** show a unit as dispatched: `unit_id` is `null` here. This is the real case for `P-046`.
   - **No eligible unit** (`unit_id === null` and a `reason`): show the reason.
5. Approve/Modify/Reject controls are **not** in this phase (a possible Phase 4 item).

## 8. Verification

There is no frontend test framework, and you must **not add one**. Verify like this, and report each item:

1. `cd frontend && npm run build && npm run lint`: zero errors and zero lint warnings.
2. `uv run pytest backend/tests`: still 18 passed (you changed no backend file).
3. Start both servers and check through the **Vite proxy** with `curl`:
   - `:5173/` serves the app;
   - `:5173/api/health` returns ok;
   - the full flow `POST :5173/api/reset` → `GET :5173/api/sector/kherson` → `POST scan` → `POST checkin` → `POST dispatch {"person_id":"P-001"}` returns 200s;
   - `:5173/static/kherson/s1_after.png` returns 200.
4. Grep `frontend/src` for forbidden wording: `spoof-proof`, `AI prediction`, `EWSS check`, `EWSS ack`, `±0.2`, `HAS` next to citizens. There should be no matches.
5. Grep `frontend/src` for hard-coded metric values from the data (`65.9`, `14.4`, `0.736`, `58.5`, `105.5`, `R-06`, `F-10`, `P-001` outside comments). There should be no matches.
6. Write `docs/5_phase3_frontend.md` (format of `docs/4_phase2_backend.md`). It must contain a **manual demo checklist** for the user to click through in a browser. Mirror spec §14:
   - steps 1→4 click through without errors, and Reset gives a clean state;
   - radar vs. terrain look different, and the S1 overlay lines up with the river on the basemap;
   - every KPI and status value matches the API;
   - Olena is #1 with the gap and "why" breakdown;
   - her red route crosses a blocked road, and the green route avoids it and ends at a facility;
   - `P-046` shows the boat card;
   - a page reload starts clean;
   - with Wi-Fi off, the basemap falls back while the data layers still render.

   If you cannot open a browser yourself, say so explicitly in your report. Don't claim visual checks you didn't do.

## 9. Docs to update (required by `AGENTS.md`)

- **`README.md`:** how to run both servers for the demo (two terminals) and the demo click path.
- **`PROGRESS.md`:** tick the Phase 3 items you verified (leave the "Sat ~22:00 checkpoint" box for the user), update Current Phase / Next Up, add a Changelog entry.
- **Spec §12:** add `format.ts`, `MapLegend.tsx`, `DispatchPanel.tsx`.

## 10. Do not

- Change backend code or data, or call any endpoint other than the 6 in the backend.
- Hard-code metrics, ids or demo-person behaviour in the UI. The UI must work for any person in the queue.
- Add npm packages, a router, a state library or a test framework.
- Build the citizen phone card, Approve/Modify/Reject, or any STRETCH item.
- Use the forbidden wording (§2).
- Commit. The user commits after review.

## 11. Report back (in your final message)

1. The files created or changed.
2. Build and lint output, and backend test output.
3. The curl proxy checks (§8.3) with status codes.
4. The grep results for §8.4 and §8.5.
5. What you verified visually and what you could not (be explicit).
6. Any deviation from this guide and why, plus anything you were unsure about.
7. A suggested commit message (ending with the project's attribution line).
