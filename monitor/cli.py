"""CLI entry point: `watch` runs a monitoring loop, `check` runs one cycle."""

import argparse
import json
import sys
import time
from datetime import datetime, timezone

from .alerts import AlertManager, evaluate
from .checker import build_partners, probe


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


def _log(msg: str) -> None:
    print(f"{_now()} {msg}", flush=True)


def run_cycle(partners, thresholds, alert_manager, cycle):
    rows = []
    for partner in partners:
        sample = probe(partner)
        partner.record(sample)
        evaluation = evaluate(partner, thresholds)
        alert = alert_manager.process(partner.partner_id, partner.partner_id, evaluation)
        if alert:
            _log(f"🔔 {alert}")
        p95 = partner.p95_latency_ms()
        rows.append(
            (
                partner.partner_id,
                evaluation.severity,
                f"{sample.latency_ms:.0f}ms" if sample.ok else f"FAIL ({sample.detail})",
                f"{p95:.0f}ms" if p95 is not None else "-",
                f"{partner.error_rate:.0%}",
                str(partner.consecutive_failures),
            )
        )
    return rows


def print_status(rows, cycle):
    header = ("partner", "state", "last probe", "p95", "err rate", "consec fails")
    widths = [max(len(r[i]) for r in [header] + rows) for i in range(len(header))]
    _log(f"--- cycle {cycle} ---")
    for row in [header] + rows:
        print("  " + "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="monitor", description="Partner latency & health monitor")
    parser.add_argument("mode", choices=["watch", "check", "serve"], help="watch: continuous loop; check: single cycle (cron mode); serve: watch + live web dashboard")
    parser.add_argument("--config", default="config/partners.json")
    parser.add_argument("--cycles", type=int, default=0, help="watch mode: stop after N cycles (0 = run forever)")
    parser.add_argument("--interval", type=float, default=None, help="override interval_seconds from config")
    parser.add_argument("--quiet", action="store_true", help="suppress the per-cycle status table, print alerts only")
    parser.add_argument("--port", type=int, default=8000, help="serve mode: dashboard port")
    args = parser.parse_args(argv)

    with open(args.config) as f:
        config = json.load(f)

    thresholds = config["thresholds"]
    interval = args.interval if args.interval is not None else config.get("interval_seconds", 30)
    partners = build_partners(config)
    alert_manager = AlertManager(reminder_every_cycles=config.get("reminder_every_cycles", 5))

    if args.mode == "serve":
        from .web import serve

        serve(config, interval, args.port, log=_log)
        return 0

    if args.mode == "check":
        # Single evaluation cycle for cron. Note: the rolling window and alert
        # state are in-memory only, so each invocation starts fresh — see the
        # README roadmap for persisted state.
        rows = run_cycle(partners, thresholds, alert_manager, cycle=1)
        if not args.quiet:
            print_status(rows, cycle=1)
        worst = max((r[1] for r in rows), key=lambda s: {"OK": 0, "WARN": 1, "CRITICAL": 2}[s])
        return 0 if worst == "OK" else (1 if worst == "WARN" else 2)

    cycle = 0
    try:
        while True:
            cycle += 1
            rows = run_cycle(partners, thresholds, alert_manager, cycle)
            if not args.quiet:
                print_status(rows, cycle)
            if args.cycles and cycle >= args.cycles:
                break
            time.sleep(interval)
    except KeyboardInterrupt:
        _log("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
