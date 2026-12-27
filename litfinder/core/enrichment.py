"""Bounded DOI-based metadata enrichment for missing affiliations.

Search APIs rank only a limited number of results.  A broad query can therefore
return a DOI-bearing record from one index (typically DOAJ or arXiv) whose
authors carry no affiliations, even though OpenAlex/Crossref know the same DOI
with complete affiliations.  After merging, fill exactly those gaps by asking
for the DOI metadata directly — without requiring the paper to be in another
source's top-N search slice.

This is optional enrichment: network errors, rate limits, cancellation and
missing records are ignored; search results themselves are never dropped.
"""
from __future__ import annotations

import re
import threading
from html.parser import HTMLParser
from urllib.parse import quote

import requests

from .aggregate import _merge_into, _names_compatible, _union_affiliations
from .net import API_TIMEOUT, new_session
from .sources.crossref import API as CROSSREF_API
from .sources.crossref import _parse_item
from .sources.openalex import API as OPENALEX_API
from .sources.openalex import SELECT as OPENALEX_SELECT
from .sources.openalex import _parse_work
from .textutil import is_arxiv_doi, norm_ws, normalize_doi

# At most three OpenAlex batches / three Crossref fallback batches per search.
MAX_ENRICH_LOOKUPS = 90
BATCH_SIZE = 30
# Last-resort arXiv HTML lookups: only for unresolved entries with an arXiv id.
# Small bound, and only structured author blocks are read — never a PDF.
MAX_ARXIV_HTML_LOOKUPS = 3
ARXIV_HTML = "https://arxiv.org/html/"
CROSSREF_SELECT = (
    "DOI,title,author,container-title,published,issued,type,URL,"
    "is-referenced-by-count,volume,issue,page,ISSN"
)


def _needs_enrichment(paper) -> bool:
    if not paper.doi or is_arxiv_doi(paper.doi):
        return False
    return not paper.authors or not any(a.affiliations for a in paper.authors)


def _chunks(items, size=BATCH_SIZE):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def _openalex_lookup(papers, session, api_key, cancel_event) -> dict:
    found: dict[str, object] = {}
    for chunk in _chunks(papers):
        if cancel_event is not None and cancel_event.is_set():
            break
        params = {
            "filter": "doi:" + "|".join(p.doi.strip().lower() for p in chunk),
            "per-page": len(chunk),
            "select": OPENALEX_SELECT,
        }
        if api_key:
            params["api_key"] = api_key
        try:
            resp = session.get(OPENALEX_API, params=params, timeout=API_TIMEOUT)
            if resp.status_code != 200:
                continue
            data = resp.json()
            works = data.get("results") if isinstance(data, dict) else None
            if not isinstance(works, list):
                continue
            for work in works:
                if not isinstance(work, dict):
                    continue
                rich = _parse_work(work)
                if rich is not None and rich.doi:
                    found[normalize_doi(rich.doi).lower()] = rich
        except (requests.RequestException, ValueError):
            continue
    return found


def _crossref_lookup(papers, session, cancel_event) -> dict:
    found: dict[str, object] = {}
    for chunk in _chunks(papers):
        if cancel_event is not None and cancel_event.is_set():
            break
        try:
            resp = session.get(
                CROSSREF_API,
                params={
                    "filter": ",".join("doi:" + p.doi.strip().lower() for p in chunk),
                    "rows": len(chunk),
                    "select": CROSSREF_SELECT,
                },
                timeout=API_TIMEOUT,
            )
            if resp.status_code != 200:
                continue
            message = resp.json().get("message") if isinstance(resp.json(), dict) else None
            items = (message or {}).get("items") if isinstance(message, dict) else None
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                rich = _parse_item(item)
                if rich is not None and rich.doi:
                    found[normalize_doi(rich.doi).lower()] = rich
        except (requests.RequestException, ValueError):
            continue
    return found


