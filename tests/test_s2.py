# -*- coding: utf-8 -*-
import unittest

from litfinder.core.s2 import S2RateLimiter, normalize_s2_api_key, s2_retry_delay, S2_MIN_INTERVAL
from litfinder.core.sources.semantic_scholar import SemanticScholarSource


class S2KeyNormaliseTests(unittest.TestCase):
    def test_bare_key(self):
        self.assertEqual(normalize_s2_api_key("  a1B2c3D4  "), "a1B2c3D4")

    def test_email_line_and_whole_email(self):
        self.assertEqual(normalize_s2_api_key("S2 API Key: a1B2c3D4"), "a1B2c3D4")
        email = (
            "Dear L,\n\nThank you for requesting a Semantic Scholar API key!\n"
            "    S2 API Key: a1B2c3D4\n    Rate limit:\n"
            "        1 request per second, cumulative across all endpoints.\n"
        )
        self.assertEqual(normalize_s2_api_key(email), "a1B2c3D4")

    def test_quotes_and_wrapped_key(self):
        self.assertEqual(normalize_s2_api_key('"a1B2 c3D4"'), "a1B2c3D4")
        self.assertEqual(normalize_s2_api_key("a1B2\nc3D4"), "a1B2c3D4")

    def test_source_normalises_pasted_email_line(self):
        src = SemanticScholarSource("S2 API Key: a1B2c3D4")
        self.assertEqual(src.api_key, "a1B2c3D4")


class S2RateLimiterTests(unittest.TestCase):
    def test_backoff_is_exponential_and_base_is_conservative(self):
        self.assertEqual([s2_retry_delay(i) for i in range(3)], [4.0, 8.0, 16.0])
        self.assertGreaterEqual(S2_MIN_INTERVAL, 2.5)

    def test_shared_interval_and_penalty(self):
        class Fake:
            t = 100.0
            slept = []

        def sleep(sec, cancel_event=None):
            Fake.slept.append(round(sec, 3))
            Fake.t += sec

        lim = S2RateLimiter(1.1, clock=lambda: Fake.t, sleep=sleep)
        lim.wait()
        lim.wait()
        lim.wait()
        self.assertEqual(Fake.slept, [1.1, 1.1])
        lim.penalize(2.0)
        lim.wait()
        self.assertEqual(Fake.slept[-1], 2.0)
        lim.reset()
        lim.wait()
        self.assertEqual(len(Fake.slept), 3)  # reset permits one immediate request
        lim.wait()
        self.assertEqual(Fake.slept[-1], 1.1)


if __name__ == "__main__":
    unittest.main()
