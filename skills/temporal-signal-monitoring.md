---
name: temporal-signal-monitoring
description: Track a product/event pair over reporting windows to separate a stable background pattern from an emerging one, using cumulative measures, trend testing and change-point detection.
---

# Temporal signal monitoring

Use when asked whether a pair is "new", "growing" or "already known", or when
setting up periodic re-screening.

## Steps

1. Choose a window granularity with `pvagent.temporal.window_label` (quarter by
   default, month for dense data). You need at least four windows for the trend
   test; fewer means stop and say so.
2. Build the per-window case counts and the cumulative counts.
3. Re-run the disproportionality measures cumulatively through each window with
   `pvagent.temporal.cumulative_measures`. Report the window in which the pair
   first met the signal criteria, if it ever did.
4. Run the Mann-Kendall trend test on the per-window counts. Report tau and the
   two-sided p-value.
5. Run the Poisson likelihood-ratio change-point scan. Report the change window,
   the rate ratio after versus before, and the likelihood-ratio p-value.
6. Classify: emerging (significant increasing trend or a change point with a
   rate ratio clearly above 1), stable, or declining.

## Output

Per-window counts, the window of first signal, tau with p-value, change point
with rate ratio, and the classification.

## Guardrails

- Reporting volume changes for non-safety reasons: media attention, litigation,
  label changes, market uptake and regulatory requests all move counts. Name
  these as competing explanations whenever a trend is flagged.
- A rising count with a flat exposure denominator is still not evidence of a
  rising risk; the denominator is unknown in spontaneous reporting.
- Do not infer a change point from fewer than three windows on either side.
