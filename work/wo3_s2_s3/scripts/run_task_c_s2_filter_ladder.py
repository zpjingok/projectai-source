#!/usr/bin/env python3
"""WO-3 Task C (S2): 12-Ticket Entry Filter Ladder, Inner-OOF Warmed-Up `W = 200`
Causal Rolling Quantile Gate, and `S2-Exp-Seq` 64-Frame Sequence Probes (`M_S2 = 12`).

BLIND ISOLATION LOCK (Gate W3-4):
This script trains, calibrates, and evaluates entry filters ONLY using frozen `E0`
(`META["net_2t_r"]`) and pure barrier/realized labels (`y_garbage`, `y_fattail_barrier`,
`y_fattail_realized`). It is physically forbidden from importing, opening, or referencing
any candidate exit module or prediction file.

Strictly implements `WO-3-S2-S3-20261225` Section 4:
1. Primary training domain `role == "TRAIN"` & `is_non_overlapping_primary == 1` across
   `Core5 + D3_NearMiss` (`64,373` global primary rows), primary weight `w_cand2_tag_equal_cluster_inv`
   (Ticket #4 uses `w_cand3_sqrt_dampened`).
2. In-fold zero-leakage preprocessing:
   - Linear models expand 10 `pair_*_state` nominal cols -> 30 physical polarity binary indicators;
   - Ticket #3 `L1_ElasticNet_SAS48_Dual` locks exact 60 cols (`ENGINEERED_48_COLS` + `ma10/20/60`
     `z_vel, z_curv, z_close, l_act`);
   - Ticket #8 `L2_EqualRankBlend_L1L2` fits empirical Gaussian rank CDF strictly on `TRAIN`
     Inner 2-Fold Whole-Cluster OOF scores (zero GBDT In-Sample skew, zero test peeking);
   - Ticket #10 `Seq2_Conv1D_PlusTab_Dual` fits stacking fusion head strictly on `TRAIN`
     Inner 3-Fold Whole-Cluster OOF logits of `(Seq1, L1_ElasticNet_SAS48_Dual, L2_ShallowGBDT_Dual)`.
3. 17 independent `(strategy_tag, tf)` strata (including `(WTA-Onset_ZC3T_Slope, 5m)`) `W = 200`
   strict `< t` causal rolling quantile calibration at unique primary operating point `p = 65%`,
   using 100% `TRAIN` Inner 2-Fold Whole-Cluster OOF scores for `2016` warmup and `< 50` cold-start.
4. Statutory 15-ticket unified BH-FDR (`q_15 <= 0.05`, joined with `D0` 3 tickets; `q_12` co-disclosed)
   5-gate verification on BOTH `ALL_PRIMARY_GE4_TICKS` (`58,846`) and `MAIN_LOW_FRICTION_LE_025R`
   (`56,071`), plus `Run48_D3_All` standalone breakdown, `P-H05 / S-E2_2L3L` High-Purity Benchmark
   audit, `NearMiss` rescue audit, `M1` SSL adjudication, and unique `F_best` lock.
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import math
import os
import resource
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

for _k in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[_k] = "1"

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.special import expit, logit, ndtri
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
import torch
import torch.nn as nn

torch.set_num_threads(1)

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[3]
WO2_ROOT = REPO_ROOT / "work" / "wo2_s05_s1"
WO3_ROOT = REPO_ROOT / "work" / "wo3_s2_s3"

for _p in (
    str(SCRIPTS_DIR),
    str(REPO_ROOT),
    str(REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"),
    str(WO2_ROOT / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (  # noqa: E402
    FORBIDDEN_SYMBOLS_T5,
    PRE20_CUTOFF_TS,
)
from s1_feature_kernel import ALL_197_FEATURE_COLS  # noqa: E402
from run_task_b_s1_pool import compute_neff_w10  # noqa: E402
from step0_preflight_lock import SAS48_DUAL_60_COLS  # noqa: E402
from wo3_s2_common import (  # noqa: E402
    InFoldLinearPreprocessor,
    apply_hash_tiebreaker,
    bh_fdr_adjust_with_total_m,
    calibrate_all_17_strata_cv4_purged,
    calibrate_all_17_strata_rolling_wf,
    expand_linear_feature_matrix,
    fit_binary_elasticnet_logit,
    fit_binary_l2_logit,
    make_inner_whole_cluster_folds,
    normalize_fold_weights,
    predict_pos_prob,
    whole_cluster_paired_bootstrap_filter_delta,
)

S2_MODEL_SEED = 2026122603
S2_BOOT_SEED = 2026122604
S2_B0_SEED = 2026122600
S2_BOOT_REPS = 2000

ZERO_TICKET_BASELINES: Tuple[str, ...] = (
    "B0_Random_Stratum",
    "M0_Stratum_Friction",
)

CANDIDATE_12_MODELS: Tuple[str, ...] = (
    "L1_Logit_L2_Dual",
    "L1_Logit_L2_AntiGarb",
    "L1_ElasticNet_SAS48_Dual",
    "L1_Logit_L2_Dual_W3",
    "L2_ShallowGBDT_Dual",
    "L2_ShallowGBDT_AntiGarb",
    "L2_ShallowGBDT_RealizedDual",
    "L2_EqualRankBlend_L1L2",
    "Seq1_Conv1D_TrajOnly_Dual",
    "Seq2_Conv1D_PlusTab_Dual",
    "Seq3_TimeShuffle_Placebo",
    "Seq4_CausalArcLen_Dual",
)

TABULAR_8_MODELS: Tuple[str, ...] = CANDIDATE_12_MODELS[:8]
SEQ_4_MODELS: Tuple[str, ...] = CANDIDATE_12_MODELS[8:]
ALL_14_EVAL_MODELS: Tuple[str, ...] = ZERO_TICKET_BASELINES + CANDIDATE_12_MODELS

MAJOR_4_SEATS: Tuple[str, ...] = (
    "U3-Wave_Tiered",
    "WTA-Onset_ZC3T_Slope",
    "F-SB1_StepBE",
    "Run48_D3_All",
)


def _peak_rss_mb() -> float:
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return round(raw / (1024.0 * 1024.0), 2)
    return round(raw / 1024.0, 2)


def _sha256_file(fp: Path) -> str:
    h = hashlib.sha256()
    with fp.open("rb") as f:
        while True:
            blk = f.read(4 * 1024 * 1024)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()


def _safe_logit(p: np.ndarray) -> np.ndarray:
    return logit(np.clip(np.asarray(p, dtype=np.float64), 1e-5, 1.0 - 1e-5))


# ---------------------------------------------------------------------------
# Zero-Leakage Empirical Gaussian Rank Mapper (`L2_EqualRankBlend_L1L2`)
# ---------------------------------------------------------------------------


def empirical_gaussian_rank_from_reference(ref_inner_oof: np.ndarray, eval_scores: np.ndarray) -> np.ndarray:
    """Map `eval_scores` to standard normal quantiles `Phi^-1(Rank(x))` strictly against `ref_inner_oof`."""
    ref_s = np.sort(np.asarray(ref_inner_oof, dtype=np.float64))
    m = float(ref_s.size)
    if m == 0.0:
        return np.zeros_like(eval_scores, dtype=np.float64)
    ev = np.asarray(eval_scores, dtype=np.float64)
    lo = np.searchsorted(ref_s, ev, side="left").astype(np.float64)
    hi = np.searchsorted(ref_s, ev, side="right").astype(np.float64)
    u = np.clip((0.5 * (lo + hi) + 0.5) / (m + 1.0), 1e-4, 1.0 - 1e-4)
    return ndtri(u).astype(np.float64)


# ---------------------------------------------------------------------------
# Level 3 Sequence Primitives: Time-Shuffle Placebo & Memo 45 Causal Arc-Length
# ---------------------------------------------------------------------------


def build_deterministic_time_shuffled_seq64(
    seq64: np.ndarray,
    valid_len_64: np.ndarray,
    sample_hash_ids: Sequence[str],
    base_seed: int = S2_MODEL_SEED,
) -> np.ndarray:
    """Deterministically shuffle valid prefix frames `[64 - vlen_i .. 63]` per sample (`Seq3_TimeShuffle_Placebo`)."""
    n = seq64.shape[0]
    out = seq64.copy()
    for i in range(n):
        vl = int(valid_len_64[i])
        if vl <= 1:
            continue
        start = 64 - vl
        h_int = int(str(sample_hash_ids[i])[:12], 16)
        rng_i = np.random.default_rng((int(base_seed) ^ h_int) & 0xFFFFFFFFFFFFFFFF)
        perm = rng_i.permutation(vl)
        out[i, start:64, :] = seq64[i, start + perm, :]
    return out


def extract_memo45_causal_arclen_features(
    seq64: np.ndarray,
    valid_len_64: np.ndarray,
) -> np.ndarray:
    """Memo 45 causal arc-length resampling (`[N, 64, 6] -> [N, 32, 6]` -> `100` geometric tangent/curvature cols).

    Cumulative dimensionless arc length on valid frames `[64 - vlen .. 63]`:
      `L(tau) = sum_{u <= tau} (|Delta c_u| + 0.1 * range_u)`
    Purely sample-internal over `<= t` frames; zero cross-sample statistics!
    """
    n = seq64.shape[0]
    grid32 = np.linspace(0.0, 1.0, 32, dtype=np.float64)
    traj32 = np.zeros((n, 32, 6), dtype=np.float32)
    kinematics = np.zeros((n, 4), dtype=np.float32)

    for i in range(n):
        vl = max(1, min(64, int(valid_len_64[i])))
        seg = seq64[i, 64 - vl : 64, :].astype(np.float64)
        if vl == 1:
            traj32[i, :, :] = seg[0:1, :].astype(np.float32)
            kinematics[i] = (0.0, 0.0, 1.0, 1.0)
            continue

        dc = np.abs(np.diff(seg[:, 0], prepend=seg[0, 0]))
        dc[0] = 0.0
        rng_b = np.maximum(seg[:, 1], 0.0)
        ds = dc + 0.1 * rng_b
        ds[0] = 0.0
        ds[1:] = np.maximum(ds[1:], 1e-6)
        cum_l = np.cumsum(ds)
        l_tot = float(cum_l[-1])
        l_norm = cum_l / max(l_tot, 1e-9)

        for ch in range(6):
            traj32[i, :, ch] = np.interp(grid32, l_norm, seg[:, ch]).astype(np.float32)

        net_disp = abs(float(seg[-1, 0] - seg[0, 0]))
        arc_eff = net_disp / max(l_tot, 1e-6)
        mid_idx = vl // 2
        l_first = float(cum_l[mid_idx]) / max(1, mid_idx)
        l_second = float(l_tot - cum_l[mid_idx]) / max(1, vl - 1 - mid_idx)
        speed_accel = l_second / max(l_first, 1e-4)
        rng_end = float(np.mean(rng_b[-min(4, vl) :]))
        rng_prev = float(np.mean(rng_b[: max(1, vl - 4)]))
        rng_comp = rng_end / max(rng_prev, 1e-4)
        kinematics[i] = (
            np.float32(l_tot),
            np.float32(arc_eff),
            np.float32(np.clip(speed_accel, 0.0, 20.0)),
            np.float32(np.clip(rng_comp, 0.0, 20.0)),
        )

    # Multi-scale tangents (5 scales x 6 ch = 30), curvatures (4 scales x 6 ch = 24),
    # progress checkpoints (7 checkpoints x 6 ch = 42), plus 4 global arc kinematics = 100 features
    tangents = [
        (traj32[:, 31, :] - traj32[:, 31 - step, :]) / float(step)
        for step in (2, 4, 8, 16, 31)
    ]  # 5 x [N, 6]
    curvatures = [
        traj32[:, 31, :] - 2.0 * traj32[:, mid, :] + traj32[:, lo, :]
        for (lo, mid) in ((0, 15), (15, 23), (23, 27), (27, 29))
    ]  # 4 x [N, 6]
    checkpoints = [traj32[:, g_i, :] for g_i in (0, 8, 16, 24, 28, 30, 31)]  # 7 x [N, 6]

    feat_100 = np.hstack(tangents + curvatures + checkpoints + [kinematics]).astype(np.float32)
    assert feat_100.shape == (n, 100)
    return feat_100


# ---------------------------------------------------------------------------
# Level 3 PyTorch Pure-CPU Causal Dilated 1D-CNN (`<= 15k` params)
# ---------------------------------------------------------------------------


class CausalDilatedConv1DDualNet(nn.Module):
    """Section 4.1 #9 pure-CPU causal dilated 1D-CNN (`1,890 <= 15,000` parameters).

    Channels: `6 -> 16 [k=5, d=1] -> 16 [k=5, d=3]` -> full-window mean + last-8-frame mean
    + last-frame diff (`frame[-1] - frame[-8]`) = `48`-dim trajectory representation -> linear dual head.
    """

    def __init__(self) -> None:
        super().__init__()
        self.pad1 = (5 - 1) * 1
        self.conv1 = nn.Conv1d(6, 16, kernel_size=5, dilation=1)
        self.pad2 = (5 - 1) * 3
        self.conv2 = nn.Conv1d(16, 16, kernel_size=5, dilation=3)
        self.act = nn.GELU()
        self.head = nn.Linear(48, 2)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: [B, 6, 64]
        h = self.act(self.conv1(nn.functional.pad(x, (self.pad1, 0))))
        h = self.act(self.conv2(nn.functional.pad(h, (self.pad2, 0))))
        p_mean = h.mean(dim=-1)
        p_last8 = h[:, :, -8:].mean(dim=-1)
        p_diff = h[:, :, -1] - h[:, :, -8]
        rep48 = torch.cat([p_mean, p_last8, p_diff], dim=-1)
        return self.head(rep48)


def fit_predict_seq_conv1d_dual(
    seq_tr: np.ndarray,
    y_garb_tr: np.ndarray,
    y_fat_tr: np.ndarray,
    w_tr: np.ndarray,
    seq_eval_list: Sequence[np.ndarray],
    *,
    seed: int = S2_MODEL_SEED,
    epochs: int = 8,
    batch_size: int = 1024,
    lr: float = 3e-3,
    weight_decay: float = 1e-2,
) -> List[Tuple[np.ndarray, np.ndarray]]:
    """Train `CausalDilatedConv1DDualNet` strictly on CPU with in-fold channel z-score standardization.

    Returns `[(prob_garb, prob_fat), ...]` for each array in `seq_eval_list`.
    """
    torch.set_num_threads(1)
    torch.manual_seed(int(seed))
    rng = np.random.default_rng(int(seed))

    # In-fold channel mean/std [1, 1, 6] strictly from `seq_tr`
    ch_mean = np.mean(seq_tr, axis=(0, 1), keepdims=True, dtype=np.float64).astype(np.float32)
    ch_std = np.std(seq_tr, axis=(0, 1), keepdims=True, dtype=np.float64).astype(np.float32)
    ch_inv = np.where(ch_std > 1e-8, 1.0 / ch_std, 0.0).astype(np.float32)

    def _prep_tensor(arr: np.ndarray) -> torch.Tensor:
        # [M, 64, 6] -> z-score clip [-8, 8] -> transpose [M, 6, 64]
        z = np.clip((arr.astype(np.float32, copy=False) - ch_mean) * ch_inv, -8.0, 8.0)
        z_ch = np.ascontiguousarray(np.transpose(z, (0, 2, 1)))
        return torch.from_numpy(z_ch)

    X_t = _prep_tensor(seq_tr)
    n_tr = X_t.shape[0]
    y_mat = np.column_stack([y_garb_tr, y_fat_tr]).astype(np.float32)
    Y_t = torch.from_numpy(y_mat)
    w_norm = normalize_fold_weights(w_tr).astype(np.float32)
    W_t = torch.from_numpy(w_norm[:, None])

    net = CausalDilatedConv1DDualNet()
    n_params = sum(p.numel() for p in net.parameters())
    if n_params > 15000:
        raise RuntimeError(f"SEQ1_PARAM_CAP_EXCEEDED:{n_params}>15000")

    opt = torch.optim.AdamW(net.parameters(), lr=float(lr), weight_decay=float(weight_decay))
    net.train()
    for _ep in range(int(epochs)):
        perm = rng.permutation(n_tr)
        for lo in range(0, n_tr, int(batch_size)):
            b_idx = perm[lo : lo + int(batch_size)]
            xb = X_t[b_idx]
            yb = Y_t[b_idx]
            wb = W_t[b_idx]
            opt.zero_grad()
            logits = net(xb)
            loss = (nn.functional.binary_cross_entropy_with_logits(logits, yb, reduction="none") * wb).mean()
            loss.backward()
            opt.step()

    net.eval()
    results: List[Tuple[np.ndarray, np.ndarray]] = []
    with torch.no_grad():
        for ev_arr in seq_eval_list:
            if ev_arr.shape[0] == 0:
                results.append((np.empty(0, dtype=np.float64), np.empty(0, dtype=np.float64)))
                continue
            n_ev = ev_arr.shape[0]
            pg_out = np.empty(n_ev, dtype=np.float64)
            pf_out = np.empty(n_ev, dtype=np.float64)
            for lo in range(0, n_ev, 2048):
                hi = min(n_ev, lo + 2048)
                x_ev = _prep_tensor(ev_arr[lo:hi])
                probs = torch.sigmoid(net(x_ev)).numpy().astype(np.float64)
                pg_out[lo:hi] = probs[:, 0]
                pf_out[lo:hi] = probs[:, 1]
            results.append((pg_out, pf_out))

    del X_t, Y_t, W_t, net, opt
    return results


# ---------------------------------------------------------------------------
# Shallow Histogram GBDT Helper
# ---------------------------------------------------------------------------


def fit_shallow_hist_gbdt(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    w_tr: np.ndarray,
    *,
    seed: int = S2_MODEL_SEED,
) -> HistGradientBoostingClassifier:
    w_norm = normalize_fold_weights(w_tr)
    clf = HistGradientBoostingClassifier(
        loss="log_loss",
        max_depth=3,
        max_leaf_nodes=8,
        min_samples_leaf=250,
        learning_rate=0.05,
        max_iter=120,
        l2_regularization=10.0,
        early_stopping=False,
        random_state=int(seed),
    )
    clf.fit(X_tr, np.asarray(y_tr, dtype=np.int32), sample_weight=w_norm)
    return clf


# ---------------------------------------------------------------------------
# Per-Outer-Fold Worker (Executed Across Single-Thread CPU Workers on Shared Mmap)
# ---------------------------------------------------------------------------


def _execute_single_outer_fold_worker(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Fit all 12 candidate models + Inner 2-Fold & Inner 3-Fold Whole-Cluster OOF for ONE outer fold."""
    for _k in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ[_k] = "1"
    torch.set_num_threads(1)

    t0 = time.perf_counter()
    fold_key = str(payload["fold_key"])
    mmap_dir = Path(str(payload["mmap_dir"]))

    # Attach read-only memory-mapped feature arrays (shared OS page cache across workers -> low RSS!)
    X_217 = np.load(mmap_dir / "X_217.npy", mmap_mode="r")
    X_60 = np.load(mmap_dir / "X_60.npy", mmap_mode="r")
    X_arc100 = np.load(mmap_dir / "X_arc100.npy", mmap_mode="r")
    seq64_clean = np.load(mmap_dir / "seq64_clean.npy", mmap_mode="r")
    seq64_shuf = np.load(mmap_dir / "seq64_shuf.npy", mmap_mode="r")

    tr_idx = np.asarray(payload["tr_idx"], dtype=np.int64)
    n_c5_tr = int(payload["n_c5_tr"])
    te_idx = np.asarray(payload["te_idx"], dtype=np.int64)
    bn_idx = np.asarray(payload["bn_idx"], dtype=np.int64)
    nm_eval_idx = np.asarray(payload["nm_eval_idx"], dtype=np.int64)

    yg_tr = np.asarray(payload["yg_tr"], dtype=np.int8)
    yf_tr = np.asarray(payload["yf_tr"], dtype=np.int8)
    yfr_tr = np.asarray(payload["yfr_tr"], dtype=np.int8)
    w2_tr = np.asarray(payload["w2_tr"], dtype=np.float64)
    w3_tr = np.asarray(payload["w3_tr"], dtype=np.float64)
    cid_tr = np.asarray(payload["cid_tr"], dtype=np.int64)
    ts_tr = np.asarray(payload["ts_tr"], dtype=np.int64)

    n_tr = tr_idx.size
    inner2 = make_inner_whole_cluster_folds(cid_tr, ts_tr, n_splits=2)
    inner3 = make_inner_whole_cluster_folds(cid_tr, ts_tr, n_splits=3)

    # Helper dict storing per-model predictions:
    # - `te_score`, `te_pgarb` (outer TEST Core5 primary)
    # - `tr_c5_ioof_score` (TRAIN Core5 primary Inner 2-Fold Whole-Cluster OOF for W=200 calibration)
    # - `bn_score` (High-Purity Benchmark primary rows in this fold year)
    # - `nm_score` (Near-Miss primary rows in this fold year for rescue audit)
    out_models: Dict[str, Dict[str, np.ndarray]] = {}

    def _eval_idx_packs(mat: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        m_te = np.asarray(mat[te_idx])
        m_bn = np.asarray(mat[bn_idx]) if bn_idx.size > 0 else np.empty((0, mat.shape[1]), dtype=mat.dtype)
        m_nm = np.asarray(mat[nm_eval_idx]) if nm_eval_idx.size > 0 else np.empty((0, mat.shape[1]), dtype=mat.dtype)
        return m_te, m_bn, m_nm

    # ------------------------------------------------------------------
    # 1. Models #1 (`L1_Logit_L2_Dual`) & #2 (`L1_Logit_L2_AntiGarb`)
    # ------------------------------------------------------------------
    X217_tr = np.asarray(X_217[tr_idx])
    X217_te, X217_bn, X217_nm = _eval_idx_packs(X_217)

    prep_l1 = InFoldLinearPreprocessor.fit(X217_tr, w2_tr)
    Z_tr = prep_l1.transform(X217_tr)
    cg_l1 = fit_binary_l2_logit(Z_tr, yg_tr, w2_tr, C=0.1)
    cf_l1 = fit_binary_l2_logit(Z_tr, yf_tr, w2_tr, C=0.1)
    del Z_tr

    Z_te = prep_l1.transform(X217_te)
    pg_l1_te = predict_pos_prob(cg_l1, Z_te)
    pf_l1_te = predict_pos_prob(cf_l1, Z_te)
    del Z_te

    pg_l1_bn = predict_pos_prob(cg_l1, prep_l1.transform(X217_bn)) if bn_idx.size > 0 else np.empty(0)
    pf_l1_bn = predict_pos_prob(cf_l1, prep_l1.transform(X217_bn)) if bn_idx.size > 0 else np.empty(0)
    pg_l1_nm = predict_pos_prob(cg_l1, prep_l1.transform(X217_nm)) if nm_eval_idx.size > 0 else np.empty(0)
    pf_l1_nm = predict_pos_prob(cf_l1, prep_l1.transform(X217_nm)) if nm_eval_idx.size > 0 else np.empty(0)

    pg_l1_ioof2 = np.empty(n_tr, dtype=np.float64)
    pf_l1_ioof2 = np.empty(n_tr, dtype=np.float64)
    for k in range(2):
        m_i = (inner2 != k)
        m_v = (inner2 == k)
        pr_k = InFoldLinearPreprocessor.fit(X217_tr[m_i], w2_tr[m_i])
        Zi = pr_k.transform(X217_tr[m_i])
        Zv = pr_k.transform(X217_tr[m_v])
        pg_l1_ioof2[m_v] = predict_pos_prob(fit_binary_l2_logit(Zi, yg_tr[m_i], w2_tr[m_i], C=0.1), Zv)
        pf_l1_ioof2[m_v] = predict_pos_prob(fit_binary_l2_logit(Zi, yf_tr[m_i], w2_tr[m_i], C=0.1), Zv)

    s_l1_dual_te = pf_l1_te - pg_l1_te
    s_l1_dual_ioof2 = pf_l1_ioof2 - pg_l1_ioof2
    s_l1_dual_bn = pf_l1_bn - pg_l1_bn
    s_l1_dual_nm = pf_l1_nm - pg_l1_nm

    out_models["L1_Logit_L2_Dual"] = {
        "te_score": s_l1_dual_te,
        "te_pgarb": pg_l1_te,
        "tr_c5_ioof_score": s_l1_dual_ioof2[:n_c5_tr],
        "bn_score": s_l1_dual_bn,
        "nm_score": s_l1_dual_nm,
    }
    out_models["L1_Logit_L2_AntiGarb"] = {
        "te_score": -pg_l1_te,
        "te_pgarb": pg_l1_te,
        "tr_c5_ioof_score": (-pg_l1_ioof2)[:n_c5_tr],
        "bn_score": -pg_l1_bn,
        "nm_score": -pg_l1_nm,
    }

    # ------------------------------------------------------------------
    # 2. Model #3 (`L1_ElasticNet_SAS48_Dual`) + Inner 3-Fold OOF for Seq2
    # ------------------------------------------------------------------
    X60_tr = np.asarray(X_60[tr_idx])
    X60_te, X60_bn, X60_nm = _eval_idx_packs(X_60)

    prep_sas = InFoldLinearPreprocessor.fit(X60_tr, w2_tr)
    Z60_tr = prep_sas.transform(X60_tr)
    cg_sas = fit_binary_elasticnet_logit(Z60_tr, yg_tr, w2_tr, C=0.05, l1_ratio=0.5, seed=S2_MODEL_SEED)
    cf_sas = fit_binary_elasticnet_logit(Z60_tr, yf_tr, w2_tr, C=0.05, l1_ratio=0.5, seed=S2_MODEL_SEED)
    del Z60_tr

    Z60_te = prep_sas.transform(X60_te)
    pg_sas_te = predict_pos_prob(cg_sas, Z60_te)
    pf_sas_te = predict_pos_prob(cf_sas, Z60_te)
    del Z60_te

    pg_sas_bn = predict_pos_prob(cg_sas, prep_sas.transform(X60_bn)) if bn_idx.size > 0 else np.empty(0)
    pf_sas_bn = predict_pos_prob(cf_sas, prep_sas.transform(X60_bn)) if bn_idx.size > 0 else np.empty(0)
    pg_sas_nm = predict_pos_prob(cg_sas, prep_sas.transform(X60_nm)) if nm_eval_idx.size > 0 else np.empty(0)
    pf_sas_nm = predict_pos_prob(cf_sas, prep_sas.transform(X60_nm)) if nm_eval_idx.size > 0 else np.empty(0)

    pg_sas_ioof2 = np.empty(n_tr, dtype=np.float64)
    pf_sas_ioof2 = np.empty(n_tr, dtype=np.float64)
    for k in range(2):
        m_i, m_v = (inner2 != k), (inner2 == k)
        pr_k = InFoldLinearPreprocessor.fit(X60_tr[m_i], w2_tr[m_i])
        Zi, Zv = pr_k.transform(X60_tr[m_i]), pr_k.transform(X60_tr[m_v])
        pg_sas_ioof2[m_v] = predict_pos_prob(
            fit_binary_elasticnet_logit(Zi, yg_tr[m_i], w2_tr[m_i], C=0.05, l1_ratio=0.5, seed=S2_MODEL_SEED), Zv
        )
        pf_sas_ioof2[m_v] = predict_pos_prob(
            fit_binary_elasticnet_logit(Zi, yf_tr[m_i], w2_tr[m_i], C=0.05, l1_ratio=0.5, seed=S2_MODEL_SEED), Zv
        )

    pg_sas_ioof3 = np.empty(n_tr, dtype=np.float64)
    pf_sas_ioof3 = np.empty(n_tr, dtype=np.float64)
    for k in range(3):
        m_i, m_v = (inner3 != k), (inner3 == k)
        pr_k = InFoldLinearPreprocessor.fit(X60_tr[m_i], w2_tr[m_i])
        Zi, Zv = pr_k.transform(X60_tr[m_i]), pr_k.transform(X60_tr[m_v])
        pg_sas_ioof3[m_v] = predict_pos_prob(
            fit_binary_elasticnet_logit(Zi, yg_tr[m_i], w2_tr[m_i], C=0.05, l1_ratio=0.5, seed=S2_MODEL_SEED), Zv
        )
        pf_sas_ioof3[m_v] = predict_pos_prob(
            fit_binary_elasticnet_logit(Zi, yf_tr[m_i], w2_tr[m_i], C=0.05, l1_ratio=0.5, seed=S2_MODEL_SEED), Zv
        )
    del X60_tr, X60_te, X60_bn, X60_nm

    out_models["L1_ElasticNet_SAS48_Dual"] = {
        "te_score": pf_sas_te - pg_sas_te,
        "te_pgarb": pg_sas_te,
        "tr_c5_ioof_score": (pf_sas_ioof2 - pg_sas_ioof2)[:n_c5_tr],
        "bn_score": pf_sas_bn - pg_sas_bn,
        "nm_score": pf_sas_nm - pg_sas_nm,
    }

    # ------------------------------------------------------------------
    # 3. Model #4 (`L1_Logit_L2_Dual_W3` using `w_cand3_sqrt_dampened`)
    # ------------------------------------------------------------------
    prep_w3 = InFoldLinearPreprocessor.fit(X217_tr, w3_tr)
    Zw3_tr = prep_w3.transform(X217_tr)
    cg_w3 = fit_binary_l2_logit(Zw3_tr, yg_tr, w3_tr, C=0.1)
    cf_w3 = fit_binary_l2_logit(Zw3_tr, yf_tr, w3_tr, C=0.1)
    del Zw3_tr

    Zw3_te = prep_w3.transform(X217_te)
    pg_w3_te = predict_pos_prob(cg_w3, Zw3_te)
    pf_w3_te = predict_pos_prob(cf_w3, Zw3_te)
    del Zw3_te

    pg_w3_bn = predict_pos_prob(cg_w3, prep_w3.transform(X217_bn)) if bn_idx.size > 0 else np.empty(0)
    pf_w3_bn = predict_pos_prob(cf_w3, prep_w3.transform(X217_bn)) if bn_idx.size > 0 else np.empty(0)
    pg_w3_nm = predict_pos_prob(cg_w3, prep_w3.transform(X217_nm)) if nm_eval_idx.size > 0 else np.empty(0)
    pf_w3_nm = predict_pos_prob(cf_w3, prep_w3.transform(X217_nm)) if nm_eval_idx.size > 0 else np.empty(0)

    s_w3_ioof2 = np.empty(n_tr, dtype=np.float64)
    for k in range(2):
        m_i, m_v = (inner2 != k), (inner2 == k)
        pr_k = InFoldLinearPreprocessor.fit(X217_tr[m_i], w3_tr[m_i])
        Zi, Zv = pr_k.transform(X217_tr[m_i]), pr_k.transform(X217_tr[m_v])
        pg_k = predict_pos_prob(fit_binary_l2_logit(Zi, yg_tr[m_i], w3_tr[m_i], C=0.1), Zv)
        pf_k = predict_pos_prob(fit_binary_l2_logit(Zi, yf_tr[m_i], w3_tr[m_i], C=0.1), Zv)
        s_w3_ioof2[m_v] = pf_k - pg_k

    out_models["L1_Logit_L2_Dual_W3"] = {
        "te_score": pf_w3_te - pg_w3_te,
        "te_pgarb": pg_w3_te,
        "tr_c5_ioof_score": s_w3_ioof2[:n_c5_tr],
        "bn_score": pf_w3_bn - pg_w3_bn,
        "nm_score": pf_w3_nm - pg_w3_nm,
    }

    # ------------------------------------------------------------------
    # 4. Models #5, #6, #7 (Shallow HistGBDT) & #8 (`L2_EqualRankBlend_L1L2`)
    # ------------------------------------------------------------------
    gb_garb = fit_shallow_hist_gbdt(X217_tr, yg_tr, w2_tr, seed=S2_MODEL_SEED)
    gb_fat = fit_shallow_hist_gbdt(X217_tr, yf_tr, w2_tr, seed=S2_MODEL_SEED)
    gb_fatr = fit_shallow_hist_gbdt(X217_tr, yfr_tr, w2_tr, seed=S2_MODEL_SEED)

    pg_gb_te = gb_garb.predict_proba(X217_te)[:, 1].astype(np.float64)
    pf_gb_te = gb_fat.predict_proba(X217_te)[:, 1].astype(np.float64)
    pfr_gb_te = gb_fatr.predict_proba(X217_te)[:, 1].astype(np.float64)

    pg_gb_bn = gb_garb.predict_proba(X217_bn)[:, 1].astype(np.float64) if bn_idx.size > 0 else np.empty(0)
    pf_gb_bn = gb_fat.predict_proba(X217_bn)[:, 1].astype(np.float64) if bn_idx.size > 0 else np.empty(0)
    pfr_gb_bn = gb_fatr.predict_proba(X217_bn)[:, 1].astype(np.float64) if bn_idx.size > 0 else np.empty(0)

    pg_gb_nm = gb_garb.predict_proba(X217_nm)[:, 1].astype(np.float64) if nm_eval_idx.size > 0 else np.empty(0)
    pf_gb_nm = gb_fat.predict_proba(X217_nm)[:, 1].astype(np.float64) if nm_eval_idx.size > 0 else np.empty(0)
    pfr_gb_nm = gb_fatr.predict_proba(X217_nm)[:, 1].astype(np.float64) if nm_eval_idx.size > 0 else np.empty(0)
    del gb_garb, gb_fat, gb_fatr

    # Inner 2-Fold Whole-Cluster OOF for ShallowGBDT (`garb`, `fat`, `fat_realized`)
    pg_gb_ioof2 = np.empty(n_tr, dtype=np.float64)
    pf_gb_ioof2 = np.empty(n_tr, dtype=np.float64)
    pfr_gb_ioof2 = np.empty(n_tr, dtype=np.float64)
    for k in range(2):
        m_i, m_v = (inner2 != k), (inner2 == k)
        g_k = fit_shallow_hist_gbdt(X217_tr[m_i], yg_tr[m_i], w2_tr[m_i], seed=S2_MODEL_SEED)
        f_k = fit_shallow_hist_gbdt(X217_tr[m_i], yf_tr[m_i], w2_tr[m_i], seed=S2_MODEL_SEED)
        fr_k = fit_shallow_hist_gbdt(X217_tr[m_i], yfr_tr[m_i], w2_tr[m_i], seed=S2_MODEL_SEED)
        pg_gb_ioof2[m_v] = g_k.predict_proba(X217_tr[m_v])[:, 1].astype(np.float64)
        pf_gb_ioof2[m_v] = f_k.predict_proba(X217_tr[m_v])[:, 1].astype(np.float64)
        pfr_gb_ioof2[m_v] = fr_k.predict_proba(X217_tr[m_v])[:, 1].astype(np.float64)
        del g_k, f_k, fr_k

    # Inner 3-Fold Whole-Cluster OOF for ShallowGBDT (`garb`, `fat`) for `Seq2` stacking
    pg_gb_ioof3 = np.empty(n_tr, dtype=np.float64)
    pf_gb_ioof3 = np.empty(n_tr, dtype=np.float64)
    for k in range(3):
        m_i, m_v = (inner3 != k), (inner3 == k)
        g_k = fit_shallow_hist_gbdt(X217_tr[m_i], yg_tr[m_i], w2_tr[m_i], seed=S2_MODEL_SEED)
        f_k = fit_shallow_hist_gbdt(X217_tr[m_i], yf_tr[m_i], w2_tr[m_i], seed=S2_MODEL_SEED)
        pg_gb_ioof3[m_v] = g_k.predict_proba(X217_tr[m_v])[:, 1].astype(np.float64)
        pf_gb_ioof3[m_v] = f_k.predict_proba(X217_tr[m_v])[:, 1].astype(np.float64)
        del g_k, f_k
    del X217_tr, X217_te, X217_bn, X217_nm

    s_gb_dual_te = pf_gb_te - pg_gb_te
    s_gb_dual_ioof2 = pf_gb_ioof2 - pg_gb_ioof2
    s_gb_dual_bn = pf_gb_bn - pg_gb_bn
    s_gb_dual_nm = pf_gb_nm - pg_gb_nm

    out_models["L2_ShallowGBDT_Dual"] = {
        "te_score": s_gb_dual_te,
        "te_pgarb": pg_gb_te,
        "tr_c5_ioof_score": s_gb_dual_ioof2[:n_c5_tr],
        "bn_score": s_gb_dual_bn,
        "nm_score": s_gb_dual_nm,
    }
    out_models["L2_ShallowGBDT_AntiGarb"] = {
        "te_score": -pg_gb_te,
        "te_pgarb": pg_gb_te,
        "tr_c5_ioof_score": (-pg_gb_ioof2)[:n_c5_tr],
        "bn_score": -pg_gb_bn,
        "nm_score": -pg_gb_nm,
    }
    out_models["L2_ShallowGBDT_RealizedDual"] = {
        "te_score": pfr_gb_te - pg_gb_te,
        "te_pgarb": pg_gb_te,
        "tr_c5_ioof_score": (pfr_gb_ioof2 - pg_gb_ioof2)[:n_c5_tr],
        "bn_score": pfr_gb_bn - pg_gb_bn,
        "nm_score": pfr_gb_nm - pg_gb_nm,
    }

    # Model #8: `L2_EqualRankBlend_L1L2` fitted strictly on `TRAIN` Core5 primary Inner 2-Fold OOF!
    ref_l1_c5 = s_l1_dual_ioof2[:n_c5_tr]
    ref_gb_c5 = s_gb_dual_ioof2[:n_c5_tr]
    ref_pg_l1_c5 = pg_l1_ioof2[:n_c5_tr]
    ref_pg_gb_c5 = pg_gb_ioof2[:n_c5_tr]

    blend_te = 0.5 * empirical_gaussian_rank_from_reference(ref_l1_c5, s_l1_dual_te) + 0.5 * (
        empirical_gaussian_rank_from_reference(ref_gb_c5, s_gb_dual_te)
    )
    blend_ioof2_c5 = 0.5 * empirical_gaussian_rank_from_reference(ref_l1_c5, ref_l1_c5) + 0.5 * (
        empirical_gaussian_rank_from_reference(ref_gb_c5, ref_gb_c5)
    )
    blend_pgarb_te = expit(
        0.5 * empirical_gaussian_rank_from_reference(ref_pg_l1_c5, pg_l1_te)
        + 0.5 * empirical_gaussian_rank_from_reference(ref_pg_gb_c5, pg_gb_te)
    )
    blend_bn = (
        0.5 * empirical_gaussian_rank_from_reference(ref_l1_c5, s_l1_dual_bn)
        + 0.5 * empirical_gaussian_rank_from_reference(ref_gb_c5, s_gb_dual_bn)
        if bn_idx.size > 0
        else np.empty(0)
    )
    blend_nm = (
        0.5 * empirical_gaussian_rank_from_reference(ref_l1_c5, s_l1_dual_nm)
        + 0.5 * empirical_gaussian_rank_from_reference(ref_gb_c5, s_gb_dual_nm)
        if nm_eval_idx.size > 0
        else np.empty(0)
    )
    out_models["L2_EqualRankBlend_L1L2"] = {
        "te_score": blend_te,
        "te_pgarb": blend_pgarb_te,
        "tr_c5_ioof_score": blend_ioof2_c5,
        "bn_score": blend_bn,
        "nm_score": blend_nm,
    }

    # ------------------------------------------------------------------
    # 5. Model #9 (`Seq1_Conv1D_TrajOnly_Dual`) + Inner 3-Fold OOF for #10
    # ------------------------------------------------------------------
    S_tr = np.asarray(seq64_clean[tr_idx])
    S_te = np.asarray(seq64_clean[te_idx])
    S_bn = np.asarray(seq64_clean[bn_idx]) if bn_idx.size > 0 else np.empty((0, 64, 6), dtype=np.float32)
    S_nm = np.asarray(seq64_clean[nm_eval_idx]) if nm_eval_idx.size > 0 else np.empty((0, 64, 6), dtype=np.float32)

    (pg_s1_te, pf_s1_te), (pg_s1_bn, pf_s1_bn), (pg_s1_nm, pf_s1_nm) = fit_predict_seq_conv1d_dual(
        S_tr, yg_tr, yf_tr, w2_tr, [S_te, S_bn, S_nm], seed=S2_MODEL_SEED
    )

    pg_s1_ioof2 = np.empty(n_tr, dtype=np.float64)
    pf_s1_ioof2 = np.empty(n_tr, dtype=np.float64)
    for k in range(2):
        m_i, m_v = (inner2 != k), (inner2 == k)
        (pg_k, pf_k), = fit_predict_seq_conv1d_dual(
            S_tr[m_i], yg_tr[m_i], yf_tr[m_i], w2_tr[m_i], [S_tr[m_v]], seed=S2_MODEL_SEED + k
        )
        pg_s1_ioof2[m_v] = pg_k
        pf_s1_ioof2[m_v] = pf_k

    pg_s1_ioof3 = np.empty(n_tr, dtype=np.float64)
    pf_s1_ioof3 = np.empty(n_tr, dtype=np.float64)
    for k in range(3):
        m_i, m_v = (inner3 != k), (inner3 == k)
        (pg_k, pf_k), = fit_predict_seq_conv1d_dual(
            S_tr[m_i], yg_tr[m_i], yf_tr[m_i], w2_tr[m_i], [S_tr[m_v]], seed=S2_MODEL_SEED + 10 + k
        )
        pg_s1_ioof3[m_v] = pg_k
        pf_s1_ioof3[m_v] = pf_k
    del S_tr, S_te, S_bn, S_nm

    out_models["Seq1_Conv1D_TrajOnly_Dual"] = {
        "te_score": pf_s1_te - pg_s1_te,
        "te_pgarb": pg_s1_te,
        "tr_c5_ioof_score": (pf_s1_ioof2 - pg_s1_ioof2)[:n_c5_tr],
        "bn_score": pf_s1_bn - pg_s1_bn,
        "nm_score": pf_s1_nm - pg_s1_nm,
    }

    # ------------------------------------------------------------------
    # 6. Model #10 (`Seq2_Conv1D_PlusTab_Dual`, Red-Team Patch 4b Inner 3-Fold Stacking)
    # ------------------------------------------------------------------
    def _build_stack6(pg_seq: np.ndarray, pf_seq: np.ndarray, pg_e: np.ndarray, pf_e: np.ndarray, pg_g: np.ndarray, pf_g: np.ndarray) -> np.ndarray:
        if pg_seq.size == 0:
            return np.empty((0, 6), dtype=np.float32)
        return np.column_stack(
            [
                _safe_logit(pg_seq),
                _safe_logit(pf_seq),
                _safe_logit(pg_e),
                _safe_logit(pf_e),
                _safe_logit(pg_g),
                _safe_logit(pf_g),
            ]
        ).astype(np.float32)

    M_tr_oof3 = _build_stack6(pg_s1_ioof3, pf_s1_ioof3, pg_sas_ioof3, pf_sas_ioof3, pg_gb_ioof3, pf_gb_ioof3)
    M_te_full = _build_stack6(pg_s1_te, pf_s1_te, pg_sas_te, pf_sas_te, pg_gb_te, pf_gb_te)
    M_bn_full = _build_stack6(pg_s1_bn, pf_s1_bn, pg_sas_bn, pf_sas_bn, pg_gb_bn, pf_gb_bn)
    M_nm_full = _build_stack6(pg_s1_nm, pf_s1_nm, pg_sas_nm, pf_sas_nm, pg_gb_nm, pf_gb_nm)

    prep_st = InFoldLinearPreprocessor.fit(M_tr_oof3, w2_tr)
    Zst_tr = prep_st.transform(M_tr_oof3)
    cg_st = fit_binary_l2_logit(Zst_tr, yg_tr, w2_tr, C=0.1)
    cf_st = fit_binary_l2_logit(Zst_tr, yf_tr, w2_tr, C=0.1)
    del Zst_tr

    Zst_te = prep_st.transform(M_te_full)
    pg_s2_te = predict_pos_prob(cg_st, Zst_te)
    pf_s2_te = predict_pos_prob(cf_st, Zst_te)
    del Zst_te

    pg_s2_bn = predict_pos_prob(cg_st, prep_st.transform(M_bn_full)) if bn_idx.size > 0 else np.empty(0)
    pf_s2_bn = predict_pos_prob(cf_st, prep_st.transform(M_bn_full)) if bn_idx.size > 0 else np.empty(0)
    pg_s2_nm = predict_pos_prob(cg_st, prep_st.transform(M_nm_full)) if nm_eval_idx.size > 0 else np.empty(0)
    pf_s2_nm = predict_pos_prob(cf_st, prep_st.transform(M_nm_full)) if nm_eval_idx.size > 0 else np.empty(0)

    # Out-of-cluster Inner 2-Fold fusion-head cross-prediction on M_tr_oof3 for W=200 calibration warmup/cold-start
    s_s2_ioof2 = np.empty(n_tr, dtype=np.float64)
    for k in range(2):
        m_i, m_v = (inner2 != k), (inner2 == k)
        pr_k = InFoldLinearPreprocessor.fit(M_tr_oof3[m_i], w2_tr[m_i])
        Zi, Zv = pr_k.transform(M_tr_oof3[m_i]), pr_k.transform(M_tr_oof3[m_v])
        pg_k = predict_pos_prob(fit_binary_l2_logit(Zi, yg_tr[m_i], w2_tr[m_i], C=0.1), Zv)
        pf_k = predict_pos_prob(fit_binary_l2_logit(Zi, yf_tr[m_i], w2_tr[m_i], C=0.1), Zv)
        s_s2_ioof2[m_v] = pf_k - pg_k
    del M_tr_oof3, M_te_full, M_bn_full, M_nm_full

    out_models["Seq2_Conv1D_PlusTab_Dual"] = {
        "te_score": pf_s2_te - pg_s2_te,
        "te_pgarb": pg_s2_te,
        "tr_c5_ioof_score": s_s2_ioof2[:n_c5_tr],
        "bn_score": pf_s2_bn - pg_s2_bn,
        "nm_score": pf_s2_nm - pg_s2_nm,
    }

    # ------------------------------------------------------------------
    # 7. Model #11 (`Seq3_TimeShuffle_Placebo`)
    # ------------------------------------------------------------------
    Ssh_tr = np.asarray(seq64_shuf[tr_idx])
    Ssh_te = np.asarray(seq64_shuf[te_idx])
    Ssh_bn = np.asarray(seq64_shuf[bn_idx]) if bn_idx.size > 0 else np.empty((0, 64, 6), dtype=np.float32)
    Ssh_nm = np.asarray(seq64_shuf[nm_eval_idx]) if nm_eval_idx.size > 0 else np.empty((0, 64, 6), dtype=np.float32)

    (pg_s3_te, pf_s3_te), (pg_s3_bn, pf_s3_bn), (pg_s3_nm, pf_s3_nm) = fit_predict_seq_conv1d_dual(
        Ssh_tr, yg_tr, yf_tr, w2_tr, [Ssh_te, Ssh_bn, Ssh_nm], seed=S2_MODEL_SEED
    )

    s_s3_ioof2 = np.empty(n_tr, dtype=np.float64)
    for k in range(2):
        m_i, m_v = (inner2 != k), (inner2 == k)
        (pg_k, pf_k), = fit_predict_seq_conv1d_dual(
            Ssh_tr[m_i], yg_tr[m_i], yf_tr[m_i], w2_tr[m_i], [Ssh_tr[m_v]], seed=S2_MODEL_SEED + k
        )
        s_s3_ioof2[m_v] = pf_k - pg_k
    del Ssh_tr, Ssh_te, Ssh_bn, Ssh_nm

    out_models["Seq3_TimeShuffle_Placebo"] = {
        "te_score": pf_s3_te - pg_s3_te,
        "te_pgarb": pg_s3_te,
        "tr_c5_ioof_score": s_s3_ioof2[:n_c5_tr],
        "bn_score": pf_s3_bn - pg_s3_bn,
        "nm_score": pf_s3_nm - pg_s3_nm,
    }

    # ------------------------------------------------------------------
    # 8. Model #12 (`Seq4_CausalArcLen_Dual`)
    # ------------------------------------------------------------------
    Xa_tr = np.asarray(X_arc100[tr_idx])
    Xa_te, Xa_bn, Xa_nm = _eval_idx_packs(X_arc100)

    prep_arc = InFoldLinearPreprocessor.fit(Xa_tr, w2_tr)
    Za_tr = prep_arc.transform(Xa_tr)
    cg_arc = fit_binary_l2_logit(Za_tr, yg_tr, w2_tr, C=0.1)
    cf_arc = fit_binary_l2_logit(Za_tr, yf_tr, w2_tr, C=0.1)
    del Za_tr

    Za_te = prep_arc.transform(Xa_te)
    pg_s4_te = predict_pos_prob(cg_arc, Za_te)
    pf_s4_te = predict_pos_prob(cf_arc, Za_te)
    del Za_te

    pg_s4_bn = predict_pos_prob(cg_arc, prep_arc.transform(Xa_bn)) if bn_idx.size > 0 else np.empty(0)
    pf_s4_bn = predict_pos_prob(cf_arc, prep_arc.transform(Xa_bn)) if bn_idx.size > 0 else np.empty(0)
    pg_s4_nm = predict_pos_prob(cg_arc, prep_arc.transform(Xa_nm)) if nm_eval_idx.size > 0 else np.empty(0)
    pf_s4_nm = predict_pos_prob(cf_arc, prep_arc.transform(Xa_nm)) if nm_eval_idx.size > 0 else np.empty(0)

    s_s4_ioof2 = np.empty(n_tr, dtype=np.float64)
    for k in range(2):
        m_i, m_v = (inner2 != k), (inner2 == k)
        pr_k = InFoldLinearPreprocessor.fit(Xa_tr[m_i], w2_tr[m_i])
        Zi, Zv = pr_k.transform(Xa_tr[m_i]), pr_k.transform(Xa_tr[m_v])
        pg_k = predict_pos_prob(fit_binary_l2_logit(Zi, yg_tr[m_i], w2_tr[m_i], C=0.1), Zv)
        pf_k = predict_pos_prob(fit_binary_l2_logit(Zi, yf_tr[m_i], w2_tr[m_i], C=0.1), Zv)
        s_s4_ioof2[m_v] = pf_k - pg_k
    del Xa_tr, Xa_te, Xa_bn, Xa_nm

    out_models["Seq4_CausalArcLen_Dual"] = {
        "te_score": pf_s4_te - pg_s4_te,
        "te_pgarb": pg_s4_te,
        "tr_c5_ioof_score": s_s4_ioof2[:n_c5_tr],
        "bn_score": pf_s4_bn - pg_s4_bn,
        "nm_score": pf_s4_nm - pg_s4_nm,
    }

    gc.collect()
    return {
        "fold_key": fold_key,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "worker_rss_mb": _peak_rss_mb(),
        "models": out_models,
    }


# ---------------------------------------------------------------------------
# Paired Whole-Cluster Bootstrap Helpers for S2 5-Gate Matrix (`B = 2,000`)
# ---------------------------------------------------------------------------


def _prebuild_exact_auc_buckets_for_paired(
    y: np.ndarray,
    scores: np.ndarray,
    c_pos: np.ndarray,
    n_cl: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, bool]:
    order = np.argsort(-np.asarray(scores, dtype=np.float64), kind="mergesort")
    s_desc = np.asarray(scores, dtype=np.float64)[order]
    y_desc = np.asarray(y, dtype=np.float64)[order]
    c_desc = c_pos[order]
    has_ties = bool(np.any(np.diff(s_desc) == 0.0))
    _ = n_cl
    return s_desc, y_desc, c_desc, has_ties


def _weighted_auc_from_mult_chunks(
    mult_all: np.ndarray,
    s_desc: np.ndarray,
    y_desc: np.ndarray,
    c_desc: np.ndarray,
    has_ties: bool,
    chunk_size: int = 100,
) -> np.ndarray:
    n_boot = mult_all.shape[0]
    out = np.empty(n_boot, dtype=np.float64)
    chg = np.empty(s_desc.size, dtype=bool)
    if has_ties:
        chg[0] = True
        chg[1:] = s_desc[1:] != s_desc[:-1]
        grp_starts = np.flatnonzero(chg)
    else:
        grp_starts = np.empty(0, dtype=np.int64)

    for lo in range(0, n_boot, chunk_size):
        hi = min(n_boot, lo + chunk_size)
        w = mult_all[lo:hi][:, c_desc]
        w1 = w * y_desc[None, :]
        w0 = w * (1.0 - y_desc[None, :])
        denom = np.maximum(np.sum(w1, axis=1) * np.sum(w0, axis=1), 1e-18)
        if not has_ties:
            out[lo:hi] = np.sum(w0 * np.cumsum(w1, axis=1), axis=1) / denom
        else:
            W1 = np.add.reduceat(w1, grp_starts, axis=1)
            W0 = np.add.reduceat(w0, grp_starts, axis=1)
            cum_W1 = np.cumsum(W1, axis=1)
            out[lo:hi] = np.sum(W0 * ((cum_W1 - W1) + 0.5 * W1), axis=1) / denom
    return out


def _max_drawdown_batch_2d(series_2d: np.ndarray) -> np.ndarray:
    if series_2d.shape[1] == 0:
        return np.zeros(series_2d.shape[0], dtype=np.float64)
    cum = np.cumsum(series_2d, axis=1)
    zeros = np.zeros((series_2d.shape[0], 1), dtype=np.float64)
    path = np.hstack([zeros, cum])
    peaks = np.maximum.accumulate(path, axis=1)
    return np.max(peaks - path, axis=1)


def main() -> int:
    t_start = time.perf_counter()
    for d in ("tables", "evidence", "predictions", "logs"):
        (WO3_ROOT / d).mkdir(parents=True, exist_ok=True)

    # Load D0 3-ticket raw p-values for unified 15-ticket BH-FDR (`q_15`)
    d0_json_fp = WO3_ROOT / "evidence" / "task_a_d0_summary.json"
    if not d0_json_fp.is_file():
        raise RuntimeError("STAGE1_TASK_A_D0_SUMMARY_MISSING")
    d0_data = json.loads(d0_json_fp.read_text(encoding="utf-8"))
    d0_p_3 = [float(item["p_raw"]) for item in d0_data["scientific_budget_accounting"]["d0_3_tickets_for_unified_q15"]]
    if len(d0_p_3) != 3:
        raise RuntimeError(f"EXPECTED_3_D0_PVALUES_GOT_{len(d0_p_3)}")

    print("[Task C S2] Loading frozen S1 primary META, X_*, and seq64 (M_S2 = 12, M_total = 15)...", flush=True)
    df_c5_raw = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_core5_eval_pass_only.parquet")
    df_nm_raw = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_d3_nearmiss_train_only.parquet")
    df_bn_raw = pd.read_parquet(WO2_ROOT / "features" / "META_pot1_high_purity_benchmark.parquet")

    for lbl, df_m in (("Core5", df_c5_raw), ("NearMiss", df_nm_raw), ("Benchmark", df_bn_raw)):
        if int(df_m["symbol"].isin(FORBIDDEN_SYMBOLS_T5).sum()) != 0:
            raise RuntimeError(f"T5_CONTAMINATION:{lbl}")
        if int(df_m["entry_close_ts"].max()) >= PRE20_CUTOFF_TS or int(df_m["exit_close_ts"].max()) >= PRE20_CUTOFF_TS:
            raise RuntimeError(f"PRE20_BREACH:{lbl}")

    m_c5_prim = (df_c5_raw["is_near_miss"] == 0) & (df_c5_raw["is_non_overlapping_primary"] == 1)
    m_nm_prim = (df_nm_raw["is_non_overlapping_primary"] == 1)
    m_bn_prim = (df_bn_raw["is_non_overlapping_primary"] == 1)

    idx_c5_in_raw = np.flatnonzero(m_c5_prim.to_numpy())
    idx_nm_in_raw = np.flatnonzero(m_nm_prim.to_numpy())
    idx_bn_in_raw = np.flatnonzero(m_bn_prim.to_numpy())

    df_prim = df_c5_raw.iloc[idx_c5_in_raw].copy().reset_index(drop=True)
    df_nm_prim = df_nm_raw.iloc[idx_nm_in_raw].copy().reset_index(drop=True)
    df_bn_prim = df_bn_raw.iloc[idx_bn_in_raw].copy().reset_index(drop=True)
    del df_c5_raw, df_nm_raw, df_bn_raw

    n_c5_p = len(df_prim)
    n_nm_p = len(df_nm_prim)
    n_bn_p = len(df_bn_prim)
    assert (n_c5_p, n_nm_p, n_bn_p) == (58846, 5527, 575)

    # Concatenate primary feature tables [Core5 (0..58845) | NearMiss (58846..64372) | Benchmark (64373..64947)]
    n_union = n_c5_p + n_nm_p + n_bn_p
    off_nm = n_c5_p
    off_bn = n_c5_p + n_nm_p

    x_c5 = pd.read_parquet(WO2_ROOT / "features" / "X_pot1_core5_eval_pass_only.parquet", columns=list(ALL_197_FEATURE_COLS)).iloc[idx_c5_in_raw]
    x_nm = pd.read_parquet(WO2_ROOT / "features" / "X_pot1_d3_nearmiss_train_only.parquet", columns=list(ALL_197_FEATURE_COLS)).iloc[idx_nm_in_raw]
    x_bn = pd.read_parquet(WO2_ROOT / "features" / "X_pot1_high_purity_benchmark.parquet", columns=list(ALL_197_FEATURE_COLS)).iloc[idx_bn_in_raw]
    x_union = pd.concat([x_c5, x_nm, x_bn], ignore_index=True)
    del x_c5, x_nm, x_bn
    pa.default_memory_pool().release_unused()

    X_217_all, _ = expand_linear_feature_matrix(x_union, ALL_197_FEATURE_COLS)
    X_60_all, _ = expand_linear_feature_matrix(x_union, SAS48_DUAL_60_COLS)
    del x_union
    gc.collect()

    # Load seq64 slices for the 64,948 primary rows
    with np.load(WO2_ROOT / "features" / "s1_seq64_trajectories.npz", allow_pickle=False) as zf:
        s64_raw = zf["seq64"]
        vl64_raw = zf["valid_len_64"]
        sel_seq_idx = np.concatenate([idx_c5_in_raw, 133052 + idx_nm_in_raw, 138976 + idx_bn_in_raw])
        seq64_clean_all = np.ascontiguousarray(s64_raw[sel_seq_idx], dtype=np.float32)
        vlen64_all = np.ascontiguousarray(vl64_raw[sel_seq_idx], dtype=np.int16)
        del s64_raw, vl64_raw
    gc.collect()

    hids_union = (
        df_prim["sample_hash_id"].astype(str).tolist()
        + df_nm_prim["sample_hash_id"].astype(str).tolist()
        + df_bn_prim["sample_hash_id"].astype(str).tolist()
    )
    print(f"[Task C S2] Precomputing Seq3 time-shuffle & Seq4 Memo-45 arc-length trajectories ({n_union:,} rows)...", flush=True)
    seq64_shuf_all = build_deterministic_time_shuffled_seq64(seq64_clean_all, vlen64_all, hids_union, base_seed=S2_MODEL_SEED)
    X_arc100_all = extract_memo45_causal_arclen_features(seq64_clean_all, vlen64_all)
    del vlen64_all

    # Stage read-only memory-mapped arrays so 4 single-thread CPU workers share OS page cache (`RSS <= 1,100 MB`)
    mmap_dir = WO3_ROOT / "predictions" / "_tmp_s2_mmap"
    if mmap_dir.exists():
        shutil.rmtree(mmap_dir)
    mmap_dir.mkdir(parents=True, exist_ok=True)

    np.save(mmap_dir / "X_217.npy", X_217_all)
    np.save(mmap_dir / "X_60.npy", X_60_all)
    np.save(mmap_dir / "X_arc100.npy", X_arc100_all)
    np.save(mmap_dir / "seq64_clean.npy", seq64_clean_all)
    np.save(mmap_dir / "seq64_shuf.npy", seq64_shuf_all)
    del X_217_all, X_60_all, X_arc100_all, seq64_clean_all, seq64_shuf_all
    gc.collect()

    # Build payloads for the 7 independent outer folds (`cv4_2016..2019` + `wf_2017..2019`)
    fold_specs: List[Tuple[str, str, int]] = [
        ("CV4_2016", "cv4_2016_role", 2016),
        ("CV4_2017", "cv4_2017_role", 2017),
        ("CV4_2018", "cv4_2018_role", 2018),
        ("CV4_2019", "cv4_2019_role", 2019),
        ("WF_2019", "wf_2019_role", 2019),
        ("WF_2018", "wf_2018_role", 2018),
        ("WF_2017", "wf_2017_role", 2017),
    ]

    payloads: List[Dict[str, Any]] = []
    for f_key, role_col, test_yr in fold_specs:
        m_tr_c5 = (df_prim[role_col].to_numpy() == "TRAIN")
        m_te_c5 = (df_prim[role_col].to_numpy() == "TEST")
        m_tr_nm = (df_nm_prim[role_col].to_numpy() == "TRAIN")
        m_ev_nm = (df_nm_prim["year"].to_numpy() == test_yr) & (~m_tr_nm)
        m_ev_bn = (df_bn_prim["year"].to_numpy() == test_yr)

        # Hard zero-leakage assertions on outer split before launching worker
        tr_cl = set(df_prim.loc[m_tr_c5, "wave_cluster_id_primary_with_nm"].tolist()) | set(
            df_nm_prim.loc[m_tr_nm, "wave_cluster_id_primary_with_nm"].tolist()
        )
        te_cl = set(df_prim.loc[m_te_c5, "wave_cluster_id_primary_with_nm"].tolist())
        if f_key.startswith("CV4_") and not tr_cl.isdisjoint(te_cl):
            raise RuntimeError(f"OUTER_CLUSTER_LEAKAGE_IN_{f_key}")

        c5_tr_pos = np.flatnonzero(m_tr_c5)
        nm_tr_pos = off_nm + np.flatnonzero(m_tr_nm)
        tr_idx = np.concatenate([c5_tr_pos, nm_tr_pos]).astype(np.int64)

        payloads.append(
            {
                "fold_key": f_key,
                "mmap_dir": str(mmap_dir),
                "tr_idx": tr_idx,
                "n_c5_tr": int(c5_tr_pos.size),
                "te_idx": np.flatnonzero(m_te_c5).astype(np.int64),
                "bn_idx": (off_bn + np.flatnonzero(m_ev_bn)).astype(np.int64),
                "nm_eval_idx": (off_nm + np.flatnonzero(m_ev_nm)).astype(np.int64),
                "yg_tr": np.concatenate(
                    [
                        df_prim.loc[m_tr_c5, "y_garbage"].to_numpy(dtype=np.int8),
                        df_nm_prim.loc[m_tr_nm, "y_garbage"].to_numpy(dtype=np.int8),
                    ]
                ),
                "yf_tr": np.concatenate(
                    [
                        df_prim.loc[m_tr_c5, "y_fattail_barrier"].to_numpy(dtype=np.int8),
                        df_nm_prim.loc[m_tr_nm, "y_fattail_barrier"].to_numpy(dtype=np.int8),
                    ]
                ),
                "yfr_tr": np.concatenate(
                    [
                        df_prim.loc[m_tr_c5, "y_fattail_realized"].to_numpy(dtype=np.int8),
                        df_nm_prim.loc[m_tr_nm, "y_fattail_realized"].to_numpy(dtype=np.int8),
                    ]
                ),
                "w2_tr": np.concatenate(
                    [
                        df_prim.loc[m_tr_c5, "w_cand2_tag_equal_cluster_inv"].to_numpy(dtype=np.float64),
                        df_nm_prim.loc[m_tr_nm, "w_cand2_tag_equal_cluster_inv"].to_numpy(dtype=np.float64),
                    ]
                ),
                "w3_tr": np.concatenate(
                    [
                        df_prim.loc[m_tr_c5, "w_cand3_sqrt_dampened"].to_numpy(dtype=np.float64),
                        df_nm_prim.loc[m_tr_nm, "w_cand3_sqrt_dampened"].to_numpy(dtype=np.float64),
                    ]
                ),
                "cid_tr": np.concatenate(
                    [
                        df_prim.loc[m_tr_c5, "wave_cluster_id_primary_with_nm"].to_numpy(dtype=np.int64),
                        df_nm_prim.loc[m_tr_nm, "wave_cluster_id_primary_with_nm"].to_numpy(dtype=np.int64),
                    ]
                ),
                "ts_tr": np.concatenate(
                    [
                        df_prim.loc[m_tr_c5, "entry_close_ts"].to_numpy(dtype=np.int64),
                        df_nm_prim.loc[m_tr_nm, "entry_close_ts"].to_numpy(dtype=np.int64),
                    ]
                ),
            }
        )

    num_workers = 4
    print(
        f"[Task C S2] Executing 7 outer folds x 12 models (with Inner 2-Fold & 3-Fold Whole-Cluster OOF) "
        f"across {num_workers} CPU workers | main_rss={_peak_rss_mb():.1f}MB",
        flush=True,
    )
    fold_results: Dict[str, Dict[str, Any]] = {}
    max_worker_rss_mb = 0.0
    try:
        with ProcessPoolExecutor(max_workers=num_workers) as ex:
            futs = [ex.submit(_execute_single_outer_fold_worker, pl) for pl in payloads]
            for fut in as_completed(futs):
                res_f = fut.result()
                fk = str(res_f["fold_key"])
                max_worker_rss_mb = max(max_worker_rss_mb, float(res_f["worker_rss_mb"]))
                fold_results[fk] = res_f["models"]
                print(
                    f"  [Fold {fk:<8s}] DONE in {res_f['elapsed_sec']:6.1f}s | worker_rss={res_f['worker_rss_mb']:.1f}MB "
                    f"| main_rss={_peak_rss_mb():.1f}MB",
                    flush=True,
                )
    finally:
        if mmap_dir.exists():
            shutil.rmtree(mmap_dir, ignore_errors=True)
    del payloads
    gc.collect()

    # ------------------------------------------------------------------
    # Causal W = 200 Rolling Quantile Calibration (All 17 Strata, Full Pool & Friction<=0.25R Substream)
    # ------------------------------------------------------------------
    print("[Task C S2] Running W=200 strict `< t` causal rolling quantile calibration & 5-Gate Bootstrap...", flush=True)
    hids_c5 = df_prim["sample_hash_id"].astype(str).tolist()
    hids_bn = df_bn_prim["sample_hash_id"].astype(str).tolist()
    hids_nm = df_nm_prim["sample_hash_id"].astype(str).tolist()

    fric_c5 = df_prim["friction_r_2t"].to_numpy(dtype=np.float64)
    low_fric_mask = (fric_c5 <= 0.25 + 1e-12)
    df_prim_lf = df_prim.loc[low_fric_mask].copy().reset_index(drop=True)
    lf_pos_in_full = np.flatnonzero(low_fric_mask)

    wf_eval_mask_full = (
        (df_prim["wf_2017_role"] == "TEST")
        | (df_prim["wf_2018_role"] == "TEST")
        | (df_prim["wf_2019_role"] == "TEST")
    ).to_numpy()
    wf_eval_mask_lf = wf_eval_mask_full[low_fric_mask]

    # Store calibrated results per model for `cv4` and `wf` on both `full` and `lf` (Friction <= 0.25R)
    cal_full_cv4: Dict[str, Dict[str, np.ndarray]] = {}
    cal_full_wf: Dict[str, Dict[str, np.ndarray]] = {}
    cal_lf_cv4: Dict[str, Dict[str, np.ndarray]] = {}
    cal_lf_wf: Dict[str, Dict[str, np.ndarray]] = {}
    pgarb_cv4_by_model: Dict[str, np.ndarray] = {}
    pgarb_wf_by_model: Dict[str, np.ndarray] = {}

    # 0a) Baseline `B0_Random_Stratum`: exact 65% random retention within each of the 17 (strategy_tag, tf) strata per fold
    rng_b0 = np.random.default_rng(S2_B0_SEED)
    b0_s_cv4 = apply_hash_tiebreaker(rng_b0.uniform(0.0, 1.0, size=n_c5_p), hids_c5)
    b0_s_wf = apply_hash_tiebreaker(rng_b0.uniform(0.0, 1.0, size=n_c5_p), hids_c5)

    def _exact_stratum_random_cal(df_sub: pd.DataFrame, scores_sub: np.ndarray, scheme: str) -> Dict[str, np.ndarray]:
        ns = len(df_sub)
        q35 = np.full(ns, np.nan, dtype=np.float64)
        p65 = np.full(ns, -1, dtype=np.int8)
        p75 = np.full(ns, -1, dtype=np.int8)
        p50 = np.full(ns, -1, dtype=np.int8)
        yrs = (2016, 2017, 2018, 2019) if scheme == "cv4" else (2017, 2018, 2019)
        for yr in yrs:
            col = f"{scheme}_{yr}_role"
            ym = (df_sub[col].to_numpy() == "TEST")
            for (_stg, _tf), grp in df_sub.loc[ym].groupby(["strategy_tag", "tf"], sort=True):
                gi = grp.index.to_numpy(dtype=np.int64)
                ng = gi.size
                if ng == 0:
                    continue
                sg = scores_sub[gi]
                ord_desc = np.argsort(-sg, kind="mergesort")
                k65 = int(round(0.65 * ng))
                k75 = int(round(0.75 * ng))
                k50 = int(round(0.50 * ng))
                m65 = np.zeros(ng, dtype=np.int8)
                m75 = np.zeros(ng, dtype=np.int8)
                m50 = np.zeros(ng, dtype=np.int8)
                if k65 > 0:
                    m65[ord_desc[:k65]] = 1
                    q35[gi] = float(sg[ord_desc[k65 - 1]])
                else:
                    q35[gi] = float(np.max(sg) + 1.0)
                if k75 > 0:
                    m75[ord_desc[:k75]] = 1
                if k50 > 0:
                    m50[ord_desc[:k50]] = 1
                p65[gi] = m65
                p75[gi] = m75
                p50[gi] = m50
        return {
            "s_tilde_oof" if scheme == "cv4" else "s_tilde_eval": scores_sub,
            "q35_threshold": q35,
            "pass_p65": p65,
            "pass_p75": p75,
            "pass_p50": p50,
        }

    cal_full_cv4["B0_Random_Stratum"] = _exact_stratum_random_cal(df_prim, b0_s_cv4, "cv4")
    cal_full_wf["B0_Random_Stratum"] = _exact_stratum_random_cal(df_prim, b0_s_wf, "wf")
    cal_lf_cv4["B0_Random_Stratum"] = _exact_stratum_random_cal(df_prim_lf, b0_s_cv4[low_fric_mask], "cv4")
    cal_lf_wf["B0_Random_Stratum"] = _exact_stratum_random_cal(df_prim_lf, b0_s_wf[low_fric_mask], "wf")
    pgarb_cv4_by_model["B0_Random_Stratum"] = 1.0 - b0_s_cv4
    pgarb_wf_by_model["B0_Random_Stratum"] = 1.0 - b0_s_wf

    # 0b) Baseline `M0_Stratum_Friction`: score = -friction_r_2t through identical W=200 causal calibrator
    m0_s_all = apply_hash_tiebreaker(-fric_c5, hids_c5)
    m0_cv4_te = {yr: m0_s_all[df_prim[f"cv4_{yr}_role"].to_numpy() == "TEST"] for yr in (2016, 2017, 2018, 2019)}
    m0_cv4_tr = {yr: m0_s_all[df_prim[f"cv4_{yr}_role"].to_numpy() == "TRAIN"] for yr in (2016, 2017, 2018, 2019)}
    m0_wf_te = {yr: m0_s_all[df_prim[f"wf_{yr}_role"].to_numpy() == "TEST"] for yr in (2017, 2018, 2019)}
    m_wu16 = (df_prim["wf_2017_role"].to_numpy() == "TRAIN")

    cal_full_cv4["M0_Stratum_Friction"] = calibrate_all_17_strata_cv4_purged(df_prim, m0_cv4_te, m0_cv4_tr)
    cal_full_wf["M0_Stratum_Friction"] = calibrate_all_17_strata_rolling_wf(df_prim, m0_wf_te, m0_s_all[m_wu16], m_wu16)

    m0_s_lf = m0_s_all[low_fric_mask]
    m0_lf_cv4_te = {yr: m0_s_lf[df_prim_lf[f"cv4_{yr}_role"].to_numpy() == "TEST"] for yr in (2016, 2017, 2018, 2019)}
    m0_lf_cv4_tr = {yr: m0_s_lf[df_prim_lf[f"cv4_{yr}_role"].to_numpy() == "TRAIN"] for yr in (2016, 2017, 2018, 2019)}
    m0_lf_wf_te = {yr: m0_s_lf[df_prim_lf[f"wf_{yr}_role"].to_numpy() == "TEST"] for yr in (2017, 2018, 2019)}
    m_wu16_lf = (df_prim_lf["wf_2017_role"].to_numpy() == "TRAIN")
    cal_lf_cv4["M0_Stratum_Friction"] = calibrate_all_17_strata_cv4_purged(df_prim_lf, m0_lf_cv4_te, m0_lf_cv4_tr)
    cal_lf_wf["M0_Stratum_Friction"] = calibrate_all_17_strata_rolling_wf(df_prim_lf, m0_lf_wf_te, m0_s_lf[m_wu16_lf], m_wu16_lf)
    pgarb_cv4_by_model["M0_Stratum_Friction"] = fric_c5.copy()
    pgarb_wf_by_model["M0_Stratum_Friction"] = fric_c5.copy()

    # 1..12) Calibrate all 12 candidate models + evaluate High-Purity Benchmark & Near-Miss Rescue audits
    bench_audit_rows: List[Dict[str, Any]] = []
    nearmiss_audit_rows: List[Dict[str, Any]] = []

    for m_id in CANDIDATE_12_MODELS:
        cv4_te_dict: Dict[int, np.ndarray] = {}
        cv4_tr_ioof_dict: Dict[int, np.ndarray] = {}
        lf_cv4_te_dict: Dict[int, np.ndarray] = {}
        lf_cv4_tr_ioof_dict: Dict[int, np.ndarray] = {}
        pg_cv4_full = np.full(n_c5_p, np.nan, dtype=np.float64)

        bn_s_cv4 = np.full(n_bn_p, np.nan, dtype=np.float64)
        nm_s_cv4 = np.full(n_nm_p, np.nan, dtype=np.float64)

        for yr in (2016, 2017, 2018, 2019):
            fk = f"CV4_{yr}"
            res_m = fold_results[fk][m_id]
            m_te = (df_prim[f"cv4_{yr}_role"].to_numpy() == "TEST")
            m_tr = (df_prim[f"cv4_{yr}_role"].to_numpy() == "TRAIN")

            h_te = [hids_c5[i] for i in np.flatnonzero(m_te)]
            h_tr = [hids_c5[i] for i in np.flatnonzero(m_tr)]
            st_te = apply_hash_tiebreaker(res_m["te_score"], h_te)
            st_tr = apply_hash_tiebreaker(res_m["tr_c5_ioof_score"], h_tr)

            cv4_te_dict[yr] = st_te
            cv4_tr_ioof_dict[yr] = st_tr
            pg_cv4_full[m_te] = res_m["te_pgarb"]

            # Low-friction subset slices (zero retrain!)
            s_te_tmp = np.full(n_c5_p, np.nan, dtype=np.float64)
            s_te_tmp[m_te] = st_te
            s_tr_tmp = np.full(n_c5_p, np.nan, dtype=np.float64)
            s_tr_tmp[m_tr] = st_tr
            lf_cv4_te_dict[yr] = s_te_tmp[low_fric_mask][df_prim_lf[f"cv4_{yr}_role"].to_numpy() == "TEST"]
            lf_cv4_tr_ioof_dict[yr] = s_tr_tmp[low_fric_mask][df_prim_lf[f"cv4_{yr}_role"].to_numpy() == "TRAIN"]

            # Benchmark & NearMiss OOS scores in year `yr`
            m_bn_y = (df_bn_prim["year"].to_numpy() == yr)
            if bool(np.any(m_bn_y)):
                bn_s_cv4[m_bn_y] = apply_hash_tiebreaker(
                    res_m["bn_score"], [hids_bn[i] for i in np.flatnonzero(m_bn_y)]
                )
            m_nm_y = (df_nm_prim["year"].to_numpy() == yr) & (df_nm_prim[f"cv4_{yr}_role"].to_numpy() != "TRAIN")
            if bool(np.any(m_nm_y)):
                nm_s_cv4[m_nm_y] = apply_hash_tiebreaker(
                    res_m["nm_score"], [hids_nm[i] for i in np.flatnonzero(m_nm_y)]
                )

        cal_full_cv4[m_id] = calibrate_all_17_strata_cv4_purged(df_prim, cv4_te_dict, cv4_tr_ioof_dict)
        cal_lf_cv4[m_id] = calibrate_all_17_strata_cv4_purged(df_prim_lf, lf_cv4_te_dict, lf_cv4_tr_ioof_dict)
        pgarb_cv4_by_model[m_id] = pg_cv4_full

        # Rolling WF (2017..2019, warmed up strictly by Fold_WF_2017 2016 Inner 2-Fold OOF!)
        wf_te_dict: Dict[int, np.ndarray] = {}
        lf_wf_te_dict: Dict[int, np.ndarray] = {}
        pg_wf_full = np.full(n_c5_p, np.nan, dtype=np.float64)
        wf_2016_ioof: Optional[np.ndarray] = None
        lf_wf_2016_ioof: Optional[np.ndarray] = None

        for yr in (2017, 2018, 2019):
            fk = f"WF_{yr}"
            res_m = fold_results[fk][m_id]
            m_te = (df_prim[f"wf_{yr}_role"].to_numpy() == "TEST")
            m_tr = (df_prim[f"wf_{yr}_role"].to_numpy() == "TRAIN")
            st_te = apply_hash_tiebreaker(res_m["te_score"], [hids_c5[i] for i in np.flatnonzero(m_te)])
            wf_te_dict[yr] = st_te
            pg_wf_full[m_te] = res_m["te_pgarb"]

            s_te_tmp = np.full(n_c5_p, np.nan, dtype=np.float64)
            s_te_tmp[m_te] = st_te
            lf_wf_te_dict[yr] = s_te_tmp[low_fric_mask][df_prim_lf[f"wf_{yr}_role"].to_numpy() == "TEST"]

            if yr == 2017:
                st_wu16 = apply_hash_tiebreaker(res_m["tr_c5_ioof_score"], [hids_c5[i] for i in np.flatnonzero(m_tr)])
                wf_2016_ioof = st_wu16
                s_wu_tmp = np.full(n_c5_p, np.nan, dtype=np.float64)
                s_wu_tmp[m_tr] = st_wu16
                lf_wf_2016_ioof = s_wu_tmp[low_fric_mask][m_wu16_lf]

        assert wf_2016_ioof is not None and lf_wf_2016_ioof is not None
        cal_full_wf[m_id] = calibrate_all_17_strata_rolling_wf(df_prim, wf_te_dict, wf_2016_ioof, m_wu16)
        cal_lf_wf[m_id] = calibrate_all_17_strata_rolling_wf(df_prim_lf, lf_wf_te_dict, lf_wf_2016_ioof, m_wu16_lf)
        pgarb_wf_by_model[m_id] = pg_wf_full

        # Read-Only High-Purity Benchmark Audit (`P-H05` 429 + `S-E2_2L3L` 146 = 575 primary trades)
        # Compare each benchmark trade at timestamp t_b against the active causal q35 threshold on Core5 same-(tf, year) at <= t_b
        q35_cv4_c5 = cal_full_cv4[m_id]["q35_threshold"]
        bn_pass = np.zeros(n_bn_p, dtype=np.int8)
        for tf_v in ("10m", "15m", "30m", "60m"):
            m_c5_tf = (df_prim["tf"].to_numpy() == tf_v)
            ts_tf = df_prim.loc[m_c5_tf, "entry_close_ts"].to_numpy(dtype=np.int64)
            q_tf = q35_cv4_c5[m_c5_tf]
            ord_ts = np.argsort(ts_tf, kind="mergesort")
            ts_s = ts_tf[ord_ts]
            q_s = q_tf[ord_ts]
            for b_i in np.flatnonzero(df_bn_prim["tf"].to_numpy() == tf_v):
                tb = int(df_bn_prim["entry_close_ts"].iat[b_i])
                pos_b = int(np.searchsorted(ts_s, tb, side="right")) - 1
                pos_b = min(max(0, pos_b), ts_s.size - 1)
                bn_pass[b_i] = np.int8(1 if bn_s_cv4[b_i] >= q_s[pos_b] else 0)

        for b_tag, b_mask in (
            ("P-H05", df_bn_prim["strategy_tag"].to_numpy() == "P-H05"),
            ("S-E2_2L3L", df_bn_prim["strategy_tag"].to_numpy() == "S-E2_2L3L"),
            ("BENCHMARK_UNION_575", np.ones(n_bn_p, dtype=bool)),
        ):
            nb_sub = int(np.sum(b_mask))
            pm_b = (bn_pass[b_mask] == 1)
            rn_b = df_bn_prim.loc[b_mask, "net_2t_r"].to_numpy(dtype=np.float64)
            bench_audit_rows.append(
                {
                    "audit_section": "HIGH_PURITY_BENCHMARK_AUDIT",
                    "model_id": m_id,
                    "slice_tag": b_tag,
                    "n_base": nb_sub,
                    "n_keep_p65": int(np.sum(pm_b)),
                    "recall_or_keep_rate": round(float(np.mean(pm_b)), 6),
                    "base_garbage_rate": round(float(df_bn_prim.loc[b_mask, "y_garbage"].mean()), 6),
                    "kept_garbage_rate": round(float(df_bn_prim.loc[b_mask, "y_garbage"].to_numpy()[pm_b].mean()), 6) if np.any(pm_b) else "",
                    "base_mean_net_2t_r": round(float(np.mean(rn_b)), 6),
                    "kept_mean_net_2t_r": round(float(np.mean(rn_b[pm_b])), 6) if np.any(pm_b) else "",
                    "retained_total_net_r_pct": round(100.0 * float(np.sum(rn_b[pm_b])) / max(float(np.sum(rn_b)), 1e-9), 4),
                }
            )

        # Read-Only Near-Miss Rescue Audit (`Run48_D3_All` near-miss 5,527 primary rows evaluated OOS against Run48_D3_All causal q35 & q50)
        q50_cv4_c5 = cal_full_cv4[m_id]["q50_threshold"]
        nm_valid = np.isfinite(nm_s_cv4)
        nm_pass65 = np.zeros(n_nm_p, dtype=np.int8)
        nm_pass50 = np.zeros(n_nm_p, dtype=np.int8)
        for tf_v in ("10m", "15m", "30m", "60m"):
            m_r48_tf = (df_prim["strategy_tag"].to_numpy() == "Run48_D3_All") & (df_prim["tf"].to_numpy() == tf_v)
            ts_tf = df_prim.loc[m_r48_tf, "entry_close_ts"].to_numpy(dtype=np.int64)
            q35_tf = q35_cv4_c5[m_r48_tf]
            q50_tf = q50_cv4_c5[m_r48_tf]
            ord_ts = np.argsort(ts_tf, kind="mergesort")
            ts_s, q35_s, q50_s = ts_tf[ord_ts], q35_tf[ord_ts], q50_tf[ord_ts]
            for ni in np.flatnonzero((df_nm_prim["tf"].to_numpy() == tf_v) & nm_valid):
                tn = int(df_nm_prim["entry_close_ts"].iat[ni])
                pos_n = min(max(0, int(np.searchsorted(ts_s, tn, side="right")) - 1), ts_s.size - 1)
                nm_pass65[ni] = np.int8(1 if nm_s_cv4[ni] >= q35_s[pos_n] else 0)
                nm_pass50[ni] = np.int8(1 if nm_s_cv4[ni] >= q50_s[pos_n] else 0)

        rn_nm_v = df_nm_prim.loc[nm_valid, "net_2t_r"].to_numpy(dtype=np.float64)
        yg_nm_v = df_nm_prim.loc[nm_valid, "y_garbage"].to_numpy(dtype=np.float64)
        p50_v = (nm_pass50[nm_valid] == 1)
        nearmiss_audit_rows.append(
            {
                "audit_section": "NEAR_MISS_RESCUE_AUDIT_TOP50",
                "model_id": m_id,
                "slice_tag": "Run48_D3_NearMiss_OOS_Top50_Threshold",
                "n_base": int(np.sum(nm_valid)),
                "n_keep_p65": int(np.sum(p50_v)),
                "recall_or_keep_rate": round(float(np.mean(p50_v)), 6),
                "base_garbage_rate": round(float(np.mean(yg_nm_v)), 6),
                "kept_garbage_rate": round(float(np.mean(yg_nm_v[p50_v])), 6) if np.any(p50_v) else "",
                "base_mean_net_2t_r": round(float(np.mean(rn_nm_v)), 6),
                "kept_mean_net_2t_r": round(float(np.mean(rn_nm_v[p50_v])), 6) if np.any(p50_v) else "",
                "retained_total_net_r_pct": "",
            }
        )

    # ------------------------------------------------------------------
    # Write `predictions/oof_s2_all_models.parquet` (14 models x (58,846 cv4 + 43,385 wf))
    # ------------------------------------------------------------------
    print("[Task C S2] Writing predictions/oof_s2_all_models.parquet...", flush=True)
    oof_chunks: List[pd.DataFrame] = []
    cap3_c5 = np.clip(df_prim["net_2t_r"].to_numpy(dtype=np.float64), -1.2, 3.0)
    cv4_fold_labels = np.full(n_c5_p, "", dtype=object)
    for yr in (2016, 2017, 2018, 2019):
        cv4_fold_labels[df_prim[f"cv4_{yr}_role"].to_numpy() == "TEST"] = f"Fold_CV4_{yr}"
    wf_fold_labels = np.full(n_c5_p, "", dtype=object)
    for yr in (2017, 2018, 2019):
        wf_fold_labels[df_prim[f"wf_{yr}_role"].to_numpy() == "TEST"] = f"Fold_WF_{yr}"

    # Map lf pass_p65 back to full index (-1 on high-friction rows)
    for m_id in ALL_14_EVAL_MODELS:
        p65_lf_on_full_cv4 = np.full(n_c5_p, -1, dtype=np.int8)
        p65_lf_on_full_cv4[lf_pos_in_full] = cal_lf_cv4[m_id]["pass_p65"]

        c_cv4 = cal_full_cv4[m_id]
        oof_chunks.append(
            pd.DataFrame(
                {
                    "model_id": pd.Categorical([m_id] * n_c5_p),
                    "eval_scheme": pd.Categorical(["cv4_purged"] * n_c5_p),
                    "fold_id": cv4_fold_labels,
                    "sample_hash_id": df_prim["sample_hash_id"].values,
                    "is_near_miss": np.zeros(n_c5_p, dtype=np.int8),
                    "wave_cluster_id": df_prim["wave_cluster_id_primary"].to_numpy(dtype=np.int32),
                    "sector_id": df_prim["sector_id"].values,
                    "in_35k_subpool": df_prim["in_35k_subpool"].to_numpy(dtype=np.int8),
                    "entry_ts": df_prim["entry_close_ts"].to_numpy(dtype=np.int64),
                    "exit_ts": df_prim["exit_close_ts"].to_numpy(dtype=np.int64),
                    "entry_trading_date": df_prim["entry_trading_date"].values,
                    "year": df_prim["year"].to_numpy(dtype=np.int16),
                    "side": df_prim["side"].to_numpy(dtype=np.int8),
                    "tf": df_prim["tf"].values,
                    "symbol": df_prim["symbol"].values,
                    "strategy_tag": df_prim["strategy_tag"].values,
                    "friction_r_2t": df_prim["friction_r_2t"].to_numpy(dtype=np.float32),
                    "risk_ticks_audit": df_prim["risk_ticks_audit"].to_numpy(dtype=np.float32),
                    "stop_rmb": df_prim["stop_rmb"].to_numpy(dtype=np.float32),
                    "score": c_cv4["s_tilde_oof"],
                    "prob_garbage": pgarb_cv4_by_model[m_id],
                    "causal_q35_threshold": c_cv4["q35_threshold"],
                    "pass_p65": c_cv4["pass_p65"],
                    "pass_p75": c_cv4["pass_p75"],
                    "pass_p50": c_cv4["pass_p50"],
                    "pass_p65_fric025": p65_lf_on_full_cv4,
                    "y_garbage": df_prim["y_garbage"].to_numpy(dtype=np.int8),
                    "y_fattail": df_prim["y_fattail_barrier"].to_numpy(dtype=np.int8),
                    "y_fattail_realized": df_prim["y_fattail_realized"].to_numpy(dtype=np.int8),
                    "net_r_2t": df_prim["net_2t_r"].to_numpy(dtype=np.float64),
                    "net_r_cap3": cap3_c5,
                }
            )
        )

        p65_lf_on_full_wf = np.full(n_c5_p, -1, dtype=np.int8)
        p65_lf_on_full_wf[lf_pos_in_full] = cal_lf_wf[m_id]["pass_p65"]
        c_wf = cal_full_wf[m_id]
        wm = wf_eval_mask_full
        n_wm = int(np.sum(wm))
        oof_chunks.append(
            pd.DataFrame(
                {
                    "model_id": pd.Categorical([m_id] * n_wm),
                    "eval_scheme": pd.Categorical(["rolling_wf"] * n_wm),
                    "fold_id": wf_fold_labels[wm],
                    "sample_hash_id": df_prim["sample_hash_id"].values[wm],
                    "is_near_miss": np.zeros(n_wm, dtype=np.int8),
                    "wave_cluster_id": df_prim["wave_cluster_id_primary"].to_numpy(dtype=np.int32)[wm],
                    "sector_id": df_prim["sector_id"].values[wm],
                    "in_35k_subpool": df_prim["in_35k_subpool"].to_numpy(dtype=np.int8)[wm],
                    "entry_ts": df_prim["entry_close_ts"].to_numpy(dtype=np.int64)[wm],
                    "exit_ts": df_prim["exit_close_ts"].to_numpy(dtype=np.int64)[wm],
                    "entry_trading_date": df_prim["entry_trading_date"].values[wm],
                    "year": df_prim["year"].to_numpy(dtype=np.int16)[wm],
                    "side": df_prim["side"].to_numpy(dtype=np.int8)[wm],
                    "tf": df_prim["tf"].values[wm],
                    "symbol": df_prim["symbol"].values[wm],
                    "strategy_tag": df_prim["strategy_tag"].values[wm],
                    "friction_r_2t": df_prim["friction_r_2t"].to_numpy(dtype=np.float32)[wm],
                    "risk_ticks_audit": df_prim["risk_ticks_audit"].to_numpy(dtype=np.float32)[wm],
                    "stop_rmb": df_prim["stop_rmb"].to_numpy(dtype=np.float32)[wm],
                    "score": c_wf["s_tilde_eval"][wm],
                    "prob_garbage": pgarb_wf_by_model[m_id][wm],
                    "causal_q35_threshold": c_wf["q35_threshold"][wm],
                    "pass_p65": c_wf["pass_p65"][wm],
                    "pass_p75": c_wf["pass_p75"][wm],
                    "pass_p50": c_wf["pass_p50"][wm],
                    "pass_p65_fric025": p65_lf_on_full_wf[wm],
                    "y_garbage": df_prim["y_garbage"].to_numpy(dtype=np.int8)[wm],
                    "y_fattail": df_prim["y_fattail_barrier"].to_numpy(dtype=np.int8)[wm],
                    "y_fattail_realized": df_prim["y_fattail_realized"].to_numpy(dtype=np.int8)[wm],
                    "net_r_2t": df_prim["net_2t_r"].to_numpy(dtype=np.float64)[wm],
                    "net_r_cap3": cap3_c5[wm],
                }
            )
        )

    df_oof_all = pd.concat(oof_chunks, ignore_index=True)
    oof_fp = WO3_ROOT / "predictions" / "oof_s2_all_models.parquet"
    df_oof_all.to_parquet(oof_fp, index=False, compression="zstd")
    oof_sha256 = _sha256_file(oof_fp)
    oof_rows_total = len(df_oof_all)
    oof_bytes = int(oof_fp.stat().st_size)
    del df_oof_all, oof_chunks
    pa.default_memory_pool().release_unused()
    gc.collect()

    # ------------------------------------------------------------------
    # Section 4.3: 5-Gate Evaluation on Dual Domains (`ALL_PRIMARY_GE4_TICKS` & `MAIN_LOW_FRICTION_LE_025R`)
    # ------------------------------------------------------------------
    def _evaluate_domain_5_gates(
        domain_name: str,
        df_dom: pd.DataFrame,
        cal_cv4_dom: Dict[str, Dict[str, np.ndarray]],
        cal_wf_dom: Dict[str, Dict[str, np.ndarray]],
        wf_mask_dom: np.ndarray,
        pg_cv4_map: Dict[str, np.ndarray],
        pg_wf_map: Dict[str, np.ndarray],
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
        n_dom = len(df_dom)
        cids_d = df_dom["wave_cluster_id_primary"].to_numpy(dtype=np.int64)
        ts_d = df_dom["entry_close_ts"].to_numpy(dtype=np.int64)
        yg_d = df_dom["y_garbage"].to_numpy(dtype=np.float64)
        yfb_d = df_dom["y_fattail_barrier"].to_numpy(dtype=np.float64)
        yfr_d = df_dom["y_fattail_realized"].to_numpy(dtype=np.float64)
        rn_d = df_dom["net_2t_r"].to_numpy(dtype=np.float64)
        rc_d = np.clip(rn_d, -1.2, 3.0)
        gr_d = df_dom["gross_r"].to_numpy(dtype=np.float64)
        yrs_d = df_dom["year"].to_numpy(dtype=np.int32)
        syms_d = df_dom["symbol"].to_numpy()
        stgs_d = df_dom["strategy_tag"].to_numpy()

        # Chronological wave cluster ordering for R-Calmar & paired bootstrap (`B = 2,000`)
        cl_min = pd.DataFrame({"cid": cids_d, "ts": ts_d}).groupby("cid", sort=True)["ts"].min()
        chrono_cl = sorted(cl_min.index.tolist(), key=lambda c: (int(cl_min.loc[c]), int(c)))
        n_cl_d = len(chrono_cl)
        c_map = {int(c): i for i, c in enumerate(chrono_cl)}
        c_pos = np.array([c_map[int(c)] for c in cids_d], dtype=np.int64)

        rng_b = np.random.default_rng(S2_BOOT_SEED)
        draws = rng_b.integers(0, n_cl_d, size=(S2_BOOT_REPS, n_cl_d))
        mult_cv4 = np.zeros((S2_BOOT_REPS, n_cl_d), dtype=np.float64)
        np.add.at(mult_cv4, (np.arange(S2_BOOT_REPS)[:, None], draws), 1.0)

        # WF cluster bootstrap draws (`2017..2019`)
        cids_wf = cids_d[wf_mask_dom]
        ts_wf = ts_d[wf_mask_dom]
        cl_min_wf = pd.DataFrame({"cid": cids_wf, "ts": ts_wf}).groupby("cid", sort=True)["ts"].min()
        chrono_cl_wf = sorted(cl_min_wf.index.tolist(), key=lambda c: (int(cl_min_wf.loc[c]), int(c)))
        n_cl_wf = len(chrono_cl_wf)
        c_map_wf = {int(c): i for i, c in enumerate(chrono_cl_wf)}
        c_pos_wf = np.array([c_map_wf[int(c)] for c in cids_wf], dtype=np.int64)
        draws_wf = rng_b.integers(0, n_cl_wf, size=(S2_BOOT_REPS, n_cl_wf))
        mult_wf = np.zeros((S2_BOOT_REPS, n_cl_wf), dtype=np.float64)
        np.add.at(mult_wf, (np.arange(S2_BOOT_REPS)[:, None], draws_wf), 1.0)

        # Qualified symbols S_eval (`N_eff,s >= 20`)
        qual_syms: List[str] = []
        for s_u in sorted(set(syms_d.tolist())):
            ne_s = int(compute_neff_w10(df_dom.loc[syms_d == s_u]))
            if ne_s >= 20:
                qual_syms.append(str(s_u))
        n_seval = len(qual_syms)
        req_sym_garb = int(math.ceil((2.0 / 3.0) * n_seval))
        req_sym_cap3 = int(math.ceil(0.60 * n_seval))

        # Precompute B0 & M0 cluster sums for Gate G5 paired comparisons
        def _cl_kept_stats(pm_arr: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
            pm_f = (pm_arr == 1).astype(np.float64)
            nk = np.bincount(c_pos, weights=pm_f, minlength=n_cl_d)
            gk = np.bincount(c_pos, weights=pm_f * yg_d, minlength=n_cl_d)
            rck = np.bincount(c_pos, weights=pm_f * rc_d, minlength=n_cl_d)
            return nk, gk, rck

        nb_cl = np.bincount(c_pos, minlength=n_cl_d).astype(np.float64)
        gb_cl = np.bincount(c_pos, weights=yg_d, minlength=n_cl_d)
        rcb_cl = np.bincount(c_pos, weights=rc_d, minlength=n_cl_d)

        nk_b0, gk_b0, rck_b0 = _cl_kept_stats(cal_cv4_dom["B0_Random_Stratum"]["pass_p65"])
        nk_m0, gk_m0, rck_m0 = _cl_kept_stats(cal_cv4_dom["M0_Stratum_Friction"]["pass_p65"])

        boot_nb = np.maximum(np.sum(nb_cl[draws], axis=1), 1.0)
        boot_garb_b0 = np.sum(gk_b0[draws], axis=1) / np.maximum(np.sum(nk_b0[draws], axis=1), 1.0)
        boot_cap3_b0 = np.sum(rck_b0[draws], axis=1) / np.maximum(np.sum(nk_b0[draws], axis=1), 1.0)
        boot_garb_m0 = np.sum(gk_m0[draws], axis=1) / np.maximum(np.sum(nk_m0[draws], axis=1), 1.0)
        boot_cap3_m0 = np.sum(rck_m0[draws], axis=1) / np.maximum(np.sum(nk_m0[draws], axis=1), 1.0)

        # Precompute AUC_garbage bootstrap vectors on cv4 & wf for all 12 candidate models (for Gate G5 & M1 verdict)
        auc_cv4_obs: Dict[str, float] = {}
        auc_wf_obs: Dict[str, float] = {}
        auc_cv4_boot: Dict[str, np.ndarray] = {}
        auc_wf_boot: Dict[str, np.ndarray] = {}

        for m_id in ALL_14_EVAL_MODELS:
            pg_c = pg_cv4_map[m_id]
            auc_cv4_obs[m_id] = float(roc_auc_score(yg_d, pg_c))
            pg_w = pg_wf_map[m_id][wf_mask_dom]
            auc_wf_obs[m_id] = float(roc_auc_score(yg_d[wf_mask_dom], pg_w))
            if m_id in CANDIDATE_12_MODELS:
                sd_c, yd_c, cd_c, tie_c = _prebuild_exact_auc_buckets_for_paired(yg_d, pg_c, c_pos, n_cl_d)
                auc_cv4_boot[m_id] = _weighted_auc_from_mult_chunks(mult_cv4, sd_c, yd_c, cd_c, tie_c)
                sd_w, yd_w, cd_w, tie_w = _prebuild_exact_auc_buckets_for_paired(
                    yg_d[wf_mask_dom], pg_w, c_pos_wf, n_cl_wf
                )
                auc_wf_boot[m_id] = _weighted_auc_from_mult_chunks(mult_wf, sd_w, yd_w, cd_w, tie_w)

        best_tab_cv4_id = max(TABULAR_8_MODELS, key=lambda m: auc_cv4_obs[m])
        best_tab_wf_id = max(TABULAR_8_MODELS, key=lambda m: auc_wf_obs[m])

        # First pass over 12 candidate models: collect raw G1 p-values for unified `q_15` & `q_12`
        raw_p_garb_12: List[float] = []
        raw_p_cap3_12: List[float] = []
        raw_p_joint_12: List[float] = []
        per_model_boot: Dict[str, Dict[str, Any]] = {}

        for m_id in ALL_14_EVAL_MODELS:
            pm_cv4 = cal_cv4_dom[m_id]["pass_p65"]
            nk_m, gk_m, rck_m = _cl_kept_stats(pm_cv4)
            boot_nk = np.maximum(np.sum(nk_m[draws], axis=1), 1.0)
            boot_garb_m = np.sum(gk_m[draws], axis=1) / boot_nk
            boot_cap3_m = np.sum(rck_m[draws], axis=1) / boot_nk

            boot_d_garb = boot_garb_m - (np.sum(gb_cl[draws], axis=1) / boot_nb)
            boot_d_cap3 = boot_cap3_m - (np.sum(rcb_cl[draws], axis=1) / boot_nb)

            p_garb = float((1 + int(np.sum(boot_d_garb >= 0.0))) / float(S2_BOOT_REPS + 1))
            p_cap3 = float((1 + int(np.sum(boot_d_cap3 <= 0.0))) / float(S2_BOOT_REPS + 1))
            p_joint = max(p_garb, p_cap3)

            # Paired vs B0 & M0 (Gate G5)
            p_vs_b0_garb = float((1 + int(np.sum((boot_garb_m - boot_garb_b0) >= 0.0))) / float(S2_BOOT_REPS + 1))
            p_vs_b0_cap3 = float((1 + int(np.sum((boot_cap3_m - boot_cap3_b0) <= 0.0))) / float(S2_BOOT_REPS + 1))
            p_vs_m0_garb = float((1 + int(np.sum((boot_garb_m - boot_garb_m0) >= 0.0))) / float(S2_BOOT_REPS + 1))
            p_vs_m0_cap3 = float((1 + int(np.sum((boot_cap3_m - boot_cap3_m0) <= 0.0))) / float(S2_BOOT_REPS + 1))

            per_model_boot[m_id] = {
                "p_garb": p_garb,
                "p_cap3": p_cap3,
                "p_joint": p_joint,
                "ci95_d_garb_pp": [round(100.0 * float(x), 4) for x in np.quantile(boot_d_garb, [0.025, 0.975])],
                "ci95_d_cap3": [round(float(x), 6) for x in np.quantile(boot_d_cap3, [0.025, 0.975])],
                "p_vs_b0": max(p_vs_b0_garb, p_vs_b0_cap3),
                "p_vs_m0": max(p_vs_m0_garb, p_vs_m0_cap3),
                "p_vs_m0_garb": p_vs_m0_garb,
                "p_vs_m0_cap3": p_vs_m0_cap3,
            }
            if m_id in CANDIDATE_12_MODELS:
                raw_p_garb_12.append(p_garb)
                raw_p_cap3_12.append(p_cap3)
                raw_p_joint_12.append(p_joint)

        # Statutory 15-ticket BH-FDR (`D0` 3 tickets + `S2` 12 tickets) & co-disclosed 12-ticket BH-FDR
        q15_garb_all = bh_fdr_adjust_with_total_m(d0_p_3 + raw_p_garb_12, m_total=15)[3:]
        q15_cap3_all = bh_fdr_adjust_with_total_m(d0_p_3 + raw_p_cap3_12, m_total=15)[3:]
        q15_joint_all = bh_fdr_adjust_with_total_m(d0_p_3 + raw_p_joint_12, m_total=15)[3:]

        q12_garb_all = bh_fdr_adjust_with_total_m(raw_p_garb_12, m_total=12)
        q12_cap3_all = bh_fdr_adjust_with_total_m(raw_p_cap3_12, m_total=12)
        q12_joint_all = bh_fdr_adjust_with_total_m(raw_p_joint_12, m_total=12)

        q_map: Dict[str, Dict[str, float]] = {}
        for idx_c, m_id in enumerate(CANDIDATE_12_MODELS):
            q_map[m_id] = {
                "q15_garb": q15_garb_all[idx_c],
                "q15_cap3": q15_cap3_all[idx_c],
                "q15_joint": q15_joint_all[idx_c],
                "q12_garb": q12_garb_all[idx_c],
                "q12_cap3": q12_cap3_all[idx_c],
                "q12_joint": q12_joint_all[idx_c],
            }

        gate_rows: List[Dict[str, Any]] = []
        breakdown_rows: List[Dict[str, Any]] = []
        seq_m1_audit: Dict[str, Any] = {}

        base_rn_cv4 = float(np.mean(rn_d))
        base_rc_cv4 = float(np.mean(rc_d))
        base_garb_cv4 = float(np.mean(yg_d))
        base_rn_wf = float(np.mean(rn_d[wf_mask_dom]))
        base_garb_wf = float(np.mean(yg_d[wf_mask_dom]))

        n_fatb_cv4 = max(1, int(np.sum(yfb_d == 1)))
        n_fatr_cv4 = max(1, int(np.sum(yfr_d == 1)))
        n_fatb_wf = max(1, int(np.sum(yfb_d[wf_mask_dom] == 1)))
        n_fatr_wf = max(1, int(np.sum(yfr_d[wf_mask_dom] == 1)))

        for m_id in ALL_14_EVAL_MODELS:
            is_cand = m_id in CANDIDATE_12_MODELS
            is_seq = m_id in SEQ_4_MODELS
            pm_cv4 = (cal_cv4_dom[m_id]["pass_p65"] == 1)
            pm_wf_full = (cal_wf_dom[m_id]["pass_p65"] == 1)
            pm_wf = pm_wf_full[wf_mask_dom]

            # CV4 metrics
            kr_cv4 = float(np.mean(pm_cv4))
            f_garb_cv4 = float(np.mean(yg_d[pm_cv4]))
            d_garb_pp_cv4 = 100.0 * (f_garb_cv4 - base_garb_cv4)
            f_rc_cv4 = float(np.mean(rc_d[pm_cv4]))
            d_rc_cv4 = f_rc_cv4 - base_rc_cv4
            f_rn_cv4 = float(np.mean(rn_d[pm_cv4]))
            d_rn_cv4 = f_rn_cv4 - base_rn_cv4

            # Rolling WF 2017-2019 metrics + R-Calmar
            rn_wf_sub = rn_d[wf_mask_dom]
            yg_wf_sub = yg_d[wf_mask_dom]
            kr_wf = float(np.mean(pm_wf))
            f_garb_wf = float(np.mean(yg_wf_sub[pm_wf]))
            d_garb_pp_wf = 100.0 * (f_garb_wf - base_garb_wf)
            f_rn_wf = float(np.mean(rn_wf_sub[pm_wf]))
            d_rn_wf = f_rn_wf - base_rn_wf

            cl_rk_wf = np.bincount(c_pos_wf, weights=pm_wf.astype(np.float64) * rn_wf_sub, minlength=n_cl_wf)
            p95_dd_wf = float(np.quantile(_max_drawdown_batch_2d(mult_wf * cl_rk_wf[None, :]), 0.95))
            ann_net_r_wf = float(np.sum(rn_wf_sub[pm_wf])) / 3.0
            r_calmar_wf = ann_net_r_wf / max(p95_dd_wf, 1e-9)

            # Fat-tail recalls (Gate G3)
            rec_fatb_cv4 = 100.0 * float(np.sum(pm_cv4 & (yfb_d == 1))) / float(n_fatb_cv4)
            rec_fatr_cv4 = 100.0 * float(np.sum(pm_cv4 & (yfr_d == 1))) / float(n_fatr_cv4)
            rec_fatb_wf = 100.0 * float(np.sum(pm_wf & (yfb_d[wf_mask_dom] == 1))) / float(n_fatb_wf)
            rec_fatr_wf = 100.0 * float(np.sum(pm_wf & (yfr_d[wf_mask_dom] == 1))) / float(n_fatr_wf)

            # Symbol consistency (Gate G4a)
            sym_garb_down = 0
            sym_cap3_up = 0
            for s_u in qual_syms:
                ms = (syms_d == s_u)
                ms_k = ms & pm_cv4
                if not np.any(ms_k):
                    continue
                dg_s = float(np.mean(yg_d[ms_k]) - np.mean(yg_d[ms]))
                dc_s = float(np.mean(rc_d[ms_k]) - np.mean(rc_d[ms]))
                if dg_s < 0.0:
                    sym_garb_down += 1
                if dc_s > 0.0:
                    sym_cap3_up += 1
                if domain_name == "ALL_PRIMARY_GE4_TICKS" and m_id in ("M0_Stratum_Friction", "L1_Logit_L2_Dual", "L1_ElasticNet_SAS48_Dual", "L2_ShallowGBDT_Dual", "L2_EqualRankBlend_L1L2", "Seq2_Conv1D_PlusTab_Dual"):
                    breakdown_rows.append(
                        {
                            "audit_section": "QUALIFIED_SYMBOL_CV4",
                            "model_id": m_id,
                            "slice_tag": s_u,
                            "n_base": int(np.sum(ms)),
                            "n_keep_p65": int(np.sum(ms_k)),
                            "recall_or_keep_rate": round(float(np.mean(pm_cv4[ms])), 6),
                            "base_garbage_rate": round(float(np.mean(yg_d[ms])), 6),
                            "kept_garbage_rate": round(float(np.mean(yg_d[ms_k])), 6),
                            "base_mean_net_2t_r": round(float(np.mean(rn_d[ms])), 6),
                            "kept_mean_net_2t_r": round(float(np.mean(rn_d[ms_k])), 6),
                            "retained_total_net_r_pct": round(100.0 * dg_s, 4),
                        }
                    )

            # Yearly WF consistency (Gate G4b)
            wf_yr_deltas: Dict[int, float] = {}
            for yr in (2017, 2018, 2019):
                my = (yrs_d == yr) & wf_mask_dom
                my_k = my & pm_wf_full
                wf_yr_deltas[yr] = float(np.mean(rn_d[my_k]) - np.mean(rn_d[my])) if np.any(my_k) else -999.0
            wf_pos_yrs = sum(1 for v in wf_yr_deltas.values() if v > 0.0)
            wf_worst_yr_d = min(wf_yr_deltas.values())

            # Major 4 seats internal consistency (Gate G4c) & Run48_D3_All standalone record
            major_seats_ok = True
            r48_d_garb_pp = 0.0
            r48_d_rn = 0.0
            for stg in sorted(set(stgs_d.tolist())):
                mst = (stgs_d == stg)
                mst_k = mst & pm_cv4
                dg_st_pp = 100.0 * (float(np.mean(yg_d[mst_k]) - np.mean(yg_d[mst]))) if np.any(mst_k) else 999.0
                drn_st = (float(np.mean(rn_d[mst_k]) - np.mean(rn_d[mst]))) if np.any(mst_k) else -999.0
                if stg in MAJOR_4_SEATS:
                    if not (dg_st_pp <= -2.5 and drn_st > 0.0 and drn_st >= -0.020):
                        major_seats_ok = False
                if stg == "Run48_D3_All":
                    r48_d_garb_pp = dg_st_pp
                    r48_d_rn = drn_st
                if domain_name == "ALL_PRIMARY_GE4_TICKS":
                    breakdown_rows.append(
                        {
                            "audit_section": "SEAT_BREAKDOWN_CV4" if stg != "Run48_D3_All" else "RUN48_D3_ALL_STANDALONE_CV4",
                            "model_id": m_id,
                            "slice_tag": stg,
                            "n_base": int(np.sum(mst)),
                            "n_keep_p65": int(np.sum(mst_k)),
                            "recall_or_keep_rate": round(float(np.mean(pm_cv4[mst])), 6),
                            "base_garbage_rate": round(float(np.mean(yg_d[mst])), 6),
                            "kept_garbage_rate": round(float(np.mean(yg_d[mst_k])), 6) if np.any(mst_k) else "",
                            "base_mean_net_2t_r": round(float(np.mean(rn_d[mst])), 6),
                            "kept_mean_net_2t_r": round(float(np.mean(rn_d[mst_k])), 6) if np.any(mst_k) else "",
                            "retained_total_net_r_pct": round(dg_st_pp, 4),
                        }
                    )

            mb = per_model_boot[m_id]
            if not is_cand:
                g1 = g2 = g3 = g4 = g5 = all5 = False
                q15_g = q15_c = q15_j = q12_g = q12_c = q12_j = ""
                seq_beats_tab_015 = False
            else:
                qm = q_map[m_id]
                q15_g = round(qm["q15_garb"], 6)
                q15_c = round(qm["q15_cap3"], 6)
                q15_j = round(qm["q15_joint"], 6)
                q12_g = round(qm["q12_garb"], 6)
                q12_c = round(qm["q12_cap3"], 6)
                q12_j = round(qm["q12_joint"], 6)

                # Gate G1: delta_garb <= -4.0pp & delta_cap3 >= +0.035R & statutory q_15 <= 0.05
                g1 = bool(
                    d_garb_pp_cv4 <= -4.0
                    and d_rc_cv4 >= 0.035
                    and qm["q15_garb"] <= 0.05
                    and qm["q15_cap3"] <= 0.05
                )

                # Gate G2: BOTH rolling_wf & cv4_purged delta_net_2t >= +0.040R, and abs filt_net_2t >= +0.050R when base < 0
                g2_cv4_ok = (d_rn_cv4 >= 0.040) and (
                    (f_rn_cv4 >= 0.050) if base_rn_cv4 < 0.0 else (np.sum(rn_d[pm_cv4]) >= 0.85 * np.sum(rn_d))
                )
                g2_wf_ok = (d_rn_wf >= 0.040) and (
                    (f_rn_wf >= 0.050)
                    if base_rn_wf < 0.0
                    else (np.sum(rn_wf_sub[pm_wf]) >= 0.85 * np.sum(rn_wf_sub))
                )
                g2 = bool(g2_cv4_ok and g2_wf_ok)

                # Gate G3: barrier & realized fat-tail recall >= 78.0% on cv4 (and wf)
                g3 = bool(
                    rec_fatb_cv4 >= 78.0
                    and rec_fatr_cv4 >= 78.0
                    and rec_fatb_wf >= 78.0
                    and rec_fatr_wf >= 78.0
                )

                # Gate G4: symbol + cross-year + 4 major seats
                g4 = bool(
                    sym_garb_down >= req_sym_garb
                    and sym_cap3_up >= req_sym_cap3
                    and wf_pos_yrs >= 2
                    and wf_worst_yr_d >= -0.020
                    and major_seats_ok
                )

                # Gate G5: tabular beats B0 & M0 (p <= 0.05); seq must additionally beat best tabular & Seq3 by >= +0.015 AUC_garbage (p < 0.05) on BOTH cv4 & wf
                beats_b0_m0 = bool(mb["p_vs_b0"] <= 0.05 and mb["p_vs_m0"] <= 0.05)
                if not is_seq:
                    seq_beats_tab_015 = False
                    g5 = beats_b0_m0
                else:
                    d_auc_tab_cv4 = auc_cv4_obs[m_id] - auc_cv4_obs[best_tab_cv4_id]
                    d_auc_tab_wf = auc_wf_obs[m_id] - auc_wf_obs[best_tab_wf_id]
                    p_tab_cv4 = float(
                        (1 + int(np.sum((auc_cv4_boot[m_id] - auc_cv4_boot[best_tab_cv4_id]) <= 0.0)))
                        / float(S2_BOOT_REPS + 1)
                    )
                    p_tab_wf = float(
                        (1 + int(np.sum((auc_wf_boot[m_id] - auc_wf_boot[best_tab_wf_id]) <= 0.0)))
                        / float(S2_BOOT_REPS + 1)
                    )
                    d_auc_s3_cv4 = auc_cv4_obs[m_id] - auc_cv4_obs["Seq3_TimeShuffle_Placebo"]
                    d_auc_s3_wf = auc_wf_obs[m_id] - auc_wf_obs["Seq3_TimeShuffle_Placebo"]
                    p_s3_cv4 = float(
                        (1 + int(np.sum((auc_cv4_boot[m_id] - auc_cv4_boot["Seq3_TimeShuffle_Placebo"]) <= 0.0)))
                        / float(S2_BOOT_REPS + 1)
                    )
                    p_s3_wf = float(
                        (1 + int(np.sum((auc_wf_boot[m_id] - auc_wf_boot["Seq3_TimeShuffle_Placebo"]) <= 0.0)))
                        / float(S2_BOOT_REPS + 1)
                    )
                    seq_beats_tab_015 = bool(
                        m_id != "Seq3_TimeShuffle_Placebo"
                        and d_auc_tab_cv4 >= 0.015
                        and d_auc_tab_wf >= 0.015
                        and p_tab_cv4 < 0.05
                        and p_tab_wf < 0.05
                        and d_auc_s3_cv4 >= 0.015
                        and d_auc_s3_wf >= 0.015
                        and p_s3_cv4 < 0.05
                        and p_s3_wf < 0.05
                    )
                    g5 = bool(beats_b0_m0 and seq_beats_tab_015)
                    seq_m1_audit[m_id] = {
                        "auc_garbage_cv4": round(auc_cv4_obs[m_id], 6),
                        "best_tabular_cv4_id": best_tab_cv4_id,
                        "best_tabular_auc_cv4": round(auc_cv4_obs[best_tab_cv4_id], 6),
                        "delta_auc_vs_best_tabular_cv4": round(d_auc_tab_cv4, 6),
                        "p_vs_best_tabular_cv4": round(p_tab_cv4, 6),
                        "auc_garbage_wf": round(auc_wf_obs[m_id], 6),
                        "best_tabular_wf_id": best_tab_wf_id,
                        "best_tabular_auc_wf": round(auc_wf_obs[best_tab_wf_id], 6),
                        "delta_auc_vs_best_tabular_wf": round(d_auc_tab_wf, 6),
                        "p_vs_best_tabular_wf": round(p_tab_wf, 6),
                        "delta_auc_vs_seq3_placebo_cv4": round(d_auc_s3_cv4, 6),
                        "delta_auc_vs_seq3_placebo_wf": round(d_auc_s3_wf, 6),
                        "passes_m1_unlock_threshold_0p015": seq_beats_tab_015,
                    }

                all5 = bool(g1 and g2 and g3 and g4 and g5)

            gate_rows.append(
                {
                    "domain": domain_name,
                    "model_id": m_id,
                    "is_candidate_ticket": int(is_cand),
                    "model_tier": "BASELINE" if not is_cand else ("SEQ_L3" if is_seq else "TABULAR_L1_L2"),
                    "n_cv4_base": n_dom,
                    "keep_rate_cv4": round(kr_cv4, 6),
                    "keep_rate_wf": round(kr_wf, 6),
                    "auc_garbage_cv4": round(auc_cv4_obs[m_id], 6),
                    "auc_garbage_wf": round(auc_wf_obs[m_id], 6),
                    "delta_garbage_pp_cv4": round(d_garb_pp_cv4, 4),
                    "delta_garbage_pp_wf": round(d_garb_pp_wf, 4),
                    "delta_cap3_r_cv4": round(d_rc_cv4, 6),
                    "p_garb_lt0_cv4": round(mb["p_garb"], 6),
                    "p_cap3_gt0_cv4": round(mb["p_cap3"], 6),
                    "q15_garb": q15_g,
                    "q15_cap3": q15_c,
                    "q15_joint": q15_j,
                    "q12_garb": q12_g,
                    "q12_cap3": q12_c,
                    "q12_joint": q12_j,
                    "base_net_2t_r_cv4": round(base_rn_cv4, 6),
                    "filt_net_2t_r_cv4": round(f_rn_cv4, 6),
                    "delta_net_2t_r_cv4": round(d_rn_cv4, 6),
                    "base_net_2t_r_wf": round(base_rn_wf, 6),
                    "filt_net_2t_r_wf": round(f_rn_wf, 6),
                    "delta_net_2t_r_wf": round(d_rn_wf, 6),
                    "r_calmar_wf": round(r_calmar_wf, 6),
                    "fattail_barrier_recall_cv4_pct": round(rec_fatb_cv4, 3),
                    "fattail_realized_recall_cv4_pct": round(rec_fatr_cv4, 3),
                    "fattail_barrier_recall_wf_pct": round(rec_fatb_wf, 3),
                    "fattail_realized_recall_wf_pct": round(rec_fatr_wf, 3),
                    "sym_garb_down_ratio": f"{sym_garb_down}/{n_seval}",
                    "sym_cap3_up_ratio": f"{sym_cap3_up}/{n_seval}",
                    "wf_pos_years_of_3": wf_pos_yrs,
                    "wf_worst_year_delta_net_r": round(wf_worst_yr_d, 6),
                    "major_4_seats_consistent": major_seats_ok,
                    "run48_d3_delta_garb_pp": round(r48_d_garb_pp, 4),
                    "run48_d3_delta_net_2t_r": round(r48_d_rn, 6),
                    "p_vs_b0": round(mb["p_vs_b0"], 6),
                    "p_vs_m0": round(mb["p_vs_m0"], 6),
                    "seq_passes_m1_0p015_gate": seq_beats_tab_015,
                    "G1_stat_q15": g1,
                    "G2_econ_net": g2,
                    "G3_fattail_78": g3,
                    "G4_stability": g4,
                    "G5_controls": g5,
                    "ALL_5_GATES_PASS": all5,
                }
            )

        return gate_rows, breakdown_rows, seq_m1_audit

    rows_full, brk_full, seq_audit_full = _evaluate_domain_5_gates(
        "ALL_PRIMARY_GE4_TICKS",
        df_prim,
        cal_full_cv4,
        cal_full_wf,
        wf_eval_mask_full,
        pgarb_cv4_by_model,
        pgarb_wf_by_model,
    )

    pg_lf_cv4 = {k: v[low_fric_mask] for k, v in pgarb_cv4_by_model.items()}
    pg_lf_wf = {k: v[low_fric_mask] for k, v in pgarb_wf_by_model.items()}
    rows_lf, _, seq_audit_lf = _evaluate_domain_5_gates(
        "MAIN_LOW_FRICTION_LE_025R",
        df_prim_lf,
        cal_lf_cv4,
        cal_lf_wf,
        wf_eval_mask_lf,
        pg_lf_cv4,
        pg_lf_wf,
    )

    all_gate_rows = rows_full + rows_lf
    gate_csv_fp = WO3_ROOT / "tables" / "task_c_s2_ladder_gate_matrix.csv"
    pd.DataFrame(all_gate_rows).to_csv(gate_csv_fp, index=False)

    all_breakdown_rows = brk_full + bench_audit_rows + nearmiss_audit_rows
    brk_csv_fp = WO3_ROOT / "tables" / "task_c_s2_seat_and_symbol_breakdown.csv"
    pd.DataFrame(all_breakdown_rows).to_csv(brk_csv_fp, index=False)

    # ------------------------------------------------------------------
    # M1 Adjudication & Unique `F_best` Deterministic Selection
    # ------------------------------------------------------------------
    full_by_m = {r["model_id"]: r for r in rows_full}
    lf_by_m = {r["model_id"]: r for r in rows_lf}

    any_seq_unlocked_m1 = any(
        bool(full_by_m[m]["seq_passes_m1_0p015_gate"]) or bool(lf_by_m[m]["seq_passes_m1_0p015_gate"])
        for m in SEQ_4_MODELS
    )
    m1_verdict = (
        "M1_UNLOCK_ELIGIBLE_BY_SEQ_PROBE"
        if any_seq_unlocked_m1
        else "M1_SSL_PERMANENTLY_CLOSED_AT_M0"
    )

    # Unique F_best ranking per Section 3.4.1 & 4.3 #5:
    # Level 3 models can only supersede Level 1-2 if `seq_passes_m1_0p015_gate == True`!
    def _f_rank_key(m_id: str) -> Tuple[int, int, int, int, float, float]:
        rf = full_by_m[m_id]
        rl = lf_by_m[m_id]
        is_seq = m_id in SEQ_4_MODELS
        eligible_tier = 0 if (is_seq and not bool(rf["seq_passes_m1_0p015_gate"])) else 1
        ng_f = sum(int(bool(rf[g])) for g in ("G1_stat_q15", "G2_econ_net", "G3_fattail_78", "G4_stability", "G5_controls"))
        ng_l = sum(int(bool(rl[g])) for g in ("G1_stat_q15", "G2_econ_net", "G3_fattail_78", "G4_stability", "G5_controls"))
        return (
            int(bool(rf["ALL_5_GATES_PASS"])),
            int(bool(rl["ALL_5_GATES_PASS"])),
            eligible_tier,
            ng_f + ng_l,
            float(rf["r_calmar_wf"]),
            float(rf["delta_net_2t_r_wf"]),
        )

    ranked_12 = sorted(CANDIDATE_12_MODELS, key=_f_rank_key, reverse=True)
    f_best_id = ranked_12[0]

    # Causal Prior-Year Selector for Task D Section 5.1 Anchor 2 (`2018` from `2017` WF; `2019` from `2017..2018` WF)
    # Using tabular L1-L2 + eligible Seq models ranked by prior rolling year(s) observed R-Calmar
    def _select_causal_prior_filter(prior_years: Sequence[int]) -> str:
        ym = np.isin(df_prim["year"].to_numpy(), list(prior_years)) & wf_eval_mask_full
        rn_sub = df_prim.loc[ym, "net_2t_r"].to_numpy(dtype=np.float64)
        cids_sub = df_prim.loc[ym, "wave_cluster_id_primary"].to_numpy(dtype=np.int64)
        ts_sub = df_prim.loc[ym, "entry_close_ts"].to_numpy(dtype=np.int64)
        cl_m = pd.DataFrame({"cid": cids_sub, "ts": ts_sub}).groupby("cid", sort=True)["ts"].min()
        ch_c = sorted(cl_m.index.tolist(), key=lambda c: (int(cl_m.loc[c]), int(c)))
        cm_i = {int(c): i for i, c in enumerate(ch_c)}
        cp_i = np.array([cm_i[int(c)] for c in cids_sub], dtype=np.int64)

        best_m = "L2_EqualRankBlend_L1L2"
        best_rc = -1e18
        for m_id in TABULAR_8_MODELS:
            pm = (cal_full_wf[m_id]["pass_p65"][ym] == 1)
            cl_s = np.bincount(cp_i, weights=pm.astype(np.float64) * rn_sub, minlength=len(ch_c))
            cum = np.cumsum(cl_s)
            path = np.concatenate([[0.0], cum])
            dd = max(float(np.max(np.maximum.accumulate(path) - path)), 1e-6)
            rc = (float(np.sum(rn_sub[pm])) / float(len(prior_years))) / dd
            if rc > best_rc:
                best_rc = rc
                best_m = m_id
        return best_m

    causal_filter_2018 = _select_causal_prior_filter([2017])
    causal_filter_2019 = _select_causal_prior_filter([2017, 2018])

    elapsed_tot = round(time.perf_counter() - t_start, 2)
    peak_rss = max(_peak_rss_mb(), max_worker_rss_mb)
    if peak_rss > 1100.0:
        raise RuntimeError(f"S2_RSS_CAP_EXCEEDED:{peak_rss}>1100.0")

    s2_summary: Dict[str, Any] = {
        "work_order_id": "WO-3-S2-S3-20261225",
        "task": "Task_C_S2_12Model_Filter_Ladder_and_Seq64_Probes",
        "executed_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": elapsed_tot,
        "peak_rss_mb": peak_rss,
        "blind_isolation_and_anti_leakage_audit": {
            "evaluated_on_frozen_e0_only": True,
            "s3_candidate_files_read_count": 0,
            "cold_start_and_2016_warmup_uses_inner_oof_only": True,
            "equal_rank_blend_uses_inner2fold_oof_only": True,
            "seq2_stacking_uses_inner3fold_oof_only": True,
            "test_set_is_near_miss_zero_100pct": True,
        },
        "scientific_budget_accounting": {
            "M_D0_prior": 3,
            "M_S2_ladder_consumed": 12,
            "M_S2_unified_total": 15,
            "M_S2_cap": 36,
            "M1_FullSpectrum_SSL": 0,
            "Outer_2020_2023_K": 0,
            "statutory_fdr_denominator": 15,
        },
        "predictions_parquet": {
            "rel_path": "work/wo3_s2_s3/predictions/oof_s2_all_models.parquet",
            "rows": oof_rows_total,
            "size_bytes": oof_bytes,
            "sha256": oof_sha256,
            "models_stored": list(ALL_14_EVAL_MODELS),
        },
        "m1_adjudication": {
            "verdict_code": m1_verdict,
            "seq_probes_all_primary": seq_audit_full,
            "seq_probes_low_friction_025": seq_audit_lf,
        },
        "locked_selection": {
            "f_best_id": f_best_id,
            "f_best_passed_all_5_gates_full_pool": bool(full_by_m[f_best_id]["ALL_5_GATES_PASS"]),
            "f_best_passed_all_5_gates_low_friction_025": bool(lf_by_m[f_best_id]["ALL_5_GATES_PASS"]),
            "models_passing_all_5_gates_full_pool": [m for m in CANDIDATE_12_MODELS if bool(full_by_m[m]["ALL_5_GATES_PASS"])],
            "models_passing_all_5_gates_low_friction_025": [m for m in CANDIDATE_12_MODELS if bool(lf_by_m[m]["ALL_5_GATES_PASS"])],
            "ranked_12_candidates": ranked_12,
            "causal_prior_year_selector_for_task_d": {
                "2018_from_2017_wf": causal_filter_2018,
                "2019_from_2017_2018_wf": causal_filter_2019,
            },
        },
        "gate_matrix_full_pool": full_by_m,
        "gate_matrix_low_friction_025": lf_by_m,
    }
    (WO3_ROOT / "evidence" / "task_c_s2_summary.json").write_text(
        json.dumps(s2_summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    for dom_lbl, dom_map in (
        ("ALL_PRIMARY_GE4_TICKS (58,846)", full_by_m),
        ("MAIN_LOW_FRICTION_LE_025R (56,071)", lf_by_m),
    ):
        print(f"\n=== [Task C S2] 12-Model + 2-Baseline 5-Gate Matrix: {dom_lbl} ===", flush=True)
        hdr = (
            f"{'Model':<28} {'AUC_g':>6} {'dGarb':>7} {'dCap3':>8} {'q15_j':>7} "
            f"{'fNetCV4':>8} {'dNetWF':>8} {'FatB/R%':>11} {'G1/2/3/4/5':>11} {'PASS5':>6}"
        )
        print(hdr, flush=True)
        print("-" * len(hdr), flush=True)
        for m_id in ALL_14_EVAL_MODELS:
            r = dom_map[m_id]
            qj_s = f"{r['q15_joint']:.4f}" if isinstance(r["q15_joint"], float) else "  ref "
            fb_fr = f"{r['fattail_barrier_recall_cv4_pct']:4.1f}/{r['fattail_realized_recall_cv4_pct']:4.1f}"
            g_s = (
                f"{int(r['G1_stat_q15'])}/{int(r['G2_econ_net'])}/{int(r['G3_fattail_78'])}/"
                f"{int(r['G4_stability'])}/{int(r['G5_controls'])}"
                if m_id in CANDIDATE_12_MODELS
                else "    ref    "
            )
            p5_s = str(bool(r["ALL_5_GATES_PASS"])) if m_id in CANDIDATE_12_MODELS else " ref "
            print(
                f"{m_id:<28} {r['auc_garbage_cv4']:>6.4f} {r['delta_garbage_pp_cv4']:>+6.2f}p "
                f"{r['delta_cap3_r_cv4']:>+8.5f} {qj_s:>7} {r['filt_net_2t_r_cv4']:>+8.5f} "
                f"{r['delta_net_2t_r_wf']:>+8.5f} {fb_fr:>11} {g_s:>11} {p5_s:>6}",
                flush=True,
            )

    print(
        f"\n[Task C S2] COMPLETE in {elapsed_tot:.2f}s | Locked F_best={f_best_id} | M1={m1_verdict} "
        f"| RSS={peak_rss:.1f}MB <= 1100MB",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
