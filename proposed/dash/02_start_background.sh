#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ADV_ROOT="${1:-$PWD}"
cd "$ADV_ROOT"
ADV_ROOT="$PWD"
mkdir -p "$ADV_ROOT/runs"
RUN_ROOT="$(mktemp -d "$ADV_ROOT/runs/v28_dash_drl_$(date +%Y%m%d_%H%M%S)_XXXXXX")"
nohup bash "$SCRIPT_DIR/01_run_all.sh" "$ADV_ROOT" "$RUN_ROOT/work" > "$RUN_ROOT/launcher.log" 2>&1 < /dev/null &
SUITE_PID=$!
printf '%s\n' "$SUITE_PID" > "$RUN_ROOT/launcher.pid"
printf '%s\n' "$RUN_ROOT" > "$ADV_ROOT/runs/v28_dash_drl_latest.txt"
printf 'PID=%s\nRUN_ROOT=%s\nLOG=%s\nREVIEW_ARCHIVE=%s\n' "$SUITE_PID" "$RUN_ROOT" "$RUN_ROOT/launcher.log" "$RUN_ROOT/v28_dash_drl_review.tar.gz"
