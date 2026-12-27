"""Merge results from several sources, de-duplicate and rank."""
from __future__ import annotations

import re
import unicodedata

from .models import Author, Paper
from .textutil import date_sort_key, is_anonymous_author, is_arxiv_doi, normalize_doi, title_key

SOURCE_ORDER = [
    "OpenAlex", "arXiv", "Crossref", "DOAJ", "INSPIRE-HEP",
    "Europe PMC", "DataCite", "HAL", "Semantic Scholar",
]
SOURCE_WEIGHT = {
    "OpenAlex": 1.0,
    "arXiv": 0.93,
    "Crossref": 0.86,
    "DOAJ": 0.78,
    "INSPIRE-HEP": 0.92,
    "Europe PMC": 0.86,
    "DataCite": 0.82,
    "HAL": 0.76,
    "Semantic Scholar": 0.80,
}


def _aliases(p: Paper) -> list[str]:
    keys: list[str] = []
    doi = normalize_doi(p.doi).lower()
    if doi:
        keys.append("doi:" + doi)
    aid = re.sub(r"v\d+$", "", (p.arxiv_id or "").lower()).strip()
    if aid:
        keys.append("arxiv:" + aid)
    tk = title_key(p.title)
    if len(tk) >= 12:
        keys.append("title:" + tk)
    return keys


def _aff_count(p: Paper) -> int:
    return sum(len(a.affiliations) for a in p.authors)


def _named_author_count(p: Paper) -> int:
    return sum(1 for a in p.authors if a.name and not is_anonymous_author(a.name))


def _author_quality(p: Paper) -> tuple[int, int]:
    """Named authors first, then affiliation richness (anonymous lists are weak)."""
    return (_named_author_count(p), _aff_count(p))


_AUTHOR_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _author_tokens(name) -> tuple[str, ...]:
    """Loose token key for matching author name variants across sources."""
    raw = unicodedata.normalize("NFKC", str(name or "").replace(".", " "))
    if "," in raw:
        family, given = raw.split(",", 1)
        raw = given + " " + family
    return tuple(t.casefold() for t in _AUTHOR_TOKEN_RE.findall(raw))


def _names_compatible(a: str, b: str) -> bool:
    """Whether two spellings likely describe the same person.

    Handles abbreviations like ``M. Bergonzoni`` vs ``Matteo Bergonzoni`` but
    only accepts the same token count and the same final (family) token.  The
    anonymous placeholder is handled separately by the positional aligner.
    """
    ta, tb = _author_tokens(a), _author_tokens(b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    if len(ta) != len(tb):
        return False

    def initial_ok(x: str, y: str) -> bool:
        return x == y or (len(x) == 1 and y.startswith(x)) or (len(y) == 1 and x.startswith(y))

    # Conventional "Given Family" in both sources.
    if ta[-1] == tb[-1] and all(initial_ok(x, y) for x, y in zip(ta[:-1], tb[:-1])):
        return True
    # Some indexes store Chinese-author names family-first ("Li Guan-Qiang")
    # while arXiv uses "Guan-Qiang Li".  Accept the swapped family/given order,
    # still requiring the family token to match exactly and given names to be
    # equal or initial-compatible (never just "same tokens in any order").
    if ta[0] == tb[-1] and all(initial_ok(x, y) for x, y in zip(ta[1:], tb[:-1])):
        return True
    if ta[-1] == tb[0] and all(initial_ok(x, y) for x, y in zip(ta[:-1], tb[1:])):
        return True
    return False


def _preferred_author_name(a: str, b: str) -> str:
    """Keep the more informative spelling when both sources name an author."""
    a = str(a or "").strip()
    b = str(b or "").strip()
    if is_anonymous_author(a) and not is_anonymous_author(b):
        return b
    if is_anonymous_author(b) and not is_anonymous_author(a):
        return a
    if len(re.sub(r"\s+", "", b)) > len(re.sub(r"\s+", "", a)):
        return b
    return a


def _affiliation_key(text) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).casefold()
    s = s.replace("–", "-").replace("—", "-")
    return re.sub(r"[^\w]+", "", s)


def _union_affiliations(*groups) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for group in groups:
        for aff in group or []:
            text = str(aff or "").strip()
            key = _affiliation_key(text)
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(text)
    return out


