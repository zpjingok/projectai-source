#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 230 (D-78 Gate 3 · `Evo2` `Wait3R` Wick-Spike Chandelier Shield Exit Ablation):
  Pre-registered hypotheses (`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`):
  - `H_WS1` (Benchmark Mechanism & Zero-Leakage): On `SN_10m_20261125_1030`, `SD2 + WS1a/WS1b/WS2a/WS2b/WS3`
    avoid `bh=17` (`+3.38R`) stopout (`net_2t_r > +3.50R`), preserve `JM_5m` (`+7.77R`) & `S-0584` (`+11.24R`),
    `WS2a/WS2b/WS3` preserve `S-0005` (`+4.34R`), and `Unarmed_ΔR == 0.0000R` across every scope.
  - `H_WS2` (Primary `All_9TF (5m..2d)` Gain & Fat-Tail Preservation on `Gold_Core_A_IT` `Wait3R+SD2`):
    At least one conditional `WS` (`WS1a..WS3`) achieves on `All_9TF`: `Step 3A Δ2t_R > 0`, `Top5% >= 95.0%`,
    `Step 3B IndepTF Δ2t_R > 0`, `Eq15%DD >= SD2_NONE` (or lower `MaxDD`), `H1 > 0 & H2 > 0`, and `ΔR_ex_best1 > 0`.
  - `H_WS3` (Conditional Gate Value Over Simple `WS0_CloseUncond`): Best conditional `WS` beats simple
    unconditional `WS0_CloseUncond` on `All_9TF` (`Wait3R+SD2`) in BOTH `Step 3A 2t R` (or `Top5%`) AND `Step 3B Eq15%DD`.
  - `H_WS4` (`1,000,000 RMB Cap_FreeBE=8` Account Improvement): Best conditional `WS` improves or preserves
    `Eq15%` and `net_2t_r` on BOTH `Gold_Core_5m_2d_ShK1 (Cap8)` and `SplitBook_5m_1d_ShK1_1R+0.5R (Cap8)`.

  Strictly read-only on all frozen `.py` files, `live_monitor/`, `Val_Pre2025`, and `MT4`.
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
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 230
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R219_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_219_scurve_v3_calibrated_slowline_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R219_DIR, R222_DIR, R227_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run222_v3_c8_s0584_rescue_and_c2_exits as r222  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402

from quant_lib.entries.s_curve import (  # noqa: E402
    scurve_evolved_v2 as evo2,
    v2_dual_track_engine as eng2,
    v3_unified as eng3,
)
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre1, v2 as stre2  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402
from quant_lib.strategies import (  # noqa: E402
    scurve_evo2_full_routed_5m_1d_v1 as strat_inc_full,
    scurve_evo2_gold_ait_5m_2d_v1 as strat_inc_gold,
    scurve_evolved_v2_routed_v1 as strat_routed,
)

r189.TF_PRIORITY_SHARED["3m"] = 9

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_10TFS: Tuple[str, ...] = ("3m",) + tuple(r189.ALL_TFS)
ALL_9TFS: Tuple[str, ...] = tuple(r189.ALL_TFS)
TF_5M_1D: Tuple[str, ...] = tuple(tf for tf in ALL_9TFS if tf != "2d")
FOCUS_5_120: Tuple[str, ...] = tuple(r189.FOCUS_TFS)

SCOPES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("All_9TF", ALL_9TFS),
    ("TF_5m_1d", TF_5M_1D),
    ("All_10TF", ALL_10TFS),
    ("Focus_5m_120m", FOCUS_5_120),
)

UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = int(r189.N_RS_SEEDS)

WS_MODES: Tuple[str, ...] = stre2.WICK_SHIELD_MODES
COND_WS_MODES: Tuple[str, ...] = tuple(w for w in WS_MODES if w not in ("NONE", "WS0_CloseUncond"))
GOLD_POLICIES: Tuple[str, str] = ("Base", "SD2_StallDiv_Ratchet")

INITIAL_CAPITAL_RMB = 1_000_000.0
ONE_R_RMB = 5_000.0
PORTFOLIO_CAP_FREEBE = 8


def _ek(bm: str, pol: str, ws: str) -> str:
    return f"{bm}__{pol}__{ws}"


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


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
    frozen_expected = {
        "v2_dual_track_engine": (Path(eng2.__file__), "ab137549843c"),
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre1.__file__), "08d62ae63ccb"),
        "scurve_evolved_v2_routed_v1": (Path(strat_routed.__file__), "0641f96e1c60"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_inc_full.__file__), "8ee37272c799"),
        "scurve_evo2_gold_ait_5m_2d_v1": (Path(strat_inc_gold.__file__), "6a6def6a84a3"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got
    shas["scurve_tier_routed_exit_v2"] = _sha12(Path(stre2.__file__))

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
    assert proc.returncode == 0 and core_ran > 0, f"core_v1 failed:\n{proc.stderr}\n{proc.stdout}"

    v1_ran = _run_unittest("quant_lib.exits.scurve_tier_routed_exit.test_v1")
    v2_ran = _run_unittest("quant_lib.exits.scurve_tier_routed_exit.test_v2")
    return {
        "p0_all_pass": True,
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "stre_v1_tests_ran": int(v1_ran),
        "stre_v2_tests_ran": int(v2_ran),
    }


def _slim_stre2_exit(d: Dict[str, Any], j_entry: int) -> Dict[str, Any]:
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
        "had_ws_armed": bool(d.get("had_ws_armed", False)),
    }


def _sim_gold_matrix(
    ectx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_eff: float,
    risk: float,
    scale_key: str,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Dict[str, Any]]:
    sf, sm = [int(x) for x in str(scale_key).split("_")][:2]
    out: Dict[str, Dict[str, Any]] = {}
    for pol in GOLD_POLICIES:
        for ws in WS_MODES:
            r = stre2.simulate_tier_routed_exit_causal(
                ectx, j_entry, max_idx, side, sl_eff, risk, cost_info, times_c,
                base_exit_mode="Wait3R_No48", policy=pol, wick_shield=ws, scale_f=sf, scale_m=sm,
            )
            out[_ek("Wait3R_No48", pol, ws)] = _slim_stre2_exit(r, j_entry)
    return out


def _sim_v2_matrix(
    ectx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_eff: float,
    risk: float,
    scale_key: str,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Dict[str, Any]]:
    sf, sm = [int(x) for x in str(scale_key).split("_")][:2]
    out: Dict[str, Dict[str, Any]] = {}
    for ws in WS_MODES:
        r = stre2.simulate_tier_routed_exit_causal(
            ectx, j_entry, max_idx, side, sl_eff, risk, cost_info, times_c,
            base_exit_mode="Wait3R_No48", policy="Base", wick_shield=ws, scale_f=sf, scale_m=sm,
        )
        out[_ek("Wait3R_No48", "Base", ws)] = _slim_stre2_exit(r, j_entry)
    return out


