"""Data-contract investigation: schema summary + 33ch->89ch roundtrip derivability.
Read-only wrt existing artifacts. Writes only summary.json in this dir."""
import json, time
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
OUT = ROOT / 'runs/data_contract_investigation_20261213'
import sys
sys.path.insert(0, str(ROOT))
from quant_lib.self_learner.kaggle_seq.dataset import channels, MA_POOL, mirror
from quant_lib.self_learner.kaggle_seq.foundation_v1.ablation import bank, assemble, CHANNELS, SparseGate
from quant_lib.self_learner.kaggle_seq.foundation_v2.adapter import features89, contract
import torch

TRAIN_END = 1640995200
summary = {}

# ---- 1. uploaded tensor schema summary (local copy of upload_candidate) ----
cand = ROOT / 'runs/kaggle_batch0_finish_v3/upload_candidate'
files = sorted(cand.glob('*.npz'))
rows_list, ends_total, keys_set, dtypes = [], 0, set(), {}
feat_bytes = 0
for p in files:
    with np.load(p, allow_pickle=False) as d:
        keys_set.add(tuple(sorted(d.files)))
        for k in d.files:
            dtypes[k] = str(d[k].dtype)
        rows_list.append(d['features'].shape[0])
        assert d['features'].shape[1] == 33 and int(d['feature_count']) == 33
        ends_total += len(d['window_ends'])
    feat_bytes += p.stat().st_size
rows = np.array(rows_list)
summary['tensor_schema'] = {
    'files': len(files), 'keys': [list(k) for k in keys_set], 'dtypes': dtypes,
    'channels': 33, 'total_rows': int(rows.sum()),
    'rows_min': int(rows.min()), 'rows_median': float(np.median(rows)),
    'rows_max': int(rows.max()), 'window_ends_total': int(ends_total),
    'npz_bytes_total': int(feat_bytes),
    'raw_fp16_bytes_rows_x_33x2': int(rows.sum() * 33 * 2),
    'compression_ratio_npz_over_raw': feat_bytes / (rows.sum() * 33 * 2),
}

# uploaded 33ch layout indices
# 0-4 price; then per MA: distance, slope, [curvature if p in subset]
SUBSET = (5, 10, 20, 35, 60, 120)
idx = {}
i = 5
for p in MA_POOL:
    idx[(p, 'distance')] = i; idx[(p, 'slope')] = i + 1; i += 2
    if p in SUBSET:
        idx[(p, 'curvature_uploaded')] = i; i += 1
assert i == 33

