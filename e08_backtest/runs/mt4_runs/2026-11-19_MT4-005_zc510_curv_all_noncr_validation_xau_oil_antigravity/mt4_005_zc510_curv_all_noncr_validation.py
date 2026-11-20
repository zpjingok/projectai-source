#!/usr/bin/env python3
"""
MT4-005: Cross-Market Validation of Run 155 Freeze Candidate (`ZC510_Curv_All + NonCR`)
on MT4 `XAUUSD` & `OILUSD` across ALL 6 native timeframes (`5m, 15m, 30m, 60m, 240m, 1d`)
using ONLY previously opened windows `H3` (`2023-01-01 ~ 2024-06-30`) + `C1` (`2024-07-01 ~ 2024-12-31`).

Strict Vault Lock (D-69):
  - Reuses `mt4_001.load_mt4_bars_locked(sym, tf)` verbatim (`<= 2024-12-31 23:59:59`, `<= 600` warmup bars `< 2023-01-01`).
  - Increments ONLY `H3` & `C1` Look_Count (`4 -> 5`). Keeps `H1/H2/C2~C5` strictly `0` (zero contact).
  - Zero modification to `scan_zc510_variants` or `compute_river_state_ch`.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import subprocess
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"
MT4_002_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity"
MT4_003_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-003_wta_seat23_24_validation_and_regime_attribution_antigravity"
RUN147_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
)
RUN152_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore"
)
RUN154_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore"
)

for p in (PROJECT_ROOT, MT4_001_DIR, MT4_002_DIR, MT4_003_DIR, RUN147_DIR, RUN152_DIR, RUN154_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402
import mt4_002_v2_entry_loc_and_matched_rand as m2v2  # noqa: E402
import mt4_003_wta_seat23_24_validation as m3  # noqa: E402
import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import run152_wta_3tier_zc_nodeeplong_and_seat23_24_audit_explore as r152  # noqa: E402
import run154_sb1_repro_c1_drawers_tfpair_and_exit_explore as r154  # noqa: E402

core = m1.core
r123 = m1.r123
r132 = r152.r132
r133 = m1.r133
r137 = r152.r137
r149 = r152.r149

SYMS_ORDER: Tuple[str, ...] = ("XAUUSD", "OILUSD")
TFS_ORDER: Tuple[str, ...] = ("5m", "15m", "30m", "60m", "240m", "1d")
MTF_4TF: Tuple[str, ...] = ("30m", "60m", "240m", "1d")
ALL6_TF: Tuple[str, ...] = TFS_ORDER

UNIVERSES: Dict[str, Tuple[str, ...]] = {
    "XAU_OIL": ("XAUUSD", "OILUSD"),
    "XAUUSD": ("XAUUSD",),
    "OILUSD": ("OILUSD",),
}

# Register all pair prefixes so higher-TF priority is deterministic under Shared-Sym K=1
for _idx, _tf in enumerate(("1d", "240m", "60m", "30m", "15m", "5m")):
    for _pref in (
        "ZC510All", "ZC510W1", "ZC510NR", "ZC510WR",
        "ZC510U2", "ZC510U2H", "RandZC", "WTAE0", "RandWTA", "RandBase", "SubV",
    ):
        core.QUALITY_PRIO[f"{_pref}:{_tf}"] = _idx

# 11-Variant Matrix: (key, label, exit_mode, rand_pool_key)
STRAT_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    ("V01_ZC510_All_NonCR_G14tW25_StepBE", "主冻结候选: ZC510_All + NonCR [G_14t_W25 · StepBE]", "StepBE", "ZC_NonCR_G14t"),
    ("V02_ZC510_All_NonCR_G14tW25_Wait3R", "离场对照: ZC510_All + NonCR [G_14t_W25 · Wait3R]", "XCH3", "ZC_NonCR_G14t"),
    ("V03_ZC510_All_NonCR_U2_StepBE", "成本敏感: ZC510_All + NonCR [U_Gate2_2t · StepBE]", "StepBE", "ZC_NonCR_U2"),
    ("V04_ZC510_All_NonCR_U2_Wait3R", "成本+离场: ZC510_All + NonCR [U_Gate2_2t · Wait3R]", "XCH3", "ZC_NonCR_U2"),
    ("V05_ZC510_All_NonCR_U2H_StepBE", "严苛点差: ZC510_All + NonCR [U_Gate2_Harsh · StepBE]", "StepBE", "ZC_NonCR_U2H"),
    ("V06_ZC510_All_NonCR_U2H_Wait3R", "严苛+离场: ZC510_All + NonCR [U_Gate2_Harsh · Wait3R]", "XCH3", "ZC_NonCR_U2H"),
    ("V07_ZC510_All_NoRiver_G14tW25_StepBE", "大河消融: ZC510_All 不滤大河 [G_14t_W25 · StepBE]", "StepBE", "ZC_NoRiver_G14t"),
    ("V08_ZC510_All_WithRiver_G14tW25_StepBE", "大河消融: ZC510_All 仅严格顺大河 [G_14t_W25 · StepBE]", "StepBE", "ZC_WithRiver_G14t"),
    ("V09_ZC510_W1_NonCR_G14tW25_StepBE", "波次消融: 仅首波 ZC510_W1 + NonCR [G_14t_W25 · StepBE]", "StepBE", "ZC_NonCR_G14t"),
    ("B01_Old23_WTA_E0_U2", "基准对照: MT4-003 #23 WTA-E0 [U_Gate2_2t · StepBE]", "StepBE", "Old23_U2"),
    ("B02_ZP_SubV_StepBE", "基准对照: MT4-001/003 ZP_SubV_StepBE", "StepBE", "Base_G0"),
)
STRAT_META: Dict[str, Tuple[str, str, str]] = {k: (lbl, exm, rp) for k, lbl, exm, rp in STRAT_SPECS}
ALL_KEYS: Tuple[str, ...] = tuple(k for k, _, _, _ in STRAT_SPECS)


def _pass_g_14t_w25(stop_ticks: float, stop_atr: float, tf: str) -> bool:
    """Exact Run 155 physical stop gate."""
    if stop_atr > 2.5 + 1e-9:
        return False
    if tf in m1.SMALL_TFS_SET and stop_ticks + 1e-9 < 14.0:
        return False
    return True


def _mirror_bars_mt4(bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "time": b["time"],
            "source_time": b.get("source_time", ""),
            "open": -float(b["open"]),
            "high": -float(b["low"]),
            "low": -float(b["high"]),
            "close": -float(b["close"]),
            "volume": 0.0,
            "open_interest": 0.0,
            "is_complete": True,
        }
        for b in bars
    ]


def run_self_checks() -> Dict[str, Any]:
    """
    P0 Hard Checks (must all pass with 0 diffs):
      1) Hardware vault lock check across all 12 `(sym, tf)` cells (max_ts <= 2024-12-31 23:59:59);
      2) 30-pt causal truncation on XAUUSD 15m and OILUSD 30m for ZC510_Curv_All, river_state, active20;
      3) Price-negation mirror symmetry on XAUUSD 15m and OILUSD 30m (entries, river, StepBE & Wait3R sims);
      4) Exact simulator parity: `m1._sim_mt4_exit` (StepBE / XCH3) vs `r147.sim_worktype_b_causal` (StepBE / Wait3R);
      5) `core_v1` unittest suite (`>= 17` tests OK).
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

    def _collect(bs: Sequence[Dict[str, Any]], tick: float) -> Dict[str, Any]:
        prep = core.prepare_series(bs, include_long_mas=True)
        ch, prep = r147._prepare_full_ch(bs, prep)
        act20 = r149.compute_active20_ratio(ch, tick)
        n_b = len(bs)
        sides: Dict[int, Any] = {}
        for sd in (1, -1):
            zc = {
                (int(s["j"]), int(s["wave_ord"]), round(float(s["sl_p"]), 6))
                for s in r154.scan_zc510_variants(ch, tick, sd, min_j=65, resets=prep["resets"])["ZC510_Curv_All"]
            }
            rv = [r123.compute_river_state_ch(ch, idx, sd) for idx in range(n_b)]
            sides[sd] = {"zc": zc, "rv": rv}
        return {"act20": act20, "sides": sides, "ch": ch, "prep": prep}

    trunc_diffs = 0
    sym_diffs = 0
    sim_sym_max_diff = 0.0
    sim_parity_max_diff = 0.0
    sim_parity_tested = 0

    for idx_chk, (sym, tf) in enumerate((("XAUUSD", "15m"), ("OILUSD", "30m"))):
        bs_all, _, _ = m1.load_mt4_bars_locked(sym, tf)
        sub = bs_all[:1200]
        tick = float(m1.MT4_SPECS[sym]["tick"])
        cinfo = m1.make_mt4_cost_info(sym)
        off = r123.TF_CLOSE_OFFSET[tf]
        tc_sub = np.array([int(b["time"]) + off for b in sub], dtype=np.int64)

        full = _collect(sub, tick)
        rng = np.random.default_rng(155005 + idx_chk)
        ks = sorted(int(k) for k in rng.choice(np.arange(320, len(sub) - 10), size=30, replace=False))
        for k in ks:
            cur = _collect(sub[: k + 1], tick)
            if not np.allclose(full["act20"][: k + 1], cur["act20"], atol=1e-12):
                trunc_diffs += 1
            for sd in (1, -1):
                a, b = full["sides"][sd], cur["sides"][sd]
                if {x for x in a["zc"] if x[0] <= k} != b["zc"]:
                    trunc_diffs += 1
                if a["rv"][: k + 1] != b["rv"]:
                    trunc_diffs += 1

        mir = _mirror_bars_mt4(sub)
        m_res = _collect(mir, tick)
        sym_diffs += int(not np.allclose(full["act20"], m_res["act20"], atol=1e-12))
        for sd in (1, -1):
            a, b = full["sides"][sd], m_res["sides"][-sd]
            sym_diffs += int({(j, wo, -sl) for j, wo, sl in a["zc"]} != b["zc"])
            sym_diffs += int(a["rv"] != b["rv"])

        # Simulator symmetry & parity against r147.sim_worktype_b_causal
        dummy_f = np.zeros(len(sub), dtype=bool)
        hits_p = r154.scan_zc510_variants(full["ch"], tick, 1, min_j=65, resets=full["prep"]["resets"])["ZC510_Curv_All"][:25]
        for sg in hits_p:
            j = int(sg["j"])
            sl_p = float(sg["sl_p"])
            rk = float(sg["risk"])
            for ex_m1, ex_r147 in (("StepBE", "StepBE"), ("XCH3", "Wait3R")):
                o1 = m1._sim_mt4_exit(full["ch"], full["prep"], sub, j, 1, sl_p, rk, cinfo, tc_sub, ex_m1)
                o2 = m1._sim_mt4_exit(m_res["ch"], m_res["prep"], mir, j, -1, -sl_p, rk, cinfo, tc_sub, ex_m1)
                sim_sym_max_diff = max(
                    sim_sym_max_diff,
                    abs(float(o1["net_2t_r"]) - float(o2["net_2t_r"])),
                    abs(float(o1["net_harsh_r"]) - float(o2["net_harsh_r"])),
                    abs(int(o1["exit_idx"]) - int(o2["exit_idx"])),
                )
                if sim_parity_tested < 100:
                    o3 = r147.sim_worktype_b_causal(
                        full["ch"], j, len(sub) - 1, 1, sl_p, rk, cinfo, tc_sub,
                        exit_mode=ex_r147, danger_mask_side=dummy_f, macro_big_mask_side=dummy_f,
                    )
                    sim_parity_max_diff = max(
                        sim_parity_max_diff,
                        abs(float(o1["net_2t_r"]) - float(o3["net_2t_r"])),
                        abs(float(o1["net_harsh_r"]) - float(o3["net_d57_r"])),
                        abs(int(o1["exit_idx"]) - int(o3["exit_idx"])),
                    )
                    sim_parity_tested += 1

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
        or sim_parity_max_diff > 1e-12
        or not ut_ok
        or ut_ran < 17
    ):
        raise AssertionError(
            f"P0 self-check failed: vault={vault_violations}, trunc={trunc_diffs}, sym={sym_diffs}, "
            f"sim_sym={sim_sym_max_diff}, sim_par={sim_parity_max_diff}, ut_ok={ut_ok}, ut_ran={ut_ran}"
        )

    return {
        "vault_violations": int(vault_violations),
        "truncation_points_per_sym": 30,
        "truncation_diffs": int(trunc_diffs),
        "symmetry_diffs": int(sym_diffs),
        "sim_symmetry_max_diff": float(sim_sym_max_diff),
        "sim_parity_tested_pairs": int(sim_parity_tested),
        "sim_parity_max_diff": float(sim_parity_max_diff),
        "core_v1_unittest": {"ran": int(ut_ran), "ok": bool(ut_ok)},
        "passed": True,
    }


