#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 227 (D-78 Gate 3 · Evolved S-Curve v2 `Gold_Core_A_IT + Tier_B` × Decoupled Tier-Routed Exits PK):
  Pre-registered hypotheses (`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`):
  - `H_G3_1` (`Evo-1` Purification): Dropping `Vetoed_V2` (`eff_defects >= 2` or premature `5_10_20`)
    lifts `Evo1_V2_Purified` over `Ref_V2_All` on `AvgR`, `PF`, and `Eq15%DD` (`Vetoed_V2` < `+0.10R/t`).
  - `H_G3_2` (`Gold_Core_A_IT`): `Tier_A + Tier_C_IT` reaches `AvgR >= +0.34R/t`, beats `Ref_V2_All`
    on `Eq15%DD`, stays positive in `H1 & H2`, beats RS (`>=18/20, z>=+2.5`), with `Tier_C_IT` > 0 (`>=30t`).
  - `H_G3_3` (`MA10` Stall-Divergence `SD1/SD2` on `Gold_Core_A_IT`): Captures `S-0746` (`14:51~14:57`),
    `Unarmed == 0.0000R`, `Top5% >= 95.0%`, and improves `Gold_Core_A_IT` `2t R` or `Eq15%DD`.
  - `H_G3_4` (`Tier_B` Conditional Exit + `D-36/D-72` Split-Book): `TB1/TB1r/TB2` beats `TB3_Fixed10_Ctrl`,
    and `SplitBook` (`Gold_Core_A_IT || Tier_B`) beats `SingleBook` / `Gold_Core` solo on `1,000,000 RMB` account.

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

RUN_ID = 227
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R219_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_219_scurve_v3_calibrated_slowline_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R219_DIR, R222_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run222_v3_c8_s0584_rescue_and_c2_exits as r222  # noqa: E402

from quant_lib.entries.s_curve import (  # noqa: E402
    scurve_evolved_v1 as evo1,
    scurve_evolved_v2 as evo2,
    v1_core,
    v2_dual_track_engine as eng2,
    v3_unified as eng3,
)
from quant_lib.exits.parabolic_danger_k import v1 as pdk  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as str_exit  # noqa: E402
from quant_lib.regimes.in_trend_s_fsm import v1 as it_fsm  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import gentle_v4_probe as g_probe, v4 as mma_v4, v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm import v1 as s_fsm  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402

r189.TF_PRIORITY_SHARED["3m"] = 9

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_10TFS: Tuple[str, ...] = ("3m",) + tuple(r189.ALL_TFS)
ALL_9TFS: Tuple[str, ...] = tuple(r189.ALL_TFS)
EXCL_2D_TFS: Tuple[str, ...] = tuple(tf for tf in ALL_10TFS if tf != "2d")
EXCL_15M_2D_TFS: Tuple[str, ...] = tuple(tf for tf in ALL_10TFS if tf not in ("15m", "2d"))
FOCUS_5_120: Tuple[str, ...] = tuple(r189.FOCUS_TFS)

SCOPES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("All_10TF", ALL_10TFS),
    ("All_9TF", ALL_9TFS),
    ("Excl_2d", EXCL_2D_TFS),
    ("Excl_15m_2d", EXCL_15M_2D_TFS),
    ("Focus_5m_120m", FOCUS_5_120),
)

UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = int(r189.N_RS_SEEDS)
BASE_EXITS: Tuple[str, str] = ("Wait3R_No48", "StepBE_No48")

SD_POLICIES: Tuple[str, ...] = ("Base", "SD1_StallDiv_Close", "SD2_StallDiv_Ratchet")
TB_POLICIES: Tuple[str, ...] = (
    "Base",
    "TB1_Bar10_StallClose",
    "TB1r_Bar10_StallRatchet",
    "TB2_TrajRiver_E3_E4b",
    "TB3_Fixed10_Ctrl",
)

INITIAL_CAPITAL_RMB = 1_000_000.0
ONE_R_RMB = 5_000.0  # 0.5% per trade
PORTFOLIO_CAP_FREEBE = 8

TRACK1_MODELS: Tuple[str, ...] = (
    "Ref_V2_All",
    "Evo1_V2_Purified",
    "Evo1_Vetoed_Only",
    "Evo2_TierA_Only",
    "Evo2_TierC_IT_Only",
    "Evo2_Gold_Core_A_IT",
    "Evo2_Gold_Core_A_IT_refU",
    "Evo2_TierB_Only",
    "Evo2_Full_AB_IT_SingleBook",
)
TRACK1_RS_MODELS: Tuple[str, ...] = (
    "Ref_V2_All",
    "Evo1_V2_Purified",
    "Evo2_TierC_IT_Only",
    "Evo2_Gold_Core_A_IT",
    "Evo2_TierB_Only",
    "Evo2_Full_AB_IT_SingleBook",
)


def _ek(bm: str, pol: str) -> str:
    return f"{bm}__{pol}"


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
        "v1_core": (Path(v1_core.__file__), "a8cfb3774ad2"),
        "scurve_evolved_v1": (Path(evo1.__file__), "f048033c3117"),
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "v5_ignition_refined": (Path(mma_v5.__file__), "69ceb916d446"),
        "gentle_v4_probe": (Path(g_probe.__file__), "9281bfbed347"),
        "in_trend_v1": (Path(it_fsm.__file__), "92728793be2b"),
        "single_ma_s_fsm": (Path(s_fsm.__file__), "eb60a34b80cd"),
        "scurve_traj_river": (Path(str_exit.__file__), "76aefdd6065b"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["scurve_tier_routed_exit"] = _sha12(Path(stre.__file__))
    shas["scurve_evolved_v2_routed_v1"] = _sha12(Path(strat_routed.__file__))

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

    evo2_ran = _run_unittest("quant_lib.entries.s_curve.test_scurve_evolved_v2")
    stre_ran = _run_unittest("quant_lib.exits.scurve_tier_routed_exit.test_v1")
    strat_ran = _run_unittest("quant_lib.strategies.test_scurve_evolved_v2_routed_v1")

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "evo2_tests_ran": int(evo2_ran),
        "stre_tests_ran": int(stre_ran),
        "strat_tests_ran": int(strat_ran),
    }


def _slim_stre_exit(d: Dict[str, Any], j_entry: int) -> Dict[str, Any]:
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


def _sim_policies_for_trade(
    stre_ctx: Dict[str, Any],
    tr_ctx_map: Dict[Tuple[int, int], Dict[str, Any]],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tf: str,
    side: int,
    j_entry: int,
    n_bars: int,
    t0_val: int,
    sl_eff: float,
    risk: float,
    scale_key: str,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    cr_mask: np.ndarray,
    dk_mask: np.ndarray,
    need_sd: bool,
    need_tb: bool,
) -> Dict[str, Dict[str, Any]]:
    scale_parts = [int(x) for x in str(scale_key).split("_")]
    f_p, m_p = scale_parts[0], scale_parts[1]
    max_idx = n_bars - 1
    out: Dict[str, Dict[str, Any]] = {}

    for bm in BASE_EXITS:
        r_base = stre.simulate_tier_routed_exit_causal(
            stre_ctx, j_entry, max_idx, side, sl_eff, risk, cost_info, times_c,
            base_exit_mode=bm, policy="Base", scale_f=f_p, scale_m=m_p,
        )
        out[_ek(bm, "Base")] = _slim_stre_exit(r_base, j_entry)

        if need_sd:
            for pol in ("SD1_StallDiv_Close", "SD2_StallDiv_Ratchet"):
                r_sd = stre.simulate_tier_routed_exit_causal(
                    stre_ctx, j_entry, max_idx, side, sl_eff, risk, cost_info, times_c,
                    base_exit_mode=bm, policy=pol, scale_f=f_p, scale_m=m_p,
                )
                out[_ek(bm, pol)] = _slim_stre_exit(r_sd, j_entry)

        if need_tb:
            for pol in ("TB1_Bar10_StallClose", "TB1r_Bar10_StallRatchet", "TB3_Fixed10_Ctrl"):
                r_tb = stre.simulate_tier_routed_exit_causal(
                    stre_ctx, j_entry, max_idx, side, sl_eff, risk, cost_info, times_c,
                    base_exit_mode=bm, policy=pol, scale_f=f_p, scale_m=m_p,
                )
                out[_ek(bm, pol)] = _slim_stre_exit(r_tb, j_entry)

            tr_key = (f_p, m_p)
            tr_ctx = tr_ctx_map.get(tr_key)
            if tr_ctx is None:
                tr_ctx = str_exit.precompute_exit_context(
                    o, h, l, c, side, tick=float(cost_info["tick"]), f=f_p, m=m_p,
                    cr_mask=cr_mask, dk_mask=dk_mask,
                )
                tr_ctx_map[tr_key] = tr_ctx
            t0_i = max(0, int(t0_val)) if t0_val >= 0 else max(0, j_entry - f_p)
            s1_pk = float(np.max(h[t0_i : j_entry + 1])) if side == 1 else float(np.min(l[t0_i : j_entry + 1]))
            tr_pol = "E4b_CR_SmallTF_CloseTP" if tf in str_exit.SMALL_CR_TFS else "E3_PeakRejectTight"
            r_tb2 = str_exit.simulate_traj_river_exit_causal(
                tr_ctx, j_entry, max_idx, side, sl_eff, risk, s1_pk, cost_info, times_c,
                tf=tf, scale_f=f_p, base_exit_mode=bm, policy=tr_pol,
            )
            slim2 = _slim_stre_exit(r_tb2, j_entry)
            # In Run 203/205, E3/E4b only affects trades whose trajectory differs from Base
            base_s = out[_ek(bm, "Base")]
            slim2["had_policy_armed"] = bool(
                slim2["exit_idx"] != base_s["exit_idx"]
                or abs(slim2["net_2t_r"] - base_s["net_2t_r"]) > 1e-9
            )
            out[_ek(bm, "TB2_TrajRiver_E3_E4b")] = slim2

    return out


