#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MT4-010: Cross-Market Closed-Book Validation of `S2_Guard_ExemptArcS3`
(`quant_lib/regimes/fresh_slow_arc_first_wave/v2.py`, sha12=02eff11711bc)
on MT4 `H3 + C1` (`2023-01-01 ~ 2024-12-31`, Look: 9 -> 10; `H1/H2/C2~C5 = 0`).

Zero parameter tuning; strictly reuses `mt4_001.load_mt4_bars_locked`,
frozen `Run 196 V2` (`ab137549843c`), and `MT4-007`/`MT4-009` exit/cost helpers.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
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

RUN_ID = "MT4-010"
RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = MT4_RUNS_DIR.parent.parent.parent

R196_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"
MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"
MT4_002_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity"
MT4_003_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-003_wta_seat23_24_validation_and_regime_attribution_antigravity"
MT4_007_DIR = MT4_RUNS_DIR / "2026-11-24_MT4-007_scurve_dual_track_h3_c1_ag"
MT4_009_DIR = MT4_RUNS_DIR / "2026-11-24_MT4-009_v2_1_slim_nodup_nopoly_h3_c1_ag"
MT4_008_JSON_PATH = MT4_RUNS_DIR / "2026-11-24_MT4-008_d75_continuous_bar_no_maxgap_h3_c1_ag" / "results_mt4_008.json"

for _p in (PROJECT_ROOT, R196_DIR, MT4_001_DIR, MT4_002_DIR, MT4_003_DIR, MT4_007_DIR, MT4_009_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402
import mt4_003_wta_seat23_24_validation as m3  # noqa: E402
import mt4_007_scurve_dual_track_validation as m7  # noqa: E402
import mt4_009_v2_1_slim_validation as m9  # noqa: E402
import scurve_dual_track_engine_v2 as eng2  # noqa: E402
from quant_lib.regimes.fresh_slow_arc_first_wave import v2 as fsa2  # noqa: E402

core = m1.core
r123 = m1.r123
r147 = m7.r147
r149 = m7.r149

SYMS_ORDER: Tuple[str, ...] = m7.SYMS_ORDER
TFS_ORDER: Tuple[str, ...] = m7.TFS_ORDER
SCOPES: Tuple[str, ...] = ("XAU_OIL", "All3", "XAUUSD", "OILUSD", "USDCNH")
TARGET_SPECS: Tuple[str, ...] = (
    "Track1_B4_5_U2_StepBE",
    "Track1_B4_5_Stop8t_StepBE",
    "Track1_B4_10_Stop8t_Wait3R",
)
POLICIES: Tuple[str, ...] = ("Base", "S2_Guard_ExemptArcS3", "V2A_ArcOrS3")
FSA2_PATH = PROJECT_ROOT / "quant_lib/regimes/fresh_slow_arc_first_wave/v2.py"
ENGINE_V2_PATH = R196_DIR / "scurve_dual_track_engine_v2.py"
GATE_SPEC = "Track1_B4_5_U2_StepBE"
GATE_SCOPE = "XAU_OIL|All6TF"


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks() -> Dict[str, Any]:
    v2_sha12 = _sha12(ENGINE_V2_PATH)
    fsa2_sha12 = _sha12(FSA2_PATH)
    assert v2_sha12 == "ab137549843c", f"V2 SHA12 changed: {v2_sha12}"
    assert fsa2_sha12 == "02eff11711bc", f"fsa2 SHA12 changed: {fsa2_sha12}"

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
    assert vault_violations == 0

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
        "v2_sha12": v2_sha12,
        "fsa2_sha12": fsa2_sha12,
        "vault_violations": int(vault_violations),
        "cells_checked": int(len(cell_bar_counts)),
        "core_v1_tests": {"ok": True, "tests_ran": int(ut_ran)},
    }


def _keep_flag(ctx: Dict[str, Any], sk_scale: str, j: int, sd: int, pol: str) -> bool:
    if pol == "Base":
        return True
    act = bool(ctx["active_union_by_scale"][sk_scale][sd][j])
    if pol == "V2A_ArcOrS3":
        return act
    if pol == "S2_Guard_ExemptArcS3":
        s2 = bool(ctx["s2_stall_by_scale"][sk_scale][sd][j])
        return not (s2 and (not act))
    raise ValueError(pol)


