#!/usr/bin/env python3
"""Break every guard hook on purpose and confirm it catches the break.

A hook that has never been seen to fail is a file that makes you feel safe.
Run after any change to block-secrets.py, protect-files.py or block-em-dash.py:

    python3 .claude/hooks/test_guard_hooks.py

Fake secrets are built at runtime so this file never holds one literally.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
results = []


def run(hook, payload):
    r = subprocess.run([sys.executable, os.path.join(HERE, hook)], input=json.dumps(payload),
                       capture_output=True, text=True)
    if r.returncode != 0:
        return f"crash: {r.stderr.strip()}"
    if not r.stdout.strip():
        return "allow"
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"]


def check(name, got, want):
    results.append((name, got == want, got, want))


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


# block-secrets
fake_key = "sk-" + "ant-" + "api03-" + "x7Q" * 20
fake_ssn = "123" + "-45-" + "6789"
with tempfile.TemporaryDirectory() as repo:
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "user.name", "t")
    open(f"{repo}/ok.txt", "w").write("hello\n")
    commit = {"tool_name": "Bash", "cwd": repo, "tool_input": {"command": "git add -A && git commit -m x"}}
    check("secrets: clean commit allowed", run("block-secrets.py", commit), "allow")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")

    open(f"{repo}/config.py", "w").write(f"KEY = '{fake_key}'\n")
    check("secrets: untracked file with key blocked", run("block-secrets.py", commit), "deny")
    git(repo, "add", "config.py")
    check("secrets: staged key blocked", run("block-secrets.py", commit), "deny")
    check("secrets: cd-prefixed commit blocked",
          run("block-secrets.py", {"tool_name": "Bash", "cwd": "/", "tool_input": {"command": f"cd {repo} && git commit -m x"}}), "deny")
    open(f"{repo}/config.py", "w").write(f"KEY = '{fake_key}'  # secret-scan: allow\n")
    check("secrets: marker only in working tree, staged copy still blocked", run("block-secrets.py", commit), "deny")
    git(repo, "add", "config.py")
    check("secrets: allow marker honored", run("block-secrets.py", commit), "allow")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fixture")

    open(f"{repo}/.env", "w").write("A=1\n")
    check("secrets: .env file blocked", run("block-secrets.py", commit), "deny")
    os.remove(f"{repo}/.env")
    open(f"{repo}/.env.example", "w").write("A=\n")
    check("secrets: .env.example allowed", run("block-secrets.py", commit), "allow")

    open(f"{repo}/form.md", "w").write(f"SSN {fake_ssn}\n")
    check("secrets: personal ID blocked", run("block-secrets.py", commit), "deny")
    os.remove(f"{repo}/form.md")
    check("secrets: non-commit command ignored",
          run("block-secrets.py", {"tool_name": "Bash", "cwd": repo, "tool_input": {"command": "git status"}}), "allow")

# protect-files
def edit(path):
    return {"tool_name": "Edit", "tool_input": {"file_path": path, "old_string": "a", "new_string": "b"}}

check("protect: settings.json asks", run("protect-files.py", edit("/home/user/Brain/.claude/settings.json")), "ask")
check("protect: hook file asks", run("protect-files.py", edit("/home/user/Brain/.claude/hooks/block-secrets.py")), "ask")
check("protect: CLAUDE.md allowed", run("protect-files.py", edit("/home/user/Brain/CLAUDE.md")), "allow")
check("protect: memory allowed", run("protect-files.py", edit("/home/user/Brain/memory/x.md")), "allow")
check("protect: bash rm of hook asks",
      run("protect-files.py", {"tool_name": "Bash", "tool_input": {"command": "rm .claude/hooks/protect-files.py"}}), "ask")
check("protect: bash sed -i settings asks",
      run("protect-files.py", {"tool_name": "Bash", "tool_input": {"command": "sed -i 's/a/b/' .claude/settings.json"}}), "ask")
check("protect: bash read of hook allowed",
      run("protect-files.py", {"tool_name": "Bash", "tool_input": {"command": "cat .claude/hooks/protect-files.py"}}), "allow")
check("protect: running a hook allowed",
      run("protect-files.py", {"tool_name": "Bash", "tool_input": {"command": "python3 .claude/hooks/test_guard_hooks.py"}}), "allow")

# block-em-dash
dash = "—"
check("em dash: Buffer post blocked",
      run("block-em-dash.py", {"tool_name": "mcp__Buffer__create_post", "tool_input": {"text": f"Ship it {dash} today"}}), "deny")
check("em dash: Gmail draft blocked",
      run("block-em-dash.py", {"tool_name": "mcp__Gmail__create_draft", "tool_input": {"body": {"text": f"a {dash} b"}}}), "deny")
check("em dash: Drive note blocked",
      run("block-em-dash.py", {"tool_name": "mcp__Google_Drive__create_file", "tool_input": {"title": "n", "textContent": f"x {dash} y"}}), "deny")
check("em dash: clean post allowed",
      run("block-em-dash.py", {"tool_name": "mcp__Buffer__create_post", "tool_input": {"text": "Ship it today, no dash."}}), "allow")
check("em dash: en dash allowed",
      run("block-em-dash.py", {"tool_name": "mcp__Buffer__create_post", "tool_input": {"text": "2026–2027"}}), "allow")
check("em dash: repo Write not checked",
      run("block-em-dash.py", {"tool_name": "Write", "tool_input": {"file_path": "x.md", "content": f"a {dash} b"}}), "allow")

failed = [r for r in results if not r[1]]
for name, ok, got, want in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  (got {got}, want {want})"))
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
