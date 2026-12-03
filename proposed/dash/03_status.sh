#!/usr/bin/env bash
set -euo pipefail
ADV_ROOT="${1:-$PWD}"
RUN_ROOT="$(cat "$ADV_ROOT/runs/v28_dash_drl_latest.txt")"
printf 'RUN_ROOT=%s\n' "$RUN_ROOT"
if [[ -f "$RUN_ROOT/exitcode.txt" ]]; then printf 'EXIT_CODE='; cat "$RUN_ROOT/exitcode.txt"; fi
if [[ -f "$RUN_ROOT/work/state.json" ]]; then
  "${V28_PYTHON:-python}" - "$RUN_ROOT/work/state.json" <<'STATUS_PY'
import json,sys
state=json.load(open(sys.argv[1]))
tasks=state.get('tasks',{})
print('STATUS',state['status'])
print('COMPLETED_TASKS',sum(v['status']=='COMPLETED' for v in tasks.values()))
print('RUNNING_TASKS',[k for k,v in tasks.items() if v['status']=='RUNNING'])
if state.get('error'):print('ERROR',state['error'])
STATUS_PY
fi
if [[ -f "$RUN_ROOT/launcher.log" ]]; then tail -n 25 "$RUN_ROOT/launcher.log"; fi
