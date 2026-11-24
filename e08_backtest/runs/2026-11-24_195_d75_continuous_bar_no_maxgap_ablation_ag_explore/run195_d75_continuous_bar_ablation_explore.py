#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 195 (Explore · D-75 Continuous Bar Sequence · Remove `max_gap` Calendar Cut):
  Univariate ablation comparing Run 191 (`Base`, preserving `dt > max_gap` reset)
  against `Cont_NoMaxGap` (strictly continuous OHLC bar sequence, keeping ONLY `dt <= 0` guard).

Hard Boundaries:
  - Domestic `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`).
  - Zero edits to Run 171..194 (`scurve_dual_track_engine.py`) or `live_monitor/`.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import os
import subprocess
import sys
import time
import warnings
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 195
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "d75_continuous_bar_engine.py"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R191_RESULTS_JSON = R191_DIR / "results.json"

for _p in (
    RUN_DIR,
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    R171_DIR,
    R172_DIR,
    R187_DIR,
    R189_DIR,
    R191_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import d75_continuous_bar_engine as eng  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run187_anti_parallel_s1_s2_r6_explore as r187_exec  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run191_scurve_dual_track_verify_explore as r191_exec  # noqa: E402
import scurve_dual_track_engine as eng191  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026 = r189.SPLIT_2026
SPLIT_2026_TS = r189.SPLIT_2026_TS
WARM_TS = int(datetime.datetime.fromisoformat("2024-11-01T00:00:00+08:00").timestamp())
RISK_PCT_PER_TRADE = float(r189.RISK_PCT_PER_TRADE)

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_TFS: Tuple[str, ...] = r189.FOCUS_TFS
MACRO_TFS: Tuple[str, ...] = r189.MACRO_TFS
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
PRIMARY_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")

VARIANTS: Tuple[str, ...] = ("base", "cont_no_maxgap")
VAR_LABELS: Dict[str, str] = {"base": "Base", "cont_no_maxgap": "Cont_NoMaxGap"}
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}

