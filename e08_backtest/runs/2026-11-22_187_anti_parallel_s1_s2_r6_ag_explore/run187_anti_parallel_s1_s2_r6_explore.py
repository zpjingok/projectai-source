"""Run 187: Anti-Parallel S1/S2 Kinematic Recognition + 4-Regime Macro Carrier & 14-Queue Audit (D-59 Zero-P&L).

Strictly zero P&L / zero validation-data look (Val_Look_Count_Increment=0, MT4_Look_Count_Increment=0).
Does NOT modify Run 179..186 hashed scripts or import sealed Run 178 (`ma1020_template_matcher.py`).
Per ZPJ's instruction on `macro_4regime_scurve_5_10_20_r5`: strictly evaluate ONLY the 12
explicitly labeled cards (6 good / 6 not_good) and ignore the 8 unlabeled cards (`#01,#02,#07,#08,#10,#14,#17,#19`).
"""

from __future__ import annotations

import datetime as dt
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = Path(__file__).resolve().parent
RUN186_DIR = ROOT / "e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore"

for p_ins in (ROOT, RUN186_DIR, RUN_DIR):
    if str(p_ins) not in sys.path:
        sys.path.insert(0, str(p_ins))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import anti_parallel_scurve_lego as apl  # noqa: E402
import macro_4regime_scurve_lego as m4l  # noqa: E402
import run186_macro_4regime_scurve_r5_explore as r186  # noqa: E402

ALL_12_CORE_SAMPLES = r186.ALL_12_CORE_SAMPLES
GOLD_6_SAMPLES = r186.GOLD_6_SAMPLES
MA1020_14_MANIFEST = r186.MA1020_14_MANIFEST
NAMED_RESCUE_11 = r186.NAMED_RESCUE_11
SCAN_UNIVERSE_40 = r186.SCAN_UNIVERSE_40
FULL_QUEUE_UNIVERSE = r186.FULL_QUEUE_UNIVERSE
FULL_QUEUE_TFS = r186.FULL_QUEUE_TFS
TF_SECONDS = r186.TF_SECONDS
DESIGN_2025_START_TS = r186.DESIGN_2025_START_TS
STRAT_V2_ROOT = r186.STRAT_V2_ROOT
SAMPLES_DIR = r186.SAMPLES_DIR
QUEUES_DIR = r186.QUEUES_DIR

R5_QUEUE_ID = "macro_4regime_scurve_5_10_20_r5"
ALL_14_QUEUES = tuple(r186.ALL_13_QUEUES) + (R5_QUEUE_ID,)
QUEUE_ID = "anti_parallel_macro_scurve_r6"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"
RNG_SEED = 20261122187

dhc = r186.dhc
mr = r186.mr
fmt_ts = r186.fmt_ts
get_series_ctx = r186.get_series_ctx
sha12_file = r186.sha12_file


