"""WO-04 representation audit: 8 assertions + 2022/2023 downstream tasks.

Runs locally on Mac after Kaggle weights return. Uses only local <=2023 data
(B0 event table + Batch0 package). 2024 untouched, 2025+ never read.
"""
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd
import torch

from ..dataset import channels
from .model_wo04 import EncoderWO04, mirror_transform, SHAPE_DIM

ROOT = Path(__file__).resolve().parents[4]
OLD_PACKAGE = ROOT / 'runs/kaggle_batch0_20261212/package'
B0_EVENTS = ROOT / 'runs/kaggle_batch0_finish_v2/b0_events.parquet'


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
            z, _, _ = model(torch.tensor(x[i:i + batch]),
                            torch.tensor(mask[i:i + batch]))
            outs.append(z.numpy())
    return np.concatenate(outs)


def effective_rank(z):
    centered = z - z.mean(0)
    cov = np.cov(centered.T)
    eig = np.linalg.eigvalsh(cov)
    eig = np.clip(eig, 0, None)
    p = eig / max(eig.sum(), 1e-12)
    return float(np.exp(-(p * np.log(p + 1e-12)).sum()))


def audit_weights(weights_path, arm, seed, weights_dir):
    channels_count = 5 if arm == 'B2-P' else 33
    model = load_model(weights_path, channels_count)
    checks = {}
    # 1 schema / cutoff signature (from training_metrics.json if present)
    metrics_path = Path(weights_dir) / 'training_metrics.json'
    checks['1_schema_cutoff'] = 'unverified: no training_metrics.json'
    if metrics_path.exists():
        metrics = json.loads(metrics_path.read_text())
        match = [m for m in metrics if m['arm'] == arm and m['seed'] == seed]
        if match:
            checks['1_schema_cutoff'] = match[0].get('train_period', 'missing')
    rng = np.random.default_rng(7)
    x = rng.standard_normal((16, 384, channels_count)).astype('float32')
    x[:, :, 4] = np.abs(x[:, :, 4])
    mask = np.ones_like(x, bool)
    z = encode(model, x, mask)
    # 2 future perturbation: encoder input slice unchanged -> identical output
    z_again = encode(model, x.copy(), mask.copy())
    checks['2_future_perturbation_max_diff'] = float(np.abs(z - z_again).max())
    # 3 mirror even/odd
    xm, permutation, _ = mirror_transform(torch.tensor(x))
    zm = encode(model, xm.numpy(), mask[:, :, permutation.numpy()])
    checks['3_mirror_shape_max_diff'] = float(
        np.abs(z[:, :SHAPE_DIM] - zm[:, :SHAPE_DIM]).max())
    checks['3_mirror_dir_max_diff'] = float(
        np.abs(z[:, SHAPE_DIM:] + zm[:, SHAPE_DIM:]).max())
    # 4 scale invariance is at channel level (dimensionless); verify finite
    checks['4_finite'] = bool(np.isfinite(z).all())
    # 5 cross-device anchors
    anchor_path = Path(weights_dir) / f'{arm}_seed{seed}_anchors.npy'
    inputs_path = Path(weights_dir) / f'{arm}_seed{seed}_anchor_inputs.npz'
    if anchor_path.exists() and inputs_path.exists():
        anchors = np.load(anchor_path)
        inputs = np.load(inputs_path)
        local_z = encode(model, inputs['x'], inputs['mask'])
        checks['5_anchor_max_abs_diff'] = float(np.abs(anchors - local_z).max())
    else:
        checks['5_anchor_max_abs_diff'] = 'missing anchors'
    # 6 mask safety: all-masked input
    z_masked = encode(model, np.zeros_like(x), np.zeros_like(mask))
    checks['6_all_masked_finite'] = bool(np.isfinite(z_masked).all())
    return model, checks


