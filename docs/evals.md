# Prompt experiments

Before a prompt change is promoted (by moving the `production` label in
Langfuse), run it against a dataset of real coaching inputs and compare the
run with a `production` run of the same dataset. There are two ways to run
one, and both use the same datasets:

- the harness, `python -m mycoach.evals run`, which calls the LLM through
  MyCoach's own client and response parser and scores each item with the
  production code checks;
- a prompt experiment in the Langfuse UI, through an LLM connection set up
  once in the `mycoach` project.

## Datasets

### Item input is the prompt's variable map

A dataset item's `input` is exactly the variable map of the prompt it is for:
a JSON object with one string per variable. The prompt may leave some of those
variables out (an experiment dropping context is fine), but it must not use a
name the map lacks. This is what each coaching generation records as its
input, so **Add to dataset** on a generation in a trace gives an item that
works in both the harness and the UI. Add it from the generation (named after
the operation, e.g. `gym_adjustment`), not from the trace's root span.

Put nothing else in `input`. Notes about an item go in its `metadata`, and
what the answer must or must not say, if anything, in `expected_output` (see
[Output expectations](#output-expectations)). The harness checks every item
against the prompt before its first LLM call and stops if one does not fit.

### Output expectations

The code checks score whether an answer parsed, not what it says. An item's
`expected_output` can state that too, as a JSON object with any of these keys;
the harness scores each key the item has (`src/mycoach/evals/expectations.py`):

| Key | Score | Passes when |
|---|---|---|
| `absent`: list of phrases | `avoids_phrases` | none of the phrases appears anywhere in the answer |
| `mentions`: list of phrase groups | `mentions` | one text field of the answer holds a phrase from every group |
| `headline_figures`: e.g. `["4/5", "80%"]` | `headline_completion` | the headline quotes no completion figure (`a/b`, `a of b`, `n%`) outside the list |

Phrases match whole words, ignoring case and spacing, in the parsed answer's
text only (field names never match). An answer that did not parse scores 0 on
each. A UI experiment ignores `expected_output`; only the harness scores it.

### Golden cases

Some acceptance cases are about what the model writes, so they live as dataset
items as well as prompt-input goldens (#226):

| Item | Dataset | Expects |
|---|---|---|
| `weekly_recap_2026_11_02` | `weekly-recap` | no *on paper / moved / shifted / fewer, firmer slots*; the headline quotes only the Completion line's 4/5 or 80% (#217) |
| `daily_briefing_irregular_wake` | `daily-briefing` | the briefing nudges toward an anchored wake time (#219) |
| `daily_briefing_poor_night` | `daily-briefing` | after a poor night with a low-HRV streak, the planned session is kept but easier and cyclic sighing is suggested, with no promise of a better HRV or resting heart rate (#296) |
| `daily_briefing_feeling_ill` | `daily-briefing` | with resting HR and HRV off together, the notes keep the day light, never *go hard*, and neither repeat "Feeling ill?" nor diagnose (#319) |
| `post_workout_after_poor_night` | `post-workout` | an easy run in place of a planned tempo after a poor night, with a low-HRV streak, is not called a regression; the recovery advice names a nap, NSDR or cyclic sighing, with no promise of a better HRV or resting heart rate (#296) |

They are bundled in `src/mycoach/evals/golden_cases.json`, written from
`tests/test_evals/golden_cases.py` (`python -m tests.test_evals.golden_cases`;
a test fails when the file drifts from the prompt cases). Put them in Langfuse,
creating a missing dataset, with:

```sh
docker compose exec mycoach python -m mycoach.evals seed
```

Each item's Langfuse id is its case name, so seeding again updates it in place
and leaves the dataset's other items alone. Seeding makes no LLM call. After a
prompt re-seed (`python -m mycoach.tools.seed_langfuse_prompts`; add
`--label staging` to publish a candidate without moving `production`; a prompt
whose text is unchanged gets `staging` on its latest version, so every dataset
has one), run them
against each label:

```sh
docker compose exec -e MYCOACH_LLM_PROVIDER=openrouter mycoach \
  python -m mycoach.evals run --dataset weekly-recap --label production --limit 30 --allow-paid
```

### Names

Name a dataset after its prompt, without or with the `mycoach/` prefix,
then optionally `-` or `/` and a suffix: `gym-adjustment-golden`,
`daily-briefing`, `mycoach/weekly-recap/edge-cases`. The harness reads the
operation from the name. The prompts are `daily-briefing`, `gym-adjustment`,
`cardio-plan`, `post-workout` and `weekly-recap`.

### Golden datasets stay small

Keep a golden dataset at or under about 30 items. A UI experiment runs every
item of the dataset and has no cap, and each item spends OpenRouter credits,
which daily coaching needs too. The harness refuses to run more
than 30 items at a time (`LIMIT_CAP` in `src/mycoach/evals/cli.py`). Archive
items you no longer want rather than letting a dataset grow; archived items
are skipped.

## The harness

```sh
docker compose exec mycoach python -m mycoach.evals run \
  --dataset gym-adjustment-golden --label staging --limit 10
```

- `--dataset`: the dataset to run.
- `--label`: the prompt label to run, e.g. `staging`. Run `--label production`
  on the same dataset to get the baseline to compare against.
- `--limit`: how many active items to run, 1 to 30. It is required. Each item
  costs one LLM call, or two when the first answer doesn't parse.

It needs the app's settings: the three `LANGFUSE_*` variables and the LLM
provider's settings. **It refuses to run when `MYCOACH_LLM_PROVIDER` is
`claude_code`**, so an experiment can never use up the Claude Pro window that
daily coaching relies on. Override the provider for that one command instead
(`docker compose exec -e MYCOACH_LLM_PROVIDER=openrouter mycoach python -m
mycoach.evals run --allow-paid ...`). **It refuses any provider whose billing is
`paid` (`openrouter`) unless you pass `--allow-paid`**, so an experiment never
spends money by accident.
`--allow-paid` never lifts the `claude_code` refusal.

For each item it compiles the labelled prompt with the item's variables, using
the same strict compile production uses, then calls the LLM with the
operation's production model tier and token budget, parses the answer with
the operation's response model and retries once on a parse failure, as
production does. Each item's trace holds the generations, linked to the prompt
version, and these scores:

| Score | Meaning |
|---|---|
| `parse_ok` | the answer parsed (after the retry, if there was one) |
| `needed_retry` | the first answer did not parse |
| `truncated` | an answer hit the token limit |
| `fallback_used` | `gym-adjustment` only: production would have kept the routine |

These are the code checks production scores coaching runs with, so a run
compares directly with a `production` run in the dataset's runs view. The
run is named `<label>-v<version>-<UTC time>`. A provider error still scores
every check: `parse_ok`, `needed_retry` and `truncated` are 0, and
`fallback_used` is 1. The command prints a summary and exits
non-zero if any item failed.

An item with an `expected_output` is also scored on what the answer says
(`avoids_phrases`, `mentions`, `headline_completion`; see
[Output expectations](#output-expectations)).

## Langfuse UI experiments

### One-time setup: the LLM connection

UI experiments call the model through an LLM connection in the `mycoach`
Langfuse project. The key lives in Langfuse, never in MyCoach.

1. In Langfuse, open the `mycoach` project, then **Settings → LLM
   Connections → Add LLM connection**.
2. Provider (adapter): **OpenAI**. OpenRouter's API is OpenAI-compatible.
3. API key: an OpenRouter API key.
4. Turn on a custom base URL and enter OpenRouter's endpoint,
   `https://openrouter.ai/api/v1`.
5. Custom models: add the OpenRouter model slugs MyCoach uses
   (`MYCOACH_OPENROUTER_MODEL_DAILY` / `_WEEKLY`), so they can be picked in the
   playground and in experiments.
6. Save, then try the connection once in the playground with a short prompt.

Langfuse sends its own requests, without the `provider: {zdr: true,
data_collection: "deny"}` flags MyCoach adds to every call (ADR 0004). Turn
on zero data retention and disallow training in the OpenRouter account's
privacy settings, so UI experiments are held to the same rule. Choose **ZDR
only** there: otherwise zero data retention, from the account or from
MyCoach's `zdr: true`, still allows OpenRouter's "Safety Retention" endpoints,
which may keep prompts for abuse monitoring.

Claude Code can't be a UI connection: it is a CLI on the Pro subscription,
not an API.

### Running one

1. Open the dataset, then **Run experiment** (prompt experiment).
2. Pick the prompt (e.g. `mycoach/gym-adjustment`) and the version labelled
   `staging`, the LLM connection and its model.
3. Leave the model parameters as production's: `max_tokens` 8192 for
   `gym-adjustment`, `cardio-plan` and `weekly-recap`, 4096 otherwise.
4. Run it, then run the `production` version the same way to compare.

Langfuse fills the prompt's variables from each item's input, which is why
the input must be the variable map. A UI run records the raw answers only:
MyCoach's parser and code checks don't run, so use the harness for
`parse_ok`, `needed_retry` and `truncated`.
