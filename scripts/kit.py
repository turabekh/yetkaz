#!/usr/bin/env python3
import argparse
import datetime
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
FEATURES = ROOT / "docs" / "features.json"
INBOX = ROOT / "docs" / "INBOX.md"
HANDOFF = ROOT / "docs" / "HANDOFF.md"
DECISIONS = ROOT / "docs" / "DECISIONS.md"
LEARNINGS = ROOT / "docs" / "kit" / "LEARNINGS.md"
PARKED = ROOT / "docs" / "kit" / "parked"
STATE = ROOT / ".claude" / "state"
CONFIG = ROOT / ".claude" / "kit-config.json"

STATUSES = {"todo", "in_progress", "done", "blocked"}
MAX_AGENT_LINES = 120
MAX_SKILL_LINES = 160
MAX_SKILLS = 14
MAX_DESCRIPTION = 400

HANDOFF_EMPTY = "# Handoff\n\nNo feature in progress.\n"


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def die(msg, code=1):
    print(f"kit: {msg}", file=sys.stderr)
    sys.exit(code)


def config():
    return json.loads(CONFIG.read_text())


def load():
    return json.loads(FEATURES.read_text())


def save(data):
    tmp = FEATURES.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(FEATURES)


def find(data, fid):
    for f in data["features"]:
        if f["id"] == fid:
            return f
    die(f"unknown feature {fid}")


def git(*args, check=True, env=None):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, env=env)
    if check and r.returncode != 0:
        die(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def has_git():
    return (ROOT / ".git").exists()


def tree_hash():
    if not has_git():
        return "no-git"
    STATE.mkdir(parents=True, exist_ok=True)
    idx = STATE / "tmp-index"
    if idx.exists():
        idx.unlink()
    env = dict(os.environ, GIT_INDEX_FILE=str(idx))
    subprocess.run(["git", "read-tree", "HEAD"], cwd=ROOT, env=env, capture_output=True)
    git("add", "-A", "--", ".", ":(exclude)docs", env=env)
    out = git("write-tree", env=env)
    if idx.exists():
        idx.unlink()
    return out


def dirty():
    if not has_git():
        return False
    return bool(git("status", "--porcelain"))


def read_state(name, default):
    p = STATE / name
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        return default


def write_state(name, value):
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / name).write_text(json.dumps(value, indent=2) + "\n")


def append_state(name, value):
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / name).open("a") as fh:
        fh.write(json.dumps(value) + "\n")


def read_jsonl(name):
    p = STATE / name
    if not p.exists():
        return []
    rows = []
    for line in p.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def in_progress(data):
    return [f for f in data["features"] if f["status"] == "in_progress"]


def next_feature(data):
    done = {f["id"] for f in data["features"] if f["status"] == "done"}
    for f in data["features"]:
        if f["status"] == "todo" and all(d in done for d in f["deps"]):
            return f
    return None


def open_questions():
    if not INBOX.exists():
        return []
    return re.findall(r"^## (Q-\d+ .*)$(?:(?!^## ).)*?\*\*Answer:\*\* _pending_", INBOX.read_text(), re.M | re.S)


def reap_lost():
    cfg = config()
    limit = cfg["subagent_hard_seconds"] + cfg["lost_grace_seconds"]
    rows = read_jsonl("agents.jsonl")
    closed = {r["id"] for r in rows if r.get("ev") in ("stop", "lost")}
    reaped = []
    t = time.time()
    for r in rows:
        if r.get("ev") == "start" and r["id"] not in closed and t - r["t"] > limit:
            append_state("agents.jsonl", {"ev": "lost", "id": r["id"], "type": r.get("type"), "t": t, "secs": int(t - r["t"])})
            closed.add(r["id"])
            reaped.append(r)
    return reaped


def cmd_status(args):
    data = load()
    feats = data["features"]
    print(f"branch: {git('rev-parse', '--abbrev-ref', 'HEAD', check=False) or '-'}" if has_git() else "branch: (no git)")
    for ph in data["phases"]:
        fs = [f for f in feats if f["phase"] == ph["id"]]
        d = sum(1 for f in fs if f["status"] == "done")
        b = sum(1 for f in fs if f["status"] == "blocked")
        extra = f", {b} blocked" if b else ""
        print(f"phase {ph['id']} {ph['name']}: {d}/{len(fs)} done{extra}")
    cur = in_progress(data)
    for f in cur:
        print(f"in progress: {f['id']} {f['title']} (started {f.get('started_at', '?')})")
    nxt = next_feature(data)
    if not cur:
        print(f"next: {nxt['id']} {nxt['title']}" if nxt else "next: nothing ready")
    for f in feats:
        if f["status"] == "blocked":
            print(f"blocked: {f['id']} {f['title']}")
    v = read_state("verify.json", None)
    if v:
        fresh = "fresh" if v.get("tree") == tree_hash() else "stale"
        print(f"verify: {'green' if v['ok'] else 'RED'} at {v['at']} ({fresh})")
    else:
        print("verify: never run")
    q = open_questions()
    if q:
        print(f"inbox: {len(q)} open question(s) for the human")
    lost = reap_lost()
    for r in lost:
        print(f"lost subagent: {r.get('type')} {r['id']} never reported a stop; finish from docs/HANDOFF.md")


