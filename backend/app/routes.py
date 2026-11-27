"""FastAPI routes and thread-safe in-memory operator flow state."""

from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException, Request

from app.data import SectorData
from app.router import RoutingState, plan_dispatch
from app.schemas import (
    CheckinResponse,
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
        self.people_scored: list[Person] | None = None
        self.triage_queue: list[TriageItem] | None = None
        self.counts: Counts | None = None

    def current_responders(self) -> list[Responder]:
        return [
            r.model_copy(update={"status": self.responder_status[r.unit_id]})
            for r in self._data.responders_initial
        ]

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
            scored, queue, counts = run_triage(self._data.people, self._data.person_static)
            self.checked_in = True
            self.people_scored = scored
            self.triage_queue = queue
            self.counts = counts
            metrics: Metrics = self._data.metrics_base.model_copy(
                update={"unreachable_high_priority": counts.unreachable_high_priority}
            )
            return CheckinResponse(
                people=scored,
                triage_queue=queue,
                counts=counts,
                metrics=metrics,
            )

    def dispatch(self, person_id: str) -> DispatchResponse:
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
            if person_id in self.dispatches:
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
            result = plan_dispatch(person_id, r_state)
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
            self.people_scored = None
            self.triage_queue = None
            self.counts = None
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


@router.post("/dispatch", response_model=DispatchResponse)
def post_dispatch(payload: DispatchRequest, request: Request) -> DispatchResponse:
    return _get_demo_state(request).dispatch(payload.person_id)


@router.post("/reset", response_model=ResetResponse)
def post_reset(request: Request) -> ResetResponse:
    return _get_demo_state(request).reset()
