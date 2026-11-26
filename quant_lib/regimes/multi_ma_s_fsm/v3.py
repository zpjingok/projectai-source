"""Soft-Defect Full-Stack Multi-MA S-Curve FSM (`v3`, D-59 / D-75 / D-77 / D-78).

Why `v3` wraps frozen `v2` cleanly:
  Auditing 32 ZPJ favorite S-curve benchmarks, 11 real-market hard negatives, and full
  `Design_2025_2026` (`N=6,337`, independently re-verified) showed that "every condition
  fitting together just right" corresponds to TWO structural axes at `v2 MS3 W1`:
    1. Low local structural defect count (`0` or `1` across 9 orthogonal flaws `D1..D9`),
       avoiding brittle 1D hard walls (`M4`, `gap_ms>=1.20`) that mis-killed 5~6 favorites.
    2. Full 8-MA stack resonance (`MA5, 10, 20, 35, 50, 60, 120, 168`: `>= 7/8` aligned).
  `v2.py` stays frozen untouched; `v3.py` overlays causal feature arrays, `defect_mask` (`D1..D9`),
  `tier` (`T1_CORE / T2_GOOD / T3_WATCH / T4_REJECT`), and pre-launch volatility compression
  `charge_tag` (`atr_comp_pre < 0.85`) strictly on `v2 MS3 W1` bars.

Exact Mathematical Formulation (pure continuous OHLC, zero PnL/exit, zero calendar/time):
  Base events: `(st_v2 == STATE_MS3_S_TURN_CONFIRM) & (w_v2 == 1)` for triad `(pf, pm, ps)`
  and outer carrier `po` (`50` for `5_10_20`, `60` for `10_20_35`, `120` for `20_35_60`).
  On each event bar `j`, let `imax, t0` come causally from `single_ma_s_fsm.v1(pf)[side]`
  (fallback `imax = max(5, j - pf)`, `t0 = max(1, imax - pf)`), `a = max(atr[j], 1e-9)`:
    - Slopes: `ut_x = side * v_tilde_x[j]` (`f, m, s, o`),
      `r_x = side * (ma_rel_x[j] - ma_rel_x[j-5]) / (5 * a)`, `rs_rm = rs / rm`,
      `uf_um = ut_f / ut_m`, `uo_um = ut_o / ut_m`.
    - Gaps & shifts: `g_fm = side * (mf[j] - mm[j]) / a`, `g_ms = side * (mm[j] - ms[j]) / a`,
      `dut_s = ut_s - side * ks.v_tilde[imax]`, `t23_p = (j - imax) / pf`.
    - Pullback fast counter-line & close integrity:
      `n_opp_ln = sum(opp_line_f[imax : j+1])`, `min_ut_f = min(side * kf.v_tilde[imax : j+1])`,
      `min_c_vs_mm = min(side * (c_rel[imax+1 : j] - mm_rel[imax+1 : j]) / a)` (if `j > imax+1` else `0.5`).
    - Full 8-MA alignment & big-MA wall:
      `n_ma_pos = count(p in (5,10,20,35,50,60,120,168): side * v_tilde_p[j] > 0.05)`,
      `wall_ahead = any(p in (60,120,168): side * v_tilde_p[j] < -0.10 and -0.2 <= side*(ma_p[j]-c[j])/a <= 3.0)`.
    - Pre-launch buildup `[-80..t0]`:
      `atr_comp_pre = mean(atr[max(20, t0-15):t0+1]) / max(mean(atr[max(20, t0-80):max(21, t0-15)]), 1e-9)`,
      `er_pre80 = |c[t0] - c[p0]| / max(max(h[p0:t0+1]) - min(l[p0:t0+1]), 1e-9)`.
  9 Structural Defects (`D1..D9`, centralized in `V3_RULES`):
    - D1 `ut_s < -0.10`, D2 `ut_m < 0.65 or >= 2.00`, D3 `uf_um >= 1.00`,
    - D4 `min_ut_f < -0.70 or (n_opp_ln >= 3 and dut_s < 0)`, D5 `t23_p > 1.50`,
    - D6 `ut_o >= 0.15 and uo_um >= 0.85`, D7 `g_fm < 0.50 and g_ms >= 1.20 and rs_rm < 0.50`,
    - D8 `wall_ahead`, D9 `min_c_vs_mm < -0.60`.
  Tiers (`1=T1_CORE` if `n_def==0 & n_ma_pos>=7`; `2=T2_GOOD` if `n_def==1 & n_ma_pos>=7`;
         `3=T3_WATCH` if `n_def<=1 & n_ma_pos<=6`; `4=T4_REJECT` if `n_def>=2`).

Plain-Chinese meaning:
  - 在看什么：在 `v2` 一波 COUPLED 拐头之上，检查全 8 根均线是否顺向共振（`7~8/8`），同时用 9 项可叠加的小缺陷计数容忍 0~1 处微瑕、踢掉多重硬伤或外围大线分叉的“看似标准实则逆大势/顶墙/拆线”假信号，并用启动前缩波标出“走不动蓄力后起爆”。
  - 什么时候会判错：未触发 `v2 MS3 W1`（如单线 `S` 没到 `S4`）的遗漏例不在本层召回；少数无缺陷但紧接大跳空或横盘震荡洗盘的样本仍会先受 MAE 波动影响。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period
from quant_lib.regimes.ma_primitives.line import scan_ma_line
from quant_lib.regimes.multi_ma_s_fsm.v1 import (
    CARRIER_NAMES,
    DEFAULT_TRIADS,
    SLOW_ALIGNED,
    SLOW_COUNTER,
    SLOW_NAMES,
    SLOW_NEUTRAL,
    STATE_CODE_TO_NAME,
    STATE_MS3_S_TURN_CONFIRM,
    SUBTYPE_NAMES,
    _resolve_triad,
)
from quant_lib.regimes.multi_ma_s_fsm.v2 import (
    precompute_multi_s_v2_context,
    scan_multi_ma_s_v2_for_side,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm

VERSION = "3.0.0-soft-defect-fullstack"

V3_RULES: Dict[str, Any] = {
    "d1_ut_s_min": -0.10,
    "d2_ut_m_lo": 0.65,
    "d2_ut_m_hi": 2.00,
    "d3_uf_um_max": 1.00,
    "d4_min_ut_f": -0.70,
    "d4_opp_line_n": 3,
    "d5_t23_p_max": 1.50,
    "d6_ut_o_min": 0.15,
    "d6_uo_um_max": 0.85,
    "d7_g_fm_max": 0.50,
    "d7_g_ms_min": 1.20,
    "d7_rs_rm_max": 0.50,
    "d8_wall_lo_atr": -0.20,
    "d8_wall_hi_atr": 3.00,
    "d8_wall_ut_max": -0.10,
    "d8_wall_periods": (60, 120, 168),
    "d9_min_c_vs_mm_min": -0.60,
    "stack_periods": (5, 10, 20, 35, 50, 60, 120, 168),
    "stack_ut_min": 0.05,
    "core_ma_pos_min": 7,
    "atr_comp_max": 0.85,
}

DEFECT_NAMES: Tuple[str, ...] = (
    "D1_slow_opp",
    "D2_mid_angle",
    "D3_trig_overspeed",
    "D4_counter_line_pb",
    "D5_pb_toolong",
    "D6_outer_stale",
    "D7_scissor_split",
    "D8_big_wall",
    "D9_pierced_mid",
)

DEFECT_CN_NAMES: Dict[str, str] = {
    "D1_slow_opp": "慢线逆压",
    "D2_mid_angle": "中线过平或过热",
    "D3_trig_overspeed": "触发棒超速",
    "D4_counter_line_pb": "回调反向急直线",
    "D5_pb_toolong": "回调超时",
    "D6_outer_stale": "外围顺向走老",
    "D7_scissor_split": "深贴剪刀劈叉",
    "D8_big_wall": "大均线反压墙",
    "D9_pierced_mid": "回调深破中线",
}

TIER_T0_NONE = 0
TIER_T1_CORE = 1
TIER_T2_GOOD = 2
TIER_T3_WATCH = 3
TIER_T4_REJECT = 4

TIER_NAMES: Dict[int, str] = {
    TIER_T0_NONE: "T0_NONE",
    TIER_T1_CORE: "T1_CORE",
    TIER_T2_GOOD: "T2_GOOD",
    TIER_T3_WATCH: "T3_WATCH",
    TIER_T4_REJECT: "T4_REJECT",
}

TIER_CN_NAMES: Dict[int, str] = {
    TIER_T0_NONE: "非W1信号",
    TIER_T1_CORE: "核心零瑕共振",
    TIER_T2_GOOD: "优良单瑕共振",
    TIER_T3_WATCH: "外围未顺观察",
    TIER_T4_REJECT: "多重瑕疵拒绝",
}

_OUTER_BY_TRIAD: Dict[Tuple[int, int, int], int] = {
    (5, 10, 20): 50,
    (10, 20, 35): 60,
    (20, 35, 60): 120,
}


def _resolve_outer_period(f: int, m: int, s_p: int) -> int:
    if (f, m, s_p) in _OUTER_BY_TRIAD:
        return _OUTER_BY_TRIAD[(f, m, s_p)]
    if s_p >= 60:
        return 120
    if s_p >= 35:
        return 60
    return 50


def decode_defect_mask(mask: int) -> List[str]:
    """Decode bitmask `D1..D9` into ordered defect identifier strings."""
    if mask <= 0:
        return []
    return [name for bit, name in enumerate(DEFECT_NAMES) if (int(mask) & (1 << bit)) != 0]


def precompute_multi_s_v3_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    periods: Sequence[int] = (3, 5, 10, 20, 35, 50, 60, 120, 168),
) -> Dict[str, Any]:
    """Build causal context ensuring full 8-MA stack `(5..168)` plus v2/v3 caches."""
    needed = tuple(sorted(set(int(p) for p in periods) | set(V3_RULES["stack_periods"]) | {3}))
    ctx = precompute_multi_s_v2_context(opens, highs, lows, closes, periods=needed)
    ctx.setdefault("multi_s_v3_fsm_cache", {})
    ctx["multi_s_v3_fsm_version"] = VERSION
    return ctx


def scan_multi_ma_s_v3_for_side(
    ctx: Dict[str, Any],
    side: int,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, np.ndarray]:
    """Scan `v3` soft-defect + full-stack overlay on top of frozen `v2` per-side output."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    f, m, s_p = _resolve_triad(triad)
    po = _resolve_outer_period(f, m, s_p)

    cache: Dict[Tuple[Tuple[int, int, int], int], Dict[str, np.ndarray]] = ctx.setdefault(
        "multi_s_v3_fsm_cache", {}
    )
    ck = ((f, m, s_p), int(side))
    cached = cache.get(ck)
    if cached is not None:
        return cached

    v2_base = scan_multi_ma_s_v2_for_side(ctx, int(side), triad=(f, m, s_p))
    out: Dict[str, np.ndarray] = dict(v2_base)

    n = int(ctx["n"])
    defect_mask = np.full(n, -1, dtype=np.int16)
    n_defects = np.full(n, -1, dtype=np.int8)
    n_ma_pos = np.full(n, -1, dtype=np.int8)
    wall_ahead = np.full(n, -1, dtype=np.int8)
    atr_comp_pre = np.full(n, np.nan, dtype=np.float64)
    er_pre80 = np.full(n, np.nan, dtype=np.float64)
    min_c_vs_mm = np.full(n, np.nan, dtype=np.float64)
    tier = np.zeros(n, dtype=np.int8)
    charge_tag = np.full(n, -1, dtype=np.int8)

    event_idxs = np.where(
        (v2_base["state"] == STATE_MS3_S_TURN_CONFIRM) & (v2_base["coupled_wave_num"] == 1)
    )[0]

    if len(event_idxs) > 0:
        stack_ps: Tuple[int, ...] = V3_RULES["stack_periods"]
        wall_ps: Tuple[int, ...] = V3_RULES["d8_wall_periods"]
        for p in set(stack_ps) | {f, m, s_p, po}:
            ensure_period(ctx, p)

        h_rel: np.ndarray = ctx["h_rel"]
        l_rel: np.ndarray = ctx["l_rel"]
        c_rel: np.ndarray = ctx["c_rel"]
        atr: np.ndarray = ctx["atr"]

        kf = ensure_period(ctx, f)
        km = ensure_period(ctx, m)
        ks = ensure_period(ctx, s_p)
        ko = ensure_period(ctx, po)

        sf = scan_single_ma_s_fsm(ctx, f)[int(side)]
        sf_imax = sf["imax_idx"]
        sf_t0 = sf["t0_idx"]
        lnf = scan_ma_line(ctx, f)
        opp_ln = lnf["line_dn"] if int(side) == 1 else lnf["line_up"]

        sgn = float(side)
        kf_vt = kf["v_tilde"]
        kf_ma = kf["ma_rel"]
        km_vt = km["v_tilde"]
        km_ma = km["ma_rel"]
        ks_vt = ks["v_tilde"]
        ks_ma = ks["ma_rel"]
        ko_vt = ko["v_tilde"]

        stack_vts = [ensure_period(ctx, p)["v_tilde"] for p in stack_ps]
        wall_pairs = [(ensure_period(ctx, mp)["ma_rel"], ensure_period(ctx, mp)["v_tilde"]) for mp in wall_ps]

        d1_min = float(V3_RULES["d1_ut_s_min"])
        d2_lo = float(V3_RULES["d2_ut_m_lo"])
        d2_hi = float(V3_RULES["d2_ut_m_hi"])
        d3_max = float(V3_RULES["d3_uf_um_max"])
        d4_min_uf = float(V3_RULES["d4_min_ut_f"])
        d4_ln_n = int(V3_RULES["d4_opp_line_n"])
        d5_t23 = float(V3_RULES["d5_t23_p_max"])
        d6_uo_min = float(V3_RULES["d6_ut_o_min"])
        d6_ratio = float(V3_RULES["d6_uo_um_max"])
        d7_gfm = float(V3_RULES["d7_g_fm_max"])
        d7_gms = float(V3_RULES["d7_g_ms_min"])
        d7_rsrm = float(V3_RULES["d7_rs_rm_max"])
        d8_lo = float(V3_RULES["d8_wall_lo_atr"])
        d8_hi = float(V3_RULES["d8_wall_hi_atr"])
        d8_ut = float(V3_RULES["d8_wall_ut_max"])
        d9_min_c = float(V3_RULES["d9_min_c_vs_mm_min"])
        st_ut_min = float(V3_RULES["stack_ut_min"])
        core_min = int(V3_RULES["core_ma_pos_min"])
        comp_max = float(V3_RULES["atr_comp_max"])

        for j_raw in event_idxs:
            j = int(j_raw)
            a = max(float(atr[j]), 1e-9)

            imax = int(sf_imax[j])
            if imax < 0 or imax >= j:
                imax = max(5, j - f)
            t0 = int(sf_t0[j])
            if t0 < 0 or t0 >= imax:
                t0 = max(1, imax - f)

            ut_f = float(sgn * kf_vt[j])
            ut_m = float(sgn * km_vt[j])
            ut_s = float(sgn * ks_vt[j])
            ut_o = float(sgn * ko_vt[j]) if np.isfinite(ko_vt[j]) else np.nan

            j5 = max(0, j - 5)
            rm = float(sgn * (km_ma[j] - km_ma[j5]) / (5.0 * a)) if np.isfinite(km_ma[j5]) else 0.0
            rs = float(sgn * (ks_ma[j] - ks_ma[j5]) / (5.0 * a)) if np.isfinite(ks_ma[j5]) else 0.0
            rs_rm = rs / rm if abs(rm) > 1e-6 else 0.0
            uf_um = ut_f / ut_m if abs(ut_m) > 1e-6 else 0.0
            uo_um = ut_o / ut_m if (np.isfinite(ut_o) and abs(ut_m) > 1e-6) else 0.0

            g_fm = float(sgn * (kf_ma[j] - km_ma[j]) / a)
            g_ms = float(sgn * (km_ma[j] - ks_ma[j]) / a)
            dut_s = ut_s - float(sgn * ks_vt[imax])
            t23_p = (j - imax) / float(f)

            n_opp_ln = int(np.sum(opp_ln[imax : j + 1]))
            min_ut_f = float(np.min(sgn * kf_vt[imax : j + 1]))

            if j > imax + 1:
                min_c_mm = float(np.min(sgn * (c_rel[imax + 1 : j] - km_ma[imax + 1 : j]) / a))
            else:
                min_c_mm = 0.5

            ma_pos_cnt = 0
            for vt in stack_vts:
                v = float(vt[j])
                if np.isfinite(v) and (sgn * v) > st_ut_min:
                    ma_pos_cnt += 1

            has_wall = False
            cj = float(c_rel[j])
            for m_arr, v_arr in wall_pairs:
                mv = float(m_arr[j])
                vv = float(v_arr[j])
                if np.isfinite(mv) and np.isfinite(vv):
                    ahead = sgn * (mv - cj) / a
                    if d8_lo <= ahead <= d8_hi and (sgn * vv) < d8_ut:
                        has_wall = True
                        break

            p0_pre = max(0, t0 - 80)
            hi_pre = float(np.max(h_rel[p0_pre : t0 + 1]))
            lo_pre = float(np.min(l_rel[p0_pre : t0 + 1]))
            er80_val = abs(float(c_rel[t0] - c_rel[p0_pre])) / max(hi_pre - lo_pre, 1e-9)

            e_lo, e_hi = max(20, t0 - 80), max(21, t0 - 15)
            l_lo, l_hi = max(20, t0 - 15), t0 + 1
            if e_hi > e_lo and l_hi > l_lo:
                atr_early = float(np.mean(atr[e_lo:e_hi]))
                atr_late = float(np.mean(atr[l_lo:l_hi]))
                comp_val = atr_late / max(atr_early, 1e-9)
            else:
                comp_val = np.nan

            mask = 0
            if ut_s < d1_min:
                mask |= 1 << 0
            if ut_m < d2_lo or ut_m >= d2_hi:
                mask |= 1 << 1
            if uf_um >= d3_max:
                mask |= 1 << 2
            if min_ut_f < d4_min_uf or (n_opp_ln >= d4_ln_n and dut_s < 0.0):
                mask |= 1 << 3
            if t23_p > d5_t23:
                mask |= 1 << 4
            if np.isfinite(ut_o) and ut_o >= d6_uo_min and uo_um >= d6_ratio:
                mask |= 1 << 5
            if g_fm < d7_gfm and g_ms >= d7_gms and rs_rm < d7_rsrm:
                mask |= 1 << 6
            if has_wall:
                mask |= 1 << 7
            if min_c_mm < d9_min_c:
                mask |= 1 << 8

            nd = int(mask.bit_count())
            if nd >= 2:
                t_val = TIER_T4_REJECT
            elif ma_pos_cnt < core_min:
                t_val = TIER_T3_WATCH
            elif nd == 0:
                t_val = TIER_T1_CORE
            else:
                t_val = TIER_T2_GOOD

            defect_mask[j] = mask
            n_defects[j] = nd
            n_ma_pos[j] = ma_pos_cnt
            wall_ahead[j] = 1 if has_wall else 0
            atr_comp_pre[j] = comp_val
            er_pre80[j] = er80_val
            min_c_vs_mm[j] = min_c_mm
            tier[j] = t_val
            charge_tag[j] = 1 if (np.isfinite(comp_val) and comp_val < comp_max) else 0

    out["defect_mask"] = defect_mask
    out["n_defects"] = n_defects
    out["n_ma_pos"] = n_ma_pos
    out["wall_ahead"] = wall_ahead
    out["atr_comp_pre"] = atr_comp_pre
    out["er_pre80"] = er_pre80
    out["min_c_vs_mm"] = min_c_vs_mm
    out["tier"] = tier
    out["charge_tag"] = charge_tag

    cache[ck] = out
    return out


