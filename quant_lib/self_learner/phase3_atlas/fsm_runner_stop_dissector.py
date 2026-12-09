"""11-Canonical-FSM Runner-vs-Stop Dissector & Pre-2025 Sub-State Cache (`fsm_runner_stop_dissector.py`).

Purpose:
  Fills the missing link between the 11 Canonical FSM library (`quant_lib/regimes/CANONICAL_10_CATALOG.md`)
  and the `v6.0.3` sample-atlas / twin-recall engine (`seed_fast_query.py`):
  1. Extracts a polarity-aligned, strictly causal, mirror-symmetric & scale-invariant 35-bit discrete
     sub-state matrix covering ALL 11 Canonical FSMs + 3 frozen distilled presets/guards (`0` new free params).
  2. Builds ONCE a read-only `<= 2024-12-31` companion cache (`pre2025_fsm11_states_cache.npz`) aligned
     1-to-1 with `pre2025_fast_cache.npz` (Domestic `All_15` real main contracts `2016–2024` +
     MT4 `XAUUSD/OILUSD` `2021–2024`, optional `5m/10m`), with `0` vault cartridge consumption.
  3. Dissects BOTH global trigger cohorts AND single/group user-fed samples (in `< 3s` from cache):
     - Full 11-FSM discrete sub-state light-up table (sample status + runner vs instant-stop lift +
       `1t/2t` net R + trading-day cluster bootstrap `p`-value + domestic/MT4 sign consistency).
     - Automatic 2-FSM cross-family synergy discovery:
       (a) Runner-Lifting Combos (显著抬高大赢率与净期望的双状态机组合)
       (b) Fat-Tail-Safe Mine-Clearing States/Combos (只砍止损不杀前 5% 肥尾的排雷组合, enforcing `KF-11/KF-26`)
       (c) Fat-Tail-Killer Trap Warnings (高止损但误杀前 5% 肥尾的禁用陷阱)
     - Sample mode: side-by-side Top Winning Twins (`MFE >= 3R`) vs Top Losing Twins (`instant_stop`)
       from the SAME 18D geometric neighborhood, printing exact FSM light-up differences.

Constitutional Locks (`AGENTS.md` & `docs/AGENT_SAMPLE_EVOLUTION_SOP.md`):
  - Pure OHLC (`D-75`, zero volume/OI/clock hardcoding), exact mirror symmetry (`< 1e-10`),
    exact positive scale invariance (`< 1e-10`), strict closed-bar causality (`t <= t*`).
  - Historical evaluation & cache STRICTLY locked to `<= 2024-12-31` (`0` OOT_2025 / Vault_2026 consumption).
  - Input samples (`triage_samples_pool.json`, ad-hoc anchor, or OHLC JSON) have all outcome fields
    physically stripped and bar slices truncated strictly `<= anchor_idx` BEFORE feature/FSM extraction.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import gc
import hashlib
import json
import re
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_QUANT_LIB = str(Path(__file__).resolve().parents[2])
if _QUANT_LIB not in sys.path:
    sys.path.insert(0, _QUANT_LIB)

from quant_lib.regimes.climax_orbit_fsm.v2 import scan_climax_orbit_v2_for_side
from quant_lib.regimes.distilled_c0_microvalley_fsm.distilled_presets_v1 import (
    normalize_canonical_symbol_code as normalize_underlying_symbol,
    precompute_distilled_presets_v1_context,
    scan_box_pinch_guard_for_side,
    scan_swing_c0_for_side,
    scan_swing_river_squat_for_side,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import scan_ma2035_orbit_v2_for_side
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import scan_ma_puff_shrink_for_side
from quant_lib.regimes.macro_trend_bg_fsm.macro_trend_bg_v1 import scan_macro_trend_bg_v1_for_side
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import scan_trend_youth_vigor_for_side
from quant_lib.regimes.turtle_soup_state.v4 import (
    STATE_L1_HEALTHY_S_PB,
    STATE_L2_STEADY_ORBIT,
    STATE_L3_POST_SPOON_CORRIDOR,
    STATE_L4_ANCHOR_SWEEP_DANGER,
    precompute_turtle_soup_v4,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import scan_wqp_veto_v2_for_side

from ..archive_audit import (
    _load_contract_bar_arrays,
    _prepend_ratio_anchored_index_warmup,
    load_cont_quote_segments,
    resolve_contract_dir,
)
from ..data_guard import (
    DESIGN_2025_START_TS,
    MT4_2021_START_UTC,
    MT4_2025_START_UTC,
    SHANGHAI_UTC_OFFSET_SEC,
    DataBoundaryViolation,
    OHLCVSeries,
    aggregate_1m_df_to_session_bars,
    archive_symbol_dir_name,
    build_ohlc_series_from_arrays,
    get_or_build_cost_spec,
    load_cost_specs,
    load_mt4_sqlite_series,
    load_tq_archive_series,
    slice_ohlc_series_to_close_cutoff,
)
from ..exit_learner import compute_winsorized_top_pct_net_r
from ..scale_isomorphic_dedup import assign_causal_wave_clusters
from ..stats_gate import DOMESTIC_TRADING_DAY_SHIFT_SEC
from . import LeakageGuardError, __version__
from .atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    LOWCOST6_SYMBOLS,
    SESSION_BAR_TFS,
    _parse_date_wall_end_excl,
    _parse_date_wall_start,
    _tf_to_minutes,
)
from .formula_gap_detector import _fmt_ts, _hybrid_distance_to_point
from .sample_atlas import assert_no_post_2024_timestamps
from .sample_loader import _parse_direction, deduce_fms_scale
from .seed_fast_query import (
    CachedPoolView,
    FastSeedSample,
    Pre2025FastCache,
    _causal_anchor_for_triage_window,
    _dedup_seed_cluster_indices,
    _infer_triage_fms,
    _strip_triage_outcomes,
    load_pre2025_fast_cache,
    load_triage_pool_samples,
)
from .wide_context_features import SeriesFeatureCache, compute_wide_context_18d

FSM11_CACHE_SCHEMA = "self_learner_v603_pre2025_fsm11_states_v1"
DEFAULT_FAST_CACHE_NPZ = Path("runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz")
DEFAULT_FSM11_CACHE_NPZ = Path("runs/v60_phase3_sample_atlas/pre2025_fsm11_states_cache.npz")


# ---------------------------------------------------------------------------
# 1. Canonical 11-FSM 35-Substate Registry (Pure OHLC, Mirror-Symmetric, Zero New Free Params)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FsmSubstateSpec:
    bit: int
    code: str
    fsm_group: str
    fsm_group_cn: str
    cn_name: str
    role_hint: str  # "positive" | "risk" | "composite"
    cn_desc: str


FSM11_SUBSTATE_SPECS: tuple[FsmSubstateSpec, ...] = (
    # #1 鱼尾与活力
    FsmSubstateSpec(0, "F01_YOUTH_VIGOR", "FSM_01", "一·鱼尾与活力", "青春活力初生波", "positive", "20-35-50脊梁稳固且初生波活力扩张"),
    FsmSubstateSpec(1, "F01_MATURE_FISHTAIL", "FSM_01", "一·鱼尾与活力", "高龄多波鱼尾", "risk", "脊梁仍顺但多波回踩进入鱼尾阶段"),
    FsmSubstateSpec(2, "F01_SPINE_DAMAGED", "FSM_01", "一·鱼尾与活力", "趋势脊梁受损", "risk", "快线深穿脊梁或脊梁斜率失速"),
    FsmSubstateSpec(3, "F01_OUTER_YOUTH", "FSM_01", "一·鱼尾与活力", "大脊梁初生波", "positive", "35-50-60大脊梁初生波活力扩张"),
    # #2 圆弧级联
    FsmSubstateSpec(4, "F02_WAVE12_CASCADE", "FSM_02", "二·圆弧级联", "首二浪圆弧级联", "positive", "20到35到50依次圆弧拐头级联"),
    FsmSubstateSpec(5, "F02_MATURE_POST_ARC", "FSM_02", "二·圆弧级联", "圆弧后成熟延续", "positive", "圆弧级联完成后稳态延续"),
    FsmSubstateSpec(6, "F02_DOME35_BRANCH", "FSM_02", "二·圆弧级联", "拱顶压制扇形", "risk", "35均线拱顶压制下的内层扇形"),
    # #3 双轨推进
    FsmSubstateSpec(7, "F03_ORBIT_CRUISE", "FSM_03", "三·双轨推进", "双轨稳态巡航", "positive", "20-35双轨平行不交织稳态推进"),
    FsmSubstateSpec(8, "F03_ORBIT_POCKET", "FSM_03", "三·双轨推进", "双轨回踩口袋", "positive", "顺双轨回踩至轨道口袋蓄势"),
    FsmSubstateSpec(9, "F03_ORBIT_DECAY", "FSM_03", "三·双轨推进", "双轨破轨衰减", "risk", "双轨结构破坏或轨道衰竭预警"),
    # #4 细轨大背景
    FsmSubstateSpec(10, "F04_MACRO_EARLY", "FSM_04", "四·细轨大背景", "早中段大背景", "positive", "120/168慢圆弧或60/120桥廊初成"),
    FsmSubstateSpec(11, "F04_MACRO_DUAL_FLOOR", "FSM_04", "四·细轨大背景", "双细轨稳固托底", "positive", "50/60与120/168双细轨同步平行托底"),
    FsmSubstateSpec(12, "F04_FLOOR_5060", "FSM_04", "四·细轨大背景", "中细轨平行托底", "positive", "50/60细轨稳态平行托底"),
    FsmSubstateSpec(13, "F04_OPP_MACRO", "FSM_04", "四·细轨大背景", "逆大背景方向", "risk", "反方向细轨大背景仍处于激活态"),
    # #5 退窗枯竭
    FsmSubstateSpec(14, "F05_WQP_VETO", "FSM_05", "五·均线衰竭", "退窗枯竭否决", "risk", "均线窗口吐出极值棒引发假拐头枯竭"),
    FsmSubstateSpec(15, "F05_VIRGIN_FAN", "FSM_05", "五·均线衰竭", "初开扇面豁免", "positive", "初开扇面未进入枯竭区"),
    # #6 呼吸囊
    FsmSubstateSpec(16, "F06_PUFF_FRESH", "FSM_06", "六·呼吸囊", "呼吸囊初张新鲜", "positive", "10-20均线呼吸囊刚初启无缩口"),
    FsmSubstateSpec(17, "F06_PUFF_EXPAND", "FSM_06", "六·呼吸囊", "呼吸囊健康扩张", "positive", "呼吸囊波峰面积持续扩张"),
    FsmSubstateSpec(18, "F06_PUFF_CLEAN_PB", "FSM_06", "六·呼吸囊", "呼吸囊干净缩口", "positive", "缩口但价格创新高且无重叠杂波"),
    FsmSubstateSpec(19, "F06_PUFF_EXHAUST", "FSM_06", "六·呼吸囊", "呼吸囊楔形衰竭", "risk", "缩口伴重叠震荡或无新高失速"),
    # #7 单均线S弯
    FsmSubstateSpec(20, "F07_S5_ACTIVE", "FSM_07", "七·单均线S弯", "快线五均S弯", "positive", "五周期均线进入减速拐头或S弯确认"),
    FsmSubstateSpec(21, "F07_S10_ACTIVE", "FSM_07", "七·单均线S弯", "中快线十均S弯", "positive", "十周期均线进入减速拐头或S弯确认"),
    FsmSubstateSpec(22, "F07_S20_ACTIVE", "FSM_07", "七·单均线S弯", "中线二十均S弯", "positive", "二十周期均线进入减速拐头或S弯确认"),
    # #8 K线原语
    FsmSubstateSpec(23, "F08_GOOD_K", "FSM_08", "八·K线原语", "顺势实体好K", "positive", "顺势收盘强且实体或反推下影充足"),
    FsmSubstateSpec(24, "F08_DANGER_WICK_K", "FSM_08", "八·K线原语", "反向长影受阻K", "risk", "顺势方向留长影受阻且收盘偏弱"),
    # #9 盘整与破箱
    FsmSubstateSpec(25, "F09_ACTIVE_COIL", "FSM_09", "九·盘整与破箱", "拧绳盘整箱体", "risk", "多均线横向拧绳缠绕箱体内"),
    FsmSubstateSpec(26, "F09_BOX_BREAKOUT", "FSM_09", "九·盘整与破箱", "拧绳箱体破箱", "positive", "刚有效突破拧绳压缩箱体"),
    # #10 偏离与高潮
    FsmSubstateSpec(27, "F10_SILKY_ORBIT", "FSM_10", "十·偏离高潮", "稳态丝滑贴轨", "positive", "价格贴合均线丝滑推进无急冲"),
    FsmSubstateSpec(28, "F10_CLIMAX_SHOCK", "FSM_10", "十·偏离高潮", "高位离轨高潮", "risk", "价格远离均线出现高潮离轨或急冲"),
    # #11 反转与勺子
    FsmSubstateSpec(29, "F11_HEALTHY_CORRIDOR", "FSM_11", "十一·反转勺子", "健康回踩走廊", "positive", "处于健康S回踩或稳态推进走廊"),
    FsmSubstateSpec(30, "F11_SPOON_BAN", "FSM_11", "十一·反转勺子", "勺子假破警戒", "risk", "快线平勺子后走廊或锚点假破危险态"),
    # 冻结合成席位与护栏
    FsmSubstateSpec(31, "PRE_A_SWING_C0", "PRESET_A", "合成·零号蓄势", "零号蓄势顺排预设", "composite", "压缩蓄势顺排展开强起跳标准席位"),
    FsmSubstateSpec(32, "PRE_C_RIVER_SQUAT", "PRESET_C", "合成·顺河浅蹲", "顺大河浅蹲预设", "composite", "顺大河托底且快线浅蹲圆弧初拐席位"),
    FsmSubstateSpec(33, "GRD_G_HARD_VETO", "GUARD_G", "合成·外层护栏", "外层解耦护栏否决", "risk", "箱体缠绕或外层载体退窗枯竭硬否决"),
    FsmSubstateSpec(34, "GRD_G_BLACKHOLE", "GUARD_G", "合成·外层护栏", "逆大均线黑洞警示", "risk", "逆大均线空间墙压迫软警示"),
)

N_FSM11_SUBSTATES = len(FSM11_SUBSTATE_SPECS)
SUBSTATE_BY_BIT: dict[int, FsmSubstateSpec] = {s.bit: s for s in FSM11_SUBSTATE_SPECS}
SUBSTATE_BY_CODE: dict[str, FsmSubstateSpec] = {s.code: s for s in FSM11_SUBSTATE_SPECS}


def extract_11fsm_substate_masks(
    opens: np.ndarray | Sequence[float],
    highs: np.ndarray | Sequence[float],
    lows: np.ndarray | Sequence[float],
    closes: np.ndarray | Sequence[float],
) -> dict[int, np.ndarray]:
    """Strictly causal, pure-OHLC extraction of all 35 canonical FSM sub-states as uint64 bitmasks.

    Reuses ONE shared `precompute_distilled_presets_v1_context` + `sac_ctx` + `ts4_ctx` to avoid
    duplicating MA/ATR/FSM computations. Returns `{+1: uint64[N], -1: uint64[N]}`.
    """
    o = np.asarray(opens, dtype=np.float64)
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = int(c.shape[0])
    if n == 0:
        return {1: np.zeros(0, dtype=np.uint64), -1: np.zeros(0, dtype=np.uint64)}

    dctx = precompute_distilled_presets_v1_context(o, h, l, c)
    pctx = dctx["pctx"]
    box_ctx = dctx["box_ctx"]
    box_scan = dctx["box_scan"]
    tyv_ctx = dctx["tyv_ctx"]
    sfsm_ctx = dctx["sfsm_ctx"]
    orb_ctx = dctx["orb2035_ctx"]
    mbg_ctx = dctx["mbg_ctx"]
    wqp_ctx = dctx["wqp_ctx"]
    puf_ctx = dctx["puf_ctx"]
    clm_ctx = dctx["clm_ctx"]

    sac_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=box_ctx)
    ts4_ctx = precompute_turtle_soup_v4(o, h, l, c)

    sf5 = scan_single_ma_s_fsm(sfsm_ctx, 5)
    sf10 = scan_single_ma_s_fsm(sfsm_ctx, 10)
    sf20 = scan_single_ma_s_fsm(sfsm_ctx, 20)

    # Pre-scan macro background for both sides so opposite-direction macro is exact & mirror-symmetric
    mbg_side = {
        1: scan_macro_trend_bg_v1_for_side(mbg_ctx, 1),
        -1: scan_macro_trend_bg_v1_for_side(mbg_ctx, -1),
    }

    coil_active = np.asarray(box_scan["is_active_coil"], dtype=bool)
    bo_bull = np.asarray(box_scan["is_box_breakout_bull"], dtype=bool)
    bo_bear = np.asarray(box_scan["is_box_breakout_bear"], dtype=bool)

    ts_spoon = ts4_ctx["modes"]["F1_SingleSpoon_Corridor"]
    ts_up = np.asarray(ts_spoon["state_up"], dtype=np.int32)
    ts_dn = np.asarray(ts_spoon["state_down"], dtype=np.int32)

    # Origin-shifted bar geometry for exact affine-mirror & scale invariance
    c0 = float(c[0])
    o_rel = o - c0
    h_rel = h - c0
    l_rel = l - c0
    c_rel = c - c0
    rng_bar = np.maximum(h_rel - l_rel, 1e-12)
    has_rng = (h_rel - l_rel) > 1e-12

    out: dict[int, np.ndarray] = {}
    for sgn in (1, -1):
        mask = np.zeros(n, dtype=np.uint64)

        def _set(bit: int, arr: np.ndarray) -> None:
            b = np.asarray(arr, dtype=bool)
            if b.shape[0] == n and bool(np.any(b)):
                mask[b] |= np.uint64(1 << bit)

        # #1 Trend Youth & Vigor (both 20-35-50 core & 35-50-60 outer spine)
        tyv_mid = scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale="POOL_20_35_50")
        tyv_out = scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale="POOL_35_50_60")
        _set(0, tyv_mid["is_youth_vigor"])
        _set(1, tyv_mid["is_mature_hold"])
        _set(2, tyv_mid["is_spine_damaged"])
        _set(3, tyv_out["is_youth_vigor"])

        # #2 Sequential Arc Cascade
        sac = scan_seq_arc_cascade_v2_for_side(sac_ctx, sgn)
        _set(4, sac["is_wave12_cascade"])
        _set(5, sac["is_mature_post_arc"])
        _set(6, sac["is_dome35_branch"])

        # #3 MA20-35 Orbit
        orb = scan_ma2035_orbit_v2_for_side(orb_ctx, sgn)
        _set(7, orb["is_cruise"])
        _set(8, orb["is_pocket"])
        _set(9, orb["is_decay_warn"])

        # #4 Macro Trend Background (same & opposite direction)
        mbg = mbg_side[sgn]
        mbg_opp = mbg_side[-sgn]
        _set(10, mbg["is_early_macro"])
        _set(11, mbg["is_dual_floor"])
        _set(12, mbg["flag_floor_5060"])
        _set(13, np.asarray(mbg_opp["is_any_macro"], dtype=bool) | (np.asarray(mbg_opp["tier"], dtype=np.int32) >= 1))

        # #5 Window Queue Pinch
        wqp = scan_wqp_veto_v2_for_side(wqp_ctx, sgn)
        _set(14, wqp["is_vetoed"])
        _set(15, wqp["virgin_fan"])

        # #6 MA Puff Shrinkage
        puf = scan_ma_puff_shrink_for_side(puf_ctx, sgn, pair=(10, 20))
        pb = np.asarray(puf["state_b"], dtype=np.int32)
        _set(16, pb == 0)
        _set(17, pb == 1)
        _set(18, pb == 2)
        _set(19, (pb == 3) | (pb == 4))

        # #7 Single-MA S-Curve FSM
        _set(20, np.asarray(sf5[sgn]["state"], dtype=np.int32) >= 3)
        _set(21, np.asarray(sf10[sgn]["state"], dtype=np.int32) >= 3)
        _set(22, np.asarray(sf20[sgn]["state"], dtype=np.int32) >= 3)

        # #8 Pure OHLC K-line primitives (mirror-exact)
        if sgn == 1:
            p_dir = (c_rel - l_rel) / rng_bar
            signed_body = (c_rel - o_rel) / rng_bar
            wick_rev = (np.minimum(o_rel, c_rel) - l_rel) / rng_bar
            opp_wick = (h_rel - np.maximum(o_rel, c_rel)) / rng_bar
            bo_same = bo_bull
            ts_same, ts_opp = ts_up, ts_dn
        else:
            p_dir = (h_rel - c_rel) / rng_bar
            signed_body = (o_rel - c_rel) / rng_bar
            wick_rev = (h_rel - np.maximum(o_rel, c_rel)) / rng_bar
            opp_wick = (np.minimum(o_rel, c_rel) - l_rel) / rng_bar
            bo_same = bo_bear
            ts_same, ts_opp = ts_dn, ts_up

        _set(23, has_rng & (p_dir >= 0.62) & ((signed_body >= 0.35) | (wick_rev >= 0.35)))
        _set(24, has_rng & (opp_wick >= 0.45) & (p_dir <= 0.45))

        # #9 Box Compression & Breakout
        _set(25, coil_active)
        _set(26, bo_same)

        # #10 Climax Orbit
        clm = scan_climax_orbit_v2_for_side(clm_ctx, sgn)
        _set(27, clm["strict_silky_orbit"])
        _set(28, np.asarray(clm["climax_onset"], dtype=bool) | np.asarray(clm["shock_flag"], dtype=bool))

        # #11 Turtle Soup / Spoon Corridor
        _set(29, (ts_same == STATE_L1_HEALTHY_S_PB) | (ts_same == STATE_L2_STEADY_ORBIT))
        _set(
            30,
            (ts_same == STATE_L3_POST_SPOON_CORRIDOR)
            | (ts_same == STATE_L4_ANCHOR_SWEEP_DANGER)
            | (ts_opp == STATE_L4_ANCHOR_SWEEP_DANGER),
        )

        # Composite Frozen Presets & Guard G
        sc0 = scan_swing_c0_for_side(dctx, sgn, fms=(10, 20, 35))
        srs = scan_swing_river_squat_for_side(dctx, sgn, fms=(10, 20, 35))
        bpg = scan_box_pinch_guard_for_side(dctx, sgn, carrier_pair=(10, 20))
        _set(31, sc0["is_active"])
        _set(32, srs["is_active"])
        _set(33, bpg["is_hard_veto"])
        _set(34, bpg["is_blackhole_soft_warn"])

        out[sgn] = mask
    return out


def unpack_bitmask_matrix(masks: np.ndarray) -> np.ndarray:
    """Convert `(N,)` uint64 bitmasks into `(N, 35)` bool matrix."""
    m = np.asarray(masks, dtype=np.uint64)
    bits = np.arange(N_FSM11_SUBSTATES, dtype=np.uint64)
    return ((m[:, None] >> bits[None, :]) & np.uint64(1)) != 0


def decode_mask_to_cn_names(mask_val: int, *, include_codes: bool = False) -> list[str]:
    m = int(mask_val)
    res: list[str] = []
    for sp in FSM11_SUBSTATE_SPECS:
        if (m >> sp.bit) & 1:
            res.append(f"{sp.cn_name}({sp.code})" if include_codes else sp.cn_name)
    return res


# ---------------------------------------------------------------------------
# 2. One-Time Read-Only `<= 2024-12-31` Companion FSM-11 Cache Builder
# ---------------------------------------------------------------------------


def _scan_domestic_symbol_for_fsm_cache(args: tuple[Any, ...]) -> dict[str, Any]:
    """Worker processing ONE domestic symbol across its real main contracts for exact event alignment."""
    (
        sym,
        archive_root_str,
        history_end_date,
        start_date,
        timeframes,
        event_rows,  # list of (event_idx, contract_code, tf, open_ts, sgn)
    ) = args
    root = Path(archive_root_str)
    cutoff_ts = _parse_date_wall_end_excl(history_end_date)
    if cutoff_ts > DESIGN_2025_START_TS:
        raise LeakageGuardError(f"Worker cutoff_ts={cutoff_ts} > DESIGN_2025_START_TS")

    specs = load_cost_specs()
    spec = get_or_build_cost_spec(sym, cost_specs=specs)
    data_cutoff = f"{history_end_date} 23:59:59"
    start_year = max(2015, int(str(start_date)[:4]) - 1)

    # Group needed event indices by (contract_code, tf)
    by_con_tf: dict[tuple[str, str], list[tuple[int, int, int]]] = {}
    needed_contracts: set[str] = set()
    needed_tfs: set[str] = set()
    for ev_i, con, tf, ots, sgn in event_rows:
        by_con_tf.setdefault((con, tf), []).append((int(ev_i), int(ots), int(sgn)))
        needed_contracts.add(con)
        needed_tfs.add(tf)

    try:
        segs = load_cont_quote_segments(root, sym, start_date=start_date, end_date=history_end_date)
    except FileNotFoundError:
        return {"symbol": sym, "hits": [], "n_expected": len(event_rows), "n_matched": 0}

    c_sym_root = root / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(sym)
    if not c_sym_root.is_dir():
        return {"symbol": sym, "hits": [], "n_expected": len(event_rows), "n_matched": 0}

    # Index series per TF for exact ratio-anchored warmup (matches `scan_domestic_real_contract_history` 1:1)
    idx_by_tf: dict[str, OHLCVSeries] = {}
    for tf in sorted(needed_tfs):
        try:
            idx_by_tf[tf] = load_tq_archive_series(
                root,
                sym,
                tf,
                source="auto",
                allow_2026=False,
                data_cutoff=data_cutoff,
                cost_specs=specs,
                train_start_year=start_year,
                eval_end_year=2024,
                allow_pre2025_train=True,
                warmup_bars=700,
            )
        except (FileNotFoundError, DataBoundaryViolation):
            continue

    hits: list[tuple[int, int]] = []  # (event_idx, uint64_mask)
    seen_event_ids: set[int] = set()

    # Map contract_code -> segments (a contract code appears once per quote segment)
    for contract_code, d0, d1 in segs:
        if contract_code not in needed_contracts:
            continue
        con_tfs = [tf for tf in timeframes if (contract_code, tf) in by_con_tf]
        if not con_tfs:
            continue
        cdir = resolve_contract_dir(c_sym_root, contract_code, d0, d1)
        if cdir is None:
            continue
        seg_start_ts = _parse_date_wall_start(d0)
        seg_end_ts = min(_parse_date_wall_end_excl(d1), cutoff_ts)
        if seg_end_ts <= seg_start_ts:
            continue

        df_1m: pd.DataFrame | None = None
        if any(tf in SESSION_BAR_TFS for tf in con_tfs):
            f_1m = cdir / "1m.parquet"
            if f_1m.is_file():
                try:
                    tmp1 = pd.read_parquet(f_1m, columns=["datetime", "open", "high", "low", "close"])
                    if not tmp1.empty:
                        df_1m = tmp1
                except Exception:
                    df_1m = None

        for tf in con_tfs:
            pending = [row for row in by_con_tf[(contract_code, tf)] if row[0] not in seen_event_ids]
            if not pending:
                continue
            tf_min = _tf_to_minutes(tf)
            o_ts = c_ts = o = h = l = c = None
            if tf in SESSION_BAR_TFS and df_1m is not None:
                agg = aggregate_1m_df_to_session_bars(df_1m, tf_min)
                if not agg.empty:
                    o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                    o = agg["open"].to_numpy(dtype=np.float64)
                    h = agg["high"].to_numpy(dtype=np.float64)
                    l = agg["low"].to_numpy(dtype=np.float64)
                    c = agg["close"].to_numpy(dtype=np.float64)
            if o_ts is None:
                try:
                    o_ts, c_ts, o, h, l, c, _ = _load_contract_bar_arrays(cdir, tf, sym)
                except (FileNotFoundError, ValueError):
                    continue

            ser_c = build_ohlc_series_from_arrays(
                symbol=contract_code,
                timeframe=tf,
                open_ts=o_ts,
                open_p=o,
                high_p=h,
                low_p=l,
                close_p=c,
                cost_spec=spec,
                close_ts=c_ts,
                is_24x7=False,
                has_price_limits=True,
            )
            try:
                ser_c = slice_ohlc_series_to_close_cutoff(ser_c, cutoff_ts)
            except DataBoundaryViolation:
                continue

            ew_seg = (ser_c.open_ts >= seg_start_ts) & (ser_c.close_ts <= seg_end_ts)
            if not bool(np.any(ew_seg)):
                continue
            ser_c = OHLCVSeries(
                symbol=ser_c.symbol,
                code=sym,
                timeframe=ser_c.timeframe,
                tf_seconds=ser_c.tf_seconds,
                open_ts=ser_c.open_ts,
                close_ts=ser_c.close_ts,
                open=ser_c.open,
                high=ser_c.high,
                low=ser_c.low,
                close=ser_c.close,
                is_limit_lock=ser_c.is_limit_lock,
                cost_spec=ser_c.cost_spec,
                limit_lock_dir=ser_c.limit_lock_dir,
                eval_window_mask=ew_seg,
            )
            ser_c, _ = _prepend_ratio_anchored_index_warmup(ser_c, idx_by_tf.get(tf), target_pre_bars=600)
            if int(ser_c.close_ts[-1]) > int(cutoff_ts):
                raise LeakageGuardError(f"Domestic series {contract_code} {tf} close_ts exceeded <=2024 cutoff!")

            ts_to_bar: dict[int, int] = {}
            for b_i, ts_v in enumerate(ser_c.open_ts.tolist()):
                if bool(ser_c.eval_window_mask[b_i]):
                    ts_to_bar[int(ts_v)] = b_i

            # Only scan FSMs if at least one pending timestamp lands inside this segment's eval window
            matched_here = [(ev_i, ts_to_bar[ots], sgn) for ev_i, ots, sgn in pending if ots in ts_to_bar]
            if not matched_here:
                continue

            masks_by_sgn = extract_11fsm_substate_masks(ser_c.open, ser_c.high, ser_c.low, ser_c.close)
            for ev_i, b_i, sgn in matched_here:
                hits.append((ev_i, int(masks_by_sgn[sgn][b_i])))
                seen_event_ids.add(ev_i)

            del ser_c, masks_by_sgn

        del df_1m
        gc.collect()

    del idx_by_tf
    gc.collect()
    return {"symbol": sym, "hits": hits, "n_expected": len(event_rows), "n_matched": len(hits)}


def _build_pool_fsm11_masks_domestic(
    pool: CachedPoolView,
    *,
    archive_root: Path,
    history_end_date: str,
    start_date: str,
    max_workers: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute exact 1-to-1 `(N,)` uint64 masks & valid bool flags for one domestic CachedPoolView."""
    by_sym: dict[str, list[tuple[int, str, str, int, int]]] = {}
    for i in range(pool.n):
        sym = pool.symbols[int(pool.sym_idx[i])]
        con = pool.contracts[int(pool.contract_idx[i])]
        tf = pool.timeframes[int(pool.tf_idx[i])]
        by_sym.setdefault(sym, []).append((i, con, tf, int(pool.open_ts[i]), int(pool.sgn[i])))

    masks = np.zeros(pool.n, dtype=np.uint64)
    valid = np.zeros(pool.n, dtype=bool)
    tasks = [
        (sym, str(archive_root), history_end_date, start_date, tuple(pool.timeframes), rows)
        for sym, rows in sorted(by_sym.items())
    ]

    if max_workers <= 1:
        for t in tasks:
            res = _scan_domestic_symbol_for_fsm_cache(t)
            for ev_i, mv in res["hits"]:
                masks[ev_i] = np.uint64(mv)
                valid[ev_i] = True
            print(
                f"  [fsm11-dom] {res['symbol']}: matched {res['n_matched']}/{res['n_expected']}",
                flush=True,
            )
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as ex:
            futs = [ex.submit(_scan_domestic_symbol_for_fsm_cache, t) for t in tasks]
            for fut in concurrent.futures.as_completed(futs):
                res = fut.result()
                for ev_i, mv in res["hits"]:
                    masks[ev_i] = np.uint64(mv)
                    valid[ev_i] = True
                print(
                    f"  [fsm11-dom] {res['symbol']}: matched {res['n_matched']}/{res['n_expected']}",
                    flush=True,
                )
    return masks, valid


