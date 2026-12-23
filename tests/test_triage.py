from datetime import date, timedelta

import pytest

from pvagent.ingest import CaseReport, CaseSeries
from pvagent.triage import (
    DESIGNATED_EVENTS_OF_INTEREST,
    deduplicate,
    flag_case_series_of_interest,
    is_designated_event,
    score_report,
    triage_series,
)


def _report(rid: str, day: date, **kwargs) -> CaseReport:
    base = dict(drug="simudipine", reaction="seizure", age_years=60.0, sex="female",
                country="country_a")
    base.update(kwargs)
    return CaseReport(report_id=rid, report_date=day, **base)


def test_near_duplicate_reports_are_merged():
    day = date(2024, 1, 10)
    reports = [
        _report("R1", day),
        _report("R2", day + timedelta(days=12), age_years=60.8),
        _report("R3", day + timedelta(days=200)),  # outside the window
        _report("R4", day, drug="fictamine"),  # different drug
    ]
    result = deduplicate(CaseSeries(reports), window_days=30)
    assert result.n_input == 4
    assert len(result.deduplicated) == 3
    assert result.n_removed == 1
    assert len(result.groups) == 1
    group = result.groups[0]
    assert group.size == 2
    assert set(group.to_dict()["duplicate_report_ids"]) == {"R2"}


def test_deduplication_keeps_the_most_severe_outcome_as_primary():
    day = date(2024, 2, 1)
    reports = [
        _report("R1", day, outcome="recovered"),
        _report("R2", day + timedelta(days=3), outcome="fatal", serious=True),
    ]
    result = deduplicate(CaseSeries(reports))
    assert len(result.deduplicated) == 1
    assert result.deduplicated[0].report_id == "R2"
    assert result.deduplicated[0].outcome == "fatal"


def test_differing_age_outside_tolerance_is_not_a_duplicate():
    day = date(2024, 2, 1)
    reports = [
        _report("R1", day, age_years=30.0),
        _report("R2", day + timedelta(days=2), age_years=30.0 + 10),
    ]
    # both land in the 'adult' band, so only the age tolerance separates them
    result = deduplicate(CaseSeries(reports), age_tolerance_years=2.0)
    assert len(result.deduplicated) == 2
    assert result.groups == []


def test_missing_age_does_not_block_a_match():
    day = date(2024, 2, 1)
    reports = [
        _report("R1", day, age_years=float("nan")),
        _report("R2", day + timedelta(days=1), age_years=float("nan")),
    ]
    result = deduplicate(CaseSeries(reports))
    assert len(result.deduplicated) == 1


def test_seriousness_score_is_the_sum_of_its_documented_components():
    report = _report(
        "R1",
        date(2024, 1, 1),
        reaction="agranulocytosis",
        serious=True,
        outcome="fatal",
        reporter_type="physician",
        age_years=80.0,
    )
    score = score_report(report)
    # 5 (fatal) + 3 (serious) + 3 (designated) + 1 (elderly) + 2 (physician) = 14
    assert score.seriousness_score == 14
    assert score.designated_event
    assert score.priority == "expedited_review"
    assert len(score.reasons) == 5


def test_low_severity_report_scores_low():
    report = _report(
        "R2",
        date(2024, 1, 1),
        reaction="headache",
        serious=False,
        outcome="recovered",
        reporter_type="consumer",
        age_years=40.0,
    )
    score = score_report(report)
    assert score.seriousness_score == 0
    assert not score.designated_event
    assert score.priority == "monitor"


def test_priority_bands():
    base = dict(reaction="headache", reporter_type="consumer", age_years=40.0)
    routine = score_report(
        _report("R3", date(2024, 1, 1), outcome="not_recovered", **base)
    )
    priority = score_report(
        _report("R4", date(2024, 1, 1), outcome="not_recovered", serious=True, **base)
    )
    assert routine.priority == "routine_review"
    assert priority.priority == "priority_review"


def test_designated_event_matching_is_term_normalised():
    assert is_designated_event("Acute   Liver Failure")
    assert is_designated_event("torsades_de_pointes")
    assert not is_designated_event("headache")
    assert all(is_designated_event(term) for term in DESIGNATED_EVENTS_OF_INTEREST)


def test_triage_summary_counts_and_ordering():
    reports = [
        _report("R1", date(2024, 1, 1), reaction="acute liver failure",
                serious=True, outcome="fatal"),
        _report("R2", date(2024, 1, 2), reaction="headache", outcome="recovered"),
        _report("R3", date(2024, 1, 3), reaction="seizure", serious=True,
                outcome="not_recovered"),
    ]
    summary = triage_series(CaseSeries(reports))
    assert summary.n_reports == 3
    assert summary.n_serious == 2
    assert summary.n_fatal == 1
    assert summary.n_designated == 2
    assert summary.top(1)[0].report_id == "R1"
    assert sum(summary.priority_counts.values()) == 3


def test_flagging_rules_require_a_trigger_and_enough_cases():
    reports = []
    for i in range(4):
        reports.append(
            _report(f"S{i}", date(2024, 1, 1 + i), reaction="acute liver failure",
                    serious=True, outcome="not_recovered", time_to_onset_days=10.0 + i)
        )
    for i in range(6):
        reports.append(
            _report(f"M{i}", date(2024, 2, 1 + i), reaction="headache",
                    serious=False, outcome="recovered")
        )
    reports.append(_report("X1", date(2024, 3, 1), reaction="rash"))

    flags = flag_case_series_of_interest(CaseSeries(reports), min_cases=3)
    flagged_pairs = {(f["drug"], f["reaction"]) for f in flags}
    assert ("simudipine", "acute liver failure") in flagged_pairs
    assert ("simudipine", "headache") not in flagged_pairs  # no trigger
    assert ("simudipine", "rash") not in flagged_pairs  # below min_cases
    entry = next(f for f in flags if f["reaction"] == "acute liver failure")
    assert entry["n_cases"] == 4
    assert entry["serious_fraction"] == pytest.approx(1.0)
    assert entry["median_time_to_onset_days"] == pytest.approx(11.5)
    assert "designated event of interest" in entry["triggers"]