def scan_multi_ma_s_v3_fsm(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[Any, Any]:
    """Scan both directions (`+1`, `-1`) and preserve v2 dominant `(state, state_dir)`."""
    pos = scan_multi_ma_s_v3_for_side(ctx, 1, triad=triad)
    neg = scan_multi_ma_s_v3_for_side(ctx, -1, triad=triad)

    sp = pos["state"]
    sn = neg["state"]
    n = len(sp)
    dom_state = np.zeros(n, dtype=np.int8)
    dom_dir = np.zeros(n, dtype=np.int8)

    pos_win = sp > sn
    neg_win = sn > sp
    dom_state[pos_win] = sp[pos_win]
    dom_dir[pos_win] = 1
    dom_state[neg_win] = sn[neg_win]
    dom_dir[neg_win] = -1

    tie_active = (sp == sn) & (sp > 0)
    if np.any(tie_active):
        tie_pos = tie_active & (pos["gap_fm"] >= neg["gap_fm"])
        tie_neg = tie_active & (~tie_pos)
        dom_state[tie_pos] = sp[tie_pos]
        dom_dir[tie_pos] = 1
        dom_state[tie_neg] = sn[tie_neg]
        dom_dir[tie_neg] = -1

    return {
        1: pos,
        -1: neg,
        "state": dom_state,
        "state_dir": dom_dir,
    }


def evaluate_bar_multi_s_v3(
    ctx: Dict[str, Any],
    j: int,
    side: int | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Return full-stack & soft-defect multi-MA S-curve `v3` diagnostics at bar `j`."""
    idx = int(j)
    fsm = scan_multi_ma_s_v3_fsm(ctx, triad=triad)
    if side is None:
        sd = int(fsm["state_dir"][idx])
        use_sd = sd if sd in (1, -1) else 1
    else:
        if side not in (1, -1):
            raise ValueError(f"side must be 1, -1, or None, got {side!r}")
        use_sd = int(side)
        sd = int(fsm["state_dir"][idx])

    sub = fsm[use_sd]
    st_code = int(sub["state"][idx])
    sub_code = int(sub["subtype"][idx])
    cm_code = int(sub["carrier_mode"][idx])
    sl_code = int(sub["slow_context"][idx])
    t_code = int(sub["tier"][idx])
    d_mask = int(sub["defect_mask"][idx])
    w_raw = int(sub["wall_ahead"][idx])
    c_raw = int(sub["charge_tag"][idx])

    return {
        "j": idx,
        "side": int(use_sd),
        "dominant_dir": sd,
        "state_code": st_code,
        "state": STATE_CODE_TO_NAME[st_code],
        "is_confirm": st_code == STATE_MS3_S_TURN_CONFIRM,
        "subtype_code": sub_code,
        "subtype": SUBTYPE_NAMES.get(sub_code, "NONE"),
        "coupled_wave_num": int(sub["coupled_wave_num"][idx]),
        "carrier_mode_code": cm_code,
        "carrier_mode": CARRIER_NAMES.get(cm_code, "NONE"),
        "slow_context": sl_code,
        "slow_context_name": SLOW_NAMES.get(sl_code, "NEUTRAL"),
        "gap_fm": float(sub["gap_fm"][idx]),
        "gap_ms": float(sub["gap_ms"][idx]),
        "pk_gfm": float(sub["pk_gfm"][idx]),
        "fm_r2": float(sub["fm_r2"][idx]),
        "k_s1": int(sub["k_s1"][idx]),
        "body_atr": float(sub["body_atr"][idx]),
        "wave_decay_flag": bool(sub["wave_decay_flag"][idx]),
        "run_bars": int(sub["run_bars"][idx]),
        "tier_code": t_code,
        "tier": TIER_NAMES.get(t_code, "T0_NONE"),
        "tier_cn": TIER_CN_NAMES.get(t_code, "非W1信号"),
        "defect_mask": d_mask,
        "defects": decode_defect_mask(d_mask),
        "n_defects": int(sub["n_defects"][idx]),
        "n_ma_pos": int(sub["n_ma_pos"][idx]),
        "wall_ahead": bool(w_raw == 1),
        "atr_comp_pre": float(sub["atr_comp_pre"][idx]),
        "er_pre80": float(sub["er_pre80"][idx]),
        "min_c_vs_mm": float(sub["min_c_vs_mm"][idx]),
        "charge_tag": bool(c_raw == 1),
    }


def extract_coupled_s_v3_events(
    ctx: Dict[str, Any],
    triad: Sequence[int] | str = "10_20_35",
    side: int | None = None,
    max_tier: int | None = None,
) -> List[Dict[str, Any]]:
    """Extract `v2 MS3 W1` events annotated with `v3` tiers and defects (optionally `<= max_tier`)."""
    sides = (int(side),) if side in (1, -1) else (1, -1)
    fsm = scan_multi_ma_s_v3_fsm(ctx, triad=triad)
    events: List[Dict[str, Any]] = []
    for sd in sides:
        sub = fsm[sd]
        mask = (sub["state"] == STATE_MS3_S_TURN_CONFIRM) & (sub["coupled_wave_num"] == 1)
        if max_tier is not None:
            mask = mask & (sub["tier"] >= TIER_T1_CORE) & (sub["tier"] <= int(max_tier))
        for idx in np.where(mask)[0]:
            events.append(evaluate_bar_multi_s_v3(ctx, int(idx), side=sd, triad=triad))
    events.sort(key=lambda r: (r["j"], -r["side"]))
    return events


def make_regime_gate_v3(
    triad: Sequence[int] | str = "10_20_35",
    max_tier: int = TIER_T2_GOOD,
) -> Callable[[Dict[str, Any], int, int], Tuple[bool, Dict[str, Any]]]:
    """Create a decoupled `(ctx, j, side) -> (ok, info)` gate requiring `v3` `W1` `tier <= max_tier`."""
    tr = _resolve_triad(triad)
    tier_cap = int(max_tier)

    def _gate(ctx: Dict[str, Any], j: int, side: int) -> Tuple[bool, Dict[str, Any]]:
        info = evaluate_bar_multi_s_v3(ctx, int(j), side=int(side), triad=tr)
        tc = int(info["tier_code"])
        ok = (
            bool(info["is_confirm"])
            and int(info["coupled_wave_num"]) == 1
            and TIER_T1_CORE <= tc <= tier_cap
        )
        return bool(ok), info

    return _gate


def REGIME_FN(
    symbol: str,
    tf: str,
    bars: Sequence[Dict[str, Any]],
    bars_by_tf: Dict[str, Sequence[Dict[str, Any]]] | None = None,
    triad: Sequence[int] | str = "10_20_35",
) -> Dict[str, Any]:
    """Thin recipe hook returning precomputed soft-defect full-stack multi-MA S `v3` context."""
    _ = (symbol, tf, bars_by_tf)
    if not bars:
        return {"ready": False}
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    tr = _resolve_triad(triad)
    ctx = precompute_multi_s_v3_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, tr[0], tr[1], tr[2]))
    scan_multi_ma_s_v3_fsm(ctx, triad=tr)
    ctx["ready"] = True
    return ctx
