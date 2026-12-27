"""Shared HTTP helpers: one session per request batch, friendly errors."""
from __future__ import annotations

import time

import requests

from .. import __version__
from .errors import Cancelled

USER_AGENT = f"LitFinder/{__version__} (open-source desktop literature search)"
API_TIMEOUT = (6, 30)  # (connect, read)


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json, */*;q=0.8"})
    return session


def retry_after_seconds(resp) -> int | None:
    """Extract a wait hint from Retry-After or OpenAlex's retryAfter field."""
    try:
        header = resp.headers.get("Retry-After")
        if header:
            m = None
            import re
            m = re.search(r"\d+", header)
            if m:
                return int(m.group(0))
    except Exception:
        pass
    try:
        data = resp.json()
        if isinstance(data, dict) and data.get("retryAfter") is not None:
            import re
            m = re.search(r"\d+", str(data.get("retryAfter")))
            if m:
                return int(m.group(0))
    except Exception:
        pass
    return None


def sleep_cancelled(seconds: float, cancel_event=None) -> None:
    """Sleep, but return early (raising Cancelled) when the search is cancelled."""
    if seconds <= 0:
        return
    if cancel_event is None:
        time.sleep(seconds)
        return
    if cancel_event.wait(seconds):
        raise Cancelled()


def friendly_error(source_name: str, exc: Exception) -> str:
    """Human-readable one-liner for a requests exception."""
    if isinstance(exc, requests.Timeout):
        return f"{source_name} 请求超时（网络较慢或服务暂时不可用），可稍后重试。"
    if isinstance(exc, requests.ConnectionError):
        return f"{source_name} 连接失败，请检查网络连接后重试。"
    detail = str(exc).strip().replace("\n", " ")
    if len(detail) > 120:
        detail = detail[:119] + "…"
    return f"{source_name} 请求失败：{detail or type(exc).__name__}"
