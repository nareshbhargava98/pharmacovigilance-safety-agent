"""Case-report ingestion and the normalised internal schema.

The internal schema is deliberately small and explicit.  It is **not** the
ICH E2B structure and does not use its element names; it is an illustrative
schema authored for this repository.

Reaction terms are plain generic English strings.  No licensed medical
terminology (such as MedDRA) is bundled, required or reproduced here; a user
who holds the appropriate licence can map these free-text terms to a coded
dictionary themselves.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Iterator, Sequence

SEX_VALUES = ("female", "male", "unknown")
OUTCOME_VALUES = (
    "recovered",
    "recovering",
    "not_recovered",
    "recovered_with_sequelae",
    "fatal",
    "unknown",
)
SERIOUSNESS_VALUES = ("non_serious", "serious")
REPORTER_VALUES = ("physician", "pharmacist", "other_health_professional", "consumer", "unknown")

REQUIRED_COLUMNS = (
    "report_id",
    "report_date",
    "drug",
    "reaction",
)


class IngestError(ValueError):
    """Raised when a case-report source cannot be parsed into the schema."""


def _parse_date(text: str) -> date:
    text = (text or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise IngestError(f"unparseable report date: {text!r}")


def _parse_float(text: str) -> float:
    text = (text or "").strip()
    if not text:
        return float("nan")
    try:
        return float(text)
    except ValueError as exc:
        raise IngestError(f"unparseable numeric value: {text!r}") from exc


def normalise_term(term: str) -> str:
    """Lower-case, collapse whitespace and strip punctuation noise from a term."""
    cleaned = " ".join((term or "").strip().lower().replace("_", " ").split())
    return cleaned.rstrip(".")


def normalise_code(value: str) -> str:
    """Normalise a short code-like field (country, identifier) to snake case."""
    cleaned = " ".join((value or "").strip().lower().split())
    return cleaned.replace(" ", "_").replace("-", "_")


def age_group(age_years: float) -> str:
    """Coarse age banding used for stratification and duplicate detection."""
    if age_years != age_years:  # nan
        return "unknown"
    if age_years < 2:
        return "infant"
    if age_years < 12:
        return "child"
    if age_years < 18:
        return "adolescent"
    if age_years < 65:
        return "adult"
    return "elderly"


@dataclass(frozen=True)
class CaseReport:
    """One adverse-event case report in the normalised internal schema."""

    report_id: str
    report_date: date
    drug: str
    reaction: str
    age_years: float = float("nan")
    sex: str = "unknown"
    country: str = "unknown"
    serious: bool = False
    outcome: str = "unknown"
    reporter_type: str = "unknown"
    daily_dose_mg: float = float("nan")
    time_to_onset_days: float = float("nan")
    source_row: int = -1

    @property
    def age_group(self) -> str:
        return age_group(self.age_years)

    @property
    def fatal(self) -> bool:
        return self.outcome == "fatal"

    def to_dict(self) -> dict[str, object]:
        return {
            "report_id": self.report_id,
            "report_date": self.report_date.isoformat(),
            "drug": self.drug,
            "reaction": self.reaction,
            "age_years": self.age_years,
            "age_group": self.age_group,
            "sex": self.sex,
            "country": self.country,
            "serious": self.serious,
            "outcome": self.outcome,
            "reporter_type": self.reporter_type,
            "daily_dose_mg": self.daily_dose_mg,
            "time_to_onset_days": self.time_to_onset_days,
        }


@dataclass
class CaseSeries:
    """A collection of case reports with convenience accessors.

    No dataframe library is used; the series keeps plain Python objects and
    builds numpy arrays on demand.
    """

    reports: list[CaseReport] = field(default_factory=list)
    source: str = "in-memory"

    def __len__(self) -> int:
        return len(self.reports)

    def __iter__(self) -> Iterator[CaseReport]:
        return iter(self.reports)

    def __getitem__(self, index: int) -> CaseReport:
        return self.reports[index]

    @property
    def drugs(self) -> list[str]:
        return sorted({r.drug for r in self.reports})

    @property
    def reactions(self) -> list[str]:
        return sorted({r.reaction for r in self.reports})

    def date_range(self) -> tuple[date, date]:
        if not self.reports:
            raise IngestError("empty case series has no date range")
        dates = [r.report_date for r in self.reports]
        return min(dates), max(dates)

    def filter(self, **criteria: object) -> "CaseSeries":
        """Return a new series keeping reports whose attributes match exactly."""
        kept = [
            r
            for r in self.reports
            if all(getattr(r, key) == value for key, value in criteria.items())
        ]
        return CaseSeries(kept, source=f"{self.source}|filter{criteria}")

    def counts_by(self, attribute: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for report in self.reports:
            key = str(getattr(report, attribute))
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))

    def pair_counts(self) -> dict[tuple[str, str], int]:
        """Number of reports for each ``(drug, reaction)`` pair."""
        out: dict[tuple[str, str], int] = {}
        for report in self.reports:
            key = (report.drug, report.reaction)
            out[key] = out.get(key, 0) + 1
        return out

    def extend(self, reports: Iterable[CaseReport]) -> None:
        self.reports.extend(reports)


def load_case_reports(
    path: str | Path,
    *,
    strict: bool = False,
) -> CaseSeries:
    """Read a case-report CSV into the normalised internal schema.

    Required columns: ``report_id``, ``report_date``, ``drug``, ``reaction``.
    Optional columns: ``age_years``, ``sex``, ``country``, ``serious``,
    ``outcome``, ``reporter_type``, ``daily_dose_mg``, ``time_to_onset_days``.

    Unknown values are normalised rather than dropped, so that counts stay
    honest.  With ``strict=True`` an unrecognised categorical value raises
    instead of being mapped to ``unknown``.
    """
    target = Path(path)
    reports: list[CaseReport] = []
    with target.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise IngestError(f"{target}: file has no header row")
        headers = [f.strip().lower() for f in reader.fieldnames]
        missing = [c for c in REQUIRED_COLUMNS if c not in headers]
        if missing:
            raise IngestError(f"{target}: missing required column(s) {missing}")

        for index, raw in enumerate(reader, start=2):
            row = {
                key: (raw[orig] or "").strip()
                for key, orig in zip(headers, reader.fieldnames)
            }
            reports.append(_row_to_report(row, index, strict=strict))
    return CaseSeries(reports, source=str(target))


def _coerce_choice(value: str, allowed: Sequence[str], *, strict: bool, field_name: str) -> str:
    normalised = normalise_term(value).replace(" ", "_")
    if normalised in allowed:
        return normalised
    if strict and normalised:
        raise IngestError(f"unrecognised {field_name}: {value!r}")
    return "unknown" if "unknown" in allowed else allowed[0]


def _coerce_bool(value: str) -> bool:
    return normalise_term(value) in {"1", "true", "yes", "y", "serious"}


def _row_to_report(row: dict[str, str], index: int, *, strict: bool) -> CaseReport:
    return CaseReport(
        report_id=row["report_id"] or f"ROW-{index}",
        report_date=_parse_date(row["report_date"]),
        drug=normalise_term(row["drug"]),
        reaction=normalise_term(row["reaction"]),
        age_years=_parse_float(row.get("age_years", "")),
        sex=_coerce_choice(row.get("sex", ""), SEX_VALUES, strict=strict, field_name="sex"),
        country=normalise_code(row.get("country", "")) or "unknown",
        serious=_coerce_bool(row.get("serious", "")),
        outcome=_coerce_choice(
            row.get("outcome", ""), OUTCOME_VALUES, strict=strict, field_name="outcome"
        ),
        reporter_type=_coerce_choice(
            row.get("reporter_type", ""),
            REPORTER_VALUES,
            strict=strict,
            field_name="reporter_type",
        ),
        daily_dose_mg=_parse_float(row.get("daily_dose_mg", "")),
        time_to_onset_days=_parse_float(row.get("time_to_onset_days", "")),
        source_row=index,
    )


def write_case_reports(series: CaseSeries, path: str | Path) -> Path:
    """Write a case series back out in the same CSV schema."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "report_id",
        "report_date",
        "drug",
        "reaction",
        "age_years",
        "sex",
        "country",
        "serious",
        "outcome",
        "reporter_type",
        "daily_dose_mg",
        "time_to_onset_days",
    ]
    with target.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for report in series:
            record = report.to_dict()
            writer.writerow({k: record[k] for k in fields})
    return target
