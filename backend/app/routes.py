"""FastAPI routes and thread-safe in-memory operator flow state."""

from __future__ import annotations

import dataclasses
import threading
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import APIRouter, HTTPException, Request

from app.data import PersonRecord, SectorData
from app.router import InvalidUnitError, RoutingState, plan_dispatch
from app.schemas import (
    CheckinChannel,
    CheckinResponse,
    CheckinStatus,
    CitizenStatusRequest,
    CitizenStatusResponse,
    Counts,
    DispatchRequest,
    DispatchResponse,
    Metrics,
    OverlaysInfo,
    Person,
    PersonPublic,
    ResetResponse,
    Responder,
    ResponderStatus,
    ScanResponse,
    SectorResponse,
    TriageItem,
)
from app.triage import run_triage

router = APIRouter(prefix="/api")


@dataclass(frozen=True)
class _PersonOverride:
    """In-memory status override from the simulated citizen phone card."""

    checkin_status: CheckinStatus
    checkin_channel: CheckinChannel
    minutes_silent: int
    signal_lost: bool


def _rank_in_queue(queue: list[TriageItem] | None, person_id: str) -> int | None:
    if queue is None:
        return None
    for idx, item in enumerate(queue):
        if item.person_id == person_id:
            return idx + 1
    return None


class DemoState:
    """Mutable single-operator demo state guarded by a single threading.Lock."""

    def __init__(self, sector_data: SectorData) -> None:
        self._data = sector_data
        self._lock = threading.Lock()
        self.scanned: bool = False
        self.checked_in: bool = False
        self.responder_status: dict[str, ResponderStatus] = {
            r.unit_id: r.status for r in sector_data.responders_initial
        }
        self.dispatches: dict[str, DispatchResponse] = {}
        self.person_overrides: dict[str, _PersonOverride] = {}
        self.people_scored: list[Person] | None = None
        self.triage_queue: list[TriageItem] | None = None
        self.counts: Counts | None = None
        self._reset_hooks: list[Callable[[], None]] = []

    def register_reset_hook(self, hook: Callable[[], None]) -> None:
        with self._lock:
            self._reset_hooks.append(hook)

    def current_responders(self) -> list[Responder]:
        return [
            r.model_copy(update={"status": self.responder_status[r.unit_id]})
            for r in self._data.responders_initial
        ]

    def _run_triage_locked(self) -> tuple[list[Person], list[TriageItem], Counts]:
        effective_people: list[PersonRecord] = []
        signal_lost_ids: set[str] = set()
        for p in self._data.people:
            ov = self.person_overrides.get(p.person_id)
            if ov is None:
                effective_people.append(p)
            else:
                effective_people.append(
                    dataclasses.replace(
                        p,
                        checkin_status=ov.checkin_status,
                        checkin_channel=ov.checkin_channel,
                        minutes_silent=ov.minutes_silent,
                    )
                )
                if ov.signal_lost:
                    signal_lost_ids.add(p.person_id)

        scored, queue, counts = run_triage(
            effective_people,
            self._data.person_static,
            signal_lost_ids=signal_lost_ids,
        )
        self.people_scored = scored
        self.triage_queue = queue
        self.counts = counts
        return scored, queue, counts

    def get_sector(self) -> SectorResponse:
        with self._lock:
            if self.checked_in and self.people_scored is not None:
                people_payload: list[Person | PersonPublic] = list(self.people_scored)
            else:
                people_payload = [
                    PersonPublic(
                        person_id=p.person_id,
                        lat=p.lat,
                        lon=p.lon,
                        position_accuracy_m=p.position_accuracy_m,
                        checkin_status="NOT_ASKED",
                        synthetic=p.synthetic,
                    )
                    for p in self._data.people
                ]
            responders_payload = self.current_responders()

        return SectorResponse(
            sector=self._data.sector,
            people=people_payload,
            responders=responders_payload,
            facilities=self._data.facilities_geojson,
        )

    def mark_scan(self) -> ScanResponse:
        with self._lock:
            self.scanned = True
            metrics = (
                self._data.metrics_base.model_copy(
                    update={"unreachable_high_priority": self.counts.unreachable_high_priority}
                )
                if self.checked_in and self.counts is not None
                else self._data.metrics_base
            )

        return ScanResponse(
            hazard=self._data.hazard_geojson,
            blocked_roads=self._data.blocked_roads_geojson,
            overlays=OverlaysInfo(
                before_url="/static/kherson/s1_before.png",
                after_url="/static/kherson/s1_after.png",
                corners=self._data.sector.overlay_corners,
            ),
            metrics=metrics,
        )

    def run_checkin(self) -> CheckinResponse:
        with self._lock:
            if not self.scanned:
                raise HTTPException(
                    status_code=409,
                    detail="Sector scan must be completed before check-in (POST /api/scan).",
                )
            scored, queue, counts = self._run_triage_locked()
            self.checked_in = True
            metrics: Metrics = self._data.metrics_base.model_copy(
                update={"unreachable_high_priority": counts.unreachable_high_priority}
            )
            return CheckinResponse(
                people=scored,
                triage_queue=queue,
                counts=counts,
                metrics=metrics,
            )

    def update_citizen_status(
        self,
        payload: CitizenStatusRequest,
    ) -> CitizenStatusResponse:
        with self._lock:
            if not self.checked_in:
                raise HTTPException(
                    status_code=409,
                    detail="Send the warning first (POST /api/checkin)",
                )
            if payload.person_id not in self._data.person_static:
                raise HTTPException(
                    status_code=404,
                    detail=f"Unknown person_id '{payload.person_id}'.",
                )

            previous_rank = _rank_in_queue(self.triage_queue, payload.person_id)

            if payload.status == "SIGNAL_LOST":
                # Someone who had replied goes silent now (0 min). Someone who never
                # replied (or whose signal was already lost) keeps their existing
                # silence: losing the signal must not make them look less urgent.
                current = self.person_overrides.get(payload.person_id)
                base = self._data.person_by_id[payload.person_id]
                current_status = current.checkin_status if current else base.checkin_status
                current_silent = current.minutes_silent if current else base.minutes_silent
                self.person_overrides[payload.person_id] = _PersonOverride(
                    checkin_status="NO_RESPONSE",
                    checkin_channel="none",
                    minutes_silent=current_silent if current_status == "NO_RESPONSE" else 0,
                    signal_lost=True,
                )
            else:
                assert payload.channel is not None
                self.person_overrides[payload.person_id] = _PersonOverride(
                    checkin_status=payload.status,
                    checkin_channel=payload.channel,
                    minutes_silent=0,
                    signal_lost=False,
                )

            scored, queue, counts = self._run_triage_locked()
            new_rank = _rank_in_queue(queue, payload.person_id)
            updated_person = next(p for p in scored if p.person_id == payload.person_id)
            metrics: Metrics = self._data.metrics_base.model_copy(
                update={"unreachable_high_priority": counts.unreachable_high_priority}
            )

            return CitizenStatusResponse(
                person=updated_person,
                triage_queue=queue,
                counts=counts,
                metrics=metrics,
                previous_rank=previous_rank,
                new_rank=new_rank,
            )

    def dispatch(self, person_id: str, unit_id: str | None = None) -> DispatchResponse:
        with self._lock:
            if not self.checked_in:
                raise HTTPException(
                    status_code=409,
                    detail="Warning and check-in must run before dispatch (POST /api/checkin).",
                )
            if person_id not in self._data.person_static:
                raise HTTPException(
                    status_code=404,
                    detail=f"Unknown person_id '{person_id}'.",
                )
            if person_id in self.dispatches and (
                unit_id is None or self.dispatches[person_id].unit_id == unit_id
            ):
                return self.dispatches[person_id]

            r_state = RoutingState(
                graph=self._data.graph,
                safe_graph=self._data.safe_graph,
                blocked_edges=self._data.blocked_edges,
                responders=self.current_responders(),
                responder_static=self._data.responder_static,
                person_static=self._data.person_static,
                facilities=self._data.facilities,
            )
            try:
                result = plan_dispatch(person_id, r_state, unit_id=unit_id)
            except InvalidUnitError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if result.green_route is not None and result.unit_id is not None:
                self.responder_status[result.unit_id] = "DISPATCHED"
            self.dispatches[person_id] = result
            return result

    def reset(self) -> ResetResponse:
        with self._lock:
            self.scanned = False
            self.checked_in = False
            self.responder_status = {
                r.unit_id: r.status for r in self._data.responders_initial
            }
            self.dispatches.clear()
            self.person_overrides.clear()
            self.people_scored = None
            self.triage_queue = None
            self.counts = None
            hooks = list(self._reset_hooks)
        for hook in hooks:
            hook()
        return ResetResponse(ok=True)