def derive89(x33):
    """Best-effort derivation of bank89 from uploaded 33ch (asinh space in/out).
    x33: float array (n,33) asinh channels (already fp16-rounded if from tensor)."""
    n = len(x33)
    raw = np.sinh(x33.astype(np.float64))
    dist = {p: raw[:, idx[(p, 'distance')]] for p in MA_POOL}
    slope = {p: raw[:, idx[(p, 'slope')]] for p in MA_POOL}
    # M1 state (asinh space)
    state = np.zeros((n, 11, 3))
    curv_raw = {}
    # ATR ratio recovery: w=u_{t-1}/atr_t = 3*dist3_raw - 2*return_raw;
    # r=atr_{t-1}/atr_t = w/return_{t-1}. Exact in exact arithmetic.
    ret = raw[:, 0]; d3 = dist[3]
    w = 3 * d3 - 2 * ret
    r = np.ones(n)
    ok = np.abs(w) > 1e-12
    r[1:] = np.where(ok[1:] & (np.abs(ret[:-1]) > 1e-12), w[1:] / np.where(np.abs(ret[:-1]) > 1e-12, ret[:-1], 1.0), 1.0)
    r = np.clip(r, 0.2, 5.0)
    for j, p in enumerate(MA_POOL):
        prev_slope = np.r_[0.0, slope[p][:-1]]
        curv_raw[p] = p * (slope[p] - prev_slope * r)
        state[:, j, 0] = x33[:, idx[(p, 'distance')]]
        state[:, j, 1] = x33[:, idx[(p, 'slope')]]
        state[:, j, 2] = np.arcsinh(curv_raw[p])
    blocks = {'M0': x33[:, :5].astype(np.float32), 'M1': state.reshape(n, -1).astype(np.float32)}
    # M2
    pairs = []
    for a, b in zip(MA_POOL[:-1], MA_POOL[1:]):
        gap = dist[b] - dist[a]              # (ma_a-ma_b)/atr exact
        vel = np.sqrt(a * b) * (gap - np.r_[0.0, gap[:-1]] * r)  # exact given atr ratio r
        pairs.extend([np.arcsinh(gap), np.arcsinh(vel), np.arcsinh(np.abs(gap))])
    blocks['M2'] = np.stack(pairs, -1).astype(np.float32)
    # M3 roles from raw dist/slope (exact scores modulo fp16), tie rule smallest idx
    periods = np.array(MA_POOL) / 600
    draw = np.stack([dist[p] for p in MA_POOL], 1)
    sraw = np.stack([slope[p] for p in MA_POOL], 1)
    scores = [np.abs(sraw), -np.abs(draw), periods[None] * np.abs(sraw) / (1 + np.abs(draw))]
    roles = []
    for score in scores:
        best = np.max(score, -1, keepdims=True)
        tied = np.isclose(score, best, atol=1e-9, rtol=1e-9)
        sel = np.argmax(tied, -1)
        chosen = state[np.arange(n), sel]
        roles.append(np.c_[chosen, periods[sel], np.r_[0, np.diff(sel)] / 10])
    blocks['M3'] = np.concatenate(roles, -1).astype(np.float32)
    # M4 untrained gate (equal init, same as bank default)
    valid = np.isfinite(state)
    gate = SparseGate()
    with torch.no_grad():
        g, _, _ = gate(torch.tensor(state.astype(np.float32)), torch.tensor(valid))
    blocks['M4'] = g.numpy()
    return np.concatenate([blocks[k] for k in ('M0', 'M1', 'M2', 'M3', 'M4')], -1)

# ---- 2. roundtrip on real sequences (<=2021 only) ----
pkg = ROOT / 'runs/kaggle_batch0_20261212/package'
aligned = ROOT / 'runs/kaggle_batch0_finish_v3/aligned'
# pick diverse timeframes; names stay local, only timeframe reported
picks = []
for tf in ('5m', '60m', '240m', '1d'):
    c = sorted(p for p in pkg.glob(f'*_{tf}.parquet') if 'windows' not in p.name)
    if c: picks.append((tf, max(c, key=lambda p: p.stat().st_size)))
for tf in ('2d', '4d'):
    c = sorted(aligned.glob(f'*_{tf}.parquet'))
    if c: picks.append((tf, max(c, key=lambda p: p.stat().st_size)))

group_bounds = {'M0': (0, 5), 'M1_distance': None, 'M1_slope': None, 'M1_curvature': None,
                'M2_gap': None, 'M2_velocity': None, 'M2_opening': None,
                'M3': (68, 83), 'M4': (83, 89)}
def group_cols():
    g = {'M0': list(range(0, 5)),
         'M1_distance': [5 + 3 * j for j in range(11)],
         'M1_slope': [5 + 3 * j + 1 for j in range(11)],
         'M1_curvature': [5 + 3 * j + 2 for j in range(11)],
         'M2_gap': [38 + 3 * j for j in range(10)],
         'M2_velocity': [38 + 3 * j + 1 for j in range(10)],
         'M2_opening': [38 + 3 * j + 2 for j in range(10)],
         'M3_state': [68 + 5 * r + k for r in range(3) for k in range(3)],
         'M3_period_transition': [68 + 5 * r + k for r in range(3) for k in (3, 4)],
         'M4': list(range(83, 89))}
    return g