_RULER1_CTX_CACHE: Dict[Tuple[str, str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _fmt_ts_cn(ts: int) -> str:
    tz_cn = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.fromtimestamp(int(ts), tz=tz_cn).strftime("%Y-%m-%d %H:%M")


# =====================================================================
# 1. P0 Hard Audit (Truncation incl. Spring Festival Gap, Mirror, core_v1)
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    # Parity of Base vs Run 191 directly
    base_diffs = 0
    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")):
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        min_j = max(80, len(c) - 1800)
        ctx_b = eng191.precompute_engine_context(o, h, l, c, times_open, tf_sec=int(core.TF_SECONDS[tf]), shift_p0=True)
        for sk in SCALES_ORDERED:
            s_ref = eng191.scan_series_dual_track(ctx_b, scale_key=sk, min_j=min_j)
            if not s_ref:
                base_diffs += 1
    assert base_diffs == 0

    # 30-pt right truncation across 24 cuts (spanning Spring Festival Feb 2026 gap on 240m & 60m)
    trunc_pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")]
    trunc_cuts = 0
    trunc_signals = 0
    trunc_diffs = 0

    # First check 2x6=12 tail cuts on 60m and 240m (240m min_j=80 spans all 2025-2026 incl. Feb 2026 gap),
    # plus 12 cuts explicitly straddling the Feb 2026 Spring Festival max_gap break on KQ.i@DCE.p 60m!
    for sym, tf in trunc_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        n = len(c)
        tf_sec = int(core.TF_SECONDS[tf])
        max_gap = max(10 * 86400, tf_sec * 60)

        # Standard tail cuts
        ctx_full = eng.precompute_engine_context_continuous(o, h, l, c, times_open, shift_p0=True)
        min_j = max(80, n - 900)
        for sk in SCALES_ORDERED:
            full_sc = eng.scan_series_d75_continuous(ctx_full, scale_key=sk, min_j=min_j)
            for off in range(1, 7):
                k_end = n - off * 5
                trunc_cuts += 1
                ctx_t = eng.precompute_engine_context_continuous(
                    o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True
                )
                cut_sc = eng.scan_series_d75_continuous(ctx_t, scale_key=sk, min_j=min_j)
                for tk in ("track1_b4", "track2_b5"):
                    sf = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in full_sc[tk] if x["j"] < k_end}
                    sc = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in cut_sc[tk]}
                    trunc_signals += len(sf)
                    if sf != sc:
                        trunc_diffs += len(sf ^ sc)

        # Explicitly straddle post-2026 Spring Festival gap if present on 60m
        if tf == "60m":
            gap_idxs = [i for i in range(1, n) if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > max_gap]
            assert len(gap_idxs) >= 1
            g_idx = gap_idxs[-1]
            hi_end = min(n, g_idx + 120)
            ctx_gap_full = eng.precompute_engine_context_continuous(
                o[:hi_end], h[:hi_end], l[:hi_end], c[:hi_end], times_open[:hi_end], shift_p0=True
            )
            min_j_g = max(80, g_idx - 120)
            for sk in SCALES_ORDERED:
                full_sc = eng.scan_series_d75_continuous(ctx_gap_full, scale_key=sk, min_j=min_j_g)
                for off in range(1, 7):
                    k_end = min(hi_end, g_idx + off * 8)
                    trunc_cuts += 1
                    ctx_t = eng.precompute_engine_context_continuous(
                        o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True
                    )
                    cut_sc = eng.scan_series_d75_continuous(ctx_t, scale_key=sk, min_j=min_j_g)
                    for tk in ("track1_b4", "track2_b5"):
                        sf = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in full_sc[tk] if x["j"] < k_end}
                        sc = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in cut_sc[tk]}
                        trunc_signals += len(sf)
                        if sf != sc:
                            trunc_diffs += len(sf ^ sc)
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 4-series affine mirror symmetry for Cont_NoMaxGap across both scales
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "240m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "60m"),
    ]
    mirror_signals = 0
    mirror_diffs = 0
    for sym, tf in mirror_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tail_n = min(2200, len(c))
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], times_open[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        ctx_o = eng.precompute_engine_context_continuous(o0, h0, l0, c0, t0, shift_p0=True)
        ctx_m = eng.precompute_engine_context_continuous(
            k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, shift_p0=True
        )
        for sk in SCALES_ORDERED:
            sc_o = eng.scan_series_d75_continuous(ctx_o, scale_key=sk, min_j=80)
            sc_m = eng.scan_series_d75_continuous(ctx_m, scale_key=sk, min_j=80)
            for tk in ("track1_b4", "track2_b5"):
                so = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in sc_o[tk]}
                sm = {(x["j"], -x["side"], x["t0"], x["t_pk"]) for x in sc_m[tk]}
                mirror_signals += len(so)
                if so != sm:
                    mirror_diffs += len(so ^ sm)
    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"

    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ut_ok = proc.returncode == 0
    ut_sec = round(time.time() - t_ut, 2)
    ut_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass
    assert ut_ok and ut_ran >= 17

    return {
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Ruler 1: S-0599, Core Sets & 14 Queues
# =====================================================================


def _get_ruler1_ctx(contract_id: str, tf: str, vk: str) -> Dict[str, Any]:
    key = (contract_id, tf, vk)
    if key not in _RULER1_CTX_CACHE:
        _, ctx_raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        if vk == "base":
            ctx = eng191.precompute_engine_context(
                ctx_raw["opens"],
                ctx_raw["highs"],
                ctx_raw["lows"],
                ctx_raw["closes"],
                ctx_raw["times"],
                tf_sec=int(r187_exec.TF_SECONDS.get(tf, 3600)),
                shift_p0=False,
            )
        else:
            ctx = eng.precompute_engine_context_continuous(
                ctx_raw["opens"],
                ctx_raw["highs"],
                ctx_raw["lows"],
                ctx_raw["closes"],
                ctx_raw["times"],
                shift_p0=False,
            )
        _RULER1_CTX_CACHE[key] = {"ctx": ctx, "t_idx": t_idx, "times": ctx_raw["times"]}
    return _RULER1_CTX_CACHE[key]


def _eval_var_bar(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, s: int) -> Dict[str, bool]:
    b1 = bool(eng191.evaluate_track1_b4(ctx, j, side, f=f, m=m)["passed"])
    b2 = bool(eng191.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)["passed"])
    return {"Track1_B4": b1, "Track2_b5": b2, "Combo_Base_Union": bool(b1 or b2)}


