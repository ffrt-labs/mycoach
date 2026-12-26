# Methodology

How MyCoach decides what to track, how it reads the data, and what it is allowed to advise. This is a rule as well as a description: every new metric, threshold or coaching rule has to pass [the checklist at the end](#adding-or-changing-a-rule) before it merges.

## 1. Principle

MyCoach only tracks, flags or advises on things that published evidence supports, and it says how strong that evidence is. When the evidence is weak, the coach says so or stays quiet. When a number is shown, code computed it from the athlete's own data.

## 2. Evidence hierarchy

| Tier | What counts | How MyCoach uses it |
|------|-------------|---------------------|
| **1. Primary research** | Peer-reviewed meta-analyses and systematic reviews first, then large cohort studies and RCTs, then validation studies for device accuracy | Sets what is tracked, the thresholds, and how much a change has to be before it counts |
| **2. Expert synthesis** | Protocol summaries by recognised researchers and practitioners: the *Huberman Lab Neural Network Digest*, and later professional guidelines (e.g. ACSM) and other expert reviews | The source of practical protocols (habit rules, timing, doses of training). Each adopted rule should trace back to tier 1 where tier 1 exists |
| **3. Device-proprietary scores** | Garmin Body Battery, Stress, Training Readiness, Training Status: composites with no published outcome validation | Context only. Never a trigger on their own, never a target |

When sources disagree, the higher tier wins. When a tier-2 rule conflicts with tier-1 evidence, the rule is reworded or dropped.

Further rules:

- **Associations stay associations.** Most outcome evidence is observational and population-level, so the coach writes "associated with", never "causes". It never diagnoses, and it never compares the athlete to other people.
- **A figure that couldn't be checked is marked.** If only an abstract or a secondary summary could be read, the figure is marked *(unverified)* in the research notes.
- **Attribution has to be real.** A claim is credited to a source only if that source makes it. For example, the research found no Huberman guidance on weight or waist, so none is attributed to him.

## 3. From data to advice

```mermaid
flowchart LR
  subgraph In["Observed health facts"]
    G[Garmin Connect<br/>sleep, HRV, RHR, steps,<br/>VO2max, activities + HR zones]
    L[Logger<br/>performed sets]
    B[Body page<br/>waist, weight, strength tests]
    LC[Life context<br/>illness, travel]
  end
  G & L --> R[Reconciliation<br/>one Canonical activity per session]
  R --> D
  B --> D
  LC --> D
  subgraph D["Derived summaries (code)"]
    D1[Personal baselines<br/>HRV band, 7-day RHR]
    D2[Trends<br/>VO2max 8 weeks, body EMA]
    D3[Weekly volumes<br/>Zone 2 minutes, steps avg]
    D4[Regularity<br/>wake-time spread]
  end
  D --> T{Triggers<br/>does the data give<br/>a reason?}
  P[Coaching principles<br/>tier 2, versioned] --> T
  T --> C[LLM writes Coach notes<br/>interprets, never computes]
  C --> O[Briefing · plan ·<br/>post-workout · recap]
  D -. same numbers, rendered by code .-> O
```

1. **Ingest.** Garmin and the Logger write immutable source records, which the health side reconciles into the Observed athlete record. Body-page readings are entered directly. Illness and travel are told to the coach as Life context (see [architecture.md](architecture.md)).
2. **Derive.** Code turns raw readings into the signals the evidence supports. These are personal baselines rather than population norms, rolling averages rather than single nights, and trends over a window long enough to beat device error. Each summary lives in its own module (`coaching/hrv.py`, `zone2.py`, `resting_hr.py`, `sleep_regularity.py`, `steps.py`, `vo2max.py`, `body.py`, `strength.py`), and every threshold is a named constant there.
3. **Trigger.** A Coaching principle or coach rule is used only when its trigger condition holds in the derived data. With no trigger, the coach doesn't bring it up.
4. **Interpret.** The LLM gets the derived numbers and writes Coach notes: judgments, instructions and Guardrails, in typed, length-limited slots. It never computes or restates a number itself. The email shows the same numbers, rendered by code.
5. **Measure.** The coach's output is checked against what the athlete actually did (Completion, Substitution, Adherence scores), and every run is traced in Langfuse.

## 4. Coaching principles

The [Coaching principles](../src/mycoach/prompts/principles/v2.md) are the coach's habit rules. They come from two tier-2 sources, the *Huberman Lab Neural Network Digest Vol. 1* (Toolkit for Sleep, Foundational Fitness Protocol, The Science & Use of Cold Exposure) and Huberman Lab's *The Daily Blueprint* (since `v2`), and are appended to the system message of every coaching operation.

- **Each principle has a trigger.** It's written after "When:" and names the data that has to show it, e.g. *wake times vary by more than about 1 h*. Principles without a trigger are background, mentioned briefly and not every day. A trigger written as a name is a flag computed in code: `poor_night` (last night's sleep at or under `POOR_NIGHT_MAX_SLEEP_H = 6`, `recovery_data.py`) and `low_hrv_streak` (HRV below Garmin's `lowUpper` for `LOW_HRV_STREAK_DAYS = 3` nights running, `hrv.py`). The steps block states whether the 7-day average is below target. Missing data sets no flag.
- **Habits are judged over the week.** One missed morning or late night isn't worth a comment; the coach raises a habit only when it is missed on most days of the week.
- **The coach doesn't nag.** It never repeats a principle the athlete already follows.
- **No supplements.** The coach never recommends a supplement or a dose. It only refers to one the athlete already reports taking.
- **Versioned.** The file is `principles/v2.md` (`PRINCIPLES_VERSION` in `prompt_builder.py`); `v1.md` is kept as it was seeded. A change is a new version with golden prompt files ([ADR 0003](adr/0003-langfuse-source-of-truth-for-coaching-prompts.md)).

**Evidence status: tier 2, traced to tier 1 in [research/coaching-principles.md](research/coaching-principles.md).** Each principle is marked supported, weak/extrapolated or contested, and each threshold is labelled study-derived or convention. Of the `v1` principles, 8 are supported, 7 weak/extrapolated and 4 contested (naps under 90 min, no evening strength training, Zone 2 180–200 min, jet lag); the supplement rule is a policy. The three flagged earlier:

- **Zone 2 at 180–200 min a week: contested.** The volume sits inside WHO's 150–300 min of moderate activity, but Storoschuk 2025 (*Sports Med*) disputes that Zone 2 is the optimal intensity, and Garmin's default zones rarely match lactate-defined Zone 2.
- **Minute counts for morning light: weak/extrapolated.** Windred 2024 (*PNAS*) supports bright days and dark nights in general; no study sets the minutes.
- **No cold immersion 6–8 h after lifting: supported; the window is a convention.** RCTs and meta-analyses show post-lifting cold immersion blunts hypertrophy, but every trial applied it within minutes, so the 6–8 h gap is untested.

The same doc maps each principle to the prompt variables and code constants that feed its trigger ([Where each principle is used](research/coaching-principles.md#where-each-principle-is-used)). Suggested rewordings and the gaps that mapping shows are listed under its [Follow-ups](research/coaching-principles.md#follow-ups). Each needs a new principles version.

**`v2` changes, traced in [research/daily-blueprint.md](research/daily-blueprint.md).** Naps go from "under 90 min" to short naps (10–20 min), any nap under 60 min (Brooks 2006, Yamada 2015). Morning light minutes are labelled rough guides. The poor-sleep half of the old poor-sleep-or-stress principle and the NSDR principle become one poor-night principle on the `poor_night` flag: keep a planned session but easier, skip only with HRV also below the band (Craven 2022; study-derived ≤6 h). Cyclic sighing is added on `low_hrv_streak`, worded as associated with better mood and calmer breathing, never a lower HRV or resting heart rate (Balban 2023; the 3 nights are a convention). Walks of 5–15 min after meals are suggested only when steps are below target (Buffey 2022, Engeroff 2023).

## 5. What we track and how we read it

Ranked by the strength of the outcome evidence × how well a Garmin watch or a tape measure can measure it. The full evidence, with citations and the reasoning behind each decision, is in [research/health-metrics.md](research/health-metrics.md).

| Metric | Key evidence | How MyCoach reads it |
|--------|--------------|----------------------|
| VO2max | Strongest modifiable mortality predictor (Mandsager 2018) | 8 weekly means. A 4-week change of 1 ml/kg/min or less is steady (Garmin is off by about 5–8%) |
| Weekly Zone 2 / HR zones | The lever that moves VO2max. Huberman: ≥150–200 min/wk plus 1 hard session | Mon–Sun minutes in zone 2 from every sport against a target (default 180) |
| Resting HR | RR 1.09 per +10 bpm (Zhang 2016) | 7-day average and its trend. Today ≥5 bpm above the average counts as elevated |
| Waist / waist-to-height | Visceral-fat proxy, HR about 1.11 per +10 cm independent of BMI (Jayedi 2020) | Waist-to-height against 0.5. A change counts at 2 cm or more |
| Sleep regularity | Predicted mortality better than duration (Windred 2024) | SD of wake time over 7 nights (at least 5): ≤30 min regular, ≤60 variable, else irregular |
| Daily steps | Benefit levels off around 8–10k/day under 60 (Paluch 2022) | 7-day average against a target (default 10,000), flagged when below it. ±10% is device noise |
| Strength tests | Grip −5 kg → HR 1.16 (Leong 2015) | Grip (best hand), dead hang and carry. Each is due after 90 days |
| Sleep duration | U-shaped risk (Cappuccio 2010) | Stored and in the prompt. 6 h or less is a poor night (`poor_night`, Craven 2022). Garmin sleep stages are unreliable |
| HRV | Good daily readiness signal, weak long-term outcome evidence for wearables | 7-day average against Garmin's personal baseline band. A drop counts only alongside elevated RHR or poor sleep. 3 nights running below `lowUpper` is a low-HRV streak |
| Weight | Can't tell fat from muscle on its own | A trend over at least 2 weeks, read next to waist |
| Vitals check | Overnight breathing rate and resting HR shift with illness, but alerts are often false (Miller 2020, Oura fever model 2024) | Last night's resting HR, HRV and sleeping breathing rate against the athlete's own baseline. Two off together prompt "Feeling ill?" in the briefing, on at most two mornings running, never a diagnosis |
| Weekly strength minutes | Lowest mortality at about 30–60 min/wk (Momma 2022) | Mon–Sun minutes of gym activity, watch-only sessions included, against a 30 min floor. The coach speaks up only after two weeks running below it, with no illness or trip |
| Body Battery / Stress | Proprietary, no outcome validation | Tier 3, context only |

## 6. Limits

- **One athlete, observational evidence.** The research describes populations. MyCoach applies it to one person's trend against their own baseline, which is a judgment, not a prediction.
- **Device error.** Wrist step counts are about ±10%. Garmin VO2max is off by about 5–8%. Sleep stages are unreliable, though sleep onset and offset are usable. Garmin's default HR zones aren't lactate-defined. The thresholds in §5 are wider than these errors on purpose.
- **Missing data.** With no baseline yet, or with too few readings, the coach says so and doesn't infer anything.
- **Not medical advice.** MyCoach doesn't diagnose. For illness it tells you to rest and ramps you back. It doesn't treat.

## Adding or changing a rule

A new metric, a new threshold, a new or reworded Coaching principle, or a coach rule in a prompt template merges only when all of these hold:

1. **Source and tier.** The change cites its source with a link (DOI, PubMed or PMC for tier 1) and names the tier. A tier-2 rule names the tier-1 evidence behind it, or says that there isn't any.
2. **Recorded.** The evidence and the decision are added to [research/health-metrics.md](research/health-metrics.md), or to a sibling doc in `docs/research/`, and §5 above is updated if the change affects a tracked metric.
3. **Trigger.** A coach rule names the data condition that triggers it.
4. **Computed by code.** Any number the rule depends on is computed in a coaching module as a named constant. The LLM is never asked to work it out.
5. **Versioned and tested.** A prompt or principles change ships as a new bundled version with golden files (ADR 0003), and the constant has a test.

## References

Every source is cited with a link in [research/health-metrics.md](research/health-metrics.md), and the sources behind the Coaching principles in [research/coaching-principles.md](research/coaching-principles.md). The sources quoted above:

- Huberman Lab, *Neural Network Digest Vol. 1*: Toolkit for Sleep; Foundational Fitness Protocol; The Science & Use of Cold Exposure
- Huberman Lab, *The Daily Blueprint* (2023)
- Balban 2023, *Cell Rep Med*: cyclic sighing
- Craven 2022, *Sports Med*: sleep loss and exercise performance
- Mandsager 2018, *JAMA Netw Open*: cardiorespiratory fitness and mortality
- Zhang 2016, *CMAJ*: resting heart rate and mortality
- Jayedi 2020, *BMJ*: waist circumference and mortality
- Windred 2024, *Sleep*: sleep regularity and mortality
- Windred 2024, *PNAS*: daytime and night-time light exposure
- Paluch 2022, *Lancet Public Health*: daily steps and mortality, 15 cohorts
- Leong 2015, *Lancet*: grip strength and mortality
- Cappuccio 2010: sleep duration and mortality
- Storoschuk 2025, *Sports Med*: Zone 2 intensity
