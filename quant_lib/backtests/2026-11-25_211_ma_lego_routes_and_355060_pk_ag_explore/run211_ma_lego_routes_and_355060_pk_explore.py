#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 211 (Explore · Consolidation PK + Atomic MA Lego Entry Routes · D-68 / D-72 / D-75 / D-76 / D-77):
  - Part A (35-50-60 Overlap Elimination & Single-Feature Fusion):
      Compare `ma355060_orbit_fsm/v1.py` vs `ma355060_conduction/v1.py` vs `OrbitAB + ER70_NoSpike`
      under fixed entries (`V2 5_10_20 T1`, `V2 10_20_35 T2`, `Raw_S20`) and fixed exits (`StepBE_No48`, `Wait3R_No48`).
  - Part B (New Atomic Lego Entry Routes L1..L6):
      Evaluate 6 pure-OHLC `line / arc_to_line / single_ma_scurve` compositions (`10a2l->5s`, `20a2l->10s`,
      `35a2l->20s`, `60a2l+35l->20s`, `35l+20l->10s`, `20l+10l->5s`), reporting `IndepTF`, `SharedK1`,
      `20-seed` matched RS, `SHALLOW_S vs DEEP_S`, and pure non-`V2` incremental portfolio value vs `Run 196 V2`.
  - Strict Boundaries: Domestic `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`), zero edits to `Run 196`,
    `ma_primitives/arc.py`, or `live_monitor/`.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 211
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.entries.s_curve.single_ma_scurve import scan_single_ma_scurve  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402
from quant_lib.exits.wave2_decay_exit import v1 as w2d  # noqa: E402
from quant_lib.regimes.ma355060_conduction import v1 as cond  # noqa: E402
from quant_lib.regimes.ma355060_orbit_fsm import v1 as orb  # noqa: E402
from quant_lib.regimes.ma_primitives import (  # noqa: E402
    arc as mp_arc,
    precompute_ma_primitives_context,
    scan_ma_lego_combo,
)

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_SET = set(r189.FOCUS_TFS)
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = 20
PRIMARY_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")

PK_MASKS: Tuple[str, ...] = (
    "M0_Base",
    "M1_Orbit_AB",
    "M2_Orbit_B",
    "M3_Cond_C12",
    "M4_Cond_C2",
    "M5_OrbitAB_ER70",
)

LEGO_SPECS: Dict[str, Dict[str, Any]] = {
    "L1_10a2l_5s": {"bg_p": None, "bg_mode": "none", "carry_p": 10, "carry_mode": "arc_to_line", "entry_p": 5},
    "L2_20a2l_10s": {"bg_p": None, "bg_mode": "none", "carry_p": 20, "carry_mode": "arc_to_line", "entry_p": 10},
    "L3_35a2l_20s": {"bg_p": None, "bg_mode": "none", "carry_p": 35, "carry_mode": "arc_to_line", "entry_p": 20},
    "L4_60a2l_35l_20s": {"bg_p": 60, "bg_mode": "arc_to_line", "carry_p": 35, "carry_mode": "line", "entry_p": 20},
    "L5_35l_20l_10s": {"bg_p": 35, "bg_mode": "line", "carry_p": 20, "carry_mode": "line", "entry_p": 10},
    "L6_20l_10l_5s": {"bg_p": 20, "bg_mode": "line", "carry_p": 10, "carry_mode": "line", "entry_p": 5},
}
LEGO_ORDER: Tuple[str, ...] = tuple(LEGO_SPECS.keys())


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _eval_355060_masks_at_bar(
    orb_ctx: Dict[str, Any], cond_ctx: Dict[str, Any], j: int, sd: int
) -> Dict[str, bool]:
    orb_st = int(orb_ctx["state_long"][j] if sd == 1 else orb_ctx["state_short"][j])
    cond_res = cond.evaluate_bar_conduction(cond_ctx, j, sd)
    cond_st = str(cond_res["state"])
    er35 = cond_res["er35"]
    sh35 = cond_res["max_step_share35"]
    er_ok = bool(er35 is not None and sh35 is not None and er35 >= 0.70 and sh35 <= 0.45)

    m1 = orb_st in (1, 2)
    return {
        "M0_Base": True,
        "M1_Orbit_AB": m1,
        "M2_Orbit_B": orb_st == 2,
        "M3_Cond_C12": cond_st in ("C1_EarlyConduction", "C2_StrongConduction"),
        "M4_Cond_C2": cond_st == "C2_StrongConduction",
        "M5_OrbitAB_ER70": m1 and er_ok,
    }


