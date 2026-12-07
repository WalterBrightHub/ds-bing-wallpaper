"""网络传输层：系统代理失效时应回退直连。"""
from __future__ import annotations

import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import bing  # noqa: E402


class _FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b'{"images": []}'


class TransportTests(unittest.TestCase):
    def setUp(self):
        self._orig = (
            bing.urllib.request.getproxies,
            bing.urllib.request.urlopen,
            bing._DIRECT_OPENER.open,
            bing.last_transport(),
        )
        self.direct_calls = []

    def tearDown(self):
        (bing.urllib.request.getproxies, bing.urllib.request.urlopen,
         bing._DIRECT_OPENER.open, _transport) = self._orig
        bing._set_transport(_transport)

    def _patch(self, proxies, proxy_fails=True, direct_fails=False):
        bing.urllib.request.getproxies = lambda: proxies

        def fake_urlopen(req, timeout=None):
            if proxy_fails:
                raise urllib.error.URLError("<urlopen error EOF occurred in violation of protocol>")
            return _FakeResponse()

        def fake_direct(req, timeout=None):
            self.direct_calls.append(req)
            if direct_fails:
                raise urllib.error.URLError("direct also down")
            return _FakeResponse()

        bing.urllib.request.urlopen = fake_urlopen
        bing._DIRECT_OPENER.open = fake_direct

    def test_falls_back_to_direct_when_proxy_fails(self):
        self._patch({"https": "http://127.0.0.1:7890"})
        response = bing._open("https://www.bing.com/x", 5)
        self.assertIsInstance(response, _FakeResponse)
        self.assertEqual(bing.last_transport(), "direct-fallback")
        self.assertEqual(len(self.direct_calls), 1)

    def test_retry_uses_a_fresh_request(self):
        # 复用被 urllib 改写过的 Request 会稳定失败,所以回退必须重新构造。
        self._patch({"https": "http://127.0.0.1:7890"})
        bing._open("https://www.bing.com/x", 5)
        req = self.direct_calls[0]
        self.assertIsInstance(req, bing.urllib.request.Request)
        self.assertEqual(req.full_url, "https://www.bing.com/x")

    def test_uses_proxy_when_it_works(self):
        self._patch({"https": "http://127.0.0.1:7890"}, proxy_fails=False)
        bing._open("https://www.bing.com/x", 5)
        self.assertEqual(bing.last_transport(), "proxy")
        self.assertEqual(self.direct_calls, [])

    def test_no_proxy_goes_direct(self):
        self._patch({})
        bing._open("https://www.bing.com/x", 5)
        self.assertEqual(bing.last_transport(), "direct")
        self.assertEqual(len(self.direct_calls), 1)

    def test_reports_proxy_error_when_direct_also_fails(self):
        self._patch({"https": "http://127.0.0.1:7890"}, direct_fails=True)
        with self.assertRaises(urllib.error.URLError) as ctx:
            bing._open("https://www.bing.com/x", 5)
        self.assertIn("EOF", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
