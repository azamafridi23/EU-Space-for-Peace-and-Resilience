# Phase 4b Implementation Guide: AI Agent Layer (Alert Verification → Supervisor → Flood Response)

> **Audience:** an AI coding agent implementing Phase 4b in this repository. Your changes will be reviewed against this guide, `docs/1_mvp_specification.md` (the spec), `AGENTS.md` and `PROGRESS.md`. Work on branch **`phase4`**, on top of the Phase 4a changes (citizen phone card). **The manual 4-step demo must keep working exactly as before.**

## 0. Before you start

1. Read:
   - `AGENTS.md`;
   - the spec (all of it, especially §2 hard rules, §6, §9, §10, §15);
   - `PROGRESS.md` (Decisions (28 Nov) and Phase 4b sections);
   - `docs/6_phase4a_citizen_phone_card.md`.
2. Read the code you will build on:
   - **backend:** `backend/app/data.py` (`SectorData`), `triage.py` (`run_triage`), `router.py` (`plan_dispatch`), `routes.py` (`DemoState`), `schemas.py`;
   - **seed:** `backend/scripts/seed_kherson.py` (steps 1–4 and the output writers);
   - **frontend:** `frontend/src/App.tsx`, `api.ts`, `types.ts`, `components/TriageQueue.tsx`, `TacticalMap.tsx`.
3. The **non-negotiables in `AGENTS.md` apply**: never fabricate APIs, Galileo/Copernicus capabilities or test results; touch only what this guide asks for; stop and report when something is ambiguous.
4. **Library APIs change fast.** Before using any LangGraph or LangChain function, check it exists in the **installed** version (`uv run python -c "import langgraph, langchain_anthropic; ..."`, `help(...)`). Don't rely on memory. If an API named here doesn't exist, use the documented equivalent in the installed version and record the deviation in your report.
5. Don't commit. The user commits after review.

## 1. Goal

Add an **"AI Agents" mode** that shows the platform vision on our real flood data:

1. Several **simulated alerts** arrive at once.
2. An **Alert Verification Agent** checks each alert against Copernicus satellite evidence, the elevation flood model, the UN reference map, other reports and the registry. It gives each one a verdict and a **rule-based credibility score**.
3. The **operator** sees all alerts, sorted, and approves real incidents (human gate 1).
4. A **Supervisor Agent** (LangChain `create_agent`) routes approved incidents to **specialist sub-agents exposed to it as tools** (today: the **Flood Response Agent**; later: fire and others via a registry). Code then allocates responders without conflicts. The Flood Response Agent proposes actions using our existing triage and routing tools.
5. The **operator** reviews the plan and accepts, modifies or rejects each step (human gate 2). Accepted steps run through our existing dispatch, and red/green routes appear on the map.

**The core principle:** agents **orchestrate and explain**. Every verdict, score, ETA and route is computed by deterministic code (our tools); the LLM chooses tool calls and writes explanations. Every agent has a **rule-based fallback**, so the demo works with no API key or no internet.

## 2. Fixed decisions

