# Coaching principles: primary-source audit

Status: research basis for #285 (Dec 2026). It audits every principle in the bundled principles file (`src/mycoach/prompts/principles/v1.md`, `PRINCIPLES_VERSION = "v1"`). The principles come from the *Huberman Lab Neural Network Digest Vol. 1*, which [METHODOLOGY §2](../METHODOLOGY.md#2-evidence-hierarchy) puts at **tier 2**. This doc traces each one back to tier-1 research where tier-1 research exists, and says so where it doesn't. It also maps each principle to the data and code that feed its trigger in the app.

How this was produced: every source was looked up in PubMed (or Crossref, if PubMed doesn't index it) to confirm the title, journal, DOI and study design. Abstracts were read for all of them except Piñero 2024, where only the title and journal could be checked. Where PubMed Central had the open full text, the figures quoted here were checked against it. Figures taken only from an abstract are marked *(unverified)*. Every outcome number is observational and population-level unless the design says RCT or lab study: "associated with", never "causes".

**Evidence statuses** (exactly one per principle):

- **Supported**: tier-1 evidence backs the principle's claim in the direction and roughly the setting the principle uses.
- **Weak/extrapolated**: the mechanism or a nearby finding is real, but nobody tested the principle as written (dose, timing or setting), or the only tests are small or uncontrolled.
- **Contested**: tier-1 evidence disagrees with the principle or with part of it, in a case the coach could actually meet.

**Thresholds** are labelled **study-derived** (with the source) or **convention** (a round number or practitioner rule that no study set).

Rewording or dropping a principle is out of scope here: it needs a new `PRINCIPLES_VERSION` and golden files ([ADR 0003](../adr/0003-langfuse-source-of-truth-for-coaching-prompts.md)). Changes that the audit suggests are listed under [Follow-ups](#follow-ups).

## Summary

| # | Section | Principle | Evidence | Thresholds |
|---|---|---|---|---|
| 1 | Sleep | Fixed wake time; bed when sleepy | Supported | >~1 h spread: convention |
| 2 | Sleep | Outside light after waking and late afternoon; dim lights at night | Weak/extrapolated | 30–60 min after waking: convention |
| 3 | Sleep | No caffeine 8–10 h before bed | Supported | 8–10 h: study-derived for ~100 mg *(unverified)*; too short for pre-workout doses |
| 4 | Sleep | Alcohol degrades sleep | Supported | none |
| 5 | Sleep | Cool, dark room, removable layers | Supported | none |
| 6 | Sleep | Naps under 90 min or skip | **Contested** | 90 min: convention; evidence points to <30 and <60 min |
| 7 | Sleep | Alertness ~1 h before bedtime is normal | Supported | ~1 h: convention |
| 8 | Sleep | NSDR 10–30 min after a poor night | Weak/extrapolated | 10–30 min: convention |
| 9 | Timing | No hard resistance training late in the evening | **Contested** | "late": undefined; studies point to ≤1–4 h before sleep |
| 10 | Timing | No cold immersion 6–8 h after lifting | Supported | 6–8 h: convention, untested |
| 11 | Cardio | Zone 2 180–200 min/week | **Contested** | 180–200 min: convention, inside WHO's 150–300 min |
| 12 | Cardio | HIIT only with movements done in perfect form | Weak/extrapolated (no tier-1 evidence found) | none |
| 13 | Recovery | Physiological sigh between hard sets | Weak/extrapolated | none |
| 14 | Recovery | 3–5 min slow breathing after a session | Weak/extrapolated | 3–5 min: convention |
| 15 | Recovery | Static stretching 30–60 s holds, ≥3×/week | Supported | 30 s: study-derived; 60 s and 3×/week: convention |
| 16 | Cold | ~11 min/week in 2–4 sessions of 1–5 min, early, end on cold | Weak/extrapolated | 11 min: observed habit, not a tested dose |
| 17 | Travel | Live on destination clock; light, caffeine and training on local time | **Contested** | ≥3 h shift: convention (expert consensus definition) |
| 18 | Illness | Mild cold ≤50% or skip; sick skip; ramp back 3–7 days | Weak/extrapolated | 50% and 3–7 days: convention |
| 19 | Illness | Poor sleep or acute stress: skip or go easier, make up later | Supported | none |
| 20 | Out of scope | Never recommend a supplement or dose | N/A (policy, not a claim) | none |

Tally: 8 supported, 7 weak/extrapolated, 4 contested, 1 N/A.

The three principles already flagged in [METHODOLOGY §4](../METHODOLOGY.md#4-coaching-principles) are #2 (morning light minutes), #10 (cold-after-lifting window) and #11 (Zone 2).

## Where each principle is used

No principle has a place of its own in the app. `operation_system_prompt()` in `coaching/prompt_builder.py` appends the whole principles file to the system message of **every** coaching operation: daily briefing, post-workout, weekly recap, cardio plan and gym adjustment. What differs is whether an operation's prompt carries the data a principle's trigger needs.

This section and its two tables describe the app as audited under `v1`, before #296: the bundled template versions named below (daily briefing `v8`, post-workout `v5`) are that state, not the current one. Since `v2` (#296, [daily-blueprint.md](daily-blueprint.md)), the daily briefing and post-workout prompts are on bundled templates `v9`, which add a `recovery_flags` variable: `poor_night` (`recovery_data.py`, `POOR_NIGHT_MAX_SLEEP_H = 6`) now feeds #8 and #19's poor-sleep half, which `v2` merges into one poor-night principle, and `low_hrv_streak` (`hrv.py`, `LOW_HRV_STREAK_DAYS = 3`) feeds the new cyclic-sighing principle. The steps block states "Below target" for the new post-meal walk principle.

Prompt variables that carry trigger data, by operation (bundled templates under `v1`: daily briefing `v8`, post-workout, weekly recap and cardio plan `v5`, gym adjustment `v4`):

| Variable | Holds | Operations |
|---|---|---|
| `health_data` | Today's Garmin snapshot: sleep score, duration, awake time, wake time, HRV band, resting HR, avg stress | Daily briefing |
| `health_context` | The same snapshot for the workout day | Post-workout |
| `health_trends` | The same fields, one block per recent day | Daily briefing, weekly recap, cardio plan, gym adjustment |
| `sleep_regularity_summary` | Wake-time SD over 7 nights, labelled regular / variable / irregular | Daily briefing |
| `zone2_summary` | This week's and last week's Zone 2 minutes against the target | Daily briefing |
| Activity lists (`recent_activities`, `weekly_activities`, `last_week_activities`, `last_week_cardio`, `activity_data`) | Each activity with its start time, sport and duration | All five, one list each |
| `life_context` | Open and recent illness and travel episodes, their notes, the ramp-back and the jet-lag flag | All five |
| `body_summary` | Body-page readings and their free-text notes | Daily briefing |

How each principle's trigger is fed:

| # | Principle | Trigger data | Computed in code |
|---|---|---|---|
| 1 | Fixed wake time | `sleep_regularity_summary`; sleep score and wake time in `health_data` / `health_trends` | Yes: `sleep_regularity.py` (`WINDOW_NIGHTS = 7`, `MIN_NIGHTS = 5`, `VARIABLE_MAX_MINUTES = 60`). "Sleep score drops after a late night" is left to the model |
| 2 | Light | None (no trigger) | n/a |
| 3 | Caffeine | Sleep score and awake time from the health variables; "mentions caffeine or pre-workout drinks" has **no input channel** | No |
| 4 | Alcohol | Sleep score and HRV band from the health variables; "reports drinking" has **no input channel** apart from free-text notes. The daily briefing's HRV coach rules also name alcohol as a cause | No |
| 5 | Cool, dark room | Awake time from the health variables; no night-waking count | No |
| 6 | Naps | Athlete report only: **no input channel**, and naps aren't among the health fields sent to the prompt | No |
| 7 | Pre-bed alertness | None (no trigger) | n/a |
| 8 | NSDR | Sleep score, duration and awake time from the health variables | No (the model judges "low" and "short") |
| 9 | No late strength training | Activity start times plus next-night sleep score and HRV in `health_trends` | **No**: the model has to match sessions to nights itself |
| 10 | No cold after lifting | None (no trigger); cold exposure isn't recorded | n/a |
| 11 | Zone 2 target | `zone2_summary` | Yes: `zone2.py`, target `settings.zone2_weekly_target_minutes` (default 180). **Daily briefing only**, not the cardio plan |
| 12 | HIIT form | None (no trigger) | n/a |
| 13–15 | Sigh, slow breathing, stretching | None (no trigger); background advice, most relevant to post-workout | n/a |
| 16 | Cold exposure | None (no trigger) | n/a |
| 17 | Jet lag | `life_context`: a trip whose shift is ≥3 h is tagged "jet lag, apply the jet-lag principles" | Yes: `life_context.py` `JET_LAG_MIN_SHIFT_HOURS = 3`, shift derived from the trip's time zone |
| 18 | Illness | `life_context`: illness episodes (`mild` / `sick`) and the ramp-back day with its load % | Yes: `life_context.py` `RAMP_BACK_MIN_DAYS = 3`, `RAMP_BACK_MAX_DAYS = 7`, `RAMP_BACK_FIRST_DAY_PCT = 50`, `RAMP_BACK_LAST_DAY_PCT = 90`. Mild gives 3 days, sick gives its own length clamped to 3–7, and the last day is extended while HRV is below baseline or resting HR is elevated. The daily briefing template adds coach rules for ill and travel days |
| 19 | Poor sleep or acute stress | Sleep from the health variables; "acute stress" has **no input channel** except Garmin's avg stress, which METHODOLOGY §2 rules out as a trigger on its own (tier 3) | No |
| 20 | No supplements | Athlete report only | n/a (policy) |

Gaps this mapping shows (also in [Follow-ups](#follow-ups)):

- **Triggers with no input channel.** #3, #4, #6, #19 and #20 depend on what the athlete reports, but MyCoach has nowhere to report caffeine, drinking, naps or stress. The only free text that reaches a prompt is a Life context episode's note and the Body page notes.
- **A trigger the model has to compute.** #9 asks the model to match evening sessions to the following night's sleep and HRV. That breaks METHODOLOGY's "computed by code" rule.
- **Zone 2 is missing from the cardio plan.** #11 says "suggest where to add it", but `zone2_summary` reaches only the daily briefing, not the operation that schedules cardio.
- **Sleep triggers are strongest in the daily briefing.** Only the daily briefing gets `sleep_regularity_summary`, so #1's wake-time spread can't fire anywhere else. The other operations see raw per-day sleep fields at most.

## Sleep

### 1. Wake at the same time every day; bed when first sleepy

> When: wake times vary by more than about 1 h, or sleep score drops after a late night.

- **Primary sources:**
  - Windred 2024, *Sleep* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC10782501)), prospective cohort, UK Biobank accelerometry, n=60,977. Compared with the least regular quintile, the top four Sleep Regularity Index quintiles had 20–48% lower all-cause mortality. Regularity predicted mortality better than duration.
  - Phillips 2017, *Sci Rep* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5468315)), observational, 61 students. Irregular sleepers had melatonin onset about 2.5 h later and lower academic performance *(unverified)*.
  - Roenneberg 2012, *Curr Biol* ([doi](https://doi.org/10.1016/j.cub.2012.03.038)), large cross-sectional survey: social jetlag (weekday vs weekend timing) is associated with higher BMI *(unverified)*.
- **Evidence: supported.** Large cohort data tie regular sleep timing to lower mortality, and smaller observational data link irregular timing to a later body clock. Both are observational, and no trial tested an anchored wake time against outcomes. "Go to bed when first sleepy" matches stimulus-control practice from CBT for insomnia, but no source was checked for it here.
- **Thresholds:** **convention.** Windred measured regularity with the SRI, not the SD of wake time, so no study sets "about 1 h". The trigger matches the `sleep_regularity.py` constants (`VARIABLE_MAX_MINUTES = 60`), which are themselves a convention.

### 2. Outside light within 30–60 min of waking and in the late afternoon; dim bright lights late at night

> Advice only, no trigger.

- **Primary sources:**
  - Windred 2024, *PNAS* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC11513964)), prospective cohort, n=88,905, a week of wrist light sensors. Compared with the darkest half, the brightest day-light decile had all-cause mortality HR 0.66–0.83, and the brightest night-light decile had HR 1.21–1.34. The paper makes no claim about morning minutes.
  - Wright 2013, *Curr Biol* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4020279)), field study (camping): natural light alone pulled the clock about 2 h earlier *(unverified)*.
  - Khalsa 2003, *J Physiol* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2342968)), lab phase-response curve, n=21: light after the core-temperature minimum advances the clock, light before it delays it.
  - Gooley 2011, *J Clin Endocrinol Metab* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3047226)), lab, n=116: room light (<200 lux) before bed delayed melatonin onset in 99% of people and shortened melatonin duration by about 90 min *(unverified)*.
  - Chang 2015, *PNAS* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4313820)), crossover RCT: reading a light-emitting e-reader before bed delayed sleep onset and the clock compared with a printed book.
  - Hébert 2002, *J Pineal Res* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3925650)), lab crossover, n=12: a week of bright daytime light reduced night-time melatonin suppression by light (to 41% vs 53% of baseline) *(unverified)*. This is the closest test of the "daytime light buffers evening light" idea behind the late-afternoon advice.
