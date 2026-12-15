"""Batch 1 r4 local temporal process diagnostics (Task 3, <=2019 only, 0 cloud quota).

Read-only diagnostics for Batch 1->2 handoff adjudication. NEVER aborts scaling,
selects seeds, removes candidates, or alters the Holm90 denominator.

Implements:
- A' Real same-terminal-bar different-process pairing (<=2019, zero synthetic jumps)
- B' Real MA turning-order linear probe (<=2019, symbol-grouped holdout + shuffled-increment baseline)
- Cross-seed geometry precheck (fixed 4096 <=2019 rank windows, <=64D SVD >=99.9% var,
  Linear CKA, Top-20 kNN Jaccard, K=32 KMeans ARI, NMI vs symbol x timeframe)
"""
import argparse
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from sklearn.cluster import KMeans
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import adjusted_rand_score, balanced_accuracy_score, normalized_mutual_info_score, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import arm_worker_r4 as w
from .adapter_r4 import features89
from .common import OUT, ROOT, sha
from .preflight import TRAIN_CUTOFF, TRANSFER, read_source

MA_POOL = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
SLOPE_CH = {p: 5 + 3 * i + 1 for i, p in enumerate(MA_POOL)}
CORE_A_TRIPLETS = [(5, 10, 20), (10, 20, 35), (20, 35, 50)]
ALL_B_TRIPLETS = [(MA_POOL[i], MA_POOL[i + 1], MA_POOL[i + 2]) for i in range(len(MA_POOL) - 2)]
DIAG_SEED = 20261214


def load_private_mapping():
    priv = json.loads((OUT / 'private_local_r4/sensitive_mapping.json').read_text())['entries']
    meta = {}
    for npz_name, info in priv.items():
        stem = Path(info['source']).stem
        tf = stem.rsplit('_', 1)[-1]
        sym = info['symbol']
        assert sym not in TRANSFER, f'transfer symbol leaked: {sym}'
        meta[npz_name] = {'symbol': sym, 'timeframe': tf, 'sym_tf': f'{sym}|{tf}', 'source': info['source']}
    return meta


def confirmed_turn_pos(directed_slopes):
    """Vectorized latest confirmed turn u in [2, L-1] where d[u-2]<=0, d[u-1]>0, d[u]>0.
    directed_slopes: (N, L) array covering indices [start-2 .. end].
    Returns (N,) int32 index in [0, L-3] relative to start (or -1 if none).
    """
    d = np.asarray(directed_slopes)
    cond = (d[:, :-2] <= 0) & (d[:, 1:-1] > 0) & (d[:, 2:] > 0)  # shape (N, L-2)
    L_out = cond.shape[1]
    rev = cond[:, ::-1]
    has = rev.any(axis=1)
    idx_from_end = np.argmax(rev, axis=1)
    pos = np.where(has, (L_out - 1) - idx_from_end, -1).astype(np.int32)
    return pos


def load_verified_model(arm_dir, which, level, seed):
    arm_dir = Path(arm_dir)
    pt_path = arm_dir / f'{which}.pt'
    rec_path = arm_dir / f'{which}_receipt.json'
    rec = json.loads(rec_path.read_text())
    assert sha(pt_path) == rec['file_sha256'], f'hash mismatch: {pt_path}'
    assert rec['level'] == level and int(rec['seed']) == int(seed)
    model = w.Encoder(level)
    state = torch.load(pt_path, map_location='cpu', weights_only=True)
    model.load_state_dict(state, strict=True)
    assert w.tensor_receipt(model) == rec['tensors']
    model.eval()
    return model


def encode_pairs_from_store(model, store, pairs, level, batch=128):
    n = w.SLICES[level]
    out = []
    model.eval()
    with torch.no_grad():
        for i in range(0, len(pairs), batch):
            x, m = store.windows(pairs[i:i + batch])
            x = x[..., :n]
            m = m[..., :n]
            z = model(torch.from_numpy(x), torch.from_numpy(m))[0].cpu().numpy()
            out.append(z)
    return np.concatenate(out, axis=0)


def residualize_against_last_bar(z_even, x_last_std):
    """Remove linear residual dependence on terminal-bar 83ch vector via OLS."""
    X = np.hstack([np.ones((len(x_last_std), 1), dtype=np.float64), x_last_std.astype(np.float64)])
    Y = z_even.astype(np.float64)
    # Tiny ridge 1e-8 for exact numerical conditioning
    xtx = X.T @ X
    xtx[1:, 1:] += 1e-8 * np.eye(X.shape[1] - 1)
    beta = np.linalg.solve(xtx, X.T @ Y)
    return Y - X @ beta


def cosine_dist_pairs(Z, idx_i, idx_j):
    norms = np.linalg.norm(Z, axis=1, keepdims=True)
    U = Z / np.maximum(norms, 1e-12)
    return 1.0 - np.sum(U[idx_i] * U[idx_j], axis=1)


def distance_matched_win_rate(d_z_diff, d_last_diff, d_z_same, d_last_same):
    """Match each diff pair to nearest same pair in terminal-bar distance (sorted search)."""
    order = np.argsort(d_last_same)
    s_last = d_last_same[order]
    s_z = d_z_same[order]
    pos = np.searchsorted(s_last, d_last_diff)
    pos = np.clip(pos, 0, len(s_last) - 1)
    prev = np.clip(pos - 1, 0, len(s_last) - 1)
    choose_prev = np.abs(s_last[prev] - d_last_diff) < np.abs(s_last[pos] - d_last_diff)
    matched_idx = np.where(choose_prev, prev, pos)
    matched_same_z = s_z[matched_idx]
    wins = (d_z_diff > matched_same_z).astype(np.float64) + 0.5 * (d_z_diff == matched_same_z).astype(np.float64)
    return float(wins.mean()), float(np.mean(np.abs(d_last_diff - s_last[matched_idx])))


