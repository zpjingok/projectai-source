"""Run the Daily Aesthetic Review Scorer backtest across all 15 Tianqin Index Varieties x 18 Timeframes (270 datasets, 1,046,610 bars)."""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from aesthetic import k_evidence, scorer
from aesthetic.candidate_cache import CacheBudget, CandidateCache
from aesthetic.candidates import CANDIDATE_GENERATOR_VERSION, DEDUP_BARS, dataset_candidates
from aesthetic.source_cache import SourceSession
from engine import prepare_series, simulate_trades, summarize_trades
from run_aesthetic_scorer_backtest import ORDERED_TFS, load_latest_model

VARIANTS = (
    "1_raw_scorer_085",
    "2_raw_scorer_090",
    "3_ma_only_085",
    "4_sweet_0_08atr",
    "5_sweet_crisp_pb",
    "6_sweet_crisp_chase_veto",
    "7_sweet_crisp_impact_k",
)

TF_BUCKETS = {
    "ultra_short_1m_3m": {"1m", "3m"},
    "intraday_sweet_5m_30m": {"5m", "10m", "15m", "30m"},
    "hourly_60m_240m": {"60m", "120m", "240m"},
    "daily_plus_1d_1mo": {"1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo"},
    "execute_le_60m": {"1m", "3m", "5m", "10m", "15m", "30m", "60m"},
}


def run_one_symbol(contract: dict[str, Any]) -> dict[str, Any]:
    sym = contract["symbol"]
    cid = contract["id"]
    name = contract["name"]
    avail_tfs = set(contract.get("timeframes") or [])

    model, _ = load_latest_model(PROJECT_ROOT)
    k_bundle = k_evidence.templates_for(PROJECT_ROOT)
    cols = model["columns"]
    mean_sim = float(model["mean"][cols.index("support_similarity")])

    state = PROJECT_ROOT / "runtime" / "state" / "aesthetic"
    budget = CacheBudget(state)
    cache = CandidateCache(state / "candidates-v1", budget=budget)

    def load_ds(c_id: str, tf: str) -> dict[str, Any]:
        s_name = c_id.split(":", 1)[1]
        b = data_adapter.bars(PROJECT_ROOT, s_name, tf, contract_id=c_id, copy_result=False)
        return {"contract_id": c_id, "timeframe": tf, "dataset_id": b.get("dataset_id"), "bars": b["bars"]}

    session = SourceSession(PROJECT_ROOT, load_ds, state / "sources-v1", budget, source_provider=True)

    trades_by_tf_var: dict[str, dict[str, list[dict[str, Any]]]] = {}
    total_bars = 0
    total_cands = 0

    for tf in ORDERED_TFS:
        if tf not in avail_tfs:
            continue
        ds = load_ds(cid, tf)
        bars = ds["bars"]
        total_bars += len(bars)
        prep = prepare_series(bars)
        n = prep["n"]
        O, H, L, C, A, cr = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"], prep["contig_run"]

        consec = {1: [0] * n, -1: [0] * n}
        imp_k = {1: [False] * n, -1: [False] * n}
        for s in (1, -1):
            cb = 0
            for i in range(n):
                if cr[i] == 0:
                    cb = 0
                    continue
                bs = s * (C[i] - O[i])
                rng = H[i] - L[i]
                cb = cb + 1 if bs > 0 else 0
                consec[s][i] = cb
                if A[i] and A[i] > 0 and bs >= 0.30 * A[i] and rng > 0 and (bs / rng) >= 0.45:
                    imp_k[s][i] = True

        cands, _, _ = cache.sample_or_build(
            session, dataset_candidates, sample_seed="all", limit=10_000_000,
            contract_id=cid, timeframe=tf,
            generator_version=CANDIDATE_GENERATOR_VERSION, dedup_bars=DEDUP_BARS, refresh_stats=False,
        )
        total_cands += len(cands)

        k_ctx = None
        k_map: dict[tuple[int, str], float] = {}
        by_v_bar: dict[str, dict[tuple[int, int], tuple[float, dict[str, Any]]]] = {v: {} for v in VARIANTS}

        for c in cands:
            idx = c["index"]
            if idx < 0 or idx >= n:
                continue
            d = c["direction"]
            s = 1 if d == "long" else -1

            # Check MA-only score (>= 0.85)
            c_ma = dict(c)
            c_ma["support_similarity"] = mean_sim
            sc_ma = scorer.score(model, c_ma)
            if sc_ma >= 0.85:
                prev = by_v_bar["3_ma_only_085"].get((idx, s))
                if prev is None or sc_ma > prev[0]:
                    by_v_bar["3_ma_only_085"][(idx, s)] = (sc_ma, c_ma)

            # Check upper bound for full score >= 0.85
            c_ub = dict(c)
            c_ub["support_similarity"] = 1.0
            if scorer.score(model, c_ub) < 0.85:
                continue

            key = (idx, d)
            if key not in k_map:
                if k_ctx is None:
                    k_ctx = k_evidence.prepare_context(ds)
                k_map[key] = float(
                    k_evidence.enrich_candidate(c, ds, k_bundle, context=k_ctx).get("support_similarity", 0.0) or 0.0
                )

            cf = dict(c)
            cf["support_similarity"] = k_map[key]
            sc = scorer.score(model, cf)
            if sc < 0.85:
                continue

            f = cf["features"]
            dist = f["close_minus_slow_atr"]
            pb_len = f["s_pullback_len"]
            s_pres = f["s_present"]

            cond_sweet = (0.0 <= dist <= 0.80) and (s_pres == 1.0)
            cond_crisp = cond_sweet and (1.0 <= pb_len <= 3.0)
            cond_chase = cond_crisp and (consec[s][idx] < 3)
            cond_imp = cond_chase and imp_k[s][idx]

            flags = {
                "1_raw_scorer_085": True,
                "2_raw_scorer_090": sc >= 0.90,
                "4_sweet_0_08atr": cond_sweet,
                "5_sweet_crisp_pb": cond_crisp,
                "6_sweet_crisp_chase_veto": cond_chase,
                "7_sweet_crisp_impact_k": cond_imp,
            }
            for v, ok in flags.items():
                if ok:
                    prev = by_v_bar[v].get((idx, s))
                    if prev is None or sc > prev[0]:
                        by_v_bar[v][(idx, s)] = (sc, cf)

        trades_by_tf_var[tf] = {}
        for v in VARIANTS:
            l_sigs, s_sigs = [], []
            for (idx, s), (sc, cf) in sorted(by_v_bar[v].items()):
                if (idx, -s) in by_v_bar[v] and by_v_bar[v][(idx, -s)][0] >= sc:
                    continue
                sig = {"t": idx, "s": s, "tag": v, "j_star": cf["s_period"], "S_t": round(sc, 4)}
                if s == 1:
                    l_sigs.append(sig)
                else:
                    s_sigs.append(sig)
            sim = simulate_trades(prep, l_sigs, s_sigs, exit_mode="default_plus_ma3x5")
            for tr in sim["trades"]:
                tr["symbol"] = sym
                tr["timeframe"] = tf
            trades_by_tf_var[tf][v] = sim["trades"]

        data_adapter.clear_caches()

    return {
        "symbol": sym,
        "name": name,
        "total_bars": total_bars,
        "total_cands": total_cands,
        "trades_by_tf_var": trades_by_tf_var,
    }


