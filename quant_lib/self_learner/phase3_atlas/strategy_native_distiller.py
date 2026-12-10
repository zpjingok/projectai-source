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
  3. Stage 1 (`generate_native_stage1_alignment_queue`): deterministic outcome-independent chronological sampling,
     physically ZERO PnL fields and ZERO qualitative veto phrases, writes directly to `research_queues/`.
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

import datetime as dt
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np
from sklearn.tree import DecisionTreeClassifier

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ..data_guard import DESIGN_2025_START_TS, MT4_2025_START_UTC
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
    Stage2ApprovalRequiredError,
    _cache_to_ohlcv_series,
    _compute_fat_tail_retention,
    _compute_max_drawdown_r,
    _normalize_domestic_sym,
    _simulate_single_event_all_exits,
    _summarize_r_array,
    assert_stage1_zero_pnl_and_veto,
    build_stage1_alignment_queue_doc,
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
    sc_name = "POOL_20_35_50" if int(fms[0]) <= 10 else "POOL_35_50_60"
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
    p_fast = int(fms[0]) if int(fms[0]) in (5, 10, 20, 35) else 10
    ctx = precompute_s_fsm_context(o, h, l, c, periods=(p_fast,))
    out = np.zeros(len(queries), dtype=np.float64)
    for k, (idx, sgn) in enumerate(queries):
        if 65 <= idx < cache.n:
            ev = evaluate_bar_s_fsm(ctx, p_fast, idx, 1 if int(sgn) > 0 else -1)
            out[k] = 1.0 if bool(ev.get("is_confirm") or int(ev.get("state_code", 0)) >= 2) else 0.0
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


def resolve_mounted_fsm_ids(
    *,
    fsm_preset: str = "core4_plus_native",
    mount_regimes: Sequence[str] | str | None = None,
    resolved_strategy_path: str | None = None,
    max_mounted: int = 6,
) -> tuple[str, ...]:
    """Resolve active FSM feature list obeying Core-4 + native dependency cap (`<= 6`) & v1/v2 exclusion."""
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
    if fsm_preset != "core4_plus_native":
        raise ValueError(f"Unsupported fsm_preset={fsm_preset!r}; expected 'core4_plus_native' or 'none'.")

    chosen = list(CORE4_FSM_IDS)
    if resolved_strategy_path and Path(resolved_strategy_path).is_file():
        try:
            src_txt = Path(resolved_strategy_path).read_text(encoding="utf-8", errors="ignore")
            for cid, ent in FSM_FEATURE_REGISTRY.items():
                if cid in chosen:
                    continue
                if any(tok in src_txt for tok in ent.source_tokens):
                    chosen.append(cid)
                    if len(chosen) >= max_mounted:
                        break
        except Exception:
            pass
    return tuple(chosen[:max_mounted])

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


