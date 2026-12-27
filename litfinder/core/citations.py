"""Look up the works that cite a given paper (OpenAlex, official API)."""
from __future__ import annotations

import re
import threading
import time
from urllib.parse import quote

import requests

from .aggregate import merge_results, sort_papers
from .models import Paper
from .net import API_TIMEOUT, new_session
from .s2 import normalize_s2_api_key, s2_penalize, s2_retry_delay, s2_wait
from .sources.crossref import _parse_item as _parse_crossref_item
from .sources.openalex import _parse_work
from .sources.semantic_scholar import _parse_item as _parse_s2_item
from .textutil import normalize_doi

WORKS_API = "https://api.openalex.org/works"
# Lighter field list for citation lists (no abstract -> much less memory for "fetch all").
CITATION_SELECT = (
    "id,doi,title,display_name,publication_date,publication_year,type,"
    "primary_location,authorships,cited_by_count,biblio"
)
MAX_PAGES = 100  # safety shield; 100 * 200 = 20,000 citing works


def _extract_work_id(value) -> str:
    m = re.search(r"(W\d+)\s*$", str(value or "").strip())
    return m.group(1) if m else ""


def _get(session, url, params, on_status=None):
    """GET with one polite retry when OpenAlex anonymous search is throttled."""
    resp = None
    for attempt in range(2):
        resp = session.get(url, params=params, timeout=API_TIMEOUT)
        if resp.status_code == 429 and attempt == 0:
            try:
                wait = int(resp.json().get("retryAfter", 12))
            except Exception:
                wait = 12
            wait = max(1, min(wait, 30))
            if on_status:
                on_status(f"OpenAlex 匿名接口限流，{wait} 秒后自动重试…")
            time.sleep(wait + 1)
            continue
        break
    return resp


def _error_for_status(resp, on_status) -> str:
    """Return a user-facing error message for an unexpected response, else ''."""
    if resp is None:
        return "被引查询没有返回结果，请稍后重试。"
    if resp.status_code == 429:
        return "OpenAlex 匿名接口被限流。请稍后重试，或在「设置」中填写免费 API Key。"
    if resp.status_code in (401, 403):
        try:
            body = resp.json().get("message") or resp.json().get("error") or ""
        except Exception:
            body = (resp.text or "").strip()[:160]
        return (
            "OpenAlex 拒绝了请求（需要有效的 API Key 或验证 Key）："
            + (body or f"HTTP {resp.status_code}")
        )
    if resp.status_code != 200:
        return f"OpenAlex 返回异常状态 {resp.status_code}，请稍后重试。"
    return ""


def _resolve_work_id(session, paper: Paper, api_key: str, on_status=None):
    """Return (openalex_work_id, error_message)."""
    wid = _extract_work_id((paper.ids or {}).get("openalex"))
    if wid:
        return wid, ""
    if not paper.doi:
        return "", "该文献缺少 DOI / OpenAlex 标识，无法查询被引情况。"
    if on_status:
        on_status("正在通过 DOI 定位 OpenAlex 记录…")
    url = f"https://api.openalex.org/works/https://doi.org/{paper.doi}"
    params = {"select": "id,cited_by_count"}
    if api_key:
        params["api_key"] = api_key
    try:
        resp = _get(session, url, params, on_status)
    except requests.RequestException as exc:
        return "", f"OpenAlex 连接失败：{exc}"
    if resp is not None and resp.status_code == 404:
        return "", "OpenAlex 未收录该文献，暂时无法查询被引情况。"
    err = _error_for_status(resp, on_status)
    if err:
        return "", err
    try:
        wid = _extract_work_id(resp.json().get("id"))
    except ValueError:
        wid = ""
    if not wid:
        return "", "OpenAlex 未返回有效的文献 ID。"
    return wid, ""


def _parse_works(works) -> list[Paper]:
    out: list[Paper] = []
    for w in works or []:
        if isinstance(w, dict):
            p = _parse_work(w)
            if p is not None:
                out.append(p)
    return out


