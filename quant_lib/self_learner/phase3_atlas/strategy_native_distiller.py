"""Channel A Native-Ledger Double-Knife Strategy Distiller (`strategy_native_distiller.py`, SOP v3.1).

Implements Section 0.2 & Section 3.2 of `docs/AGENT_SAMPLE_EVOLUTION_SOP.md` (`SL-SOP-EVOLUTION-V3.1-20261209`):
- Resolves and executes designated active (`live_monitor/incubator/strategies/`), frozen archived
  (`live_monitor/state/_frozen_snapshots/2026-12-09_pre_protianqin_cutover/` &
  `live_monitor/incubator/strategies/_archive/2026-12-09_pre_protianqin_cutover/`),
  canonical 11 FSM (`fsm_distiller.CANONICAL_11_FSM_CATALOG`), Preset A/B/C white-box seats,
  or direct Python callback `signal_fn(cache: SeriesFeatureCache) -> Sequence[tuple[int, int]]`.
- Hard Constitutional Locks:
  1. Strict `<= 2024-12-31` boundary (`LeakageGuardError` on any `>= 2025-01-01` bar or signal; 0 cartridge consumption).
  2. Domestic PnL strictly locked to `CONSTITUTIONAL_ALL_15` real main contracts (physically excludes `SHFE.au / SHFE.ag`).
  3. Stage 1 (`generate_native_stage1_alignment_queue`): chronological sampling without golden anchors,
     causal true-twin scoring with golden anchors. Both write zero-PnL queues to `research_queues/`.
  4. Stage 2 (`run_native_double_knife_distillation`): mandatory `verify_stage2_approval_receipt` hard gate,
     executes the `L0 -> L4` Four-Level Double-Knife Waterfall:
     - `L0`: Original strategy baseline (`0-cost / 1t / 2t`, `max_dd_2t_r`, `winsorized_95_2t_r`).
     - `L1` (Knife 0): `stop_ticks` friction passport tiering (`Tier-A >= 16`, `Tier-B 10~16`, `Tier-C < 10`).
     - `L2` (Knife 1): Purged Time-Series CV shallow (`max_depth <= 2`) white-box entry waste cutter on
       18D wide context + 32D process trajectory derivatives + `cusum_breakout_surge`, hard-locking
       ZPJ `would_take` ("会做") retention `>= 80%` (numerator/denominator reported) + Top-5% fat-tail
       contribution retention guard + mandatory `wrc_ledger_gate` (Studentized WRC / Hansen SPA +
       `runs/evolution_ledger.jsonl`).
     - `L3` (Knife 2): `5m / 1m` sub-bar `-1R` intra-bar anti-cheat locked `k* in (1,2,3,4,5,6,8)`
       active `Scratch` + `50%` split (`apex_split`) + `>= 1.50R` CUSUM high-profit decay harvest lock.
     - `L4`: Zero-reparam blind verification of frozen `2023-2024` rules on `2016-2022` independent history
       and `2016-2024` full 9 years (with year-by-year breakdown).
"""
from __future__ import annotations

import ast
import datetime as dt
import importlib.util
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ..data_guard import DESIGN_2025_START_TS, MT4_2025_START_BEIJING_SERVER_TS, MT4_2025_START_UTC
from ..exit_learner import compute_winsorized_top_pct_net_r
from ..phase3_relay.cusum_changepoint import (
    CUSUM_PROBE_CN_NAME,
    CUSUM_PROBE_NAME,
    CusumExitConfig,
    check_cusum_high_profit_decay_exit,
    compute_cusum_breakout_surge,
    compute_post_entry_decay_cusum_series,
)
from ..phase3_relay.regime_exit_router import (
    ExitPolicySpec,
    RegimeSpec,
    RelayPolicySpec,
    simulate_regime_exit_trade,
)
from ..phase3_relay.scratch_timing_learner import SCRATCH_K_GRID
from ..phase3_relay.wrc_ledger_gate import (
    DEFAULT_EVOLUTION_LEDGER,
    evaluate_multiple_testing_gate,
    record_rule_or_probe_trial_to_ledger,
)
from . import LeakageGuardError
from .atlas_history_audit import CONSTITUTIONAL_ALL_15
from .sample_atlas import assert_no_post_2024_timestamps
from .seed_fast_query import (
    DEFAULT_RESEARCH_QUEUES_DIR,
    FRICTION_TIER_A_MAX_COST_1T_R,
    FRICTION_TIER_B_MAX_COST_1T_R,
    Stage2ApprovalRequiredError,
    _cache_to_ohlcv_series,
    _compute_fat_tail_retention,
    _compute_max_drawdown_r,
    _normalize_domestic_sym,
    _simulate_single_event_all_exits,
    _summarize_r_array,
    assert_stage1_zero_pnl_and_veto,
    build_stage1_alignment_queue_doc,
    classify_friction_tier,
    classify_stop_ticks_tier,
    is_constitutional_domestic_symbol,
    render_stage1_alignment_report_md,
    verify_stage2_approval_receipt,
    write_stage1_alignment_queue,
)
from .wide_context_features import (
    CORE_18_CN_LABELS,
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_wide_context_18d,
)

ACTIVE_STRATEGIES_DIR: Path = _REPO_ROOT / "live_monitor" / "incubator" / "strategies"
ARCHIVED_STRATEGIES_DIR: Path = ACTIVE_STRATEGIES_DIR / "_archive" / "2026-12-09_pre_protianqin_cutover"
FROZEN_SNAPSHOT_DIR: Path = (
    _REPO_ROOT / "live_monitor" / "state" / "_frozen_snapshots" / "2026-12-09_pre_protianqin_cutover"
)

PRESET_STRATEGY_ALIASES: dict[str, str] = {
    "preset_a": "wb_swing_box_breakout_60_120",
    "preset a": "wb_swing_box_breakout_60_120",
    "preset_b": "wb_swing_youth_vigor_60_120",
    "preset b": "wb_swing_youth_vigor_60_120",
    "preset_c": "wb_swing_river_squat_60_120",
    "preset c": "wb_swing_river_squat_60_120",
    "preset_short": "wb_short_microvalley_5_10",
}

NATIVE_DISTILL_FEATURE_NAMES: tuple[str, ...] = tuple(CORE_18_FEATURE_NAMES) + (
    "traj_cohesion_duration",
    "traj_slope_smoothness",
    "traj_slow_adherence",
    CUSUM_PROBE_NAME,
)
NATIVE_DISTILL_FEATURE_CN: dict[str, str] = {
    **CORE_18_CN_LABELS,
    "traj_cohesion_duration": "32维轨迹粘合持续度",
    "traj_slope_smoothness": "32维中线坡度平滑度",
    "traj_slow_adherence": "32维慢线贴合度",
    CUSUM_PROBE_NAME: CUSUM_PROBE_CN_NAME,
}

MIN_WOULD_TAKE_RETENTION_FLOOR: float = 0.80
MIN_FAT_TAIL_RETENTION_FLOOR: float = 0.85
MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS: int = 30
MIN_STAGE1_LABEL_BRIDGE_MATCH_RATE: float = 0.50


class Stage2LabelBridgeError(ValueError):
    """Raised when Stage 1 `would_take` labels fail to bridge onto Stage 2 real-contract trades (P-03 guard)."""

    exit_code: int = 5

    def __init__(
        self,
        message: str,
        *,
        provided_would_take: int = 0,
        matched_would_take: int = 0,
        match_rate: float = 0.0,
    ) -> None:
        super().__init__(message)
        self.provided_would_take = int(provided_would_take)
        self.matched_would_take = int(matched_would_take)
        self.match_rate = float(match_rate)

# ===========================================================================
# 1. Lazy 11-FSM Feature Registry (`SL-CO-DISTILL-FSM-20261209` Section 2.4)
#    - All 11 canonical pure-OHLC causal FSMs registered lazily;
#    - Default `core4_plus_native` mounts ONLY the 4 orthogonal Core-4 blocks
#      (`box_ma_comp`, `seq_arc_cascade_v2`, `trend_youth_vigor`, `window_queue_pinch_v2`)
#      plus any FSM explicitly imported in the target strategy source (`<= 6` total);
#    - Same-lineage `v1` and `v2` (e.g. `sac1/sac2`, `wqp1/wqp2`) NEVER coexist.
# ===========================================================================


@dataclass(frozen=True)
class FsmFeatureEntry:
    canonical_id: str
    fsm_code: str
    lineage_key: str
    cn_name: str
    role: str  # "positive" | "veto"
    source_tokens: tuple[str, ...]
    aliases: tuple[str, ...]
    extract_fn: Callable[[SeriesFeatureCache, Sequence[tuple[int, int]], tuple[int, int, int]], np.ndarray]


def _extract_ohlc_from_cache(cache: SeriesFeatureCache) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    c0 = float(cache.c0)
    return (
        (c0 + cache.o_rel).astype(np.float64),
        (c0 + cache.h_rel).astype(np.float64),
        (c0 + cache.l_rel).astype(np.float64),
        (c0 + cache.c_rel).astype(np.float64),
    )


def _eval_fsm_box_ma_comp(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    _ = fms
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
        precompute_box_ma_comp_context,
        scan_box_ma_comp,
    )

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    sc = scan_box_ma_comp(precompute_box_ma_comp_context(o, h, l, c))
    coil = np.asarray(sc["is_active_coil"], dtype=bool)
    bo_u = np.asarray(sc["is_box_breakout_bull"], dtype=bool)
    bo_d = np.asarray(sc["is_box_breakout_bear"], dtype=bool)
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 0 <= idx < cache.n:
            bo = bool(bo_u[idx]) if int(sgn) > 0 else bool(bo_d[idx])
            out[k] = 1.0 if bo else (-1.0 if bool(coil[idx]) else 0.0)
    return out


def _eval_fsm_seq_arc_v2(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    _ = fms
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (
        precompute_seq_arc_cascade_v2_context,
        scan_seq_arc_cascade_v2_for_side,
    )

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c)
    by_s = {s: scan_seq_arc_cascade_v2_for_side(ctx, s) for s in (1, -1)}
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 0 <= idx < cache.n:
            d = by_s[1 if int(sgn) > 0 else -1]
            act = bool(d["is_wave12_cascade"][idx]) or bool(d["is_mature_post_arc"][idx])
            out[k] = 1.0 if act else (-1.0 if bool(d["is_dome35_branch"][idx]) else 0.0)
    return out


