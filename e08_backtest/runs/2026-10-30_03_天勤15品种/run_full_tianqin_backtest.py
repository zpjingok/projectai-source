"""Run e08 Original vs Fixed Variants across all 15 Tianqin Index Varieties (270 datasets) + 6 Specific Contracts."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from engine import E08Params, prepare_series, simulate_trades, summarize_trades
from run_p_fixed_comparison import ORDERED_TFS, compute_fixed_variants

VARIANTS = (
    "1_orig_core",
    "2_fix1_ma3_sync",
    "3_fix2_e7_hold20",
    "4_fix12_ma3_hold20",
    "5_fix12_ma3_hold35",
    "6_adaptive_depth_sync",
)

TF_BUCKETS = {
    "ultra_short_1m_3m": {"1m", "3m"},
    "intraday_sweet_5m_30m": {"5m", "10m", "15m", "30m"},
    "hourly_60m_240m": {"60m", "120m", "240m"},
    "daily_plus_1d_1mo": {"1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo"},
    "execute_le_60m": {"1m", "3m", "5m", "10m", "15m", "30m", "60m"},
}


def main() -> None:
    params = E08Params()
    tq_contracts = [c for c in data_adapter.contracts(PROJECT_ROOT) if c["source"] == "Tianqin"]

    # Separate 15 index varieties vs 6 specific delivery contracts
    index_contracts = [c for c in tq_contracts if c["symbol"].startswith("KQ.i@") or c["symbol"].startswith("SSE.")]
    specific_contracts = [c for c in tq_contracts if c not in index_contracts]

    print(f"Loaded {len(index_contracts)} index contracts and {len(specific_contracts)} specific contracts.")

    # Storage for 15 index contracts
    idx_trades_all: dict[str, list[dict[str, Any]]] = {v: [] for v in VARIANTS}
    idx_trades_by_bucket: dict[str, dict[str, list[dict[str, Any]]]] = {
        b: {v: [] for v in VARIANTS} for b in TF_BUCKETS
    }
    idx_trades_by_tf: dict[str, dict[str, list[dict[str, Any]]]] = {
        tf: {v: [] for v in VARIANTS} for tf in ORDERED_TFS
    }
    idx_by_symbol: dict[str, dict[str, Any]] = {}
    idx_env_totals: dict[str, int] = {v: 0 for v in VARIANTS}
    total_bars_15 = 0

    for c in index_contracts:
        sym = c["symbol"]
        cid = c["id"]
        name = c["name"]
        sym_trades: dict[str, list[dict[str, Any]]] = {v: [] for v in VARIANTS}
        sym_bars = 0

        for tf in ORDERED_TFS:
            if tf not in c["timeframes"]:
                continue
            ds = data_adapter.bars(PROJECT_ROOT, sym, tf, contract_id=cid, copy_result=False)
            bars = ds["bars"]
            sym_bars += len(bars)
            total_bars_15 += len(bars)

            prep = prepare_series(bars)
            l_res = compute_fixed_variants(prep, +1, params)
            s_res = compute_fixed_variants(prep, -1, params)

            for v in VARIANTS:
                idx_env_totals[v] += l_res["env_counts"][v] + s_res["env_counts"][v]
                sim = simulate_trades(
                    prep,
                    l_res["signals"][v],
                    s_res["signals"][v],
                    exit_mode="default_plus_ma3x5",
                )
                tagged = [{**t, "symbol": sym, "name": name, "timeframe": tf} for t in sim["trades"]]
                sym_trades[v].extend(tagged)
                idx_trades_all[v].extend(tagged)
                idx_trades_by_tf[tf][v].extend(tagged)
                for b_name, b_set in TF_BUCKETS.items():
                    if tf in b_set:
                        idx_trades_by_bucket[b_name][v].extend(tagged)

        idx_by_symbol[sym] = {
            "name": name,
            "bars": sym_bars,
            "variants": {v: summarize_trades(sym_trades[v]) for v in VARIANTS},
        }
        # Clear adapter cache periodically to keep memory light
        data_adapter.clear_caches()

    # Also run on the 6 specific contracts
    spec_trades_all: dict[str, list[dict[str, Any]]] = {v: [] for v in VARIANTS}
    spec_by_symbol: dict[str, dict[str, Any]] = {}
    for c in specific_contracts:
        sym = c["symbol"]
        cid = c["id"]
        name = c["name"]
        sym_trades = {v: [] for v in VARIANTS}
        sym_bars = 0
        for tf in ORDERED_TFS:
            if tf not in c["timeframes"]:
                continue
            ds = data_adapter.bars(PROJECT_ROOT, sym, tf, contract_id=cid, copy_result=False)
            bars = ds["bars"]
            sym_bars += len(bars)
            prep = prepare_series(bars)
            l_res = compute_fixed_variants(prep, +1, params)
            s_res = compute_fixed_variants(prep, -1, params)
            for v in VARIANTS:
                sim = simulate_trades(
                    prep,
                    l_res["signals"][v],
                    s_res["signals"][v],
                    exit_mode="default_plus_ma3x5",
                )
                tagged = [{**t, "symbol": sym, "name": name, "timeframe": tf} for t in sim["trades"]]
                sym_trades[v].extend(tagged)
                spec_trades_all[v].extend(tagged)
        spec_by_symbol[sym] = {
            "name": name,
            "bars": sym_bars,
            "variants": {v: summarize_trades(sym_trades[v]) for v in VARIANTS},
        }
        data_adapter.clear_caches()

    # Print comprehensive tables
    print(f"\n=========================================================================")
    print(f" 天勤 15 个指数品种 × 18 周期 (270 个数据集, 共 {total_bars_15:,d} 根 K 线) 全宇宙回测结果")
    print(f"=========================================================================")

    def print_variant_summary(title: str, t_map: dict[str, list[dict[str, Any]]]) -> None:
        print(f"\n--- {title} ---")
        print("Variant                | Trades |     Long/Short | WinRate |  AvgRet% |  SumRet% |     PF | Payoff |  AvgATR")
        for v in VARIANTS:
            st = summarize_trades(t_map[v])
            ls = f"{st['long_count']:4d}/{st['short_count']:<4d}"
            print(
                f"{v:22s} | {st['count']:6d} | {ls:>14s} | {st['win_rate']*100:6.1f}% | "
                f"{st['avg_ret_pct']*100:7.3f}% | {st['sum_ret_pct']*100:7.2f}% | "
                f"{st['profit_factor']:6.2f} | {st['payoff_ratio']:6.2f} | {st['avg_ret_atr']:7.3f}"
            )

    print_variant_summary("1A. 15 个指数品种 · 全 18 周期汇总", idx_trades_all)
    print_variant_summary("1B. 15 个指数品种 · H1(60m)及以下执行级别汇总 (依 AGENTS.md)", idx_trades_by_bucket["execute_le_60m"])
    print_variant_summary("1C. 15 个指数品种 · 5m~30m 主力日内波段周期汇总", idx_trades_by_bucket["intraday_sweet_5m_30m"])
    print_variant_summary("1D. 15 个指数品种 · 60m~240m 中大周期汇总", idx_trades_by_bucket["hourly_60m_240m"])
    print_variant_summary("1E. 15 个指数品种 · 1d~1mo 日线及以上周期汇总", idx_trades_by_bucket["daily_plus_1d_1mo"])
    print_variant_summary("1F. 6 个具体交割合约 (OI701/SA701/SH611/SH701/p2701/sp2701) 全周期汇总", spec_trades_all)

    print("\n--- 2. 15 个指数品种逐一表现对比 (1_orig_core vs 2_fix1_ma3_sync vs 6_adaptive_depth_sync) ---")
    print("Symbol          | Name           | Orig# | OrigSum% | OrigPF | FixMA3# | FixMA3Sum% | FixMA3PF | Adapt# | AdaptWR | AdaptSum% | AdaptPF")
    pos_orig = pos_ma3 = pos_adapt = 0
    for c in index_contracts:
        sym = c["symbol"]
        nm = c["name"][:8]
        s1 = idx_by_symbol[sym]["variants"]["1_orig_core"]
        s2 = idx_by_symbol[sym]["variants"]["2_fix1_ma3_sync"]
        s6 = idx_by_symbol[sym]["variants"]["6_adaptive_depth_sync"]
        if s1["sum_ret_pct"] > 0:
            pos_orig += 1
        if s2["sum_ret_pct"] > 0:
            pos_ma3 += 1
        if s6["sum_ret_pct"] > 0:
            pos_adapt += 1
        print(
            f"{sym:15s} | {nm:14s} | {s1['count']:5d} | {s1['sum_ret_pct']*100:7.2f}% | {s1['profit_factor']:6.2f} | "
            f"{s2['count']:7d} | {s2['sum_ret_pct']*100:9.2f}% | {s2['profit_factor']:8.2f} | "
            f"{s6['count']:6d} | {s6['win_rate']*100:6.1f}% | {s6['sum_ret_pct']*100:8.2f}% | {s6['profit_factor']:7.2f}"
        )
    print(f"盈利品种数占比 (15品种中): Orig={pos_orig}/15, Fix1_MA3={pos_ma3}/15, Adaptive={pos_adapt}/15")

    print("\n--- 3. 15 个指数品种 · 按 18 个周期逐一对比 ---")
    print("TF    | Orig# | OrigWR | OrigSum% | OrigPF | FixMA3# | FixMA3WR | FixMA3Sum% | FixMA3PF | Adapt# | AdaptWR | AdaptSum% | AdaptPF")
    for tf in ORDERED_TFS:
        s1 = summarize_trades(idx_trades_by_tf[tf]["1_orig_core"])
        s2 = summarize_trades(idx_trades_by_tf[tf]["2_fix1_ma3_sync"])
        s6 = summarize_trades(idx_trades_by_tf[tf]["6_adaptive_depth_sync"])
        print(
            f"{tf:5s} | {s1['count']:5d} | {s1['win_rate']*100:5.1f}% | {s1['sum_ret_pct']*100:7.2f}% | {s1['profit_factor']:6.2f} | "
            f"{s2['count']:7d} | {s2['win_rate']*100:7.1f}% | {s2['sum_ret_pct']*100:9.2f}% | {s2['profit_factor']:8.2f} | "
            f"{s6['count']:6d} | {s6['win_rate']*100:6.1f}% | {s6['sum_ret_pct']*100:8.2f}% | {s6['profit_factor']:7.2f}"
        )

    # Save JSON summary (without bulky per-trade arrays in top-level to keep file compact, but save trades CSV)
    def strip_trades(st: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in st.items() if k != "trades"}

    out_dir = Path(__file__).resolve().parent
    out_json = out_dir / "full_tianqin_15symbols_results.json"
    out_json.write_text(
        json.dumps(
            {
                "total_bars_15_indices": total_bars_15,
                "env_totals_15_indices": idx_env_totals,
                "index_15_overall": {v: strip_trades(summarize_trades(idx_trades_all[v])) for v in VARIANTS},
                "index_15_by_bucket": {
                    b: {v: strip_trades(summarize_trades(idx_trades_by_bucket[b][v])) for v in VARIANTS}
                    for b in TF_BUCKETS
                },
                "index_15_by_timeframe": {
                    tf: {v: strip_trades(summarize_trades(idx_trades_by_tf[tf][v])) for v in VARIANTS}
                    for tf in ORDERED_TFS
                },
                "index_15_by_symbol": {
                    sym: {
                        "name": info["name"],
                        "bars": info["bars"],
                        "variants": {v: strip_trades(info["variants"][v]) for v in VARIANTS},
                    }
                    for sym, info in idx_by_symbol.items()
                },
                "specific_6_overall": {v: strip_trades(summarize_trades(spec_trades_all[v])) for v in VARIANTS},
                "specific_6_by_symbol": {
                    sym: {
                        "name": info["name"],
                        "bars": info["bars"],
                        "variants": {v: strip_trades(info["variants"][v]) for v in VARIANTS},
                    }
                    for sym, info in spec_by_symbol.items()
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
