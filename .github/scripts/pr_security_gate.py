#!/usr/bin/env python3
"""Block pull requests with security-sensitive changes until the owner approves.

Runs from the base branch (pull_request_target), so a pull request cannot
change the rules that judge it. It reads the diff through the GitHub API and
never checks out, imports or executes anything from the pull request.

The result is a ``security-gate`` commit status on the exact head commit. The
owner approves that commit by adding the ``security-approved`` label. Every new
push removes the label, so code cannot be swapped in after the approval.

Links to private Claude conversations are blocked too, in the title,
description, branch name, commit messages and diff. The label does not override
that: the link has to go, and the owner then approves again if needed.

This is a tripwire for the reviewer, not a proof of safety: code can be written
to avoid these patterns, so a green gate does not replace reading the diff.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

STATUS_CONTEXT = "security-gate"
APPROVAL_LABEL = "security-approved"
MAX_API_FILES = 3000
MAX_API_COMMITS = 250
APPROVED_PREFIX = "Owner approved this commit"
PRIVATE_LINK_REASON = "link to a private Claude conversation"

SENSITIVE_PATHS = (
    (r"\.github/", "GitHub workflows, rules or review ownership"),
    (r"(.*/)?requirements[^/]*\.txt$|(.*/)?(pyproject\.toml|setup\.(py|cfg)|uv\.lock)$",
     "dependencies"),
    (r".*\.(spec|bat|cmd|ps1|sh|iss|rules|service|plist|entitlements|desktop(\.in)?)$",
     "build, installer or system integration script"),
    (r"build[^/]*$|build_resources/|packaging/|scripts/|tools/", "build or packaging"),
    (r"core/(update_installer|updater)\.py$", "auto-update"),
    (r"core/(startup|linux_permissions)\.py$", "startup or permissions"),
    (r"(.*/)?(\.claude|\.cursor|\.vscode|\.devcontainer|\.idea)/|"
     r"(.*/)?(CLAUDE|AGENTS)\.md$|(.*/)?\.mcp\.json$",
     "instructions or settings for developer tools"),
    (r"(.*/)?(\.git(attributes|modules|ignore)|sitecustomize\.py|conftest\.py|.*\.pth)$",
     "file that can run or hide code"),
)

CODE_PATTERNS = (
    (r"\bsubprocess\b|\bPopen\b|\bos\.(system|popen|exec\w*|spawn\w*|posix_spawn\w*|startfile)\b|"
     r"\bpty\.spawn\b|create_subprocess|\bQProcess\b|ShellExecute|CreateProcess|WinExec|"
     r"NSTask|osascript|NSAppleScript|shell\s*=\s*True",
     "runs another program"),
    (r"(?<![\w.])(eval|exec|compile|__import__)\s*\(|\bimportlib\b|\brunpy\b|"
     r"\bbuiltins\b|__builtins__|\bmarshal\b|\bpickle\b|\bdill\b|\bshelve\b|"
     r"\bFunctionType\b|\bCodeType\b|Qt\.createQmlObject|\byaml\.(unsafe_)?load\b",
     "runs or loads dynamic code"),
    (r"\bsys\.(path|meta_path|path_hooks|modules)\b|\bQPluginLoader\b|\bQLibrary\b|"
     r"\baddImportPath\b|\baddLibraryPath\b",
     "changes where code is loaded from"),
    (r"\bwebbrowser\b|\bopenUrl(Externally)?\b|\bQDesktopServices\b",
     "opens a link or file outside the app"),
    (r"\bbase64\b|\bb64decode\b|\bunhexlify\b|\bfromhex\b|\bcodecs\.decode\b|"
     r"\bzlib\b|\blzma\b|\bbz2\b|(\\x[0-9a-fA-F]{2}){12}|[A-Za-z0-9+/]{160}",
     "encoded or hidden data"),
    (r"\burllib\.request\b|\burlopen\b|\brequests\.\w|\bhttpx\b|\baiohttp\b|\bhttp\.client\b|"
     r"\bimport\s+(socket|requests|ftplib|smtplib|ssl)\b|\bfrom\s+(socket|requests|ssl)\b|"
     r"\bsocket\.\w|\bQNetwork\w*|\bQTcp\w*|\bQUdp\w*|\bQLocalServer\b|\bQWebSocket\w*|"
     r"XMLHttpRequest|\bfetch\s*\(|CERT_NONE|_create_unverified_context",
     "network or inter-process communication"),
    (r"\bctypes\b|\bcffi\b|\bWinDLL\b|\bCDLL\b|\bLoadLibrary\w*|WriteProcessMemory|"
     r"VirtualAlloc\w*|CreateRemoteThread|\bobjc\.loadBundle\b",
     "native code"),
    (r"\bwinreg\b|LaunchAgents|LaunchDaemons|\bschtasks\b|\bcrontab\b|\bsystemctl\b|"
     r"\bpkexec\b|\bsudo\b|\bchmod\b|\bsetuid\b|\brunas\b|autostart",
     "persistence or privileges"),
    (r"WH_KEYBOARD|SetWindowsHookEx|kCGEventKeyDown|kCGEventFlagsChanged|\bpynput\b|"
     r"\bGetAsyncKeyState\b|\bQClipboard\b|\.clipboard\(\)|\bImageGrab\b",
     "can observe keys, clipboard or screen"),
    (r"\.ssh\b|id_rsa|\bkeychain\b|\bkeyring\b|Login Data|\.aws\b|\.netrc|"
     r"GITHUB_TOKEN|\bsecrets\.",
     "credentials"),
    (r"(?:from|import)\s+tests\b", "application code importing tests"),
)

# Hosts that may appear in added lines without a review.
KNOWN_HOSTS = {"www.w3.org", "example.com", "example.test", "example.invalid"}
KNOWN_URL = re.compile(r"https://github\.com/TomBadash/Mouser(?=[/#?\"'\s)>.,]|$)", re.I)
URL = re.compile(r"\b(?:https?|ftp|wss?)://([^\s/\"'<>)\]]+)", re.I)
HIDDEN_CHARS = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")

# The bare product page (claude.ai/code) names no conversation and is allowed.
PRIVATE_LINK = re.compile(
    r"\bclaude\.ai/(?:code|chat|share|projects?|cowork)/+\w"
    r"|\b(?:session|cse|chan|cmsg)_[0-9][0-9A-Za-z]{19,}"
    r"|\bClaude[-]Session\s*:",
    re.I,
)

TEXT_DOCS = re.compile(r".*\.(md|txt)$", re.I)
IMAGES = re.compile(r".*\.(png|jpe?g|webp|gif|ico|icns)$", re.I)


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    reason: str
    blocking: bool = True
    approvable: bool = True


def added_lines(patch: str):
    """Yield (line number in the new file, text) for each added line."""
    number = 0
    for raw in patch.split("\n"):
        header = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", raw)
        if header:
            number = int(header.group(1))
        elif raw.startswith("+"):
            yield number, raw[1:]
            number += 1
        elif not raw.startswith(("-", "\\")):
            number += 1


def private_link(where: str, line: int = 0) -> Finding:
    # Never include the matched text: this report is public.
    return Finding(where, line, PRIVATE_LINK_REASON, approvable=False)


def scan_text(pull: dict, commits: list[dict]) -> list[Finding]:
    """Look for private links in everything around the diff."""
    findings = [
        private_link(f"({where})")
        for where, text in (
            ("title", pull.get("title")),
            ("description", pull.get("body")),
            ("branch name", pull["head"].get("ref")),
        )
        if PRIVATE_LINK.search(text or "")
    ]
    findings += [
        private_link(f"(commit {commit['sha'][:7]})")
        for commit in commits
        if PRIVATE_LINK.search(commit["commit"]["message"])
    ]
    if len(commits) != pull["commits"] or len(commits) >= MAX_API_COMMITS:
        findings.append(Finding("(pull request)", 0, "too many commits to list completely"))
    return findings


def scan_file(entry: dict) -> list[Finding]:
    path = entry["filename"]
    findings = []
    if PRIVATE_LINK.search(path):
        findings.append(private_link("(file name)"))
    for name in {path, entry.get("previous_filename") or path}:
        for pattern, reason in SENSITIVE_PATHS:
            if re.match(pattern, name, re.I):
                findings.append(Finding(path, 0, f"sensitive file: {reason}"))
                break

    patch = entry.get("patch")
    if patch is None:
        # GitHub omits the patch for binaries and very large diffs. Pure
        # renames and deletions have nothing to show.
        if entry.get("status") != "removed" and (
            entry.get("changes") or entry.get("status") != "renamed"
        ) and not IMAGES.match(path):
            findings.append(Finding(path, 0, "content is binary or too large to show"))
        return findings

    in_tests = path.startswith("tests/")
    is_doc = bool(TEXT_DOCS.match(path))
    for number, text in added_lines(patch):
        if PRIVATE_LINK.search(text):
            findings.append(private_link(path, number))
        if HIDDEN_CHARS.search(text):
            findings.append(Finding(path, number, "invisible or direction-changing characters"))
        for pattern, reason in () if is_doc else CODE_PATTERNS:
            if in_tests and reason == "application code importing tests":
                continue
            if re.search(pattern, text):
                findings.append(Finding(path, number, reason, blocking=not in_tests))
        for match in URL.finditer(KNOWN_URL.sub("", text)):
            if match.group(1).lower() not in KNOWN_HOSTS:
                findings.append(Finding(path, number, "link to an external address",
                                        blocking=not in_tests))
    return findings


def scan(files: list[dict], expected_count: int) -> list[Finding]:
    findings = [finding for entry in files for finding in scan_file(entry)]
    if len(files) != expected_count or len(files) >= MAX_API_FILES:
        findings.append(Finding("(pull request)", 0, "too many files to list completely"))
    return findings


def has_private_link(findings: list[Finding]) -> bool:
    return any(not finding.approvable for finding in findings)


def decide(findings: list[Finding], approved: bool) -> tuple[str, str]:
    blocking = [finding for finding in findings if finding.blocking]
    if not blocking:
        return "success", "No sensitive changes detected. Still read the diff."
    if has_private_link(findings):
        return "failure", "Remove the private Claude link. A label cannot approve this."
    paths = len({finding.path for finding in blocking})
    if approved:
        return "success", f"{APPROVED_PREFIX} ({paths} sensitive file(s))."
    return "failure", f"{paths} sensitive file(s). Owner must add '{APPROVAL_LABEL}'."


def is_approval(event: dict) -> bool:
    """Only the owner adding the label to this exact commit counts."""
    return (
        event.get("action") == "labeled"
        and (event.get("label") or {}).get("name") == APPROVAL_LABEL
        and event["sender"]["login"] == event["repository"]["owner"]["login"]
    )


def _code(text: str) -> str:
    # File names come from the pull request: keep them from forming Markdown.
    return "`" + re.sub(r"[`|<>\r\n]", "?", text) + "`"


def summary(findings: list[Finding], state: str, description: str) -> str:
    lines = [f"## Security gate: {state}", "", description, ""]
    for title, blocking in (("Needs the owner's review", True), ("In tests only", False)):
        grouped: dict[tuple[str, str], list[int]] = {}
        for finding in findings:
            if finding.blocking is blocking:
                grouped.setdefault((finding.path, finding.reason), []).append(finding.line)
        if not grouped:
            continue
        lines += [f"### {title}", "", "| File | Lines | Why |", "| --- | --- | --- |"]
        for (path, reason), numbers in sorted(grouped.items()):
            shown = ", ".join(str(n) for n in sorted(set(numbers)) if n)[:80]
            lines.append(f"| {_code(path)} | {shown} | {reason} |")
        lines.append("")
    return "\n".join(lines)


class GitHub:
    def __init__(self, token: str, repo: str, api: str = "https://api.github.com"):
        self._token = token
        self._base = f"{api}/repos/{repo}"

    def call(self, method: str, path: str, body: dict | None = None):
        request = urllib.request.Request(
            self._base + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._token}",
                "User-Agent": "mouser-security-gate",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = response.read()
        return json.loads(payload) if payload else None

    def files(self, number: int) -> list[dict]:
        result: list[dict] = []
        for page in range(1, MAX_API_FILES // 100 + 1):
            batch = self.call("GET", f"/pulls/{number}/files?per_page=100&page={page}")
            result += batch
            if len(batch) < 100:
                break
        return result

    def commits(self, number: int) -> list[dict]:
        result: list[dict] = []
        for page in range(1, 4):
            batch = self.call("GET", f"/pulls/{number}/commits?per_page=100&page={page}")
            result += batch
            if len(batch) < 100:
                break
        return result

    def already_approved(self, pull: dict) -> bool:
        """The owner approved this exact commit and the label is still there."""
        if not any(label["name"] == APPROVAL_LABEL for label in pull["labels"]):
            return False
        combined = self.call("GET", f"/commits/{pull['head']['sha']}/status?per_page=100")
        return any(
            status["context"] == STATUS_CONTEXT
            and status["state"] == "success"
            and (status["description"] or "").startswith(APPROVED_PREFIX)
            for status in combined["statuses"]
        )

    def remove_label(self, number: int) -> None:
        try:
            self.call("DELETE",
                      f"/issues/{number}/labels/{urllib.parse.quote(APPROVAL_LABEL)}")
        except urllib.error.HTTPError as exc:
            if exc.code != 404:  # 404: the label was not there
                raise


def publish(github: GitHub, number: int, head: str, approved: bool, run_url: str) -> None:
    # The file list describes the current head. If a push landed after this
    # event, leave the verdict to that push's own run.
    files = github.files(number)
    commits = github.commits(number)
    current = github.call("GET", f"/pulls/{number}")
    if current["head"]["sha"] != head:
        github.remove_label(number)
        print(f"#{number} moved on; a newer run will report.")
        return

    findings = scan(files, current["changed_files"]) + scan_text(current, commits)
    if has_private_link(findings):
        github.remove_label(number)
    state, description = decide(findings, approved)
    report = summary(findings, f"{state} (#{number})", description)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(report + "\n")
    github.call("POST", f"/statuses/{head}", {
        "state": state,
        "context": STATUS_CONTEXT,
        "description": description[:140],
        "target_url": run_url,
    })


def publish_missing(github: GitHub, base: str, run_url: str) -> None:
    """Judge open pull requests that have no verdict yet. Never approves."""
    page = 1
    while True:
        batch = github.call(
            "GET", f"/pulls?state=open&base={urllib.parse.quote(base)}&per_page=100&page={page}")
        for pull in batch:
            head = pull["head"]["sha"]
            combined = github.call("GET", f"/commits/{head}/status?per_page=100")
            if any(s["context"] == STATUS_CONTEXT for s in combined["statuses"]):
                continue
            publish(github, pull["number"], head, False, run_url)
        if len(batch) < 100:
            return
        page += 1


def main() -> int:
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as handle:
        event = json.load(handle)
    github = GitHub(os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"])
    run_url = (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
               f"/actions/runs/{os.environ['GITHUB_RUN_ID']}")

    if "pull_request" not in event:  # started by hand
        publish_missing(github, event["repository"]["default_branch"], run_url)
        return 0

    number = event["pull_request"]["number"]
    changes = event.get("changes") or {}
    if event.get("action") == "edited" and "base" not in changes:
        # Only the title or description changed: an approval of the code stands.
        approved = github.already_approved(event["pull_request"])
    else:
        approved = is_approval(event)
    if not approved:
        github.remove_label(number)
    publish(github, number, event["pull_request"]["head"]["sha"], approved, run_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
