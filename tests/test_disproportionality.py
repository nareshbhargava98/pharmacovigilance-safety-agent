import math

import numpy as np
import pytest

from pvagent.disproportionality import (
    ContingencyTable,
    SignalCriteria,
    analyse_pair,
    build_contingency,
    information_component,
    iter_contingencies,
    proportional_reporting_ratio,
    reporting_odds_ratio,
    screen_series,
    signals_only,
)
from pvagent.ingest import CaseReport, CaseSeries
from datetime import date

# Reference table used for the hand-computed checks below.
#   a = 20, b = 80, c = 100, d = 1800, N = 2000
TABLE = ContingencyTable(drug="drug_x", reaction="event_y", a=20, b=80, c=100, d=1800)


def test_expected_count_is_the_independence_product():
    # (a + b) * (a + c) / N = 100 * 120 / 2000 = 6
    assert TABLE.total == 2000
    assert TABLE.expected == pytest.approx(6.0)


def test_prr_matches_hand_computation():
    result = proportional_reporting_ratio(TABLE)
    # (20 / 100) / (100 / 1900) = 0.2 / 0.05263157894736842 = 3.8
    assert result.prr == pytest.approx(3.8, rel=1e-12)


def test_prr_chi_square_matches_the_yates_formula():
    a, b, c, d = TABLE.a, TABLE.b, TABLE.c, TABLE.d
    n = TABLE.total
    numerator = n * (abs(a * d - b * c) - n / 2) ** 2
    denominator = (a + b) * (c + d) * (a + c) * (b + d)
    expected_chi2 = numerator / denominator  # 34.0153...
    result = proportional_reporting_ratio(TABLE)
    assert result.chi_square == pytest.approx(expected_chi2, rel=1e-9)
    assert result.chi_square == pytest.approx(34.0153, abs=1e-3)
    assert result.p_value < 1e-7


def test_prr_confidence_interval_matches_the_published_standard_error():
    result = proportional_reporting_ratio(TABLE)
    se = math.sqrt(1 / 20 - 1 / 100 + 1 / 100 - 1 / 1900)
    low = 3.8 * math.exp(-1.959963984540054 * se)
    high = 3.8 * math.exp(1.959963984540054 * se)
    assert result.ci_low == pytest.approx(low, rel=1e-9)
    assert result.ci_high == pytest.approx(high, rel=1e-9)
    assert result.ci_low > 1.0


def test_ror_and_interval_match_hand_computation():
    result = reporting_odds_ratio(TABLE)
    # (20 * 1800) / (80 * 100) = 36000 / 8000 = 4.5
    assert result.ror == pytest.approx(4.5, rel=1e-12)
    se = math.sqrt(1 / 20 + 1 / 80 + 1 / 100 + 1 / 1800)
    assert result.standard_error == pytest.approx(se, rel=1e-12)
    assert result.ci_low == pytest.approx(4.5 * math.exp(-1.959963984540054 * se), rel=1e-9)
    assert result.ci_high == pytest.approx(4.5 * math.exp(1.959963984540054 * se), rel=1e-9)
    assert result.ci_low == pytest.approx(2.6490, abs=1e-3)
    assert result.ci_high == pytest.approx(7.6440, abs=1e-3)
    assert result.zero_cell_correction == 0.0


def test_ror_applies_haldane_correction_for_a_zero_cell():
    table = ContingencyTable("d", "e", a=0, b=50, c=10, d=1000)
    result = reporting_odds_ratio(table)
    assert result.zero_cell_correction == 0.5
    assert np.isfinite(result.ror)
    expected = (0.5 * 1000.5) / (50.5 * 10.5)
    assert result.ror == pytest.approx(expected, rel=1e-12)
    assert result.ci_low < 1.0


def test_information_component_matches_hand_computation():
    result = information_component(TABLE)
    # log2((20 + 0.5) / (6 + 0.5)) = log2(3.153846...) = 1.6571...
    assert result.ic == pytest.approx(math.log2(20.5 / 6.5), rel=1e-12)
    assert result.ic == pytest.approx(1.6571, abs=1e-3)
    assert result.ic_low < result.ic < result.ic_high
    assert result.ic_low > 0.0
    assert result.expected == pytest.approx(6.0)