def main() -> None:
    t0 = time.time()
    tq_contracts = [c for c in data_adapter.contracts(PROJECT_ROOT) if c["source"] == "Tianqin"]
    index_contracts = [c for c in tq_contracts if c["symbol"].startswith("KQ.i@") or c["symbol"].startswith("SSE.")]

    workers = min(6, os.cpu_count() or 4)
    print(f"Running 15 Tianqin Index Varieties across {workers} workers...")
    with ProcessPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(run_one_symbol, index_contracts))

    elapsed = time.time() - t0
    total_bars = sum(r["total_bars"] for r in results)
    total_cands = sum(r["total_cands"] for r in results)

    all_trades: dict[str, list[dict[str, Any]]] = {v: [] for v in VARIANTS}
    bucket_trades: dict[str, dict[str, list[dict[str, Any]]]] = {
        b: {v: [] for v in VARIANTS} for b in TF_BUCKETS
    }
    tf_trades: dict[str, dict[str, list[dict[str, Any]]]] = {
        tf: {v: [] for v in VARIANTS} for tf in ORDERED_TFS
    }
    sym_summary: dict[str, dict[str, Any]] = {}

    for r in results:
        sym = r["symbol"]
        sym_summary[sym] = {"name": r["name"], "all_18": {}, "sweet_5m_30m": {}}
        sym_all = {v: [] for v in VARIANTS}
        sym_sweet = {v: [] for v in VARIANTS}
        for tf, vmap in r["trades_by_tf_var"].items():
            for v, trs in vmap.items():
                all_trades[v].extend(trs)
                tf_trades[tf][v].extend(trs)
                sym_all[v].extend(trs)
                if tf in TF_BUCKETS["intraday_sweet_5m_30m"]:
                    sym_sweet[v].extend(trs)
                for b_name, b_tfs in TF_BUCKETS.items():
                    if tf in b_tfs:
                        bucket_trades[b_name][v].extend(trs)
        for v in VARIANTS:
            st_a = summarize_trades(sym_all[v])
            st_w = summarize_trades(sym_sweet[v])
            sym_summary[sym]["all_18"][v] = {k: val for k, val in st_a.items() if k != "trades"}
            sym_summary[sym]["sweet_5m_30m"][v] = {k: val for k, val in st_w.items() if k != "trades"}

    print(f"\n=========================================================================")
    print(f" 审美复核打分器 · 天勤 15 个指数品种 × 18 周期 ({total_bars:,} 根 K 线, {total_cands:,} 个候选) 全宇宙回测结果 ({elapsed:.1f}s)")
    print(f"=========================================================================")

    def print_table(title: str, tmap: dict[str, list[dict[str, Any]]]) -> None:
        print(f"\n--- {title} ---")
        print("Variant                  | Trades |     Long/Short | WinRate |  AvgRet% |  SumRet% |     PF | Payoff |  AvgATR")
        for v in VARIANTS:
            st = summarize_trades(tmap[v])
            ls = f"{st['long_count']}/{st['short_count']}"
            print(
                f"{v:24s} | {st['count']:6d} | {ls:>14s} | {st['win_rate']*100:6.1f}% | "
                f"{st['avg_ret_pct']*100:7.3f}% | {st['sum_ret_pct']*100:7.2f}% | {st['profit_factor']:6.2f} | "
                f"{st['payoff_ratio']:6.2f} | {st['avg_ret_atr']:7.3f}"
            )

    print_table("1A. 15 个指数品种 · 全 18 周期汇总", all_trades)
    print_table("1B. 15 个指数品种 · H1(60m)及以下执行级别汇总 (依 AGENTS.md)", bucket_trades["execute_le_60m"])
    print_table("1C. 15 个指数品种 · 主力波段周期 (5m / 10m / 15m / 30m) 汇总", bucket_trades["intraday_sweet_5m_30m"])
    print_table("1D. 15 个指数品种 · 小时级波段周期 (60m / 120m / 240m) 汇总", bucket_trades["hourly_60m_240m"])
    print_table("1E. 15 个指数品种 · 日线及以上大周期 (1d ~ 1mo) 汇总", bucket_trades["daily_plus_1d_1mo"])
    print_table("1F. 15 个指数品种 · 超短噪音周期 (1m / 3m) 汇总", bucket_trades["ultra_short_1m_3m"])

    print("\n--- 2. 15 个指数品种 · 主力波段 (5m~30m) 逐品种对比: 原版打分 vs 甜区紧凑回调 vs +防追高+影响力K ---")
    print("Symbol          | Name           | Raw085# | Raw085Sum% | RawPF | CrispPB# | CrispPBSum% | CrispPF | +ImpK# | +ImpKWR | +ImpKSum% | +ImpKPF")
    p_raw = p_crisp = p_imp = 0
    for r in results:
        sym = r["symbol"]
        nm = r["name"][:10]
        s1 = sym_summary[sym]["sweet_5m_30m"]["1_raw_scorer_085"]
        s5 = sym_summary[sym]["sweet_5m_30m"]["5_sweet_crisp_pb"]
        s7 = sym_summary[sym]["sweet_5m_30m"]["7_sweet_crisp_impact_k"]
        if s1["sum_ret_pct"] > 0:
            p_raw += 1
        if s5["sum_ret_pct"] > 0:
            p_crisp += 1
        if s7["sum_ret_pct"] > 0:
            p_imp += 1
        print(
            f"{sym:15s} | {nm:14s} | {s1['count']:7d} | {s1['sum_ret_pct']*100:9.2f}% | {s1['profit_factor']:5.2f} | "
            f"{s5['count']:8d} | {s5['sum_ret_pct']*100:10.2f}% | {s5['profit_factor']:7.2f} | "
            f"{s7['count']:6d} | {s7['win_rate']*100:6.1f}% | {s7['sum_ret_pct']*100:8.2f}% | {s7['profit_factor']:7.2f}"
        )
    print(f"5m~30m 盈利品种数占比 (15品种中): Raw085={p_raw}/15, CrispPB={p_crisp}/15, +ImpactK={p_imp}/15")

    print("\n--- 3. 15 个指数品种 · 按 18 个周期逐一对比 ---")
    print("TF    | Raw085# | RawWR | RawSum% | RawPF | Sweet08# | SweetSum% | SweetPF | +ImpK# | +ImpKWR | +ImpKSum% | +ImpKPF")
    for tf in ORDERED_TFS:
        s1 = summarize_trades(tf_trades[tf]["1_raw_scorer_085"])
        s4 = summarize_trades(tf_trades[tf]["4_sweet_0_08atr"])
        s7 = summarize_trades(tf_trades[tf]["7_sweet_crisp_impact_k"])
        print(
            f"{tf:5s} | {s1['count']:7d} | {s1['win_rate']*100:4.1f}% | {s1['sum_ret_pct']*100:6.1f}% | {s1['profit_factor']:5.2f} | "
            f"{s4['count']:8d} | {s4['sum_ret_pct']*100:8.1f}% | {s4['profit_factor']:7.2f} | "
            f"{s7['count']:6d} | {s7['win_rate']*100:6.1f}% | {s7['sum_ret_pct']*100:8.2f}% | {s7['profit_factor']:7.2f}"
        )

    out_json = Path(__file__).resolve().parent / "full_tianqin_aesthetic_scorer_results.json"
    out_json.write_text(
        json.dumps(
            {
                "total_bars": total_bars,
                "total_cands": total_cands,
                "all_18_summary": {
                    v: {k: val for k, val in summarize_trades(all_trades[v]).items() if k != "trades"}
                    for v in VARIANTS
                },
                "buckets_summary": {
                    b: {
                        v: {k: val for k, val in summarize_trades(bucket_trades[b][v]).items() if k != "trades"}
                        for v in VARIANTS
                    }
                    for b in TF_BUCKETS
                },
                "by_symbol": sym_summary,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
