"""HAL — free open archive (French/EU multidisciplinary deposits)."""
from __future__ import annotations

import threading

import requests

from ..advanced import AdvancedQuery, matches_advanced
from ..errors import Cancelled, SourceError
from ..models import Author, Paper
from ..net import API_TIMEOUT, friendly_error, new_session
from ..textutil import clean_abstract, clean_markup, norm_ws, normalize_doi, safe_int
from .base import Source, StatusCallback

API = "https://api.archives-ouvertes.fr/search/"
FIELDS = (
    "title_s,abstract_s,authFullName_s,authAffiliation_s,authIdHasStructure,"
    "producedDateY_i,producedDate_tdate,doiId_s,uri_s,docType_s,"
    "journalTitle_s,volume_s,issue_s,page_s,issn_s,openAccess_bool,fileMain_s"
)
_KIND = {"ART": "article", "COUV": "chapter", "COMM": "proceedings",
         "THESE": "chapter", "HDR": "chapter", "OUV": "chapter"}


def _first(value):
    if isinstance(value, list):
        return value[0] if value else ""
    return value or ""


def _parse_doc(doc: dict) -> Paper | None:
    if not isinstance(doc, dict):
        return None
    title = clean_markup(_first(doc.get("title_s")))
    if not title:
        return None
    names = doc.get("authFullName_s") or []
    if isinstance(names, str):
        names = [names]
    authors = []
    for n in names:
        nm = norm_ws(n or "")
        if nm:
            authors.append(Author(nm))

    date = norm_ws(str(doc.get("producedDate_tdate") or doc.get("producedDateY_i") or ""))
    if "T" in date:
        date = date.split("T", 1)[0]
    year = safe_int(doc.get("producedDateY_i")) or safe_int(date[:4]) or None
    doi = normalize_doi(_first(doc.get("doiId_s")))
    url = norm_ws(_first(doc.get("uri_s")))
    pdf = norm_ws(_first(doc.get("fileMain_s")))
    if not url and doi:
        url = "https://doi.org/" + doi
    dtype = str(_first(doc.get("docType_s")) or "").upper()
    return Paper(
        title=title,
        date=date,
        year=year,
        abstract=clean_abstract(_first(doc.get("abstract_s"))),
        authors=authors,
        venue=norm_ws(_first(doc.get("journalTitle_s"))) or "HAL",
        source="HAL",
        doi=doi,
        url=url,
        pdf_url=pdf,
        kind=_KIND.get(dtype, "article"),
        volume=str(_first(doc.get("volume_s")) or "").strip(),
        issue=str(_first(doc.get("issue_s")) or "").strip(),
        pages=norm_ws(str(_first(doc.get("page_s")) or "")),
        issn=str(_first(doc.get("issn_s")) or "").strip(),
        ids={"hal": url} if url else {},
    )


class HalSource(Source):
    id = "hal"
    name = "HAL"
    description = "倾向法国/欧陆多学科开放档案（物理、数学、CS、人文社科都有）；非欧洲/法语需求重复可能多，按需开启。"
    homepage = "https://hal.science"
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
            "q": q,
            "rows": max(1, min(int(limit) * (2 if adv_active else 1), 100)),
            "fl": FIELDS,
            "wt": "json",
        }
        # HAL exposes no citation-count sort; "cited" falls back to relevance
        # like DOAJ does.
        if str(sort or "relevance").lower() == "latest":
            params["sort"] = "producedDateY_i desc"
        session = new_session()
        try:
            try:
                resp = session.get(API, params=params, timeout=API_TIMEOUT)
            except requests.RequestException as exc:
                raise SourceError(friendly_error(self.name, exc)) from exc
            if resp.status_code == 429:
                raise SourceError("HAL 请求过于频繁，请稍后重试。")
            if resp.status_code != 200:
                raise SourceError(f"HAL 返回异常状态 {resp.status_code}，请稍后重试。")
            try:
                payload = resp.json()
            except ValueError as exc:
                raise SourceError("HAL 返回了无法解析的数据。") from exc
            docs = (payload.get("response") or {}).get("docs") if isinstance(payload, dict) else None
            if not isinstance(docs, list):
                return []
            out: list[Paper] = []
            for doc in docs:
                if cancel_event is not None and cancel_event.is_set():
                    raise Cancelled()
                p = _parse_doc(doc)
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
