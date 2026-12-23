---
name: safety-report-drafting
description: Assemble the illustrative structured safety report from completed analyses, with correct non-causal language, limitations and synthetic-data labelling.
---

# Safety report drafting

Use at the end of a screening run, when a structured artefact is required.

## Steps

1. Confirm every input exists: the described case series, the screening results,
   the temporal profiles for signalled pairs, and the triage summary.
2. Build the report with `pvagent.report.build_report`. Check the header carries
   the schema id `pvagent-safety-report/1`, the generation timestamp, the data
   source and the synthetic-data label.
3. Write both serialisations: `write_json` and `write_xml`. Confirm the XML
   parses back and that element names match the JSON keys.
4. Read the interpretation text of each finding. It must describe
   *disproportionate reporting*, name the criteria met, and end with the human
   action required. Reject any sentence that implies causation, risk magnitude
   or a label change.
5. Confirm the limitations block is present and complete.

## Output

Paths to the JSON and XML files, the schema id, the number of findings, and a
summary of the limitations attached.

## Guardrails

- The schema is authored in this repository and is illustrative only. It is not
  ICH E2B, is not interoperable with regulatory systems, and must never be
  described or submitted as if it were.
- No licensed terminology appears in the report; event terms are plain strings.
- The synthetic-data label and the disclaimer are not optional fields and must
  not be stripped for presentation.
- No real product, company or person is named as the subject of a finding.
