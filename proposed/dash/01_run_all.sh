#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ADV_ROOT="${1:-$PWD}"
cd "$ADV_ROOT"
ADV_ROOT="$PWD"
PYTHON_BIN="${V28_PYTHON:-$(command -v python)}"
"$PYTHON_BIN" -c 'import sys,numpy as np,torch,matplotlib;assert sys.version_info>=(3,10);torch.from_numpy(np.zeros(1,dtype=np.uint8)).numpy()'
if [[ -n "${2:-}" ]]; then
  WORK_ROOT="$2"
  RUN_ROOT="$(dirname -- "$WORK_ROOT")"
else
  mkdir -p "$ADV_ROOT/runs"
  RUN_ROOT="$(mktemp -d "$ADV_ROOT/runs/v28_dash_drl_$(date +%Y%m%d_%H%M%S)_XXXXXX")"
  WORK_ROOT="$RUN_ROOT/work"
fi
RESUME_ARGS=()
if [[ -e "$WORK_ROOT/state.json" ]]; then RESUME_ARGS=(--resume); fi
printf 'PYTHON=%s\nWORK_ROOT=%s\nLOG=%s\n' "$PYTHON_BIN" "$WORK_ROOT" "$RUN_ROOT/run.log"
set +e
"$PYTHON_BIN" -u "$SCRIPT_DIR/run.py" run --adv-root "$ADV_ROOT" --out "$WORK_ROOT" "${RESUME_ARGS[@]}" 2>&1 | tee -a "$RUN_ROOT/run.log"
RUN_RC="${PIPESTATUS[0]}"
set -e
printf '%s\n' "$RUN_RC" > "$RUN_ROOT/exitcode.txt"
exit "$RUN_RC"
