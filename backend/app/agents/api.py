"""FastAPI /api/agents/* endpoints and in-memory human-gate state."""

from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException, Request

from app.agents.llm import (
    get_configured_engine,
    get_configured_model_name,
    is_api_key_present,
)
from app.agents.rules import assign_alert_groups
from app.agents.schemas import (
    AgentStatusResponse,
    ExecutePlanResponse,
    IncidentDecisionRequest,
    IncidentDecisionResponse,
    OperatorAlertDecision,
    PlanResponse,
    PlanStep,
    StepDecisionRequest,
    StepDecisionResponse,
    VerifiedAlertItem,
    VerifyResponse,
)
from app.agents.supervisor import plan_response
from app.agents.verification import verify_alerts
from app.data import SectorData
from app.router import InvalidUnitError, RoutingState, plan_dispatch
from app.routes import DemoState
from app.schemas import DispatchResponse

agents_router = APIRouter(prefix="/api/agents", tags=["agents"])


class AgentDemoState:
    """Thread-safe in-memory state for Phase 4b verification inbox and response plan."""

    def __init__(self, sector_data: SectorData, demo_state: DemoState) -> None:
        self._data = sector_data
        self._demo = demo_state
        self._lock = threading.Lock()
        self._group_by_alert = assign_alert_groups(sector_data.alerts)
        self.verify_result: VerifyResponse | None = None
        self.group_decisions: dict[str, OperatorAlertDecision] = {}
        self.plan_result: PlanResponse | None = None
        demo_state.register_reset_hook(self.reset)

    def reset(self) -> None:
        with self._lock:
            self.verify_result = None
            self.group_decisions.clear()
            self.plan_result = None

    def get_status(self) -> AgentStatusResponse:
        return AgentStatusResponse(
            engine=get_configured_engine(),
            model=get_configured_model_name(),
            api_key_present=is_api_key_present(),
        )

    async def run_verify(self) -> VerifyResponse:
        if not self._demo.scanned:
            raise HTTPException(
                status_code=409,
                detail="Sector scan must be completed before alert verification (POST /api/scan).",
            )
        responders = self._demo.current_responders()
        res = await verify_alerts(self._data, responders)
        with self._lock:
            self.verify_result = res
            self.group_decisions = {
                a.group_id: "pending" for a in res.alerts
            }
            self.plan_result = None
        return res

    def set_incident_decision(
        self,
        alert_id: str,
        payload: IncidentDecisionRequest,
    ) -> IncidentDecisionResponse:
        with self._lock:
            if self.verify_result is None:
                raise HTTPException(
                    status_code=409,
                    detail="Verify alerts first (POST /api/agents/verify).",
                )
            if alert_id not in self._data.alert_by_id:
                raise HTTPException(
                    status_code=404,
                    detail=f"Unknown alert_id '{alert_id}'.",
                )

            gid = self._group_by_alert[alert_id]
            mapped_decision: OperatorAlertDecision = (
                "approved" if payload.decision == "approve" else "dismissed"
            )
            self.group_decisions[gid] = mapped_decision

            updated_alerts: list[VerifiedAlertItem] = []
            affected_ids: list[str] = []
            for item in self.verify_result.alerts:
                if item.group_id == gid:
                    affected_ids.append(item.alert_id)
                    updated_alerts.append(item.model_copy(update={"decision": mapped_decision}))
                else:
                    updated_alerts.append(item)

            self.verify_result = self.verify_result.model_copy(
                update={"alerts": updated_alerts}
            )
            return IncidentDecisionResponse(
                group_id=gid,
                affected_alert_ids=sorted(affected_ids),
                decision=mapped_decision,
                alerts=updated_alerts,
            )

    async def run_plan(self) -> PlanResponse:
        with self._lock:
            if self.verify_result is None:
                raise HTTPException(
                    status_code=409,
                    detail="Verify alerts first (POST /api/agents/verify).",
                )
            approved_groups = {
                gid for gid, dec in self.group_decisions.items() if dec == "approved"
            }
            if not approved_groups:
                raise HTTPException(
                    status_code=409,
                    detail="Approve at least one verified incident before building a plan.",
                )

        if (
            not self._demo.checked_in
            or self._demo.people_scored is None
            or self._demo.triage_queue is None
            or self._demo.counts is None
        ):
            raise HTTPException(
                status_code=409,
                detail="Warning and check-in must run before building a plan (POST /api/checkin).",
            )

        res = await plan_response(
            self._data,
            self._group_by_alert,
            approved_groups,
            self._demo.people_scored,
            self._demo.triage_queue,
            self._demo.counts,
            self._demo.current_responders(),
        )
        with self._lock:
            self.plan_result = res
        return res

    def update_plan_step(
        self,
        step_id: str,
        payload: StepDecisionRequest,
    ) -> StepDecisionResponse:
        with self._lock:
            if self.plan_result is None:
                raise HTTPException(
                    status_code=409,
                    detail="Build a response plan first (POST /api/agents/plan).",
                )
            idx = next(
                (i for i, s in enumerate(self.plan_result.steps) if s.step_id == step_id),
                None,
            )
            if idx is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Unknown plan step_id '{step_id}'.",
                )
            target = self.plan_result.steps[idx]
            if target.status == "executed":
                raise HTTPException(
                    status_code=409,
                    detail=f"Plan step '{step_id}' has already been executed.",
                )

            if payload.status == "rejected":
                if payload.unit_id is not None:
                    raise HTTPException(
                        status_code=422,
                        detail="unit_id cannot be set when rejecting a step.",
                    )
                updated_step = target.model_copy(update={"status": "rejected"})
            else:
                effective_unit_id = (
                    payload.unit_id if payload.unit_id is not None else target.unit_id
                )
                # Ensure another already-accepted step does not hold this same road unit
                if effective_unit_id is not None:
                    conflict = next(
                        (
                            s.step_id
                            for s in self.plan_result.steps
                            if s.step_id != step_id
                            and s.status == "accepted"
                            and s.unit_id == effective_unit_id
                        ),
                        None,
                    )
                    if conflict is not None:
                        raise HTTPException(
                            status_code=422,
                            detail=(
                                f"Unit '{effective_unit_id}' is already assigned to accepted "
                                f"step '{conflict}'."
                            ),
                        )

                if payload.unit_id is not None:
                    r_state = RoutingState(
                        graph=self._data.graph,
                        safe_graph=self._data.safe_graph,
                        blocked_edges=self._data.blocked_edges,
                        responders=self._demo.current_responders(),
                        responder_static=self._data.responder_static,
                        person_static=self._data.person_static,
                        facilities=self._data.facilities,
                    )
                    try:
                        disp = plan_dispatch(
                            target.person_id, r_state, unit_id=payload.unit_id
                        )
                    except InvalidUnitError as exc:
                        raise HTTPException(status_code=422, detail=str(exc)) from exc

                    updated_step = PlanStep(
                        step_id=target.step_id,
                        incident_id=target.incident_id,
                        person_id=target.person_id,
                        person_name=target.person_name,
                        action="dispatch_road_unit",
                        unit_id=disp.unit_id,
                        unit_type=disp.unit_type,
                        eta_min=disp.eta_min,
                        eta_total_min=disp.eta_total_min,
                        eta_assumption=disp.eta_assumption,
                        blocked_crossed=disp.blocked_crossed,
                        destination_facility=disp.destination_facility,
                        suggested_boat_unit=None,
                        reason=target.reason,
                        status="accepted",
                    )
                else:
                    updated_step = target.model_copy(update={"status": "accepted"})

            new_steps = list(self.plan_result.steps)
            new_steps[idx] = updated_step
            self.plan_result = self.plan_result.model_copy(update={"steps": new_steps})
            return StepDecisionResponse(step=updated_step, steps=new_steps)

    def execute_accepted_steps(self) -> ExecutePlanResponse:
        with self._lock:
            if self.plan_result is None:
                raise HTTPException(
                    status_code=409,
                    detail="Build a response plan first (POST /api/agents/plan).",
                )
            steps_snapshot = list(self.plan_result.steps)

        # Check every accepted step before dispatching any, so a plan that went out of date
        # (e.g. a unit dispatched manually after the plan was built) never half-executes.
        status_by_unit = {r.unit_id: r.status for r in self._demo.current_responders()}
        stale: list[str] = []
        for step in steps_snapshot:
            if step.status != "accepted" or step.action != "dispatch_road_unit":
                continue
            prior = self._demo.dispatches.get(step.person_id)
            if prior is not None:
                if prior.unit_id != step.unit_id:
                    stale.append(
                        f"{step.step_id}: {step.person_name} was already dispatched "
                        f"({prior.unit_id or 'no road unit'})"
                    )
                continue
            if step.unit_id is not None and status_by_unit.get(step.unit_id) != "AVAILABLE":
                stale.append(f"{step.step_id}: {step.unit_id} is no longer AVAILABLE")
        if stale:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Plan is out of date (" + "; ".join(stale) + "). "
                    "Rebuild the plan before executing."
                ),
            )

        executed_ids: list[str] = []
        dispatches_out: dict[str, DispatchResponse] = {}
        updated_steps: list[PlanStep] = []

        for step in steps_snapshot:
            if step.status != "accepted":
                updated_steps.append(step)
                continue
            if step.action == "monitor":
                executed_ids.append(step.step_id)
                updated_steps.append(step.model_copy(update={"status": "executed"}))
                continue

            disp = self._demo.dispatch(step.person_id, unit_id=step.unit_id)
            dispatches_out[step.person_id] = disp
            executed_ids.append(step.step_id)
            updated_steps.append(step.model_copy(update={"status": "executed"}))

        with self._lock:
            if self.plan_result is not None:
                self.plan_result = self.plan_result.model_copy(
                    update={"steps": updated_steps}
                )

        return ExecutePlanResponse(
            executed_step_ids=executed_ids,
            dispatches=dispatches_out,
            steps=updated_steps,
            responders=self._demo.current_responders(),
        )