- **Evidence: weak/extrapolated.** Bright days and dark nights are well supported, in cohort and lab data. The specific protocol isn't: no study tested light within 30–60 min of waking against outcomes, and the late-afternoon slot rests on one small lab study of a whole week of daytime light.
- **Thresholds:** 30–60 min after waking: **convention**. No minute counts for light come from a study.

### 3. No caffeine 8–10 h before bed

> When: poor sleep score or long awake time and the athlete mentions caffeine or late workouts with pre-workout drinks.

- **Primary sources:**
  - Gardiner 2023, *Sleep Med Rev* ([doi](https://doi.org/10.1016/j.smrv.2023.101764)), systematic review and meta-analysis, 24 studies. Caffeine reduced total sleep by 45 min and sleep efficiency by 7%. To avoid losing sleep, coffee (107 mg) should be taken ≥8.8 h before bed and a standard pre-workout serve (217.5 mg) ≥13.2 h before bed *(unverified)*.
  - Gardiner 2025, *Sleep* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC11985402)), double-blind randomised crossover, 23 men. 100 mg had no significant effect even 4 h before bed. 400 mg delayed sleep when taken within 12 h of bed and fragmented sleep within 8 h. People didn't perceive the disruption.
  - Drake 2013, *J Clin Sleep Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3805807)), randomised crossover: 400 mg disrupted sleep even when taken 6 h before bed.
