"""Visual themes (colors, QSS, generated app logo)."""
from __future__ import annotations

import colorsys
import re
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)

BG = "#E8EEF8"
CARD = "#FFFFFF"
INK = "#172033"
MUTED = "#667085"
ACCENT = "#2F5BE3"
ACCENT_DARK = "#2449C4"
ACCENT_SOFT = "#EEF3FF"
BORDER = "#E1E7F2"
BORDER_STRONG = "#C6D3EC"
GOOD = "#18794E"
WARN_TEXT = "#7A5A12"


@dataclass(frozen=True)
class ThemeColors:
    """One selectable accent family.

    ``hue``/``saturation`` recolor the blue-tinted colours in the base QSS
    (backgrounds, borders, muted headings) so every window follows the theme.
    The primary accent colours are pinned explicitly for readable contrast.
    Text/reading surfaces stay white regardless of theme.
    """

    key: str
    label: str
    hue: float
    saturation: float
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_dark: str
    accent_muted: str
    accent_contrast: str
    accent_soft: str


THEMES: dict[str, ThemeColors] = {
    "blue": ThemeColors(
        "blue", "蓝色", 225.0, 1.0,
        "#2F5BE3", "#2549C6", "#1E3CAA", "#2449C4", "#3F5682", "#FFFFFF", "#EDF3FF",
    ),
    "red": ThemeColors(
        "red", "红色", 4.0, 0.60,
        "#B84B48", "#A23F3C", "#893432", "#9A3936", "#7A4B4A", "#FFFFFF", "#F5E8E8",
    ),
    "green": ThemeColors(
        "green", "绿色", 120.0, 0.45,
        "#4E7C4A", "#41693D", "#355733", "#376035", "#3F6042", "#FFFFFF", "#E8F0E8",
    ),
    "yellow": ThemeColors(
        "yellow", "黄色", 43.0, 0.70,
        "#B08E1E", "#987A19", "#7F6515", "#8A660D", "#7A6420", "#2B2100", "#F5F0DE",
    ),
    "orange": ThemeColors(
        "orange", "橙色", 22.0, 0.58,
        "#B45922", "#9F4B1B", "#863E16", "#934215", "#7A4A2B", "#FFFFFF", "#F5EBE4",
    ),
    "purple": ThemeColors(
        "purple", "紫色", 262.0, 0.52,
        "#7A4E9E", "#694287", "#583670", "#5F3B80", "#5E477E", "#FFFFFF", "#ECE8F4",
    ),
}
THEME_ORDER = tuple(THEMES)
DEFAULT_THEME_KEY = "blue"

_HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}")
_BLUE_MIN_HUE = 185.0
_BLUE_MAX_HUE = 265.0
_BLUE_MIN_SAT = 0.06
_PRESERVED_BADGE_SELECTORS = ("#badgeReview", "#badgeProceedings")


def resolve_theme_key(value) -> str:
    """Return a known theme key; unknown/empty values fall back to blue."""
    key = str(value or "").strip().lower()
    return key if key in THEMES else DEFAULT_THEME_KEY


def current_theme_key(app=None) -> str:
    """Resolve the theme currently applied to the running QApplication."""
    if app is None:
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
        except Exception:
            app = None
    if app is None:
        return DEFAULT_THEME_KEY
    return resolve_theme_key(app.property("litfinder_theme_key"))


def active_theme(app=None) -> ThemeColors:
    return THEMES[current_theme_key(app)]


