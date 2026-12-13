"""WO-04 representation audit: 8 hard gates + 2022/2023 downstream tasks.

Formal acceptance gate: every check has a threshold; any failure writes
gate_status="FAIL" and the CLI exits nonzero. Runs locally on <=2023 data;
2024 untouched, 2025+ never read.
"""
import argparse, json, sys
from pathlib import Path
import numpy as np
import pandas as pd
import torch

from ..dataset import channels, mirror, window
from .model_wo04 import EncoderWO04, mirror_transform, SHAPE_DIM

ROOT = Path(__file__).resolve().parents[4]
OLD_PACKAGE = ROOT / 'runs/kaggle_batch0_20261212/package'
TENSOR_MANIFEST = ROOT / 'runs/kaggle_batch0_finish_v3/upload_candidate/manifest.json'
B0_EVENTS = ROOT / 'runs/kaggle_batch0_finish_v2/b0_events.parquet'
TRAIN_CUTOFF_EPOCH = 1704067200  # 2024-01-01 Shanghai wall-clock; train <=2021 checked below
TRAIN_END_EPOCH = 1640995200     # 2022-01-01 Shanghai wall-clock (exclusive)

GATE_THRESHOLDS = {
    '2_future_perturbation_max_diff': 1e-6,
    '2b_suffix_perturbation_prefix_max_diff': 1e-6,
    '3_mirror_shape_max_diff': 1e-5,
    '3_mirror_dir_max_diff': 1e-5,
    '4_scale_max_diff': 1e-5,
    '5_anchor_max_abs_diff': 1e-5,
}


def load_model(weights_path, channels_count):
    model = EncoderWO04(channels_count)
    if str(weights_path).endswith('.safetensors'):
        from safetensors.torch import load_file
        state = load_file(str(weights_path))
    else:
        state = torch.load(weights_path, map_location='cpu')
    model.load_state_dict(state)
    return model.eval()


def encode(model, x, mask, batch=256):
    outs = []
    with torch.no_grad():
        for i in range(0, len(x), batch):
            z, _, _ = model(torch.tensor(np.asarray(x[i:i + batch], dtype='float32')),
                            torch.tensor(np.asarray(mask[i:i + batch], dtype=bool)))
            outs.append(z.numpy())
    return np.concatenate(outs)


def effective_rank(z):
    centered = z - z.mean(0)
    cov = np.cov(centered.T)
    eig = np.clip(np.linalg.eigvalsh(cov), 0, None)
    p = eig / max(eig.sum(), 1e-12)
    return float(np.exp(-(p * np.log(p + 1e-12)).sum()))


def synthetic_frame(n=520, seed=7):
    rng = np.random.default_rng(seed)
    steps = rng.normal(0, 1.0, n).cumsum()
    close = 100.0 + steps
    open_ = np.r_[close[0], close[:-1]] + rng.normal(0, 0.2, n)
    high = np.maximum(open_, close) + np.abs(rng.normal(0, 0.5, n))
    low = np.minimum(open_, close) - np.abs(rng.normal(0, 0.5, n))
    return pd.DataFrame({'open': open_, 'high': high, 'low': low, 'close': close})


def _window_z(model, frame, end, channels_count):
    x_all, m_all = channels(frame)
    x, m = window(x_all, m_all, end, 384)
    return encode(model, x[None, :, :channels_count], m[None, :, :channels_count])[0]


def future_perturbation_diff(model, channels_count, frame=None, end=430):
    """Perturb raw OHLC strictly after `end`; representation at end must not move."""
    frame = synthetic_frame() if frame is None else frame
    z0 = _window_z(model, frame, end, channels_count)
    perturbed = frame.copy()
    idx = np.arange(end + 1, min(end + 33, len(frame)))
    for col in ('open', 'high', 'low', 'close'):
        perturbed.loc[idx, col] = perturbed.loc[idx, col] * 3.0 + 500.0
    z1 = _window_z(model, perturbed, end, channels_count)
    return float(np.abs(z0 - z1).max())


