"""Structured safety-report generator.

The structure emitted here is an **illustrative schema authored for this
repository** (``pvagent-safety-report/1``).  It is inspired by the general
*concepts* a safety report has to carry - who sent it, what data it covers,
what was observed, what was concluded, what the limitations are - but it is
not the ICH E2B structure, does not use its element names as a reproduction of
that standard, and contains no text from any standard or official document.
It must not be used for any regulatory submission.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence
from xml.etree import ElementTree as ET

from .disproportionality import DisproportionalityResult
from .ingest import CaseSeries
from .temporal import TemporalProfile
from .triage import TriageSummary

SCHEMA_ID = "pvagent-safety-report/1"

DISCLAIMER = (
    "Research and educational output generated from synthetic data. "
    "Not validated for clinical, pharmacovigilance-operational or regulatory "
    "use. Disproportionate reporting is a property of a reporting database "
    "and does not establish causality."
)


@dataclass
class ReportMetadata:
    """Who produced the report and under what conditions."""

    sender_id: str = "unspecified-sender"
    report_title: str = "Synthetic signal detection summary"
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    data_is_synthetic: bool = True
    schema: str = SCHEMA_ID

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "report_title": self.report_title,
            "sender_id": self.sender_id,
            "generated_at": self.generated_at,
            "data_is_synthetic": self.data_is_synthetic,
            "disclaimer": DISCLAIMER,
        }


@dataclass
class SafetyReport:
    """An illustrative structured safety report."""

    metadata: ReportMetadata
    data_source: dict[str, Any]
    signal_assessments: list[dict[str, Any]]
    case_triage: dict[str, Any]
    flagged_series: list[dict[str, Any]]
    limitations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_metadata": self.metadata.to_dict(),
            "data_source": self.data_source,
            "signal_assessments": self.signal_assessments,
            "case_triage": self.case_triage,
            "flagged_case_series": self.flagged_series,
            "limitations": self.limitations,
        }

    def write_json(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), indent=2, default=_json_default) + "\n",
            encoding="utf-8",
        )
        return target

    def write_xml(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        root = _dict_to_xml("safety_report", self.to_dict())
        root.set("schema", self.metadata.schema)
        root.set("illustrative", "true")
        tree = ET.ElementTree(root)
        ET.indent(tree, space="  ")
        tree.write(target, encoding="utf-8", xml_declaration=True)
        return target


def _json_default(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"cannot serialise {type(value).__name__}")


def _safe_tag(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in str(name))
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"item_{cleaned}"
    return cleaned


def _dict_to_xml(tag: str, payload: Any) -> ET.Element:
    element = ET.Element(_safe_tag(tag))
    if isinstance(payload, dict):
        for key, value in payload.items():
            element.append(_dict_to_xml(key, value))
    elif isinstance(payload, (list, tuple)):
        for item in payload:
            element.append(_dict_to_xml("item", item))
    elif payload is None:
        element.text = ""
    elif isinstance(payload, bool):
        element.text = "true" if payload else "false"
    else:
        element.text = str(payload)
    return element


DEFAULT_LIMITATIONS: tuple[str, ...] = (
    "Spontaneous reporting data are a convenience sample: under-reporting, "
    "stimulated reporting and media attention all distort counts.",
    "No denominator of exposed patients is available, so reporting rates "
    "cannot be converted into incidence or risk.",
    "Disproportionality compares a pair against the rest of the same database; "
    "a competition bias arises when one drug or event dominates the database.",
    "Confounding by indication, co-medication and underlying disease is not "
    "addressed by any measure in this report.",
    "Duplicate detection is heuristic; residual duplicates inflate counts and "
    "over-aggressive merging deflates them.",
    "All data analysed here is synthetic and generated by a seeded script in "
    "this repository, so no finding is a real safety finding.",
)


def build_report(
    series: CaseSeries,
    results: Sequence[DisproportionalityResult],
    *,
    triage: TriageSummary | None = None,
    profiles: Iterable[TemporalProfile] = (),
    flagged: Sequence[dict[str, Any]] = (),
    sender_id: str = "unspecified-sender",
    title: str = "Synthetic signal detection summary",
    max_assessments: int = 25,
    deduplication: dict[str, Any] | None = None,
) -> SafetyReport:
    """Assemble the structured report from pipeline outputs."""
    start, end = series.date_range() if len(series) else (None, None)
    profile_index = {(p.drug, p.reaction): p for p in profiles}

    assessments: list[dict[str, Any]] = []
    for result in list(results)[:max_assessments]:
        key = (result.table.drug, result.table.reaction)
        entry: dict[str, Any] = {
            "product_name": result.table.drug,
            "event_term": result.table.reaction,
            "case_counts": {
                "cases_with_product_and_event": result.table.a,
                "cases_with_product_other_events": result.table.b,
                "cases_with_event_other_products": result.table.c,
                "cases_with_neither": result.table.d,
                "expected_under_independence": result.table.expected,
            },
            "measures": {
                "proportional_reporting_ratio": result.prr.to_dict(),
                "reporting_odds_ratio": result.ror.to_dict(),
                "information_component": result.ic.to_dict(),
            },
            "criteria_met": result.criteria_met,
            "disproportionate_reporting": result.is_signal,
            "interpretation": _interpretation(result),
        }
        profile = profile_index.get(key)
        if profile is not None:
            entry["temporal_assessment"] = {
                "window": profile.window,
                "counts_per_window": profile.counts,
                "cumulative_counts": profile.cumulative_counts,
                "trend": profile.trend.to_dict(),
                "change_point": profile.change_point.to_dict(),
                "emerging": profile.emerging,
                "notes": profile.notes,
            }
        assessments.append(entry)

    data_source: dict[str, Any] = {
        "source_label": series.source,
        "synthetic": True,
        "n_reports": len(series),
        "n_products": len(series.drugs),
        "n_event_terms": len(series.reactions),
        "first_report_date": start.isoformat() if start else None,
        "last_report_date": end.isoformat() if end else None,
        "terminology": (
            "Plain generic English event terms. No licensed medical "
            "terminology is bundled, required or reproduced."
        ),
    }
    if deduplication is not None:
        data_source["deduplication"] = deduplication

    return SafetyReport(
        metadata=ReportMetadata(sender_id=sender_id, report_title=title),
        data_source=data_source,
        signal_assessments=assessments,
        case_triage=triage.to_dict() if triage else {},
        flagged_series=list(flagged),
        limitations=list(DEFAULT_LIMITATIONS),
    )


def _interpretation(result: DisproportionalityResult) -> str:
    met = ", ".join(result.criteria_met) or "none"
    if result.is_signal:
        return (
            f"Reporting of '{result.table.reaction}' with '{result.table.drug}' is "
            f"disproportionate in this database (criteria met: {met}). This is a "
            "hypothesis for review, not evidence of causation; clinical "
            "assessment of the individual case series is required."
        )
    return (
        f"No disproportionate reporting detected for this pair (criteria met: "
        f"{met}). Absence of a statistical signal does not exclude a risk."
    )
