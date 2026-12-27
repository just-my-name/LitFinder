"""LitFinder main window (v1.1)."""
from __future__ import annotations

import gc
import html

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from .. import config as app_config
from ..core import zotero
from ..core.advanced import AdvancedQuery
from ..core.glossary import fill_query_template
from ..core.pipeline import LiteraturePipeline, SearchOptions, SearchOutcome
from ..core.sources import DEFAULT_ORDER
from ..theme import active_theme, apply_theme, logo_pixmap, repolish, resolve_theme_key
from ..workers import (
    QueryTranslationJob,
    SearchJob,
    TranslationJob,
    ZoteroImportJob,
    ZoteroProbeJob,
)
from .citations_dialog import CitationsDialog
from .dialogs import AboutDialog, QueryEditDialog, SettingsDialog, ZoteroTargetDialog
from .widgets import ChevronCombo, PaperCard

PAGE_WELCOME = 0
PAGE_RESULTS = 1
PAGE_SEARCHING = 2
PAGE_EMPTY = 3

SORT_LABELS = ["按相关性排序", "最新优先", "最高被引"]
SORT_MODES = ["relevance", "latest", "cited"]
LIMIT_CHOICES = [20, 50, 100]
DEFAULT_LIMIT_INDEX = 1  # 50 per source

# Keep the card layout frozen between native resize events; 100 ms was short
# enough that a busy event loop could thaw mid-drag and repeat the heavy reflow.
RESIZE_SETTLE_MS = 180

