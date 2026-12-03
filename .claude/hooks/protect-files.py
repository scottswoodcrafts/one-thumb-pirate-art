#!/usr/bin/env python3
"""PreToolUse hook: the agent cannot quietly change its own guardrails.

Any edit to .claude/settings.json, .claude/settings.local.json or anything
under .claude/hooks/ returns "ask", so Scott approves it in the permission
prompt. Covers Edit/Write/MultiEdit/NotebookEdit and Bash commands that
write, move or delete those paths (sed -i, >, tee, cp, mv, rm, git rm/mv).

CLAUDE.md is deliberately NOT protected: /handoff, /wrap-up, /session-sync
and taskmaster write gotchas there (Scott, 2026-12-03).
Test it: python3 .claude/hooks/test_guard_hooks.py
"""
import json
import re
import sys

PROTECTED = re.compile(r"(?:^|[\s/'\"=])\.claude/(?:hooks/[^\s'\";|&]*|settings(?:\.local)?\.json)")
BASH_WRITE = re.compile(
    r"(?:\bsed\s+(?:-[^\s]*\s+)*-i|\btee\b|\bcp\b|\bmv\b|\brm\b|\bgit\s+(?:rm|mv|checkout|restore)\b|"
    r"\bchmod\b|\btruncate\b|\bperl\s+-[^\s]*i|>{1,2})"
)


def ask(path):
    reason = (
        f"Protected file: {path}. Hooks and settings are the guardrails, so changing them "
        "needs Scott's OK. State what you are changing and why, then let him approve."
    )
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": reason,
    }}))


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    tool = data.get("tool_name") or ""
    ti = data.get("tool_input") or {}
    if tool == "Bash":
        cmd = ti.get("command") or ""
        for segment in re.split(r"&&|\|\||;|\n", cmd):
            m = PROTECTED.search(segment)
            if m and BASH_WRITE.search(segment):
                ask(m.group(0).strip(" '\"="))
                return 0
        return 0
    path = ti.get("file_path") or ti.get("notebook_path") or ti.get("path") or ""
    norm = path.replace("\\", "/")
    if PROTECTED.search(norm if norm.startswith("/") else "/" + norm):
        ask(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
