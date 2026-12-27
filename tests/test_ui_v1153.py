# -*- coding: utf-8 -*-
"""UI-copy regressions for v1.15.3 (offscreen; no network, no real config)."""
import os
import sys
import tempfile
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

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from litfinder import config as app_config
from litfinder.ui import main_window as mw
from litfinder.ui.dialogs import SettingsDialog
from litfinder.ui.main_window import MainWindow


class V1153UiCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls._old_config_dir = os.environ.get("LITFINDER_CONFIG_DIR")
        cls._tmp = tempfile.TemporaryDirectory(prefix="litfinder_ui_test_")
        os.environ["LITFINDER_CONFIG_DIR"] = cls._tmp.name

    @classmethod
    def tearDownClass(cls):
        if cls._old_config_dir is None:
            os.environ.pop("LITFINDER_CONFIG_DIR", None)
        else:
            os.environ["LITFINDER_CONFIG_DIR"] = cls._old_config_dir
        cls._tmp.cleanup()

    def setUp(self):
        # Do not let the periodic Zotero connector probe touch 127.0.0.1 or
        # outlive this unit test.
        with mock.patch.object(MainWindow, "_probe_zotero"):
            self.win = MainWindow(config=dict(app_config.DEFAULTS))
        self.win._zotero_timer.stop()

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()

    def test_advanced_search_placeholders_are_generic(self):
        self.assertEqual(self.win.adv_title.placeholderText(), "More Is Different")
        self.assertEqual(self.win.adv_abstract.placeholderText(), "physics")
        self.assertEqual(self.win.adv_author.placeholderText(), "Albert Einstein")
        self.assertEqual(self.win.adv_venue.placeholderText(), "Nature")

    def test_welcome_page_has_no_example_buttons_or_dead_example_helpers(self):
        self.assertFalse(hasattr(mw, "EXAMPLES"))
        self.assertFalse(hasattr(self.win, "_search_example"))
        self.assertEqual(self.win.welcome_page.findChildren(QPushButton), [])
        self.assertEqual(self.win.findChildren(QPushButton, "exampleChip"), [])
        labels = [x.text() for x in self.win.welcome_page.findChildren(QLabel)]
        for old in ("optical tweezers", "激光冷却", "quantum computing",
                    "冷原子", "冷原子 qubit", "光镊 DNA"):
            self.assertNotIn(old, labels)

    def test_settings_config_path_is_computed_from_runtime_environment(self):
        dlg = SettingsDialog(self.win.config, self.win)
        labels = [x.text() for x in dlg.findChildren(QLabel)]
        self.assertIn(f"配置文件：{app_config.config_file()}", labels)
        self.assertTrue(any("litfinder_ui_test_" in x for x in labels))
        dlg.reject()

    def test_settings_s2_hint_matches_v1152_rate_limit(self):
        dlg = SettingsDialog(self.win.config, self.win)
        labels = "\n".join(x.text() for x in dlg.findChildren(QLabel))
        self.assertIn("2.5 秒/次", labels)
        self.assertNotIn("1.1 秒/次", labels)
        dlg.reject()

    def test_settings_search_timeout_field_roundtrip_and_clamp(self):
        config = dict(self.win.config)
        config["search_timeout_seconds"] = 75
        dlg = SettingsDialog(config, self.win)
        self.assertEqual(dlg.search_timeout_edit.text(), "75")
        self.assertEqual(dlg.values()["search_timeout_seconds"], 75)
        dlg.search_timeout_edit.setText("0")
        self.assertEqual(dlg.values()["search_timeout_seconds"], 0)
        dlg.search_timeout_edit.setText("9999")
        self.assertEqual(dlg.values()["search_timeout_seconds"], 600)
        dlg.reject()


if __name__ == "__main__":
    unittest.main(verbosity=2)
