"""Resumable, bounded backend acquisition and verification after an existing job exits.

Run detached with: nohup .venv/bin/python backend/scripts/takeover_pipeline.py --wait-pid PID > data/takeover_pipeline.log 2>&1 &
State and full step logs remain under ignored data/. Training is explicit with --train.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / 'data' / 'takeover_pipeline_state.json'
LOG_DIR = ROOT / 'data' / 'takeover_logs'


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def save(state: dict) -> None:
    tmp = STATE.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(state, indent=2), encoding='utf-8')
    os.replace(tmp, STATE)


def alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        cmd = subprocess.run(['ps', '-p', str(pid), '-o', 'command='], capture_output=True, text=True, check=False)
        return cmd.returncode == 0 and 'expand_all_remaining_telemetry.py' in cmd.stdout
    except ProcessLookupError:
        return False


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--wait-pid', type=int, default=0)
    p.add_argument('--train', action='store_true', help='Explicitly retrain models after acquisition and processing')
    a = p.parse_args()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    lock = (ROOT / 'data' / 'takeover_pipeline.lock').open('w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('Another takeover pipeline is active', flush=True)
        return 2
    state = json.loads(STATE.read_text()) if STATE.exists() else {'created_at_utc': stamp(), 'steps': {}}
    if a.wait_pid:
        state['waiting_for_pid'] = a.wait_pid
        save(state)
        while alive(a.wait_pid):
            time.sleep(60)
    state.pop('waiting_for_pid', None)
    steps = [
        ('acquire_2025', ['backend/scripts/expand_all_remaining_telemetry.py', '--phase', 'openf1_tel', '--seasons', '2025']),
        ('acquire_2026', ['backend/scripts/expand_all_remaining_telemetry.py', '--phase', 'openf1_tel', '--seasons', '2026']),
        ('process', ['backend/scripts/process_historical.py']),
    ]
    if a.train:
        steps.append(('train', ['backend/scripts/train_models.py']))
    steps += [
        ('development_prediction_validation', ['backend/scripts/export_development_predictions.py']),
        ('coverage_and_integrity', ['backend/scripts/generate_audit_reports.py']),
        ('regression', ['-m', 'pytest', '-q', 'backend/tests']),
    ]
    for name, args in steps:
        if state['steps'].get(name, {}).get('status') == 'complete':
            continue
        log_path = LOG_DIR / f'{name}.log'
        for attempt in range(1, 3):
            state['steps'][name] = {'status': 'running', 'attempt': attempt, 'started_at_utc': stamp(), 'log': str(log_path.relative_to(ROOT))}
            save(state)
            with log_path.open('a') as log:
                log.write(f'\nSTART {stamp()} attempt={attempt} command={args!r}\n')
                log.flush()
                code = subprocess.call([sys.executable, *args], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            state['steps'][name] = {'status': 'complete' if code == 0 else 'failed', 'attempt': attempt, 'exit_code': code, 'finished_at_utc': stamp(), 'log': str(log_path.relative_to(ROOT))}
            save(state)
            print(f'{name}: {state["steps"][name]["status"]} (attempt {attempt})', flush=True)
            if code == 0:
                break
            if attempt < 2:
                time.sleep(120)
        if state['steps'][name]['status'] != 'complete':
            return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
