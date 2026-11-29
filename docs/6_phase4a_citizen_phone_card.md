# Phase 4a Explainer: Citizen Phone Card & Live Re-score (SHOULD Tier)

## 1. What this phase was

Phase 4a built the **simulated citizen phone card** (`MobileDrawer.tsx`) and the live re-scoring endpoint (`POST /api/citizen-status`) so the operator can show **both sides of the warning loop** during the pitch: what a resident receives via **Galileo EWSS** (one-way broadcast) and what happens in real time when they reply over a separate return channel (`SMS`, `Kinéis` satellite tracker, or a local `warden`)—or when their device loses signal. In the demo flow, it deepens **Question 2 (*"Who needs help first?"*)** by showing that the rescue queue is a live, explainable triage board rather than a static spreadsheet.

## 2. How it works

### Why Galileo EWSS cannot carry replies—and why Kinéis / SMS / wardens are the return path

A **Galileo EWSS** (*Emergency Warning Satellite Service*) alert is embedded inside the navigation broadcast signal transmitted **one-way** from Galileo satellites down to GNSS chips in smartphones and receivers inside the target area. Standard phones can *receive* satellite navigation signals, but they have no transmitter capable of talking back to Medium Earth Orbit (`~23,222 km` altitude). Therefore, EWSS solves **"how do we warn everyone when cell towers fail?"**, never **"how do they reply?"**.

To close the loop honestly, LIFELINE EU separates the two directions:
- **Outbound warning (one-way):** Galileo EWSS delivers the area-wide flood alert (`Received via Galileo EWSS (one-way broadcast) · simulated`) with zero per-person ETAs and **no reply button inside the alert message**.
- **Inbound check-in (return channels):** Replies travel back over whichever return path survives on the ground:
  1. **Surviving cellular SMS** (`Sent via SMS (cell network)`),
  2. **Kinéis satellite IoT tracker** (`Sent via Kinéis satellite tracker` — explicitly labelled in the UI tooltip as a *commercial Low-Earth-Orbit IoT constellation, not part of the EU Space Programme*), or
  3. **Door-to-door civil protection wardens** (`Reported by local warden`).
- **Device drop-off (`SIGNAL_LOST`):** If a resident's phone drops off the network, LIFELINE EU never guesses that they are "missing" or "injured"—it marks `signal_lost: true` and `uncertainty: "HIGH"` (*status unknown*) so silence inside a flood zone triggers verification rather than being ignored.

```mermaid
flowchart LR
    Sat["Galileo EWSS\n(One-way broadcast)"] -->|"Area flood warning"| Phone["Simulated Resident Phone\n(MobileDrawer.tsx)"]
    Phone -->|"SMS / Kinéis IoT / Warden\nor Signal Lost"| API["POST /api/citizen-status\nPer-person override + re-triage"]
    API -->|"Updated person, queue,\ncounts, metrics & rank delta"| UI["Live Console Update\nQueue reorders · Pin recolours · Toast"]
```

### Step-by-step walk-through with real numbers from our Kherson run

1. **Why we added the `need_help` factor (`+1.0` weight):**
   - Previously, priority score factors only included `no_reply` (`1.0`) and `silence` (`0–1.0`). If a silent resident managed to send `"I need help"`, both `no_reply` and `silence` dropped to `0` with nothing replacing them—meaning a cry for help would *lower* their score!
   - Phase 4a adds `need_help = 1.0` (weight `1.0`, matching `no_reply`). Now, a resident who just called `"I need help"` scores identically to an identical resident who just went silent (`minutes_silent = 0`), breaking ties in favour of `NEED_HELP`, while someone who has been completely unresponsive for `22 minutes` adds the `silence` term on top.
   - **Hero dominance (`P-001`) still holds mathematically:** Olena Koval's logit is `1.05 (hazard) + 1.50 (wheelchair) + 0.733 (22 min silent) + 1.00 (no_reply) + 2.00 (survivability_gap) − 3.0 = 3.283` (**`score = 0.964`**). Even a resident in a radar-confirmed polygon (`1.50`) with maximum vulnerability (`1.50`), a survivability gap (`2.00`), and `need_help` (`1.00`) reaches at most `3.00 < 3.283` (`score = 0.953`). Our automated test sets all `75` other in-zone residents to `NEED_HELP` at once and verifies Olena stays `#1` at `0.964`.
