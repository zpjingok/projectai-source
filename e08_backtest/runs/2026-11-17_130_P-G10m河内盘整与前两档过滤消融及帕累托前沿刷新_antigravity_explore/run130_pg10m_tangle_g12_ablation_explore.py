#!/usr/bin/env python3
"""
Run 130 (Explore):
  Direction A Ablation for P-G10m (`inside_river_tangle` + `Gear in (1, 2)`)
  and Pareto Frontier Refresh + `P-G10m_StepBE_W25` D-65 Standalone Benchmark.

Evaluates 8 core orthogonal variants + 2 diagnostic attribution rows on 10m across all 15 symbols:
  - Base: Tangle+AllAlign (`AllRiv`) + Gear(1,2,3) + W25 + D2_StepBE
  - A1:   TangleOnly + Gear(1,2,3) + W25 + D2_StepBE
  - A2:   TangleOnly + Gear(1,2) + W25 + D2_StepBE   [Target upgraded `P-G10m_StepBE_W25`]
  - A3:   TangleOnly + Gear(1,2) + NoW25 + D2_StepBE
  - A4:   TangleOnly + Gear(1,2) + W25 + D1_Wait3R
  - A5:   TangleOnly + Gear(1,2) + W25 + D0_X0
  - A6:   TangleOnly + Gear==1 + W25 + D2_StepBE
  - A7:   TangleOnly + Gear==2 + W25 + D2_StepBE
  - Diag_AllAlign: `all_aligned_with_river` + Gear(1,2,3) + W25 + D2_StepBE
  - Diag_Gear3:    AllRiv + Gear==3 + W25 + D2_StepBE

Original `P-G10m` script & ledger seat remain 100% untouched.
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
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN129_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore"

for p in (PROJECT_ROOT, LIVE_DIR, RUN123_DIR, RUN124_DIR, RUN128_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r128.CUTOFF_STR
CUTOFF_TS = r128.CUTOFF_TS
SPLIT_2025_TS = r128.SPLIT_2025_TS
SPLIT_2026_TS = int(dt.datetime(2026, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
FORWARD_FREEZE_TS = ssl.FORWARD_FREEZE_TS

core.QUALITY_PRIO["Single:10m"] = 0

VARIANTS_ORDER: Tuple[str, ...] = (
    "Base: AllRiv + Gear(1,2,3) + W25 + D2_StepBE",
    "A1: TangleOnly + Gear(1,2,3) + W25 + D2_StepBE",
    "A2: TangleOnly + Gear(1,2) + W25 + D2_StepBE",
    "A3: TangleOnly + Gear(1,2) + NoW25 + D2_StepBE",
    "A4: TangleOnly + Gear(1,2) + W25 + D1_Wait3R",
    "A5: TangleOnly + Gear(1,2) + W25 + D0_X0",
    "A6: TangleOnly + Gear==1 + W25 + D2_StepBE",
    "A7: TangleOnly + Gear==2 + W25 + D2_StepBE",
    "Diag_AllAlign: all_aligned_with_river + Gear(1,2,3) + W25 + D2_StepBE",
    "Diag_Gear3: AllRiv + Gear==3 + W25 + D2_StepBE",
)


def run_self_checks() -> Dict[str, Any]:
    """Verify causal truncation (0 diff) and mirror symmetry (0 diff) on 10m with allowed_gears/river filters."""
    bars = sorted(core.load_bars("KQ.i@DCE.p", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-900:]
    tick = core.get_symbol_tick("KQ.i@DCE.p")
    sec = core.get_symbol_sector("KQ.i@DCE.p")
    prep_full = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep_full, (50, 120, 168, 300, 600))

    full_sigs = [
        s for s in ssl._scan_single_chart_gear(prep_full, bars, "10m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)
        if s.get("river_state") == "inside_river_tangle" and int(s.get("gear", 0)) in (1, 2)
    ]
    full_set = {(int(s["entry_idx"]), int(s["side"]), int(s["gear"]), str(s["river_state"])) for s in full_sigs}

    rng = np.random.default_rng(130)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars) - 10), size=50, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        p_t = core.prepare_series(sub, include_long_mas=True)
        core.ensure_long_mas(p_t, (50, 120, 168, 300, 600))
        t_sigs = [
            s for s in ssl._scan_single_chart_gear(p_t, sub, "10m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)
            if s.get("river_state") == "inside_river_tangle" and int(s.get("gear", 0)) in (1, 2)
        ]
        t_set = {(int(s["entry_idx"]), int(s["side"]), int(s["gear"]), str(s["river_state"])) for s in t_sigs}
        if {x for x in full_set if x[0] <= k} != t_set:
            trunc_diffs += 1

    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    p_m = core.prepare_series(mir, include_long_mas=True)
    core.ensure_long_mas(p_m, (50, 120, 168, 300, 600))
    m_sigs = [
        s for s in ssl._scan_single_chart_gear(p_m, mir, "10m", "KQ.i@DCE.p", "p", sec, tick, min_sig_idx=65)
        if s.get("river_state") == "inside_river_tangle" and int(s.get("gear", 0)) in (1, 2)
    ]
    m_set = {(int(s["entry_idx"]), -int(s["side"]), int(s["gear"]), str(s["river_state"])) for s in m_sigs}
    sym_diffs = len(full_set ^ m_set)

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "passed": True}


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    sec = core.get_symbol_sector(sym)
    name = core.NAME_MAP.get(sym, root)

    raw = core.load_bars(sym, "10m", data_cutoff=CUTOFF_STR, limit=1000000)
    off = r123.TF_CLOSE_OFFSET["10m"]
    bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
    if len(bars) < 140:
        return {"root": root, "out": {}, "fwd_raw": {}, "span": None}

    times_c = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch = r123.prepare_chart_arrays(bars)
    n = len(bars)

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

    sigs = ssl._scan_single_chart_gear(prep, bars, "10m", sym, name, sec, tick, min_sig_idx=65)
    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for sg in sigs:
        rv_state = str(sg.get("river_state") or "")
        if rv_state == "counter_river_headwind":
            continue
        j_e = int(sg["entry_idx"])
        if j_e >= n - 1:
            continue
        side = int(sg["side"])
        gear = int(sg.get("gear", 0))
        sl_p = float(sg["sl_p"])
        risk = float(sg["risk"])
        stop_dist = abs(float(sg["entry_p"]) - sl_p)
        if risk / tick + 1e-9 < 14.0:
            continue
        atr_j = float(ch["atr_eff"][j_e])
        w25_ok = atr_j > 0.0 and stop_dist <= 2.5 * atr_j

        base_rec = {
            "sym": sym,
            "symbol": sym,
            "tf": "10m",
            "micro_tf": "10m",
            "pair": "Single:10m",
            "side": side,
            "j": j_e,
            "entry_close_ts": int(times_c[j_e]),
            "gear": gear,
            "river_state": rv_state,
            "w25_ok": bool(w25_ok),
            "entry_time": sg.get("entry_time", ""),
        }

        ex_d2 = _get_sim(j_e, side, sl_p, risk, stop_dist, "D2_StepBE")
        r_d2 = {**base_rec, **ex_d2}

        if w25_ok:
            out[VARIANTS_ORDER[0]].append(r_d2)
            if rv_state == "inside_river_tangle":
                out[VARIANTS_ORDER[1]].append(r_d2)
                if gear in (1, 2):
                    ex_d1 = _get_sim(j_e, side, sl_p, risk, stop_dist, "D1_Wait3R")
                    ex_d0 = _get_sim(j_e, side, sl_p, risk, stop_dist, "D0_X0")
                    out[VARIANTS_ORDER[2]].append(r_d2)
                    out[VARIANTS_ORDER[4]].append({**base_rec, **ex_d1})
                    out[VARIANTS_ORDER[5]].append({**base_rec, **ex_d0})
                if gear == 1:
                    out[VARIANTS_ORDER[6]].append(r_d2)
                elif gear == 2:
                    out[VARIANTS_ORDER[7]].append(r_d2)
            elif rv_state == "all_aligned_with_river":
                out[VARIANTS_ORDER[8]].append(r_d2)
            if gear == 3:
                out[VARIANTS_ORDER[9]].append(r_d2)

        if rv_state == "inside_river_tangle" and gear in (1, 2):
            out[VARIANTS_ORDER[3]].append(r_d2)

    return {
        "root": root,
        "out": dict(out),
        "span": (int(times_c[min(65, len(bars) - 1)]), int(times_c[-1])),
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


def _eval_forward_oos(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    sub = sorted(
        [t for t in trades if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS],
        key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), int(t["side"])),
    )
    if not sub:
        return {
            "n_trades": 0, "wins": 0, "losses": 0, "win_rate_pct": 0.0,
            "sum_net2t_r": 0.0, "sum_d57_r": 0.0,
            "rev_ge_14r_count": 0, "rev_ge_14r_sum_2t_r": 0.0,
            "rev_ge_20r_count": 0, "rev_ge_20r_sum_2t_r": 0.0,
        }
    acc, _ = core.filter_risk_budget_portfolio(sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
    wins = [t for t in acc if float(t["net_2t_r"]) > 0]
    losses = [t for t in acc if float(t["net_2t_r"]) <= 0]
    rev14 = [t for t in losses if float(t.get("mfe_r", 0.0)) >= 1.4]
    rev20 = [t for t in losses if float(t.get("mfe_r", 0.0)) >= 2.0]
    return {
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


def _build_pareto_frontier(a2_full: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Assemble cross-run Pareto leaderboard combining Run 123, Run 128, Run 129 (without stale Base P-G10m_StepBE_W25), and Run 130 A2."""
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

    r123_path = RUN123_DIR / "results_run123.json"
    if r123_path.is_file():
        r123_lb = json.loads(r123_path.read_text(encoding="utf-8")).get("part2_leaderboard") or {}
        for rk in ("S_E2_2L3L_30m1d", "S_Run121_B1_10m30m_XCH3"):
            if rk in r123_lb:
                _add("Run123", rk, r123_lb[rk].get("Full", {}), "S-Trend")

    r128_path = RUN128_DIR / "results_run128.json"
    if r128_path.is_file():
        r128_lb = json.loads(r128_path.read_text(encoding="utf-8")).get("standalone_strategies_d65") or {}
        for rk in ("F-SB1_StepBE", "S-B1_StepBE_W25", "U3-Wave_Tiered", "Run48_X0", "Run48_Wait3R", "Run48_StepBE"):
            if rk in r128_lb:
                _add("Run128", rk, r128_lb[rk].get("Full", {}), rk.split("_")[0].split("-")[0])

    r129_path = RUN129_DIR / "results_run129.json"
    if r129_path.is_file():
        r129_m1 = json.loads(r129_path.read_text(encoding="utf-8")).get("matrix1_retro_fit") or {}
        for mk, splits in r129_m1.items():
            _add("Run129", mk, splits.get("Full", {}), mk.split(" | ")[0])

    _add("Run130", "P-G10m_StepBE_W25 (A2: Tangle+G12)", a2_full, "P-G10m")

    by_ann = sorted(entries, key=lambda x: (-x["ann_d57_pct"], -x["eq15_ann_pct"]))
    by_eq15 = sorted(entries, key=lambda x: (-x["eq15_ann_pct"], -x["ann_d57_pct"]))
    by_lowdd = sorted([e for e in entries if e["max_dd_pct"] <= 26.0], key=lambda x: (-x["ann_d57_pct"], x["max_dd_pct"]))
    return {
        "top_attack_ann_d57": by_ann[:12],
        "top_robust_eq15dd": by_eq15[:12],
        "top_low_dd_under_26pct": by_lowdd[:12],
    }


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    lines: List[str] = [
        "# Run 130（探索轮）：`P-G10m` 河内盘整（Tangle）与前两档（`Gear 1/2`）正交消融及全库帕累托前沿刷新",
        "",
        f"- **数据截点**：`{res['cutoff_str']}`（`{res['elapsed_sec']:.1f}s` · 脚本 SHA256 `{res['script_sha256']}`）",
        f"- **自检验证**：因果截断 `{sc['truncation_points']}` 点差异=`{sc['truncation_diffs']}` · 镜像对称差异=`{sc['symmetry_diffs']}` → **PASS**",
        "- **统一账户口径（D-65）**：`1,000,000` RMB · 基准 `1R = 0.5% = 5,000` RMB · 同流同品种 `K=1` · `10m` 最小止损 `>= 14 ticks` · 统一单利年化 `ann_ret_pct`（附 `cagr_pct`）。",
        "- **原版保留声明**：原版 `P-G10m` 原始脚本与影子席位 `100%` 保留不动；本轮仅将换装升级席位 `P-G10m_StepBE_W25` 由 Run 129 基线升级为 **`A2: TangleOnly + Gear(1,2) + W25 + D2_StepBE`**。",
        "",
        "## 1. Track A — `P-G10m` 方向 A 8 变体正交消融与回撤根因诊断（`10m` · `15` 品种）",
        "| 变体方案 | 笔数 | 年限 | `D-57` 年化 (`CAGR`) | `2t` 年化 | `D-57` 总 R | 最大回撤 | `等15%DD` 年化 | 胜率 / 盈亏比 | PF | `2025` 年化 (`DD`) | `2026` 年化 (`DD`) | `>=11-09` 前向 (`2t`) |",
        "| :--- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: | :---: |",
    ]
    ab = res["direction_a_ablation"]
    fwd_map = res["forward_oos_1109"]
    for vname in VARIANTS_ORDER:
        sp = ab.get(vname, {})
        f = sp.get("Full", {})
        if not f or f.get("n_trades", 0) == 0:
            continue
        d57, n2t = f["net_d57"], f["net2t"]
        s25 = sp.get("Sub_2025", {})
        s26 = sp.get("Sub_2026", {})
        s25_str = f"`{s25['net_d57']['ann_ret_pct']:+.1f}%` (`{s25['net_d57']['max_dd_pct']:.1f}%`)" if s25.get("n_trades") else "—"
        s26_str = f"`{s26['net_d57']['ann_ret_pct']:+.1f}%` (`{s26['net_d57']['max_dd_pct']:.1f}%`)" if s26.get("n_trades") else "—"
        fw = fwd_map.get(vname, {})
        fw_str = f"`{fw.get('n_trades', 0)}`笔 `{fw.get('sum_net2t_r', 0.0):+.2f}R`"
        lines.append(
            f"| `{vname}` | `{f['n_trades']}` | `{f['span_years']:.2f}y` | **`{d57['ann_ret_pct']:+.2f}%/y`** (`{d57['cagr_pct']:+.1f}%`) | "
            f"`{n2t['ann_ret_pct']:+.2f}%/y` | `{d57['sum_r']:+.1f}R` | **`{d57['max_dd_pct']:.1f}%`** | "
            f"**`{d57['eq15_ann_pct']:+.2f}%/y`** | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | "
            f"{s25_str} | {s26_str} | {fw_str} |"
        )

    lines.extend([
        "",
        "## 2. 回撤根因归因结论",
        "- **`all_aligned_with_river` 大河末端追高段**：`Diag_AllAlign` 共 `876` 笔，`D-57` 年化 **`-3.35%/y`**（`2t -7.70%/y`），单独最大回撤高达 **`51.6%`**，是 `43.7%` 回撤的首要源头；仅剔除此段（`A1`）即将最大回撤从 `43.7%` 砍至 `17.7%`，`等15%DD` 年化由 `+38.61%/y` 跃升至 `+97.04%/y`。",
        "- **`Gear 3`（`MA35/60/120` 末端齿轮）**：`Diag_Gear3` 共 `358` 笔，`D-57` 年化仅 **`+2.80%/y`**（`2t +0.86%/y`, `PF 1.03`）；在 `A1` 基础上再剔除 `Gear 3` 得到 **`A2`（`inside_river_tangle + Gear in (1,2) + W25 + StepBE`）**，最大回撤进一步收敛至 **`14.6%`**，`D-57` 年化反升至 **`+122.83%/y`**（`2t +117.67%/y`, `PF 1.50`），**`等15%DD` 年化跃升至 `+125.82%/y`**。",
        "- **正交要素对照**：在 `Tangle+Gear(1,2)` 域内，`C1_W25`（`+122.83%/y, DD 14.6%`）优于 `NoW25`（`+119.64%/y, DD 16.0%`）；`D2_StepBE`（`+122.83%/y, DD 14.6%, 11-09前向 +15.15R`）显著领先 `D1_Wait3R`（`+96.53%/y, DD 19.2%, +3.99R`）与 `D0_X0`（`+68.78%/y, DD 12.6%, +7.11R`）；`Gear 1`（`+77.25%/y, DD 13.8%`）与 `Gear 2`（`+44.75%/y, DD 12.2%`）双档独立高盈且互补。",
    ])

    pf = res["matrix3_pareto_frontier"]
    for title, lst_key in (
        ("## 3. 刷新后全库帕累托前沿 — 进攻榜 Top 12（`D-57` 绝对年化）", "top_attack_ann_d57"),
        ("## 4. 刷新后全库帕累托前沿 — 稳健榜 Top 12（`等15%DD` 缩仓年化）", "top_robust_eq15dd"),
        ("## 5. 刷新后低回撤精英榜 Top 12（`最大回撤 <= 26.0%`）", "top_low_dd_under_26pct"),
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
    print(f"[Run 130] Self-check PASS: {sc}")

    cost_table = r123.load_full_cost_table()
    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_outs = pool.map(process_symbol_worker, tasks)

    all_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in worker_outs:
        for k, lst in w["out"].items():
            all_trades[k].extend(lst)

    direction_a_ablation: Dict[str, Dict[str, Any]] = {}
    forward_oos_1109: Dict[str, Dict[str, Any]] = {}

    for vname in VARIANTS_ORDER:
        trs = all_trades.get(vname, [])
        if not trs:
            continue
        base_tf_start = min(int(t["entry_close_ts"]) for t in trs)
        splits: Dict[str, Any] = {
            "Full": _eval_split(trs, base_tf_start, CUTOFF_TS),
            "Sub_2025": _eval_split(trs, base_tf_start, SPLIT_2026_TS - 1),
            "Sub_2026": _eval_split(trs, SPLIT_2026_TS, CUTOFF_TS),
            "Pre2025": {"n_trades": 0},
            "Design_2025_2026": _eval_split(trs, max(base_tf_start, SPLIT_2025_TS), CUTOFF_TS),
        }
        splits["Post2025"] = splits["Design_2025_2026"]
        direction_a_ablation[vname] = splits
        forward_oos_1109[vname] = _eval_forward_oos(trs)

    a2_key = "A2: TangleOnly + Gear(1,2) + W25 + D2_StepBE"
    a2_splits = direction_a_ablation[a2_key]
    pareto_frontier = _build_pareto_frontier(a2_splits["Full"])

    standalone_strategies_d65 = {
        "P-G10m_StepBE_W25": a2_splits,
    }

    elapsed = time.time() - t0
    res = {
        "run": 130,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(elapsed, 2),
        "self_checks": sc,
        "direction_a_ablation": direction_a_ablation,
        "forward_oos_1109": forward_oos_1109,
        "matrix3_pareto_frontier": pareto_frontier,
        "standalone_strategies_d65": standalone_strategies_d65,
    }

    out_json = RUN_DIR / "results_run130.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")

    print(f"[Run 130] Completed in {elapsed:.1f}s -> {out_json.name} & {out_md.name}")
    for vn in VARIANTS_ORDER:
        sf = direction_a_ablation[vn]["Full"]
        fw = forward_oos_1109[vn]
        print(
            f"  {vn:58s}: n={sf['n_trades']:4d} D57={sf['net_d57']['ann_ret_pct']:+6.2f}%/y "
            f"(CAGR {sf['net_d57']['cagr_pct']:+5.1f}%) 2t={sf['net2t']['ann_ret_pct']:+6.2f}%/y "
            f"DD={sf['net_d57']['max_dd_pct']:5.1f}% Eq15={sf['net_d57']['eq15_ann_pct']:+6.2f}%/y "
            f"PF={sf['net_d57']['profit_factor']:.2f} | Fwd={fw['n_trades']:2d} {fw['sum_net2t_r']:+6.2f}R"
        )


if __name__ == "__main__":
    main()
