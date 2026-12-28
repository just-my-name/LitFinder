# -*- coding: utf-8 -*-
"""v1.15.6: compact numbered authors and lightweight LaTeX in translations."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault(
        "QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    )

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from litfinder.core.models import Author, Paper
from litfinder.ui.widgets import PaperCard, authors_html


class AuthorsLayoutTests(unittest.TestCase):
    def test_authors_are_inline_numbered_and_affiliations_are_one_per_line(self):
        paper = Paper(
            title="Test",
            authors=[
                Author("Rei Yokoyama", ["Department of Physics, Kyoto University",
                                        "Yaqumo Inc."]),
                Author("Takumi Kashimoto", ["department of physics, kyoto university"]),
                Author("Someone Else", ["Yaqumo Inc."]),
                Author("No Affil", []),
            ],
        )
        out = authors_html(paper)
        author_line, aff_block = out.split("<br>", 1)

        # One continuous comma-separated author line, not a row per author.
        self.assertEqual(author_line.count("<br>"), 0)
        self.assertEqual(author_line.count(", "), 3)
        self.assertIn("Rei Yokoyama</span><sup", author_line)
        self.assertIn('>1,2</sup>', author_line)   # two affiliations on first author
        self.assertIn('Takumi Kashimoto</span><sup', author_line)
        self.assertIn('>1</sup>', author_line)    # punctuation/case duplicate reuses 1
        self.assertIn('Someone Else</span><sup', author_line)
        self.assertIn('>2</sup>', author_line)
        self.assertTrue(author_line.endswith("No Affil</span>"))  # unknown -> no number

        # Distinct affiliations: one hard line each, numbered by first appearance,
        # full text (no 240-character clipping / semicolon join).
        aff_lines = aff_block.split("<br>")
        self.assertEqual(len(aff_lines), 2)
        self.assertIn(">1.</span>", aff_lines[0])
        self.assertIn("Department of Physics, Kyoto University", aff_lines[0])
        self.assertIn(">2.</span>", aff_lines[1])
        self.assertIn("Yaqumo Inc.", aff_lines[1])

    def test_all_authors_are_shown_inline_without_the_old_15_author_cutoff(self):
        authors = [Author(f"Author{i:02d}", [f"Institute {i % 3 + 1}"]) for i in range(20)]
        out = authors_html(Paper(title="Many authors", authors=authors))
        author_line, aff_block = out.split("<br>", 1)
        for i in range(20):
            self.assertIn(f"Author{i:02d}", author_line)
        self.assertNotIn("… 等，共", out)
        self.assertEqual(author_line.count("<sup"), 20)
        self.assertEqual(len(aff_block.split("<br>")), 3)

    def test_no_affiliations_keeps_names_inline_and_shows_hint_below(self):
        out = authors_html(Paper(title="No units", authors=[
            Author("Alice", []), Author("Bob", []), Author("Carol", []),
        ]))
        author_line, hint = out.split("<br>", 1)
        self.assertEqual(author_line.count(", "), 2)
        self.assertNotIn("<sup", author_line)
        self.assertNotIn("<sup", hint)
        self.assertIn("该来源未提供作者单位信息", hint)

    def test_find_highlight_applies_to_names_and_affiliations(self):
        paper = Paper(title="Find", authors=[
            Author("Rei Yokoyama", ["Kyoto University"]),
            Author("Other Author", ["Yaqumo Inc."]),
        ])
        out = authors_html(paper, "yokoyama")
        self.assertIn("Rei ", out)
        self.assertIn('background-color:#FFE066;color:#172033;">Yokoyama', out)
        self.assertIn('>1</sup>', out)
        out2 = authors_html(paper, "kyoto")
        self.assertIn('background-color:#FFE066;color:#172033;">Kyoto</span> University', out2)


class TranslationMathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.card = PaperCard(
            Paper(title="Original title", abstract="Original abstract"), 1
        )

    def tearDown(self):
        self.card.close()
        self.card.deleteLater()
        self.app.processEvents()

    def test_translated_title_and_abstract_render_latex_as_safe_rich_text(self):
        self.card.apply_translation_result({
            "ok": True,
            "title": r"连续捕获 1080 个 $^{171}\mathrm{Yb}$ 原子与 $10^{-9}$ 精度",
            "abstract": (
                r"我们展示 $^{171}\mathrm{Yb}_{2}$ 分子和 \alpha+\beta；"
                r"原始 <b>$x^2$</b> 文本不能变成 HTML。"
            ),
        })
        title = self.card.translation_title_label
        abstract = self.card.translation_text_label
        self.assertEqual(title.textFormat(), Qt.TextFormat.RichText)
        self.assertEqual(abstract.textFormat(), Qt.TextFormat.RichText)
        self.assertIn("<sup>171</sup>Yb", title.text())
        self.assertIn("10<sup>-9</sup>", title.text())
        self.assertNotIn("$", title.text())
        self.assertNotIn(r"\mathrm", title.text())

        text = abstract.text()
        self.assertIn("<sup>171</sup>Yb<sub>2</sub>", text)
        self.assertIn("α+β", text)
        self.assertIn("&lt;b&gt;x<sup>2</sup>&lt;/b&gt;", text)
        self.assertNotIn("<b>", text)  # raw translated HTML is escaped
        self.assertNotIn("$", text)
        self.assertNotIn(r"\mathrm", text)

    def test_plain_translation_stays_plain_and_retry_resets_format(self):
        self.card.apply_translation_result({
            "ok": True,
            "title": r"含公式 $x^2$ 的标题",
            "abstract": r"含公式 $\alpha$ 的摘要",
        })
        self.assertEqual(
            self.card.translation_text_label.textFormat(), Qt.TextFormat.RichText
        )

        self.card.begin_translation()
        self.assertEqual(
            self.card.translation_title_label.textFormat(), Qt.TextFormat.PlainText
        )
        self.assertEqual(
            self.card.translation_text_label.textFormat(), Qt.TextFormat.PlainText
        )
        self.assertIn("正在联网翻译", self.card.translation_text_label.text())

        plain = {
            "ok": True,
            "title": "不含公式的中文标题",
            "abstract": "普通中文摘要，包含 a < b & c 也原样显示。",
        }
        self.card.apply_translation_result(plain)
        self.assertEqual(
            self.card.translation_title_label.textFormat(), Qt.TextFormat.PlainText
        )
        self.assertEqual(
            self.card.translation_text_label.textFormat(), Qt.TextFormat.PlainText
        )
        self.assertEqual(
            self.card.translation_text_label.text(), plain["abstract"]
        )

    def test_failure_message_remains_plain_text(self):
        self.card.begin_translation()
        self.card.apply_translation_result({"ok": False, "message": "网络失败：稍后重试"})
        self.assertEqual(
            self.card.translation_text_label.textFormat(), Qt.TextFormat.PlainText
        )
        self.assertEqual(self.card.translation_text_label.text(), "网络失败：稍后重试")


if __name__ == "__main__":
    unittest.main(verbosity=2)
