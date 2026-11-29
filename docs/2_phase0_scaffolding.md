# Phase 0 Explainer: Repository & App Scaffolding

## 1. What this phase was

Phase 0 built the working skeleton of **LIFELINE EU**: a Python backend server, a React web console, and the local bridge connecting them. Rather than answering one of the three crisis questions by itself, it sets up the stage that hosts all three (*What happened, where? → Who needs help first? → How do we reach them?*) so Phases 1–3 can plug satellite maps, triage scores, and rescue routes straight in without plumbing delays.

## 2. How it works

Think of the app like an emergency operations room with two halves: a **map wall** the operator clicks (the frontend in the browser) and a **planning desk** in the back room that crunches flood maps, priority scores, and road detours (the backend in Python). Phase 0 wires the intercom between the two rooms and tests that the line is clear.

```mermaid
flowchart LR
    Browser["Operator Browser (React + Vite :5173)"] -->|"/api/health (proxied)"| Proxy["Vite Dev Proxy"]
    Browser -->|"/static/kherson/* (proxied)"| Proxy
    Proxy -->|"HTTP to 127.0.0.1:8000"| API["FastAPI Backend (Uvicorn :8000)"]
    API -->|"JSON {'status': 'ok'}"| Browser
    API -->|"Static files"| Data["backend/data/kherson/"]
```

Step-by-step walk-through when an operator opens the console right now:

1. **Input (page load):** The operator opens `http://localhost:5173/`. **Vite** (a fast frontend development server and bundler) compiles the **TypeScript** (JavaScript with strict data types) and **React** UI code and sends the page to the browser.
2. **Health request:** As soon as the page mounts, React sends a `GET /api/health` HTTP request to ask whether the Python backend is alive.
3. **Reverse proxy hop:** Vite's **reverse proxy** (a forwarding rule that passes matching URLs from port `5173` to another local server so the browser sees a single origin and never hits cross-origin security errors) forwards `/api/*` and `/static/*` requests to `http://127.0.0.1:8000`.
4. **Backend response:** **Uvicorn** (the Python web server) hands the request to **FastAPI** (our Python API framework), which returns `{"status": "ok"}` with HTTP status `200`.
5. **Output on screen:** The console header renders the locked event title (*Kakhovka Dam Breach → Kherson, 6 Jun 2023*), the `SYNTHETIC DATA` badge, and `API: OK`.

Real numbers from our Phase 0 setup and verification run:
- **Python environment:** CPython `3.14.3` managed by **uv** (`0.12.5`, a fast Python package and virtual-environment manager), locking `67` runtime packages (including `osmnx 2.2.0`, `geopandas 1.2.0`, `rasterio 1.5.2`, `openeo 0.54.0`, `fastapi 0.165.0`) plus `6` test packages.
- **Frontend bundle:** Node `v25.8.1` / npm `11.11.0`, `103` audited npm packages (`0` vulnerabilities), production build compiled by Vite `8.4.0` in `141 ms`, linter (`oxlint`) checked in `12 ms` with `0` warnings/errors.
- **Automated backend tests:** `pytest` passed in `0.49 s`.

## 3. How it was implemented

### Files created or updated

- [`pyproject.toml`](../pyproject.toml) & [`.python-version`](../.python-version) & [`uv.lock`](../uv.lock): Pin Python `3.14`, declare all geospatial and API dependencies, and configure `pytest` to resolve imports from `backend/`.
- [`.gitignore`](../.gitignore): Protects `.env` secrets, `.venv/`, `node_modules/`, `dist/`, `frontend/dist/`, and raw satellite downloads in `backend/data/raw/`, while allowing precomputed demo files in `backend/data/kherson/` to be committed.
- [`backend/app/main.py`](../backend/app/main.py): Creates the FastAPI application, mounts only `backend/data/kherson/` at `/static/kherson` (precomputed Sentinel-1 PNG overlays in Phase 3; raw downloads in `backend/data/raw/` are never served), and exposes `GET /api/health`.
- [`backend/data/kherson/.gitkeep`](../backend/data/kherson/.gitkeep): Ensures the precomputed Kherson data directory exists on a fresh clone so FastAPI's static-file mount starts cleanly before seeding.
- [`backend/tests/test_health.py`](../backend/tests/test_health.py): Automated `pytest` check verifying `GET /api/health` returns `200 {"status": "ok"}` and `/static/kherson/` is mounted.
- [`frontend/package.json`](../frontend/package.json) & [`frontend/vite.config.ts`](../frontend/vite.config.ts): Configures React 19, TypeScript, **Tailwind CSS** (utility-class styling), **MapLibre GL** (`maplibre-gl` + `react-map-gl` for interactive vector/raster maps), `lucide-react` icons, and the `/api` + `/static` proxy to `http://127.0.0.1:8000`.
- [`frontend/index.html`](../frontend/index.html), [`frontend/src/index.css`](../frontend/src/index.css), [`frontend/src/App.tsx`](../frontend/src/App.tsx): Dark-theme operator console shell displaying the Kherson event header, `SYNTHETIC DATA` badge, and live `/api/health` status without any hard-coded fake metrics.
- [`README.md`](../README.md): Setup instructions, exact run commands, honesty constraints, and scenario data sources.