def cmd_next(args):
    data = load()
    cur = in_progress(data)
    f = cur[0] if cur else next_feature(data)
    if not f:
        sys.exit(3)
    if args.json:
        print(json.dumps(f, ensure_ascii=False, indent=2))
    else:
        print(f["id"])


def cmd_current(args):
    cur = in_progress(load())
    if cur:
        print(cur[0]["id"])


def cmd_state(args):
    print(find(load(), args.id)["status"])


def cmd_show(args):
    print(json.dumps(find(load(), args.id), ensure_ascii=False, indent=2))


def cmd_start(args):
    data = load()
    f = find(data, args.id)
    cur = in_progress(data)
    if cur and cur[0]["id"] != f["id"]:
        die(f"{cur[0]['id']} is already in progress; finish or block it first")
    if f["status"] == "in_progress":
        print(f"{f['id']} already in progress")
        return
    if f["status"] != "todo":
        die(f"{f['id']} is {f['status']}, not todo")
    done = {x["id"] for x in data["features"] if x["status"] == "done"}
    missing = [d for d in f["deps"] if d not in done]
    if missing:
        die(f"{f['id']} depends on unfinished {', '.join(missing)}")
    if has_git():
        br = git("rev-parse", "--abbrev-ref", "HEAD", check=False)
        if br in ("main", "master"):
            die("you are on the main branch; switch to dev")
    f["status"] = "in_progress"
    f["started_at"] = now()
    save(data)
    acc = "\n".join(f"- [ ] {a}" for a in f["acceptance"])
    HANDOFF.write_text(
        f"# Handoff: {f['id']} {f['title']}\n\n## Plan\n\n_write the plan here before any code_\n\n"
        f"## Acceptance\n\n{acc}\n\n## Done so far\n\n## Left to do\n\n## Next step\n\n## Tried and failed\n"
    )
    print(f"started {f['id']} {f['title']}")


def cmd_done(args):
    data = load()
    f = find(data, args.id)
    if f["status"] != "in_progress":
        die(f"{f['id']} is {f['status']}, not in_progress")
    v = read_state("verify.json", None)
    if not v or not v.get("ok"):
        die("last `make verify` is missing or red; run it and fix what fails")
    if v.get("tree") != tree_hash():
        die("code changed since the last green verify; run `make verify` again")
    f["status"] = "done"
    f["finished_at"] = now()
    save(data)
    HANDOFF.write_text(HANDOFF_EMPTY)
    commit = ""
    if has_git():
        git("add", "-A")
        git("commit", "-q", "-m", f"feat({f['id']}): {f['title']}", "--allow-empty")
        commit = git("rev-parse", "--short", "HEAD")
    append_state("history.jsonl", {"id": f["id"], "title": f["title"], "started_at": f.get("started_at"), "finished_at": f["finished_at"], "commit": commit})
    write_state("stopgate.json", {"count": 0})
    print(f"done {f['id']} {commit}")


def next_question_number():
    if not INBOX.exists():
        return 1
    nums = [int(n) for n in re.findall(r"^## Q-(\d+)", INBOX.read_text(), re.M)]
    return max(nums, default=0) + 1


def cmd_block(args):
    data = load()
    f = find(data, args.id)
    if f["status"] not in ("in_progress", "todo"):
        die(f"{f['id']} is {f['status']}; only todo or in_progress can be blocked")
    handoff = HANDOFF.read_text() if HANDOFF.exists() else ""
    stashed = False
    if has_git() and dirty():
        git("stash", "push", "-u", "-q", "-m", f"parked:{f['id']}")
        stashed = True
        data = load()
        f = find(data, args.id)
    f["status"] = "blocked"
    f["blocked_at"] = now()
    save(data)
    n = next_question_number()
    PARKED.mkdir(parents=True, exist_ok=True)
    (PARKED / f"{f['id']}.md").write_text(handoff or HANDOFF_EMPTY)
    note = f"Work in progress is in `git stash` as `parked:{f['id']}`; notes in `docs/kit/parked/{f['id']}.md`." if stashed else "No code was parked."
    with INBOX.open("a") as fh:
        fh.write(f"\n## Q-{n} {f['id']} {f['title']} ({now()[:10]})\n\n{args.question}\n\n{note}\n\n**Answer:** _pending_\n")
    HANDOFF.write_text(HANDOFF_EMPTY)
    if has_git():
        git("add", "docs")
        git("commit", "-q", "-m", f"chore({f['id']}): parked, question Q-{n}", "--allow-empty")
    write_state("stopgate.json", {"count": 0})
    print(f"blocked {f['id']} as Q-{n}; {note}")


