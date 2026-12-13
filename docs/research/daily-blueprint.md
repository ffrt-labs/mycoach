# Huberman Lab *The Daily Blueprint*: what MyCoach adopts

Status: research basis for Coaching principles `v2` (Dec 2026), shipped in `src/mycoach/prompts/principles/v2.md` with bundled prompt templates `v9` (#296). It reviews *The Daily Blueprint* (Huberman Lab, 2023, 10 pages), a second tier-2 source next to the *Neural Network Digest Vol. 1* behind `principles/v1.md`. It sorts each Blueprint item into: already covered, adopted, or rejected. Every adopted item is traced to tier-1 evidence, per [METHODOLOGY](../METHODOLOGY.md#adding-or-changing-a-rule). Read this doc next to the `v1` audit, [coaching-principles.md](coaching-principles.md), which several decisions build on.

How this was produced: the PDF was read in full and compared line by line with `principles/v1.md`, the `v1` audit and [health-metrics.md](health-metrics.md). The new claims were then checked against primary sources, and a grilling session turned the findings into the decisions below. Figures taken only from an abstract or a secondary summary are marked *(unverified)*.

**Scope rule (decided):** adopt only items that have tier-1 evidence and that a fitness coach can act on. Rejected items are listed with the reason, so nobody adds them later on the source's authority alone.

## 1. Already covered by `v1` (no change)

| Blueprint item | `v1` principle |
|---|---|
| Wake at the same time (±1 h), weekends included | #1 |
| Morning outdoor light; light around sunset; dim lights and screens at night | #2 |
| Cool, dark bedroom (Blueprint: 1–3 °C cooler than usual) | #5 |
| NSDR 10–30 min, including after night waking | #8 |
| Physiological sigh (double inhale, long exhale) | #13 |

## 2. Adopted

### 2.1 Naps: short, and under 60 min

- **Blueprint:** keep naps to 20 min or less to avoid sleep inertia; naps are optional.
- **Primary sources:** Brooks 2006, *Sleep* ([doi](https://doi.org/10.1093/sleep/29.6.831)), lab study after restricted sleep: a 10-min nap gave the largest immediate benefit; 20- and 30-min naps caused sleep inertia first *(unverified)*. Yamada 2015, *Sleep* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4667384)): naps ≥60 min/day were associated with higher mortality, while shorter naps were not. Both are already cited in the audit.
- **Decision:** replace `v1`'s "under 90 min" (rated *contested* in the audit) with the audit's follow-up #1: short naps (10–20 min) are best for alertness; keep any nap under 60 min. The trigger is unchanged and still has no input channel (audit follow-up #10).

### 2.2 After a poor night: keep the athlete moving, lighter

- **Blueprint:** don't sleep in more than 1 h, get morning light, delay caffeine, exercise in the morning, and in the afternoon nap or do NSDR instead of more caffeine. The aim is to protect the *next* night.
- **Primary sources:**
  - Craven 2022, *Sports Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9584849)), meta-analysis: sleep of ≤6 h cut exercise performance by 7.56% on average. This is the basis of `v1` #19, which the audit rates *supported*.
  - Thomas 2020, *JCI Insight* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC7098792)), n=52: five days of morning exercise advanced the body clock by about 0.6 h, while evening exercise did not; the effect varies with chronotype.
  - No study was found that tests morning exercise as recovery from a single poor night.
- **Decision:** merge `v1` #19 with the Blueprint. When the `poor_night` flag is set:
  1. wake within 1 h of the usual time;
  2. get outside light in the morning;
  3. if a session is planned, keep it but make it easier (Zone 2 or reduced volume), ideally in the morning. Skip it only if HRV is also below the athlete's Garmin baseline band.
  4. in the afternoon, take a nap (10–20 min) or do NSDR.

  "Make the work up later in the week" stays from `v1`.
- **Trigger (computed in code):** `poor_night` is true when last night's Garmin sleep duration is at or below `POOR_NIGHT_MAX_SLEEP_H = 6`. **Study-derived:** this is the ≤6 h exposure in Craven 2022. Sleep score and awake time stay as context for the model, not as triggers: the sleep score is a proprietary Garmin composite (tier 3).
- **Caveat:** Garmin tends to overestimate sleep, so the flag can miss some short nights. A missed flag leaves the plan unchanged, which is the safe side.

### 2.3 Cyclic sighing as a daily practice

