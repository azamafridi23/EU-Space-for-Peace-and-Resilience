"""Unit and data-driven tests for explainable triage scoring (backend/app/triage.py)."""

from __future__ import annotations

import math
from pathlib import Path

import rasterio
import rasterio.transform as rt

from app.data import PersonRecord, PersonStatic, SectorData
from app.triage import FACTOR_WEIGHTS, SCORE_BIAS, evaluate_person, run_triage, sigmoid

KHERSON_DIR = Path(__file__).resolve().parent.parent / "data" / "kherson"


def test_hero_ranks_first_with_expected_attributes(sector_data: SectorData) -> None:
    scored_people, queue, _ = run_triage(sector_data.people, sector_data.person_static)
    assert len(scored_people) == 150
    assert len(queue) > 0

    hero_item = queue[0]
    assert hero_item.person_id == "P-001"
    assert hero_item.name == "Olena Koval"
    assert hero_item.status == "UNREACHABLE_HIGH_PRIORITY"
    assert hero_item.uncertainty == "HIGH"

    reason_by_factor = {r.factor: r for r in hero_item.reasons}
    assert reason_by_factor["survivability_gap"].value == 1.0
    assert reason_by_factor["vulnerability"].value == 1.0
    assert reason_by_factor["no_reply"].value == 1.0

    hero_rec = sector_data.person_by_id["P-001"]
    with (
        rasterio.open(KHERSON_DIR / "t_impact.tif") as t_src,
        rasterio.open(KHERSON_DIR / "evac_dist_m.tif") as e_src,
    ):
        r_px, c_px = rt.rowcol(t_src.transform, hero_rec.lon, hero_rec.lat)
        expected_t_impact = round(float(t_src.read(1)[r_px, c_px]), 1)
        expected_t_evac = round(
            float(e_src.read(1)[r_px, c_px]) / hero_rec.walking_speed_mps / 60.0, 1
        )
    assert hero_item.t_impact_min == expected_t_impact
    assert hero_item.t_evacuate_min == expected_t_evac
    assert hero_item.t_evacuate_min > hero_item.t_impact_min


def test_queue_membership_reasons_logit_and_counts(sector_data: SectorData) -> None:
    scored_people, queue, counts = run_triage(sector_data.people, sector_data.person_static)
    person_map = {p.person_id: p for p in scored_people}

    for item in queue:
        assert item.status != "SAFE_CONFIRMED"
        assert person_map[item.person_id].in_zone is True
        assert {r.factor for r in item.reasons} == set(FACTOR_WEIGHTS.keys())
        contribs = [r.contribution for r in item.reasons]
        assert contribs == sorted(contribs, reverse=True)

        reconstructed_logit = sum(contribs) + SCORE_BIAS
        assert abs(sigmoid(reconstructed_logit) - item.score) <= 0.002
        if 0.0 < item.score < 1.0:
            logit_of_score = math.log(item.score / (1.0 - item.score))
            assert abs(reconstructed_logit - logit_of_score) <= 0.06

    assert counts.total == 150
    assert (
        counts.safe_confirmed + counts.unreachable_high_priority + counts.at_risk_reachable
        == counts.total
    )
    assert counts.unreachable_high_priority + counts.at_risk_reachable == len(queue)
    assert counts.in_zone == sum(1 for p in scored_people if p.in_zone)
    assert counts.need_help == sum(1 for p in scored_people if p.checkin_status == "NEED_HELP")
    assert counts.no_response == sum(1 for p in scored_people if p.checkin_status == "NO_RESPONSE")


