#!/usr/bin/env python3
"""
Run 57（Claude）补充探针，复用 probe_run56.py 的函数与口径（同一数据截点、扣 2 tick、小周期止损 ≥14 tick）。

E1 "强 K 对照"：齿轮的优势是几何形状，还是只是"趋势环境里一根顺势收强的 K"？
   在环境层（C1）成立、且这根 K 顺势收在 MA3/5/10 之外、实体 ≥ 0.2 ATR 的 K 上随机入场（= 齿轮触发里的"K 线方向 + 实体"那部分），
   其余同 P1（同止损、同离场、同冷却、按 (品种, 周期) 配同样笔数，SEEDS 个 seed）
E2 进主干门槛（D-16）分部件：现役 + 只加 120m 齿轮 / 现役 + 只加 1d/2d 下钻组 / 现役 + 两者
   注意：120m 和下钻组都是看过 Run 56 / Run 57 结果后挑出来的，属于事后挑选，只能当"下一轮事先登记的候选"，不能直接并入
输出 probe_extra_results.json。
"""

from __future__ import annotations

import bisect
import json
import math
import os
import random
import time
from collections import defaultdict
from typing import Any

import probe_run56 as P  # 导入即安装数据截点（repro_with_cutoff），并加载 run56_copy / run48_current_copy

r56, r48 = P.r56, P.r48
ROOT, HERE = P.ROOT, P.HERE
data_adapter = P.data_adapter


def strong_bar(prep: dict[str, Any], idx: int, side: int) -> bool:
    O, C, A, M = prep["O"], prep["C"], prep["A"], prep["M"]
    pb = [M[p][idx] for p in (3, 5, 10)]
    if any(v is None for v in pb) or A[idx] is None or A[idx] <= 0:
        return False
    body = side * (C[idx] - O[idx]) / A[idx]
    beyond = (C[idx] > O[idx] and C[idx] >= max(pb)) if side > 0 else (C[idx] < O[idx] and C[idx] <= min(pb))
    return beyond and body >= 0.20


def gate(acc_ml: list[dict[str, Any]], acc_comb: list[dict[str, Any]]) -> dict[str, Any]:
    def uid(r):
        return (r["src"], r["code"], r["micro_tf"], r["entry_close_ts"], r["side"], r.get("pair", ""), r.get("gear"))

    ids_ml, ids_comb = {uid(r) for r in acc_ml}, {uid(r) for r in acc_comb}
    added = [r for r in acc_comb if uid(r) not in ids_ml]
    displaced = [r for r in acc_ml if uid(r) not in ids_comb]
    clusters: dict[tuple[str, str], float] = defaultdict(float)
    by_period: dict[str, float] = defaultdict(float)
    for r in acc_comb:
        clusters[P.week_key(r)] += r["net_r"]
        by_period[r56.period_of(r["open_ts"])] += r["net_r"]
    for r in acc_ml:
        clusters[P.week_key(r)] -= r["net_r"]
        by_period[r56.period_of(r["open_ts"])] -= r["net_r"]
    G = len(clusters)
    delta = sum(clusters.values())
    mu = delta / G if G else 0.0
    se = math.sqrt(G / (G - 1) * sum((v - mu) ** 2 for v in clusters.values())) if G > 1 else 0.0
    m_ml, m_c = P.mstats(acc_ml), P.mstats(acc_comb)
    out = {
        "n_combined": m_c["n"],
        "sum_combined_R": m_c["sum"],
        "affected_trades": len(added) + len(displaced),
        "added_trades": len(added),
        "displaced_mainline_trades": len(displaced),
        "delta_sum_R": round(delta, 2),
        "delta_cluster_se_R": round(se, 2),
        "z": round(delta / se, 2) if se else None,
        "delta_unseen7_R": round(sum(v for (c, _w), v in clusters.items() if c in P.UNSEEN), 2),
        "delta_by_period_R": {k: round(v, 2) for k, v in sorted(by_period.items())},
        "dd_mainline_R": m_ml["maxDD_R"],
        "dd_combined_R": m_c["maxDD_R"],
        "dd_ratio": round(m_c["maxDD_R"] / m_ml["maxDD_R"], 3) if m_ml["maxDD_R"] else None,
    }
    out["pass_n30"] = out["affected_trades"] >= 30
    out["pass_z2"] = bool(out["z"] is not None and out["z"] >= 2.0)
    out["pass_unseen"] = out["delta_unseen7_R"] > 0
    out["pass_dd"] = bool(out["dd_ratio"] is not None and out["dd_ratio"] <= 1.2)
    out["pass_all"] = all(out[k] for k in ("pass_n30", "pass_z2", "pass_unseen", "pass_dd"))
    return out


