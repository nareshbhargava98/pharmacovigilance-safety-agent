"""Temporal monitoring of a drug-event pair.

Three complementary views:

* **Cumulative tracking** - recompute the disproportionality measures at the
  end of each time window using all data up to that point, which is how a
  signal is watched as a database grows.
* **Trend testing** - the Mann-Kendall rank-based trend test
  (Mann, 1945, *Econometrica* 13; Kendall, *Rank Correlation Methods*, 1948)
  applied to the per-window case counts, with the normal approximation and a
  tie correction.
* **Change-point detection** - a Poisson likelihood-ratio scan over candidate
  split points, reporting the split with the strongest evidence of a rate
  change and an approximate p-value from the chi-square distribution of the
  likelihood-ratio statistic.

A temporal flag means reporting behaviour changed.  It does not mean risk
changed, and it never establishes causality.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Sequence

import numpy as np
from scipy import stats

from .disproportionality import (
    DisproportionalityResult,
    SignalCriteria,
    analyse_pair,
    build_contingency,
)
from .ingest import CaseReport, CaseSeries

WINDOWS = ("month", "quarter", "year")


def window_key(day: date, window: str = "month") -> str:
    """Label the calendar window a date falls in."""
    if window == "month":
        return f"{day.year:04d}-{day.month:02d}"
    if window == "quarter":
        return f"{day.year:04d}-Q{(day.month - 1) // 3 + 1}"
    if window == "year":
        return f"{day.year:04d}"
    raise ValueError(f"unknown window {window!r}; expected one of {WINDOWS}")


def _window_sort_key(label: str) -> tuple[int, int]:
    if "-Q" in label:
        year, quarter = label.split("-Q")
        return int(year), int(quarter)
    if "-" in label:
        year, month = label.split("-")
        return int(year), int(month)
    return int(label), 0


def window_labels(series: CaseSeries, window: str = "month") -> list[str]:
    """Every window label between the first and last report, with no gaps."""
    start, end = series.date_range()
    labels: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        labels.append(window_key(date(year, month, 1), window))
        month += 1
        if month > 12:
            year, month = year + 1, 1
    seen: set[str] = set()
    ordered = [l for l in labels if not (l in seen or seen.add(l))]
    return sorted(ordered, key=_window_sort_key)


@dataclass
class TrendTest:
    """Mann-Kendall trend test applied to a count series."""

    s_statistic: float
    tau: float
    z_score: float
    p_value: float
    direction: str
    n_windows: int

    def to_dict(self) -> dict[str, object]:
        return {
            "mann_kendall_s": self.s_statistic,
            "kendall_tau": self.tau,
            "z_score": self.z_score,
            "p_value": self.p_value,
            "direction": self.direction,
            "n_windows": self.n_windows,
        }


def mann_kendall(counts: Sequence[float], *, alpha: float = 0.05) -> TrendTest:
    """Rank-based monotonic trend test with tie correction.

    Returns a ``direction`` of ``increasing``, ``decreasing`` or ``none``; the
    direction is only declared when the two-sided p-value is below ``alpha``.
    """
    x = np.asarray(counts, dtype=float)
    x = x[np.isfinite(x)]
    n = x.size
    if n < 4:
        return TrendTest(float("nan"), float("nan"), float("nan"), float("nan"), "none", n)

    diffs = np.sign(x[None, :] - x[:, None])
    s = float(np.sum(np.triu(diffs, k=1)))

    _, tie_counts = np.unique(x, return_counts=True)
    tie_term = float(np.sum(tie_counts * (tie_counts - 1) * (2 * tie_counts + 5)))
    variance = (n * (n - 1) * (2 * n + 5) - tie_term) / 18.0
    if variance <= 0:
        return TrendTest(s, 0.0, 0.0, 1.0, "none", n)

    if s > 0:
        z = (s - 1) / np.sqrt(variance)
    elif s < 0:
        z = (s + 1) / np.sqrt(variance)
    else:
        z = 0.0
    p = float(2.0 * (1.0 - stats.norm.cdf(abs(z))))
    tau = float(2.0 * s / (n * (n - 1)))
    direction = "none"
    if p < alpha:
        direction = "increasing" if s > 0 else "decreasing"
    return TrendTest(s, tau, float(z), p, direction, n)


@dataclass
class ChangePoint:
    """Result of the Poisson likelihood-ratio scan."""

    index: int | None
    label: str | None
    rate_before: float
    rate_after: float
    rate_ratio: float
    statistic: float
    p_value: float
    alpha: float

    @property
    def detected(self) -> bool:
        return (
            self.index is not None
            and np.isfinite(self.p_value)
            and self.p_value < self.alpha
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "change_point_index": self.index,
            "change_point_label": self.label,
            "rate_before": self.rate_before,
            "rate_after": self.rate_after,
            "rate_ratio": self.rate_ratio,
            "likelihood_ratio_statistic": self.statistic,
            "p_value": self.p_value,
            "detected": self.detected,
        }


def _poisson_loglik(counts: np.ndarray) -> float:
    total = float(counts.sum())
    n = counts.size
    if n == 0:
        return 0.0
    rate = total / n
    if rate <= 0:
        return 0.0
    return float(total * np.log(rate) - n * rate)


def detect_change_point(
    counts: Sequence[float],
    labels: Sequence[str] | None = None,
    *,
    min_segment: int = 3,
    alpha: float = 0.05,
) -> ChangePoint:
    """Scan for the split point that best explains a change in reporting rate.

    For every admissible split the data are modelled as two Poisson segments
    with their own rates; the maximised likelihood ratio against a single-rate
    model is referred to a chi-square distribution with one degree of freedom.
    """
    x = np.asarray(counts, dtype=float)
    n = x.size
    if n < 2 * min_segment:
        return ChangePoint(None, None, float("nan"), float("nan"), float("nan"),
                           float("nan"), float("nan"), alpha)

    null_ll = _poisson_loglik(x)
    best_stat = -np.inf
    best_index = None
    for split in range(min_segment, n - min_segment + 1):
        stat = 2.0 * (
            _poisson_loglik(x[:split]) + _poisson_loglik(x[split:]) - null_ll
        )
        if stat > best_stat:
            best_stat, best_index = stat, split

    assert best_index is not None
    before = float(np.mean(x[:best_index]))
    after = float(np.mean(x[best_index:]))
    ratio = after / before if before > 0 else float("inf")
    p_value = float(stats.chi2.sf(max(best_stat, 0.0), df=1))
    label = labels[best_index] if labels is not None and best_index < len(labels) else None
    return ChangePoint(
        index=best_index,
        label=label,
        rate_before=before,
        rate_after=after,
        rate_ratio=ratio,
        statistic=float(best_stat),
        p_value=p_value,
        alpha=alpha,
    )


@dataclass
class TemporalProfile:
    """Per-window and cumulative view of one drug-event pair."""

    drug: str
    reaction: str
    window: str
    labels: list[str]
    counts: list[int]
    cumulative_counts: list[int]
    cumulative_ic_low: list[float]
    cumulative_prr: list[float]
    trend: TrendTest
    change_point: ChangePoint
    final: DisproportionalityResult | None = None
    emerging: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "drug": self.drug,
            "reaction": self.reaction,
            "window": self.window,
            "labels": self.labels,
            "counts": self.counts,
            "cumulative_counts": self.cumulative_counts,
            "cumulative_ic_credible_low": self.cumulative_ic_low,
            "cumulative_prr": self.cumulative_prr,
            "trend": self.trend.to_dict(),
            "change_point": self.change_point.to_dict(),
            "emerging": self.emerging,
            "notes": self.notes,
            "final_measures": self.final.to_dict() if self.final else None,
        }


def _reports_up_to(series: CaseSeries, label: str, window: str) -> CaseSeries:
    cutoff = _window_sort_key(label)
    kept: list[CaseReport] = [
        r
        for r in series
        if _window_sort_key(window_key(r.report_date, window)) <= cutoff
    ]
    return CaseSeries(kept, source=series.source)


def temporal_profile(
    series: CaseSeries,
    drug: str,
    reaction: str,
    *,
    window: str = "quarter",
    criteria: SignalCriteria | None = None,
    alpha: float = 0.05,
) -> TemporalProfile:
    """Build the cumulative and per-window profile for one drug-event pair."""
    criteria = criteria or SignalCriteria()
    labels = window_labels(series, window)
    counts = []
    for label in labels:
        counts.append(
            sum(
                1
                for r in series
                if r.drug == drug
                and r.reaction == reaction
                and window_key(r.report_date, window) == label
            )
        )
    cumulative = np.cumsum(counts).astype(int).tolist()

    cumulative_ic_low: list[float] = []
    cumulative_prr: list[float] = []
    final_result: DisproportionalityResult | None = None
    for label in labels:
        subset = _reports_up_to(series, label, window)
        if len(subset) == 0:
            cumulative_ic_low.append(float("nan"))
            cumulative_prr.append(float("nan"))
            continue
        result = analyse_pair(build_contingency(subset, drug, reaction), criteria)
        cumulative_ic_low.append(result.ic.ic_low)
        cumulative_prr.append(result.prr.prr)
        final_result = result

    trend = mann_kendall(counts, alpha=alpha)
    change = detect_change_point(counts, labels, alpha=alpha)

    notes: list[str] = []
    emerging = False
    if trend.direction == "increasing":
        notes.append("case counts show a significant increasing trend")
        emerging = True
    if change.detected and change.rate_ratio > 1.0:
        notes.append(
            f"reporting rate increased around {change.label} "
            f"({change.rate_before:.2f} -> {change.rate_after:.2f} cases per {window})"
        )
        emerging = True
    first_positive = next(
        (i for i, v in enumerate(cumulative_ic_low) if np.isfinite(v) and v > 0), None
    )
    if first_positive is not None:
        notes.append(
            f"IC credible lower bound first exceeded 0 in {labels[first_positive]}"
        )
    if final_result is not None and not final_result.is_signal:
        emerging = False
        notes.append(
            "pair does not meet the disproportionality criteria on the full series"
        )
    return TemporalProfile(
        drug=drug,
        reaction=reaction,
        window=window,
        labels=labels,
        counts=counts,
        cumulative_counts=cumulative,
        cumulative_ic_low=cumulative_ic_low,
        cumulative_prr=cumulative_prr,
        trend=trend,
        change_point=change,
        final=final_result,
        emerging=emerging,
        notes=notes,
    )


def monitor_pairs(
    series: CaseSeries,
    pairs: Iterable[tuple[str, str]],
    *,
    window: str = "quarter",
    criteria: SignalCriteria | None = None,
) -> list[TemporalProfile]:
    """Build temporal profiles for several pairs, strongest trend first."""
    profiles = [
        temporal_profile(series, drug, reaction, window=window, criteria=criteria)
        for drug, reaction in pairs
    ]
    profiles.sort(key=lambda p: (not p.emerging, -(p.trend.tau if np.isfinite(p.trend.tau) else 0)))
    return profiles