def test_hand_built_tie_break_and_status_branches() -> None:
    # 1a. Same person: NEED_HELP vs NO_RESPONSE with 0 min silent -> equal score, NEED_HELP ranks first.
    static_a = PersonStatic(
        person_id="P-B",
        in_zone=True,
        hazard_evidence="terrain",
        hazard_factor=0.7,
        t_impact_min=40.0,
        t_evacuate_min=20.0,
        node_id=1,
        snap_m=5.0,
        utm_x=0.0,
        utm_y=0.0,
    )
    static_b = PersonStatic(
        person_id="P-A",
        in_zone=True,
        hazard_evidence="terrain",
        hazard_factor=0.7,
        t_impact_min=40.0,
        t_evacuate_min=20.0,
        node_id=1,
        snap_m=5.0,
        utm_x=0.0,
        utm_y=0.0,
    )
    p_no_resp = PersonRecord(
        person_id="P-A",
        name="Silent Resident",
        age=75,
        vulnerability_tags=("wheelchair",),
        walking_speed_mps=0.5,
        lat=46.61,
        lon=32.58,
        position_accuracy_m=5.0,
        checkin_status="NO_RESPONSE",
        checkin_channel="none",
        minutes_silent=0,
        synthetic=True,
    )
    p_need_help = PersonRecord(
        person_id="P-B",
        name="Replied Resident",
        age=75,
        vulnerability_tags=("wheelchair",),
        walking_speed_mps=0.5,
        lat=46.61,
        lon=32.58,
        position_accuracy_m=5.0,
        checkin_status="NEED_HELP",
        checkin_channel="cell_sms",
        minutes_silent=0,
        synthetic=True,
    )
    _, queue, _ = run_triage([p_no_resp, p_need_help], {"P-A": static_b, "P-B": static_a})
    assert len(queue) == 2
    assert queue[0].score == queue[1].score
    assert queue[0].person_id == "P-B"

    # 1b. Same in-zone person: NEED_HELP scores strictly above SAFE.
    p_safe_same = PersonRecord(
        person_id="P-B",
        name="Replied Resident",
        age=75,
        vulnerability_tags=("wheelchair",),
        walking_speed_mps=0.5,
        lat=46.61,
        lon=32.58,
        position_accuracy_m=5.0,
        checkin_status="SAFE",
        checkin_channel="cell_sms",
        minutes_silent=0,
        synthetic=True,
    )
    full_help, q_help = evaluate_person(p_need_help, static_a)
    full_safe, q_safe = evaluate_person(p_safe_same, static_a)
    assert full_help.score > full_safe.score
    assert q_help is not None
    assert any(r.factor == "need_help" and r.contribution == 1.0 for r in q_help.reasons)
    assert full_safe.triage_status == "SAFE_CONFIRMED"
    assert q_safe is None

    # 2. Out-of-zone -> SAFE_CONFIRMED and excluded from queue even if NEED_HELP.
    out_static = PersonStatic(
        person_id="P-OUT",
        in_zone=False,
        hazard_evidence=None,
        hazard_factor=0.0,
        t_impact_min=10.0,
        t_evacuate_min=0.0,
        node_id=1,
        snap_m=5.0,
        utm_x=0.0,
        utm_y=0.0,
    )
    out_person = PersonRecord(
        person_id="P-OUT",
        name="Outside Zone",
        age=80,
        vulnerability_tags=("wheelchair",),
        walking_speed_mps=0.5,
        lat=46.66,
        lon=32.64,
        position_accuracy_m=4.0,
        checkin_status="NEED_HELP",
        checkin_channel="cell_sms",
        minutes_silent=0,
        synthetic=True,
    )
    full_out, q_out = evaluate_person(out_person, out_static)
    assert full_out.triage_status == "SAFE_CONFIRMED"
    assert q_out is None

    # 3a. UNREACHABLE_HIGH_PRIORITY via score >= 0.7 WITHOUT survivability gap.
    high_score_no_gap_static = PersonStatic(
        person_id="P-HS",
        in_zone=True,
        hazard_evidence="radar",
        hazard_factor=1.0,
        t_impact_min=50.0,
        t_evacuate_min=20.0,
        node_id=1,
        snap_m=5.0,
        utm_x=0.0,
        utm_y=0.0,
    )
    high_score_no_gap_person = PersonRecord(
        person_id="P-HS",
        name="High Score No Gap",
        age=76,
        vulnerability_tags=("oxygen_dependent",),
        walking_speed_mps=0.6,
        lat=46.61,
        lon=32.58,
        position_accuracy_m=5.0,
        checkin_status="NO_RESPONSE",
        checkin_channel="none",
        minutes_silent=25,
        synthetic=True,
    )
    full_hs, q_hs = evaluate_person(high_score_no_gap_person, high_score_no_gap_static)
    assert q_hs is not None
    assert full_hs.score >= 0.7
    assert any(r.factor == "survivability_gap" and r.value == 0.0 for r in q_hs.reasons)
    assert full_hs.triage_status == "UNREACHABLE_HIGH_PRIORITY"

    # 3b. UNREACHABLE_HIGH_PRIORITY via survivability gap WITH score < 0.7.
    gap_low_score_static = PersonStatic(
        person_id="P-GAP",
        in_zone=True,
        hazard_evidence="near_zone",
        hazard_factor=0.4,
        t_impact_min=10.0,
        t_evacuate_min=25.0,
        node_id=1,
        snap_m=5.0,
        utm_x=0.0,
        utm_y=0.0,
    )
    gap_low_score_person = PersonRecord(
        person_id="P-GAP",
        name="Gap Low Score",
        age=35,
        vulnerability_tags=(),
        walking_speed_mps=1.2,
        lat=46.61,
        lon=32.58,
        position_accuracy_m=5.0,
        checkin_status="NO_RESPONSE",
        checkin_channel="none",
        minutes_silent=0,
        synthetic=True,
    )
    full_gap, q_gap = evaluate_person(gap_low_score_person, gap_low_score_static)
    assert q_gap is not None
    assert full_gap.score < 0.7
    assert full_gap.triage_status == "UNREACHABLE_HIGH_PRIORITY"