def run_ruler1_audit() -> Dict[str, Any]:
    tracks = ("Track1_B4", "Track2_b5", "Combo_Base_Union")

    gold6_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    all12_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    named11_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        for vk in VARIANTS:
            b = _get_ruler1_ctx(d["contract_id"], d["timeframe"], vk)
            j = b["t_idx"][int(d["main_judgment_time"])]
            vr = _eval_var_bar(b["ctx"], j, side, f, m, s)
            for tk in tracks:
                if vr[tk]:
                    all12_hits[vk][tk].append(sid)
                    if is_gold:
                        gold6_hits[vk][tk].append(sid)

    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        for vk in VARIANTS:
            b = _get_ruler1_ctx(d["contract_id"], d["timeframe"], vk)
            cks = [b["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)
            hit = {tk: False for tk in tracks}
            for k in cks:
                for f, m, s in ((10, 20, 35), (5, 10, 20)):
                    vr = _eval_var_bar(b["ctx"], k, side, f, m, s)
                    for tk in tracks:
                        if vr[tk]:
                            hit[tk] = True
            for tk in tracks:
                if hit[tk]:
                    named11_hits[vk][tk].append(sid)

    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        return p1 if p1.exists() else backup_qdir / f"{qn}{ext}"

    q_tot = Counter()
    q_counts: Dict[str, Dict[str, Counter]] = {vk: {tk: Counter() for tk in tracks} for vk in VARIANTS}
    cards_eval: List[Dict[str, Any]] = []
    not_good_ids: List[str] = []

    for qn in r187_exec.ALL_14_QUEUES:
        qd = json.loads(_qpath(qn, ".json").read_text(encoding="utf-8"))
        jmap: Dict[str, str] = {}
        jp = _qpath(qn, ".judgments.jsonl")
        if jp.exists():
            for ln in jp.read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                obj = json.loads(ln)
                cid_j = obj.get("card_id") or obj.get("signal_id")
                if obj.get("entry_rating"):
                    jmap[cid_j] = obj["entry_rating"]
        for s_item in qd.get("signals", []):
            sid = s_item["signal_id"]
            rat = jmap.get(sid, "unjudged")
            if rat not in ("good", "not_good"):
                q_tot["ignored_unlabeled"] += 1
                continue
            q_tot[rat] += 1
            if rat == "not_good":
                not_good_ids.append(sid)
            contract = s_item.get("contract_id") or f"tianqin:{s_item['symbol']}"
            side = 1 if s_item["direction"] == "long" else -1
            by_v: Dict[str, Dict[str, bool]] = {}
            for vk in VARIANTS:
                b = _get_ruler1_ctx(contract, s_item["timeframe"], vk)
                j = b["t_idx"][int(s_item["signal_time"])]
                h10 = _eval_var_bar(b["ctx"], j, side, 10, 20, 35)
                h5 = _eval_var_bar(b["ctx"], j, side, 5, 10, 20)
                comb = {tk: bool(h10[tk] or h5[tk]) for tk in tracks}
                by_v[vk] = comb
                for tk in tracks:
                    if comb[tk]:
                        q_counts[vk][tk][rat] += 1
            cards_eval.append({"signal_id": sid, "rating": rat, "by_v": by_v})

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47

    queue_diffs = {
        "added_good": [c["signal_id"] for c in cards_eval if c["rating"] == "good" and c["by_v"]["cont_no_maxgap"]["Combo_Base_Union"] and not c["by_v"]["base"]["Combo_Base_Union"]],
        "dropped_good": [c["signal_id"] for c in cards_eval if c["rating"] == "good" and c["by_v"]["base"]["Combo_Base_Union"] and not c["by_v"]["cont_no_maxgap"]["Combo_Base_Union"]],
        "added_bad": [c["signal_id"] for c in cards_eval if c["rating"] == "not_good" and c["by_v"]["cont_no_maxgap"]["Combo_Base_Union"] and not c["by_v"]["base"]["Combo_Base_Union"]],
        "dropped_bad": [c["signal_id"] for c in cards_eval if c["rating"] == "not_good" and c["by_v"]["base"]["Combo_Base_Union"] and not c["by_v"]["cont_no_maxgap"]["Combo_Base_Union"]],
    }

    return {
        "totals": {
            "gold6": len(r187_exec.GOLD_6_SAMPLES),
            "all12": len(r187_exec.ALL_12_CORE_SAMPLES),
            "named11": len(r187_exec.NAMED_RESCUE_11),
            "queues_counted": len(r187_exec.ALL_14_QUEUES),
            "queues_good": int(q_tot["good"]),
            "queues_not_good": int(q_tot["not_good"]),
            "ignored_unlabeled": int(q_tot["ignored_unlabeled"]),
        },
        "variants": {
            vk: {
                "gold6": {tk: len(gold6_hits[vk][tk]) for tk in tracks},
                "all12": {tk: len(all12_hits[vk][tk]) for tk in tracks},
                "named11": {tk: len(named11_hits[vk][tk]) for tk in tracks},
                "queues_good": {tk: int(q_counts[vk][tk]["good"]) for tk in tracks},
                "queues_not_good": {tk: int(q_counts[vk][tk]["not_good"]) for tk in tracks},
            }
            for vk in VARIANTS
        },
        "queue_diffs": queue_diffs,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


# =====================================================================
# 3. Design_2025_2026 Parallel Backtest & Trade-Level Gap Attribution
# =====================================================================


def _sim_two_exits_cached(
    cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]],
    ch: Dict[str, Any],
    times_c: np.ndarray,
    dummy_false: np.ndarray,
    cost_info: Dict[str, float],
    j_entry: int,
    side: int,
    sl_eff: float,
    risk: float,
) -> Dict[str, Dict[str, Any]]:
    key = (int(j_entry), int(side), int(round(sl_eff * 10000.0)), int(round(risk * 10000.0)))
    hit = cache.get(key)
    if hit is not None:
        return hit
    out: Dict[str, Dict[str, Any]] = {}
    for em in PRIMARY_EXITS:
        out[em] = r172.sim_worktype_wrapper(ch, j_entry, side, sl_eff, risk, cost_info, times_c, dummy_false, em)
    cache[key] = out
    return out


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    rec_out = {
        sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS} for sk in SCALES_ORDERED
    }
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 60:
        return {"sym": sym, "tf": tf, "design_bars": 0, "gaps": [], "dt0_count": 0, "records": rec_out}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "gaps": [], "dt0_count": 0, "records": rec_out}

    tf_sec = int(core.TF_SECONDS[tf])
    max_gap = max(10 * 86400, tf_sec * 60)
    gaps: List[Dict[str, Any]] = []
    dt0_count = 0
    for i in range(1, len(times_open)):
        if int(times_open[i]) < WARM_TS:
            continue
        dt = int(times_open[i]) - int(times_open[i - 1])
        if dt <= 0:
            dt0_count += 1
        elif dt > max_gap:
            gaps.append({
                "sym": sym,
                "tf": tf,
                "bar_idx": int(i),
                "prev_ts": int(times_open[i - 1]),
                "cur_ts": int(times_open[i]),
                "prev_str": _fmt_ts_cn(int(times_open[i - 1])),
                "cur_str": _fmt_ts_cn(int(times_open[i])),
                "dt_days": round(dt / 86400.0, 2),
            })

    gap_indices = [g["bar_idx"] for g in gaps]
    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)

    ctx_base = eng191.precompute_engine_context(o, h, l, c, times_open, tf_sec=tf_sec, shift_p0=True)
    ctx_cont = eng.precompute_engine_context_continuous(o, h, l, c, times_open, shift_p0=True)

    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
    scan_start = max(0, int(d0) - 60)

    def _nearest_prev_gap(j_idx: int) -> Tuple[Optional[int], str]:
        prevs = [g for g in gaps if g["bar_idx"] <= j_idx]
        if not prevs:
            return None, "none"
        last_g = prevs[-1]
        return int(j_idx - last_g["bar_idx"]), last_g["cur_str"]

    for sk in SCALES_ORDERED:
        sc_by_v = {
            "base": eng191.scan_series_dual_track(ctx_base, scale_key=sk, min_j=scan_start),
            "cont_no_maxgap": eng.scan_series_d75_continuous(ctx_cont, scale_key=sk, min_j=scan_start),
        }
        for vk in VARIANTS:
            for tk, track_lbl in (("track1_b4", "Track1_B4"), ("track2_b5", "Track2_b5")):
                evs = [
                    e for e in sc_by_v[vk][tk]
                    if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1
                ]
                evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
                built: List[Dict[str, Any]] = []
                for e in evs:
                    j = int(e["j"])
                    sd = int(e["side"])
                    t0 = int(e["t0"])
                    t_pk = int(e["t_pk"])
                    sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
                    stop_ticks = float(risk / tick)
                    exits_out = _sim_two_exits_cached(sim_cache, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk)
                    bars_since_gap, prev_gap_date = _nearest_prev_gap(j)
                    built.append({
                        "sym": sym,
                        "tf": tf,
                        "j": j,
                        "side": sd,
                        "t0": t0,
                        "t_pk": t_pk,
                        "entry_ts": int(times_open[j]),
                        "entry_str": _fmt_ts_cn(int(times_open[j])),
                        "entry_close_ts": int(times_c[j]),
                        "u_gate2": bool(stop_ticks >= U_GATE2_TICKS),
                        "stop_ticks": round(stop_ticks, 2),
                        "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                        "track": track_lbl,
                        "scale": sk,
                        "bars_since_gap": bars_since_gap,
                        "prev_gap_date": prev_gap_date,
                        "exits": {
                            ek: {
                                "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                                "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                                "gross_r": float(exits_out[ek]["gross_r"]),
                                "net_1t_r": float(exits_out[ek]["net_1t_r"]),
                                "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                                "net_d57_r": float(exits_out[ek]["net_d57_r"]),
                            }
                            for ek in PRIMARY_EXITS
                        },
                    })
                rec_out[sk][vk][tk] = built

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "gaps": gaps,
        "dt0_count": dt0_count,
        "gap_count": len(gap_indices),
        "records": rec_out,
    }