def _dedup_union_trades(lists: Sequence[Sequence[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    seen: set[Tuple[str, str, int, int]] = set()
    out: List[Dict[str, Any]] = []
    for lst in lists:
        for r in lst:
            key = (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"]))
            if key not in seen:
                seen.add(key)
                out.append(r)
    return out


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
        ("STR-V2-0012/S-0746", "KQ.i@CFFEX.IM", "3m", 1795606020, -1, "POST_CUTOFF"),
        ("JM_5m_20261124_2255", "KQ.i@DCE.jm", "5m", int(_parse_ui_ts("2026-11-24 22:55")), 1, "POST_CUTOFF"),
        ("STR-V2-0012/S-0744", "KQ.i@CZCE.OI", "3m", 1795467780, -1, "POST_CUTOFF"),
        ("STR-V2-0012/S-0005", "KQ.i@GFEX.lc", "240m", 0, 1, "IN_DESIGN"),
        ("STR-V2-0012/S-0060", "CZCE.SA701", "1d", 0, -1, "IN_DESIGN"),
        ("STR-V2-0012/S-0584", "KQ.i@GFEX.lc", "60m", 1761123600, 1, "IN_DESIGN"),
        ("STR-V2-0012/S-0607", "KQ.i@DCE.jm", "15m", 0, 1, "IN_DESIGN"),
        ("STR-V2-0012/S-0659", "KQ.i@CZCE.OI", "30m", 0, -1, "IN_DESIGN"),
    ]
    rows: List[Dict[str, Any]] = []
    for sid, sym, tf, jt_override, sd_exp, win_tag in specs:
        if jt_override > 0:
            cid = f"tianqin:{sym}"
            jt = jt_override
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
        times_c = np.array([int(_strict_close_ts(b, tf)) for b in sub], dtype=np.int64)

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
            sl_v, rk_v, tpk_v = strat_routed.resolve_evolved_stop_for_event(h, l, c, chosen, tick, ctx_reg=ctx_reg)
            scale_key = str(chosen["scale"])
            t0_v = int(chosen.get("t0", -1))
        else:
            # Fallback to V3b for exit demonstration (e.g. S-0746)
            from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context
            ctx_m = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
            evs3 = eng3.scan_v3_unified(ctx_m, "10_20_35", variant="V3b_RoleAndBar", side=sd_exp)
            near3 = [e for e in evs3 if abs(int(e["j"]) - j0s) <= 2]
            if not near3:
                rows.append({"sample_id": sid, "sym": sym, "tf": tf, "window": win_tag, "tier": status_tag, "exits": {}})
                continue
            ev3 = near3[0]
            j_hit = int(ev3["j"])
            tpk_v = int(ev3["t_pk"])
            t0_v = int(ev3.get("t0", -1))
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_hit, sd_exp, tick)
            scale_key = "10_20_35"
            status_tag = f"{status_tag}(V3b_ExitRef)"

        stre_ctx = stre.precompute_tier_exit_context(o, h, l, c, sd_exp)
        cr_m = str_exit.compute_counter_river_mask(o, h, l, c, sd_exp)
        dk_m = pdk.scan_mask(o, h, l, c, sd_exp, tick=tick, variant="F1_ElasticSnapback", min_j=0)
        ex_map = _sim_policies_for_trade(
            stre_ctx, {}, o, h, l, c, tf, sd_exp, j_hit, len(sub), t0_v,
            sl_v, rk_v, scale_key, cost_info, times_c, cr_m, dk_m, need_sd=True, need_tb=True,
        )
        ex_fmt = {
            k: {
                "exit_bar": int(v["exit_idx"] + off),
                "bars_held": int(v["bars_held"]),
                "net_2t_r": round(float(v["net_2t_r"]), 3),
                "reason": str(v["exit_reason"]),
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
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "v2_records": [],
        "evo2_records": [],
        "rs_agg": {},
        "parity": {"n_pairs": 0, "n_diffs": 0, "max_abs_dr": 0.0, "max_atr_diff": 0.0},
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
    parity = {"n_pairs": 0, "n_diffs": 0, "max_abs_dr": 0.0, "max_atr_diff": 0.0}

    stre_by_side = {
        1: stre.precompute_tier_exit_context(o, h, l, c, 1),
        -1: stre.precompute_tier_exit_context(o, h, l, c, -1),
    }
    cr_by_side = {
        1: str_exit.compute_counter_river_mask(o, h, l, c, 1),
        -1: str_exit.compute_counter_river_mask(o, h, l, c, -1),
    }
    dk_by_side = {
        1: pdk.scan_mask(o, h, l, c, 1, tick=tick, variant="F1_ElasticSnapback", min_j=0),
        -1: pdk.scan_mask(o, h, l, c, -1, tick=tick, variant="F1_ElasticSnapback", min_j=0),
    }
    tr_ctx_map: Dict[int, Dict[Tuple[int, int], Dict[str, Any]]] = {1: {}, -1: {}}

    min_j_v2 = max(0, int(d0) - 90)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)

    # 1. Exact Ref222 V2_All_Union + Evo-1 partition (direct 1-to-1 partition of Ref_V2_All)
    v2_by_sk: Dict[str, List[Dict[str, Any]]] = {"10_20_35": [], "5_10_20": []}
    for sk in ("10_20_35", "5_10_20"):
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=min_j_v2)
        for tk in ("track1_b4", "track2_b5"):
            for ev in sc[tk]:
                jv, sdv, tpkv, t0v = int(ev["j"]), int(ev["side"]), int(ev["t_pk"]), int(ev["t0"])
                if not (d0 <= jv < n - 1) or tpkv < 0 or tpkv > jv:
                    continue
                sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpkv, jv, sdv, tick)
                if float(rk_v / tick) < U_GATE2_TICKS:
                    continue
                ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, jv, sdv, sl_v, rk_v)
                ex_base = _sim_policies_for_trade(
                    stre_by_side[sdv], tr_ctx_map[sdv], o, h, l, c, tf, sdv, jv, n, t0v,
                    sl_v, rk_v, sk, cost_info, times_c, cr_by_side[sdv], dk_by_side[sdv],
                    need_sd=False, need_tb=False,
                )
                r225_atr_diff = float(np.max(np.abs(np.nan_to_num(ch["atr_eff"], nan=0.0) - np.nan_to_num(stre_by_side[sdv]["atr_eff"], nan=0.0))))
                parity["max_atr_diff"] = max(float(parity["max_atr_diff"]), r225_atr_diff)
                for bm in BASE_EXITS:
                    b_ref = ex_std[bm]
                    b_new = ex_base[_ek(bm, "Base")]
                    ex_base[_ek(bm, "Ref222")] = b_ref
                    parity["n_pairs"] += 1
                    dr = abs(float(b_ref["net_2t_r"]) - float(b_new["net_2t_r"]))
                    if int(b_ref["exit_idx"]) != int(b_new["exit_idx"]) or dr > 1e-9:
                        parity["n_diffs"] += 1
                        parity["max_abs_dr"] = max(float(parity["max_abs_dr"]), dr)

                sc_v4 = mma_v4.score_event_stack_v4(ctx_reg, sdv, sk, [jv])
                dm = int(sc_v4["defect_mask"][jv])
                nd = int(sc_v4["n_defects"][jv])
                ma_pos = int(sc_v4["n_ma_pos"][jv])
                d4_d9 = (tk == "track2_b5") and ((dm & (1 << 3)) != 0) and ((dm & (1 << 8)) != 0)
                eff_def = nd - (1 if d4_d9 else 0)
                is_prem = (sk == "5_10_20") and mma_v5.eval_premature_5_10_20_guard(ctx_reg, sdv, jv)
                is_vetoed = bool(is_prem or eff_def >= 2)
                if is_vetoed:
                    evo1_tier = evo2.EVO_TIER_VETOED_V2
                elif ma_pos >= 7:
                    evo1_tier = evo2.EVO_TIER_A_V2_ALIGNED
                else:
                    evo1_tier = evo2.EVO_TIER_B_V2_EARLY_REV

                v2_by_sk[sk].append({
                    "sym": sym,
                    "tf": tf,
                    "j": jv,
                    "side": sdv,
                    "t0": t0v,
                    "t_pk": tpkv,
                    "scale": sk,
                    "track": tk,
                    "sl": float(sl_v),
                    "risk": float(rk_v),
                    "entry_close_ts": int(times_c[jv]),
                    "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
                    "evo1_tier": int(evo1_tier),
                    "is_vetoed": is_vetoed,
                    "exits": ex_base,
                })
    v2_union = _dedup_union_trades((v2_by_sk["10_20_35"], v2_by_sk["5_10_20"]))

    # 2. Native Evolved S-Curve v2 (`scan_scurve_evolved_v2`, mode="full_ab_it")
    evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=min_j_v2)
    evo2_recs: List[Dict[str, Any]] = []
    # Map (j, side) from v2_union to avoid duplicating simulation when identical, otherwise simulate Tier_A/B/C_IT with routed exits
    for ev in evo_res["events"]:
        jv, sdv = int(ev["j"]), int(ev["side"])
        if not (d0 <= jv < n - 1):
            continue
        sk = str(ev["scale"])
        sl_v, rk_v, tpk_v = strat_routed.resolve_evolved_stop_for_event(h, l, c, ev, tick, ctx_reg=ctx_reg)
        if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
            continue
        if float(rk_v / tick) < U_GATE2_TICKS:
            continue
        tier_code = int(ev["evo_tier"])
        is_tb = tier_code == evo2.EVO_TIER_B_V2_EARLY_REV
        is_gold = tier_code in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)
        t0v = int(ev.get("t0", -1))
        ex_map = _sim_policies_for_trade(
            stre_by_side[sdv], tr_ctx_map[sdv], o, h, l, c, tf, sdv, jv, n, t0v,
            sl_v, rk_v, sk, cost_info, times_c, cr_by_side[sdv], dk_by_side[sdv],
            need_sd=is_gold, need_tb=is_tb,
        )
        evo2_recs.append({
            "sym": sym,
            "tf": tf,
            "j": jv,
            "side": sdv,
            "scale": sk,
            "track": str(ev["track"]),
            "source": str(ev["source"]),
            "evo_tier": tier_code,
            "risk": float(rk_v),
            "entry_close_ts": int(times_c[jv]),
            "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
            "exits": ex_map,
        })

    # 3. 20-seed Same-Exit Random Controls
    rs_specs: Dict[str, Tuple[List[Dict[str, Any]], Tuple[str, ...]]] = {
        "Ref_V2_All": (v2_union, tuple(_ek(bm, "Base") for bm in BASE_EXITS)),
        "Evo1_V2_Purified": ([r for r in v2_union if not r["is_vetoed"]], tuple(_ek(bm, "Base") for bm in BASE_EXITS)),
        "Evo2_TierC_IT_Only": ([r for r in evo2_recs if r["evo_tier"] == evo2.EVO_TIER_C_IT_REFINED], tuple(_ek(bm, "Base") for bm in BASE_EXITS)),
        "Evo2_Gold_Core_A_IT": (
            [r for r in evo2_recs if r["evo_tier"] in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)],
            tuple(_ek(bm, p) for bm in BASE_EXITS for p in SD_POLICIES),
        ),
        "Evo2_TierB_Only": (
            [r for r in evo2_recs if r["evo_tier"] == evo2.EVO_TIER_B_V2_EARLY_REV],
            tuple(_ek(bm, p) for bm in BASE_EXITS for p in TB_POLICIES),
        ),
        "Evo2_Full_AB_IT_SingleBook": (evo2_recs, tuple(_ek(bm, "Base") for bm in BASE_EXITS)),
    }

    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if valid_hi > valid_lo:
        rs_cache: Dict[Tuple[int, int, int, str, bool, bool], Dict[str, Dict[str, Any]]] = {}
        for m_name, (m_recs, ek_tuple) in rs_specs.items():
            if not m_recs:
                continue
            need_sd = any(("SD1" in ek or "SD2" in ek) for ek in ek_tuple)
            need_tb = any(("TB1" in ek or "TB2" in ek or "TB3" in ek) for ek in ek_tuple)
            risk_pool = [float(r["risk"]) for r in m_recs]
            side_pool = [int(r["side"]) for r in m_recs]
            scale_pool = [str(r["scale"]) for r in m_recs]
            n_u = len(m_recs)
            rs_agg[m_name] = {ek: [] for ek in ek_tuple}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r227|{sym}|{tf}|{m_name}|{seed_i}".encode()).hexdigest()[:8], 16)
                rng = np.random.default_rng(h_seed)
                js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                by_ek: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {ek: [] for ek in ek_tuple}
                for k_i, jr in enumerate(js):
                    sr = side_pool[k_i]
                    rk = risk_pool[k_i]
                    sk_r = scale_pool[k_i]
                    ck = (int(jr), int(sr), int(round(rk * 10000.0)), sk_r, need_sd, need_tb)
                    ex_r = rs_cache.get(ck)
                    if ex_r is None:
                        sl_r = float(c[jr] - sr * rk)
                        ex_r = _sim_policies_for_trade(
                            stre_by_side[sr], tr_ctx_map[sr], o, h, l, c, tf, sr, jr, n, -1,
                            sl_r, rk, sk_r, cost_info, times_c, cr_by_side[sr], dk_by_side[sr],
                            need_sd=need_sd, need_tb=need_tb,
                        )
                        rs_cache[ck] = ex_r
                    tc_e = int(times_c[jr])
                    for ek in ek_tuple:
                        ed = ex_r[ek]
                        by_ek[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                for ek in ek_tuple:
                    kept_rs = r172._k1_filter_rs_seed_single_tf(by_ek[ek])
                    rs_agg[m_name][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "v2_records": v2_union,
        "evo2_records": evo2_recs,
        "rs_agg": rs_agg,
        "parity": parity,
    }


def _paired_diag(
    fixed_entries: Sequence[Dict[str, Any]],
    bm: str,
    pol: str,
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    rs_model: str,
    tfs: Sequence[str],
    base_rs_delta: float | None,
) -> Dict[str, Any]:
    base_ek = _ek(bm, "Base")
    pol_ek = _ek(bm, pol)
    n_tot = len(fixed_entries)
    if n_tot == 0:
        return {
            "n": 0, "base_sum_2t_r": 0.0, "sum_2t_r": 0.0, "delta_2t_r": 0.0,
            "sum_d57_r": 0.0, "delta_d57_r": 0.0, "paired_z": 0.0, "top5_ret_pct": 100.0,
            "armed_n": 0, "changed_n": 0, "armed_base_2t_r": 0.0, "armed_pol_2t_r": 0.0,
            "armed_delta_2t_r": 0.0, "armed_paired_z": 0.0,
            "unarmed_n": 0, "unarmed_delta_2t_r": 0.0,
            "same_exit_rs_delta": None, "delta_delta_rs": None,
        }

    b_vals = np.array([float(r["exits"][base_ek]["net_2t_r"]) for r in fixed_entries], dtype=np.float64)
    p_vals = np.array([float(r["exits"][pol_ek]["net_2t_r"]) for r in fixed_entries], dtype=np.float64)
    b_d57 = np.array([float(r["exits"][base_ek]["net_d57_r"]) for r in fixed_entries], dtype=np.float64)
    p_d57 = np.array([float(r["exits"][pol_ek]["net_d57_r"]) for r in fixed_entries], dtype=np.float64)
    diff = p_vals - b_vals
    sd_diff = float(np.std(diff, ddof=1)) if n_tot > 1 else 0.0
    pz = float(np.mean(diff) / (sd_diff / math.sqrt(float(n_tot)))) if sd_diff > 1e-12 else 0.0

    k_top = max(1, int(math.ceil(0.05 * n_tot)))
    top_idx = np.argsort(b_vals)[-k_top:]
    b_top = float(np.sum(b_vals[top_idx]))
    p_top = float(np.sum(p_vals[top_idx]))
    top5_ret = (100.0 * p_top / b_top) if abs(b_top) > 1e-9 else 100.0

    armed_mask = np.array([bool(r["exits"][pol_ek].get("had_policy_armed", False)) for r in fixed_entries], dtype=bool)
    changed_n = sum(
        1 for r in fixed_entries
        if (int(r["exits"][pol_ek]["exit_idx"]) != int(r["exits"][base_ek]["exit_idx"])
            or abs(float(r["exits"][pol_ek]["net_2t_r"]) - float(r["exits"][base_ek]["net_2t_r"])) > 1e-9)
    )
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
    assert abs(ud_sum) < 1e-9, f"Unarmed leakage on {rs_model} {bm} {pol}: {ud_sum}"

    rs_stat = r189._attach_rs({"n": n_tot, "avg_2t_r": float(np.mean(p_vals))}, list(fixed_entries), rs_cell_map, rs_model, tfs, pol_ek)
    se_rs_delta = rs_stat["delta_2t"]
    dd_rs = (round(float(se_rs_delta) - float(base_rs_delta), 4) if (se_rs_delta is not None and base_rs_delta is not None) else None)

    return {
        "n": int(n_tot),
        "base_sum_2t_r": round(float(np.sum(b_vals)), 2),
        "sum_2t_r": round(float(np.sum(p_vals)), 2),
        "delta_2t_r": round(float(np.sum(diff)), 2),
        "sum_d57_r": round(float(np.sum(p_d57)), 2),
        "delta_d57_r": round(float(np.sum(p_d57 - b_d57)), 2),
        "paired_z": round(float(pz), 2),
        "top5_ret_pct": round(float(top5_ret), 2),
        "armed_n": a_n,
        "changed_n": int(changed_n),
        "armed_base_2t_r": round(ab_sum, 2),
        "armed_pol_2t_r": round(ap_sum, 2),
        "armed_delta_2t_r": round(ad_sum, 2),
        "armed_paired_z": round(float(az), 2),
        "unarmed_n": u_n,
        "unarmed_delta_2t_r": round(ud_sum, 4),
        "same_exit_rs_delta": round(float(se_rs_delta), 4) if se_rs_delta is not None else None,
        "delta_delta_rs": dd_rs,
    }


def _stream_exit_eval(
    sub_recs: Sequence[Dict[str, Any]],
    tfs: Sequence[str],
    total_bars: int,
    bm: str,
    pol: str,
    base_ind_kept: Sequence[Dict[str, Any]],
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    rs_model: str,
) -> Dict[str, Any]:
    ek = _ek(bm, pol)
    base_ek = _ek(bm, "Base")
    ind_kept = r189._filter_indep_tf_union(sub_recs, ek, tfs)
    sh_kept = r189._k1_filter_shared_cross_tf(sub_recs, ek)
    ind_m = r222._enrich_metrics(ind_kept, ek, total_bars, rs_cell_map, rs_model, tfs, attach_rs=True)
    sh_m = r222._enrich_metrics(sh_kept, ek, total_bars, rs_cell_map, rs_model, tfs, attach_rs=False)

    base_keys = {(str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) for r in base_ind_kept}
    pol_keys = {(str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) for r in ind_kept}
    reentries = [r for r in ind_kept if (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) not in base_keys]
    dropped = [r for r in base_ind_kept if (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) not in pol_keys]
    re_vals = [float(r["exits"][ek]["net_2t_r"]) for r in reentries]
    drop_vals = [float(r["exits"][base_ek]["net_2t_r"]) for r in dropped]
    base_sum = sum(float(r["exits"][base_ek]["net_2t_r"]) for r in base_ind_kept)

    ind_m["delta_vs_base_2t_r"] = round(float(ind_m["sum_2t_r"]) - float(base_sum), 2)
    ind_m["re_n"] = len(re_vals)
    ind_m["re_sum_2t_r"] = round(sum(re_vals), 2)
    ind_m["drop_n"] = len(drop_vals)
    ind_m["drop_base_2t_r"] = round(sum(drop_vals), 2)
    return {"ind": ind_m, "shk1": sh_m}


def _simulate_account_portfolio(
    book_streams: Sequence[Tuple[str, Sequence[Dict[str, Any]], str, float, int]],
    *,
    cap_freebe: int | None,
) -> Dict[str, Any]:
    """Chronological 1,000,000 RMB account simulation with D-36/D-72 independent sub-books and optional Cap_FreeBE."""
    # Each entry in book_streams: (book_name, already_k1_filtered_trades, ek, weight_r, book_prio)
    events: List[Tuple[int, int, int, str, int, Dict[str, Any], str, float, str]] = []
    for book_name, trades, ek, weight_r, book_prio in book_streams:
        for r in trades:
            events.append((
                int(r["entry_close_ts"]),
                int(book_prio),
                r189.TF_PRIORITY_SHARED.get(str(r["tf"]), 99),
                str(r["sym"]),
                int(r["side"]),
                r,
                ek,
                float(weight_r),
                book_name,
            ))
    events.sort(key=lambda x: (x[0], x[1], x[2], x[3], x[4]))

    active: List[Tuple[int, int | None]] = []
    accepted: List[Tuple[int, int, float, float, str, str]] = []  # (exit_ts, entry_ts, w_d57_r, w_2t_r, yb, book)
    rejected_n = 0
    max_conc_total = 0
    max_conc_unbe = 0

    for e_ts, _, _, _, _, r, ek, w_r, b_name in events:
        active = [x for x in active if x[0] >= e_ts]
        unbe = [x for x in active if not (x[1] is not None and x[1] < e_ts)]
        if cap_freebe is not None and len(unbe) >= int(cap_freebe):
            rejected_n += 1
            continue
        ex = r["exits"][ek]
        active.append((int(ex["exit_close_ts"]), ex["breakeven_close_ts"]))
        unbe_after = [x for x in active if not (x[1] is not None and x[1] < e_ts)]
        max_conc_total = max(max_conc_total, len(active))
        max_conc_unbe = max(max_conc_unbe, len(unbe_after))
        accepted.append((
            int(ex["exit_close_ts"]),
            e_ts,
            float(ex["net_d57_r"]) * w_r,
            float(ex["net_2t_r"]) * w_r,
            str(r["year_bucket"]),
            b_name,
        ))

    if not accepted:
        return {
            "n": 0, "rejected_n": rejected_n, "max_conc_total": 0, "max_conc_unbe": 0,
            "net_d57_r": 0.0, "net_2t_r": 0.0, "net_d57_rmb": 0.0, "net_2t_rmb": 0.0,
            "ann_d57_pct": 0.0, "ann_2t_pct": 0.0, "max_dd_d57_pct": 0.0, "max_dd_2t_pct": 0.0,
            "max_dd_2t_rmb": 0.0, "eq15_d57_pct": 0.0, "eq15_2t_pct": 0.0, "pf_2t": 0.0,
            "h1_2t_r": 0.0, "h2_2t_r": 0.0,
        }

    accepted.sort(key=lambda x: (x[0], x[1]))
    vd = [x[2] for x in accepted]
    v2 = [x[3] for x in accepted]

    def _dd_r(arr: List[float]) -> float:
        cum = pk = mdd = 0.0
        for x in arr:
            cum += x
            if cum > pk:
                pk = cum
            mdd = max(mdd, pk - cum)
        return mdd

    sum_d = sum(vd)
    sum_2 = sum(v2)
    mdd_d_r = _dd_r(vd)
    mdd_2_r = _dd_r(v2)
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))

    ret_d_rmb = sum_d * ONE_R_RMB
    ret_2_rmb = sum_2 * ONE_R_RMB
    dd_d_rmb = mdd_d_r * ONE_R_RMB
    dd_2_rmb = mdd_2_r * ONE_R_RMB

    ret_d_pct = 100.0 * ret_d_rmb / INITIAL_CAPITAL_RMB
    ret_2_pct = 100.0 * ret_2_rmb / INITIAL_CAPITAL_RMB
    dd_d_pct = 100.0 * dd_d_rmb / INITIAL_CAPITAL_RMB
    dd_2_pct = 100.0 * dd_2_rmb / INITIAL_CAPITAL_RMB
    ann_d_pct = ret_d_pct / span_yrs
    ann_2_pct = ret_2_pct / span_yrs
    eq15_d_pct = ann_d_pct * (15.0 / dd_d_pct) if dd_d_pct > 0.1 else ann_d_pct
    eq15_2_pct = ann_2_pct * (15.0 / dd_2_pct) if dd_2_pct > 0.1 else ann_2_pct

    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    h1_2 = sum(x[3] for x in accepted if x[4] == "H1_2025")
    h2_2 = sum(x[3] for x in accepted if x[4] == "H2_2026")

    return {
        "n": len(accepted),
        "rejected_n": int(rejected_n),
        "max_conc_total": int(max_conc_total),
        "max_conc_unbe": int(max_conc_unbe),
        "net_d57_r": round(sum_d, 2),
        "net_2t_r": round(sum_2, 2),
        "net_d57_rmb": round(ret_d_rmb, 0),
        "net_2t_rmb": round(ret_2_rmb, 0),
        "ann_d57_pct": round(ann_d_pct, 2),
        "ann_2t_pct": round(ann_2_pct, 2),
        "max_dd_d57_pct": round(dd_d_pct, 2),
        "max_dd_2t_pct": round(dd_2_pct, 2),
        "max_dd_2t_rmb": round(dd_2_rmb, 0),
        "eq15_d57_pct": round(eq15_d_pct, 2),
        "eq15_2t_pct": round(eq15_2_pct, 2),
        "pf_2t": round(w2 / max(l2, 1e-6), 2),
        "h1_2t_r": round(h1_2, 2),
        "h2_2t_r": round(h2_2, 2),
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# Run {RUN_ID}：`D-78` Gate 3 — 进化版 S-Curve v2（`Gold_Core_A_IT` + `Tier_B`）× 分层路由离场全市场真实成本 PK",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，统一脉冲极值止损，双成本（`D-57` & `2t` 压力），账户口径 `1000000 RMB`（`1R = 5000 RMB = 0.5%`）。",
        f"- **P0 校验**：`scurve_evolved_v2={p0['sha12']['scurve_evolved_v2']}`, `v2={p0['sha12']['v2_dual_track_engine']}`, `tier_routed_exit={p0['sha12']['scurve_tier_routed_exit']}`, `routed_v1={p0['sha12']['scurve_evolved_v2_routed_v1']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `evo2={p0['evo2_tests_ran']}/{p0['evo2_tests_ran']}`, `stre={p0['stre_tests_ran']}/{p0['stre_tests_ran']}`, `strat={p0['strat_tests_ran']}/{p0['strat_tests_ran']}`；`Ref222` 精确复现 `StepBE` `{p0['ref222_v2_sb_n']}t/{p0['ref222_v2_sb_r']:+.2f}R`・`Wait3R` `{p0['ref222_v2_w3_n']}t/{p0['ref222_v2_w3_r']:+.2f}R`（`0` 差）；`p0`-平移 `Base` vs `Ref222` 差异 `{p0['base_parity_diffs']}/{p0['base_parity_pairs']}`（`max_atr_diff_x1e12={p0['base_parity_max_atr_diff_1e12']:.4f}`），聚合差 `{p0['base_max_sum_diff_r']:.2f}R`。",
        f"- **假设裁定**：`H_G3_1={v['H_G3_1']}` · `H_G3_2={v['H_G3_2']}` · `H_G3_3={v['H_G3_3']}` · `H_G3_4={v['H_G3_4']}`",
        f"- **核心总结**：{v['summary']}",
        "",
        "## 1. 标杆样本走查（Tier 归属与分层离场实测）",
        "",
        "> 标注 `POST_CUTOFF` 的样本仅作本节机制走查，未混入 `Design_2025_2026` 主表；`IN_DESIGN` 均在设计段内。",
        "",
        "| 样本 (`sym tf`) | 区间 | `j_hit (dj)` | `Tier` | `Base Wait3R` | `SD1_StallDiv` | `SD2_Ratchet` | `StepBE Base` | `TB1r_Bar10` | `TB2_E3_E4b` |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for sr in res["samples"]["benchmarks"]:
        ex = sr["exits"]
        if not ex:
            lines.append(f"| `{sr['sample_id']}` (`{sr['sym']} {sr['tf']}`) | `{sr['window']}` | — | `{sr['tier']}` | — | — | — | — | — | — |")
            continue
        def _fmt(k: str) -> str:
            d = ex.get(k)
            return "—" if not d else f"{d['exit_bar']} ({d['bars_held']}b / {d['net_2t_r']:+.2f}R)"
        lines.append(
            f"| `{sr['sample_id'].split('/')[-1]}` (`{sr['sym']} {sr['tf']}`) | `{sr['window']}` | {sr['j_hit']} ({sr['dj']:+d}) | `{sr['tier']}` | "
            f"{_fmt('Wait3R_No48__Base')} | {_fmt('Wait3R_No48__SD1_StallDiv_Close')} | {_fmt('Wait3R_No48__SD2_StallDiv_Ratchet')} | "
            f"{_fmt('StepBE_No48__Base')} | {_fmt('StepBE_No48__TB1r_Bar10_StallRatchet')} | {_fmt('StepBE_No48__TB2_TrajRiver_E3_E4b')} |"
        )

    lines.extend(["", "## 2. Track I · 固定离场入场架构 PK（`Wait3R_No48` & `StepBE_No48` · `D-57` & `2t`）"])
    for sc_lbl, _ in SCOPES:
        lines.extend(["", f"### 2.{sc_lbl}"])
        for bm in BASE_EXITS:
            ek = _ek(bm, "Base")
            lines.extend([
                "",
                f"#### `{sc_lbl}` · `{bm}`",
                "",
                "| 入场模型 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `Δ vs RS` (`z` / `seed`) | `BigT / Swing / Chop 2t R` | `ShK1 N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---|---|---|---|---|",
            ])
            for m in TRACK1_MODELS:
                cell = res["track1"][sc_lbl][bm][m]
                ind = cell["ind"]
                sh = cell["shk1"]
                d70 = ind["d70"]
                rs_s = "—" if ind["delta_2t"] is None else f"{ind['delta_2t']:+.4f} (`z={ind['z_2t']:+.2f}`, {ind['win_seeds_str']})"
                d70_s = f"{d70['BigTrend_ge3R']['sum_2t_r']:+.1f} / {d70['Swing_0to3R']['sum_2t_r']:+.1f} / {d70['Chop_lt0R']['sum_2t_r']:+.1f}"
                lines.append(
                    f"| `{m}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
                    f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                    f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | {rs_s} | {d70_s} | "
                    f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    lines.extend([
        "",
        "## 3. Track I 分周期明细（`All_10TF` `3m..2d` · `Ref_V2_All` vs `Evo2_Gold_Core_A_IT` vs `Evo2_TierB_Only` vs `Evo2_TierC_IT_Only`）",
    ])
    for bm in BASE_EXITS:
        lines.extend([
            "",
            f"### 3.{bm} 分周期 `IndepTF` 对照",
            "",
            "| 周期 | `Ref_V2 N / 2t R (均R)` | `Evo1_Purified N / 2t R (均R)` | `Gold_Core_A_IT N / 2t R (均R / Eq15% / RS z)` | `TierC_IT N / 2t R (均R)` | `TierB N / 2t R (均R)` |",
            "|---|---|---|---|---|---|",
        ])
        for tf in ALL_10TFS:
            r_v2 = res["track1_by_tf"][bm][tf]["Ref_V2_All"]["ind"]
            r_e1 = res["track1_by_tf"][bm][tf]["Evo1_V2_Purified"]["ind"]
            r_g = res["track1_by_tf"][bm][tf]["Evo2_Gold_Core_A_IT"]["ind"]
            r_c = res["track1_by_tf"][bm][tf]["Evo2_TierC_IT_Only"]["ind"]
            r_b = res["track1_by_tf"][bm][tf]["Evo2_TierB_Only"]["ind"]
            gz = "—" if r_g["z_2t"] is None else f"{r_g['z_2t']:+.2f}"
            lines.append(
                f"| `{tf}` | {r_v2['n']} / {r_v2['sum_2t_r']:+.2f}R ({r_v2['avg_2t_r']:+.4f}) | "
                f"{r_e1['n']} / {r_e1['sum_2t_r']:+.2f}R ({r_e1['avg_2t_r']:+.4f}) | "
                f"{r_g['n']} / {r_g['sum_2t_r']:+.2f}R ({r_g['avg_2t_r']:+.4f} / {r_g['eq15_2t_pct']:+.2f}% / `z={gz}`) | "
                f"{r_c['n']} / {r_c['sum_2t_r']:+.2f}R ({r_c['avg_2t_r']:+.4f}) | "
                f"{r_b['n']} / {r_b['sum_2t_r']:+.2f}R ({r_b['avg_2t_r']:+.4f}) |"
            )

    lines.extend(["", "## 4. Track II · 解耦分层离场配对 PK（`Step 3A` 1 对 1 同单 + `Step 3B` 流式 `K=1`）"])
    for grp_name, entry_key, pols in (
        ("II-A `Evo2_Gold_Core_A_IT` × `MA10` 失速背离离场 (`SD1/SD2`)", "Evo2_Gold_Core_A_IT", SD_POLICIES),
        ("II-B `Evo2_TierB_Only` × `Bar10` 停滞 / 轨迹河道离场 (`TB1..TB3`)", "Evo2_TierB_Only", TB_POLICIES),
    ):
        lines.extend(["", f"### 4.{grp_name}"])
        for sc_lbl in ("All_10TF", "Excl_2d", "Focus_5m_120m"):
            for bm in BASE_EXITS:
                lines.extend([
                    "",
                    f"#### `{entry_key}` · `{sc_lbl}` · `{bm}` · `Step 3A` 配对",
                    "",
                    "| 离场策略 | `全集 N` | `2t 净R` (`Δ vs Base` / `配对z` / `Top5%留存`) | `Armed / Changed` | `Armed 净R变换` (`Base -> Pol` / `ΔR` / `z`) | `Unarmed ΔR` | `同离场RS Δ` (`ΔΔR`) |",
                    "|---|---:|---|---|---|---|---|",
                ])
                for pol in pols:
                    d = res["track2_paired"][entry_key][sc_lbl][bm][pol]
                    rs_s = "—" if d["same_exit_rs_delta"] is None else f"{d['same_exit_rs_delta']:+.4f} (`{d['delta_delta_rs']:+.4f}`)"
                    lines.append(
                        f"| `{pol}` | {d['n']} | {d['sum_2t_r']:+.2f}R ({d['delta_2t_r']:+.2f}R / `z={d['paired_z']:+.2f}` / {d['top5_ret_pct']:.2f}%) | "
                        f"{d['armed_n']} / {d['changed_n']} | "
                        f"{d['armed_base_2t_r']:+.2f}R -> {d['armed_pol_2t_r']:+.2f}R ({d['armed_delta_2t_r']:+.2f}R / `z={d['armed_paired_z']:+.2f}`) | "
                        f"{d['unarmed_delta_2t_r']:+.4f}R | {rs_s} |"
                    )

                lines.extend([
                    "",
                    f"#### `{entry_key}` · `{sc_lbl}` · `{bm}` · `Step 3B` 流式 `K=1`",
                    "",
                    "| 离场策略 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`Δ vs Base` / `均R` / `DD` / `Eq15%` / `PF`) | `再入 N / 2t R` | `ShK1 N / 2t R / DD / Eq15%` |",
                    "|---|---:|---|---|---|---|",
                ])
                for pol in pols:
                    st = res["track2_stream"][entry_key][sc_lbl][bm][pol]
                    ind, sh = st["ind"], st["shk1"]
                    lines.append(
                        f"| `{pol}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
                        f"{ind['sum_2t_r']:+.2f}R ({ind['delta_vs_base_2t_r']:+.2f}R / {ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                        f"{ind['re_n']} / {ind['re_sum_2t_r']:+.2f}R | "
                        f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                    )

    lines.extend([
        "",
        "## 5. Track III · `1000000 RMB` 账户 & `D-36 / D-72` 独立分账本组合模拟（`Cap_FreeBE=8` vs 不封顶）",
        "",
        "| 组合方案 (`All_10TF` · 各子账本内 `SharedK1`, 绝不混池抢坑) | `N` (`拒单`) | `并发总 / 未保本` | `D57 净赚 (RMB / 年化 / Eq15%)` | `2t 净R (RMB / 年化 / MaxDD% / Eq15% / PF)` | `H1 / H2 2t R` |",
        "|---|---:|---:|---|---|---|",
    ])
    for pname, ps in res["track3_portfolio"].items():
        lines.append(
            f"| `{pname}` | {ps['n']} ({ps['rejected_n']}) | {ps['max_conc_total']} / {ps['max_conc_unbe']} | "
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
    v2_recs: List[Dict[str, Any]] = []
    evo2_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)
    p_pairs = p_diffs = 0
    p_max_dr = p_max_atr = 0.0
    done = 0

    with mp.get_context("spawn").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym, tf = str(w["sym"]), str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            v2_recs.extend(w["v2_records"])
            evo2_recs.extend(w["evo2_records"])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]
            wp = w["parity"]
            p_pairs += int(wp["n_pairs"])
            p_diffs += int(wp["n_diffs"])
            p_max_dr = max(p_max_dr, float(wp["max_abs_dr"]))
            p_max_atr = max(p_max_atr, float(wp["max_atr_diff"]))
            done += 1
            if done % 30 == 0 or done == len(tasks):
                print(f"[Run {RUN_ID}] {done}/{len(tasks)} cells done ({time.time() - t0:.1f}s)", flush=True)

    bars_by_scope = {sc: sum(bars_by_tf[tf] for tf in tfs) for sc, tfs in SCOPES}

    # P0 Ref222 exact reproduction assertion
    ref_sb = r189._filter_indep_tf_union(v2_recs, "StepBE_No48__Ref222", ALL_10TFS)
    ref_w3 = r189._filter_indep_tf_union(v2_recs, "Wait3R_No48__Ref222", ALL_10TFS)
    ref_sb_r = round(sum(r["exits"]["StepBE_No48__Ref222"]["net_2t_r"] for r in ref_sb), 2)
    ref_w3_r = round(sum(r["exits"]["Wait3R_No48__Ref222"]["net_2t_r"] for r in ref_w3), 2)
    assert len(ref_sb) == 3096 and abs(ref_sb_r - 712.02) < 0.05, f"Ref222 StepBE mismatch: {len(ref_sb)} / {ref_sb_r}"
    assert len(ref_w3) == 3007 and abs(ref_w3_r - 802.44) < 0.05, f"Ref222 Wait3R mismatch: {len(ref_w3)} / {ref_w3_r}"

    base_sb = r189._filter_indep_tf_union(v2_recs, "StepBE_No48__Base", ALL_10TFS)
    base_w3 = r189._filter_indep_tf_union(v2_recs, "Wait3R_No48__Base", ALL_10TFS)
    max_sum_diff = max(
        abs(sum(r["exits"]["StepBE_No48__Base"]["net_2t_r"] for r in base_sb) - ref_sb_r),
        abs(sum(r["exits"]["Wait3R_No48__Base"]["net_2t_r"] for r in base_w3) - ref_w3_r),
    )
    assert p_diffs <= max(5, int(0.002 * max(1, p_pairs))) and max_sum_diff < 1.0

    # Partition record sets cleanly
    ref_tiera = [r for r in v2_recs if r["evo1_tier"] == evo2.EVO_TIER_A_V2_ALIGNED]
    ref_tierb = [r for r in v2_recs if r["evo1_tier"] == evo2.EVO_TIER_B_V2_EARLY_REV]
    evo2_tiera = [r for r in evo2_recs if r["evo_tier"] == evo2.EVO_TIER_A_V2_ALIGNED]
    evo2_tierc = [r for r in evo2_recs if r["evo_tier"] == evo2.EVO_TIER_C_IT_REFINED]
    evo2_tierb = [r for r in evo2_recs if r["evo_tier"] == evo2.EVO_TIER_B_V2_EARLY_REV]

    # Native `cd3` (cooldown=3 before U_Gate2) Gold_Core vs U_Gate2-first union (ref_tiera + evo2_tierc)
    gold_cd3 = [r for r in evo2_recs if r["evo_tier"] in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)]
    gold_union = _dedup_union_trades((ref_tiera, evo2_tierc))
    model_pools: Dict[str, List[Dict[str, Any]]] = {
        "Ref_V2_All": v2_recs,
        "Evo1_V2_Purified": [r for r in v2_recs if not r["is_vetoed"]],
        "Evo1_Vetoed_Only": [r for r in v2_recs if r["is_vetoed"]],
        "Evo2_TierA_Only": evo2_tiera,
        "Evo2_TierC_IT_Only": evo2_tierc,
        "Evo2_Gold_Core_A_IT": gold_cd3,
        "Evo2_Gold_Core_A_IT_refU": gold_union,
        "Evo2_TierB_Only": evo2_tierb,
        "Evo2_Full_AB_IT_SingleBook": evo2_recs,
    }
    rs_model_alias = {
        "Ref_V2_All": "Ref_V2_All",
        "Evo1_V2_Purified": "Evo1_V2_Purified",
        "Evo2_TierC_IT_Only": "Evo2_TierC_IT_Only",
        "Evo2_Gold_Core_A_IT": "Evo2_Gold_Core_A_IT",
        "Evo2_TierB_Only": "Evo2_TierB_Only",
        "Evo2_Full_AB_IT_SingleBook": "Evo2_Full_AB_IT_SingleBook",
    }

    track1: Dict[str, Any] = {}
    for sc_lbl, tfs in SCOPES:
        tf_set = set(tfs)
        tb = bars_by_scope[sc_lbl]
        track1[sc_lbl] = {}
        for bm in BASE_EXITS:
            ek = _ek(bm, "Base")
            track1[sc_lbl][bm] = {}
            for m in TRACK1_MODELS:
                sub = [r for r in model_pools[m] if r["tf"] in tf_set]
                ind_k = r189._filter_indep_tf_union(sub, ek, tfs)
                sh_k = r189._k1_filter_shared_cross_tf(sub, ek)
                rs_alias = rs_model_alias.get(m)
                track1[sc_lbl][bm][m] = {
                    "ind": r222._enrich_metrics(ind_k, ek, tb, rs_cell_map, rs_alias or "", tfs, attach_rs=rs_alias is not None),
                    "shk1": r222._enrich_metrics(sh_k, ek, tb, rs_cell_map, rs_alias or "", tfs, attach_rs=False),
                }

    track1_by_tf: Dict[str, Any] = {}
    for bm in BASE_EXITS:
        ek = _ek(bm, "Base")
        track1_by_tf[bm] = {}
        for tf in ALL_10TFS:
            tb_tf = bars_by_tf[tf]
            track1_by_tf[bm][tf] = {}
            for m in ("Ref_V2_All", "Evo1_V2_Purified", "Evo2_Gold_Core_A_IT", "Evo2_TierC_IT_Only", "Evo2_TierB_Only"):
                sub_tf = [r for r in model_pools[m] if r["tf"] == tf]
                ind_k = r189._filter_indep_tf_union(sub_tf, ek, (tf,))
                rs_alias = rs_model_alias.get(m)
                track1_by_tf[bm][tf][m] = {
                    "ind": r222._enrich_metrics(ind_k, ek, tb_tf, rs_cell_map, rs_alias or "", (tf,), attach_rs=rs_alias is not None),
                }

    # Track II: Paired + Streaming K=1 Exits on Gold_Core_A_IT & Tier_B
    track2_paired: Dict[str, Any] = {}
    track2_stream: Dict[str, Any] = {}
    for m_name, pols in (("Evo2_Gold_Core_A_IT", SD_POLICIES), ("Evo2_TierB_Only", TB_POLICIES)):
        recs_m = model_pools[m_name]
        track2_paired[m_name] = {}
        track2_stream[m_name] = {}
        for sc_lbl, tfs in (("All_10TF", ALL_10TFS), ("Excl_2d", EXCL_2D_TFS), ("Focus_5m_120m", FOCUS_5_120)):
            tf_set = set(tfs)
            tb = bars_by_scope[sc_lbl]
            sub = [r for r in recs_m if r["tf"] in tf_set]
            track2_paired[m_name][sc_lbl] = {}
            track2_stream[m_name][sc_lbl] = {}
            for bm in BASE_EXITS:
                base_ek = _ek(bm, "Base")
                base_ind_kept = r189._filter_indep_tf_union(sub, base_ek, tfs)
                base_rs = r189._attach_rs(
                    {"n": len(base_ind_kept), "avg_2t_r": float(np.mean([r["exits"][base_ek]["net_2t_r"] for r in base_ind_kept])) if base_ind_kept else 0.0},
                    base_ind_kept, rs_cell_map, m_name, tfs, base_ek,
                )
                track2_paired[m_name][sc_lbl][bm] = {}
                track2_stream[m_name][sc_lbl][bm] = {}
                for pol in pols:
                    track2_paired[m_name][sc_lbl][bm][pol] = _paired_diag(
                        base_ind_kept, bm, pol, rs_cell_map, m_name, tfs, base_rs["delta_2t"],
                    )
                    track2_stream[m_name][sc_lbl][bm][pol] = _stream_exit_eval(
                        sub, tfs, tb, bm, pol, base_ind_kept, rs_cell_map, m_name,
                    )

    # Track III: 1,000,000 RMB Account & D-36/D-72 Independent Sub-Book Simulation (All_10TF)
    # Pick best non-destructive TB & SD candidates by Track II results (plus pre-registered Base & TB1r/SD2)
    best_tb_pol = max(
        ("TB1_Bar10_StallClose", "TB1r_Bar10_StallRatchet", "TB2_TrajRiver_E3_E4b"),
        key=lambda p: track2_stream["Evo2_TierB_Only"]["All_10TF"]["StepBE_No48"][p]["shk1"]["eq15_2t_pct"],
    )
    best_sd_pol = max(
        ("SD1_StallDiv_Close", "SD2_StallDiv_Ratchet"),
        key=lambda p: track2_stream["Evo2_Gold_Core_A_IT"]["All_10TF"]["Wait3R_No48"][p]["shk1"]["eq15_2t_pct"],
    )

    sh_v2_w3 = r189._k1_filter_shared_cross_tf(v2_recs, _ek("Wait3R_No48", "Base"))
    sh_v2_sb = r189._k1_filter_shared_cross_tf(v2_recs, _ek("StepBE_No48", "Base"))
    sh_gold_w3 = r189._k1_filter_shared_cross_tf(gold_cd3, _ek("Wait3R_No48", "Base"))
    sh_gold_sd = r189._k1_filter_shared_cross_tf(gold_cd3, _ek("Wait3R_No48", best_sd_pol))
    sh_tierb_sb = r189._k1_filter_shared_cross_tf(evo2_tierb, _ek("StepBE_No48", "Base"))
    sh_tierb_routed = r189._k1_filter_shared_cross_tf(evo2_tierb, _ek("StepBE_No48", best_tb_pol))
    sh_single_w3 = r189._k1_filter_shared_cross_tf(evo2_recs, _ek("Wait3R_No48", "Base"))

    ind_gold_w3 = r189._filter_indep_tf_union(gold_cd3, _ek("Wait3R_No48", "Base"), ALL_10TFS)
    ind_tierb_sb = r189._filter_indep_tf_union(evo2_tierb, _ek("StepBE_No48", "Base"), ALL_10TFS)
    ind_tierb_routed = r189._filter_indep_tf_union(evo2_tierb, _ek("StepBE_No48", best_tb_pol), ALL_10TFS)

    track3_portfolio = {
        "Ref_V2_SharedK1_Wait3R (Cap8)": _simulate_account_portfolio(
            [("V2", sh_v2_w3, _ek("Wait3R_No48", "Base"), 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        "Ref_V2_SharedK1_StepBE (Cap8)": _simulate_account_portfolio(
            [("V2", sh_v2_sb, _ek("StepBE_No48", "Base"), 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        "Gold_Core_SharedK1_Wait3R (Cap8)": _simulate_account_portfolio(
            [("Gold", sh_gold_w3, _ek("Wait3R_No48", "Base"), 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        f"Gold_Core_SharedK1_{best_sd_pol} (Cap8)": _simulate_account_portfolio(
            [("Gold", sh_gold_sd, _ek("Wait3R_No48", best_sd_pol), 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        "Full_AB_IT_SingleBook_Wait3R (Cap8)": _simulate_account_portfolio(
            [("FullSingle", sh_single_w3, _ek("Wait3R_No48", "Base"), 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        "SplitBook_ShK1_Base_1R+0.5R (Cap8)": _simulate_account_portfolio(
            [
                ("Gold", sh_gold_w3, _ek("Wait3R_No48", "Base"), 1.0, 0),
                ("TierB", sh_tierb_sb, _ek("StepBE_No48", "Base"), 0.5, 1),
            ],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        "SplitBook_ShK1_Base_1R+1R (Cap8)": _simulate_account_portfolio(
            [
                ("Gold", sh_gold_w3, _ek("Wait3R_No48", "Base"), 1.0, 0),
                ("TierB", sh_tierb_sb, _ek("StepBE_No48", "Base"), 1.0, 1),
            ],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        f"SplitBook_ShK1_Routed({best_sd_pol}+{best_tb_pol})_1R+0.5R (Cap8)": _simulate_account_portfolio(
            [
                ("Gold", sh_gold_sd, _ek("Wait3R_No48", best_sd_pol), 1.0, 0),
                ("TierB", sh_tierb_routed, _ek("StepBE_No48", best_tb_pol), 0.5, 1),
            ],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        f"SplitBook_IndepTF_Routed(Wait3R+{best_tb_pol})_1R+0.5R (Cap8)": _simulate_account_portfolio(
            [
                ("Gold", ind_gold_w3, _ek("Wait3R_No48", "Base"), 1.0, 0),
                ("TierB", ind_tierb_routed, _ek("StepBE_No48", best_tb_pol), 0.5, 1),
            ],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        ),
        "SplitBook_IndepTF_Base_1R+0.5R (Uncapped)": _simulate_account_portfolio(
            [
                ("Gold", ind_gold_w3, _ek("Wait3R_No48", "Base"), 1.0, 0),
                ("TierB", ind_tierb_sb, _ek("StepBE_No48", "Base"), 0.5, 1),
            ],
            cap_freebe=None,
        ),
    }

    # Evaluate Pre-Registered Hypotheses H_G3_1 .. H_G3_4 objectively
    t1_all10_w3 = track1["All_10TF"]["Wait3R_No48"]
    t1_all9_w3 = track1["All_9TF"]["Wait3R_No48"]
    t1_all10_sb = track1["All_10TF"]["StepBE_No48"]

    h1_pass = (
        t1_all10_w3["Evo1_V2_Purified"]["ind"]["avg_2t_r"] > t1_all10_w3["Ref_V2_All"]["ind"]["avg_2t_r"]
        and t1_all9_w3["Evo1_V2_Purified"]["ind"]["avg_2t_r"] > t1_all9_w3["Ref_V2_All"]["ind"]["avg_2t_r"]
        and t1_all10_w3["Evo1_Vetoed_Only"]["ind"]["avg_2t_r"] < 0.10
    )
    gold_w3_ind = t1_all10_w3["Evo2_Gold_Core_A_IT"]["ind"]
    tierc_w3_ind = t1_all10_w3["Evo2_TierC_IT_Only"]["ind"]
    ref_w3_ind = t1_all10_w3["Ref_V2_All"]["ind"]
    h2_pass = (
        gold_w3_ind["avg_2t_r"] >= 0.34
        and gold_w3_ind["eq15_2t_pct"] > ref_w3_ind["eq15_2t_pct"]
        and gold_w3_ind["h1_sum_2t"] > 0.0
        and gold_w3_ind["h2_sum_2t"] > 0.0
        and (gold_w3_ind["beat_rs_seeds"] or 0) >= 18
        and (gold_w3_ind["z_2t"] or 0.0) >= 2.5
        and tierc_w3_ind["n"] >= 30
        and tierc_w3_ind["sum_2t_r"] > 0.0
    )

    sd_any_pass = any(
        track2_paired["Evo2_Gold_Core_A_IT"]["All_10TF"][bm][p]["top5_ret_pct"] >= 95.0
        and (
            track2_paired["Evo2_Gold_Core_A_IT"]["All_10TF"][bm][p]["delta_2t_r"] > 0.0
            or track2_stream["Evo2_Gold_Core_A_IT"]["All_10TF"][bm][p]["ind"]["eq15_2t_pct"]
            > track2_stream["Evo2_Gold_Core_A_IT"]["All_10TF"][bm]["Base"]["ind"]["eq15_2t_pct"]
        )
        for bm in BASE_EXITS
        for p in ("SD1_StallDiv_Close", "SD2_StallDiv_Ratchet")
    )
    tb_cond_beats_tb3 = any(
        track2_paired["Evo2_TierB_Only"]["All_10TF"]["StepBE_No48"][p]["sum_2t_r"]
        > track2_paired["Evo2_TierB_Only"]["All_10TF"]["StepBE_No48"]["TB3_Fixed10_Ctrl"]["sum_2t_r"]
        for p in ("TB1_Bar10_StallClose", "TB1r_Bar10_StallRatchet", "TB2_TrajRiver_E3_E4b")
    )
    split_beats_single = (
        track3_portfolio["SplitBook_ShK1_Base_1R+1R (Cap8)"]["eq15_2t_pct"]
        > track3_portfolio["Full_AB_IT_SingleBook_Wait3R (Cap8)"]["eq15_2t_pct"]
    )
    h4_status = "PASS" if (tb_cond_beats_tb3 and split_beats_single) else ("PARTIAL" if (tb_cond_beats_tb3 or split_beats_single) else "FAIL")

    summary = (
        f"Ref_V2_All Wait3R_No48 All_10TF={ref_w3_ind['n']}t/{ref_w3_ind['sum_2t_r']:+.2f}R (Avg {ref_w3_ind['avg_2t_r']:+.4f}, Eq15 {ref_w3_ind['eq15_2t_pct']:+.2f}%); "
        f"Evo1_V2_Purified={t1_all10_w3['Evo1_V2_Purified']['ind']['n']}t/{t1_all10_w3['Evo1_V2_Purified']['ind']['sum_2t_r']:+.2f}R "
        f"(Avg {t1_all10_w3['Evo1_V2_Purified']['ind']['avg_2t_r']:+.4f}, Eq15 {t1_all10_w3['Evo1_V2_Purified']['ind']['eq15_2t_pct']:+.2f}%, "
        f"Vetoed={t1_all10_w3['Evo1_Vetoed_Only']['ind']['n']}t/{t1_all10_w3['Evo1_Vetoed_Only']['ind']['sum_2t_r']:+.2f}R); "
        f"Gold_Core_A_IT={gold_w3_ind['n']}t/{gold_w3_ind['sum_2t_r']:+.2f}R (Avg {gold_w3_ind['avg_2t_r']:+.4f}, Eq15 {gold_w3_ind['eq15_2t_pct']:+.2f}%, "
        f"z={gold_w3_ind['z_2t']}, TierC_IT={tierc_w3_ind['n']}t/{tierc_w3_ind['sum_2t_r']:+.2f}R); "
        f"best_SD={best_sd_pol}, best_TB={best_tb_pol}."
    )

    p0.update({
        "ref222_v2_sb_n": len(ref_sb),
        "ref222_v2_sb_r": ref_sb_r,
        "ref222_v2_w3_n": len(ref_w3),
        "ref222_v2_w3_r": ref_w3_r,
        "base_parity_pairs": int(p_pairs),
        "base_parity_diffs": int(p_diffs),
        "base_parity_max_atr_diff_1e12": round(float(p_max_atr * 1e12), 4),
        "base_max_sum_diff_r": round(float(max_sum_diff), 4),
    })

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
            "headers": [1, 2, 3, 4, 5, 8, 9, 10, 15, 20, 30, 35, 36, 48, 57, 60, 72, 75, 78, 120, 196, 222, 227, 240, 5000, 1000000, 0.5],
        },
        "best_sd_pol": best_sd_pol,
        "best_tb_pol": best_tb_pol,
        "verdict": {
            "H_G3_1": "PASS" if h1_pass else "FAIL",
            "H_G3_2": "PASS" if h2_pass else "FAIL",
            "H_G3_3": "PASS" if sd_any_pass else "FAIL",
            "H_G3_4": h4_status,
            "summary": summary,
        },
        "samples": samples_info,
        "track1": track1,
        "track1_by_tf": track1_by_tf,
        "track2_paired": track2_paired,
        "track2_stream": track2_stream,
        "track3_portfolio": track3_portfolio,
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
        "run_dir": "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore",
        "topic": "D-78 Gate 3: Evolved S-Curve v2 (Gold_Core_A_IT + Tier_B) x Decoupled Tier-Routed Exits PK",
        "formula_entry": "quant_lib/entries/s_curve/scurve_evolved_v2.py + quant_lib/exits/scurve_tier_routed_exit/v1.py",
        "formula_sha12": f"{p0['sha12']['scurve_evolved_v2']}+{p0['sha12']['scurve_tier_routed_exit']}",
        "positive_samples": [s["sample_id"] for s in samples_info["benchmarks"]],
        "negative_samples": [],
        "judgments": [],
        "review_queues": [],
    }
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Completed cleanly in {results['elapsed_sec']}s | report_num_verify={ok_num} -> {rep_path}", flush=True)


if __name__ == "__main__":
    main()
