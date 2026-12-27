"""Multi-term search logic shared by every source.

Rules (documented in the UI and README):

* spaces, commas (`,` / `，`), ideographic commas (`、`), semicolons (`;` / `；`)
  separate terms; the default relationship is **AND** — every term must match;
* explicit boolean operators are supported: ``OR`` / ``|`` / ``或`` for
  alternatives and ``AND`` / ``&`` / ``且`` / ``并且`` for conjunction;
* AND binds tighter than OR: ``a b OR c d`` means ``(a AND b) OR (c AND d)``;
* wrap phrases in double quotes to keep them as one term:
  ``"optical tweezers" OR "atom interferometry"``;
* terms inside one AND group are matched case-insensitively in the paper's
  title / abstract / venue / author names / affiliations (punctuation and
  spacing ignored).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata

from .models import Paper

_TOKEN_RE = re.compile(r'"([^"]+)"|([^\s,，、;；]+)')
_OR_WORDS = {"OR", "|", "或", "或者"}
_AND_WORDS = {"AND", "&", "且", "并且"}
_CLEAN_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")


def _normalize(text: str) -> str:
    return _CLEAN_RE.sub("", unicodedata.normalize("NFKC", text or "").casefold())


@dataclass
class QueryPlan:
    """OR of AND-groups: ``[[a, b], [c]]`` == ``(a AND b) OR c``."""

    groups: list[list[str]] = field(default_factory=list)
    explicit_or: bool = False

    @property
    def term_count(self) -> int:
        return sum(len(g) for g in self.groups)

    def is_multi(self) -> bool:
        return self.term_count > 1 or len(self.groups) > 1

    def variants(self) -> list[str]:
        """One query string per OR branch (each branch is an AND of terms)."""
        out = []
        for group in self.groups:
            out.append(" ".join(_format_term(t) for t in group))
        return out

    def describe(self) -> str:
        if not self.groups:
            return ""
        parts = [" AND ".join(g) for g in self.groups]
        return " OR ".join(f"({p})" if " " in p else p for p in parts)


def _format_term(term: str) -> str:
    if any(ch.isspace() for ch in term) and not (term.startswith('"') and term.endswith('"')):
        return f'"{term}"'
    return term


def parse_query_plan(query: str) -> QueryPlan:
    """Parse user query punctuation / boolean operators into DNF form."""
    text = (query or "").strip()
    if not text:
        return QueryPlan()
    # accept curly double quotes typed by Chinese IMEs
    text = text.replace("“", '"').replace("”", '"')

    tokens: list[tuple[str, bool]] = []
    for m in _TOKEN_RE.finditer(text):
        if m.group(1) is not None:
            phrase = m.group(1).strip()
            if phrase:
                tokens.append((phrase, True))
        else:
            raw = m.group(2).strip()
            raw = raw.strip("()[]{}").strip()
            if raw:
                tokens.append((raw, False))

    groups: list[list[str]] = []
    current: list[str] = []
    explicit_or = False

    for token, is_phrase in tokens:
        if not is_phrase:
            up = token.upper()
            if token in ("|",) or up in _OR_WORDS:
                explicit_or = True
                if current:
                    groups.append(current)
                    current = []
                continue
            if token in ("&",) or up in _AND_WORDS:
                continue
        # ordinary term (strip stray quotes)
        term = token.strip().strip('"').strip()
        if not term:
            continue
        if term not in current:
            current.append(term)

    if current:
        groups.append(current)

    # sanity: no empty groups
    groups = [g for g in groups if g]
    return QueryPlan(groups=groups, explicit_or=explicit_or)


def _haystack(paper: Paper) -> str:
    parts = [paper.title, paper.abstract, paper.venue]
    for a in paper.authors:
        parts.append(a.name)
        parts.extend(a.affiliations)
    return _normalize(" ".join(p for p in parts if p))


def matches_query_plan(paper: Paper, plan: QueryPlan) -> bool:
    """True when the paper satisfies at least one OR group (all its AND terms)."""
    if plan is None or not plan.groups:
        return True
    hay = _haystack(paper)
    for group in plan.groups:
        terms = [_normalize(t) for t in group if _normalize(t)]
        if terms and all(t in hay for t in terms):
            return True
    return False