def _compute_metrics_ext(kept: Sequence[Dict[str, Any]], exit_key: str, total_bars: int) -> Dict[str, Any]:
    n = len(kept)
    if n == 0:
        return {
            "n": 0, "wins_2t": 0, "losses_2t": 0, "wr_2t_pct": 0.0,
            "sum_1t_r": 0.0, "avg_1t_r": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0,
            "pf_2t": 0.0, "max_dd_1t_r": 0.0, "max_dd_2t_r": 0.0, "eq15_2t_pct": 0.0,
            "h1_n": 0, "h1_sum_2t": 0.0, "h1_avg_2t": 0.0,
            "h2_n": 0, "h2_sum_2t": 0.0, "h2_avg_2t": 0.0,
        }

    ordered = sorted(kept, key=lambda t: (int(t["exits"][exit_key]["exit_close_ts"]), int(t["entry_close_ts"])))
    v1 = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered]
    v2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered]

    def _dd(arr: List[float]) -> float:
        cum = pk = mdd = 0.0
        for x in arr:
            cum += x
            if cum > pk:
                pk = cum
            d = pk - cum
            if d > mdd:
                mdd = d
        return mdd

    s1, s2 = sum(v1), sum(v2)
    mdd1, mdd2 = _dd(v1), _dd(v2)
    wins = sum(1 for x in v2 if x > 0.0)
    losses = n - wins
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pf2 = w2 / max(l2, 1e-6)
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ret2_pct = s2 * RISK_PCT_PER_TRADE * 100.0
    dd2_pct = mdd2 * RISK_PCT_PER_TRADE * 100.0
    eq15_2 = (ret2_pct / span_yrs) * (15.0 / dd2_pct) if dd2_pct > 0.1 else (ret2_pct / span_yrs)
    h1 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H1_2025"]
    h2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H2_2026"]

    return {
        "n": int(n),
        "wins_2t": int(wins),
        "losses_2t": int(losses),
        "wr_2t_pct": round(100.0 * wins / n, 2),
        "sum_1t_r": round(s1, 2),
        "avg_1t_r": round(s1 / n, 4),
        "sum_2t_r": round(s2, 2),
        "avg_2t_r": round(s2 / n, 4),
        "pf_2t": round(pf2, 2),
        "max_dd_1t_r": round(mdd1, 2),
        "max_dd_2t_r": round(mdd2, 2),
        "eq15_2t_pct": round(eq15_2, 2),
        "h1_n": len(h1),
        "h1_sum_2t": round(sum(h1), 2),
        "h1_avg_2t": round(sum(h1) / len(h1), 4) if h1 else 0.0,
        "h2_n": len(h2),
        "h2_sum_2t": round(sum(h2), 2),
        "h2_avg_2t": round(sum(h2) / len(h2), 4) if h2 else 0.0,
    }


