"""Standalone Batch 1 r4 paired-GPU session launcher (operational orchestration).

Launches two completely independent Python worker subprocesses bound to cuda:0 and cuda:1
(zero DDP, no CUDA initialized in parent, isolated output subdirectories/logs/receipts,
OMP_NUM_THREADS=2 per worker to avoid 4-vCPU oversubscription).

Safe under Kaggle nbconvert script execution (never relies on __file__ when generated with
embedded WORKER_SOURCE). Waits for BOTH subprocesses to terminate, saves session_summary.json,
preserves all completed arm outputs, and propagates any nonzero worker exit code.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CONFIG = None
WORKER_SOURCE = None


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def run_session(config, worker_source=None):
    if worker_source is None:
        worker_source = WORKER_SOURCE
    if worker_source is None:
        worker_source = Path(__file__).with_name('arm_worker_r4.py').read_text()

    actual_worker_sha = hashlib.sha256(worker_source.encode('utf-8')).hexdigest()
    expected_worker_sha = config.get('expected_worker_sha256')
    if expected_worker_sha and actual_worker_sha != expected_worker_sha:
        raise RuntimeError(f'worker source sha mismatch: {actual_worker_sha} != {expected_worker_sha}')

    arms = config['arms']
    if not (1 <= len(arms) <= 2):
        raise ValueError('paired session supports 1 or 2 arms')

    session_out = Path(config['session_out'])
    session_out.mkdir(parents=True, exist_ok=True)
    if (session_out / 'session_summary.json').exists():
        raise RuntimeError('session_summary.json already exists; refuse overwrite')

    # Ensure strictly distinct output directories and distinct devices (for CUDA).
    out_dirs = [str(Path(a['out']).resolve()) for a in arms]
    if len(set(out_dirs)) != len(out_dirs):
        raise ValueError('arm output directories must be physically distinct')
    cuda_devs = [a['device'] for a in arms if not a.get('allow_cpu_smoke', False)]
    if len(set(cuda_devs)) != len(cuda_devs):
        raise ValueError('CUDA arms in one paired session must bind distinct devices')

    started = time.perf_counter()
    poll_interval = float(config.get('poll_interval_seconds', 60.0))
    print(json.dumps({
        'event': 'session_start',
        'session_name': config['session_name'],
        'worker_sha256': actual_worker_sha,
        'arms': [{'arm_id': a['arm_id'], 'level': a['level'], 'seed': a['seed'], 'device': a['device'], 'out': a['out']} for a in arms],
    }), flush=True)

    with tempfile.TemporaryDirectory(prefix='batch1_r4_workers_') as tmpdir:
        tmp = Path(tmpdir)
        worker_path = tmp / 'arm_worker_r4.py'
        worker_path.write_text(worker_source)

        procs = []
        log_handles = []
        arm_start_times = {}
        arm_end_times = {}

        for idx, arm in enumerate(arms):
            arm_out = Path(arm['out'])
            arm_out.mkdir(parents=True, exist_ok=True)
            cfg_path = tmp / f'arm_{idx}_config.json'
            write_json(cfg_path, arm)
            log_path = arm_out / 'worker.log'
            log_fp = log_path.open('w')
            log_handles.append(log_fp)

            threads = str(int(arm.get('cpu_threads', 2)))
            env = os.environ.copy()
            env['OMP_NUM_THREADS'] = threads
            env['MKL_NUM_THREADS'] = threads
            env['OPENBLAS_NUM_THREADS'] = threads
            env['NUMEXPR_NUM_THREADS'] = threads
            env['PYTHONUNBUFFERED'] = '1'
            # Deliberately do NOT alter CUDA_VISIBLE_DEVICES so each worker
            # observes device_count == 2 (dual T4) and selects cuda:0 or cuda:1.

            arm_start_times[idx] = time.perf_counter()
            proc = subprocess.Popen(
                [sys.executable, '-B', str(worker_path), '--config-json', str(cfg_path)],
                env=env,
                stdout=log_fp,
                stderr=subprocess.STDOUT,
            )
            procs.append((idx, arm, proc, log_path))

        last_heartbeat = time.perf_counter()
        while True:
            alive = 0
            for idx, arm, proc, _ in procs:
                rc = proc.poll()
                if rc is None:
                    alive += 1
                elif idx not in arm_end_times:
                    arm_end_times[idx] = time.perf_counter()
                    print(json.dumps({
                        'event': 'arm_exit',
                        'arm_id': arm['arm_id'],
                        'device': arm['device'],
                        'returncode': rc,
                        'elapsed_seconds': round(arm_end_times[idx] - arm_start_times[idx], 3),
                    }), flush=True)
            if alive == 0:
                break
            now = time.perf_counter()
            if now - last_heartbeat >= poll_interval:
                last_heartbeat = now
                status_rows = []
                for idx, arm, proc, _ in procs:
                    mpath = Path(arm['out']) / 'training_metrics.json'
                    ep = None
                    st = 'RUNNING' if proc.poll() is None else f'EXITED({proc.poll()})'
                    if mpath.exists():
                        try:
                            md = json.loads(mpath.read_text())
                            ep = len(md.get('epochs', []))
                            st = md.get('status', st)
                        except Exception:
                            pass
                    status_rows.append({'arm_id': arm['arm_id'], 'device': arm['device'], 'state': st, 'epochs_done': ep})
                print(json.dumps({'event': 'heartbeat', 'elapsed_seconds': round(now - started, 1), 'arms': status_rows}), flush=True)
            time.sleep(min(2.0, max(0.05, poll_interval / 4.0)))

        for fh in log_handles:
            fh.close()

    results = []
    for idx, arm, proc, log_path in procs:
        rc = proc.wait()
        mpath = Path(arm['out']) / 'training_metrics.json'
        metrics_status = None
        worker_seconds = None
        if mpath.exists():
            try:
                md = json.loads(mpath.read_text())
                metrics_status = md.get('status')
                worker_seconds = md.get('seconds')
            except Exception:
                metrics_status = 'UNREADABLE_METRICS'
        results.append({
            'arm_id': arm['arm_id'],
            'level': arm['level'],
            'seed': arm['seed'],
            'device': arm['device'],
            'out': arm['out'],
            'log_file': str(log_path),
            'returncode': rc,
            'wall_seconds': round(arm_end_times[idx] - arm_start_times[idx], 3),
            'worker_seconds': worker_seconds,
            'metrics_status': metrics_status,
        })

    all_ok = all(r['returncode'] == 0 for r in results)
    summary = {
        'session_name': config['session_name'],
        'worker_sha256': actual_worker_sha,
        'all_ok': all_ok,
        'wall_seconds': round(time.perf_counter() - started, 3),
        'arms': results,
    }
    write_json(session_out / 'session_summary.json', summary)
    print(json.dumps({'event': 'session_complete', 'summary': summary}), flush=True)
    return summary


def main():
    if CONFIG is None:
        raise RuntimeError('Use generate_paired_sessions_r4.py; template is not executable training configuration')
    summary = run_session(dict(CONFIG), WORKER_SOURCE)
    if not summary['all_ok']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
