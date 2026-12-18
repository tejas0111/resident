#!/usr/bin/env python3
"""Tests for web/server.py. Stdlib only:

    python3 web/test_server.py
"""

from __future__ import annotations

import http.client
import json
import sys
import threading
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import server  # noqa: E402

HOST = "127.0.0.1"


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.make_server(HOST, 0)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    # -- helpers ----------------------------------------------------------

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(HOST, self.port, timeout=30)
        try:
            if isinstance(body, dict):
                body = json.dumps(body).encode("utf-8")
                headers = {"Content-Type": "application/json", **(headers or {})}
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, dict(resp.getheaders()), data
        finally:
            conn.close()

    def get_json(self, path, expected=200):
        status, headers, data = self.request("GET", path)
        self.assertEqual(status, expected, data[:300])
        self.assertEqual(headers.get("Content-Type"), "application/json")
        return json.loads(data)

    def post_json(self, path, payload, expected=200):
        status, headers, data = self.request("POST", path, body=payload)
        self.assertEqual(status, expected, data[:300])
        self.assertEqual(headers.get("Content-Type"), "application/json")
        return json.loads(data)

    # -- tests ------------------------------------------------------------

    def test_healthz(self):
        self.assertEqual(self.get_json("/healthz"), {"ok": True})

    def test_summary_shape(self):
        payload = self.get_json("/api/summary")
        self.assertIsInstance(payload["counts"], dict)
        runs = payload["runs"]
        self.assertTrue(runs, "bench/runs should produce at least one run")
        self.assertEqual(payload["counts"]["runs"], len(runs))
        for run in runs:
            self.assertIn("scenario", run)
            self.assertIn("arm", run)
            self.assertTrue(run["scenario"] and run["arm"])

    def test_run_record_and_404(self):
        first = self.get_json("/api/summary")["runs"][0]
        payload = self.get_json(f"/api/run/{first['scenario']}/{first['arm']}")
        self.assertEqual(payload["scenario"], first["scenario"])
        self.assertEqual(payload["arm"], first["arm"])
        self.assertIsInstance(payload["answer_text"], str)
        self.assertLessEqual(len(payload["answer_text"]), server.ANSWER_CAP)

        missing = self.get_json("/api/run/no-such-scenario/no-such-arm", expected=404)
        self.assertIn("error", missing)

    def test_claims(self):
        claims = self.get_json("/api/claims")
        self.assertTrue(claims)
        for row in claims:
            self.assertEqual(set(row), {"claim", "artifact", "status"})
            self.assertTrue(row["claim"])

    def test_demo_repos(self):
        repos = self.get_json("/api/demo/repos")
        self.assertTrue(repos)
        ids = {r["id"] for r in repos}
        self.assertLessEqual(ids, set(server.DEMO_REPOS))
        for repo in repos:
            self.assertIn("files", repo)
            self.assertIn("tokens", repo)
            self.assertIn("why", repo)

    def test_demo_manifest(self):
        payload = self.post_json("/api/demo/manifest", {"repo": "calibration/fixture-01", "budget": 200000})
        self.assertIn("Resident manifest", payload["text"])

    def test_path_traversal_repo_is_rejected(self):
        for repo in ("../../etc", "calibration/fixture-01/../fixture-02", "/etc/passwd", "calibration"):
            with self.subTest(repo=repo):
                payload = self.post_json("/api/demo/manifest", {"repo": repo}, expected=400)
                self.assertIn("error", payload)

    def test_oversized_body_is_rejected(self):
        pad = "x" * (server.MAX_BODY_BYTES + 1024)
        status, headers, data = self.request(
            "POST",
            "/api/demo/manifest",
            body={"repo": "calibration/fixture-01", "pad": pad},
        )
        self.assertEqual(status, 413, data[:300])
        self.assertIn("error", json.loads(data))
        # The server must still be alive afterwards.
        self.assertEqual(self.get_json("/healthz"), {"ok": True})

    def test_demo_verify_returns_citation_counts(self):
        answer = "The handler lives in `taskq/api.py:1`.\n"
        payload = self.post_json("/api/demo/verify", {"repo": "calibration/fixture-01", "answer": answer})
        self.assertEqual(set(payload["citations"]), {"checked", "ok", "bad"})
        self.assertEqual(set(payload["quotes"]), {"checked", "ok", "bad"})
        self.assertGreaterEqual(payload["citations"]["checked"], 1)
        self.assertEqual(payload["citations"]["ok"] + payload["citations"]["bad"], payload["citations"]["checked"])
        self.assertIsInstance(payload["text"], str)
        self.assertIn("Calibration key:", payload["text"])

    def test_demo_verify_rejects_bad_payload(self):
        self.post_json("/api/demo/verify", {"repo": "calibration/fixture-01"}, expected=400)
        self.post_json("/api/demo/verify", {"repo": "nope", "answer": "hi"}, expected=400)
        self.post_json(
            "/api/demo/verify",
            {"repo": "calibration/fixture-01", "answer": "x" * (server.ANSWER_CAP + 1)},
            expected=400,
        )

    def test_demo_planted_shape(self):
        payload = self.get_json("/api/demo/planted")
        self.assertEqual(set(payload), {"repo", "answer", "expect"})
        self.assertEqual(payload["repo"], "calibration/fixture-01")
        self.assertIn(payload["repo"], server.DEMO_REPOS)
        self.assertIsInstance(payload["answer"], str)
        self.assertTrue(payload["answer"].strip())
        self.assertLessEqual(len(payload["answer"]), server.ANSWER_CAP)
        self.assertEqual(payload["expect"], {"citations_bad": 2, "quotes_bad": 1})

    def test_demo_planted_is_caught_by_verify(self):
        planted = self.get_json("/api/demo/planted")
        payload = self.post_json(
            "/api/demo/verify", {"repo": planted["repo"], "answer": planted["answer"]}
        )
        self.assertEqual(payload["citations"]["bad"], 2)
        self.assertGreaterEqual(payload["quotes"]["bad"], 1)

    def test_unknown_api_is_json_404(self):
        payload = self.get_json("/api/does-not-exist", expected=404)
        self.assertIn("error", payload)

    def test_static_surfaces(self):
        status, headers, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))

        status, headers, data = self.request("GET", "/charts/bench-window.svg")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/svg+xml")
        self.assertTrue(data.startswith(b"<svg"))

        status, headers, data = self.request("GET", "/hero.svg")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/svg+xml")

        self.assertEqual(self.request("GET", "/static/../../README.md")[0], 404)

    def test_demo_dose(self):
        payload = self.post_json(
            "/api/demo/dose",
            {"repo": "calibration/fixture-01", "task": "explain the API", "budgets": ["100k", "200000"]},
        )
        self.assertIn("| Budget | Files |", payload["text"])
        self.assertIn("coverage", payload["text"].lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
