"""The real urllib client against a loopback stub that behaves like the HerbLens internal API."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from django.test import SimpleTestCase

from qe.herblens import HerbLensClient, HerbLensError, HerbLensUnavailable

TOKEN = "stub-token"


class _StubHandler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # keep test output quiet
        pass

    def _send(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.headers.get("X-HerbLens-Quality-Token") != TOKEN:
            return self._send(404, {"error": "not_found"})
        if self.path == "/api/internal/quality/meta/":
            return self._send(200, {"backend": "mvp_keyword"})
        if self.path.startswith("/api/internal/quality/knowledge/kn-missing"):
            return self._send(404, {"error": "knowledge_not_found"})
        if self.path.startswith("/old-herblens/"):
            page = b"<html><body>Page not found (404)</body></html>"
            self.send_response(404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return None
        return self._send(500, {"error": "boom"})

    def do_POST(self) -> None:
        if self.headers.get("X-HerbLens-Quality-Token") != TOKEN:
            return self._send(404, {"error": "not_found"})
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        return self._send(200, {"echo": body})


class HerbLensClientTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        super().tearDownClass()

    def test_sends_token_and_parses_json(self) -> None:
        client = HerbLensClient(self.url, TOKEN, 5)
        self.assertEqual(client.meta(), {"backend": "mvp_keyword"})
        echo = client.search("胃胀 口苦", topics=["piman"], limit=2)["echo"]
        self.assertEqual(echo, {"query": "胃胀 口苦", "topics": ["piman"], "limit": 2, "include_content": False})

    def test_disabled_api_or_wrong_token_is_unavailable(self) -> None:
        with self.assertRaisesMessage(HerbLensUnavailable, "令牌不匹配"):
            HerbLensClient(self.url, "wrong", 5).meta()
        with self.assertRaisesMessage(HerbLensUnavailable, "QUALITY_HERBLENS_TOKEN"):
            HerbLensClient(self.url, "", 5).meta()

    def test_missing_knowledge_is_none_and_other_errors_surface(self) -> None:
        client = HerbLensClient(self.url, TOKEN, 5)
        self.assertIsNone(client.knowledge("kn-missing"))
        with self.assertRaises(HerbLensError) as ctx:
            client.knowledge("kn-other")
        self.assertEqual(ctx.exception.status, 500)

    def test_server_without_quality_routes_is_explained(self) -> None:
        client = HerbLensClient(self.url, TOKEN, 5)
        with self.assertRaisesMessage(HerbLensUnavailable, "没有 Quality 内部接口"):
            client._request("GET", "/old-herblens/api/internal/quality/meta/")

    def test_connection_refused_is_unavailable(self) -> None:
        probe = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        port = probe.server_address[1]
        probe.server_close()
        with self.assertRaisesMessage(HerbLensUnavailable, "无法连接 HerbLens"):
            HerbLensClient(f"http://127.0.0.1:{port}", TOKEN, 2).meta()
