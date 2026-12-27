"""One-click import into the local Zotero desktop app.

This uses the same local Connector endpoint that Zotero's browser extension
uses:  POST http://127.0.0.1:23119/connector/saveItems

Nothing here talks to a remote server.  The protocol was verified against
Zotero 7's own source (server_connector.js / saveSession.js):
  * request JSON: {"items": [Zotero item JSON...], "sessionID": "..."}
  * header X-Zotero-Connector-API-Version: 3
  * success -> HTTP 201; the item lands in the library / collection that is
    currently selected in Zotero (exactly like the browser connector).
"""
from __future__ import annotations

import re
import uuid

import requests

from .models import Paper
from .textutil import arxiv_abs_url, normalize_doi, split_name

ZOTERO_BASE = "http://127.0.0.1:23119"
CONNECTOR_VERSION = "3"
SAVE_ITEMS_URL = ZOTERO_BASE + "/connector/saveItems"
SELECTED_COLLECTION_URL = ZOTERO_BASE + "/connector/getSelectedCollection"
UPDATE_SESSION_URL = ZOTERO_BASE + "/connector/updateSession"
_CONNECTOR_HEADERS = {
    "Content-Type": "application/json",
    "X-Zotero-Connector-API-Version": CONNECTOR_VERSION,
}


def ping(timeout: float = 1.0) -> bool:
    try:
        r = requests.get(ZOTERO_BASE + "/connector/ping", timeout=timeout)
        return r.status_code == 200
    except requests.RequestException:
        return False


def get_collections(timeout=(2, 6)) -> dict | None:
    """Return Zotero's current save target and every editable library/collection.

    Shape: {"current_id": "C12"/"L1", "current_name": "...", "library_name": "...",
            "targets": [{"id": "L1", "name": "...", "level": 0}, ...]}

    This is the same connector state used by Zotero's browser extension; it is
    a pure local read.  Returns None when Zotero is not reachable.
    """
    try:
        resp = requests.post(
            SELECTED_COLLECTION_URL, json={}, headers=_CONNECTOR_HEADERS, timeout=timeout
        )
    except requests.RequestException:
        return None
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    targets = [t for t in (data.get("targets") or []) if isinstance(t, dict) and t.get("id")]
    current_id = None
    if data.get("id") is not None:
        current_id = "C" + str(data.get("id"))
    elif data.get("libraryID") is not None:
        current_id = "L" + str(data.get("libraryID"))
    return {
        "current_id": current_id,
        "current_name": data.get("name") or data.get("libraryName") or "我的文库",
        "library_id": data.get("libraryID"),
        "library_name": data.get("libraryName") or "",
        "editable": data.get("editable", True),
        "targets": targets,
    }


def _normalized_arxiv_id(paper: Paper) -> str:
    aid = str(getattr(paper, "arxiv_id", "") or "").strip()
    aid = re.sub(r"(?i)^arxiv:\s*", "", aid).strip()
    if not aid:
        url = arxiv_abs_url(paper)
        if url:
            aid = url.rsplit("/", 1)[-1]
    return aid


def to_zotero_item(paper: Paper) -> dict:
    """Map a Paper to Zotero item JSON (fields verified against schema.json)."""
    kind = (paper.kind or "").lower()
    if kind == "preprint":
        item: dict = {"itemType": "preprint"}
    elif kind == "proceedings":
        item = {"itemType": "conferencePaper"}
    else:
        item = {"itemType": "journalArticle"}

    item["title"] = paper.title
    creators = [c for c in (split_name(a.name) for a in paper.authors) if c]
    if creators:
        item["creators"] = creators
    if paper.abstract:
        item["abstractNote"] = paper.abstract
    date = paper.date or (str(paper.year) if paper.year else "")
    if date:
        item["date"] = date
    if paper.doi:
        item["DOI"] = normalize_doi(paper.doi) or paper.doi
    arxiv_id = _normalized_arxiv_id(paper)
    arxiv_url = arxiv_abs_url(paper)
    # Zotero's Find Available PDF tries the URL field when the DOI route has
    # no PDF.  Use the arXiv abstract page for any item with an arXiv version
    # (including published journal articles); its citation_pdf_url is
    # discoverable by Zotero.  The formal DOI field is left untouched.
    if arxiv_url or paper.url:
        item["url"] = arxiv_url or paper.url
    if paper.volume:
        item["volume"] = paper.volume
    if paper.issue:
        item["issue"] = paper.issue
    if paper.pages:
        item["pages"] = paper.pages
    if paper.issn:
        item["ISSN"] = paper.issn

    if item["itemType"] == "preprint":
        repo = paper.venue if paper.venue and not paper.venue.startswith("arXiv") else ""
        item["repository"] = repo or ("arXiv" if paper.arxiv_id else (paper.venue or "Preprint"))
        if arxiv_id:
            item["archiveID"] = f"arXiv:{arxiv_id}"
    elif item["itemType"] == "conferencePaper":
        if paper.venue:
            item["proceedingsTitle"] = paper.venue
    else:
        if paper.venue:
            item["publicationTitle"] = paper.venue

    extra = "Retrieved with LitFinder"
    if paper.sources:
        extra += " | " + ", ".join(paper.sources)
    if paper.cited_by is not None:
        extra += f" | Cited by: {paper.cited_by}"
    # Also leave the arXiv identifier as a standard Extra line.  Current
    # Zotero ignores it for Find PDF, but newer Zotero/plugins recognize it.
    if arxiv_id:
        extra += f"\narXiv: {arxiv_id}"
    item["extra"] = extra
    return item


