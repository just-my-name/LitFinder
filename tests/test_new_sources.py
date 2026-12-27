# -*- coding: utf-8 -*-
"""Offline parser / registry tests for the v1.14 free sources."""
import unittest

from litfinder.core.sources.datacite import _parse_doi_record
from litfinder.core.sources.europepmc import _parse_result as parse_epmc
from litfinder.core.sources.hal import _parse_doc as parse_hal
from litfinder.core.sources.inspire import _parse_record as parse_inspire
from litfinder.core.sources import DEFAULT_ORDER, build_sources


class NewSourceParserTests(unittest.TestCase):
    def test_inspire_parses_authors_affiliations_and_arxiv(self):
        rec = {
            "id": 123,
            "metadata": {
                "titles": [{"title": "Optical $^{171}\\mathrm{Yb}$ tweezers"}],
                "authors": [{
                    "full_name": "He, Yang-Guang",
                    "raw_affiliations": [{"value": "University of Science and Technology of China"}],
                }],
                "abstracts": [{"value": "An abstract."}],
                "arxiv_eprints": [{"value": "2612.40601", "categories": ["quant-ph"]}],
                "publication_info": [{"journal_title": "Phys.Rev.A", "journal_volume": "106", "artid": "022604"}],
                "citation_count": 7,
                "earliest_date": "2026-08-04",
                "document_type": ["article"],
            },
        }
        p = parse_inspire(rec)
        self.assertIsNotNone(p)
        self.assertEqual(p.source, "INSPIRE-HEP")
        self.assertEqual(p.title, "Optical $^{171}\\mathrm{Yb}$ tweezers")
        self.assertEqual(p.authors[0].name, "He, Yang-Guang")
        self.assertTrue(p.authors[0].affiliations)
        self.assertEqual(p.arxiv_id, "2612.40601")
        self.assertEqual(p.cited_by, 7)
        self.assertEqual(p.date, "2026-08-04")
        self.assertEqual(p.venue, "Phys.Rev.A")
        self.assertEqual(p.volume, "106")
        self.assertEqual(p.pages, "022604")
        self.assertEqual(p.ids["inspire"], "123")

    def test_europepmc_parses_author_affiliations_and_citations(self):
        rec = {
            "id": "123456", "source": "MED", "pmid": "123456", "pmcid": "PMC1",
            "title": "Optical tweezers in biology.",
            "authorList": {"author": [{
                "firstName": "Sai", "lastName": "Mund", "fullName": "Mund SS",
                "authorAffiliationDetailsList": {"authorAffiliation": [{"affiliation": "RRCAT, India"}]},
            }]},
            "journalInfo": {"volume": "10", "issue": "2", "journal": {"title": "Nature", "issn": "1234-5678"}},
            "pageInfo": "12-20", "firstPublicationDate": "2026-11-09", "pubYear": "2027",
            "abstractText": "Abstract.", "citedByCount": 9,
            "pubTypeList": {"pubType": ["Journal Article"]},
            "doi": "10.1000/test.1", "isOpenAccess": "Y",
            "fullTextUrlList": {"fullTextUrl": [{"documentStyle": "pdf", "url": "https://example.org/a.pdf"}]},
        }
        p = parse_epmc(rec)
        self.assertIsNotNone(p)
        self.assertEqual(p.source, "Europe PMC")
        self.assertEqual(p.title, "Optical tweezers in biology")
        self.assertEqual(p.authors[0].name, "Sai Mund")
        self.assertEqual(p.authors[0].affiliations[0], "RRCAT, India")
        self.assertEqual(p.pages, "12-20")
        self.assertEqual(p.volume, "10")
        self.assertEqual(p.issue, "2")
        self.assertEqual(p.issn, "1234-5678")
        self.assertEqual(p.date, "2026-11-09")
        self.assertEqual(p.year, 2027)
        self.assertEqual(p.cited_by, 9)
        self.assertEqual(p.doi, "10.1000/test.1")
        self.assertEqual(p.pdf_url, "https://example.org/a.pdf")
        self.assertEqual(p.ids["pmid"], "123456")
        self.assertEqual(p.kind, "article")

    def test_datacite_parses_creators_descriptions_and_preprint(self):
        rec = {
            "id": "10.1234/abcd",
            "attributes": {
                "doi": "10.1234/abcd",
                "titles": [{"title": "A preprint title"}],
                "creators": [{
                    "givenName": "Yang-Guang", "familyName": "He",
                    "affiliation": [{"name": "USTC"}],
                }],
                "descriptions": [{"descriptionType": "Abstract", "description": "Abstract text."}],
                "publicationYear": 2026, "published": "2026-08-04",
                "created": "2026-08-05T01:02:03Z",
                "citationCount": 3, "url": "https://example.org/item",
                "publisher": "arXiv", "types": {"resourceTypeGeneral": "Preprint"},
                "container": {},
            },
        }
        p = _parse_doi_record(rec)
        self.assertIsNotNone(p)
        self.assertEqual(p.source, "DataCite")
        self.assertEqual(p.title, "A preprint title")
        self.assertEqual(p.authors[0].name, "Yang-Guang He")
        self.assertEqual(p.authors[0].affiliations[0], "USTC")
        self.assertEqual(p.date, "2026-08-04")
        self.assertEqual(p.cited_by, 3)
        self.assertEqual(p.kind, "preprint")
        self.assertEqual(p.doi, "10.1234/abcd")
        self.assertEqual(p.url, "https://example.org/item")

    def test_hal_parses_solr_doc(self):
        doc = {
            "title_s": ["Recent Progress on Optical Fiber Tweezers"],
            "abstract_s": ["An abstract."],
            "authFullName_s": ["Alice A", "Bob B"],
            "producedDate_tdate": "2025-01-01T00:00:00Z",
            "producedDateY_i": 2025,
            "doiId_s": "10.1002/adom.202403140",
            "uri_s": "https://hal.science/hal-00000001v1",
            "docType_s": "ART", "journalTitle_s": "Advanced Optical Materials",
            "volume_s": "13", "page_s": "1-10",
        }
        p = parse_hal(doc)
        self.assertIsNotNone(p)
        self.assertEqual(p.source, "HAL")
        self.assertEqual(p.title, "Recent Progress on Optical Fiber Tweezers")
        self.assertEqual([a.name for a in p.authors], ["Alice A", "Bob B"])
        self.assertEqual(p.date, "2025-01-01")
        self.assertEqual(p.venue, "Advanced Optical Materials")
        self.assertEqual(p.doi, "10.1002/adom.202403140")
        self.assertEqual(p.url, "https://hal.science/hal-00000001v1")
        self.assertEqual(p.volume, "13")
        self.assertEqual(p.pages, "1-10")
        self.assertEqual(p.kind, "article")


class NewSourceRegistryTests(unittest.TestCase):
    def test_all_sources_registered_and_tooltips_describe_bias(self):
        srcs = build_sources({})
        for sid in ("inspire", "europepmc", "datacite", "hal"):
            self.assertIn(sid, srcs)
            self.assertIn(sid, DEFAULT_ORDER)
        for sid, src in srcs.items():
            self.assertIn("倾向", src.description, sid)
        # Physics-friendly default: INSPIRE on; biomedical/interdisciplinary opt-in.
        self.assertTrue(srcs["inspire"].default_enabled)
        self.assertFalse(srcs["europepmc"].default_enabled)
        self.assertFalse(srcs["datacite"].default_enabled)
        self.assertFalse(srcs["hal"].default_enabled)


if __name__ == "__main__":
    unittest.main()
