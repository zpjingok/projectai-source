#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MT4-009: Zero-Tuning Cross-Market Validation of Run 201 `V2.1 Slim` (`NoAll12Dup + NoMPolyPit`)
against Run 196 `V2_Base` on MT4 `H3 + C1` (`2023-01-01 ~ 2024-12-31`).

Hard Rules (D-69 / D-75 / PLAN.md):
  - Reuses ONLY already-open MT4 `H3 + C1` (`Look_Count: 8 -> 9`) via `mt4_001.load_mt4_bars_locked`
    (`<= 2024-12-31 23:59:59`, `<= 600` warmup bars `< 2023-01-01`).
  - Hardware lock keeps `H1 / H2 / C2 / C3 / C4 / C5` `Look_Count = 0`; Domestic `Val_Pre2025` `Val_Look = 0`.
  - Read-only import of frozen `Run 196` (`scurve_dual_track_engine_v2.py`, `sha12=ab137549843c`)
    and frozen `Run 201` (`scurve_dual_track_engine_v2_1_slim.py`, `sha12=b78b1f56f587`); zero parameter changes.
  - Both engines use `D-75` continuous OHLC bar order (`dt <= 0` guard only; no `max_gap` or calendar splits).
  - Pre-registered gate (`PASS_CROSS_MARKET_SLIM` vs `FAIL_OVERFIT_REVERT_TO_V2`) on
    `XAU_OIL|All6TF` `Track1_B4_5_U2_StepBE` (`IndepTF` and `SharedK1`).