def suffix_perturbation_prefix_diff(model, channels_count):
    """Fixed prefix + different suffixes: reconstruction prefix must be identical.

    Catches non-causal (bidirectional/right-padded) encoders that the
    endpoint-only check cannot see.
    """
    rng = np.random.default_rng(11)
    x = rng.standard_normal((2, 160, channels_count)).astype('float32')
    x[:, :, 4] = np.abs(x[:, :, 4])
    mask = np.ones_like(x, bool)
    x2 = x.copy()
    x2[:, 96:] = rng.standard_normal((2, 64, channels_count)).astype('float32') * 5
    x2[:, 96:, 4] = np.abs(x2[:, 96:, 4])
    with torch.no_grad():
        _, _, r1 = model(torch.tensor(x), torch.tensor(mask))
        _, _, r2 = model(torch.tensor(x2), torch.tensor(mask))
    return float((r1[:, :96] - r2[:, :96]).abs().max())


def scale_diff(model, channels_count, frame=None, end=430):
    """Raw OHLC x10 end-to-end: channels and representation must be invariant."""
    frame = synthetic_frame() if frame is None else frame
    scaled = frame.copy()
    for col in ('open', 'high', 'low', 'close'):
        scaled[col] = scaled[col] * 10.0
    x0, _ = channels(frame)
    x1, _ = channels(scaled)
    chan_diff = float(np.abs(x0[end - 383:end + 1] - x1[end - 383:end + 1]).max())
    z_diff = float(np.abs(_window_z(model, frame, end, channels_count)
                          - _window_z(model, scaled, end, channels_count)).max())
    return max(chan_diff, z_diff)


def mirror_diffs(model, channels_count, frame=None, end=430):
    frame = synthetic_frame() if frame is None else frame
    z = _window_z(model, frame, end, channels_count)
    zm = _window_z(model, mirror(frame), end, channels_count)
    return (float(np.abs(z[:SHAPE_DIM] - zm[:SHAPE_DIM]).max()),
            float(np.abs(z[SHAPE_DIM:] + zm[SHAPE_DIM:]).max()))


def evaluate_gates(checks, seeds_for_arm=None):
    """Hard gate evaluation. Returns (status, failures list)."""
    failures = []
    cutoff = checks.get('1_train_cutoff_epoch_exclusive')
    if not isinstance(cutoff, (int, float)) or cutoff > TRAIN_END_EPOCH:
        failures.append(f'1 cutoff unverified or >2021: {cutoff!r}')
    for key, limit in GATE_THRESHOLDS.items():
        value = checks.get(key)
        if not isinstance(value, (int, float)) or not np.isfinite(value) or value > limit:
            failures.append(f'{key}={value!r} exceeds {limit}')
    if checks.get('6_all_masked_finite') is not True:
        failures.append('6 all-masked input not finite')
    rank = checks.get('7_effective_rank_2022_shape')
    if not isinstance(rank, (int, float)) or rank < 45:
        failures.append(f'7 effective_rank={rank!r} below 45 (collapse)')
    if seeds_for_arm is not None and seeds_for_arm < 3:
        failures.append(f'8 seeds={seeds_for_arm} below 3')
    return ('FAIL' if failures else 'PASS'), failures


def verify_local_manifest(metrics_entry):
    """Hard local check: manifest boundary + fingerprint/count match metrics.
    Returns (ok, detail). Unknown/mismatched source -> not ok."""
    if not TENSOR_MANIFEST.exists():
        return False, 'local manifest missing'
    manifest = json.loads(TENSOR_MANIFEST.read_text())
    boundary = str(manifest.get('training_boundary', ''))
    if '2021-12-31' not in boundary:
        return False, f'manifest boundary not <=2021: {boundary!r}'
    files = manifest.get('files', [])
    if len(files) != 279:
        return False, f'manifest file count {len(files)} != 279'
    import hashlib as _h
    h = _h.sha256()
    for entry in sorted(files, key=lambda e: e['file']):
        h.update(entry['file'].encode())
        h.update(bytes.fromhex(entry['sha256']))
    manifest_fp = h.hexdigest()
    count = metrics_entry.get('input_npz_count')
    fp = metrics_entry.get('input_npz_fingerprint')
    if count != 279 or not fp:
        return False, f'metrics input count/fingerprint missing or wrong: {count!r}'
    if fp != manifest_fp:
        return False, 'input fingerprint mismatch vs local manifest (unknown source)'
    return True, f'manifest boundary ok; files=279; manifest_fp={manifest_fp[:16]}'


