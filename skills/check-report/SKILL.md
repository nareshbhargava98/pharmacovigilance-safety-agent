---
name: check-report
description: Reconcile the aggregate figures in the drug safety example and verify a proposed JSON summary.
---

# Where did the report count change?

1. Use `examples/report-input.json` only. The figures are a snapshot from README.md · Demo output, data/case_reports.csv.
2. Compare the original file with the 3,951 reports in the deduplicated summary. Keep the units and source references together.
3. Run `python -m agents.report` and compare with `examples/report-result.json`.
4. To evaluate a model answer, pass its raw JSON to `python -m agents.report check` on standard input.
   Reject mismatched values, missing sources and changed review status.
5. Explain this limit: Removed rows are not confirmed duplicates. Reporting counts cannot establish causality. Leave approval to a human.