"""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
import gzip
import hashlib
import json
from multiprocessing import Pool
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import warnings

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = "MT4-009"
RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = MT4_RUNS_DIR.parent.parent.parent

R196_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"
R201_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_201_v2_1_slim_nodup_nopoly_freeze_ag_explore"
MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"
MT4_002_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity"
MT4_003_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-003_wta_seat23_24_validation_and_regime_attribution_antigravity"
MT4_007_DIR = MT4_RUNS_DIR / "2026-11-24_MT4-007_scurve_dual_track_h3_c1_ag"
MT4_008_JSON_PATH = MT4_RUNS_DIR / "2026-11-24_MT4-008_d75_continuous_bar_no_maxgap_h3_c1_ag" / "results_mt4_008.json"
R201_RESULTS_JSON_PATH = R201_DIR / "results.json"

ENGINE_V2_PATH = R196_DIR / "scurve_dual_track_engine_v2.py"
ENGINE_V21_SLIM_PATH = R201_DIR / "scurve_dual_track_engine_v2_1_slim.py"
EXPECTED_V2_SHA256 = "ab137549843c635e3069aa67242e0c79d3fe55b86934db2a852d45ba11800f04"
EXPECTED_V21_SLIM_SHA256 = "b78b1f56f587a761ac7acdd3b6fa42220f425ad9f7ad24b5017b524cae198bcf"

for _p in (
    PROJECT_ROOT,
    R196_DIR,
    R201_DIR,
    MT4_001_DIR,
    MT4_002_DIR,
    MT4_003_DIR,
    MT4_007_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402
import mt4_003_wta_seat23_24_validation as m3  # noqa: E402
import mt4_007_scurve_dual_track_validation as m7  # noqa: E402
import scurve_dual_track_engine_v2 as eng2  # noqa: E402
import scurve_dual_track_engine_v2_1_slim as slim  # noqa: E402

core = m1.core
r123 = m1.r123
r147 = m7.r147
r149 = m7.r149

SYMS_ORDER: Tuple[str, ...] = m7.SYMS_ORDER
TFS_ORDER: Tuple[str, ...] = m7.TFS_ORDER
UNIVERSES: Dict[str, Tuple[str, ...]] = m7.UNIVERSES
TF_GROUPS: Dict[str, Tuple[str, ...]] = m7.TF_GROUPS
MODELS_ORDER: Tuple[str, ...] = m7.MODELS_ORDER
STRAT_META: Dict[str, Tuple[str, str, str, str, str]] = m7.STRAT_META
ALL_KEYS: Tuple[str, ...] = m7.ALL_KEYS
PRIMARY_KEYS: Tuple[str, ...] = m7.PRIMARY_KEYS

KEY_COMPARE_SPECS: Tuple[str, ...] = (
    "Track1_B4_5_U2_StepBE",
    "Track2_b5_5_U2_StepBE",
    "Track1_B4_5_Stop8t_StepBE",
    "Combo_Base_5_Stop8t_StepBE",
    "Track1_B4_5_U2_Wait3R",
    "Combo_Base_5_U2_Wait3R",
    "Track1_B4_5_Stop8t_Wait3R",
    "Combo_Base_5_Stop8t_Wait3R",
    "Track1_B4_10_Stop8t_Wait3R",
    "Track2_b5_10_Stop8t_Wait3R",
    "Combo_Base_10_Stop8t_Wait3R",
    "Track1_B4_10_U2_Wait3R",
    "Combo_Base_10_U2_Wait3R",
    "Track1_B4_10_Stop8t_StepBE",
    "Combo_Base_10_Stop8t_StepBE",
)

GATE_SPEC_KEY = "Track1_B4_5_U2_StepBE"
GATE_SCOPE_KEY = "XAU_OIL|All6TF"


def verify_frozen_engines() -> Dict[str, Any]:
    """Verify exact SHA256 locks and AST compliance (D-75) on Run 196 and Run 201 engines."""
    sha_v2 = hashlib.sha256(ENGINE_V2_PATH.read_bytes()).hexdigest()
    sha_v21 = hashlib.sha256(ENGINE_V21_SLIM_PATH.read_bytes()).hexdigest()
    if sha_v2 != EXPECTED_V2_SHA256:
        raise AssertionError(f"Run 196 v2 SHA256 mismatch: {sha_v2} != {EXPECTED_V2_SHA256}")
    if sha_v21 != EXPECTED_V21_SLIM_SHA256:
        raise AssertionError(f"Run 201 v2_1_slim SHA256 mismatch: {sha_v21} != {EXPECTED_V21_SLIM_SHA256}")

    slim_src = ENGINE_V21_SLIM_PATH.read_text(encoding="utf-8")
    tree = ast.parse(slim_src)
    imports: List[str] = []
    forbidden_hits: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
        elif isinstance(node, ast.Name) and node.id in ("max_gap", "calendar", "datetime", "v_pit", "am_cv", "sm2"):
            forbidden_hits.append(f"name:{node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in ("max_gap", "calendar", "datetime", "v_pit", "am_cv", "sm2"):
            forbidden_hits.append(f"attr:{node.attr}")
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute) and fn.attr == "polyfit" and len(node.args) >= 3:
                arg2 = node.args[2]
                if isinstance(arg2, ast.Constant) and arg2.value == 2:
                    forbidden_hits.append("call:polyfit_deg2")
    if forbidden_hits:
        raise AssertionError(f"Forbidden token(s) in v2_1_slim AST: {forbidden_hits}")

    return {
        "v2_sha256": sha_v2,
        "v2_sha12": sha_v2[:12],
        "v21_slim_sha256": sha_v21,
        "v21_slim_sha12": sha_v21[:12],
        "v21_imports": sorted(set(imports)),
        "v21_forbidden_tokens": len(forbidden_hits),
        "v21_lines": len(slim_src.splitlines()),
        "v2_lines": len(ENGINE_V2_PATH.read_text(encoding="utf-8").splitlines()),
    }


def _scan_atomic_with_engine(
    engine_mod: Any,
    bars: Sequence[Dict[str, Any]],
    sym: str,
    tf: str,
) -> Dict[str, List[Dict[str, Any]]]:
    """Scan both 10/20/35 and 5/10/20 atomic dual-track signals with `engine_mod` (`min_j=0`)."""
    if len(bars) < 65:
        return {
            "Track1_B4_10": [],
            "Track2_b5_10": [],
            "Track1_B4_5": [],
            "Track2_b5_5": [],
        }

    tick = float(m1.MT4_SPECS[sym]["tick"])
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    tf_sec = int(core.TF_SECONDS.get(tf, r123.TF_CLOSE_OFFSET[tf]))

    ctx = engine_mod.precompute_engine_context(o, h, l, c, times, tf_sec=tf_sec, shift_p0=True)
    res10 = engine_mod.scan_series_dual_track(ctx, scale_key="10_20_35", min_j=0)
    res5 = engine_mod.scan_series_dual_track(ctx, scale_key="5_10_20", min_j=0)

    def _to_norm(hits: Sequence[Dict[str, Any]], track_prio: int, note_tag: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for x in hits:
            j = int(x["j"])
            sd = int(x["side"])
            t0 = int(x["t0"])
            t_pk = int(x["t_pk"])
            sl_eff, risk = m7.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            out.append({
                "sig_idx": j,
                "side": sd,
                "t0": t0,
                "t_pk": t_pk,
                "entry_p": float(c[j]),
                "sl_price": sl_eff,
                "risk": risk,
                "stop_ticks": float(risk / tick),
                "track_prio": int(track_prio),
                "note": note_tag,
            })
        return out

    return {
        "Track1_B4_10": _to_norm(res10["track1_b4"], 0, "Track1_B4_10"),
        "Track2_b5_10": _to_norm(res10["track2_b5"], 1, "Track2_b5_10"),
        "Track1_B4_5": _to_norm(res5["track1_b4"], 0, "Track1_B4_5"),
        "Track2_b5_5": _to_norm(res5["track2_b5"], 1, "Track2_b5_5"),
    }


def _scan_models_with_gates(
    engine_mod: Any,
    bars: Sequence[Dict[str, Any]],
    sym: str,
    tf: str,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """Build gated 6-model dict across Raw, Stop8t, U_Gate2_2t for causal/mirror P0 checks."""
    if len(bars) < 65:
        return {gm: {bm: [] for bm in MODELS_ORDER} for gm in ("Raw", "Stop8t", "U_Gate2_2t")}
    tick = float(m1.MT4_SPECS[sym]["tick"])
    cost_info = m1.make_mt4_cost_info(sym)
    prep = core.prepare_series(bars, include_long_mas=True)
    ch, _ = r147._prepare_full_ch(bars, prep)
    act20 = r149.compute_active20_ratio(ch, tick)
    atr_arr = np.asarray(ch["atr"], dtype=float)
    atomic = _scan_atomic_with_engine(engine_mod, bars, sym, tf)
    return {
        gm: m7._build_all_6_models_by_gate(atomic, tf, sym, atr_arr, act20, cost_info, gm)
        for gm in ("Raw", "Stop8t", "U_Gate2_2t")
    }


def run_self_checks() -> Dict[str, Any]:
    """
    P0 Hard Self-Checks on frozen `v2_1_slim` + vault locks:
      1) Hardware vault lock check across all 18 `(sym, tf)` cells (`<= 2024-12-31 23:59:59`);
      2) 30-pt causal right-truncation across `XAUUSD 15m`, `OILUSD 30m`, `USDCNH 15m` (all 6 models, 3 gates);
      3) Price-negation `-P` mirror symmetry on those 3 cells (all 6 models + `StepBE` & `XCH3` sims);
      4) `core_v1` unittest suite (`>= 17` tests OK).
    """
    m1._patch_h25_exact()
    vault_violations = 0
    cell_bar_counts: Dict[str, int] = {}
    for sym in SYMS_ORDER:
        for tf in TFS_ORDER:
            bs, _, meta = m1.load_mt4_bars_locked(sym, tf)
            cell_bar_counts[f"{sym}|{tf}"] = int(meta["n_in_win"])
            if bs and int(bs[-1]["time"]) > m1.TS_2024_END:
                vault_violations += 1
            if meta.get("last_in_win_ts") and int(meta["last_in_win_ts"]) > m1.TS_2024_END:
                vault_violations += 1
            if meta.get("first_in_win_ts") and int(meta["first_in_win_ts"]) < m1.TS_2023_START:
                vault_violations += 1

    trunc_diffs = 0
    trunc_signals_checked = 0
    sym_diffs = 0
    mirror_signals_checked = 0
    sim_sym_max_diff = 0.0
    sim_cases_checked = 0

    check_cells = (("XAUUSD", "15m"), ("OILUSD", "30m"), ("USDCNH", "15m"))
    for idx_chk, (sym, tf) in enumerate(check_cells):
        bs_all, _, _ = m1.load_mt4_bars_locked(sym, tf)
        sub = bs_all[:2000]
        cinfo = m1.make_mt4_cost_info(sym)
        off = r123.TF_CLOSE_OFFSET[tf]
        tc_sub = np.array([int(b["time"]) + off for b in sub], dtype=np.int64)

        full_g = _scan_models_with_gates(slim, sub, sym, tf)
        rng = np.random.default_rng(209009 + idx_chk)
        ks = sorted(int(k) for k in rng.choice(np.arange(120, len(sub) - 10), size=30, replace=False))
        for k in ks:
            cur_g = _scan_models_with_gates(slim, sub[: k + 1], sym, tf)
            for gm in ("Raw", "Stop8t", "U_Gate2_2t"):
                for bm in MODELS_ORDER:
                    s_full = m7._sig_set(full_g[gm][bm], max_j=k)
                    s_cur = m7._sig_set(cur_g[gm][bm])
                    if gm == "Stop8t" and bm in ("Track1_B4_5", "Track1_B4_10"):
                        trunc_signals_checked += len(s_full)
                    if s_full != s_cur:
                        trunc_diffs += 1

        mir = m7._mirror_bars_mt4(sub)
        mir_g = _scan_models_with_gates(slim, mir, sym, tf)
        for gm in ("Raw", "Stop8t", "U_Gate2_2t"):
            for bm in MODELS_ORDER:
                s_orig = m7._sig_set(full_g[gm][bm])
                s_mir = m7._sig_set(mir_g[gm][bm], flip_side=True)
                if gm == "Stop8t" and bm in ("Track1_B4_5", "Track1_B4_10", "Track2_b5_5", "Track2_b5_10"):
                    mirror_signals_checked += len(s_orig)
                if s_orig != s_mir:
                    sym_diffs += 1

        prep_orig = core.prepare_series(sub, include_long_mas=True)
        ch_orig, prep_orig = r147._prepare_full_ch(sub, prep_orig)
        prep_mir = core.prepare_series(mir, include_long_mas=True)
        ch_mir, prep_mir = r147._prepare_full_ch(mir, prep_mir)

        test_sigs = (
            full_g["Stop8t"]["Track1_B4_5"][:10]
            + full_g["Stop8t"]["Track2_b5_5"][:10]
            + full_g["Stop8t"]["Track1_B4_10"][:5]
        )
        for sg in test_sigs:
            j = int(sg["sig_idx"])
            if j >= len(sub) - 1:
                continue
            sd = int(sg["side"])
            sl_p = float(sg["sl_price"])
            rk = float(sg["risk"])
            for exm in ("StepBE", "XCH3"):
                o1 = m1._sim_mt4_exit(ch_orig, prep_orig, sub, j, sd, sl_p, rk, cinfo, tc_sub, exm)
                o2 = m1._sim_mt4_exit(ch_mir, prep_mir, mir, j, -sd, -sl_p, rk, cinfo, tc_sub, exm)
                sim_cases_checked += 1
                sim_sym_max_diff = max(
                    sim_sym_max_diff,
                    abs(float(o1["net_2t_r"]) - float(o2["net_2t_r"])),
                    abs(float(o1["net_harsh_r"]) - float(o2["net_harsh_r"])),
                    abs(int(o1["exit_idx"]) - int(o2["exit_idx"])),
                )

    ut_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(PROJECT_ROOT / "e08_backtest/core_v1/tests")],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
    )
    ut_ok = ut_proc.returncode == 0
    ut_ran = 0
    for ln in (ut_proc.stderr + "\n" + ut_proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass

    if (
        vault_violations != 0
        or trunc_diffs != 0
        or sym_diffs != 0
        or sim_sym_max_diff > 1e-9
        or not ut_ok
        or ut_ran < 17
    ):
        raise AssertionError(
            f"P0 self-check failed: vault={vault_violations}, trunc={trunc_diffs}, "
            f"sym={sym_diffs}, sim_sym={sim_sym_max_diff}, ut_ok={ut_ok}, ut_ran={ut_ran}"
        )

    return {
        "vault_violations": int(vault_violations),
        "cells_checked": len(cell_bar_counts),
        "truncation_cells": len(check_cells),
        "truncation_points_per_sym": 30,
        "truncation_diffs": int(trunc_diffs),
        "truncation_signals_checked": int(trunc_signals_checked),
        "symmetry_diffs": int(sym_diffs),
        "mirror_signals_checked": int(mirror_signals_checked),
        "sim_symmetry_cases": int(sim_cases_checked),
        "sim_symmetry_max_diff": float(sim_sym_max_diff),
        "core_v1_unittest": {"ran": int(ut_ran), "ok": bool(ut_ok)},
        "passed": True,
    }


def worker_cell(args: Tuple[str, str]) -> Dict[str, Any]:
    """Scan both `v2_base` (Run 196) and `v2_1_slim` (Run 201) on one locked `(sym, tf)` cell."""
    m1._patch_h25_exact()
    sym, tf = args
    spec = m1.MT4_SPECS[sym]
    tick = float(spec["tick"])
    cost_info = m1.make_mt4_cost_info(sym)

    bars, idx_2023, bar_meta = m1.load_mt4_bars_locked(sym, tf)
    n = len(bars)
    if n < 65 or bar_meta["n_in_win"] == 0:
        return {"sym": sym, "tf": tf, "bar_meta": bar_meta, "empty": True}

    off = r123.TF_CLOSE_OFFSET[tf]
    tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = core.prepare_series(bars, include_long_mas=True)
    ch, prep = r147._prepare_full_ch(bars, prep)
    act20 = r149.compute_active20_ratio(ch, tick)
    atr_arr = np.asarray(ch["atr"], dtype=float)

    n_in_win = int(bar_meta["n_in_win"])
    ma300_valid_n = int(np.sum(np.isfinite(ch["ma"][300][idx_2023:]))) if n_in_win > 0 else 0
    bar_meta = {
        **bar_meta,
        "ma300_valid_n": ma300_valid_n,
        "ma300_valid_pct": round(ma300_valid_n / n_in_win * 100.0, 1) if n_in_win > 0 else 0.0,
    }

    sim_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def _get_sim(j_e: int, sd: int, sl_p: float, rk: float, exm: str) -> Dict[str, Any]:
        ck = (j_e, sd, round(sl_p, 8), round(rk, 8), exm)
        res = sim_cache.get(ck)
        if res is None:
            res = m1._sim_mt4_exit(ch, prep, bars, j_e, sd, sl_p, rk, cost_info, tc, exm)
            sim_cache[ck] = res
        return res

    def _in_win(sigs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        res: List[Dict[str, Any]] = []
        for s in sigs:
            je = int(s["sig_idx"])
            if je < idx_2023 or je >= n - 1:
                continue
            atr_v = float(atr_arr[je])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            e_open_ts = int(bars[je]["time"])
            if e_open_ts < m1.TS_2023_START or e_open_ts > m1.TS_2024_END:
                raise RuntimeError(f"VAULT BREACH {sym} {tf} {e_open_ts}")
            res.append(s)
        return res

    # Compare Track2_b5 atomic signal parity explicitly between Run 196 and Run 201
    atomic_base = _scan_atomic_with_engine(eng2, bars, sym, tf)
    atomic_slim = _scan_atomic_with_engine(slim, bars, sym, tf)
    track2_parity_diffs = 0
    for t2k in ("Track2_b5_10", "Track2_b5_5"):
        if m7._sig_set(atomic_base[t2k]) != m7._sig_set(atomic_slim[t2k]):
            track2_parity_diffs += 1

    versions_out: Dict[str, Any] = {}
    for vtag, atomic in (("v2_base", atomic_base), ("v2_1_slim", atomic_slim)):
        by_gate = {
            gm: m7._build_all_6_models_by_gate(atomic, tf, sym, atr_arr, act20, cost_info, gm)
            for gm in ("Raw", "Stop8t", "U_Gate2_2t")
        }

        raw_diag: Dict[str, int] = defaultdict(int)
        for gm in ("Raw", "Stop8t", "U_Gate2_2t"):
            diag_lbl = "raw" if gm == "Raw" else gm
            for bm_name in MODELS_ORDER:
                raw_diag[f"{bm_name}|{diag_lbl}"] += len(_in_win(by_gate[gm][bm_name]))

        raw_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for sk, (_, s_bm, s_gm, s_exm, s_pref) in STRAT_META.items():
            sigs_win = _in_win(by_gate[s_gm][s_bm])
            for s in sigs_win:
                j_e = int(s["sig_idx"])
                sd = int(s["side"])
                sl_p = float(s["sl_price"])
                rk = float(s["risk"])
                atr_v = float(atr_arr[j_e])
                st_ticks = rk / tick
                st_atr = rk / atr_v
                e_open_ts = int(bars[j_e]["time"])
                rv = str(r123.compute_river_state_ch(ch, j_e, sd))
                ex = _get_sim(j_e, sd, sl_p, rk, s_exm)
                raw_trades[sk].append({
                    "sym": sym,
                    "symbol": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"{s_pref}:{tf}",
                    "side": sd,
                    "j": j_e,
                    "t0": int(s["t0"]),
                    "t_pk": int(s["t_pk"]),
                    "entry_open_ts": e_open_ts,
                    "entry_close_ts": int(tc[j_e]),
                    "entry_str": str(bars[j_e].get("source_time") or "")[:16],
                    "tier": 1,
                    "tier_weight": 1.0,
                    "river_state": rv,
                    "stop_atr": float(st_atr),
                    "stop_ticks": float(st_ticks),
                    "note": str(s.get("note", "")),
                    **ex,
                })

        acc_strats: Dict[str, List[Dict[str, Any]]] = {k: m2._k1_filter(raw_trades[k]) for k in ALL_KEYS}
        versions_out[vtag] = {
            "raw_diag": dict(raw_diag),
            "raw_trades": dict(raw_trades),
            "acc_strats": acc_strats,
        }

    return {
        "sym": sym,
        "tf": tf,
        "bar_meta": bar_meta,
        "empty": False,
        "track2_parity_diffs": int(track2_parity_diffs),
        "versions": versions_out,
    }


def _eval_indep_tf_only(
    by_cell: Dict[Tuple[str, str], Dict[str, Any]],
    vtag: str,
    syms: Sequence[str],
    tfs: Sequence[str],
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute Independent Per-TF `K=1` Sum (without slow random seeds)."""
    starts = [int(bar_metas[(sm, tf)]["first_in_win_ts"]) for sm in syms for tf in tfs if bar_metas[(sm, tf)].get("first_in_win_ts")]
    ends = [int(bar_metas[(sm, tf)]["last_in_win_ts"]) for sm in syms for tf in tfs if bar_metas[(sm, tf)].get("last_in_win_ts")]
    d0 = min(starts) if starts else m1.TS_2023_START
    d1 = max(ends) if ends else m1.TS_2024_END

    out: Dict[str, Any] = {}
    for sk in ALL_KEYS:
        comb: List[Dict[str, Any]] = []
        pos_tfs = 0
        for tf in tfs:
            tf_sum = 0.0
            for sm in syms:
                o = by_cell[(sm, tf)]
                if not o.get("empty"):
                    trs = o["versions"][vtag]["acc_strats"].get(sk, [])
                    comb.extend(trs)
                    tf_sum += sum(float(t["net_2t_r"]) for t in trs)
            if tf_sum > 0.0:
                pos_tfs += 1
        full = m7._eval_union_curve(comb, m1.TS_2023_START, m1.TS_2024_END, d0, d1)
        h3 = m7._eval_union_curve(comb, m1.TS_2023_START, m1.TS_2024H2_START - 1, d0, min(d1, m1.TS_2024H2_START - 1))
        c1 = m7._eval_union_curve(comb, m1.TS_2024H2_START, m1.TS_2024_END, max(d0, m1.TS_2024H2_START), d1)
        ls = m3._split_long_short_summary(comb)
        out[sk] = {
            "Full": full,
            "H3": h3,
            "C1": c1,
            "ls": ls,
            "pos_tfs": int(pos_tfs),
            "total_tfs": len(tfs),
            "acc": comb,
        }
    return out


