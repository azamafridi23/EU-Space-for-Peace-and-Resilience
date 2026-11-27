# Phase 2 Implementation Guide: Backend Triage, Routing & API

> **Audience:** an AI coding agent implementing Phase 2 in this repository. Your changes will be reviewed against this guide, `docs/1_mvp_specification.md` (the spec) and `AGENTS.md`.

## 0. Before you start

1. Read `AGENTS.md`, then the spec, especially:
   - §7 (API), §8 (schemas), §9 (triage), §10 (routing), §14 (acceptance), §15 (limitations);
   - §6.7: how the hero `P-001` was placed and why she must rank #1.
2. Read `backend/app/main.py`, `backend/tests/test_seed_data.py` (it already recomputes the hero's routes; reuse its approach) and `docs/3_phase1_seed_pipeline.md`.
3. Look at the real data in `backend/data/kherson/`. Field names there are the contract. **Do not modify any file in `backend/data/kherson/` or `backend/scripts/seed_kherson.py`.** Phase 1 is committed and reviewed.
4. The **non-negotiables in `AGENTS.md` apply**: no fabricated APIs or results, touch only what Phase 2 needs, stop and report when something is ambiguous.
5. Use only installed dependencies (FastAPI, Pydantic v2, NumPy, SciPy, Rasterio, GeoPandas, Shapely, OSMnx, NetworkX). Add nothing without a stated reason.

## 1. Goal and deliverables

The running backend loads every precomputed file **once at startup**, computes triage and routing in memory, and serves the 4-step operator flow. It makes **no network calls**: no CDSE, no Overpass, no OSMnx downloads.

| File | Content |
| :--- | :--- |
| `backend/app/data.py` (new) | Loads and validates all `backend/data/kherson/` files into one immutable `SectorData` object, plus precomputed per-person triage inputs |
| `backend/app/schemas.py` (new) | Pydantic v2 models for every request/response (§4) |
| `backend/app/triage.py` (new) | Pure functions: factors → score → status → ranked queue (§5) |
| `backend/app/router.py` (new) | Pure functions: eligible responder, red/green routes, ETA (§6) |
| `backend/app/routes.py` (new) | `APIRouter` with the endpoints in §3 and the in-memory demo state |
| `backend/app/main.py` (edit) | Lifespan startup loading, `include_router`; keep `/api/health` and the `/static/kherson` mount exactly as they are |
| `backend/tests/test_triage.py`, `test_router.py`, `test_api.py` (new) | §7 |

`data.py` is a small addition to the spec's folder list (spec §12): it keeps file loading out of the logic modules. Add it to §12.

## 2. Fixed decisions and spec clarifications

Apply the clarifications to the spec in the same change (§7–§10). They fill gaps that Phase 1 didn't need.

| Topic | Decision |
| :--- | :--- |
| Startup | FastAPI `lifespan` loads `SectorData` once and stores it on `app.state`. A missing or invalid file must fail startup with a clear message naming the file |
| Static inputs | Read `t_impact.tif` and `evac_dist_m.tif` into NumPy arrays at startup. Never read files per request |
| Graph | `ox.load_graphml("roads.graphml")` once. Make a projected copy (`ox.project_graph(G, to_crs="EPSG:32636")`) **only** for nearest-node snapping (`ox.distance.nearest_nodes`, which uses scipy on projected graphs). Build `G_safe` = `G` minus the `(u, v, key)` edges in `blocked_roads.geojson`, once |
| Person / facility / responder nodes | Snap every person, responder and facility to its nearest node once at startup, and store the node id plus the snap distance in metres |
| Check-in data | `registered_people.json` stores the scripted post-check-in outcome. Until `POST /api/checkin` runs, the API exposes people as **positions only** with `checkin_status: "NOT_ASKED"`. Names, ages and tags are not returned before check-in (spec §7; GDPR principle: personal data is unlocked only during an activated emergency) |
| Vulnerability values (new: spec §9 said "max over tags" but never gave values) | `wheelchair 1.0`, `oxygen_dependent 1.0`, `dialysis 0.9`, `elderly 0.6`, `child_care 0.5`, `lives_alone 0.4`, `aid_worker 0.3`; no tags → `0.0`. **`wheelchair` must stay 1.0**: the hero's #1 rank depends on it (spec §6.7 dominance) |
| Hazard factor | Point in a `radar`/`both` polygon → `1.0`; in a `terrain` polygon → `0.7`; otherwise within 300 m of any hazard polygon → `0.4`; otherwise `0.0` (out of zone). Use the polygons in `hazard.geojson`, exactly as the seed's dominance check did |
| `T_impact` | `t_impact.tif` at the person's pixel. If the pixel is nodata (`-1`; a near-zone person outside `H`), use the **nearest hazard cell's** value: precompute `scipy.ndimage.distance_transform_edt(t_impact < 0, return_indices=True)` once |
| `T_evacuate` | `evac_dist_m.tif` at the person's pixel ÷ `walking_speed_mps` ÷ 60. A value of `0` means already on mainland safe ground |
| Queue membership | `triage_queue` = every **in-zone** person whose status is not `SAFE_CONFIRMED` |
| Sort order | Score descending, then `NEED_HELP` before `NO_RESPONSE` (spec §9 tie-break), then `person_id` |
| Rounding | Score to 3 decimals; contributions to 3; `T_impact`/`T_evacuate` to 1 decimal (the UI rounds `T_impact` to 5 min, spec §11) |
| Eligible responder | Spec §10 as written: `status == "AVAILABLE"`, `osnma_status == "AUTHENTICATED"`, `type != "boat"`. "Nearest" = shortest **safe-graph** path length from the responder's node to the person's node. Put the eligible types in one constant: the user may later restrict road dispatch to `ambulance`/`ngo_team` |
| ETA | `eta_min` = safe route length **responder → person** ÷ 25 km/h. Also return `eta_total_min` (→ facility). Include `"eta_assumption": "25 km/h average road speed (assumed)"` |
| Destination | The facility with the shortest safe-graph distance **from the person**, any type. Return `{facility_id, name, type}`; the UI labels `school` as "school (assumed shelter)" |
| Dispatch state | A dispatched responder becomes `DISPATCHED` and is excluded from later dispatches. Dispatching the same person again returns the stored result unchanged (idempotent). `/api/reset` restores everything |
| Order guards | `POST /api/checkin` before `POST /api/scan` → **409**. `POST /api/dispatch` before check-in → **409**. Unknown `person_id` → **404**. `GET /api/sector/kherson` never changes state |
| Concurrency | Single operator; guard the mutable demo state with one `threading.Lock` |
| Wording | Code comments, field names and messages follow spec §2.5: EWSS *broadcasts* (one-way); replies come via `cell_sms`/`kineis`/`warden`; OSNMA is a trust signal ("UNVERIFIED", never "spoof-proof"); a "priority score", never "AI prediction" |

## 3. Endpoints (spec §7)

All paths are under `/api`. `GET /api/health` stays unchanged.

1. **`GET /api/sector/kherson`** → `{sector, people, responders, facilities}`:
   - `sector`: `sector.json` as-is;
   - `people`: positions only, `[{person_id, lat, lon, position_accuracy_m, checkin_status: "NOT_ASKED", synthetic}]` before check-in, full records after;
   - `responders`: the file plus the current `status`;
   - `facilities`: `facilities.geojson` as-is.
2. **`POST /api/scan`** → `{hazard, blocked_roads, overlays, metrics}`:
   - `hazard` and `blocked_roads`: the GeoJSON files as-is;
   - `overlays`: `{before_url: "/static/kherson/s1_before.png", after_url: "/static/kherson/s1_after.png", corners: sector.overlay_corners}`;
   - `metrics`: `metrics.json` as-is (`unreachable_high_priority` stays `null` until check-in).

   Marks the scan as done.
3. **`POST /api/checkin`** → `{people, triage_queue, counts, metrics}`:
   - `people`: full records plus `triage_status`, `in_zone` and `score` for every person, so the map can colour every pin;
   - `triage_queue`: per §5;
   - `counts`: `{total, in_zone, safe_confirmed, need_help, no_response, unreachable_high_priority, at_risk_reachable}`;
   - `metrics`: `metrics.json` with `unreachable_high_priority` filled from `counts`.
4. **`POST /api/dispatch {person_id}`** → per §6. Marks the unit `DISPATCHED`.
5. **`POST /api/reset`** → `{ok: true}`. Clears scan, check-in and dispatches; all responders return to `AVAILABLE`.

The SHOULD endpoint `POST /api/citizen-status` is **Phase 4**; don't build it now.

## 4. Schemas (`schemas.py`)

Use `Literal[...]` for every enum in spec §8 (statuses, channels, tags, responder types, OSNMA, evidence). Pass GeoJSON through as `dict[str, Any]`; don't model GeoJSON geometry in Pydantic.

Required models:
- `PersonPublic` (positions only) and `Person` (full record + `triage_status`, `in_zone`, `score`);
- `Responder`, `Metrics` (all spec §8 keys, including `reference_iou_city_bank`), `Counts`;
- `Reason {factor, value, contribution}`;
- `TriageItem`: spec §9 fields `{person_id, name, age, vulnerability_tags, score, status, uncertainty, reasons, t_evacuate_min, t_impact_min, minutes_silent, checkin_channel}`. **Add** `checkin_status`, `lat`, `lon` (needed for the NEED_HELP badge and "click card → centre map", spec §11) and `hazard_evidence` (`radar|terrain|both|near_zone`);
- `DispatchRequest`, `DispatchResponse` (§6);
- `SectorResponse`, `ScanResponse`, `CheckinResponse`.

Every endpoint declares its `response_model`.

## 5. Triage (`triage.py`), spec §9

Pure functions with no I/O. Static per-person inputs are precomputed once in `data.py`: in-zone flag, hazard evidence and factor, `T_impact`, `T_evacuate`.

1. **Factors** (each 0–1):
   - `hazard` (§2);
   - `vulnerability` = max over tags (§2 table);
   - `silence` = `min(minutes_silent / 30, 1)`;
   - `no_reply` = 1 if `NO_RESPONSE`;
   - `survivability_gap` = 1 if `T_evacuate > T_impact`.
2. **Score** = `sigmoid(Σ wᵢ·fᵢ + b)` with weights `hazard 1.5, vulnerability 1.5, silence 1.0, no_reply 1.0, survivability_gap 2.0`, `b = -3`. Keep the weights in one dict constant.
3. **`reasons`** = one entry per factor, `{factor, value, contribution = w·value}`, ordered by contribution descending.
4. **Status:**
   - `SAFE_CONFIRMED`: replied `SAFE`, or out of zone;
   - `UNREACHABLE_HIGH_PRIORITY`: in zone, `NO_RESPONSE`, and (`score ≥ 0.7` or survivability gap);
   - otherwise `AT_RISK_REACHABLE`.
5. **Uncertainty:** `HIGH` if `NO_RESPONSE`, else `LOW`.

**Verify:**
- `P-001` (Olena Koval) is `triage_queue[0]` with status `UNREACHABLE_HIGH_PRIORITY`, `survivability_gap = 1` and `uncertainty HIGH`;
- her `t_impact_min` and `t_evacuate_min` match the Phase 1 run (≈ 58.5 / 105.5). Read them from the data; never hard-code them.

## 6. Routing (`router.py`), spec §10

`plan_dispatch(person_id, state) -> DispatchResponse`:

1. **Pick the unit.** Run one Dijkstra on the **reversed** `G_safe` from the person's node (`weight="length"`), then pick the eligible, not-yet-dispatched responder with the smallest distance. Ties break on `unit_id`.
2. **Red route** = shortest path by `length` on the full `G`, responder → person. `blocked_crossed` = the number of consecutive node pairs whose **min-length parallel edge key** is in the blocked set. This is the same rule as the seed and `test_seed_data.py`; reuse it.
3. **Green route** = `G_safe` path responder → person, then person → destination facility (§2).
4. **Geometry:** build LineString coordinates from each edge's `geometry` (or straight node-to-node if absent), using the min-length key per pair.
   - Return GeoJSON Features: `red_route` and `green_route` with properties `{length_m}`.
   - The green route is a single LineString through the person's node. Also return `green_leg_to_person_m`.
5. **Response fields:**
   - `unit_id` and `unit_type`;
   - `red_route`, `green_route`, `blocked_crossed`;
   - `eta_min`, `eta_total_min`, `eta_assumption`;
   - `destination_facility`;
   - `person_snap_m` (distance from the pin to the route's end node);
   - `skipped_unverified`: units with `osnma_status != AUTHENTICATED` whose safe distance is **shorter** than the chosen unit's, shown as "UNVERIFIED". This is cheap and supports the OSNMA trust story.
6. **No green route** (person's node unreachable on `G_safe`): `green_route: null`, `reason: "No safe road route — boat unit needed"`. Still return the red route and the nearest available `AUTHENTICATED` boat as `suggested_boat_unit` (straight-line distance). **No eligible unit at all:** `unit_id: null` and a `reason`; never raise a 500.
7. **Performance:** dispatch must take **< 200 ms** after startup. One or two Dijkstras on ~2.3 k nodes take a few ms. Don't copy the graph per request.

**Verify:** for `P-001`:
- the chosen unit and destination match the seed's choice (log line: `unit=R-06`, `-> F-10`);
- red crosses ≥ 1 blocked edge;
- the green route crosses 0 and ends at a facility node;
- `eta_min` ≈ 6.1 km at 25 km/h ≈ 15 min.

Read the expected values from your own computation and **cross-check them against the seed log**. Don't hard-code them in the app.

## 7. Tests

Fast, offline; the whole suite stays < 10 s. Share loaded data through a session-scoped fixture.

- **`test_triage.py`:**
  - `P-001` ranks #1 with `UNREACHABLE_HIGH_PRIORITY`, the gap set and `HIGH` uncertainty;
  - every queue item's reasons sum (+ b) back to `logit(score)` within rounding;
  - no `SAFE_CONFIRMED` person is in the queue, and every queue person is in zone;
  - unit tests on hand-built inputs: the NEED_HELP-over-NO_RESPONSE tie-break; out of zone → `SAFE_CONFIRMED`; the `score ≥ 0.7` vs. survivability-gap paths to `UNREACHABLE_HIGH_PRIORITY`;
  - `counts` add up.
- **`test_router.py`:**
  - the hero dispatch invariants (§6 Verify);
  - `eta_min == round(leg_m / 1000 / 25 * 60, 1)`;
  - after dispatching the hero, `R-06` is `DISPATCHED` and dispatching another person never returns it;
  - a no-green-route case on a tiny hand-built `MultiDiGraph` returns `green_route is None` and the boat reason;
  - **timing:** median of 5 hero-equivalent `plan_dispatch` calls (fresh state each) < 200 ms.
- **`test_api.py`** (FastAPI `TestClient`):
  - full flow: sector → scan → checkin → dispatch → reset;
  - before check-in, people carry no `name` and all say `NOT_ASKED`;
  - check-in before scan → 409; dispatch before check-in → 409; unknown person → 404;
  - repeated dispatch is idempotent;
  - after reset all responders are `AVAILABLE` and people are `NOT_ASKED` again;
  - `/static/kherson/s1_after.png` is served.
- **Keep the existing tests passing:** `test_health.py`, `test_seed_data.py`.

## 8. Docs to update (required by `AGENTS.md`)

- **Spec:** the §2 clarifications (vulnerability values, queue membership and sort, extra `TriageItem` fields, ETA fields, dispatch response fields, 409/404 guards, `data.py` in §12).
- **`README.md`:** an API section with each endpoint and a `curl` example of the 4-step flow (backend on `:8000`).
- **`PROGRESS.md`:** tick the Phase 2 items, update Current Phase / Next Up, add a Changelog entry with the measured numbers (hero rank and score, dispatch ms).
- **`docs/4_phase2_backend.md`:** an explainer in the same format as `docs/3_phase1_seed_pipeline.md`, **with numbers only from your actual run**. Its "Honest limits" must match spec §15 and add the triage weights' status (hand-set, not learned).

## 9. Do not

- Make network calls, import `backend/scripts/seed_kherson.py`, or regenerate data.
- Hard-code any output number (scores, ETAs, counts, unit or facility ids) in app code. Tests may compare against values computed from the data files.
- Call the score an "AI prediction", or write "EWSS check-in/ack", "spoof-proof", or sub-metre citizen accuracy anywhere.
- Build frontend code, `/api/citizen-status`, or any STRETCH item.
- Change the eligibility rule, weights or thresholds beyond this guide. If something seems wrong, report it.
- Commit. The user commits after review.

## 10. Report back (in your final message)

1. The files created or changed.
2. A `curl` transcript (or TestClient dump) of the full flow, abbreviated:
   - `counts`;
   - the top 5 queue items with score, status, `T_impact` and `T_evacuate`;
   - the hero dispatch response without the coordinates.
3. Dispatch timing (median, max) and startup load time.
4. `uv run pytest backend/tests` output.
5. Any deviation from this guide and why, plus anything you were unsure about.
6. A suggested commit message (ending with the project's attribution line).