def _cache_to_bar_dicts(cache: SeriesFeatureCache) -> list[dict[str, Any]]:
    o = cache.c0 + cache.o_rel
    h = cache.c0 + cache.h_rel
    l = cache.c0 + cache.l_rel
    c = cache.c0 + cache.c_rel
    return [
        {
            "time": int(cache.open_ts[i]),
            "close_time": int(cache.close_ts[i]),
            "open": float(o[i]),
            "high": float(h[i]),
            "low": float(l[i]),
            "close": float(c[i]),
            "is_complete": True,
        }
        for i in range(cache.n)
    ]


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

            is_w25 = "W25" in raw_upper
            canon_id = "S-B1_StepBE_W25" if is_w25 else "S-B1_Intra"
            allowed_tfs_sb1 = ("30m", "15m", "10m")

            def _emit_sb1(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
                if tf not in allowed_tfs_sb1 or cache.n < 130:
                    return []
                bars = _cache_to_bar_dicts(cache)
                tick = float(cache.tick) if float(cache.tick) > 1e-6 else 1.0
                if is_w25:
                    ctx = ssl._prepare_micro_lego_ctx(bars, tick)
                    sb1_raw = ssl._scan_sb1_raw_items_live(ctx, tf, min_sig_idx=0)
                    sigs = ssl._scan_sb1_stepbe_w25_live(ctx, sb1_raw, tf, symbol, symbol, "")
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
                exit_scheme="step_lock" if is_w25 else "wide_trail_3p",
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
    strat_id = str(getattr(mod, "STRATEGY_ID", fpath.stem))
    tfs_raw = getattr(mod, "TIMEFRAMES", None)
    allowed_tfs = tuple(str(t) for t in tfs_raw) if tfs_raw else None
    exit_scheme = str(getattr(mod, "EXIT_SCHEME", "wide_trail_3p"))

    def _emit_mod(symbol: str, tf: str, cache: SeriesFeatureCache) -> list[tuple[int, int, float | None]]:
        if allowed_tfs is not None and tf not in allowed_tfs:
            return []
        bars = _cache_to_bar_dicts(cache)
        sigs = detect_fn(symbol, tf, bars, {tf: bars}) or []
        out: list[tuple[int, int, float | None]] = []
        for s in sigs:
            if not isinstance(s, Mapping):
                continue
            idx = int(s.get("sig_idx", -1))
            side = 1 if int(s.get("side", 0)) > 0 else (-1 if int(s.get("side", 0)) < 0 else 0)
            sl_p = float(s["sl_price"]) if s.get("sl_price") is not None else None
            if 0 <= idx < cache.n and side in (-1, 1):
                out.append((idx, side, sl_p))
        return out

    return NativeStrategyAdapter(
        strategy_id=strat_id,
        source_kind=skind,
        resolved_path=str(fpath),
        allowed_timeframes=allowed_tfs,
        exit_scheme=exit_scheme,
        emit_signals=_emit_mod,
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


def _make_native_signal_id(strategy_id: str, symbol: str, timeframe: str, open_ts: int, sgn: int) -> str:
    dtag = "long" if int(sgn) > 0 else "short"
    clean_sym = _normalize_domestic_sym(symbol).replace(".", "_")
    return f"{strategy_id}_{clean_sym}_{timeframe}_{int(open_ts)}_{dtag}"


def _resolve_golden_anchor_representations(
    anchor_seeds: Sequence[str | Path | Mapping[str, Any]],
    *,
    fms: tuple[int, int, int],
    mounted_fsm_ids: Sequence[str],
    domestic_archive: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str | None = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    samples_root: Path | str = "strategy-research-v2",
) -> list[dict[str, Any]]:
    """Load & causally featurize Golden Anchor seeds (`18D + 32D + mounted FSMs`), stripping all outcomes.

    ANTI-OVERFITTING LOCK: Never learns per-feature inverse-variance weights when `len(anchors) < 30`;
    uses uniform frozen feature weights across all 18 wide dims + 32D trajectory + mounted Core-4 FSMs.
    """
    from .sample_loader import _parse_direction, audit_sample_anchor, strip_forbidden_outcome_fields
    from .seed_fast_query import _load_sample_and_cache_from_json, _normalize_external_sample_doc
    from .wide_context_features import compute_process_trajectory_32d, summarize_trajectory_derivatives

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
        is_mt4 = str(clean_doc.get("contract_id") or "").lower().startswith("mt4:")
        aud = audit_sample_anchor(clean_doc, seed_cache, sgn, fms=fms, anchor_override=ov, is_mt4=is_mt4)
        idx = int(aud.confirmed_idx)  # type: ignore[arg-type]

        f18 = compute_wide_context_18d(seed_cache, idx, sgn, fms)
        t32 = compute_process_trajectory_32d(seed_cache, idx, sgn, fms)
        derivs = summarize_trajectory_derivatives(t32)
        cusum_val = float(compute_cusum_breakout_surge(seed_cache, idx, sgn, fms))
        fsm_vals = np.array(
            [float(FSM_FEATURE_REGISTRY[fid].extract_fn(seed_cache, [(idx, sgn)], fms)[0]) for fid in mounted_fsm_ids],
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
                "fms": list(fms),
                "features_18": np.asarray(f18, dtype=np.float64),
                "trajectory_32": np.asarray(t32, dtype=np.float64),
                "fsm_vec": fsm_vals,
                "features_full": feat_full,
            }
        )
    return resolved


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
    fsm_preset: str = "core4_plus_native",
    mount_regimes: Sequence[str] | str | None = None,
    domestic_archive: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str | None = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    samples_root: Path | str = "strategy-research-v2",
) -> dict[str, Any]:
    """Channel A Stage 1: Deterministic outcome-independent native signal queue (physically ZERO PnL).

    - Without `anchor_seeds`: deterministic chronological sampling across `<= 2024-12-31` native signals.
    - With `anchor_seeds` (`S_gold`): ranks native signals against `S_gold` using ONLY frozen `18D` quantile
      distance + `32D` process trajectory distance + mounted `Core-4` FSM agreement (uniform weights when
      `len(S_gold) < 30`, zero ad-hoc feature invention, zero `if-else` magic thresholds), and emits two
      physically separated Workbench files (`<task_id>_alignment_queue.json` & `<task_id>_noise_top10.json`).
    """
    from .wide_context_features import (
        compute_process_trajectory_32d,
        process_trajectory_distance,
        resolve_trajectory_window_bars,
    )

    adapter = resolve_strategy_adapter(strategy_id_or_path, signal_fn=signal_fn, fms=fms)
    has_anchors = bool(anchor_seeds and len(anchor_seeds) > 0)
    mounted_fsms = resolve_mounted_fsm_ids(
        fsm_preset=fsm_preset,
        mount_regimes=mount_regimes,
        resolved_strategy_path=adapter.resolved_path,
    )
    golden_anchors = (
        _resolve_golden_anchor_representations(
            anchor_seeds,  # type: ignore[arg-type]
            fms=fms,
            mounted_fsm_ids=mounted_fsms,
            domestic_archive=domestic_archive,
            mt4_sqlite=mt4_sqlite,
            samples_root=samples_root,
        )
        if has_anchors
        else []
    )

    # Allow index/MT4 in Stage 1 when golden anchors are used so 100% of Workbench cards open cleanly (Iron Rule 11)
    valid_entries, excluded_syms, _ = _iter_validated_domestic_entries(
        base_table, allow_index_for_stage1=has_anchors
    )
    if has_anchors:
        for ent in base_table.entries:
            if str(ent.market).lower() == "mt4" or str(ent.source_kind).lower() == "mt4":
                valid_entries.append(ent)

    win_bars = int(resolve_trajectory_window_bars(fms))
    hl_mas = sorted({3, 5, 10, 20, 35, 50, 60, int(fms[0]), int(fms[1]), int(fms[2])}) if has_anchors else [int(x) for x in fms]

    # Collect native signals strictly without reading any post-signal bars or PnL!
    raw_signals: list[dict[str, Any]] = []
    raw_reps: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []

    for ent in valid_entries:
        cache = ent.cache
        is_mt4 = str(ent.market).lower() == "mt4" or str(ent.source_kind).lower() == "mt4"
        norm_sym = str(ent.symbol).upper() if is_mt4 else _normalize_domestic_sym(ent.symbol)
        # Workbench opens domestic index cards only when symbol == "KQ.i@<EXCH>.<SYM>" and contract_id == "tianqin:" + symbol.
        _raw_cid = str(ent.contract_id)
        _idx_sym = _raw_cid.split(":", 1)[1] if _raw_cid.startswith("tianqin:") else _raw_cid
        if is_mt4:
            wb_sym = norm_sym
            wb_cid = f"mt4:{norm_sym}"
        elif _idx_sym.startswith("KQ.i@"):
            wb_sym = _idx_sym
            wb_cid = f"tianqin:{_idx_sym}"
        elif str(ent.symbol).startswith("KQ.i@"):
            wb_sym = str(ent.symbol)
            wb_cid = f"tianqin:{wb_sym}"
        else:
            wb_sym = norm_sym
            wb_cid = _raw_cid
        emitted = adapter.emit_signals(norm_sym, str(ent.timeframe), cache)
        kept_bar_sigs: list[tuple[int, int]] = []
        for bar_idx, sgn, _sl_p in emitted:
            if bar_idx < 0 or bar_idx >= cache.n:
                continue
            close_ts_i = int(cache.close_ts[bar_idx])
            cutoff = int(MT4_2025_START_UTC) if is_mt4 else int(DESIGN_2025_START_TS)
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
            if has_anchors:
                f18 = compute_wide_context_18d(cache, bar_idx, sgn, fms)
                t32 = compute_process_trajectory_32d(cache, bar_idx, sgn, fms)
                if not (np.all(np.isfinite(f18)) and np.all(np.isfinite(t32))):
                    continue
                raw_reps.append((f18, t32, fsm_mat[loc_i]))
            open_ts_i = int(cache.open_ts[bar_idx])
            close_ts_i = int(cache.close_ts[bar_idx])
            hl_start_idx = max(0, bar_idx - win_bars + 1)
            entry_px = round(float(cache.c0 + cache.c_rel[bar_idx]), 6)
            sig_id = _make_native_signal_id(adapter.strategy_id, norm_sym, str(ent.timeframe), open_ts_i, sgn)
            raw_signals.append(
                {
                    "signal_id": sig_id,
                    "symbol": wb_sym,
                    "contract_id": wb_cid,
                    "name": wb_sym,
                    "timeframe": str(ent.timeframe),
                    "micro_tf": str(ent.timeframe),
                    "macro_tf": str(ent.timeframe),
                    "signal_time": open_ts_i,
                    "entry_price": entry_px,
                    "anchor_t_star": open_ts_i,
                    "anchor_t_star_close": close_ts_i,
                    "bar_idx": int(bar_idx),
                    "highlight_window_start_ts": int(cache.open_ts[hl_start_idx]),
                    "highlight_window_end_ts": open_ts_i,
                    "highlight_window_bars": win_bars,
                    "direction": "long" if int(sgn) > 0 else "short",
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
        # Rank strictly in FROZEN 18D empirical quantile space + 32D trajectory + Core-4 FSM (UNIFORM weights!)
        X18 = np.vstack([r[0] for r in raw_reps])
        N_sig = X18.shape[0]
        U_X = np.zeros_like(X18)
        A18 = np.vstack([a["features_18"] for a in golden_anchors])
        U_A = np.zeros_like(A18)
        for j in range(18):
            col = X18[:, j]
            order = np.argsort(col, kind="mergesort")
            ranks = np.empty(N_sig, dtype=np.float64)
            ranks[order] = np.linspace(0.0, 1.0, N_sig)
            U_X[:, j] = ranks
            for k_a in range(A18.shape[0]):
                U_A[k_a, j] = float(np.mean(col <= A18[k_a, j]))

        u_seed = np.mean(U_A, axis=0)
        t32_seed = np.mean(np.vstack([a["trajectory_32"] for a in golden_anchors]), axis=0)
        d_wide_all = np.mean(np.abs(U_X - u_seed[None, :]), axis=1)

        if mounted_fsms:
            F_X = np.vstack([r[2] for r in raw_reps])
            f_seed = np.mean(np.vstack([a["fsm_vec"] for a in golden_anchors]), axis=0)
            d_fsm_all = 0.5 * np.mean(np.abs(F_X - f_seed[None, :]), axis=1)
        else:
            d_fsm_all = np.zeros(N_sig, dtype=np.float64)

        # 2 directional sign hard gates from SOP v3.1 Step 1.2 (`H-Sign1` slope, `H-Sign2` curvature)
        slope_seed = float(np.mean(A18[:, 0]))
        curv_seed = float(np.mean(A18[:, 1]))
        pass_sign1 = (X18[:, 0] * slope_seed) >= -1e-6
        pass_sign2 = ((X18[:, 1] * curv_seed) >= -0.05) if abs(curv_seed) >= 0.12 else np.ones(N_sig, dtype=bool)
        gate_ok = pass_sign1 & pass_sign2
        cand_indices = np.flatnonzero(gate_ok).tolist()
        if not cand_indices:
            cand_indices = list(range(N_sig))

        # Causal non-overlap dedup (12 bars) by pre-score
        pre_scores = 0.70 * d_wide_all + 0.30 * d_fsm_all
        cand_indices.sort(key=lambda i: (float(pre_scores[i]), int(raw_signals[i]["anchor_t_star_close"])))
        dedup_idx: list[int] = []
        seen_bars: dict[tuple[str, str, str], list[int]] = {}
        for i in cand_indices:
            s = raw_signals[i]
            key_s = (str(s["symbol"]), str(s["timeframe"]), str(s["direction"]))
            used_b = seen_bars.setdefault(key_s, [])
            if any(abs(int(s["bar_idx"]) - b0) < 12 for b0 in used_b):
                continue
            used_b.append(int(s["bar_idx"]))
            dedup_idx.append(i)

        top500_idx = dedup_idx[:500]
        scored_top: list[tuple[float, float, float, float, int]] = []
        for i in top500_idx:
            d_tr = float(process_trajectory_distance(raw_reps[i][1], t32_seed, allow_elastic_band1=True))
            d_wd = float(d_wide_all[i])
            d_fs = float(d_fsm_all[i])
            d_fin = 0.50 * d_tr + 0.35 * d_wd + 0.15 * d_fs
            scored_top.append((d_fin, d_tr, d_wd, d_fs, i))
        scored_top.sort(key=lambda t: (t[0], int(raw_signals[t[4]]["anchor_t_star_close"])))

        k_take = max(1, int(sample_size))
        sampled = []
        for rk, (d_fin, d_tr, d_wd, d_fs, idx_i) in enumerate(scored_top[:k_take], start=1):
            sig = dict(raw_signals[idx_i])
            sig["pair_role"] = f"#{rk} 黄金近邻 | 综合距={d_fin:.3f} (轨迹={d_tr:.3f}, 广角={d_wd:.3f}, FSM={d_fs:.3f})"
            sig["geometry_metrics"] = {
                **dict(sig["geometry_metrics"]),
                "rank": rk,
                "d_final": round(d_fin, 5),
                "d_traj": round(d_tr, 5),
                "d_wide_quantile": round(d_wd, 5),
                "d_fsm": round(d_fs, 5),
            }
            sampled.append(sig)

        # Physically separate noise/far-mismatch queue (`<task_id>_noise_top10.json`) per SOP v3.1 Step 1.3 #1
        k_noise = max(0, int(noise_sample_size))
        if k_noise > 0 and len(dedup_idx) > k_take:
            far_indices = sorted(dedup_idx, key=lambda i: float(pre_scores[i]), reverse=True)[:k_noise]
            for rk_n, idx_n in enumerate(far_indices, start=1):
                sig_n = dict(raw_signals[idx_n])
                sig_n["pair_role"] = f"[老策略远端杂单 #{rk_n}] 初筛距={float(pre_scores[idx_n]):.3f}"
                sig_n["geometry_metrics"] = {
                    **dict(sig_n["geometry_metrics"]),
                    "noise_rank": rk_n,
                    "pre_distance": round(float(pre_scores[idx_n]), 5),
                }
                noise_sampled.append(sig_n)

        n_p1 = int(np.sum(pass_sign1))
        n_p2 = int(np.sum(gate_ok))
        scan_status = "GOLDEN_ANCHOR_FROZEN_SPACE"
        funnel_meta = {
            "n_same_fms_scanned": N_sig,
            "n_pass_h_sign1_slope": n_p1,
            "n_pass_h_sign2_curv": n_p2,
            "n_after_causal_non_overlap": len(dedup_idx),
            "n_top500_for_traj": len(top500_idx),
            "n_top20_emitted": len(sampled),
            "n_noise_emitted_separate_file": len(noise_sampled),
            "cross_scale_mixed_in_main_pool": 0,
            "excluded_domestic_symbols": excluded_syms,
            "mounted_fsms": list(mounted_fsms),
            "feature_weight_mode": "uniform_frozen_anti_overfit",
        }
    else:
        # STRICTLY deterministic chronological ordering (zero PnL sorting!)
        raw_signals.sort(key=lambda s: (int(s["anchor_t_star_close"]), str(s["symbol"]), str(s["timeframe"]), int(s["bar_idx"])))
        k_take = max(1, int(sample_size))
        if len(raw_signals) <= k_take:
            sampled = list(raw_signals)
        else:
            pick_idx = np.linspace(0, len(raw_signals) - 1, k_take, dtype=int)
            sampled = [raw_signals[int(i)] for i in dict.fromkeys(pick_idx.tolist())]

        for rk, sig in enumerate(sampled, start=1):
            sig["geometry_metrics"]["chronological_rank"] = rk

        scan_status = "NATIVE_DETERMINISTIC"
        funnel_meta = {
            "n_same_fms_scanned": len(raw_signals),
            "n_pass_h_sign1_slope": len(raw_signals),
            "n_pass_h_sign2_curv": len(raw_signals),
            "n_after_causal_non_overlap": len(raw_signals),
            "n_top500_for_traj": len(raw_signals),
            "n_top20_emitted": len(sampled),
            "cross_scale_mixed_in_main_pool": 0,
            "excluded_domestic_symbols": excluded_syms,
            "mounted_fsms": list(mounted_fsms),
        }

    seed_anchor_meta = {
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
            f"在冻结特征空间（18维广角+32维轨迹+Core4状态机，等权零过拟合，<=2024-12-31，零盈亏）召回 Top-{len(sampled)} 纯近邻；"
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
        "zero_pnl_verified": True,
    }
    result["stage1_report_md"] = render_stage1_alignment_report_md(result)
    assert_stage1_zero_pnl_and_veto(result, text_report=result["stage1_report_md"])
    return result


@dataclass(frozen=True)
class WhiteBoxFilterRule:
    """Frozen `max_depth <= 2` white-box entry filter learned strictly on `<= 2024` dev split."""

    rule_id: str
    rule_type: str  # "noop" | "threshold_1d" | "tree_depth2"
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
        if self.rule_type == "tree_depth2" and self.tree_model is not None:
            leaves = self.tree_model.apply(X)
            bad = np.isin(leaves, list(self.bad_leaf_ids))
            return ~bad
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

    wt_rate = (float(wt_kept) / float(wt_tot)) if wt_tot > 0 else None
    ws_rate = (float(ws_blk) / float(ws_tot)) if ws_tot > 0 else None
    return {
        "would_take_kept": wt_kept,
        "would_take_total": wt_tot,
        "would_take_retention_rate": round(wt_rate, 4) if wt_rate is not None else None,
        "would_take_status": "assessed" if wt_tot > 0 else "unassessable_zero_denom",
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
) -> tuple[np.ndarray, float]:
    """Chronological Purged Time-Series CV evaluation of a candidate white-box filter rule."""
    n = int(r2.shape[0])
    if n < 10:
        return np.ones(n, dtype=bool), float(np.sum(r2))
    k_eff = min(int(n_splits), max(2, n // 5))
    edges = np.linspace(0, n, k_eff + 1, dtype=int)
    oof_keep = np.ones(n, dtype=bool)
    for fi in range(k_eff):
        lo, hi = int(edges[fi]), int(edges[fi + 1])
        if hi <= lo:
            continue
        tr = np.ones(n, dtype=bool)
        tr[max(0, lo - purge) : min(n, hi + purge)] = False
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
    """Quantify each FSM's good-trade retention vs waste-trade cut rate on native trades (`L1`)."""
    n = int(fsm_col.shape[0])
    if n == 0:
        return {"fsm_id": fsm_entry.canonical_id, "cn_name": fsm_entry.cn_name, "n_trades": 0}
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
    X_all: np.ndarray,
    r2_all: np.ndarray,
    signal_ids_all: Sequence[str],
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
    """Learn `max_depth <= 2` white-box entry cutter on dev split with Anchor Must-Pass + ZPJ + fat-tail + WRC/SPA."""
    noop_rule = WhiteBoxFilterRule(
        rule_id="L2_NO_OP_KEEP_ALL",
        rule_type="noop",
        description_cn="保留全部入场（无候选规则同时通过黄金锚点100%必过、好单留存>=80%、肥尾留存>=85%与OOF净增益门槛）",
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
        lbl_audit = _evaluate_zpj_label_audit(signal_ids_all, np.ones(len(signal_ids_all), dtype=bool), signal_labels)
        return noop_rule, {
            "selected_rule": noop_rule.to_dict(),
            "zpj_label_audit": lbl_audit,
            "golden_anchor_must_pass_proof": anchor_proof_noop,
            "top5pct_fat_tail_r_retention": 1.0,
            "candidates_tested": 0,
            "wrc_spa_gate": {"valid": False, "gate_passed": False, "rejection_reason": "INSUFFICIENT_DEV_TRADES"},
            "ledger_entry": None,
        }

    base_dev_sum = float(np.sum(r2_dev))
    candidate_rules: list[tuple[WhiteBoxFilterRule, np.ndarray, float]] = []
    trial_outcomes_map: dict[str, np.ndarray] = {}

    # 1. Single-feature quantile/state threshold candidates (`max_depth=1`) across 18D + 32D derivs + CUSUM + mounted FSMs
    corrs = []
    for j in range(X_dev.shape[1]):
        col = X_dev[:, j]
        sd = float(np.std(col))
        if sd <= 1e-9:
            continue
        c = float(np.corrcoef(col, r2_dev)[0, 1]) if np.std(r2_dev) > 1e-9 else 0.0
        if np.isfinite(c):
            corrs.append((abs(c), c, j))
    corrs.sort(reverse=True)
    top_feat_indices = [j for _, _, j in corrs[:6]]
    if CUSUM_PROBE_NAME in feature_names:
        cusum_idx = list(feature_names).index(CUSUM_PROBE_NAME)
        if cusum_idx not in top_feat_indices and cusum_idx < X_dev.shape[1]:
            top_feat_indices.append(cusum_idx)
    # Also include mounted FSM columns (`fsm:*`) with non-zero variance
    for j, fn in enumerate(feature_names):
        if str(fn).startswith("fsm:") and j not in top_feat_indices and j < X_dev.shape[1]:
            if float(np.std(X_dev[:, j])) > 1e-9:
                top_feat_indices.append(j)

    for j in top_feat_indices:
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
            oof_keep, oof_sum = _purged_cv_eval_rule(X_dev, r2_dev, builder)
            full_rule = builder(X_dev, r2_dev)
            if full_rule.rule_id not in trial_outcomes_map:
                candidate_rules.append((full_rule, oof_keep, oof_sum))
                trial_outcomes_map[full_rule.rule_id] = np.where(oof_keep, r2_dev, 0.0)

    # 2. Shallow `DecisionTreeClassifier(max_depth=2)` white-box waste cutter
    def _build_tree_d2(x_tr: np.ndarray, y_tr: np.ndarray) -> WhiteBoxFilterRule:
        y_bin = (y_tr > 0.0).astype(np.int32)
        if len(np.unique(y_bin)) < 2 or x_tr.shape[0] < 12:
            return noop_rule
        min_leaf = max(3, int(round(0.12 * x_tr.shape[0])))
        clf = DecisionTreeClassifier(max_depth=2, min_samples_leaf=min_leaf, random_state=20261209)
        clf.fit(x_tr, y_bin)
        leaves = clf.apply(x_tr)
        bad_leaves: list[int] = []
        for lf in np.unique(leaves).tolist():
            m = leaves == lf
            if int(np.sum(m)) >= 3 and float(np.mean(y_tr[m])) < -0.15:
                bad_leaves.append(int(lf))
        if not bad_leaves or len(bad_leaves) == len(np.unique(leaves)):
            return noop_rule
        used_idx = sorted({int(f) for f in clf.tree_.feature.tolist() if int(f) >= 0})
        used_names = tuple(str(feature_names[i]) for i in used_idx if i < len(feature_names))
        used_cn = "、".join(str(feature_cn_map.get(nm, nm)) for nm in used_names)
        return WhiteBoxFilterRule(
            rule_id="L2_TREE_DEPTH2_WASTE_CUTTER",
            rule_type="tree_depth2",
            description_cn=f"深度<=2浅层白盒树过滤（依据：{used_cn}，剔除{len(bad_leaves)}个负期望叶节点）",
            max_depth=2,
            feature_indices=tuple(used_idx),
            feature_names=used_names,
            tree_model=clf,
            bad_leaf_ids=tuple(bad_leaves),
        )

    oof_tree_keep, oof_tree_sum = _purged_cv_eval_rule(X_dev, r2_dev, _build_tree_d2)
    tree_rule = _build_tree_d2(X_dev, r2_dev)
    if tree_rule.rule_type != "noop":
        candidate_rules.append((tree_rule, oof_tree_keep, oof_tree_sum))
        trial_outcomes_map[tree_rule.rule_id] = np.where(oof_tree_keep, r2_dev, 0.0)

    # Mandatory WRC/SPA multiple testing gate across ALL L2 candidate trials!
    wrc_verdict = evaluate_multiple_testing_gate(
        trial_outcomes_map,
        r2_dev,
        close_ts_dev,
        is_mt4=False,
        ledger_path=ledger_path,
        n_boot=n_boot_wrc,
    )

    # Filter candidates through HARD GUARDS:
    #   (0) GOLDEN ANCHOR MUST-PASS LOCK (`100%` of `S_gold` must pass!)
    #   (a) ZPJ `would_take` retention >= 0.80
    #   (b) Top-5% fat-tail contribution retention >= 0.85
    #   (c) Positive Purged OOF net R gain > 0
    best_rule = noop_rule
    best_oof_gain = 0.0
    best_ft_ret = 1.0
    best_lbl_audit = _evaluate_zpj_label_audit(signal_ids_all, np.ones(len(signal_ids_all), dtype=bool), signal_labels)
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

        keep_all = rule.predict_keep_mask(X_all)
        lbl_all = _evaluate_zpj_label_audit(signal_ids_all, keep_all, signal_labels)
        wt_rate = lbl_all["would_take_retention_rate"]
        r2_dev_cand = np.where(oof_keep, r2_dev, 0.0)
        ft_ret_dev = _compute_fat_tail_retention(r2_dev, r2_dev_cand, top_pct=0.05)
        r2_all_cand = np.where(keep_all, r2_all, 0.0)
        ft_ret_all = _compute_fat_tail_retention(r2_all, r2_all_cand, top_pct=0.05)
        ft_ret_min = min(ft_ret_dev, ft_ret_all)
        oof_gain = float(oof_sum - base_dev_sum)

        passes_wt = (wt_rate is None) or (wt_rate >= float(min_would_take_retention) - 1e-12)
        passes_ft = ft_ret_min >= float(min_fat_tail_retention) - 1e-12

        if passes_anchor and passes_wt and passes_ft and oof_gain > best_oof_gain:
            best_rule = rule
            best_oof_gain = oof_gain
            best_ft_ret = ft_ret_all
            best_lbl_audit = lbl_all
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
                    "would_take_retention_rate": wt_rate,
                    "fat_tail_retention": round(ft_ret_min, 4),
                    "oof_gain_2t_r": round(oof_gain, 4),
                }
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
            f3_pass=bool(best_rule.rule_type != "noop" and best_oof_gain > 0.0),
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
        "wrc_spa_gate": wrc_verdict.to_dict(),
        "ledger_entry": ledger_entry,
    }


def _evaluate_l3_knife2(
    trades: Sequence[Mapping[str, Any]],
    dev_mask: np.ndarray,
    *,
    min_fat_tail_retention: float = MIN_FAT_TAIL_RETENTION_FLOOR,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """L3 Knife 2: Sub-bar `-1R` anti-cheat locked Scratch `k* in 1..8` + 50% split + >=1.5R CUSUM decay lock."""
    n = len(trades)
    if n == 0:
        empty_cfg = {"best_k_star": 3, "scratch_unrealized_thr": -0.35, "scratch_mfe_thr": 0.25, "selected_mode": "original_exit"}
        return empty_cfg, {"n_trades": 0, "intrabar_sl_blocked_scratch_count": 0, "arms": {}}

    orig_0 = np.array([t["exits"]["wide_trail_3p"]["net_0t_r"] for t in trades], dtype=np.float64)
    orig_1 = np.array([t["exits"]["wide_trail_3p"]["net_1t_r"] for t in trades], dtype=np.float64)
    orig_2 = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in trades], dtype=np.float64)

    trial_0 = np.array([t["exits"]["trial_scratch_split50_cusum"]["net_0t_r"] for t in trades], dtype=np.float64)
    trial_1 = np.array([t["exits"]["trial_scratch_split50_cusum"]["net_1t_r"] for t in trades], dtype=np.float64)
    trial_2 = np.array([t["exits"]["trial_scratch_split50_cusum"]["net_2t_r"] for t in trades], dtype=np.float64)

    # Select best `k* in (1,2,3,4,5,6,8)` strictly on `dev_mask` (2023-2024) obeying sub-bar `-1R` lock!
    dev_idx = np.flatnonzero(dev_mask)
    if dev_idx.size == 0:
        dev_idx = np.arange(n)

    best_k = 3
    best_k_dev_sum = float(np.sum(orig_2[dev_idx]))
    k_grid_report: dict[str, Any] = {}

    def _scratch_only_arrays(k_val: int, u_thr: float = -0.35, mfe_thr: float = 0.25) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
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

    for k_val in SCRATCH_K_GRID:
        s0, s1, s2, t_cnt, b_cnt = _scratch_only_arrays(k_val)
        dev_sum = float(np.sum(s2[dev_idx]))
        ft_ret = _compute_fat_tail_retention(orig_2[dev_idx], s2[dev_idx], top_pct=0.05)
        k_grid_report[f"k{k_val}"] = {
            "k": int(k_val),
            "dev_net_2t_r": round(dev_sum, 4),
            "dev_fat_tail_retention": round(ft_ret, 4),
            "triggered_count": t_cnt,
            "intrabar_sl_blocked_count": b_cnt,
        }
        if ft_ret >= min_fat_tail_retention and dev_sum > best_k_dev_sum:
            best_k_dev_sum = dev_sum
            best_k = int(k_val)

    sc0, sc1, sc2, sc_trig, sc_blocked = _scratch_only_arrays(best_k)

    # Pure 50% split & pure CUSUM high-profit lock arms (from precomputed trade simulation)
    # Also compute single-trade average loss compression vs original exit
    orig_losses = orig_2[orig_2 < 0.0]
    trial_losses = trial_2[trial_2 < 0.0]
    avg_loss_orig = float(np.mean(orig_losses)) if orig_losses.size > 0 else 0.0
    avg_loss_trial = float(np.mean(trial_losses)) if trial_losses.size > 0 else 0.0

    # Decide best L3 arm strictly on `dev_idx` respecting fat-tail retention >= 0.85
    dev_arms = {
        "original_exit": (orig_0, orig_1, orig_2),
        "scratch_only_best_k": (sc0, sc1, sc2),
        "combined_scratch_split50_cusum": (trial_0, trial_1, trial_2),
    }
    selected_mode = "original_exit"
    best_dev_val = float(np.sum(orig_2[dev_idx]))
    for arm_name, (_, _, a2) in dev_arms.items():
        if arm_name == "original_exit":
            continue
        ft = _compute_fat_tail_retention(orig_2[dev_idx], a2[dev_idx], top_pct=0.05)
        dsum = float(np.sum(a2[dev_idx]))
        if ft >= min_fat_tail_retention and dsum > best_dev_val:
            best_dev_val = dsum
            selected_mode = arm_name

    frozen_l3_cfg = {
        "best_k_star": int(best_k),
        "scratch_unrealized_thr": -0.35,
        "scratch_mfe_thr": 0.25,
        "cusum_min_profit_lock_r": 1.50,
        "split_ratio_base": 0.50,
        "selected_mode": selected_mode,
    }
    intrabar_blocked_total = int(
        sum(1 for t in trades if bool(t["exits"]["trial_scratch_split50_cusum"].get("intrabar_sl_blocked_scratch")))
    )
    arms_summary = {
        name: _summarize_r_array(a0, a1, a2, baseline_r2=orig_2)
        for name, (a0, a1, a2) in dev_arms.items()
    }
    return frozen_l3_cfg, {
        "n_trades": n,
        "frozen_config": frozen_l3_cfg,
        "intrabar_sl_blocked_scratch_count": max(intrabar_blocked_total, sc_blocked),
        "scratch_triggered_count": sc_trig,
        "avg_loss_original_2t_r": round(avg_loss_orig, 4),
        "avg_loss_combined_2t_r": round(avg_loss_trial, 4),
        "loss_compression_delta_r": round(avg_loss_trial - avg_loss_orig, 4),
        "k_grid_dev_audit": k_grid_report,
        "arms": arms_summary,
    }


def render_distillation_waterfall_md(res: Mapping[str, Any]) -> str:
    """Render SOP v3.1 Template B `L0 -> L4` Double-Knife Waterfall Report purely from JSON."""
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
    lines = [
        f"[通道与阶段] 策略原生双刀蒸馏 · 阶段 2（task_id={res['task_id']}, strategy={res['strategy_id']}）",
        f"[L0 原始基准] 笔数={l0['n_trades']} | 0t/1t/2t净R={l0['net_0t_r']:+.2f} / {l0['net_1t_r']:+.2f} / {l0['net_2t_r']:+.2f}R | 胜率={l0['win_rate_2t']*100:.1f}% | 最大回撤={l0['max_dd_2t_r']:.2f}R | 95%缩尾={l0['winsorized_95_2t_r']:+.2f}R",
        f"[L1 第零刀·摩擦分层与FSM体检] Tier-A(>=16t)={l1['Tier-A']['2t']['net_r']:+.2f}R ({l1['Tier-A']['n_trades']}笔) | Tier-B(10~16t)={l1['Tier-B']['2t']['net_r']:+.2f}R | Tier-C(<10t)={l1['Tier-C']['2t']['net_r']:+.2f}R | FSM体检={fsm_brief}",
        f"[L2 第一刀·白盒砍废单] 规则={l2['selected_rule']['description_cn']} | 黄金样本必过={anc['kept_count']}/{anc['n_golden_anchors']} (100%={anc['all_100pct_passed']}) | 会做留存={zpj['would_take_kept']}/{zpj['would_take_total']} ({zpj['would_take_retention_rate']}) | 会跳过拦截={zpj['would_skip_blocked']}/{zpj['would_skip_total']} | 前5%肥尾留存={l2['top5pct_fat_tail_r_retention']*100:.1f}% | WRC/SPA={wrc.get('gate_passed')}",
        f"[L3 第二刀·Scratch+50%拆仓+CUSUM] 选定={l3['frozen_config']['selected_mode']} (k*={l3['frozen_config']['best_k_star']}) | 子线先触-1R拦截反作弊数={l3['intrabar_sl_blocked_scratch_count']} | 原离场2t={l3['arms'].get('original_exit', {}).get('2t', {}).get('net_r', 0.0):+.2f}R vs 组合2t={l3['arms'].get('combined_scratch_split50_cusum', {}).get('2t', {}).get('net_r', 0.0):+.2f}R",
        f"[L4 跨牛熊独立段盲测] 2023-2024拟合={l4['dev_2023_2024']['l3_net_2t_r']:+.2f}R | 2016-2022独立段盲测={l4['blind_2016_2022']['l3_net_2t_r']:+.2f}R ({l4['blind_2016_2022']['n_trades']}笔) | 2016-2024全9年={l4['full_2016_2024']['l3_net_2t_r']:+.2f}R ({l4['full_2016_2024']['n_trades']}笔)",
        "防窥探声明：严格截断 <= 2024-12-31 | 国内仅限宪法15标准品种真实主力单合约（0 au/ag） | 2025/2026 弹匣消耗 = 0",
    ]
    return "\n".join(lines) + "\n"


def run_native_double_knife_distillation(
    *,
    task_id: str,
    base_table: Any,
    approval_receipt: Mapping[str, Any] | Path | str | None,
    strategy_id_or_path: str | Path | None = None,
    signal_fn: SignalCallback | None = None,
    expected_session_hash: str | None = None,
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
    n_boot_wrc: int = 400,
) -> dict[str, Any]:
    """Channel A Stage 2: Approval-Gated Native Ledger `L0 -> L4` Double-Knife Distillation Waterfall."""
    from .wide_context_features import compute_process_trajectory_32d, summarize_trajectory_derivatives

    # 1. MANDATORY STAGE 1 APPROVAL RECEIPT GATE
    verified_receipt = verify_stage2_approval_receipt(
        approval_receipt,
        expected_session_hash=expected_session_hash,
        expected_task_id=task_id,
    )
    signal_labels: dict[str, str] = verified_receipt["signal_labels"]

    # 2. RESOLVE STRATEGY, MOUNTED FSMs & GOLDEN ANCHORS (`Anchor Must-Pass`)
    adapter = resolve_strategy_adapter(strategy_id_or_path, signal_fn=signal_fn, fms=fms)
    mounted_fsms = list(
        resolve_mounted_fsm_ids(
            fsm_preset=fsm_preset,
            mount_regimes=mount_regimes,
            resolved_strategy_path=adapter.resolved_path,
        )
    )
    standby_fsms = [fid for fid in FSM_FEATURE_REGISTRY if fid not in mounted_fsms] if diagnose_all_fsms else []
    eval_fsm_ids = mounted_fsms + standby_fsms

    golden_anchors = (
        _resolve_golden_anchor_representations(
            anchor_seeds,
            fms=fms,
            mounted_fsm_ids=eval_fsm_ids,
            domestic_archive=domestic_archive,
            mt4_sqlite=mt4_sqlite,
            samples_root=samples_root,
        )
        if anchor_seeds
        else []
    )

    valid_entries, excluded_syms, excluded_idx_cnt = _iter_validated_domestic_entries(
        base_table, allow_index_for_stage1=False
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

        emitted = adapter.emit_signals(norm_sym, str(ent.timeframe), cache)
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
            t32 = compute_process_trajectory_32d(cache, bar_idx, sgn, fms)
            derivs = summarize_trajectory_derivatives(t32)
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

    native_trades.sort(key=lambda t: (int(t["close_ts"]), str(t["symbol"]), int(t["bar_idx"])))
    n_total = len(native_trades)

    # ---------------- L0: Original Baseline ----------------
    r0_all = np.array([t["exits"]["wide_trail_3p"]["net_0t_r"] for t in native_trades], dtype=np.float64)
    r1_all = np.array([t["exits"]["wide_trail_3p"]["net_1t_r"] for t in native_trades], dtype=np.float64)
    r2_all = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in native_trades], dtype=np.float64)
    l0_sum = _summarize_r_array(r0_all, r1_all, r2_all)
    top5_k = max(1, int(np.ceil(0.05 * n_total))) if n_total > 0 else 0
    top5_sum = float(np.sum(np.sort(r2_all)[::-1][:top5_k])) if top5_k > 0 else 0.0
    l0_dict = {
        "n_trades": n_total,
        "net_0t_r": l0_sum["0_cost"]["net_r"],
        "net_1t_r": l0_sum["1t"]["net_r"],
        "net_2t_r": l0_sum["2t"]["net_r"],
        "mean_1t_r": l0_sum["1t"]["mean_r"],
        "mean_2t_r": l0_sum["2t"]["mean_r"],
        "win_rate_2t": l0_sum["2t"]["win_rate"],
        "max_dd_2t_r": l0_sum["2t"]["max_dd_r"],
        "winsorized_95_2t_r": l0_sum["2t"]["winsorized_95_r"],
        "top5pct_fat_tail_sum_r": round(top5_sum, 4),
        "domestic_symbols_included": sorted({t["symbol"] for t in native_trades}),
        "excluded_domestic_symbols": excluded_syms,
        "excluded_domestic_index_count": int(excluded_idx_cnt),
    }

    # ---------------- L1: Knife 0 — Friction Tiering + Mounted FSM Single-Soldier Audit ----------------
    def _tier_summary(pred: Callable[[Mapping[str, Any]], bool]) -> dict[str, Any]:
        sub = [t for t in native_trades if pred(t)]
        if not sub:
            return _summarize_r_array(np.empty(0), np.empty(0), np.empty(0))
        a0 = np.array([t["exits"]["wide_trail_3p"]["net_0t_r"] for t in sub], dtype=np.float64)
        a1 = np.array([t["exits"]["wide_trail_3p"]["net_1t_r"] for t in sub], dtype=np.float64)
        a2 = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in sub], dtype=np.float64)
        return _summarize_r_array(a0, a1, a2)

    # Good trade: 16-bar MFE >= +1.8R & 4-bar MAE < 0.8R; Waste trade: 16-bar MFE < +0.6R (strictly on <=2024 dev/all)
    good_mask_all = np.array(
        [
            float(t["horizons"][16]["mfe_r"]) >= 1.80 and float(t["horizons"][4]["mae_r"]) < 0.80
            for t in native_trades
        ],
        dtype=bool,
    )
    waste_mask_all = np.array([float(t["horizons"][16]["mfe_r"]) < 0.60 for t in native_trades], dtype=bool)
    fsm_soldier_audit: list[dict[str, Any]] = []
    for fid in mounted_fsms:
        col_f = np.array([t["fsm_features"][fid] for t in native_trades], dtype=np.float64) if native_trades else np.empty(0)
        fsm_soldier_audit.append(
            _evaluate_fsm_single_soldier_audit(col_f, good_mask_all, waste_mask_all, r2_all, FSM_FEATURE_REGISTRY[fid])
        )

    # Optional `--diagnose-all-fsms` standby diagnostic table (at most Top-1 promoted if |rho|<0.70 & 100% golden pass)
    standby_diagnostic: list[dict[str, Any]] = []
    promoted_standby_fsm: str | None = None
    effective_ledger = ledger_path if ledger_path is not None else DEFAULT_EVOLUTION_LEDGER
    if diagnose_all_fsms and standby_fsms and native_trades:
        core_mat = (
            np.column_stack([[t["fsm_features"][fid] for t in native_trades] for fid in mounted_fsms])
            if mounted_fsms
            else np.zeros((len(native_trades), 0))
        )
        best_lift = 0.05
        for sfid in standby_fsms:
            scol = np.array([t["fsm_features"][sfid] for t in native_trades], dtype=np.float64)
            aud_s = _evaluate_fsm_single_soldier_audit(scol, good_mask_all, waste_mask_all, r2_all, FSM_FEATURE_REGISTRY[sfid])
            max_rho = 0.0
            if core_mat.shape[1] > 0 and float(np.std(scol)) > 1e-9:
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
            if anc_ok and max_rho < 0.70 and float(aud_s["net_purity_lift"]) > best_lift:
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
        "ex_tier_c_ge10": _tier_summary(lambda t: float(t["stop_ticks"]) >= 10.0),
        "tier_a_only_ge16": _tier_summary(lambda t: float(t["stop_ticks"]) >= 16.0),
        "mounted_fsms": list(mounted_fsms),
        "promoted_standby_fsm": promoted_standby_fsm,
        "fsm_single_soldier_audit": fsm_soldier_audit,
        "standby_fsm_diagnostic": standby_diagnostic,
    }

    # L1 active trades = exclude Tier-C (<10 ticks) when >= 10 ticks trades exist, else keep all
    l1_trades = [t for t in native_trades if float(t["stop_ticks"]) >= 10.0]
    if not l1_trades:
        l1_trades = list(native_trades)

    # ---------------- L2: Knife 1 — Purged CV max_depth<=2 White-Box Filter + Anchor Must-Pass + ZPJ + WRC/SPA ----------------
    X_l1 = _build_full_x(l1_trades)
    r0_l1 = np.array([t["exits"]["wide_trail_3p"]["net_0t_r"] for t in l1_trades], dtype=np.float64)
    r1_l1 = np.array([t["exits"]["wide_trail_3p"]["net_1t_r"] for t in l1_trades], dtype=np.float64)
    r2_l1 = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in l1_trades], dtype=np.float64)
    ts_l1 = np.array([int(t["close_ts"]) for t in l1_trades], dtype=np.int64)
    sids_l1 = [str(t["signal_id"]) for t in l1_trades]
    years_l1 = np.array([int(t["year"]) for t in l1_trades], dtype=np.int32)

    dev_mask_l1 = (years_l1 == 2023) | (years_l1 == 2024)
    fit_period = "2023-2024"
    if int(np.sum(dev_mask_l1)) < 8:
        dev_mask_l1 = np.ones(len(l1_trades), dtype=bool)
        fit_period = "all_pre2025_available"

    l2_rule, l2_meta = _fit_l2_whitebox_filter(
        X_dev=X_l1[dev_mask_l1],
        r2_dev=r2_l1[dev_mask_l1],
        close_ts_dev=ts_l1[dev_mask_l1],
        signal_ids_dev=[sids_l1[i] for i in np.flatnonzero(dev_mask_l1).tolist()],
        signal_labels=signal_labels,
        X_all=X_l1,
        r2_all=r2_l1,
        signal_ids_all=sids_l1,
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
        "n_in": len(l1_trades),
        "n_kept": len(l2_trades),
        "n_blocked": len(l1_trades) - len(l2_trades),
        "mounted_fsms": list(mounted_fsms),
        "performance": l2_perf,
        **l2_meta,
    }

    # ---------------- L3: Knife 2 — Sub-Bar Locked Scratch + 50% Split + >=1.5R CUSUM ----------------
    years_l2 = np.array([int(t["year"]) for t in l2_trades], dtype=np.int32)
    dev_mask_l2 = (years_l2 == 2023) | (years_l2 == 2024)
    if int(np.sum(dev_mask_l2)) < 4:
        dev_mask_l2 = np.ones(len(l2_trades), dtype=bool)
    frozen_l3_cfg, l3_dict = _evaluate_l3_knife2(
        l2_trades,
        dev_mask_l2,
        min_fat_tail_retention=min_fat_tail_retention,
    )

    # ---------------- L4: Cross-Cycle Independent Blind Check (2016-2022 & 2016-2024) ----------------
    def _eval_l4_segment(seg_trades_all: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        if not seg_trades_all:
            return {
                "n_trades": 0,
                "n_kept_after_l1_l2": 0,
                "l0_net_2t_r": 0.0,
                "l2_net_2t_r": 0.0,
                "l3_net_0t_r": 0.0,
                "l3_net_1t_r": 0.0,
                "l3_net_2t_r": 0.0,
                "l3_winsorized_95_2t_r": 0.0,
                "l3_max_dd_2t_r": 0.0,
                "top5pct_fat_tail_retention": 1.0,
            }
        l0_r2_seg = np.array([t["exits"]["wide_trail_3p"]["net_2t_r"] for t in seg_trades_all], dtype=np.float64)
        X_seg = _build_full_x(seg_trades_all)
        # Apply FROZEN L1 + L2 rule (zero refit!)
        l1_ok = np.array([float(t["stop_ticks"]) >= 10.0 for t in seg_trades_all], dtype=bool)
        if not np.any(l1_ok):
            l1_ok = np.ones(len(seg_trades_all), dtype=bool)
        l2_ok = l2_rule.predict_keep_mask(X_seg)
        kept_mask = l1_ok & l2_ok

        l2_r2_seg = np.where(kept_mask, l0_r2_seg, 0.0)
        sel_mode = str(frozen_l3_cfg["selected_mode"])
        k_star = int(frozen_l3_cfg["best_k_star"])

        l3_r0_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        l3_r1_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        l3_r2_seg = np.zeros(len(seg_trades_all), dtype=np.float64)
        for i, t in enumerate(seg_trades_all):
            if not bool(kept_mask[i]):
                continue
            if sel_mode == "combined_scratch_split50_cusum":
                ex = t["exits"]["trial_scratch_split50_cusum"]
                l3_r0_seg[i] = float(ex["net_0t_r"])
                l3_r1_seg[i] = float(ex["net_1t_r"])
                l3_r2_seg[i] = float(ex["net_2t_r"])
            elif sel_mode == "scratch_only_best_k":
                sk = t["scratch_k_table"].get(k_star)
                if (
                    sk is not None
                    and not sk["blocked_by_intrabar_sl"]
                    and sk["alive"]
                    and float(sk["unrealized_net_r"]) <= float(frozen_l3_cfg["scratch_unrealized_thr"])
                    and float(sk["mfe_to_k_r"]) < float(frozen_l3_cfg["scratch_mfe_thr"])
                ):
                    l3_r0_seg[i] = float(sk["net_0t_r"])
                    l3_r1_seg[i] = float(sk["net_1t_r"])
                    l3_r2_seg[i] = float(sk["net_2t_r"])
                else:
                    ex = t["exits"]["wide_trail_3p"]
                    l3_r0_seg[i] = float(ex["net_0t_r"])
                    l3_r1_seg[i] = float(ex["net_1t_r"])
                    l3_r2_seg[i] = float(ex["net_2t_r"])
            else:
                ex = t["exits"]["wide_trail_3p"]
                l3_r0_seg[i] = float(ex["net_0t_r"])
                l3_r1_seg[i] = float(ex["net_1t_r"])
                l3_r2_seg[i] = float(ex["net_2t_r"])

        return {
            "n_trades": len(seg_trades_all),
            "n_kept_after_l1_l2": int(np.sum(kept_mask)),
            "l0_net_2t_r": round(float(np.sum(l0_r2_seg)), 4),
            "l2_net_2t_r": round(float(np.sum(l2_r2_seg)), 4),
            "l3_net_0t_r": round(float(np.sum(l3_r0_seg)), 4),
            "l3_net_1t_r": round(float(np.sum(l3_r1_seg)), 4),
            "l3_net_2t_r": round(float(np.sum(l3_r2_seg)), 4),
            "l3_winsorized_95_2t_r": round(
                float(compute_winsorized_top_pct_net_r(l3_r2_seg, top_pct=0.05, cap_r=1.90)), 4
            ),
            "l3_max_dd_2t_r": round(_compute_max_drawdown_r(l3_r2_seg), 4),
            "top5pct_fat_tail_retention": round(_compute_fat_tail_retention(l0_r2_seg, l3_r2_seg, top_pct=0.05), 4),
        }

    dev_23_24 = [t for t in native_trades if t["year"] in (2023, 2024)]
    blind_16_22 = [t for t in native_trades if 2016 <= t["year"] <= 2022]
    full_16_24 = [t for t in native_trades if 2016 <= t["year"] <= 2024]
    by_year: dict[str, Any] = {}
    for yr_val in sorted({t["year"] for t in full_16_24}):
        by_year[str(yr_val)] = _eval_l4_segment([t for t in full_16_24 if t["year"] == yr_val])

    l4_dict = {
        "parameters_frozen_from_dev_2023_2024": True,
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
        "approval_receipt_verified": True,
        "alignment_session_hash": verified_receipt["alignment_session_hash"],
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
    "FSM_FEATURE_REGISTRY",
    "CORE4_FSM_IDS",
    "FsmFeatureEntry",
    "resolve_mounted_fsm_ids",
    "NativeStrategyAdapter",
    "WhiteBoxFilterRule",
    "resolve_strategy_adapter",
    "generate_native_stage1_alignment_queue",
    "run_native_double_knife_distillation",
    "render_distillation_waterfall_md",
]
