"""Data model shared by every source, the aggregator and the UI."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Author:
    name: str = ""
    affiliations: list[str] = field(default_factory=list)


@dataclass
class Paper:
    """A normalised literature record.

    Every source module builds Paper objects; the UI never sees raw API JSON.
    """

    title: str
    date: str = ""
    year: Optional[int] = None
    abstract: str = ""
    authors: list[Author] = field(default_factory=list)
    venue: str = ""
    source: str = ""
    sources: list[str] = field(default_factory=list)
    doi: str = ""
    url: str = ""
    pdf_url: str = ""
    oa_url: str = ""
    cited_by: Optional[int] = None
    kind: str = "article"  # article | preprint | review | proceedings | chapter
    arxiv_id: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    issn: str = ""
    ids: dict[str, str] = field(default_factory=dict)
    score: float = 0.0
    # A publisher landing page that is known to be more reliable than the DOI
    # redirect (e.g. SciEngine needs a journal code in the URL, v1.6).
    landing_url: str = ""

    def __post_init__(self):
        self.title = (self.title or "").strip()
        self.date = (self.date or "").strip()
        if self.year is None and self.date[:4].isdigit():
            self.year = int(self.date[:4])
        if self.source and self.source not in self.sources:
            self.sources.insert(0, self.source)

    @property
    def display_date(self) -> str:
        return self.date or (str(self.year) if self.year else "日期未知")

    @property
    def author_names(self) -> list[str]:
        return [a.name for a in self.authors if a.name]

    def to_dict(self) -> dict:
        return asdict(self)
