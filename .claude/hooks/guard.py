#!/usr/bin/env python3
import json
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _lib
from comment_scan import find_comments

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
WRITE_HEADS = {"rm", "mv", "cp", "chmod", "truncate", "dd", "tee", "sed", "ln"}


def budget(data, cfg, tool, rel):
    agent_id = data.get("agent_id")
    if not agent_id:
        return
    name, st = _lib.agent_state(agent_id, data.get("agent_type"))
    st["calls"] += 1
    elapsed = time.time() - st["start"]
    over = elapsed >= cfg["subagent_hard_seconds"] or st["calls"] > cfg["subagent_max_tool_calls"]
    if over:
        _lib.save_state(name, st)
        if tool in EDIT_TOOLS and rel == "docs/HANDOFF.md":
            return
        _lib.deny(
            "Budget used up (15 minutes or the tool-call cap). Do not start anything new. "
            "Write what is done, what is left and the exact next step in docs/HANDOFF.md, then stop and reply with a three-line summary."
        )
    if elapsed >= cfg["subagent_soft_seconds"] and not st["warned"]:
        st["warned"] = True
        _lib.save_state(name, st)
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": "Ten minutes used. You have five left: finish the current step, update docs/HANDOFF.md, and stop.",
        }}))
        return
    _lib.save_state(name, st)


def unquoted(command):
    return re.sub(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", "''", command)


def segments(command):
    return [s.strip() for s in re.split(r"&&|\|\||;|\||\n|\$\(|`", unquoted(command)) if s.strip()]


def first_words(segment):
    words = segment.split()
    while words and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]) or words[0] in ("time", "exec", "command", "nohup", "(")):
        words = words[1:]
    return words


PUSH_ALLOWED = re.compile(r"git\s+push\s+origin\s+(main|dev)")


def check_push(command, is_subagent):
    pushes = [s for s in segments(command) if re.search(r"\bgit\s+(-C\s+\S+\s+)?push\b", s)]
    if not pushes:
        return
    if is_subagent:
        _lib.deny("Subagents never push. Only the main agent pushes, and only when the human asks.")
    for seg in pushes:
        if not PUSH_ALLOWED.fullmatch(seg):
            _lib.deny("Only `git push origin main` and `git push origin dev` are allowed: no force, no other remotes, branches or flags.")


def check_bash(command, cfg, is_subagent):
    check_push(command, is_subagent)
    if re.search(r"\bgit\s+remote\s+(add|set-url|remove|rm)\b", command):
        _lib.deny("Do not touch git remotes.")
    if "--no-verify" in command:
        _lib.deny("Do not bypass checks with --no-verify.")
    if is_subagent and re.search(r"\bgit\s+commit\b", command):
        _lib.deny("Commits are made by `python3 scripts/kit.py done F-xxx` (after a green `make verify`) or by `kit.py block`. Do not commit directly.")
    if re.search(r"\bgit\s+reset\s+--hard\b", command) or re.search(r"\bgit\s+clean\b", command):
        _lib.deny("Do not discard work with reset --hard or clean. To park work use `python3 scripts/kit.py block F-xxx \"question\"`.")
    if re.search(r"\bgit\s+(switch|checkout)\s+(-\S+\s+)*(main|master)\b", command):
        _lib.deny("Stay on branch dev.")
    blocked = set(cfg["host_blocked_commands"])
    for seg in segments(command):
        words = first_words(seg)
        if not words:
            continue
        head = pathlib.Path(words[0]).name
        if head in blocked:
            _lib.deny(f"`{head}` must not run on the host. Use a `make` target or `docker compose exec -T py|web ...`.")
        if head in ("python", "python3"):
            arg = words[1] if len(words) > 1 else ""
            if not any(arg.startswith(p) or arg.startswith("./" + p) for p in cfg["host_python_allowed_prefixes"]):
                _lib.deny("Host python is only for scripts/kit.py and scripts/comment_scan.py. Run project code with `docker compose exec -T py uv run ...`.")
        if head in WRITE_HEADS and not (head == "sed" and "-i" not in words):
            for p in cfg["protected_paths"]:
                if p in seg:
                    _lib.deny(f"`{p}` is protected. Only the human edits it. If it is wrong, say so in docs/INBOX.md.")
    for p in cfg["protected_paths"]:
        if re.search(r">>?\s*[\"']?(\./)?" + re.escape(p), command):
            _lib.deny(f"`{p}` is protected. Only the human edits it. If it is wrong, say so in docs/INBOX.md.")


def new_text(tool, ti):
    if tool == "Write":
        return ti.get("content") or "", False
    if tool == "Edit":
        return ti.get("new_string") or "", True
    if tool == "MultiEdit":
        return "\n".join(e.get("new_string") or "" for e in ti.get("edits") or []), True
    return "", True


def check_edit(tool, ti, data, cfg, rel):
    for p in cfg["protected_paths"]:
        if rel == p or (p.endswith("/") and rel.startswith(p)):
            if rel == "docs/features.json":
                _lib.deny("docs/features.json changes only through scripts/kit.py (start, done, block, unblock).")
            if rel == "docs/DECISIONS.md":
                _lib.deny("Add a decision with `python3 scripts/kit.py decide \"...\"`. Existing rows are the human's.")
            _lib.deny(f"`{rel}` is protected. Only the human edits it. If it is wrong, say so in docs/INBOX.md.")
    agent_type = data.get("agent_type")
    if agent_type and agent_type not in cfg["keeper_agents"]:
        for p in cfg["keeper_only_paths"]:
            if rel.startswith(p):
                _lib.deny("Only the main agent and kit-keeper change agents and skills. Put your suggestion in docs/HANDOFF.md.")
    ext = pathlib.Path(rel).suffix
    if ext not in cfg["comment_guard_exts"]:
        return
    if any(rel.startswith(s.rstrip("/") + "/") or f"/{s.strip('/')}/" in f"/{rel}" for s in cfg["comment_guard_skip_dirs"]):
        return
    text, fragment = new_text(tool, ti)
    found = find_comments(text, ext, fragment=fragment)
    if found:
        sample = "; ".join(f"line {n}: {w}" for n, w in found[:3])
        _lib.deny(
            f"No comments or docstrings in code ({sample}). Remove them and let names and tests explain. "
            "If a future agent would otherwise break something, keep a single line starting with AI-CONTEXT:. "
            "If this is text inside a string that only looks like a comment, move it to a resource file."
        )


def main():
    data = _lib.read_input()
    cfg = _lib.config()
    tool = data.get("tool_name") or ""
    ti = data.get("tool_input") or {}
    rel = _lib.rel_path(ti.get("file_path") or ti.get("notebook_path") or "")
    budget(data, cfg, tool, rel)
    if tool == "Bash":
        check_bash(ti.get("command") or "", cfg, bool(data.get("agent_id")))
    elif tool in EDIT_TOOLS:
        check_edit(tool, ti, data, cfg, rel)
    sys.exit(0)


if __name__ == "__main__":
    main()
