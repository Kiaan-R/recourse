# What Actually Wins the Congressional App Challenge

Researched the 2025 national Top Apps — selected by theCoderSchool from ~400 district winners. Your district is **NC-02, Rep. Deborah Ross**, and MotionBloom (the 2025 NC-02 winner) placed as **South Region Runner-Up** nationally. That's your bar.

---

## The winners, and what each one actually did

**National Winner — BoostT1D** (Aaron Prager, MA-04)
Type 1 Diabetes app. AI estimates carbs and insulin dose from food photos, analyzes glucose trends, recommends dose adjustments. Next.js, SwiftUI, PostgreSQL, Google AI, integrated with Nightscout for live CGM data.

**But here's the part that won it:** a **buddy feature** matching users by age, interests, and location, plus a **volunteer mentorship program** connecting newly diagnosed families with teens already managing T1D.

The national winner's edge was not the AI. It was the human layer on top of it.

**VERDIS** (South) — custom-built quadcopter with infrared camera, NDVI from stitched orthomosaic imagery, fine-tuned CNN for crop disease, LLM to help farmers interpret results.

**OptiSense** (Midwest) — non-invasive glucose monitoring. MAX30102 optical sensor, Nordic nRF52840 microcontroller, Bluetooth to a Swift app.

**Computerpreter** (West) — ASL to English chat. Random Forest for the 26 fingerspelled handshapes, bidirectional LSTM for dynamic signs.

**RoadWatch** (Top Creative) — Raspberry Pi cameras and dashcams detecting potholes and broken streetlights while you drive. Alerts the driver, auto-calls emergency services on a crash, and **aggregates the data onto map interfaces for local governments**.

**CoFIS** (Community Impact) — flood risk for **2.7 million river reaches**. Synthesizes NOAA, USGS, FEMA and USACE data. Runs the entire mapping and damage analysis **client-side in the browser** using WebAssembly, Web Workers and IndexedDB.

---

## Seven patterns, and where you stand on each

**1. Hardware is common but not required.**
Three of six built custom hardware. But the National Winner didn't, and the Community Impact Winner is a pure web app. **You do not need to bolt on a sensor.** Stop worrying about this.

**2. The national winner's differentiator was human connection, not technology.**
Buddy matching and peer mentorship. Every other entrant had a model. He had a community.

**This is your biggest gap.** Recourse currently ends the moment it hands over a letter. There's no follow-up, no peer, nothing after.

**3. Federal and public data synthesis is a proven winning formula.**
CoFIS won Community Impact by combining four federal agencies' data. That is *precisely* what you do with California DMHC and New York DFS — 103,606 adjudicated records. You're already executing the winning pattern and should say so louder.

**4. Client-side processing is explicitly respected.**
CoFIS called out running in the browser rather than server-side as what makes it distinct. Your on-device OCR plan and "nothing is stored" guarantee are the same play. Lean into it hard.

**5. Maps show up repeatedly.** RoadWatch and CoFIS both use them.

**6. Dual-sided products stand out.** RoadWatch serves drivers *and* transportation departments.

**7. Accessibility wins categories outright.** Computerpreter took the West on it. Your Spanish and accessibility plans aren't just nice, they're scoring.

---

## Where you're strong right now

- **Data depth nobody can match.** 103,606 government records. VERDIS trained a CNN; you modeled 25 years of adjudicated outcomes.
- **A real research finding.** Appeals lose on documentation gaps, not medical merit, and you proved it six independent times.
- **Rigor.** A calibrated model, 427 passing checks, and three documented bugs you caught and fixed. Almost no high schooler can talk about data leakage or subgroup failure.
- **Genuine national reach.** 56 jurisdictions.
- **A live public service.** The July 2026 federal outage warning is real and nobody else surfaces it.

## Where you're weak

- **No human layer.** The thing that won the national prize.
- **No reason to return.** One session, then gone.
- **Nothing accumulates.** The app doesn't get smarter as people use it.
- **The best work is invisible.** You couldn't find your own appeal letter.

---

## Five features worth building, ranked

### 1. Outcome reporting — a community loop that also builds a moat

After someone appeals, ask them what happened. Won, lost, still waiting.

Why this is the strongest idea on the list:

- It's the **human layer** that won BoostT1D the national prize, in a form that suits your product
- **It builds a proprietary dataset.** Every reported outcome is data no competitor has and no state publishes. Your model gets better as people use it. That's a compounding asset and a real answer to "what's your moat."
- It gives people a **reason to come back**
- It's the honest closing of the loop: we gave you a probability, tell us if we were right

Show it back as "347 people have reported outcomes. 71% of appeals filed with Recourse were overturned." That number becomes your headline, and it's *yours*.

### 2. Deadline tracking with reminders

Your research says missed deadlines are the number one way people lose. The app calculates the deadline and then does nothing about it. Save the case locally, count down, remind at 30 / 14 / 3 days.

Turns a one-time tool into something that stays with you through the whole process.

### 3. A real map

Claude Code was right to refuse to hand-draw state boundaries. That was good judgment. But the correct fix isn't to skip the map, it's to use **real public-domain boundary data** — the US Census TIGER files or the `us-atlas` TopoJSON package. Not fabricated, just downloaded.

Then show overturn rates by state, and highlight the five states plus territories hit by the federal outage. Matches the RoadWatch and CoFIS pattern.

### 4. Advocate mode

A view for people handling several cases: patient advocates, clinic billing staff, disease-org volunteers. Dual-sided, like RoadWatch. Also your realistic distribution channel, since one advocate brings dozens of patients.

### 5. Spanish, done properly

Not machine-translated UI strings. Real translation of the legal and medical terms, with someone fluent reviewing it. Roughly 42 million Spanish speakers in the US, and language barriers correlate strongly with never appealing at all.

---

## The answer to "what does this actually help with"

You keep asking, which means the app isn't answering it. Here's the version for your 3-minute video:

> **Four out of five insurance denials that get challenged turn out to be wrong. Nine out of ten people never challenge them.**
>
> Not because they don't care. Because they don't know they can, they don't know the deadline, and they don't know what to say.
>
> Recourse tells you in three minutes: whether you can fight it, exactly how long you have, what your real odds are based on 103,606 government records, what evidence has actually won cases like yours, and it writes the letter.

Then show one real person's case start to finish. Don't tour the features.

---

## Revised tab structure

Four tabs, bottom nav on mobile:

1. **Check** — triage, deadline, odds
2. **Build my appeal** — the interactive evidence builder (its own tab, as you asked)
3. **Explore** — the data, with the map
4. **Help** — rights guide, local resources, find-help

Settings menu holds appearance, language, accessibility, methodology, and sources.

---

## Sources

- [Meet the 2025 CAC Top Apps Winners](https://www.congressionalappchallenge.us/meet-the-2025-cac-top-apps-winners-presented-by-thecoderschool/)
- [CAC Judging Rubric](https://www.congressionalappchallenge.us/wp-content/uploads/2022/09/CAC-Judging-Rubric.pdf)
- [MotionBloom wins NC-02 2025](https://www.congressionalappchallenge.us/25-nc02/)
