"""Generic multi-arm Batch 1 r4 downloaded-artifact audit (M0/M1/M3, cuda:0/cuda:1).

Preserves 100% of hard gates 1-7 from frozen audit_first_arm_v2.py, parameterized by
level in {'M0', 'M1', 'M3'} (channel slice n = SLICES[level]) and cloud training_device
in {'cuda:0', 'cuda:1'} with device_count == 2 and dual Tesla T4 verification.
Also records read-only diagnostic 16D odd-space effective rank (z[:, 112:128]).
Provides Gate 8 (three-seed completeness audit) helper across seeds {17, 43, 89}.
"""
import argparse
import json
import time
from pathlib import Path
import numpy as np
import torch
from . import arm_worker_r4 as k
from .adapter_r4 import features89
from .preflight import read_source
from .common import OUT, sha

ALLOWED_LEVELS = ('M0', 'M1', 'M3')
ALLOWED_SEEDS = (17, 43, 89)
ALLOWED_CLOUD_DEVICES = ('cuda:0', 'cuda:1')


def verify_weight_file_r4(folder, name, model, expected_level, expected_seed):
    path = Path(folder) / (name + '.pt')
    receipt = json.loads((Path(folder) / (name + '_receipt.json')).read_text())
    if sha(path) != receipt['file_sha256']:
        raise ValueError(name + ' serialized weight hash mismatch')
    state = torch.load(path, map_location='cpu', weights_only=True)
    model.load_state_dict(state, strict=True)
    if k.tensor_receipt(model) != receipt['tensors']:
        raise ValueError(name + ' per-tensor receipt mismatch')
    if not all(torch.isfinite(v).all() for v in state.values()):
        raise ValueError(name + ' nonfinite weights')
    if receipt['level'] != expected_level or int(receipt['seed']) != int(expected_seed):
        raise ValueError(f"arm identity mismatch: expected ({expected_level}, {expected_seed}), got ({receipt.get('level')}, {receipt.get('seed')})")
    return state, receipt


def measured(model, x, m):
    model.eval()
    x = torch.tensor(x)
    m = torch.tensor(m)
    checks = {}

    def gate(name, function, threshold=None):
        try:
            value = function()
            passed = bool(value) if threshold is None else bool(np.isfinite(value) and value <= threshold)
            checks[name] = {'status': 'PASS' if passed else 'FAIL', 'value': value, 'threshold': threshold}
        except Exception as e:
            checks[name] = {'status': 'FAIL', 'error': repr(e), 'threshold': threshold}

    with torch.no_grad():
        def future():
            base = model(x, m)[1]
            changed = x.clone()
            changed[:, 64:] += 100
            return float(abs(base[:, :64] - model(changed, m)[1][:, :64]).max())

        def suffix():
            clean = torch.where(m, x, 0)
            return float(abs(model._encode(clean, m)[1][:, :64] - model._encode(clean[:, :64], m[:, :64])[1]).max())

        def mirror_check():
            z = model(x, m)[0]
            xm, mm = k.mirror(x, m)
            z[:, 112:] *= -1
            return float(abs(model(xm, mm)[0] - z).max())

        gate('2_future', future, 1e-6)
        gate('2b_suffix', suffix, 1e-6)
        gate('3_mirror', mirror_check, 1e-5)
        gate('6_allmasked', lambda: bool(torch.isfinite(model(torch.full_like(x, float('nan')), torch.zeros_like(m))[0]).all()))
    return checks


