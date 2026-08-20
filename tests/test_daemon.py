import os
import tempfile
import unittest

from scanner.config import Config
from scanner.daemon import Daemon
from scanner.models import Finding
from scanner.sources import base as base_mod


class FakeSource(base_mod.Source):
    key = "fake"

    def __init__(self):
        self.batch = []

    def fetch(self, since=None):
        return list(self.batch)


class RecordingNotifier:
    def __init__(self):
        self.sent = []

    def notify_findings(self, findings):
        self.sent.extend(findings)


def make_finding(cid):
    return Finding(id=cid, source="fake", cve_id=cid, title=f"title {cid}",
                   severity="CRITICAL 9.9", url=f"http://x/{cid}")


class DaemonBaselineTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        cfg = Config()
        cfg.sources = []  # we inject the source manually to avoid network
        cfg.state_file = os.path.join(self.dir, "state.json")
        self.daemon = Daemon(cfg)
        self.source = FakeSource()
        self.daemon.sources = {"fake": self.source}
        self.daemon._fail_counts = {"fake": 0}
        self.daemon._next_allowed = {"fake": 0.0}
        self.notifier = RecordingNotifier()
        self.daemon.notifier = self.notifier

    def test_first_run_seeds_without_notifying(self):
        self.source.batch = [make_finding("CVE-1"), make_finding("CVE-2")]
        new = self.daemon.poll_once()
        self.assertEqual(new, [])                 # nothing alerted on first run
        self.assertEqual(self.notifier.sent, [])
        self.assertTrue(self.daemon.state.is_seeded("fake"))

    def test_second_run_alerts_only_on_new(self):
        # First poll seeds CVE-1, CVE-2.
        self.source.batch = [make_finding("CVE-1"), make_finding("CVE-2")]
        self.daemon.poll_once()
        # Second poll adds CVE-3.
        self.source.batch = [make_finding("CVE-1"), make_finding("CVE-2"), make_finding("CVE-3")]
        new = self.daemon.poll_once()
        self.assertEqual([f.cve_id for f in new], ["CVE-3"])
        self.assertEqual([f.cve_id for f in self.notifier.sent], ["CVE-3"])

    def test_dry_run_does_not_persist_or_notify(self):
        self.source.batch = [make_finding("CVE-1")]
        # Seed first so dry-run reflects "new" logic, not baseline.
        self.daemon.poll_once()
        self.source.batch = [make_finding("CVE-1"), make_finding("CVE-9")]
        new = self.daemon.poll_once(dry_run=True)
        self.assertEqual([f.cve_id for f in new], ["CVE-9"])
        self.assertEqual(self.notifier.sent, [])          # not notified
        self.assertTrue(self.daemon.state.is_new("fake", "CVE-9"))  # not persisted

    def test_keyword_filter(self):
        self.daemon.cfg.keywords = ["gatewayos"]
        self.source.batch = [make_finding("CVE-1")]
        self.daemon.poll_once()  # seed
        # New finding whose text does not match the keyword -> no alert.
        self.source.batch = [make_finding("CVE-1"), make_finding("CVE-2")]
        new = self.daemon.poll_once()
        self.assertEqual(new, [])
        self.assertEqual(self.notifier.sent, [])

    def test_source_error_does_not_crash_poll(self):
        from scanner.sources.base import SourceError

        def boom(since=None):
            raise SourceError("network down")

        self.source.fetch = boom
        new = self.daemon.poll_once()  # must not raise
        self.assertEqual(new, [])
        self.assertEqual(self.daemon._fail_counts["fake"], 1)


if __name__ == "__main__":
    unittest.main()