def _merge_authors(dst_authors: list[Author], src_authors: list[Author]) -> list[Author]:
    """Field-wise union of two author lists.

    - Same-length lists where every slot is the same (or an anonymous
      placeholder) align by position (author order is meaningful).
    - Otherwise match by compatible name.
    - Per author: the more informative name wins; affiliations from both
      sources are unioned (deduped case/punctuation-insensitively).
    """
    dst = [Author(name=a.name, affiliations=list(a.affiliations)) for a in dst_authors]
    src = list(src_authors or [])
    if not src:
        return dst
    if not dst:
        return [Author(name=a.name, affiliations=list(a.affiliations)) for a in src]

    aligned = len(dst) == len(src) and all(
        is_anonymous_author(a.name) or is_anonymous_author(b.name)
        or _names_compatible(a.name, b.name)
        for a, b in zip(dst, src)
    )
    if aligned:
        for a, b in zip(dst, src):
            a.affiliations = _union_affiliations(a.affiliations, b.affiliations)
            a.name = _preferred_author_name(a.name, b.name)
        return dst

    used: set[int] = set()
    for b in src:
        match = None
        for i, a in enumerate(dst):
            if i in used:
                continue
            if _names_compatible(a.name, b.name):
                match = i
                break
        if match is None:
            dst.append(Author(name=b.name, affiliations=list(b.affiliations)))
            used.add(len(dst) - 1)
        else:
            a = dst[match]
            a.affiliations = _union_affiliations(a.affiliations, b.affiliations)
            a.name = _preferred_author_name(a.name, b.name)
            used.add(match)
    return dst


def _merge_into(dst: Paper, src: Paper) -> None:
    """Fill gaps in dst with more informative data from src."""
    if src.abstract and len(src.abstract) > len(dst.abstract):
        dst.abstract = src.abstract
    if src.authors:
        dst.authors = _merge_authors(dst.authors, src.authors)
    if not dst.venue and src.venue:
        dst.venue = src.venue
    elif dst.venue.startswith("arXiv") and src.venue and not src.venue.startswith("arXiv"):
        dst.venue = src.venue
    if dst.kind == "preprint" and src.kind in ("article", "review", "proceedings"):
        dst.kind = src.kind
    if src.doi:
        if not dst.doi:
            dst.doi = src.doi
        elif is_arxiv_doi(dst.doi) and not is_arxiv_doi(src.doi):
            # A journal/publisher DOI must win over an arXiv DataCite DOI
            # (10.48550/arXiv.xxxx) picked up from an earlier preprint record.
            dst.doi = src.doi
    if not dst.url and src.url:
        dst.url = src.url
    if not dst.landing_url and src.landing_url:
        dst.landing_url = src.landing_url
    if not dst.pdf_url and src.pdf_url:
        dst.pdf_url = src.pdf_url
    if not dst.oa_url and src.oa_url:
        dst.oa_url = src.oa_url
    if dst.cited_by is None or (
        src.cited_by is not None and src.cited_by > dst.cited_by
    ):
        dst.cited_by = src.cited_by
    if src.date and (
        not dst.date
        or (len(src.date) > len(dst.date) and src.date.startswith(dst.date))
    ):
        dst.date = src.date
    if dst.year is None:
        dst.year = src.year
    if not dst.arxiv_id and src.arxiv_id:
        dst.arxiv_id = src.arxiv_id
    for attr in ("volume", "issue", "pages", "issn"):
        if not getattr(dst, attr) and getattr(src, attr):
            setattr(dst, attr, getattr(src, attr))
    if src.ids:
        for k, v in src.ids.items():
            dst.ids.setdefault(k, v)
    for s in src.sources:
        if s not in dst.sources:
            dst.sources.append(s)
    order = {name: i for i, name in enumerate(SOURCE_ORDER)}
    dst.sources.sort(key=lambda s: order.get(s, 99))


def merge_results(per_source: dict[str, list[Paper]]) -> list[Paper]:
    """Merge + score results.  Input order is the source priority order."""
    index: dict[str, Paper] = {}
    merged: list[Paper] = []

    for source_name, papers in per_source.items():
        weight = SOURCE_WEIGHT.get(source_name, 0.75)
        for rank, p in enumerate(papers):
            keys = _aliases(p)
            existing = None
            for key in keys:
                if key in index:
                    existing = index[key]
                    break
            if existing is None:
                existing = p
                merged.append(existing)
            else:
                _merge_into(existing, p)
            existing.score += weight / (rank + 3.0)
            for key in keys:
                index.setdefault(key, existing)

    return merged


def sort_papers(papers: list[Paper], mode: str = "relevance") -> list[Paper]:
    if mode == "latest":
        return sorted(
            papers,
            key=lambda p: (date_sort_key(p.date), p.score),
            reverse=True,
        )
    if mode == "cited":
        return sorted(
            papers,
            key=lambda p: (
                p.cited_by if p.cited_by is not None else -1,
                date_sort_key(p.date),
            ),
            reverse=True,
        )
    return sorted(papers, key=lambda p: (p.score, date_sort_key(p.date)), reverse=True)
