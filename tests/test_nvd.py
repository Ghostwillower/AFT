import json
import os
import unittest

from scanner.sources import nvd

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def load_fixture(name):
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as fh:
        return json.load(fh)


class NvdParseTest(unittest.TestCase):
    def setUp(self):
        self._orig = nvd.http_get_json
        # Return the fixture on the first call; an empty page thereafter so
        # pagination terminates. Severity is queried once (min_cvss default
        # 7.0 -> CRITICAL + HIGH), so return the same fixture for each.
        nvd.http_get_json = lambda *a, **k: load_fixture("nvd_sample.json")

    def tearDown(self):
        nvd.http_get_json = self._orig

    def test_filters_below_floor(self):
        # Default floor 7.0 keeps the 9.8 and 7.5, drops the 5.3.
        findings = {f.cve_id: f for f in nvd.NvdSource(min_cvss=7.0).fetch()}
        self.assertIn("CVE-2026-3001", findings)
        self.assertIn("CVE-2026-3002", findings)
        self.assertNotIn("CVE-2026-3003", findings)

    def test_higher_floor_drops_high(self):
        findings = {f.cve_id: f for f in nvd.NvdSource(min_cvss=9.0).fetch()}
        self.assertIn("CVE-2026-3001", findings)   # 9.8 kept
        self.assertNotIn("CVE-2026-3002", findings)  # 7.5 dropped

    def test_severity_label_and_score(self):
        findings = {f.cve_id: f for f in nvd.NvdSource(min_cvss=7.0).fetch()}
        self.assertEqual(findings["CVE-2026-3001"].severity, "CRITICAL 9.8")
        self.assertEqual(findings["CVE-2026-3001"].extra["score"], 9.8)

    def test_english_description_preferred(self):
        findings = {f.cve_id: f for f in nvd.NvdSource(min_cvss=7.0).fetch()}
        self.assertIn("remote code execution", findings["CVE-2026-3001"].description)

    def test_severities_selection(self):
        self.assertEqual(nvd.NvdSource(min_cvss=7.0)._severities(), ["CRITICAL", "HIGH"])
        self.assertEqual(nvd.NvdSource(min_cvss=9.0)._severities(), ["CRITICAL"])


if __name__ == "__main__":
    unittest.main()
