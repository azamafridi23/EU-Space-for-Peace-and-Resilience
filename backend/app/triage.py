"""Pure, rule-based explainable priority scoring and rescue queue construction."""

from __future__ import annotations

import math
from collections.abc import Set as AbstractSet
from typing import Sequence

from app.data import PersonRecord, PersonStatic
from app.schemas import (
    Counts,
    FactorName,
    Person,
    Reason,
    TriageItem,
    TriageStatus,
    UncertaintyLevel,
)

VULNERABILITY_WEIGHTS: dict[str, float] = {
    "wheelchair": 1.0,
    "oxygen_dependent": 1.0,
    "dialysis": 0.9,
    "elderly": 0.6,
    "child_care": 0.5,
    "lives_alone": 0.4,
    "aid_worker": 0.3,
}

FACTOR_WEIGHTS: dict[FactorName, float] = {
    "hazard": 1.5,
    "vulnerability": 1.5,
    "silence": 1.0,
    "no_reply": 1.0,
    "need_help": 1.0,
    "survivability_gap": 2.0,
}

SCORE_BIAS: float = -3.0

_FACTOR_ORDER: tuple[FactorName, ...] = (
    "survivability_gap",
    "hazard",
    "vulnerability",
    "need_help",
    "no_reply",
    "silence",
)


def sigmoid(x: float) -> float:
    if x >= 0.0:
        return 1.0 / (1.0 + math.exp(-x))
    ez = math.exp(x)
    return ez / (1.0 + ez)


def evaluate_person(
    person: PersonRecord,
    static: PersonStatic,
    *,
    signal_lost: bool = False,
) -> tuple[Person, TriageItem | None]:
    """Compute a resident's explainable priority score, triage status, and queue item."""
    hazard_val = static.hazard_factor
    vuln_val = max(
        (VULNERABILITY_WEIGHTS[tag] for tag in person.vulnerability_tags),
        default=0.0,
    )
    silence_val = min(max(person.minutes_silent, 0) / 30.0, 1.0)
    no_reply_val = 1.0 if person.checkin_status == "NO_RESPONSE" else 0.0
    need_help_val = 1.0 if person.checkin_status == "NEED_HELP" else 0.0
    surv_gap_val = 1.0 if static.t_evacuate_min > static.t_impact_min else 0.0

    raw_factors: dict[FactorName, float] = {
        "hazard": hazard_val,
        "vulnerability": vuln_val,
        "silence": silence_val,
        "no_reply": no_reply_val,
        "need_help": need_help_val,
        "survivability_gap": surv_gap_val,
    }

    logit = (
        sum(FACTOR_WEIGHTS[name] * raw_factors[name] for name in _FACTOR_ORDER) + SCORE_BIAS
    )
    score = round(sigmoid(logit), 3)

    reasons = [
        Reason(
            factor=name,
            value=round(raw_factors[name], 3),
            contribution=round(FACTOR_WEIGHTS[name] * raw_factors[name], 3),
        )
        for name in _FACTOR_ORDER
    ]
    reasons.sort(key=lambda r: (-r.contribution, _FACTOR_ORDER.index(r.factor)))

    if person.checkin_status == "SAFE" or not static.in_zone:
        status: TriageStatus = "SAFE_CONFIRMED"
    elif (
        static.in_zone
        and person.checkin_status == "NO_RESPONSE"
        and (score >= 0.7 or surv_gap_val == 1.0)
    ):
        status = "UNREACHABLE_HIGH_PRIORITY"
    else:
        status = "AT_RISK_REACHABLE"

    uncertainty: UncertaintyLevel = "HIGH" if person.checkin_status == "NO_RESPONSE" else "LOW"

    full_person = Person(
        person_id=person.person_id,
        name=person.name,
        age=person.age,
        vulnerability_tags=list(person.vulnerability_tags),
        walking_speed_mps=person.walking_speed_mps,
        lat=person.lat,
        lon=person.lon,
        position_accuracy_m=person.position_accuracy_m,
        checkin_status=person.checkin_status,
        checkin_channel=person.checkin_channel,
        minutes_silent=person.minutes_silent,
        signal_lost=signal_lost,
        synthetic=person.synthetic,
        triage_status=status,
        in_zone=static.in_zone,
        score=score,
    )

    if not static.in_zone or status == "SAFE_CONFIRMED":
        return full_person, None

    assert static.hazard_evidence is not None
    queue_item = TriageItem(
        person_id=person.person_id,
        name=person.name,
        age=person.age,
        vulnerability_tags=list(person.vulnerability_tags),
        score=score,
        status=status,
        uncertainty=uncertainty,
        reasons=reasons,
        t_evacuate_min=static.t_evacuate_min,
        t_impact_min=static.t_impact_min,
        minutes_silent=person.minutes_silent,
        checkin_channel=person.checkin_channel,
        checkin_status=person.checkin_status,
        signal_lost=signal_lost,
        lat=person.lat,
        lon=person.lon,
        hazard_evidence=static.hazard_evidence,
    )
    return full_person, queue_item


def run_triage(
    people: Sequence[PersonRecord],
    static_by_id: dict[str, PersonStatic],
    signal_lost_ids: AbstractSet[str] = frozenset(),
) -> tuple[list[Person], list[TriageItem], Counts]:
    """Score all residents, build the sorted rescue queue, and compute summary counts."""
    scored_people: list[Person] = []
    queue: list[TriageItem] = []

    for p in people:
        full_p, q_item = evaluate_person(
            p,
            static_by_id[p.person_id],
            signal_lost=(p.person_id in signal_lost_ids),
        )
        scored_people.append(full_p)
        if q_item is not None:
            queue.append(q_item)

    queue.sort(
        key=lambda item: (
            -item.score,
            0 if item.checkin_status == "NEED_HELP" else 1,
            item.person_id,
        )
    )

    counts = Counts(
        total=len(scored_people),
        in_zone=sum(1 for p in scored_people if p.in_zone),
        safe_confirmed=sum(1 for p in scored_people if p.triage_status == "SAFE_CONFIRMED"),
        need_help=sum(1 for p in scored_people if p.checkin_status == "NEED_HELP"),
        no_response=sum(1 for p in scored_people if p.checkin_status == "NO_RESPONSE"),
        unreachable_high_priority=sum(
            1 for p in scored_people if p.triage_status == "UNREACHABLE_HIGH_PRIORITY"
        ),
        at_risk_reachable=sum(
            1 for p in scored_people if p.triage_status == "AT_RISK_REACHABLE"
        ),
    )
    return scored_people, queue, counts
