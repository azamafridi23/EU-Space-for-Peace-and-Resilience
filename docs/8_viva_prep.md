# LIFELINE EU · Viva and Q&A Preparation Guide

A plain-language guide to what the demo is, how every feature works, what is real and what is simulated, and how to answer the hard questions. All numbers come from our own run (`metrics.json`, the seed pipeline, the tests). If a number is not here, don't quote it.

---

## 1. The project in one minute

**LIFELINE EU** (team ARIADNE) is an operator console for civil protection agencies and NGOs. The name: a lifeline is the rope thrown to someone in danger; ours is built on EU space data. During a disaster it answers three questions:

1. **What happened, and where?** Flooded area, blocked roads and when water reaches each street (Copernicus satellite radar + elevation model).
2. **Who needs help first?** A ranked rescue queue with the reasons for each rank (a rule-based priority score).
3. **How do we reach them?** A "normal GPS" red route vs. a flood-safe green route for the nearest **trusted** responder (OpenStreetMap roads + Galileo OSNMA trust status).

On top of that, an optional **AI Agents mode** reads incoming alerts (112 calls, citizen app, authorities, social media, sensors), checks each against satellite data, and drafts a rescue plan. **A human approves twice** before anything is dispatched.

**The case:** the Kakhovka dam breach, Kherson (Ukraine), 6 June 2023. One sector only: Kherson, bbox `[32.55, 46.58, 32.70, 46.68]`. Demo clock: **6 June 2023, 18:00 Kyiv time** (`scenario_now`), about 15 hours after the breach.

**Pitch sentence:** *"Radar sees the open floodplain, the elevation model fills in the city where radar is blind, and our console turns that into a rescue queue and safe routes for trusted responders. AI agents only explain and coordinate; code computes every number and a human approves every step."*

---

## 2. Features and how each one works

### Feature 1 · Hazard map: "What happened, where?"
**Button:** `Scan & Verify Sector` (Manual mode), or automatically inside `Receive & verify alerts` (AI Agents mode).

**Space technology:**
- **Copernicus Sentinel-1** radar (C-band SAR, VV polarisation, ~10 m pixels). Radar sees through clouds and at night.
- **Copernicus DEM GLO-30** elevation model (30 m), read from the AWS open-data copy.
- **Validation only:** UNOSAT's map from an ICEYE radar image on 7 June 2023.

**How it works:**
1. **Before/after radar.** We compare two Sentinel-1 images from the same orbit track: **28 May** (before) and **9 June 15:37 UTC** (after). Water is smooth and reflects radar away, so it looks dark. A pixel counts as water when the backscatter is **below −18 dB**. "New water" = water after but not before.
   - Result: **18.28 km²** of raw new water (**6.65 km²** after cleaning).
   - On the city bank, radar finds only **2.39 km²** raw (**0.32 km²** cleaned). Buildings bounce radar back ("double-bounce"), so flooded streets don't look dark. **Radar is nearly blind in the city.**
2. **Elevation model fills the gap.** We simulate the river rising over the terrain with a **priority-flood "spill level"** algorithm: a cell floods when the water rises above the lowest ridge between it and the river.
   - The peak level is **5.37 m** above normal, taken from the **Kherson river gauge** (0.31 m → 5.68 m), not tuned to fit the satellite.
3. **Combine.** The hazard zone = radar water ∪ terrain-model water: **65.94 km²** total, **14.39 km²** on the city bank. Each area is labelled `radar`, `terrain` or `both`.
4. **Validate.** Against the independent UNOSAT/ICEYE map (7 June, close to the crest), the overlap score (**IoU**: area of overlap ÷ area of union) is **0.893 overall and 0.736 on the city bank**. We never tuned to this map, so the comparison stays honest.

**What the screen shows:** the hazard overlay, a before/after radar toggle, "Radar-confirmed 10 % of hazard area", and the UNOSAT agreement number in the footer.

### Feature 2 · Flood timing and blocked roads
**Technology:** the elevation model above + a linear water rise from the gauge + **OpenStreetMap** drivable roads (via OSMnx).

