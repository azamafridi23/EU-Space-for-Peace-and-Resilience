"""Offline tests for Supervisor + Flood Response Agent, conflict-free allocation, and /api/agents/*."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from app.agents.rules import assign_alert_groups
from app.agents.supervisor import plan_response
from app.data import SectorData
from app.main import app
from app.triage import run_triage


class _FakeBoundChatModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):  # noqa: ANN001, ANN003
        return self


def test_agent_api_guards_and_full_rules_flow() -> None:
    with TestClient(app) as client:
        client.post("/api/reset")

        # Status endpoint works in IDLE and never leaks a secret key
        st = client.get("/api/agents/status")
        assert st.status_code == 200
        st_body = st.json()
        assert st_body["engine"] == "rules"
        assert "api_key" not in st_body
        assert isinstance(st_body["api_key_present"], bool)

        # 409 guards before scan / verify / decision / checkin / plan
        assert client.post("/api/agents/verify").status_code == 409
        assert (
            client.post(
                "/api/agents/incidents/A-02/decision", json={"decision": "approve"}
            ).status_code
            == 409
        )
        assert client.post("/api/agents/plan").status_code == 409
        assert (
            client.post(
                "/api/agents/plan/steps/S-1", json={"status": "accepted"}
            ).status_code
            == 409
        )
        assert client.post("/api/agents/plan/execute").status_code == 409

        # Scan -> Verify succeeds
        assert client.post("/api/scan").status_code == 200
        ver = client.post("/api/agents/verify")
        assert ver.status_code == 200
        ver_body = ver.json()
        assert ver_body["engine"] == "rules"
        assert len(ver_body["alerts"]) == 6

        # Unknown alert_id -> 404
        assert (
            client.post(
                "/api/agents/incidents/A-99/decision", json={"decision": "approve"}
            ).status_code
            == 404
        )

        # Plan before approving any incident -> 409
        assert client.post("/api/agents/plan").status_code == 409

        # Approve A-02 (approves both A-02 and A-03 in group G-A-02)
        dec = client.post(
            "/api/agents/incidents/A-02/decision", json={"decision": "approve"}
        )
        assert dec.status_code == 200
        assert dec.json()["affected_alert_ids"] == ["A-02", "A-03"]

        # Plan before check-in -> 409
        assert client.post("/api/agents/plan").status_code == 409

        # Run check-in, then build plan
        assert client.post("/api/checkin").status_code == 200
        plan_res = client.post("/api/agents/plan")
        assert plan_res.status_code == 200
        plan_body = plan_res.json()
        assert plan_body["engine"] == "rules"
        steps = plan_body["steps"]
        assert len(steps) >= 1

        # Hero P-001 is S-1 with R-06
        assert steps[0]["step_id"] == "S-1"
        assert steps[0]["person_id"] == "P-001"
        assert steps[0]["action"] == "dispatch_road_unit"
        assert steps[0]["unit_id"] == "R-06"

        # No duplicate non-null road unit_ids
        assigned_units = [s["unit_id"] for s in steps if s["unit_id"] is not None]
        assert len(assigned_units) == len(set(assigned_units))

        # P-046 (in the Ostriv/Korabel incident area) gets request_boat
        p046_steps = [s for s in steps if s["person_id"] == "P-046"]
        assert len(p046_steps) == 1
        assert p046_steps[0]["action"] == "request_boat"
        assert p046_steps[0]["unit_id"] is None
        assert p046_steps[0]["suggested_boat_unit"] is not None

        # Modify S-1 with unauthenticated unit R-03 -> 422; boat R-04 -> 422; unknown step -> 404
        assert (
            client.post(
                "/api/agents/plan/steps/S-99", json={"status": "accepted"}
            ).status_code
            == 404
        )
        r_unauth = client.post(
            "/api/agents/plan/steps/S-1",
            json={"status": "accepted", "unit_id": "R-03"},
        )
        assert r_unauth.status_code == 422
        r_boat = client.post(
            "/api/agents/plan/steps/S-1",
            json={"status": "accepted", "unit_id": "R-04"},
        )
        assert r_boat.status_code == 422

        # Accept S-1 as proposed (R-06), then execute
        r_acc = client.post(
            "/api/agents/plan/steps/S-1",
            json={"status": "accepted"},
        )
        assert r_acc.status_code == 200
        assert r_acc.json()["step"]["status"] == "accepted"

        r_exec = client.post("/api/agents/plan/execute")
        assert r_exec.status_code == 200
        exec_body = r_exec.json()
        assert exec_body["executed_step_ids"] == ["S-1"]
        assert exec_body["dispatches"]["P-001"]["unit_id"] == "R-06"
        resp_status = {r["unit_id"]: r["status"] for r in exec_body["responders"]}
        assert resp_status["R-06"] == "DISPATCHED"

        # Reset clears all agent state
        assert client.post("/api/reset").status_code == 200
        assert client.post("/api/agents/plan").status_code == 409
        assert (
            client.post(
                "/api/agents/incidents/A-02/decision", json={"decision": "approve"}
            ).status_code
            == 409
        )


def test_fake_supervisor_subagent_tool_call_and_conflict_resolution(
    sector_data: SectorData,
) -> None:
    scored, queue, counts = run_triage(sector_data.people, sector_data.person_static)
    group_by_alert = assign_alert_groups(sector_data.alerts)
    approved_groups = {group_by_alert["A-02"], group_by_alert["A-06"]}

    second_queued_id = next(q.person_id for q in queue if q.person_id not in ("P-001", "P-046"))

    # Specialist fake model returns a valid proposal + a duplicate unit R-06 + an unknown person P-999
    specialist_json = json.dumps(
        {
            "proposals": [
                {
                    "person_id": "P-001",
                    "action": "dispatch_road_unit",
                    "unit_id": "R-06",
                    "reason": "Olena has highest priority score.",
                },
                {
                    "person_id": second_queued_id,
                    "action": "dispatch_road_unit",
                    "unit_id": "R-06",
                    "reason": "Specialist mistakenly proposed same R-06 unit.",
                },
                {
                    "person_id": "P-999",
                    "action": "dispatch_road_unit",
                    "unit_id": "R-01",
                    "reason": "Hallucinated unknown ID.",
                },
            ]
        }
    )
    fake_spec = _FakeBoundChatModel(messages=iter([AIMessage(content=specialist_json)]))

    # Supervisor fake model calls flood_response on I-1 and route_to_human on I-2, then outputs PlanDraft
    sup_final_json = json.dumps(
        {
            "summary": "AI-assisted supervisor plan synthesized from flood specialist.",
            "steps": [
                {
                    "incident_id": "I-1",
                    "person_id": "P-001",
                    "action": "dispatch_road_unit",
                    "unit_id": "R-06",
                    "reason": "Olena has highest priority score.",
                },
                {
                    "incident_id": "I-1",
                    "person_id": second_queued_id,
                    "action": "dispatch_road_unit",
                    "unit_id": "R-06",
                    "reason": "Specialist mistakenly proposed same R-06 unit.",
                },
                {
                    "incident_id": "I-1",
                    "person_id": "P-999",
                    "action": "dispatch_road_unit",
                    "unit_id": "R-01",
                    "reason": "Hallucinated unknown ID.",
                },
            ],
            "routed_to_human": [
                {
                    "incident_id": "I-2",
                    "hazard_type": "fire",
                    "reason": "No fire specialist agent registered yet.",
                }
            ],
        }
    )
    fake_sup = _FakeBoundChatModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "flood_response",
                            "args": {"incident_id": "I-1", "request": "Plan flood rescues"},
                            "id": "tc_flood",
                            "type": "tool_call",
                        },
                        {
                            "name": "route_to_human",
                            "args": {
                                "incident_id": "I-2",
                                "reason": "No specialist agent available for fire",
                            },
                            "id": "tc_fire",
                            "type": "tool_call",
                        },
                    ],
                ),
                AIMessage(content=sup_final_json),
            ]
        )
    )

    res = asyncio.run(
        plan_response(
            sector_data,
            group_by_alert,
            approved_groups,
            scored,
            queue,
            counts,
            sector_data.responders_initial,
            supervisor_model_override=fake_sup,
            specialist_model_override=fake_spec,
        )
    )
    assert res.engine == "llm"

    # Unknown P-999 was dropped with an allocation note
    assert all(s.person_id != "P-999" for s in res.steps)
    assert any("P-999" in n for n in res.allocation_notes)

    # Conflict on R-06 was resolved: P-001 kept R-06, second_queued_id got a distinct unit
    s_p001 = next(s for s in res.steps if s.person_id == "P-001")
    s_second = next(s for s in res.steps if s.person_id == second_queued_id)
    assert s_p001.unit_id == "R-06"
    assert s_second.unit_id is not None and s_second.unit_id != "R-06"
    assert any("Re-allocated" in n for n in res.allocation_notes)

    # Fire incident I-2 was routed to human
    assert any(r.incident_id == "I-2" and r.hazard_type == "fire" for r in res.routed_to_human)


def test_allocation_assigns_nearest_unit_not_agent_suggestion(sector_data: SectorData) -> None:
    """Code, not the LLM, picks units: a slower agent-suggested unit is overridden with a note."""
    from app.agents.rules import allocate_plan_steps, merge_approved_incidents
    from app.agents.schemas import PlanDraft, SupervisorStepDraft

    _, queue, _ = run_triage(sector_data.people, sector_data.person_static)
    group_by_alert = assign_alert_groups(sector_data.alerts)
    incidents = merge_approved_incidents(
        sector_data.alerts, group_by_alert, {group_by_alert["A-02"]}
    )
    draft = PlanDraft(
        summary="Fake agent draft.",
        steps=[
            SupervisorStepDraft(
                incident_id="I-1", person_id="P-001", action="dispatch_road_unit",
                unit_id="R-06", reason="Highest priority.",
            ),
            SupervisorStepDraft(
                incident_id="I-1", person_id="P-034", action="dispatch_road_unit",
                unit_id="R-08", reason="Send R-08.",
            ),
        ],
        routed_to_human=[],
    )
    steps, _, notes = allocate_plan_steps(
        sector_data, incidents, queue, sector_data.responders_initial, draft
    )
    by_pid = {s.person_id: s for s in steps}
    assert by_pid["P-001"].unit_id == "R-06"
    # Nearest still-available unit for P-034 after R-06 is taken is the ambulance R-01.
    assert by_pid["P-034"].unit_id == "R-01"
    assert any("P-034" in n and "R-08" in n and "R-01" in n for n in notes)
    assert "R-01 assigned instead of R-08" in by_pid["P-034"].reason


def test_execute_stale_plan_is_rejected_without_partial_dispatch() -> None:
    with TestClient(app) as client:
        client.post("/api/reset")
        client.post("/api/scan")
        client.post("/api/agents/verify")
        client.post("/api/agents/incidents/A-02/decision", json={"decision": "approve"})
        client.post("/api/checkin")
        plan = client.post("/api/agents/plan").json()
        road_steps = [s for s in plan["steps"] if s["action"] == "dispatch_road_unit"]
        assert len(road_steps) >= 2
        for s in road_steps:
            assert (
                client.post(
                    f"/api/agents/plan/steps/{s['step_id']}", json={"status": "accepted"}
                ).status_code
                == 200
            )

        # A manual dispatch after the plan was built takes the second step's unit.
        stale_step = road_steps[1]
        manual = client.post("/api/dispatch", json={"person_id": stale_step["person_id"]})
        assert manual.status_code == 200

        before = {
            r["unit_id"]: r["status"]
            for r in client.get("/api/sector/kherson").json()["responders"]
        }
        resp = client.post("/api/agents/plan/execute")
        assert resp.status_code == 409
        assert "out of date" in resp.json()["detail"]
        after = {
            r["unit_id"]: r["status"]
            for r in client.get("/api/sector/kherson").json()["responders"]
        }
        assert after == before  # nothing was dispatched by the failed execute
        client.post("/api/reset")
