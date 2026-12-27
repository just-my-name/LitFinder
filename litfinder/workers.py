"""Background jobs for the GUI (plain Python daemon threads + Qt signals)."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

from .core import citations, translation, zotero
from .core.pipeline import LiteraturePipeline, SearchOptions


class SearchJob(QObject):
    """Runs one LiteraturePipeline.search() without blocking the UI."""

    source_done = Signal(int, str, object, str)  # generation, source id, papers, warning
    status = Signal(int, str, str)               # generation, source id, message
    finished = Signal(int, object)               # generation, SearchOutcome
    failed = Signal(int, str)                    # generation, message

    def __init__(self, generation: int, pipeline: LiteraturePipeline, options: SearchOptions, parent=None):
        super().__init__(parent)
        self.generation = generation
        self.pipeline = pipeline
        self.options = options
        self.cancel_event = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="litfinder-search", daemon=True).start()

    def cancel(self) -> None:
        self.cancel_event.set()

    def _run(self) -> None:
        try:
            outcome = self.pipeline.search(
                self.options,
                on_source_done=lambda sid, papers, msg: self.source_done.emit(
                    self.generation, sid, papers, msg
                ),
                on_status=lambda sid, msg: self.status.emit(self.generation, sid, msg),
                cancel_event=self.cancel_event,
            )
        except Exception as exc:  # last-resort safety net
            self.failed.emit(self.generation, f"{type(exc).__name__}: {exc}")
            return
        self.finished.emit(self.generation, outcome)


class ZoteroProbeJob(QObject):
    done = Signal(bool)

    def start(self) -> None:
        threading.Thread(target=self._run, name="litfinder-zotero-ping", daemon=True).start()

    def _run(self) -> None:
        self.done.emit(zotero.ping())


class CitationJob(QObject):
    """Fetch the merged, de-duplicated citing works for one paper in the background."""

    status = Signal(str)
    done = Signal(object)

    def __init__(
        self,
        paper,
        openalex_api_key: str = "",
        s2_api_key: str = "",
        limit: int = 25,
        fetch_all: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.paper = paper
        self.openalex_api_key = openalex_api_key
        self.s2_api_key = s2_api_key
        self.limit = limit
        self.fetch_all = fetch_all

    def start(self) -> None:
        threading.Thread(target=self._run, name="litfinder-citations", daemon=True).start()

    def _run(self) -> None:
        try:
            payload = citations.fetch_citations_merged(
                self.paper,
                openalex_api_key=self.openalex_api_key,
                s2_api_key=self.s2_api_key,
                limit=self.limit,
                fetch_all=self.fetch_all,
                on_status=lambda msg: self.status.emit(msg),
            )
        except Exception as exc:
            payload = {
                "ok": False,
                "message": f"查询被引信息失败：{type(exc).__name__}: {exc}",
                "total": 0,
                "papers": [],
                "truncated": False,
            }
        self.done.emit(payload)


class ZoteroImportJob(QObject):
    """Imports papers to the local Zotero connector, chunked at 50 per request."""

    done = Signal(bool, str, int)  # ok, message, number of papers sent

    def __init__(self, papers: list, parent=None, target_id: str | None = None, target_name: str | None = None):
        super().__init__(parent)
        self.papers = list(papers)
        self.target_id = target_id
        self.target_name = target_name

    def start(self) -> None:
        threading.Thread(target=self._run, name="litfinder-zotero-import", daemon=True).start()

    def _run(self) -> None:
        total = 0
        try:
            for i in range(0, len(self.papers), 50):
                chunk = self.papers[i:i + 50]
                ok, msg = zotero.save_items(
                    chunk, target_id=self.target_id, target_name=self.target_name
                )
                if not ok:
                    self.done.emit(False, msg, total)
                    return
                total += len(chunk)
        except Exception as exc:
            self.done.emit(False, f"导入失败：{type(exc).__name__}: {exc}", total)
            return
        label = self.target_name or "Zotero"
        self.done.emit(True, f"已导入 {total} 条到 Zotero → {label}。", total)


class QueryTranslationJob(QObject):
    """Translate unknown Chinese query terms to English in the background (v1.8)."""

    done = Signal(object)  # dict from core.translation.translate_terms

    def __init__(self, terms, parent=None):
        super().__init__(parent)
        self.terms = list(terms)

    def start(self) -> None:
        threading.Thread(target=self._run, name="litfinder-query-terms-translate", daemon=True).start()

    def _run(self) -> None:
        try:
            payload = translation.translate_terms(self.terms)
        except Exception as exc:
            payload = {
                "ok": False,
                "translations": [],
                "provider": translation.TRANSLATE_PROVIDER,
                "message": f"联网翻译失败：{type(exc).__name__}: {exc}",
            }
        self.done.emit(payload)


class TranslationJob(QObject):
    """Translate one paper's title + abstract in the background (free web API)."""

    done = Signal(object)  # dict from core.translation.translate_paper

    def __init__(self, paper, parent=None):
        super().__init__(parent)
        self.paper = paper

    def start(self) -> None:
        threading.Thread(target=self._run, name="litfinder-translate", daemon=True).start()

    def _run(self) -> None:
        try:
            payload = translation.translate_paper(self.paper)
        except Exception as exc:
            payload = {
                "ok": False,
                "title": "",
                "abstract": "",
                "provider": translation.TRANSLATE_PROVIDER,
                "message": f"联网翻译失败：{type(exc).__name__}: {exc}",
            }
        self.done.emit(payload)
