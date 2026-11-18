#!/usr/bin/env python3
"""
Run 140 (Explore · H-31 Phase 3):
  Part 1 — Intraday Flagship Horizontal Validation (`LowCost6`, `>=8t & cr_d57<=18%`, `X-CH3_StepBE`):
    - `ZP-5m10m_LC6` (5m + 10m zero-param subvalley FirstResume)
    - `NR-P1_B3B_LC6` (3m + 5m + 10m Pool 1 v2 B3B Youth)
    Tests single-variable `E1_SkipChar1`, `E1 + R1_SlowSReentry`, `E1 + R2_BufferReset`,
    `E1 + NativeCleanAfterReset`, `X1d_Band15_30R`, and `Comb_E1_R1_X1d`.

  Part 2 — Cross-Timeframe Drill-Down (`120m` Char1 terminal wobble -> `30m / 15m` S Re-entry):
    - When `P-G120` skips a `Char1` signal (`E1_SkipChar1`) or exits a winning `120m` leg (`>=1.5R`)
      on `Char1` at bar close `T_wobble`:
    - Open causal watch window `(T_wobble, T_wobble + 16*7200]` where the latest closed `120m` bar
      maintains an intact slower S-spine (`g_{20,35}^{(120m)} >= 0.12 ATR & vs_{20,35} > 0`,
      or `g_{10,20} >= 0.15 ATR & vs_{10,20} > 0`) and price settled near `120m MA10/20`.
    - Trigger first causal clean sub-chart (`30m` or `15m`) signal (`Sub30m_Gear`, `Sub30m_SubV`, `Sub15m_Gear`),
      compared against `PG120_Base`, `PG120_E1_SkipChar1`, `PG120_E1_Plus_Same120m_R1`,
      plus `KQ.i@CZCE.OI` `2026-11-10 ~ 2026-11-18` live replay.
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
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
UI_DIR = PROJECT_ROOT / "research-ui"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN132_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore"
RUN133_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore"
RUN134_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore"
RUN135_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore"
RUN138_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"
RUN139_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore"

for p in (
    PROJECT_ROOT, LIVE_DIR, UI_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR,
    RUN131_DIR, RUN132_DIR, RUN133_DIR, RUN134_DIR, RUN135_DIR, RUN138_DIR, RUN139_DIR,
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter  # noqa: E402
import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run132_zero_param_valley_geometry_and_cont_fail_explore as r132  # noqa: E402
import run133_subvalley_reset_and_shadow_d65_benchmark_explore as r133  # noqa: E402
import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134  # noqa: E402
import run135_pool1_v2_and_pool123_stack_relay_explore as r135  # noqa: E402
import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138  # noqa: E402
import run139_terminal_wobble_slow_s_reentry_explore as r139  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
FORWARD_FREEZE_TS = ssl.FORWARD_FREEZE_TS
LOWCOST6_ROOTS = r131.LOWCOST6_ROOTS
TIER_WEIGHTS: Dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}

core.QUALITY_PRIO["Single:120m"] = 0
core.QUALITY_PRIO["Single:30m"] = 5
core.QUALITY_PRIO["Single:15m"] = 6
core.QUALITY_PRIO["SubReentry:30m"] = 5
core.QUALITY_PRIO["SubReentry:15m"] = 6

LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "120m")


def fmt_ts(ts: Optional[int]) -> str:
    if not ts:
        return "None"
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def _prepare_ch_all(bars: List[Dict[str, Any]], prep: Dict[str, Any]) -> Dict[str, Any]:
    ch = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
    r131._ensure_ma3(ch)
    r134._ensure_ma50(ch)
    for p_l in (120, 168, 300):
        ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
    return ch


def scan_120m_to_subtf_reentries(
    *,
    wobble_events_120: List[Tuple[int, int, int]],  # (j_120, side, gear_120)
    tc_120: np.ndarray,
    ch_120: Dict[str, Any],
    prep_120: Dict[str, Any],
    pa_120: Dict[Tuple[int, int, int], Dict[str, np.ndarray]],
    sub_tf: str,
    sub_cands_by_side: Dict[int, List[Dict[str, Any]]],
    tc_sub: np.ndarray,
    ch_sub: Dict[str, Any],
    pa_sub_10_20: Dict[int, Dict[str, np.ndarray]],
    tick: float,
    sub_pair_label: str,
) -> List[Dict[str, Any]]:
    """
    Strictly causal Cross-TF sub-chart (`30m` or `15m`) re-entry scanner after a `120m` terminal wobble `j_120`.
    For each `120m` event `(j_120, side, gear)` closing at `T_w = tc_120[j_120]`:
      - Look at sub-chart candidate entries closing strictly inside `(T_w, T_w + 16 * 7200]`.
      - At sub-chart bar close `t_s = tc_sub[k]`, let `idx_120 = searchsorted(tc_120, t_s, side="right") - 1`
        be the latest completed `120m` bar at or before `t_s` (zero lookahead).
      - Require `120m` slow S-spine intact on `idx_120` (`g_{20,35} >= 0.12 & vs_{20,35} > 0`, or
        `g_{10,20} >= 0.15 & vs_{10,20} > 0` for Gear1), not `counter_river_headwind` on `120m`,
        and price pulled near `120m MA10 / MA20` during `(j_120 - 1 .. k]` (`<= 0.70 ATR_120`) or >= 1h settled.
      - Require the sub-chart signal `k` not to be in sub-chart `Char1(10, 20)` terminal wobble itself,
        and `stop_ticks >= 14.0` & `stop_dist <= 2.5 * atr_sub[k]`.
      - Take the FIRST qualifying sub-chart signal per `(j_120, side)`, deduplicating on `(k, side)`.
    """
    out: List[Dict[str, Any]] = []
    used_sub_keys: set[Tuple[int, int]] = set()
    m10_120 = ch_120["ma"][10]
    m20_120 = ch_120["ma"][20]
    a_120 = ch_120["atr_eff"]
    h_sub, l_sub, a_sub = ch_sub["h"], ch_sub["l"], ch_sub["atr_eff"]

    for j_120, side, gear_120 in wobble_events_120:
        T_w = int(tc_120[j_120])
        T_end = int(tc_120[j_120 + 32]) if (j_120 + 32 < len(tc_120)) else int(tc_120[-1]) + 32 * 7200
        cands = sub_cands_by_side.get(side, [])
        if not cands:
            continue

        # Binary-like skip to candidates strictly after T_w
        for cand in cands:
            k = int(cand["entry_idx"])
            t_s = int(tc_sub[k])
            if t_s <= T_w:
                continue
            if t_s > T_end:
                break
            if (k, side) in used_sub_keys:
                continue

            idx_120 = int(np.searchsorted(tc_120, t_s, side="right")) - 1
            if idx_120 < max(35, j_120):
                continue

            # 1) 120m slower S-spine intact on latest closed 120m bar
            if ssl._compute_single_chart_river_state(prep_120, idx_120, side) == "counter_river_headwind":
                continue
            pa_20_35 = pa_120[(20, 35, side)]
            pa_10_20 = pa_120[(10, 20, side)]
            slow_ok = bool(pa_20_35["g"][idx_120] >= 0.12 and pa_20_35["vs"][idx_120] > 0.0)
            if gear_120 == 1 and not slow_ok:
                slow_ok = bool(pa_10_20["g"][idx_120] >= 0.15 and pa_10_20["vs"][idx_120] > 0.0)
            if not slow_ok:
                continue

            # 2) Sub-chart bar must not be in Char1 terminal wobble and must meet risk & W25 gate
            if bool(pa_sub_10_20[side]["char1"][k]):
                continue
            risk = float(cand["risk"])
            stop_dist = float(cand["stop_dist"])
            atr_k = float(a_sub[k])
            if not (np.isfinite(atr_k) and atr_k > 0.0):
                continue
            if (risk / tick + 1e-9 < 14.0) or (stop_dist > 2.5 * atr_k + 1e-9):
                continue

            # 3) Check causal pullback settlement near 120m MA10/MA20 (using only bars closed <= t_s)
            at_120 = float(a_120[idx_120])
            ma_ref = float(m10_120[idx_120]) if gear_120 == 1 else float(m20_120[idx_120])
            ma10_ref = float(m10_120[idx_120])
            touched_120 = False
            if np.isfinite(at_120) and at_120 > 0 and np.isfinite(ma_ref) and np.isfinite(ma10_ref):
                # Check completed 120m bars from j_120 to idx_120 and sub-bars from T_w to t_s
                for m_i in range(max(0, j_120 - 1), idx_120 + 1):
                    ext_m = float(ch_120["h"][m_i]) if side == -1 else float(ch_120["l"][m_i])
                    if side * (float(m10_120[m_i]) - ext_m) >= -0.50 * float(a_120[m_i]):
                        touched_120 = True
                        break
                if not touched_120:
                    # Also check latest sub-bar k-2..k against completed 120m MA10
                    for s_i in range(max(0, k - 3), k + 1):
                        if tc_sub[s_i] > T_w:
                            ext_s = float(h_sub[s_i]) if side == -1 else float(l_sub[s_i])
                            if side * (ma10_ref - ext_s) >= -0.50 * at_120:
                                touched_120 = True
                                break
            if not touched_120 and (t_s - T_w < 3600):
                continue

            used_sub_keys.add((k, side))
            out.append({
                **cand,
                "from_wobble_120_idx": j_120,
                "from_wobble_120_ts": T_w,
                "delay_minutes": int((t_s - T_w) // 60),
                "sub_pair": sub_pair_label,
                "tier_120": int(r125.classify_tier_1to4(ch_120, idx_120, side)[0]),
            })
            break

    return out


def _eval_pack(raw: List[Dict[str, Any]], base_t0: int) -> Dict[str, Any]:
    if not raw:
        return {"Full": {"n_trades": 0}, "Pre2025": {"n_trades": 0}, "Design_2025_2026": {"n_trades": 0}, "fwd_n": 0, "fwd_wr_pct": 0.0, "fwd_sum_2t_r": 0.0}
    t_a = min(base_t0, min(int(t["entry_close_ts"]) for t in raw))
    fn, fwr, f2r = r131._forward_sum_2t(raw)
    return {
        "Full": r131._eval_split(raw, t_a, CUTOFF_TS),
        "Pre2025": r131._eval_split(raw, t_a, SPLIT_2025_TS - 1) if t_a < SPLIT_2025_TS else {"n_trades": 0},
        "Design_2025_2026": r131._eval_split(raw, max(t_a, SPLIT_2025_TS), CUTOFF_TS),
        "fwd_n": fn,
        "fwd_wr_pct": fwr,
        "fwd_sum_2t_r": f2r,
    }


def _collect_subchart_cands(
    prep: Dict[str, Any],
    ch: Dict[str, Any],
    bars: List[Dict[str, Any]],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    tick: float,
) -> Dict[str, Dict[int, List[Dict[str, Any]]]]:
    """Pre-collect causal `Gear` and `SubV` sub-chart signals grouped by side."""
    n = len(bars)
    out: Dict[str, Dict[int, List[Dict[str, Any]]]] = {
        "Gear": {1: [], -1: []},
        "SubV": {1: [], -1: []},
    }
    sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, name, sector, tick, min_sig_idx=65)
    for sg in sg_sigs:
        if sg.get("river_state") == "counter_river_headwind":
            continue
        j_e = int(sg["entry_idx"])
        sd = int(sg["side"])
        sl_p = float(sg["sl_p"])
        rk = float(sg["risk"])
        sd_pts = abs(float(sg["entry_p"]) - sl_p)
        out["Gear"][sd].append({
            "entry_idx": j_e,
            "side": sd,
            "sl_p": sl_p,
            "risk": rk,
            "stop_dist": sd_pts,
            "entry_p": float(sg["entry_p"]),
            "gear": int(sg.get("gear", 2)),
            "branch": f"Sub_{tf}_Gear_{sg.get('branch', '')}",
        })

    for sd in (1, -1):
        for sg in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125):
            j_e = int(sg["j"])
            cm = float(ch["c"][j_e])
            out["SubV"][sd].append({
                "entry_idx": j_e,
                "side": sd,
                "sl_p": float(sg["sl_p"]),
                "risk": float(sg["risk"]),
                "stop_dist": float(sg["stop_dist"]),
                "entry_p": cm,
                "gear": 1,
                "branch": f"Sub_{tf}_SubV",
            })

    for k in out:
        for sd in (1, -1):
            out[k][sd].sort(key=lambda x: x["entry_idx"])
    return out


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    name = sym
    sec = core.get_symbol_sector(sym)
    tick = float(cost_info["tick"])
    is_lowcost6 = root in LOWCOST6_ROOTS

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_prep: Dict[str, Dict[str, Any]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_tc: Dict[str, np.ndarray] = {}
    tf_pa: Dict[str, Dict[Tuple[int, int, int], Dict[str, np.ndarray]]] = {}

    for tf in LOAD_TFS:
        if (not is_lowcost6) and tf not in ("15m", "30m", "120m"):
            continue
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        tf_bars[tf] = bars
        tf_tc[tf] = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        tf_prep[tf] = prep
        ch = _prepare_ch_all(bars, prep)
        tf_ch[tf] = ch
        pa_map: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
        for pf, ps in ((5, 10), (10, 20), (20, 35)):
            for sd in (1, -1):
                pa_map[(pf, ps, sd)] = r138.compute_pair_terminal_arrays(ch, pf, ps, sd)
        tf_pa[tf] = pa_map

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    reentry_only: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    # =========================================================================
    # PART 1: Intraday Flagships (LowCost6) — ZP-5m10m_LC6 & NR-P1_B3B_LC6
    # =========================================================================
    if is_lowcost6:
        # 1A: ZP-5m10m_LC6 (5m + 10m)
        for tf in ("5m", "10m"):
            if tf not in tf_bars:
                continue
            bars, prep, ch, tc, pa = tf_bars[tf], tf_prep[tf], tf_ch[tf], tf_tc[tf], tf_pa[tf]
            n = len(bars)
            all_zp: List[Dict[str, Any]] = []
            for sd in (1, -1):
                for sg in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125):
                    rk = float(sg["risk"])
                    cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)
                    if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_d57 > 0.18 + 1e-9:
                        continue
                    j_e = int(sg["j"])
                    if j_e >= n - 1:
                        continue
                    all_zp.append(sg)

            skipped_by_side: Dict[int, List[Tuple[int, int, int]]] = {1: [], -1: []}

            for sg in all_zp:
                j_e = int(sg["j"])
                sd = int(sg["side"])
                sl_p = float(sg["sl_p"])
                rk = float(sg["risk"])
                c1_510 = bool(pa[(5, 10, sd)]["char1"][j_e] or pa[(5, 10, sd)]["char1"][j_e - 1])
                c1_1020 = bool(pa[(10, 20, sd)]["char1"][j_e] or pa[(10, 20, sd)]["char1"][j_e - 1])
                c1_any = c1_510 or c1_1020
                wob_comb = pa[(5, 10, sd)]["char1"] | pa[(10, 20, sd)]["char1"]

                ex_base = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
                ex_x1d = r138.sim_xch3_with_terminal_exit(
                    ch, wob_comb, j_e, n - 1, sd, sl_p, rk, cost_info, tc, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True
                )
                base_rec = {
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"SubV:{tf}",
                    "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "is_reentry": False,
                }
                pools["ZP_Base"].append({**base_rec, **ex_base})
                pools["ZP_X1d_Band15_30R"].append({**base_rec, **ex_x1d})

                if not c1_510:
                    pools["ZP_E1_Skip510"].append({**base_rec, **ex_base})
                if not c1_any:
                    rec_clean = {**base_rec, **ex_base}
                    pools["ZP_E1_SkipChar1"].append(rec_clean)
                    pools["ZP_E1_Plus_R1_SlowSReentry"].append(rec_clean)
                    pools["ZP_E1_Plus_R2_BufferReset"].append(rec_clean)
                    pools["ZP_Comb_E1_R1_X1d"].append({**base_rec, **ex_x1d})
                else:
                    # gear_w=1 uses (5,10)->(10,20) if (5,10) wobbled, else gear_w=2 (10,20)->(20,35)
                    gw = 1 if c1_510 else 2
                    skipped_by_side[sd].append((j_e, sd, gw))

            # Slow-S reentries from skipped events
            for mode_code, tgt in (
                ("R1_SlowS", ("ZP_E1_Plus_R1_SlowSReentry", "ZP_Comb_E1_R1_X1d")),
                ("R2_BufferResetBreak", ("ZP_E1_Plus_R2_BufferReset",)),
            ):
                all_wob = skipped_by_side[1] + skipped_by_side[-1]
                re_sigs = r139.scan_slow_s_reentry_candidates(prep, ch, bars, pa, tf, sym, name, sec, tick, all_wob, mode=mode_code)
                for rsg in re_sigs:
                    jr = int(rsg["entry_idx"])
                    if jr >= n - 1:
                        continue
                    rk_r = float(rsg["risk"])
                    cr_r = float(cost_info["d57_price"]) / max(rk_r, 1e-9)
                    st_r = rk_r / tick
                    sd_r = int(rsg["side"])
                    if st_r + 1e-9 < 8.0 or cr_r > 0.18 + 1e-9:
                        continue
                    sl_r = float(rsg["sl_p"])
                    wob_comb = pa[(5, 10, sd_r)]["char1"] | pa[(10, 20, sd_r)]["char1"]
                    ex_r = r128.sim_xch3_stepbe_causal(ch, jr, n - 1, sd_r, sl_r, rk_r, cost_info, tc, step_be=True)
                    ex_rx = r138.sim_xch3_with_terminal_exit(
                        ch, wob_comb, jr, n - 1, sd_r, sl_r, rk_r, cost_info, tc, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True
                    )
                    rec_r = {
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"SubV:{tf}",
                        "side": sd_r, "j": jr, "entry_close_ts": int(tc[jr]), "tier": 1, "is_reentry": True,
                        **ex_r,
                    }
                    reentry_only[f"ZP_{mode_code}_Only"].append(rec_r)
                    for tv in tgt:
                        pools[tv].append({**rec_r, **ex_rx} if tv.endswith("X1d") else rec_r)

        # 1B: NR-P1_B3B_LC6 (3m + 5m + 10m Pool 1 v2 B3B Youth)
        for tf in ("3m", "5m", "10m"):
            if tf not in tf_bars:
                continue
            bars, prep, ch, tc, pa = tf_bars[tf], tf_prep[tf], tf_ch[tf], tf_tc[tf], tf_pa[tf]
            n = len(bars)
            all_nr: List[Dict[str, Any]] = []
            for sd in (1, -1):
                for sg in r135.scan_pool_v2(ch, tick, sd, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125):
                    if str(sg.get("branch")) != "B3B" or not bool(sg.get("youth_strict")):
                        continue
                    rk = float(sg["risk"])
                    cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)
                    if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_d57 > 0.18 + 1e-9:
                        continue
                    j_e = int(sg["j"])
                    if j_e >= n - 1:
                        continue
                    all_nr.append(sg)

            skipped_nr: List[Tuple[int, int, int]] = []
            for sg in all_nr:
                j_e = int(sg["j"])
                sd = int(sg["side"])
                sl_p = float(sg["sl_p"])
                rk = float(sg["risk"])
                c1_510 = bool(pa[(5, 10, sd)]["char1"][j_e] or pa[(5, 10, sd)]["char1"][j_e - 1])
                c1_1020 = bool(pa[(10, 20, sd)]["char1"][j_e] or pa[(10, 20, sd)]["char1"][j_e - 1])
                c1_any = c1_510 or c1_1020
                wob_comb = pa[(5, 10, sd)]["char1"] | pa[(10, 20, sd)]["char1"]

                ex_base = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
                ex_x1d = r138.sim_xch3_with_terminal_exit(
                    ch, wob_comb, j_e, n - 1, sd, sl_p, rk, cost_info, tc, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True
                )
                base_rec = {
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"P1B3B:{tf}",
                    "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "is_reentry": False,
                }
                pools["NR_Base"].append({**base_rec, **ex_base})
                pools["NR_X1d_Band15_30R"].append({**base_rec, **ex_x1d})

                if not c1_510:
                    pools["NR_E1_Skip510"].append({**base_rec, **ex_base})
                if not c1_any:
                    rec_clean = {**base_rec, **ex_base}
                    pools["NR_E1_SkipChar1"].append(rec_clean)
                    pools["NR_E1_Plus_R1_SlowSReentry"].append(rec_clean)
                    pools["NR_E1_Plus_R2_BufferReset"].append(rec_clean)
                    pools["NR_Comb_E1_R1_X1d"].append({**base_rec, **ex_x1d})
                else:
                    gw = 1 if c1_510 else 2
                    skipped_nr.append((j_e, sd, gw))

            for mode_code, tgt in (
                ("R1_SlowS", ("NR_E1_Plus_R1_SlowSReentry", "NR_Comb_E1_R1_X1d")),
                ("R2_BufferResetBreak", ("NR_E1_Plus_R2_BufferReset",)),
            ):
                re_sigs = r139.scan_slow_s_reentry_candidates(prep, ch, bars, pa, tf, sym, name, sec, tick, skipped_nr, mode=mode_code)
                for rsg in re_sigs:
                    jr = int(rsg["entry_idx"])
                    if jr >= n - 1:
                        continue
                    rk_r = float(rsg["risk"])
                    cr_r = float(cost_info["d57_price"]) / max(rk_r, 1e-9)
                    st_r = rk_r / tick
                    sd_r = int(rsg["side"])
                    if st_r + 1e-9 < 8.0 or cr_r > 0.18 + 1e-9:
                        continue
                    # Also ensure Pool 1 spine (MA35>MA50 & slopes>0 in mirrored direction) holds on slow re-entry!
                    m35_j, m50_j = float(ch["ma"][35][jr]), float(ch["ma"][50][jr])
                    m35_p, m50_p = float(ch["ma"][35][jr - 1]), float(ch["ma"][50][jr - 1])
                    if not (np.isfinite(m50_j) and np.isfinite(m50_p)):
                        continue
                    p1_ok = (sd_r * (m35_j - m50_j) > 0) and (sd_r * (m35_j - m35_p) > 0) and (sd_r * (m50_j - m50_p) > 0)
                    if not p1_ok:
                        continue
                    sl_r = float(rsg["sl_p"])
                    wob_comb = pa[(5, 10, sd_r)]["char1"] | pa[(10, 20, sd_r)]["char1"]
                    ex_r = r128.sim_xch3_stepbe_causal(ch, jr, n - 1, sd_r, sl_r, rk_r, cost_info, tc, step_be=True)
                    ex_rx = r138.sim_xch3_with_terminal_exit(
                        ch, wob_comb, jr, n - 1, sd_r, sl_r, rk_r, cost_info, tc, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True
                    )
                    rec_r = {
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"P1B3B:{tf}",
                        "side": sd_r, "j": jr, "entry_close_ts": int(tc[jr]), "tier": 1, "is_reentry": True,
                        **ex_r,
                    }
                    reentry_only[f"NR_{mode_code}_Only"].append(rec_r)
                    for tv in tgt:
                        pools[tv].append({**rec_r, **ex_rx} if tv.endswith("X1d") else rec_r)

    # =========================================================================
    # PART 2: 120m Terminal Wobble -> 30m / 15m Cross-TF Sub-Chart S Re-entry
    # =========================================================================
    if "120m" in tf_bars:
        bars_120, prep_120, ch_120, tc_120, pa_120 = (
            tf_bars["120m"], tf_prep["120m"], tf_ch["120m"], tf_tc["120m"], tf_pa["120m"]
        )
        n120 = len(bars_120)
        gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}

        skipped_120: List[Tuple[int, int, int]] = []
        exited_120: List[Tuple[int, int, int]] = []

        sg_120 = ssl._scan_single_chart_gear(prep_120, bars_120, "120m", sym, name, sec, tick, min_sig_idx=65)
        for sg in sg_120:
            if sg.get("river_state") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= n120 - 1:
                continue
            sd = int(sg["side"])
            gear = int(sg.get("gear", 2))
            sl_p = float(sg["sl_p"])
            rk = float(sg["risk"])
            stop_dist = abs(float(sg["entry_p"]) - sl_p)
            atr_j = float(ch_120["atr_eff"][j_e])
            w25_ok = atr_j > 0.0 and stop_dist <= 2.5 * atr_j
            tier, _ = r125.classify_tier_1to4(ch_120, j_e, sd)

            pf, ps = gear_to_pair.get(gear, (10, 20))
            pa_g = pa_120[(pf, ps, sd)]
            is_c1 = bool(pa_g["char1"][j_e] or pa_g["char1"][j_e - 1])

            ex_base = r138.sim_xch3_with_terminal_exit(
                ch_120, pa_g["char1"], j_e, n120 - 1, sd, sl_p, rk, cost_info, tc_120, exit_variant="none", step_be=False
            )
            ex_x1a = r138.sim_xch3_with_terminal_exit(
                ch_120, pa_g["char1"], j_e, n120 - 1, sd, sl_p, rk, cost_info, tc_120, exit_variant="X1a_FullExit_15R", step_be=False
            )

            base_rec = {
                "sym": sym, "symbol": sym, "tf": "120m", "micro_tf": "120m", "pair": "Single:120m",
                "side": sd, "gear": gear, "j": j_e, "entry_close_ts": int(tc_120[j_e]),
                "tier": int(tier), "w25_ok": bool(w25_ok), "is_reentry": False,
            }
            pools["PG120_Base"].append({**base_rec, **ex_base})

            if ex_x1a["exit_reason"] == "term_wobble_full":
                exited_120.append((int(ex_x1a["exit_idx"]), sd, gear))

            if not is_c1:
                rec_b = {**base_rec, **ex_base}
                for k_name in (
                    "PG120_E1_SkipChar1",
                    "PG120_E1_Plus_Same120m_R1",
                    "PG120_E1_Plus_Sub30m_Gear",
                    "PG120_E1_Plus_Sub30m_SubV",
                    "PG120_E1_Plus_Sub15m_Gear",
                ):
                    pools[k_name].append(rec_b)
                pools["PG120_Comb_E1_X1a_Sub30m_Gear"].append({**base_rec, **ex_x1a})
            else:
                skipped_120.append((j_e, sd, gear))

        # Same-timeframe 120m R1_SlowS baseline comparison
        for rsg in r139.scan_slow_s_reentry_candidates(prep_120, ch_120, bars_120, pa_120, "120m", sym, name, sec, tick, skipped_120, mode="R1_SlowS"):
            jr = int(rsg["entry_idx"])
            if jr >= n120 - 1:
                continue
            sd_r = int(rsg["side"])
            sl_r = float(rsg["sl_p"])
            rk_r = float(rsg["risk"])
            atr_r = float(ch_120["atr_eff"][jr])
            w25_r = atr_r > 0.0 and abs(float(rsg["entry_p"]) - sl_r) <= 2.5 * atr_r
            tier_r, _ = r125.classify_tier_1to4(ch_120, jr, sd_r)
            pf_r, ps_r = gear_to_pair.get(int(rsg["gear"]), (10, 20))
            ex_r = r138.sim_xch3_with_terminal_exit(
                ch_120, pa_120[(pf_r, ps_r, sd_r)]["char1"], jr, n120 - 1, sd_r, sl_r, rk_r, cost_info, tc_120, exit_variant="none", step_be=False
            )
            rec_r = {
                "sym": sym, "symbol": sym, "tf": "120m", "micro_tf": "120m", "pair": "Single:120m",
                "side": sd_r, "gear": int(rsg["gear"]), "j": jr, "entry_close_ts": int(tc_120[jr]),
                "tier": int(tier_r), "w25_ok": bool(w25_r), "is_reentry": True, **ex_r,
            }
            reentry_only["Same120m_R1_SlowS"].append(rec_r)
            pools["PG120_E1_Plus_Same120m_R1"].append(rec_r)

        # Sub-chart drill-downs: 30m (Gear & SubV) and 15m (Gear)
        for sub_tf in ("30m", "15m"):
            if sub_tf not in tf_bars:
                continue
            bars_s, prep_s, ch_s, tc_s, pa_s = (
                tf_bars[sub_tf], tf_prep[sub_tf], tf_ch[sub_tf], tf_tc[sub_tf], tf_pa[sub_tf]
            )
            n_s = len(bars_s)
            cands_dict = _collect_subchart_cands(prep_s, ch_s, bars_s, sub_tf, sym, name, sec, tick)
            pa_s_10_20 = {1: pa_s[(10, 20, 1)], -1: pa_s[(10, 20, -1)]}

            kinds = ("Gear", "SubV") if sub_tf == "30m" else ("Gear",)
            for kind in kinds:
                re_e1 = scan_120m_to_subtf_reentries(
                    wobble_events_120=skipped_120, tc_120=tc_120, ch_120=ch_120, prep_120=prep_120, pa_120=pa_120,
                    sub_tf=sub_tf, sub_cands_by_side=cands_dict[kind], tc_sub=tc_s, ch_sub=ch_s,
                    pa_sub_10_20=pa_s_10_20, tick=tick, sub_pair_label=f"SubReentry:{sub_tf}",
                )
                pool_k = f"PG120_E1_Plus_Sub{sub_tf}_{kind}"
                only_k = f"Sub{sub_tf}_{kind}_FromE1_StepBE"
                only_w3r = f"Sub{sub_tf}_{kind}_FromE1_Wait3R"
                for rsg in re_e1:
                    jr = int(rsg["entry_idx"])
                    if jr >= n_s - 1:
                        continue
                    sd_r = int(rsg["side"])
                    sl_r = float(rsg["sl_p"])
                    rk_r = float(rsg["risk"])
                    ex_step = r128.sim_xch3_stepbe_causal(ch_s, jr, n_s - 1, sd_r, sl_r, rk_r, cost_info, tc_s, step_be=True)
                    ex_w3 = r128.sim_xch3_stepbe_causal(ch_s, jr, n_s - 1, sd_r, sl_r, rk_r, cost_info, tc_s, step_be=False)
                    rec_step = {
                        "sym": sym, "symbol": sym, "tf": sub_tf, "micro_tf": sub_tf, "pair": f"SubReentry:{sub_tf}",
                        "side": sd_r, "gear": int(rsg["gear"]), "j": jr, "entry_close_ts": int(tc_s[jr]),
                        "tier": int(rsg["tier_120"]), "w25_ok": True, "is_reentry": True,
                        "delay_minutes": int(rsg["delay_minutes"]),
                        **ex_step,
                    }
                    rec_w3 = {**rec_step, **ex_w3}
                    reentry_only[only_k].append(rec_step)
                    reentry_only[only_w3r].append(rec_w3)
                    pools[pool_k].append(rec_step)

                if sub_tf == "30m" and kind == "Gear":
                    re_comb = scan_120m_to_subtf_reentries(
                        wobble_events_120=sorted(skipped_120 + exited_120, key=lambda x: x[0]),
                        tc_120=tc_120, ch_120=ch_120, prep_120=prep_120, pa_120=pa_120,
                        sub_tf=sub_tf, sub_cands_by_side=cands_dict[kind], tc_sub=tc_s, ch_sub=ch_s,
                        pa_sub_10_20=pa_s_10_20, tick=tick, sub_pair_label=f"SubReentry:{sub_tf}",
                    )
                    for rsg in re_comb:
                        jr = int(rsg["entry_idx"])
                        if jr >= n_s - 1:
                            continue
                        sd_r = int(rsg["side"])
                        sl_r = float(rsg["sl_p"])
                        rk_r = float(rsg["risk"])
                        ex_step = r128.sim_xch3_stepbe_causal(ch_s, jr, n_s - 1, sd_r, sl_r, rk_r, cost_info, tc_s, step_be=True)
                        pools["PG120_Comb_E1_X1a_Sub30m_Gear"].append({
                            "sym": sym, "symbol": sym, "tf": sub_tf, "micro_tf": sub_tf, "pair": f"SubReentry:{sub_tf}",
                            "side": sd_r, "gear": int(rsg["gear"]), "j": jr, "entry_close_ts": int(tc_s[jr]),
                            "tier": int(rsg["tier_120"]), "w25_ok": True, "is_reentry": True,
                            "delay_minutes": int(rsg["delay_minutes"]),
                            **ex_step,
                        })

    return {"root": root, "pools": dict(pools), "reentry_only": dict(reentry_only)}


def verify_oi_120m_to_subtf_case(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify live OI (KQ.i@CZCE.OI) 120m Nov 10 wobble -> 30m/15m sub-chart re-entry up to 2026-11-18."""
    sym = "KQ.i@CZCE.OI"
    cid = f"tianqin:{sym}"
    cinfo = cost_table["CZCE.OI"]
    tick = float(cinfo["tick"])

    def _load(tf: str, limit: int) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], np.ndarray]:
        bars = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=limit, contract_id=cid)["bars"]
        bars = sorted(bars, key=lambda b: int(b["time"]))
        off = r123.TF_CLOSE_OFFSET[tf]
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch = _prepare_ch_all(bars, prep)
        return bars, prep, ch, tc

    b120, p120, ch120, tc120 = _load("120m", 400)
    pa_120 = {(pf, ps, sd): r138.compute_pair_terminal_arrays(ch120, pf, ps, sd) for pf, ps in ((5, 10), (10, 20), (20, 35)) for sd in (1, -1)}

    # Locate Nov 10 20:00 120m bar open time
    target_120_idx = None
    for idx, b in enumerate(b120):
        if fmt_ts(int(b["time"])) == "2026-11-10 20:00":
            target_120_idx = idx
            break

    wob_ev = [(target_120_idx, -1, 2)] if target_120_idx is not None else []
    out: Dict[str, Any] = {
        "nov10_2000_120m_found": target_120_idx is not None,
        "wobble_close_ts": fmt_ts(int(tc120[target_120_idx])) if target_120_idx is not None else None,
        "same_120m_r1": [],
        "sub_30m_gear": [],
        "sub_30m_subv": [],
        "sub_15m_gear": [],
        "oi_30m_short_cands_after_nov10": [],
    }
    if target_120_idx is None:
        return out

    T_w = int(tc120[target_120_idx])
    # Same-120m R1_SlowS
    for rsg in r139.scan_slow_s_reentry_candidates(p120, ch120, b120, pa_120, "120m", sym, sym, "oil", tick, wob_ev, mode="R1_SlowS"):
        jr = int(rsg["entry_idx"])
        out["same_120m_r1"].append({
            "open_dt": fmt_ts(int(b120[jr]["time"])),
            "close_dt": fmt_ts(int(tc120[jr])),
            "entry_p": float(rsg["entry_p"]),
            "sl_p": float(rsg["sl_p"]),
            "stop_pts": round(abs(float(rsg["entry_p"]) - float(rsg["sl_p"])), 1),
        })

    for sub_tf in ("30m", "15m"):
        bs, ps, chs, tcs = _load(sub_tf, 1200)
        pas = {sd: r138.compute_pair_terminal_arrays(chs, 10, 20, sd) for sd in (1, -1)}
        cands = _collect_subchart_cands(ps, chs, bs, sub_tf, sym, sym, "oil", tick)
        if sub_tf == "30m":
            for cand in cands["Gear"][-1]:
                jr = int(cand["entry_idx"])
                if int(tcs[jr]) <= T_w:
                    continue
                idx120 = int(np.searchsorted(tc120, int(tcs[jr]), side="right")) - 1
                out["oi_30m_short_cands_after_nov10"].append({
                    "close_dt": fmt_ts(int(tcs[jr])),
                    "entry_p": round(float(cand["entry_p"]), 1),
                    "stop_pts": round(float(cand["stop_dist"]), 1),
                    "120m_g20_35": round(float(pa_120[(20, 35, -1)]["g"][idx120]), 2),
                    "120m_vs35": round(float(pa_120[(20, 35, -1)]["vs"][idx120]), 3),
                    "sub_char1": bool(pas[-1]["char1"][jr]),
                })
        kinds = ("Gear", "SubV") if sub_tf == "30m" else ("Gear",)
        for kd in kinds:
            hits = scan_120m_to_subtf_reentries(
                wobble_events_120=wob_ev, tc_120=tc120, ch_120=ch120, prep_120=p120, pa_120=pa_120,
                sub_tf=sub_tf, sub_cands_by_side=cands[kd], tc_sub=tcs, ch_sub=chs, pa_sub_10_20=pas, tick=tick, sub_pair_label=f"SubReentry:{sub_tf}",
            )
            lst = []
            for h in hits:
                jr = int(h["entry_idx"])
                ex = r128.sim_xch3_stepbe_causal(chs, jr, len(bs) - 1, -1, float(h["sl_p"]), float(h["risk"]), cinfo, tcs, step_be=True)
                lst.append({
                    "open_dt": fmt_ts(int(bs[jr]["time"])),
                    "close_dt": fmt_ts(int(tcs[jr])),
                    "entry_p": round(float(h["entry_p"]), 1),
                    "sl_p": round(float(h["sl_p"]), 1),
                    "stop_pts": round(abs(float(h["entry_p"]) - float(h["sl_p"])), 1),
                    "mfe_r": round(float(ex["mfe_r"]), 2),
                    "net_2t_r": round(float(ex["net_2t_r"]), 2),
                    "exit_reason": ex["exit_reason"],
                })
            out[f"sub_{sub_tf}_{kd.lower()}"] = lst
    return out


