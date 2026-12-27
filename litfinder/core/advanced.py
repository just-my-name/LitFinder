"""Advanced search criteria (field filters + minimum citations)."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .models import Paper


def _norm(value: str) -> str:
    """Loose comparison key: case-insensitive, ignores punctuation/spacing."""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (value or "").casefold())


@dataclass
class AdvancedQuery:
    """Optional field-level criteria entered in the advanced-search panel."""

    title: str = ""
    abstract: str = ""
    author: str = ""
    venue: str = ""
    min_citations: int | None = None

    def is_active(self) -> bool:
        return any(
            (
                bool(self.title.strip()),
                bool(self.abstract.strip()),
                bool(self.author.strip()),
                bool(self.venue.strip()),
                self.min_citations is not None,
            )
        )

    def describe(self) -> str:
        parts = []
        if self.title.strip():
            parts.append(f"标题={self.title.strip()}")
        if self.abstract.strip():
            parts.append(f"摘要={self.abstract.strip()}")
        if self.author.strip():
            parts.append(f"作者={self.author.strip()}")
        if self.venue.strip():
            parts.append(f"期刊/会议={self.venue.strip()}")
        if self.min_citations is not None:
            parts.append(f"被引≥{self.min_citations}")
        return " · ".join(parts)


def matches_advanced(paper: Paper, adv: AdvancedQuery | None) -> bool:
    """Client-side enforcement so every source respects the same criteria."""
    if adv is None or not adv.is_active():
        return True
    if adv.title.strip() and _norm(adv.title) not in _norm(paper.title):
        return False
    if adv.abstract.strip() and _norm(adv.abstract) not in _norm(paper.abstract):
        return False
    if adv.author.strip():
        needle = _norm(adv.author)
        if not any(needle in _norm(a.name) for a in paper.authors):
            return False
    if adv.venue.strip() and _norm(adv.venue) not in _norm(paper.venue):
        return False
    if adv.min_citations is not None:
        if paper.cited_by is None or paper.cited_by < adv.min_citations:
            return False
    return True
