#!/usr/bin/env python3
"""
Run 141 (Explore · H-31 Phase 4 · SHFE.br 10m 2026-11-03 10:50 Fake-Turn Patch):
  Tests 3 causal patches on top of Char1_v1 (`compute_pair_terminal_arrays`):
    - PatchA_QueuePinch: Char1_v1 OR (age >= pf, g_peak >= peak_thr, ret_ratio <= 0.55,
      pre-trigger pending window-queue buffer Q_pre <= 0.15 ATR, and trigger-bar pinch vf <= 0.45 * vs).
    - PatchB_OverExt25: Char1_v1 OR (sweet_m20 >= 2.50 ATR and age >= pf).
    - PatchC_QueuePinch_Ext18: Char1_v1 OR (PatchA_QueuePinch and sweet_m20 >= 1.80 ATR).
  Evaluates:
    1. Causal truncation (0 diff) & long/short mirror symmetry (0 diff).
    2. Exact case verification on KQ.i@SHFE.br 10m 2026-11-03 10:50, 11 STR-V2-0014 samples, & OI 120m 11-10.
    3. Single-variable ablation & R1_SlowS / R2_BufferReset re-entry on:
       - `P-G10m_StepBE_W25 (A2)` (inside_river_tangle, G1/G2, W25, StepBE)
       - `P-G10m (Raw)` (all river_states, G1/G2/G3, Stop>=14t, Wait3R)
       plus marginal blocked-trades statistics (Patch vs Char1_v1).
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
RUN138_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"
RUN139_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore"
RUN140_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore"

for p in (PROJECT_ROOT, LIVE_DIR, UI_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR, RUN131_DIR, RUN138_DIR, RUN139_DIR, RUN140_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter  # noqa: E402
import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138  # noqa: E402
import run139_terminal_wobble_slow_s_reentry_explore as r139  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
FORWARD_FREEZE_TS = ssl.FORWARD_FREEZE_TS
core.QUALITY_PRIO["Single:10m"] = 0


def fmt_ts(ts: Optional[int]) -> str:
    if not ts:
        return "None"
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def compute_patched_terminal_arrays(ch: Dict[str, Any], pf: int, ps: int, side: int) -> Dict[str, np.ndarray]:
    """Extend Run 138 `compute_pair_terminal_arrays` with strictly causal queue-exhaustion + pinch patches."""
    base = r138.compute_pair_terminal_arrays(ch, pf, ps, side)
    c_a = ch["c"]
    at_a = ch["atr_eff"]
    m20_a = ch["ma"][20]
    n = len(c_a)
    sgn = float(side)
    at_safe = np.where(np.isfinite(at_a) & (at_a > 0), at_a, 1.0)
    sweet_m20 = np.where(np.isfinite(m20_a), sgn * (c_a - m20_a) / at_safe, 0.0)

    # Pre-trigger pending window-exit queue buffer: min_{m in 0,1,2} side*(C[i-1] - C[i-pf+m]) / ATR[i]
    q_pre = np.full(n, 99.0, dtype=float)
    for i in range(pf + 2, n):
        # C[i-1] compared against bars due to drop out at i, i+1, i+2 (indices i-pf, i-pf+1, i-pf+2 <= i-1 since pf >= 3)
        drops = c_a[i - pf : i - pf + 3]
        if len(drops) > 0:
            q_pre[i] = float(np.min(sgn * (float(c_a[i - 1]) - drops) / float(at_safe[i])))

    peak_thr = 0.85 if pf == 5 else 1.20
    age = base["age"]
    g_pk = base["g_peak"]
    rr = base["ret_ratio"]
    vf = base["vf"]
    vs = base["vs"]
    c1_v1 = base["char1"]

    # Adjust peak threshold for pf=5 identically to Run 140 adapter (`peak_thr = 0.85` for 5/10 or kept >=1.20?)
    # Wait: let's keep strict v1 `c1_v1` as exact baseline so marginal diff isolates PatchA/B/C cleanly!
    queue_pinch = (
        (age >= pf)
        & (g_pk >= peak_thr)
        & (rr <= 0.55)
        & (q_pre <= 0.15)
        & (vs > 0.0)
        & (vf <= 0.45 * vs)
    )
    patch_a = c1_v1 | queue_pinch
    patch_b = c1_v1 | ((age >= pf) & (sweet_m20 >= 2.50))
    patch_c = c1_v1 | (queue_pinch & (sweet_m20 >= 1.80))

    return {
        **base,
        "q_pre": q_pre,
        "sweet_m20": sweet_m20,
        "char1_v1": c1_v1,
        "patch_a": patch_a,
        "patch_b": patch_b,
        "patch_c": patch_c,
    }


def run_self_checks() -> Dict[str, Any]:
    """Verify causal truncation (0 diff), mirror symmetry (0 diff), SHFE.br 11-03 10:50 hit, and 11 sample recall."""
    sym = "KQ.i@SHFE.br"
    bars = sorted(core.load_bars(sym, "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-900:]
    ch_full = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch_full, periods=(3, 5, 10, 20, 35, 50, 60))
    a_full = compute_patched_terminal_arrays(ch_full, 5, 10, -1)

    rng = np.random.default_rng(141)
    ks = sorted(int(k) for k in rng.choice(np.arange(150, len(bars) - 5), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t = r123.prepare_chart_arrays(sub)
        r124.ensure_extra_mas(ch_t, periods=(3, 5, 10, 20, 35, 50, 60))
        a_t = compute_patched_terminal_arrays(ch_t, 5, 10, -1)
        for key in ("char1_v1", "patch_a", "patch_b", "patch_c"):
            if not np.array_equal(a_full[key][: k + 1], a_t[key]):
                trunc_diffs += 1

    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])} for b in bars]
    ch_m = r123.prepare_chart_arrays(mir)
    r124.ensure_extra_mas(ch_m, periods=(3, 5, 10, 20, 35, 50, 60))
    a_m = compute_patched_terminal_arrays(ch_m, 5, 10, +1)
    sym_diffs = sum(1 for key in ("char1_v1", "patch_a", "patch_b", "patch_c") if not np.array_equal(a_full[key], a_m[key]))
    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")

    # Verify SHFE.br 10m 2026-11-03 10:50
    br_all = sorted(data_adapter.bars(PROJECT_ROOT, sym, "10m", limit=5000, contract_id=f"tianqin:{sym}")["bars"], key=lambda b: int(b["time"]))
    ch_br = r123.prepare_chart_arrays(br_all)
    r124.ensure_extra_mas(ch_br, periods=(3, 5, 10, 20, 35, 50, 60))
    pa5 = compute_patched_terminal_arrays(ch_br, 5, 10, -1)
    pa10 = compute_patched_terminal_arrays(ch_br, 10, 20, -1)
    br_idx = next(i for i, b in enumerate(br_all) if fmt_ts(int(b["time"])) == "2026-11-03 10:50")
    br_case = {
        "idx": br_idx,
        "q_pre_5": round(float(pa5["q_pre"][br_idx]), 3),
        "ret_5_10": round(float(pa5["ret_ratio"][br_idx]), 3),
        "vf_over_vs_5_10": round(float(pa5["vf"][br_idx] / max(pa5["vs"][br_idx], 1e-9)), 3),
        "sweet_m20": round(float(pa5["sweet_m20"][br_idx]), 3),
        "char1_v1": bool(pa5["char1_v1"][br_idx] or pa10["char1_v1"][br_idx]),
        "patch_a": bool(pa5["patch_a"][br_idx] or pa10["patch_a"][br_idx]),
        "patch_b": bool(pa5["patch_b"][br_idx] or pa10["patch_b"][br_idx]),
        "patch_c": bool(pa5["patch_c"][br_idx] or pa10["patch_c"][br_idx]),
    }

    # Verify 11 STR-V2-0014 samples hit rates
    base_dir = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0014_离场研究_均线离场" / "系统记录" / "samples"
    s_hits = {"v1": 0, "patch_a": 0, "patch_c": 0}
    for sid in r138.SAMPLE_IDS_0014:
        d = json.loads((base_dir / f"{sid}.json").read_text(encoding="utf-8"))
        cid = str(d["contract_id"])
        s_sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = str(d["timeframe"])
        sd = 1 if str(d["direction"]) == "long" else -1
        segs = list(d.get("ma_segments") or [])
        for c in d.get("cases") or []:
            for st in c.get("stages") or []:
                segs.extend(st.get("ma_segments") or [])
        ed_ts = (d.get("post_entry_evolution") or {}).get("overall_range", {}).get("end_time") or max(s.get("end_time") for s in segs if s.get("end_time"))
        periods = sorted(list({int(s.get("period")) for s in segs if s.get("period")}))
        if periods in ([3, 5, 10], [5, 10]):
            pf, ps = 5, 10
        elif periods in ([10, 20], [10, 20, 35], [5, 10, 20, 35]):
            pf, ps = 10, 20
        elif periods == [20, 35]:
            pf, ps = 20, 35
        else:
            pf, ps = periods[0], periods[1]
        bs = data_adapter.bars(PROJECT_ROOT, s_sym, tf, limit=10000, contract_id=cid)["bars"]
        ts_a = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        chs = r123.prepare_chart_arrays(bs)
        r124.ensure_extra_mas(chs, periods=(3, 5, 10, 20, 35, 50, 60))
        arr = compute_patched_terminal_arrays(chs, pf, ps, sd)
        idx_ed = min(len(bs) - 1, int(np.searchsorted(ts_a, int(ed_ts))))
        w_chk = slice(max(ps, idx_ed - 2), idx_ed + 1)
        s_hits["v1"] += int(bool(np.any(arr["char1_v1"][w_chk])))
        s_hits["patch_a"] += int(bool(np.any(arr["patch_a"][w_chk])))
        s_hits["patch_c"] += int(bool(np.any(arr["patch_c"][w_chk])))

    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "shfe_br_case": br_case, "s0014_hits_out_of_11": s_hits}


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    sec = core.get_symbol_sector(sym)
    tick = float(cost_info["tick"])
    raw = core.load_bars(sym, "10m", data_cutoff=CUTOFF_STR, limit=1000000)
    off = r123.TF_CLOSE_OFFSET["10m"]
    bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
    if len(bars) < 140:
        return {"root": root, "pools": {}, "marginal": {}}

    tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
    for p_l in (120, 168, 300):
        ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
    n = len(bars)

    pa_map: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
    for pf, ps in ((5, 10), (10, 20), (20, 35)):
        for sd in (1, -1):
            pa_map[(pf, ps, sd)] = compute_patched_terminal_arrays(ch, pf, ps, sd)

    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}
    sg_sigs = ssl._scan_single_chart_gear(prep, bars, "10m", sym, sym, sec, tick, min_sig_idx=65)

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    marginal: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    modes = ("v1", "patch_a", "patch_b", "patch_c")
    mode_field = {"v1": "char1_v1", "patch_a": "patch_a", "patch_b": "patch_b", "patch_c": "patch_c"}

    for scope in ("A2", "Raw"):
        skipped_ev: Dict[str, List[Tuple[int, int, int]]] = defaultdict(list)
        for sg in sg_sigs:
            if sg.get("river_state") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= n - 1:
                continue
            sd = int(sg["side"])
            gear = int(sg.get("gear", 2))
            sl_p = float(sg["sl_p"])
            rk = float(sg["risk"])
            if rk / tick + 1e-9 < 14.0:
                continue
            if scope == "A2":
                if not (sg.get("river_state") == "inside_river_tangle" and gear in (1, 2)):
                    continue
                atr_j = float(ch["atr_eff"][j_e])
                if not (atr_j > 0.0 and abs(float(sg["entry_p"]) - sl_p) <= 2.5 * atr_j):
                    continue

            ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=(scope == "A2"))
            rec = {
                "sym": sym, "symbol": sym, "tf": "10m", "micro_tf": "10m", "pair": "Single:10m",
                "side": sd, "gear": gear, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "is_reentry": False, **ex,
            }
            pools[f"{scope}_Base"].append(rec)

            pf, ps = gear_to_pair.get(gear, (10, 20))
            pa = pa_map[(pf, ps, sd)]
            flags = {m: bool(pa[mode_field[m]][j_e] or pa[mode_field[m]][j_e - 1]) for m in modes}

            for m in modes:
                if not flags[m]:
                    pools[f"{scope}_{m}_SkipOnly"].append(rec)
                    pools[f"{scope}_{m}_Plus_R1"].append(rec)
                    pools[f"{scope}_{m}_Plus_R2"].append(rec)
                else:
                    skipped_ev[m].append((j_e, sd, gear))
                    if m != "v1" and not flags["v1"]:
                        marginal[f"{scope}_MarginalBlocked_{m}_vs_v1"].append(rec)

        # Scan R1 / R2 re-entries cleanly for each mode
        for m in modes:
            for r_code, r_lbl in (("R1_SlowS", "Plus_R1"), ("R2_BufferResetBreak", "Plus_R2")):
                re_sigs = r139.scan_slow_s_reentry_candidates(prep, ch, bars, pa_map, "10m", sym, sym, sec, tick, skipped_ev[m], mode=r_code)
                for rsg in re_sigs:
                    jr = int(rsg["entry_idx"])
                    if jr >= n - 1:
                        continue
                    rk_r = float(rsg["risk"])
                    if rk_r / tick + 1e-9 < 14.0:
                        continue
                    sl_r = float(rsg["sl_p"])
                    if scope == "A2":
                        atr_r = float(ch["atr_eff"][jr])
                        if not (atr_r > 0.0 and abs(float(rsg["entry_p"]) - sl_r) <= 2.5 * atr_r):
                            continue
                    sd_r = int(rsg["side"])
                    ex_r = r128.sim_xch3_stepbe_causal(ch, jr, n - 1, sd_r, sl_r, rk_r, cost_info, tc, step_be=(scope == "A2"))
                    rec_r = {
                        "sym": sym, "symbol": sym, "tf": "10m", "micro_tf": "10m", "pair": "Single:10m",
                        "side": sd_r, "gear": int(rsg["gear"]), "j": jr, "entry_close_ts": int(tc[jr]), "tier": 1, "is_reentry": True, **ex_r,
                    }
                    pools[f"{scope}_{m}_{r_lbl}"].append(rec_r)
                    if r_code == "R2_BufferResetBreak":
                        marginal[f"{scope}_{m}_R2Only"].append(rec_r)

    return {"root": root, "pools": dict(pools), "marginal": dict(marginal)}


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    sc = run_self_checks()
    print(f"[Run 141] Self-check PASS: {json.dumps(sc, ensure_ascii=False)}")

    cost_table = r123.load_full_cost_table()
    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(process_symbol_worker, tasks)

    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    all_marg: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in outs:
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)
        for k, lst in w["marginal"].items():
            all_marg[k].extend(lst)

    t0_a2 = min(int(t["entry_close_ts"]) for t in all_pools["A2_Base"])
    t0_raw = min(int(t["entry_close_ts"]) for t in all_pools["Raw_Base"])

    eval_table: Dict[str, Any] = {}
    for k in sorted(all_pools.keys()):
        raw = all_pools[k]
        bt0 = t0_a2 if k.startswith("A2_") else t0_raw
        fn, fwr, f2r = r131._forward_sum_2t(raw)
        eval_table[k] = {
            "Full": r131._eval_split(raw, bt0, CUTOFF_TS),
            "fwd_n": fn,
            "fwd_wr_pct": fwr,
            "fwd_sum_2t_r": f2r,
            "re_n": sum(1 for t in raw if t.get("is_reentry")),
        }

    marg_summary: Dict[str, Any] = {}
    for k in sorted(all_marg.keys()):
        lst = all_marg[k]
        if not lst:
            continue
        v57 = [float(x["net_d57_r"]) for x in lst]
        v2t = [float(x["net_2t_r"]) for x in lst]
        fwd = [float(x["net_2t_r"]) for x in lst if int(x["entry_close_ts"]) >= FORWARD_FREEZE_TS]
        marg_summary[k] = {
            "count": len(lst),
            "mean_d57_r": round(float(np.mean(v57)), 4),
            "sum_d57_r": round(float(np.sum(v57)), 2),
            "mean_2t_r": round(float(np.mean(v2t)), 4),
            "sum_2t_r": round(float(np.sum(v2t)), 2),
            "win_rate_pct": round(float(np.mean([x > 0 for x in v57]) * 100.0), 1),
            "fwd_n": len(fwd),
            "fwd_sum_2t_r": round(float(np.sum(fwd)), 2),
        }

    lines = [
        "# Run 141 探索报告：`KQ.i@SHFE.br 10m 2026-11-03 10:50` 末端假拐头补丁（`Char1_v2`）消融验证",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{CUTOFF_STR}` · **脚本 SHA256**：`{script_sha}` · **耗时**：`{time.time() - t0:.1f}s`",
        f"- **因果与对称自检 (`PASS`)**：`{sc['truncation_points']}` 点截断差=`{sc['truncation_diffs']}` / 对称差=`{sc['symmetry_diffs']}`",
        f"- **`SHFE.br 10m 2026-11-03 10:50 (idx={sc['shfe_br_case']['idx']})` 命中核验**：`v1={sc['shfe_br_case']['char1_v1']}` → **`PatchA={sc['shfe_br_case']['patch_a']}` / `PatchB={sc['shfe_br_case']['patch_b']}` / `PatchC={sc['shfe_br_case']['patch_c']}`**（`Q_pre={sc['shfe_br_case']['q_pre_5']}ATR`, `rr={sc['shfe_br_case']['ret_5_10']}`, `vf/vs={sc['shfe_br_case']['vf_over_vs_5_10']}`, `sweet_m20={sc['shfe_br_case']['sweet_m20']}ATR`）",
        f"- **`STR-V2-0014` 11 样本命中**：`v1={sc['s0014_hits_out_of_11']['v1']}/11`, `PatchA={sc['s0014_hits_out_of_11']['patch_a']}/11`, `PatchC={sc['s0014_hits_out_of_11']['patch_c']}/11`",
        "",
        "## 1. 相对 `Char1_v1` 新增拦截/重接单质量拆解（边际净差异）",
        "| 组别 | 笔数 | `D-57 SumR (均R)` | `2t SumR (均R)` | 胜率 | 前向 `11-09` (`N/2tR`) |",
        "| :--- | ---: | :---: | :---: | ---: | :---: |",
    ]
    for k, s in marg_summary.items():
        lines.append(
            f"| `{k}` | `{s['count']}` | `{s['sum_d57_r']:+.1f}R ({s['mean_d57_r']:+.4f})` | "
            f"`{s['sum_2t_r']:+.1f}R ({s['mean_2t_r']:+.4f})` | `{s['win_rate_pct']:.1f}%` | `{s['fwd_n']} / {s['fwd_sum_2t_r']:+.2f}R` |"
        )

    lines.extend([
        "",
        "## 2. `P-G10m_StepBE_W25 (A2)` 与 `P-G10m (Raw)` 账户级单变量 & 重接对比",
        "| 策略 · 变体 | 笔数 (`重接`) | `D-57` 年化 (`均R`) | `2t` 年化 (`SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / 盈亏比 | `PF` | 前向 `11-09` (`N/2tR`) |",
        "| :--- | :---: | :---: | :---: | ---: | ---: | :---: | ---: | :---: |",
    ])
    for k, md in eval_table.items():
        sf = md["Full"]
        if sf.get("n_trades", 0) == 0:
            continue
        n57, n2t = sf["net_d57"], sf["net2t"]
        lines.append(
            f"| `{k}` | `{sf['n_trades']} ({md['re_n']})` | **`{n57['ann_ret_pct']:+.2f}%`** (`{n57['avg_r']:+.3f}`) | "
            f"`{n2t['ann_ret_pct']:+.2f}%` (`{n2t['sum_r']:+.1f}R`) | `{n57['max_dd_pct']:.1f}%` | "
            f"**`{n57['eq15_ann_pct']:+.2f}%`** | `{n57['win_rate_pct']:.1f}% / {n57['payoff_ratio']:.2f}` | "
            f"`{n57['profit_factor']:.2f}` | `{md['fwd_n']} / {md['fwd_sum_2t_r']:+.2f}R` |"
        )

    res = {
        "run": 141,
        "cutoff_str": CUTOFF_STR,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 2),
        "self_checks": sc,
        "marginal_summary": marg_summary,
        "eval_table": eval_table,
    }
    (RUN_DIR / "results_run141.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[Run 141] Completed in {res['elapsed_sec']:.1f}s -> results_run141.json & report.md")


if __name__ == "__main__":
    main()