2. **Demo walk-through on Dmytro Tkachuk (`P-008`):**
   - **Initial state after Step 3 (`POST /api/checkin`):** Dmytro (`73 y`, `elderly`, `lives_alone`, `walking_speed_mps = 0.8`) lives on a street that is already flooded (`t_impact_min = 0.0`, `t_evacuate_min = 33.8 min` → survivability gap). However, because a warden initially reported him `SAFE`, his status is `SAFE_CONFIRMED` (green pin) and he is **not** in the `26`-person rescue queue (`previous_rank = null`).
   - **Operator clicks `P-008` → `📱 Open phone` → selects `Kinéis tracker` → clicks `I need help`:**
     - `POST /api/citizen-status` applies an in-memory override (`checkin_status = "NEED_HELP"`, `checkin_channel = "kineis"`, `minutes_silent = 0`, `signal_lost = false`) via `dataclasses.replace` without mutating the startup dataset, and re-runs `run_triage` across all `150` people.
     - Dmytro's logit becomes `2.00 (survivability_gap) + 1.05 (terrain hazard) + 1.00 (need_help) + 0.90 (elderly 0.6 × 1.5) − 3.0 = 1.95` → **`score = 0.875`**.
     - He jumps straight into the rescue queue at **`#2` of `27`** (`new_rank = 2`, right behind `#1` Olena Koval at `0.964` and ahead of `#3` Larysa Kharchenko at `0.753`) with status `AT_RISK_REACHABLE` (`uncertainty = "LOW"`).
     - On screen: his map pin turns **amber with a white `NEED_HELP` ring**, the phone card reads `"Now #2 in the rescue queue (was not in queue)"`, and the right-panel toast reads `"Dmytro Tkachuk: replied NEED HELP via Kinéis tracker → now #2"`.
   - **Operator clicks `Simulate: signal lost` on `P-008`:**
     - `POST /api/citizen-status` sets `checkin_status = "NO_RESPONSE"`, `checkin_channel = "none"`, `minutes_silent = 0`, and `signal_lost = true`.
     - `need_help (+1.0)` is replaced by `no_reply (+1.0)`, keeping his score at **`0.875`** (`#2`), while his status upgrades to **`UNREACHABLE_HIGH_PRIORITY`** with **`uncertainty = "HIGH"`**.
     - On screen: his pin turns **red**, the **Unreachable high-priority** KPI increments live from **`4` to `5`**, and his card displays `"Signal lost: device no longer reachable, status unknown"`.

## 3. How it was implemented

### Files created or updated

- [`backend/app/schemas.py`](../backend/app/schemas.py): Added `"need_help"` to `FactorName`, `signal_lost: bool = False` to `Person` and `TriageItem`, `CitizenReplyStatus`, `ReplyChannel`, `CitizenStatusRequest` (with a Pydantic `@model_validator` rejecting missing channels on `SAFE`/`NEED_HELP` or non-null channels on `SIGNAL_LOST` with HTTP `422`), and `CitizenStatusResponse`.
- [`backend/app/triage.py`](../backend/app/triage.py): Added `need_help` (`1.0` weight, `"Asked for help"`) to `FACTOR_WEIGHTS` and `_FACTOR_ORDER`, and threaded `signal_lost` through `evaluate_person` and `run_triage` while keeping [`backend/app/data.py`](../backend/app/data.py) completely untouched.
- [`backend/app/routes.py`](../backend/app/routes.py): Added `_PersonOverride` dictionary in `DemoState`, shared `_run_triage_locked()` helper (used by both `POST /api/checkin` and `POST /api/citizen-status` so re-running check-in preserves overrides while `POST /api/reset` clears them), and `POST /api/citizen-status` (`409` before check-in, `404` unknown ID). Existing dispatches are preserved untouched across status updates.
- [`backend/tests/test_citizen_status.py`](../backend/tests/test_citizen_status.py) & [`backend/tests/test_triage.py`](../backend/tests/test_triage.py): Added `5` comprehensive endpoint/override/hero-dominance tests (`23` backend tests total) and updated the hand-built tie-break test in `test_triage.py` for the new `need_help` factor.
- [`frontend/src/types.ts`](../frontend/src/types.ts), [`frontend/src/api.ts`](../frontend/src/api.ts), [`frontend/src/format.ts`](../frontend/src/format.ts): Added `postCitizenStatus`, `CitizenStatusRequest`/`Response`, `"Asked for help"` factor label, exact return-channel strings (`Sent via SMS (cell network)`, `Sent via Kinéis satellite tracker`, `Reported by local warden`), `KINEIS_TOOLTIP`, and `formatEwssAlert(sector)`.
- [`frontend/src/components/MobileDrawer.tsx`](../frontend/src/components/MobileDrawer.tsx): Built the `272 px × max 430 px` simulated phone floating over the bottom-right of the map above the status bar.
- [`frontend/src/App.tsx`](../frontend/src/App.tsx), [`frontend/src/components/TriageQueue.tsx`](../frontend/src/components/TriageQueue.tsx), [`frontend/src/components/TacticalMap.tsx`](../frontend/src/components/TacticalMap.tsx): Added `📱 Open phone` triggers on every queue card and unlocked map pin popup (including `SAFE_CONFIRMED`), live state updates without extra fetches, and the 4-second right-panel toast.
- [`docs/1_mvp_specification.md`](1_mvp_specification.md), [`README.md`](../README.md), [`PROGRESS.md`](../PROGRESS.md): Updated §7, §8, §9, §11, §12, API table, `curl` walkthrough, and progress log.

