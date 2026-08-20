"""The poll loop: fetch every source, alert on genuinely new findings, repeat.

Design points:
  * First poll of a source establishes a *baseline* — its current contents are
    recorded as seen without notifying, so we never alert on the historical
    back-catalog. Only items appearing after the baseline trigger alerts.
  * A source failing one cycle never crashes the daemon or affects other
    sources; consecutive failures back off exponentially.
  * SIGINT/SIGTERM shut the loop down cleanly after the current cycle.
"""

from __future__ import annotations

import logging
import signal
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional

from .config import Config
from .models import Finding
from .notify import Notifier
from .sources import Source, SourceError, build_sources
from .state import State

log = logging.getLogger("scanner.daemon")

# Per-source consecutive-failure backoff, capped.
BACKOFF_BASE = 2
BACKOFF_MAX = 3600


class Daemon:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.state = State(cfg.state_file)
        self.notifier = Notifier(max_notifications=cfg.max_notifications)
        self.sources: Dict[str, Source] = build_sources(cfg)
        self._stop = threading.Event()
        self._fail_counts: Dict[str, int] = {s: 0 for s in self.sources}
        self._next_allowed: Dict[str, float] = {s: 0.0 for s in self.sources}

    # -- lifecycle ----------------------------------------------------------

    def run(self) -> None:
        """Run forever, polling every ``cfg.interval`` seconds."""
        self._install_signal_handlers()
        log.info(
            "Starting daemon: sources=%s interval=%ss min_cvss=%s state=%s",
            ",".join(self.sources), self.cfg.interval, self.cfg.min_cvss,
            self.cfg.state_file,
        )
        while not self._stop.is_set():
            self.poll_once()
            # Interruptible sleep: wakes immediately on shutdown signal.
            self._stop.wait(self.cfg.interval)
        log.info("Daemon stopped.")

    def _install_signal_handlers(self) -> None:
        def handler(signum, _frame):
            log.info("Received signal %s, shutting down after this cycle.", signum)
            self._stop.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                # Not in the main thread (e.g. under a test runner); skip.
                pass

    # -- polling ------------------------------------------------------------

    def poll_once(self, dry_run: bool = False) -> List[Finding]:
        """Poll every source once. Returns the new findings across all sources."""
        import time

        all_new: List[Finding] = []
        for key, source in self.sources.items():
            now = time.monotonic()
            if now < self._next_allowed.get(key, 0.0):
                continue  # still backing off from a recent failure
            try:
                new = self._poll_source(key, source, dry_run=dry_run)
                all_new.extend(new)
                self._fail_counts[key] = 0
            except SourceError as exc:
                self._handle_failure(key, str(exc))
            except Exception as exc:  # defensive: unexpected parse/logic errors
                self._handle_failure(key, f"unexpected error: {exc}")
        return all_new

    def _poll_source(self, key: str, source: Source, dry_run: bool) -> List[Finding]:
        since = self._since_for(key)
        findings = source.fetch(since=since)

        seeded = self.state.is_seeded(key)
        new_findings = [
            f for f in findings
            if self.state.is_new(key, f.id) and self.cfg.matches_keywords(
                f"{f.cve_id} {f.title} {f.description}"
            )
        ]

        now_iso = datetime.now(timezone.utc).isoformat()

        if not seeded:
            # Baseline run: remember everything, alert on nothing.
            log.info(
                "[%s] baseline established: %d items recorded, no alerts on first run.",
                key, len(findings),
            )
            if not dry_run:
                self.state.record(key, (f.id for f in findings), now_iso)
                self.state.save()
            return []

        if new_findings:
            log.info("[%s] %d new finding(s).", key, len(new_findings))
            for f in new_findings:
                log.info("[%s] NEW %s", key, f.summary_line())
        else:
            log.info("[%s] no new findings (%d in feed).", key, len(findings))

        if dry_run:
            return new_findings

        if new_findings:
            self.notifier.notify_findings(new_findings)
        # Record all currently-seen ids (not just new) so the seen set tracks
        # the live feed, and stamp the poll time for the next NVD window.
        self.state.record(key, (f.id for f in findings), now_iso)
        self.state.save()
        return new_findings

    def _since_for(self, key: str) -> Optional[datetime]:
        """Compute the NVD lookback window start from the last poll time."""
        last = self.state.last_poll(key)
        if not last:
            return None  # source decides its own default (lookback_days)
        try:
            dt = datetime.fromisoformat(last)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            return None

    def _handle_failure(self, key: str, message: str) -> None:
        import time

        self._fail_counts[key] += 1
        n = self._fail_counts[key]
        delay = min(BACKOFF_BASE ** n, BACKOFF_MAX)
        self._next_allowed[key] = time.monotonic() + delay
        log.warning("[%s] poll failed (attempt %d): %s — backing off %ds.",
                    key, n, message, delay)
