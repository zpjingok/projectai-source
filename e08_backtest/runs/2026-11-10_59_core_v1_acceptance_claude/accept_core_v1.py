#!/usr/bin/env python3
"""
Run 59（Claude）验收公共核心 e08_backtest/core_v1（antigravity 施工，Run 58 自报对齐）。
不用 Run 58 的对账脚本，独立做三件事（全部只读）：
A 独立对账：在 Run 58 没用过的数据截点 CUT_FULL 上，Run 48 run.py 逐字节拷贝（run48_current_copy.py，sha 79a4c708786d）
  vs core_v1，15 品种 × 5 个实盘周期对：信号层、离场、跨周期账户（B0 与现役 S3）逐笔比较。
  Run 48 一侧的截点用"只保留截点前已收盘的 K"的 data_adapter 包装（与 core_v1 的 data_cutoff 同口径）；core_v1 走它自己的 data_cutoff。
B 与实盘程序对账：live_monitor/run_strategy_adapter.evaluate_pair_with_run_module vs core_v1（S3 过滤 + 单周期对 Safe_Pyramiding），15 × 5 全部。
C 防偷看（比 core_v1 自带 test_01 更严）：若干品种 × 5 周期对 × 若干历史截点 t：截到 t 再跑（enable_live_tail=True，模拟实盘）与全量跑相比，
  收盘时间 ≤ t 的全部信号、全量里已在 t 前平仓的全部离场、S3 账户里 t 前入场的全部交易，必须逐项一致。
输出 acceptance_results.json。
"""

from __future__ import annotations

import bisect
import datetime as dt
import hashlib
import importlib.util
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(ROOT / "live_monitor"))
import data_adapter  # noqa: E402

import e08_backtest.core_v1 as core  # noqa: E402

CUT_FULL = os.environ.get("CUT_FULL", "2026-11-10T15:00:00+08:00")
TF_SEC = dict(core.TF_SECONDS)
PAIRS = list(core.LIVE_5_FRACTAL_PAIRS)


def wall_ts(iso: str) -> int:
    d = dt.datetime.fromisoformat(iso)
    return int(d.replace(tzinfo=None).replace(tzinfo=dt.timezone.utc).timestamp())


# ---- Run 48 一侧的截点包装（只在 R48_CUT 有值时生效，core_v1 一侧不受影响）----
_orig_bars = data_adapter.bars
R48_CUT: list[int | None] = [None]


def _cut_bars(*args, **kwargs):
    res = _orig_bars(*args, **kwargs)
    if R48_CUT[0] is None:
        return res
    freq = kwargs.get("frequency", args[2] if len(args) > 2 else None)
    sec = TF_SEC.get(freq, 0)
    return {**res, "bars": [b for b in res["bars"] if int(b["time"]) + sec <= R48_CUT[0]]}


data_adapter.bars = _cut_bars

_spec = importlib.util.spec_from_file_location("run48_current_copy", HERE / "run48_current_copy.py")
r48 = importlib.util.module_from_spec(_spec)
sys.modules["run48_current_copy"] = r48
_spec.loader.exec_module(r48)

SIG_FIELDS = ("entry_p", "risk", "river_state")
SIM_FIELDS = ("exit_ts", "exit_reason", "ret_r", "cost_1t_r", "breakeven_close_ts", "entry_close_ts", "exit_close_ts")


def sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def r48_cands(sym: str, tick: float, sector: str) -> list[dict[str, Any]]:
    out = []
    for mtf, utf in PAIRS:
        ds_M, ds_m, pM, pm, mp = r48.load_pair_data(sym, f"tianqin:{sym}", mtf, utf)
        r48.ensure_long_mas_v46(pM, (120, 168, 300))
        mac_times = [b["time"] for b in ds_M]
        for tr in r48.generate_clean_signals(pM, pm, ds_M, ds_m, mp, "D3_Minimal_Combo", "F2_anti_chop", float(tick)):
            T_closed = bisect.bisect_right(mac_times, ds_m[tr["entry_idx"]]["time"]) - 2
            rv = r48.compute_macro_river_state_v49(pM, T_closed, tr["side"])
            base = {**tr, **rv, "sym": sym, "symbol": sym, "sector": sector, "micro_tf": utf, "pair": f"{mtf}->{utf}", "tick_size": float(tick)}
            out.append(r48.simulate_exit_with_daily_mtm_v51(base, pm, ds_m, 48, "none"))
    return out


