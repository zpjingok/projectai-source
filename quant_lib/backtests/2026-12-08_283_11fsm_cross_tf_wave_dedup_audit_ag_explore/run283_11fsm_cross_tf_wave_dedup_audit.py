#!/usr/bin/env python3
"""Run 283: 11 Canonical FSM Cross-Timeframe Independent Physical Wave Overlap, Conflict,
Friction-Adjusted Lift & Drop-One Audit (2016-2024 Domestic All_15 Real Main Contracts).

Constitutional Guarantees:
- Strictly locked to `<= 2024-12-31` (`0` OOT_2025 / Vault_2026 cartridge consumption).
- Domestic `CONSTITUTIONAL_ALL_15` (zero `SHFE.au` / `SHFE.ag`), 1m-synthesized real main contracts
  with ratio-anchored index pre-warmup (zero roll-yield continuous index distortion).
- Pure OHLC causal bar-sequence execution (`D-75`, zero clock), `next_open` fill + `C-05` limit-lock
  rejection/deferral, real roundtrip fee + `1t` primary / `2t` stress slippage.
- Native cross-TF scale-isomorphic physical wave deduplication (`scale_isomorphic_dedup.py`, `0` new free params).
- All report numbers programmatically generated from `run283_results.json` (Iron Rule 7).
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import resource
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "quant_lib") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "quant_lib"))

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.climax_orbit_fsm.v2 import (
    precompute_climax_orbit_v2_context,
    scan_climax_orbit_v2_for_side,
)
from quant_lib.regimes.distilled_c0_microvalley_fsm.distilled_presets_v1 import (
    precompute_distilled_presets_v1_context,
    scan_box_pinch_guard_for_side,
    scan_swing_c0_for_side,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    precompute_ma2035_orbit_v2_context,
    scan_ma2035_orbit_v2_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (
    precompute_ma_puff_shrink_context,
    scan_ma_puff_shrink_for_side,
)
from quant_lib.regimes.macro_trend_bg_fsm.macro_trend_bg_v1 import (
    precompute_macro_trend_bg_v1_context,
    scan_macro_trend_bg_v1_for_side,
)
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)
from quant_lib.regimes.turtle_soup_state.v4 import (
    STATE_L3_POST_SPOON_CORRIDOR,
    STATE_L4_ANCHOR_SWEEP_DANGER,
    precompute_turtle_soup_v4,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (
    precompute_window_queue_pinch_v2_context,
    scan_wqp_veto_v2_for_side,
)
from quant_lib.self_learner.archive_audit import (
    _load_contract_bar_arrays,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from quant_lib.self_learner.data_guard import (
    DESIGN_2025_START_TS,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    OHLCVSeries,
    aggregate_1m_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    get_or_build_cost_spec,
    load_cost_specs,
    load_tq_archive_series,
    slice_ohlc_series_to_close_cutoff,
)
from quant_lib.self_learner.phase3_atlas.atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    SESSION_BAR_TFS,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _tf_to_minutes,
)
from quant_lib.self_learner.phase3_atlas.sample_atlas import (
    LeakageGuardError,
    assert_no_post_2024_timestamps,
)
from quant_lib.self_learner.scale_isomorphic_dedup import assign_causal_wave_clusters
from quant_lib.self_learner.stats_gate import DOMESTIC_TRADING_DAY_SHIFT_SEC

OUT_DIR = Path(__file__).resolve().parent
ARCHIVE_ROOT = REPO_ROOT / "market-data" / "tq-pro-archive"
TIMEFRAMES: tuple[str, ...] = ("30m", "60m", "120m")
HORIZONS: tuple[int, ...] = (12, 24)
HISTORY_START_DATE = "2016-01-01"
HISTORY_END_DATE = "2024-12-31"

# Canonical 8 positive FSMs + Preset A control benchmark, with native (f, m, s) scale for wave dedup
POSITIVE_FSMS: tuple[dict[str, Any], ...] = (
    {"id": "FSM_01", "cn": "青春活力初生波", "fms": (20, 35, 50), "in_struct_pool": True},
    {"id": "FSM_02", "cn": "逐级圆弧级联", "fms": (10, 20, 35), "in_struct_pool": True},
    {"id": "FSM_03", "cn": "双轨平行轨道", "fms": (20, 35, 50), "in_struct_pool": True},
    {"id": "FSM_04", "cn": "细轨托底大背景", "fms": (35, 50, 60), "in_struct_pool": True},
    {"id": "FSM_06", "cn": "呼吸囊张缩", "fms": (10, 20, 35), "in_struct_pool": True},
    {"id": "FSM_07", "cn": "单均线S弯", "fms": (10, 20, 35), "in_struct_pool": True},
    {"id": "FSM_08", "cn": "顺势好K原语", "fms": (10, 20, 35), "in_struct_pool": False},
    {"id": "FSM_09_BO", "cn": "拧绳箱体破箱", "fms": (10, 20, 35), "in_struct_pool": True},
    {"id": "PRESET_A", "cn": "零号蓄势顺排预设", "fms": (10, 20, 35), "in_struct_pool": False},
)
POS_IDS: tuple[str, ...] = tuple(x["id"] for x in POSITIVE_FSMS)
STRUCT_IDS: tuple[str, ...] = tuple(x["id"] for x in POSITIVE_FSMS if x["in_struct_pool"])
CN_NAME: dict[str, str] = {x["id"]: x["cn"] for x in POSITIVE_FSMS}
FMS_MAP: dict[str, tuple[int, int, int]] = {x["id"]: tuple(x["fms"]) for x in POSITIVE_FSMS}

GUARD_DEFS: tuple[dict[str, str], ...] = (
    {"id": "FSM_05_VETO", "cn": "退窗枯竭原生否决"},
    {"id": "FSM_09_COIL", "cn": "拧绳盘整箱体禁入"},
    {"id": "FSM_10_CLIMAX", "cn": "离轨高潮警戒"},
    {"id": "FSM_11_BAN", "cn": "海龟汤勺子真禁入"},
    {"id": "GUARD_G_VETO", "cn": "外层解耦护栏否决"},
)
GUARD_IDS: tuple[str, ...] = tuple(x["id"] for x in GUARD_DEFS)
for _g in GUARD_DEFS:
    CN_NAME[_g["id"]] = _g["cn"]


@dataclass
class WaveEdgeEvent:
    fsm_id: str
    symbol: str
    contract_code: str
    timeframe: str
    ma_fms: tuple[int, int, int]
    decision_close_ts: int
    entry_ts: int
    direction: int
    year: int
    trading_day_id: int
    initial_stop_ticks: float | None
    initial_risk_sigma: float
    entry_edge_score: float
    net_1t_h12: float
    net_2t_h12: float
    mfe_h12: float
    mae_h12: float
    net_1t_h24: float
    net_2t_h24: float
    mfe_h24: float
    mae_h24: float
    valid_h12: bool
    valid_h24: bool
    guard_mask: int  # Bitmask over GUARD_IDS


def _compute_atr14_causal(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    n = int(c.shape[0])
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = c[0]
    prev_c[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    cs = np.concatenate([[0.0], np.cumsum(tr)])
    atr = np.empty(n, dtype=np.float64)
    for k in range(1, min(14, n + 1)):
        atr[k - 1] = cs[k] / float(k)
    if n >= 14:
        atr[13:] = (cs[14:] - cs[:-14]) / 14.0
    return np.maximum(atr, 1e-12)


def scan_all_11_fsms_vectorized(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
) -> dict[int, dict[str, np.ndarray]]:
    """Vectorized strictly causal scan of all 11 canonical FSMs + Preset A + Guard G for both sides `{+1, -1}`."""
    n = int(c.shape[0])
    prim_ctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
    box_ctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=prim_ctx)
    box_scan = scan_box_ma_comp(box_ctx)
    sfsm_ctx = precompute_s_fsm_context(o, h, l, c, periods=(5, 10, 20, 35, 50, 60))

    tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=prim_ctx, shared_box_ctx=box_ctx)
    sac_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=prim_ctx, shared_box_ctx=box_ctx)
    orb_ctx = precompute_ma2035_orbit_v2_context(
        o, h, l, c, pair=(20, 35), shared_prim_ctx=prim_ctx, shared_sfsm_ctx=sfsm_ctx
    )
    mbg_ctx = precompute_macro_trend_bg_v1_context(o, h, l, c)
    wqp_ctx = precompute_window_queue_pinch_v2_context(o, h, l, c, shared_prim_ctx=prim_ctx, shared_box_ctx=box_ctx)
    puf_ctx = precompute_ma_puff_shrink_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120))
    clm_ctx = precompute_climax_orbit_v2_context(o, h, l, c, triad=(10, 20, 35))
    ts4_ctx = precompute_turtle_soup_v4(o, h, l, c)
    dctx = precompute_distilled_presets_v1_context(o, h, l, c)

    sf10 = scan_single_ma_s_fsm(sfsm_ctx, 10)
    sf20 = scan_single_ma_s_fsm(sfsm_ctx, 20)
    coil_veto = np.asarray(box_scan["is_active_coil"], dtype=bool)
    rng_bar = np.maximum(h - l, 1e-12)
    body_ratio = np.abs(c - o) / rng_bar

    ts_spoon = ts4_ctx["modes"]["F1_SingleSpoon_Corridor"]
    ts_up = np.asarray(ts_spoon["state_up"], dtype=np.int32)
    ts_dn = np.asarray(ts_spoon["state_down"], dtype=np.int32)

    out: dict[int, dict[str, np.ndarray]] = {}
    for sgn in (1, -1):
        d1 = scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale="POOL_20_35_50")
        fsm01 = np.asarray(d1["is_youth_vigor"], dtype=bool) | np.asarray(d1["is_mature_hold"], dtype=bool)

        d2 = scan_seq_arc_cascade_v2_for_side(sac_ctx, sgn)
        fsm02 = (
            (np.asarray(d2["state"], dtype=np.int32) >= 1)
            | np.asarray(d2["is_wave12_cascade"], dtype=bool)
            | np.asarray(d2["is_dome35_branch"], dtype=bool)
        )

        d3 = scan_ma2035_orbit_v2_for_side(orb_ctx, sgn)
        fsm03 = (
            np.asarray(d3["active"], dtype=bool)
            | np.asarray(d3["is_cruise"], dtype=bool)
            | np.asarray(d3["is_pocket"], dtype=bool)
        )

        d4 = scan_macro_trend_bg_v1_for_side(mbg_ctx, sgn)
        fsm04 = np.asarray(d4["is_any_macro"], dtype=bool) | (np.asarray(d4["tier"], dtype=np.int32) >= 1)

        d5 = scan_wqp_veto_v2_for_side(wqp_ctx, sgn)
        fsm05_veto = np.asarray(d5["is_vetoed"], dtype=bool)

        d6 = scan_ma_puff_shrink_for_side(puf_ctx, sgn, pair=(10, 20))
        fsm06 = np.isin(d6["state_b"], [1, 2]) | np.isin(d6["state_a"], [1, 2])

        fsm07 = (np.asarray(sf10[sgn]["state"], dtype=np.int32) >= 2) | (
            np.asarray(sf20[sgn]["state"], dtype=np.int32) >= 2
        )

        if sgn == 1:
            p_dir = (c - l) / rng_bar
            signed_body = (c - o) / rng_bar
            wick_rev = (np.minimum(o, c) - l) / rng_bar
            fsm09_bo = np.asarray(box_scan["is_box_breakout_bull"], dtype=bool)
            ts_same, ts_opp = ts_up, ts_dn
        else:
            p_dir = (h - c) / rng_bar
            signed_body = (o - c) / rng_bar
            wick_rev = (h - np.maximum(o, c)) / rng_bar
            fsm09_bo = np.asarray(box_scan["is_box_breakout_bear"], dtype=bool)
            ts_same, ts_opp = ts_dn, ts_up
        fsm08 = ((h - l) > 1e-12) & (p_dir >= 0.62) & ((signed_body >= 0.35) | (wick_rev >= 0.35))

        d10 = scan_climax_orbit_v2_for_side(clm_ctx, sgn)
        fsm10_climax = np.asarray(d10["climax_onset"], dtype=bool) | np.asarray(d10["shock_flag"], dtype=bool)

        # TRUE `_Ban` labels from `classify_ts_v4_same_tf` (NOT misclassifying L1/L2 `_Allow` states!)
        fsm11_ban = (
            (ts_same == STATE_L4_ANCHOR_SWEEP_DANGER)
            | (ts_same == STATE_L3_POST_SPOON_CORRIDOR)
            | (ts_opp == STATE_L4_ANCHOR_SWEEP_DANGER)
        )

        sc0 = scan_swing_c0_for_side(dctx, sgn, fms=(10, 20, 35))
        preset_a = np.asarray(sc0["is_active"], dtype=bool)
        bpg = scan_box_pinch_guard_for_side(dctx, sgn, carrier_pair=(10, 20))
        guard_g_veto = np.asarray(bpg["is_hard_veto"], dtype=bool)

        out[sgn] = {
            "FSM_01": fsm01,
            "FSM_02": fsm02,
            "FSM_03": fsm03,
            "FSM_04": fsm04,
            "FSM_06": fsm06,
            "FSM_07": fsm07,
            "FSM_08": fsm08,
            "FSM_09_BO": fsm09_bo,
            "PRESET_A": preset_a,
            "FSM_05_VETO": fsm05_veto,
            "FSM_09_COIL": coil_veto,
            "FSM_10_CLIMAX": fsm10_climax,
            "FSM_11_BAN": fsm11_ban,
            "GUARD_G_VETO": guard_g_veto,
        }
    return out


def compute_fixed_horizon_outcomes(
    series: OHLCVSeries,
    atr14: np.ndarray,
    eval_indices: np.ndarray,
) -> dict[int, dict[str, np.ndarray]]:
    """Compute exact `next_open` + `C-05` limit-lock deferral fixed-N outcomes in ATR14 units for both sides."""
    n = series.n
    o, h, l, c = series.open, series.high, series.low, series.close
    ld = series.limit_lock_dir if series.limit_lock_dir is not None else np.zeros(n, dtype=np.int8)
    tick = float(series.cost_spec.tick)
    cost_1t = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0))
    cost_2t = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0))

    m = int(eval_indices.shape[0])
    res: dict[int, dict[str, np.ndarray]] = {}
    for sgn in (1, -1):
        fillable = np.zeros(m, dtype=bool)
        v12 = np.zeros(m, dtype=bool)
        v24 = np.zeros(m, dtype=bool)
        r1_12 = np.zeros(m, dtype=np.float64)
        r2_12 = np.zeros(m, dtype=np.float64)
        mfe12 = np.zeros(m, dtype=np.float64)
        mae12 = np.zeros(m, dtype=np.float64)
        r1_24 = np.zeros(m, dtype=np.float64)
        r2_24 = np.zeros(m, dtype=np.float64)
        mfe24 = np.zeros(m, dtype=np.float64)
        mae24 = np.zeros(m, dtype=np.float64)

        for pos, j_raw in enumerate(eval_indices.tolist()):
            j = int(j_raw)
            if j + 1 >= n:
                continue
            if int(ld[j + 1]) == sgn:  # C-05 same-direction limit lock at next_open
                continue
            fillable[pos] = True
            ep = float(o[j + 1])
            den = max(float(atr14[j]), tick)

            for H, v_arr, r1_arr, r2_arr, mfe_arr, mae_arr in (
                (12, v12, r1_12, r2_12, mfe12, mae12),
                (24, v24, r1_24, r2_24, mfe24, mae24),
            ):
                e_idx = j + H
                if e_idx >= n:
                    continue
                if int(ld[e_idx]) == -sgn:
                    k_un = e_idx + 1
                    while k_un < n and int(ld[k_un]) == -sgn:
                        k_un += 1
                    if k_un >= n:
                        continue
                    ex_px = max(tick, float(o[k_un]) - sgn * 2.0 * tick)
                else:
                    ex_px = float(c[e_idx])

                gross = sgn * (ex_px - ep)
                r1_arr[pos] = (gross - cost_1t) / den
                r2_arr[pos] = (gross - cost_2t) / den
                if sgn == 1:
                    mfe_arr[pos] = max(0.0, (float(np.max(h[j + 1 : e_idx + 1])) - ep) / den)
                    mae_arr[pos] = max(0.0, (ep - float(np.min(l[j + 1 : e_idx + 1]))) / den)
                else:
                    mfe_arr[pos] = max(0.0, (ep - float(np.min(l[j + 1 : e_idx + 1]))) / den)
                    mae_arr[pos] = max(0.0, (float(np.max(h[j + 1 : e_idx + 1])) - ep) / den)
                v_arr[pos] = True

        res[sgn] = {
            "fillable": fillable,
            "v12": v12,
            "v24": v24,
            "r1_12": r1_12,
            "r2_12": r2_12,
            "mfe12": mfe12,
            "mae12": mae12,
            "r1_24": r1_24,
            "r2_24": r2_24,
            "mfe24": mfe24,
            "mae24": mae24,
        }
    return res


def run_preflight_self_checks() -> dict[str, Any]:
    """Fast 3-second adversarial self-checks: mirror symmetry, zero look-ahead, and date lock."""
    rng = np.random.default_rng(20261208)
    n = 360
    c = 4000.0 + np.cumsum(rng.normal(0.0, 12.0, n))
    o = c - rng.normal(0.0, 4.0, n)
    h = np.maximum(o, c) + rng.uniform(1.0, 9.0, n)
    l = np.minimum(o, c) - rng.uniform(1.0, 9.0, n)

    # 1) Exact mirror symmetry `P' = K - P`
    K = 10000.0
    s_orig = scan_all_11_fsms_vectorized(o, h, l, c)
    s_mir = scan_all_11_fsms_vectorized(K - o, K - l, K - h, K - c)
    mirror_mismatches: dict[str, int] = {}
    for k in s_orig[1].keys():
        mm1 = int(np.sum(s_orig[1][k][70:] != s_mir[-1][k][70:]))
        mm2 = int(np.sum(s_orig[-1][k][70:] != s_mir[1][k][70:]))
        if mm1 + mm2 > 0:
            mirror_mismatches[k] = mm1 + mm2
    if mirror_mismatches:
        raise AssertionError(f"Mirror symmetry failed on: {mirror_mismatches}")

    # 2) Strict zero look-ahead (tamper future bars `t > 240` with +50% shock)
    cut = 240
    o2, h2, l2, c2 = o.copy(), h.copy(), l.copy(), c.copy()
    o2[cut + 1 :] *= 1.5
    h2[cut + 1 :] *= 1.6
    l2[cut + 1 :] *= 0.7
    c2[cut + 1 :] *= 1.4
    s_fut = scan_all_11_fsms_vectorized(o2, h2, l2, c2)
    lookahead_mismatches: dict[str, int] = {}
    for sgn in (1, -1):
        for k in s_orig[sgn].keys():
            mm = int(np.sum(s_orig[sgn][k][: cut + 1] != s_fut[sgn][k][: cut + 1]))
            if mm > 0:
                lookahead_mismatches[f"{k}_{sgn}"] = mm
    if lookahead_mismatches:
        raise AssertionError(f"Look-ahead violation detected: {lookahead_mismatches}")

    return {"mirror_symmetry_ok": True, "zero_lookahead_ok": True, "mismatches": 0}


def _block_bootstrap_p_gt_zero(
    day_ids: np.ndarray,
    vals: np.ndarray,
    *,
    n_boot: int = 800,
    seed: int = 283,
) -> float:
    """One-sided trading-day cluster bootstrap p-value for H0: mean(vals) <= 0."""
    if vals.size < 10:
        return 1.0
    uniq_days, inv = np.unique(day_ids, return_inverse=True)
    n_d = int(uniq_days.size)
    if n_d < 5:
        return 1.0
    day_sums = np.bincount(inv, weights=vals, minlength=n_d)
    day_cnts = np.bincount(inv, minlength=n_d).astype(np.float64)
    obs_mean = float(np.sum(day_sums) / max(float(np.sum(day_cnts)), 1.0))
    if obs_mean <= 0.0:
        return 1.0
    # Center day totals under H0 (mean = 0)
    h0_sums = day_sums - obs_mean * day_cnts
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_d, size=(n_boot, n_d))
    b_sums = np.sum(h0_sums[idx], axis=1)
    b_cnts = np.maximum(np.sum(day_cnts[idx], axis=1), 1.0)
    b_means = b_sums / b_cnts
    return float((1 + np.sum(b_means >= obs_mean)) / (n_boot + 1))


def summarize_wave_events(
    events: Sequence[WaveEdgeEvent],
    baseline_by_tf: Mapping[str, Mapping[str, float]],
    *,
    horizon: int = 24,
    bootstrap_seed: int = 283,
) -> dict[str, Any]:
    """Compute Constitution-compliant metrics on deduplicated independent physical wave events."""
    valid = [e for e in events if (e.valid_h24 if horizon == 24 else e.valid_h12)]
    n = len(valid)
    if n == 0:
        return {
            "n_waves": 0,
            "mean_1t_atr": 0.0,
            "mean_2t_atr": 0.0,
            "total_1t_atr": 0.0,
            "total_2t_atr": 0.0,
            "base_1t_atr": 0.0,
            "base_2t_atr": 0.0,
            "lift_1t_atr": 0.0,
            "lift_2t_atr": 0.0,
            "p_lift_1t_one_sided": 1.0,
            "p_abs_1t_one_sided": 1.0,
            "mean_mfe_atr": 0.0,
            "mean_mae_atr": 0.0,
            "mfe_mae_ratio": 0.0,
            "win_rate_1t": 0.0,
            "ex_top5pct_mean_1t_atr": 0.0,
            "ex_top5pct_total_1t_atr": 0.0,
            "n_active_symbols": 0,
            "n_positive_symbols_1t": 0,
            "median_symbol_mean_1t_atr": 0.0,
            "ex_top2_symbols_total_1t_atr": 0.0,
            "by_tf": {},
            "by_year": {},
        }

    r1 = np.array([e.net_1t_h24 if horizon == 24 else e.net_1t_h12 for e in valid], dtype=np.float64)
    r2 = np.array([e.net_2t_h24 if horizon == 24 else e.net_2t_h12 for e in valid], dtype=np.float64)
    mfe = np.array([e.mfe_h24 if horizon == 24 else e.mfe_h12 for e in valid], dtype=np.float64)
    mae = np.array([e.mae_h24 if horizon == 24 else e.mae_h12 for e in valid], dtype=np.float64)
    d_ids = np.array([e.trading_day_id for e in valid], dtype=np.int64)

    b1 = np.array([baseline_by_tf[e.timeframe][f"mean_1t_h{horizon}"] for e in valid], dtype=np.float64)
    b2 = np.array([baseline_by_tf[e.timeframe][f"mean_2t_h{horizon}"] for e in valid], dtype=np.float64)
    excess1 = r1 - b1
    excess2 = r2 - b2

    k_drop = max(1, int(np.ceil(0.05 * n))) if n >= 20 else 0
    s_r1 = np.sort(r1)
    ex5_arr = s_r1[:-k_drop] if k_drop > 0 else s_r1

    sym_vals: dict[str, list[float]] = defaultdict(list)
    tf_idx: dict[str, list[int]] = defaultdict(list)
    yr_idx: dict[int, list[int]] = defaultdict(list)
    for i, e in enumerate(valid):
        sym_vals[e.symbol].append(float(r1[i]))
        tf_idx[e.timeframe].append(i)
        yr_idx[e.year].append(i)

    sym_totals = np.sort(np.array([float(np.sum(sym_vals.get(s, []))) for s in CONSTITUTIONAL_ALL_15], dtype=np.float64))
    sym_means = [float(np.mean(v)) for v in sym_vals.values() if v]
    n_pos_sym = sum(1 for v in sym_vals.values() if float(np.sum(v)) > 0.0)
    ex_top2_sym_tot = float(np.sum(sym_totals[:-2])) if sym_totals.size > 2 else 0.0

    by_tf: dict[str, dict[str, Any]] = {}
    for tf in TIMEFRAMES:
        idxs = tf_idx.get(tf, [])
        if not idxs:
            by_tf[tf] = {"n_waves": 0, "mean_1t_atr": 0.0, "mean_2t_atr": 0.0, "lift_1t_atr": 0.0}
        else:
            ii = np.asarray(idxs, dtype=np.int64)
            by_tf[tf] = {
                "n_waves": int(ii.size),
                "mean_1t_atr": round(float(np.mean(r1[ii])), 4),
                "mean_2t_atr": round(float(np.mean(r2[ii])), 4),
                "lift_1t_atr": round(float(np.mean(excess1[ii])), 4),
                "mfe_mae_ratio": round(float(np.mean(mfe[ii]) / max(float(np.mean(mae[ii])), 1e-9)), 4),
            }

    by_year: dict[str, dict[str, Any]] = {}
    for yr in sorted(yr_idx.keys()):
        ii = np.asarray(yr_idx[yr], dtype=np.int64)
        by_year[str(yr)] = {
            "n_waves": int(ii.size),
            "mean_1t_atr": round(float(np.mean(r1[ii])), 4),
            "mean_2t_atr": round(float(np.mean(r2[ii])), 4),
            "lift_1t_atr": round(float(np.mean(excess1[ii])), 4),
            "total_1t_atr": round(float(np.sum(r1[ii])), 2),
        }

    mean_mfe = float(np.mean(mfe))
    mean_mae = float(np.mean(mae))
    return {
        "n_waves": n,
        "mean_1t_atr": round(float(np.mean(r1)), 4),
        "mean_2t_atr": round(float(np.mean(r2)), 4),
        "total_1t_atr": round(float(np.sum(r1)), 2),
        "total_2t_atr": round(float(np.sum(r2)), 2),
        "base_1t_atr": round(float(np.mean(b1)), 4),
        "base_2t_atr": round(float(np.mean(b2)), 4),
        "lift_1t_atr": round(float(np.mean(excess1)), 4),
        "lift_2t_atr": round(float(np.mean(excess2)), 4),
        "p_lift_1t_one_sided": round(_block_bootstrap_p_gt_zero(d_ids, excess1, seed=bootstrap_seed), 4),
        "p_abs_1t_one_sided": round(_block_bootstrap_p_gt_zero(d_ids, r1, seed=bootstrap_seed + 17), 4),
        "mean_mfe_atr": round(mean_mfe, 4),
        "mean_mae_atr": round(mean_mae, 4),
        "mfe_mae_ratio": round(mean_mfe / max(mean_mae, 1e-9), 4),
        "win_rate_1t": round(float(np.mean(r1 > 0.0)), 4),
        "ex_top5pct_mean_1t_atr": round(float(np.mean(ex5_arr)), 4),
        "ex_top5pct_total_1t_atr": round(float(np.sum(ex5_arr)), 2),
        "n_active_symbols": len(sym_vals),
        "n_positive_symbols_1t": int(n_pos_sym),
        "median_symbol_mean_1t_atr": round(float(np.median(sym_means)), 4) if sym_means else 0.0,
        "ex_top2_symbols_total_1t_atr": round(ex_top2_sym_tot, 2),
        "by_tf": by_tf,
        "by_year": by_year,
    }


def render_report_from_json(res: Mapping[str, Any], out_path: Path) -> None:
    """Programmatically render `report.md` exclusively from `run283_results.json` (Iron Rule 7)."""
    meta = res["meta"]
    aud = res["audit"]
    base = res["random_baseline_by_tf"]
    lines: list[str] = [
        "# Run 283 报告：十一大标准状态机跨周期独立波段重叠、打架、扣摩擦信息增量与逐一剔除体检（2016–2024 真实主力合约）",
        "",
        f"> **数据区间**：`{meta['start_date']} ~ {meta['end_date']}`（最大收盘时间戳 `{aud['max_close_ts']}` `< 2025-01-01`，**弹匣消耗 = `0`**）",
        f"> **品种与周期**：宪法十五标准品种（彻底去沪金沪银）× `{', '.join(meta['timeframes'])}` 1m 精确合成真实主力合约（`{aud['segments_synthesized']}/{aud['segments_total']}` 段，次棒开盘撮合 + 涨跌停递延，总评估棒数 `{aud['total_eval_bars']:,}`）",
        f"> **去重锁与参数**：挂载 `scale_isomorphic_dedup.py`（物理慢线尺度比 `0.5~2.0`、触发窗 `<= 2×较大周期`），**新增自由参数 = `0`**；自检：多空镜像 `{res['self_checks']['mirror_symmetry_ok']}`、零前视 `{res['self_checks']['zero_lookahead_ok']}`；峰值内存 `{aud['peak_rss_mb']:.1f} MB`、耗时 `{aud['elapsed_sec']:.1f}s`。",
        f"> **原始结果 JSON**：[`run283_results.json`](run283_results.json)",
        "",
        "## 一、全市场无条件随机方向基线（次棒开盘 + 真实双边摩擦，ATR14 单位）",
        "",
        "| 周期 | 可成交单向样本数 | 12棒1跳均值 / 2跳均值 | 24棒1跳均值 / 2跳均值 | 24棒 MFE / MAE (比值) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for tf in meta["timeframes"]:
        b = base[tf]
        lines.append(
            f"| `{tf}` | {b['n_valid_h24']:,} | `{b['mean_1t_h12']:+.4f}` / `{b['mean_2t_h12']:+.4f}` | "
            f"`{b['mean_1t_h24']:+.4f}` / `{b['mean_2t_h24']:+.4f}` | "
            f"`{b['mean_mfe_h24']:.3f}` / `{b['mean_mae_h24']:.3f}` (`{b['mfe_mae_ratio_h24']:.3f}`) |"
        )

    lines.extend([
        "",
        "## 二、单状态机跨周期独立波段去重效果与 24 棒扣摩擦信息测试（`Lift`）",
        "",
        "| 状态机（中文名） | 原始触发数 → 去重波段数 (压缩率) | 24棒 1跳 / 2跳均值 (ATR) | 相对随机 `Lift` 1跳 (p值) | 24棒 MFE/MAE | 去前5%大单均值 | 正品种数 (去前2品总ATR) | 30m / 60m / 120m 1跳均值 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for fid in POS_IDS:
        st = res["per_fsm_wave_audit"][fid]
        h24 = st["h24"]
        btf = h24["by_tf"]
        tf_str = " / ".join(f"`{btf[t]['mean_1t_atr']:+.3f}`" for t in meta["timeframes"])
        lines.append(
            f"| **{fid}**（{CN_NAME[fid]}） | {st['raw_triggers']:,} → **{st['dedup_waves']:,}** (`-{st['compression_rate']*100:.1f}%`) | "
            f"`{h24['mean_1t_atr']:+.4f}` / `{h24['mean_2t_atr']:+.4f}` | "
            f"**`{h24['lift_1t_atr']:+.4f}`** (`p={h24['p_lift_1t_one_sided']:.4f}`) | "
            f"`{h24['mfe_mae_ratio']:.3f}` | `{h24['ex_top5pct_mean_1t_atr']:+.4f}` | "
            f"`{h24['n_positive_symbols_1t']}/15` (`{h24['ex_top2_symbols_total_1t_atr']:+.1f}`) | {tf_str} |"
        )

    lines.extend([
        "",
        "### 2.1 12 棒短窗扣摩擦信息测试对照（确认短窗 vs 中窗一致性）",
        "",
        "| 状态机 | 去重波段数 | 12棒 1跳 / 2跳均值 | 12棒 `Lift` 1跳 (p值) | 12棒 MFE/MAE | 12棒去前2品总ATR |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    for fid in POS_IDS:
        h12 = res["per_fsm_wave_audit"][fid]["h12"]
        lines.append(
            f"| **{fid}**（{CN_NAME[fid]}） | {h12['n_waves']:,} | `{h12['mean_1t_atr']:+.4f}` / `{h12['mean_2t_atr']:+.4f}` | "
            f"`{h12['lift_1t_atr']:+.4f}` (`p={h12['p_lift_1t_one_sided']:.4f}`) | "
            f"`{h12['mfe_mae_ratio']:.3f}` | `{h12['ex_top2_symbols_total_1t_atr']:+.1f}` |"
        )

    lines.extend([
        "",
        "## 三、跨周期同源物理波段重叠矩阵（Jaccard 相似度 %）与逐棒正反打架体检",
        "",
        "| 状态机 | " + " | ".join(POS_IDS) + " |",
        "| :--- | " + " | ".join([":---:"] * len(POS_IDS)) + " |",
    ])
    jmat = res["pairwise_wave_overlap"]["jaccard_matrix"]
    for r_id in POS_IDS:
        vals = " | ".join(f"`{jmat[r_id][c_id]*100:.1f}%`" for c_id in POS_IDS)
        lines.append(f"| **{r_id}** | {vals} |")

    lines.extend([
        "",
        "### 3.1 逐棒状态覆盖率、自身多空自相矛盾率与正面撞护栏率",
        "",
        "| 状态机 | 逐棒单向激活率 | 自身多空同时激活率 | 撞退窗原生否决 | 撞拧绳箱体 | 撞高潮警戒 | 撞海龟汤真禁入 | 撞外层解耦护栏 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    bcov = res["bar_level_diagnostics"]["per_fsm"]
    for fid in POS_IDS:
        d = bcov[fid]
        lines.append(
            f"| **{fid}**（{CN_NAME[fid]}） | `{d['active_rate_per_side']*100:.2f}%` | `{d['self_both_sides_rate']*100:.3f}%` | "
            f"`{d['hit_FSM_05_VETO']*100:.1f}%` | `{d['hit_FSM_09_COIL']*100:.1f}%` | "
            f"`{d['hit_FSM_10_CLIMAX']*100:.1f}%` | `{d['hit_FSM_11_BAN']*100:.1f}%` | `{d['hit_GUARD_G_VETO']*100:.1f}%` |"
        )

    lines.extend([
        "",
        "### 3.2 跨状态机同棒反向打架前十对（A 报多且 B 报空占全棒比例）",
        "",
        "| 排名 | 状态机对（A vs B） | 反向打架棒数 | 占全棒比例 | 占 A 激活棒比例 |",
        "| :---: | :--- | :---: | :---: | :---: |",
    ])
    for idx_c, pair in enumerate(res["bar_level_diagnostics"]["top_opposite_conflicts"][:10], 1):
        lines.append(
            f"| {idx_c} | **{pair['fsm_a']}**（{CN_NAME[pair['fsm_a']]}） vs **{pair['fsm_b']}**（{CN_NAME[pair['fsm_b']]}） | "
            f"{pair['conflict_bars']:,} | `{pair['rate_all_bars']*100:.2f}%` | `{pair['rate_of_a']*100:.1f}%` |"
        )

    lines.extend([
        "",
        "## 四、四大护栏与外层解耦护栏单变量验真（在 7 大结构状态机独立波段池上：真排雷 vs 误杀好单）",
        "",
        "> 顺带实锤两处历史代码反例：`fsm_distiller.py#L251-252` 原写法向 `turtle_soup_state/v4` 传入了不存在的模式名 `\"spoon\"`（被静默吞为全放行，导致 `FSM_11` 哑火），且其过滤条件未豁免 `L1_HealthyPB_Allow / L2_SteadyOrbit_Allow`；本表已修复为官方主推 `F1_SingleSpoon_Corridor` 模式与严格 `_Ban` 判定。",
        "",
        "| 护栏名称 | 被拦截波段数 (占比) | 被拦单 24棒 1跳 / 2跳均值 | 放行单 24棒 1跳 / 2跳均值 | 放行减去被拦增量 (1跳 ATR) | 裁决（排雷 / 误杀） |",
        "| :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for gid in GUARD_IDS:
        gd = res["guard_ablation_on_struct_pool"][gid]
        delta = gd["pass_h24"]["mean_1t_atr"] - gd["blocked_h24"]["mean_1t_atr"]
        verdict = "有效排雷" if (delta > 0.005 and gd["blocked_h24"]["mean_1t_atr"] < 0) else ("温和降噪" if delta > 0 else "疑似误杀")
        lines.append(
            f"| **{gid}**（{CN_NAME[gid]}） | {gd['n_blocked']:,} (`{gd['block_rate']*100:.1f}%`) | "
            f"`{gd['blocked_h24']['mean_1t_atr']:+.4f}` / `{gd['blocked_h24']['mean_2t_atr']:+.4f}` | "
            f"`{gd['pass_h24']['mean_1t_atr']:+.4f}` / `{gd['pass_h24']['mean_2t_atr']:+.4f}` | "
            f"**`{delta:+.4f}`** | {verdict} |"
        )

    lines.extend([
        "",
        "## 五、逐一剔除（Drop-One）组合正交贡献体检（7 大结构正向状态机去重并集，24 棒口径）",
        "",
    ])
    for mode_key, mode_title in (
        ("raw_struct_pool", "5.1 裸 7 大结构并集（不挂护栏）"),
        ("guarded_struct_pool", "5.2 挂载外层解耦护栏（Guard G）后的 7 大结构并集"),
    ):
        dp = res["drop_one_audit"][mode_key]
        full = dp["full_union_h24"]
        lines.extend([
            f"### {mode_title}",
            f"- 全并集独立物理波段数：**`{full['n_waves']:,}`**｜24棒 1跳均值 **`{full['mean_1t_atr']:+.4f}`**｜2跳均值 `{full['mean_2t_atr']:+.4f}`｜相对随机 `Lift` **`{full['lift_1t_atr']:+.4f}`**（`p={full['p_lift_1t_one_sided']:.4f}`）｜总净 ATR `{full['total_1t_atr']:+.1f}`。",
            "",
            "| 被剔除状态机 | 独有不可替代波段数 (占并集%) | 独有波段 24棒 1跳 / 2跳均值 | 独有波段 `Lift` 1跳 | 剔除后组合均值变化 `Δ1t` | 角色结论 |",
            "| :--- | :---: | :---: | :---: | :---: | :--- |",
        ])
        for fid in STRUCT_IDS:
            row = dp["drop_one"][fid]
            uq = row["unique_only_h24"]
            d_mean = row["delta_union_mean_1t_atr"]
            role_note = (
                "核心正交增量" if (uq["n_waves"] >= 200 and uq["mean_1t_atr"] > 0 and d_mean < 0)
                else ("低频/弱增量可合并" if uq["mean_1t_atr"] >= 0 else "独有单拖累/待缩并")
            )
            lines.append(
                f"| 剔除 **{fid}**（{CN_NAME[fid]}） | {uq['n_waves']:,} (`{row['unique_share_of_union']*100:.1f}%`) | "
                f"`{uq['mean_1t_atr']:+.4f}` / `{uq['mean_2t_atr']:+.4f}` | `{uq['lift_1t_atr']:+.4f}` | "
                f"`{d_mean:+.4f}` | {role_note} |"
            )
        lines.append("")

    # Yearly breakdown for full guarded pool and Preset A
    lines.extend([
        "## 六、分年份稳定性拆分（2016–2024，24 棒 1 跳净收益 ATR 单位）",
        "",
        "| 年份 | 护栏后7结构并集波段数 (1跳均值) | `PRESET_A` 零号蓄势波段数 (1跳均值) | `FSM_01` 青春活力 (1跳) | `FSM_03` 双轨轨道 (1跳) | `FSM_06` 呼吸囊 (1跳) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    g_yr = res["drop_one_audit"]["guarded_struct_pool"]["full_union_h24"]["by_year"]
    pa_yr = res["per_fsm_wave_audit"]["PRESET_A"]["h24"]["by_year"]
    f1_yr = res["per_fsm_wave_audit"]["FSM_01"]["h24"]["by_year"]
    f3_yr = res["per_fsm_wave_audit"]["FSM_03"]["h24"]["by_year"]
    f6_yr = res["per_fsm_wave_audit"]["FSM_06"]["h24"]["by_year"]
    for yy in [str(y) for y in range(2016, 2025)]:
        def _fmt(d: Mapping[str, Any]) -> str:
            x = d.get(yy)
            return f"{x['n_waves']:,} (`{x['mean_1t_atr']:+.3f}`)" if x else "0 (`—`)"
        lines.append(f"| {yy} | {_fmt(g_yr)} | {_fmt(pa_yr)} | {_fmt(f1_yr)} | {_fmt(f3_yr)} | {_fmt(f6_yr)} |")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    t0 = time.perf_counter()
    self_checks = run_preflight_self_checks()

    if HISTORY_END_DATE > "2024-12-31":
        raise LeakageGuardError(f"HISTORY_END_DATE={HISTORY_END_DATE} violates <= 2024-12-31 vault lock!")
    cutoff_ts = _parse_date_wall_end_excl(HISTORY_END_DATE)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError("cutoff_ts exceeds DESIGN_2025_START_TS!")

    specs = load_cost_specs()
    data_cutoff = f"{HISTORY_END_DATE} 23:59:59"

    # Accumulators
    audit_counts: dict[str, Any] = {
        "segments_total": 0,
        "segments_synthesized": 0,
        "total_eval_bars": 0,
        "blocked_limit_lock": 0,
        "max_close_ts": 0,
    }
    base_acc: dict[str, dict[str, float]] = {
        tf: {
            "n_h12": 0.0, "sum_r1_12": 0.0, "sum_r2_12": 0.0, "sum_mfe_12": 0.0, "sum_mae_12": 0.0,
            "n_h24": 0.0, "sum_r1_24": 0.0, "sum_r2_24": 0.0, "sum_mfe_24": 0.0, "sum_mae_24": 0.0,
        }
        for tf in TIMEFRAMES
    }

    bar_active_cnt = np.zeros(len(POS_IDS), dtype=np.int64)
    bar_self_both_cnt = np.zeros(len(POS_IDS), dtype=np.int64)
    bar_opp_conflict = np.zeros((len(POS_IDS), len(POS_IDS)), dtype=np.int64)
    bar_hit_guard = np.zeros((len(POS_IDS), len(GUARD_IDS)), dtype=np.int64)
    all_events_by_fsm: dict[str, list[WaveEdgeEvent]] = {fid: [] for fid in POS_IDS}
    all_close_ts_check: list[int] = []

    for sym in CONSTITUTIONAL_ALL_15:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        try:
            segs = load_cont_quote_segments(ARCHIVE_ROOT, sym, start_date=HISTORY_START_DATE, end_date=HISTORY_END_DATE)
        except FileNotFoundError:
            continue
        c_sym_root = ARCHIVE_ROOT / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
        if not c_sym_root.is_dir():
            continue

        idx_by_tf: dict[str, OHLCVSeries] = {}
        for tf in TIMEFRAMES:
            try:
                idx_by_tf[tf] = load_tq_archive_series(
                    ARCHIVE_ROOT, sym, tf, source="auto", allow_2026=False, data_cutoff=data_cutoff,
                    cost_specs=specs, train_start_year=2015, eval_end_year=2024, allow_pre2025_train=True, warmup_bars=700,
                )
            except (FileNotFoundError, DataBoundaryViolation):
                continue

        for contract_code, d0, d1 in segs:
            audit_counts["segments_total"] += 1
            cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
            if cdir is None:
                continue
            seg_start_ts = _parse_date_wall_start(d0)
            seg_end_ts = min(_parse_date_wall_end_excl(d1), cutoff_ts)
            if seg_end_ts <= seg_start_ts:
                continue

            df_1m: pd.DataFrame | None = None
            f_1m = cdir / "1m.parquet"
            if f_1m.is_file():
                try:
                    tmp1 = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                    if not tmp1.empty:
                        df_1m = tmp1
                except Exception:
                    df_1m = None

            seg_had_synth = False
            for tf in TIMEFRAMES:
                tf_min = _tf_to_minutes(tf)
                o_ts = c_ts = o = h = l = c = None
                used_sb = ""
                if tf in SESSION_BAR_TFS and df_1m is not None:
                    agg = aggregate_1m_df_to_session_bars(df_1m, tf_min)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        o = agg["open"].to_numpy(dtype=np.float64)
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
                        used_sb = "1m"
                if o_ts is None:
                    try:
                        o_ts, c_ts, o, h, l, c, used_sb = _load_contract_bar_arrays(cdir, tf, sym)
                    except (FileNotFoundError, ValueError):
                        continue
                if used_sb:
                    seg_had_synth = True

                ser_c = build_ohlc_series_from_arrays(
                    symbol=contract_code, timeframe=tf, open_ts=o_ts, open_p=o, high_p=h, low_p=l, close_p=c,
                    cost_spec=spec, close_ts=c_ts, is_24x7=False, has_price_limits=True,
                )
                try:
                    ser_c = slice_ohlc_series_to_close_cutoff(ser_c, cutoff_ts)
                except DataBoundaryViolation:
                    continue

                ew_seg = (ser_c.open_ts >= seg_start_ts) & (ser_c.close_ts <= seg_end_ts)
                if not bool(np.any(ew_seg)):
                    continue
                ser_c = OHLCVSeries(
                    symbol=ser_c.symbol, code=sym, timeframe=ser_c.timeframe, tf_seconds=ser_c.tf_seconds,
                    open_ts=ser_c.open_ts, close_ts=ser_c.close_ts, open=ser_c.open, high=ser_c.high,
                    low=ser_c.low, close=ser_c.close, is_limit_lock=ser_c.is_limit_lock,
                    cost_spec=ser_c.cost_spec, limit_lock_dir=ser_c.limit_lock_dir, eval_window_mask=ew_seg,
                )
                ser_c, _ = _prepend_ratio_anchored_index_warmup(ser_c, idx_by_tf.get(tf), target_pre_bars=600)
                if ser_c.n < 80:
                    continue

                ew_mask = ser_c.eval_window_mask.copy()
                ew_mask[:70] = False
                eval_idx = np.flatnonzero(ew_mask)
                if eval_idx.size == 0:
                    continue

                max_cts = int(np.max(ser_c.close_ts[eval_idx]))
                audit_counts["max_close_ts"] = max(audit_counts["max_close_ts"], max_cts)
                all_close_ts_check.append(max_cts)
                audit_counts["total_eval_bars"] += int(eval_idx.size)

                atr14 = _compute_atr14_causal(ser_c.high, ser_c.low, ser_c.close)
                scans = scan_all_11_fsms_vectorized(ser_c.open, ser_c.high, ser_c.low, ser_c.close)
                outcomes = compute_fixed_horizon_outcomes(ser_c, atr14, eval_idx)

                # Update random directional baseline (symmetric long + short)
                b_tf = base_acc[tf]
                for sgn in (1, -1):
                    oc = outcomes[sgn]
                    audit_counts["blocked_limit_lock"] += int(np.sum(~oc["fillable"]))
                    m12 = oc["v12"]
                    m24 = oc["v24"]
                    b_tf["n_h12"] += float(np.sum(m12))
                    b_tf["sum_r1_12"] += float(np.sum(oc["r1_12"][m12]))
                    b_tf["sum_r2_12"] += float(np.sum(oc["r2_12"][m12]))
                    b_tf["sum_mfe_12"] += float(np.sum(oc["mfe12"][m12]))
                    b_tf["sum_mae_12"] += float(np.sum(oc["mae12"][m12]))
                    b_tf["n_h24"] += float(np.sum(m24))
                    b_tf["sum_r1_24"] += float(np.sum(oc["r1_24"][m24]))
                    b_tf["sum_r2_24"] += float(np.sum(oc["r2_24"][m24]))
                    b_tf["sum_mfe_24"] += float(np.sum(oc["mfe24"][m24]))
                    b_tf["sum_mae_24"] += float(np.sum(oc["mae24"][m24]))

                # Bar-level coverage, self-contradiction, cross-FSM opposite-side conflict, and guard collisions
                pos_bull = np.vstack([scans[1][fid][eval_idx] for fid in POS_IDS])   # (P, M)
                pos_bear = np.vstack([scans[-1][fid][eval_idx] for fid in POS_IDS])  # (P, M)
                grd_bull = np.vstack([scans[1][gid][eval_idx] for gid in GUARD_IDS])   # (G, M)
                grd_bear = np.vstack([scans[-1][gid][eval_idx] for gid in GUARD_IDS])  # (G, M)

                bar_active_cnt += np.sum(pos_bull, axis=1) + np.sum(pos_bear, axis=1)
                bar_self_both_cnt += np.sum(pos_bull & pos_bear, axis=1)
                # (P, M) @ (M, P) -> count bars where A is bull and B is bear, plus A is bear and B is bull
                pb_i = pos_bull.astype(np.int32)
                pr_i = pos_bear.astype(np.int32)
                bar_opp_conflict += (pb_i @ pr_i.T) + (pr_i @ pb_i.T)
                bar_hit_guard += (pb_i @ grd_bull.astype(np.int32).T) + (pr_i @ grd_bear.astype(np.int32).T)

                # Extract strictly causal rising-edge trigger events per FSM (`active[j] and not active[j-1]`)
                eval_pos_map = {int(bar_j): pos_i for pos_i, bar_j in enumerate(eval_idx.tolist())}
                tick = float(spec.tick)
                for sgn in (1, -1):
                    oc = outcomes[sgn]
                    g_arrays = [scans[sgn][gid] for gid in GUARD_IDS]
                    for fid in POS_IDS:
                        arr = scans[sgn][fid]
                        prev_arr = np.empty_like(arr)
                        prev_arr[0] = False
                        prev_arr[1:] = arr[:-1]
                        edge_bars = np.flatnonzero(arr & (~prev_arr) & ew_mask)
                        if edge_bars.size == 0:
                            continue
                        fms_val = FMS_MAP[fid]
                        for j_bar in edge_bars.tolist():
                            pos_i = eval_pos_map[int(j_bar)]
                            if not bool(oc["fillable"][pos_i]):
                                continue
                            if not (bool(oc["v12"][pos_i]) or bool(oc["v24"][pos_i])):
                                continue
                            c_ts_bar = int(ser_c.close_ts[j_bar])
                            e_ts_bar = int(ser_c.open_ts[j_bar + 1])
                            day_id = (c_ts_bar + DOMESTIC_TRADING_DAY_SHIFT_SEC) // 86400
                            yr_val = (dt.date(1970, 1, 1) + dt.timedelta(days=int(day_id))).year
                            g_mask = 0
                            for g_bit, g_arr in enumerate(g_arrays):
                                if bool(g_arr[j_bar]):
                                    g_mask |= 1 << g_bit
                            atr_ticks = float(atr14[j_bar] / max(tick, 1e-12))
                            all_events_by_fsm[fid].append(
                                WaveEdgeEvent(
                                    fsm_id=fid,
                                    symbol=sym,
                                    contract_code=contract_code,
                                    timeframe=tf,
                                    ma_fms=fms_val,
                                    decision_close_ts=c_ts_bar,
                                    entry_ts=e_ts_bar,
                                    direction=sgn,
                                    year=int(yr_val),
                                    trading_day_id=int(day_id),
                                    initial_stop_ticks=atr_ticks,
                                    initial_risk_sigma=float(atr14[j_bar] / max(float(ser_c.close[j_bar]), 1e-12)),
                                    entry_edge_score=0.0,
                                    net_1t_h12=float(oc["r1_12"][pos_i]),
                                    net_2t_h12=float(oc["r2_12"][pos_i]),
                                    mfe_h12=float(oc["mfe12"][pos_i]),
                                    mae_h12=float(oc["mae12"][pos_i]),
                                    net_1t_h24=float(oc["r1_24"][pos_i]),
                                    net_2t_h24=float(oc["r2_24"][pos_i]),
                                    mfe_h24=float(oc["mfe24"][pos_i]),
                                    mae_h24=float(oc["mae24"][pos_i]),
                                    valid_h12=bool(oc["v12"][pos_i]),
                                    valid_h24=bool(oc["v24"][pos_i]),
                                    guard_mask=g_mask,
                                )
                            )
                del ser_c, scans, outcomes
            if seg_had_synth:
                audit_counts["segments_synthesized"] += 1
            del df_1m
        del idx_by_tf
        gc.collect()

    assert_no_post_2024_timestamps(np.asarray(all_close_ts_check, dtype=np.int64), context="run283_11fsm_audit")

    # 1) Finalize random directional baseline
    random_baseline: dict[str, dict[str, Any]] = {}
    for tf in TIMEFRAMES:
        b = base_acc[tf]
        n12 = max(1.0, b["n_h12"])
        n24 = max(1.0, b["n_h24"])
        mfe24 = b["sum_mfe_24"] / n24
        mae24 = b["sum_mae_24"] / n24
        random_baseline[tf] = {
            "n_valid_h12": int(b["n_h12"]),
            "n_valid_h24": int(b["n_h24"]),
            "mean_1t_h12": round(b["sum_r1_12"] / n12, 5),
            "mean_2t_h12": round(b["sum_r2_12"] / n12, 5),
            "mean_1t_h24": round(b["sum_r1_24"] / n24, 5),
            "mean_2t_h24": round(b["sum_r2_24"] / n24, 5),
            "mean_mfe_h24": round(mfe24, 4),
            "mean_mae_h24": round(mae24, 4),
            "mfe_mae_ratio_h24": round(mfe24 / max(mae24, 1e-9), 4),
        }

    # 2) Per-FSM cross-TF wave deduplication & fixed-N Lift audit
    per_fsm_audit: dict[str, Any] = {}
    dedup_events_by_fsm: dict[str, list[WaveEdgeEvent]] = {}
    for idx_f, fid in enumerate(POS_IDS):
        raw_ev = all_events_by_fsm[fid]
        asgs = assign_causal_wave_clusters(raw_ev, scale_ratio_range=(0.5, 2.0), time_window_mult=2.0, min_stop_ticks=10.0)
        prim_ev = [e for e, a in zip(raw_ev, asgs) if a.is_cluster_primary]
        dedup_events_by_fsm[fid] = prim_ev
        n_raw = len(raw_ev)
        n_ded = len(prim_ev)
        per_fsm_audit[fid] = {
            "cn_name": CN_NAME[fid],
            "native_fms": list(FMS_MAP[fid]),
            "raw_triggers": n_raw,
            "dedup_waves": n_ded,
            "compression_rate": round(1.0 - (n_ded / max(1, n_raw)), 4),
            "h12": summarize_wave_events(prim_ev, random_baseline, horizon=12, bootstrap_seed=283 + idx_f * 10),
            "h24": summarize_wave_events(prim_ev, random_baseline, horizon=24, bootstrap_seed=483 + idx_f * 10),
        }

    # 3) All-FSM cross-TF pooled wave clustering for pairwise Jaccard overlap matrix
    pooled_all: list[WaveEdgeEvent] = []
    for fid in POS_IDS:
        pooled_all.extend(dedup_events_by_fsm[fid])
    pooled_all_asg = assign_causal_wave_clusters(
        pooled_all, scale_ratio_range=(0.5, 2.0), time_window_mult=2.0, min_stop_ticks=10.0
    )
    fsm_to_wcid_set: dict[str, set[int]] = {fid: set() for fid in POS_IDS}
    for e, a in zip(pooled_all, pooled_all_asg):
        fsm_to_wcid_set[e.fsm_id].add(a.wave_cluster_id)

    jaccard_mat: dict[str, dict[str, float]] = {fid: {} for fid in POS_IDS}
    cov_mat: dict[str, dict[str, float]] = {fid: {} for fid in POS_IDS}
    for fa in POS_IDS:
        sa = fsm_to_wcid_set[fa]
        for fb in POS_IDS:
            sb = fsm_to_wcid_set[fb]
            inter = len(sa & sb)
            uni = len(sa | sb)
            jaccard_mat[fa][fb] = round(inter / max(1, uni), 4)
            cov_mat[fa][fb] = round(inter / max(1, len(sa)), 4)

    # 4) Bar-level diagnostics (coverage, self-contradiction, guard hit, opposite-side conflict)
    tot_bars = max(1, int(audit_counts["total_eval_bars"]))
    bar_per_fsm: dict[str, Any] = {}
    for i, fid in enumerate(POS_IDS):
        act_tot = max(1, int(bar_active_cnt[i]))
        entry = {
            "active_rate_per_side": round(float(bar_active_cnt[i]) / (2.0 * tot_bars), 5),
            "self_both_sides_rate": round(float(bar_self_both_cnt[i]) / float(tot_bars), 6),
        }
        for g_i, gid in enumerate(GUARD_IDS):
            entry[f"hit_{gid}"] = round(float(bar_hit_guard[i, g_i]) / float(act_tot), 4)
        bar_per_fsm[fid] = entry

    opp_pairs: list[dict[str, Any]] = []
    for i in range(len(POS_IDS)):
        for j in range(i + 1, len(POS_IDS)):
            cb = int(bar_opp_conflict[i, j])
            opp_pairs.append({
                "fsm_a": POS_IDS[i],
                "fsm_b": POS_IDS[j],
                "conflict_bars": cb,
                "rate_all_bars": round(cb / float(tot_bars), 5),
                "rate_of_a": round(cb / max(1.0, float(bar_active_cnt[i])), 4),
            })
    opp_pairs.sort(key=lambda x: -x["conflict_bars"])

    # 5) Pooled 7-structural-FSM independent physical wave pool -> Guard Ablation & Drop-One Audit
    struct_pool_raw: list[WaveEdgeEvent] = []
    for fid in STRUCT_IDS:
        struct_pool_raw.extend(dedup_events_by_fsm[fid])
    struct_asg = assign_causal_wave_clusters(
        struct_pool_raw, scale_ratio_range=(0.5, 2.0), time_window_mult=2.0, min_stop_ticks=10.0
    )
    wcid_to_primary: dict[int, WaveEdgeEvent] = {}
    wcid_to_fsms: dict[int, set[str]] = defaultdict(set)
    for e, a in zip(struct_pool_raw, struct_asg):
        wcid_to_fsms[a.wave_cluster_id].add(e.fsm_id)
        if a.is_cluster_primary:
            wcid_to_primary[a.wave_cluster_id] = e

    # Guard ablation on 7-structural independent waves
    guard_ablation: dict[str, Any] = {}
    all_struct_prim = list(wcid_to_primary.values())
    for g_bit, gid in enumerate(GUARD_IDS):
        bit_val = 1 << g_bit
        blk = [e for e in all_struct_prim if (e.guard_mask & bit_val) != 0]
        pas = [e for e in all_struct_prim if (e.guard_mask & bit_val) == 0]
        guard_ablation[gid] = {
            "cn_name": CN_NAME[gid],
            "n_blocked": len(blk),
            "n_passed": len(pas),
            "block_rate": round(len(blk) / max(1, len(all_struct_prim)), 4),
            "blocked_h24": summarize_wave_events(blk, random_baseline, horizon=24, bootstrap_seed=701 + g_bit),
            "pass_h24": summarize_wave_events(pas, random_baseline, horizon=24, bootstrap_seed=751 + g_bit),
        }

    # Drop-One on raw 7-struct pool vs Guard-G filtered 7-struct pool
    guard_g_bit = 1 << GUARD_IDS.index("GUARD_G_VETO")
    drop_one_results: dict[str, Any] = {}
    for mode_key, require_guard_g in (("raw_struct_pool", False), ("guarded_struct_pool", True)):
        valid_wcids = [
            wid for wid, ev in wcid_to_primary.items()
            if (not require_guard_g) or ((ev.guard_mask & guard_g_bit) == 0)
        ]
        full_events = [wcid_to_primary[wid] for wid in valid_wcids]
        full_sum = summarize_wave_events(full_events, random_baseline, horizon=24, bootstrap_seed=900)
        drop_map: dict[str, Any] = {}
        for idx_f, fid in enumerate(STRUCT_IDS):
            uniq_ev = [wcid_to_primary[wid] for wid in valid_wcids if wcid_to_fsms[wid] == {fid}]
            rem_ev = [wcid_to_primary[wid] for wid in valid_wcids if wcid_to_fsms[wid] != {fid}]
            uq_sum = summarize_wave_events(uniq_ev, random_baseline, horizon=24, bootstrap_seed=910 + idx_f)
            rm_sum = summarize_wave_events(rem_ev, random_baseline, horizon=24, bootstrap_seed=950 + idx_f)
            drop_map[fid] = {
                "cn_name": CN_NAME[fid],
                "unique_share_of_union": round(len(uniq_ev) / max(1, len(full_events)), 4),
                "unique_only_h24": uq_sum,
                "without_fsm_h24": rm_sum,
                "delta_union_mean_1t_atr": round(rm_sum["mean_1t_atr"] - full_sum["mean_1t_atr"], 4),
                "delta_union_total_1t_atr": round(rm_sum["total_1t_atr"] - full_sum["total_1t_atr"], 2),
            }
        drop_one_results[mode_key] = {
            "full_union_h24": full_sum,
            "drop_one": drop_map,
        }

    rss_raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_rss_mb = (rss_raw / (1024.0 * 1024.0)) if sys.platform == "darwin" else (rss_raw / 1024.0)
    audit_counts["peak_rss_mb"] = round(float(peak_rss_mb), 2)
    audit_counts["elapsed_sec"] = round(float(time.perf_counter() - t0), 2)

    results = {
        "schema": "run283_11fsm_cross_tf_wave_dedup_audit_v1",
        "meta": {
            "run_id": "283",
            "date": "2026-12-08",
            "universe": list(CONSTITUTIONAL_ALL_15),
            "timeframes": list(TIMEFRAMES),
            "horizons": list(HORIZONS),
            "start_date": HISTORY_START_DATE,
            "end_date": HISTORY_END_DATE,
            "cartridges_consumed": {"domestic_oot_2025": 0, "domestic_vault_2026": 0, "mt4_oot_2025": 0, "mt4_vault_2026": 0},
            "new_free_params": 0,
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
        "self_checks": self_checks,
        "audit": audit_counts,
        "random_baseline_by_tf": random_baseline,
        "per_fsm_wave_audit": per_fsm_audit,
        "pairwise_wave_overlap": {
            "jaccard_matrix": jaccard_mat,
            "coverage_matrix": cov_mat,
        },
        "bar_level_diagnostics": {
            "per_fsm": bar_per_fsm,
            "top_opposite_conflicts": opp_pairs[:15],
        },
        "guard_ablation_on_struct_pool": guard_ablation,
        "drop_one_audit": drop_one_results,
    }

    json_path = OUT_DIR / "run283_results.json"
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    render_report_from_json(results, OUT_DIR / "report.md")
    print(
        f"[Run 283 OK] bars={audit_counts['total_eval_bars']:,} segs={audit_counts['segments_synthesized']}/{audit_counts['segments_total']} "
        f"elapsed={audit_counts['elapsed_sec']}s peak_rss={audit_counts['peak_rss_mb']}MB -> {json_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
