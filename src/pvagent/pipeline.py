"""End-to-end safety signal detection pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from .disproportionality import (
    DisproportionalityResult,
    SignalCriteria,
    screen_series,
    signals_only,
)
from .ingest import CaseSeries, load_case_reports
from .report import SafetyReport, build_report
from .temporal import TemporalProfile, monitor_pairs
from .triage import (
    DeduplicationResult,
    TriageSummary,
    deduplicate,
    flag_case_series_of_interest,
    triage_series,
)


@dataclass
class PipelineConfig:
    """Knobs for a full run."""

    min_case_count: int = 3
    window: str = "quarter"
    deduplicate_cases: bool = True
    duplicate_window_days: int = 30
    max_monitored_pairs: int = 8
    criteria: SignalCriteria = field(default_factory=SignalCriteria)
    sender_id: str = "unspecified-sender"


@dataclass
class PipelineResult:
    """Everything a run produces."""

    series: CaseSeries
    dedup: DeduplicationResult | None
    results: list[DisproportionalityResult]
    signals: list[DisproportionalityResult]
    profiles: list[TemporalProfile]
    triage: TriageSummary
    flagged: list[dict[str, object]]
    report: SafetyReport

    def to_dict(self) -> dict[str, object]:
        return self.report.to_dict()


def run_pipeline(
    source: str | Path | CaseSeries,
    config: PipelineConfig | None = None,
) -> PipelineResult:
    """Load, deduplicate, screen, monitor, triage and report.

    ``source`` may be a path to a case-report CSV or an already-loaded
    :class:`~pvagent.ingest.CaseSeries`.
    """
    config = config or PipelineConfig()
    series = (
        source
        if isinstance(source, CaseSeries)
        else load_case_reports(source)
    )

    dedup: DeduplicationResult | None = None
    working = series
    if config.deduplicate_cases:
        dedup = deduplicate(series, window_days=config.duplicate_window_days)
        working = dedup.deduplicated

    results = screen_series(
        working, criteria=config.criteria, min_count=config.min_case_count
    )
    signals = signals_only(results)

    monitored_pairs = [
        (r.table.drug, r.table.reaction)
        for r in (signals or results)[: config.max_monitored_pairs]
    ]
    profiles = monitor_pairs(
        working, monitored_pairs, window=config.window, criteria=config.criteria
    )

    triage = triage_series(working)
    flagged = flag_case_series_of_interest(working, min_cases=config.min_case_count)

    report = build_report(
        working,
        results,
        triage=triage,
        profiles=profiles,
        flagged=flagged,
        sender_id=config.sender_id,
        deduplication=dedup.to_dict() if dedup else None,
    )
    return PipelineResult(
        series=working,
        dedup=dedup,
        results=results,
        signals=signals,
        profiles=profiles,
        triage=triage,
        flagged=flagged,
        report=report,
    )


def write_outputs(result: PipelineResult, out_dir: str | Path) -> dict[str, Path]:
    """Write the JSON and XML forms of the structured safety report."""
    out = Path(out_dir)
    return {
        "json": result.report.write_json(out / "safety_report.json"),
        "xml": result.report.write_xml(out / "safety_report.xml"),
    }


def top_signals(
    result: PipelineResult, n: int = 10
) -> Sequence[DisproportionalityResult]:
    return result.signals[:n]