def _eval_fsm_trend_youth(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (
        precompute_trend_youth_vigor_context,
        scan_trend_youth_vigor_for_side,
    )

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    # P-12 FIX: (5,10,20), (10,20,35), AND (20,35,50) map to POOL_20_35_50; (35,50,60) maps to POOL_35_50_60
    sc_name = "POOL_20_35_50" if int(fms[0]) <= 20 else "POOL_35_50_60"
    ctx = precompute_trend_youth_vigor_context(o, h, l, c, scales=(sc_name,))
    by_s = {s: scan_trend_youth_vigor_for_side(ctx, s, scale=sc_name) for s in (1, -1)}
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 0 <= idx < cache.n:
            d = by_s[1 if int(sgn) > 0 else -1]
            if bool(d["is_youth_vigor"][idx]):
                out[k] = 1.0
            elif bool(d["is_spine_damaged"][idx]) or bool(d["is_mature_hold"][idx]):
                out[k] = -1.0 if bool(d["is_spine_damaged"][idx]) else 0.5
    return out


def _eval_fsm_wqp_v2(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    _ = fms
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (
        precompute_window_queue_pinch_v2_context,
        scan_wqp_veto_v2_for_side,
    )

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    ctx = precompute_window_queue_pinch_v2_context(o, h, l, c)
    by_s = {s: scan_wqp_veto_v2_for_side(ctx, s) for s in (1, -1)}
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 0 <= idx < cache.n:
            d = by_s[1 if int(sgn) > 0 else -1]
            out[k] = -1.0 if bool(d["is_vetoed"][idx]) else (1.0 if bool(d["virgin_fan"][idx]) else 0.0)
    return out


def _eval_fsm_orbit2035(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    _ = fms
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
        precompute_ma2035_orbit_v2_context,
        scan_ma2035_orbit_v2_for_side,
    )

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    ctx = precompute_ma2035_orbit_v2_context(o, h, l, c, pair=(20, 35))
    by_s = {s: scan_ma2035_orbit_v2_for_side(ctx, s) for s in (1, -1)}
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 0 <= idx < cache.n:
            d = by_s[1 if int(sgn) > 0 else -1]
            act = bool(d["is_cruise"][idx]) or bool(d["is_pocket"][idx])
            out[k] = 1.0 if act else (-1.0 if bool(d["is_decay_warn"][idx]) else 0.0)
    return out


def _eval_fsm_macro_bg(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    _ = fms
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.macro_trend_bg_fsm.macro_trend_bg_v1 import (
        precompute_macro_trend_bg_v1_context,
        scan_macro_trend_bg_v1_for_side,
    )

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    ctx = precompute_macro_trend_bg_v1_context(o, h, l, c)
    by_s = {s: scan_macro_trend_bg_v1_for_side(ctx, s) for s in (1, -1)}
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 0 <= idx < cache.n:
            s_i = 1 if int(sgn) > 0 else -1
            d = by_s[s_i]
            opp = by_s[-s_i]
            pos = bool(d["is_any_macro"][idx]) or bool(d["flag_floor_5060"][idx])
            neg = bool(opp["is_any_macro"][idx])
            out[k] = 1.0 if (pos and not neg) else (-1.0 if neg else 0.0)
    return out


def _eval_fsm_puff_shrink(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (
        evaluate_bar_ma_puff_shrink,
        precompute_ma_puff_shrink_context,
    )

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    ctx = precompute_ma_puff_shrink_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60))
    pair = (int(fms[0]), int(fms[1])) if int(fms[0]) < int(fms[1]) else (10, 20)
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 65 <= idx < cache.n:
            ev = evaluate_bar_ma_puff_shrink(ctx, idx, 1 if int(sgn) > 0 else -1, pair=pair)
            st = int(ev.get("state_b_code", 0))
            out[k] = 1.0 if st in (1, 2) else (-1.0 if st >= 3 else 0.0)
    return out


def _eval_fsm_single_s(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.single_ma_s_fsm.v1 import evaluate_bar_s_fsm, precompute_s_fsm_context

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    p_fast = max(3, int(fms[0]))
    ctx = precompute_s_fsm_context(o, h, l, c, periods=(p_fast,))
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 65 <= idx < cache.n:
            ev = evaluate_bar_s_fsm(ctx, p_fast, idx, 1 if int(sgn) > 0 else -1)
            st = int(ev.get("state_code", 0))
            if st in (3, 4):
                # S3_PRE_TURN_ARC2 (unfinished turn) + S4_TURN_CONFIRM (just confirmed)
                out[k] = 1.0
            elif st == 2:
                # S2_DECEL_ARC1 (still counter-pushing / decelerating before turn)
                out[k] = -0.5
            else:
                # S0_NONE(0), S1_PRE_LINE(1), S5_POST_S_LINE(5 post-S straight cruise) -> strictly 0.0
                out[k] = 0.0
    return out


def _eval_fsm_slow_ma_spine(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    """Universal slow-MA spine primitive FSM reusing frozen `ma_primitives` (`line.py` & `arc.py`).

    Operates directly on origin-shifted `(o_rel, h_rel, l_rel, c_rel)` for bit-exact affine mirror
    symmetry (`P' = K - P, sgn' = -sgn`), scale invariance (`P'' = alpha * P`), and strict causality.
    """
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context
    from quant_lib.regimes.ma_primitives.arc import scan_ma_arc
    from quant_lib.regimes.ma_primitives.line import scan_ma_line

    p_slow = max(3, int(fms[2]))
    if cache.n <= p_slow + 3:
        return np.zeros(len(queries), dtype=np.float64)
    ctx = precompute_ma_primitives_context(
        cache.o_rel,
        cache.h_rel,
        cache.l_rel,
        cache.c_rel,
        periods=(p_slow,),
    )
    l_res = scan_ma_line(ctx, p_slow)
    a_res = scan_ma_arc(ctx, p_slow)

    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 0 <= idx < cache.n:
            s_i = 1 if int(sgn) > 0 else -1
            line_same = bool(l_res["line_up"][idx]) if s_i == 1 else bool(l_res["line_dn"][idx])
            line_opp = bool(l_res["line_dn"][idx]) if s_i == 1 else bool(l_res["line_up"][idx])
            arc_same = bool(a_res["arc_up"][idx]) if s_i == 1 else bool(a_res["arc_dn"][idx])
            arc_opp = bool(a_res["arc_dn"][idx]) if s_i == 1 else bool(a_res["arc_up"][idx])
            rev_opp = bool(a_res["rev_arc_dn"][idx]) if s_i == 1 else bool(a_res["rev_arc_up"][idx])
            if line_same or (arc_same and not arc_opp and not rev_opp):
                out[k] = 1.0
            elif line_opp or rev_opp:
                out[k] = -1.0
            else:
                out[k] = 0.0
    return out


def _eval_fsm_good_k(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    _ = fms
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.kline_primitives.primitives import bar_geometry

    o, h, l, c = _extract_ohlc_from_cache(cache)
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 0 <= idx < cache.n:
            kg = bar_geometry(float(o[idx]), float(h[idx]), float(l[idx]), float(c[idx]), 1 if int(sgn) > 0 else -1)
            p_dir = float(kg.get("p_dir", 0.5))
            out[k] = 1.0 if p_dir >= 0.62 else (-1.0 if p_dir <= 0.30 else 0.0)
    return out


def _eval_fsm_climax_v2(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    _ = fms
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.climax_orbit_fsm.v2 import (
        evaluate_bar_climax_orbit_v2,
        precompute_climax_orbit_v2_context,
    )

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    ctx = precompute_climax_orbit_v2_context(o, h, l, c, triad=(10, 20, 35))
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 65 <= idx < cache.n:
            ev = evaluate_bar_climax_orbit_v2(ctx, idx, 1 if int(sgn) > 0 else -1)
            if bool(ev.get("climax_onset") or ev.get("shock_flag")):
                out[k] = -1.0
            elif bool(ev.get("strict_silky_orbit")):
                out[k] = 1.0
    return out


def _eval_fsm_turtle_soup_v4(
    cache: SeriesFeatureCache, queries: Sequence[tuple[int, int]], fms: tuple[int, int, int]
) -> np.ndarray:
    _ = fms
    if not queries:
        return np.zeros(0, dtype=np.float64)
    from quant_lib.regimes.turtle_soup_state.v4 import classify_ts_v4_same_tf, precompute_turtle_soup_v4

    o, h, l, c = _extract_ohlc_from_cache(cache)
    if cache.n < 65:
        return np.zeros(len(queries), dtype=np.float64)
    ctx = precompute_turtle_soup_v4(o, h, l, c)
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 65 <= idx < cache.n:
            lbl = str(classify_ts_v4_same_tf(ctx, "F1_SingleSpoon_Corridor", idx, 1 if int(sgn) > 0 else -1))
            out[k] = -1.0 if lbl.endswith("_Ban") else (1.0 if "Healthy" in lbl or "Steady" in lbl else 0.0)
    return out


FSM_FEATURE_REGISTRY: dict[str, FsmFeatureEntry] = {
    "box_ma_comp": FsmFeatureEntry(
        canonical_id="box_ma_comp",
        fsm_code="FSM_09",
        lineage_key="box_ma_comp",
        cn_name="箱体均线压缩与破箱状态",
        role="positive",
        source_tokens=("box_ma_compression_fsm", "box_ma_comp"),
        aliases=("box_ma_comp", "box_comp", "fsm_09"),
        extract_fn=_eval_fsm_box_ma_comp,
    ),
    "seq_arc_cascade_v2": FsmFeatureEntry(
        canonical_id="seq_arc_cascade_v2",
        fsm_code="FSM_02",
        lineage_key="seq_arc_cascade",
        cn_name="多级圆弧拱顶接力状态(v2)",
        role="positive",
        source_tokens=("seq_arc_cascade_fsm", "seq_arc_cascade"),
        aliases=("seq_arc_cascade_v2", "sac2", "seq_arc_cascade", "sac", "fsm_02"),
        extract_fn=_eval_fsm_seq_arc_v2,
    ),
    "trend_youth_vigor": FsmFeatureEntry(
        canonical_id="trend_youth_vigor",
        fsm_code="FSM_01",
        lineage_key="trend_youth_vigor",
        cn_name="趋势青春活力与鱼尾状态",
        role="positive",
        source_tokens=("trend_youth_vigor_fsm", "trend_youth_vigor"),
        aliases=("trend_youth_vigor", "tyv", "fsm_01"),
        extract_fn=_eval_fsm_trend_youth,
    ),
    "window_queue_pinch_v2": FsmFeatureEntry(
        canonical_id="window_queue_pinch_v2",
        fsm_code="FSM_05",
        lineage_key="window_queue_pinch",
        cn_name="外层队列退窗枯竭护栏(v2)",
        role="veto",
        source_tokens=("window_queue_pinch_fsm", "window_queue_pinch"),
        aliases=("window_queue_pinch_v2", "wqp2", "window_queue_pinch", "wqp", "fsm_05"),
        extract_fn=_eval_fsm_wqp_v2,
    ),
    "ma2035_orbit_v2": FsmFeatureEntry(
        canonical_id="ma2035_orbit_v2",
        fsm_code="FSM_03",
        lineage_key="ma2035_orbit",
        cn_name="20-35双轨平行巡航状态(v2)",
        role="positive",
        source_tokens=("ma2035_orbit_fsm", "ma2035_orbit"),
        aliases=("ma2035_orbit_v2", "orbit2035", "fsm_03"),
        extract_fn=_eval_fsm_orbit2035,
    ),
    "macro_trend_bg": FsmFeatureEntry(
        canonical_id="macro_trend_bg",
        fsm_code="FSM_04",
        lineage_key="macro_trend_bg",
        cn_name="50-60细轨大背景托底状态",
        role="positive",
        source_tokens=("macro_trend_bg_fsm", "macro_trend_bg"),
        aliases=("macro_trend_bg", "mbg", "fsm_04"),
        extract_fn=_eval_fsm_macro_bg,
    ),
    "ma_puff_shrink": FsmFeatureEntry(
        canonical_id="ma_puff_shrink",
        fsm_code="FSM_06",
        lineage_key="ma_puff_shrink",
        cn_name="呼吸囊张口与干净缩口状态",
        role="positive",
        source_tokens=("ma_puff_shrink_fsm", "ma_puff_shrink"),
        aliases=("ma_puff_shrink", "puff", "fsm_06"),
        extract_fn=_eval_fsm_puff_shrink,
    ),
    "single_ma_s": FsmFeatureEntry(
        canonical_id="single_ma_s",
        fsm_code="FSM_07",
        lineage_key="single_ma_s",
        cn_name="单均线S弯减速再拐状态",
        role="positive",
        source_tokens=("single_ma_s_fsm", "single_ma_s"),
        aliases=("single_ma_s", "s_fsm", "fsm_07"),
        extract_fn=_eval_fsm_single_s,
    ),
    "kline_good_k": FsmFeatureEntry(
        canonical_id="kline_good_k",
        fsm_code="FSM_08",
        lineage_key="kline_good_k",
        cn_name="顺势实体好K原语状态",
        role="positive",
        source_tokens=("kline_primitives",),
        aliases=("kline_good_k", "good_k", "fsm_08"),
        extract_fn=_eval_fsm_good_k,
    ),
    "climax_orbit_v2": FsmFeatureEntry(
        canonical_id="climax_orbit_v2",
        fsm_code="FSM_10",
        lineage_key="climax_orbit",
        cn_name="贴轨稳态与离轨高潮状态(v2)",
        role="veto",
        source_tokens=("climax_orbit_fsm", "climax_orbit"),
        aliases=("climax_orbit_v2", "climax", "fsm_10"),
        extract_fn=_eval_fsm_climax_v2,
    ),
    "turtle_soup_v4": FsmFeatureEntry(
        canonical_id="turtle_soup_v4",
        fsm_code="FSM_11",
        lineage_key="turtle_soup",
        cn_name="海龟汤勺子锚点扫损护栏(v4)",
        role="veto",
        source_tokens=("turtle_soup_state",),
        aliases=("turtle_soup_v4", "ts4", "spoon", "fsm_11"),
        extract_fn=_eval_fsm_turtle_soup_v4,
    ),
    "slow_ma_spine": FsmFeatureEntry(
        canonical_id="slow_ma_spine",
        fsm_code="FSM_12",
        lineage_key="slow_ma_spine",
        cn_name="慢线脊梁顺势直线或推进圆弧原语",
        role="positive",
        source_tokens=("ma_primitives", "slow_ma_spine"),
        aliases=("slow_ma_spine", "spine", "fsm_12"),
        extract_fn=_eval_fsm_slow_ma_spine,
    ),
}

CORE4_FSM_IDS: tuple[str, ...] = (
    "box_ma_comp",
    "seq_arc_cascade_v2",
    "trend_youth_vigor",
    "window_queue_pinch_v2",
)
_FSM_ALIAS_MAP: dict[str, str] = {
    al.lower(): cid for cid, ent in FSM_FEATURE_REGISTRY.items() for al in ent.aliases
}
# Reject explicit co-mounting of legacy v1 alongside v2 of the same lineage
_LEGACY_V1_TOKENS: dict[str, str] = {
    "sac1": "seq_arc_cascade",
    "seq_arc_cascade_v1": "seq_arc_cascade",
    "wqp1": "window_queue_pinch",
    "window_queue_pinch_v1": "window_queue_pinch",
    "ma2035_orbit_v1": "ma2035_orbit",
    "climax_orbit_v1": "climax_orbit",
}


_MONOLITHIC_MULTI_STRATEGY_FILES: frozenset[str] = frozenset(
    {"shadow_strategy_ledger.py", "fsm_distiller.py"}
)


def _extract_ast_import_segments(src_txt: str) -> set[str]:
    """Extract ONLY real Python import module/symbol tokens via `ast.parse` (ignores comments & strings; P-12)."""
    try:
        tree = ast.parse(src_txt)
    except SyntaxError:
        return set()
    segs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = str(alias.name or "")
                if name:
                    segs.add(name)
                    segs.update(part for part in name.split(".") if part)
                if alias.asname:
                    segs.add(str(alias.asname))
        elif isinstance(node, ast.ImportFrom):
            mod = str(node.module or "")
            if mod:
                segs.add(mod)
                segs.update(part for part in mod.split(".") if part)
            for alias in node.names:
                name = str(alias.name or "")
                if name and name != "*":
                    segs.add(name)
                    segs.update(part for part in name.split(".") if part)
                if alias.asname:
                    segs.add(str(alias.asname))
    return segs


def resolve_mounted_fsm_ids(
    *,
    fsm_preset: str = "core4_plus_native",
    mount_regimes: Sequence[str] | str | None = None,
    resolved_strategy_path: str | None = None,
    max_mounted: int = 6,
) -> tuple[str, ...]:
    """Resolve active FSM feature list obeying Core-4 + native AST import cap (`<= 6`) & v1/v2 exclusion."""
    if mount_regimes is not None:
        toks = (
            [x.strip() for x in mount_regimes.split(",") if x.strip()]
            if isinstance(mount_regimes, str)
            else [str(x).strip() for x in mount_regimes if str(x).strip()]
        )
        chosen: list[str] = []
        seen_lineages: dict[str, str] = {}
        for t in toks:
            tl = t.lower()
            if tl in _LEGACY_V1_TOKENS:
                lin = _LEGACY_V1_TOKENS[tl]
                if lin in seen_lineages:
                    raise ValueError(f"Same-lineage v1/v2 co-mounting forbidden: {t!r} conflicts with {seen_lineages[lin]!r}")
                raise ValueError(f"Legacy v1 FSM {t!r} forbidden; use latest v2 alias in FSM_FEATURE_REGISTRY.")
            cid = _FSM_ALIAS_MAP.get(tl)
            if cid is None:
                raise ValueError(f"Unknown FSM regime alias {t!r}; registered={sorted(FSM_FEATURE_REGISTRY)}")
            lin = FSM_FEATURE_REGISTRY[cid].lineage_key
            if lin in seen_lineages and seen_lineages[lin] != cid:
                raise ValueError(f"Same-lineage FSM duplicate forbidden: {cid} vs {seen_lineages[lin]}")
            if cid not in chosen:
                chosen.append(cid)
                seen_lineages[lin] = cid
        if len(chosen) > max_mounted:
            raise ValueError(f"Mounted FSMs ({len(chosen)}) exceed hard cap {max_mounted}; use --diagnose-all-fsms instead.")
        return tuple(chosen)

    if fsm_preset == "none":
        return ()
    if fsm_preset == "core4":
        return tuple(CORE4_FSM_IDS[:max_mounted])
    if fsm_preset not in ("core4_plus_native", "auto_positive"):
        raise ValueError(
            f"Unsupported fsm_preset={fsm_preset!r}; expected 'auto_positive', 'core4_plus_native', 'core4', or 'none'."
        )

    if fsm_preset == "auto_positive":
        import warnings

        warnings.warn(
            "resolve_mounted_fsm_ids(fsm_preset='auto_positive') called without anchors: "
            "falling back to CORE4_FSM_IDS (anchor-based auto selection was NOT performed).",
            RuntimeWarning,
            stacklevel=2,
        )
    chosen = list(CORE4_FSM_IDS)
    seen_lineages = {FSM_FEATURE_REGISTRY[cid].lineage_key: cid for cid in chosen}
    if resolved_strategy_path and Path(resolved_strategy_path).is_file():
        fpath = Path(resolved_strategy_path)
        # P-12 FIX: Never scan monolithic multi-strategy ledger files for accidental unrelated imports
        if fpath.name not in _MONOLITHIC_MULTI_STRATEGY_FILES:
            try:
                src_txt = fpath.read_text(encoding="utf-8", errors="ignore")
                imp_segs = _extract_ast_import_segments(src_txt)
                if imp_segs:
                    for cid, ent in FSM_FEATURE_REGISTRY.items():
                        if cid in chosen or ent.lineage_key in seen_lineages:
                            continue
                        matched = any(
                            (seg == tok or seg.startswith(tok + "_") or tok in seg.split("."))
                            for seg in imp_segs
                            for tok in ent.source_tokens
                        )
                        if matched:
                            chosen.append(cid)
                            seen_lineages[ent.lineage_key] = cid
                            if len(chosen) >= max_mounted:
                                break
            except Exception:
                pass
    return tuple(chosen[:max_mounted])


def probe_all_fsms_on_anchors(
    anchors: Sequence[Mapping[str, Any]],
    locked_fms: tuple[int, int, int],
) -> tuple[list[dict[str, Any]], dict[str, list[float]]]:
    """Probe ALL registered frozen FSMs (`FSM_01..FSM_12`) strictly causally (`<= t*`) on the golden anchor set.

    Explicitly separates positive structural activation (`val > 0`) from negative veto/degradation states (`val < 0`).
    100% pure OHLC, strictly causal, physically zero PnL.
    """
    from .seed_fast_query import _slice_cache_prefix

    fms_t = (int(locked_fms[0]), int(locked_fms[1]), int(locked_fms[2]))
    k_seeds = len(anchors)
    all_fsms_probe: list[dict[str, Any]] = []
    probe_matrix_by_fsm: dict[str, list[float]] = {}

    for fid, f_ent in sorted(FSM_FEATURE_REGISTRY.items(), key=lambda kv: kv[1].fsm_code):
        vals_by_seed: dict[str, float] = {}
        val_list: list[float] = []
        for idx_a, ga in enumerate(anchors):
            aid = str(ga.get("anchor_id") or f"seed_{idx_a}")
            sc = ga.get("cache")
            a_idx = int(ga.get("anchor_idx", 0))
            a_sgn = int(ga.get("sgn", 1))
            if sc is not None and 0 <= a_idx < sc.n:
                sc_causal = _slice_cache_prefix(sc, a_idx + 1)
                v = float(f_ent.extract_fn(sc_causal, [(a_idx, a_sgn)], fms_t)[0])
            else:
                v = 0.0
            vals_by_seed[aid] = round(v, 4)
            val_list.append(v)

        probe_matrix_by_fsm[fid] = val_list
        pos_cnt = int(sum(1 for x in val_list if x > 1e-9))
        neg_cnt = int(sum(1 for x in val_list if x < -1e-9))
        nz_cnt = int(sum(1 for x in val_list if abs(x) > 1e-9))
        denom = float(max(1, k_seeds))
        pos_rate = float(pos_cnt) / denom
        neg_rate = float(neg_cnt) / denom
        nz_rate = float(nz_cnt) / denom
        mean_val = float(np.mean(val_list)) if val_list else 0.0

        all_fsms_probe.append(
            {
                "fsm_id": fid,
                "fsm_code": str(f_ent.fsm_code),
                "lineage_key": str(f_ent.lineage_key),
                "cn_name": str(f_ent.cn_name),
                "role": str(f_ent.role),
                "positive_count": pos_cnt,
                "positive_rate": round(pos_rate, 4),
                "negative_count": neg_cnt,
                "negative_rate": round(neg_rate, 4),
                "nonzero_count": nz_cnt,
                "nonzero_rate": round(nz_rate, 4),
                "mean_value": round(mean_val, 4),
                "total_seeds": k_seeds,
                "recommended_ge_50pct": bool(pos_rate >= 0.50 - 1e-12),
                "values_by_seed": vals_by_seed,
            }
        )

    return all_fsms_probe, probe_matrix_by_fsm


def auto_select_positive_fsm_ids(
    anchors: Sequence[Mapping[str, Any]],
    locked_fms: tuple[int, int, int],
    *,
    max_mounted: int = 4,
    min_pos_rate: float = 0.50,
) -> tuple[tuple[str, ...], list[dict[str, Any]], dict[str, list[float]]]:
    """Deterministically auto-mount up to Top-4 frozen FSMs with positive activation rate `>= 50%` on current seeds.

    Sorting order: `(-positive_rate, -mean_value, fsm_code)` obeying `lineage_key` exclusivity.
    If zero FSMs meet `min_pos_rate`, returns empty tuple `()` so G3 blocks unless `--allow-zero-fsm`.
    """
    all_fsms_probe, probe_matrix_by_fsm = probe_all_fsms_on_anchors(anchors, locked_fms)
    eligible = [
        row for row in all_fsms_probe if float(row["positive_rate"]) >= float(min_pos_rate) - 1e-12
    ]
    eligible.sort(
        key=lambda r: (-float(r["positive_rate"]), -float(r["mean_value"]), str(r["fsm_code"]))
    )

    chosen: list[str] = []
    seen_lineages: set[str] = set()
    for row in eligible:
        fid = str(row["fsm_id"])
        lin = str(FSM_FEATURE_REGISTRY[fid].lineage_key)
        if lin in seen_lineages:
            continue
        chosen.append(fid)
        seen_lineages.add(lin)
        if len(chosen) >= max(1, int(max_mounted)):
            break

    return tuple(chosen), all_fsms_probe, probe_matrix_by_fsm

SignalCallback = Callable[[SeriesFeatureCache], Sequence[tuple[int, ...]]]


@dataclass
class NativeStrategyAdapter:
    """Resolved native strategy state machine wrapper (active, archived, 11-FSM, or Python callback)."""

    strategy_id: str
    source_kind: str  # "callback" | "active_live_monitor" | "archived_snapshot" | "canonical_fsm"
    resolved_path: str
    allowed_timeframes: tuple[str, ...] | None
    exit_scheme: str
    emit_signals: Callable[[str, str, SeriesFeatureCache], list[tuple[int, int, float | None]]]
    emit_signals_multitf: Callable[
        [str, str, SeriesFeatureCache, Mapping[str, list[dict[str, Any]]] | None],
        list[tuple[int, int, float | None]],
    ] | None = None
    has_regime_gate: bool = False
    regime_fn: Callable[..., Any] | None = None
    regime_gate_fn: Callable[..., Any] | None = None
    exit_fn: Callable[..., Any] | None = None


class WarmupSignalLeakError(RuntimeError):
    """Raised when a signal is emitted inside a contract's read-only warmup prefix."""


def _filter_warmup_emitted(
    emitted: Sequence[tuple[int, int, float | None]],
    cache: SeriesFeatureCache,
    *,
    dominant_start_ts: int | None = None,
    dominant_end_excl: int | None = None,
) -> list[tuple[int, int, float | None]]:
    """Enforce Warmup Hard Lock: strip any signal outside `[dominant_start_ts, dominant_end_excl)`."""
    out: list[tuple[int, int, float | None]] = []
    for bar_idx, sgn, sl_p in emitted:
        idx = int(bar_idx)
        if idx < 0 or idx >= cache.n:
            continue
        o_ts = int(cache.open_ts[idx])
        if dominant_start_ts is not None and o_ts < int(dominant_start_ts):
            continue
        if dominant_end_excl is not None and o_ts >= int(dominant_end_excl):
            continue
        out.append((idx, int(sgn), sl_p))
    return out


def _invoke_with_pre2025_disk_guard(fn: Callable[[], Any]) -> Any:
    """Prevent `scurve_evo2_full_routed_5m_1d_v2` from reading post-2024 disk parquet."""
    evo2_mod = sys.modules.get("quant_lib.strategies.scurve_evo2_full_routed_5m_1d_v2")
    if evo2_mod is None or not hasattr(evo2_mod, "_is_live_real_bars"):
        return fn()
    orig_is_live = getattr(evo2_mod, "_is_live_real_bars")
    orig_get_disk = getattr(evo2_mod, "_get_disk_htf_cache", None)

    def _forbid_disk(symbol: str) -> dict[str, Any]:
        raise LeakageGuardError(
            f"Forbidden disk HTF backfill invoked inside pre-2025 distiller guard for {symbol}"
        )

    try:
        setattr(evo2_mod, "_is_live_real_bars", lambda *_a, **_kw: False)
        if orig_get_disk is not None:
            setattr(evo2_mod, "_get_disk_htf_cache", _forbid_disk)
        return fn()
    finally:
        setattr(evo2_mod, "_is_live_real_bars", orig_is_live)
        if orig_get_disk is not None:
            setattr(evo2_mod, "_get_disk_htf_cache", orig_get_disk)


def _synthesize_causal_multiday_bars_from_1d(
    bars_1d: Sequence[Mapping[str, Any]],
    factor: int,
) -> list[dict[str, Any]]:
    """Synthesize strictly causal non-overlapping `2d/4d/8d` bars (with `trading_date`/`bar_end`) from `1d` bars."""
    k = max(2, int(factor))
    n = len(bars_1d)
    if n < k:
        return []
    out: list[dict[str, Any]] = []
    for i in range(0, n - k + 1, k):
        grp = bars_1d[i : i + k]
        c_ts = int(grp[-1].get("close_time", int(grp[-1]["time"]) + 86400))
        dt_c = dt.datetime.fromtimestamp(c_ts, tz=dt.timezone.utc)
        out.append({
            "time": int(grp[0]["time"]),
            "close_time": c_ts,
            "trading_date": str(grp[-1].get("trading_date") or dt_c.strftime("%Y-%m-%d")),
            "bar_end": str(grp[-1].get("bar_end") or dt_c.strftime("%Y-%m-%dT%H:%M:%S+08:00")),
            "open": float(grp[0]["open"]),
            "high": max(float(b["high"]) for b in grp),
            "low": min(float(b["low"]) for b in grp),
            "close": float(grp[-1]["close"]),
            "is_complete": True,
            "gap_before": False,
        })
    return out


def _build_causal_multitf_bars_map(
    valid_entries: Sequence[Any],
    target_ent: Any,
    norm_sym: str,
    target_bars: list[dict[str, Any]],
    *,
    allow_higher_tf_index_fallback: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Assemble pre-2025 sibling-TF bar dicts for `(source_kind, symbol)` capped at `target_ent.close_ts[-1]`.

    - Preserves exact same-`source_kind` / same-`contract_id` bars on `target_ent.timeframe` and sibling TFs.
    - When `target_ent` is a domestic `futures_contracts` series and `allow_higher_tf_index_fallback=True`,
      strictly higher timeframes (`tf_sec > target_tf_sec`) may fall back to same-symbol `<= 2024`
      `futures_index` bars (causally truncated at `close_ts <= max_cts`) when absent or shorter than
      needed for higher-TF warmup (`< 320` bars).
    - Causally synthesizes non-overlapping `2d/4d/8d` bars (with `trading_date`/`bar_end`) from truncated `1d`.
    """
    target_tf = str(target_ent.timeframe)
    tf_map: dict[str, list[dict[str, Any]]] = {target_tf: target_bars}
    if target_ent.cache.n <= 0:
        return tf_map
    max_cts = int(target_ent.cache.close_ts[-1])
    src_kind = str(target_ent.source_kind)
    target_cid = str(target_ent.contract_id)
    target_tf_sec = _tf_to_seconds_approx(target_tf)
    is_target_mt4 = str(target_ent.market).lower() == "mt4" or src_kind.lower() == "mt4"

    # Pass 1: exact source_kind (and exact contract_id for futures_contracts)
    for sib in valid_entries:
        sib_tf = str(sib.timeframe)
        if sib_tf in tf_map or str(sib.source_kind) != src_kind:
            continue
        sib_sym = _normalize_domestic_sym(sib.symbol) if str(sib.market).lower() != "mt4" else str(sib.symbol).upper()
        if sib_sym != norm_sym:
            continue
        if src_kind == "futures_contracts" and str(sib.contract_id) != target_cid:
            continue
        sc = sib.cache
        if sc.n <= 0:
            continue
        end_k = int(np.searchsorted(sc.close_ts, max_cts, side="right"))
        if end_k <= 0:
            continue
        all_b = _cache_to_bar_dicts(sc, include_trading_date=(sib_tf.strip().lower() == "1d"))
        tf_map[sib_tf] = all_b[:end_k]

    # Pass 2: strictly higher-TF fallback to same-symbol <=2024 futures_index for domestic single contracts
    if allow_higher_tf_index_fallback and (not is_target_mt4) and src_kind == "futures_contracts":
        for sib in valid_entries:
            if str(sib.source_kind) != "futures_index":
                continue
            sib_tf = str(sib.timeframe)
            if _tf_to_seconds_approx(sib_tf) <= target_tf_sec:
                continue
            sib_sym = _normalize_domestic_sym(sib.symbol)
            if sib_sym != norm_sym:
                continue
            sc = sib.cache
            if sc.n <= 0:
                continue
            assert_no_post_2024_timestamps(sc.close_ts, context=f"multitf_index_fallback:{sib_sym}:{sib_tf}")
            end_k = int(np.searchsorted(sc.close_ts, max_cts, side="right"))
            if end_k <= 0:
                continue
            cur_n = len(tf_map.get(sib_tf, ()))
            if sib_tf not in tf_map or (cur_n < 320 and end_k > cur_n):
                all_b = _cache_to_bar_dicts(sc, include_trading_date=(sib_tf.strip().lower() == "1d"))
                tf_map[sib_tf] = all_b[:end_k]

    # Pass 3: causal non-overlapping 1d -> 2d/4d/8d synthesis (with trading_date & bar_end)
    bars_1d = tf_map.get("1d")
    if bars_1d:
        for k_day, md_tf in ((2, "2d"), (4, "4d"), (8, "8d")):
            if md_tf not in tf_map:
                synth = _synthesize_causal_multiday_bars_from_1d(bars_1d, k_day)
                if synth:
                    tf_map[md_tf] = synth
    return tf_map


def _resolve_strategy_file_path(strategy_id_or_path: str | Path, repo_root: Path = _REPO_ROOT) -> tuple[Path | None, str]:
    """Resolve active `live_monitor/` or archived `2026-12-09_pre_protianqin_cutover/` strategy file path."""
    raw = str(strategy_id_or_path).strip()
    alias_id = PRESET_STRATEGY_ALIASES.get(raw.lower())
    if alias_id:
        raw = alias_id

    # Map legacy `_archive/2026-12-09_pre_protianqin_cutover/` alias to actual repo directories
    if "_archive/2026-12-09_pre_protianqin_cutover" in raw:
        tail = raw.split("_archive/2026-12-09_pre_protianqin_cutover", 1)[1].lstrip("/")
        if tail:
            cand_arch = repo_root / "live_monitor" / "incubator" / "strategies" / "_archive" / "2026-12-09_pre_protianqin_cutover" / tail
            if cand_arch.is_file():
                return cand_arch, "archived_snapshot"
            if not tail.endswith(".py"):
                cand_arch_py = cand_arch.with_suffix(".py")
                if cand_arch_py.is_file():
                    return cand_arch_py, "archived_snapshot"
            cand_snap = repo_root / "live_monitor" / "state" / "_frozen_snapshots" / "2026-12-09_pre_protianqin_cutover" / tail
            if cand_snap.is_file():
                return cand_snap, "archived_snapshot"

    p = Path(raw)
    if p.is_file():
        kind = "archived_snapshot" if "2026-12-09_pre_protianqin_cutover" in str(p) or "_archive" in str(p) else "active_live_monitor"
        return p, kind
    p_rel = repo_root / raw
    if p_rel.is_file():
        kind = "archived_snapshot" if "2026-12-09_pre_protianqin_cutover" in str(p_rel) or "_archive" in str(p_rel) else "active_live_monitor"
        return p_rel, kind

    stem = Path(raw).stem
    archive_root = repo_root / "live_monitor" / "incubator" / "strategies" / "_archive"
    search_dirs: list[tuple[Path, str]] = [
        (repo_root / "live_monitor" / "incubator" / "strategies", "active_live_monitor"),
        (archive_root / "2026-12-09_pre_protianqin_cutover", "archived_snapshot"),
        (archive_root, "archived_snapshot"),
    ]
    if archive_root.is_dir():
        for sub in sorted(archive_root.iterdir()):
            if sub.is_dir() and not sub.name.startswith("__") and sub.name != "2026-12-09_pre_protianqin_cutover":
                search_dirs.append((sub, "archived_snapshot"))

    for base_dir, kind in search_dirs:
        cand = base_dir / f"{stem}.py"
        if cand.is_file():
            return cand, kind

    return None, ""


def _cache_to_bar_dicts(
    cache: SeriesFeatureCache,
    *,
    include_trading_date: bool = False,
) -> list[dict[str, Any]]:
    o = cache.c0 + cache.o_rel
    h = cache.c0 + cache.h_rel
    l = cache.c0 + cache.l_rel
    c = cache.c0 + cache.c_rel
    add_td = bool(include_trading_date or str(getattr(cache, "timeframe", "")).strip().lower() == "1d")
    out: list[dict[str, Any]] = []
    for i in range(cache.n):
        o_ts = int(cache.open_ts[i])
        c_ts = int(cache.close_ts[i])
        row: dict[str, Any] = {
            "time": o_ts,
            "close_time": c_ts,
            "open": float(o[i]),
            "high": float(h[i]),
            "low": float(l[i]),
            "close": float(c[i]),
            "is_complete": True,
        }
        if add_td:
            dt_c = dt.datetime.fromtimestamp(c_ts, tz=dt.timezone.utc)
            row["trading_date"] = dt_c.strftime("%Y-%m-%d")
            row["bar_end"] = dt_c.strftime("%Y-%m-%dT%H:%M:%S+08:00")
        out.append(row)
    return out


def resolve_strategy_adapter(
    strategy_id_or_path: str | Path | None = None,
    *,
    signal_fn: SignalCallback | None = None,
    fms: tuple[int, int, int] = (10, 20, 35),
    repo_root: Path = _REPO_ROOT,
) -> NativeStrategyAdapter:
    """Load native strategy adapter from callback, active `live_monitor/`, archived snapshot, or 11 FSM."""
    if signal_fn is not None:
        sid = str(strategy_id_or_path or getattr(signal_fn, "__name__", "custom_callback"))

        def _emit_cb(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
            _ = (symbol, tf)
            raw_sigs = signal_fn(cache)
            out: list[tuple[int, int, float | None]] = []
            for item in raw_sigs:
                if len(item) >= 3:
                    out.append((int(item[0]), 1 if int(item[1]) > 0 else -1, float(item[2]) if item[2] is not None else None))
                elif len(item) == 2:
                    out.append((int(item[0]), 1 if int(item[1]) > 0 else -1, None))
            return out

        return NativeStrategyAdapter(
            strategy_id=sid,
            source_kind="callback",
            resolved_path="<python_callback>",
            allowed_timeframes=None,
            exit_scheme="wide_trail_3p",
            emit_signals=_emit_cb,
        )

    if not strategy_id_or_path:
        raise ValueError("Either strategy_id_or_path or signal_fn must be provided.")

    raw_s = str(strategy_id_or_path).strip()
    # Support canonical 11 FSM IDs (`FSM_01` .. `FSM_11`) directly
    if raw_s.upper().startswith("FSM_"):
        fsm_id = raw_s.upper()
        from .fsm_distiller import evaluate_11_fsms_on_window

        def _emit_fsm(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
            _ = (symbol, tf)
            if cache.n < 75:
                return []
            o = cache.c0 + cache.o_rel
            h = cache.c0 + cache.h_rel
            l = cache.c0 + cache.l_rel
            c = cache.c0 + cache.c_rel
            queries: list[tuple[str, int, int, tuple[int, int, int]]] = []
            for idx in range(70, cache.n - 1):
                queries.append((f"L_{idx}", idx, 1, fms))
                queries.append((f"S_{idx}", idx, -1, fms))
            ev = evaluate_11_fsms_on_window(o, h, l, c, queries)
            out: list[tuple[int, int, float | None]] = []
            prev_hit = {1: False, -1: False}
            for idx in range(70, cache.n - 1):
                for sgn_i, pfx in ((1, "L"), (-1, "S")):
                    row = ev.get(f"{pfx}_{idx}", {})
                    hit = any(bool(v) for k, v in row.items() if k.upper().startswith(fsm_id))
                    if hit and not prev_hit[sgn_i]:
                        out.append((idx, sgn_i, None))
                    prev_hit[sgn_i] = hit
            return out

        return NativeStrategyAdapter(
            strategy_id=fsm_id,
            source_kind="canonical_fsm",
            resolved_path="quant_lib/self_learner/phase3_atlas/fsm_distiller.py",
            allowed_timeframes=None,
            exit_scheme="wide_trail_3p",
            emit_signals=_emit_fsm,
        )

    fpath, skind = _resolve_strategy_file_path(raw_s, repo_root=repo_root)
    if fpath is None:
        # Support declarative shadow ledger plugins (e.g. `S-B1_StepBE_W25`, `S-B1_Intra`) directly!
        raw_upper = raw_s.upper().replace("-", "_")
        if raw_upper in ("S_B1_STEPBE_W25", "S_B1_W25", "SB1_W25", "S_B1_INTRA"):
            from live_monitor import shadow_strategy_ledger as ssl
            from quant_lib.entries.sb1_trend_pullback import SB1Config, scan_sb1_raw_candidates

            is_w25 = "W25" in raw_upper
            canon_id = "S-B1_StepBE_W25" if is_w25 else "S-B1_Intra"
            allowed_tfs_sb1 = ("30m", "15m", "10m")

            def _emit_sb1(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
                if tf not in allowed_tfs_sb1 or cache.n < 130:
                    return []
                bars = _cache_to_bar_dicts(cache)
                tick = float(cache.tick) if float(cache.tick) > 1e-6 else 1.0
                if is_w25:
                    sigs = scan_sb1_raw_candidates(
                        bars,
                        tf,
                        tick,
                        symbol=symbol,
                        config=SB1Config(timeframes=allowed_tfs_sb1, use_river_context=True, use_w25_risk_gate=True),
                        include_filtered=False,
                    )
                else:
                    sigs = ssl._scan_sb1_intra_live(bars, tf, symbol, symbol, "", tick, min_sig_idx=0)
                return [
                    (
                        int(s["entry_idx"]),
                        1 if int(s["side"]) > 0 else -1,
                        float(s["sl_p"]) if s.get("sl_p") is not None else None,
                    )
                    for s in sigs
                    if 0 <= int(s.get("entry_idx", -1)) < cache.n
                ]

            return NativeStrategyAdapter(
                strategy_id=canon_id,
                source_kind="shadow_ledger_plugin",
                resolved_path=str(repo_root / "live_monitor" / "shadow_strategy_ledger.py"),
                allowed_timeframes=allowed_tfs_sb1,
                exit_scheme="X-CH3_StepBE" if is_w25 else "wide_trail_3p",
                emit_signals=_emit_sb1,
            )

        raise FileNotFoundError(
            f"Strategy '{strategy_id_or_path}' not found in live_monitor/incubator/strategies, "
            f"_archive/2026-12-09_pre_protianqin_cutover, shadow_strategy_ledger, or canonical 11 FSMs."
        )

    strat_dir = str(fpath.parent)
    active_dir = str(ACTIVE_STRATEGIES_DIR)
    for d in (strat_dir, active_dir):
        if d not in sys.path:
            sys.path.insert(0, d)

    mod_name = f"_native_distill_strat_{fpath.stem}_{abs(hash(str(fpath))) % 100000}"
    spec = importlib.util.spec_from_file_location(mod_name, str(fpath))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load strategy module from {fpath}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    detect_fn = getattr(mod, "detect_signals", None) or getattr(mod, "ENTRY_FN", None)
    if detect_fn is None:
        raise AttributeError(f"Strategy module {fpath} missing detect_signals / ENTRY_FN")
    regime_fn = getattr(mod, "REGIME_FN", None)
    regime_gate_fn = getattr(mod, "REGIME_GATE_FN", None)
    exit_fn = getattr(mod, "EXIT_FN", None)
    strat_id = str(getattr(mod, "STRATEGY_ID", fpath.stem))
    tfs_raw = getattr(mod, "TIMEFRAMES", None)
    allowed_tfs = tuple(str(t) for t in tfs_raw) if tfs_raw else None
    exit_scheme = str(getattr(mod, "EXIT_SCHEME", "wide_trail_3p"))

    def _emit_mod_multitf(
        symbol: str,
        tf: str,
        cache: SeriesFeatureCache,
        bars_by_tf: Mapping[str, list[dict[str, Any]]] | None = None,
    ) -> list[tuple[int, int, float | None]]:
        if allowed_tfs is not None and tf not in allowed_tfs:
            return []
        bars = _cache_to_bar_dicts(cache)
        sym_bars_by_tf: dict[str, list[dict[str, Any]]] = dict(bars_by_tf) if bars_by_tf else {}
        sym_bars_by_tf[tf] = bars

        def _run_pipeline() -> list[dict[str, Any]]:
            # Exact incubator runner order (`live_monitor/incubator/runner.py#L283`):
            # multi-TF causal align -> REGIME_FN -> ENTRY_FN -> REGIME_GATE_FN
            regime_ctx = regime_fn(symbol, tf, bars, sym_bars_by_tf) if callable(regime_fn) else None
            raw_sigs = detect_fn(symbol, tf, bars, sym_bars_by_tf) or []
            if not isinstance(raw_sigs, list):
                return []
            if callable(regime_gate_fn):
                return [
                    s for s in raw_sigs
                    if isinstance(s, Mapping) and bool(regime_gate_fn(s, regime_ctx))
                ]
            return [s for s in raw_sigs if isinstance(s, Mapping)]

        sigs = _invoke_with_pre2025_disk_guard(_run_pipeline)
        out: list[tuple[int, int, float | None]] = []
        for s in sigs:
            idx = int(s.get("sig_idx", -1))
            side = 1 if int(s.get("side", 0)) > 0 else (-1 if int(s.get("side", 0)) < 0 else 0)
            sl_p = float(s["sl_price"]) if s.get("sl_price") is not None else None
            if 0 <= idx < cache.n and side in (-1, 1):
                out.append((idx, side, sl_p))
        return out

    def _emit_mod(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
        return _emit_mod_multitf(symbol, tf, cache, None)

    return NativeStrategyAdapter(
        strategy_id=strat_id,
        source_kind=skind,
        resolved_path=str(fpath),
        allowed_timeframes=allowed_tfs,
        exit_scheme=exit_scheme,
        emit_signals=_emit_mod,
        emit_signals_multitf=_emit_mod_multitf,
        has_regime_gate=bool(callable(regime_gate_fn)),
        regime_fn=regime_fn if callable(regime_fn) else None,
        regime_gate_fn=regime_gate_fn if callable(regime_gate_fn) else None,
        exit_fn=exit_fn if callable(exit_fn) else None,
    )


def _iter_validated_domestic_entries(
    base_table: Any,
    *,
    allow_index_for_stage1: bool = False,
) -> tuple[list[Any], list[str], int]:
    """Validate strict `<= 2024-12-31` boundary (`LeakageGuardError`) and filter to Constitutional All_15."""
    valid_entries: list[Any] = []
    excluded_symbols: set[str] = set()
    excluded_index_count = 0

    for ent in base_table.entries:
        is_mt4 = str(ent.market).lower() == "mt4" or str(ent.source_kind).lower() == "mt4"
        # HARD LEAKAGE GUARD FIRST: even excluded entries with >= 2025 bars MUST fail loudly!
        assert_no_post_2024_timestamps(
            ent.cache.close_ts,
            markets=(["mt4"] * ent.cache.n if is_mt4 else None),
            context=f"native_distiller:{ent.symbol}:{ent.timeframe}",
        )
        if is_mt4:
            continue
        if not is_constitutional_domestic_symbol(ent.symbol):
            excluded_symbols.add(_normalize_domestic_sym(ent.symbol))
            continue
        if str(ent.source_kind) == "futures_index" and not allow_index_for_stage1:
            excluded_index_count += 1
            continue
        valid_entries.append(ent)

    return valid_entries, sorted(excluded_symbols), excluded_index_count


_NATIVE_SIG_ID_TAIL_RE = re.compile(r"^(?P<head>.+)_(?P<tf>\d+[mhdwMHDW])_(?P<ts>\d{9,11})_(?P<dir>long|short)$")
_DOMESTIC_EXCH_SYM_TAIL_RE = re.compile(r"(?:^|_)(?P<exch>SHFE|DCE|CZCE|INE|GFEX|CFFEX)_(?P<code>[A-Za-z]+)$")


def _make_native_signal_id(strategy_id: str, symbol: str, timeframe: str, open_ts: int, sgn: int) -> str:
    dtag = "long" if int(sgn) > 0 else "short"
    clean_sym = _normalize_domestic_sym(symbol).replace(".", "_")
    return f"{strategy_id}_{clean_sym}_{timeframe}_{int(open_ts)}_{dtag}"


def _parse_native_signal_id(signal_id: str) -> tuple[str, str, int, int] | None:
    """Parse `(norm_domestic_sym, timeframe, open_ts, sgn)` from a native Stage 1 `signal_id`."""
    m = _NATIVE_SIG_ID_TAIL_RE.match(str(signal_id).strip())
    if not m:
        return None
    head = m.group("head")
    tf = m.group("tf").lower()
    open_ts = int(m.group("ts"))
    sgn = 1 if m.group("dir") == "long" else -1
    m_sym = _DOMESTIC_EXCH_SYM_TAIL_RE.search(head)
    if not m_sym:
        return None
    norm_sym = _normalize_domestic_sym(f"{m_sym.group('exch')}.{m_sym.group('code')}")
    return norm_sym, tf, open_ts, sgn


def _tf_to_seconds_approx(tf: str) -> int:
    s = str(tf or "").strip().lower()
    m = re.match(r"^(\d+)([mhdw])$", s)
    if not m:
        return 3600
    n_u = int(m.group(1))
    unit = m.group(2)
    mult = {"m": 60, "h": 3600, "d": 86400, "w": 604800}[unit]
    return max(60, n_u * mult)


def _bridge_stage1_labels_to_native_trades(
    signal_labels: Mapping[str, str],
    trades: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, str], dict[str, Any]]:
    """Map Stage 1 labels (including domestic index cards) onto Stage 2 real-contract trades (P-03 fix).

    1. Preserves exact `signal_id` matches without modification.
    2. For unmatched labeled IDs that parse as domestic `(symbol, timeframe, open_ts, direction)`,
       bridges 1-to-1 to the nearest unclaimed Stage 2 real-contract trade within `±1 * tf_seconds`.
    3. Tracks exact match counts and match rate for `"would_take"` labels so Stage 2 can fail loudly
       when Stage 1 labels fail to reach Stage 2 (e.g. MT4-only labels or contract misalignment).
    """
    bridged: dict[str, str] = {}
    trade_sids = {str(t["signal_id"]) for t in trades}
    claimed_sids: set[str] = set()
    for orig_sid, lbl in signal_labels.items():
        sid_s = str(orig_sid)
        if sid_s in trade_sids:
            bridged[sid_s] = str(lbl)
            claimed_sids.add(sid_s)

    # Index unclaimed trades by `(norm_sym, tf_lower, sgn)` for timestamp bridging
    by_key: dict[tuple[str, str, int], list[tuple[int, str, int]]] = {}
    for t in trades:
        sid = str(t["signal_id"])
        if sid in claimed_sids:
            continue
        key = (_normalize_domestic_sym(str(t["symbol"])), str(t["timeframe"]).lower(), int(t["sgn"]))
        tf_sec = _tf_to_seconds_approx(str(t["timeframe"]))
        by_key.setdefault(key, []).append((int(t["open_ts"]), sid, tf_sec))

    exact_matches = len(claimed_sids)
    bridged_matches = 0
    unmatched_labels: list[str] = []

    for orig_sid, lbl in signal_labels.items():
        sid_s = str(orig_sid)
        if sid_s in trade_sids:
            continue
        parsed = _parse_native_signal_id(sid_s)
        if parsed is None:
            bridged[sid_s] = str(lbl)
            unmatched_labels.append(sid_s)
            continue
        norm_sym, tf_l, ts_l, sgn_l = parsed
        cands = by_key.get((norm_sym, tf_l, sgn_l))
        if not cands:
            bridged[sid_s] = str(lbl)
            unmatched_labels.append(sid_s)
            continue
        best_pos = -1
        best_dt = 10**18
        for pos, (t_open_ts, t_sid, tf_sec) in enumerate(cands):
            if t_sid in claimed_sids:
                continue
            dt_abs = abs(t_open_ts - ts_l)
            if dt_abs <= max(tf_sec, 60) and dt_abs < best_dt:
                best_dt = dt_abs
                best_pos = pos
        if best_pos >= 0:
            _, target_sid, _ = cands[best_pos]
            bridged[target_sid] = str(lbl)
            claimed_sids.add(target_sid)
            bridged_matches += 1
        else:
            bridged[sid_s] = str(lbl)
            unmatched_labels.append(sid_s)

    provided_wt = sum(1 for v in signal_labels.values() if str(v) == "would_take")
    matched_wt = sum(1 for sid in trade_sids if bridged.get(sid) == "would_take")
    wt_match_rate = (float(matched_wt) / float(provided_wt)) if provided_wt > 0 else 1.0
    audit = {
        "provided_labels_total": len(signal_labels),
        "exact_matched_labels": int(exact_matches),
        "timestamp_bridged_labels": int(bridged_matches),
        "unmatched_labels_count": len(unmatched_labels),
        "provided_would_take_total": int(provided_wt),
        "matched_would_take_total": int(matched_wt),
        "would_take_match_rate": round(wt_match_rate, 4),
    }
    return bridged, audit


def _resolve_baseline_exit_key(exit_scheme: str) -> str:
    """Map `adapter.exit_scheme` onto a canonical simulated exit key (WO-02: never mis-map `X-CH3_StepBE` to `step_lock`)."""
    raw = str(exit_scheme or "").strip().lower()
    if raw in ("x-ch3_stepbe", "x_ch3_stepbe", "x_ch3_step_be", "stepbe_ch3"):
        return "x_ch3_stepbe"
    if raw in ("step_lock", "step_be", "stepbe", "step_lock_short", "step_lock_1p2r"):
        return "step_lock"
    if raw in ("fixed_16bar", "fixed_16", "time_16bar"):
        return "fixed_16bar"
    if raw in ("fixed_2r", "fixed2r"):
        return "fixed_2r"
    if raw in ("trial_scratch_split50_cusum", "combined_scratch_split50_cusum"):
        return "trial_scratch_split50_cusum"
    return "wide_trail_3p"


def _deduplicate_independent_trades(
    trades: Sequence[Mapping[str, Any]],
    *,
    exit_key: str = "wide_trail_3p",
) -> tuple[list[dict[str, Any]], int]:
    """Enforce causal independent-event holding-window deduplication per `(symbol, sgn)` (P-13 / C-01).

    While an accepted position on `(symbol, sgn)` is still open (`open_ts < active_exit_ts`), subsequent
    overlapping triggers on the same underlying symbol & direction are dropped as non-independent events.
    """
    ordered = sorted(
        trades,
        key=lambda t: (int(t["open_ts"]), int(t["close_ts"]), str(t["symbol"]), int(t["bar_idx"])),
    )
    active_exit_by_key: dict[tuple[str, int], int] = {}
    kept: list[dict[str, Any]] = []
    n_dropped = 0
    for tr in ordered:
        key = (str(tr["symbol"]), int(tr["sgn"]))
        o_ts = int(tr["open_ts"])
        prev_ex_ts = active_exit_by_key.get(key)
        if prev_ex_ts is not None and o_ts < prev_ex_ts:
            n_dropped += 1
            continue
        ex_dict = tr["exits"].get(exit_key) or tr["exits"]["wide_trail_3p"]
        ex_ts = int(ex_dict.get("exit_ts", int(tr["close_ts"])))
        active_exit_by_key[key] = max(ex_ts, int(tr["close_ts"]))
        kept.append(dict(tr))
    kept.sort(key=lambda t: (int(t["close_ts"]), str(t["symbol"]), int(t["bar_idx"])))
    return kept, n_dropped


def _compute_causal_quantile_wide_distances(
    X18: np.ndarray,
    A18: np.ndarray,
    close_ts: np.ndarray,
) -> np.ndarray:
    """Compute strictly causal expanding empirical-quantile 18D L1 distance matrix `(N_sig, K_anchors)` (P-08 + P-09).

    For every signal `i` closing at timestamp `t_i`, both `X18[i, j]` and every anchor `A18[k, j]` are
    mapped to symmetric mid-ranks strictly against the causal historical prefix `{m : close_ts[m] <= t_i}`
    using an O((N + N*K) log N) Fenwick tree. Mutating ANY bar with `close_ts > t_i` changes signal `i`'s
    distances by EXACTLY `0.0`.
    """
    n_sig, n_dim = X18.shape
    k_anc = A18.shape[0]
    if n_sig == 0 or k_anc == 0:
        return np.zeros((n_sig, k_anc), dtype=np.float64)

    order = np.argsort(close_ts, kind="mergesort")
    sorted_ts = close_ts[order]
    groups: list[np.ndarray] = []
    pos = 0
    while pos < n_sig:
        t_cur = int(sorted_ts[pos])
        end = pos + 1
        while end < n_sig and int(sorted_ts[end]) == t_cur:
            end += 1
        groups.append(order[pos:end])
        pos = end

    d_accum = np.zeros((n_sig, k_anc), dtype=np.float64)
    for j in range(n_dim):
        x_col = X18[:, j]
        a_col = A18[:, j]
        uniq_vals = np.unique(np.concatenate([x_col, a_col]))
        m_uniq = int(uniq_vals.size)
        x_ranks = np.searchsorted(uniq_vals, x_col).astype(np.int64) + 1
        a_ranks = np.searchsorted(uniq_vals, a_col).astype(np.int64) + 1

        bit = [0] * (m_uniq + 2)

        def _bit_add(idx_r: int) -> None:
            k_b = idx_r
            while k_b <= m_uniq:
                bit[k_b] += 1
                k_b += k_b & -k_b

        def _bit_sum(idx_r: int) -> int:
            s_b = 0
            k_b = idx_r
            while k_b > 0:
                s_b += bit[k_b]
                k_b -= k_b & -k_b
            return s_b

        total_seen = 0
        for grp in groups:
            for idx_i in grp.tolist():
                _bit_add(int(x_ranks[idx_i]))
                total_seen += 1
            inv_tot = 1.0 / float(max(total_seen, 1))
            u_a_t = np.empty(k_anc, dtype=np.float64)
            for k_a in range(k_anc):
                ra = int(a_ranks[k_a])
                u_a_t[k_a] = 0.5 * float(_bit_sum(ra - 1) + _bit_sum(ra)) * inv_tot
            for idx_i in grp.tolist():
                rx = int(x_ranks[idx_i])
                ux = 0.5 * float(_bit_sum(rx - 1) + _bit_sum(rx)) * inv_tot
                d_accum[idx_i, :] += np.abs(ux - u_a_t)

    return d_accum / float(n_dim)


def _compute_constitutional_7_metrics(
    trades: Sequence[Mapping[str, Any]],
    exec_exits: Sequence[Mapping[str, Any]],
    *,
    n_raw_signals: int | None = None,
    n_overlap_dropped: int = 0,
    baseline_net_2t_r: float | None = None,
) -> dict[str, Any]:
    """Compute all 7 mandatory Constitutional backtest metrics (`AGENTS.md`, audit P-13)."""
    n = len(trades)
    raw_cnt = int(n_raw_signals) if n_raw_signals is not None else n
    if n == 0:
        return {
            "n_trades": 0,
            "n_raw_signals": raw_cnt,
            "n_overlap_dropped": int(n_overlap_dropped),
            "net_0t_r": 0.0,
            "net_1t_r": 0.0,
            "net_2t_r": 0.0,
            "mean_1t_r": 0.0,
            "mean_2t_r": 0.0,
            "win_rate_2t": 0.0,
            "max_dd_2t_r": 0.0,
            "mar_r": 0.0,
            "max_dd_duration_trades": 0,
            "max_dd_duration_days": 0.0,
            "net_2t_r_ex_top5pct": 0.0,
            "winsorized_95_2t_r": 0.0,
            "true_sl_count": 0,
            "true_sl_rate": 0.0,
            "avg_sl_slippage_r": 0.0,
            "avg_sl_realized_2t_r": 0.0,
            "by_symbol_tf": {},
            "by_symbol": {},
            "net_2t_r_ex_top2_symbols": 0.0,
            "symbol_median_net_2t_r": 0.0,
            "constitutional_15_symbol_median_net_2t_r": 0.0,
            "by_year_net_2t_r": {},
            "delta_vs_baseline_net_2t_r": (0.0 if baseline_net_2t_r is None else round(-float(baseline_net_2t_r), 4)),
        }

    r0 = np.array([float(ex["net_0t_r"]) for ex in exec_exits], dtype=np.float64)
    r1 = np.array([float(ex["net_1t_r"]) for ex in exec_exits], dtype=np.float64)
    r2 = np.array([float(ex["net_2t_r"]) for ex in exec_exits], dtype=np.float64)
    raw0 = np.array([float(ex.get("raw_0t_r", ex["net_0t_r"])) for ex in exec_exits], dtype=np.float64)
    close_ts = np.array([int(ex.get("exit_ts", tr["close_ts"])) for tr, ex in zip(trades, exec_exits)], dtype=np.int64)

    net0 = float(np.sum(r0))
    net1 = float(np.sum(r1))
    net2 = float(np.sum(r2))
    win_rate = float(np.mean(r2 > 0.0))

    eq = np.cumsum(r2, dtype=np.float64)
    peak_val = 0.0
    peak_trade_idx = -1
    peak_ts = int(trades[0]["open_ts"])
    max_dd = 0.0
    max_dd_dur_trades = 0
    max_dd_dur_sec = 0
    for i in range(n):
        v = float(eq[i])
        t_i = int(close_ts[i])
        if v >= peak_val - 1e-12:
            peak_val = v
            peak_trade_idx = i
            peak_ts = t_i
        else:
            dd = peak_val - v
            if dd > max_dd:
                max_dd = dd
            dur_tr = i - peak_trade_idx
            if dur_tr > max_dd_dur_trades:
                max_dd_dur_trades = dur_tr
            dur_sec = max(0, t_i - peak_ts)
            if dur_sec > max_dd_dur_sec:
                max_dd_dur_sec = dur_sec
    mar_r = round(net2 / max_dd, 4) if max_dd > 1e-9 else (round(net2, 4) if net2 > 0.0 else 0.0)
    max_dd_dur_days = round(float(max_dd_dur_sec) / 86400.0, 2)

    top5_k = max(1, int(np.ceil(0.05 * n)))
    r2_sorted = np.sort(r2)
    ex_top5_net = float(np.sum(r2_sorted[:-top5_k])) if top5_k < n else 0.0
    win95 = float(compute_winsorized_top_pct_net_r(r2, top_pct=0.05, cap_r=1.90))

    sl_indices = [i for i, ex in enumerate(exec_exits) if str(ex.get("exit_reason")) == "sl"]
    true_sl_cnt = len(sl_indices)
    true_sl_rate = float(true_sl_cnt) / float(n)
    if sl_indices:
        sl_overruns = [max(0.0, -1.0 - float(raw0[i])) for i in sl_indices]
        avg_sl_slip = float(np.mean(sl_overruns))
        avg_sl_2t = float(np.mean([float(r2[i]) for i in sl_indices]))
    else:
        avg_sl_slip = 0.0
        avg_sl_2t = 0.0

    by_sym_tf_acc: dict[str, list[tuple[float, float]]] = {}
    by_sym_acc: dict[str, list[tuple[float, float]]] = {}
    by_year_acc: dict[str, float] = {}
    for tr, v1, v2 in zip(trades, r1.tolist(), r2.tolist()):
        sym = str(tr["symbol"])
        tf = str(tr["timeframe"])
        yr_s = str(int(tr["year"]))
        by_sym_tf_acc.setdefault(f"{sym}|{tf}", []).append((v1, v2))
        by_sym_acc.setdefault(sym, []).append((v1, v2))
        by_year_acc[yr_s] = by_year_acc.get(yr_s, 0.0) + v2

    by_symbol_tf = {
        k: {
            "n_trades": len(vals),
            "net_1t_r": round(float(sum(x[0] for x in vals)), 4),
            "net_2t_r": round(float(sum(x[1] for x in vals)), 4),
            "win_rate_2t": round(float(sum(1 for x in vals if x[1] > 0.0) / len(vals)), 4),
        }
        for k, vals in sorted(by_sym_tf_acc.items())
    }
    by_symbol = {
        sym: {
            "n_trades": len(vals),
            "net_1t_r": round(float(sum(x[0] for x in vals)), 4),
            "net_2t_r": round(float(sum(x[1] for x in vals)), 4),
        }
        for sym, vals in sorted(by_sym_acc.items())
    }
    sym_nets = sorted((v["net_2t_r"] for v in by_symbol.values()), reverse=True)
    net_ex_top2_syms = float(sum(sym_nets[2:])) if len(sym_nets) > 2 else 0.0
    sym_median = float(np.median(sym_nets)) if sym_nets else 0.0
    const15_vals = [float(by_symbol[s]["net_2t_r"]) if s in by_symbol else 0.0 for s in CONSTITUTIONAL_ALL_15]
    const15_median = float(np.median(const15_vals)) if const15_vals else 0.0

    return {
        "n_trades": n,
        "n_raw_signals": raw_cnt,
        "n_overlap_dropped": int(n_overlap_dropped),
        "net_0t_r": round(net0, 4),
        "net_1t_r": round(net1, 4),
        "net_2t_r": round(net2, 4),
        "mean_1t_r": round(net1 / float(n), 4),
        "mean_2t_r": round(net2 / float(n), 4),
        "win_rate_2t": round(win_rate, 4),
        "max_dd_2t_r": round(max_dd, 4),
        "mar_r": mar_r,
        "max_dd_duration_trades": int(max_dd_dur_trades),
        "max_dd_duration_days": max_dd_dur_days,
        "net_2t_r_ex_top5pct": round(ex_top5_net, 4),
        "winsorized_95_2t_r": round(win95, 4),
        "true_sl_count": int(true_sl_cnt),
        "true_sl_rate": round(true_sl_rate, 4),
        "avg_sl_slippage_r": round(avg_sl_slip, 4),
        "avg_sl_realized_2t_r": round(avg_sl_2t, 4),
        "by_symbol_tf": by_symbol_tf,
        "by_symbol": by_symbol,
        "net_2t_r_ex_top2_symbols": round(net_ex_top2_syms, 4),
        "symbol_median_net_2t_r": round(sym_median, 4),
        "constitutional_15_symbol_median_net_2t_r": round(const15_median, 4),
        "by_year_net_2t_r": {k: round(v, 4) for k, v in sorted(by_year_acc.items())},
        "delta_vs_baseline_net_2t_r": (
            0.0 if baseline_net_2t_r is None else round(net2 - float(baseline_net_2t_r), 4)
        ),
    }


INTRADAY_TF_LADDER: tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m")


def _norm_tf_tier(tf: str) -> str:
    s = str(tf or "").strip()
    if s.startswith("s") and s[1:] in ("30m", "60m", "120m", "240m"):
        return s[1:]
    rev = {"M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "60m", "H4": "240m", "D1": "1d", "1D": "1d"}
    return rev.get(s, s.lower())


def resolve_same_tier_timeframes(
    seed_timeframes: Sequence[str | None],
    *,
    all_timeframes: bool = False,
) -> tuple[str, ...] | None:
    """Resolve default Stage 1 same-tier timeframe filter (seed TFs +/- 1 adjacent intraday tier; `1d` isolated).

    Returns `None` (no TF restriction) when `all_timeframes=True` or when no explicit seed timeframes exist.
    """
    if all_timeframes:
        return None
    normed = [_norm_tf_tier(tf) for tf in seed_timeframes if str(tf or "").strip()]
    if not normed:
        return None
    allowed: set[str] = set()
    for tf in normed:
        if tf == "1d":
            allowed.add("1d")
        elif tf in INTRADAY_TF_LADDER:
            idx = INTRADAY_TF_LADDER.index(tf)
            for j in range(max(0, idx - 1), min(len(INTRADAY_TF_LADDER), idx + 2)):
                allowed.add(INTRADAY_TF_LADDER[j])
        else:
            allowed.add(tf)
    ordered = [t for t in INTRADAY_TF_LADDER if t in allowed]
    if "1d" in allowed:
        ordered.append("1d")
    for t in sorted(allowed):
        if t not in ordered:
            ordered.append(t)
    return tuple(ordered)


def select_per_anchor_quota_round_robin(
    scored_items: Sequence[Any],
    anchor_ids: Sequence[str],
    sample_size: int,
    *,
    anchor_key_fn: Callable[[Any], str],
    sort_key_fn: Callable[[Any], Any],
) -> list[Any]:
    """Per-Anchor Quota Round-Robin Top-K selector preventing a common sub-state anchor from crowding out rare ones.

    Guarantees `min_quota = max(1, sample_size // (2 * len(unique_anchors)))` closest non-overlapping cards
    per anchor (when available), then fills remaining seats by global ascending `sort_key_fn`.
    """
    k_take = max(0, int(sample_size))
    if k_take == 0 or not scored_items:
        return []
    ordered_all = sorted(scored_items, key=sort_key_fn)
    unique_anchors = list(dict.fromkeys(str(a) for a in anchor_ids if str(a)))
    if len(unique_anchors) <= 1:
        return ordered_all[:k_take]

    min_quota = max(1, k_take // (2 * len(unique_anchors)))
    buckets: dict[str, list[int]] = {aid: [] for aid in unique_anchors}
    for idx_i, item in enumerate(ordered_all):
        aid = str(anchor_key_fn(item))
        if aid in buckets:
            buckets[aid].append(idx_i)

    chosen_idx: list[int] = []
    chosen_set: set[int] = set()
    ptr: dict[str, int] = {aid: 0 for aid in unique_anchors}

    # Phase 1: Round-robin quota allocation across all input golden anchors
    for _round in range(min_quota):
        for aid in unique_anchors:
            if len(chosen_idx) >= k_take:
                break
            b_list = buckets[aid]
            p = ptr[aid]
            while p < len(b_list) and b_list[p] in chosen_set:
                p += 1
            if p < len(b_list):
                pick = b_list[p]
                chosen_idx.append(pick)
                chosen_set.add(pick)
                ptr[aid] = p + 1
            else:
                ptr[aid] = p
        if len(chosen_idx) >= k_take:
            break

    # Phase 2: Fill remaining seats by global ascending d_final
    for idx_i in range(len(ordered_all)):
        if len(chosen_idx) >= k_take:
            break
        if idx_i not in chosen_set:
            chosen_idx.append(idx_i)
            chosen_set.add(idx_i)

    selected = [ordered_all[i] for i in chosen_idx]
    selected.sort(key=sort_key_fn)
    return selected


def _resolve_golden_anchor_representations(
    anchor_seeds: Sequence[str | Path | Mapping[str, Any]],
    *,
    fms: tuple[int, int, int],
    mounted_fsm_ids: Sequence[str],
    domestic_archive: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str | None = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    samples_root: Path | str = "strategy-research-v2",
    allow_post_2024_anchors: bool = False,
) -> list[dict[str, Any]]:
    """Load & causally featurize Golden Anchor seeds (`18D + 84D K-MA + phase invariants + mounted FSMs`), stripping all outcomes.

    P-09 HARD LOCK: Post-2024 (`>= 2025-01-01`) live cards are permitted ONLY when `allow_post_2024_anchors=True`
    (Stage 1 zero-PnL visual pattern retrieval); Stage 2 distillation MUST pass `allow_post_2024_anchors=False`
    so post-2024 outcomes/cards never enter the L2 `100% Anchor Must-Pass` lock.
    """
    from .sample_loader import _parse_direction, audit_sample_anchor, strip_forbidden_outcome_fields
    from .seed_fast_query import _load_sample_and_cache_from_json, _normalize_external_sample_doc, _slice_cache_prefix
    from .wide_context_features import (
        compute_phase_invariants,
        compute_process_trajectory_84d,
        summarize_trajectory_derivatives,
    )

    resolved: list[dict[str, Any]] = []
    for item in anchor_seeds:
        if isinstance(item, Mapping):
            clean_doc = _normalize_external_sample_doc(strip_forbidden_outcome_fields(item))
            if "cache" in item and isinstance(item["cache"], SeriesFeatureCache):
                seed_cache = item["cache"]
            else:
                if not clean_doc.get("bars"):
                    raise ValueError("Mapping anchor_seed must include 'bars' or preloaded 'cache'.")
                bs = clean_doc["bars"]
                ots = np.array([int(b["time"]) for b in bs], dtype=np.int64)
                step = int(np.median(np.diff(ots))) if len(ots) > 1 else 1800
                seed_cache = SeriesFeatureCache.from_arrays(
                    open_ts=ots,
                    close_ts=ots + step,
                    open_p=np.array([float(b["open"]) for b in bs], dtype=np.float64),
                    high_p=np.array([float(b["high"]) for b in bs], dtype=np.float64),
                    low_p=np.array([float(b["low"]) for b in bs], dtype=np.float64),
                    close_p=np.array([float(b["close"]) for b in bs], dtype=np.float64),
                    symbol=str(clean_doc.get("symbol") or ""),
                    timeframe=str(clean_doc.get("timeframe") or ""),
                )
            ov = item.get("anchor_override")
        else:
            raw_tok = str(item).strip()
            ov = None
            if "@" in raw_tok and not Path(raw_tok).exists():
                raw_tok, ov = raw_tok.rsplit("@", 1)
                if ov.isdigit():
                    ov = int(ov)
            clean_doc, seed_cache = _load_sample_and_cache_from_json(
                raw_tok,
                domestic_archive=domestic_archive,
                mt4_sqlite=mt4_sqlite,
                samples_root=samples_root,
            )

        sgn = _parse_direction(clean_doc.get("direction"))
        if sgn not in (-1, 1):
            raise ValueError(f"Golden anchor '{clean_doc.get('id')}' missing valid direction (+1/-1).")
        is_mt4 = str(clean_doc.get("market", "")).strip().lower() == "mt4" or str(clean_doc.get("contract_id") or "").lower().startswith("mt4:")
        aud = audit_sample_anchor(clean_doc, seed_cache, sgn, fms=fms, anchor_override=ov, is_mt4=is_mt4)
        idx = int(aud.confirmed_idx)  # type: ignore[arg-type]
        anchor_close_ts = int(seed_cache.close_ts[idx])
        cutoff_anc = int(MT4_2025_START_BEIJING_SERVER_TS if is_mt4 else DESIGN_2025_START_TS)
        is_post_2024 = bool(anchor_close_ts >= 1_000_000_000 and anchor_close_ts >= cutoff_anc)
        if is_post_2024 and not allow_post_2024_anchors:
            raise LeakageGuardError(
                f"Post-2024 golden anchor '{clean_doc.get('id') or aud.sample_id}' "
                f"(close_ts={anchor_close_ts} >= {cutoff_anc}) is forbidden in Stage 2 (P-09 Split v2 lock); "
                "use >=2025 live cards strictly for Stage 1 visual pattern search only."
            )

        sc_causal = _slice_cache_prefix(seed_cache, idx + 1)
        f18 = compute_wide_context_18d(sc_causal, idx, sgn, fms)
        t84 = compute_process_trajectory_84d(sc_causal, idx, sgn, fms)
        phase_inv = compute_phase_invariants(sc_causal, idx, sgn, fms)
        derivs = summarize_trajectory_derivatives(t84)
        cusum_val = float(compute_cusum_breakout_surge(sc_causal, idx, sgn, fms))
        fsm_vals = np.array(
            [float(FSM_FEATURE_REGISTRY[fid].extract_fn(sc_causal, [(idx, sgn)], fms)[0]) for fid in mounted_fsm_ids],
            dtype=np.float64,
        )
        feat_base22 = np.concatenate(
            [
                np.asarray(f18, dtype=np.float64),
                np.array(
                    [
                        derivs["traj_cohesion_duration"],
                        derivs["traj_slope_smoothness"],
                        derivs["traj_slow_adherence"],
                        cusum_val,
                    ],
                    dtype=np.float64,
                ),
            ]
        )
        feat_full = np.concatenate([feat_base22, fsm_vals]) if fsm_vals.size > 0 else feat_base22
        resolved.append(
            {
                "anchor_id": str(clean_doc.get("id") or aud.sample_id),
                "symbol": str(clean_doc.get("symbol") or seed_cache.symbol),
                "timeframe": str(clean_doc.get("timeframe") or seed_cache.timeframe),
                "sgn": int(sgn),
                "anchor_idx": idx,
                "t_star": int(seed_cache.open_ts[idx]),
                "anchor_close_ts": anchor_close_ts,
                "anchor_mode": str(aud.anchor_mode),
                "is_mt4": bool(is_mt4),
                "is_post_2024": is_post_2024,
                "fms": list(fms),
                "features_18": np.asarray(f18, dtype=np.float64),
                "trajectory_84": np.asarray(t84, dtype=np.float64),
                "phase_invariants": phase_inv,
                "fsm_vec": fsm_vals,
                "features_base22": feat_base22,
                "features_full": feat_full,
                "doc": clean_doc,
                "cache": seed_cache,
            }
        )
    return resolved


def _anchor_coordinates(anchors):
    """Stable identity of each reviewed signal bar, independent of cache offsets."""
    return [dict(anchor_id=a["anchor_id"], symbol=a["symbol"], timeframe=a["timeframe"],
                 contract_id=a["doc"].get("contract_id"), is_mt4=a["is_mt4"], direction=a["sgn"],
                 open_ts=a["t_star"], close_ts=a["anchor_close_ts"]) for a in anchors]


def generate_native_stage1_alignment_queue(
    *,
    task_id: str,
    base_table: Any,
    strategy_id_or_path: str | Path | None = None,
    signal_fn: SignalCallback | None = None,
    queues_dir: Path | str | None = None,
    sample_size: int = 20,
    noise_sample_size: int = 10,
    fms: tuple[int, int, int] = (10, 20, 35),
    sampling_mode: str = "chronological",
    anchor_seeds: Sequence[str | Path | Mapping[str, Any]] | None = None,
    fsm_preset: str = "auto_positive",
    mount_regimes: Sequence[str] | str | None = None,
    domestic_archive: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str | None = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    samples_root: Path | str = "strategy-research-v2",
    fms_explicit: bool = True,
    force_fms: bool = False,
    allow_zero_fsm: bool = False,
    allow_low_seed_coverage: bool = False,
    all_timeframes: bool = False,
    allowed_timeframes: Sequence[str] | None = None,
    out_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Channel A Stage 1: Deterministic outcome-independent native signal queue (physically ZERO PnL).

    - Without `anchor_seeds`: deterministic chronological sampling across `<= 2024-12-31` native signals.
    - With `anchor_seeds` (`S_gold`): executes G1~G4 Pre-flight Hard Locks, builds zero-magic-number
      Seed Cluster Phase Envelope (`M >= 3`), auto-mounts Top-4 positive frozen FSMs (`>= 50%` positive),
      and evaluates 100% of causal non-overlapping native signals on the 84D (`7x12`) K-MA dual-scale
      trajectory with trajectory-dominant scoring (`65/20/15`, or `65:20` when the anchor set has no
      positive FSM locks). Only pairs passing the shared true-twin gates enter the queue quota.
    """
    from .live_bar_window_scanner import WAVE_HYSTERESIS_MARGIN, _confirmed_representatives, _default_true_twin_cap, _score_true_twin_pairs
    from .seed_fast_query import run_preflight_gates, write_preflight_diagnosis_json
    from .wide_context_features import (
        build_seed_phase_envelope,
        check_phase_envelope_pass,
        compute_phase_invariants,
        compute_process_trajectory_84d,
        process_trajectory_distance_batch,
        resolve_trajectory_window_bars,
    )

    adapter = resolve_strategy_adapter(strategy_id_or_path, signal_fn=signal_fn, fms=fms)
    has_anchors = bool(anchor_seeds and len(anchor_seeds) > 0)
    precomp_probe_pair: tuple[list[dict[str, Any]], dict[str, list[float]]] | None = None
    seed_phase_envelope: dict[str, Any] = build_seed_phase_envelope([])

    if has_anchors:
        golden_anchors = _resolve_golden_anchor_representations(
            anchor_seeds,  # type: ignore[arg-type]
            fms=fms,
            mounted_fsm_ids=(),
            domestic_archive=domestic_archive,
            mt4_sqlite=mt4_sqlite,
            samples_root=samples_root,
            allow_post_2024_anchors=True,  # Stage 1 is strictly zero-PnL visual pattern lookup
        )
        if mount_regimes is None and str(fsm_preset) == "auto_positive":
            mounted_fsms, probe_rows, probe_mat = auto_select_positive_fsm_ids(
                golden_anchors, fms, max_mounted=4, min_pos_rate=0.50
            )
            fsm_mount_mode = "auto_positive"
        else:
            mounted_fsms = resolve_mounted_fsm_ids(
                fsm_preset=fsm_preset,
                mount_regimes=mount_regimes,
                resolved_strategy_path=adapter.resolved_path,
            )
            probe_rows, probe_mat = probe_all_fsms_on_anchors(golden_anchors, fms)
            fsm_mount_mode = "explicit" if mount_regimes is not None else str(fsm_preset)
        precomp_probe_pair = (probe_rows, probe_mat)
        for idx_g, ga in enumerate(golden_anchors):
            f_vec = np.array([float(probe_mat[fid][idx_g]) for fid in mounted_fsms], dtype=np.float64)
            ga["fsm_vec"] = f_vec
            base22 = np.asarray(ga["features_base22"], dtype=np.float64)
            ga["features_full"] = np.concatenate([base22, f_vec]) if f_vec.size > 0 else base22
        seed_phase_envelope = build_seed_phase_envelope([ga["phase_invariants"] for ga in golden_anchors])
    else:
        golden_anchors = []
        mounted_fsms = resolve_mounted_fsm_ids(
            fsm_preset=fsm_preset,
            mount_regimes=mount_regimes,
            resolved_strategy_path=adapter.resolved_path,
        )
        fsm_mount_mode = "explicit" if mount_regimes is not None else str(fsm_preset)

    eff_allowed_tfs: tuple[str, ...] | None = None
    if allowed_timeframes is not None:
        eff_allowed_tfs = tuple(_norm_tf_tier(t) for t in allowed_timeframes if str(t).strip())
    elif has_anchors:
        eff_allowed_tfs = resolve_same_tier_timeframes(
            [str(a.get("timeframe") or "") for a in golden_anchors],
            all_timeframes=all_timeframes,
        )

    preflight_diagnosis: dict[str, Any] | None = None
    preflight_path: Path | None = None
    g4_warning_flag = False
    g4_warning_msg = ""
    if has_anchors:
        preflight_diagnosis = run_preflight_gates(
            task_id=task_id,
            channel="distill_strategy",
            anchors=golden_anchors,
            locked_fms=fms,
            fms_explicit=fms_explicit,
            force_fms=force_fms,
            mounted_fsms=mounted_fsms,
            allow_zero_fsm=allow_zero_fsm,
            allowed_timeframes=eff_allowed_tfs,
            all_timeframes=all_timeframes,
            strategy_adapter=adapter,
            allow_low_seed_coverage=allow_low_seed_coverage,
            fsm_mount_mode=fsm_mount_mode,
            seed_phase_envelope=seed_phase_envelope,
            all_fsms_probe_precomputed=precomp_probe_pair,
        )
        g4_info = (preflight_diagnosis.get("gates") or {}).get("G4_strategy_pool_coverage") or {}
        g4_warning_flag = bool(g4_info.get("warning_exempted", False))
        g4_warning_msg = str(g4_info.get("warning_message") or "")
        preflight_path = write_preflight_diagnosis_json(
            preflight_diagnosis,
            task_id=task_id,
            queues_dir=queues_dir,
            out_dir=out_dir,
        )

    # Allow index/MT4 in Stage 1 when golden anchors are used so 100% of Workbench cards open cleanly (Iron Rule 11).
    # Retain full pre-filter validated lookup pool (all timeframes + <=2024 futures_index) for multi-TF regime gates.
    all_dom_entries, excluded_syms, _ = _iter_validated_domestic_entries(
        base_table, allow_index_for_stage1=True
    )
    valid_entries = (
        list(all_dom_entries)
        if has_anchors
        else [e for e in all_dom_entries if str(e.source_kind) != "futures_index"]
    )
    multitf_lookup_entries = list(all_dom_entries)
    if has_anchors:
        for ent in base_table.entries:
            if str(ent.market).lower() == "mt4" or str(ent.source_kind).lower() == "mt4":
                valid_entries.append(ent)
                multitf_lookup_entries.append(ent)
    if eff_allowed_tfs is not None:
        tf_set = set(eff_allowed_tfs)
        valid_entries = [e for e in valid_entries if _norm_tf_tier(str(e.timeframe)) in tf_set]

    win_bars = int(resolve_trajectory_window_bars(fms))
    hl_mas = sorted({3, 5, 10, 20, 35, 50, 60, int(fms[0]), int(fms[1]), int(fms[2])}) if has_anchors else [int(x) for x in fms]
    env_active = bool(has_anchors and seed_phase_envelope.get("active", False))

    # Collect native signals strictly without reading any post-signal bars or PnL!
    raw_signals: list[dict[str, Any]] = []
    raw_entry_indices = []
    raw_reps: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    n_native_total_pre_env = 0
    scan_close_ts: list[int] = []

    for entry_idx, ent in enumerate(valid_entries):
        cache = ent.cache
        is_mt4 = str(ent.market).lower() == "mt4" or str(ent.source_kind).lower() == "mt4"
        norm_sym = str(ent.symbol).upper() if is_mt4 else _normalize_domestic_sym(ent.symbol)
        # Preserve exact scored contract identity without rewriting real single contracts to index.
        _raw_cid = str(ent.contract_id)
        _bare_cid = _raw_cid.removeprefix("tianqin:").removeprefix("mt4:")
        if is_mt4:
            wb_sym = norm_sym
            wb_cid = _raw_cid if _raw_cid.startswith("mt4:") else f"mt4:{_bare_cid}"
        elif _bare_cid.startswith("KQ.i@"):
            wb_sym = _bare_cid
            wb_cid = f"tianqin:{_bare_cid}"
        else:
            wb_sym = _bare_cid if str(ent.symbol).startswith("KQ.i@") else norm_sym
            wb_cid = _raw_cid if _raw_cid.startswith("tianqin:") else f"tianqin:{_bare_cid}"
        if adapter.emit_signals_multitf is not None and adapter.has_regime_gate:
            bars_by_tf_s1 = _build_causal_multitf_bars_map(
                multitf_lookup_entries, ent, norm_sym, _cache_to_bar_dicts(cache)
            )
            emitted = adapter.emit_signals_multitf(norm_sym, str(ent.timeframe), cache, bars_by_tf_s1)
        else:
            emitted = adapter.emit_signals(norm_sym, str(ent.timeframe), cache)
        emitted = _filter_warmup_emitted(
            emitted,
            cache,
            dominant_start_ts=getattr(ent, "dominant_start_ts", None),
            dominant_end_excl=getattr(ent, "dominant_end_excl", None),
        )
        kept_bar_sigs: list[tuple[int, int]] = []
        for bar_idx, sgn, _sl_p in emitted:
            if bar_idx < 0 or bar_idx >= cache.n:
                continue
            close_ts_i = int(cache.close_ts[bar_idx])
            cutoff = int(MT4_2025_START_BEIJING_SERVER_TS) if is_mt4 else int(DESIGN_2025_START_TS)
            if close_ts_i >= cutoff:
                raise LeakageGuardError(
                    f"Post-2024 native signal blocked: {norm_sym} {ent.timeframe} close_ts={close_ts_i}"
                )
            if has_anchors and bar_idx < max(65, win_bars + 5):
                continue
            kept_bar_sigs.append((int(bar_idx), int(sgn)))

        if not kept_bar_sigs:
            continue

        fsm_mat = (
            np.column_stack(
                [FSM_FEATURE_REGISTRY[fid].extract_fn(cache, kept_bar_sigs, fms) for fid in mounted_fsms]
            )
            if (has_anchors and mounted_fsms)
            else np.zeros((len(kept_bar_sigs), 0), dtype=np.float64)
        )

        for loc_i, (bar_idx, sgn) in enumerate(kept_bar_sigs):
            n_native_total_pre_env += 1
            if has_anchors:
                if env_active:
                    scan_close_ts.append(int(cache.close_ts[bar_idx]))
                    pinv = compute_phase_invariants(cache, bar_idx, sgn, fms)
                    if not check_phase_envelope_pass(pinv, seed_phase_envelope):
                        continue
                f18 = compute_wide_context_18d(cache, bar_idx, sgn, fms)
                t84 = compute_process_trajectory_84d(cache, bar_idx, sgn, fms)
                if not (np.all(np.isfinite(f18)) and np.all(np.isfinite(t84))):
                    continue
                raw_entry_indices.append(entry_idx)
                raw_reps.append((f18, t84, fsm_mat[loc_i]))
            open_ts_i = int(cache.open_ts[bar_idx])
            close_ts_i = int(cache.close_ts[bar_idx])
            hl_start_idx = max(0, bar_idx - win_bars) if has_anchors else max(0, bar_idx - win_bars + 1)
            scoring_span = int(bar_idx - hl_start_idx + 1)
            fms_list = [int(x) for x in fms]
            entry_px = round(float(cache.c0 + cache.c_rel[bar_idx]), 6)
            sig_id = _make_native_signal_id(adapter.strategy_id, norm_sym, str(ent.timeframe), open_ts_i, sgn)
            raw_signals.append(
                {
                    "signal_id": sig_id,
                    "symbol": wb_sym,
                    "contract_id": wb_cid,
                    "source_contract_id": _raw_cid,
                    "scoring_contract_id": _raw_cid,
                    "candidate_uid": f"{task_id}:{_raw_cid}:{ent.timeframe}:{close_ts_i}",
                    "run_id": str(task_id),
                    "scoring_window_start_ts": int(cache.open_ts[hl_start_idx]),
                    "scoring_decision_ts": close_ts_i,
                    "scoring_span_bars": scoring_span,
                    "active_ma_periods": fms_list,
                    "role_assignment": {"trigger": fms_list[:1], "context": fms_list[1:]},
                    "name": wb_sym,
                    "timeframe": str(ent.timeframe),
                    "tf_seconds": int(cache.tf_seconds) if int(cache.tf_seconds) > 0 else _tf_to_seconds_approx(str(ent.timeframe)),
                    "micro_tf": str(ent.timeframe),
                    "macro_tf": str(ent.timeframe),
                    "signal_time": open_ts_i,
                    "entry_price": entry_px,
                    "anchor_t_star": open_ts_i,
                    "anchor_t_star_close": close_ts_i,
                    "bar_idx": int(bar_idx),
                    "highlight_window_start_ts": int(cache.open_ts[hl_start_idx]),
                    "highlight_window_end_ts": open_ts_i,
                    "highlight_window_bars": scoring_span,
                    "direction": "long" if int(sgn) > 0 else "short",
                    "market": "mt4" if is_mt4 else "domestic",
                    "pair_role": f"原生信号 | {adapter.strategy_id} | 时间序抽样",
                    "highlight_mas": {"micro": hl_mas},
                    "strategy_id": adapter.strategy_id,
                    "geometry_metrics": {
                        "bar_idx": int(bar_idx),
                        "sampling_mode": "golden_anchor_frozen_space" if has_anchors else str(sampling_mode),
                    },
                }
            )

    noise_queue_path: Path | None = None
    noise_sampled: list[dict[str, Any]] = []

    if has_anchors and raw_signals:
        use_uniform_weights = len(golden_anchors) < MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS
        weight_mode = "trajectory_dominant_kma84_pos_fsm" if use_uniform_weights else "trajectory_dominant_kma84_pos_fsm_ge30"

        X18 = np.vstack([r[0] for r in raw_reps])
        T84 = np.vstack([r[1] for r in raw_reps])
        N_sig = X18.shape[0]
        A18 = np.vstack([a["features_18"] for a in golden_anchors])
        A84 = np.vstack([a["trajectory_84"] for a in golden_anchors])
        K_anc = A18.shape[0]
        sig_close_ts = np.array([int(s["anchor_t_star_close"]) for s in raw_signals], dtype=np.int64)

        d_traj_mat, d_shape_mat, d_rhythm_mat = process_trajectory_distance_batch(T84, A84)

        if mounted_fsms:
            F_X = np.vstack([r[2] for r in raw_reps])
            F_A = np.vstack([a["fsm_vec"] for a in golden_anchors])
        else:
            F_X = np.zeros((N_sig, 0), dtype=np.float64)
            F_A = np.zeros((K_anc, 0), dtype=np.float64)

        d_wide_ev = _compute_causal_quantile_wide_distances(X18, A18, sig_close_ts)
        k_take = max(1, int(sample_size))
        d_final_ev, d_fsm_ev, gate_ok = _score_true_twin_pairs(
            sig_close_ts, np.asarray(scan_close_ts, dtype=np.int64), sig_close_ts,
            T84, A84, (d_traj_mat, d_shape_mat, d_rhythm_mat), d_wide_ev,
            F_X, F_A, k_take, envelope_active=env_active, elastic=True,
        )
        distance_cap = _default_true_twin_cap(F_A)
        near_distances = np.where(gate_ok, d_final_ev, np.inf)
        best_k_ev = np.argmin(near_distances, axis=1)
        best_distance = near_distances[np.arange(N_sig), best_k_ev]
        scored_top: list[tuple[float, float, float, float, float, float, int, str]] = []
        confirmed = _confirmed_representatives(valid_entries, (
            (i, raw_entry_indices[i], sig_close_ts[i], raw_signals[i]["direction"],
             d_final_ev[i, kb], d_traj_mat[i, kb])
            for i, kb in enumerate(best_k_ev) if best_distance[i] <= distance_cap
        ), 12, max_wave_bars=max(36, 3 * int(fms[0])), grace_rows=(
            (raw_entry_indices[i], sig_close_ts[i], raw_signals[i]["direction"])
            for i in np.flatnonzero((best_distance > distance_cap)
                                    & (best_distance <= distance_cap + WAVE_HYSTERESIS_MARGIN))
        ))
        for orig_i, confirmation in confirmed.items():
            ev_pos = orig_i
            kb = int(best_k_ev[ev_pos])
            raw_signals[orig_i]["representative_confirmed_at"] = confirmation.confirmed_at
            raw_signals[orig_i]["wave_first_eligible_ts"] = confirmation.wave_first_eligible_ts
            raw_signals[orig_i]["wave_span_bars"] = confirmation.wave_span_bars
            scored_top.append(
                (
                    float(d_final_ev[ev_pos, kb]),
                    float(d_traj_mat[ev_pos, kb]),
                    float(d_shape_mat[ev_pos, kb]),
                    float(d_rhythm_mat[ev_pos, kb]),
                    float(d_wide_ev[ev_pos, kb]),
                    float(d_fsm_ev[ev_pos, kb]),
                    orig_i,
                    str(golden_anchors[kb]["anchor_id"]),
                )
            )

        selected_top = select_per_anchor_quota_round_robin(
            scored_top,
            [str(ga["anchor_id"]) for ga in golden_anchors],
            k_take,
            anchor_key_fn=lambda t: str(t[7]),
            sort_key_fn=lambda t: (float(t[0]), int(raw_signals[t[6]]["anchor_t_star_close"])),
        )
        sampled = []
        nearest_anchor_dist: dict[str, int] = {str(ga["anchor_id"]): 0 for ga in golden_anchors}
        for rk, (d_fin, d_tr, d_sh, d_rh, d_wd, d_fs, idx_i, near_aid) in enumerate(selected_top, start=1):
            nearest_anchor_dist[near_aid] = nearest_anchor_dist.get(near_aid, 0) + 1
            sig = dict(raw_signals[idx_i])
            sig["rank_index"] = rk
            sig["nearest_anchor_id"] = near_aid
            sig["pair_role"] = (
                f"#{rk:02d} 黄金近邻({near_aid}) | 波段 {sig['wave_span_bars']} 棒 | "
                f"综合距={d_fin:.3f} (轨迹={d_tr:.3f}, 广角={d_wd:.3f}, FSM={d_fs:.3f})"
            )
            sig["geometry_metrics"] = {
                **dict(sig["geometry_metrics"]),
                "rank": rk,
                "nearest_anchor_id": near_aid,
                "d_final": round(d_fin, 5),
                "d_traj": round(d_tr, 5),
                "d_shape": round(d_sh, 5),
                "d_rhythm": round(d_rh, 5),
                "d_wide_quantile": round(d_wd, 5),
                "d_fsm": round(d_fs, 5),
            }
            sampled.append(sig)

        # Physically separate noise/far-mismatch queue (`<task_id>_noise_top10.json`) per SOP v3.1 Step 1.3 #1
        k_noise = max(0, int(noise_sample_size))
        if k_noise > 0 and N_sig > k_take:
            selected_indices = {row[6] for row in selected_top}
            far_distances = np.min(d_final_ev, axis=1)
            far_order = np.argsort(-far_distances, kind="stable")
            far_rows = [row for row in far_order if row not in selected_indices][:k_noise]
            for rk_n, row in enumerate(far_rows, start=1):
                sig_n = dict(raw_signals[row])
                sig_n["rank_index"] = rk_n
                sig_n["pair_role"] = f"[老策略远端杂单 #{rk_n:02d}] 综合距={far_distances[row]:.3f}"
                sig_n["geometry_metrics"] = {
                    **dict(sig_n["geometry_metrics"]),
                    "noise_rank": rk_n,
                    "pre_distance": round(float(far_distances[row]), 5),
                }
                noise_sampled.append(sig_n)

        scan_status = "GOLDEN_ANCHOR_FROZEN_SPACE"
        funnel_meta = {
            "n_same_fms_scanned": n_native_total_pre_env,
            "n_pass_h_sign1_slope": n_native_total_pre_env,
            "n_pass_h_sign2_curv": n_native_total_pre_env,
            "n_pass_phase_envelope": N_sig,
            "n_after_causal_non_overlap": len(confirmed),
            "n_evaluated_for_traj": N_sig,
            "n_top500_for_traj": N_sig,
            "n_top20_emitted": len(sampled),
            "n_true_twins": len(scored_top),
            "true_twin_d_final_cap": distance_cap,
            "n_noise_emitted_separate_file": len(noise_sampled),
            "cross_scale_mixed_in_main_pool": 0,
            "excluded_domestic_symbols": excluded_syms,
            "mounted_fsms": list(mounted_fsms),
            "fsm_mount_mode": fsm_mount_mode,
            "seed_phase_envelope": dict(seed_phase_envelope),
            "feature_weight_mode": weight_mode,
            "min_samples_for_learned_weights": int(MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS),
            "multi_anchor_aggregation": "min_nearest_anchor_traj_dominant_pos_fsm_quota_rr",
            "quantile_ranking_mode": "strictly_causal_expanding_prefix",
            "allowed_timeframes": list(eff_allowed_tfs) if eff_allowed_tfs is not None else "ALL",
            "nearest_anchor_distribution": nearest_anchor_dist,
        }
    else:
        nearest_anchor_dist = {str(ga["anchor_id"]): 0 for ga in golden_anchors} if has_anchors else {}
        # STRICTLY deterministic chronological ordering (zero PnL sorting!)
        raw_signals.sort(key=lambda s: (int(s["anchor_t_star_close"]), str(s["symbol"]), str(s["timeframe"]), int(s["bar_idx"])))
        k_take = max(1, int(sample_size))
        if len(raw_signals) <= k_take:
            sampled = list(raw_signals)
        else:
            pick_idx = np.linspace(0, len(raw_signals) - 1, k_take, dtype=int)
            sampled = [raw_signals[int(i)] for i in dict.fromkeys(pick_idx.tolist())]

        for rk, sig in enumerate(sampled, start=1):
            sig["rank_index"] = rk
            sig["geometry_metrics"]["chronological_rank"] = rk

        scan_status = "NATIVE_DETERMINISTIC"
        funnel_meta = {
            "n_same_fms_scanned": n_native_total_pre_env if has_anchors else len(raw_signals),
            "n_pass_h_sign1_slope": n_native_total_pre_env if has_anchors else len(raw_signals),
            "n_pass_h_sign2_curv": n_native_total_pre_env if has_anchors else len(raw_signals),
            "n_pass_phase_envelope": len(raw_signals),
            "n_after_causal_non_overlap": len(raw_signals),
            "n_evaluated_for_traj": len(raw_signals),
            "n_top500_for_traj": len(raw_signals),
            "n_top20_emitted": len(sampled),
            "cross_scale_mixed_in_main_pool": 0,
            "excluded_domestic_symbols": excluded_syms,
            "mounted_fsms": list(mounted_fsms),
            "fsm_mount_mode": fsm_mount_mode,
            "seed_phase_envelope": dict(seed_phase_envelope),
        }

    visual_only_count = sum(bool(a.get("is_post_2024")) for a in golden_anchors)
    funnel_meta["post_2024_anchors_visual_only_count"] = visual_only_count
    seed_anchor_meta = {
        "golden_anchor_coordinates": _anchor_coordinates(golden_anchors),
        "post_2024_anchors_visual_only_count": visual_only_count,
        "strategy_id": adapter.strategy_id,
        "strategy_source": adapter.source_kind,
        "symbol": ",".join(a["anchor_id"] for a in golden_anchors) if has_anchors else "CONSTITUTIONAL_ALL_15",
        "timeframe": ",".join(sorted({str(e.timeframe) for e in valid_entries})),
        "t_star": int(golden_anchors[0]["t_star"]) if has_anchors else (int(sampled[0]["anchor_t_star"]) if sampled else 0),
        "anchor_mode": "golden_anchor_frozen_space" if has_anchors else "native_strategy_signal",
        "fms": [int(x) for x in fms],
        "trajectory_window_bars": win_bars,
        "golden_anchor_ids": [a["anchor_id"] for a in golden_anchors],
        "mounted_fsms": list(mounted_fsms),
        "fsm_mount_mode": fsm_mount_mode,
        "scan_source": f"native_strategy:{adapter.strategy_id} (<= 2024-12-31)",
    }

    queue_doc = build_stage1_alignment_queue_doc(
        task_id=task_id,
        channel="strategy_distill",
        title=(
            f"黄金样本锚定阶段1纯近邻队列 · {adapter.strategy_id} ({len(sampled)}例)"
            if has_anchors
            else f"策略原生信号阶段1核图队列 · {adapter.strategy_id} ({len(sampled)}例)"
        ),
        note=(
            f"通道A原生策略 {adapter.strategy_id} 围绕黄金样本 {[a['anchor_id'] for a in golden_anchors]} "
            f"在冻结特征空间（84维K-MA双尺度序时张量+18维广角+正向状态机+自适应相位包络，<=2024-12-31，零盈亏）召回 Top-{len(sampled)} 纯近邻；"
            f"远端杂单已物理隔离至独立文件。"
            if has_anchors
            else f"通道A原生策略 {adapter.strategy_id} 按确定性时间顺序抽样 {len(sampled)}/{len(raw_signals)} 例"
            f"（宪法15标准品种真实主力单合约，<= 2024-12-31，零盈亏字段）。"
            f"请标注每例为「会做(would_take) / 会跳过(would_skip) / 拿不准(unsure)」。"
        ),
        seed_anchor=seed_anchor_meta,
        funnel=funnel_meta,
        scan_status=scan_status,
        signals=sampled,
        cross_scale_appendix=[],
    )
    queue_path = write_stage1_alignment_queue(queue_doc, queues_dir=queues_dir)

    if noise_sampled:
        noise_doc = build_stage1_alignment_queue_doc(
            task_id=f"{task_id}_noise",
            channel="strategy_distill",
            title=f"老策略远端杂单对照队列（物理隔离）· {adapter.strategy_id} ({len(noise_sampled)}例)",
            note=f"物理分文件存放的老策略 {adapter.strategy_id} 远端杂单对照（防 Workbench 时间倒序混入近邻首页，零盈亏）。",
            seed_anchor=seed_anchor_meta,
            funnel=funnel_meta,
            scan_status="NATIVE_NOISE_CONTRAST",
            signals=noise_sampled,
            cross_scale_appendix=[],
        )
        noise_queue_path = write_stage1_alignment_queue(
            noise_doc, queues_dir=queues_dir, filename_suffix="_top10.json"
        )

    result: dict[str, Any] = {
        "schema": "sop_v31_native_stage1_queue_v1",
        "stage": "stage1_align",
        "channel": "strategy_distill",
        "task_id": str(task_id),
        "strategy_id": adapter.strategy_id,
        "strategy_source": adapter.source_kind,
        "resolved_strategy_path": adapter.resolved_path,
        "alignment_session_hash": queue_doc["alignment_session_hash"],
        "queue_path": str(queue_path),
        "noise_queue_path": str(noise_queue_path) if noise_queue_path is not None else None,
        "sampling_mode": "golden_anchor_frozen_space" if has_anchors else str(sampling_mode),
        "golden_anchor_ids": [a["anchor_id"] for a in golden_anchors],
        "mounted_fsms": list(mounted_fsms),
        "n_native_signals_total": len(raw_signals),
        "n_sampled_for_review": len(sampled),
        "n_noise_sampled": len(noise_sampled),
        "excluded_domestic_symbols": excluded_syms,
        "seed_anchor": seed_anchor_meta,
        "funnel": funnel_meta,
        "scan_status": scan_status,
        "seed_vs_top10_geometry": {
            "sampling_mode": "golden_anchor_frozen_space" if has_anchors else str(sampling_mode),
            "n_sampled": len(sampled),
            "golden_anchors": [a["anchor_id"] for a in golden_anchors],
        },
        "signals": sampled,
        "nearest_anchor_distribution": nearest_anchor_dist,
        "allowed_timeframes": list(eff_allowed_tfs) if eff_allowed_tfs is not None else "ALL",
        "preflight_diagnosis": preflight_diagnosis,
        "preflight_diagnosis_path": str(preflight_path) if preflight_path is not None else None,
        "g4_low_seed_coverage_warning": bool(g4_warning_flag),
        "g4_low_seed_coverage_message": g4_warning_msg,
        "zero_pnl_verified": True,
    }
    result["stage1_report_md"] = render_stage1_alignment_report_md(result)
    assert_stage1_zero_pnl_and_veto(result, text_report=result["stage1_report_md"])
    return result


@dataclass(frozen=True)
class WhiteBoxFilterRule:
    """Frozen monotonic single-feature white-box entry filter (`max_depth <= 1`) learned strictly on `2023-2024` dev split."""

    rule_id: str
    rule_type: str  # "noop" | "threshold_1d"
    description_cn: str
    max_depth: int
    feature_indices: tuple[int, ...]
    feature_names: tuple[str, ...]
    threshold: float | None = None
    keep_ge: bool = True
    tree_model: Any | None = None
    bad_leaf_ids: tuple[int, ...] = ()

    def predict_keep_mask(self, X: np.ndarray) -> np.ndarray:
        n = int(X.shape[0])
        if n == 0 or self.rule_type == "noop":
            return np.ones(n, dtype=bool)
        if self.rule_type == "threshold_1d" and self.feature_indices and self.threshold is not None:
            col = X[:, int(self.feature_indices[0])]
            return (col >= float(self.threshold)) if self.keep_ge else (col <= float(self.threshold))
        return np.ones(n, dtype=bool)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "rule_type": self.rule_type,
            "description_cn": self.description_cn,
            "max_depth": int(self.max_depth),
            "feature_names": list(self.feature_names),
            "threshold": round(float(self.threshold), 5) if self.threshold is not None else None,
            "keep_ge": bool(self.keep_ge),
        }


def _evaluate_zpj_label_audit(
    signal_ids: Sequence[str],
    keep_mask: np.ndarray,
    signal_labels: Mapping[str, str],
) -> dict[str, Any]:
    """Compute exact numerator/denominator retention & block rates on ZPJ Stage 1 labels."""
    wt_tot = wt_kept = 0
    ws_tot = ws_blk = 0
    unsure_tot = unsure_kept = 0
    unlab_tot = unlab_kept = 0

    for sid, kept in zip(signal_ids, keep_mask.tolist()):
        lbl = signal_labels.get(str(sid), "unlabeled")
        if lbl == "would_take":
            wt_tot += 1
            if kept:
                wt_kept += 1
        elif lbl == "would_skip":
            ws_tot += 1
            if not kept:
                ws_blk += 1
        elif lbl == "unsure":
            unsure_tot += 1
            if kept:
                unsure_kept += 1
        else:
            unlab_tot += 1
            if kept:
                unlab_kept += 1

    provided_wt_tot = sum(1 for v in signal_labels.values() if str(v) == "would_take")
    wt_match_rate = (float(wt_tot) / float(provided_wt_tot)) if provided_wt_tot > 0 else None
    wt_rate = (float(wt_kept) / float(wt_tot)) if wt_tot > 0 else None
    ws_rate = (float(ws_blk) / float(ws_tot)) if ws_tot > 0 else None

    if provided_wt_tot > 0 and wt_tot == 0:
        wt_status = "blocked_zero_match"
    elif provided_wt_tot > 0 and wt_match_rate is not None and wt_match_rate < MIN_STAGE1_LABEL_BRIDGE_MATCH_RATE - 1e-12:
        wt_status = "blocked_low_match_rate"
    elif wt_tot > 0:
        wt_status = "assessed"
    else:
        wt_status = "unassessable_zero_denom"

    return {
        "would_take_kept": wt_kept,
        "would_take_total": wt_tot,
        "provided_would_take_total": int(provided_wt_tot),
        "would_take_match_rate": round(wt_match_rate, 4) if wt_match_rate is not None else None,
        "would_take_retention_rate": round(wt_rate, 4) if wt_rate is not None else None,
        "would_take_status": wt_status,
        "would_skip_blocked": ws_blk,
        "would_skip_total": ws_tot,
        "would_skip_block_rate": round(ws_rate, 4) if ws_rate is not None else None,
        "would_skip_status": "assessed" if ws_tot > 0 else "unassessable_zero_denom",
        "unsure_total": unsure_tot,
        "unsure_kept": unsure_kept,
        "unlabeled_total": unlab_tot,
        "unlabeled_kept": unlab_kept,
    }


def _purged_cv_eval_rule(
    X: np.ndarray,
    r2: np.ndarray,
    rule_builder: Callable[[np.ndarray, np.ndarray], WhiteBoxFilterRule],
    *,
    n_splits: int = 5,
    purge: int = 1,
    entry_ts: np.ndarray | None = None,
    exit_ts: np.ndarray | None = None,
) -> tuple[np.ndarray, float]:
    """Chronological Purged Time-Series CV with true `[entry_ts, exit_ts]` holding-interval overlap purging (P-06)."""
    n = int(r2.shape[0])
    if n < 10:
        return np.ones(n, dtype=bool), float(np.sum(r2))
    k_eff = min(int(n_splits), max(2, n // 5))
    edges = np.linspace(0, n, k_eff + 1, dtype=int)
    use_time_purge = (
        entry_ts is not None
        and exit_ts is not None
        and int(len(entry_ts)) == n
        and int(len(exit_ts)) == n
    )
    en_arr = np.asarray(entry_ts, dtype=np.int64) if use_time_purge else None
    ex_arr = np.asarray(exit_ts, dtype=np.int64) if use_time_purge else None

    oof_keep = np.ones(n, dtype=bool)
    for fi in range(k_eff):
        lo, hi = int(edges[fi]), int(edges[fi + 1])
        if hi <= lo:
            continue
        tr = np.ones(n, dtype=bool)
        tr[max(0, lo - purge) : min(n, hi + purge)] = False
        if en_arr is not None and ex_arr is not None:
            val_start = int(np.min(en_arr[lo:hi]))
            val_end = int(np.max(ex_arr[lo:hi]))
            overlap = (en_arr <= val_end) & (ex_arr >= val_start)
            tr &= ~overlap
        if int(np.sum(tr)) < 6:
            continue
        rule = rule_builder(X[tr], r2[tr])
        oof_keep[lo:hi] = rule.predict_keep_mask(X[lo:hi])
    oof_r = np.where(oof_keep, r2, 0.0)
    return oof_keep, float(np.sum(oof_r))


def _evaluate_fsm_single_soldier_audit(
    fsm_col: np.ndarray,
    good_mask: np.ndarray,
    waste_mask: np.ndarray,
    r2_arr: np.ndarray,
    fsm_entry: FsmFeatureEntry,
) -> dict[str, Any]:
    """Quantify each FSM's good-trade retention vs waste-trade cut rate strictly on `2023-2024` dev trades (`L1`)."""
    n = int(fsm_col.shape[0])
    if n == 0:
        return {
            "fsm_id": fsm_entry.canonical_id,
            "fsm_code": fsm_entry.fsm_code,
            "cn_name": fsm_entry.cn_name,
            "role": fsm_entry.role,
            "n_trades": 0,
            "keep_rate": 1.0,
            "good_trade_retention_rate": 1.0,
            "waste_trade_cut_rate": 0.0,
            "net_purity_lift": 0.0,
            "kept_mean_2t_r": 0.0,
            "blocked_mean_2t_r": 0.0,
            "self_lock_warning": False,
        }
    if fsm_entry.role == "veto":
        keep_mask = fsm_col >= -0.5  # -1.0 indicates veto triggered
    else:
        keep_mask = fsm_col > 0.0
    n_good = int(np.sum(good_mask))
    n_waste = int(np.sum(waste_mask))
    good_ret = float(np.sum(keep_mask & good_mask) / n_good) if n_good > 0 else 1.0
    waste_cut = float(np.sum((~keep_mask) & waste_mask) / n_waste) if n_waste > 0 else 0.0
    kept_mean_r = float(np.mean(r2_arr[keep_mask])) if np.any(keep_mask) else 0.0
    cut_mean_r = float(np.mean(r2_arr[~keep_mask])) if np.any(~keep_mask) else 0.0
    return {
        "fsm_id": fsm_entry.canonical_id,
        "fsm_code": fsm_entry.fsm_code,
        "cn_name": fsm_entry.cn_name,
        "role": fsm_entry.role,
        "n_trades": n,
        "keep_rate": round(float(np.mean(keep_mask)), 4),
        "good_trade_retention_rate": round(good_ret, 4),
        "waste_trade_cut_rate": round(waste_cut, 4),
        "net_purity_lift": round(good_ret + waste_cut - 1.0, 4),
        "kept_mean_2t_r": round(kept_mean_r, 4),
        "blocked_mean_2t_r": round(cut_mean_r, 4),
        "self_lock_warning": bool(good_ret < 0.70 and cut_mean_r > 0.0),
    }


def _fit_l2_whitebox_filter(
    *,
    X_dev: np.ndarray,
    r2_dev: np.ndarray,
    close_ts_dev: np.ndarray,
    signal_ids_dev: Sequence[str],
    signal_labels: Mapping[str, str],
    X_all: np.ndarray | None = None,
    r2_all: np.ndarray | None = None,
    signal_ids_all: Sequence[str] | None = None,
    entry_ts_dev: np.ndarray | None = None,
    exit_ts_dev: np.ndarray | None = None,
    feature_names: Sequence[str] = NATIVE_DISTILL_FEATURE_NAMES,
    feature_cn_map: Mapping[str, str] = NATIVE_DISTILL_FEATURE_CN,
    X_golden_anchors: np.ndarray | None = None,
    golden_anchor_ids: Sequence[str] = (),
    min_would_take_retention: float = MIN_WOULD_TAKE_RETENTION_FLOOR,
    min_fat_tail_retention: float = MIN_FAT_TAIL_RETENTION_FLOOR,
    ledger_path: Path | str = DEFAULT_EVOLUTION_LEDGER,
    task_id: str = "native_distill",
    strategy_id: str = "strategy",
    record_to_ledger: bool = True,
    n_boot_wrc: int = 400,
) -> tuple[WhiteBoxFilterRule, dict[str, Any]]:
    """Learn monotonic 1D white-box entry cutter (`max_depth <= 1`) strictly on `2023-2024` dev split.

    Wave 1 Hard Locks:
    - P-01: `wrc_verdict.gate_passed` is a mandatory hard lock; failing WRC/SPA forces `noop_rule`.
    - P-02: `r2_all` (2016-2022 blind PnL) is NEVER read; fat-tail retention is strictly evaluated on `r2_dev`.
    - P-03: Non-empty `"would_take"` labels with `0` match or `<50%` match rate NEVER silently pass `passes_wt`.
    - P-06: Zero fold-external correlation pre-screening; holding-interval `[entry_ts, exit_ts]` time-overlap
      purging in CV; `DecisionTreeClassifier(max_depth=2)` (`OR` union) completely removed.
    """
    _ = r2_all  # P-02 HARD LOCK: blind 2016-2022 PnL is strictly ignored in L2 selection!
    X_eval = X_all if X_all is not None else X_dev
    sig_ids_eval = list(signal_ids_all) if signal_ids_all is not None else list(signal_ids_dev)
    en_ts_cv = entry_ts_dev if entry_ts_dev is not None else close_ts_dev

    noop_rule = WhiteBoxFilterRule(
        rule_id="L2_NO_OP_KEEP_ALL",
        rule_type="noop",
        description_cn="保留全部入场（无候选规则同时通过黄金锚点100%必过、好单留存>=80%、肥尾留存>=85%、OOF净增益与WRC/SPA多重检验门）",
        max_depth=0,
        feature_indices=(),
        feature_names=(),
    )
    n_anchors = int(X_golden_anchors.shape[0]) if (X_golden_anchors is not None and X_golden_anchors.size > 0) else 0
    anchor_proof_noop = {
        "n_golden_anchors": n_anchors,
        "golden_anchor_ids": list(golden_anchor_ids),
        "kept_count": n_anchors,
        "retention_rate": 1.0,
        "all_100pct_passed": True,
    }
    n_dev = int(r2_dev.shape[0])
    if n_dev < 8:
        lbl_audit = _evaluate_zpj_label_audit(sig_ids_eval, np.ones(len(sig_ids_eval), dtype=bool), signal_labels)
        return noop_rule, {
            "selected_rule": noop_rule.to_dict(),
            "oof_gain_2t_r": 0.0,
            "zpj_label_audit": lbl_audit,
            "golden_anchor_must_pass_proof": anchor_proof_noop,
            "min_would_take_retention_floor": float(min_would_take_retention),
            "min_fat_tail_retention_floor": float(min_fat_tail_retention),
            "top5pct_fat_tail_r_retention": 1.0,
            "candidates_tested": 0,
            "rejected_by_hard_guards_count": 0,
            "rejected_by_hard_guards_detail": [],
            "wrc_blocked_candidate_rule": None,
            "wrc_spa_gate": {"valid": False, "gate_passed": False, "rejection_reason": "INSUFFICIENT_DEV_TRADES"},
            "ledger_entry": None,
        }

    base_dev_sum = float(np.sum(r2_dev))
    candidate_rules: list[tuple[WhiteBoxFilterRule, np.ndarray, float]] = []
    trial_outcomes_map: dict[str, np.ndarray] = {}

    # P-06 FIX: Zero fold-external correlation pre-screening on `r2_dev`!
    # Deterministically test ALL non-constant monotonic 1D threshold candidates (no `tree_depth2` OR unions).
    n_feats = min(int(X_dev.shape[1]), len(feature_names))
    active_feat_indices = [j for j in range(n_feats) if float(np.std(X_dev[:, j])) > 1e-9]

    for j in active_feat_indices:
        fname = str(feature_names[j])
        cn = str(feature_cn_map.get(fname, fname))
        if fname.startswith("fsm:"):
            cut_specs = ((0.0, True, "state_ge0"), (0.5, True, "state_pos"))
        else:
            cut_specs = ((0.20, True, "q20"), (0.80, False, "q80"))
        for q_or_thr, keep_ge, tag_s in cut_specs:
            is_fsm_col = fname.startswith("fsm:")

            def _mk_builder(
                feat_j: int = j,
                val_c: float = q_or_thr,
                k_ge: bool = keep_ge,
                fn: str = fname,
                c_n: str = cn,
                tg: str = tag_s,
                fixed_thr: bool = is_fsm_col,
            ) -> Callable[[np.ndarray, np.ndarray], WhiteBoxFilterRule]:
                def _build(x_tr: np.ndarray, y_tr: np.ndarray) -> WhiteBoxFilterRule:
                    _ = y_tr
                    thr = float(val_c) if fixed_thr else float(np.quantile(x_tr[:, feat_j], val_c))
                    op_cn = ">=" if k_ge else "<="
                    return WhiteBoxFilterRule(
                        rule_id=f"L2_1D_{fn}_{'ge' if k_ge else 'le'}_{tg}",
                        rule_type="threshold_1d",
                        description_cn=f"{c_n} {op_cn} {thr:.3f}",
                        max_depth=1,
                        feature_indices=(feat_j,),
                        feature_names=(fn,),
                        threshold=thr,
                        keep_ge=k_ge,
                    )

                return _build

            builder = _mk_builder()
            oof_keep, oof_sum = _purged_cv_eval_rule(
                X_dev,
                r2_dev,
                builder,
                entry_ts=en_ts_cv,
                exit_ts=exit_ts_dev,
            )
            full_rule = builder(X_dev, r2_dev)
            if full_rule.rule_id not in trial_outcomes_map:
                candidate_rules.append((full_rule, oof_keep, oof_sum))
                trial_outcomes_map[full_rule.rule_id] = np.where(oof_keep, r2_dev, 0.0)

    # Mandatory WRC/SPA multiple testing gate across ALL L2 candidate trials!
    wrc_verdict = evaluate_multiple_testing_gate(
        trial_outcomes_map,
        r2_dev,
        close_ts_dev,
        is_mt4=False,
        ledger_path=ledger_path,
        n_boot=n_boot_wrc,
    )

    # Pre-index explicitly labeled Stage 1 rows (ZERO PnL; avoids evaluating unlabeled blind rows during selection)
    provided_wt_tot = sum(1 for v in signal_labels.values() if str(v) == "would_take")
    labeled_eval_indices = [i for i, sid in enumerate(sig_ids_eval) if str(sid) in signal_labels]
    X_labeled = X_eval[labeled_eval_indices] if labeled_eval_indices else np.empty((0, X_dev.shape[1]), dtype=np.float64)
    sids_labeled = [sig_ids_eval[i] for i in labeled_eval_indices]

    # Filter candidates through HARD GUARDS:
    #   (0) GOLDEN ANCHOR MUST-PASS LOCK (`100%` of `S_gold` must pass!)
    #   (a) ZPJ `would_take` retention >= 0.80 (and match rate >= 50% when labels provided — P-03!)
    #   (b) Top-5% fat-tail contribution retention >= 0.85 STRICTLY on `r2_dev` (zero blind peek — P-02!)
    #   (c) Positive Purged OOF net R gain > 0
    best_rule = noop_rule
    best_oof_gain = 0.0
    best_ft_ret = 1.0
    best_anchor_proof = anchor_proof_noop
    rejected_for_guard: list[dict[str, Any]] = []

    for rule, oof_keep, oof_sum in candidate_rules:
        if n_anchors > 0 and X_golden_anchors is not None:
            anc_keep = rule.predict_keep_mask(X_golden_anchors)
            anc_kept_cnt = int(np.sum(anc_keep))
            passes_anchor = bool(anc_kept_cnt == n_anchors)
        else:
            anc_kept_cnt = 0
            passes_anchor = True

        # Evaluate ZPJ Stage 1 visual labels ONLY on explicitly labeled charts (zero PnL)
        if provided_wt_tot > 0:
            keep_lbl = rule.predict_keep_mask(X_labeled) if sids_labeled else np.zeros(0, dtype=bool)
            lbl_sub = _evaluate_zpj_label_audit(sids_labeled, keep_lbl, signal_labels)
            wt_rate = lbl_sub["would_take_retention_rate"]
            wt_match_rate = float(lbl_sub["would_take_total"]) / float(provided_wt_tot)
            passes_wt = bool(
                lbl_sub["would_take_total"] > 0
                and wt_match_rate >= MIN_STAGE1_LABEL_BRIDGE_MATCH_RATE - 1e-12
                and wt_rate is not None
                and wt_rate >= float(min_would_take_retention) - 1e-12
            )
        else:
            wt_rate = None
            passes_wt = True

        # P-02 FIX: Fat-tail retention strictly on `r2_dev` (both OOF and frozen rule on dev)
        r2_dev_oof_cand = np.where(oof_keep, r2_dev, 0.0)
        ft_ret_dev_oof = _compute_fat_tail_retention(r2_dev, r2_dev_oof_cand, top_pct=0.05)
        keep_dev_full = rule.predict_keep_mask(X_dev)
        r2_dev_full_cand = np.where(keep_dev_full, r2_dev, 0.0)
        ft_ret_dev_full = _compute_fat_tail_retention(r2_dev, r2_dev_full_cand, top_pct=0.05)
        ft_ret_min = min(ft_ret_dev_oof, ft_ret_dev_full)
        oof_gain = float(oof_sum - base_dev_sum)

        passes_ft = ft_ret_min >= float(min_fat_tail_retention) - 1e-12

        if passes_anchor and passes_wt and passes_ft and oof_gain > best_oof_gain:
            best_rule = rule
            best_oof_gain = oof_gain
            best_ft_ret = ft_ret_min
            best_anchor_proof = {
                "n_golden_anchors": n_anchors,
                "golden_anchor_ids": list(golden_anchor_ids),
                "kept_count": anc_kept_cnt,
                "retention_rate": 1.0,
                "all_100pct_passed": True,
            }
        elif (not passes_anchor) or (not passes_wt) or (not passes_ft):
            rejected_for_guard.append(
                {
                    "rule_id": rule.rule_id,
                    "golden_anchor_kept": f"{anc_kept_cnt}/{n_anchors}" if n_anchors > 0 else "N/A",
                    "golden_anchor_passed": passes_anchor,
                    "would_take_passed": passes_wt,
                    "would_take_retention_rate": wt_rate,
                    "fat_tail_retention_dev": round(ft_ret_min, 4),
                    "oof_gain_2t_r": round(oof_gain, 4),
                }
            )

    # P-01 HARD LOCK: WRC/SPA multiple-testing gate MUST pass to adopt ANY non-noop filter!
    wrc_blocked_candidate: dict[str, Any] | None = None
    wrc_selected_passed = bool(wrc_verdict.gate_passed)
    if best_rule.rule_type != "noop":
        if not wrc_verdict.gate_passed:
            wrc_blocked_candidate = {
                **best_rule.to_dict(),
                "oof_gain_2t_r": round(best_oof_gain, 4),
                "reason": wrc_verdict.rejection_reason,
            }
            best_rule = noop_rule
            best_oof_gain = 0.0
            best_ft_ret = 1.0
            best_anchor_proof = anchor_proof_noop
            wrc_selected_passed = False
        elif best_rule.rule_id != wrc_verdict.best_trial_name:
            # Verify the guard-surviving runner-up itself passes WRC/SPA (prevents rejected bait rules from sneaking in noise)
            sel_verdict = evaluate_multiple_testing_gate(
                {best_rule.rule_id: trial_outcomes_map[best_rule.rule_id]},
                r2_dev,
                close_ts_dev,
                is_mt4=False,
                ledger_path=ledger_path,
                n_boot=n_boot_wrc,
            )
            if not sel_verdict.gate_passed:
                wrc_blocked_candidate = {
                    **best_rule.to_dict(),
                    "oof_gain_2t_r": round(best_oof_gain, 4),
                    "reason": f"SELECTED_RUNNER_UP_FAILED_WRC_SPA ({sel_verdict.rejection_reason})",
                }
                best_rule = noop_rule
                best_oof_gain = 0.0
                best_ft_ret = 1.0
                best_anchor_proof = anchor_proof_noop
                wrc_selected_passed = False

    # Post-fit reporting audit on frozen `best_rule`
    best_lbl_audit = _evaluate_zpj_label_audit(
        sig_ids_eval,
        best_rule.predict_keep_mask(X_eval) if len(sig_ids_eval) > 0 else np.zeros(0, dtype=bool),
        signal_labels,
    )

    # Record trial into evolution_ledger.jsonl welded to WRC/SPA gate
    ledger_entry: dict[str, Any] | None = None
    if record_to_ledger and ledger_path is not None:
        ledger_entry = record_rule_or_probe_trial_to_ledger(
            formula_name=f"l2_distill_{strategy_id}_{best_rule.rule_id}",
            cn_name=f"双刀蒸馏第一刀({strategy_id}): {best_rule.description_cn}",
            seed_ids=[str(task_id)] + list(golden_anchor_ids),
            f1_pass=True,
            f2_pass=True,
            f2_max_rho=0.0,
            f2_vif=1.0,
            f3_pass=bool(best_rule.rule_type != "noop" and best_oof_gain > 0.0 and wrc_selected_passed),
            f3_dom_contract_delta_auc=round(best_oof_gain / max(float(n_dev), 1.0), 5),
            f3_dom_effect_dir=round(best_oof_gain, 4),
            f3_mt4_effect_dir=0.0,
            f3_cross_market_consistent=False,
            wrc_verdict=wrc_verdict,
            source_run="sop_v31_native_distill_l2",
            ledger_path=ledger_path,
        )

    return best_rule, {
        "selected_rule": best_rule.to_dict(),
        "oof_gain_2t_r": round(best_oof_gain, 4),
        "zpj_label_audit": best_lbl_audit,
        "golden_anchor_must_pass_proof": best_anchor_proof,
        "min_would_take_retention_floor": float(min_would_take_retention),
        "min_fat_tail_retention_floor": float(min_fat_tail_retention),
        "top5pct_fat_tail_r_retention": round(float(best_ft_ret), 4),
        "candidates_tested": len(candidate_rules),
        "rejected_by_hard_guards_count": len(rejected_for_guard),
        "rejected_by_hard_guards_detail": rejected_for_guard[:10],
        "wrc_blocked_candidate_rule": wrc_blocked_candidate,
        "wrc_spa_gate": wrc_verdict.to_dict(),
        "ledger_entry": ledger_entry,
    }


def _evaluate_l3_knife2(
    trades: Sequence[Mapping[str, Any]],
    dev_mask: np.ndarray,
    *,
    min_fat_tail_retention: float = MIN_FAT_TAIL_RETENTION_FLOOR,
    base_exit_key: str = "wide_trail_3p",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """L3 Knife 2: Sub-bar `-1R` anti-cheat locked Scratch `k* in 1..8` + 50% split + >=1.5R CUSUM decay lock.

    Wave 1 + Wave 2 Fixes:
    - P-02: Strictly refuses to fall back onto `2016-2022` blind trades when `dev_mask` has `< 4` trades.
    - P-04: Optimizes `k*` on BOTH `scratch_only` AND `combined_scratch_split50_cusum` via `combined_k_table[k]`,
      and executes the actual chosen `best_k_star` in L3 and L4 (eliminating hardcoded `k=3` dead parameter).
    - P-12: Uses the strategy's native `base_exit_key` (e.g. `step_lock` for `S-B1_StepBE_W25`) as `original_exit`.
    """
    n = len(trades)
    if n == 0:
        empty_cfg = {
            "best_k_star": 3,
            "best_k_scratch": 3,
            "best_k_combined": 3,
            "scratch_unrealized_thr": -0.35,
            "scratch_mfe_thr": 0.25,
            "cusum_min_profit_lock_r": 1.50,
            "split_ratio_base": 0.50,
            "baseline_exit_scheme": base_exit_key,
            "selected_mode": "original_exit",
            "insufficient_dev": True,
        }
        return empty_cfg, {
            "n_trades": 0,
            "n_dev_trades": 0,
            "insufficient_dev_2023_2024": True,
            "frozen_config": empty_cfg,
            "intrabar_sl_blocked_scratch_count": 0,
            "scratch_triggered_count": 0,
            "avg_loss_original_2t_r": 0.0,
            "avg_loss_combined_2t_r": 0.0,
            "loss_compression_delta_r": 0.0,
            "k_grid_dev_audit": {},
            "arms": {},
        }

    orig_0 = np.array([t["exits"][base_exit_key]["net_0t_r"] for t in trades], dtype=np.float64)
    orig_1 = np.array([t["exits"][base_exit_key]["net_1t_r"] for t in trades], dtype=np.float64)
    orig_2 = np.array([t["exits"][base_exit_key]["net_2t_r"] for t in trades], dtype=np.float64)

    def _scratch_only_arrays(
        k_val: int, u_thr: float = -0.35, mfe_thr: float = 0.25
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
        s0 = orig_0.copy()
        s1 = orig_1.copy()
        s2 = orig_2.copy()
        trig_cnt = 0
        blocked_cnt = 0
        for i, tr in enumerate(trades):
            sk = tr["scratch_k_table"].get(int(k_val))
            if sk is None:
                continue
            if sk["blocked_by_intrabar_sl"]:
                # ANTI-CHEAT LOCK: sub-bar already touched -1R! NEVER overwrite with scratch!
                blocked_cnt += 1
                continue
            if sk["alive"] and float(sk["unrealized_net_r"]) <= u_thr and float(sk["mfe_to_k_r"]) < mfe_thr:
                s0[i] = float(sk["net_0t_r"])
                s1[i] = float(sk["net_1t_r"])
                s2[i] = float(sk["net_2t_r"])
                trig_cnt += 1
        return s0, s1, s2, trig_cnt, blocked_cnt

    def _combined_arrays_for_k(k_val: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
        c0 = np.empty(n, dtype=np.float64)
        c1 = np.empty(n, dtype=np.float64)
        c2 = np.empty(n, dtype=np.float64)
        trig_cnt = 0
        blocked_cnt = 0
        for i, tr in enumerate(trades):
            ctbl = tr.get("combined_k_table")
            ex_c = ctbl.get(int(k_val)) if isinstance(ctbl, Mapping) else None
            if ex_c is None:
                ex_c = tr["exits"]["trial_scratch_split50_cusum"]
            c0[i] = float(ex_c["net_0t_r"])
            c1[i] = float(ex_c["net_1t_r"])
            c2[i] = float(ex_c["net_2t_r"])
            if bool(ex_c.get("triggered_scratch")):
                trig_cnt += 1
            if bool(ex_c.get("intrabar_sl_blocked_scratch")):
                blocked_cnt += 1
        return c0, c1, c2, trig_cnt, blocked_cnt

    dev_idx = np.flatnonzero(dev_mask)
    if dev_idx.size < 4:
        # P-02 HARD LOCK: NEVER fall back to 2016-2022 blind trades when 2023-2024 dev sample < 4!
        sc0, sc1, sc2, sc_trig, sc_blocked = _scratch_only_arrays(3)
        cb0, cb1, cb2, _, cb_blocked = _combined_arrays_for_k(3)
        orig_losses = orig_2[orig_2 < 0.0]
        comb_losses = cb2[cb2 < 0.0]
        avg_loss_orig = float(np.mean(orig_losses)) if orig_losses.size > 0 else 0.0
        avg_loss_trial = float(np.mean(comb_losses)) if comb_losses.size > 0 else 0.0
        dev_arms = {
            "original_exit": (orig_0, orig_1, orig_2),
            "scratch_only_best_k": (sc0, sc1, sc2),
            "combined_scratch_split50_cusum": (cb0, cb1, cb2),
        }
        frozen_l3_cfg = {
            "best_k_star": 3,
            "best_k_scratch": 3,
            "best_k_combined": 3,
            "scratch_unrealized_thr": -0.35,
            "scratch_mfe_thr": 0.25,
            "cusum_min_profit_lock_r": 1.50,
            "split_ratio_base": 0.50,
            "baseline_exit_scheme": base_exit_key,
            "selected_mode": "original_exit",
            "insufficient_dev": True,
        }
        return frozen_l3_cfg, {
            "n_trades": n,
            "n_dev_trades": int(dev_idx.size),
            "insufficient_dev_2023_2024": True,
            "frozen_config": frozen_l3_cfg,
            "intrabar_sl_blocked_scratch_count": max(cb_blocked, sc_blocked),
            "scratch_triggered_count": sc_trig,
            "avg_loss_original_2t_r": round(avg_loss_orig, 4),
            "avg_loss_combined_2t_r": round(avg_loss_trial, 4),
            "loss_compression_delta_r": round(avg_loss_trial - avg_loss_orig, 4),
            "k_grid_dev_audit": {},
            "arms": {name: _summarize_r_array(a0, a1, a2, baseline_r2=orig_2) for name, (a0, a1, a2) in dev_arms.items()},
        }

    # Select best `k* in (1,2,3,4,5,6,8)` STRICTLY on `dev_idx` (2023-2024) obeying sub-bar `-1R` lock!
    base_dev_sum = float(np.sum(orig_2[dev_idx]))
    best_k_scratch = 3
    best_k_scratch_dev_sum = base_dev_sum
    best_k_combined_guarded: int | None = None
    best_k_combined_guarded_sum = -1e18
    best_k_combined_any = 3
    best_k_combined_any_sum = -1e18
    k_grid_report: dict[str, Any] = {}

    for k_val in SCRATCH_K_GRID:
        s0, s1, s2, t_cnt, b_cnt = _scratch_only_arrays(k_val)
        c0, c1, c2, ct_cnt, cb_cnt = _combined_arrays_for_k(k_val)
        dev_sum_s = float(np.sum(s2[dev_idx]))
        ft_ret_s = _compute_fat_tail_retention(orig_2[dev_idx], s2[dev_idx], top_pct=0.05)
        dev_sum_c = float(np.sum(c2[dev_idx]))
        ft_ret_c = _compute_fat_tail_retention(orig_2[dev_idx], c2[dev_idx], top_pct=0.05)

        k_grid_report[f"k{k_val}"] = {
            "k": int(k_val),
            "dev_net_2t_r": round(dev_sum_s, 4),
            "dev_fat_tail_retention": round(ft_ret_s, 4),
            "triggered_count": t_cnt,
            "intrabar_sl_blocked_count": b_cnt,
            "combined_dev_net_2t_r": round(dev_sum_c, 4),
            "combined_dev_fat_tail_retention": round(ft_ret_c, 4),
            "combined_triggered_count": ct_cnt,
            "combined_intrabar_sl_blocked_count": cb_cnt,
        }
        if ft_ret_s >= min_fat_tail_retention - 1e-12 and dev_sum_s > best_k_scratch_dev_sum:
            best_k_scratch_dev_sum = dev_sum_s
            best_k_scratch = int(k_val)
        if dev_sum_c > best_k_combined_any_sum:
            best_k_combined_any_sum = dev_sum_c
            best_k_combined_any = int(k_val)
        if ft_ret_c >= min_fat_tail_retention - 1e-12 and dev_sum_c > best_k_combined_guarded_sum:
            best_k_combined_guarded_sum = dev_sum_c
            best_k_combined_guarded = int(k_val)

    best_k_combined = best_k_combined_guarded if best_k_combined_guarded is not None else best_k_combined_any

    sc0, sc1, sc2, sc_trig, sc_blocked = _scratch_only_arrays(best_k_scratch)
    cb0, cb1, cb2, cb_trig, cb_blocked = _combined_arrays_for_k(best_k_combined)

    orig_losses = orig_2[orig_2 < 0.0]
    comb_losses = cb2[cb2 < 0.0]
    avg_loss_orig = float(np.mean(orig_losses)) if orig_losses.size > 0 else 0.0
    avg_loss_trial = float(np.mean(comb_losses)) if comb_losses.size > 0 else 0.0

    # Decide best L3 arm strictly on `dev_idx` respecting fat-tail retention >= 0.85
    dev_arms = {
        "original_exit": (orig_0, orig_1, orig_2),
        "scratch_only_best_k": (sc0, sc1, sc2),
        "combined_scratch_split50_cusum": (cb0, cb1, cb2),
    }
    selected_mode = "original_exit"
    best_dev_val = base_dev_sum
    for arm_name, (_, _, a2) in dev_arms.items():
        if arm_name == "original_exit":
            continue
        ft = _compute_fat_tail_retention(orig_2[dev_idx], a2[dev_idx], top_pct=0.05)
        dsum = float(np.sum(a2[dev_idx]))
        if ft >= min_fat_tail_retention - 1e-12 and dsum > best_dev_val:
            best_dev_val = dsum
            selected_mode = arm_name

    best_k_effective = (
        int(best_k_combined)
        if selected_mode == "combined_scratch_split50_cusum"
        else int(best_k_scratch)
    )
    frozen_l3_cfg = {
        "best_k_star": best_k_effective,
        "best_k_scratch": int(best_k_scratch),
        "best_k_combined": int(best_k_combined),
        "scratch_unrealized_thr": -0.35,
        "scratch_mfe_thr": 0.25,
        "cusum_min_profit_lock_r": 1.50,
        "split_ratio_base": 0.50,
        "baseline_exit_scheme": base_exit_key,
        "selected_mode": selected_mode,
        "insufficient_dev": False,
    }
    arms_summary = {
        name: _summarize_r_array(a0, a1, a2, baseline_r2=orig_2)
        for name, (a0, a1, a2) in dev_arms.items()
    }
    return frozen_l3_cfg, {
        "n_trades": n,
        "n_dev_trades": int(dev_idx.size),
        "insufficient_dev_2023_2024": False,
        "frozen_config": frozen_l3_cfg,
        "intrabar_sl_blocked_scratch_count": max(cb_blocked, sc_blocked),
        "scratch_triggered_count": cb_trig if selected_mode == "combined_scratch_split50_cusum" else sc_trig,
        "avg_loss_original_2t_r": round(avg_loss_orig, 4),
        "avg_loss_combined_2t_r": round(avg_loss_trial, 4),
        "loss_compression_delta_r": round(avg_loss_trial - avg_loss_orig, 4),
        "k_grid_dev_audit": k_grid_report,
        "arms": arms_summary,
    }


def render_distillation_waterfall_md(res: Mapping[str, Any]) -> str:
    """Render SOP v3.1 Template B `L0 -> L4` Double-Knife Waterfall Report purely from JSON (incl. 7 mandatory items)."""
    l0 = res["L0"]
    l1 = res["L1"]
    l2 = res["L2"]
    l3 = res["L3"]
    l4 = res["L4"]
    zpj = l2["zpj_label_audit"]
    wrc = l2["wrc_spa_gate"]
    anc = l2.get("golden_anchor_must_pass_proof") or {"n_golden_anchors": 0, "kept_count": 0, "all_100pct_passed": True}
    fsm_aud = l1.get("fsm_single_soldier_audit") or []
    fsm_brief = "、".join(
        f"{x['fsm_id']}(好单留{x['good_trade_retention_rate']*100:.0f}%/砍废{x['waste_trade_cut_rate']*100:.0f}%)"
        for x in fsm_aud[:4]
    ) or "未挂载"
    f_l4 = l4["full_2016_2024"]
    b_l4 = l4["blind_2016_2022"]
    fp = res.get("free_parameters_ledger") or {}
    lines = [
        f"[通道与阶段] 策略原生双刀蒸馏 · 阶段 2（task_id={res['task_id']}, strategy={res['strategy_id']}, 原离场={l0.get('baseline_exit_scheme', 'wide_trail_3p')}）",
        f"[L0 原始基准·独立去重] 独立笔数={l0['n_trades']} (原始触发={l0.get('n_raw_signals', l0['n_trades'])}, 重叠去重={l0.get('n_overlap_dropped', 0)}) | 0t/1t/2t净R={l0['net_0t_r']:+.2f} / {l0['net_1t_r']:+.2f} / {l0['net_2t_r']:+.2f}R | 胜率={l0['win_rate_2t']*100:.1f}% | 最大回撤={l0['max_dd_2t_r']:.2f}R (MAR={l0.get('mar_r', 0.0):.2f}, 最长回撤={l0.get('max_dd_duration_trades', 0)}笔/{l0.get('max_dd_duration_days', 0.0):.1f}天) | 剔Top5%净R={l0.get('net_2t_r_ex_top5pct', 0.0):+.2f}R | 真止损率={l0.get('true_sl_rate', 0.0)*100:.1f}% (平均穿损={l0.get('avg_sl_slippage_r', 0.0):.3f}R) | 剔Top2品种={l0.get('net_2t_r_ex_top2_symbols', 0.0):+.2f}R / 15品种中位={l0.get('constitutional_15_symbol_median_net_2t_r', 0.0):+.2f}R",
        f"[L1 第零刀·无量纲摩擦分层与FSM体检] Tier-A(1t成本<=8%R)={l1['Tier-A']['2t']['net_r']:+.2f}R ({l1['Tier-A']['n_trades']}笔) | Tier-B(8%~15%R)={l1['Tier-B']['2t']['net_r']:+.2f}R | Tier-C(>15%R)={l1['Tier-C']['2t']['net_r']:+.2f}R | FSM体检={fsm_brief}",
        f"[L2 第一刀·白盒砍废单] 规则={l2['selected_rule']['description_cn']} | 黄金样本必过={anc['kept_count']}/{anc['n_golden_anchors']} (100%={anc['all_100pct_passed']}) | 会做留存={zpj['would_take_kept']}/{zpj['would_take_total']} ({zpj['would_take_retention_rate']}) | 会跳过拦截={zpj['would_skip_blocked']}/{zpj['would_skip_total']} | 前5%肥尾留存={l2['top5pct_fat_tail_r_retention']*100:.1f}% | WRC/SPA={wrc.get('gate_passed')}",
        f"[L3 第二刀·Scratch+50%拆仓+CUSUM] 选定={l3['frozen_config']['selected_mode']} (k*={l3['frozen_config']['best_k_star']}) | 子线先触-1R拦截反作弊数={l3['intrabar_sl_blocked_scratch_count']} | 原离场2t={l3['arms'].get('original_exit', {}).get('2t', {}).get('net_r', 0.0):+.2f}R vs 组合2t={l3['arms'].get('combined_scratch_split50_cusum', {}).get('2t', {}).get('net_r', 0.0):+.2f}R",
        f"[L4 跨牛熊独立段盲测] 2023-2024拟合={l4['dev_2023_2024']['l3_net_2t_r']:+.2f}R | 2016-2022独立盲测={b_l4['l3_net_2t_r']:+.2f}R ({b_l4['n_trades']}笔, 较L0增量={b_l4.get('delta_vs_l0_net_2t_r', 0.0):+.2f}R, MAR={b_l4.get('mar_r', 0.0):.2f}, 最长回撤={b_l4.get('max_dd_duration_days', 0.0):.1f}天, 剔Top5%={b_l4.get('l3_net_2t_r_ex_top5pct', 0.0):+.2f}R) | 2016-2024全9年={f_l4['l3_net_2t_r']:+.2f}R ({f_l4['n_trades']}笔, 真止损率={f_l4.get('true_sl_rate', 0.0)*100:.1f}%/穿损={f_l4.get('avg_sl_slippage_r', 0.0):.3f}R, 剔Top2品种={f_l4.get('net_2t_r_ex_top2_symbols', 0.0):+.2f}R/15品种中位={f_l4.get('constitutional_15_symbol_median_net_2t_r', 0.0):+.2f}R)",
        f"[自由参数账本] 合计自由参数={fp.get('n_free_parameters', 0)} (<=5合规={fp.get('within_constitutional_limit_le5', True)}) | 防窥探声明：严格截断 <= 2024-12-31 | 国内仅限宪法15标准品种真实主力单合约（0 au/ag） | 2025/2026 弹匣消耗 = 0",
    ]
    return "\n".join(lines) + "\n"


def run_native_double_knife_distillation(
    *,
    task_id: str,
    base_table: Any,
    base_table_loader: Callable[[], Any] | None = None,
    approval_receipt: Mapping[str, Any] | Path | str | None,
    strategy_id_or_path: str | Path | None = None,
    signal_fn: SignalCallback | None = None,
    expected_session_hash: str | None = None,
    review_queue: Mapping[str, Any] | Path | str | None = None,
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    ledger_path: Path | str | None = None,
    fms: tuple[int, int, int] = (10, 20, 35),
    anchor_seeds: Sequence[str | Path | Mapping[str, Any]] | None = None,
    fsm_preset: str = "core4_plus_native",
    mount_regimes: Sequence[str] | str | None = None,
    diagnose_all_fsms: bool = False,
    domestic_archive: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str | None = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    samples_root: Path | str = "strategy-research-v2",
    record_to_ledger: bool = True,
    min_would_take_retention: float = MIN_WOULD_TAKE_RETENTION_FLOOR,
    min_fat_tail_retention: float = MIN_FAT_TAIL_RETENTION_FLOOR,
    strict_label_bridge: bool = True,
    n_boot_wrc: int = 400,
) -> dict[str, Any]:
    """Channel A Stage 2: Approval-Gated Native Ledger `L0 -> L4` Double-Knife Distillation Waterfall."""
    from .wide_context_features import compute_process_trajectory_84d, summarize_trajectory_derivatives

    # 1. MANDATORY STAGE 1 APPROVAL RECEIPT GATE
    verified_receipt = verify_stage2_approval_receipt(
        approval_receipt, review_queue=review_queue, expected_channel="strategy_distill",
        expected_session_hash=expected_session_hash,
        expected_task_id=task_id,
    )
    signal_labels: dict[str, str] = verified_receipt["signal_labels"]

    # 2. RESOLVE STRATEGY, MOUNTED FSMs & GOLDEN ANCHORS (`Anchor Must-Pass`)
    adapter = resolve_strategy_adapter(strategy_id_or_path, signal_fn=signal_fn, fms=fms)
    reviewed_queue = verified_receipt.pop("review_queue")
    reviewed_anchor = reviewed_queue["seed_anchor"]
    visual_count = reviewed_anchor.get("post_2024_anchors_visual_only_count")
    funnel = reviewed_queue.get("funnel")
    if not isinstance(funnel, Mapping) or type(visual_count) is not int or funnel.get("post_2024_anchors_visual_only_count") != visual_count:
        raise Stage2ApprovalRequiredError("Rescan the native queue to bind the visual anchor count.", reason="queue_mismatch")
    if visual_count != 0:
        raise LeakageGuardError("Post-2024 visual anchors cannot authorize Stage 2 distillation.")
    if reviewed_anchor.get("fms") != list(fms) or reviewed_anchor.get("strategy_id") != adapter.strategy_id:
        raise Stage2ApprovalRequiredError("Reviewed strategy or FMS differs from requested strategy.", reason="queue_mismatch")
    base_exit_key = _resolve_baseline_exit_key(adapter.exit_scheme)
    if anchor_seeds and fsm_preset == "auto_positive" and mount_regimes is None:
        if reviewed_anchor.get("fsm_mount_mode") != "auto_positive":
            raise Stage2ApprovalRequiredError("FSM mount mode differs from review.", reason="queue_mismatch")
        # Freeze the specific FSMs selected during the reviewed Stage 1 probe.
        mounted_fsms = reviewed_anchor.get("mounted_fsms")
    else:
        mounted_fsms = list(resolve_mounted_fsm_ids(
            fsm_preset=fsm_preset, mount_regimes=mount_regimes, resolved_strategy_path=adapter.resolved_path))
    if (not isinstance(mounted_fsms, list) or mounted_fsms != reviewed_anchor.get("mounted_fsms")
            or any(fid not in FSM_FEATURE_REGISTRY for fid in mounted_fsms)):
        raise Stage2ApprovalRequiredError("Mounted FSMs differ from review.", reason="queue_mismatch")
    standby_fsms = [fid for fid in FSM_FEATURE_REGISTRY if fid not in mounted_fsms] if diagnose_all_fsms else []
    eval_fsm_ids = mounted_fsms + standby_fsms

    # P-09 HARD LOCK: Stage 2 strictly forbids >= 2025-01-01 golden anchors (`allow_post_2024_anchors=False`)!
    golden_anchors = (
        _resolve_golden_anchor_representations(
            anchor_seeds,
            fms=fms,
            mounted_fsm_ids=eval_fsm_ids,
            domestic_archive=domestic_archive,
            mt4_sqlite=mt4_sqlite,
            samples_root=samples_root,
            allow_post_2024_anchors=False,
        )
        if anchor_seeds
        else []
    )

    if (reviewed_anchor.get("golden_anchor_ids") != [a["anchor_id"] for a in golden_anchors]
            or reviewed_anchor.get("golden_anchor_coordinates") != _anchor_coordinates(golden_anchors)):
        raise Stage2ApprovalRequiredError("Golden anchors differ from reviewed queue.", reason="queue_mismatch")

    if base_table is None and base_table_loader is not None:
        base_table = base_table_loader()
    valid_entries, excluded_syms, excluded_idx_cnt = _iter_validated_domestic_entries(
        base_table, allow_index_for_stage1=False
    )
    # Retain validated <=2024 domestic futures_index entries strictly as read-only higher-TF context pool.
    multitf_lookup_s2, _, _ = _iter_validated_domestic_entries(
        base_table, allow_index_for_stage1=True
    )

    native_trades: list[dict[str, Any]] = []
    max_close_ts = 0

    for ent in valid_entries:
        cache = ent.cache
        norm_sym = _normalize_domestic_sym(ent.symbol)
        ser = _cache_to_ohlcv_series(
            cache, symbol=norm_sym, contract_id=str(ent.contract_id), timeframe=str(ent.timeframe), is_mt4=False
        )
        sub_ser = None
        if sub_series_map is not None:
            sub_ser = (
                sub_series_map.get((str(ent.contract_id), str(ent.timeframe)))
                or sub_series_map.get((str(ent.symbol), str(ent.timeframe)))
                or sub_series_map.get((norm_sym, str(ent.timeframe)))
            )

        if adapter.emit_signals_multitf is not None and adapter.has_regime_gate:
            bars_by_tf_s2 = _build_causal_multitf_bars_map(
                multitf_lookup_s2,
                ent,
                norm_sym,
                _cache_to_bar_dicts(cache),
                allow_higher_tf_index_fallback=True,
            )
            emitted = adapter.emit_signals_multitf(norm_sym, str(ent.timeframe), cache, bars_by_tf_s2)
        else:
            emitted = adapter.emit_signals(norm_sym, str(ent.timeframe), cache)
        emitted = _filter_warmup_emitted(
            emitted,
            cache,
            dominant_start_ts=getattr(ent, "dominant_start_ts", None),
            dominant_end_excl=getattr(ent, "dominant_end_excl", None),
        )
        valid_emitted: list[tuple[int, int, float | None]] = []
        for bar_idx, sgn, sl_p in emitted:
            if bar_idx < 0 or bar_idx + 1 >= cache.n:
                continue
            close_ts_i = int(cache.close_ts[bar_idx])
            if close_ts_i >= int(DESIGN_2025_START_TS):
                raise LeakageGuardError(
                    f"Post-2024 native trade blocked: {norm_sym} {ent.timeframe} close_ts={close_ts_i}"
                )
            valid_emitted.append((int(bar_idx), int(sgn), sl_p))

        if not valid_emitted:
            continue

        q_pairs = [(b_i, s_i) for b_i, s_i, _ in valid_emitted]
        fsm_cols_entry = (
            {fid: FSM_FEATURE_REGISTRY[fid].extract_fn(cache, q_pairs, fms) for fid in eval_fsm_ids}
            if eval_fsm_ids
            else {}
        )

        for loc_k, (bar_idx, sgn, sl_p) in enumerate(valid_emitted):
            close_ts_i = int(cache.close_ts[bar_idx])
            max_close_ts = max(max_close_ts, close_ts_i)

            sim = _simulate_single_event_all_exits(
                ser,
                cache,
                bar_idx,
                sgn,
                fms,
                sub_series=sub_ser,
                explicit_sl_price=sl_p,
            )
            if sim is None:
                continue

            f18 = compute_wide_context_18d(cache, bar_idx, sgn, fms)
            t84 = compute_process_trajectory_84d(cache, bar_idx, sgn, fms)
            derivs = summarize_trajectory_derivatives(t84)
            cusum_val = float(compute_cusum_breakout_surge(cache, bar_idx, sgn, fms))
            feat_22 = np.concatenate(
                [
                    np.asarray(f18, dtype=np.float64),
                    np.array(
                        [
                            derivs["traj_cohesion_duration"],
                            derivs["traj_slope_smoothness"],
                            derivs["traj_slow_adherence"],
                            cusum_val,
                        ],
                        dtype=np.float64,
                    ),
                ]
            )
            fsm_dict_row = {fid: float(fsm_cols_entry[fid][loc_k]) for fid in eval_fsm_ids}
            open_ts_i = int(cache.open_ts[bar_idx])
            sig_id = _make_native_signal_id(adapter.strategy_id, norm_sym, str(ent.timeframe), open_ts_i, sgn)
            yr = int(dt.datetime.fromtimestamp(close_ts_i, tz=dt.timezone.utc).year)

            native_trades.append(
                {
                    "signal_id": sig_id,
                    "symbol": norm_sym,
                    "contract_id": str(ent.contract_id),
                    "timeframe": str(ent.timeframe),
                    "bar_idx": int(bar_idx),
                    "open_ts": open_ts_i,
                    "close_ts": close_ts_i,
                    "year": yr,
                    "sgn": int(sgn),
                    "features_22": feat_22,
                    "fsm_features": fsm_dict_row,
                    "cusum_breakout_surge": cusum_val,
                    **sim,
                }
            )

    raw_native_trades = sorted(
        native_trades,
        key=lambda t: (int(t["close_ts"]), str(t["symbol"]), int(t["bar_idx"])),
    )
    n_raw_signals = len(raw_native_trades)
    # P-13 FIX: Enforce causal independent-event holding-window deduplication per `(symbol, sgn)` at L0 entry!
    native_trades, n_overlap_dropped = _deduplicate_independent_trades(
        raw_native_trades,
        exit_key=base_exit_key,
    )
    n_total = len(native_trades)

    # ---------------- L0: Original Baseline (Independent-Event Deduplicated + Strategy Native Exit) ----------------
    l0_exits = [t["exits"][base_exit_key] for t in native_trades]
    l0_c7 = _compute_constitutional_7_metrics(
        native_trades,
        l0_exits,
        n_raw_signals=n_raw_signals,
        n_overlap_dropped=n_overlap_dropped,
    )
    r2_all = np.array([float(ex["net_2t_r"]) for ex in l0_exits], dtype=np.float64)
    top5_k = max(1, int(np.ceil(0.05 * n_total))) if n_total > 0 else 0
    top5_sum = float(np.sum(np.sort(r2_all)[::-1][:top5_k])) if top5_k > 0 else 0.0
    l0_dict = {
        **l0_c7,
        "baseline_exit_scheme": base_exit_key,
        "adapter_exit_scheme": str(adapter.exit_scheme),
        "top5pct_fat_tail_sum_r": round(top5_sum, 4),
        "domestic_symbols_included": sorted({t["symbol"] for t in native_trades}),
        "excluded_domestic_symbols": excluded_syms,
        "excluded_domestic_index_count": int(excluded_idx_cnt),
    }

    # ---------------- L1: Knife 0 — Dimensionless Friction Tiering (C.9) + Mounted FSM Single-Soldier Audit ----------------
    def _tier_summary(pred: Callable[[Mapping[str, Any]], bool]) -> dict[str, Any]:
        sub = [t for t in native_trades if pred(t)]
        if not sub:
            return _summarize_r_array(np.empty(0), np.empty(0), np.empty(0))
        a0 = np.array([t["exits"][base_exit_key]["net_0t_r"] for t in sub], dtype=np.float64)
        a1 = np.array([t["exits"][base_exit_key]["net_1t_r"] for t in sub], dtype=np.float64)
        a2 = np.array([t["exits"][base_exit_key]["net_2t_r"] for t in sub], dtype=np.float64)
        return _summarize_r_array(a0, a1, a2)

    # Good trade: stop-truncated 16-bar MFE >= +1.8R & 4-bar MAE < 0.8R; Waste trade: 16-bar MFE < +0.6R
    # P-02 HARD LOCK: L1 FSM Single-Soldier Audit & `--diagnose-all-fsms` Standby Promotion
    # run STRICTLY on `2023-2024` dev trades (ZERO peeking at `2016-2022` blind history!).
    dev_trades_l0 = [t for t in native_trades if int(t["year"]) in (2023, 2024)]
    r2_dev_l0 = np.array([t["exits"][base_exit_key]["net_2t_r"] for t in dev_trades_l0], dtype=np.float64)
    good_mask_dev = np.array(
        [
            float(t["horizons"][16]["mfe_r"]) >= 1.80 and float(t["horizons"][4]["mae_r"]) < 0.80
            for t in dev_trades_l0
        ],
        dtype=bool,
    )
    waste_mask_dev = np.array([float(t["horizons"][16]["mfe_r"]) < 0.60 for t in dev_trades_l0], dtype=bool)
    fsm_soldier_audit: list[dict[str, Any]] = []
    for fid in mounted_fsms:
        col_f = np.array([t["fsm_features"][fid] for t in dev_trades_l0], dtype=np.float64) if dev_trades_l0 else np.empty(0)
        fsm_soldier_audit.append(
            _evaluate_fsm_single_soldier_audit(col_f, good_mask_dev, waste_mask_dev, r2_dev_l0, FSM_FEATURE_REGISTRY[fid])
        )

    # Optional `--diagnose-all-fsms` standby diagnostic table (STRICTLY on `2023-2024` dev trades!)
    standby_diagnostic: list[dict[str, Any]] = []
    promoted_standby_fsm: str | None = None
    effective_ledger = ledger_path if ledger_path is not None else DEFAULT_EVOLUTION_LEDGER
    if diagnose_all_fsms and standby_fsms:
        core_mat = (
            np.column_stack([[t["fsm_features"][fid] for t in dev_trades_l0] for fid in mounted_fsms])
            if (mounted_fsms and dev_trades_l0)
            else np.zeros((len(dev_trades_l0), 0))
        )
        best_lift = 0.05
        for sfid in standby_fsms:
            scol = np.array([t["fsm_features"][sfid] for t in dev_trades_l0], dtype=np.float64) if dev_trades_l0 else np.empty(0)
            aud_s = _evaluate_fsm_single_soldier_audit(
                scol, good_mask_dev, waste_mask_dev, r2_dev_l0, FSM_FEATURE_REGISTRY[sfid]
            )
            max_rho = 0.0
            if dev_trades_l0 and core_mat.shape[1] > 0 and float(np.std(scol)) > 1e-9:
                for c_j in range(core_mat.shape[1]):
                    if float(np.std(core_mat[:, c_j])) > 1e-9:
                        max_rho = max(max_rho, abs(float(np.corrcoef(scol, core_mat[:, c_j])[0, 1])))
            anc_ok = True
            if golden_anchors:
                idx_sf = eval_fsm_ids.index(sfid)
                for ga in golden_anchors:
                    gv = float(ga["fsm_vec"][idx_sf])
                    if (FSM_FEATURE_REGISTRY[sfid].role == "veto" and gv < -0.5) or (
                        FSM_FEATURE_REGISTRY[sfid].role != "veto" and gv <= 0.0
                    ):
                        anc_ok = False
                        break
            aud_s["max_abs_rho_vs_core"] = round(max_rho, 4)
            aud_s["golden_anchor_100pct_pass"] = anc_ok
            standby_diagnostic.append(aud_s)
            if dev_trades_l0 and anc_ok and max_rho < 0.70 and float(aud_s["net_purity_lift"]) > best_lift:
                best_lift = float(aud_s["net_purity_lift"])
                promoted_standby_fsm = sfid

        if promoted_standby_fsm is not None:
            mounted_fsms.append(promoted_standby_fsm)

    active_feature_names: tuple[str, ...] = tuple(NATIVE_DISTILL_FEATURE_NAMES) + tuple(
        f"fsm:{fid}" for fid in mounted_fsms
    )
    active_feature_cn: dict[str, str] = {
        **NATIVE_DISTILL_FEATURE_CN,
        **{f"fsm:{fid}": FSM_FEATURE_REGISTRY[fid].cn_name for fid in mounted_fsms},
    }

    def _build_full_x(rows: Sequence[Mapping[str, Any]]) -> np.ndarray:
        if not rows:
            return np.empty((0, len(active_feature_names)), dtype=np.float64)
        b22 = np.vstack([r["features_22"] for r in rows])
        if not mounted_fsms:
            return b22
        fmat = np.column_stack([[float(r["fsm_features"][fid]) for r in rows] for fid in mounted_fsms])
        return np.hstack([b22, fmat])

    X_anchors_active: np.ndarray | None = None
    if golden_anchors:
        anc_rows = []
        for ga in golden_anchors:
            base22 = ga["features_full"][: len(NATIVE_DISTILL_FEATURE_NAMES)]
            if mounted_fsms:
                f_part = np.array([float(ga["fsm_vec"][eval_fsm_ids.index(fid)]) for fid in mounted_fsms], dtype=np.float64)
                anc_rows.append(np.concatenate([base22, f_part]))
            else:
                anc_rows.append(base22)
        X_anchors_active = np.vstack(anc_rows)

    l1_dict = {
        "Tier-A": _tier_summary(lambda t: t["friction_tier"] == "Tier-A"),
        "Tier-B": _tier_summary(lambda t: t["friction_tier"] == "Tier-B"),
        "Tier-C": _tier_summary(lambda t: t["friction_tier"] == "Tier-C"),
        "ex_tier_c_ge10": _tier_summary(lambda t: t["friction_tier"] != "Tier-C"),
        "tier_a_only_ge16": _tier_summary(lambda t: t["friction_tier"] == "Tier-A"),
        "friction_tier_basis": "dimensionless_cost_1t_r",
        "friction_tier_a_max_cost_1t_r": float(FRICTION_TIER_A_MAX_COST_1T_R),
        "friction_tier_b_max_cost_1t_r": float(FRICTION_TIER_B_MAX_COST_1T_R),
        "mounted_fsms": list(mounted_fsms),
        "promoted_standby_fsm": promoted_standby_fsm,
        "fsm_audit_period": "2023-2024",
        "fsm_audit_n_dev_trades": len(dev_trades_l0),
        "fsm_single_soldier_audit": fsm_soldier_audit,
        "standby_fsm_diagnostic": standby_diagnostic,
    }

    # C.9 FIX: Dimensionless Tier-C filter (`cost_1t_r <= 0.15`), frozen strictly from `2023-2024` dev trades!
    l1_apply_ex_tier_c = (not dev_trades_l0) or any(t["friction_tier"] != "Tier-C" for t in dev_trades_l0)
    l1_trades = [t for t in native_trades if t["friction_tier"] != "Tier-C"] if l1_apply_ex_tier_c else list(native_trades)
    raw_l1_trades = (
        [t for t in raw_native_trades if t["friction_tier"] != "Tier-C"]
        if l1_apply_ex_tier_c
        else list(raw_native_trades)
    )

    # P-03 FIX: Bridge Stage 1 labels onto emitted signals (features/IDs only, ZERO PnL) so ZPJ's visual labels
    # are never lost to holding-window overlap, while all PnL/CV/WRC/L4 metrics use independent deduplicated trades!
    bridged_signal_labels, label_bridge_audit = _bridge_stage1_labels_to_native_trades(signal_labels, raw_l1_trades)
    if (
        strict_label_bridge
        and label_bridge_audit["provided_would_take_total"] > 0
        and (
            label_bridge_audit["matched_would_take_total"] == 0
            or float(label_bridge_audit["would_take_match_rate"]) < MIN_STAGE1_LABEL_BRIDGE_MATCH_RATE - 1e-12
        )
    ):
        raise Stage2LabelBridgeError(
            f"Stage 2 blocked (P-03 label bridge guard): Stage 1 provided "
            f"{label_bridge_audit['provided_would_take_total']} 'would_take' labels, but only "
            f"{label_bridge_audit['matched_would_take_total']} matched Stage 2 domestic real-contract trades "
            f"(match_rate={label_bridge_audit['would_take_match_rate']:.2%} < {MIN_STAGE1_LABEL_BRIDGE_MATCH_RATE:.0%}).",
            provided_would_take=label_bridge_audit["provided_would_take_total"],
            matched_would_take=label_bridge_audit["matched_would_take_total"],
            match_rate=float(label_bridge_audit["would_take_match_rate"]),
        )

    # ---------------- L2: Knife 1 — Purged CV Monotonic 1D White-Box Filter + Anchor Must-Pass + ZPJ + WRC/SPA ----------------
    X_l1 = _build_full_x(l1_trades)
    X_raw_l1 = _build_full_x(raw_l1_trades)
    r0_l1 = np.array([t["exits"][base_exit_key]["net_0t_r"] for t in l1_trades], dtype=np.float64)
    r1_l1 = np.array([t["exits"][base_exit_key]["net_1t_r"] for t in l1_trades], dtype=np.float64)
    r2_l1 = np.array([t["exits"][base_exit_key]["net_2t_r"] for t in l1_trades], dtype=np.float64)
    ts_l1 = np.array([int(t["close_ts"]) for t in l1_trades], dtype=np.int64)
    exit_ts_l1 = np.array([int(t["exits"][base_exit_key]["exit_ts"]) for t in l1_trades], dtype=np.int64)
    sids_l1 = [str(t["signal_id"]) for t in l1_trades]
    sids_raw_l1 = [str(t["signal_id"]) for t in raw_l1_trades]
    years_l1 = np.array([int(t["year"]) for t in l1_trades], dtype=np.int32)

    # P-02 HARD LOCK: NEVER fall back to `2016-2022` blind trades when `n_dev < 8`!
    dev_mask_l1 = (years_l1 == 2023) | (years_l1 == 2024)
    n_dev_l1 = int(np.sum(dev_mask_l1))
    fit_period = "2023-2024" if n_dev_l1 >= 8 else "insufficient_dev_2023_2024"

    l2_rule, l2_meta = _fit_l2_whitebox_filter(
        X_dev=X_l1[dev_mask_l1],
        r2_dev=r2_l1[dev_mask_l1],
        close_ts_dev=ts_l1[dev_mask_l1],
        entry_ts_dev=ts_l1[dev_mask_l1],
        exit_ts_dev=exit_ts_l1[dev_mask_l1],
        signal_ids_dev=[sids_l1[i] for i in np.flatnonzero(dev_mask_l1).tolist()],
        signal_labels=bridged_signal_labels,
        X_all=X_raw_l1,
        r2_all=None,
        signal_ids_all=sids_raw_l1,
        feature_names=active_feature_names,
        feature_cn_map=active_feature_cn,
        X_golden_anchors=X_anchors_active,
        golden_anchor_ids=[a["anchor_id"] for a in golden_anchors],
        min_would_take_retention=min_would_take_retention,
        min_fat_tail_retention=min_fat_tail_retention,
        ledger_path=effective_ledger,
        task_id=task_id,
        strategy_id=adapter.strategy_id,
        record_to_ledger=record_to_ledger,
        n_boot_wrc=n_boot_wrc,
    )
    keep_l2 = l2_rule.predict_keep_mask(X_l1) if len(l1_trades) > 0 else np.zeros(0, dtype=bool)
    l2_trades = [t for t, k in zip(l1_trades, keep_l2.tolist()) if k]
    l2_perf = _summarize_r_array(
        np.where(keep_l2, r0_l1, 0.0),
        np.where(keep_l2, r1_l1, 0.0),
        np.where(keep_l2, r2_l1, 0.0),
        baseline_r2=r2_l1,
    ) if len(l1_trades) > 0 else _summarize_r_array(np.empty(0), np.empty(0), np.empty(0))
    l2_dict = {
        "fit_period": fit_period,
        "n_dev_2023_2024": n_dev_l1,
        "n_in": len(l1_trades),
        "n_kept": len(l2_trades),
        "n_blocked": len(l1_trades) - len(l2_trades),
        "mounted_fsms": list(mounted_fsms),
        "label_bridge_audit": label_bridge_audit,
        "performance": l2_perf,
        **l2_meta,
    }

    # ---------------- L3: Knife 2 — Sub-Bar Locked Scratch + 50% Split + >=1.5R CUSUM ----------------
    # P-02 HARD LOCK: NEVER fall back to `2016-2022` blind trades when `n_dev_l2 < 4`!
    years_l2 = np.array([int(t["year"]) for t in l2_trades], dtype=np.int32)
    dev_mask_l2 = (years_l2 == 2023) | (years_l2 == 2024)
    n_dev_l2 = int(np.sum(dev_mask_l2))
    frozen_l3_cfg, l3_dict = _evaluate_l3_knife2(
        l2_trades,
        dev_mask_l2,
        min_fat_tail_retention=min_fat_tail_retention,
        base_exit_key=base_exit_key,
    )

    # ---------------- L4: Cross-Cycle Independent Blind Check (2016-2022 & 2016-2024) ----------------
    def _eval_l4_segment(seg_trades_all: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        if not seg_trades_all:
            empty_c7 = _compute_constitutional_7_metrics([], [])
            return {
                "n_trades": 0,
                "n_kept_after_l1_l2": 0,
                "l0_net_2t_r": 0.0,
                "l2_net_2t_r": 0.0,
                "l3_net_0t_r": 0.0,
                "l3_net_1t_r": 0.0,
                "l3_net_2t_r": 0.0,
                "l3_net_2t_r_ex_top5pct": 0.0,
                "l3_winsorized_95_2t_r": 0.0,
                "l3_max_dd_2t_r": 0.0,
                "delta_vs_l0_net_2t_r": 0.0,
                "top5pct_fat_tail_retention": 1.0,
                **{k: v for k, v in empty_c7.items() if k not in ("n_trades", "net_0t_r", "net_1t_r", "net_2t_r", "max_dd_2t_r", "winsorized_95_2t_r", "net_2t_r_ex_top5pct")},
            }
        l0_r2_seg = np.array([t["exits"][base_exit_key]["net_2t_r"] for t in seg_trades_all], dtype=np.float64)
        X_seg = _build_full_x(seg_trades_all)
        # Apply FROZEN L1 + L2 rule (zero refit!)
        l1_ok = (
            np.array([t["friction_tier"] != "Tier-C" for t in seg_trades_all], dtype=bool)
            if l1_apply_ex_tier_c
            else np.ones(len(seg_trades_all), dtype=bool)
        )
        l2_ok = l2_rule.predict_keep_mask(X_seg)
        kept_mask = l1_ok & l2_ok

        l2_r2_seg = np.where(kept_mask, l0_r2_seg, 0.0)
        sel_mode = str(frozen_l3_cfg["selected_mode"])
        k_star = int(frozen_l3_cfg["best_k_star"])

        l3_r0_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        l3_r1_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        l3_r2_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        kept_trades_seg: list[Mapping[str, Any]] = []
        kept_exits_seg: list[Mapping[str, Any]] = []
        for i, t in enumerate(seg_trades_all):
            if not bool(kept_mask[i]):
                continue
            if sel_mode == "combined_scratch_split50_cusum":
                # P-04 FIX: Execute the actual frozen `best_k_star` from `combined_k_table`, NOT hardcoded k=3!
                ctbl = t.get("combined_k_table")
                ex = (ctbl.get(k_star) if isinstance(ctbl, Mapping) else None) or t["exits"]["trial_scratch_split50_cusum"]
            elif sel_mode == "scratch_only_best_k":
                sk = t["scratch_k_table"].get(k_star)
                if (
                    sk is not None
                    and not sk["blocked_by_intrabar_sl"]
                    and sk["alive"]
                    and float(sk["unrealized_net_r"]) <= float(frozen_l3_cfg["scratch_unrealized_thr"])
                    and float(sk["mfe_to_k_r"]) < float(frozen_l3_cfg["scratch_mfe_thr"])
                ):
                    ex = {
                        "raw_0t_r": float(sk["net_0t_r"]),
                        "net_0t_r": float(sk["net_0t_r"]),
                        "net_1t_r": float(sk["net_1t_r"]),
                        "net_2t_r": float(sk["net_2t_r"]),
                        "exit_reason": "scratch",
                        "exit_ts": int(t["close_ts"]) + int(k_star) * _tf_to_seconds_approx(str(t["timeframe"])),
                    }
                else:
                    ex = t["exits"][base_exit_key]
            else:
                ex = t["exits"][base_exit_key]
            l3_r0_seg[i] = float(ex["net_0t_r"])
            l3_r1_seg[i] = float(ex["net_1t_r"])
            l3_r2_seg[i] = float(ex["net_2t_r"])
            kept_trades_seg.append(t)
            kept_exits_seg.append(ex)

        l0_sum_seg = float(np.sum(l0_r2_seg))
        c7_seg = _compute_constitutional_7_metrics(
            kept_trades_seg,
            kept_exits_seg,
            baseline_net_2t_r=l0_sum_seg,
        )
        return {
            "n_trades": len(seg_trades_all),
            "n_kept_after_l1_l2": int(np.sum(kept_mask)),
            "l0_net_2t_r": round(l0_sum_seg, 4),
            "l2_net_2t_r": round(float(np.sum(l2_r2_seg)), 4),
            "l3_net_0t_r": round(float(np.sum(l3_r0_seg)), 4),
            "l3_net_1t_r": round(float(np.sum(l3_r1_seg)), 4),
            "l3_net_2t_r": round(float(np.sum(l3_r2_seg)), 4),
            "l3_net_2t_r_ex_top5pct": c7_seg["net_2t_r_ex_top5pct"],
            "l3_winsorized_95_2t_r": c7_seg["winsorized_95_2t_r"],
            "l3_max_dd_2t_r": c7_seg["max_dd_2t_r"],
            "delta_vs_l0_net_2t_r": round(float(np.sum(l3_r2_seg)) - l0_sum_seg, 4),
            "top5pct_fat_tail_retention": round(_compute_fat_tail_retention(l0_r2_seg, l3_r2_seg, top_pct=0.05), 4),
            "mar_r": c7_seg["mar_r"],
            "max_dd_duration_trades": c7_seg["max_dd_duration_trades"],
            "max_dd_duration_days": c7_seg["max_dd_duration_days"],
            "true_sl_count": c7_seg["true_sl_count"],
            "true_sl_rate": c7_seg["true_sl_rate"],
            "avg_sl_slippage_r": c7_seg["avg_sl_slippage_r"],
            "avg_sl_realized_2t_r": c7_seg["avg_sl_realized_2t_r"],
            "by_symbol_tf": c7_seg["by_symbol_tf"],
            "by_symbol": c7_seg["by_symbol"],
            "net_2t_r_ex_top2_symbols": c7_seg["net_2t_r_ex_top2_symbols"],
            "symbol_median_net_2t_r": c7_seg["symbol_median_net_2t_r"],
            "constitutional_15_symbol_median_net_2t_r": c7_seg["constitutional_15_symbol_median_net_2t_r"],
        }

    dev_23_24 = [t for t in native_trades if t["year"] in (2023, 2024)]
    blind_16_22 = [t for t in native_trades if 2016 <= t["year"] <= 2022]
    full_16_24 = [t for t in native_trades if 2016 <= t["year"] <= 2024]
    by_year: dict[str, Any] = {}
    for yr_val in sorted({t["year"] for t in full_16_24}):
        by_year[str(yr_val)] = _eval_l4_segment([t for t in full_16_24 if t["year"] == yr_val])

    # Explicit Free-Parameter Accounting Ledger (AGENTS.md Iron Rule 4: <= 5 free params per module)
    free_params: list[dict[str, Any]] = [
        {
            "module": "L1_friction_guard",
            "name": "max_cost_1t_r",
            "value": float(FRICTION_TIER_B_MAX_COST_1T_R),
            "fitted": False,
            "note": "Fixed dimensionless friction ceiling (15% of 1R)",
        }
    ]
    if l2_rule.rule_type != "noop":
        free_params.append(
            {
                "module": "L2_entry_filter",
                "name": str(l2_rule.feature_names[0]) if l2_rule.feature_names else l2_rule.rule_id,
                "value": l2_rule.threshold,
                "fitted": True,
                "note": l2_rule.description_cn,
            }
        )
    if str(frozen_l3_cfg["selected_mode"]) != "original_exit":
        free_params.append(
            {
                "module": "L3_exit_knife2",
                "name": "scratch_k_star",
                "value": int(frozen_l3_cfg["best_k_star"]),
                "fitted": True,
                "note": f"Selected mode={frozen_l3_cfg['selected_mode']}",
            }
        )
    free_parameters_ledger = {
        "n_free_parameters": len(free_params),
        "n_fitted_parameters": sum(1 for p in free_params if p["fitted"]),
        "within_constitutional_limit_le5": bool(len(free_params) <= 5),
        "parameters": free_params,
    }

    dev_sufficient_l2 = n_dev_l1 >= 8
    dev_sufficient_l3 = n_dev_l2 >= 4
    l4_dict = {
        "parameters_frozen_from_dev_2023_2024": bool(dev_sufficient_l2 and dev_sufficient_l3),
        "dev_sample_sufficient_l2": bool(dev_sufficient_l2),
        "dev_sample_sufficient_l3": bool(dev_sufficient_l3),
        "n_dev_l1_trades": int(n_dev_l1),
        "n_dev_l2_trades": int(n_dev_l2),
        "blind_2016_2022_zero_leakage_enforced": True,
        "baseline_exit_scheme": base_exit_key,
        "frozen_l2_rule": l2_rule.to_dict(),
        "frozen_l3_config": frozen_l3_cfg,
        "dev_2023_2024": _eval_l4_segment(dev_23_24),
        "blind_2016_2022": _eval_l4_segment(blind_16_22),
        "full_2016_2024": _eval_l4_segment(full_16_24),
        "by_year": by_year,
    }

    res: dict[str, Any] = {
        "schema": "sop_v31_native_double_knife_distillation_v1",
        "stage": "stage2_distill",
        "channel": "strategy_distill",
        "task_id": str(task_id),
        "strategy_id": adapter.strategy_id,
        "strategy_source": adapter.source_kind,
        "resolved_strategy_path": adapter.resolved_path,
        "baseline_exit_scheme": base_exit_key,
        "approval_receipt_verified": True,
        "alignment_session_hash": verified_receipt["alignment_session_hash"],
        "free_parameters_ledger": free_parameters_ledger,
        "zero_leakage_declaration": {
            "history_end_date": "2024-12-31",
            "max_close_ts": int(max_close_ts),
            "design_2025_start_ts": int(DESIGN_2025_START_TS),
            "strictly_pre_2025": bool(max_close_ts < int(DESIGN_2025_START_TS)),
            "domestic_au_ag_excluded": True,
            "vault_cartridge_consumption": 0,
        },
        "L0": l0_dict,
        "L1": l1_dict,
        "L2": l2_dict,
        "L3": l3_dict,
        "L4": l4_dict,
    }
    res["waterfall_report_md"] = render_distillation_waterfall_md(res)
    return res


__all__ = [
    "ACTIVE_STRATEGIES_DIR",
    "ARCHIVED_STRATEGIES_DIR",
    "FROZEN_SNAPSHOT_DIR",
    "PRESET_STRATEGY_ALIASES",
    "NATIVE_DISTILL_FEATURE_NAMES",
    "NATIVE_DISTILL_FEATURE_CN",
    "MIN_WOULD_TAKE_RETENTION_FLOOR",
    "MIN_FAT_TAIL_RETENTION_FLOOR",
    "MIN_SAMPLES_FOR_LEARNED_FEATURE_WEIGHTS",
    "MIN_STAGE1_LABEL_BRIDGE_MATCH_RATE",
    "Stage2LabelBridgeError",
    "FSM_FEATURE_REGISTRY",
    "CORE4_FSM_IDS",
    "FsmFeatureEntry",
    "resolve_mounted_fsm_ids",
    "probe_all_fsms_on_anchors",
    "auto_select_positive_fsm_ids",
    "NativeStrategyAdapter",
    "WhiteBoxFilterRule",
    "resolve_strategy_adapter",
    "generate_native_stage1_alignment_queue",
    "run_native_double_knife_distillation",
    "render_distillation_waterfall_md",
]
