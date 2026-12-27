"""OpenAlex — broad scholarly index with abstracts, affiliations and citations."""
from __future__ import annotations

import re
import threading

import requests

from ..advanced import AdvancedQuery, matches_advanced
from ..errors import Cancelled, SourceError
from ..models import Author, Paper
from ..net import (
    API_TIMEOUT,
    friendly_error,
    new_session,
    retry_after_seconds,
    sleep_cancelled,
)
from ..textutil import (
    arxiv_id_from_doi,
    clean_abstract,
    clean_markup,
    dedupe,
    is_anonymous_author,
    make_date,
    norm_ws,
    normalize_doi,
    reconstruct_abstract,
    safe_int,
    title_key,
)
from .base import Source, StatusCallback

API = "https://api.openalex.org/works"
SOURCES_API = "https://api.openalex.org/sources"
SELECT = (
    "id,doi,title,display_name,publication_date,publication_year,type,"
    "primary_location,authorships,abstract_inverted_index,cited_by_count,"
    "open_access,ids,biblio"
)

_KIND = {
    "article": "article",
    "preprint": "preprint",
    "review": "review",
    "proceedings-article": "proceedings",
    "book-chapter": "chapter",
    "book": "chapter",
    "dissertation": "chapter",
    "report": "article",
}


def _year_filter(year_from, year_to):
    if year_from and year_to:
        return f"publication_year:{year_from}-{year_to}"
    if year_from:
        return f"publication_year:>{year_from - 1}"
    if year_to:
        return f"publication_year:<{year_to + 1}"
    return ""


_SIMPLE_TERM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")


def _simple_single_term(query: str) -> str:
    """Return the query if it is one plain word (where abstract pooling is safe)."""
    q = (query or "").strip()
    return q if _SIMPLE_TERM_RE.fullmatch(q) else ""