- **Blueprint:** physiological sighing for 5 min a day improves sleep, lowers resting heart rate and lifts mood.
- **Primary source:** Balban 2023, *Cell Rep Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9873947)), remote RCT of 5 min a day for a month. Cyclic sighing improved positive mood and lowered resting respiratory rate more than mindfulness meditation did, and the effect grew with consecutive days of practice. Stanford's summary reports **no heart-rate change** in any group, which contradicts the Blueprint's "lower resting heart rate". Huberman is a co-author.
- **Decision:** add a stress principle: 5 min of cyclic sighing a day for a couple of weeks. The coach may say it is associated with better mood and calmer breathing. It must never promise a better HRV or a lower resting heart rate. Once the athlete says they are doing it, the coach stops suggesting it.
- **Trigger (computed in code):** HRV below Garmin's `lowUpper` for `LOW_HRV_STREAK_DAYS = 3` or more consecutive days. This is the same condition as [health-metrics.md §3](health-metrics.md) rule 5 (recovery block), so the coach suggests sighing alongside the recovery block. The 3 days are a **convention**. Each night's own reading (`hrv_last_night_ms`) is compared with that day's `lowUpper`, since the 7-day average below `lowUpper` is already Garmin's Low status. A missing night or threshold sets no flag.
- **Not adopted:** "athlete reports stress" as a trigger. MyCoach has no channel for self-reported stress yet (audit follow-up #10).

### 2.4 Walking after meals

- **Blueprint:** a 5–30 min walk after lunch "to increase metabolism" and get more light.
- **Primary sources:**
  - Buffey 2022, *Sports Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9325803)), meta-analysis of 7 acute crossover trials: light walking breaks lowered post-meal glucose and insulin more than standing or sitting did.
  - Engeroff 2023, *Sports Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC10036272)), meta-analysis of 8 RCTs (n=116): exercise after a meal lowered the glucose rise more than exercise before it (SMD 0.47).
  - A later meta-analysis ([PubMed 38548105](https://pubmed.ncbi.nlm.nih.gov/38548105/)) found no difference between before and after a meal, so the timing question is open.

  Walking compared with sitting is supported; the 5–30 min range is a **convention**.
- **Decision:** add it to the step principle. When the 7-day step average is below target, the coach suggests 5–15 min walks soon after meals as the easiest way to close the gap. It may mention a smaller post-meal blood-sugar rise, worded as "associated with" and with no glucose numbers: the trials used mostly healthy people, and MyCoach doesn't measure glucose. At or above target, the coach doesn't bring it up, and extra effort goes to Zone 2 and strength ([health-metrics.md §2](health-metrics.md)).
- **Trigger (computed in code):** `summarize_steps` in `coaching/steps.py` already computes the 7-day average against the target; its `below_target` reaches the prompt as a "Below target: yes/no" line, so the model doesn't compare the numbers itself.

### 2.5 Morning light: minutes as rough guides

- **Blueprint:** within 30–60 min of waking, outside: 5–10 min on a sunny day, 10–15 min when cloudy, up to 30 min when overcast. Never stare at the sun.
- **Evidence:** the audit rates `v1` #2 *weak/extrapolated*. No study sets minute counts (Windred 2024, *PNAS*, supports bright days and dark nights in general).
- **Decision:** reword `v1` #2 with the weather-based minutes, labelled as rough guides, plus "never look straight at the sun". There is still no trigger and no weather data. This is the audit's follow-up #7.

### 2.6 Habits are judged over the week

- **Blueprint:** consistency matters more than perfection; aim for at least 85% of days.
- **Evidence:** a framing, not a finding. It fits [ADR 0005](../adr/0005-completion-is-measured-per-week.md) (Completion is measured per week).
- **Decision:** add one line to the principles preamble: habits are judged over the week, not the day. A single missed morning or late night isn't worth a comment; the coach raises a habit only when the athlete misses it on most days of the week. This is a tone and threshold rule for the coach. It is not a tracked metric and doesn't appear in the email.

## 3. Rejected

| Blueprint item | Why rejected |
|---|---|
| Delay caffeine 90–120 min after waking | No study tests it. Caffeine and sleep researchers say the evidence is thin and no study has set an optimal timing ([U. Arizona](https://psychiatry.arizona.edu/node/1960)). The `v1` 8–10 h cutoff before bed stays (audit #3). |
| Higher-carb dinner to promote sleep | Afaghi 2007, *Am J Clin Nutr* ([PubMed](https://pubmed.ncbi.nlm.nih.gov/17284739/)), n=12: a high-GI meal 4 h before bed shortened sleep onset (9.0 vs 17.5 min). The same group's follow-up found that very low-carb meals also shortened it ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5621741)). The evidence is small and contradictory, and MyCoach doesn't track meals. |
| Lower-carb lunch to avoid an afternoon crash | No primary source given or found. MyCoach doesn't track meals. |
| 1 L of water in the morning with a pinch of salt | No primary source given or found. Salt advice is unsafe for people with hypertension. |
| Cyclic hyperventilation for alertness | Risk of blacking out (the Blueprint itself warns about shallow-water blackout and panic attacks). No training use. |
| Screen at eye level, 40 Hz binaural beats, deep work 1–4 h after waking, exercise before deep work | Productivity advice, outside the scope of a fitness coach. |

## References

- Afaghi 2007, *Am J Clin Nutr* [crossover]: [PubMed](https://pubmed.ncbi.nlm.nih.gov/17284739/)
- Balban 2023, *Cell Rep Med* [RCT]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9873947)
- Brooks 2006, *Sleep* [repeated-measures lab study]: [doi](https://doi.org/10.1093/sleep/29.6.831)
- Buffey 2022, *Sports Med* [systematic review, meta-analysis]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9325803)
- Craven 2022, *Sports Med* [systematic review, meta-analysis]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9584849)
- Engeroff 2023, *Sports Med* [systematic review, meta-analysis of RCTs]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC10036272)
- Huberman Lab, *The Daily Blueprint* (2023) [tier 2, expert synthesis]
- Thomas 2020, *JCI Insight* [lab study]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC7098792)
- Windred 2024, *PNAS* [prospective cohort]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC11513964)
- Yamada 2015, *Sleep* [meta-analysis of cohorts]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4667384)
