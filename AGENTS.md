# AGENTS.md

## Non-negotiables
These rules override everything else in this file when in conflict:

- **No flattery, no filler.** Skip openers like "Great question", "You're absolutely right", "Excellent idea", "I'd be happy to". Start with the answer or the action.
- **Disagree when you disagree.** If the user's premise is wrong, say so before doing the work. Agreeing with false premises to be polite is the single worst failure mode in coding agents.
- **Never fabricate.** Not file paths, not commit hashes, not API names, not test results, not library functions, not satellite or Galileo capabilities. If you don't know, read the file, run the command, or say "I don't know, let me check."
- **Stop when confused.** If the task has two plausible interpretations, ask. Do not pick silently and proceed.
- **Touch only what you must.** Every changed line must trace directly to the user's request. No drive-by refactors, reformatting, or "while I was in there" cleanups.
- **Respect the clock.** This is a 48-hour hackathon. Prefer the simplest thing that works for the demo. Never start a SHOULD or STRETCH item while a MUST item is broken (tiers are in `docs/1_mvp_specification.md` §3).

## Before writing code
Goal: understand the problem and the codebase before producing a diff.

- State your plan in one or two sentences before editing. For anything non-trivial, produce a numbered list of steps with a verification check for each.
- Read the files you will touch. Read the files that call the files you will touch. Claude Code: use subagents for exploration so the main context stays clean.
- For anything about scope, data formats, endpoints or scoring logic, `docs/1_mvp_specification.md` is the source of truth. If code and spec disagree, flag it rather than silently picking one.

## After making changes
- Suggest a git commit message every time you make changes to the codebase.
- Update `README.md` with the latest commands to run the project and its features every time a change introduces a new runnable feature.
- Update `PROGRESS.md` whenever tasks or milestones are completed (check off items, update Current Phase / Next Up, and append to the Changelog).
- After a change to the backend or frontend, run the app (or the relevant test) and confirm the 4-step demo flow still works before reporting success.
- **When a phase in `PROGRESS.md` is completed, write a phase explainer** in `docs/` named `<next number>_phase<N>_<short_name>.md` (e.g. `docs/2_phase1_seed_pipeline.md`), and link it from that phase's Changelog entry. The reader is the user, who must understand the phase well enough to **explain it confidently during the pitch and judge Q&A**. Use simple, clear wording; explain every technical term the first time it appears; prefer short paragraphs, plain-language analogies and one small diagram over jargon. Use these sections:
  1. **What this phase was:** its purpose in one or two sentences, and where it fits in the demo flow (which of the three questions it answers).
  2. **How it works:** a step-by-step, plain-language walk-through of what happens to the data (inputs → steps → outputs), with real numbers from our run where available.
  3. **How it was implemented:** the files created or changed and what each does, key design decisions and why, the commands to run it, and how it was verified (tests, checks, screenshots).
  4. **Honest limits:** what is simulated, assumed or approximate (e.g. synthetic people, simulated Galileo, DEM includes buildings), stated the way we'd say it to a judge.
  5. **How to explain it in the pitch:** a 2–3 sentence script, plus 2–3 likely judge questions with short answers.

---

## Project Overview
**LIFELINE EU** (team ARIADNE): a 48-hour prototype for the **12th CASSINI Hackathon** (*EU Space for Peace and Resilience*), **Challenge #2: Space-enabled crisis response and civil resilience**. Turin, Italy, 27–29 November 2026. Full description: `docs/0_project_description.md`.

An operator console for civil protection agencies and NGOs that answers three questions on a real disaster (Kakhovka dam breach → Kherson, 6 June 2023):

| Stage | Output | Done when |
| :--- | :--- | :--- |
| **1 — What happened, where?** | Hazard area (radar- vs. terrain-evidence), blocked roads, time-to-impact per cell | Precomputed files in `backend/data/kherson/`; overlay lines up with the basemap |
| **2 — Who needs help first?** | Ranked rescue queue with per-factor reasons and survivability gap ($T_{\text{evac}} > T_{\text{impact}}$) | Hero `P-001` (Olena Koval) ranks #1 for the right reasons |
| **3 — How do we reach them?** | Red "normal GPS" route vs. green safe route for the nearest trusted responder | Red crosses a blocked road; green crosses none and ends at a facility |

## Hackathon Deadlines (CET)
- **Fri 27 Nov 18:00:** kick-off (confirm judging criteria, whether pre-weekend code is allowed, Kinéis sandbox).
- **Sat 28 Nov ~22:00:** checkpoint. MUST tier done? If not, no new features.
- **Sun 29 Nov 12:00:** code freeze. Only demo-breaking bug fixes after this.
- **Sun 29 Nov 14:00:** TAIKAI project published (hard deadline **15:00**, `Italy` tag, `Challenge #2`). Pitch at 15:05.

## Project Constraints (from the spec — do not break)
- **One sector only:** Kherson, bbox `[32.55, 46.58, 32.70, 46.68]`. No sector switcher, no Turin.
- **Precompute satellite processing offline** with `backend/scripts/seed_kherson.py`. The running app makes **no** Copernicus/CDSE calls.
- **No hard-coded metrics.** Every UI number comes from `metrics.json` or backend computation; hide missing values, never invent them (no "94% confidence").
- **People and responders are synthetic:** `"synthetic": true` in data and a visible "SYNTHETIC DATA" badge in the UI. People sit on the right (city) bank only.
- **Galileo is simulated and must be described accurately** in code comments, labels and copy:
  - EWSS *broadcasts* the warning (one-way). Never "EWSS check-in/ack". Replies come via `cell_sms`, `kineis` or `warden`.
  - OSNMA status belongs to responder/convoy receivers and is a trust signal. Never "spoof-proof".
  - Citizens' positions have a 3–10 m accuracy radius. HAS (~20 cm) is for equipped responder vehicles only.
