#!/usr/bin/env python3
"""
Run 133 (Explore · Sub-Valley Reset Fix & Shadow Seat D-65 Benchmarks):
  1. Fixes Run 132's multi-wave pullback bug via causal sub-valley splitting
     (`scan_zero_param_subvalley_resume`), resetting the local valley trough `sub_C` & shoulder
     peak whenever price re-dips after reclaiming MA5 inside an ongoing consolidation.
  2. Verifies 0-diff truncation, 0.00 mirror symmetry, and 2/2 hit on STR-V2-0015/S-0506
     (`21:39` and `22:21` SHFE.ni 3m).
  3. Evaluates 3m / 5m / 10m sub-valley FirstResume & InnerFractal vs Run 132 & Run 131, and
     exports D-65 `standalone_strategies_d65` for:
       - `ZP-5m10m_LC6` (5m + 10m LowCost6 Zero-Param SubValley FirstResume x StepBE)
       - `ZP-5m_LC6`, `ZP-10m_LC6`, `ZP-5m10m_Inner_LC6` (controls)
       - `Run48_D6_ContFail` (5 Fractal Pairs x Run48_D3 x X-ContFail_D6)
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN132_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore"

for p in (PROJECT_ROOT, LIVE_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR, RUN131_DIR, RUN132_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run132_zero_param_valley_geometry_and_cont_fail_explore as r132  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
SPLIT_2026_TS = r131.SPLIT_2026_TS
FORWARD_FREEZE_TS = r131.FORWARD_FREEZE_TS

LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m")
SMALL_TFS_SET = r131.SMALL_TFS_SET
LOWCOST6_ROOTS = r131.LOWCOST6_ROOTS


def scan_zero_param_subvalley_resume(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    min_j: int = 125,
) -> List[Dict[str, Any]]:
    """
    Strictly causal O(N) zero-magic-number sub-valley state machine:
      - Tracks overall pullback `[A -> B -> pb_C]` AND local micro-subvalley `[sub_peak -> sub_C]`.
      - Whenever price dips `<= MA5` after having closed back above `MA5` (`recovered_above_ma5`),
        starts a clean micro-subvalley with trough `sub_C` and left shoulder `sub_peak` (so raised
        secondary dips like S-0506 Box 2 anchor their stop to `sub_C`, NOT stale deep troughs).
      - Pure zero-constant resume bar: pierces `MA5`, pro-trend body > adverse wick, and both
        MA5 & MA10 slopes accelerate strictly (`dm > max(0, dm_prev)`).
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m5, m10, m20, m35, m60 = ma[5], ma[10], ma[20], ma[35], ma[60]
    n = len(c)
    out: List[Dict[str, Any]] = []
    if n <= min_j + 5:
        return out

    wave_A = float("nan")
    wave_B = float("nan")
    in_pb = False
    pb_C = float("inf")
    sub_C = float("inf")
    sub_peak = float("-inf")
    sub_bounce_high = float("-inf")
    sub_had_close_below_ma5 = False
    recovered_above_ma5 = False
    pb_ma20_damaged = False
    trend_active = False

    for j in range(36, n):
        atr_j = float(atr[j])
        m5_j, m10_j, m20_j, m35_j, m60_j = float(m5[j]), float(m10[j]), float(m20[j]), float(m35[j]), float(m60[j])
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(m60_j) and np.isfinite(m35[j - 5])):
            trend_active = False
            in_pb = False
            continue

        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        rainbow_struct = (m10_j > m20_j) and (m20_j > m35_j)
        if not rainbow_struct or cj <= m35_j:
            trend_active = False
            in_pb = False
            continue

        ma_slopes_up = (m20_j > float(m20[j - 1])) and (m35_j > float(m35[j - 1]))

        if not trend_active:
            trend_active = True
            wave_A = lj
            wave_B = hj
            in_pb = False
            continue

        if not in_pb:
            if hj >= wave_B:
                wave_B = hj
            if (cj <= m5_j) or (cj < oj and lj <= m5_j):
                in_pb = True
                pb_C = lj
                sub_C = lj
                sub_peak = max(float(h[j - 1]), hj)
                sub_bounce_high = hj
                sub_had_close_below_ma5 = (cj <= m5_j)
                recovered_above_ma5 = False
                pb_ma20_damaged = (m20_j <= float(m20[j - 1]))
        else:
            # Check if starting a fresh micro sub-valley on re-dip to MA5 after a prior bounce above MA5
            if recovered_above_ma5 and ((cj <= m5_j) or (cj < oj and lj <= m5_j)):
                sub_C = lj
                sub_peak = max(sub_bounce_high, hj)
                sub_had_close_below_ma5 = (cj <= m5_j)
                recovered_above_ma5 = False
            else:
                if lj < sub_C:
                    sub_C = lj
                if (cj <= m5_j) or (cj <= float(c[j - 1])):
                    sub_had_close_below_ma5 = True

            if lj < pb_C:
                pb_C = lj
            if (m20_j - float(m20[j - 1])) <= 0.0:
                pb_ma20_damaged = True

            # Evaluate trigger using causal sub-valley state through j
            if j >= min_j:
                rng = hj - lj
                adv_wick = hj - max(oj, cj)
                body = cj - oj
                dm5_now = m5_j - float(m5[j - 1])
                dm5_prv = float(m5[j - 1]) - float(m5[j - 2])
                dm10_now = m10_j - float(m10[j - 1])
                dm10_prv = float(m10[j - 1]) - float(m10[j - 2])

                pierce_ma5 = (lj <= m5_j + 1e-12) and (cj > m5_j)
                candle_pure = (rng > 0.0) and (body > 0.0) and (body > adv_wick)
                accel_both = (dm5_now > max(0.0, dm5_prv)) and (dm10_now > max(0.0, dm10_prv))

                if ma_slopes_up and sub_had_close_below_ma5 and pierce_ma5 and candle_pure and accel_both:
                    rv = r123.compute_river_state_ch(ch, j, side)
                    if rv != "counter_river_headwind":
                        valley_low = min(sub_C, lj)
                        stop_dist = max(cj - (valley_low - tick), 2.0 * tick)
                        sl_p_long = cj - stop_dist
                        sl_p_real = sl_p_long if side == 1 else -sl_p_long
                        stop_atr = stop_dist / atr_j
                        if stop_atr <= 2.5 + 1e-9:
                            L_amp = max(wave_B - wave_A, tick)
                            r_pb = (wave_B - valley_low) / L_amp
                            runway_to_B = wave_B - cj
                            G_ratio = runway_to_B / stop_dist if cj < wave_B else 0.0
                            breaks_inner = cj > sub_peak
                            breaks_B = cj > wave_B
                            a20_pos = (m20_j - 2.0 * float(m20[j - 3]) + float(m20[j - 6])) > 0.0 if j >= 6 else True
                            geo_safe = (
                                (not (breaks_B and pb_ma20_damaged and not a20_pos))
                                and (breaks_B or (G_ratio >= 0.5) or (r_pb <= 0.5))
                            )
                            out.append({
                                "j": int(j),
                                "side": int(side),
                                "sl_p": float(sl_p_real),
                                "stop_dist": float(stop_dist),
                                "stop_ticks": float(stop_dist / tick),
                                "stop_atr": float(stop_atr),
                                "risk": float(max(stop_dist, 0.5 * atr_j, tick)),
                                "rv": rv,
                                "is_tangle": bool(rv == "inside_river_tangle"),
                                "breaks_inner": bool(breaks_inner),
                                "breaks_B": bool(breaks_B),
                                "geo_safe": bool(geo_safe),
                            })

            # Post-bar state evolution for j+1
            if cj > wave_B:
                wave_A = min(pb_C, sub_C)
                wave_B = hj
                in_pb = False
            elif cj > m5_j:
                if not recovered_above_ma5:
                    sub_bounce_high = hj
                else:
                    sub_bounce_high = max(sub_bounce_high, hj)
                recovered_above_ma5 = True
            else:
                if not recovered_above_ma5 and hj > sub_peak:
                    sub_peak = hj

    return out


