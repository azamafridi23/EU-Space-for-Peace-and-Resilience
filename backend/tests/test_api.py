"""End-to-end API flow, privacy gate, order guards, and reset tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.data import load_sector_data
from app.main import app


def test_order_guards_409_and_unknown_person_404() -> None:
    with TestClient(app) as client:
        client.post("/api/reset")

        # Check-in before scan -> 409
        r_checkin_early = client.post("/api/checkin")
        assert r_checkin_early.status_code == 409

        # Dispatch before scan/check-in -> 409
        r_disp_early = client.post("/api/dispatch", json={"person_id": "P-001"})
        assert r_disp_early.status_code == 409

        # Scan succeeds, but dispatch before check-in still -> 409
        r_scan = client.post("/api/scan")
        assert r_scan.status_code == 200
        r_disp_pre_checkin = client.post("/api/dispatch", json={"person_id": "P-001"})
        assert r_disp_pre_checkin.status_code == 409

        # Check-in succeeds; unknown person -> 404
        r_checkin = client.post("/api/checkin")
        assert r_checkin.status_code == 200
        r_unknown = client.post("/api/dispatch", json={"person_id": "P-999"})
        assert r_unknown.status_code == 404


def test_full_operator_flow_idempotency_reset_and_static_overlay() -> None:
    with TestClient(app) as client:
        client.post("/api/reset")

        # Step 1: Warning / sector load (GDPR gate: positions only, no name, all NOT_ASKED)
        r_sec = client.get("/api/sector/kherson")
        assert r_sec.status_code == 200
        sec_body = r_sec.json()
        assert sec_body["sector"]["sector_id"] == "kherson"
        assert len(sec_body["people"]) == 150
        assert all("name" not in p for p in sec_body["people"])
        assert all(p["checkin_status"] == "NOT_ASKED" for p in sec_body["people"])
        assert all(r["status"] == "AVAILABLE" for r in sec_body["responders"])

        # GET /api/sector/kherson never mutates state (check-in still 409)
        assert client.post("/api/checkin").status_code == 409

        # Step 2: Scan & Verify Sector
        r_scan = client.post("/api/scan")
        assert r_scan.status_code == 200
        scan_body = r_scan.json()
        assert scan_body["overlays"]["after_url"] == "/static/kherson/s1_after.png"
        assert scan_body["metrics"]["unreachable_high_priority"] is None

        # Static overlay PNG is served
        r_png = client.get(scan_body["overlays"]["after_url"])
        assert r_png.status_code == 200
        assert r_png.headers["content-type"].startswith("image/png")

        # Step 3: Check-in & Triage
        r_chk = client.post("/api/checkin")
        assert r_chk.status_code == 200
        chk_body = r_chk.json()
        assert chk_body["triage_queue"][0]["person_id"] == "P-001"
        assert (
            chk_body["metrics"]["unreachable_high_priority"]
            == chk_body["counts"]["unreachable_high_priority"]
        )

        # After check-in, GET /api/sector/kherson unlocks full person records
        r_sec_after = client.get("/api/sector/kherson")
        assert r_sec_after.status_code == 200
        assert all("name" in p and "triage_status" in p for p in r_sec_after.json()["people"])

        # Step 4: Dispatch (and verify idempotency on repeat call)
        r_disp1 = client.post("/api/dispatch", json={"person_id": "P-001"})
        assert r_disp1.status_code == 200
        disp1 = r_disp1.json()
        assert disp1["unit_id"] == "R-06"
        assert disp1["green_route"] is not None

        r_disp2 = client.post("/api/dispatch", json={"person_id": "P-001"})
        assert r_disp2.status_code == 200
        assert r_disp2.json() == disp1

        # Dispatched unit shows DISPATCHED in sector response; others remain AVAILABLE
        resp_by_id = {
            r["unit_id"]: r["status"] for r in client.get("/api/sector/kherson").json()["responders"]
        }
        assert resp_by_id["R-06"] == "DISPATCHED"
        assert sum(1 for st in resp_by_id.values() if st == "DISPATCHED") == 1

        # Step 5: Reset restores clean IDLE state
        r_reset = client.post("/api/reset")
        assert r_reset.status_code == 200
        assert r_reset.json() == {"ok": True}

        reset_sec = client.get("/api/sector/kherson").json()
        assert all(r["status"] == "AVAILABLE" for r in reset_sec["responders"])
        assert all(
            "name" not in p and p["checkin_status"] == "NOT_ASKED" for p in reset_sec["people"]
        )
        assert client.post("/api/checkin").status_code == 409


def test_missing_sector_file_fails_startup_with_filename(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="s1_before.png"):
        load_sector_data(tmp_path)
