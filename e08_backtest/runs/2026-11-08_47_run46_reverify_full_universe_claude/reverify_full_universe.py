#!/usr/bin/env python3
"""
Run 47: Run 46 全宇宙复验 + debug 探针 (Claude)
================================================
- 只 import `run46_original.py`（Run 46 run.py 的逐字节拷贝，sha256 相同），不改任何策略/引擎逻辑。
- A. 全宇宙复验：tianqin curated 下 14 个 KQ.i 指数 (+ sn 附录，sn 来自 tianqin_live，不在 curated 文件夹) × Run 46 的 6 个周期对 × 全部 13 个阶梯，
     Safe_Pyramiding / Single_Pos，逐周期、逐品种报告。
- B. 跨级别共享账户 (4 波段对) 原版 vs 时间戳修正版（bar time 是开盘时间，入场/离场/保本实际发生在收盘 → 统一 +tf 秒再排序）。
- C. 主推 D3 的探针：200-seed 同门控随机 (原版函数)、真反手、次根开盘入场、正确 tick、分支归因、逐年、同窗口。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("run46_original", HERE / "run46_original.py")
r46 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r46)

ROOT = r46.ROOT
CURATED = ROOT / "market-data" / "curated" / "tianqin"
MAIN_SYMBOLS = sorted(d.name for d in CURATED.iterdir() if d.name.startswith("KQ.i@"))
APPENDIX_SYMBOLS = ["KQ.i@SHFE.sn"]  # Run 46 用过，但不在 curated 文件夹（data_adapter 从 tianqin_live 读到）
WAVE_PAIRS = [("240m", "60m"), ("120m", "60m"), ("120m", "30m"), ("120m", "10m")]
ALL_PAIRS = WAVE_PAIRS + [("60m", "15m"), ("60m", "10m")]
TF_SEC = {"10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400}
TICK = {code: tick for code, _name, tick in r46.UNIVERSE_INSTRUMENTS}
D3 = "D3_Minimal_Combo_X2Exit"
RANDOM_STAGES = ("L0_Run43_Base", "L0_Run43_X2Exit", D3)


def stage_configs() -> dict[str, dict[str, Any]]:
    """Run 46 main() 里的 STAGE_CONFIGS 原文（main 内局部变量，无法 import，逐字抄录）。"""
    off = {"use_e2_cond_s3": False, "use_e3_12param_knot": False, "use_minimal_3param_5ma": False,
           "use_m35_unlock": False, "use_minimal_m35_unlock": False, "use_trumpet_20_35": False}
    def c(exit_mode: str, **on: bool) -> dict[str, Any]:
        return {**off, **on, "exit": exit_mode}
    x4, x2 = "X4_limit2r_decel", "X2_dual_scale_ma20"
    return {
        "L0_Run43_Base": c(x4),
        "L0_Run43_X2Exit": c(x2),
        "L1_Run44_CondS3": c(x4, use_e2_cond_s3=True),
        "L2_E3_12Param_Knot": c(x4, use_e2_cond_s3=True, use_e3_12param_knot=True),
        "L3_Add_M35_Unlock": c(x4, use_e2_cond_s3=True, use_e3_12param_knot=True, use_m35_unlock=True),
        "L4_Full_Run45": c(x4, use_e2_cond_s3=True, use_e3_12param_knot=True, use_m35_unlock=True, use_trumpet_20_35=True),
        "LOO_Drop_E2": c(x4, use_e3_12param_knot=True, use_m35_unlock=True, use_trumpet_20_35=True),
        "LOO_Drop_E3": c(x4, use_e2_cond_s3=True, use_m35_unlock=True, use_trumpet_20_35=True),
        "LOO_Drop_M35": c(x4, use_e2_cond_s3=True, use_e3_12param_knot=True, use_trumpet_20_35=True),
        "LOO_Drop_Trumpet": c(x4, use_e2_cond_s3=True, use_e3_12param_knot=True, use_m35_unlock=True),
        "D1_Minimal_3Param_5MA": c(x4, use_minimal_3param_5ma=True),
        "D2_Minimal_M35_ClearM20": c(x4, use_minimal_m35_unlock=True),
        D3: c(x2, use_minimal_3param_5ma=True, use_minimal_m35_unlock=True),
    }


def shifted_to_close(sims: list[dict[str, Any]], tf_sec: int) -> list[dict[str, Any]]:
    """开盘时间戳 → 收盘时间戳（入场在收盘；离场/保本保守记在该 bar 收盘）。"""
    out = []
    for s in sims:
        be = s["breakeven_ts"]
        out.append({**s, "entry_ts": s["entry_ts"] + tf_sec, "exit_ts": s["exit_ts"] + tf_sec,
                    "breakeven_ts": (be + tf_sec) if be is not None else None})
    return out


def year_of(ts: int) -> int:
    import datetime as dt
    return dt.datetime.fromtimestamp(ts, dt.timezone(dt.timedelta(hours=8))).year


def main() -> None:
    cfgs = stage_configs()
    symbols = MAIN_SYMBOLS + APPENDIX_SYMBOLS
    res: dict[str, Any] = {"symbols_main": MAIN_SYMBOLS, "symbols_appendix": APPENDIX_SYMBOLS,
                           "per_symbol_pair": {}, "unified": {}, "d3_probes": {}, "data_span": {}}
    unified_pool: dict[str, dict[str, list]] = {s: defaultdict(list) for s in symbols}
    unified_pool_close: dict[str, dict[str, list]] = {s: defaultdict(list) for s in symbols}
    d3_trades_all: list[dict[str, Any]] = []
    probes: dict[str, dict[str, Any]] = defaultdict(dict)

    for sym in symbols:
        cid = f"tianqin:{sym}"
        code = sym.split("@", 1)[1]
        tick = TICK.get(code, 2.0)
        res["per_symbol_pair"][sym] = {}
        res["data_span"][sym] = {}
        for mtf, utf in ALL_PAIRS:
            pk = f"{mtf}->{utf}"
            try:
                ds_M, ds_m, pM, pm, mp = r46.load_pair_data(sym, cid, mtf, utf)
            except Exception as e:  # noqa: BLE001
                res["per_symbol_pair"][sym][pk] = {"error": repr(e)}
                continue
            r46.ensure_long_mas_v46(pM)
            r46.ensure_long_mas_v46(pm)
            res["data_span"][sym][pk] = [ds_m[0].get("source_time", ""), ds_m[-1].get("source_time", "")]
            row: dict[str, Any] = {}
            for stg, cfg in cfgs.items():
                sigs, env_pool = r46.generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg)
                sims = [r46.simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs]
                acc_safe = r46.filter_portfolio_mode(sims, "Safe_Pyramiding")
                acc_single = r46.filter_portfolio_mode(sims, "Single_Pos")
                ent = {"Safe_Pyramiding": r46.compute_r_metrics(acc_safe),
                       "Single_Pos": r46.compute_r_metrics(acc_single)}
                if stg in RANDOM_STAGES:
                    ms = ent["Safe_Pyramiding"]
                    ent["Random200"] = r46.run_random_baseline_200seeds(
                        env_pool, pm, ds_m, ms["n"], ms["sumR"], ms["avgR"], "Safe_Pyramiding", cfg["exit"], 200)
                if (mtf, utf) in WAVE_PAIRS:
                    unified_pool[sym][stg].extend(sims)
                    unified_pool_close[sym][stg].extend(shifted_to_close(sims, TF_SEC[utf]))
                row[stg] = ent

                if stg == D3:
                    # 真反手：同一根、同一价、同一 R，side = -side
                    flips = [r46.simulate_exit_v46({**t, "side": -t["side"]}, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs]
                    # 次根开盘入场（含 idx+1 首根持仓 K，止损价不变）—— 复用 Run 46 main() 里 L0 的写法
                    nxt = []
                    for t in sigs:
                        j = t["entry_idx"] + 1
                        if j >= pm["n"] or not pm["valid"][j]:
                            continue
                        ep = pm["O"][j]
                        sl = (t["entry_p"] + t["risk"]) if t["side"] == -1 else (t["entry_p"] - t["risk"])
                        rr = (sl - ep) if t["side"] == -1 else (ep - sl)
                        if rr > 0:
                            nxt.append({**t, "entry_p": ep, "risk": rr, "sim_start_idx": j})
                    nxt_sims = [r46.simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in nxt]
                    # 正确 tick（原版对所有品种用 tick_size=2.0）
                    sigs_tk, _ = r46.generate_signals_v46(pM, pm, ds_M, ds_m, mp, mtf, utf, cfg, tick)
                    tk_sims = [r46.simulate_exit_v46(t, pm, ds_m, 48, cfg["exit"], "causal_ohlc") for t in sigs_tk]
                    probes[sym][pk] = {
                        "flip_safe": r46.compute_r_metrics(r46.filter_portfolio_mode(flips, "Safe_Pyramiding")),
                        "flip_all": r46.compute_r_metrics(flips),
                        "next_open_safe": r46.compute_r_metrics(r46.filter_portfolio_mode(nxt_sims, "Safe_Pyramiding")),
                        "true_tick": tick,
                        "true_tick_safe": r46.compute_r_metrics(r46.filter_portfolio_mode(tk_sims, "Safe_Pyramiding")),
                        "risk_ticks_median": sorted(t["risk"] / tick for t in sigs)[len(sigs) // 2] if sigs else None,
                    }
                    # 分支归因 + 入场距离（D1 的增量里有多少其实 <=1.2 ATR）
                    acc_ids = {id(x) for x in acc_safe}
                    for t, s in zip(sigs, sims):
                        if id(s) not in acc_ids:
                            continue
                        i = t["entry_idx"]
                        at = pm["A"][i]
                        dist20 = t["side"] * (pm["C"][i] - pm["M"][20][i]) / at
                        d3_trades_all.append({"symbol": sym, "pair": pk, "branch": t["branch"], "side": t["side"],
                                              "entry_ts": t["entry_ts"], "ret_r": s["ret_r"],
                                              "dist_m20": round(dist20, 3), "main": sym in MAIN_SYMBOLS})
            res["per_symbol_pair"][sym][pk] = row
            print(f"done {sym} {pk}", flush=True)

        res["unified"][sym] = {}
        for stg in cfgs:
            res["unified"][sym][stg] = {
                "orig_open_ts_Safe": r46.filter_unified_multitf_account(unified_pool[sym][stg], "Safe_Pyramiding"),
                "orig_open_ts_Single": r46.filter_unified_multitf_account(unified_pool[sym][stg], "Single_Pos"),
                "close_ts_Safe": r46.filter_unified_multitf_account(unified_pool_close[sym][stg], "Safe_Pyramiding"),
                "close_ts_Single": r46.filter_unified_multitf_account(unified_pool_close[sym][stg], "Single_Pos"),
            }

    res["d3_probes"] = probes
    res["d3_trades_safe"] = d3_trades_all
    (HERE / "run47_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved run47_results.json")


if __name__ == "__main__":
    main()
