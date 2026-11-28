"""Offline tests for the Alert Verification Agent (rules mode + fake LLM model)."""

from __future__ import annotations

import asyncio
from itertools import cycle

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from app.agents.verification import verify_alerts
from app.data import SectorData


class _FakeBoundChatModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):  # noqa: ANN001, ANN003
        return self


def test_alert_verdicts_scores_grouping_and_order(sector_data: SectorData) -> None:
    res = asyncio.run(verify_alerts(sector_data, sector_data.responders_initial))
    assert res.engine == "rules"
    assert len(res.alerts) == len(sector_data.alerts) == 6
    assert len(res.trace) > 0

    by_id = {a.alert_id: a for a in res.alerts}

    # 1. Every alert's rule verdict equals expected_verdict in alerts.json
    for raw_alert in sector_data.alerts:
        assert raw_alert.expected_verdict is not None
        assert by_id[raw_alert.alert_id].verdict == raw_alert.expected_verdict

    # 2. Credibility factor contributions sum (clipped to [0, 1]) to credibility_score
    for item in res.alerts:
        clipped_sum = round(
            min(max(sum(f.contribution for f in item.credibility_factors), 0.0), 1.0),
            3,
        )
        assert abs(clipped_sum - item.credibility_score) <= 0.002
        assert any("Replay:" in note for note in item.honesty_notes)

    # 3. A-03 is grouped with A-02
    assert by_id["A-02"].group_id == by_id["A-03"].group_id
    assert sorted(by_id["A-02"].merged_alert_ids) == ["A-02", "A-03"]

    # 4. A-06 is OUT_OF_SCOPE and listed last (never hidden)
    assert by_id["A-06"].verdict == "OUT_OF_SCOPE"
    assert res.alerts[-1].alert_id == "A-06"

    # 5. In-scope alerts are strictly non-increasing by inbox_rank_score
    in_scope = [a for a in res.alerts if a.verdict != "OUT_OF_SCOPE"]
    scores = [a.inbox_rank_score for a in in_scope]
    assert scores == sorted(scores, reverse=True)
    assert [a.rank for a in res.alerts] == [1, 2, 3, 4, 5, 6]


def test_fake_llm_conflicting_recommendation_cannot_override_verdict(
    sector_data: SectorData,
) -> None:
    # Feed scripted AIMessage responses where the LLM tries to "dismiss" every alert,
    # including CORROBORATED ones. Verdict and recommended_action on CORROBORATED must hold.
    bad_json = (
        '{"explanation": "Simulated LLM note attempting to dismiss a corroborated flood report.", '
        '"recommended_action": "dismiss"}'
    )
    fake_model = _FakeBoundChatModel(messages=cycle([AIMessage(content=bad_json)]))

    res = asyncio.run(
        verify_alerts(
            sector_data,
            sector_data.responders_initial,
            model_override=fake_model,
        )
    )
    assert res.engine == "llm"
    by_id = {a.alert_id: a for a in res.alerts}

    # CORROBORATED verdict is untouched, and recommended_action is guarded back to approve_incident
    assert by_id["A-01"].verdict == "CORROBORATED"
    assert by_id["A-01"].recommended_action == "approve_incident"
    assert any("Rule guard retained" in n for n in by_id["A-01"].honesty_notes)

    assert by_id["A-02"].verdict == "CORROBORATED"
    assert by_id["A-02"].recommended_action == "approve_incident"

    # OUT_OF_SCOPE is also guarded to route_to_human
    assert by_id["A-06"].verdict == "OUT_OF_SCOPE"
    assert by_id["A-06"].recommended_action == "route_to_human"