**How it works:**
- Water rises linearly from **6 June 04:00 to the crest on 8 June 03:00 (47 h)**. For each pixel, **T_impact** = minutes after 18:00 until the rising water passes its spill level (0 = already flooded).
- **Blocked roads** = road segments already flooded at 18:00: **16 segments, 4.39 km**. Roads that flood *later* stay open, so rescuers can still use them before the water arrives.

### Feature 3 · Warning and check-in
**Button:** `Confirm & Send Warning` (Manual), or part of `Send warning & build plan` (AI Agents).

**Technology:**
- **Galileo EWSS (Emergency Warning Satellite Service): simulated.** EWSS is a **one-way broadcast**: phones receive the warning but cannot reply through it.
- **Replies come back through other channels:** cell SMS, **Kinéis** satellite IoT (commercial, not part of the EU Space Programme), or a field warden.

**How it works:** 150 synthetic residents get a check-in status: replied safe, asked for help, or no reply (with minutes of silence). Citizen positions have a **3–10 m** accuracy circle (normal phone GNSS).

### Feature 4 · Rescue queue: "Who needs help first?"
**Algorithm: rule-based priority score.** It is not machine learning, and it is not an "AI prediction".

For each in-zone resident (inside the hazard or within 300 m of it), six factors from 0 to 1:

