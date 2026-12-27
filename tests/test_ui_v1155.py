# -*- coding: utf-8 -*-
"""UI regressions for v1.15.5: themes, scrollable dialogs, settings/About copy."""
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault(
        "QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    )

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea

from litfinder import config as app_config
from litfinder import theme
from litfinder.ui import main_window as mw
from litfinder.ui.dialogs import AboutDialog, SettingsDialog
from litfinder.ui.font_zoom import install_font_zoom


def _luminance(color: str) -> float:
    channels = []
    for i in (1, 3, 5):
        c = int(color[i:i + 2], 16) / 255.0
        channels.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class _UiTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        try:
            cls.app.setStyle("Fusion")
        except Exception:
            pass
        cls.zoom = install_font_zoom(cls.app)
        cls._old_config_dir = os.environ.get("LITFINDER_CONFIG_DIR")
        cls._tmp = tempfile.TemporaryDirectory(prefix="litfinder_ui_v1155_")
        os.environ["LITFINDER_CONFIG_DIR"] = cls._tmp.name

    @classmethod
    def tearDownClass(cls):
        cls.zoom.set_scale(1.0)
        theme.apply_theme(cls.app, "blue")
        cls.app.processEvents()
        if cls._old_config_dir is None:
            os.environ.pop("LITFINDER_CONFIG_DIR", None)
        else:
            os.environ["LITFINDER_CONFIG_DIR"] = cls._old_config_dir
        cls._tmp.cleanup()

    def setUp(self):
        self._tracked_widgets = []
        self._probe_patch = mock.patch.object(mw.MainWindow, "_probe_zotero")
        self._probe_patch.start()
        self.zoom.set_scale(1.0)
        theme.apply_theme(self.app, "blue")
        self.zoom.refresh_fonts()
        app_config.save_config(dict(app_config.DEFAULTS))
        self._pump(60)

    def tearDown(self):
        for widget in reversed(self._tracked_widgets):
            try:
                if isinstance(widget, mw.MainWindow):
                    widget._zotero_timer.stop()
                widget.close()
                widget.deleteLater()
            except RuntimeError:
                pass
        self.app.processEvents()
        try:
            self._probe_patch.stop()
        except RuntimeError:
            pass
        self.zoom.set_scale(1.0)
        theme.apply_theme(self.app, "blue")
        self.zoom.refresh_fonts()
        self._pump(60)

    def _pump(self, ms: int = 150) -> None:
        end = time.monotonic() + ms / 1000.0
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.004)

    def _track(self, widget):
        self._tracked_widgets.append(widget)
        return widget

    def _window(self, **overrides):
        cfg = dict(app_config.DEFAULTS)
        cfg.update(overrides)
        win = mw.MainWindow(config=cfg)
        win._zotero_timer.stop()
        self._track(win)
        return win

    @staticmethod
    def _labels(widget):
        return widget.findChildren(QLabel)


