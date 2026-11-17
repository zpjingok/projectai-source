#!/usr/bin/env python3
"""
Run 129 (Explore):
  1. Retro-Fit Orthogonal Matrix on Legacy High-Performing Strategies:
       Base Entries: P-G10m (10m 3-gear), P-G120 (120m 3-gear), M-Chan_Turn (30m~1d), M-Fan_Onset (30m~1d)
       10 Slot C x Slot D combinations each:
         - C0 | D0_X0, C0 | D1_Wait3R, C0 | D2_StepBE
         - C1_W25 | D1_Wait3R, C1_W25 | D2_StepBE
         - C2_Tiered | D1_Wait3R, C2_Tiered | D2_StepBE
         - C1_W25+C2_Tiered | D1_Wait3R, C1_W25+C2_Tiered | D2_StepBE
         - C1_W25+Gate2to4 | D2_StepBE (tier >= 2 only)
  2. P-G10m Forward OOS (2026-11-09 ~ 2026-11-17 08:00) Trade-by-Trade MFE >= 1.4R/2.0R Recovery Audit.
  3. Cross-Run Pareto Frontier Leaderboard (Run 123 + Run 128 + Run 129) & standalone_strategies_d65
     for P-G10m_StepBE_W25 and P-G120_Tiered.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"

for p in (PROJECT_ROOT, LIVE_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r128.CUTOFF_STR
CUTOFF_TS = r128.CUTOFF_TS
SPLIT_2025_TS = r128.SPLIT_2025_TS
FORWARD_FREEZE_TS = ssl.FORWARD_FREEZE_TS
LOAD_TFS: Tuple[str, ...] = ("10m", "30m", "60m", "120m", "240m", "1d")
TIER_WEIGHTS: Dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}

for _idx_tf, _nm_tf in enumerate(("1d", "240m", "120m", "60m", "30m", "15m", "10m")):
    core.QUALITY_PRIO[f"M1_Fan:{_nm_tf}"] = _idx_tf
    core.QUALITY_PRIO[f"M2_Chan:{_nm_tf}"] = _idx_tf
core.QUALITY_PRIO["Single:120m"] = 0
core.QUALITY_PRIO["Single:10m"] = 0


def run_self_checks() -> Dict[str, Any]:
    """Verify causal truncation (0 diff) and mirror symmetry (0 diff) for _scan_single_chart_gear & _scan_m2_chan_turn_live."""
    bars = sorted(core.load_bars("KQ.i@DCE.p", "60m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-750:]
    tick = core.get_symbol_tick("KQ.i@DCE.p")
    sec = core.get_symbol_sector("KQ.i@DCE.p")
    prep_full = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep_full, (50, 120, 168, 300, 600))
    ch_full = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch_full, periods=r125.EXTRA_SPINE_MAS)
    for p_l in (120, 168, 300):
        ch_full["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep_full["M"][p_l]], dtype=float)

    g_full = {
        (int(s["entry_idx"]), int(s["side"]))
        for s in ssl._scan_single_chart_gear(prep_full, bars, "60m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)
    }
    m2_full = {
        (int(s["entry_idx"]), int(s["side"]))
        for s in ssl._scan_m2_chan_turn_live(prep_full, bars, "60m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)
    }

    rng = np.random.default_rng(129)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars) - 10), size=50, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        p_t = core.prepare_series(sub, include_long_mas=True)
        core.ensure_long_mas(p_t, (50, 120, 168, 300, 600))
        ch_t = r123.prepare_chart_arrays(sub)
        r124.ensure_extra_mas(ch_t, periods=r125.EXTRA_SPINE_MAS)
        for p_l in (120, 168, 300):
            ch_t["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in p_t["M"][p_l]], dtype=float)

        g_t = {(int(s["entry_idx"]), int(s["side"])) for s in ssl._scan_single_chart_gear(p_t, sub, "60m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)}
        if {(x, s) for (x, s) in g_full if x <= k} != g_t:
            trunc_diffs += 1
        m2_t = {(int(s["entry_idx"]), int(s["side"])) for s in ssl._scan_m2_chan_turn_live(p_t, sub, "60m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)}
        if {(x, s) for (x, s) in m2_full if x <= k} != m2_t:
            trunc_diffs += 1
        if r125.classify_tier_1to4(ch_t, k, 1) != r125.classify_tier_1to4(ch_full, k, 1):
            trunc_diffs += 1

    # Symmetry check on mirrored series
    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    p_m = core.prepare_series(mir, include_long_mas=True)
    core.ensure_long_mas(p_m, (50, 120, 168, 300, 600))
    g_mir = {(int(s["entry_idx"]), -int(s["side"])) for s in ssl._scan_single_chart_gear(p_m, mir, "60m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)}
    m2_mir = {(int(s["entry_idx"]), -int(s["side"])) for s in ssl._scan_m2_chan_turn_live(p_m, mir, "60m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)}
    sym_diffs = len(g_full ^ g_mir) + len(m2_full ^ m2_mir)

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "passed": True}


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    sec = core.get_symbol_sector(sym)
    name = core.NAME_MAP.get(sym, root)

    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    pg10m_fwd_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_spans: Dict[str, Tuple[int, int]] = {}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        times_c = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        tf_spans[tf] = (int(times_c[min(65, len(bars) - 1)]), int(times_c[-1]))
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch = r123.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
        for p_l in (120, 168, 300):
            ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
        n = len(bars)

        # Simulate cached outcomes per (j_e, side, mode) within this symbol & TF
        sim_cache: Dict[Tuple[int, int, str, float, float], Dict[str, Any]] = {}

        def _get_sim(j_e: int, side: int, sl_p: float, risk: float, stop_dist: float, mode: str) -> Dict[str, Any]:
            ck = (j_e, side, mode, round(sl_p, 8), round(risk, 8))
            v = sim_cache.get(ck)
            if v is None:
                if mode == "D0_X0":
                    v = r124.simulate_x0_record(prep, bars, j_e, side, risk, cost_info, times_c, stop_dist / tick)
                elif mode == "D1_Wait3R":
                    v = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, times_c, step_be=False)
                elif mode == "D2_StepBE":
                    v = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, times_c, step_be=True)
                else:
                    raise ValueError(mode)
                sim_cache[ck] = v
            return v

        def _record_signal_variants(base_key: str, sigs: List[Dict[str, Any]], pair_override: Optional[str] = None) -> None:
            for sg in sigs:
                if sg.get("river_state") == "counter_river_headwind":
                    continue
                j_e = int(sg["entry_idx"])
                if j_e >= n - 1:
                    continue
                side = int(sg["side"])
                sl_p = float(sg["sl_p"])
                risk = float(sg["risk"])
                stop_dist = abs(float(sg["entry_p"]) - sl_p)
                if base_key == "P-G10m" and (risk / tick + 1e-9 < 14.0):
                    continue
                atr_j = float(ch["atr_eff"][j_e])
                w25_ok = atr_j > 0.0 and stop_dist <= 2.5 * atr_j
                tier, _ = r125.classify_tier_1to4(ch, j_e, side)
                pl = pair_override or str(sg.get("pair") or f"Single:{tf}")
                base_rec = {
                    "sym": sym,
                    "symbol": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": pl,
                    "side": side,
                    "j": j_e,
                    "entry_close_ts": int(times_c[j_e]),
                    "tier": int(tier),
                    "w25_ok": bool(w25_ok),
                    "entry_time": sg.get("entry_time", ""),
                }
                ex_d0 = _get_sim(j_e, side, sl_p, risk, stop_dist, "D0_X0")
                ex_d1 = _get_sim(j_e, side, sl_p, risk, stop_dist, "D1_Wait3R")
                ex_d2 = _get_sim(j_e, side, sl_p, risk, stop_dist, "D2_StepBE")

                r0 = {**base_rec, **ex_d0}
                r1 = {**base_rec, **ex_d1}
                r2 = {**base_rec, **ex_d2}
                out[f"{base_key} | C0 | D0_X0"].append(r0)
                out[f"{base_key} | C0 | D1_Wait3R"].append(r1)
                out[f"{base_key} | C0 | D2_StepBE"].append(r2)
                if w25_ok:
                    out[f"{base_key} | C1_W25 | D1_Wait3R"].append(r1)
                    out[f"{base_key} | C1_W25 | D2_StepBE"].append(r2)
                    if tier >= 2:
                        out[f"{base_key} | C1_W25+Gate2to4 | D2_StepBE"].append(r2)

                if base_key == "P-G10m" and int(times_c[j_e]) >= FORWARD_FREEZE_TS:
                    pg10m_fwd_raw["D0_X0"].append(r0)
                    pg10m_fwd_raw["D1_Wait3R"].append(r1)
                    pg10m_fwd_raw["D2_StepBE"].append(r2)
                    if w25_ok:
                        pg10m_fwd_raw["C1_W25+D2_StepBE"].append(r2)

        if tf in ("120m", "10m"):
            sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, name, sec, tick, min_sig_idx=65)
            _record_signal_variants("P-G120" if tf == "120m" else "P-G10m", sg_sigs)

        if tf in ("30m", "60m", "120m", "240m", "1d"):
            m1_sigs = ssl._scan_m1_fan_onset_live(prep, bars, tf, sym, name, sec, tick, min_sig_idx=65)
            m2_sigs = ssl._scan_m2_chan_turn_live(prep, bars, tf, sym, name, sec, tick, min_sig_idx=65)
            _record_signal_variants("M-Fan_Onset", m1_sigs)
            _record_signal_variants("M-Chan_Turn", m2_sigs)

    return {
        "root": root,
        "out": dict(out),
        "pg10m_fwd_raw": dict(pg10m_fwd_raw),
        "tf_spans": tf_spans,
    }


def _strip_vals(stat: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(stat)
    for rk in ("net2t", "net_d57"):
        if isinstance(out.get(rk), dict) and "vals" in out[rk]:
            sub = dict(out[rk])
            sub.pop("vals", None)
            out[rk] = sub
    return out


def _eval_split(trades: Sequence[Dict[str, Any]], t_a: int, t_b: int) -> Dict[str, Any]:
    ev = r123.evaluate_standalone_account(list(trades), t_a, t_b)
    return _strip_vals(ev) if ev.get("n_trades", 0) > 0 else {"n_trades": 0}


def _audit_pg10m_forward(fwd_raw: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Run K=1 per symbol and audit MFE>=1.4R/2.0R reversals on P-G10m >= 2026-11-09."""
    audit: Dict[str, Any] = {}
    for v_name in ("D0_X0", "D1_Wait3R", "D2_StepBE", "C1_W25+D2_StepBE"):
        sub = sorted(fwd_raw.get(v_name, []), key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), int(t["side"])))
        acc, _ = core.filter_risk_budget_portfolio(sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
        wins = [t for t in acc if float(t["net_2t_r"]) > 0]
        losses = [t for t in acc if float(t["net_2t_r"]) <= 0]
        rev14 = [t for t in losses if float(t.get("mfe_r", 0.0)) >= 1.4]
        rev20 = [t for t in losses if float(t.get("mfe_r", 0.0)) >= 2.0]
        audit[v_name] = {
            "n_trades": len(acc),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": round(len(wins) / len(acc) * 100.0, 1) if acc else 0.0,
            "sum_net2t_r": round(sum(float(t["net_2t_r"]) for t in acc), 2),
            "sum_d57_r": round(sum(float(t["net_d57_r"]) for t in acc), 2),
            "rev_ge_14r_count": len(rev14),
            "rev_ge_14r_sum_2t_r": round(sum(float(t["net_2t_r"]) for t in rev14), 2),
            "rev_ge_20r_count": len(rev20),
            "rev_ge_20r_sum_2t_r": round(sum(float(t["net_2t_r"]) for t in rev20), 2),
        }
    return audit


def _build_pareto_frontier(matrix1: Dict[str, Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Assemble cross-run Pareto leaderboard combining Run 123, Run 128, and Run 129 under unified D-65 ruler."""
    entries: List[Dict[str, Any]] = []

    def _add(source_run: str, label: str, full_stat: Dict[str, Any], family: str) -> None:
        if not full_stat or full_stat.get("n_trades", 0) < 30:
            return
        d57 = full_stat["net_d57"]
        n2t = full_stat["net2t"]
        entries.append({
            "source_run": source_run,
            "family": family,
            "name": label,
            "n_trades": int(full_stat["n_trades"]),
            "span_years": float(full_stat["span_years"]),
            "ann_d57_pct": float(d57["ann_ret_pct"]),
            "ann_2t_pct": float(n2t["ann_ret_pct"]),
            "max_dd_pct": float(d57["max_dd_pct"]),
            "eq15_ann_pct": float(d57["eq15_ann_pct"]),
            "win_rate_pct": float(d57["win_rate_pct"]),
            "payoff_ratio": float(d57["payoff_ratio"]),
            "pf": float(d57["profit_factor"]),
        })

    # Run 123 reference entries (excluding overlapping PG120/PG10m/Run48 duplicates covered below)
    r123_path = RUN123_DIR / "results_run123.json"
    if r123_path.is_file():
        r123_lb = json.loads(r123_path.read_text(encoding="utf-8")).get("part2_leaderboard") or {}
        for rk in ("S_E2_2L3L_30m1d", "S_Run121_B1_10m30m_XCH3"):
            if rk in r123_lb:
                _add("Run123", rk, r123_lb[rk].get("Full", {}), "S-Trend")

    # Run 128 reference entries
    r128_path = RUN128_DIR / "results_run128.json"
    if r128_path.is_file():
        r128_lb = json.loads(r128_path.read_text(encoding="utf-8")).get("standalone_strategies_d65") or {}
        for rk in ("F-SB1_StepBE", "S-B1_StepBE_W25", "U3-Wave_Tiered", "Run48_X0", "Run48_Wait3R", "Run48_StepBE"):
            if rk in r128_lb:
                _add("Run128", rk, r128_lb[rk].get("Full", {}), rk.split("_")[0].split("-")[0])

    # All 40 Matrix 1 entries from Run 129
    for mk, splits in matrix1.items():
        _add("Run129", mk, splits.get("Full", {}), mk.split(" | ")[0])

    by_ann = sorted(entries, key=lambda x: (-x["ann_d57_pct"], -x["eq15_ann_pct"]))
    by_eq15 = sorted(entries, key=lambda x: (-x["eq15_ann_pct"], -x["ann_d57_pct"]))
    by_lowdd = sorted([e for e in entries if e["max_dd_pct"] <= 26.0], key=lambda x: (-x["ann_d57_pct"], x["max_dd_pct"]))
    return {
        "top_attack_ann_d57": by_ann[:12],
        "top_robust_eq15dd": by_eq15[:12],
        "top_low_dd_under_26pct": by_lowdd[:10],
    }


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    lines: List[str] = [
        "# Run 129（探索轮）：存量高收益老策略换装新积木全矩阵 · 前向归因 · 全库帕累托前沿",
        "",
        f"- **数据截点**：`{res['cutoff_str']}`（`{res['elapsed_sec']:.1f}s` · 脚本 SHA256 `{res['script_sha256']}`）",
        f"- **自检验证**：因果截断 `{sc['truncation_points']}` 点差异=`{sc['truncation_diffs']}` · 镜像对称差异=`{sc['symmetry_diffs']}` → **PASS**",
        "- **统一账户口径（D-65）**：`1,000,000` RMB · 基准 `1R = 0.5% = 5,000` RMB · 同流同品种 `K=1` · 统一单利年化 `ann_ret_pct`。",
        "",
        "## 1. Matrix 1 — 存量四大基础策略 × 10 种新积木正交替换（Full & `Pre2025 / Design25-26`）",
        "| 策略 × 积木方案 (`Base | Slot C | Slot D`) | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | `D-57` 总 R | 最大回撤 | `等15%DD` 年化 | 胜率 / 盈亏比 | PF | `Pre2025` / `Design25-26` (`D-57`) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | :--- |",
    ]
    m1 = res["matrix1_retro_fit"]
    for base_name in ("P-G10m", "P-G120", "M-Chan_Turn", "M-Fan_Onset"):
        variants = (
            "C0 | D0_X0", "C0 | D1_Wait3R", "C0 | D2_StepBE",
            "C1_W25 | D1_Wait3R", "C1_W25 | D2_StepBE",
            "C2_Tiered | D1_Wait3R", "C2_Tiered | D2_StepBE",
            "C1_W25+C2_Tiered | D1_Wait3R", "C1_W25+C2_Tiered | D2_StepBE",
            "C1_W25+Gate2to4 | D2_StepBE",
        )
        for v_lbl in variants:
            key = f"{base_name} | {v_lbl}"
            sp_f = m1.get(key, {}).get("Full", {})
            if not sp_f or sp_f.get("n_trades", 0) == 0:
                continue
            d57, n2t = sp_f["net_d57"], sp_f["net2t"]
            sp_p = m1[key].get("Pre2025", {})
            sp_d = m1[key].get("Design_2025_2026", {})
            p_s = f"`{sp_p['net_d57']['ann_ret_pct']:+.2f}%`" if sp_p.get("n_trades") else "`—`"
            d_s = f"`{sp_d['net_d57']['ann_ret_pct']:+.2f}%`" if sp_d.get("n_trades") else "`—`"
            lines.append(
                f"| `{key}` | `{sp_f['n_trades']}` | `{sp_f['span_years']:.2f}y` | **`{d57['ann_ret_pct']:+.2f}%/y`** | "
                f"`{n2t['ann_ret_pct']:+.2f}%/y` | `{d57['sum_r']:+.1f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.2f}%/y` | "
                f"`{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | {p_s} / {d_s} |"
            )

    lines.extend([
        "",
        "## 2. Matrix 2 — `P-G10m` 前向（`>= 2026-11-09` 至 `11-17 08:00`）倒亏单与换装归因",
        "| 离场 / 过滤版本 | 前向笔数 | 胜率 | 扣 `2t` 净 R | `D-57` 净 R | 曾浮盈 `>=1.4R` 倒亏笔数 (`2t SumR`) | 曾浮盈 `>=2.0R` 倒亏笔数 (`2t SumR`) |",
        "| :--- | ---: | ---: | ---: | ---: | :---: | :---: |",
    ])
    for vn in ("D0_X0", "D1_Wait3R", "D2_StepBE", "C1_W25+D2_StepBE"):
        row = res["matrix2_pg10m_forward_audit"].get(vn, {})
        lines.append(
            f"| `{vn}` | `{row.get('n_trades', 0)}` | `{row.get('win_rate_pct', 0.0):.1f}%` | "
            f"`{row.get('sum_net2t_r', 0.0):+.2f}R` | `{row.get('sum_d57_r', 0.0):+.2f}R` | "
            f"`{row.get('rev_ge_14r_count', 0)}` (`{row.get('rev_ge_14r_sum_2t_r', 0.0):+.2f}R`) | "
            f"`{row.get('rev_ge_20r_count', 0)}` (`{row.get('rev_ge_20r_sum_2t_r', 0.0):+.2f}R`) |"
        )

    pf = res["matrix3_pareto_frontier"]
    for title, lst_key in (
        ("## 3. Matrix 3A — 全库进攻榜 Top 12（按 `D-57` 绝对年化排序 · 跨 Run 123/128/129）", "top_attack_ann_d57"),
        ("## 4. Matrix 3B — 全库稳健榜 Top 12（按 `等15%DD` 缩仓年化排序 · 跨 Run 123/128/129）", "top_robust_eq15dd"),
        ("## 5. Matrix 3C — 低回撤精英榜 Top 10（`最大回撤 <= 26.0%`）", "top_low_dd_under_26pct"),
    ):
        lines.extend([
            "",
            title,
            "| 排名 | 来源 | 策略 / 积木组合 | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` 年化 | 胜率 / 盈亏比 | PF |",
            "| ---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |",
        ])
        for idx_r, row in enumerate(pf[lst_key], 1):
            lines.append(
                f"| `{idx_r}` | `{row['source_run']}` | `{row['name']}` | `{row['n_trades']}` | `{row['span_years']:.2f}y` | "
                f"**`{row['ann_d57_pct']:+.2f}%/y`** | `{row['ann_2t_pct']:+.2f}%/y` | `{row['max_dd_pct']:.1f}%` | "
                f"**`{row['eq15_ann_pct']:+.2f}%/y`** | `{row['win_rate_pct']:.1f}% / {row['payoff_ratio']:.2f}` | `{row['pf']:.2f}` |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    sc = run_self_checks()
    print(f"[Run 129] Self-check PASS: {sc}")

    cost_table = r123.load_full_cost_table()
    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_outs = pool.map(process_symbol_worker, tasks)

    all_strats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    pg10m_fwd_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_start_min: Dict[str, int] = {}
    tf_end_max: Dict[str, int] = {}

    for w in worker_outs:
        for k, lst in w["out"].items():
            all_strats[k].extend(lst)
        for fk, flst in w["pg10m_fwd_raw"].items():
            pg10m_fwd_raw[fk].extend(flst)
        for tf, (ta, tb) in w["tf_spans"].items():
            tf_start_min[tf] = min(tf_start_min.get(tf, ta), ta)
            tf_end_max[tf] = max(tf_end_max.get(tf, tb), tb)

    # Apply C2_Tiered (0.5/0.8/1.1/1.4x) scaling cleanly onto all 4 base strategies
    bases = ("P-G10m", "P-G120", "M-Chan_Turn", "M-Fan_Onset")
    for bk in bases:
        all_strats[f"{bk} | C2_Tiered | D1_Wait3R"] = r125.scale_trades_by_tier(all_strats[f"{bk} | C0 | D1_Wait3R"], TIER_WEIGHTS)
        all_strats[f"{bk} | C2_Tiered | D2_StepBE"] = r125.scale_trades_by_tier(all_strats[f"{bk} | C0 | D2_StepBE"], TIER_WEIGHTS)
        all_strats[f"{bk} | C1_W25+C2_Tiered | D1_Wait3R"] = r125.scale_trades_by_tier(all_strats[f"{bk} | C1_W25 | D1_Wait3R"], TIER_WEIGHTS)
        all_strats[f"{bk} | C1_W25+C2_Tiered | D2_StepBE"] = r125.scale_trades_by_tier(all_strats[f"{bk} | C1_W25 | D2_StepBE"], TIER_WEIGHTS)

    matrix1_retro_fit: Dict[str, Dict[str, Any]] = {}
    for mk in sorted(all_strats.keys()):
        trs = all_strats[mk]
        if not trs:
            continue
        base_tf_start = min(int(t["entry_close_ts"]) for t in trs)
        t_end_eff = min(CUTOFF_TS, max(int(t["entry_close_ts"]) for t in trs))
        splits: Dict[str, Any] = {
            "Full": _eval_split(trs, base_tf_start, CUTOFF_TS),
            "Pre2025": _eval_split(trs, base_tf_start, SPLIT_2025_TS - 1) if base_tf_start < SPLIT_2025_TS else {"n_trades": 0},
            "Design_2025_2026": _eval_split(trs, max(base_tf_start, SPLIT_2025_TS), CUTOFF_TS),
        }
        splits["Post2025"] = splits["Design_2025_2026"]
        matrix1_retro_fit[mk] = splits

    pg10m_fwd_audit = _audit_pg10m_forward(pg10m_fwd_raw)
    pareto_frontier = _build_pareto_frontier(matrix1_retro_fit)

    # Export candidate standalone seats for shadow_strategy_ledger.py & live_monitor_bridge.py
    standalone_strategies_d65 = {
        "P-G10m_StepBE_W25": matrix1_retro_fit["P-G10m | C1_W25 | D2_StepBE"],
        "P-G120_Tiered": matrix1_retro_fit["P-G120 | C1_W25+C2_Tiered | D1_Wait3R"],
        "P-G120_Tiered_NoW25": matrix1_retro_fit["P-G120 | C2_Tiered | D1_Wait3R"],
        "M-Chan_StepBE_Tiered": matrix1_retro_fit["M-Chan_Turn | C1_W25+C2_Tiered | D2_StepBE"],
    }

    elapsed = time.time() - t0
    res = {
        "run": 129,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(elapsed, 2),
        "self_checks": sc,
        "matrix1_retro_fit": matrix1_retro_fit,
        "matrix2_pg10m_forward_audit": pg10m_fwd_audit,
        "matrix3_pareto_frontier": pareto_frontier,
        "standalone_strategies_d65": standalone_strategies_d65,
    }

    out_json = RUN_DIR / "results_run129.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")

    print(f"[Run 129] Completed in {elapsed:.1f}s -> {out_json.name} & {out_md.name}")
    for sk in ("P-G10m_StepBE_W25", "P-G120_Tiered", "P-G120_Tiered_NoW25", "M-Chan_StepBE_Tiered"):
        sf = standalone_strategies_d65[sk]["Full"]
        print(
            f"  {sk:22s}: n={sf['n_trades']:4d} span={sf['span_years']:.2f}y "
            f"D57={sf['net_d57']['ann_ret_pct']:+6.2f}%/y 2t={sf['net2t']['ann_ret_pct']:+6.2f}%/y "
            f"DD={sf['net_d57']['max_dd_pct']:5.1f}% Eq15={sf['net_d57']['eq15_ann_pct']:+6.2f}%/y"
        )


if __name__ == "__main__":
    main()