def cmd_unblock(args):
    data = load()
    f = find(data, args.id)
    if f["status"] != "blocked":
        die(f"{f['id']} is {f['status']}, not blocked")
    text = INBOX.read_text()
    pat = re.compile(rf"(^## Q-\d+ {re.escape(f['id'])} (?:(?!^## ).)*?\*\*Answer:\*\* )_pending_", re.M | re.S)
    text, count = pat.subn(lambda m: m.group(1) + args.answer.replace("\\", "\\\\"), text, count=1)
    if count == 0:
        text += f"\n## Answer for {f['id']} ({now()[:10]})\n\n**Answer:** {args.answer}\n"
    INBOX.write_text(text)
    f["status"] = "todo"
    f.pop("blocked_at", None)
    save(data)
    if has_git():
        git("add", "docs")
        git("commit", "-q", "-m", f"chore({f['id']}): unblocked", "--allow-empty")
    print(f"unblocked {f['id']}. Parked work, if any: git stash list | grep parked:{f['id']}")


def cmd_decide(args):
    text = DECISIONS.read_text()
    nums = [int(n) for n in re.findall(r"^\| A-(\d+)", text, re.M)]
    n = max(nums, default=0) + 1
    cur = in_progress(load())
    fid = cur[0]["id"] if cur else "-"
    row = f"| A-{n:02d} | {args.text.replace('|', '/')} | {now()[:10]} | {fid} |\n"
    DECISIONS.write_text(text.rstrip("\n") + "\n" + row)
    print(f"recorded A-{n:02d}")


def cmd_learn(args):
    LEARNINGS.parent.mkdir(parents=True, exist_ok=True)
    text = LEARNINGS.read_text() if LEARNINGS.exists() else "# Learnings\n"
    head = f"## {args.area}"
    line = f"- {args.text} ({now()[:10]})"
    if head in text:
        parts = text.split(head, 1)
        rest = parts[1]
        m = re.search(r"\n## ", rest)
        if m:
            rest = rest[: m.start()].rstrip("\n") + "\n" + line + "\n" + rest[m.start():]
        else:
            rest = rest.rstrip("\n") + "\n" + line + "\n"
        text = parts[0] + head + rest
    else:
        text = text.rstrip("\n") + f"\n\n{head}\n\n{line}\n"
    LEARNINGS.write_text(text)
    print("learned")


def cmd_stamp(args):
    write_state("verify.json", {"ok": args.result == "ok", "at": now(), "tree": tree_hash()})
    print(f"verify stamp: {args.result}")


def frontmatter(path):
    text = path.read_text()
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---", 4)
    if end < 0:
        return None, text
    fm = {}
    key = None
    for line in text[4:end].splitlines():
        if not line.strip():
            continue
        m = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if m:
            key = m.group(1)
            val = m.group(2).strip()
            fm[key] = val.strip("\"'") if val else []
        elif key and line.strip().startswith("- "):
            if not isinstance(fm[key], list):
                fm[key] = []
            fm[key].append(line.strip()[2:].strip())
        elif key and isinstance(fm[key], str):
            fm[key] += " " + line.strip()
    return fm, text[end + 4:]


