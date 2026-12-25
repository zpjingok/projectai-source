"""Submit, monitor, download, quota-reconcile, and audit a Batch 1 r4 paired Kaggle session.

Never overwrites prior attempt evidence; appends immutable records to both ledgers.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from .common import ROOT, OUT, sha, ledger
from .audit_arm_r4 import audit_arm

KAGGLE_VENV = Path.home() / '.cache/kaggle-cli-venv/bin'
KAGGLE_BIN = KAGGLE_VENV / 'kaggle'
KAGGLE_PY = KAGGLE_VENV / 'python'


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def get_official_quota():
    code = (
        "import datetime, json; "
        "from kaggle.api.kaggle_api_extended import KaggleApi; "
        "api = KaggleApi(); api.authenticate(); "
        "q = api.quota_view().gpu_quota; "
        "print(json.dumps({"
        "'checked_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), "
        "'used_seconds': q.time_used.total_seconds(), "
        "'reserved_seconds': q.time_reserved.total_seconds(), "
        "'weekly_total_seconds': q.total_time_allowed.total_seconds()"
        "}))"
    )
    out = subprocess.check_output([str(KAGGLE_PY), '-c', code], text=True)
    return json.loads(out.strip().splitlines()[-1])


def get_kernel_status(slug):
    code = (
        "import datetime, json, sys; "
        "from kaggle.api.kaggle_api_extended import KaggleApi; "
        "api = KaggleApi(); api.authenticate(); "
        "r = api.kernels_status(sys.argv[1]); "
        "state = str(r.status).rsplit('.', 1)[-1].upper(); "
        "print(json.dumps({"
        "'checked_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), "
        "'state': state, "
        "'failure': getattr(r, 'failure_message', '') or ''"
        "}))"
    )
    out = subprocess.check_output([str(KAGGLE_PY), '-c', code, slug], text=True)
    return json.loads(out.strip().splitlines()[-1])


def poll_until_terminal(slug, status_log_path, interval=45):
    finished = {'COMPLETE', 'ERROR', 'CANCELLED', 'CANCELED'}
    terminal = None
    with status_log_path.open('a') as f:
        while True:
            try:
                row = get_kernel_status(slug)
            except Exception as e:
                row = {'checked_at_utc': utcnow(), 'lookup_error': repr(e)}
            line = json.dumps(row)
            f.write(line + '\n')
            f.flush()
            print(line, flush=True)
            if row.get('state') in finished:
                terminal = row
                break
            time.sleep(interval)
    return terminal


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--session-id', required=True, choices=['session1', 'session2', 'session3', 'session4'])
    p.add_argument('--attempt', type=int, default=1)
    p.add_argument('--poll-seconds', type=int, default=45)
    p.add_argument('--skip-push-version', type=int, default=None, help='Attach to already-pushed version without re-pushing')
    args = p.parse_args()

    manifest = json.loads((OUT / 'paired_sessions_generation_r4.json').read_text())
    sess = next(s for s in manifest['sessions'] if s['session_id'] == args.session_id)
    slug = sess['slug']
    stage_dir = (ROOT / sess['script']).parent

    # Verify staged files match generation manifest before submission
    assert sha(ROOT / sess['script']) == sess['script_sha256'], 'staged source.py hash mismatch'
    assert sha(ROOT / sess['metadata']) == sess['metadata_sha256'], 'staged metadata hash mismatch'

    sess_dir = OUT / 'paired_sessions' / f"{args.session_id}_a{args.attempt}"
    result_path = sess_dir / 'session_result.json'
    if result_path.exists():
        raise RuntimeError(f'{result_path} already exists; refuse overwrite')
    sess_dir.mkdir(parents=True, exist_ok=True)
    status_log = sess_dir / 'status.jsonl'
    push_log = sess_dir / 'push.log'
    verify_dir = sess_dir / 'remote_kernel_verified'
    download_dir = sess_dir / 'download'

    quota_before = get_official_quota()
    (sess_dir / 'quota_before.json').write_text(json.dumps(quota_before, indent=2) + '\n')
    print(json.dumps({'event': 'quota_before', 'session_id': args.session_id, 'quota': quota_before}), flush=True)

    if args.skip_push_version is not None:
        version = args.skip_push_version
        sub_row = {'trial_id': None, 'reattached_version': version}
    else:
        proc = subprocess.run(
            [str(KAGGLE_BIN), 'kernels', 'push', '-p', str(stage_dir)],
            capture_output=True,
            text=True,
        )
        push_out = (proc.stdout or '') + '\n' + (proc.stderr or '')
        push_log.write_text(push_out)
        print(json.dumps({'event': 'push', 'returncode': proc.returncode, 'output': push_out.strip()}), flush=True)
        if proc.returncode != 0:
            raise RuntimeError(f'kaggle kernels push failed: {push_out}')
        m = re.search(r'version\s+(\d+)', push_out, re.IGNORECASE)
        version = int(m.group(1)) if m else args.attempt
        sub_row = ledger(f"R4_PAIRED_{args.session_id.upper()}", 'SUBMITTED', {
            'session_id': args.session_id,
            'attempt': args.attempt,
            'slug': slug,
            'version': version,
            'script_sha256': sess['script_sha256'],
            'metadata_sha256': sess['metadata_sha256'],
            'arms': sess['arms'],
            'timeout_seconds': 10800,
            'quota_before_seconds': quota_before['used_seconds'],
        })
        print(json.dumps({'event': 'ledger_submitted', 'trial_id': sub_row['trial_id'], 'version': version}), flush=True)

    # Brief wait before first status poll so Kaggle registers the new run
    time.sleep(15)
    terminal = poll_until_terminal(slug, status_log, interval=args.poll_seconds)

    # Wait briefly for quota accounting to settle, then snapshot official quota
    time.sleep(10)
    quota_after = get_official_quota()
    delta_seconds = round(quota_after['used_seconds'] - quota_before['used_seconds'], 3)
    quota_record = {
        'before_seconds': quota_before['used_seconds'],
        'after_seconds': quota_after['used_seconds'],
        'session_delta_seconds': delta_seconds,
        'reserved_seconds': quota_after['reserved_seconds'],
        'weekly_total_seconds': quota_after['weekly_total_seconds'],
        'checked_at_utc': quota_after['checked_at_utc'],
    }
    (sess_dir / 'quota_after.json').write_text(json.dumps(quota_record, indent=2) + '\n')
    print(json.dumps({'event': 'quota_after', 'session_id': args.session_id, 'quota': quota_record}), flush=True)

    # Pull remote script & verify byte-identical to staged source.py
    verify_dir.mkdir(parents=True, exist_ok=True)
    pull_proc = subprocess.run(
        [str(KAGGLE_BIN), 'kernels', 'pull', slug, '--metadata', '--path', str(verify_dir)],
        capture_output=True,
        text=True,
    )
    (sess_dir / 'pull.log').write_text((pull_proc.stdout or '') + '\n' + (pull_proc.stderr or ''))
    pulled_py = sorted(verify_dir.glob('*.py'))
    remote_script_sha = sha(pulled_py[0]) if pulled_py else None
    remote_script_match = (remote_script_sha == sess['script_sha256'])

    # Download outputs
    download_dir.mkdir(parents=True, exist_ok=True)
    dl_ref = f"{slug}/{version}" if version else slug
    dl_proc = subprocess.run(
        [str(KAGGLE_BIN), 'kernels', 'output', dl_ref, '--path', str(download_dir), '--quiet'],
        capture_output=True,
        text=True,
    )
    (sess_dir / 'download.log').write_text((dl_proc.stdout or '') + '\n' + (dl_proc.stderr or ''))
    if dl_proc.returncode != 0:
        # Fallback without explicit version if Kaggle CLI version syntax rejected
        dl_proc2 = subprocess.run(
            [str(KAGGLE_BIN), 'kernels', 'output', slug, '--path', str(download_dir), '--quiet'],
            capture_output=True,
            text=True,
        )
        (sess_dir / 'download_fallback.log').write_text((dl_proc2.stdout or '') + '\n' + (dl_proc2.stderr or ''))

    # Locate session_summary.json & arm folders
    summary_matches = list(download_dir.rglob('session_summary.json'))
    session_summary = json.loads(summary_matches[0].read_text()) if summary_matches else None

    arm_results = {}
    all_arms_passed = True
    for arm in sess['arms']:
        lvl = arm['level']
        sd = arm['seed']
        dev = arm['device']
        subdir_name = f"batch1-r4-{lvl.lower()}-b2-seed{sd}"
        matches = [p for p in download_dir.rglob(subdir_name) if p.is_dir()]
        audit_report_path = OUT / 'arm_audits' / (
            f"{lvl}_seed{sd}_audit_r4.json" if args.attempt == 1 else f"{lvl}_seed{sd}_a{args.attempt}_audit_r4.json"
        )
        if len(matches) != 1 or not (matches[0] / 'training_metrics.json').exists():
            all_arms_passed = False
            arm_results[arm['arm_id']] = {
                'status': 'FAIL_MISSING_ARM_OUTPUT',
                'matches': [str(m) for m in matches],
                'audit_report': str(audit_report_path.relative_to(ROOT)),
            }
            continue
        arm_dir = matches[0]
        try:
            res = audit_arm(
                arm_dir,
                audit_report_path,
                expected_level=lvl,
                expected_seed=sd,
                expected_device=dev,
            )
            passed = (res['status'] == 'PASS_ARM_AUDIT_1_TO_7' and not res['hard_failures'])
            if not passed:
                all_arms_passed = False
            arm_results[arm['arm_id']] = {
                'status': res['status'],
                'download_dir': str(arm_dir.relative_to(ROOT)),
                'audit_report': str(audit_report_path.relative_to(ROOT)),
                'hard_failures': res['hard_failures'],
                'rank_112d': res['stages']['pretrained']['gates']['7_rank'].get('value'),
                'odd_rank_16d': res['stages']['pretrained']['gates']['7_rank'].get('odd_rank_16d_diagnostic'),
                'anchor128_error': res['stages']['pretrained']['gates']['5_anchor128'].get('value'),
                'mirror_error': res['stages']['pretrained']['gates']['3_mirror'].get('value'),
                'scale_error': res['stages']['pretrained']['gates']['4_scale'].get('value'),
                'worker_seconds': res['cloud_metrics'].get('seconds'),
                'amp_skipped_steps': res['cloud_metrics'].get('amp_skipped_steps'),
                'init_sha256': res['init_file_sha256'],
                'pretrained_sha256': res['pretrained_file_sha256'],
            }
        except Exception as e:
            all_arms_passed = False
            arm_results[arm['arm_id']] = {
                'status': 'FAIL_AUDIT_EXCEPTION',
                'download_dir': str(arm_dir.relative_to(ROOT)),
                'error': repr(e),
            }

    downloaded_files = {
        str(p.relative_to(OUT)): sha(p)
        for p in sorted(download_dir.rglob('*'))
        if p.is_file()
    }
    session_ok = (terminal['state'] == 'COMPLETE' and remote_script_match and all_arms_passed)
    final_status = 'PASS_SESSION_COMPLETE' if session_ok else 'FAIL_SESSION_STOPPED'

    result = {
        'status': final_status,
        'session_id': args.session_id,
        'attempt': args.attempt,
        'slug': slug,
        'version': version,
        'terminal': terminal,
        'remote_script_sha256': remote_script_sha,
        'remote_script_matches_staged': remote_script_match,
        'official_quota': quota_record,
        'session_summary': session_summary,
        'arm_results': arm_results,
        'downloaded_files': downloaded_files,
        'submission_trial_id': sub_row.get('trial_id'),
    }
    end_row = ledger(f"R4_PAIRED_{args.session_id.upper()}", final_status, {
        'session_id': args.session_id,
        'attempt': args.attempt,
        'slug': slug,
        'version': version,
        'submission_trial_id': sub_row.get('trial_id'),
        'terminal': terminal['state'],
        'remote_script_matches_staged': remote_script_match,
        'official_quota': quota_record,
        'arms': {
            k: {
                'status': v.get('status'),
                'rank_112d': v.get('rank_112d'),
                'odd_rank_16d': v.get('odd_rank_16d'),
                'worker_seconds': v.get('worker_seconds'),
                'amp_skipped_steps': v.get('amp_skipped_steps'),
                'hard_failures': v.get('hard_failures'),
            }
            for k, v in arm_results.items()
        },
        'report': str(result_path.relative_to(OUT)),
    })
    result['trial_id'] = end_row['trial_id']
    result_path.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'event': 'session_finalized', 'status': final_status, 'trial_id': end_row['trial_id'], 'quota_delta_s': delta_seconds, 'arms': arm_results}, indent=2), flush=True)
    if not session_ok:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
