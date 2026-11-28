"""Tests for POST /api/citizen-status live re-scoring, overrides, and hero dominance."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.data import SectorData
from app.main import app


def _setup_checked_in(client: TestClient) -> dict:
    assert client.post("/api/reset").status_code == 200
    assert client.post("/api/scan").status_code == 200
    r_chk = client.post("/api/checkin")
    assert r_chk.status_code == 200
    return r_chk.json()


def test_citizen_status_guards_and_validation() -> None:
    with TestClient(app) as client:
        client.post("/api/reset")

        # 1. Calling before check-in -> 409 (both before scan and after scan)
        r_idle = client.post(
            "/api/citizen-status",
            json={"person_id": "P-001", "status": "NEED_HELP", "channel": "kineis"},
        )
        assert r_idle.status_code == 409

        client.post("/api/scan")
        r_pre_checkin = client.post(
            "/api/citizen-status",
            json={"person_id": "P-001", "status": "NEED_HELP", "channel": "kineis"},
        )
        assert r_pre_checkin.status_code == 409

        client.post("/api/checkin")

        # Unknown person -> 404
        r_unknown = client.post(
            "/api/citizen-status",
            json={"person_id": "P-999", "status": "NEED_HELP", "channel": "kineis"},
        )
        assert r_unknown.status_code == 404

        # Validation -> 422: SAFE without a channel
        r_safe_no_ch = client.post(
            "/api/citizen-status",
            json={"person_id": "P-001", "status": "SAFE"},
        )
        assert r_safe_no_ch.status_code == 422

        # Validation -> 422: SIGNAL_LOST with a channel
        r_lost_with_ch = client.post(
            "/api/citizen-status",
            json={"person_id": "P-001", "status": "SIGNAL_LOST", "channel": "cell_sms"},
        )
        assert r_lost_with_ch.status_code == 422

        # Validation -> 422: status "NO_RESPONSE"
        r_bad_status = client.post(
            "/api/citizen-status",
            json={"person_id": "P-001", "status": "NO_RESPONSE", "channel": "cell_sms"},
        )
        assert r_bad_status.status_code == 422

        # Validation -> 422: channel "none" for SAFE
        r_none_ch = client.post(
            "/api/citizen-status",
            json={"person_id": "P-001", "status": "SAFE", "channel": "none"},
        )
        assert r_none_ch.status_code == 422


def test_in_zone_safe_person_transitions_and_counts(sector_data: SectorData) -> None:
    # Look up an in-zone SAFE person dynamically from SectorData (prefer P-008 if it matches)
    candidates = [
        p.person_id
        for p in sector_data.people
        if sector_data.person_static[p.person_id].in_zone and p.checkin_status == "SAFE"
    ]
    assert len(candidates) > 0
    target_id = "P-008" if "P-008" in candidates else candidates[0]

    with TestClient(app) as client:
        chk = _setup_checked_in(client)
        assert all(item["person_id"] != target_id for item in chk["triage_queue"])

        # 2. NEED_HELP / kineis -> enters queue with need_help reason (value 1, contribution 1.0)
        r_help = client.post(
            "/api/citizen-status",
            json={"person_id": target_id, "status": "NEED_HELP", "channel": "kineis"},
        )
        assert r_help.status_code == 200
        help_body = r_help.json()
        assert help_body["previous_rank"] is None
        assert help_body["new_rank"] is not None
        assert help_body["person"]["person_id"] == target_id
        assert help_body["person"]["checkin_status"] == "NEED_HELP"
        assert help_body["person"]["checkin_channel"] == "kineis"
        assert help_body["person"]["minutes_silent"] == 0
        assert help_body["person"]["signal_lost"] is False

        q_entry = help_body["triage_queue"][help_body["new_rank"] - 1]
        assert q_entry["person_id"] == target_id
        assert q_entry["uncertainty"] == "LOW"
        assert q_entry["signal_lost"] is False
        need_help_reason = next(r for r in q_entry["reasons"] if r["factor"] == "need_help")
        assert need_help_reason["value"] == 1.0
        assert need_help_reason["contribution"] == 1.0

        counts = help_body["counts"]
        assert (
            counts["safe_confirmed"]
            + counts["unreachable_high_priority"]
            + counts["at_risk_reachable"]
            == counts["total"]
        )
        assert help_body["metrics"]["unreachable_high_priority"] == counts["unreachable_high_priority"]

        # 3. Same person -> SIGNAL_LOST: NO_RESPONSE, signal_lost=True, uncertainty="HIGH", channel="none"
        prev_rank_expected = help_body["new_rank"]
        r_lost = client.post(
            "/api/citizen-status",
            json={"person_id": target_id, "status": "SIGNAL_LOST"},
        )
        assert r_lost.status_code == 200
        lost_body = r_lost.json()
        assert lost_body["previous_rank"] == prev_rank_expected
        assert lost_body["new_rank"] is not None
        assert lost_body["person"]["checkin_status"] == "NO_RESPONSE"
        assert lost_body["person"]["checkin_channel"] == "none"
        assert lost_body["person"]["minutes_silent"] == 0
        assert lost_body["person"]["signal_lost"] is True

        lost_q_entry = lost_body["triage_queue"][lost_body["new_rank"] - 1]
        assert lost_q_entry["person_id"] == target_id
        assert lost_q_entry["uncertainty"] == "HIGH"
        assert lost_q_entry["signal_lost"] is True
        assert lost_q_entry["checkin_channel"] == "none"

        counts_lost = lost_body["counts"]
        assert (
            counts_lost["safe_confirmed"]
            + counts_lost["unreachable_high_priority"]
            + counts_lost["at_risk_reachable"]
            == counts_lost["total"]
        )

        # 4. Same person -> SAFE / cell_sms: removed from queue (new_rank is None)
        r_safe = client.post(
            "/api/citizen-status",
            json={"person_id": target_id, "status": "SAFE", "channel": "cell_sms"},
        )
        assert r_safe.status_code == 200
        safe_body = r_safe.json()
        assert safe_body["previous_rank"] == lost_body["new_rank"]
        assert safe_body["new_rank"] is None
        assert safe_body["person"]["checkin_status"] == "SAFE"
        assert safe_body["person"]["checkin_channel"] == "cell_sms"
        assert safe_body["person"]["signal_lost"] is False
        assert safe_body["person"]["triage_status"] == "SAFE_CONFIRMED"
        assert all(item["person_id"] != target_id for item in safe_body["triage_queue"])

        counts_safe = safe_body["counts"]
        assert (
            counts_safe["safe_confirmed"]
            + counts_safe["unreachable_high_priority"]
            + counts_safe["at_risk_reachable"]
            == counts_safe["total"]
        )


def test_hero_stays_first_when_all_other_in_zone_people_request_help(
    sector_data: SectorData,
) -> None:
    with TestClient(app) as client:
        _setup_checked_in(client)

        other_in_zone_ids = [
            p.person_id
            for p in sector_data.people
            if p.person_id != "P-001" and sector_data.person_static[p.person_id].in_zone
        ]
        assert len(other_in_zone_ids) > 0

        last_resp = None
        for pid in other_in_zone_ids:
            r = client.post(
                "/api/citizen-status",
                json={"person_id": pid, "status": "NEED_HELP", "channel": "kineis"},
            )
            assert r.status_code == 200
            last_resp = r.json()

        assert last_resp is not None
        top = last_resp["triage_queue"][0]
        assert top["person_id"] == "P-001"
        assert top["score"] == 0.964


def test_override_persistence_across_sector_and_checkin_and_cleared_on_reset(
    sector_data: SectorData,
) -> None:
    target_id = next(
        p.person_id
        for p in sector_data.people
        if sector_data.person_static[p.person_id].in_zone and p.checkin_status == "SAFE"
    )
    original_status = sector_data.person_by_id[target_id].checkin_status

    with TestClient(app) as client:
        _setup_checked_in(client)

        r_upd = client.post(
            "/api/citizen-status",
            json={"person_id": target_id, "status": "NEED_HELP", "channel": "warden"},
        )
        assert r_upd.status_code == 200

        # GET /api/sector/kherson reflects the override
        sec_people = {
            p["person_id"]: p for p in client.get("/api/sector/kherson").json()["people"]
        }
        assert sec_people[target_id]["checkin_status"] == "NEED_HELP"
        assert sec_people[target_id]["checkin_channel"] == "warden"

        # Re-running POST /api/checkin keeps the override
        re_chk = client.post("/api/checkin").json()
        re_chk_people = {p["person_id"]: p for p in re_chk["people"]}
        assert re_chk_people[target_id]["checkin_status"] == "NEED_HELP"
        assert any(item["person_id"] == target_id for item in re_chk["triage_queue"])

        # POST /api/reset then a new scan + check-in clears the override
        assert client.post("/api/reset").status_code == 200
        assert client.post("/api/scan").status_code == 200
        fresh_chk = client.post("/api/checkin").json()
        fresh_people = {p["person_id"]: p for p in fresh_chk["people"]}
        assert fresh_people[target_id]["checkin_status"] == original_status
        assert all(item["person_id"] != target_id for item in fresh_chk["triage_queue"])


def test_dispatch_unaffected_by_citizen_status_updates(sector_data: SectorData) -> None:
    other_id = next(
        p.person_id
        for p in sector_data.people
        if p.person_id != "P-001"
        and sector_data.person_static[p.person_id].in_zone
        and p.checkin_status == "SAFE"
    )

    with TestClient(app) as client:
        _setup_checked_in(client)

        # Dispatch hero first
        disp_before = client.post("/api/dispatch", json={"person_id": "P-001"}).json()
        assert disp_before["unit_id"] == "R-06"

        # Update both another person and P-001 herself
        assert (
            client.post(
                "/api/citizen-status",
                json={"person_id": other_id, "status": "NEED_HELP", "channel": "kineis"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/citizen-status",
                json={"person_id": "P-001", "status": "SAFE", "channel": "warden"},
            ).status_code
            == 200
        )

        # Existing dispatch is preserved and R-06 remains DISPATCHED
        disp_after = client.post("/api/dispatch", json={"person_id": "P-001"}).json()
        assert disp_after == disp_before
        responders = {
            r["unit_id"]: r["status"] for r in client.get("/api/sector/kherson").json()["responders"]
        }
        assert responders["R-06"] == "DISPATCHED"

        # New dispatch for the newly queued person still works
        disp_other = client.post("/api/dispatch", json={"person_id": other_id})
        assert disp_other.status_code == 200
        assert disp_other.json()["unit_id"] != "R-06"

        # Out-of-zone person stays SAFE_CONFIRMED and out of queue even when NEED_HELP
        out_id = next(
            p.person_id
            for p in sector_data.people
            if not sector_data.person_static[p.person_id].in_zone
        )
        r_out = client.post(
            "/api/citizen-status",
            json={"person_id": out_id, "status": "NEED_HELP", "channel": "cell_sms"},
        )
        assert r_out.status_code == 200
        out_body = r_out.json()
        assert out_body["previous_rank"] is None
        assert out_body["new_rank"] is None
        assert out_body["person"]["in_zone"] is False
        assert out_body["person"]["triage_status"] == "SAFE_CONFIRMED"
        assert all(item["person_id"] != out_id for item in out_body["triage_queue"])

        client.post("/api/reset")


def test_signal_lost_keeps_existing_silence_for_people_who_never_replied() -> None:
    with TestClient(app) as client:
        checkin = _setup_checked_in(client)
        hero_before = next(i for i in checkin["triage_queue"] if i["person_id"] == "P-001")

        # P-001 never replied (silent 22 min): signal lost must keep her 22 min of silence.
        r = client.post("/api/citizen-status", json={"person_id": "P-001", "status": "SIGNAL_LOST"})
        assert r.status_code == 200
        body = r.json()
        assert body["person"]["signal_lost"] is True
        assert body["person"]["minutes_silent"] == hero_before["minutes_silent"]
        assert body["triage_queue"][0]["person_id"] == "P-001"
        assert body["triage_queue"][0]["score"] == hero_before["score"]

        # A person who had replied goes silent "just now": 0 min.
        r_help = client.post(
            "/api/citizen-status",
            json={"person_id": "P-008", "status": "NEED_HELP", "channel": "kineis"},
        )
        assert r_help.status_code == 200
        r_lost = client.post("/api/citizen-status", json={"person_id": "P-008", "status": "SIGNAL_LOST"})
        assert r_lost.json()["person"]["minutes_silent"] == 0