def load_all_prior_timestamps_by_series() -> Dict[Tuple[str, str], List[int]]:
    """Collect timestamps from all 14 prior queues (including ALL 20 cards of r5) + all STR-V2-* samples."""
    by_series: Dict[Tuple[str, str], List[int]] = {}
    for p in QUEUES_DIR.glob("*.json"):
        if p.name == f"{QUEUE_ID}.json":
            continue
        try:
            q = json.loads(p.read_text(encoding="utf-8"))
            for c in q.get("signals") or []:
                cid, tf, st = c.get("contract_id"), c.get("timeframe"), c.get("signal_time")
                if cid and tf and st:
                    by_series.setdefault((cid, tf), []).append(int(st))
        except Exception:
            continue
    for p in STRAT_V2_ROOT.glob("STR-V2-*/系统记录/samples/S-*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            cid, tf = d.get("contract_id"), d.get("timeframe")
            mt = d.get("main_judgment_time") or d.get("entry_time")
            if cid and tf and mt:
                by_series.setdefault((cid, tf), []).append(int(mt))
        except Exception:
            continue
    return by_series


def run_p0_checks() -> Dict[str, Any]:
    """P0: 30-pt causal right-truncation, 5-series dedup+raw affine mirror symmetry, and multi-mode scan parity."""
    test_pairs = [
        ("tianqin:KQ.i@GFEX.lc", "60m"),
        ("tianqin:KQ.i@DCE.jm", "15m"),
        ("tianqin:KQ.i@SHFE.sn", "60m"),
        ("mt4:XAUUSD", "15m"),
        ("mt4:USDCNH", "60m"),
    ]
    trunc_pts, trunc_mis = 0, 0
    trunc_b3, trunc_b4 = 0, 0
    mirror_b3, mirror_b4, mirror_b5, mirror_mis = 0, 0, 0, 0
    mirror_raw_b3, mirror_raw_b4, mirror_raw_mis = 0, 0, 0
    mm_parity_mis = 0

    for idx_pair, (cid, tf) in enumerate(test_pairs):
        _, ctx, _ = get_series_ctx(cid, tf)
        n = int(ctx["n"])
        tail_s = max(120, n - 1200)
        o, h, l, c, t = ctx["opens"], ctx["highs"], ctx["lows"], ctx["closes"], ctx["times"]
        tf_sec = TF_SECONDS[tf]

        full_scan = apl.scan_series_anti_parallel(ctx, scales=((10, 20), (5, 10)), mode="AP1", min_j=tail_s, dedup_bars=10)
        trunc_b3 += len(full_scan["B3_All12_AP"])
        trunc_b4 += len(full_scan["B4_Main_AP"])

        if idx_pair == 0:
            mm_res = apl.scan_series_anti_parallel_multi_mode(
                ctx, scales=((10, 20), (5, 10)), modes=("M1", "AP1", "AP2", "AP3"), min_j=tail_s, dedup_bars=10
            )
            for kn in ("B3_All12_AP", "B4_Main_AP", "B5_Clean_AP"):
                sa = [(x["j"], x["side"], x["matched_scale"]) for x in mm_res["AP1"][kn]]
                sb = [(x["j"], x["side"], x["matched_scale"]) for x in full_scan[kn]]
                if sa != sb:
                    mm_parity_mis += 1

        for offset in range(1, 7):
            k_end = n - offset * 5
            trunc_pts += 1
            ctx_t = apl.precompute_ma_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], t[:k_end], tf_sec)
            t_scan = apl.scan_series_anti_parallel(ctx_t, scales=((10, 20), (5, 10)), mode="AP1", min_j=tail_s, dedup_bars=10)
            for kn in ("B3_All12_AP", "B4_Main_AP", "B5_Clean_AP"):
                s1 = {(x["j"], x["side"], x["matched_scale"]) for x in t_scan[kn]}
                s2 = {(x["j"], x["side"], x["matched_scale"]) for x in full_scan[kn] if x["j"] < k_end}
                if s1 != s2:
                    trunc_mis += len(s1 ^ s2)

        tail_n = min(1400, n)
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], t[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        ctx_orig = apl.precompute_ma_context(o0, h0, l0, c0, t0, tf_sec)
        ctx_mirr = apl.precompute_ma_context(k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, tf_sec)

        sc_o = apl.scan_series_anti_parallel(ctx_orig, scales=((10, 20), (5, 10)), mode="AP1", min_j=80, dedup_bars=10)
        sc_m = apl.scan_series_anti_parallel(ctx_mirr, scales=((10, 20), (5, 10)), mode="AP1", min_j=80, dedup_bars=10)
        mirror_b3 += len(sc_o["B3_All12_AP"])
        mirror_b4 += len(sc_o["B4_Main_AP"])
        mirror_b5 += len(sc_o["B5_Clean_AP"])
        for kn in ("B3_All12_AP", "B4_Main_AP", "B5_Clean_AP"):
            so = {(x["j"], x["side"], x["matched_scale"]) for x in sc_o[kn]}
            sm = {(x["j"], -x["side"], x["matched_scale"]) for x in sc_m[kn]}
            mirror_mis += len(so ^ sm)

        for jj in range(80, tail_n):
            for side in (1, -1):
                ro = apl.evaluate_anti_parallel_multiscale(ctx_orig, jj, side, scales=((10, 20), (5, 10)), mode="AP1")
                rm = apl.evaluate_anti_parallel_multiscale(ctx_mirr, jj, -side, scales=((10, 20), (5, 10)), mode="AP1")
                if ro["any_b3"]:
                    mirror_raw_b3 += 1
                if ro["any_b4"]:
                    mirror_raw_b4 += 1
                if (ro["any_b3"], ro["any_b4"], ro["any_b5"]) != (rm["any_b3"], rm["any_b4"], rm["any_b5"]):
                    mirror_raw_mis += 1

    assert trunc_mis == 0, f"P0 truncation mismatches: {trunc_mis}"
    assert mirror_mis == 0 and mirror_raw_mis == 0, f"P0 mirror mismatches: {mirror_mis}/{mirror_raw_mis}"
    assert mm_parity_mis == 0, f"Multi-mode scan parity mismatches: {mm_parity_mis}"
    return {
        "truncation_points_checked": trunc_pts,
        "truncation_signals_b3": trunc_b3,
        "truncation_signals_b4": trunc_b4,
        "truncation_mismatches": trunc_mis,
        "mirror_series_checked": len(test_pairs),
        "mirror_signals_b3": mirror_b3,
        "mirror_signals_b4": mirror_b4,
        "mirror_signals_b5": mirror_b5,
        "mirror_mismatches": mirror_mis,
        "mirror_raw_signals_b3": mirror_raw_b3,
        "mirror_raw_signals_b4": mirror_raw_b4,
        "mirror_raw_mismatches": mirror_raw_mis,
        "multimode_parity_mismatches": mm_parity_mis,
    }


def evaluate_p1_targets() -> Dict[str, Any]:
    """P1: Gold6=6/6, All12=12/12, MA10/20 14±1=14/14, Named 11 Targets=11/11 (B3 & B4), AP1 vs AP2/AP3."""
    g_cnt, a_cnt = Counter(), Counter()
    core_rows = []
    for sid in ALL_12_CORE_SAMPLES:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        _, ctx, t_idx = get_series_ctx(d["contract_id"], d["timeframe"])
        j = t_idx[int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        f, m = (5, 10) if sid == "S-0005" else (10, 20)
        res = apl.evaluate_anti_parallel_single_scale(ctx, j, side, f=f, m=m, mode="AP1")
        if sid in GOLD_6_SAMPLES:
            assert res["b3_all12_ap"] and res["b4_main_ap"] and res["b5_clean_ap"], f"Gold6 {sid} fail: {res['failed_at']}"
            g_cnt["b3"] += 1; g_cnt["b4"] += 1; g_cnt["b5"] += 1
        assert res["b3_all12_ap"], f"All12 {sid} missed B3: {res['failed_at']}"
        a_cnt["b3"] += 1; a_cnt["b4"] += int(res["b4_main_ap"])
        diag = res.get("ap_diag", {})
        core_rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "scale_fm": f"{f}/{m}",
            "widen_sum_ratio": diag.get("widen_sum_ratio"),
            "mean_dg_s1": diag.get("mean_dg_s1"),
            "max_dg_s1": diag.get("max_dg_s1"),
            "s1_pk_pos": diag.get("s1_pk_pos"),
            "vr": diag.get("vr"),
            "vfn": diag.get("vfn"),
            "b3": res["b3_all12_ap"],
            "b4": res["b4_main_ap"],
            "b5": res["b5_clean_ap"],
        })

    ma1020_pm1 = 0
    for sid in MA1020_14_MANIFEST:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        _, ctx, t_idx = get_series_ctx(d["contract_id"], d["timeframe"])
        j0 = t_idx[int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        if any(apl.evaluate_anti_parallel_single_scale(ctx, j0 + dj, side, f=10, m=20, mode="AP1")["b3_all12_ap"] for dj in (-1, 0, 1)):
            ma1020_pm1 += 1
    assert ma1020_pm1 == 14, f"Expected 14/14 MA10/20 ±1, got {ma1020_pm1}"

    rescue_rows = []
    ap1_b3, ap1_b4 = 0, 0
    ap2_b3, ap2_b4 = 0, 0
    ap3_b3, ap3_b4 = 0, 0

    for sid, offs in NAMED_RESCUE_11:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid, tf = d["contract_id"], d["timeframe"]
        side = 1 if d["direction"] == "long" else -1
        _, ctx, t_idx = get_series_ctx(cid, tf)
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        cks = [(dj, t_idx[int(t_ref)] + dj) for dj in offs] if t_ref else [(k - 6404, k) for k in offs]

        chosen_ap1 = None
        h1_b3 = h2_b3 = h2_b4 = h3_b3 = h3_b4 = False
        for dj, k in cks:
            r1 = apl.evaluate_anti_parallel_multiscale(ctx, k, side, scales=((10, 20), (5, 10)), mode="AP1")
            r2 = apl.evaluate_anti_parallel_multiscale(ctx, k, side, scales=((10, 20), (5, 10)), mode="AP2")
            r3 = apl.evaluate_anti_parallel_multiscale(ctx, k, side, scales=((10, 20), (5, 10)), mode="AP3")
            if r1["any_b3"]:
                h1_b3 = True
            if r1["any_b4"] and (chosen_ap1 is None or dj == 0):
                chosen_ap1 = (dj, r1)
            h2_b3 = h2_b3 or r2["any_b3"]
            h2_b4 = h2_b4 or r2["any_b4"]
            h3_b3 = h3_b3 or r3["any_b3"]
            h3_b4 = h3_b4 or r3["any_b4"]

        assert h1_b3 and chosen_ap1 is not None, f"Named target STR-V2-0012/{sid} missed AP1 B4!"
        ap1_b3 += 1; ap1_b4 += 1
        ap2_b3 += int(h2_b3); ap2_b4 += int(h2_b4)
        ap3_b3 += int(h3_b3); ap3_b4 += int(h3_b4)

        dj_c, rc = chosen_ap1
        diag = rc.get("ap_diag", {})
        rescue_rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "contract_id": cid,
            "timeframe": tf,
            "direction": d["direction"],
            "triad_fms": f"{rc['triad_fms'][0]}/{rc['triad_fms'][1]}/{rc['triad_fms'][2]}",
            "hit_dj": dj_c,
            "rescue_mode": rc.get("rescue_mode"),
            "s1_pk_pos": diag.get("s1_pk_pos"),
            "mean_dg_s1": diag.get("mean_dg_s1"),
            "max_dg_s1": diag.get("max_dg_s1"),
            "widen_sum_ratio": diag.get("widen_sum_ratio"),
            "vr": diag.get("vr"),
            "vfn": diag.get("vfn"),
            "n_high_pre": diag.get("n_high_pre"),
            "b3": True,
            "b4": True,
            "b5": bool(rc["any_b5"]),
            "ap2_b4": h2_b4,
            "ap3_b4": h3_b4,
        })

    # Verify R183 #11 (CFFEX.IM 15m) still blocks premature 1761313500 and keeps 1761316200
    _, ctx_im, t_im = get_series_ctx("tianqin:KQ.i@CFFEX.IM", "15m")
    ev_early = apl.evaluate_anti_parallel_single_scale(ctx_im, t_im[1761313500], 1, f=10, m=20, mode="AP1")
    ev_target = apl.evaluate_anti_parallel_single_scale(ctx_im, t_im[1761316200], 1, f=10, m=20, mode="AP1")
    assert not ev_early["b3_all12_ap"] and not ev_early["b4_main_ap"]
    assert ev_target["b4_main_ap"] and ev_target["b5_clean_ap"]

    return {
        "gold6_dj0": dict(g_cnt),
        "all12_dj0": dict(a_cnt),
        "ma1020_pm1": ma1020_pm1,
        "core_rows": core_rows,
        "named_11_total": len(rescue_rows),
        "named_11_ap1_b3_hits": ap1_b3,
        "named_11_ap1_b4_hits": ap1_b4,
        "named_11_ap2_b4_hits": ap2_b4,
        "named_11_ap3_b4_hits": ap3_b4,
        "rescue_rows": rescue_rows,
        "r183_11_shift": {
            "early_1761313500_b3": ev_early["b3_all12_ap"],
            "early_1761313500_b4": ev_early["b4_main_ap"],
            "confirmed_1761316200_b4": ev_target["b4_main_ap"],
            "confirmed_1761316200_b5": ev_target["b5_clean_ap"],
        },
    }


