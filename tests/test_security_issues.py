"""Offline tests for scripts/security_issues.py.

The script decides whether the security scan files a new issue, so the tests
cover the deduplication, the guard rails and the issue body. Nothing here talks
to GitHub: the module's request() is replaced by a recorder.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "security_issues.py"
spec = importlib.util.spec_from_file_location("security_issues", SCRIPT)
si = importlib.util.module_from_spec(spec)
sys.modules["security_issues"] = si
spec.loader.exec_module(si)

REPO = "sourav-bwn/home-cctv"


def finding(**overrides):
    base = {
        "check_id": "python.lang.security.audit.exec-detected",
        "path": "bot.py",
        "start": {"line": 42},
        "extra": {
            "message": "Found dynamic execution of code",
            "severity": "ERROR",
        },
    }
    base.update(overrides)
    return base


class Calls:
    """Records the module's GitHub calls and answers them in order."""

    def __init__(self, pages=None):
        self.pages = pages or []
        self.made = []

    def __call__(self, method, path, payload=None):
        self.made.append((method, path, payload))
        if method == "GET":
            return self.pages.pop(0) if self.pages else []
        return {"html_url": "https://github.com/sourav-bwn/home-cctv/issues/99"}

    @property
    def posts(self):
        return [c for c in self.made if c[0] == "POST"]


class MarkerTests(unittest.TestCase):
    def test_same_finding_gives_the_same_marker(self):
        self.assertEqual(si.marker_for(finding()), si.marker_for(finding()))

    def test_a_different_line_gives_a_different_marker(self):
        moved = finding(start={"line": 43})
        self.assertNotEqual(si.marker_for(finding()), si.marker_for(moved))

    def test_marker_falls_back_to_the_line_without_a_fingerprint(self):
        anonymous = finding(extra={"message": "x", "fingerprint": "requires login"})
        self.assertIn(si.MARKER, si.marker_for(anonymous))
        self.assertNotIn("requires login", si.marker_for(anonymous))

    def test_marker_has_the_comment_shape_the_scan_looks_for(self):
        marker = si.marker_for(finding())
        self.assertTrue(marker.startswith(si.MARKER))
        self.assertTrue(marker.endswith(" -->"))


class ExistingMarkerTests(unittest.TestCase):
    def test_collects_markers_and_ignores_pull_requests(self):
        marker = si.marker_for(finding())
        pages = [[
            {"body": f"{marker}\n\nsome issue body"},
            {"body": "no marker here"},
            {"body": marker, "pull_request": {"url": "https://example.invalid"}},
        ]]
        calls = Calls(pages)
        with mock.patch.object(si, "request", calls):
            known = si.existing_markers(REPO)
        self.assertEqual(known, {marker})
        self.assertEqual(len(calls.made), 1, "a short page must stop the paging")

    def test_stops_paging_on_a_short_page(self):
        calls = Calls([[]])
        with mock.patch.object(si, "request", calls):
            self.assertEqual(si.existing_markers(REPO), set())
        self.assertEqual(calls.made[0][1], f"/repos/{REPO}/issues?state=all&per_page=100&page=1")


class MainTests(unittest.TestCase):
    def run_main(self, findings, *, pages=None, repo=REPO, argv=None):
        calls = Calls(pages)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "findings.json"
            payload = findings if isinstance(findings, dict) else {"results": findings}
            path.write_text(json.dumps(payload), encoding="utf-8")
            env = {
                "GH_TOKEN": "token",
                "GITHUB_REPOSITORY": repo,
                "GITHUB_SHA": "abc123",
                "GITHUB_RUN_ID": "77",
            }
            argv = argv or ["security_issues.py", str(path)]
            with mock.patch.object(si, "request", calls), \
                    mock.patch.dict(os.environ, env), \
                    mock.patch.object(sys, "argv", argv):
                si.main()
        return calls

    def test_new_finding_becomes_one_issue(self):
        calls = self.run_main([finding()])
        self.assertEqual(len(calls.posts), 1)
        payload = calls.posts[0][2]
        self.assertIn("exec-detected", payload["title"])
        self.assertIn("bot.py", payload["title"])
        self.assertIn(si.marker_for(finding()), payload["body"])
        self.assertIn("blob/abc123/bot.py#L42", payload["body"])
        self.assertIn("runs/77", payload["body"])

    def test_known_finding_is_not_posted_again(self):
        known = [{"body": si.marker_for(finding())}]
        calls = self.run_main([finding()], pages=[known])
        self.assertEqual(calls.posts, [])

    def test_second_identical_finding_in_one_run_is_skipped(self):
        calls = self.run_main([finding(), finding()])
        self.assertEqual(len(calls.posts), 1)

    def test_refuses_a_repository_outside_the_owner(self):
        with self.assertRaises(ValueError):
            self.run_main([finding()], repo="someone-else/home-cctv")

    def test_scan_errors_stop_before_any_issue(self):
        calls = Calls()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "findings.json"
            path.write_text(json.dumps({"errors": [{"message": "boom"}], "results": []}), encoding="utf-8")
            env = {"GH_TOKEN": "t", "GITHUB_REPOSITORY": REPO, "GITHUB_SHA": "s", "GITHUB_RUN_ID": "1"}
            with mock.patch.object(si, "request", calls), \
                    mock.patch.dict(os.environ, env), \
                    mock.patch.object(sys, "argv", ["security_issues.py", str(path)]):
                with self.assertRaises(RuntimeError):
                    si.main()
        self.assertEqual(calls.made, [])

    def test_no_findings_means_no_api_calls(self):
        calls = self.run_main([])
        self.assertEqual(calls.made, [])

    def test_usage_error_without_a_path(self):
        with mock.patch.object(sys, "argv", ["security_issues.py"]):
            with self.assertRaises(SystemExit):
                si.main()

    def test_long_title_is_collapsed_and_truncated(self):
        noisy = finding(check_id="rule " + "x" * 400)
        calls = self.run_main([noisy])
        title = calls.posts[0][2]["title"]
        self.assertLessEqual(len(title), 240)
        self.assertNotIn("  ", title)


if __name__ == "__main__":
    unittest.main()