def core_cands(sym: str, tick: float, cut: str, live_tail: bool = False) -> list[dict[str, Any]]:
    out = []
    for mtf, utf in PAIRS:
        ds_M, ds_m, pM, pm, mp, _T = core.load_pair_data(sym, mtf, utf, data_cutoff=cut, enable_live_tail=live_tail)
        sigs, _env = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
        for tr in sigs:
            out.append(core.simulate_exit_x2(tr, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner"))
    return out


def key(t: dict[str, Any]) -> tuple:
    return (t["sym"], t["pair"], int(t["entry_ts"]), int(t["side"]))


def compare_lists(a: list[dict[str, Any]], b: list[dict[str, Any]], fields: tuple[str, ...]) -> dict[str, Any]:
    ka, kb = {key(t): t for t in a}, {key(t): t for t in b}
    only_a, only_b = sorted(set(ka) - set(kb)), sorted(set(kb) - set(ka))
    field_diff = defaultdict(int)
    examples = []
    for k in set(ka) & set(kb):
        for f in fields:
            x, y = ka[k].get(f), kb[k].get(f)
            same = (abs(float(x) - float(y)) <= 1e-9) if isinstance(x, (int, float)) and isinstance(y, (int, float)) and x is not None and y is not None else (x == y)
            if not same:
                field_diff[f] += 1
                if len(examples) < 5:
                    examples.append({"key": list(k), "field": f, "a": x, "b": y})
    return {"n_a": len(a), "n_b": len(b), "only_a": len(only_a), "only_b": len(only_b),
            "only_a_examples": [list(x) for x in only_a[:5]], "only_b_examples": [list(x) for x in only_b[:5]],
            "field_diffs": dict(field_diff), "examples": examples}


def part_a() -> dict[str, Any]:
    cut_ts = wall_ts(CUT_FULL)
    c48, cc = [], []
    for code, _n, tick in r48.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        R48_CUT[0] = cut_ts
        c48.extend(r48_cands(sym, float(tick), r48.get_symbol_sector_v51(sym)))
        R48_CUT[0] = None
        cc.extend(core_cands(sym, float(tick), CUT_FULL))
    res = {"signals_and_exits": compare_lists(c48, cc, SIG_FIELDS + SIM_FIELDS)}
    for label, mst, cr in (("B0_K1_no_gates", 0.0, "none"), ("S3_K1_Stop14t_NoCRAll", 14.0, "all")):
        a48, h48 = r48.filter_risk_budget_portfolio_v51(c48, scheme="A0_K1_1R", small_min_stop_ticks=mst, skip_counter_river=cr)
        ac, hc = core.filter_risk_budget_portfolio(cc, scheme="A0_K1_1R", small_min_stop_ticks=mst, skip_counter_river=cr)
        m48 = r48.compute_comprehensive_metrics_v51(a48, h48)
        mc = core.compute_comprehensive_metrics(ac, hc)
        scal = lambda m: {k: v for k, v in m.items() if isinstance(v, (int, float, str)) or v is None}  # noqa: E731
        res[label] = {"accepted": compare_lists(a48, ac, ("ret_r", "exit_ts", "exit_reason")),
                      "metrics_run48": scal(m48), "metrics_core": scal(mc)}
    return res


def part_b() -> dict[str, Any]:
    from run_strategy_adapter import evaluate_pair_with_run_module

    tot = {"pairs": 0, "pairs_identical": 0, "trades_core": 0, "trades_live": 0, "mismatch_pairs": []}
    for code, name, tick in core.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        for mtf, utf in PAIRS:
            raw_M = core.load_bars(sym, mtf, data_cutoff=CUT_FULL)
            raw_m = core.load_bars(sym, utf, data_cutoff=CUT_FULL)
            live = evaluate_pair_with_run_module(
                raw_M, raw_m, symbol=sym, contract_id=f"tianqin:{sym}", name=name, macro_tf=mtf, micro_tf=utf,
                pair_role="acceptance", pair_tag="acceptance", run_spec="48", entry_mode="D3_Minimal_Combo",
                sideways_filter="F2_anti_chop", exit_mode="X2_stag48_unlim_runner", position_mode="Safe_Pyramiding",
                hold_bars_max=48, enable_live_tail=True, exclude_counter_river=True, small_min_stop_ticks=14.0)
            ds_M, ds_m, pM, pm, mp, _T = core.load_pair_data(sym, mtf, utf, data_cutoff=CUT_FULL, enable_live_tail=True)
            sigs, _ = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=float(tick),
                                                             exclude_counter_river=True, small_min_stop_ticks=14.0)
            sims = [core.simulate_exit_x2(t, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner") for t in sigs]
            acc = core.filter_portfolio_mode(sims, "Safe_Pyramiding")
            lv = [st for _tr, st in live["raw_accepted"]]
            same = len(acc) == len(lv) and all(
                a["entry_idx"] == b["entry_idx"] and a["exit_idx"] == b["exit_idx"] and a["side"] == b["side"]
                and a["exit_reason"] == b["exit_reason"] and abs(float(a["ret_r"]) - float(b["ret_r"])) < 1e-8
                for a, b in zip(acc, lv))
            tot["pairs"] += 1
            tot["pairs_identical"] += int(same)
            tot["trades_core"] += len(acc)
            tot["trades_live"] += len(lv)
            if not same:
                tot["mismatch_pairs"].append({"sym": sym, "pair": f"{mtf}->{utf}", "n_core": len(acc), "n_live": len(lv)})
    return tot


def part_c() -> dict[str, Any]:
    syms = [("DCE.p", 2.0), ("SHFE.ni", 10.0), ("INE.sc", 0.1), ("CFFEX.IM", 0.2), ("GFEX.lc", 50.0)]
    cuts = os.environ.get("TRUNC_CUTS", "2025-03-12T10:37:00+08:00,2025-11-20T21:45:00+08:00,2026-08-05T14:20:00+08:00").split(",")
    out = {"cases": 0, "signal_mismatch": 0, "exit_mismatch": 0, "account_mismatch": 0,
           "signals_checked": 0, "exits_checked": 0, "account_trades_checked": 0, "examples": []}
    full = {}
    for code, tick in syms:
        full[code] = core_cands(f"KQ.i@{code}", tick, CUT_FULL)
    for code, tick in syms:
        sym = f"KQ.i@{code}"
        for c in cuts:
            t = wall_ts(c)
            tr = core_cands(sym, tick, c, live_tail=True)
            out["cases"] += 1
            f_sig = {key(x): x for x in full[code] if int(x["entry_close_ts"]) <= t}
            t_sig = {key(x): x for x in tr if int(x["entry_close_ts"]) <= t}
            out["signals_checked"] += len(f_sig)
            if set(f_sig) != set(t_sig):
                out["signal_mismatch"] += len(set(f_sig) ^ set(t_sig))
                out["examples"].append({"case": f"{code} {c}", "only_full": [list(k) for k in sorted(set(f_sig) - set(t_sig))[:3]],
                                        "only_trunc": [list(k) for k in sorted(set(t_sig) - set(f_sig))[:3]]})
            for k in set(f_sig) & set(t_sig):
                if any(f_sig[k].get(f) != t_sig[k].get(f) for f in SIG_FIELDS):
                    out["signal_mismatch"] += 1
                if int(f_sig[k]["exit_close_ts"]) <= t:
                    out["exits_checked"] += 1
                    if any(f_sig[k].get(f) != t_sig[k].get(f) for f in ("exit_ts", "exit_reason", "ret_r")):
                        out["exit_mismatch"] += 1
                        if len(out["examples"]) < 8:
                            out["examples"].append({"case": f"{code} {c}", "exit_diff": list(k)})
            af, _ = core.filter_risk_budget_portfolio(full[code], scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
            at, _ = core.filter_risk_budget_portfolio(tr, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
            fa = sorted(key(x) for x in af if int(x["entry_close_ts"]) <= t)
            ta = sorted(key(x) for x in at if int(x["entry_close_ts"]) <= t)
            out["account_trades_checked"] += len(fa)
            if fa != ta:
                out["account_mismatch"] += len(set(fa) ^ set(ta))
    out["truncation_cuts"] = cuts
    out["symbols"] = [s for s, _ in syms]
    return out


def main() -> None:
    t0 = time.time()
    result = {
        "meta": {
            "run": 59, "agent": "claude", "cut_full": CUT_FULL,
            "run48_copy_sha12": sha12(HERE / "run48_current_copy.py"),
            "core_files_sha12": {p.name: sha12(p) for p in sorted((ROOT / "e08_backtest" / "core_v1").glob("*.py"))},
            "data_adapter_sha12": sha12(ROOT / "research-ui" / "data_adapter.py"),
        }
    }
    result["A_parity_vs_run48"] = part_a()
    print(f"[{time.time() - t0:5.0f}s] A done: {json.dumps(result['A_parity_vs_run48']['signals_and_exits'], ensure_ascii=False)[:300]}", flush=True)
    result["B_parity_vs_live_monitor"] = part_b()
    print(f"[{time.time() - t0:5.0f}s] B done: {result['B_parity_vs_live_monitor']['pairs_identical']}/{result['B_parity_vs_live_monitor']['pairs']}", flush=True)
    result["C_no_lookahead_truncation"] = part_c()
    print(f"[{time.time() - t0:5.0f}s] C done: {json.dumps({k: v for k, v in result['C_no_lookahead_truncation'].items() if k != 'examples'}, ensure_ascii=False)}", flush=True)
    result["meta"]["seconds"] = round(time.time() - t0, 1)
    (HERE / "acceptance_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved acceptance_results.json", flush=True)


if __name__ == "__main__":
    main()