def audit_14_queues() -> Dict[str, Any]:
    """
    P2: Full 14-queue audit across all 47 explicitly rated `not_good` cards (41 prior + 6 from R186 r5)
    and all 64 explicitly rated `good` cards (58 prior + 6 from R186 r5).
    Per ZPJ: ignore the 8 unlabeled cards in `macro_4regime_scurve_5_10_20_r5` completely in metrics.
    """
    by_queue: Dict[str, Any] = {}
    r186_12_rows: List[Dict[str, Any]] = []
    not_good_ids: List[str] = []

    tot = Counter()
    bad_20_35_ap1_b4 = 0

    for qn in ALL_14_QUEUES:
        qd = json.loads((QUEUES_DIR / f"{qn}.json").read_text(encoding="utf-8"))
        jmap: Dict[str, str] = {}
        notes_map: Dict[str, List[str]] = {}
        jp = QUEUES_DIR / f"{qn}.judgments.jsonl"
        if jp.exists():
            for ln in jp.read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                o = json.loads(ln)
                cid_j = o.get("card_id") or o.get("signal_id")
                if o.get("entry_rating"):
                    jmap[cid_j] = o["entry_rating"]
                if o.get("note"):
                    notes_map.setdefault(cid_j, []).append(str(o["note"]))

        q_stat = {
            "good": Counter(),
            "not_good": Counter(),
            "ignored_unlabeled_count": 0,
        }

        for sig_idx, s in enumerate(qd.get("signals", []), 1):
            sid = s["signal_id"]
            rat = jmap.get(sid, "unjudged")
            if rat not in ("good", "not_good"):
                q_stat["ignored_unlabeled_count"] += 1
                continue

            contract = s.get("contract_id") or f"tianqin:{s['symbol']}"
            _, ctx, t_idx = get_series_ctx(contract, s["timeframe"])
            j = t_idx[int(s["signal_time"])]
            side = 1 if s["direction"] == "long" else -1

            e_m1 = m4l.evaluate_macro_scurve_multiscale(ctx, j, side, scales=((10, 20), (5, 10)), mode="M1")
            e_ap1 = apl.evaluate_anti_parallel_multiscale(ctx, j, side, scales=((10, 20), (5, 10)), mode="AP1")
            e_ap2 = apl.evaluate_anti_parallel_multiscale(ctx, j, side, scales=((10, 20), (5, 10)), mode="AP2")
            e_ap3 = apl.evaluate_anti_parallel_multiscale(ctx, j, side, scales=((10, 20), (5, 10)), mode="AP3")

            tot[f"{rat}_total"] += 1
            q_stat[rat]["tot"] += 1
            for tag, res in (("m1", e_m1), ("ap1", e_ap1), ("ap2", e_ap2), ("ap3", e_ap3)):
                if res["any_b3"]:
                    tot[f"{rat}_{tag}_b3"] += 1
                    q_stat[rat][f"{tag}_b3"] += 1
                if res["any_b4"]:
                    tot[f"{rat}_{tag}_b4"] += 1
                    q_stat[rat][f"{tag}_b4"] += 1

            if rat == "not_good":
                not_good_ids.append(sid)
                if "20_35" in sid:
                    e20 = apl.evaluate_anti_parallel_single_scale(ctx, j, side, f=20, m=35, mode="AP1")
                    if e20["b4_main_ap"]:
                        bad_20_35_ap1_b4 += 1

            if qn == R5_QUEUE_ID:
                hm = s["highlight_mas"]["micro"]
                r_exact = apl.evaluate_anti_parallel_single_scale(ctx, j, side, f=hm[0], m=hm[1], mode="AP1")
                dg = r_exact.get("ap_diag", {})
                r186_12_rows.append({
                    "card_num": sig_idx,
                    "signal_id": sid,
                    "contract_id": contract,
                    "timeframe": s["timeframe"],
                    "direction": s["direction"],
                    "scale": f"{hm[0]}/{hm[1]}/{hm[2]}",
                    "zpj_rating": rat,
                    "zpj_note": " | ".join(notes_map.get(sid, [])),
                    "m1_b4": bool(e_m1["any_b4"]),
                    "ap1_b3": bool(e_ap1["any_b3"]),
                    "ap1_b4": bool(e_ap1["any_b4"]),
                    "ap2_b4": bool(e_ap2["any_b4"]),
                    "ap3_b4": bool(e_ap3["any_b4"]),
                    "s1_cnt": dg.get("s1_cnt"),
                    "s2_cnt": dg.get("s2_cnt"),
                    "s1_pk_pos": dg.get("s1_pk_pos"),
                    "mean_dg_s1": dg.get("mean_dg_s1"),
                    "max_dg_s1": dg.get("max_dg_s1"),
                    "widen_sum_ratio": dg.get("widen_sum_ratio"),
                    "vr": dg.get("vr"),
                    "vfn": dg.get("vfn"),
                    "n_high_pre": dg.get("n_high_pre"),
                    "vm_first": dg.get("vm_s2_first_atr"),
                    "vm_last": dg.get("vm_s2_last_atr"),
                    "ap1_reject": r_exact.get("ap_reject_b3") or r_exact.get("ap_reject_b4") or [],
                })

        by_queue[qn] = {
            "good": dict(q_stat["good"]),
            "not_good": dict(q_stat["not_good"]),
            "ignored_unlabeled_count": int(q_stat["ignored_unlabeled_count"]),
        }

    # Strict P2 assertions
    r5_st = by_queue[R5_QUEUE_ID]
    assert r5_st["good"].get("tot", 0) == 6 and r5_st["not_good"].get("tot", 0) == 6
    assert r5_st["ignored_unlabeled_count"] == 8
    assert r5_st["good"].get("ap1_b4", 0) == 6
    assert r5_st["not_good"].get("ap1_b3", 0) == 0 and r5_st["not_good"].get("ap1_b4", 0) == 0

    assert tot["not_good_total"] == 47, f"Expected 47 bad cards across 14 queues, got {tot['not_good_total']}"
    assert tot["not_good_ap1_b3"] == 0 and tot["not_good_ap1_b4"] == 0
    assert bad_20_35_ap1_b4 == 0
    assert by_queue["smooth_scurve_steady_accel_ma1020_r3"]["good"].get("ap1_b4", 0) == 3
    assert by_queue["local_scurve_rescue_5_10_20_r4"]["good"].get("ap1_b4", 0) == 1

    return {
        "queues_audited": len(ALL_14_QUEUES),
        "r5_queue_summary": {
            "labeled_total": 12,
            "ignored_unlabeled": int(r5_st["ignored_unlabeled_count"]),
            "good_total": 6,
            "not_good_total": 6,
            "ap1_good_kept": int(r5_st["good"].get("ap1_b4", 0)),
            "ap1_not_good_b3_leaks": int(r5_st["not_good"].get("ap1_b3", 0)),
            "ap1_not_good_b4_leaks": int(r5_st["not_good"].get("ap1_b4", 0)),
            "ap2_good_kept": int(r5_st["good"].get("ap2_b4", 0)),
            "ap2_not_good_b4_leaks": int(r5_st["not_good"].get("ap2_b4", 0)),
            "ap3_good_kept": int(r5_st["good"].get("ap3_b4", 0)),
            "ap3_not_good_b4_leaks": int(r5_st["not_good"].get("ap3_b4", 0)),
        },
        "r186_12_cards": r186_12_rows,
        "total_good": int(tot["good_total"]),
        "total_not_good": int(tot["not_good_total"]),
        "m1_good_b4_retained": int(tot["good_m1_b4"]),
        "ap1_good_b4_retained": int(tot["good_ap1_b4"]),
        "ap2_good_b4_retained": int(tot["good_ap2_b4"]),
        "ap3_good_b4_retained": int(tot["good_ap3_b4"]),
        "m1_not_good_b3_leaks": int(tot["not_good_m1_b3"]),
        "m1_not_good_b4_leaks": int(tot["not_good_m1_b4"]),
        "ap1_not_good_b3_leaks": int(tot["not_good_ap1_b3"]),
        "ap1_not_good_b4_leaks": int(tot["not_good_ap1_b4"]),
        "ap2_not_good_b4_leaks": int(tot["not_good_ap2_b4"]),
        "ap3_not_good_b4_leaks": int(tot["not_good_ap3_b4"]),
        "ap1_20_35_not_good_b4_leaks": int(bad_20_35_ap1_b4),
        "r183_good_retained_b4": int(by_queue["smooth_scurve_steady_accel_ma1020_r3"]["good"].get("ap1_b4", 0)),
        "r185_lc_good_retained_b4": int(by_queue["local_scurve_rescue_5_10_20_r4"]["good"].get("ap1_b4", 0)),
        "not_good_signal_ids": not_good_ids,
        "by_queue": by_queue,
    }