def _sim_tierb_routed(
    ectx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_eff: float,
    risk: float,
    scale_key: str,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Dict[str, Any]]:
    sf, sm = [int(x) for x in str(scale_key).split("_")][:2]
    r = stre2.simulate_tier_routed_exit_causal(
        ectx, j_entry, max_idx, side, sl_eff, risk, cost_info, times_c,
        base_exit_mode="StepBE_No48", policy="TB1r_Bar10_StallRatchet", wick_shield="NONE", scale_f=sf, scale_m=sm,
    )
    return {_ek("StepBE_No48", "TB1r_Bar10_StallRatchet", "NONE"): _slim_stre2_exit(r, j_entry)}


def _lookup_cost(cost_table: Dict[str, Dict[str, float]], sym_raw: str) -> Dict[str, float]:
    key = sym_raw.split("@", 1)[-1]
    if key in cost_table:
        return cost_table[key]
    stripped = "".join(ch for ch in key if not ch.isdigit())
    if stripped in cost_table:
        return cost_table[stripped]
    return next(v for k, v in cost_table.items() if key.startswith(k))


def inspect_benchmark_samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    specs: List[Tuple[str, str, str, int, int, str]] = [
        ("SN_10m_20261125_1030", "KQ.i@SHFE.sn", "10m", 1795602600, -1, "POST_CUTOFF"),
        ("JM_5m_20261124_2255", "KQ.i@DCE.jm", "5m", int(_parse_ui_ts("2026-11-24 22:55")), 1, "POST_CUTOFF"),
        ("STR-V2-0012/S-0746", "KQ.i@CFFEX.IM", "3m", 1795606020, -1, "POST_CUTOFF"),
        ("STR-V2-0012/S-0744", "KQ.i@CZCE.OI", "3m", 1795467780, -1, "POST_CUTOFF"),
        ("STR-V2-0012/S-0005", "KQ.i@GFEX.lc", "240m", 0, 1, "IN_DESIGN"),
        ("STR-V2-0012/S-0060", "CZCE.SA701", "1d", 0, -1, "IN_DESIGN"),
        ("STR-V2-0012/S-0584", "KQ.i@GFEX.lc", "60m", 1761123600, 1, "IN_DESIGN"),
        ("STR-V2-0012/S-0607", "KQ.i@DCE.jm", "15m", 0, 1, "IN_DESIGN"),
        ("STR-V2-0012/S-0659", "KQ.i@CZCE.OI", "30m", 0, -1, "IN_DESIGN"),
    ]
    rows: List[Dict[str, Any]] = []
    for sid, sym, tf, jt_ov, sd_exp, win_tag in specs:
        if jt_ov > 0:
            cid, jt = f"tianqin:{sym}", jt_ov
        else:
            meta = _resolve_str_sample(sid)
            cid = str(meta["contract_id"])
            sym = cid.split("tianqin:", 1)[-1]
            tf_raw = str(meta["tf"])
            tf = tf_raw[1:] if tf_raw.startswith("s") else tf_raw
            jt = int(meta["anchor_ts"])
            sd_exp = 1 if str(meta["dir"]).lower() == "long" else -1
        cost_info = _lookup_cost(cost_table, sym)
        tick = float(cost_info["tick"])

        bars = list(data_adapter.bars(PROJECT_ROOT, sym, tf, limit=0, contract_id=cid)["bars"])
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        j0 = int(np.argmin(np.abs(times - jt)))
        off = max(0, j0 - 450)
        sub = bars[off:]
        j0s = j0 - off
        o, h, l, c = r171.bars_to_arrays(sub)
        t_sub = np.array([int(b["time"]) for b in sub], dtype=np.int64)
        tc = np.array([int(_strict_close_ts(b, tf)) for b in sub], dtype=np.int64)

        res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it", min_j=max(0, j0s - 15))
        cand = [ev for ev in res["events"] if int(ev["side"]) == sd_exp and abs(int(ev["j"]) - j0s) <= 3]
        if not cand:
            cand_v = [ev for ev in res["vetoed_v2"] if int(ev["side"]) == sd_exp and abs(int(ev["j"]) - j0s) <= 3]
            status_tag = "VETOED_V2" if cand_v else "MISSED_EVO2"
            chosen = cand_v[0] if cand_v else None
        else:
            chosen = sorted(cand, key=lambda x: (abs(int(x["j"]) - j0s), int(x["prio"])))[0]
            status_tag = str(chosen["evo_tier_name"])

        if chosen is not None:
            j_hit = int(chosen["j"])
            ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)
            sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, chosen, tick, ctx_reg=ctx_reg)
            scale_key = str(chosen["scale"])
        else:
            from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context
            ctx_m = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
            evs3 = eng3.scan_v3_unified(ctx_m, "10_20_35", variant="V3b_RoleAndBar", side=sd_exp)
            near3 = [e for e in evs3 if abs(int(e["j"]) - j0s) <= 2]
            if not near3:
                rows.append({"sample_id": sid, "sym": sym, "tf": tf, "window": win_tag, "tier": status_tag, "exits": {}})
                continue
            ev3 = near3[0]
            j_hit = int(ev3["j"])
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, int(ev3["t_pk"]), j_hit, sd_exp, tick)
            scale_key = "10_20_35"
            status_tag = f"{status_tag}(V3b_ExitRef)"

        ectx = stre2.precompute_tier_exit_context(o, h, l, c, sd_exp)
        ex_map = _sim_gold_matrix(ectx, j_hit, len(sub) - 1, sd_exp, sl_v, rk_v, scale_key, cost_info, tc)
        ex_fmt = {
            k: {
                "exit_bar": int(v["exit_idx"] + off),
                "bars_held": int(v["bars_held"]),
                "net_2t_r": round(float(v["net_2t_r"]), 2),
                "reason": str(v["exit_reason"]),
                "ws_armed": bool(v["had_ws_armed"]),
            }
            for k, v in ex_map.items()
        }
        rows.append({
            "sample_id": sid,
            "sym": sym,
            "tf": tf,
            "window": win_tag,
            "j_hit": int(j_hit + off),
            "dj": int(j_hit - j0s),
            "scale": scale_key,
            "stop_ticks": round(float(rk_v / tick), 1),
            "tier": status_tag,
            "exits": ex_fmt,
        })
    return {"benchmarks": rows}


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym, "tf": tf, "design_bars": 0,
        "gold_records": [], "tierb_records": [], "v2_records": [], "rs_agg": {},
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
    stre_by_side = {
        1: stre2.precompute_tier_exit_context(o, h, l, c, 1),
        -1: stre2.precompute_tier_exit_context(o, h, l, c, -1),
    }

    min_j_v2 = max(0, int(d0) - 90)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)

    # 1. Ref_V2_All union (for external generality check)
    v2_by_sk: Dict[str, List[Dict[str, Any]]] = {"10_20_35": [], "5_10_20": []}
    for sk in ("10_20_35", "5_10_20"):
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_v2)
        for tk in ("track1_b4", "track2_b5"):
            for ev in sc[tk]:
                jv, sdv, tpkv = int(ev["j"]), int(ev["side"]), int(ev["t_pk"])
                if not (d0 <= jv < n - 1) or tpkv < 0 or tpkv > jv:
                    continue
                sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpkv, jv, sdv, tick)
                if float(rk_v / tick) < U_GATE2_TICKS:
                    continue
                v2_by_sk[sk].append({
                    "sym": sym, "tf": tf, "j": jv, "side": sdv, "scale": sk,
                    "sl": float(sl_v), "risk": float(rk_v),
                    "entry_close_ts": int(times_c[jv]),
                    "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": _sim_v2_matrix(stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, sk, cost_info, times_c),
                })
    v2_union = r227._dedup_union_trades((v2_by_sk["10_20_35"], v2_by_sk["5_10_20"]))

    # 2. Evo2 Gold_Core_A_IT + Tier_B
    evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=min_j_v2)
    gold_recs: List[Dict[str, Any]] = []
    tierb_recs: List[Dict[str, Any]] = []
    for ev in evo_res["events"]:
        jv, sdv = int(ev["j"]), int(ev["side"])
        if not (d0 <= jv < n - 1):
            continue
        sk = str(ev["scale"])
        sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, ev, tick, ctx_reg=ctx_reg)
        if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
            continue
        if float(rk_v / tick) < U_GATE2_TICKS:
            continue
        tier_code = int(ev["evo_tier"])
        rec_base = {
            "sym": sym, "tf": tf, "j": jv, "side": sdv, "scale": sk,
            "evo_tier": tier_code, "risk": float(rk_v),
            "entry_close_ts": int(times_c[jv]),
            "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
        }
        if tier_code in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED):
            rec_base["exits"] = _sim_gold_matrix(stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, sk, cost_info, times_c)
            gold_recs.append(rec_base)
        else:
            rec_base["exits"] = _sim_tierb_routed(stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, sk, cost_info, times_c)
            tierb_recs.append(rec_base)

    # 3. 20-seed Same-Exit Random Controls on Evo2_Gold_Core_A_IT across all 14 exit keys
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    gold_eks = tuple(_ek("Wait3R_No48", pol, ws) for pol in GOLD_POLICIES for ws in WS_MODES)
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if gold_recs and valid_hi > valid_lo:
        rs_cache: Dict[Tuple[int, int, int, str], Dict[str, Dict[str, Any]]] = {}
        risk_pool = [float(r["risk"]) for r in gold_recs]
        side_pool = [int(r["side"]) for r in gold_recs]
        scale_pool = [str(r["scale"]) for r in gold_recs]
        n_u = len(gold_recs)
        rs_agg["Evo2_Gold_Core_A_IT"] = {ek: [] for ek in gold_eks}
        for seed_i in range(N_RS_SEEDS):
            h_seed = int(hashlib.md5(f"r230|{sym}|{tf}|Gold|{seed_i}".encode()).hexdigest()[:8], 16)
            rng = np.random.default_rng(h_seed)
            js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
            by_ek: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {ek: [] for ek in gold_eks}
            for k_i, jr in enumerate(js):
                sr, rk, sk_r = side_pool[k_i], risk_pool[k_i], scale_pool[k_i]
                ck = (int(jr), int(sr), int(round(rk * 10000.0)), sk_r)
                ex_r = rs_cache.get(ck)
                if ex_r is None:
                    sl_r = float(c[jr] - sr * rk)
                    ex_r = _sim_gold_matrix(stre_by_side[sr], jr, n - 1, sr, sl_r, rk, sk_r, cost_info, times_c)
                    rs_cache[ck] = ex_r
                tc_e = int(times_c[jr])
                for ek in gold_eks:
                    ed = ex_r[ek]
                    by_ek[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
            for ek in gold_eks:
                kept_rs = r172._k1_filter_rs_seed_single_tf(by_ek[ek])
                rs_agg["Evo2_Gold_Core_A_IT"][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym, "tf": tf, "design_bars": design_bars,
        "gold_records": gold_recs, "tierb_records": tierb_recs, "v2_records": v2_union, "rs_agg": rs_agg,
    }


def _paired_vs_none(
    fixed_entries: Sequence[Dict[str, Any]],
    pol: str,
    ws: str,
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    rs_model: str,
    tfs: Sequence[str],
    base_rs_delta: float | None,
) -> Dict[str, Any]:
    none_ek = _ek("Wait3R_No48", pol, "NONE")
    pol_ek = _ek("Wait3R_No48", pol, ws)
    n_tot = len(fixed_entries)
    if n_tot == 0:
        return {
            "n": 0, "none_sum_2t_r": 0.0, "sum_2t_r": 0.0, "delta_2t_r": 0.0,
            "sum_d57_r": 0.0, "delta_d57_r": 0.0, "paired_z": 0.0, "top5_ret_pct": 100.0,
            "armed_n": 0, "changed_n": 0, "changed_pos_n": 0, "changed_neg_n": 0,
            "armed_base_2t_r": 0.0, "armed_pol_2t_r": 0.0, "armed_delta_2t_r": 0.0, "armed_paired_z": 0.0,
            "unarmed_n": 0, "unarmed_delta_2t_r": 0.0,
            "delta_ex_best1": 0.0, "delta_ex_worst1": 0.0,
            "same_exit_rs_delta": None, "delta_delta_rs": None,
        }

    b_vals = np.array([float(r["exits"][none_ek]["net_2t_r"]) for r in fixed_entries], dtype=np.float64)
    p_vals = np.array([float(r["exits"][pol_ek]["net_2t_r"]) for r in fixed_entries], dtype=np.float64)
    b_d57 = np.array([float(r["exits"][none_ek]["net_d57_r"]) for r in fixed_entries], dtype=np.float64)
    p_d57 = np.array([float(r["exits"][pol_ek]["net_d57_r"]) for r in fixed_entries], dtype=np.float64)
    diff = p_vals - b_vals
    sd_diff = float(np.std(diff, ddof=1)) if n_tot > 1 else 0.0
    pz = float(np.mean(diff) / (sd_diff / math.sqrt(float(n_tot)))) if sd_diff > 1e-12 else 0.0

    k_top = max(1, int(math.ceil(0.05 * n_tot)))
    top_idx = np.argsort(b_vals)[-k_top:]
    b_top, p_top = float(np.sum(b_vals[top_idx])), float(np.sum(p_vals[top_idx]))
    top5_ret = (100.0 * p_top / b_top) if abs(b_top) > 1e-9 else 100.0

    armed_mask = np.array([bool(r["exits"][pol_ek].get("had_ws_armed", False)) for r in fixed_entries], dtype=bool)
    changed_mask = np.array([
        (int(r["exits"][pol_ek]["exit_idx"]) != int(r["exits"][none_ek]["exit_idx"])
         or abs(float(r["exits"][pol_ek]["net_2t_r"]) - float(r["exits"][none_ek]["net_2t_r"])) > 1e-9)
        for r in fixed_entries
    ], dtype=bool)
    changed_n = int(np.sum(changed_mask))
    changed_diffs = diff[changed_mask]
    changed_pos = int(np.sum(changed_diffs > 1e-9)) if changed_n > 0 else 0
    changed_neg = int(np.sum(changed_diffs < -1e-9)) if changed_n > 0 else 0
    delta_tot = float(np.sum(diff))
    delta_ex_best1 = (delta_tot - float(np.max(changed_diffs))) if changed_n > 0 else 0.0
    delta_ex_worst1 = (delta_tot - float(np.min(changed_diffs))) if changed_n > 0 else 0.0

    a_n = int(np.sum(armed_mask))
    if a_n > 0:
        ab, ap = b_vals[armed_mask], p_vals[armed_mask]
        ad = ap - ab
        a_sd = float(np.std(ad, ddof=1)) if a_n > 1 else 0.0
        az = float(np.mean(ad) / (a_sd / math.sqrt(float(a_n)))) if a_sd > 1e-12 else 0.0
        ab_sum, ap_sum, ad_sum = float(np.sum(ab)), float(np.sum(ap)), float(np.sum(ad))
    else:
        ab_sum = ap_sum = ad_sum = az = 0.0

    u_mask = ~armed_mask
    u_n = int(np.sum(u_mask))
    ud_sum = float(np.sum(diff[u_mask])) if u_n > 0 else 0.0
    assert abs(ud_sum) < 1e-9, f"Unarmed leakage on {pol} {ws}: {ud_sum}"

    se_rs_delta = dd_rs = None
    if rs_model:
        rs_stat = r189._attach_rs({"n": n_tot, "avg_2t_r": float(np.mean(p_vals))}, list(fixed_entries), rs_cell_map, rs_model, tfs, pol_ek)
        se_rs_delta = rs_stat["delta_2t"]
        dd_rs = (round(float(se_rs_delta) - float(base_rs_delta), 4) if (se_rs_delta is not None and base_rs_delta is not None) else None)

    return {
        "n": int(n_tot),
        "none_sum_2t_r": round(float(np.sum(b_vals)), 2),
        "sum_2t_r": round(float(np.sum(p_vals)), 2),
        "delta_2t_r": round(delta_tot, 2),
        "sum_d57_r": round(float(np.sum(p_d57)), 2),
        "delta_d57_r": round(float(np.sum(p_d57 - b_d57)), 2),
        "paired_z": round(float(pz), 2),
        "top5_ret_pct": round(float(top5_ret), 2),
        "armed_n": a_n,
        "changed_n": changed_n,
        "changed_pos_n": changed_pos,
        "changed_neg_n": changed_neg,
        "armed_base_2t_r": round(ab_sum, 2),
        "armed_pol_2t_r": round(ap_sum, 2),
        "armed_delta_2t_r": round(ad_sum, 2),
        "armed_paired_z": round(float(az), 2),
        "unarmed_n": u_n,
        "unarmed_delta_2t_r": round(ud_sum, 4),
        "delta_ex_best1": round(float(delta_ex_best1), 2),
        "delta_ex_worst1": round(float(delta_ex_worst1), 2),
        "same_exit_rs_delta": round(float(se_rs_delta), 4) if se_rs_delta is not None else None,
        "delta_delta_rs": dd_rs,
    }


def _stream_eval(
    sub_recs: Sequence[Dict[str, Any]],
    tfs: Sequence[str],
    total_bars: int,
    pol: str,
    ws: str,
    none_ind_kept: Sequence[Dict[str, Any]],
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    rs_model: str,
) -> Dict[str, Any]:
    ek = _ek("Wait3R_No48", pol, ws)
    none_ek = _ek("Wait3R_No48", pol, "NONE")
    ind_kept = r189._filter_indep_tf_union(sub_recs, ek, tfs)
    sh_kept = r189._k1_filter_shared_cross_tf(sub_recs, ek)
    attach_rs = bool(rs_model)
    ind_m = r222._enrich_metrics(ind_kept, ek, total_bars, rs_cell_map, rs_model, tfs, attach_rs=attach_rs)
    sh_m = r222._enrich_metrics(sh_kept, ek, total_bars, rs_cell_map, rs_model, tfs, attach_rs=False)

    base_keys = {(str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) for r in none_ind_kept}
    pol_keys = {(str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) for r in ind_kept}
    reentries = [r for r in ind_kept if (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) not in base_keys]
    dropped = [r for r in none_ind_kept if (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) not in pol_keys]
    re_vals = [float(r["exits"][ek]["net_2t_r"]) for r in reentries]
    drop_vals = [float(r["exits"][none_ek]["net_2t_r"]) for r in dropped]
    base_sum = sum(float(r["exits"][none_ek]["net_2t_r"]) for r in none_ind_kept)

    ind_m["delta_vs_none_2t_r"] = round(float(ind_m["sum_2t_r"]) - float(base_sum), 2)
    ind_m["re_n"] = len(re_vals)
    ind_m["re_sum_2t_r"] = round(sum(re_vals), 2)
    ind_m["drop_n"] = len(drop_vals)
    ind_m["drop_base_2t_r"] = round(sum(drop_vals), 2)
    return {"ind": ind_m, "shk1": sh_m}


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# Run {RUN_ID}：`D-78` Gate 3 — `Evo2` `Wait3R` 尖刺吊灯护栏（`MA20` 稳定 + `MA3×5` / `MA10` 扣抵拐头）全市场消融",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损，双成本（`D-57` & `2t`），账户 `1000000 RMB`（`1R = 5000 RMB = 0.5%`，`Cap_FreeBE = 8`）。",
        f"- **P0 校验**：`scurve_evolved_v2={p0['sha12']['scurve_evolved_v2']}`, `v2={p0['sha12']['v2_dual_track_engine']}`, `stre_v1={p0['sha12']['scurve_tier_routed_exit_v1']}`, `stre_v2={p0['sha12']['scurve_tier_routed_exit_v2']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `test_v1={p0['stre_v1_tests_ran']}/{p0['stre_v1_tests_ran']}`, `test_v2={p0['stre_v2_tests_ran']}/{p0['stre_v2_tests_ran']}`；Run 227 精确复现 `Gold All_9TF Base={p0['r227_gold_9tf_n']}t/{p0['r227_gold_9tf_r']:+.2f}R`・`Gold All_10TF Base={p0['r227_gold_10tf_n']}t/{p0['r227_gold_10tf_r']:+.2f}R`・`SD2={p0['r227_gold_10tf_sd2_r']:+.2f}R`・`Ref_V2={p0['r227_v2_10tf_n']}t/{p0['r227_v2_10tf_r']:+.2f}R`。",
        f"- **假设裁定**：`H_WS1={v['H_WS1']}` · `H_WS2={v['H_WS2']}` · `H_WS3={v['H_WS3']}` · `H_WS4={v['H_WS4']}`",
        f"- **核心总结**：{v['summary']}",
        "",
        "## 1. 标杆样本走查（`Gold_Core` `Wait3R + SD2` 叠加 `WS0..WS3`）",
        "",
        "> 标注 `POST_CUTOFF` 的样本仅作机制走查，未混入 `Design_2025_2026` 主表；`IN_DESIGN` 均在设计段内。",
        "",
        "| 样本 (`sym tf`) | 区间 | `Base Wait3R` | `SD2_NONE` | `WS0_Close` | `WS1a_MA35` | `WS1b_Ded10` | `WS2a_Cap35` | `WS2b_CapD10` | `WS3_Ratchet` |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for sr in res["samples"]["benchmarks"]:
        ex = sr["exits"]
        if not ex:
            lines.append(f"| `{sr['sample_id']}` (`{sr['sym']} {sr['tf']}`) | `{sr['window']}` | — | — | — | — | — | — | — | — |")
            continue
        def _fmt(pol: str, ws: str) -> str:
            d = ex.get(_ek("Wait3R_No48", pol, ws))
            return "—" if not d else f"{d['bars_held']}b / {d['net_2t_r']:+.2f}R"
        lines.append(
            f"| `{sr['sample_id'].split('/')[-1]}` (`{sr['sym']} {sr['tf']}`) | `{sr['window']}` | "
            f"{_fmt('Base', 'NONE')} | {_fmt('SD2_StallDiv_Ratchet', 'NONE')} | "
            f"{_fmt('SD2_StallDiv_Ratchet', 'WS0_CloseUncond')} | {_fmt('SD2_StallDiv_Ratchet', 'WS1a_Close_MA35')} | "
            f"{_fmt('SD2_StallDiv_Ratchet', 'WS1b_Close_Ded10')} | {_fmt('SD2_StallDiv_Ratchet', 'WS2a_MA10Cap_MA35')} | "
            f"{_fmt('SD2_StallDiv_Ratchet', 'WS2b_MA10Cap_Ded10')} | {_fmt('SD2_StallDiv_Ratchet', 'WS3_MA10Cap_BreakRatchet')} |"
        )

    for sec_idx, (pol_lbl, pol_key) in enumerate((
        ("Track A · 纯 `Wait3R_No48` 单变量对照 (`policy=Base`)", "Base"),
        ("Track B · 预备役现役底座 `Wait3R_No48 + SD2_StallDiv_Ratchet` 叠加对照", "SD2_StallDiv_Ratchet"),
    ), start=2):
        lines.extend(["", f"## {sec_idx}. {pol_lbl}（`Evo2_Gold_Core_A_IT`）"])
        for sc_lbl, _ in SCOPES:
            lines.extend([
                "",
                f"### {sec_idx}.{sc_lbl} (`{pol_key}`)",
                "",
                "#### `Step 3A` 1 对 1 同单配对",
                "",
                "| 护栏模式 | `N` | `2t 净R` (`Δ vs NONE` / `配对z` / `Top5%`) | `WS Armed/Chg (+ / -)` | `Armed 净R变换` (`z`) | `Unarmed ΔR` | `ex_Best1 / ex_Worst1` | `同离场RS Δ` (`ΔΔR`) |",
                "|---|---:|---|---|---|---|---|---|",
            ])
            for ws in WS_MODES:
                d = res["gold_paired"][pol_key][sc_lbl][ws]
                rs_s = "—" if d["same_exit_rs_delta"] is None else f"{d['same_exit_rs_delta']:+.4f} (`{d['delta_delta_rs']:+.4f}`)"
                lines.append(
                    f"| `{ws}` | {d['n']} | {d['sum_2t_r']:+.2f}R ({d['delta_2t_r']:+.2f}R / `z={d['paired_z']:+.2f}` / {d['top5_ret_pct']:.2f}%) | "
                    f"{d['armed_n']} / {d['changed_n']} (`pos {d['changed_pos_n']} / neg {d['changed_neg_n']}`) | "
                    f"{d['armed_base_2t_r']:+.2f}R -> {d['armed_pol_2t_r']:+.2f}R (`z={d['armed_paired_z']:+.2f}`) | "
                    f"{d['unarmed_delta_2t_r']:+.4f}R | {d['delta_ex_best1']:+.2f}R / {d['delta_ex_worst1']:+.2f}R | {rs_s} |"
                )

            lines.extend([
                "",
                "#### `Step 3B` 流式 `IndepTF` + `SharedK1` + `D-70` 归因",
                "",
                "| 护栏模式 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`Δ vs NONE` / `均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `BigT / Swing / Chop` | `Re / Drop` | `ShK1 N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---|---|---|---|---|",
            ])
            for ws in WS_MODES:
                st = res["gold_stream"][pol_key][sc_lbl][ws]
                ind, sh, d70 = st["ind"], st["shk1"], st["ind"]["d70"]
                d70_s = f"{d70['BigTrend_ge3R']['sum_2t_r']:+.1f} / {d70['Swing_0to3R']['sum_2t_r']:+.1f} / {d70['Chop_lt0R']['sum_2t_r']:+.1f}"
                lines.append(
                    f"| `{ws}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
                    f"{ind['sum_2t_r']:+.2f}R ({ind['delta_vs_none_2t_r']:+.2f}R / {ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                    f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | {d70_s} | "
                    f"{ind['re_n']} ({ind['re_sum_2t_r']:+.1f}) / {ind['drop_n']} ({ind['drop_base_2t_r']:+.1f}) | "
                    f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    lines.extend([
        "",
        "## 4. 分周期明细 (`Gold_Core_A_IT` `Wait3R + SD2` · `Step 3A Δ2t_R` & `Step 3B`) + `Ref_V2_All` 泛化验证",
        "",
        "| 周期 | `SD2_NONE N / 2t R` | `WS0 Δ3A (3B)` | `WS1a_MA35 Δ3A (3B)` | `WS1b_Ded10 Δ3A (3B)` | `WS2a_Cap35 Δ3A (3B)` | `WS2b_CapD10 Δ3A (3B)` | `WS3_Ratchet Δ3A (3B)` |",
        "|---|---:|---|---|---|---|---|---|",
    ])
    for tf in ALL_10TFS:
        bn = res["by_tf"][tf]["NONE"]
        cells = []
        for ws in WS_MODES[1:]:
            d_tf = res["by_tf"][tf][ws]
            cells.append(f"{d_tf['paired_delta']:+.2f}R ({d_tf['stream_delta']:+.2f}R)")
        lines.append(f"| `{tf}` | {bn['n']} / {bn['sum_2t_r']:+.2f}R | " + " | ".join(cells) + " |")

    lines.extend([
        "",
        "### 4.1 外部通用性对照：`Ref_V2_All` (`Wait3R_No48`, `Base` 底座)",
        "",
        "| 范围 | 护栏模式 | `N` (`3A` / `3B`) | `3A 2t R` (`Δ` / `Top5%`) | `3B 2t R` (`Δ` / `DD` / `Eq15%`) | `Unarmed ΔR` |",
        "|---|---|---:|---|---|---|",
    ])
    for sc_lbl in ("All_9TF", "All_10TF"):
        for ws in WS_MODES:
            vp = res["ref_v2_generality"][sc_lbl][ws]["paired"]
            vs = res["ref_v2_generality"][sc_lbl][ws]["stream"]["ind"]
            lines.append(
                f"| `{sc_lbl}` | `{ws}` | {vp['n']} / {vs['n']} | {vp['sum_2t_r']:+.2f}R ({vp['delta_2t_r']:+.2f}R / {vp['top5_ret_pct']:.2f}%) | "
                f"{vs['sum_2t_r']:+.2f}R ({vs['delta_vs_none_2t_r']:+.2f}R / {vs['max_dd_2t_r']:.2f}R / {vs['eq15_2t_pct']:+.2f}%) | {vp['unarmed_delta_2t_r']:+.4f}R |"
            )

    lines.extend([
        "",
        "## 5. `1000000 RMB` 账户 & `Cap_FreeBE=8` 实盘模拟对比",
        "",
        "| 账户方案 | 护栏模式 | `N` (`拒单`) | `D57 净R (RMB / 年化 / Eq15%)` | `2t 净R (RMB / 年化 / MaxDD% / Eq15% / PF)` | `H1 / H2 2t R` |",
        "|---|---|---:|---|---|---|",
    ])
    for grp_lbl, pmap in (
        ("Gold_Core_5m_2d_ShK1 (Cap8)", res["portfolio"]["gold_5m_2d"]),
        ("SplitBook_5m_1d_ShK1_1R+0.5R (Cap8)", res["portfolio"]["split_5m_1d"]),
    ):
        for ws in WS_MODES:
            ps = pmap[ws]
            lines.append(
                f"| `{grp_lbl}` | `{ws}` | {ps['n']} ({ps['rejected_n']}) | "
                f"{ps['net_d57_r']:+.2f}R (`{int(round(ps['net_d57_rmb'])):+d}` / {ps['ann_d57_pct']:+.2f}% / {ps['eq15_d57_pct']:+.2f}%) | "
                f"{ps['net_2t_r']:+.2f}R (`{int(round(ps['net_2t_rmb'])):+d}` / {ps['ann_2t_pct']:+.2f}% / {ps['max_dd_2t_pct']:.2f}% / {ps['eq15_2t_pct']:+.2f}% / {ps['pf_2t']:.2f}) | "
                f"{ps['h1_2t_r']:+.2f} / {ps['h2_2t_r']:+.2f} |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    print(f"[Run {RUN_ID}] P0 checks passed in {time.time() - t0:.1f}s", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    samples_info = inspect_benchmark_samples(cost_table)
    print(f"[Run {RUN_ID}] Benchmarks inspected in {time.time() - t0:.1f}s; running worker pool...", flush=True)

    tasks = [(sym, tf, cost_table) for tf in ALL_10TFS for sym in UNIVERSE_15]
    gold_recs: List[Dict[str, Any]] = []
    tierb_recs: List[Dict[str, Any]] = []
    v2_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)
    done = 0

    with mp.get_context("spawn").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym, tf = str(w["sym"]), str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            gold_recs.extend(w["gold_records"])
            tierb_recs.extend(w["tierb_records"])
            v2_recs.extend(w["v2_records"])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]
            done += 1
            if done % 30 == 0 or done == len(tasks):
                print(f"[Run {RUN_ID}] {done}/{len(tasks)} cells done ({time.time() - t0:.1f}s)", flush=True)

    bars_by_scope = {sc: sum(bars_by_tf[tf] for tf in tfs) for sc, tfs in SCOPES}

    # Verify Run 227 exact reproduction
    g_9_base = r189._filter_indep_tf_union([r for r in gold_recs if r["tf"] in set(ALL_9TFS)], _ek("Wait3R_No48", "Base", "NONE"), ALL_9TFS)
    g_10_base = r189._filter_indep_tf_union(gold_recs, _ek("Wait3R_No48", "Base", "NONE"), ALL_10TFS)
    g_10_sd2 = r189._filter_indep_tf_union(gold_recs, _ek("Wait3R_No48", "SD2_StallDiv_Ratchet", "NONE"), ALL_10TFS)
    v2_10_base = r189._filter_indep_tf_union(v2_recs, _ek("Wait3R_No48", "Base", "NONE"), ALL_10TFS)

    r227_g9_r = round(sum(r["exits"][_ek("Wait3R_No48", "Base", "NONE")]["net_2t_r"] for r in g_9_base), 2)
    r227_g10_r = round(sum(r["exits"][_ek("Wait3R_No48", "Base", "NONE")]["net_2t_r"] for r in g_10_base), 2)
    r227_g10_sd2_r = round(sum(r["exits"][_ek("Wait3R_No48", "SD2_StallDiv_Ratchet", "NONE")]["net_2t_r"] for r in g_10_sd2), 2)
    r227_v2_10_r = round(sum(r["exits"][_ek("Wait3R_No48", "Base", "NONE")]["net_2t_r"] for r in v2_10_base), 2)

    assert len(g_9_base) == 1259 and abs(r227_g9_r - 454.00) <= 0.05, f"Gold 9TF mismatch: {len(g_9_base)} / {r227_g9_r}"
    assert len(g_10_base) == 1451 and abs(r227_g10_r - 434.62) <= 0.05, f"Gold 10TF mismatch: {len(g_10_base)} / {r227_g10_r}"
    assert abs(r227_g10_sd2_r - 448.57) <= 0.05, f"Gold SD2 10TF mismatch: {r227_g10_sd2_r}"
    assert len(v2_10_base) == 3007 and abs(r227_v2_10_r - 802.44) <= 0.10, f"V2 10TF mismatch: {len(v2_10_base)} / {r227_v2_10_r}"

    p0.update({
        "r227_gold_9tf_n": len(g_9_base), "r227_gold_9tf_r": r227_g9_r,
        "r227_gold_10tf_n": len(g_10_base), "r227_gold_10tf_r": r227_g10_r,
        "r227_gold_10tf_sd2_r": r227_g10_sd2_r,
        "r227_v2_10tf_n": len(v2_10_base), "r227_v2_10tf_r": r227_v2_10_r,
    })

    gold_paired: Dict[str, Any] = {}
    gold_stream: Dict[str, Any] = {}
    for pol in GOLD_POLICIES:
        gold_paired[pol] = {}
        gold_stream[pol] = {}
        none_ek = _ek("Wait3R_No48", pol, "NONE")
        for sc_lbl, tfs in SCOPES:
            tf_set = set(tfs)
            tb = bars_by_scope[sc_lbl]
            sub = [r for r in gold_recs if r["tf"] in tf_set]
            none_ind_kept = r189._filter_indep_tf_union(sub, none_ek, tfs)
            base_rs = r189._attach_rs(
                {"n": len(none_ind_kept), "avg_2t_r": float(np.mean([r["exits"][none_ek]["net_2t_r"] for r in none_ind_kept])) if none_ind_kept else 0.0},
                none_ind_kept, rs_cell_map, "Evo2_Gold_Core_A_IT", tfs, none_ek,
            )
            gold_paired[pol][sc_lbl] = {}
            gold_stream[pol][sc_lbl] = {}
            for ws in WS_MODES:
                gold_paired[pol][sc_lbl][ws] = _paired_vs_none(
                    none_ind_kept, pol, ws, rs_cell_map, "Evo2_Gold_Core_A_IT", tfs, base_rs["delta_2t"],
                )
                gold_stream[pol][sc_lbl][ws] = _stream_eval(
                    sub, tfs, tb, pol, ws, none_ind_kept, rs_cell_map, "Evo2_Gold_Core_A_IT",
                )

    by_tf: Dict[str, Any] = {}
    none_sd2_ek = _ek("Wait3R_No48", "SD2_StallDiv_Ratchet", "NONE")
    for tf in ALL_10TFS:
        sub_tf = [r for r in gold_recs if r["tf"] == tf]
        tb_tf = bars_by_tf[tf]
        none_tf = r189._filter_indep_tf_union(sub_tf, none_sd2_ek, (tf,))
        by_tf[tf] = {}
        for ws in WS_MODES:
            ptf = _paired_vs_none(none_tf, "SD2_StallDiv_Ratchet", ws, rs_cell_map, "", (tf,), None)
            stf = _stream_eval(sub_tf, (tf,), tb_tf, "SD2_StallDiv_Ratchet", ws, none_tf, rs_cell_map, "")
            by_tf[tf][ws] = {
                "n": ptf["n"], "sum_2t_r": ptf["sum_2t_r"],
                "paired_delta": ptf["delta_2t_r"], "stream_delta": stf["ind"]["delta_vs_none_2t_r"],
                "eq15": stf["ind"]["eq15_2t_pct"], "dd": stf["ind"]["max_dd_2t_r"],
            }

    ref_v2_generality: Dict[str, Any] = {}
    for sc_lbl, tfs in (("All_9TF", ALL_9TFS), ("All_10TF", ALL_10TFS)):
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        sub_v2 = [r for r in v2_recs if r["tf"] in tf_set]
        none_v2_ek = _ek("Wait3R_No48", "Base", "NONE")
        none_v2 = r189._filter_indep_tf_union(sub_v2, none_v2_ek, tfs)
        ref_v2_generality[sc_lbl] = {}
        for ws in WS_MODES:
            ref_v2_generality[sc_lbl][ws] = {
                "paired": _paired_vs_none(none_v2, "Base", ws, rs_cell_map, "", tfs, None),
                "stream": _stream_eval(sub_v2, tfs, tb, "Base", ws, none_v2, rs_cell_map, ""),
            }

    # Portfolio Track (1,000,000 RMB Cap_FreeBE=8)
    gold_9tf_recs = [r for r in gold_recs if r["tf"] in set(ALL_9TFS)]
    gold_5m1d_recs = [r for r in gold_recs if r["tf"] in set(TF_5M_1D)]
    tierb_5m1d_recs = [r for r in tierb_recs if r["tf"] in set(TF_5M_1D)]
    tb_ek = _ek("StepBE_No48", "TB1r_Bar10_StallRatchet", "NONE")
    sh_tierb_5m1d = r189._k1_filter_shared_cross_tf(tierb_5m1d_recs, tb_ek)

    port_gold_5m_2d: Dict[str, Any] = {}
    port_split_5m_1d: Dict[str, Any] = {}
    for ws in WS_MODES:
        ek_sd2 = _ek("Wait3R_No48", "SD2_StallDiv_Ratchet", ws)
        sh_g_9 = r189._k1_filter_shared_cross_tf(gold_9tf_recs, ek_sd2)
        sh_g_51 = r189._k1_filter_shared_cross_tf(gold_5m1d_recs, ek_sd2)
        port_gold_5m_2d[ws] = r227._simulate_account_portfolio(
            [("Gold", sh_g_9, ek_sd2, 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        port_split_5m_1d[ws] = r227._simulate_account_portfolio(
            [("Gold", sh_g_51, ek_sd2, 1.0, 0), ("TierB", sh_tierb_5m1d, tb_ek, 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )

    # Pre-registered Hypotheses H_WS1 .. H_WS4
    bm_by_id = {s["sample_id"]: s for s in samples_info["benchmarks"]}
    sn_ex = bm_by_id["SN_10m_20261125_1030"]["exits"]
    jm_ex = bm_by_id["JM_5m_20261124_2255"]["exits"]
    s5_ex = bm_by_id["STR-V2-0012/S-0005"]["exits"]
    s584_ex = bm_by_id["STR-V2-0012/S-0584"]["exits"]

    sn_ok = all(sn_ex[_ek("Wait3R_No48", "SD2_StallDiv_Ratchet", ws)]["net_2t_r"] > 3.50 for ws in COND_WS_MODES)
    jm_ok = all(abs(jm_ex[_ek("Wait3R_No48", "SD2_StallDiv_Ratchet", ws)]["net_2t_r"] - jm_ex[_ek("Wait3R_No48", "SD2_StallDiv_Ratchet", "NONE")]["net_2t_r"]) < 1e-6 for ws in COND_WS_MODES)
    s584_ok = all(abs(s584_ex[_ek("Wait3R_No48", "SD2_StallDiv_Ratchet", ws)]["net_2t_r"] - s584_ex[_ek("Wait3R_No48", "SD2_StallDiv_Ratchet", "NONE")]["net_2t_r"]) < 1e-6 for ws in COND_WS_MODES)
    s5_ok = all(abs(s5_ex[_ek("Wait3R_No48", "SD2_StallDiv_Ratchet", ws)]["net_2t_r"] - s5_ex[_ek("Wait3R_No48", "SD2_StallDiv_Ratchet", "NONE")]["net_2t_r"]) < 1e-6 for ws in ("WS2a_MA10Cap_MA35", "WS2b_MA10Cap_Ded10", "WS3_MA10Cap_BreakRatchet"))
    unarmed_ok = all(
        abs(gold_paired[pol][sc][ws]["unarmed_delta_2t_r"]) < 1e-9
        for pol in GOLD_POLICIES for sc, _ in SCOPES for ws in WS_MODES
    )
    h_ws1 = bool(sn_ok and jm_ok and s584_ok and s5_ok and unarmed_ok)

    sd2_none_9s = gold_stream["SD2_StallDiv_Ratchet"]["All_9TF"]["NONE"]["ind"]
    sd2_ws0_9p = gold_paired["SD2_StallDiv_Ratchet"]["All_9TF"]["WS0_CloseUncond"]
    sd2_ws0_9s = gold_stream["SD2_StallDiv_Ratchet"]["All_9TF"]["WS0_CloseUncond"]["ind"]

    passing_ws2 = []
    for ws in COND_WS_MODES:
        p9 = gold_paired["SD2_StallDiv_Ratchet"]["All_9TF"][ws]
        s9 = gold_stream["SD2_StallDiv_Ratchet"]["All_9TF"][ws]["ind"]
        cond = (
            p9["delta_2t_r"] > 0.0
            and p9["top5_ret_pct"] >= 95.0
            and s9["delta_vs_none_2t_r"] > 0.0
            and (s9["eq15_2t_pct"] >= sd2_none_9s["eq15_2t_pct"] or s9["max_dd_2t_r"] < sd2_none_9s["max_dd_2t_r"])
            and s9["h1_sum_2t"] > 0.0
            and s9["h2_sum_2t"] > 0.0
            and p9["delta_ex_best1"] > 0.0
        )
        if cond:
            passing_ws2.append(ws)
    h_ws2 = len(passing_ws2) > 0

    best_cond_ws = max(
        COND_WS_MODES,
        key=lambda ws: (
            gold_stream["SD2_StallDiv_Ratchet"]["All_9TF"][ws]["ind"]["eq15_2t_pct"],
            gold_paired["SD2_StallDiv_Ratchet"]["All_9TF"][ws]["delta_2t_r"],
        ),
    )
    bc_p = gold_paired["SD2_StallDiv_Ratchet"]["All_9TF"][best_cond_ws]
    bc_s = gold_stream["SD2_StallDiv_Ratchet"]["All_9TF"][best_cond_ws]["ind"]
    h_ws3 = bool(
        (bc_p["sum_2t_r"] > sd2_ws0_9p["sum_2t_r"] or bc_p["top5_ret_pct"] > sd2_ws0_9p["top5_ret_pct"])
        and bc_s["eq15_2t_pct"] > sd2_ws0_9s["eq15_2t_pct"]
    )

    pg_none, pg_bc = port_gold_5m_2d["NONE"], port_gold_5m_2d[best_cond_ws]
    ps_none, ps_bc = port_split_5m_1d["NONE"], port_split_5m_1d[best_cond_ws]
    h_ws4 = bool(
        pg_bc["eq15_2t_pct"] >= pg_none["eq15_2t_pct"]
        and pg_bc["net_2t_r"] >= pg_none["net_2t_r"]
        and ps_bc["eq15_2t_pct"] >= ps_none["eq15_2t_pct"]
        and ps_bc["net_2t_r"] >= ps_none["net_2t_r"]
    )

    summary = (
        f"Gold All_9TF SD2_NONE={sd2_none_9s['n']}t/{sd2_none_9s['sum_2t_r']:+.2f}R "
        f"(DD {sd2_none_9s['max_dd_2t_r']:.2f}R, Eq15 {sd2_none_9s['eq15_2t_pct']:+.2f}%); "
        f"WS0_CloseUncond 3A={sd2_ws0_9p['delta_2t_r']:+.2f}R / 3B={sd2_ws0_9s['sum_2t_r']:+.2f}R (Eq15 {sd2_ws0_9s['eq15_2t_pct']:+.2f}%); "
        f"best_cond={best_cond_ws}: 3A={bc_p['delta_2t_r']:+.2f}R (Top5% {bc_p['top5_ret_pct']:.2f}%, Armed {bc_p['armed_n']}/Chg {bc_p['changed_n']}, exBest1 {bc_p['delta_ex_best1']:+.2f}R), "
        f"3B={bc_s['sum_2t_r']:+.2f}R ({bc_s['delta_vs_none_2t_r']:+.2f}R, DD {bc_s['max_dd_2t_r']:.2f}R, Eq15 {bc_s['eq15_2t_pct']:+.2f}%); "
        f"Portfolio Gold_5m_2d Eq15 {pg_none['eq15_2t_pct']:+.2f}%->{pg_bc['eq15_2t_pct']:+.2f}%, "
        f"SplitBook_5m_1d Eq15 {ps_none['eq15_2t_pct']:+.2f}%->{ps_bc['eq15_2t_pct']:+.2f}%."
    )

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "design_start": DESIGN_START,
        "data_cutoff": DATA_CUTOFF,
        "val_look": 0,
        "mt4_look": 0,
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "core_manifest": {
            **build_core_manifest(DATA_CUTOFF),
            "headers": [1, 2, 3, 4, 5, 8, 9, 10, 15, 20, 30, 35, 36, 48, 57, 70, 72, 75, 78, 95.0, 120, 227, 230, 240, 5000, 1000000, 0.5],
        },
        "best_cond_ws": best_cond_ws,
        "passing_ws2": passing_ws2,
        "verdict": {
            "H_WS1": "PASS" if h_ws1 else "FAIL",
            "H_WS2": "PASS" if h_ws2 else "FAIL",
            "H_WS3": "PASS" if h_ws3 else "FAIL",
            "H_WS4": "PASS" if h_ws4 else "FAIL",
            "summary": summary,
        },
        "samples": samples_info,
        "gold_paired": gold_paired,
        "gold_stream": gold_stream,
        "by_tf": by_tf,
        "ref_v2_generality": ref_v2_generality,
        "portfolio": {
            "gold_5m_2d": port_gold_5m_2d,
            "split_5m_1d": port_split_5m_1d,
        },
    }

    res_path = RUN_DIR / "results.json"
    rep_path = RUN_DIR / "report.md"
    man_path = RUN_DIR / "samples_manifest.json"

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    rep_path.write_text(report_md, encoding="utf-8")

    manifest = {
        "run_id": RUN_ID,
        "run_dir": "quant_lib/backtests/2026-11-26_230_evo2_w3_wick_shield_exit_ag_explore",
        "topic": "D-78 Gate 3: Evo2 Wait3R Wick-Spike Chandelier Shield Exit Ablation",
        "formula_entry": "quant_lib/entries/s_curve/scurve_evolved_v2.py + quant_lib/exits/scurve_tier_routed_exit/v2.py",
        "formula_sha12": f"{p0['sha12']['scurve_evolved_v2']}+{p0['sha12']['scurve_tier_routed_exit_v2']}",
        "positive_samples": [s["sample_id"] for s in samples_info["benchmarks"]],
        "negative_samples": [],
        "judgments": [],
        "review_queues": [],
    }
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Completed cleanly in {results['elapsed_sec']}s | report_num_verify={ok_num} -> {rep_path}", flush=True)


if __name__ == "__main__":
    main()
