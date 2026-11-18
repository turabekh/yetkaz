#!/usr/bin/env python3
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _lib


def main():
    _lib.read_input()
    r = subprocess.run([sys.executable, str(_lib.ROOT / "scripts" / "kit.py"), "status"], capture_output=True, text=True, cwd=_lib.ROOT)
    print("Yetkaz kit status")
    print(r.stdout.strip() or r.stderr.strip())
    handoff = _lib.ROOT / "docs" / "HANDOFF.md"
    if handoff.exists() and "No feature in progress" not in handoff.read_text():
        print("A feature is in progress: read docs/HANDOFF.md before doing anything else.")
    print("Rules: CLAUDE.md. One feature at a time through /next. Never ask the human; use docs/DECISIONS.md or kit.py block.")
    sys.exit(0)


if __name__ == "__main__":
    main()