def fetch_citations(paper: Paper, api_key: str = "", limit: int = 25, on_status=None) -> dict:
    """Return the latest N citing works: {"ok","message","total","papers","truncated"}."""
    api_key = normalize_s2_api_key(api_key)
    limit = max(1, min(int(limit), 200))
    result = {"ok": False, "message": "", "total": 0, "papers": [], "truncated": False}
    session = new_session()
    try:
        wid, err = _resolve_work_id(session, paper, api_key, on_status)
        if err:
            result["message"] = err
            return result

        if on_status:
            on_status("正在查询被引文献…")
        params = {
            "filter": f"cites:{wid}",
            "per-page": limit,
            "select": CITATION_SELECT,
            "sort": "publication_date:desc",
        }
        if api_key:
            params["api_key"] = api_key
        try:
            resp = _get(session, WORKS_API, params, on_status)
        except requests.RequestException as exc:
            result["message"] = f"OpenAlex 连接失败：{exc}"
            return result
        err = _error_for_status(resp, on_status)
        if err:
            result["message"] = err
            return result
        try:
            payload = resp.json()
        except ValueError:
            result["message"] = "OpenAlex 返回了无法解析的数据。"
            return result

        meta = payload.get("meta") or {}
        try:
            total = int(meta.get("count"))
        except (TypeError, ValueError):
            total = 0
        citing = _parse_works(payload.get("results"))
        result.update(
            ok=True,
            message="" if total else "OpenAlex 暂未收录该文献的被引记录（可能尚无被引或尚未索引）。",
            total=total,
            papers=citing,
            truncated=total > len(citing),
        )
        return result
    except Exception as exc:
        result["message"] = f"查询被引信息失败：{type(exc).__name__}: {exc}"
        return result
    finally:
        session.close()


def fetch_all_citations(paper: Paper, api_key: str = "", on_status=None) -> dict:
    """Fetch every citing work via OpenAlex cursor pagination (200 per page)."""
    api_key = (api_key or "").strip()
    result = {"ok": False, "message": "", "total": 0, "papers": [], "truncated": False}
    session = new_session()
    try:
        wid, err = _resolve_work_id(session, paper, api_key, on_status)
        if err:
            result["message"] = err
            return result

        use_cursor = bool(api_key)
        params = {
            "filter": f"cites:{wid}",
            "per-page": 200,
            "select": CITATION_SELECT,
            "sort": "publication_date:desc",
        }
        if use_cursor:
            params["cursor"] = "*"
        else:
            # Anonymous OpenAlex allows page-based paging over the first 10,000
            # results; cursor paging past page 1 requires a free API key.
            params["page"] = 1
        if api_key:
            params["api_key"] = api_key

        all_papers: list[Paper] = []
        total = 0
        pages = 0
        seen_ids: set[str] = set()
        limit_pages = MAX_PAGES if use_cursor else 50  # 50 * 200 = first 10,000
        while pages < limit_pages:
            pages += 1
            try:
                resp = _get(session, WORKS_API, params, on_status)
            except requests.RequestException as exc:
                result["message"] = f"OpenAlex 连接失败：{exc}"
                result["total"] = total
                result["papers"] = all_papers
                return result
            err = _error_for_status(resp, on_status)
            if err:
                result["message"] = err
                result["total"] = total
                result["papers"] = all_papers
                return result
            try:
                payload = resp.json()
            except ValueError:
                result["message"] = "OpenAlex 返回了无法解析的数据。"
                result["total"] = total
                result["papers"] = all_papers
                return result

            meta = payload.get("meta") or {}
            try:
                total = int(meta.get("count"))
            except (TypeError, ValueError):
                total = 0
            batch = payload.get("results") or []
            for p in _parse_works(batch):
                key = _extract_work_id((p.ids or {}).get("openalex")) or p.doi or p.title
                if key and key in seen_ids:
                    continue
                if key:
                    seen_ids.add(key)
                all_papers.append(p)
            if on_status:
                on_status(f"正在抓取全部被引文献：已获取 {len(all_papers)} / {total}")

            if not batch or len(all_papers) >= total > 0:
                break
            if use_cursor:
                next_cursor = meta.get("next_cursor")
                if not next_cursor:
                    break
                params["cursor"] = next_cursor
            else:
                if len(batch) < 200:
                    break
                params["page"] = int(params.get("page", 1)) + 1

        result.update(
            ok=True,
            message="" if total else "OpenAlex 暂未收录该文献的被引记录（可能尚无被引或尚未索引）。",
            total=total,
            papers=all_papers,
            truncated=(len(all_papers) < total),
        )
        if result["truncated"] and not result["message"]:
            if not use_cursor and total > 10000:
                result["message"] = (
                    f"已获取 {len(all_papers)} / {total} 条；OpenAlex 匿名接口最多只能翻到前 10000 条，"
                    "请在「设置」中填写免费 API Key 后重试以抓取全部。"
                )
            else:
                result["message"] = f"仅获取到 {len(all_papers)} / {total} 条（达到分页安全上限）。"
        return result
    except Exception as exc:
        result["message"] = f"查询被引信息失败：{type(exc).__name__}: {exc}"
        return result
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Additional citation sources: Semantic Scholar and OpenCitations (COCI)
# ---------------------------------------------------------------------------

