"""Specialist sub-agent registry ('subagents as tools' pattern) and route_to_human tool."""

from __future__ import annotations

import json
import re
import time

from langchain.agents import create_agent
from langchain.agents.structured_output import ProviderStrategy
from langchain.tools import BaseTool, ToolRuntime, tool
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage

from app.agents.llm import has_refusal_stop_reason
from app.agents.schemas import (
    FloodDraftItem,
    FloodProposal,
    MergedIncident,
    TraceEntry,
)
from app.agents.tools import (
    FLOOD_RESPONSE_TOOLS,
    AgentContext,
    compute_nearest_boat,
    compute_plan_route,
    compute_priority_queue,
)

FLOOD_SPECIALIST_PROMPT = """You are the LIFELINE EU Flood Response Specialist Agent.
Given an approved FLOOD incident (with its centre coordinates and radius_m):
1. Call `priority_queue(lat, lon, radius_m, limit=8)` to fetch the ranked vulnerable residents needing rescue in that area.
2. Call `responder_pool()` and `plan_route(person_id)` for each queued resident (and `nearest_boat(person_id)` if `reachable_by_road` is false).
3. Propose at most 8 rescue actions, highest priority first (`dispatch_road_unit` when a safe road route exists, `request_boat` when flooded streets cut off safe road access, or `monitor`).
4. IMPORTANT: Include every proposed `person_id`, `action`, `unit_id`, and `reason` in your final structured `FloodProposal` output — the supervisor only sees your final output, not intermediate tool messages.
5. Never invent `person_id` or `unit_id` values. Never write "fake", "verified true", "AI prediction", "autonomous", "real-time satellite", "spoof-proof", or "EWSS check-in".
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


def build_flood_agent(model: BaseChatModel, *, use_provider_strategy: bool = True):
    response_fmt = ProviderStrategy(FloodProposal) if use_provider_strategy else None
    prompt = FLOOD_SPECIALIST_PROMPT
    if not use_provider_strategy:
        schema_json = json.dumps(FloodProposal.model_json_schema())
        prompt = (
            f"{FLOOD_SPECIALIST_PROMPT}\nReply ONLY with valid JSON matching this schema: {schema_json}"
        )
    return create_agent(
        model,
        tools=FLOOD_RESPONSE_TOOLS,
        system_prompt=prompt,
        response_format=response_fmt,
        context_schema=AgentContext,
        name="flood_response_agent",
    )


def _rules_flood_proposal(ctx: AgentContext, inc: MergedIncident) -> FloodProposal:
    pq = compute_priority_queue(
        ctx.sector_data,
        ctx.triage_queue,
        inc.lat,
        inc.lon,
        inc.radius_m,
        limit=8,
    )
    sim_responders = list(ctx.responders)
    items: list[FloodDraftItem] = []
    for q_item in pq.items:
        r_info = compute_plan_route(ctx.sector_data, sim_responders, q_item.person_id)
        reasons_txt = ", ".join(q_item.top_reasons) if q_item.top_reasons else "in flood zone"
        if r_info.reachable_by_road and r_info.unit_id is not None:
            uid = r_info.unit_id
            sim_responders = [
                r.model_copy(update={"status": "DISPATCHED"}) if r.unit_id == uid else r
                for r in sim_responders
            ]
            items.append(
                FloodDraftItem(
                    person_id=q_item.person_id,
                    action="dispatch_road_unit",
                    unit_id=uid,
                    reason=(
                        f"Priority #{q_item.rank} (score {q_item.score:.2f}: {reasons_txt}); "
                        f"OSNMA-authenticated {uid} has a flood-safe road route."
                    ),
                )
            )
        else:
            boat_res = compute_nearest_boat(ctx.sector_data, sim_responders, q_item.person_id)
            boat_txt = (
                f"suggested boat {boat_res.suggested_boat.unit_id}"
                if boat_res.suggested_boat
                else "water rescue required"
            )
            items.append(
                FloodDraftItem(
                    person_id=q_item.person_id,
                    action="request_boat",
                    unit_id=None,
                    reason=(
                        f"Priority #{q_item.rank} (score {q_item.score:.2f}: {reasons_txt}); "
                        f"no safe road route — {boat_txt}."
                    ),
                )
            )
    return FloodProposal(proposals=items)


def make_flood_response_tool(
    flood_model: BaseChatModel,
    incidents_by_id: dict[str, MergedIncident],
) -> BaseTool:
    """Wrap the Flood Response specialist agent as a @tool for the Supervisor."""
    flood_agent = build_flood_agent(flood_model, use_provider_strategy=True)

    @tool
    def flood_response(
        incident_id: str,
        request: str,
        runtime: ToolRuntime[AgentContext],
    ) -> str:
        """Plans rescue actions for FLOOD incidents: queries the priority rescue queue in the incident area, checks flood-safe OSNMA responder routes and boat fallbacks, and returns structured rescue proposals."""
        parent_ctx = runtime.context
        inc = incidents_by_id.get(incident_id)
        if inc is None:
            flood_incs = [i for i in incidents_by_id.values() if i.hazard_type == "flood"]
            if not flood_incs:
                return json.dumps({"proposals": [], "error": f"Unknown incident_id '{incident_id}'"})
            inc = flood_incs[0]

        sub_ctx = AgentContext(
            sector_data=parent_ctx.sector_data,
            responders=parent_ctx.responders,
            people_scored=parent_ctx.people_scored,
            triage_queue=parent_ctx.triage_queue,
            counts=parent_ctx.counts,
            incident=inc,
            start_perf=parent_ctx.start_perf,
            trace_sink=parent_ctx.trace_sink,
            active_agent="flood_response",
        )
        sub_prompt = (
            f"Incident {inc.incident_id} (hazard={inc.hazard_type}, lat={inc.lat}, "
            f"lon={inc.lon}, radius_m={inc.radius_m}, source_alerts={inc.alert_ids}).\n"
            f"Supervisor request: {request}\n"
            "Propose up to 8 rescue actions for queued residents in this incident area."
        )
        try:
            out = flood_agent.invoke(
                {"messages": [{"role": "user", "content": sub_prompt}]},
                context=sub_ctx,
            )
            msgs = out.get("messages", [])
            if has_refusal_stop_reason(msgs):
                raise RuntimeError("Flood specialist returned stop_reason='refusal'.")
            structured = out.get("structured_response")
            if isinstance(structured, FloodProposal):
                proposal = structured
            elif isinstance(structured, dict):
                proposal = FloodProposal.model_validate(structured)
            else:
                raise ValueError("Missing FloodProposal structured_response.")
            parent_ctx.trace_sink.append(
                TraceEntry(
                    t_ms=round((time.perf_counter() - parent_ctx.start_perf) * 1000.0, 1),
                    agent="flood_response",
                    event="llm",
                    summary=(
                        f"flood_response · {inc.incident_id} · proposed "
                        f"{len(proposal.proposals)} step(s)"
                    ),
                )
            )
        except Exception as first_exc:
            err_txt = str(first_exc).lower()
            if "400" in err_txt or "structured_response" in err_txt or "output_config" in err_txt:
                try:
                    json_agent = build_flood_agent(flood_model, use_provider_strategy=False)
                    out2 = json_agent.invoke(
                        {"messages": [{"role": "user", "content": sub_prompt}]},
                        context=sub_ctx,
                    )
                    msgs2 = out2.get("messages", [])
                    if has_refusal_stop_reason(msgs2):
                        raise RuntimeError("Flood specialist returned stop_reason='refusal'.")
                    last_ai = next((m for m in reversed(msgs2) if isinstance(m, AIMessage)), None)
                    raw_txt = str(last_ai.content) if last_ai is not None else ""
                    proposal = FloodProposal.model_validate_json(_extract_json_block(raw_txt))
                    parent_ctx.trace_sink.append(
                        TraceEntry(
                            t_ms=round((time.perf_counter() - parent_ctx.start_perf) * 1000.0, 1),
                            agent="flood_response",
                            event="llm",
                            summary=(
                                f"flood_response · {inc.incident_id} · proposed "
                                f"{len(proposal.proposals)} step(s) (JSON schema fallback)"
                            ),
                        )
                    )
                    return proposal.model_dump_json()
                except Exception as second_exc:
                    first_exc = second_exc

            proposal = _rules_flood_proposal(sub_ctx, inc)
            parent_ctx.trace_sink.append(
                TraceEntry(
                    t_ms=round((time.perf_counter() - parent_ctx.start_perf) * 1000.0, 1),
                    agent="flood_response",
                    event="fallback",
                    summary=(
                        f"flood_response · {inc.incident_id} · LLM failed "
                        f"({type(first_exc).__name__}); used rule-based specialist proposal"
                    ),
                )
            )
        return proposal.model_dump_json()

    return flood_response


@tool
def route_to_human(
    incident_id: str,
    reason: str,
    runtime: ToolRuntime[AgentContext],
) -> str:
    """Escalate an approved incident to a human operator when no specialist agent is registered for its hazard type (for example, fire)."""
    ctx = runtime.context
    ctx.trace_sink.append(
        TraceEntry(
            t_ms=round((time.perf_counter() - ctx.start_perf) * 1000.0, 1),
            agent="supervisor",
            event="decision",
            summary=f"supervisor · route_to_human({incident_id}) -> {reason}",
        )
    )
    return json.dumps(
        {
            "incident_id": incident_id,
            "routed_to_human": True,
            "reason": reason,
        }
    )


# Specialist registry: adding a future Fire Response Agent requires one entry here.
SPECIALIST_BUILDERS = {
    "flood": make_flood_response_tool,
}


def build_specialist_registry(
    specialist_model: BaseChatModel,
    incidents_by_id: dict[str, MergedIncident],
) -> dict[str, BaseTool]:
    return {
        hazard: builder(specialist_model, incidents_by_id)
        for hazard, builder in SPECIALIST_BUILDERS.items()
    }
