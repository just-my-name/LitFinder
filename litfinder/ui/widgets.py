"""Reusable widgets: ChevronCombo, labels, highlighted/elided texts, PaperCard (v1.3)."""
from __future__ import annotations

import html
import re
import unicodedata

from PySide6.QtCore import QEvent, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from ..core.mathtext import has_latex, render_math_text
from ..core.models import Paper
from ..core.textutil import (
    arxiv_abs_url,
    formal_doi,
    formal_doi_link,
    is_anonymous_author,
    preferred_article_url,
)

_HIGHLIGHT_STYLE = "background-color:#FFE066;color:#172033;"


class ChevronCombo(QComboBox):
    """Compact combo box that paints a small chevron (font-independent)."""

    def wheelEvent(self, event):  # noqa: N802 (Qt naming)
        # Sort/page-size combos are inside the scrolling tool panel.  Changing
        # them from the wheel caused accidental re-searches while scrolling;
        # options now change only by clicking or keyboard.
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor("#7D8AA0"), 1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        x = self.width() - 16
        y = self.height() // 2 - 1
        painter.drawLine(x - 4, y, x, y + 4)
        painter.drawLine(x, y + 4, x + 4, y)
        painter.end()


class ClickableLabel(QLabel):
    """A label that emits clicked() on a real click, not on a drag-selection.

    Selectable text is handled by QLabel itself.  We only fire clicked() when
    the left button was released close to where it was pressed AND no text is
    selected, so mouse-dragging to copy a first affiliation does not toggle it.
    """

    clicked = Signal()

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._press_pos = None

    @staticmethod
    def _event_pos(event):
        try:
            return event.position().toPoint()
        except Exception:
            return event.pos()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = self._event_pos(event)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        press = self._press_pos
        self._press_pos = None
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        moved = 0
        if press is not None:
            moved = (self._event_pos(event) - press).manhattanLength()
        if self.hasSelectedText():
            return  # drag selection / double-click selected a word: keep it
        if moved <= QApplication.startDragDistance():
            self.clicked.emit()
            event.accept()


def _escaped(text: str) -> str:
    return html.escape(text or "").replace("\n", "<br>")


def highlight_html_fragment(fragment: str, term: str = "") -> str:
    """Highlight literal text nodes of generated rich text, never its tags.

    Used for rendered LaTeX (``<sup>``/``<sub>``/``<i>``); each text node is
    unescaped → highlighted safely → escaped again, while tags pass through.
    """
    if not fragment:
        return ""
    if not term:
        return fragment
    out: list[str] = []
    for part in re.split(r"(<[^>]+>)", fragment):
        if not part:
            continue
        if part.startswith("<") and part.endswith(">"):
            out.append(part)
        else:
            out.append(highlight_text_html(html.unescape(part), term))
    return "".join(out)


def highlight_text_html(text: str, term: str = "") -> str:
    """Return safe rich text with every occurrence of ``term`` highlighted.

    Matching is literal, case-insensitive (same as an ordinary browser find).
    The original text is preserved; only a yellow span is wrapped around each
    matched substring (never around HTML tags / escaped entities).
    """
    text = text or ""
    if not term:
        return _escaped(text)
    try:
        pattern = re.compile(re.escape(term), re.IGNORECASE)
    except re.error:
        return _escaped(text)
    parts: list[str] = []
    last = 0
    for m in pattern.finditer(text):
        if m.start() == m.end():
            continue
        parts.append(_escaped(text[last:m.start()]))
        parts.append(
            f'<span style="{_HIGHLIGHT_STYLE}">{_escaped(m.group(0))}</span>'
        )
        last = m.end()
    parts.append(_escaped(text[last:]))
    return "".join(parts)


def safe_open_url(url: str) -> bool:
    """Open a URL in the default browser; only http(s) is allowed."""
    if not url:
        return False
    u = QUrl(url)
    if u.scheme().lower() not in ("http", "https"):
        return False
    return QDesktopServices.openUrl(u)


