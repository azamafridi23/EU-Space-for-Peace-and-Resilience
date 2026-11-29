"""Alert Verification Agent: parallel evidence gathering, rule verdict/score, and LLM explanation."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Sequence

from langchain.agents import create_agent
from langchain.agents.structured_output import ProviderStrategy
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage

from app.agents.llm import (
    build_chat_model,
    get_configured_engine,
    get_configured_model_name,
    has_refusal_stop_reason,
)
from app.agents.rules import (
    assign_alert_groups,
    build_rules_verification_note,
    evaluate_alert_rules,
    format_evidence_age,
    reconcile_llm_verification_note,
)
from app.agents.schemas import (
    AgentEngine,
    TraceEntry,
    VerificationNote,
    VerifiedAlertItem,
    VerifyResponse,
)
from app.agents.tools import (
    VERIFICATION_TOOLS,
    AgentContext,
    compute_people_at_risk,
    compute_reference_map_check,
    compute_related_reports,
    compute_satellite_before_after,
    compute_terrain_flood_check,
)
from app.data import SectorData, SimulatedAlert
from app.schemas import Responder

VERIFY_PROMPT = """You are the LIFELINE EU Alert Verification Agent assisting a civil protection operator.
You receive an incoming simulated alert together with deterministic evidence computed from:
- Copernicus Sentinel-1 VV radar before/after backscatter,
- Copernicus GLO-30 DEM flood-spill model,
- UNOSAT ICEYE flood reference map,
- nearby incoming reports within 300 m, and
- the synthetic vulnerable-resident registry.

Rules you MUST follow:
1. You explain the deterministic verdict; you NEVER invent numbers or override the rule verdict.
2. Wording: use "corroborated", "unconfirmed", "contradicted", "out of scope", "simulated alert", and "rule-based credibility score".
3. NEVER write "fake", "verified true", "AI prediction", "autonomous", "real-time satellite", "spoof-proof", or "EWSS check-in".
4. Keep `explanation` to 2-3 clear sentences citing the concrete numbers provided, and set `recommended_action` to match the verdict (`CORROBORATED` -> `approve_incident`, `UNCONFIRMED` -> `request_more_info`, `CONTRADICTED` -> `dismiss`, `OUT_OF_SCOPE` -> `route_to_human`).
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


def build_verification_agent(model: BaseChatModel, *, use_provider_strategy: bool = True):
    response_fmt = ProviderStrategy(VerificationNote) if use_provider_strategy else None
    prompt = VERIFY_PROMPT
    if not use_provider_strategy:
        schema_json = json.dumps(VerificationNote.model_json_schema())
        prompt = (
            f"{VERIFY_PROMPT}\nReply ONLY with valid JSON matching this schema: {schema_json}"
        )
    return create_agent(
        model,
        tools=VERIFICATION_TOOLS,
        system_prompt=prompt,
        response_format=response_fmt,
        context_schema=AgentContext,
        name="alert_verification_agent",
    )


async def _run_llm_verification_note(
    agent_graph,
    fallback_model: BaseChatModel,
    user_content: str,
    ctx: AgentContext,
) -> VerificationNote:
    try:
        out = await agent_graph.ainvoke(
            {"messages": [{"role": "user", "content": user_content}]},
            context=ctx,
        )
        msgs = out.get("messages", [])
        if has_refusal_stop_reason(msgs):
            raise RuntimeError("Model returned stop_reason='refusal'.")
        structured = out.get("structured_response")
        if isinstance(structured, VerificationNote):
            return structured
        if isinstance(structured, dict):
            return VerificationNote.model_validate(structured)
        raise ValueError("Missing structured_response from ProviderStrategy.")
    except Exception as first_exc:
        # Secondary fallback per Phase 4b §2: if ProviderStrategy + tools is rejected, retry with JSON-only prompt.
        err_text = str(first_exc).lower()
        if "400" not in err_text and "structured_response" not in err_text and "output_config" not in err_text:
            raise
        json_agent = build_verification_agent(fallback_model, use_provider_strategy=False)
        out2 = await json_agent.ainvoke(
            {"messages": [{"role": "user", "content": user_content}]},
            context=ctx,
        )
        msgs2 = out2.get("messages", [])
        if has_refusal_stop_reason(msgs2):
            raise RuntimeError("Model returned stop_reason='refusal'.")
        last_ai = next((m for m in reversed(msgs2) if isinstance(m, AIMessage)), None)
        raw_txt = str(last_ai.content) if last_ai is not None else ""
        return VerificationNote.model_validate_json(_extract_json_block(raw_txt))


