# Phase 1 Explainer: Offline Seed Pipeline (Kherson)

## 1. What this phase was

Phase 1 built the offline geospatial data pipeline (`backend/scripts/seed_kherson.py`) that turns raw European satellite observations, terrain elevation, and OpenStreetMap street graphs of Kherson into ready-to-load crisis files in `backend/data/kherson/`. In the demo flow, it directly answers **Question 1 (*"What happened, and where?"*)** and precomputes the flood timing, mainland evacuation distances, blocked streets, and resident/responder registries needed by **Question 2 (*"Who needs help first?"*)** and **Question 3 (*"How do we reach them?"*)**.

## 2. How it works

During a real urban flood, radar satellites see open floodplain water through clouds and darkness, but buildings bounce radar beams back strongly so flooded city streets stay hidden. Our pipeline combines **Sentinel-1 radar** with the **Copernicus elevation model** so radar confirms open water while terrain physics fills in the flooded city streets between buildings and estimates *when* rising water reaches each block.

```mermaid
flowchart TD
    S1["Sentinel-1 VV Radar (28 May & 9 Jun 2023)"] -->|"VV < -18 dB"| Masks["Permanent River (P) & New Radar Water (R)"]
    DEM["Copernicus GLO-30 DEM (AWS COG -> 10 m bilinear)"] -->|"Priority-flood from P"| Spill["Spill Level e (ridge-clearing height)"]
    Masks --> Spill
    Spill -->|"+5.37 m gauge rise"| Hazard["Hazard Polygons (both / radar / terrain) + t_impact.tif + evac_dist_m.tif"]
    OSM["OpenStreetMap (roads, buildings, hospitals, schools, Dnipro)"] -->|"Right-bank split & t_impact == 0"| RoutingInputs["roads.graphml + blocked_roads.geojson + facilities.geojson"]
    Hazard --> RoutingInputs
    RoutingInputs -->|"Deterministic search"| Registry["150 Synthetic Residents (Hero P-001) + 8 Responders + metrics.json"]
    UNOSAT["UNOSAT ICEYE 7 Jun Reference"] -->|"Independent check only"| Metrics["reference_iou = 0.893"]
```

Step-by-step walk-through with the actual numbers from our run:

1. **Inputs (radar + elevation):**
   - **Sentinel-1 Synthetic Aperture Radar (SAR)** — an active microwave sensor that images Earth day or night through cloud cover. Smooth open water acts like a mirror angled away from the satellite, so the returned signal (**VV backscatter**, measured in **decibels, dB**) drops below `-18 dB`. We fetch two scenes on the exact same ascending orbit over our `1150 × 1110` (`~10 m`) Kherson grid: pre-breach `2023-05-28T15:36:57Z` and post-breach `2023-06-09T15:36:57Z`.
   - **Copernicus GLO-30 Digital Elevation Model (DEM)** — a `1 arc-second` (`~30 m`) elevation grid fetched from the public AWS Open Data **Cloud-Optimized GeoTIFF (COG)** mirror and smoothly interpolated (**bilinear resampling**) onto the same `1150 × 1110` grid (`range = -3.44..68.49 m`, `median = 2.30 m`, `0` missing pixels).
2. **Separating permanent river from new floodwater:**
   - Pre-breach water (`before < -18 dB`, cleaned with a `3×3` **morphological opening**—shrinking then regrowing by 1 pixel to strip radar speckle—and keeping bodies `>= 5 ha`) marks the permanent Dnipro river channel `P`. Its median elevation sets the pre-flood river surface: **`normal_level_m = 0.00 m`**.
   - Pixels that turned dark after the breach (`after < -18 dB` and `before >= -18 dB`) total **`18.28 km²`** raw across the sector (**`6.65 km²`** after `3×3` opening and dropping blobs `< 0.5 ha` to form `R`). On the right (city) bank alone, radar sees only **`2.39 km²`** raw (**`0.32 km²`** cleaned)—because the 9 June pass is 1.5 days after peak water and city walls/rooftops create **double-bounce** reflections (`VV > -18 dB`) that hide flooded streets.
