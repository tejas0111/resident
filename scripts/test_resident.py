#!/usr/bin/env python3
"""Tests for resident.py. Stdlib only: python3 scripts/test_resident.py"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


resident = _load("resident", "resident.py")
run_eval = _load("run_eval", "run_eval.py")
score_run = _load("score_run", "score_run.py")
set_repo_url = _load("set_repo_url", "set_repo_url.py")
seam_test = _load("seam_test", "seam_test.py")
null_witness = _load("null_witness", "null_witness.py")
bench = _load("bench", "bench.py")
bench_charts = _load("bench_charts", "bench_charts.py")
resident_mcp = _load("resident_mcp", "resident_mcp.py")
split_report = _load("split_report", "split_report.py")
dose = _load("dose", "dose.py")


class RepoUrlTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(set_repo_url.normalize("https://github.com/you/resident.git/"), "github.com/you/resident")
        self.assertEqual(set_repo_url.normalize("github.com/you/resident"), "github.com/you/resident")

    def test_set_url_updates_every_renderer(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "demo").mkdir()
            for rel in set_repo_url.TARGETS:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text('X = 1\nREPO_URL = "github.com/you/resident"\nY = 2\n', encoding="utf-8")
            changed = set_repo_url.set_url(root, "https://github.com/me/winning-entry")
            self.assertEqual(changed, list(set_repo_url.TARGETS))
            text = (root / "demo/brand_film.py").read_text(encoding="utf-8")
            self.assertIn('REPO_URL = "github.com/me/winning-entry"', text)
            self.assertIn("X = 1", text)

    def test_rejects_non_url(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                set_repo_url.set_url(Path(td), "not a url")

    def test_fails_when_placeholder_missing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "demo").mkdir()
            for rel in set_repo_url.TARGETS:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("no constant here\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                set_repo_url.set_url(root, "github.com/me/winning-entry")


class ZoneTests(unittest.TestCase):
    def test_boundaries(self):
        window = 4_000_000
        cases = [
            (0, "Green"),
            (int(window * 0.399), "Green"),
            (int(window * 0.40), "Amber"),
            (int(window * 0.649), "Amber"),
            (int(window * 0.65), "Red"),
            (int(window * 0.85), "Red"),
            (int(window * 0.851), "Black"),
            (window, "Black"),
        ]
        for tokens, expected in cases:
            with self.subTest(tokens=tokens):
                self.assertEqual(resident.zone_for(tokens, window).name, expected)

    def test_estimate(self):
        self.assertEqual(resident.estimate_tokens(""), 1)
        self.assertEqual(resident.estimate_tokens("a" * 400), 100)


class CollectTests(unittest.TestCase):
    def setUp(self):
        # Keep tests independent of whether the temp dir sits inside a git repo.
        self._orig_git_paths = resident._git_paths
        resident._git_paths = lambda root: None

    def tearDown(self):
        resident._git_paths = self._orig_git_paths

    def test_filters_binary_and_excludes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "pkg").mkdir()
            (root / "pkg" / "a.py").write_text("print('hi')\n")
            (root / "README.md").write_text("# hi\n")
            (root / "blob.bin").write_bytes(b"\x00\x01\x02")
            (root / "skip.log").write_text("noise\n")

            files, skipped = resident.collect_files(root, ["*.log"])

            self.assertEqual([f.path for f in files], ["README.md", "pkg/a.py"])
            self.assertEqual(dict(skipped)["blob.bin"], "binary")

    def test_symlink_outside_root_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            outside = Path(td) / "outside.txt"
            outside.write_text("SECRET_OUTSIDE=1\n")
            (root / "notes.txt").symlink_to(outside)
            (root / "app.py").write_text("print(1)\n")

            files, skipped = resident.collect_files(root)

            self.assertEqual([f.path for f in files], ["app.py"])
            self.assertEqual(dict(skipped)["notes.txt"], "symlink outside root")

    def test_load_order_puts_manifests_first_and_tests_last(self):
        files = [
            resident.FileInfo("src/z.py", 10, 1, 3, ".py"),
            resident.FileInfo("tests/test_z.py", 10, 1, 3, ".py"),
            resident.FileInfo("README.md", 10, 1, 3, ".md"),
            resident.FileInfo("src/main.py", 10, 1, 3, ".py"),
        ]
        order = [f.path for f in resident.suggest_load_order(files)]
        self.assertEqual(order[0], "README.md")
        self.assertEqual(order[1], "src/main.py")
        self.assertEqual(order[-1], "tests/test_z.py")


class ManifestTests(unittest.TestCase):
    def test_render_contains_window_verdict(self):
        files = [resident.FileInfo("a.py", 400, 10, 100, ".py")]
        out = resident.render_manifest(Path("/repo"), files, [], 4_000_000)
        self.assertIn("# Resident manifest", out)
        self.assertIn("4.00M tokens", out)
        self.assertIn("Green", out)
        self.assertIn("Suggested load order", out)


class PackTests(unittest.TestCase):
    def test_pack_contains_whole_set_task_and_safe_fence(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "app.py").write_text("def main():\n    return 1\n")
            (root / "lib").mkdir()
            (root / "lib" / "util.py").write_text("X = ```y```\n")
            files, _ = resident.collect_files(root)

            prompt, included, secrets = resident.build_pack(root, files, "Find the bug.", 4_000_000)

            self.assertIn("Find the bug.", prompt)
            self.assertIn("### `app.py`", prompt)
            self.assertIn("### `lib/util.py`", prompt)
            self.assertIn("````python", prompt)  # fence grew past the inner backticks
            self.assertEqual(len(included), 2)
            self.assertEqual(secrets, [])
            self.assertIn("## Output contract", prompt)

    def test_pack_excludes_secrets_by_default(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "app.py").write_text("print(1)\n")
            (root / ".env").write_text("SECRET=1\n")
            (root / ".env.example").write_text("SECRET=\n")
            (root / "server.pem").write_text("-----BEGIN-----\n")
            files, _ = resident.collect_files(root)

            prompt, included, secrets = resident.build_pack(root, files, "q", 4_000_000)
            self.assertNotIn("### `.env`", prompt)
            self.assertNotIn("server.pem", prompt)
            self.assertIn("### `.env.example`", prompt)
            self.assertEqual({f.path for f in secrets}, {".env", "server.pem"})

            prompt_all, _, _ = resident.build_pack(root, files, "q", 4_000_000, include_secrets=True)
            self.assertIn("### `.env`", prompt_all)

    def test_pack_excludes_secrets_in_subdirectories(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "app.py").write_text("print(1)\n")
            (root / "env").mkdir()
            (root / "env" / "production.env").write_text("API_KEY=prod\n")
            (root / "config").mkdir()
            (root / "config" / "secrets.json").write_text('{"key": "x"}\n')
            files, _ = resident.collect_files(root)

            prompt, _, secrets = resident.build_pack(root, files, "q", 4_000_000)

            self.assertNotIn("production.env", prompt)
            self.assertNotIn("secrets.json", prompt)
            self.assertEqual({f.path for f in secrets}, {"env/production.env", "config/secrets.json"})


    def test_pack_focus_section(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("x = 1\n")
            files, _ = resident.collect_files(root)

            plain, _, _ = resident.build_pack(root, files, "q", 4_000_000)
            focused, _, _ = resident.build_pack(root, files, "q", 4_000_000, focus="src/auth")

            self.assertNotIn("## Focus for this pass", plain)
            self.assertIn("## Focus for this pass", focused)
            self.assertIn("src/auth", focused)
            self.assertLess(focused.index("src/auth"), focused.index("## Output contract"))


class CheckpointTests(unittest.TestCase):
    GOOD = """# Checkpoint 1