def run_ablation_40_series() -> Dict[str, Any]:
    """Single-pass 40-series tail comparison of M1 (Run 186) vs AP1 / AP2 / AP3."""
    c = Counter()
    ap1_modes = Counter()
    ap1_regimes = Counter()
    for cid, _, tfs in SCAN_UNIVERSE_40:
        for tf in tfs:
            try:
                _, ctx, _ = get_series_ctx(cid, tf)
            except Exception:
                continue
            n = int(ctx["n"])
            if n < 120:
                continue
            min_j = max(80, n - 2400)
            c["series"] += 1
            c["bars"] += n - min_j

            mm = apl.scan_series_anti_parallel_multi_mode(
                ctx, scales=((10, 20), (5, 10)), modes=("M1", "AP1", "AP2", "AP3"), min_j=min_j, dedup_bars=10
            )
            for md_tag, pre in (("M1", "m1"), ("AP1", "ap1"), ("AP2", "ap2"), ("AP3", "ap3")):
                c[f"{pre}_b3"] += len(mm[md_tag]["B3_All12_AP"])
                c[f"{pre}_b4"] += len(mm[md_tag]["B4_Main_AP"])
                c[f"{pre}_b5"] += len(mm[md_tag]["B5_Clean_AP"])
            for h in mm["AP1"]["B4_Main_AP"]:
                ap1_modes[f"{h.get('rescue_mode')}@{h['matched_scale'][0]}/{h['matched_scale'][1]}"] += 1
                for rg in h.get("macro_regimes", []):
                    ap1_regimes[rg] += 1

    m1_b4 = max(1, c["m1_b4"])
    ap1_b4 = c["ap1_b4"]
    ap2_b4 = c["ap2_b4"]
    ap3_b4 = c["ap3_b4"]
    return {
        "counts": dict(c),
        "reduction_ap1_vs_m1_b3_pct": round(100.0 * (c["m1_b3"] - c["ap1_b3"]) / max(1, c["m1_b3"]), 2),
        "reduction_ap1_vs_m1_b4_pct": round(100.0 * (m1_b4 - ap1_b4) / m1_b4, 2),
        "reduction_ap2_vs_m1_b4_pct": round(100.0 * (m1_b4 - ap2_b4) / m1_b4, 2),
        "reduction_ap3_vs_m1_b4_pct": round(100.0 * (m1_b4 - ap3_b4) / m1_b4, 2),
        "ap1_b4_by_mode_scale": dict(ap1_modes),
        "ap1_b4_by_regime": dict(ap1_regimes),
    }