def _get_agent_state(request: Request) -> AgentDemoState:
    state: AgentDemoState | None = getattr(request.app.state, "agent_state", None)
    if state is None:
        raise RuntimeError("AgentDemoState was not initialized by application lifespan.")
    return state


@agents_router.get("/status", response_model=AgentStatusResponse)
def get_agents_status(request: Request) -> AgentStatusResponse:
    return _get_agent_state(request).get_status()


@agents_router.post("/verify", response_model=VerifyResponse)
async def post_agents_verify(request: Request) -> VerifyResponse:
    return await _get_agent_state(request).run_verify()


@agents_router.post(
    "/incidents/{alert_id}/decision",
    response_model=IncidentDecisionResponse,
)
def post_incident_decision(
    alert_id: str,
    payload: IncidentDecisionRequest,
    request: Request,
) -> IncidentDecisionResponse:
    return _get_agent_state(request).set_incident_decision(alert_id, payload)


@agents_router.post("/plan", response_model=PlanResponse)
async def post_agents_plan(request: Request) -> PlanResponse:
    return await _get_agent_state(request).run_plan()


@agents_router.post("/plan/steps/{step_id}", response_model=StepDecisionResponse)
def post_plan_step_decision(
    step_id: str,
    payload: StepDecisionRequest,
    request: Request,
) -> StepDecisionResponse:
    return _get_agent_state(request).update_plan_step(step_id, payload)


@agents_router.post("/plan/execute", response_model=ExecutePlanResponse)
def post_plan_execute(request: Request) -> ExecutePlanResponse:
    return _get_agent_state(request).execute_accepted_steps()
