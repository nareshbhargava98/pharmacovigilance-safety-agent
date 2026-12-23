from datetime import date

import pytest

from pvagent.ingest import (
    CaseReport,
    CaseSeries,
    IngestError,
    age_group,
    load_case_reports,
    normalise_code,
    normalise_term,
    write_case_reports,
)

HEADER = (
    "report_id,report_date,drug,reaction,age_years,sex,country,serious,"
    "outcome,reporter_type,daily_dose_mg,time_to_onset_days\n"
)


def _write(tmp_path, body: str, name: str = "cases.csv"):
    path = tmp_path / name
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def test_terms_are_normalised_on_load(tmp_path):
    path = _write(
        tmp_path,
        "R1,2024-03-05,  Simudipine ,Acute   Liver Failure.,61,Female,Country_A,"
        "true,Fatal,Physician,20,9\n",
    )
    series = load_case_reports(path)
    report = series[0]
    assert report.drug == "simudipine"
    assert report.reaction == "acute liver failure"
    assert report.sex == "female"
    assert report.outcome == "fatal"
    assert report.serious is True
    assert report.fatal is True
    assert report.age_group == "adult"
    assert report.daily_dose_mg == 20.0


def test_multiple_date_formats_accepted(tmp_path):
    path = _write(
        tmp_path,
        "R1,2024-03-05,a,x,,,,,,,,\n"
        "R2,2024/03/06,a,x,,,,,,,,\n"
        "R3,07-03-2024,a,x,,,,,,,,\n"
        "R4,20240308,a,x,,,,,,,,\n",
    )
    series = load_case_reports(path)
    assert [r.report_date for r in series] == [
        date(2024, 3, 5),
        date(2024, 3, 6),
        date(2024, 3, 7),
        date(2024, 3, 8),
    ]
    assert series.date_range() == (date(2024, 3, 5), date(2024, 3, 8))


def test_unknown_values_are_normalised_not_dropped(tmp_path):
    path = _write(tmp_path, "R1,2024-01-01,a,x,,martian,,maybe,alien,robot,,\n")
    series = load_case_reports(path)
    report = series[0]
    assert len(series) == 1
    assert report.sex == "unknown"
    assert report.outcome == "unknown"
    assert report.reporter_type == "unknown"
    assert report.serious is False
    assert report.age_group == "unknown"


def test_strict_mode_rejects_unknown_categoricals(tmp_path):
    path = _write(tmp_path, "R1,2024-01-01,a,x,,martian,,,,,,\n")
    with pytest.raises(IngestError):
        load_case_reports(path, strict=True)


def test_missing_required_column_raises(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("report_id,drug,reaction\nR1,a,x\n", encoding="utf-8")
    with pytest.raises(IngestError):
        load_case_reports(path)


def test_unparseable_date_raises(tmp_path):
    path = _write(tmp_path, "R1,not-a-date,a,x,,,,,,,,\n")
    with pytest.raises(IngestError):
        load_case_reports(path)


@pytest.mark.parametrize(
    "age,expected",
    [
        (0.5, "infant"),
        (6.0, "child"),
        (15.0, "adolescent"),
        (40.0, "adult"),
        (80.0, "elderly"),
        (float("nan"), "unknown"),
    ],
)
def test_age_grouping(age, expected):
    assert age_group(age) == expected


def test_normalise_term_collapses_whitespace_and_case():
    assert normalise_term("  Acute   LIVER  failure. ") == "acute liver failure"
    assert normalise_term("torsades_de_pointes") == "torsades de pointes"
    assert normalise_term("") == ""


def test_normalise_code_keeps_snake_case_identifiers():
    assert normalise_code("Country_A") == "country_a"
    assert normalise_code(" country a ") == "country_a"
    assert normalise_code("country-a") == "country_a"


def test_series_counts_and_pair_counts():
    reports = [
        CaseReport("R1", date(2024, 1, 1), "a", "x"),
        CaseReport("R2", date(2024, 1, 2), "a", "x"),
        CaseReport("R3", date(2024, 1, 3), "a", "y"),
        CaseReport("R4", date(2024, 1, 4), "b", "y"),
    ]
    series = CaseSeries(reports)
    assert len(series) == 4
    assert series.drugs == ["a", "b"]
    assert series.counts_by("drug") == {"a": 3, "b": 1}
    assert series.pair_counts()[("a", "x")] == 2
    assert len(series.filter(drug="a")) == 3


def test_round_trip_through_csv(tmp_path):
    reports = [
        CaseReport(
            "R1",
            date(2024, 5, 4),
            "simudipine",
            "seizure",
            age_years=72.0,
            sex="male",
            country="country_b",
            serious=True,
            outcome="not_recovered",
            reporter_type="pharmacist",
            daily_dose_mg=10.0,
            time_to_onset_days=4.0,
        )
    ]
    path = write_case_reports(CaseSeries(reports), tmp_path / "out.csv")
    reloaded = load_case_reports(path)
    assert len(reloaded) == 1
    original, copy = reports[0], reloaded[0]
    for field in (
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
    ):
        assert getattr(copy, field) == getattr(original, field)


def test_empty_series_has_no_date_range():
    with pytest.raises(IngestError):
        CaseSeries([]).date_range()
