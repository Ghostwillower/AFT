"""Configuration: defaults, optional config.json, and env-var overrides.

Precedence (lowest to highest): built-in defaults < config.json < environment
variables. Everything is optional; the scanner runs with no configuration at
all.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


def _default_state_file() -> str:
    """Follow the XDG state dir convention, falling back to ~/.local/state."""
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "state"
    )
    return os.path.join(base, "zeroday-scanner", "state.json")


@dataclass
class Config:
    interval: int = 1800  # seconds between polls
    state_file: str = field(default_factory=_default_state_file)
    sources: List[str] = field(default_factory=lambda: ["cisa_kev", "nvd"])
    min_cvss: float = 7.0  # NVD severity floor
    keywords: List[str] = field(default_factory=list)  # empty = no filtering
    nvd_api_key: Optional[str] = None
    # Cap on individual notifications per poll before collapsing to a summary.
    max_notifications: int = 5
    # HTTP timeout, seconds.
    http_timeout: int = 30
    # How far back (days) to look on the very first NVD poll when seeding.
    nvd_lookback_days: int = 7

    @classmethod
    def load(cls, config_path: Optional[str] = None) -> "Config":
        """Build a Config from defaults, then config.json, then env vars."""
        cfg = cls()

        # 1. config.json (explicit path, or ./config.json if present)
        path = config_path or os.environ.get("SCANNER_CONFIG")
        if not path and Path("config.json").is_file():
            path = "config.json"
        if path:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            cfg._apply_dict(data)

        # 2. environment variables
        cfg._apply_env()
        return cfg

    def _apply_dict(self, data: dict) -> None:
        if "interval" in data:
            self.interval = int(data["interval"])
        if "state_file" in data:
            self.state_file = os.path.expanduser(str(data["state_file"]))
        if "sources" in data:
            self.sources = [str(s).strip() for s in data["sources"] if str(s).strip()]
        if "min_cvss" in data:
            self.min_cvss = float(data["min_cvss"])
        if "keywords" in data:
            self.keywords = [str(k).strip().lower() for k in data["keywords"] if str(k).strip()]
        if "nvd_api_key" in data:
            self.nvd_api_key = str(data["nvd_api_key"]) or None
        if "max_notifications" in data:
            self.max_notifications = int(data["max_notifications"])
        if "http_timeout" in data:
            self.http_timeout = int(data["http_timeout"])
        if "nvd_lookback_days" in data:
            self.nvd_lookback_days = int(data["nvd_lookback_days"])

    def _apply_env(self) -> None:
        env = os.environ
        if "SCANNER_INTERVAL" in env:
            self.interval = int(env["SCANNER_INTERVAL"])
        if "SCANNER_STATE_FILE" in env:
            self.state_file = os.path.expanduser(env["SCANNER_STATE_FILE"])
        if "SCANNER_SOURCES" in env:
            self.sources = [s.strip() for s in env["SCANNER_SOURCES"].split(",") if s.strip()]
        if "SCANNER_MIN_CVSS" in env:
            self.min_cvss = float(env["SCANNER_MIN_CVSS"])
        if "SCANNER_KEYWORDS" in env:
            self.keywords = [k.strip().lower() for k in env["SCANNER_KEYWORDS"].split(",") if k.strip()]
        # Accept both NVD_API_KEY and SCANNER_NVD_API_KEY.
        if env.get("NVD_API_KEY"):
            self.nvd_api_key = env["NVD_API_KEY"]
        if env.get("SCANNER_NVD_API_KEY"):
            self.nvd_api_key = env["SCANNER_NVD_API_KEY"]
        if "SCANNER_MAX_NOTIFICATIONS" in env:
            self.max_notifications = int(env["SCANNER_MAX_NOTIFICATIONS"])
        if "SCANNER_HTTP_TIMEOUT" in env:
            self.http_timeout = int(env["SCANNER_HTTP_TIMEOUT"])
        if "SCANNER_NVD_LOOKBACK_DAYS" in env:
            self.nvd_lookback_days = int(env["SCANNER_NVD_LOOKBACK_DAYS"])

    def matches_keywords(self, text: str) -> bool:
        """True if no keyword filter is set, or ``text`` matches one keyword."""
        if not self.keywords:
            return True
        low = text.lower()
        return any(k in low for k in self.keywords)
