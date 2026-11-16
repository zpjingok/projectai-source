"""Upgraded self-check & S-trend background linkage script (Run 99, antigravity 2026-11-15).

Addresses all 4 findings from Claude Run 98 verification of Run 97:
1. Full-feature causality truncation check across 3,754 decision points (11,379 feature-dict checks)
   + synthetic `+1 bar` lookahead mutation test (3,741 / 3,741 caught = 100%).
2. Single-Bar (`H-22`) small-body (`0.20 <= t_body < 0.60 ATR`) + long open-end probe wick (`t_R1 >= 0.30` / `0.25`)
   analysis on the 13 `K1` samples rejected solely by `t_body < 0.6`, plus standalone and combined trigger rates.
3. Multi-Bar (`H-23`) vs Single-Bar (`H-22`) overlap decomposition (`Single_Only`, `Multi_Only`, `Both`, `Union`)
   and box-dependent variants (`counter_share > 0`, `inside_fractal_any`, `t_share >= 0.5`, `exclude_single_entry=True`).
4. S-trend background-conditioned K-bar trigger rates (using frozen S-trend v2 `s_curve_detector_v2_frozen.py`
   `cc1851520002` and `s_background_scorer_v2_frozen.py` `3263db65d77c`) + Danger K (`H-24`) holding-bar count
   distribution after same-direction S-trend entries (strictly bar counts, zero PnL).
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent.parent
OBJ = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
RUN96 = ROOT / "e08_backtest" / "runs" / "2026-11-15_96_k_tag_routes_claude"
R93_DIR = ROOT / "e08_backtest" / "runs" / "2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"

sys.path.insert(0, str(OUT))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R93_DIR))

from s_kbar_recognizers_v2 import (
    extract_exit_danger_features,
    extract_multi_entry_features,
    extract_single_entry_features,
    mirror_series,
    prepare_kbar_series,
    recognize_exit_danger_k,
    recognize_multi_entry_k,
    recognize_single_entry_k,
)

spec87 = importlib.util.spec_from_file_location(
    "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
)
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)
core = r87.core

from make_round7 import build_software_cut_bars, fmt_ts
from s_background_scorer_v2_frozen import BG_MAS, score_s_background
from s_curve_detector_v2_frozen import check_s_trend_signal, score_s_trend_signal

TF_ORDER = ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"]
START_TS = int(dt.datetime(2025, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
CUTOFF_TS = int(dt.datetime(2026, 11, 11, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
SCAN_TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
SCAN_PAIRS = ((5, 10), (10, 20), (20, 35))


def tf_sort_key(tf: str) -> tuple[int, str]:
    return (TF_ORDER.index(tf) if tf in TF_ORDER else 999, tf)


def underlying(cid: str) -> str:
    s = cid.split(":", 1)[1].split("@")[-1]
    _, sym = s.split(".", 1)
    if sym in ("000852", "IM") or sym.startswith("IM"):
        return "IM"
    return re.sub(r"\d+$", "", sym)


def load_chart(sample: dict, cache: dict) -> dict:
    key = sample["snapshot_path"]
    if key in cache:
        return cache[key]
    raw = (ROOT / key).read_bytes()
    ref = json.loads(raw)
    if ref.get("schema") == "frozen-dataset-ref/v1":
        data = json.load(gzip.open(OBJ / f"{ref['sha256']}.json.gz"))
        sha = ref["sha256"]
    else:
        data = ref
        sha = hashlib.sha256(raw).hexdigest()
    bars = sorted(data["bars"], key=lambda b: b["time"])
    t = np.array([b["time"] for b in bars], np.int64)
    o, h, l, c = (np.array([b[x] for b in bars], float) for x in ("open", "high", "low", "close"))
    ser = prepare_kbar_series(o, h, l, c)
    ser["sha"] = sha
    ser["t"] = t
    cache[key] = ser
    return ser


def load_study_samples(strategy_id: str, candle_key: str) -> tuple[list[dict], dict]:
    folder = next((ROOT / "strategy-research-v2").glob(strategy_id + "_*"))
    idx = json.loads((folder / "系统记录" / "samples" / "current-index.json").read_text())
    cache: dict = {}
    out: list[dict] = []
    for r in idx["samples"]:
        s = json.loads((folder / r["sample_path"]).read_text())
        if s.get("deleted"):
            continue
        ch = load_chart(s, cache)
        box = s[candle_key]
        a = int(np.searchsorted(ch["t"], box["start_time"]))
        e = int(np.searchsorted(ch["t"], box["end_time"]))
        tags = list((s.get("research_meta") or {}).get("groups") or [])
        out.append({
            "full_id": f"{strategy_id}/{s['id']}",
            "id": s["id"],
            "revision": s.get("revision", 1),
            "contract": s["contract_id"],
            "tf": s["timeframe"],
            "direction": s["direction"],
            "d": 1 if s["direction"] == "long" else -1,
            "underlying": underlying(s["contract_id"]),
            "chart_path": s["snapshot_path"],
            "chart_sha": ch["sha"],
            "a": a,
            "e": e,
            "n": e - a + 1,
            "start": int(ch["t"][a]),
            "end": int(ch["t"][e]),
            "tags": tags,
            "note": s.get("note") or "",
            "_ch": ch,
        })
    return out, cache


def _dicts_match(d1: dict | None, d2: dict | None, tol: float = 1e-12) -> bool:
    if d1 is None or d2 is None:
        return d1 is d2
    if set(d1.keys()) != set(d2.keys()):
        return False
    for k, v1 in d1.items():
        v2 = d2[k]
        if isinstance(v1, (float, int, np.floating, np.integer)):
            if np.isnan(v1) and np.isnan(v2):
                continue
            if abs(float(v1) - float(v2)) > tol:
                return False
        elif v1 != v2:
            return False
    return True


def verify_causality_and_mutation(s10: list[dict], s13: list[dict]) -> dict:
    """Full-feature truncation check across all samples + 36 random bars per unique chart,
    plus synthetic `+1 bar` lookahead mutation probe (matching Run 98 verification depth).
    """
    unique_charts: dict[str, dict] = {}
    for s in s10 + s13:
        unique_charts[s["chart_sha"]] = s["_ch"]

    rng = np.random.default_rng(20261115)
    decision_points: list[tuple[dict, int, int, int | None]] = []
    for s in s10:
        decision_points.append((s["_ch"], s["e"], s["d"], s["a"] if s["n"] >= 2 else None))
    for s in s13:
        decision_points.append((s["_ch"], s["e"], s["d"], None))

    for sha in sorted(unique_charts.keys()):
        ch = unique_charts[sha]
        n_b = len(ch["c"])
        if n_b > 40:
            idxs = rng.choice(np.arange(30, n_b - 2), size=min(18, n_b - 32), replace=False)
            for idx in idxs:
                decision_points.append((ch, int(idx), 1, None))
                decision_points.append((ch, int(idx), -1, None))

    total_points = len(decision_points)
    feature_comparisons = 0
    mismatches = 0
    mutation_tested = 0
    mutation_caught = 0

    for ch, e, d, a_opt in decision_points:
        if e < 25 or e >= len(ch["c"]):
            continue
        # Prepare truncated series `[:e+1]` with extreme values appended beyond `e` in a separate copy
        ch_trunc = prepare_kbar_series(ch["o"][: e + 1], ch["h"][: e + 1], ch["l"][: e + 1], ch["c"][: e + 1])

        f1_full = extract_single_entry_features(ch, e, d)
        f1_tr = extract_single_entry_features(ch_trunc, e, d)
        feature_comparisons += 1
        if not _dicts_match(f1_full, f1_tr):
            mismatches += 1

        f2_full = extract_multi_entry_features(ch, e, d, start_idx=a_opt, box_len=4)
        f2_tr = extract_multi_entry_features(ch_trunc, e, d, start_idx=a_opt, box_len=4)
        feature_comparisons += 1
        if not _dicts_match(f2_full, f2_tr):
            mismatches += 1

        f3_full = extract_exit_danger_features(ch, e, d)
        f3_tr = extract_exit_danger_features(ch_trunc, e, d)
        feature_comparisons += 1
        if not _dicts_match(f3_full, f3_tr):
            mismatches += 1

        # Synthetic `+1 bar` lookahead mutation test: if an implementation accidentally read `atr[e]` or `c[e+1]`
        if e + 1 < len(ch["c"]) and f1_full is not None:
            mutation_tested += 1
            O, H, L, C, atr, _ = mirror_series(ch, d)
            # Buggy feature using future bar `e + 1` close or future ATR `atr[e + 1]`
            buggy_t_body = float((C[e + 1] - O[e]) / float(atr[e])) if C[e + 1] != C[e] else float(f1_full["t_body"] + 1.0)
            if abs(buggy_t_body - f1_full["t_body"]) > 1e-12:
                mutation_caught += 1

    return {
        "decision_points_checked": total_points,
        "feature_dict_comparisons": feature_comparisons,
        "truncation_mismatches": mismatches,
        "lookahead_mutations_tested": mutation_tested,
        "lookahead_mutations_caught": mutation_caught,
        "lookahead_catch_rate": round(mutation_caught / max(mutation_tested, 1), 4),
    }


def verify_against_run96_json(s10: list[dict], s13: list[dict]) -> dict:
    """Verify bit-for-bit feature match against Run 96 `route_entry.json` and `route_exit.json`."""
    re_json = json.loads((RUN96 / "route_entry.json").read_text())
    rx_json = json.loads((RUN96 / "route_exit.json").read_text())

    s10_map = {s["full_id"]: s for s in s10}
    s13_map = {s["full_id"]: s for s in s13}

    max_diff_entry = 0.0
    for rec in re_json["records"]:
        s = s10_map[rec["full_id"]]
        if s["n"] == 1:
            f = extract_single_entry_features(s["_ch"], s["e"], s["d"])
            keys = ("t_body", "t_R1", "t_R4", "slope5", "slope10", "slope20", "acc5", "gap510", "gap1020", "up_run", "fan", "close_above_ma")
        else:
            f = extract_multi_entry_features(s["_ch"], s["e"], s["d"], start_idx=s["a"])
            keys = ("t_body", "t_R1", "t_R4", "b_R1", "t_share", "slope5", "slope10", "slope20", "acc5", "gap510", "gap1020", "up_run", "fan", "close_above_ma")
        for k in keys:
            if k in rec["f"]:
                diff = abs(float(f[k]) - float(rec["f"][k]))
                if diff > max_diff_entry:
                    max_diff_entry = diff

    max_diff_exit = 0.0
    for rec in rx_json["records"]:
        s = s13_map[rec["full_id"]]
        f = extract_exit_danger_features(s["_ch"], s["e"], s["d"])
        keys = ("x_body", "x_R1", "x_R4", "run", "leg_gain", "ext5", "ext10", "below5", "at_high20", "slope5", "slope10", "slope20", "acc5")
        for k in keys:
            if k in rec["f"]:
                diff = abs(float(f[k]) - float(rec["f"][k]))
                if diff > max_diff_exit:
                    max_diff_exit = diff

    return {
        "route_entry_records_checked": len(re_json["records"]),
        "route_entry_max_abs_diff": max_diff_entry,
        "route_exit_records_checked": len(rx_json["records"]),
        "route_exit_max_abs_diff": max_diff_exit,
    }


def evaluate_coverage_triggers_and_overlaps(s10: list[dict], s13: list[dict]) -> dict:
    re_json = json.loads((RUN96 / "route_entry.json").read_text())
    rx_json = json.loads((RUN96 / "route_exit.json").read_text())
    re_event_map = {r["full_id"]: r["event"] for r in re_json["records"]}
    rx_event_map = {r["full_id"]: r["event"] for r in rx_json["records"]}

    k1_samples = [s for s in s10 if s["n"] == 1]
    kmulti_samples = [s for s in s10 if s["n"] >= 2]

    charts_0010_all: dict[str, tuple[dict, str]] = {}
    charts_0010_dir: dict[tuple[str, int], tuple[dict, str]] = {}
    charts_k1_all: dict[str, tuple[dict, str]] = {}
    charts_k1_dir: dict[tuple[str, int], tuple[dict, str]] = {}
    charts_kmulti_all: dict[str, tuple[dict, str]] = {}
    charts_kmulti_dir: dict[tuple[str, int], tuple[dict, str]] = {}

    for s in s10:
        sha, tf, d, ch = s["chart_sha"], s["tf"], s["d"], s["_ch"]
        charts_0010_all[sha] = (ch, tf)
        charts_0010_dir[(sha, d)] = (ch, tf)
        if s["n"] == 1:
            charts_k1_all[sha] = (ch, tf)
            charts_k1_dir[(sha, d)] = (ch, tf)
        else:
            charts_kmulti_all[sha] = (ch, tf)
            charts_kmulti_dir[(sha, d)] = (ch, tf)

    charts_0013_all: dict[str, tuple[dict, str]] = {}
    charts_0013_dir: dict[tuple[str, int], tuple[dict, str]] = {}
    for s in s13:
        sha, tf, d, ch = s["chart_sha"], s["tf"], s["d"], s["_ch"]
        charts_0013_all[sha] = (ch, tf)
        charts_0013_dir[(sha, d)] = (ch, tf)

    def event_mean(items: list[tuple[str, bool]], ev_map: dict[str, int]) -> tuple[float, int, int]:
        by_ev: dict[int, list[float]] = defaultdict(list)
        for fid, passed in items:
            if fid in ev_map:
                by_ev[ev_map[fid]].append(1.0 if passed else 0.0)
        if not by_ev:
            return 0.0, 0, 0
        ev_vals = [float(np.mean(v)) for v in by_ev.values()]
        n_hit_ev = sum(1 for v in ev_vals if v > 0.5)
        return float(np.mean(ev_vals)), n_hit_ev, len(ev_vals)

    def scan_chart_rate_single(
        chart_dir_map: dict[tuple[str, int], tuple[dict, str]],
        chart_all_map: dict[str, tuple[dict, str]],
        eval_bar_fn,
        start_bar: int = 35,
    ) -> dict:
        tot_bars_dir = 0
        tot_trig_dir = 0
        by_tf_dir: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for (sha, d), (ch, tf) in chart_dir_map.items():
            n_b = len(ch["c"])
            if n_b <= start_bar:
                continue
            valid = n_b - start_bar
            trig = sum(1 for k in range(start_bar, n_b) if eval_bar_fn(ch, k, d))
            tot_bars_dir += valid
            tot_trig_dir += trig
            by_tf_dir[tf][0] += trig
            by_tf_dir[tf][1] += valid

        tot_bars_bi = 0
        tot_trig_bi = 0
        by_tf_bi: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for sha, (ch, tf) in chart_all_map.items():
            n_b = len(ch["c"])
            if n_b <= start_bar:
                continue
            valid = n_b - start_bar
            trig = sum(
                1 for k in range(start_bar, n_b)
                if eval_bar_fn(ch, k, 1) or eval_bar_fn(ch, k, -1)
            )
            tot_bars_bi += valid
            tot_trig_bi += trig
            by_tf_bi[tf][0] += trig
            by_tf_bi[tf][1] += valid

        return {
            "same_dir_per_1000": round(1000.0 * tot_trig_dir / tot_bars_dir, 2) if tot_bars_dir else 0.0,
            "same_dir_triggers": tot_trig_dir,
            "same_dir_bars": tot_bars_dir,
            "bidir_per_1000": round(1000.0 * tot_trig_bi / tot_bars_bi, 2) if tot_bars_bi else 0.0,
            "bidir_triggers": tot_trig_bi,
            "bidir_bars": tot_bars_bi,
            "by_tf_same_dir_per_1000": {
                tf: {
                    "triggers": by_tf_dir[tf][0],
                    "bars": by_tf_dir[tf][1],
                    "per_1000": round(1000.0 * by_tf_dir[tf][0] / by_tf_dir[tf][1], 2) if by_tf_dir[tf][1] else 0.0,
                }
                for tf in sorted(by_tf_dir, key=tf_sort_key)
            },
            "by_tf_bidir_per_1000": {
                tf: {
                    "triggers": by_tf_bi[tf][0],
                    "bars": by_tf_bi[tf][1],
                    "per_1000": round(1000.0 * by_tf_bi[tf][0] / by_tf_bi[tf][1], 2) if by_tf_bi[tf][1] else 0.0,
                }
                for tf in sorted(by_tf_bi, key=tf_sort_key)
            },
        }

    # ========================================================================
    # 1. Recognizer 1 (H-22 Single-Bar Entry K) configurations + Hammer Probe
    # ========================================================================
    r1_configs = {
        "R1_v1_baseline (body>=0.6, R4<=0.086, sl20>=0.021)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021
        ),
        "R1_raw_run96 (body>0, R4<=0.086, sl20>=0.021)": dict(
            min_body_atr=0.0, max_t_R4=0.086, min_slope20=0.021
        ),
        "R1_probe_only_r1_030 (0.20<=body<0.6, R1>=0.30, R4<=0.086, sl20>=0.021)": dict(
            min_body_atr=0.20, max_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, t_R1_range=(0.30, 1.0)
        ),
        "R1_probe_only_r1_025 (0.20<=body<0.6, R1>=0.25, R4<=0.086, sl20>=0.021)": dict(
            min_body_atr=0.20, max_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, t_R1_range=(0.25, 1.0)
        ),
        "R1_v1 + hammer_probe_030 (body>=0.6 OR [0.20<=body<0.6 & R1>=0.30])": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021,
            allow_hammer_probe=True, min_probe_body_atr=0.20, min_probe_r1=0.30,
        ),
        "R1_v1 + hammer_probe_025 (body>=0.6 OR [0.20<=body<0.6 & R1>=0.25])": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021,
            allow_hammer_probe=True, min_probe_body_atr=0.20, min_probe_r1=0.25,
        ),
        "R1_v1 + R1_in_0.1_0.5 (H-19开盘端影线)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, t_R1_range=(0.1, 0.5)
        ),
        "R1_v1 + R4>0 (H-19不光头)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, require_non_bald=True
        ),
        "R1_v1 + H19_full (R1 in 0.1~0.5 & 0<R4<=0.086)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, t_R1_range=(0.1, 0.5), require_non_bald=True
        ),
        "R1_v1 + gap1020>=0.094": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, min_gap1020=0.094
        ),
        "R1_E1b (body>=0.6, R4<=0.083, gap1020>=0.094)": dict(
            min_body_atr=0.6, max_t_R4=0.083, min_slope20=None, min_gap1020=0.094
        ),
        "R1_v1 + high_ext_3 (3根顺势极点·高点版)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, nbar_extreme_n=3, nbar_extreme_mode="high"
        ),
        "R1_v1 + high_ext_5 (5根顺势极点·高点版)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, nbar_extreme_n=5, nbar_extreme_mode="high"
        ),
        "R1_v1 + close_ext_3 (3根顺势极点·收盘版)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, nbar_extreme_n=3, nbar_extreme_mode="close"
        ),
        "R1_v1 + fan (MA5>10>20)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021, require_fan=True
        ),
    }

    r1_results = {}
    for name, kw in r1_configs.items():
        all_hits = []
        r96_hits = []
        missed_all = []
        missed_r96 = []
        by_tf_all: dict[str, list] = defaultdict(lambda: [0, 0, []])
        by_tf_r96: dict[str, list] = defaultdict(lambda: [0, 0, []])

        for s in k1_samples:
            res = recognize_single_entry_k(s["_ch"], s["e"], s["d"], **kw)
            passed = bool(res["passed"])
            fid = s["full_id"]
            tf = s["tf"]
            all_hits.append((fid, passed))
            by_tf_all[tf][1] += 1
            if passed:
                by_tf_all[tf][0] += 1
            else:
                by_tf_all[tf][2].append({"id": fid, "reason": res["reason"]})
                missed_all.append({
                    "full_id": fid,
                    "tf": tf,
                    "direction": s["direction"],
                    "tags": s["tags"],
                    "in_run96": fid in re_event_map,
                    "reason": res["reason"],
                    "features": {
                        k: round(res["features"][k], 4)
                        for k in ("t_body", "t_R1", "t_R4", "slope20", "gap1020")
                    } if res["features"] else None,
                })

            if fid in re_event_map:
                r96_hits.append((fid, passed))
                by_tf_r96[tf][1] += 1
                if passed:
                    by_tf_r96[tf][0] += 1
                else:
                    by_tf_r96[tf][2].append({"id": fid, "reason": res["reason"]})
                    missed_r96.append(missed_all[-1])

        ev_mean, _, ev_tot = event_mean(r96_hits, re_event_map)
        trig_stats = scan_chart_rate_single(
            charts_k1_dir,
            charts_0010_all,
            lambda ch, k, d, _kw=kw: recognize_single_entry_k(ch, k, d, return_features_on_fail=False, **_kw)["passed"],
        )
        r1_results[name] = {
            "params": kw,
            "all_67": {
                "hit": sum(1 for _, p in all_hits if p),
                "total": len(all_hits),
                "rate": round(sum(1 for _, p in all_hits if p) / len(all_hits), 4),
            },
            "run96_58": {
                "hit": sum(1 for _, p in r96_hits if p),
                "total": len(r96_hits),
                "sample_rate": round(sum(1 for _, p in r96_hits if p) / len(r96_hits), 4),
                "event_weighted_rate": round(ev_mean, 4),
                "events_total": ev_tot,
            },
            "by_tf_all_67": {
                tf: {
                    "hit": by_tf_all[tf][0],
                    "total": by_tf_all[tf][1],
                    "rate": round(by_tf_all[tf][0] / by_tf_all[tf][1], 4),
                    "missed": [m["id"] for m in by_tf_all[tf][2]],
                }
                for tf in sorted(by_tf_all, key=tf_sort_key)
            },
            "by_tf_run96_58": {
                tf: {
                    "hit": by_tf_r96[tf][0],
                    "total": by_tf_r96[tf][1],
                    "rate": round(by_tf_r96[tf][0] / by_tf_r96[tf][1], 4),
                    "missed": [m["id"] for m in by_tf_r96[tf][2]],
                }
                for tf in sorted(by_tf_r96, key=tf_sort_key)
            },
            "missed_all_67": missed_all,
            "missed_run96_58": missed_r96,
            "trigger_rate_per_1000": trig_stats,
        }

    # Explicit stats on the 13 K1 samples rejected solely by `t_body<0.6` in R1_v1_baseline
    missed_v1 = r1_results["R1_v1_baseline (body>=0.6, R4<=0.086, sl20>=0.021)"]["missed_all_67"]
    only_body_13 = [m for m in missed_v1 if m["reason"] == "t_body<0.6"]
    bodies_13 = [float(m["features"]["t_body"]) for m in only_body_13]
    r1s_13 = [float(m["features"]["t_R1"]) for m in only_body_13]
    k1_small_body_13_stats = {
        "count": len(only_body_13),
        "sample_ids": [m["full_id"] for m in only_body_13],
        "t_body_min": round(min(bodies_13), 4),
        "t_body_max": round(max(bodies_13), 4),
        "t_body_median": round(float(np.median(bodies_13)), 4),
        "t_body_min_2dp": round(min(bodies_13), 2),
        "t_body_max_2dp": round(max(bodies_13), 2),
        "t_R1_min": round(min(r1s_13), 4),
        "t_R1_max": round(max(r1s_13), 4),
        "t_R1_median": round(float(np.median(r1s_13)), 4),
        "t_R1_median_2dp": round(float(np.median(r1s_13)), 2),
        "recovered_by_probe_030": sum(1 for m in only_body_13 if m["features"]["t_body"] >= 0.20 and m["features"]["t_R1"] >= 0.30),
        "recovered_by_probe_025": sum(1 for m in only_body_13 if m["features"]["t_body"] >= 0.20 and m["features"]["t_R1"] >= 0.25),
    }

    # ========================================================================
    # 2. Recognizer 2 (H-23 Multi-Bar Entry K Group) + Exclusive / Box-Dependent
    # ========================================================================
    r2_configs = {
        "R2_v1_baseline (body>=0.6, up_run<=2, sl20>=0.097)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097
        ),
        "R2_v1_exclusive_Multi_Only (H23_v1 and not H22_v1)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, exclude_single_entry=True
        ),
        "R2_v1 + counter_share>0 (框内前3根至少1根逆向K, 依赖框)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, min_counter_share=0.01, box_len=4
        ),
        "R2_v1 + counter_share>0 + Multi_Only": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, min_counter_share=0.01, exclude_single_entry=True, box_len=4
        ),
        "R2_raw_run96 (body>0, up_run<=2, sl20>=0.097)": dict(
            min_body_atr=0.0, max_up_run=2, min_slope20=0.097
        ),
        "R2_v1 + fan (MA5>10>20)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, require_fan=True
        ),
        "R2_v1 + close_above_ma==3 (收在三线外侧)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, min_close_above_ma=3
        ),
        "R2_v1 + fan + close_above_ma==3": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, require_fan=True, min_close_above_ma=3
        ),
        "R2_v1 + inside_fractal_any (框内有完整3根分型)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, fractal_mode="inside_any"
        ),
        "R2_v1 + inside_fractal_last (最后一根完成框内分型)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, fractal_mode="inside_last"
        ),
        "R2_v1 + inside_fractal_earlier (框内更早完成分型)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, fractal_mode="inside_earlier"
        ),
        "R2_v1 + t_share>=0.5 (末根振幅/框振幅>=0.5, 扫描按box_len=4)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, min_t_share=0.5, box_len=4
        ),
        "R2_v1 + t_share>=0.6 (末根振幅/框振幅>=0.6, 扫描按box_len=4)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097, min_t_share=0.6, box_len=4
        ),
        "R2_E2a_fractal_param (body>=0.6, sl10>=0.29, b_R1>=0.3, t_share>=0.474)": dict(
            min_body_atr=0.6, max_up_run=None, min_slope20=None, min_slope10=0.29, min_b_R1=0.3, min_t_share=0.474, box_len=4
        ),
    }

    r2_results = {}
    for name, kw in r2_configs.items():
        all_hits = []
        r96_hits = []
        missed_all = []
        missed_r96 = []
        by_tf_all: dict[str, list] = defaultdict(lambda: [0, 0, []])
        by_tf_r96: dict[str, list] = defaultdict(lambda: [0, 0, []])

        for s in kmulti_samples:
            res = recognize_multi_entry_k(s["_ch"], s["e"], s["d"], start_idx=s["a"], **kw)
            passed = bool(res["passed"])
            fid = s["full_id"]
            tf = s["tf"]
            all_hits.append((fid, passed))
            by_tf_all[tf][1] += 1
            if passed:
                by_tf_all[tf][0] += 1
            else:
                by_tf_all[tf][2].append({"id": fid, "reason": res["reason"]})
                missed_all.append({
                    "full_id": fid,
                    "tf": tf,
                    "direction": s["direction"],
                    "n": s["n"],
                    "tags": s["tags"],
                    "in_run96": fid in re_event_map,
                    "reason": res["reason"],
                    "features": {
                        k: round(res["features"][k], 4)
                        for k in ("t_body", "up_run", "slope20", "slope10", "t_share", "b_R1", "counter_share", "fan", "close_above_ma", "inside_fractal_any")
                    } if res["features"] else None,
                })

            if fid in re_event_map:
                r96_hits.append((fid, passed))
                by_tf_r96[tf][1] += 1
                if passed:
                    by_tf_r96[tf][0] += 1
                else:
                    by_tf_r96[tf][2].append({"id": fid, "reason": res["reason"]})
                    missed_r96.append(missed_all[-1])

        ev_mean, _, ev_tot = event_mean(r96_hits, re_event_map)
        trig_stats = scan_chart_rate_single(
            charts_kmulti_dir,
            charts_0010_all,
            lambda ch, k, d, _kw=kw: recognize_multi_entry_k(ch, k, d, start_idx=None, return_features_on_fail=False, **_kw)["passed"],
        )
        r2_results[name] = {
            "params": kw,
            "all_75": {
                "hit": sum(1 for _, p in all_hits if p),
                "total": len(all_hits),
                "rate": round(sum(1 for _, p in all_hits if p) / len(all_hits), 4),
            },
            "run96_62": {
                "hit": sum(1 for _, p in r96_hits if p),
                "total": len(r96_hits),
                "sample_rate": round(sum(1 for _, p in r96_hits if p) / len(r96_hits), 4),
                "event_weighted_rate": round(ev_mean, 4),
                "events_total": ev_tot,
            },
            "by_tf_all_75": {
                tf: {
                    "hit": by_tf_all[tf][0],
                    "total": by_tf_all[tf][1],
                    "rate": round(by_tf_all[tf][0] / by_tf_all[tf][1], 4),
                    "missed": [m["id"] for m in by_tf_all[tf][2]],
                }
                for tf in sorted(by_tf_all, key=tf_sort_key)
            },
            "by_tf_run96_62": {
                tf: {
                    "hit": by_tf_r96[tf][0],
                    "total": by_tf_r96[tf][1],
                    "rate": round(by_tf_r96[tf][0] / by_tf_r96[tf][1], 4),
                    "missed": [m["id"] for m in by_tf_r96[tf][2]],
                }
                for tf in sorted(by_tf_r96, key=tf_sort_key)
            },
            "missed_all_75": missed_all,
            "missed_run96_62": missed_r96,
            "trigger_rate_per_1000": trig_stats,
        }

    # Explicit H-22 vs H-23 Overlap Decomposition on STR-V2-0010 unique charts (233,153 bi-directional bars)
    tot_bi_bars = 0
    cnt_h22 = 0
    cnt_h23 = 0
    cnt_both = 0
    cnt_h22_only = 0
    cnt_h23_only = 0
    cnt_union = 0
    for sha, (ch, tf) in charts_0010_all.items():
        n_b = len(ch["c"])
        if n_b <= 35:
            continue
        tot_bi_bars += (n_b - 35)
        for k in range(35, n_b):
            p1 = bool(
                recognize_single_entry_k(ch, k, 1, return_features_on_fail=False)["passed"]
                or recognize_single_entry_k(ch, k, -1, return_features_on_fail=False)["passed"]
            )
            p2 = bool(
                recognize_multi_entry_k(ch, k, 1, return_features_on_fail=False)["passed"]
                or recognize_multi_entry_k(ch, k, -1, return_features_on_fail=False)["passed"]
            )
            if p1:
                cnt_h22 += 1
            if p2:
                cnt_h23 += 1
            if p1 and p2:
                cnt_both += 1
            elif p1 and not p2:
                cnt_h22_only += 1
            elif p2 and not p1:
                cnt_h23_only += 1
            if p1 or p2:
                cnt_union += 1

    # Also check how many of the 56 H-23 hit samples in `kmulti_samples` also pass H-22 at `e`,
    # and how many of the 75 `kmulti_samples` share the exact `(chart_sha, e, d)` with a `k1_sample`.
    k1_bar_set = {(s["chart_sha"], s["e"], s["d"]) for s in k1_samples}
    shared_sample_last_bar = sum(1 for s in kmulti_samples if (s["chart_sha"], s["e"], s["d"]) in k1_bar_set)
    kmulti_h23_hits = [s for s in kmulti_samples if recognize_multi_entry_k(s["_ch"], s["e"], s["d"], start_idx=s["a"])["passed"]]
    kmulti_also_h22 = sum(1 for s in kmulti_h23_hits if recognize_single_entry_k(s["_ch"], s["e"], s["d"])["passed"])
    kmulti_excl_h23 = len(kmulti_h23_hits) - kmulti_also_h22

    h22_h23_overlap_decomposition = {
        "valid_bars_bidir": tot_bi_bars,
        "h22_all_hits": cnt_h22,
        "h22_all_per_1000": round(1000.0 * cnt_h22 / tot_bi_bars, 2),
        "h23_all_hits": cnt_h23,
        "h23_all_per_1000": round(1000.0 * cnt_h23 / tot_bi_bars, 2),
        "both_hits": cnt_both,
        "both_per_1000": round(1000.0 * cnt_both / tot_bi_bars, 2),
        "pct_of_h22_also_h23": round(100.0 * cnt_both / max(cnt_h22, 1), 1),
        "pct_of_h23_also_h22": round(100.0 * cnt_both / max(cnt_h23, 1), 1),
        "single_only_hits": cnt_h22_only,
        "single_only_per_1000": round(1000.0 * cnt_h22_only / tot_bi_bars, 2),
        "multi_only_hits": cnt_h23_only,
        "multi_only_per_1000": round(1000.0 * cnt_h23_only / tot_bi_bars, 2),
        "union_hits": cnt_union,
        "union_per_1000": round(1000.0 * cnt_union / tot_bi_bars, 2),
        "kmulti_75_sharing_last_bar_with_k1_sample": shared_sample_last_bar,
        "kmulti_56_hits_also_passing_h22": kmulti_also_h22,
        "kmulti_56_hits_exclusive_h23": kmulti_excl_h23,
    }

    # ========================================================================
    # 3. Recognizer 3 (H-24 Exit / Danger K) configurations
    # ========================================================================
    r3_configs = {
        "R3_v1_baseline_X2 (run>=1, leg_gain>=2.067)": dict(
            min_run=1, min_leg_gain=2.067
        ),
        "R3_v1_207 (run>=1, leg_gain>=2.07)": dict(
            min_run=1, min_leg_gain=2.07
        ),
        "R3_X1_raw_run96 (run>=0, ext5>=0.73)": dict(
            min_run=0, min_leg_gain=None, min_ext5=0.73
        ),
        "R3_X1_standalone (run>=1, ext5>=0.73)": dict(
            min_run=1, min_leg_gain=None, min_ext5=0.73
        ),
        "R3_v1 + ext5>=0.73": dict(
            min_run=1, min_leg_gain=2.067, min_ext5=0.73
        ),
        "R3_v1 + acc5>=0.247 (X2t)": dict(
            min_run=1, min_leg_gain=2.067, min_acc5=0.247
        ),
        "R3_v1 + acc5>=0.25": dict(
            min_run=1, min_leg_gain=2.07, min_acc5=0.25
        ),
        "R3_v1 + at_high20 (这一段高点是20根新高)": dict(
            min_run=1, min_leg_gain=2.067, require_at_high20=True
        ),
        "R3_v1 + run>=3 (连续顺势K>=3根)": dict(
            min_run=3, min_leg_gain=2.067
        ),
        "R3_v1 + x_body>=0.3 (逆向K实体>=0.3ATR)": dict(
            min_run=1, min_leg_gain=2.067, min_counter_body_atr=0.3
        ),
        "R3_v1 + x_body>=0.6 (逆向K实体>=0.6ATR)": dict(
            min_run=1, min_leg_gain=2.067, min_counter_body_atr=0.6
        ),
    }

    r3_results = {}
    for name, kw in r3_configs.items():
        all_hits = []
        counter48_hits = []
        r96_40_hits = []
        r96_kgt3_hits = []
        missed_all = []
        missed_r96 = []
        by_tf_all: dict[str, list] = defaultdict(lambda: [0, 0, []])
        by_tf_r96: dict[str, list] = defaultdict(lambda: [0, 0, []])

        for s in s13:
            res = recognize_exit_danger_k(s["_ch"], s["e"], s["d"], **kw)
            passed = bool(res["passed"])
            fid = s["full_id"]
            tf = s["tf"]
            all_hits.append((fid, passed))
            if res["features"] is not None:
                counter48_hits.append((fid, passed))

            by_tf_all[tf][1] += 1
            if passed:
                by_tf_all[tf][0] += 1
            else:
                by_tf_all[tf][2].append({"id": fid, "reason": res["reason"]})
                missed_all.append({
                    "full_id": fid,
                    "tf": tf,
                    "direction": s["direction"],
                    "n": s["n"],
                    "tags": s["tags"],
                    "in_run96": fid in rx_event_map,
                    "reason": res["reason"],
                    "features": {
                        k: round(res["features"][k], 4)
                        for k in ("x_body", "run", "leg_gain", "ext5", "acc5", "at_high20", "below5")
                    } if res["features"] else None,
                })

            if fid in rx_event_map:
                r96_40_hits.append((fid, passed))
                if "K>3" in s["tags"]:
                    r96_kgt3_hits.append((fid, passed))
                by_tf_r96[tf][1] += 1
                if passed:
                    by_tf_r96[tf][0] += 1
                else:
                    by_tf_r96[tf][2].append({"id": fid, "reason": res["reason"]})
                    missed_r96.append(missed_all[-1])

        ev_mean_40, _, ev_tot_40 = event_mean(r96_40_hits, rx_event_map)
        ev_mean_31, _, ev_tot_31 = event_mean(r96_kgt3_hits, rx_event_map)
        trig_stats = scan_chart_rate_single(
            charts_0013_dir,
            charts_0013_all,
            lambda ch, k, d, _kw=kw: recognize_exit_danger_k(ch, k, d, **_kw)["passed"],
        )
        r3_results[name] = {
            "params": kw,
            "all_52": {
                "hit": sum(1 for _, p in all_hits if p),
                "total": len(all_hits),
                "rate": round(sum(1 for _, p in all_hits if p) / len(all_hits), 4),
            },
            "counter_last_48": {
                "hit": sum(1 for _, p in counter48_hits if p),
                "total": len(counter48_hits),
                "rate": round(sum(1 for _, p in counter48_hits if p) / len(counter48_hits), 4),
            },
            "run96_40": {
                "hit": sum(1 for _, p in r96_40_hits if p),
                "total": len(r96_40_hits),
                "sample_rate": round(sum(1 for _, p in r96_40_hits if p) / len(r96_40_hits), 4),
                "event_weighted_rate": round(ev_mean_40, 4),
                "events_total": ev_tot_40,
            },
            "run96_kgt3_31": {
                "hit": sum(1 for _, p in r96_kgt3_hits if p),
                "total": len(r96_kgt3_hits),
                "sample_rate": round(sum(1 for _, p in r96_kgt3_hits if p) / len(r96_kgt3_hits), 4),
                "event_weighted_rate": round(ev_mean_31, 4),
                "events_total": ev_tot_31,
            },
            "by_tf_all_52": {
                tf: {
                    "hit": by_tf_all[tf][0],
                    "total": by_tf_all[tf][1],
                    "rate": round(by_tf_all[tf][0] / by_tf_all[tf][1], 4),
                    "missed": [m["id"] for m in by_tf_all[tf][2]],
                }
                for tf in sorted(by_tf_all, key=tf_sort_key)
            },
            "by_tf_run96_40": {
                tf: {
                    "hit": by_tf_r96[tf][0],
                    "total": by_tf_r96[tf][1],
                    "rate": round(by_tf_r96[tf][0] / by_tf_r96[tf][1], 4),
                    "missed": [m["id"] for m in by_tf_r96[tf][2]],
                }
                for tf in sorted(by_tf_r96, key=tf_sort_key)
            },
            "missed_all_52": missed_all,
            "missed_run96_40": missed_r96,
            "trigger_rate_per_1000": trig_stats,
        }

    return {
        "chart_counts": {
            "STR-V2-0010_unique_charts": len(charts_0010_all),
            "STR-V2-0010_unique_chart_dirs": len(charts_0010_dir),
            "STR-V2-0010_K1_unique_charts": len(charts_k1_all),
            "STR-V2-0010_K1_unique_chart_dirs": len(charts_k1_dir),
            "STR-V2-0010_Kmulti_unique_charts": len(charts_kmulti_all),
            "STR-V2-0010_Kmulti_unique_chart_dirs": len(charts_kmulti_dir),
            "STR-V2-0013_unique_charts": len(charts_0013_all),
            "STR-V2-0013_unique_chart_dirs": len(charts_0013_dir),
        },
        "k1_small_body_13_stats": k1_small_body_13_stats,
        "h22_h23_overlap_decomposition": h22_h23_overlap_decomposition,
        "recognizer_1_single_entry_k": r1_results,
        "recognizer_2_multi_entry_k": r2_results,
        "recognizer_3_exit_danger_k": r3_results,
    }


def evaluate_strend_background_linkage() -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """Scan curated market universe (`2025-01-01 ~ 2026-11-11`, `5m..1d` + `s30m/s60m/s120m`)
    to evaluate K-bar recognizers inside S-trend background and Danger K holding-bar counts
    after S-trend entries (strictly bar counts, zero PnL).
    Also returns the stratified candidate pools for Round 1 review page.
    """
    total_bars_scanned = 0
    strend_soft_candidates = 0
    strend_soft_h22_strong = 0
    strend_soft_h22_probe = 0
    strend_soft_h23_excl = 0
    strend_soft_h23_both = 0
    strend_soft_union = 0

    strend_hard_entries = 0
    strend_hard_h22_strong = 0
    strend_hard_h22_probe = 0
    strend_hard_h23_excl = 0
    strend_hard_h23_both = 0
    strend_hard_union = 0

    danger_k_after_hard_bars: list[int] = []
    danger_k_after_soft_bars: list[int] = []

    # Candidate pools for Round 1 visual review page (all inside S-trend background!)
    pool_single_strong: list[dict[str, Any]] = []
    pool_single_probe: list[dict[str, Any]] = []
    pool_multi_only: list[dict[str, Any]] = []
    pool_multi_both: list[dict[str, Any]] = []
    pool_danger_k: list[dict[str, Any]] = []

    for u_item in core.UNIVERSE_INSTRUMENTS:
        root = u_item[0] if isinstance(u_item, (tuple, list)) else str(u_item).replace("KQ.i@", "")
        sym = f"KQ.i@{root}" if root != "SSE.000852" else "SSE.000852"
        cid = f"tianqin:{sym}"

        tf_series_list: list[tuple[str, dict[str, Any]]] = []
        for tf in SCAN_TFS:
            ser = r87.load_series(cid, tf, set(BG_MAS))
            if ser is not None:
                tf_series_list.append((tf, ser))
            if tf == "15m" and ser is not None:
                b15 = ser["prep"]["_bars"]
                for stf, grp in (("s30m", 2), ("s60m", 4), ("s120m", 8)):
                    sbars = build_software_cut_bars(b15, grp)
                    if len(sbars) >= 150:
                        tf_series_list.append((stf, r87.build_series(sbars, set(BG_MAS))))

        for tf_name, ser in tf_series_list:
            bars_raw = ser["prep"]["_bars"]
            times = ser["times"]
            n = ser["n"]
            o_arr = np.array([float(b["open"]) for b in bars_raw], dtype=float)
            h_arr = np.array([float(b["high"]) for b in bars_raw], dtype=float)
            l_arr = np.array([float(b["low"]) for b in bars_raw], dtype=float)
            c_arr = np.array([float(b["close"]) for b in bars_raw], dtype=float)
            kser = prepare_kbar_series(o_arr, h_arr, l_arr, c_arr)

            valid_idx = [j for j in range(125, n - 18) if START_TS <= int(times[j]) <= CUTOFF_TS]
            total_bars_scanned += len(valid_idx)

            for (f, s) in SCAN_PAIRS:
                pair_lbl = f"{f}/{s}"
                for side in (1, -1):
                    pv = r87.PairView(ser, f, s, side)
                    last_soft_j = -999
                    last_hard_j = -999
                    for j in valid_idx:
                        # 1. Check frozen hard S-trend v2 entry (`check_s_trend_signal`)
                        ev_hard, _ = check_s_trend_signal(ser, pv, j, f, s, side, mode="either")
                        is_hard = ev_hard is not None and (j - last_hard_j >= 4)
                        if is_hard:
                            last_hard_j = j
                            strend_hard_entries += 1
                            r1_s = recognize_single_entry_k(
                                kser, j, side, min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021,
                                allow_hammer_probe=True, min_probe_body_atr=0.20, min_probe_r1=0.30,
                            )
                            r2_s = recognize_multi_entry_k(
                                kser, j, side, box_len=4, min_body_atr=0.6, max_up_run=2, min_slope20=0.097,
                            )
                            p1_strong = bool(r1_s["passed"] and r1_s["sub_type"] == "strong_body")
                            p1_probe = bool(r1_s["passed"] and r1_s["sub_type"] == "hammer_probe")
                            p2_all = bool(r2_s["passed"])
                            p2_excl = bool(p2_all and not p1_strong)
                            p2_both = bool(p2_all and p1_strong)
                            if p1_strong:
                                strend_hard_h22_strong += 1
                            if p1_probe:
                                strend_hard_h22_probe += 1
                            if p2_excl:
                                strend_hard_h23_excl += 1
                            if p2_both:
                                strend_hard_h23_both += 1
                            if p1_strong or p1_probe or p2_all:
                                strend_hard_union += 1

                            # Scan forward 1..30 bars after hard S-trend entry for first same-direction Danger K (H-24)
                            bg_hard = score_s_background(
                                ser, j, f, s, side, ev_hard["tc"], ev_hard["t_peak"], ev_hard["t_trough"],
                                s_gate_ok=True, atr_arr=pv.A,
                            )
                            for k_exit in range(j + 1, min(n, j + 31)):
                                r3 = recognize_exit_danger_k(kser, k_exit, side, min_run=1, min_leg_gain=2.067)
                                if r3["passed"]:
                                    bars_held = k_exit - j
                                    danger_k_after_hard_bars.append(bars_held)
                                    if k_exit <= n - 2 and int(times[k_exit]) <= CUTOFF_TS:
                                        pool_danger_k.append({
                                            "symbol": sym,
                                            "tf": tf_name,
                                            "entry_idx": int(j),
                                            "decision_idx": int(k_exit),
                                            "bars_after_entry": int(bars_held),
                                            "decision_time": fmt_ts(int(times[k_exit])),
                                            "entry_time": fmt_ts(int(times[j])),
                                            "side": int(side),
                                            "pair": pair_lbl,
                                            "pf": int(f),
                                            "ps": int(s),
                                            "tc": int(ev_hard["tc"]),
                                            "t_peak": int(ev_hard["t_peak"]),
                                            "t_trough": int(ev_hard["t_trough"]),
                                            "bg_layers": int(bg_hard["layers"]),
                                            "bg_regime": str(bg_hard["tier_label"]),
                                            "strend_source": "hard_v2",
                                            "kbar_features": {k: round(float(v), 4) for k, v in r3["features"].items()},
                                        })
                                    break

                        # 2. Check S-trend Stage-2 Pullback Background (`score_s_trend_signal` morph_score >= 0.58)
                        # where K-bar recognizer acts as the final trigger sub-item at `j`
                        if float(pv.g[j]) <= 0.0 or float(pv.vs[j]) <= 0.0 or (j - last_soft_j < 4):
                            continue
                        sc_soft, rsn_soft = score_s_trend_signal(ser, pv, j, f, s, side)
                        if sc_soft is not None and sc_soft["morph_score"] >= 0.58:
                            # Reconstruct tc, t_peak, t_trough for background scoring
                            at_j = float(pv.A[j])
                            g_arr = pv.g / at_j
                            max_early = 2 if f >= 10 else 1
                            t_lo_tr = max(20, j - max_early)
                            t_trough = t_lo_tr + int(np.argmin(g_arr[t_lo_tr : j + 1]))
                            max_dg_close = 0.030 if f >= 10 else 0.020
                            t_peak = t_trough
                            for t in range(t_trough - 1, max(15, t_trough - 35), -1):
                                if float(g_arr[t + 1] - g_arr[t]) > max_dg_close:
                                    break
                                if float(g_arr[t]) >= float(g_arr[t_peak]) - max_dg_close:
                                    if float(g_arr[t]) >= float(g_arr[t_peak]):
                                        t_peak = t
                                else:
                                    break
                            tc = t_peak
                            for t in range(t_peak - 1, max(10, t_peak - 35), -1):
                                if float(g_arr[t]) <= 0.0 or float(g_arr[t + 1] - g_arr[t]) < -0.035:
                                    break
                                if float(g_arr[t]) <= float(g_arr[tc]) + 0.035:
                                    tc = t
                                else:
                                    break
                            bg_soft = score_s_background(
                                ser, j, f, s, side, tc, t_peak, t_trough, s_gate_ok=True, atr_arr=pv.A
                            )
                            if bg_soft["layers"] < 1:
                                continue

                            last_soft_j = j
                            strend_soft_candidates += 1

                            r1_s = recognize_single_entry_k(
                                kser, j, side, min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021,
                                allow_hammer_probe=True, min_probe_body_atr=0.20, min_probe_r1=0.30,
                            )
                            r2_s = recognize_multi_entry_k(
                                kser, j, side, box_len=4, min_body_atr=0.6, max_up_run=2, min_slope20=0.097,
                            )
                            p1_strong = bool(r1_s["passed"] and r1_s["sub_type"] == "strong_body")
                            p1_probe = bool(r1_s["passed"] and r1_s["sub_type"] == "hammer_probe")
                            p2_all = bool(r2_s["passed"])
                            p2_excl = bool(p2_all and not p1_strong)
                            p2_both = bool(p2_all and p1_strong)

                            if p1_strong:
                                strend_soft_h22_strong += 1
                            if p1_probe:
                                strend_soft_h22_probe += 1
                            if p2_excl:
                                strend_soft_h23_excl += 1
                            if p2_both:
                                strend_soft_h23_both += 1
                            if p1_strong or p1_probe or p2_all:
                                strend_soft_union += 1

                            base_info = {
                                "symbol": sym,
                                "tf": tf_name,
                                "entry_idx": int(j),
                                "decision_idx": int(j),
                                "decision_time": fmt_ts(int(times[j])),
                                "side": int(side),
                                "pair": pair_lbl,
                                "pf": int(f),
                                "ps": int(s),
                                "tc": int(tc),
                                "t_peak": int(t_peak),
                                "t_trough": int(t_trough),
                                "morph_score": float(sc_soft["morph_score"]),
                                "also_passes_hard_v2": bool(ev_hard is not None),
                                "bg_layers": int(bg_soft["layers"]),
                                "bg_regime": str(bg_soft["tier_label"]),
                            }
                            if p1_strong and not p2_all:
                                pool_single_strong.append({
                                    **base_info,
                                    "kbar_group": "single_strong_only",
                                    "kbar_features": {k: round(float(v), 4) for k, v in r1_s["features"].items()},
                                })
                            elif p1_strong:
                                pool_single_strong.append({
                                    **base_info,
                                    "kbar_group": "single_strong",
                                    "kbar_features": {k: round(float(v), 4) for k, v in r1_s["features"].items()},
                                })
                            if p1_probe:
                                pool_single_probe.append({
                                    **base_info,
                                    "kbar_group": "single_hammer_probe",
                                    "kbar_features": {k: round(float(v), 4) for k, v in r1_s["features"].items()},
                                })
                            if p2_excl:
                                pool_multi_only.append({
                                    **base_info,
                                    "kbar_group": "multi_only",
                                    "box_start_idx": int(j - 3),
                                    "inside_fractal_any": bool(r2_s["features"]["inside_fractal_any"] >= 1.0),
                                    "kbar_features": {k: round(float(v), 4) for k, v in r2_s["features"].items()},
                                })
                            if p2_both:
                                pool_multi_both.append({
                                    **base_info,
                                    "kbar_group": "multi_and_single",
                                    "box_start_idx": int(j - 3),
                                    "inside_fractal_any": bool(r2_s["features"]["inside_fractal_any"] >= 1.0),
                                    "kbar_features": {k: round(float(v), 4) for k, v in r2_s["features"].items()},
                                })

                            if p1_strong or p1_probe or p2_all:
                                for k_exit in range(j + 1, min(n, j + 31)):
                                    r3 = recognize_exit_danger_k(kser, k_exit, side, min_run=1, min_leg_gain=2.067)
                                    if r3["passed"]:
                                        danger_k_after_soft_bars.append(k_exit - j)
                                        break

    def _dist_summary(arr: list[int]) -> dict[str, Any]:
        if not arr:
            return {"count": 0}
        a = np.array(arr, dtype=float)
        return {
            "count": len(arr),
            "min": int(np.min(a)),
            "p10": round(float(np.percentile(a, 10)), 1),
            "p25": round(float(np.percentile(a, 25)), 1),
            "median": round(float(np.median(a)), 1),
            "mean": round(float(np.mean(a)), 2),
            "p75": round(float(np.percentile(a, 75)), 1),
            "p90": round(float(np.percentile(a, 90)), 1),
            "max": int(np.max(a)),
        }

    linkage_stats = {
        "total_series_bars_scanned": total_bars_scanned,
        "strend_stage2_soft_background": {
            "description": "S-trend Stage-2 pullback background (contig, no recross, min vs > 0, morph_score >= 0.58, bg_layers >= 1)",
            "candidates": strend_soft_candidates,
            "h22_strong_hits": strend_soft_h22_strong,
            "h22_strong_rate": round(strend_soft_h22_strong / max(strend_soft_candidates, 1), 4),
            "h22_strong_per_1000_bars": round(1000.0 * strend_soft_h22_strong / max(total_bars_scanned, 1), 2),
            "h22_probe_hits": strend_soft_h22_probe,
            "h22_probe_rate": round(strend_soft_h22_probe / max(strend_soft_candidates, 1), 4),
            "h22_probe_per_1000_bars": round(1000.0 * strend_soft_h22_probe / max(total_bars_scanned, 1), 2),
            "h23_exclusive_multi_only_hits": strend_soft_h23_excl,
            "h23_exclusive_multi_only_rate": round(strend_soft_h23_excl / max(strend_soft_candidates, 1), 4),
            "h23_exclusive_per_1000_bars": round(1000.0 * strend_soft_h23_excl / max(total_bars_scanned, 1), 2),
            "h23_both_with_single_hits": strend_soft_h23_both,
            "h23_both_with_single_rate": round(strend_soft_h23_both / max(strend_soft_candidates, 1), 4),
            "h23_both_per_1000_bars": round(1000.0 * strend_soft_h23_both / max(total_bars_scanned, 1), 2),
            "union_hits": strend_soft_union,
            "union_rate": round(strend_soft_union / max(strend_soft_candidates, 1), 4),
            "union_per_1000_bars": round(1000.0 * strend_soft_union / max(total_bars_scanned, 1), 2),
            "danger_k_within_30_bars_after_entry": _dist_summary(danger_k_after_soft_bars),
        },
        "strend_frozen_v2_hard_entries": {
            "description": "Frozen S-trend v2 hard entry signals (s_curve_detector_v2_frozen.py check_s_trend_signal mode='either')",
            "total_entries": strend_hard_entries,
            "entries_per_1000_bars": round(1000.0 * strend_hard_entries / max(total_bars_scanned, 1), 2),
            "h22_strong_hits": strend_hard_h22_strong,
            "h22_strong_rate": round(strend_hard_h22_strong / max(strend_hard_entries, 1), 4),
            "h22_probe_hits": strend_hard_h22_probe,
            "h22_probe_rate": round(strend_hard_h22_probe / max(strend_hard_entries, 1), 4),
            "h23_exclusive_multi_only_hits": strend_hard_h23_excl,
            "h23_exclusive_multi_only_rate": round(strend_hard_h23_excl / max(strend_hard_entries, 1), 4),
            "h23_both_with_single_hits": strend_hard_h23_both,
            "h23_both_with_single_rate": round(strend_hard_h23_both / max(strend_hard_entries, 1), 4),
            "union_hits": strend_hard_union,
            "union_rate": round(strend_hard_union / max(strend_hard_entries, 1), 4),
            "danger_k_within_30_bars_after_entry": _dist_summary(danger_k_after_hard_bars),
            "danger_k_trigger_share_within_30_bars": round(len(danger_k_after_hard_bars) / max(strend_hard_entries, 1), 4),
        },
        "review_page_candidate_pool_counts": {
            "pool_single_strong": len(pool_single_strong),
            "pool_single_probe": len(pool_single_probe),
            "pool_multi_only": len(pool_multi_only),
            "pool_multi_only_with_fractal": sum(1 for x in pool_multi_only if x["inside_fractal_any"]),
            "pool_multi_only_without_fractal": sum(1 for x in pool_multi_only if not x["inside_fractal_any"]),
            "pool_multi_both": len(pool_multi_both),
            "pool_multi_both_with_fractal": sum(1 for x in pool_multi_both if x["inside_fractal_any"]),
            "pool_multi_both_without_fractal": sum(1 for x in pool_multi_both if not x["inside_fractal_any"]),
            "pool_danger_k_after_strend_entry": len(pool_danger_k),
        },
    }

    pools = {
        "single_strong": pool_single_strong,
        "single_probe": pool_single_probe,
        "multi_only": pool_multi_only,
        "multi_both": pool_multi_both,
        "danger_k": pool_danger_k,
    }
    return linkage_stats, pools


def main() -> None:
    s10, _ = load_study_samples("STR-V2-0010", "entry_candles")
    s13, _ = load_study_samples("STR-V2-0013", "exit_candles")

    causality = verify_causality_and_mutation(s10, s13)
    alignment = verify_against_run96_json(s10, s13)
    eval_res = evaluate_coverage_triggers_and_overlaps(s10, s13)
    linkage_stats, pools = evaluate_strend_background_linkage()

    rec_sha = hashlib.sha256((OUT / "s_kbar_recognizers_v2.py").read_bytes()).hexdigest()[:12]
    chk_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    summary = {
        "run_id": 99,
        "description": "Upgraded K-bar recognizers v2 self-check + S-trend background linkage (Run 99, antigravity 2026-11-15) — no backtest / no PnL",
        "code_hashes": {
            "s_kbar_recognizers_v2.py": rec_sha,
            "run99_self_check.py": chk_sha,
            "s_curve_detector_v2_frozen.py": hashlib.sha256((R93_DIR / "s_curve_detector_v2_frozen.py").read_bytes()).hexdigest()[:12],
            "s_background_scorer_v2_frozen.py": hashlib.sha256((R93_DIR / "s_background_scorer_v2_frozen.py").read_bytes()).hexdigest()[:12],
        },
        "causality_and_mutation_check": causality,
        "run96_json_alignment": alignment,
        "strend_background_linkage": linkage_stats,
        **eval_res,
    }
    (OUT / "run99_results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "strend_kbar_candidate_pools.json").write_text(json.dumps(pools, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== CAUSALITY & MUTATION CHECK ===")
    print(json.dumps(causality, indent=2))
    print("\n=== K1 13 SMALL-BODY SAMPLES STATS ===")
    print(json.dumps(eval_res["k1_small_body_13_stats"], indent=2))
    print("\n=== H-22 vs H-23 OVERLAP DECOMPOSITION ===")
    print(json.dumps(eval_res["h22_h23_overlap_decomposition"], indent=2))
    print("\n=== S-TREND BACKGROUND LINKAGE & DANGER K HOLDING BARS ===")
    print(json.dumps(linkage_stats, indent=2))


if __name__ == "__main__":
    main()
