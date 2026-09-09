# Competition Project Strategy: Four Vetted Ideas

Constraints assumed: home/online only, under $300, no wet lab, no university affiliation, software built with AI assistance, first deadlines fall 2026 through spring 2027, one core project staged across all competitions.

---

## Part 1: What actually wins these competitions

I looked at recent winners across all seven targets. The patterns are consistent and less flattering than the marketing suggests.

**ISEF 2025 top awards.** Gordon E. Moore Award ($50k): three Texas students built "Neuroflex," an EEG-controlled bionic prosthetic leg, validated against a real amputee classmate's gait. Yancopoulos Award ($100k): Adam Kovalčík, total synthesis of aza-C-nucleosides. Environmental Engineering first place: Bennet Huang and Jason Pan, autonomous AI-guided methyl-jasmonate pest control.

The Moore Award is the relevant model for you. It was buildable hardware plus AI plus a named human beneficiary, with measured comparison data. The Yancopoulos winner is not the model. That is a synthetic organic chemistry project requiring a real lab, and it represents the category you cannot compete in.

**Blunt version:** Biochemistry, Chemistry, Cellular/Molecular Biology, and Materials Science at ISEF are dominated by students with university lab placements. With home-only access you should target **Embedded Systems, Robotics and Intelligent Machines, Systems Software, Environmental Engineering, Biomedical Engineering, or Translational Medical Science**. Those categories reward instrumentation and validated measurement, which you can do at a kitchen table. Do not pick a project whose category you cannot win.

**Samsung Solve for Tomorrow (2025 US finals).** Of ten finalist teams: 60% used AI/ML, 60% used 3D printing, 40% IoT, 20% robotics. Themes were accessibility, public health, public safety, sustainability, mental health. Samsung rewards a *local, specific, named community problem* plus a working physical prototype plus a good video. It does not reward technical depth. Winners are usually "our town has X problem and we built Y."

**Conrad Challenge.** Categories include Health and Nutrition, Energy and Environment, and Currents of Change (water). Judging is roughly 50% innovation and 50% business viability. They award patent support, which tells you they want patentable inventions, not apps.

**Diamond Challenge and Blue Ocean.** Pure business. Judges are entrepreneurship faculty and investors. They care about the customer, the pricing, the go-to-market, and whether you talked to real buyers. Technical elegance scores near zero. Most winners have done actual customer discovery interviews.

**Congressional App Challenge.** 13,830 students, 4,650 apps, 394 districts in 2025. Winners include HealthBridge (healthcare resource finder), CanScreen (cancer screening info), AnemoDx (non-invasive anemia estimation), PhosTrack (phosphate quiz for dialysis patients), Fire Up (wildfire AI). The technical bar is low. This is won at the district level against maybe 10 to 30 local submissions. Treat it as nearly free if you already have an app, and do not spend a week optimizing for it.

### The shared DNA

Every project that clears all of these at once has the same shape:

1. **A physical device or measurement system** that costs an order of magnitude less than the incumbent.
2. **A specific, named population** that is currently unserved, not a general "millions of people."
3. **Quantitative validation against a reference standard**, which is what ISEF wants and what everyone else is impressed by without knowing why.
4. **A companion app**, which is your Congressional App Challenge entry and your demo.
5. **A buyer with a documented financial reason to pay**, which is Conrad, Diamond, and Blue Ocean.

The tension you need to manage: ISEF judges are actively unimpressed by business plans, and Diamond judges do not care about your physics. Same work, three different framings. Build once, present three ways.

---

## Part 2: The graveyard (ideas I killed, and why)

Worth reading. Most "clever cheap sensor plus ML" ideas already have a 2024 or 2025 paper. I checked these before proposing anything.