def audit_weights(weights_path, arm, seed, weights_dir):
    channels_count = 5 if arm == 'B2-P' else 33
    model = load_model(weights_path, channels_count)
    checks = {}
    metrics_path = Path(weights_dir) / 'training_metrics.json'
    checks['1_train_cutoff_epoch_exclusive'] = 'unverified: no training_metrics.json'
    if metrics_path.exists():
        metrics = json.loads(metrics_path.read_text())
        match = [m for m in metrics if m['arm'] == arm and m['seed'] == seed]
        if match:
            cutoff = match[0].get('train_cutoff_epoch_exclusive', 'missing')
            ok, detail = verify_local_manifest(match[0])
            checks['1_local_manifest_check'] = detail
            checks['1_train_cutoff_epoch_exclusive'] = cutoff if ok else f'manifest check failed: {detail}'
    checks['2_future_perturbation_max_diff'] = future_perturbation_diff(model, channels_count)
    checks['2b_suffix_perturbation_prefix_max_diff'] = suffix_perturbation_prefix_diff(
        model, channels_count)
    shape_diff, dir_diff = mirror_diffs(model, channels_count)
    checks['3_mirror_shape_max_diff'] = shape_diff
    checks['3_mirror_dir_max_diff'] = dir_diff
    checks['4_scale_max_diff'] = scale_diff(model, channels_count)
    anchor_path = Path(weights_dir) / f'{arm}_seed{seed}_anchors.npy'
    inputs_path = Path(weights_dir) / f'{arm}_seed{seed}_anchor_inputs.npz'
    if anchor_path.exists() and inputs_path.exists():
        anchors = np.load(anchor_path)
        inputs = np.load(inputs_path)
        local_z = encode(model, inputs['x'], inputs['mask'])
        checks['5_anchor_max_abs_diff'] = float(np.abs(anchors - local_z).max())
    else:
        checks['5_anchor_max_abs_diff'] = 'missing anchors'
    rng = np.random.default_rng(7)
    x = rng.standard_normal((16, 384, channels_count)).astype('float32')
    mask = np.ones_like(x, bool)
    z_masked = encode(model, np.zeros_like(x), np.zeros_like(mask))
    checks['6_all_masked_finite'] = bool(np.isfinite(z_masked).all())
    return model, checks


def atr14(frame):
    o, h, l, c = [frame[k].to_numpy(float) for k in ('open', 'high', 'low', 'close')]
    prev = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - prev), abs(l - prev)))
    return pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()


def barrier_label(frame, end, direction, horizon=16):
    """Foundation barrier definition: next_open entry, standard ATR14.

    Returns 1 (favourable first), 0 (adverse first; same-bar both counts
    adverse), or None (unresolved within horizon / insufficient future).
    Unresolved is excluded from training/evaluation, never labelled 0.
    """
    if end + 1 >= len(frame):
        return None
    atr = atr14(frame)[end]
    if not np.isfinite(atr) or atr <= 0:
        return None
    entry = float(frame.open.iloc[end + 1])
    high = frame.high.to_numpy(float)
    low = frame.low.to_numpy(float)
    for k in range(end + 1, min(end + 1 + horizon, len(frame))):
        fav = direction * ((high[k] if direction > 0 else low[k]) - entry)
        adv = direction * ((low[k] if direction > 0 else high[k]) - entry)
        if adv <= -1.0 * atr:
            return 0
        if fav >= 1.8 * atr:
            return 1
    return None


