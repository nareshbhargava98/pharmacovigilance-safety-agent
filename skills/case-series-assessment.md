---
name: case-series-assessment
description: Assess the case series behind a candidate signal - deduplication quality, seriousness scoring, outcome distribution, designated events and time to onset.
---

# Case series assessment

Use after a pair has met the signal criteria, to describe the underlying cases
rather than the statistics.

## Steps

1. Select the reports for the pair and run `pvagent.triage.deduplicate` on that
   subset. Report residual duplicate groups and how they were matched.
2. Run `pvagent.triage.triage_series`. Report:
   - total reports, serious reports and serious fraction,
   - fatal and other outcome counts,
   - reports whose event term is on the designated-events list,
   - median and range of time to onset where recorded,
   - age and sex distribution, and how much is unknown.
3. Band the reports by priority score and show the distribution.
4. Run `pvagent.triage.flag_case_series_of_interest` and report every rule that
   fired, with the count that triggered it.
5. Note data-quality gaps explicitly: missing age, missing onset, unknown
   outcome, single-reporter-type dominance.

## Output

A case-series description, the triggered flag rules, and a data-quality note.

## Guardrails

- Describe cases; do not diagnose them, and do not infer a mechanism.
- Seriousness as recorded on a report is an administrative designation, not a
  clinical severity assessment.
- Deduplication heuristics are imperfect in both directions; state that residual
  duplicates may inflate counts and that over-merging may deflate them.
