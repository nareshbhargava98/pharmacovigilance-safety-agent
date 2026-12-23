"""Seeded generator for the synthetic adverse-event dataset bundled here.

Everything produced by this module is **simulated**.  The drug names are
invented, the reaction terms are plain generic English strings, and no real
case report, patient, product or regulatory database is represented.  The
generator does not download anything and is fully deterministic given its seed.

A user who holds the necessary licences and permissions can point the loader in
``pvagent.ingest`` at their own extract of a public reporting database instead;
this repository ships only simulated data and makes no network calls.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .ingest import CaseReport, CaseSeries

DEFAULT_SEED = 20260101

#: Invented product names. Any resemblance to a real product is unintended.
SYNTHETIC_DRUGS: tuple[str, ...] = (
    "simudipine",
    "fictamine",
    "notarealazine",
    "placebomab",
    "syntholol",
    "vehiclomycin",
)

#: Plain generic English reaction terms. No licensed terminology is used.
BACKGROUND_REACTIONS: tuple[str, ...] = (
    "headache",
    "nausea",
    "dizziness",
    "rash",
    "fatigue",
    "diarrhoea",
    "insomnia",
    "cough",
    "raised liver enzymes",
    "low blood pressure",
    "palpitations",
    "muscle pain",
)

SEVERE_REACTIONS: tuple[str, ...] = (
    "acute liver failure",
    "agranulocytosis",
    "anaphylactic reaction",
    "rhabdomyolysis",
    "seizure",
    "severe skin reaction",
    "torsades de pointes",
    "pulmonary embolism",
)

COUNTRIES: tuple[str, ...] = ("country_a", "country_b", "country_c", "country_d")
REPORTERS: tuple[str, ...] = (
    "physician",
    "pharmacist",
    "other_health_professional",
    "consumer",
)


@dataclass
class InjectedAssociation:
    """A deliberately planted drug-event association in the synthetic data."""

    drug: str
    reaction: str
    base_rate: float
    growth_per_quarter: float = 0.0
    serious_probability: float = 0.8
    fatal_probability: float = 0.1


@dataclass
class SimulationConfig:
    """Parameters of the synthetic reporting database."""

    seed: int = DEFAULT_SEED
    n_reports: int = 4000
    start: date = date(2023, 1, 1)
    n_days: int = 1095
    duplicate_fraction: float = 0.04
    associations: list[InjectedAssociation] = field(
        default_factory=lambda: [
            InjectedAssociation(
                drug="simudipine",
                reaction="acute liver failure",
                base_rate=0.004,
                growth_per_quarter=0.0022,
                serious_probability=0.95,
                fatal_probability=0.18,
            ),
            InjectedAssociation(
                drug="fictamine",
                reaction="agranulocytosis",
                base_rate=0.012,
                growth_per_quarter=0.0,
                serious_probability=0.9,
                fatal_probability=0.08,
            ),
        ]
    )


def _quarter_index(day: date, start: date) -> int:
    return max(0, ((day.year - start.year) * 12 + (day.month - start.month)) // 3)


def simulate_case_series(config: SimulationConfig | None = None) -> CaseSeries:
    """Generate the synthetic case series.

    Background reports pair a randomly chosen drug with a randomly chosen
    reaction, so that no association exists by construction.  The injected
    associations then raise the probability of specific pairs, one of them
    growing quarter by quarter so that the temporal monitor has an emerging
    signal to find.
    """
    config = config or SimulationConfig()
    rng = np.random.default_rng(config.seed)
    reactions = BACKGROUND_REACTIONS + SEVERE_REACTIONS
    drug_weights = np.array([0.22, 0.2, 0.18, 0.15, 0.13, 0.12])
    drug_weights = drug_weights / drug_weights.sum()
    reaction_weights = np.concatenate(
        [np.full(len(BACKGROUND_REACTIONS), 1.0), np.full(len(SEVERE_REACTIONS), 0.15)]
    )
    reaction_weights = reaction_weights / reaction_weights.sum()

    reports: list[CaseReport] = []
    for index in range(config.n_reports):
        day = config.start + timedelta(days=int(rng.integers(0, config.n_days)))
        drug = str(rng.choice(SYNTHETIC_DRUGS, p=drug_weights))
        reaction = str(rng.choice(reactions, p=reaction_weights))
        serious_p = 0.45 if reaction in SEVERE_REACTIONS else 0.12
        fatal_p = 0.05 if reaction in SEVERE_REACTIONS else 0.004

        for association in config.associations:
            if drug != association.drug:
                continue
            rate = association.base_rate + association.growth_per_quarter * _quarter_index(
                day, config.start
            )
            if rng.random() < min(rate, 0.9):
                reaction = association.reaction
                serious_p = association.serious_probability
                fatal_p = association.fatal_probability
                break

        serious = bool(rng.random() < serious_p)
        if serious and rng.random() < fatal_p:
            outcome = "fatal"
        elif serious:
            outcome = str(
                rng.choice(
                    ["not_recovered", "recovering", "recovered_with_sequelae", "recovered"],
                    p=[0.25, 0.25, 0.2, 0.3],
                )
            )
        else:
            outcome = str(
                rng.choice(["recovered", "recovering", "unknown"], p=[0.7, 0.2, 0.1])
            )

        reports.append(
            CaseReport(
                report_id=f"SYN-CASE-{index + 1:06d}",
                report_date=day,
                drug=drug,
                reaction=reaction,
                age_years=float(np.clip(rng.normal(55.0, 18.0), 0.5, 98.0).round(1)),
                sex=str(rng.choice(["female", "male", "unknown"], p=[0.52, 0.45, 0.03])),
                country=str(rng.choice(COUNTRIES, p=[0.4, 0.3, 0.2, 0.1])),
                serious=serious,
                outcome=outcome,
                reporter_type=str(rng.choice(REPORTERS, p=[0.45, 0.2, 0.15, 0.2])),
                daily_dose_mg=float(np.round(rng.choice([5, 10, 20, 40, 80]) * rng.uniform(0.8, 1.2), 1)),
                time_to_onset_days=float(np.round(rng.exponential(21.0), 1)),
            )
        )

    reports.extend(_make_duplicates(reports, config, rng))
    reports.sort(key=lambda r: (r.report_date, r.report_id))
    return CaseSeries(reports, source="synthetic")


def _make_duplicates(
    reports: list[CaseReport], config: SimulationConfig, rng: np.random.Generator
) -> list[CaseReport]:
    """Re-report a fraction of cases with small perturbations, as happens in practice."""
    n_duplicates = int(round(len(reports) * config.duplicate_fraction))
    if n_duplicates <= 0:
        return []
    picks = rng.choice(len(reports), size=n_duplicates, replace=False)
    duplicates: list[CaseReport] = []
    for counter, index in enumerate(sorted(int(i) for i in picks), start=1):
        original = reports[index]
        shift = int(rng.integers(0, 21))
        duplicates.append(
            CaseReport(
                report_id=f"SYN-DUP-{counter:05d}",
                report_date=original.report_date + timedelta(days=shift),
                drug=original.drug,
                reaction=original.reaction,
                age_years=float(np.round(original.age_years + rng.normal(0.0, 0.6), 1)),
                sex=original.sex,
                country=original.country,
                serious=original.serious,
                outcome=original.outcome,
                reporter_type=str(rng.choice(REPORTERS)),
                daily_dose_mg=original.daily_dose_mg,
                time_to_onset_days=original.time_to_onset_days,
            )
        )
    return duplicates


def write_dataset(
    output_dir: str | Path, config: SimulationConfig | None = None
) -> dict[str, Path]:
    """Write the synthetic case-report CSV and its notice file."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    series = simulate_case_series(config)

    path = out / "case_reports.csv"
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
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(fields)
        for report in series:
            writer.writerow(
                [
                    report.report_id,
                    report.report_date.isoformat(),
                    report.drug,
                    report.reaction,
                    f"{report.age_years:.1f}",
                    report.sex,
                    report.country,
                    "true" if report.serious else "false",
                    report.outcome,
                    report.reporter_type,
                    f"{report.daily_dose_mg:.1f}",
                    f"{report.time_to_onset_days:.1f}",
                ]
            )

    notice = out / "DATA_NOTICE.md"
    notice.write_text(
        "# Synthetic data notice\n\n"
        "`case_reports.csv` is simulated output produced by\n"
        "`python -m pvagent.simulate`. Drug names are invented, reaction terms\n"
        "are plain generic English strings, and no real case report, patient,\n"
        "product or reporting database is represented. Nothing in this file is\n"
        "a real safety finding, and no licensed medical terminology is included.\n",
        encoding="utf-8",
    )
    return {"case_reports": path, "notice": notice}


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Regenerate the bundled synthetic adverse-event dataset."
    )
    parser.add_argument("--out", default="data", help="output directory")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--n-reports", type=int, default=4000)
    args = parser.parse_args(argv)
    paths = write_dataset(
        args.out, SimulationConfig(seed=args.seed, n_reports=args.n_reports)
    )
    for key, path in paths.items():
        print(f"{key}: {path}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
