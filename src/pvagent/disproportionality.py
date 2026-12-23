"""Disproportionality analysis on a 2x2 drug-event contingency table.

Implemented measures are the standard, openly published ones:

* **Proportional Reporting Ratio (PRR)** with a chi-square statistic -
  Evans SJW, Waller PC, Davis S (2001), *Use of proportional reporting ratios
  (PRRs) for signal generation from spontaneous adverse drug reaction
  reports*, Pharmacoepidemiology and Drug Safety 10(6).
* **Reporting Odds Ratio (ROR)** with a 95% confidence interval from the
  Woolf (log-odds) standard error - van Puijenbroek EP et al. (2002),
  *A comparison of measures of disproportionality for signal detection in
  spontaneous reporting systems*, Pharmacoepidemiology and Drug Safety 11(1).
* An **Information Component (IC)** style Bayesian shrinkage measure with a
  credible interval, in the spirit of the Bayesian confidence propagation
  neural network of Bate et al. (1998), *European Journal of Clinical
  Pharmacology* 54, and the Gamma-Poisson shrinkage of DuMouchel (1999),
  *The American Statistician* 53(3).  The implementation here uses a
  Gamma-Poisson posterior on the observed-to-expected ratio, which gives a
  closed-form credible interval and the same qualitative shrinkage behaviour.

The formulas are reimplemented from their published definitions; no text or
code from any source is reproduced.

Nothing in this module establishes causality.  Disproportionate reporting is a
property of a reporting database, not of a drug.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np
from scipy import stats

from .ingest import CaseSeries


@dataclass(frozen=True)
class ContingencyTable:
    """The 2x2 table for one drug-event pair.

    ``a`` reports of the drug with the event, ``b`` reports of the drug with
    any other event, ``c`` reports of other drugs with the event, ``d`` all
    remaining reports.
    """

    drug: str
    reaction: str
    a: int
    b: int
    c: int
    d: int

    def __post_init__(self) -> None:
        for name in ("a", "b", "c", "d"):
            if getattr(self, name) < 0:
                raise ValueError(f"contingency cell {name} must be non-negative")

    @property
    def total(self) -> int:
        return self.a + self.b + self.c + self.d

    @property
    def expected(self) -> float:
        """Expected count under independence of drug and event."""
        if self.total == 0:
            return float("nan")
        return (self.a + self.b) * (self.a + self.c) / self.total

    def as_matrix(self) -> np.ndarray:
        return np.array([[self.a, self.b], [self.c, self.d]], dtype=float)

    def to_dict(self) -> dict[str, object]:
        return {
            "drug": self.drug,
            "reaction": self.reaction,
            "a": self.a,
            "b": self.b,
            "c": self.c,
            "d": self.d,
            "total": self.total,
            "expected": self.expected,
        }


def build_contingency(
    series: CaseSeries, drug: str, reaction: str
) -> ContingencyTable:
    """Count the 2x2 table for one drug-event pair from a case series."""
    a = b = c = d = 0
    for report in series:
        same_drug = report.drug == drug
        same_reaction = report.reaction == reaction
        if same_drug and same_reaction:
            a += 1
        elif same_drug:
            b += 1
        elif same_reaction:
            c += 1
        else:
            d += 1
    return ContingencyTable(drug=drug, reaction=reaction, a=a, b=b, c=c, d=d)


def iter_contingencies(
    series: CaseSeries, *, min_count: int = 1
) -> list[ContingencyTable]:
    """Build the contingency table for every observed pair at or above ``min_count``."""
    pair_counts = series.pair_counts()
    drug_counts = series.counts_by("drug")
    reaction_counts = series.counts_by("reaction")
    total = len(series)
    tables: list[ContingencyTable] = []
    for (drug, reaction), a in sorted(pair_counts.items()):
        if a < min_count:
            continue
        drug_total = drug_counts[drug]
        reaction_total = reaction_counts[reaction]
        b = drug_total - a
        c = reaction_total - a
        tables.append(
            ContingencyTable(
                drug=drug, reaction=reaction, a=a, b=b, c=c, d=total - a - b - c
            )
        )
    return tables


# -- measures -----------------------------------------------------------


@dataclass
class PRRResult:
    """Proportional reporting ratio with its chi-square statistic."""

    prr: float
    chi_square: float
    p_value: float
    ci_low: float
    ci_high: float

    def to_dict(self) -> dict[str, float]:
        return {
            "prr": self.prr,
            "prr_ci_low": self.ci_low,
            "prr_ci_high": self.ci_high,
            "chi_square": self.chi_square,
            "chi_square_p": self.p_value,
        }


def proportional_reporting_ratio(
    table: ContingencyTable, *, yates: bool = True, confidence: float = 0.95
) -> PRRResult:
    """PRR = [a/(a+b)] / [c/(c+d)], with a chi-square test of the 2x2 table.

    The chi-square uses Yates' continuity correction by default, which is the
    form usually paired with the PRR signal criterion.
    """
    a, b, c, d = table.a, table.b, table.c, table.d
    if (a + b) == 0 or (c + d) == 0 or c == 0:
        prr = float("nan")
    else:
        exposed = a / (a + b)
        unexposed = c / (c + d)
        prr = float("inf") if unexposed == 0 else exposed / unexposed

    matrix = table.as_matrix()
    if np.all(matrix.sum(axis=0) > 0) and np.all(matrix.sum(axis=1) > 0):
        chi2, p_value = stats.chi2_contingency(matrix, correction=yates)[:2]
        chi2, p_value = float(chi2), float(p_value)
    else:
        chi2, p_value = float("nan"), float("nan")

    if a > 0 and c > 0 and np.isfinite(prr):
        se = np.sqrt(1.0 / a - 1.0 / (a + b) + 1.0 / c - 1.0 / (c + d))
        z = float(stats.norm.ppf(0.5 + confidence / 2.0))
        ci_low = float(np.exp(np.log(prr) - z * se))
        ci_high = float(np.exp(np.log(prr) + z * se))
    else:
        ci_low = ci_high = float("nan")

    return PRRResult(prr, chi2, p_value, ci_low, ci_high)


@dataclass
class RORResult:
    """Reporting odds ratio with a Woolf 95% confidence interval."""

    ror: float
    ci_low: float
    ci_high: float
    standard_error: float
    zero_cell_correction: float

    def to_dict(self) -> dict[str, float]:
        return {
            "ror": self.ror,
            "ror_ci_low": self.ci_low,
            "ror_ci_high": self.ci_high,
            "ror_log_se": self.standard_error,
            "zero_cell_correction": self.zero_cell_correction,
        }


def reporting_odds_ratio(
    table: ContingencyTable,
    *,
    confidence: float = 0.95,
    haldane_correction: float = 0.5,
) -> RORResult:
    """ROR = (a/b) / (c/d) with the Woolf log-odds standard error.

    When any cell is zero, Haldane's correction adds 0.5 to all four cells,
    which keeps the estimate and its interval finite.
    """
    cells = np.array([table.a, table.b, table.c, table.d], dtype=float)
    correction = 0.0
    if np.any(cells == 0):
        correction = haldane_correction
        cells = cells + correction
    a, b, c, d = cells
    if b == 0 or c == 0 or d == 0:
        return RORResult(float("nan"), float("nan"), float("nan"), float("nan"), correction)
    ror = (a * d) / (b * c)
    se = float(np.sqrt(1.0 / a + 1.0 / b + 1.0 / c + 1.0 / d))
    z = float(stats.norm.ppf(0.5 + confidence / 2.0))
    return RORResult(
        ror=float(ror),
        ci_low=float(np.exp(np.log(ror) - z * se)),
        ci_high=float(np.exp(np.log(ror) + z * se)),
        standard_error=se,
        zero_cell_correction=correction,
    )


@dataclass
class ICResult:
    """Information-component style shrinkage measure with a credible interval."""

    ic: float
    ic_low: float
    ic_high: float
    observed: int
    expected: float
    shrinkage: float

    def to_dict(self) -> dict[str, float]:
        return {
            "ic": self.ic,
            "ic_credible_low": self.ic_low,
            "ic_credible_high": self.ic_high,
            "observed": float(self.observed),
            "expected": self.expected,
            "shrinkage": self.shrinkage,
        }


def information_component(
    table: ContingencyTable,
    *,
    shrinkage: float = 0.5,
    credible_mass: float = 0.95,
) -> ICResult:
    """Log2 observed-to-expected ratio under a Gamma-Poisson posterior.

    With a ``Gamma(shrinkage, shrinkage)`` prior on the relative reporting rate
    and a Poisson likelihood for the observed count, the posterior of the
    ratio is ``Gamma(a + shrinkage, scale = 1 / (E + shrinkage))``.  The point
    estimate reported is ``log2((a + k) / (E + k))`` and the credible interval
    comes from the posterior quantiles.  Small counts are pulled towards zero,
    which is the whole point of the shrinkage.
    """
    if shrinkage <= 0:
        raise ValueError("shrinkage parameter must be positive")
    expected = table.expected
    if not np.isfinite(expected) or table.total == 0:
        nan = float("nan")
        return ICResult(nan, nan, nan, table.a, expected, shrinkage)

    point = float(np.log2((table.a + shrinkage) / (expected + shrinkage)))
    posterior = stats.gamma(a=table.a + shrinkage, scale=1.0 / (expected + shrinkage))
    tail = (1.0 - credible_mass) / 2.0
    low = float(np.log2(max(posterior.ppf(tail), 1e-12)))
    high = float(np.log2(max(posterior.ppf(1.0 - tail), 1e-12)))
    return ICResult(point, low, high, table.a, float(expected), shrinkage)


# -- signal criteria ----------------------------------------------------


@dataclass
class SignalCriteria:
    """Thresholds applied to the three measures.

    Defaults are the conventional published screening criteria: at least three
    cases, PRR of at least 2 with a chi-square of at least 4, a reporting odds
    ratio whose lower 95% confidence bound exceeds 1, and a positive lower
    bound of the information-component credible interval.
    """

    min_cases: int = 3
    min_prr: float = 2.0
    min_chi_square: float = 4.0
    ror_ci_low_above: float = 1.0
    ic_low_above: float = 0.0


@dataclass
class DisproportionalityResult:
    """All three measures plus the criteria met for one drug-event pair."""

    table: ContingencyTable
    prr: PRRResult
    ror: RORResult
    ic: ICResult
    criteria: SignalCriteria = field(default_factory=SignalCriteria)

    @property
    def criteria_met(self) -> list[str]:
        met: list[str] = []
        c = self.criteria
        if self.table.a >= c.min_cases:
            met.append("min_cases")
        if np.isfinite(self.prr.prr) and self.prr.prr >= c.min_prr:
            met.append("prr")
        if np.isfinite(self.prr.chi_square) and self.prr.chi_square >= c.min_chi_square:
            met.append("chi_square")
        if np.isfinite(self.ror.ci_low) and self.ror.ci_low > c.ror_ci_low_above:
            met.append("ror_ci")
        if np.isfinite(self.ic.ic_low) and self.ic.ic_low > c.ic_low_above:
            met.append("ic_credible")
        return met

    @property
    def is_signal(self) -> bool:
        """A signal of disproportionate reporting, not a causal conclusion.

        Requires the case-count floor plus at least two of the three measure
        families (PRR with its chi-square, ROR interval, IC interval).
        """
        met = set(self.criteria_met)
        if "min_cases" not in met:
            return False
        families = [
            {"prr", "chi_square"}.issubset(met),
            "ror_ci" in met,
            "ic_credible" in met,
        ]
        return sum(families) >= 2

    def to_dict(self) -> dict[str, object]:
        return {
            **self.table.to_dict(),
            **self.prr.to_dict(),
            **self.ror.to_dict(),
            **self.ic.to_dict(),
            "criteria_met": self.criteria_met,
            "is_signal": self.is_signal,
        }


def analyse_pair(
    table: ContingencyTable, criteria: SignalCriteria | None = None
) -> DisproportionalityResult:
    """Compute PRR, ROR and IC for one contingency table and apply thresholds."""
    return DisproportionalityResult(
        table=table,
        prr=proportional_reporting_ratio(table),
        ror=reporting_odds_ratio(table),
        ic=information_component(table),
        criteria=criteria or SignalCriteria(),
    )


def screen_series(
    series: CaseSeries,
    *,
    criteria: SignalCriteria | None = None,
    min_count: int = 1,
    drugs: Sequence[str] | None = None,
) -> list[DisproportionalityResult]:
    """Run disproportionality analysis across every pair in a case series.

    Results are sorted by descending lower bound of the IC credible interval,
    which ranks by the most shrinkage-conservative evidence first.
    """
    criteria = criteria or SignalCriteria()
    tables = iter_contingencies(series, min_count=min_count)
    if drugs is not None:
        wanted = {d for d in drugs}
        tables = [t for t in tables if t.drug in wanted]
    results = [analyse_pair(t, criteria) for t in tables]
    results.sort(
        key=lambda r: (
            -(r.ic.ic_low if np.isfinite(r.ic.ic_low) else -np.inf),
            r.table.drug,
            r.table.reaction,
        )
    )
    return results


def signals_only(
    results: Iterable[DisproportionalityResult],
) -> list[DisproportionalityResult]:
    return [r for r in results if r.is_signal]
