"""Pure-CPU Zero-Future Feature Extraction & W2-B v2 Strict Outcome Cache Builder for WO-INC-01.

Implements:
1. Non-MA pure-candlestick physics (10D, strictly causal <= bar_idx, audit-only for M_orth physical accounting).
2. Direction-aligned r4 terminal bar S (83D) via exact CONTRACT permutation/parity (mirror error <= 1e-6).
3. Raw multi-MA trajectory T (224D last-32-bar side*v*_p + 112D 16-node every-8-bar W128 side*(close-MA_p)/ATR14).
4. Cohort_D1_MA10_20 extraction (R, S, B0, W, T, I_3seed, M_3seed, K_phys) + cross-TF natural_wave_id.
5. W2-B v2 row-level strict outcomes cache (runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet,
   122,252 rows) built read-only from batch15_r2.w2_phase_b_unseal_v2 logic and hard-verified 100.00% against
   runs/kaggle_batch15_r2_20261215/W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json, plus trigger-time W2 feature extraction
   (R, S, W, T, I_3seed, sealed M_3seed + 200-sample CPU recompute parity < 1e-5, K_phys) in a single segment pass!
"""
from __future__ import annotations

import gc
import json
import math
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

from quant_lib.exits.step_be_ch3 import compute_shadow_atr14, simulate_step_be_ch3_tradable
from quant_lib.self_learner.data_guard import load_cost_specs
from quant_lib.self_learner.legacy_distill.entry_exit_orthogonal_audit import CFG_E1_PURE_XCH3, H_WINDOWS
from quant_lib.self_learner.legacy_distill.parity_replicator import _series_to_feature_cache
from quant_lib.self_learner.phase3_atlas.wide_context_features import compute_wide_context_18d

from ..batch1 import arm_worker_r4 as w
from ..batch1.adapter_r4 import features89
from ..batch1.diagnostics_temporal_r4 import discover_pretrained_arm_dirs, load_verified_model
from ..batch15.isolated_data import (
    CUTOFF_2020_SHANGHAI,
    CUTOFF_2024_SHANGHAI,
    CUTOFF_2025_SHANGHAI,
    DEFAULT_ARCHIVE_ROOT,
    EVENT_PKG_DIR,
    load_isolated_pre2025_main_contract_segments,
    read_event_library_guarded,
    read_package_parquet_guarded,
)
from ..batch15.w1_grammar import (
    MA_POOL_W1,
    W1_SCHEMA,
    W1SeriesBase,
    compute_w1_series_base,
    extract_w1_at_bar,
)
from ..batch15.w2_phase_a_seal import SEAL_RECEIPT_PATH, W2_POOLS
from ..batch15.w2_phase_b_unseal import (
    HIGH_NET_ADVANCE_H32_ATR_THRESH,
    SealIntegrityError,
    _classify_losses_l1_l4_chunked,
    verify_w2a_seal_receipt,
)
from ..batch15_r2.w2_phase_b_unseal_v2 import (
    compute_pure_atr14_2t_net_advance_v2,
    recompute_ohlc_w128_sha16,
)
from .protocol_inc01 import (
    B15_R2_OUT,
    LOCAL_CACHE_INC01,
    OUT_INC01,
    ROOT,
    SEED_INC01,
    SEEDS_M3,
    append_ledger_inc01,
    enforce_cpu_only_inc01,
    sha256_bytes,
    sha256_file,
    write_json,
)
from .wave_and_leak_guard import build_natural_wave_ids

PERM83 = np.asarray(w.CONTRACT["permutation"][:83], dtype=np.int64)
PARITY83 = np.asarray(w.CONTRACT["parity"][:83], dtype=np.float32)
W1_FULL_COLS: list[str] = list(W1_SCHEMA["w1_full"])
T_MA_LIST: tuple[int, ...] = tuple(MA_POOL_W1)  # (5, 10, 20, 35, 50, 60, 120)
T_SLOPE_LEN = 32
T_DIST_OFFSETS: tuple[int, ...] = tuple(-120 + 8 * j for j in range(16))  # 16 nodes in [-120..0] inside W128

K_PHYS_COLS: list[str] = [
    "wick_asym_cur",
    "wick_asym_mean5",
    "body_ratio_cur",
    "body_dir_cur",
    "range_compression_5_20",
    "atr_ratio_14_60",
    "close_pos_in_range_20",
    "gap_abs_mean5",
    "bar_return_skew20",
    "consec_dir_bars",
]


def align_x83_by_side(x83_row: np.ndarray, side: int) -> np.ndarray:
    """Exact mirror-symmetric direction alignment of r4 83D vector."""
    arr = np.asarray(x83_row, dtype=np.float32)
    if int(side) >= 0:
        return arr.copy()
    return (arr[PERM83] * PARITY83).astype(np.float32)