- **Evidence: supported.** A meta-analysis and RCTs agree that caffeine late in the day costs sleep, in a dose-dependent way.
- **Thresholds:** 8–10 h is **study-derived** for a cup of coffee (Gardiner 2023's 8.8 h). It's **too short for pre-workout drinks** (13.2 h) and for 400 mg (up to 12 h, Gardiner 2025), and the trigger names exactly those drinks. See [Follow-ups](#follow-ups).

### 4. Alcohol degrades sleep

> When: the athlete reports drinking and sleep score or HRV drops.

- **Primary sources:**
  - Gardiner 2025, *Sleep Med Rev* ([doi](https://doi.org/10.1016/j.smrv.2024.102030)), systematic review and meta-analysis, 27 studies. Even a low dose (≤0.5 g/kg, about two drinks) delayed and reduced REM sleep, worse at higher doses. Effects on total sleep time and wake after sleep onset were too uncertain to call *(unverified)*.
  - Ebrahim 2013, *Alcohol Clin Exp Res* ([doi](https://doi.org/10.1111/acer.12006)), narrative review: alcohol shortens sleep onset and disrupts the second half of the night *(unverified)*.
  - Pietilä 2018, *JMIR Ment Health* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5878366)), real-world observational, n=4,098, within-person: nights with alcohol had lower HRV and higher HR in the first 3 h of sleep than nights without, and more so at higher doses.
- **Evidence: supported.** A meta-analysis shows a dose-response on sleep architecture, and a large within-person study shows the HRV drop the trigger looks for.
- **Thresholds:** none in the principle.

### 5. Cool, dark room with removable layers

> When: repeated night waking or high awake time.

- **Primary sources:**
  - Okamoto-Mizuno 2012, *J Physiol Anthropol* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3427038)), narrative review of lab studies: with normal bedding, heat increases wakefulness and cuts deep and REM sleep, and humid heat is worse. Cold with bedding barely changes sleep stages.
  - Mason 2022, *PNAS* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8944904)), lab crossover: one night with 100 lux light during sleep raised night-time HR, lowered HRV and raised next-morning insulin resistance compared with <3 lux.
  - Windred 2024, *PNAS* (above): brighter nights were associated with higher mortality.