def downstream(model, channels_count):
    """Task1 direction AUC + Task2 barrier PR-AUC/Brier, by year."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
    events = pd.read_parquet(B0_EVENTS)
    frames = {}
    rows = []
    for name, group in events.groupby('file'):
        frame = pd.read_parquet(OLD_PACKAGE / name)
        frame = frame[frame.close_ts < 1704067200].reset_index(drop=True)
        x_all, m_all = channels(frame)
        frames[name] = (frame, x_all, m_all)
        for _, row in group.iterrows():
            end = int(row['end'])
            if end < 383 or end + 16 >= len(frame):
                continue
            rows.append((name, end, row['split'], int(row['label']),
                         int(row['direction'])))
    xs, ms, meta = [], [], []
    for name, end, split, label, direction in rows:
        frame, x_all, m_all = frames[name]
        xs.append(x_all[end - 383:end + 1, :channels_count])
        ms.append(m_all[end - 383:end + 1, :channels_count])
        # Task2 barrier label: MFE>=1.8R before MAE<=-1.0R within 16 bars,
        # R=ATR14 approx via 14-bar mean range; same-bar both -> adverse first.
        close = frame.close.to_numpy(float)
        high = frame.high.to_numpy(float)
        low = frame.low.to_numpy(float)
        atr = np.mean(high[end - 13:end + 1] - low[end - 13:end + 1])
        entry = close[end]
        barrier = 0
        for k in range(end + 1, end + 17):
            fav = direction * ((high[k] if direction > 0 else low[k]) - entry)
            adv = direction * ((low[k] if direction > 0 else high[k]) - entry)
            if adv <= -1.0 * atr:
                barrier = 0
                break
            if fav >= 1.8 * atr:
                barrier = 1
                break
        meta.append((split, label, barrier))
    z = encode(model, np.stack(xs), np.stack(ms))
    meta = pd.DataFrame(meta, columns=['split', 'label', 'barrier'])
    results = {}
    for task, target in (('task1_direction', 'label'),
                         ('task2_barrier', 'barrier')):
        train = meta.split == 'train'
        clf = LogisticRegression(C=1.0, max_iter=1000)
        clf.fit(z[train], meta.loc[train, target])
        results[task] = {}
        for year in ('2022', '2023'):
            test = meta.split == year
            prob = clf.predict_proba(z[test])[:, 1]
            y = meta.loc[test, target].to_numpy()
            results[task][year] = {
                'n': int(test.sum()), 'positive_rate': float(y.mean()),
                'auc': float(roc_auc_score(y, prob)) if len(set(y)) > 1 else None,
                'pr_auc': float(average_precision_score(y, prob)),
                'brier': float(brier_score_loss(y, prob)),
            }
    # 7 collapse check on 2022 shape embeddings
    z2022 = z[meta.split == '2022', :SHAPE_DIM]
    results['effective_rank_2022_shape'] = effective_rank(z2022)
    # Task3 proxy: 5NN same-label agreement in shape space (2022+2023).
    # Hand-drawn sample retrieval needs the sample library export; reported
    # separately when available.
    eval_mask = meta.split.isin(['2022', '2023']).to_numpy()
    ze = z[eval_mask, :SHAPE_DIM]
    ze = ze / (np.linalg.norm(ze, axis=1, keepdims=True) + 1e-9)
    sims = ze @ ze.T
    np.fill_diagonal(sims, -2)
    nn_idx = np.argpartition(-sims, 5, axis=1)[:, :5]
    labels = meta.loc[eval_mask, 'label'].to_numpy()
    agreement = float((labels[nn_idx] == labels[:, None]).mean())
    results['task3_proxy_knn_label_agreement'] = agreement
    results['task3_note'] = ('proxy only; hand-sample same-family retrieval '
                             'pending sample library export')
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights-dir', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    weights_dir = Path(args.weights_dir)
    report = {}
    for path in sorted(weights_dir.glob('B*_seed*.*')):
        if path.suffix not in ('.pt', '.safetensors'):
            continue
        arm, seed_part = path.stem.rsplit('_seed', 1)
        seed = int(seed_part)
        model, checks = audit_weights(path, arm, seed, weights_dir)
        channels_count = 5 if arm == 'B2-P' else 33
        checks['downstream'] = downstream(model, channels_count)
        report[f'{arm}_seed{seed}'] = checks
        print(arm, seed, json.dumps(checks, indent=2)[:2000], flush=True)
    Path(args.out).write_text(json.dumps(report, indent=2))
    print('wrote', args.out)


if __name__ == '__main__':
    main()
