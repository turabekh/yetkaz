import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or pathlib.Path(__file__).resolve().parents[2])
STATE = ROOT / ".claude" / "state"
sys.path.insert(0, str(ROOT / "scripts"))


def read_input():
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def config():
    return json.loads((ROOT / ".claude" / "kit-config.json").read_text())


def load_state(name, default):
    p = STATE / name
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def save_state(name, value):
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / name).write_text(json.dumps(value))


def append_event(value):
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "agents.jsonl").open("a") as fh:
        fh.write(json.dumps(value) + "\n")


def agent_file(agent_id):
    safe = "".join(c for c in str(agent_id) if c.isalnum() or c in "-_")[:80]
    return f"agent-{safe}.json"


def agent_state(agent_id, agent_type=None):
    name = agent_file(agent_id)
    st = load_state(name, None)
    if st is None:
        st = {"start": time.time(), "type": agent_type, "calls": 0, "warned": False, "bounced": False}
        save_state(name, st)
    return name, st


def rel_path(path):
    if not path:
        return ""
    p = pathlib.Path(path)
    if not p.is_absolute():
        p = ROOT / p
    try:
        return p.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def deny(reason):
    print(reason, file=sys.stderr)
    sys.exit(2)