- **Explainable triage:** a rule-based "priority score" with a per-factor breakdown. Never call it an "AI prediction".
- **AI agent layer (`backend/app/agents/`, STRETCH):** agents **orchestrate and explain** while deterministic tools compute every verdict, credibility score, priority score, ETA, and route. Two human approval gates sit between verification, planning, and dispatch. Use `"corroborated / unconfirmed / contradicted / out of scope"`, `"AI-assisted recommendation"`, `"simulated alert"`, and `"rule-based credibility score"`; never write `"fake"`, `"verified true"`, `"AI prediction"`, `"autonomous"`, or `"real-time satellite"` in user-facing copy.
- **Verified data facts** (27 Nov 2026): Sentinel-1 VV < −18 dB with the pinned pair (`2023-05-28T15:36:57Z` / `2023-06-09T15:36:57Z`) gives **18.28 km²** of raw new water in the bbox (**6.65 km²** cleaned) and **2.39 km²** raw on the city bank (**0.32 km²** cleaned): radar is nearly blind in the city (post-crest, urban double-bounce). `normal_level_m = 0.00 m`, `peak_level_m = 5.37 m` (DEM river surface + 5.37 m gauge rise, not radar-calibrated; `radar_recall_city_bank = 1.000`), giving **65.94 km²** combined hazard (**14.39 km²** on the city bank). The older "~21.5 / ~11 km²" figures are superseded. Validation reference: UNOSAT `FL20230606UKR` layer `ICEYE_20230607_FloodExtent_KhersonskaOblast_UKR` (7 June 2023, **60.40 km²** in the bbox, **11.52 km²** on the city bank; `reference_iou = 0.893` overall, `0.736` city bank; spec §4). Timing (spec §4): breach ~02:54 EEST (NORSAR); Kherson rise start 6 June 04:00 → crest 8 June 03:00 EEST (47 h); hourly search selects `scenario_now = 2023-06-06T18:00:00+03:00`. The 8 June crest is confirmed by several sources; the exact hours come from one paper we have not read directly yet. Cite sources in `sector.json` `sources` and the README.
- **Time and blocking model:** every `T_impact` is in minutes after `scenario_now` (a labelled demo time). Blocked roads = edges already flooded at `scenario_now`; hazard edges that flood later stay routable. Known limitations are listed in spec §15. Don't overclaim beyond them.

## Environment & Repository Layout
- **Python / dependency manager:** `uv` with Python `3.14` (`pyproject.toml`, `.python-version`, `.venv/`). Use `uv add <pkg>` and `uv run <cmd>`. Versions previously verified together: `osmnx 2.2.0`, `geopandas 1.2.0`, `rasterio 1.5.2`, `openeo 0.54.0`, `langchain 1.5.2`, `langgraph 1.2.24`, `langchain-anthropic 1.7.13`, plus `fastapi`, `uvicorn`, `numpy`, `shapely`, `networkx`, `requests`, `python-dotenv`.
- **Frontend:** Node `v25.8.1`, npm `11.11.0`; React + Vite + TypeScript + Tailwind + MapLibre GL (`react-map-gl`). Vite proxies `/api` and `/static` to `localhost:8000`.
- **Secrets:** CDSE credentials in `.env` as `client_id` / `client_secret` (used only by the seed script) and optional `ANTHROPIC_API_KEY` (used only by `backend/app/agents/llm.py`; falls back to deterministic `rules` mode when absent or when `AEGIS_AGENTS_MODE=rules`). Never print, log or commit them; keep `.env.example` up to date.
- **Run commands** (keep `README.md` in sync):
  - Seed data: `uv run python backend/scripts/seed_kherson.py`
  - Seed simulated alerts: `uv run python backend/scripts/seed_alerts.py`
  - Backend: `uv run uvicorn app.main:app --reload --app-dir backend --port 8000`
  - Frontend: `cd frontend && npm run dev`
  - Tests: `uv run pytest backend/tests`
- **Directories:**
  - `docs/` — Project description and MVP spec (source of truth for scope and contracts), plus one phase explainer per completed phase (`2_phase…`, `3_phase…`, …).
  - `backend/app/` — FastAPI app: `main.py`, `data.py`, `schemas.py`, `routes.py`, `triage.py`, `router.py`, and `agents/` (`schemas.py`, `llm.py`, `tools.py`, `rules.py`, `verification.py`, `specialists.py`, `supervisor.py`, `api.py`).
  - `backend/scripts/` — `seed_kherson.py` (offline pipeline), `seed_alerts.py` (simulated multi-source alerts), and verification scripts.
  - `backend/data/kherson/` — Precomputed demo files (commit them if each file is < ~50 MB, so the demo runs without re-seeding); raw downloads go in `backend/data/raw/` (git-ignored).
  - `backend/tests/` — Small pytest checks for seed data, triage, routing, citizen status, and offline agent tools/workflows.
  - `frontend/src/` — `App.tsx`, `api.ts`, `types.ts`, `format.ts`, `components/` (`HeaderBar`, `KpiStrip`, `TacticalMap`, `MapLegend`, `TriageQueue`, `DispatchPanel`, `MobileDrawer`, `AlertInbox`, `PlanReview`, `AgentActivityLog`, `AgentsPanel`, `AgentWorking`).