3. **Priority-flood spill level & gauge-anchored peak:**
   - Low ground behind a high embankment shouldn't flood until water tops the ridge between it and the river. A **priority-flood** algorithm expands outward from the permanent river `P` to compute every pixel's **spill level `e`**—the lowest water level needed to clear every ridge along a continuous path from the river.
   - Adding the Kherson gauge's measured rise (`5.68 m - 0.31 m = 5.37 m`) gives **`peak_level_m = 5.37 m`**. Every cleaned city-bank radar pixel lies below this level (**`radar_recall_city_bank = 1.000`**). Cleaning `(e <= 5.37 m) & ~P` with a `3×3` **morphological closing** (filling 1-pixel gaps) and merging with `R` produces **`603` hazard polygons** covering **`65.94 km²`** overall and **`14.39 km²`** on the city bank (`10.1%` radar-confirmed across the whole sector).
4. **Independent validation against UNOSAT:**
   - Comparing our `65.94 km²` hazard (never tuned to the reference) against UNOSAT's 7 June commercial ICEYE SAR flood map (`60.40 km²` in the bbox, `11.52 km²` on the city bank) yields an **Intersection-over-Union (IoU)**—overlap area divided by combined area—of **`0.736` on the city bank**, the number that matters for rescue. Across both banks it is `0.893`, but that figure is flattered by the large open left-bank floodplain, which almost any flood model gets right. Both are after-the-fact checks; neither was used to choose anything.
5. **Time-to-impact, mainland evacuation distance, and blocked roads:**
   - Over the 47-hour rise (`6 June 04:00` → `8 June 03:00 EEST`), water climbs linearly from `0.00 m` to `5.37 m`. An automated hourly search (`6 June 08:00` → `7 June 09:00 EEST`) picks the earliest hour where all hero rescue conditions hold: **`scenario_now = 2023-06-06T18:00:00+03:00`** (14 hours into the rise), when **`61.5%`** of hazard cells are already under water (`t_impact_min == 0`).
   - Intersecting OpenStreetMap's **largest Strongly Connected Component (SCC)**—the main road network where every intersection can reach every other (`2,340` nodes, `6,437` edges)—with `t_impact_min == 0` flags **`16` flooded road edges (`4.39 km`)**, while keeping elevated river bridges (`Острівське шосе`) passable until their ground-level approach nodes flood. Outside a `100 m` safety buffer around the hazard sit **`95` safe right-bank facilities** (`42` hospitals/clinics and `53` schools).
   - A **Euclidean distance transform** (`evac_dist_m.tif`) measures straight-line metres from every right-bank cell to **mainland safe ground** (the largest continuous dry area on the right bank, ignoring isolated apartment-rooftop islands inside the flood).
6. **Synthetic residents, responders, and Hero `P-001`:**
   - Places `8` synthetic responder units (`6` with `AUTHENTICATED` Galileo OSNMA status) and `150` synthetic residents on unique right-bank residential buildings (`76` in or within `300 m` of the hazard; `15` silent inside the hazard).
   - **Olena Koval (`P-001`, age 78, wheelchair user, `0.45 m/s`, silent `22 min`)** is placed by deterministic search in Korabel/Ostriv, 37 m from the nearest drivable road node (a search rule: ≤ 100 m, so her route visibly ends at her pin). Water reaches her street in **`58.5 min`**, and evacuating to mainland dry ground takes **`105.5 min`** (a `47 min` survivability gap). The shortest GPS route from nearest trusted unit **`R-06`** crosses **`1` flooded road**. The safe route reaches her in ~6.1 km (~15 min at 25 km/h, well before the water), then continues to facility **`F-10`** (`11.90 km` in total).

## 3. How it was implemented

### Files created or updated