### Commands to run and automated verification

```bash
# Run all 23 offline backend tests
uv run pytest backend/tests

# Typecheck, bundle, and lint frontend
cd frontend && npm run build && npm run lint
```

Verified automatically via:
- `uv run pytest backend/tests` → **`23 passed`** in `4.00 s`.
- `cd frontend && npm run build && npm run lint` → Vite built in `211 ms`; `oxlint` reported **`0 warnings and 0 errors`**.
- Live `curl` verification through `:5173` (`reset → scan → checkin → citizen-status P-008 NEED_HELP kineis → citizen-status P-008 SIGNAL_LOST → dispatch P-001`, followed by full MUST `reset → sector → scan → checkin → dispatch P-001`) → all HTTP `200`, `P-001` stays `#1` at `0.964`, hero dispatch (`R-06`, `1` blocked road crossed, `F-10`) identical.
- Forbidden-wording grep (`EWSS check`, `EWSS ack`, `reply via EWSS`, `spoof-proof`, `AI prediction`, `trapped`) across `frontend/src` and `backend/app` → **`0` matches**.

### Manual Browser Checklist (Visual Sign-Off on `http://localhost:5173`)

Chrome remote debugging (`DevToolsActivePort`) was not active during automated runs, so verify these visual steps in your browser at **`1280×720`** (and `1440×900`):

- [ ] **1. Open `P-008` before reply:** Run Steps 1 → 3 (`Simulate Warning → Scan & Verify Sector → Confirm & Send Warning`). Click green pin **`P-008`** (*Dmytro Tkachuk*, west city bank near `46.613° N, 32.574° E`) and click **`📱 Open phone`** in the popup. Confirm the phone floats at bottom-right of the map without covering the right panel or status bar, displays `SIMULATED PHONE · SYNTHETIC RESIDENT`, the area-wide EWSS warning bubble with **no reply buttons inside it**, and `Replied SAFE · Reported by local warden`.
- [ ] **2. Send `"I need help"` via `"Kinéis tracker"` on `P-008`:** Select the **`Kinéis tracker`** chip (hover to confirm tooltip `"Kinéis satellite IoT tracker (commercial, not part of the EU Space Programme)"`) and click **`I need help`**. Confirm:
  - Toast at top of right panel reads `"Dmytro Tkachuk: replied NEED HELP via Kinéis tracker → now #2"` and auto-hides after ~4 s;
  - Phone result line reads `"Now #2 in the rescue queue (was not in queue)"`;
  - Dmytro appears at **`#2`** in the queue (`Priority score 0.88`, `Asked for help +1.00`) while Olena Koval remains `#1` (`0.96`);
  - Dmytro's map pin turns amber with a white ring.
