from datetime import date, timedelta

import numpy as np
import pytest

from pvagent.ingest import CaseReport, CaseSeries
from pvagent.temporal import (
    detect_change_point,
    mann_kendall,
    monitor_pairs,
    temporal_profile,
    window_key,
    window_labels,
)


def test_window_key_labels():
    assert window_key(date(2024, 2, 17), "month") == "2024-02"
    assert window_key(date(2024, 2, 17), "quarter") == "2024-Q1"
    assert window_key(date(2024, 11, 2), "quarter") == "2024-Q4"
    assert window_key(date(2024, 11, 2), "year") == "2024"
    with pytest.raises(ValueError):
        window_key(date(2024, 1, 1), "fortnight")


def test_mann_kendall_detects_monotone_increase():
    result = mann_kendall(list(range(12)))
    # a strictly increasing series of n = 12 has S = n(n-1)/2 = 66 and tau = 1
    assert result.s_statistic == pytest.approx(66.0)
    assert result.tau == pytest.approx(1.0)
    assert result.p_value < 0.001
    assert result.direction == "increasing"


def test_mann_kendall_detects_monotone_decrease_and_flatness():
    down = mann_kendall(list(range(12, 0, -1)))
    assert down.s_statistic == pytest.approx(-66.0)
    assert down.direction == "decreasing"

    flat = mann_kendall([5] * 12)
    assert flat.s_statistic == pytest.approx(0.0)
    assert flat.direction == "none"

    noisy = mann_kendall([4, 6, 5, 4, 6, 5, 4, 6, 5, 4, 6, 5])
    assert noisy.direction == "none"
    assert noisy.p_value > 0.05


def test_mann_kendall_needs_enough_windows():
    short = mann_kendall([1, 2, 3])
    assert short.n_windows == 3
    assert np.isnan(short.p_value)


def test_change_point_found_at_the_injected_step():
    counts = [1, 0, 1, 1, 0, 1] + [9, 11, 10, 12, 9, 10]
    change = detect_change_point(counts, [f"w{i}" for i in range(12)])
    assert change.index == 6
    assert change.label == "w6"
    assert change.detected
    assert change.rate_before == pytest.approx(4 / 6)
    assert change.rate_after == pytest.approx(61 / 6)
    assert change.rate_ratio > 10


def test_change_point_not_detected_in_a_stable_series():
    counts = [5, 6, 5, 4, 5, 6, 5, 5, 6, 4, 5, 5]
    change = detect_change_point(counts)
    assert not change.detected
    assert change.p_value > 0.05


def test_change_point_requires_minimum_segments():
    change = detect_change_point([1, 2, 3, 4])
    assert change.index is None
    assert not change.detected


def _series_with_growth() -> CaseSeries:
    reports: list[CaseReport] = []
    index = 0
    start = date(2023, 1, 15)
    # background pairs, flat across time
    for quarter in range(12):
        day = start + timedelta(days=92 * quarter)
        for _ in range(30):
            index += 1
            reports.append(
                CaseReport(f"B{index:05d}", day, "other_drug", "headache")
            )
        # the monitored pair grows quarter by quarter
        for _ in range(quarter):
            index += 1
            reports.append(
                CaseReport(f"S{index:05d}", day, "study_drug", "seizure", serious=True)
            )
        for _ in range(5):
            index += 1
            reports.append(CaseReport(f"O{index:05d}", day, "study_drug", "nausea"))
    return CaseSeries(reports, source="test")


def test_temporal_profile_flags_an_emerging_pair():
    series = _series_with_growth()
    profile = temporal_profile(series, "study_drug", "seizure", window="quarter")
    assert profile.counts == list(range(12))
    assert profile.cumulative_counts[-1] == sum(range(12))
    assert profile.trend.direction == "increasing"
    assert profile.change_point.rate_ratio > 1.0
    assert profile.emerging
    assert any("increasing trend" in note for note in profile.notes)
    assert profile.final is not None and profile.final.is_signal


def test_temporal_profile_is_quiet_for_a_flat_pair():
    series = _series_with_growth()
    profile = temporal_profile(series, "other_drug", "headache", window="quarter")
    assert profile.trend.direction == "none"
    assert not profile.emerging


def test_window_labels_cover_the_whole_period_without_gaps():
    series = _series_with_growth()
    labels = window_labels(series, "quarter")
    assert labels[0] == "2023-Q1"
    assert len(labels) == 12
    assert labels == sorted(labels)


def test_monitor_pairs_puts_emerging_pairs_first():
    series = _series_with_growth()
    profiles = monitor_pairs(
        series, [("other_drug", "headache"), ("study_drug", "seizure")]
    )
    assert profiles[0].drug == "study_drug"
    assert profiles[0].emerging
    assert not profiles[1].emerging
