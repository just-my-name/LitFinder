"""Source registry.

Every source talks directly to its own official API endpoint.  There is no
aggregator / relay in between.
"""
from __future__ import annotations

from .arxiv import ArxivSource
from .base import Source
from .crossref import CrossrefSource
from .datacite import DataCiteSource
from .doaj import DoajSource
from .europepmc import EuropePmcSource
from .hal import HalSource
from .inspire import InspireSource
from .openalex import OpenAlexSource
from .semantic_scholar import SemanticScholarSource

DEFAULT_ORDER = [
    "openalex", "arxiv", "crossref", "doaj", "inspire", "europepmc",
    "datacite", "hal", "semantic_scholar",
]


def build_sources(config: dict | None = None) -> dict[str, Source]:
    cfg = config or {}
    return {
        "openalex": OpenAlexSource(api_key=cfg.get("openalex_api_key", "")),
        "arxiv": ArxivSource(),
        "crossref": CrossrefSource(),
        "doaj": DoajSource(),
        "inspire": InspireSource(),
        "europepmc": EuropePmcSource(),
        "datacite": DataCiteSource(),
        "hal": HalSource(),
        "semantic_scholar": SemanticScholarSource(
            api_key=cfg.get("semantic_scholar_api_key", "")
        ),
    }


__all__ = [
    "Source",
    "ArxivSource",
    "CrossrefSource",
    "DataCiteSource",
    "DoajSource",
    "EuropePmcSource",
    "HalSource",
    "InspireSource",
    "OpenAlexSource",
    "SemanticScholarSource",
    "DEFAULT_ORDER",
    "build_sources",
]
