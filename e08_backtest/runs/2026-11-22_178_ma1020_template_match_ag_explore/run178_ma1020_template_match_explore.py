#!/usr/bin/env python3
"""
Run 178 (Explore · Strict D-59 Zero-P&L):
  Direct Curve-Template Matching of `MA10-20` Onset S-Curves Against 10 Standard Benchmark Samples.

Tests whether directly comparing normalized `(MA10, MA20)` dual-curve trajectories on `[t0, j]`
against the 10 ModeA core samples solves the 65% purity bottleneck on `lego_ma1020_pure_r1`
without ad-hoc `if/else` threshold patching, then scans the 13-instrument universe and exports
a fresh 20-card blind review queue (`lego_ma1020_template_r2.json`) with local `[t0, j]` highlighting
and closest-sample similarity badges.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore"
R176_DIR = ROOT / "e08_backtest/runs/2026-11-22_176_ma1020_lego_blocks_11samples_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"

QUEUE_ID = "lego_ma1020_template_r2"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"
TEMPLATES_OUT = RUN_DIR / "core10_templates.json"

DIST_MAX = 0.450
RNG_SEED = 2026112204
MIN_UNIVERSE_WINDOW = 1800

CORE_10_SIDS: Tuple[str, ...] = (
    "S-0584",
    "S-0622",
    "S-0628",
    "S-0623",
    "S-0476",
    "S-0388",
    "S-0060",
    "S-0393",
    "S-0654",
    "S-0659",
)

for _p in (
    ROOT,
    RUN_DIR,
    R176_DIR,
    ROOT / "research-ui",
    ROOT / "live_monitor/incubator/strategies",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import lego_ma_blocks as lmb  # noqa: E402
import run176_ma1020_lego_blocks_explore as r176  # noqa: E402
import ma1020_template_matcher as tm  # noqa: E402


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.UTC).strftime("%Y-%m-%d %H:%M")


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def instrument_root(contract_id: str) -> str:
    """Normalize contract_id (`CZCE.SA701` or `KQ.i@CZCE.SA` -> `CZCE.SA`, `mt4:XAUUSD` -> `mt4:XAUUSD`)."""
    if "@" in contract_id:
        return contract_id.split("@", 1)[1]
    base = contract_id.split(":", 1)[1] if ":" in contract_id else contract_id
    if contract_id.startswith("mt4:"):
        return f"mt4:{base}"
    # Strip trailing contract month digits e.g. CZCE.SA701 -> CZCE.SA, SHFE.sp2701 -> SHFE.sp
    return re.sub(r"\d+$", "", base)


def build_and_freeze_templates() -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """Extract the 10 ModeA benchmark trajectories from Run 176 results and freeze to core10_templates.json."""
    r176_res = json.loads((R176_DIR / "results.json").read_text(encoding="utf-8"))
    raw_templates: Dict[str, Dict[str, Any]] = {}
    meta_rows: List[Dict[str, Any]] = []

    for row in r176_res["core11_rows"]:
        sid = row["short_id"]
        if sid not in CORE_10_SIDS:
            continue
        cid = row["contract_id"]
        tf = row["timeframe"]
        side = 1 if row["direction"] == "long" else -1
        _, ctx, _ = r176.get_series_ctx(cid, tf)
        times = ctx["times"]
        target_ts = int(row["main_judgment_time"])
        j0 = int(np.argmin(np.abs(times - target_ts)))
        j = j0 + int(row["best_dj"])
        t0 = j - int(row["tot_len"])
        j_ts = int(times[j])
        t0_ts = int(times[t0])

        curve = tm.extract_dual_ma_curve(ctx, t0, j, side, f=10, m=20, n_pts=16)
        assert curve is not None, f"Failed extracting curve for {sid}"
        ser = tm.serialize_curve(curve)
        ser.update({
            "sample_id": f"STR-V2-0012/{sid}",
            "short_id": sid,
            "contract_id": cid,
            "instrument_root": instrument_root(cid),
            "timeframe": tf,
            "direction": row["direction"],
            "main_judgment_time": target_ts,
            "t0_ts": t0_ts,
            "j_ts": j_ts,
            "j_utc": fmt_ts(j_ts),
        })
        raw_templates[sid] = ser
        meta_rows.append({
            "short_id": sid,
            "sample_id": f"STR-V2-0012/{sid}",
            "contract_id": cid,
            "instrument_root": instrument_root(cid),
            "timeframe": tf,
            "direction": row["direction"],
            "j_ts": j_ts,
            "j_utc": fmt_ts(j_ts),
            "t0_ts": t0_ts,
            "seg_len": curve["seg_len"],
            "s1": curve["s1"],
            "s2": curve["s2"],
            "pk_g": curve["pk_g"],
            "aspect": curve["aspect"],
            "v_m_dd": curve["v_m_dd"],
        })

    assert len(raw_templates) == 10, f"Expected 10 templates, got {len(raw_templates)}"
    payload = {
        "source_run": "Run 176 core11_rows (excluding S-0005 ModeB)",
        "n_pts": 16,
        "dist_weights": {comp_k: w for _, comp_k, w in tm.DIST_WEIGHTS},
        "templates": raw_templates,
    }
    TEMPLATES_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    loaded = tm.load_templates_file(TEMPLATES_OUT)
    return loaded, meta_rows


def run_p0_checks(templates: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """P0: Causal truncation invariance (30 points) + affine mirror symmetry (5 series)."""
    test_pairs = [
        ("tianqin:KQ.i@GFEX.lc", "60m"),
        ("tianqin:KQ.i@CZCE.OI", "30m"),
        ("tianqin:KQ.i@CFFEX.IM", "60m"),
        ("mt4:XAUUSD", "240m"),
        ("mt4:USDCNH", "60m"),
    ]
    trunc_checks = 0
    trunc_mismatches = 0
    trunc_max_dist_diff = 0.0
    mirror_signals = 0
    mirror_mismatches = 0
    mirror_max_dist_diff = 0.0

    for cid, tf in test_pairs:
        _, ctx, _ = r176.get_series_ctx(cid, tf)
        n = ctx["n"]
        full_scan = tm.scan_series_template_matched(
            ctx, templates, dist_max=DIST_MAX, dedup_by_tpk=False, include_b234=True
        )
        full_b1 = {(h["j"], h["side"]): h["match"]["min_dist_raw"] for h in full_scan["TemplateMatched_B1"]}
        full_b123 = {(h["j"], h["side"]) for h in full_scan["TemplateMatched_B123"]}

        step = max(50, (n - 120) // 7)
        for cut in range(100, n - 10, step)[:6]:
            sub_ctx = lmb.precompute_ma_context(
                ctx["opens"][:cut],
                ctx["highs"][:cut],
                ctx["lows"][:cut],
                ctx["closes"][:cut],
                ctx["times"][:cut],
                r176.TF_SECONDS.get(tf, 3600),
            )
            sub_scan = tm.scan_series_template_matched(
                sub_ctx, templates, dist_max=DIST_MAX, dedup_by_tpk=False, include_b234=False
            )
            sub_b1 = {(h["j"], h["side"]): h["match"]["min_dist_raw"] for h in sub_scan["TemplateMatched_B1"]}
            exp_b1 = {k: v for k, v in full_b1.items() if k[0] < cut}
            trunc_checks += 1
            if set(sub_b1.keys()) != set(exp_b1.keys()):
                trunc_mismatches += 1
            else:
                for k in sub_b1:
                    trunc_max_dist_diff = max(trunc_max_dist_diff, abs(sub_b1[k] - exp_b1[k]))

        k_const = float(np.max(ctx["highs"]) + np.min(ctx["lows"]) + 100.0)
        m_ctx = lmb.precompute_ma_context(
            k_const - ctx["opens"],
            k_const - ctx["lows"],
            k_const - ctx["highs"],
            k_const - ctx["closes"],
            ctx["times"],
            r176.TF_SECONDS.get(tf, 3600),
        )
        m_scan = tm.scan_series_template_matched(
            m_ctx, templates, dist_max=DIST_MAX, dedup_by_tpk=False, include_b234=True
        )
        m_b1 = {(h["j"], -h["side"]): h["match"]["min_dist_raw"] for h in m_scan["TemplateMatched_B1"]}
        m_b123 = {(h["j"], -h["side"]) for h in m_scan["TemplateMatched_B123"]}
        mirror_signals += len(full_b1)
        if set(m_b1.keys()) != set(full_b1.keys()) or m_b123 != full_b123:
            mirror_mismatches += abs(len(set(m_b1.keys()) ^ set(full_b1.keys()))) + abs(len(m_b123 ^ full_b123))
        else:
            for k in m_b1:
                mirror_max_dist_diff = max(mirror_max_dist_diff, abs(m_b1[k] - full_b1[k]))

    assert trunc_mismatches == 0 and trunc_max_dist_diff < 1e-9, f"Truncation fail: {trunc_mismatches}, {trunc_max_dist_diff}"
    assert mirror_mismatches == 0 and mirror_max_dist_diff < 1e-9, f"Mirror fail: {mirror_mismatches}, {mirror_max_dist_diff}"
    return {
        "truncation_points_checked": trunc_checks,
        "truncation_mismatches": trunc_mismatches,
        "truncation_max_dist_diff": round(trunc_max_dist_diff, 12),
        "mirror_series_checked": len(test_pairs),
        "mirror_signals_verified": mirror_signals,
        "mirror_mismatches": mirror_mismatches,
        "mirror_max_dist_diff": round(mirror_max_dist_diff, 12),
    }


def evaluate_loo_templates(templates: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Leave-One-Out nearest-neighbor distance among the 10 standard templates."""
    rows: List[Dict[str, Any]] = []
    for sid in CORE_10_SIDS:
        others = {k: v for k, v in templates.items() if k != sid}
        m = tm.match_templates(templates[sid], others)
        rows.append({
            "short_id": sid,
            "sample_id": f"STR-V2-0012/{sid}",
            "nearest_id": m["best_template_id"],
            "nearest_dist": m["min_dist"],
            "nearest_sim_pct": m["sim_pct"],
            "second_id": m["second_template_id"],
            "second_dist": m["second_dist"],
            "pass_dist_045": bool(m["min_dist_raw"] <= DIST_MAX),
        })
    return rows


