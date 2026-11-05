"""Run e08 (MA-K-SYN) backtest across all available timeframes of Tianqin Palm Oil Index (KQ.i@DCE.p)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))

import data_adapter
from engine import E08Params, compute_side_signals, prepare_series, simulate_trades

ORDERED_TIMEFRAMES = [
    "1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m",
    "1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo",
]

MODES = [
    "core_veto_on",
    "core_veto_off",
    "v1",
    "v2_d35",
    "v2_d60",
    "v3",
    "any_e08",
    "B_donchian",
    "B_ma_env_only",
    "B_k_trigger_only",
    "B_first_order_stack",
]

EXIT_MODES = [
    "default_plus_ma3x5",
    "default_plus_ma3x5_combo_stop",
    "default_only",
    "ma3x5_plus_combo_stop",
]


def main() -> None:
    symbol = "KQ.i@DCE.p"
    contract_id = f"tianqin:{symbol}"
    params = E08Params()

    contracts = [c for c in data_adapter.contracts(PROJECT_ROOT) if c["symbol"] == symbol]
    if not contracts:
        raise RuntimeError(f"Contract {symbol} not found")
    avail_tfs = set(contracts[0]["timeframes"])
    tfs = [tf for tf in ORDERED_TIMEFRAMES if tf in avail_tfs]

    all_results: dict[str, Any] = {}
    agg_trades: dict[tuple[str, str], list[dict[str, Any]]] = {}
    intraday_trades: dict[tuple[str, str], list[dict[str, Any]]] = {}  # <= 60m per AGENTS.md
    htf_trades: dict[tuple[str, str], list[dict[str, Any]]] = {}       # >= 120m
    agg_funnel = {
        "eligible_bars": 0,
        "E1_backbone": 0,
        "E2_no_mid_cross": 0,
        "E3_prior_impulse": 0,
        "env_pass_E1_E3": 0,
        "env_watch": 0,
        "E4_collapse": 0,
        "E5_recoil": 0,
        "E6_multi_ma_sync": 0,
        "E7_anchor_hold": 0,
        "all_E1_E7": 0,
        "K_bull_and_body_share": 0,
        "T1a_pass": 0,
        "T1b_pass": 0,
        "T2_pass": 0,
        "any_K_trigger_given_E1_E3": 0,
        "core_raw_E1_E7_and_K": 0,
        "blocked_by_chase_veto": 0,
        "blocked_by_episode_latch": 0,
        "core_final_veto_on": 0,
        "core_final_veto_off": 0,
    }

    intraday_set = {"1m", "3m", "5m", "10m", "15m", "30m", "60m"}

    for tf in tfs:
        dataset = data_adapter.bars(PROJECT_ROOT, symbol, tf, contract_id=contract_id, copy_result=False)
        bars = dataset["bars"]
        prep = prepare_series(bars)
        long_res = compute_side_signals(prep, +1, params)
        short_res = compute_side_signals(prep, -1, params)

        tf_funnel = {}
        for k in agg_funnel:
            val = long_res["funnel"][k] + short_res["funnel"][k]
            tf_funnel[k] = val
            agg_funnel[k] += val

        tf_entry: dict[str, Any] = {
            "timeframe": tf,
            "total_bars": len(bars),
            "eligible_bars": long_res["funnel"]["eligible_bars"],
            "first_time": bars[0]["source_time"][:19] if bars else "",
            "last_time": bars[-1]["source_time"][:19] if bars else "",
            "funnel_both_sides": tf_funnel,
            "modes": {},
        }

        for mode in MODES:
            l_sigs = long_res["signals"][mode]
            s_sigs = short_res["signals"][mode]
            tf_entry["modes"][mode] = {}
            for ex in EXIT_MODES:
                sim = simulate_trades(prep, l_sigs, s_sigs, exit_mode=ex)
                tf_entry["modes"][mode][ex] = sim
                agg_trades.setdefault((mode, ex), []).extend(
                    [{**t, "timeframe": tf} for t in sim["trades"]]
                )
                if tf in intraday_set:
                    intraday_trades.setdefault((mode, ex), []).extend(
                        [{**t, "timeframe": tf} for t in sim["trades"]]
                    )
                else:
                    htf_trades.setdefault((mode, ex), []).extend(
                        [{**t, "timeframe": tf} for t in sim["trades"]]
                    )

        all_results[tf] = tf_entry

    # Also run 27-cell pre-registered grid for core_veto_on with default_plus_ma3x5
    grid_results = []
    for kappa in (0.35, 0.5, 0.65):
        for k_expand in (0.1, 0.15, 0.25):
            for s_min in (1, 2, 3):
                g_params = E08Params(kappa=kappa, k_expand=k_expand, S_min=s_min)
                g_trades = []
                for tf in tfs:
                    dataset = data_adapter.bars(PROJECT_ROOT, symbol, tf, contract_id=contract_id, copy_result=False)
                    prep = prepare_series(dataset["bars"])
                    l_res = compute_side_signals(prep, +1, g_params)
                    s_res = compute_side_signals(prep, -1, g_params)
                    sim = simulate_trades(
                        prep,
                        l_res["signals"]["core_veto_on"],
                        s_res["signals"]["core_veto_on"],
                        exit_mode="default_plus_ma3x5",
                    )
                    g_trades.extend([{**t, "timeframe": tf} for t in sim["trades"]])
                from engine import summarize_trades
                s_sum = summarize_trades(g_trades)
                grid_results.append({
                    "kappa": kappa,
                    "k_expand": k_expand,
                    "S_min": s_min,
                    "count": s_sum["count"],
                    "win_rate": s_sum["win_rate"],
                    "avg_ret_pct": s_sum["avg_ret_pct"],
                    "sum_ret_pct": s_sum["sum_ret_pct"],
                    "profit_factor": s_sum["profit_factor"],
                    "payoff_ratio": s_sum["payoff_ratio"],
                })

    from engine import summarize_trades
    summary_payload = {
        "symbol": symbol,
        "contract_id": contract_id,
        "timeframes": tfs,
        "agg_funnel_both_sides": agg_funnel,
        "overall_by_mode_exit": {
            f"{m}__{ex}": summarize_trades(agg_trades.get((m, ex), []))
            for m in MODES for ex in EXIT_MODES
        },
        "intraday_le_60m_by_mode_exit": {
            f"{m}__{ex}": summarize_trades(intraday_trades.get((m, ex), []))
            for m in MODES for ex in EXIT_MODES
        },
        "htf_ge_120m_by_mode_exit": {
            f"{m}__{ex}": summarize_trades(htf_trades.get((m, ex), []))
            for m in MODES for ex in EXIT_MODES
        },
        "by_timeframe": all_results,
        "grid_27_cells": grid_results,
    }

    out_dir = Path(__file__).resolve().parent
    out_json = out_dir / "p_index_backtest_results.json"
    out_json.write_text(json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Print concise console summary
    print("=== KQ.i@DCE.p (棕榈油加权指数) 18周期全量回测汇总 ===")
    print("Funnel (18 TFs x 2 directions):", json.dumps(agg_funnel, indent=2))
    print("\n--- 默认离场 + MA3反向交叉MA5 (default_plus_ma3x5) 各模式全周期表现 ---")
    print(f"{'Mode':22s} | {'Trades':>6s} | {'L/S':>9s} | {'WinRate':>7s} | {'AvgRet%':>8s} | {'SumRet%':>8s} | {'PF':>6s} | {'Payoff':>6s} | {'AvgATR':>7s}")
    for m in MODES:
        st = summary_payload["overall_by_mode_exit"][f"{m}__default_plus_ma3x5"]
        ls = f"{st['long_count']}/{st['short_count']}"
        print(
            f"{m:22s} | {st['count']:6d} | {ls:>9s} | {st['win_rate']*100:6.1f}% | "
            f"{st['avg_ret_pct']*100:7.3f}% | {st['sum_ret_pct']*100:7.2f}% | "
            f"{st['profit_factor']:6.2f} | {st['payoff_ratio']:6.2f} | {st['avg_ret_atr']:7.3f}"
        )

    print("\n--- 按周期分解: core_veto_on vs any_e08 (default_plus_ma3x5) ---")
    print(f"{'TF':5s} | {'Bars':>6s} | {'Core#':>5s} | {'CoreWR':>7s} | {'CoreAvg%':>8s} | {'CoreSum%':>8s} | {'AnyE08#':>7s} | {'AnyWR':>7s} | {'AnyAvg%':>8s} | {'AnySum%':>8s}")
    for tf in tfs:
        c_st = all_results[tf]["modes"]["core_veto_on"]["default_plus_ma3x5"]
        a_st = all_results[tf]["modes"]["any_e08"]["default_plus_ma3x5"]
        print(
            f"{tf:5s} | {all_results[tf]['total_bars']:6d} | "
            f"{c_st['count']:5d} | {c_st['win_rate']*100:6.1f}% | {c_st['avg_ret_pct']*100:7.3f}% | {c_st['sum_ret_pct']*100:7.2f}% | "
            f"{a_st['count']:7d} | {a_st['win_rate']*100:6.1f}% | {a_st['avg_ret_pct']*100:7.3f}% | {a_st['sum_ret_pct']*100:7.2f}%"
        )

    print("\n--- 四种离场方式对比 (core_veto_on 与 any_e08 全周期) ---")
    for m in ("core_veto_on", "core_veto_off", "v2_d35", "any_e08"):
        print(f"[{m}]")
        for ex in EXIT_MODES:
            st = summary_payload["overall_by_mode_exit"][f"{m}__{ex}"]
            print(
                f"  {ex:30s}: count={st['count']:3d}, WR={st['win_rate']*100:5.1f}%, "
                f"avg={st['avg_ret_pct']*100:6.3f}%, sum={st['sum_ret_pct']*100:6.2f}%, "
                f"PF={st['profit_factor']:5.2f}, Payoff={st['payoff_ratio']:5.2f}, reasons={st['exit_reasons']}"
            )


if __name__ == "__main__":
    main()
