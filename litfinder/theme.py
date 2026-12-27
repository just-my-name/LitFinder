"""Visual theme (colors, QSS, generated app logo)."""
from __future__ import annotations

import re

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


def make_palette() -> QPalette:
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(BG))
    p.setColor(QPalette.ColorRole.WindowText, QColor(INK))
    p.setColor(QPalette.ColorRole.Base, QColor(CARD))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor("#F2F5FB"))
    p.setColor(QPalette.ColorRole.Text, QColor(INK))
    p.setColor(QPalette.ColorRole.Button, QColor(CARD))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(INK))
    p.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor(INK))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor("#98A2B3"))
    return p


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


def style_sheet() -> str:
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
QPushButton#searchButton[busy="true"] { background: #42516E; }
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
QFrame#paperCard { background: #F7F9FE; border: 1px solid #E0E8F4; border-radius: 14px; }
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
QFrame#translationBox { background: #F1F7FD; border: 1px solid #C9DDF3; border-radius: 10px; }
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
QLabel#dialogHint { font-size: 12px; color: #7A8698; }
QLabel#privacyBox { background: #EFF5FF; border: 1px solid #D4E2F8; border-radius: 10px; padding: 10px 13px; color: #40567E; font-size: 12px; }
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
QFrame#citeCard { background: #F7F9FE; border: 1px solid #E3EBF7; border-radius: 10px; }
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
"""


_FONT_SIZE_RE = re.compile(r"font-size\s*:\s*(\d+(?:\.\d+)?)px")
_FONT_DECL_RE = re.compile(r"\s*font-size\s*:\s*\d+(?:\.\d+)?px\s*;?")
_OBJECT_NAME_RE = re.compile(r"#([A-Za-z_][A-Za-z0-9_]*)")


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


def style_sheet_without_font_sizes() -> str:
    """Static application QSS with font-size declarations removed.

    Font sizes are applied as per-widget QFont roles by FontZoomController,
    which makes zooming cheap while keeping all other styling in QSS.
    """
    return _FONT_DECL_RE.sub("", style_sheet())
