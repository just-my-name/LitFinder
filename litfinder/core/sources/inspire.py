"""INSPIRE-HEP — free high-energy physics literature API."""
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
    norm_ws,
    normalize_doi,
    safe_int,
)
from .base import Source, StatusCallback

API = "https://inspirehep.net/api/literature"
# The literature endpoint is very verbose (size=100 can be ~9 MB).  Ask for
# only the fields the parser needs and use small pages: limit=100 then takes
# two ~50-record pages a few seconds each instead of a single huge response.
FIELDS = (
    "titles,authors.full_name,authors.raw_affiliations,abstracts,"
    "arxiv_eprints,dois,publication_info,citation_count,earliest_date,"
    "document_type,control_number"
)
MAX_PAGE_SIZE = 25


def _aff_list(raw) -> list[str]:
    out: list[str] = []
    if isinstance(raw, list):
        for aff in raw:
            value = aff.get("value") if isinstance(aff, dict) else aff
            nm = norm_ws(value or "")
            if nm:
                out.append(nm[:300])
    elif isinstance(raw, str):
        nm = norm_ws(raw)
        if nm:
            out.append(nm[:300])
    return dedupe(out)[:8]


def _parse_record(record: dict) -> Paper | None:
    if not isinstance(record, dict):
        return None
    md = record.get("metadata") or {}
    if not isinstance(md, dict):
        return None
    titles = md.get("titles") or []
    title = ""
    for t in titles:
        if isinstance(t, dict) and t.get("title"):
            title = clean_markup(t["title"])
            if title:
                break
    if not title:
        return None

    authors: list[Author] = []
    for a in (md.get("authors") or []):
        if not isinstance(a, dict):
            continue
        name = norm_ws(a.get("full_name") or "")
        if not name:
            first = norm_ws(a.get("first_name") or "")
            last = norm_ws(a.get("last_name") or "")
            name = norm_ws(f"{first} {last}")
        if not name:
            continue
        affs = _aff_list(a.get("raw_affiliations") or a.get("affiliations"))
        authors.append(Author(name, affs))

    abstract = ""
    abstracts = md.get("abstracts") or []
    if isinstance(abstracts, list):
        for ab in abstracts:
            if isinstance(ab, dict) and ab.get("value"):
                abstract = clean_abstract(ab["value"])
                if abstract:
                    break

    doi = ""
    for d in (md.get("dois") or []):
        if isinstance(d, dict):
            doi = normalize_doi(d.get("value"))
        elif isinstance(d, str):
            doi = normalize_doi(d)
        if doi:
            break

    arxiv_id = ""
    for ep in (md.get("arxiv_eprints") or []):
        if isinstance(ep, dict) and ep.get("value"):
            arxiv_id = norm_ws(ep["value"])
            break

    info: dict = {}
    infos = md.get("publication_info") or []
    if isinstance(infos, list) and infos and isinstance(infos[0], dict):
        info = infos[0]
    venue = norm_ws(info.get("journal_title") or info.get("journal_title_abbrev") or "")
    volume = str(info.get("journal_volume") or info.get("volume") or "").strip()
    pages = str(info.get("artid") or "").strip()
    if not pages:
        p1 = str(info.get("page_start") or "").strip()
        p2 = str(info.get("page_end") or "").strip()
        pages = f"{p1}-{p2}" if p1 and p2 and p1 != p2 else p1
    if not venue and arxiv_id:
        cats = []
        for ep in (md.get("arxiv_eprints") or []):
            if isinstance(ep, dict) and ep.get("categories"):
                cats = list(ep["categories"])
                break
        venue = "arXiv" + (" · " + ", ".join(cats) if cats else "")

    date = norm_ws(md.get("earliest_date") or "")
    year = safe_int(date[:4]) or None
    if not date and md.get("preprint_date"):
        date = norm_ws(md.get("preprint_date") or "")

    kind = "article" if info else "preprint"
    doc_types = [str(x).lower() for x in (md.get("document_type") or [])]
    if any("thesis" in x for x in doc_types):
        kind = "chapter"

    rec_id = str(record.get("id") or md.get("control_number") or "")
    url = f"https://doi.org/{doi}" if doi else (
        f"https://inspirehep.net/literature/{rec_id}" if rec_id else ""
    )
    ids = {}
    if rec_id:
        ids["inspire"] = rec_id
    if arxiv_id:
        ids["arxiv"] = arxiv_id

    return Paper(
        title=title,
        date=date,
        year=year,
        abstract=abstract,
        authors=authors,
        venue=venue,
        source="INSPIRE-HEP",
        doi=doi,
        url=url,
        cited_by=safe_int(md.get("citation_count")),
        kind=kind,
        volume=volume,
        pages=pages,
        arxiv_id=arxiv_id,
        ids=ids,
    )


class InspireSource(Source):
    id = "inspire"
    name = "INSPIRE-HEP"
    description = "倾向高能物理/理论物理（INSPIRE-HEP）：作者单位、被引数、arXiv 预印本；物理检索首选，免 Key。"
    homepage = "https://inspirehep.net"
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
        parts = [query] if query else []
        if adv_active:
            parts += [
                advanced.title.strip(),
                advanced.abstract.strip(),
                advanced.author.strip(),
                advanced.venue.strip(),
            ]
        q = " ".join(p for p in parts if p).strip()
        if not q:
            return []
        want = max(1, int(limit))
        fetch_target = max(1, min(want * (2 if adv_active else 1), 100))
        page_size = max(1, min(fetch_target, MAX_PAGE_SIZE))
        params = {"q": q, "size": page_size, "fields": FIELDS}
        sort_key = str(sort or "relevance").lower()
        if sort_key == "latest":
            params["sort"] = "mostrecent"
        elif sort_key == "cited":
            params["sort"] = "mostcited"
        session = new_session()
        try:
            out: list[Paper] = []
            page = 1
            fetched = 0
            while len(out) < want and fetched < fetch_target:
                params["page"] = page
                try:
                    resp = session.get(API, params=params, timeout=API_TIMEOUT)
                except requests.RequestException as exc:
                    raise SourceError(friendly_error(self.name, exc)) from exc
                if resp.status_code == 429:
                    raise SourceError("INSPIRE-HEP 请求过于频繁，请稍后重试。")
                if resp.status_code == 400:
                    raise SourceError("INSPIRE-HEP 检索式无法理解，请简化关键词后重试。")
                if resp.status_code != 200:
                    raise SourceError(f"INSPIRE-HEP 返回异常状态 {resp.status_code}，请稍后重试。")
                try:
                    payload = resp.json()
                except ValueError as exc:
                    raise SourceError("INSPIRE-HEP 返回了无法解析的数据。") from exc
                hits = (payload.get("hits") or {}).get("hits") if isinstance(payload, dict) else None
                if not isinstance(hits, list) or not hits:
                    break
                fetched += len(hits)
                for record in hits:
                    if cancel_event is not None and cancel_event.is_set():
                        raise Cancelled()
                    p = _parse_record(record)
                    if p is None:
                        continue
                    if year_from and p.year and p.year < year_from:
                        continue
                    if year_to and p.year and p.year > year_to:
                        continue
                    if adv_active and not matches_advanced(p, advanced):
                        continue
                    out.append(p)
                    if len(out) >= want:
                        break
                if len(hits) < page_size:
                    break
                page += 1
            return out
        finally:
            session.close()
