"""CISA Known Exploited Vulnerabilities (KEV) source.

The KEV catalog is the authoritative "being exploited in the wild right now"
list. It is published as a single JSON document, so we fetch the whole thing
and let the daemon's state layer decide which cveIDs are new.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from ..models import Finding
from .base import Source, SourceError, http_get_json

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NVD_CVE_URL = "https://nvd.nist.gov/vuln/detail/{cve}"


class CisaKevSource(Source):
    key = "cisa_kev"

    def __init__(self, timeout: int = 30):
        self.timeout = timeout

    def fetch(self, since: Optional[datetime] = None) -> List[Finding]:
        # ``since`` is ignored: the KEV feed is a full snapshot and dedupe is
        # handled by the daemon's persisted state.
        data = http_get_json(KEV_URL, timeout=self.timeout)
        vulns = data.get("vulnerabilities")
        if not isinstance(vulns, list):
            raise SourceError("KEV feed missing 'vulnerabilities' array")

        findings: List[Finding] = []
        for v in vulns:
            cve = str(v.get("cveID", "")).strip()
            if not cve:
                continue
            vendor = str(v.get("vendorProject", "")).strip()
            product = str(v.get("product", "")).strip()
            name = str(v.get("vulnerabilityName", "")).strip()
            title = " ".join(p for p in [vendor, product] if p)
            if name:
                title = f"{title} — {name}" if title else name
            findings.append(
                Finding(
                    id=cve,
                    source=self.key,
                    cve_id=cve,
                    title=title or cve,
                    severity="KEV (actively exploited)",
                    url=NVD_CVE_URL.format(cve=cve),
                    published=str(v.get("dateAdded")) if v.get("dateAdded") else None,
                    description=str(v.get("shortDescription", "")).strip(),
                    extra={
                        "required_action": v.get("requiredAction"),
                        "due_date": v.get("dueDate"),
                        "ransomware": v.get("knownRansomwareCampaignUse"),
                    },
                )
            )
        return findings
