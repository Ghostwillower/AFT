"""Command-line entry point.

Usage:
  python -m scanner                 # run the daemon (poll forever)
  python -m scanner --once          # poll a single time and exit
  python -m scanner --once --dry-run  # poll once, print would-be alerts, no state/notify
  python -m scanner --test-notify   # fire a sample desktop notification and exit
"""

from __future__ import annotations

import argparse
import logging
import sys

from .config import Config
from .daemon import Daemon
from .notify import Notifier


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="scanner",
        description="Watch CISA KEV and NVD for new exploited / High-Critical "
                    "vulnerabilities and raise desktop notifications.",
    )
    p.add_argument("--once", action="store_true",
                   help="Poll every source a single time, then exit.")
    p.add_argument("--dry-run", action="store_true",
                   help="Print what would be alerted on without notifying or "
                        "writing state. Implies a single poll.")
    p.add_argument("--test-notify", action="store_true",
                   help="Send a test desktop notification and exit.")
    p.add_argument("--config", metavar="PATH",
                   help="Path to a config.json (overrides ./config.json).")
    p.add_argument("-v", "--verbose", action="store_true",
                   help="Enable debug logging.")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    _setup_logging(args.verbose)

    if args.test_notify:
        Notifier().test()
        return 0

    try:
        cfg = Config.load(args.config)
    except (OSError, ValueError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    try:
        daemon = Daemon(cfg)
    except ValueError as exc:  # e.g. unknown source name
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        findings = daemon.poll_once(dry_run=True)
        if findings:
            print(f"\n{len(findings)} finding(s) would trigger an alert:")
            for f in findings:
                print(f"  - [{f.source}] {f.summary_line()}  {f.url}")
        else:
            print("\nNo new findings (or baseline was just established this run).")
        return 0

    if args.once:
        daemon.poll_once()
        return 0

    try:
        daemon.run()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