def run_diag_a_prime(store, meta, models_dict, pool_size=25000):
    """A' Real same-terminal-bar different-process pairing (<=2019, zero synthetic jumps)."""
    t0 = time.perf_counter()
    # Collect all <=2019 eligible W128 endpoints with all 83 channels valid across all 128 bars
    all_valid_pairs = []
    for fi, name in enumerate(store.files):
        ends = store.ends[fi]
        if len(ends) == 0:
            continue
        row_ok = store.m[fi].all(axis=1)
        bad_cs = np.r_[0, np.cumsum(~row_ok)]
        good = ends[(bad_cs[ends + 1] - bad_cs[ends - 127]) == 0]
        if len(good):
            all_valid_pairs.append(np.column_stack([np.full(len(good), fi, dtype=np.int64), good]))
    all_valid_pairs = np.vstack(all_valid_pairs)
    rng = np.random.default_rng(DIAG_SEED)
    chosen_idx = rng.choice(len(all_valid_pairs), size=min(pool_size, len(all_valid_pairs)), replace=False)
    pool_pairs = all_valid_pairs[chosen_idx]
    N = len(pool_pairs)

    # Extract terminal bar (t=127) 83ch and last 28 bars' MA slopes (t=100..127 -> indices 100..127)
    x_last = np.empty((N, 83), dtype=np.float32)
    sym_ids = np.empty(N, dtype=np.int32)
    unique_syms = sorted({meta[fn]['symbol'] for fn in store.files})
    sym_to_id = {s: i for i, s in enumerate(unique_syms)}
    file_sym_id = np.array([sym_to_id[meta[fn]['symbol']] for fn in store.files], dtype=np.int32)

    slope_cols = [SLOPE_CH[p] for p in (5, 10, 20, 35, 50)]
    slope_sub = np.empty((N, 28, len(slope_cols)), dtype=np.float32)  # bars t-27 .. t (indices 100..127)
    for idx, (fi, e) in enumerate(pool_pairs):
        x_last[idx] = store.x[fi][e, :83].astype(np.float32)
        slope_sub[idx] = store.x[fi][e - 27:e + 1, slope_cols].astype(np.float32)
        sym_ids[idx] = file_sym_id[fi]

    # Standardize terminal bar 83ch across pool
    mu = x_last.mean(axis=0, dtype=np.float64)
    sd = x_last.std(axis=0, dtype=np.float64)
    sd = np.where(sd > 1e-8, sd, 1.0)
    x_std = ((x_last - mu) / sd).astype(np.float32)
    x_unit = x_std / np.maximum(np.linalg.norm(x_std, axis=1, keepdims=True), 1e-12)

    # Estimate exact 1st-percentile cross-symbol terminal-bar cosine & Euclidean distance from 2M random cross-symbol pairs
    p_a = rng.integers(0, N, size=2_500_000)
    p_b = rng.integers(0, N, size=2_500_000)
    cross = sym_ids[p_a] != sym_ids[p_b]
    p_a, p_b = p_a[cross][:2_000_000], p_b[cross][:2_000_000]
    cos_sample = 1.0 - np.sum(x_unit[p_a] * x_unit[p_b], axis=1)
    thresh_cos_1pct = float(np.quantile(cos_sample, 0.01))
    euc_sample = np.linalg.norm(x_std[p_a] - x_std[p_b], axis=1)
    thresh_euc_1pct = float(np.quantile(euc_sample, 0.01))

    # For each core adjacent pair (p, q) with slow line r:
    # t-25..t-1 corresponds to bars 102..126 in W128 -> in slope_sub (bars 100..127), indices 2..26 (so d[u-2], d[u-1], d[u] uses 0..26, length 27!)
    col_map = {5: 0, 10: 1, 20: 2, 35: 3, 50: 4}
    pair_sets = {}
    needed_pool_indices = set()

    for (p_ma, q_ma, r_ma) in CORE_A_TRIPLETS:
        key = f'{p_ma}_{q_ma}'
        s_r = slope_sub[:, 27, col_map[r_ma]]  # terminal bar t=127
        nz = s_r != 0
        sgn = np.sign(s_r)[:, None]
        d_p = sgn * slope_sub[:, :27, col_map[p_ma]]  # bars t-27..t-1 -> confirmed turns in t-25..t-1 (25 bars)
        d_q = sgn * slope_sub[:, :27, col_map[q_ma]]
        tau_p = confirmed_turn_pos(d_p)
        tau_q = confirmed_turn_pos(d_q)
        ok = nz & (tau_p >= 0) & (tau_q >= 0)
        sel = np.flatnonzero(ok)
        is_seq = tau_p[sel] < tau_q[sel]  # True: sequential cascade (tau_p < tau_q), False: tau_p >= tau_q

        # Find all cross-symbol pairs within top 1% cosine distance on standardized terminal bar
        U_sel = x_unit[sel]
        S_sel = sym_ids[sel]
        K = len(sel)
        same_i, same_j, same_d = [], [], []
        diff_i, diff_j, diff_d = [], [], []
        block = 512
        for b0 in range(0, K, block):
            b1 = min(K, b0 + block)
            sim = U_sel[b0:b1] @ U_sel.T
            dist = 1.0 - sim
            # Keep upper triangle j > i, cross-symbol, dist <= thresh_cos_1pct
            rows, cols = np.where(dist <= thresh_cos_1pct)
            gi = rows + b0
            mask = (cols > gi) & (S_sel[gi] != S_sel[cols])
            gi, gj = gi[mask], cols[mask]
            if len(gi) == 0:
                continue
            dd = dist[rows[mask], cols[mask]]
            seq_i = is_seq[gi]
            seq_j = is_seq[gj]
            is_same_order = seq_i & seq_j
            is_diff_proc = seq_i ^ seq_j
            if is_same_order.any():
                same_i.append(sel[gi[is_same_order]])
                same_j.append(sel[gj[is_same_order]])
                same_d.append(dd[is_same_order])
            if is_diff_proc.any():
                diff_i.append(sel[gi[is_diff_proc]])
                diff_j.append(sel[gj[is_diff_proc]])
                diff_d.append(dd[is_diff_proc])

        same_i = np.concatenate(same_i) if same_i else np.empty(0, dtype=np.int64)
        same_j = np.concatenate(same_j) if same_j else np.empty(0, dtype=np.int64)
        same_d = np.concatenate(same_d) if same_d else np.empty(0, dtype=np.float32)
        diff_i = np.concatenate(diff_i) if diff_i else np.empty(0, dtype=np.int64)
        diff_j = np.concatenate(diff_j) if diff_j else np.empty(0, dtype=np.int64)
        diff_d = np.concatenate(diff_d) if diff_d else np.empty(0, dtype=np.float32)

        # Deterministic cap at 50,000 pairs per category if huge, for fast clean evaluation
        if len(same_i) > 50000:
            sub = rng.choice(len(same_i), 50000, replace=False)
            same_i, same_j, same_d = same_i[sub], same_j[sub], same_d[sub]
        if len(diff_i) > 50000:
            sub = rng.choice(len(diff_i), 50000, replace=False)
            diff_i, diff_j, diff_d = diff_i[sub], diff_j[sub], diff_d[sub]

        needed_pool_indices.update(same_i.tolist())
        needed_pool_indices.update(same_j.tolist())
        needed_pool_indices.update(diff_i.tolist())
        needed_pool_indices.update(diff_j.tolist())

        pair_sets[key] = {
            'triplet': [p_ma, q_ma, r_ma],
            'turning_windows': int(K),
            'seq_windows': int(is_seq.sum()),
            'nonseq_windows': int((~is_seq).sum()),
            'n_same_pairs': int(len(same_i)),
            'n_diff_pairs': int(len(diff_i)),
            'same_i': same_i, 'same_j': same_j, 'same_d': same_d,
            'diff_i': diff_i, 'diff_j': diff_j, 'diff_d': diff_d,
        }

    # Build compact index of all unique needed windows (plus extra pool windows for stable OLS residualization)
    # Include up to 8000 pool windows for residualization regression so OLS on 83 predictors has n/p ~ 100
    extra = rng.choice(N, size=min(8000, N), replace=False)
    needed_pool_indices.update(extra.tolist())
    unique_idx = np.array(sorted(needed_pool_indices), dtype=np.int64)
    pool_to_local = np.full(N, -1, dtype=np.int64)
    pool_to_local[unique_idx] = np.arange(len(unique_idx), dtype=np.int64)
    encode_pairs = pool_pairs[unique_idx]
    x_std_local = x_std[unique_idx]

    # Evaluate each model (init, pretrained, finetuned...)
    model_reports = {}
    for mkey, (model, lvl) in models_dict.items():
        Z_raw = encode_pairs_from_store(model, store, encode_pairs, lvl)
        Z_even = Z_raw[:, :112]
        Z_res = residualize_against_last_bar(Z_even, x_std_local)
        per_pair = {}
        all_dz_diff, all_dl_diff, all_dz_same, all_dl_same = [], [], [], []
        for pkey, ps in pair_sets.items():
            ns, nd = ps['n_same_pairs'], ps['n_diff_pairs']
            min_n = min(ns, nd)
            if min_n < 200:
                per_pair[pkey] = {
                    'status': 'INSUFFICIENT_PAIRS',
                    'n_same_pairs': ns,
                    'n_diff_pairs': nd,
                }
                continue
            si = pool_to_local[ps['same_i']]
            sj = pool_to_local[ps['same_j']]
            di = pool_to_local[ps['diff_i']]
            dj = pool_to_local[ps['diff_j']]
            dz_same = cosine_dist_pairs(Z_res, si, sj)
            dz_diff = cosine_dist_pairs(Z_res, di, dj)
            mw_win = float(roc_auc_score(
                np.concatenate([np.zeros(len(dz_same)), np.ones(len(dz_diff))]),
                np.concatenate([dz_same, dz_diff]),
            ))
            matched_win, mean_dlast_gap = distance_matched_win_rate(dz_diff, ps['diff_d'], dz_same, ps['same_d'])
            per_pair[pkey] = {
                'status': 'EVALUATED' if min_n >= 500 else 'LOW_COUNT_200_TO_499',
                'n_same_pairs': ns,
                'n_diff_pairs': nd,
                'matched_win_rate': matched_win,
                'mann_whitney_win_rate': mw_win,
                'mean_dz_diff': float(dz_diff.mean()),
                'mean_dz_same': float(dz_same.mean()),
                'mean_matched_dlast_gap': mean_dlast_gap,
            }
            all_dz_diff.append(dz_diff)
            all_dl_diff.append(ps['diff_d'])
            all_dz_same.append(dz_same)
            all_dl_same.append(ps['same_d'])

        if all_dz_diff:
            dz_d = np.concatenate(all_dz_diff)
            dl_d = np.concatenate(all_dl_diff)
            dz_s = np.concatenate(all_dz_same)
            dl_s = np.concatenate(all_dl_same)
            pooled_mw = float(roc_auc_score(
                np.concatenate([np.zeros(len(dz_s)), np.ones(len(dz_d))]),
                np.concatenate([dz_s, dz_d]),
            ))
            pooled_matched, pooled_gap = distance_matched_win_rate(dz_d, dl_d, dz_s, dl_s)
            pooled = {
                'status': 'EVALUATED' if min(len(dz_s), len(dz_d)) >= 500 else 'LOW_COUNT',
                'n_same_pairs': int(len(dz_s)),
                'n_diff_pairs': int(len(dz_d)),
                'matched_win_rate': pooled_matched,
                'mann_whitney_win_rate': pooled_mw,
                'mean_matched_dlast_gap': pooled_gap,
            }
        else:
            pooled = {'status': 'INSUFFICIENT_PAIRS'}
        model_reports[mkey] = {'per_pair': per_pair, 'pooled_core3': pooled}

    summary = {
        'status': 'COMPLETED',
        'seconds': round(time.perf_counter() - t0, 2),
        'seed': DIAG_SEED,
        'all83_valid_eligible_w128': int(len(all_valid_pairs)),
        'candidate_pool_size': int(N),
        'unique_encoded_windows': int(len(unique_idx)),
        'top1pct_cross_symbol_cos_threshold': thresh_cos_1pct,
        'top1pct_cross_symbol_euc_threshold': thresh_euc_1pct,
        'pair_pool_counts': {
            k: {fld: ps[fld] for fld in ('triplet', 'turning_windows', 'seq_windows', 'nonseq_windows', 'n_same_pairs', 'n_diff_pairs')}
            for k, ps in pair_sets.items()
        },
        'models': model_reports,
    }
    return summary