def scale_measurements(model, level):
    n = k.SLICES[level]
    pre = json.loads((OUT / 'r4_stable_preflight.json').read_text())
    items = [
        max(pre['checks'], key=lambda v: v['scale_error']),
        next(v for v in pre['checks'] if v['source'].endswith('INE_sc_5m.parquet')),
    ]
    results = []
    for item in items:
        f = read_source(item['source'])
        a, m = features89(f)
        f[['open', 'high', 'low', 'close']] *= 10
        b, mb = features89(f)
        if not np.array_equal(m, mb):
            raise ValueError('price scale mask mismatch')
        diff_slice = abs(a[:, :n] - b[:, :n])
        row = int(np.unravel_index(np.argmax(diff_slice), diff_slice.shape)[0])
        e = min(len(a) - 1, max(127, row))
        xx = torch.tensor(a[e - 127:e + 1, :n][None])
        yy = torch.tensor(b[e - 127:e + 1, :n][None])
        mm = torch.tensor(m[e - 127:e + 1, :n][None])
        with torch.no_grad():
            error = float(abs(model(xx, mm)[0] - model(yy, mm)[0]).max())
        results.append({'source_index': item['source_index'], 'endpoint': e, 'channels': n, 'error': error})
    return results


def evaluate_stages(models, store, anchor, remote_rank, level):
    stages = {}
    x, m = store.windows(anchor['pairs'])
    if not np.array_equal(x, anchor['x']) or not np.array_equal(m, anchor['mask']):
        raise ValueError('anchor input mismatch')
    for name, model in models.items():
        gates = measured(model, x[:4], m[:4])
        gates['1_cutoff_fingerprint'] = {
            'status': 'N/A' if name == 'initial' else 'PASS',
            'dataset_fingerprint': None if name == 'initial' else store.fingerprint,
            'cutoff_exclusive': 1577836800,
        }
        try:
            scales = scale_measurements(model, level)
            error = max(v['error'] for v in scales)
            gates['4_scale'] = {'status': 'PASS' if error <= 1e-5 else 'FAIL', 'value': error, 'threshold': 1e-5, 'measurements': scales}
        except Exception as e:
            gates['4_scale'] = {'status': 'FAIL', 'error': repr(e)}
        try:
            raw = k.encode_windows(model, store, store.rank_pairs, 'cpu')
            rank = k.effective_rank(raw)
            odd_rank = k.effective_rank_slice(raw, 112, 128)
            gates['7_rank'] = {
                'status': 'DIAGNOSTIC' if name == 'initial' else 'PASS' if rank >= 45 else 'FAIL',
                'value': rank,
                'odd_rank_16d_diagnostic': odd_rank,
                'minimum': None if name == 'initial' else 45,
                'windows': len(store.rank_pairs),
                'shape_dimensions': 112,
                'odd_dimensions': 16,
                'rank_fingerprint': store.rank_fingerprint,
            }
            if name == 'pretrained':
                rr = k.effective_rank(remote_rank)
                rr_odd = k.effective_rank_slice(remote_rank, 112, 128)
                gates['7_rank']['remote_rank'] = rr
                gates['7_rank']['remote_odd_rank_16d_diagnostic'] = rr_odd
                gates['7_rank']['cross_device_max_difference'] = float(np.max(abs(raw - remote_rank)))
                if rr < 45:
                    gates['7_rank']['status'] = 'FAIL'
        except Exception as e:
            gates['7_rank'] = {'status': 'FAIL', 'error': repr(e)}
        if name == 'initial':
            gates['5_anchor128'] = {'status': 'N/A'}
        else:
            try:
                local = k.encode_windows(model, store, anchor['pairs'], 'cpu')
                error = float(np.max(abs(local - anchor['raw'])))
                gates['5_anchor128'] = {'status': 'PASS' if error <= 1e-5 else 'FAIL', 'value': error, 'threshold': 1e-5}
            except Exception as e:
                gates['5_anchor128'] = {'status': 'FAIL', 'error': repr(e)}
        stages[name] = {'gates': gates, 'hard_failures': [key for key, value in gates.items() if value['status'] == 'FAIL']}
    return stages