def _get_demo_state(request: Request) -> DemoState:
    state: DemoState | None = getattr(request.app.state, "demo_state", None)
    if state is None:
        raise RuntimeError("SectorData was not initialized by application lifespan.")
    return state


@router.get("/sector/kherson", response_model=SectorResponse)
def get_kherson_sector(request: Request) -> SectorResponse:
    return _get_demo_state(request).get_sector()


@router.post("/scan", response_model=ScanResponse)
def post_scan(request: Request) -> ScanResponse:
    return _get_demo_state(request).mark_scan()


@router.post("/checkin", response_model=CheckinResponse)
def post_checkin(request: Request) -> CheckinResponse:
    return _get_demo_state(request).run_checkin()


@router.post("/citizen-status", response_model=CitizenStatusResponse)
def post_citizen_status(
    payload: CitizenStatusRequest,
    request: Request,
) -> CitizenStatusResponse:
    return _get_demo_state(request).update_citizen_status(payload)


@router.post("/dispatch", response_model=DispatchResponse)
def post_dispatch(payload: DispatchRequest, request: Request) -> DispatchResponse:
    return _get_demo_state(request).dispatch(payload.person_id)


@router.post("/reset", response_model=ResetResponse)
def post_reset(request: Request) -> ResetResponse:
    return _get_demo_state(request).reset()