def test_information_component_shrinks_small_counts_towards_zero():
    small = ContingencyTable("d", "e", a=2, b=8, c=10, d=1980)
    large = ContingencyTable("d", "e", a=200, b=800, c=1000, d=198000)
    # identical observed/expected ratio, very different evidence
    assert small.expected == pytest.approx(0.06, rel=1e-9)
    ic_small = information_component(small)
    ic_large = information_component(large)
    assert ic_small.ic < ic_large.ic
    assert ic_small.ic_low < ic_large.ic_low
    assert ic_small.ic_low < 0.0 < ic_large.ic_low


def test_no_association_gives_measures_near_the_null():
    table = ContingencyTable("d", "e", a=50, b=450, c=150, d=1350)
    prr = proportional_reporting_ratio(table)
    ror = reporting_odds_ratio(table)
    ic = information_component(table)
    assert prr.prr == pytest.approx(1.0, abs=1e-9)
    assert ror.ror == pytest.approx(1.0, abs=1e-9)
    assert ror.ci_low < 1.0 < ror.ci_high
    assert abs(ic.ic) < 0.05
    assert ic.ic_low < 0.0


def test_signal_criteria_applied_to_a_strong_and_a_null_pair():
    strong = analyse_pair(TABLE)
    assert strong.is_signal
    assert {"min_cases", "prr", "chi_square", "ror_ci", "ic_credible"} <= set(
        strong.criteria_met
    )

    null = analyse_pair(ContingencyTable("d", "e", a=50, b=450, c=150, d=1350))
    assert not null.is_signal
    assert "prr" not in null.criteria_met

    too_few = analyse_pair(ContingencyTable("d", "e", a=2, b=0, c=1, d=2000))
    assert not too_few.is_signal
    assert "min_cases" not in too_few.criteria_met


def test_min_case_criterion_is_configurable():
    table = ContingencyTable("d", "e", a=4, b=10, c=4, d=2000)
    lenient = analyse_pair(table, SignalCriteria(min_cases=3))
    strict = analyse_pair(table, SignalCriteria(min_cases=10))
    assert "min_cases" in lenient.criteria_met
    assert "min_cases" not in strict.criteria_met
    assert not strict.is_signal


def _series() -> CaseSeries:
    reports = []
    index = 0

    def add(drug: str, reaction: str, n: int) -> None:
        nonlocal index
        for _ in range(n):
            index += 1
            reports.append(
                CaseReport(
                    report_id=f"R{index:05d}",
                    report_date=date(2024, 1, 1),
                    drug=drug,
                    reaction=reaction,
                )
            )

    add("drug_x", "event_y", 20)
    add("drug_x", "event_z", 80)
    add("drug_w", "event_y", 100)
    add("drug_w", "event_z", 1800)
    return CaseSeries(reports)


def test_build_contingency_counts_the_four_cells():
    table = build_contingency(_series(), "drug_x", "event_y")
    assert (table.a, table.b, table.c, table.d) == (20, 80, 100, 1800)


def test_iter_contingencies_is_consistent_with_build_contingency():
    series = _series()
    tables = {(t.drug, t.reaction): t for t in iter_contingencies(series)}
    assert len(tables) == 4
    for (drug, reaction), table in tables.items():
        direct = build_contingency(series, drug, reaction)
        assert (table.a, table.b, table.c, table.d) == (
            direct.a,
            direct.b,
            direct.c,
            direct.d,
        )
        assert table.total == len(series)


def test_screen_series_ranks_and_filters():
    results = screen_series(_series(), min_count=3)
    assert results[0].table.drug == "drug_x"
    assert results[0].table.reaction == "event_y"
    signals = signals_only(results)
    assert [(s.table.drug, s.table.reaction) for s in signals] == [
        ("drug_x", "event_y")
    ]


def test_negative_cells_rejected():
    with pytest.raises(ValueError):
        ContingencyTable("d", "e", a=-1, b=1, c=1, d=1)