class _ArxivHtmlAuthors(HTMLParser):
    """Read just the structured author block of an arXiv HTML article page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.authors: list[dict] = []
        self._stack: list[str] = []
        self._current = None
        self._creator_depth = None
        self._name_depth = None
        self._aff_depth = None
        self._name_parts: list[str] = []
        self._aff_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        depth = len(self._stack)
        self._stack.append(tag)
        if tag != "span":
            return
        classes = set((dict(attrs).get("class") or "").split())
        if "ltx_creator" in classes:
            self._current = {"name": "", "affiliations": []}
            self._creator_depth = depth
        if self._current is not None:
            if "ltx_personname" in classes and self._name_depth is None:
                self._name_depth = depth
                self._name_parts = []
            if "ltx_role_affiliation" in classes and self._aff_depth is None:
                self._aff_depth = depth
                self._aff_parts = []

    def handle_data(self, data):
        if self._name_depth is not None:
            self._name_parts.append(data)
        if self._aff_depth is not None:
            self._aff_parts.append(data)

    def handle_endtag(self, tag):
        if not self._stack:
            return
        depth = len(self._stack) - 1
        popped = self._stack.pop()
        if self._name_depth == depth:
            if self._current is not None:
                self._current["name"] = norm_ws(" ".join(self._name_parts))
            self._name_depth = None
        if self._aff_depth == depth:
            text = norm_ws(" ".join(self._aff_parts))
            text = re.sub(r"^\s*Affiliation\s*:\s*", "", text, flags=re.I).strip()
            if text and self._current is not None:
                self._current["affiliations"].append(text)
            self._aff_depth = None
        if self._creator_depth == depth and self._current is not None:
            name = norm_ws(self._current["name"])
            if name:
                self.authors.append({
                    "name": name,
                    "affiliations": _union_affiliations(self._current["affiliations"]),
                })
            self._current = None
            self._creator_depth = None


def _parse_arxiv_html_authors(html_text: str) -> list[dict]:
    parser = _ArxivHtmlAuthors()
    try:
        parser.feed(html_text or "")
        parser.close()
    except Exception:
        return []
    return parser.authors


def _clean_arxiv_id(paper) -> str:
    arxiv_id = str(getattr(paper, "arxiv_id", "") or "").strip()
    arxiv_id = re.sub(r"^arxiv:\s*", "", arxiv_id, flags=re.I)
    return arxiv_id


def _arxiv_html_lookup(papers, session, cancel_event) -> dict:
    """Return {id(paper): parsed author entries}; at most a few attempts."""
    found: dict[int, list[dict]] = {}
    attempts = 0
    for paper in papers:
        if cancel_event is not None and cancel_event.is_set():
            break
        arxiv_id = _clean_arxiv_id(paper)
        if not arxiv_id:
            continue
        if attempts >= MAX_ARXIV_HTML_LOOKUPS:
            break
        attempts += 1
        url = ARXIV_HTML + quote(arxiv_id, safe="/.")
        try:
            resp = session.get(url, timeout=(5, 12))
            if resp.status_code != 200:
                continue
            authors = _parse_arxiv_html_authors(resp.text)
            if authors:
                found[id(paper)] = authors
        except (requests.RequestException, ValueError):
            continue
    return found


def _apply_arxiv_html_authors(paper, parsed_authors: list[dict]) -> bool:
    """Merge affiliations from arXiv HTML into existing authors only."""
    if not parsed_authors or not paper.authors:
        return False
    before = sum(len(a.affiliations) for a in paper.authors)
    if len(parsed_authors) == len(paper.authors) and all(
        _names_compatible(a.name, p.get("name", "")) for a, p in zip(paper.authors, parsed_authors)
    ):
        pairs = list(zip(paper.authors, parsed_authors))
    else:
        pairs = []
        for parsed in parsed_authors:
            if not parsed.get("affiliations"):
                continue
            match = next(
                (a for a in paper.authors
                 if _names_compatible(a.name, parsed.get("name", ""))),
                None,
            )
            if match is not None:
                pairs.append((match, parsed))
    for author, parsed in pairs:
        author.affiliations = _union_affiliations(
            author.affiliations, parsed.get("affiliations") or []
        )
    if sum(len(a.affiliations) for a in paper.authors) > before:
        if "arXiv" not in paper.sources:
            paper.sources.append("arXiv")
        return True
    return False


def enrich_missing_affiliations(
    papers: list,
    config: dict | None = None,
    cancel_event: threading.Event | None = None,
    session=None,
) -> int:
    """Fill missing authors/affiliations by DOI.  Returns number of papers filled.

    Only papers with a usable DOI (not an arXiv DataCite DOI) and no author
    affiliation at all are looked up.  At most MAX_ENRICH_LOOKUPS papers per
    search are considered.  OpenAlex batch lookup is primary (fast, richer
    author records); Crossref batch lookup is only tried when the OpenAlex
    lookup failed completely.  If both lack affiliations and the record has
    an arXiv id, a very small fallback reads the structured author block of
    the arXiv HTML page (never a PDF); anything still missing is left blank.
    """
    candidates = [p for p in papers if _needs_enrichment(p)][:MAX_ENRICH_LOOKUPS]
    if not candidates:
        return 0
    if cancel_event is not None and cancel_event.is_set():
        return 0
    config = config or {}
    session = session or new_session()
    filled = 0
    unresolved = []

    found = _openalex_lookup(candidates, session, str(config.get("openalex_api_key") or "").strip(), cancel_event)
    for paper in candidates:
        rich = found.get(normalize_doi(paper.doi).lower())
        if rich is not None:
            _merge_into(paper, rich)
        if any(a.affiliations for a in paper.authors):
            filled += 1
        else:
            unresolved.append(paper)

    # OpenAlex normally succeeds in ~1s for a whole batch and is much more
    # complete than Crossref.  Only pay the slower Crossref fallback when the
    # OpenAlex lookup failed entirely (e.g. anonymous 429 / no access).  A
    # single stubborn record is not worth an extra multi-second wait.
    if unresolved and not found and not (cancel_event is not None and cancel_event.is_set()):
        found = _crossref_lookup(unresolved, session, cancel_event)
        for paper in unresolved:
            if any(a.affiliations for a in paper.authors):
                continue
            rich = found.get(normalize_doi(paper.doi).lower())
            if rich is not None:
                _merge_into(paper, rich)
                if any(a.affiliations for a in paper.authors):
                    filled += 1

    unresolved = [p for p in unresolved if not any(a.affiliations for a in p.authors)]
    if unresolved and not (cancel_event is not None and cancel_event.is_set()):
        html_authors = _arxiv_html_lookup(unresolved, session, cancel_event)
        for paper in unresolved:
            entries = html_authors.get(id(paper))
            if entries and _apply_arxiv_html_authors(paper, entries):
                filled += 1
    return filled
