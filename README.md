# AEGIS-EU

> **12th CASSINI Hackathon** (*EU Space for Peace and Resilience*) — **Challenge #2: Space-enabled crisis response and civil resilience** (Turin, Italy, 27–29 November 2026). *"AEGIS-EU" is a working name.*

An operator console for civil protection agencies and humanitarian NGOs that connects satellite flood detection, vulnerable-resident check-ins, and damage-aware responder routing on a single historical disaster: the **Kakhovka dam breach → Kherson, Ukraine (6 June 2023)** (`bbox = [32.55, 46.58, 32.70, 46.68]`).

## Three Questions Answered

1. **What happened, and where?** Precomputed Copernicus Sentinel-1 radar change detection (`VV < -18 dB`) combined with the Copernicus GLO-30 Digital Elevation Model (DEM) maps flooded areas by evidence type (`radar`, `terrain`, `both`), identifies flooded road segments, and estimates time-to-impact ($T_{\text{impact}}$) per cell.
2. **Who needs help first?** After a simulated one-way Galileo EWSS area warning and multi-channel replies (`cell_sms`, `kineis`, `warden`), an explainable rule-based **priority score** ranks registered vulnerable residents in the zone—highlighting silent residents and anyone with a **survivability gap** ($T_{\text{evacuate}} > T_{\text{impact}}$).
3. **How do we reach them?** Compares the standard shortest route (red, crossing flooded roads) against a safe detour (green, avoiding roads flooded at `scenario_now` and continuing to an open medical/shelter facility) for the nearest responder unit with an `AUTHENTICATED` Galileo OSNMA status.

## Tech Stack

- **Backend:** Python `3.14` (`uv`), FastAPI, Uvicorn, Pydantic, NumPy, Rasterio, GeoPandas, Shapely, OSMnx, NetworkX, openEO. Runs on `http://localhost:8000`.
- **Frontend:** Node `v25+`, React 19, Vite 8, TypeScript, Tailwind CSS v4, MapLibre GL JS (`react-map-gl`), `lucide-react`. Runs on `http://localhost:5173` and proxies `/api` and `/static` to `http://127.0.0.1:8000`.

## Setup

1. **Environment variables** (used only by offline satellite scripts, never by the running web app):
   ```bash
   cp .env.example .env
   ```
   Fill in `client_id` and `client_secret` from the Copernicus Data Space Ecosystem (CDSE) Sentinel Hub dashboard.

2. **Install dependencies:**
   ```bash
   uv sync
   cd frontend && npm install
   ```

## Run Commands

- **Backend API (`http://localhost:8000`, `GET /api/health`):**
  ```bash
  uv run uvicorn app.main:app --reload --app-dir backend --port 8000
  ```
- **Frontend dev server (`http://localhost:5173`):**
  ```bash
  cd frontend && npm run dev
  ```
- **Backend tests:**
  ```bash
  uv run pytest backend/tests
  ```
- **Frontend typecheck, production build & lint:**
  ```bash
  cd frontend && npm run build && npm run lint
  ```
- **Offline seed pipeline (Phase 1 — generates `backend/data/kherson/`):**
  ```bash
  uv run python backend/scripts/seed_kherson.py
  ```
- **Sentinel-1 flood signal check (pre-Phase-1 verification script):**
  ```bash
  uv run python backend/scripts/verify_kherson_flood.py . backend/data/raw/kherson_check
  ```

## Scope & Simulation Honesty

- **Offline satellite processing:** All Copernicus Sentinel-1 and DEM rasters are processed offline into `backend/data/kherson/`. The running console makes **no** live CDSE calls.
- **Synthetic people & responders:** All registered people and responder units are synthetic (`"synthetic": true` in data and badged `SYNTHETIC DATA` in the UI) and placed on the right (city) bank of Kherson.
- **Accurate Galileo representation (simulated):**
  - **EWSS** broadcasts warnings **one-way**; citizen replies arrive via `cell_sms`, `kineis`, or `warden`.
  - **OSNMA** is a navigation-message authentication trust signal on responder/convoy receivers (never described as "spoof-proof").
  - **HAS** (~20 cm accuracy) applies to equipped responder vehicles only; citizen positions carry a 3–10 m GNSS accuracy radius.
- **Explainable triage:** Priority scores use transparent rule weights and per-factor contributions—never presented as an "AI prediction", and no metrics are hard-coded.

## Scenario & Data Sources

- **Copernicus Data Space Ecosystem (CDSE):** Sentinel-1 IW GRD (`SIGMA0_ELLIPSOID`, pinned ascending scenes `2023-05-28T15:36:57Z` and `2023-06-09T15:36:57Z`) and Copernicus DEM GLO-30 via Sentinel Hub Process API (`https://sh.dataspace.copernicus.eu/api/v1/process`).
- **Validation reference:** UNOSAT Kherson Oblast flood extent, activation `FL20230606UKR` (10 June 2023, `https://unosat.org/products`).
- **Breach timing (~02:54 EEST, 6 June 2023):** NORSAR seismic detection (`https://www.norsar.no/`).
- **Kherson flood peak & gauge timing:** UN OCHA Ukraine *Kakhovka Dam — Flash Update #6* (14 June 2023, ~5.6 m peak on 8 June, `https://www.unocha.org/`) and ResearchGate publication `373313347` (`https://www.researchgate.net/publication/373313347`, also cited by Truth Hounds, for the 6 June 04:00 EEST 0.31 m → 8 June 03:00 EEST 5.68 m gauge window).
- **Road network & facilities:** OpenStreetMap contributors via Overpass API / OSMnx (`https://www.openstreetmap.org/copyright`).

## Documentation

- [Project Description](docs/0_project_description.md)
- [MVP Specification](docs/1_mvp_specification.md)
- [Phase 0 Explainer — Scaffolding](docs/2_phase0_scaffolding.md)
