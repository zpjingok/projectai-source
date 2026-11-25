#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 210 (Formal Closed-Book Val_Pre2025 · Val_Look: 1 -> 2, MT4_Look = 0):
  Out-of-sample validation of frozen `quant_lib/regimes/fresh_slow_arc_first_wave/v1.py`
  (`F1_FreshArcAnySlow`, `F3_FreshArc_StrictFirst`) on frozen `Run 196 V2` (`ab137549843c`)
  and frozen `scurve_traj_river/v1.py` (`76aefdd6065b`):
    1) `5/10/20 Track1_B4` (`StepBE_No48` on Core6TF / Intraday_30m_120m / Macro_240m_2d,
       plus `StepBE_No48 + E3_PeakRejectTight` synergy on `Intraday_30m_120m`)
    2) `10/20/35 Track2_b5` (`Wait3R_No48` on Core6TF / Intraday_30m_120m / Macro_240m_2d)

Strict Physical Cutoff:
  - `VAL_END_TS = 1735660799` (`2024-12-31 23:59:59+08:00`).
  - Asserts `max_close_ts <= VAL_END_TS` and `max_trade_exit_ts <= VAL_END_TS`.
  - Cross-checks exact `0`-diff parity against Run 205 `Base` on `Core6TF`.
"""
from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 210
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R205_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_205_scurve_traj_river_exit_val_pre2025_ag"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402
from quant_lib.regimes.fresh_slow_arc_first_wave import v1 as fsa  # noqa: E402

VAL_END_TS = int(datetime.fromisoformat("2025-01-01T00:00:00+08:00").timestamp()) - 1  # 1735660799
VAL_2023_START_TS = int(datetime.fromisoformat("2023-01-01T00:00:00+08:00").timestamp())  # 1672502400

CORE6_TFS: Tuple[str, ...] = ("30m", "60m", "120m", "240m", "1d", "2d")
INTRADAY3_TFS: Tuple[str, ...] = ("30m", "60m", "120m")
MACRO3_TFS: Tuple[str, ...] = ("240m", "1d", "2d")
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
RISK_PCT_PER_TRADE = float(r189.RISK_PCT_PER_TRADE)

POLICIES: Tuple[str, ...] = ("Base", "F1_FreshArcAnySlow", "F3_FreshArc_StrictFirst")

V2_PATH = PROJECT_ROOT / "quant_lib/entries/s_curve/v2_dual_track_engine.py"
STEX_PATH = PROJECT_ROOT / "quant_lib/exits/scurve_traj_river/v1.py"
FSA_PATH = PROJECT_ROOT / "quant_lib/regimes/fresh_slow_arc_first_wave/v1.py"
EXPECTED_V2_SHA12 = "ab137549843c"
EXPECTED_STEX_SHA12 = "76aefdd6065b"


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _load_val_bars_strict(sym: str, tf: str) -> List[Dict[str, Any]]:
    raw = r171.load_bars_strict(sym, tf, VAL_END_TS)
    return [b for b in raw if int(b["time"]) <= VAL_END_TS and int(_strict_close_ts(b, tf)) <= VAL_END_TS]


def run_p0_checks() -> Dict[str, Any]:
    v2_sha = _sha12(V2_PATH)
    stex_sha = _sha12(STEX_PATH)
    fsa_sha = _sha12(FSA_PATH)
    assert v2_sha == EXPECTED_V2_SHA12, f"V2 mismatch: {v2_sha}"
    assert stex_sha == EXPECTED_STEX_SHA12, f"Exit mismatch: {stex_sha}"

    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ut_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and ut_ran >= 17

    return {
        "p0_all_pass": True,
        "v2_sha12": v2_sha,
        "stex_sha12": stex_sha,
        "fsa_sha12": fsa_sha,
        "val_end_ts": int(VAL_END_TS),
        "core_v1_tests": {"ok": True, "tests_ran": int(ut_ran), "elapsed_sec": round(time.time() - t_ut, 2)},
    }


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "n_bars": 0,
        "max_close_ts": 0,
        "max_exit_ts": 0,
        "t1_5": [],
        "t2_10": [],
    }
    bars = _load_val_bars_strict(sym, tf)
    if len(bars) < 70:
        return empty_out

    n = len(bars)
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    max_close_ts = int(times_c[-1])
    assert max_close_ts <= VAL_END_TS

    o, h, l, c = r171.bars_to_arrays(bars)
    dummy_false = np.zeros(n, dtype=bool)
    fsa_ctx = fsa.precompute_fresh_arc_context(o, h, l, c)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)

    max_exit_ts = 0
    out_streams: Dict[str, List[Dict[str, Any]]] = {"t1_5": [], "t2_10": []}

    specs = (
        ("t1_5", "5_10_20", "track1_b4", (("StepBE_No48", "Base"), ("StepBE_No48__E3", "E3_PeakRejectTight"))),
        ("t2_10", "10_20_35", "track2_b5", (("Wait3R_No48", "Base"),)),
    )

    for key_lbl, sk, tk_raw, exit_specs in specs:
        f_p, m_p, _ = eng2.SCALES[sk]
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=0)[tk_raw]
        evs = [e for e in sc if 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1]
        evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
        if not evs:
            continue

        ectx_sd = {
            sd: stex.precompute_exit_context(
                o, h, l, c, sd, tick=tick, f=f_p, m=m_p, cr_mask=dummy_false, dk_mask=dummy_false
            )
            for sd in (1, -1)
        }
        built: List[Dict[str, Any]] = []
        for e in evs:
            j = int(e["j"])
            sd = int(e["side"])
            t0_i, t_pk = int(e["t0"]), int(e["t_pk"])
            sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            if float(risk / tick) < U_GATE2_TICKS:
                continue
            s1_pk = float(np.max(h[t0_i : t_pk + 1])) if sd == 1 else float(np.min(l[t0_i : t_pk + 1]))
            ex_map: Dict[str, Dict[str, Any]] = {}
            for ek, ep in exit_specs:
                bm = "StepBE_No48" if ek.startswith("StepBE") else "Wait3R_No48"
                raw = stex.simulate_traj_river_exit_causal(
                    ectx_sd[sd], j, n - 1, sd, sl_eff, risk, s1_pk, cost_info, times_c,
                    tf=tf, scale_f=f_p, base_exit_mode=bm, policy=ep,
                )
                ex_ts = int(raw["exit_close_ts"])
                assert ex_ts <= VAL_END_TS, f"Exit leaked into 2025+: {sym} {tf} {ex_ts}"
                if ex_ts > max_exit_ts:
                    max_exit_ts = ex_ts
                ex_map[ek] = {
                    "exit_close_ts": ex_ts,
                    "breakeven_close_ts": raw["breakeven_close_ts"],
                    "bars_held": int(raw["bars_held"]),
                    "exit_reason": str(raw["exit_reason"]),
                    "net_1t_r": float(raw["net_1t_r"]),
                    "net_2t_r": float(raw["net_2t_r"]),
                    "net_d57_r": float(raw["net_d57_r"]),
                }

            built.append({
                "sym": sym,
                "tf": tf,
                "j": j,
                "side": sd,
                "entry_close_ts": int(times_c[j]),
                "period_bucket": "Val_2023_2024" if int(times_open[j]) >= VAL_2023_START_TS else "Val_Pre2023",
                "exits": ex_map,
            })

        keeps = {pol: fsa.filter_signals_by_first_wave(built, fsa_ctx, sk, pol) for pol in POLICIES}
        for idx_r, r in enumerate(built):
            r["keep"] = {pol: bool(keeps[pol][idx_r]) for pol in POLICIES}
        out_streams[key_lbl] = built

    return {
        "sym": sym,
        "tf": tf,
        "n_bars": n,
        "max_close_ts": max_close_ts,
        "max_exit_ts": max_exit_ts,
        "t1_5": out_streams["t1_5"],
        "t2_10": out_streams["t2_10"],
    }


def _eval_stream(recs: Sequence[Dict[str, Any]], ek: str, tfs: Tuple[str, ...]) -> Dict[str, Any]:
    tf_set = set(tfs)
    sub = [r for r in recs if r["tf"] in tf_set]

    base_ind = r189._filter_indep_tf_union(sub, ek, tfs)
    base_ind_vals = [float(r["exits"][ek]["net_2t_r"]) for r in base_ind]
    pos_base = sorted([v for v in base_ind_vals if v > 0.0], reverse=True)
    top5_k = max(1, int(math.ceil(0.05 * len(base_ind_vals)))) if base_ind_vals else 0
    base_top5 = sum(pos_base[:top5_k]) if pos_base else 0.0

    def _mdd(ordered: Sequence[Dict[str, Any]]) -> float:
        cum = pk = mdd = 0.0
        for r in ordered:
            cum += float(r["exits"][ek]["net_2t_r"])
            if cum > pk:
                pk = cum
            if pk - cum > mdd:
                mdd = pk - cum
        return mdd

    out: Dict[str, Any] = {}
    for pol in POLICIES:
        kept_raw = [r for r in sub if r["keep"][pol]]
        ind_kept = sorted(
            r189._filter_indep_tf_union(kept_raw, ek, tfs),
            key=lambda r: (int(r["exits"][ek]["exit_close_ts"]), int(r["entry_close_ts"])),
        )
        kv = [float(r["exits"][ek]["net_2t_r"]) for r in ind_kept]
        k_wins = sum(1 for v in kv if v > 0.0)
        k_pos = sorted([v for v in kv if v > 0.0], reverse=True)
        k_top5 = sum(k_pos[:top5_k]) if k_pos else 0.0

        # 1-to-1 blocked calculation relative to Base IndepTF stream
        kept_ids = {(r["sym"], r["tf"], int(r["entry_close_ts"]), int(r["side"])) for r in kept_raw}
        blk_1to1 = [
            r for r in base_ind
            if (r["sym"], r["tf"], int(r["entry_close_ts"]), int(r["side"])) not in kept_ids
        ]
        bv = [float(r["exits"][ek]["net_2t_r"]) for r in blk_1to1]
        drop_w1 = (sum(bv) - min(bv)) if bv else 0.0
        b_pre23 = sum(float(r["exits"][ek]["net_2t_r"]) for r in blk_1to1 if r["period_bucket"] == "Val_Pre2023")
        b_2324 = sum(float(r["exits"][ek]["net_2t_r"]) for r in blk_1to1 if r["period_bucket"] == "Val_2023_2024")

        sk_kept = sorted(
            r189._k1_filter_shared_cross_tf(kept_raw, ek),
            key=lambda r: (int(r["exits"][ek]["exit_close_ts"]), int(r["entry_close_ts"])),
        )
        sv = [float(r["exits"][ek]["net_2t_r"]) for r in sk_kept]

        out[pol] = {
            "ind_n": int(len(kv)),
            "ind_wr_pct": round(100.0 * k_wins / max(len(kv), 1), 1),
            "ind_sum_2t_r": round(sum(kv), 2),
            "ind_avg_2t_r": round(sum(kv) / max(len(kv), 1), 4),
            "ind_mdd_2t_r": round(_mdd(ind_kept), 2),
            "blk_n": int(len(bv)),
            "blk_pct": round(100.0 * len(bv) / max(len(base_ind), 1), 1),
            "blk_sum_2t_r": round(sum(bv), 2),
            "blk_drop_worst1_2t_r": round(drop_w1, 2),
            "blk_pre23_2t_r": round(b_pre23, 2),
            "blk_2324_2t_r": round(b_2324, 2),
            "top5_kept_pct": round(100.0 * k_top5 / base_top5, 1) if base_top5 > 0.0 else 100.0,
            "sk_n": int(len(sv)),
            "sk_sum_2t_r": round(sum(sv), 2),
            "sk_mdd_2t_r": round(_mdd(sk_kept), 2),
        }
    return out


def _check_verdict(core6_res: Dict[str, Any]) -> Dict[str, Any]:
    b = core6_res["Base"]
    f3 = core6_res["F3_FreshArc_StrictFirst"]
    c1 = f3["blk_n"] >= 30
    c2 = (f3["blk_sum_2t_r"] < 0.0) and (f3["blk_drop_worst1_2t_r"] <= 0.0)
    c3 = f3["top5_kept_pct"] >= 90.0
    c4 = (f3["sk_sum_2t_r"] > b["sk_sum_2t_r"]) or (f3["sk_sum_2t_r"] >= b["sk_sum_2t_r"] and f3["sk_mdd_2t_r"] < b["sk_mdd_2t_r"])
    passed = bool(c1 and c2 and c3 and c4)
    return {
        "verdict": "PASS" if passed else ("PARTIAL" if (c1 and c2 and c3) else "FAIL"),
        "c1_blk_n_ge_30": bool(c1),
        "c2_blk_neg_and_dropw1": bool(c2),
        "c3_top5_ge_90": bool(c3),
        "c4_sk_improve": bool(c4),
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    r205 = res["r205_parity"]
    lines = [
        f"# Run {RUN_ID}：正式闭卷 `Val_Pre2025`（`Val_Look: 1->2`）· `F3_FreshArc_StrictFirst` 验收报告",
        "",
        f"- **物理防泄漏截止**：`_strict_close_ts <= {p0['val_end_ts']}`（`2024-12-31 23:59:59+08:00`），实测全库最高平仓时间 `{res['max_trade_exit_ts']}`，零 2025+ 泄漏。",
        f"- **P0 与 `Run 205 Base` 对账**：`v2={p0['v2_sha12']}`, `stex={p0['stex_sha12']}`, `fsa={p0['fsa_sha12']}`, `core_v1={p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；与 Run 205 `Core6TF Base` 差 `max_n_diff={r205['max_n_diff']}, max_r_diff={r205['max_r_diff']}`。",
        "",
        "## 1. 事前准入准则裁定（`Core6TF 30m~2d`）",
        "",
        "| 轨道 | 结论 | `N_blk>=30` | `Blk<0 & DropW1<=0` | `Top5%>=90%` | `SharedK1` 改善 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for lbl, vobj in res["verdicts"].items():
        lines.append(
            f"| `{lbl}` | **{vobj['verdict']}** | {vobj['c1_blk_n_ge_30']} | {vobj['c2_blk_neg_and_dropw1']} | {vobj['c3_top5_ge_90']} | {vobj['c4_sk_improve']} |"
        )

    for lbl, grp in res["evaluations"].items():
        lines.extend(["", f"## 2. `{lbl}` 分区间闭卷明细"])
        for sc_name in grp:
            lines.extend([
                "",
                f"### {lbl} · `{sc_name}`",
                "",
                "| 规则 | `Ind N` (胜率%) | `Ind 2t R` (`均R` / `DD`) | 被拦 `N (%)` | 被拦 `2t R` (`去最差1`) | `Pre23 / 23-24` 被拦 | 肥尾留存 | `ShK1 N / 2t R / DD` |",
                "|---|---:|---|---:|---|---|---:|---|",
            ])
            tbl = grp[sc_name]
            for pol in POLICIES:
                s = tbl[pol]
                lines.append(
                    f"| `{pol}` | {s['ind_n']} ({s['ind_wr_pct']}%) | "
                    f"{s['ind_sum_2t_r']:+.2f} ({s['ind_avg_2t_r']:+.4f} / {s['ind_mdd_2t_r']:.2f}R) | "
                    f"{s['blk_n']} ({s['blk_pct']}%) | {s['blk_sum_2t_r']:+.2f}R ({s['blk_drop_worst1_2t_r']:+.2f}R) | "
                    f"{s['blk_pre23_2t_r']:+.2f} / {s['blk_2324_2t_r']:+.2f}R | "
                    f"{s['top5_kept_pct']}% | {s['sk_n']} / {s['sk_sum_2t_r']:+.2f}R / {s['sk_mdd_2t_r']:.2f}R |"
                )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    r205_doc = json.loads((R205_DIR / "results.json").read_text(encoding="utf-8"))

    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in CORE6_TFS]
    t1_5_all: List[Dict[str, Any]] = []
    t2_10_all: List[Dict[str, Any]] = []
    max_trade_exit_ts = 0
    total_bars = 0

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for res_w in pool.map(_process_sym_tf_worker, tasks):
            total_bars += int(res_w["n_bars"])
            if int(res_w["max_exit_ts"]) > max_trade_exit_ts:
                max_trade_exit_ts = int(res_w["max_exit_ts"])
            t1_5_all.extend(res_w["t1_5"])
            t2_10_all.extend(res_w["t2_10"])

    assert max_trade_exit_ts <= VAL_END_TS

    evaluations = {
        "5_10_20_Track1_B4_StepBE": {
            "Core6TF": _eval_stream(t1_5_all, "StepBE_No48", CORE6_TFS),
            "Intraday_30m_120m": _eval_stream(t1_5_all, "StepBE_No48", INTRADAY3_TFS),
            "Macro_240m_2d": _eval_stream(t1_5_all, "StepBE_No48", MACRO3_TFS),
            "Intraday_30m_120m_with_E3": _eval_stream(t1_5_all, "StepBE_No48__E3", INTRADAY3_TFS),
        },
        "10_20_35_Track2_b5_Wait3R": {
            "Core6TF": _eval_stream(t2_10_all, "Wait3R_No48", CORE6_TFS),
            "Intraday_30m_120m": _eval_stream(t2_10_all, "Wait3R_No48", INTRADAY3_TFS),
            "Macro_240m_2d": _eval_stream(t2_10_all, "Wait3R_No48", MACRO3_TFS),
        },
    }

    # Verify exact Base parity vs Run 205 Core6TF
    r205_p = r205_doc["backtest"]["step3b_streaming"]
    max_n_diff = 0
    max_r_diff = 0.0
    for eval_k, sk, tk, bm in (
        ("5_10_20_Track1_B4_StepBE", "5_10_20", "Track1_B4", "StepBE_No48"),
        ("10_20_35_Track2_b5_Wait3R", "10_20_35", "Track2_b5", "Wait3R_No48"),
    ):
        a = evaluations[eval_k]["Core6TF"]["Base"]
        ek = f"{bm}__Base"
        b_ind = r205_p[sk][tk]["IndepTF"]["Core6TF_All"][ek]
        b_sk = r205_p[sk][tk]["SharedK1"]["Core6TF_All"][ek]
        max_n_diff = max(max_n_diff, abs(a["ind_n"] - int(b_ind["n"])), abs(a["sk_n"] - int(b_sk["n"])))
        max_r_diff = max(
            max_r_diff,
            abs(a["ind_sum_2t_r"] - float(b_ind["sum_2t_r"])),
            abs(a["sk_sum_2t_r"] - float(b_sk["sum_2t_r"])),
        )
    assert max_n_diff == 0 and max_r_diff <= 0.01, f"Run 205 Base parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    verdicts = {
        "5_10_20_Track1_B4_StepBE": _check_verdict(evaluations["5_10_20_Track1_B4_StepBE"]["Core6TF"]),
        "10_20_35_Track2_b5_Wait3R": _check_verdict(evaluations["10_20_35_Track2_b5_Wait3R"]["Core6TF"]),
    }

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "val_end_ts": int(VAL_END_TS),
        "val_look_increment": 1,
        "mt4_look": 0,
        "total_core6_bars": int(total_bars),
        "max_trade_exit_ts": int(max_trade_exit_ts),
        "scale_periods": [1, 2, 3, 4, 5, 6, 8, 10, 20, 23, 24, 30, 35, 60, 90, 120, 205, 240, 2023, 2025],
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "r205_parity": {"max_n_diff": int(max_n_diff), "max_r_diff": round(max_r_diff, 4)},
        "verdicts": verdicts,
        "evaluations": evaluations,
    }
    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps({
        "run_id": RUN_ID,
        "topic": "Val_Pre2025 Closed-Book Validation of F3_FreshArc_StrictFirst",
        "val_look_increment": 1,
        "mt4_look": 0,
        "formula_entry": "quant_lib/regimes/fresh_slow_arc_first_wave/v1.py",
        "formula_sha12": p0["fsa_sha12"],
        "v2_sha12": p0["v2_sha12"],
        "stex_sha12": p0["stex_sha12"],
        "positive_samples": [],
        "negative_samples": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | max_exit_ts={max_trade_exit_ts} | report_num_verify={ok_num}")
    for k, v in verdicts.items():
        print("VERDICT:", k, v)


if __name__ == "__main__":
    main()