def _scan_lego_model(ctx_mp: Dict[str, Any], name: str) -> List[Dict[str, Any]]:
    sp = LEGO_SPECS[name]
    return scan_ma_lego_combo(
        ctx_mp,
        bg_p=sp["bg_p"],
        bg_mode=sp["bg_mode"],
        carry_p=sp["carry_p"],
        carry_mode=sp["carry_mode"],
        entry_p=sp["entry_p"],
        enforce_ratio_guard=True,
    )


def run_p0_checks() -> Dict[str, Any]:
    hashes = {
        "v2_sha12": _sha12(Path(eng2.__file__)),
        "stex_sha12": _sha12(Path(stex.__file__)),
        "arc_sha12": _sha12(Path(mp_arc.__file__)),
        "orbit_sha12": _sha12(Path(orb.__file__)),
        "cond_sha12": _sha12(Path(cond.__file__)),
        "w2d_sha12": _sha12(Path(w2d.__file__)),
    }
    assert hashes["v2_sha12"] == "ab137549843c"
    assert hashes["stex_sha12"] == "76aefdd6065b"
    assert hashes["arc_sha12"] == "1f2417721a06"

    mirror_checks = 0
    mirror_diffs = 0
    trunc_cuts = 0
    trunc_diffs = 0

    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@SHFE.ru", "5m"), ("KQ.i@GFEX.lc", "240m")):
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        tail_n = min(900, len(c))
        o0, h0, l0, c0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        if k_ref <= float(np.max(h0)) + 50.0:
            k_ref = float(np.max(h0)) + 100.0
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        ctx_o = precompute_ma_primitives_context(o0, h0, l0, c0, periods=(5, 10, 20, 35, 60))
        ctx_m = precompute_ma_primitives_context(om, hm, lm, cm, periods=(5, 10, 20, 35, 60))
        orb_o = orb.precompute_orbit_fsm_context(o0, h0, l0, c0)
        orb_m = orb.precompute_orbit_fsm_context(om, hm, lm, cm)
        cond_o = cond.precompute_conduction_context(o0, h0, l0, c0)
        cond_m = cond.precompute_conduction_context(om, hm, lm, cm)

        for lname in LEGO_ORDER:
            mirror_checks += 1
            eo = [(e["j"], e["side"], e["subtype"]) for e in _scan_lego_model(ctx_o, lname)]
            em = sorted([(e["j"], -e["side"], e["subtype"]) for e in _scan_lego_model(ctx_m, lname)], key=lambda x: (x[0], -x[1]))
            if eo != em:
                mirror_diffs += 1

        mirror_checks += 1
        if not np.array_equal(orb_o["state_long"], orb_m["state_short"]) or not np.array_equal(orb_o["state_short"], orb_m["state_long"]):
            mirror_diffs += 1
        if not np.allclose(cond_o["v35"], -cond_m["v35"], equal_nan=True) or not np.allclose(cond_o["er35"], cond_m["er35"], equal_nan=True):
            mirror_diffs += 1

        if sym in ("KQ.i@DCE.p", "KQ.i@SHFE.ru"):
            for k_end in (tail_n - 80, tail_n - 40, tail_n - 15):
                trunc_cuts += 1
                ctx_c = precompute_ma_primitives_context(o0[:k_end], h0[:k_end], l0[:k_end], c0[:k_end], periods=(5, 10, 20, 35, 60))
                for lname in LEGO_ORDER:
                    eo_c = [(e["j"], e["side"], e["subtype"]) for e in _scan_lego_model(ctx_o, lname) if e["j"] < k_end]
                    ec = [(e["j"], e["side"], e["subtype"]) for e in _scan_lego_model(ctx_c, lname)]
                    if eo_c != ec:
                        trunc_diffs += 1

    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"
    assert trunc_diffs == 0, f"Trunc diffs={trunc_diffs}"

    unit_results: Dict[str, Any] = {}
    for label, cmd in (
        ("core_v1", [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"]),
        ("ma_primitives", [sys.executable, "-m", "unittest", "quant_lib/regimes/ma_primitives/test_ma_primitives_and_lego.py"]),
        ("wave2_decay_exit", [sys.executable, "-m", "unittest", "quant_lib/exits/wave2_decay_exit/test_v1.py"]),
    ):
        t_u = time.time()
        proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True, check=False)
        ran = 0
        for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
            if ln.startswith("Ran ") and " test" in ln:
                try:
                    ran = int(ln.split()[1])
                except Exception:
                    pass
        assert proc.returncode == 0 and ran > 0, f"Unit test {label} failed:\n{proc.stderr}\n{proc.stdout}"
        unit_results[label] = {"ok": True, "tests_ran": int(ran), "elapsed_sec": round(time.time() - t_u, 2)}

    return {
        "p0_all_pass": True,
        **hashes,
        "mirror_checks": int(mirror_checks),
        "mirror_diffs": int(mirror_diffs),
        "truncation_cuts": int(trunc_cuts),
        "truncation_diffs": int(trunc_diffs),
        "unit_tests": unit_results,
    }


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "pk_records": {k: [] for k in ("V2_5_T1", "V2_10_T2", "Raw_S20")},
        "v2_records": {k: [] for k in ("V2_5_T1", "V2_5_T2", "V2_10_T1", "V2_10_T2")},
        "lego_records": {k: [] for k in LEGO_ORDER},
        "rs_agg": {},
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
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
    orb_ctx = orb.precompute_orbit_fsm_context(o, h, l, c)
    cond_ctx = cond.precompute_conduction_context(o, h, l, c)

    def _build_trade_rec(
        j: int, sd: int, t_pk: int, *, subtype: str = "NONE", attach_pk_masks: bool = False, near_v2: bool = False
    ) -> Dict[str, Any] | None:
        if not (d0 <= j < n - 1) or t_pk < 0 or t_pk > j:
            return None
        sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
        if float(risk / tick) < U_GATE2_TICKS:
            return None
        exits_out = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk)
        rec: Dict[str, Any] = {
            "sym": sym,
            "tf": tf,
            "j": int(j),
            "side": int(sd),
            "risk": float(risk),
            "entry_close_ts": int(times_c[j]),
            "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
            "subtype": subtype,
            "near_v2": bool(near_v2),
            "exits": {
                ek: {
                    "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                    "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                    "gross_r": float(exits_out[ek]["gross_r"]),
                    "net_d57_r": float(exits_out[ek]["net_d57_r"]),
                    "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                }
                for ek in PRIMARY_EXITS
            },
        }
        if attach_pk_masks:
            rec["masks"] = _eval_355060_masks_at_bar(orb_ctx, cond_ctx, j, sd)
        return rec

    # Scan Run 196 V2 baselines
    sc5 = eng2.scan_series_dual_track(ctx_v2, scale_key="5_10_20", min_j=max(0, int(d0) - 60))
    sc10 = eng2.scan_series_dual_track(ctx_v2, scale_key="10_20_35", min_j=max(0, int(d0) - 60))
    v2_raw_map = {
        "V2_5_T1": sc5["track1_b4"],
        "V2_5_T2": sc5["track2_b5"],
        "V2_10_T1": sc10["track1_b4"],
        "V2_10_T2": sc10["track2_b5"],
    }
    v2_records: Dict[str, List[Dict[str, Any]]] = {}
    v2_u2_points: set[Tuple[int, int]] = set()
    for vk, lst in v2_raw_map.items():
        recs: List[Dict[str, Any]] = []
        attach_pk = vk in ("V2_5_T1", "V2_10_T2")
        for ev in lst:
            r = _build_trade_rec(int(ev["j"]), int(ev["side"]), int(ev["t_pk"]), attach_pk_masks=attach_pk)
            if r is not None:
                recs.append(r)
                v2_u2_points.add((r["j"], r["side"]))
        v2_records[vk] = recs

    # Raw_S20 for Part A PK comparison
    raw_s20_recs: List[Dict[str, Any]] = []
    for ev in scan_single_ma_scurve(ctx_mp, 20, dedup_same_valley=True):
        r = _build_trade_rec(int(ev["j"]), int(ev["side"]), int(ev["i_max"]), subtype=str(ev["subtype"]), attach_pk_masks=True)
        if r is not None:
            raw_s20_recs.append(r)

    pk_records = {
        "V2_5_T1": v2_records["V2_5_T1"],
        "V2_10_T2": v2_records["V2_10_T2"],
        "Raw_S20": raw_s20_recs,
    }

    # Part B: 6 Atomic Lego Entry Routes L1..L6 + 20-seed matched RS
    lego_records: Dict[str, List[Dict[str, Any]]] = {}
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 36)
    valid_hi = n - 2

    for lname in LEGO_ORDER:
        recs = []
        for ev in _scan_lego_model(ctx_mp, lname):
            j = int(ev["j"])
            sd = int(ev["side"])
            is_near = any((j + dj, sd) in v2_u2_points for dj in (-2, -1, 0, 1, 2))
            r = _build_trade_rec(j, sd, int(ev["i_max"]), subtype=str(ev["subtype"]), near_v2=is_near)
            if r is not None:
                recs.append(r)
        lego_records[lname] = recs

        if len(recs) > 0 and valid_hi > valid_lo:
            risk_pool = [r["risk"] for r in recs]
            side_pool = [r["side"] for r in recs]
            n_u = len(recs)
            rs_agg[lname] = {ek: [] for ek in PRIMARY_EXITS}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r211|{sym}|{tf}|{lname}|{seed_i}".encode()).hexdigest()[:8], 16)
                rng = np.random.default_rng(h_seed)
                js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                by_exit: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {ek: [] for ek in PRIMARY_EXITS}
                for k_i, jr in enumerate(js):
                    sr = side_pool[k_i]
                    rk = risk_pool[k_i]
                    sl_r = float(c[jr] - sr * rk)
                    ex_r = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, jr, sr, sl_r, rk)
                    tc_e = int(times_c[jr])
                    for ek in PRIMARY_EXITS:
                        ed = ex_r[ek]
                        by_exit[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                for ek in PRIMARY_EXITS:
                    kept_rs = r172._k1_filter_rs_seed_single_tf(by_exit[ek])
                    rs_agg[lname][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "pk_records": pk_records,
        "v2_records": v2_records,
        "lego_records": lego_records,
        "rs_agg": rs_agg,
    }


def _eval_pk_table(recs: Sequence[Dict[str, Any]], exit_key: str, tfs: Sequence[str], total_bars: int) -> Dict[str, Any]:
    all_vals = [float(r["exits"][exit_key]["net_2t_r"]) for r in recs]
    pos_sorted = sorted([v for v in all_vals if v > 0.0], reverse=True)
    top5_k = max(1, int(math.ceil(0.05 * len(all_vals)))) if all_vals else 0
    base_top5 = sum(pos_sorted[:top5_k]) if pos_sorted else 0.0

    def _mdd(vals: Sequence[float]) -> float:
        cum = pk = mdd = 0.0
        for x in vals:
            cum += x
            if cum > pk:
                pk = cum
            if pk - cum > mdd:
                mdd = pk - cum
        return mdd

    out: Dict[str, Any] = {}
    for mk in PK_MASKS:
        kept = sorted(
            [r for r in recs if r["masks"][mk]],
            key=lambda x: (int(x["exits"][exit_key]["exit_close_ts"]), int(x["entry_close_ts"])),
        )
        blocked = [r for r in recs if not r["masks"][mk]]
        kv = [float(r["exits"][exit_key]["net_2t_r"]) for r in kept]
        bv = [float(r["exits"][exit_key]["net_2t_r"]) for r in blocked]
        k_pos = sorted([v for v in kv if v > 0.0], reverse=True)
        k_top5 = sum(k_pos[:top5_k]) if k_pos else 0.0
        ind_kept = r189._filter_indep_tf_union(kept, exit_key, tfs)
        ind_stat = r189._compute_metrics(ind_kept, exit_key, total_bars)
        out[mk] = {
            "keep_n": len(kv),
            "keep_wr_pct": round(100.0 * sum(1 for v in kv if v > 0.0) / max(len(kv), 1), 1),
            "keep_sum_2t_r": round(sum(kv), 2),
            "keep_avg_2t_r": round(sum(kv) / max(len(kv), 1), 4),
            "keep_mdd_2t_r": round(_mdd(kv), 2),
            "blk_n": len(bv),
            "blk_sum_2t_r": round(sum(bv), 2),
            "blk_h1_2t_r": round(sum(float(r["exits"][exit_key]["net_2t_r"]) for r in blocked if r["year_bucket"] == "H1_2025"), 2),
            "blk_h2_2t_r": round(sum(float(r["exits"][exit_key]["net_2t_r"]) for r in blocked if r["year_bucket"] == "H2_2026"), 2),
            "top5_kept_pct": round(100.0 * k_top5 / base_top5, 1) if base_top5 > 0.0 else 100.0,
            "ind_n": ind_stat["n"],
            "ind_sum_2t_r": ind_stat["sum_2t_r"],
            "ind_mdd_2t_r": ind_stat["max_dd_2t_r"],
            "ind_eq15_2t_pct": ind_stat["eq15_2t_pct"],
        }
    return out


def _dedup_union_trades(*lists: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: set[Tuple[str, str, int, int]] = set()
    out: List[Dict[str, Any]] = []
    for lst in lists:
        for r in lst:
            key = (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"]))
            if key not in seen:
                seen.add(key)
                out.append(r)
    return out


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines = [
        f"# Run {RUN_ID}：`35-50-60` 重叠模块 PK 与单均线三积木新路线验证（`Design_2025_2026 ONLY`）",
        "",
        f"- **口径**：国内 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，`15×9`，`Val_Look=0, MT4_Look=0`，`U_Gate2 >= {U_GATE2_TICKS:.0f}t`）。",
        f"- **P0 校验**：`mirror_diffs={p0['mirror_diffs']}`（`{p0['mirror_checks']}` 项）、`truncation_diffs={p0['truncation_diffs']}`（`{p0['truncation_cuts']}` 刀）、"
        f"`core_v1={p0['unit_tests']['core_v1']['tests_ran']}/{p0['unit_tests']['core_v1']['tests_ran']}`、"
        f"`ma_primitives={p0['unit_tests']['ma_primitives']['tests_ran']}/{p0['unit_tests']['ma_primitives']['tests_ran']}`、"
        f"`wave2_decay_exit={p0['unit_tests']['wave2_decay_exit']['tests_ran']}/{p0['unit_tests']['wave2_decay_exit']['tests_ran']}`。",
        f"- **Part A (`35-50-60` PK) 裁定**：**`{res['part_a_verdict']['winner']}`**（{res['part_a_verdict']['summary']}）。",
        "",
        "## 1. Part A：`35-50-60` 重叠模块淘汰与单特征融合 PK",
    ]

    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        lines.extend(["", f"### Part A · `{scope_lbl}`"])
        for track_lbl, ek in (("V2_5_T1", "StepBE_No48"), ("V2_10_T2", "Wait3R_No48"), ("Raw_S20", "StepBE_No48"), ("Raw_S20", "Wait3R_No48")):
            lines.extend([
                "",
                f"#### `{track_lbl}` × `{ek}`",
                "",
                "| 门控策略 | `Keep N` (`WR%`) | 1对1 `2t R` (`均R` / `DD`) | 被拦 `N` (`2t R` / `H1` / `H2`) | 肥尾留存 | `IndepTF N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---:|---:|---|",
            ])
            tbl = res["part_a"][scope_lbl][f"{track_lbl}__{ek}"]
            for mk in PK_MASKS:
                s = tbl[mk]
                lines.append(
                    f"| `{mk}` | {s['keep_n']} ({s['keep_wr_pct']}%) | "
                    f"{s['keep_sum_2t_r']:+.2f} ({s['keep_avg_2t_r']:+.4f} / {s['keep_mdd_2t_r']:.2f}R) | "
                    f"{s['blk_n']} ({s['blk_sum_2t_r']:+.2f}R / {s['blk_h1_2t_r']:+.2f} / {s['blk_h2_2t_r']:+.2f}) | "
                    f"{s['top5_kept_pct']}% | "
                    f"{s['ind_n']} / {s['ind_sum_2t_r']:+.2f}R / {s['ind_mdd_2t_r']:.2f}R / {s['ind_eq15_2t_pct']:+.2f}% |"
                )

    lines.extend(["", "## 2. Part B：6 组单均线积木新入场路线独立表现（`IndepTF` & `SharedK1`）"])
    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### Part B · `{scope_lbl}` · `{ek}`",
                "",
                "| 路线 | `Ind N` (`WR%`) | `Ind 2t R` (`均R` / `DD` / `Eq15%`) | `H1 / H2 2t R` | `Δ vs RS` (`z` / `胜率seed`) | `ShK1 N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---|---|---|",
            ])
            for lname in LEGO_ORDER:
                ind = res["part_b"][scope_lbl][ek][lname]["ind"]
                sh = res["part_b"][scope_lbl][ek][lname]["shk1"]
                d_rs = "—" if ind["delta_2t"] is None else f"{ind['delta_2t']:+.4f} (`z={ind['z_2t']:+.2f}`, {ind['win_seeds_str']})"
                lines.append(
                    f"| `{lname}` | {ind['n']} ({ind['wr_2t_pct']}%) | "
                    f"{ind['sum_2t_r']:+.2f} ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}%) | "
                    f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | {d_rs} | "
                    f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    lines.extend(["", "## 3. `SHALLOW_S` vs `DEEP_S` 实证分化（1 对 1 全信号拆分）"])
    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### `SHALLOW_S vs DEEP_S` · `{scope_lbl}` · `{ek}`",
                "",
                "| 路线 | `SHALLOW_S` (`N / WR% / 2t R / 均R / H1 / H2`) | `DEEP_S` (`N / WR% / 2t R / 均R / H1 / H2`) |",
                "|---|---|---|",
            ])
            for lname in LEGO_ORDER:
                sp = res["subtype_split"][scope_lbl][ek][lname]
                sh_d = sp["SHALLOW_S"]
                dp_d = sp["DEEP_S"]
                lines.append(
                    f"| `{lname}` | {sh_d['n']} / {sh_d['wr_pct']}% / {sh_d['sum_2t_r']:+.2f}R / {sh_d['avg_2t_r']:+.4f} / {sh_d['h1_2t_r']:+.2f} / {sh_d['h2_2t_r']:+.2f} | "
                    f"{dp_d['n']} / {dp_d['wr_pct']}% / {dp_d['sum_2t_r']:+.2f}R / {dp_d['avg_2t_r']:+.4f} / {dp_d['h1_2t_r']:+.2f} / {dp_d['h2_2t_r']:+.2f} |"
                )

    lines.extend(["", "## 4. 与 `Run 196 V2` 重合度及组合 `SharedK1` 纯增量检验"])
    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        lines.extend([
            "",
            f"### 重合度与 `SharedK1` 组合增量 · `{scope_lbl}`",
            "",
            "| 路线 | 总信号 `N` | 与 `V2` 重合 `N (%)` | 纯新增 `Non-V2` (`N` / `StepBE 2t R` / `Wait3R 2t R`) | 并入 `5_10_20 T1 StepBE` (`Δ 2t R` / `Δ Eq15%`) | 并入 `10_20_35 Combo Wait3R` (`Δ 2t R` / `Δ Eq15%`) |",
            "|---|---:|---:|---|---|---|",
        ])
        ov_tbl = res["v2_incremental"][scope_lbl]
        for lname in LEGO_ORDER:
            x = ov_tbl[lname]
            lines.append(
                f"| `{lname}` | {x['total_n']} | {x['overlap_n']} ({x['overlap_pct']}%) | "
                f"{x['non_v2_n']} / {x['non_v2_stepbe_2t_r']:+.2f}R / {x['non_v2_wait3r_2t_r']:+.2f}R | "
                f"{x['delta_t1_5_2t_r']:+.2f}R / {x['delta_t1_5_eq15']:+.2f}% | "
                f"{x['delta_combo_10_2t_r']:+.2f}R / {x['delta_combo_10_eq15']:+.2f}% |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]

    pk_all: Dict[str, List[Dict[str, Any]]] = {k: [] for k in ("V2_5_T1", "V2_10_T2", "Raw_S20")}
    v2_all: Dict[str, List[Dict[str, Any]]] = {k: [] for k in ("V2_5_T1", "V2_5_T2", "V2_10_T1", "V2_10_T2")}
    lego_all: Dict[str, List[Dict[str, Any]]] = {k: [] for k in LEGO_ORDER}
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_scope = {"Focus_5m_120m": 0, "All_9TF": 0}

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.map(_process_sym_tf_worker, tasks):
            db = int(w["design_bars"])
            bars_by_scope["All_9TF"] += db
            if w["tf"] in FOCUS_SET:
                bars_by_scope["Focus_5m_120m"] += db
            for k in pk_all:
                pk_all[k].extend(w["pk_records"][k])
            for k in v2_all:
                v2_all[k].extend(w["v2_records"][k])
            for k in lego_all:
                lego_all[k].extend(w["lego_records"][k])
            if w["rs_agg"]:
                rs_cell_map[(w["sym"], w["tf"])] = w["rs_agg"]

    # Part A evaluation
    part_a: Dict[str, Any] = {}
    for scope_lbl, tfs in (("Focus_5m_120m", tuple(r189.FOCUS_TFS)), ("All_9TF", ALL_TFS)):
        tf_set = set(tfs)
        tb = bars_by_scope[scope_lbl]
        part_a[scope_lbl] = {}
        for tr_lbl, ek in (("V2_5_T1", "StepBE_No48"), ("V2_10_T2", "Wait3R_No48"), ("Raw_S20", "StepBE_No48"), ("Raw_S20", "Wait3R_No48")):
            sub = [r for r in pk_all[tr_lbl] if r["tf"] in tf_set]
            part_a[scope_lbl][f"{tr_lbl}__{ek}"] = _eval_pk_table(sub, ek, tfs, tb)

    # Objective Part A verdict
    pa_f = part_a["Focus_5m_120m"]
    orb_avg_gain = (
        (pa_f["V2_5_T1__StepBE_No48"]["M1_Orbit_AB"]["ind_sum_2t_r"] - pa_f["V2_5_T1__StepBE_No48"]["M0_Base"]["ind_sum_2t_r"])
        + (pa_f["V2_10_T2__Wait3R_No48"]["M1_Orbit_AB"]["ind_sum_2t_r"] - pa_f["V2_10_T2__Wait3R_No48"]["M0_Base"]["ind_sum_2t_r"])
        + (pa_f["Raw_S20__StepBE_No48"]["M1_Orbit_AB"]["ind_sum_2t_r"] - pa_f["Raw_S20__StepBE_No48"]["M0_Base"]["ind_sum_2t_r"])
    )
    cond_avg_gain = (
        (pa_f["V2_5_T1__StepBE_No48"]["M3_Cond_C12"]["ind_sum_2t_r"] - pa_f["V2_5_T1__StepBE_No48"]["M0_Base"]["ind_sum_2t_r"])
        + (pa_f["V2_10_T2__Wait3R_No48"]["M3_Cond_C12"]["ind_sum_2t_r"] - pa_f["V2_10_T2__Wait3R_No48"]["M0_Base"]["ind_sum_2t_r"])
        + (pa_f["Raw_S20__StepBE_No48"]["M3_Cond_C12"]["ind_sum_2t_r"] - pa_f["Raw_S20__StepBE_No48"]["M0_Base"]["ind_sum_2t_r"])
    )
    m5_avg_gain = (
        (pa_f["V2_5_T1__StepBE_No48"]["M5_OrbitAB_ER70"]["ind_sum_2t_r"] - pa_f["V2_5_T1__StepBE_No48"]["M0_Base"]["ind_sum_2t_r"])
        + (pa_f["V2_10_T2__Wait3R_No48"]["M5_OrbitAB_ER70"]["ind_sum_2t_r"] - pa_f["V2_10_T2__Wait3R_No48"]["M0_Base"]["ind_sum_2t_r"])
        + (pa_f["Raw_S20__StepBE_No48"]["M5_OrbitAB_ER70"]["ind_sum_2t_r"] - pa_f["Raw_S20__StepBE_No48"]["M0_Base"]["ind_sum_2t_r"])
    )
    cand_scores = {
        "M1_Orbit_AB (ma355060_orbit_fsm)": orb_avg_gain,
        "M3_Cond_C12 (ma355060_conduction)": cond_avg_gain,
        "M5_OrbitAB_ER70 (fusion)": m5_avg_gain,
    }
    winner_name = max(cand_scores, key=lambda k: cand_scores[k])
    if max(cand_scores.values()) <= 0.0:
        winner_name = "M0_Base (none beats unfiltered across all 3 tracks)"
    part_a_verdict = {
        "winner": winner_name,
        "orbit_ab_sum_delta_2t_r": round(orb_avg_gain, 2),
        "cond_c12_sum_delta_2t_r": round(cond_avg_gain, 2),
        "fusion_sum_delta_2t_r": round(m5_avg_gain, 2),
        "summary": f"Focus IndepTF 3-track sum Δ2tR: OrbitAB={round(orb_avg_gain, 2):+.2f}R, CondC12={round(cond_avg_gain, 2):+.2f}R, Fusion={round(m5_avg_gain, 2):+.2f}R",
    }

    # Part B evaluation & subtype split
    part_b: Dict[str, Any] = {}
    subtype_split: Dict[str, Any] = {}
    v2_incremental: Dict[str, Any] = {}

    for scope_lbl, tfs in (("Focus_5m_120m", tuple(r189.FOCUS_TFS)), ("All_9TF", ALL_TFS)):
        tf_set = set(tfs)
        tb = bars_by_scope[scope_lbl]
        part_b[scope_lbl] = {}
        subtype_split[scope_lbl] = {}

        for ek in PRIMARY_EXITS:
            part_b[scope_lbl][ek] = {}
            subtype_split[scope_lbl][ek] = {}
            for lname in LEGO_ORDER:
                sub = [r for r in lego_all[lname] if r["tf"] in tf_set]
                ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
                ind_stat = r189._attach_rs(r189._compute_metrics(ind_kept, ek, tb), ind_kept, rs_cell_map, lname, tfs, ek)
                sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
                sh_stat = r189._compute_metrics(sh_kept, ek, tb)
                part_b[scope_lbl][ek][lname] = {"ind": ind_stat, "shk1": sh_stat}

                sp_out: Dict[str, Any] = {}
                for st in ("SHALLOW_S", "DEEP_S"):
                    st_recs = [r for r in sub if r["subtype"] == st]
                    vals = [float(r["exits"][ek]["net_2t_r"]) for r in st_recs]
                    h1_v = [float(r["exits"][ek]["net_2t_r"]) for r in st_recs if r["year_bucket"] == "H1_2025"]
                    h2_v = [float(r["exits"][ek]["net_2t_r"]) for r in st_recs if r["year_bucket"] == "H2_2026"]
                    sp_out[st] = {
                        "n": len(vals),
                        "wr_pct": round(100.0 * sum(1 for v in vals if v > 0.0) / max(len(vals), 1), 1),
                        "sum_2t_r": round(sum(vals), 2),
                        "avg_2t_r": round(sum(vals) / max(len(vals), 1), 4),
                        "h1_2t_r": round(sum(h1_v), 2),
                        "h2_2t_r": round(sum(h2_v), 2),
                    }
                subtype_split[scope_lbl][ek][lname] = sp_out

        # Incremental value vs V2
        v2_t1_5 = [r for r in v2_all["V2_5_T1"] if r["tf"] in tf_set]
        v2_combo_10 = _dedup_union_trades(
            [r for r in v2_all["V2_10_T1"] if r["tf"] in tf_set],
            [r for r in v2_all["V2_10_T2"] if r["tf"] in tf_set],
        )
        base_t1_5_sh = r189._compute_metrics(r189._k1_filter_shared_cross_tf(v2_t1_5, "StepBE_No48"), "StepBE_No48", tb)
        base_c10_sh = r189._compute_metrics(r189._k1_filter_shared_cross_tf(v2_combo_10, "Wait3R_No48"), "Wait3R_No48", tb)

        v2_incremental[scope_lbl] = {
            "_v2_base": {
                "t1_5_sh_2t_r": base_t1_5_sh["sum_2t_r"],
                "t1_5_sh_eq15": base_t1_5_sh["eq15_2t_pct"],
                "combo_10_sh_2t_r": base_c10_sh["sum_2t_r"],
                "combo_10_sh_eq15": base_c10_sh["eq15_2t_pct"],
            }
        }
        for lname in LEGO_ORDER:
            sub = [r for r in lego_all[lname] if r["tf"] in tf_set]
            ov = sum(1 for r in sub if r["near_v2"])
            non_v2 = [r for r in sub if not r["near_v2"]]
            u_t1_5 = _dedup_union_trades(v2_t1_5, sub)
            u_c10 = _dedup_union_trades(v2_combo_10, sub)
            m_t1_5 = r189._compute_metrics(r189._k1_filter_shared_cross_tf(u_t1_5, "StepBE_No48"), "StepBE_No48", tb)
            m_c10 = r189._compute_metrics(r189._k1_filter_shared_cross_tf(u_c10, "Wait3R_No48"), "Wait3R_No48", tb)
            v2_incremental[scope_lbl][lname] = {
                "total_n": len(sub),
                "overlap_n": ov,
                "overlap_pct": round(100.0 * ov / max(len(sub), 1), 1),
                "non_v2_n": len(non_v2),
                "non_v2_stepbe_2t_r": round(sum(float(r["exits"]["StepBE_No48"]["net_2t_r"]) for r in non_v2), 2),
                "non_v2_wait3r_2t_r": round(sum(float(r["exits"]["Wait3R_No48"]["net_2t_r"]) for r in non_v2), 2),
                "delta_t1_5_2t_r": round(m_t1_5["sum_2t_r"] - base_t1_5_sh["sum_2t_r"], 2),
                "delta_t1_5_eq15": round(m_t1_5["eq15_2t_pct"] - base_t1_5_sh["eq15_2t_pct"], 2),
                "delta_combo_10_2t_r": round(m_c10["sum_2t_r"] - base_c10_sh["sum_2t_r"], 2),
                "delta_combo_10_eq15": round(m_c10["eq15_2t_pct"] - base_c10_sh["eq15_2t_pct"], 2),
            }

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "part_a_verdict": part_a_verdict,
        "part_a": part_a,
        "part_b": part_b,
        "subtype_split": subtype_split,
        "v2_incremental": v2_incremental,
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
        "topic": "35-50-60 Overlap PK and Atomic Single-MA Lego Entry Routes",
        "val_look_increment": 0,
        "mt4_look": 0,
        "formula_entries": [
            "quant_lib/regimes/ma_primitives/__init__.py",
            "quant_lib/regimes/ma_primitives/line.py",
            "quant_lib/regimes/ma_primitives/arc.py",
            "quant_lib/entries/s_curve/single_ma_scurve.py",
            "quant_lib/regimes/ma355060_orbit_fsm/v1.py",
            "quant_lib/regimes/ma355060_conduction/v1.py",
        ],
        "positive_samples": [
            "STR-V2-0012/S-0734",
            "STR-V2-0012/S-0732",
            "STR-V2-0012/S-0728",
            "STR-V2-0012/S-0686",
            "STR-V2-0012/S-0687",
            "STR-V2-0012/S-0086",
        ],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num} | Part A={winner_name}")


if __name__ == "__main__":
    main()