def _button(text: str, object_name: str, tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(object_name)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        b.setToolTip(tooltip)
    return b


def _affiliation_key(text: str) -> str:
    """Normalise an affiliation for numbering/deduplication (case/punctuation)."""
    s = unicodedata.normalize("NFKC", text or "").casefold()
    s = s.replace("–", "-").replace("—", "-")
    return re.sub(r"[^\w]+", "", s)


def authors_html(paper: Paper, term: str = "") -> str:
    """Compact authors + numbered affiliations rich text.

    All authors stay inline, comma-separated, with superscript affiliation
    numbers.  Distinct affiliations follow on separate lines, numbered in
    first-seen order.  An author without a known affiliation gets no
    superscript.  Literal ``term`` matches are highlighted in both names and
    affiliations.
    """
    authors = [a for a in paper.authors if (a.name or "").strip()]
    if not authors:
        return '<span style="color:#8B97AB">该来源未提供作者信息。</span>'

    name_style = "color:#1E293B;font-weight:600"
    sup_style = "color:#3157B7;font-weight:600"
    aff_num_style = "color:#3157B7;font-weight:600"
    aff_text_style = "color:#475569"

    affiliations: list[str] = []
    affiliation_numbers: dict[str, int] = {}
    author_parts: list[str] = []
    for a in authors:
        name = (a.name or "").strip()
        part = f'<span style="{name_style}">{highlight_text_html(name, term)}</span>'
        numbers: list[str] = []
        seen_for_author: set[str] = set()
        for raw_aff in (a.affiliations or []):
            aff = (raw_aff or "").strip()
            key = _affiliation_key(aff)
            if not key or key in seen_for_author:
                continue
            seen_for_author.add(key)
            if key not in affiliation_numbers:
                affiliations.append(aff)
                affiliation_numbers[key] = len(affiliations)
            numbers.append(str(affiliation_numbers[key]))
        if numbers:
            part += f'<sup style="{sup_style}">{",".join(numbers)}</sup>'
        author_parts.append(part)

    # One continuous author paragraph: ", " between names, no per-author <br>.
    body = ", ".join(author_parts)
    if affiliations:
        aff_rows = []
        for number, aff in enumerate(affiliations, 1):
            aff_rows.append(
                f'<span style="{aff_num_style}">{number}.</span> '
                f'<span style="{aff_text_style}">{highlight_text_html(aff, term)}</span>'
            )
        body += "<br>" + "<br>".join(aff_rows)
    else:
        body += (
            '<br><span style="color:#94A3B8">'
            "该来源未提供作者单位信息（预印本常见）。</span>"
        )
    if any(is_anonymous_author(a.name) for a in authors):
        body += (
            '<br><span style="color:#B45309">'
            "提示：部分作者在数据源中被标为 Anonymous（原样显示）。</span>"
        )
    return body


def first_affiliation(paper: Paper) -> str:
    """First affiliation listed for the first author that has one."""
    for a in paper.authors:
        for aff in (a.affiliations or []):
            text = (aff or "").strip()
            if text:
                return text
    return ""


def year_month(paper: Paper) -> str:
    """Compact publication time shown on the face: YYYY-MM (or YYYY)."""
    date = (paper.date or "").strip()
    m = re.match(r"(\d{4})(?:[-/.](\d{1,2}))?", date)
    if m:
        if m.group(2):
            try:
                mm = int(m.group(2))
                if 1 <= mm <= 12:
                    return f"{m.group(1)}-{mm:02d}"
            except ValueError:
                pass
        return m.group(1)
    if paper.year:
        return str(paper.year)
    return "日期未知"


class ElidedLabel(QLabel):
    """A non-interactive label elided to a maximum pixel width (term-aware).

    Used for the journal in the compact meta row.  If the current find term
    actually occurs in the full venue text, the label exposes the full text
    (wrapping inside its maximum width) so the matched word can be highlighted
    instead of silently cutting it off with an ellipsis.
    """

    def __init__(self, max_width: int = 260, parent=None):
        super().__init__(parent)
        self._max_width = max_width
        self._full_text = ""
        self._term = ""
        self.setWordWrap(False)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def set_content(self, text: str, term: str = "") -> None:
        self._full_text = text or ""
        self._term = term or ""
        self._refresh()

    def _refresh(self) -> None:
        if not self._full_text:
            self.setText("")
            return
        fm = QFontMetrics(self.font())
        if self._term and self._term.casefold() in self._full_text.casefold():
            self.setWordWrap(True)
            self.setMaximumWidth(self._max_width)
            plain = self._full_text
        else:
            self.setWordWrap(False)
            self.setMaximumWidth(16777215)
            plain = fm.elidedText(self._full_text, Qt.TextElideMode.ElideRight, self._max_width)
        if self._term:
            self.setTextFormat(Qt.TextFormat.RichText)
            self.setText(highlight_text_html(plain, self._term))
        else:
            self.setTextFormat(Qt.TextFormat.PlainText)
            self.setText(plain)
        self.updateGeometry()

    def changeEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.FontChange and self._full_text:
            self._refresh()
        super().changeEvent(event)


class ElidedClickableLabel(ClickableLabel):
    """Clickable first-affiliation label.

    Collapsed: elided to the current available width with "...".  Expanded:
    the full text wraps in place.  It auto-refreshes when its width or font
    changes (window resize / Ctrl+wheel zoom).
    """

    def __init__(self, parent=None):
        super().__init__("", parent)
        self._full_text = ""
        self._term = ""
        self._expanded = False
        self._refreshing = False
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(80)
        self.setTextFormat(Qt.TextFormat.PlainText)
        # Selectable (copy first affiliation with the mouse) while staying clickable.
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def set_content(self, text: str, expanded: bool, term: str = "") -> None:
        self._full_text = text or ""
        self._expanded = bool(expanded)
        self._term = term or ""
        self.setWordWrap(self._expanded)
        self._refresh()

    def _refresh(self) -> None:
        if self._refreshing or not self._full_text:
            return
        self._refreshing = True
        try:
            if self._expanded:
                plain = self._full_text
            else:
                fm = QFontMetrics(self.font())
                avail = max(60, self.width() - 4)
                plain = fm.elidedText(self._full_text, Qt.TextElideMode.ElideRight, avail)
            if self._term:
                self.setTextFormat(Qt.TextFormat.RichText)
                self.setText(highlight_text_html(plain, self._term))
            else:
                self.setTextFormat(Qt.TextFormat.PlainText)
                self.setText(plain)
            self.updateGeometry()
        finally:
            self._refreshing = False

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self._full_text and not self._expanded:
            self._refresh()

    def changeEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.FontChange and self._full_text:
            self._refresh()
        super().changeEvent(event)


class PaperCard(QFrame):
    """Result card (v1.3).

    Compact face: title, YYYY-MM, then ONE meta row with journal + citations +
    first affiliation.  The first affiliation is the only clickable text: it
    expands/collapses only itself.  Details (abstract etc.) are toggled by the
    explicit expand button.  Data source badges live only inside the detail.
    """

    zotero_requested = Signal(object)
    citations_requested = Signal(object)
    translation_requested = Signal(object)
    _VENUE_MAX_PX = 260

    def __init__(self, paper: Paper, index: int, parent=None, expanded: bool = False):
        super().__init__(parent)
        self.paper = paper
        self.index = index
        self._expanded = False
        self._unit_expanded = False
        self._find_term = ""
        self._first_aff = first_affiliation(paper)
        self._venue_full = ""
        self._abstract_plain = ""
        self._title_has_math = has_latex(self.paper.title or "")
        self._title_rendered = (
            render_math_text(self.paper.title or "") if self._title_has_math else ""
        )
        self._abstract_has_math = False
        self._abstract_rendered = ""
        self._translation: dict | None = None
        self._translating = False
        self._translation_visible = False
        self.setObjectName("paperCard")
        self._build()
        self.set_expanded(bool(expanded))

    # ------------------------------------------------------------------
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 13, 14, 11)
        outer.setSpacing(4)

        # ---- header: index | title (wraps) | year-month ----
        top = QHBoxLayout()
        top.setSpacing(8)
        num = QLabel(f"{self.index:02d}" if self.index < 1000 else str(self.index))
        num.setObjectName("paperIndex")
        num.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        num.setFixedWidth(22)
        top.addWidget(num)

        self.title_label = QLabel(self.paper.title)
        self.title_label.setObjectName("paperTitle")
        self.title_label.setWordWrap(True)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._update_title_text("")
        top.addWidget(self.title_label, 1)

        self.date_label = QLabel(year_month(self.paper))
        self.date_label.setObjectName("paperDate")
        self.date_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.date_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.date_label.setToolTip(f"发表日期：{self.paper.date or '未知'}")
        self.date_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        top.addWidget(self.date_label)
        outer.addLayout(top)

        # ---- ONE meta row: journal | cited count | first affiliation ----
        meta = QHBoxLayout()
        meta.setSpacing(8)
        meta.setContentsMargins(30, 0, 0, 0)

        kind = (self.paper.kind or "").lower()
        venue_text = (self.paper.venue or "").strip()
        if venue_text:
            if kind == "preprint" or venue_text.lower().startswith("arxiv"):
                venue_prefix = "预印本"
            elif kind == "proceedings":
                venue_prefix = "会议"
            else:
                venue_prefix = "期刊"
            self._venue_full = f"{venue_prefix} · {venue_text}"
            self.venue_label = ElidedLabel(self._VENUE_MAX_PX)
            self.venue_label.setObjectName("paperVenue")
            self.venue_label.setToolTip(self._venue_full)
            meta.addWidget(self.venue_label, 0, Qt.AlignmentFlag.AlignTop)
        else:
            self.venue_label = QLabel("期刊信息未提供")
            self.venue_label.setObjectName("paperVenueMissing")
            self.venue_label.setToolTip("该数据源未提供发表期刊 / 会议 / 预印本平台信息")
            self.venue_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            meta.addWidget(self.venue_label, 0, Qt.AlignmentFlag.AlignTop)

        has_cited = self.paper.cited_by is not None
        cite_btn = QPushButton(f"被引 {self.paper.cited_by}" if has_cited else "被引 —")
        cite_btn.setObjectName("citedBtn")
        cite_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cite_btn.setToolTip(
            "点击查看被引文献列表" if has_cited
            else "当前来源未提供被引次数（不是 0）；点击查看被引文献列表"
        )
        cite_btn.clicked.connect(lambda: self.citations_requested.emit(self.paper))
        meta.addWidget(cite_btn, 0, Qt.AlignmentFlag.AlignTop)

        self.first_unit_label = ElidedClickableLabel()
        self.first_unit_label.setObjectName("firstUnitLabel")
        self.first_unit_label.clicked.connect(self.toggle_unit)
        meta.addWidget(self.first_unit_label, 1)
        outer.addLayout(meta)

        # ---- action buttons ----
        actions = QHBoxLayout()
        actions.setSpacing(2)
        actions.addStretch(1)
        primary_url = preferred_article_url(self.paper)
        self._primary_url = primary_url
        has_formal_doi = bool(formal_doi(self.paper.doi))
        if primary_url:
            tooltip = "在浏览器中打开原文页面"
            if has_formal_doi:
                doi_url = formal_doi_link(self.paper.doi)
                if primary_url != doi_url:
                    tooltip = (
                        f"已修正出版社链接：{primary_url}\n"
                        f"正式 DOI：{doi_url}"
                    )
                else:
                    tooltip = f"通过正式 DOI 打开出版社页面：{primary_url}"
            b = _button("原文 ↗", "linkBtn", tooltip)
            b.clicked.connect(lambda _=False, url=primary_url: safe_open_url(url))
            actions.addWidget(b)
            if has_formal_doi:
                ax_url = arxiv_abs_url(self.paper)
                if ax_url and ax_url != primary_url:
                    b = _button("arXiv ↗", "linkBtn", "打开 arXiv 预印本页面")
                    b.clicked.connect(lambda _=False, url=ax_url: safe_open_url(url))
                    actions.addWidget(b)
        if self.paper.pdf_url and self.paper.pdf_url != primary_url:
            b = _button("PDF ↗", "linkBtn", "打开 PDF")
            b.clicked.connect(lambda _=False, url=self.paper.pdf_url: safe_open_url(url))
            actions.addWidget(b)
        elif self.paper.oa_url and self.paper.oa_url != primary_url:
            b = _button("OA 全文 ↗", "linkBtn", "打开开放获取全文")
            b.clicked.connect(lambda _=False, url=self.paper.oa_url: safe_open_url(url))
            actions.addWidget(b)
        self.zotero_btn = _button(
            "导入 Zotero",
            "zoteroBtn",
            "一键导入到 Zotero 桌面端（可选保存到哪个分类）",
        )
        self.zotero_btn.clicked.connect(lambda: self.zotero_requested.emit(self.paper))
        actions.addWidget(self.zotero_btn)
        self.translate_btn = _button(
            "翻译",
            "translateBtn",
            "联网翻译标题与摘要（微软 Edge 免费翻译；机器翻译，仅供参考）",
        )
        self.translate_btn.clicked.connect(lambda: self.translation_requested.emit(self))
        actions.addWidget(self.translate_btn)
        self.toggle_btn = _button("展开 +", "toggleBtn", "点击展开 / 收起摘要与作者（第一单位请直接点击单位文字）")
        self.toggle_btn.clicked.connect(self.toggle)
        actions.addWidget(self.toggle_btn)
        outer.addLayout(actions)

        # ---- expandable detail: sources, abstract, authors, DOI (no journal repeat) ----
        self.detail = QFrame()
        self.detail.setObjectName("detailBox")
        dl = QVBoxLayout(self.detail)
        dl.setContentsMargins(14, 10, 14, 11)
        dl.setSpacing(4)

        sources = " · ".join(self.paper.sources) if self.paper.sources else "未知"
        self.sources_label = QLabel(f"数据来源：{sources}")
        self.sources_label.setObjectName("detailSources")
        self.sources_label.setTextFormat(Qt.TextFormat.PlainText)
        self.sources_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.sources_label.setWordWrap(True)
        dl.addWidget(self.sources_label)

        h1 = QLabel("摘要")
        h1.setObjectName("detailHeading")
        dl.addWidget(h1)
        abstract = self.paper.abstract.strip() if self.paper.abstract else ""
        self._abstract_plain = abstract or "该来源未提供摘要。可点击「原文」查看期刊或预印本页面。"
        self._abstract_has_math = has_latex(self._abstract_plain)
        self._abstract_rendered = (
            render_math_text(self._abstract_plain) if self._abstract_has_math else ""
        )
        self.abstract_label = QLabel(self._abstract_plain)
        self.abstract_label.setObjectName("abstractText")
        self.abstract_label.setWordWrap(True)
        self.abstract_label.setTextFormat(Qt.TextFormat.PlainText)
        self.abstract_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.abstract_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._update_abstract_text("")
        dl.addWidget(self.abstract_label)

        # ---- inline machine translation: title + abstract (hidden until 翻译 clicked) ----
        self.translation_box = QFrame()
        self.translation_box.setObjectName("translationBox")
        tb = QVBoxLayout(self.translation_box)
        tb.setContentsMargins(12, 9, 12, 10)
        tb.setSpacing(3)
        self.translation_note = QLabel("中文翻译 · 微软 Edge 翻译提供（机器翻译，仅供参考）")
        self.translation_note.setObjectName("translationNote")
        self.translation_note.setWordWrap(True)
        tb.addWidget(self.translation_note)
        self.translation_title_label = QLabel("")
        self.translation_title_label.setObjectName("translatedTitle")
        self.translation_title_label.setWordWrap(True)
        self.translation_title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.translation_title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.translation_title_label.setVisible(False)
        tb.addWidget(self.translation_title_label)
        self.translation_text_label = QLabel("")
        self.translation_text_label.setObjectName("translatedAbstract")
        self.translation_text_label.setWordWrap(True)
        self.translation_text_label.setTextFormat(Qt.TextFormat.PlainText)
        self.translation_text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.translation_text_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(self.translation_text_label)
        self.translation_box.setVisible(False)
        dl.addWidget(self.translation_box)

        dl.addSpacing(4)
        h2 = QLabel("作者与单位")
        h2.setObjectName("detailHeading")
        dl.addWidget(h2)
        self.authors_label = QLabel(authors_html(self.paper))
        self.authors_label.setObjectName("authorsText")
        self.authors_label.setTextFormat(Qt.TextFormat.RichText)
        self.authors_label.setWordWrap(True)
        self.authors_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.authors_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        dl.addWidget(self.authors_label)

        if self.paper.doi:
            doi_label = QLabel(f"DOI：{self.paper.doi}")
            doi_label.setObjectName("doiText")
            doi_label.setTextFormat(Qt.TextFormat.PlainText)
            doi_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            doi_label.setWordWrap(True)
            dl.addWidget(doi_label)

        outer.addWidget(self.detail)
        if self._venue_full:
            self.venue_label.set_content(self._venue_full, "")
        self._apply_first_unit()

    # ------------------------------------------------------------------
    def _apply_first_unit(self) -> None:
        base = "第一单位：" + (self._first_aff if self._first_aff else "未提供")
        unit_shown = bool(self._expanded or self._unit_expanded)
        self.first_unit_label.set_content(base, unit_shown, self._find_term)
        if not self._first_aff:
            self.first_unit_label.setToolTip("该来源未提供作者单位信息")
            self.first_unit_label.setCursor(Qt.CursorShape.ArrowCursor)
        elif self._expanded:
            self.first_unit_label.setToolTip("第一单位（卡片详情已展开；点「收起 -」可收起整张卡片）")
            self.first_unit_label.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.first_unit_label.setToolTip(
                base + ("\n点击收起第一单位" if self._unit_expanded else "\n点击展开完整第一单位")
            )
            self.first_unit_label.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_expanded(self, expanded: bool) -> None:
        """Open/close the detail area only (abstract, authors, sources, DOI)."""
        self._expanded = bool(expanded)
        if not self._expanded:
            self._unit_expanded = False  # collapsing the card also collapses the inline unit
            self._translation_visible = False
            self.translation_box.setVisible(False)
            if self._translation is not None and not self._translating:
                self.translate_btn.setText("翻译")
        self.detail.setVisible(self._expanded)
        self.toggle_btn.setText("收起 -" if self._expanded else "展开 +")
        self._apply_first_unit()
        # Force the card's own layout to settle now; otherwise the card keeps
        # its old height for one event-loop turn after a collapse and paints a
        # blank gap (flicker).
        self.layout().activate()

    def set_unit_expanded(self, expanded: bool) -> None:
        """Expand/collapse only the first-affiliation text in the meta row."""
        self._unit_expanded = bool(expanded)
        self._apply_first_unit()

    def toggle_unit(self) -> None:
        """Clicking the first affiliation toggles only that text, not the card."""
        if not self._first_aff or self._expanded:
            return
        self._unit_expanded = not self._unit_expanded
        self._apply_first_unit()

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def expand(self) -> None:
        self.set_expanded(True)

    # ---- inline machine translation (button sits beside 导入 Zotero) ----
    @staticmethod
    def _set_translation_text(label: QLabel, text: str, placeholder: str = "") -> None:
        """Show a translation, rendering inline TeX with the same lightweight
        renderer used for original titles/abstracts (safe Qt rich text)."""
        value = (text or "").strip()
        if value and has_latex(value):
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setText(render_math_text(value))
        else:
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setText(value or placeholder)

    def begin_translation(self) -> None:
        self._translating = True
        self._translation_visible = True
        self.translation_note.setText("中文翻译 · 微软 Edge 翻译提供（机器翻译，仅供参考）")
        self._set_translation_text(self.translation_title_label, "")
        self.translation_title_label.setVisible(False)
        self._set_translation_text(
            self.translation_text_label, "", "正在联网翻译标题与摘要…"
        )
        self.translation_box.setVisible(True)
        self.translate_btn.setText("翻译中…")
        self.translate_btn.setEnabled(False)

    def apply_translation_result(self, result: dict) -> None:
        self._translating = False
        self.translate_btn.setEnabled(True)
        if not result.get("ok"):
            self._translation = None
            self._translation_visible = True
            if not self._expanded:
                self.set_expanded(True)
            self.translation_note.setText("翻译失败")
            self.translation_title_label.setVisible(False)
            self._set_translation_text(
                self.translation_text_label,
                "",
                result.get("message") or "联网翻译失败，请稍后重试。",
            )
            self.translation_box.setVisible(True)
            self.translate_btn.setText("翻译")
            return
        self._translation = result
        self._translation_visible = True
        if not self._expanded:
            self.set_expanded(True)
        self.translation_note.setText("中文翻译 · 微软 Edge 翻译提供（机器翻译，仅供参考）")
        title = (result.get("title") or "").strip()
        self._set_translation_text(self.translation_title_label, title)
        self.translation_title_label.setVisible(bool(title))
        abstract = (result.get("abstract") or "").strip()
        self._set_translation_text(
            self.translation_text_label, abstract, "（该条未提供摘要，仅翻译标题）"
        )
        self.translation_box.setVisible(True)
        self.translate_btn.setText("收起翻译")

    def toggle_translation(self) -> None:
        if self._translation is None:
            return
        if self._translation_visible:
            self.translation_box.setVisible(False)
            self._translation_visible = False
            self.translate_btn.setText("翻译")
        else:
            if not self._expanded:
                self.set_expanded(True)
            self.translation_box.setVisible(True)
            self._translation_visible = True
            self.translate_btn.setText("收起翻译")
        self.layout().activate()

    # ---- in-window find highlighting ---------------------------------
    def _update_title_text(self, term: str = "") -> None:
        if self._title_has_math:
            self.title_label.setTextFormat(Qt.TextFormat.RichText)
            self.title_label.setText(
                highlight_html_fragment(self._title_rendered, term) if term
                else self._title_rendered
            )
        elif term:
            self.title_label.setTextFormat(Qt.TextFormat.RichText)
            self.title_label.setText(highlight_text_html(self.paper.title, term))
        else:
            self.title_label.setTextFormat(Qt.TextFormat.PlainText)
            self.title_label.setText(self.paper.title)

    def _update_abstract_text(self, term: str = "") -> None:
        if self._abstract_has_math:
            self.abstract_label.setTextFormat(Qt.TextFormat.RichText)
            self.abstract_label.setText(
                highlight_html_fragment(self._abstract_rendered, term) if term
                else self._abstract_rendered
            )
        elif term:
            self.abstract_label.setTextFormat(Qt.TextFormat.RichText)
            self.abstract_label.setText(highlight_text_html(self._abstract_plain, term))
        else:
            self.abstract_label.setTextFormat(Qt.TextFormat.PlainText)
            self.abstract_label.setText(self._abstract_plain)

    def set_find_term(self, term: str) -> None:
        term = term or ""
        if term == self._find_term:
            return
        self._find_term = term
        self._apply_find_highlights()

    def _apply_find_highlights(self) -> None:
        term = self._find_term
        self._update_title_text(term)
        if self._venue_full:
            self.venue_label.set_content(self._venue_full, term)
        self._update_abstract_text(term)
        self.authors_label.setText(authors_html(self.paper, term))
        self._apply_first_unit()

    def set_found(self, found: bool) -> None:
        self.setProperty("found", "true" if found else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mark_imported(self) -> None:
        self.zotero_btn.setText("已导入 ✓")
        self.zotero_btn.setEnabled(False)