def group_probe_cv(X, y, symbols, n_splits=5):
    uniq = sorted(set(symbols))
    n_splits = min(n_splits, len(uniq))
    gkf = GroupKFold(n_splits=n_splits)
    preds = np.empty(len(y), dtype=np.int32)
    probs = np.empty(len(y), dtype=np.float64)
    for tr, te in gkf.split(X, y, groups=symbols):
        clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
        clf.fit(X[tr], y[tr])
        preds[te] = clf.predict(X[te])
        probs[te] = clf.predict_proba(X[te])[:, 1]
    return {
        'balanced_accuracy': float(balanced_accuracy_score(y, preds)),
        'auc': float(roc_auc_score(y, probs)),
        'preds': preds,
        'probs': probs,
    }


def symbol_bootstrap_delta_balacc(y, pred_cand, pred_base, symbols, draws=2000, seed=DIAG_SEED):
    uniq = np.array(sorted(set(symbols)))
    sym_idx = [np.flatnonzero(symbols == s) for s in uniq]
    rng = np.random.default_rng(seed)
    deltas = []
    n_sym = len(uniq)
    for _ in range(draws):
        chosen = rng.integers(0, n_sym, size=n_sym)
        ix = np.concatenate([sym_idx[c] for c in chosen])
        ys = y[ix]
        if ys.min() == ys.max():
            continue
        deltas.append(balanced_accuracy_score(ys, pred_cand[ix]) - balanced_accuracy_score(ys, pred_base[ix]))
    deltas = np.asarray(deltas, dtype=np.float64)
    obs = float(balanced_accuracy_score(y, pred_cand) - balanced_accuracy_score(y, pred_base))
    return {
        'observed_delta': obs,
        'ci_low': float(np.quantile(deltas, 0.025)),
        'ci_high': float(np.quantile(deltas, 0.975)),
        'valid_draws': int(len(deltas)),
    }


