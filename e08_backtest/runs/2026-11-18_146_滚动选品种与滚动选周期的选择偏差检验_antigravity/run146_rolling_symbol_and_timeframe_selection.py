#!/usr/bin/env python3
"""Run 146: rolling instrument selection & rolling timeframe selection (selection-bias test).

Part A: NR-P1_B3B / ZP-5m10m (and variants) -- can a past-only rule reproduce `LowCost6`?
Part B: P-G10m gear (PG_A2 primary, PG_Orig secondary) -- can a past-only rule reproduce picking `10m`?

Signals / exits reuse frozen scanners exactly as Run 143 `process_symbol_worker`. No parameter changes.
All report numbers are generated from `results_run146.json` inside this script.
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
RUN143_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_143_冻结策略15m30m跨期Pre2025准样本外与去LowCost6品种名单检验_antigravity"
if str(RUN143_DIR) not in sys.path:
    sys.path.insert(0, str(RUN143_DIR))

import run143_quasi_oos_pre2025_and_unfiltered_symbols as r143  # noqa: E402  (sets sys.path + QUALITY_PRIO 30m>15m>10m>5m>3m)

r123, r128, r131, r133, r135, r138, r141, ssl = r143.r123, r143.r128, r143.r131, r143.r133, r143.r135, r143.r138, r143.r141, r143.ssl
core = r143.core
CUTOFF_STR = r143.CUTOFF_STR
CUTOFF_TS = int(r143.CUTOFF_TS)
SPLIT_2025_TS = int(r143.SPLIT_2025_TS)
LOWCOST6_ROOTS = sorted(r143.LOWCOST6_ROOTS)

LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m")
TRAIN_MIN_DAYS = 182
N_RANDOM = 2000
SEED = 146
BJ = dt.timezone(dt.timedelta(hours=8))
DAY = 86400

INST_BUCKETS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "NR_Base|3m10m": ("NR_Base", ("3m", "5m", "10m")),
    "ZP_Base|5m10m": ("ZP_Base", ("5m", "10m")),
    "NR_X1d|3m10m": ("NR_X1d", ("3m", "5m", "10m")),
    "ZP_Skip510|5m10m": ("ZP_Skip510", ("5m", "10m")),
    "NR_Base|15m30m": ("NR_Base", ("15m", "30m")),
    "ZP_Base|15m30m": ("ZP_Base", ("15m", "30m")),
}
PRIMARY_INST = ("NR_Base|3m10m", "ZP_Base|5m10m", "NR_Base|15m30m", "ZP_Base|15m30m")
PERIOD_FAMILIES = ("PG_A2", "PG_Orig")


# ---------------------------------------------------------------------------
# Trade generation (same construction as Run 143 worker)
# ---------------------------------------------------------------------------
def _rec(sym: str, tf: str, pair: str, sd: int, ts: int, ex: Dict[str, Any], **extra: Any) -> Dict[str, Any]:
    return {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": pair, "side": sd, "entry_close_ts": ts, **extra, **ex}


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    sec = core.get_symbol_sector(sym)
    tick = float(cost_info["tick"])
    tf_meta: Dict[str, Tuple[int, int]] = {}
    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        n = len(bars)
        if n < 140:
            continue
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        tf_meta[tf] = (int(tc[0]), int(tc[-1]))
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch = r143._prepare_ch(bars, prep)

        pa_v2: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
        for pf, ps in ((5, 10), (10, 20)):
            for sd in (1, -1):
                pa_v2[(pf, ps, sd)] = r141.compute_patched_terminal_arrays(ch, pf, ps, sd)

        # A. Gear: PG_A2 (tangle + G1/G2 + W25 + >=14t + StepBE) and PG_Orig (all gears, >=14t, X-CH3)
        sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, sym, sec, tick, min_sig_idx=65)
        for sg in sg_sigs:
            j_e = int(sg["entry_idx"])
            if j_e >= n - 1:
                continue
            rk = float(sg["risk"])
            if rk / tick + 1e-9 < 14.0:
                continue
            sd = int(sg["side"])
            sl_p = float(sg["sl_p"])
            ex_o = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=False)
            pools[f"PG_Orig|{tf}"].append(_rec(sym, tf, f"Single:{tf}", sd, int(tc[j_e]), ex_o))
            if sg.get("river_state") != "inside_river_tangle" or int(sg.get("gear", 0)) not in (1, 2):
                continue
            atr_j = float(ch["atr_eff"][j_e])
            if not (atr_j > 0.0 and abs(float(sg["entry_p"]) - sl_p) <= 2.5 * atr_j):
                continue
            ex_a = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
            pools[f"PG_A2|{tf}"].append(_rec(sym, tf, f"Single:{tf}", sd, int(tc[j_e]), ex_a))

        # B. NR_P1_B3B_Youth (>=8t & cr_d57<=0.18), all symbols
        for sd in (1, -1):
            wob_comb = pa_v2[(5, 10, sd)]["char1_v1"] | pa_v2[(10, 20, sd)]["char1_v1"]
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
                sl_p = float(sg["sl_p"])
                ex_b = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
                ex_x = r138.sim_xch3_with_terminal_exit(ch, wob_comb, j_e, n - 1, sd, sl_p, rk, cost_info, tc, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True)
                pools[f"NR_Base|{tf}"].append(_rec(sym, tf, f"P1B3B:{tf}", sd, int(tc[j_e]), ex_b, cr=cr_d57))
                pools[f"NR_X1d|{tf}"].append(_rec(sym, tf, f"P1B3B:{tf}", sd, int(tc[j_e]), ex_x, cr=cr_d57))

        # C. ZP_SubV_FirstResume (5m~30m)
        if tf in ("5m", "10m", "15m", "30m"):
            for sd in (1, -1):
                c1_510 = pa_v2[(5, 10, sd)]["char1_v1"]
                for sg in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125):
                    rk = float(sg["risk"])
                    cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)
                    if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_d57 > 0.18 + 1e-9:
                        continue
                    j_e = int(sg["j"])
                    if j_e >= n - 1:
                        continue
                    sl_p = float(sg["sl_p"])
                    ex_b = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
                    rec = _rec(sym, tf, f"SubV:{tf}", sd, int(tc[j_e]), ex_b, cr=cr_d57)
                    pools[f"ZP_Base|{tf}"].append(rec)
                    if not bool(c1_510[j_e] or c1_510[j_e - 1]):
                        pools[f"ZP_Skip510|{tf}"].append(rec)

    return {"root": root, "tf_meta": tf_meta, "pools": dict(pools)}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _root(t: Dict[str, Any]) -> str:
    return str(t["sym"]).split("@", 1)[1]


def _quarter_starts(t_first: int, t_end: int) -> List[int]:
    d = dt.datetime.fromtimestamp(t_first, BJ)
    y, q = d.year, (d.month - 1) // 3
    out = []
    while True:
        ts = int(dt.datetime(y, q * 3 + 1, 1, tzinfo=BJ).timestamp())
        if ts > t_end:
            break
        if ts >= t_first:
            out.append(ts)
        q += 1
        if q == 4:
            q, y = 0, y + 1
    return out


def _qlabel(ts: int) -> str:
    d = dt.datetime.fromtimestamp(ts, BJ)
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def _metrics(trades: Sequence[Dict[str, Any]], t_a: int, t_b: int, weights: Sequence[float] | None = None) -> Dict[str, Any]:
    """Account metrics on already-K=1 trades (1R = 0.5%); DD on D-57 curve ordered by exit."""
    if not trades:
        return {"n": 0, "sum_2t": 0.0, "sum_d57": 0.0}
    w = list(weights) if weights is not None else [1.0] * len(trades)
    order = sorted(range(len(trades)), key=lambda i: (int(trades[i]["exit_close_ts"]), int(trades[i]["entry_close_ts"])))
    cum = peak = mdd = 0.0
    wins = losses = 0.0
    s2 = 0.0
    for i in order:
        r = float(trades[i]["net_d57_r"]) * w[i]
        s2 += float(trades[i]["net_2t_r"]) * w[i]
        cum += r
        peak = max(peak, cum)
        mdd = max(mdd, peak - cum)
        if r > 0:
            wins += r
        else:
            losses -= r
    yrs = max(0.05, (t_b - t_a) / (365.25 * DAY))
    ann = cum * 0.5 / yrs
    dd_pct = mdd * 0.5
    return {
        "n": len(trades),
        "years": round(yrs, 3),
        "sum_2t": round(s2, 2),
        "sum_d57": round(cum, 2),
        "avg_2t": round(s2 / len(trades), 4),
        "ann_d57_pct": round(ann, 2),
        "max_dd_pct": round(dd_pct, 2),
        "eq15_ann_pct": round(ann * 15.0 / dd_pct, 2) if dd_pct > 0.1 else round(ann, 2),
        "pf_d57": round(wins / max(losses, 1e-9), 3),
    }


def _pctile(obs: float, dist: np.ndarray) -> float:
    return round(float(np.mean(dist < obs) * 100.0 + np.mean(dist == obs) * 50.0), 1)


def _verdict(obs: float, dist: np.ndarray, extra_ok: bool = True) -> str:
    p = _pctile(obs, dist)
    if obs > 0 and p >= 80.0 and extra_ok:
        return "通过"
    if obs <= float(np.median(dist)):
        return "失败"
    return "不确定"


# ---------------------------------------------------------------------------
# Part A: rolling instrument selection
# ---------------------------------------------------------------------------
def run_part_a(all_pools: Dict[str, List[Dict[str, Any]]], tf_ranges: Dict[str, Dict[str, int]], roots: List[str], cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    rng = np.random.default_rng(SEED)
    out: Dict[str, Any] = {}
    for bkey, (fam, tfs) in INST_BUCKETS.items():
        raw = [t for tf in tfs for t in all_pools.get(f"{fam}|{tf}", [])]
        acc = r131._k1_select(raw)
        data_start = min(tf_ranges[tf]["min_ts"] for tf in tfs if tf in tf_ranges)
        qs = _quarter_starts(data_start + TRAIN_MIN_DAYS * DAY, CUTOFF_TS)
        bounds = qs + [CUTOFF_TS + 1]
        n_q = len(qs)
        idx = {r: i for i, r in enumerate(roots)}
        # quarter x symbol test-sum matrix (2t)
        mat = np.zeros((n_q, len(roots)))
        q_trades: List[List[Dict[str, Any]]] = [[] for _ in range(n_q)]
        for t in acc:
            e = int(t["entry_close_ts"])
            for qi in range(n_q):
                if bounds[qi] <= e < bounds[qi + 1]:
                    mat[qi, idx[_root(t)]] += float(t["net_2t_r"])
                    q_trades[qi].append(t)
                    break

        causal_violations = 0

        def _rank(T: int, rule: str) -> List[str]:
            nonlocal causal_violations
            if rule == "R1_PastBest6_Expanding":
                tr = [t for t in acc if int(t["exit_close_ts"]) < T]
            elif rule == "R1b_PastBest6_Trailing6m":
                tr = [t for t in acc if T - TRAIN_MIN_DAYS * DAY <= int(t["exit_close_ts"]) < T]
            elif rule == "R2_LowestCost6":
                tr = [t for t in acc if int(t["exit_close_ts"]) < T]
            else:
                raise ValueError(rule)
            causal_violations += sum(1 for t in tr if int(t["exit_close_ts"]) >= T)
            if rule == "R2_LowestCost6":
                crs: Dict[str, List[float]] = defaultdict(list)
                for t in tr:
                    crs[_root(t)].append(float(t["cr"]))
                score = {r: (float(np.mean(crs[r])) if crs[r] else 9.0) for r in roots}
                return sorted(roots, key=lambda r: (score[r], r))[:6]
            s = {r: 0.0 for r in roots}
            for t in tr:
                s[_root(t)] += float(t["net_2t_r"])
            return sorted(roots, key=lambda r: (-s[r], r))[:6]

        res_rules: Dict[str, Any] = {}
        t_a, t_b = qs[0], CUTOFF_TS
        for rule in ("R1_PastBest6_Expanding", "R1b_PastBest6_Trailing6m", "R2_LowestCost6"):
            picks = [_rank(T, rule) for T in qs]
            sel = []
            per_q = []
            for qi, pk in enumerate(picks):
                ps = set(pk)
                qt = [t for t in q_trades[qi] if _root(t) in ps]
                sel.extend(qt)
                per_q.append({"q": _qlabel(qs[qi]), "picks": [p.split(".")[1] for p in pk], "n": len(qt), "sum_2t": round(sum(float(t["net_2t_r"]) for t in qt), 2), "lc6_overlap": len(ps & set(LOWCOST6_ROOTS))})
            # exact K=1 re-run after selection (edge check)
            sel_raw = []
            for qi, pk in enumerate(picks):
                ps = set(pk)
                sel_raw.extend([t for t in raw if bounds[qi] <= int(t["entry_close_ts"]) < bounds[qi + 1] and _root(t) in ps])
            exact = r131._k1_select(sel_raw)
            res_rules[rule] = {"metrics": _metrics(sel, t_a, t_b), "per_quarter": per_q, "exact_k1_sum_2t": round(sum(float(t["net_2t_r"]) for t in exact), 2), "exact_k1_n": len(exact)}

        fixed = [t for t in acc if t_a <= int(t["entry_close_ts"]) and _root(t) in LOWCOST6_ROOTS]
        all15 = [t for t in acc if t_a <= int(t["entry_close_ts"])]
        # random 6 per quarter
        rand = np.zeros(N_RANDOM)
        for qi in range(n_q):
            for k in range(N_RANDOM):
                rand[k] += mat[qi, rng.choice(len(roots), 6, replace=False)].sum()
        r1 = res_rules["R1_PastBest6_Expanding"]["metrics"]["sum_2t"]
        fx = _metrics(fixed, t_a, t_b)
        out[bkey] = {
            "family": fam, "tfs": list(tfs),
            "test_quarters": [_qlabel(q) for q in qs],
            "test_start": dt.datetime.fromtimestamp(t_a, BJ).strftime("%Y-%m-%d"),
            "test_years": round((t_b - t_a) / (365.25 * DAY), 3),
            "pre2025_test_quarters": sum(1 for q in qs if q < SPLIT_2025_TS),
            "rules": res_rules,
            "fixed_lc6": fx,
            "all15": _metrics(all15, t_a, t_b),
            "random6": {"median": round(float(np.median(rand)), 2), "p20": round(float(np.percentile(rand, 20)), 2), "p80": round(float(np.percentile(rand, 80)), 2), "mean": round(float(rand.mean()), 2)},
            "r1_pctile_vs_random": _pctile(r1, rand),
            "r1b_pctile_vs_random": _pctile(res_rules["R1b_PastBest6_Trailing6m"]["metrics"]["sum_2t"], rand),
            "r2_pctile_vs_random": _pctile(res_rules["R2_LowestCost6"]["metrics"]["sum_2t"], rand),
            "fixed_lc6_pctile_vs_random": _pctile(fx["sum_2t"], rand),
            "verdict_r1": _verdict(r1, rand),
            "per_symbol_test_sum_2t": {r.split(".")[1]: round(float(mat[:, i].sum()), 2) for i, r in enumerate(roots)},
            "causal_violations": causal_violations,
        }
    return out


# ---------------------------------------------------------------------------
# Part B: rolling timeframe selection
# ---------------------------------------------------------------------------
def run_part_b(all_pools: Dict[str, List[Dict[str, Any]]], tf_ranges: Dict[str, Dict[str, int]]) -> Dict[str, Any]:
    rng = np.random.default_rng(SEED + 1)
    out: Dict[str, Any] = {}
    for fam in PERIOD_FAMILIES:
        acc = {tf: r131._k1_select(all_pools.get(f"{fam}|{tf}", [])) for tf in LOAD_TFS}
        elig_from = {tf: tf_ranges[tf]["min_ts"] + TRAIN_MIN_DAYS * DAY for tf in LOAD_TFS}
        cand_q = _quarter_starts(min(elig_from.values()), CUTOFF_TS)
        qs = [T for T in cand_q if sum(1 for tf in LOAD_TFS if elig_from[tf] <= T) >= 2]
        bounds = qs + [CUTOFF_TS + 1]
        n_q = len(qs)
        t_a, t_b = qs[0], CUTOFF_TS

        def _qsum(tf: str, qi: int) -> Tuple[float, List[Dict[str, Any]]]:
            lst = [t for t in acc[tf] if bounds[qi] <= int(t["entry_close_ts"]) < bounds[qi + 1]]
            return sum(float(t["net_2t_r"]) for t in lst), lst

        qmat: Dict[Tuple[int, str], Tuple[float, List[Dict[str, Any]]]] = {(qi, tf): _qsum(tf, qi) for qi in range(n_q) for tf in LOAD_TFS}
        elig = [[tf for tf in LOAD_TFS if elig_from[tf] <= qs[qi]] for qi in range(n_q)]

        def _pick(qi: int, rule: str) -> str:
            T = qs[qi]
            sc: Dict[str, float] = {}
            for tf in elig[qi]:
                if rule == "P1_PastBestTF_Trailing6m":
                    sc[tf] = sum(float(t["net_2t_r"]) for t in acc[tf] if T - TRAIN_MIN_DAYS * DAY <= int(t["exit_close_ts"]) < T)
                else:
                    yrs = max(0.05, (T - tf_ranges[tf]["min_ts"]) / (365.25 * DAY))
                    sc[tf] = sum(float(t["net_2t_r"]) for t in acc[tf] if int(t["exit_close_ts"]) < T) / yrs
            return sorted(sc, key=lambda k: (-sc[k], LOAD_TFS.index(k)))[0]

        rules: Dict[str, Any] = {}
        for rule in ("P1_PastBestTF_Trailing6m", "P1b_PastBestTF_ExpandingAnn"):
            picks = [_pick(qi, rule) for qi in range(n_q)]
            sel: List[Dict[str, Any]] = []
            per_q = []
            for qi, tf in enumerate(picks):
                s, lst = qmat[(qi, tf)]
                sel.extend(lst)
                per_q.append({"q": _qlabel(qs[qi]), "eligible": elig[qi], "pick": tf, "n": len(lst), "sum_2t": round(s, 2)})
            rules[rule] = {"metrics": _metrics(sel, t_a, t_b), "per_quarter": per_q}

        eq_tr: List[Dict[str, Any]] = []
        eq_w: List[float] = []
        for qi in range(n_q):
            k = len(elig[qi])
            for tf in elig[qi]:
                lst = qmat[(qi, tf)][1]
                eq_tr.extend(lst)
                eq_w.extend([1.0 / k] * len(lst))
        eq_m = _metrics(eq_tr, t_a, t_b, eq_w)

        rand = np.zeros(N_RANDOM)
        for qi in range(n_q):
            vals = np.array([qmat[(qi, tf)][0] for tf in elig[qi]])
            rand += vals[rng.integers(0, len(vals), N_RANDOM)]

        single: Dict[str, Any] = {}
        for tf in LOAD_TFS:
            lo = max(t_a, elig_from[tf])
            lst = [t for t in acc[tf] if lo <= int(t["entry_close_ts"])]
            single[tf] = {"from": dt.datetime.fromtimestamp(lo, BJ).strftime("%Y-%m-%d"), **_metrics(lst, lo, t_b)}
            single[tf + "_full"] = _metrics(acc[tf], tf_ranges[tf]["min_ts"], t_b)
        # common window where 10m is eligible: compare P1 picks vs fixed 10m vs equal
        common_q = [qi for qi in range(n_q) if "10m" in elig[qi]]
        common = {}
        if common_q:
            p1picks = [rules["P1_PastBestTF_Trailing6m"]["per_quarter"][qi]["pick"] for qi in range(n_q)]
            common = {
                "quarters": [_qlabel(qs[qi]) for qi in common_q],
                "p1_sum_2t": round(sum(qmat[(qi, p1picks[qi])][0] for qi in common_q), 2),
                "fixed10m_sum_2t": round(sum(qmat[(qi, "10m")][0] for qi in common_q), 2),
                "equal_sum_2t": round(sum(np.mean([qmat[(qi, tf)][0] for tf in elig[qi]]) for qi in common_q), 2),
                "per_tf_sum_2t": {tf: round(sum(qmat[(qi, tf)][0] for qi in common_q), 2) for tf in LOAD_TFS if all(tf in elig[qi] for qi in common_q)},
            }
        p1 = rules["P1_PastBestTF_Trailing6m"]["metrics"]["sum_2t"]
        out[fam] = {
            "test_quarters": [_qlabel(q) for q in qs],
            "test_start": dt.datetime.fromtimestamp(t_a, BJ).strftime("%Y-%m-%d"),
            "test_years": round((t_b - t_a) / (365.25 * DAY), 3),
            "eligible_from": {tf: dt.datetime.fromtimestamp(elig_from[tf], BJ).strftime("%Y-%m-%d") for tf in LOAD_TFS},
            "rules": rules,
            "equal_all": eq_m,
            "random_tf": {"median": round(float(np.median(rand)), 2), "p20": round(float(np.percentile(rand, 20)), 2), "p80": round(float(np.percentile(rand, 80)), 2)},
            "p1_pctile_vs_random": _pctile(p1, rand),
            "p1b_pctile_vs_random": _pctile(rules["P1b_PastBestTF_ExpandingAnn"]["metrics"]["sum_2t"], rand),
            "verdict_p1": _verdict(p1, rand, extra_ok=p1 >= eq_m["sum_2t"]),
            "single_tf": single,
            "common_window_10m": common,
        }
    return out


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def repro_and_k1_checks(all_pools: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    j143 = json.loads((RUN143_DIR / "results_run143.json").read_text(encoding="utf-8"))["eval_table"]
    targets = {
        "NR_Base|3m10m|LC6": ("NR_Base", ("3m", "5m", "10m"), True),
        "NR_Base|3m10m|All15": ("NR_Base", ("3m", "5m", "10m"), False),
        "ZP_Base|5m10m|LC6": ("ZP_Base", ("5m", "10m"), True),
        "NR_Base|15m30m|LC6": ("NR_Base", ("15m", "30m"), True),
        "ZP_Base|15m30m|LC6": ("ZP_Base", ("15m", "30m"), True),
        "PG_A2_Base|15m": ("PG_A2", ("15m",), False),
        "PG_A2_Base|30m": ("PG_A2", ("30m",), False),
    }
    rep = {}
    for k, (fam, tfs, lc6) in targets.items():
        raw = [t for tf in tfs for t in all_pools.get(f"{fam}|{tf}", []) if (not lc6 or _root(t) in r143.LOWCOST6_ROOTS)]
        ev = r123.evaluate_standalone_account(raw, 0, CUTOFF_TS)
        ref = j143[k]["Full"]
        rep[k] = {"n": ev.get("n_trades", 0), "sum_2t": round(ev["net2t"]["sum_r"], 2) if ev.get("n_trades") else 0.0, "ref_n": ref["n_trades"], "ref_sum_2t": ref["net2t"]["sum_r"]}
        rep[k]["match"] = (rep[k]["n"] == rep[k]["ref_n"]) and abs(rep[k]["sum_2t"] - rep[k]["ref_sum_2t"]) < 0.05
    # K=1 per-symbol independence: random subsets, pre-filter vs re-filter
    rng = np.random.default_rng(SEED + 2)
    raw = [t for tf in ("3m", "5m", "10m") for t in all_pools.get(f"NR_Base|{tf}", [])]
    acc = r131._k1_select(raw)
    roots = sorted({_root(t) for t in raw})
    mism = 0
    for _ in range(5):
        sub = set(rng.choice(roots, 5, replace=False))
        a = len(r131._k1_select([t for t in raw if _root(t) in sub]))
        b = sum(1 for t in acc if _root(t) in sub)
        mism += int(a != b)
    return {"repro_vs_run143": rep, "repro_all_match": all(v["match"] for v in rep.values()), "k1_subset_mismatches": mism}


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _m(m: Dict[str, Any]) -> str:
    if not m.get("n"):
        return "`0笔`"
    return f"`{m['n']}笔 · 2t {m['sum_2t']:+.1f}R · 均 {m['avg_2t']:+.3f}R · D57 {m['ann_d57_pct']:+.1f}%/y · DD {m['max_dd_pct']:.1f}% · 等15%DD {m['eq15_ann_pct']:+.1f}% · PF {m['pf_d57']:.2f}`"


def build_report(doc: Dict[str, Any]) -> str:
    L = [
        "# Run 146 报告：滚动选品种与滚动选周期的选择偏差检验",
        "",
        f"- 数据截点 `{doc['cutoff_str']}` · 脚本 SHA `{doc['script_sha256']}` · 耗时 `{doc['elapsed_sec']}s` · 随机抽样 `{N_RANDOM}` 次（种子 `{SEED}`）· 训练最短 `{TRAIN_MIN_DAYS}` 天 · 季度调仓（北京时间）",
        f"- 自检：截断 `{doc['self_checks']['truncation_points']}` 点差 `{doc['self_checks']['truncation_diffs']}` / 镜像差 `{doc['self_checks']['symmetry_diffs']}`；Run 143 复现全部一致 = `{doc['checks']['repro_all_match']}`；K=1 子集不一致 `{doc['checks']['k1_subset_mismatches']}`；训练因果违例 `{sum(v['causal_violations'] for v in doc['part_a'].values())}`",
        "- `15m/30m Pre2025` 查看次数：本轮后累计 `3`。`3m~10m` 全为设计段数据。",
        "",
        "## Run 143 复现",
        "| 键 | 本轮 笔数 / 2tR | Run 143 | 一致 |",
        "|---|---|---|---|",
    ]
    for k, v in doc["checks"]["repro_vs_run143"].items():
        L.append(f"| `{k}` | `{v['n']} / {v['sum_2t']:+.2f}` | `{v['ref_n']} / {v['ref_sum_2t']:+.2f}` | `{v['match']}` |")
    L += ["", "## Part A：滚动选品种", "", "主指标 = 检验段扣 2t 净 R 之和（6 品种同规模可比）。判读：R1 > 0 且 ≥ Random6 第 80 百分位 = 通过；≤ 中位数 = 失败；其余不确定。", ""]
    L += ["| 桶 | 检验段 | R1 过去最好6（主） | R1b 近半年最好6 | R2 成本最低6 | Random6 中位 [P20, P80] | Fixed LC6（事后） | All15 | R1 判读 |", "|---|---|---|---|---|---|---|---|---|"]
    for b, v in doc["part_a"].items():
        R = v["rules"]
        L.append(
            f"| `{b}` | `{v['test_start']}` 起 `{v['test_years']:.2f}y` / `{len(v['test_quarters'])}` 季 | "
            f"`{R['R1_PastBest6_Expanding']['metrics']['sum_2t']:+.1f}R` (P`{v['r1_pctile_vs_random']}`) | "
            f"`{R['R1b_PastBest6_Trailing6m']['metrics']['sum_2t']:+.1f}R` (P`{v['r1b_pctile_vs_random']}`) | "
            f"`{R['R2_LowestCost6']['metrics']['sum_2t']:+.1f}R` (P`{v['r2_pctile_vs_random']}`) | "
            f"`{v['random6']['median']:+.1f}` [`{v['random6']['p20']:+.1f}`, `{v['random6']['p80']:+.1f}`] | "
            f"`{v['fixed_lc6']['sum_2t']:+.1f}R` (P`{v['fixed_lc6_pctile_vs_random']}`) | `{v['all15']['sum_2t']:+.1f}R` | **{v['verdict_r1']}** |"
        )
    L += ["", "### 账户明细（检验段）", "| 桶 | 组 | 指标 |", "|---|---|---|"]
    for b, v in doc["part_a"].items():
        for rn, rv in v["rules"].items():
            L.append(f"| `{b}` | `{rn}` | {_m(rv['metrics'])}（选后重跑 K=1：`{rv['exact_k1_n']}笔 / {rv['exact_k1_sum_2t']:+.1f}R`） |")
        L.append(f"| `{b}` | `Fixed_LC6` | {_m(v['fixed_lc6'])} |")
        L.append(f"| `{b}` | `All15` | {_m(v['all15'])} |")
    L += ["", "### R1 每季选中名单与结果", "| 桶 | 季 | 选中 | 与 LC6 重合 | 笔数 | 2tR |", "|---|---|---|---:|---:|---:|"]
    for b, v in doc["part_a"].items():
        for pq in v["rules"]["R1_PastBest6_Expanding"]["per_quarter"]:
            L.append(f"| `{b}` | `{pq['q']}` | `{', '.join(pq['picks'])}` | `{pq['lc6_overlap']}/6` | `{pq['n']}` | `{pq['sum_2t']:+.1f}` |")
    L += ["", "### 检验段逐品种扣 2t 净 R（K=1 后）", "| 桶 | " + " | ".join(doc["roots_short"]) + " |", "|---|" + "---:|" * len(doc["roots_short"])]
    for b, v in doc["part_a"].items():
        L.append(f"| `{b}` | " + " | ".join(f"{v['per_symbol_test_sum_2t'][r]:+.1f}" for r in doc["roots_short"]) + " |")

    L += ["", "## Part B：滚动选周期（P-G10m 齿轮）", "", "判读：P1 > 0、≥ EqualAll、≥ RandomTF 第 80 百分位 = 通过；≤ RandomTF 中位数 = 失败；其余不确定。", ""]
    L += ["| 版本 | 检验段 | P1 近半年最好周期（主） | P1b 年化最好周期 | EqualAll | RandomTF 中位 [P20, P80] | P1 判读 |", "|---|---|---|---|---|---|---|"]
    for f, v in doc["part_b"].items():
        R = v["rules"]
        L.append(
            f"| `{f}` | `{v['test_start']}` 起 `{v['test_years']:.2f}y` / `{len(v['test_quarters'])}` 季 | "
            f"`{R['P1_PastBestTF_Trailing6m']['metrics']['sum_2t']:+.1f}R` (P`{v['p1_pctile_vs_random']}`) | "
            f"`{R['P1b_PastBestTF_ExpandingAnn']['metrics']['sum_2t']:+.1f}R` (P`{v['p1b_pctile_vs_random']}`) | "
            f"`{v['equal_all']['sum_2t']:+.1f}R` | `{v['random_tf']['median']:+.1f}` [`{v['random_tf']['p20']:+.1f}`, `{v['random_tf']['p80']:+.1f}`] | **{v['verdict_p1']}** |"
        )
    for f, v in doc["part_b"].items():
        L += ["", f"### `{f}` 每季选择", "| 季 | 可选周期 | P1 选 | 笔数 | 2tR | P1b 选 |", "|---|---|---|---:|---:|---|"]
        for a, bq in zip(v["rules"]["P1_PastBestTF_Trailing6m"]["per_quarter"], v["rules"]["P1b_PastBestTF_ExpandingAnn"]["per_quarter"]):
            L.append(f"| `{a['q']}` | `{', '.join(a['eligible'])}` | `{a['pick']}` | `{a['n']}` | `{a['sum_2t']:+.1f}` | `{bq['pick']}` |")
        L += ["", f"`{f}` 各周期单独（检验段内、可选之后 / 全历史）：", "| 周期 | 可选起 | 检验段 | 全历史 |", "|---|---|---|---|"]
        for tf in LOAD_TFS:
            s = v["single_tf"][tf]
            L.append(f"| `{tf}` | `{v['eligible_from'][tf]}` | {_m(s)} | {_m(v['single_tf'][tf + '_full'])} |")
        c = v["common_window_10m"]
        if c:
            L.append("")
            L.append(f"`{f}` 10m 可选后的共同窗口 `{', '.join(c['quarters'])}`：P1 `{c['p1_sum_2t']:+.1f}R` · 固定 10m（事后）`{c['fixed10m_sum_2t']:+.1f}R` · EqualAll `{c['equal_sum_2t']:+.1f}R` · 各周期 " + " / ".join(f"`{k} {x:+.1f}`" for k, x in c["per_tf_sum_2t"].items()))
    L.append("")
    return "\n".join(L)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    sc = r143.run_self_checks()
    print(f"[Run 146] self-check {sc}")
    cost_table = r123.load_full_cost_table()
    roots = sorted(cost_table.keys())
    with Pool(processes=min(8, os.cpu_count() or 4, len(roots))) as pool:
        outs = pool.map(process_symbol_worker, [(r, cost_table[r]) for r in roots])
    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_ranges: Dict[str, Dict[str, int]] = {}
    for w in outs:
        for tf, (lo, hi) in w["tf_meta"].items():
            cur = tf_ranges.setdefault(tf, {"min_ts": lo, "max_ts": hi})
            cur["min_ts"] = min(cur["min_ts"], lo)
            cur["max_ts"] = max(cur["max_ts"], hi)
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)
    print(f"[Run 146] trades generated in {time.time() - t0:.1f}s")
    checks = repro_and_k1_checks(all_pools)
    print(f"[Run 146] repro match={checks['repro_all_match']} k1_mism={checks['k1_subset_mismatches']}")
    part_a = run_part_a(all_pools, tf_ranges, roots, cost_table)
    part_b = run_part_b(all_pools, tf_ranges)
    doc = {
        "run": "146",
        "cutoff_str": CUTOFF_STR,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 1),
        "self_checks": sc,
        "checks": checks,
        "tf_ranges": {k: {"min": dt.datetime.fromtimestamp(v["min_ts"], BJ).isoformat(), "max": dt.datetime.fromtimestamp(v["max_ts"], BJ).isoformat()} for k, v in tf_ranges.items()},
        "roots_short": [r.split(".")[1] for r in roots],
        "quasi_oos_15m30m_pre2025_look_count": 3,
        "part_a": part_a,
        "part_b": part_b,
    }
    (RUN_DIR / "results_run146.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(build_report(doc), encoding="utf-8")
    print(f"[Run 146] done in {doc['elapsed_sec']}s")


if __name__ == "__main__":
    main()