- Mission: finish the refactor
- Occupancy: 1.8M / 4M (45%) - Amber
- Resident set: 120 files
- Decisions: keep the old API
- Invariants: INV-1 tokens validated at the edge
- Evidence: src/auth.py:42
- Open: one failing test
- Next: run pytest tests/auth
"""

    def test_good_checkpoint_passes(self):
        missing, present, occupancy = resident.check_checkpoint(self.GOOD)
        self.assertEqual(missing, [])
        self.assertIn("NEXT", present)
        self.assertEqual(occupancy, (1_800_000, 4_000_000))

    def test_missing_field_fails(self):
        text = self.GOOD.replace("- Next: run pytest tests/auth\n", "")
        missing, _, _ = resident.check_checkpoint(text)
        self.assertEqual(missing, ["NEXT"])

    def test_occupancy_variants(self):
        self.assertEqual(resident.parse_occupancy("Occupancy: 1,800,000 / 4,000,000"), (1_800_000, 4_000_000))
        self.assertEqual(resident.parse_occupancy("occupancy 2m of 4m"), (2_000_000, 4_000_000))
        self.assertIsNone(resident.parse_occupancy("nothing here"))


class VerifyTests(unittest.TestCase):
    def test_extract_dedupes(self):
        cites = resident.extract_citations("`a.py:1` a.py:1 `b.md`")
        self.assertEqual(cites, [("a.py", 1, None), ("b.md", None, None)])

    def test_citation_statuses(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "src").mkdir()
            (root / "src" / "a.py").write_text("x = 1\ny = 2\n")
            text = "See `src/a.py:2`, `src/a.py:99`, `nope.py:1`, `../escape.py:1`."
            rows = resident.check_citations(root, text)
            self.assertEqual(
                [r["status"] for r in rows],
                ["ok", "line out of range (file has 2)", "missing", "outside root"],
            )

    def test_atoms_must_appear_in_the_cited_file(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("sock_read = 1\n")
            text = "At `a.py:1`: `sock_read` and `missing_atom`.\n"
            rows = resident.check_atoms(root, text)
            self.assertEqual([r["status"] for r in rows], ["supported", "not-in-cited-file"])

    def test_admissibility_checks_the_request_not_the_repo(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("x = 1\n")
            (root / "b.py").write_text("y = 2\n")
            prompt = "# Request\n\n### `a.py`\n\n```python\nx = 1\n```\n"
            rows = resident.check_admissibility(prompt, "See `a.py:1` and `b.py:1`.\n")
            self.assertEqual([r["resident"] for r in rows], [True, False])

    def test_load_bearing_requires_a_unique_quote(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("UNIQUE_MARKER_XYZ = 1\n")
            (root / "b.py").write_text("SHARED_MARKER_LONG_NAME = 2\n")
            (root / "c.py").write_text("SHARED_MARKER_LONG_NAME = 2\n")
            text = ("At `a.py:1`: `UNIQUE_MARKER_XYZ`.\n"
                    "At `a.py:1`: `SHARED_MARKER_LONG_NAME`.\n")
            rows = resident.check_load_bearing(root, text)
            self.assertEqual([r["status"] for r in rows], ["unique", "ambiguous"])
            self.assertEqual(rows[1]["holders"], ["b.py", "c.py"])

    def test_zero_and_inverted_ranges_are_bad(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("x\ny\nz\n")
            rows = resident.check_citations(root, "`a.py:0` `a.py:3-1`")
            self.assertEqual(
                [r["status"] for r in rows],
                ["line out of range (file has 3)", "line out of range (file has 3)"],
            )

    def test_quote_near_citation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "src").mkdir()
            lines = [f"line {i}" for i in range(1, 40)]
            lines[29] = "MARKER_AT_THIRTY = 1"
            (root / "src" / "a.py").write_text("\n".join(lines) + "\n")
            text = "At `src/a.py:30`: `MARKER_AT_THIRTY = 1`.\nAt `src/a.py:1`: `MARKER_AT_THIRTY = 1`.\n"

            rows = resident.check_quotes(root, text)

            self.assertEqual([r["status"] for r in rows], ["ok", "quote-not-near"])

    def test_quote_skipped_when_citation_ambiguous(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("x\ny\n")
            text = "`a.py:1` and `a.py:2` both say `SOMETHING_LONG_ENOUGH`"
            self.assertEqual(resident.check_quotes(root, text), [])

    def test_quote_in_following_code_block(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("def f():\n    return 'a long marker value'\n")
            text = "Path: `a.py:2`\n\n```python\n    return 'a long marker value'\n```\n"

            rows = resident.check_quotes(root, text)

            self.assertEqual([r["status"] for r in rows], ["ok"])
            self.assertEqual(rows[0]["kind"], "block")

    def test_verify_reports_bad_quote_but_exits_zero_unless_strict(self):
        import contextlib
        import io
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("x = 1\n" * 40)
            answer = Path(td) / "answer.md"
            answer.write_text("At `a.py:1`: `THIS_QUOTE_IS_NOT_ANYWHERE_IN_A_PY`.\n")

            def verify(strict: bool) -> tuple[int, str]:
                args = SimpleNamespace(file=str(answer), root=str(root), quotes=True,
                                       strict_quotes=strict, json=False, sarif=False,
                                       load_bearing=False, strict_load_bearing=False,
                                       prompt=None, strict_prompt=False, github=False,
                                       atoms=False, strict_atoms=False)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = resident.cmd_verify(args)
                return code, out.getvalue()

            code, out = verify(strict=False)
            self.assertEqual(code, 0)  # heuristic quote miss is advisory by default
            self.assertIn("[QUOTE]", out)
            self.assertEqual(verify(strict=True)[0], 1)  # --strict-quotes makes it fail


class SplitReportTests(unittest.TestCase):
    def test_page_has_every_fact_and_arm(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("x = 1\n")
            (root / "b.py").write_text("y = 2\n")
            key = Path(td) / "key.md"
            key.write_text("- FACT: the value is stored | a.py\n- FACT: the counter is incremented | b.py\n")
            arm1 = Path(td) / "arm1.md"
            arm1.write_text("In `a.py:1` the value is stored.\n")
            arm2 = Path(td) / "arm2.md"
            arm2.write_text("nothing here\n")

            page, summary = split_report.build_page(str(key), root, [("one", str(arm1)), ("two", str(arm2))])

            self.assertEqual(summary["facts"], 2)
            self.assertEqual(summary["arms"]["one"], 1)
            self.assertEqual(summary["arms"]["two"], 0)
            self.assertIn("a.py", page)
            self.assertIn("one", page)


class McpTests(unittest.TestCase):
    def test_protocol_and_tools(self):
        init = resident_mcp.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize"})
        self.assertEqual(init["result"]["serverInfo"]["name"], "resident")
        self.assertIsNone(resident_mcp.handle({"method": "notifications/initialized"}))
        listed = resident_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual([t["name"] for t in listed["result"]["tools"]],
                         ["manifest", "pack", "verify", "check", "bench_list", "bench_receipt", "report",
                          "dose", "seam", "key_verify"])

    def test_bench_tools(self):
        listed = resident_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": "bench_list", "arguments": {}}})
        rows = json.loads(listed["result"]["content"][0]["text"])
        self.assertTrue(any(r["id"] == "aiohttp-pool" for r in rows))
        got = resident_mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                   "params": {"name": "bench_receipt", "arguments": {"scenario": "aiohttp-pool", "arm": "whole"}}})
        receipt = json.loads(got["result"]["content"][0]["text"])
        self.assertEqual(receipt["scenario"], "aiohttp-pool")
        self.assertIn("usage", receipt)
        bad = resident_mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                   "params": {"name": "bench_receipt", "arguments": {"scenario": "../../etc", "arm": "whole"}}})
        self.assertTrue(bad["result"]["isError"])

    def test_manifest_tool_call(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "a.py").write_text("x = 1\n")
            resp = resident_mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                        "params": {"name": "manifest", "arguments": {"root": td}}})
            self.assertFalse(resp["result"]["isError"])
            self.assertIn("# Resident manifest", resp["result"]["content"][0]["text"])
            bad = resident_mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                       "params": {"name": "nope", "arguments": {}}})
            self.assertTrue(bad["result"]["isError"])


class NullWitnessTests(unittest.TestCase):
    def test_patterns_expand_dotted_names(self):
        self.assertEqual(null_witness.claim_patterns("no other caller of Impl.verify"), ["Impl", "verify"])

    def test_planted_counterexample_is_found(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("x = 1\n")
            self.assertEqual(null_witness.witness(root, "no place accepts raw_handle")["verdict"], "NOT_FOUND")
            (root / "b.py").write_text("raw_handle = 1\n")
            rep = null_witness.witness(root, "no place accepts raw_handle")
            self.assertEqual(rep["verdict"], "FOUND")
            self.assertEqual(rep["hits"][0]["path"], "b.py")
            self.assertIn("artifact_manifest_sha256", rep)


class SeamCliTests(unittest.TestCase):
    def test_cli_wrapper_runs(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("x = 1\n")
            ans = Path(td) / "a.md"
            ans.write_text("See `a.py:1`.\n")
            args = SimpleNamespace(answer=str(ans), root=str(root), parts="2", unit="paragraph", json=False)
            self.assertEqual(resident.cmd_seam(args), 0)


class PathSafetyTests(unittest.TestCase):
    def test_unusual_names_do_not_break_the_prompt(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "back`tick.py").write_text("x = 1\n")
            (root / "x|y.py").write_text("y = 2\n")
            files, _ = resident.collect_files(root)

            prompt, _, _ = resident.build_pack(root, files, "q", 4_000_000)

            self.assertIn("### `back'tick.py`", prompt)
            self.assertIn("`x/y.py`", prompt)
            self.assertNotIn("back`tick", prompt)


class DoseTests(unittest.TestCase):
    def test_parse_budget(self):
        self.assertEqual(dose.parse_budget("100k", 1_234_567), 100_000)
        self.assertEqual(dose.parse_budget("1m", 1_234_567), 1_000_000)
        self.assertEqual(dose.parse_budget("whole", 1_234_567), 1_234_567)

    def test_knee_rule(self):
        self.assertEqual(dose.knee([(100, 0), (200, 3), (400, 13), (700, 15)], whole=15), 700)
        self.assertIsNone(dose.knee([(100, 0), (200, 3)], whole=15))

    def test_dry_run_needs_no_key(self):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("x = 1\n" * 50)
            out = Path(td) / "out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(dose.main([str(root), "--dry-run", "--budgets", "1k,whole", "--out", str(out)]), 0)
            summary = json.loads((out / "dose.json").read_text())
            self.assertEqual(len(summary["rows"]), 2)
            self.assertIn("coverage", summary["rows"][0])
            self.assertTrue((out / "dose.html").is_file())


class DoseSealTests(unittest.TestCase):
    def _key_and_seal(self, td: str) -> tuple[Path, Path]:
        from types import SimpleNamespace
        import contextlib
        import io

        key = Path(td) / "key.md"
        key.write_text("- FACT: the marker is set | a.py\n", encoding="utf-8")
        seal = Path(td) / "key.seal.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(resident.cmd_key(SimpleNamespace(
                action="seal", key=str(key), seal=None, out=str(seal))), 0)
        return key, seal

    def test_dose_refuses_a_key_that_changed_after_sealing(self):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("MARKER = 1\n")
            key, seal = self._key_and_seal(td)
            key.write_text(key.read_text() + "- FACT: an extra claim | a.py\n", encoding="utf-8")
            out = Path(td) / "out"
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = dose.main([str(root), "--task", "q", "--key", str(key), "--seal", str(seal),
                                  "--budgets", "whole", "--out", str(out)])
            self.assertEqual(code, 2)
            self.assertIn("refusing to score", err.getvalue())
            self.assertFalse((out / "dose.json").exists())

    def test_dose_runs_with_the_matching_seal(self):
        from unittest import mock
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("MARKER_VALUE_LONG = 42  # set here\n")
            key, seal = self._key_and_seal(td)
            out = Path(td) / "out"

            def fake_call(prompt_path: Path, out_dir: Path) -> int:
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "answer.md").write_text("At `a.py:1`: `MARKER_VALUE_LONG = 42`.\n")
                return 0

            with mock.patch.object(dose, "call_arm", fake_call), contextlib.redirect_stdout(io.StringIO()):
                code = dose.main([str(root), "--task", "find the marker", "--key", str(key),
                                  "--seal", str(seal), "--budgets", "whole", "--out", str(out)])
            self.assertEqual(code, 0)
            row = json.loads((out / "dose.json").read_text())["rows"][0]
            self.assertEqual((row["strict"], row["lexical"]), ("1/1", "1/1"))

    def test_seal_without_key_is_refused(self):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("x = 1\n")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = dose.main([str(root), "--seal", str(root / "s.json"), "--out", str(root / "o")])
            self.assertEqual(code, 2)
            self.assertIn("--seal needs --key", err.getvalue())


class ReportTests(unittest.TestCase):
    def test_report_budgets_and_citations(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("x = 1\n" * 200)
            ans = Path(td) / "ans.md"
            ans.write_text("See `a.py:1` and `nope.py:3`.\n")
            rep = resident.build_report(root, task="find x", answer=str(ans))
            self.assertEqual(rep["files"], 1)
            self.assertIn("1000000", rep["windows"])
            self.assertIn("budget_200000", rep)
            self.assertEqual(rep["citations"], {"total": 2, "bad": 1})
            text = resident.render_report(rep)
            self.assertIn("What this did not check", text)
            self.assertIn("not a score", text)
            page = resident.render_report_html(rep)
            self.assertIn("<!doctype html>", page)
            self.assertIn("What this did not check", page)


class ForkAndDriftTests(unittest.TestCase):
    def test_fork_shares_one_prefix(self):
        import contextlib
        import io
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            pack = Path(td) / "PACK.md"
            pack.write_text("# Request\n\nbody line\n\n## Output contract\n\ncite path:line\n")
            out = Path(td) / "forks"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(resident.cmd_fork(SimpleNamespace(pack=str(pack), roles=3, out=str(out))), 0)
            receipt = json.loads((out / "FORK.json").read_text())
            prefix = pack.read_text().split("## Output contract")[0]
            self.assertEqual(receipt["prefix_sha256"], __import__("hashlib").sha256(prefix.encode()).hexdigest())
            forks = [p for p in out.glob("fork-*.md")]
            self.assertEqual(len(forks), 3)
            for f in forks:
                self.assertTrue(f.read_text().startswith(prefix))

    def test_drift_reports_each_change(self):
        import contextlib
        import io
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("a = 1\n")
            (root / "b.py").write_text("b = 2\n")
            receipt = Path(td) / "r.json"
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                resident.cmd_pack(SimpleNamespace(root=str(root), task="q", out=None, window=4_000_000,
                    max_file_tokens=0, max_total_tokens=0, include_secrets=False, focus="",
                    cache_order=True, receipt=str(receipt), exclude=[], force=False))
                self.assertEqual(resident.cmd_drift(SimpleNamespace(receipt=str(receipt), root=str(root))), 0)
                (root / "a.py").write_text("a = 2\n")
                (root / "b.py").unlink()
                (root / "c.py").write_text("c = 3\n")
                self.assertEqual(resident.cmd_drift(SimpleNamespace(receipt=str(receipt), root=str(root))), 1)


class ForkTests(unittest.TestCase):
    def test_plan_partitions_and_merge_flags(self):
        import contextlib
        import io
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "CHECKPOINT.md"
            cp.write_text("# C\n- Invariants:\n  - INV-1: every 429 has Retry-After\n  - INV-2: tenant from claim\n  - INV-3: order auth then quota\n")
            out = Path(td) / "forks"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(resident.cmd_fork_plan(SimpleNamespace(checkpoint=str(cp), forks=2, out=str(out))), 0)
            self.assertIn("INV-1", (out / "verifier-01.md").read_text())
            self.assertIn("INV-3", (out / "verifier-01.md").read_text())
            self.assertIn("INV-2", (out / "verifier-02.md").read_text())

            (out / "VERDICT-01.md").write_text("INV-1: PASS -- a.py:1 checked\nINV-2: FAIL -- b.py:2 broken\n")
            (out / "VERDICT-02.md").write_text("INV-3: PASS -- c.py:3 checked\nINV-2: PASS -- b.py:2 fine\n")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(resident.cmd_fork_merge(SimpleNamespace(dir=str(out))), 1)
            matrix = (out / "VERDICTS.md").read_text()
            self.assertIn("CONFLICT", matrix)
            self.assertIn("MISSING", matrix)


class KeySealTests(unittest.TestCase):
    def test_seal_and_verify(self):
        from types import SimpleNamespace
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            key = Path(td) / "key.md"
            seal = Path(td) / "key.seal.json"
            key.write_text("- FACT: a claim | a.py\n- FACT: another | b.py\n")
            args = SimpleNamespace(action="seal", key=str(key), seal=None, out=str(seal))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(resident.cmd_key(args), 0)
            data = json.loads(seal.read_text())
            self.assertEqual(data["key_facts"], 2)
            args = SimpleNamespace(action="verify", key=str(key), seal=str(seal), out=None)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(resident.cmd_key(args), 0)
            key.write_text("- FACT: tampered | a.py\n")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(resident.cmd_key(args), 1)

    def test_gen_writes_inert_slots_then_seal_verify_round_trips(self):
        from types import SimpleNamespace
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            task = Path(td) / "T1.md"
            task.write_text("# T1\n\nFind the marker.\n", encoding="utf-8")
            key = Path(td) / "key.md"
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = resident.cmd_key(SimpleNamespace(
                    action="gen", key=None, seal=None, out=str(key), task=str(task), facts=3))
            self.assertEqual(code, 0)
            self.assertIn("3 fact slots", out.getvalue())
            text = key.read_text(encoding="utf-8")
            self.assertIn("Find the marker.", text)
            self.assertEqual(sum(1 for ln in text.splitlines() if ln.startswith("<!-- ")), 3)
            self.assertEqual(score_run.parse_key(text), [])  # placeholders cannot be scored

            key.write_text(text.replace("<!-- 1 --> - FACT: <claim> | <path>",
                                        "- FACT: the marker is set | a.py"), encoding="utf-8")
            seal = Path(td) / "key.seal.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(resident.cmd_key(SimpleNamespace(
                    action="seal", key=str(key), seal=None, out=str(seal))), 0)
            self.assertEqual(json.loads(seal.read_text())["key_facts"], 1)
            verify = SimpleNamespace(action="verify", key=str(key), seal=str(seal), out=None)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(resident.cmd_key(verify), 0)
            key.write_text(key.read_text().replace("the marker is set", "the marker is cleared"))
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(resident.cmd_key(verify), 1)

    def test_gen_needs_a_task(self):
        from types import SimpleNamespace
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "key.md"
            with contextlib.redirect_stderr(io.StringIO()):
                code = resident.cmd_key(SimpleNamespace(
                    action="gen", key=None, seal=None, out=str(out), task=None, facts=3))
            self.assertEqual(code, 2)
            self.assertFalse(out.exists())

    def test_cli_accepts_the_new_key_and_dose_flags(self):
        args = resident.build_parser().parse_args(
            ["key", "gen", "--task", "T1.md", "--facts", "3", "--out", "key.md"])
        self.assertEqual((args.action, args.facts, args.out), ("gen", 3, "key.md"))
        args = resident.build_parser().parse_args(
            ["dose", ".", "--key", "key.md", "--seal", "key.seal.json"])
        self.assertEqual(args.seal, "key.seal.json")


class PrefixTests(unittest.TestCase):
    def test_cache_order_puts_the_mission_last(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "app.py").write_text("x = 1\n")
            files, _ = resident.collect_files(root)
            prompt, _, _ = resident.build_pack(root, files, "Find it.", 4_000_000, cache_order=True)
            self.assertLess(prompt.index("### `app.py`"), prompt.index("## Mission"))
            self.assertLess(prompt.index("## Mission"), prompt.index("## Output contract"))

    def test_receipt_prefix_is_shared_across_missions(self):
        import contextlib
        import io
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "app.py").write_text("x = 1\n")
            (root / "b.py").write_text("y = 2\n")
            receipts = []
            for i, task in enumerate(("first mission", "second mission")):
                out = Path(td) / f"r{i}.json"
                args = SimpleNamespace(root=str(root), task=task, out=None, window=4_000_000,
                                       max_file_tokens=0, max_total_tokens=0, include_secrets=False,
                                       focus="", cache_order=True, receipt=str(out), exclude=[], force=False)
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(resident.cmd_pack(args), 0)
                receipts.append(json.loads(out.read_text()))
            self.assertEqual(receipts[0]["prefix_sha256"], receipts[1]["prefix_sha256"])
            self.assertNotEqual(receipts[0]["mission_sha256"], receipts[1]["mission_sha256"])
            self.assertEqual(receipts[0]["prefix_tokens"], receipts[1]["prefix_tokens"])

    def test_prefix_compare(self):
        import contextlib
        import io
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            root.mkdir()
            (root / "a.py").write_text("x = 1\n")
            (root / "b.py").write_text("y = 2\n")
            made = []
            for i in range(2):
                out = Path(td) / f"{i}.json"
                args = SimpleNamespace(root=str(root), task="same task", out=None, window=4_000_000,
                                       max_file_tokens=0, max_total_tokens=0, include_secrets=False,
                                       focus="", cache_order=True, receipt=str(out), exclude=[], force=False)
                with contextlib.redirect_stdout(io.StringIO()):
                    resident.cmd_pack(args)
                made.append(str(out))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(resident.cmd_prefix(SimpleNamespace(receipt=made[0], compare=made[1])), 0)
            (root / "b.py").write_text("y = 3\n")
            args = SimpleNamespace(root=str(root), task="same task", out=None, window=4_000_000,
                                   max_file_tokens=0, max_total_tokens=0, include_secrets=False,
                                   focus="", cache_order=True, receipt=made[1], exclude=[], force=False)
            with contextlib.redirect_stdout(io.StringIO()):
                resident.cmd_pack(args)
                self.assertEqual(resident.cmd_prefix(SimpleNamespace(receipt=made[0], compare=made[1])), 1)


class InitTests(unittest.TestCase):
    def test_installs_skill_and_commands(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            args = SimpleNamespace(target=td, harness="opencode", force=False)
            self.assertEqual(resident.cmd_init(args), 0)
            self.assertTrue((Path(td) / ".opencode/skills/resident/SKILL.md").is_file())
            self.assertTrue((Path(td) / ".opencode/commands/resident-map.md").is_file())
            self.assertEqual(resident.cmd_init(args), 2)  # refuses to overwrite
            args.force = True
            self.assertEqual(resident.cmd_init(args), 0)


class SarifTests(unittest.TestCase):
    def test_bad_rows_become_sarif_results(self):
        rows = [
            {"path": "a.py", "start": 99, "end": None, "status": "line out of range"},
            {"path": "b.py", "start": None, "end": None, "status": "missing"},
        ]
        sarif = resident.to_sarif(rows)
        self.assertEqual(sarif["version"], "2.1.0")
        results = sarif["runs"][0]["results"]
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["locations"][0]["physicalLocation"]["region"]["startLine"], 99)
        self.assertEqual(results[1]["locations"][0]["physicalLocation"]["region"]["startLine"], 1)


class CallDryRunTests(unittest.TestCase):
    def test_dry_run_needs_no_key(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            prompt = Path(td) / "p.md"
            prompt.write_text("hello " * 4000, encoding="utf-8")
            args = SimpleNamespace(prompt=str(prompt), model=None, base_url=None, max_tokens=0, timeout=10, dry_run=True)
            self.assertEqual(resident.cmd_call(args), 0)


class SeamTests(unittest.TestCase):
    def test_classify_and_straddle(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in ("a.py", "b.py", "c.py", "d.py"):
                (root / name).write_text("x = 1\n")
            answer = "\n\n".join(
                [
                    "The value is set in `a.py:1`.",
                    "The caller in `a.py:1` reads what `b.py:1` writes.",
                    "There is no other caller of `c.py:1`.",
                ]
            )
            claims = [c for c in (seam_test.classify(u, root) for u in seam_test.units(answer)) if c]
            self.assertEqual([c["kind"] for c in claims], ["single", "cross", "exhaustive"])

            parts = [{"a.py", "c.py"}, {"b.py", "d.py"}]
            row = seam_test.evaluate(claims, parts)

            self.assertEqual(row["straddled_cross"], 1)
            self.assertEqual(row["exhaustive_unprovable"], 1)
            self.assertEqual(row["visible"], 2)

    def test_missing_citations_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("x = 1\n")
            self.assertIsNone(seam_test.classify("See `nope.py:1` and `a.md`.", root))
            self.assertEqual(seam_test.classify("See `a.py:1`.", root)["kind"], "single")


class RunCommandTests(unittest.TestCase):
    def test_captures_exit_and_tail(self):
        with tempfile.TemporaryDirectory() as td:
            ok = resident.run_command(Path(td), "echo ok", 200)
            self.assertEqual(ok["exit"], 0)
            self.assertIn("ok", ok["tail"])
            bad = resident.run_command(Path(td), 'python3 -c "import sys; sys.exit(3)"', 200)
            self.assertEqual(bad["exit"], 3)

    def test_tail_zero_keeps_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            result = resident.run_command(Path(td), "seq 10", 0)
            self.assertEqual(result["exit"], 0)
            self.assertEqual(result["tail"], "")

    def test_ledger_written(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "ledger"
            code = resident.cmd_run(SimpleNamespace(root=td, cmd="echo hello", tail=100, out=str(out)))
            self.assertEqual(code, 0)
            data = json.loads((out / "result.json").read_text())
            self.assertEqual(data["exit"], 0)
            self.assertIn("hello", data["tail"])
            self.assertTrue((out / "cmd.txt").exists())


class MapSplitTests(unittest.TestCase):
    def test_map_skeleton(self):
        files = [
            resident.FileInfo("README.md", 100, 10, 50, ".md"),
            resident.FileInfo("src/main.py", 200, 20, 100, ".py"),
            resident.FileInfo("src/auth.py", 900, 90, 400, ".py"),
            resident.FileInfo("tests/test_x.py", 100, 10, 40, ".py"),
        ]
        out = resident.build_map(files, Path("/repo"), 4_000_000)
        self.assertIn("# Repo map", out)
        self.assertIn("| src |", out)
        self.assertIn("INV-1", out)
        self.assertIn("src/auth.py", out)   # risk hotspot
        self.assertIn("src/main.py", out)   # entry point

    def test_split_balanced_and_complete(self):
        files = [resident.FileInfo(f"f{i}.py", 100, 1, 100, ".py") for i in range(5)]
        bins, loads = resident.split_files(files, 2)
        self.assertEqual(sorted(f.path for b in bins for f in b), [f.path for f in files])
        self.assertEqual(sum(loads), 500)
        self.assertLessEqual(max(loads) - min(loads), 100)


class ScoreRunTests(unittest.TestCase):
    def test_key_parse_and_full_recall(self):
        key = (
            "- FACT: fromExternal calls Impl.verify | codegen/templates.ts\n"
            "- FACT: the ACL grants transient access | codegen/templates.ts\n"
        )
        answer = "In codegen/templates.ts, fromExternal calls Impl.verify, then the ACL grants transient access."
        facts = score_run.parse_key(key)
        self.assertEqual(len(facts), 2)
        rows = score_run.score(facts, answer)
        self.assertEqual([r["status"] for r in rows], ["COVERED", "COVERED"])

    def test_key_fact_with_pipe_uses_last_separator(self):
        facts = score_run.parse_key("- FACT: the default is `total: float | None = 5 * 60` | aiohttp/client_reqrep.py\n")
        self.assertEqual(facts[0][1], "aiohttp/client_reqrep.py")

    def test_missing_key_exits_2(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(score_run.main(["--key", str(Path(td) / "nope.md"), "--answer", "x"]), 2)

    def test_missing_path(self):
        rows = score_run.score([("verify the ciphertext proof", "src/executor.sol")], "we verify the ciphertext proof")
        self.assertEqual(rows[0]["status"], "PATH-MISSING")

    def test_weak_when_path_present_but_claim_absent(self):
        rows = score_run.score([("the middleware strips retry after", "src/gateway.py")], "src/gateway.py handles routing")
        self.assertEqual(rows[0]["status"], "WEAK")

    def test_strict_requires_grounded_quote(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("line1\nMARKER_VALUE = 42\nline3\n")
            facts = [("the marker value is defined", "a.py")]
            grounded = "At `a.py:2` the code sets `MARKER_VALUE = 42`.\n"
            ungrounded = "At `a.py:2` there is a marker value somewhere.\n"

            rows_ok = score_run.score_strict(facts, grounded, root)
            rows_bad = score_run.score_strict(facts, ungrounded, root)

            self.assertEqual(rows_ok[0]["status"], "COVERED")
            self.assertEqual(rows_bad[0]["status"], "UNGROUNDED")


class McNemarTests(unittest.TestCase):
    def test_parse_key_accepts_bare_fact_lines(self):
        text = "- FACT: bulleted claim | a.py\nFACT: bare claim | b.py\n* FACT: starred claim | c.py\n"
        facts = score_run.parse_key(text)
        self.assertEqual(facts, [("bulleted claim", "a.py"), ("bare claim", "b.py"), ("starred claim", "c.py")])

    def test_exact_p_values(self):
        self.assertEqual(score_run.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(score_run.mcnemar_exact(2, 0), 0.5)
        self.assertAlmostEqual(score_run.mcnemar_exact(5, 0), 0.0625)
        self.assertAlmostEqual(score_run.mcnemar_exact(0, 5), 0.0625)
        self.assertAlmostEqual(score_run.mcnemar_exact(3, 3), 1.0)

    def test_compare_counts(self):
        a = [{"claim": "x", "status": "COVERED"}, {"claim": "y", "status": "COVERED"}, {"claim": "z", "status": "WEAK"}]
        b = [{"claim": "x", "status": "COVERED"}, {"claim": "y", "status": "WEAK"}, {"claim": "z", "status": "COVERED"}]
        r = score_run.compare(a, b)
        self.assertEqual((r["n"], r["both"], r["neither"], r["a_only"], r["b_only"]), (3, 1, 0, 1, 1))
        self.assertEqual((r["covered_a"], r["covered_b"]), (2, 2))
        self.assertAlmostEqual(r["p_exact"], 1.0)


class RunEvalTests(unittest.TestCase):
    def test_rank_prefers_matching_chunk(self):
        chunks = [
            {"path": "src/auth.py", "start": 1, "end": 10, "text": "def validate_token(t): return t", "tokens": 10},
            {"path": "src/ui.py", "start": 1, "end": 10, "text": "button color red", "tokens": 10},
        ]
        picked = run_eval.rank_chunks(chunks, "where is the token validated", k=1)
        self.assertEqual(picked[0]["path"], "src/auth.py")

    def test_missing_task_file_exits_2(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "a.py").write_text("x = 1\n")
            self.assertEqual(run_eval.main(["--repo", td, "--task", str(Path(td) / "nope.md")]), 2)

    def test_rag_respects_budget(self):
        chunks = [{"tokens": 300}, {"tokens": 200}, {"tokens": 50}]
        self.assertEqual([c["tokens"] for c in run_eval.cap_budget(chunks, 400)], [300, 50])
        self.assertEqual(len(run_eval.cap_budget(chunks, 0)), 3)

    def test_rag_prompt_contains_only_selected_chunks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "auth.py").write_text("def validate_token(t):\n    return t\n")
            (root / "ui.py").write_text("button = 'red'\n")
            files, _ = resident.collect_files(root)

            prompt, picked, tokens = run_eval.build_rag(root, files, "token validation", 1)

            self.assertIn("auth.py", prompt)
            self.assertNotIn("### `ui.py", prompt)
            self.assertGreater(tokens, 0)
            self.assertEqual(len(picked), 1)

    def test_coverage_math(self):
        self.assertAlmostEqual(run_eval.coverage(25, 100), 0.25)
        self.assertEqual(run_eval.coverage(0, 0), 0.0)

    def test_iterative_retrieval_beats_one_shot_on_unique_chunks(self):
        chunks = [
            {"path": f"f{i}.py", "start": 1, "end": 10, "text": f"def target_{i}(): token handler {i}", "tokens": 100}
            for i in range(6)
        ]
        one = run_eval.rank_chunks(chunks, "token handler", k=2)
        many = run_eval.iterative_retrieve(chunks, "token handler", k=2, budget=0)
        self.assertEqual(len(one), 2)
        self.assertEqual(len(many), 6)
        self.assertEqual(len({(c["path"], c["start"]) for c in many}), 6)

    def test_iterative_retrieval_respects_budget(self):
        chunks = [
            {"path": f"f{i}.py", "start": 1, "end": 10, "text": f"token handler {i}", "tokens": 100}
            for i in range(10)
        ]
        picked = run_eval.iterative_retrieve(chunks, "token handler", k=3, budget=350)
        self.assertLessEqual(sum(c["tokens"] for c in picked), 350)

    def test_pack_total_budget(self):
        files = [resident.FileInfo(f"f{i}.py", 100, 10, 100, ".py") for i in range(10)]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for f in files:
                (root / f.path).write_text("x" * 400)
            collected, _ = resident.collect_files(root)
            prompt, included, _ = resident.build_pack(root, collected, "q", 4_000_000, max_total_tokens=350)
            self.assertLessEqual(sum(f.tokens for f in included), 350)
            self.assertLess(len(included), len(collected))
            self.assertIn("--max-total-tokens", prompt)

    def test_pack_line_numbers_are_opt_in(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("first\nsecond\nthird\n")
            collected, _ = resident.collect_files(root)
            plain, _, _ = resident.build_pack(root, collected, "q", 4_000_000)
            numbered, _, _ = resident.build_pack(root, collected, "q", 4_000_000, line_numbers=True)
            self.assertIn("first\nsecond\nthird", plain)
            self.assertIn("1|first\n2|second\n3|third", numbered)
            self.assertNotIn("1|first", plain)


class BenchTests(unittest.TestCase):
    def test_arm_budget(self):
        self.assertEqual(bench.arm_budget("whole"), 0)
        self.assertEqual(bench.arm_budget("200k"), 200_000)
        self.assertEqual(bench.arm_budget("1m"), 1_000_000)
        with self.assertRaises(SystemExit):
            bench.arm_budget("two hundred")

    def test_arm_order_puts_whole_first_then_budgets(self):
        arms = ["top-k", "1m", "whole", "200k", "100k", "rag-iter-200k"]
        self.assertEqual(
            sorted(arms, key=bench_charts.arm_rank),
            ["whole", "100k", "200k", "1m", "rag-iter-200k", "top-k"],
        )

    def test_recall_color_is_a_valid_hex(self):
        for v in (0.0, 0.37, 0.5, 1.0):
            self.assertRegex(bench_charts.recall_color(v), r"^#[0-9a-f]{6}$")

    def test_pack_paths_needs_a_fence(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "pack.md"
            p.write_text(
                "# Request\n\n### `a.py`\n\n```python\nx = 1\n```\n\n"
                "### an in-file heading\n\nnot a file block\n\n"
                "### `b.md`\n\n````markdown\ny\n````\n"
            )
            self.assertEqual(bench.pack_paths(p), ["a.py", "b.md"])

    def test_ceiling_counts_only_present_files(self):
        with tempfile.TemporaryDirectory() as td:
            pack = Path(td) / "pack.md"
            pack.write_text("### `a.py`\n\n```python\nx\n```\n")
            key = Path(td) / "key.md"
            key.write_text("- FACT: one | a.py\n- FACT: two | b.py\n")
            c = bench.ceiling(pack, key)
            self.assertEqual((c["visible"], c["total"], c["ratio"]), (1, 2, 0.5))


class McpReadOnlyToolsTests(unittest.TestCase):
    """dose plans without a key, seam counts claims, key_verify compares hashes."""

    def _call(self, name: str, arguments: dict) -> dict:
        resp = resident_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                    "params": {"name": name, "arguments": arguments}})
        return resp["result"]

    def test_dose_returns_a_table_without_a_key(self):
        result = self._call("dose", {"root": str(HERE.parent / "calibration/fixture-01"),
                                     "task": "find the planted defects",
                                     "budgets": "100k,200k,whole"})
        self.assertFalse(result["isError"])
        summary = json.loads(result["content"][0]["text"])
        self.assertEqual(len(summary["rows"]), 3)
        self.assertEqual([r["budget"] for r in summary["rows"]],
                         sorted(r["budget"] for r in summary["rows"]))
        for row in summary["rows"]:
            self.assertIn("coverage", row)
            self.assertIn("files", row)
            self.assertIn("est_input_tokens", row)
            self.assertNotIn("prompt", row)
        self.assertIsNone(summary["knee"])

    def test_seam_returns_counts(self):
        result = self._call("seam", {
            "answer": str(HERE.parent / "calibration/runs/fixture-02-resident/answer.md"),
            "root": str(HERE.parent / "calibration/fixture-02"),
        })
        self.assertFalse(result["isError"])
        payload = json.loads(result["content"][0]["text"])
        self.assertGreater(payload["claims"], 0)
        self.assertEqual(set(payload["classes"]), {"single", "cross", "exhaustive"})
        self.assertEqual(sum(payload["classes"].values()), payload["claims"])
        row = next(r for r in payload["results"] if r["parts"] == 4 and r["strategy"] == "balanced")
        self.assertEqual(row["claims"], payload["claims"])
        for field in ("visible", "straddled_cross", "exhaustive_unprovable"):
            self.assertIn(field, row)

    def test_key_verify_matches_the_seal_then_flags_a_tampered_copy(self):
        key = HERE.parent / "bench/keys/fhevm-acl.md"
        seal = HERE.parent / "bench/SEAL.json"

        result = self._call("key_verify", {"key": str(key), "seal": str(seal)})
        self.assertFalse(result["isError"])
        good = json.loads(result["content"][0]["text"])
        self.assertTrue(good["ok"])
        self.assertEqual(good["key_sha256"], good["sealed_sha256"])
        self.assertEqual(len(good["key_sha256"]), 12)

        with tempfile.TemporaryDirectory() as td:
            tampered = Path(td) / "fhevm-acl.md"
            tampered.write_bytes(key.read_bytes() + b"\n- FACT: tampered | nowhere\n")
            result = self._call("key_verify", {"key": str(tampered), "seal": str(seal)})
            self.assertTrue(result["isError"])
            bad = json.loads(result["content"][0]["text"])
            self.assertFalse(bad["ok"])
            self.assertNotEqual(bad["key_sha256"], bad["sealed_sha256"])
            self.assertEqual(bad["sealed_sha256"], good["sealed_sha256"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
