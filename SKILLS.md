# Skill index

The existing [AGENTS.md](AGENTS.md) defines the operating contract. These
playbooks are documentation for a human or compatible assistant; their
presence does not mean an autonomous runtime is running.

- [Case Series Assessment](skills/case-series-assessment.md)
- [Disproportionality Review](skills/disproportionality-review.md)
- [Evidence Handoff Review](skills/evidence-handoff-review.md)
- [Safety Report Drafting](skills/safety-report-drafting.md)
- [Signal Triage Workflow](skills/signal-triage-workflow.md)
- [Temporal Signal Monitoring](skills/temporal-signal-monitoring.md)

The evidence-handoff example is a deterministic, offline metadata check.
Bundled examples are synthetic and not validated for clinical or regulatory use.

<!-- review-case -->
## Pharmacovigilance example

[Is this a new report or a retelling?](skills/review-reporting-provenance/SKILL.md) · [Metadata exercise](examples/evidence_case.json) · [Expected JSON](examples/expected-handoff.json)

Refer the provenance question to a safety reviewer. Leave duplicate status unresolved.

<!-- report-review -->
## Report review

[Where did the report count change?](SHOWCASE.md) · [Skill](skills/check-report/SKILL.md) · [Offline reviewer](agents/report.py)

Removed rows are not confirmed duplicates. Reporting counts cannot establish causality.