| Factor | Meaning | Weight |
|---|---|---|
| hazard | radar/both area = 1.0, terrain = 0.7, near-zone = 0.4 | 1.5 |
| vulnerability | wheelchair 1.0, oxygen 1.0, dialysis 0.9, elderly 0.6, child care 0.5, lives alone 0.4 | 1.5 |
| silence | minutes without reply ÷ 30 (max 1) | 1.0 |
| no_reply | 1 if no answer | 1.0 |
| need_help | 1 if they asked for help | 1.0 |
| **survivability gap** | 1 if **T_evacuate > T_impact** (can't walk out before the water arrives) | **2.0** |

**Score = sigmoid(Σ weight × factor − 3)**, between 0 and 1. Each card shows the factor contributions, so every rank is explainable.

**T_evacuate** = straight-line distance to the nearest mainland dry ground ÷ the person's walking speed.

**Hero example:** **Olena Koval (P-001)**, 78, wheelchair user, walks at 0.45 m/s, silent for 22 min. Water reaches her street in **58.5 min**; she needs **105.5 min** to reach dry ground, a **47 min survivability gap**. Score **0.964**, rank **#1**.

### Feature 5 · Damage-aware routing: "How do we reach them?"
**Button:** `Dispatch Nearest Unit` (Manual), or `Dispatch accepted` (AI Agents).

**Technology:**
- **OpenStreetMap** road graph with **NetworkX** shortest paths.
- **Galileo OSNMA** status on responder receivers: a trust signal that the position comes from authenticated Galileo navigation messages.
- **Galileo HAS** (~20 cm accuracy) for equipped responder vehicles only.

**How it works:**
1. **Choose the unit.** The nearest **AVAILABLE** road unit whose receiver is **OSNMA-authenticated**, measured along *safe* roads. Units that fail OSNMA are skipped, and the UI says so.
2. **Red route:** the normal shortest path, which ignores the flood. For Olena it crosses **1 flooded road**.
3. **Green route:** the shortest path on the network with flooded roads removed, from unit → person → nearest facility. **R-06 reaches Olena in about 14.7 min**, then continues to hospital **F-10**.
4. **ETA** = distance ÷ **25 km/h**. This average speed is assumed and labelled as such.
5. **No safe road at all** (e.g. P-046): no road unit is sent; the **nearest authenticated boat** is suggested (R-05).

### Feature 6 · Simulated citizen phone card
**Buttons:** `📱 Open phone` / the resident phone picker, then the phone's I'm safe / Need help / Signal lost buttons.

**How it works:** the reply updates that person's status and the **queue re-ranks live**.
- **Need help** pushes someone up: Dmytro (P-008) goes from not in the queue to **#2**.
- **I'm safe** removes them from the queue.
- **Signal lost** keeps any existing silence, so losing the signal never makes someone look *less* urgent.

### Feature 7 · AI Agents mode (STRETCH)
**Core principle:** **agents orchestrate and explain; deterministic tools compute every verdict, score, ETA and route; a human approves twice.**

**Model:** Claude Opus 5.5, through LangChain/LangGraph. If there is no API key, or a timeout, error or refusal, everything falls back automatically to **rule-based mode**, which produces the same verdicts and scores.

**7a · Alert Verification Agent.** For each incoming simulated alert, in parallel, five tools check the location:

| Tool | Data |
|---|---|
| Satellite before/after | Sentinel-1 new-water share and built-up "radar-blind" share |
| Terrain flood check | GLO-30 spill model: in hazard? flooded now? |
| Reference map check | overlap with the UNOSAT/ICEYE flood map |
| Related reports | other alerts within 300 m (corroboration) |
| People at risk | vulnerable residents in the radius |

- **Code decides the verdict:** **Corroborated / Unconfirmed / Contradicted / Out of scope**, plus a **rule-based credibility score** = 0.45·satellite + 0.25·source + 0.20·corroboration − 0.5·contradiction.
- **The agent only writes the plain-language explanation.** If its recommendation contradicts the verdict, code keeps the verdict.
- **Duplicate reports within 300 m** are grouped, so one approval covers them.
- **Built-up areas** where radar is blind are marked **Unconfirmed, not "false"**. We never dismiss a caller just because radar can't see between buildings.

**7b · Human gate 1:** the operator approves or dismisses each alert group.

**7c · Supervisor + specialist sub-agents.**
- The Supervisor sends each approved incident to the right **specialist** by hazard type. Today that's the **Flood Response agent**; Fire and Earthquake specialists are on the roadmap; other hazards go to a **human desk**.
- The Flood agent uses the triage and routing tools.
- **Code then assigns the units:** the nearest available authenticated unit in priority order, with no unit used twice. If the AI suggested a different unit, code overrides it and records a note.

**7d · Human gate 2:** the operator accepts, rejects or changes each step, then `Dispatch accepted` sends the units and draws the routes.

**Demo result:**
- #1 Olena → **R-06** (ETA 14.7 min)
- #2 Valentyna (P-046) → **boat R-05** (no safe road)
- #3 Oleksandr (P-034) → **R-01** (ETA 14.2 min)

**Measured latency (live LLM):** verification ~6 s, planning ~28 s. Rule-based mode responds in milliseconds.

### Feature 8 · Scaling (shown in the animation)
- **In the demo:** each alert gets its own verification run, and up to **6 alerts are verified in parallel** on one server.
- **In the animation's surge phase:** the **production design**, with simulated load: verification agents scale out (×12) and back in.

Say it exactly like that: the fan-out is real, the autoscaling is the production design.

---

## 3. Frontend flow (what to click and what happens)

### Manual mode (the 4-step core demo)
| Step | Button | What happens |
|---|---|---|
| 1 | `Simulate Warning` | Loads the Kherson sector: 150 synthetic resident dots (locked, "not asked"), 8 responders, facilities |
| 2 | `Scan & Verify Sector` | Hazard overlay (radar / terrain / both), blocked roads in red, before/after radar toggle, impact KPIs |
| 3 | `Confirm & Send Warning` | Simulated one-way EWSS broadcast + replies → ranked rescue queue with reasons; Olena is #1 |
| 4 | `Dispatch Nearest Unit` (on a queue card) | Red vs. green route, ETA, destination facility, OSNMA trust badge; boat suggestion if cut off |
| extra | `📱 Open phone` | Simulated resident phone: I'm safe / Need help / Signal lost → live re-rank |
| any | `Reset` | Back to the start |

### AI Agents mode (header switch `Manual | AI Agents`)
| Step | Button | What happens |
|---|---|---|
| 1 | `Simulate Warning` | Loads the sector |
| 2 | `Receive & verify alerts` | Working card with timer → compact alert cards: verdict, quote, evidence chips (Radar %, Flooded now, Map %, vulnerable count), credibility score |
| 3 | `Approve` / `Dismiss` (Gate 1) | Operator decides. `Details` opens the agent explanation, score breakdown and raw evidence |
| 4 | `Send warning & build plan` | Working card (Supervisor → Flood agent); approved incident pulses on the map → one-line plan steps |
| 5 | `Accept` / `Reject` / `Accept all` (Gate 2) | Operator decides; `Details` shows the reason, hospital and a unit picker |
| 6 | `Dispatch accepted` | Units dispatched; click a step to see its red/green route |
| any | `Show agent reasoning` | Expands the log of every tool call the agents made |

The header badge always shows whether the live model or the **rule-based fallback** is running.

---

## 4. What is real and what is simulated

| Part | Real or simulated | What to say |
|---|---|---|
| Sentinel-1 radar images (28 May, 9 Jun) | **Real** | Downloaded from the Copernicus Data Space Ecosystem |
| Copernicus DEM GLO-30 | **Real** | Public elevation data |
| Kherson river gauge rise (5.37 m) and timing | **Real sources**, simplified | Published values; we assume a linear rise between start and crest |
| UNOSAT / ICEYE flood map | **Real** | Used only to validate, never to tune |
| OpenStreetMap roads, buildings, hospitals | **Real** | Facility status is "not verified" |
| Flood zone, T_impact, blocked roads | **Computed** from real data | Model output, labelled `radar` / `terrain` / `both` |
| Residents (150), names, vulnerabilities, replies | **Simulated** | Synthetic, marked "SYNTHETIC DATA". Placed on real residential buildings |
| Hero Olena's position | **Simulated, chosen by a search rule** | Picked so she illustrates the survivability gap; her numbers are computed, not typed in |
| Responders (8) and their OSNMA status | **Simulated** | Real deployments read this from receivers |
| Galileo EWSS warning | **Simulated** | One-way broadcast; no replies through EWSS |
| SMS / Kinéis replies | **Simulated** | Real versions arrive via an SMS gateway or the Kinéis API |
| Incoming alerts (6) | **Simulated** | Scripted to cover every verdict type |
| Verdicts, scores, routes, ETAs | **Real computation** on the above | Deterministic Python, tested (34 tests) |
| LLM explanations and plan drafts | **Real calls** to Claude Opus 5.5 when a key is set | Otherwise rule-based fallback |
| Timing | **Replay** | The 9 June radar image is *after* our 18:00 demo time; we say so on screen ("REPLAY IMAGERY") |

---

## 5. Real-time readiness: how fast can each technology be used?

| Technology | Ready for live use? | Typical delay | What a live deployment needs |
|---|---|---|---|
| **Sentinel-1 radar** | Yes, but it is not continuous video | New image only at the **next satellite pass** (every few days for a given place); processed products are typically available **within hours** of the pass | CDSE / Sentinel Hub API access, which our tools already use offline |
| **CEMS Global Flood Monitoring** | Yes, automatic | Flood maps from each Sentinel-1 pass, **within hours** | An API connector (our "live mode" tool equivalent) |
| **CEMS Rapid Mapping** | Yes, on activation | Requested by authorities; maps typically **hours to about a day** | An authorised activation |
| **Copernicus DEM GLO-30** | Yes, static | **Instant** once pre-loaded | Pre-tile the country in advance |
| **Water level / gauges** | Yes | Minutes | National hydrology feed |
| **OpenStreetMap roads** | Yes | Minutes to download | Plus live road closures if available |
| **Galileo OSNMA** | Yes, a Galileo service | Continuous (receiver fix every second) | OSNMA-capable receivers in response vehicles |
| **Galileo HAS** | Yes, a Galileo service | Continuous | HAS-capable receivers (responders only) |
| **Galileo EWSS** | Being introduced | Seconds to broadcast | Triggered by national civil protection; phones that support it. **We simulate it** |
| **Kinéis satellite IoT** | Yes (commercial) | **Minutes**, depending on satellite pass | Kinéis-enabled beacons and their API |
| **AI agents (LLM)** | Yes | ~6 s verify, ~28 s plan | API key; rules fallback if it's down |
| **Triage and routing** | Yes | **< 200 ms** per dispatch | Already built |

**How to answer "Can this run in real time?"**
> "Yes. Each source works at its real physical speed. Galileo positioning, gauges and SMS or Kinéis replies arrive in seconds to minutes. The elevation model is pre-loaded, so it's instant. Radar is the slow part: it isn't live video, a new image comes with the next satellite pass, and processed data is typically available within hours. That's exactly why we combine radar with the elevation model and the river gauge, which give a flood estimate *before* the next pass. Our agent tools are built as swappable data adapters: in the demo they read replay files, and in live mode the same tools would call Sentinel Hub, CEMS, the gauges and Kinéis. Each tool's code documents its live equivalent."

---

## 6. "Can you run it now for another place?"

**Honest answer:** *"Not with one click in this hackathon build, but it's a configuration change, not a new product."*

- The offline pipeline (`seed_kherson.py`) is written for one sector. The bounding box, event dates, radar image pair, gauge rise and demo time are constants at the top of the script.
- **To move to another flood:**
  1. set the new area and dates;
  2. pick a before/after Sentinel-1 pair;
  3. enter the gauge rise;
  4. re-run the pipeline, which downloads radar from CDSE, the DEM and OSM roads, then processes them;
  5. sanity-check the output.
- The synthetic residents and responders are generated automatically.
- **Time:** mostly downloads and processing, so hours rather than days. It is not instant, and we did not optimise it.
- **Real deployment:** the synthetic registry would be replaced by the civil protection agency's real vulnerable-resident list, and simulated responders by real fleet telemetry.
- **What doesn't change:** triage, routing, agents, the UI and the human gates are all location-independent.

**If asked "why not run it live right now?"**
> "The demo freezes one real event so judges can see a known disaster replayed with real satellite data, and so everything is reproducible offline without internet or API quotas. A live system swaps the replay files for the live adapters in the table above."

---

## 7. Likely judge questions, with short answers

1. **"Is the AI deciding who gets rescued?"**
   No. The ranking is a rule-based score with visible weights. Verdicts, ETAs and routes are deterministic code, and code assigns the units. The AI explains and drafts, and a human approves at two gates.
2. **"What if the AI is wrong or offline?"**
   Every agent step has a rule-based fallback that gives the same verdicts and scores. The header shows which mode is running. Code also overrides invalid AI suggestions (unknown person, unauthenticated unit, a unit used twice) and logs the change.
3. **"Why trust the flood map if radar is blind in cities?"**
   We don't rely on radar alone. The elevation model, anchored to the real river gauge, fills the city. Against an independent ICEYE map we get IoU 0.736 on the city bank and 0.893 overall, without tuning to it.
4. **"Why −18 dB?"**
   It's a common threshold for open water in Sentinel-1 VV backscatter. We applied it to a pinned before/after pair from the same orbit track so the two images are comparable.
5. **"Isn't the radar image from after your demo time?"**
   Yes. The 9 June image is about 72.6 h after our demo clock; it's a replay. We label it on screen. In a live event, radar evidence arrives with the next pass, which is why the elevation and gauge model comes first.
6. **"What does Galileo add?"**
   - **OSNMA:** a trust signal that a responder's position comes from authenticated Galileo signals, so we don't dispatch a unit with a failed check.
   - **HAS:** ~20 cm accuracy for equipped responder vehicles.
   - **EWSS:** a one-way warning broadcast to phones (simulated here).
   Don't say "spoof-proof".
7. **"How do people reply if EWSS is one-way?"**
   Through cell SMS, Kinéis satellite IoT beacons where networks are down, or field wardens.
8. **"Are the people real?"**
   No. 150 synthetic residents placed on real OSM residential buildings, marked "SYNTHETIC DATA". Olena was placed by a search rule to illustrate the survivability gap; her numbers are computed.
9. **"What's the survivability gap?"**
   When the time to walk to dry ground is longer than the time until water arrives. It's the heaviest factor (weight 2.0), because those people can't save themselves.
10. **"Why is the ETA 25 km/h?"**
    It's an assumed average road speed for a flooded city, labelled as an assumption. A live system would use live traffic or responder telemetry.
11. **"Why not just use Google Maps?"**
    Normal navigation doesn't know which roads are flooded. Our red route shows what it would do (crossing a flooded road); the green route avoids roads flooded at the demo time.
12. **"What about roads that flood later?"**
    We block only roads already flooded at 18:00. Roads that flood later stay open, so rescuers can use them before the water arrives. This is a known simplification: a route could still flood during the drive.
13. **"How does it scale to many alerts?"**
    Each alert gets its own verification run in parallel (up to 6 at once in the demo on one server). The production design scales agent workers horizontally with load, as the animation shows with simulated load.
14. **"Can you add wildfires?"**
    The Supervisor uses a specialist registry: adding a Fire agent means adding one entry plus its tools (e.g. Copernicus EFFIS fire data). Until then, fire alerts go to a human desk.
15. **"GDPR / privacy?"**
    The demo uses only synthetic people. A real deployment would use the agency's own vulnerable-resident registry under its legal basis, accessed only for the emergency. That governance is the agency's, not something we claim to solve.
16. **"How long does a plan take?"**
    About 6 s to verify alerts and about 28 s to build a plan with the live model; milliseconds in rule-based mode. The UI shows a working card with a timer while it runs.
17. **"Who is the customer / business model?"**
    Civil protection agencies and NGOs, with Italy as the pilot market. Use your Phase 5 deck numbers here; don't improvise figures.
18. **"Is Kinéis an EU space asset?"**
    No. It's a commercial satellite IoT constellation. We use it as one reply channel, not as part of the EU Space Programme.

---

## 8. Honest limitations (say them before a judge finds them)

- Radar image is a **replay** (after the demo time), and radar is nearly blind in the city.
- The elevation model is a **DSM-type** surface (it includes buildings and trees), and the water rise between start and crest is assumed **linear**.
- Exact gauge timings come from one source we haven't read directly.
- **Blocked roads are fixed at the demo time**; a road can flood during the drive.
- **ETA uses an assumed 25 km/h**; facilities' status is "not verified".
- **People, responders, alerts and Galileo EWSS are simulated.**
- **T_evacuate uses straight-line distance**, not walking routes.
- **One sector only** (Kherson); moving elsewhere needs a pipeline re-run.

---

## 9. Numbers cheat sheet

| What | Value |
|---|---|
| Hazard area | **65.94 km²** (14.39 km² city bank) |
| Radar new water | 18.28 km² raw / 6.65 km² cleaned (city: 2.39 / 0.32) |
| Radar share of hazard | ~10 % |
| Peak level | **5.37 m** (gauge 0.31 → 5.68 m) |
| Rise | 6 Jun 04:00 → 8 Jun 03:00 (47 h); demo time 6 Jun 18:00 |
| UNOSAT/ICEYE agreement (IoU) | **0.893** overall, **0.736** city bank (reference 60.40 km²) |
| Blocked roads | **16 segments, 4.39 km** |
| Residents / responders | 150 synthetic / 8 (6 OSNMA-authenticated) |
| Olena (P-001) | score **0.964**, water in **58.5 min**, walk-out **105.5 min**, gap **47 min** |
| Olena's rescue | **R-06**, ETA **14.7 min**, red route crosses **1** flooded road, to **F-10** |
| Agent plan | R-06 → Olena · boat R-05 → P-046 · R-01 → P-034 (14.2 min) |
| Alert verdicts (A-01…A-06) | 3 corroborated (one is a duplicate pair), 1 unconfirmed, 1 contradicted, 1 out of scope (fire) |
| LLM latency | ~6 s verify, ~28 s plan; rules mode in milliseconds |
| Tests | 34 passing |

---

## 10. Words to use and words to avoid

**Use:** corroborated · unconfirmed · contradicted · out of scope · rule-based priority score · rule-based credibility score · AI-assisted recommendation · simulated alert · replay imagery · one-way EWSS broadcast · OSNMA-authenticated (trust signal) · synthetic data.

**Avoid:** "fake" · "verified true" · "AI prediction" · "autonomous" · "real-time satellite" · "spoof-proof" · "EWSS check-in".
