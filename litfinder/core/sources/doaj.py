"""DOAJ — Directory of Open Access Journals (articles metadata)."""
from __future__ import annotations

import threading
from urllib.parse import quote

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
    safe_int,
)
from .base import Source, StatusCallback

API = "https://doaj.org/api/search/articles/"


def _parse_result(record: dict) -> Paper | None:
    if not isinstance(record, dict):
        return None
    bib = record.get("bibjson") or {}
    if not isinstance(bib, dict):
        return None
    title = clean_markup(bib.get("title") or "")
    if not title:
        return None

    authors: list[Author] = []
    for a in (bib.get("author") or []):
        if not isinstance(a, dict):
            continue
        name = norm_ws(a.get("name") or "")
        if not name:
            continue
        affs = []
        for aff in (a.get("affiliations") or []):
            nm = norm_ws(aff)[:300]
            if nm:
                affs.append(nm)
        authors.append(Author(name=name, affiliations=dedupe(affs)[:5]))

    journal = bib.get("journal") or {}
    if not isinstance(journal, dict):
        journal = {}
    venue = norm_ws(journal.get("title") or "")
    volume = str(journal.get("volume") or "").strip()
    issue = str(journal.get("number") or "").strip()

    year = safe_int(bib.get("year"))
    month = bib.get("month")
    date = make_date(year, month) if year else ""

    doi = ""
    for ident in (bib.get("identifier") or []):
        if isinstance(ident, dict) and str(ident.get("type") or "").lower() == "doi":
            doi = normalize_doi(ident.get("id"))
            if doi:
                break

    url = ""
    pdf_url = ""
    for link in (bib.get("link") or []):
        if not isinstance(link, dict):
            continue
        href = norm_ws(link.get("url") or "")
        if not href:
            continue
        ltype = str(link.get("type") or "").lower()
        ctype = str(link.get("content_type") or "").lower()
        if "pdf" in ctype and not pdf_url:
            pdf_url = href
        if ltype == "fulltext" and not url:
            url = href
    if not url:
        url = (f"https://doi.org/{doi}" if doi else "") or pdf_url
    if not url:
        url = next(
            (norm_ws(l.get("url")) for l in (bib.get("link") or []) if isinstance(l, dict) and l.get("url")),
            "",
        )

    issn = ""
    if isinstance(journal.get("issns"), list) and journal["issns"]:
        issn = str(journal["issns"][0])
    if not issn:
        for ident in (bib.get("identifier") or []):
            if isinstance(ident, dict) and str(ident.get("type") or "").lower() in ("eissn", "pissn", "issn"):
                issn = str(ident.get("id") or "")
                break

    return Paper(
        title=title,
        date=date,
        year=year,
        abstract=clean_abstract(bib.get("abstract")),
        authors=authors,
        venue=venue,
        source="DOAJ",
        doi=doi,
        url=url,
        pdf_url=pdf_url,
        kind="article",
        volume=volume,
        issue=issue,
        issn=issn,
        ids={"doaj": str(record.get("id") or "")} if record.get("id") else {},
    )


class DoajSource(Source):
    id = "doaj"
    name = "DOAJ"
    description = "倾向全学科开放获取期刊（含生医、社科、工程），仅有期刊文章；物理检索可能混入其他学科。"
    homepage = "https://doaj.org"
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
        qparts = [query] if query else []
        if adv_active:
            qparts += [
                advanced.title.strip(),
                advanced.abstract.strip(),
                advanced.author.strip(),
                advanced.venue.strip(),
            ]
        combined = " ".join(p for p in qparts if p).strip()
        if not combined:
            return []
        url = API + quote(combined, safe="")
        params = {"pageSize": max(1, min(int(limit) * (2 if adv_active else 1), 100))}
        # DOAJ can sort by created_date (record added to DOAJ), not by
        # published date; it's the closest supported "newest" ordering.  It has
        # no citation-count sort, so "cited" keeps DOAJ's relevance ordering.
        if str(sort or "relevance").lower() == "latest":
            params["sort"] = "created_date:desc"
        session = new_session()
        try:
            try:
                resp = session.get(url, params=params, timeout=API_TIMEOUT)
            except requests.RequestException as exc:
                raise SourceError(friendly_error(self.name, exc)) from exc
            if resp.status_code == 429:
                raise SourceError("DOAJ 请求过于频繁，请稍后重试。")
            if resp.status_code != 200:
                raise SourceError(f"DOAJ 返回异常状态 {resp.status_code}，请稍后重试。")
            try:
                payload = resp.json()
            except ValueError as exc:
                raise SourceError("DOAJ 返回了无法解析的数据。") from exc
            results = payload.get("results") if isinstance(payload, dict) else None
            if not isinstance(results, list):
                return []
            out: list[Paper] = []
            for rec in results:
                p = _parse_result(rec)
                if p is None:
                    continue
                if year_from and p.year and p.year < year_from:
                    continue
                if year_to and p.year and p.year > year_to:
                    continue
                if adv_active and not matches_advanced(p, advanced):
                    continue
                out.append(p)
                if len(out) >= int(limit):
                    break
            return out
        finally:
            session.close()
