"""LitFinder application entry point."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication

from . import __version__
from .theme import logo_pixmap, make_palette, style_sheet_without_font_sizes
from .ui.font_zoom import install_font_zoom
from .ui.main_window import MainWindow


def _pick_font_families() -> list[str]:
    """Times New Roman for Latin letters/digits; the existing CJK font for Chinese.

    The first family supplies Latin + digits; Qt falls back to the following
    family for Chinese glyphs that Times New Roman does not contain.
    """
    try:
        families = set(QFontDatabase.families())
    except Exception:
        families = set()
    latin = next(
        (name for name in ("Times New Roman", "Liberation Serif", "Georgia", "Segoe UI", "Arial")
         if name in families),
        "Times New Roman",
    )
    cjk = next(
        (name for name in ("Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans CJK SC", "SimSun")
         if name in families),
        "Microsoft YaHei UI",
    )
    out = [latin]
    if cjk != latin:
        out.append(cjk)
    for extra in ("Segoe UI", "Arial"):
        if extra in families and extra not in out:
            out.append(extra)
    return out


def create_app(argv=None) -> QApplication:
    if argv is None:
        argv = list(sys.argv)
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass
    app = QApplication(argv)
    app.setApplicationName("LitFinder")
    app.setApplicationDisplayName("LitFinder")
    app.setOrganizationName("LitFinder")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    families = _pick_font_families()
    font = QFont(families[0])
    try:
        font.setFamilies(families)  # Latin/digits = Times New Roman; CJK falls back to YaHei
    except Exception:
        pass
    font.setPointSize(10)
    app.setFont(font)
    app.setPalette(make_palette())
    app.setWindowIcon(QIcon(logo_pixmap(64)))
    # Font sizes live in per-widget QFont roles (FontZoomController), not QSS:
    # this makes Ctrl+wheel zoom fast (no app-wide restyle).
    app.setStyleSheet(style_sheet_without_font_sizes())
    install_font_zoom(app)  # global Ctrl+Wheel / Ctrl+= / Ctrl+- / Ctrl+0
    return app


def main(argv=None) -> int:
    app = create_app(argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
