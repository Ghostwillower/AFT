"""Source abstraction plus a tiny stdlib HTTP helper.

A ``Source`` knows how to fetch its feed and return the *current* set of
findings. It does no dedupe of its own; the daemon compares against persisted
state to decide what is new.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime
from typing import List, Optional

from ..models import Finding

USER_AGENT = "zeroday-scanner/0.1 (+https://github.com/ghostwillower/aft)"


class SourceError(Exception):
    """Raised when a source cannot fetch or parse its feed this cycle."""


def http_get_json(url: str, timeout: int = 30, headers: Optional[dict] = None) -> dict:
    """GET a URL and parse JSON, raising SourceError on any failure."""
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        raise SourceError(f"HTTP request to {url} failed: {exc}") from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise SourceError(f"Invalid JSON from {url}: {exc}") from exc


class Source:
    """Base class for feeds. Subclasses set ``key`` and implement ``fetch``."""

    key: str = "base"

    def fetch(self, since: Optional[datetime] = None) -> List[Finding]:
        """Return the current findings from this feed.

        ``since`` is a hint for time-windowed feeds (NVD). Feeds that publish a
        full snapshot each time (CISA KEV) ignore it and rely on the daemon's
        persisted state for deduplication.
        """
        raise NotImplementedError