def save_items(
    papers: list[Paper],
    timeout=(2, 20),
    target_id: str | None = None,
    target_name: str | None = None,
) -> tuple[bool, str]:
    """Send papers to the running Zotero via its local connector.

    When ``target_id`` (a treeViewID such as ``C12`` for a collection or ``L1``
    for a library) is given, the session created by saveItems is immediately
    retargeted with /connector/updateSession, so the newly saved items land in
    the user's chosen collection instead of the currently selected one.

    Returns (ok, message).  Call this from a background thread in the UI.
    """
    items = [to_zotero_item(p) for p in papers if getattr(p, "title", "")]
    if not items:
        return False, "没有可导入的文献。"

    session_id = uuid.uuid4().hex
    payload = {"items": items, "sessionID": session_id}
    try:
        resp = requests.post(SAVE_ITEMS_URL, json=payload, headers=_CONNECTOR_HEADERS, timeout=timeout)
    except requests.ConnectionError:
        return False, "未连接到 Zotero。请先打开 Zotero 桌面端，再点击「导入 Zotero」。"
    except requests.Timeout:
        return False, "Zotero 响应超时。请确认 Zotero 正常运行后重试。"
    except requests.RequestException as exc:
        return False, f"连接 Zotero 失败：{exc}"

    if resp.status_code not in (200, 201):
        detail = (resp.text or "").strip().replace("\n", " ")[:160]
        if resp.status_code == 409:
            return False, "Zotero 保存会话冲突，请再点一次重试。"
        if resp.status_code == 400:
            return False, f"Zotero 拒绝了请求数据（HTTP 400）{('：' + detail) if detail else ''}"
        return False, f"Zotero 返回 HTTP {resp.status_code}{('：' + detail) if detail else ''}"

    if not target_id:
        return True, f"已导入 {len(items)} 条到 Zotero（保存在其当前选中的分类）。"

    # Retarget the just-created session so the items live in the chosen collection.
    try:
        upd = requests.post(
            UPDATE_SESSION_URL,
            json={"sessionID": session_id, "target": str(target_id)},
            headers=_CONNECTOR_HEADERS,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        return False, f"已写入 Zotero，但切换到所选目录失败（{exc}）。条目可能在当前目录，请在 Zotero 中确认。"
    if upd.status_code not in (200, 204):
        detail = (upd.text or "").strip().replace("\n", " ")[:160]
        return False, (
            "已写入 Zotero，但切换到所选目录失败"
            f"（HTTP {upd.status_code}{('：' + detail) if detail else ''}）。"
            "条目可能仍在当前目录，请在 Zotero 中确认。"
        )
    label = target_name or target_id
    return True, f"已导入 {len(items)} 条到 Zotero → {label}。"


# --- RIS fallback (used only when the user explicitly asks to copy) -------

def to_ris(paper: Paper) -> str:
    kind = (paper.kind or "").lower()
    ty = {"preprint": "UNPB", "proceedings": "CONF", "chapter": "CHAP"}.get(kind, "JOUR")
    lines = [f"TY  - {ty}", f"TI  - {paper.title}"]
    for a in paper.authors:
        if a.name:
            lines.append(f"AU  - {a.name}")
    if paper.year:
        lines.append(f"PY  - {paper.year}")
    if paper.venue:
        lines.append(f"JO  - {paper.venue.replace(chr(10), ' ')}")
    if paper.volume:
        lines.append(f"VL  - {paper.volume}")
    if paper.issue:
        lines.append(f"IS  - {paper.issue}")
    if paper.pages:
        lines.append(f"SP  - {paper.pages}")
    if paper.doi:
        lines.append(f"DO  - {paper.doi}")
    link = arxiv_abs_url(paper) or paper.url
    if link:
        lines.append(f"UR  - {link}")
    if paper.abstract:
        lines.append("AB  - " + paper.abstract.replace("\r", " ").replace("\n", " "))
    lines.append("ER  - ")
    return "\n".join(lines)


def papers_to_ris(papers: list[Paper]) -> str:
    return "\n\n".join(to_ris(p) for p in papers if p.title)