def extract_b_prime_events_from_series(x, m, ends, symbol, p_ma, q_ma, r_ma, min_gap=32):
    """Extract independent turning-order events for triplet (p, q, r) from one <=2019 series."""
    if len(ends) == 0:
        return []
    row_ok = m[:, :83].all(axis=1)
    bad_cs = np.r_[0, np.cumsum(~row_ok)]
    good = ends[(bad_cs[ends + 1] - bad_cs[ends - 127]) == 0]
    if len(good) == 0:
        return []
    cp, cq, cr = SLOPE_CH[p_ma], SLOPE_CH[q_ma], SLOPE_CH[r_ma]
    s_r = x[good, cr].astype(np.float32)
    nz = s_r != 0
    good = good[nz]
    s_r = s_r[nz]
    if len(good) == 0:
        return []

    # Past 32 bars [e-31 .. e], need u-2 >= e-33 -> slice length 34: [e-33 .. e]
    idx34 = good[:, None] - np.arange(33, -1, -1)[None, :]
    sgn = np.sign(s_r)[:, None]
    d_p = sgn * x[idx34, cp].astype(np.float32)
    d_q = sgn * x[idx34, cq].astype(np.float32)
    tau_p = confirmed_turn_pos(d_p)
    tau_q = confirmed_turn_pos(d_q)
    ok = (tau_p >= 0) & (tau_q >= 0) & (np.abs(tau_p - tau_q) >= 2)
    good = good[ok]
    tau_p = tau_p[ok]
    tau_q = tau_q[ok]
    sgn_ok = np.sign(s_r[ok]).astype(np.int8)

    kept = []
    last_e = -10 ** 9
    for e, tp, tq, sg in zip(good, tau_p, tau_q, sgn_ok):
        if int(e) - last_e >= min_gap:
            kept.append((int(e), int(tp < tq), int(sg), symbol))
            last_e = int(e)
    return kept


def window_stats_332(X):
    """Per-channel mean, std, min, max across 128 bars for 83ch -> 332D."""
    return np.concatenate([
        X.mean(axis=1),
        X.std(axis=1),
        X.min(axis=1),
        X.max(axis=1),
    ], axis=1).astype(np.float32)


