# -*- coding: utf-8 -*-
"""Offline unit tests for the pure-Python core (no network, no Qt)."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from litfinder.core.advanced import AdvancedQuery, matches_advanced
from litfinder.core.aggregate import merge_results, sort_papers
from litfinder.core.citations import _extract_work_id
from litfinder.core.glossary import translate_query
from litfinder.core.query_logic import matches_query_plan, parse_query_plan
from litfinder.core.models import Author, Paper
from litfinder.core.sources.arxiv import build_arxiv_query
from litfinder.core.textutil import (
    arxiv_abs_url,
    clean_markup,
    formal_doi,
    formal_doi_link,
    is_anonymous_author,
    is_arxiv_doi,
    normalize_doi,
    preferred_article_url,
    reconstruct_abstract,
    split_name,
)
from litfinder.core.zotero import papers_to_ris, to_zotero_item


class GlossaryTests(unittest.TestCase):
    def test_chinese_only(self):
        q = translate_query("冷原子")
        self.assertTrue(q.translated)
        self.assertEqual(q.query, "cold atoms")

    def test_multiple_chinese_terms(self):
        q = translate_query("冷原子 激光冷却 光镊")
        self.assertEqual(q.query, "cold atoms laser cooling optical tweezers")
        self.assertTrue(q.translated)

    def test_mixed_chinese_english(self):
        cases = {
            "冷原子 quantum computing": "cold atoms quantum computing",
            "光镊 DNA": "optical tweezers DNA",
            "laser cooling 量子纠错": "laser cooling quantum error correction",
            "quantum computing 量子算法": "quantum computing quantum algorithm",
            "Rydberg 原子阵列 experiment": "Rydberg atom array experiment",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                q = translate_query(raw)
                self.assertTrue(q.translated)
                self.assertEqual(q.query, expected)

    def test_english_untouched(self):
        q = translate_query("optical tweezers")
        self.assertFalse(q.translated)
        self.assertEqual(q.query, "optical tweezers")

    def test_english_with_fullwidth_separators_is_untouched(self):
        # A pure-English query may still contain full-width Chinese punctuation
        # (e.g. a previously remembered query).  It must not be reported as
        # "未识别到内置中文关键词" or go through the Chinese translation branch.
        raw = 'quantum computing，optical tweezers OR "Neutral atom arrays"'
        q = translate_query(raw)
        self.assertFalse(q.translated)
        self.assertFalse(q.untranslated)
        self.assertEqual(q.note, "")
        self.assertEqual(q.query, raw)

    def test_unknown_chinese_kept_verbatim(self):
        q = translate_query("未知的中文词")
        self.assertFalse(q.translated)
        self.assertTrue(q.untranslated)
        self.assertEqual(q.query, "未知的中文词")
        self.assertTrue(q.note)

    def test_partially_unknown_chinese_is_noted(self):
        q = translate_query("冷原子 未知词")
        self.assertTrue(q.translated)
        self.assertEqual(q.query, "cold atoms")
        self.assertTrue(q.untranslated)
        self.assertTrue(q.note)

    def test_query_template_keeps_unknown_slots_and_operators(self):
        from litfinder.core.glossary import fill_query_template

        q = translate_query("冷原子 未知词")
        self.assertEqual(q.untranslated_terms, ["未知词"])
        self.assertEqual(q.query_template, "cold atoms __LF_UNK_0__")
        self.assertEqual(fill_query_template(q, ["unknown word"]), "cold atoms unknown word")

        q2 = translate_query("冷原子、未知词")
        self.assertEqual(q2.query_template, "cold atoms、 __LF_UNK_0__")
        self.assertEqual(fill_query_template(q2, ["unknown word"]), "cold atoms、 unknown word")

        # all-unknown + Chinese OR: operators are preserved for auto translation
        q3 = translate_query("未知词 或 神秘词")
        self.assertEqual(q3.untranslated_terms, ["未知词", "神秘词"])
        self.assertEqual(q3.query_template, "__LF_UNK_0__ OR __LF_UNK_1__")
        self.assertEqual(
            fill_query_template(q3, ["unknown word", "mystery word"]),
            "unknown word OR mystery word",
        )
        self.assertEqual(q.query_template.count("__LF_UNK_"), 1)
        self.assertEqual(translate_query("冷原子").query_template, "")


class TextUtilTests(unittest.TestCase):
    def test_reconstruct_abstract(self):
        inv = {"Hello": [0], "world": [1, 3], "again": [2]}
        self.assertEqual(reconstruct_abstract(inv), "Hello world again world")
        self.assertEqual(reconstruct_abstract(None), "")

    def test_clean_markup(self):
        raw = "<jats:p>Hello <jats:italic>world</jats:italic>.</jats:p><jats:p>Next &amp; last</jats:p>"
        cleaned = clean_markup(raw)
        self.assertIn("Hello world.", cleaned)
        self.assertIn("Next & last", cleaned)

    def test_normalize_doi(self):
        self.assertEqual(normalize_doi("https://doi.org/10.1146/ABC"), "10.1146/ABC")
        self.assertEqual(normalize_doi("doi:10.1000/xyz"), "10.1000/xyz")
        self.assertEqual(normalize_doi("not a doi"), "")
        self.assertEqual(normalize_doi(""), "")

    def test_split_name(self):
        a = split_name("Jeffrey R. Moffitt")
        self.assertEqual(a["firstName"], "Jeffrey R.")
        self.assertEqual(a["lastName"], "Moffitt")
        b = split_name("Moffitt, Jeffrey R.")
        self.assertEqual(b["firstName"], "Jeffrey R.")
        self.assertEqual(b["lastName"], "Moffitt")
        c = split_name("张伟")
        self.assertEqual(c, {"creatorType": "author", "name": "张伟"})
        d = split_name("Plato")
        self.assertEqual(d, {"creatorType": "author", "name": "Plato"})


class ArxivQueryTests(unittest.TestCase):
    def test_words(self):
        self.assertEqual(
            build_arxiv_query("optical tweezers"),
            "all:optical AND all:tweezers",
        )

    def test_phrase(self):
        self.assertEqual(
            build_arxiv_query('"optical tweezers"'),
            'all:"optical tweezers"',
        )

    def test_field_syntax_passthrough(self):
        raw = 'ti:"quantum computing" AND cat:quant-ph'
        self.assertEqual(build_arxiv_query(raw), raw)


class AggregateTests(unittest.TestCase):
    def _papers(self):
        p1 = Paper(
            title="Quantum Optics Test Paper",
            date="2024-01-02",
            abstract="short",
            authors=[Author("A. Author", ["Institute One"])],
            venue="",
            source="OpenAlex",
            doi="10.1234/ABC",
            cited_by=5,
            kind="article",
            score=0.0,
        )
        p2 = Paper(
            title="Quantum Optics Test Paper",
            date="2024-01-02",
            abstract="a much longer abstract text here",
            authors=[Author("A. Author"), Author("B. Author")],
            venue="arXiv · quant-ph",
            source="arXiv",
            pdf_url="https://arxiv.org/pdf/2401.00001.pdf",
            kind="preprint",
            arxiv_id="2401.00001v2",
            score=0.0,
        )
        p3 = Paper(
            title="Quantum Optics Test Paper",
            date="2024-01-02",
            authors=[Author("A. Author", ["Institute One"]), Author("B. Author", ["Institute Two"])],
            venue="Journal of Optics",
            source="Crossref",
            doi="10.1234/abc",
            cited_by=7,
            volume="12",
            score=0.0,
        )
        return p1, p2, p3

    def test_merge_by_doi_and_title(self):
        p1, p2, p3 = self._papers()
        merged = merge_results({"OpenAlex": [p1], "arXiv": [p2], "Crossref": [p3]})
        self.assertEqual(len(merged), 1)
        p = merged[0]
        self.assertEqual(set(p.sources), {"OpenAlex", "arXiv", "Crossref"})
        self.assertIn("longer abstract", p.abstract)
        self.assertEqual(p.venue, "Journal of Optics")
        self.assertEqual(p.kind, "article")
        self.assertEqual(p.doi, "10.1234/ABC")
        self.assertEqual(p.pdf_url, "https://arxiv.org/pdf/2401.00001.pdf")
        self.assertEqual(p.volume, "12")
        self.assertEqual(p.cited_by, 7)
        self.assertGreater(p.score, 0)

    def test_formal_doi_beats_arxiv_doi_when_merging(self):
        arxiv_rec = Paper(
            title="Lambda enhanced gray molasses loading in nanophotonic traps",
            source="OpenAlex",
            venue="arXiv · physics.optics",
            doi="10.48550/arXiv.2605.13387",
            arxiv_id="2605.13387",
            url="https://arxiv.org/abs/2605.13387",
            kind="preprint",
        )
        formal = Paper(
            title="Lambda enhanced gray molasses loading in nanophotonic traps",
            source="Crossref",
            venue="PRX Quantum",
            doi="10.1103/5l6x-4377",
            url="https://doi.org/10.1103/5l6x-4377",
            kind="article",
        )
        merged = merge_results({"OpenAlex": [arxiv_rec], "Crossref": [formal]})
        self.assertEqual(len(merged), 1)
        p = merged[0]
        self.assertEqual(p.doi, "10.1103/5l6x-4377")
        self.assertEqual(p.venue, "PRX Quantum")
        self.assertEqual(preferred_article_url(p), "https://doi.org/10.1103/5l6x-4377")
        self.assertEqual(arxiv_abs_url(p), "https://arxiv.org/abs/2605.13387")

        # Even if an arXiv DOI record is merged later, it must not demote the formal DOI.
        formal_first = Paper(
            title="Another journal paper with an arXiv version",
            source="OpenAlex", doi="10.1103/abc-1234",
            url="https://doi.org/10.1103/abc-1234", kind="article",
        )
        arxiv_late = Paper(
            title="Another journal paper with an arXiv version",
            source="arXiv", arxiv_id="2605.00001",
            doi="10.48550/arXiv.2605.00001",
            url="https://arxiv.org/abs/2605.00001", kind="preprint",
        )
        merged2 = merge_results({"OpenAlex": [formal_first], "arXiv": [arxiv_late]})
        self.assertEqual(merged2[0].doi, "10.1103/abc-1234")

    def test_sort_modes(self):
        a = Paper(title="A", date="2020-01-01", cited_by=1, score=3.0, source="OpenAlex")
        b = Paper(title="B", date="2024-06-01", cited_by=10, score=2.0, source="OpenAlex")
        c = Paper(title="C", date="2022-01-01", cited_by=None, score=1.0, source="OpenAlex")
        papers = [a, b, c]
        self.assertEqual([p.title for p in sort_papers(papers, "relevance")], ["A", "B", "C"])
        self.assertEqual([p.title for p in sort_papers(papers, "latest")], ["B", "C", "A"])
        self.assertEqual([p.title for p in sort_papers(papers, "cited")], ["B", "A", "C"])


class ZoteroMappingTests(unittest.TestCase):
    def test_journal_article(self):
        p = Paper(
            title="A Journal Paper",
            date="2024-05-12",
            abstract="Abstract text",
            authors=[Author("Alice Smith"), Author("张伟")],
            venue="Physical Review A",
            source="Crossref",
            sources=["Crossref", "OpenAlex"],
            doi="10.1103/PhysRevA.1.1",
            url="https://doi.org/10.1103/PhysRevA.1.1",
            volume="109",
            issue="2",
            pages="023456",
            issn="2469-9926",
            cited_by=12,
            kind="article",
        )
        item = to_zotero_item(p)
        self.assertEqual(item["itemType"], "journalArticle")
        self.assertEqual(item["publicationTitle"], "Physical Review A")
        self.assertEqual(item["DOI"], "10.1103/PhysRevA.1.1")
        self.assertEqual(item["date"], "2024-05-12")
        self.assertEqual(item["volume"], "109")
        self.assertEqual(len(item["creators"]), 2)
        self.assertEqual(item["creators"][0]["lastName"], "Smith")
        self.assertEqual(item["creators"][1]["name"], "张伟")

    def test_preprint(self):
        p = Paper(
            title="An arXiv Paper",
            date="2024-01-02",
            authors=[Author("Bob Jones")],
            venue="arXiv · quant-ph",
            source="arXiv",
            arxiv_id="2401.00001",
            url="https://arxiv.org/abs/2401.00001",
            kind="preprint",
        )
        item = to_zotero_item(p)
        self.assertEqual(item["itemType"], "preprint")
        self.assertEqual(item["repository"], "arXiv")
        self.assertEqual(item["archiveID"], "arXiv:2401.00001")

    def test_journal_article_with_arxiv_uses_arxiv_url_and_extra(self):
        p = Paper(
            title="A published paper with an arXiv version",
            authors=[Author("Alice Smith")],
            venue="Physical Review A",
            source="OpenAlex",
            arxiv_id="arXiv:2612.40177",
            doi="10.1103/ldqg-xtyn",
            url="https://doi.org/10.1103/ldqg-xtyn",
            kind="article",
        )
        item = to_zotero_item(p)
        self.assertEqual(item["itemType"], "journalArticle")
        self.assertEqual(item["DOI"], "10.1103/ldqg-xtyn")  # formal DOI kept
        self.assertEqual(item["url"], "https://arxiv.org/abs/2612.40177")
        self.assertIn("arXiv: 2612.40177", item["extra"].splitlines())
        ris = papers_to_ris([p])
        self.assertIn("UR  - https://arxiv.org/abs/2612.40177", ris)
        self.assertIn("DO  - 10.1103/ldqg-xtyn", ris)

    def test_proceedings(self):
        p = Paper(title="Proc", source="Crossref", venue="CLEO 2024", kind="proceedings")
        item = to_zotero_item(p)
        self.assertEqual(item["itemType"], "conferencePaper")
        self.assertEqual(item["proceedingsTitle"], "CLEO 2024")

    def test_ris(self):
        p = Paper(
            title="RIS Paper",
            authors=[Author("A. Author")],
            year=2024,
            source="OpenAlex",
            doi="10.1234/x",
            url="https://doi.org/10.1234/x",
            kind="article",
        )
        ris = papers_to_ris([p])
        self.assertIn("TY  - JOUR", ris)
        self.assertIn("TI  - RIS Paper", ris)
        self.assertIn("AU  - A. Author", ris)
        self.assertIn("DO  - 10.1234/x", ris)
        self.assertIn("ER  - ", ris)


class AnonymousAuthorTests(unittest.TestCase):
    def test_detection(self):
        self.assertTrue(is_anonymous_author("Anonymous"))
        self.assertTrue(is_anonymous_author("anonymous author"))
        self.assertTrue(is_anonymous_author(""))
        self.assertFalse(is_anonymous_author("Su-Peng Li"))
        self.assertFalse(is_anonymous_author("张伟"))

    def test_openalex_raw_author_name_fallback(self):
        from litfinder.core.sources.openalex import _parse_work

        work = {
            "id": "https://openalex.org/W7171734877",
            "doi": "https://doi.org/10.1103/9cy9-3jd3",
            "title": "Raman detuning compensation in atom gravimeters for surveys of marine gravity",
            "publication_year": 2026,
            "publication_date": "2026-08-20",
            "type": "article",
            "authorships": [
                {
                    "author": {"display_name": "Anonymous"},
                    "raw_author_name": "Su-Peng Li",
                    "institutions": [{"display_name": "University of Science and Technology of China"}],
                },
                {"author": {"display_name": "Xi Chen"}, "raw_author_name": "Xi Chen"},
            ],
        }
        p = _parse_work(work)
        self.assertIsNotNone(p)
        self.assertEqual(p.authors[0].name, "Su-Peng Li")
        self.assertEqual(p.authors[1].name, "Xi Chen")
        self.assertEqual(p.authors[0].affiliations, ["University of Science and Technology of China"])

    def test_openalex_keeps_literal_anonymous_when_no_raw_name(self):
        from litfinder.core.sources.openalex import _parse_work

        work = {
            "title": "A record with a genuinely anonymous author",
            "authorships": [{"author": {"display_name": "Anonymous"}}],
        }
        p = _parse_work(work)
        self.assertIsNotNone(p)
        self.assertEqual(p.authors[0].name, "Anonymous")

    def test_merge_prefers_named_authors_over_anonymous(self):
        p_openalex = Paper(
            title="Raman detuning compensation in atom gravimeters for surveys of marine gravity",
            source="OpenAlex",
            doi="10.1103/9cy9-3jd3",
            authors=[Author("Anonymous", ["USTC"]), Author("Xi Chen", ["USTC"])],
        )
        p_crossref = Paper(
            title="Raman detuning compensation in atom gravimeters for surveys of marine gravity",
            source="Crossref",
            doi="10.1103/9cy9-3jd3",
            authors=[Author("Su-Peng Li"), Author("Xi Chen")],
        )
        merged = merge_results({"OpenAlex": [p_openalex], "Crossref": [p_crossref]})
        self.assertEqual(len(merged), 1)
        self.assertEqual([a.name for a in merged[0].authors], ["Su-Peng Li", "Xi Chen"])


class AdvancedQueryTests(unittest.TestCase):
    def setUp(self):
        self.paper = Paper(
            title="Raman detuning compensation in atom gravimeters",
            abstract="We study laser cooling in an optical lattice.",
            authors=[Author("Su-Peng Li"), Author("Xi Chen")],
            venue="Physical Review Applied",
            cited_by=12,
            source="OpenAlex",
        )

    def test_field_matching(self):
        p = self.paper
        self.assertTrue(matches_advanced(p, AdvancedQuery(title="raman detuning")))
        self.assertTrue(matches_advanced(p, AdvancedQuery(abstract="optical lattice")))
        self.assertTrue(matches_advanced(p, AdvancedQuery(author="Su-Peng Li")))
        self.assertTrue(matches_advanced(p, AdvancedQuery(author="su peng li")))
        self.assertTrue(matches_advanced(p, AdvancedQuery(venue="Physical Review Applied")))
        self.assertTrue(matches_advanced(p, AdvancedQuery(min_citations=12)))
        self.assertFalse(matches_advanced(p, AdvancedQuery(min_citations=13)))
        self.assertFalse(matches_advanced(p, AdvancedQuery(title="quantum computing")))
        self.assertFalse(matches_advanced(p, AdvancedQuery(venue="Physical Review Letters")))
        self.assertFalse(matches_advanced(p, AdvancedQuery(author="Xi Chen2")))

    def test_inactive_accepts_all(self):
        self.assertTrue(matches_advanced(self.paper, AdvancedQuery()))
        self.assertFalse(AdvancedQuery().is_active())
        self.assertTrue(AdvancedQuery(title="x").is_active())
        self.assertTrue(AdvancedQuery(min_citations=0).is_active())

    def test_describe(self):
        adv = AdvancedQuery(author="Su-Peng Li", venue="PRA", min_citations=5)
        text = adv.describe()
        self.assertIn("Su-Peng Li", text)
        self.assertIn("PRA", text)
        self.assertIn("被引≥5", text)

    def test_unknown_terms_list(self):
        q = translate_query("冷原子 奇异词")
        self.assertEqual(q.query, "cold atoms")
        self.assertTrue(q.untranslated)
        self.assertEqual(q.untranslated_terms, ["奇异词"])
        q2 = translate_query("神秘词")
        self.assertFalse(q2.translated)
        self.assertEqual(q2.untranslated_terms, ["神秘词"])


class CitationIdTests(unittest.TestCase):
    def test_extract_work_id(self):
        self.assertEqual(_extract_work_id("https://openalex.org/W2116479507"), "W2116479507")
        self.assertEqual(_extract_work_id("W7171734877"), "W7171734877")
        self.assertEqual(_extract_work_id(""), "")
        self.assertEqual(_extract_work_id("https://example.org/not-an-id"), "")


class QueryLogicTests(unittest.TestCase):
    def test_comma_and_ideographic_comma_are_and(self):
        for raw in ["cold atoms, optical traps", "cold atoms、optical traps", "cold atoms；optical traps"]:
            plan = parse_query_plan(raw)
            self.assertEqual(len(plan.groups), 1)
            self.assertEqual(plan.groups[0], ["cold", "atoms", "optical", "traps"])
            self.assertTrue(plan.is_multi())

    def test_explicit_or(self):
        plan = parse_query_plan("cold atoms OR optical tweezers")
        self.assertTrue(plan.explicit_or)
        self.assertEqual(plan.groups, [["cold", "atoms"], ["optical", "tweezers"]])
        self.assertEqual(plan.variants(), ["cold atoms", "optical tweezers"])

    def test_chinese_or_and_ampersand(self):
        plan = parse_query_plan("冷原子 或 光镊")
        self.assertEqual(plan.groups, [["冷原子"], ["光镊"]])
        plan2 = parse_query_plan("cold atoms & optical lattice")
        self.assertEqual(plan2.groups, [["cold", "atoms", "optical", "lattice"]])

    def test_quoted_phrase_stays_one_term(self):
        plan = parse_query_plan('"optical tweezers" OR "atom interferometry"')
        self.assertEqual(plan.groups, [["optical tweezers"], ["atom interferometry"]])
        self.assertEqual(plan.variants(), ['"optical tweezers"', '"atom interferometry"'])

    def test_and_binds_tighter_than_or(self):
        plan = parse_query_plan("a b OR c d e")
        self.assertEqual(plan.groups, [["a", "b"], ["c", "d", "e"]])

    def test_single_term_is_not_multi(self):
        plan = parse_query_plan("laser")
        self.assertFalse(plan.is_multi())
        self.assertEqual(plan.variants(), ["laser"])

    def test_local_matching(self):
        p = Paper(
            title="Laser cooling of cold atoms",
            abstract="We trap atoms in an optical lattice.",
            venue="Physical Review A",
            authors=[Author("Su-Peng Li", ["University of Science and Technology of China"])],
            source="OpenAlex",
        )
        self.assertTrue(matches_query_plan(p, parse_query_plan("cold atoms, optical lattice")))
        self.assertFalse(matches_query_plan(p, parse_query_plan("cold atoms, quantum computing")))
        self.assertTrue(matches_query_plan(p, parse_query_plan("cold atoms OR quantum computing")))
        self.assertTrue(matches_query_plan(p, parse_query_plan("Su-Peng Li")))
        self.assertTrue(matches_query_plan(p, parse_query_plan("Physical Review A")))

    def test_translation_punctuation_terms(self):
        q = translate_query("冷原子、光镊，量子计算；未知词")
        self.assertEqual(q.query, "cold atoms、 optical tweezers， quantum computing")
        self.assertEqual(q.untranslated_terms, ["未知词"])
        self.assertEqual(translate_query("冷原子, 光镊").query, "cold atoms, optical tweezers")
        mixed = translate_query("冷原子 AND 光镊")
        self.assertEqual(mixed.query, "cold atoms AND optical tweezers")
        self.assertTrue(mixed.translated)
        # separators are preserved but do not break the AND semantics
        plan = parse_query_plan(q.query)
        self.assertEqual(plan.groups, [["cold", "atoms", "optical", "tweezers", "quantum", "computing"]])

    def test_chinese_boolean_operators_preserved(self):
        for raw in ["冷原子 或 光镊", "冷原子或光镊", "冷原子 或者 光镊"]:
            q = translate_query(raw)
            self.assertEqual(q.query, "cold atoms OR optical tweezers")
            self.assertFalse(q.untranslated_terms)
            plan = parse_query_plan(q.query)
            self.assertTrue(plan.explicit_or)
            self.assertEqual(plan.variants(), ["cold atoms", "optical tweezers"])
        q2 = translate_query("冷原子且光镊")
        self.assertEqual(q2.query, "cold atoms AND optical tweezers")
        self.assertEqual(parse_query_plan(q2.query).groups, [["cold", "atoms", "optical", "tweezers"]])


class ConfigTests(unittest.TestCase):
    def test_roundtrip(self):
        from litfinder import config as cfg
        old = os.environ.get("LITFINDER_CONFIG_DIR")
        with tempfile.TemporaryDirectory() as td:
            os.environ["LITFINDER_CONFIG_DIR"] = td
            try:
                self.assertEqual(cfg.load_config()["openalex_api_key"], "")
                self.assertTrue(cfg.load_config()["remember_last_search"])
                self.assertEqual(cfg.load_config()["last_search_query"], "")
                self.assertEqual(cfg.load_config()["font_zoom_scale"], 1.0)
                cfg.save_config({"openalex_api_key": "k1", "semantic_scholar_api_key": "k2"})
                loaded = cfg.load_config()
                self.assertEqual(loaded["openalex_api_key"], "k1")
                self.assertEqual(loaded["semantic_scholar_api_key"], "k2")
                self.assertTrue(loaded["default_expanded"])
                cfg.save_config({"openalex_api_key": "k1", "semantic_scholar_api_key": "k2",
                                 "default_expanded": False, "font_zoom_scale": 1.2})
                loaded = cfg.load_config()
                self.assertFalse(loaded["default_expanded"])
                self.assertAlmostEqual(loaded["font_zoom_scale"], 1.2)
            finally:
                if old is None:
                    os.environ.pop("LITFINDER_CONFIG_DIR", None)
                else:
                    os.environ["LITFINDER_CONFIG_DIR"] = old

    def test_portable_config_migrates_legacy_appdata(self):
        import json
        from pathlib import Path
        from unittest import mock

        from litfinder import config as cfg

        old_override = os.environ.pop("LITFINDER_CONFIG_DIR", None)
        old_appdata = os.environ.get("APPDATA")
        try:
            with tempfile.TemporaryDirectory() as td:
                legacy_dir = Path(td) / "AppData" / "LitFinder"
                legacy_dir.mkdir(parents=True)
                legacy_file = legacy_dir / "config.json"
                legacy_file.write_text(json.dumps({
                    "openalex_api_key": "legacy-key",
                    "semantic_scholar_api_key": "s2-key",
                    "default_expanded": False,
                }), encoding="utf-8")
                portable_root = Path(td) / "portable_app"
                portable_root.mkdir()
                os.environ["APPDATA"] = str(Path(td) / "AppData")
                with mock.patch.object(cfg, "_app_root", return_value=portable_root):
                    loaded = cfg.load_config()
                    portable = portable_root / "config.json"
                    self.assertTrue(portable.exists())
                    saved = json.loads(portable.read_text(encoding="utf-8"))
                    self.assertEqual(loaded["openalex_api_key"], "legacy-key")
                    self.assertEqual(saved["openalex_api_key"], "legacy-key")
                    self.assertEqual(saved["semantic_scholar_api_key"], "s2-key")
                    self.assertFalse(loaded["default_expanded"])
                    self.assertTrue(loaded["remember_last_search"])
                    self.assertEqual(loaded["last_search_query"], "")
                    self.assertTrue(legacy_file.exists())  # old file kept as backup
        finally:
            if old_appdata is None:
                os.environ.pop("APPDATA", None)
            else:
                os.environ["APPDATA"] = old_appdata
            if old_override is not None:
                os.environ["LITFINDER_CONFIG_DIR"] = old_override


class ThemeAndHighlightTests(unittest.TestCase):
    def test_formal_doi_helpers_do_not_misread_arxiv_doi(self):
        self.assertTrue(is_arxiv_doi("https://doi.org/10.48550/arXiv.2605.13387"))
        self.assertTrue(is_arxiv_doi("10.48550/arxiv.2605.13387"))
        self.assertFalse(is_arxiv_doi("10.1103/5l6x-4377"))
        self.assertEqual(formal_doi("10.48550/arXiv.2605.13387"), "")
        self.assertEqual(formal_doi("https://doi.org/10.1103/5l6x-4377"), "10.1103/5l6x-4377")
        self.assertEqual(formal_doi_link("10.1103/5l6x-4377"), "https://doi.org/10.1103/5l6x-4377")

        preprint = Paper(
            title="A preprint with only a DataCite DOI",
            source="OpenAlex", doi="10.48550/arXiv.2605.13387",
            arxiv_id="2605.13387", url="https://arxiv.org/abs/2605.13387", kind="preprint",
        )
        self.assertEqual(preferred_article_url(preprint), "https://arxiv.org/abs/2605.13387")

        published = Paper(
            title="A published paper with both DOIs/links",
            source="Crossref", doi="10.1103/5l6x-4377", arxiv_id="2605.13387",
            url="https://arxiv.org/abs/2605.13387", kind="article",
        )
        self.assertEqual(preferred_article_url(published), "https://doi.org/10.1103/5l6x-4377")
        self.assertEqual(arxiv_abs_url(published), "https://arxiv.org/abs/2605.13387")

    def test_font_roles_and_static_stylesheet_without_sizes(self):
        import re
        from litfinder.theme import font_roles, style_sheet, style_sheet_without_font_sizes

        base = style_sheet()
        roles = font_roles()
        decl_count = len(re.findall(r"font-size\s*:\s*\d+(?:\.\d+)?px", base))
        self.assertGreaterEqual(len(roles), 70)
        self.assertEqual(roles["paperTitle"], 15)
        self.assertEqual(roles["abstractText"], 13)
        self.assertEqual(roles["searchInput"], 15)
        self.assertEqual(roles["translatedAbstract"], 13)
        self.assertEqual(roles["translatedTitle"], 14)
        self.assertEqual(decl_count, len(roles))
        plain = style_sheet_without_font_sizes()
        self.assertNotIn("font-size", plain)
        self.assertIn("color: #2F5BE3", plain)  # the rest of the theme remains intact

    def test_highlight_text_html_escapes_and_marks_words(self):
        from litfinder.ui.widgets import highlight_text_html

        out = highlight_text_html("Cold atoms & <script> cold", "cold")
        self.assertEqual(out.count("background-color"), 2)
        self.assertIn(">Cold</span>", out)
        self.assertIn("&lt;script&gt;", out)  # never inject raw HTML
        self.assertNotIn("<script>", out)
        self.assertIn("&amp;", out)
        self.assertEqual(highlight_text_html("abc", ""), "abc")
        self.assertEqual(highlight_text_html("aaaa", "aa").count("background-color"), 2)
        self.assertEqual(highlight_text_html("中文 中文", "中文").count("background-color"), 2)


class TranslationTests(unittest.TestCase):
    def test_split_chunks_preserves_words_and_respects_limit(self):
        from litfinder.core.translation import _split_chunks

        text = "word " * 900
        chunks = _split_chunks(text, limit=1800)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 1800 for c in chunks))
        self.assertEqual(" ".join(chunks), " ".join(text.split()))

    def test_extract_texts_shape(self):
        from litfinder.core.translation import _extract_texts

        payload = [
            {"translations": [{"text": "标题翻译", "to": "zh-Hans"}]},
            {"translations": [{"text": "摘要翻译"}]},
        ]
        self.assertEqual(_extract_texts(payload), ["标题翻译", "摘要翻译"])
        with self.assertRaises(ValueError):
            _extract_texts({"unexpected": True})
        with self.assertRaises(ValueError):
            _extract_texts([{"translations": []}])

    def test_translate_paper_uses_microsoft_array_payload_and_handles_chunks(self):
        from unittest import mock

        from litfinder.core import translation as tr

        title = "Lambda enhanced gray molasses loading"
        abstract = ("This is a long abstract sentence. " * 80).strip()  # > 1800 chars -> chunks
        paper = Paper(title=title, abstract=abstract)
        captured = {}

        class Resp:
            status_code = 200
            text = ""

            def __init__(self, texts):
                self._texts = texts

            def json(self):
                return [{"translations": [{"text": "译:" + t[:30]}]} for t in self._texts]

        def fake_post(session, texts):
            captured["texts"] = texts
            return Resp(texts)

        with mock.patch.object(tr, "_post", side_effect=fake_post):
            res = tr.translate_paper(paper)
        self.assertTrue(res["ok"])
        self.assertEqual(res["title"], ("译:" + title[:30]).strip())
        self.assertIn("译:", res["abstract"])
        self.assertEqual(captured["texts"][0], title)
        self.assertGreaterEqual(len(captured["texts"]), 2)

        class FailResp(Resp):
            status_code = 500

            def json(self):
                return {}

        with mock.patch.object(tr, "_post", return_value=FailResp(inputs := [title, abstract])):
            bad = tr.translate_paper(Paper(title=title, abstract=""))
        self.assertFalse(bad["ok"])
        self.assertIn("500", bad["message"])

    def test_translate_terms_requests_english_and_preserves_order(self):
        from unittest import mock

        from litfinder.core import translation as tr

        captured = {}

        class Resp:
            status_code = 200
            text = ""

            def json(self):
                return [{"translations": [{"text": "EN:" + t}]} for t in captured["texts"]]

        def fake_request(session, texts, to_lang, from_lang=""):
            captured["texts"] = list(texts)
            captured["to_lang"] = to_lang
            captured["from_lang"] = from_lang
            return Resp()

        with mock.patch.object(tr, "_request_translation", side_effect=fake_request):
            res = tr.translate_terms(["奇异词", "未知词"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["translations"], ["EN:奇异词", "EN:未知词"])
        self.assertEqual(captured["texts"], ["奇异词", "未知词"])
        self.assertEqual(captured["to_lang"], "en")
        self.assertEqual(captured["from_lang"], "")

        # Whitespace-padded inputs are normalized; empty list makes no request.
        with mock.patch.object(tr, "_request_translation", side_effect=fake_request):
            res2 = tr.translate_terms([" 奇异词 "])
        self.assertTrue(res2["ok"])
        self.assertEqual(captured["texts"], ["奇异词"])
        with mock.patch.object(tr, "_request_translation") as mocked:
            empty = tr.translate_terms([])
        self.assertTrue(empty["ok"])
        self.assertEqual(empty["translations"], [])
        mocked.assert_not_called()

    def test_translate_terms_reports_http_errors(self):
        from unittest import mock

        from litfinder.core import translation as tr

        class FailResp:
            status_code = 500
            text = "server boom"

            def json(self):
                return {}

        with mock.patch.object(tr, "_request_translation", return_value=FailResp()):
            bad = tr.translate_terms(["奇异词"])
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["translations"], [])
        self.assertIn("500", bad["message"])


class LinkRepairAndCoverageTests(unittest.TestCase):
    def test_sciengine_url_repair(self):
        from litfinder.core.textutil import sciengine_landing_url

        doi = "10.3724/j.issn.1000-3045.2026z104098"
        resource = "https://www.sciengine.com/doi/10.3724/j.issn.1000-3045.2026Z104098"
        fixed = "https://www.sciengine.com/BCAS_CH/doi/10.3724/j.issn.1000-3045.2026Z104098"
        self.assertEqual(sciengine_landing_url(resource, "BCAS_CH", doi), fixed)
        # safeguards: ordinary abbreviations, wrong host, wrong path/DOI are ignored
        self.assertEqual(sciengine_landing_url(resource, "Bull. Chin. Acad. Sci.", doi), "")
        self.assertEqual(sciengine_landing_url(resource, "bcas_ch", doi), "")
        self.assertEqual(sciengine_landing_url("https://example.org/doi/x", "BCAS_CH", doi), "")
        self.assertEqual(sciengine_landing_url(resource, "BCAS_CH", "10.9999/other"), "")
        self.assertEqual(sciengine_landing_url("https://www.sciengine.com/elsewhere/x", "BCAS_CH", doi), "")

    def test_sciengine_crossref_item_sets_landing_url_and_preferred(self):
        from litfinder.core.sources.crossref import _parse_item

        item = {
            "title": ["Marine Gravimeter"],
            "DOI": "10.3724/j.issn.1000-3045.2026z104098",
            "container-title": ["Bulletin of Chinese Academy of Sciences"],
            "short-container-title": ["BCAS_CH"],
            "resource": {"primary": {
                "URL": "https://www.sciengine.com/doi/10.3724/j.issn.1000-3045.2026Z104098"
            }},
            "type": "journal-article",
            "published": {"date-parts": [[2026, 6, 1]]},
        }
        p = _parse_item(item)
        self.assertIsNotNone(p)
        self.assertEqual(p.title, "Marine Gravimeter")
        fixed = "https://www.sciengine.com/BCAS_CH/doi/10.3724/j.issn.1000-3045.2026Z104098"
        self.assertEqual(p.landing_url, fixed)
        self.assertEqual(preferred_article_url(p), fixed)

    def test_merge_carries_repaired_landing_url(self):
        doi = "10.3724/j.issn.1000-3045.2026z104098"
        fixed = "https://www.sciengine.com/BCAS_CH/doi/10.3724/j.issn.1000-3045.2026Z104098"
        oa = Paper(title="Marine Gravimeter", source="OpenAlex", doi=doi,
                   url="https://doi.org/" + doi)
        cr = Paper(title="Marine Gravimeter", source="Crossref", doi=doi,
                   url="https://doi.org/" + doi, landing_url=fixed)
        merged = merge_results({"OpenAlex": [oa], "Crossref": [cr]})
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].landing_url, fixed)
        self.assertEqual(preferred_article_url(merged[0]), fixed)

    def test_openalex_abstract_supplement_respects_limit_and_interleaves(self):
        from litfinder.core.sources.openalex import _merge_abstract_supplement, _simple_single_term

        main = [Paper(title=f"main {i}") for i in range(50)]
        extras = [Paper(title=f"abs {i}") for i in range(20)]
        out = _merge_abstract_supplement(main, extras, 50)
        self.assertEqual(len(out), 50)
        self.assertEqual(out[:25], main[:25])  # top half stays intact
        self.assertEqual(sum(p.title.startswith("abs") for p in out), 12)  # limit//4 cap
        self.assertEqual(sum(p.title.startswith("main") for p in out), 38)
        self.assertIn(main[37], out)
        self.assertNotIn(main[49], out)  # tail main hits are dropped to make room
        self.assertEqual(_merge_abstract_supplement(main, [], 50), main)
        out20 = _merge_abstract_supplement(main, extras, 20)
        self.assertEqual(len(out20), 20)
        self.assertEqual(sum(p.title.startswith("abs") for p in out20), 5)
        # only a single plain word is eligible for abstract pooling
        self.assertEqual(_simple_single_term(" gravimeter "), "gravimeter")
        self.assertEqual(_simple_single_term("gravimeter-wave"), "gravimeter-wave")
        self.assertEqual(_simple_single_term("cold atom"), "")
        self.assertEqual(_simple_single_term('"gravimeter"'), "")
        self.assertEqual(_simple_single_term("gravimeter OR magnetometer"), "")

    def test_pipeline_passes_sort_mode_to_sources(self):
        from litfinder.core.pipeline import LiteraturePipeline, SearchOptions

        class FakeSource:
            id = "fake"
            name = "Fake"
            default_enabled = True

            def __init__(self):
                self.seen = []

            def search(self, query, limit=30, year_from=None, year_to=None,
                       on_status=None, cancel_event=None, advanced=None,
                       sort="relevance"):
                self.seen.append((query, sort, limit))
                return [Paper(title="Fake paper", source="Fake")]

        source = FakeSource()
        pipe = LiteraturePipeline({}, sources={"fake": source})
        out = pipe.search(SearchOptions(query="gravimeter", source_ids=["fake"],
                                        limit=7, sort="latest"))
        self.assertEqual(source.seen, [("gravimeter", "latest", 7)])
        self.assertEqual(len(out.papers), 1)

    def test_openalex_sort_params_and_no_supplement_for_sorted_modes(self):
        from unittest import mock

        from litfinder.core.sources.openalex import OpenAlexSource

        class Resp:
            status_code = 200

            def json(self):
                return {"results": []}

        class Sess:
            def __init__(self):
                self.calls = []

            def get(self, url, params=None, timeout=None):
                self.calls.append(dict(params or {}))
                return Resp()

            def close(self):
                pass

        for mode, expected in (("latest", "publication_date:desc"),
                               ("cited", "cited_by_count:desc")):
            sess = Sess()
            with mock.patch("litfinder.core.sources.openalex.new_session", return_value=sess):
                OpenAlexSource().search("gravimeter", limit=5, sort=mode)
            self.assertEqual(sess.calls[0].get("sort"), expected)
            self.assertEqual(len(sess.calls), 1)  # no abstract supplement for sorted modes


class MathTextTests(unittest.TestCase):
    def test_render_scripts_and_greek(self):
        from litfinder.core.mathtext import render_math_text

        out = render_math_text(r"Using ${}^{171}\mathrm{Yb}$ and $10^{-9}$ $g$; $x_\mathrm{eff}$, $\alpha+\beta$.")
        self.assertIn("<sup>171</sup>Yb", out)
        self.assertIn("10<sup>-9</sup>", out)
        self.assertIn("x<sub>eff</sub>", out)
        self.assertIn("α+β", out)
        self.assertNotIn("$", out)
        self.assertNotIn("\\mathrm", out)

    def test_render_frac_sqrt_and_aps_conditionals(self):
        from litfinder.core.mathtext import render_math_text

        out = render_math_text(r"$A=\frac{1}{2}\sqrt{x}$")
        self.assertEqual(out, "A=1/2√(x)")
        out2 = render_math_text(
            r"$|\mathrm{Im}({E1}_{\mathrm{PNC}})|\ensuremath{\cong}"
            r"1.1\ifmmode\times\else\texttimes\fi{}{10}^{\ensuremath{-}9}$"
        )
        self.assertIn("E1<sub>PNC</sub>", out2)
        self.assertIn("≅", out2)
        self.assertIn("×10<sup>-9</sup>", out2)
        self.assertNotIn("ifmmode", out2)
        self.assertNotIn("texttimes", out2)

    def test_render_escapes_html_and_unknown_commands(self):
        from litfinder.core.mathtext import render_math_text

        self.assertEqual(render_math_text("a < b & c"), "a &lt; b &amp; c")
        out = render_math_text(r"<b> $\unknowncmd{hello}$ \textbf{world}")
        self.assertIn("&lt;b&gt;", out)  # raw HTML from data must never survive
        self.assertEqual(out.count("<b>"), 1)  # only the markup we generate ourselves
        self.assertIn("hello", out)
        self.assertIn("<b>world</b>", out)
        # invisible TeX helpers disappear
        self.assertNotIn("rule", render_math_text(r"$x\phantom{\rule{0.3em}{0ex}}y$"))
        self.assertEqual(render_math_text("$x\phantom{\rule{0.3em}{0ex}}y$"), "xy")

    def test_has_latex_and_fragment_highlight_keeps_tags(self):
        from litfinder.core.mathtext import has_latex
        from litfinder.ui.widgets import highlight_html_fragment

        self.assertTrue(has_latex("$x^2$"))
        self.assertTrue(has_latex(r"\alpha"))
        self.assertFalse(has_latex("plain title about gravity"))
        frag = "Using <sup>171</sup>Yb &amp; <i>test</i> Yb"
        out = highlight_html_fragment(frag, "Yb")
        self.assertIn("<sup>171</sup>", out)
        self.assertIn("<i>test</i>", out)
        self.assertIn("&amp;", out)
        self.assertEqual(out.count("background-color"), 2)
        self.assertIn(">Yb</span>", out)


class AffiliationEnrichmentTests(unittest.TestCase):
    class _Resp:
        def __init__(self, status, data, text=""):
            self.status_code = status
            self._data = data
            self.text = text

        def json(self):
            return self._data

    class _Session:
        def __init__(self, oa_data=None, oa_status=200, cr_data=None, cr_status=200,
                     html_text="", html_status=200):
            self.oa_data = oa_data if oa_data is not None else {"results": []}
            self.oa_status = oa_status
            self.cr_data = cr_data if cr_data is not None else {"message": {"items": []}}
            self.cr_status = cr_status
            self.html_text = html_text
            self.html_status = html_status
            self.calls = []

        def get(self, url, params=None, timeout=None):
            self.calls.append((url, params))
            if "openalex.org" in url:
                return AffiliationEnrichmentTests._Resp(self.oa_status, self.oa_data)
            if "arxiv.org/html" in url:
                return AffiliationEnrichmentTests._Resp(
                    self.html_status, {"error": "html"}, self.html_text
                )
            return AffiliationEnrichmentTests._Resp(self.cr_status, self.cr_data)

    @staticmethod
    def _oa_work(doi="10.1103/yk8d-43rk"):
        return {
            "id": "https://openalex.org/W1",
            "doi": "https://doi.org/" + doi,
            "title": "Minimally destructive fast imaging of single atoms",
            "publication_date": "2026-12-17",
            "publication_year": 2026,
            "type": "article",
            "authorships": [
                {"author": {"display_name": "Rei Yokoyama"},
                 "institutions": [{"display_name": "Kyoto University"}]},
                {"author": {"display_name": "Takumi Kashimoto"},
                 "institutions": [{"display_name": "Kyoto University"}]},
            ],
        }

    def test_enrich_via_openalex_batch_merges_affiliations_and_source(self):
        from litfinder.core.enrichment import _needs_enrichment, enrich_missing_affiliations
        from litfinder.core.sources.openalex import API as OA_API

        p = Paper(
            title="Minimally destructive fast imaging of single atoms",
            source="DOAJ", doi="10.1103/yk8d-43rk",
            authors=[Author("Rei Yokoyama"), Author("Takumi Kashimoto")],
        )
        no_doi = Paper(title="No DOI", authors=[Author("No DOI Person")])
        arxiv_doi = Paper(title="arXiv only", doi="10.48550/arXiv.2605.24175",
                          authors=[Author("A. Author")])
        self.assertFalse(_needs_enrichment(arxiv_doi))
        session = self._Session(oa_data={"results": [self._oa_work()]})
        filled = enrich_missing_affiliations([p, no_doi, arxiv_doi], {}, session=session)
        self.assertEqual(filled, 1)
        self.assertEqual(p.authors[0].affiliations, ["Kyoto University"])
        self.assertEqual(p.authors[1].affiliations, ["Kyoto University"])
        self.assertEqual(len(p.authors), 2)  # author union, no duplicates
        self.assertIn("OpenAlex", p.sources)
        self.assertEqual(p.date, "2026-12-17")
        self.assertEqual(len(session.calls), 1)
        url, params = session.calls[0]
        self.assertEqual(url, OA_API)
        self.assertIn("doi:10.1103/yk8d-43rk", params["filter"])
        self.assertNotIn("10.48550", params["filter"])

    def test_crossref_fallback_only_when_openalex_fails(self):
        from litfinder.core.enrichment import enrich_missing_affiliations
        from litfinder.core.sources.crossref import API as CR_API

        p = Paper(title="A paper without publisher-indexed affiliations", source="arXiv",
                  doi="10.1234/abc", authors=[Author("Alice Smith")])
        item = {
            "DOI": "10.1234/abc",
            "title": ["A paper without publisher-indexed affiliations"],
            "author": [{"given": "Alice", "family": "Smith",
                        "affiliation": [{"name": "Institute X"}]}],
            "container-title": ["Journal X"],
            "published": {"date-parts": [[2026, 1, 1]]},
            "type": "journal-article",
            "URL": "https://doi.org/10.1234/abc",
        }
        session = self._Session(oa_status=429, oa_data={"error": "rate limited"},
                                cr_data={"message": {"items": [item]}})
        filled = enrich_missing_affiliations([p], {}, session=session)
        self.assertEqual(filled, 1)
        self.assertEqual(p.authors[0].affiliations, ["Institute X"])
        self.assertIn("Crossref", p.sources)
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(session.calls[1][0], CR_API)

        # A completely empty OpenAlex answer is an unsuccessful lookup, so a
        # Crossref fallback request is allowed.
        p2 = Paper(title="Another paper with missing affiliation", source="DOAJ",
                   doi="10.1234/no-aff", authors=[Author("Nobody Known")])
        session2 = self._Session(oa_data={"results": []})
        self.assertEqual(enrich_missing_affiliations([p2], {}, session=session2), 0)
        self.assertEqual(len(session2.calls), 2)

        # But when OpenAlex answered positively (even if one record still has
        # no affiliations), do not spend seconds on a Crossref fallback.
        p4 = Paper(title="OpenAlex knows it but has no affiliations", source="DOAJ",
                   doi="10.1234/stubborn", authors=[Author("Nobody Known")])
        work = self._oa_work("10.1234/stubborn")
        work["authorships"] = [{"author": {"display_name": "Nobody Known"}, "institutions": []}]
        session4 = self._Session(oa_data={"results": [work]})
        self.assertEqual(enrich_missing_affiliations([p4], {}, session=session4), 0)
        self.assertEqual(len(session4.calls), 1)

        p3 = Paper(title="Has affiliation already", source="OpenAlex",
                   doi="10.1234/ok", authors=[Author("Known Author", ["Lab"])])
        session3 = self._Session()
        self.assertEqual(enrich_missing_affiliations([p3], {}, session=session3), 0)
        self.assertEqual(session3.calls, [])

    def test_arxiv_html_author_block_is_last_resort_for_affiliations(self):
        from litfinder.core.enrichment import enrich_missing_affiliations

        names = ["Guan-Qiang Li", "Ya-Feng Xue", "You-Jiao Dong",
                 "Chun-Yang Ren", "Ping Peng"]
        affiliation = (
            "School of Physics and Information Science, Shaanxi University of "
            "Science and Technology, Xi’an 710021, China"
        )
        paper = Paper(
            title="Fast and robust implementation of three-qubit quantum gates",
            source="arXiv", doi="10.1103/ldqg-xtyn", arxiv_id="2612.40177",
            authors=[Author(n) for n in names],
        )
        work = self._oa_work("10.1103/ldqg-xtyn")
        work["authorships"] = [
            {"author": {"display_name": n}, "institutions": []} for n in names
        ]
        parts = []
        for name in names:
            parts.append(
                '<span class="ltx_creator ltx_role_author">'
                f'<span class="ltx_personname">{name} </span>'
                '<span class="ltx_author_notes">'
                '<span class="ltx_contact ltx_role_affiliation">'
                '<span class="ltx_contact_name">Affiliation: </span>'
                f'{affiliation}</span></span></span>'
            )
        html = '<div class="ltx_authors">' + "".join(parts) + "</div>"
        session = self._Session(oa_data={"results": [work]}, html_text=html)
        filled = enrich_missing_affiliations([paper], {}, session=session)
        self.assertEqual(filled, 1)
        self.assertEqual(len(paper.authors), 5)
        self.assertTrue(all(a.affiliations == [affiliation] for a in paper.authors))
        self.assertEqual(len(session.calls), 2)  # OA batch + arXiv HTML; no Crossref
        self.assertTrue(session.calls[1][0].endswith("/2612.40177"))


class AuthorUnionTests(unittest.TestCase):
    def test_author_union_handles_family_name_first_order(self):
        oa = Paper(title="A Chinese name order test", source="OpenAlex",
                   authors=[Author("Li Guan-Qiang"), Author("Ya-Feng Xue")])
        ax = Paper(title="A Chinese name order test", source="arXiv", authors=[
            Author("Guan-Qiang Li", ["School of Physics"]), Author("Ya-Feng Xue")])
        merged = merge_results({"OpenAlex": [oa], "arXiv": [ax]})
        self.assertEqual(len(merged), 1)
        authors = merged[0].authors
        self.assertEqual(len(authors), 2)
        self.assertEqual(authors[0].affiliations, ["School of Physics"])

    def _paper(self, source, authors):
        return Paper(
            title="Fault-Tolerant Quantum Computation with Static Atomic Buses",
            source=source,
            doi="10.1103/n1ll-yxtt",
            authors=authors,
        )

    def test_author_union_prefers_full_names_and_unions_affiliations(self):
        oa = self._paper("OpenAlex", [
            Author("Matteo Bergonzoni", ["CNRS"]),
            Author("Laura Pecorari", ["Institut de Science et d'Ingénierie Supramoléculaires"]),
            Author("Cody Poole", ["University of Wisconsin–Madison"]),
        ])
        cr = self._paper("Crossref", [
            Author("M. Bergonzoni", ["University of Strasbourg", "CNRS"]),
            Author("Laura Pecorari", ["CNRS"]),
            Author("Cody Poole", ["University of Wisconsin-Madison,"]),
        ])
        merged = merge_results({"OpenAlex": [oa], "Crossref": [cr]})
        self.assertEqual(len(merged), 1)
        authors = merged[0].authors
        self.assertEqual([a.name for a in authors],
                         ["Matteo Bergonzoni", "Laura Pecorari", "Cody Poole"])
        self.assertEqual(set(authors[0].affiliations), {"CNRS", "University of Strasbourg"})
        self.assertEqual(set(authors[1].affiliations),
                         {"Institut de Science et d'Ingénierie Supramoléculaires", "CNRS"})
        self.assertEqual(len(authors[0].affiliations), 2)  # CNRS only once
        self.assertEqual(len(authors), 3)

    def test_author_union_keeps_affiliations_when_named_author_replaces_anonymous(self):
        oa = Paper(title="A test of anonymous author merge", source="OpenAlex",
                   authors=[Author("Anonymous", ["USTC"]), Author("Xi Chen")])
        cr = Paper(title="A test of anonymous author merge", source="Crossref",
                   authors=[Author("Su-Peng Li"), Author("Xi Chen", ["USTC"])])
        merged = merge_results({"OpenAlex": [oa], "Crossref": [cr]})
        self.assertEqual(len(merged), 1)
        names = [a.name for a in merged[0].authors]
        self.assertEqual(names, ["Su-Peng Li", "Xi Chen"])
        self.assertEqual(merged[0].authors[0].affiliations, ["USTC"])
        self.assertEqual(merged[0].authors[1].affiliations, ["USTC"])

    def test_author_union_matches_when_counts_differ(self):
        a = Paper(title="A paper with a different number of author records", source="OpenAlex",
                  authors=[Author("Alice Smith"), Author("Bob Jones", ["Lab B"])])
        b = Paper(title="A paper with a different number of author records", source="Crossref",
                  authors=[Author("B. Jones", ["Lab B2"]), Author("Carol White", ["Lab C"])])
        merged = merge_results({"OpenAlex": [a], "Crossref": [b]})
        self.assertEqual(len(merged), 1)
        authors = merged[0].authors
        self.assertEqual([x.name for x in authors], ["Alice Smith", "Bob Jones", "Carol White"])
        self.assertEqual(set(authors[1].affiliations), {"Lab B", "Lab B2"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