def evaluate_blind_r1_queue(templates: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Full blind evaluation on `lego_ma1020_pure_r1` (all 20 cards + unseen 18 excluding exact hits)."""
    qpath = QUEUES_DIR / "lego_ma1020_pure_r1.json"
    jpath = QUEUES_DIR / "lego_ma1020_pure_r1.judgments.jsonl"
    q = json.loads(qpath.read_text(encoding="utf-8"))
    judgs: Dict[str, Tuple[str, str]] = {}
    notes_acc: Dict[str, List[str]] = {}
    for line in jpath.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        ck = row["card_id"]
        if row.get("note"):
            notes_acc.setdefault(ck, []).append(str(row["note"]).replace("\n", " | "))
        if row.get("entry_rating"):
            judgs[ck] = (row["entry_rating"], " / ".join(notes_acc.get(ck, [])))
    # Take latest non-empty note saved for each card
    for ck in judgs:
        judgs[ck] = (judgs[ck][0], notes_acc[ck][-1] if notes_acc.get(ck) else "")

    ranked_rows: List[Dict[str, Any]] = []
    for idx_c, sg in enumerate(q["signals"], 1):
        cid_q = sg["signal_id"]
        verdict, note = judgs.get(cid_q, ("unjudged", ""))
        _, ctx, tmap = r176.get_series_ctx(sg["contract_id"], sg["timeframe"])
        mp = sg["machine_pens"][0]
        t0 = tmap[int(mp["start_time"])]
        j = tmap[int(mp["end_time"])]
        side = 1 if sg["direction"] == "long" else -1

        curve = tm.extract_dual_ma_curve(ctx, t0, j, side, f=10, m=20)
        assert curve is not None
        match = tm.match_templates(curve, templates)
        exact_hit = bool(match["min_dist_raw"] < 1e-6)
        ranked_rows.append({
            "card_idx": idx_c,
            "signal_id": cid_q,
            "name": sg["name"],
            "timeframe": sg["timeframe"],
            "direction": sg["direction"],
            "verdict": verdict,
            "min_dist": match["min_dist"],
            "min_dist_raw": round(match["min_dist_raw"], 6),
            "sim_pct": match["sim_pct"],
            "best_template_id": match["best_template_id"],
            "second_template_id": match["second_template_id"],
            "second_dist": match["second_dist"],
            "components": match["components"],
            "s1": curve["s1"],
            "s2": curve["s2"],
            "seg_len": curve["seg_len"],
            "aspect": curve["aspect"],
            "v_m_dd": curve["v_m_dd"],
            "pass_dist_045": bool(match["min_dist_raw"] <= DIST_MAX + 1e-12),
            "is_exact_template_hit": exact_hit,
            "note": note,
        })

    ranked_rows.sort(key=lambda r: (r["min_dist_raw"], r["card_idx"]))
    for rank_i, r in enumerate(ranked_rows, 1):
        r["rank"] = rank_i

    def summarize(subset: List[Dict[str, Any]]) -> Dict[str, Any]:
        tot = len(subset)
        good_tot = sum(1 for r in subset if r["verdict"] == "good")
        bad_tot = sum(1 for r in subset if r["verdict"] == "not_good")
        passed = [r for r in subset if r["pass_dist_045"]]
        good_pass = sum(1 for r in passed if r["verdict"] == "good")
        bad_pass = sum(1 for r in passed if r["verdict"] == "not_good")
        purity_before = round(100.0 * good_tot / max(tot, 1), 1)
        purity_after = round(100.0 * good_pass / max(len(passed), 1), 1)
        return {
            "total": tot,
            "good_total": good_tot,
            "not_good_total": bad_tot,
            "purity_before_pct": purity_before,
            "passed_total": len(passed),
            "good_kept": good_pass,
            "not_good_leaked": bad_pass,
            "not_good_blocked": bad_tot - bad_pass,
            "purity_after_pct": purity_after,
            "purity_gain_pp": round(purity_after - purity_before, 1),
        }

    unseen = [r for r in ranked_rows if not r["is_exact_template_hit"]]
    return {
        "queue_id": "lego_ma1020_pure_r1",
        "dist_max": DIST_MAX,
        "all_20": summarize(ranked_rows),
        "unseen_18": summarize(unseen),
        "ranked_cards": ranked_rows,
    }


def evaluate_queue_regression(qname: str, templates: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Regression check on D1 / R175 queues under template matcher (`B1+Tpl` & `B123+Tpl`)."""
    q = json.loads((QUEUES_DIR / f"{qname}.json").read_text(encoding="utf-8"))
    jpath = QUEUES_DIR / f"{qname}.judgments.jsonl"
    judgs: Dict[str, str] = {}
    if jpath.exists():
        for line in jpath.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            ck = row.get("card_id") or row.get("signal_id")
            v = row.get("entry_rating") or row.get("verdict")
            if v:
                judgs[ck] = v

    counts = {
        "good": {"total": 0, "pass_b1_tpl": 0, "pass_b123_tpl": 0},
        "not_good": {"total": 0, "pass_b1_tpl": 0, "pass_b123_tpl": 0},
        "unjudged": {"total": 0, "pass_b1_tpl": 0, "pass_b123_tpl": 0},
    }
    for s in q.get("signals", []):
        v = judgs.get(s["signal_id"], "unjudged")
        if v not in counts:
            v = "unjudged"
        counts[v]["total"] += 1
        _, ctx, tmap = r176.get_series_ctx(s["contract_id"], s["timeframe"])
        j = tmap[int(s["signal_time"])]
        side = 1 if s["direction"] == "long" else -1
        u, f, m, sl = r176.map_triad_to_scale(s.get("highlight_mas", [10, 20, 35]))
        ev = tm.evaluate_template_match_at(
            ctx, j, side, templates, dist_max=DIST_MAX, f=f, m=m, u=u, s=sl, include_b234=True
        )
        if ev["pass_template"]:
            counts[v]["pass_b1_tpl"] += 1
        if ev["pass_b123_template"]:
            counts[v]["pass_b123_tpl"] += 1
    return {"queue_id": qname, "counts": counts}


def scan_universe_and_export_queue(
    templates: Dict[str, Dict[str, Any]],
    tpl_meta: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Scan 13-instrument universe, report B1+Tpl / B123+Tpl counts, export 20 unseen cards."""
    existing_keys = set()
    for qf in ("d1_diff_breathing_r1.json", "duckhead_geo_v2_r1.json", "lego_ma102035_r1.json", "lego_ma1020_pure_r1.json", "atomic_single_and_pair_r1.json"):
        qp = QUEUES_DIR / qf
        if qp.exists():
            qd = json.loads(qp.read_text(encoding="utf-8"))
            for s in qd.get("signals", []):
                existing_keys.add((s["contract_id"], s["timeframe"], int(s["signal_time"])))

    # ±5 bar exclusion windows around the 10 core benchmark templates (matched by instrument root & timeframe)
    tpl_excl_windows: List[Tuple[str, str, int, int]] = []
    for row in tpl_meta:
        tf = row["timeframe"]
        tf_sec = r176.TF_SECONDS.get(tf, 3600)
        j_ts = int(row["j_ts"])
        tpl_excl_windows.append((row["instrument_root"], tf, j_ts - 5 * tf_sec, j_ts + 5 * tf_sec))

    def near_core_template(cid: str, tf: str, sig_ts: int) -> bool:
        root = instrument_root(cid)
        for t_root, t_tf, lo_ts, hi_ts in tpl_excl_windows:
            if t_root == root and t_tf == tf and lo_ts <= sig_ts <= hi_ts:
                return True
        return False

    totals_900 = Counter()
    totals_1800 = Counter()
    by_sym_1800: List[Dict[str, Any]] = []
    pool_unseen: List[Dict[str, Any]] = []

    for cid, name, tfs in r176.SCAN_UNIVERSE:
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        sym_b1_all = 0
        sym_b1_tpl = 0
        sym_b123_tpl = 0
        sym_unseen = 0

        for tf in tfs:
            try:
                bars, ctx, _ = r176.get_series_ctx(cid, tf)
            except Exception:
                continue
            n = ctx["n"]
            if n < 120:
                continue
            tick = float(dhc.safe_tick(sym, bars))
            min_j_900 = max(80, n - 900)
            min_j_1800 = max(80, n - MIN_UNIVERSE_WINDOW)
            totals_900["series_scanned"] += 1
            totals_900["bars_scanned"] += max(0, n - min_j_900)
            totals_1800["series_scanned"] += 1
            totals_1800["bars_scanned"] += max(0, n - min_j_1800)

            res = tm.scan_series_template_matched(
                ctx, templates, dist_max=DIST_MAX, f=10, m=20, u=5, s=35, dedup_by_tpk=True, include_b234=True
            )
            for k in ("B1_ModeA_All", "TemplateMatched_B1", "TemplateMatched_B123"):
                for h in res[k]:
                    if h["j"] >= min_j_900:
                        totals_900[k] += 1
                        if float(ctx["atr"][h["j"]]) >= 6.0 * tick:
                            totals_900[f"{k}_6t"] += 1
                    if h["j"] >= min_j_1800:
                        totals_1800[k] += 1
                        if float(ctx["atr"][h["j"]]) >= 6.0 * tick:
                            totals_1800[f"{k}_6t"] += 1

            for h in res["B1_ModeA_All"]:
                if h["j"] >= min_j_1800 and float(ctx["atr"][h["j"]]) >= 6.0 * tick:
                    sym_b1_all += 1
            for h in res["TemplateMatched_B1"]:
                if h["j"] >= min_j_1800 and float(ctx["atr"][h["j"]]) >= 6.0 * tick:
                    sym_b1_tpl += 1

            for h in res["TemplateMatched_B123"]:
                j = h["j"]
                if j < min_j_1800 or float(ctx["atr"][j]) < 6.0 * tick:
                    continue
                sym_b123_tpl += 1
                sig_t = int(ctx["times"][j])
                if (cid, tf, sig_t) in existing_keys or near_core_template(cid, tf, sig_t):
                    continue
                sym_unseen += 1

                side = int(h["side"])
                b1 = h["b1"]
                b2 = h["b2"]
                b3 = h["b3"]
                b4 = h["b4"]
                t_pk = int(b1["t_pk"])
                t0 = int(b1["t0"])
                t0_ts = int(ctx["times"][t0])
                entry_p = float(ctx["closes"][j])
                if side == 1:
                    sl_p = float(np.min(ctx["lows"][t_pk : j + 1])) - tick
                    risk_pts = max(entry_p - sl_p, tick)
                else:
                    sl_p = float(np.max(ctx["highs"][t_pk : j + 1])) + tick
                    risk_pts = max(sl_p - entry_p, tick)

                pool_unseen.append({
                    "contract_id": cid,
                    "symbol": sym,
                    "name": name,
                    "timeframe": tf,
                    "tick": tick,
                    "j": j,
                    "t0": t0,
                    "t0_time": t0_ts,
                    "signal_time": sig_t,
                    "direction": "long" if side == 1 else "short",
                    "side": side,
                    "entry_price": round(entry_p, 6),
                    "sl_price": round(sl_p, 6),
                    "risk_points": round(risk_pts, 6),
                    "stop_ticks": round(risk_pts / tick, 1),
                    "b1": b1,
                    "b2": b2,
                    "b3": b3,
                    "b4": b4,
                    "curve": h["curve"],
                    "match": h["match"],
                })

        by_sym_1800.append({
            "contract_id": cid,
            "name": name,
            "b1_modeA_6t": sym_b1_all,
            "b1_tpl_6t": sym_b1_tpl,
            "b123_tpl_6t": sym_b123_tpl,
            "unseen_b123_tpl": sym_unseen,
        })

    # Stratified pick of 20 fresh unseen cards: <= 2 per contract_id, prefer <= 1 per (cid, tf), balance long/short
    rng = random.Random(RNG_SEED)
    candidates = list(pool_unseen)
    rng.shuffle(candidates)

    selected: List[Dict[str, Any]] = []
    used_ids = set()
    cnt_sym = Counter()
    cnt_sym_tf = Counter()
    cnt_dir = Counter()

    def try_add_pass(max_per_sym: int, max_per_sym_tf: int, balance_dir: bool) -> None:
        for c in candidates:
            if len(selected) >= 20:
                break
            key = (c["contract_id"], c["timeframe"], c["signal_time"])
            if key in used_ids:
                continue
            if cnt_sym[c["contract_id"]] >= max_per_sym:
                continue
            if cnt_sym_tf[(c["contract_id"], c["timeframe"])] >= max_per_sym_tf:
                continue
            if balance_dir and cnt_dir[c["direction"]] >= 10:
                continue
            used_ids.add(key)
            cnt_sym[c["contract_id"]] += 1
            cnt_sym_tf[(c["contract_id"], c["timeframe"])] += 1
            cnt_dir[c["direction"]] += 1
            selected.append(c)

    try_add_pass(1, 1, True)
    try_add_pass(2, 1, True)
    try_add_pass(2, 1, False)
    try_add_pass(2, 2, True)
    try_add_pass(2, 2, False)

    assert len(selected) == 20, f"Expected 20 selected cards, got {len(selected)} from pool {len(pool_unseen)}"

    signals_out: List[Dict[str, Any]] = []
    for idx, c in enumerate(selected, 1):
        b1, b2, b3, b4 = c["b1"], c["b2"], c["b3"], c["b4"]
        match = c["match"]
        curve = c["curve"]
        dir_cn = "多" if c["direction"] == "long" else "空"
        sym_clean = c["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R178_TPL10_{idx:02d}_{sym_clean}_{c['timeframe']}_{c['signal_time']}_{c['direction']}"
        best_tpl = match["best_template_id"]

        role_desc = (
            f"[#{idx:02d} · 🎯 最像 STR-V2-0012/{best_tpl} (Dist={match['min_dist']:.3f} / 相似度{match['sim_pct']:.1f}%) · "
            f"仅高亮 MA10-20 局部段 ({fmt_ts(c['t0_time'])} -> {fmt_ts(c['signal_time'])})] "
            f"{c['name']} {c['timeframe']} {dir_cn} "
            f"(S1扩{b1['s1_len']}K峰{b1['pk_g_fm']:.2f}A -> "
            f"S2弯{b1['s2_len']}K谷{b1['min_g_fm_s2']:.2f}A [v10谷{b1['min_vf_s2']:+.2f}->拐{b1['vf_j']:+.2f}, v20稳{b1['vm_j']:+.2f}])"
        )

        machine_pens = [
            {
                "period": 10,
                "start_time": int(c["t0_time"]),
                "end_time": int(c["signal_time"]),
                "role": "pullback_end_evidence",
            },
            {
                "period": 20,
                "start_time": int(c["t0_time"]),
                "end_time": int(c["signal_time"]),
                "role": "trend_context",
            },
        ]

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
            "highlight_mas": {"micro": [10, 20]},
            "machine_pens": machine_pens,
            "strategy_id": f"🎯 MA10-20 模板直比 (最像 {best_tpl} · {match['sim_pct']:.1f}%)",
            "metrics": {
                "strategy_id": f"🎯 MA10-20 模板直比 (最像 {best_tpl} · {match['sim_pct']:.1f}%)",
                "blocks_passed": "Block1(ModeA)+Block2+Block3+TemplateMatch10(dist<=0.450)",
                "best_template_id": best_tpl,
                "min_dist": match["min_dist"],
                "sim_pct": match["sim_pct"],
                "second_template_id": match["second_template_id"],
                "second_dist": match["second_dist"],
                "dist_components": match["components"],
                "aspect_ratio": curve["aspect"],
                "v_m_dd": curve["v_m_dd"],
                "macro_tier": b4["tier"],
                "t0_time": int(c["t0_time"]),
                "lead_bars_5_vs_10": b3["lead_bars_u_vs_f"],
                "s1_len": b1["s1_len"],
                "s2_len": b1["s2_len"],
                "tot_len": b1["tot_len"],
                "pk_g10_20": b1["pk_g_fm"],
                "min_g10_20_s2": b1["min_g_fm_s2"],
                "min_v10_s2": b1["min_vf_s2"],
                "min_v20_s2": b1["min_vm_s2"],
                "g20_35_t0": b2["g_ms_t0"],
                "g20_35_j": b2["g_ms_j"],
                "R": None,
            },
            "positions": [],
        })

    queue_payload = {
        "queue_id": QUEUE_ID,
        "title": "Run178 MA10-20 10标杆曲线模板直比 (Dist<=0.450 · 局部高亮) 20卡全新盲审",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": "Run 178 Pure MA10-20 Direct Curve-Template Matching vs 10 Benchmark Samples (dist <= 0.450). Local [t0, j] MA10-20 highlights; zero template/prior-queue overlap.",
        "signals": signals_out,
    }
    QUEUE_OUT.write_text(json.dumps(queue_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Validate every single card via ModelReview
    review_engine = mr.ModelReview(ROOT, STRAT_V2_ROOT)
    listed = review_engine.research_queue_cards(QUEUE_ID)
    assert len(listed["cards"]) == len(signals_out)
    validated_cnt = 0
    for sig in signals_out:
        card_res = review_engine.research_queue_card(QUEUE_ID, sig["signal_id"])
        assert card_res and card_res.get("event", {}).get("id") == sig["signal_id"]
        assert card_res["model"].get("R") is None
        assert len(card_res["event"].get("machine_pens", [])) == 2
        validated_cnt += 1

    univ_summary = {
        "window_900": dict(totals_900),
        "window_1800": dict(totals_1800),
        "b1_to_tpl_reduction_pct_900": round(
            100.0 * (1.0 - totals_900["TemplateMatched_B1_6t"] / max(1, totals_900["B1_ModeA_All_6t"])), 1
        ),
        "b1_to_b123_tpl_reduction_pct_900": round(
            100.0 * (1.0 - totals_900["TemplateMatched_B123_6t"] / max(1, totals_900["B1_ModeA_All_6t"])), 1
        ),
        "b1_to_b123_tpl_reduction_pct_1800": round(
            100.0 * (1.0 - totals_1800["TemplateMatched_B123_6t"] / max(1, totals_1800["B1_ModeA_All_6t"])), 1
        ),
        "by_symbol_1800": by_sym_1800,
        "unseen_pool_count": len(pool_unseen),
        "queue_id": QUEUE_ID,
        "queue_cards_exported": len(signals_out),
        "queue_cards_validated": validated_cnt,
        "queue_long_cnt": sum(1 for c in selected if c["direction"] == "long"),
        "queue_short_cnt": sum(1 for c in selected if c["direction"] == "short"),
        "queue_symbol_cnt": len({c["contract_id"] for c in selected}),
    }
    return univ_summary, signals_out


def main() -> None:
    t_start = time.time()
    templates, tpl_meta = build_and_freeze_templates()
    p0 = run_p0_checks(templates)
    loo_rows = evaluate_loo_templates(templates)
    blind_r1 = evaluate_blind_r1_queue(templates)
    d1_reg = evaluate_queue_regression("d1_diff_breathing_r1", templates)
    r175_reg = evaluate_queue_regression("duckhead_geo_v2_r1", templates)
    univ_summary, queue_signals = scan_universe_and_export_queue(templates, tpl_meta)
    elapsed = round(time.time() - t_start, 2)

    results = {
        "run_id": 178,
        "run_dir": str(RUN_DIR),
        "matcher_module_sha12": sha12_file(RUN_DIR / "ma1020_template_matcher.py"),
        "runner_sha12": sha12_file(Path(__file__)),
        "templates_sha12": sha12_file(TEMPLATES_OUT),
        "elapsed_sec": elapsed,
        "dist_max": DIST_MAX,
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "p0_checks": p0,
        "templates_meta": tpl_meta,
        "loo_rows": loo_rows,
        "blind_r1_eval": blind_r1,
        "d1_regression": d1_reg,
        "r175_regression": r175_reg,
        "universe_summary": univ_summary,
        "queue_preview": [
            {
                "idx": i + 1,
                "signal_id": s["signal_id"],
                "contract_id": s["contract_id"],
                "name": s["name"],
                "timeframe": s["timeframe"],
                "direction": s["direction"],
                "time_utc": fmt_ts(s["signal_time"]),
                "best_template_id": s["metrics"]["best_template_id"],
                "min_dist": s["metrics"]["min_dist"],
                "sim_pct": s["metrics"]["sim_pct"],
                "s1_len": s["metrics"]["s1_len"],
                "s2_len": s["metrics"]["s2_len"],
                "tot_len": s["metrics"]["tot_len"],
                "pk_g10_20": s["metrics"]["pk_g10_20"],
                "min_g10_20_s2": s["metrics"]["min_g10_20_s2"],
            }
            for i, s in enumerate(queue_signals)
        ],
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "run_id": 178,
        "run_name": "2026-11-22_178_ma1020_template_match_ag_explore",
        "positive_samples": [f"STR-V2-0012/{sid}" for sid in CORE_10_SIDS] + [
            r["signal_id"] for r in blind_r1["ranked_cards"] if r["verdict"] == "good"
        ],
        "negative_samples": [
            r["signal_id"] for r in blind_r1["ranked_cards"] if r["verdict"] == "not_good"
        ],
        "judgments_files": [
            "strategy-research-v2/MR-模型复盘/research_queues/lego_ma1020_pure_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/d1_diff_breathing_r1.judgments.jsonl",
            "strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.judgments.jsonl",
        ],
        "formula_entry": "e08_backtest/runs/2026-11-22_178_ma1020_template_match_ag_explore/ma1020_template_matcher.py::evaluate_template_match_at",
        "review_queues": [f"strategy-research-v2/MR-模型复盘/research_queues/{QUEUE_ID}.json"],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    a20 = blind_r1["all_20"]
    u18 = blind_r1["unseen_18"]
    print(f"[Run 178 DONE] elapsed={elapsed}s")
    print(f"  P0 trunc={p0['truncation_mismatches']}/{p0['truncation_points_checked']} max_diff={p0['truncation_max_dist_diff']}, mirror={p0['mirror_mismatches']}/{p0['mirror_signals_verified']} max_diff={p0['mirror_max_dist_diff']}")
    print(f"  Blind R1 all20: {a20['good_total']}/{a20['total']} ({a20['purity_before_pct']}%) -> {a20['good_kept']}/{a20['passed_total']} ({a20['purity_after_pct']}%) [blocked {a20['not_good_blocked']}/7 bad]")
    print(f"  Blind R1 unseen18: {u18['good_total']}/{u18['total']} ({u18['purity_before_pct']}%) -> {u18['good_kept']}/{u18['passed_total']} ({u18['purity_after_pct']}%)")
    print(f"  D1 bad leaked: {d1_reg['counts']['not_good']['pass_b1_tpl']}/{d1_reg['counts']['not_good']['total']} | R175 bad leaked: {r175_reg['counts']['not_good']['pass_b1_tpl']}/{r175_reg['counts']['not_good']['total']} | R175 unjudged leaked: {r175_reg['counts']['unjudged']['pass_b1_tpl']}/{r175_reg['counts']['unjudged']['total']}")
    print(f"  Queue exported: {univ_summary['queue_cards_exported']}/20 validated={univ_summary['queue_cards_validated']} across {univ_summary['queue_symbol_cnt']} syms (L={univ_summary['queue_long_cnt']}, S={univ_summary['queue_short_cnt']}) from pool={univ_summary['unseen_pool_count']}")


if __name__ == "__main__":
    main()
