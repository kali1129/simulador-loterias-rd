#!/usr/bin/env python3
"""CLI entry point for Super Kino TV simulator."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from superkino_simulator.config import apply_runtime_overrides

apply_runtime_overrides()


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def cmd_single(_: argparse.Namespace) -> int:
    from superkino_simulator.simulation.runner import SimulationRunner

    result = SimulationRunner().run_single()
    print(f"Draw ID: {result.draw_id}")
    print(f"Numbers: {result.numbers}")
    print(
        f"Duration: {result.duration_s:.1f}s | Ticks: {result.physics_ticks} | "
        f"Backend: {result.backend_name}"
    )
    print(f"Entropy seed: {result.entropy_seed_hex[:32]}...")
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    from superkino_simulator.persistence.repository import DrawRepository
    from superkino_simulator.simulation.runner import SimulationRunner

    runner = SimulationRunner()
    chunk = int(os.environ.get("SUPERKINO_BATCH_CHUNK", "500"))
    repo = None
    if args.save:
        repo = DrawRepository()
        try:
            repo.ensure_schema()
        except Exception as exc:
            logging.error("Database schema failed: %s", exc)
            return 1

    total = 0
    remaining = args.count
    while remaining > 0:
        n = min(chunk, remaining)
        batch = runner.run_batch(n)
        total += len(batch)
        remaining -= n
        if args.save and repo is not None:
            try:
                repo.save_batch(batch)
                logging.info("Persisted %d / %d draws", total, args.count)
            except Exception as exc:
                logging.error("Database save failed: %s", exc)
                return 1
        if total % 100 == 0 or remaining == 0:
            logging.info("Batch progress: %d / %d draws", total, args.count)

    if args.save and repo is not None:
        try:
            repo.refresh_frequency_view()
            print(f"Saved {total} draws to PostgreSQL")
        except Exception as exc:
            logging.error("Materialized view refresh failed: %s", exc)
            return 1
    else:
        print(f"Completed {total} draws (not persisted; use --save)")
    return 0


def cmd_sync_real(args: argparse.Namespace) -> int:
    from datetime import date, timedelta

    from superkino_simulator import config
    from superkino_simulator.etl.scraper_loterias_rd import (
        inception_date,
        sync_date_range,
        sync_full_history,
    )
    from superkino_simulator.persistence.historical_repository import HistoricalRepository

    end = date.today()
    if args.end_date:
        end = date.fromisoformat(args.end_date)
    if args.full:
        start = inception_date()
    else:
        start = end - timedelta(days=args.days)
    if args.start_date:
        start = date.fromisoformat(args.start_date)

    repo = HistoricalRepository()
    try:
        repo.ensure_schema()
    except Exception as exc:
        logging.error("Schema failed: %s", exc)
        return 1

    iterator = sync_full_history(end=end) if args.full and not args.start_date else sync_date_range(start, end)
    saved = 0
    for draw in iterator:
        repo.upsert(draw)
        saved += 1
        if saved <= 20 or saved % 500 == 0:
            logging.info(
                "Saved %s sesión %s: %s",
                draw.emission_date,
                draw.session_ordinal,
                draw.numbers,
            )

    try:
        repo.refresh_frequency_view()
    except Exception as exc:
        logging.warning("MV refresh: %s", exc)

    earliest = repo.earliest_date()
    latest = repo.latest_date()
    print(
        f"Synced {saved} upserts ({start} .. {end}), "
        f"total in DB: {repo.count()}, range: {earliest} .. {latest} "
        f"(inception config: {config.SCRAPER_INCEPTION_DATE})"
    )
    return 0


def cmd_compare_history(_: argparse.Namespace) -> int:
    from superkino_simulator.analysis.history_compare import compare_histories

    cmp = compare_histories()
    print(f"Real draws: {cmp.real_draw_count} | Simulator draws: {cmp.simulator_draw_count}")
    if cmp.chi2_p_value is not None:
        print(
            f"Chi²(sim vs real expected): p={cmp.chi2_p_value:.4f} "
            f"{'PASS' if cmp.chi2_passed else 'FAIL'}"
        )
    print(f"Mean |Δfreq|: {cmp.mean_abs_freq_delta:.6f}")
    top = sorted(cmp.numbers, key=lambda x: abs(x["delta_pct"]), reverse=True)[:10]
    print("Top |delta_pct|:")
    for row in top:
        print(
            f"  {row['numero']:2d}: real {row['real_pct']:.3f}% "
            f"sim {row['simulator_pct']:.3f}% Δ {row['delta_pct']:+.3f}%"
        )
    structural = cmp.sim_vs_historico_real.get("structural", {})
    delta = structural.get("delta", {})
    if delta:
        print("Structural deltas (sim - real):")
        print(
            f"  overlap_mean: {delta.get('overlap_mean', 0.0):+.3f} | "
            f"max_gap_mean: {delta.get('max_gap_mean', 0.0):+.3f} | "
            f"odd_ratio: {delta.get('odd_ratio', 0.0):+.4f}"
        )
    return 0


def cmd_sync_pdf(args: argparse.Namespace) -> int:
    from superkino_simulator.etl.pdf_historical_ingest import (
        extract_vectors,
        read_document_text,
        vectors_to_draws,
    )
    from superkino_simulator.persistence.historical_repository import HistoricalRepository

    repo = HistoricalRepository()
    try:
        repo.ensure_schema()
        text = read_document_text(args.path)
        vectors = extract_vectors(text)
        draws = vectors_to_draws(vectors, source_name=f"pdf:{args.path}")
        saved = repo.upsert_batch(draws)
        repo.refresh_frequency_view()
    except Exception as exc:
        logging.error("PDF sync failed: %s", exc)
        return 1
    print(f"PDF vectors parsed: {len(vectors)} | upserts: {saved}")
    return 0


def cmd_calibrate(args: argparse.Namespace) -> int:
    from superkino_simulator.analysis.calibration import (
        calibration_to_json,
        evaluate_results,
    )
    from superkino_simulator.simulation.runner import SimulationRunner

    runner = SimulationRunner()
    results = runner.run_batch(args.count)
    run = evaluate_results(results, fast_test=os.environ.get("SUPERKINO_FAST_TEST") == "1")
    payload = calibration_to_json(run)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(payload + "\n")
    print(payload)
    return 0 if run.validation_passed else 2


def cmd_strategy_simulate(args: argparse.Namespace) -> int:
    import json

    from superkino_simulator.analysis.strategy_bankroll import (
        BankrollSimConfig,
        bankroll_to_dict,
        run_bankroll_simulation,
    )

    strategy_ids = [s.strip() for s in args.strategies.split(",") if s.strip()]
    try:
        result = run_bankroll_simulation(
            BankrollSimConfig(
                initial_credits_rd=args.credits,
                strategy_ids=strategy_ids,
                share_bankroll=args.share_bankroll,
                window=args.window,
                min_train=args.min_train,
            )
        )
    except ValueError as exc:
        print(exc)
        return 1
    rendered = json.dumps(bankroll_to_dict(result), indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(rendered + "\n")
    print(rendered)
    return 0


def cmd_strategy_backtest(args: argparse.Namespace) -> int:
    import json

    from superkino_simulator.analysis.strategy_backtest import (
        backtest_to_dict,
        run_backtest,
    )

    try:
        result = run_backtest(
            args.strategy,
            window=args.window,
            min_train=args.min_train,
        )
    except ValueError as exc:
        print(exc)
        return 1
    rendered = json.dumps(backtest_to_dict(result), indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(rendered + "\n")
    print(rendered)
    return 0


def cmd_analyze_patterns(args: argparse.Namespace) -> int:
    from superkino_simulator.analysis.longitudinal import (
        analyze_longitudinal,
        longitudinal_to_json,
    )

    payload = analyze_longitudinal(window=args.window, step=args.step)
    rendered = longitudinal_to_json(payload)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(rendered + "\n")
    print(rendered)
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    from superkino_simulator.persistence.repository import DrawRepository
    from superkino_simulator.validation.statistical_tests import StatisticalValidator

    repo = DrawRepository()
    try:
        repo.ensure_schema()
        results = repo.fetch_for_validation(args.min_draws)
    except Exception as exc:
        logging.error("Could not load draws: %s", exc)
        return 1

    if len(results) < args.min_draws:
        print(f"Only {len(results)} draws available; need {args.min_draws}")
        return 1

    report = StatisticalValidator().run_all(results)
    print("Validation:", "PASSED" if report.passed else "FAILED")
    for name, detail in report.details.items():
        print(f"  {name}: {detail}")
    return 0 if report.passed else 2


def main(argv: list[str] | None = None) -> int:
    from superkino_simulator import config

    parser = argparse.ArgumentParser(description="Super Kino TV physics simulator")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_single = sub.add_parser("single", help="Run one physics draw")
    p_single.set_defaults(func=cmd_single)

    p_batch = sub.add_parser("batch", help="Run N draws")
    p_batch.add_argument("--count", type=int, required=True)
    p_batch.add_argument("--save", action="store_true", help="Persist to PostgreSQL")
    p_batch.set_defaults(func=cmd_batch)

    p_val = sub.add_parser("validate", help="Statistical validation from DB")
    p_val.add_argument("--min-draws", type=int, default=10_000)
    p_val.set_defaults(func=cmd_validate)

    p_sync = sub.add_parser("sync-real", help="Scrape real Super Kino history into DB")
    p_sync.add_argument("--days", type=int, default=60, help="Days back from end date")
    p_sync.add_argument(
        "--full",
        action="store_true",
        help=f"Full archive from {config.SCRAPER_INCEPTION_DATE} to end date",
    )
    p_sync.add_argument("--start-date", type=str, default=None, help="YYYY-MM-DD")
    p_sync.add_argument("--end-date", type=str, default=None, help="YYYY-MM-DD")
    p_sync.set_defaults(func=cmd_sync_real)

    p_cmp = sub.add_parser(
        "compare-history", help="Compare real vs simulator frequency distributions"
    )
    p_cmp.set_defaults(func=cmd_compare_history)

    p_sync_pdf = sub.add_parser(
        "sync-pdf", help="Ingest curated historical vectors from PDF/TXT"
    )
    p_sync_pdf.add_argument("path", type=str, help="Path to PDF or text file")
    p_sync_pdf.set_defaults(func=cmd_sync_pdf)

    p_cal = sub.add_parser(
        "calibrate", help="Run calibration batch and emit reproducible metrics report"
    )
    p_cal.add_argument("--count", type=int, default=1000, help="Number of draws to run")
    p_cal.add_argument("--out", type=str, default="", help="Optional output JSON path")
    p_cal.set_defaults(func=cmd_calibrate)

    p_pat = sub.add_parser(
        "analyze-patterns",
        help="Longitudinal rolling-window analysis for simulator vs historical draws",
    )
    p_pat.add_argument("--window", type=int, default=300, help="Window size in draws")
    p_pat.add_argument("--step", type=int, default=100, help="Window step")
    p_pat.add_argument("--out", type=str, default="", help="Optional output JSON path")
    p_pat.set_defaults(func=cmd_analyze_patterns)

    p_bt = sub.add_parser(
        "strategy-backtest",
        help="Walk-forward strategy test on LEIDSA historical draws only",
    )
    p_bt.add_argument(
        "--strategy",
        type=str,
        default="hot_frequency",
        help="Strategy id (see /api/strategy/catalog)",
    )
    p_bt.add_argument("--window", type=int, default=200)
    p_bt.add_argument("--min-train", type=int, default=50)
    p_bt.add_argument("--out", type=str, default="", help="Optional output JSON path")
    p_bt.set_defaults(func=cmd_strategy_backtest)

    p_sim = sub.add_parser(
        "strategy-simulate",
        help="Bankroll walk-forward simulation on LEIDSA history",
    )
    p_sim.add_argument("--credits", type=float, default=10_000.0)
    p_sim.add_argument(
        "--strategies",
        type=str,
        default="hot_frequency",
        help="Comma-separated strategy ids",
    )
    p_sim.add_argument(
        "--share-bankroll",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    p_sim.add_argument("--window", type=int, default=200)
    p_sim.add_argument("--min-train", type=int, default=50)
    p_sim.add_argument("--out", type=str, default="")
    p_sim.set_defaults(func=cmd_strategy_simulate)

    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