async def verify_alerts(
    sector_data: SectorData,
    responders: Sequence[Responder],
    *,
    model_override: BaseChatModel | None = None,
) -> VerifyResponse:
    """Verify all incoming alerts in parallel (max concurrency 6) with deterministic rules + LLM/rules explanation."""
    t0 = time.perf_counter()
    configured_engine: AgentEngine = (
        "llm" if model_override is not None else get_configured_engine()
    )
    model_name = get_configured_model_name()

    llm_model: BaseChatModel | None = model_override
    agent_graph = None
    init_fallback_trace: TraceEntry | None = None

    if configured_engine == "llm" and llm_model is None:
        try:
            llm_model = build_chat_model("verification", max_tokens=1024)
        except Exception as exc:
            configured_engine = "rules"
            init_fallback_trace = TraceEntry(
                t_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                agent="verification",
                event="fallback",
                summary=f"verification · model init failed ({type(exc).__name__}); using rule-based explanations",
            )

    if llm_model is not None:
        agent_graph = build_verification_agent(llm_model, use_provider_strategy=True)

    group_by_alert = assign_alert_groups(sector_data.alerts)
    members_by_group: dict[str, list[str]] = {}
    for aid, gid in group_by_alert.items():
        members_by_group.setdefault(gid, []).append(aid)
    for gid in members_by_group:
        members_by_group[gid].sort()

    sem = asyncio.Semaphore(6)
    llm_succeeded_count = 0

    async def _verify_one(
        alert: SimulatedAlert,
    ) -> tuple[VerifiedAlertItem, list[TraceEntry], bool]:
        nonlocal llm_succeeded_count
        async with sem:
            local_traces: list[TraceEntry] = []

            def elapsed_ms() -> float:
                return round((time.perf_counter() - t0) * 1000.0, 1)

            sat = compute_satellite_before_after(
                sector_data, alert.lat, alert.lon, alert.radius_m
            )
            local_traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="verification",
                    event="tool_call",
                    summary=(
                        f"verification · {alert.alert_id} · satellite_before_after -> "
                        f"new_water_share {sat.new_water_share:.2f}, radar_blind_share {sat.radar_blind_share:.2f}"
                    ),
                )
            )

            ter = compute_terrain_flood_check(sector_data, alert.lat, alert.lon)
            local_traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="verification",
                    event="tool_call",
                    summary=(
                        f"verification · {alert.alert_id} · terrain_flood_check -> "
                        f"in_hazard={ter.in_hazard}, flooded_now={ter.flooded_now}, spill={ter.spill_level_m} m"
                    ),
                )
            )

            ref = compute_reference_map_check(
                sector_data, alert.lat, alert.lon, alert.radius_m
            )
            local_traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="verification",
                    event="tool_call",
                    summary=(
                        f"verification · {alert.alert_id} · reference_map_check -> "
                        f"overlap {ref.overlap_share:.2f}"
                    ),
                )
            )

            rel = compute_related_reports(sector_data, alert.alert_id)
            local_traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="verification",
                    event="tool_call",
                    summary=(
                        f"verification · {alert.alert_id} · related_reports -> "
                        f"{len(rel.nearby_alerts)} nearby"
                    ),
                )
            )

            ppl = compute_people_at_risk(
                sector_data, alert.lat, alert.lon, alert.radius_m
            )
            local_traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="verification",
                    event="tool_call",
                    summary=(
                        f"verification · {alert.alert_id} · people_at_risk -> "
                        f"{ppl.vulnerable_count} vulnerable / {ppl.registered_count} registered"
                    ),
                )
            )

            (
                verdict,
                cred_score,
                cred_factors,
                severity,
                rank_score,
                default_action,
                honesty_notes,
            ) = evaluate_alert_rules(alert, sat, ter, ref, rel, ppl)

            local_traces.append(
                TraceEntry(
                    t_ms=elapsed_ms(),
                    agent="verification",
                    event="decision",
                    summary=(
                        f"verification · {alert.alert_id} · rule verdict={verdict}, "
                        f"credibility={cred_score:.2f}, severity={severity:.2f}"
                    ),
                )
            )

            used_llm = False
            if agent_graph is not None and llm_model is not None:
                ctx = AgentContext(
                    sector_data=sector_data,
                    responders=tuple(responders),
                    start_perf=t0,
                    trace_sink=local_traces,
                    active_agent="verification",
                )
                evidence_prompt = (
                    f"Simulated alert {alert.alert_id} ({alert.source_type}, hazard={alert.hazard_type}, "
                    f"lat={alert.lat}, lon={alert.lon}, radius={alert.radius_m} m): \"{alert.text}\"\n"
                    f"Deterministic rule verdict: {verdict} (rule-based credibility score={cred_score:.2f}, "
                    f"default recommended_action={default_action}).\n"
                    f"Evidence summary:\n"
                    f"- Sentinel-1 VV median: {sat.before_median_db} -> {sat.after_median_db} dB, "
                    f"new_water_share={sat.new_water_share}, radar_blind_share={sat.radar_blind_share}\n"
                    f"- Terrain DEM check: in_hazard={ter.in_hazard}, evidence_class={ter.evidence_class}, "
                    f"flooded_now={ter.flooded_now}, t_impact_min={ter.t_impact_min}, "
                    f"spill_level_m={ter.spill_level_m} vs peak_level_m={ter.peak_level_m}\n"
                    f"- UNOSAT ICEYE reference overlap_share={ref.overlap_share}\n"
                    f"- Related reports within 300 m: {[n.alert_id for n in rel.nearby_alerts]}\n"
                    f"- Registry within radius: {ppl.registered_count} registered, {ppl.vulnerable_count} vulnerable.\n"
                    "Explain this verdict concisely in 2-3 sentences."
                )
                try:
                    raw_note = await _run_llm_verification_note(
                        agent_graph, llm_model, evidence_prompt, ctx
                    )
                    note, honesty_notes = reconcile_llm_verification_note(
                        verdict, default_action, raw_note, honesty_notes
                    )
                    used_llm = True
                    local_traces.append(
                        TraceEntry(
                            t_ms=elapsed_ms(),
                            agent="verification",
                            event="llm",
                            summary=(
                                f"verification · {alert.alert_id} · LLM explanation generated "
                                f"(action={note.recommended_action})"
                            ),
                        )
                    )
                except Exception as exc:
                    note = build_rules_verification_note(
                        alert, verdict, default_action, sat, ter, ref, rel, ppl
                    )
                    local_traces.append(
                        TraceEntry(
                            t_ms=elapsed_ms(),
                            agent="verification",
                            event="fallback",
                            summary=(
                                f"verification · {alert.alert_id} · LLM failed ({type(exc).__name__}); "
                                "used rule-based explanation"
                            ),
                        )
                    )
            else:
                note = build_rules_verification_note(
                    alert, verdict, default_action, sat, ter, ref, rel, ppl
                )

            gid = group_by_alert[alert.alert_id]
            item = VerifiedAlertItem(
                alert_id=alert.alert_id,
                group_id=gid,
                duplicate_of=None,
                merged_alert_ids=list(members_by_group[gid]),
                source_type=alert.source_type,
                hazard_type=alert.hazard_type,
                text=alert.text,
                lat=alert.lat,
                lon=alert.lon,
                radius_m=alert.radius_m,
                received_min_before_now=alert.received_min_before_now,
                synthetic=alert.synthetic,
                verdict=verdict,
                credibility_score=cred_score,
                credibility_factors=cred_factors,
                severity=severity,
                inbox_rank_score=rank_score,
                rank=1,
                recommended_action=note.recommended_action,
                explanation=note.explanation,
                evidence_age=format_evidence_age(sector_data.sector.event.s1_after),
                honesty_notes=honesty_notes,
                satellite=sat,
                terrain=ter,
                reference=ref,
                related=rel,
                people=ppl,
                decision="pending",
            )
            return item, local_traces, used_llm

    results = await asyncio.gather(*(_verify_one(a) for a in sector_data.alerts))

    all_items: list[VerifiedAlertItem] = []
    all_traces: list[TraceEntry] = []
    if init_fallback_trace is not None:
        all_traces.append(init_fallback_trace)

    for item, traces, used_llm in results:
        all_items.append(item)
        all_traces.extend(traces)
        if used_llm:
            llm_succeeded_count += 1

    all_traces.sort(key=lambda tr: tr.t_ms)

    # Sort inbox: OUT_OF_SCOPE last, then inbox_rank_score desc, credibility_score desc, alert_id asc
    all_items.sort(
        key=lambda it: (
            1 if it.verdict == "OUT_OF_SCOPE" else 0,
            -it.inbox_rank_score,
            -it.credibility_score,
            it.alert_id,
        )
    )

    # Mark primary vs duplicate_of inside each group based on inbox rank order
    primary_by_group: dict[str, str] = {}
    ranked_items: list[VerifiedAlertItem] = []
    for idx, it in enumerate(all_items, start=1):
        primary_id = primary_by_group.get(it.group_id)
        if primary_id is None:
            primary_by_group[it.group_id] = it.alert_id
            dup_of = None
        else:
            dup_of = primary_id
        ranked_items.append(
            it.model_copy(update={"rank": idx, "duplicate_of": dup_of})
        )

    effective_engine: AgentEngine = (
        "llm" if configured_engine == "llm" and llm_succeeded_count > 0 else "rules"
    )
    return VerifyResponse(
        alerts=ranked_items,
        engine=effective_engine,
        model=model_name,
        trace=all_traces,
    )