def run_shuffled_lag_baseline(meta, models_dict, target_triplets):
    """Shuffled multiplicative log-return OHLC baseline strictly on <=2019 data."""
    rng = np.random.default_rng(DIAG_SEED + 77)
    # Pick 1 medium-length <=2019 source per symbol (e.g. 15m or 30m or 60m) across all 28 symbols
    by_sym = {}
    for npz_name, info in sorted(meta.items()):
        sym = info['symbol']
        tf = info['timeframe']
        pref = {'30m': 0, '60m': 1, '15m': 2, '10m': 3, '120m': 4}.get(tf, 9)
        if sym not in by_sym or pref < by_sym[sym][0]:
            by_sym[sym] = (pref, info['source'], tf)

    shuf_series = []
    for sym, (_, src_path, tf) in sorted(by_sym.items()):
        f = read_source(src_path)
        pre = (f.close_ts < TRAIN_CUTOFF) & (f.available_at < TRAIN_CUTOFF)
        f = f.loc[pre].reset_index(drop=True)
        if len(f) < 1000:
            continue
        o = f['open'].to_numpy(np.float64)
        h = f['high'].to_numpy(np.float64)
        l = f['low'].to_numpy(np.float64)
        c = f['close'].to_numpy(np.float64)
        if (l <= 0).any():
            continue
        # Multiplicative log-return bar tuples (strictly valid positive OHLC, zero serial correlation)
        gap = np.log(o[1:] / c[:-1])
        oc = np.log(c[1:] / o[1:])
        uw = np.log(np.maximum(h[1:], np.maximum(o[1:], c[1:])) / np.maximum(o[1:], c[1:]))
        lw = np.log(np.minimum(o[1:], c[1:]) / np.minimum(l[1:], np.minimum(o[1:], c[1:])))
        perm = rng.permutation(len(gap))
        c_new = np.empty_like(c)
        o_new = np.empty_like(o)
        h_new = np.empty_like(h)
        l_new = np.empty_like(l)
        c_new[0], o_new[0], h_new[0], l_new[0] = c[0], o[0], h[0], l[0]
        # Vectorized cumulative log-close reconstruction
        bar_log_ret = gap[perm] + oc[perm]
        log_c = np.log(c[0]) + np.r_[0.0, np.cumsum(bar_log_ret)]
        c_new = np.exp(log_c)
        o_new[1:] = c_new[:-1] * np.exp(gap[perm])
        top = np.maximum(o_new[1:], c_new[1:])
        bot = np.minimum(o_new[1:], c_new[1:])
        h_new[1:] = top * np.exp(uw[perm])
        l_new[1:] = bot * np.exp(-lw[perm])
        df_s = pd.DataFrame({'open': o_new, 'high': h_new, 'low': l_new, 'close': c_new})
        try:
            x, valid = features89(df_s)
        except Exception:
            continue
        ends = np.arange(605, len(df_s), 4, dtype=np.int64)
        shuf_series.append((sym, x[:, :83].astype(np.float32), valid[:, :83], ends))

    baseline_out = {}
    for (p_ma, q_ma, r_ma) in target_triplets:
        tkey = f'{p_ma}_{q_ma}_{r_ma}'
        ev_rows = []
        for si, (sym, x, valid, ends) in enumerate(shuf_series):
            for e, y_val, sg, sname in extract_b_prime_events_from_series(x, valid, ends, sym, p_ma, q_ma, r_ma, min_gap=32):
                ev_rows.append((si, e, y_val, sg, sname))
        if not ev_rows:
            baseline_out[tkey] = {'status': 'INSUFFICIENT_EVENTS', 'n_total': 0}
            continue
        y = np.array([r[2] for r in ev_rows], dtype=np.int32)
        n_pos, n_neg = int((y == 1).sum()), int((y == 0).sum())
        if min(n_pos, n_neg) < 100:
            baseline_out[tkey] = {'status': 'INSUFFICIENT_EVENTS', 'n_total': len(y), 'n_pos': n_pos, 'n_neg': n_neg, 'seq_rate': float(y.mean())}
            continue
        if len(ev_rows) > 6000:
            sub = rng.choice(len(ev_rows), 6000, replace=False)
            ev_rows = [ev_rows[i] for i in sorted(sub)]
            y = np.array([r[2] for r in ev_rows], dtype=np.int32)
        syms = np.array([r[4] for r in ev_rows])
        sgns = np.array([r[3] for r in ev_rows], dtype=np.float32)
        X_win = np.stack([shuf_series[r[0]][1][r[1] - 127:r[1] + 1] for r in ev_rows])
        M_win = np.stack([shuf_series[r[0]][2][r[1] - 127:r[1] + 1] for r in ev_rows])
        X_last = X_win[:, 127, :]
        X_stat = window_stats_332(X_win)
        res = {
            'status': 'EVALUATED',
            'n_total': int(len(y)),
            'n_pos': int((y == 1).sum()),
            'n_neg': int((y == 0).sum()),
            'seq_rate': float(y.mean()),
            'last_bar_83ch': {k: v for k, v in group_probe_cv(X_last, y, syms).items() if k in ('balanced_accuracy', 'auc')},
            'window_stats_332d': {k: v for k, v in group_probe_cv(X_stat, y, syms).items() if k in ('balanced_accuracy', 'auc')},
        }
        # Also evaluate representative models on shuffled random walk
        rep_keys = [k for k in ('init_M3_s17', 'pre_M3_s17', 'ft_M3_B2_s17', 'pre_M1_s17', 'pre_M0_s17') if k in models_dict]
        for mkey in rep_keys:
            model, lvl = models_dict[mkey]
            n = w.SLICES[lvl]
            zs = []
            with torch.no_grad():
                for i in range(0, len(X_win), 128):
                    z = model(torch.from_numpy(X_win[i:i + 128, :, :n]), torch.from_numpy(M_win[i:i + 128, :, :n]))[0].cpu().numpy()
                    zs.append(z)
            Z = np.concatenate(zs, axis=0)
            Z_al = np.concatenate([Z[:, :112], sgns[:, None] * Z[:, 112:]], axis=1)
            res[mkey] = {k: v for k, v in group_probe_cv(Z_al, y, syms).items() if k in ('balanced_accuracy', 'auc')}
        baseline_out[tkey] = res
    return {'n_shuffled_series': len(shuf_series), 'triplets': baseline_out}


