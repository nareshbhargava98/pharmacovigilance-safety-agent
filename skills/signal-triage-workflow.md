---
name: signal-triage-workflow
description: End-to-end routine for turning a case-report file into a ranked, documented list of candidate safety signals with explicit thresholds and limitations.
---

# Signal triage workflow

Use when asked to "screen the database", "find signals" or "run the periodic
review" over a case-report file.

## Inputs

- `cases`: path to a case-report CSV in the schema described in the README.
- `min_cases`: case-count floor per product/event pair (default 3).
- `deduplicate`: whether to run the blocking rules first (default yes).

## Steps

1. Load with `pvagent.ingest.load_case_reports`. Report the row count, number of
   products, number of event terms and the reporting period before anything
   else.
2. Run `pvagent.triage.deduplicate`. Record reports in, reports retained and
   groups merged. Use the deduplicated series for every subsequent count.
3. Run `pvagent.disproportionality.screen_series` with the criteria object. For
   every pair at or above `min_cases`, record `a`, expected, PRR, chi-square,
   ROR with its 95% confidence interval, and IC with its credible interval.
4. Rank by the IC credible lower bound, which is the most conservative of the
   three measures at low counts.
5. For each pair that meets the signal definition, run
   `pvagent.temporal.temporal_profile` and note whether it is emerging.
6. For each such pair, run `pvagent.triage.triage_series` restricted to that
   pair's reports and summarise seriousness, fatal outcomes and time to onset.
7. Emit the structured report and the human-readable summary.

## Output

A ranked table, one paragraph per candidate signal, and the limitations block.

## Guardrails

- Report criteria met, not a bare "signal / no signal".
- Marginal pairs (credible lower bound just above zero) must be labelled as
  likely multiplicity artefacts rather than presented alongside strong pairs
  without comment.
- State that findings describe reporting patterns, not risk.
- Never close or dismiss a pair; hand it to a human reviewer.
