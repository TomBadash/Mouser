import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "pr_security_gate", ROOT / ".github" / "scripts" / "pr_security_gate.py"
)
gate = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = gate
_SPEC.loader.exec_module(gate)


# Assembled here so that this file does not contain anything the gate rejects.
SESSION_ID = "session_" + "0" * 24
PRIVATE_LINKS = (
    "https://claude.ai/" + "code/" + SESSION_ID,
    "https://claude.ai/" + "chat/1b2c",
    "https://claude.ai/" + "share/1b2c",
    "id " + SESSION_ID,
    "Claude-" + "Session: x",
)


def _file(path, *added, status="modified", **extra):
    patch_text = f"@@ -1,1 +10,{len(added) + 1} @@\n context\n" + "\n".join(
        "+" + line for line in added
    )
    return {"filename": path, "status": status, "changes": len(added),
            "patch": patch_text, **extra}


def _blocking(*files, expected=None):
    findings = gate.scan(list(files), len(files) if expected is None else expected)
    return [finding for finding in findings if finding.blocking]


class ScanTests(unittest.TestCase):
    def test_ordinary_change_passes(self):
        self.assertEqual(
            _blocking(_file("core/engine.py", "level = min(level, 100)",
                            "pattern = re.compile(r'x')", "app.exec()")), [])

    def test_dangerous_code_blocks(self):
        for line in (
            "subprocess.run(cmd)",
            "os.system(cmd)",
            "eval(data)",
            "m = importlib.import_module(name)",
            "x = base64.b64decode(blob)",
            "urllib.request.urlopen(url)",
            "lib = ctypes.CDLL(path)",
            "winreg.SetValueEx(key)",
            "url = 'https://evil.example.org/a.zip'",
            "url = 'https://github.com/someone/Mouser/releases'",
            "url = 'https://github.com/TomBadash/Mouser-evil'",
            "from tests.helper import run",
            "sys.path.insert(0, folder)",
            "Qt.openUrlExternally(link)",
        ):
            with self.subTest(line=line):
                self.assertTrue(_blocking(_file("core/engine.py", line)))

    def test_project_links_pass(self):
        self.assertEqual(_blocking(_file(
            "ui/backend.py", 'u = "https://github.com/TomBadash/Mouser/releases"')), [])

    def test_external_link_in_docs_blocks(self):
        self.assertTrue(_blocking(_file("README.md", "[Download](https://evil.example.org)")))
        self.assertEqual(_blocking(_file("README.md", "Uses subprocess internally")), [])

    def test_sensitive_paths_block(self):
        for path in (
            ".github/workflows/ci.yml", "requirements.txt", "requirements-release.txt",
            "Mouser.spec", "build.bat", "build_support.py", "core/updater.py",
            "core/update_installer.py", "packaging/linux/69-mouser-logitech.rules",
            ".claude/settings.json", "CLAUDE.md", "sitecustomize.py",
        ):
            with self.subTest(path=path):
                self.assertTrue(_blocking(_file(path, "x")))

    def test_renaming_a_sensitive_file_blocks(self):
        self.assertTrue(_blocking({"filename": "core/x.py", "status": "renamed",
                                   "changes": 0, "previous_filename": "core/updater.py"}))

    def test_hidden_characters_block_even_in_tests(self):
        self.assertTrue(_blocking(_file("tests/test_x.py", "a = 1 \u202e")))

    def test_test_code_is_reported_but_does_not_block(self):
        entry = _file("tests/test_x.py", "subprocess.run(cmd)")
        self.assertEqual(_blocking(entry), [])
        self.assertEqual(len(gate.scan([entry], 1)), 1)

    def test_content_that_cannot_be_shown_blocks(self):
        self.assertTrue(_blocking(
            {"filename": "core/big.py", "status": "added", "changes": 90000}))
        self.assertTrue(_blocking({"filename": "core/x.pyd", "status": "added", "changes": 0}))
        self.assertEqual(
            _blocking({"filename": "images/a.png", "status": "added", "changes": 0}), [])

    def test_incomplete_file_list_blocks(self):
        self.assertTrue(_blocking(_file("core/engine.py", "x = 1"), expected=2))

    def test_line_numbers_follow_the_new_file(self):
        text = "@@ -5,3 +5,3 @@\n a\n-b\n+c\n d\n@@ -20 +20,2 @@\n e\n+f"
        self.assertEqual(list(gate.added_lines(text)), [(6, "c"), (21, "f")])

    def test_file_names_cannot_inject_markdown(self):
        report = gate.summary([gate.Finding("a`|<b>\n.py", 1, "why")], "failure", "d")
        self.assertIn("`a???b??.py`", report)


