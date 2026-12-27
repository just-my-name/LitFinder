"""Europe PMC — free biomedical & life-science literature REST API."""
from __future__ import annotations

import threading

import requests

from ..advanced import AdvancedQuery, matches_advanced
from ..errors import Cancelled, SourceError
from ..models import Author, Paper
from ..net import API_TIMEOUT, friendly_error, new_session
from ..textutil import clean_abstract, clean_markup, dedupe, norm_ws, normalize_doi, safe_int
from .base import Source, StatusCallback

API = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


def _author_affiliations(a: dict) -> list[str]:
    out: list[str] = []
    details = (a.get("authorAffiliationDetailsList") or {}).get("authorAffiliation") or []
    if isinstance(details, list):
        for item in details:
            if isinstance(item, dict):
                aff = norm_ws(item.get("affiliation") or "")
                if aff:
                    out.append(aff[:300])
    aff = norm_ws(a.get("affiliation") or "")
    if aff:
        out.append(aff[:300])
    return dedupe(out)[:8]


def _parse_result(r: dict) -> Paper | None:
    if not isinstance(r, dict):
        return None
    title = clean_markup(r.get("title") or "").rstrip(".")
    if not title:
        return None
    authors: list[Author] = []
    for a in ((r.get("authorList") or {}).get("author") or []):
        if not isinstance(a, dict):
            continue
        first = norm_ws(a.get("firstName") or "")
        last = norm_ws(a.get("lastName") or "")
        name = norm_ws(f"{first} {last}") if first and last else norm_ws(
            a.get("fullName") or a.get("collectiveName") or last
        )
        if not name:
            continue
        authors.append(Author(name, _author_affiliations(a)))

    journal = ((r.get("journalInfo") or {}).get("journal") or {})
    if not isinstance(journal, dict):
        journal = {}
    venue = norm_ws(journal.get("title") or r.get("journalTitle") or "")
    ji = r.get("journalInfo") or {}
    if not isinstance(ji, dict):
        ji = {}
    volume = str(ji.get("volume") or "").strip()
    issue = str(ji.get("issue") or "").strip()
    pages = norm_ws(r.get("pageInfo") or "")
    issn = str(journal.get("issn") or r.get("journalIssn") or "").strip()

    date = norm_ws(r.get("firstPublicationDate") or r.get("electronicPublicationDate") or "")
    year = safe_int(r.get("pubYear")) or safe_int(date[:4]) or None

    pub_types = []
    for pt in ((r.get("pubTypeList") or {}).get("pubType") or []):
        if isinstance(pt, str):
            pub_types.append(pt.lower())
    kind = "preprint" if any("preprint" in x for x in pub_types) else "article"

    doi = normalize_doi(r.get("doi") or "")
    pmid = str(r.get("pmid") or "").strip()
    pmcid = str(r.get("pmcid") or "").strip()
    rid = str(r.get("id") or "").strip()
    source_db = str(r.get("source") or "").strip()
    url = f"https://doi.org/{doi}" if doi else (
        f"https://europepmc.org/article/{source_db}/{rid}" if rid else ""
    )

    pdf_url = ""
    fts = (r.get("fullTextUrlList") or {}).get("fullTextUrl") or []
    for ft in fts:
        if not isinstance(ft, dict):
            continue
        style = str(ft.get("documentStyle") or "").lower()
        url_i = norm_ws(ft.get("url") or "")
        if url_i and ("pdf" in style or "pdf" in str(ft.get("documentType") or "").lower()):
            pdf_url = url_i
            break

    ids = {}
    if pmid:
        ids["pmid"] = pmid
    if pmcid:
        ids["pmcid"] = pmcid
    if rid:
        ids["europepmc"] = rid

    return Paper(
        title=title,
        date=date,
        year=year,
        abstract=clean_abstract(r.get("abstractText") or ""),
        authors=authors,
        venue=venue,
        source="Europe PMC",
        doi=doi,
        url=url,
        pdf_url=pdf_url,
        cited_by=safe_int(r.get("citedByCount")),
        kind=kind,
        volume=volume,
        issue=issue,
        pages=pages,
        issn=issn,
        ids=ids,
    )


class EuropePmcSource(Source):
    id = "europepmc"
    name = "Europe PMC"
    description = "倾向生物医学/生命科学（含 PubMed/PMC、bioRxiv/medRxiv）；搜物理易混入大量生医结果，非生医检索建议关闭。"
    homepage = "https://europepmc.org"
    default_enabled = False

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
        params = {
            "query": q,
            "format": "json",
            "pageSize": max(1, min(int(limit) * (2 if adv_active else 1), 100)),
            "resultType": "core",
        }
        sort_key = str(sort or "relevance").lower()
        if sort_key == "latest":
            params["sort"] = "P_PDATE_D desc"
        elif sort_key == "cited":
            params["sort"] = "CITED desc"
        session = new_session()
        try:
            try:
                resp = session.get(API, params=params, timeout=API_TIMEOUT)
            except requests.RequestException as exc:
                raise SourceError(friendly_error(self.name, exc)) from exc
            if resp.status_code == 429:
                raise SourceError("Europe PMC 请求过于频繁，请稍后重试。")
            if resp.status_code == 400:
                raise SourceError("Europe PMC 检索式无法理解，请简化关键词后重试。")
            if resp.status_code != 200:
                raise SourceError(f"Europe PMC 返回异常状态 {resp.status_code}，请稍后重试。")
            try:
                payload = resp.json()
            except ValueError as exc:
                raise SourceError("Europe PMC 返回了无法解析的数据。") from exc
            records = (payload.get("resultList") or {}).get("result") if isinstance(payload, dict) else None
            if not isinstance(records, list):
                return []
            out: list[Paper] = []
            for rec in records:
                if cancel_event is not None and cancel_event.is_set():
                    raise Cancelled()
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
