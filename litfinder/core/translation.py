"""Free online title/abstract translation (Microsoft Edge translator endpoint).

No API key is needed.  The endpoint formerly used by Edge
(``edge.microsoft.com/translate/auth`` + ``api-edge.cognitive...``) was retired;
the current consumer endpoint accepts a bare JSON string array and returns one
translation object per input string:

    POST https://edge.microsoft.com/translate/translatetext
         ?from=&to=zh-Hans&isEnterpriseClient=false
    Content-Type: application/json
    ["Title text", "Abstract chunk …"]

Only the paper's public title/abstract are sent, and only when the user clicks
the per-card 「翻译」 button.  Results are machine translations, for reference
only (technical terms such as "gray molasses" may be imperfect).

Also provides ``translate_terms(terms, to_lang="en")`` for unknown Chinese
search words (v1.8, main-window query preparation); it sends only those short
terms to Microsoft and never runs without the user pressing 搜索.
"""
from __future__ import annotations

import json
import time

import requests

from .models import Paper

TRANSLATE_URL = "https://edge.microsoft.com/translate/translatetext"
TRANSLATE_PROVIDER = "微软 Edge 免费翻译"
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
_MAX_CHUNK = 1800  # keep each abstract chunk modest; most abstracts fit in one


def _split_chunks(text: str, limit: int = _MAX_CHUNK) -> list[str]:
    """Split long text at whitespace near ``limit`` characters."""
    text = (text or "").strip()
    if not text:
        return []
    chunks: list[str] = []
    while len(text) > limit:
        cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunk = text[:cut].strip()
        if chunk:
            chunks.append(chunk)
        text = text[cut:].strip()
    if text:
        chunks.append(text)
    return chunks


def _extract_texts(payload) -> list[str]:
    if not isinstance(payload, list):
        raise ValueError("翻译服务返回格式不正确")
    texts: list[str] = []
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("翻译服务返回格式不正确")
        translations = item.get("translations")
        if not isinstance(translations, list) or not translations:
            raise ValueError("翻译服务没有返回译文")
        first = translations[0] if isinstance(translations[0], dict) else {}
        text = first.get("text")
        if not isinstance(text, str):
            raise ValueError("翻译服务没有返回译文")
        texts.append(text.strip())
    return texts


def _request_translation(session, texts: list[str], to_lang: str, from_lang: str = ""):
    data = json.dumps(texts, ensure_ascii=False).encode("utf-8")
    return session.post(
        TRANSLATE_URL,
        params={"from": from_lang, "to": to_lang, "isEnterpriseClient": "false"},
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": _UA},
        timeout=(6, 35),
    )


def _post(session: requests.Session, texts: list[str]):
    return _request_translation(session, texts, "zh-Hans")


def translate_terms(terms: list[str], to_lang: str = "en") -> dict:
    """Translate short query terms (usually unknown Chinese words) to English.

    Returns {"ok": bool, "translations": list[str], "provider": str,
    "message": str}; order matches the input; never raises for network errors.
    Only the caller-supplied terms are sent to Microsoft.
    """
    result = {
        "ok": False,
        "translations": [],
        "provider": TRANSLATE_PROVIDER,
        "message": "",
    }
    texts = [str(t or "").strip() for t in terms]
    if not texts:
        result["ok"] = True
        return result
    if any(not t for t in texts):
        result["message"] = "没有可翻译的中文词。"
        return result

    session = requests.Session()
    try:
        resp = None
        for attempt in range(2):
            try:
                resp = _request_translation(session, texts, to_lang)
            except requests.RequestException as exc:
                result["message"] = f"联网翻译失败：{exc}"
                return result
            if resp.status_code == 429 and attempt == 0:
                time.sleep(1.5)
                continue
            break
        if resp is None:
            result["message"] = "联网翻译失败，请稍后重试。"
            return result
        if resp.status_code == 429:
            result["message"] = "翻译服务请求过于频繁（HTTP 429），请稍后重试。"
            return result
        if resp.status_code != 200:
            detail = (resp.text or "").strip().replace("\n", " ")[:160]
            result["message"] = (
                f"翻译服务返回异常状态 {resp.status_code}"
                + (f"：{detail}" if detail else "")
            )
            return result
        try:
            payload = resp.json()
        except ValueError:
            result["message"] = "翻译服务返回了无法解析的数据，请稍后重试。"
            return result
        try:
            translated = _extract_texts(payload)
        except ValueError as exc:
            result["message"] = str(exc)
            return result
        if len(translated) != len(texts):
            result["message"] = "翻译服务返回的条数不匹配，请稍后重试。"
            return result
        if any(not t.strip() for t in translated):
            result["message"] = "翻译服务没有返回完整译文。"
            return result
        result["translations"] = translated
        result["ok"] = True
        return result
    except Exception as exc:  # keep the UI alive even for unexpected responses
        result["message"] = f"联网翻译失败：{type(exc).__name__}: {exc}"
        return result
    finally:
        session.close()


def translate_paper(paper: Paper) -> dict:
    """Translate title + abstract into Simplified Chinese.

    Returns {"ok": bool, "title": str, "abstract": str, "provider": str, "message": str}.
    Never raises for network errors; callers get a readable .message instead.
    """
    result = {
        "ok": False,
        "title": "",
        "abstract": "",
        "provider": TRANSLATE_PROVIDER,
        "message": "",
    }
    title = (paper.title or "").strip()
    abstract = (paper.abstract or "").strip()
    if not title and not abstract:
        result["message"] = "该条目没有可翻译的标题或摘要。"
        return result

    chunks = _split_chunks(abstract)
    inputs: list[str] = []
    if title:
        inputs.append(title)
    inputs.extend(chunks)

    session = requests.Session()
    try:
        resp = None
        for attempt in range(2):
            try:
                resp = _post(session, inputs)
            except requests.RequestException as exc:
                result["message"] = f"联网翻译失败：{exc}"
                return result
            if resp.status_code == 429 and attempt == 0:
                time.sleep(1.5)
                continue
            break
        if resp is None:
            result["message"] = "联网翻译失败，请稍后重试。"
            return result
        if resp.status_code == 429:
            result["message"] = "翻译服务请求过于频繁（HTTP 429），请稍后重试。"
            return result
        if resp.status_code != 200:
            detail = (resp.text or "").strip().replace("\n", " ")[:160]
            result["message"] = (
                f"翻译服务返回异常状态 {resp.status_code}"
                + (f"：{detail}" if detail else "")
            )
            return result
        try:
            payload = resp.json()
        except ValueError:
            result["message"] = "翻译服务返回了无法解析的数据，请稍后重试。"
            return result
        try:
            texts = _extract_texts(payload)
        except ValueError as exc:
            result["message"] = str(exc)
            return result
        if len(texts) != len(inputs):
            result["message"] = "翻译服务返回的条数不匹配，请稍后重试。"
            return result

        pos = 0
        if title:
            result["title"] = texts[0]
            pos = 1
        result["abstract"] = " ".join(t for t in texts[pos:] if t)
        result["ok"] = True
        return result
    except Exception as exc:  # keep the UI alive even for unexpected responses
        result["message"] = f"联网翻译失败：{type(exc).__name__}: {exc}"
        return result
    finally:
        session.close()