| Idea | Why it's dead |
|---|---|
| Nile Red microplastic detector | A 2025 paper published a portable Raspberry Pi + Nile Red + YOLOv8 detector at 94.8% accuracy. FIMAP already does multispectral polymer typing. Fully occupied. |
| Wearable autonomic dysreflexia detector for SCI | Excellent problem, but ETH Zurich and others published multimodal wearable AD detection in 2020, 2022, 2024, and 2025. No novelty left. |
| Smartphone anemia / jaundice / bilirubin | Commercialized (Picterus, BiliScreen) and a 2025 Congressional App Challenge winner already did anemia. |
| Non-invasive glucose | A twenty-year graveyard of well-funded failures. Do not. |
| Smartphone PPG blood pressure | Crowded and FDA-hostile. |
| Voice-based Parkinson's detection | The mPower dataset made this a homework assignment. Hundreds of papers. |
| Any water *purification* project | Under $300 with no wet lab, you cannot generate credible removal-efficiency data. Detection is feasible; purification is not. |
| Lithium battery thermal runaway detection | Validation requires deliberately abusing lithium cells. ISEF will reject it as a hazardous protocol, and it is a real fire risk in a house. |

---

## Part 3: The four ideas, ranked

---

## IDEA 1 (RECOMMENDED): Reperfusion-Guided Offloading

**One line:** A sub-$300 thermal imaging tool that measures how fast a person's tissue actually recovers blood flow after being compressed, and uses that to compute a personalized repositioning interval, replacing the arbitrary "turn every 2 hours" rule.

### The gap, in the literature's own words

From a 2023 systematic review and the 2019 international guideline: *"There is no decision-making tool for determining individualized repositioning frequencies"* and *"the optimal time interval between position changes has not yet been established."*

This is the whole thesis. Every hospital and nursing home in America turns bedbound patients every two hours. That interval is a convention from the 1940s with no evidence base. Some patients need 45 minutes. Some need four hours. Nobody measures which.

Note what this reframes. Everyone else in this space is building a **detector** (find the injury earlier). You are building a **decision tool** (prevent it by knowing when to move). Detection is crowded. The decision is genuinely open.

### The science

When you compress tissue, you occlude capillary flow. When you release, blood rushes back (reactive hyperemia) and skin temperature rises with a characteristic recovery curve. Healthy microvasculature reperfuses fast and uniformly. Compromised microvasculature (diabetes, age, prior injury, peripheral arterial disease) reperfuses slowly and *patchily*.

Your measured quantity is not a temperature. It is:
- **τ**, the thermal recovery time constant
- **Peak hyperemic amplitude** relative to baseline
- **Spatial heterogeneity of the recovery field**, which is the actual novel biomarker

That third one matters. A 2025 study measured sacral microvascular response to loading using photoplethysmography and spot infrared *thermometry*. Spot thermometry gives you one number. A thermal *image* gives you a 256x192 field, so you can quantify patchiness. Patchy reperfusion is the physical signature of microvascular damage, and no one has used it as a risk metric because until roughly 2023 a thermal camera with adequate resolution cost $3,000.

### Why now

Uncooled LWIR camera modules that were $3,000 in 2020 are now $150 to $250 (InfiRay P2 Pro, Topdon TC001, 256x192, roughly 50 mK sensitivity). This is the single biggest new capability available to a home builder and it is the reason this project is possible at your budget.

### Market and competitors

- 2.5 million US pressure injuries per year, roughly $26.8 to $27 billion in annual cost.
- Individual treatment cost $20,900 to $151,700 per injury.
- CMS classifies hospital-acquired stage 3/4 pressure ulcers as a "never event," meaning hospitals eat the entire cost.

Incumbents:
- **WoundVision Scout** (LWIR thermal imaging): approximately $61,000/year for three devices plus software.
- **Provizio SEM Scanner** (Bruin Biometrics, sub-epidermal moisture): FDA-cleared, but Arjo terminated its distribution agreement at the end of 2024 because the parties were "too far apart on expected commercial development."

That Provizio failure is important and you should know it before you pitch. It is evidence that **selling detection devices into hospitals is hard**, because the hospital already knows the patient is at risk and does not gain workflow value from another number. This is the strongest argument against a naive version of your project, and it is also why the decision-tool framing wins: you are not telling a nurse the patient is at risk, you are telling them *when to move them*, which changes their behavior.

### Your beachhead market (do not say "hospitals")

Two better entry points:

