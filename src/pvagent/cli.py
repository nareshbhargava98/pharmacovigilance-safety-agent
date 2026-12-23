"""Command-line interface for the pharmacovigilance signal-detection pipeline."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np

from . import __version__
from .disproportionality import SignalCriteria
from .ingest import load_case_reports
from .pipeline import PipelineConfig, PipelineResult, run_pipeline, write_outputs
from .simulate import SimulationConfig, write_dataset

DISCLAIMER = (
    "Research and educational use only. Synthetic data only. Not validated for "
    "clinical, pharmacovigilance-operational or regulatory use. "
    "Disproportionate reporting does not establish causality."
)


def _fmt(value: float, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "n/a"
    return f"{value:.{digits}f}"


def _rule(char: str = "-", width: int = 92) -> str:
    return char * width


def render_report(result: PipelineResult, *, top: int = 12) -> str:
    lines: list[str] = []
    series = result.series
    start, end = series.date_range()
    lines.append(_rule("="))
    lines.append("PHARMACOVIGILANCE SAFETY AGENT - SIGNAL DETECTION REPORT")
    lines.append(f"package version {__version__}")
    lines.append(DISCLAIMER)
    lines.append(_rule("="))

    lines.append("")
    lines.append("DATA SOURCE (synthetic)")
    lines.append(f"  source              : {series.source}")
    lines.append(f"  reports analysed    : {len(series)}")
    lines.append(f"  products            : {len(series.drugs)}")
    lines.append(f"  event terms         : {len(series.reactions)}")
    lines.append(f"  reporting period    : {start.isoformat()} to {end.isoformat()}")
    if result.dedup is not None:
        d = result.dedup
        lines.append(
            f"  deduplication       : {d.n_input} in, {len(d.deduplicated)} retained, "
            f"{d.n_removed} merged into {len(d.groups)} groups"
        )

    lines.append("")
    lines.append("DISPROPORTIONALITY ANALYSIS (top pairs by IC credible lower bound)")
    lines.append(
        f"{'product':<16}{'event term':<26}{'a':>5}{'exp':>8}{'PRR':>8}"
        f"{'chi2':>9}{'ROR':>8}{'ROR lo':>8}{'IC':>7}{'IC025':>8}{'signal':>8}"
    )
    lines.append(_rule())
    for item in result.results[:top]:
        t = item.table
        lines.append(
            f"{t.drug:<16}{t.reaction:<26}{t.a:>5}{_fmt(t.expected, 1):>8}"
            f"{_fmt(item.prr.prr):>8}{_fmt(item.prr.chi_square, 1):>9}"
            f"{_fmt(item.ror.ror):>8}{_fmt(item.ror.ci_low):>8}"
            f"{_fmt(item.ic.ic):>7}{_fmt(item.ic.ic_low):>8}"
            f"{('YES' if item.is_signal else 'no'):>8}"
        )
    lines.append("")
    lines.append(
        f"  pairs evaluated: {len(result.results)} | "
        f"pairs meeting the signal criteria: {len(result.signals)}"
    )
    for item in result.signals[:top]:
        lines.append(
            f"  - {item.table.drug} / {item.table.reaction}: "
            f"criteria met = {', '.join(item.criteria_met)}"
        )

    if result.profiles:
        lines.append("")
        lines.append("TEMPORAL MONITORING")
        lines.append(
            f"{'product':<16}{'event term':<26}{'cases':>7}{'tau':>8}{'trend_p':>10}"
            f"{'change@':>10}{'rate_ratio':>12}{'emerging':>10}"
        )
        lines.append(_rule())
        for profile in result.profiles:
            lines.append(
                f"{profile.drug:<16}{profile.reaction:<26}"
                f"{profile.cumulative_counts[-1]:>7}{_fmt(profile.trend.tau):>8}"
                f"{_fmt(profile.trend.p_value, 4):>10}"
                f"{str(profile.change_point.label or '-'):>10}"
                f"{_fmt(profile.change_point.rate_ratio):>12}"
                f"{('YES' if profile.emerging else 'no'):>10}"
            )
        for profile in result.profiles:
            if profile.notes:
                lines.append(f"  {profile.drug} / {profile.reaction}:")
                for note in profile.notes:
                    lines.append(f"      - {note}")

    lines.append("")
    lines.append("CASE TRIAGE")
    t = result.triage
    lines.append(
        f"  reports {t.n_reports} | serious {t.n_serious} | fatal {t.n_fatal} | "
        f"designated events {t.n_designated}"
    )
    for priority, count in t.priority_counts.items():
        lines.append(f"    {priority:<20}{count:>6}")

    if result.flagged:
        lines.append("")
        lines.append("CASE SERIES FLAGGED FOR REVIEW")
        lines.append(
            f"{'product':<16}{'event term':<26}{'cases':>7}{'serious':>9}"
            f"{'fatal':>7}{'onset_d':>9}  triggers"
        )
        lines.append(_rule())
        for flag in result.flagged[:top]:
            lines.append(
                f"{flag['drug']:<16}{flag['reaction']:<26}{flag['n_cases']:>7}"
                f"{flag['n_serious']:>9}{flag['n_fatal']:>7}"
                f"{_fmt(float(flag['median_time_to_onset_days']), 1):>9}  "
                f"{'; '.join(flag['triggers'])}"
            )

    lines.append("")
    lines.append("CAVEATS")
    for limitation in result.report.limitations:
        lines.append(f"  - {limitation}")
    lines.append(_rule("="))
    return "\n".join(lines)


def _cmd_simulate(args: argparse.Namespace) -> int:
    paths = write_dataset(
        args.out, SimulationConfig(seed=args.seed, n_reports=args.n_reports)
    )
    for key, path in paths.items():
        print(f"wrote {key}: {path}")
    return 0


def _cmd_analyse(args: argparse.Namespace) -> int:
    config = PipelineConfig(
        min_case_count=args.min_cases,
        window=args.window,
        deduplicate_cases=not args.no_dedup,
        max_monitored_pairs=args.monitor,
        criteria=SignalCriteria(
            min_cases=args.min_cases,
            min_prr=args.min_prr,
            min_chi_square=args.min_chi_square,
        ),
        sender_id=os.environ.get("PV_SENDER_ID", "unspecified-sender"),
    )
    result = run_pipeline(args.case_reports, config)
    print(render_report(result))
    if args.out:
        written = write_outputs(result, args.out)
        print()
        for key, path in written.items():
            print(f"wrote {key} report: {path}")
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    series = load_case_reports(args.case_reports)
    start, end = series.date_range()
    print(f"reports        : {len(series)}")
    print(f"period         : {start.isoformat()} to {end.isoformat()}")
    print(f"products       : {', '.join(series.drugs)}")
    print(f"event terms    : {len(series.reactions)}")
    print("\ntop event terms:")
    for term, count in list(series.counts_by("reaction").items())[:10]:
        print(f"  {term:<30}{count:>6}")
    print("\nreports per product:")
    for drug, count in series.counts_by("drug").items():
        print(f"  {drug:<30}{count:>6}")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    if not (data_dir / "case_reports.csv").exists():
        write_dataset(data_dir)
    ns = argparse.Namespace(
        case_reports=data_dir / "case_reports.csv",
        min_cases=3,
        min_prr=2.0,
        min_chi_square=4.0,
        window="quarter",
        no_dedup=False,
        monitor=8,
        out=args.out,
    )
    return _cmd_analyse(ns)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pv-agent",
        description="Post-market safety signal detection on synthetic case reports. "
        + DISCLAIMER,
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    sim = sub.add_parser("simulate", help="regenerate the synthetic dataset")
    sim.add_argument("--out", default=os.environ.get("PV_DATA_DIR", "data"))
    sim.add_argument("--seed", type=int, default=20260101)
    sim.add_argument("--n-reports", type=int, default=4000)
    sim.set_defaults(func=_cmd_simulate)

    ana = sub.add_parser("analyse", aliases=["analyze"], help="run the full pipeline")
    ana.add_argument("case_reports", help="case-report CSV")
    ana.add_argument(
        "--min-cases",
        type=int,
        default=int(os.environ.get("PV_MIN_CASE_COUNT", "3")),
    )
    ana.add_argument("--min-prr", type=float, default=2.0)
    ana.add_argument("--min-chi-square", type=float, default=4.0)
    ana.add_argument("--window", choices=["month", "quarter", "year"], default="quarter")
    ana.add_argument("--no-dedup", action="store_true")
    ana.add_argument("--monitor", type=int, default=8)
    ana.add_argument("--out", default=os.environ.get("PV_OUTPUT_DIR", "out"))
    ana.set_defaults(func=_cmd_analyse)

    ins = sub.add_parser("inspect", help="summarise a case-report file")
    ins.add_argument("case_reports")
    ins.set_defaults(func=_cmd_inspect)

    demo = sub.add_parser("demo", help="simulate if needed, then analyse")
    demo.add_argument("--data-dir", default=os.environ.get("PV_DATA_DIR", "data"))
    demo.add_argument("--out", default=os.environ.get("PV_OUTPUT_DIR", "out"))
    demo.set_defaults(func=_cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
