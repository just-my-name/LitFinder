"""Semantic Scholar Graph API — optional, needs a free key in practice."""
from __future__ import annotations

import threading

import requests

from ..advanced import AdvancedQuery, matches_advanced
from ..errors import Cancelled, SourceError
from ..models import Author, Paper
from ..net import API_TIMEOUT, friendly_error, new_session, sleep_cancelled
from ..s2 import normalize_s2_api_key, s2_penalize, s2_retry_delay, s2_wait
from ..textutil import (
    arxiv_id_from_doi,
    clean_abstract,
    dedupe,
    is_anonymous_author,
    make_date,
    norm_ws,
    normalize_doi,
    safe_int,
)
from .base import Source, StatusCallback

API = "https://api.semanticscholar.org/graph/v1/paper/search"
FIELDS = (
    "title,abstract,year,publicationDate,authors.name,authors.affiliations,"
    "venue,externalIds,url,openAccessPdf,citationCount,publicationTypes,journal"
)


def _parse_item(item: dict) -> Paper | None:
    if not isinstance(item, dict):
        return None
    title = norm_ws(item.get("title") or "")
    if not title:
        return None

    authors: list[Author] = []
    for a in (item.get("authors") or []):
        if not isinstance(a, dict):
            continue
        name = norm_ws(a.get("name") or "")
        if not name:
            continue
        affs = [norm_ws(x) for x in (a.get("affiliations") or []) if norm_ws(x)]
        authors.append(Author(name=name, affiliations=dedupe(affs)[:8]))

    ext = item.get("externalIds") or {}
    doi = normalize_doi(ext.get("DOI") if isinstance(ext, dict) else "")
    arxiv_id = str(ext.get("ArXiv") or "") if isinstance(ext, dict) else ""
    if arxiv_id:
        import re
        arxiv_id = re.sub(r"v\d+$", "", arxiv_id)

    oa_pdf = item.get("openAccessPdf") or {}
    pdf_url = ""
    if isinstance(oa_pdf, dict):
        pdf_url = norm_ws(oa_pdf.get("url") or "")

    venue = norm_ws(item.get("venue") or "")
    journal = item.get("journal") or {}
    if not isinstance(journal, dict):
        journal = {}
    if not venue:
        venue = norm_ws(journal.get("name") or "")

    year = safe_int(item.get("year"))
    publication_date = item.get("publicationDate")
    date = norm_ws(publication_date) if publication_date else (make_date(year) if year else "")
    if not year and date[:4].isdigit():
        year = int(date[:4])

    types = item.get("publicationTypes") or []
    lower = [str(t).lower() for t in types if t] if isinstance(types, list) else []
    if "review" in lower:
        kind = "review"
    elif "preprint" in lower:
        kind = "preprint"
    elif "conference" in lower:
        kind = "proceedings"
    else:
        kind = "article"

    url = ""
    if doi:
        url = f"https://doi.org/{doi}"
    elif arxiv_id:
        url = f"https://arxiv.org/abs/{arxiv_id}"
    else:
        url = norm_ws(item.get("url") or "")

    return Paper(
        title=title,
        date=date,
        year=year,
        abstract=clean_abstract(item.get("abstract")),
        authors=authors,
        venue=venue,
        source="Semantic Scholar",
        doi=doi,
        url=url,
        pdf_url=pdf_url,
        oa_url=pdf_url,
        cited_by=safe_int(item.get("citationCount")),
        kind=kind,
        arxiv_id=arxiv_id,
        volume=str(journal.get("volume") or "").strip(),
        pages=str(journal.get("pages") or "").strip(),
        ids={k: str(v) for k, v in ext.items() if v is not None} if isinstance(ext, dict) else {},
    )


class SemanticScholarSource(Source):
    id = "semantic_scholar"
    name = "Semantic Scholar"
    description = "倾向综合全学科（CS/AI 较强）；匿名接口限流严重，建议填免费 Key；物理检索也可能混入其他领域。"
    homepage = "https://www.semanticscholar.org"
    default_enabled = False

    def __init__(self, api_key: str = ""):
        self.api_key = normalize_s2_api_key(api_key)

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
        want = int(limit)
        expand = adv_active or bool(year_from or year_to)
        fetch_limit = max(1, min(want * 2 if expand else want, 100))
        params = {"query": combined, "limit": fetch_limit, "fields": FIELDS}

        session = new_session()
        if self.api_key:
            session.headers["x-api-key"] = self.api_key
        try:
            resp = None
            for attempt in range(4):
                s2_wait(cancel_event)
                try:
                    resp = session.get(API, params=params, timeout=API_TIMEOUT)
                except requests.RequestException as exc:
                    raise SourceError(friendly_error(self.name, exc)) from exc
                if resp.status_code == 429 and attempt < 3 and self.api_key:
                    delay = s2_retry_delay(attempt)
                    if on_status:
                        on_status(f"接口限流（429），{delay:g} 秒后重试…")
                    s2_penalize(delay)
                    continue
                break
            if resp.status_code == 429:
                if self.api_key:
                    raise SourceError("Semantic Scholar 仍被限流（HTTP 429）；已按约 1 次/秒自动间隔，请稍后再试。")
                raise SourceError(
                    "Semantic Scholar 匿名接口限流（HTTP 429）。"
                    "可在「设置」填写免费 API Key 后启用该数据源。"
                )
            if resp.status_code in (401, 403):
                raise SourceError("Semantic Scholar API Key 无效，请在「设置」中检查。")
            if resp.status_code != 200:
                raise SourceError(f"Semantic Scholar 返回异常状态 {resp.status_code}。")
            try:
                payload = resp.json()
            except ValueError as exc:
                raise SourceError("Semantic Scholar 返回了无法解析的数据。") from exc
            items = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(items, list):
                return []
            out: list[Paper] = []
            for item in items:
                p = _parse_item(item)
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
            return out
        finally:
            session.close()