S2_CITATIONS = "https://api.semanticscholar.org/graph/v1/paper/{pid}/citations"
S2_CIT_FIELDS = (
    "title,year,publicationDate,authors,venue,externalIds,url,"
    "openAccessPdf,citationCount,publicationTypes,journal"
)
COCI_API = "https://opencitations.net/index/coci/api/v1/citations/"
CROSSREF_BATCH_SELECT = (
    "DOI,title,author,container-title,published,issued,type,URL,"
    "is-referenced-by-count,volume,issue,page,ISSN"
)


def _s2_paper_id(paper: Paper) -> str:
    doi = normalize_doi(paper.doi)
    if doi:
        return "DOI:" + doi
    if paper.arxiv_id:
        return "ARXIV:" + paper.arxiv_id.strip()
    ids = paper.ids or {}
    for key in ("paperId", "CorpusId", "corpusid"):
        val = ids.get(key)
        if val:
            if str(key).lower() == "corpusid":
                return "CorpusId:" + str(val)
            return str(val)
    return ""


def fetch_semantic_citations(
    paper: Paper, api_key: str = "", limit: int = 25, fetch_all: bool = False, on_status=None
) -> dict:
    """Citations from Semantic Scholar Graph API.

    The API does not return a total count here; ``total`` is None for the
    initial limited fetch and equals len(papers) after a full fetch.
    """
    api_key = (api_key or "").strip()
    want = max(1, min(int(limit), 1000))
    result = {"ok": False, "message": "", "total": None, "papers": [], "truncated": False}
    pid = _s2_paper_id(paper)
    if not pid:
        result["message"] = "该文献缺少 DOI / arXiv ID，Semantic Scholar 无法按 ID 查询被引情况。"
        return result
    url = S2_CITATIONS.format(pid=pid)
    session = new_session()
    if api_key:
        session.headers["x-api-key"] = api_key
    all_papers: list[Paper] = []
    seen: set[str] = set()
    offset = 0
    page_size = 500 if fetch_all else want
    try:
        while True:
            params = {"fields": S2_CIT_FIELDS, "limit": page_size, "offset": offset}
            resp = None
            for attempt in range(4):
                s2_wait()
                try:
                    resp = session.get(url, params=params, timeout=API_TIMEOUT)
                except requests.RequestException as exc:
                    result["message"] = f"Semantic Scholar 连接失败：{exc}"
                    result["papers"] = all_papers
                    return result
                if resp.status_code == 429 and attempt < 3 and api_key:
                    # exponential backoff for a keyed request, then report clearly
                    delay = s2_retry_delay(attempt)
                    if on_status:
                        on_status(f"Semantic Scholar 接口限流，{delay:g} 秒后重试…")
                    s2_penalize(delay)
                    continue
                break
            if resp.status_code == 429:
                if api_key:
                    result["message"] = (
                        "Semantic Scholar 仍被限流（HTTP 429）；已按约 1 次/秒自动间隔，请稍后再试。"
                    )
                else:
                    result["message"] = (
                        "Semantic Scholar 匿名接口限流（HTTP 429）。请在「设置」中填写免费 API Key，或改用其他引用来源。"
                    )
                result["papers"] = all_papers
                return result
            if resp.status_code in (401, 403):
                result["message"] = "Semantic Scholar API Key 无效，请在「设置」中检查。"
                result["papers"] = all_papers
                return result
            if resp.status_code == 404:
                result["message"] = "Semantic Scholar 未收录该文献，或该 DOI 暂无被引记录。"
                return result
            if resp.status_code != 200:
                result["message"] = f"Semantic Scholar 返回异常状态 {resp.status_code}，请稍后重试。"
                result["papers"] = all_papers
                return result
            try:
                payload = resp.json()
            except ValueError:
                result["message"] = "Semantic Scholar 返回了无法解析的数据。"
                result["papers"] = all_papers
                return result

            items = payload.get("data") or []
            for it in items:
                cp = it.get("citingPaper") if isinstance(it, dict) else None
                if not isinstance(cp, dict):
                    continue
                p = _parse_s2_item(cp)
                if p is None:
                    continue
                key = (normalize_doi(p.doi).lower() or p.arxiv_id or p.title.casefold())
                if key and key in seen:
                    continue
                if key:
                    seen.add(key)
                all_papers.append(p)

            if not fetch_all:
                result.update(
                    ok=True,
                    message="" if all_papers else "Semantic Scholar 暂未返回被引文献。",
                    total=None,
                    papers=all_papers[:want],
                    truncated=bool(payload.get("next") is not None),
                )
                return result

            nxt = payload.get("next")
            if nxt is None or not items:
                result.update(
                    ok=True,
                    message="" if all_papers else "Semantic Scholar 暂未返回被引文献。",
                    total=len(all_papers),
                    papers=all_papers,
                    truncated=False,
                )
                return result
            offset = int(nxt)
            if on_status:
                on_status(f"正在抓取全部被引文献：已获取 {len(all_papers)} 条（Semantic Scholar）")
    except Exception as exc:
        result["message"] = f"Semantic Scholar 查询失败：{type(exc).__name__}: {exc}"
        result["papers"] = all_papers
        return result
    finally:
        session.close()


