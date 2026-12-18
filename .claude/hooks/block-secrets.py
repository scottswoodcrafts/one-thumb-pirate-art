#!/usr/bin/env python3
"""PreToolUse hook (Bash): refuse a git commit that would carry a secret.

Fires on any Bash command containing `git commit`. Scans the added lines of
staged and unstaged changes plus untracked files in the target repo, because
`git add -A && git commit` stages in the same command, after this hook runs.

Blocks on: API keys and tokens (Anthropic, OpenAI, GitHub, AWS, Google,
Slack, Stripe, Telegram bot), private keys, database URLs with a password,
a committed .env file, and SSN-shaped / WA driver's license numbers (the same
pattern as the pii-guard CI check, caught here before the push instead).

A line containing `secret-scan: allow` is skipped (test fixtures only).
Test it: python3 .claude/hooks/test_guard_hooks.py
"""
import json
import os
import re
import shlex
import subprocess
import sys

PATTERNS = [
    ("Anthropic API key", r"sk-ant-[A-Za-z0-9_-]{20,}"),
    ("OpenAI API key", r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}"),
    ("GitHub token", r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{40,}"),
    ("AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("Stripe secret key", r"\b(?:sk|rk)_live_[0-9A-Za-z]{20,}|\bwhsec_[0-9A-Za-z]{24,}"),
    ("Telegram bot token", r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b"),
    ("private key", r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"),
    ("database URL with password", r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s:/@]+:[^\s@/]{6,}@"),
    ("personal ID number", r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])|\bWDL[A-Z0-9]{9}\b"),
]
COMPILED = [(name, re.compile(rx)) for name, rx in PATTERNS]
ENV_FILE = re.compile(r"(?:^|/)\.env(?:\.[A-Za-z0-9_-]+)?$")
ENV_OK = re.compile(r"\.(?:example|sample|template)$")
ALLOW = "secret-scan: allow"
MAX_BYTES = 2_000_000


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, errors="replace")
    return r.stdout if r.returncode == 0 else ""


def target_repo(command, cwd):
    """Best guess at the repo the commit runs in: `git -C X` or a `cd X` before it."""
    try:
        toks = shlex.split(command)
    except ValueError:
        toks = command.split()
    repo = cwd
    for i, t in enumerate(toks):
        if t == "cd" and i + 1 < len(toks):
            repo = toks[i + 1]
        if t == "git" and i + 2 < len(toks) and toks[i + 1] == "-C":
            repo = toks[i + 2]
        if t == "commit":
            break
    return os.path.expanduser(repo.replace("$HOME", "~", 1))


def scan_text(label, text, hits):
    for n, line in enumerate(text.splitlines(), 1):
        if ALLOW in line:
            continue
        for name, rx in COMPILED:
            if rx.search(line):
                hits.append(f"{label}:{n}: {name}")
                break


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    command = (data.get("tool_input") or {}).get("command") or ""
    if not re.search(r"\bgit\b[^|;&]*\bcommit\b", command):
        return 0
    repo = target_repo(command, data.get("cwd") or ".")
    root = git(repo, "rev-parse", "--show-toplevel").strip()
    if not root:
        return 0

    hits = []
    # Added lines in staged and unstaged tracked changes.
    for args in (("diff", "--cached", "-U0", "--no-color"), ("diff", "-U0", "--no-color")):
        current = "?"
        for line in git(root, *args).splitlines():
            if line.startswith("+++ "):
                current = line[6:] if line.startswith("+++ b/") else line[4:]
            elif line.startswith("+") and not line.startswith("+++"):
                if ALLOW in line:
                    continue
                for name, rx in COMPILED:
                    if rx.search(line):
                        hits.append(f"{current}: {name}")
                        break
    # Files that would be added: staged names plus untracked, not ignored.
    names = set(git(root, "diff", "--cached", "--name-only", "--diff-filter=A").split("\n"))
    untracked = [p for p in git(root, "ls-files", "--others", "--exclude-standard").split("\n") if p]
    names.update(untracked)
    for p in sorted(n for n in names if n):
        if ENV_FILE.search(p) and not ENV_OK.search(p):
            hits.append(f"{p}: .env file")
    for p in untracked:
        path = f"{root}/{p}"
        try:
            if os.path.getsize(path) > MAX_BYTES:
                continue
            with open(path, "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        if b"\x00" in raw[:4096]:
            continue
        scan_text(p, raw.decode("utf-8", "replace"), hits)

    if not hits:
        return 0
    hits = list(dict.fromkeys(hits))[:15]
    reason = (
        "Commit blocked by block-secrets hook. Possible secret or personal ID in the changes:\n  "
        + "\n  ".join(hits)
        + "\nRemove it (secrets go in GitHub Actions secrets or the environment's network secrets, "
        "personal ID numbers in the Drive identity note), or unstage the file. "
        "If it is a deliberate fake for a test, add `secret-scan: allow` to that line."
    )
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