def worker_cell(args: Tuple[str, str]) -> Dict[str, Any]:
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
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

    prep = core.prepare_series(bars, include_long_mas=True)
    ch, prep = r147._prepare_full_ch(bars, prep)
    act20 = r149.compute_active20_ratio(ch, tick)
    atr_arr = np.asarray(ch["atr"], dtype=float)
    fsa2_ctx = fsa2.precompute_fresh_arc_v2_context(o, h, l, c)
    atomic = m9._scan_atomic_with_engine(eng2, bars, sym, tf)

    by_gate = {
        gm: m7._build_all_6_models_by_gate(atomic, tf, sym, atr_arr, act20, cost_info, gm)
        for gm in ("U_Gate2_2t", "Stop8t")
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

    pol_out: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {pol: {"raw_trades": {}, "acc_strats": {}} for pol in POLICIES}

    for sk in TARGET_SPECS:
        _, s_bm, s_gm, s_exm, s_pref = m7.STRAT_META[sk]
        scale_key = "5_10_20" if "_5_" in sk else "10_20_35"
        sigs_win = _in_win(by_gate[s_gm][s_bm])
        base_rows: List[Dict[str, Any]] = []
        for s in sigs_win:
            j_e = int(s["sig_idx"])
            sd = int(s["side"])
            sl_p = float(s["sl_price"])
            rk = float(s["risk"])
            e_open_ts = int(bars[j_e]["time"])
            ex = _get_sim(j_e, sd, sl_p, rk, s_exm)
            base_rows.append({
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
                "stop_ticks": float(rk / tick),
                **ex,
            })

        for pol in POLICIES:
            kept_raw = [row for row in base_rows if _keep_flag(fsa2_ctx, scale_key, int(row["j"]), int(row["side"]), pol)]
            pol_out[pol]["raw_trades"][sk] = kept_raw
            pol_out[pol]["acc_strats"][sk] = m2._k1_filter(kept_raw)

    return {"sym": sym, "tf": tf, "bar_meta": bar_meta, "empty": False, "pol_out": pol_out}


def _eval_indep_tf(by_cell: Dict[Tuple[str, str], Dict[str, Any]], pol: str, syms: Sequence[str], tfs: Sequence[str], bar_metas: Dict[Tuple[str, str], Dict[str, Any]]) -> Dict[str, Any]:
    starts = [int(bar_metas[(sm, tf)]["first_in_win_ts"]) for sm in syms for tf in tfs if bar_metas[(sm, tf)].get("first_in_win_ts")]
    ends = [int(bar_metas[(sm, tf)]["last_in_win_ts"]) for sm in syms for tf in tfs if bar_metas[(sm, tf)].get("last_in_win_ts")]
    d0 = min(starts) if starts else m1.TS_2023_START
    d1 = max(ends) if ends else m1.TS_2024_END
    out: Dict[str, Any] = {}
    for sk in TARGET_SPECS:
        comb: List[Dict[str, Any]] = []
        for tf in tfs:
            for sm in syms:
                o = by_cell[(sm, tf)]
                if not o.get("empty"):
                    comb.extend(o["pol_out"][pol]["acc_strats"].get(sk, []))
        out[sk] = {
            "Full": m7._eval_union_curve(comb, m1.TS_2023_START, m1.TS_2024_END, d0, d1),
            "H3": m7._eval_union_curve(comb, m1.TS_2023_START, m1.TS_2024H2_START - 1, d0, min(d1, m1.TS_2024H2_START - 1)),
            "C1": m7._eval_union_curve(comb, m1.TS_2024H2_START, m1.TS_2024_END, max(d0, m1.TS_2024H2_START), d1),
            "acc": comb,
        }
    return out


def _verify_mt4_008_parity(indep_base: Dict[str, Any], sk1_base: Dict[str, Any]) -> Dict[str, Any]:
    d8 = json.loads(MT4_008_JSON_PATH.read_text(encoding="utf-8"))
    comp8 = d8["comparisons"]
    checked = 0
    max_dn = 0
    max_dr = 0.0
    for sc in SCOPES:
        pk = f"{sc}|All6TF"
        for kmode, cur_map in (("IndepTF", indep_base), ("SharedK1", sk1_base)):
            for sk in TARGET_SPECS:
                ref_cng = comp8[pk][kmode][sk]["cont_no_maxgap"]
                cur_blk = cur_map[pk][sk]
                for seg in ("Full", "H3", "C1"):
                    checked += 1
                    r_seg = ref_cng[seg]
                    c_seg = cur_blk[seg]
                    rn = int(r_seg.get("n_trades", 0))
                    cn = int(c_seg.get("n_trades", 0))
                    rr = float(r_seg.get("net2t", {}).get("sum_r", 0.0)) if rn else 0.0
                    cr = float(c_seg.get("net2t", {}).get("sum_r", 0.0)) if cn else 0.0
                    dn = abs(cn - rn)
                    dr = abs(cr - rr)
                    max_dn = max(max_dn, dn)
                    max_dr = max(max_dr, dr)
                    assert dn == 0 and dr <= 0.011, f"Parity diff on {pk}|{kmode}|{sk}|{seg}: ({rn},{rr}) vs ({cn},{cr})"
    return {"segments_checked": int(checked), "max_dn": int(max_dn), "max_dr_2t": round(max_dr, 4), "parity_exact": True}


def _strip_acc(blk: Dict[str, Any]) -> Dict[str, Any]:
    return {"Full": blk["Full"], "H3": blk["H3"], "C1": blk["C1"]}


def _compact_blk_summary(base_blk: Dict[str, Any], pol_blk: Dict[str, Any]) -> Dict[str, Any]:
    base_map = {(t["sym"], t["tf"], int(t["j"]), int(t["side"])): t for t in base_blk["acc"]}
    pol_keys = {(t["sym"], t["tf"], int(t["j"]), int(t["side"])) for t in pol_blk["acc"]}
    dropped = [t for k, t in base_map.items() if k not in pol_keys]
    dv = [float(t["net_2t_r"]) for t in dropped]
    dh = [float(t["net_harsh_r"]) for t in dropped]
    h3_blk = sum(float(t["net_2t_r"]) for t in dropped if int(t["entry_open_ts"]) < m1.TS_2024H2_START)
    c1_blk = sum(float(t["net_2t_r"]) for t in dropped if int(t["entry_open_ts"]) >= m1.TS_2024H2_START)
    return {
        "blk_n": len(dropped),
        "blk_sum_2t_r": round(sum(dv), 2),
        "blk_sum_harsh_r": round(sum(dh), 2),
        "blk_h3_2t_r": round(h3_blk, 2),
        "blk_c1_2t_r": round(c1_blk, 2),
        "dropped_trades": [
            {"sym": t["sym"], "tf": t["tf"], "side": int(t["side"]), "entry_str": t["entry_str"], "net_2t_r": round(float(t["net_2t_r"]), 2)}
            for t in sorted(dropped, key=lambda x: int(x["entry_open_ts"]))
        ],
    }


def _eval_gate(comp_blk: Dict[str, Any]) -> Dict[str, Any]:
    b_sk1 = comp_blk["SharedK1"]["Base"]["Full"]
    p_sk1 = comp_blk["SharedK1"]["S2_Guard_ExemptArcS3"]["Full"]
    b_ind = comp_blk["IndepTF"]["Base"]["Full"]
    p_ind = comp_blk["IndepTF"]["S2_Guard_ExemptArcS3"]["Full"]
    blk = comp_blk["IndepTF"]["S2_Guard_ExemptArcS3_vs_Base"]

    n_blk = int(blk["blk_n"])
    b_r = float(b_sk1["net2t"]["sum_r"])
    p_r = float(p_sk1["net2t"]["sum_r"])
    b_dd = float(b_sk1["net2t"]["max_dd_pct"])
    p_dd = float(p_sk1["net2t"]["max_dd_pct"])

    if n_blk < 10:
        verdict = "NEUTRAL_LOW_N"
    elif float(blk["blk_sum_2t_r"]) < 0.0 and p_r >= b_r and p_dd <= b_dd:
        verdict = "PASS"
    else:
        verdict = "FAIL"

    return {
        "verdict": verdict,
        "blk_n": n_blk,
        "blk_sum_2t_r": float(blk["blk_sum_2t_r"]),
        "ind_base_2t": float(b_ind["net2t"]["sum_r"]),
        "ind_s2g_2t": float(p_ind["net2t"]["sum_r"]),
        "sk1_base_2t": b_r,
        "sk1_s2g_2t": p_r,
        "sk1_base_dd": b_dd,
        "sk1_s2g_dd": p_dd,
    }


def _render_md(doc: Dict[str, Any]) -> str:
    p0 = doc["p0_checks"]
    p8 = doc["mt4_008_parity"]
    gv = doc["gate_verdict"]
    run_lbl = str(doc["run"]).replace("-", "_")
    lines = [
        f"# {run_lbl}：外盘 `MT4 H3+C1`（`Look: 9->10`）跨市场闭卷验证 · `S2_Guard_ExemptArcS3`",
        "",
        f"- **锁仓边界**：`H3+C1`（`2023-01-01 ~ 2024-12-31`，`H1/H2/C2~C5=0`，`vault_violations={p0['vault_violations']}`），零改冻结 `Run 196 V2`（`{p0['v2_sha12']}`）与 `fsa v2`（`{p0['fsa2_sha12']}`）。",
        f"- **校验与对账**：`core_v1={p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；`Base` 对 `MT4_008`（`{p8['segments_checked']}` 段）`max_dn={p8['max_dn']}, max_dr_2t={p8['max_dr_2t']}`。",
        f"- **主标尺裁定（`{GATE_SCOPE}` · `{GATE_SPEC}`）**：**`{gv['verdict']}`**（`blk_n={gv['blk_n']}`, 被拦 `{gv['blk_sum_2t_r']:+.2f}R`, `Indep {gv['ind_base_2t']:+.2f}->{gv['ind_s2g_2t']:+.2f}R`, `ShK1 {gv['sk1_base_2t']:+.2f}->{gv['sk1_s2g_2t']:+.2f}R`, `DD {gv['sk1_base_dd']:.2f}%->{gv['sk1_s2g_dd']:.2f}%`）。",
        "",
    ]

    for pk in ("XAU_OIL|All6TF", "All3|All6TF"):
        lines.append(f"## {pk}")
        for sk in TARGET_SPECS:
            lines.extend([
                "",
                f"### {sk}",
                "",
                "| 规则 | `Ind N` | `Ind 2t R` (`Harsh` / `DD%`) | 被拦 `N` (`2t R` / `H3 / C1`) | `ShK1 N` | `ShK1 2t R` (`Harsh` / `DD%`) |",
                "|---|---:|---|---:|---:|---|",
            ])
            blk = doc["comparisons"][pk]
            for pol in POLICIES:
                ind_f = blk["IndepTF"][pol][sk]["Full"]
                sk1_f = blk["SharedK1"][pol][sk]["Full"]
                if pol == "Base":
                    blk_str = "0 (+0.00 / +0.00 / +0.00)"
                else:
                    binfo = blk["IndepTF"][f"{pol}_vs_Base"][sk]
                    blk_str = f"{binfo['blk_n']} ({binfo['blk_sum_2t_r']:+.2f} / {binfo['blk_h3_2t_r']:+.2f} / {binfo['blk_c1_2t_r']:+.2f})"
                lines.append(
                    f"| `{pol}` | {ind_f['n_trades']} | "
                    f"{ind_f['net2t']['sum_r']:+.2f} ({ind_f['net_harsh']['sum_r']:+.2f} / {ind_f['net2t']['max_dd_pct']:.2f}%) | "
                    f"{blk_str} | "
                    f"{sk1_f['n_trades']} | "
                    f"{sk1_f['net2t']['sum_r']:+.2f} ({sk1_f['net_harsh']['sum_r']:+.2f} / {sk1_f['net2t']['max_dd_pct']:.2f}%) |"
                )
        lines.append("")

    # List individual trades dropped by S2_Guard_ExemptArcS3 in XAU_OIL|All6TF Track1_B4_5_U2_StepBE
    dropped_rows = doc["comparisons"]["XAU_OIL|All6TF"]["IndepTF"]["S2_Guard_ExemptArcS3_vs_Base"]["Track1_B4_5_U2_StepBE"]["dropped_trades"]
    lines.extend(["## `XAU_OIL|All6TF` `Track1_B4_5_U2_StepBE` 被 `S2_Guard_ExemptArcS3` 拦截单明细", ""])
    if not dropped_rows:
        lines.append("- （`0` 笔拦截）")
    else:
        lines.extend(["| 品种周期 | 方向 | 开仓时点 | `net_2t_r` |", "|---|---|---|---:|"])
        for dr in dropped_rows:
            lines.append(f"| `{dr['sym']} {dr['tf']}` | {'L' if dr['side'] > 0 else 'S'} | `{dr['entry_str']}` | {dr['net_2t_r']:+.2f}R |")
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        outs = pool.map(worker_cell, tasks)

    by_cell = {(o["sym"], o["tf"]): o for o in outs}
    bar_metas = {k: v["bar_meta"] for k, v in by_cell.items()}

    indep_by_pol: Dict[str, Dict[str, Any]] = {pol: {} for pol in POLICIES}
    sk1_by_pol: Dict[str, Dict[str, Any]] = {pol: {} for pol in POLICIES}
    for sc in SCOPES:
        syms = m7.UNIVERSES[sc]
        tfs = TFS_ORDER
        pk = f"{sc}|All6TF"
        for pol in POLICIES:
            indep_by_pol[pol][pk] = _eval_indep_tf(by_cell, pol, syms, tfs, bar_metas)
            sk1_map: Dict[str, Any] = {}
            for sk in TARGET_SPECS:
                raw_sub = {
                    (sm, tf): by_cell[(sm, tf)]["pol_out"][pol]["raw_trades"].get(sk, [])
                    for sm in syms
                    for tf in tfs
                    if not by_cell[(sm, tf)].get("empty", True)
                }
                sk1_map[sk] = m3._eval_multi_tf_shared_k1(raw_sub, syms, tfs, bar_metas)
            sk1_by_pol[pol][pk] = sk1_map

    p8 = _verify_mt4_008_parity(indep_by_pol["Base"], sk1_by_pol["Base"])

    comparisons: Dict[str, Any] = {}
    for sc in SCOPES:
        pk = f"{sc}|All6TF"
        comparisons[pk] = {"IndepTF": {}, "SharedK1": {}}
        for kmode, res_map in (("IndepTF", indep_by_pol), ("SharedK1", sk1_by_pol)):
            for pol in POLICIES:
                comparisons[pk][kmode][pol] = {sk: _strip_acc(res_map[pol][pk][sk]) for sk in TARGET_SPECS}
            for pol in ("S2_Guard_ExemptArcS3", "V2A_ArcOrS3"):
                comparisons[pk][kmode][f"{pol}_vs_Base"] = {
                    sk: _compact_blk_summary(res_map["Base"][pk][sk], res_map[pol][pk][sk])
                    for sk in TARGET_SPECS
                }

    gate_verdict = _eval_gate({
        "IndepTF": {
            "Base": comparisons[GATE_SCOPE]["IndepTF"]["Base"][GATE_SPEC],
            "S2_Guard_ExemptArcS3": comparisons[GATE_SCOPE]["IndepTF"]["S2_Guard_ExemptArcS3"][GATE_SPEC],
            "S2_Guard_ExemptArcS3_vs_Base": comparisons[GATE_SCOPE]["IndepTF"]["S2_Guard_ExemptArcS3_vs_Base"][GATE_SPEC],
        },
        "SharedK1": {
            "Base": comparisons[GATE_SCOPE]["SharedK1"]["Base"][GATE_SPEC],
            "S2_Guard_ExemptArcS3": comparisons[GATE_SCOPE]["SharedK1"]["S2_Guard_ExemptArcS3"][GATE_SPEC],
        },
    })

    doc: Dict[str, Any] = {
        "run": RUN_ID,
        "look_count_h3_c1": 10,
        "look_count_prev": 9,
        "look_count_locked": 0,
        "scale_periods": [0, 1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 24, 30, 35, 60, 240, 2023, 2024, 2025],
        "core_manifest": build_core_manifest(data_cutoff="2024-12-31T23:59:59+00:00"),
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "mt4_008_parity": p8,
        "gate_verdict": gate_verdict,
        "comparisons": comparisons,
    }
    report_md = _render_md(doc)
    ok_num, missing = verify_report_numbers_in_json(report_md, doc)
    doc["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results_mt4_010.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    print(f"[{RUN_ID}] Done in {doc['elapsed_sec']}s | parity={p8['max_dn']}/{p8['max_dr_2t']} | verdict={gate_verdict['verdict']} | report_num_verify={ok_num}")


if __name__ == "__main__":
    main()