def fetch_opencitations_citations(
    paper: Paper, limit: int = 25, fetch_all: bool = False, on_status=None
) -> dict:
    """Citations from OpenCitations COCI; metadata is enriched via Crossref."""
    want = max(1, min(int(limit), 1000))
    result = {"ok": False, "message": "", "total": 0, "papers": [], "truncated": False}
    doi = normalize_doi(paper.doi)
    if not doi:
        result["message"] = "该文献缺少 DOI，OpenCitations 无法查询被引情况。"
        return result
    session = new_session()
    try:
        if on_status:
            on_status("正在从 OpenCitations 获取引用列表…")
        url = COCI_API + quote(doi, safe="/")
        try:
            resp = session.get(url, timeout=API_TIMEOUT, headers={"Accept": "application/json"})
        except requests.RequestException as exc:
            result["message"] = f"OpenCitations 连接失败：{exc}"
            return result
        if resp.status_code == 404:
            result.update(ok=True, total=0, message="OpenCitations 未收录该文献的被引记录。")
            return result
        if resp.status_code != 200:
            result["message"] = f"OpenCitations 返回异常状态 {resp.status_code}，请稍后重试。"
            return result
        try:
            data = resp.json()
        except ValueError:
            result["message"] = "OpenCitations 返回了无法解析的数据。"
            return result
        if not isinstance(data, list):
            result.update(ok=True, total=0, message="OpenCitations 暂未收录该文献的被引记录。")
            return result

        rows: list[tuple[str, str]] = []
        seen: set[str] = set()
        for item in data:
            if not isinstance(item, dict):
                continue
            cd = normalize_doi(item.get("citing"))
            if not cd or cd.lower() in seen:
                continue
            seen.add(cd.lower())
            rows.append((cd, str(item.get("creation") or "")))
        rows.sort(key=lambda x: x[1], reverse=True)  # newest citation links first
        total = len(rows)
        take = rows if fetch_all else rows[:want]
        if not take:
            result.update(ok=True, total=0, message="OpenCitations 暂未收录该文献的被引记录。")
            return result

        # Enrich citing DOIs with Crossref metadata (multi-DOI filter, batches of 30).
        meta_by_doi: dict[str, Paper] = {}
        chunk_size = 30
        for start in range(0, len(take), chunk_size):
            chunk = take[start:start + chunk_size]
            filt = ",".join("doi:" + cd for cd, _ in chunk)
            try:
                r = session.get(
                    "https://api.crossref.org/works",
                    params={"filter": filt, "rows": len(chunk), "select": CROSSREF_BATCH_SELECT},
                    timeout=API_TIMEOUT,
                )
                if r.status_code == 200:
                    for it in ((r.json().get("message") or {}).get("items") or []):
                        p = _parse_crossref_item(it)
                        if p is not None and p.doi:
                            meta_by_doi[normalize_doi(p.doi).lower()] = p
            except (requests.RequestException, ValueError):
                pass
            if on_status:
                on_status(
                    f"正在通过 Crossref 获取引用元数据：{min(start + chunk_size, len(take))} / {len(take)}"
                )
            if start + chunk_size < len(take):
                time.sleep(0.2)

        papers: list[Paper] = []
        for cd, creation in take:
            p = meta_by_doi.get(cd.lower())
            if p is None:
                p = Paper(
                    title="DOI: " + cd,
                    doi=cd,
                    url="https://doi.org/" + cd,
                    date=creation,
                    source="OpenCitations",
                    kind="article",
                )
            papers.append(p)
        result.update(
            ok=True,
            total=total,
            papers=papers,
            truncated=len(papers) < total,
            message="（部分条目的元数据未从 Crossref 获取，仅显示 DOI）"
            if any(p.title.startswith("DOI: ") for p in papers)
            else "",
        )
        return result
    except Exception as exc:
        result["message"] = f"OpenCitations 查询失败：{type(exc).__name__}: {exc}"
        return result
    finally:
        session.close()


