#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/.."

N="${1:-3}"
MAX_TURNS="${MAX_TURNS:-250}"
CLAUDE_BIN="${CLAUDE_BIN:-claude}"
LOGS=".claude/state/autopilot"
mkdir -p "$LOGS"

parked_in_a_row=0
last=""
attempts=0

for i in $(seq 1 "$N"); do
  target="$(python3 scripts/kit.py next)" || { echo "autopilot: nothing ready to build"; break; }
  if [ "$target" = "$last" ]; then
    attempts=$((attempts + 1))
  else
    attempts=1
    last="$target"
  fi
  log="$LOGS/$(date +%Y%m%d-%H%M%S)-$target.json"
  echo "autopilot: run $i of $N, feature $target, attempt $attempts"
  "$CLAUDE_BIN" -p "Follow .claude/skills/next/SKILL.md for exactly one feature ($target), then stop. Do not ask questions." \
    --max-turns "$MAX_TURNS" --output-format json > "$log" 2>&1
  state="$(python3 scripts/kit.py state "$target")"
  case "$state" in
    done)
      echo "autopilot: $target done"
      parked_in_a_row=0
      ;;
    blocked)
      echo "autopilot: $target parked by the agent"
      parked_in_a_row=$((parked_in_a_row + 1))
      ;;
    *)
      if [ "$attempts" -ge 2 ]; then
        python3 scripts/kit.py block "$target" "Autopilot: two sessions ended before this feature was finished. See the parked notes for where it stopped."
        parked_in_a_row=$((parked_in_a_row + 1))
      else
        echo "autopilot: $target unfinished, resuming once from docs/HANDOFF.md"
      fi
      ;;
  esac
  if [ "$parked_in_a_row" -ge 2 ]; then
    echo "autopilot: two features parked in a row, stopping for a human look"
    break
  fi
done

python3 scripts/kit.py status