def _recolor_hex(value: str, theme: ThemeColors) -> str:
    """Shift a blue-family colour into the selected theme's hue family.

    Blue (the default) is left untouched.  Neutral whites and semantic
    success/warning/error colours are never touched because their hue is
    outside the blue family.
    """
    if theme.key == DEFAULT_THEME_KEY:
        return value.upper()
    r, g, b = [int(value[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    h, lightness, saturation = colorsys.rgb_to_hls(r, g, b)
    hue = h * 360.0
    if not (_BLUE_MIN_HUE <= hue <= _BLUE_MAX_HUE and saturation > _BLUE_MIN_SAT):
        return value.upper()
    rr, gg, bb = colorsys.hls_to_rgb(
        theme.hue / 360.0,
        max(0.0, min(1.0, lightness)),
        max(0.0, min(0.95, saturation * theme.saturation)),
    )
    return "#%02X%02X%02X" % (round(rr * 255), round(gg * 255), round(bb * 255))


def _theme_role_colors(theme: ThemeColors) -> dict[str, str]:
    """Base-QSS accent colours pinned to each theme's explicit accents."""
    if theme.key == DEFAULT_THEME_KEY:
        return {}
    return {
        "#2F5BE3": theme.accent,
        "#2549C6": theme.accent_hover,
        "#1E3CAA": theme.accent_pressed,
        "#1E3FAE": theme.accent_dark,
        "#2348BD": theme.accent_dark,
        "#2449C4": theme.accent_dark,
        "#2650CA": theme.accent_dark,
        "#2F4C8C": theme.accent_dark,
        "#334767": theme.accent_muted,
        "#3F5682": theme.accent_muted,
        "#4561A8": theme.accent_muted,
        "#4E66A8": theme.accent_muted,
        "#33569E": theme.accent_muted,
        "#3E5C93": theme.accent_muted,
    }


def _recolor_qss(qss: str, theme: ThemeColors) -> str:
    if theme.key == DEFAULT_THEME_KEY:
        return qss
    roles = _theme_role_colors(theme)

    def replace(match: re.Match) -> str:
        original = match.group(0).upper()
        if original in roles:
            return roles[original]
        return _recolor_hex(original, theme)

    lines = []
    for line in qss.split("\n"):
        # Keep the two taxonomy badges readable and distinct in every theme.
        if any(marker in line for marker in _PRESERVED_BADGE_SELECTORS):
            lines.append(line)
        else:
            lines.append(_HEX_RE.sub(replace, line))
    return "\n".join(lines)


def _theme_chip_rules() -> str:
    """Static checked-state colours for the theme picker swatches.

    These are intentionally *not* recoloured with the active theme: each
    swatch should always preview its own colour.  No font-size is declared
    here (the base ``#themeChip`` rule owns the font role).
    """
    lines = []
    for key in THEME_ORDER:
        theme = THEMES[key]
        lines.append(
            f'QPushButton#themeChip[themeKey="{key}"]:checked '
            f"{{ background: {theme.accent_soft}; border: 2px solid {theme.accent}; "
            f"color: {theme.accent_dark}; font-weight: 600; }}"
        )
    return "\n".join(lines)


def _apply_accent_contrast(qss: str, theme: ThemeColors) -> str:
    """Ensure primary-button / selected-text foregrounds fit the accent."""
    qss = qss.replace("selection-color: white;", f"selection-color: {theme.accent_contrast};")
    for selector in ("QPushButton#searchButton", "QPushButton#primaryBtn"):
        pattern = re.compile(
            rf"({re.escape(selector)} \{{ background: #[0-9A-Fa-f]{{6}}; color: )#FFFFFF;"
        )
        qss = pattern.sub(rf"\g<1>{theme.accent_contrast};", qss)
    return qss


def make_palette(theme_key: str | None = None) -> QPalette:
    key = resolve_theme_key(theme_key if theme_key is not None else current_theme_key())
    theme = THEMES[key]

    def themed(color: str) -> str:
        return _recolor_hex(color, theme)

    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(themed(BG)))
    p.setColor(QPalette.ColorRole.WindowText, QColor(themed(INK)))
    p.setColor(QPalette.ColorRole.Base, QColor(CARD))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor(themed("#F2F5FB")))
    p.setColor(QPalette.ColorRole.Text, QColor(themed(INK)))
    p.setColor(QPalette.ColorRole.Button, QColor(CARD))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(themed(INK)))
    p.setColor(QPalette.ColorRole.Highlight, QColor(theme.accent))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor(theme.accent_contrast))
    p.setColor(QPalette.ColorRole.Link, QColor(theme.accent_dark))
    p.setColor(QPalette.ColorRole.LinkVisited, QColor(theme.accent_dark))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor(themed(INK)))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(themed("#98A2B3")))
    return p


def apply_theme(app, theme_key) -> str:
    """Apply a theme to the whole application (main window + every dialog)."""
    key = resolve_theme_key(theme_key)
    app.setProperty("litfinder_theme_key", key)
    app.setPalette(make_palette(key))
    app.setStyleSheet(style_sheet_without_font_sizes(key))
    # Re-applying QSS resets per-widget QFont roles to the app font.  Ask the
    # font-zoom controller to restore the current scale (e.g. 120%) on every
    # role-fonted widget; otherwise switching theme would also reset zoom.
    controller = getattr(app, "_litfinder_font_zoom", None)
    refresh = getattr(controller, "refresh_fonts", None)
    if callable(refresh):
        refresh()
    return key