def main() -> None:
    t0 = time.time()
    seeds = P.SEEDS
    strat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    strong_pool: dict[tuple[str, str], list[tuple[int, int]]] = {}
    loaded: dict[tuple[str, str], tuple[Any, Any, float]] = {}
    raw_sig_macro: dict[str, dict[str, list[tuple[int, int, int]]]] = defaultdict(lambda: defaultdict(list))
    for code, _name, tick in r56.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        tick = float(tick)
        for tf in P.SCAN_TFS:
            try:
                raw = data_adapter.bars(ROOT, sym, tf, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
                bars = [b for b in raw if b.get("is_complete", True)]
                if len(bars) < 70:
                    continue
                prep = r56.prepare_series(bars)
            except Exception:
                continue
            sec = r56.TF_SECONDS[tf]
            for s in r56.generate_single_chart_signals(prep, bars, tf, tick, enabled_gears=(2, 3, 1), loose_mode=False):
                sim = r56.simulate_exit_x2(s, prep, bars, max_bars=48)
                strat[tf].append(P.make_rec(code, tf, s, sim, tick, "gear"))
                if tf in ("1d", "2d"):
                    e_close = int(s["entry_ts"]) + sec
                    raw_sig_macro[code][tf].append((e_close, e_close + 5 * sec, s["side"]))
            n, H, L, A = prep["n"], prep["H"], prep["L"], prep["A"]
            pool = []
            for idx in range(65, n - 1):
                if not prep["valid"][idx] or A[idx] is None or A[idx] <= 0 or H[idx] <= L[idx]:
                    continue
                sd = P.env_side(prep, idx)
                if sd != 0 and strong_bar(prep, idx, sd):
                    pool.append((idx, sd))
            strong_pool[(code, tf)] = pool
            loaded[(code, tf)] = (prep, bars, tick)
        print(f"[{time.time() - t0:5.0f}s] {code} scanned", flush=True)

    cache: dict[tuple[str, str], dict[int, dict[str, Any]]] = defaultdict(dict)

    def rec_at(code, tf, idx, side):
        c = cache[(code, tf)]
        if idx not in c:
            prep, bars, tick = loaded[(code, tf)]
            s = P.entry_at(prep, bars, idx, side, tick)
            c[idx] = P.make_rec(code, tf, s, r56.simulate_exit_x2(s, prep, bars, max_bars=48), tick, "strong_bar_random")
        return c[idx]

    def draw(code, tf, target, rng):
        pool = strong_pool.get((code, tf), [])
        if target <= 0 or not pool:
            return []
        n = loaded[(code, tf)][0]["n"]
        blocked = bytearray(n + 12)
        order = list(range(len(pool)))
        rng.shuffle(order)
        out = []
        for j in order:
            idx, side = pool[j]
            if blocked[idx]:
                continue
            for k in range(max(0, idx - 5), min(n, idx + 6)):
                blocked[k] = 1
            r = rec_at(code, tf, idx, side)
            if P.passes_stop(r):
                out.append(r)
                if len(out) >= target:
                    break
        return out

    e1: dict[str, Any] = {}
    pool_by_seed: list[list[dict[str, Any]]] = [[] for _ in range(seeds)]
    for tf in P.SCAN_TFS:
        srecs = [r for r in strat[tf] if P.passes_stop(r)]
        if not srecs:
            continue
        targets = defaultdict(int)
        for r in srecs:
            targets[r["code"]] += 1
        means = []
        short = 0
        for seed in range(seeds):
            rng = random.Random(5000 + 1000 * seed)
            picked = []
            for code in sorted(targets):
                got = draw(code, tf, targets[code], rng)
                short += max(0, targets[code] - len(got))
                picked.extend(got)
            if picked:
                means.append(sum(p["net_r"] for p in picked) / len(picked))
            if tf in P.POOL_TFS:
                pool_by_seed[seed].extend(picked)
        ms = P.mstats(srecs)
        e1[tf] = {
            "strategy_mean": ms["mean"],
            "strategy_n": ms["n"],
            "strong_bar_random": P.summarize_seeds(ms["mean"], means),
            "strong_bar_pool_size": sum(len(strong_pool.get((c, tf), [])) for c in targets),
            "avg_shortfall_per_seed": round(short / seeds, 1),
        }
        print(f"[{time.time() - t0:5.0f}s] E1 {tf:4s} strat={ms['mean']:+.3f} strong_bar_rand={e1[tf]['strong_bar_random'].get('rand_mean')} "
              f"z={e1[tf]['strong_bar_random'].get('z')}", flush=True)
    # ---------------- E2 门槛分部件 ----------------
    def gear_pool(tfs):
        return [r for tf in tfs for r in strat[tf] if P.passes_stop(r)]

    acct_strat = r56.filter_safe_pyramiding_per_symbol(gear_pool(P.POOL_TFS))
    rand_sums = [sum(r["net_r"] for r in r56.filter_safe_pyramiding_per_symbol(pool_by_seed[s])) for s in range(seeds)]
    e1_account = P.summarize_seeds(P.mstats(acct_strat)["sum"], rand_sums)
    print(f"[{time.time() - t0:5.0f}s] E1 account 10m~120m strat_sum={e1_account['strat_mean']} strong_bar_rand_sum={e1_account['rand_mean']} z={e1_account['z']}", flush=True)

    micro_pool = [r for mtf in ("60m", "30m", "15m") for r in strat[mtf] if not (mtf in ("30m", "15m") and r["stop_ticks"] < P.MIN_STOP)]

    def in_win(r):
        for utf in ("1d", "2d"):
            for w0, w1, ws in raw_sig_macro[r["code"]][utf]:
                if ws == r["side"] and w0 <= r["entry_close_ts"] <= w1:
                    return True
        return False

    drill = [r for r in micro_pool if in_win(r)]
    cands = []
    for code, _name, tick in r48.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        sector = r48.get_symbol_sector_v51(sym)
        for mtf, utf in P.LIVE_PAIRS:
            ds_M, ds_m, pM, pm, mp = r48.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
            r48.ensure_long_mas_v46(pM, (120, 168, 300))
            mac_times = [b["time"] for b in ds_M]
            for tr in r48.generate_clean_signals(pM, pm, ds_M, ds_m, mp, "D3_Minimal_Combo", "F2_anti_chop", float(tick)):
                T_closed = bisect.bisect_right(mac_times, ds_m[tr["entry_idx"]]["time"]) - 2
                rv = r48.compute_macro_river_state_v49(pM, T_closed, tr["side"])
                base = {**tr, **rv, "sym": sym, "symbol": sym, "sector": sector, "micro_tf": utf, "pair": f"{mtf}->{utf}", "tick_size": float(tick)}
                cands.append(r48.simulate_exit_with_daily_mtm_v51(base, pm, ds_m, 48, "none"))
    ml = []
    for t in cands:
        if t["micro_tf"] in P.SMALL and float(t["stop_ticks"]) < P.MIN_STOP:
            continue
        if t.get("river_state") == "counter_river_headwind":
            continue
        ml.append({
            "code": t["sym"].split("@", 1)[1], "micro_tf": t["micro_tf"], "side": t["side"], "gear": 0,
            "open_ts": int(t["entry_close_ts"]) - r56.TF_SECONDS[t["micro_tf"]],
            "entry_close_ts": int(t["entry_close_ts"]), "exit_close_ts": int(t["exit_close_ts"]),
            "breakeven_close_ts": t.get("breakeven_close_ts"),
            "net_r": round(float(t["ret_r"]) - 2.0 * float(t["cost_1t_r"]), 4), "stop_ticks": float(t["stop_ticks"]),
            "pair": t["pair"], "src": "ML",
        })
    acc_ml = r56.filter_safe_pyramiding_per_symbol(ml)
    variants = {
        "ML_plus_all_gears_10m_120m": gear_pool(P.POOL_TFS),
        "ML_plus_gears_120m_only": gear_pool(["120m"]),
        "ML_plus_drill_1d2d": drill,
        "ML_plus_120m_and_drill": gear_pool(["120m"]) + [r for r in drill],
    }
    e2 = {"mainline_alone": {k: P.mstats(acc_ml)[k] for k in ("n", "sum", "mean", "maxDD_R")}}
    for name, extra in variants.items():
        seen, uniq = set(), []
        for r in extra:  # 120m 与下钻组不重叠（下钻组只有 15m~60m），去重只是保险
            key = (r["code"], r["micro_tf"], r["entry_close_ts"], r["side"])
            if key not in seen:
                seen.add(key)
                uniq.append(r)
        acc_c = r56.filter_safe_pyramiding_per_symbol(ml + uniq)
        e2[name] = gate(acc_ml, acc_c)
        print(f"[{time.time() - t0:5.0f}s] E2 {name:28s} delta={e2[name]['delta_sum_R']:+8.1f} z={e2[name]['z']} "
              f"dd={e2[name]['dd_ratio']} unseen={e2[name]['delta_unseen7_R']:+.1f} pass={e2[name]['pass_all']}", flush=True)

    out = {
        "meta": {"cut_wall_beijing": os.environ.get("CUT_WALL"), "seeds": seeds, "seconds": round(time.time() - t0, 1)},
        "E1_strong_bar_baseline_per_tf": e1,
        "E1_strong_bar_baseline_account_10m_120m_sum": e1_account,
        "E2_gate_by_component": e2,
    }
    (HERE / "probe_extra_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"saved probe_extra_results.json in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