def downstream(model, channels_count):
    """Task1 direction AUC + Task2 barrier PR-AUC/BSS, by year; Task3 history-only kNN."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    events = pd.read_parquet(B0_EVENTS)
    frames, rows = {}, []
    for name, group in events.groupby('file'):
        frame = pd.read_parquet(OLD_PACKAGE / name)
        frame = frame[frame.close_ts < TRAIN_CUTOFF_EPOCH].reset_index(drop=True)
        frames[name] = (frame, *channels(frame))
        for _, row in group.iterrows():
            end = int(row['end'])
            # Task-1 cohort aligned with B0 baseline: end + 12 < len(frame).
            if end < 383 or end + 12 >= len(frame):
                continue
            rows.append((name, end, row['split'], int(row['label']), int(row['direction'])))
    xs, ms, meta = [], [], []
    for name, end, split, label, direction in rows:
        frame, x_all, m_all = frames[name]
        xs.append(x_all[end - 383:end + 1, :channels_count])
        ms.append(m_all[end - 383:end + 1, :channels_count])
        meta.append((split, label, barrier_label(frame, end, direction)))
    z = encode(model, np.stack(xs), np.stack(ms))
    meta = pd.DataFrame(meta, columns=['split', 'label', 'barrier'])
    results = {}
    for task, target in (('task1_direction', 'label'), ('task2_barrier', 'barrier')):
        resolved = meta[target].notna().to_numpy()
        train = (meta.split == 'train').to_numpy() & resolved
        y_train = meta.loc[train, target].astype(int).to_numpy()
        clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000))
        clf.fit(z[train], y_train)
        clim = float(y_train.mean())
        results[task] = {}
        for year in ('2022', '2023'):
            test = (meta.split == year).to_numpy() & resolved
            prob = clf.predict_proba(z[test])[:, 1]
            y = meta.loc[test, target].astype(int).to_numpy()
            brier = float(brier_score_loss(y, prob))
            brier_clim = float(brier_score_loss(y, np.full_like(prob, clim)))
            results[task][year] = {
                'n': int(test.sum()),
                'n_cohort': int((meta.split == year).sum()),
                'coverage': float(test.sum() / max((meta.split == year).sum(), 1)),
                'positive_rate': float(y.mean()),
                'auc': float(roc_auc_score(y, prob)) if len(set(y)) > 1 else None,
                'pr_auc': float(average_precision_score(y, prob)),
                'brier': brier,
                'brier_skill_score': float(1 - brier / brier_clim) if brier_clim > 0 else None,
            }
    results['effective_rank_2022_shape'] = effective_rank(z[meta.split == '2022', :SHAPE_DIM])
    # Task3 proxy: neighbours only from historical library (train split <=2021);
    # 2022/2023 queries never match future neighbours.
    lib = (meta.split == 'train').to_numpy()
    ze_lib = z[lib, :SHAPE_DIM]
    ze_lib = ze_lib / (np.linalg.norm(ze_lib, axis=1, keepdims=True) + 1e-9)
    lib_labels = meta.loc[lib, 'label'].to_numpy()
    agreement_by_year = {}
    for year in ('2022', '2023'):
        q = (meta.split == year).to_numpy()
        ze_q = z[q, :SHAPE_DIM]
        ze_q = ze_q / (np.linalg.norm(ze_q, axis=1, keepdims=True) + 1e-9)
        sims = ze_q @ ze_lib.T
        nn_idx = np.argpartition(-sims, 5, axis=1)[:, :5]
        agreement_by_year[year] = float(
            (lib_labels[nn_idx] == meta.loc[q, 'label'].to_numpy()[:, None]).mean())
    results['task3_proxy_knn_label_agreement'] = agreement_by_year
    results['task3_note'] = ('proxy only, history-only library (<=2021); hand-sample '
                             'same-family retrieval pending sample library export')
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights-dir', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    weights_dir = Path(args.weights_dir)
    paths = [p for p in sorted(weights_dir.glob('B*_seed*.*'))
             if p.suffix in ('.pt', '.safetensors')]
    seeds_per_arm = {}
    for p in paths:
        arm = p.stem.rsplit('_seed', 1)[0]
        seeds_per_arm[arm] = seeds_per_arm.get(arm, 0) + 1
    report, any_fail = {}, False
    for path in paths:
        arm, seed_part = path.stem.rsplit('_seed', 1)
        seed = int(seed_part)
        model, checks = audit_weights(path, arm, seed, weights_dir)
        channels_count = 5 if arm == 'B2-P' else 33
        checks['downstream'] = downstream(model, channels_count)
        checks['7_effective_rank_2022_shape'] = checks['downstream']['effective_rank_2022_shape']
        checks['8_seeds_for_arm'] = seeds_per_arm[arm]
        status, failures = evaluate_gates(checks, seeds_for_arm=seeds_per_arm[arm])
        checks['gate_status'] = status
        checks['gate_failures'] = failures
        any_fail = any_fail or status == 'FAIL'
        report[f'{arm}_seed{seed}'] = checks
        print(arm, seed, status, failures, flush=True)
    Path(args.out).write_text(json.dumps(report, indent=2))
    print('wrote', args.out)
    if any_fail or not paths:
        print('GATE FAIL', file=sys.stderr)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