def logo_pixmap(logical_size: int = 42) -> QPixmap:
    """LitFinder mark, v1.5: original flat monochrome 'L + magnifier'.

    Pure white rounded square + pure black shape (no gradient, no colour, no
    shadow).  The source 512-unit coordinates match the exported
    assets/litfinder_512.png / litfinder_256.png / litfinder.ico exactly.
    The geometric L is built from two rounded bars (no font/borrowed mark).
    """
    dpr = 2.0
    s = int(logical_size * dpr)
    pm = QPixmap(s, s)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(s / 512.0, s / 512.0)

    black = QColor("#000000")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRectF(0, 0, 512, 512), 112, 112)

    # Geometric L: vertical stem + foot, each a rounded bar.
    p.setBrush(black)
    p.drawRoundedRect(QRectF(132, 110, 82, 280), 10, 10)
    p.drawRoundedRect(QRectF(132, 318, 244, 72), 10, 10)

    # Magnifier ring: unfilled, so the L foot remains visible through the lens.
    p.setBrush(Qt.BrushStyle.NoBrush)
    ring = QPen(black)
    ring.setWidthF(21.0)
    p.setPen(ring)
    # Inset by half the stroke so QPainter's centred stroke has the same outer
    # bounds as the exported 512px asset (which was drawn stroke-inside).
    inset = 10.5
    p.drawEllipse(QRectF(294 + inset, 206 + inset, 136 - 2 * inset, 136 - 2 * inset))

    # Round-capped handle in pure black.
    handle = QPen(black)
    handle.setWidthF(25.0)
    handle.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(handle)
    p.drawLine(QPointF(409, 321), QPointF(455, 367))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def repolish(widget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def _base_style_sheet() -> str:
    """Base QSS, authored in the default blue theme."""
    return r"""
* { outline: 0; }

QMainWindow, QWidget#root { background-color: #E8EEF8; }
QDialog { background-color: #F7F9FD; }

/* ---------- results panel: white box on tinted window background ---------- */
QFrame#resultsPanel { background-color: #FFFFFF; border: 1px solid #D5E0F0; border-radius: 18px; }

/* ---------- left tool dock ---------- */
QDockWidget#toolDock { background-color: #E8EEF8; color: #172033; }
QDockWidget#toolDock::title { background: #E8EEF8; }
QWidget#dockBody { background: transparent; }
QWidget#dockBody[dockFloating="true"] { background-color: #E8EEF8; border: 1px solid #B9CBE3; border-radius: 12px; }
QScrollArea#toolScroll { background: transparent; border: none; }
QScrollArea#toolScroll > QWidget > QWidget { background: transparent; }
QLabel#dockTitle { font-size: 13px; font-weight: 700; color: #334767; }
QPushButton#dockSmallBtn { background: transparent; border: 1px solid #D4DFEE; border-radius: 7px; color: #52627B; font-size: 11px; padding: 3px 9px; }
QPushButton#dockSmallBtn:hover { background: #DCE7F7; border-color: #AAC0E8; color: #2348BD; }
QFrame#sepLine { background: #E3EAF4; border: none; max-height: 1px; }
QPushButton#advToggleBtn { background: #FFFFFF; border: 1px solid #D5E0EF; border-radius: 10px; padding: 0 9px; color: #3F5682; font-size: 12px; }
QPushButton#advToggleBtn:hover { border-color: #A9BEEE; color: #2348BD; }
QPushButton#advToggleBtn:checked { background: #EDF3FF; border-color: #A9BEEE; color: #2348BD; font-weight: 600; }
QFrame#advPanel { background: #F3F7FD; border: 1px solid #DFE9F7; border-radius: 10px; }
QLabel#advLabel { font-size: 11px; color: #6C7C95; padding-top: 2px; }
QLineEdit#advInput { background: #FFFFFF; border: 1px solid #D6E0EE; border-radius: 7px; padding: 4px 8px; font-size: 12px; color: #172033; }
QLineEdit#advInput:focus { border: 1px solid #2F5BE3; }
QLabel { background: transparent; color: #172033; }
QLabel#appTitle { font-size: 24px; font-weight: 800; color: #111827; }
QLabel#appSubtitle { font-size: 12px; color: #7B8699; padding-top: 2px; }
QLabel#fieldLabel { font-size: 12px; color: #7B8699; }
QLabel#tinyNote { font-size: 11px; color: #98A2B3; }
QLabel#resultTitle { font-size: 17px; font-weight: 700; color: #19243A; }
QLabel#resultCount { font-size: 12px; color: #738096; padding-top: 3px; }
QLabel#queryHint { color: #4E66A8; font-size: 12px; background: #ECF2FF; border-radius: 8px; padding: 5px 10px; }
QLabel#footerNote { font-size: 11px; color: #98A2B3; }
QLabel#toast { font-size: 12px; color: #18794E; font-weight: 600; }

/* ---------- header buttons ---------- */
QPushButton#ghostBtn { background: transparent; color: #4A5870; border: none; border-radius: 8px; padding: 6px 10px; font-size: 13px; }
QPushButton#ghostBtn:hover { background: #E8EDF8; color: #1F2D48; }
QPushButton#zoteroStatus { background: #FFFFFF; color: #6B778C; border: 1px solid #DEE5F1; border-radius: 14px; padding: 5px 13px; font-size: 12px; }
QPushButton#zoteroStatus:hover { border-color: #B8C7E8; }
QPushButton#zoteroStatus[zoteroOnline="true"] { color: #18794E; border: 1px solid #B9E2CC; background: #F1FAF5; }

/* ---------- search card ---------- */
QFrame#searchCard { background: #FFFFFF; border: 1px solid #E1E7F2; border-radius: 18px; }
QLineEdit#searchInput { background: #FFFFFF; border: 1.4px solid #D9E1EF; border-radius: 11px; padding: 0 14px; font-size: 15px; color: #151E30; selection-background-color: #2F5BE3; selection-color: white; }
QLineEdit#searchInput:focus { border: 1.4px solid #2F5BE3; }
QLineEdit#searchInput[invalid="true"] { border: 1.4px solid #D14343; }
QPushButton#searchButton { background: #2F5BE3; color: #FFFFFF; border: none; border-radius: 11px; font-size: 15px; font-weight: 600; padding: 0 24px; }
QPushButton#searchButton:hover { background: #2549C6; }
QPushButton#searchButton:pressed { background: #1E3CAA; }
QPushButton#searchButton[busy="true"] { background: #42516E; color: #FFFFFF; }
QPushButton#searchButton[busy="true"]:hover { background: #34425E; }

QPushButton#sourceChip { background: #FFFFFF; border: 1px solid #DBE3EF; border-radius: 14px; padding: 5px 13px; color: #62708A; font-size: 12px; }
QPushButton#sourceChip:hover { border-color: #AFC1EA; color: #2F5BE3; }
QPushButton#sourceChip:checked { background: #EDF3FF; border: 1px solid #A8BCF0; color: #2348BD; font-weight: 600; }

QLineEdit#yearInput { background: #FFFFFF; border: 1px solid #DBE3EF; border-radius: 8px; padding: 3px 6px; font-size: 12px; color: #273349; }
QLineEdit#yearInput:focus { border: 1px solid #2F5BE3; }
QLabel#yearDash { color: #98A2B3; }
QComboBox#compactCombo { background: #FFFFFF; border: 1px solid #DBE3EF; border-radius: 8px; padding: 3px 26px 3px 10px; font-size: 12px; color: #314056; min-height: 24px; }
QComboBox#compactCombo:hover { border-color: #AFC1EA; }
QComboBox#compactCombo::drop-down { border: none; width: 0px; }
QComboBox#compactCombo::down-arrow { image: none; width: 0px; height: 0px; }
QComboBox#compactCombo QAbstractItemView { background: #FFFFFF; border: 1px solid #D9E1EF; selection-background-color: #EDF3FF; selection-color: #1E3FAE; outline: 0; padding: 4px; }

/* ---------- notice / progress ---------- */
QFrame#noticeBar { background: #FFF8E8; border: 1px solid #F0DFB0; border-radius: 10px; }
QFrame#noticeBar[level="info"] { background: #EDF4FF; border: 1px solid #CBDCF7; }
QLabel#noticeText { background: transparent; border: none; padding: 8px 0px 8px 14px; color: #7A5A12; font-size: 12px; }
QFrame#noticeBar[level="info"] QLabel#noticeText { color: #33569E; }
QPushButton#noticeCloseBtn { background: transparent; border: none; border-radius: 6px; color: #7A5A12; padding: 4px 10px; font-size: 15px; font-weight: 600; }
QPushButton#noticeCloseBtn:hover { background: #F3E7C8; }
QPushButton#noticeCloseBtn:pressed { background: #EBD9AD; }
QFrame#noticeBar[level="info"] QPushButton#noticeCloseBtn { color: #33569E; }
QProgressBar#busyBar { background: #E8EEF9; border: none; border-radius: 1px; }
QProgressBar#busyBar::chunk { background: #2F5BE3; border-radius: 1px; }

/* ---------- results masthead ---------- */
QPushButton#zoteroAllBtn { background: #FFFFFF; border: 1px solid #C8D5F0; color: #2650CA; border-radius: 9px; padding: 7px 14px; font-size: 12px; font-weight: 600; }
QPushButton#zoteroAllBtn:hover { background: #EDF3FF; border-color: #A5BBEF; }
QPushButton#zoteroAllBtn:disabled { color: #9AB0D5; border-color: #E0E8F6; background: #F5F8FE; }

/* ---------- paper card ---------- */
QFrame#paperCard { background: #FFFFFF; border: 1px solid #E0E8F4; border-radius: 14px; }
QFrame#paperCard:hover { background: #FFFFFF; border: 1px solid #C1D2F2; }
QFrame#paperCard[found="true"] { background: #FFFBF0; border: 2px solid #E8AE36; }
QLabel#paperIndex { color: #A2AEC2; font-size: 12px; font-weight: 600; padding-top: 4px; }
QLabel#paperTitle { font-size: 15px; font-weight: 600; color: #131F35; }
QLabel#paperDate { color: #5B6980; font-size: 12px; padding-top: 3px; }
QLabel#paperVenue { color: #3E5479; font-size: 12px; }
QLabel#paperVenueMissing { color: #A5680A; font-size: 12px; }
QLabel#firstUnitLabel { color: #64748B; font-size: 12px; }
QLabel#detailSources { color: #7084A2; font-size: 11px; }
QLabel#detailVenue { color: #52657F; font-size: 12px; font-weight: 600; }
QPushButton#citedBtn { background: #EEF3FB; color: #3E5C93; border: 1px solid #D5E1F3; border-radius: 8px; padding: 2px 8px; font-size: 11px; }
QPushButton#citedBtn:hover { background: #E4EEFF; border-color: #A9C0F0; color: #2348BD; }
QLabel#badgeSource { background: #F1F5FB; color: #586982; border-radius: 7px; padding: 2px 8px; font-size: 11px; }
QLabel#badgeCited { background: #F5F6F8; color: #7A8698; border-radius: 7px; padding: 2px 8px; font-size: 11px; }
QLabel#badgePreprint { background: #FFF3DA; color: #9A6100; border-radius: 7px; padding: 2px 8px; font-size: 11px; font-weight: 600; }
QLabel#badgeReview { background: #E8F1FF; color: #2457C5; border-radius: 7px; padding: 2px 8px; font-size: 11px; font-weight: 600; }
QLabel#badgeProceedings { background: #F1ECFF; color: #5B3BC4; border-radius: 7px; padding: 2px 8px; font-size: 11px; font-weight: 600; }
QPushButton#linkBtn { background: transparent; border: none; color: #2F5BE3; font-size: 12px; padding: 4px 8px; border-radius: 6px; }
QPushButton#linkBtn:hover { background: #EDF3FF; }
QPushButton#toggleBtn { background: transparent; border: none; color: #5D6B82; font-size: 12px; padding: 4px 8px; border-radius: 6px; }
QPushButton#toggleBtn:hover { background: #EEF2F9; color: #2F4C8C; }
QPushButton#zoteroBtn { background: #FFFFFF; border: 1px solid #C8D5F0; color: #2650CA; border-radius: 8px; font-size: 12px; padding: 4px 11px; }
QPushButton#zoteroBtn:hover { background: #EDF3FF; border-color: #9FB8F0; }
QPushButton#zoteroBtn:disabled { color: #7F9CCB; background: #F2F7FE; border-color: #DCE8FA; }
QPushButton#translateBtn { background: #FFFFFF; border: 1px solid #CFC6EE; color: #5146A5; border-radius: 8px; font-size: 12px; padding: 4px 11px; }
QPushButton#translateBtn:hover { background: #F3F0FF; border-color: #B4A7E4; }
QPushButton#translateBtn:disabled { color: #8E8BB4; background: #F6F4FD; border-color: #E1DBF4; }

QFrame#detailBox { background: #FFFFFF; border: 1px solid #E4ECF8; border-radius: 10px; }
QLabel#detailHeading { color: #4561A8; font-size: 11px; font-weight: 700; }
QLabel#abstractText { color: #334155; font-size: 13px; }
QFrame#translationBox { background: #FFFFFF; border: 1px solid #C9DDF3; border-radius: 10px; }
QLabel#translationNote { color: #56759F; font-size: 11px; font-weight: 600; }
QLabel#translatedTitle { color: #13284A; font-size: 14px; font-weight: 600; }
QLabel#translatedAbstract { color: #2C3F5E; font-size: 13px; }
QLabel#authorsText { color: #334155; font-size: 12px; }
QLabel#doiText { color: #7C8AA0; font-size: 11px; }

QPushButton#moreBtn { background: #FFFFFF; border: 1px solid #D4DFF0; border-radius: 10px; padding: 9px 18px; color: #2449C4; font-size: 13px; }
QPushButton#moreBtn:hover { background: #F1F6FF; }

/* ---------- welcome / empty / searching ---------- */
QLabel#welcomeTitle { font-size: 24px; font-weight: 700; color: #162239; }
QLabel#welcomeSub { font-size: 13px; color: #6B7A93; }
QLabel#welcomeHint { font-size: 12px; color: #8B98AE; }
QLabel#emptyTitle { font-size: 20px; font-weight: 700; color: #233049; }
QLabel#emptySub { font-size: 13px; color: #738096; }
QLabel#searchingTitle { font-size: 19px; font-weight: 700; color: #1D2A43; }
QLabel#searchingDetail { font-size: 12px; color: #64748B; }
QPushButton#exampleChip { background: #FFFFFF; border: 1px solid #DDE5F1; border-radius: 15px; color: #465A7C; padding: 6px 14px; font-size: 12px; }
QPushButton#exampleChip:hover { background: #EEF3FF; border-color: #B4C6EF; color: #2348BD; }

/* ---------- dialogs ---------- */
QLabel#dialogTitle { font-size: 20px; font-weight: 700; color: #17233B; }
QLabel#dialogSub { font-size: 12px; color: #728099; }
QFrame#dialogCard { background: #FFFFFF; border: 1px solid #E1E8F4; border-radius: 14px; }
QLabel#dialogLabel { font-size: 13px; font-weight: 600; color: #22314D; }
QLabel#cardLabel { font-size: 12px; font-weight: 600; color: #22314D; }
QLabel#aboutBody { font-size: 12px; color: #334155; }
QLabel#aboutAccent { font-size: 12px; font-weight: 700; color: #2449C4; }
QLabel#aboutFine { font-size: 11px; color: #7A8698; }
QLabel#dialogHint { font-size: 12px; color: #7A8698; }
QLineEdit#dialogInput { background: #FFFFFF; border: 1px solid #D9E1EF; border-radius: 8px; padding: 7px 10px; font-size: 13px; color: #172033; }
QLineEdit#dialogInput:focus { border: 1px solid #2F5BE3; }
QPushButton#primaryBtn { background: #2F5BE3; color: #FFFFFF; border: none; border-radius: 9px; padding: 8px 20px; font-size: 13px; font-weight: 600; }
QPushButton#primaryBtn:hover { background: #2549C6; }
QPushButton#secondaryBtn { background: #FFFFFF; color: #46556E; border: 1px solid #D6DFEE; border-radius: 9px; padding: 8px 18px; font-size: 13px; }
QPushButton#secondaryBtn:hover { background: #F0F4FB; }

/* ---------- in-window find bar + bulk expand buttons ---------- */
QFrame#findBar { background: #F3F7FD; border: 1px solid #DCE7F5; border-radius: 10px; }
QLineEdit#findInput { background: #FFFFFF; border: 1px solid #D6E1F0; border-radius: 7px; padding: 5px 8px; font-size: 12px; color: #172033; }
QLineEdit#findInput:focus { border: 1px solid #2F5BE3; }
QLabel#findCount { color: #5F6F88; font-size: 12px; }
QPushButton#findSmallBtn { background: #FFFFFF; border: 1px solid #D4DFEE; border-radius: 6px; color: #46597A; font-size: 11px; padding: 4px 8px; }
QPushButton#findSmallBtn:hover { background: #EAF1FF; border-color: #AFC2EA; }
QPushButton#findSmallBtn:disabled { color: #A8B7CC; background: #F5F8FD; }
QPushButton#expandAllBtn { background: transparent; border: none; color: #2F5BE3; font-size: 12px; padding: 4px 8px; border-radius: 6px; }
QPushButton#expandAllBtn:hover { background: #EDF3FF; }

/* ---------- Zotero target chooser ---------- */
QRadioButton#targetRadio { font-size: 13px; color: #22314D; spacing: 8px; }
QListWidget#targetList { background: #FFFFFF; border: 1px solid #D6E1F0; border-radius: 8px; padding: 4px; font-size: 12px; color: #26344E; outline: 0; }
QListWidget#targetList::item { padding: 4px 6px; border-radius: 5px; }
QListWidget#targetList::item:selected { background: #E6F0FF; color: #1E3FAE; }
QListWidget#targetList::item:hover { background: #F0F5FD; }
QCheckBox#settingsCheck { font-size: 12px; color: #22314D; spacing: 7px; }

/* ---------- citations dialog ---------- */
QLabel#citePaperTitle { font-size: 13px; font-weight: 600; color: #22324D; }
QScrollArea#citeScroll { background: transparent; border: none; }
QWidget#citeInner { background: transparent; }
QFrame#citeCard { background: #FFFFFF; border: 1px solid #E3EBF7; border-radius: 10px; }
QFrame#citeCard[found="true"] { background: #FFFBF0; border: 2px solid #E8AE36; }
QLabel#citeIndex { color: #9AA8BE; font-size: 11px; font-weight: 600; padding-top: 2px; }
QLabel#citeTitle { font-size: 13px; font-weight: 600; color: #14213A; }
QLabel#citeMeta { font-size: 12px; color: #6B7C95; }

/* ---------- scrollbars ---------- */
QScrollArea#resultsScroll { background: transparent; border: none; }
QScrollArea#resultsScroll > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { border: none; background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #CFD9E8; min-height: 36px; border-radius: 5px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: #B4C5DD; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: transparent; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

/* ---------- scrollable settings / about dialogs + theme swatches ---------- */
QScrollArea#dialogScroll { background: transparent; border: none; }
QScrollArea#dialogScroll > QWidget > QWidget { background: transparent; }
QWidget#dialogScrollContent { background: transparent; }
QPushButton#themeChip { background: #FFFFFF; border: 1px solid #DBE3EF; border-radius: 10px; padding: 6px 10px; font-size: 12px; color: #314056; }
QPushButton#themeChip:hover { background: #EDF3FF; border-color: #AFC1EA; color: #2348BD; }
"""


_FONT_SIZE_RE = re.compile(r"font-size\s*:\s*(\d+(?:\.\d+)?)px")
_FONT_DECL_RE = re.compile(r"\s*font-size\s*:\s*\d+(?:\.\d+)?px\s*;?")
_OBJECT_NAME_RE = re.compile(r"#([A-Za-z_][A-Za-z0-9_]*)")


def style_sheet(theme_key: str | None = None) -> str:
    """Full application QSS for the selected (or currently active) theme."""
    key = resolve_theme_key(theme_key if theme_key is not None else current_theme_key())
    theme = THEMES[key]
    qss = _recolor_qss(_base_style_sheet(), theme)
    qss = _apply_accent_contrast(qss, theme)
    return qss.rstrip() + "\n\n" + _theme_chip_rules() + "\n"


def font_roles() -> dict[str, float]:
    """Map object names to their base pixel font size from the theme QSS.

    Used for fast, incremental zoom: widgets are re-fonted by role instead of
    asking Qt to re-parse and re-polish the entire application stylesheet for
    every Ctrl+wheel step (that took ~2 seconds with 20 expanded cards).
    """
    roles: dict[str, float] = {}
    for line in style_sheet().splitlines():
        size = _FONT_SIZE_RE.search(line)
        if not size or "{" not in line:
            continue
        name = _OBJECT_NAME_RE.search(line.split("{", 1)[0])
        if name:
            roles[name.group(1)] = float(size.group(1))
    return roles


def style_sheet_without_font_sizes(theme_key: str | None = None) -> str:
    """Static application QSS with font-size declarations removed.

    Font sizes are applied as per-widget QFont roles by FontZoomController,
    which makes zooming cheap while keeping all other styling in QSS.
    """
    return _FONT_DECL_RE.sub("", style_sheet(theme_key))
