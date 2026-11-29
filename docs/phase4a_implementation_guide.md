# Phase 4a Implementation Guide: Citizen Phone Card & Live Re-score (SHOULD tier)

> **Audience:** an AI coding agent implementing Phase 4a in this repository. Your changes will be reviewed against this guide, `docs/1_mvp_specification.md` (the spec) and `AGENTS.md`. The MUST tier is done and tagged `checkpoint-must`. **Work on the `phase4` branch and never break the 4-step demo.**

## 0. Before you start

1. Read `AGENTS.md`, then the spec: §2 (hard rules, especially the Galileo wording), §3 (SHOULD tier), §7 (the SHOULD row), §9 (triage), §11 (phone card in the layout), §14, §15.
2. Read the code you will touch, and the code that calls it:
   - **backend:** `backend/app/schemas.py`, `triage.py`, `routes.py`, `data.py`;
   - **tests:** `backend/tests/test_triage.py`, `test_api.py`;
   - **frontend:** `frontend/src/types.ts`, `api.ts`, `format.ts`, `App.tsx`, `components/TriageQueue.tsx`, `components/TacticalMap.tsx`.
3. Confirm you are on branch `phase4` (`git branch --show-current`). Don't commit; the user commits after review.
4. The **non-negotiables in `AGENTS.md` apply**: no fabricated APIs or Galileo/Kinéis capabilities, touch only what this phase needs, stop and report when something is ambiguous.
5. **No new packages** (Python or npm).

## 1. Goal

During the demo, the operator opens a resident's **simulated phone** and shows two things:
- **what the resident received:** a one-way Galileo EWSS warning broadcast;
- **what the resident replies:** "I'm safe", "I need help", or the phone dropping off the network ("Signal lost").

Each reply arrives over a named return channel (SMS, Kinéis satellite tracker, or a local warden) and **re-scores that person live**. The queue reorders, the pin colour and KPI update, and the "why" breakdown changes.

**Demo example:**
- Dmytro Tkachuk (`P-008`, 73, elderly, lives alone) replied "safe" through a warden, so he's not in the queue, although his street is already flooded (`T_impact` 0) and he needs ~34 min to reach dry ground.
- The operator opens his phone and presses **"I need help → via Kinéis tracker"**. He appears in the queue at his new rank, the toast reads "Dmytro Tkachuk: replied NEED HELP via Kinéis tracker → now #N".
- Pressing **"Signal lost"** on another resident who had replied "safe" moves them back into the queue as *status unknown*.

| Deliverable | Content |
| :--- | :--- |
| `backend/app/schemas.py` (edit) | `CitizenStatusRequest`, `CitizenStatusResponse`; `signal_lost` on `Person` and `TriageItem`; `need_help` in `FactorName` |
| `backend/app/triage.py` (edit) | New `need_help` factor (§3.1) |
| `backend/app/routes.py` (edit) | Per-person overrides in `DemoState`, `POST /api/citizen-status`, overrides applied on every re-triage, cleared on reset |
| `backend/tests/test_citizen_status.py` (new) + `test_triage.py` (edit) | §6 |
| `frontend/src/types.ts`, `api.ts`, `format.ts` (edit) | New types, `postCitizenStatus`, labels |
| `frontend/src/components/MobileDrawer.tsx` (new) | The phone card (§5) |
| `frontend/src/App.tsx`, `TriageQueue.tsx`, `TacticalMap.tsx` (small edits) | Open the phone for the selected person; apply responses; toast |

## 2. Wording rules (critical: judges check these)

| Topic | Use | Never |
| :--- | :--- | :--- |
| The warning | "Galileo EWSS warning broadcast (one-way)", "Received via Galileo EWSS" | "EWSS check-in", "reply via EWSS", "EWSS acknowledgement", any reply button on the EWSS message |
| Reply channels | `cell_sms` → "Sent via SMS (cell network)"; `kineis` → "Sent via Kinéis satellite tracker"; `warden` → "Reported by local warden" | Implying the phone itself talks to a satellite for the reply |
| Kinéis | "Kinéis satellite IoT tracker (commercial, not part of the EU Space Programme)" in the tooltip | Calling Kinéis Galileo or Copernicus |
| Signal lost | "Signal lost: device no longer reachable, status unknown" | "Missing" or "trapped" (silence means *unknown*, spec §2 and project principles) |
| Simulation | Visible "SIMULATED PHONE · SYNTHETIC RESIDENT" label on the card | Anything suggesting real SMS, Kinéis or EWSS integration (spec §3: OUT) |
| Alert content | Area-wide, not personalised: hazard type, area, guidance, scenario time. A broadcast doesn't know an individual's `T_impact`, so don't put per-person numbers in the alert | Per-person ETAs or times inside the EWSS message |