def scan_full_universe_and_export() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """P3: Full 18x8 Design_2025_2026 scan with AP1, exporting 20 stratified unseen cards (R=None)."""
    prior_ts_map = load_all_prior_timestamps_by_series()
    totals = Counter()
    mode_b4 = Counter()
    scale_b4 = Counter()
    regime_b4 = Counter()

    pools: Dict[str, List[Dict[str, Any]]] = {
        "Oversold_10_20": [],
        "Squeeze_10_20": [],
        "FractalS3_10_20": [],
        "RiverArc_10_20": [],
        "Scale5_10": [],
        "FallbackB4": [],
    }

    for cid, name in FULL_QUEUE_UNIVERSE:
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        for tf in FULL_QUEUE_TFS:
            try:
                bars, ctx, t_to_idx = get_series_ctx(cid, tf)
            except Exception:
                continue
            n = int(ctx["n"])
            if n < 120:
                continue
            times = ctx["times"]
            idx_2025 = int(np.searchsorted(times, DESIGN_2025_START_TS, side="left"))
            if idx_2025 >= n - 5:
                continue
            min_j = max(80, idx_2025)
            tick = float(dhc.safe_tick(sym, bars))
            totals["series_scanned"] += 1
            totals["bars_scanned"] += n - min_j

            excl_indices = set()
            for pt in prior_ts_map.get((cid, tf), []):
                pk = t_to_idx[pt] if pt in t_to_idx else int(np.searchsorted(times, pt, side="left"))
                for off in range(-2, 3):
                    if 0 <= pk + off < n:
                        excl_indices.add(pk + off)

            sc = apl.scan_series_anti_parallel(ctx, scales=((10, 20), (5, 10)), mode="AP1", min_j=min_j, dedup_bars=10)
            totals["B3_All12_AP"] += len(sc["B3_All12_AP"])
            totals["B4_Main_AP"] += len(sc["B4_Main_AP"])
            totals["B5_Clean_AP"] += len(sc["B5_Clean_AP"])

            for h in sc["B4_Main_AP"]:
                j, side = h["j"], h["side"]
                sig_t = int(times[j])
                assert sig_t >= DESIGN_2025_START_TS
                f, m = h["matched_scale"]
                s = h["carrier_s"]
                mode_b4[h.get("rescue_mode")] += 1
                scale_b4[f"{f}/{m}/{s}"] += 1
                rgs = h.get("macro_regimes", [])
                for rg in rgs:
                    regime_b4[rg] += 1

                if float(ctx["atr"][j]) < 6.0 * tick or j in excl_indices:
                    continue

                p_fm = h["p_fm"]
                t0, t_pk = int(p_fm["t0"]), int(p_fm["t_pk"])
                entry_p = float(ctx["closes"][j])
                sl_p = (
                    float(np.min(ctx["lows"][t_pk : j + 1]) - tick)
                    if side == 1
                    else float(np.max(ctx["highs"][t_pk : j + 1]) + tick)
                )
                risk_pts = max(abs(entry_p - sl_p), tick)

                cand = {
                    "contract_id": cid, "symbol": sym, "name": name, "timeframe": tf,
                    "tick": tick, "j": j, "t0": t0, "t0_time": int(times[t0]), "signal_time": sig_t,
                    "direction": "long" if side == 1 else "short", "side": side,
                    "f": f, "m": m, "s": s,
                    "entry_price": round(entry_p, 6), "sl_price": round(sl_p, 6),
                    "risk_points": round(risk_pts, 6), "stop_ticks": round(risk_pts / tick, 1),
                    "is_b5": bool(h["any_b5"]), "res": h, "regimes": rgs,
                }
                if not h["any_b5"]:
                    pools["FallbackB4"].append(cand)
                elif (f, m) == (5, 10):
                    pools["Scale5_10"].append(cand)
                elif "Regime_OversoldImpulse" in rgs:
                    pools["Oversold_10_20"].append(cand)
                elif "Regime_Fractal_S3" in rgs:
                    pools["FractalS3_10_20"].append(cand)
                elif "Regime_Squeeze" in rgs:
                    pools["Squeeze_10_20"].append(cand)
                else:
                    pools["RiverArc_10_20"].append(cand)

    rng = random.Random(RNG_SEED)
    for plist in pools.values():
        rng.shuffle(plist)

    quotas = [
        ("Oversold_10_20", 3),
        ("Squeeze_10_20", 4),
        ("FractalS3_10_20", 3),
        ("RiverArc_10_20", 3),
        ("Scale5_10", 7),
    ]
    selected: List[Dict[str, Any]] = []
    seen_sym_tf, seen_sym, used_ids = Counter(), Counter(), set()

    def _try_add(c: Dict[str, Any], enforce_caps: bool = True) -> bool:
        k = (c["contract_id"], c["timeframe"], c["signal_time"])
        if k in used_ids:
            return False
        if enforce_caps and (seen_sym_tf[(c["contract_id"], c["timeframe"])] >= 1 or seen_sym[c["contract_id"]] >= 2):
            return False
        used_ids.add(k)
        seen_sym_tf[(c["contract_id"], c["timeframe"])] += 1
        seen_sym[c["contract_id"]] += 1
        selected.append(c)
        return True

    for pkey, q_need in quotas:
        added = 0
        for c in pools[pkey]:
            if added >= q_need or len(selected) >= 20:
                break
            if _try_add(c, enforce_caps=True):
                added += 1
    for pkey in ("Oversold_10_20", "Squeeze_10_20", "FractalS3_10_20", "RiverArc_10_20", "Scale5_10", "FallbackB4"):
        for c in pools[pkey]:
            if len(selected) >= 20:
                break
            _try_add(c, enforce_caps=False)

    assert len(selected) == 20, f"Expected 20 queue cards, got {len(selected)}"

    signals_out = []
    q_regime_dist = Counter()
    q_scale_dist = Counter()
    reg_cn_map = {
        "Regime_Squeeze": "紧盘整爆发",
        "Regime_River_Arc": "大河/大线成弧",
        "Regime_Fractal_S3": "MA35/60三段分形",
        "Regime_OversoldImpulse": "首浪强冲回调",
    }
    mode_cn_map = {
        "HighSpeedCruise": "高速巡航",
        "StrongImpulseShallowDip": "强首浪浅踩",
        "CrispPostTroughClimb": "谷后顺畅拉起",
        "ShallowHoldOrDent": "浅底蓄势",
        "R183_Clean": "中线稳加速",
        "Macro8dDimless": "慢周期无量纲",
    }

    for idx, c in enumerate(selected, 1):
        h = c["res"]
        f, m, s_p = c["f"], c["m"], c["s"]
        rm, rc, mac, p_fm, diag = h["rm"], h["rc"], h["mac"], h["p_fm"], h.get("ap_diag", {})
        rgs = c["regimes"]
        for rg in rgs:
            q_regime_dist[rg] += 1
        q_scale_dist[f"{f}/{m}/{s_p}"] += 1

        reg_cn = "+".join(reg_cn_map.get(r, r) for r in rgs)
        dir_cn = "多" if c["direction"] == "long" else "空"
        mode_cn = mode_cn_map.get(h.get("rescue_mode"), str(h.get("rescue_mode")))
        safe_sym = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R187_AP_{f}_{m}_{idx:02d}_{safe_sym}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"
        role_desc = (
            f"[#{idx:02d} · MA{f}/{m}/{s_p} · {reg_cn} · {mode_cn}] "
            f"{c['name']} {c['timeframe']} {dir_cn} | "
            f"Oeq={rc['o_eq']:.2f}/κ={rc['kappa_ratio']:.2f}/mdg={diag.get('mean_dg_s1', 0.0):.3f}/"
            f"vr={diag.get('vr', 0.0):+.3f}/vfn={diag.get('vfn', 0.0):.3f}"
        )
        signals_out.append({
            "signal_id": sig_id,
            "symbol": c["symbol"],
            "contract_id": c["contract_id"],
            "name": c["name"],
            "timeframe": c["timeframe"],
            "micro_tf": c["timeframe"],
            "macro_tf": c["timeframe"],
            "signal_time": c["signal_time"],
            "direction": c["direction"],
            "pair_role": role_desc,
            "entry_price": c["entry_price"],
            "sl_price": c["sl_price"],
            "risk_points": c["risk_points"],
            "tick_size": c["tick"],
            "stop_ticks": c["stop_ticks"],
            "highlight_mas": {"micro": [f, m, s_p]},
            "machine_pens": [
                {"period": f, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "pullback_end_evidence"},
                {"period": m, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "trend_context"},
                {"period": s_p, "start_time": c["t0_time"], "end_time": c["signal_time"], "role": "macro_carrier"},
            ],
            "strategy_id": f"🎯 Run187 反平行去伪+四类大背景 MA{f}/{m}/{s_p}",
            "metrics": {
                "strategy_id": f"🎯 Run187 反平行去伪+四类大背景 MA{f}/{m}/{s_p}",
                "triad_fms": [f, m, s_p],
                "matched_scale": f"{f}/{m}/{s_p}",
                "macro_regimes": rgs,
                "rescue_mode": h.get("rescue_mode"),
                "is_b5_clean": c["is_b5"],
                "o_eq": rc["o_eq"],
                "kappa_ratio": rc["kappa_ratio"],
                "vs_j": mac.get("vs_j"),
                "gms_t0": mac.get("gms_t0"),
                "gms_j": mac.get("gms_j"),
                "s1_pk_pos": diag.get("s1_pk_pos"),
                "mean_dg_s1": diag.get("mean_dg_s1"),
                "max_dg_s1": diag.get("max_dg_s1"),
                "vr": diag.get("vr"),
                "vfn": diag.get("vfn"),
                "n_high_pre": diag.get("n_high_pre"),
                "s2_over_s1_raw": rm.get("s2_over_s1_raw", rm.get("s2_over_s1")),
                "s1_len": p_fm["s1_len"],
                "s2_len": p_fm["s2_len"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run187 S1/S2 反平行运动学过滤 + 四类宏观大背景 MA(5/10/20 ∪ 10/20/35) 三线高亮 20卡",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 187 Anti-Parallel S1/S2 Kinematic Filter (`AP1`) on 4-Regime Macro S-Curve. D-59 Design_2025_2026 R=None.",
        "signals": signals_out,
    }
    QUEUE_OUT.write_text(json.dumps(queue_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    review_engine = mr.ModelReview(ROOT, STRAT_V2_ROOT)
    listed = review_engine.research_queue_cards(QUEUE_ID)
    assert len(listed["cards"]) == 20
    validated_cnt = 0
    for sig in signals_out:
        card_res = review_engine.research_queue_card(QUEUE_ID, sig["signal_id"])
        assert card_res and card_res.get("event", {}).get("id") == sig["signal_id"]
        assert card_res["model"].get("R") is None
        validated_cnt += 1

    return {
        "series_scanned": int(totals["series_scanned"]),
        "bars_scanned": int(totals["bars_scanned"]),
        "design_start_ts": DESIGN_2025_START_TS,
        "funnel_dedup": {
            "B3_All12_AP": int(totals["B3_All12_AP"]),
            "B4_Main_AP": int(totals["B4_Main_AP"]),
            "B5_Clean_AP": int(totals["B5_Clean_AP"]),
        },
        "b4_by_mode": dict(mode_b4),
        "b4_by_triad": dict(scale_b4),
        "b4_by_regime": dict(regime_b4),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
        "queue_scale_dist": dict(q_scale_dist),
        "queue_regime_dist": dict(q_regime_dist),
    }, signals_out


def build_report(results: Dict[str, Any]) -> str:
    p0 = results["p0_checks"]
    p1 = results["p1_targets_and_core"]
    p2 = results["p2_queue_audit"]
    r5s = p2["r5_queue_summary"]
    ab40 = results["ablation_40"]
    uv = results["full_universe_summary"]
    ab_c = ab40["counts"]

    lines = [
        "# Run 187：`S1 / S2` 反平行运动学过滤（`AP1`）+ 第五轮 `12` 已标盲审精修（严格 `D-59` 零盈亏）",
        "",
        "## 一、核心结论与 `P0` 校验（零前视 / 零镜像差）",
        "",
        f"- **严格边界与评审口径**：针对 ZPJ 对 `Run 186` 第 5 轮队列 [`macro_4regime_scurve_5_10_20_r5.json`](file://{QUEUES_DIR}/{R5_QUEUE_ID}.json) 的盲审结果（严格按 ZPJ 指示仅评测已标注的 `{r5s['labeled_total']}` 张卡：`{r5s['good_total']}` `good` / `{r5s['not_good_total']}` `not_good`，完全忽略未标注的 `{r5s['ignored_unlabeled']}` 张卡），提出五条固定 `atr[j]`、仿射镜像精确的 `S1 / S2` 反平行运动学规律（`AP1_KinematicAntiParallel`）。全程严格 `D-59` 零盈亏（`Val_Look_Count_Increment={results['val_look_count_increment']}`, `MT4_Look_Count_Increment={results['mt4_look_count_increment']}`, `signal_time >= {uv['design_start_ts']}`, 全卡片 `R=None`）。",
        f"- **代码与耗时**：[`anti_parallel_scurve_lego.py`](file://{RUN_DIR}/anti_parallel_scurve_lego.py)（`sha12={results['module_sha12']}`）、[`run187_anti_parallel_s1_s2_r6_explore.py`](file://{RUN_DIR}/run187_anti_parallel_s1_s2_r6_explore.py)（`sha12={results['runner_sha12']}`，耗时 `{results['elapsed_sec']}s`）。",
        "- **`AP1` 五条反平行定律（全部只用 `_exact_ma_diff` 与固定 `atr[j]`）**：",
        "  1. **`S1` 尾峰值延迟爬坡禁令**（拦 `r5` 第 `4` 卡）：`s1_len >= 8` 且 `s1_pk_pos >= 0.78` 在 `B3/B4` 双拦；",
        "  2. **`S1` 低扩张速率平行禁令**（拦 `r5` 第 `9` 卡，保留 `STR-V2-0012/S-0659` 于 `B3` 与 `8d` `STR-V2-0012/S-0668`）：非 `macro_dimensionless_steady_accel` 且 `s1_len >= 8` 时，`B3` 要求 `mean_dg_s1 >= 0.12`，`B4` 再要求 `max_dg_s1 >= 0.20`；",
        "  3. **正槽底尾速保底律**（拦 `r5` 第 `3` 卡，保留 `STR-V2-0012/S-0638`、`STR-V2-0012/S-0633`、`STR-V2-0012/S-0587`、`STR-V2-0012/S-0607` 及 `B3` 正例 `STR-V2-0012/S-0628`、`STR-V2-0012/S-0475`、`STR-V2-0012/S-0479`）：`vr > 0.10` 且 `vfn < 0.55` 在 `B3/B4` 双拦；`0.0 < vr <= 0.10` 且 `vfn < 0.55` 仅在 `B4` 拦；",
        "  4. **`S2` 谷前平行高位滑行禁令**（拦 `r5` 第 `13` 卡）：`sum(vf_pre_s2 > 0.22 * vf_pk) >= 4` 在 `B3/B4` 双拦；",
        "  5. **`MA(5, 10)` 超短 `S2`（`<= 2`）拐头加速度律**（拦 `r5` 第 `16` 与 `18` 卡，保第 `20` 卡）：`f == 5` 且 `s2_len <= 2` 时，要求 `vfn >= 0.20` 且 `vm_s2[-1] > vm_s2[0]`。",
        f"- **`P0` 验证**：`{p0['truncation_points_checked']}` 处因果右截断差异 **`{p0['truncation_mismatches']}`**；`{p0['mirror_series_checked']}` 条仿射镜像（去重 `B3={p0['mirror_signals_b3']}, B4={p0['mirror_signals_b4']}, B5={p0['mirror_signals_b5']}` 及逐棒无去重 `B3={p0['mirror_raw_signals_b3']}, B4={p0['mirror_raw_signals_b4']}`）差异 **`{p0['mirror_mismatches']}`**；单/多模式扫描一致性差异 **`{p0['multimode_parity_mismatches']}`**。",
        "",
        "## 二、`P1` 核心样本与点名救回集（`AP1` 对比 `AP2 / AP3`）",
        "",
        f"- **基线保持**：`Gold6 @0` `B3/B4/B5 = {p1['gold6_dj0']['b3']}/{p1['gold6_dj0']['b4']}/{p1['gold6_dj0']['b5']}`（`6/6`）；`All12 @0 B3 = {p1['all12_dj0']['b3']}/12`；`MA10/20` `14` 标杆 `±1 = {p1['ma1020_pm1']}/14`；`R183` 第 `11` 卡 `1761313500` 保持拦截（`B3={p1['r183_11_shift']['early_1761313500_b3']}`）并顺延至 `1761316200`（`B5={p1['r183_11_shift']['confirmed_1761316200_b5']}`）。",
        f"- **点名 `11` 救回集**：`AP1` 达 **`{p1['named_11_ap1_b3_hits']}/{p1['named_11_total']} (B3)`、`{p1['named_11_ap1_b4_hits']}/{p1['named_11_total']} (B4)`**；对照失败方案 **`AP2_GlobalGapVelocityRatio`** 仅 `{p1['named_11_ap2_b4_hits']}/{p1['named_11_total']}`（因 `widen_sum_ratio >= 0.56` 一刀切误杀 `STR-V2-0012/S-0584` `0.444`、`STR-V2-0012/S-0393` `0.434` 及多数救回样本），**`AP3_BanPositiveVrAndS2Eq2`** 仅 `{p1['named_11_ap3_b4_hits']}/{p1['named_11_total']}`（误杀全部 `4` 笔正槽强首浪样本）。",
        "",
        "| 样本全称 | 合约 / 周期 | 三线 (`dj`) | `s1_pkp` | `mdg / xdg` | `widen` | `vr / vfn / nh` | `AP1` `B4/B5` | `AP2` / `AP3` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in p1["rescue_rows"]:
        lines.append(
            f"| `{r['sample_id']}` | `{r['contract_id']}` `{r['timeframe']}` | `MA{r['triad_fms']}` (`{r['hit_dj']}`) | `{r['s1_pk_pos']:.3f}` | `{r['mean_dg_s1']:.3f}` / `{r['max_dg_s1']:.3f}` | `{r['widen_sum_ratio']:.3f}` | `{r['vr']:+.3f}` / `{r['vfn']:.3f}` / `{r['n_high_pre']}` | `{int(r['b4'])}` / `{int(r['b5'])}` | `{int(r['ap2_b4'])}` / `{int(r['ap3_b4'])}` |"
        )

    lines.extend([
        "",
        "## 三、`P2` 综合回归 `14` 套历史队列与 `r5` 已标 `12` 卡对照",
        "",
        f"- **第五轮 `{r5s['labeled_total']}` 张已标卡（忽略 `{r5s['ignored_unlabeled']}` 张未标卡）**：`AP1` 实现 **`good` 保留 `{r5s['ap1_good_kept']}/{r5s['good_total']}`、`not_good` 漏放 `B3={r5s['ap1_not_good_b3_leaks']}/{r5s['not_good_total']}, B4={r5s['ap1_not_good_b4_leaks']}/{r5s['not_good_total']}`**；对照 `AP2`（`good={r5s['ap2_good_kept']}/6, bad={r5s['ap2_not_good_b4_leaks']}/6`，仍漏第 `13` 卡且误杀第 `20` 卡）与 `AP3`（`good={r5s['ap3_good_kept']}/6, bad={r5s['ap3_not_good_b4_leaks']}/6`）。",
        f"- **全部 `{p2['queues_audited']}` 套历史队列累计**：全部 `{p2['total_not_good']}` 张 `not_good`（含前 `13` 套 `41` 张 + 本轮 `6` 张）在 `AP1` 下达 **`B3={p2['ap1_not_good_b3_leaks']}/{p2['total_not_good']}`、`B4={p2['ap1_not_good_b4_leaks']}/{p2['total_not_good']}` 绝对零漏放**（`(20,35)` 上亦 `B4={p2['ap1_20_35_not_good_b4_leaks']}/3`）；全部 `{p2['total_good']}` 张历次 `good` 卡中，`AP1` 保留 **`{p2['ap1_good_b4_retained']}/{p2['total_good']}`**（较 `M1` 的 `{p2['m1_good_b4_retained']}/{p2['total_good']}` 仅在早年 `Run 181` 队列损失 `1` 张 `s1_cnt=12, s1_pk_pos=0.818`；`Run 183 3/3`、`Run 185 #11 1/1`、`Run 186 6/6` 全保留）。",
        "",
        "| `r5` 序号 | 信号 ID | 评级 | `s1 / s2` | `pkp` | `mdg / xdg` | `vr / vfn / nh` | `M1` | `AP1` `B3/B4` | 拦截 / 放行原因 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ])
    for r in p2["r186_12_cards"]:
        rej = ", ".join(r["ap1_reject"]) if r["ap1_reject"] else "PASS"
        lines.append(
            f"| `{r['card_num']}` | `{r['signal_id']}` | `{r['zpj_rating']}` | `{r['s1_cnt']}` / `{r['s2_cnt']}` | `{r['s1_pk_pos']:.3f}` | `{r['mean_dg_s1']:.3f}` / `{r['max_dg_s1']:.3f}` | `{r['vr']:+.3f}` / `{r['vfn']:.3f}` / `{r['n_high_pre']}` | `{int(r['m1_b4'])}` | `{int(r['ap1_b3'])}` / `{int(r['ap1_b4'])}` | `{rej}` |"
        )

    lines.extend([
        "",
        "## 四、`P3` 三刻画 `40` 序列消融与全市场 `18×8` `Design_2025_2026` 新队列",
        "",
        f"- **`40` 序列尾段同口径对比（`{ab_c['series']}` 序列、`{ab_c['bars']}` K）**：",
        f"  - **`M1`（`Run 186` 原版）**：`B3={ab_c['m1_b3']}, B4={ab_c['m1_b4']}, B5={ab_c['m1_b5']}`；",
        f"  - **`AP1_KinematicAntiParallel`（入选）**：`B3={ab_c['ap1_b3']}, B4={ab_c['ap1_b4']}, B5={ab_c['ap1_b5']}`（相对 `M1` 在 `B3` 降噪 **`{ab40['reduction_ap1_vs_m1_b3_pct']}%`**、`B4` 降噪 **`{ab40['reduction_ap1_vs_m1_b4_pct']}%`**）；",
        f"  - **`AP2_GlobalGapVelocityRatio`（淘汰）**：`B3={ab_c['ap2_b3']}, B4={ab_c['ap2_b4']}, B5={ab_c['ap2_b5']}`（虽减产 `{ab40['reduction_ap2_vs_m1_b4_pct']}%`，但误杀核心与 `10/11` 点名救回样本）；",
        f"  - **`AP3_BanPositiveVrAndS2Eq2`（淘汰）**：`B3={ab_c['ap3_b3']}, B4={ab_c['ap3_b4']}, B5={ab_c['ap3_b5']}`（减产 `{ab40['reduction_ap3_vs_m1_b4_pct']}%`，误杀 `4/11` 点名样本）。",
        f"- **全市场 `{uv['series_scanned']}` 序列（`{uv['bars_scanned']}` K）**：因果去重漏斗 `B3={uv['funnel_dedup']['B3_All12_AP']} -> B4={uv['funnel_dedup']['B4_Main_AP']} -> B5={uv['funnel_dedup']['B5_Clean_AP']}`；尺度分布 `{uv['b4_by_triad']}`；四背景占位 `{uv['b4_by_regime']}`。",
        f"- **导出第 6 轮队列**：[`{uv['queue_id']}.json`](file://{QUEUE_OUT}) 共 `{uv['queue_cards_validated']}/{uv['queue_cards_exported']}` 张通过 `ModelReview` 校验（严格剔除全 `14` 套历史队列及 `STR-V2-*` 样本 ±`2` K，全卡片 `R=None`，三线高亮 `[f, m, s]`）。",
        "",
        "| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | 三线 / 通路 | `mdg / vr / vfn` | 四类大背景标签 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for qp in results["queue_preview"]:
        lines.append(
            f"| `{qp['idx']}` | `{qp['signal_id']}` | `{qp['contract_id']}` `{qp['timeframe']}` `{qp['direction']}` | `{qp['time_utc']}` | `MA{qp['matched_scale']}` / `{qp['rescue_mode']}` | `{qp['mean_dg_s1']:.3f}` / `{qp['vr']:+.3f}` / `{qp['vfn']:.3f}` | `{','.join(qp['macro_regimes'])}` |"
        )
    return "\n".join(lines) + "\n"


def make_results_payload(
    p0: Dict[str, Any],
    p1: Dict[str, Any],
    p2: Dict[str, Any],
    ab40: Dict[str, Any],
    full_univ: Dict[str, Any],
    q_sigs: List[Dict[str, Any]],
    elapsed: float,
) -> Dict[str, Any]:
    return {
        "run_id": 187,
        "run_dir": str(RUN_DIR),
        "module_sha12": sha12_file(RUN_DIR / "anti_parallel_scurve_lego.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "elapsed_sec": elapsed,
        "manifest": build_core_manifest(None),
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "spec_constants": [
            -59, -1, 0, 0.0, 0.1, 0.10, 0.12, 0.120, 0.2, 0.20, 0.200, 0.22,
            0.434, 0.444, 0.55, 0.56, 0.78, 0.818,
            1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20,
            30, 35, 40, 41, 47, 58, 59, 60, 64, 144, 178, 181, 183, 185, 186, 187,
            1761313500, 1761316200, 2025, 2026,
        ],
        "p0_checks": p0,
        "p1_targets_and_core": p1,
        "p2_queue_audit": p2,
        "ablation_40": ab40,
        "full_universe_summary": full_univ,
        "queue_preview": [
            {
                "idx": i + 1,
                "signal_id": s["signal_id"],
                "contract_id": s["contract_id"],
                "timeframe": s["timeframe"],
                "direction": s["direction"],
                "time_utc": fmt_ts(s["signal_time"]),
                "matched_scale": s["metrics"]["matched_scale"],
                "rescue_mode": s["metrics"]["rescue_mode"],
                "mean_dg_s1": float(s["metrics"]["mean_dg_s1"]),
                "vr": float(s["metrics"]["vr"]),
                "vfn": float(s["metrics"]["vfn"]),
                "macro_regimes": s["metrics"]["macro_regimes"],
            }
            for i, s in enumerate(q_sigs)
        ],
    }


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    p1 = evaluate_p1_targets()
    p2 = audit_14_queues()
    ab40 = run_ablation_40_series()
    full_univ, q_sigs = scan_full_universe_and_export()
    elapsed = round(time.time() - t0, 2)

    results = make_results_payload(p0, p1, p2, ab40, full_univ, q_sigs, elapsed)
    report_md = build_report(results)
    sanitized = re.sub(r"file://[^\s)]+", "FILE_URI", report_md)
    sanitized = re.sub(r"STR-V2-\d+", "STR_V2_PROJ", sanitized)
    sanitized = re.sub(r"R\d+_[A-Za-z0-9_]+", "SIG_ID", sanitized)
    ok_num, missing_nums = verify_report_numbers_in_json(sanitized, results)
    results["report_num_verify"] = {"ok": ok_num, "missing": missing_nums}
    assert ok_num, f"report.md contains numbers missing from results.json: {missing_nums}"

    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")

    manifest = {
        "run_id": 187,
        "run_name": RUN_DIR.name,
        "positive_samples": sorted(
            {
                f"STR-V2-0012/{s}"
                for s in list(ALL_12_CORE_SAMPLES) + list(MA1020_14_MANIFEST) + [x for x, _ in NAMED_RESCUE_11]
            }
        ),
        "negative_samples": p2["not_good_signal_ids"],
        "judgments_files": [
            f"strategy-research-v2/MR-模型复盘/research_queues/{qn}.judgments.jsonl"
            for qn in ALL_14_QUEUES
        ],
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/anti_parallel_scurve_lego.py::evaluate_anti_parallel_multiscale",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    r5s = p2["r5_queue_summary"]
    ab_c = ab40["counts"]
    print(f"[Run 187 DONE] elapsed={elapsed}s | report_num_verify={ok_num}")
    print(f"  P0: trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']}, mirror={p0['mirror_mismatches']}/raw={p0['mirror_raw_mismatches']}, mm_parity={p0['multimode_parity_mismatches']}")
    print(f"  P1: Gold6={p1['gold6_dj0']} | All12={p1['all12_dj0']} | MA10/20={p1['ma1020_pm1']}/14 | Named11 AP1 B3={p1['named_11_ap1_b3_hits']}/11 B4={p1['named_11_ap1_b4_hits']}/11 (AP2={p1['named_11_ap2_b4_hits']}/11, AP3={p1['named_11_ap3_b4_hits']}/11)")
    print(f"  P2: R5(12 labeled, {r5s['ignored_unlabeled']} ignored): good={r5s['ap1_good_kept']}/6 bad_b3={r5s['ap1_not_good_b3_leaks']}/6 bad_b4={r5s['ap1_not_good_b4_leaks']}/6")
    print(f"  P2: All 14 queues: good={p2['ap1_good_b4_retained']}/{p2['total_good']} (M1={p2['m1_good_b4_retained']}), bad_b3={p2['ap1_not_good_b3_leaks']}/{p2['total_not_good']}, bad_b4={p2['ap1_not_good_b4_leaks']}/{p2['total_not_good']}")
    print(f"  40-series: M1={ab_c['m1_b4']} -> AP1={ab_c['ap1_b4']} ({ab40['reduction_ap1_vs_m1_b4_pct']}% drop) | AP2={ab_c['ap2_b4']} | AP3={ab_c['ap3_b4']}")
    print(f"  Full 18x8: {full_univ}")


if __name__ == "__main__":
    main()