GROUPS = group_cols()

per_seq = []
agg = {src: {g: [] for g in GROUPS} for src in ('fp16', 'fp32')}
role_mismatch = {'fp16': 0, 'fp32': 0, 'rows': 0}
mirror_dev = []
t_bank = t_derive = 0.0
for tf, path in picks:
    f = pd.read_parquet(path)
    f = f[f.close_ts < TRAIN_END].reset_index(drop=True)
    t0 = time.perf_counter(); direct, dmask = features89(f); t_bank += time.perf_counter() - t0
    x33, m33 = channels(f)
    for src, xx in (('fp32', x33), ('fp16', x33.astype('float16').astype('float32'))):
        t0 = time.perf_counter(); der = derive89(xx); t_derive += time.perf_counter() - t0
        valid_rows = dmask.all(-1)
        diff = np.abs(der - direct)
        for g, cols in GROUPS.items():
            agg[src][g].append(diff[np.ix_(valid_rows, cols)].ravel())
        # role transition columns encode selected index diff; compare period_ratio cols
        for r in range(3):
            col = 68 + 5 * r + 3
            role_mismatch[src] += int((np.abs(der[valid_rows, col] - direct[valid_rows, col]) > 1e-6).sum())
    role_mismatch['rows'] += int(dmask.all(-1).sum())
    # mirror parity of derived: derive from mirrored frame's 33ch, compare vs mirror89(direct)
    fm = mirror(f)
    xm, _ = channels(fm)
    der_m = derive89(xm.astype('float16').astype('float32'))
    c = contract(); perm, par = c['permutation'], np.array(c['parity'])
    expect = direct[:, perm] * par
    valid_rows = dmask.all(-1)
    mirror_dev.append(np.abs(der_m[valid_rows] - expect[valid_rows]).ravel())
    per_seq.append({'timeframe': tf, 'rows': int(len(f)), 'valid_rows': int(valid_rows.sum())})

def stats(arrs):
    a = np.concatenate(arrs) if arrs else np.array([0.0])
    return {'max': float(a.max()), 'p99': float(np.quantile(a, 0.99)),
            'p50': float(np.quantile(a, 0.5)), 'frac_gt_1e-3': float((a > 1e-3).mean()),
            'frac_gt_1e-2': float((a > 1e-2).mean())}

summary['roundtrip'] = {
    'sequences': per_seq,
    'deviation_asinh_space': {src: {g: stats(agg[src][g]) for g in GROUPS} for src in agg},
    'role_selection_mismatch_rows': role_mismatch,
    'mirror_parity_deviation_derived_fp16': stats(mirror_dev),
    'timing_local_M1_cpu': {'bank89_direct_total_s': t_bank, 'derive89_total_s': t_derive,
                            'total_rows': int(sum(s['rows'] for s in per_seq))},
}

# ---- 3. volume estimates ----
total_rows = summary['tensor_schema']['total_rows']
comp = summary['tensor_schema']['compression_ratio_npz_over_raw']
def vol(ch, dtype_bytes):
    raw = total_rows * ch * dtype_bytes
    return {'raw_bytes': int(raw), 'est_compressed_bytes_at_current_ratio': int(raw * comp)}
summary['volume_estimates'] = {
    'assumption': 'full-sequence per-bar channels like current package (not window-expanded); same compression ratio as current 33ch fp16 package',
    'full89_fp16': vol(89, 2), 'full89_fp32': vol(89, 4),
    'delta21_curvature11_plus_velocity10_fp16': vol(21, 2),
    'delta56_new_channels_beyond33_fp16': vol(56, 2),
    'window_expanded_W128_fp16_for_reference': {'raw_bytes': int(986803 * 128 * 89 * 2)},
    'files_if_same_organization': 279,
}
(OUT / 'summary.json').write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
