# LIFELINE EU: Project Description

> **Context:** A 48-hour prototype for the 12th CASSINI Hackathon (*EU Space for Peace and Resilience*), Challenge #2: *Space-enabled crisis response and civil resilience*. Turin, Italy, 27–29 November 2026. Project name: LIFELINE EU (team ARIADNE).

## In One Sentence

A command console for civil protection agencies and humanitarian NGOs. It uses EU satellite data to map a disaster, works out which registered vulnerable people inside it haven't checked in or can't get out in time, and routes the nearest responder to them around flooded or destroyed roads.

## The Problem

When a dam is destroyed, a city is shelled or a flash flood hits:

- **Satellite maps** show *where* the damage is, usually hours later.
- **Warnings** are broadcast to everyone, assuming people can evacuate by themselves.
- **Nobody connects the two.** Who is inside the danger zone, hasn't answered, and can't leave before the water arrives? And can a rescuer reach them, given which roads are gone?
- In conflict zones, mobile networks fail and GNSS signals can be jammed or spoofed.

## Who It's For

- **Users:** Emergency operators at civil protection agencies (e.g., Italy's *Protezione Civile*, Ukraine's State Emergency Service) and humanitarian NGOs.
- **Customers (B2G / B2B):** Agencies that already hold registries of vulnerable residents, and NGOs with a legal duty of care for field staff. Sold as an annual licence per region or per seat. **Not a consumer app.**

## How It Works: Three Questions

1. **What happened, and where?** Sentinel-1 radar images from before and after the event show new water. The Copernicus elevation model (DEM) fills in flooded streets radar can't see between buildings, and estimates **when the water reaches each street**. Result: a hazard area and a list of blocked roads.
2. **Who needs help first?** A Galileo satellite warning goes out to the area. People reply over whatever still works (cell/SMS, satellite IoT trackers, wardens). An **explainable priority score** ranks everyone inside the area, especially people who stayed silent and people whose **time to evacuate is longer than the time until the water arrives** (the "survivability gap").
3. **How do we reach them?** The nearest available responder gets a route that avoids every blocked road. The UI shows it next to the "normal GPS" route that would drive into the flood.

## Features

| # | Feature | What it does | MVP tier |
| :--- | :--- | :--- | :--- |
| 1 | **Warning intake** | Operator receives a rough district-level warning; nothing is broadcast yet. | MUST |
| 2 | **Area scan & confirmation** | Hazard area from radar + elevation model, tagged by evidence; blocked roads; validation score. | MUST |
| 3 | **Targeted check-in** | Satellite warning to the hazard area only; replies tracked per person and per channel. | SHOULD |
| 4 | **Explainable triage & survivability gap** | Ranked rescue queue; each card shows *why* the person is ranked there. | MUST |
| 5 | **"Track & Protect" convoy mode** | Monitors NGO convoys; flags stalls or spoofing; draws a probable search zone if one goes silent. | STRETCH |
| 6 | **Damage-aware rescue routing** | Red "normal GPS" route vs. green safe route for the nearest trusted responder. | MUST |

## Use-Case Scenario (the Demo Story)

Real event, synthetic people: the **Kakhovka dam breach, 6 June 2023**, which flooded low-lying parts of **Kherson, Ukraine**.

1. **Warning:** The dam has been breached upstream and the water is still rising in Kherson. The operator opens the Kherson sector. The agency hasn't yet sent a targeted warning to its registered vulnerable residents. The scenario time shown is a labelled demo choice during the rise (spec §4).
2. **Scan:** The console shows Sentinel-1 radar before and after the breach. The hazard area appears along the Dnipro river, solid where radar confirms water and hatched where the elevation model predicts it. Roads already under water at the scenario time turn red. The status bar shows how much of the area radar confirms and how well our flood map agrees with the UN's official one (UNOSAT).
3. **Check-in:** The operator confirms and sends a targeted warning. Of 150 registered people, most reply "safe". Fifteen inside the hazard area stay silent.
4. **Triage:** First in the queue is **Olena, 78, wheelchair user**: inside the flood area, no reply for 22 minutes, and she needs longer to get out than the water needs to reach her street. Her two times are computed by the pipeline, not scripted, so the pitch quotes whatever the console shows.
5. **Dispatch:** The operator clicks *Dispatch*. A red dashed line shows the normal route across a flooded road; a green line shows the safe detour for the nearest trusted responder, then on to the nearest open hospital.

All registered people and responders are **synthetic** and labelled as such. They sit on the right (city) bank, because in June 2023 the left bank was under Russian occupation and Ukrainian civil protection couldn't operate there.

## EU Space Technologies and Their Honest Limits

| Technology | Role | Limit we respect |
| :--- | :--- | :--- |
| **Copernicus Sentinel-1** (radar) | Detects new water through cloud, smoke and darkness | Misses flooding between buildings |
| **Copernicus DEM** (elevation) | Fills radar gaps; estimates time until water arrives | Surface model (includes buildings), 30 m resolution |
| **Galileo EWSS** | Satellite warning broadcast when cell towers are down | **One-way**: phones can't reply through it |
| **Galileo OSNMA** | Responder and convoy receivers detect spoofed signals; shown as a trust signal | Doesn't prove that a location *reported to our server* is true |
| **Galileo HAS** | ~20 cm positioning for responder vehicles with HAS-capable receivers | Not available on ordinary phones; citizens' fixes are accurate to a few metres |
| **Kinéis** (commercial satellite IoT) | Return path for check-ins from wardens, NGO staff and high-risk residents | Commercial, not part of the EU Space Programme |

In the prototype, **all Galileo services and check-in replies are simulated**. Satellite imagery, elevation data and the road network are real.

## What Makes It Different

- **Other hackathon teams** stop at the map or the broadcast alert. We handle what comes after: who didn't answer, who can't get out, and who can reach them.
- **Existing products** (Everbridge, Crisis24, International SOS, Garmin inReach) do two-way check-ins or staff tracking. None of them combine satellite-derived hazard areas and timing with each person's mobility to rank who to rescue first and route responders around the damage. We can also take in their check-ins as another reply channel.

## Principles

- **Human in the loop:** The system ranks and suggests; operators decide and can override.
- **Explainable, not "AI magic":** A rule-based score with visible reasons. Learning the weights (ML calibration) is on the roadmap.
- **Honest about uncertainty:** Silence means "unknown", not "trapped". Evidence type and accuracy are always shown.
- **Privacy by design (GDPR Article 9):** The agency controls the data, registration is opt-in with minimal fields, hosting is in the EU, and per-person data is unlocked only for the affected area during an activated emergency.
