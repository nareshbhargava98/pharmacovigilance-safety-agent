# Drug safety: Where did the report count change?

Compare the original file with the 3,951 reports in the deduplicated summary.

**Source:** README.md · Demo output, data/case_reports.csv in `pharmacovigilance-safety-agent`. The download includes the aggregate snapshot,
not the underlying dataset. These are synthetic project examples or software checks.

| Measure | Value |
| --- | ---: |
| Submitted rows | 4,160 |
| Rows removed | 209 |

**Calculation:** 209 ÷ 4,160 × 100 = 5.02%

The difference is a reconciliation check. A reviewer would inspect which reports were merged and why. **Limit:** Removed rows are not confirmed duplicates. Reporting counts cannot establish causality.

## Reproduce the calculation

From the extracted folder or repository root, use Python 3.11 or later. No dependencies or API keys are needed.

```console
python -m agents.report
python -m agents.report prompt
```

The first command calculates the [result](examples/report-result.json) from the
[source snapshot](examples/report-input.json). It does not rerun the underlying study.
The second prints the [model prompt](examples/report-prompt.txt) locally.

## Check a Claude or ChatGPT answer

Optionally paste only the supplied prompt into a new chat. Save the JSON reply without
Markdown fences as `reply.json`. Use `Get-Content -Raw reply.json | python -m agents.report check`
in PowerShell or `python -m agents.report check < reply.json` in a POSIX shell.
Try removing a source in a copy: the checker should reject it. No data is sent automatically.
Agreement checks arithmetic and provenance, not scientific validity.

[Review skill](skills/check-report/SKILL.md) · Research and education only. Human review required.
