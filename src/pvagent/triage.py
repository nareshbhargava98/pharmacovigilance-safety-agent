"""Case-series triage: deduplication, seriousness scoring and flagging rules.

Nothing here is a clinical judgement.  The seriousness score is an explicit,
auditable arithmetic rule defined in this module, and the designation list is
an illustrative set of generic medical terms authored for this repository - it
is not a licensed terminology, not a regulatory list, and not medical advice.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Sequence

from .ingest import CaseReport, CaseSeries, normalise_term

#: Illustrative generic event terms treated as designated events of interest.
#: Authored for this repository; not a licensed dictionary or official list.
DESIGNATED_EVENTS_OF_INTEREST: tuple[str, ...] = (
    "acute liver failure",
    "agranulocytosis",
    "anaphylactic reaction",
    "aplastic anaemia",
    "cardiac arrest",
    "pulmonary embolism",
    "rhabdomyolysis",
    "seizure",
    "severe skin reaction",
    "torsades de pointes",
)

OUTCOME_SCORES: dict[str, int] = {
    "fatal": 5,
    "not_recovered": 3,
    "recovered_with_sequelae": 3,
    "recovering": 1,
    "recovered": 0,
    "unknown": 1,
}

REPORTER_WEIGHTS: dict[str, int] = {
    "physician": 2,
    "pharmacist": 2,
    "other_health_professional": 1,
    "consumer": 0,
    "unknown": 0,
}


# -- deduplication ------------------------------------------------------


@dataclass(frozen=True)
class DuplicateKey:
    """Blocking key used to find candidate duplicate reports."""

    drug: str
    reaction: str
    sex: str
    age_group: str
    country: str


def duplicate_key(report: CaseReport) -> DuplicateKey:
    return DuplicateKey(
        drug=report.drug,
        reaction=report.reaction,
        sex=report.sex,
        age_group=report.age_group,
        country=report.country,
    )


@dataclass
class DuplicateGroup:
    """A set of reports judged to describe the same case."""

    key: DuplicateKey
    primary: CaseReport
    duplicates: list[CaseReport] = field(default_factory=list)

    @property
    def size(self) -> int:
        return 1 + len(self.duplicates)

    def to_dict(self) -> dict[str, object]:
        return {
            "drug": self.key.drug,
            "reaction": self.key.reaction,
            "sex": self.key.sex,
            "age_group": self.key.age_group,
            "country": self.key.country,
            "primary_report_id": self.primary.report_id,
            "duplicate_report_ids": [r.report_id for r in self.duplicates],
            "group_size": self.size,
        }


@dataclass
class DeduplicationResult:
    """Outcome of the deduplication pass."""

    deduplicated: CaseSeries
    groups: list[DuplicateGroup]
    n_input: int

    @property
    def n_removed(self) -> int:
        return self.n_input - len(self.deduplicated)

    def to_dict(self) -> dict[str, object]:
        return {
            "n_input": self.n_input,
            "n_retained": len(self.deduplicated),
            "n_removed": self.n_removed,
            "n_groups": len(self.groups),
            "groups": [g.to_dict() for g in self.groups],
        }


def _age_close(a: float, b: float, tolerance: float) -> bool:
    if a != a or b != b:  # nan on either side is not evidence against a match
        return True
    return abs(a - b) <= tolerance


def deduplicate(
    series: CaseSeries,
    *,
    window_days: int = 30,
    age_tolerance_years: float = 2.0,
) -> DeduplicationResult:
    """Collapse near-duplicate reports using deterministic blocking rules.

    Two reports are treated as the same case when they share drug, reaction,
    sex, age band and country, their report dates fall within ``window_days``
    of each other, and their recorded ages agree within
    ``age_tolerance_years``.  The earliest report is kept as the primary; a
    report with a more severe outcome is preferred as primary on ties, so that
    seriousness is never lost by deduplication.
    """
    blocks: dict[DuplicateKey, list[CaseReport]] = {}
    for report in series:
        blocks.setdefault(duplicate_key(report), []).append(report)

    retained: list[CaseReport] = []
    groups: list[DuplicateGroup] = []
    for key, reports in blocks.items():
        reports = sorted(reports, key=lambda r: (r.report_date, r.report_id))
        clusters: list[list[CaseReport]] = []
        for report in reports:
            placed = False
            for cluster in clusters:
                anchor = cluster[0]
                same_window = abs((report.report_date - anchor.report_date).days) <= window_days
                if same_window and _age_close(
                    report.age_years, anchor.age_years, age_tolerance_years
                ):
                    cluster.append(report)
                    placed = True
                    break
            if not placed:
                clusters.append([report])
        for cluster in clusters:
            primary = max(
                cluster,
                key=lambda r: (
                    OUTCOME_SCORES.get(r.outcome, 0),
                    r.serious,
                    -r.report_date.toordinal(),
                ),
            )
            retained.append(primary)
            others = [r for r in cluster if r.report_id != primary.report_id]
            if others:
                groups.append(DuplicateGroup(key=key, primary=primary, duplicates=others))

    retained.sort(key=lambda r: (r.report_date, r.report_id))
    groups.sort(key=lambda g: (-g.size, g.primary.report_id))
    return DeduplicationResult(
        deduplicated=CaseSeries(retained, source=f"{series.source}|deduplicated"),
        groups=groups,
        n_input=len(series),
    )


# -- seriousness scoring ------------------------------------------------


@dataclass
class TriageScore:
    """Seriousness and priority assessment for one report."""

    report_id: str
    drug: str
    reaction: str
    seriousness_score: int
    designated_event: bool
    priority: str
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "report_id": self.report_id,
            "drug": self.drug,
            "reaction": self.reaction,
            "seriousness_score": self.seriousness_score,
            "designated_event": self.designated_event,
            "priority": self.priority,
            "reasons": self.reasons,
        }


def is_designated_event(
    reaction: str, designated: Sequence[str] | None = None
) -> bool:
    """Whether a reaction term matches the illustrative designation list."""
    terms = designated or DESIGNATED_EVENTS_OF_INTEREST
    term = normalise_term(reaction)
    return any(normalise_term(d) == term for d in terms)


def score_report(
    report: CaseReport,
    *,
    designated: Sequence[str] | None = None,
) -> TriageScore:
    """Score one report on an explicit additive scale.

    Components: outcome severity (0-5), the serious flag (+3), membership of
    the designation list (+3), paediatric or elderly age (+1), and reporter
    qualification (0-2).  The scale is a convention defined here for triage
    ordering only.
    """
    reasons: list[str] = []
    score = OUTCOME_SCORES.get(report.outcome, 1)
    if score:
        reasons.append(f"outcome '{report.outcome}' contributes {score}")
    if report.serious:
        score += 3
        reasons.append("report flagged serious (+3)")
    designated_hit = is_designated_event(report.reaction, designated)
    if designated_hit:
        score += 3
        reasons.append("reaction is on the designated-event list (+3)")
    if report.age_group in {"infant", "child", "adolescent", "elderly"}:
        score += 1
        reasons.append(f"age group '{report.age_group}' (+1)")
    weight = REPORTER_WEIGHTS.get(report.reporter_type, 0)
    if weight:
        score += weight
        reasons.append(f"reporter '{report.reporter_type}' (+{weight})")

    if score >= 9:
        priority = "expedited_review"
    elif score >= 6:
        priority = "priority_review"
    elif score >= 3:
        priority = "routine_review"
    else:
        priority = "monitor"

    return TriageScore(
        report_id=report.report_id,
        drug=report.drug,
        reaction=report.reaction,
        seriousness_score=score,
        designated_event=designated_hit,
        priority=priority,
        reasons=reasons,
    )


@dataclass
class TriageSummary:
    """Aggregate triage view of a case series."""

    n_reports: int
    n_serious: int
    n_fatal: int
    n_designated: int
    priority_counts: dict[str, int]
    scores: list[TriageScore]

    def top(self, n: int = 10) -> list[TriageScore]:
        return sorted(
            self.scores, key=lambda s: (-s.seriousness_score, s.report_id)
        )[:n]

    def to_dict(self) -> dict[str, object]:
        return {
            "n_reports": self.n_reports,
            "n_serious": self.n_serious,
            "n_fatal": self.n_fatal,
            "n_designated_events": self.n_designated,
            "priority_counts": self.priority_counts,
            "top_reports": [s.to_dict() for s in self.top()],
        }


def triage_series(
    series: CaseSeries,
    *,
    designated: Sequence[str] | None = None,
) -> TriageSummary:
    """Score every report and summarise the resulting workload."""
    scores = [score_report(r, designated=designated) for r in series]
    priority_counts: dict[str, int] = {}
    for score in scores:
        priority_counts[score.priority] = priority_counts.get(score.priority, 0) + 1
    return TriageSummary(
        n_reports=len(series),
        n_serious=sum(1 for r in series if r.serious),
        n_fatal=sum(1 for r in series if r.fatal),
        n_designated=sum(1 for s in scores if s.designated_event),
        priority_counts=dict(sorted(priority_counts.items())),
        scores=scores,
    )


def flag_case_series_of_interest(
    series: CaseSeries,
    *,
    min_cases: int = 3,
    min_serious_fraction: float = 0.5,
    designated: Sequence[str] | None = None,
) -> list[dict[str, object]]:
    """Flag drug-event pairs whose case series warrants manual review.

    Rule set, applied per pair: at least ``min_cases`` reports, and at least
    one of - a serious fraction at or above ``min_serious_fraction``, any fatal
    outcome, or membership of the designation list.
    """
    grouped: dict[tuple[str, str], list[CaseReport]] = {}
    for report in series:
        grouped.setdefault((report.drug, report.reaction), []).append(report)

    flags: list[dict[str, object]] = []
    for (drug, reaction), reports in sorted(grouped.items()):
        if len(reports) < min_cases:
            continue
        n_serious = sum(1 for r in reports if r.serious)
        n_fatal = sum(1 for r in reports if r.fatal)
        serious_fraction = n_serious / len(reports)
        designated_hit = is_designated_event(reaction, designated)
        triggers: list[str] = []
        if serious_fraction >= min_serious_fraction:
            triggers.append(f"serious fraction {serious_fraction:.2f}")
        if n_fatal:
            triggers.append(f"{n_fatal} fatal outcome(s)")
        if designated_hit:
            triggers.append("designated event of interest")
        if not triggers:
            continue
        flags.append(
            {
                "drug": drug,
                "reaction": reaction,
                "n_cases": len(reports),
                "n_serious": n_serious,
                "n_fatal": n_fatal,
                "serious_fraction": serious_fraction,
                "designated_event": designated_hit,
                "triggers": triggers,
                "median_time_to_onset_days": _median_time_to_onset(reports),
            }
        )
    flags.sort(key=lambda f: (-int(f["n_fatal"]), -int(f["n_cases"])))
    return flags


def _median_time_to_onset(reports: Iterable[CaseReport]) -> float:
    values = sorted(
        r.time_to_onset_days for r in reports if r.time_to_onset_days == r.time_to_onset_days
    )
    if not values:
        return float("nan")
    mid = len(values) // 2
    if len(values) % 2:
        return float(values[mid])
    return float((values[mid - 1] + values[mid]) / 2.0)


def earliest_report_date(series: CaseSeries) -> date | None:
    dates = [r.report_date for r in series]
    return min(dates) if dates else None