class ThemeTests(_UiTestBase):
    def test_six_presets_and_default(self):
        self.assertEqual(theme.THEME_ORDER, ("blue", "red", "green", "yellow", "orange", "purple"))
        self.assertEqual(
            [theme.THEMES[k].label for k in theme.THEME_ORDER],
            ["蓝色", "红色", "绿色", "黄色", "橙色", "紫色"],
        )
        self.assertEqual(app_config.DEFAULTS["theme_color"], "blue")
        self.assertEqual(len({theme.THEMES[k].accent for k in theme.THEME_ORDER}), 6)
        for bad in (None, "", "chartreuse", "orange-ish"):
            self.assertEqual(theme.resolve_theme_key(bad), "blue")
        self.assertEqual(theme.resolve_theme_key("YELLOW"), "yellow")

    def test_theme_styles_keep_roles_white_reading_surfaces_and_button_contrast(self):
        roles = theme.font_roles()
        decl_count = len(re.findall(r"font-size\s*:\s*\d+(?:\.\d+)?px", theme.style_sheet("blue")))
        self.assertGreaterEqual(len(roles), 75)
        self.assertEqual(decl_count, len(roles))
        self.assertEqual(roles["cardLabel"], 12.0)
        self.assertEqual(roles["aboutBody"], 12.0)
        self.assertEqual(roles["aboutAccent"], 12.0)
        self.assertEqual(roles["aboutFine"], 11.0)
        self.assertEqual(roles["themeChip"], 12.0)

        white_surfaces = (
            "QFrame#paperCard { background: #FFFFFF;",
            "QFrame#citeCard { background: #FFFFFF;",
            "QFrame#translationBox { background: #FFFFFF;",
            "QFrame#resultsPanel { background-color: #FFFFFF;",
            "QFrame#dialogCard { background: #FFFFFF;",
        )
        for key in theme.THEME_ORDER:
            t = theme.THEMES[key]
            qss = theme.style_sheet(key)
            self.assertEqual(
                len(re.findall(r"font-size\s*:\s*\d+(?:\.\d+)?px", qss)),
                len(roles),
                key,
            )
            self.assertIn(
                f"QPushButton#searchButton {{ background: {t.accent}; color: {t.accent_contrast};",
                qss,
                key,
            )
            self.assertIn(
                f"QPushButton#primaryBtn {{ background: {t.accent}; color: {t.accent_contrast};",
                qss,
                key,
            )
            self.assertIn(f"selection-color: {t.accent_contrast};", qss, key)
            busy = next(
                (line for line in qss.splitlines() if line.startswith('QPushButton#searchButton[busy="true"]')),
                "",
            )
            self.assertIn("color: #FFFFFF;", busy, key)
            for surface in white_surfaces:
                self.assertIn(surface, qss, (key, surface))
            self.assertIn(f'QPushButton#themeChip[themeKey="{key}"]:checked', qss)
            plain = theme.style_sheet_without_font_sizes(key)
            self.assertNotIn("font-size", plain)
            self.assertIn(f"background: {t.accent};", plain)

        # Default blue keeps the original primary accent.
        self.assertEqual(theme.THEMES["blue"].accent, "#2F5BE3")
        self.assertIn("color: #2F5BE3", theme.style_sheet_without_font_sizes("blue"))

    def test_palette_colors_are_readable_for_every_theme(self):
        for key, t in theme.THEMES.items():
            self.assertGreaterEqual(_contrast(t.accent, t.accent_contrast), 4.5, key)
            self.assertGreaterEqual(_contrast(t.accent_dark, "#FFFFFF"), 4.5, key)
            self.assertGreaterEqual(_contrast(t.accent_muted, "#FFFFFF"), 4.5, key)
            self.assertGreaterEqual(_contrast(t.accent_dark, t.accent_soft), 4.5, key)
        # Yellow uses dark ink on its gold accent instead of low-contrast white.
        self.assertEqual(theme.THEMES["yellow"].accent_contrast, "#2B2100")

    def test_apply_theme_updates_application_and_keeps_font_zoom(self):
        win = self._window()
        win.show()
        self._pump(200)
        self.zoom.set_scale(1.2)
        self._pump(160)
        self.assertEqual(win.search_input.font().pixelSize(), 18)

        theme.apply_theme(self.app, "purple")
        self._pump(150)
        self.assertEqual(self.app.property("litfinder_theme_key"), "purple")
        self.assertEqual(
            self.app.palette().color(QPalette.ColorRole.Highlight).name().upper(), "#7A4E9E"
        )
        self.assertEqual(
            self.app.palette().color(QPalette.ColorRole.Link).name().upper(), "#5F3B80"
        )
        self.assertEqual(self.app.styleSheet(), theme.style_sheet_without_font_sizes("purple"))
        self.assertIn(
            "QLabel#aboutAccent { font-weight: 700; color: #5F3B80; }",
            self.app.styleSheet(),
        )
        # Swapping the app stylesheet must not silently reset Ctrl+wheel zoom.
        self.assertEqual(win.search_input.font().pixelSize(), 18)
        title = win.findChild(QLabel, "appTitle")
        self.assertIsNotNone(title)
        self.assertEqual(title.font().pixelSize(), 29)

    def test_saving_theme_updates_main_open_about_and_new_dialogs(self):
        win = self._window()
        win.show()
        about = self._track(AboutDialog(win))
        about.show()
        self._pump(250)
        self.zoom.set_scale(1.2)
        self._pump(200)

        values = {
            "openalex_api_key": "",
            "semantic_scholar_api_key": "",
            "default_expanded": True,
            "remember_last_search": True,
            "search_timeout_seconds": 120,
            "theme_color": "orange",
        }
        with mock.patch.object(mw, "SettingsDialog") as dialog_cls:
            dialog = mock.MagicMock()
            dialog.exec.return_value = 1
            dialog.values.return_value = values
            dialog_cls.return_value = dialog
            win._open_settings()
        self._pump(250)

        self.assertEqual(win.config["theme_color"], "orange")
        self.assertEqual(app_config.load_config()["theme_color"], "orange")
        self.assertEqual(self.app.property("litfinder_theme_key"), "orange")
        self.assertEqual(self.app.styleSheet(), theme.style_sheet_without_font_sizes("orange"))
        self.assertEqual(
            self.app.palette().color(QPalette.ColorRole.Highlight).name().upper(), "#B45922"
        )
        # An already-open dialog follows the app-wide palette / QSS too.
        self.assertTrue(about.isVisible())
        self.assertEqual(
            about.palette().color(QPalette.ColorRole.Highlight).name().upper(), "#B45922"
        )
        self.assertEqual(
            about.palette().color(QPalette.ColorRole.Link).name().upper(), "#934215"
        )
        self.assertEqual(win.search_input.font().pixelSize(), 18)

        reopened = SettingsDialog(win.config, win)
        self._track(reopened)
        self.assertEqual(reopened.selected_theme_key(), "orange")
        reopened.reject()


