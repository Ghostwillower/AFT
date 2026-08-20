import json
import os
import unittest

from scanner.sources import cisa_kev

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def load_fixture(name):
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as fh:
        return json.load(fh)


class CisaKevParseTest(unittest.TestCase):
    def setUp(self):
        # Patch the network call to return our saved fixture.
        self._orig = cisa_kev.http_get_json
        cisa_kev.http_get_json = lambda *a, **k: load_fixture("kev_sample.json")

    def tearDown(self):
        cisa_kev.http_get_json = self._orig

    def test_parses_all_entries(self):
        findings = cisa_kev.CisaKevSource().fetch()
        self.assertEqual(len(findings), 2)
        ids = {f.cve_id for f in findings}
        self.assertEqual(ids, {"CVE-2026-1111", "CVE-2026-2222"})

    def test_finding_shape(self):
        findings = {f.cve_id: f for f in cisa_kev.CisaKevSource().fetch()}
        f = findings["CVE-2026-1111"]
        self.assertEqual(f.source, "cisa_kev")
        self.assertIn("Acme", f.title)
        self.assertIn("GatewayOS", f.title)
        self.assertIn("actively exploited", f.severity)
        self.assertTrue(f.url.endswith("CVE-2026-1111"))
        self.assertEqual(f.extra.get("ransomware"), "Known")

    def test_missing_vulnerabilities_raises(self):
        cisa_kev.http_get_json = lambda *a, **k: {"title": "no array here"}
        with self.assertRaises(cisa_kev.SourceError):
            cisa_kev.CisaKevSource().fetch()


if __name__ == "__main__":
    unittest.main()
