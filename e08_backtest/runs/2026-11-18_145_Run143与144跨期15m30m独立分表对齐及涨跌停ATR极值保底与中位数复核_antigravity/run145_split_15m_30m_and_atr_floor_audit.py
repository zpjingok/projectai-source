#!/usr/bin/env python3
"""
Run 145: Audit Fix for Run 143 & Run 144 (2026-11-18 Review §4):
  Part 1: Standalone `15m`, Standalone `30m`, and Priority-Aligned `15m+30m` (`Prio30m` vs `Prio15m`)
          across `Base`, `v1_100_R2`, `patchA_100_R2`, `v3a_wave_med_R2`, `v3b_cross_scale_R2`.
          Verifies exact parity with Run 143 (`2500t / +138.1R`) and Run 144 (`2509t / +101.5R`).
  Part 2: Limit-locked `ATR_eff < 2*tick` scan across 15 symbols x 6 TFs,
          D2 ten-decile table with MEDIANS (`P50`) + `2*tick` ATR floor,
          and Raw vs Floored (`ATR_eff >= 2*tick`) account sensitivity on `PG_A2_10m` & `PG_A2_30m`.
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
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN138_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"
RUN139_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore"
RUN141_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore"
RUN142_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_142_样本到几何公式复审与公平富集基线诊断_antigravity"
RUN144_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_144_零常数前瞻退窗余量Char1v3十档单调性与补丁准入四条消融_antigravity_explore"

for p in (
    PROJECT_ROOT, LIVE_DIR, RESEARCH_UI_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR,
    RUN131_DIR, RUN138_DIR, RUN139_DIR, RUN141_DIR, RUN142_DIR, RUN144_DIR,
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run139_terminal_wobble_slow_s_reentry_explore as r139  # noqa: E402
import run144_zero_param_char1_v3_and_admission_rules_explore as r144  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS

VARIANTS: Tuple[str, ...] = ("v1_100", "patchA_100", "v3a_wave_med", "v3b_cross_scale")


def _floor_prep_and_ch(prep: Dict[str, Any], ch: Dict[str, Any], tick: float) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    floor_val = 2.0 * tick
    prep_fl = dict(prep)
    prep_fl["A"] = [max(float(v), floor_val) if (v is not None and np.isfinite(float(v)) and float(v) > 0.0) else v for v in prep["A"]]
    ch_fl = dict(ch)
    a_arr = ch["atr_eff"]
    ch_fl["atr_eff"] = np.where(np.isfinite(a_arr) & (a_arr > 0.0), np.maximum(a_arr, floor_val), a_arr)
    a14 = ch["atr14"]
    ch_fl["atr14"] = np.where(np.isfinite(a14) & (a14 > 0.0), np.maximum(a14, floor_val), a14)
    return prep_fl, ch_fl


def _scan_pg_a2(
    prep: Dict[str, Any],
    ch: Dict[str, Any],
    bars: List[Dict[str, Any]],
    tc: np.ndarray,
    tf: str,
    sym: str,
    sec: str,
    tick: float,
    cost_info: Dict[str, float],
    mask_names: Sequence[str],
) -> Dict[str, List[Dict[str, Any]]]:
    n = len(bars)
    suite = r144._build_full_pair_suite(ch)
    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}
    sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, sym, sec, tick, min_sig_idx=65)
    skipped: Dict[str, List[Tuple[int, int, int]]] = {m: [] for m in mask_names}
    res: Dict[str, List[Dict[str, Any]]] = {"Base": []}
    for m in mask_names:
        res[f"{m}_R2"] = []

    for sg in sg_sigs:
        if sg.get("river_state") != "inside_river_tangle":
            continue
        gear = int(sg.get("gear", 0))
        if gear not in (1, 2):
            continue
        j_e = int(sg["entry_idx"])
        if j_e >= n - 1:
            continue
        rk = float(sg["risk"])
        if rk / tick + 1e-9 < 14.0:
            continue
        atr_j = float(ch["atr_eff"][j_e])
        sl_p = float(sg["sl_p"])
        if not (atr_j > 0.0 and abs(float(sg["entry_p"]) - sl_p) <= 2.5 * atr_j):
            continue
        sd = int(sg["side"])
        ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
        rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Single:{tf}", "side": sd, "entry_close_ts": int(tc[j_e]), **ex}
        res["Base"].append(rec)

        pf, ps = gear_to_pair[gear]
        su = suite[(pf, ps, sd)]
        for m in mask_names:
            flagged = bool(su[m][j_e] or su[m][j_e - 1])
            if not flagged:
                res[f"{m}_R2"].append(rec)
            else:
                skipped[m].append((j_e, sd, gear))

    for m in mask_names:
        re_sigs = r139.scan_slow_s_reentry_candidates(prep, ch, bars, suite, tf, sym, sym, sec, tick, skipped[m], mode="R2_BufferResetBreak")
        for rsg in re_sigs:
            jr = int(rsg["entry_idx"])
            if jr >= n - 1:
                continue
            rk_r = float(rsg["risk"])
            if rk_r / tick + 1e-9 < 14.0:
                continue
            atr_r = float(ch["atr_eff"][jr])
            sl_r = float(rsg["sl_p"])
            if not (atr_r > 0.0 and abs(float(rsg["entry_p"]) - sl_r) <= 2.5 * atr_r):
                continue
            sd_r = int(rsg["side"])
            ex_r = r128.sim_xch3_stepbe_causal(ch, jr, n - 1, sd_r, sl_r, rk_r, cost_info, tc, step_be=True)
            rec_r = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Single:{tf}", "side": sd_r, "entry_close_ts": int(tc[jr]), **ex_r}
            res[f"{m}_R2"].append(rec_r)

    return res


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    sec = core.get_symbol_sector(sym)
    tick = float(cost_info["tick"])

    tiny_rows: List[Dict[str, Any]] = []
    decile_pts: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in ("3m", "5m", "10m", "15m", "30m", "120m"):
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        n = len(bars)
        if n < 140:
            continue
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch = r123.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
        for p_l in (120, 168, 300):
            ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)

        # Tiny ATR_eff audit across all 6 TFs
        atr_valid = ch["atr_eff"][20:]
        fin_mask = np.isfinite(atr_valid) & (atr_valid > 0.0)
        vals = atr_valid[fin_mask]
        n_tiny = int(np.sum(vals < 2.0 * tick))
        tiny_rows.append({
            "root": root,
            "tf": tf,
            "tick": tick,
            "n_bars": int(len(vals)),
            "n_tiny_lt2t": n_tiny,
            "min_atr": round(float(np.min(vals)), 4) if len(vals) else 0.0,
        })

        prep_fl, ch_fl = _floor_prep_and_ch(prep, ch, tick)

        # Part 2: D2 Deciles using floored ATR_eff (>= 2*tick)
        if tf in ("10m", "120m"):
            suite_fl = r144._build_full_pair_suite(ch_fl)
            pairs_d2 = ((5, 10), (10, 20)) if tf == "10m" else ((10, 20),)
            H_a, L_a, C_a, A_a = ch_fl["h"], ch_fl["l"], ch_fl["c"], ch_fl["atr_eff"]
            for pf, ps in pairs_d2:
                mf_a = ch_fl["ma"][pf]
                for sd in (1, -1):
                    su = suite_fl[(pf, ps, sd)]
                    g_a = su["g"]
                    sf1_a = su["s_f1"]
                    lbl = f"{tf}_{pf}_{ps}"
                    for i in range(max(65, ps + 2), n - 13):
                        at_i = float(A_a[i])
                        if not (np.isfinite(g_a[i]) and g_a[i] > 0.0 and np.isfinite(at_i) and at_i > 0.0):
                            continue
                        if not (np.isfinite(mf_a[i]) and np.isfinite(mf_a[i + 1])):
                            continue
                        nxt_flip = 1.0 if sd * (float(mf_a[i + 1]) - float(mf_a[i])) <= 0.0 else 0.0
                        ci = float(C_a[i])
                        if sd == 1:
                            fav12 = (float(np.max(H_a[i + 1 : i + 13])) - ci) / at_i
                            adv12 = (ci - float(np.min(L_a[i + 1 : i + 13]))) / at_i
                            net12 = (float(C_a[i + 12]) - ci) / at_i
                        else:
                            fav12 = (ci - float(np.min(L_a[i + 1 : i + 13]))) / at_i
                            adv12 = (float(np.max(H_a[i + 1 : i + 13])) - ci) / at_i
                            net12 = (ci - float(C_a[i + 12])) / at_i
                        decile_pts[lbl]["sf1"].append(float(sf1_a[i]))
                        decile_pts[lbl]["flip"].append(nxt_flip)
                        decile_pts[lbl]["fav12"].append(fav12)
                        decile_pts[lbl]["adv12"].append(adv12)
                        decile_pts[lbl]["net12"].append(net12)

        # Part 1: Standalone 15m, Standalone 30m, and merged 15m30m (Raw ATR matching Run 143/144)
        if tf in ("15m", "30m"):
            res_raw = _scan_pg_a2(prep, ch, bars, tc, tf, sym, sec, tick, cost_info, VARIANTS)
            for vk, lst in res_raw.items():
                pools[f"PG_A2_{tf}|{vk}"].extend(lst)
                pools[f"PG_A2_15m30m_Prio30m|{vk}"].extend(lst)
                pools[f"PG_A2_15m30m_Prio15m|{vk}"].extend(lst)

        # Part 2: Raw vs Floored ATR (>= 2*tick) on PG_A2_10m and PG_A2_30m
        if tf in ("10m", "30m"):
            if tf == "10m":
                res_r = _scan_pg_a2(prep, ch, bars, tc, tf, sym, sec, tick, cost_info, ("v1_100", "patchA_100", "v3a_wave_med"))
                for vk, lst in res_r.items():
                    pools[f"ATR_CMP_10m_Raw|{vk}"].extend(lst)
            else:
                for vk in ("Base", "v1_100_R2", "patchA_100_R2", "v3a_wave_med_R2"):
                    pools[f"ATR_CMP_30m_Raw|{vk}"].extend(pools[f"PG_A2_30m|{vk}"])
            res_f = _scan_pg_a2(prep_fl, ch_fl, bars, tc, tf, sym, sec, tick, cost_info, ("v1_100", "patchA_100", "v3a_wave_med"))
            for vk, lst in res_f.items():
                pools[f"ATR_CMP_{tf}_Floored2t|{vk}"].extend(lst)

    return {"root": root, "tiny_rows": tiny_rows, "decile_pts": {k: dict(v) for k, v in decile_pts.items()}, "pools": dict(pools)}


def _eval_pack_with_prio(raw: List[Dict[str, Any]], t0: int, prio_map: Dict[str, int]) -> Dict[str, Any]:
    for k_p, v_p in prio_map.items():
        core.QUALITY_PRIO[k_p] = v_p
    if not raw:
        return {"Full": {"n_trades": 0}, "Pre2025": {"n_trades": 0}, "Design_2025_2026": {"n_trades": 0}, "fwd_n": 0, "fwd_wr_pct": 0.0, "fwd_sum_2t_r": 0.0}
    t_min = min(t0, min(int(t["entry_close_ts"]) for t in raw))
    fn, fwr, f2r = r131._forward_sum_2t(raw)
    return {
        "Full": r131._eval_split(raw, t_min, CUTOFF_TS),
        "Pre2025": r131._eval_split(raw, t_min, SPLIT_2025_TS - 1) if t_min < SPLIT_2025_TS else {"n_trades": 0},
        "Design_2025_2026": r131._eval_split(raw, max(t_min, SPLIT_2025_TS), CUTOFF_TS),
        "fwd_n": fn,
        "fwd_wr_pct": fwr,
        "fwd_sum_2t_r": f2r,
    }


def _summarize_deciles_median(all_pts: Dict[str, Dict[str, List[float]]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for lbl, cols in sorted(all_pts.items()):
        sf1 = np.array(cols["sf1"], dtype=float)
        flp = np.array(cols["flip"], dtype=float)
        fav = np.array(cols["fav12"], dtype=float)
        adv = np.array(cols["adv12"], dtype=float)
        net = np.array(cols["net12"], dtype=float)
        order = np.argsort(sf1, kind="mergesort")
        splits = np.array_split(order, 10)
        rows = []
        for d_i, idxs in enumerate(splits, start=1):
            s_sub = sf1[idxs]
            fav_med = float(np.median(fav[idxs]))
            adv_med = float(np.median(adv[idxs]))
            rows.append({
                "decile": f"D{d_i}",
                "n": int(len(idxs)),
                "sf1_lo": round(float(s_sub[0]), 3),
                "sf1_hi": round(float(s_sub[-1]), 3),
                "sf1_med": round(float(np.median(s_sub)), 3),
                "next_flip_pct": round(float(np.mean(flp[idxs])) * 100.0, 2),
                "fav12_med": round(fav_med, 3),
                "adv12_med": round(adv_med, 3),
                "fav_adv_med_ratio": round(fav_med / max(adv_med, 1e-6), 3),
                "net12_med": round(float(np.median(net[idxs])), 4),
                "net12_mean_floored": round(float(np.mean(net[idxs])), 4),
            })
        out[lbl] = rows
    return out


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    cost_table = r123.load_full_cost_table()
    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(process_symbol_worker, tasks)

    tiny_rows: List[Dict[str, Any]] = []
    merged_pts: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in outs:
        tiny_rows.extend(w["tiny_rows"])
        for lbl, cols in w["decile_pts"].items():
            for ck, lst in cols.items():
                merged_pts[lbl][ck].extend(lst)
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)

    d2_med = _summarize_deciles_median(merged_pts)

    prio_30m = {"Single:30m": 0, "Single:15m": 1, "Single:10m": 2}
    prio_15m = {"Single:10m": 0, "Single:15m": 1, "Single:30m": 2}
    t0_map: Dict[str, int] = {k: min(int(t["entry_close_ts"]) for t in raw) for k, raw in all_pools.items() if raw}

    eval_out: Dict[str, Any] = {}
    for k in sorted(all_pools.keys()):
        scope = k.split("|")[0]
        bt0 = t0_map.get(f"{scope}|Base", t0_map.get(k, CUTOFF_TS))
        prio_use = prio_15m if "Prio15m" in scope else prio_30m
        eval_out[k] = _eval_pack_with_prio(all_pools[k], bt0, prio_use)

    # Parity assertions matching Run 143 (`2500t / +138.1R`) & Run 144 (`2509t / +101.5R`)
    p30_base = eval_out["PG_A2_15m30m_Prio30m|Base"]["Full"]
    p15_base = eval_out["PG_A2_15m30m_Prio15m|Base"]["Full"]
    parity_info = {
        "prio30m_n": int(p30_base["n_trades"]),
        "prio30m_2t_r": round(float(p30_base["net2t"]["sum_r"]), 1),
        "prio15m_n": int(p15_base["n_trades"]),
        "prio15m_2t_r": round(float(p15_base["net2t"]["sum_r"]), 1),
    }
    print(f"[Run 145] Parity check: {json.dumps(parity_info, ensure_ascii=False)}")
    assert parity_info["prio30m_n"] == 2500 and parity_info["prio30m_2t_r"] == 138.1, f"Prio30m mismatch: {parity_info}"
    assert parity_info["prio15m_n"] == 2509 and parity_info["prio15m_2t_r"] == 101.5, f"Prio15m mismatch: {parity_info}"

    tiny_total = sum(r["n_tiny_lt2t"] for r in tiny_rows)
    bars_total = sum(r["n_bars"] for r in tiny_rows)
    tiny_nonzero = sorted([r for r in tiny_rows if r["n_tiny_lt2t"] > 0], key=lambda x: (-x["n_tiny_lt2t"], x["root"], x["tf"]))

    elapsed = round(time.time() - t0, 1)
    doc = {
        "run": "145",
        "cutoff_str": CUTOFF_STR,
        "quasi_oos_15m30m_pre2025_look_count": 2,
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "parity_info": parity_info,
        "tiny_atr_summary": {"tiny_bars_lt2t": tiny_total, "total_bars": bars_total, "nonzero_rows": tiny_nonzero},
        "d2_deciles_median_floored": d2_med,
        "eval_table": eval_out,
    }
    (RUN_DIR / "results_run145.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build concise structured report.md strictly from results_run145.json
    def _fmt_seg(sp: Dict[str, Any]) -> str:
        if sp.get("n_trades", 0) == 0:
            return "`0笔`"
        d57, n2t = sp["net_d57"], sp["net2t"]
        return f"`{sp['n_trades']}t · D57 {d57['ann_ret_pct']:+.2f}% / 2t {n2t['sum_r']:+.1f}R · DD {d57['max_dd_pct']:.1f}% · Eq15 {d57['eq15_ann_pct']:+.2f}% · PF {d57['profit_factor']:.2f}`"

    lines = [
        "# Run 145 报告：Run 143/144 `15m / 30m` 独立分表对齐 & 涨跌停 `ATR >= 2*tick` 保底与中位数复核",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{CUTOFF_STR}` · **脚本 SHA256**：`{script_sha}` · **耗时**：`{elapsed}s` · **`QuasiOOS_15m30m_Pre2025_Look_Count`**：`2`",
        f"- **跨 `run` 撞车优先级精确复现 (`PASS`)**：`PG_A2_15m30m_Prio30m|Base` = **`{parity_info['prio30m_n']} 笔 / 2t {parity_info['prio30m_2t_r']:+.1f}R`**（100% 复现 Run 143）；`PG_A2_15m30m_Prio15m|Base` = **`{parity_info['prio15m_n']} 笔 / 2t {parity_info['prio15m_2t_r']:+.1f}R`**（100% 复现 Run 144），纯撞车优先顺序差异达 **`{parity_info['prio30m_2t_r'] - parity_info['prio15m_2t_r']:+.1f}R`**。",
        "",
        "## 一、Part 1：`PG_A2` 分周期独立账户 (`15m`、`30m`) vs 对齐优先级 (`30m>15m` / `15m>30m`)",
        "| 策略域 · 变体 | `Full` 全历史 | `Pre2025 (<2025-01-01)` (`Look_Count=2`) | `Design_2025_2026` | 前向 `11-09` (`N/2tR`) |",
        "| :--- | :--- | :--- | :--- | :---: |",
    ]
    for scope in ("PG_A2_15m", "PG_A2_30m", "PG_A2_15m30m_Prio30m", "PG_A2_15m30m_Prio15m"):
        for vk in ("Base", "v1_100_R2", "patchA_100_R2", "v3a_wave_med_R2", "v3b_cross_scale_R2"):
            k = f"{scope}|{vk}"
            v = eval_out[k]
            lines.append(f"| `{k}` | {_fmt_seg(v['Full'])} | {_fmt_seg(v['Pre2025'])} | {_fmt_seg(v['Design_2025_2026'])} | `{v['fwd_n']} / {v['fwd_sum_2t_r']:+.2f}R` |")

    lines.extend([
        "",
        "## 二、Part 2A：全市场涨跌停极小 `ATR_eff < 2*tick` 分布（`15` 品种 × `6` 周期共 `{}` / `{}` 根）".format(tiny_total, bars_total),
        "- 实盘/回测过滤机制：所有规则同时强制 `stop >= 14 tick`（或 `8 tick`）与 `stop <= 2.5 * ATR_eff`，故当 `ATR_eff < 2 * tick`（`2.5*ATR < 5 tick`）时**零笔可能进场**。",
        "| 品种 | 周期 | `tick` | `< 2*tick` K线数 / 总可用数 | 最小 `atr_eff` |",
        "| :--- | :---: | ---: | :---: | ---: |",
    ])
    for r in tiny_nonzero[:15]:
        lines.append(f"| `{r['root']}` | `{r['tf']}` | `{r['tick']}` | `{r['n_tiny_lt2t']} / {r['n_bars']}` | `{r['min_atr']:.4f}` |")

    lines.extend([
        "",
        "## 三、Part 2B：D2 全趋势 K 线十档稳健重算（`ATR_eff >= 2*tick` 保底 + 中位数 `P50`）",
        "- 注：下一根快线翻头率 `next_flip_pct` 为 $S_f^{(1)}$ 构造定义使然（等价 `f-1` 根动量归一化），**不计作独立预测证据**；有效信息仅在于后 12 根顺逆比与净漂移中位数。",
    ])
    for lbl, drows in d2_med.items():
        lines.extend([
            f"### `{lbl}`",
            "| 分档 | 样本数 | $S_f^{(1)}$ 区间 (中位) | [构造] 翻头率 | 后12根顺势中位 `fav12` | 后12根逆撤中位 `adv12` | `fav/adv` 中位比 | 后12根净漂移 `P50` (`保底均值`) |",
            "| :---: | ---: | :---: | ---: | ---: | ---: | ---: | :---: |",
        ])
        for dr in drows:
            lines.append(
                f"| `{dr['decile']}` | `{dr['n']}` | `[{dr['sf1_lo']:+.2f}, {dr['sf1_hi']:+.2f}]` (`{dr['sf1_med']:+.2f}`) | "
                f"`{dr['next_flip_pct']:.1f}%` | `{dr['fav12_med']:.3f}` | `{dr['adv12_med']:.3f}` | **`{dr['fav_adv_med_ratio']:.3f}`** | "
                f"`{dr['net12_med']:+.4f}` (`{dr['net12_mean_floored']:+.4f}`) |"
            )

    lines.extend([
        "",
        "## 四、Part 2C：全流程 `ATR_eff >= 2*tick` 保底前 vs 后账户对照（`PG_A2_10m` & `PG_A2_30m`）",
        "| 策略域 · 变体 | `Full` 原始 `atr_eff` | `Full` `>=2*tick` 保底版 | `Pre2025` 保底版 |",
        "| :--- | :--- | :--- | :--- |",
    ])
    for tf_c in ("10m", "30m"):
        for vk in ("Base", "v1_100_R2", "patchA_100_R2", "v3a_wave_med_R2"):
            v_r = eval_out[f"ATR_CMP_{tf_c}_Raw|{vk}"]
            v_f = eval_out[f"ATR_CMP_{tf_c}_Floored2t|{vk}"]
            lines.append(f"| `PG_A2_{tf_c}|{vk}` | {_fmt_seg(v_r['Full'])} | {_fmt_seg(v_f['Full'])} | {_fmt_seg(v_f['Pre2025'])} |")

    (RUN_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[Run 145] Completed in {elapsed}s -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
