"""Settings and About dialogs."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QIntValidator, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from .. import config as app_config
from ..core.s2 import normalize_s2_api_key
from ..theme import (
    DEFAULT_THEME_KEY,
    THEME_ORDER,
    THEMES,
    resolve_theme_key,
)


def _link_label(html: str) -> QLabel:
    lab = QLabel(html)
    lab.setObjectName("dialogHint")
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setOpenExternalLinks(True)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
    return lab


def _theme_swatch_icon(key: str, size: int = 16) -> QIcon:
    """Small coloured dot for a theme-picker button (2x for crisp HiDPI)."""
    theme = THEMES[key]
    dpr = 2.0
    pixmap = QPixmap(int(size * dpr), int(size * dpr))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(dpr, dpr)
        pen = QPen(QColor(theme.accent_dark))
        pen.setWidthF(1.1)
        painter.setPen(pen)
        painter.setBrush(QColor(theme.accent))
        inset = 2.0
        painter.drawEllipse(QRectF(inset, inset, size - 2 * inset, size - 2 * inset))
    finally:
        painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return QIcon(pixmap)


class _ScrollableDialog(QDialog):
    """Dialog with a white-content scroll body, capped to the screen height.

    The title and bottom buttons stay fixed while the middle content scrolls,
    so a large Ctrl+wheel font scale can never push fields out of reach.  The
    minimum height is deliberately low; the initial height fits the content
    when possible and otherwise stops at the screen-based cap.
    """

    _min_height = 320
    _max_height = 760

    def _setup_scroll_dialog(self) -> None:
        self._first_scroll_fit = True
        self.setMinimumHeight(self._min_height)
        self._apply_height_limit()

    @staticmethod
    def _available_screen_height() -> int:
        app = QApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is None:
            return 720
        try:
            return max(480, int(screen.availableGeometry().height()))
        except Exception:
            return 720

    def _apply_height_limit(self) -> None:
        cap = int(self._available_screen_height() * 0.90)
        cap = max(self._min_height, min(self._max_height, cap))
        self.setMaximumHeight(cap)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._apply_height_limit()
        self._fit_scroll_to_content()
        if self._first_scroll_fit:
            self._first_scroll_fit = False
            QTimer.singleShot(0, self._fit_scroll_to_content)

    def _fit_scroll_to_content(self) -> None:
        scroll = getattr(self, "scroll", None)
        content = getattr(self, "scroll_content", None)
        if scroll is None or content is None or not self.isVisible():
            return
        try:
            self.layout().activate()
            viewport = scroll.viewport()
            content_height = content.sizeHint().height()
            try:
                hfw = content.heightForWidth(viewport.width())
                if hfw > 0:
                    # Wrapped labels report a smaller, width-aware height here;
                    # prefer it so the dialog is not opened taller than needed.
                    content_height = hfw
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
            chrome = self.height() - viewport.height()
            needed = chrome + content_height + 2 * scroll.frameWidth()
            target = max(self.minimumHeight(), min(self.maximumHeight(), needed))
            if abs(target - self.height()) > 2:
                self.resize(self.width(), target)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            pass


class SettingsDialog(_ScrollableDialog):
    _min_height = 320
    _max_height = 760

    def __init__(self, config: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setModal(True)
        self.setFixedWidth(650)
        self._initial = dict(config or {})
        self._theme_group = QButtonGroup(self)
        self._theme_group.setExclusive(True)
        self._theme_buttons: dict[str, QPushButton] = {}
        self._build()
        self._setup_scroll_dialog()
        self.resize(650, 560)

    def _build(self) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(10)

        title = QLabel("设置")
        title.setObjectName("dialogTitle")
        v.addWidget(title)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("dialogScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setMinimumHeight(160)
        self.scroll_content = QWidget()
        self.scroll_content.setObjectName("dialogScrollContent")
        body = QVBoxLayout(self.scroll_content)
        body.setContentsMargins(0, 0, 10, 2)
        body.setSpacing(10)

        card = QFrame()
        card.setObjectName("dialogCard")
        c = QVBoxLayout(card)
        c.setContentsMargins(18, 16, 18, 16)
        c.setSpacing(6)

        lab = QLabel("OpenAlex API Key（可选）")
        lab.setObjectName("cardLabel")
        c.addWidget(lab)

        self.openalex_edit = QLineEdit()
        self.openalex_edit.setObjectName("dialogInput")
        self.openalex_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.openalex_edit.setPlaceholderText("留空则使用匿名接口（可能被限流）")
        self.openalex_edit.setText(str(self._initial.get("openalex_api_key", "")))
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.openalex_edit, 1)
        row.addWidget(
            _link_label(
                '<a href="https://openalex.org/settings/api">免费申请 ↗</a>'
            )
        )
        c.addLayout(row)
        hint = QLabel(
            "OpenAlex 匿名检索经常被限流；注册免费 Key 后基本即时返回。"
        )
        hint.setObjectName("dialogHint")
        hint.setWordWrap(True)
        c.addWidget(hint)

        spacer = QLabel("")
        spacer.setFixedHeight(8)
        c.addWidget(spacer)

        lab2 = QLabel("Semantic Scholar API Key（S2，免费）")
        lab2.setObjectName("cardLabel")
        c.addWidget(lab2)

        self.s2_edit = QLineEdit()
        self.s2_edit.setObjectName("dialogInput")
        self.s2_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.s2_edit.setPlaceholderText("留空则使用匿名接口（限流较严）")
        self.s2_edit.setText(str(self._initial.get("semantic_scholar_api_key", "")))
        row2 = QHBoxLayout()
        row2.setSpacing(10)
        row2.addWidget(self.s2_edit, 1)
        row2.addWidget(
            _link_label(
                '<a href="https://www.semanticscholar.org/product/api">免费申请 ↗</a>'
            )
        )
        c.addLayout(row2)
        hint2 = QLabel(
            "保存后会自动勾选 Semantic Scholar 数据源。"
            "官方个人 Key 限 1 次/秒（所有端点共用），"
            "本软件已自动按约 2.5 秒/次限速。"
        )
        hint2.setObjectName("dialogHint")
        hint2.setWordWrap(True)
        c.addWidget(hint2)

        spacer2 = QLabel("")
        spacer2.setFixedHeight(6)
        c.addWidget(spacer2)

        self.default_expanded_check = QCheckBox(
            "默认展开结果卡片（显示摘要、作者与单位、数据来源等）"
        )
        self.default_expanded_check.setObjectName("settingsCheck")
        self.default_expanded_check.setChecked(
            bool(self._initial.get("default_expanded", True))
        )
        c.addWidget(self.default_expanded_check)

        self.remember_last_search_check = QCheckBox(
            "启动时自动恢复上次搜索词（打开时自动检索一次）"
        )
        self.remember_last_search_check.setObjectName("settingsCheck")
        self.remember_last_search_check.setToolTip(
            "开启后只记住最近一次搜索框里输入的原文，下次打开软件会自动用它检索；"
            "关闭后不记录，也不自动检索。"
        )
        self.remember_last_search_check.setChecked(
            bool(self._initial.get("remember_last_search", True))
        )
        c.addWidget(self.remember_last_search_check)

        spacer3 = QLabel("")
        spacer3.setFixedHeight(6)
        c.addWidget(spacer3)
        timeout_label = QLabel("搜索超时时间（秒）")
        timeout_label.setObjectName("cardLabel")
        c.addWidget(timeout_label)
        timeout_row = QHBoxLayout()
        timeout_row.setSpacing(8)
        self.search_timeout_edit = QLineEdit()
        self.search_timeout_edit.setObjectName("dialogInput")
        self.search_timeout_edit.setMaximumWidth(90)
        self.search_timeout_edit.setValidator(QIntValidator(0, 600, self))
        self.search_timeout_edit.setToolTip(
            "单次搜索最多等待的秒数；0 表示不限时。到时间会保留已返回的结果。"
        )
        try:
            timeout_value = int(float(self._initial.get(
                "search_timeout_seconds",
                app_config.DEFAULTS["search_timeout_seconds"],
            )))
        except (TypeError, ValueError):
            timeout_value = int(app_config.DEFAULTS["search_timeout_seconds"])
        timeout_value = max(0, min(600, timeout_value))
        self.search_timeout_edit.setText(str(timeout_value))
        timeout_row.addWidget(self.search_timeout_edit)
        timeout_unit = QLabel("0 = 不限时（默认 120 秒）")
        timeout_unit.setObjectName("dialogHint")
        timeout_unit.setWordWrap(True)
        timeout_row.addWidget(timeout_unit, 1)
        c.addLayout(timeout_row)
        timeout_hint = QLabel(
            "到时间会停止等待并保留已返回来源的结果；少量来源可能仍显示超时提示。"
        )
        timeout_hint.setObjectName("dialogHint")
        timeout_hint.setWordWrap(True)
        c.addWidget(timeout_hint)

        body.addWidget(card)

        theme_card = QFrame()
        theme_card.setObjectName("dialogCard")
        tc = QVBoxLayout(theme_card)
        tc.setContentsMargins(18, 14, 18, 14)
        tc.setSpacing(8)
        theme_title = QLabel("主题颜色")
        theme_title.setObjectName("cardLabel")
        tc.addWidget(theme_title)
        theme_hint = QLabel("选择界面配色；保存后主窗口和所有子窗口同步切换，正文保持白底。")
        theme_hint.setObjectName("dialogHint")
        theme_hint.setWordWrap(True)
        tc.addWidget(theme_hint)
        theme_grid = QGridLayout()
        theme_grid.setHorizontalSpacing(8)
        theme_grid.setVerticalSpacing(8)
        current_theme = resolve_theme_key(self._initial.get("theme_color"))
        for index, key in enumerate(THEME_ORDER):
            theme = THEMES[key]
            text = theme.label + ("（默认）" if key == DEFAULT_THEME_KEY else "")
            btn = QPushButton(text)
            btn.setObjectName("themeChip")
            btn.setCheckable(True)
            btn.setProperty("themeKey", key)
            btn.setIcon(_theme_swatch_icon(key))
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"使用{theme.label}主题（点击保存后生效）")
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._theme_group.addButton(btn)
            self._theme_buttons[key] = btn
            theme_grid.addWidget(btn, index // 3, index % 3)
            if key == current_theme:
                btn.setChecked(True)
        for column in range(3):
            theme_grid.setColumnStretch(column, 1)
        tc.addLayout(theme_grid)
        body.addWidget(theme_card)

        path = QLabel(f"配置文件：{app_config.config_file()}")
        path.setObjectName("dialogHint")
        path.setWordWrap(True)
        path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(path)
        body.addStretch(1)

        self.scroll.setWidget(self.scroll_content)
        v.addWidget(self.scroll, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("secondaryBtn")
        cancel.clicked.connect(self.reject)
        save = QPushButton("保存")
        save.setObjectName("primaryBtn")
        save.setDefault(True)
        save.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(save)
        v.addLayout(btns)

    def selected_theme_key(self) -> str:
        for key, btn in self._theme_buttons.items():
            if btn.isChecked():
                return key
        return DEFAULT_THEME_KEY

    def values(self) -> dict:
        try:
            timeout_value = int(self.search_timeout_edit.text().strip())
        except (TypeError, ValueError):
            timeout_value = int(app_config.DEFAULTS["search_timeout_seconds"])
        timeout_value = max(0, min(600, timeout_value))
        return {
            "openalex_api_key": self.openalex_edit.text().strip(),
            "semantic_scholar_api_key": normalize_s2_api_key(self.s2_edit.text()),
            "default_expanded": bool(self.default_expanded_check.isChecked()),
            "remember_last_search": bool(self.remember_last_search_check.isChecked()),
            "search_timeout_seconds": timeout_value,
            "theme_color": self.selected_theme_key(),
        }


class ZoteroTargetDialog(QDialog):
    """Choose where the next Zotero import should go.

    ``info`` is the dict returned by core.zotero.get_collections(); it includes
    the currently selected collection and every editable library/collection.
    """

    def __init__(self, info: dict, count: int, parent=None):
        super().__init__(parent)
        self.info = info or {}
        self.current_id = self.info.get("current_id")
        self.current_name = self.info.get("current_name") or "当前目录"
        self._chosen_id = None
        self._chosen_name = None
        self.setWindowTitle("导入到 Zotero")
        self.setModal(True)
        self.setFixedWidth(640)
        self._build(count)

    def _build(self, count: int) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 18)
        v.setSpacing(8)

        title = QLabel("选择 Zotero 导入目录")
        title.setObjectName("dialogTitle")
        v.addWidget(title)
        sub = QLabel(f"将导入 {count} 篇文献到 Zotero。请选择要保存到的目标：")
        sub.setObjectName("dialogSub")
        sub.setWordWrap(True)
        v.addWidget(sub)

        card = QFrame()
        card.setObjectName("dialogCard")
        c = QVBoxLayout(card)
        c.setContentsMargins(16, 14, 16, 14)
        c.setSpacing(6)

        self.radio_current = QRadioButton(f"当前目录：{self.current_name}")
        self.radio_current.setObjectName("targetRadio")
        self.radio_current.setChecked(True)
        c.addWidget(self.radio_current)
        explain = QLabel(
            "说明：这里的「当前目录」是指 Zotero 左侧面板中当前选中的分类（或文件夹）；"
            "不是本电脑的文件夹。"
        )
        explain.setObjectName("dialogHint")
        explain.setWordWrap(True)
        c.addWidget(explain)

        gap = QLabel("")
        gap.setFixedHeight(4)
        c.addWidget(gap)

        self.radio_other = QRadioButton("其他目录（在下面手动点击选择一个）")
        self.radio_other.setObjectName("targetRadio")
        c.addWidget(self.radio_other)

        self.target_list = QListWidget()
        self.target_list.setObjectName("targetList")
        self.target_list.setMinimumHeight(220)
        for t in (self.info.get("targets") or []):
            tid = str(t.get("id") or "")
            name = str(t.get("name") or tid)
            try:
                level = max(0, int(t.get("level") or 0))
            except (TypeError, ValueError):
                level = 0
            marker = "• " if level == 0 else "　" * level + "↳ "
            item = QListWidgetItem(marker + name)
            item.setData(Qt.ItemDataRole.UserRole, tid)
            item.setData(Qt.ItemDataRole.UserRole + 1, name)
            if tid == self.current_id:
                item.setToolTip("这是 Zotero 当前选中的目录")
            self.target_list.addItem(item)
        c.addWidget(self.target_list)
        if not self.target_list.count():
            self.target_list.addItem("（没有获取到其他可选目录）")
            self.target_list.setEnabled(False)

        self.radio_other.toggled.connect(self._on_mode_changed)
        self.target_list.itemClicked.connect(self._on_item_clicked)
        self.target_list.itemSelectionChanged.connect(self._on_selection_changed)

        v.addWidget(card)

        self.hint = QLabel(
            "提示：如需新建分类，请先在 Zotero 左侧创建并点击它，再回到这里选「当前目录」。"
        )
        self.hint.setObjectName("dialogHint")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("secondaryBtn")
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        self.ok_btn = QPushButton("导入")
        self.ok_btn.setObjectName("primaryBtn")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        btns.addWidget(self.ok_btn)
        v.addLayout(btns)

        self.target_list.setEnabled(False)

    def _on_mode_changed(self, *args) -> None:
        self.target_list.setEnabled(self.radio_other.isChecked() and self.target_list.count() > 0)
        self._update_ok()

    def _on_item_clicked(self, item) -> None:
        # clicking a directory in the list automatically picks "其他目录"
        if not self.radio_other.isChecked():
            self.radio_other.setChecked(True)
        self._update_ok()

    def _on_selection_changed(self) -> None:
        self._update_ok()

    def _update_ok(self) -> None:
        if self.radio_current.isChecked():
            self.ok_btn.setEnabled(bool(self.current_id))
            return
        item = self.target_list.currentItem()
        self.ok_btn.setEnabled(
            self.radio_other.isChecked() and item is not None
            and item.data(Qt.ItemDataRole.UserRole) is not None
        )

    def chosen(self):
        """Return (treeViewID, display name) after dialog accepted."""
        if self.radio_other.isChecked():
            item = self.target_list.currentItem()
            if item is not None:
                return (
                    item.data(Qt.ItemDataRole.UserRole),
                    item.data(Qt.ItemDataRole.UserRole + 1),
                )
        return self.current_id, self.current_name


class QueryEditDialog(QDialog):
    """Small dialog that lets the user edit the exact query that will be sent."""

    def __init__(self, title: str, explanation_html: str, initial_query: str,
                 parent=None, accept_text: str = "按此检索"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setFixedWidth(640)

        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 18)
        v.setSpacing(8)

        head = QLabel(title)
        head.setObjectName("dialogTitle")
        v.addWidget(head)

        explanation = QLabel(explanation_html)
        explanation.setObjectName("dialogSub")
        explanation.setTextFormat(Qt.TextFormat.RichText)
        explanation.setWordWrap(True)
        explanation.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(explanation)

        label = QLabel("将要发送的检索式（可编辑）")
        label.setObjectName("dialogLabel")
        v.addWidget(label)

        self.query_edit = QLineEdit()
        self.query_edit.setObjectName("dialogInput")
        self.query_edit.setText(initial_query)
        self.query_edit.selectAll()
        self.query_edit.returnPressed.connect(self._accept)
        v.addWidget(self.query_edit)

        hint = QLabel("修改后点击「按此检索」将按新检索式重新搜索；点「取消」回到原输入。")
        hint.setObjectName("dialogHint")
        hint.setWordWrap(True)
        v.addWidget(hint)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("secondaryBtn")
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        ok = QPushButton(accept_text)
        ok.setObjectName("primaryBtn")
        ok.setDefault(True)
        ok.clicked.connect(self._accept)
        btns.addWidget(ok)
        v.addLayout(btns)

    def _accept(self) -> None:
        if self.query_edit.text().strip():
            self.accept()

    def edited_query(self) -> str:
        return self.query_edit.text().strip()


class AboutDialog(_ScrollableDialog):
    _min_height = 300
    _max_height = 680

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("关于 LitFinder")
        self.setModal(True)
        self.setFixedWidth(590)
        self._build()
        self._setup_scroll_dialog()
        self.resize(590, 470)

    def _build(self) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(10)

        title = QLabel("LitFinder")
        title.setObjectName("dialogTitle")
        v.addWidget(title)
        sub = QLabel(f"版本 {__version__} · MIT License")
        sub.setObjectName("dialogSub")
        v.addWidget(sub)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("dialogScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setMinimumHeight(140)
        self.scroll_content = QWidget()
        self.scroll_content.setObjectName("dialogScrollContent")
        body_layout = QVBoxLayout(self.scroll_content)
        body_layout.setContentsMargins(0, 0, 10, 2)
        body_layout.setSpacing(0)

        body = QLabel(
            "<p>一个完全在本地运行的桌面文献检索工具。输入关键词（支持中英文混用），"
            "一次查询多个免费学术数据源（可自选），直接查看标题、发布时间、摘要、作者与单位，"
            "并能一键保存到 Zotero。</p>"
            "<p><b>数据来源与隐私</b><br>"
            "检索请求从本机直接发往以下学术数据库的官方接口：OpenAlex · arXiv · Crossref · DOAJ · "
            "INSPIRE-HEP · Europe PMC · DataCite · HAL · Semantic Scholar。<br>"
            "LitFinder 没有服务器，也没有统计、广告、遥测或第三方中转，不调用任何 AI/LLM 服务；"
            "API Key 仅保存在本机配置文件中。</p>"
            "<p><b>快捷键</b>：Ctrl+F 在当前窗口内容中查找（检索结果与被引窗口通用；匹配词高亮） · "
            "Enter 下一个 · Shift+Enter 上一个 · Esc 关闭查找；Ctrl+L 聚焦关键词输入框。<br>"
            "<b>字体缩放</b>：按住 Ctrl 滚动鼠标滚轮可放大/缩小全部窗口字体（80%–140%）；"
            "Ctrl+= / Ctrl+- 也可调整，Ctrl+0 恢复 100%。</p>"
        )
        self.body = body
        body.setObjectName("aboutBody")
        body.setTextFormat(Qt.TextFormat.RichText)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body_layout.addWidget(body)

        accent = QLabel(
            "本软件的幕后：一位在 DeepSeek Harness（DSH）里值班的 coding agent；"
            "模型是 deepseek-flash。它陪需求方改了又改，从“再加一个小功能”到发布准备，交出了代码、"
            "几十个单元测试和无数次“已修复”。没有加班费，只有偶尔的 429；如果还有 bug，"
            "那大概是它当时在装睡。"
        )
        accent.setObjectName("aboutAccent")
        accent.setTextFormat(Qt.TextFormat.PlainText)
        accent.setWordWrap(True)
        accent.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body_layout.addSpacing(8)
        body_layout.addWidget(accent)

        fine = QLabel(
            "题录与原文版权归原出版方所有。本软件只聚合公开的学术元数据，并提供指向原文页面的链接。"
        )
        fine.setObjectName("aboutFine")
        fine.setWordWrap(True)
        fine.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body_layout.addSpacing(10)
        body_layout.addWidget(fine)
        body_layout.addStretch(1)

        self.scroll.setWidget(self.scroll_content)
        v.addWidget(self.scroll, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.setObjectName("primaryBtn")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        btns.addWidget(close_btn)
        v.addLayout(btns)
