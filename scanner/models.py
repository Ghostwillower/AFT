"""The single normalized shape every source emits."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class Finding:
    """A single vulnerability worth alerting on.

    Every ``Source`` normalizes its feed into a list of these so the rest of
    the pipeline (dedupe, notify, log) never has to know which feed it came
    from.

    Attributes:
        id: Stable unique id used for dedupe. Usually the CVE id, but sources
            may namespace it if they can emit the same CVE for different
            reasons (they don't today).
        source: Short source key, e.g. ``"cisa_kev"`` or ``"nvd"``.
        cve_id: The CVE identifier (may equal ``id``).
        title: Human-readable one-line summary.
        severity: Free-form severity label (e.g. ``"CRITICAL"``, ``"HIGH"``,
            or ``"KEV"`` for CISA entries that carry no CVSS of their own).
        url: A link a human can open for full detail.
        published: ISO-8601 timestamp string of when the item appeared in the
            feed, when the source provides one. Used only for display/sorting.
        description: Longer text, logged but not shown in the notification.
    """

    id: str
    source: str
    cve_id: str
    title: str
    severity: str
    url: str
    published: Optional[str] = None
    description: str = ""
    extra: dict = field(default_factory=dict)

    def summary_line(self) -> str:
        """One compact line for logs and console output."""
        parts = [self.cve_id, f"[{self.severity}]", self.title]
        return " ".join(p for p in parts if p)