Use the EWSS alert text below. It must be built from `sector` data, with nothing hard-coded except fixed guidance phrases:

```
⚠ FLOOD WARNING — {sector.name}
Water is rising along the Dnipro after the Kakhovka dam breach.
Move to higher ground or upper floors now. Do not walk or drive through water.
If you need help, reply by SMS, press SOS on your Kinéis tracker, or tell your local warden.
Issued {formatted scenario_now}
```

Under it, a small grey line: "Received via Galileo EWSS (one-way broadcast) · simulated".

## 3. Backend

### 3.1 Scoring fix: add a `need_help` factor (spec §9 change)

**Problem:** under the current formula, a resident who replies "I need help" *loses* score. Their `no_reply` (1.0) and `silence` contributions drop to 0 and nothing replaces them. Example: P-004 at 0.753 as `NO_RESPONSE` would fall to ≈ 0.389 as `NEED_HELP`, so a call for help would push someone *down* the queue.

**Fix:**
- add factor **`need_help` = 1 if `checkin_status == "NEED_HELP"` else 0**, with weight **1.0** (the same as `no_reply`);
- keep the existing tie-break (`NEED_HELP` before `NO_RESPONSE` at equal score).

**Result:** a help request is as urgent as silence, but a long silence still adds the `silence` term. This mirrors mass-casualty triage, where unresponsive people are prioritised over those who can still call out, and it is easy to explain.

**Hero dominance still holds by construction:**
- Olena's logit is 1.05 + 1.5 + 0.733 + 1.0 + 2.0 − 3 = **3.283**.
- The best any `NEED_HELP` person can reach is hazard 1.0 (×1.5) + vulnerability 1.0 (×1.5) + need_help 1.0 + gap 1.0 (×2.0) − 3 = **3.0** < 3.283.
- Every other `NO_RESPONSE` person still has `minutes_silent < 22`.

Add this argument to spec §6.7/§9. Her score must stay **0.964**.

Frontend: add `need_help` to `FactorName` and `FACTOR_MAX_WEIGHTS` (1.0), labelled **"Asked for help"**.

### 3.2 Endpoint `POST /api/citizen-status`

**Request** `CitizenStatusRequest` (`extra="forbid"`):

```json
{"person_id": "P-008", "status": "NEED_HELP", "channel": "kineis"}
```

- `status` ∈ `"SAFE" | "NEED_HELP" | "SIGNAL_LOST"`.
- `channel` ∈ `"cell_sms" | "kineis" | "warden"`: **required** for `SAFE`/`NEED_HELP`, **must be omitted or `null`** for `SIGNAL_LOST`. Anything else → **422** with a clear message (a Pydantic `model_validator`).

**Guards:**
- before check-in → **409** ("Send the warning first (POST /api/checkin)");
- unknown `person_id` → **404**.

**Semantics** (store per-person overrides in `DemoState`; never mutate `SectorData`):

| Request | Resulting record |
| :--- | :--- |
| `SAFE` + channel | `checkin_status = "SAFE"`, `checkin_channel = channel`, `minutes_silent = 0`, `signal_lost = false` |
| `NEED_HELP` + channel | `checkin_status = "NEED_HELP"`, `checkin_channel = channel`, `minutes_silent = 0`, `signal_lost = false` |
| `SIGNAL_LOST` | `checkin_status = "NO_RESPONSE"`, `checkin_channel = "none"`, `minutes_silent = 0` (silent since just now), `signal_lost = true` |

Apply overrides with `dataclasses.replace` on the `PersonRecord`, then re-run `run_triage` on all people.
- Store the new `people_scored`, `triage_queue` and `counts`, so `GET /api/sector/kherson` reflects them.
- `POST /api/checkin` also applies any existing overrides. Re-running check-in must not wipe replies; only reset does.
- `POST /api/reset` clears all overrides.
- Dispatches are **not** cancelled by a status change: a dispatched unit stays dispatched.

**Response** `CitizenStatusResponse`:
- `person`: the updated full `Person`;
- `triage_queue`, `counts`;
- `metrics`, with `unreachable_high_priority` updated;
- `previous_rank` and `new_rank`: 1-based queue positions, `null` when not in the queue. Compute `previous_rank` from the queue *before* this update.

