#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 223 (Explore · C8_MacroOrC2 Drawdown & Negative Contribution Attribution):
  Decomposes `C8_MacroOrC2` (and `C8_MacroOrC2_3mC2Only`) on `Design_2025_2026 ONLY`
  (domestic 15 continuous contracts × 10 TFs including 3m, `Val_Look=0, MT4_Look=0`)
  under fixed `StepBE_No48` and `Wait3R_No48`:
    1. Global MaxDD Peak-to-Trough Window Anatomy (`All_10TF IndepTF`, sorted by
       `exit_close_ts, entry_close_ts` matching `r189` / `run222`) + Top-3 DD episodes.
    2. Per-Timeframe (`10` TFs + `3m (C2Only)`) full metrics + exact PnL inside the
       global worst DD window (`DD_Win_R`, summing identically to `-max_dd_2t_r`).
    3. Per-Symbol (`15` symbols) breakdown + Top-10 worst `Symbol × TF` cells.
    4. Structural Decomposition: winning triad (`10_20_35 / 5_10_20 / 20_35_60`),
       regime bucket (`WithMacro_NoC2 / WithMacro_AndC2 / SwingTrans_C2 / MacroTF_Wave1`),
       subtype (`SHALLOW_S / DEEP_S`), and side (`Long / Short`).
    5. Leave-One-TF-Out (`LOTO`) + Clean Structural TF-Subset Ablations (with `Eq15%`,
       `ShK1`, and `20`-seed `RS` controls).

  Strictly read-only on `v3_unified.py`, `single_ma_s_fsm/v1.py`,
  `consolidation_breakout_fsm/v1.py`, `Run 196 V2`, `live_monitor/`, `Val_Pre2025`, and `MT4`.
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 223
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]
R222_RESULTS = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore/results.json"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R219_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_219_scurve_v3_calibrated_slowline_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R219_DIR, R222_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run219_scurve_v3_calibrated_slowline as r219  # noqa: E402

from quant_lib.entries.s_curve import v3_unified as eng3  # noqa: E402
from quant_lib.regimes.consolidation_breakout_fsm import v1 as cons_fsm  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm import v1 as s_fsm  # noqa: E402

r189.TF_PRIORITY_SHARED["3m"] = 9

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_9TFS: Tuple[str, ...] = tuple(r189.ALL_TFS)
ALL_10TFS: Tuple[str, ...] = ("3m",) + ALL_9TFS
MACRO_TFS: Tuple[str, ...] = ("240m", "1d", "2d")
INTRADAY_TFS: frozenset[str] = frozenset(("3m", "5m", "10m", "15m", "30m", "60m", "120m"))
UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = int(r189.N_RS_SEEDS)
PRIMARY_EXITS: Tuple[str, str] = ("StepBE_No48", "Wait3R_No48")
TRIADS: Tuple[str, str, str] = ("10_20_35", "5_10_20", "20_35_60")

TZ_BJ = timezone(timedelta(hours=8))


def _ts_bj(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), tz=TZ_BJ).strftime("%Y-%m-%d %H:%M")


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def run_p0_checks() -> Dict[str, Any]:
    v3_sha = _sha12(Path(eng3.__file__))
    fsm_sha = _sha12(Path(s_fsm.__file__))
    cons_sha = _sha12(Path(cons_fsm.__file__))
    assert v3_sha == "eaa55dc5a5ad", f"Unexpected V3 sha12={v3_sha}"
    assert fsm_sha == "eb60a34b80cd", f"Unexpected s_fsm sha12={fsm_sha}"
    assert cons_sha == "f22a3c27aa65", f"Unexpected cons_fsm sha12={cons_sha}"

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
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
    assert proc.returncode == 0 and ran > 0, f"core_v1 tests failed:\n{proc.stderr}\n{proc.stdout}"
    return {
        "p0_all_pass": True,
        "v3_unified_sha12": v3_sha,
        "s_fsm_sha12": fsm_sha,
        "cons_fsm_sha12": cons_sha,
        "core_v1_tests_ran": int(ran),
    }


def _passes_c8_nobar_superset(feats: Dict[str, Any], tf: str, macro_pos: str, wave_causal: int) -> bool:
    keep = (float(feats["m_keep_ratio"]) >= 0.55) and (float(feats["ut_m_j"]) >= 0.35)
    fresh_arc_imp = bool(feats["is_a2l_m"]) and (float(feats["ut_m_j"]) >= 0.70) and (float(feats["bar_body_atr"]) >= 0.60)
    slow_align = bool(feats["triad_aligned"]) and (float(feats["ut_s_j"]) >= 0.15)
    c8_nobar = slow_align and keep and ((float(feats["u_max_sp"]) >= 1.25) or fresh_arc_imp)
    no_cm_intraday = not (tf in INTRADAY_TFS and macro_pos == "CounterMacro")
    macro_wave1 = (tf not in MACRO_TFS) or (int(wave_causal) <= 1)
    return bool(c8_nobar and no_cm_intraday and macro_wave1)