def worker_cell(args: Tuple[str, str]) -> Dict[str, Any]:
    """Scan ZC510 variants, ablations, MT4-003/001 parity benchmarks, matched random pools, and D-70 regimes on `(sym, tf)`."""
    m1._patch_h25_exact()
    sym, tf = args
    spec = m1.MT4_SPECS[sym]
    tick = float(spec["tick"])
    cost_info = m1.make_mt4_cost_info(sym)

    out_m1 = m1.process_sym_tf_worker((sym, tf))
    bars, idx_2023, bar_meta = m1.load_mt4_bars_locked(sym, tf)
    n = len(bars)
    if n < 100 or bar_meta["n_in_win"] == 0:
        return {"sym": sym, "tf": tf, "bar_meta": bar_meta, "empty": True}

    off = r123.TF_CLOSE_OFFSET[tf]
    tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = core.prepare_series(bars, include_long_mas=True)
    ch, prep = r147._prepare_full_ch(bars, prep)
    act20 = r149.compute_active20_ratio(ch, tick)
    atr_arr = np.asarray(ch["atr"], dtype=float)
    atr_eff_arr = np.asarray(ch["atr_eff"], dtype=float)

    n_in_win = int(bar_meta["n_in_win"])
    ma300_valid_n = int(np.sum(np.isfinite(ch["ma"][300][idx_2023:]))) if n_in_win > 0 else 0
    bar_meta = {
        **bar_meta,
        "ma300_valid_n": ma300_valid_n,
        "ma300_valid_pct": round(ma300_valid_n / n_in_win * 100.0, 1) if n_in_win > 0 else 0.0,
    }

    start_65 = max(idx_2023, 65)
    start_125 = max(idx_2023, 125)

    sim_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def _get_sim(j_e: int, sd: int, sl_p: float, rk: float, exm: str) -> Dict[str, Any]:
        ck = (j_e, sd, round(sl_p, 8), round(rk, 8), exm)
        res = sim_cache.get(ck)
        if res is None:
            res = m1._sim_mt4_exit(ch, prep, bars, j_e, sd, sl_p, rk, cost_info, tc, exm)
            sim_cache[ck] = res
        return res

    raw_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    raw_trades["B02_ZP_SubV_StepBE"] = list(out_m1["trades"].get("ZP_SubV_StepBE", []))

    def _emit_rec(
        j_e: int,
        sd: int,
        sl_p: float,
        rk: float,
        pair_lbl: str,
        exm: str,
        *,
        src: str = "",
        wave_ord: int = 1,
        drawer: str = "",
        river_state: str = "",
        stop_atr: float = 0.0,
    ) -> Optional[Dict[str, Any]]:
        if j_e < idx_2023 or j_e >= n - 1:
            return None
        e_open_ts = int(bars[j_e]["time"])
        if e_open_ts < m1.TS_2023_START or e_open_ts > m1.TS_2024_END:
            raise RuntimeError(f"VAULT BREACH {sym} {tf} {e_open_ts}")
        ex = _get_sim(j_e, sd, sl_p, rk, exm)
        return {
            "sym": sym,
            "symbol": sym,
            "tf": tf,
            "micro_tf": tf,
            "pair": pair_lbl,
            "side": int(sd),
            "j": int(j_e),
            "entry_open_ts": e_open_ts,
            "entry_close_ts": int(tc[j_e]),
            "tier": 1,
            "tier_weight": 1.0,
            "src": src,
            "wave_ord": int(wave_ord),
            "drawer": drawer,
            "river_state": river_state,
            "stop_atr": float(stop_atr),
            **ex,
        }

    marg_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rand_raw: Dict[str, List[Tuple[int, int, float, float]]] = {
        "ZC_NonCR_G14t": [],
        "ZC_NonCR_U2": [],
        "ZC_NonCR_U2H": [],
        "ZC_NoRiver_G14t": [],
        "ZC_WithRiver_G14t": [],
        "Old23_U2": [],
        "Base_G0": [],
    }
    is_small = tf in m1.SMALL_TFS_SET
    m20_a, m35_a = ch["ma"][20], ch["ma"][35]
    m35_prev = m1.r124._shift(m35_a, 1)

    for sd in (1, -1):
        # 1) Exact ZC510_Curv_All from Run 154
        zc_all = r154.scan_zc510_variants(
            ch, tick, sd, min_j=start_65, resets=prep["resets"]
        )["ZC510_Curv_All"]

        for sig in zc_all:
            j_e = int(sig["j"])
            if j_e >= n - 1:
                continue
            aj_eff = float(atr_eff_arr[j_e])
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(aj_eff) and aj_eff > 0.0 and np.isfinite(atr_v) and atr_v > 0.0):
                continue

            sl_p = float(sig["sl_p"])
            rk = float(sig["risk"])
            st_ticks = float(sig["stop_ticks"])
            st_atr = float(sig["stop_atr"])
            wave_ord = int(sig["wave_ord"])
            drawer = str(sig.get("drawer", ""))
            act_v = float(act20[j_e])
            rv = str(r123.compute_river_state_ch(ch, j_e, sd))

            is_noncr = rv != "counter_river_headwind"
            is_wr = rv == "all_aligned_with_river"
            g14t_ok = _pass_g_14t_w25(st_ticks, st_atr, tf)
            u2_ok = m3._passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, act_v)
            u2h_ok = m3._passes_gate("U_Gate2_Harsh", tf, rk, tick, atr_v, cost_info, act_v)

            if g14t_ok:
                r_sb = _emit_rec(
                    j_e, sd, sl_p, rk, f"ZC510NR:{tf}", "StepBE",
                    src=f"ZC510_w{wave_ord}", wave_ord=wave_ord, drawer=drawer, river_state=rv, stop_atr=st_atr,
                )
                if r_sb is not None:
                    raw_trades["V07_ZC510_All_NoRiver_G14tW25_StepBE"].append(r_sb)
                    if is_noncr:
                        r_v01 = {**r_sb, "pair": f"ZC510All:{tf}"}
                        raw_trades["V01_ZC510_All_NonCR_G14tW25_StepBE"].append(r_v01)
                        marg_raw["Pass_NonCR_G14t"].append(r_v01)
                        if drawer == "DrawerA_MA60":
                            marg_raw["DrawerA_MA60_V01"].append(r_v01)
                        else:
                            marg_raw["DrawerB_NonMA60_V01"].append(r_v01)

                        r_w3 = _emit_rec(
                            j_e, sd, sl_p, rk, f"ZC510All:{tf}", "XCH3",
                            src=f"ZC510_w{wave_ord}", wave_ord=wave_ord, drawer=drawer, river_state=rv, stop_atr=st_atr,
                        )
                        if r_w3 is not None:
                            raw_trades["V02_ZC510_All_NonCR_G14tW25_Wait3R"].append(r_w3)

                        if wave_ord == 1:
                            raw_trades["V09_ZC510_W1_NonCR_G14tW25_StepBE"].append({**r_sb, "pair": f"ZC510W1:{tf}"})
                        else:
                            marg_raw["Added_Wave2Plus_NonCR_G14t"].append(r_v01)

                        if is_wr:
                            raw_trades["V08_ZC510_All_WithRiver_G14tW25_StepBE"].append({**r_sb, "pair": f"ZC510WR:{tf}"})
                        else:
                            marg_raw["Pass_Tangle_Only_G14t"].append(r_v01)

                        if not u2_ok:
                            marg_raw["Blk_G14t_By_U2"].append(r_v01)
                        if not u2h_ok:
                            marg_raw["Blk_G14t_By_U2H"].append(r_v01)
                    else:
                        marg_raw["Blk_CounterRiver_G14t"].append(r_sb)

            if is_noncr and u2_ok:
                r_u2 = _emit_rec(
                    j_e, sd, sl_p, rk, f"ZC510U2:{tf}", "StepBE",
                    src=f"ZC510_w{wave_ord}", wave_ord=wave_ord, drawer=drawer, river_state=rv, stop_atr=st_atr,
                )
                r_u2w = _emit_rec(
                    j_e, sd, sl_p, rk, f"ZC510U2:{tf}", "XCH3",
                    src=f"ZC510_w{wave_ord}", wave_ord=wave_ord, drawer=drawer, river_state=rv, stop_atr=st_atr,
                )
                if r_u2 is not None:
                    raw_trades["V03_ZC510_All_NonCR_U2_StepBE"].append(r_u2)
                if r_u2w is not None:
                    raw_trades["V04_ZC510_All_NonCR_U2_Wait3R"].append(r_u2w)

            if is_noncr and u2h_ok:
                r_u2h = _emit_rec(
                    j_e, sd, sl_p, rk, f"ZC510U2H:{tf}", "StepBE",
                    src=f"ZC510_w{wave_ord}", wave_ord=wave_ord, drawer=drawer, river_state=rv, stop_atr=st_atr,
                )
                r_u2hw = _emit_rec(
                    j_e, sd, sl_p, rk, f"ZC510U2H:{tf}", "XCH3",
                    src=f"ZC510_w{wave_ord}", wave_ord=wave_ord, drawer=drawer, river_state=rv, stop_atr=st_atr,
                )
                if r_u2h is not None:
                    raw_trades["V05_ZC510_All_NonCR_U2H_StepBE"].append(r_u2h)
                if r_u2hw is not None:
                    raw_trades["V06_ZC510_All_NonCR_U2H_Wait3R"].append(r_u2hw)

        # 2) Exact B01_Old23_WTA_E0_U2 parity scanner (matching MT4-003/004 0-diff)
        mb_old = r147.compute_regime_and_k_masks(ch, tick, sd)["macro_big"]
        zc_union = r152.compute_all_pullback_masks(ch, tick, sd)["zc_3tier_slope"]
        old_zp_v0 = r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=start_125)
        old_p1 = r137.scan_pool_v3(ch, tick, sd, min_j=start_125, fix_gap_pierce=False, fix_b3a_subvalley=True)
        old_e0_map = m3._merge_e0_or_onset(old_zp_v0, old_p1, n)
        for j_e, sig in sorted(old_e0_map.items()):
            if not (bool(mb_old[j_e]) and not bool(zc_union[j_e])):
                continue
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
            if m3._passes_gate("U_Gate2_2t", tf, rk, tick, atr_v, cost_info, float(act20[j_e])):
                rec = _emit_rec(j_e, sd, sl_p, rk, f"WTAE0:{tf}", "StepBE", src=str(sig.get("src", "")))
                if rec is not None:
                    raw_trades["B01_Old23_WTA_E0_U2"].append(rec)

        # 3) Exact Run 155 ZC510 Random Carrier Pools (DO NOT pre-drop counter_river_headwind!)
        o_m, _, _, c_m, atr_m, ma_m = r132._mirror_chart_arrays(ch, sd)
        m5_m, m10_m, m20_m = ma_m[5], ma_m[10], ma_m[20]
        for j_r in range(start_65, n - 1):
            if prep["resets"][j_r] or not prep["valid"][j_r]:
                continue
            aj_eff = float(atr_m[j_r])
            atr_v = float(atr_arr[j_r])
            if not (
                np.isfinite(aj_eff) and aj_eff > 0.0
                and np.isfinite(atr_v) and atr_v > 0.0
                and np.isfinite(m20_m[j_r - 1])
            ):
                continue
            if c_m[j_r] <= o_m[j_r]:
                continue
            if not (
                m5_m[j_r] > m10_m[j_r] > m20_m[j_r]
                and m10_m[j_r] > m10_m[j_r - 1]
                and m20_m[j_r] > m20_m[j_r - 1]
            ):
                continue
            sl_r, rk_r, st_ticks_r = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            st_atr_r = float(st_ticks_r * tick / aj_eff)
            rv_r = str(r123.compute_river_state_ch(ch, j_r, sd))
            act_v = float(act20[j_r])

            g14t_r = _pass_g_14t_w25(float(st_ticks_r), st_atr_r, tf)
            u2_r = m3._passes_gate("U_Gate2_2t", tf, rk_r, tick, atr_v, cost_info, act_v)
            u2h_r = m3._passes_gate("U_Gate2_Harsh", tf, rk_r, tick, atr_v, cost_info, act_v)

            if g14t_r:
                rand_raw["ZC_NoRiver_G14t"].append((j_r, sd, sl_r, rk_r))
                if rv_r != "counter_river_headwind":
                    rand_raw["ZC_NonCR_G14t"].append((j_r, sd, sl_r, rk_r))
                if rv_r == "all_aligned_with_river":
                    rand_raw["ZC_WithRiver_G14t"].append((j_r, sd, sl_r, rk_r))
            if rv_r != "counter_river_headwind":
                if u2_r:
                    rand_raw["ZC_NonCR_U2"].append((j_r, sd, sl_r, rk_r))
                if u2h_r:
                    rand_raw["ZC_NonCR_U2H"].append((j_r, sd, sl_r, rk_r))

        # Old23_U2 & Base_G0 reference random pools (exact MT4-003/004 parity)
        wta_cand = np.isfinite(atr_arr) & (atr_arr > 0.0) & mb_old & ((sd * (ch["c"] - ch["o"])) > 0.0)
        for j_r in (int(x) for x in (np.where(wta_cand[start_125 : n - 1])[0] + start_125)):
            if bool(zc_union[j_r]):
                continue
            sl_r, rk_r, _ = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            if m3._passes_gate("U_Gate2_2t", tf, rk_r, tick, float(atr_arr[j_r]), cost_info, float(act20[j_r])):
                rand_raw["Old23_U2"].append((j_r, sd, sl_r, rk_r))

        g_pool_mask = (
            np.isfinite(atr_eff_arr) & (atr_eff_arr > 0.0)
            & np.isfinite(m20_a) & np.isfinite(m35_a) & np.isfinite(m35_prev)
            & ((sd * (m20_a - m35_a)) > 0.0)
            & ((sd * (m35_a - m35_prev)) > 0.0)
            & ((sd * (ch["c"] - ch["o"])) > 0.0)
        )
        for j_r in (int(x) for x in (np.where(g_pool_mask[start_65 : n - 1])[0] + start_65)):
            if r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                continue
            sl_r, rk_r, st_r = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            if is_small and st_r + 1e-9 < 14.0:
                continue
            rand_raw["Base_G0"].append((j_r, sd, sl_r, rk_r))

    acc_strats: Dict[str, List[Dict[str, Any]]] = {k: m2._k1_filter(raw_trades[k]) for k in ALL_KEYS}

    seed_base = sum(ord(c) for c in f"{sym}_{tf}")
    need_pool_exits = sorted({(rp, exm) for _, _, exm, rp in STRAT_SPECS} | {("Base_G0", "StepBE")})
    for rp in rand_raw:
        rand_raw[rp].sort(key=lambda x: (x[0], x[1]))

    pool_sims: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for rp, exm in need_pool_exits:
        lst: List[Dict[str, Any]] = []
        plbl = f"RandBase:{tf}" if rp == "Base_G0" else (f"RandWTA:{tf}" if rp == "Old23_U2" else f"RandZC:{tf}")
        for j_r, sd, sl_r, rk_r in rand_raw[rp]:
            ex = _get_sim(j_r, sd, sl_r, rk_r, exm)
            busy_idx = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
            lst.append({
                "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf,
                "pair": plbl, "side": sd, "j": int(j_r), "busy_idx": busy_idx,
                "entry_open_ts": int(bars[j_r]["time"]), "entry_close_ts": int(tc[j_r]),
                "tier_weight": 1.0, **ex,
            })
        pool_sims[(rp, exm)] = lst

    unique_targets = {(STRAT_META[sk][2], STRAT_META[sk][1], len(acc_strats[sk])) for sk in ALL_KEYS}
    matched_cache: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    for rp, exm, tgt_n in sorted(unique_targets):
        p_star, s20, sat = m2v2._calibrate_p_match_n(pool_sims[(rp, exm)], tgt_n, seed_base)
        matched_cache[(rp, exm, tgt_n)] = {"p": p_star, "seeds": s20, "saturated": sat}

    segs = {
        "T1_SwingATR": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], atr_eff_arr, idx_2023, k=6.0, min_len=8, min_pace=0.15),
        "T2_EffRatio": m2.label_t2_eff_ratio(ch["h"], ch["l"], ch["c"], atr_eff_arr, idx_2023),
        "T3_SlowMASlope": m2.label_t3_slow_ma_slope(ch["h"], ch["l"], ch["ma"][60], atr_eff_arr, idx_2023),
        "L1_BigTrend": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], atr_eff_arr, idx_2023, k=10.0, min_len=15, min_pace=0.12),
        "L2_SWave": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], atr_eff_arr, idx_2023, k=4.0, min_len=5, min_pace=0.20),
    }
    maps = {rg: m2.build_bar_to_seg_map(n, segs[rg]) for rg in m2.ALL_REGIMES}
    prev_ends = {rg: m2v2.compute_prev_same_end_array(n, segs[rg]) for rg in m2.TREND_DEFS}
    b_pool = pool_sims[("Base_G0", "StepBE")]
    u_cell = float(np.median([t["risk_pts"] for t in b_pool])) if b_pool else float(np.nanmedian(atr_eff_arr[idx_2023:]))

    el_strats: Dict[str, Any] = {}
    el_match_rx: Dict[str, List[Dict[str, Any]]] = {}
    z_strats: Dict[str, Dict[str, Any]] = {td: {} for td in m2.TREND_DEFS}
    z_match_rx: Dict[str, Dict[str, List[Dict[str, Any]]]] = {td: {} for td in m2.TREND_DEFS}
    sat_flags: Dict[str, bool] = {}

    for sk in ALL_KEYS:
        _, exm, rp = STRAT_META[sk]
        trs = acc_strats[sk]
        el_strats[sk] = m2v2.compute_entry_loc_two_layer(trs, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
        mc = matched_cache[(rp, exm, len(trs))]
        sat_flags[sk] = bool(mc["saturated"])
        el_match_rx[sk] = [
            m2v2.compute_entry_loc_two_layer(sd_tr, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
            for sd_tr in mc["seeds"]
        ]
        for td in m2.TREND_DEFS:
            z_strats[td][sk] = m2v2.compute_zone_pertrade_and_chase(trs, segs[td], maps[td], prev_ends[td], u_cell)
            z_match_rx[td][sk] = [
                m2v2.compute_zone_pertrade_and_chase(sd_tr, segs[td], maps[td], prev_ends[td], u_cell)
                for sd_tr in mc["seeds"]
            ]

    export_rows: List[Dict[str, Any]] = []
    for sk in (
        "V01_ZC510_All_NonCR_G14tW25_StepBE",
        "V02_ZC510_All_NonCR_G14tW25_Wait3R",
        "V03_ZC510_All_NonCR_U2_StepBE",
        "V05_ZC510_All_NonCR_U2H_StepBE",
        "V07_ZC510_All_NoRiver_G14tW25_StepBE",
        "V09_ZC510_W1_NonCR_G14tW25_StepBE",
    ):
        for t in acc_strats[sk]:
            j = int(t["j"])
            sd = int(t["side"])
            in_l1 = 0 <= j < n and maps["L1_BigTrend"][j] is not None and segs["L1_BigTrend"][maps["L1_BigTrend"][j]]["side"] == sd
            in_l2 = 0 <= j < n and maps["L2_SWave"][j] is not None and segs["L2_SWave"][maps["L2_SWave"][j]]["side"] == sd
            el_tag = "BigTrend_Entry" if in_l1 else ("PureSWave_Entry" if in_l2 else "Chop_Entry")
            export_rows.append({
                "strat": sk, "sym": sym, "tf": tf, "side": sd, "j_entry": j,
                "entry_open_ts": int(t["entry_open_ts"]), "entry_close_ts": int(t["entry_close_ts"]),
                "exit_close_ts": int(t["exit_close_ts"]),
                "net_2t_r": round(float(t["net_2t_r"]), 4),
                "net_harsh_r": round(float(t["net_harsh_r"]), 4),
                "mfe_r": round(float(t.get("mfe_r", 0.0)), 3),
                "stop_ticks": round(float(t["stop_ticks"]), 2),
                "stop_atr": round(float(t.get("stop_atr", 0.0)), 3),
                "wave_ord": int(t.get("wave_ord", 1)),
                "drawer": str(t.get("drawer", "")),
                "river_state": str(t.get("river_state", "")),
                "entry_loc_2l": el_tag,
            })

    return {
        "sym": sym,
        "tf": tf,
        "bar_meta": bar_meta,
        "empty": False,
        "raw_trades": dict(raw_trades),
        "acc_strats": acc_strats,
        "marg_raw": dict(marg_raw),
        "match_rand_seeds": {
            sk: matched_cache[(STRAT_META[sk][2], STRAT_META[sk][1], len(acc_strats[sk]))]["seeds"]
            for sk in ALL_KEYS
        },
        "el_strats": el_strats,
        "el_match_rx": el_match_rx,
        "z_strats": z_strats,
        "z_match_rx": z_match_rx,
        "sat_flags": sat_flags,
        "export_rows": export_rows,
    }


def _calc_seed_z(strat_sum: float, seed_sums: Sequence[float]) -> float:
    if len(seed_sums) <= 1:
        return 0.0
    sd = float(np.std(seed_sums, ddof=1))
    if sd <= 1e-12:
        return 0.0
    return round((strat_sum - float(np.mean(seed_sums))) / sd, 2)


def _eval_union_curve(
    trades: Sequence[Dict[str, Any]],
    t_start: int,
    t_end: int,
    data_start_ts: int,
    data_end_ts: int,
) -> Dict[str, Any]:
    """Evaluate account metrics on an already K=1-accepted trade collection (for Run-155-style IndepTF_Sum)."""
    sub = sorted(
        [t for t in trades if t_start <= int(t["entry_open_ts"]) <= t_end],
        key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])),
    )
    eff_start = max(t_start, data_start_ts)
    eff_end = min(t_end, data_end_ts)
    span_yrs = max(0.05, float(eff_end - eff_start) / (365.25 * 86400.0))
    n_t = len(sub)
    if n_t == 0:
        return {"n_trades": 0, "span_years": round(span_yrs, 2)}

    def _curve(r_key: str) -> Dict[str, Any]:
        cum_r = 0.0
        peak_r = 0.0
        max_dd_r = 0.0
        wins: List[float] = []
        losses: List[float] = []
        for t in sub:
            rv = float(t[r_key])
            if rv > 0:
                wins.append(rv)
            elif rv < 0:
                losses.append(abs(rv))
            cum_r += rv
            if cum_r > peak_r:
                peak_r = cum_r
            dd_r = peak_r - cum_r
            if dd_r > max_dd_r:
                max_dd_r = dd_r
        ret_pct = cum_r * m1.RISK_PCT * 100.0
        dd_pct = max_dd_r * m1.RISK_PCT * 100.0
        ann_pct = ret_pct / span_yrs
        eq15_pct = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct
        avg_r = cum_r / n_t
        wr = len(wins) / n_t * 100.0
        pf = sum(wins) / max(sum(losses), 1e-6)
        return {
            "sum_r": round(cum_r, 2),
            "avg_r": round(avg_r, 4),
            "ann_ret_pct": round(ann_pct, 2),
            "max_dd_pct": round(dd_pct, 2),
            "eq15_ann_pct": round(eq15_pct, 2),
            "win_rate_pct": round(wr, 1),
            "profit_factor": round(pf, 2),
        }

    return {
        "n_trades": n_t,
        "span_years": round(span_yrs, 2),
        "gross": _curve("gross_r"),
        "net2t": _curve("net_2t_r"),
        "net_harsh": _curve("net_harsh_r"),
    }


