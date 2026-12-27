"""DataCite — free DOI metadata index (preprints, data, software, articles)."""
from __future__ import annotations

import re
import threading

import requests

from ..advanced import AdvancedQuery, matches_advanced
from ..errors import Cancelled, SourceError
from ..models import Author, Paper
from ..net import API_TIMEOUT, friendly_error, new_session
from ..textutil import clean_abstract, clean_markup, dedupe, norm_ws, normalize_doi, safe_int
from .base import Source, StatusCallback

API = "https://api.datacite.org/dois"
_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _date_from_attrs(a: dict) -> str:
    for key in ("published", "registered", "created"):
        m = _DATE_RE.search(str(a.get(key) or ""))
        if m:
            return m.group(1)
    for d in (a.get("dates") or []):
        if isinstance(d, dict) and d.get("date"):
            m = _DATE_RE.search(str(d["date"]))
            if m:
                return m.group(1)
    return ""


def _parse_doi_record(record: dict) -> Paper | None:
    if not isinstance(record, dict):
        return None
    a = record.get("attributes") or {}
    if not isinstance(a, dict):
        return None
    titles = a.get("titles") or []
    title = ""
    for t in titles:
        if isinstance(t, dict) and t.get("title"):
            title = clean_markup(t["title"])
            if title:
                break
    if not title:
        return None

    authors: list[Author] = []
    for c in (a.get("creators") or []):
        if not isinstance(c, dict):
            continue
        given = norm_ws(c.get("givenName") or "")
        family = norm_ws(c.get("familyName") or "")
        name = norm_ws(f"{given} {family}") if given or family else norm_ws(c.get("name") or "")
        if not name:
            continue
        affs = []
        for aff in (c.get("affiliation") or []):
            value = aff.get("name") if isinstance(aff, dict) else aff
            nm = norm_ws(value or "")
            if nm:
                affs.append(nm[:300])
        authors.append(Author(name, dedupe(affs)[:8]))

    abstract = ""
    for desc in (a.get("descriptions") or []):
        if isinstance(desc, dict) and desc.get("description"):
            dtype = str(desc.get("descriptionType") or "").lower()
            if dtype in ("abstract", "") or not abstract:
                abstract = clean_abstract(desc["description"])
                if dtype == "abstract":
                    break

    types = a.get("types") or {}
    general = str((types or {}).get("resourceTypeGeneral") or "").lower() \
        if isinstance(types, dict) else ""
    kind = "preprint" if general == "preprint" else "article"
    container = a.get("container") or {}
    venue = ""
    if isinstance(container, dict):
        venue = norm_ws(container.get("title") or "")
    if not venue:
        venue = norm_ws(a.get("publisher") or "")

    date = _date_from_attrs(a)
    year = safe_int(a.get("publicationYear")) or safe_int(date[:4]) or None
    doi = normalize_doi(a.get("doi") or record.get("id") or "")
    url = norm_ws(a.get("url") or "")
    if not url and doi:
        url = "https://doi.org/" + doi
    pdf_url = ""
    content_url = norm_ws(a.get("contentUrl") or "")
    if "pdf" in content_url.lower():
        pdf_url = content_url

    return Paper(
        title=title,
        date=date,
        year=year,
        abstract=abstract,
        authors=authors,
        venue=venue,
        source="DataCite",
        doi=doi,
        url=url,
        pdf_url=pdf_url,
        cited_by=safe_int(a.get("citationCount")),
        kind=kind,
        ids={"datacite": str(record.get("id") or doi)} if (record.get("id") or doi) else {},
    )


class DataCiteSource(Source):
    id = "datacite"
    name = "DataCite"
    description = "倾向研究数据/软件/预印本等 DataCite DOI，学科杂（含 arXiv 镜像）；非专门物理源，按需开启。"
    homepage = "https://datacite.org"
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
            "page[size]": max(1, min(int(limit) * (2 if adv_active else 1), 100)),
            "page[number]": 1,
        }
        sort_key = str(sort or "relevance").lower()
        if sort_key == "latest":
            params["sort"] = "-created"
        elif sort_key == "cited":
            params["sort"] = "-citationCount"
        session = new_session()
        try:
            try:
                resp = session.get(API, params=params, timeout=API_TIMEOUT)
                if resp.status_code == 400 and "sort" in params:
                    # If a sort field is not accepted by a DataCite deployment,
                    # retry relevance rather than turning the whole search into
                    # an error.
                    params.pop("sort", None)
                    resp = session.get(API, params=params, timeout=API_TIMEOUT)
            except requests.RequestException as exc:
                raise SourceError(friendly_error(self.name, exc)) from exc
            if resp.status_code == 429:
                raise SourceError("DataCite 请求过于频繁，请稍后重试。")
            if resp.status_code != 200:
                raise SourceError(f"DataCite 返回异常状态 {resp.status_code}，请稍后重试。")
            try:
                payload = resp.json()
            except ValueError as exc:
                raise SourceError("DataCite 返回了无法解析的数据。") from exc
            records = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(records, list):
                return []
            out: list[Paper] = []
            for rec in records:
                if cancel_event is not None and cancel_event.is_set():
                    raise Cancelled()
                p = _parse_doi_record(rec)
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