| Topic | Decision |
| :--- | :--- |
| Framework | **LangChain `create_agent` (the "subagents as tools" supervisor pattern), on LangGraph**, with **`langchain-anthropic`** (`ChatAnthropic`) for the model. Add with `uv add langchain langgraph langchain-anthropic`. Checked on Python 3.14 with our Pydantic: `langchain 1.5.2`, `langgraph 1.2.24`, `langchain-anthropic 1.7.13`, `langchain-core 1.8.5`. **Do NOT use `langgraph-supervisor`:** its repository was archived on 20 Sep 2026, and its maintainers now recommend "the supervisor pattern directly via tools" (LangChain migration guide: `create_supervisor` → `create_agent` with sub-agents wrapped as `@tool` functions). No other new packages |
| Hosting | Self-hosted: the agent loop runs inside our FastAPI backend. Anthropic's hosted Managed Agents was considered and not chosen, because our tools are in-process Python functions and the demo must stay fast and offline-capable |
| Model | `claude-opus-5-5`, configurable via env `AEGIS_LLM_MODEL` (default `claude-opus-5-5`). Build it in **one factory** (`agents/llm.py`) as `ChatAnthropic(model=..., max_tokens=..., output_config={"effort": ...}, default_request_timeout=45, max_retries=1)`. `output_config` is a real `ChatAnthropic` field in 1.7.13, and there's no separate `effort` field. Effort: `low` for the verification and flood agents, `medium` for the supervisor (env `AEGIS_LLM_EFFORT_*`). **Model constraints to respect:** don't set `temperature`/`top_p`/`top_k` (rejected by this model; leave them unset); don't set `thinking` (it can't be disabled; omitting it runs adaptive thinking); **forced `tool_choice` (`any` / a named tool) is rejected**, which matters for structured output (next row) |
| Structured output | `create_agent(..., response_format=ProviderStrategy(Schema))`, which uses Anthropic's **native** structured outputs; read the result from `result["structured_response"]`. Import from `langchain.agents.structured_output` (it provides `ProviderStrategy`, `ToolStrategy`, `AutoStrategy`). **Don't use `ToolStrategy`, `AutoStrategy`, or `ChatAnthropic.with_structured_output()` with its default `method="function_calling"`:** check whether they force `tool_choice`, which Opus 5.5 rejects with HTTP 400. If you need `with_structured_output` outside an agent, pass `method="json_schema"`. If `ProviderStrategy` is rejected together with tools at runtime, fall back to: no `response_format`, instruct "reply with only JSON matching this schema", then `Schema.model_validate_json(...)` with one re-ask, then the rules fallback. Record which path works in your report |
| Refusals and errors | Wrap every agent `invoke`/`ainvoke` in a try/except: any API error, timeout, refusal (`stop_reason == "refusal"` in the last AI message's `response_metadata`), or schema-validation failure → that node's **rule-based fallback**, with a `trace` event `fallback`. Optional: `ChatAnthropic` has a `betas` field. If passing `betas=["server-side-fallback-2026-07-01"]` plus `fallbacks="default"` (via `model_kwargs` or the documented extra-body mechanism) works in the installed version, enable it. If it doesn't, skip it and note that in the report |
| Credentials | `ANTHROPIC_API_KEY` from `.env` (`python-dotenv`). Add `ANTHROPIC_API_KEY=` to `.env.example`. **Never print, log or commit it.** No key → agents run in `rules` mode automatically |
| Modes | Env `AEGIS_AGENTS_MODE` = `llm` (default when a key exists) or `rules`. Every response carries `engine: "llm" | "rules"`, and the UI shows a badge ("AI: Claude Opus 5.5" / "AI offline: rule-based fallback") |
| Human gates | Implemented as **our own API endpoints** (approve incidents; accept/modify/reject plan steps; execute), so they behave identically in `llm` and `rules` mode and survive page reloads. LangChain's `HumanInTheLoopMiddleware` (`interrupt_on={tool: True}`, needs a checkpointer and `Command(resume=...)`) exists but is **not used**: it pauses inside one agent run, while our gates sit between runs and must also work with no LLM. Mention it in the explainer as the production option for in-run approvals |
| Live data | The running app still makes **no** Copernicus/CDSE calls (spec §2). Tools read precomputed files. Each tool has a `source` field and a docstring describing its **live-mode equivalent** (§4), which is the generalization story; don't implement live mode |
| Wording | "corroborated / unconfirmed / contradicted", "AI-assisted recommendation", "simulated alert", "rule-based credibility score". **Never:** "fake", "verified true", "AI prediction", "autonomous", "real-time satellite", "spoof-proof", "EWSS check-in" |

## 3. New precomputed data (offline, seed side)

### 3.1 Seed addition: `backend/scripts/seed_kherson.py` new Step 11 (evidence rasters)

Write two new files to `backend/data/kherson/`, both on the fixed S1 grid, DEFLATE-compressed:
- **`s1_vv_db.tif`:** 2 bands, `int16` = round(dB × 100), nodata `-32768`; band 1 = before (28 May), band 2 = after (9 June). The source is the cached raw S1 GeoTIFFs; no new downloads.
- **`urban_mask.tif`:** `uint8`, 1 where a pixel is within 10 m of an OSM building (the same rasterisation idea as the seed's open-pixel mask), else 0. This is where radar is **blind** (double-bounce).

**Constraints:**
- every existing output stays **byte-identical**: check with `shasum` before and after;
- warm-cache run, no network;
- each new file < 50 MB.

Add both files to `test_seed_data.py`'s required list, with shape and dtype checks.

### 3.2 Simulated alerts: `backend/scripts/seed_alerts.py` → `backend/data/kherson/alerts.json`

A small deterministic script that **reads the existing Kherson outputs** and picks alert locations by rule, not by hand-typed coordinates. Required alerts (record which rule placed each):

| Id | Source | Hazard | Location rule | Expected verdict |
| :--- | :--- | :--- | :--- | :--- |
| `A-01` | `official` (regional authority) | flood | Near the river on the city bank, inside the hazard | CORROBORATED |
| `A-02` | `citizen_app` | flood | A residential building in Ostriv/Korabel with `t_impact == 0` (flooded now), inside `terrain` evidence | CORROBORATED |
| `A-03` | `social_media` | flood | Within 150 m of `A-02` (a duplicate report) | CORROBORATED, merged into `A-02`'s group |
| `A-04` | `citizen_app` | flood | A built-up point (`urban_mask` = 1) on the city bank, **outside** the hazard and within 300 m of it | UNCONFIRMED (radar blind spot, no model support) |
| `A-05` | `social_media` | flood | An **open** (`urban_mask` = 0) point outside the hazard, where `e > peak_level_m` and the after-radar is dry (VV ≥ −18 dB) | CONTRADICTED |
| `A-06` | `citizen_app` | fire | Any city-bank point | OUT_OF_SCOPE (no fire specialist) |

**Alert schema:**

```json
{"alert_id": "A-02", "source_type": "citizen_app", "hazard_type": "flood",
 "text": "Water is coming into the houses on our street, my neighbour uses a wheelchair",
 "lat": 46.61, "lon": 32.57, "radius_m": 150,
 "received_min_before_now": 12, "synthetic": true, "placement_rule": "..."}
```

- `source_type` ∈ `official | sensor | citizen_app | social_media`;
- `hazard_type` ∈ `flood | fire`;
- texts are short, plausible and clearly simulated; no real names;
- `alerts.json` is committed.

**Verify:** a test asserts that each alert's rule-computed verdict equals its expected verdict (§5.1).

## 4. Tool layer: `backend/app/agents/tools.py`

Pure Python functions over `SectorData` plus the new rasters, with **no LLM**. Each returns a Pydantic model including `source: str` and `notes: list[str]`. Wrap each for LangChain with the `@tool` decorator (check its import path in the installed `langchain-core`) and a docstring that states:
- what it returns;
- **"Live mode: …"** (one sentence on the real-time backend).

Load the two new rasters and `alerts.json` in `data.py` at startup, with the same fail-fast validation.

**Verification tools:**

| Tool | Returns (demo) | Live-mode docstring line |
| :--- | :--- | :--- |
| `satellite_before_after(lat, lon, radius_m)` | **Median before and after VV (dB) in the radius**, `new_water_share` (share of pixels with after < −18 dB and before ≥ −18 dB), `radar_blind_share` (urban mask), `image_before`, `image_after`, `hours_after_scenario_time` (after-image time minus `scenario_now`; **positive in this replay**) | Live: query the latest Sentinel-1 pass over the point via the Sentinel Hub Catalog/Process API, or the CEMS Global Flood Monitoring layer |
| `terrain_flood_check(lat, lon)` | In-hazard flag, evidence class, `t_impact_min` (from `t_impact.tif`), `flooded_now`, elevation and spill level vs. `peak_level_m` | Live: the same Copernicus DEM with the live river-gauge level |
| `reference_map_check(lat, lon, radius_m)` | Overlap share with `reference_flood.geojson` (UNOSAT ICEYE, 7 June) | Live: CEMS Rapid Mapping products when an activation exists |
| `related_reports(alert_id)` | Other alerts within 300 m with the same hazard type (duplicates / corroboration), plus their source types | Live: the incoming alert stream |
| `people_at_risk(lat, lon, radius_m)` | Count of registered people in the radius, how many are vulnerable (any tag), and how many are in zone | Live: the agency's registry |

**Response tools** (wrap existing functions; **don't duplicate logic**):

| Tool | Wraps | Returns |
| :--- | :--- | :--- |
| `situation_summary()` | `metrics.json` + current counts | Flooded area, blocked roads, people in zone, unreachable high-priority |
| `priority_queue(lat, lon, radius_m, limit)` | `run_triage` + current Phase 4a overrides | Ranked queue items inside the area, with reasons |
| `plan_route(person_id, unit_id)` | `plan_dispatch` (§6.2 adds an optional `unit_id`) | Red/green summary: lengths, `blocked_crossed`, ETA, facility; no geometry, to keep LLM context small |
| `responder_pool()` | Current responders | Status and OSNMA trust per unit |
| `nearest_boat(person_id)` | `_nearest_authenticated_boat` | A boat suggestion for cut-off people |

**Verify:** unit tests for every tool on known points: A-02 is flooded now; A-05 is above the peak level and dry on radar; P-001's `priority_queue` rank is 1.

## 5. Agents and graphs: `backend/app/agents/`

Suggested files:
- `llm.py`: the model factory and `llm`/`rules` mode;
- `verification.py`;
- `specialists.py`: the specialist registry + Flood Response Agent;
- `supervisor.py`;
- `rules.py`: all deterministic scoring, allocation and fallbacks;
- `schemas.py`: Pydantic models for structured outputs and state.

**Building blocks (verified in `langchain 1.5.2`):**
- `from langchain.agents import create_agent`: `create_agent(model, tools=None, *, system_prompt=None, middleware=(), response_format=None, state_schema=None, context_schema=None, checkpointer=None, store=None, name=None, ...)` returns a compiled graph. Call it with `.invoke(...)`/`.ainvoke(...)` and `{"messages": [{"role": "user", "content": ...}]}`.
- `from langchain.tools import tool, ToolRuntime`: a tool can take `runtime: ToolRuntime` (fields: `state`, `context`, `config`, `tool_call_id`, `stream_writer`, ...) to read the run context without the model seeing it.
- `from langchain.agents.structured_output import ProviderStrategy`.
- Re-check each signature with `inspect.signature` before use. If anything differs, follow the installed version and report the deviation.

**Pass runtime data via `context_schema`, not prompts:**
- define a small dataclass `AgentContext` (`sector_data`, `demo_state` snapshot, `incident`);
- pass it with `agent.invoke(input, context=AgentContext(...))`; tools read `runtime.context`;
- check the exact keyword `invoke` uses for context in the installed version.

The LLM never sees raw data files, only tool results.

### 5.1 Alert Verification Agent: graph `verify_alerts`

- **Agent:** `verification_agent = create_agent(model, tools=[the 5 verification tools], system_prompt=VERIFY_PROMPT, response_format=ProviderStrategy(VerificationNote), context_schema=AgentContext, name="alert_verification_agent")`, built **once** at startup when in `llm` mode.
- **Fan-out:** one verification per alert, **in parallel**: `await asyncio.gather(*(verify_one(a) for a in alerts))` with a concurrency cap of 6. Use `ainvoke` if the endpoint is async; otherwise use a thread pool. No LangGraph `Send` graph is needed.
- **Per alert:**
  1. **Evidence (code):** call the five verification tools directly and store the results in state. This is deterministic and always runs.
  2. **Verdict and score (code, `rules.py`):**
     - fire → `OUT_OF_SCOPE`;
     - `CORROBORATED` if `new_water_share ≥ 0.2` **or** (`in_hazard` and `flooded_now`) **or** reference overlap ≥ 0.3;
     - else `CONTRADICTED` if `radar_blind_share < 0.3` and not `in_hazard` and the after-radar median ≥ −18 dB and the reference overlap is 0;
     - else `UNCONFIRMED`.
     - **Credibility score** = `clip(0.45·satellite + 0.25·source + 0.20·corroboration − 0.5·contradiction, 0, 1)`:
       - `satellite`: 1.0 for radar new water, 0.8 for the reference map, 0.6 for the terrain model alone, 0 otherwise;
       - `source`: official 1.0, sensor 0.8, citizen_app 0.6, social_media 0.3;
       - `corroboration` = min(independent nearby reports / 2, 1);
       - `contradiction` = 1 if CONTRADICTED.
     - Return **every factor with its contribution**, as in triage.
     - **Severity** = `min(1, people_at_risk.vulnerable / 5)`, plus 0.3 if flooded now (cap 1).
     - **Inbox rank** = credibility × (0.5 + 0.5 · severity); OUT_OF_SCOPE alerts are listed last, never hidden.
  3. **LLM explanation (agent, `llm` mode):**
     - invoke `verification_agent` with the alert (and the evidence summary in the user message); it may call the same tools (default `auto` tool choice) to check details;
     - it returns **structured output**: `{explanation: 2–3 sentences, recommended_action: "approve_incident" | "request_more_info" | "dismiss" | "route_to_human"}`;
     - **the LLM cannot change the verdict or score.** If its recommendation conflicts with the verdict (e.g. "dismiss" on CORROBORATED), keep the rule verdict and add a note;
     - **rules fallback:** a template explanation built from the factors.
  4. **Honesty fields, always:**
     - `evidence_age`: "Sentinel-1 after-image 9 Jun 15:37 UTC";
     - when `hours_after_scenario_time > 0`, the note **"Replay: this image was taken after the scenario time. In a live event, radar evidence arrives at the next satellite pass."**;
     - when `radar_blind_share ≥ 0.3`: "Built-up area: radar can miss water between buildings."
- **Duplicates:** alerts in one `related_reports` cluster share a `group_id`; the inbox shows them grouped.

### 5.2 Response: Supervisor agent with specialist sub-agents as tools

This is the officially recommended supervisor pattern (it replaces `langgraph-supervisor`):

```
supervisor_agent = create_agent(model, tools=[flood_response, route_to_human, responder_pool, situation_summary],
                                system_prompt=SUPERVISOR_PROMPT, response_format=ProviderStrategy(PlanDraft),
                                context_schema=AgentContext, name="supervisor")
        │ calls
        ▼
@tool flood_response(incident_id: str, request: str, runtime: ToolRuntime) -> str
    └─ invokes flood_agent = create_agent(model, tools=[situation_summary, priority_queue, plan_route,
                                         responder_pool, nearest_boat], response_format=ProviderStrategy(FloodProposal),
                                         context_schema=AgentContext, name="flood_response_agent")
       and returns json.dumps(result["structured_response"].model_dump())
```

**Input:** the approved incidents (alert groups the operator approved). **Precondition:** check-in has run (the triage queue exists), otherwise 409.

1. **Code before the supervisor:** merge approved incidents whose radii overlap into one incident (`I-1`, `I-2`, …), each with a hazard type, centre, radius and source alerts.
2. **Specialist registry (`specialists.py`):** `SPECIALISTS = {"flood": flood_response_tool}`. Adding a Fire Response Agent later means one `create_agent(...)` plus one wrapper `@tool` plus one registry entry, with no change to the supervisor code; that's the extensibility story. Its tool description, read by the supervisor to route, must state what it handles: "Plans rescue actions for FLOOD incidents: …".
3. **Supervisor agent (LLM):**
   - receives the merged incidents as the user message;
   - for each flood incident it calls `flood_response(incident_id, request)`;
   - for any other hazard it calls `route_to_human(incident_id, reason)`, a simple tool that records "no specialist agent available for {hazard}";
   - it may call `responder_pool`/`situation_summary` to reason about conflicts;
   - it returns `PlanDraft` (structured): `{summary: 2–4 sentences, steps: [{incident_id, person_id, action, unit_id | null, reason}], routed_to_human: [{incident_id, reason}]}`.
   - The supervisor prompt must tell it to keep every specialist-proposed id and reason, to not invent ids, and that final numbers are filled in by the system.
4. **Flood Response Agent (LLM, called only through the wrapper tool):**
   - its tools read `runtime.context` for the incident and data;
   - task: propose actions for the people in the incident area, highest priority first, at most 8;
   - output `FloodProposal`: `[{person_id, action: "dispatch_road_unit" | "request_boat" | "monitor", unit_id | null, reason}]`;
   - its prompt must say that the final answer contains everything (the docs note sub-agents often forget to restate tool results in their final reply).
5. **Code after the supervisor, `rules.py` `allocate()` (always runs, in both modes):**
   - validate every id; drop unknown ones, with a note;
   - **never assign one unit twice**: on conflict, keep the higher-priority person and re-plan the other with the next nearest available eligible unit via `plan_route`;
   - recompute every ETA, `blocked_crossed` and destination via `plan_route`, so **numbers always come from tools**;
   - order steps by priority-queue rank.
6. **Rules fallback (no key, error, timeout, refusal, or invalid output):**
   - for each flood incident, take `priority_queue` for the area;
   - for each item in rank order (up to 8): `plan_route` with the nearest available unit; if no green route → `request_boat` with `nearest_boat`; otherwise `dispatch_road_unit`;
   - non-flood incidents → routed to human;
   - then the same `allocate()`, and a template summary.

**Plan step schema:**

```json
{"step_id": "S-1", "incident_id": "I-1", "person_id": "P-001", "person_name": "...",
 "action": "dispatch_road_unit", "unit_id": "R-06", "unit_type": "warden",
 "eta_min": 14.7, "blocked_crossed": 1, "destination_facility": {"facility_id": "F-10", "name": "...", "type": "hospital"},
 "reason": "...", "status": "proposed"}
```

`status` ∈ `proposed | accepted | rejected | executed`.

**Verify:**
- **Hero:** the rules-mode plan for an incident covering P-001's area has P-001 as the first step, with R-06.
- No `unit_id` appears twice.
- P-046 (if in an incident area) gets `request_boat`.

## 6. API and state

### 6.1 New endpoints (in `backend/app/agents/api.py`, an `APIRouter` included under `/api/agents`)

| Endpoint | Does | Guards |
| :--- | :--- | :--- |
| `GET /api/agents/status` | `{engine, model, api_key_present: bool}` (never the key itself) | none |
| `POST /api/agents/verify` | Runs `verify_alerts` on all alerts; stores and returns the inbox: alerts with evidence, verdict, score factors, explanation, `group_id`, rank; plus `engine` and a `trace` (§6.3) | Requires `POST /api/scan` done → 409 otherwise |
| `POST /api/agents/incidents/{alert_id}/decision` `{decision: "approve" | "dismiss"}` | Records the operator decision for that alert's **group** | 404 unknown; 409 before verify |
| `POST /api/agents/plan` | Runs `plan_response` on the approved groups; stores and returns the plan + summary + `engine` + `trace` | 409 if no approved incident or no check-in |
| `POST /api/agents/plan/steps/{step_id}` `{status: "accepted" | "rejected"}` or `{status: "accepted", unit_id: "R-02"}` (modify = change the unit) | A modify re-validates via `plan_route`: the unit must be available, eligible and authenticated, otherwise 422 with the reason | 404 / 409 |
| `POST /api/agents/plan/execute` | Dispatches every `accepted` step via `DemoState` with its `unit_id` (§6.2); marks them `executed`; returns the `DispatchResponse`s | 409 if no plan |

`POST /api/reset` also clears all agent state. The manual endpoints are unchanged.

### 6.2 Minimal change to existing code

- `router.plan_dispatch(person_id, state, unit_id: str | None = None)`: when `unit_id` is given, use that unit if it's eligible and available, otherwise raise a clear error. When `None`, **behaviour is identical to today**: all existing tests must pass unchanged.
- `DemoState.dispatch(person_id, unit_id=None)`: the same pass-through. The idempotency and DISPATCHED marking are unchanged.

### 6.3 `trace` (agent activity log)

A list of `{t_ms, agent: "verification" | "supervisor" | "flood_response", event: "tool_call" | "llm" | "fallback" | "decision", summary}` entries, e.g. `"verification · A-02 · satellite_before_after → new_water_share 0.00, radar_blind_share 0.71"`.

Return it with the response. Optional, only after everything else works: an SSE variant (`GET /api/agents/verify/stream`) streaming the same events live.

## 7. Frontend

1. **Mode switch** in `HeaderBar`: `Manual | AI Agents`. Manual is unchanged. Switching mode doesn't reset backend data; the reset button still resets everything.
2. **AI Agents flow** (the action gate in the right panel; reuse the existing calls):
   - **"Simulate Warning"** (same as manual);
   - **"Receive & verify alerts"** → `POST /api/scan` (if not done) then `POST /api/agents/verify`;
   - **inbox decisions**;
   - **"Send warning & build plan"** → `POST /api/checkin` (if not done) then `POST /api/agents/plan`;
   - **plan review**;
   - **"Execute accepted steps"**.
3. **`AlertInbox.tsx`:**
   - Cards sorted by rank, with duplicates grouped.
   - Each card shows:
     - a **verdict badge** (green Corroborated / amber Unconfirmed / red Contradicted / grey Out of scope);
     - the source type, credibility score with factor bars, severity and vulnerable people nearby;
     - the explanation;
     - an **evidence panel**: "Sentinel-1 VV −12.4 → −21.3 dB (before 28 May / after 9 Jun)", the terrain line, the reference line;
     - honesty notes, in small italics.
   - Buttons: **Approve as incident** / **Dismiss**. Clicking a card flies the map to the alert.
4. **Map:** alert markers coloured by verdict, with a radius circle; the popup shows the alert text and verdict.
5. **`PlanReview.tsx`:**
   - The plan summary.
   - Ordered steps: person, action, unit + OSNMA badge, ETA (tooltip = `eta_assumption`), "normal GPS crosses N flooded roads", destination, reason.
   - Per step: **Accept / Reject**, plus a unit dropdown (**Modify**) listing available authenticated eligible units; an invalid choice shows the 422 reason.
   - **Accept all**, then **Execute accepted steps**, which draws routes (reusing the existing route display: selecting an executed step shows its red/green route).
6. **`AgentActivityLog.tsx`:** a collapsible list of `trace` entries (agent icon + summary).
7. **Engine badge:** "AI: Claude Opus 5.5" or "AI offline: rule-based fallback", from `GET /api/agents/status` and each response's `engine`.
8. **No hard-coded metrics**; the existing wording rules apply; and the badges "SIMULATED ALERTS" + "SYNTHETIC DATA" are shown in the inbox.

## 8. Tests (offline, no API calls)

The whole suite must run with **no API key and no network**. Force `AEGIS_AGENTS_MODE=rules` in a fixture. For agent wiring in `llm` mode, use `GenericFakeChatModel` from `langchain_core.language_models.fake_chat_models` (it exists in `langchain-core 1.8.5`). `create_agent` calls `bind_tools`, so subclass it with a `bind_tools` that returns `self`, and feed it scripted `AIMessage`s (tool calls, then a final message). If `ProviderStrategy` can't be exercised with the fake model, test the JSON-parse fallback path instead and say so.

- **`test_agent_tools.py`:** each tool on known points (§4 Verify).
- **`test_agent_verification.py`:**
  - each alert's verdict matches `alerts.json`'s expected verdict;
  - credibility factors sum to the score;
  - A-03 is grouped with A-02;
  - A-06 is OUT_OF_SCOPE and still listed;
  - the inbox order is by rank;
  - an LLM "dismiss" on a CORROBORATED alert doesn't change the verdict (fake model).
- **`test_agent_response.py`:**
  - 409 guards;
  - P-001 is the first step with R-06 (rules mode);
  - no duplicate `unit_id`s;
  - unknown ids from a fake specialist are dropped with a note;
  - modify with an unavailable/unauthenticated unit → 422;
  - execute dispatches the accepted steps and marks the units DISPATCHED;
  - reset clears agent state.
- **`test_router.py`:** add the `unit_id` path; the existing assertions stay unchanged.
- **Seed:** `test_seed_data.py` covers the two new rasters and `alerts.json`.
- **Manual flow regression:** the existing `test_api.py` flow still passes unchanged.

## 9. Verification

1. `uv run pytest backend/tests`: all pass, offline.
2. `cd frontend && npm run build && npm run lint`: 0 errors and 0 warnings.
3. Seed: re-run warm-cache. The existing outputs must be byte-identical (`shasum` before/after); only the new files are added.
4. `curl` through the Vite proxy, **rules mode**: `reset → sector → verify → decision(A-02 approve) → checkin → plan → accept S-1 → execute`. Report the verdicts, scores, plan steps and the executed dispatch.
5. **If `ANTHROPIC_API_KEY` is set:** the same flow in `llm` mode. Report the latency per endpoint and the `engine`. If no key is set, say so; don't simulate an LLM run.
6. **Wording grep** over `backend/app`, `frontend/src` and the docs: `fake`, `verified true`, `AI prediction`, `autonomous`, `real-time satellite`, `spoof-proof`, `EWSS check`. No matches in user-facing text (code identifiers like `FakeChatModel` in tests are fine).
7. **Secret check:** `git diff` and `git status` show no `.env`; no key in logs or responses.

## 10. Docs to update (required by `AGENTS.md`)

- **Spec:**
  - a new **§16 AI Agent Layer**: the architecture, the tools with live-mode equivalents, the verdict rules, the credibility formula, the plan schema, the endpoints;
  - §3: the STRETCH slot = the agent layer (replacing the Sentinel-2 option);
  - §12: the new files;
  - §15: new limitations, including **the replay timing of the 9 June radar image relative to the 6 June scenario time (this also applies to the manual Scan step)**, simulated alerts, and LLM availability.
- **`AGENTS.md`:**
  - add `ANTHROPIC_API_KEY` to the Secrets line;
  - wording rules for agents (§2);
  - "agents explain; tools compute".
- **`README.md`:** setup (`uv sync`, the API key in `.env`, rules mode), the agent endpoints with `curl` examples, and the demo click path in AI Agents mode.
- **`PROGRESS.md`:** tick the Phase 4b items (4b.1–4b.8; leave 4b.9 review for the user), update Current Phase / Next Up, and add a Changelog entry linking the explainer.
- **`docs/7_phase4b_ai_agents.md`:** the phase explainer in the `AGENTS.md` format. It must include:
  - the **"What's real-time" table** (Galileo live; Kinéis minutes; Sentinel-1/-2 at the next pass, delivered within hours; DEM static; CEMS flood products; gauges live) and the "tools are swappable data sources (demo vs. live)" explanation;
  - judge Q&A: "Can this run in real time?", "Is the AI deciding who gets rescued?", "What if the AI is wrong or offline?", "How do you verify an alert?".

## 11. Do not

- Change any existing output file, triage weight, routing rule, or the manual demo flow (beyond the optional `unit_id` parameter).
- Let the LLM produce numbers, verdicts or ids that bypass the code validation.
- Call any Copernicus/CDSE/network service from the running app (the LLM API is the only network dependency, and it's optional).
- Implement a fire agent (fire alerts are OUT_OF_SCOPE; that's a roadmap item), live-mode backends, or extra STRETCH items.
- Add packages beyond `langchain`, `langgraph` and `langchain-anthropic`. **Don't add `langgraph-supervisor`** (archived; see §2).
- Commit.

## 12. Report back

1. The files created or changed, and the dependency versions added.
2. The `pytest`, build and lint output; the seed byte-identity check.
3. The rules-mode curl transcript (abbreviated): the inbox table (id, verdict, score, rank, notes) and the plan steps.
4. The LLM-mode run (if a key was available): latency, `engine`, sample explanations. Otherwise state "not run: no key".
5. The LangChain/LangGraph APIs you actually used (with the installed versions); which structured-output path worked with Claude Opus 5.5 (`ProviderStrategy` with tools, or the JSON-parse fallback); whether server-side refusal fallbacks could be enabled; and every place you deviated from this guide's suggestions.
6. Wording grep and secret check results.
7. What you verified visually and what you couldn't.
8. A suggested commit message (ending with the project's attribution line).