class MainWindow(QMainWindow):
    def __init__(self, config: dict | None = None, parent=None):
        super().__init__(parent)
        self.config = dict(config) if config is not None else app_config.load_config()
        self.config["theme_color"] = resolve_theme_key(self.config.get("theme_color"))
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, self.config["theme_color"])
        self.pipeline = LiteraturePipeline(self.config)
        self.setWindowTitle("LitFinder · 文献检索")

        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(1420, max(1000, int(avail.width() * 0.94)))
            h = min(900, max(620, int(avail.height() * 0.92)))
            self.resize(w, h)
        else:
            self.resize(1360, 860)
        self.setMinimumSize(1000, 600)

        self._job: SearchJob | None = None
        self._gen = 0
        self._papers: list = []
        self._cards: list[PaperCard] = []
        self._shown = 0
        self._chunk = 20
        self._imported_ids: set[int] = set()
        self._source_states: dict[str, dict] = {}
        self._import_job: ZoteroImportJob | None = None
        self._import_target: list = []
        self._zotero_probe: ZoteroProbeJob | None = None
        self._zotero_online = False
        self._zotero_probed = False
        self._last_outcome: SearchOutcome | None = None
        self._expand_override: bool | None = None
        self._all_expanded_state = bool(self.config.get("default_expanded", True))
        self._find_matches: list = []
        self._find_pos = -1
        self._find_highlight_card: PaperCard | None = None
        self._dock_drag_offset = None
        self._dock_dragging = False
        self._translation_jobs: dict = {}       # TranslationJob -> (card, paper)
        self._translation_cache: dict[int, dict] = {}  # id(paper) -> payload
        self._query_translation_job: QueryTranslationJob | None = None
        self._query_translation_token = 0
        self._resize_freeze_active = False
        self._resize_anchor = None  # (card, offset from viewport top) during a resize
        self._view_anchor = None    # current top visible card/offset before any resize
        self._startup_restore_done = False
        self._window_was_minimized = False

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._clear_toast)
        self._resize_settle_timer = QTimer(self)
        self._resize_settle_timer.setSingleShot(True)
        self._resize_settle_timer.setInterval(RESIZE_SETTLE_MS)
        self._resize_settle_timer.timeout.connect(self._finish_resize_freeze)

        self._build_ui()
        self._restore_search_preferences()
        self._restore_source_selection()
        self.installEventFilter(self)  # freeze main layout during live window resize
        self._setup_shortcuts()
        self._setup_font_zoom_footer()

        QTimer.singleShot(250, self._probe_zotero)
        # non-blocking periodic check: detect Zotero starting later (every 10 seconds)
        self._zotero_timer = QTimer(self)
        self._zotero_timer.setInterval(10000)
        self._zotero_timer.timeout.connect(self._probe_zotero)
        self._zotero_timer.start()
        QTimer.singleShot(0, self.search_input.setFocus)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._apply_advanced_placeholder_color()
        if not self._startup_restore_done:
            self._startup_restore_done = True
            QTimer.singleShot(0, self._auto_restore_last_search)

    def _apply_advanced_placeholder_color(self) -> None:
        """Qt 6.3 ignores QSS placeholder-text-color; re-apply after polish."""
        color = QColor("#AEB9C9")
        for field in getattr(self, "_adv_fields", []):
            palette = field.palette()
            palette.setColor(QPalette.ColorRole.PlaceholderText, color)
            field.setPalette(palette)

    def _auto_restore_last_search(self) -> None:
        """On first show, auto-run the remembered query if the setting is on."""
        if not self.config.get("remember_last_search", True):
            return
        last = str(self.config.get("last_search_query", "") or "").strip()
        if not last or self._job is not None or self.search_input.text().strip():
            return
        self.search_input.setText(last)
        self._start_search()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)

        v = QVBoxLayout(root)
        v.setContentsMargins(24, 16, 24, 10)
        v.setSpacing(10)

        # ---------- slim header ----------
        header = QHBoxLayout()
        header.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(40))
        logo.setFixedSize(40, 40)
        header.addWidget(logo)

        tbox = QVBoxLayout()
        tbox.setSpacing(0)
        title = QLabel("LitFinder")
        title.setObjectName("appTitle")
        tbox.addWidget(title)
        subtitle = QLabel("多源文献检索")
        subtitle.setObjectName("appSubtitle")
        subtitle.setWordWrap(True)
        tbox.addWidget(subtitle)
        header.addLayout(tbox, 1)

        self.sidebar_toggle_btn = QPushButton("隐藏工具")
        self.sidebar_toggle_btn.setObjectName("ghostBtn")
        self.sidebar_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_toggle_btn.setToolTip("隐藏 / 显示左侧的检索工具区")
        self.sidebar_toggle_btn.clicked.connect(self._toggle_sidebar)
        header.addWidget(self.sidebar_toggle_btn)

        self.zotero_status = QPushButton("○ 检测 Zotero…")
        self.zotero_status.setObjectName("zoteroStatus")
        self.zotero_status.setCursor(Qt.CursorShape.PointingHandCursor)
        self.zotero_status.setToolTip("点击重新检测本机 Zotero")
        self.zotero_status.clicked.connect(self._on_zotero_status_clicked)
        header.addWidget(self.zotero_status)

        settings_btn = QPushButton("设置")
        settings_btn.setObjectName("ghostBtn")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.clicked.connect(self._open_settings)
        header.addWidget(settings_btn)

        about_btn = QPushButton("关于")
        about_btn.setObjectName("ghostBtn")
        about_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        about_btn.clicked.connect(self._open_about)
        header.addWidget(about_btn)
        v.addLayout(header)

        # ---------- right: results panel (white panel on tinted window bg) ----
        self.results_panel = QFrame()
        self.results_panel.setObjectName("resultsPanel")
        rp = QVBoxLayout(self.results_panel)
        rp.setContentsMargins(18, 14, 16, 10)
        rp.setSpacing(8)

        self.results_header = QWidget()
        rh = QHBoxLayout(self.results_header)
        rh.setContentsMargins(2, 0, 2, 0)
        rh.setSpacing(8)
        self.result_title = QLabel("检索结果")
        self.result_title.setObjectName("resultTitle")
        rh.addWidget(self.result_title)
        self.result_count = QLabel("")
        self.result_count.setObjectName("resultCount")
        self.result_count.setWordWrap(True)
        rh.addWidget(self.result_count)
        rh.addStretch(1)
        self.expand_all_btn = QPushButton("全部收起")
        self.expand_all_btn.setObjectName("expandAllBtn")
        self.expand_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expand_all_btn.setEnabled(False)
        self.expand_all_btn.clicked.connect(self._toggle_all_expanded)
        rh.addWidget(self.expand_all_btn)
        self._update_all_expanded_button()
        self.import_all_btn = QPushButton("全部导入 Zotero")
        self.import_all_btn.setObjectName("zoteroAllBtn")
        self.import_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_all_btn.setEnabled(False)
        self.import_all_btn.setToolTip("把当前全部检索结果导入 Zotero（可选择目标目录）")
        self.import_all_btn.clicked.connect(self._import_all)
        rh.addWidget(self.import_all_btn)
        self.results_header.setVisible(False)
        rp.addWidget(self.results_header)

        self._build_find_bar()
        rp.addWidget(self.find_bar)

        self.notice_bar = QFrame()
        self.notice_bar.setObjectName("noticeBar")
        nb = QHBoxLayout(self.notice_bar)
        nb.setContentsMargins(0, 0, 4, 0)
        nb.setSpacing(0)
        self.banner = QLabel("")
        self.banner.setObjectName("noticeText")
        self.banner.setWordWrap(True)
        self.banner.setTextFormat(Qt.TextFormat.RichText)
        self.banner.setOpenExternalLinks(True)
        self.banner.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        nb.addWidget(self.banner, 1)
        self.notice_close_btn = QPushButton("×")
        self.notice_close_btn.setObjectName("noticeCloseBtn")
        self.notice_close_btn.setToolTip("关闭提示")
        self.notice_close_btn.setAccessibleName("关闭提示")
        self.notice_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.notice_close_btn.clicked.connect(self._hide_notice)
        nb.addWidget(self.notice_close_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.notice_bar.setVisible(False)
        rp.addWidget(self.notice_bar)

        self.progress = QProgressBar()
        self.progress.setObjectName("busyBar")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(3)
        self.progress.setVisible(False)
        rp.addWidget(self.progress)

        self.stack = QStackedWidget()
        self.welcome_page = self._make_welcome_page()
        self.results_page = self._make_results_page()
        self.searching_page = self._make_searching_page()
        self.empty_page = self._make_empty_page()
        self.stack.addWidget(self.welcome_page)    # 0
        self.stack.addWidget(self.results_page)    # 1
        self.stack.addWidget(self.searching_page)  # 2
        self.stack.addWidget(self.empty_page)      # 3
        self.stack.setCurrentIndex(PAGE_WELCOME)
        rp.addWidget(self.stack, 1)

        v.addWidget(self.results_panel, 1)

        # ---------- footer ----------
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.toast_label = QLabel("")
        self.toast_label.setObjectName("toast")
        foot.addWidget(self.toast_label)
        foot.addStretch(1)
        note = QLabel("直连官方 API · 无第三方中转 · 题录版权归原出版方")
        note.setObjectName("footerNote")
        foot.addWidget(note)
        self.zoom_footer_label = QLabel(f"v{__version__} · 显示比例 100%")
        self.zoom_footer_label.setObjectName("footerNote")
        foot.addWidget(self.zoom_footer_label)
        v.addLayout(foot)

        # ---------- left tool dock ----------
        self._build_tool_dock()

    def _build_tool_dock(self) -> None:
        self.dock = QDockWidget("LitFinder · 检索工具", self)
        self.dock.setObjectName("toolDock")
        self.dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea)
        self.dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.dock.setTitleBarWidget(QWidget())  # custom header with drag support

        self.dock_body = body = QWidget()
        body.setObjectName("dockBody")
        body.setMinimumWidth(300)
        body.setMaximumWidth(380)
        bv = QVBoxLayout(body)
        bv.setContentsMargins(10, 10, 10, 8)
        bv.setSpacing(8)

        self.dock_header = QWidget()
        self.dock_header.setObjectName("dockHeader")
        self.dock_header.installEventFilter(self)
        hdr = QHBoxLayout(self.dock_header)
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(3)
        self.dock_title = QLabel("检索工具")
        self.dock_title.setObjectName("dockTitle")
        self.dock_title.setToolTip("工具区浮动时，按住这里可以拖动窗口")
        self.dock_title.installEventFilter(self)
        hdr.addWidget(self.dock_title)
        hdr.addStretch(1)
        self.dock_float_btn = QPushButton("取消停靠")
        self.dock_float_btn.setObjectName("dockSmallBtn")
        self.dock_float_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dock_float_btn.setToolTip("取消停靠：把工具区变成可拖动的独立窗口")
        self.dock_float_btn.clicked.connect(self._toggle_dock_float)
        hdr.addWidget(self.dock_float_btn)
        self.dock_hide_btn = QPushButton("隐藏")
        self.dock_hide_btn.setObjectName("dockSmallBtn")
        self.dock_hide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dock_hide_btn.setToolTip("隐藏左侧工具区（用顶部「显示工具」恢复）")
        self.dock_hide_btn.clicked.connect(self.dock.hide)
        hdr.addWidget(self.dock_hide_btn)
        bv.addWidget(self.dock_header)

        self.tool_scroll = QScrollArea()
        self.tool_scroll.setObjectName("toolScroll")
        self.tool_scroll.setWidgetResizable(True)
        self.tool_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.tool_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tool_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        inner = QWidget()
        inner.setObjectName("toolInner")
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 4, 4)
        iv.setSpacing(10)

        card = QFrame()
        card.setObjectName("searchCard")
        c = QVBoxLayout(card)
        c.setContentsMargins(14, 12, 14, 12)
        c.setSpacing(8)

        # ---- 1) keyword + search button ----
        kw_label = QLabel("关键词")
        kw_label.setObjectName("fieldLabel")
        c.addWidget(kw_label)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("searchInput")
        self.search_input.setPlaceholderText("中文 / 英文关键词，可混用")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumHeight(42)
        self.search_input.returnPressed.connect(self._start_search)
        self.search_input.textChanged.connect(self._on_input_changed)
        c.addWidget(self.search_input)

        btnrow = QHBoxLayout()
        btnrow.setSpacing(8)
        self.search_btn = QPushButton("检索")
        self.search_btn.setObjectName("searchButton")
        self.search_btn.setMinimumHeight(42)
        self.search_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_btn.clicked.connect(self._on_search_button_clicked)
        btnrow.addWidget(self.search_btn, 1)

        self.adv_toggle_btn = QPushButton("高级检索 +")
        self.adv_toggle_btn.setObjectName("advToggleBtn")
        self.adv_toggle_btn.setCheckable(True)
        self.adv_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.adv_toggle_btn.setToolTip("展开高级筛选：标题、摘要、作者、期刊、最低被引次数")
        self.adv_toggle_btn.toggled.connect(self._on_adv_toggled)
        btnrow.addWidget(self.adv_toggle_btn)
        c.addLayout(btnrow)

        hint = QLabel(
            "搜标题 / 摘要 / 全文（各源略有差异）。默认 AND：空格、逗号(, ，)、顿号(、)、分号(; ；)"
            "都算 AND（都要命中）；也可写 AND / & / 且 / 并且。"
            "OR：OR / | / 或 / 或者（任一命中）；双引号保留完整短语。"
            "中文自动转英文；未收录词会自动尝试微软翻译并弹窗确认。"
        )
        hint.setObjectName("tinyNote")
        hint.setWordWrap(True)
        hint.setToolTip(
            "内置中文词典未收录的词会在点击搜索后自动尝试微软翻译（只发送这些未知短词），"
            "翻译结果仍会弹窗让你确认或修改，不会直接发送。\n"
            "各源检索范围略有不同：OpenAlex 搜标题/摘要/全文（单词查询还会补摘要池），"
            "arXiv 搜全部字段，DOAJ 搜文章元数据，Crossref 主要按题录相关度（多数记录不提供摘要）。"
            "鼠标停在数据源按钮上可看学科倾向：INSPIRE-HEP 偏物理；Europe PMC 偏生医；"
            "DataCite/HAL 是多学科档案。"
            "每个源只取「每源结果」上限内的条目，所以不是学术全库。"
        )
        c.addWidget(hint)

        # ---- 2) advanced panel (directly under the search box/button) ----
        self.adv_panel = QFrame()
        self.adv_panel.setObjectName("advPanel")
        av = QVBoxLayout(self.adv_panel)
        av.setContentsMargins(10, 8, 10, 10)
        av.setSpacing(4)
        ah = QHBoxLayout()
        al = QLabel("高级筛选")
        al.setObjectName("detailHeading")
        ah.addWidget(al)
        ah.addStretch(1)
        clear_btn = QPushButton("清空")
        clear_btn.setObjectName("linkBtn")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setToolTip("清空所有高级条件")
        clear_btn.clicked.connect(self._clear_advanced)
        ah.addWidget(clear_btn)
        av.addLayout(ah)

        def add_adv_field(label_text: str, attr: str, placeholder: str) -> QLineEdit:
            lab = QLabel(label_text)
            lab.setObjectName("advLabel")
            av.addWidget(lab)
            ed = QLineEdit()
            ed.setObjectName("advInput")
            ed.setPlaceholderText(placeholder)
            pal = ed.palette()
            pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#AEB9C9"))
            ed.setPalette(pal)
            ed.returnPressed.connect(self._start_search)
            ed.textChanged.connect(self._on_adv_changed)
            setattr(self, attr, ed)
            av.addWidget(ed)
            return ed

        self.adv_title = add_adv_field("标题包含", "adv_title", "More Is Different")
        self.adv_abstract = add_adv_field("摘要包含", "adv_abstract", "physics")
        self.adv_author = add_adv_field("作者", "adv_author", "Albert Einstein")
        self.adv_venue = add_adv_field("期刊 / 会议", "adv_venue", "Nature")

        mic_lab = QLabel("最低被引次数")
        mic_lab.setObjectName("advLabel")
        av.addWidget(mic_lab)
        mic_row = QHBoxLayout()
        mic_row.setSpacing(6)
        self.adv_cites = QLineEdit()
        self.adv_cites.setObjectName("advInput")
        self.adv_cites.setPlaceholderText("不限")
        pal = self.adv_cites.palette()
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#AEB9C9"))
        self.adv_cites.setPalette(pal)
        self.adv_cites.setFixedWidth(78)
        self.adv_cites.setMaxLength(8)
        self.adv_cites.textChanged.connect(self._on_adv_changed)
        self.adv_cites.returnPressed.connect(self._start_search)
        mic_row.addWidget(self.adv_cites)
        mic_hint = QLabel("留空 = 不限（依赖来源是否提供被引数）")
        mic_hint.setObjectName("tinyNote")
        mic_hint.setWordWrap(True)
        mic_row.addWidget(mic_hint, 1)
        av.addLayout(mic_row)

        adv_note = QLabel("填写任一条件即可检索，主关键词可留空。OpenAlex 的字段筛选最精确，其他来源会尽量匹配并在本地二次筛选。")
        adv_note.setObjectName("tinyNote")
        adv_note.setWordWrap(True)
        av.addWidget(adv_note)

        self._adv_fields = [self.adv_title, self.adv_abstract, self.adv_author, self.adv_venue, self.adv_cites]
        self.adv_panel.setVisible(False)
        c.addWidget(self.adv_panel)

        # ---- query hint + edit button (below advanced panel) ----
        self.query_hint_box = QWidget()
        qh = QHBoxLayout(self.query_hint_box)
        qh.setContentsMargins(0, 0, 0, 0)
        qh.setSpacing(4)
        self.query_hint = QLabel("")
        self.query_hint.setObjectName("queryHint")
        self.query_hint.setWordWrap(True)
        self.query_hint.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        qh.addWidget(self.query_hint, 1)
        self.edit_query_btn = QPushButton("修改检索式")
        self.edit_query_btn.setObjectName("linkBtn")
        self.edit_query_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_query_btn.setToolTip("编辑将要发送给数据源的检索式")
        self.edit_query_btn.clicked.connect(self._edit_query)
        qh.addWidget(self.edit_query_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.query_hint_box.setVisible(False)
        c.addWidget(self.query_hint_box)

        # ---- 3) year / sort / page size ----
        sep = QFrame()
        sep.setObjectName("sepLine")
        sep.setFixedHeight(1)
        c.addWidget(sep)

        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        form.setColumnStretch(1, 1)

        y_label = QLabel("年份")
        y_label.setObjectName("fieldLabel")
        form.addWidget(y_label, 0, 0)
        y_row = QHBoxLayout()
        y_row.setSpacing(4)
        self.year_from = QLineEdit()
        self.year_from.setObjectName("yearInput")
        self.year_from.setPlaceholderText("起始")
        self.year_from.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.year_from.setMaxLength(4)
        self.year_from.setFixedWidth(58)
        y_row.addWidget(self.year_from)
        y_dash = QLabel("–")
        y_dash.setObjectName("yearDash")
        y_row.addWidget(y_dash)
        self.year_to = QLineEdit()
        self.year_to.setObjectName("yearInput")
        self.year_to.setPlaceholderText("截止")
        self.year_to.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.year_to.setMaxLength(4)
        self.year_to.setFixedWidth(58)
        y_row.addWidget(self.year_to)
        y_row.addStretch(1)
        form.addLayout(y_row, 0, 1)

        s_label = QLabel("排序")
        s_label.setObjectName("fieldLabel")
        form.addWidget(s_label, 1, 0)
        self.sort_combo = ChevronCombo()
        self.sort_combo.setObjectName("compactCombo")
        self.sort_combo.addItems(SORT_LABELS)
        self.sort_combo.setCurrentIndex(1)  # v1.10 default: 最新优先 (latest)
        self.sort_combo.setMinimumWidth(150)
        self.sort_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.sort_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sort_combo.setToolTip(
            "按相关性排序 = 综合各数据源的相关性排名。\n"
            "切换排序会自动重新检索：OpenAlex / Crossref / arXiv / DOAJ / INSPIRE-HEP / "
            "Europe PMC 支持最新与被引排序（DOAJ 最新按收录时间）；DataCite/HAL 最新按"
            "收录/发表年，不提供被引排序；Semantic Scholar 普通检索仍按相关度。"
        )
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        form.addWidget(self.sort_combo, 1, 1)

        l_label = QLabel("每源结果")
        l_label.setObjectName("fieldLabel")
        form.addWidget(l_label, 2, 0)
        self.limit_combo = ChevronCombo()
        self.limit_combo.setObjectName("compactCombo")
        self.limit_combo.addItems([f"{n} 条" for n in LIMIT_CHOICES])
        self.limit_combo.setCurrentIndex(DEFAULT_LIMIT_INDEX)
        self.limit_combo.setMinimumWidth(150)
        self.limit_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.limit_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.limit_combo.setToolTip("每个数据源最多抓取的条数；结果去重合并后显示")
        form.addWidget(self.limit_combo, 2, 1)
        c.addLayout(form)

        # ---- 4) data sources (bottom of the tool order) ----
        src_label = QLabel("数据源")
        src_label.setObjectName("fieldLabel")
        c.addWidget(src_label)

        src_grid = QGridLayout()
        src_grid.setHorizontalSpacing(6)
        src_grid.setVerticalSpacing(6)
        self._source_buttons: dict[str, QPushButton] = {}
        for idx, sid in enumerate(DEFAULT_ORDER):
            src = self.pipeline.sources[sid]
            btn = QPushButton(src.name)
            btn.setObjectName("sourceChip")
            btn.setCheckable(True)
            checked = src.default_enabled or (
                sid == "semantic_scholar" and bool(self.config.get("semantic_scholar_api_key"))
            )
            btn.setChecked(checked)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(src.description)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setMinimumWidth(btn.sizeHint().width() + 14)
            row, col = idx // 2, idx % 2
            if idx == len(DEFAULT_ORDER) - 1 and col == 0:
                src_grid.addWidget(btn, row, col, 1, 2)
            else:
                src_grid.addWidget(btn, row, col)
            self._source_buttons[sid] = btn
        c.addLayout(src_grid)

        iv.addWidget(card)
        iv.addStretch(1)
        self.tool_scroll.setWidget(inner)
        bv.addWidget(self.tool_scroll, 1)

        self.dock.setWidget(body)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock)
        self.dock.topLevelChanged.connect(self._on_dock_top_level_changed)
        self.dock.visibilityChanged.connect(self._on_dock_visibility_changed)
        self.resizeDocks([self.dock], [352], Qt.Orientation.Horizontal)
        QTimer.singleShot(0, lambda: self.resizeDocks([self.dock], [352], Qt.Orientation.Horizontal))

    def _make_welcome_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addStretch(1)

        logo = QLabel()
        logo.setPixmap(logo_pixmap(70))
        logo.setFixedSize(70, 70)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addSpacing(10)

        title = QLabel("开始探索文献")
        title.setObjectName("welcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(title)
        v.addSpacing(4)
        sub = QLabel("在左侧输入英文或中文关键词（可混用），一次检索多个免费学术数据源（可自选）。")
        sub.setObjectName("welcomeSub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        v.addWidget(sub)

        v.addStretch(2)
        return page

    def _make_results_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setObjectName("resultsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        inner = QWidget()
        inner.setObjectName("scrollInner")
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 8, 10)
        inner_layout.setSpacing(10)

        self.cards_layout = QVBoxLayout()
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(10)
        inner_layout.addLayout(self.cards_layout)

        self.more_btn = QPushButton("加载更多")
        self.more_btn.setObjectName("moreBtn")
        self.more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more_btn.clicked.connect(self._load_more)
        self.more_btn.setVisible(False)
        more_row = QHBoxLayout()
        more_row.addStretch(1)
        more_row.addWidget(self.more_btn)
        more_row.addStretch(1)
        inner_layout.addLayout(more_row)
        inner_layout.addStretch(1)

        scroll.setWidget(inner)
        self.results_scroll = scroll
        self.results_inner = inner
        sb = scroll.verticalScrollBar()
        sb.valueChanged.connect(self._remember_view_anchor)
        sb.rangeChanged.connect(self._after_scroll_range_changed)
        v.addWidget(scroll)
        return page

    def _make_searching_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.addStretch(1)

        logo = QLabel()
        logo.setPixmap(logo_pixmap(54))
        logo.setFixedSize(54, 54)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addSpacing(10)

        title = QLabel("正在检索文献…")
        title.setObjectName("searchingTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(title)
        v.addSpacing(6)

        self.searching_detail = QLabel("")
        self.searching_detail.setObjectName("searchingDetail")
        self.searching_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.searching_detail.setTextFormat(Qt.TextFormat.RichText)
        self.searching_detail.setWordWrap(True)
        v.addWidget(self.searching_detail)
        v.addStretch(2)
        return page

    def _make_empty_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.addStretch(1)
        title = QLabel("没有找到匹配的文献")
        title.setObjectName("emptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(title)
        v.addSpacing(4)
        sub = QLabel("试试更换关键词、放宽年份或高级筛选条件，或勾选更多数据源。")
        sub.setObjectName("emptySub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        v.addWidget(sub)
        v.addStretch(2)
        return page

    # ------------------------------------------------------------- find in results
    def _build_find_bar(self) -> None:
        self.find_bar = QFrame()
        self.find_bar.setObjectName("findBar")
        h = QHBoxLayout(self.find_bar)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(6)

        self.find_input = QLineEdit()
        self.find_input.setObjectName("findInput")
        self.find_input.setPlaceholderText("在当前结果中查找（标题 / 摘要 / 作者 / 期刊；Enter 下一个，Shift+Enter 上一个）")
        self.find_input.setClearButtonEnabled(True)
        self.find_input.setToolTip("在当前检索结果中查找：输入文字后自动跳到第一个匹配；Esc 关闭")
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

    def _open_find_bar(self) -> None:
        self.find_bar.setVisible(True)
        self.find_input.setFocus()
        self.find_input.selectAll()
        if self.find_input.text().strip():
            self._recompute_find()

    def _close_find_bar(self) -> None:
        self._clear_find_highlight()
        for card in self._cards:
            card.set_find_term("")
        self.find_bar.setVisible(False)
        self.find_input.blockSignals(True)
        self.find_input.clear()
        self.find_input.blockSignals(False)
        self.find_count_label.setText("0 / 0")
        self._find_matches = []
        self._find_pos = -1

    def _clear_find_highlight(self) -> None:
        if self._find_highlight_card is not None:
            try:
                self._find_highlight_card.set_found(False)
            except RuntimeError:
                pass
            self._find_highlight_card = None

    @staticmethod
    def _find_fields(paper, term: str) -> list[str]:
        low = term.casefold()
        fields = []
        if low in (paper.title or "").casefold():
            fields.append("标题")
        if low in (paper.abstract or "").casefold():
            fields.append("摘要")
        if any(
            low in (a.name or "").casefold()
            or any(low in (aff or "").casefold() for aff in a.affiliations)
            for a in paper.authors
        ):
            fields.append("作者/单位")
        if low in (paper.venue or "").casefold():
            fields.append("期刊")
        return fields

    def _recompute_find(self) -> None:
        term = self.find_input.text().strip()
        self._clear_find_highlight()
        # Highlight the matching WORDS inside every rendered card (not just a border).
        for card in self._cards:
            card.set_find_term(term)
        matches = []
        if term and self._papers:
            for i, p in enumerate(self._papers):
                fields = self._find_fields(p, term)
                if fields:
                    needs_detail = any(f in ("摘要", "作者/单位") for f in fields)
                    needs_unit = "作者/单位" in fields
                    matches.append((i, "/".join(fields[:2]), needs_detail, needs_unit))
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
        idx, field, needs_detail, needs_unit = self._find_matches[index]
        guard = 0
        while self._shown <= idx and self._shown < len(self._papers) and guard < 100:
            self._append_cards()
            guard += 1
        if idx >= len(self._cards):
            return
        card = self._cards[idx]
        if needs_detail and not card._expanded:
            card.set_expanded(True)
        if needs_unit:
            card.set_unit_expanded(True)
        self._clear_find_highlight()
        card.set_found(True)
        self._find_highlight_card = card
        QTimer.singleShot(0, lambda c=card: self.results_scroll.ensureWidgetVisible(c, 0, 24))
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

    def _setup_shortcuts(self) -> None:
        self._find_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._find_shortcut.activated.connect(self._open_find_bar)
        self._focus_shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
        self._focus_shortcut.activated.connect(self._focus_search)
        self._esc_shortcut = QShortcut(QKeySequence("Escape"), self)
        self._esc_shortcut.activated.connect(self._on_escape)

    # ------------------------------------------------------------- dock
    def _toggle_sidebar(self) -> None:
        if self.dock.isVisible():
            self.dock.hide()
        else:
            self.dock.show()
            if self.dock.isFloating():
                self.dock.raise_()
                self.dock.activateWindow()
            else:
                self.dock.raise_()
        self._update_sidebar_toggle_text()

    def _update_sidebar_toggle_text(self) -> None:
        self.sidebar_toggle_btn.setText("隐藏工具" if self.dock.isVisible() else "显示工具")

    def _on_dock_visibility_changed(self, visible: bool) -> None:
        self._update_sidebar_toggle_text()

    def _toggle_dock_float(self) -> None:
        if self.dock.isFloating():
            self._dock_dragging = False
            self.dock.setFloating(False)
        else:
            self.dock.setFloating(True)
            self.dock.resize(388, 800)
            self.dock.show()
            self.dock.raise_()
            self.dock.activateWindow()

    def _on_dock_top_level_changed(self, floating: bool) -> None:
        self._dock_dragging = False
        self.dock_float_btn.setText("停靠" if floating else "取消停靠")
        self.dock_float_btn.setToolTip(
            "停靠：把工具区放回窗口左侧"
            if floating
            else "取消停靠：把工具区变成可拖动的独立窗口"
        )
        self.dock_body.setProperty("dockFloating", "true" if floating else "false")
        repolish(self.dock_body)
        cursor = Qt.CursorShape.OpenHandCursor if floating else Qt.CursorShape.ArrowCursor
        self.dock_header.setCursor(cursor)
        self.dock_title.setCursor(cursor)

    @staticmethod
    def _event_global_pos(event):
        try:
            return event.globalPosition().toPoint()
        except Exception:
            return event.globalPos()

    def _after_scroll_range_changed(self, *_args) -> None:
        # rangeChanged fires while Qt is already adjusting child geometry for a
        # window resize — before the main window's Resize event reaches our
        # filter.  Defer and skip if a freeze is active, so the remembered
        # "before" anchor is not overwritten by post-size-change geometry.
        if self._resize_freeze_active:
            return
        QTimer.singleShot(0, self._remember_view_anchor_after_layout)

    def _remember_view_anchor_after_layout(self) -> None:
        if self._resize_freeze_active:
            return
        self._remember_view_anchor()

    def _remember_view_anchor(self, *_args) -> None:
        """Track the current top visible result card (on scroll/range changes).

        O(loaded cards) and only runs when the scroll position/range changes —
        never on resize frames.  The remembered pre-resize anchor is what
        actually survives Qt's child geometry updates before Resize delivery.
        """
        if self._resize_freeze_active:
            return
        if not self._cards:
            self._view_anchor = None
            return
        try:
            value = self.results_scroll.verticalScrollBar().value()
        except RuntimeError:
            self._view_anchor = None
            return
        anchor = None
        for card in self._cards:
            try:
                geo = card.geometry()
            except RuntimeError:
                continue
            if geo.bottom() > value:
                anchor = (card, value - geo.top())
                break
        self._view_anchor = anchor

    def _capture_resize_anchor(self) -> None:
        """Use the last pre-resize view anchor; fall back to a fresh read."""
        if self._view_anchor is not None:
            self._resize_anchor = self._view_anchor
            return
        self._remember_view_anchor()
        self._resize_anchor = self._view_anchor

    def _restore_resize_anchor(self) -> None:
        anchor = self._resize_anchor
        self._resize_anchor = None
        if anchor is None:
            return
        card, offset = anchor
        try:
            target = card.geometry().top() + offset
        except RuntimeError:
            return
        sb = self.results_scroll.verticalScrollBar()
        sb.setValue(max(sb.minimum(), min(sb.maximum(), target)))

    def _resize_freeze_start(self) -> None:
        """Freeze the heavy card layout while the window is being resized.

        20 expanded cards (large word-wrapped abstracts) make each native
        resize cost ~100–150 ms.  Disabling the main layout makes live resizing
        responsive; after RESIZE_SETTLE_MS without resize events the layout is enabled
        and reflows once.  The top visible card/offset is captured only when a
        resize series starts and restored after the single reflow, so the user
        keeps looking at the same result.
        """
        if not self._resize_freeze_active:
            layout = self.layout()
            if layout is None:
                return
            self._capture_resize_anchor()
            self._resize_freeze_active = True
            layout.setEnabled(False)
        self._resize_settle_timer.start()

    def _finish_resize_freeze(self) -> None:
        if not self._resize_freeze_active:
            return
        self._resize_freeze_active = False
        layout = self.layout()
        if layout is not None:
            layout.setEnabled(True)
            layout.invalidate()
            layout.activate()
        self._restore_resize_anchor()
        self.update()

    def eventFilter(self, watched, event):  # noqa: N802
        try:
            if watched is self and event.type() == QEvent.Type.WindowStateChange:
                now_minimized = self.isMinimized()
                was_minimized = self._window_was_minimized
                self._window_was_minimized = now_minimized
                if was_minimized and not now_minimized and self.progress.isVisible():
                    # Qt's indeterminate QProgressBar stops scheduling repaints
                    # after the window was hidden/minimized.  Hide+show restarts
                    # the busy animation while a search is still in progress.
                    self.progress.setVisible(False)
                    self.progress.setVisible(True)
            if watched is self and event.type() == QEvent.Type.Resize and self.isVisible():
                self._resize_freeze_start()
            if watched in (self.dock_header, self.dock_title) and self.dock.isFloating():
                et = event.type()
                if et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                    self._dock_dragging = True
                    self._dock_drag_offset = (
                        self._event_global_pos(event) - self.dock.frameGeometry().topLeft()
                    )
                    self.dock_title.setCursor(Qt.CursorShape.ClosedHandCursor)
                    event.accept()
                    return True
                if et == QEvent.Type.MouseMove and self._dock_dragging:
                    if self._dock_drag_offset is not None:
                        self.dock.move(self._event_global_pos(event) - self._dock_drag_offset)
                    event.accept()
                    return True
                if et == QEvent.Type.MouseButtonRelease and self._dock_dragging:
                    self._dock_dragging = False
                    self._dock_drag_offset = None
                    self.dock_title.setCursor(Qt.CursorShape.OpenHandCursor)
                    event.accept()
                    return True
                if et == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                    self._toggle_dock_float()
                    event.accept()
                    return True
            if watched is getattr(self, "find_input", None) and event.type() == QEvent.Type.KeyPress:
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                    event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                ):
                    self._find_step(-1)
                    event.accept()
                    return True
        except Exception:
            pass
        return super().eventFilter(watched, event)

    # ------------------------------------------------------------- helpers
    def _focus_search(self) -> None:
        self.search_input.setFocus()
        self.search_input.selectAll()

    def _on_escape(self) -> None:
        if getattr(self, "find_bar", None) is not None and self.find_bar.isVisible():
            self._close_find_bar()
            return
        if self._job is not None:
            self._cancel_search()

    def _toast(self, text: str, ms: int = 5000) -> None:
        self.toast_label.setText(text)
        self._toast_timer.start(ms)

    def _clear_toast(self) -> None:
        self.toast_label.setText("")

    def _show_notice_plain(self, text: str, level: str = "warn") -> None:
        self.banner.setText(html.escape(text).replace("\n", "<br>"))
        self.notice_bar.setProperty("level", level)
        repolish(self.notice_bar)
        repolish(self.banner)
        self.notice_bar.setVisible(True)

    def _show_notice_html(self, markup: str, level: str = "warn") -> None:
        self.banner.setText(markup)
        self.notice_bar.setProperty("level", level)
        repolish(self.notice_bar)
        repolish(self.banner)
        self.notice_bar.setVisible(True)

    def _hide_notice(self) -> None:
        self.notice_bar.setVisible(False)

    def _set_busy(self, busy: bool) -> None:
        self.search_btn.setText("停止" if busy else "检索")
        self.search_btn.setProperty("busy", "true" if busy else "false")
        repolish(self.search_btn)
        self.progress.setVisible(busy)

    def _on_input_changed(self, text: str) -> None:
        if self.search_input.property("invalid") == "true":
            self.search_input.setProperty("invalid", "false")
            repolish(self.search_input)
        if self.notice_bar.isVisible():
            self._hide_notice()

    # --------------------------------------------------------- advanced UI
    def _on_adv_toggled(self, checked: bool) -> None:
        self.adv_panel.setVisible(checked)
        self._update_adv_indicator()

    def _on_adv_changed(self, *args) -> None:
        self._update_adv_indicator()

    def _update_adv_indicator(self) -> None:
        active = any(w.text().strip() for w in self._adv_fields)
        sign = "-" if self.adv_toggle_btn.isChecked() else "+"
        self.adv_toggle_btn.setText(("高级检索 ● " if active else "高级检索 ") + sign)

    def _clear_advanced(self) -> None:
        for w in self._adv_fields:
            w.setText("")
        self._update_adv_indicator()

    def _collect_advanced(self):
        mc_text = self.adv_cites.text().strip()
        min_citations = None
        if mc_text:
            if not mc_text.isdigit() or len(mc_text) > 8:
                return None, "最低被引次数需要是非负整数。"
            min_citations = int(mc_text)
        adv = AdvancedQuery(
            title=self.adv_title.text().strip(),
            abstract=self.adv_abstract.text().strip(),
            author=self.adv_author.text().strip(),
            venue=self.adv_venue.text().strip(),
            min_citations=min_citations,
        )
        return adv, ""

    # --------------------------------------------------------- Zotero ping
    def _probe_zotero(self) -> None:
        if self._zotero_probe is not None:
            return
        job = ZoteroProbeJob(self)
        job.done.connect(self._on_zotero_probed)
        self._zotero_probe = job
        job.start()

    def _set_zotero_status(self, online: bool) -> None:
        if self._zotero_probed and online == self._zotero_online:
            return
        self._zotero_probed = True
        self._zotero_online = online
        if online:
            self.zotero_status.setText("● Zotero 已连接")
            self.zotero_status.setToolTip(
                "Zotero 已连接。点击任意文献的「导入 Zotero」即可保存到其当前选中的分类。"
            )
        else:
            self.zotero_status.setText("○ 未检测到 Zotero")
            self.zotero_status.setToolTip("未检测到 Zotero。点击查看连接提示。")
        self.zotero_status.setProperty("zoteroOnline", "true" if online else "false")
        repolish(self.zotero_status)

    def _on_zotero_probed(self, ok: bool) -> None:
        self._zotero_probe = None
        self._set_zotero_status(bool(ok))

    def _on_zotero_status_clicked(self) -> None:
        if self._zotero_probe is not None:
            return
        if self._zotero_online:
            self._toast("Zotero 已连接：点击文献上的「导入 Zotero」即可保存。")
            return
        QMessageBox.information(
            self,
            "连接 Zotero",
            "没有检测到正在运行的 Zotero。\n\n"
            "请先打开 Zotero 桌面端，等几秒后再点一次右上角的 Zotero 状态重新检测。\n"
            "下载地址：https://www.zotero.org/download/\n\n"
            "导入时会把文献保存到 Zotero 当前选中的分类（与网页插件相同）。",
        )
        self._probe_zotero()

    # ------------------------------------------------------------ searching
    def _parse_years(self):
        errors = []

        def parse(widget: QLineEdit, label: str):
            t = widget.text().strip()
            if not t:
                return None
            if not t.isdigit() or len(t) != 4:
                errors.append(f"{label}需要是 4 位数字，例如 2020")
                return None
            y = int(t)
            if not (1000 <= y <= 2999):
                errors.append(f"{label}超出范围")
                return None
            return y

        yf = parse(self.year_from, "起始年份")
        yt = parse(self.year_to, "截止年份")
        if yf and yt and yf > yt:
            errors.append("起始年份不能大于截止年份")
        return yf, yt, "；".join(errors)

    def _refresh_search_page(self) -> None:
        parts = []
        for sid, st in self._source_states.items():
            name = self.pipeline.sources[sid].name if sid in self.pipeline.sources else sid
            state = st.get("state", "pending")
            if state == "done":
                parts.append(
                    f'<span style="color:#18794E">{html.escape(name)} ✓ {st.get("count", 0)} 篇</span>'
                )
            elif state == "error":
                txt = html.escape(st.get("text", "未返回结果"))
                parts.append(f'<span style="color:#B45309">{html.escape(name)}：{txt}</span>')
            elif state == "status":
                txt = html.escape(st.get("text", "检索中…"))
                accent = active_theme().accent_dark
                parts.append(f'<span style="color:{accent}">{html.escape(name)}：{txt}</span>')
            else:
                parts.append(f'<span style="color:#7B8799">{html.escape(name)} 检索中…</span>')
        self.searching_detail.setText("<br>".join(parts))

    def _start_search(self) -> None:
        # Any (re-)entry invalidates an in-flight unknown-term translation.
        self._query_translation_token += 1
        raw = self.search_input.text().strip()
        adv, adv_error = self._collect_advanced()
        if adv_error:
            self._show_notice_plain(adv_error)
            return
        if not raw and not adv.is_active():
            self.search_input.setProperty("invalid", "true")
            repolish(self.search_input)
            self._show_notice_plain("请输入检索关键词，或在「高级检索」中填写至少一个条件。")
            self.search_input.setFocus()
            return
        if len(raw) > 300:
            self._show_notice_plain("关键词过长（最多 300 个字符），请精简后重试。")
            return

        src_ids = [sid for sid in DEFAULT_ORDER if self._source_buttons[sid].isChecked()]
        if not src_ids:
            self._show_notice_plain("请至少勾选一个数据源。")
            return

        year_from, year_to, year_error = self._parse_years()
        if year_error:
            self._show_notice_plain(year_error)
            return

        prepared = self.pipeline.prepare_query(raw)

        # Unknown Chinese fragments: try Microsoft translation first, then
        # still let the user confirm/edit the exact query before searching.
        if (
            prepared.untranslated
            and prepared.untranslated_terms
            and not getattr(self, "_sort_research", False)
        ):
            self._translate_unknown_query(
                raw, prepared, adv, src_ids, year_from, year_to
            )
            return

        self._launch_search(raw, prepared, adv, src_ids, year_from, year_to)

    def _translate_unknown_query(self, raw, prepared, adv, src_ids, year_from, year_to) -> None:
        """Start the optional Microsoft translation of unknown Chinese query terms."""
        token = self._query_translation_token
        job = QueryTranslationJob(prepared.untranslated_terms, self)
        self._query_translation_job = job

        def _done(payload, t=token, r=raw, p=prepared, a=adv, s=src_ids,
                  yf=year_from, yt=year_to):
            self._on_query_translation_done(t, r, p, payload, a, s, yf, yt)

        job.done.connect(_done)
        job.start()
        self._toast("内置词典未找到中文词，正在自动尝试微软翻译…", 6000)

    def _on_query_translation_done(self, token, raw, prepared, payload,
                                   adv, src_ids, year_from, year_to) -> None:
        if token != self._query_translation_token:
            return  # a newer search / edit invalidated this translation
        self._query_translation_job = None
        if self.search_input.text().strip() != raw:
            return
        terms = list(prepared.untranslated_terms)
        translations = payload.get("translations") if isinstance(payload, dict) else None
        ok = (
            isinstance(payload, dict)
            and bool(payload.get("ok"))
            and isinstance(translations, list)
            and len(translations) == len(terms)
            and all(str(t).strip() for t in translations)
        )
        terms_html = "、".join(f"<b>{html.escape(t)}</b>" for t in terms)
        if ok:
            clean = [str(t).strip() for t in translations]
            query_text = fill_query_template(prepared, clean)
            pairs = "；".join(
                f"<b>{html.escape(term)}</b> → <b>{html.escape(tr)}</b>"
                for term, tr in zip(terms, clean)
            )
            explanation = (
                f"以下中文片段<b>不在内置词典中</b>：{terms_html}。<br>"
                f"已自动用<b>微软翻译</b>翻译为英文：{pairs}。<br>"
                "请确认下面将要发送的检索式；机器翻译仅供参考，可直接修改；"
                "取消则回到原输入。"
            )
            dlg = QueryEditDialog(
                "已自动翻译未识别的中文词",
                explanation,
                query_text or prepared.query or raw,
                self,
            )
        else:
            message = (
                str(payload.get("message") or "未知错误")
                if isinstance(payload, dict) else "未知错误"
            )
            explanation = (
                f"以下中文片段<b>不在内置词典中</b>：{terms_html}。<br>"
                "它们已被省略。您可以直接编辑下面将要发送的检索式（例如用英文补全），"
                "或取消后回到输入框修改原关键词。<br>"
                f"<span style=\"color:#B45309\">已自动尝试微软翻译，"
                f"但未能完成：{html.escape(message)}</span>"
            )
            dlg = QueryEditDialog(
                "有未识别的中文词",
                explanation,
                prepared.query or raw,
                self,
            )
        accepted = bool(dlg.exec())
        self._clear_toast()
        if not accepted:
            return
        new_text = dlg.edited_query()
        if not new_text:
            return
        if new_text != raw:
            self.search_input.setText(new_text)
            self._start_search()
            return
        # User kept the original raw input: proceed as the old dialog did
        # (pure unknown Chinese is sent as-is; mixed terms drop unknown
        # fragments unless the user edited them).
        self._launch_search(raw, prepared, adv, src_ids, year_from, year_to)

    def _remember_last_search(self, raw: str) -> None:
        if not self.config.get("remember_last_search", True):
            return
        query = (raw or "").strip()
        if not query or query == self.config.get("last_search_query", ""):
            return
        self.config["last_search_query"] = query
        try:
            app_config.save_config(self.config)
        except Exception:
            pass  # portable folder may be read-only; searching still works

    def _launch_search(self, raw, prepared, adv, src_ids, year_from, year_to) -> None:
        self._remember_last_search(raw)
        if self._job is not None:
            self._job.cancel()
            self._job = None
            self._gen += 1

        self._reset_for_new_search()
        if prepared.translated:
            self.query_hint.setText(f"中文关键词已转换为英文检索式：{prepared.query}")
            self.query_hint_box.setVisible(True)
        else:
            self.query_hint_box.setVisible(False)

        self._gen += 1
        generation = self._gen
        self._source_states = {sid: {"state": "pending", "count": 0, "text": ""} for sid in src_ids}
        self._refresh_search_page()

        options = SearchOptions(
            query=raw,
            source_ids=src_ids,
            limit=LIMIT_CHOICES[self.limit_combo.currentIndex()],
            year_from=year_from,
            year_to=year_to,
            sort=SORT_MODES[self.sort_combo.currentIndex()],
            advanced=adv,
        )

        job = SearchJob(generation, self.pipeline, options)
        job.source_done.connect(self._on_source_done)
        job.status.connect(self._on_source_status)
        job.finished.connect(self._on_search_finished)
        job.failed.connect(self._on_search_failed)
        self._job = job
        self.stack.setCurrentIndex(PAGE_SEARCHING)
        self.results_header.setVisible(False)
        self._set_busy(True)
        job.start()

    def _reset_for_new_search(self) -> None:
        self._close_find_bar()
        self._clear_cards()
        self._papers = []
        self._shown = 0
        self._expand_override = None
        self._all_expanded_state = bool(self.config.get("default_expanded", True))
        self._update_all_expanded_button()
        self._translation_jobs.clear()
        self._translation_cache.clear()
        self._imported_ids.clear()
        self._last_outcome = None
        self.results_header.setVisible(False)
        self.import_all_btn.setEnabled(False)
        self.import_all_btn.setText("全部导入 Zotero")
        self.expand_all_btn.setEnabled(False)
        self.result_count.setText("")
        self.query_hint_box.setVisible(False)
        self._hide_notice()
        self._set_busy(True)

    def _edit_query(self) -> None:
        current = self.search_input.text().strip()
        if not current:
            return
        prepared = self.pipeline.prepare_query(current)
        initial = prepared.query or current
        dlg = QueryEditDialog(
            "修改检索式",
            "下面是实际发送给数据源的英文检索式。您可以修改后重新搜索。",
            initial,
            self,
            accept_text="按此检索",
        )
        if dlg.exec():
            new_text = dlg.edited_query()
            if new_text and new_text != current:
                self.search_input.setText(new_text)
                self._start_search()

    def _on_search_button_clicked(self) -> None:
        if self._job is not None:
            self._cancel_search()
            self._toast("已停止检索。", 2500)
            return
        self._start_search()

    def _cancel_search(self) -> None:
        self._query_translation_token += 1
        if self._job is not None:
            self._job.cancel()
            self._job = None
        self._gen += 1
        self._source_states = {}
        self._set_busy(False)
        self._hide_notice()
        self.results_header.setVisible(False)
        self.stack.setCurrentIndex(PAGE_WELCOME)

    def _on_source_done(self, generation: int, sid: str, papers, warn: str) -> None:
        if generation != self._gen:
            return
        st = self._source_states.get(sid)
        if st is None:
            return
        if warn:
            st["state"] = "error"
            st["text"] = warn
        else:
            st["state"] = "done"
            st["count"] = len(papers or [])
        self._refresh_search_page()

    def _on_source_status(self, generation: int, sid: str, message: str) -> None:
        if generation != self._gen:
            return
        st = self._source_states.get(sid)
        if st is None:
            return
        st["state"] = "status"
        st["text"] = message
        self._refresh_search_page()

    def _on_search_failed(self, generation: int, message: str) -> None:
        if generation != self._gen:
            return
        self._job = None
        self._set_busy(False)
        self.stack.setCurrentIndex(PAGE_WELCOME)
        self._show_notice_plain(f"检索失败：{message}")
        self._toast("")

    def _on_search_finished(self, generation: int, outcome: SearchOutcome) -> None:
        if generation != self._gen:
            return
        self._job = None
        self._set_busy(False)
        if outcome.cancelled:
            return
        self._last_outcome = outcome
        self._papers = list(outcome.papers)
        self._shown = 0
        self._imported_ids.clear()
        self._clear_cards()

        self.results_header.setVisible(True)
        self.import_all_btn.setText("全部导入 Zotero")
        self.import_all_btn.setEnabled(bool(self._papers))
        self.expand_all_btn.setEnabled(bool(self._papers))
        extra = " · 高级条件" if outcome.options.advanced.is_active() else ""
        if getattr(outcome, "timed_out", False):
            extra += " · 部分结果（超时）"
        self.result_count.setText(
            f"共 {len(self._papers)} 篇 · {outcome.elapsed:.1f} 秒{extra}"
        )

        chunks: list[str] = []
        prep = outcome.prepared
        if prep.note:
            chunks.append(html.escape(prep.note))
        for sid, msg in outcome.warnings.items():
            name = self.pipeline.sources[sid].name if sid in self.pipeline.sources else sid
            body = msg[len(name):].lstrip(" ：:") if msg.startswith(name) else msg
            line = f"<b>{html.escape(name)}</b>：{html.escape(body)}"
            if sid == "openalex":
                line += '　<a href="https://openalex.org/settings/api">获取免费 Key ↗</a>'
            elif sid == "semantic_scholar":
                line += '　<a href="https://www.semanticscholar.org/product/api">获取免费 Key ↗</a>'
            chunks.append(line)
        if chunks:
            self._show_notice_html("<br>".join(chunks), "warn")
        else:
            self._hide_notice()

        if self._papers:
            self.stack.setCurrentIndex(PAGE_RESULTS)
            self._append_cards()
            QTimer.singleShot(0, lambda: self.results_scroll.verticalScrollBar().setValue(0))
            if self.find_bar.isVisible() and self.find_input.text().strip():
                self._recompute_find()
        else:
            self.stack.setCurrentIndex(PAGE_EMPTY)

    # ------------------------------------------------------------- cards
    def _clear_cards(self) -> None:
        self._find_highlight_card = None
        self._resize_anchor = None
        self._view_anchor = None
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        self._cards.clear()
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.more_btn.setVisible(False)
        gc.collect()

    def _append_cards(self) -> None:
        total = len(self._papers)
        if self._shown >= total:
            return
        if self._expand_override is not None:
            expanded = bool(self._expand_override)
        else:
            expanded = bool(self.config.get("default_expanded", True))
        end = min(self._shown + self._chunk, total)
        for i in range(self._shown, end):
            paper = self._papers[i]
            card = PaperCard(paper, i + 1, expanded=expanded)
            if self.find_bar.isVisible():
                card.set_find_term(self.find_input.text().strip())
            card.zotero_requested.connect(self._import_single)
            card.citations_requested.connect(self._open_citations)
            card.translation_requested.connect(self._translate_card)
            if id(paper) in self._imported_ids:
                card.mark_imported()
            self.cards_layout.addWidget(card)
            self._cards.append(card)
        self._shown = end
        remaining = total - self._shown
        self.more_btn.setVisible(remaining > 0)
        if remaining > 0:
            self.more_btn.setText(f"加载更多（还有 {remaining} 篇）")
        QTimer.singleShot(0, self._remember_view_anchor)

    def _load_more(self) -> None:
        self._append_cards()

    def _set_all_expanded(self, expanded: bool) -> None:
        self._expand_override = bool(expanded)
        self._all_expanded_state = bool(expanded)
        self._update_all_expanded_button()
        for card in self._cards:
            card.set_expanded(expanded)
        self._toast("已全部展开。" if expanded else "已全部收起。", 2000)

    def _toggle_all_expanded(self) -> None:
        self._set_all_expanded(not self._all_expanded_state)

    def _update_all_expanded_button(self) -> None:
        """Show the next bulk action, independent of individual card states."""
        if self._all_expanded_state:
            self.expand_all_btn.setText("全部收起")
            self.expand_all_btn.setToolTip(
                "收起当前显示的所有结果卡片，只保留简略信息"
            )
        else:
            self.expand_all_btn.setText("全部展开")
            self.expand_all_btn.setToolTip(
                "展开当前显示的所有结果卡片（摘要、作者与单位、数据来源）"
            )

    def _on_sort_changed(self, index: int) -> None:
        # Sorting is not just a local re-order of the already-fetched snapshot:
        # switching to newest / most-cited must ask the sources for *their*
        # newest / most-cited top N (otherwise the 50 relevance hits are merely
        # re-ordered).  Re-run the same query with the new sort mode; sources
        # unsupported for a mode keep their relevance order and still take part
        # in the final merged sort.
        if self._job is None and self._last_outcome is None:
            return
        self._sort_research = True
        try:
            self._start_search()
        finally:
            self._sort_research = False

    def _open_citations(self, paper) -> None:
        dlg = CitationsDialog(
            paper,
            self.config.get("openalex_api_key", ""),
            self.config.get("semantic_scholar_api_key", ""),
            self,
        )
        dlg.exec()

    # ------------------------------------------------------------- translation
    def _translate_card(self, card) -> None:
        """Handle the per-card 翻译 button (inline; cached; async)."""
        try:
            if card._translating:
                return
            if card._translation is not None:
                card.toggle_translation()
                return
            cached = self._translation_cache.get(id(card.paper))
            if cached is not None:
                card.set_expanded(True)
                card.apply_translation_result(cached)
                return
            card.set_expanded(True)
            card.begin_translation()
        except RuntimeError:
            return  # the card was rebuilt (sort/new search) while clicked
        job = TranslationJob(card.paper, self)
        self._translation_jobs[job] = (card, card.paper)
        job.done.connect(lambda result, j=job: self._on_translation_done(j, result))
        job.start()

    def _on_translation_done(self, job, result) -> None:
        entry = self._translation_jobs.pop(job, None)
        if entry is None:
            return
        card, paper = entry
        if result.get("ok"):
            self._translation_cache[id(paper)] = result
        try:
            card.apply_translation_result(result)
        except RuntimeError:
            pass  # card was rebuilt while the request was in flight

    # ------------------------------------------------------------- Zotero import
    def _ask_zotero_target(self, papers: list):
        """Ask Zotero for its collections and let the user pick a destination."""
        info = zotero.get_collections()
        if not info:
            self._set_zotero_status(False)
            self._show_import_error(
                "未连接到 Zotero。请先打开 Zotero 桌面端，再点击「导入 Zotero」。", papers
            )
            self._probe_zotero()
            return None
        dlg = ZoteroTargetDialog(info, len(papers), self)
        if not dlg.exec():
            return None
        target_id, target_name = dlg.chosen()
        if not target_id:
            return None
        return target_id, target_name

    def _import_single(self, paper) -> None:
        if self._import_job is not None:
            self._toast("正在导入，请稍候…", 2000)
            return
        papers = [paper]
        target = self._ask_zotero_target(papers)
        if target is None:
            return
        self._start_import(papers, target[0], target[1])

    def _import_all(self) -> None:
        if not self._papers:
            return
        if self._import_job is not None:
            self._toast("正在导入，请稍候…", 2000)
            return
        remaining = [p for p in self._papers if id(p) not in self._imported_ids]
        if not remaining:
            self.import_all_btn.setEnabled(False)
            self.import_all_btn.setText("已全部导入 ✓")
            self._toast("当前结果已全部导入 Zotero。", 3000)
            return
        target = self._ask_zotero_target(remaining)
        if target is None:
            return
        self._start_import(remaining, target[0], target[1])

    def _start_import(self, papers: list, target_id=None, target_name=None) -> None:
        if not papers:
            return
        self._import_target = list(papers)
        self._import_job = ZoteroImportJob(
            papers, self, target_id=target_id, target_name=target_name
        )
        self._import_job.done.connect(self._on_import_done)
        if len(papers) > 1:
            self.import_all_btn.setEnabled(False)
            self.import_all_btn.setText("导入中…")
        self._toast(f"正在导入 {len(papers)} 条到 Zotero…", 20000)
        self._import_job.start()

    def _on_import_done(self, ok: bool, message: str, count: int) -> None:
        targets = self._import_target
        self._import_target = []
        self._import_job = None
        self.import_all_btn.setText("全部导入 Zotero")
        self.import_all_btn.setEnabled(bool(self._papers))

        if ok:
            for p in targets:
                self._imported_ids.add(id(p))
            for card in self._cards:
                if id(card.paper) in self._imported_ids:
                    card.mark_imported()
            self._set_zotero_status(True)
            if self._papers and all(id(p) in self._imported_ids for p in self._papers):
                self.import_all_btn.setEnabled(False)
                self.import_all_btn.setText("已全部导入 ✓")
            self._toast(message, 6000)
            return

        self._set_zotero_status(False)
        self._toast("", 1)
        self._show_import_error(message, targets)

    def _show_import_error(self, message: str, papers: list) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("导入 Zotero 未完成")
        box.setText("未能一键导入 Zotero")
        box.setInformativeText(
            message + "\n\n也可以点击下方按钮复制 RIS 引用，再在 Zotero 中手动导入（文件 → 导入）。"
        )
        copy_btn = box.addButton("复制 RIS 引用", QMessageBox.ButtonRole.ActionRole)
        box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is copy_btn:
            QApplication.clipboard().setText(zotero.papers_to_ris(papers))
            self._toast("已复制 RIS 引用到剪贴板，可在 Zotero 中选择「文件 → 导入」。", 6000)

    # ------------------------------------------------------------- dialogs
    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.config, self)
        if not dlg.exec():
            return
        new_config = dict(self.config)
        new_config.update(dlg.values())
        if not new_config.get("remember_last_search", True):
            new_config["last_search_query"] = ""
        selected_sources = [
            sid for sid in DEFAULT_ORDER if self._source_buttons[sid].isChecked()
        ]
        if new_config.get("semantic_scholar_api_key") and "semantic_scholar" not in selected_sources:
            selected_sources.append("semantic_scholar")
        new_config["selected_sources"] = [
            sid for sid in DEFAULT_ORDER if sid in selected_sources
        ]
        if new_config == self.config:
            return
        previous_theme = resolve_theme_key(self.config.get("theme_color"))
        new_config["theme_color"] = resolve_theme_key(new_config.get("theme_color"))
        if self._job is not None:
            self._cancel_search()
        self.config = new_config
        try:
            app_config.save_config(new_config)
        except Exception as exc:
                QMessageBox.warning(self, "保存设置失败", f"无法写入配置文件：{exc}")
        self.pipeline = LiteraturePipeline(self.config)
        if QApplication.instance() is not None:
            apply_theme(QApplication.instance(), self.config["theme_color"])
        if previous_theme != self.config["theme_color"]:
            self._refresh_search_page()
        if new_config.get("semantic_scholar_api_key"):
            self._source_buttons["semantic_scholar"].setChecked(True)
        # apply the new "default expanded" immediately to visible cards
        self._expand_override = None
        default_expanded = bool(new_config.get("default_expanded", True))
        self._all_expanded_state = default_expanded
        self._update_all_expanded_button()
        for card in self._cards:
            card.set_expanded(default_expanded)
        self._toast("设置已保存。", 3000)

    def _open_about(self) -> None:
        AboutDialog(self).exec()

    def _restore_search_preferences(self) -> None:
        """Restore sort mode and per-source limit saved at last close.

        Runs before the window is shown and blocks combo signals so restoring
        cannot trigger a sort-change search.
        """
        mode = str(self.config.get("sort_mode", SORT_MODES[1]) or "").strip()
        if mode not in SORT_MODES:
            mode = SORT_MODES[1]  # default: latest
        try:
            limit = int(self.config.get("per_source_limit", LIMIT_CHOICES[DEFAULT_LIMIT_INDEX]))
        except (TypeError, ValueError):
            limit = LIMIT_CHOICES[DEFAULT_LIMIT_INDEX]
        if limit not in LIMIT_CHOICES:
            limit = LIMIT_CHOICES[DEFAULT_LIMIT_INDEX]
        self.sort_combo.blockSignals(True)
        self.sort_combo.setCurrentIndex(SORT_MODES.index(mode))
        self.sort_combo.blockSignals(False)
        self.limit_combo.blockSignals(True)
        self.limit_combo.setCurrentIndex(LIMIT_CHOICES.index(limit))
        self.limit_combo.blockSignals(False)

    def _restore_source_selection(self) -> None:
        """Restore the last source checkbox selection when it was saved.

        ``selected_sources`` is None for old configs (use the previous default
        behaviour); a saved list is authoritative, even if it is empty.
        """
        saved = self.config.get("selected_sources")
        if not isinstance(saved, list):
            return
        wanted = {str(s) for s in saved}
        for sid, btn in self._source_buttons.items():
            btn.setChecked(sid in wanted)

    def _setup_font_zoom_footer(self) -> None:
        """Restore the saved display scale and keep the footer in sync."""
        controller = getattr(QApplication.instance(), "_litfinder_font_zoom", None)
        self._font_zoom = controller
        try:
            saved = float(self.config.get("font_zoom_scale", 1.0))
        except (TypeError, ValueError):
            saved = 1.0
        saved = round(max(0.8, min(1.4, saved)), 2)
        self._font_zoom_saved = saved
        self._font_zoom_dirty = False
        if controller is not None:
            controller.scaleChanged.connect(self._on_font_zoom_changed)
            controller.set_scale(saved, announce=False)
            self._on_font_zoom_changed(controller.scale)
        else:
            self.zoom_footer_label.setText(
                f"v{__version__} · 显示比例 {int(round(saved * 100))}%"
            )

    def _on_font_zoom_changed(self, scale: float) -> None:
        scale = round(float(scale), 2)
        self.zoom_footer_label.setText(
            f"v{__version__} · 显示比例 {int(round(scale * 100))}%"
        )
        self.config["font_zoom_scale"] = scale
        if abs(scale - getattr(self, "_font_zoom_saved", scale)) > 0.001:
            self._font_zoom_dirty = True

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._query_translation_token += 1
        self._resize_settle_timer.stop()
        self._finish_resize_freeze()
        sort_mode = SORT_MODES[self.sort_combo.currentIndex()]
        per_source_limit = LIMIT_CHOICES[self.limit_combo.currentIndex()]
        prefs_changed = (
            self.config.get("sort_mode", SORT_MODES[1]) != sort_mode
            or self.config.get("per_source_limit", LIMIT_CHOICES[DEFAULT_LIMIT_INDEX]) != per_source_limit
        )
        self.config["sort_mode"] = sort_mode
        self.config["per_source_limit"] = per_source_limit
        selected_sources = [
            sid for sid in DEFAULT_ORDER if self._source_buttons[sid].isChecked()
        ]
        if self.config.get("selected_sources") != selected_sources:
            prefs_changed = True
        self.config["selected_sources"] = selected_sources
        if getattr(self, "_font_zoom_dirty", False) or prefs_changed:
            try:
                app_config.save_config(self.config)
            except Exception:
                pass
            self._font_zoom_dirty = False
        if self._job is not None:
            self._job.cancel()
            try:
                self._job.disconnect()
            except Exception:
                pass
        if self._import_job is not None:
            pass
        self._toast_timer.stop()
        super().closeEvent(event)
