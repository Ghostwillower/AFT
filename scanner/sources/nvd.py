"""NVD 2.0 CVE source, filtered to High/Critical severity.

Queries the NVD 2.0 REST API for CVEs published within a time window and keeps
those whose CVSS base score meets the configured floor. The severity query
parameter accepts only one value per request, so we issue one request per
severity band we care about (CRITICAL always; HIGH unless the floor is >= 9.0).
"""

from __future__ import annotations

import logging
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from ..models import Finding
from .base import Source, SourceError, http_get_json

log = logging.getLogger("scanner.nvd")

NVD_API = "https://services.nvd.nist.gov/rest/json/cves/2.0"
NVD_CVE_URL = "https://nvd.nist.gov/vuln/detail/{cve}"
RESULTS_PER_PAGE = 2000  # NVD maximum
# NVD dislikes windows > 120 days; we never approach that, but clamp anyway.
MAX_WINDOW_DAYS = 120


def _fmt(dt: datetime) -> str:
    """Format a datetime the way the NVD 2.0 API expects (UTC, millis, no tz)."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000")


def _extract_cvss(metrics: dict):
    """Return (score, severity_label) preferring CVSS v3.1 > v3.0 > v2."""
    for key in ("cvssMetricV31", "cvssMetricV30"):
        entries = metrics.get(key)
        if entries:
            data = entries[0].get("cvssData", {})
            score = data.get("baseScore")
            sev = data.get("baseSeverity")
            if score is not None:
                return float(score), str(sev or "").upper()
    entries = metrics.get("cvssMetricV2")
    if entries:
        data = entries[0].get("cvssData", {})
        score = data.get("baseScore")
        if score is not None:
            sev = entries[0].get("baseSeverity") or ""
            return float(score), str(sev).upper()
    return None, ""


class NvdSource(Source):
    key = "nvd"

    def __init__(self, min_cvss: float = 7.0, api_key: Optional[str] = None,
                 timeout: int = 30, lookback_days: int = 7):
        self.min_cvss = min_cvss
        self.api_key = api_key
        self.timeout = timeout
        self.lookback_days = lookback_days

    def _severities(self) -> List[str]:
        sevs = ["CRITICAL"]
        if self.min_cvss < 9.0:
            sevs.append("HIGH")
        return sevs

    def _headers(self) -> Optional[dict]:
        return {"apiKey": self.api_key} if self.api_key else None

    def fetch(self, since: Optional[datetime] = None) -> List[Finding]:
        now = datetime.now(timezone.utc)
        if since is None:
            since = now - timedelta(days=self.lookback_days)
        # Clamp the window and add a small overlap so nothing slips between polls.
        earliest = now - timedelta(days=MAX_WINDOW_DAYS)
        if since < earliest:
            since = earliest
        since = since - timedelta(minutes=5)

        findings: dict = {}  # cve_id -> Finding (dedupe across severity requests)
        for severity in self._severities():
            for f in self._fetch_severity(severity, since, now):
                findings[f.cve_id] = f
        return list(findings.values())

    def _fetch_severity(self, severity: str, since: datetime, now: datetime) -> List[Finding]:
        collected: List[Finding] = []
        start_index = 0
        page = 0
        while True:
            params = {
                "pubStartDate": _fmt(since),
                "pubEndDate": _fmt(now),
                "cvssV3Severity": severity,
                "resultsPerPage": RESULTS_PER_PAGE,
                "startIndex": start_index,
            }
            url = f"{NVD_API}?{urllib.parse.urlencode(params)}"
            data = http_get_json(url, timeout=self.timeout, headers=self._headers())

            vulns = data.get("vulnerabilities")
            if not isinstance(vulns, list):
                raise SourceError("NVD response missing 'vulnerabilities' array")
            for item in vulns:
                finding = self._to_finding(item.get("cve", {}))
                if finding is not None:
                    collected.append(finding)

            total = int(data.get("totalResults", 0))
            start_index += int(data.get("resultsPerPage", 0) or 0)
            page += 1
            if start_index >= total or not vulns:
                break
            # Courtesy pause between pages to stay well inside the rate window.
            time.sleep(6 if not self.api_key else 1)
        return collected

    def _to_finding(self, cve: dict) -> Optional[Finding]:
        cve_id = str(cve.get("id", "")).strip()
        if not cve_id:
            return None
        score, sev_label = _extract_cvss(cve.get("metrics", {}))
        if score is None or score < self.min_cvss:
            return None
        descriptions = cve.get("descriptions", [])
        desc = ""
        for d in descriptions:
            if d.get("lang") == "en":
                desc = str(d.get("value", "")).strip()
                break
        severity = sev_label or "HIGH"
        return Finding(
            id=cve_id,
            source=self.key,
            cve_id=cve_id,
            title=(desc[:120] + "…") if len(desc) > 120 else (desc or cve_id),
            severity=f"{severity} {score}",
            url=NVD_CVE_URL.format(cve=cve_id),
            published=str(cve.get("published")) if cve.get("published") else None,
            description=desc,
            extra={"score": score},
        )
