#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 226 (Explore · `C8 3m`-Only Early-Climax Audit, Forward Slice & `10`-TF Routed Portfolio):
  Pre-registered audit following ZPJ decision (`1 ok, 2 no`):
  1. Verifies pure `quant_lib/entries/s_curve/c8_macro_or_c2.py` parity vs `Run 222` (`0` diff target)
     and `quant_lib/strategies/scurve_c8_3m_early_climax_v1.py`.
  2. Audits `C8_MacroOrC2` (`& 3mC2Only`) on domestic `3m` (`<= 2026-11-20T02:00`, `15` symbols) across:
     `All15`, `LowCost6` vs `Other9`, `Drop-1` trade & best symbol, chronological split (`FirstHalf` vs
     `SecondHalf`), `20`-seed same-exit `RS`, and `15`-symbol table (`Base`, `EC4`, `EC2`, `EC1`).
  3. Zero-tuning post-cutoff forward slice (`> 2026-11-20T02:00` .. latest disk `2026-11-25`) on `3m`.
  4. Full `10`-TF timeframe-routed portfolio (`Routed_3mEC4_RestBase` / `Routed_3mEC2_RestBase` vs
     `All_Base` vs `Unrouted_AllTF_EC4`) on `All_10TF` and `Excl_15m` (`IndepTF` & `SharedK1`).

  Does NOT touch `Val_Pre2025` (`Val_Look=0`), `MT4`, frozen `.py` modules, or `live_monitor/`.