### Key design decisions

- **Proxying to `127.0.0.1:8000` instead of `localhost:8000`:** On macOS with modern Node.js (`v25`), `localhost` can resolve to IPv6 (`::1`) while Uvicorn binds IPv4 (`127.0.0.1`) by default. Targeting `127.0.0.1:8000` explicitly prevents intermittent `ECONNREFUSED` proxy errors during the live demo.
- **No database by design:** The FastAPI server holds state in memory and reads precomputed files from `backend/data/kherson/`. For a 3-minute live demo, removing database setup and migrations eliminates an entire class of failure modes and lets `POST /api/reset` restore a clean slate instantaneously.
- **Installing the full geo stack up front:** Installing `rasterio`, `geopandas`, `shapely`, and `osmnx` in Phase 0 proves binary C-extension compatibility on Python `3.14` on Apple Silicon before Phase 1 relies on them.

### Commands to run and how it was verified

```bash
# Run automated backend checks
uv run pytest backend/tests

# Start backend (terminal 1)
uv run uvicorn app.main:app --reload --app-dir backend --port 8000

# Start frontend (terminal 2)
cd frontend && npm run dev

# Build & lint frontend
cd frontend && npm run build && npm run lint
```

Verified via `uv run pytest backend/tests` (passed), `npm --prefix frontend run build && npm --prefix frontend run lint` (`0` errors/warnings), and live server checks confirming Uvicorn returns `{"status":"ok"}` on `:8000/api/health` and Vite serves the console HTML on `:5173`.

## 4. Honest limits

- **Scaffolding only — no crisis data loaded yet:** Right now the console only verifies connectivity (`GET /api/health`) and mounts `/static`; the Sentinel-1 flood masks, road graph, triage logic, and routing arrive in Phases 1–3.
- **In-memory state, single-operator prototype:** Demo state is stored in Python memory rather than a persistent multi-user database; in production for an agency like *Protezione Civile*, state would sit in an EU-hosted PostgreSQL/PostGIS database with role-based access control and audit logs.
- **Offline satellite data at runtime:** CDSE credentials in `.env` are used solely by the offline seed script (`seed_kherson.py`), never by the web server during the demo.

## 5. How to explain it in the pitch

**Pitch script (2–3 sentences):**
> "LIFELINE EU runs as a lightweight web console backed by a Python geospatial engine that processes Copernicus Sentinel-1 radar, the Copernicus elevation model and OpenStreetMap roads. For this prototype, the satellite processing runs ahead of time and writes GeoJSON, GeoTIFF and PNG files, so the live demo never waits on a cloud API. In a real deployment, the same pipeline would run as soon as each new satellite pass arrives."

**Likely judge questions:**

1. **"Does your live console call Copernicus Sentinel Hub every time the operator clicks Scan?"**
   *Answer:* No. Satellite acquisition and DEM flood modelling run in an ingestion pipeline ahead of time (in our prototype, `seed_kherson.py`), writing static GeoTIFFs and GeoJSON to disk. That keeps the operator console fast, deterministic, and usable even on degraded networks.
2. **"Why didn't you use a spatial database like PostGIS?"**
   *Answer:* For a single-sector 48-hour prototype (~11.5 × 11 km around Kherson), holding the road graph and GeoJSON layers in memory means no infrastructure overhead and instant demo resets, with a routing target under 200 ms (measured by a Phase 2 test). PostGIS is the natural step for multi-region production deployment.
3. **"Could an existing civil protection agency plug this into software they already run?"**
   *Answer:* That's the design intent. The frontend talks to the Python engine only through JSON and GeoJSON REST endpoints (`/api/scan`, `/api/checkin`, `/api/dispatch`), so the triage and routing engine could sit behind an existing command-and-control dashboard. Taking in check-ins from tools like Everbridge or Garmin inReach as another reply channel is on the roadmap; it isn't built yet.