def check_engineering_rules(metrics, environment, store, changed, expected_device=None):
    engineering = []
    if not changed:
        engineering.append('NO_TENSOR_CHANGED')
    dev_ok = (
        environment.get('device_count') == 2
        and environment.get('training_device') in ALLOWED_CLOUD_DEVICES
        and len(environment.get('devices', [])) == 2
        and all('T4' in d.get('name', '') for d in environment.get('devices', []))
    )
    if expected_device is not None and environment.get('training_device') != expected_device:
        dev_ok = False
    if not dev_ok:
        engineering.append('DEVICE_TOPOLOGY')
    if (
        metrics.get('npz_fingerprint') != store.fingerprint
        or metrics.get('rank_fingerprint') != store.rank_fingerprint
        or metrics.get('cutoff_exclusive') != 1577836800
    ):
        engineering.append('METRIC_CUTOFF_FINGERPRINT')
    if metrics.get('attempted_steps') != 4800 or metrics.get('optimizer_steps', -1) + metrics.get('amp_skipped_steps', -1) != 4800:
        engineering.append('UPDATE_ACCOUNTING')
    if metrics.get('amp_skipped_steps', 4800) / 4800 > 0.05:
        engineering.append('AMP_SKIP_GT5_PERCENT_PENDING_ADJUDICATION')
    if metrics.get('status') not in ('TRAINING_COMPLETE_AUDIT_REQUIRED', 'PAUSE_ALL_RANK_FAIL', 'ENGINEERING_ANOMALY_PENDING'):
        engineering.append('CLOUD_STATUS_' + str(metrics.get('status')))
    return engineering


def audit_arm(download, report, expected_level=None, expected_seed=None, expected_device=None, store=None):
    download = Path(download)
    report = Path(report)
    torch.set_num_threads(2)
    started = time.perf_counter()

    metrics = json.loads((download / 'training_metrics.json').read_text())
    environment = json.loads((download / 'environment.json').read_text())
    level = metrics['level']
    seed = int(metrics['seed'])
    if level not in ALLOWED_LEVELS:
        raise ValueError(f'unsupported level: {level!r}')
    if seed not in ALLOWED_SEEDS:
        raise ValueError(f'unsupported seed: {seed!r}')
    if expected_level is not None and level != expected_level:
        raise ValueError(f'expected level {expected_level}, found {level}')
    if expected_seed is not None and seed != int(expected_seed):
        raise ValueError(f'expected seed {expected_seed}, found {seed}')

    gen = json.loads((OUT / 'first_arm_generation_v2.json').read_text())
    pkg = json.loads((OUT / 'r4_package_verification.json').read_text())
    if store is None:
        store = k.Store(OUT / 'upload_candidate_r4', level, gen['config']['expected_dataset_fingerprint'])

    if store.rank_fingerprint != gen['rank_fingerprint'] or not np.array_equal(np.load(download / 'rank_index.npy', allow_pickle=False), store.rank_pairs):
        raise ValueError('fixed rank index fingerprint hard failure')

    anchor = np.load(download / 'anchor128.npz', allow_pickle=False)
    rank = np.load(download / 'rank_raw.npy', allow_pickle=False)
    if rank.shape != (4096, 128) or not np.isfinite(rank).all():
        raise ValueError('missing/corrupt complete rank artifact')

    models = {}
    states = {}
    receipts = {}
    for name, file in [('initial', 'init'), ('pretrained', 'pretrained')]:
        models[name] = k.Encoder(level)
        states[name], receipt = verify_weight_file_r4(download, file, models[name], level, seed)
        receipts[name] = receipt
        if name == 'initial' and receipt.get('before_optimizer_step') is not True:
            raise ValueError('init timing receipt missing')
        if name == 'pretrained' and (receipt['npz_fingerprint'] != store.fingerprint or receipt['rank_fingerprint'] != store.rank_fingerprint):
            raise ValueError('weight provenance mismatch')

    changed = [key for key in states['initial'] if not torch.equal(states['initial'][key], states['pretrained'][key])]
    engineering = check_engineering_rules(metrics, environment, store, changed, expected_device=expected_device)
    stages = evaluate_stages(models, store, anchor, rank, level)
    hard = engineering + [name + ':' + gate for name, v in stages.items() for gate in v['hard_failures']]

    result = {
        'status': 'FAIL_STOPPED' if hard else 'PASS_ARM_AUDIT_1_TO_7',
        'level': level,
        'channels': k.SLICES[level],
        'seed': seed,
        'training_device': environment.get('training_device'),
        'download_dir': str(download),
        'seconds': time.perf_counter() - started,
        'stages': stages,
        'hard_failures': hard,
        'engineering_failures': engineering,
        'cloud_status_preserved': metrics['status'],
        'cloud_metrics': metrics,
        'metrics_supplement': {
            'dataset_fingerprint': pkg['npz_fingerprint'],
            'eligible_w128_terminal_invalid_report_only': pkg['eligible_terminal_invalid_report_only'],
            'empty_reconstruction_target_step_fraction': metrics.get('empty_reconstruction_target_step_fraction'),
            'empty_target_window_fraction': metrics.get('empty_target_window_fraction'),
        },
        'environment': environment,
        'init_file_sha256': receipts['initial']['file_sha256'],
        'pretrained_file_sha256': receipts['pretrained']['file_sha256'],
        'download_per_tensor_verification': 'PASS_BOTH_CHECKPOINTS',
        'changed_tensor_count': len(changed),
        'gate8_three_seeds': 'PENDING_LAYER_COMPLETION',
    }
    report.parent.mkdir(parents=True, exist_ok=True)
    k.write_json(report, result)
    return result


