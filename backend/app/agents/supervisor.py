"""Supervisor Agent orchestrating specialist sub-agents and deterministic unit allocation."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Sequence

from langchain.agents import create_agent
from langchain.agents.structured_output import ProviderStrategy
from langchain.tools import BaseTool
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage

from app.agents.llm import (
    build_chat_model,
    get_configured_engine,
    get_configured_model_name,
    has_refusal_stop_reason,
)
from app.agents.rules import (
    allocate_plan_steps,
    build_rules_plan_draft,
    merge_approved_incidents,
)
from app.agents.schemas import (
    AgentEngine,
    MergedIncident,
    PlanDraft,
    PlanResponse,
    TraceEntry,
)
from app.agents.specialists import build_specialist_registry, route_to_human
from app.agents.tools import (
    AgentContext,
    compute_nearest_boat,
    compute_plan_route,
    compute_priority_queue,
    responder_pool,
    situation_summary,
)
from app.data import SectorData
from app.schemas import Counts, Person, Responder, TriageItem

SUPERVISOR_PROMPT = """You are the LIFELINE EU Crisis Response Supervisor Agent coordinating specialist sub-agents.
You receive the list of operator-approved incidents after emergency check-in has run.

Instructions:
1. For each incident with `hazard_type == "flood"`, call the `flood_response` specialist tool to obtain rescue proposals.
2. For any incident with another `hazard_type` (such as `"fire"`), call `route_to_human(incident_id, reason)` because no specialist agent is registered for that hazard yet, and include it in `routed_to_human`.
3. You may call `responder_pool` or `situation_summary` to inspect overall sector capacity.
4. Keep every valid `person_id`, `action`, `unit_id`, and `reason` proposed by `flood_response` in `steps` (tagged with its `incident_id`). Do NOT invent `person_id` or `unit_id` values; final conflict-free unit assignments, ETAs, and destinations are filled in deterministically by the system.
5. Write a concise 2-4 sentence `summary` framing the plan as an AI-assisted recommendation for human approval.
6. NEVER write "fake", "verified true", "AI prediction", "autonomous", "real-time satellite", "spoof-proof", or "EWSS check-in".
"""


def _extract_json_block(text: str) -> str:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        return fence.group(1)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def build_supervisor_agent(
    model: BaseChatModel,
    specialist_tools: Sequence[BaseTool],
    *,
    use_provider_strategy: bool = True,
):
    response_fmt = ProviderStrategy(PlanDraft) if use_provider_strategy else None
    prompt = SUPERVISOR_PROMPT
    if not use_provider_strategy:
        schema_json = json.dumps(PlanDraft.model_json_schema())
        prompt = (
            f"{SUPERVISOR_PROMPT}\nReply ONLY with valid JSON matching this schema: {schema_json}"
        )
    tools: list[BaseTool] = [
        *specialist_tools,
        route_to_human,
        responder_pool,
        situation_summary,
    ]
    return create_agent(
        model,
        tools=tools,
        system_prompt=prompt,
        response_format=response_fmt,
        context_schema=AgentContext,
        name="supervisor",
    )


def _run_supervisor_sync(
    sup_model: BaseChatModel,
    specialist_tools: Sequence[BaseTool],
    user_msg: str,
    ctx: AgentContext,
) -> PlanDraft:
    sup_agent = build_supervisor_agent(
        sup_model, specialist_tools, use_provider_strategy=True
    )
    try:
        out = sup_agent.invoke(
            {"messages": [{"role": "user", "content": user_msg}]},
            context=ctx,
        )
        msgs = out.get("messages", [])
        if has_refusal_stop_reason(msgs):
            raise RuntimeError("Supervisor returned stop_reason='refusal'.")
        structured = out.get("structured_response")
        if isinstance(structured, PlanDraft):
            return structured
        if isinstance(structured, dict):
            return PlanDraft.model_validate(structured)
        raise ValueError("Missing PlanDraft structured_response.")
    except Exception as first_exc:
        err_txt = str(first_exc).lower()
        if "400" not in err_txt and "structured_response" not in err_txt and "output_config" not in err_txt:
            raise
        json_sup = build_supervisor_agent(
            sup_model, specialist_tools, use_provider_strategy=False
        )
        out2 = json_sup.invoke(
            {"messages": [{"role": "user", "content": user_msg}]},
            context=ctx,
        )
        msgs2 = out2.get("messages", [])
        if has_refusal_stop_reason(msgs2):
            raise RuntimeError("Supervisor returned stop_reason='refusal'.")
        last_ai = next((m for m in reversed(msgs2) if isinstance(m, AIMessage)), None)
        raw_txt = str(last_ai.content) if last_ai is not None else ""
        return PlanDraft.model_validate_json(_extract_json_block(raw_txt))


async def plan_response(
    sector_data: SectorData,
    group_by_alert: dict[str, str],
    approved_groups: set[str],
    people_scored: Sequence[Person],
    triage_queue: Sequence[TriageItem],
    counts: Counts,
    responders: Sequence[Responder],
    *,
    supervisor_model_override: BaseChatModel | None = None,
    specialist_model_override: BaseChatModel | None = None,
) -> PlanResponse:
    """Build a conflict-free multi-incident response plan via Supervisor -> Specialists -> allocate()."""
    t0 = time.perf_counter()
    traces: list[TraceEntry] = []

    def elapsed_ms() -> float:
        return round((time.perf_counter() - t0) * 1000.0, 1)

    incidents: list[MergedIncident] = merge_approved_incidents(
        sector_data.alerts, group_by_alert, approved_groups
    )
    incidents_by_id = {inc.incident_id: inc for inc in incidents}
    traces.append(
        TraceEntry(
            t_ms=elapsed_ms(),
            agent="supervisor",
            event="decision",
            summary=(
                f"supervisor · merged {len(approved_groups)} approved alert group(s) into "
                f"{len(incidents)} incident(s): {[i.incident_id for i in incidents]}"
            ),
        )
    )

    configured_engine: AgentEngine = (
        "llm"
        if (supervisor_model_override is not None or specialist_model_override is not None)
        else get_configured_engine()
    )
    model_name = get_configured_model_name()
    effective_engine: AgentEngine = "rules"

    sup_model = supervisor_model_override
    spec_model = specialist_model_override

    if configured_engine == "llm" and sup_model is None:
        try:
            sup_model = build_chat_model("supervisor", max_tokens=2048)
            spec_model = build_chat_model("flood", max_tokens=1536)
        except Exception as exc:
            configured_engine = "rules"
            traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="supervisor",
                    event="fallback",
                    summary=f"supervisor · model init failed ({type(exc).__name__}); using rule-based planner",
                )
            )

    draft: PlanDraft | None = None
    if configured_engine == "llm" and sup_model is not None:
        active_spec_model = spec_model or sup_model
        specialists_map = build_specialist_registry(active_spec_model, incidents_by_id)
        ctx = AgentContext(
            sector_data=sector_data,
            responders=tuple(responders),
            people_scored=tuple(people_scored),
            triage_queue=tuple(triage_queue),
            counts=counts,
            start_perf=t0,
            trace_sink=traces,
            active_agent="supervisor",
        )
        inc_payload = [inc.model_dump() for inc in incidents]
        user_msg = (
            "Operator-approved incidents requiring a coordinated response plan:\n"
            f"{json.dumps(inc_payload, indent=2)}\n"
            f"Available specialist tools: {list(specialists_map.keys())}."
        )
        try:
            draft = await asyncio.to_thread(
                _run_supervisor_sync,
                sup_model,
                list(specialists_map.values()),
                user_msg,
                ctx,
            )
            effective_engine = "llm"
            traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="supervisor",
                    event="llm",
                    summary=(
                        f"supervisor · PlanDraft synthesized ({len(draft.steps)} step(s), "
                        f"{len(draft.routed_to_human)} routed to human)"
                    ),
                )
            )
        except Exception as exc:
            traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="supervisor",
                    event="fallback",
                    summary=(
                        f"supervisor · LLM run failed ({type(exc).__name__}); "
                        "falling back to rule-based specialist & supervisor plan"
                    ),
                )
            )
            draft = None

    if draft is None:
        # Deterministic rules trace so AgentActivityLog shows exact tool sequence in rules mode too
        for inc in incidents:
            if inc.hazard_type != "flood":
                traces.append(
                    TraceEntry(
                        t_ms=elapsed_ms(),
                        agent="supervisor",
                        event="decision",
                        summary=(
                            f"supervisor · {inc.incident_id} ({inc.hazard_type}) -> "
                            "routed to human (no specialist registered)"
                        ),
                    )
                )
                continue
            pq = compute_priority_queue(
                sector_data, triage_queue, inc.lat, inc.lon, inc.radius_m, limit=8
            )
            traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="flood_response",
                    event="tool_call",
                    summary=(
                        f"flood_response · {inc.incident_id} · priority_queue -> "
                        f"{len(pq.items)} resident(s) queued in {inc.radius_m:.0f} m radius"
                    ),
                )
            )
            sim_resps = list(responders)
            for q_item in pq.items:
                rt_res = compute_plan_route(sector_data, sim_resps, q_item.person_id)
                if rt_res.reachable_by_road and rt_res.unit_id is not None:
                    sim_resps = [
                        r.model_copy(update={"status": "DISPATCHED"})
                        if r.unit_id == rt_res.unit_id
                        else r
                        for r in sim_resps
                    ]
                    traces.append(
                        TraceEntry(
                            t_ms=elapsed_ms(),
                            agent="flood_response",
                            event="tool_call",
                            summary=(
                                f"flood_response · plan_route({q_item.person_id}) -> "
                                f"{rt_res.unit_id} (ETA {rt_res.eta_min} min, "
                                f"red crosses {rt_res.blocked_crossed} blocked)"
                            ),
                        )
                    )
                else:
                    bt = compute_nearest_boat(sector_data, sim_resps, q_item.person_id)
                    b_uid = bt.suggested_boat.unit_id if bt.suggested_boat else "none"
                    traces.append(
                        TraceEntry(
                            t_ms=elapsed_ms(),
                            agent="flood_response",
                            event="tool_call",
                            summary=(
                                f"flood_response · nearest_boat({q_item.person_id}) -> "
                                f"no safe road route, suggested boat {b_uid}"
                            ),
                        )
                    )

        draft = build_rules_plan_draft(sector_data, incidents, triage_queue, responders)

    steps, routed_to_human, allocation_notes = allocate_plan_steps(
        sector_data,
        incidents,
        triage_queue,
        responders,
        draft,
    )
    traces.append(
        TraceEntry(
            t_ms=elapsed_ms(),
            agent="supervisor",
            event="decision",
            summary=(
                f"supervisor · deterministic allocate() verified {len(steps)} conflict-free step(s)"
                + (f" ({len(allocation_notes)} adjustment note(s))" if allocation_notes else "")
            ),
        )
    )

    return PlanResponse(
        incidents=incidents,
        summary=draft.summary,
        steps=steps,
        routed_to_human=routed_to_human,
        allocation_notes=allocation_notes,
        engine=effective_engine,
        model=model_name,
        trace=traces,
    )