- [`backend/scripts/seed_kherson.py`](../backend/scripts/seed_kherson.py): Single-file 10-step offline pipeline with raw download caching in `backend/data/raw/kherson/` and CLI flags `--refresh` and `--scenario-now`.
- [`backend/tests/test_seed_data.py`](../backend/tests/test_seed_data.py): Offline `pytest` suite checking all 12–13 output files, schemas, `< 50 MB` file sizes, `P-001` survivability gap and hazard-factor dominance, and full NetworkX red/green routing invariants.
- `backend/data/kherson/` (committed precomputed demo dataset, `~13.1 MB` total): `sector.json`, `s1_before.png`, `s1_after.png`, `hazard.geojson`, `t_impact.tif`, `evac_dist_m.tif`, `roads.graphml`, `blocked_roads.geojson`, `facilities.geojson`, `registered_people.json`, `responders.json`, `reference_flood.geojson`, `metrics.json`.
- [`docs/1_mvp_specification.md`](1_mvp_specification.md), [`AGENTS.md`](../AGENTS.md), [`README.md`](../README.md), [`PROGRESS.md`](../PROGRESS.md): Updated with verified pinned-pair data facts, `evac_dist_m.tif`, and run commands.

### Key design decisions

- **AWS Open Data GLO-30 COG instead of CDSE DEM:** CDSE's Process API rejected `COPERNICUS_30` with `HTTP 403` for standard OAuth clients and silently serves 90 m `GLO-90` by default. Reading native `1″` `GLO-30` from the public AWS mirror (`dem_glo30_native.tif`, `603 KB`) preserves 30 m detail with a documented `GLO-90` fallback.
- **Gauge-rise `peak_level_m` (`+5.37 m`) instead of radar IoU fitting:** Because `95%` of radar open water lies on the flat `0–1.2 m` left-bank reed marshes while city buildings mask urban water via double-bounce, fitting water level to radar IoU collapsed at `1.15 m` (flooding only `4` city buildings). Anchoring amplitude to the Kherson gauge delta (`5.37 m`) matches the timing source, and captures `100%` of city-bank radar water. The UNOSAT ICEYE IoU (`0.736` city bank) is an after-the-fact check, not the reason for this choice.
- **`evac_dist_m.tif` to mainland safe ground:** GLO-30 includes building/tree heights, leaving `>= 0.5 ha` "dry rooftop islands" inside flooded Ostriv every `100–285 m`. Measuring distance to the largest connected dry mainland component prevents claiming a wheelchair user is "safe" by moving onto a surrounded courtyard.
- **Bridge approach check (`spec §6.5`):** Sentinel-1 `before` reflects off the concrete deck of the `952 m` `Острівське шосе` bridge (`VV >= -18 dB`), preventing river pixels directly under the span from entering `P`. Blocking `bridge=*` edges only when an endpoint approach node is flooded keeps elevated river bridges passable until their ground approaches flood.

### Commands to run and how it was verified

```bash
# Run offline seed pipeline (uses raw caches in ~23 s; add --refresh to re-download)
uv run python backend/scripts/seed_kherson.py

# Run fast offline tests (< 2 s)
uv run pytest backend/tests
```

Verified via:
- `uv run pytest backend/tests` → `8 passed` in `1.46 s`.
- Warm-cache rerun inside a network-isolated sandbox → finished in `22.6 s` with zero network calls and identical SHA-256 checksums across all JSON and GeoJSON outputs.
- Visual inspection of `backend/data/raw/kherson/debug_quicklook.png` → confirmed permanent river channel stays clear, flood wraps Korabel/Ostriv and riverfront quays, magenta blocked streets match flooded low roads, and `P-001`'s green route ends 37 m from her pin and avoids the flooded street on its way to `F-10`. The red and green routes differ by only ~150 m, so the detour is visually small.

## 4. Honest limits

Stated transparently, matching [`docs/1_mvp_specification.md` §15](1_mvp_specification.md):

