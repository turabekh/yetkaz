#!/usr/bin/env python3
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _lib


def main():
    data = _lib.read_input()
    cfg = _lib.config()
    event = data.get("hook_event_name")
    agent_id = data.get("agent_id")
    agent_type = data.get("agent_type") or "unknown"
    if not agent_id:
        sys.exit(0)
    name = _lib.agent_file(agent_id)
    now = time.time()
    if event == "SubagentStart":
        _lib.save_state(name, {"start": now, "type": agent_type, "calls": 0, "warned": False, "bounced": False})
        _lib.append_event({"ev": "start", "id": agent_id, "type": agent_type, "t": now})
        sys.exit(0)
    if event == "SubagentStop":
        _, st = _lib.agent_state(agent_id, agent_type)
        if agent_type in cfg["evidence_agents"] and st["calls"] == 0 and not st["bounced"]:
            st["bounced"] = True
            _lib.save_state(name, st)
            _lib.deny(
                "You answered without looking at anything. Run `git diff HEAD --stat` and `git diff HEAD`, "
                "read the changed files, run what your instructions tell you to run, then answer with evidence."
            )
        _lib.append_event({"ev": "stop", "id": agent_id, "type": agent_type, "t": now, "secs": int(now - st["start"]), "calls": st["calls"]})
    sys.exit(0)


if __name__ == "__main__":
    main()
