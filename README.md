# Drug safety | Where did the report count change?

Compare the original file with the 3,951 reports in the deduplicated summary.

[![Submitted rows: 4,160 · Rows removed: 209](media/review.gif)](media/showcase.mp4)

**209 ÷ 4,160 × 100 = 5.02%** · Submitted rows: 4,160 · Rows removed: 209

The difference is a reconciliation check. A reviewer would inspect which reports were merged and why. Removed rows are not confirmed duplicates. Reporting counts cannot establish causality.

[See the calculation](SHOWCASE.md) · [Source figures](examples/report-input.json) · [Result](examples/report-result.json) · [HD video](media/showcase.mp4) · [Still image](media/showcase-poster.png)

Run `python -m agents.report` locally or [check an answer from Claude or ChatGPT](SHOWCASE.md#check-a-claude-or-chatgpt-answer).
[Agents](AGENTS.md) · [Skill library](SKILLS.md) · [Report skill](skills/check-report/SKILL.md)

Synthetic project example or software check. The 3D artwork is illustrative. Research and education only.

## Original toolkit: pharmacovigilance-safety-agent
<!-- review-end -->

[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![status](https://img.shields.io/badge/status-research%20prototype-orange)](#disclaimer)
[![data](https://img.shields.io/badge/data-synthetic%20only-lightgrey)](#synthetic-data)
[![tests](https://img.shields.io/badge/tests-61%20passing-brightgreen)](tests)

Post-market safety signal detection on spontaneous adverse-event case reports:
disproportionality analysis, temporal signal monitoring, case-series triage and
a structured safety report. Implemented in numpy, scipy and the standard
library only - no pandas, no network calls, no licensed terminology.

## Problem statement

A medicine's clinical trial programme enrols a few thousand carefully selected
patients for a few months. The marketed population is millions of people, for
years, with co-medication, comorbidity and off-label use. Adverse reactions
that are rare, delayed or confined to a subgroup are therefore discovered after
approval, through spontaneous reporting.

Spontaneous reporting databases are awkward to analyse. There is no denominator
of exposed patients, so an incidence cannot be computed. Reporting is
voluntary, incomplete and responsive to publicity. The same case may arrive
several times through different channels. What can be computed is whether a
given drug/event pair is reported *more often than the rest of the database
would lead you to expect* - disproportionate reporting. That is the basis of
every routine signal-detection system, and it generates hypotheses, never
conclusions.

This repository implements that pipeline end to end on a synthetic database so
that the arithmetic, the thresholds and their failure modes are inspectable:

- quantitative screening with three independent measures that disagree in
  informative ways at low counts,
- temporal tracking, because a pair that has been stable for three years and a
  pair that tripled last quarter demand different responses,
- case-series triage, because the statistics are only a pointer to the cases a
  human must actually read,
- a structured, machine-readable report so a result can be handed on without
  retyping.

## Architecture

```mermaid
flowchart TD
    A[case_reports.csv<br/>synthetic, seeded] --> B[ingest<br/>normalised CaseReport / CaseSeries]
    B --> C[triage.deduplicate<br/>blocking rules]
    C --> D[contingency table<br/>a, b, c, d, expected]
    D --> E[disproportionality<br/>PRR + chi-square<br/>ROR + 95% CI<br/>IC + credible interval]
    E --> F{signal criteria<br/>met?}
    F -- yes --> G[temporal<br/>cumulative measures<br/>Mann-Kendall trend<br/>Poisson change point]
    F -- no --> H[monitor only]
    C --> I[triage<br/>seriousness scoring<br/>designated events<br/>flag rules]
    G --> J[report builder<br/>pvagent-safety-report/1]
    I --> J
    J --> K[safety_report.json]
    J --> L[safety_report.xml]
    J --> M[human-readable CLI report]
```

## Quickstart

```bash
git clone <local path>
cd pharmacovigilance-safety-agent
pip install -e .

pv-agent demo                       # regenerate data if needed, then analyse
pv-agent simulate --out data --seed 20260101 --n-reports 4000
pv-agent inspect data/case_reports.csv
pv-agent analyse data/case_reports.csv --min-cases 3 --min-prr 2.0 \
    --min-chi-square 4.0 --window quarter --monitor 8 --out out
python -m pytest -q
```

Without installing, `python main.py` runs the same demo; it adds `src/` to
`sys.path` itself.

Runtime requirements: Python 3.11+, numpy, scipy. Nothing else is imported at
run time.

## Data schemas

### Input - case report CSV

| Column | Type | Notes |
| --- | --- | --- |
| `report_id` | str | Unique per report; duplicates are resolved by the dedup rules |
| `report_date` | ISO date | `YYYY-MM-DD` |
| `drug` | str | Product name, normalised to lower case |
| `reaction` | str | Plain generic event term, lower-cased, underscores to spaces |
| `age_years` | float or blank | Blank becomes `None` and an `unknown` age group |
| `sex` | str | `male`, `female` or `unknown` |
| `country` | str | Short code, normalised to snake case |
| `serious` | bool | `true`/`false`/`1`/`0`/blank |
| `outcome` | str | `recovered`, `recovering`, `not_recovered`, `fatal`, `unknown` |
| `reporter_type` | str | `physician`, `pharmacist`, `consumer`, `other`, `unknown` |
| `daily_dose_mg` | float or blank | Optional |
| `time_to_onset_days` | float or blank | Optional; used by triage |

Unknown columns are ignored, and missing optional columns are tolerated.

### Output - `pvagent-safety-report/1`

Top-level keys, identical in the JSON and the XML serialisation:

| Key | Contents |
| --- | --- |
| `report_metadata` | schema id, title, sender id, timestamp, `data_is_synthetic`, disclaimer |
| `data_source` | source label, report/product/term counts, date range, terminology note, deduplication summary with groups |
| `signal_assessments` | per pair: `case_counts` (a, b, c, d, expected), `measures` (PRR block, ROR block, IC block), `criteria_met`, `disproportionate_reporting`, `interpretation`, `temporal_assessment` |
| `case_triage` | report/serious/fatal/designated counts, priority-band counts, top-scoring reports with their scoring reasons |
| `flagged_case_series` | per flagged pair: counts, serious fraction, fatal count, median time to onset, triggers |
| `limitations` | the standing caveat list |

Example fragment:

```json
"measures": {
  "proportional_reporting_ratio": {
    "prr": 4.0618, "prr_ci_low": 2.3949, "prr_ci_high": 6.8889,
    "chi_square": 29.6846, "chi_square_p": 5.08e-08
  },
  "reporting_odds_ratio": {
    "ror": 4.1690, "ror_ci_low": 2.4308, "ror_ci_high": 7.1500,
    "ror_log_se": 0.2752, "zero_cell_correction": 0.0
  },
  "information_component": {
    "ic": 1.2701, "ic_credible_low": 0.6861, "ic_credible_high": 1.7547,
    "observed": 28.0, "expected": 11.3166, "shrinkage": 0.5
  }
}
```

## Demo output

Captured verbatim from `python main.py` on the bundled synthetic dataset
(seed 20260101), abridged in the middle only where marked.

```text
============================================================================================
PHARMACOVIGILANCE SAFETY AGENT - SIGNAL DETECTION REPORT
package version 0.1.0
Research and educational use only. Synthetic data only. Not validated for clinical, pharmacovigilance-operational or regulatory use. Disproportionate reporting does not establish causality.
============================================================================================

DATA SOURCE (synthetic)
  source              : data\case_reports.csv|deduplicated
  reports analysed    : 3951
  products            : 6
  event terms         : 20
  reporting period    : 2023-01-01 to 2025-12-29
  deduplication       : 4160 in, 3951 retained, 209 merged into 206 groups

DISPROPORTIONALITY ANALYSIS (top pairs by IC credible lower bound)
product         event term                    a     exp     PRR     chi2     ROR  ROR lo     IC   IC025  signal
--------------------------------------------------------------------------------------------
simudipine      acute liver failure          28    11.3    4.06     29.7    4.17    2.43   1.27    0.69     YES
fictamine       agranulocytosis              21    10.4    2.76     12.5    2.80    1.59   0.98    0.30     YES
vehiclomycin    low blood pressure           54    39.8    1.43      5.9    1.48    1.09   0.44    0.03     YES
syntholol       insomnia                     55    41.0    1.41      5.5    1.46    1.08   0.42    0.01     YES
fictamine       torsades de pointes          17    10.4    1.96      4.6    1.98    1.10   0.68   -0.08      no
fictamine       cough                        73    60.8    1.27      3.1    1.30    0.98   0.26   -0.09      no
placebomab      diarrhoea                    52    41.3    1.32      3.2    1.35    0.99   0.33   -0.09      no
simudipine      diarrhoea                    71    59.1    1.27      3.0    1.29    0.98   0.26   -0.09      no
vehiclomycin    nausea                       43    33.6    1.33      2.9    1.36    0.97   0.35   -0.11      no
notarealazine   fatigue                      67    56.6    1.23      2.3    1.26    0.95   0.24   -0.13      no
fictamine       palpitations                 70    60.8    1.20      1.7    1.22    0.92   0.20   -0.16      no
notarealazine   headache                     69    60.1    1.19      1.6    1.21    0.91   0.20   -0.16      no

  pairs evaluated: 119 | pairs meeting the signal criteria: 4
  - simudipine / acute liver failure: criteria met = min_cases, prr, chi_square, ror_ci, ic_credible
  - fictamine / agranulocytosis: criteria met = min_cases, prr, chi_square, ror_ci, ic_credible
  - vehiclomycin / low blood pressure: criteria met = min_cases, chi_square, ror_ci, ic_credible
  - syntholol / insomnia: criteria met = min_cases, chi_square, ror_ci, ic_credible

TEMPORAL MONITORING
product         event term                  cases     tau   trend_p   change@  rate_ratio  emerging
--------------------------------------------------------------------------------------------
simudipine      acute liver failure            28    0.47    0.0343   2024-Q3        3.00       YES
fictamine       agranulocytosis                21    0.27    0.2301   2024-Q3        3.20       YES
vehiclomycin    low blood pressure             54    0.23    0.3305   2023-Q4        1.47        no
syntholol       insomnia                       55    0.23    0.3274   2024-Q2        1.60        no
  simudipine / acute liver failure:
      - case counts show a significant increasing trend
      - reporting rate increased around 2024-Q3 (1.17 -> 3.50 cases per quarter)
      - IC credible lower bound first exceeded 0 in 2024-Q3
  fictamine / agranulocytosis:
      - reporting rate increased around 2024-Q3 (0.83 -> 2.67 cases per quarter)
      - IC credible lower bound first exceeded 0 in 2025-Q1

CASE TRIAGE
  reports 3951 | serious 588 | fatal 22 | designated events 383
    expedited_review       176
    monitor               2131
    priority_review        369
    routine_review        1275

CASE SERIES FLAGGED FOR REVIEW
product         event term                  cases  serious  fatal  onset_d  triggers
--------------------------------------------------------------------------------------------
simudipine      acute liver failure            28       20      5      8.6  serious fraction 0.71; 5 fatal outcome(s); designated event of interest
notarealazine   pulmonary embolism             15        5      2     14.0  2 fatal outcome(s); designated event of interest
vehiclomycin    pulmonary embolism              6        5      2     30.9  serious fraction 0.83; 2 fatal outcome(s); designated event of interest
fictamine       agranulocytosis                21       13      1     13.5  serious fraction 0.62; 1 fatal outcome(s); designated event of interest
... (further rows omitted)

CAVEATS
  - Spontaneous reporting data are a convenience sample: under-reporting, stimulated reporting and media attention all distort counts.
  - No denominator of exposed patients is available, so reporting rates cannot be converted into incidence or risk.
  - Disproportionality compares a pair against the rest of the same database; a competition bias arises when one drug or event dominates the database.
  - Confounding by indication, co-medication and underlying disease is not addressed by any measure in this report.
  - Duplicate detection is heuristic; residual duplicates inflate counts and over-aggressive merging deflates them.
  - All data analysed here is synthetic and generated by a seeded script in this repository, so no finding is a real safety finding.
============================================================================================

wrote json report: out\safety_report.json
wrote xml report: out\safety_report.xml
```

The synthetic generator injects exactly two drug/event associations
(`simudipine` / acute liver failure, with growth over time, and `fictamine` /
agranulocytosis). Both are recovered. The other two pairs that meet the signal
criteria have credible lower bounds of 0.03 and 0.01 - they are multiplicity
artefacts from screening 119 pairs, and they illustrate exactly why a threshold
crossing is a trigger for review rather than a finding.

## Synthetic data

`data/case_reports.csv` is generated by `pvagent.simulate` from a fixed seed and
is regenerated by `pv-agent simulate`. Product names are invented
(`simudipine`, `fictamine`, `notarealazine`, `placebomab`, `syntholol`,
`vehiclomycin`) and deliberately implausible as real medicines. Event terms are
plain generic English phrases.

- **No real data.** No FDA FAERS, EudraVigilance, VigiBase or other real case
  data is downloaded, bundled or claimed. The package makes no network calls.
- **No licensed terminology.** MedDRA and other licensed dictionaries are not
  bundled, required or reproduced. If you have a licence, you can map the plain
  terms yourself outside this repository.
- **Pointing at your own data.** `pv-agent analyse <path.csv>` accepts any CSV
  in the input schema above. Obtaining, licensing and de-identifying such a
  dataset is entirely the user's responsibility; this repository will not fetch
  one for you.

## Methods and citations

Methods are named so they can be looked up; no text, table or code is taken from
any source. All implementations here are original.

- **Proportional reporting ratio** with a Yates-corrected chi-square, and the
  conventional screening threshold of PRR >= 2 with chi-square >= 4 and at least
  three cases - Evans, Waller and Davis (2001), *Pharmacoepidemiology and Drug
  Safety*.
- **Reporting odds ratio** with a Woolf logarithmic standard error and a 95%
  confidence interval, signalling when the lower bound exceeds 1 - van
  Puijenbroek et al. (2002), *Pharmacoepidemiology and Drug Safety*. A Haldane
  0.5 continuity correction is applied to all four cells when any cell is zero.
- **Information component with Bayesian shrinkage**, computed here as a
  Gamma-Poisson posterior on the observed-to-expected ratio with shrinkage 0.5,
  reported as `log2` with a credible interval and signalling when the lower
  bound exceeds 0. The idea of a shrunk observed/expected log ratio with a
  credible interval follows Bate et al. (1998), *European Journal of Clinical
  Pharmacology*, and DuMouchel (1999), *The American Statistician*. This is an
  independently written shrinkage estimator in that spirit, not a
  reimplementation of BCPNN or of any specific published algorithm.
- **Mann-Kendall trend test** with tie correction and a normal approximation -
  Mann (1945), *Econometrica*; Kendall (1948), *Rank Correlation Methods*.
- **Poisson likelihood-ratio change-point scan** over candidate split points,
  referred to a chi-square distribution with one degree of freedom - the
  standard likelihood-ratio approach to a single change in a Poisson rate.
- **Signal rule.** A pair is reported as disproportionate when it clears the
  case-count floor and meets at least two of the three measure families. The
  measures are correlated, so this is a sensitivity/specificity compromise, not
  a statistical guarantee.

### On the report structure

The structured output uses a schema authored in this repository, identified as
`pvagent-safety-report/1`. It is informed by the general *concepts* of
individual case safety reporting - a sender block, a data-source block,
per-finding assessments, limitations - but it is an illustrative structure
written here for teaching and prototyping. **It is not ICH E2B(R2) or E2B(R3),
it does not reproduce the official schema, element names or document text, and
it is not interoperable with any regulatory system.** Do not submit it anywhere.

## Disclaimer

This software is for **research and educational use only**. It is **not
validated for clinical, pharmacovigilance-operational or regulatory use** and
must not be used to make decisions about any patient, product or submission.

All bundled data is **synthetic**, generated by a seeded script in this
repository. No real adverse-event reports, no real patients and no real
products are involved. None of the outputs is a real safety finding about any
real product, and no real company is a user of this software.

Disproportionate reporting is a property of a reporting database. It does not
establish causality, quantify risk, or imply that a product causes an event.
Causal assessment requires clinical review of individual cases, biological
plausibility, dechallenge and rechallenge information, and comparative data
that this package does not have and does not attempt to model. This software
does not give clinical advice.

## Author

**Naresh Vallakati** - Computational Pharmacologist.

MS in Pharmacology and Toxicology, Wright State University, Dayton, Ohio
(2025-present); B.Pharm, JNTU Hyderabad. Interests span quantitative
pharmacology, post-market safety analytics and reproducible scientific
software.

GitHub: [nareshbhargava98](https://github.com/nareshbhargava98) - Email:
nareshbhargava98@gmail.com

## License

MIT. See [LICENSE](LICENSE).


<!-- agent-showcase -->
## Synthetic agent showcase

See [SHOWCASE.md](SHOWCASE.md) for the source-linked report, animated walkthrough, and [SKILLS.md](SKILLS.md) index. The example is synthetic and not validated for clinical or regulatory use.
