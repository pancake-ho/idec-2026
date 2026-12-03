#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ADV_ROOT="${1:-$PWD}"
cd "$ADV_ROOT"
ADV_ROOT="$PWD"
RUN_ROOT="$(cat "$ADV_ROOT/runs/v28_dash_drl_latest.txt")"
if [[ -f "$RUN_ROOT/launcher.pid" ]]; then
  OLD_PID="$(cat "$RUN_ROOT/launcher.pid")"
  if kill -0 "$OLD_PID" 2>/dev/null; then
    printf 'Recorded launcher PID is still alive: %s. Check status before resuming.\n' "$OLD_PID" >&2
    exit 1
  fi
fi
nohup bash "$SCRIPT_DIR/01_run_all.sh" "$ADV_ROOT" "$RUN_ROOT/work" >> "$RUN_ROOT/launcher.log" 2>&1 < /dev/null &
SUITE_PID=$!
printf '%s\n' "$SUITE_PID" > "$RUN_ROOT/launcher.pid"
printf 'RESUMED_PID=%s\nLOG=%s\n' "$SUITE_PID" "$RUN_ROOT/launcher.log"