def _passes_c8_macro_or_c2(feats: Dict[str, Any], tf: str, macro_pos: str, is_c2_cons: bool) -> bool:
    bar_exempt = (float(feats["bar_body_atr"]) >= 0.30) or (float(feats["u_max_sp"]) >= 1.50 and float(feats["ut_m_j"]) >= 0.70)
    return bool(bar_exempt and ((tf not in INTRADAY_TFS) or (macro_pos == "WithMacroTrend") or is_c2_cons))


def _slim_exit(d: Dict[str, Any], j_entry: int) -> Dict[str, Any]:
    ex_idx = int(d["exit_idx"]) if "exit_idx" in d else (j_entry + int(d.get("bars_held", 0)))
    return {
        "exit_close_ts": int(d["exit_close_ts"]),
        "breakeven_close_ts": d["breakeven_close_ts"],
        "bars_held": int(ex_idx - j_entry),
        "exit_reason": str(d.get("exit_reason", "")),
        "gross_r": float(d["gross_r"]),
        "net_d57_r": float(d["net_d57_r"]),
        "net_2t_r": float(d["net_2t_r"]),
    }


def _dedup_union_with_scale(by_scale: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Exact priority dedup matching Run 222 (`10_20_35`, `5_10_20`, `20_35_60`), preserving winning scale."""
    seen: set[Tuple[str, str, int, int]] = set()
    out: List[Dict[str, Any]] = []
    for sk in TRIADS:
        for r in by_scale[sk]:
            key = (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"]))
            if key not in seen:
                seen.add(key)
                out.append(r)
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
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    min_j_v3 = max(0, int(d0) - 90)
    ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
    cons_fsm.scan_consolidation_fsm(ctx_mp)
    fsm_by_f = {f: s_fsm.scan_single_ma_s_fsm(ctx_mp, f) for f in (5, 10, 20)}

    by_scale: Dict[str, List[Dict[str, Any]]] = {}
    for sk in TRIADS:
        evs = eng3.scan_v3_unified(ctx_mp, sk, variant="V3b_RoleAndBar", min_j=min_j_v3)
        lst: List[Dict[str, Any]] = []
        for ev in evs:
            j_v = int(ev["j"])
            sd_v = int(ev["side"])
            tpk_v = int(ev["t_pk"])
            if not (d0 <= j_v < n - 1) or tpk_v < 0 or tpk_v > j_v:
                continue
            sl_v, rk_v = r172.compute_unified_stop(h, l, c, tpk_v, j_v, sd_v, tick)
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue
            lst.append({
                "sym": sym,
                "tf": tf,
                "j": int(j_v),
                "side": int(sd_v),
                "sl": float(sl_v),
                "risk": float(rk_v),
                "scale_key": sk,
                "ev": ev,
            })
        by_scale[sk] = lst

    v3_union = _dedup_union_with_scale(by_scale)
    records: List[Dict[str, Any]] = []

    for raw in v3_union:
        ev = raw["ev"]
        j_v = int(raw["j"])
        sd_v = int(raw["side"])
        sl_v = float(raw["sl"])
        rk_v = float(raw["risk"])
        feats = r219._extract_features(ctx_mp, ev)
        mpos = r219._classify_macro_pos(ch, j_v, sd_v)

        f_p = int(ev["f"])
        wave_arr = fsm_by_f[f_p][sd_v]["wave_num"]
        wave_causal = int(np.max(wave_arr[max(0, j_v - 2) : j_v + 1]))
        if not _passes_c8_nobar_superset(feats, tf, mpos, wave_causal):
            continue

        c_info = cons_fsm.evaluate_bar_consolidation(ctx_mp, j_v, side=sd_v)
        is_c2_cons = bool(
            c_info["state_code"] == cons_fsm.STATE_C2_POST_CONS_DEPARTURE
            and c_info["same_dir"]
            and int(c_info["cons_len"]) >= 10
        )
        if not _passes_c8_macro_or_c2(feats, tf, mpos, is_c2_cons):
            continue

        if tf in MACRO_TFS:
            entry_reason = "MacroTF_Wave1"
        elif mpos == "WithMacroTrend":
            entry_reason = "WithMacro_AndC2" if is_c2_cons else "WithMacro_NoC2"
        else:
            entry_reason = "SwingTrans_C2"

        ex_std = r189._sim_five_exits_cached(sim_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j_v, sd_v, sl_v, rk_v)
        exits_dict = {ek: _slim_exit(ex_std[ek], j_v) for ek in PRIMARY_EXITS}

        records.append({
            "sym": sym,
            "tf": tf,
            "j": int(j_v),
            "side": int(sd_v),
            "side_label": "Long" if sd_v == 1 else "Short",
            "scale_key": str(raw["scale_key"]),
            "subtype": str(ev.get("subtype", "UNKNOWN")),
            "macro_pos": mpos,
            "is_c2_cons": is_c2_cons,
            "entry_reason": entry_reason,
            "pass_3m_c2only": bool(tf != "3m" or is_c2_cons),
            "risk": float(rk_v),
            "entry_close_ts": int(times_c[j_v]),
            "year_bucket": "H2_2026" if int(times_open[j_v]) >= SPLIT_2026_TS else "H1_2025",
            "exits": exits_dict,
        })

    # 20-seed RS controls matching Run 222 RNG seed strings for exact consistency
    rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
    valid_hi = n - 2
    if valid_hi > valid_lo and records:
        pols_to_run = ("C8_MacroOrC2", "C8_MacroOrC2_3mC2Only") if tf == "3m" else ("C8_MacroOrC2",)
        for pol in pols_to_run:
            sub_p = records if pol == "C8_MacroOrC2" else [r for r in records if r["pass_3m_c2only"]]
            if not sub_p:
                continue
            risk_pool = [r["risk"] for r in sub_p]
            side_pool = [r["side"] for r in sub_p]
            n_u = len(sub_p)
            rs_agg[pol] = {ek: [] for ek in PRIMARY_EXITS}
            for seed_i in range(N_RS_SEEDS):
                h_seed = int(hashlib.md5(f"r222|{sym}|{tf}|{pol}|{seed_i}".encode()).hexdigest()[:8], 16)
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
                    rs_agg[pol][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))
        if tf != "3m" and "C8_MacroOrC2" in rs_agg:
            rs_agg["C8_MacroOrC2_3mC2Only"] = rs_agg["C8_MacroOrC2"]

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "records": records,
        "rs_agg": rs_agg,
    }


def _compute_dd_episodes(kept: Sequence[Dict[str, Any]], ek: str, top_k: int = 3) -> Dict[str, Any]:
    """
    Exact peak-to-trough underwater episodes using `r189` equity sort order:
    `(exit_close_ts, entry_close_ts)`. Returns worst episode + non-overlapping top-k episodes,
    plus the exact set of trade keys `(sym, tf, j, side)` closed inside the global worst DD window.
    """
    ordered = sorted(kept, key=lambda t: (int(t["exits"][ek]["exit_close_ts"]), int(t["entry_close_ts"])))
    if not ordered:
        return {"worst": None, "episodes": [], "worst_keys": set()}

    cum = 0.0
    pk = 0.0
    pk_idx = -1
    episodes: List[Dict[str, Any]] = []

    # Track distinct peak-to-peak underwater excursions (and final open drawdown if not recovered)
    cur_worst_dd = 0.0
    cur_trough_idx = -1
    cur_trough_cum = 0.0

    def _flush_episode(p_i: int, t_i: int, p_r: float, t_r: float, dd_r: float, rec_i: Optional[int]) -> None:
        if dd_r <= 0.0 or t_i < 0:
            return
        start_idx = p_i + 1
        win_trades = ordered[start_idx : t_i + 1]
        p_ts = int(ordered[p_i]["exits"][ek]["exit_close_ts"]) if p_i >= 0 else int(ordered[0]["entry_close_ts"])
        t_ts = int(ordered[t_i]["exits"][ek]["exit_close_ts"])
        rec_ts = int(ordered[rec_i]["exits"][ek]["exit_close_ts"]) if rec_i is not None else None
        episodes.append({
            "peak_idx": p_i,
            "trough_idx": t_i,
            "recover_idx": rec_i,
            "peak_ts": p_ts,
            "peak_bj": _ts_bj(p_ts),
            "trough_ts": t_ts,
            "trough_bj": _ts_bj(t_ts),
            "recover_bj": _ts_bj(rec_ts) if rec_ts is not None else "Unrecovered",
            "peak_r": round(p_r, 2),
            "trough_r": round(t_r, 2),
            "dd_r": round(dd_r, 2),
            "n_trades": len(win_trades),
            "duration_days": round((t_ts - p_ts) / 86400.0, 1),
        })

    for idx, t in enumerate(ordered):
        cum += float(t["exits"][ek]["net_2t_r"])
        if cum > pk:
            if cur_worst_dd > 0.0:
                _flush_episode(pk_idx, cur_trough_idx, pk, cur_trough_cum, cur_worst_dd, idx)
            pk = cum
            pk_idx = idx
            cur_worst_dd = 0.0
            cur_trough_idx = -1
            cur_trough_cum = cum
        else:
            d = pk - cum
            if d > cur_worst_dd:
                cur_worst_dd = d
                cur_trough_idx = idx
                cur_trough_cum = cum

    if cur_worst_dd > 0.0:
        _flush_episode(pk_idx, cur_trough_idx, pk, cur_trough_cum, cur_worst_dd, None)

    episodes.sort(key=lambda ep: ep["dd_r"], reverse=True)
    top_eps = episodes[:top_k]
    worst = top_eps[0] if top_eps else None
    worst_keys: set[Tuple[str, str, int, int]] = set()
    if worst is not None:
        for t in ordered[worst["peak_idx"] + 1 : worst["trough_idx"] + 1]:
            worst_keys.add((str(t["sym"]), str(t["tf"]), int(t["j"]), int(t["side"])))

    return {"worst": worst, "episodes": top_eps, "worst_keys": worst_keys}


def _dd_win_sum(trades: Sequence[Dict[str, Any]], ek: str, worst_keys: set[Tuple[str, str, int, int]]) -> float:
    return round(
        sum(
            float(t["exits"][ek]["net_2t_r"])
            for t in trades
            if (str(t["sym"]), str(t["tf"]), int(t["j"]), int(t["side"])) in worst_keys
        ),
        2,
    )


def _group_metrics(
    trades: Sequence[Dict[str, Any]],
    ek: str,
    total_bars: int,
    worst_keys: set[Tuple[str, str, int, int]],
    *,
    rs_cell_map: Optional[Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]]] = None,
    rs_model: str = "C8_MacroOrC2",
    rs_tfs: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    m = r189._compute_metrics(trades, ek, total_bars)
    if rs_cell_map is not None and rs_tfs is not None:
        m = r189._attach_rs(m, trades, rs_cell_map, rs_model, rs_tfs, ek)
    else:
        m = {**m, "rs_avg_2t": None, "rs_sd_2t": None, "delta_2t": None, "z_2t": None, "beat_rs_seeds": None, "win_seeds_str": "—"}
    m["dd_win_r"] = _dd_win_sum(trades, ek, worst_keys)
    return m


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    lines = [
        f"# Run {RUN_ID}：`C8_MacroOrC2` 回撤与负贡献分解（`Design_2025_2026 ONLY`）",
        "",
        f"- **口径**：国内 `15` 主连 × `10` 周期（`3m` + `5m..2d`）在 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，**`Val_Look=0, MT4_Look=0`**），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`，固定出场 `StepBE_No48 / Wait3R_No48`，双成本（`D-57` & `2t`）。",
        f"- **P0 与锚点校验**：`v3_unified_sha12={p0['v3_unified_sha12']}`, `s_fsm_sha12={p0['s_fsm_sha12']}`, `cons_fsm_sha12={p0['cons_fsm_sha12']}`, `core_v1={p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}`，相对 Run 222 `C8_MacroOrC2` `All_10TF` 复现 `0` 差 `True`。",
        f"- **核心结论**：**`{v['status']}`** — {v['summary']}",
        "",
        "## 1. 全局最大回撤窗口解剖（`All_10TF IndepTF` · `2t R` 按 `exit_close_ts` 排序）",
        "",
        "| 出场 | 排名 | 峰值时刻（北京） | 谷底时刻（北京） | 恢复时刻（北京） | 峰值 `R` | 谷底 `R` | 回撤 `R` | 窗口笔数 | 持续天数 |",
        "|---|---:|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for ek in PRIMARY_EXITS:
        for rank_i, ep in enumerate(res["dd_episodes"][ek], start=1):
            lines.append(
                f"| `{ek}` | #{rank_i} | `{ep['peak_bj']}` | `{ep['trough_bj']}` | `{ep['recover_bj']}` | "
                f"{ep['peak_r']:+.2f}R | {ep['trough_r']:+.2f}R | {ep['dd_r']:.2f}R | {ep['n_trades']} | {ep['duration_days']:.1f}d |"
            )

    lines.extend(["", "## 2. 分周期（`10` 周期 + `3m C2Only` 对照）贡献与最坏回撤窗归因"])
    for ek in PRIMARY_EXITS:
        lines.extend([
            "",
            f"### 2.{ek}",
            "",
            "| 周期 | `Ind N` (`WR%`) | `D57 净R` | `2t 净R` | `均R` | `MaxDD` | `Eq15%` | `PF` | `H1 / H2 2t R` | `DD_Win_R` | `Δ vs RS` (`z` / `seed`) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|",
        ])
        for tf_lbl, row in res["by_tf"][ek].items():
            d_rs = "—" if row["delta_2t"] is None else f"{row['delta_2t']:+.4f} (`z={row['z_2t']:+.2f}`, {row['win_seeds_str']})"
            lines.append(
                f"| `{tf_lbl}` | {row['n']} ({row['wr_2t_pct']}%) | {row['sum_d57_r']:+.2f}R | "
                f"{row['sum_2t_r']:+.2f}R | {row['avg_2t_r']:+.4f} | {row['max_dd_2t_r']:.2f}R | "
                f"{row['eq15_2t_pct']:+.2f}% | {row['pf_2t']:.2f} | "
                f"{row['h1_sum_2t']:+.2f} / {row['h2_sum_2t']:+.2f} | {row['dd_win_r']:+.2f}R | {d_rs} |"
            )

    lines.extend(["", "## 3. 分品种（`15` 主连）贡献与最差 `品种 × 周期` 单元"])
    for ek in PRIMARY_EXITS:
        lines.extend([
            "",
            f"### 3A. 分品种总表 · `{ek}`（按 `2t 净R` 升序排列）",
            "",
            "| 品种 | `Ind N` (`WR%`) | `2t 净R` | `均R` | `MaxDD` | `PF` | `H1 / H2 2t R` | `DD_Win_R` |",
            "|---|---:|---:|---:|---:|---:|---|---:|",
        ])
        for sym, row in res["by_sym"][ek]:
            lines.append(
                f"| `{sym}` | {row['n']} ({row['wr_2t_pct']}%) | {row['sum_2t_r']:+.2f}R | "
                f"{row['avg_2t_r']:+.4f} | {row['max_dd_2t_r']:.2f}R | {row['pf_2t']:.2f} | "
                f"{row['h1_sum_2t']:+.2f} / {row['h2_sum_2t']:+.2f} | {row['dd_win_r']:+.2f}R |"
            )
        lines.extend([
            "",
            f"### 3B. Top-10 最差 `品种 × 周期` 单元 · `{ek}`",
            "",
            "| 排名 | `品种 × 周期` | `N` (`WR%`) | `2t 净R` | `均R` | `MaxDD` | `H1 / H2 2t R` | `DD_Win_R` |",
            "|---:|---|---:|---:|---:|---:|---|---:|",
        ])
        for rk_i, cell in enumerate(res["worst_sym_tf"][ek], start=1):
            lines.append(
                f"| {rk_i} | `{cell['sym']} · {cell['tf']}` | {cell['n']} ({cell['wr_2t_pct']}%) | "
                f"{cell['sum_2t_r']:+.2f}R | {cell['avg_2t_r']:+.4f} | {cell['max_dd_2t_r']:.2f}R | "
                f"{cell['h1_sum_2t']:+.2f} / {cell['h2_sum_2t']:+.2f} | {cell['dd_win_r']:+.2f}R |"
            )

    lines.extend(["", "## 4. 结构维度拆解（`C8_MacroOrC2` · `All_10TF`）"])
    for ek in PRIMARY_EXITS:
        lines.extend(["", f"### 4.{ek}"])
        for dim_title, dim_key in (
            ("按三元组尺度（去重胜出尺度）", "by_scale"),
            ("按入场状态机桶", "by_reason"),
            ("按形态分型", "by_subtype"),
            ("按方向", "by_side"),
        ):
            lines.extend([
                "",
                f"#### {dim_title}（`{ek}`）",
                "",
                "| 分桶 | `N` (`WR%`) | `2t 净R` | `均R` | `MaxDD` | `PF` | `H1 / H2 2t R` | `DD_Win_R` |",
                "|---|---:|---:|---:|---:|---:|---|---:|",
            ])
            for b_lbl, row in res["structural"][ek][dim_key].items():
                lines.append(
                    f"| `{b_lbl}` | {row['n']} ({row['wr_2t_pct']}%) | {row['sum_2t_r']:+.2f}R | "
                    f"{row['avg_2t_r']:+.4f} | {row['max_dd_2t_r']:.2f}R | {row['pf_2t']:.2f} | "
                    f"{row['h1_sum_2t']:+.2f} / {row['h2_sum_2t']:+.2f} | {row['dd_win_r']:+.2f}R |"
                )

    lines.extend(["", "## 5. 留一周期法（`LOTO`）与干净结构周期子集对比"])
    for ek in PRIMARY_EXITS:
        lines.extend([
            "",
            f"### 5A. Leave-One-TF-Out (`LOTO`) · `{ek}`",
            "",
            "| 剔除周期 | `Ind N` | `2t 净R` | `ΔNetR` | `均R` | `MaxDD` | `ΔMaxDD` | `NetR/MaxDD` | `Eq15%` | `ShK1 N / 2t R / Eq15%` |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        for row in res["loto"][ek]:
            sh = row["shk1"]
            lines.append(
                f"| `-{row['dropped_tf']}` | {row['n']} | {row['sum_2t_r']:+.2f}R | {row['delta_net_r']:+.2f}R | "
                f"{row['avg_2t_r']:+.4f} | {row['max_dd_2t_r']:.2f}R | {row['delta_dd_r']:+.2f}R | "
                f"{row['calmar_r']:.2f} | {row['eq15_2t_pct']:+.2f}% | "
                f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
            )

        lines.extend([
            "",
            f"### 5B. 干净结构周期子集对照 · `{ek}`",
            "",
            "| 子集配方 | `Ind N` (`WR%`) | `D57 净R` | `2t 净R` | `均R` | `MaxDD` | `NetR/MaxDD` | `Eq15%` | `PF` | `H1 / H2 2t R` | `Δ vs RS` (`z` / `seed`) | `ShK1 N / 2t R / DD / Eq15%` |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|",
        ])
        for sub_row in res["subsets"][ek]:
            ind = sub_row["ind"]
            sh = sub_row["shk1"]
            d_rs = "—" if ind["delta_2t"] is None else f"{ind['delta_2t']:+.4f} (`z={ind['z_2t']:+.2f}`, {ind['win_seeds_str']})"
            lines.append(
                f"| `{sub_row['label']}` | {ind['n']} ({ind['wr_2t_pct']}%) | {ind['sum_d57_r']:+.2f}R | "
                f"{ind['sum_2t_r']:+.2f}R | {ind['avg_2t_r']:+.4f} | {ind['max_dd_2t_r']:.2f}R | "
                f"{sub_row['calmar_r']:.2f} | {ind['eq15_2t_pct']:+.2f}% | {ind['pf_2t']:.2f} | "
                f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | {d_rs} | "
                f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()

    tasks = [(sym, tf, cost_table) for tf in ALL_10TFS for sym in UNIVERSE_15]
    all_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)

    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for w in pool.imap_unordered(_process_sym_tf_worker, tasks, chunksize=1):
            sym = str(w["sym"])
            tf = str(w["tf"])
            bars_by_tf[tf] += int(w["design_bars"])
            all_recs.extend(w["records"])
            if w["rs_agg"]:
                rs_cell_map[(sym, tf)] = w["rs_agg"]

    total_bars_10 = sum(bars_by_tf[tf] for tf in ALL_10TFS)
    ind_all: Dict[str, List[Dict[str, Any]]] = {}
    shk1_all: Dict[str, List[Dict[str, Any]]] = {}
    dd_info: Dict[str, Dict[str, Any]] = {}

    for ek in PRIMARY_EXITS:
        ind_kept = r189._filter_indep_tf_union(all_recs, ek, ALL_10TFS)
        sh_kept = r189._k1_filter_shared_cross_tf(all_recs, ek)
        ind_all[ek] = ind_kept
        shk1_all[ek] = sh_kept
        dd_info[ek] = _compute_dd_episodes(ind_kept, ek, top_k=3)

    # Exact anchor verification against Run 222 results.json
    r222_data = json.loads(R222_RESULTS.read_text(encoding="utf-8"))
    anchor_checks: Dict[str, bool] = {}
    for ek in PRIMARY_EXITS:
        m_now = r189._compute_metrics(ind_all[ek], ek, total_bars_10)
        m_ref = r222_data["part_a"]["All_10TF"]["C8_MacroOrC2"][ek]["ind"]
        ok_anchor = (
            m_now["n"] == m_ref["n"]
            and abs(float(m_now["sum_2t_r"]) - float(m_ref["sum_2t_r"])) < 1e-6
            and abs(float(m_now["max_dd_2t_r"]) - float(m_ref["max_dd_2t_r"])) < 1e-6
        )
        assert ok_anchor, f"Run 222 anchor mismatch on {ek}: now={m_now} vs ref={m_ref}"
        anchor_checks[ek] = True
    p0["run222_anchor_zero_diff"] = anchor_checks

    # Section 2: Per-TF breakdown + 3m (C2Only)
    by_tf: Dict[str, Dict[str, Any]] = {}
    neg_tfs_by_exit: Dict[str, List[str]] = {}
    for ek in PRIMARY_EXITS:
        wk = dd_info[ek]["worst_keys"]
        tf_dict: Dict[str, Any] = {}
        neg_tfs: List[str] = []
        for tf in ALL_10TFS:
            sub = [r for r in ind_all[ek] if r["tf"] == tf]
            m = _group_metrics(sub, ek, bars_by_tf[tf], wk, rs_cell_map=rs_cell_map, rs_model="C8_MacroOrC2", rs_tfs=(tf,))
            tf_dict[tf] = m
            if float(m["sum_2t_r"]) < 0.0:
                neg_tfs.append(tf)
        sub_3m_c2 = [r for r in ind_all[ek] if r["tf"] == "3m" and r["pass_3m_c2only"]]
        tf_dict["3m (C2Only)"] = _group_metrics(
            sub_3m_c2, ek, bars_by_tf["3m"], wk, rs_cell_map=rs_cell_map, rs_model="C8_MacroOrC2_3mC2Only", rs_tfs=("3m",)
        )
        by_tf[ek] = tf_dict
        neg_tfs_by_exit[ek] = neg_tfs

    # Check conservation: sum of dd_win_r across 10 TFs == -worst["dd_r"]
    for ek in PRIMARY_EXITS:
        dd_win_sum_tfs = round(sum(float(by_tf[ek][tf]["dd_win_r"]) for tf in ALL_10TFS), 2)
        expected_neg_dd = round(-float(dd_info[ek]["worst"]["dd_r"]), 2)
        assert abs(dd_win_sum_tfs - expected_neg_dd) <= 0.10, f"DD_Win conservation check failed on {ek}: {dd_win_sum_tfs} vs {expected_neg_dd}"

    # Section 3: Per-symbol & Top-10 worst Symbol x TF
    by_sym: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
    worst_sym_tf: Dict[str, List[Dict[str, Any]]] = {}
    for ek in PRIMARY_EXITS:
        wk = dd_info[ek]["worst_keys"]
        sym_rows: List[Tuple[str, Dict[str, Any]]] = []
        for sym in UNIVERSE_15:
            sub = [r for r in ind_all[ek] if r["sym"] == sym]
            sym_rows.append((sym, _group_metrics(sub, ek, total_bars_10 // len(UNIVERSE_15), wk)))
        sym_rows.sort(key=lambda kv: float(kv[1]["sum_2t_r"]))
        by_sym[ek] = sym_rows

        cells: List[Dict[str, Any]] = []
        for sym in UNIVERSE_15:
            for tf in ALL_10TFS:
                sub = [r for r in ind_all[ek] if r["sym"] == sym and r["tf"] == tf]
                if not sub:
                    continue
                m = _group_metrics(sub, ek, bars_by_tf[tf] // len(UNIVERSE_15), wk)
                cells.append({"sym": sym, "tf": tf, **m})
        cells.sort(key=lambda d: (float(d["sum_2t_r"]), -int(d["n"])))
        worst_sym_tf[ek] = cells[:10]

    # Section 4: Structural Decomposition
    structural: Dict[str, Dict[str, Any]] = {}
    for ek in PRIMARY_EXITS:
        wk = dd_info[ek]["worst_keys"]
        structural[ek] = {
            "by_scale": {
                sk: _group_metrics([r for r in ind_all[ek] if r["scale_key"] == sk], ek, total_bars_10, wk)
                for sk in TRIADS
            },
            "by_reason": {
                rsn: _group_metrics([r for r in ind_all[ek] if r["entry_reason"] == rsn], ek, total_bars_10, wk)
                for rsn in ("WithMacro_NoC2", "WithMacro_AndC2", "SwingTrans_C2", "MacroTF_Wave1")
            },
            "by_subtype": {
                st: _group_metrics([r for r in ind_all[ek] if r["subtype"] == st], ek, total_bars_10, wk)
                for st in ("SHALLOW_S", "DEEP_S")
            },
            "by_side": {
                sd: _group_metrics([r for r in ind_all[ek] if r["side_label"] == sd], ek, total_bars_10, wk)
                for sd in ("Long", "Short")
            },
        }

    # Section 5A: LOTO
    loto: Dict[str, List[Dict[str, Any]]] = {}
    for ek in PRIMARY_EXITS:
        wk = dd_info[ek]["worst_keys"]
        base_m = _group_metrics(ind_all[ek], ek, total_bars_10, wk)
        base_net = float(base_m["sum_2t_r"])
        base_dd = float(base_m["max_dd_2t_r"])
        rows: List[Dict[str, Any]] = []
        for drop_tf in ALL_10TFS:
            kept_tfs = tuple(t for t in ALL_10TFS if t != drop_tf)
            tf_set = set(kept_tfs)
            tb = sum(bars_by_tf[t] for t in kept_tfs)
            ind_sub = [r for r in ind_all[ek] if r["tf"] in tf_set]
            sh_sub = r189._k1_filter_shared_cross_tf([r for r in all_recs if r["tf"] in tf_set], ek)
            m_ind = _group_metrics(ind_sub, ek, tb, wk)
            m_sh = _group_metrics(sh_sub, ek, tb, wk)
            calmar = float(m_ind["sum_2t_r"]) / max(float(m_ind["max_dd_2t_r"]), 1e-6)
            rows.append({
                "dropped_tf": drop_tf,
                "n": m_ind["n"],
                "sum_2t_r": m_ind["sum_2t_r"],
                "delta_net_r": round(float(m_ind["sum_2t_r"]) - base_net, 2),
                "avg_2t_r": m_ind["avg_2t_r"],
                "max_dd_2t_r": m_ind["max_dd_2t_r"],
                "delta_dd_r": round(float(m_ind["max_dd_2t_r"]) - base_dd, 2),
                "calmar_r": round(calmar, 2),
                "eq15_2t_pct": m_ind["eq15_2t_pct"],
                "shk1": m_sh,
            })
        rows.sort(key=lambda r: float(r["eq15_2t_pct"]), reverse=True)
        loto[ek] = rows

    # Section 5B: Clean Structural TF-Subsets + post-hoc negative-TF exclusion if any extra exists
    subset_specs: List[Tuple[str, Tuple[str, ...], str]] = [
        ("All_10TF", ALL_10TFS, "C8_MacroOrC2"),
        ("All_10TF_3mC2Only", ALL_10TFS, "C8_MacroOrC2_3mC2Only"),
        ("All_9TF (drop 3m)", ALL_9TFS, "C8_MacroOrC2"),
        ("Excl_15m", tuple(t for t in ALL_10TFS if t != "15m"), "C8_MacroOrC2"),
        ("Excl_15m_3mC2Only", tuple(t for t in ALL_10TFS if t != "15m"), "C8_MacroOrC2_3mC2Only"),
        ("Excl_3m_15m", tuple(t for t in ALL_9TFS if t != "15m"), "C8_MacroOrC2"),
        ("Excl_5m_15m", tuple(t for t in ALL_10TFS if t not in ("5m", "15m")), "C8_MacroOrC2"),
        ("Excl_Micro_3m5m", tuple(t for t in ALL_10TFS if t not in ("3m", "5m")), "C8_MacroOrC2"),
        ("Swing_30m_2d", ("30m", "60m", "120m", "240m", "1d", "2d"), "C8_MacroOrC2"),
    ]
    union_neg = sorted(set(neg_tfs_by_exit["StepBE_No48"]) | set(neg_tfs_by_exit["Wait3R_No48"]), key=lambda t: ALL_10TFS.index(t))
    if union_neg:
        excl_tfs = tuple(t for t in ALL_10TFS if t not in set(union_neg))
        lbl_neg = f"PostHoc_Excl_{'_'.join(union_neg)}"
        if all(sp[1] != excl_tfs or sp[2] != "C8_MacroOrC2" for sp in subset_specs):
            subset_specs.append((lbl_neg, excl_tfs, "C8_MacroOrC2"))

    subsets: Dict[str, List[Dict[str, Any]]] = {}
    for ek in PRIMARY_EXITS:
        wk = dd_info[ek]["worst_keys"]
        s_rows: List[Dict[str, Any]] = []
        for s_lbl, tfs, pol in subset_specs:
            tf_set = set(tfs)
            tb = sum(bars_by_tf[t] for t in tfs)
            src = all_recs if pol == "C8_MacroOrC2" else [r for r in all_recs if r["pass_3m_c2only"]]
            ind_sub = [r for r in src if r["tf"] in tf_set]
            ind_kept = r189._filter_indep_tf_union(ind_sub, ek, tfs)
            sh_kept = r189._k1_filter_shared_cross_tf(ind_sub, ek)
            m_ind = _group_metrics(ind_kept, ek, tb, wk, rs_cell_map=rs_cell_map, rs_model=pol, rs_tfs=tfs)
            m_sh = _group_metrics(sh_kept, ek, tb, wk)
            calmar = float(m_ind["sum_2t_r"]) / max(float(m_ind["max_dd_2t_r"]), 1e-6)
            s_rows.append({"label": s_lbl, "tfs": list(tfs), "policy": pol, "calmar_r": round(calmar, 2), "ind": m_ind, "shk1": m_sh})
        subsets[ek] = s_rows

    # Build verdict summary strictly from computed numbers
    w_sb = dd_info["StepBE_No48"]["worst"]
    w_w3 = dd_info["Wait3R_No48"]["worst"]
    best_loto_sb = loto["StepBE_No48"][0]
    best_loto_w3 = loto["Wait3R_No48"][0]
    excl15_sb = next(x for x in subsets["StepBE_No48"] if x["label"] == "Excl_15m")
    excl15_w3 = next(x for x in subsets["Wait3R_No48"] if x["label"] == "Excl_15m")
    excl15_3mc2_w3 = next(x for x in subsets["Wait3R_No48"] if x["label"] == "Excl_15m_3mC2Only")

    verdict_status = "DD_ATTRIBUTION_COMPLETE"
    verdict_summary = (
        f"MaxDD 窗口：StepBE {w_sb['peak_bj']}->{w_sb['trough_bj']} ({w_sb['dd_r']:.2f}R, {w_sb['n_trades']}t, {w_sb['duration_days']:.1f}d)，"
        f"Wait3R {w_w3['peak_bj']}->{w_w3['trough_bj']} ({w_w3['dd_r']:.2f}R, {w_w3['n_trades']}t, {w_w3['duration_days']:.1f}d)；"
        f"负贡献周期：StepBE={neg_tfs_by_exit['StepBE_No48'] or ['无']}，Wait3R={neg_tfs_by_exit['Wait3R_No48'] or ['无']}；"
        f"LOTO 最优 Eq15 剔除：StepBE=-{best_loto_sb['dropped_tf']} ({best_loto_sb['sum_2t_r']:+.2f}R / DD {best_loto_sb['max_dd_2t_r']:.2f}R / Eq15 {best_loto_sb['eq15_2t_pct']:+.2f}%)，"
        f"Wait3R=-{best_loto_w3['dropped_tf']} ({best_loto_w3['sum_2t_r']:+.2f}R / DD {best_loto_w3['max_dd_2t_r']:.2f}R / Eq15 {best_loto_w3['eq15_2t_pct']:+.2f}%)；"
        f"Excl_15m：StepBE {excl15_sb['ind']['n']}t/{excl15_sb['ind']['sum_2t_r']:+.2f}R (均R {excl15_sb['ind']['avg_2t_r']:+.4f}, DD {excl15_sb['ind']['max_dd_2t_r']:.2f}R, Eq15 {excl15_sb['ind']['eq15_2t_pct']:+.2f}%), "
        f"Wait3R {excl15_w3['ind']['n']}t/{excl15_w3['ind']['sum_2t_r']:+.2f}R (均R {excl15_w3['ind']['avg_2t_r']:+.4f}, DD {excl15_w3['ind']['max_dd_2t_r']:.2f}R, Eq15 {excl15_w3['ind']['eq15_2t_pct']:+.2f}%)，"
        f"Excl_15m_3mC2Only Wait3R {excl15_3mc2_w3['ind']['n']}t/{excl15_3mc2_w3['ind']['sum_2t_r']:+.2f}R (均R {excl15_3mc2_w3['ind']['avg_2t_r']:+.4f}, Eq15 {excl15_3mc2_w3['ind']['eq15_2t_pct']:+.2f}%, z={excl15_3mc2_w3['ind']['z_2t']:+.2f})。"
    )

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "report_constants": {
            "n_universe": 15,
            "n_tfs": 10,
            "n_9tfs": 9,
            "u_gate2_ticks": int(U_GATE2_TICKS),
            "n_rs_seeds": N_RS_SEEDS,
            "headers": [1, 2, 3, 4, 5, 8, 9, 10, 15, 20, 30, 35, 48, 57, 60, 120, 222, 223, 240, 2025, 2026],
        },
        "bars_by_tf": dict(bars_by_tf),
        "verdict": {"status": verdict_status, "summary": verdict_summary, "neg_tfs_by_exit": neg_tfs_by_exit},
        "dd_episodes": {ek: dd_info[ek]["episodes"] for ek in PRIMARY_EXITS},
        "by_tf": by_tf,
        "by_sym": by_sym,
        "worst_sym_tf": worst_sym_tf,
        "structural": structural,
        "loto": loto,
        "subsets": subsets,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num} | {verdict_status}")
    print(f"Summary: {verdict_summary}")


if __name__ == "__main__":
    main()