class SettingsAndAboutTests(_UiTestBase):
    def _settings(self, config=None, show=False):
        dialog = SettingsDialog(dict(config or app_config.DEFAULTS))
        self._track(dialog)
        if show:
            dialog.show()
            self._pump(300)
        return dialog

    def test_settings_is_scrollable_and_reaches_bottom_at_large_font_and_small_height(self):
        dialog = self._settings(show=True)
        self.assertIsInstance(dialog.scroll, QScrollArea)
        self.assertIs(dialog.scroll.widget(), dialog.scroll_content)
        self.assertEqual(
            dialog.scroll.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.assertLessEqual(dialog.minimumHeight(), 360)
        cap = max(dialog.minimumHeight(), min(760, int(dialog._available_screen_height() * 0.90)))
        self.assertEqual(dialog.maximumHeight(), cap)
        self.assertLessEqual(dialog.height(), dialog.maximumHeight())

        dialog.resize(dialog.width(), dialog.minimumHeight())
        self._pump(160)
        self.zoom.set_scale(1.4)
        self._pump(350)
        scrollbar = dialog.scroll.verticalScrollBar()
        self.assertGreater(scrollbar.maximum(), 0)
        self.assertGreater(dialog.scroll.viewport().height(), 0)
        self.assertLessEqual(dialog.height(), dialog.maximumHeight())

        path = next(
            label for label in self._labels(dialog) if label.text().startswith("配置文件：")
        )
        scrollbar.setValue(scrollbar.maximum())
        self._pump(120)
        viewport = dialog.scroll.viewport()
        pos = path.mapTo(viewport, QPoint(0, 0))
        self.assertLess(pos.y(), viewport.height())
        self.assertGreater(pos.y() + path.height(), 0)
        self.assertFalse(path.visibleRegion().isEmpty())

    def test_settings_copy_cleanup_and_smaller_key_labels(self):
        dialog = self._settings(show=True)
        labels = self._labels(dialog)
        text = "\n".join(label.text() for label in labels)
        self.assertNotIn("可选：填写免费 API Key", text)
        self.assertNotIn("OpenAlex / Semantic Scholar 的检索更稳定", text)
        self.assertNotIn("通常需等待", text)
        self.assertNotIn("10–15 秒", text)
        self.assertIn("OpenAlex 匿名检索经常被限流；注册免费 Key 后基本即时返回。", text)
        self.assertNotIn("直接粘贴", text)
        self.assertNotIn("整行或整封邮件也能识别", text)
        self.assertNotIn("直接粘贴", dialog.s2_edit.placeholderText())
        self.assertEqual(dialog.s2_edit.placeholderText(), "留空则使用匿名接口（限流较严）")
        self.assertIn("保存后会自动勾选 Semantic Scholar 数据源", text)
        self.assertIn("2.5 秒/次", text)

        key_labels = [
            label for label in labels
            if label.text() in ("OpenAlex API Key（可选）", "Semantic Scholar API Key（S2，免费）")
        ]
        self.assertEqual(len(key_labels), 2)
        for label in key_labels:
            self.assertEqual(label.objectName(), "cardLabel")
            self.assertEqual(label.font().pixelSize(), 12)
        self.assertEqual(theme.font_roles()["cardLabel"], 12.0)

    def test_settings_theme_picker_roundtrip_and_icons(self):
        dialog = self._settings(show=True)
        self.assertEqual(
            list(dialog._theme_buttons), ["blue", "red", "green", "yellow", "orange", "purple"]
        )
        self.assertEqual(
            [dialog._theme_buttons[k].text() for k in dialog._theme_buttons],
            ["蓝色（默认）", "红色", "绿色", "黄色", "橙色", "紫色"],
        )
        for key, button in dialog._theme_buttons.items():
            self.assertTrue(button.isCheckable(), key)
            self.assertTrue(button.isChecked() if key == "blue" else not button.isChecked(), key)
            self.assertFalse(button.icon().isNull(), key)
            self.assertEqual(button.objectName(), "themeChip")
        self.assertEqual(dialog.selected_theme_key(), "blue")
        self.assertEqual(dialog.values()["theme_color"], "blue")

        dialog._theme_buttons["red"].click()
        self._pump(80)
        self.assertEqual(dialog.selected_theme_key(), "red")
        self.assertEqual(dialog.values()["theme_color"], "red")
        self.assertFalse(dialog._theme_buttons["blue"].isChecked())

        green = self._settings({**app_config.DEFAULTS, "theme_color": "green"})
        self.assertEqual(green.selected_theme_key(), "green")
        self.assertTrue(green._theme_buttons["green"].isChecked())

        fallback = self._settings({**app_config.DEFAULTS, "theme_color": "not-a-theme"})
        self.assertEqual(fallback.selected_theme_key(), "blue")

    def test_privacy_moved_to_about_and_about_fonts_reduced(self):
        settings = self._settings(show=True)
        settings_text = "\n".join(label.text() for label in self._labels(settings))
        self.assertNotIn("LitFinder 没有服务器", settings_text)
        self.assertNotIn("API Key 仅保存在本机配置文件中", settings_text)
        self.assertEqual(settings.findChildren(QLabel, "privacyBox"), [])

        about = AboutDialog()
        self._track(about)
        about.show()
        self._pump(300)
        body = about.findChild(QLabel, "aboutBody")
        accent = about.findChild(QLabel, "aboutAccent")
        fine = about.findChild(QLabel, "aboutFine")
        self.assertIsNotNone(body)
        self.assertIsNotNone(accent)
        self.assertIsNotNone(fine)
        content = body.text()
        self.assertIn("数据来源与隐私", content)
        for source in (
            "OpenAlex", "arXiv", "Crossref", "DOAJ", "INSPIRE-HEP",
            "Europe PMC", "DataCite", "HAL", "Semantic Scholar",
        ):
            self.assertIn(source, content)
        self.assertIn("检索请求从本机直接发往以下学术数据库的官方接口", content)
        self.assertIn("LitFinder 没有服务器", content)
        self.assertIn("遥测或第三方中转", content)
        self.assertIn("不调用任何 AI/LLM 服务", content)
        self.assertIn("API Key 仅保存在本机配置文件中", content)
        self.assertNotIn("数据来源（均为官方接口直连）", content)
        self.assertNotIn("无第三方中转 · 无遥测 · 无 AI 调用。", content)

        roles = theme.font_roles()
        self.assertEqual(roles["aboutBody"], 12.0)
        self.assertEqual(roles["aboutAccent"], 12.0)
        self.assertEqual(roles["aboutFine"], 11.0)
        self.assertEqual(body.font().pixelSize(), 12)
        self.assertEqual(accent.font().pixelSize(), 12)
        self.assertEqual(fine.font().pixelSize(), 11)
        self.assertLess(body.font().pixelSize(), 13)
        self.assertEqual(accent.textFormat(), Qt.TextFormat.PlainText)
        self.assertEqual(about.minimumHeight(), 300)
        self.assertLessEqual(about.maximumHeight(), 680)

    def test_about_scrolls_when_font_is_large(self):
        self.zoom.set_scale(1.4)
        self._pump(120)
        about = AboutDialog()
        self._track(about)
        about.show()
        self._pump(250)
        about.resize(about.width(), about.minimumHeight())
        self._pump(220)
        scrollbar = about.scroll.verticalScrollBar()
        self.assertGreater(scrollbar.maximum(), 0)
        fine = about.findChild(QLabel, "aboutFine")
        self.assertIsNotNone(fine)
        scrollbar.setValue(scrollbar.maximum())
        self._pump(120)
        viewport = about.scroll.viewport()
        pos = fine.mapTo(viewport, QPoint(0, 0))
        self.assertLess(pos.y(), viewport.height())
        self.assertGreater(pos.y() + fine.height(), 0)
        self.assertFalse(fine.visibleRegion().isEmpty())


if __name__ == "__main__":
    unittest.main(verbosity=2)