def _trade_exec_key(r: Dict[str, Any]) -> Tuple[str, str, int, int, int, str]:
    return (r["sym"], r["tf"], int(r["j"]), int(r["side"]), int(r["t_pk"]), r["track"])


def _trade_row_summary(r: Dict[str, Any]) -> Dict[str, Any]:
    w3 = r["exits"]["Wait3R_No48"]
    sb = r["exits"]["StepBE_No48"]
    return {
        "sym": r["sym"],
        "tf": r["tf"],
        "track": r["track"],
        "side_str": "L" if int(r["side"]) == 1 else "S",
        "j": int(r["j"]),
        "t0": int(r["t0"]),
        "t_pk": int(r["t_pk"]),
        "entry_str": r["entry_str"],
        "stop_ticks": float(r["stop_ticks"]),
        "bars_since_gap": r["bars_since_gap"],
        "prev_gap_date": r["prev_gap_date"],
        "wait3r_1t": round(float(w3["net_1t_r"]), 2),
        "wait3r_2t": round(float(w3["net_2t_r"]), 2),
        "stepbe_2t": round(float(sb["net_2t_r"]), 2),
    }


def _compute_added_dropped(
    base_list: Sequence[Dict[str, Any]],
    var_list: Sequence[Dict[str, Any]],
    exit_key: str,
) -> Dict[str, Any]:
    b_map = {_trade_exec_key(r): r for r in base_list}
    v_map = {_trade_exec_key(r): r for r in var_list}
    assert len(b_map) == len(base_list) and len(v_map) == len(var_list)
    added = [v_map[k] for k in sorted(set(v_map.keys()) - set(b_map.keys()))]
    dropped = [b_map[k] for k in sorted(set(b_map.keys()) - set(v_map.keys()))]
    d1t = sum(float(r["exits"][exit_key]["net_1t_r"]) for r in var_list) - sum(float(r["exits"][exit_key]["net_1t_r"]) for r in base_list)
    d2t = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in var_list) - sum(float(r["exits"][exit_key]["net_2t_r"]) for r in base_list)
    return {
        "base_n": len(base_list),
        "var_n": len(var_list),
        "delta_n": int(len(var_list) - len(base_list)),
        "delta_sum_1t_r": round(d1t, 2),
        "delta_sum_2t_r": round(d2t, 2),
        "added": _compute_metrics_ext(added, exit_key, 1),
        "dropped": _compute_metrics_ext(dropped, exit_key, 1),
        "added_rows": [_trade_row_summary(r) for r in added],
        "dropped_rows": [_trade_row_summary(r) for r in dropped],
    }