- **Radar timing and urban blindness:** Sentinel-1 had no pass over Kherson on 7–8 June; our 9 June `15:37 UTC` scene is ~1.5 days **after** the crest while water was receding, and urban building double-bounce hides flooded city streets (`0.32 km²` cleaned radar water on the city bank, `0` residential centroids in `R`). City-bank hazard is therefore almost entirely `terrain` (`predicted`), and `peak_level_m` comes from the gauge rise rather than radar calibration.
- **Linear rise model & gauge hours:** Water is modelled as rising linearly over 47 hours (`6 June 04:00` → `8 June 03:00 EEST`), whereas real dam-wave hydrographs rise fastest early on. While the ~5.6 m 8 June crest is corroborated by UN OCHA, the exact `04:00`/`03:00` hours and `0.31 m`/`5.68 m` readings come from a secondary citation of ResearchGate `373313347` not yet read directly; `T_impact` is displayed as an approximate model estimate (`≈`).
- **30 m surface model (DSM):** Copernicus GLO-30 measures rooftops and tree canopies rather than bare-earth pavement, with metre-level vertical error. Over a 47-hour rise, `30 min` corresponds to ~`5.7 cm` of water—far finer than DEM vertical accuracy—so `terrain` polygons carry lower hazard weight (`0.7`) and hatched styling, and urban built-up blocks slightly under-state street flooding.
- **Flat-water-surface peak:** `peak_level_m = normal_level_m + 5.37 m` assumes a flat peak water plane across the `11.5 × 11 km` sector without hydrodynamic slope.
- **Static road blocking at `scenario_now`:** Roads are blocked if already flooded at `scenario_now` (`t_impact_min == 0`); a vehicle could traverse an edge scheduled to flood slightly later during its drive.
- **Straight-line evacuation distance:** `evac_dist_m.tif` uses straight-line Euclidean distance to mainland dry ground rather than street-network walking paths around water.
- **Synthetic people & chosen `scenario_now`:** All `150` residents and `8` responders are synthetic (`"synthetic": true`), `P-001` is placed by deterministic search to illustrate the survivability gap (with her `58.5 min` and `105.5 min` times computed by the pipeline, never typed in), and `scenario_now` (`2023-06-06T18:00:00+03:00`) is a labelled demo clock rather than a historical alert timestamp.

## 5. How to explain it in the pitch

**Pitch script (2–3 sentences):**
> "Over Kherson after the Kakhovka dam breach, Sentinel-1 radar confirms `6.7 km²` of new water, almost all on the open floodplain, because building reflections hide nearly every flooded street inside the city. By combining radar with a Copernicus GLO-30 ridge-spill model anchored to the Kherson river gauge, LIFELINE EU reconstructs the `65.9 km²` flood zone (`14.4 km²` in the city), which overlaps UNOSAT's independent near-peak ICEYE map with an IoU of `0.74` on the city bank. It blocks `16` already-flooded road segments and flags that 78-year-old wheelchair user Olena Koval needs about `106 minutes` to reach dry ground while water reaches her street in about `59`."

**Likely judge questions:**

1. **"Why is radar confirming only ~10% of your hazard area—doesn't that mean Sentinel-1 failed?"**
   *Answer:* That's actually the core operational problem we solve. First, Sentinel-1 had no pass over Kherson on 7–8 June. The 6 June 04:05 UTC pass came before the water reached the city, so the first usable image is 9 June, about 36 hours after peak water. Second, C-band radar bounces brightly off building walls in cities like Korabel/Ostriv (`0.32 km²` cleaned radar water on the city bank). Sentinel-1 gives cloud-free proof of the event on open water, and our Copernicus DEM spill model fills in the blind spots between buildings—an IoU of `0.736` on the city bank against UNOSAT's near-peak ICEYE commercial radar map, without ever fitting to it. (Across both banks it's `0.893`, but the open floodplain makes that number easy.)
2. **"How accurate is a 59-minute time-to-impact estimate from a 30-metre elevation model?"**
   *Answer:* It's an order-of-magnitude prioritization signal, not a centimetre street gauge, and we label it explicitly as `≈` with a model-estimate tooltip in the UI. GLO-30 is a 30 m surface model and our 47-hour rise is linear; upgrade paths in production are 1–2 m national LiDAR bare-earth DTMs where available and 2D shallow-water hydrodynamic rasters.
3. **"Did you tune your flood map to match the UNOSAT reference?"**
   *Answer:* Zero tuning against UNOSAT. Our peak water level comes strictly from the pre-flood Sentinel-1 river elevation (`0.00 m`) plus the Kherson hydrological gauge rise (`+5.37 m`). UNOSAT's 7 June ICEYE map is touched only in Step 9 at the very end to compute an honest out-of-sample IoU (`0.736` city bank, `0.893` both banks).