1. **Wheelchair users, especially people with spinal cord injury.** Roughly 300,000 Americans with SCI, lifetime pressure ulcer risk above 80%, no sensation to warn them. Convention says do a "pressure relief lift" every 15 to 30 minutes, also arbitrary. This population buys its own equipment, advocates loudly for itself, and adopts technology fast. Consumer sale, no hospital procurement cycle.
2. **Family caregivers of bedbound relatives.** 53 million unpaid US caregivers. Zero tools. They currently guess.

Sell to hospitals in year three, not year one. Say this in your Diamond and Blue Ocean pitches and judges will take you seriously, because most students say "we'll sell to hospitals" and cannot explain the sales cycle.

### The experiment you can actually run at home

This is the part that makes it an ISEF project rather than a product demo.

**Protocol:** Healthy volunteers, standardized non-painful load applied to the forearm or sacrum-adjacent area with a calibrated weight (a known mass over a known contact area gives you mmHg), held for a fixed duration, released, then thermal video for 5 minutes.

**Independent variables:** load magnitude (say 20, 40, 60 mmHg, bracketing the ~32 mmHg capillary closing pressure), load duration, and volunteer characteristics (age, BMI, smoking status, activity level).

**Dependent variables:** τ, peak amplitude, spatial heterogeneity index.

**Hypotheses you can test and publish:**
- τ increases monotonically with ischemic burden (load x duration).
- Spatial heterogeneity discriminates individuals better than mean temperature does.
- τ measured after a short benign load *predicts* the response to a longer load, which is the core claim of the whole product.

**Target N:** 30 to 40 volunteers. Classmates, family, a local senior center or gym if you can get access. Recruiting older adults is your highest-value move and also your hardest.

**Comparison arm:** run the standard static thermography metric (mean temperature, contralateral asymmetry) on the same data and show your dynamic metric outperforms it. Judges love a head-to-head against the published method.

### Deliverables per competition

| Competition | Framing |
|---|---|
| ISEF (Biomedical Eng. or Translational Medical Science) | The physiology study above, with the device as the instrument |
| Conrad (Health and Nutrition) | The device plus business plan; emphasize the patentability of the dynamic-response method |
| Samsung | "Our local nursing home / a family member developed a bedsore." Prototype plus video. |
| Diamond / Blue Ocean | Wheelchair-user beachhead, unit economics, customer interviews |
| Congressional App Challenge | The caregiver app: scan log, trend chart, personalized turn timer, alerts |

### Bill of materials (~$260)

| Item | Cost |
|---|---|
| InfiRay P2 Pro or Topdon TC001 thermal camera | $150 to $250 |
| Calibrated weights / force sensor (FSR or load cell + HX711) | $15 |
| 3D printed loading jig (library or school printer) | $10 |
| Misc. (indenter, mounting, reference thermometer) | $25 |

### Honest risks

- **Human subjects paperwork.** ISEF Form 4, SRC pre-approval, a Designated Supervisor. This is non-invasive minimal-risk research and it gets approved routinely, but start the paperwork in **September**, not February. This is the most common way good ISEF projects die.
- **Thermal cameras drift.** You need a stable ambient room, a reference emitter in frame, and a warm-up period. Budget two weeks just on measurement repeatability before collecting real data. Repeatability data is also a great slide.
- **You cannot prove clinical outcomes.** You cannot show your interval prevents ulcers without a patient trial. Do not claim it. Claim the biomarker and the mechanism, and be explicit about what the next study would be. Judges respect this; overclaiming is how students lose.

---

## IDEA 2: Fluorescence Source-Apportionment Scanner for Freshwater

**One line:** A sub-$150 handheld multi-excitation fluorometer that does not just detect contamination in a stream but estimates *what kind* it is (human sewage vs. livestock waste vs. natural organic matter vs. algal bloom), which is the question watershed managers actually cannot answer cheaply.

### The gap

Detecting fecal contamination via tryptophan-like fluorescence (TLF, excitation ~280 nm, emission ~355 nm) is well published, including low-cost devices. Do not build that; it exists.

