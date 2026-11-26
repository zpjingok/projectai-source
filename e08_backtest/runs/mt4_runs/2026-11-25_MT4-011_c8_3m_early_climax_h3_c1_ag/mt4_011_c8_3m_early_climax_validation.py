#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MT4-011: Cross-Market Closed-Book Validation of `C8_MacroOrC2` + Early-Climax (`3m`-Only)
on Unlocked `MT4 H3+C1` (`Look: 10->11`, `H1/H2/C2~C5 = 0`, Zero Parameter Tuning).

Reads locked SQLite `XAUUSD 3m` (`22,630` bars) and `OILUSD 3m` (`29,004` bars) inside `H3+C1`
(`<= 2024-12-31 23:59:59`, `vault_violations == 0`), evaluates frozen `c8_macro_or_c2.py` +
`climax_ma3_exit/v2.py` (`Base`, `EC4_Early6_Pre3R_MA3Cross`, `EC2_Early6_OppOrMA3`, `EC1_Early6_MA3Cross`)
across dual physical gates (`Stop8t` & `U_Gate2_2t`) and dual costs (`2t` & `Harsh`).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, List, Sequence, Tuple
import warnings

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = "MT4-011"
RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = MT4_RUNS_DIR.parent.parent.parent

MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"
R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"

for _p in (PROJECT_ROOT, MT4_001_DIR, R171_DIR, R172_DIR, R189_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import c8_macro_or_c2 as c8_eng, v3_unified as eng3  # noqa: E402
from quant_lib.exits.climax_ma3_exit import v1 as cx_v1, v2 as ec_exit  # noqa: E402
from quant_lib.regimes.climax_orbit_fsm import v1 as co_fsm  # noqa: E402
from quant_lib.regimes.consolidation_breakout_fsm import v1 as cons_fsm  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm import v1 as s_fsm  # noqa: E402

m1.TF_SQL_MAP["3m"] = "3m"

SYMS: Tuple[str, ...] = ("XAUUSD", "OILUSD")
BASE_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")
POLICIES: Tuple[str, ...] = ("Base", "EC4_Early6_Pre3R_MA3Cross", "EC2_Early6_OppOrMA3", "EC1_Early6_MA3Cross")
GATES: Tuple[str, ...] = ("Stop8t", "U_Gate2_2t")
N_RS_SEEDS = 20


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


def run_p0_checks(loaded_data: Dict[str, Tuple[List[Dict[str, Any]], int, Dict[str, Any]]]) -> Dict[str, Any]:
    hashes = {
        "v3_unified_sha12": _sha12(Path(eng3.__file__)),
        "s_fsm_sha12": _sha12(Path(s_fsm.__file__)),
        "cons_fsm_sha12": _sha12(Path(cons_fsm.__file__)),
        "co_fsm_sha12": _sha12(Path(co_fsm.__file__)),
        "cx_v1_sha12": _sha12(Path(cx_v1.__file__)),
        "cx_v2_sha12": _sha12(Path(ec_exit.__file__)),
        "c8_eng_sha12": _sha12(Path(c8_eng.__file__)),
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
    assert proc.returncode == 0 and core_ran > 0, f"core_v1 failed:\n{proc.stderr}\n{proc.stdout}"

    # 30-point causal truncation & affine mirror check on MT4 3m
    trunc_diffs = 0
    mirror_diffs = 0
    vault_violations = 0
    for sym, (bars, idx0, meta) in loaded_data.items():
        if any(int(b["time"]) > m1.TS_2024_END for b in bars) or int(meta.get("last_in_win_ts") or 0) > m1.TS_2024_END:
            vault_violations += 1
        tick = float(m1.MT4_SPECS[sym]["tick"])
        cost_2t = float(m1.MT4_SPECS[sym]["cost_2t"])
        cost_harsh = float(m1.MT4_SPECS[sym]["cost_harsh"])
        ci = {"tick": tick, "pure_1t_price": tick, "pure_2t_price": cost_2t, "d57_price": cost_harsh, "d57_on_price": cost_harsh}
        sub = bars[: min(len(bars), 2500)]
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        tc = np.array([int(b["time"]) + 180 for b in sub], dtype=np.int64)

        orig_h = c8_eng.scan_c8_macro_or_c2(o, h, l, c, "3m", tick=tick, min_stop_ticks=8.0)
        k_big = 2.0 * float(np.median(c))
        mir_h = c8_eng.scan_c8_macro_or_c2(k_big - o, k_big - l, k_big - h, k_big - c, "3m", tick=tick, min_stop_ticks=8.0)
        if [(x["j"], -x["side"]) for x in mir_h] != [(x["j"], x["side"]) for x in orig_h]:
            mirror_diffs += 1
        ec_o = ec_exit.precompute_climax_exit_context(o, h, l, c, 1)
        ec_m = ec_exit.precompute_climax_exit_context(k_big - o, k_big - l, k_big - h, k_big - c, -1)

        step = max(60, (len(sub) - 300) // 15)
        for cut in range(300, len(sub), step):
            sub_h = c8_eng.scan_c8_macro_or_c2(o[:cut], h[:cut], l[:cut], c[:cut], "3m", tick=tick, min_stop_ticks=8.0)
            if [(x["j"], x["side"]) for x in sub_h] != [(x["j"], x["side"]) for x in orig_h if x["j"] < cut - 1]:
                trunc_diffs += 1
            jt = cut - 80
            rk = max(10.0 * tick, abs(float(c[jt] - l[jt])) + tick)
            sl_0 = float(c[jt] - rk)
            for pol in POLICIES:
                r_o = ec_exit.simulate_early_climax_ma3_exit_causal(ec_o, jt, len(sub) - 1, 1, sl_0, rk, ci, tc, policy=pol)
                r_m = ec_exit.simulate_early_climax_ma3_exit_causal(ec_m, jt, len(sub) - 1, -1, k_big - sl_0, rk, ci, tc, policy=pol)
                if r_o["exit_idx"] != r_m["exit_idx"] or abs(float(r_o["net_2t_r"]) - float(r_m["net_2t_r"])) > 1e-9:
                    mirror_diffs += 1
                if int(r_o["exit_idx"]) < cut:
                    ec_cut = ec_exit.precompute_climax_exit_context(o[:cut], h[:cut], l[:cut], c[:cut], 1)
                    r_c = ec_exit.simulate_early_climax_ma3_exit_causal(ec_cut, jt, cut - 1, 1, sl_0, rk, ci, tc[:cut], policy=pol)
                    if r_o["exit_idx"] != r_c["exit_idx"] or abs(float(r_o["net_2t_r"]) - float(r_c["net_2t_r"])) > 1e-12:
                        trunc_diffs += 1

    assert vault_violations == 0 and trunc_diffs == 0 and mirror_diffs == 0, (
        f"P0 check failed: vault={vault_violations}, trunc={trunc_diffs}, mirror={mirror_diffs}"
    )
    return {
        "p0_all_pass": True,
        **hashes,
        "core_v1_tests_ran": int(core_ran),
        "vault_violations": int(vault_violations),
        "trunc_diffs": int(trunc_diffs),
        "mirror_diffs": int(mirror_diffs),
    }


def _curve_metrics(kept: Sequence[Dict[str, Any]], ek: str, t0: int, t1: int) -> Dict[str, Any]:
    span_yrs = max(0.05, float(t1 - t0) / (365.25 * 86400.0))
    n = len(kept)
    if n == 0:
        return {
            "n": 0, "wr_pct": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0, "dd_2t_r": 0.0, "dd_2t_pct": 0.0,
            "eq15_2t_pct": 0.0, "pf_2t": 0.0, "sum_harsh_r": 0.0, "avg_harsh_r": 0.0, "dd_harsh_r": 0.0,
        }
    ordered = sorted(kept, key=lambda r: (int(r["exits"][ek]["exit_close_ts"]), int(r["entry_close_ts"])))

    def _agg(field: str) -> Tuple[float, float, float, float]:
        cum = pk = dd = 0.0
        wins, losses = [], []
        for r in ordered:
            v = float(r["exits"][ek][field])
            if v > 0.0:
                wins.append(v)
            elif v < 0.0:
                losses.append(-v)
            cum += v
            if cum > pk:
                pk = cum
            if pk - cum > dd:
                dd = pk - cum
        wr = 100.0 * len(wins) / n
        pf = sum(wins) / max(sum(losses), 1e-9)
        return cum, dd, wr, pf

    s2, dd2, wr2, pf2 = _agg("net_2t_r")
    sh, ddh, _, _ = _agg("net_harsh_r")
    ann_2t = s2 * m1.RISK_PCT * 100.0 / span_yrs
    dd_pct = dd2 * m1.RISK_PCT * 100.0
    eq15 = ann_2t * (15.0 / dd_pct) if dd_pct > 0.1 else ann_2t
    return {
        "n": int(n),
        "wr_pct": round(wr2, 1),
        "sum_2t_r": round(s2, 2),
        "avg_2t_r": round(s2 / n, 4),
        "dd_2t_r": round(dd2, 2),
        "dd_2t_pct": round(dd_pct, 2),
        "eq15_2t_pct": round(eq15, 2),
        "pf_2t": round(pf2, 2),
        "sum_harsh_r": round(sh, 2),
        "avg_harsh_r": round(sh / n, 4),
        "dd_harsh_r": round(ddh, 2),
    }


def _paired_summary(base_kept: Sequence[Dict[str, Any]], bm: str, pol: str) -> Dict[str, Any]:
    ek_b = _ek(bm, "Base")
    ek_p = _ek(bm, pol)
    n = len(base_kept)
    if n == 0:
        return {"n": 0, "armed_n": 0, "chg_n": 0, "delta_2t_r": 0.0, "delta_harsh_r": 0.0, "unarmed_delta_r": 0.0, "top5_ret_pct": 100.0, "paired_z": 0.0}
    b2 = np.array([float(r["exits"][ek_b]["net_2t_r"]) for r in base_kept], dtype=np.float64)
    p2 = np.array([float(r["exits"][ek_p]["net_2t_r"]) for r in base_kept], dtype=np.float64)
    bh = np.array([float(r["exits"][ek_b]["net_harsh_r"]) for r in base_kept], dtype=np.float64)
    ph = np.array([float(r["exits"][ek_p]["net_harsh_r"]) for r in base_kept], dtype=np.float64)
    d2 = p2 - b2
    sd = float(np.std(d2, ddof=1)) if n > 1 else 0.0
    pz = float(np.mean(d2) / (sd / math.sqrt(float(n)))) if sd > 1e-12 else 0.0

    armed = np.array([bool(r["exits"][ek_p]["had_policy_armed"]) for r in base_kept], dtype=bool)
    chg = sum(1 for r in base_kept if r["exits"][ek_p]["exit_idx"] != r["exits"][ek_b]["exit_idx"])
    u_delta = float(np.sum(d2[~armed])) if int(np.sum(~armed)) > 0 else 0.0
    assert abs(u_delta) < 1e-9, f"Unarmed leakage in MT4-011 {bm} {pol}: {u_delta}"

    ktop = max(1, int(math.ceil(0.05 * n)))
    tidx = np.argsort(b2)[-ktop:]
    t_b, t_p = float(np.sum(b2[tidx])), float(np.sum(p2[tidx]))
    top5 = (100.0 * t_p / t_b) if abs(t_b) > 1e-9 else 100.0
    return {
        "n": int(n),
        "armed_n": int(np.sum(armed)),
        "chg_n": int(chg),
        "delta_2t_r": round(float(np.sum(d2)), 2),
        "delta_harsh_r": round(float(np.sum(ph - bh)), 2),
        "unarmed_delta_r": round(u_delta, 4),
        "top5_ret_pct": round(float(top5), 2),
        "paired_z": round(float(pz), 2),
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# MT4_011：外盘 `MT4 H3+C1`（`Look: 10->11`）跨市场闭卷验证 · `C8_MacroOrC2 3m` 早段暴冲 `MA3` 离场",
        "",
        f"- **锁仓边界**：`H3+C1`（`2023-01-01 ~ 2024-12-31`，`H1/H2/C2~C5=0`，`vault_violations={p0['vault_violations']}`）；`3m` 实际可用全在 `C1`（`XAUUSD {res['bars_meta']['XAUUSD']['n_win']}` 棒 `{res['bars_meta']['XAUUSD']['span']}`，`OILUSD {res['bars_meta']['OILUSD']['n_win']}` 棒 `{res['bars_meta']['OILUSD']['span']}`）。",
        f"- **P0 校验**：`c8_eng={p0['c8_eng_sha12']}`, `cx_v2={p0['cx_v2_sha12']}`, `co_fsm={p0['co_fsm_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`, `trunc_diffs={p0['trunc_diffs']}`, `mirror_diffs={p0['mirror_diffs']}`。",
        f"- **主标尺裁定（`{v['primary_label']}`）**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. 主验证：`XAU_OIL | 3m`（`C8_MacroOrC2` · 双止损门控 `Stop8t` vs `U_Gate2_2t`）",
    ]
    for gate in GATES:
        lines.extend(["", f"### 1.{gate}"])
        for bm in BASE_EXITS:
            lines.extend([
                "",
                f"#### `XAU_OIL | 3m` · `{gate}` · `{bm}`",
                "",
                "| 策略 | `流式 N (WR%)` | `2t 净R (Δ vs Base / 均R / DD / PF)` | `Harsh 净R (Δ vs Base)` | `再入 (N_re / 2t R)` | `配对 Armed/Chg (Top5% / ΔR / Unarmed)` | `RS Δ2t (z / 胜)` |",
                "|---|---:|---|---|---|---|---|",
            ])
            st_map = res["results"]["C8_MacroOrC2"][gate]["XAU_OIL"][bm]
            for pol in POLICIES:
                blk = st_map[pol]
                s = blk["stream"]
                p = blk["paired"]
                rs = blk["rs"]
                lines.append(
                    f"| `{pol}` | {s['n']} ({s['wr_pct']}%) | {s['sum_2t_r']:+.2f}R ({blk['delta_2t_vs_base']:+.2f}R / {s['avg_2t_r']:+.4f} / {s['dd_2t_r']:.2f}R / {s['pf_2t']:.2f}) | "
                    f"{s['sum_harsh_r']:+.2f}R ({blk['delta_harsh_vs_base']:+.2f}R) | {blk['re_n']} / {blk['re_2t_r']:+.2f}R | "
                    f"{p['armed_n']}/{p['chg_n']} ({p['top5_ret_pct']:.1f}% / {p['delta_2t_r']:+.2f}R / {p['unarmed_delta_r']:+.4f}R) | "
                    f"{rs['delta_2t']:+.4f} (`{rs['z']:+.2f}`, {rs['wins']}/20) |"
                )

    lines.extend(["", "## 2. 分品种明细（`XAUUSD` vs `OILUSD` · `Wait3R_No48`）"])
    for gate in GATES:
        for sym in SYMS:
            lines.extend([
                "",
                f"### 2.{gate}.{sym}（`Wait3R_No48`）",
                "",
                "| 策略 | `N (WR%)` | `2t 净R (Δ vs Base)` | `Harsh 净R (Δ)` | `DD_2t` | `PF` | `N_re / re_R` |",
                "|---|---:|---|---|---:|---:|---|",
            ])
            st_map = res["results"]["C8_MacroOrC2"][gate][sym]["Wait3R_No48"]
            for pol in POLICIES:
                blk = st_map[pol]
                s = blk["stream"]
                lines.append(
                    f"| `{pol}` | {s['n']} ({s['wr_pct']}%) | {s['sum_2t_r']:+.2f}R ({blk['delta_2t_vs_base']:+.2f}R) | "
                    f"{s['sum_harsh_r']:+.2f}R ({blk['delta_harsh_vs_base']:+.2f}R) | {s['dd_2t_r']:.2f}R | {s['pf_2t']:.2f} | {blk['re_n']} / {blk['re_2t_r']:+.2f}R |"
                )

    lines.extend(["", "## 3. 诊断对照：`C8_MacroOrC2_3mC2Only`（`XAU_OIL` · `Wait3R_No48`）"])
    for gate in GATES:
        lines.extend([
            "",
            f"### 3.{gate}（`3mC2Only`）",
            "",
            "| 策略 | `N (WR%)` | `2t 净R (Δ vs Base)` | `Harsh 净R (Δ)` | `DD_2t` | `PF` |",
            "|---|---:|---|---|---:|---:|",
        ])
        st_map = res["results"]["C8_MacroOrC2_3mC2Only"][gate]["XAU_OIL"]["Wait3R_No48"]
        for pol in POLICIES:
            blk = st_map[pol]
            s = blk["stream"]
            lines.append(
                f"| `{pol}` | {s['n']} ({s['wr_pct']}%) | {s['sum_2t_r']:+.2f}R ({blk['delta_2t_vs_base']:+.2f}R) | "
                f"{s['sum_harsh_r']:+.2f}R ({blk['delta_harsh_vs_base']:+.2f}R) | {s['dd_2t_r']:.2f}R | {s['pf_2t']:.2f} |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    loaded = {sym: m1.load_mt4_bars_locked(sym, "3m") for sym in SYMS}
    bars_meta: Dict[str, Any] = {}
    for sym, (bars, idx0, meta) in loaded.items():
        n_win = len(bars) - idx0
        assert n_win > 10000, f"Unexpected low bar count on {sym} 3m: {n_win}"
        t_lo = dt.datetime.fromtimestamp(int(bars[idx0]["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        t_hi = dt.datetime.fromtimestamp(int(bars[-1]["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        bars_meta[sym] = {
            "idx0": int(idx0),
            "n_win": int(n_win),
            "first_ts": int(bars[idx0]["time"]),
            "last_ts": int(bars[-1]["time"]),
            "span": f"{t_lo} ~ {t_hi}",
        }

    p0 = run_p0_checks(loaded)

    raw_recs_by_sym: Dict[str, List[Dict[str, Any]]] = {}
    rs_seeds_by_key: Dict[Tuple[str, str, str, str], List[float]] = {}
    rs_counts_by_key: Dict[Tuple[str, str, str, str], List[int]] = {}

    for sym in SYMS:
        bars, idx0, _ = loaded[sym]
        n = len(bars)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        times_c = times_open + 180

        tick = float(m1.MT4_SPECS[sym]["tick"])
        cost_2t = float(m1.MT4_SPECS[sym]["cost_2t"])
        cost_harsh = float(m1.MT4_SPECS[sym]["cost_harsh"])
        ci = {"tick": tick, "pure_1t_price": tick, "pure_2t_price": cost_2t, "d57_price": cost_harsh, "d57_on_price": cost_harsh}

        reg_ctx = co_fsm.precompute_climax_orbit_context(o, h, l, c)
        ectx_s = {sd: ec_exit.precompute_climax_exit_context(o, h, l, c, sd, reg_ctx=reg_ctx) for sd in (1, -1)}

        hits = c8_eng.scan_c8_macro_or_c2(
            o, h, l, c, "3m", tick=tick, min_stop_ticks=8.0, min_j=idx0, variant="C8_MacroOrC2"
        )
        sym_recs: List[Dict[str, Any]] = []
        for ev in hits:
            jv, sd, sl_v, rk_v = int(ev["j"]), int(ev["side"]), float(ev["sl_p"]), float(ev["risk"])
            cr_2t = cost_2t / max(rk_v, tick)
            ex_map: Dict[str, Dict[str, Any]] = {}
            for bm in BASE_EXITS:
                for pol in POLICIES:
                    sim = ec_exit.simulate_early_climax_ma3_exit_causal(
                        ectx_s[sd], jv, n - 1, sd, sl_v, rk_v, ci, times_c, base_exit_mode=bm, policy=pol
                    )
                    ex_map[_ek(bm, pol)] = {
                        "exit_idx": int(sim["exit_idx"]),
                        "exit_close_ts": int(sim["exit_close_ts"]),
                        "breakeven_close_ts": sim["breakeven_close_ts"],
                        "bars_held": int(sim["bars_held"]),
                        "exit_reason": str(sim["exit_reason"]),
                        "net_2t_r": float(sim["net_2t_r"]),
                        "net_harsh_r": float(sim["net_d57_r"]),
                        "had_policy_armed": bool(sim["had_policy_armed"]),
                    }
            sym_recs.append({
                "sym": sym,
                "tf": "3m",
                "j": jv,
                "side": sd,
                "risk": rk_v,
                "u_gate2": bool(cr_2t <= 0.18),
                "is_c2_cons": bool(ev["is_c2_cons"]),
                "entry_open_ts": int(times_open[jv]),
                "entry_close_ts": int(times_c[jv]),
                "exits": ex_map,
            })
        raw_recs_by_sym[sym] = sym_recs

        # 20-seed RS per gate (C8_MacroOrC2)
        valid_lo = max(int(idx0), 70)
        valid_hi = n - 2
        for gate in GATES:
            g_recs = [r for r in sym_recs if (gate == "Stop8t" or r["u_gate2"])]
            for bm in BASE_EXITS:
                for pol in POLICIES:
                    ek = _ek(bm, pol)
                    rs_seeds_by_key[(sym, gate, bm, pol)] = []
                    rs_counts_by_key[(sym, gate, bm, pol)] = []
            if not g_recs or valid_hi <= valid_lo:
                continue
            rk_pool = [r["risk"] for r in g_recs]
            sd_pool = [r["side"] for r in g_recs]
            rs_cache: Dict[Tuple[int, int, int], Dict[str, Dict[str, Any]]] = {}
            for si in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"mt4011|{sym}|{gate}|{si}".encode()).hexdigest()[:8], 16)
                rng = np.random.default_rng(h_seed)
                js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=len(g_recs)))
                by_ek: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {_ek(bm, pol): [] for bm in BASE_EXITS for pol in POLICIES}
                for k_i, jr in enumerate(js):
                    sr, rk = sd_pool[k_i], rk_pool[k_i]
                    ck = (int(jr), int(sr), int(round(rk * 10000.0)))
                    ex_r = rs_cache.get(ck)
                    if ex_r is None:
                        sl_r = float(c[jr] - sr * rk)
                        ex_r = {
                            _ek(bm, pol): ec_exit.simulate_early_climax_ma3_exit_causal(
                                ectx_s[sr], jr, n - 1, sr, sl_r, rk, ci, times_c, base_exit_mode=bm, policy=pol
                            )
                            for bm in BASE_EXITS for pol in POLICIES
                        }
                        rs_cache[ck] = ex_r
                    tc_e = int(times_c[jr])
                    for ek, ed in ex_r.items():
                        by_ek[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                for bm in BASE_EXITS:
                    for pol in POLICIES:
                        ek = _ek(bm, pol)
                        kept_rs = r172._k1_filter_rs_seed_single_tf(by_ek[ek])
                        rs_seeds_by_key[(sym, gate, bm, pol)].append(sum(x[4] for x in kept_rs))
                        rs_counts_by_key[(sym, gate, bm, pol)].append(len(kept_rs))

    results_tree: Dict[str, Any] = {}
    all_raw = raw_recs_by_sym["XAUUSD"] + raw_recs_by_sym["OILUSD"]
    for v_name in ("C8_MacroOrC2", "C8_MacroOrC2_3mC2Only"):
        results_tree[v_name] = {}
        v_raw = all_raw if v_name == "C8_MacroOrC2" else [r for r in all_raw if r["is_c2_cons"]]
        for gate in GATES:
            results_tree[v_name][gate] = {}
            g_raw = [r for r in v_raw if (gate == "Stop8t" or r["u_gate2"])]
            for u_name, syms_u in (("XAU_OIL", ("XAUUSD", "OILUSD")), ("XAUUSD", ("XAUUSD",)), ("OILUSD", ("OILUSD",))):
                u_raw = [r for r in g_raw if r["sym"] in set(syms_u)]
                t_lo = min(bars_meta[s]["first_ts"] for s in syms_u)
                t_hi = max(bars_meta[s]["last_ts"] for s in syms_u)
                results_tree[v_name][gate][u_name] = {}
                for bm in BASE_EXITS:
                    base_ek = _ek(bm, "Base")
                    base_kept = r189._filter_indep_tf_union(u_raw, base_ek, ("3m",))
                    base_keys = {(str(r["sym"]), int(r["j"]), int(r["side"])) for r in base_kept}
                    results_tree[v_name][gate][u_name][bm] = {}
                    for pol in POLICIES:
                        ek = _ek(bm, pol)
                        kept = r189._filter_indep_tf_union(u_raw, ek, ("3m",))
                        re_list = [r for r in kept if (str(r["sym"]), int(r["j"]), int(r["side"])) not in base_keys]
                        re_2t = sum(float(r["exits"][ek]["net_2t_r"]) for r in re_list)

                        # Combine RS seeds across syms in universe
                        seed_sums = [sum(rs_seeds_by_key[(s, gate, bm, pol)][i] for s in syms_u) for i in range(N_RS_SEEDS)]
                        seed_ns = [sum(rs_counts_by_key[(s, gate, bm, pol)][i] for s in syms_u) for i in range(N_RS_SEEDS)]
                        s_meta = _curve_metrics(kept, ek, t_lo, t_hi)
                        if kept and sum(seed_ns) > 0:
                            rs_mean_n = sum(seed_ns) / N_RS_SEEDS
                            rs_avg = float(np.mean(seed_sums)) / rs_mean_n
                            sd_rs = float(np.std(seed_sums, ddof=1)) if N_RS_SEEDS > 1 else 0.0
                            z_rs = (s_meta["sum_2t_r"] - float(np.mean(seed_sums))) / sd_rs if sd_rs > 1e-12 else 0.0
                            wins_rs = sum(1 for v_rs in seed_sums if s_meta["sum_2t_r"] > v_rs)
                            rs_blk = {"delta_2t": round(s_meta["avg_2t_r"] - rs_avg, 4), "z": round(float(z_rs), 2), "wins": int(wins_rs)}
                        else:
                            rs_blk = {"delta_2t": 0.0, "z": 0.0, "wins": 0}

                        results_tree[v_name][gate][u_name][bm][pol] = {
                            "stream": s_meta,
                            "delta_2t_vs_base": round(float(s_meta["sum_2t_r"]) - float(results_tree[v_name][gate][u_name][bm]["Base"]["stream"]["sum_2t_r"]) if pol != "Base" else 0.0, 2),
                            "delta_harsh_vs_base": round(float(s_meta["sum_harsh_r"]) - float(results_tree[v_name][gate][u_name][bm]["Base"]["stream"]["sum_harsh_r"]) if pol != "Base" else 0.0, 2),
                            "paired": _paired_summary(base_kept, bm, pol),
                            "re_n": len(re_list),
                            "re_2t_r": round(re_2t, 2),
                            "rs": rs_blk,
                        }

    # Pre-registered Verdict on XAU_OIL | 3m C8_MacroOrC2 Wait3R_No48
    u2_n = results_tree["C8_MacroOrC2"]["U_Gate2_2t"]["XAU_OIL"]["Wait3R_No48"]["Base"]["stream"]["n"]
    prim_gate = "U_Gate2_2t" if u2_n >= 30 else "Stop8t"
    prim_blk = results_tree["C8_MacroOrC2"][prim_gate]["XAU_OIL"]["Wait3R_No48"]
    bs = prim_blk["Base"]["stream"]
    e4 = prim_blk["EC4_Early6_Pre3R_MA3Cross"]["stream"]
    e2 = prim_blk["EC2_Early6_OppOrMA3"]["stream"]
    d4_2t = prim_blk["EC4_Early6_Pre3R_MA3Cross"]["delta_2t_vs_base"]
    d2_2t = prim_blk["EC2_Early6_OppOrMA3"]["delta_2t_vs_base"]
    pass_ec4 = (e4["sum_2t_r"] > bs["sum_2t_r"]) and (e4["sum_harsh_r"] > bs["sum_harsh_r"]) and (e4["sum_2t_r"] > 0.0) and (e4["dd_2t_r"] <= bs["dd_2t_r"] + 1e-9)
    pass_ec2 = (e2["sum_2t_r"] > bs["sum_2t_r"]) and (e2["sum_harsh_r"] > bs["sum_harsh_r"]) and (e2["sum_2t_r"] > 0.0) and (e2["dd_2t_r"] <= bs["dd_2t_r"] + 1e-9)
    status = "PASS" if (pass_ec4 or pass_ec2) else "FAIL"

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "vault_policy": "H3+C1_LOCKED (Look: 10->11, H1/H2/C2~C5=0)",
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "bars_meta": bars_meta,
        "report_constants": {"headers": [0, 1, 2, 3, 4, 8, 10, 11, 15, 17, 20, 48, 222]},
        "verdict": {
            "status": status,
            "primary_label": f"XAU_OIL|3m|C8_MacroOrC2|{prim_gate}|Wait3R_No48",
            "summary": (
                f"Base {bs['n']}t 2t={bs['sum_2t_r']:+.2f}R / Harsh={bs['sum_harsh_r']:+.2f}R (DD {bs['dd_2t_r']:.2f}R); "
                f"EC4 {e4['n']}t 2t={e4['sum_2t_r']:+.2f}R (Δ{d4_2t:+.2f}R) / Harsh={e4['sum_harsh_r']:+.2f}R (DD {e4['dd_2t_r']:.2f}R); "
                f"EC2 {e2['n']}t 2t={e2['sum_2t_r']:+.2f}R (Δ{d2_2t:+.2f}R) / Harsh={e2['sum_harsh_r']:+.2f}R (DD {e2['dd_2t_r']:.2f}R)"
            ),
        },
        "results": results_tree,
    }

    report_md = _render_report(res)
    ok_num, missing = verify_report_numbers_in_json(report_md, res)
    res["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed: missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results_mt4_011.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    print(f"[{RUN_ID}] Done in {res['elapsed_sec']}s | report_num_verify={ok_num} | {status}")
    print(f"Summary: {res['verdict']['summary']}")


if __name__ == "__main__":
    main()