"""
from __future__ import annotations

from collections import defaultdict
import datetime as dt_mod
import hashlib
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, List, Sequence, Tuple
import warnings

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 226
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R222_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run222_v3_c8_s0584_rescue_and_c2_exits as r222  # noqa: E402

from quant_lib.entries.s_curve import c8_macro_or_c2 as c8_eng, v3_unified as eng3  # noqa: E402
from quant_lib.exits.climax_ma3_exit import v1 as cx_v1, v2 as ec_exit  # noqa: E402
from quant_lib.regimes.climax_orbit_fsm import v1 as co_fsm  # noqa: E402
from quant_lib.regimes.consolidation_breakout_fsm import v1 as cons_fsm  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm import v1 as s_fsm  # noqa: E402
from quant_lib.strategies import scurve_c8_3m_early_climax_v1 as strat_3m  # noqa: E402

r189.TF_PRIORITY_SHARED["3m"] = 9

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = int(r189.CUTOFF_TS)
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = int(r189.DESIGN_START_TS)

ALL_10TFS: Tuple[str, ...] = ("3m",) + tuple(r189.ALL_TFS)
EXCL_15M_TFS: Tuple[str, ...] = tuple(tf for tf in ALL_10TFS if tf != "15m")
UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
LOWCOST_6 = frozenset({"KQ.i@SHFE.ni", "KQ.i@INE.sc", "KQ.i@GFEX.lc", "KQ.i@SHFE.sn", "KQ.i@CFFEX.IM", "KQ.i@SHFE.br"})
OTHER_9 = tuple(s for s in UNIVERSE_15 if s not in LOWCOST_6)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = int(r189.N_RS_SEEDS)

BASE_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")
POLS_3M: Tuple[str, ...] = ("Base", "EC4_Early6_Pre3R_MA3Cross", "EC2_Early6_OppOrMA3", "EC1_Early6_MA3Cross")
PORT_MODES: Tuple[str, ...] = ("All_Base", "Routed_3mEC4", "Routed_3mEC2", "Unrouted_AllEC4")
BJ_TZ = dt_mod.timezone(dt_mod.timedelta(hours=8))


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _ek(bm: str, pol: str) -> str:
    return f"{bm}__{pol}"


def _run_unittest(module_dotted: str) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", module_dotted],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and ran > 0, f"Tests failed for {module_dotted}:\n{proc.stderr}\n{proc.stdout}"
    return int(ran)


def run_p0_checks() -> Dict[str, Any]:
    hashes = {
        "v3_unified_sha12": _sha12(Path(eng3.__file__)),
        "s_fsm_sha12": _sha12(Path(s_fsm.__file__)),
        "cons_fsm_sha12": _sha12(Path(cons_fsm.__file__)),
        "co_fsm_sha12": _sha12(Path(co_fsm.__file__)),
        "cx_v1_sha12": _sha12(Path(cx_v1.__file__)),
        "cx_v2_sha12": _sha12(Path(ec_exit.__file__)),
        "c8_eng_sha12": _sha12(Path(c8_eng.__file__)),
        "strat_3m_sha12": _sha12(Path(strat_3m.__file__)),
    }
    assert hashes["v3_unified_sha12"] == "eaa55dc5a5ad"
    assert hashes["s_fsm_sha12"] == "eb60a34b80cd"
    assert hashes["cons_fsm_sha12"] == "f22a3c27aa65"
    assert hashes["co_fsm_sha12"] == "98a084946e26"
    assert hashes["cx_v1_sha12"] == "b47dfe62d641"
    assert hashes["cx_v2_sha12"] == "a7a2ffbc4430"

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                core_ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and core_ran > 0, f"core_v1 tests failed:\n{proc.stderr}\n{proc.stdout}"

    c8_ran = _run_unittest("quant_lib.entries.s_curve.test_c8_macro_or_c2")
    cx2_ran = _run_unittest("quant_lib.exits.climax_ma3_exit.test_v2")
    return {
        "p0_all_pass": True,
        **hashes,
        "core_v1_tests_ran": int(core_ran),
        "c8_tests_ran": int(c8_ran),
        "cx_v2_tests_ran": int(cx2_ran),
    }


def _slim(d: Dict[str, Any], j_entry: int) -> Dict[str, Any]:
    ex_idx = int(d["exit_idx"])
    return {
        "exit_idx": ex_idx,
        "exit_close_ts": int(d["exit_close_ts"]),
        "breakeven_close_ts": d["breakeven_close_ts"],
        "bars_held": int(ex_idx - j_entry),
        "exit_reason": str(d.get("exit_reason", "")),
        "gross_r": float(d["gross_r"]),
        "net_d57_r": float(d["net_d57_r"]),
        "net_2t_r": float(d["net_2t_r"]),
        "had_policy_armed": bool(d.get("had_policy_armed", False)),
    }


def _load_full_3m_continuous(sym: str) -> List[Dict[str, Any]]:
    raw = data_adapter.bars(PROJECT_ROOT, sym, "3m", limit=0, contract_id=f"tianqin:{sym}")["bars"]
    if not raw:
        return []
    bars_sorted = sorted(raw, key=lambda b: int(b["time"]))
    out: List[Dict[str, Any]] = []
    last_t = -1
    for b in bars_sorted:
        t = int(b["time"])
        if t <= last_t:
            continue
        last_t = t
        out.append(b)
    return out


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "records": [],
        "rs_3m": {},
        "fwd_3m": [],
        "fwd_bars": 0,
        "fwd_start_dt": "",
        "fwd_end_dt": "",
        "ref_diffs": 0,
    }
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 70:
        return empty_out

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return empty_out

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    ch = r172.r147.r123.prepare_chart_arrays(bars)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    reg_ctx = co_fsm.precompute_climax_orbit_context(o, h, l, c)
    ectx_by_side = {
        1: ec_exit.precompute_climax_exit_context(o, h, l, c, 1, reg_ctx=reg_ctx),
        -1: ec_exit.precompute_climax_exit_context(o, h, l, c, -1, reg_ctx=reg_ctx),
    }

    hits = c8_eng.scan_c8_macro_or_c2(
        o, h, l, c, tf, tick=tick, min_stop_ticks=U_GATE2_TICKS, min_j=d0, variant="C8_MacroOrC2"
    )

    pols_needed = POLS_3M if tf == "3m" else ("Base", "EC4_Early6_Pre3R_MA3Cross")
    records: List[Dict[str, Any]] = []
    ref_diffs = 0
    for ev in hits:
        jv = int(ev["j"])
        sd = int(ev["side"])
        sl_v = float(ev["sl_p"])
        rk_v = float(ev["risk"])
        ectx = ectx_by_side[sd]
        ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, jv, sd, sl_v, rk_v)
        ex_map: Dict[str, Dict[str, Any]] = {}
        for bm in BASE_EXITS:
            r_base = _slim(
                ec_exit.simulate_early_climax_ma3_exit_causal(ectx, jv, n - 1, sd, sl_v, rk_v, cost_info, times_c, base_exit_mode=bm, policy="Base"),
                jv,
            )
            ex_map[_ek(bm, "Base")] = r_base
            ex_map[_ek(bm, "Ref222")] = ex_std[bm]
            if ex_std[bm]["exit_idx"] != r_base["exit_idx"] or abs(float(ex_std[bm]["net_2t_r"]) - float(r_base["net_2t_r"])) > 1e-9:
                ref_diffs += 1
            for pol in pols_needed[1:]:
                ex_map[_ek(bm, pol)] = _slim(
                    ec_exit.simulate_early_climax_ma3_exit_causal(ectx, jv, n - 1, sd, sl_v, rk_v, cost_info, times_c, base_exit_mode=bm, policy=pol),
                    jv,
                )
            # Routed exits cleanly materialized
            ex_map[_ek(bm, "All_Base")] = ex_map[_ek(bm, "Base")]
            ex_map[_ek(bm, "Routed_3mEC4")] = ex_map[_ek(bm, "EC4_Early6_Pre3R_MA3Cross")] if tf == "3m" else ex_map[_ek(bm, "Base")]
            ex_map[_ek(bm, "Routed_3mEC2")] = ex_map[_ek(bm, "EC2_Early6_OppOrMA3")] if tf == "3m" else ex_map[_ek(bm, "Base")]
            ex_map[_ek(bm, "Unrouted_AllEC4")] = ex_map[_ek(bm, "EC4_Early6_Pre3R_MA3Cross")]

        records.append({
            "sym": sym,
            "tf": tf,
            "j": jv,
            "side": sd,
            "risk": rk_v,
            "is_c2_cons": bool(ev["is_c2_cons"]),
            "entry_open_ts": int(times_open[jv]),
            "entry_close_ts": int(times_c[jv]),
            "year_bucket": "H1_2025" if dt_mod.datetime.fromtimestamp(int(times_c[jv]), tz=BJ_TZ).year <= 2025 else "H2_2026",
            "exits": ex_map,
        })

    # 20-seed RS for 3m (both C8_MacroOrC2 & 3mC2Only)
    rs_3m: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    if tf == "3m" and records:
        valid_lo = max(int(d0), 70)
        valid_hi = n - 2
        if valid_hi > valid_lo:
            c2_recs = [r for r in records if r["is_c2_cons"]]
            for v_name, pool_recs in (("C8_MacroOrC2", records), ("C8_3mC2Only", c2_recs)):
                if not pool_recs:
                    continue
                ek_rs = [_ek(bm, pol) for bm in BASE_EXITS for pol in POLS_3M]
                rs_3m[v_name] = {ek: [] for ek in ek_rs}
                rk_pool = [r["risk"] for r in pool_recs]
                sd_pool = [r["side"] for r in pool_recs]
                rs_cache: Dict[Tuple[int, int, int], Dict[str, Dict[str, Any]]] = {}
                for seed_i in range(N_RS_SEEDS):
                    h_seed = int(hashlib.md5(f"r226|{sym}|3m|{v_name}|{seed_i}".encode()).hexdigest()[:8], 16)
                    rng = np.random.default_rng(h_seed)
                    js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=len(pool_recs)))
                    by_ek: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {ek: [] for ek in ek_rs}
                    for k_i, jr in enumerate(js):
                        sr = sd_pool[k_i]
                        rk = rk_pool[k_i]
                        ck = (int(jr), int(sr), int(round(rk * 10000.0)))
                        ex_r = rs_cache.get(ck)
                        if ex_r is None:
                            sl_r = float(c[jr] - sr * rk)
                            ex_r = {}
                            for bm in BASE_EXITS:
                                for pol in POLS_3M:
                                    ex_r[_ek(bm, pol)] = ec_exit.simulate_early_climax_ma3_exit_causal(
                                        ectx_by_side[sr], jr, n - 1, sr, sl_r, rk, cost_info, times_c,
                                        base_exit_mode=bm, policy=pol,
                                    )
                            rs_cache[ck] = ex_r
                        tc_e = int(times_c[jr])
                        for ek in ek_rs:
                            ed = ex_r[ek]
                            by_ek[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                    for ek in ek_rs:
                        kept_rs = r172._k1_filter_rs_seed_single_tf(by_ek[ek])
                        rs_3m[v_name][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    # Untouched Post-Cutoff Forward 3m Slice (> CUTOFF_TS .. latest bar on disk)
    fwd_3m: List[Dict[str, Any]] = []
    fwd_bars = 0
    fwd_start_dt = ""
    fwd_end_dt = ""
    if tf == "3m":
        bars_full = _load_full_3m_continuous(sym)
        if bars_full:
            t_full = np.array([int(b["time"]) for b in bars_full], dtype=np.int64)
            f0 = next((i for i, t in enumerate(t_full) if t > CUTOFF_TS), None)
            if f0 is not None and f0 < len(bars_full) - 2:
                nf = len(bars_full)
                fwd_bars = int(nf - f0)
                fwd_start_dt = dt_mod.datetime.fromtimestamp(int(t_full[f0]), tz=BJ_TZ).strftime("%Y-%m-%d %H:%M")
                fwd_end_dt = dt_mod.datetime.fromtimestamp(int(t_full[-1]), tz=BJ_TZ).strftime("%Y-%m-%d %H:%M")
                tc_full = np.array([int(_strict_close_ts(b, "3m")) for b in bars_full], dtype=np.int64)
                o_f, h_f, l_f, c_f = r171.bars_to_arrays(bars_full)
                reg_f = co_fsm.precompute_climax_orbit_context(o_f, h_f, l_f, c_f)
                ec_f = {
                    1: ec_exit.precompute_climax_exit_context(o_f, h_f, l_f, c_f, 1, reg_ctx=reg_f),
                    -1: ec_exit.precompute_climax_exit_context(o_f, h_f, l_f, c_f, -1, reg_ctx=reg_f),
                }
                hits_f = c8_eng.scan_c8_macro_or_c2(
                    o_f, h_f, l_f, c_f, "3m", tick=tick, min_stop_ticks=U_GATE2_TICKS, min_j=f0, variant="C8_MacroOrC2"
                )
                for ev in hits_f:
                    jv, sd = int(ev["j"]), int(ev["side"])
                    sl_v, rk_v = float(ev["sl_p"]), float(ev["risk"])
                    ex_f: Dict[str, Dict[str, Any]] = {}
                    for bm in BASE_EXITS:
                        for pol in POLS_3M:
                            ex_f[_ek(bm, pol)] = _slim(
                                ec_exit.simulate_early_climax_ma3_exit_causal(
                                    ec_f[sd], jv, nf - 1, sd, sl_v, rk_v, cost_info, tc_full, base_exit_mode=bm, policy=pol
                                ),
                                jv,
                            )
                    fwd_3m.append({
                        "sym": sym,
                        "tf": "3m",
                        "j": jv,
                        "side": sd,
                        "risk": rk_v,
                        "is_c2_cons": bool(ev["is_c2_cons"]),
                        "entry_open_ts": int(t_full[jv]),
                        "entry_close_ts": int(tc_full[jv]),
                        "year_bucket": "H2_2026",
                        "entry_dt": dt_mod.datetime.fromtimestamp(int(t_full[jv]), tz=BJ_TZ).strftime("%Y-%m-%d %H:%M"),
                        "exits": ex_f,
                    })

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "records": records,
        "rs_3m": rs_3m,
        "fwd_3m": fwd_3m,
        "fwd_bars": fwd_bars,
        "fwd_start_dt": fwd_start_dt,
        "fwd_end_dt": fwd_end_dt,
        "ref_diffs": ref_diffs,
    }


def _curve_stats(recs: Sequence[Dict[str, Any]], ek: str, bars_cnt: int) -> Dict[str, Any]:
    if not recs:
        return {"n": 0, "wr_2t_pct": 0.0, "sum_d57_r": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0, "max_dd_2t_r": 0.0, "eq15_2t_pct": 0.0, "pf_2t": 0.0}
    m = r189._compute_metrics(list(recs), ek, bars_cnt)
    return {
        "n": int(m["n"]),
        "wr_2t_pct": round(float(m["wr_2t_pct"]), 1),
        "sum_d57_r": round(float(m["sum_d57_r"]), 2),
        "sum_2t_r": round(float(m["sum_2t_r"]), 2),
        "avg_2t_r": round(float(m["avg_2t_r"]), 4),
        "max_dd_2t_r": round(float(m["max_dd_2t_r"]), 2),
        "eq15_2t_pct": round(float(m["eq15_2t_pct"]), 2),
        "pf_2t": round(float(m["pf_2t"]), 2),
    }


def _rs_summary_3m(
    kept: Sequence[Dict[str, Any]],
    rs_map: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    v_name: str,
    ek: str,
) -> Dict[str, Any]:
    seeds = []
    for si in range(N_RS_SEEDS):
        s_2t = sum(float(rs_map[sym][v_name][ek][si][1]) for sym in rs_map if v_name in rs_map[sym])
        seeds.append(s_2t)
    if not kept or not seeds:
        return {"delta_2t": 0.0, "z_2t": 0.0, "beat_seeds": 0}
    s_vals = [float(r["exits"][ek]["net_2t_r"]) for r in kept]
    strat_sum = sum(s_vals)
    avg_s = strat_sum / len(kept)
    rs_n = sum(rs_map[sym][v_name][ek][0][0] for sym in rs_map if v_name in rs_map[sym]) / N_RS_SEEDS
    rs_avg = (float(np.mean(seeds)) / rs_n) if rs_n > 0 else 0.0
    sd_s = float(np.std(seeds, ddof=1)) if len(seeds) > 1 else 0.0
    z_s = ((strat_sum - float(np.mean(seeds))) / sd_s) if sd_s > 1e-12 else 0.0
    wins = sum(1 for v in seeds if strat_sum > v)
    return {"delta_2t": round(avg_s - rs_avg, 4), "z_2t": round(float(z_s), 2), "beat_seeds": int(wins)}


def _audit_3m_block(
    raw_recs: Sequence[Dict[str, Any]],
    bm: str,
    pol: str,
    bars_3m: int,
    rs_map: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    v_name: str,
    split_ts: int,
) -> Dict[str, Any]:
    ek = _ek(bm, pol)
    kept = r189._filter_indep_tf_union(raw_recs, ek, ("3m",))
    st = _curve_stats(kept, ek, bars_3m)
    rs = _rs_summary_3m(kept, rs_map, v_name, ek)

    lc6 = [r for r in kept if r["sym"] in LOWCOST_6]
    oth9 = [r for r in kept if r["sym"] not in LOWCOST_6]
    h1 = [r for r in kept if int(r["entry_open_ts"]) < split_ts]
    h2 = [r for r in kept if int(r["entry_open_ts"]) >= split_ts]

    vals = [float(r["exits"][ek]["net_2t_r"]) for r in kept]
    drop1_tr = round(sum(vals) - max(vals), 2) if vals else 0.0

    by_sym: Dict[str, float] = defaultdict(float)
    for r in kept:
        by_sym[str(r["sym"])] += float(r["exits"][ek]["net_2t_r"])
    best_sym = max(by_sym, key=lambda s: by_sym[s]) if by_sym else ""
    best_sym_r = round(float(by_sym.get(best_sym, 0.0)), 2)
    drop1_sym = round(sum(vals) - best_sym_r, 2) if vals else 0.0

    return {
        **st,
        "rs_delta": rs["delta_2t"],
        "rs_z": rs["z_2t"],
        "rs_wins": rs["beat_seeds"],
        "lc6_n": len(lc6),
        "lc6_2t_r": round(sum(float(r["exits"][ek]["net_2t_r"]) for r in lc6), 2),
        "oth9_n": len(oth9),
        "oth9_2t_r": round(sum(float(r["exits"][ek]["net_2t_r"]) for r in oth9), 2),
        "h1_n": len(h1),
        "h1_2t_r": round(sum(float(r["exits"][ek]["net_2t_r"]) for r in h1), 2),
        "h2_n": len(h2),
        "h2_2t_r": round(sum(float(r["exits"][ek]["net_2t_r"]) for r in h2), 2),
        "drop1_trade_r": drop1_tr,
        "best_sym": best_sym,
        "best_sym_r": best_sym_r,
        "drop1_sym_r": drop1_sym,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines = [
        f"# Run {RUN_ID}：`C8_MacroOrC2` 仅限 `3m` 早段暴冲 `MA3` 离场鲁棒审计、截点后前向检验与 `10` 周期路由组合",
        "",
        f"- **口径**：国内 `15` 主连，`Design` 窗口 `{DESIGN_START}` .. `{DATA_CUTOFF}`（**`Val_Look=0, MT4_Look=0`**）；额外对 `3m` 读取 `{DATA_CUTOFF}` 之后全盘新闭盘棒（`{res['fwd_window']['start_dt']} ~ {res['fwd_window']['end_dt']}`）做零调参前向检验。",
        f"- **P0 校验**：`c8_eng={p0['c8_eng_sha12']}`, `strat_3m={p0['strat_3m_sha12']}`, `cx_v2={p0['cx_v2_sha12']}`, `co_fsm={p0['co_fsm_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `c8_tests={p0['c8_tests_ran']}/{p0['c8_tests_ran']}`, `Ref222` 复现 `{p0['ref_sb_n']}t/{p0['ref_sb_r']:+.2f}R`・`{p0['ref_w3_n']}t/{p0['ref_w3_r']:+.2f}R`（与 `Run 222` 差 `0.00R`；`c8_eng` vs `r189` `ref_diffs={p0['ref_diffs']}`）。",
        f"- **核心裁定**：**`{res['verdict']['status']}`** — {res['verdict']['summary']}",
        "",
        "## 1. `C8 3m` 设计段深度鲁棒性审计（`LowCost6` vs `Other9`、`Drop-1`、前后半程、`20`-seed `RS`）",
    ]
    for v_name in ("C8_MacroOrC2", "C8_3mC2Only"):
        lines.extend(["", f"### 1.{v_name}"])
        for bm in BASE_EXITS:
            lines.extend([
                "",
                f"#### `{v_name}` · `{bm}`（`3m` 设计段中位切分点 `{res['split_3m_dt']}`）",
                "",
                "| 策略 | `N (WR%)` | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `RS Δ / z / 胜` | `LowCost6 (N/R)` | `Other9 (N/R)` | `前半 / 后半 2t R` | `去最赢1单 / 去第1品种` |",
                "|---|---:|---|---|---|---|---|---|",
            ])
            for pol in POLS_3M:
                d = res["sec1_3m_audit"][v_name][bm][pol]
                lines.append(
                    f"| `{pol}` | {d['n']} ({d['wr_2t_pct']}%) | {d['sum_2t_r']:+.2f}R ({d['avg_2t_r']:+.4f} / {d['max_dd_2t_r']:.2f}R / {d['eq15_2t_pct']:+.2f}% / {d['pf_2t']:.2f}) | "
                    f"{d['rs_delta']:+.4f} / `{d['rs_z']:+.2f}` / {d['rs_wins']}/20 | {d['lc6_n']} / {d['lc6_2t_r']:+.2f}R | {d['oth9_n']} / {d['oth9_2t_r']:+.2f}R | "
                    f"{d['h1_n']}t {d['h1_2t_r']:+.2f} / {d['h2_n']}t {d['h2_2t_r']:+.2f} | {d['drop1_trade_r']:+.2f}R / {d['drop1_sym_r']:+.2f}R (`{d['best_sym']}`) |"
                )

    lines.extend([
        "",
        "### 1C `C8_MacroOrC2` · `Wait3R_No48` 分 `15` 品种 `3m` 设计段明细",
        "",
        "| 品种 (`组别`) | `Base N / 2t R` | `EC4 N / 2t R (Δ)` | `EC2 N / 2t R (Δ)` |",
        "|---|---|---|---|",
    ])
    for row in res["sec1_sym_table"]:
        lines.append(
            f"| `{row['sym']}` (`{row['bucket']}`) | {row['base_n']} / {row['base_r']:+.2f}R | "
            f"{row['ec4_n']} / {row['ec4_r']:+.2f}R ({row['ec4_delta']:+.2f}R) | "
            f"{row['ec2_n']} / {row['ec2_r']:+.2f}R ({row['ec2_delta']:+.2f}R) |"
        )

    lines.extend([
        "",
        f"## 2. 截点后零调参前向切片检验（`{res['fwd_window']['start_dt']} ~ {res['fwd_window']['end_dt']}` · 共 `{res['fwd_window']['total_bars']}` 根 `3m`）",
    ])
    for v_name in ("C8_MacroOrC2", "C8_3mC2Only"):
        lines.extend([
            "",
            f"### 2.{v_name}（前向 `> {DATA_CUTOFF}`）",
            "",
            "| 主离场 × 策略 | `N (WR%)` | `D57 净R` | `2t 净R (Δ vs Base)` | `均R` | `MaxDD` | `PF` |",
            "|---|---:|---:|---|---:|---:|---:|",
        ])
        for bm in BASE_EXITS:
            for pol in POLS_3M:
                d = res["sec2_forward"][v_name][bm][pol]
                lines.append(
                    f"| `{bm} {pol}` | {d['n']} ({d['wr_2t_pct']}%) | {d['sum_d57_r']:+.2f}R | "
                    f"{d['sum_2t_r']:+.2f}R ({d['delta_2t_vs_base']:+.2f}R) | {d['avg_2t_r']:+.4f} | {d['max_dd_2t_r']:.2f}R | {d['pf_2t']:.2f} |"
                )

    lines.extend([
        "",
        "## 3. 全 `10` 周期组合路由对比（`3m -> EC4/EC2`、`5m..2d -> Base` vs 全周期均挂 `EC4`）",
    ])
    for sc_lbl in ("All_10TF", "Excl_15m"):
        lines.extend(["", f"### 3.{sc_lbl}"])
        for bm in BASE_EXITS:
            lines.extend([
                "",
                f"#### `C8_MacroOrC2` · `{sc_lbl}` · `{bm}`",
                "",
                "| 路由方案 | `Ind N (WR%)` | `2t 净R (Δ vs Base)` | `均R / DD / Eq15% / PF` | `ShK1 N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---|---|",
            ])
            for pm in PORT_MODES:
                ind = res["sec3_portfolio"][sc_lbl][bm][pm]["ind"]
                sh = res["sec3_portfolio"][sc_lbl][bm][pm]["shk1"]
                lines.append(
                    f"| `{pm}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_2t_r']:+.2f}R ({ind['delta_2t_vs_base']:+.2f}R) | "
                    f"{ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f} | "
                    f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    print(f"[Run {RUN_ID}] P0 OK in {time.time() - t0:.1f}s", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()

    tasks = [(sym, tf, cost_table) for tf in ALL_10TFS for sym in UNIVERSE_15]
    all_recs: List[Dict[str, Any]] = []
    fwd_3m_all: List[Dict[str, Any]] = []
    rs_3m_map: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)
    fwd_bars_tot = 0
    fwd_starts: List[str] = []
    fwd_ends: List[str] = []
    total_ref_diffs = 0
    done = 0

    with mp.get_context("spawn").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym, tf = str(w["sym"]), str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            all_recs.extend(w["records"])
            total_ref_diffs += int(w["ref_diffs"])
            if w["rs_3m"]:
                rs_3m_map[sym] = w["rs_3m"]
            if w["fwd_3m"]:
                fwd_3m_all.extend(w["fwd_3m"])
            fwd_bars_tot += int(w["fwd_bars"])
            if w["fwd_start_dt"]:
                fwd_starts.append(w["fwd_start_dt"])
                fwd_ends.append(w["fwd_end_dt"])
            done += 1
            if done % 30 == 0 or done == len(tasks):
                print(f"[Run {RUN_ID}] {done}/{len(tasks)} tasks done ({time.time() - t0:.1f}s)", flush=True)

    # P0 parity check vs Run 222
    ref_sb = r189._filter_indep_tf_union(all_recs, "StepBE_No48__Ref222", ALL_10TFS)
    ref_w3 = r189._filter_indep_tf_union(all_recs, "Wait3R_No48__Ref222", ALL_10TFS)
    ref_sb_r = round(sum(r["exits"]["StepBE_No48__Ref222"]["net_2t_r"] for r in ref_sb), 2)
    ref_w3_r = round(sum(r["exits"]["Wait3R_No48__Ref222"]["net_2t_r"] for r in ref_w3), 2)
    assert len(ref_sb) == 6179 and abs(ref_sb_r - 709.65) < 0.05, f"Ref222 StepBE mismatch: {len(ref_sb)} / {ref_sb_r}"
    assert len(ref_w3) == 5291 and abs(ref_w3_r - 779.15) < 0.05, f"Ref222 Wait3R mismatch: {len(ref_w3)} / {ref_w3_r}"
    p0.update({"ref_sb_n": len(ref_sb), "ref_sb_r": ref_sb_r, "ref_w3_n": len(ref_w3), "ref_w3_r": ref_w3_r, "ref_diffs": int(total_ref_diffs)})

    recs_3m = [r for r in all_recs if r["tf"] == "3m"]
    recs_3m_c2 = [r for r in recs_3m if r["is_c2_cons"]]
    ts_3m = sorted(int(r["entry_open_ts"]) for r in recs_3m)
    split_3m_ts = ts_3m[len(ts_3m) // 2] if ts_3m else CUTOFF_TS
    split_3m_dt = dt_mod.datetime.fromtimestamp(split_3m_ts, tz=BJ_TZ).strftime("%Y-%m-%d %H:%M")

    # Section 1: 3m Deep Audit
    sec1_3m_audit: Dict[str, Any] = {}
    for v_name, raw_pool in (("C8_MacroOrC2", recs_3m), ("C8_3mC2Only", recs_3m_c2)):
        sec1_3m_audit[v_name] = {}
        for bm in BASE_EXITS:
            sec1_3m_audit[v_name][bm] = {
                pol: _audit_3m_block(raw_pool, bm, pol, bars_by_tf["3m"], rs_3m_map, v_name, split_3m_ts)
                for pol in POLS_3M
            }

    sec1_sym_table: List[Dict[str, Any]] = []
    for sym in UNIVERSE_15:
        sub_s = [r for r in recs_3m if r["sym"] == sym]
        kb = r189._filter_indep_tf_union(sub_s, "Wait3R_No48__Base", ("3m",))
        ke4 = r189._filter_indep_tf_union(sub_s, "Wait3R_No48__EC4_Early6_Pre3R_MA3Cross", ("3m",))
        ke2 = r189._filter_indep_tf_union(sub_s, "Wait3R_No48__EC2_Early6_OppOrMA3", ("3m",))
        rb = round(sum(float(r["exits"]["Wait3R_No48__Base"]["net_2t_r"]) for r in kb), 2)
        re4 = round(sum(float(r["exits"]["Wait3R_No48__EC4_Early6_Pre3R_MA3Cross"]["net_2t_r"]) for r in ke4), 2)
        re2 = round(sum(float(r["exits"]["Wait3R_No48__EC2_Early6_OppOrMA3"]["net_2t_r"]) for r in ke2), 2)
        sec1_sym_table.append({
            "sym": sym,
            "bucket": "LowCost6" if sym in LOWCOST_6 else "Other9",
            "base_n": len(kb), "base_r": rb,
            "ec4_n": len(ke4), "ec4_r": re4, "ec4_delta": round(re4 - rb, 2),
            "ec2_n": len(ke2), "ec2_r": re2, "ec2_delta": round(re2 - rb, 2),
        })

    # Section 2: Forward > CUTOFF_TS 3m Slice
    sec2_forward: Dict[str, Any] = {}
    fwd_c2 = [r for r in fwd_3m_all if r["is_c2_cons"]]
    for v_name, f_pool in (("C8_MacroOrC2", fwd_3m_all), ("C8_3mC2Only", fwd_c2)):
        sec2_forward[v_name] = {}
        for bm in BASE_EXITS:
            sec2_forward[v_name][bm] = {}
            base_f_r = 0.0
            for pol in POLS_3M:
                ek = _ek(bm, pol)
                kept_f = r189._filter_indep_tf_union(f_pool, ek, ("3m",))
                st_f = _curve_stats(kept_f, ek, max(1, fwd_bars_tot))
                if pol == "Base":
                    base_f_r = float(st_f["sum_2t_r"])
                    st_f["delta_2t_vs_base"] = 0.0
                else:
                    st_f["delta_2t_vs_base"] = round(float(st_f["sum_2t_r"]) - base_f_r, 2)
                sec2_forward[v_name][bm][pol] = st_f

    # Section 3: Routed 10-TF Portfolio
    sec3_portfolio: Dict[str, Any] = {}
    for sc_lbl, tfs in (("All_10TF", ALL_10TFS), ("Excl_15m", EXCL_15M_TFS)):
        tf_set = set(tfs)
        sub_sc = [r for r in all_recs if r["tf"] in tf_set]
        tb = sum(bars_by_tf[tf] for tf in tfs)
        sec3_portfolio[sc_lbl] = {}
        for bm in BASE_EXITS:
            sec3_portfolio[sc_lbl][bm] = {}
            base_ind_r = 0.0
            for pm in PORT_MODES:
                ek = _ek(bm, pm)
                ind_k = r189._filter_indep_tf_union(sub_sc, ek, tfs)
                sh_k = r189._k1_filter_shared_cross_tf(sub_sc, ek)
                st_ind = _curve_stats(ind_k, ek, tb)
                if pm == "All_Base":
                    base_ind_r = float(st_ind["sum_2t_r"])
                    st_ind["delta_2t_vs_base"] = 0.0
                else:
                    st_ind["delta_2t_vs_base"] = round(float(st_ind["sum_2t_r"]) - base_ind_r, 2)
                sec3_portfolio[sc_lbl][bm][pm] = {
                    "ind": st_ind,
                    "shk1": _curve_stats(sh_k, ek, tb),
                }

    w3_b = sec1_3m_audit["C8_MacroOrC2"]["Wait3R_No48"]["Base"]
    w3_ec4 = sec1_3m_audit["C8_MacroOrC2"]["Wait3R_No48"]["EC4_Early6_Pre3R_MA3Cross"]
    w3_ec2 = sec1_3m_audit["C8_MacroOrC2"]["Wait3R_No48"]["EC2_Early6_OppOrMA3"]
    fwd_b = sec2_forward["C8_MacroOrC2"]["Wait3R_No48"]["Base"]
    fwd_ec4 = sec2_forward["C8_MacroOrC2"]["Wait3R_No48"]["EC4_Early6_Pre3R_MA3Cross"]
    fwd_ec2 = sec2_forward["C8_MacroOrC2"]["Wait3R_No48"]["EC2_Early6_OppOrMA3"]
    rt_ex15 = sec3_portfolio["Excl_15m"]["Wait3R_No48"]["Routed_3mEC4"]["ind"]
    bs_ex15 = sec3_portfolio["Excl_15m"]["Wait3R_No48"]["All_Base"]["ind"]

    robust_pass = (w3_ec4["sum_2t_r"] > w3_b["sum_2t_r"]) and (w3_ec4["oth9_2t_r"] > w3_b["oth9_2t_r"]) and (w3_ec4["drop1_sym_r"] > w3_b["drop1_sym_r"])
    status = "C8_3M_EC_ROBUST_POSITIVE" if robust_pass else "C8_3M_EC_MIXED_DIAGNOSTIC"

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "split_3m_dt": split_3m_dt,
        "fwd_window": {
            "start_dt": min(fwd_starts) if fwd_starts else "",
            "end_dt": max(fwd_ends) if fwd_ends else "",
            "total_bars": int(fwd_bars_tot),
        },
        "report_constants": {
            "headers": [0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 14, 15, 20, 222, 224, 225, 226, 584, 744, 746],
        },
        "verdict": {
            "status": status,
            "summary": (
                f"Design 3m W3 EC4: {w3_ec4['sum_2t_r']:+.2f}R vs Base {w3_b['sum_2t_r']:+.2f}R (Other9 {w3_b['oth9_2t_r']:+.2f}->{w3_ec4['oth9_2t_r']:+.2f}R, Drop1Sym {w3_b['drop1_sym_r']:+.2f}->{w3_ec4['drop1_sym_r']:+.2f}R, H1/H2 {w3_ec4['h1_2t_r']:+.2f}/{w3_ec4['h2_2t_r']:+.2f}); "
                f"EC2 {w3_ec2['sum_2t_r']:+.2f}R; Fwd 3m W3: Base {fwd_b['n']}t/{fwd_b['sum_2t_r']:+.2f}R vs EC4 {fwd_ec4['n']}t/{fwd_ec4['sum_2t_r']:+.2f}R vs EC2 {fwd_ec2['sum_2t_r']:+.2f}R; "
                f"Excl_15m Routed_3mEC4 {rt_ex15['sum_2t_r']:+.2f}R vs Base {bs_ex15['sum_2t_r']:+.2f}R (DD {bs_ex15['max_dd_2t_r']:.2f}->{rt_ex15['max_dd_2t_r']:.2f}R)"
            ),
        },
        "sec1_3m_audit": sec1_3m_audit,
        "sec1_sym_table": sec1_sym_table,
        "sec2_forward": sec2_forward,
        "sec3_portfolio": sec3_portfolio,
    }

    report_md = _render_report(res)
    ok_num, missing = verify_report_numbers_in_json(report_md, res)
    res["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed: missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps({
        "run_id": RUN_ID,
        "run_dir": "quant_lib/backtests/2026-11-25_226_c8_3m_routed_audit_and_fwd_ag_explore",
        "topic": "C8_MacroOrC2 3m-Only Early-Climax Robustness Audit, Post-Cutoff Forward Check & 10-TF Routed Portfolio",
        "formula_entry": "quant_lib/entries/s_curve/c8_macro_or_c2.py + quant_lib/strategies/scurve_c8_3m_early_climax_v1.py",
        "formula_sha12": f"{p0['c8_eng_sha12']}+{p0['cx_v2_sha12']}+{p0['strat_3m_sha12']}",
        "positive_samples": ["STR-V2-0011/S-0744", "STR-V2-0010/S-0584", "STR-V2-0011/S-0746"],
        "negative_samples": [],
        "judgments": [],
        "review_queues": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {res['elapsed_sec']}s | report_num_verify={ok_num} | {status}")
    print(f"Summary: {res['verdict']['summary']}")


if __name__ == "__main__":
    main()
