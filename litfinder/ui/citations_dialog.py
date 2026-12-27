"""Dialog listing the works that cite a paper (auto-aggregated from 3 sources)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.textutil import formal_doi, preferred_article_url
from ..workers import CitationJob
from .widgets import highlight_text_html, safe_open_url

_ROW_CHUNK = 100  # render at most this many extra rows per click after "fetch all"


class CitationsDialog(QDialog):
    def __init__(self, paper, openalex_api_key: str = "", s2_api_key: str = "", parent=None):
        super().__init__(parent)
        self.paper = paper
        self.openalex_api_key = openalex_api_key or ""
        self.s2_api_key = s2_api_key or ""
        self._job: CitationJob | None = None
        self._job_mode = "initial"
        self._all_papers: list = []
        self._rendered = 0
        self._rows: list = []
        self._find_matches: list = []
        self._find_pos = -1
        self._find_highlight_row = None
        self.setWindowTitle("被引情况")
        self.setModal(True)
        self.resize(780, 650)
        self.setMinimumSize(620, 420)
        self._build_ui()
        QTimer.singleShot(0, self._start_fetch)

    def _build_ui(self) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 16)
        v.setSpacing(8)

        title = QLabel("被引情况")
        title.setObjectName("dialogTitle")
        v.addWidget(title)

        self.paper_title = QLabel(self.paper.title)
        self.paper_title.setObjectName("citePaperTitle")
        self.paper_title.setWordWrap(True)
        self.paper_title.setTextFormat(Qt.TextFormat.PlainText)
        self.paper_title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.paper_title)

        info = QLabel(self._paper_meta())
        info.setObjectName("dialogHint")
        info.setWordWrap(True)
        info.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(info)

        self.status = QLabel("正在自动汇总引用文献（OpenAlex + Semantic Scholar + OpenCitations）…")
        self.status.setObjectName("dialogHint")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.status)

        self._build_find_bar()
        v.addWidget(self.find_bar)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("citeScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inner = QWidget()
        self.inner.setObjectName("citeInner")
        self.inner_layout = QVBoxLayout(self.inner)
        self.inner_layout.setContentsMargins(0, 4, 8, 8)
        self.inner_layout.setSpacing(8)
        self.inner_layout.addStretch(1)
        self.scroll.setWidget(self.inner)
        self.scroll.setVisible(False)
        v.addWidget(self.scroll, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        self.footnote = QLabel("引用自动聚合：OpenAlex + Semantic Scholar + OpenCitations，已去重排序")
        self.footnote.setObjectName("dialogHint")
        self.footnote.setWordWrap(True)
        bottom.addWidget(self.footnote, 1)

        self.load_all_btn = QPushButton("抓取全部（3 个来源）")
        self.load_all_btn.setObjectName("secondaryBtn")
        self.load_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_all_btn.setToolTip("从三个来源抓取全部引用文献，自动合并去重")
        self.load_all_btn.clicked.connect(self._on_load_all_clicked)
        self.load_all_btn.setVisible(False)
        bottom.addWidget(self.load_all_btn)

        self.show_more_btn = QPushButton("显示更多")
        self.show_more_btn.setObjectName("secondaryBtn")
        self.show_more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_more_btn.clicked.connect(self._on_show_more_clicked)
        self.show_more_btn.setVisible(False)
        bottom.addWidget(self.show_more_btn)

        close_btn = QPushButton("关闭")
        close_btn.setObjectName("primaryBtn")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        v.addLayout(bottom)

    def _paper_meta(self) -> str:
        parts = []
        if self.paper.venue:
            parts.append(str(self.paper.venue))
        if self.paper.date:
            parts.append(str(self.paper.date))
        if self.paper.cited_by is not None:
            parts.append(f"原结果显示被引 {self.paper.cited_by} 次")
        return "  ·  ".join(parts)

    def _build_find_bar(self) -> None:
        self.find_bar = QFrame()
        self.find_bar.setObjectName("findBar")
        h = QHBoxLayout(self.find_bar)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(6)

        self.find_input = QLineEdit()
        self.find_input.setObjectName("findInput")
        self.find_input.setPlaceholderText(
            "在被引列表中查找（标题 / 作者 / 日期 / 期刊；Enter 下一个，Shift+Enter 上一个）"
        )
        self.find_input.setClearButtonEnabled(True)
        self.find_input.setToolTip("在当前被引列表中查找；Esc 关闭")
        self.find_input.returnPressed.connect(lambda: self._find_step(1))
        self.find_input.textChanged.connect(self._on_find_text_changed)
        self.find_input.installEventFilter(self)
        h.addWidget(self.find_input, 1)

        self.find_count_label = QLabel("0 / 0")
        self.find_count_label.setObjectName("findCount")
        self.find_count_label.setMinimumWidth(82)
        self.find_count_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(self.find_count_label)

        self.find_prev_btn = QPushButton("上一个")
        self.find_prev_btn.setObjectName("findSmallBtn")
        self.find_prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.find_prev_btn.setToolTip("上一个匹配（Shift+Enter）")
        self.find_prev_btn.clicked.connect(lambda: self._find_step(-1))
        h.addWidget(self.find_prev_btn)

        self.find_next_btn = QPushButton("下一个")
        self.find_next_btn.setObjectName("findSmallBtn")
        self.find_next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.find_next_btn.setToolTip("下一个匹配（Enter）")
        self.find_next_btn.clicked.connect(lambda: self._find_step(1))
        h.addWidget(self.find_next_btn)

        self.find_close_btn = QPushButton("关闭")
        self.find_close_btn.setObjectName("findSmallBtn")
        self.find_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.find_close_btn.setToolTip("关闭查找（Esc）")
        self.find_close_btn.clicked.connect(self._close_find_bar)
        h.addWidget(self.find_close_btn)

        self.find_bar.setVisible(False)
        self._find_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._find_shortcut.activated.connect(self._open_find_bar)

    def _start_fetch(self) -> None:
        self._job_mode = "initial"
        job = CitationJob(
            self.paper,
            openalex_api_key=self.openalex_api_key,
            s2_api_key=self.s2_api_key,
            limit=25,
            fetch_all=False,
        )
        self._job = job
        job.status.connect(lambda msg, j=job: self._on_status(msg) if self._job is j else None)
        job.done.connect(lambda payload, j=job: self._on_done(payload) if self._job is j else None)
        job.start()

    def _on_status(self, message: str) -> None:
        self.status.setText(message)

    # ------------------------------------------------------------------ rows
    def _clear_rows(self) -> None:
        self._find_highlight_row = None
        while self.inner_layout.count() > 1:
            item = self.inner_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._rows = []
        self._rendered = 0

    def _render_rows(self, papers) -> None:
        term = self.find_input.text().strip()
        for p in papers:
            self._rendered += 1
            info = self._make_row(self._rendered, p)
            self.inner_layout.insertWidget(self.inner_layout.count() - 1, info[0])
            self._rows.append(info)
            if term:
                self._apply_row_term(info, term)
        self._update_more_btn()
        self.scroll.setVisible(True)

    def _update_more_btn(self) -> None:
        remaining = max(0, len(self._all_papers) - self._rendered)
        self.show_more_btn.setVisible(remaining > 0)
        self.show_more_btn.setEnabled(remaining > 0 and self._job is None)
        if remaining > 0:
            self.show_more_btn.setText(f"显示更多（剩余 {remaining} 条）")

    # ------------------------------------------------------------------ events
    def _on_load_all_clicked(self) -> None:
        if self._job is not None:
            return
        self.load_all_btn.setEnabled(False)
        self.load_all_btn.setText("正在抓取全部…")
        self.show_more_btn.setEnabled(False)
        self.status.setText("正在抓取三个来源的全部引用文献…")
        self._job_mode = "all"
        job = CitationJob(
            self.paper,
            openalex_api_key=self.openalex_api_key,
            s2_api_key=self.s2_api_key,
            fetch_all=True,
        )
        self._job = job
        job.status.connect(lambda msg, j=job: self._on_status(msg) if self._job is j else None)
        job.done.connect(lambda payload, j=job: self._on_done(payload) if self._job is j else None)
        job.start()

    def _on_show_more_clicked(self) -> None:
        if self._job is not None:
            return
        start = self._rendered
        self._render_rows(self._all_papers[start:start + _ROW_CHUNK])
        self.status.setText(
            f"已抓取全部并去重：{len(self._all_papers)} 条引用 · 当前显示前 {self._rendered} 条"
        )

    def _on_done(self, payload: dict) -> None:
        mode = self._job_mode
        self._job = None
        ok = bool(payload.get("ok"))
        papers = payload.get("papers") or []
        message = payload.get("message") or ""
        errors = payload.get("source_errors") or {}
        counts = payload.get("source_counts") or {}

        if not ok:
            self.status.setText(message or "查询被引信息失败，请稍后重试。")
            if mode == "all":
                self.load_all_btn.setEnabled(True)
                self.load_all_btn.setText("抓取全部（3 个来源）")
                self._update_more_btn()
            return

        if not papers:
            self.status.setText(message or "暂未找到被引文献。")
            self.load_all_btn.setVisible(False)
            self.show_more_btn.setVisible(False)
            return

        warn = "；".join(f"{k}：{v}" for k, v in errors.items())
        count_text = " · ".join(f"{k} {v}" for k, v in counts.items())

        if mode == "initial":
            self._all_papers = list(papers)
            self._clear_rows()
            self._render_rows(papers)
            status = f"已自动汇总 3 个来源并去重：当前显示最新 {len(papers)} 条引用"
            if count_text:
                status += f"（各源原始命中：{count_text}）"
            if warn:
                status += "\n" + warn
            self.status.setText(status)
            self.load_all_btn.setVisible(True)
            self.load_all_btn.setEnabled(True)
            self.load_all_btn.setText("抓取全部（3 个来源）")
            self.footnote.setText("引用自动聚合：OpenAlex + Semantic Scholar + OpenCitations，已去重排序")
            self._update_more_btn()
        else:
            self._all_papers = list(papers)
            self._clear_rows()
            self._render_rows(self._all_papers[:_ROW_CHUNK])
            self.load_all_btn.setVisible(False)
            self.footnote.setText("引用自动聚合：OpenAlex + Semantic Scholar + OpenCitations · 已抓取全部并去重")
            if payload.get("truncated"):
                status = f"已抓取 {len(papers)} 条引用（部分来源未完全）：{message or '达到分页上限'}"
            else:
                status = f"已抓取全部并去重：{len(papers)} 条引用 · 当前显示前 {self._rendered} 条"
            if warn:
                status += "\n" + warn
            self.status.setText(status)
            self._update_more_btn()

        if self.find_bar.isVisible() and self.find_input.text().strip():
            self._recompute_find()

    @staticmethod
    def _citation_meta(p) -> str:
        parts = []
        names = [a.name for a in (p.authors or [])[:3] if a.name]
        if names:
            parts.append(", ".join(names) + (" 等" if len(p.authors) > 3 else ""))
        if p.date:
            parts.append(str(p.date))
        if p.venue:
            parts.append(str(p.venue))
        if p.cited_by is not None:
            parts.append(f"被引 {p.cited_by}")
        return "  ·  ".join(parts)

    # --------------------------------------------------------------- find in dialog
    def _apply_row_term(self, info, term: str) -> None:
        row, title_label, meta_label, p = info
        if term:
            title_label.setTextFormat(Qt.TextFormat.RichText)
            title_label.setText(highlight_text_html(p.title, term))
            meta_label.setTextFormat(Qt.TextFormat.RichText)
            meta_label.setText(highlight_text_html(self._citation_meta(p), term))
        else:
            title_label.setTextFormat(Qt.TextFormat.PlainText)
            title_label.setText(p.title)
            meta_label.setTextFormat(Qt.TextFormat.PlainText)
            meta_label.setText(self._citation_meta(p))

    @staticmethod
    def _find_fields(p, term: str) -> list[str]:
        low = term.casefold()
        fields = []
        if low in (p.title or "").casefold():
            fields.append("标题")
        if any(low in (a.name or "").casefold() for a in (p.authors or [])[:3]):
            fields.append("作者")
        if low in str(p.date or "").casefold():
            fields.append("日期")
        if low in (p.venue or "").casefold():
            fields.append("期刊")
        if p.cited_by is not None and low in f"被引 {p.cited_by}".casefold():
            fields.append("被引")
        return fields

    def _open_find_bar(self) -> None:
        self.find_bar.setVisible(True)
        self.find_input.setFocus()
        self.find_input.selectAll()
        if self.find_input.text().strip():
            self._recompute_find()

    def _close_find_bar(self) -> None:
        self._clear_find_highlight()
        for info in self._rows:
            self._apply_row_term(info, "")
        self.find_bar.setVisible(False)
        self.find_input.blockSignals(True)
        self.find_input.clear()
        self.find_input.blockSignals(False)
        self.find_count_label.setText("0 / 0")
        self._find_matches = []
        self._find_pos = -1

    def _clear_find_highlight(self) -> None:
        if self._find_highlight_row is not None:
            try:
                self._find_highlight_row.setProperty("found", "false")
                self._find_highlight_row.style().unpolish(self._find_highlight_row)
                self._find_highlight_row.style().polish(self._find_highlight_row)
                self._find_highlight_row.update()
            except RuntimeError:
                pass
            self._find_highlight_row = None

    def _recompute_find(self) -> None:
        term = self.find_input.text().strip()
        self._clear_find_highlight()
        for info in self._rows:
            self._apply_row_term(info, term)
        matches = []
        if term and self._all_papers:
            for i, p in enumerate(self._all_papers):
                fields = self._find_fields(p, term)
                if fields:
                    matches.append((i, "/".join(fields[:2])))
        self._find_matches = matches
        has = bool(matches)
        self.find_prev_btn.setEnabled(has)
        self.find_next_btn.setEnabled(has)
        if not has:
            self._find_pos = -1
            self.find_count_label.setText("0 / 0")
            return
        self._find_pos = 0
        self._navigate_find(0)

    def _navigate_find(self, index: int) -> None:
        if not self._find_matches:
            return
        idx, field = self._find_matches[index]
        guard = 0
        while self._rendered <= idx and self._rendered < len(self._all_papers) and guard < 100:
            start = self._rendered
            self._render_rows(self._all_papers[start:start + _ROW_CHUNK])
            guard += 1
        if idx >= len(self._rows):
            return
        self._clear_find_highlight()
        row = self._rows[idx][0]
        row.setProperty("found", "true")
        row.style().unpolish(row)
        row.style().polish(row)
        row.update()
        self._find_highlight_row = row
        QTimer.singleShot(0, lambda r=row: self.scroll.ensureWidgetVisible(r, 0, 20))
        self.find_count_label.setText(f"{index + 1} / {len(self._find_matches)} · {field}")

    def _on_find_text_changed(self, text: str) -> None:
        self._recompute_find()

    def _find_step(self, step: int) -> None:
        if not self.find_bar.isVisible():
            return
        if not self._find_matches:
            if self.find_input.text().strip():
                self._recompute_find()
            if not self._find_matches:
                return
        self._find_pos = (self._find_pos + step) % len(self._find_matches)
        self._navigate_find(self._find_pos)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self.find_bar.isVisible():
            self._close_find_bar()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.find_input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            ):
                self._find_step(-1)
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def _make_row(self, index: int, p):
        row = QFrame()
        row.setObjectName("citeCard")
        h = QHBoxLayout(row)
        h.setContentsMargins(12, 9, 10, 9)
        h.setSpacing(10)

        num = QLabel(f"{index:02d}")
        num.setObjectName("citeIndex")
        num.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        num.setFixedWidth(22)
        h.addWidget(num)

        col = QVBoxLayout()
        col.setSpacing(3)
        title = QLabel(p.title)
        title.setObjectName("citeTitle")
        title.setWordWrap(True)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        col.addWidget(title)

        meta = QLabel(self._citation_meta(p))
        meta.setObjectName("citeMeta")
        meta.setWordWrap(True)
        meta.setTextFormat(Qt.TextFormat.PlainText)
        col.addWidget(meta)
        h.addLayout(col, 1)

        article_url = preferred_article_url(p)
        if article_url:
            btn = QPushButton("原文 ↗")
            btn.setObjectName("linkBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(
                "通过正式 DOI 打开这篇被引文献" if formal_doi(p.doi) else "在浏览器中打开这篇被引文献"
            )
            btn.clicked.connect(lambda _=False, url=article_url: safe_open_url(url))
            h.addWidget(btn, 0, Qt.AlignmentFlag.AlignTop)
        return row, title, meta, p
