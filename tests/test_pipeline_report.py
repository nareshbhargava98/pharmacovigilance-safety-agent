import json
from xml.etree import ElementTree as ET

import pytest

from pvagent.cli import main, render_report
from pvagent.pipeline import PipelineConfig, run_pipeline, write_outputs
from pvagent.report import SCHEMA_ID, build_report
from pvagent.simulate import SimulationConfig, simulate_case_series, write_dataset


def test_simulation_is_deterministic_and_labelled_synthetic():
    a = simulate_case_series(SimulationConfig(seed=11, n_reports=200))
    b = simulate_case_series(SimulationConfig(seed=11, n_reports=200))
    c = simulate_case_series(SimulationConfig(seed=12, n_reports=200))
    assert [r.report_id for r in a] == [r.report_id for r in b]
    assert [r.reaction for r in a] == [r.reaction for r in b]
    assert [r.reaction for r in a] != [r.reaction for r in c]
    assert a.source == "synthetic"


def test_simulation_injects_the_intended_association():
    series = simulate_case_series(SimulationConfig(seed=5, n_reports=4000))
    pairs = series.pair_counts()
    injected = pairs[("simudipine", "acute liver failure")]
    comparator = pairs.get(("placebomab", "acute liver failure"), 0)
    assert injected > 3 * max(comparator, 1)


def test_dataset_notice_is_written(tmp_path):
    paths = write_dataset(tmp_path, SimulationConfig(seed=3, n_reports=100))
    text = paths["notice"].read_text(encoding="utf-8").lower()
    assert "synthetic" in text
    assert "no real case report" in text
    assert paths["case_reports"].exists()


def test_end_to_end_pipeline_recovers_the_injected_signals(tmp_path):
    paths = write_dataset(tmp_path, SimulationConfig(seed=20260101, n_reports=4000))
    result = run_pipeline(paths["case_reports"], PipelineConfig())

    assert result.dedup is not None
    assert result.dedup.n_removed > 0
    assert len(result.series) == len(result.dedup.deduplicated)

    signal_pairs = {(s.table.drug, s.table.reaction) for s in result.signals}
    assert ("simudipine", "acute liver failure") in signal_pairs
    assert ("fictamine", "agranulocytosis") in signal_pairs

    top = result.signals[0]
    assert top.table.drug == "simudipine"
    assert top.prr.prr > 2.0
    assert top.ror.ci_low > 1.0
    assert top.ic.ic_low > 0.0

    profile = next(
        p for p in result.profiles if (p.drug, p.reaction) == ("simudipine", "acute liver failure")
    )
    assert profile.emerging
    assert sum(profile.counts) == profile.cumulative_counts[-1]

    flagged = {(f["drug"], f["reaction"]) for f in result.flagged}
    assert ("simudipine", "acute liver failure") in flagged

    text = render_report(result)
    assert "DISPROPORTIONALITY ANALYSIS" in text
    assert "does not establish causality" in text


def test_report_json_and_xml_are_written_and_self_describing(tmp_path):
    paths = write_dataset(tmp_path, SimulationConfig(seed=7, n_reports=1200))
    result = run_pipeline(paths["case_reports"])
    written = write_outputs(result, tmp_path / "out")

    data = json.loads(written["json"].read_text(encoding="utf-8"))
    assert data["report_metadata"]["schema"] == SCHEMA_ID
    assert data["report_metadata"]["data_is_synthetic"] is True
    assert "causality" in data["report_metadata"]["disclaimer"]
    assert data["data_source"]["synthetic"] is True
    assert data["signal_assessments"]
    assert "limitations" in data and len(data["limitations"]) >= 5
    first = data["signal_assessments"][0]
    assert set(first["case_counts"]) == {
        "cases_with_product_and_event",
        "cases_with_product_other_events",
        "cases_with_event_other_products",
        "cases_with_neither",
        "expected_under_independence",
    }
    assert set(first["measures"]) == {
        "proportional_reporting_ratio",
        "reporting_odds_ratio",
        "information_component",
    }

    root = ET.parse(written["xml"]).getroot()
    assert root.tag == "safety_report"
    assert root.get("schema") == SCHEMA_ID
    assert root.get("illustrative") == "true"
    assert root.find("report_metadata/sender_id") is not None
    assert root.findall("signal_assessments/item")


def test_report_interpretation_never_claims_causality(tmp_path):
    paths = write_dataset(tmp_path, SimulationConfig(seed=9, n_reports=1500))
    result = run_pipeline(paths["case_reports"])
    report = build_report(result.series, result.results, triage=result.triage)
    texts = [a["interpretation"] for a in report.signal_assessments]
    assert texts
    for text in texts:
        assert "cause" not in text.lower() or "not evidence of causation" in text.lower()
    signal_texts = [
        a["interpretation"]
        for a in report.signal_assessments
        if a["disproportionate_reporting"]
    ]
    assert all("hypothesis for review" in t for t in signal_texts)


def test_pipeline_can_skip_deduplication(tmp_path):
    paths = write_dataset(tmp_path, SimulationConfig(seed=4, n_reports=600))
    with_dedup = run_pipeline(paths["case_reports"], PipelineConfig())
    without = run_pipeline(
        paths["case_reports"], PipelineConfig(deduplicate_cases=False)
    )
    assert without.dedup is None
    assert len(without.series) > len(with_dedup.series)


def test_cli_demo_and_inspect(tmp_path, capsys):
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "out"
    assert main(["simulate", "--out", str(data_dir), "--n-reports", "1500"]) == 0
    capsys.readouterr()

    assert main(["demo", "--data-dir", str(data_dir), "--out", str(out_dir)]) == 0
    captured = capsys.readouterr().out
    assert "SIGNAL DETECTION REPORT" in captured
    assert "CASE TRIAGE" in captured
    assert (out_dir / "safety_report.json").exists()
    assert (out_dir / "safety_report.xml").exists()

    assert main(["inspect", str(data_dir / "case_reports.csv")]) == 0
    assert "top event terms" in capsys.readouterr().out