The unsolved decision problem is **source attribution**. When a stream fails a bacteria test, the manager's next question is "is this a broken sewer line, a failing septic system, or cows?" The answer determines whether they spend $2 million on pipes or write a letter to a farmer. Current answer: microbial source tracking via qPCR, $200 to $500 per sample, weeks of turnaround, sent to a specialty lab.

### The physics you'd exploit

Different sources have distinguishable fluorescence fingerprints across multiple excitation wavelengths:
- **Tryptophan-like (280/355)**: microbial activity, present in all fecal sources
- **Optical brighteners (365/430)**: laundry detergent, present in human wastewater and *absent* in animal waste. This is the classic sewage tracer and it is underexploited in low-cost instruments.
- **Humic/fulvic (320-370 / 420-480)**: natural organic matter, the main confounder
- **Phycocyanin (620/650) and chlorophyll-a (440/685)**: cyanobacteria vs. green algae, which matters because only cyanobacteria produce microcystin

A ratio-based classifier over four or five channels can plausibly separate these. Nobody sells this under $1,000.

### Feasibility and BOM (~$110)

| Item | Cost |
|---|---|
| 275-280 nm UV-C LED (these were $200 five years ago) | $10 to $15 |
| 365 nm, 405 nm, 620 nm LEDs | $5 |
| Photodiode (TSL2591 or similar) or AS7341 11-channel spectral sensor | $15 to $25 |
| Bandpass filters (or filter glass / gel) | $30 |
| ESP32 + cuvettes + 3D printed light-tight housing | $40 |

### Validation at home (no biosafety issues, no human subjects)

Build calibration curves from defined standards you can legally buy: L-tryptophan powder (a supplement), humic acid, laundry detergent as an optical-brightener source, and live *Spirulina* and *Chlorella* cultures (both sold as food, both BSL-1). Make defined mixtures, train the classifier, then test blind on real samples from a creek, a storm drain, and a farm ditch.

Important: **do not culture environmental water samples.** Growing unknown organisms from a storm drain is a BSL-2 problem and ISEF will reject the protocol. Use commercial presence/absence test kits as your reference instead.

### Market

Roughly 50,000 US public water systems, plus state environmental agencies, lake associations, aquaculture, and beach programs. Harmful algal blooms alone cost the US economy an estimated several billion dollars annually. Existing multiparameter sondes (YSI EXO, Turner) run $5,000 to $20,000.

### Honest risks

- **Novelty is thinner than Idea 1.** Multi-channel fluorescence (EEM spectroscopy) source tracking is established science in academic labs with $50,000 spectrofluorometers. Your contribution is the low-cost implementation plus the classifier, which is a good engineering contribution but a weaker science contribution. This is an **Environmental Engineering** entry, not an Environmental Science one.
- **UV-C optics are finicky.** Most plastics and standard glass absorb at 280 nm. You need quartz or UV-transparent cuvettes, which adds cost. Verify this before committing.
- **Turbidity ruins fluorescence.** You will need a turbidity correction channel. This is a real technical problem and also a good thing to solve visibly in your writeup.

---

## IDEA 3: Adaptive Speech Recognition for Progressive Dysarthria