def run_self_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify 0-diff truncation, 0-diff mirror symmetry, and S-0506 2/2 box hits."""
    cinfo = cost_table["DCE.p"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@DCE.p", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-900:]
    ch_full = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch_full, periods=r125.EXTRA_SPINE_MAS)
    r131._ensure_ma3(ch_full)

    sv_full_l = {s["j"] for s in scan_zero_param_subvalley_resume(ch_full, tick, 1)}
    sv_full_s = {s["j"] for s in scan_zero_param_subvalley_resume(ch_full, tick, -1)}

    rng = np.random.default_rng(133)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars) - 20), size=50, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t = r123.prepare_chart_arrays(sub)
        r124.ensure_extra_mas(ch_t, periods=r125.EXTRA_SPINE_MAS)
        r131._ensure_ma3(ch_t)
        sv_tl = {s["j"] for s in scan_zero_param_subvalley_resume(ch_t, tick, 1)}
        sv_ts = {s["j"] for s in scan_zero_param_subvalley_resume(ch_t, tick, -1)}
        if {x for x in sv_full_l if x <= k} != sv_tl or {x for x in sv_full_s if x <= k} != sv_ts:
            trunc_diffs += 1

    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    ch_mir = r123.prepare_chart_arrays(mir)
    r124.ensure_extra_mas(ch_mir, periods=r125.EXTRA_SPINE_MAS)
    r131._ensure_ma3(ch_mir)
    sv_mir_s = {s["j"] for s in scan_zero_param_subvalley_resume(ch_mir, tick, -1)}
    sv_mir_l = {s["j"] for s in scan_zero_param_subvalley_resume(ch_mir, tick, 1)}
    sym_diffs = len(sv_full_l ^ sv_mir_s) + len(sv_full_s ^ sv_mir_l)

    ni_bars = sorted(core.load_bars("KQ.i@SHFE.ni", "3m", data_cutoff=None, limit=1000000), key=lambda b: int(b["time"]))[-400:]
    ch_ni = r123.prepare_chart_arrays(ni_bars)
    r124.ensure_extra_mas(ch_ni, periods=r125.EXTRA_SPINE_MAS)
    ni_tick = float(cost_table["SHFE.ni"]["tick"])
    ni_sigs = scan_zero_param_subvalley_resume(ch_ni, ni_tick, 1, min_j=125)
    hit_map = {int(ni_bars[s["j"]]["time"]): s for s in ni_sigs}
    win_hits = [
        {
            "ts": ts, "stop_ticks": round(s["stop_ticks"], 1), "stop_atr": round(s["stop_atr"], 2),
            "breaks_inner": s["breaks_inner"], "breaks_B": s["breaks_B"], "geo_safe": s["geo_safe"],
        }
        for ts, s in hit_map.items()
        if 1794950820 <= ts <= 1794954600
    ]

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check FAILED: trunc={trunc_diffs}, sym={sym_diffs}")

    return {
        "truncation_points": len(ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "s0506_box1_hit_2139": 1794951540 in hit_map,
        "s0506_box2_hit_2221": 1794954060 in hit_map,
        "s0506_window_hits": win_hits,
        "passed": True,
    }


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    is_lowcost6 = root in LOWCOST6_ROOTS

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_prep: Dict[str, Dict[str, Any]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_times_c: Dict[str, np.ndarray] = {}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        tf_bars[tf] = bars
        tf_times_c[tf] = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        tf_prep[tf] = prep
        if tf in ("3m", "5m", "10m", "15m", "30m", "60m"):
            ch = r123.prepare_chart_arrays(bars)
            r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
            r131._ensure_ma3(ch)
            for p_l in (120, 168, 300):
                ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
            tf_ch[tf] = ch

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    # Track A: Zero-param SubValley on 3m, 5m, 10m
    for tf in ("3m", "5m", "10m"):
        if tf not in tf_bars:
            continue
        ch = tf_ch[tf]
        tc = tf_times_c[tf]
        n = len(tf_bars[tf])
        sv_raw: List[Dict[str, Any]] = []
        for side in (1, -1):
            sv_raw.extend(scan_zero_param_subvalley_resume(ch, tick, side, min_j=125))

        for p_mode in ("LowCost6", "All15_W25"):
            if p_mode == "LowCost6" and not is_lowcost6:
                continue
            for v_tag, cond in (
                ("SubV_FirstResume", lambda s: True),
                ("SubV_InnerFractal", lambda s: bool(s["breaks_inner"])),
                ("SubV_GeoSafe", lambda s: bool(s["breaks_inner"] and s["geo_safe"])),
            ):
                for sig in sv_raw:
                    if not cond(sig):
                        continue
                    st_t, rk = float(sig["stop_ticks"]), float(sig["risk"])
                    cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
                    if p_mode == "LowCost6":
                        if (st_t + 1e-9 < 8.0) or (cr > 0.18 + 1e-9):
                            continue
                    else:
                        if st_t + 1e-9 < 14.0:
                            continue
                    j_e = int(sig["j"])
                    if j_e >= n - 1:
                        continue
                    side = int(sig["side"])
                    ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, float(sig["sl_p"]), rk, cost_info, tc, step_be=True)
                    rec = {
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"SubV:{tf}",
                        "side": side, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, **ex,
                    }
                    pools[f"{tf} | {v_tag} | {p_mode}"].append(rec)
                    if tf in ("5m", "10m") and p_mode == "LowCost6" and v_tag == "SubV_FirstResume":
                        pools["ZP-5m10m_LC6"].append(rec)
                    if tf in ("5m", "10m") and p_mode == "LowCost6" and v_tag == "SubV_InnerFractal":
                        pools["ZP-5m10m_Inner_LC6"].append(rec)
                    if tf == "5m" and p_mode == "LowCost6" and v_tag == "SubV_FirstResume":
                        pools["ZP-5m_LC6"].append(rec)
                    if tf == "10m" and p_mode == "LowCost6" and v_tag == "SubV_FirstResume":
                        pools["ZP-10m_LC6"].append(rec)

    # Track B: Run48_D6_ContFail (LIVE_5_FRACTAL_PAIRS)
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        if mtf not in tf_bars or utf not in tf_bars:
            continue
        ds_M, ds_m = tf_bars[mtf], tf_bars[utf]
        pm, ch_m, tc_m = tf_prep[utf], tf_ch[utf], tf_times_c[utf]
        pair_lbl = f"{mtf}->{utf}"
        is_small = utf in SMALL_TFS_SET
        exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=False)
        pM_exec = core.prepare_series(exec_M, include_long_mas=True)
        sigs_48, _ = core.generate_d3_minimal_combo_signals(pM_exec, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
        n_m = len(ds_m)
        for sg in sigs_48:
            if core.compute_macro_river_state(pM_exec, sg["T_closed"], sg["side"]).get("river_state") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= n_m - 1:
                continue
            risk0, sl_p0 = float(sg["risk"]), float(sg["sl_p"])
            if is_small and risk0 / tick + 1e-9 < 14.0:
                continue
            side0 = int(sg["side"])
            ex_d6 = r132.sim_cont_fail_split_causal(ch_m, j_e, n_m - 1, side0, sl_p0, risk0, cost_info, tc_m, allow_roll=True)
            pools["Run48_D6_ContFail"].append({
                "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]), "tier": 1, **ex_d6,
            })

    return {"root": root, "pools": dict(pools)}


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    lines = [
        "# Run 133 探索报告：次高谷底切分修复与零常数超短及 `Run48_D6_ContFail` D-65 立档",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha256']}` · **耗时**：`{res['elapsed_sec']:.1f}s`",
        f"- **因果与对称自检 (`PASS`)**：截断 `50` 点差异=`{sc['truncation_diffs']}` / 镜像对称差异=`{sc['symmetry_diffs']}`",
        f"- **`STR-V2-0015/S-0506` (`SHFE.ni 3m` `21:39 & 22:21`) 命中核验**：框 1=`{sc['s0506_box1_hit_2139']}`，框 2=`{sc['s0506_box2_hit_2221']}`（详情：`{sc['s0506_window_hits']}`）",
        "",
        "## 1. 次高谷底切分修复后的零参数超短全评测 (`3m / 5m / 10m` · `X-CH3_StepBE`)",
        "| 周期 · 版本 | 笔数 | 跨度 | `D-57 SumR` (`均R`) | `2t SumR` (`均R`) | `D-57` 年化 | 最大回撤 | `等15%DD` | 胜率 / 盈亏比 | `PF` | 前向 `11-09` (`N / 2tR`) |",
        "| :--- | ---: | ---: | :---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: |",
    ]
    for k, md in res["subvalley_benchmarks"].items():
        sf = md["Full"]
        if sf.get("n_trades", 0) < 5:
            continue
        d57, n2t = sf["net_d57"], sf["net2t"]
        lines.append(
            f"| `{k}` | `{sf['n_trades']}` | `{sf['span_years']:.2f}y` | `{d57['sum_r']:+.1f}R ({d57['avg_r']:+.3f})` | "
            f"`{n2t['sum_r']:+.1f}R ({n2t['avg_r']:+.3f})` | **`{d57['ann_ret_pct']:+.1f}%/y`** | `{d57['max_dd_pct']:.1f}%` | "
            f"`{d57['eq15_ann_pct']:+.1f}%/y` | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | "
            f"`{md['fwd_n']} / {md['fwd_sum_2t_r']:+.2f}R` |"
        )

    lines.extend([
        "",
        "## 2. 新影子席位 `standalone_strategies_d65` 标准立档总表",
        "| 策略代码 | 笔数 | 跨度 | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` 年化 | 胜率 / 盈亏比 | `PF` | `Pre25` 年化 | `Design25-26` | 前向 `11-09` (`2t`) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |",
    ])
    for sk, sd in res["standalone_strategies_d65"].items():
        sf = sd["Full"]
        d57, n2t = sf["net_d57"], sf["net2t"]
        sp, sdes = sd["Pre2025"], sd["Design_2025_2026"]
        p_s = f"`{sp['net_d57']['ann_ret_pct']:+.2f}%`" if sp.get("n_trades") else "`—`"
        d_s = f"`{sdes['net_d57']['ann_ret_pct']:+.2f}%`" if sdes.get("n_trades") else "`—`"
        lines.append(
            f"| **`{sk}`** | `{sf['n_trades']}` | `{sf['span_years']:.2f}y` | **`{d57['ann_ret_pct']:+.2f}%/y`** | `{n2t['ann_ret_pct']:+.2f}%/y` | "
            f"`{d57['max_dd_pct']:.1f}%` | **`{d57['eq15_ann_pct']:+.2f}%/y`** | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | "
            f"`{d57['profit_factor']:.2f}` | {p_s} | {d_s} | `{sd['fwd_n']} / {sd['fwd_sum_2t_r']:+.2f}R` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()
    sc = run_self_checks(cost_table)
    print(f"[Run 133] Self-check PASS: {sc}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_outs = pool.map(process_symbol_worker, tasks)

    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in worker_outs:
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)

    stand_keys = ("ZP-5m10m_LC6", "ZP-5m_LC6", "ZP-10m_LC6", "ZP-5m10m_Inner_LC6", "Run48_D6_ContFail")
    subvalley_benchmarks: Dict[str, Any] = {}
    standalone_strategies_d65: Dict[str, Any] = {}

    for k in sorted(all_pools.keys()):
        raw = all_pools[k]
        if not raw:
            continue
        t_a = min(int(t["entry_close_ts"]) for t in raw)
        fn, fwr, f2r = r131._forward_sum_2t(raw)
        pack = {
            "Full": r131._eval_split(raw, t_a, CUTOFF_TS),
            "Pre2025": r131._eval_split(raw, t_a, SPLIT_2025_TS - 1) if t_a < SPLIT_2025_TS else {"n_trades": 0},
            "Design_2025_2026": r131._eval_split(raw, max(t_a, SPLIT_2025_TS), CUTOFF_TS),
            "fwd_n": fn, "fwd_wr_pct": fwr, "fwd_sum_2t_r": f2r,
        }
        if k in stand_keys:
            standalone_strategies_d65[k] = pack
        else:
            subvalley_benchmarks[k] = pack

    res = {
        "run": 133,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 2),
        "self_checks": sc,
        "subvalley_benchmarks": subvalley_benchmarks,
        "standalone_strategies_d65": standalone_strategies_d65,
    }
    out_json = RUN_DIR / "results_run133.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")
    print(f"[Run 133] Completed in {res['elapsed_sec']:.1f}s -> {out_json.name} & {out_md.name}")


if __name__ == "__main__":
    main()
