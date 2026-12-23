---
name: disproportionality-review
description: Review a single product/event pair across PRR, ROR and the information component, reconciling disagreement between the measures and sanity-checking the 2x2 table.
---

# Disproportionality review

Use when asked to examine one specific product/event pair in detail, or when
two measures disagree about whether a pair is a signal.

## Steps

1. Print the 2x2 table explicitly: `a` (product and event), `b` (product, other
   events), `c` (other products, event), `d` (neither), and `N`.
2. Confirm the margins are sensible. If `a` is below the case-count floor, stop
   and say the pair is not evaluable rather than reporting unstable estimates.
3. Compute the expected count `(a+b)(a+c)/N` and compare it to `a`.
4. Report each measure with its uncertainty:
   - PRR with the Yates-corrected chi-square.
   - ROR with the Woolf 95% confidence interval; note if the Haldane 0.5
     correction was applied because of a zero cell.
   - IC with its credible interval from the Gamma-Poisson posterior.
5. Reconcile disagreement:
   - PRR and ROR diverge when `b` is large relative to `d`, i.e. the product has
     many reports relative to the database.
   - IC is shrunk toward zero at small `a`, so it is the conservative measure
     and will lag the others for rare pairs.
   - Chi-square can reach significance on large counts with a ratio close to 1;
     always read the ratio next to it.
6. Check for obvious masking: if one event term dominates the product's reports,
   note that the background for other events from that product is distorted.

## Output

The 2x2 table, the three measures with intervals, which thresholds were met,
and a short reconciliation paragraph.

## Guardrails

- A ratio above a threshold means the pair is reported more often than the rest
  of the database would predict. It does not mean the product causes the event.
- Do not compute measures when any margin is zero without stating the
  correction applied.
