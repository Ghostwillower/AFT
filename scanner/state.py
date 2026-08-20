"""Persistent per-source state: which ids we've already alerted on.

The store is a single JSON file written atomically (temp file + os.replace) so
a crash mid-write can never corrupt it. Per source we keep an ordered list of
seen ids (capped) plus the last successful poll timestamp.
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import Dict, Iterable, List

# Keep at most this many ids per source so the file can't grow without bound.
# CISA KEV is ~1300 entries total; NVD emits a few hundred High/Critical a
# week, so 5000 covers well over a month of history for dedupe purposes.
MAX_SEEN_PER_SOURCE = 5000


class State:
    def __init__(self, path: str):
        self.path = path
        # { source: {"seen": [ids...], "last_poll": iso_str} }
        self._data: Dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if not os.path.isfile(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                self._data = loaded
        except (json.JSONDecodeError, OSError):
            # Corrupt or unreadable state is treated as empty; the next poll
            # re-seeds. Better than crashing the daemon on startup.
            self._data = {}

    def _bucket(self, source: str) -> dict:
        return self._data.setdefault(source, {"seen": [], "last_poll": None})

    def is_seeded(self, source: str) -> bool:
        """True once a baseline has been established for the source."""
        return source in self._data and self._data[source].get("last_poll") is not None

    def seen_ids(self, source: str) -> set:
        return set(self._bucket(source).get("seen", []))

    def is_new(self, source: str, finding_id: str) -> bool:
        return finding_id not in self.seen_ids(source)

    def last_poll(self, source: str):
        return self._bucket(source).get("last_poll")

    def record(self, source: str, ids: Iterable[str], last_poll: str) -> None:
        """Add ids to the seen set (dedup-preserving order) and stamp the poll."""
        bucket = self._bucket(source)
        existing: List[str] = list(bucket.get("seen", []))
        known = set(existing)
        for fid in ids:
            if fid not in known:
                existing.append(fid)
                known.add(fid)
        # Keep only the most recent MAX_SEEN_PER_SOURCE (tail of the list).
        if len(existing) > MAX_SEEN_PER_SOURCE:
            existing = existing[-MAX_SEEN_PER_SOURCE:]
        bucket["seen"] = existing
        bucket["last_poll"] = last_poll

    def save(self) -> None:
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".state-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, indent=2, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