def run_self_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify causal truncation (0 diff) and mirror symmetry (0 diff) for scan_120m_to_subtf_reentries."""
    sym = "KQ.i@CZCE.OI"
    cinfo = cost_table["CZCE.OI"]
    tick = float(cinfo["tick"])

    def _load(tf: str, limit: int) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], np.ndarray]:
        raw = sorted(core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-limit:]
        off = r123.TF_CLOSE_OFFSET[tf]
        tc = np.array([int(b["time"]) + off for b in raw], dtype=np.int64)
        prep = core.prepare_series(raw, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch = _prepare_ch_all(raw, prep)
        return raw, prep, ch, tc

    b120, p120, ch120, tc120 = _load("120m", 400)
    b30, p30, ch30, tc30 = _load("30m", 1600)
    pa120_full = {(pf, ps, sd): r138.compute_pair_terminal_arrays(ch120, pf, ps, sd) for pf, ps in ((5, 10), (10, 20), (20, 35)) for sd in (1, -1)}
    pa30_full = {sd: r138.compute_pair_terminal_arrays(ch30, 10, 20, sd) for sd in (1, -1)}
    cands30 = _collect_subchart_cands(p30, ch30, b30, "30m", sym, sym, "oil", tick)
    wob_full = {
        sd: [(j, sd, 2) for j in range(100, len(b120) - 2) if bool(pa120_full[(10, 20, sd)]["char1"][j])]
        for sd in (1, -1)
    }
    full_hits = {
        sd: {
            int(tc30[x["entry_idx"]]): (int(x["entry_idx"]), round(float(x["sl_p"]), 6))
            for x in scan_120m_to_subtf_reentries(
                wobble_events_120=wob_full[sd], tc_120=tc120, ch_120=ch120, prep_120=p120, pa_120=pa120_full,
                sub_tf="30m", sub_cands_by_side=cands30["Gear"], tc_sub=tc30, ch_sub=ch30, pa_sub_10_20=pa30_full,
                tick=tick, sub_pair_label="SubReentry:30m",
            )
        }
        for sd in (1, -1)
    }

    # Causal truncation check across 30 timestamps
    rng = np.random.default_rng(140)
    ks_ts = sorted(int(tc30[k]) for k in rng.choice(np.arange(600, len(b30) - 20), size=30, replace=False))
    trunc_diffs = 0
    for cut_ts in ks_ts:
        s120 = [b for b, t in zip(b120, tc120) if int(t) <= cut_ts]
        s30 = [b for b, t in zip(b30, tc30) if int(t) <= cut_ts]
        tc120_t = np.array([int(b["time"]) + r123.TF_CLOSE_OFFSET["120m"] for b in s120], dtype=np.int64)
        tc30_t = np.array([int(b["time"]) + r123.TF_CLOSE_OFFSET["30m"] for b in s30], dtype=np.int64)
        p120_t = core.prepare_series(s120, include_long_mas=True)
        core.ensure_long_mas(p120_t, (50, 120, 168, 300, 600))
        ch120_t = _prepare_ch_all(s120, p120_t)
        p30_t = core.prepare_series(s30, include_long_mas=True)
        core.ensure_long_mas(p30_t, (50, 120, 168, 300, 600))
        ch30_t = _prepare_ch_all(s30, p30_t)
        pa120_t = {(pf, ps, sd): r138.compute_pair_terminal_arrays(ch120_t, pf, ps, sd) for pf, ps in ((5, 10), (10, 20), (20, 35)) for sd in (1, -1)}
        pa30_t = {sd: r138.compute_pair_terminal_arrays(ch30_t, 10, 20, sd) for sd in (1, -1)}
        c30_t = _collect_subchart_cands(p30_t, ch30_t, s30, "30m", sym, sym, "oil", tick)
        for sd in (1, -1):
            wob_t = [(j, sd, 2) for j in range(100, len(s120)) if bool(pa120_t[(10, 20, sd)]["char1"][j])]
            # Drop the incomplete final bar check (scan operates up to completed bars)
            h_t = {
                int(tc30_t[x["entry_idx"]]): (int(x["entry_idx"]), round(float(x["sl_p"]), 6))
                for x in scan_120m_to_subtf_reentries(
                    wobble_events_120=wob_t, tc_120=tc120_t, ch_120=ch120_t, prep_120=p120_t, pa_120=pa120_t,
                    sub_tf="30m", sub_cands_by_side=c30_t["Gear"], tc_sub=tc30_t, ch_sub=ch30_t, pa_sub_10_20=pa30_t,
                    tick=tick, sub_pair_label="SubReentry:30m",
                )
            }
            exp_t = {t: v for t, v in full_hits[sd].items() if t <= cut_ts}
            if h_t != exp_t:
                trunc_diffs += 1

    # Mirror symmetry check
    mir_120 = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])} for b in b120]
    mir_30 = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])} for b in b30]
    pm120 = core.prepare_series(mir_120, include_long_mas=True); core.ensure_long_mas(pm120, (50, 120, 168, 300, 600))
    chm120 = _prepare_ch_all(mir_120, pm120)
    pm30 = core.prepare_series(mir_30, include_long_mas=True); core.ensure_long_mas(pm30, (50, 120, 168, 300, 600))
    chm30 = _prepare_ch_all(mir_30, pm30)
    pam120 = {(pf, ps, sd): r138.compute_pair_terminal_arrays(chm120, pf, ps, sd) for pf, ps in ((5, 10), (10, 20), (20, 35)) for sd in (1, -1)}
    pam30 = {sd: r138.compute_pair_terminal_arrays(chm30, 10, 20, sd) for sd in (1, -1)}
    cm30 = _collect_subchart_cands(pm30, chm30, mir_30, "30m", sym, sym, "oil", tick)
    sym_diffs = 0
    for sd in (1, -1):
        wob_m = [(j, -sd, 2) for j in range(100, len(b120) - 2) if bool(pam120[(10, 20, -sd)]["char1"][j])]
        hm = {
            int(tc30[x["entry_idx"]]): int(x["entry_idx"])
            for x in scan_120m_to_subtf_reentries(
                wobble_events_120=wob_m, tc_120=tc120, ch_120=chm120, prep_120=pm120, pa_120=pam120,
                sub_tf="30m", sub_cands_by_side=cm30["Gear"], tc_sub=tc30, ch_sub=chm30, pa_sub_10_20=pam30,
                tick=tick, sub_pair_label="SubReentry:30m",
            )
        }
        ho = {t: v[0] for t, v in full_hits[sd].items()}
        if ho != hm:
            sym_diffs += 1

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Run 140 self-check FAILED: trunc={trunc_diffs}, sym={sym_diffs}")

    return {"truncation_points": len(ks_ts), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "passed": True}


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    oi = res["oi_case_replay"]
    lines = [
        "# Run 140 探索报告：超短双主力末端摇摆 S 重接（方向 1）+ `120m` 下钻 `30m/15m` 跨周期接回（方向 2）",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha256']}` · **耗时**：`{res['elapsed_sec']:.1f}s`",
        f"- **因果与对称自检 (`PASS`)**：`120m -> 30m` 跨级状态机 `{sc['truncation_points']}` 点截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}`",
        "",
        "## 1. 方向 1：超短双主力（`ZP-5m10m_LC6` & `NR-P1_B3B_LC6` · `LowCost6`）单变量消融与重接",
        "| 策略 · 变体 | 笔数 | `D-57` 年化 (`均R`) | `2t` 年化 (`SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / 盈亏比 | `PF` | `Pre25` / `Des25-26` | 前向 `11-09` (`N/2tR`) |",
        "| :--- | ---: | :---: | :---: | ---: | ---: | :---: | ---: | :---: | :---: |",
    ]
    for k, md in res["part1_intraday"].items():
        sf = md["Full"]
        if sf.get("n_trades", 0) == 0:
            continue
        n57, n2t = sf["net_d57"], sf["net2t"]
        p25 = md["Pre2025"].get("net_d57", {}).get("ann_ret_pct")
        d25 = md["Design_2025_2026"].get("net_d57", {}).get("ann_ret_pct")
        p_s = f"{p25:+.1f}%" if p25 is not None else "—"
        d_s = f"{d25:+.1f}%" if d25 is not None else "—"
        lines.append(
            f"| `{k}` | `{sf['n_trades']}` | **`{n57['ann_ret_pct']:+.2f}%`** (`{n57['avg_r']:+.3f}`) | "
            f"`{n2t['ann_ret_pct']:+.2f}%` (`{n2t['sum_r']:+.1f}R`) | `{n57['max_dd_pct']:.1f}%` | "
            f"**`{n57['eq15_ann_pct']:+.2f}%`** | `{n57['win_rate_pct']:.1f}% / {n57['payoff_ratio']:.2f}` | "
            f"`{n57['profit_factor']:.2f}` | `{p_s}` / `{d_s}` | `{md['fwd_n']} / {md['fwd_sum_2t_r']:+.2f}R` |"
        )

    lines.extend([
        "",
        "## 2. 方向 2：`120m` 末端摇摆后下钻 `30m / 15m` 跨周期 S 重接（全 15 品种）",
        "| 策略 · 变体 | 笔数 | `D-57` 年化 (`均R`) | `2t` 年化 (`SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / 盈亏比 | `PF` | `Pre25` / `Des25-26` | 前向 `11-09` (`N/2tR`) |",
        "| :--- | ---: | :---: | :---: | ---: | ---: | :---: | ---: | :---: | :---: |",
    ])
    for k, md in res["part2_120m_subtf"].items():
        sf = md["Full"]
        if sf.get("n_trades", 0) == 0:
            continue
        n57, n2t = sf["net_d57"], sf["net2t"]
        p25 = md["Pre2025"].get("net_d57", {}).get("ann_ret_pct")
        d25 = md["Design_2025_2026"].get("net_d57", {}).get("ann_ret_pct")
        p_s = f"{p25:+.1f}%" if p25 is not None else "—"
        d_s = f"{d25:+.1f}%" if d25 is not None else "—"
        lines.append(
            f"| `{k}` | `{sf['n_trades']}` | **`{n57['ann_ret_pct']:+.2f}%`** (`{n57['avg_r']:+.3f}`) | "
            f"`{n2t['ann_ret_pct']:+.2f}%` (`{n2t['sum_r']:+.1f}R`) | `{n57['max_dd_pct']:.1f}%` | "
            f"**`{n57['eq15_ann_pct']:+.2f}%`** | `{n57['win_rate_pct']:.1f}% / {n57['payoff_ratio']:.2f}` | "
            f"`{n57['profit_factor']:.2f}` | `{p_s}` / `{d_s}` | `{md['fwd_n']} / {md['fwd_sum_2t_r']:+.2f}R` |"
        )

    lines.extend([
        "",
        "## 3. 独立二次接回单盈利能力对照（`Reentry-Only`）",
        "| 重接来源事件集 | 笔数 | `D-57 SumR` (`均R`) | `2t SumR` (`均R`) | 胜率 | 平均延迟(分) |",
        "| :--- | ---: | :---: | :---: | ---: | ---: |",
    ])
    for k, s in res["reentry_standalone"].items():
        lines.append(
            f"| `{k}` | `{s['count']}` | `{s['sum_d57_r']:+.1f}R ({s['mean_d57_r']:+.3f})` | "
            f"`{s['sum_2t_r']:+.1f}R ({s['mean_2t_r']:+.3f})` | `{s['win_rate_pct']:.1f}%` | `{s.get('mean_delay_min', '—')}` |"
        )

    lines.extend([
        "",
        f"## 4. `KQ.i@CZCE.OI` `2026-11-10 20:00` 末端摇摆后至 `11-18` 实盘下钻复盘",
        f"- 触发基准 (`120m` 收盘): `{oi['wobble_close_ts']}`",
        f"- 同周期 `120m R1_SlowS`: `{oi['same_120m_r1']}`",
        f"- 下钻 `30m Gear`: `{oi['sub_30m_gear']}`",
        f"- 下钻 `30m SubV`: `{oi['sub_30m_subv']}`",
        f"- 下钻 `15m Gear`: `{oi['sub_15m_gear']}`",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()
    sc = run_self_checks(cost_table)
    print(f"[Run 140] Self-check PASS: {sc}")
    oi_case = verify_oi_120m_to_subtf_case(cost_table)
    print(f"[Run 140] OI 120m->subTF case: {json.dumps(oi_case, ensure_ascii=False)}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_outs = pool.map(process_symbol_worker, tasks)

    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    all_re: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in worker_outs:
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)
        for k, lst in w["reentry_only"].items():
            all_re[k].extend(lst)

    p1_keys = [
        "ZP_Base", "ZP_E1_Skip510", "ZP_E1_SkipChar1", "ZP_E1_Plus_R1_SlowSReentry",
        "ZP_E1_Plus_R2_BufferReset", "ZP_X1d_Band15_30R", "ZP_Comb_E1_R1_X1d",
        "NR_Base", "NR_E1_Skip510", "NR_E1_SkipChar1", "NR_E1_Plus_R1_SlowSReentry",
        "NR_E1_Plus_R2_BufferReset", "NR_X1d_Band15_30R", "NR_Comb_E1_R1_X1d",
    ]
    p2_keys = [
        "PG120_Base", "PG120_E1_SkipChar1", "PG120_E1_Plus_Same120m_R1",
        "PG120_E1_Plus_Sub30m_Gear", "PG120_E1_Plus_Sub30m_SubV",
        "PG120_E1_Plus_Sub15m_Gear", "PG120_Comb_E1_X1a_Sub30m_Gear",
    ]

    zp_t0 = min(int(t["entry_close_ts"]) for t in all_pools["ZP_Base"])
    nr_t0 = min(int(t["entry_close_ts"]) for t in all_pools["NR_Base"])
    pg_t0 = min(int(t["entry_close_ts"]) for t in all_pools["PG120_Base"])

    part1_intraday: Dict[str, Any] = {}
    for k in p1_keys:
        bt0 = zp_t0 if k.startswith("ZP_") else nr_t0
        part1_intraday[k] = _eval_pack(all_pools.get(k, []), bt0)

    part2_120m_subtf: Dict[str, Any] = {}
    for k in p2_keys:
        part2_120m_subtf[k] = _eval_pack(all_pools.get(k, []), pg_t0)
        # Also evaluate Tiered+W25 variant cleanly
        tiered_raw = []
        for t in all_pools.get(k, []):
            if not t.get("w25_ok"):
                continue
            w = TIER_WEIGHTS.get(int(t["tier"]), 1.0)
            tc = dict(t)
            tc["gross_r"] = float(t["gross_r"]) * w
            tc["net_2t_r"] = float(t["net_2t_r"]) * w
            tc["net_d57_r"] = float(t["net_d57_r"]) * w
            tiered_raw.append(tc)
        part2_120m_subtf[f"{k}_TieredW25"] = _eval_pack(tiered_raw, pg_t0)

    reentry_standalone: Dict[str, Any] = {}
    for rk in sorted(all_re.keys()):
        lst = all_re[rk]
        if not lst:
            continue
        v57 = [float(x["net_d57_r"]) for x in lst]
        v2t = [float(x["net_2t_r"]) for x in lst]
        delays = [int(x["delay_minutes"]) for x in lst if "delay_minutes" in x]
        reentry_standalone[rk] = {
            "count": len(lst),
            "sum_d57_r": round(float(np.sum(v57)), 2),
            "mean_d57_r": round(float(np.mean(v57)), 4),
            "sum_2t_r": round(float(np.sum(v2t)), 2),
            "mean_2t_r": round(float(np.mean(v2t)), 4),
            "win_rate_pct": round(float(np.mean([x > 0 for x in v57]) * 100.0), 1),
            "mean_delay_min": round(float(np.mean(delays)), 1) if delays else None,
        }

    res = {
        "run": 140,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 2),
        "self_checks": sc,
        "oi_case_replay": oi_case,
        "part1_intraday": part1_intraday,
        "part2_120m_subtf": part2_120m_subtf,
        "reentry_standalone": reentry_standalone,
    }
    out_json = RUN_DIR / "results_run140.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")
    print(f"[Run 140] Completed in {res['elapsed_sec']:.1f}s -> {out_json.name} & {out_md.name}")


if __name__ == "__main__":
    main()
