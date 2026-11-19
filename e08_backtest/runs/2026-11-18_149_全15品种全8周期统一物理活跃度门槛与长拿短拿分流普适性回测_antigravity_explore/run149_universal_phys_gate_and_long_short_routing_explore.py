#!/usr/bin/env python3
"""
Run 149 Explore (`2026-11-18`):
  Universal Cross-Symbol Cross-Timeframe (`15 Symbols x 8 TFs 3m..240m`) Backtest:
    1) Replace hardcoded `LowCost6` symbol whitelists and hardcoded TF locks with
       causal physical activity + D-57 cost-ratio gates (`U_Gate0`, `U_Gate1_PhysActive`, `U_Gate2_LowFriction12`).
    2) Test `Uni_ZP_SubV`, `Uni_NR_P1_Youth` (B3A sh_fired reset only, per Run 148 F-87), and `Uni_Combo_ZP_P1`.
    3) Compare Long-Hold (`Wait3R`, `StepBE`), Short-Hold (`FastClose2R`), and
       Regime-Split Routing (`SplitEntry_Fast2R`, `DynamicPromote`, `ContFail_Promo`)
       across the full 15x8 universe, per timeframe (`x/8`), per symbol (`y/15`),
       and cleanly split into WorkType A (`macro_big` at entry) vs WorkType B (`not macro_big` at entry).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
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
RUN147_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"

if str(RUN147_DIR) not in sys.path:
    sys.path.insert(0, str(RUN147_DIR))

import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402

r123 = r147.r123
r131 = r147.r131
r133 = r147.r133
r137 = r147.r137
core = r147.core

CUTOFF_STR = r147.CUTOFF_STR
CUTOFF_TS = r147.CUTOFF_TS
SPLIT_2025_TS = r147.SPLIT_2025_TS
FORWARD_FREEZE_TS = r147.FORWARD_FREEZE_TS
SMALL_TFS_SET = r147.SMALL_TFS_SET
LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m")

GATE_SPECS: Dict[str, Dict[str, Any]] = {
    "U_Gate0_Legacy14t": {"mode": "legacy14t"},
    "U_Gate1_PhysActive": {"min_atr_ticks": 6.0, "min_stop_ticks": 10.0, "max_stop_atr": 2.5, "max_cr_d57": 0.16, "min_act20": 0.80},
    "U_Gate2_LowFriction12": {"min_atr_ticks": 8.0, "min_stop_ticks": 12.0, "max_stop_atr": 2.5, "max_cr_d57": 0.12, "min_act20": 0.85},
}
EXIT_MODES: Tuple[str, ...] = ("Wait3R", "StepBE", "FastClose2R", "SplitEntry_Fast2R", "DynamicPromote", "ContFail_Promo")
SIM_MODES: Tuple[str, ...] = ("Wait3R", "StepBE", "FastClose2R", "DynamicPromote", "ContFail_Promo")


def compute_active20_ratio(ch: Dict[str, Any], tick: float) -> np.ndarray:
    """Strictly causal fraction of last 20 bars [j-19..j] with range >= 2 * tick."""
    rng = np.asarray(ch["h"], dtype=float) - np.asarray(ch["l"], dtype=float)
    active = (rng + 1e-12 >= 2.0 * tick).astype(float)
    n = len(active)
    out = np.zeros(n, dtype=float)
    if n == 0:
        return out
    cs = np.cumsum(active)
    for j in range(19, n):
        out[j] = (cs[j] - (cs[j - 20] if j >= 20 else 0.0)) / 20.0
    return out


def gate_passes(
    gate_name: str,
    tf: str,
    st_t: float,
    st_atr: float,
    atr_ticks: float,
    cr_d57: float,
    act20: float,
) -> bool:
    spec = GATE_SPECS[gate_name]
    if spec.get("mode") == "legacy14t":
        if tf in SMALL_TFS_SET and st_t + 1e-9 < 14.0:
            return False
        return st_atr <= 2.5 + 1e-9
    return (
        atr_ticks + 1e-9 >= float(spec["min_atr_ticks"])
        and st_t + 1e-9 >= float(spec["min_stop_ticks"])
        and st_atr <= float(spec["max_stop_atr"]) + 1e-9
        and cr_d57 <= float(spec["max_cr_d57"]) + 1e-9
        and act20 + 1e-9 >= float(spec["min_act20"])
    )


def run_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """30-point causal truncation + mirror symmetry checks for Run 149 components."""
    cinfo = cost_table["SHFE.br"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@SHFE.br", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-700:]
    ch_full, _ = r147._prepare_full_ch(bars)
    tc_full = np.array([int(b["time"]) + 600 for b in bars], dtype=np.int64)
    danger_full = r131.precompute_h24_danger_mask(bars)

    def _collect(ch_x: Dict[str, Any]) -> Dict[str, Any]:
        act_x = compute_active20_ratio(ch_x, tick)
        res_x: Dict[str, Any] = {"act20": act_x, "sides": {}}
        for sd in (1, -1):
            rk = r147.compute_regime_and_k_masks(ch_x, tick, sd)
            zp = {(int(s["j"]), round(float(s["sl_p"]), 6)) for s in r133.scan_zero_param_subvalley_resume(ch_x, tick, sd, min_j=125)}
            p1 = {
                (int(s["j"]), str(s["branch"]), round(float(s["sl_p"]), 6))
                for s in r137.scan_pool_v3(ch_x, tick, sd, min_j=125, fix_gap_pierce=False, fix_b3a_subvalley=True)
                if bool(s["youth_strict"])
            }
            res_x["sides"][sd] = {"macro_big": rk["macro_big"], "zp": zp, "p1": p1}
        return res_x

    full_res = _collect(ch_full)
    rng = np.random.default_rng(149)
    ks = sorted(int(k) for k in rng.choice(np.arange(260, len(bars) - 20), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t, _ = r147._prepare_full_ch(sub)
        sub_res = _collect(ch_t)
        if not np.allclose(full_res["act20"][: k + 1], sub_res["act20"], atol=1e-12):
            trunc_diffs += 1
        for sd in (1, -1):
            if not np.array_equal(full_res["sides"][sd]["macro_big"][: k + 1], sub_res["sides"][sd]["macro_big"]):
                trunc_diffs += 1
            if {x for x in full_res["sides"][sd]["zp"] if x[0] <= k} != sub_res["sides"][sd]["zp"]:
                trunc_diffs += 1
            if {x for x in full_res["sides"][sd]["p1"] if x[0] <= k} != sub_res["sides"][sd]["p1"]:
                trunc_diffs += 1

    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]),
         "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    ch_mir, _ = r147._prepare_full_ch(mir)
    mir_res = _collect(ch_mir)
    danger_mir = r131.precompute_h24_danger_mask(mir)
    sym_diffs = 0
    if not np.allclose(full_res["act20"], mir_res["act20"], atol=1e-12):
        sym_diffs += 1
    for sd in (1, -1):
        if not np.array_equal(full_res["sides"][sd]["macro_big"], mir_res["sides"][-sd]["macro_big"]):
            sym_diffs += 1
        if {(j, -sl) for j, sl in full_res["sides"][sd]["zp"]} != mir_res["sides"][-sd]["zp"]:
            sym_diffs += 1
        if {(j, br, -sl) for j, br, sl in full_res["sides"][sd]["p1"]} != mir_res["sides"][-sd]["p1"]:
            sym_diffs += 1

    sim_sym_diff = 0.0
    for s in r133.scan_zero_param_subvalley_resume(ch_full, tick, 1, min_j=125)[:8]:
        je = int(s["j"])
        if je >= len(bars) - 2:
            continue
        sl_l, rk_l = float(s["sl_p"]), float(s["risk"])
        for exm in SIM_MODES:
            a = r147.sim_worktype_b_causal(ch_full, je, len(bars) - 1, 1, sl_l, rk_l, cinfo, tc_full,
                                           exit_mode=exm, danger_mask_side=danger_full[1],
                                           macro_big_mask_side=full_res["sides"][1]["macro_big"])
            b = r147.sim_worktype_b_causal(ch_mir, je, len(bars) - 1, -1, -sl_l, rk_l, cinfo, tc_full,
                                           exit_mode=exm, danger_mask_side=danger_mir[-1],
                                           macro_big_mask_side=mir_res["sides"][-1]["macro_big"])
            sim_sym_diff = max(sim_sym_diff, abs(a["net_2t_r"] - b["net_2t_r"]), abs(a["bars_held"] - b["bars_held"]))

    return {
        "truncation_points": 30,
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "sim_symmetry_max_diff": round(float(sim_sym_diff), 12),
        "passed": (trunc_diffs == 0 and sym_diffs == 0 and sim_sym_diff <= 1e-9),
    }


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    d57_price = float(cost_info["d57_price"])

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    gate_stats: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        n = len(bars)
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        ch, _ = r147._prepare_full_ch(bars)
        dm_map = r131.precompute_h24_danger_mask(bars)
        act20 = compute_active20_ratio(ch, tick)
        atr_arr = np.asarray(ch["atr"], dtype=float)

        valid_atr = atr_arr[125 : n - 1]
        valid_act = act20[125 : n - 1]
        med_atr_t = float(np.nanmedian(valid_atr) / tick) if len(valid_atr) else 0.0
        pct_act80 = float(np.mean(valid_act >= 0.80) * 100.0) if len(valid_act) else 0.0
        gate_stats[(tf, "meta")] = {
            "n_bars": n,
            "med_atr_ticks": round(med_atr_t, 1),
            "pct_bars_act80": round(pct_act80, 1),
            "pass_u1": {g: 0 for g in GATE_SPECS},
        }

        wb_cache: Dict[Tuple[int, int, float, str], Dict[str, Any]] = {}

        def _get_wb(sd: int, j_e: int, sl_p: float, rk: float, exm: str, mb_mask: np.ndarray) -> Dict[str, Any]:
            k = (sd, j_e, round(sl_p, 8), exm)
            if k not in wb_cache:
                wb_cache[k] = r147.sim_worktype_b_causal(
                    ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc,
                    exit_mode=exm, danger_mask_side=dm_map[sd], macro_big_mask_side=mb_mask,
                )
            return wb_cache[k]

        for sd in (1, -1):
            rk_m = r147.compute_regime_and_k_masks(ch, tick, sd)
            mb_mask = rk_m["macro_big"]

            zp_sigs = r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125)
            p1_sigs = [
                s for s in r137.scan_pool_v3(ch, tick, sd, min_j=125, fix_gap_pierce=False, fix_b3a_subvalley=True)
                if bool(s["youth_strict"])
            ]

            zp_by_j: Dict[int, Dict[str, Any]] = {}
            for s in zp_sigs:
                jj = int(s["j"])
                if jj < n - 1 and (jj not in zp_by_j or float(s["risk"]) < float(zp_by_j[jj]["risk"])):
                    zp_by_j[jj] = s

            p1_by_j: Dict[int, Dict[str, Any]] = {}
            for s in p1_sigs:
                jj = int(s["j"])
                if jj < n - 1 and (jj not in p1_by_j or float(s["risk"]) < float(p1_by_j[jj]["risk"])):
                    p1_by_j[jj] = s

            combo_by_j: Dict[int, Dict[str, Any]] = dict(p1_by_j)
            for jj, zs in zp_by_j.items():
                if jj not in combo_by_j or float(zs["risk"]) < float(combo_by_j[jj]["risk"]):
                    combo_by_j[jj] = zs

            for eng_name, sig_map in (("Uni_ZP_SubV", zp_by_j), ("Uni_NR_P1_Youth", p1_by_j), ("Uni_Combo_ZP_P1", combo_by_j)):
                for j_e, sig in sorted(sig_map.items()):
                    atr_v = float(atr_arr[j_e])
                    if not (np.isfinite(atr_v) and atr_v > 0.0):
                        continue
                    rk = float(sig["risk"])
                    sl_p = float(sig["sl_p"])
                    st_t = rk / tick
                    st_atr = rk / atr_v
                    atr_t = atr_v / tick
                    cr_d57 = d57_price / max(rk, 1e-9)
                    act_v = float(act20[j_e])

                    passed_gates = [g for g in GATE_SPECS if gate_passes(g, tf, st_t, st_atr, atr_t, cr_d57, act_v)]
                    if not passed_gates:
                        continue

                    if eng_name == "Uni_Combo_ZP_P1":
                        for g in passed_gates:
                            gate_stats[(tf, "meta")]["pass_u1"][g] += 1

                    is_big = bool(mb_mask[j_e])
                    sim_res = {exm: _get_wb(sd, j_e, sl_p, rk, exm, mb_mask) for exm in SIM_MODES}
                    sim_res["SplitEntry_Fast2R"] = sim_res["StepBE"] if is_big else sim_res["FastClose2R"]

                    for exm in EXIT_MODES:
                        rec = {
                            "sym": sym, "symbol": sym, "root": root, "tf": tf, "micro_tf": tf,
                            "pair": f"{eng_name}:{tf}", "side": sd, "j": j_e,
                            "entry_close_ts": int(tc[j_e]), "tier": 1, "is_macro_big": is_big, **sim_res[exm],
                        }
                        for g in passed_gates:
                            pools[f"{eng_name}|{g}|{exm}"].append(rec)
                            if eng_name == "Uni_Combo_ZP_P1" and g in ("U_Gate1_PhysActive", "U_Gate2_LowFriction12"):
                                wt_tag = "WT_A_BigTrend" if is_big else "WT_B_NonBig"
                                pools[f"Split|{g}|{wt_tag}|{exm}"].append(rec)

    return {"root": root, "pools": dict(pools), "gate_stats": {f"{k[0]}|{k[1]}": v for k, v in gate_stats.items()}}


def _eval_subset(raw: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    return r147._eval_pack(raw, do_k1=True)


def _render_report(res: Dict[str, Any]) -> str:
    sc = res["selfchecks"]
    L: List[str] = [
        "# Run 149 探索报告：全 `15` 品种 × 全 `8` 周期统一物理活跃度门槛与长拿 / 短拿 / 长短分流普适性回测",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha12']}` · **耗时**：`{res['elapsed_sec']}s`",
        f"- **因果与对称自检 (`{'PASS' if sc['passed'] else 'FAIL'}`)**：`30` 点截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}` / 模拟器镜像最大误差=`{sc['sim_symmetry_max_diff']}`",
        "",
        "## 一、统一物理门槛激活分布（无品种白名单 / 无周期锁定：`15` 品种 × `8` 周期 `Combo` 通过笔数）",
        "",
        "| 品种 | `3m` (ATR_t / U1数) | `5m` (ATR_t / U1数) | `10m` (U1) | `15m` (U1) | `30m` (U1) | `60m` (U1) | `120m` (U1) | `240m` (U1) | `U1` 激活周期数 |",
        "| :--- | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    L.extend(res["gate_heatmap_table"])
    L.extend([
        "",
        "## 二、全 `15×8` 账号总表（`Uni_ZP_SubV` / `Uni_NR_P1_Youth` / `Uni_Combo_ZP_P1` × 3 统一门槛 × 6 离场/分流方案）",
        "",
        "> 跨周期统一 `K=1`；同时统计各自独立单跑时的 **正期望周期数 (`x/8`)** 与 **正期望品种数 (`y/15`)**。",
        "",
        "| 引擎 · 门槛 · 离场方案 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57` | `Des25-26 D-57` | `11-09` 前向 | 正周期 `x/8` | 正品种 `y/15` |",
        "| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    L.extend(res["main_account_table"])
    L.extend([
        "",
        "## 三、全 `15` 品种分周期拆解（`Uni_Combo_ZP_P1` × `U_Gate1_PhysActive` vs `U_Gate2_LowFriction12`）",
        "",
        "| 门槛 · 周期 | `StepBE`（长拿 `D-57 SumR / 等15% / DD`） | `FastClose2R`（短拿 `SumR / 等15% / DD`） | `SplitEntry_Fast2R`（入场分流 `SumR / 等15% / DD`） | `DynamicPromote`（动态晋升 `SumR / 等15% / DD`） | `ContFail_Promo`（二次失败 `SumR / 等15% / DD`） |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    L.extend(res["tf_breakdown_table"])
    L.extend([
        "",
        "## 四、分品种拆解（`Uni_Combo_ZP_P1` × `U_Gate1_PhysActive`，单品种内跨 `8` 周期 `K=1`）",
        "",
        "| 品种 (`活跃周期`) | `StepBE`（笔/`D-57 R`/`等15%`/`DD`） | `FastClose2R`（`D-57 R`/`等15%`/`DD`） | `SplitEntry_Fast2R`（`D-57 R`/`等15%`/`DD`） | `DynamicPromote`（`D-57 R`/`等15%`/`DD`） | `ContFail_Promo`（`D-57 R`/`等15%`/`DD`） |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    L.extend(res["sym_breakdown_table"])
    L.extend([
        "",
        "## 五、纯工种 A（入场已是大趋势 `macro_big`）vs 纯工种 B（入场非大趋势）跨全 `15×8` 检验",
        "",
        "| 门槛 · 入场工种 · 离场 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57` | `Des25-26 D-57` | `11-09` 前向 |",
        "| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: |",
    ])
    L.extend(res["split_wt_table"])
    L.append("")
    return "\n".join(L) + "\n"


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    sc = run_selfchecks(cost_table)
    print(f"[Run 149] Self-checks done in {time.time()-t0:.1f}s: passed={sc['passed']} "
          f"(trunc={sc['truncation_diffs']}, sym={sc['symmetry_diffs']}, sim={sc['sim_symmetry_max_diff']})", flush=True)
    if not sc["passed"]:
        raise RuntimeError(f"Self-check failed: {sc}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    merged_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    gate_meta: Dict[str, Dict[str, Any]] = {}

    with Pool(processes=6) as pool:
        for res_sym in pool.map(process_symbol_worker, tasks):
            root = res_sym["root"]
            gate_meta[root] = res_sym["gate_stats"]
            for pk, trs in res_sym["pools"].items():
                merged_pools[pk].extend(trs)

    # Gate activation heatmap
    heatmap_rows = []
    for root in sorted(gate_meta.keys()):
        gm = gate_meta[root]
        act_tfs = 0
        cells = []
        for tf in LOAD_TFS:
            st = gm.get(f"{tf}|meta")
            if not st:
                cells.append("`—`")
                continue
            u1_cnt = int(st["pass_u1"]["U_Gate1_PhysActive"])
            if u1_cnt >= 5:
                act_tfs += 1
            if tf in ("3m", "5m"):
                cells.append(f"`{st['med_atr_ticks']:.1f}t / {u1_cnt}`")
            else:
                cells.append(f"`{u1_cnt}`")
        heatmap_rows.append(f"| `{root}` | " + " | ".join(cells) + f" | `{act_tfs}/8` |")

    # Main 15x8 table + x/8 TFs + y/15 Symbols
    main_rows, main_json = [], {}
    for eng in ("Uni_ZP_SubV", "Uni_NR_P1_Youth", "Uni_Combo_ZP_P1"):
        for gname in ("U_Gate0_Legacy14t", "U_Gate1_PhysActive", "U_Gate2_LowFriction12"):
            for exm in EXIT_MODES:
                pk = f"{eng}|{gname}|{exm}"
                raw = merged_pools.get(pk, [])
                ev = _eval_subset(raw)
                f, p, d, fw = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"], ev["Forward"]

                # Per-TF positive count (single-TF K=1 across all 15 symbols)
                pos_tfs = 0
                active_tfs = 0
                tf_map = {}
                by_tf = defaultdict(list)
                for r in raw:
                    by_tf[r["tf"]].append(r)
                for tf in LOAD_TFS:
                    sub_ev = _eval_subset(by_tf.get(tf, []))
                    tf_map[tf] = sub_ev
                    if sub_ev["Full"].get("n_trades", 0) > 0:
                        active_tfs += 1
                        if sub_ev["Full"]["net_d57"]["sum_r"] > 0:
                            pos_tfs += 1

                # Per-Symbol positive count (single-symbol K=1 across all 8 TFs)
                pos_syms = 0
                active_syms = 0
                sym_map = {}
                by_sym = defaultdict(list)
                for r in raw:
                    by_sym[r["root"]].append(r)
                for root in sorted(cost_table.keys()):
                    sub_ev = _eval_subset(by_sym.get(root, []))
                    sym_map[root] = sub_ev
                    if sub_ev["Full"].get("n_trades", 0) > 0:
                        active_syms += 1
                        if sub_ev["Full"]["net_d57"]["sum_r"] > 0:
                            pos_syms += 1

                main_json[pk] = {
                    "account": ev,
                    "pos_tfs": pos_tfs,
                    "active_tfs": active_tfs,
                    "pos_syms": pos_syms,
                    "active_syms": active_syms,
                    "by_tf": tf_map if eng == "Uni_Combo_ZP_P1" else {},
                    "by_sym": sym_map if (eng == "Uni_Combo_ZP_P1" and gname == "U_Gate1_PhysActive") else {},
                }
                if f.get("n_trades", 0) == 0:
                    continue
                pre_s = f"`{p['net_d57']['ann_ret_pct']:+.1f}%`" if p.get("n_trades", 0) >= 5 else "`—`"
                des_s = f"`{d['net_d57']['ann_ret_pct']:+.1f}%`" if d.get("n_trades", 0) > 0 else "`—`"
                main_rows.append(
                    f"| `{pk}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
                    f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
                    f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | "
                    f"{pre_s} | {des_s} | `{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{pos_tfs}/{active_tfs}` | `{pos_syms}/{active_syms}` |"
                )

    # Per-TF table for Uni_Combo_ZP_P1 x (U_Gate1, U_Gate2)
    tf_rows = []
    tf_cmp_exits = ("StepBE", "FastClose2R", "SplitEntry_Fast2R", "DynamicPromote", "ContFail_Promo")
    for gname in ("U_Gate1_PhysActive", "U_Gate2_LowFriction12"):
        for tf in LOAD_TFS:
            cells = []
            for exm in tf_cmp_exits:
                sub = main_json[f"Uni_Combo_ZP_P1|{gname}|{exm}"]["by_tf"].get(tf, {}).get("Full", {"n_trades": 0})
                if sub.get("n_trades", 0) == 0:
                    cells.append("`0`")
                else:
                    cells.append(f"`{sub['n_trades']}b / {sub['net_d57']['sum_r']:+.1f}R / {sub['net_d57']['eq15_ann_pct']:+.1f}% / {sub['net_d57']['max_dd_pct']:.1f}%`")
            tf_rows.append(f"| `{gname}` · `{tf}` | " + " | ".join(cells) + " |")

    # Per-Symbol table for Uni_Combo_ZP_P1 x U_Gate1_PhysActive
    sym_rows = []
    for root in sorted(cost_table.keys()):
        gm = gate_meta[root]
        act_tf_list = [tf for tf in LOAD_TFS if int((gm.get(f"{tf}|meta") or {}).get("pass_u1", {}).get("U_Gate1_PhysActive", 0)) > 0]
        act_str = f"{act_tf_list[0]}..{act_tf_list[-1]}({len(act_tf_list)})" if act_tf_list else "0"
        cells = []
        for idx, exm in enumerate(tf_cmp_exits):
            sub = main_json[f"Uni_Combo_ZP_P1|U_Gate1_PhysActive|{exm}"]["by_sym"].get(root, {}).get("Full", {"n_trades": 0})
            if sub.get("n_trades", 0) == 0:
                cells.append("`0`")
            elif idx == 0:
                cells.append(f"`{sub['n_trades']}b / {sub['net_d57']['sum_r']:+.1f}R / {sub['net_d57']['eq15_ann_pct']:+.1f}% / {sub['net_d57']['max_dd_pct']:.1f}%`")
            else:
                cells.append(f"`{sub['net_d57']['sum_r']:+.1f}R / {sub['net_d57']['eq15_ann_pct']:+.1f}% / {sub['net_d57']['max_dd_pct']:.1f}%`")
        sym_rows.append(f"| `{root}` (`{act_str}`) | " + " | ".join(cells) + " |")

    # Pure WT_A vs WT_B split across full 15x8
    split_rows, split_json = [], {}
    for gname in ("U_Gate1_PhysActive", "U_Gate2_LowFriction12"):
        for wt_tag in ("WT_A_BigTrend", "WT_B_NonBig"):
            for exm in ("Wait3R", "StepBE", "FastClose2R", "DynamicPromote", "ContFail_Promo"):
                pk = f"Split|{gname}|{wt_tag}|{exm}"
                ev = _eval_subset(merged_pools.get(pk, []))
                split_json[pk] = ev
                f, p, d, fw = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"], ev["Forward"]
                if f.get("n_trades", 0) == 0:
                    continue
                pre_s = f"`{p['net_d57']['ann_ret_pct']:+.1f}%`" if p.get("n_trades", 0) >= 5 else "`—`"
                des_s = f"`{d['net_d57']['ann_ret_pct']:+.1f}%`" if d.get("n_trades", 0) > 0 else "`—`"
                split_rows.append(
                    f"| `{gname} · {wt_tag} · {exm}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
                    f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
                    f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | {pre_s} | {des_s} | `{fw['n']} / {fw['sum_2t_r']:+.2f}R` |"
                )

    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    res = {
        "run_id": 149,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha12": sha12,
        "elapsed_sec": round(time.time() - t0, 1),
        "selfchecks": sc,
        "gate_meta": gate_meta,
        "gate_heatmap_table": heatmap_rows,
        "main_accounts": main_json,
        "main_account_table": main_rows,
        "tf_breakdown_table": tf_rows,
        "sym_breakdown_table": sym_rows,
        "split_wt": split_json,
        "split_wt_table": split_rows,
    }
    (RUN_DIR / "results_run149.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
    (RUN_DIR / "report.md").write_text(_render_report(res), encoding="utf-8")
    print(f"[Run 149] Finished in {res['elapsed_sec']}s. SHA={sha12}", flush=True)


if __name__ == "__main__":
    main()
