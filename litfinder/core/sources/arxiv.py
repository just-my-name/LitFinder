"""arXiv — physics / quant-ph / cond-mat preprints via the official API."""
from __future__ import annotations

import re
import threading
import time
import xml.etree.ElementTree as ET

import requests

from ..advanced import AdvancedQuery, matches_advanced
from ..errors import Cancelled, SourceError
from ..models import Author, Paper
from ..net import API_TIMEOUT, friendly_error, new_session, sleep_cancelled
from ..textutil import clean_markup, make_date, norm_ws, normalize_doi
from .base import Source, StatusCallback

API = "https://export.arxiv.org/api/query"
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"

# arXiv's API usage guidance asks for roughly 3 seconds between calls.
_GATE = threading.Lock()
_LAST_CALL = [0.0]
_MIN_INTERVAL = 3.0


def build_arxiv_query(query: str) -> str:
    q = (query or "").strip()
    if not q:
        return ""
    if re.search(r"\b(?:all|ti|au|abs|cat|co|jr|rn|id):", q) or re.search(
        r"\b(?:AND|OR|ANDNOT)\b", q
    ):
        return q
    parts: list[str] = []
    for phrase, word in re.findall(r'"([^"]+)"|(\S+)', q):
        term = (phrase or word).strip()
        if not term:
            continue
        if phrase or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", term):
            clean = term.replace('"', " ")
            parts.append(f'all:"{clean}"')
        else:
            parts.append(f"all:{term}")
    return " AND ".join(parts)


def _date_from_iso(value: str) -> str:
    s = norm_ws(value)
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return make_date(s[:4]) if s[:4].isdigit() else ""


def _parse_entry(entry: ET.Element) -> Paper | None:
    title = norm_ws(entry.findtext(ATOM + "title") or "")
    if not title:
        return None
    summary = norm_ws(entry.findtext(ATOM + "summary") or "")
    abstract = clean_markup(summary)

    authors = []
    for a in entry.findall(ATOM + "author"):
        name = norm_ws(a.findtext(ATOM + "name") or "")
        if name:
            authors.append(Author(name=name))

    entry_id = norm_ws(entry.findtext(ATOM + "id") or "")
    arxiv_id = ""
    m = re.search(r"/abs/(.+)$", entry_id)
    if m:
        arxiv_id = re.sub(r"v\d+$", "", m.group(1).strip())
    else:
        alt = entry.findtext(ATOM + "id") or ""
        if alt:
            arxiv_id = re.sub(r"v\d+$", "", alt.rsplit("/", 1)[-1])

    abs_url = f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else entry_id.replace("http://", "https://")
    pdf_url = ""
    for link in entry.findall(ATOM + "link"):
        href = norm_ws(link.attrib.get("href") or "")
        if not href:
            continue
        if link.attrib.get("title") == "pdf":
            pdf_url = href.replace("http://", "https://")
        elif link.attrib.get("rel") == "alternate" and not abs_url:
            abs_url = href
    if not pdf_url and arxiv_id:
        pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

    doi = normalize_doi(entry.findtext(ARXIV + "doi") or "")
    journal_ref = norm_ws(entry.findtext(ARXIV + "journal_ref") or "")
    cat_el = entry.find(ARXIV + "primary_category")
    category = norm_ws(cat_el.attrib.get("term") or "") if cat_el is not None else ""
    venue = journal_ref or (f"arXiv · {category}" if category else "arXiv")

    published = _date_from_iso(entry.findtext(ATOM + "published") or "")
    updated = _date_from_iso(entry.findtext(ATOM + "updated") or "")
    date = published or updated

    return Paper(
        title=clean_markup(title),
        date=date,
        year=int(date[:4]) if date[:4].isdigit() else None,
        abstract=abstract,
        authors=authors,
        venue=venue,
        source="arXiv",
        doi=doi,
        url=abs_url,
        pdf_url=pdf_url,
        kind="article" if journal_ref else "preprint",
        arxiv_id=arxiv_id,
    )


class ArxivSource(Source):
    id = "arxiv"
    name = "arXiv"
    description = "倾向物理/数学/CS/量化生物预印本，物理类（quant-ph、cond-mat、physics）最集中；物理检索首选。"
    homepage = "https://arxiv.org"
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
        adv_active = bool(advanced is not None and advanced.is_active())
        parts: list[str] = []
        if query:
            q = build_arxiv_query(query)
            if q:
                parts.append(f"({q})")
        if adv_active:
            def _v(text: str) -> str:
                return text.replace('"', " ").strip()

            if advanced.title.strip():
                parts.append(f'ti:"{_v(advanced.title)}"')
            if advanced.abstract.strip():
                parts.append(f'abs:"{_v(advanced.abstract)}"')
            if advanced.author.strip():
                parts.append(f'au:"{_v(advanced.author)}"')
            if advanced.venue.strip():
                parts.append(f'all:"{_v(advanced.venue)}"')
        search_query = " AND ".join(parts)
        if not search_query:
            return []
        fetch_n = int(limit) * 2 if adv_active else int(limit)
        # arXiv has no citation counts: "cited" falls back to relevance and
        # the merged UI sort will rank these records by whatever data they have.
        arxiv_sort = "submittedDate" if str(sort or "relevance").lower() == "latest" else "relevance"
        params = {
            "search_query": search_query,
            "start": 0,
            "max_results": max(1, min(fetch_n, 200)),
            "sortBy": arxiv_sort,
            "sortOrder": "descending",
        }

        session = new_session()
        try:
            with _GATE:
                wait = _MIN_INTERVAL - (time.monotonic() - _LAST_CALL[0])
                if wait > 0:
                    sleep_cancelled(wait, cancel_event)
                if cancel_event is not None and cancel_event.is_set():
                    raise Cancelled()
                try:
                    resp = session.get(API, params=params, timeout=API_TIMEOUT)
                except requests.RequestException as exc:
                    raise SourceError(friendly_error(self.name, exc)) from exc
                finally:
                    _LAST_CALL[0] = time.monotonic()

            if resp.status_code == 429:
                raise SourceError("arXiv 请求过于频繁，请稍等片刻再试。")
            if resp.status_code != 200:
                raise SourceError(f"arXiv 返回异常状态 {resp.status_code}，请稍后重试。")

            try:
                root = ET.fromstring(resp.content)
            except ET.ParseError as exc:
                raise SourceError("arXiv 返回了无法解析的数据。") from exc

            entries = root.findall(ATOM + "entry")
            papers: list[Paper] = []
            for entry in entries:
                if cancel_event is not None and cancel_event.is_set():
                    raise Cancelled()
                p = _parse_entry(entry)
                if p is None:
                    continue
                # arXiv returns a synthetic "Error" entry for bad queries.
                if p.title.lower() == "error":
                    raise SourceError("arXiv 拒绝了检索式，请简化关键词后重试。")
                if year_from or year_to:
                    y = p.year or 0
                    if year_from and y and y < year_from:
                        continue
                    if year_to and y and y > year_to:
                        continue
                if adv_active and not matches_advanced(p, advanced):
                    continue
                papers.append(p)
                if len(papers) >= int(limit):
                    break
            return papers
        finally:
            session.close()