- **Evidence: supported.** Lab studies support a dark room, and that heat disrupts sleep. "Cool" is better described as "not hot": the evidence is about avoiding heat, not about a cold optimum.
- **Thresholds:** none. "Removable layers" is a practical **convention** that fits the review's point about bedding.

### 6. Naps under 90 min, or skip them

> When: the athlete reports long naps alongside poor night sleep.

- **Primary sources:**
  - Yamada 2015, *Sleep* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4667384)), dose-response meta-analysis, 11 prospective cohorts, n=151,588. Naps ≥60 min/day were associated with higher cardiovascular disease (RR 1.82) and all-cause mortality (RR 1.27) than no nap. Naps <60 min were not. The cardiovascular curve was J-shaped, lowest around 30 min *(unverified)*.
  - Brooks 2006, *Sleep* ([doi](https://doi.org/10.1093/sleep/29.6.831)), repeated-measures lab study, n=24, after restricted sleep. A 10-min nap gave the most immediate benefit; a 30-min nap caused sleep inertia first *(unverified)*.
  - Milner 2009, *J Sleep Res* ([doi](https://doi.org/10.1111/j.1365-2869.2008.00718.x)), narrative review: short naps improve alertness and performance; longer naps bring sleep inertia *(unverified)*.
- **Evidence: contested.** The tier-1 data put the line well below 90 min: <60 min for long-term risk (observational, open to reverse causation from illness), and 10–20 min for alertness without grogginess. A 60–90 min nap passes the principle but falls in the range the meta-analysis associates with risk.
- **Thresholds:** 90 min is a **convention** (one sleep cycle). The study-derived figures are <60 min (Yamada 2015) and 10–20 min (Brooks 2006).

### 7. Feeling alert about 1 h before usual bedtime is normal and passes

> No trigger.

- **Primary sources:**
  - Lavie 1986, *Electroencephalogr Clin Neurophysiol* ([PubMed](https://pubmed.ncbi.nlm.nih.gov/2420557/)), lab ultrashort sleep-wake schedule: a "forbidden zone" for sleep around 20:00–22:00, followed by an abrupt "sleep gate" *(unverified)*.
  - Shekleton 2013, *J Clin Sleep Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3601314)), lab constant routine, n=31: performance improved in the ~3 h before melatonin onset (the wake maintenance zone), despite more time awake.
- **Evidence: supported.** The evening wake maintenance zone is a well-replicated lab finding. The advice not to push past the first sleepiness after it has no direct test; it's a reasonable reading of Lavie's sleep gate.
- **Thresholds:** ~1 h is a **convention**. The lab window is about 3 h long and ends at melatonin onset (Shekleton 2013), so it covers more than the last hour before bed.

### 8. NSDR (10–30 min) after a poor night or night waking

> When: low sleep score, short sleep or high awake time.

- **Primary sources:**
  - Kjaer 2002, *Brain Res Cogn Brain Res* ([PubMed](https://pubmed.ncbi.nlm.nih.gov/11958969/)), PET study, n=8: yoga nidra lowered raclopride binding in the ventral striatum by 7.9%, which the authors read as a 65% rise in dopamine release *(unverified)*. It doesn't measure sleep or recovery.
  - Datta 2021, *Natl Med J India* ([PubMed](https://pubmed.ncbi.nlm.nih.gov/34825538/)), RCT, n=41 with chronic insomnia: yoga nidra improved sleep about as much as CBT-I over the trial *(unverified)*.
  - Rusch 2019, *Ann N Y Acad Sci* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC6557693)), meta-analysis of 18 RCTs: mindfulness meditation improved sleep quality against non-specific controls (ES 0.33), but not against evidence-based sleep treatments.
- **Evidence: weak/extrapolated.** Practices like NSDR help sleep over weeks in insomnia trials. Nobody tested a single 10–30 min session after a poor night as a recovery tool, and the dopamine figure comes from 8 people.
- **Thresholds:** 10–30 min: **convention**.

## Timing

### 9. No hard resistance training late in the evening

> When: sleep score or HRV drops on nights after evening strength sessions.

- **Primary sources:**
  - Stutz 2019, *Sports Med* ([doi](https://doi.org/10.1007/s40279-018-1015-0)), systematic review and meta-analysis, 23 lab studies. Evening exercise did not harm sleep overall; slightly more deep sleep. Vigorous exercise ending ≤1 h before bed may impair sleep onset and efficiency *(unverified)*.
  - Leota 2025, *Nat Commun* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC12000559)), observational wearable study (WHOOP), n=14,689, 4 million nights. Later and harder exercise was associated with later sleep onset, shorter sleep, higher night-time HR and lower HRV. Sessions ending ≥4 h before sleep onset showed no association. Two authors are WHOOP employees.
  - Alley 2015, *J Strength Cond Res* ([doi](https://doi.org/10.1519/JSC.0000000000000750)), small randomised crossover: 30 min of resistance training at 07:00, 13:00 or 19:00 didn't change sleep stages, and all improved sleep compared with no exercise *(unverified)*.
- **Evidence: contested.** The lab meta-analysis and the one resistance-specific trial find no harm from evening training; the large wearable study finds an association within about 4 h of sleep. The trigger (act only when this athlete's sleep or HRV drops after evening sessions) is a good fit for evidence that varies between people.
- **Thresholds:** "late in the evening" has no number. The study-derived windows are ≤1 h before bed (Stutz 2019) and <4 h before sleep onset (Leota 2025).

### 10. No ice bath or cold immersion 6–8 h after lifting

> "It blunts strength and hypertrophy gains. Cold showers are fine; cold before training is fine."

- **Primary sources:**
  - Roberts 2015, *J Physiol* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4594298)), RCT, 21 men, 12 weeks. 10 min of cold water immersion (CWI) after each session reduced gains in strength and muscle mass compared with active recovery, and blunted anabolic signalling *(unverified)*.
  - Fyfe 2019, *J Appl Physiol* ([doi](https://doi.org/10.1152/japplphysiol.00127.2019)), RCT, 16 men, 7 weeks: CWI blunted type II fibre hypertrophy but not 1RM strength *(unverified)*.
  - Grgic 2023, *Eur J Sport Sci* ([doi](https://doi.org/10.1080/17461391.2022.2033851)), meta-analysis, 10 studies: CWI attenuated strength gains (ES −0.23). With whole-body CWI the difference wasn't significant (ES −0.08) *(unverified)*.
  - Malta 2021, *Sports Med* ([doi](https://doi.org/10.1007/s40279-020-01362-0)), systematic review and meta-analysis: regular CWI harmed resistance-training strength outcomes (SMD −0.60) but not endurance outcomes *(unverified)*.
  - Piñero 2024, *Eur J Sport Sci* ([doi](https://doi.org/10.1002/ejsc.12074)), systematic review and meta-analysis of CWI and hypertrophy. Not indexed in PubMed; only the title was checked *(unverified)*.
- **Evidence: supported** for the effect: RCTs and meta-analyses show regular post-lifting CWI blunts hypertrophy. The strength half of the claim is mixed (Fyfe 2019; whole-body subgroup in Grgic 2023).
- **Thresholds:** 6–8 h is a **convention**. Every trial applied cold within minutes of training; no study tested a time gap, so the safe window is unknown. "Cold showers are fine" and "cold before training is fine" have **no tier-1 evidence found**.

## Cardio

### 11. Weekly Zone 2 target 180–200 min

> When: weekly Zone 2 is well short of the target, suggest where to add it.

- **Primary sources:**
  - Bull 2020, WHO guidelines, *Br J Sports Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC7719906)), guideline built on systematic reviews: 150–300 min/week moderate, or 75–150 min vigorous, or a mix.
  - Arem 2015, *JAMA Intern Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4451435)), pooled analysis of 6 cohorts, n=661,137: 1–2× the guideline minimum was associated with 31% lower mortality, levelling off at 3–5× (39%).
  - Storoschuk 2025, *Sports Med* ([doi](https://doi.org/10.1007/s40279-025-02261-y)), narrative review: current evidence doesn't support Zone 2 as the optimal intensity for mitochondrial capacity; higher intensities matter more at low training volumes. One author advises a company in this field.
  - Milanović 2015, *Sports Med* ([doi](https://doi.org/10.1007/s40279-015-0365-0)), meta-analysis, 28 studies: HIIT raised VO2max more than continuous endurance training *(unverified)*.
  - Jamnick 2020, *Sports Med* ([doi](https://doi.org/10.1007/s40279-020-01322-8)), critical review: fixed percentages of max HR don't reliably land in a given intensity domain.
- **Evidence: contested.** The weekly volume is well supported: it sits inside WHO's moderate range and the cohort dose-response. The idea that Zone 2 specifically is the intensity to chase is disputed (Storoschuk 2025, Milanović 2015), and MyCoach reads Garmin's default HR zones, which aren't lactate-defined (METHODOLOGY §6).
- **Thresholds:** 180–200 min is a **convention**. It falls inside the study-derived 150–300 min of moderate activity (WHO 2020), and the code default is 180.

### 12. HIIT only with movements done in perfect form

> No trigger.

- **Primary sources:**
  - Rynecki 2019, *J Sports Med Phys Fitness* ([doi](https://doi.org/10.23736/S0022-4707.19.09407-6)), US emergency-department surveillance (NEISS): HIIT-type injuries rose 144% between 2007–11 and 2012–16, in step with HIIT's popularity *(unverified)*. This is ecological, with no exposure denominator.
- **Evidence: weak/extrapolated (no tier-1 evidence found).** No tier-1 evidence was found comparing injury risk by HIIT modality or technique. The rule is a sensible precaution, not a tested one.
- **Thresholds:** none.

## In-session and recovery

### 13. Physiological sigh between hard sets

- **Primary sources:**
  - Balban 2023, *Cell Rep Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9873947)), remote RCT, 5 min a day for a month at rest. Cyclic sighing improved mood and lowered respiratory rate more than mindfulness meditation. Huberman is a co-author.
  - Li 2016, *Nature* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4852886)), mouse study: the brainstem circuit that generates sighs. Mechanistic only.
- **Evidence: weak/extrapolated.** The only trial is a daily resting practice measured over weeks. No study tested sighing between sets to lower heart rate or improve the next set.
- **Thresholds:** none.

### 14. 3–5 min slow breathing after a session

- **Primary sources:**
  - Laborde 2022, *Neurosci Biobehav Rev* ([doi](https://doi.org/10.1016/j.neubiorev.2022.104711)), systematic review and meta-analysis, 223 studies: slow breathing raised vagally mediated HRV during a session, right after one session and after multi-session programmes *(unverified)*.
  - Zaccaro 2018, *Front Hum Neurosci* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC6137615)), systematic review: slow breathing is associated with greater parasympathetic activity and relaxation *(unverified)*.
- **Evidence: weak/extrapolated.** Slow breathing reliably shifts HRV towards parasympathetic activity at rest. Whether it speeds recovery after training wasn't found tested.
- **Thresholds:** 3–5 min: **convention**.

### 15. Static stretching: 30–60 s holds per major muscle group, ≥3×/week, long exhales

- **Primary sources:**
  - Bandy 1997, *Phys Ther* ([doi](https://doi.org/10.1093/ptj/77.10.1090)), RCT, n=93, 6 weeks: 30-s hamstring stretches increased range of motion; 60 s, or stretching 3 times a day, added nothing *(unverified)*.
  - Thomas 2018, *Int J Sports Med* ([doi](https://doi.org/10.1055/s-0044-101146)), systematic review, 23 studies: weekly time (≥5 min a week) and frequency (≥5 days a week) drive range-of-motion gains; time per session doesn't *(unverified)*.
  - Garber 2011, ACSM position stand, *Med Sci Sports Exerc* ([doi](https://doi.org/10.1249/MSS.0b013e318213fefb)), guideline: 60 s total per exercise, ≥2 days a week *(unverified)*.
- **Evidence: supported.** RCTs and a systematic review show regular static stretching increases range of motion. "Long exhales during the hold" has **no tier-1 evidence found**.
- **Thresholds:** 30 s is **study-derived** (Bandy 1997). 60 s is a **convention**: Bandy 1997 found no gain over 30 s. ≥3×/week is a **convention** between ACSM's ≥2 days and Thomas 2018's ≥5 days.

## Cold exposure

### 16. About 11 min a week over 2–4 sessions of 1–5 min, early in the day, ending on cold; never within 6–8 h after lifting

- **Primary sources:**
  - Søberg 2021, *Cell Rep Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8561167)), cross-sectional lab study, 8 experienced winter-swimming men vs 8 controls. The swimmers reported 2–3 sessions a week, **11 min/week total cold-water time** (mean 1.4 min per immersion) and **57 min/week of sauna**. They showed greater cold-induced thermogenesis. Checked against the full text.
  - Šrámek 2000, *Eur J Appl Physiol* ([doi](https://doi.org/10.1007/s004210050065)), lab study, 1 h head-out immersion at 14 °C: plasma noradrenaline +530% and dopamine +250% *(unverified)*. The exposure is far longer than the principle's.
  - Esperland 2022, *Int J Circumpolar Health* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9518606)), review of 104 studies: mostly small, single-sex samples with varied protocols. Some beneficial metabolic effects, nothing conclusive.
  - Buijze 2016, *PLoS One* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5025014)), RCT, n=3,018: a daily hot-to-cold shower (30–90 s) cut self-reported sickness absence by 29%, but not illness days. Duration didn't matter.
- **Evidence: weak/extrapolated.** The 11 min is what 8 winter swimmers did, alongside regular sauna, in a cross-sectional study. Nobody tested it as a dose. Health effects of deliberate cold are small and inconsistent across studies.
- **Thresholds:** 11 min/week is an **observed habit** (Søberg 2021), not an effective dose. 2–4 sessions of 1–5 min: **convention**, loosely matching Søberg's 2–3 sessions. "Early in the day" and "end with cold": **convention**. Ending on cold is not a finding of the Søberg paper. 6–8 h after lifting: **convention** (see #10).

## Travel

### 17. Jet lag: live on the destination clock from day one

> Light in the destination's morning, dim light in its late evening, caffeine cutoff on local time, hard training in the local morning or afternoon and never late in the local evening. When: a time-zone shift of 3 h or more.

- **Primary sources:**
  - Sack 2007, AASM review, *Sleep* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2082105)), systematic evidence review: treatments for jet lag disorder fall into prescribed sleep scheduling, circadian phase shifting (timed light, melatonin) and symptomatic medication *(unverified)*.
  - Eastman & Burgess 2009, *Sleep Med Clin* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2829880)), narrative review built on phase-response curves: after flying **8 or more time zones east**, the clock often shifts the wrong way (antidromic re-entrainment), for example when light lands before the body-temperature minimum.
  - Roach & Sargent 2019, *Front Physiol* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC6684967)), review with model schedules: right after flying 8 h east, the body-temperature minimum falls around local midday, so the traveller should **avoid sunlight before midday** and seek it 3–6 h after.
  - Youngstedt 2019, *J Physiol* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC6462487)), lab phase-response curve, n=101: exercise at 07:00 or 13:00–16:00 advanced the clock; exercise at 19:00–22:00 delayed it. Delays help westward adjustment.
  - Janse van Rensburg 2020, *Br J Sports Med* ([doi](https://doi.org/10.1136/bjsports-2019-101635)), systematic review: 22 studies, only 12 of them in athletes *(unverified)*. Janse van Rensburg 2021, *Sports Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8279034)), expert consensus statement, defines jet lag as following travel across **three or more** time zones.
- **Evidence: contested.** Shifting sleep, light and activity to the destination is supported. Two parts of the blanket rule conflict with the phase-response evidence: morning light after large eastward shifts (≥8 h) can push the clock the wrong way, and evening training *helps* after westward travel, where a delay is wanted.
- **Thresholds:** ≥3 h is a **convention**: it comes from an expert consensus definition (Janse van Rensburg 2021), not a study. "From day one" is a **convention**: the reviews time light by the body clock, not the local clock, for the first days after a large shift.

## Illness and stress

### 18. Mild cold: train at ≤50% or skip; truly sick: skip; ramp back over 3–7 days

- **Primary sources:**
  - Weidner 1998, *Med Sci Sports Exerc* ([doi](https://doi.org/10.1097/00005768-199811000-00004)), RCT, n=50, inoculated with rhinovirus: 40 min at 70% of HR reserve every other day didn't change the severity or duration of the cold *(unverified)*.
  - Elliott 2020, *Br J Sports Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC7371566)), expert guidance (not tier 1) for COVID-19: at least 10 days' rest and 7 days symptom-free before a staged return; step back a stage if symptoms recur.
- **Evidence: weak/extrapolated.** The one RCT supports moderate exercise with a head cold (it didn't make it worse), which is gentler than the 50% rule. Skipping when systemically ill is standard clinical caution, but no tier-1 study was found. The ramp-back length isn't tested.
- **Thresholds:** ≤50% and 3–7 days: **convention**. For COVID-19 the expert guidance is much longer (≥10 days rest + 7 symptom-free days + staged return).

### 19. Poor sleep or acute stress: skip or substitute an easier session, do NSDR, make the work up later in the week

- **Primary sources:**
  - Craven 2022, *Sports Med* ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9584849)), systematic review and meta-analysis, 69 studies: sleep loss (≤6 h) cut exercise performance by 7.56% on average, across all exercise types, mostly after full deprivation or early waking.
  - Stults-Kolehmainen 2014, *J Strength Cond Res* ([doi](https://doi.org/10.1519/JSC.0000000000000335)), prospective study, n=31: higher life stress was associated with slower recovery of strength, energy and soreness over 96 h after heavy lifting *(unverified)*.
  - Düking 2021, *J Sci Med Sport* ([doi](https://doi.org/10.1016/j.jsams.2021.04.012)), meta-analysis, 8 studies: adjusting endurance training by HRV gave similar performance with fewer non-responders *(unverified)*.
- **Evidence: supported.** A meta-analysis shows sleep loss costs performance, stress is associated with slower recovery, and readiness-guided adjustment does at least as well as a fixed plan. Making the work up later is a **convention**; NSDR here inherits #8's weak evidence.
- **Thresholds:** none in the principle.

## Out of scope

### 20. Never recommend a supplement or a dose

**N/A.** This is a safety and scope policy, not a health claim, so there's nothing to trace.

## Follow-ups

Each change below needs a new `PRINCIPLES_VERSION` with golden files (ADR 0003). None is made here.

1. **Naps (#6):** lower the cap from 90 min to under 60 min, and say short naps (10–20 min) are best for alertness.
2. **Caffeine (#3):** keep 8–10 h for coffee, but say pre-workout drinks and other large doses (≥200 mg) need about 12–13 h. The trigger already names pre-workout drinks.
3. **Travel (#17):** for eastward shifts of 8 h or more, time light by the body clock (avoid local morning light for the first days, seek early-afternoon light). Drop "never late in the local evening" for westward trips, or limit it to eastward ones.
4. **Zone 2 (#11):** reframe the target as weekly moderate-intensity minutes inside WHO's 150–300 min, and drop the implication that Zone 2 is the optimal intensity. Keep the existing METHODOLOGY caveat about Garmin's zones.
5. **Cold after lifting (#10, #16):** say the gap is a practical buffer, not a measured one, and say the effect is mainly on muscle size. Consider dropping "cold showers are fine" or marking it as untested.
6. **Evening training (#9):** give the trigger a number, e.g. sessions ending within about 4 h of sleep (Leota 2025).
7. **Light (#2) and NSDR (#8):** keep as low-stakes habit advice, but drop the minute counts or present them as rough guides.

These come from [Where each principle is used](#where-each-principle-is-used). They change code or templates, not only the principles file:

8. **Evening-session flag (#9):** compute in code, as a named constant, whether a strength session ended within a set number of hours of sleep onset, and pass the flag next to that night's sleep and HRV.
9. **Zone 2 in the cardio plan (#11):** add `zone2_summary` to the cardio plan template (a new bundled version).
10. **A channel for self-reports (#3, #4, #6, #19):** either give the athlete a way to log caffeine, drinking, naps or stress that reaches the prompt, or reword these triggers to rely on measured data only.

## References

Sorted by author. Design in brackets.

- Alley 2015, *J Strength Cond Res* [randomised crossover]: [doi](https://doi.org/10.1519/JSC.0000000000000750)
- Arem 2015, *JAMA Intern Med* [pooled cohort analysis]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4451435)
- Balban 2023, *Cell Rep Med* [RCT]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9873947)
- Bandy 1997, *Phys Ther* [RCT]: [doi](https://doi.org/10.1093/ptj/77.10.1090)
- Brooks 2006, *Sleep* [repeated-measures lab study]: [doi](https://doi.org/10.1093/sleep/29.6.831)
- Buijze 2016, *PLoS One* [RCT]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5025014)
- Bull 2020, *Br J Sports Med* [WHO guideline]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC7719906)
- Chang 2015, *PNAS* [randomised crossover]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4313820)
- Craven 2022, *Sports Med* [systematic review, meta-analysis]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9584849)
- Datta 2021, *Natl Med J India* [RCT]: [PubMed](https://pubmed.ncbi.nlm.nih.gov/34825538/)
- Drake 2013, *J Clin Sleep Med* [randomised crossover]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3805807)
- Düking 2021, *J Sci Med Sport* [systematic review, meta-analysis]: [doi](https://doi.org/10.1016/j.jsams.2021.04.012)
- Eastman & Burgess 2009, *Sleep Med Clin* [narrative review]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2829880)
- Ebrahim 2013, *Alcohol Clin Exp Res* [narrative review]: [doi](https://doi.org/10.1111/acer.12006)
- Elliott 2020, *Br J Sports Med* [expert guidance]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC7371566)
- Esperland 2022, *Int J Circumpolar Health* [review]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC9518606)
- Fyfe 2019, *J Appl Physiol* [RCT]: [doi](https://doi.org/10.1152/japplphysiol.00127.2019)
- Garber 2011, *Med Sci Sports Exerc* [ACSM position stand]: [doi](https://doi.org/10.1249/MSS.0b013e318213fefb)
- Gardiner 2023, *Sleep Med Rev* [systematic review, meta-analysis]: [doi](https://doi.org/10.1016/j.smrv.2023.101764)
- Gardiner 2025, *Sleep* [randomised crossover]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC11985402)
- Gardiner 2025, *Sleep Med Rev* [systematic review, meta-analysis]: [doi](https://doi.org/10.1016/j.smrv.2024.102030)
- Gooley 2011, *J Clin Endocrinol Metab* [lab study]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3047226)
- Grgic 2023, *Eur J Sport Sci* [meta-analysis]: [doi](https://doi.org/10.1080/17461391.2022.2033851)
- Hébert 2002, *J Pineal Res* [lab crossover]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3925650)
- Jamnick 2020, *Sports Med* [critical review]: [doi](https://doi.org/10.1007/s40279-020-01322-8)
- Janse van Rensburg 2020, *Br J Sports Med* [systematic review]: [doi](https://doi.org/10.1136/bjsports-2019-101635)
- Janse van Rensburg 2021, *Sports Med* [consensus statement]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8279034)
- Khalsa 2003, *J Physiol* [lab phase-response curve]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2342968)
- Kjaer 2002, *Brain Res Cogn Brain Res* [PET study]: [PubMed](https://pubmed.ncbi.nlm.nih.gov/11958969/)
- Laborde 2022, *Neurosci Biobehav Rev* [systematic review, meta-analysis]: [doi](https://doi.org/10.1016/j.neubiorev.2022.104711)
- Lavie 1986, *Electroencephalogr Clin Neurophysiol* [lab study]: [PubMed](https://pubmed.ncbi.nlm.nih.gov/2420557/)
- Leota 2025, *Nat Commun* [observational wearable cohort]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC12000559)
- Li 2016, *Nature* [animal, mechanistic]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4852886)
- Malta 2021, *Sports Med* [systematic review, meta-analysis]: [doi](https://doi.org/10.1007/s40279-020-01362-0)
- Mason 2022, *PNAS* [lab crossover]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8944904)
- Milanović 2015, *Sports Med* [systematic review, meta-analysis]: [doi](https://doi.org/10.1007/s40279-015-0365-0)
- Milner 2009, *J Sleep Res* [narrative review]: [doi](https://doi.org/10.1111/j.1365-2869.2008.00718.x)
- Okamoto-Mizuno 2012, *J Physiol Anthropol* [narrative review]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3427038)
- Phillips 2017, *Sci Rep* [observational]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5468315)
- Pietilä 2018, *JMIR Ment Health* [observational, within-person]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5878366)
- Piñero 2024, *Eur J Sport Sci* [systematic review, meta-analysis]: [doi](https://doi.org/10.1002/ejsc.12074)
- Roach & Sargent 2019, *Front Physiol* [review]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC6684967)
- Roberts 2015, *J Physiol* [RCT]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4594298)
- Roenneberg 2012, *Curr Biol* [cross-sectional]: [doi](https://doi.org/10.1016/j.cub.2012.03.038)
- Rusch 2019, *Ann N Y Acad Sci* [systematic review, meta-analysis of RCTs]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC6557693)
- Rynecki 2019, *J Sports Med Phys Fitness* [injury surveillance]: [doi](https://doi.org/10.23736/S0022-4707.19.09407-6)
- Sack 2007, *Sleep* [AASM evidence review]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2082105)
- Shekleton 2013, *J Clin Sleep Med* [lab constant routine]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC3601314)
- Søberg 2021, *Cell Rep Med* [cross-sectional lab study]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8561167)
- Šrámek 2000, *Eur J Appl Physiol* [lab study]: [doi](https://doi.org/10.1007/s004210050065)
- Storoschuk 2025, *Sports Med* [narrative review]: [doi](https://doi.org/10.1007/s40279-025-02261-y)
- Stults-Kolehmainen 2014, *J Strength Cond Res* [prospective]: [doi](https://doi.org/10.1519/JSC.0000000000000335)
- Stutz 2019, *Sports Med* [systematic review, meta-analysis]: [doi](https://doi.org/10.1007/s40279-018-1015-0)
- Thomas 2018, *Int J Sports Med* [systematic review]: [doi](https://doi.org/10.1055/s-0044-101146)
- Weidner 1998, *Med Sci Sports Exerc* [RCT]: [doi](https://doi.org/10.1097/00005768-199811000-00004)
- Windred 2024, *PNAS* [prospective cohort]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC11513964)
- Windred 2024, *Sleep* [prospective cohort]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC10782501)
- Wright 2013, *Curr Biol* [field study]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4020279)
- Yamada 2015, *Sleep* [meta-analysis of cohorts]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4667384)
- Youngstedt 2019, *J Physiol* [lab phase-response curve]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC6462487)
- Zaccaro 2018, *Front Hum Neurosci* [systematic review]: [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC6137615)