def run_diag_b_prime(store, meta, models_dict, max_events_per_triplet=8000):
    """B' Real MA turning-order linear probe (<=2019, symbol-grouped holdout)."""
    t0 = time.perf_counter()
    rng = np.random.default_rng(DIAG_SEED + 1)
    triplet_results = {}
    evaluated_triplets = []

    for (p_ma, q_ma, r_ma) in ALL_B_TRIPLETS:
        tkey = f'{p_ma}_{q_ma}_{r_ma}'
        rows = []
        for fi, fn in enumerate(store.files):
            sym = meta[fn]['symbol']
            evs = extract_b_prime_events_from_series(store.x[fi], store.m[fi], store.ends[fi], sym, p_ma, q_ma, r_ma, min_gap=32)
            for e, y_val, sg, sname in evs:
                rows.append((fi, e, y_val, sg, sname))

        y_all = np.array([r[2] for r in rows], dtype=np.int32) if rows else np.empty(0, dtype=np.int32)
        n_pos_all = int((y_all == 1).sum())
        n_neg_all = int((y_all == 0).sum())
        if min(n_pos_all, n_neg_all) < 100:
            triplet_results[tkey] = {
                'status': 'INSUFFICIENT_EVENTS',
                'triplet': [p_ma, q_ma, r_ma],
                'n_total_available': int(len(rows)),
                'n_pos_available': n_pos_all,
                'n_neg_available': n_neg_all,
            }
            continue

        evaluated_triplets.append((p_ma, q_ma, r_ma))
        if len(rows) > max_events_per_triplet:
            sub = sorted(rng.choice(len(rows), max_events_per_triplet, replace=False).tolist())
            rows_used = [rows[i] for i in sub]
        else:
            rows_used = rows

        pairs = np.array([(r[0], r[1]) for r in rows_used], dtype=np.int64)
        y = np.array([r[2] for r in rows_used], dtype=np.int32)
        sgns = np.array([r[3] for r in rows_used], dtype=np.float32)
        syms = np.array([r[4] for r in rows_used])

        # Load windows in batches for 332D stats and last bar
        X_last = np.empty((len(pairs), 83), dtype=np.float32)
        X_stat = np.empty((len(pairs), 332), dtype=np.float32)
        for i in range(0, len(pairs), 512):
            xw, _ = store.windows(pairs[i:i + 512])
            X_last[i:i + len(xw)] = xw[:, 127, :83]
            X_stat[i:i + len(xw)] = window_stats_332(xw[:, :, :83])

        res_last = group_probe_cv(X_last, y, syms)
        res_stat = group_probe_cv(X_stat, y, syms)

        entry = {
            'status': 'EVALUATED',
            'triplet': [p_ma, q_ma, r_ma],
            'n_total_available': int(len(rows)),
            'n_pos_available': n_pos_all,
            'n_neg_available': n_neg_all,
            'n_used': int(len(y)),
            'n_pos': int((y == 1).sum()),
            'n_neg': int((y == 0).sum()),
            'seq_rate': float(y.mean()),
            'n_symbols': int(len(set(syms))),
            'features': {
                '1_last_bar_83ch': {'balanced_accuracy': res_last['balanced_accuracy'], 'auc': res_last['auc']},
                '2_window_stats_332d': {
                    'balanced_accuracy': res_stat['balanced_accuracy'],
                    'auc': res_stat['auc'],
                    'delta_vs_last_bar': symbol_bootstrap_delta_balacc(y, res_stat['preds'], res_last['preds'], syms),
                },
            },
        }
        for mkey, (model, lvl) in models_dict.items():
            Z = encode_pairs_from_store(model, store, pairs, lvl)
            Z_al = np.concatenate([Z[:, :112], sgns[:, None] * Z[:, 112:]], axis=1)
            Z_ev = Z[:, :112]
            r_al = group_probe_cv(Z_al, y, syms)
            r_ev = group_probe_cv(Z_ev, y, syms)
            entry['features'][mkey] = {
                'balanced_accuracy': r_al['balanced_accuracy'],
                'auc': r_al['auc'],
                'even_only_balanced_accuracy': r_ev['balanced_accuracy'],
                'even_only_auc': r_ev['auc'],
                'delta_vs_last_bar': symbol_bootstrap_delta_balacc(y, r_al['preds'], res_last['preds'], syms),
            }
        triplet_results[tkey] = entry

    shuf_baseline = run_shuffled_lag_baseline(meta, models_dict, evaluated_triplets)
    return {
        'status': 'COMPLETED',
        'seconds': round(time.perf_counter() - t0, 2),
        'seed': DIAG_SEED,
        'triplets': triplet_results,
        'shuffled_mechanical_lag_baseline': shuf_baseline,
    }


def svd_project_64(Z_even, var_thresh=0.999, max_dim=64):
    """Center and orthogonally project Z_even (4096 x 112) to <=64D capturing >=99.9% variance."""
    Xc = Z_even.astype(np.float64) - Z_even.mean(axis=0, dtype=np.float64)
    U, S, Vt = np.linalg.svd(Xc, full_matrices=False)
    var = S ** 2
    cumvar = np.cumsum(var) / np.sum(var)
    k_need = int(np.searchsorted(cumvar, var_thresh) + 1)
    k = min(max_dim, k_need, len(S))
    proj = Xc @ Vt[:k].T
    # Cross-check on 80/20 split of <=2019 rank windows
    n_tr = int(0.8 * len(Xc))
    mu_tr = Z_even[:n_tr].mean(axis=0, dtype=np.float64)
    _, S_tr, Vt_tr = np.linalg.svd(Z_even[:n_tr].astype(np.float64) - mu_tr, full_matrices=False)
    X_val = Z_even[n_tr:].astype(np.float64) - mu_tr
    rec_val = (X_val @ Vt_tr[:k].T) @ Vt_tr[:k]
    val_var_explained = float(1.0 - np.sum((X_val - rec_val) ** 2) / np.sum(X_val ** 2))
    return proj, {
        'dim': int(k),
        'explained_variance': float(cumvar[k - 1]),
        'train80_val20_explained_variance': val_var_explained,
    }


