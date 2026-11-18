#!/usr/bin/env python3
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _lib


def main():
    data = _lib.read_input()
    if data.get("agent_id"):
        sys.exit(0)
    cfg = _lib.config()
    try:
        feats = json.loads((_lib.ROOT / "docs" / "features.json").read_text())["features"]
    except Exception:
        sys.exit(0)
    cur = [f for f in feats if f["status"] == "in_progress"]
    gate = _lib.load_state("stopgate.json", {"count": 0})
    if not cur:
        _lib.save_state("stopgate.json", {"count": 0})
        sys.exit(0)
    if gate.get("count", 0) >= cfg["stop_gate_limit"]:
        _lib.save_state("stopgate.json", {"count": 0})
        sys.exit(0)
    gate["count"] = gate.get("count", 0) + 1
    _lib.save_state("stopgate.json", gate)
    f = cur[0]
    print(json.dumps({
        "decision": "block",
        "reason": (
            f"{f['id']} {f['title']} is still in progress. Either finish it (`make verify`, reviewer in the foreground, "
            f"`python3 scripts/kit.py done {f['id']}`) or park it (`python3 scripts/kit.py block {f['id']} \"question\"`). "
            "If you are out of budget, update docs/HANDOFF.md with the exact next step first."
        ),
    }))
    sys.exit(0)


if __name__ == "__main__":
    main()
