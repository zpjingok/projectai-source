#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 209 (Explore · Decoupled Regime Gate · D-72 / D-75 / D-77):
  Test `quant_lib/regimes/fresh_slow_arc_first_wave/v1.py` ("慢线圆弧首浪 / 只做第一次")
  on frozen `Run 196 V2` (`ab137549843c`) across domestic `Design_2025_2026 ONLY`
  (`15 x 9`, `Val_Look=0`, `MT4_Look=0`, 8-core `fork` parallel per SOP Section VI),
  plus 5-sample window audit (`S-0733`, `S-0005`, `S-0607`, `S-0479`, `S-0027`).
"""
from __future__ import annotations

import ast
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

RUN_ID = 209
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R195_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402
from quant_lib.regimes.fresh_slow_arc_first_wave import v1 as fsa  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_SET = set(r189.FOCUS_TFS)
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
TRACKS: Tuple[Tuple[str, str, str], ...] = (
    ("track1_b4", "Track1_B4", "StepBE_No48"),
    ("track2_b5", "Track2_b5", "Wait3R_No48"),
)
POLICIES: Tuple[str, ...] = fsa.FRESH_POLICIES
FSA_PATH = PROJECT_ROOT / "quant_lib/regimes/fresh_slow_arc_first_wave/v1.py"


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _ts_utc(s: str) -> int:
    fmt = "%Y-%m-%d %H:%M" if " " in s else "%Y-%m-%d"
    return int(dt.datetime.strptime(s, fmt).replace(tzinfo=dt.timezone.utc).timestamp())


def run_p0_checks() -> Dict[str, Any]:
    v2_sha12 = _sha12(Path(eng2.__file__))
    stex_sha12 = _sha12(Path(stex.__file__))
    assert v2_sha12 == "ab137549843c"
    assert stex_sha12 == "76aefdd6065b"

    tree = ast.parse(FSA_PATH.read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    nums = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))}
    assert "max_gap" not in names and 86400 not in nums

    trunc_cuts = 0
    trunc_diffs = 0
    mirror_checks = 0
    mirror_diffs = 0

    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@INE.sc", "15m"), ("KQ.i@GFEX.lc", "240m"), ("KQ.i@DCE.jm", "15m")):
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        tail_n = min(1400, len(c))
        o0, h0, l0, c0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        if k_ref <= float(np.max(h0)) + 50.0:
            k_ref = float(np.max(h0)) + 100.0
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        ctx_o = fsa.precompute_fresh_arc_context(o0, h0, l0, c0)
        ctx_m = fsa.precompute_fresh_arc_context(om, hm, lm, cm)
        for sk in SCALES_ORDERED:
            for sd in (1, -1):
                mirror_checks += 1
                if not np.array_equal(ctx_o["fresh_by_scale"][sk][sd], ctx_m["fresh_by_scale"][sk][-sd]):
                    mirror_diffs += 1
                if not np.array_equal(ctx_o["cycle_by_scale"][sk][sd], ctx_m["cycle_by_scale"][sk][-sd]):
                    mirror_diffs += 1

        if sym in ("KQ.i@DCE.p", "KQ.i@INE.sc"):
            for off in range(1, 7):
                k_end = tail_n - off * 5
                trunc_cuts += 1
                ctx_sub = fsa.precompute_fresh_arc_context(o0[:k_end], h0[:k_end], l0[:k_end], c0[:k_end])
                for sk in SCALES_ORDERED:
                    for sd in (1, -1):
                        if not np.array_equal(ctx_o["fresh_by_scale"][sk][sd][:k_end], ctx_sub["fresh_by_scale"][sk][sd]):
                            trunc_diffs += 1

    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"
    assert trunc_diffs == 0, f"Trunc diffs={trunc_diffs}"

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
        "v2_sha12": v2_sha12,
        "stex_sha12": stex_sha12,
        "fsa_sha12": _sha12(FSA_PATH),
        "truncation_cuts": int(trunc_cuts),
        "truncation_diffs": int(trunc_diffs),
        "mirror_checks": int(mirror_checks),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": True, "tests_ran": int(ut_ran), "elapsed_sec": round(time.time() - t_ut, 2)},
    }


def inspect_zpj_5_samples() -> List[Dict[str, Any]]:
    specs = [
        ("STR_V2_0012/S-0733 (fresh)", "tianqin:KQ.i@INE.sc", "KQ.i@INE.sc", "15m", -1, "2026-11-04 21:15", "2026-11-05 00:00", [60]),
        ("STR_V2_0012/S-0733 (late_exit_only)", "tianqin:KQ.i@INE.sc", "KQ.i@INE.sc", "15m", -1, "2026-11-05 00:15", "2026-11-05 10:45", [60]),
        ("STR_V2_0012/S-0005", "tianqin:KQ.i@GFEX.lc", "KQ.i@GFEX.lc", "240m", 1, "2025-09-22 12:00", "2025-10-22 08:00", [60]),
        ("STR_V2_0012/S-0607", "tianqin:KQ.i@DCE.jm", "KQ.i@DCE.jm", "15m", 1, "2026-11-18 14:15", "2026-11-19 21:15", [20]),
        ("STR_V2_0012/S-0479", "mt4:OILUSD", "OILUSD", "240m", -1, "2026-10-26 04:00", "2026-11-04 08:00", [50, 60]),
        ("STR_V2_0012/S-0027", "tianqin:KQ.i@DCE.p", "KQ.i@DCE.p", "2d", 1, "2025-12-12", "2026-03-18", [35]),
    ]
    out: List[Dict[str, Any]] = []
    for label, cid, sym, tf, sd, w_start, w_end, slow_ps in specs:
        raw = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=8000, contract_id=cid, copy_result=False).get("bars") or []
        bars = normalize_completed_bars(raw, max_bars=8000)
        ts_lo, ts_hi = _ts_utc(w_start), _ts_utc(w_end)
        o, h, l, c = r171.bars_to_arrays(bars)
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        ctx = fsa.precompute_fresh_arc_context(o, h, l, c)
        idxs = [i for i, tv in enumerate(times) if ts_lo <= tv <= ts_hi]
        sfx = "up" if sd == 1 else "dn"
        if not idxs:
            out.append({"label": label, "bars_in_win": 0, "rev_arc_bars": 0, "a2l_bars": 0, "any_arc_bars": 0})
            continue
        rev_hits = 0
        a2l_hits = 0
        any_hits = 0
        for i in idxs:
            r_any = any(bool(ctx["arc_by_p"][p][f"rev_arc_{sfx}"][i]) for p in slow_ps)
            a_any = any(bool(ctx["arc_by_p"][p][f"arc_to_line_{sfx}"][i]) for p in slow_ps)
            rev_hits += int(r_any)
            a2l_hits += int(a_any)
            any_hits += int(r_any or a_any)
        out.append({
            "label": label,
            "bars_in_win": int(len(idxs)),
            "rev_arc_bars": int(rev_hits),
            "a2l_bars": int(a2l_hits),
            "any_arc_bars": int(any_hits),
        })
    return out


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    cost_info = cost_table[sym.split("@", 1)[1]]
    tick = float(cost_info["tick"])

    empty_out = {"sym": sym, "tf": tf, "records": {sk: {tk: [] for _, tk, _ in TRACKS} for sk in SCALES_ORDERED}}
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 70:
        return empty_out

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return empty_out

    n = len(bars)
    o, h, l, c = r171.bars_to_arrays(bars)
    dummy_false = np.zeros(n, dtype=bool)
    fsa_ctx = fsa.precompute_fresh_arc_context(o, h, l, c)
    ectx_map = {
        (sk, sd): stex.precompute_exit_context(
            o, h, l, c, sd, tick=tick, f=eng2.SCALES[sk][0], m=eng2.SCALES[sk][1],
            cr_mask=dummy_false, dk_mask=dummy_false,
        )
        for sk in SCALES_ORDERED for sd in (1, -1)
    }
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    records_out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for _, tk, _ in TRACKS} for sk in SCALES_ORDERED}

    for sk in SCALES_ORDERED:
        f_p = eng2.SCALES[sk][0]
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=max(0, int(d0) - 60))
        for tk_raw, tk_lbl, bm in TRACKS:
            evs = [e for e in sc[tk_raw] if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1]
            evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
            built: List[Dict[str, Any]] = []
            for e in evs:
                j = int(e["j"])
                sd = int(e["side"])
                t0_i, t_pk = int(e["t0"]), int(e["t_pk"])
                sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
                if float(risk / tick) < U_GATE2_TICKS:
                    continue
                s1_pk = float(np.max(h[t0_i : t_pk + 1])) if sd == 1 else float(np.min(l[t0_i : t_pk + 1]))
                raw = stex.simulate_traj_river_exit_causal(
                    ectx_map[(sk, sd)], j, n - 1, sd, sl_eff, risk, s1_pk, cost_info, times_c,
                    tf=tf, scale_f=f_p, base_exit_mode=bm, policy="Base",
                )
                built.append({
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": sd,
                    "entry_close_ts": int(times_c[j]),
                    "exit_close_ts": int(raw["exit_close_ts"]),
                    "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                    "net_2t_r": float(raw["net_2t_r"]),
                })

            pol_keeps = {pol: fsa.filter_signals_by_first_wave(built, fsa_ctx, sk, pol) for pol in POLICIES}
            for idx_r, r in enumerate(built):
                r["keep"] = {pol: bool(pol_keeps[pol][idx_r]) for pol in POLICIES}
            records_out[sk][tk_lbl] = built

    return {"sym": sym, "tf": tf, "records": records_out}


def _eval_policy_stats(recs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    all_vals = [float(r["net_2t_r"]) for r in recs]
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
    for pol in POLICIES:
        kept = sorted([r for r in recs if r["keep"][pol]], key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])))
        blocked = [r for r in recs if not r["keep"][pol]]
        kv = [float(r["net_2t_r"]) for r in kept]
        bv = [float(r["net_2t_r"]) for r in blocked]
        k_wins = sum(1 for v in kv if v > 0.0)
        k_pos = sorted([v for v in kv if v > 0.0], reverse=True)
        k_top5 = sum(k_pos[:top5_k]) if k_pos else 0.0
        b_h1 = sum(float(r["net_2t_r"]) for r in blocked if r["year_bucket"] == "H1_2025")
        b_h2 = sum(float(r["net_2t_r"]) for r in blocked if r["year_bucket"] == "H2_2026")
        out[pol] = {
            "n_total": int(len(recs)),
            "keep_n": int(len(kv)),
            "keep_wr_pct": round(100.0 * k_wins / max(len(kv), 1), 1),
            "keep_sum_2t_r": round(sum(kv), 2),
            "keep_avg_2t_r": round(sum(kv) / max(len(kv), 1), 4),
            "keep_mdd_2t_r": round(_mdd(kv), 2),
            "blk_n": int(len(bv)),
            "blk_pct": round(100.0 * len(bv) / max(len(recs), 1), 1),
            "blk_sum_2t_r": round(sum(bv), 2),
            "blk_avg_2t_r": round(sum(bv) / max(len(bv), 1), 4) if bv else 0.0,
            "blk_h1_2t_r": round(b_h1, 2),
            "blk_h2_2t_r": round(b_h2, 2),
            "top5_kept_pct": round(100.0 * k_top5 / base_top5, 1) if base_top5 > 0.0 else 100.0,
        }
    return out


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines = [
        f"# Run {RUN_ID}：慢线圆弧首浪 / 只做第一次状态机验证",
        "",
        f"- **口径**：国内 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，`Val_Look=0, MT4_Look=0`），冻结 `Run 196 V2`（`{p0['v2_sha12']}`），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`。",
        f"- **P0 校验**：`truncation_diffs={p0['truncation_diffs']}`（`{p0['truncation_cuts']}` 刀）、`mirror_diffs={p0['mirror_diffs']}`（`{p0['mirror_checks']}` 项）、`core_v1={p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        "",
        "## 1. ZPJ 五例慢线圆弧窗口覆验（`ma_primitives/arc.py`）",
        "",
        "| 样本与窗口 | 窗口 K 线数 | 翻转弧命中棒数 | 圆弧转直线棒数 | 任一激活棒数 |",
        "|---|---:|---:|---:|---:|",
    ]
    for c in res["zpj_5_samples"]:
        lines.append(
            f"| {c['label']} | {c['bars_in_win']} | {c['rev_arc_bars']} | {c['a2l_bars']} | {c['any_arc_bars']} |"
        )

    for scope_lbl in ("Focus_5m_120m", "All_9TF"):
        lines.extend(["", f"## 2. 全市场 1 对 1 对比（`{scope_lbl}`）"])
        for sk in SCALES_ORDERED:
            for _, tk_lbl, bm in TRACKS:
                lines.extend([
                    "",
                    f"### {sk} · {tk_lbl}（`{bm}`）",
                    "",
                    "| 策略规则 | 保留 `N` | 胜率% | 保留净 `2t R` (`均R` / `MaxDD`) | 拦截 `N (%)` | 被拦净 `2t R` (`H1 / H2`) | 肥尾保留 |",
                    "|---|---:|---:|---|---:|---|---:|",
                ])
                tbl = res["results_by_scope"][scope_lbl][sk][tk_lbl]
                for pol in POLICIES:
                    s = tbl[pol]
                    lines.append(
                        f"| `{pol}` | {s['keep_n']} | {s['keep_wr_pct']} | "
                        f"{s['keep_sum_2t_r']:+.2f} ({s['keep_avg_2t_r']:+.4f} / {s['keep_mdd_2t_r']:.2f}R) | "
                        f"{s['blk_n']} ({s['blk_pct']}%) | "
                        f"{s['blk_sum_2t_r']:+.2f}R ({s['blk_h1_2t_r']:+.2f} / {s['blk_h2_2t_r']:+.2f}) | "
                        f"{s['top5_kept_pct']}% |"
                    )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    zpj_samples = inspect_zpj_5_samples()

    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    all_records: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for _, tk, _ in TRACKS} for sk in SCALES_ORDERED}
    with mp.get_context("fork").Pool(min(8, os.cpu_count() or 4)) as pool:
        for res_w in pool.map(_process_sym_tf_worker, tasks):
            for sk in SCALES_ORDERED:
                for _, tk, _ in TRACKS:
                    all_records[sk][tk].extend(res_w["records"][sk][tk])

    results_by_scope: Dict[str, Any] = {"Focus_5m_120m": {}, "All_9TF": {}}
    for scope_lbl, tf_pred in (("Focus_5m_120m", lambda r: r["tf"] in FOCUS_SET), ("All_9TF", lambda r: True)):
        for sk in SCALES_ORDERED:
            results_by_scope[scope_lbl][sk] = {}
            for _, tk, _ in TRACKS:
                sub = [r for r in all_records[sk][tk] if tf_pred(r)]
                results_by_scope[scope_lbl][sk][tk] = _eval_policy_stats(sub)

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "scale_periods": [1, 2, 5, 9, 10, 15, 20, 35, 50, 60, 120, 240],
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "zpj_5_samples": zpj_samples,
        "results_by_scope": results_by_scope,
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
        "topic": "Decoupled Slow-MA Fresh-Arc and First-Wave Regime Gate",
        "val_look_increment": 0,
        "mt4_look": 0,
        "formula_entry": "quant_lib/regimes/fresh_slow_arc_first_wave/v1.py",
        "formula_sha12": p0["fsa_sha12"],
        "positive_samples": ["STR-V2-0012/S-0733", "STR-V2-0012/S-0005", "STR-V2-0012/S-0607", "STR-V2-0012/S-0479", "STR-V2-0012/S-0027"],
        "negative_samples": ["STR-V2-0012/S-0733#late"],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={ok_num}")
    for s in zpj_samples:
        print("SAMPLE:", s)


if __name__ == "__main__":
    main()