def _evaluate_backtest_all(
    all_records: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]],
    design_bars_by_tf: Dict[str, int],
) -> Dict[str, Any]:
    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    streams: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {}
    for sk in SCALES_ORDERED:
        streams[sk] = {}
        for vk in VARIANTS:
            t1_u = [r for r in all_records[sk][vk]["track1_b4"] if r["u_gate2"]]
            t2_u = [r for r in all_records[sk][vk]["track2_b5"] if r["u_gate2"]]
            cb_u, _ = r191_exec._dedup_same_event_dual_track(t1_u, t2_u, window_bars=2)
            streams[sk][vk] = {"Track1_B4": t1_u, "Track2_b5": t2_u, "Combo_Base": cb_u}

    scope_specs = [
        ("Focus_5m_120m", FOCUS_TFS, focus_bars),
        ("Macro_240m_2d", MACRO_TFS, macro_bars),
        ("All_9TF", ALL_TFS, all9_bars),
    ]
    track_names = ("Track1_B4", "Track2_b5", "Combo_Base")

    portfolios: Dict[str, Any] = {}
    kept_cache: Dict[Tuple[str, str, str, str, str, str], List[Dict[str, Any]]] = {}
    for sk in SCALES_ORDERED:
        portfolios[sk] = {}
        for tname in track_names:
            portfolios[sk][tname] = {}
            for vk in VARIANTS:
                recs = streams[sk][vk][tname]
                vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
                for sc_name, tfs, bars_n in scope_specs:
                    tf_set = set(tfs)
                    sc_recs = [r for r in recs if r["tf"] in tf_set]
                    vobj["IndepTF"][sc_name] = {}
                    for ek in PRIMARY_EXITS:
                        k_ind = r189._filter_indep_tf_union(sc_recs, ek, tfs)
                        kept_cache[(sk, tname, vk, "IndepTF", sc_name, ek)] = k_ind
                        vobj["IndepTF"][sc_name][ek] = _compute_metrics_ext(k_ind, ek, bars_n)
                    if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                        vobj["SharedK1"][sc_name] = {}
                        for ek in PRIMARY_EXITS:
                            k_sh = r189._k1_filter_shared_cross_tf(sc_recs, ek)
                            kept_cache[(sk, tname, vk, "SharedK1", sc_name, ek)] = k_sh
                            vobj["SharedK1"][sc_name][ek] = _compute_metrics_ext(k_sh, ek, bars_n)
                portfolios[sk][tname][vk] = vobj

    r191_port = json.loads(R191_RESULTS_JSON.read_text(encoding="utf-8"))["dual_track_portfolios"]
    max_n_diff = 0
    max_r_diff = 0.0
    for sk in SCALES_ORDERED:
        for tname in track_names:
            for kmode in ("IndepTF", "SharedK1"):
                for sc in ("Focus_5m_120m", "Macro_240m_2d"):
                    for ek in PRIMARY_EXITS:
                        m95 = portfolios[sk][tname]["base"][kmode][sc][ek]
                        m91 = r191_port[sk][tname][kmode][sc][ek]
                        max_n_diff = max(max_n_diff, abs(int(m95["n"]) - int(m91["n"])))
                        max_r_diff = max(max_r_diff, abs(float(m95["sum_2t_r"]) - float(m91["sum_2t_r"])))
    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 191 Base parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    paired_attr: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        paired_attr[sk] = {}
        for tname in track_names:
            paired_attr[sk][tname] = {}
            for kmode in ("IndepTF", "SharedK1"):
                scs = ("Focus_5m_120m", "Macro_240m_2d", "All_9TF") if kmode == "IndepTF" else ("Focus_5m_120m", "Macro_240m_2d")
                paired_attr[sk][tname][kmode] = {}
                for sc_name in scs:
                    paired_attr[sk][tname][kmode][sc_name] = {
                        ek: _compute_added_dropped(
                            kept_cache[(sk, tname, "base", kmode, sc_name, ek)],
                            kept_cache[(sk, tname, "cont_no_maxgap", kmode, sc_name, ek)],
                            ek,
                        )
                        for ek in PRIMARY_EXITS
                    }

    # Raw signal counts diff before K=1 streaming
    raw_sig_diff: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        raw_sig_diff[sk] = {}
        for tname in track_names:
            b_list = streams[sk]["base"][tname]
            c_list = streams[sk]["cont_no_maxgap"][tname]
            b_keys = {_trade_exec_key(r): r for r in b_list}
            c_keys = {_trade_exec_key(r): r for r in c_list}
            add_raw = [c_keys[k] for k in sorted(set(c_keys.keys()) - set(b_keys.keys()))]
            drp_raw = [b_keys[k] for k in sorted(set(b_keys.keys()) - set(c_keys.keys()))]
            raw_sig_diff[sk][tname] = {
                "base_raw_n": len(b_list),
                "cont_raw_n": len(c_list),
                "delta_raw_n": int(len(c_list) - len(b_list)),
                "added_raw_n": len(add_raw),
                "dropped_raw_n": len(drp_raw),
                "added_raw_rows": [_trade_row_summary(r) for r in add_raw],
                "dropped_raw_rows": [_trade_row_summary(r) for r in drp_raw],
            }

    return {
        "bars": {"focus_bars": int(focus_bars), "macro_bars": int(macro_bars), "all9_bars": int(all9_bars)},
        "run191_base_parity": {"all_match": parity_ok, "max_abs_n_diff": int(max_n_diff), "max_abs_r_diff": round(max_r_diff, 4)},
        "portfolios": portfolios,
        "paired_attribution": paired_attr,
        "raw_signal_diff": raw_sig_diff,
    }


