# -*- coding: utf-8 -*-
"""v1.15.4 regressions: direct network connections and total search timeout."""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import requests.utils

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from litfinder import config as app_config
from litfinder.core.errors import Cancelled
from litfinder.core.models import Paper
from litfinder.core.pipeline import (
    LiteraturePipeline,
    SearchOptions,
    search_timeout_seconds,
)


class DirectConnectionTests(unittest.TestCase):
    def test_proxy_lookup_is_disabled_for_all_requests(self):
        self.assertEqual(requests.utils.getproxies(), {})

    def test_inherited_proxy_env_is_not_used(self):
        env = {
            "HTTP_PROXY": "http://127.0.0.1:9999",
            "HTTPS_PROXY": "http://127.0.0.1:9999",
            "ALL_PROXY": "http://127.0.0.1:9999",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertEqual(
                requests.utils.get_environ_proxies("https://api.openalex.org/works"), {}
            )

    def test_no_proxy_port_is_hardcoded_in_network_code(self):
        root = Path(__file__).resolve().parents[1] / "litfinder" / "core"
        text = (root / "net.py").read_text(encoding="utf-8")
        self.assertNotIn("7897", text)
        self.assertNotIn("normalize_windows_registry_proxies", text)


class FakeSource:
    def __init__(self, name, delay=0.0, title="A paper"):
        self.name = name
        self.delay = delay
        self.title = title

    def search(self, query, limit=30, year_from=None, year_to=None,
               on_status=None, cancel_event=None, advanced=None,
               sort="relevance"):
        if self.delay:
            if cancel_event is not None:
                if cancel_event.wait(self.delay):
                    raise Cancelled()
            else:
                time.sleep(self.delay)
        return [Paper(title=f"{self.title} from {self.name}", source=self.name,
                      authors=[])]


class SearchTimeoutTests(unittest.TestCase):
    def _pipeline(self, timeout):
        return LiteraturePipeline(
            {"search_timeout_seconds": timeout},
            sources={
                "fast": FakeSource("FastSource", 0.0),
                "slow": FakeSource("SlowSource", 1.0),
            },
        )

    def test_timeout_returns_partial_results_and_marks_timed_out(self):
        srcs = {"fast": FakeSource("FastSource", 0.0),
                "slow": FakeSource("SlowSource", 1.0)}
        events = []
        pipe = LiteraturePipeline({"search_timeout_seconds": 0.15}, sources=srcs)
        t0 = time.monotonic()
        out = pipe.search(
            SearchOptions(query="x", source_ids=["fast", "slow"], limit=5),
            on_source_done=lambda sid, papers, warn: events.append(sid),
        )
        elapsed = time.monotonic() - t0
        self.assertTrue(out.timed_out)
        self.assertFalse(out.cancelled)
        self.assertLess(elapsed, 0.8)
        self.assertEqual(out.source_counts, {"fast": 1, "slow": 0})
        self.assertEqual([p.source for p in out.papers], ["FastSource"])
        self.assertIn("超时", out.warnings.get("slow", ""))
        self.assertNotIn("slow", events)

    def test_zero_timeout_means_unlimited(self):
        pipe = self._pipeline(0)
        out = pipe.search(SearchOptions(query="x", source_ids=["fast"], limit=5))
        self.assertFalse(out.timed_out)
        self.assertEqual(len(out.papers), 1)
        self.assertFalse(out.warnings)

    def test_valid_timeout_and_invalid_values(self):
        self.assertEqual(search_timeout_seconds({"search_timeout_seconds": 120}), 120.0)
        self.assertEqual(search_timeout_seconds({"search_timeout_seconds": 0}), 0.0)
        self.assertEqual(search_timeout_seconds({"search_timeout_seconds": "bad"}), 0.0)
        self.assertEqual(search_timeout_seconds({}), 120.0)

    def test_user_cancellation_still_reports_cancelled(self):
        srcs = {"slow": FakeSource("SlowSource", 5.0)}
        pipe = LiteraturePipeline({"search_timeout_seconds": 10}, sources=srcs)
        cancel = threading.Event()
        threading.Timer(0.1, cancel.set).start()
        t0 = time.monotonic()
        out = pipe.search(
            SearchOptions(query="x", source_ids=["slow"], limit=5),
            cancel_event=cancel,
        )
        self.assertTrue(out.cancelled)
        self.assertFalse(out.timed_out)
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_default_config_has_timeout(self):
        self.assertEqual(app_config.DEFAULTS["search_timeout_seconds"], 120)


if __name__ == "__main__":
    unittest.main(verbosity=2)