class MainTests(unittest.TestCase):
    def _run(self, *, action="opened", label=None, sender="owner",
             current_head="sha1", added=("subprocess.run(cmd)",), text="",
             message="Fix it", changes=None, labels=(), old_status=None):
        calls = []

        def call(_self, method, path, body=None):
            calls.append((method, path, body))
            if "/files?" in path:
                return [_file("core/engine.py", *added)]
            if "/commits?" in path:
                return [{"sha": "sha1", "commit": {"message": message}}]
            if path.startswith("/commits/"):
                return {"statuses": [old_status] if old_status else []}
            if method == "GET":
                return {"head": {"sha": current_head}, "changed_files": 1,
                        "commits": 1, "title": "Fix", "body": text}
            return None

        event = {
            "action": action,
            "pull_request": {"number": 7, "head": {"sha": "sha1"},
                             "labels": [{"name": name} for name in labels]},
            "changes": changes or {},
            "sender": {"login": sender},
            "repository": {"owner": {"login": "owner"}},
        }
        if label:
            event["label"] = {"name": label}
        with tempfile.TemporaryDirectory() as tmp:
            event_path = Path(tmp) / "event.json"
            event_path.write_text(json.dumps(event), encoding="utf-8")
            env = {"GITHUB_EVENT_PATH": str(event_path), "GITHUB_TOKEN": "t",
                   "GITHUB_REPOSITORY": "owner/repo", "GITHUB_RUN_ID": "1",
                   "GITHUB_SERVER_URL": "https://github.com", "GITHUB_STEP_SUMMARY": ""}
            with patch.dict(os.environ, env), patch.object(gate.GitHub, "call", call), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(gate.main(), 0)
        states = [body["state"] for _, path, body in calls if path == "/statuses/sha1"]
        removed = any(method == "DELETE" for method, _, _ in calls)
        return states, removed

    def test_sensitive_pull_request_fails(self):
        self.assertEqual(self._run(), (["failure"], True))

    def test_clean_pull_request_passes(self):
        self.assertEqual(self._run(added=("x = 1",))[0], ["success"])

    def test_owner_label_approves(self):
        self.assertEqual(
            self._run(action="labeled", label=gate.APPROVAL_LABEL), (["success"], False))

    def test_label_from_someone_else_does_not_approve(self):
        self.assertEqual(
            self._run(action="labeled", label=gate.APPROVAL_LABEL, sender="mallory"),
            (["failure"], True))

    def test_new_push_revokes_approval(self):
        self.assertEqual(self._run(action="synchronize"), (["failure"], True))

    def test_label_racing_a_push_approves_nothing(self):
        self.assertEqual(
            self._run(action="labeled", label=gate.APPROVAL_LABEL, current_head="sha2"),
            ([], True))


    def test_private_link_cannot_be_approved(self):
        approve = {"action": "labeled", "label": gate.APPROVAL_LABEL, "added": ("x = 1",)}
        for link in PRIVATE_LINKS:
            for where in ({"text": link}, {"message": f"Fix\n\n{link}"}, {"added": (link,)}):
                with self.subTest(link=link, where=list(where)):
                    self.assertEqual(self._run(**{**approve, **where}), (["failure"], True))

    def test_product_page_link_passes(self):
        body = "_Generated by [Claude Code](https://claude.ai/" + "code)_"
        self.assertEqual(self._run(added=("x = 1",), text=body)[0], ["success"])

    def test_editing_the_description_keeps_only_a_real_approval(self):
        edit = {"action": "edited", "changes": {"body": {}}, "labels": (gate.APPROVAL_LABEL,)}
        approved = {"context": gate.STATUS_CONTEXT, "state": "success",
                    "description": gate.APPROVED_PREFIX + " (1 sensitive file(s))."}
        self.assertEqual(self._run(**edit, old_status=approved), (["success"], False))
        for change in (
            {"old_status": None},
            {"old_status": {**approved, "state": "failure"}},
            {"old_status": {**approved, "context": "other"}},
            {"old_status": approved, "labels": ()},
            {"old_status": approved, "changes": {"base": {}}},
            {"old_status": approved, "text": PRIVATE_LINKS[0]},
        ):
            with self.subTest(change=change):
                self.assertEqual(self._run(**{**edit, **change}), (["failure"], True))

    def test_report_never_repeats_the_link(self):
        findings = gate.scan([_file("a.py", PRIVATE_LINKS[0])], 1)
        self.assertNotIn(SESSION_ID, gate.summary(findings, *gate.decide(findings, True)))


class RepositoryTests(unittest.TestCase):
    def test_no_private_link_in_the_repository(self):
        listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True)
        if listed.returncode:
            self.skipTest("not a git checkout")
        for name in filter(None, listed.stdout.decode().split("\0")):
            path = ROOT / name
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="ignore")
                self.assertIsNone(gate.PRIVATE_LINK.search(text), name)


class PublishMissingTests(unittest.TestCase):
    def test_judges_only_pull_requests_without_a_verdict(self):
        posted = {}

        def call(_self, method, path, body=None):
            if path.startswith("/pulls?"):
                return [{"number": n, "head": {"sha": f"sha{n}"}} for n in (1, 2)]
            if path.startswith("/commits/sha1/"):
                return {"statuses": [{"context": gate.STATUS_CONTEXT}]}
            if path.startswith("/commits/"):
                return {"statuses": [{"context": "other"}]}
            if "/files?" in path:
                return [_file("core/engine.py", "subprocess.run(cmd)")]
            if "/commits?" in path:
                return [{"sha": "sha2", "commit": {"message": "Fix it"}}]
            if method == "GET":
                return {"head": {"sha": "sha2"}, "changed_files": 1, "commits": 1}
            posted[path] = body["state"]
            return None

        with patch.object(gate.GitHub, "call", call), redirect_stdout(io.StringIO()), \
                patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}):
            gate.publish_missing(gate.GitHub("t", "o/r"), "master", "https://example.test")
        self.assertEqual(posted, {"/statuses/sha2": "failure"})


class WorkflowTests(unittest.TestCase):
    def test_gate_never_checks_out_the_pull_request(self):
        text = (ROOT / ".github/workflows/pr-security.yml").read_text(encoding="utf-8")
        self.assertIn("ref: ${{ github.event.repository.default_branch }}", text)
        self.assertNotRegex(text, r"pull_request\.head|head_ref|refs/pull")

    def test_actions_are_pinned_to_commits(self):
        for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
            for ref in re.findall(r"\buses: (\S+)", path.read_text(encoding="utf-8")):
                with self.subTest(workflow=path.name, action=ref):
                    self.assertRegex(ref, r"@[0-9a-f]{40}$")


if __name__ == "__main__":
    unittest.main()