def audit_gate8_three_seeds(level, arm_audit_paths):
    """Gate 8: verify all 3 frozen seeds {17, 43, 89} completed & passed 1-7 for a layer."""
    records = [json.loads(Path(p).read_text()) for p in arm_audit_paths]
    seeds = sorted(int(r['seed']) for r in records)
    failures = []
    if seeds != [17, 43, 89]:
        failures.append(f'SEED_SET_MISMATCH:{seeds}')
    if any(r['level'] != level for r in records):
        failures.append('LEVEL_MISMATCH')
    if any(r['status'] != 'PASS_ARM_AUDIT_1_TO_7' or r['hard_failures'] for r in records):
        failures.append('ARM_AUDIT_FAILED')
    init_hashes = {r['init_file_sha256'] for r in records}
    pre_hashes = {r['pretrained_file_sha256'] for r in records}
    if len(init_hashes) != 3 or len(pre_hashes) != 3:
        failures.append('NON_DISTINCT_SEED_CHECKPOINTS')
    fps = {r['cloud_metrics']['npz_fingerprint'] for r in records}
    rfps = {r['cloud_metrics']['rank_fingerprint'] for r in records}
    if len(fps) != 1 or len(rfps) != 1:
        failures.append('PROVENANCE_MISMATCH_ACROSS_SEEDS')
    return {
        'level': level,
        'status': 'FAIL' if failures else 'PASS',
        'seeds': seeds,
        'failures': failures,
        'arms': [
            {
                'seed': r['seed'],
                'device': r['training_device'],
                'rank_112d': r['stages']['pretrained']['gates']['7_rank']['value'],
                'odd_rank_16d': r['stages']['pretrained']['gates']['7_rank']['odd_rank_16d_diagnostic'],
                'init_sha256': r['init_file_sha256'],
                'pretrained_sha256': r['pretrained_file_sha256'],
            }
            for r in sorted(records, key=lambda x: x['seed'])
        ],
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--download', type=Path, required=True)
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--expected-level', choices=ALLOWED_LEVELS, default=None)
    p.add_argument('--expected-seed', type=int, choices=ALLOWED_SEEDS, default=None)
    p.add_argument('--expected-device', choices=ALLOWED_CLOUD_DEVICES, default=None)
    args = p.parse_args()
    if args.report.exists():
        raise RuntimeError(f'existing audit evidence at {args.report}; refuse overwrite')
    try:
        result = audit_arm(
            args.download,
            args.report,
            expected_level=args.expected_level,
            expected_seed=args.expected_seed,
            expected_device=args.expected_device,
        )
    except Exception as e:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        k.write_json(args.report, {'status': 'FAIL_STOPPED_MISSING_OR_CORRUPT_ARTIFACT', 'error': repr(e)})
        raise
    if result['status'] != 'PASS_ARM_AUDIT_1_TO_7':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