def session_onehot_from_shanghai_ts(ts: int) -> tuple[float, float, float, float]:
    """Shanghai wall-clock trading session bucket one-hot: (night, morning, afternoon, other)."""
    hr = int((int(ts) % 86400) // 3600)
    if hr in (21, 22, 23, 0, 1, 2, 3):
        return (1.0, 0.0, 0.0, 0.0)
    if hr in (9, 10, 11):
        return (0.0, 1.0, 0.0, 0.0)
    if hr in (13, 14, 15):
        return (0.0, 0.0, 1.0, 0.0)
    return (0.0, 0.0, 0.0, 1.0)


def extract_t_trajectory_at_bar(base: W1SeriesBase, bar_idx: int, side: int) -> np.ndarray:
    """Extract strictly causal 336D raw multi-MA trajectory (224D slopes + 112D close-MA distances)."""
    bi = int(bar_idx)
    sgn = float(1.0 if int(side) >= 0 else -1.0)
    out = np.full(len(T_MA_LIST) * (T_SLOPE_LEN + len(T_DIST_OFFSETS)), np.nan, dtype=np.float32)
    if bi < 127 or bi >= base.n:
        return out
    pos = 0
    # 1) 224D: 7 MAs x 32 bars of side * v*_p(u)
    lo32 = bi - T_SLOPE_LEN + 1
    for p in T_MA_LIST:
        seg = base.v_star[p][lo32 : bi + 1]
        out[pos : pos + T_SLOPE_LEN] = (sgn * seg).astype(np.float32)
        pos += T_SLOPE_LEN
    # 2) 112D: 7 MAs x 16 nodes every 8 bars across W128 of side * (close - MA_p) / ATR14
    idxs16 = np.array([bi + off for off in T_DIST_OFFSETS], dtype=np.int64)
    c16 = base.c_rel[idxs16]
    atr16 = base.atr14[idxs16]
    ok_atr = np.isfinite(atr16) & (atr16 > 0.0)
    for p in T_MA_LIST:
        ma16 = base.ma_rel[p][idxs16]
        val = np.where(ok_atr & np.isfinite(ma16), sgn * (c16 - ma16) / np.where(ok_atr, atr16, 1.0), np.nan)
        out[pos : pos + len(T_DIST_OFFSETS)] = val.astype(np.float32)
        pos += len(T_DIST_OFFSETS)
    return out


def extract_non_ma_candlestick_physics(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr14: np.ndarray,
    bar_idx: int,
    side: int,
) -> np.ndarray:
    """Strictly causal non-MA pure-OHLC candlestick physics (10D) at bar_idx (mirror-symmetric)."""
    bi = int(bar_idx)
    sgn = float(1.0 if int(side) >= 0 else -1.0)
    eps = 1e-12
    out = np.full(len(K_PHYS_COLS), np.nan, dtype=np.float32)
    if bi < 60 or bi >= len(c):
        return out

    atr_cur = float(atr14[bi])
    if not (math.isfinite(atr_cur) and atr_cur > 0.0):
        return out

    # Slice strictly <= bi
    w60_lo = bi - 59
    o60 = o[w60_lo : bi + 1]
    h60 = h[w60_lo : bi + 1]
    l60 = l[w60_lo : bi + 1]
    c60 = c[w60_lo : bi + 1]
    prev_c60 = np.r_[c[w60_lo - 1] if w60_lo > 0 else c[0], c60[:-1]]
    rng60 = np.maximum(h60 - l60, 0.0)
    tr60 = np.maximum(rng60, np.maximum(np.abs(h60 - prev_c60), np.abs(l60 - prev_c60)))

    body60 = c60 - o60
    uw60 = h60 - np.maximum(o60, c60)
    lw60 = np.minimum(o60, c60) - l60

    # 1) wick_asym_cur: side * (lower_wick - upper_wick) / max(range, eps)
    # Mirror check: flipping OHLC swaps lower_wick <-> upper_wick and flips side -> invariant!
    wick_asym = sgn * (lw60 - uw60) / np.maximum(rng60, eps)
    wick_asym = np.where(rng60 > eps, wick_asym, 0.0)
    f0 = float(wick_asym[-1])
    # 2) wick_asym_mean5
    f1 = float(np.mean(wick_asym[-5:]))
    # 3) body_ratio_cur: |close - open| / max(range, eps)
    f2 = float(abs(body60[-1]) / rng60[-1]) if rng60[-1] > eps else 0.0
    # 4) body_dir_cur: side * (close - open) / atr14
    f3 = float(sgn * body60[-1] / atr_cur)
    # 5) range_compression_5_20
    r20 = float(np.mean(rng60[-20:]))
    f4 = float(np.mean(rng60[-5:]) / max(r20, eps))
    # 6) atr_ratio_14_60
    tr60_m = float(np.mean(tr60))
    f5 = float(atr_cur / max(tr60_m, eps))
    # 7) close_pos_in_range_20: side * ((c - mid20) / half_span20)
    hh20 = float(np.max(h60[-20:]))
    ll20 = float(np.min(l60[-20:]))
    half20 = 0.5 * (hh20 - ll20)
    f6 = float(sgn * (c60[-1] - 0.5 * (hh20 + ll20)) / half20) if half20 > eps else 0.0
    # 8) gap_abs_mean5
    atr5 = atr14[bi - 4 : bi + 1]
    ok_a5 = np.isfinite(atr5) & (atr5 > 0.0)
    gaps5 = np.abs(o60[-5:] - prev_c60[-5:]) / np.where(ok_a5, atr5, atr_cur)
    f7 = float(np.mean(gaps5))
    # 9) bar_return_skew20: side * skewness of 20-bar returns (mirror-invariant!)
    ret20 = sgn * (c60[-20:] - prev_c60[-20:]) / atr_cur
    mu_r = float(np.mean(ret20))
    sd_r = float(np.std(ret20))
    f8 = float(np.mean(((ret20 - mu_r) / sd_r) ** 3)) if sd_r > 1e-9 else 0.0
    # 10) consec_dir_bars: consecutive bars closing in `side` direction (capped at 10)
    dir_b = (sgn * (c60[-10:] - prev_c60[-10:])) > 0.0
    cnt = 0
    for b_ok in dir_b[::-1]:
        if b_ok:
            cnt += 1
        else:
            break
    f9 = float(cnt)

    out[:] = [f0, f1, f2, f3, f4, f5, f6, f7, f8, f9]
    return out


def build_r_feature_row(
    *,
    tf: str,
    tf_vocab: tuple[str, ...],
    side: int,
    atr14_sig: float,
    close_sig: float,
    close_ts: int,
    native_geom_scalar: float,
    use_half_atr_floor: bool,
) -> np.ndarray:
    tf_oh = [1.0 if tf == t else 0.0 for t in tf_vocab]
    log_vol = math.log(atr14_sig / close_sig) if (atr14_sig > 0.0 and close_sig > 0.0 and math.isfinite(atr14_sig) and math.isfinite(close_sig)) else math.nan
    sess_oh = list(session_onehot_from_shanghai_ts(close_ts))
    return np.asarray(
        tf_oh + [float(side), log_vol] + sess_oh + [float(native_geom_scalar), 1.0 if use_half_atr_floor else 0.0],
        dtype=np.float32,
    )


def _encode_m3_batch(model: torch.nn.Module, Xb: np.ndarray, Mb: np.ndarray, sides: np.ndarray, batch: int = 256) -> np.ndarray:
    outs = []
    model.eval()
    with torch.no_grad():
        for i in range(0, len(Xb), batch):
            x = torch.from_numpy(Xb[i : i + batch])
            m = torch.from_numpy(Mb[i : i + batch])
            z = model(x, m)[0].cpu().numpy()
            outs.append(z)
    Z = np.concatenate(outs, axis=0)
    sb = np.asarray(sides, dtype=np.float32)[:, None]
    return np.concatenate([Z[:, :112], sb * Z[:, 112:]], axis=1).astype(np.float32)


def extract_d1_cohort_cache(m3_init_models: dict[int, torch.nn.Module], m3_pre_models: dict[int, torch.nn.Module]) -> dict[str, Any]:
    """Extract Cohort_D1_MA10_20 R, S, B0, W, T, I(3-seed), M(3-seed), K_phys and natural_wave_id."""
    t0 = time.perf_counter()
    ev = read_event_library_guarded(module="WO_INC01_D1")
    b0_df = pd.read_parquet(ROOT / "runs" / "kaggle_foundation_v2" / "event_library_features.parquet")
    assert len(b0_df) == len(ev) and (b0_df["event_id"].to_numpy() == ev["event_id"].to_numpy()).all(), "D1 B0 alignment mismatch!"
    b0_cols = [f"x{i}" for i in range(102)]

    # Count 2023 tail events whose outcome_end_ts >= 2024-01-01 (explicitly audited per Section 3)
    d1_2023_cross2024 = int(
        ((ev["decision_ts"] >= 1672531200) & (ev["decision_ts"] < CUTOFF_2024_SHANGHAI) & (ev["outcome_end_ts"] >= CUTOFF_2024_SHANGHAI)).sum()
    )

    # Keep resolved events with history >= 128 (matches D1 contract; 2023 cross-2024 events excluded by fold_val_end)
    elig_mask = (ev["end"].to_numpy() >= 127) & ev["resolved_label"].notna().to_numpy()
    ev_elig = ev.loc[elig_mask].reset_index(drop=True)
    B0_mat = b0_df.loc[elig_mask, b0_cols].to_numpy(dtype=np.float32)
    n = len(ev_elig)

    tf_vocab = ("15m", "60m")
    R_mat = np.empty((n, len(tf_vocab) + 1 + 1 + 4 + 2), dtype=np.float32)
    S_mat = np.empty((n, 83), dtype=np.float32)
    W_mat = np.empty((n, len(W1_FULL_COLS)), dtype=np.float32)
    T_mat = np.empty((n, len(T_MA_LIST) * (T_SLOPE_LEN + len(T_DIST_OFFSETS))), dtype=np.float32)
    K_mat = np.empty((n, len(K_PHYS_COLS)), dtype=np.float32)
    I_mats = {sd: np.empty((n, 128), dtype=np.float32) for sd in SEEDS_M3}
    M_mats = {sd: np.empty((n, 128), dtype=np.float32) for sd in SEEDS_M3}

    open_ts_arr = np.empty(n, dtype=np.int64)
    win_start_ts_arr = np.empty(n, dtype=np.int64)

    for fname in sorted(ev_elig["file"].unique()):
        pkg = read_package_parquet_guarded(EVENT_PKG_DIR / fname, cutoff_shanghai=CUTOFF_2025_SHANGHAI, module="WO_INC01_D1")
        o = pkg["open"].to_numpy(dtype=np.float64)
        h = pkg["high"].to_numpy(dtype=np.float64)
        l = pkg["low"].to_numpy(dtype=np.float64)
        c = pkg["close"].to_numpy(dtype=np.float64)
        o_ts = pkg["open_ts"].to_numpy(dtype=np.int64)
        c_ts = pkg["close_ts"].to_numpy(dtype=np.int64)

        x89, v89 = features89(pkg)
        x83 = x89[:, :83].astype(np.float32)
        v83 = v89[:, :83].astype(bool)
        w1_base = compute_w1_series_base(o, h, l, c)

        idxs = np.flatnonzero((ev_elig["file"] == fname).to_numpy())
        Xb = np.empty((len(idxs), 128, 83), dtype=np.float32)
        Mb = np.empty((len(idxs), 128, 83), dtype=bool)
        sides_b = np.empty(len(idxs), dtype=np.int32)

        for k_pos, r_i in enumerate(idxs):
            bi = int(ev_elig.at[r_i, "end"])
            side = int(ev_elig.at[r_i, "side"])
            tf = str(ev_elig.at[r_i, "timeframe"])
            dec_ts = int(ev_elig.at[r_i, "decision_ts"])
            assert int(c_ts[bi]) == dec_ts, f"D1 close_ts mismatch on {fname} bar {bi}"

            open_ts_arr[r_i] = int(o_ts[bi])
            win_start_ts_arr[r_i] = int(o_ts[bi - 127])
            atr_b = float(w1_base.atr14[bi])
            ma10_b = float(w1_base.ma_rel[10][bi])
            ma20_b = float(w1_base.ma_rel[20][bi])
            ma_gap = abs(ma10_b - ma20_b) / atr_b if (math.isfinite(atr_b) and atr_b > 0 and math.isfinite(ma10_b) and math.isfinite(ma20_b)) else math.nan

            R_mat[r_i] = build_r_feature_row(
                tf=tf, tf_vocab=tf_vocab, side=side, atr14_sig=atr_b,
                close_sig=float(c[bi]), close_ts=dec_ts,
                native_geom_scalar=ma_gap, use_half_atr_floor=False,
            )
            S_mat[r_i] = align_x83_by_side(x83[bi], side)
            w1_row = extract_w1_at_bar(w1_base, bi, window=128, side_override=side)
            W_mat[r_i] = np.array([math.nan if w1_row.get(col) is None else float(w1_row.get(col, math.nan)) for col in W1_FULL_COLS], dtype=np.float32)
            T_mat[r_i] = extract_t_trajectory_at_bar(w1_base, bi, side)
            K_mat[r_i] = extract_non_ma_candlestick_physics(o, h, l, c, w1_base.atr14, bi, side)

            Xb[k_pos] = x83[bi - 127 : bi + 1]
            Mb[k_pos] = v83[bi - 127 : bi + 1]
            sides_b[k_pos] = side

        for sd in SEEDS_M3:
            I_mats[sd][idxs] = _encode_m3_batch(m3_init_models[sd], Xb, Mb, sides_b)
            M_mats[sd][idxs] = _encode_m3_batch(m3_pre_models[sd], Xb, Mb, sides_b)

    meta = pd.DataFrame({
        "event_uid": ev_elig["event_id"].astype(str),
        "cohort": "Cohort_D1_MA10_20",
        "symbol": ev_elig["symbol"].astype(str),
        "timeframe": ev_elig["timeframe"].astype(str),
        "segment_key": ev_elig["file"].astype(str),
        "bar_idx": ev_elig["end"].to_numpy(dtype=np.int64),
        "side": ev_elig["side"].to_numpy(dtype=np.int32),
        "signal_open_ts": open_ts_arr,
        "signal_close_ts": ev_elig["decision_ts"].to_numpy(dtype=np.int64),
        "win_start_ts": win_start_ts_arr,
        "outcome_end_ts": ev_elig["outcome_end_ts"].to_numpy(dtype=np.int64),
        "legacy_wave_id": ev_elig["wave_id"].astype(str),
        "y_primary": ev_elig["resolved_label"].to_numpy(dtype=np.int32),
        "is_l1_l2_strict": np.zeros(n, dtype=bool),
        "l1_l2_eval_valid": np.zeros(n, dtype=bool),
        "net_advance_h32": np.full(n, np.nan, dtype=np.float64),
        "forensic_class_strict": "N/A_D1",
    })
    meta["natural_wave_id"] = build_natural_wave_ids(
        meta, cohort_prefix="D1", legacy_wave_col="legacy_wave_id",
    )

    LOCAL_CACHE_INC01.mkdir(parents=True, exist_ok=True)
    meta_p = LOCAL_CACHE_INC01 / "d1_meta.parquet"
    feat_p = LOCAL_CACHE_INC01 / "d1_features_cache.npz"
    meta.to_parquet(meta_p, index=False)
    np.savez(
        feat_p,
        R=R_mat, S=S_mat, B0=B0_mat, W=W_mat, T=T_mat, K_phys=K_mat,
        I_17=I_mats[17], I_43=I_mats[43], I_89=I_mats[89],
        M_17=M_mats[17], M_43=M_mats[43], M_89=M_mats[89],
    )

    pre20_nw = int(meta.loc[meta["signal_close_ts"] < CUTOFF_2020_SHANGHAI, "natural_wave_id"].nunique())
    return {
        "cohort": "Cohort_D1_MA10_20",
        "seconds": round(time.perf_counter() - t0, 2),
        "symbols": sorted(meta["symbol"].unique().tolist()),
        "n_symbols": int(meta["symbol"].nunique()),
        "timeframes": list(tf_vocab),
        "n_total_raw_events": int(len(ev)),
        "n_resolved_w128_events": int(n),
        "n_2023_cross_2024_excluded": d1_2023_cross2024,
        "pre2020_natural_waves": pre20_nw,
        "eval_years": [2020, 2021, 2022, 2023] if pre20_nw >= 300 else [2021, 2022, 2023],
        "feature_dims": {"R": int(R_mat.shape[1]), "S_only": 83, "B0_only": 102, "W_only": int(W_mat.shape[1]), "T_only": int(T_mat.shape[1]), "I": 128, "M": 128, "K_phys": len(K_PHYS_COLS)},
        "meta_cache_sha256": sha256_file(meta_p),
        "feat_cache_sha256": sha256_file(feat_p),
    }


def extract_w2_outcomes_and_features_cache(
    m3_init_models: dict[int, torch.nn.Module],
    m3_pre_models: dict[int, torch.nn.Module],
) -> dict[str, Any]:
    """Single-pass read-only W2-B v2 strict outcome cache + trigger-time W2 feature extraction (R, S, W, T, I, M, K_phys)."""
    t0 = time.perf_counter()
    receipt, df_seal, m3_sealed = verify_w2a_seal_receipt(SEAL_RECEIPT_PATH)
    actual_ohlc_digest = sha256_bytes("\n".join(df_seal["ohlc_w128_sha16"].tolist()).encode("utf-8"))
    if actual_ohlc_digest != receipt["ohlc_window_digest_sha256"]:
        raise SealIntegrityError("W2-A ohlc_window_digest_sha256 mismatch!")

    n_total = len(df_seal)
    specs = load_cost_specs()

    # Pre-outcome eligibility strictly BEFORE touching any outcome field!
    elig_all = (df_seal["has_w128_history"].to_numpy(dtype=bool)) & (df_seal["r4_valid_w128"].to_numpy(dtype=bool))
    elig_indices_global = np.flatnonzero(elig_all)
    global_to_elig_pos = np.full(n_total, -1, dtype=np.int64)
    global_to_elig_pos[elig_indices_global] = np.arange(len(elig_indices_global), dtype=np.int64)
    n_elig = len(elig_indices_global)

    # Pick 200 eligible signals (deterministic seed 20261215) across all 3 pools for M3 pretrained CPU parity check (<1e-5)
    rng_par = np.random.default_rng(SEED_INC01)
    parity_global_set: set[int] = set()
    for pk, quota in (("A2_SB1_MainTF", 80), ("B2_Evo2A_MainTF", 40), ("A1_SB1_ShortTF", 80)):
        cand = np.flatnonzero(elig_all & (df_seal["pool"].to_numpy() == pk))
        take = rng_par.choice(cand, size=min(quota, len(cand)), replace=False)
        parity_global_set.update(int(x) for x in take)
    m3_parity_max_err = {sd: 0.0 for sd in SEEDS_M3}
    m3_parity_checked = 0

    # Allocate feature arrays ONLY for eligible rows (saves RAM!)
    pool_tf_vocabs = {
        "A2_SB1_MainTF": ("30m", "60m", "240m"),
        "B2_Evo2A_MainTF": ("30m", "60m", "120m", "240m"),
        "A1_SB1_ShortTF": ("10m", "15m"),
    }
    # Store unified R components (max dim = 4 + 1 + 1 + 4 + 2 = 12, sliced per pool vocab at export)
    R_raw_scalar = np.empty((n_elig, 8), dtype=np.float32)  # side, log_vol, sess4, native_sl_atr, use_half
    S_elig = np.empty((n_elig, 83), dtype=np.float32)
    T_elig = np.empty((n_elig, len(T_MA_LIST) * (T_SLOPE_LEN + len(T_DIST_OFFSETS))), dtype=np.float32)
    K_elig = np.empty((n_elig, len(K_PHYS_COLS)), dtype=np.float32)
    I_elig = {sd: np.empty((n_elig, 128), dtype=np.float32) for sd in SEEDS_M3}
    win_start_ts_all = np.full(n_total, -1, dtype=np.int64)

    # Row-level outcome containers for all 122,252 signals
    outcomes_by_row: list[dict[str, Any] | None] = [None] * n_total
    e1_trade_rows_by_pool: dict[str, list[dict[str, Any]]] = defaultdict(list)

    grouped_idx: dict[tuple[str, str], list[int]] = defaultdict(list)
    for r_i, (sym, tf) in enumerate(zip(df_seal["symbol"].tolist(), df_seal["timeframe"].tolist())):
        grouped_idx[(sym, tf)].append(r_i)

    n_matched = 0
    n_sha16_verified = 0

    for (sym, tf), row_indices in sorted(grouped_idx.items()):
        segs = load_isolated_pre2025_main_contract_segments(
            sym, tf, start_date="2016-01-01", end_date="2024-12-31",
            archive_root=DEFAULT_ARCHIVE_ROOT, cost_specs=specs,
            warmup_target_bars=360, load_subbar=True,
            module="WO_INC01_W2",
        )
        exact_seg_map: dict[tuple[str, str, str], Any] = {
            (str(seg.contract_id), str(seg.dom_start_date), str(seg.dom_end_date)): seg for seg in segs
        }
        # Group row indices by exact segment so we compute features89 & w1_base ONCE per segment (strictly <= max_elig_bi!)
        rows_by_seg_key: dict[tuple[str, str, str], list[int]] = defaultdict(list)
        for r_i in row_indices:
            rec = df_seal.iloc[r_i]
            rows_by_seg_key[(str(rec["contract_id"]), str(rec["dom_start_date"]), str(rec["dom_end_date"]))].append(r_i)

        for seg_key, seg_rows in rows_by_seg_key.items():
            seg = exact_seg_map.get(seg_key)
            if seg is None:
                for r_i in seg_rows:
                    outcomes_by_row[r_i] = {"match_status": "UNMATCHED_EXACT_SEGMENT", "fill_status": "UNMATCHED"}
                continue

            # -----------------------------------------------------------------
            # STEP A (STRICTLY CAUSAL <= max_elig_bar_idx): trigger-time features R, S, T, I, K_phys
            # -----------------------------------------------------------------
            elig_seg_rows = [r_i for r_i in seg_rows if global_to_elig_pos[r_i] >= 0]
            if elig_seg_rows:
                max_bi = max(int(df_seal.at[r_i, "bar_idx"]) for r_i in elig_seg_rows)
                o_pre = seg.series.open[: max_bi + 1]
                h_pre = seg.series.high[: max_bi + 1]
                l_pre = seg.series.low[: max_bi + 1]
                c_pre = seg.series.close[: max_bi + 1]
                o_ts_pre = seg.series.open_ts[: max_bi + 1]

                df_pre = pd.DataFrame({"open": o_pre, "high": h_pre, "low": l_pre, "close": c_pre})
                x89_seg, v89_seg = features89(df_pre)
                x83_seg = x89_seg[:, :83].astype(np.float32)
                v83_seg = v89_seg[:, :83].astype(bool)
                w1_base = compute_w1_series_base(o_pre, h_pre, l_pre, c_pre)

                Xb = np.empty((len(elig_seg_rows), 128, 83), dtype=np.float32)
                Mb = np.empty((len(elig_seg_rows), 128, 83), dtype=bool)
                sides_b = np.empty(len(elig_seg_rows), dtype=np.int32)
                epos_list = np.empty(len(elig_seg_rows), dtype=np.int64)
                parity_local: list[tuple[int, int]] = []

                for k_pos, r_i in enumerate(elig_seg_rows):
                    bi = int(df_seal.at[r_i, "bar_idx"])
                    cts = int(df_seal.at[r_i, "signal_close_ts"])
                    side = int(df_seal.at[r_i, "side"])
                    sealed_sha16 = str(df_seal.at[r_i, "ohlc_w128_sha16"])
                    # Mandatory trigger-time SHA16 assertion BEFORE feature slicing!
                    recomp_sha16 = recompute_ohlc_w128_sha16(seg.series, bi)
                    if recomp_sha16 != sealed_sha16:
                        raise SealIntegrityError(f"OHLC SHA16 mismatch on {df_seal.at[r_i, 'signal_key']}: {recomp_sha16} != {sealed_sha16}")

                    ep = int(global_to_elig_pos[r_i])
                    epos_list[k_pos] = ep
                    win_start_ts_all[r_i] = int(o_ts_pre[bi - 127])

                    atr_sig = float(df_seal.at[r_i, "atr14_signal"])
                    sl_px = float(df_seal.at[r_i, "sl_price_native"])
                    use_half = bool(df_seal.at[r_i, "use_half_atr_floor"])
                    c_sig = float(c_pre[bi])
                    log_vol = math.log(atr_sig / c_sig) if (atr_sig > 0.0 and c_sig > 0.0) else math.nan
                    sess_oh = session_onehot_from_shanghai_ts(cts)
                    sl_dist_atr = (float(side) * (c_sig - sl_px) / atr_sig) if (atr_sig > 0.0 and math.isfinite(sl_px)) else math.nan
                    R_raw_scalar[ep] = np.asarray(
                        [float(side), log_vol, sess_oh[0], sess_oh[1], sess_oh[2], sess_oh[3], sl_dist_atr, 1.0 if use_half else 0.0],
                        dtype=np.float32,
                    )
                    S_elig[ep] = align_x83_by_side(x83_seg[bi], side)
                    T_elig[ep] = extract_t_trajectory_at_bar(w1_base, bi, side)
                    K_elig[ep] = extract_non_ma_candlestick_physics(o_pre, h_pre, l_pre, c_pre, w1_base.atr14, bi, side)

                    Xb[k_pos] = x83_seg[bi - 127 : bi + 1]
                    Mb[k_pos] = v83_seg[bi - 127 : bi + 1]
                    sides_b[k_pos] = side
                    if r_i in parity_global_set:
                        parity_local.append((k_pos, r_i))

                # Encode M3 init.pt (3 seeds) strictly on CPU
                for sd in SEEDS_M3:
                    I_elig[sd][epos_list] = _encode_m3_batch(m3_init_models[sd], Xb, Mb, sides_b)

                # 200-sample M3 pretrained.pt CPU recomputation parity check vs W2-A sealed .npy (< 1e-5!)
                if parity_local:
                    p_lidx = [x[0] for x in parity_local]
                    p_gidx = [x[1] for x in parity_local]
                    Xp = Xb[p_lidx]
                    Mp = Mb[p_lidx]
                    sp = sides_b[p_lidx]
                    for sd in SEEDS_M3:
                        z_recomp = _encode_m3_batch(m3_pre_models[sd], Xp, Mp, sp)
                        z_sealed = m3_sealed[sd][p_gidx]
                        err = float(np.max(np.abs(z_recomp - z_sealed)))
                        m3_parity_max_err[sd] = max(m3_parity_max_err[sd], err)
                        if err >= 1e-5:
                            raise RuntimeError(f"M3 sealed vs CPU recompute parity FAILED (seed={sd}): err={err}")
                    m3_parity_checked += len(parity_local)

            # -----------------------------------------------------------------
            # STEP B: Read-only replica of batch15_r2 W2-B v2 strict outcomes (all 122,252 rows)
            # -----------------------------------------------------------------
            sc = _series_to_feature_cache(seg.series)
            atr_arr = compute_shadow_atr14(seg.series.high, seg.series.low, seg.series.close)

            for r_i in seg_rows:
                rec = df_seal.iloc[r_i]
                bi = int(rec["bar_idx"])
                cts = int(rec["signal_close_ts"])
                if bi < 0 or bi >= seg.series.n or int(seg.series.close_ts[bi]) != cts:
                    outcomes_by_row[r_i] = {"match_status": "UNMATCHED_EXACT_SEGMENT", "fill_status": "UNMATCHED"}
                    continue
                if win_start_ts_all[r_i] < 0 and bi >= 127:
                    win_start_ts_all[r_i] = int(seg.series.open_ts[bi - 127])
                recomp_sha16 = recompute_ohlc_w128_sha16(seg.series, bi)
                if recomp_sha16 != str(rec["ohlc_w128_sha16"]):
                    raise SealIntegrityError(f"OHLC SHA16 mismatch on row {r_i}")
                n_matched += 1
                n_sha16_verified += 1

                side = int(rec["side"])
                atr_sig = float(rec["atr14_signal"])
                pool_k = str(rec["pool"])
                is_sig_2024 = bool(cts >= CUTOFF_2024_SHANGHAI)

                na_res = compute_pure_atr14_2t_net_advance_v2(
                    seg.series, bi, side, atr_sig, horizons=H_WINDOWS, cutoff_2024_shanghai=CUTOFF_2024_SHANGHAI
                )
                e1 = simulate_step_be_ch3_tradable(
                    seg.series,
                    bi,
                    side,
                    explicit_sl_price=float(rec["sl_price_native"]),
                    atr14_arr=atr_arr,
                    atr_eff_at_signal=float(rec["atr_eff_native"]),
                    sub_series=seg.sub_series,
                    sub_profile=seg.sub_profile,
                    config=CFG_E1_PURE_XCH3,
                    use_risk_floor_half_atr=bool(rec["use_half_atr_floor"]),
                )
                e1_exec = bool(e1.get("executed"))
                e1_exit_ts = int(e1["exit_ts"]) if e1_exec else -1
                if e1_exec and e1_exit_ts >= CUTOFF_2025_SHANGHAI:
                    raise RuntimeError(f"Post-2024 E1 exit_ts leak: {e1_exit_ts}")
                e1_cross_2024 = bool(e1_exec and (not is_sig_2024) and (e1_exit_ts >= CUTOFF_2024_SHANGHAI))

                if e1_exec:
                    f18 = np.asarray(compute_wide_context_18d(sc, bi, side, fms=(10, 20, 35)), dtype=np.float64)
                    f21 = np.concatenate([f18, [0.0, 0.0, 0.0]])
                    e1_trade_rows_by_pool[pool_k].append({
                        "row_idx": r_i,
                        "candidate_id": str(rec["signal_key"]),
                        "is_2024": is_sig_2024,
                        "e1_cross_2024": e1_cross_2024,
                        "e1_exit_ts": e1_exit_ts,
                        "features_21": f21,
                        "net_1t_r": float(e1["net_1t_r"]),
                        "mfe_r": float(e1["mfe_r"]),
                        "bars_held": int(e1["bars_held"]),
                        "is_true_sl": bool(e1["is_true_sl"]),
                        "exit_reason": str(e1["exit_reason"]),
                        "mfe_by_bar": e1.get("mfe_by_bar") or {},
                    })

                out_r: dict[str, Any] = {
                    "signal_key": str(rec["signal_key"]),
                    "pool": pool_k,
                    "symbol": sym,
                    "timeframe": tf,
                    "signal_close_ts": cts,
                    "is_2024_already_viewed": is_sig_2024,
                    "match_status": "MATCHED_SHA16_VERIFIED",
                    "ohlc_w128_sha16_verified": True,
                    "fill_status": na_res["fill_status"],
                    "e1_executed_for_forensics": e1_exec,
                    "e1_exit_ts": e1_exit_ts,
                    "e1_cross_2024_boundary": e1_cross_2024,
                }
                if na_res["fill_status"] == "FILLED":
                    out_r["cost_2t_price"] = na_res["cost_2t_price"]
                    for h in H_WINDOWS:
                        hb = na_res["by_h"][h]
                        out_r[f"net_advance_atr_H{h}"] = hb["net_advance_atr"]
                        out_r[f"h_end_ts_H{h}"] = hb["h_end_ts"]
                        out_r[f"truncated_H{h}"] = hb["truncated"]
                        out_r[f"cross_2024_H{h}"] = hb["cross_2024_boundary"]
                outcomes_by_row[r_i] = out_r

        del segs, exact_seg_map, rows_by_seg_key
        gc.collect()

    assert n_matched == n_total and n_sha16_verified == n_total, f"Matched {n_matched}/{n_total}"

    # Fit L1-L4 strictly on LE_2023_STRICT (exact match to batch15_r2 W2-B v2!)
    forensic_label_by_row: list[str] = ["UNCLASSIFIED_OR_UNFILLED"] * n_total
    for pool_k, tr_list in e1_trade_rows_by_pool.items():
        tr_le23_strict = [t for t in tr_list if (not t["is_2024"]) and (not t["e1_cross_2024"])]
        tr_cross24 = [t for t in tr_list if (not t["is_2024"]) and t["e1_cross_2024"]]
        tr_2024 = [t for t in tr_list if t["is_2024"]]
        if tr_le23_strict:
            res_23 = _classify_losses_l1_l4_chunked(tr_le23_strict, reference_trades=tr_le23_strict)
            for t in tr_le23_strict:
                forensic_label_by_row[t["row_idx"]] = str(res_23["labels_by_id"][t["candidate_id"]]["loss_class"])
            for t in tr_cross24:
                forensic_label_by_row[t["row_idx"]] = "CROSS_2023_2024_BOUNDARY_EXCLUDED"
            if tr_2024:
                res_24 = _classify_losses_l1_l4_chunked(tr_2024, reference_trades=tr_le23_strict)
                for t in tr_2024:
                    forensic_label_by_row[t["row_idx"]] = str(res_24["labels_by_id"][t["candidate_id"]]["loss_class"])
    del e1_trade_rows_by_pool
    gc.collect()

    out_df = pd.DataFrame(outcomes_by_row)
    out_df["forensic_class_strict_le23"] = forensic_label_by_row
    for h in H_WINDOWS:
        for col, default in (
            (f"net_advance_atr_H{h}", np.nan),
            (f"truncated_H{h}", True),
            (f"h_end_ts_H{h}", -1),
            (f"cross_2024_H{h}", False),
        ):
            if col not in out_df.columns:
                out_df[col] = default

    LOCAL_CACHE_INC01.mkdir(parents=True, exist_ok=True)
    out_parquet = LOCAL_CACHE_INC01 / "w2b_v2_strict_outcomes.parquet"
    out_df.to_parquet(out_parquet, index=False)

    # HARD ASSERTION: 100.00% EXACT PARITY against Work Order A W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json!
    ref_v2 = json.loads((B15_R2_OUT / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json").read_text(encoding="utf-8"))
    parity_table: dict[str, Any] = {}
    for pk in W2_POOLS:
        pm = (out_df["pool"] == pk).to_numpy()
        le_m = pm & (~out_df["is_2024_already_viewed"].to_numpy(dtype=bool))
        os_ = out_df.loc[le_m]
        filled = (os_["fill_status"] == "FILLED").to_numpy()
        trunc32 = os_["truncated_H32"].fillna(True).to_numpy(dtype=bool)
        cross32 = os_["cross_2024_H32"].fillna(False).to_numpy(dtype=bool)
        e1_cross = os_["e1_cross_2024_boundary"].fillna(False).to_numpy(dtype=bool)
        ok_h32 = filled & (~trunc32) & (~cross32)
        na32 = os_["net_advance_atr_H32"].to_numpy(dtype=np.float64)
        fcls = os_["forensic_class_strict_le23"].to_numpy()
        is_high = ok_h32 & np.isfinite(na32) & (na32 >= HIGH_NET_ADVANCE_H32_ATR_THRESH)
        is_l12 = filled & (~e1_cross) & np.isin(fcls, ["L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B"]) & (~is_high)

        ref_le = ref_v2["pools"][pk]["le2023_strict"]
        ref_h32 = ref_le["horizons_pure_atr14_2t"]["H32"]
        ref_cg = ref_le["contrast_group_counts"]
        got_mean = float(np.nanmean(na32[ok_h32]))
        mean_err = abs(got_mean - float(ref_h32["mean_net_advance_atr"]))

        assert int(filled.sum()) == int(ref_h32["n_filled"]), f"{pk} n_filled mismatch"
        assert int(ok_h32.sum()) == int(ref_h32["n_valid_strict_non_truncated"]), f"{pk} n_valid mismatch"
        assert int((filled & (~trunc32) & cross32).sum()) == int(ref_h32["n_excluded_cross_2024_boundary"]), f"{pk} cross2024 mismatch"
        assert int(is_high.sum()) == int(ref_cg["high_net_advance_h32_ge_1p5_atr"]), f"{pk} high_adv mismatch"
        assert int(is_l12.sum()) == int(ref_cg["l1_l2_stall"]), f"{pk} l1_l2 mismatch"
        assert mean_err < 1e-12, f"{pk} h32 mean err {mean_err}"
        parity_table[pk] = {
            "n_filled_exact": int(filled.sum()),
            "n_h32_valid_strict_exact": int(ok_h32.sum()),
            "n_h32_excluded_cross2024_exact": int((filled & (~trunc32) & cross32).sum()),
            "n_high_adv_exact": int(is_high.sum()),
            "n_l1_l2_stall_exact": int(is_l12.sum()),
            "h32_mean_abs_err": mean_err,
            "exact_parity_pass": True,
        }

    # Build per-cohort caches (applying pre-outcome admission + clean H32 outcome filter cleanly)
    pool_cohort_names = {
        "A2_SB1_MainTF": "Cohort_W2_A2_SB1_MainTF",
        "B2_Evo2A_MainTF": "Cohort_W2_B2_Evo2A_MainTF",
        "A1_SB1_ShortTF": "Cohort_W2_A1_SB1_ShortTF",
    }
    pool_audits: dict[str, Any] = {}
    for pk, cname in pool_cohort_names.items():
        tf_vocab = pool_tf_vocabs[pk]
        pm = (df_seal["pool"].to_numpy() == pk)
        pre_admit = pm & elig_all  # has_w128_history & r4_valid_w128 & sha16_verified (100% verified above!)
        filled = (out_df["fill_status"].to_numpy() == "FILLED")
        trunc32 = out_df["truncated_H32"].fillna(True).to_numpy(dtype=bool)
        cross32 = out_df["cross_2024_H32"].fillna(False).to_numpy(dtype=bool)
        h32_end = out_df["h_end_ts_H32"].fillna(-1).to_numpy(dtype=np.int64)
        is_24 = df_seal["is_2024_already_viewed"].to_numpy(dtype=bool)
        na32 = out_df["net_advance_atr_H32"].to_numpy(dtype=np.float64)

        # Clean outcomes:
        # - For <=2023 signals: FILLED & (~truncated_H32) & (h32_end < 1704067200)
        # - For 2024 appendix:  FILLED & (~truncated_H32) & (h32_end < 1735689600)
        clean_le23 = pre_admit & (~is_24) & filled & (~trunc32) & (~cross32) & (h32_end < CUTOFF_2024_SHANGHAI) & np.isfinite(na32)
        clean_2024 = pre_admit & is_24 & filled & (~trunc32) & (h32_end < CUTOFF_2025_SHANGHAI) & np.isfinite(na32)
        keep_mask = clean_le23 | clean_2024
        g_idxs = np.flatnonzero(keep_mask)
        ep_idxs = global_to_elig_pos[g_idxs]
        assert (ep_idxs >= 0).all()

        sub_seal = df_seal.iloc[g_idxs].reset_index(drop=True)
        sub_out = out_df.iloc[g_idxs].reset_index(drop=True)
        n_c = len(g_idxs)

        # Construct pool-specific R matrix (tf_onehot + 8 scalars)
        tf_oh = np.zeros((n_c, len(tf_vocab)), dtype=np.float32)
        for ti, tf_name in enumerate(tf_vocab):
            tf_oh[:, ti] = (sub_seal["timeframe"].to_numpy() == tf_name).astype(np.float32)
        R_c = np.concatenate([tf_oh, R_raw_scalar[ep_idxs]], axis=1).astype(np.float32)
        S_c = S_elig[ep_idxs]
        W_c = sub_seal[W1_FULL_COLS].to_numpy(dtype=np.float32)
        T_c = T_elig[ep_idxs]
        K_c = K_elig[ep_idxs]
        I_c = {sd: I_elig[sd][ep_idxs] for sd in SEEDS_M3}
        M_c = {sd: m3_sealed[sd][g_idxs].astype(np.float32) for sd in SEEDS_M3}

        e1_exec = sub_out["e1_executed_for_forensics"].fillna(False).to_numpy(dtype=bool)
        e1_ex_ts = sub_out["e1_exit_ts"].fillna(-1).to_numpy(dtype=np.int64)
        e1_cross = sub_out["e1_cross_2024_boundary"].fillna(False).to_numpy(dtype=bool)
        fcls = sub_out["forensic_class_strict_le23"].astype(str).to_numpy()
        y_hi = (sub_out["net_advance_atr_H32"].to_numpy(dtype=np.float64) >= HIGH_NET_ADVANCE_H32_ATR_THRESH).astype(np.int32)
        # Strict L1+L2 evaluation validity: for <=2023 signals require e1_exit_ts < 1704067200; for 2024 require < 1735689600
        sub_is24 = sub_seal["is_2024_already_viewed"].to_numpy(dtype=bool)
        l12_valid = e1_exec & np.where(sub_is24, e1_ex_ts < CUTOFF_2025_SHANGHAI, (~e1_cross) & (e1_ex_ts < CUTOFF_2024_SHANGHAI))
        is_l12 = l12_valid & np.isin(fcls, ["L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B"])

        meta_c = pd.DataFrame({
            "event_uid": sub_seal["signal_key"].astype(str),
            "cohort": cname,
            "symbol": sub_seal["symbol"].astype(str),
            "timeframe": sub_seal["timeframe"].astype(str),
            "segment_key": (sub_seal["contract_id"].astype(str) + "|" + sub_seal["dom_start_date"].astype(str) + "|" + sub_seal["dom_end_date"].astype(str)),
            "bar_idx": sub_seal["bar_idx"].to_numpy(dtype=np.int64),
            "side": sub_seal["side"].to_numpy(dtype=np.int32),
            "signal_open_ts": sub_seal["signal_open_ts"].to_numpy(dtype=np.int64),
            "signal_close_ts": sub_seal["signal_close_ts"].to_numpy(dtype=np.int64),
            "win_start_ts": win_start_ts_all[g_idxs],
            "outcome_end_ts": sub_out["h_end_ts_H32"].to_numpy(dtype=np.int64),
            "e1_exit_ts": np.where(e1_exec, e1_ex_ts, -1).astype(np.int64),
            "y_primary": y_hi,
            "is_l1_l2_strict": is_l12,
            "l1_l2_eval_valid": l12_valid,
            "net_advance_h32": sub_out["net_advance_atr_H32"].to_numpy(dtype=np.float64),
            "forensic_class_strict": fcls,
        })
        meta_c["natural_wave_id"] = build_natural_wave_ids(meta_c, cohort_prefix=pk)

        mp = LOCAL_CACHE_INC01 / f"{cname}_meta.parquet"
        fp = LOCAL_CACHE_INC01 / f"{cname}_features_cache.npz"
        meta_c.to_parquet(mp, index=False)
        np.savez(
            fp,
            R=R_c, S=S_c, W=W_c, T=T_c, K_phys=K_c,
            I_17=I_c[17], I_43=I_c[43], I_89=I_c[89],
            M_17=M_c[17], M_43=M_c[43], M_89=M_c[89],
        )

        pre20_nw = int(meta_c.loc[meta_c["signal_close_ts"] < CUTOFF_2020_SHANGHAI, "natural_wave_id"].nunique())
        eval_years = [2020, 2021, 2022, 2023] if pre20_nw >= 300 else [2021, 2022, 2023]
        pool_audits[cname] = {
            "pool": pk,
            "symbols": sorted(meta_c["symbol"].unique().tolist()),
            "n_symbols": int(meta_c["symbol"].nunique()),
            "timeframes": list(tf_vocab),
            "n_sealed_total": int(pm.sum()),
            "n_pre_outcome_admitted_all": int(pre_admit.sum()),
            "n_pre_outcome_admitted_le23": int((pre_admit & (~is_24)).sum()),
            "n_clean_h32_le23": int(clean_le23.sum()),
            "n_clean_h32_2024_already_viewed": int(clean_2024.sum()),
            "n_clean_h32_excluded_cross2024": int((pre_admit & (~is_24) & filled & (~trunc32) & cross32).sum()),
            "pre2020_natural_waves": pre20_nw,
            "fold_schedule_rule_triggered": "3fold_2021_2023_due_to_pre2020_waves_lt_300" if pre20_nw < 300 else "4fold_2020_2023",
            "eval_years": eval_years,
            "by_year_clean_events": {str(yr): int(((meta_c["signal_close_ts"] >= pd.Timestamp(f"{yr}-01-01").value // 10**9) & (meta_c["signal_close_ts"] < pd.Timestamp(f"{yr+1}-01-01").value // 10**9)).sum()) for yr in range(2016, 2025)},
            "feature_dims": {"R": int(R_c.shape[1]), "S_only": 83, "W_only": int(W_c.shape[1]), "T_only": int(T_c.shape[1]), "I": 128, "M": 128, "K_phys": len(K_PHYS_COLS)},
            "meta_cache_sha256": sha256_file(mp),
            "feat_cache_sha256": sha256_file(fp),
        }

    return {
        "seconds": round(time.perf_counter() - t0, 2),
        "w2b_v2_strict_outcomes_parquet": str(out_parquet.relative_to(ROOT)),
        "w2b_v2_strict_outcomes_rows": int(len(out_df)),
        "w2b_v2_strict_outcomes_sha256": sha256_file(out_parquet),
        "w2b_v2_exact_parity_vs_work_order_a": parity_table,
        "w2_m3_pretrained_200sample_cpu_parity": {
            "n_checked": int(m3_parity_checked),
            "max_abs_err_by_seed": {str(sd): v for sd, v in m3_parity_max_err.items()},
            "all_lt_1e5": bool(all(v < 1e-5 for v in m3_parity_max_err.values()) and m3_parity_checked >= 150),
        },
        "cohorts": pool_audits,
    }


def run_feature_and_asset_extraction(*, write_ledger: bool = True) -> dict[str, Any]:
    enforce_cpu_only_inc01(2)
    t0 = time.perf_counter()
    arm_dirs = discover_pretrained_arm_dirs()
    m3_init_models = {sd: load_verified_model(Path(arm_dirs["M3"][sd]), "init", "M3", sd) for sd in SEEDS_M3}
    m3_pre_models = {sd: load_verified_model(Path(arm_dirs["M3"][sd]), "pretrained", "M3", sd) for sd in SEEDS_M3}

    d1_audit = extract_d1_cohort_cache(m3_init_models, m3_pre_models)
    w2_audit = extract_w2_outcomes_and_features_cache(m3_init_models, m3_pre_models)

    audit = {
        "module": "INC01_ASSET_AND_COHORT_AUDIT",
        "status": "PASS",
        "seconds": round(time.perf_counter() - t0, 2),
        "gpu_hours_used": 0.0,
        "torch_num_threads": int(torch.get_num_threads()),
        "work_order_a_w2b_v2_cache_origin": "Generated read-only in runs/wo_inc01_20261215/local_cache/w2b_v2_strict_outcomes.parquet (122,252 rows) with 100.00% verified parity vs runs/kaggle_batch15_r2_20261215/W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json",
        "w2b_v2_strict_outcomes_parquet": w2_audit["w2b_v2_strict_outcomes_parquet"],
        "w2b_v2_strict_outcomes_rows": w2_audit["w2b_v2_strict_outcomes_rows"],
        "w2b_v2_strict_outcomes_sha256": w2_audit["w2b_v2_strict_outcomes_sha256"],
        "w2b_v2_exact_parity_vs_work_order_a": w2_audit["w2b_v2_exact_parity_vs_work_order_a"],
        "w2_m3_pretrained_200sample_cpu_parity": w2_audit["w2_m3_pretrained_200sample_cpu_parity"],
        "cohorts": {
            "Cohort_D1_MA10_20": d1_audit,
            **w2_audit["cohorts"],
        },
    }
    out_p = write_json(OUT_INC01 / "INC01_ASSET_AND_COHORT_AUDIT.json", audit)
    if write_ledger:
        row = append_ledger_inc01(
            "WO_INC01_ASSET_AND_FEATURE_EXTRACTION",
            "PASS",
            {
                "seconds": audit["seconds"],
                "w2b_v2_strict_outcomes_sha256": audit["w2b_v2_strict_outcomes_sha256"],
                "w2_m3_200sample_max_err": max(w2_audit["w2_m3_pretrained_200sample_cpu_parity"]["max_abs_err_by_seed"].values()),
                "cohorts_eval_years": {k: v["eval_years"] for k, v in audit["cohorts"].items()},
                "report": str(out_p.relative_to(OUT_INC01)),
            },
            track="extract_inc01",
        )
        audit["trial_id"] = row["trial_id"]
        write_json(out_p, audit)
    return audit


if __name__ == "__main__":
    res = run_feature_and_asset_extraction()
    print(json.dumps({
        "status": res["status"],
        "trial_id": res.get("trial_id"),
        "seconds": res["seconds"],
        "w2_parity": res["w2b_v2_exact_parity_vs_work_order_a"],
        "m3_200sample_parity": res["w2_m3_pretrained_200sample_cpu_parity"],
        "eval_years": {k: v["eval_years"] for k, v in res["cohorts"].items()},
    }, indent=2, ensure_ascii=False))