- [ ] **3. Simulate `"Signal lost"` on another resident (or `P-008`):** Click **`📱 Open phone`** on another resident (or stay on `P-008`) and click **`Simulate: signal lost`**. Confirm the phone status reads `"Signal lost: device no longer reachable, status unknown"`, the queue badge shows `Status unknown (no reply)`, and for high-score/gap residents the **Unreachable high-priority** KPI increments live.
- [ ] **4. `1280×720` layout & Reset:** Resize the browser window to `1280×720` with the phone open and confirm the `max-h-[430px]` phone card fits cleanly inside the map area; click **Reset** and confirm the phone closes and state returns cleanly to `IDLE`.

## 4. Honest limits

- **Simulated communications:** No real Galileo EWSS signal, SMS gateway, or Kinéis satellite terminal is connected (`SIMULATED PHONE · SYNTHETIC RESIDENT` and `Received via Galileo EWSS (one-way broadcast) · simulated` are shown explicitly on the card).
- **Kinéis is commercial EU NewSpace, not an EU Space Programme component:** Galileo and Copernicus are EU Space Programme components; Kinéis is a French commercial satellite IoT operator (CASSINI partner ecosystem) used here as an realistic low-bandwidth return channel for field wardens and pre-issued vulnerable-resident SOS trackers when cell towers fail.
- **Timestamp of `SIGNAL_LOST`:** for someone who had replied, pressing `"Simulate: signal lost"` models a drop-off happening *now* (`minutes_silent = 0`): `no_reply` (`+1.0`) activates immediately while the `silence` ramp (`minutes_silent / 30`) starts at `0`. For someone who **never replied** (e.g. Olena, silent 22 min), their existing silence is kept, because losing the signal must not make anyone look less urgent (review fix, 28 Nov).
- **Dispatches stay locked until Reset:** Changing a resident's status after a unit has already been dispatched deliberately does not auto-cancel an en-route ambulance or warden; standing down a unit remains an explicit coordinator decision.

## 5. How to explain it in the pitch

**Pitch script (2 sentences):**
> "Galileo EWSS is a one-way satellite broadcast—it wakes up phones inside the flood zone even when cell towers are down, while replies come back over surviving SMS, local wardens, or a commercial Kinéis satellite SOS tracker. Watch what happens when 73-year-old Dmytro Tkachuk—initially logged safe—presses SOS on his Kinéis tracker: his pin turns amber, our rule-based score recomputes live, and he jumps straight to `#2` in the rescue queue right behind Olena."

**Likely judge questions:**

1. **"Why does a resident actively calling 'I need help' jump to `#2` (`0.88`) instead of `#1` ahead of Olena (`0.96`)?"**
   *Answer:* For the exact same reason mass-casualty triage prioritises an unresponsive patient with critical vitals over someone conscious enough to call out. Calling for help carries full weight (`+1.0`), equal to going silent right now—so Dmytro jumps ahead of `25` other cases—but Olena is a 78-year-old wheelchair user who cannot outrun the rising water *and* has been completely silent for `22 minutes`, adding the prolonged-silence factor on top.
2. **"Larysa was #2 while silent; she pressed 'I need help' and dropped to #6. Isn't that backwards?"**
   *Answer:* It's deliberate, and it's the same logic as mass-casualty triage. While she was silent for 17 minutes, we didn't know whether she could still act, so that uncertainty added urgency. Her reply proves she's conscious, reachable and can tell us what she needs, so she's still queued and rescued, but behind people we know nothing about who also can't outrun the water. (In the live demo we use Dmytro, who had replied "safe" and then asks for help, so he enters the queue.)
3. **"Can a normal smartphone send that reply back through Galileo EWSS?"**
   *Answer:* No—and our UI makes that distinction explicit. Galileo EWSS is strictly a one-way satellite-to-smartphone broadcast warning. Return check-ins travel over whichever separate return channel is available: cellular SMS where towers still work, door-to-door civil protection wardens, or a pre-issued Kinéis satellite IoT SOS tracker where terrestrial networks have failed.
4. **"Is Kinéis part of Galileo or Copernicus?"**
   *Answer:* Neither—Galileo and Copernicus are public EU Space Programme systems, whereas Kinéis is a European commercial satellite IoT constellation. Combining public EU Space infrastructure (Sentinel-1 + Copernicus DEM + Galileo EWSS/OSNMA/HAS) with commercial European IoT return links is exactly how civil protection agencies close the last-mile communication gap.