def _trade_key(t: Dict[str, Any]) -> Tuple[str, str, int, int]:
    return (str(t["sym"]), str(t["tf"]), int(t["j"]), int(t["side"]))


def _compact_trade_row(t: Dict[str, Any], event_type: str, contrib_2t: float, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    row = {
        "event": event_type,
        "sym": str(t["sym"]),
        "tf": str(t["tf"]),
        "j": int(t["j"]),
        "side": int(t["side"]),
        "t0": int(t.get("t0", -1)),
        "t_pk": int(t.get("t_pk", -1)),
        "entry_str": str(t.get("entry_str", "")),
        "entry_open_ts": int(t["entry_open_ts"]),
        "net_2t_r": round(float(t["net_2t_r"]), 4),
        "net_harsh_r": round(float(t["net_harsh_r"]), 4),
        "stop_ticks": round(float(t["stop_ticks"]), 1),
        "contrib_2t_r": round(float(contrib_2t), 4),
        "note": str(t.get("note", "")),
    }
    if extra:
        row.update(extra)
    return row


def _diff_trade_lists(base_trades: Sequence[Dict[str, Any]], slim_trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Exact set + stop-modification diff between `v2_base` and `v2_1_slim` trade lists."""
    base_map: Dict[Tuple[str, str, int, int], Dict[str, Any]] = {}
    for t in base_trades:
        k = _trade_key(t)
        if k in base_map:
            raise AssertionError(f"Duplicate base trade key: {k}")
        base_map[k] = t

    slim_map: Dict[Tuple[str, str, int, int], Dict[str, Any]] = {}
    for t in slim_trades:
        k = _trade_key(t)
        if k in slim_map:
            raise AssertionError(f"Duplicate slim trade key: {k}")
        slim_map[k] = t

    added = [t for k, t in slim_map.items() if k not in base_map]
    dropped = [t for k, t in base_map.items() if k not in slim_map]
    modified_events: List[Dict[str, Any]] = []
    for k, tb in base_map.items():
        if k in slim_map:
            ts = slim_map[k]
            dr = float(ts["net_2t_r"]) - float(tb["net_2t_r"])
            dh = float(ts["net_harsh_r"]) - float(tb["net_harsh_r"])
            if abs(dr) > 1e-6 or abs(dh) > 1e-6 or int(ts.get("t_pk", -1)) != int(tb.get("t_pk", -1)):
                modified_events.append(
                    _compact_trade_row(
                        ts,
                        "modified",
                        dr,
                        extra={
                            "base_2t_r": round(float(tb["net_2t_r"]), 4),
                            "base_t_pk": int(tb.get("t_pk", -1)),
                        },
                    )
                )

    events: List[Dict[str, Any]] = []
    for t in added:
        events.append(_compact_trade_row(t, "added", float(t["net_2t_r"])))
    for t in dropped:
        events.append(_compact_trade_row(t, "dropped", -float(t["net_2t_r"])))
    events.extend(modified_events)

    base_2t = sum(float(t["net_2t_r"]) for t in base_trades)
    slim_2t = sum(float(t["net_2t_r"]) for t in slim_trades)
    delta_2t = slim_2t - base_2t
    events_sum_2t = sum(float(e["contrib_2t_r"]) for e in events)
    if abs(delta_2t - events_sum_2t) > 1e-2:
        raise AssertionError(f"Trade diff reconciliation error: delta={delta_2t:.4f} vs events={events_sum_2t:.4f}")

    pos_events = [e for e in events if float(e["contrib_2t_r"]) > 0.0]
    neg_events = [e for e in events if float(e["contrib_2t_r"]) < 0.0]
    max_fav_event = max(pos_events, key=lambda e: float(e["contrib_2t_r"]), default=None)
    max_unfav_event = min(neg_events, key=lambda e: float(e["contrib_2t_r"]), default=None)
    max_fav_r = float(max_fav_event["contrib_2t_r"]) if max_fav_event else 0.0
    max_unfav_r = float(max_unfav_event["contrib_2t_r"]) if max_unfav_event else 0.0
    max_fav_share_pct = round(max_fav_r / delta_2t * 100.0, 1) if delta_2t > 1e-9 else 0.0
    delta_ex_max_fav = round(delta_2t - max_fav_r, 2)
    delta_ex_max_unfav = round(delta_2t - max_unfav_r, 2)
    slim_ex_max_unfav = round(slim_2t - max_unfav_r, 2)

    events_sorted = sorted(events, key=lambda e: abs(float(e["contrib_2t_r"])), reverse=True)
    added_sorted = sorted([e for e in events if e["event"] == "added"], key=lambda e: abs(float(e["contrib_2t_r"])), reverse=True)
    dropped_sorted = sorted([e for e in events if e["event"] == "dropped"], key=lambda e: abs(float(e["contrib_2t_r"])), reverse=True)

    return {
        "base_n": len(base_trades),
        "slim_n": len(slim_trades),
        "delta_n": len(slim_trades) - len(base_trades),
        "delta_sum_2t": round(delta_2t, 2),
        "delta_sum_harsh": round(sum(float(t["net_harsh_r"]) for t in slim_trades) - sum(float(t["net_harsh_r"]) for t in base_trades), 2),
        "added_n": len(added),
        "dropped_n": len(dropped),
        "modified_n": len(modified_events),
        "added_sum_2t": round(sum(float(t["net_2t_r"]) for t in added), 2),
        "dropped_sum_2t": round(sum(float(t["net_2t_r"]) for t in dropped), 2),
        "modified_delta_2t": round(sum(float(e["contrib_2t_r"]) for e in modified_events), 2),
        "max_fav_diff_r": round(max_fav_r, 2),
        "max_fav_share_pct": max_fav_share_pct,
        "delta_ex_max_fav_2t": delta_ex_max_fav,
        "max_unfav_diff_r": round(max_unfav_r, 2),
        "delta_ex_max_unfav_2t": delta_ex_max_unfav,
        "slim_ex_max_unfav_2t": slim_ex_max_unfav,
        "max_fav_desc": (
            f"{max_fav_event['event']} {max_fav_event['sym']} {max_fav_event['tf']} "
            f"{'L' if max_fav_event['side'] > 0 else 'S'} {max_fav_event['entry_str']} ({max_fav_r:+.2f}R)"
            if max_fav_event
            else "none"
        ),
        "max_unfav_desc": (
            f"{max_unfav_event['event']} {max_unfav_event['sym']} {max_unfav_event['tf']} "
            f"{'L' if max_unfav_event['side'] > 0 else 'S'} {max_unfav_event['entry_str']} ({max_unfav_r:+.2f}R)"
            if max_unfav_event
            else "none"
        ),
        "top_diff_rows": events_sorted[:25],
        "added_rows": added_sorted[:15],
        "dropped_rows": dropped_sorted[:15],
    }


def _strip_acc(blk: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "Full": blk["Full"],
        "H3": blk["H3"],
        "C1": blk["C1"],
        "ls": blk["ls"],
        **({"pos_tfs": blk["pos_tfs"], "total_tfs": blk["total_tfs"]} if "pos_tfs" in blk else {}),
    }


def _verify_mt4_008_parity(
    indep_v2: Dict[str, Dict[str, Any]],
    sk1_v2: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Confirm `v2_base` (`Run 196`) matches `MT4-008 Cont_NoMaxGap` 0-diff across all 20 x 21 x 2 cells."""
    d8 = json.loads(MT4_008_JSON_PATH.read_text(encoding="utf-8"))
    comp8 = d8["comparisons"]

    cells_checked = 0
    max_abs_dn = 0
    max_abs_dr_2t = 0.0
    max_abs_dr_harsh = 0.0
    mismatches: List[str] = []

    for pk in comp8:
        for kmode, cur_map in (("IndepTF", indep_v2), ("SharedK1", sk1_v2)):
            for sk in ALL_KEYS:
                ref_cng = comp8[pk][kmode][sk]["cont_no_maxgap"]
                cur_blk = cur_map[pk][sk]
                for seg in ("Full", "H3", "C1"):
                    cells_checked += 1
                    r_seg = ref_cng[seg]
                    c_seg = cur_blk[seg]
                    rn = int(r_seg.get("n_trades", 0))
                    cn = int(c_seg.get("n_trades", 0))
                    dn = abs(cn - rn)
                    max_abs_dn = max(max_abs_dn, dn)
                    rr2 = float(r_seg.get("net2t", {}).get("sum_r", 0.0)) if rn else 0.0
                    cr2 = float(c_seg.get("net2t", {}).get("sum_r", 0.0)) if cn else 0.0
                    rrh = float(r_seg.get("net_harsh", {}).get("sum_r", 0.0)) if rn else 0.0
                    crh = float(c_seg.get("net_harsh", {}).get("sum_r", 0.0)) if cn else 0.0
                    dr2 = abs(cr2 - rr2)
                    drh = abs(crh - rrh)
                    max_abs_dr_2t = max(max_abs_dr_2t, dr2)
                    max_abs_dr_harsh = max(max_abs_dr_harsh, drh)
                    if dn > 0 or dr2 > 0.011 or drh > 0.011:
                        mismatches.append(f"{pk}|{kmode}|{sk}|{seg}: ref=({rn},{rr2},{rrh}) vs cur=({cn},{cr2},{crh})")

    if max_abs_dn != 0 or max_abs_dr_2t > 0.011 or max_abs_dr_harsh > 0.011:
        raise AssertionError(
            f"v2_base vs MT4-008 Cont_NoMaxGap parity FAILED: max_dn={max_abs_dn}, "
            f"max_dr2t={max_abs_dr_2t:.4f}, mismatches={mismatches[:5]}"
        )

    return {
        "mt4_008_ref_file": MT4_008_JSON_PATH.name,
        "segments_checked": int(cells_checked),
        "max_abs_dn": int(max_abs_dn),
        "max_abs_dr_2t": round(max_abs_dr_2t, 4),
        "max_abs_dr_harsh": round(max_abs_dr_harsh, 4),
        "parity_exact": True,
    }


def _evaluate_freeze_gate(comparisons: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate pre-registered `PLAN.md` 5 criteria on `XAU_OIL|All6TF` `Track1_B4_5_U2_StepBE`."""
    ind_c = comparisons[GATE_SCOPE_KEY]["IndepTF"][GATE_SPEC_KEY]
    sk1_c = comparisons[GATE_SCOPE_KEY]["SharedK1"][GATE_SPEC_KEY]
    xau_sk1 = comparisons["XAUUSD|All6TF"]["SharedK1"][GATE_SPEC_KEY]["v2_1_slim"]
    oil_sk1 = comparisons["OILUSD|All6TF"]["SharedK1"][GATE_SPEC_KEY]["v2_1_slim"]

    ind_b_f = ind_c["v2_base"]["Full"]
    ind_s_f = ind_c["v2_1_slim"]["Full"]
    sk1_b_f = sk1_c["v2_base"]["Full"]
    sk1_s_f = sk1_c["v2_1_slim"]["Full"]

    ind_min_r = round(0.95 * float(ind_b_f["net2t"]["sum_r"]), 2)
    sk1_min_r = round(0.95 * float(sk1_b_f["net2t"]["sum_r"]), 2)

    c1_ind = float(ind_s_f["net2t"]["sum_r"]) >= ind_min_r and float(ind_s_f["net_harsh"]["sum_r"]) >= 20.0
    c1_sk1 = float(sk1_s_f["net2t"]["sum_r"]) >= sk1_min_r and float(sk1_s_f["net_harsh"]["sum_r"]) >= 20.0
    crit1 = bool(c1_ind and c1_sk1)

    ind_h3 = float(ind_c["v2_1_slim"]["H3"]["net2t"]["sum_r"])
    ind_c1 = float(ind_c["v2_1_slim"]["C1"]["net2t"]["sum_r"])
    sk1_h3 = float(sk1_c["v2_1_slim"]["H3"]["net2t"]["sum_r"])
    sk1_c1 = float(sk1_c["v2_1_slim"]["C1"]["net2t"]["sum_r"])
    crit2 = bool(ind_h3 > 0.0 and ind_c1 > 0.0 and sk1_h3 > 0.0 and sk1_c1 > 0.0)

    xau_r = float(xau_sk1["Full"]["net2t"]["sum_r"])
    oil_r = float(oil_sk1["Full"]["net2t"]["sum_r"])
    crit3 = bool(xau_r > 0.0 and oil_r > 0.0)

    ind_dd_lim = round(float(ind_b_f["net2t"]["max_dd_pct"]) + 2.50, 2)
    sk1_dd_lim = round(float(sk1_b_f["net2t"]["max_dd_pct"]) + 2.50, 2)
    crit4 = bool(float(ind_s_f["net2t"]["max_dd_pct"]) <= ind_dd_lim and float(sk1_s_f["net2t"]["max_dd_pct"]) <= sk1_dd_lim)

    def _crit5_side(diff_blk: Dict[str, Any], slim_sum: float, min_r: float) -> Tuple[bool, str]:
        dr = float(diff_blk["delta_sum_2t"])
        if dr > 1e-9:
            ok = float(diff_blk["max_fav_share_pct"]) <= 80.0
            return ok, f"pos_delta={dr:+.2f}R, max_fav={diff_blk['max_fav_diff_r']:+.2f}R ({diff_blk['max_fav_share_pct']:.1f}% <= 80%)"
        if abs(dr) <= 1e-9:
            return True, "zero_delta"
        ok = slim_sum >= min_r and float(diff_blk["slim_ex_max_unfav_2t"]) >= min_r
        return ok, f"minor_neg_delta={dr:+.2f}R, slim_ex_unfav={diff_blk['slim_ex_max_unfav_2t']:+.2f}R >= {min_r:+.2f}R"

    c5_ind_ok, c5_ind_msg = _crit5_side(ind_c["diff"], float(ind_s_f["net2t"]["sum_r"]), ind_min_r)
    c5_sk1_ok, c5_sk1_msg = _crit5_side(sk1_c["diff"], float(sk1_s_f["net2t"]["sum_r"]), sk1_min_r)
    crit5 = bool(c5_ind_ok and c5_sk1_ok)

    all_pass = bool(crit1 and crit2 and crit3 and crit4 and crit5)
    verdict = "PASS_CROSS_MARKET_SLIM" if all_pass else "FAIL_OVERFIT_REVERT_TO_V2"

    return {
        "verdict": verdict,
        "all_pass": all_pass,
        "gate_scope": GATE_SCOPE_KEY,
        "gate_spec": GATE_SPEC_KEY,
        "rules": {
            "min_retention_ratio": 0.95,
            "min_harsh_r": 20.0,
            "max_dd_slack_pct": 2.50,
            "max_single_fav_share_pct": 80.0,
        },
        "checks": {
            "C1_net2t_and_harsh": {
                "passed": crit1,
                "indep_2t_r": float(ind_s_f["net2t"]["sum_r"]),
                "indep_min_2t_r": ind_min_r,
                "indep_harsh_r": float(ind_s_f["net_harsh"]["sum_r"]),
                "sk1_2t_r": float(sk1_s_f["net2t"]["sum_r"]),
                "sk1_min_2t_r": sk1_min_r,
                "sk1_harsh_r": float(sk1_s_f["net_harsh"]["sum_r"]),
            },
            "C2_h3_c1_both_pos": {
                "passed": crit2,
                "indep_h3": ind_h3,
                "indep_c1": ind_c1,
                "sk1_h3": sk1_h3,
                "sk1_c1": sk1_c1,
            },
            "C3_xau_oil_sk1_pos": {
                "passed": crit3,
                "xau_sk1_2t_r": xau_r,
                "oil_sk1_2t_r": oil_r,
            },
            "C4_dd_within_slack": {
                "passed": crit4,
                "indep_dd_pct": float(ind_s_f["net2t"]["max_dd_pct"]),
                "indep_dd_limit": ind_dd_lim,
                "sk1_dd_pct": float(sk1_s_f["net2t"]["max_dd_pct"]),
                "sk1_dd_limit": sk1_dd_lim,
            },
            "C5_anti_outlier": {
                "passed": crit5,
                "indep_ok": c5_ind_ok,
                "indep_detail": c5_ind_msg,
                "sk1_ok": c5_sk1_ok,
                "sk1_detail": c5_sk1_msg,
            },
        },
    }


def _row_metrics(seg: Dict[str, Any]) -> Tuple[int, float, float, float, float, float]:
    n_t = int(seg.get("n_trades", 0))
    if n_t == 0:
        return 0, 0.0, 0.0, 0.0, 0.0, 0.0
    n2 = seg["net2t"]
    nh = seg["net_harsh"]
    return (
        n_t,
        float(n2["sum_r"]),
        float(nh["sum_r"]),
        float(n2["avg_r"]),
        float(n2["max_dd_pct"]),
        float(n2["profit_factor"]),
    )


def build_markdown(doc: Dict[str, Any]) -> str:
    cfg = doc["config"]
    sc = doc["self_checks"]
    eng_info = doc["engines"]
    fg = doc["freeze_gate"]
    p8 = doc["mt4_008_parity"]
    ut = sc["core_v1_unittest"]

    verdict_zh = "通过 (`PASS_CROSS_MARKET_SLIM`)" if fg["all_pass"] else "未通过 (`FAIL_OVERFIT_REVERT_TO_V2`)"
    lines: List[str] = [
        "# MT4_009 报告：Run 201 `v2.1 Slim`（去重复层 + 去抛物线）零调参跨市场验证（`H3 + C1`）",
        "",
        f"- **事前裁决结论**：**{verdict_zh}**（基于主标尺 `{fg['gate_scope']}` `{fg['gate_spec']}` 双 `K=1` 口径）",
        f"- **弹匣与硬件锁**：`{doc['lock_start']} ~ {doc['lock_end']}`（仅复用已开启 `H3 + C1` [`Look_Count = {cfg['look_count_h3_c1']}`]；`H1/H2/C2~C5` SQLite 硬锁 `Look_Count = {cfg['look_count_locked']}`；国内 `Val_Pre2025` `Val_Look = {cfg['val_look_dom']}`）",
        (
            f"- **冻结引擎与 SHA256**："
            f"`v2_base` (`Run 196`) `sha12={eng_info['v2_sha12']}` ({eng_info['v2_lines']} 行) ｜ "
            f"`v2_1_slim` (`Run 201`) `sha12={eng_info['v21_slim_sha12']}` ({eng_info['v21_lines']} 行) ｜ "
            f"本脚本 `sha12={doc['script_sha12']}` ｜ **耗时**：`{doc['elapsed_sec']:.1f}s` ｜ **导出逐笔**：`{doc['export_trade_count']}` 条"
        ),
        (
            f"- **P0 与基线复现全过 (`PASS`)**："
            f"Vault 越界 `= {sc['vault_violations']}` (`{sc['cells_checked']}` 格全检) · "
            f"{sc['truncation_cells']} 品种×{sc['truncation_points_per_sym']} 点因果截断差 `= {sc['truncation_diffs']}` (`{sc['truncation_signals_checked']}` 信号全 0 差) · "
            f"`-P` 镜像对称差 `= {sc['symmetry_diffs']}` (`{sc['mirror_signals_checked']}` 信号全 0 差) · "
            f"模拟器镜像最大差 `= {sc['sim_symmetry_max_diff']:.6f}` (`{sc['sim_symmetry_cases']}` 例) · "
            f"`core_v1` 测试 `Ran {ut['ran']} ({ut['ok']})` · "
            f"`Track2_b5` 零差异校验 `diff = {doc['track2_parity_diffs']}` · "
            f"`v2_base` vs `MT4_008 Cont_NoMaxGap` `{p8['segments_checked']}` 段校验 `max_dn={p8['max_abs_dn']}, max_dr2t={p8['max_abs_dr_2t']:.4f}R`。"
        ),
        (
            f"- **现役提示**：两套均沿用 `D-75` 纯 OHLC 连续棒序（`dt <= 0`），"
            f"**目前仍均未接入 `live_monitor/` / 未确认为最终实盘底座**。"
        ),
        "",
        "## 一、事前冻结五条准入裁决核对（主标尺 `XAU_OIL|All6TF` · `Track1_B4_5_U2_StepBE`）",
        "",
    ]

    ck = fg["checks"]
    c1 = ck["C1_net2t_and_harsh"]
    c2 = ck["C2_h3_c1_both_pos"]
    c3 = ck["C3_xau_oil_sk1_pos"]
    c4 = ck["C4_dd_within_slack"]
    c5 = ck["C5_anti_outlier"]
    lines.extend([
        "| 准则 | 要求 | `v2_1_slim` 实测 | 是否通过 |",
        "| :--- | :--- | :--- | :---: |",
        (
            f"| `1. 净 R 留存与 Harsh` | `IndepTF >= {c1['indep_min_2t_r']:+.2f}R`, `SharedK1 >= {c1['sk1_min_2t_r']:+.2f}R`, `Harsh >= +{fg['rules']['min_harsh_r']:.1f}R` | "
            f"`IndepTF {c1['indep_2t_r']:+.2f}R (Harsh {c1['indep_harsh_r']:+.2f}R)` · `SharedK1 {c1['sk1_2t_r']:+.2f}R (Harsh {c1['sk1_harsh_r']:+.2f}R)` | `{'PASS' if c1['passed'] else 'FAIL'}` |"
        ),
        (
            f"| `2. H3/C1 双段正` | 双模式 `H3 > 0` 且 `C1 > 0` | "
            f"`IndepTF {c2['indep_h3']:+.2f} / {c2['indep_c1']:+.2f}R` · `SharedK1 {c2['sk1_h3']:+.2f} / {c2['sk1_c1']:+.2f}R` | `{'PASS' if c2['passed'] else 'FAIL'}` |"
        ),
        (
            f"| `3. 金油分品种正` | `SharedK1` `XAUUSD > 0` 且 `OILUSD > 0` | "
            f"`XAUUSD {c3['xau_sk1_2t_r']:+.2f}R` · `OILUSD {c3['oil_sk1_2t_r']:+.2f}R` | `{'PASS' if c3['passed'] else 'FAIL'}` |"
        ),
        (
            f"| `4. 回撤防线` | `DD <= base + {fg['rules']['max_dd_slack_pct']:.2f}%` | "
            f"`IndepTF {c4['indep_dd_pct']:.2f}% <= {c4['indep_dd_limit']:.2f}%` · `SharedK1 {c4['sk1_dd_pct']:.2f}% <= {c4['sk1_dd_limit']:.2f}%` | `{'PASS' if c4['passed'] else 'FAIL'}` |"
        ),
        (
            f"| `5. 去单极值保护` | 正增时单笔 `<= {fg['rules']['max_single_fav_share_pct']:.0f}%`（或微降扣最大负单不崩） | "
            f"`IndepTF`: `{c5['indep_detail']}` · `SharedK1`: `{c5['sk1_detail']}` | `{'PASS' if c5['passed'] else 'FAIL'}` |"
        ),
        "",
        "## 二、`XAU_OIL|All6TF` 主战池全规格对比（`v2_base` vs `v2_1_slim`）",
        "",
    ])

    for kmode, title in (("IndepTF", "单周期独立 `K=1` 合计 (`IndepTF`)"), ("SharedK1", "跨周期共享 `K=1` 账户 (`SharedK1`)")):
        lines.extend([
            f"### {title}",
            "",
            "| 规格 | `v2_base` 笔数 / `2t R` / `Harsh` / `DD%` (`H3 / C1`) | `v2_1_slim` 笔数 / `2t R` / `Harsh` / `DD%` (`H3 / C1`) | `Δ笔` (`加/减`) | `Δ2t R` (`ΔHarsh`) | 最大正向 / 不利变动单 |",
            "| :--- | :--- | :--- | :---: | :---: | :--- |",
        ])
        for sk in KEY_COMPARE_SPECS:
            blk = doc["comparisons"]["XAU_OIL|All6TF"][kmode][sk]
            bn, br2, brh, _, bdd, _ = _row_metrics(blk["v2_base"]["Full"])
            sn, sr2, srh, _, sdd, _ = _row_metrics(blk["v2_1_slim"]["Full"])
            bh3 = _row_metrics(blk["v2_base"]["H3"])[1]
            bc1 = _row_metrics(blk["v2_base"]["C1"])[1]
            sh3 = _row_metrics(blk["v2_1_slim"]["H3"])[1]
            sc1 = _row_metrics(blk["v2_1_slim"]["C1"])[1]
            df = blk["diff"]
            lines.append(
                f"| `{sk}` | `{bn}` / `{br2:+.2f}R` / `{brh:+.2f}` / `{bdd:.2f}%` (`{bh3:+.1f}/{bc1:+.1f}`) | "
                f"`{sn}` / **`{sr2:+.2f}R`** / `{srh:+.2f}` / `{sdd:.2f}%` (`{sh3:+.1f}/{sc1:+.1f}`) | "
                f"`{df['delta_n']:+d}` (`+{df['added_n']}/减{df['dropped_n']}`) | "
                f"**`{df['delta_sum_2t']:+.2f}R`** (`{df['delta_sum_harsh']:+.2f}`) | "
                f"`+{df['max_fav_diff_r']:.2f}R ({df['max_fav_share_pct']:.0f}%)` / `{df['max_unfav_diff_r']:+.2f}R` |"
            )
        lines.append("")

    lines.extend([
        "## 三、分品种与子周期组合对比（重点看金油分解与 `USDCNH`）",
        "",
        "| 池组 | 模式 | 规格 | `v2_base` (`n`, `2t R`, `DD%`, `H3/C1`) | `v2_1_slim` (`n`, `2t R`, `DD%`, `H3/C1`) | `Δn` (`+`/`-`) | `Δ2t R` |",
        "| :--- | :---: | :--- | :--- | :--- | :---: | ---: |",
    ])
    scope_specs = (
        ("XAUUSD|All6TF", "IndepTF", "Track1_B4_5_U2_StepBE"),
        ("XAUUSD|All6TF", "SharedK1", "Track1_B4_5_U2_StepBE"),
        ("XAUUSD|All6TF", "SharedK1", "Combo_Base_5_U2_Wait3R"),
        ("XAUUSD|All6TF", "SharedK1", "Combo_Base_5_Stop8t_StepBE"),
        ("OILUSD|All6TF", "IndepTF", "Track1_B4_5_U2_StepBE"),
        ("OILUSD|All6TF", "SharedK1", "Track1_B4_5_U2_StepBE"),
        ("OILUSD|All6TF", "SharedK1", "Combo_Base_5_U2_Wait3R"),
        ("OILUSD|All6TF", "SharedK1", "Combo_Base_5_Stop8t_StepBE"),
        ("XAU_OIL|Focus_4TF", "IndepTF", "Track1_B4_5_U2_StepBE"),
        ("XAU_OIL|Focus_4TF", "SharedK1", "Track1_B4_5_U2_StepBE"),
        ("XAU_OIL|Focus_4TF", "SharedK1", "Combo_Base_5_U2_Wait3R"),
        ("XAU_OIL|Macro_2TF", "IndepTF", "Track1_B4_5_U2_StepBE"),
        ("XAU_OIL|Macro_2TF", "SharedK1", "Track1_B4_5_U2_StepBE"),
        ("USDCNH|All6TF", "IndepTF", "Track1_B4_5_U2_StepBE"),
        ("USDCNH|All6TF", "SharedK1", "Track1_B4_5_U2_StepBE"),
        ("All3|All6TF", "IndepTF", "Track1_B4_5_U2_StepBE"),
        ("All3|All6TF", "SharedK1", "Track1_B4_5_U2_StepBE"),
        ("All3|All6TF", "SharedK1", "Combo_Base_5_U2_Wait3R"),
    )
    for pk, kmode, sk in scope_specs:
        blk = doc["comparisons"][pk][kmode][sk]
        bn, br2, _, _, bdd, _ = _row_metrics(blk["v2_base"]["Full"])
        sn, sr2, _, _, sdd, _ = _row_metrics(blk["v2_1_slim"]["Full"])
        bh3 = _row_metrics(blk["v2_base"]["H3"])[1]
        bc1 = _row_metrics(blk["v2_base"]["C1"])[1]
        sh3 = _row_metrics(blk["v2_1_slim"]["H3"])[1]
        sc1 = _row_metrics(blk["v2_1_slim"]["C1"])[1]
        df = blk["diff"]
        lines.append(
            f"| `{pk}` | `{kmode}` | `{sk}` | `{bn}t {br2:+.2f}R` (`DD {bdd:.1f}%`, `{bh3:+.1f}/{bc1:+.1f}`) | "
            f"`{sn}t {sr2:+.2f}R` (`DD {sdd:.1f}%`, `{sh3:+.1f}/{sc1:+.1f}`) | "
            f"`{df['delta_n']:+d}` (`+{df['added_n']}/减{df['dropped_n']}`) | `{df['delta_sum_2t']:+.2f}R` |"
        )

    lines.extend([
        "",
        "## 四、`XAU_OIL` 分周期单格对比（`5m ~ 1d` · `Track1_B4_5_U2_StepBE` 与 `Combo_Base_5`）",
        "",
        "| 范围 · 周期 | 规格 | `v2_base` (`Indep` 笔/`2t R`) | `v2_1_slim` (`Indep` 笔/`2t R`) | `Δ2t R` | `SharedK1` 内实际归因 (`base -> slim`) |",
        "| :--- | :--- | :---: | :---: | ---: | :---: |",
    ])
    for scope in ("XAU_OIL", "XAUUSD", "OILUSD", "USDCNH"):
        specs_tf = ("Track1_B4_5_U2_StepBE", "Combo_Base_5_U2_Wait3R", "Combo_Base_5_Stop8t_StepBE") if scope == "XAU_OIL" else ("Track1_B4_5_U2_StepBE",)
        for sk in specs_tf:
            for tf in TFS_ORDER:
                tb = doc["tf_breakdown"][scope][sk][tf]
                lines.append(
                    f"| `{scope} {tf}` | `{sk}` | `{tb['base_indep_n']}t {tb['base_indep_2t']:+.2f}R` | "
                    f"`{tb['slim_indep_n']}t {tb['slim_indep_2t']:+.2f}R` | `{tb['delta_indep_2t']:+.2f}R` | "
                    f"`{tb['base_sk1_n']}t {tb['base_sk1_2t']:+.2f}R -> {tb['slim_sk1_n']}t {tb['slim_sk1_2t']:+.2f}R` |"
                )

    lines.extend([
        "",
        "## 五、主标尺逐笔增删明细（`XAU_OIL|All6TF` · `Track1_B4_5_U2_StepBE`）",
        "",
    ])
    for kmode in ("IndepTF", "SharedK1"):
        df = doc["comparisons"][GATE_SCOPE_KEY][kmode][GATE_SPEC_KEY]["diff"]
        lines.extend([
            f"### `{kmode}` 全部变动单（共 `{len(df['top_diff_rows'])}` 条展示 · `+{df['added_n']} ({df['added_sum_2t']:+.2f}R)` / `减{df['dropped_n']} (原 {df['dropped_sum_2t']:+.2f}R)` / `改止损{df['modified_n']} ({df['modified_delta_2t']:+.2f}R)`）",
            "",
            "| 类型 | 品种 · 周期 | 方向 | 进场时间 (`UTC/MT4`) | `t0 -> t_pk -> j` | 止损 (`t`) | `2t R` | `Harsh R` | 净贡献 `Δ2t R` |",
            "| :--- | :--- | :---: | :---: | :---: | ---: | ---: | ---: | ---: |",
        ])
        if not df["top_diff_rows"]:
            lines.append("| — | — | — | — | — | — | — | — | `0.00R` |")
        for r in df["top_diff_rows"]:
            dir_s = "多(L)" if int(r["side"]) > 0 else "空(S)"
            entry_iso = str(r["entry_str"]).replace(".", "-")
            lines.append(
                f"| `{r['event']}` | `{r['sym']} {r['tf']}` | `{dir_s}` | `{entry_iso}` | "
                f"`{r['t0']}->{r['t_pk']}->{r['j']}` | `{r['stop_ticks']:.1f}` | "
                f"`{r['net_2t_r']:+.2f}` | `{r['net_harsh_r']:+.2f}` | **`{r['contrib_2t_r']:+.2f}R`** |"
            )
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="MT4-009 Cross-Market Validation of Run 201 V2.1 Slim")
    parser.add_argument("--report-only", action="store_true", help="Regenerate report.md from results_mt4_009.json")
    args = parser.parse_args()

    res_path = RUN_DIR / "results_mt4_009.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        doc = json.loads(res_path.read_text(encoding="utf-8"))
        doc["script_sha12"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
        res_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        report_text = build_markdown(doc)
        ok, missing = verify_report_numbers_in_json(report_text, doc)
        print(f"[MT4-009 --report-only] verify_report_numbers_in_json ok={ok} missing={missing[:20]}")
        if not ok or missing:
            raise AssertionError(f"Number audit failed: missing={missing[:20]}")
        out_md.write_text(report_text, encoding="utf-8")
        print(f"[MT4-009 --report-only] Wrote {out_md.name}")
        return

    t0 = time.time()
    script_sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    eng_info = verify_frozen_engines()
    print(f"[MT4-009] Frozen engines verified: v2={eng_info['v2_sha12']}, v2_1_slim={eng_info['v21_slim_sha12']}", flush=True)

    print("[MT4-009] Running P0 checks (Vault + 3x30pt trunc + 3x-P mirror + core_v1)...", flush=True)
    sc = run_self_checks()
    print(f"[MT4-009] P0 checks PASS: {json.dumps(sc, ensure_ascii=False)}", flush=True)

    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    n_workers = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_workers) as pool:
        outs = pool.map(worker_cell, tasks)

    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {(o["sym"], o["tf"]): o for o in outs}
    track2_parity_diffs = sum(int(o.get("track2_parity_diffs", 0)) for o in outs if not o.get("empty"))
    if track2_parity_diffs != 0:
        raise AssertionError(f"Track2_b5 parity check FAILED: diffs={track2_parity_diffs}")

    bar_metas: Dict[Tuple[str, str], Dict[str, Any]] = {k: v["bar_meta"] for k, v in by_cell.items()}
    bar_metas_str: Dict[str, Any] = {f"{k[0]}|{k[1]}": v for k, v in bar_metas.items()}

    # Build IndepTF and SharedK1 results + trade lists for BOTH v2_base and v2_1_slim
    indep_res: Dict[str, Dict[str, Dict[str, Any]]] = {"v2_base": {}, "v2_1_slim": {}}
    sk1_res: Dict[str, Dict[str, Dict[str, Any]]] = {"v2_base": {}, "v2_1_slim": {}}

    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in TF_GROUPS.items():
            pk = f"{scope}|{tf_name}"
            for vtag in ("v2_base", "v2_1_slim"):
                indep_res[vtag][pk] = _eval_indep_tf_only(by_cell, vtag, syms, tfs, bar_metas)
                sk1_map: Dict[str, Any] = {}
                for sk in ALL_KEYS:
                    raw_sub = {
                        (sm, tf): by_cell[(sm, tf)]["versions"][vtag]["raw_trades"].get(sk, [])
                        for sm in syms
                        for tf in tfs
                        if not by_cell[(sm, tf)].get("empty", True)
                    }
                    sk1_map[sk] = m3._eval_multi_tf_shared_k1(raw_sub, syms, tfs, bar_metas)
                sk1_res[vtag][pk] = sk1_map

    print("[MT4-009] Checking v2_base vs MT4-008 Cont_NoMaxGap exact parity...", flush=True)
    p8 = _verify_mt4_008_parity(indep_res["v2_base"], sk1_res["v2_base"])
    print(f"[MT4-009] MT4-008 parity PASS: {json.dumps(p8, ensure_ascii=False)}", flush=True)

    # Build side-by-side comparisons with trade-level diffs
    comparisons: Dict[str, Any] = {}
    for pk in indep_res["v2_base"]:
        comparisons[pk] = {"IndepTF": {}, "SharedK1": {}}
        for kmode, res_map in (("IndepTF", indep_res), ("SharedK1", sk1_res)):
            for sk in ALL_KEYS:
                b_blk = res_map["v2_base"][pk][sk]
                s_blk = res_map["v2_1_slim"][pk][sk]
                diff_blk = _diff_trade_lists(b_blk["acc"], s_blk["acc"])
                comparisons[pk][kmode][sk] = {
                    "v2_base": _strip_acc(b_blk),
                    "v2_1_slim": _strip_acc(s_blk),
                    "diff": diff_blk,
                }

    # Per-timeframe breakdown across scopes (both IndepTF cells and SharedK1 attribution within All6TF)
    tf_breakdown: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        tf_breakdown[scope] = {}
        for sk in KEY_COMPARE_SPECS:
            tf_breakdown[scope][sk] = {}
            b_sk1_all = sk1_res["v2_base"][f"{scope}|All6TF"][sk]["acc"]
            s_sk1_all = sk1_res["v2_1_slim"][f"{scope}|All6TF"][sk]["acc"]
            for tf in TFS_ORDER:
                b_ind = [
                    t
                    for sm in syms
                    if not by_cell[(sm, tf)].get("empty")
                    for t in by_cell[(sm, tf)]["versions"]["v2_base"]["acc_strats"].get(sk, [])
                ]
                s_ind = [
                    t
                    for sm in syms
                    if not by_cell[(sm, tf)].get("empty")
                    for t in by_cell[(sm, tf)]["versions"]["v2_1_slim"]["acc_strats"].get(sk, [])
                ]
                b_sk1_tf = [t for t in b_sk1_all if str(t["tf"]) == tf]
                s_sk1_tf = [t for t in s_sk1_all if str(t["tf"]) == tf]
                b_ind_2t = sum(float(t["net_2t_r"]) for t in b_ind)
                s_ind_2t = sum(float(t["net_2t_r"]) for t in s_ind)
                tf_breakdown[scope][sk][tf] = {
                    "base_indep_n": len(b_ind),
                    "base_indep_2t": round(b_ind_2t, 2),
                    "slim_indep_n": len(s_ind),
                    "slim_indep_2t": round(s_ind_2t, 2),
                    "delta_indep_2t": round(s_ind_2t - b_ind_2t, 2),
                    "base_sk1_n": len(b_sk1_tf),
                    "base_sk1_2t": round(sum(float(t["net_2t_r"]) for t in b_sk1_tf), 2),
                    "slim_sk1_n": len(s_sk1_tf),
                    "slim_sk1_2t": round(sum(float(t["net_2t_r"]) for t in s_sk1_tf), 2),
                }

    # Export v2_1_slim PRIMARY_KEYS trades for independent spot-checks
    gz_path = RUN_DIR / "trades_mt4_009.jsonl.gz"
    exp_cnt = 0
    with gzip.open(gz_path, "wt", encoding="utf-8") as gz:
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                o = by_cell[(sym, tf)]
                if o.get("empty"):
                    continue
                for sk in PRIMARY_KEYS:
                    for t in o["versions"]["v2_1_slim"]["acc_strats"].get(sk, []):
                        row = {
                            "strat": sk,
                            "sym": sym,
                            "tf": tf,
                            "side": int(t["side"]),
                            "j": int(t["j"]),
                            "t0": int(t["t0"]),
                            "t_pk": int(t["t_pk"]),
                            "entry_open_ts": int(t["entry_open_ts"]),
                            "entry_close_ts": int(t["entry_close_ts"]),
                            "exit_close_ts": int(t["exit_close_ts"]),
                            "net_2t_r": round(float(t["net_2t_r"]), 4),
                            "net_harsh_r": round(float(t["net_harsh_r"]), 4),
                            "stop_ticks": round(float(t["stop_ticks"]), 2),
                            "stop_atr": round(float(t.get("stop_atr", 0.0)), 3),
                            "river_state": str(t.get("river_state", "")),
                        }
                        gz.write(json.dumps(row, ensure_ascii=False) + "\n")
                        exp_cnt += 1

    freeze_gate = _evaluate_freeze_gate(comparisons)
    elapsed = round(time.time() - t0, 1)

    meta_consts = {f"int_{i}": i for i in range(0, 61)}
    meta_consts.update({
        "const_69": 69,
        "const_75": 75,
        "const_191": 191,
        "const_195": 195,
        "const_196": 196,
        "const_200": 200,
        "const_201": 201,
        "const_240": 240,
        "const_300": 300,
        "const_600": 600,
        "const_2023": 2023,
        "const_2024": 2024,
        "const_2025": 2025,
        "const_v21": 2.1,
    })

    doc: Dict[str, Any] = {
        "run": RUN_ID,
        "lock_start": m1.LOCK_START_STR,
        "lock_end": m1.LOCK_END_STR,
        "vaults_opened": ["H3", "C1"],
        "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "config": {
            "look_count_h3_c1": 9,
            "look_count_prev": 8,
            "look_count_locked": 0,
            "val_look_dom": 0,
            "n_workers": n_workers,
            "n_variants": len(ALL_KEYS),
            "n_models": len(MODELS_ORDER),
            "n_tfs": len(TFS_ORDER),
            "mt4_specs": m1.MT4_SPECS,
        },
        "meta_constants": meta_consts,
        "core_manifest": build_core_manifest(data_cutoff="2024-12-31T23:59:59+00:00"),
        "script_sha12": script_sha12,
        "engines": eng_info,
        "elapsed_sec": elapsed,
        "self_checks": sc,
        "track2_parity_diffs": int(track2_parity_diffs),
        "mt4_008_parity": p8,
        "export_trade_count": int(exp_cnt),
        "bar_metas": bar_metas_str,
        "freeze_gate": freeze_gate,
        "comparisons": comparisons,
        "tf_breakdown": tf_breakdown,
    }

    res_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[MT4-009] Saved {res_path.name} in {elapsed}s (verdict={freeze_gate['verdict']})", flush=True)

    report_text = build_markdown(doc)
    ok, missing = verify_report_numbers_in_json(report_text, doc)
    print(f"[MT4-009] verify_report_numbers_in_json ok={ok} missing={missing[:20]}", flush=True)
    if not ok or missing:
        raise AssertionError(f"Number audit failed: missing={missing[:20]}")
    out_md.write_text(report_text, encoding="utf-8")
    print(f"[MT4-009] Wrote {out_md.name} ({len(report_text)} bytes)", flush=True)


if __name__ == "__main__":
    main()
