"""The local web server: every API route, the security rules and the setup endpoints."""
import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from tests.helpers import demo_db, query

from app import server, setup


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        demo_db()
        setup.data_changed()
        port = server.free_port(18765)
        server.Handler.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
        cls.httpd.daemon_threads = True
        server.Handler.httpd = None  # the stop endpoint must not stop the test server
        cls.port = port
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.channel = query("SELECT channel_id FROM messages GROUP BY channel_id ORDER BY COUNT(*) DESC LIMIT 1")[0][0]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        h = {"Host": f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def get_json(self, path):
        r, data = self.req("GET", path)
        return r.status, json.loads(data or b"null"), r

    # ---- every route ------------------------------------------------------------------------
    def test_every_route_answers(self):
        params = {"/api/recap": "?year=2026", "/api/messages/list": f"?channel={self.channel}",
                  "/api/messages/search": "?q=game", "/api/export/conversation": f"?channel={self.channel}"}
        for route in server.ROUTES:
            with self.subTest(route=route):
                r, data = self.req("GET", route + params.get(route, ""))
                self.assertNotEqual(r.status, 500, data[:300])
                self.assertIn(r.status, (200, 400, 404), data[:300])

    def test_core_views(self):
        for path in ("/api/meta", "/api/overview", "/api/recap/years", "/api/recap?year=2026", "/api/messages/tree",
                     "/api/servers", "/api/account", "/api/activity/types", f"/api/messages/list?channel={self.channel}"):
            with self.subTest(path=path):
                status, body, _ = self.get_json(path)
                self.assertEqual(status, 200, body)

    def test_recap_knows_what_is_missing(self):
        status, r, _ = self.get_json("/api/recap?year=2026")
        self.assertEqual(status, 200)
        self.assertEqual(r["missing_logs"], ["modelling"])
        self.assertTrue(r["available"]["voice_hours"])
        self.assertGreater(r["messages"]["n"], 1000)
        status, meta, _ = self.get_json("/api/meta")
        self.assertEqual(meta["app"]["name"], "Unpacked")

    def test_search(self):
        status, r, _ = self.get_json("/api/messages/search?q=starforge")
        self.assertEqual(status, 200)
        self.assertGreater(r["total"], 10)

    # ---- security ---------------------------------------------------------------------------
    def test_headers(self):
        for path in ("/", "/api/meta", "/js/app.js"):
            r, _ = self.req("GET", path)
            self.assertEqual(r.status, 200)
            self.assertIn("default-src 'self'", r.getheader("Content-Security-Policy"))
            self.assertIn("connect-src 'self'", r.getheader("Content-Security-Policy"))
            self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
            self.assertEqual(r.getheader("X-Frame-Options"), "DENY")

    def test_foreign_host_is_refused(self):  # DNS rebinding
        r, _ = self.req("GET", "/api/meta", headers={"Host": "evil.example:80"})
        self.assertEqual(r.status, 403)

    def test_post_needs_same_origin_json(self):
        body = json.dumps({"confirm": "delete"})
        r, _ = self.req("POST", "/api/setup/delete", body, {"Content-Type": "application/json", "Origin": "http://evil.example"})
        self.assertEqual(r.status, 403)
        r, _ = self.req("POST", "/api/setup/delete", body, {"Content-Type": "text/plain"})
        self.assertEqual(r.status, 403)
        r, _ = self.req("POST", "/api/setup/delete", json.dumps({}), {"Content-Type": "application/json"})
        self.assertEqual(r.status, 400)  # no confirmation: nothing deleted
        self.assertTrue(server.DB_PATH.exists())

    def test_static_files_stay_inside_static(self):
        for path in ("/../app/server.py", "/%2e%2e/app/server.py", "/..%5capp%5cserver.py", "/js/../../app/common.py"):
            r, data = self.req("GET", path)
            self.assertNotIn(b"import ", data[:2000], path)

    def test_csv_formula_injection(self):
        out = server.to_csv({"columns": [{"key": "a", "label": "A"}], "rows": [{"a": "=HYPERLINK(1)"}, {"a": "-5"}, {"a": "+x"}]})
        text = out.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK(1)", text)
        self.assertIn("'+x", text)
        self.assertIn("\n-5", text.replace("\r", ""))

    # ---- setup ------------------------------------------------------------------------------
    def test_setup_status_and_share(self):
        status, st, _ = self.get_json("/api/setup/status")
        self.assertEqual(status, 200)
        self.assertTrue(st["ready"])
        self.assertEqual(st["db"]["state"], "ready")
        r, data = self.req("GET", "/api/setup/share")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Content-Type"), "application/zip")
        import io
        import zipfile
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertIn("Unpacked/start.bat", names)
        self.assertFalse([n for n in names if "/data/" in n or n.endswith(".db")])

    def test_gate_while_busy(self):
        setup.JOB.maintenance = True
        try:
            r, data = self.req("GET", "/api/meta")
            self.assertEqual(r.status, 503)
            self.assertTrue(json.loads(data)["setup"])
            r, _ = self.req("GET", "/api/setup/status")
            self.assertEqual(r.status, 200)
        finally:
            setup.JOB.maintenance = False

    def test_inspect_rejects_non_packages(self):
        r, data = self.req("POST", "/api/setup/inspect", json.dumps({"path": str(server.ROOT / "README.md")}),
                           {"Content-Type": "application/json"})
        self.assertEqual(r.status, 400)
        r, data = self.req("POST", "/api/setup/import", json.dumps({"path": str(server.ROOT / "no-such-file.zip")}),
                           {"Content-Type": "application/json"})
        self.assertEqual(r.status, 400)


if __name__ == "__main__":
    unittest.main()