def _build_pool_fsm11_masks_mt4(
    pool: CachedPoolView,
    *,
    mt4_sqlite: Path,
    history_end_date: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute exact 1-to-1 `(N,)` uint64 masks & valid bool flags for MT4 CachedPoolView."""
    end_d = dt.date.fromisoformat(str(history_end_date)[:10]) + dt.timedelta(days=1)
    end_utc = int(dt.datetime(end_d.year, end_d.month, end_d.day, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    if end_utc > MT4_2025_START_UTC:
        raise LeakageGuardError(f"MT4 end_utc={end_utc} > MT4_2025_START_UTC={MT4_2025_START_UTC}")

    by_sym_tf: dict[tuple[str, str], list[tuple[int, int, int]]] = {}
    for i in range(pool.n):
        sym = pool.symbols[int(pool.sym_idx[i])]
        tf = pool.timeframes[int(pool.tf_idx[i])]
        by_sym_tf.setdefault((sym, tf), []).append((i, int(pool.open_ts[i]), int(pool.sgn[i])))

    masks = np.zeros(pool.n, dtype=np.uint64)
    valid = np.zeros(pool.n, dtype=bool)
    for (sym, tf), rows in sorted(by_sym_tf.items()):
        ser = load_mt4_sqlite_series(
            mt4_sqlite,
            sym,
            tf,
            eval_start_ts=MT4_2021_START_UTC,
            eval_end_ts=end_utc - 1,
            warmup_bars=600,
        )
        ser = slice_ohlc_series_to_close_cutoff(ser, MT4_2025_START_UTC - 1)
        if int(ser.close_ts[-1]) >= MT4_2025_START_UTC:
            raise LeakageGuardError(f"MT4 {sym} {tf} close_ts={int(ser.close_ts[-1])} >= MT4_2025_START_UTC!")

        ts_to_bar = {int(ts_v): b_i for b_i, ts_v in enumerate(ser.open_ts.tolist())}
        masks_by_sgn = extract_11fsm_substate_masks(ser.open, ser.high, ser.low, ser.close)
        matched = 0
        for ev_i, ots, sgn in rows:
            b_i = ts_to_bar.get(ots)
            if b_i is not None:
                masks[ev_i] = np.uint64(masks_by_sgn[sgn][b_i])
                valid[ev_i] = True
                matched += 1
        print(f"  [fsm11-mt4] {sym} {tf}: matched {matched}/{len(rows)}", flush=True)
    return masks, valid


def build_pre2025_fsm11_cache(
    *,
    fast_cache_npz: Path | str = DEFAULT_FAST_CACHE_NPZ,
    domestic_archive: Path | str = Path("market-data/tq-pro-archive"),
    mt4_sqlite: Path | str = Path("market-data/curated/mt4/live-bars/closed_bars.sqlite3"),
    out_npz_path: Path | str = DEFAULT_FSM11_CACHE_NPZ,
    include_short_5m10m: bool = False,
    max_workers: int = 3,
) -> dict[str, Any]:
    """Build read-only `<= 2024-12-31` 11-FSM companion cache aligned 1:1 with `pre2025_fast_cache.npz`."""
    t0 = time.time()
    fast_cache = load_pre2025_fast_cache(fast_cache_npz)
    hist_end = str(fast_cache.meta["history_end_date"])[:10]
    if hist_end > "2024-12-31":
        raise LeakageGuardError(f"Refused to build FSM11 cache beyond 2024-12-31 (got {hist_end})")

    arch_root = Path(domestic_archive)
    mt4_p = Path(mt4_sqlite)

    bundle: dict[str, np.ndarray] = {}
    pool_stats: dict[str, Any] = {}

    print(
        f"[fsm11-cache 1/2] Scanning domestic All_15 real main contracts ({fast_cache.dom_all15.n} events, workers={max_workers})...",
        flush=True,
    )
    m_dom, v_dom = _build_pool_fsm11_masks_domestic(
        fast_cache.dom_all15,
        archive_root=arch_root,
        history_end_date=hist_end,
        start_date="2016-01-01",
        max_workers=max_workers,
    )
    bundle["dom_all15__fsm11_mask"] = m_dom
    bundle["dom_all15__fsm11_valid"] = v_dom
    pool_stats["dom_all15"] = {
        "n_events": int(fast_cache.dom_all15.n),
        "n_matched": int(np.sum(v_dom)),
        "match_rate": round(float(np.mean(v_dom)), 6) if fast_cache.dom_all15.n > 0 else 0.0,
    }

    if include_short_5m10m and fast_cache.dom_short_5m10m is not None:
        print(
            f"[fsm11-cache extra] Scanning domestic 5m/10m real main contracts ({fast_cache.dom_short_5m10m.n} events)...",
            flush=True,
        )
        m_sh, v_sh = _build_pool_fsm11_masks_domestic(
            fast_cache.dom_short_5m10m,
            archive_root=arch_root,
            history_end_date=hist_end,
            start_date="2021-01-01",
            max_workers=max_workers,
        )
        bundle["dom_short_5m10m__fsm11_mask"] = m_sh
        bundle["dom_short_5m10m__fsm11_valid"] = v_sh
        pool_stats["dom_short_5m10m"] = {
            "n_events": int(fast_cache.dom_short_5m10m.n),
            "n_matched": int(np.sum(v_sh)),
            "match_rate": round(float(np.mean(v_sh)), 6) if fast_cache.dom_short_5m10m.n > 0 else 0.0,
        }

    if fast_cache.mt4 is not None and mt4_p.is_file():
        print(f"[fsm11-cache 2/2] Scanning MT4 XAUUSD/OILUSD ({fast_cache.mt4.n} events)...", flush=True)
        m_mt4, v_mt4 = _build_pool_fsm11_masks_mt4(
            fast_cache.mt4,
            mt4_sqlite=mt4_p,
            history_end_date=hist_end,
        )
        bundle["mt4__fsm11_mask"] = m_mt4
        bundle["mt4__fsm11_valid"] = v_mt4
        pool_stats["mt4"] = {
            "n_events": int(fast_cache.mt4.n),
            "n_matched": int(np.sum(v_mt4)),
            "match_rate": round(float(np.mean(v_mt4)), 6) if fast_cache.mt4.n > 0 else 0.0,
        }

    out_p = Path(out_npz_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out_p, **bundle)

    h_sha = hashlib.sha256()
    with out_p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h_sha.update(chunk)

    meta_doc = {
        "schema": FSM11_CACHE_SCHEMA,
        "version": __version__,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 2),
        "history_end_date": hist_end,
        "parent_fast_cache_npz": str(fast_cache_npz),
        "parent_fast_cache_sha256": str(fast_cache.meta.get("cache_npz_sha256", "")),
        "fsm11_cache_sha256": h_sha.hexdigest(),
        "n_substates": N_FSM11_SUBSTATES,
        "substates": [
            {
                "bit": s.bit,
                "code": s.code,
                "fsm_group": s.fsm_group,
                "fsm_group_cn": s.fsm_group_cn,
                "cn_name": s.cn_name,
                "role_hint": s.role_hint,
                "cn_desc": s.cn_desc,
            }
            for s in FSM11_SUBSTATE_SPECS
        ],
        "zero_leakage_proof": {
            **fast_cache.meta["zero_leakage_proof"],
            "vault_cartridge_consumption": 0,
        },
        "pools": pool_stats,
    }
    meta_p = out_p.with_suffix(".meta.json")
    meta_p.write_text(json.dumps(meta_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[fsm11-cache DONE] elapsed={meta_doc['elapsed_seconds']}s, stats={pool_stats}, out={out_p}",
        flush=True,
    )
    return meta_doc


@dataclass
class LoadedFsm11Cache:
    fast_cache: Pre2025FastCache
    meta: dict[str, Any]
    dom_all15_mask: np.ndarray
    dom_all15_valid: np.ndarray
    mt4_mask: np.ndarray | None
    mt4_valid: np.ndarray | None
    dom_short_mask: np.ndarray | None
    dom_short_valid: np.ndarray | None


def load_fsm11_dissector_cache(
    *,
    fast_cache_npz: Path | str = DEFAULT_FAST_CACHE_NPZ,
    fsm11_cache_npz: Path | str = DEFAULT_FSM11_CACHE_NPZ,
) -> LoadedFsm11Cache:
    """Load read-only `<= 2024-12-31` fast cache + 11-FSM companion bitmask cache with strict SHA & date checks."""
    fc = load_pre2025_fast_cache(fast_cache_npz)
    fp = Path(fsm11_cache_npz)
    mp = fp.with_suffix(".meta.json")
    if not fp.is_file() or not mp.is_file():
        raise FileNotFoundError(
            f"FSM11 cache missing: {fp}. Run `python -m quant_lib.self_learner.phase3_atlas.fsm_runner_stop_dissector build-cache` first."
        )
    meta = json.loads(mp.read_text(encoding="utf-8"))
    if str(meta.get("history_end_date", ""))[:10] > "2024-12-31":
        raise LeakageGuardError(f"FSM11 cache history_end_date={meta.get('history_end_date')} > 2024-12-31")
    parent_sha = str(fc.meta.get("cache_npz_sha256", ""))
    if meta.get("parent_fast_cache_sha256") and parent_sha and meta["parent_fast_cache_sha256"] != parent_sha:
        raise ValueError(
            f"Parent fast-cache SHA256 mismatch: fsm11_meta={meta['parent_fast_cache_sha256'][:12]} vs fast_cache={parent_sha[:12]}"
        )

    with np.load(fp, allow_pickle=False) as npz:
        dom_m = np.asarray(npz["dom_all15__fsm11_mask"], dtype=np.uint64)
        dom_v = np.asarray(npz["dom_all15__fsm11_valid"], dtype=bool)
        if dom_m.shape[0] != fc.dom_all15.n:
            raise ValueError(f"dom_all15 length mismatch: fsm11={dom_m.shape[0]} vs fast={fc.dom_all15.n}")
        mt4_m = np.asarray(npz["mt4__fsm11_mask"], dtype=np.uint64) if "mt4__fsm11_mask" in npz else None
        mt4_v = np.asarray(npz["mt4__fsm11_valid"], dtype=bool) if "mt4__fsm11_valid" in npz else None
        if mt4_m is not None and fc.mt4 is not None and mt4_m.shape[0] != fc.mt4.n:
            raise ValueError(f"mt4 length mismatch: fsm11={mt4_m.shape[0]} vs fast={fc.mt4.n}")
        sh_m = (
            np.asarray(npz["dom_short_5m10m__fsm11_mask"], dtype=np.uint64)
            if "dom_short_5m10m__fsm11_mask" in npz
            else None
        )
        sh_v = (
            np.asarray(npz["dom_short_5m10m__fsm11_valid"], dtype=bool)
            if "dom_short_5m10m__fsm11_valid" in npz
            else None
        )

    return LoadedFsm11Cache(
        fast_cache=fc,
        meta=meta,
        dom_all15_mask=dom_m,
        dom_all15_valid=dom_v,
        mt4_mask=mt4_m,
        mt4_valid=mt4_v,
        dom_short_mask=sh_m,
        dom_short_valid=sh_v,
    )


# ---------------------------------------------------------------------------
# 3. Statistical Core: Physical-Wave Dedup, Day-Cluster Bootstrap & Fat-Tail-Safe Audit
# ---------------------------------------------------------------------------


def _dedup_pool_indices_by_physical_wave(
    pool: CachedPoolView,
    idx: np.ndarray,
    *,
    priority_scores: np.ndarray | None = None,
) -> np.ndarray:
    """Keep ONE representative event per cross-TF physical wave cluster (zero double-counting)."""
    if idx.size <= 1:
        return idx
    rows = []
    for loc_i, abs_i in enumerate(idx.tolist()):
        lad = pool.ladders[int(pool.ladder_idx[abs_i])]
        score = float(priority_scores[loc_i]) if priority_scores is not None else -float(pool.close_ts[abs_i])
        rows.append(
            SimpleNamespace(
                symbol=pool.symbols[int(pool.sym_idx[abs_i])],
                timeframe=pool.timeframes[int(pool.tf_idx[abs_i])],
                direction=int(pool.sgn[abs_i]),
                decision_close_ts=int(pool.close_ts[abs_i]),
                ma_fms=lad,
                initial_stop_ticks=float(pool.stop_ticks[abs_i]),
                entry_edge_score=score,
                _loc_i=loc_i,
            )
        )
    assignments = assign_causal_wave_clusters(rows)
    best_by_cid: dict[int, tuple[float, int]] = {}
    for row, asg in zip(rows, assignments):
        cid = int(asg.wave_cluster_id)
        sc = float(row.entry_edge_score)
        prev = best_by_cid.get(cid)
        if prev is None or sc > prev[0]:
            best_by_cid[cid] = (sc, int(row._loc_i))
    kept_locs = sorted(v[1] for v in best_by_cid.values())
    return idx[np.asarray(kept_locs, dtype=np.int64)]


def _trading_day_ids(close_ts: np.ndarray, *, is_mt4: bool) -> np.ndarray:
    shift = 0 if is_mt4 else int(DOMESTIC_TRADING_DAY_SHIFT_SEC)
    return ((close_ts.astype(np.int64) + shift) // 86400).astype(np.int64)


def _day_cluster_bootstrap_diff_p(
    day_ids: np.ndarray,
    values: np.ndarray,
    mask_on: np.ndarray,
    *,
    alternative: str = "greater",  # "greater": mean(on) > mean(off), "less": mean(on) < mean(off)
    n_boot: int = 500,
    seed: int = 20261208,
) -> float:
    """One-sided trading-day block-bootstrap p-value for difference in means `mean(on) - mean(off)`."""
    on = np.asarray(mask_on, dtype=bool)
    n_on = int(np.sum(on))
    n_off = int(on.size - n_on)
    if n_on < 8 or n_off < 8:
        return 1.0

    uniq_days, inv = np.unique(day_ids, return_inverse=True)
    n_d = int(uniq_days.size)
    if n_d < 8:
        return 1.0

    # Aggregate sums & counts per day for O(n_boot * n_d) fast vectorized bootstrap
    v = values.astype(np.float64)
    on_f = on.astype(np.float64)
    off_f = (~on).astype(np.float64)
    day_on_cnt = np.bincount(inv, weights=on_f, minlength=n_d)
    day_on_sum = np.bincount(inv, weights=v * on_f, minlength=n_d)
    day_off_cnt = np.bincount(inv, weights=off_f, minlength=n_d)
    day_off_sum = np.bincount(inv, weights=v * off_f, minlength=n_d)

    rng = np.random.default_rng(seed)
    draw = rng.integers(0, n_d, size=(n_boot, n_d))
    s_on = day_on_sum[draw].sum(axis=1)
    c_on = day_on_cnt[draw].sum(axis=1)
    s_off = day_off_sum[draw].sum(axis=1)
    c_off = day_off_cnt[draw].sum(axis=1)
    ok = (c_on >= 1.0) & (c_off >= 1.0)
    if int(np.sum(ok)) < 50:
        return 1.0
    diffs = (s_on[ok] / c_on[ok]) - (s_off[ok] / c_off[ok])
    if alternative == "less":
        return float((np.sum(diffs >= 0.0) + 1) / (diffs.size + 1))
    return float((np.sum(diffs <= 0.0) + 1) / (diffs.size + 1))


def _evaluate_binary_mask_economics(
    *,
    mask_on: np.ndarray,
    r1_trail: np.ndarray,
    r2_trail: np.ndarray,
    r2_fixed: np.ndarray,
    hit_3r: np.ndarray,
    inst_stop: np.ndarray,
    fade_flag: np.ndarray,
    day_ids: np.ndarray,
    is_top5: np.ndarray,
    top5_sum_r: float,
    base_sum_2t: float,
    base_winz_2t: float,
    base_stop_rate: float,
    base_run_rate: float,
    base_mean_2t: float,
    n_boot: int = 500,
    seed: int = 20261208,
) -> dict[str, Any]:
    """Compute complete runner-lifting AND mine-clearing (fat-tail-safe) metrics for a boolean mask."""
    n = int(r2_trail.size)
    on = np.asarray(mask_on, dtype=bool)
    n_on = int(np.sum(on))
    n_off = n - n_on
    if n_on == 0 or n_off == 0:
        return {"n_on": n_on, "n_off": n_off, "valid": False}

    on_r1 = r1_trail[on]
    on_r2 = r2_trail[on]
    off_r2 = r2_trail[~on]
    on_f2 = r2_fixed[on]
    off_f2 = r2_fixed[~on]

    p_run_on = float(np.mean(hit_3r[on]))
    p_run_off = float(np.mean(hit_3r[~on]))
    p_stop_on = float(np.mean(inst_stop[on]))
    p_stop_off = float(np.mean(inst_stop[~on]))
    p_fade_on = float(np.mean(fade_flag[on]))

    # P(state=1 | runner) vs P(state=1 | instant_stop)
    n_run_tot = int(np.sum(hit_3r))
    n_stop_tot = int(np.sum(inst_stop))
    p_on_given_run = float(np.sum(on & hit_3r) / max(n_run_tot, 1))
    p_on_given_stop = float(np.sum(on & inst_stop) / max(n_stop_tot, 1))

    mean_1t_on = float(np.mean(on_r1))
    mean_2t_on = float(np.mean(on_r2))
    mean_2t_off = float(np.mean(off_r2))
    delta_mean_2t = mean_2t_on - mean_2t_off
    delta_f2_2t = float(np.mean(on_f2) - np.mean(off_f2))
    delta_run_rate = p_run_on - p_run_off
    delta_stop_rate = p_stop_on - p_stop_off

    # Mine-clearing / Fat-tail safety evaluation (if we veto `0x` or downweight `0.5x` events where `on==True`)
    top5_hit_cnt = int(np.sum(is_top5 & on))
    top5_hit_r = float(np.sum(r2_trail[is_top5 & on]))
    veto_fat_tail_ret = 1.0 - (top5_hit_r / max(top5_sum_r, 1e-9)) if top5_sum_r > 0 else 1.0
    soft_fat_tail_ret = 1.0 - (0.5 * top5_hit_r / max(top5_sum_r, 1e-9)) if top5_sum_r > 0 else 1.0

    veto_sum_2t = float(np.sum(off_r2))
    veto_winz_2t = float(compute_winsorized_top_pct_net_r(off_r2, top_pct=0.05, cap_r=1.90))
    veto_stop_rate = p_stop_off

    soft_r2 = np.where(on, 0.5 * r2_trail, r2_trail)
    soft_sum_2t = float(np.sum(soft_r2))
    soft_winz_2t = float(compute_winsorized_top_pct_net_r(soft_r2, top_pct=0.05, cap_r=1.90))

    # Stop-cut fraction vs Fat-tail-kill fraction efficiency ratio
    stops_cut_frac = float(np.sum(on & inst_stop) / max(n_stop_tot, 1))
    tail_kill_frac = max(0.0, 1.0 - veto_fat_tail_ret)
    mine_efficiency = stops_cut_frac / max(tail_kill_frac, 0.005)

    p_lift_r = _day_cluster_bootstrap_diff_p(
        day_ids, r2_trail, on, alternative="greater", n_boot=n_boot, seed=seed
    )
    p_lift_run = _day_cluster_bootstrap_diff_p(
        day_ids, hit_3r.astype(np.float64), on, alternative="greater", n_boot=n_boot, seed=seed + 1
    )
    p_hurt_r = _day_cluster_bootstrap_diff_p(
        day_ids, r2_trail, on, alternative="less", n_boot=n_boot, seed=seed + 2
    )
    p_more_stop = _day_cluster_bootstrap_diff_p(
        day_ids, inst_stop.astype(np.float64), on, alternative="greater", n_boot=n_boot, seed=seed + 3
    )

    return {
        "valid": True,
        "n_on": n_on,
        "n_off": n_off,
        "coverage": round(n_on / float(n), 4),
        "p_on_given_runner": round(p_on_given_run, 4),
        "p_on_given_stop": round(p_on_given_stop, 4),
        "runner_vs_stop_light_diff": round(p_on_given_run - p_on_given_stop, 4),
        "p_runner_on": round(p_run_on, 4),
        "p_runner_off": round(p_run_off, 4),
        "delta_runner_rate": round(delta_run_rate, 4),
        "p_stop_on": round(p_stop_on, 4),
        "p_stop_off": round(p_stop_off, 4),
        "delta_stop_rate": round(delta_stop_rate, 4),
        "p_fade_on": round(p_fade_on, 4),
        "mean_1t_trail_on": round(mean_1t_on, 4),
        "mean_2t_trail_on": round(mean_2t_on, 4),
        "mean_2t_trail_off": round(mean_2t_off, 4),
        "delta_mean_2t_trail": round(delta_mean_2t, 4),
        "sum_2t_trail_on": round(float(np.sum(on_r2)), 2),
        "mean_2t_fixed_on": round(float(np.mean(on_f2)), 4),
        "delta_mean_2t_fixed": round(delta_f2_2t, 4),
        "winsorized_95_on_2t": round(float(compute_winsorized_top_pct_net_r(on_r2, top_pct=0.05, cap_r=1.90)), 2),
        "p_boot_lift_2t": round(p_lift_r, 4),
        "p_boot_lift_runner": round(p_lift_run, 4),
        "p_boot_hurt_2t": round(p_hurt_r, 4),
        "p_boot_more_stop": round(p_more_stop, 4),
        "fat_tail_audit": {
            "top5pct_hit_count": top5_hit_cnt,
            "top5pct_hit_r": round(top5_hit_r, 2),
            "stops_cut_frac": round(stops_cut_frac, 4),
            "tail_kill_frac": round(tail_kill_frac, 4),
            "mine_efficiency_ratio": round(mine_efficiency, 2),
            "veto_0x_delta_net_2t_r": round(veto_sum_2t - base_sum_2t, 2),
            "veto_0x_delta_winz95_2t_r": round(veto_winz_2t - base_winz_2t, 2),
            "veto_0x_delta_stop_rate": round(veto_stop_rate - base_stop_rate, 4),
            "veto_0x_fat_tail_retention": round(veto_fat_tail_ret, 4),
            "soft_0p5x_delta_net_2t_r": round(soft_sum_2t - base_sum_2t, 2),
            "soft_0p5x_delta_winz95_2t_r": round(soft_winz_2t - base_winz_2t, 2),
            "soft_0p5x_fat_tail_retention": round(soft_fat_tail_ret, 4),
        },
        "base_ref": {
            "base_runner_rate": round(base_run_rate, 4),
            "base_stop_rate": round(base_stop_rate, 4),
            "base_mean_2t": round(base_mean_2t, 4),
        },
    }


def _classify_mine_safety(row: Mapping[str, Any]) -> str:
    """Classify a negative-expectancy / high-stop state or combo under `KF-11/KF-26`."""
    fa = row["fat_tail_audit"]
    veto_dn = float(fa["veto_0x_delta_net_2t_r"])
    veto_dw = float(fa["veto_0x_delta_winz95_2t_r"])
    veto_ret = float(fa["veto_0x_fat_tail_retention"])
    soft_ret = float(fa["soft_0p5x_fat_tail_retention"])
    soft_dw = float(fa["soft_0p5x_delta_winz95_2t_r"])
    d_stop = float(row["delta_stop_rate"])
    mean_on = float(row["mean_2t_trail_on"])

    if mean_on < 0.0 and d_stop > 0.02 and veto_dn > 0.0 and veto_dw > 0.0 and veto_ret >= 0.92:
        return "SAFE_MINE_CLEAR_0X"
    if mean_on < 0.0 and d_stop > 0.02 and soft_dw > 0.0 and soft_ret >= 0.95:
        return "SOFT_DOWNWEIGHT_0P5X_ONLY"
    if d_stop > 0.02 and (veto_ret < 0.92 or veto_dn <= 0.0):
        return "FAT_TAIL_KILLER_TRAP"
    return "NEUTRAL_OR_POSITIVE"


def dissect_pool_cohort(
    pool: CachedPoolView,
    fsm_masks: np.ndarray,
    fsm_valid: np.ndarray,
    event_indices: np.ndarray,
    *,
    cohort_label: str,
    is_mt4: bool = False,
    dedup_waves: bool = True,
    priority_scores: np.ndarray | None = None,
    min_single_n: int = 20,
    min_pair_n: int = 20,
    n_boot: int = 500,
    max_top_pairs: int = 12,
    sample_fsm_mask: int | None = None,
) -> dict[str, Any]:
    """Run full 11-FSM single-state & 2-way cross-family runner-vs-stop dissection on one `<=2024` cohort."""
    raw_idx = np.asarray(event_indices, dtype=np.int64)
    # Enforce valid FSM alignment + finite outcomes + strictly pre-2025 lock
    if raw_idx.size > 0:
        assert_no_post_2024_timestamps(
            pool.close_ts[raw_idx],
            markets=(["mt4"] * int(raw_idx.size) if is_mt4 else None),
            context=f"dissect:{cohort_label}",
        )
    ok = (
        fsm_valid[raw_idx]
        & np.isfinite(pool.trail3p_net_1t[raw_idx])
        & np.isfinite(pool.trail3p_net_2t[raw_idx])
        & np.isfinite(pool.fixed2r_net_2t[raw_idx])
    )
    idx = raw_idx[ok]
    p_sc = priority_scores[ok] if priority_scores is not None else None
    n_before_dedup = int(idx.size)
    if dedup_waves and idx.size > 1:
        idx = _dedup_pool_indices_by_physical_wave(pool, idx, priority_scores=p_sc)

    n = int(idx.size)
    if n < 20:
        return {
            "cohort_label": cohort_label,
            "n_before_wave_dedup": n_before_dedup,
            "n_events": n,
            "insufficient_data": True,
            "single_states": [],
            "top_runner_lifting_pairs": [],
            "safe_mine_clearing_singles": [],
            "safe_mine_clearing_pairs": [],
            "fat_tail_killer_traps": [],
        }

    r1_trail = pool.trail3p_net_1t[idx].astype(np.float64)
    r2_trail = pool.trail3p_net_2t[idx].astype(np.float64)
    r2_fixed = pool.fixed2r_net_2t[idx].astype(np.float64)
    hit_3r = pool.hit_3r_before_sl[idx].astype(bool)
    inst_stop = pool.instant_stop[idx].astype(bool)
    fade_flag = pool.fade_1p5r_to_0r[idx].astype(bool)
    day_ids = _trading_day_ids(pool.close_ts[idx], is_mt4=is_mt4)

    base_sum_2t = float(np.sum(r2_trail))
    base_mean_1t = float(np.mean(r1_trail))
    base_mean_2t = float(np.mean(r2_trail))
    base_winz_2t = float(compute_winsorized_top_pct_net_r(r2_trail, top_pct=0.05, cap_r=1.90))
    base_run_rate = float(np.mean(hit_3r))
    base_stop_rate = float(np.mean(inst_stop))
    base_fade_rate = float(np.mean(fade_flag))

    top5_k = max(1, int(np.ceil(0.05 * n)))
    top5_ord = np.argsort(r2_trail)[::-1][:top5_k]
    is_top5 = np.zeros(n, dtype=bool)
    is_top5[top5_ord] = True
    top5_sum_r = float(np.sum(r2_trail[is_top5]))

    mat = unpack_bitmask_matrix(fsm_masks[idx])  # (n, 35) bool

    # --- A. All 35 single sub-states ---
    single_rows: list[dict[str, Any]] = []
    single_by_bit: dict[int, dict[str, Any]] = {}
    for sp in FSM11_SUBSTATE_SPECS:
        col = mat[:, sp.bit]
        n_on = int(np.sum(col))
        sample_lit = bool((int(sample_fsm_mask) >> sp.bit) & 1) if sample_fsm_mask is not None else None
        if n_on < min_single_n or (n - n_on) < min_single_n:
            row = {
                "bit": sp.bit,
                "code": sp.code,
                "fsm_group": sp.fsm_group,
                "fsm_group_cn": sp.fsm_group_cn,
                "cn_name": sp.cn_name,
                "role_hint": sp.role_hint,
                "sample_lit": sample_lit,
                "valid": False,
                "n_on": n_on,
                "coverage": round(n_on / float(n), 4),
            }
            single_rows.append(row)
            single_by_bit[sp.bit] = row
            continue

        econ = _evaluate_binary_mask_economics(
            mask_on=col,
            r1_trail=r1_trail,
            r2_trail=r2_trail,
            r2_fixed=r2_fixed,
            hit_3r=hit_3r,
            inst_stop=inst_stop,
            fade_flag=fade_flag,
            day_ids=day_ids,
            is_top5=is_top5,
            top5_sum_r=top5_sum_r,
            base_sum_2t=base_sum_2t,
            base_winz_2t=base_winz_2t,
            base_stop_rate=base_stop_rate,
            base_run_rate=base_run_rate,
            base_mean_2t=base_mean_2t,
            n_boot=n_boot,
            seed=20261208 + sp.bit * 17,
        )
        row = {
            "bit": sp.bit,
            "code": sp.code,
            "fsm_group": sp.fsm_group,
            "fsm_group_cn": sp.fsm_group_cn,
            "cn_name": sp.cn_name,
            "role_hint": sp.role_hint,
            "sample_lit": sample_lit,
            "mine_safety_class": _classify_mine_safety(econ),
            **econ,
        }
        single_rows.append(row)
        single_by_bit[sp.bit] = row

    # --- B. Cross-FSM 2-way combination search (different fsm_group ONLY, pre-screened fast then bootstrapped) ---
    # Exclude composite preset/guard bits from 2-way search so combos come purely from the 11 Canonical FSMs!
    atomic_bits = [sp.bit for sp in FSM11_SUBSTATE_SPECS if sp.fsm_group.startswith("FSM_")]
    cand_lift_pairs: list[tuple[float, int, int, np.ndarray]] = []
    cand_mine_pairs: list[tuple[float, int, int, np.ndarray]] = []

    for i_pos in range(len(atomic_bits)):
        b1 = atomic_bits[i_pos]
        sp1 = SUBSTATE_BY_BIT[b1]
        c1 = mat[:, b1]
        if int(np.sum(c1)) < min_pair_n:
            continue
        for j_pos in range(i_pos + 1, len(atomic_bits)):
            b2 = atomic_bits[j_pos]
            sp2 = SUBSTATE_BY_BIT[b2]
            if sp1.fsm_group == sp2.fsm_group:
                continue
            comb = c1 & mat[:, b2]
            n_c = int(np.sum(comb))
            if n_c < min_pair_n or (n - n_c) < min_pair_n:
                continue

            # Fast pre-scoring before running bootstrap
            mean_c = float(np.mean(r2_trail[comb]))
            run_c = float(np.mean(hit_3r[comb]))
            stop_c = float(np.mean(inst_stop[comb]))
            s1_m = float(single_by_bit[b1].get("mean_2t_trail_on", base_mean_2t))
            s2_m = float(single_by_bit[b2].get("mean_2t_trail_on", base_mean_2t))
            s1_run = float(single_by_bit[b1].get("p_runner_on", base_run_rate))
            s2_run = float(single_by_bit[b2].get("p_runner_on", base_run_rate))

            # Candidate runner-lifting synergy: beats baseline AND beats both individual parents on net R or runner rate
            if mean_c > base_mean_2t + 0.04 and run_c > base_run_rate + 0.02 and mean_c > max(s1_m, s2_m) - 0.01:
                synergy_score = (mean_c - base_mean_2t) + 1.5 * (run_c - max(s1_run, s2_run, base_run_rate))
                cand_lift_pairs.append((synergy_score, b1, b2, comb))

            # Candidate mine-clearing combo: negative net R, elevated stop rate, low fat-tail hit
            if mean_c < -0.02 and stop_c > base_stop_rate + 0.03:
                top5_hit_r = float(np.sum(r2_trail[is_top5 & comb]))
                ret = 1.0 - (top5_hit_r / max(top5_sum_r, 1e-9)) if top5_sum_r > 0 else 1.0
                stops_cut = float(np.sum(comb & inst_stop) / max(int(np.sum(inst_stop)), 1))
                # Score prioritizes cutting stops while preserving >=92% fat tails
                mine_score = (-mean_c) * (stops_cut * 10.0) * (1.0 if ret >= 0.92 else 0.25)
                cand_mine_pairs.append((mine_score, b1, b2, comb))

    cand_lift_pairs.sort(key=lambda x: x[0], reverse=True)
    cand_mine_pairs.sort(key=lambda x: x[0], reverse=True)

    top_lift_pairs: list[dict[str, Any]] = []
    for rank_i, (_, b1, b2, comb) in enumerate(cand_lift_pairs[: max_top_pairs * 2]):
        sp1, sp2 = SUBSTATE_BY_BIT[b1], SUBSTATE_BY_BIT[b2]
        econ = _evaluate_binary_mask_economics(
            mask_on=comb,
            r1_trail=r1_trail,
            r2_trail=r2_trail,
            r2_fixed=r2_fixed,
            hit_3r=hit_3r,
            inst_stop=inst_stop,
            fade_flag=fade_flag,
            day_ids=day_ids,
            is_top5=is_top5,
            top5_sum_r=top5_sum_r,
            base_sum_2t=base_sum_2t,
            base_winz_2t=base_winz_2t,
            base_stop_rate=base_stop_rate,
            base_run_rate=base_run_rate,
            base_mean_2t=base_mean_2t,
            n_boot=n_boot,
            seed=20262000 + b1 * 64 + b2,
        )
        parent_best_2t = max(
            float(single_by_bit[b1].get("mean_2t_trail_on", base_mean_2t)),
            float(single_by_bit[b2].get("mean_2t_trail_on", base_mean_2t)),
        )
        sample_lit = (
            bool(((int(sample_fsm_mask) >> b1) & 1) and ((int(sample_fsm_mask) >> b2) & 1))
            if sample_fsm_mask is not None
            else None
        )
        top_lift_pairs.append(
            {
                "bits": [b1, b2],
                "codes": [sp1.code, sp2.code],
                "cn_pair": f"{sp1.cn_name} + {sp2.cn_name}",
                "fsm_groups": [sp1.fsm_group, sp2.fsm_group],
                "sample_lit": sample_lit,
                "synergy_over_best_parent_2t": round(float(econ["mean_2t_trail_on"]) - parent_best_2t, 4),
                **econ,
            }
        )
    top_lift_pairs.sort(
        key=lambda x: (x["p_boot_lift_2t"] < 0.05, x["delta_mean_2t_trail"] + x["delta_runner_rate"]),
        reverse=True,
    )
    top_lift_pairs = top_lift_pairs[:max_top_pairs]

    safe_mine_pairs: list[dict[str, Any]] = []
    trap_pairs: list[dict[str, Any]] = []
    for _, b1, b2, comb in cand_mine_pairs[: max_top_pairs * 3]:
        sp1, sp2 = SUBSTATE_BY_BIT[b1], SUBSTATE_BY_BIT[b2]
        econ = _evaluate_binary_mask_economics(
            mask_on=comb,
            r1_trail=r1_trail,
            r2_trail=r2_trail,
            r2_fixed=r2_fixed,
            hit_3r=hit_3r,
            inst_stop=inst_stop,
            fade_flag=fade_flag,
            day_ids=day_ids,
            is_top5=is_top5,
            top5_sum_r=top5_sum_r,
            base_sum_2t=base_sum_2t,
            base_winz_2t=base_winz_2t,
            base_stop_rate=base_stop_rate,
            base_run_rate=base_run_rate,
            base_mean_2t=base_mean_2t,
            n_boot=n_boot,
            seed=20264000 + b1 * 64 + b2,
        )
        cls = _classify_mine_safety(econ)
        sample_lit = (
            bool(((int(sample_fsm_mask) >> b1) & 1) and ((int(sample_fsm_mask) >> b2) & 1))
            if sample_fsm_mask is not None
            else None
        )
        entry = {
            "bits": [b1, b2],
            "codes": [sp1.code, sp2.code],
            "cn_pair": f"{sp1.cn_name} + {sp2.cn_name}",
            "fsm_groups": [sp1.fsm_group, sp2.fsm_group],
            "sample_lit": sample_lit,
            "mine_safety_class": cls,
            **econ,
        }
        if cls in ("SAFE_MINE_CLEAR_0X", "SOFT_DOWNWEIGHT_0P5X_ONLY"):
            safe_mine_pairs.append(entry)
        elif cls == "FAT_TAIL_KILLER_TRAP":
            trap_pairs.append(entry)

    safe_mine_pairs.sort(
        key=lambda x: (
            x["mine_safety_class"] == "SAFE_MINE_CLEAR_0X",
            x["fat_tail_audit"]["veto_0x_delta_winz95_2t_r"],
            x["fat_tail_audit"]["mine_efficiency_ratio"],
        ),
        reverse=True,
    )
    safe_mine_pairs = safe_mine_pairs[:max_top_pairs]
    trap_pairs.sort(key=lambda x: x["fat_tail_audit"]["tail_kill_frac"], reverse=True)
    trap_pairs = trap_pairs[:6]

    safe_mine_singles = [
        r for r in single_rows if r.get("valid") and r.get("mine_safety_class") in ("SAFE_MINE_CLEAR_0X", "SOFT_DOWNWEIGHT_0P5X_ONLY")
    ]
    safe_mine_singles.sort(key=lambda x: x["fat_tail_audit"]["veto_0x_delta_winz95_2t_r"], reverse=True)

    trap_singles = [r for r in single_rows if r.get("valid") and r.get("mine_safety_class") == "FAT_TAIL_KILLER_TRAP"]
    trap_singles.sort(key=lambda x: x["fat_tail_audit"]["tail_kill_frac"], reverse=True)

    return {
        "cohort_label": cohort_label,
        "n_before_wave_dedup": n_before_dedup,
        "n_events": n,
        "n_runners": int(np.sum(hit_3r)),
        "n_instant_stops": int(np.sum(inst_stop)),
        "n_fades": int(np.sum(fade_flag)),
        "baseline": {
            "mean_1t_trail_r": round(base_mean_1t, 4),
            "mean_2t_trail_r": round(base_mean_2t, 4),
            "sum_2t_trail_r": round(base_sum_2t, 2),
            "winsorized_95_2t_r": round(base_winz_2t, 2),
            "top5pct_fat_tail_count": int(top5_k),
            "top5pct_fat_tail_sum_r": round(top5_sum_r, 2),
            "p_runner": round(base_run_rate, 4),
            "p_instant_stop": round(base_stop_rate, 4),
            "p_fade": round(base_fade_rate, 4),
        },
        "single_states": single_rows,
        "top_runner_lifting_pairs": top_lift_pairs,
        "safe_mine_clearing_singles": safe_mine_singles,
        "safe_mine_clearing_pairs": safe_mine_pairs,
        "fat_tail_killer_traps": trap_singles[:6] + trap_pairs[:4],
    }


def attach_cross_market_agreement(
    dom_res: dict[str, Any],
    mt4_res: dict[str, Any],
) -> None:
    """Annotate domestic single-state rows with MT4 cross-market direction agreement (in-place)."""
    mt4_by_bit = {int(r["bit"]): r for r in mt4_res.get("single_states", []) if r.get("valid")}
    for r in dom_res.get("single_states", []):
        if not r.get("valid"):
            r["mt4_cross_check"] = None
            continue
        m = mt4_by_bit.get(int(r["bit"]))
        if m is None:
            r["mt4_cross_check"] = {"available": False}
            continue
        same_r_sign = (float(r["delta_mean_2t_trail"]) * float(m["delta_mean_2t_trail"])) > 0.0
        same_run_sign = (float(r["delta_runner_rate"]) * float(m["delta_runner_rate"])) > 0.0
        r["mt4_cross_check"] = {
            "available": True,
            "mt4_n_on": int(m["n_on"]),
            "mt4_delta_mean_2t_trail": float(m["delta_mean_2t_trail"]),
            "mt4_delta_runner_rate": float(m["delta_runner_rate"]),
            "mt4_delta_stop_rate": float(m["delta_stop_rate"]),
            "same_expectancy_sign": bool(same_r_sign),
            "same_runner_sign": bool(same_run_sign),
        }


# ---------------------------------------------------------------------------
# 4. Sample Loaders (Triage Pool / Ad-Hoc Market Anchor / Custom OHLC JSON)
#    ALL strictly causal (`<= anchor_idx`) & outcome-stripped!
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DissectorSampleInput:
    sample_id: str
    label: str
    symbol: str
    timeframe: str
    sgn: int
    fms: tuple[int, int, int]
    anchor_ts: int
    anchor_ts_str: str
    bars_before_anchor: int
    features_18: np.ndarray  # (18,) float64
    fsm11_mask: int  # uint64 scalar bitmask strictly at anchor_idx (causal!)


def _build_sample_from_causal_bars(
    *,
    sample_id: str,
    label: str,
    symbol: str,
    timeframe: str,
    sgn: int,
    open_ts: np.ndarray,
    close_ts: np.ndarray,
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    anchor_idx: int,
    fms: tuple[int, int, int] | None = None,
    min_bars: int = 200,
) -> DissectorSampleInput:
    """Physically truncate bars strictly `<= anchor_idx`, then compute causal 18D + 11-FSM bitmask."""
    end_i = min(max(0, int(anchor_idx)), int(closes.shape[0]) - 1)
    if end_i + 1 < min_bars:
        raise ValueError(f"Sample {sample_id} has only {end_i + 1} bars before anchor (< {min_bars} required)")

    # PHYSICAL CAUSAL TRUNCATION: zero future bars can EVER touch feature or FSM computation!
    o_c = np.asarray(opens[: end_i + 1], dtype=np.float64)
    h_c = np.asarray(highs[: end_i + 1], dtype=np.float64)
    l_c = np.asarray(lows[: end_i + 1], dtype=np.float64)
    c_c = np.asarray(closes[: end_i + 1], dtype=np.float64)
    ot_c = np.asarray(open_ts[: end_i + 1], dtype=np.int64)
    ct_c = np.asarray(close_ts[: end_i + 1], dtype=np.int64)

    cache = SeriesFeatureCache.from_arrays(
        open_ts=ot_c,
        close_ts=ct_c,
        open_p=o_c,
        high_p=h_c,
        low_p=l_c,
        close_p=c_c,
        symbol=symbol,
        timeframe=timeframe,
    )
    use_fms = fms if fms is not None else deduce_fms_scale({}, cache, end_i, int(sgn))
    feat18 = compute_wide_context_18d(cache, end_i, int(sgn), use_fms)
    if not bool(np.all(np.isfinite(feat18))):
        raise ValueError(f"Non-finite 18D features on sample {sample_id}")

    fsm_masks = extract_11fsm_substate_masks(o_c, h_c, l_c, c_c)
    mask_val = int(fsm_masks[int(sgn)][end_i])

    return DissectorSampleInput(
        sample_id=sample_id,
        label=label,
        symbol=symbol,
        timeframe=timeframe,
        sgn=int(sgn),
        fms=tuple(int(x) for x in use_fms),
        anchor_ts=int(ot_c[end_i]),
        anchor_ts_str=_fmt_ts(int(ot_c[end_i])),
        bars_before_anchor=int(end_i + 1),
        features_18=feat18,
        fsm11_mask=mask_val,
    )


def load_triage_samples_for_dissector(
    pool_json_path: Path | str,
    *,
    repo_root: Path | str | None = None,
    families: Sequence[str] | None = None,
    sample_ids: Sequence[str] | None = None,
    min_bars: int = 200,
) -> tuple[list[DissectorSampleInput], list[dict[str, Any]]]:
    """Load outcome-stripped triage samples and extract BOTH 18D features AND exact causal 11-FSM bitmasks."""
    p_json = Path(pool_json_path)
    root = Path(repo_root) if repo_root else p_json.resolve().parents[2]
    raw_doc = json.loads(p_json.read_text(encoding="utf-8"))
    raw_items = raw_doc.get("items", []) if isinstance(raw_doc, Mapping) else list(raw_doc)

    fam_set = {f.strip() for f in families if f.strip()} if families else None
    id_set = {i.strip() for i in sample_ids if i.strip()} if sample_ids else None

    out: list[DissectorSampleInput] = []
    skipped: list[dict[str, Any]] = []

    for raw_it in raw_items:
        if not isinstance(raw_it, Mapping):
            continue
        if fam_set is not None and str(raw_it.get("family") or "").strip() not in fam_set:
            continue
        if id_set is not None and str(raw_it.get("id") or "").strip() not in id_set:
            continue

        clean = _strip_triage_outcomes(raw_it)
        sid = str(clean.get("id") or "UNKNOWN")
        fam = str(clean.get("family") or "unclassified")
        sym = str(clean.get("symbol") or "")
        tf = str(clean.get("timeframe") or "")
        sgn = _parse_direction(clean.get("direction"))
        if sgn is None:
            skipped.append({"id": sid, "reason": "missing_direction"})
            continue

        bars_rel = clean.get("bars_file")
        if not bars_rel:
            skipped.append({"id": sid, "reason": "missing_bars_file"})
            continue
        bf = Path(bars_rel)
        if not bf.is_absolute():
            bf = root / bf
        if not bf.is_file():
            skipped.append({"id": sid, "reason": f"bars_file_not_found:{bf}"})
            continue

        bars_doc = _strip_triage_outcomes(json.loads(bf.read_text(encoding="utf-8")))
        bars = bars_doc.get("bars") or []
        if not bars:
            skipped.append({"id": sid, "reason": "empty_bars"})
            continue

        e_idx = bars_doc.get("window_end_idx")
        s_idx = bars_doc.get("window_start_idx")
        if e_idx is None:
            e_idx = len(bars) - 1
        if s_idx is None:
            s_idx = e_idx
        e_idx = min(max(0, int(e_idx)), len(bars) - 1)
        s_idx = min(max(0, int(s_idx)), e_idx)

        causal_bars = bars[: e_idx + 1]
        if len(causal_bars) < min_bars:
            skipped.append({"id": sid, "reason": f"insufficient_bars:{len(causal_bars)}<{min_bars}"})
            continue

        open_ts = np.array([int(b["time"]) for b in causal_bars], dtype=np.int64)
        diffs = np.diff(open_ts)
        pos_diffs = diffs[diffs > 0]
        bar_step = int(np.median(pos_diffs)) if pos_diffs.size > 0 else 60
        close_ts = open_ts + bar_step
        opens = np.array([float(b["open"]) for b in causal_bars], dtype=np.float64)
        highs = np.array([float(b["high"]) for b in causal_bars], dtype=np.float64)
        lows = np.array([float(b["low"]) for b in causal_bars], dtype=np.float64)
        closes = np.array([float(b["close"]) for b in causal_bars], dtype=np.float64)

        cache_tmp = SeriesFeatureCache.from_arrays(
            open_ts=open_ts,
            close_ts=close_ts,
            open_p=opens,
            high_p=highs,
            low_p=lows,
            close_p=closes,
            symbol=sym,
            timeframe=tf,
        )
        fms, _ = _infer_triage_fms(clean, bars_doc, cache_tmp, e_idx, sgn)
        t_star, _, _ = _causal_anchor_for_triage_window(cache_tmp, s_idx, e_idx, sgn, fms)
        if t_star + 1 < min_bars:
            skipped.append({"id": sid, "reason": f"anchor_bars_lt_min:{t_star + 1}<{min_bars}"})
            continue

        try:
            rec = _build_sample_from_causal_bars(
                sample_id=sid,
                label=fam,
                symbol=sym,
                timeframe=tf,
                sgn=sgn,
                open_ts=open_ts,
                close_ts=close_ts,
                opens=opens,
                highs=highs,
                lows=lows,
                closes=closes,
                anchor_idx=t_star,
                fms=fms,
                min_bars=min_bars,
            )
            out.append(rec)
        except ValueError as exc:
            skipped.append({"id": sid, "reason": str(exc)})
    return out, skipped


def _parse_anchor_timestamp(time_str: str) -> int:
    """Parse `YYYY-MM-DD HH:MM[:SS]` or unix epoch into wall-clock / UTC integer seconds."""
    s = str(time_str).strip()
    if re.fullmatch(r"\d{9,12}", s):
        return int(s)
    s_norm = s.replace("T", " ").replace("/", "-")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            d = dt.datetime.strptime(s_norm, fmt)
            return int(d.replace(tzinfo=dt.timezone.utc).timestamp())
        except ValueError:
            continue
    raise ValueError(f"Unrecognized timestamp format: {time_str!r} (use 'YYYY-MM-DD HH:MM')")


def load_adhoc_market_anchor_sample(
    *,
    symbol: str,
    timeframe: str,
    anchor_time: str,
    direction: str,
    market: str = "auto",  # "auto" | "domestic" | "mt4"
    domestic_archive: Path | str = Path("market-data/tq-pro-archive"),
    curated_tianqin: Path | str = Path("market-data/curated/tianqin"),
    mt4_sqlite: Path | str = Path("market-data/curated/mt4/live-bars/closed_bars.sqlite3"),
    fms: tuple[int, int, int] | None = None,
    lookback_bars: int = 700,
) -> DissectorSampleInput:
    """Load causal OHLC bars ending at `(symbol, timeframe, anchor_time)` for instant sample dissection.

    Note: Even if the user supplies a 2025/2026 live/shadow sample, ONLY causal bars `<= anchor_time`
    are read to project its 18D vector & 11-FSM light-up state; historical dissection STILL runs
    100% strictly on `<= 2024-12-31` cached data (`0` vault cartridge consumption).
    """
    sgn = _parse_direction(direction)
    if sgn is None:
        raise ValueError(f"Invalid direction: {direction!r}")
    target_ts = _parse_anchor_timestamp(anchor_time)
    tf_min = _tf_to_minutes(timeframe)
    tf_sec = tf_min * 60

    mkt = market.lower().strip()
    if mkt == "auto":
        mkt = "mt4" if symbol.upper() in ("XAUUSD", "OILUSD", "USOIL", "WTI", "BRENT") else "domestic"

    o_ts = c_ts = o = h = l = c = None
    src_tag = ""

    if mkt == "mt4":
        _mt4_tf_map = {
            "1m": "M1", "3m": "3m", "5m": "M5", "10m": "10m",
            "15m": "M15", "30m": "M30", "60m": "H1", "120m": "120m",
            "240m": "H4", "1d": "D1", "d1": "D1",
        }
        db_tf = _mt4_tf_map.get(timeframe.lower().strip(), timeframe)
        con = sqlite3.connect(str(mt4_sqlite))
        try:
            q = """
            SELECT bar_time_server_epoch, open, high, low, close
            FROM canonical_bars
            WHERE symbol = ? AND timeframe = ? AND is_closed = 1 AND bar_time_server_epoch <= ?
            ORDER BY bar_time_server_epoch DESC
            LIMIT ?
            """
            rows = con.execute(q, (symbol.upper(), db_tf, int(target_ts), int(lookback_bars))).fetchall()
        finally:
            con.close()
        if not rows:
            raise FileNotFoundError(f"No MT4 bars found for {symbol} {timeframe} (db_tf={db_tf}) <= {anchor_time}")
        rows.reverse()
        o_ts = np.array([int(r[0]) for r in rows], dtype=np.int64)
        c_ts = o_ts + tf_sec
        o = np.array([float(r[1]) for r in rows], dtype=np.float64)
        h = np.array([float(r[2]) for r in rows], dtype=np.float64)
        l = np.array([float(r[3]) for r in rows], dtype=np.float64)
        c = np.array([float(r[4]) for r in rows], dtype=np.float64)
        src_tag = "mt4_sqlite"
    else:
        # Domestic: try specific contract directory in tq-pro-archive first, else curated tianqin, else archive index
        sym_clean = str(symbol).strip()
        und = normalize_underlying_symbol(sym_clean)
        is_specific_contract = bool(re.search(r"\d{3,4}$", sym_clean))

        if is_specific_contract:
            cdir = Path(domestic_archive) / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(und) / sym_clean.replace(".", "_")
            if not cdir.is_dir():
                cdir = Path(domestic_archive) / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(und) / sym_clean
            if cdir.is_dir():
                if timeframe in SESSION_BAR_TFS and (cdir / "1m.parquet").is_file():
                    df1 = pd.read_parquet(cdir / "1m.parquet", columns=["datetime", "open", "high", "low", "close"])
                    agg = aggregate_1m_df_to_session_bars(df1, tf_min)
                    if not agg.empty:
                        o_ts = agg["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        c_ts = agg["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                        o = agg["open"].to_numpy(dtype=np.float64)
                        h = agg["high"].to_numpy(dtype=np.float64)
                        l = agg["low"].to_numpy(dtype=np.float64)
                        c = agg["close"].to_numpy(dtype=np.float64)
                        src_tag = f"contract_1m:{sym_clean}"
                if o_ts is None:
                    try:
                        o_ts, c_ts, o, h, l, c, _ = _load_contract_bar_arrays(cdir, timeframe, und)
                        src_tag = f"contract:{sym_clean}"
                    except Exception:
                        o_ts = None

        # Try curated tianqin (covers 2016–2026!)
        if o_ts is None:
            cur_root = Path(curated_tianqin)
            cand_paths = [
                cur_root / und / timeframe,
                cur_root / und.replace(".", "_") / timeframe,
                cur_root / f"KQ.i@{und}" / timeframe,
            ]
            for cp in cand_paths:
                if cp.is_dir():
                    parqs = sorted(cp.glob("*.parquet"))
                    if parqs:
                        dfs = [pd.read_parquet(pf) for pf in parqs]
                        df = pd.concat(dfs, ignore_index=True)
                        tcol = "datetime" if "datetime" in df.columns else ("open_ts" if "open_ts" in df.columns else "time")
                        tv = df[tcol].to_numpy()
                        if np.issubdtype(tv.dtype, np.datetime64):
                            ts_arr = tv.astype("datetime64[s]").astype(np.int64)
                        else:
                            ts_i = tv.astype(np.int64)
                            ts_arr = (ts_i // 1_000_000_000) if (ts_i.size > 0 and abs(int(ts_i[0])) >= 10**15) else ts_i
                        # Curated tianqin datetime in UTC ns -> convert to Shanghai wall-clock seconds if UTC-like
                        if tcol == "datetime" and ts_arr.size > 0 and abs(int(df[tcol].to_numpy(dtype=np.int64)[0])) >= 10**15:
                            ts_arr = ts_arr + SHANGHAI_UTC_OFFSET_SEC
                        order = np.argsort(ts_arr)
                        ts_arr = ts_arr[order]
                        _, uniq_i = np.unique(ts_arr, return_index=True)
                        df_u = df.iloc[order[uniq_i]]
                        o_ts = ts_arr[uniq_i]
                        c_ts = o_ts + tf_sec
                        o = df_u["open"].to_numpy(dtype=np.float64)
                        h = df_u["high"].to_numpy(dtype=np.float64)
                        l = df_u["low"].to_numpy(dtype=np.float64)
                        c = df_u["close"].to_numpy(dtype=np.float64)
                        src_tag = f"curated:{und}"
                        break

        # Fallback: tq-pro-archive index parquet (`<=2024` or full archive)
        if o_ts is None:
            arch_dir = Path(domestic_archive) / "raw_tq" / "futures_index" / archive_symbol_dir_name(und)
            pq = arch_dir / f"{timeframe}.parquet"
            if pq.is_file():
                df = pd.read_parquet(pq, columns=["datetime", "open", "high", "low", "close"])
                dv = df["datetime"].to_numpy(dtype=np.int64)
                o_ts = (dv // 1_000_000_000 if abs(int(dv[0])) >= 10**15 else dv) + SHANGHAI_UTC_OFFSET_SEC
                c_ts = o_ts + tf_sec
                o = df["open"].to_numpy(dtype=np.float64)
                h = df["high"].to_numpy(dtype=np.float64)
                l = df["low"].to_numpy(dtype=np.float64)
                c = df["close"].to_numpy(dtype=np.float64)
                src_tag = f"archive_index:{und}"

        if o_ts is None:
            raise FileNotFoundError(f"Could not locate domestic bars for {symbol} {timeframe}")

        # Slice strictly <= target_ts and keep last lookback_bars
        keep = o_ts <= int(target_ts)
        if not bool(np.any(keep)):
            raise ValueError(f"No bars found <= {anchor_time} for {symbol} {timeframe}")
        o_ts = o_ts[keep][-lookback_bars:]
        c_ts = c_ts[keep][-lookback_bars:]
        o = o[keep][-lookback_bars:]
        h = h[keep][-lookback_bars:]
        l = l[keep][-lookback_bars:]
        c = c[keep][-lookback_bars:]

    sid = f"ANCHOR_{symbol}_{timeframe}_{_fmt_ts(int(o_ts[-1])).replace(' ', '_')}_{'L' if sgn > 0 else 'S'}"
    return _build_sample_from_causal_bars(
        sample_id=sid,
        label=f"{symbol} {timeframe} ({src_tag})",
        symbol=symbol,
        timeframe=timeframe,
        sgn=sgn,
        open_ts=o_ts,
        close_ts=c_ts,
        opens=o,
        highs=h,
        lows=l,
        closes=c,
        anchor_idx=len(o_ts) - 1,
        fms=fms,
        min_bars=200,
    )


# ---------------------------------------------------------------------------
# 5. Sample-Driven Twin Dissector (Sample FSM Card + Winning vs Losing Twins)
# ---------------------------------------------------------------------------


def _extract_twin_comparison_table(
    pool: CachedPoolView,
    fsm_masks: np.ndarray,
    twin_indices: np.ndarray,
    dists: np.ndarray,
    *,
    top_n: int = 8,
) -> dict[str, Any]:
    """Split recalled twins into Big Runners vs Instant Stops and print exact FSM differences."""
    runners = []
    stops = []
    for loc_i, abs_i in enumerate(twin_indices.tolist()):
        mval = int(fsm_masks[abs_i])
        lit_cn = decode_mask_to_cn_names(mval)
        rec = {
            "symbol": pool.symbols[int(pool.sym_idx[abs_i])],
            "contract": pool.contracts[int(pool.contract_idx[abs_i])],
            "timeframe": pool.timeframes[int(pool.tf_idx[abs_i])],
            "ts_str": _fmt_ts(int(pool.open_ts[abs_i])),
            "open_ts": int(pool.open_ts[abs_i]),
            "sgn": int(pool.sgn[abs_i]),
            "hybrid_dist": round(float(dists[loc_i]), 4),
            "mfe_48h_r": round(float(pool.mfe_48h_r[abs_i]), 2),
            "trail3p_net_2t_r": round(float(pool.trail3p_net_2t[abs_i]), 2),
            "fixed2r_net_2t_r": round(float(pool.fixed2r_net_2t[abs_i]), 2),
            "lit_fsm_cn": lit_cn,
            "fsm11_mask": mval,
        }
        if bool(pool.hit_3r_before_sl[abs_i]) and len(runners) < top_n:
            runners.append(rec)
        elif bool(pool.instant_stop[abs_i]) and len(stops) < top_n:
            stops.append(rec)
        if len(runners) >= top_n and len(stops) >= top_n:
            break
    return {"top_winning_twins": runners, "top_losing_twins": stops}


def run_sample_fsm_dissection(
    loaded: LoadedFsm11Cache,
    samples: Sequence[DissectorSampleInput],
    *,
    query_label: str,
    k_nn_dom: int = 400,
    k_nn_mt4: int = 160,
    dom_tfs: Sequence[str] | None = None,
    n_boot: int = 500,
) -> dict[str, Any]:
    """Dissect ONE or a GROUP of user samples against `<= 2024-12-31` lookalike twins via all 11 FSMs."""
    t0 = time.time()
    if not samples:
        raise ValueError("No valid samples provided for dissection.")

    fc = loaded.fast_cache
    X_seed = np.vstack([s.features_18 for s in samples]).astype(np.float64)
    Z_seed = fc.scaler.transform(X_seed)
    centroid_z = np.mean(Z_seed, axis=0)
    inv_var = 1.0 / np.maximum(fc.global_var, 0.10)

    # Sample's own FSM-11 light-up summary (exact for 1 sample; majority >=50% for multi-sample group)
    sample_masks = np.array([s.fsm11_mask for s in samples], dtype=np.uint64)
    sample_mat = unpack_bitmask_matrix(sample_masks)
    sample_lit_rates = np.mean(sample_mat, axis=0)
    rep_sample_mask = 0
    for sp in FSM11_SUBSTATE_SPECS:
        if float(sample_lit_rates[sp.bit]) >= 0.5:
            rep_sample_mask |= 1 << sp.bit

    # 1. Domestic <=2024 nearest-neighbor recall (strictly C-01 non-overlapping + valid FSM cache)
    dom = fc.dom_all15
    dom_base = dom.c01_trail3p & loaded.dom_all15_valid
    if dom_tfs:
        dom_base = dom_base & dom.tf_mask(dom_tfs)
    dom_pool_idx = np.flatnonzero(dom_base)
    dom_dists_all = _hybrid_distance_to_point(dom.z_18[dom_pool_idx], centroid_z, inv_var)
    k_d = min(int(k_nn_dom), int(dom_pool_idx.size))
    loc_d = np.argpartition(dom_dists_all, k_d - 1)[:k_d] if k_d < dom_pool_idx.size else np.arange(dom_pool_idx.size)
    loc_d = loc_d[np.argsort(dom_dists_all[loc_d])]
    dom_twins_idx = dom_pool_idx[loc_d]
    dom_twins_dists = dom_dists_all[loc_d]

    dom_dissect = dissect_pool_cohort(
        dom,
        loaded.dom_all15_mask,
        loaded.dom_all15_valid,
        dom_twins_idx,
        cohort_label=f"{query_label}::domestic_twins",
        is_mt4=False,
        dedup_waves=True,
        priority_scores=-dom_twins_dists,
        min_single_n=max(10, min(20, k_d // 20)),
        min_pair_n=max(10, min(18, k_d // 25)),
        n_boot=n_boot,
        sample_fsm_mask=rep_sample_mask,
    )
    dom_examples = _extract_twin_comparison_table(dom, loaded.dom_all15_mask, dom_twins_idx, dom_twins_dists, top_n=8)

    # 2. MT4 <=2024 nearest-neighbor recall (zero-shot cross-market check)
    mt4_dissect: dict[str, Any] = {"insufficient_data": True, "n_events": 0, "single_states": []}
    mt4_examples: dict[str, Any] = {"top_winning_twins": [], "top_losing_twins": []}
    if fc.mt4 is not None and loaded.mt4_mask is not None and loaded.mt4_valid is not None:
        mt4 = fc.mt4
        mt4_base = mt4.c01_trail3p & loaded.mt4_valid
        mt4_pool_idx = np.flatnonzero(mt4_base)
        if mt4_pool_idx.size >= 20:
            mt4_dists_all = _hybrid_distance_to_point(mt4.z_18[mt4_pool_idx], centroid_z, inv_var)
            k_m = min(int(k_nn_mt4), int(mt4_pool_idx.size))
            loc_m = np.argpartition(mt4_dists_all, k_m - 1)[:k_m] if k_m < mt4_pool_idx.size else np.arange(mt4_pool_idx.size)
            loc_m = loc_m[np.argsort(mt4_dists_all[loc_m])]
            mt4_twins_idx = mt4_pool_idx[loc_m]
            mt4_twins_dists = mt4_dists_all[loc_m]
            mt4_dissect = dissect_pool_cohort(
                mt4,
                loaded.mt4_mask,
                loaded.mt4_valid,
                mt4_twins_idx,
                cohort_label=f"{query_label}::mt4_twins",
                is_mt4=True,
                dedup_waves=True,
                priority_scores=-mt4_twins_dists,
                min_single_n=10,
                min_pair_n=10,
                n_boot=n_boot,
                sample_fsm_mask=rep_sample_mask,
            )
            mt4_examples = _extract_twin_comparison_table(mt4, loaded.mt4_mask, mt4_twins_idx, mt4_twins_dists, top_n=6)

    attach_cross_market_agreement(dom_dissect, mt4_dissect)

    # 3. Sample diagnostic card: match sample's lit states against discovered runner-lifters & mines
    lit_states_detail = []
    for sp in FSM11_SUBSTATE_SPECS:
        rate = float(sample_lit_rates[sp.bit])
        if rate > 0.0:
            lit_states_detail.append(
                {
                    "bit": sp.bit,
                    "code": sp.code,
                    "fsm_group_cn": sp.fsm_group_cn,
                    "cn_name": sp.cn_name,
                    "role_hint": sp.role_hint,
                    "sample_lit_rate": round(rate, 4),
                    "cn_desc": sp.cn_desc,
                }
            )

    return {
        "schema": "self_learner_fsm11_sample_dissection_v1",
        "mode": "sample_twin_dissection",
        "query_label": query_label,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 3),
        "zero_leakage_declaration": {
            **loaded.meta["zero_leakage_proof"],
            "outcomes_physically_stripped": True,
            "sample_truncated_causally_at_anchor": True,
            "vault_cartridge_consumption": 0,
        },
        "input_samples": [
            {
                "sample_id": s.sample_id,
                "label": s.label,
                "symbol": s.symbol,
                "timeframe": s.timeframe,
                "sgn": s.sgn,
                "fms": list(s.fms),
                "anchor_ts": s.anchor_ts,
                "anchor_ts_str": s.anchor_ts_str,
                "bars_before_anchor": s.bars_before_anchor,
                "lit_fsm_cn": decode_mask_to_cn_names(s.fsm11_mask),
            }
            for s in samples
        ],
        "sample_fsm_card": {
            "n_samples": len(samples),
            "n_lit_substates_majority": len([x for x in lit_states_detail if x["sample_lit_rate"] >= 0.5]),
            "lit_states": lit_states_detail,
        },
        "domestic_twins_dissection": dom_dissect,
        "domestic_twin_examples": dom_examples,
        "mt4_twins_dissection": mt4_dissect,
        "mt4_twin_examples": mt4_examples,
    }


def run_global_cohort_fsm_dissection(
    loaded: LoadedFsm11Cache,
    *,
    cohort: str = "swing_60_120",  # "swing_60_120" | "all15_all" | "pure_c0_swing" | "mt4_oil" | "mt4_xau"
    filter_state_code: str | None = None,
    n_boot: int = 500,
) -> dict[str, Any]:
    """Dissect a full `<= 2024-12-31` historical cohort across domestic real contracts & MT4."""
    t0 = time.time()
    fc = loaded.fast_cache
    dom = fc.dom_all15

    dom_mask = dom.c01_trail3p & loaded.dom_all15_valid
    if cohort == "swing_60_120":
        dom_mask = dom_mask & dom.tf_mask(("60m", "120m"))
    elif cohort == "pure_c0_swing":
        dom_mask = dom_mask & dom.tf_mask(("60m", "120m")) & dom.pure_c0_mask
    elif cohort == "all15_all":
        pass
    elif cohort not in ("mt4_oil", "mt4_xau"):
        raise ValueError(f"Unsupported cohort: {cohort!r}")

    if filter_state_code:
        if filter_state_code not in SUBSTATE_BY_CODE:
            raise ValueError(f"Unknown filter_state_code={filter_state_code!r}")
        fbit = SUBSTATE_BY_CODE[filter_state_code].bit
        dom_mask = dom_mask & (((loaded.dom_all15_mask >> np.uint64(fbit)) & np.uint64(1)) != 0)

    label = f"{cohort}" + (f"_where_{filter_state_code}" if filter_state_code else "")
    dom_res = dissect_pool_cohort(
        dom,
        loaded.dom_all15_mask,
        loaded.dom_all15_valid,
        np.flatnonzero(dom_mask),
        cohort_label=f"{label}::domestic",
        is_mt4=False,
        dedup_waves=True,
        min_single_n=30,
        min_pair_n=30,
        n_boot=n_boot,
    )

    mt4_res: dict[str, Any] = {"insufficient_data": True, "n_events": 0, "single_states": []}
    if fc.mt4 is not None and loaded.mt4_mask is not None and loaded.mt4_valid is not None:
        mt4 = fc.mt4
        mt4_mask = mt4.c01_trail3p & loaded.mt4_valid
        if cohort == "pure_c0_swing":
            mt4_mask = mt4_mask & mt4.pure_c0_mask
        elif cohort == "mt4_oil":
            mt4_mask = mt4_mask & mt4.sym_mask(("OILUSD",))
        elif cohort == "mt4_xau":
            mt4_mask = mt4_mask & mt4.sym_mask(("XAUUSD",))
        if filter_state_code:
            fbit = SUBSTATE_BY_CODE[filter_state_code].bit
            mt4_mask = mt4_mask & (((loaded.mt4_mask >> np.uint64(fbit)) & np.uint64(1)) != 0)

        mt4_res = dissect_pool_cohort(
            mt4,
            loaded.mt4_mask,
            loaded.mt4_valid,
            np.flatnonzero(mt4_mask),
            cohort_label=f"{label}::mt4",
            is_mt4=True,
            dedup_waves=True,
            min_single_n=20,
            min_pair_n=20,
            n_boot=n_boot,
        )

    attach_cross_market_agreement(dom_res, mt4_res)
    return {
        "schema": "self_learner_fsm11_cohort_dissection_v1",
        "mode": "global_cohort_dissection",
        "query_label": label,
        "cohort": cohort,
        "filter_state_code": filter_state_code,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 3),
        "zero_leakage_declaration": {
            **loaded.meta["zero_leakage_proof"],
            "vault_cartridge_consumption": 0,
        },
        "domestic_dissection": dom_res,
        "mt4_dissection": mt4_res,
    }


# ---------------------------------------------------------------------------
# 6. Pure-Chinese White-Box Report Renderer (100% Programmatic from JSON — Iron Rule 7)
# ---------------------------------------------------------------------------


def _render_cohort_section_md(lines: list[str], title: str, node: Mapping[str, Any], *, is_sample: bool = False) -> None:
    lines.append(f"## {title}")
    if node.get("insufficient_data"):
        lines.append(f"- 有效独立波段事件不足（去重后 `{node.get('n_events', 0)}` 笔），跳过统计拆解。")
        lines.append("")
        return

    b = node["baseline"]
    lines.append(
        f"- **基准池（去重后独立物理波段）**：`{node['n_events']}` 笔（去重前 `{node['n_before_wave_dedup']}` 笔）｜"
        f"大赢(`>=3R`) `{node['n_runners']}` 笔 (`{b['p_runner']*100:.1f}%`)｜"
        f"速死(`-1R`) `{node['n_instant_stops']}` 笔 (`{b['p_instant_stop']*100:.1f}%`)｜"
        f"宽吊灯均值 `1跳 {b['mean_1t_trail_r']:+.4f}R / 2跳 {b['mean_2t_trail_r']:+.4f}R`｜"
        f"95%缩尾2跳 `{b['winsorized_95_2t_r']:+.1f}R`｜前5%肥尾共 `{b['top5pct_fat_tail_count']}` 笔贡献 `{b['top5pct_fat_tail_sum_r']:+.1f}R`。"
    )
    lines.append("")

    # Table 1: Full 11-FSM sub-state table sorted by delta_mean_2t_trail desc
    valid_s = [r for r in node["single_states"] if r.get("valid")]
    valid_s.sort(key=lambda x: float(x["delta_mean_2t_trail"]), reverse=True)
    lines.append("### 一、十一大状态机全子态亮灭与赢亏分流表")
    hdr_sample = "样本亮灭 | " if is_sample else ""
    sep_sample = ":---: | " if is_sample else ""
    lines.append(
        f"| 所属状态机 | 子态中文短名 | {hdr_sample}命中笔数(占比) | 大赢率(亮vs灭) | 速死率(亮vs灭) | "
        f"宽吊灯2跳均值(相对差) | 2R框相对差 | 硬禁肥尾留存 | 外盘同向 | 块自举p |"
    )
    lines.append(f"| :--- | :--- | {sep_sample}:---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in valid_s:
        s_col = ("**亮** | " if r.get("sample_lit") else "灭 | ") if is_sample else ""
        mc = r.get("mt4_cross_check") or {}
        if mc.get("available"):
            m_txt = f"{'同向' if mc['same_expectancy_sign'] else '反向'}({mc['mt4_delta_mean_2t_trail']:+.3f})"
        else:
            m_txt = "—"
        p_val = min(float(r["p_boot_lift_2t"]), float(r["p_boot_hurt_2t"]))
        fa = r["fat_tail_audit"]
        lines.append(
            f"| {r['fsm_group_cn']} | {r['cn_name']} | {s_col}{r['n_on']} ({r['coverage']*100:.1f}%) | "
            f"{r['p_runner_on']*100:.1f}% vs {r['p_runner_off']*100:.1f}% | "
            f"{r['p_stop_on']*100:.1f}% vs {r['p_stop_off']*100:.1f}% | "
            f"`{r['mean_2t_trail_on']:+.3f}R` (`{r['delta_mean_2t_trail']:+.3f}R`) | "
            f"`{r['delta_mean_2t_fixed']:+.3f}R` | {fa['veto_0x_fat_tail_retention']*100:.1f}% | {m_txt} | {p_val:.3f} |"
        )
    lines.append("")

    # Table 2: Top Runner-Lifting 2-FSM Combos
    lines.append("### 二、显著抬高大赢率与净期望的双状态机组合")
    pairs_lift = node.get("top_runner_lifting_pairs") or []
    if not pairs_lift:
        lines.append("- 本切片下未发现显著优于基准与双亲单态的双状态机增厚组合。")
    else:
        lines.append(
            f"| 状态机组合 | {hdr_sample}命中笔数 | 大赢率(亮vs灭) | 速死率(亮vs灭) | 宽吊灯1跳/2跳均值 | 相对最优单亲增量 | 显著性p |"
        )
        lines.append(f"| :--- | {sep_sample}:---: | :---: | :---: | :---: | :---: | :---: |")
        for r in pairs_lift[:8]:
            s_col = ("**亮** | " if r.get("sample_lit") else "灭 | ") if is_sample else ""
            lines.append(
                f"| {r['cn_pair']} | {s_col}{r['n_on']} ({r['coverage']*100:.1f}%) | "
                f"{r['p_runner_on']*100:.1f}% vs {r['p_runner_off']*100:.1f}% (`{r['delta_runner_rate']*100:+.1f}%`) | "
                f"{r['p_stop_on']*100:.1f}% vs {r['p_stop_off']*100:.1f}% | "
                f"`{r['mean_1t_trail_on']:+.3f}` / `{r['mean_2t_trail_on']:+.3f}R` | "
                f"`{r['synergy_over_best_parent_2t']:+.3f}R` | {r['p_boot_lift_2t']:.3f} |"
            )
    lines.append("")

    # Table 3: Safe Mine-Clearing Singles & Combos (只砍止损不杀肥尾)
    lines.append("### 三、只砍止损不杀前 5% 肥尾的排雷候选（硬禁肥尾留存 >= 92% 或半仓软降权 >= 95%）")
    mines = list(node.get("safe_mine_clearing_singles") or [])[:5] + list(node.get("safe_mine_clearing_pairs") or [])[:6]
    if not mines:
        lines.append("- 本切片下未发现既砍止损又能保住前 5% 肥尾的安全排雷状态/组合（符合 `KF-11/KF-26` 防误杀红线）。")
    else:
        lines.append(
            f"| 排雷状态/组合 | 建议级别 | {hdr_sample}命中笔数 | 命中区2跳均值 | 速死率(亮vs灭) | "
            f"硬禁净R变 / 缩尾变 | 硬禁肥尾留存 | 半仓净R变 / 肥尾留存 | 砍雷效率比 |"
        )
        lines.append(f"| :--- | :---: | {sep_sample}:---: | :---: | :---: | :---: | :---: | :---: | :---: |")
        for r in mines:
            nm = r.get("cn_pair") or r.get("cn_name")
            lv = "硬禁可选(0x)" if r["mine_safety_class"] == "SAFE_MINE_CLEAR_0X" else "仅软降权(0.5x)"
            s_col = ("**亮** | " if r.get("sample_lit") else "灭 | ") if is_sample else ""
            fa = r["fat_tail_audit"]
            lines.append(
                f"| {nm} | {lv} | {s_col}{r['n_on']} ({r['coverage']*100:.1f}%) | `{r['mean_2t_trail_on']:+.3f}R` | "
                f"{r['p_stop_on']*100:.1f}% vs {r['p_stop_off']*100:.1f}% | "
                f"`{fa['veto_0x_delta_net_2t_r']:+.1f}R` / `{fa['veto_0x_delta_winz95_2t_r']:+.1f}R` | "
                f"{fa['veto_0x_fat_tail_retention']*100:.1f}% | "
                f"`{fa['soft_0p5x_delta_net_2t_r']:+.1f}R` / {fa['soft_0p5x_fat_tail_retention']*100:.1f}% | "
                f"{fa['mine_efficiency_ratio']:.2f}x |"
            )
    lines.append("")

    # Table 4: Fat-Tail Killer Traps
    traps = node.get("fat_tail_killer_traps") or []
    if traps:
        lines.append("### 四、肥尾杀手陷阱警示（严禁硬拦）")
        for r in traps[:5]:
            nm = r.get("cn_pair") or r.get("cn_name")
            fa = r["fat_tail_audit"]
            lines.append(
                f"- **{nm}**：速死率虽偏高（{r['p_stop_on']*100:.1f}% vs {r['p_stop_off']*100:.1f}%），"
                f"但硬禁将误杀 `{fa['top5pct_hit_count']}` 笔前 5% 大肥尾（共 `{fa['top5pct_hit_r']:+.1f}R`，"
                f"肥尾留存仅 `{fa['veto_0x_fat_tail_retention']*100:.1f}%`，总净 R 变化 `{fa['veto_0x_delta_net_2t_r']:+.1f}R`）。"
            )
        lines.append("")


def render_fsm_dissection_report_md(res: Mapping[str, Any]) -> str:
    """Render full pure-Chinese report programmatically from dissection JSON."""
    lines: list[str] = []
    zld = res["zero_leakage_declaration"]
    is_sample = res["mode"] == "sample_twin_dissection"

    title = (
        f"# 状态机赢亏拆解报告（样本孪生对质）：{res['query_label']}"
        if is_sample
        else f"# 状态机赢亏拆解报告（全库历史切片）：{res['query_label']}"
    )
    lines.append(title)
    lines.append("")
    lines.append(
        f"> **生成时间**：`{res['generated_at']}`｜**耗时**：`{res['elapsed_seconds']}s`｜"
        f"**历史截断**：`<= {zld.get('history_end_date', '2024-12-31')}`｜**闭卷弹匣消耗**：`0`"
    )
    lines.append("")

    if is_sample:
        lines.append("## 样本实时十一大状态机亮灯诊断卡（严格因果截断至锚点棒）")
        for s in res["input_samples"]:
            dir_cn = "做多" if int(s["sgn"]) > 0 else "做空"
            lit_str = "、".join(s["lit_fsm_cn"]) if s["lit_fsm_cn"] else "无状态机亮灯"
            lines.append(
                f"- **样本 `{s['sample_id']}`**：{s['symbol']} {s['timeframe']} {dir_cn}｜锚点 `{s['anchor_ts_str']}`｜"
                f"均线尺标 `{s['fms']}`｜前置 K 线 `{s['bars_before_anchor']}` 根"
            )
            lines.append(f"  - **当下亮灯子态（{len(s['lit_fsm_cn'])} 项）**：{lit_str}")
        lines.append("")

        _render_cohort_section_md(lines, "国内十五标准品种相似孪生拆解（2016–2024 真实主力合约）", res["domestic_twins_dissection"], is_sample=True)

        # Side-by-side Winning vs Losing Twins
        ex = res["domestic_twin_examples"]
        lines.append("## 同邻域历史孪生逐笔对质：大赢家 vs 速死单")
        lines.append("### Top-8 相似大赢孪生（先触 +3R）")
        lines.append("| 品种/合约 | 周期 | 时间 | 方向 | 距离 | 最大有利 | 宽吊灯2跳 | 亮灯状态机子态 |")
        lines.append("| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- |")
        for tw in ex.get("top_winning_twins", []):
            lines.append(
                f"| `{tw['contract']}` | {tw['timeframe']} | `{tw['ts_str']}` | {'多' if tw['sgn']>0 else '空'} | "
                f"{tw['hybrid_dist']:.3f} | `{tw['mfe_48h_r']:+.2f}R` | `{tw['trail3p_net_2t_r']:+.2f}R` | "
                f"{'、'.join(tw['lit_fsm_cn'][:8])} |"
            )
        lines.append("")
        lines.append("### Top-8 相似速死孪生（直接打 -1R 止损）")
        lines.append("| 品种/合约 | 周期 | 时间 | 方向 | 距离 | 最大有利 | 宽吊灯2跳 | 亮灯状态机子态 |")
        lines.append("| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- |")
        for tw in ex.get("top_losing_twins", []):
            lines.append(
                f"| `{tw['contract']}` | {tw['timeframe']} | `{tw['ts_str']}` | {'多' if tw['sgn']>0 else '空'} | "
                f"{tw['hybrid_dist']:.3f} | `{tw['mfe_48h_r']:+.2f}R` | `{tw['trail3p_net_2t_r']:+.2f}R` | "
                f"{'、'.join(tw['lit_fsm_cn'][:8])} |"
            )
        lines.append("")

        _render_cohort_section_md(lines, "外盘金油零样本跨市场孪生对照（2021–2024）", res["mt4_twins_dissection"], is_sample=True)
    else:
        _render_cohort_section_md(lines, "国内十五标准品种历史拆解（2016–2024 真实主力合约）", res["domestic_dissection"], is_sample=False)
        _render_cohort_section_md(lines, "外盘金油跨市场拆解（2021–2024）", res["mt4_dissection"], is_sample=False)

    lines.append("## 防窥探与弹匣声明")
    lines.append(
        f"- 历史评价严格锁死 `<= 2024-12-31`（国内最大收盘时间戳 `{zld.get('max_domestic_close_ts')}` < `1735689600`；"
        f"外盘最大收盘时间戳 `{zld.get('max_mt4_close_ts')}` < `1735689600`）；样本外弹匣消耗 = `0`。"
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 7. CLI Entrypoint (`build-cache` / `dissect-cohort` / `dissect-sample`)
# ---------------------------------------------------------------------------


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="11-Canonical-FSM Runner-vs-Stop Dissector (<= 2024-12-31, 0 vault consumption)")
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("build-cache", help="One-time build of read-only <=2024 11-FSM companion bitmask cache")
    pb.add_argument("--fast-cache", type=str, default=str(DEFAULT_FAST_CACHE_NPZ))
    pb.add_argument("--domestic-archive", type=str, default="market-data/tq-pro-archive")
    pb.add_argument("--mt4-sqlite", type=str, default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    pb.add_argument("--out-npz", type=str, default=str(DEFAULT_FSM11_CACHE_NPZ))
    pb.add_argument("--include-short-5m10m", action="store_true")
    pb.add_argument("--max-workers", type=int, default=3)

    pc = sub.add_parser("dissect-cohort", help="Dissect a <=2024 historical cohort via all 11 Canonical FSMs")
    pc.add_argument("--fast-cache", type=str, default=str(DEFAULT_FAST_CACHE_NPZ))
    pc.add_argument("--fsm11-cache", type=str, default=str(DEFAULT_FSM11_CACHE_NPZ))
    pc.add_argument(
        "--cohort",
        type=str,
        default="swing_60_120",
        choices=("swing_60_120", "all15_all", "pure_c0_swing", "mt4_oil", "mt4_xau"),
    )
    pc.add_argument("--filter-state", type=str, default=None, help="Optional FSM sub-state code to condition on (e.g. F09_BOX_BREAKOUT)")
    pc.add_argument("--n-boot", type=int, default=500)
    pc.add_argument("--out-dir", type=str, default="runs/v60_phase3_sample_atlas/fsm_dissections")

    ps = sub.add_parser("dissect-sample", help="Dissect user-fed sample(s) (triage ID/family or ad-hoc symbol/tf/time/dir)")
    ps.add_argument("--fast-cache", type=str, default=str(DEFAULT_FAST_CACHE_NPZ))
    ps.add_argument("--fsm11-cache", type=str, default=str(DEFAULT_FSM11_CACHE_NPZ))
    ps.add_argument("--triage-pool", type=str, default="quant_lib/diagnostics/triage_samples_pool.json")
    ps.add_argument("--triage-ids", type=str, default=None, help="Comma-separated TRG-* IDs")
    ps.add_argument("--triage-family", type=str, default=None, help="Comma-separated family names")
    ps.add_argument("--bars-json", type=str, default=None, help="Direct OHLC bars JSON file (e.g. triage_bars/TRG-*.json)")
    ps.add_argument("--anchor-idx", type=int, default=None, help="Optional bar index override for --bars-json")
    ps.add_argument("--symbol", type=str, default=None, help="Ad-hoc anchor symbol (e.g. SHFE.ni, DCE.p2505, XAUUSD)")
    ps.add_argument("--tf", type=str, default=None, help="Ad-hoc anchor timeframe (e.g. 60m, 120m, 30m)")
    ps.add_argument("--time", type=str, default=None, help="Ad-hoc anchor timestamp ('YYYY-MM-DD HH:MM' or epoch)")
    ps.add_argument("--direction", type=str, default=None, help="long/short")
    ps.add_argument("--market", type=str, default="auto", choices=("auto", "domestic", "mt4"))
    ps.add_argument("--dom-tfs", type=str, default=None, help="Optional domestic twin TF filter (e.g. 60m,120m)")
    ps.add_argument("--k-nn-dom", type=int, default=400)
    ps.add_argument("--k-nn-mt4", type=int, default=160)
    ps.add_argument("--n-boot", type=int, default=500)
    ps.add_argument("--label", type=str, default=None)
    ps.add_argument("--out-dir", type=str, default="runs/v60_phase3_sample_atlas/fsm_dissections")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    if args.cmd == "build-cache":
        build_pre2025_fsm11_cache(
            fast_cache_npz=args.fast_cache,
            domestic_archive=args.domestic_archive,
            mt4_sqlite=args.mt4_sqlite,
            out_npz_path=args.out_npz,
            include_short_5m10m=bool(args.include_short_5m10m),
            max_workers=int(args.max_workers),
        )
        return 0

    loaded = load_fsm11_dissector_cache(fast_cache_npz=args.fast_cache, fsm11_cache_npz=args.fsm11_cache)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.cmd == "dissect-cohort":
        res = run_global_cohort_fsm_dissection(
            loaded,
            cohort=args.cohort,
            filter_state_code=args.filter_state,
            n_boot=int(args.n_boot),
        )
        slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", res["query_label"])
    else:
        samples: list[DissectorSampleInput] = []
        if args.triage_ids or args.triage_family:
            ids = [x.strip() for x in args.triage_ids.split(",")] if args.triage_ids else None
            fams = [x.strip() for x in args.triage_family.split(",")] if args.triage_family else None
            loaded_s, skipped = load_triage_samples_for_dissector(
                args.triage_pool, families=fams, sample_ids=ids
            )
            samples.extend(loaded_s)
            if skipped:
                print(f"[dissect-sample] skipped {len(skipped)} triage items: {skipped[:5]}", flush=True)
        if args.bars_json:
            bj_doc = _strip_triage_outcomes(json.loads(Path(args.bars_json).read_text(encoding="utf-8")))
            bars = bj_doc.get("bars") or []
            if not bars:
                raise SystemExit(f"ERROR: empty bars in {args.bars_json}")
            use_dir = args.direction or bj_doc.get("direction")
            sgn_b = _parse_direction(use_dir)
            if sgn_b is None:
                raise SystemExit("ERROR: --direction required for --bars-json")
            e_idx = args.anchor_idx if args.anchor_idx is not None else bj_doc.get("window_end_idx", len(bars) - 1)
            e_idx = min(max(0, int(e_idx)), len(bars) - 1)
            cb = bars[: e_idx + 1]
            ots = np.array([int(b["time"]) for b in cb], dtype=np.int64)
            diffs = np.diff(ots)
            pdiffs = diffs[diffs > 0]
            step = int(np.median(pdiffs)) if pdiffs.size > 0 else 60
            samples.append(
                _build_sample_from_causal_bars(
                    sample_id=Path(args.bars_json).stem,
                    label=str(bj_doc.get("family") or Path(args.bars_json).stem),
                    symbol=str(args.symbol or bj_doc.get("symbol") or "UNKNOWN"),
                    timeframe=str(args.tf or bj_doc.get("timeframe") or "60m"),
                    sgn=sgn_b,
                    open_ts=ots,
                    close_ts=ots + step,
                    opens=np.array([float(b["open"]) for b in cb], dtype=np.float64),
                    highs=np.array([float(b["high"]) for b in cb], dtype=np.float64),
                    lows=np.array([float(b["low"]) for b in cb], dtype=np.float64),
                    closes=np.array([float(b["close"]) for b in cb], dtype=np.float64),
                    anchor_idx=len(cb) - 1,
                )
            )
        elif args.symbol and args.tf and args.time and args.direction:
            samples.append(
                load_adhoc_market_anchor_sample(
                    symbol=args.symbol,
                    timeframe=args.tf,
                    anchor_time=args.time,
                    direction=args.direction,
                    market=args.market,
                )
            )
        if not samples:
            raise SystemExit("ERROR: Provide either --triage-ids/--triage-family OR --symbol/--tf/--time/--direction.")
        q_label = args.label or (samples[0].sample_id if len(samples) == 1 else f"group_{samples[0].label}_{len(samples)}")
        dom_tfs = tuple(x.strip() for x in args.dom_tfs.split(",") if x.strip()) if args.dom_tfs else None
        res = run_sample_fsm_dissection(
            loaded,
            samples,
            query_label=q_label,
            k_nn_dom=int(args.k_nn_dom),
            k_nn_mt4=int(args.k_nn_mt4),
            dom_tfs=dom_tfs,
            n_boot=int(args.n_boot),
        )
        slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", q_label)

    j_path = out_dir / f"{slug}_fsm_dissection.json"
    m_path = out_dir / f"{slug}_fsm_dissection_report.md"
    j_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    m_path.write_text(render_fsm_dissection_report_md(res), encoding="utf-8")
    print(f"[dissector DONE] elapsed={res['elapsed_seconds']}s\n  json={j_path}\n  md={m_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
