"""Crossref — DOI metadata registry (journals, proceedings, preprints)."""
from __future__ import annotations

import threading

import requests

from ..advanced import AdvancedQuery, matches_advanced
from ..errors import Cancelled, SourceError
from ..models import Author, Paper
from ..net import API_TIMEOUT, friendly_error, new_session
from ..textutil import (
    clean_abstract,
    clean_markup,
    dedupe,
    make_date,
    norm_ws,
    normalize_doi,
    normalize_url,
    safe_int,
    sciengine_landing_url,
)
from .base import Source, StatusCallback

API = "https://api.crossref.org/works"
SELECT = (
    "DOI,title,abstract,author,container-title,published,issued,type,URL,"
    "is-referenced-by-count,volume,issue,page,ISSN,"
    "short-container-title,resource"
)
# Skip bibliographic clutter while keeping articles / proceedings / preprints.
_ALLOWED_TYPES = {
    "journal-article",
    "proceedings-article",
    "posted-content",
    "book-chapter",
    "book",
    "monograph",
    "edited-book",
    "report",
    "reference-entry",
}
_KIND = {
    "journal-article": "article",
    "posted-content": "preprint",
    "proceedings-article": "proceedings",
    "book-chapter": "chapter",
}


def _first_date(item: dict) -> tuple[str, int | None]:
    for key in ("published", "issued", "published-print", "published-online"):
        obj = item.get(key)
        if not isinstance(obj, dict):
            continue
        parts = obj.get("date-parts")
        if not isinstance(parts, list) or not parts or not isinstance(parts[0], list) or not parts[0]:
            continue
        first = parts[0]
        y = first[0] if len(first) > 0 else None
        m = first[1] if len(first) > 1 else None
        d = first[2] if len(first) > 2 else None
        date = make_date(y, m, d)
        if date:
            return date, safe_int(y)
    return "", None


def _parse_item(item: dict) -> Paper | None:
    title_list = item.get("title") or []
    title = clean_markup(title_list[0]) if isinstance(title_list, list) and title_list else ""
    if not title:
        title = clean_markup(item.get("title") or "")
    if not title:
        return None

    authors: list[Author] = []
    for a in (item.get("author") or []):
        if not isinstance(a, dict):
            continue
        name = norm_ws(
            " ".join(x for x in (a.get("given"), a.get("family")) if x)
            or a.get("name")
            or ""
        )
        if not name:
            continue
        affs = []
        for aff in (a.get("affiliation") or []):
            if isinstance(aff, dict):
                nm = norm_ws(aff.get("name") or "")
                if nm:
                    affs.append(nm[:260])
        authors.append(Author(name=name, affiliations=dedupe(affs)[:8]))

    ct = item.get("container-title") or []
    venue = clean_markup(ct[0]) if isinstance(ct, list) and ct else ""
    doi = normalize_doi(item.get("DOI"))
    url = (f"https://doi.org/{doi}" if doi else "") or normalize_url(item.get("URL"))
    short_ct = item.get("short-container-title") or []
    venue_short = clean_markup(short_ct[0]) if isinstance(short_ct, list) and short_ct else ""
    resource = item.get("resource") or {}
    primary = resource.get("primary") if isinstance(resource, dict) else None
    resource_url = primary.get("URL") if isinstance(primary, dict) else ""
    landing_url = sciengine_landing_url(resource_url, venue_short, doi)
    date, year = _first_date(item)
    raw_type = norm_ws(item.get("type") or "").lower()

    issn_list = item.get("ISSN") or []
    issn = str(issn_list[0]) if isinstance(issn_list, list) and issn_list else ""

    def s(v):
        return str(v).strip() if v not in (None, "") else ""

    return Paper(
        title=title,
        date=date,
        year=year,
        abstract=clean_abstract(item.get("abstract")),
        authors=authors,
        venue=venue,
        source="Crossref",
        doi=doi,
        url=url,
        cited_by=safe_int(item.get("is-referenced-by-count")),
        kind=_KIND.get(raw_type, "article"),
        volume=s(item.get("volume")),
        issue=s(item.get("issue")),
        pages=s(item.get("page")),
        issn=issn,
        landing_url=landing_url,
    )


class CrossrefSource(Source):
    id = "crossref"
    name = "Crossref"
    description = "倾向综合全学科 DOI 元数据（期刊、会议、预印本/书籍）；不筛学科，物理结果也会混入生医/社科等。"
    homepage = "https://www.crossref.org"
    default_enabled = True

    def search(
        self,
        query: str,
        limit: int = 30,
        year_from=None,
        year_to=None,
        on_status: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
        advanced: AdvancedQuery | None = None,
        sort: str = "relevance",
    ) -> list[Paper]:
        if cancel_event is not None and cancel_event.is_set():
            raise Cancelled()
        adv_active = bool(advanced is not None and advanced.is_active())
        rows = max(1, min(int(limit) * (3 if adv_active else 2), 100))
        params = {
            "rows": rows,
            "select": SELECT,
        }
        if query:
            params["query.bibliographic"] = query
        sort_key = str(sort or "relevance").lower()
        if sort_key == "latest":
            params["sort"] = "published"
            params["order"] = "desc"
        elif sort_key == "cited":
            params["sort"] = "is-referenced-by-count"
            params["order"] = "desc"
        if adv_active:
            if advanced.title.strip():
                params["query.title"] = advanced.title.strip()
            if advanced.author.strip():
                params["query.author"] = advanced.author.strip()
            if advanced.venue.strip():
                params["query.container-title"] = advanced.venue.strip()
            if advanced.abstract.strip():
                base = params.get("query.bibliographic", "")
                params["query.bibliographic"] = (
                    (base + " " + advanced.abstract.strip()).strip()
                    if base
                    else advanced.abstract.strip()
                )
        filters = []
        if year_from:
            filters.append(f"from-pub-date:{year_from}-01-01")
        if year_to:
            filters.append(f"until-pub-date:{year_to}-12-31")
        if filters:
            params["filter"] = ",".join(filters)

        session = new_session()
        try:
            try:
                resp = session.get(API, params=params, timeout=API_TIMEOUT)
            except requests.RequestException as exc:
                raise SourceError(friendly_error(self.name, exc)) from exc
            if resp.status_code == 429:
                raise SourceError("Crossref 请求过于频繁，请稍后重试。")
            if resp.status_code != 200:
                raise SourceError(f"Crossref 返回异常状态 {resp.status_code}，请稍后重试。")
            try:
                payload = resp.json()
            except ValueError as exc:
                raise SourceError("Crossref 返回了无法解析的数据。") from exc
            items = (((payload or {}).get("message") or {}).get("items")) or []
            if not isinstance(items, list):
                return []
            out: list[Paper] = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                if norm_ws(item.get("type") or "").lower() not in _ALLOWED_TYPES:
                    continue
                p = _parse_item(item)
                if p is None:
                    continue
                if adv_active and not matches_advanced(p, advanced):
                    continue
                out.append(p)
                if len(out) >= int(limit):
                    break
            return out
        finally:
            session.close()
