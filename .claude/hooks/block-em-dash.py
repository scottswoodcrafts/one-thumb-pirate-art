#!/usr/bin/env python3
"""PreToolUse hook: no em dash leaves the building.

Scott's rule: no em dashes in anything written for or about him. A rule in a
file is a request; this hook is the no. It fires on outbound tools only:
Buffer posts and ideas, Gmail drafts/sends/replies, Resend emails and
broadcasts, Google Docs edits, Google Drive file creation (content-waterfall
drafts land there), Notion pages and Canva text. Repo files are not checked;
plenty of internal docs already carry em dashes.

Test it: python3 .claude/hooks/test_guard_hooks.py
"""
import json
import re
import sys

OUTBOUND = re.compile(
    r"^mcp__(?:"
    r"Buffer__(?:create_post|edit_post|create_idea|create_post_template|update_post_template)"
    r"|Gmail[^_]*__(?:create_draft|update_draft|send_message|reply|forward)"
    r"|Resend__(?:send-email|send-batch-emails|create-broadcast|update-broadcast|compose-broadcast|"
    r"create-template|update-template|create-inbox-draft|update-inbox-draft|send-new-inbox-email|"
    r"reply-to-inbox-thread-email)"
    r"|Google_Docs__update_doc"
    r"|Google_Drive__(?:create_file|update_file)"
    r"|Notion__notion-(?:create-pages|update-page)"
    r"|Canva__(?:edit-design|autofill-design)"
    r")$"
)
DASH = "—"


def strings(obj, path="$"):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from strings(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from strings(v, f"{path}[{i}]")


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    tool = data.get("tool_name") or ""
    if not OUTBOUND.match(tool):
        return 0
    ti = data.get("tool_input") or {}
    # Binary uploads are base64 (Drive's base64Content and its deprecated `content`); never scan them.
    skip = {"base64Content", "content"} if tool.startswith("mcp__Google_Drive__") else set()
    hits = []
    for path, text in strings({k: v for k, v in ti.items() if k not in skip}):
        i = text.find(DASH)
        if i >= 0:
            hits.append(f"{path}: ...{text[max(0, i - 30):i + 30]}...")
    if not hits:
        return 0
    reason = (
        "Em dash blocked (Scott's rule: no em dashes in anything written for him). Found in:\n  "
        + "\n  ".join(hits[:8])
        + "\nRewrite with a comma, a period, or a new sentence, then call the tool again."
    )
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