def cmd_check(args):
    errors = []
    try:
        data = load()
    except Exception as e:
        die(f"features.json does not parse: {e}")
    ids = [f["id"] for f in data["features"]]
    if len(ids) != len(set(ids)):
        errors.append("duplicate feature ids")
    idset = set(ids)
    phases = {p["id"] for p in data["phases"]}
    order = {fid: i for i, fid in enumerate(ids)}
    for f in data["features"]:
        if f["status"] not in STATUSES:
            errors.append(f"{f['id']}: bad status {f['status']}")
        if f["phase"] not in phases:
            errors.append(f"{f['id']}: unknown phase")
        if not f.get("acceptance"):
            errors.append(f"{f['id']}: no acceptance lines")
        for d in f["deps"]:
            if d not in idset:
                errors.append(f"{f['id']}: unknown dep {d}")
            elif order[d] >= order[f["id"]]:
                errors.append(f"{f['id']}: dep {d} is listed after it")
    if len(in_progress(data)) > 1:
        errors.append("more than one feature in progress")
    for name in ("settings.json", "kit-config.json"):
        try:
            json.loads((ROOT / ".claude" / name).read_text())
        except Exception as e:
            errors.append(f".claude/{name}: {e}")
    agents_dir = ROOT / ".claude" / "agents"
    skill_names = {p.parent.name for p in (ROOT / ".claude" / "skills").glob("*/SKILL.md")}
    for p in sorted(agents_dir.glob("*.md")):
        fm, body = frontmatter(p)
        if not fm:
            errors.append(f"{p.name}: no frontmatter")
            continue
        if fm.get("name") != p.stem:
            errors.append(f"{p.name}: name must be {p.stem}")
        if not fm.get("description"):
            errors.append(f"{p.name}: no description")
        if len(p.read_text().splitlines()) > MAX_AGENT_LINES:
            errors.append(f"{p.name}: over {MAX_AGENT_LINES} lines")
        sk = fm.get("skills") or []
        if isinstance(sk, str):
            sk = [s.strip() for s in sk.split(",") if s.strip()]
        for s in sk:
            if s not in skill_names:
                errors.append(f"{p.name}: unknown skill {s}")
    if len(skill_names) > MAX_SKILLS:
        errors.append(f"{len(skill_names)} skills, cap is {MAX_SKILLS}")
    for p in sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md")):
        fm, body = frontmatter(p)
        if not fm:
            errors.append(f"{p.parent.name}: no frontmatter")
            continue
        if fm.get("name") != p.parent.name:
            errors.append(f"{p.parent.name}: name must match folder")
        desc = fm.get("description") or ""
        if not desc or len(desc) > MAX_DESCRIPTION:
            errors.append(f"{p.parent.name}: description missing or over {MAX_DESCRIPTION} chars")
        if len(p.read_text().splitlines()) > MAX_SKILL_LINES:
            errors.append(f"{p.parent.name}: over {MAX_SKILL_LINES} lines")
    for p in sorted((ROOT / ".claude" / "hooks").glob("*.py")):
        r = subprocess.run([sys.executable, "-m", "py_compile", str(p)], capture_output=True, text=True)
        if r.returncode != 0:
            errors.append(f"hook {p.name} does not compile")
    if errors:
        for e in errors:
            print(f"check: {e}")
        sys.exit(1)
    print(f"check ok: {len(ids)} features, {len(list(agents_dir.glob('*.md')))} agents, {len(skill_names)} skills")


def cmd_agents(args):
    reap_lost()
    rows = read_jsonl("agents.jsonl")
    starts = {r["id"]: r for r in rows if r.get("ev") == "start"}
    for r in rows[-args.n * 2:]:
        if r.get("ev") in ("stop", "lost"):
            s = starts.get(r["id"], {})
            when = datetime.datetime.fromtimestamp(s.get("t", r["t"])).strftime("%m-%d %H:%M")
            print(f"{when} {r.get('type', '?'):<18} {r['ev']:<5} {r.get('secs', 0):>5}s {r.get('calls', 0):>4} calls")
    closed = {r["id"] for r in rows if r.get("ev") in ("stop", "lost")}
    for i, s in starts.items():
        if i not in closed:
            print(f"running: {s.get('type')} for {int(time.time() - s['t'])}s")


def cmd_inbox(args):
    q = open_questions()
    if not q:
        print("inbox: no open questions")
    for line in q:
        print(line)


def cmd_timed(args):
    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        die("timed: no command")
    p = subprocess.Popen(cmd, cwd=ROOT, start_new_session=True)
    try:
        sys.exit(p.wait(timeout=args.seconds))
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
        print(f"kit: timed out after {args.seconds}s: {' '.join(cmd)}", file=sys.stderr)
        sys.exit(124)


def main():
    ap = argparse.ArgumentParser(prog="kit.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    p = sub.add_parser("next")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_next)
    sub.add_parser("current").set_defaults(fn=cmd_current)
    for name, fn in (("state", cmd_state), ("show", cmd_show), ("start", cmd_start), ("done", cmd_done)):
        p = sub.add_parser(name)
        p.add_argument("id")
        p.set_defaults(fn=fn)
    p = sub.add_parser("block")
    p.add_argument("id")
    p.add_argument("question")
    p.set_defaults(fn=cmd_block)
    p = sub.add_parser("unblock")
    p.add_argument("id")
    p.add_argument("answer")
    p.set_defaults(fn=cmd_unblock)
    p = sub.add_parser("decide")
    p.add_argument("text")
    p.set_defaults(fn=cmd_decide)
    p = sub.add_parser("learn")
    p.add_argument("area")
    p.add_argument("text")
    p.set_defaults(fn=cmd_learn)
    p = sub.add_parser("stamp")
    p.add_argument("result", choices=["ok", "fail"])
    p.set_defaults(fn=cmd_stamp)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    p = sub.add_parser("agents")
    p.add_argument("-n", type=int, default=20)
    p.set_defaults(fn=cmd_agents)
    sub.add_parser("inbox").set_defaults(fn=cmd_inbox)
    p = sub.add_parser("timed")
    p.add_argument("seconds", type=int)
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_timed)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
