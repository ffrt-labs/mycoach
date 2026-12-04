## Project Overview

MyCoach is an AI-powered personal fitness coaching app

## Methodology

Any change to what the coach tracks, a threshold it reads, a Coaching principle or a coach rule in a prompt follows `docs/METHODOLOGY.md`: cite the source and its evidence tier, record it in `docs/research/`, name the trigger, compute the number in code as a named constant, and ship prompt changes as a new version with golden files.

## Agent skills

### Issue tracker

Issues live in GitHub Issues (`ffrt-labs/mycoach`, uses the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context — `CONTEXT.md` at the repo root and ADRs in `docs/adr/`. See `docs/agents/domain.md`.
