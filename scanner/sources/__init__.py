"""Source registry: maps config keys to Source instances."""

from __future__ import annotations

from typing import Dict, List

from ..config import Config
from .base import Source, SourceError
from .cisa_kev import CisaKevSource
from .nvd import NvdSource

__all__ = ["Source", "SourceError", "build_sources"]


def build_sources(cfg: Config) -> Dict[str, Source]:
    """Instantiate the sources named in ``cfg.sources``, in order."""
    available = {
        "cisa_kev": lambda: CisaKevSource(timeout=cfg.http_timeout),
        "nvd": lambda: NvdSource(
            min_cvss=cfg.min_cvss,
            api_key=cfg.nvd_api_key,
            timeout=cfg.http_timeout,
            lookback_days=cfg.nvd_lookback_days,
        ),
    }
    result: Dict[str, Source] = {}
    unknown: List[str] = []
    for key in cfg.sources:
        factory = available.get(key)
        if factory is None:
            unknown.append(key)
            continue
        result[key] = factory()
    if unknown:
        raise ValueError(
            f"Unknown source(s): {', '.join(unknown)}. "
            f"Valid sources: {', '.join(sorted(available))}."
        )
    return result