**Schema additions:**
- `signal_lost: bool` on `Person` and `TriageItem` (false unless set by an override);
- `uncertainty` stays `HIGH` for any `NO_RESPONSE`, including signal lost.

Update spec §7 (the SHOULD row) and §8 with the exact request/response.

**Verify:** `curl` the flow `reset → scan → checkin → citizen-status P-008 NEED_HELP kineis` and confirm he's in the queue with a `need_help` reason. Then `citizen-status P-008 SIGNAL_LOST`: he's `NO_RESPONSE` with `signal_lost: true` and `uncertainty HIGH`. Olena is still #1 with score 0.964 throughout.

## 4. API client & types (frontend)

- `types.ts`:
  - add `CitizenReplyStatus = 'SAFE' | 'NEED_HELP' | 'SIGNAL_LOST'` and `ReplyChannel = 'cell_sms' | 'kineis' | 'warden'`;
  - add `CitizenStatusRequest` and `CitizenStatusResponse` exactly as in the backend;
  - add `signal_lost` to `Person` and `TriageItem`, and `'need_help'` to `FactorName`.
- `api.ts`: `postCitizenStatus(req)`, with the same `ApiError` handling as the other calls.
- `format.ts`:
  - channel labels per §2;
  - the `"Asked for help"` factor label;
  - `formatEwssAlert(sector)` returning the §2 text lines.

## 5. The phone card (`MobileDrawer.tsx`)

**Placement and size:**
- A **phone-shaped panel** (rounded corners, notch, ~270 px wide, **max 430 px tall** so it fits 1280×720).
- It floats over the **bottom-right of the map**, above the status bar, with a close (×) button.
- It must not cover the right panel or the dispatch card.