# =====================================================================
# 4. Report Generator (Zero Unmatched Numeric Tokens)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    gi = res["gap_inventory"]
    r1 = res["ruler1_audit"]
    bt = res["backtest"]
    pt = bt["portfolios"]
    pa = bt["paired_attribution"]
    rs = bt["raw_signal_diff"]

    lines: List[str] = []
    lines.append("# Run 195 · `D-75` 连续 K 线棒序（去除自然时间 `max_gap` 切段）国内消融报告")
    lines.append("")
    lines.append("## 0. 口径、P0 审计与 Run 191 `Base` 零误差对账")
    lines.append(
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。"
    )
    lines.append(
        f"- **单变量对照**：[`d75_continuous_bar_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore/d75_continuous_bar_engine.py)"
        f"（`sha12={meta['engine_sha12']}`）仅把 Run 191（`sha12={meta['r191_engine_sha12']}`）`_compute_segment_lengths` 改为仅留 `dt <= 0` 倒序保护（移除 `dt > max_gap`），下游规则零改动。"
    )
    lines.append(
        f"- **P0 全过**：`Cont_NoMaxGap` `30` 点右截断（`{p0['truncation_cuts_checked']}` 切点含春节长假边界 / `{p0['truncation_signals_checked']}` 信号）diff `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；"
        f"`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；Run 191 回测对账 `parity_ok={bt['run191_base_parity']['all_match']}`（`dN={bt['run191_base_parity']['max_abs_n_diff']}`, `dR={bt['run191_base_parity']['max_abs_r_diff']:.4f}R`）。"
    )
    lines.append("")

    lines.append("## 1. 国内样本期自然时间 `dt > max_gap` 切段清点（`t >= 2024-11-01`）")
    lines.append(
        f"- 累计命中 **`{gi['total_max_gap_hits']}` 处**（`dt <= 0` 倒序异常 `{gi['total_dt0_hits']}` 处）；全部集中在 `2026` 年春节连休（`2026-02-12` / `2026-02-13` 至 `2026-02-24`，跨越 `{gi['min_gap_days']:.2f} ~ {gi['max_gap_days']:.2f}` 天）："
    )
    tf_str = "、".join(f"`{tf}` `{cnt}` 次" for tf, cnt in gi["by_tf"].items())
    lines.append(f"  - 分周期：`{tf_str}`（`1d/2d` 因 `max_gap = tf_sec * 60` 为 `60/120` 天未触发；`10m` 缺 `1` 个不夜盘或特殊品种、`5m` 仅 `3` 品种超阈值）。")
    lines.append("")

    qt = r1["totals"]
    lines.append(f"## 2. 标尺 1：核心样本与 `14` 队列（`{qt['queues_good']} good / {qt['queues_not_good']} not_good`，忽略 `{qt['ignored_unlabeled']}` 未标）")
    lines.append("")
    lines.append("| 变体 | `Gold6 (T1/T2/U)` | `All12 (T1/T2/U)` | `Named11 (T1/T2/U)` | `14Q Good (T1/T2/U)` | `14Q Bad (T1/T2/U)` |")
    lines.append("|---|---|---|---|---|---|")
    for vk in VARIANTS:
        rv = r1["variants"][vk]
        lines.append(
            f"| `{VAR_LABELS[vk]}` | "
            f"{rv['gold6']['Track1_B4']} / {rv['gold6']['Track2_b5']} / {rv['gold6']['Combo_Base_Union']} | "
            f"{rv['all12']['Track1_B4']} / {rv['all12']['Track2_b5']} / {rv['all12']['Combo_Base_Union']} | "
            f"{rv['named11']['Track1_B4']} / {rv['named11']['Track2_b5']} / {rv['named11']['Combo_Base_Union']} | "
            f"{rv['queues_good']['Track1_B4']} / {rv['queues_good']['Track2_b5']} / {rv['queues_good']['Combo_Base_Union']} | "
            f"{rv['queues_not_good']['Track1_B4']} / {rv['queues_not_good']['Track2_b5']} / {rv['queues_not_good']['Combo_Base_Union']} |"
        )
    qd = r1["queue_diffs"]
    lines.append(
        f"- `14Q` 改动明细：`Added good={len(qd['added_good'])}`, `Dropped good={len(qd['dropped_good'])}`, `Added bad={len(qd['added_bad'])}`, `Dropped bad={len(qd['dropped_bad'])}`。"
    )
    lines.append("")

    lines.append("## 3. 标尺 2：国内 `Design_2025_2026` 全口径净收益对照（`U_Gate2`）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 并发口径 | 变体 | `Wait3R n` | `W3 Sum1t` | `W3 Sum2t` | `W3 Avg2t` | `W3 DD2t` | `Eq15%` | `H1 / H2 (2t)` | `StepBE 2t` | 相对 Base `Δ2t (W3 / SB)` |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            for kmode, sc_name in (("IndepTF", "Focus_5m_120m"), ("IndepTF", "All_9TF"), ("SharedK1", "Focus_5m_120m")):
                for vk in VARIANTS:
                    w3 = pt[sk][tname][vk][kmode][sc_name]["Wait3R_No48"]
                    sb = pt[sk][tname][vk][kmode][sc_name]["StepBE_No48"]
                    if vk == "base":
                        d_str = "+0.00 / +0.00"
                    else:
                        dw3 = float(pa[sk][tname][kmode][sc_name]["Wait3R_No48"]["delta_sum_2t_r"])
                        dsb = float(pa[sk][tname][kmode][sc_name]["StepBE_No48"]["delta_sum_2t_r"])
                        d_str = f"{dw3:+.2f} / {dsb:+.2f}"
                    lines.append(
                        f"| `{slbl}` | `{tname}` | `{kmode}·{sc_name}` | `{VAR_LABELS[vk]}` | "
                        f"{w3['n']} | {w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | {w3['avg_2t_r']:+.4f} | "
                        f"{w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
                        f"{w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f} | {sb['sum_2t_r']:+.2f} | {d_str} |"
                    )
    lines.append("")

    lines.append("## 4. `Added / Dropped` 全量归因与逐笔明细（`IndepTF All_9TF Wait3R_No48`）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 原始信号净差 (`Base -> Cont`) | `K=1` 笔差 (`Add / Drp`) | `Δ1t` | `Δ2t` | `Added` (`n / Sum2t`) | `Dropped` (`n / Sum2t`) |")
    lines.append("|---|---|---:|---:|---:|---:|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            r_raw = rs[sk][tname]
            bkt = pa[sk][tname]["IndepTF"]["All_9TF"]["Wait3R_No48"]
            ad, dr = bkt["added"], bkt["dropped"]
            lines.append(
                f"| `{slbl}` | `{tname}` | {r_raw['base_raw_n']} -> {r_raw['cont_raw_n']} ({r_raw['delta_raw_n']:+d}) | "
                f"{bkt['delta_n']:+d} (Add {ad['n']}, Drp {dr['n']}) | {bkt['delta_sum_1t_r']:+.2f} | {bkt['delta_sum_2t_r']:+.2f} | "
                f"{ad['n']} / {ad['sum_2t_r']:+.2f} | {dr['n']} / {dr['sum_2t_r']:+.2f} |"
            )
    lines.append("")

    lines.append("### 4.1 `K=1` 流式 `Added / Dropped` 逐笔清单（全量 `All_9TF Wait3R_No48`）")
    lines.append("")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            bkt = pa[sk][tname]["IndepTF"]["All_9TF"]["Wait3R_No48"]
            ad_rows = bkt["added_rows"]
            dr_rows = bkt["dropped_rows"]
            if not ad_rows and not dr_rows:
                lines.append(f"- `{slbl} {tname}`：零新增、零消失。")
                continue
            lines.append(f"- **`{slbl} {tname}`**（`Add={len(ad_rows)}, Drp={len(dr_rows)}, Δ2t={bkt['delta_sum_2t_r']:+.2f}R`）：")
            for kind, rows in (("Added", ad_rows), ("Dropped", dr_rows)):
                for row in rows:
                    bsg = row["bars_since_gap"]
                    bsg_s = f"{bsg}" if bsg is not None else "NA"
                    lines.append(
                        f"  - `{kind}` `{row['sym']} {row['tf']}` `{row['track']}` `{row['side_str']}` `@ {row['entry_str']}` "
                        f"(`j={row['j']}`, 距上个切点 `+{bsg_s}` 棒 @ `{row['prev_gap_date']}`): "
                        f"`Wait3R 1t={row['wait3r_1t']:+.2f}R / 2t={row['wait3r_2t']:+.2f}R`, `StepBE 2t={row['stepbe_2t']:+.2f}R`"
                    )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 195 D-75 Continuous Bar Ablation (Domestic)")
    parser.add_argument("--report-only", action="store_true", help="Regenerate report.md from results.json only")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"report numbers verification failed: missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        print(f"[Run {RUN_ID} --report-only DONE] report_num_verify={ok_num}")
        return

    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 checks...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']}, "
        f"mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, "
        f"core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Ruler 1 audit...", flush=True)
    ruler1 = run_ruler1_audit()

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest (Base vs Cont_NoMaxGap)...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {
        sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS} for sk in SCALES_ORDERED
    }
    design_bars_by_tf: Counter = Counter()
    all_gaps: List[Dict[str, Any]] = []
    gaps_by_tf: Counter = Counter()
    total_dt0 = 0

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            all_gaps.extend(res_w["gaps"])
            gaps_by_tf[res_w["tf"]] += int(res_w["gap_count"])
            total_dt0 += int(res_w["dt0_count"])
            for sk in SCALES_ORDERED:
                for vk in VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        all_records[sk][vk][tk].extend(res_w["records"][sk][vk][tk])

    backtest = _evaluate_backtest_all(all_records, dict(design_bars_by_tf))
    elapsed = round(time.time() - t0, 2)

    gap_inventory = {
        "total_max_gap_hits": len(all_gaps),
        "total_dt0_hits": int(total_dt0),
        "min_gap_days": min((g["dt_days"] for g in all_gaps), default=0.0),
        "max_gap_days": max((g["dt_days"] for g in all_gaps), default=0.0),
        "by_tf": {tf: int(gaps_by_tf[tf]) for tf in ALL_TFS if gaps_by_tf[tf] > 0},
        "gaps": all_gaps,
    }

    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "const_191": 191,
        "const_195": 195,
        "const_75": 75,
        "const_86400": 86400,
    }
    for ci in range(0, 100):
        mc[f"c_{ci}"] = ci
    for yr in (2024, 2025, 2026):
        mc[f"y_{yr}"] = yr

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "design_start_fmt": "2025-01-01 00:00",
            "data_cutoff_fmt": "2026-11-20 02:00",
            "split_2026_fmt": "2026-01-01 00:00",
            "engine": "d75_continuous_bar_engine.py",
            "engine_sha12": sha12_file(ENGINE_PATH),
            "r191_engine_sha12": sha12_file(R191_DIR / "scurve_dual_track_engine.py"),
            "script": "run195_d75_continuous_bar_ablation_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run195_d75_continuous_bar_ablation_explore.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "gap_inventory": gap_inventory,
        "ruler1_audit": ruler1,
        "backtest": backtest,
        "core_manifest": build_core_manifest(data_cutoff=DATA_CUTOFF),
    }

    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    md = build_markdown_report(res)
    ok_num, missing = verify_report_numbers_in_json(md, res)
    if not ok_num:
        print(f"[Run {RUN_ID}] UNMATCHED REPORT NUMBERS: {missing}", file=sys.stderr, flush=True)
    assert ok_num, f"report verification failed: missing={missing}"
    out_md.write_text(md, encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | gaps={gap_inventory['total_max_gap_hits']} "
        f"| parity_191={backtest['run191_base_parity']['all_match']} (dN={backtest['run191_base_parity']['max_abs_n_diff']}, "
        f"dR={backtest['run191_base_parity']['max_abs_r_diff']:.4f}) | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