def linear_cka(X, Y):
    Xc = X - X.mean(axis=0)
    Yc = Y - Y.mean(axis=0)
    hsic = np.linalg.norm(Xc.T @ Yc, 'fro') ** 2
    norm_x = np.linalg.norm(Xc.T @ Xc, 'fro')
    norm_y = np.linalg.norm(Yc.T @ Yc, 'fro')
    return float(hsic / max(norm_x * norm_y, 1e-12))


def topk_knn_indices(X, k=20):
    U = X / np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-12)
    sim = U @ U.T
    np.fill_diagonal(sim, -np.inf)
    # argpartition top k
    idx = np.argpartition(-sim, kth=k, axis=1)[:, :k]
    return idx


def knn_jaccard_stats(idx_a, idx_b):
    """Per-point top-20 Jaccard AND mutual-kNN neighbor Jaccard."""
    n, k = idx_a.shape
    jacc = np.empty(n, dtype=np.float64)
    for i in range(n):
        sa = set(idx_a[i].tolist())
        sb = set(idx_b[i].tolist())
        jacc[i] = len(sa & sb) / len(sa | sb)
    # Mutual kNN adjacency edge Jaccard
    def mutual_edges(idx):
        neigh = [set(row.tolist()) for row in idx]
        edges = set()
        for i, ns in enumerate(neigh):
            for j in ns:
                if i < j and i in neigh[j]:
                    edges.add((i, j))
        return edges
    ea = mutual_edges(idx_a)
    eb = mutual_edges(idx_b)
    mut_jacc = float(len(ea & eb) / max(len(ea | eb), 1))
    return {
        'per_window_top20_jaccard_median': float(np.median(jacc)),
        'per_window_top20_jaccard_mean': float(np.mean(jacc)),
        'mutual_knn20_edge_jaccard': mut_jacc,
        'mutual_edges_a': len(ea),
        'mutual_edges_b': len(eb),
    }


def run_cross_seed_geometry(arm_dirs_by_level, meta):
    """Cross-seed geometry precheck on frozen 4096 <=2019 rank windows (Task 3 / Batch 2 Gates 3-4)."""
    t0 = time.perf_counter()
    pkg_files = sorted(p.name for p in (OUT / 'upload_candidate_r4').glob('*.npz'))
    rank_pairs = np.load(OUT / 'rank4096_index.npy', allow_pickle=False)
    sym_tf_labels = np.array([meta[pkg_files[int(fi)]]['sym_tf'] for fi, _ in rank_pairs])
    sym_labels = np.array([meta[pkg_files[int(fi)]]['symbol'] for fi, _ in rank_pairs])
    tf_labels = np.array([meta[pkg_files[int(fi)]]['timeframe'] for fi, _ in rank_pairs])

    results = {}
    for level, seed_map in arm_dirs_by_level.items():
        if set(seed_map.keys()) != {17, 43, 89}:
            results[level] = {'status': 'INCOMPLETE_SEEDS', 'present_seeds': sorted(seed_map.keys())}
            continue
        projs = {}
        svd_info = {}
        knns = {}
        km_labels = {}
        nmi_sym_tf = {}
        nmi_sym = {}
        nmi_tf = {}
        odd_ranks = {}
        even_ranks = {}

        for sd in (17, 43, 89):
            ad = Path(seed_map[sd])
            rp = np.load(ad / 'rank_index.npy', allow_pickle=False)
            assert np.array_equal(rp, rank_pairs), f'rank_index mismatch for {level} seed {sd}'
            z = np.load(ad / 'rank_raw.npy', allow_pickle=False)
            even_ranks[str(sd)] = w.effective_rank(z)
            odd_ranks[str(sd)] = w.effective_rank_slice(z, 112, 128)
            proj, sinfo = svd_project_64(z[:, :112], var_thresh=0.999, max_dim=64)
            projs[sd] = proj
            svd_info[str(sd)] = sinfo
            knns[sd] = topk_knn_indices(proj, k=20)

            U = proj / np.maximum(np.linalg.norm(proj, axis=1, keepdims=True), 1e-12)
            km = KMeans(n_clusters=32, n_init=10, random_state=DIAG_SEED).fit(U)
            km_labels[sd] = km.labels_
            nmi_sym_tf[str(sd)] = float(normalized_mutual_info_score(km.labels_, sym_tf_labels))
            nmi_sym[str(sd)] = float(normalized_mutual_info_score(km.labels_, sym_labels))
            nmi_tf[str(sd)] = float(normalized_mutual_info_score(km.labels_, tf_labels))

        pair_metrics = {}
        ckas, jaccs, mut_jaccs, aris = [], [], [], []
        for s1, s2 in [(17, 43), (17, 89), (43, 89)]:
            pkey = f'{s1}_vs_{s2}'
            cka = linear_cka(projs[s1], projs[s2])
            js = knn_jaccard_stats(knns[s1], knns[s2])
            ari = float(adjusted_rand_score(km_labels[s1], km_labels[s2]))
            pair_metrics[pkey] = {'linear_cka': cka, 'knn20': js, 'kmeans32_ari': ari}
            ckas.append(cka)
            jaccs.append(js['per_window_top20_jaccard_median'])
            mut_jaccs.append(js['mutual_knn20_edge_jaccard'])
            aris.append(ari)

        results[level] = {
            'status': 'COMPLETED',
            'seeds': [17, 43, 89],
            'even_rank_112d': even_ranks,
            'odd_rank_16d': odd_ranks,
            'svd_projection': svd_info,
            'pairwise': pair_metrics,
            'summary': {
                'linear_cka_median': float(np.median(ckas)),
                'linear_cka_min': float(np.min(ckas)),
                'top20_jaccard_median_of_medians': float(np.median(jaccs)),
                'mutual_knn20_edge_jaccard_median': float(np.median(mut_jaccs)),
                'kmeans32_ari_median': float(np.median(aris)),
                'nmi_symbol_x_timeframe_median': float(np.median(list(nmi_sym_tf.values()))),
                'nmi_symbol_x_timeframe_per_seed': nmi_sym_tf,
                'nmi_symbol_per_seed': nmi_sym,
                'nmi_timeframe_per_seed': nmi_tf,
            },
        }
    return {
        'status': 'COMPLETED',
        'seconds': round(time.perf_counter() - t0, 2),
        'rank_windows': int(len(rank_pairs)),
        'unique_sym_tf': int(len(set(sym_tf_labels))),
        'levels': results,
    }