**When it opens:**
- Only in `CHECK_IN_ACTIVE` / `RESCUE_DISPATCHED`.
- A **"📱 Open phone"** link on every queue card, plus a person pin popup action "Open phone" (any person, including `SAFE_CONFIRMED` ones; that's how you bring a "safe" person back into the queue).
- One phone at a time; selecting another person swaps it.

**Content, top to bottom:**
1. A header strip: "SIMULATED PHONE · SYNTHETIC RESIDENT" and the person's name, age and `person_id`.
2. **The EWSS alert bubble** (§2 text), styled as a system alert, with "Received via Galileo EWSS (one-way broadcast) · simulated" under it. **No reply buttons inside the alert bubble.**
3. **Current status:**
   - "Replied SAFE · Sent via SMS (cell network)";
   - "Asked for help · Sent via Kinéis satellite tracker";
   - "No reply yet (status unknown)";
   - "Signal lost: device no longer reachable, status unknown".
4. **Reply controls**, labelled "Reply over a return channel":
   - a channel selector with three chips: SMS / Kinéis tracker / Local warden. Default: the person's current channel, else SMS;
   - **"I'm safe"** (green) and **"I need help"** (red) buttons. These send `SAFE`/`NEED_HELP` with the chosen channel;
   - a separate **"Simulate: signal lost"** button (grey, outlined) that sends `SIGNAL_LOST`.
   - All buttons are disabled while a request is pending.
5. **Result line** after success: "Now #N in the rescue queue (was #M)", or "Not in the rescue queue (outside the hazard area / confirmed safe)".

**App state:**
- On success, replace `people`, `triage_queue`, `counts` and `metrics` with the response.
- Keep `selectedPersonId`, dispatches and the S1 settings.
- Show a short **toast** (top of the right panel, auto-hides ~4 s): `"{name}: replied NEED HELP via Kinéis tracker → now #3"`.
- The map pin colour, the queue order and the Unreachable KPI update from the new data, with no extra fetch.

**Edge cases:**
- **A person outside the zone:** the card works, and the result says they stay out of the queue (`SAFE_CONFIRMED` because they're out of zone; spec §9).
- **A person already dispatched:** the card shows "Unit R-xx en route" as before; a status change doesn't cancel it.
- **Errors:** the existing red banner with the backend `detail`.

## 6. Tests

**`backend/tests/test_citizen_status.py`** (TestClient; fresh app/state per test or reset first):
1. Calling it before check-in → 409; an unknown person → 404. Validation → 422: `SAFE` without a channel; `SIGNAL_LOST` with a channel; status `"NO_RESPONSE"`; channel `"none"` for `SAFE`.
2. Take an in-zone `SAFE` person (e.g. `P-008`; look the status up from the data at test time, don't assume it): `NEED_HELP`/`kineis` puts them in the queue with a `need_help` reason (value 1, contribution 1.0); `new_rank` is not null, `previous_rank` is null.
3. The same person → `SIGNAL_LOST`: `checkin_status == "NO_RESPONSE"`, `signal_lost` true, `uncertainty == "HIGH"`, `checkin_channel == "none"`.
4. The same person → `SAFE`/`cell_sms`: removed from the queue (`new_rank` null).
5. **Hero stays #1:** set **every other** in-zone person to `NEED_HELP`/`kineis`; `P-001` is still `triage_queue[0]` with score 0.964.
6. `GET /api/sector/kherson` after an update reflects the override. Re-running `POST /api/checkin` keeps it, and `POST /api/reset` then a new scan + check-in clears it.
7. Dispatch still works after updates; a status change doesn't change an existing dispatch result.
8. The `counts` fields still add up (`safe_confirmed + unreachable_high_priority + at_risk_reachable == total`).

**`test_triage.py`:** update the logit-sum check for the new factor, and add a hand-built `NEED_HELP` case showing it scores above the same person as `SAFE`-in-zone. Before the change, NEED_HELP scored *lower* than NO_RESPONSE with the same factors and 17 min of silence. Assert the new relationship: same person, NEED_HELP vs NO_RESPONSE with 0 min silent → equal score and NEED_HELP ranks first.

All existing tests must still pass. Expect `test_seed_data.py` unchanged; adjust Phase 2 tests only where the new factor legitimately changes an expected value, and list each such change in your report.

## 7. Verification

1. `uv run pytest backend/tests`: all pass.
2. `cd frontend && npm run build && npm run lint`: 0 errors and 0 warnings.
3. `curl` through the Vite proxy (`:5173`):
   - the §3.2 Verify flow;
   - then the **full MUST demo** `reset → sector → scan → checkin → dispatch P-001`, still 200s with the same hero dispatch (R-06, 1 blocked edge).
4. Wording grep over `frontend/src` and `backend/app`: `EWSS check`, `EWSS ack`, `reply via EWSS`, `spoof-proof`, `AI prediction`, `trapped`. There should be no matches.
5. If you can drive a browser, screenshot:
   - the phone open for `P-008` before and after "I need help → Kinéis";
   - "Signal lost" on another resident;
   - the 1280×720 layout with the phone open.

   If you can't, say so explicitly, and add these steps to the manual checklist in the explainer.

## 8. Docs to update (required by `AGENTS.md`)

- **Spec:**
  - §7 (SHOULD row: request/response);
  - §8 (new schemas, `signal_lost`);
  - §9 (`need_help` factor, weight 1.0, and the dominance argument);
  - §11 (the phone card as built).
- **`README.md`:** the `citizen-status` endpoint with a `curl` example, and how to use the phone card in the demo.
- **`PROGRESS.md`:** tick the SHOULD item, update Current Phase / Next Up (the STRETCH choice is pending), add a Changelog entry.
- **`docs/6_phase4a_citizen_phone_card.md`:** the phase explainer, using the `AGENTS.md` section format, with real numbers from your run (e.g. P-008's rank after "I need help"). It must explain **why EWSS can't carry replies** (a one-way broadcast) and why Kinéis is the return path. It also needs a 2-sentence pitch line and judge Q&A, including "Why does a call for help not jump straight to #1?" (answer: unresponsive, high-vulnerability people who can't outrun the water outrank people who can still call out, as in mass-casualty triage).

## 9. Do not

- Change `backend/data/`, the seed script, routing, or any MUST behaviour other than the `need_help` factor.
- Change the hero's score or rank, or any other weight.
- Put reply buttons on the EWSS message, or wording that implies real SMS, Kinéis or EWSS integration.
- Build any STRETCH item.
- Add packages. Commit.

## 10. Report back (in your final message)

1. The files created or changed.
2. `pytest` output, build and lint output.
3. The curl transcript (abbreviated): the P-008 `NEED_HELP` response (rank, reasons), the `SIGNAL_LOST` response, and the hero dispatch after updates.
4. Every existing test value you changed because of the `need_help` factor, and why.
5. Wording grep results.
6. What you verified visually and what you couldn't.
7. Deviations from this guide, and anything you were unsure about.
8. A suggested commit message (ending with the project's attribution line).
