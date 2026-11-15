"""Run 100: anatomy of one sample, STR-V2-0015/S-0405 (Claude, 2026-11-15).

Describes ONE sample. Not a statistic, not a backtest; no new PnL is computed here.
The only PnL-like numbers are copied from the forward shadow ledger as it stood when read.

Parts
  A  per MA pair: gap / ATR over the sample window (bulge, contraction, crossing)
  B  "carrier" timeline: how long each pair has gone without crossing, at key times
  C  geometry of the key bars ZPJ boxed (and the session-open bar before the entry)
  D  do the Run 97 K-bar recognizers (byte copy in Run 98) see those bars
  E  forward shadow-ledger records on the same instrument in the same days
"""
from __future__ import annotations

import datetime
import gzip
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[3]
RUN98 = ROOT / "e08_backtest" / "runs" / "2026-11-15_98_run97_kbar_recognizers_reverify_claude"
sys.path.insert(0, str(RUN98))
sys.dont_write_bytecode = True

from s_kbar_recognizers import (  # noqa: E402
    prepare_kbar_series,
    recognize_exit_danger_k,
    recognize_multi_entry_k,
    recognize_single_entry_k,
)

STUDY = ROOT / "strategy-research-v2" / "STR-V2-0015_行情演变研究_NiceTrend"
SAMPLE = STUDY / "系统记录" / "samples" / "S-0405.json"
OBJ = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
LEDGER = ROOT / "live_monitor" / "state" / "shadow_strategy_ledgers.json"
LIVE_POS = ROOT / "live_monitor" / "state" / "positions.json"

MAS = (3, 5, 10, 20, 35, 50, 60, 120)
PAIRS = ((3, 5), (5, 10), (10, 20), (20, 35), (35, 50), (50, 60), (60, 120))
DETECTOR_PAIRS = ((5, 10), (10, 20), (20, 35))  # run99_self_check.py SCAN_PAIRS
D = 1  # sample direction: long


def ts(x: int) -> str:
    """Bar open time; epochs are wall clock stored as UTC (Beijing time when formatted as UTC)."""
    return datetime.datetime.fromtimestamp(int(x), datetime.UTC).strftime("%m-%d %H:%M")


def sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    cs = np.cumsum(np.insert(x, 0, 0.0))
    out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def main() -> None:
    sample = json.loads(SAMPLE.read_text())
    raw = (ROOT / sample["snapshot_path"]).read_bytes()
    ref = json.loads(raw)
    if ref.get("schema") == "frozen-dataset-ref/v1":
        data = json.load(gzip.open(OBJ / f"{ref['sha256']}.json.gz"))
        data_sha = ref["sha256"]
    else:
        data, data_sha = ref, hashlib.sha256(raw).hexdigest()
    bars = sorted(data["bars"], key=lambda b: b["time"])
    t = np.array([b["time"] for b in bars], np.int64)
    o, h, l, c = (np.array([b[k] for b in bars], float) for k in ("open", "high", "low", "close"))
    ser = prepare_kbar_series(o, h, l, c)
    atr = ser["atr"]
    M = {n: sma(c, n) for n in MAS}

    def ix(epoch: int) -> int:
        i = int(np.searchsorted(t, epoch))
        assert t[i] == epoch, epoch
        return i

    def gap(p: int, q: int, i: int) -> float:
        return float((M[p][i] - M[q][i]) / atr[i - 1])

    seg_start = min(m["start_time"] for m in sample["ma_segments"])
    seg_end = max(m["end_time"] for m in sample["ma_segments"])
    i0, i1 = ix(seg_start), min(len(t) - 1, ix(seg_end))
    good_k = ix(sample["extra_entry_candles"][0]["start_time"])
    entry_k = ix(sample["entry_candles"]["start_time"])
    exit_a, exit_b = ix(sample["exit_candles"]["start_time"]), ix(sample["exit_candles"]["end_time"])

    # ---- A: per pair, first episode after the swing low: cross up -> bulge -> contraction
    anchor = (i0 - 80) + int(np.argmin(l[i0 - 80 : good_k + 1]))
    part_a = {"swing_low_anchor": {"time": ts(t[anchor]), "low": float(l[anchor])}, "pairs": {}}
    for p, q in PAIRS:
        g = {i: gap(p, q, i) for i in range(anchor, i1 + 1)}
        idxs = list(range(anchor, i1 + 1))
        cu = anchor if g[anchor] > 0 else next((i for i in idxs[1:] if g[i] > 0 >= g[i - 1]), None)
        rec = {"scanned_by_run93_detector": (p, q) in DETECTOR_PAIRS}
        if cu is None:
            rec["first_cross_up_after_swing_low"] = None
        else:
            cd = next((i for i in idxs if i > cu and g[i] <= 0), None)
            end = cd if cd is not None else i1 + 1
            run = [g[i] for i in range(cu, end)]
            peak_k, cur_max = 0, -1.0
            found_drop = False
            for k, v in enumerate(run):
                if v > cur_max:
                    cur_max, peak_k = v, k
                elif cur_max > 0.5 and v < 0.6 * cur_max:
                    found_drop = True
                    break
            rec.update({
                "first_cross_up_after_swing_low": ts(t[cu]),
                "bulge_peak_gap_atr": round(cur_max, 2),
                "bulge_peak_time": ts(t[cu + peak_k]),
                "crossed_back_at": None if cd is None else ts(t[cd]),
            })
            if cd is None and found_drop:
                tail = run[peak_k:]
                mn_k = int(np.argmin(tail))
                rec.update({
                    "contraction_trough_gap_atr": round(float(tail[mn_k]), 2),
                    "contraction_trough_time": ts(t[cu + peak_k + mn_k]),
                    "trough_over_peak": round(float(tail[mn_k] / cur_max), 2),
                    "bars_from_trough_to_good_k": int(good_k - (cu + peak_k + mn_k)),
                })
            elif cd is None:
                rec["contraction"] = "none yet (gap still widening or holding above 60% of its peak)"
        # after the good K, up to the entry K: does this pair hold without crossing
        seg = [gap(p, q, i) for i in range(good_k, entry_k + 1)]
        mn = int(np.argmin(seg))
        rec["good_k_to_entry_k"] = {
            "min_gap_atr": round(float(seg[mn]), 2),
            "min_time": ts(t[good_k + mn]),
            "bars_with_gap_at_or_below_zero": int(sum(v <= 0 for v in seg)),
            "gap_at_entry_k": round(float(seg[-1]), 2),
        }
        part_a["pairs"][f"MA{p}-MA{q}"] = rec

    # ---- B: carrier timeline (bars since the pair last had gap <= 0)
    checkpoints = {
        "11-11 night open": 1794430800,
        "11-12 day open": 1794474000,
        "11-12 last day bar": 1794495000,
        "good K (11-12 21:00)": int(t[good_k]),
        "11-13 day open": 1794560400,
        "11-13 last day bar": 1794581400,
        "entry K (11-13 21:10)": int(t[entry_k]),
        "exit box end": int(t[exit_b]),
    }
    part_b = {}
    for name, epoch in checkpoints.items():
        i = ix(epoch)
        row = {"time": ts(epoch)}
        for p, q in PAIRS:
            age = 0
            k = i
            while k > 120 and gap(p, q, k) > 0:
                age += 1
                k -= 1
            row[f"MA{p}-MA{q}"] = {"gap_atr": round(gap(p, q, i), 2), "bars_without_cross": age}
        fastest = next((f"MA{p}-MA{q}" for p, q in PAIRS if row[f"MA{p}-MA{q}"]["bars_without_cross"] >= 20), None)
        row["fastest_pair_with_20plus_bars_no_cross"] = fastest
        part_b[name] = row

    # ---- C: key bars
    def bar_geom(i: int) -> dict:
        A = float(atr[i - 1])
        rng = h[i] - l[i]
        pierced = [n for n in MAS if l[i] < M[n][i] <= max(o[i], c[i]) or (l[i] < M[n][i] and c[i] > M[n][i])]
        above = [n for n in MAS if c[i] > M[n][i]]
        return {
            "time": ts(t[i]),
            "open": o[i], "high": h[i], "low": l[i], "close": c[i],
            "atr_prev": round(A, 1),
            "body_atr": round(float((c[i] - o[i]) / A), 2),
            "range_atr": round(float(rng / A), 2),
            "open_gap_vs_prev_close_atr": round(float((o[i] - c[i - 1]) / A), 2),
            "first_bar_of_session": bool(t[i] - t[i - 1] > 600),
            "open_end_wick_share": round(float((min(o[i], c[i]) - l[i]) / rng), 2),
            "close_end_wick_share": round(float((h[i] - max(o[i], c[i])) / rng), 2),
            "low_below_ma_then_close_above": pierced,
            "close_above_ma": above,
            "ma_values": {f"MA{n}": round(float(M[n][i]), 1) for n in MAS},
            "low_minus_ma_atr": {f"MA{n}": round(float((l[i] - M[n][i]) / A), 2) for n in MAS},
            "cluster_35_50_60_width_atr": round(float((max(M[35][i], M[50][i], M[60][i]) - min(M[35][i], M[50][i], M[60][i])) / A), 2),
            "cluster_5_10_20_width_atr": round(float((max(M[5][i], M[10][i], M[20][i]) - min(M[5][i], M[10][i], M[20][i])) / A), 2),
        }

    session_open_before_entry = entry_k - 1
    part_c = {
        "good_k": bar_geom(good_k),
        "session_open_bar_before_entry": bar_geom(session_open_before_entry),
        "entry_k": bar_geom(entry_k),
        "exit_box": [bar_geom(i) for i in range(exit_a, exit_b + 1)],
    }

    # ---- D: Run 97 recognizers on those bars (baseline parameters)
    def rec(i: int) -> dict:
        r1 = recognize_single_entry_k(ser, i, D)
        r2 = recognize_multi_entry_k(ser, i, D)
        r3 = recognize_exit_danger_k(ser, i, D)
        return {
            "time": ts(t[i]),
            "single_entry_H22": {"passed": r1["passed"], "reason": r1["reason"]},
            "multi_entry_H23": {"passed": r2["passed"], "reason": r2["reason"]},
            "danger_k_H24": {
                "passed": r3["passed"], "reason": r3["reason"],
                "features": None if r3["features"] is None else {
                    k: round(float(r3["features"][k]), 3) for k in ("run", "leg_gain", "ext5", "acc5", "x_body", "below5")
                },
            },
        }

    part_d = {
        "good_k": rec(good_k),
        "session_open_bar_before_entry": rec(session_open_before_entry),
        "entry_k": rec(entry_k),
        "exit_box": [rec(i) for i in range(exit_a, exit_b + 1)],
    }

    # ---- E: forward shadow ledger, same instrument, same days (copied, not recomputed)
    led = json.loads(LEDGER.read_text())
    lo, hi = int(t[i0]) - 2 * 86400, int(t[-1]) + 86400
    part_e = {"ledger_updated_at": led["updated_at"], "window": [ts(lo), ts(hi)], "records": []}
    for strat, body in led["standalone_strategies"]["forward_since_2026_11_09"].items():
        for state in ("closed_positions", "open_positions"):
            for p in body.get(state, []):
                if p.get("symbol") != "KQ.i@SHFE.br" or not (lo <= p["entry_ts"] <= hi):
                    continue
                r = {
                    "strategy": strat, "state": state.split("_")[0], "direction": p["direction"],
                    "entry_time": p["entry_time"], "entry_price": p["entry_price"], "stop_price": p["sl_p"],
                    "risk_points": p["risk"], "exit_time": p.get("exit_source_time"), "exit_price": p.get("exit_price"),
                    "ret_r": p.get("ret_r"), "bars_held": p.get("bars_held"), "branch": p.get("branch"),
                }
                if p["macro_tf"] == "10m" and p["entry_ts"] in set(t.tolist()):
                    i = ix(p["entry_ts"])
                    A = float(atr[i - 1])
                    cl = [float(M[n][i]) for n in (35, 50, 60)]
                    r["at_entry_bar"] = {
                        "risk_atr": round(p["risk"] / A, 2),
                        "ma35_50_60": [round(x, 1) for x in cl],
                        "stop_minus_cluster_low_atr": round((p["sl_p"] - min(cl)) / A, 2),
                        "stop_minus_ma20_atr": round(float((p["sl_p"] - M[20][i]) / A), 2),
                    }
                part_e["records"].append(r)
    part_e["records"].sort(key=lambda r: r["entry_time"])
    live = json.loads(LIVE_POS.read_text())
    n_live = 0
    for p in live["closed_positions"] + live["open_positions"]:
        if "SHFE.br" in p.get("symbol", ""):
            parts = [x for x in p.get("signal_id", "").split("_") if x.isdigit() and len(x) == 10]
            if parts and lo <= int(parts[0]) <= hi:
                n_live += 1
    part_e["run48_live_positions_on_br_in_window"] = n_live

    # ---- F: which MA lines ZPJ marked as pullback-end evidence in STR-V2-0012 (annotation count only)
    f12 = next((ROOT / "strategy-research-v2").glob("STR-V2-0012_*"))
    idx12 = json.loads((f12 / "系统记录" / "samples" / "current-index.json").read_text())
    sets: dict[str, int] = {}
    n12 = n_ev = 0
    has_scanned = only_3_5 = has_3_5 = has_ge50 = 0
    for r in idx12["samples"]:
        s = json.loads((f12 / r["sample_path"]).read_text())
        if s.get("deleted"):
            continue
        n12 += 1
        ev = sorted({m["period"] for m in (s.get("ma_segments") or []) if m.get("semantic_role") == "pullback_end_evidence"})
        if not ev:
            continue
        n_ev += 1
        key = "/".join(str(x) for x in ev)
        sets[key] = sets.get(key, 0) + 1
        e_set = set(ev)
        scanned = any({a, b} <= e_set for a, b in DETECTOR_PAIRS)
        has_scanned += scanned
        has_3_5 += {3, 5} <= e_set
        only_3_5 += bool(e_set <= {3, 5})
        has_ge50 += any(x >= 50 for x in ev)
    part_f = {
        "study": "STR-V2-0012",
        "samples": n12,
        "samples_with_pullback_end_evidence_lines": n_ev,
        "evidence_contains_a_detector_pair_5_10_or_10_20_or_20_35": has_scanned,
        "evidence_contains_ma3_and_ma5": has_3_5,
        "evidence_is_only_ma3_and_or_ma5": only_3_5,
        "evidence_contains_ma50_or_slower": has_ge50,
        "top_evidence_sets": dict(sorted(sets.items(), key=lambda kv: -kv[1])[:12]),
        "caveat": "Lines ZPJ drew as evidence, not a statement of which pair forms the S. A set like 3/5/10 may mean a 5/10 S with MA3 turning.",
    }

    out = {
        "run_id": 100,
        "note": "One-sample description of STR-V2-0015/S-0405. Not a statistic, not a backtest.",
        "sample": {
            "full_id": "STR-V2-0015/S-0405",
            "sample_sha256": hashlib.sha256(SAMPLE.read_bytes()).hexdigest(),
            "revision": sample["revision"],
            "contract": sample["contract_id"], "timeframe": sample["timeframe"],
            "direction": sample["evolution_direction"], "groups": sample["research_meta"]["groups"],
            "title": sample["title"], "narrative": sample["narrative"],
            "dataset_sha256": data_sha, "bars": len(t), "last_bar": ts(t[-1]),
            "marked_window": [ts(t[i0]), ts(t[i1])],
            "good_k": ts(t[good_k]), "entry_k": ts(t[entry_k]), "exit_box": [ts(t[exit_a]), ts(t[exit_b])],
            "ma_segments": [
                {"ma": m["period"], "from": ts(m["start_time"]), "to": ts(m["end_time"]), "role": m.get("semantic_role") or m.get("annotation_role")}
                for m in sample["ma_segments"]
            ],
        },
        "recognizer_source": {
            "path": str((RUN98 / "s_kbar_recognizers.py").relative_to(ROOT)),
            "sha256": hashlib.sha256((RUN98 / "s_kbar_recognizers.py").read_bytes()).hexdigest(),
        },
        "a_pairs": part_a,
        "b_carrier_timeline": part_b,
        "c_key_bars": part_c,
        "d_recognizers": part_d,
        "e_forward_ledger": part_e,
        "f_evidence_lines_in_0012": part_f,
    }
    (OUT / "anatomy.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(part_f, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