**One line:** A speech-to-text system for people whose speech is deteriorating (ALS, Parkinson's, MS) that continuously re-adapts as their voice changes, because a model trained today is wrong in six months.

### The state of play, honestly

Personalized fine-tuning of Whisper on dysarthric speech is well published. A 2025 case study cut word error rate from 128% (unusable) to 15.8% with 1.4 hours of adaptation data. The University of Illinois Speech Accessibility Project released large real-world dysarthric datasets. Google runs Project Relate. **The core idea is not novel.**

### What is still open

Two things:

1. **Progressive drift.** ALS speech degrades over months. Every published personalization result is a snapshot. Nobody has demonstrated continual adaptation that tracks deterioration without catastrophic forgetting. This is a legitimate open ML problem with a clean evaluation metric (WER over a longitudinal test set).
2. **The correction bottleneck.** Personalization needs labeled data. Standard practice is "the user corrects errors by typing." But people with ALS or advanced Parkinson's often have motor impairment too, so they cannot type either. A self-supervised or confidence-weighted correction loop that does not require typing is a real unsolved design problem.

### Why you might do it anyway

- **Cost: $0.** Public datasets (TORGO, UASpeech, Speech Accessibility Project), free compute tiers, no hardware, no human subjects, no SRC paperwork, no lab.
- **You can start tomorrow.** No procurement, no recruiting.
- **Strong Congressional App Challenge entry** and strong Samsung entry (assistive tech, named beneficiary).
- **Real market.** Roughly 3 million Americans with dysarthria. Eye-gaze AAC devices run $5,000 to $15,000.

### Why I ranked it third

Its ISEF ceiling is moderate. Systems Software judges see a lot of "we fine-tuned a foundation model" projects, and Google having a well-funded team on the exact problem is a hard thing to answer in a five-minute judging conversation. It also has no physical artifact, which hurts you at Conrad and Samsung, where a prototype you can hold matters.

**Use case:** this is your fallback if the human-subjects timeline on Idea 1 slips, or your secondary project if you want a zero-cost Congressional App Challenge entry running in parallel.

---

## IDEA 4: Medication Regimen Visual Verification for Home Caregivers

**One line:** A phone app that looks at the pills in a cup and verifies they are the right pills, for the right person, at the right time, against that person's actual prescribed regimen.

### The distinction that makes it non-obvious

Pill *identification* from images is solved and old (the NIH ran a pill image recognition challenge in 2016, and Drugs.com has an identifier). What is not solved is *verification*: given this person's regimen, is this specific handful correct right now? That includes look-alike/sound-alike confusion, duplicate therapy, a missing dose, and a pill that belongs to the other person in the house.

This is a decision problem wearing a recognition problem's clothes, which is the same structural reason Idea 1 works.

### Why now

On-device vision-language models became viable on consumer phones in 2025 and 2026. Three years ago this needed a server; now it can run locally, which matters enormously for a health app because it means no PHI leaves the phone. That is a real, defensible product claim and a good slide.

### Market

- 53 million unpaid US family caregivers, $600 billion/year in unpaid care.
- Roughly 40% of adults 65+ take five or more medications.
- Preventable adverse drug events run into the millions annually.
- Buyers: home health agencies, Medicare Advantage plans (they are penalized on medication adherence Star Ratings, so they have a hard dollar reason to pay), assisted living operators.

### Cost: near $0

Reference images from public NLM/NIH pill image data plus your own photographs. Evaluation is straightforward: top-1 accuracy, and false-approval rate on deliberately constructed look-alike confusion pairs, which is the metric that actually matters for safety and which nobody reports.

### Honest risks

- **Weakest ISEF fit of the four.** This is a good product and a mediocre science project. Its natural home is Congressional App Challenge, Samsung, Diamond, and Blue Ocean.
- **Regulatory shadow.** Anything that verifies medication edges toward FDA software-as-a-medical-device territory. For a competition this is fine and is actually a sophisticated thing to discuss, but know it is there.
- **Physical realism is hard.** Pills in a cup, poor lighting, overlapping, worn imprints. Your accuracy on clean reference images will be great and on real photos will be much worse. Report the real number.

---

## Part 4: My recommendation and the schedule

**Build Idea 1.** It is the only one of the four where I found an explicit statement in the clinical literature that the problem is unsolved, and where a $250 home setup can produce data that a research group with a $60,000 device has not produced. It has a physical prototype (Conrad, Samsung), a real physiology experiment (ISEF), an obvious app (Congressional App Challenge), and a market with a documented financial forcing function (Diamond, Blue Ocean).

**Run Idea 3 or 4 in parallel only if Idea 1's app is not ready by the Congressional App Challenge deadline.** Do not run two serious projects.

### Staging

| Window | Work |
|---|---|
| **Aug 2026** | Order the thermal camera. Start the ISEF human-subjects paperwork immediately (this is the long pole). Read the 5 to 10 core papers on thermography and pressure injury. |
| **Sep 2026** | Build the loading jig and imaging rig. Two full weeks on measurement repeatability alone. Draft the protocol. Submit to SRC. |
| **Oct 2026** | Pilot on 3 to 5 volunteers. Fix everything that breaks. Build the app (I can write the code). |
| **Nov 2026** | Congressional App Challenge submission (app). Conrad round 1. Samsung state entry. Begin full data collection. |
| **Dec 2026 to Jan 2027** | Full data collection, N=30+. Diamond Challenge submission. Customer discovery interviews with wheelchair users and caregivers, which you will reference in every business pitch. |
| **Feb 2027** | Analysis. Blue Ocean. Conrad finals prep. Regional science fair. |
| **Mar to May 2027** | State fair, then ISEF. Write the paper. |

### The two things most likely to kill this

1. **Starting the human-subjects paperwork late.** Start in August. This is not optional.
2. **Skipping customer discovery.** Diamond and Blue Ocean judges can tell in thirty seconds whether you have talked to a real user. Interview ten wheelchair users and five family caregivers by December. It costs nothing and it is the single highest-leverage hour-for-hour investment in the whole plan.

### One thing you should reconsider

You framed this as "I need to win." That framing will push you toward the project that looks most impressive to a judge. The reason I am recommending Idea 1 is not that it looks the most impressive; it is that if the reperfusion-kinetics biomarker holds up, you have a publishable finding and a patentable method that exists independently of whether any judge likes it. Optimize for the artifact that survives the competition season. The wins follow from that more reliably than the reverse.

---

## Sources

- [Regeneron ISEF 2025 Grand Awards](https://www.societyforscience.org/press-release/regeneron-isef-2025-grand-awards/)
- [Samsung Solve for Tomorrow 2025 National Finalists](https://news.samsung.com/us/samsung-solve-for-tomorrow-names-10-national-finalists-stem-competition-community-changing-ideas-ai-3d-printing-iot-robotics/)
- [2024-25 Conrad Challenge Awards](https://conrad.spacecenter.org/2025-challenge-winners/)
- [Congressional App Challenge 2025 winners (example district results)](https://suozzi.house.gov/media/press-releases/suozzi-announces-student-winners-2025-congressional-app-challenge)
- [Turning frequency in adult bedridden patients: a scoping review](https://pmc.ncbi.nlm.nih.gov/articles/PMC7949701/)
- [Turning and Repositioning Frequency to Prevent HAPIs: Systematic Review](https://journals.sagepub.com/doi/10.1177/00469580231215209)
- [Repositioning: International Guideline](https://www.internationalguideline.com/repositioning)
- [Use of Thermal Imaging to Identify Deep-Tissue Pressure Injury on Admission](https://pmc.ncbi.nlm.nih.gov/articles/PMC6716560/)
- [Medical thermography in the diagnosis of pressure ulcers: a narrative review](https://journals.cambridgemedia.com.au/jwm/volume-26-number-2/medical-thermography-diagnosis-pressure-ulcers-narrative-review/10.35279/jowm2025.26.02.07)
- [Sacral Microvascular Response in Older Adults Following Mechanical Loading](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12652665/)
- [Pressure ulcers cost the health system $26.8 billion a year](https://www.healthcarefinancenews.com/news/pressure-ulcers-cost-health-system-268-billion-year)
- [The WoundVision Scout](https://www.woundsource.com/product/woundvision-scout)
- [Arjo not extending distribution agreement for Provizio SEM Scanner](https://www.arjo.com/en-us/about-us/investors/newsroom/press-releases/2024/4824605-Arjo-not-extending-distribution-agreement-for-Provizio-SEM/)
- [Real-time detection of faecally contaminated drinking water with tryptophan-like fluorescence](https://www.sciencedirect.com/science/article/abs/pii/S0048969717332217)
- [Low-cost portable microplastic detection system with Nile Red and YOLOv8](https://www.sciencedirect.com/science/article/pii/S2772416625001986)
- [Detection of Autonomic Dysreflexia Using Multimodal Wearable Sensors](https://arxiv.org/abs/2508.03715)
- [Adapting Foundation ASR Models to Dysarthric Speech: A Case Study](https://arxiv.org/pdf/2606.31722)
- [Personalizing ASR for Dysarthric and Accented Speech with Limited Data](https://www.isca-archive.org/interspeech_2019/shor19_interspeech.pdf)
