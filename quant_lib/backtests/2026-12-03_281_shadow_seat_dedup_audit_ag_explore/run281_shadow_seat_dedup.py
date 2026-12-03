"""Run 281: Phase 0 Step 2 — formal shadow 26-seat forward dedup & seat independence audit.

Read-only on `live_monitor/state/shadow_forward_archive.json` (`xch3` main-exit book, same as Run 276).
Zero backtest, zero tuning, zero edits to live_monitor. Val_Look=0, MT4_Look=0.
Pre-registration: PLAN.md (written before this script ran).
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = Path(__file__).resolve().parent
ARCHIVE_PATH = ROOT / "live_monitor" / "state" / "shadow_forward_archive.json"
EXCLUDED_PRECIOUS = ("SHFE.au", "SHFE.ag")
# NOTE: archive *_ts fields are Beijing wall-clock encoded as UTC epoch (verified: entry_time string vs entry_ts
# mismatch = 8h on 100% of trades). All ts arithmetic below therefore uses tz=UTC as "wall clock".
WALL = timezone.utc
CST = timezone(timedelta(hours=8))
RUN276_CUTOFF = int(datetime(2026, 12, 2, 23, 19, 13, tzinfo=WALL).timestamp())
RUN276_EXPECT = {"n": 2841, "net": 355.75, "n_uniq": 1442, "net_uniq": 85.01}
WIN_6H = 6 * 3600

FAMILIES: Dict[str, List[str]] = {
    "Run48周期对系": ["Run48_Base", "P-H05", "Run48_D6_ContFail", "F-SB1_StepBE", "P-DRL"],
    "120m齿轮": ["P-G120", "P-G120_Tiered"],
    "10m齿轮": ["P-G10m", "P-G10m_StepBE_W25", "P-G10m_Char1v2_R2", "P-G10m_Char1v1_R2"],
    "S-Trend": ["S-E2_2L3L", "S-B1_Intra", "S-B1_StepBE_W25", "U3-Wave_Tiered"],
    "多均线扇形轨道": ["M-Fan_Onset", "M-Chan_Turn"],
    "ZP微谷(LC6)": ["ZP-5m10m_LC6", "ZP-5m10m_Skip510"],
    "NR小周期池(LC6)": ["NR-P1_B3B_LC6", "NR-P1_B3B_X1d"],
    "NR中大周期池": ["NR-P3_Big_120m2d"],
    "WTA三档骨架": ["WTA-E0_ZC3T_Slope", "WTA-Onset_ZC3T_Slope"],
    "ZC510曲率": ["ZC510_All_NonCR_Wait3R", "ZC510_All_NonCR_BigA2_Wait3R"],
}
LC6_FAMILIES = {"ZP微谷(LC6)", "NR小周期池(LC6)"}
SEAT2FAM = {s: f for f, ss in FAMILIES.items() for s in ss}


# ---------------------------------------------------------------- helpers
def assign_abcd_buckets(records: List[Dict[str, Any]]) -> None:
    """Identical to Run 276 `assign_abcd_buckets` (auto_xray_abcd_v1 partition)."""
    n = len(records)
    if n == 0:
        return
    top_k = max(1, math.ceil(0.05 * n))
    order = sorted(range(n), key=lambda i: records[i]["net_2t_r"], reverse=True)
    top_set = set(order[:top_k])
    for i, rec in enumerate(records):
        r, m, h = rec["net_2t_r"], rec["mfe_r"], rec["bars_held"]
        if (r >= 4.0) or (i in top_set and r > 0.30):
            rec["bucket"] = "D_FatTail"
        elif r <= -0.80 and m < 0.50:
            rec["bucket"] = "A_InstantStop"
        elif m >= 2.50 and r <= 0.30:
            rec["bucket"] = "B_Giveback"
        elif h >= 20 and m < 1.00 and r <= 0.20:
            rec["bucket"] = "C_SlotZombie"
        else:
            rec["bucket"] = "N_Normal"


def tstat(xs: List[float]) -> float | None:
    if len(xs) < 3:
        return None
    sd = statistics.stdev(xs)
    if sd == 0:
        return None
    return statistics.mean(xs) / (sd / math.sqrt(len(xs)))


def ex_top5(xs: List[float]) -> float:
    if not xs:
        return 0.0
    k = max(1, math.ceil(0.05 * len(xs)))
    return sum(sorted(xs, reverse=True)[k:])


def r2(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def load_snapshot() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    raw_bytes = ARCHIVE_PATH.read_bytes()
    arch = json.loads(raw_bytes)
    trades: List[Dict[str, Any]] = []
    for sid, tmap in arch["xch3"].items():
        for tk, tr in tmap.items():
            if tr.get("status") != "CLOSED":
                continue
            sym = str(tr.get("symbol") or tr.get("sym") or "")
            if any(ex in sym for ex in EXCLUDED_PRECIOUS):
                continue
            tf = str(tr.get("micro_tf") or tr.get("tf") or "")
            ent_c = int(tr.get("entry_close_ts") or tr["entry_ts"])
            ex_c = tr.get("exit_close_ts") or tr.get("exit_time")
            trades.append({
                "sid": sid,
                "tk": tk,
                "symbol": sym,
                "tf": tf,
                "entry_ts": int(tr["entry_ts"]),
                "entry_close_ts": ent_c,
                "exit_close_ts": int(ex_c) if ex_c is not None else ent_c,
                "exit_bar_open_ts": int(tr.get("exit_time") or ex_c or ent_c),
                "side": int(tr["side"]),
                "bars_held": int(tr.get("bars_held") or 0),
                "mfe_r": float(tr.get("best_fav_r") or 0.0),
                "net_2t_r": float(tr.get("net_2t_r") or 0.0),
                "exit_reason": str(tr.get("exit_reason") or ""),
            })
    meta = {
        "archive_path": str(ARCHIVE_PATH.relative_to(ROOT)),
        "archive_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "archive_updated_at": arch.get("updated_at"),
        "book": "xch3",
        "seats": list(arch["xch3"].keys()),
    }
    snap = {"meta": meta, "trades": trades}
    snap_bytes = json.dumps(snap, ensure_ascii=False, sort_keys=True).encode("utf-8")
    (OUT_DIR / "input_snapshot.json").write_bytes(snap_bytes)
    meta["snapshot_sha256"] = hashlib.sha256(snap_bytes).hexdigest()
    return trades, meta


def exact_events(trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ev = defaultdict(list)
    for t in trades:
        ev[(t["symbol"], t["tf"], t["entry_ts"], t["side"])].append(t)
    out = []
    for key, lst in ev.items():
        out.append({
            "key": key,
            "symbol": key[0],
            "seats": sorted({x["sid"] for x in lst}),
            "n_seats": len(lst),
            "net_2t_r": sum(x["net_2t_r"] for x in lst) / len(lst),
            "mfe_r": sum(x["mfe_r"] for x in lst) / len(lst),
            "bars_held": int(round(sum(x["bars_held"] for x in lst) / len(lst))),
            "exit_close_ts": max(x["exit_close_ts"] for x in lst),
        })
    return out


# ---------------------------------------------------------------- analyses
def reconcile_run276(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    # Run 276 counted status=CLOSED at its cutoff, incl. intrabar exits on still-forming big-TF bars,
    # so filter on exit bar OPEN time (exit_time), not nominal bar close.
    sub = [t for t in trades if t["exit_bar_open_ts"] <= RUN276_CUTOFF]
    ev = exact_events(sub)
    got = {
        "n": len(sub),
        "net": round(sum(t["net_2t_r"] for t in sub), 2),
        "n_uniq": len(ev),
        "net_uniq": round(sum(e["net_2t_r"] for e in ev), 2),
    }
    ok = (got["n"] == RUN276_EXPECT["n"] and got["n_uniq"] == RUN276_EXPECT["n_uniq"]
          and abs(got["net"] - RUN276_EXPECT["net"]) < 0.015
          and abs(got["net_uniq"] - RUN276_EXPECT["net_uniq"]) < 0.015)
    diff = {"n": got["n"] - RUN276_EXPECT["n"], "net": round(got["net"] - RUN276_EXPECT["net"], 2),
            "n_uniq": got["n_uniq"] - RUN276_EXPECT["n_uniq"],
            "net_uniq": round(got["net_uniq"] - RUN276_EXPECT["net_uniq"], 2)}
    return {"cutoff_ts": RUN276_CUTOFF, "expected": RUN276_EXPECT, "got": got, "diff": diff, "ok": ok}


def build_index(trades: List[Dict[str, Any]]):
    """(symbol, side) -> sorted list of (entry_close_ts, sid)."""
    idx = defaultdict(list)
    for t in trades:
        idx[(t["symbol"], t["side"])].append((t["entry_close_ts"], t["sid"]))
    for k in idx:
        idx[k].sort()
    return idx


def seats_near(idx, t) -> set:
    lst = idx[(t["symbol"], t["side"])]
    lo = bisect.bisect_left(lst, (t["entry_close_ts"] - WIN_6H, ""))
    hi = bisect.bisect_right(lst, (t["entry_close_ts"] + WIN_6H, "\uffff"))
    return {sid for _, sid in lst[lo:hi]}


def chained_clusters(trades: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    by = defaultdict(list)
    for t in trades:
        by[(t["symbol"], t["side"])].append(t)
    clusters = []
    for lst in by.values():
        lst.sort(key=lambda x: x["entry_close_ts"])
        cur = [lst[0]]
        for t in lst[1:]:
            if t["entry_close_ts"] - cur[-1]["entry_close_ts"] <= WIN_6H:
                cur.append(t)
            else:
                clusters.append(cur)
                cur = [t]
        clusters.append(cur)
    return clusters


def account_metrics(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    rs = [e["net_2t_r"] for e in events]
    stops = [r for r in rs if r <= -0.8]
    by_sym = defaultdict(float)
    for e in events:
        by_sym[e["symbol"]] += e["net_2t_r"]
    sym_sorted = sorted(by_sym.items(), key=lambda kv: kv[1], reverse=True)
    ex_top2_sym = sum(v for _, v in sym_sorted[2:])
    by_week = defaultdict(lambda: [0, 0.0])
    for e in events:
        d = datetime.fromtimestamp(e["exit_close_ts"], WALL).isocalendar()
        wk = f"{d[0]}-W{d[1]:02d}"
        by_week[wk][0] += 1
        by_week[wk][1] += e["net_2t_r"]
    ev_sorted = sorted(events, key=lambda e: e["exit_close_ts"])
    cum = peak = 0.0
    peak_ts = ev_sorted[0]["exit_close_ts"] if ev_sorted else 0
    mdd = 0.0
    longest = 0.0
    for e in ev_sorted:
        cum += e["net_2t_r"]
        if cum >= peak:
            longest = max(longest, (e["exit_close_ts"] - peak_ts) / 86400.0)
            peak, peak_ts = cum, e["exit_close_ts"]
        mdd = max(mdd, peak - cum)
    if ev_sorted:
        longest = max(longest, (ev_sorted[-1]["exit_close_ts"] - peak_ts) / 86400.0)
    return {
        "n": len(rs),
        "net_2t_r": round(sum(rs), 2),
        "mean_r": r2(statistics.mean(rs)) if rs else None,
        "t": r2(tstat(rs)),
        "ex_top5_net_r": round(ex_top5(rs), 2),
        "true_stop_rate": r2(len(stops) / len(rs)) if rs else None,
        "true_stop_mean_r": r2(statistics.mean(stops)) if stops else None,
        "max_dd_r": round(mdd, 2),
        "mar_r": r2(sum(rs) / mdd) if mdd > 0 else None,
        "longest_dd_days": round(longest, 1),
        "by_symbol": {k: round(v, 2) for k, v in sym_sorted},
        "symbol_median_r": r2(statistics.median(list(by_sym.values()))) if by_sym else None,
        "n_symbols_positive": sum(1 for v in by_sym.values() if v > 0),
        "n_symbols": len(by_sym),
        "ex_top2_symbol_net_r": round(ex_top2_sym, 2),
        "by_week": {k: {"n": v[0], "net_2t_r": round(v[1], 2)} for k, v in sorted(by_week.items())},
    }


def stacking_depth(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    by = defaultdict(list)
    for t in trades:
        if t["exit_close_ts"] > t["entry_close_ts"]:
            by[(t["symbol"], t["side"])].append((t["entry_close_ts"], +1))
            by[(t["symbol"], t["side"])].append((t["exit_close_ts"], -1))
    max_depth = 0
    max_key = None
    time_ge1 = time_ge3 = time_ge5 = 0.0
    for key, evs in by.items():
        evs.sort(key=lambda x: (x[0], x[1]))
        cnt = 0
        prev = None
        for ts, d in evs:
            if prev is not None and cnt > 0:
                dt = ts - prev
                time_ge1 += dt
                if cnt >= 3:
                    time_ge3 += dt
                if cnt >= 5:
                    time_ge5 += dt
            cnt += d
            prev = ts
            if cnt > max_depth:
                max_depth, max_key = cnt, f"{key[0]} {'多' if key[1] > 0 else '空'}"
    return {
        "max_same_symbol_side_seats": max_depth,
        "max_at": max_key,
        "share_time_ge3": r2(time_ge3 / time_ge1) if time_ge1 else None,
        "share_time_ge5": r2(time_ge5 / time_ge1) if time_ge1 else None,
    }


def main() -> None:
    trades, meta = load_snapshot()
    recon = reconcile_run276(trades)
    print(f"Run276 reconcile ok={recon['ok']} got={recon['got']}")

    assign_abcd_buckets(trades)  # bucket on full 26-seat set (Run 276 definition)
    idx = build_index(trades)
    seats = [s for s in meta["seats"]]
    by_seat = defaultdict(list)
    for t in trades:
        by_seat[t["sid"]].append(t)
        near = seats_near(idx, t)
        t["near_seats"] = sorted(near - {t["sid"]})
        t["near_other_family"] = sorted({SEAT2FAM.get(s, s) for s in near} - {SEAT2FAM.get(t["sid"], t["sid"])})

    # Exact-key event account + LOO
    events_all = exact_events(trades)
    total_all = sum(e["net_2t_r"] for e in events_all)
    loo = {}
    for s in seats:
        ev_wo = exact_events([t for t in trades if t["sid"] != s])
        loo[s] = round(total_all - sum(e["net_2t_r"] for e in ev_wo), 2)

    # Pairwise overlap (6h, non-chained)
    seat_sets = {s: {(t["symbol"], t["side"], t["entry_close_ts"]) for t in by_seat[s]} for s in seats}
    overlap = {}
    for a in seats:
        row = {}
        na = len(by_seat[a])
        for b in seats:
            if a == b or na == 0:
                continue
            hit = sum(1 for t in by_seat[a] if b in t["near_seats"])
            row[b] = r2(hit / na)
        overlap[a] = row
    jacc = {}
    for i, a in enumerate(seats):
        for b in seats[i + 1:]:
            na, nb = len(by_seat[a]), len(by_seat[b])
            if na == 0 or nb == 0:
                continue
            ha = sum(1 for t in by_seat[a] if b in t["near_seats"])
            hb = sum(1 for t in by_seat[b] if a in t["near_seats"])
            inter = (ha + hb) / 2.0
            jacc[f"{a}|{b}"] = r2(inter / (na + nb - inter)) if (na + nb - inter) > 0 else None

    BUCKETS = ["A_InstantStop", "B_Giveback", "C_SlotZombie", "D_FatTail", "N_Normal"]
    seat_rows = []
    for s in seats:
        lst = by_seat[s]
        rs = [t["net_2t_r"] for t in lst]
        excl = [t for t in lst if not t["near_seats"]]
        excl_fam = [t for t in lst if not t["near_other_family"]]
        ex_rs = [t["net_2t_r"] for t in excl]
        bk = {b: {"n": 0, "net": 0.0} for b in BUCKETS}
        for t in excl:
            bk[t["bucket"]]["n"] += 1
            bk[t["bucket"]]["net"] += t["net_2t_r"]
        top_ov = sorted(((b, v) for b, v in overlap.get(s, {}).items() if v is not None), key=lambda kv: kv[1], reverse=True)[:3]
        seat_rows.append({
            "seat": s,
            "family": SEAT2FAM.get(s, "?"),
            "n": len(lst),
            "net_2t_r": round(sum(rs), 2),
            "mean_r": r2(statistics.mean(rs)) if rs else None,
            "t": r2(tstat(rs)),
            "ex_top5_net_r": round(ex_top5(rs), 2),
            "true_stop_rate": r2(sum(1 for r in rs if r <= -0.8) / len(rs)) if rs else None,
            "excl_n": len(excl),
            "excl_share": r2(len(excl) / len(lst)) if lst else None,
            "excl_net_2t_r": round(sum(ex_rs), 2),
            "excl_buckets": {b: {"n": v["n"], "net": round(v["net"], 2)} for b, v in bk.items()},
            "excl_vs_other_family_n": len(excl_fam),
            "excl_vs_other_family_net_2t_r": round(sum(t["net_2t_r"] for t in excl_fam), 2),
            "loo_delta_r": loo[s],
            "top_overlap": [{"seat": b, "share": v} for b, v in top_ov],
        })

    # Family level
    fam_rows = []
    for f, ss in FAMILIES.items():
        lst = [t for s in ss for t in by_seat[s]]
        excl_f = [t for t in lst if not t["near_other_family"]]
        cand = [r for r in seat_rows if r["family"] == f]
        rep = max(cand, key=lambda r: r["loo_delta_r"]) if cand else None
        passed = bool(rep and rep["n"] >= 30 and rep["excl_net_2t_r"] > 0 and rep["loo_delta_r"] > 0)
        fam_rows.append({
            "family": f,
            "seats": ss,
            "n_trades": len(lst),
            "excl_vs_other_family_n": len(excl_f),
            "excl_vs_other_family_net_2t_r": round(sum(t["net_2t_r"] for t in excl_f), 2),
            "representative": rep["seat"] if rep else None,
            "rep_n": rep["n"] if rep else 0,
            "rep_excl_net_2t_r": rep["excl_net_2t_r"] if rep else None,
            "rep_loo_delta_r": rep["loo_delta_r"] if rep else None,
            "passes_rule2": passed,
            "lc6_selection_bias": f in LC6_FAMILIES,
        })
    passing = sorted([r for r in fam_rows if r["passes_rule2"]], key=lambda r: r["rep_loo_delta_r"], reverse=True)
    backbone = passing[:5]
    verdict = "PASS_BACKBONES_FOUND" if len(passing) >= 3 else "FAIL_INSUFFICIENT_INDEPENDENT_BACKBONES"

    upd_wall = datetime.fromisoformat(meta["archive_updated_at"]).replace(tzinfo=WALL).timestamp()
    prov = [t for t in trades if t["exit_close_ts"] > upd_wall]
    clusters = chained_clusters(trades)
    cl_rs = [sum(t["net_2t_r"] for t in c) / len(c) for c in clusters]

    out = {
        "run": 281,
        "generated_at": datetime.now(CST).isoformat(timespec="seconds"),
        "input": meta,
        "reconcile_run276": recon,
        "provisional_closes": {"n": len(prov), "net_2t_r": round(sum(t["net_2t_r"] for t in prov), 2),
                               "note": "status=CLOSED but exit bar nominal close > archive updated_at (big-TF intrabar exit, not frozen by archive)"},
        "totals": {
            "n_trades": len(trades),
            "net_2t_r": round(sum(t["net_2t_r"] for t in trades), 2),
            "n_exact_events": len(events_all),
            "net_exact_events_r": round(total_all, 2),
            "n_6h_chained_clusters": len(clusters),
            "net_6h_chained_clusters_r": round(sum(cl_rs), 2),
            "trades_with_any_6h_overlap_share": r2(sum(1 for t in trades if t["near_seats"]) / len(trades)),
        },
        "account_exact_events": account_metrics(events_all),
        "stacking": stacking_depth(trades),
        "seats": seat_rows,
        "families": fam_rows,
        "backbone_candidates": [r["family"] + " / " + r["representative"] for r in backbone],
        "n_families_pass_rule2": len(passing),
        "verdict": verdict,
        "overlap_share_matrix": overlap,
        "jaccard_pairs": jacc,
    }
    (OUT_DIR / "run281_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(f"verdict={verdict} backbones={out['backbone_candidates']}")
    print(json.dumps(out["totals"], ensure_ascii=False))


if __name__ == "__main__":
    main()