def discover_pretrained_arm_dirs():
    """Map level -> {seed: arm_download_dir} across first arm and paired sessions."""
    found = {'M0': {}, 'M1': {}, 'M3': {}}
    first_dir = OUT / 'first_arm_download/batch1-r4-m3-b2-seed17'
    if (first_dir / 'pretrained.pt').exists():
        found['M3'][17] = first_dir
    paired_root = OUT / 'paired_sessions'
    if paired_root.exists():
        for res_path in sorted(paired_root.glob('session*_a*/session_result.json')):
            res = json.loads(res_path.read_text())
            if res.get('status') != 'PASS_SESSION_COMPLETE':
                continue
            for arm_id, ainfo in res.get('arm_results', {}).items():
                if ainfo.get('status') != 'PASS_ARM_AUDIT_1_TO_7':
                    continue
                d = ROOT / ainfo['download_dir']
                met = json.loads((d / 'training_metrics.json').read_text())
                found[met['level']][int(met['seed'])] = d
    return found


def discover_finetuned_models():
    """Map label -> (model, level) for completed finetuned arms if present."""
    out = {}
    ft_root = OUT / 'finetune_r4'
    if not ft_root.exists():
        return out
    for lvl in ('M3', 'M1', 'M0'):
        for arm_type in ('B2', 'B1'):
            for sd in (17, 43, 89):
                d = ft_root / f'{lvl}_{arm_type}_seed{sd}'
                pt = d / 'finetuned.pt'
                rec_p = d / 'finetuned_receipt.json'
                if pt.exists() and rec_p.exists():
                    model = w.Encoder(lvl)
                    state = torch.load(pt, map_location='cpu', weights_only=True)
                    model.load_state_dict(state, strict=True)
                    rec = json.loads(rec_p.read_text())
                    assert sha(pt) == rec['file_sha256'] and w.tensor_receipt(model) == rec['tensors']
                    model.eval()
                    out[f'ft_{lvl}_{arm_type}_s{sd}'] = (model, lvl)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--mode', choices=['temporal', 'geometry', 'all'], default='all')
    p.add_argument('--include-finetuned', action='store_true')
    p.add_argument('--threads', type=int, default=4)
    p.add_argument('--max-events-per-triplet', type=int, default=4000)
    p.add_argument('--output', type=Path, default=OUT / 'temporal_diagnostics_r4.json')
    args = p.parse_args()

    torch.set_num_threads(args.threads)
    meta = load_private_mapping()
    arm_dirs = discover_pretrained_arm_dirs()
    out = {'mode': args.mode, 'threads': args.threads, 'max_events_per_triplet': args.max_events_per_triplet, 'discovered_pretrained_arms': {k: {str(sk): str(v.relative_to(ROOT)) for sk, v in d.items()} for k, d in arm_dirs.items()}}

    if args.mode in ('temporal', 'all'):
        gen = json.loads((OUT / 'first_arm_generation_v2.json').read_text())
        store = w.Store(OUT / 'upload_candidate_r4', 'M3', gen['config']['expected_dataset_fingerprint'])
        models = {}
        # Include all 9 pretrained arms + matched inits + representative fine-tuned contrasts
        for lvl in ('M3', 'M1', 'M0'):
            for sd in sorted(arm_dirs[lvl]):
                ad = arm_dirs[lvl][sd]
                if lvl == 'M3' or sd == 17:
                    models[f'init_{lvl}_s{sd}'] = (load_verified_model(ad, 'init', lvl, sd), lvl)
                models[f'pre_{lvl}_s{sd}'] = (load_verified_model(ad, 'pretrained', lvl, sd), lvl)
        if args.include_finetuned:
            ft_models = discover_finetuned_models()
            for k in ('ft_M3_B2_s17', 'ft_M3_B2_s43', 'ft_M3_B2_s89', 'ft_M3_B1_s17', 'ft_M1_B2_s17', 'ft_M0_B2_s17'):
                if k in ft_models:
                    models[k] = ft_models[k]
        print(json.dumps({'phase': 'start_A_prime', 'n_models': len(models)}), flush=True)
        out['diag_A_prime'] = run_diag_a_prime(store, meta, models, pool_size=25000)
        print(json.dumps({'phase': 'done_A_prime', 'seconds': out['diag_A_prime']['seconds']}), flush=True)
        print(json.dumps({'phase': 'start_B_prime', 'n_models': len(models)}), flush=True)
        out['diag_B_prime'] = run_diag_b_prime(store, meta, models, max_events_per_triplet=args.max_events_per_triplet)
        print(json.dumps({'phase': 'done_B_prime', 'seconds': out['diag_B_prime']['seconds']}), flush=True)

    if args.mode in ('geometry', 'all'):
        print(json.dumps({'phase': 'start_geometry'}), flush=True)
        out['cross_seed_geometry'] = run_cross_seed_geometry(arm_dirs, meta)
        print(json.dumps({'phase': 'done_geometry', 'seconds': out['cross_seed_geometry']['seconds']}), flush=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'saved': str(args.output), 'status': 'DONE', 'keys': list(out.keys())}, indent=2), flush=True)


if __name__ == '__main__':
    main()
