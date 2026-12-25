"""Constitution-Pure (D-75 + Mirror-Symmetric) Causal Feature Block Builder & R Decomposition for WO-R2-PARSIMONY-01.

ZERO Batch 1 M3 weights or embeddings (never reads I_* or M_* arrays).
Strictly separates:
- Non-D75 / non-mirror components of WO-INC-01's control R (`side`, `session_oh`)
- Constitution-pure R components (`log(atr14/close)`, `native_sl_atr`, `use_half_atr_floor`, optional `tf_oh`)
- 10 pre-registered Constitution-pure explicit causal blocks:
  K_phys (10D), S_compact_16D (16D), T_compact_14D (14D),
  and the exact 7 W1 grammar sub-blocks (194D total).
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..batch15.w1_grammar import MA_POOL_W1, W1_SCHEMA
from .protocol_r2p import INC01_LOCAL_CACHE

# Exact timeframe vocabularies per W2 pool (matching wo_inc01/extract_features_cpu.py)
POOL_TF_VOCABS: dict[str, tuple[str, ...]] = {
    "Cohort_W2_A2_SB1_MainTF": ("30m", "60m", "240m"),
    "Cohort_W2_B2_Evo2A_MainTF": ("30m", "60m", "120m", "240m"),
    "Cohort_W2_A1_SB1_ShortTF": ("10m", "15m"),
}

# Exact r4 x83 indices for pre-registered S_compact_16D (100% mirror-symmetric & D-75 bar-order)
# 7 core MA distances (MA5,10,20,35,50,60,120) + 7 core MA slopes + body_atr + range_atr
S_COMPACT_INDICES: tuple[int, ...] = (
    8, 11, 14, 17, 20, 23, 26,  # ma{5,10,20,35,50,60,120}_distance_atr
    9, 12, 15, 18, 21, 24, 27,  # ma{5,10,20,35,50,60,120}_slope_period_atr
    1, 4,                        # body_atr, range_atr
)
S_COMPACT_NAMES: tuple[str, ...] = (
    "ma5_dist", "ma10_dist", "ma20_dist", "ma35_dist", "ma50_dist", "ma60_dist", "ma120_dist",
    "ma5_slope", "ma10_slope", "ma20_slope", "ma35_slope", "ma50_slope", "ma60_slope", "ma120_slope",
    "body_atr", "range_atr",
)

T_COMPACT_NAMES: tuple[str, ...] = tuple(
    [f"t_mean16_v_ma{p}" for p in MA_POOL_W1] + [f"t_accel8v8_v_ma{p}" for p in MA_POOL_W1]
)

K_PHYS_NAMES: tuple[str, ...] = (
    "wick_asym_cur", "wick_asym_mean5", "body_ratio_cur", "body_dir_cur",
    "range_compression_5_20", "atr_ratio_14_60", "close_pos_in_range_20",
    "gap_abs_mean5", "bar_return_skew20", "consec_dir_bars",
)

# Exact 7-block partition of W1_SCHEMA["w1_full"] (21 + 5 + 35 + 16 + 39 + 18 + 60 = 194)
W1_FULL_COLS: list[str] = list(W1_SCHEMA["w1_full"])
W1_COL_TO_IDX: dict[str, int] = {c: i for i, c in enumerate(W1_FULL_COLS)}
W1_SUBBLOCK_KEYS: tuple[str, ...] = (
    "block_a_kin",
    "block_a_subwave",
    "block_a_timing",
    "block_b_order",
    "block_c_rail",
    "block_d_fan",
    "block_f_exitwin",
)
W1_SUBBLOCK_INDICES: dict[str, tuple[int, ...]] = {
    k: tuple(W1_COL_TO_IDX[c] for c in W1_SCHEMA[k]) for k in W1_SUBBLOCK_KEYS
}
assert sum(len(v) for v in W1_SUBBLOCK_INDICES.values()) == len(W1_FULL_COLS)

PURE_MORPH_BLOCK_NAMES: tuple[str, ...] = (
    "K_phys",
    "S_compact_16D",
    "T_compact_14D",
    "W1_block_a_kin",
    "W1_block_a_subwave",
    "W1_block_a_timing",
    "W1_block_b_order",
    "W1_block_c_rail",
    "W1_block_d_fan",
    "W1_block_f_exitwin",
)


def compute_t_compact_14d(T_raw: np.ndarray) -> np.ndarray:
    """Compute pre-registered 14D summary of 224D slope trajectories (7 MAs x [mean last 16, accel 8 vs prev 8])."""
    T = np.asarray(T_raw, dtype=np.float64)
    n = T.shape[0]
    n_ma = len(MA_POOL_W1)
    means = np.full((n, n_ma), np.nan, dtype=np.float64)
    accels = np.full((n, n_ma), np.nan, dtype=np.float64)
    for m in range(n_ma):
        seg32 = T[:, m * 32 : (m + 1) * 32]
        last16 = seg32[:, 16:32]
        prev8 = seg32[:, 16:24]
        last8 = seg32[:, 24:32]
        with np.errstate(all="ignore"):
            means[:, m] = np.nanmean(last16, axis=1)
            accels[:, m] = np.nanmean(last8, axis=1) - np.nanmean(prev8, axis=1)
    return np.concatenate([means, accels], axis=1)


def decompose_r_matrix(R_raw: np.ndarray, cohort: str) -> dict[str, tuple[np.ndarray, list[str], bool]]:
    """Decompose WO-INC-01 R into physical sub-components with explicit Constitutional purity flag (D-75 + mirror).

    Returns map: name -> (array_2d, col_names, is_constitution_pure).
    Layout of R_raw: [tf_oh (K_tf), side (1), log_atr_close (1), session_oh (4), native_sl_atr (1), use_half_atr_floor (1)].
    """
    R = np.asarray(R_raw, dtype=np.float64)
    tf_vocab = POOL_TF_VOCABS[cohort]
    k_tf = len(tf_vocab)
    assert R.shape[1] == k_tf + 8, f"{cohort}: expected R dim {k_tf + 8}, got {R.shape[1]}"

    idx_tf = list(range(0, k_tf))
    idx_side = [k_tf]
    idx_vol = [k_tf + 1]
    idx_sess = list(range(k_tf + 2, k_tf + 6))
    idx_geom = [k_tf + 6, k_tf + 7]

    all_names = (
        [f"tf_{t}" for t in tf_vocab]
        + ["side", "log_atr14_close", "sess_night", "sess_morning", "sess_afternoon", "sess_other", "native_sl_atr", "use_half_atr_floor"]
    )

    def _pick(idxs: list[int]) -> tuple[np.ndarray, list[str]]:
        return R[:, idxs].copy(), [all_names[i] for i in idxs]

    idx_pure_no_tf = idx_vol + idx_geom
    idx_pure_plus_tf = idx_tf + idx_vol + idx_geom
    idx_no_sess = idx_tf + idx_side + idx_vol + idx_geom
    idx_no_side = idx_tf + idx_vol + idx_sess + idx_geom
    idx_no_tf = idx_side + idx_vol + idx_sess + idx_geom

    return {
        "R_full": (R.copy(), list(all_names), False),
        "R_pure_plus_tf": (*_pick(idx_pure_plus_tf), True),
        "R_pure_no_tf": (*_pick(idx_pure_no_tf), True),
        "R_tf_only": (*_pick(idx_tf), True),
        "R_vol_only": (*_pick(idx_vol), True),
        "R_geom_only": (*_pick(idx_geom), True),
        "R_side_only": (*_pick(idx_side), False),
        "R_session_only": (*_pick(idx_sess), False),
        "R_minus_session": (*_pick(idx_no_sess), False),
        "R_minus_side": (*_pick(idx_no_side), False),
        "R_minus_tf": (*_pick(idx_no_tf), False),
    }


def load_cohort_pure_causal_bundle(cohort: str) -> dict[str, Any]:
    """Read-only load of W2-B v2 meta + causal R/S/W/T/K_phys + multi-horizon outcomes.

    STRICTLY EXCLUDES Batch 1 M3 arrays (I_*, M_*) — never touches or loads them!
    """
    meta_p = INC01_LOCAL_CACHE / f"{cohort}_meta.parquet"
    npz_p = INC01_LOCAL_CACHE / f"{cohort}_features_cache.npz"
    w2b_p = INC01_LOCAL_CACHE / "w2b_v2_strict_outcomes.parquet"
    if not (meta_p.exists() and npz_p.exists() and w2b_p.exists()):
        raise FileNotFoundError(f"Missing local WO-INC-01 read-only cache for {cohort}")

    meta = pd.read_parquet(meta_p).reset_index(drop=True)
    # Verify zero 2025/2026 & zero 5 transfer symbols
    forbidden_syms = {"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"}
    present_syms = set(meta["symbol"].astype(str).unique())
    assert not (present_syms & forbidden_syms), f"Forbidden transfer symbols present: {present_syms & forbidden_syms}"
    assert int(meta["signal_close_ts"].max()) < 1735689600, "2025+ signal_close_ts detected!"

    # Merge multi-horizon outcomes (H8, H16, H32, H48) from verified w2b_v2_strict_outcomes.parquet
    w2b = pd.read_parquet(
        w2b_p,
        columns=[
            "signal_key",
            "net_advance_atr_H8", "h_end_ts_H8", "truncated_H8", "cross_2024_H8",
            "net_advance_atr_H16", "h_end_ts_H16", "truncated_H16", "cross_2024_H16",
            "net_advance_atr_H32", "h_end_ts_H32", "truncated_H32", "cross_2024_H32",
            "net_advance_atr_H48", "h_end_ts_H48", "truncated_H48", "cross_2024_H48",
        ],
    )
    meta = meta.merge(w2b, left_on="event_uid", right_on="signal_key", how="left", validate="one_to_one")
    assert meta["signal_key"].notna().all(), f"{cohort}: failed 1-to-1 merge with w2b_v2_strict_outcomes"
    assert float(np.nanmax(np.abs(meta["net_advance_h32"].to_numpy() - meta["net_advance_atr_H32"].to_numpy()))) < 1e-12

    # Explicitly load ONLY explicit causal arrays — NEVER access I_* or M_* keys!
    with np.load(npz_p, allow_pickle=False) as npz:
        R_raw = npz["R"].astype(np.float64)
        S_raw = npz["S"].astype(np.float64)
        W_raw = npz["W"].astype(np.float64)
        T_raw = npz["T"].astype(np.float64)
        K_raw = npz["K_phys"].astype(np.float64)

    r_decomp = decompose_r_matrix(R_raw, cohort)
    S_compact = S_raw[:, list(S_COMPACT_INDICES)].copy()
    T_compact = compute_t_compact_14d(T_raw)

    morph_blocks: dict[str, tuple[np.ndarray, list[str]]] = {
        "K_phys": (K_raw, list(K_PHYS_NAMES)),
        "S_compact_16D": (S_compact, list(S_COMPACT_NAMES)),
        "T_compact_14D": (T_compact, list(T_COMPACT_NAMES)),
    }
    for wk in W1_SUBBLOCK_KEYS:
        idxs = list(W1_SUBBLOCK_INDICES[wk])
        morph_blocks[f"W1_{wk}"] = (W_raw[:, idxs].copy(), [W1_FULL_COLS[i] for i in idxs])

    # Assemble complete Constitution-pure flat feature matrix (for train-only sparse & Top-K screening)
    r_pure_tf, r_pure_tf_names, _ = r_decomp["R_pure_plus_tf"]
    pure_parts = [r_pure_tf] + [morph_blocks[b][0] for b in PURE_MORPH_BLOCK_NAMES]
    pure_names = list(r_pure_tf_names)
    for b in PURE_MORPH_BLOCK_NAMES:
        pure_names.extend([f"{b}__{c}" for c in morph_blocks[b][1]])
    X_pure_all = np.concatenate(pure_parts, axis=1)

    return {
        "cohort": cohort,
        "meta": meta,
        "R_raw": R_raw,
        "S_raw": S_raw,
        "W_raw": W_raw,
        "T_raw": T_raw,
        "K_raw": K_raw,
        "r_decomp": r_decomp,
        "morph_blocks": morph_blocks,
        "X_pure_all": X_pure_all,
        "pure_feature_names": pure_names,
    }