def fetch_citations_merged(
    paper: Paper,
    openalex_api_key: str = "",
    s2_api_key: str = "",
    limit: int = 25,
    fetch_all: bool = False,
    on_status=None,
) -> dict:
    """Query OpenAlex + Semantic Scholar + OpenCitations in parallel, merge and dedupe.

    No manual source choice: every source is asked automatically.  Failures of
    one source only add a warning; the other sources' results are still shown.
    Results are de-duplicated (DOI / arXiv ID / title) and sorted newest first.
    """
    results: dict[str, dict] = {}
    lock = threading.Lock()

    def status_for(name: str):
        if not on_status:
            return None

        def cb(msg: str) -> None:
            on_status(f"{name}：{msg}")

        return cb

    def run(name: str, fn) -> None:
        try:
            payload = fn()
        except Exception as exc:
            payload = {"ok": False, "message": f"{type(exc).__name__}: {exc}", "papers": []}
        with lock:
            results[name] = payload

    tasks = [
        (
            "OpenAlex",
            lambda: (
                fetch_all_citations(paper, api_key=openalex_api_key, on_status=status_for("OpenAlex"))
                if fetch_all
                else fetch_citations(
                    paper, api_key=openalex_api_key, limit=limit,
                    on_status=status_for("OpenAlex"),
                )
            ),
        ),
        (
            "Semantic Scholar",
            lambda: fetch_semantic_citations(
                paper, api_key=s2_api_key, limit=limit, fetch_all=fetch_all,
                on_status=status_for("Semantic Scholar"),
            ),
        ),
        (
            "OpenCitations",
            lambda: fetch_opencitations_citations(
                paper, limit=limit, fetch_all=fetch_all,
                on_status=status_for("OpenCitations"),
            ),
        ),
    ]

    threads = []
    for name, fn in tasks:
        t = threading.Thread(target=run, args=(name, fn), name=f"litfinder-citations-{name}", daemon=True)
        t.start()
        threads.append(t)
    for t in threads:
        t.join()

    source_counts = {}
    errors = {}
    for name, _ in tasks:
        payload = results.get(name) or {"ok": False, "message": "未返回结果", "papers": []}
        source_counts[name] = len(payload.get("papers") or [])
        if not payload.get("ok"):
            errors[name] = payload.get("message") or "请求失败"

    ordered = {
        "OpenAlex": list((results.get("OpenAlex") or {}).get("papers") or []),
        "Semantic Scholar": list((results.get("Semantic Scholar") or {}).get("papers") or []),
        "OpenCitations": list((results.get("OpenCitations") or {}).get("papers") or []),
    }
    merged = merge_results(ordered)
    merged = sort_papers(merged, "latest")

    if not merged:
        # Neither source produced anything: collect the most useful message.
        msgs = [payload.get("message") for payload in results.values()
                if payload.get("ok") and payload.get("message")]
        msgs += [f"{name}：{msg}" for name, msg in errors.items()]
        msg = "；".join(dict.fromkeys(m for m in msgs if m)) or "暂未找到被引文献。"
        return {
            "ok": False,
            "message": msg,
            "papers": [],
            "total": 0,
            "truncated": False,
            "complete": bool(fetch_all),
            "source_counts": source_counts,
            "source_errors": errors,
        }

    return {
        "ok": True,
        "message": "",
        "papers": merged,
        "total": len(merged) if fetch_all else None,
        "truncated": not fetch_all,
        "complete": bool(fetch_all),
        "source_counts": source_counts,
        "source_errors": errors,
    }