def _merge_abstract_supplement(main: list[Paper], extras: list[Paper], limit: int) -> list[Paper]:
    """Interleave a bounded share of abstract-only hits into a source top-list.

    OpenAlex's default relevance search ranks title hits far above hits that
    only occur in the abstract.  For a single keyword the first N results can
    therefore be all title matches even though thousands of abstract matches
    exist.  Keep the top half of the main list untouched, then alternate the
    remaining main hits with at most limit//4 abstract-only additions; drop
    just enough low-ranked main hits so the source still returns <= limit.
    """
    limit = max(1, int(limit))
    main = list(main)
    extras = list(extras)
    if not main:
        return extras[:limit]
    if not extras:
        return main[:limit]
    take = min(len(extras), max(1, limit // 4))
    extras = extras[:take]
    head = min(len(main), limit // 2)
    rest_budget = max(0, limit - head - take)
    rest = main[head: head + rest_budget]
    out = main[:head]
    i = j = 0
    while i < len(rest) or j < len(extras):
        if i < len(rest) and (j >= len(extras) or (i + j) % 2 == 0):
            out.append(rest[i])
            i += 1
        elif j < len(extras):
            out.append(extras[j])
            j += 1
        else:
            break
    return out[:limit]


def _parse_work(w: dict) -> Paper | None:
    title = clean_markup(w.get("title") or w.get("display_name") or "")
    if not title:
        return None

    doi = normalize_doi(w.get("doi"))
    arxiv_id = arxiv_id_from_doi(doi)

    primary = w.get("primary_location") or {}
    if not isinstance(primary, dict):
        primary = {}
    src = primary.get("source") or {}
    if not isinstance(src, dict):
        src = {}

    venue = norm_ws(src.get("display_name") or "")
    landing = norm_ws(primary.get("landing_page_url") or "")
    pdf_url = norm_ws(primary.get("pdf_url") or "")
    oa = w.get("open_access") or {}
    oa_url = norm_ws(oa.get("oa_url") or "") if isinstance(oa, dict) else ""

    url = landing or (f"https://doi.org/{doi}" if doi else "") or norm_ws(w.get("id") or "")

    authors: list[Author] = []
    for a in (w.get("authorships") or []):
        if not isinstance(a, dict):
            continue
        author = a.get("author") or {}
        display = norm_ws(author.get("display_name") or "") if isinstance(author, dict) else ""
        # OpenAlex sometimes has display_name "Anonymous" after a bad author-entity
        # merge, while the authorship still carries the publisher's original name.
        raw_name = norm_ws(a.get("raw_author_name") or "")
        if (not display or is_anonymous_author(display)) and raw_name and not is_anonymous_author(raw_name):
            name = raw_name
        else:
            name = display or raw_name
        if not name:
            continue
        affs = []
        for inst in (a.get("institutions") or []):
            if isinstance(inst, dict):
                nm = norm_ws(inst.get("display_name") or "")
                if nm:
                    affs.append(nm)
        if not affs:
            for raw in (a.get("raw_affiliation_strings") or []):
                nm = norm_ws(raw)
                if nm:
                    affs.append(nm[:260])
        authors.append(Author(name=name, affiliations=dedupe(affs)[:8]))

    biblio = w.get("biblio") or {}
    if not isinstance(biblio, dict):
        biblio = {}
    volume = str(biblio.get("volume") or "").strip()
    issue = str(biblio.get("issue") or "").strip()
    first = biblio.get("first_page")
    last = biblio.get("last_page")
    if first and last:
        pages = f"{first}-{last}"
    else:
        pages = str(first or last or "").strip()

    year = safe_int(w.get("publication_year"))
    date = make_date(year) if not w.get("publication_date") else norm_ws(w.get("publication_date"))
    if not date and year:
        date = make_date(year)

    issn = norm_ws(src.get("issn_l") or "")
    if not issn:
        issn_list = src.get("issn") or []
        if isinstance(issn_list, list) and issn_list:
            issn = str(issn_list[0])

    ids = {}
    if isinstance(w.get("ids"), dict):
        for k, v in w["ids"].items():
            if v:
                ids[str(k)] = str(v)

    return Paper(
        title=title,
        date=date,
        year=year,
        abstract=clean_abstract(reconstruct_abstract(w.get("abstract_inverted_index"))),
        authors=authors,
        venue=venue,
        source="OpenAlex",
        doi=doi,
        url=url,
        pdf_url=pdf_url,
        oa_url=oa_url,
        cited_by=safe_int(w.get("cited_by_count")),
        kind=_KIND.get(norm_ws(w.get("type") or "").lower(), "article"),
        arxiv_id=arxiv_id,
        volume=volume,
        issue=issue,
        pages=pages,
        issn=issn,
        ids=ids,
    )


class OpenAlexSource(Source):
    id = "openalex"
    name = "OpenAlex"
    description = "倾向综合全学科开放索引，覆盖最广，含摘要、作者单位、被引次数；物理能搜但会混入生医、社科等结果。"
    homepage = "https://openalex.org"
    default_enabled = True

    def __init__(self, api_key: str = ""):
        self.api_key = (api_key or "").strip()

    def _resolve_source_ids(self, venue, session, on_status=None, cancel_event=None) -> list[str]:
        """Resolve a journal/conference name to OpenAlex source IDs.

        OpenAlex has no free-text filter on source.display_name, so advanced
        venue filtering looks the name up on the /sources endpoint first and
        then filters works by primary_location.source.id.
        """
        params = {"search": venue, "per-page": 5, "select": "id,display_name"}
        if self.api_key:
            params["api_key"] = self.api_key
        try:
            resp = None
            for attempt in range(2):
                if cancel_event is not None and cancel_event.is_set():
                    raise Cancelled()
                resp = session.get(SOURCES_API, params=params, timeout=API_TIMEOUT)
                if resp.status_code == 429 and attempt == 0 and not self.api_key:
                    wait = retry_after_seconds(resp) or 12
                    wait = max(1, min(int(wait), 30))
                    if on_status:
                        on_status(f"查询期刊名被限流，{wait} 秒后自动重试…")
                    sleep_cancelled(wait, cancel_event)
                    continue
                break
            if resp is None or resp.status_code != 200:
                return []
            data = resp.json()
            ids: list[str] = []
            for s in (data.get("results") or []):
                sid = str((s or {}).get("id") or "").rsplit("/", 1)[-1]
                if sid.startswith("S"):
                    ids.append(sid)
            return ids
        except (requests.RequestException, ValueError):
            return []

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
        params: dict = {
            "per-page": max(1, min(int(limit), 200)),
            "select": SELECT,
        }
        if query:
            params["search"] = query
        sort_key = str(sort or "relevance").lower()
        if sort_key == "latest":
            params["sort"] = "publication_date:desc"
        elif sort_key == "cited":
            params["sort"] = "cited_by_count:desc"

        filters: list[str] = []
        yf = _year_filter(year_from, year_to)
        if yf:
            filters.append(yf)
        adv_active = bool(advanced is not None and advanced.is_active())
        if adv_active:
            def _v(text: str) -> str:
                return text.replace('"', " ").strip()

            if advanced.title.strip():
                filters.append(f'title.search:"{_v(advanced.title)}"')
            if advanced.abstract.strip():
                filters.append(f'abstract.search:"{_v(advanced.abstract)}"')
            if advanced.author.strip():
                filters.append(f'raw_author_name.search:"{_v(advanced.author)}"')
            if advanced.min_citations is not None:
                filters.append(f"cited_by_count:>{max(0, advanced.min_citations - 1)}")

        session = new_session()
        try:
            if adv_active and advanced.venue.strip():
                source_ids = self._resolve_source_ids(
                    advanced.venue.strip(), session, on_status=on_status, cancel_event=cancel_event
                )
                if source_ids:
                    filters.append(
                        "primary_location.source.id:" + "|".join(source_ids)
                    )
            if filters:
                params["filter"] = ",".join(filters)
            if self.api_key:
                params["api_key"] = self.api_key
            resp = None
            for attempt in range(2):
                if cancel_event is not None and cancel_event.is_set():
                    raise Cancelled()
                try:
                    resp = session.get(API, params=params, timeout=API_TIMEOUT)
                except requests.RequestException as exc:
                    raise SourceError(friendly_error(self.name, exc)) from exc

                if resp.status_code == 429 and attempt == 0 and not self.api_key:
                    wait = retry_after_seconds(resp) or 12
                    wait = max(1, min(int(wait), 30))
                    if on_status:
                        on_status(
                            f"匿名检索被限流，{wait} 秒后自动重试；"
                            "可在「设置」填写免费 API Key 免等待"
                        )
                    sleep_cancelled(wait, cancel_event)
                    continue
                break

            status = resp.status_code
            if status == 429:
                if self.api_key:
                    raise SourceError(
                        "OpenAlex 今日额度已用完或请求过快，请稍后再试。"
                    )
                raise SourceError(
                    "OpenAlex 匿名检索仍然被限流，可稍后重试；"
                    "在「设置」填写免费 API Key 可稳定访问。"
                )
            if status in (401, 403):
                raise SourceError("OpenAlex API Key 无效或已过期，请在「设置」中检查。")
            if status != 200:
                raise SourceError(f"OpenAlex 返回异常状态 {status}，请稍后重试。")

            try:
                data = resp.json()
            except ValueError as exc:
                raise SourceError("OpenAlex 返回了无法解析的数据。") from exc

            results = data.get("results") if isinstance(data, dict) else None
            if not isinstance(results, list):
                return []

            papers: list[Paper] = []
            for w in results:
                if isinstance(w, dict):
                    p = _parse_work(w)
                    if p is not None and (not adv_active or matches_advanced(p, advanced)):
                        papers.append(p)

            # OpenAlex's relevance ranking is strongly title-biased (for a
            # one-word query the top N are often ALL title hits).  Add a small
            # pool of abstract-only matches so abstract hits are not crowded
            # out.  This is optional: any failure here must not harm the main
            # search results.
            if not adv_active and sort_key == "relevance":
                keyword = _simple_single_term(query)
                if keyword:
                    try:
                        extra_filters = list(filters)
                        extra_filters.append(f"abstract.search:{keyword}")
                        extra_params = {
                            "per-page": max(1, min(int(limit), 100)),
                            "select": SELECT,
                            "filter": ",".join(extra_filters),
                        }
                        if self.api_key:
                            extra_params["api_key"] = self.api_key
                        extra_resp = session.get(API, params=extra_params, timeout=API_TIMEOUT)
                        if extra_resp.status_code == 200:
                            extra_data = extra_resp.json()
                            extra_results = (
                                extra_data.get("results") if isinstance(extra_data, dict) else None
                            )
                            if isinstance(extra_results, list):
                                known_ids = {
                                    w.get("id") for w in results if isinstance(w, dict) and w.get("id")
                                }
                                known_dois = {p.doi.casefold() for p in papers if p.doi}
                                known_titles = {title_key(p.title) for p in papers}
                                kw_low = keyword.casefold()
                                extras: list[Paper] = []
                                for w in extra_results:
                                    if not isinstance(w, dict) or w.get("id") in known_ids:
                                        continue
                                    p = _parse_work(w)
                                    if p is None:
                                        continue
                                    if (p.doi and p.doi.casefold() in known_dois) or (
                                        title_key(p.title) in known_titles
                                    ):
                                        continue
                                    # specifically abstract-only: title lacks the word,
                                    # abstract really contains it
                                    if kw_low in p.title.casefold():
                                        continue
                                    if kw_low not in p.abstract.casefold():
                                        continue
                                    extras.append(p)
                                    known_ids.add(w.get("id"))
                                    if p.doi:
                                        known_dois.add(p.doi.casefold())
                                    known_titles.add(title_key(p.title))
                                papers = _merge_abstract_supplement(papers, extras, int(limit))
                    except Exception:
                        pass  # optional enrichment only — keep the main results
            return papers
        finally:
            session.close()