def _eval_indep_tf_sum(
    by_cell: Dict[Tuple[str, str], Dict[str, Any]],
    syms: Sequence[str],
    tfs: Sequence[str],
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    """Run-155-style independent per-TF K=1 sum (no cross-TF mutual exclusion) with matched random."""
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
                    trs = o["acc_strats"].get(sk, [])
                    comb.extend(trs)
                    tf_sum += sum(float(t["net_2t_r"]) for t in trs)
            if tf_sum > 0.0:
                pos_tfs += 1
        full = _eval_union_curve(comb, m1.TS_2023_START, m1.TS_2024_END, d0, d1)
        h3 = _eval_union_curve(comb, m1.TS_2023_START, m1.TS_2024H2_START - 1, d0, min(d1, m1.TS_2024H2_START - 1))
        c1 = _eval_union_curve(comb, m1.TS_2024H2_START, m1.TS_2024_END, max(d0, m1.TS_2024H2_START), d1)
        ls = m3._split_long_short_summary(comb)

        seed_sums: List[float] = []
        seed_avgs: List[float] = []
        seed_harsh: List[float] = []
        for si in range(20):
            sc_tr: List[Dict[str, Any]] = []
            for sm in syms:
                for tf in tfs:
                    o = by_cell[(sm, tf)]
                    if not o.get("empty"):
                        sc_tr.extend(o["match_rand_seeds"].get(sk, [[] for _ in range(20)])[si])
            ev_s = _eval_union_curve(sc_tr, m1.TS_2023_START, m1.TS_2024_END, d0, d1)
            if ev_s.get("n_trades", 0) > 0:
                seed_sums.append(float(ev_s["net2t"]["sum_r"]))
                seed_avgs.append(float(ev_s["net2t"]["avg_r"]))
                seed_harsh.append(float(ev_s["net_harsh"]["sum_r"]))
            else:
                seed_sums.append(0.0)
                seed_avgs.append(0.0)
                seed_harsh.append(0.0)

        f_sum = float(full.get("net2t", {}).get("sum_r", 0.0)) if full.get("n_trades", 0) > 0 else 0.0
        beat_20 = sum(1 for sv in seed_sums if f_sum > sv)
        f_avg = float(full.get("net2t", {}).get("avg_r", 0.0)) if full.get("n_trades", 0) > 0 else 0.0
        mr_sum = round(float(np.median(seed_sums)), 2)
        mr_avg = round(float(np.median(seed_avgs)), 4)
        out[sk] = {
            "Full": full,
            "H3": h3,
            "C1": c1,
            "ls": ls,
            "pos_tfs": int(pos_tfs),
            "total_tfs": len(tfs),
            "match_rand": {
                "sum_2t": mr_sum,
                "avg_2t": mr_avg,
                "sum_harsh": round(float(np.median(seed_harsh)), 2),
            },
            "delta_sum_2t": round(f_sum - mr_sum, 2),
            "delta_avg_2t": round(f_avg - mr_avg, 4),
            "beat_match_20": int(beat_20),
            "z_seeds": _calc_seed_z(f_sum, seed_sums),
        }
    return out


def _pool_entry_loc(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    valid = [(sm, tf) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)]
    if not valid:
        return out
    for sk in ALL_KEYS:
        st = m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_strats"][sk] for c in valid]))
        m20 = [m2v2.finalize_entry_loc(m2v2.sum_entry_loc([by_cell[c]["el_match_rx"][sk][i] for c in valid])) for i in range(20)]
        mr = {b: m2v2.median_final_dict([sd[b] for sd in m20]) for b in st.keys()}
        deltas = {b: round(float(st[b]["avg_r"]) - float(mr[b]["avg_r"]), 4) for b in st.keys()}
        out[sk] = {"strat": st, "match_rand": mr, "deltas": deltas}
    return out


def _pool_zones(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    valid = [(sm, tf) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)]
    if not valid:
        return out
    for td in m2.TREND_DEFS:
        out[td] = {}
        for sk in ALL_KEYS:
            st = m2v2.finalize_zone_acc(m2v2.sum_zone_accs([by_cell[c]["z_strats"][td][sk] for c in valid]))
            m20 = [m2v2.finalize_zone_acc(m2v2.sum_zone_accs([by_cell[c]["z_match_rx"][td][sk][i] for c in valid])) for i in range(20)]
            mr = m2v2.median_final_dict(m20)
            out[td][sk] = {
                "strat": st,
                "match_rand": mr,
                "delta_with_avg_r": round(float(st["with_avg_r"]) - float(mr["with_avg_r"]), 4),
                "delta_out_avg_r": round(float(st["out_avg_r"]) - float(mr["out_avg_r"]), 4),
            }
    return out


def main() -> None:
    t0 = time.time()
    m1._patch_h25_exact()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    sc = run_self_checks()
    print(f"[MT4-005] P0 Self-checks PASS: {json.dumps(sc, ensure_ascii=False)}")

    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(worker_cell, tasks)

    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {(o["sym"], o["tf"]): o for o in outs}
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]] = {k: v["bar_meta"] for k, v in by_cell.items()}
    bar_metas_str: Dict[str, Any] = {f"{k[0]}|{k[1]}": v for k, v in bar_metas.items()}

    # Parity check vs MT4-003 JSON on B01_Old23_WTA_E0_U2 and B02_ZP_SubV_StepBE across all 12 cells
    m3_doc = json.loads((MT4_003_DIR / "results_mt4_003.json").read_text(encoding="utf-8"))
    map_m3 = {
        "B01_Old23_WTA_E0_U2": "WTA_E0_ZC3T_U2",
        "B02_ZP_SubV_StepBE": "ZP_SubV_StepBE",
    }
    max_t_diff = 0
    max_r_diff = 0.0
    sat_cnt = 0
    for (sym, tf), o in by_cell.items():
        if o.get("empty"):
            continue
        sat_cnt += sum(1 for v in o["sat_flags"].values() if v)
        for k5, k3 in map_m3.items():
            ev = m1.evaluate_mt4_account(
                o["raw_trades"][k5],
                m1.TS_2023_START,
                m1.TS_2024_END,
                bar_metas[(sym, tf)]["first_in_win_ts"],
                bar_metas[(sym, tf)]["last_in_win_ts"],
            )
            ref = m3_doc["cells"][f"{k3}|{sym}|{tf}"]["Full"]
            n_ref = int(ref.get("n_trades", 0))
            r_ref = float(ref["net2t"]["sum_r"]) if n_ref > 0 else 0.0
            n_cur = int(ev.get("n_trades", 0))
            r_cur = float(ev["net2t"]["sum_r"]) if n_cur > 0 else 0.0
            max_t_diff = max(max_t_diff, abs(n_cur - n_ref))
            max_r_diff = max(max_r_diff, abs(r_cur - r_ref))
    print(f"[MT4-005] MT4-003 Parity (B01/B02): max_trade_diff={max_t_diff}, max_sum2t_diff={max_r_diff:.6f}, sat_cells={sat_cnt}")
    if max_t_diff != 0 or max_r_diff > 0.01:
        raise AssertionError(f"MT4-003 parity failed: max_t_diff={max_t_diff}, max_r_diff={max_r_diff}")

    gz_path = RUN_DIR / "trades_mt4_005.jsonl.gz"
    exp_cnt = 0
    with gzip.open(gz_path, "wt", encoding="utf-8") as gz:
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                o = by_cell[(sym, tf)]
                if o.get("empty"):
                    continue
                for row in o["export_rows"]:
                    gz.write(json.dumps(row, ensure_ascii=False) + "\n")
                    exp_cnt += 1
    print(f"[MT4-005] Exported {exp_cnt} K=1 trades -> {gz_path.name}")

    # Shared-Sym K=1 Portfolios across universes x TF sets
    portfolios: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in (("All6TF", ALL6_TF), ("MTF_4TF", MTF_4TF)):
            pk = f"{scope}|{tf_name}"
            strats_out: Dict[str, Any] = {}
            for sk in ALL_KEYS:
                raw_sub = {(sm, tf): by_cell[(sm, tf)]["raw_trades"].get(sk, []) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                st_res = m3._eval_multi_tf_shared_k1(raw_sub, syms, tfs, bar_metas)
                m_sub = {(sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(sk, [[] for _ in range(20)]) for sm in syms for tf in tfs if not by_cell[(sm, tf)].get("empty", True)}
                mr_res = m3._eval_seeds_multi_tf_shared_k1(m_sub, syms, tfs, bar_metas)
                f_sum = float(st_res["Full"].get("net2t", {}).get("sum_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                f_avg = float(st_res["Full"].get("net2t", {}).get("avg_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                seeds_2t = mr_res["Full"].get("seeds_sum_2t", [])
                beat_20 = sum(1 for sv in seeds_2t if f_sum > sv)
                strats_out[sk] = {
                    "Full": st_res["Full"],
                    "H3": st_res["H3"],
                    "C1": st_res["C1"],
                    "ls": st_res["ls"],
                    "match_rand": mr_res,
                    "delta_sum_2t": round(f_sum - float(mr_res["Full"].get("sum_2t", 0.0)), 2),
                    "delta_avg_2t": round(f_avg - float(mr_res["Full"].get("avg_2t", 0.0)), 4),
                    "beat_match_20": int(beat_20),
                    "z_seeds": _calc_seed_z(f_sum, seeds_2t),
                }
            portfolios[pk] = {"strats": strats_out}

    # Independent per-TF Sum (Run-155 comparable view)
    indep_tf_sums: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in (("All6TF", ALL6_TF), ("MTF_4TF", MTF_4TF)):
            indep_tf_sums[f"{scope}|{tf_name}"] = _eval_indep_tf_sum(by_cell, syms, tfs, bar_metas)

    # Every (strat, scope, tf) cell across all 11 variants & XAU_OIL / XAUUSD / OILUSD x 5m..1d
    cells_out: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf in TFS_ORDER:
            for sk in ALL_KEYS:
                raw_sub = {(sm, tf): by_cell[(sm, tf)]["raw_trades"].get(sk, []) for sm in syms if not by_cell[(sm, tf)].get("empty", True)}
                st_res = m3._eval_multi_tf_shared_k1(raw_sub, syms, (tf,), bar_metas)
                m_sub = {(sm, tf): by_cell[(sm, tf)]["match_rand_seeds"].get(sk, [[] for _ in range(20)]) for sm in syms if not by_cell[(sm, tf)].get("empty", True)}
                mr_res = m3._eval_seeds_multi_tf_shared_k1(m_sub, syms, (tf,), bar_metas)
                f_sum = float(st_res["Full"].get("net2t", {}).get("sum_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                f_avg = float(st_res["Full"].get("net2t", {}).get("avg_r", 0.0)) if st_res["Full"].get("n_trades", 0) > 0 else 0.0
                seeds_2t = mr_res["Full"].get("seeds_sum_2t", [])
                beat_20 = sum(1 for sv in seeds_2t if f_sum > sv)
                cells_out[f"{sk}|{scope}|{tf}"] = {
                    "Full": st_res["Full"],
                    "H3": st_res["H3"],
                    "C1": st_res["C1"],
                    "ls": st_res["ls"],
                    "match_rand": mr_res,
                    "delta_sum_2t": round(f_sum - float(mr_res["Full"].get("sum_2t", 0.0)), 2),
                    "delta_avg_2t": round(f_avg - float(mr_res["Full"].get("avg_2t", 0.0)), 4),
                    "beat_match_20": int(beat_20),
                    "z_seeds": _calc_seed_z(f_sum, seeds_2t),
                }

    # D-70 2-Layer Entry-Location & T1_SwingATR Zone Attribution
    regimes: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in (("All6TF", ALL6_TF), ("MTF_4TF", MTF_4TF)):
            regimes[f"{scope}|{tf_name}"] = {
                "entry_loc": _pool_entry_loc(by_cell, syms, tfs),
                "zones": _pool_zones(by_cell, syms, tfs),
            }

    # Marginal Anatomy
    marginal_keys = (
        "Pass_NonCR_G14t",
        "Blk_CounterRiver_G14t",
        "Pass_Tangle_Only_G14t",
        "Added_Wave2Plus_NonCR_G14t",
        "Blk_G14t_By_U2",
        "Blk_G14t_By_U2H",
        "DrawerA_MA60_V01",
        "DrawerB_NonMA60_V01",
    )
    marginal: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_name, tfs in (("All6TF", ALL6_TF), ("MTF_4TF", MTF_4TF)):
            for mk in marginal_keys:
                trs: List[Dict[str, Any]] = []
                for sm in syms:
                    for tf in tfs:
                        o = by_cell[(sm, tf)]
                        if not o.get("empty"):
                            trs.extend(o["marg_raw"].get(mk, []))
                marginal[f"{scope}|{tf_name}|{mk}"] = m3._marginal_summary(trs)

    elapsed = round(time.time() - t0, 1)
    doc = {
        "run": "MT4-005",
        "lock_start": m1.LOCK_START_STR,
        "lock_end": m1.LOCK_END_STR,
        "vaults_opened": ["H3", "C1"],
        "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "config": {
            "look_count_h3_c1": 5,
            "look_count_prev": 4,
            "look_count_locked": 0,
            "init_equity": 1000000,
            "risk_pct": 0.5,
            "one_r_amount": 5000,
            "gate_small_min_ticks": 14.0,
            "gate_max_stop_atr": 2.5,
            "u_gate2_max_cr_pct": 12.0,
            "eq15_target_dd_pct": 15.0,
            "n_rand_seeds": 20,
            "trunc_points": 30,
            "sim_parity_limit": 50,
            "stepbe_timeout_bars": 48,
            "stepbe_arm1_r": 1.4,
            "stepbe_sl1_r": -0.35,
            "stepbe_arm2_r": 2.0,
            "stepbe_sl2_r": 0.15,
            "stepbe_sl2_ticks": 2.0,
            "wait3r_arm_r": 3.0,
            "wait3r_trail_atr": 3.0,
            "ma_river_periods": [120, 168, 300],
            "ma_zc510_periods": [3, 5, 10, 20, 35, 60],
            "min_warm_bars": 65,
            "max_warm_bars": 600,
            "min_trades_threshold": 30,
            "parity_max_diff": 0.01,
            "atr_min_floor_r": 0.5,
            "mt4_specs": m1.MT4_SPECS,
            "n_strats": len(ALL_KEYS),
            "n_tfs": len(ALL6_TF),
            "n_mtf_4tf": len(MTF_4TF),
        },
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "self_checks": sc,
        "parity_check": {
            "max_trade_diff": int(max_t_diff),
            "max_sum2t_diff": round(max_r_diff, 6),
            "passed": True,
        },
        "export_trade_count": int(exp_cnt),
        "saturated_cells_count": int(sat_cnt),
        "bar_metas": bar_metas_str,
        "portfolios": portfolios,
        "indep_tf_sums": indep_tf_sums,
        "cells": cells_out,
        "regimes": regimes,
        "marginal": marginal,
    }
    res_path = RUN_DIR / "results_mt4_005.json"
    res_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[MT4-005] Saved {res_path.name} in {elapsed}s")


if __name__ == "__main__":
    main()
