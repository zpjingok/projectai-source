"""Self-check script for the 3 independent K-bar recognizers (Run 97, antigravity 2026-11-15).

Verifies:
1. Bit-for-bit feature alignment with Claude's Run 96 `route_entry.json` (120 records) and `route_exit.json` (40 records).
2. Zero lookahead (strictly causal `<= e` truncation + future-bar mutation test).
3. Sample coverage on `STR-V2-0010` (Single `K1` n=67 / Run96 n=58; Multi `K>=2` n=75 / Run96 n=62)
   and `STR-V2-0013` (Danger K n=52 / Counter-last n=48 / Run96 n=40 / Run96 K>3 n=31),
   broken down by timeframe, with full `STR-V2-xxxx/S-xxxx` list of missed samples and reasons.
4. Trigger rate per 1,000 bars (`@每千根`) on the charts where the samples reside
   (reported both for sample-direction `(chart, d)` and bi-directional `d in (+1, -1)`).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from s_kbar_recognizers import (
    extract_exit_danger_features,
    extract_multi_entry_features,
    extract_single_entry_features,
    prepare_kbar_series,
    recognize_exit_danger_k,
    recognize_multi_entry_k,
    recognize_single_entry_k,
)

ROOT = Path(__file__).resolve().parents[3]
OBJ = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
RUN96 = ROOT / "e08_backtest" / "runs" / "2026-11-15_96_k_tag_routes_claude"
OUT = Path(__file__).resolve().parent

TF_ORDER = ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "3d", "4d", "5d"]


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


def verify_causality(s10: list[dict], s13: list[dict]) -> dict:
    """Verify that truncating series at `e` or mutating bars `> e` produces 0 difference."""
    checked = 0
    mismatches = 0
    for s in s10[:30]:
        ch = s["_ch"]
        e, a, d = s["e"], s["a"], s["d"]
        if e < 25:
            continue
        r1_full = recognize_single_entry_k(ch, e, d)
        r2_full = recognize_multi_entry_k(ch, e, d, start_idx=a if s["n"] >= 2 else max(0, e - 3))
        # Mutate future bars > e
        o_m, h_m, l_m, c_m = ch["o"].copy(), ch["h"].copy(), ch["l"].copy(), ch["c"].copy()
        if e + 1 < len(c_m):
            o_m[e + 1 :] = 999999.0
            h_m[e + 1 :] = 1999999.0
            l_m[e + 1 :] = 1.0
            c_m[e + 1 :] = 1500000.0
        ch_mut = prepare_kbar_series(o_m[: e + 1], h_m[: e + 1], l_m[: e + 1], c_m[: e + 1])
        r1_trunc = recognize_single_entry_k(ch_mut, e, d)
        r2_trunc = recognize_multi_entry_k(ch_mut, e, d, start_idx=a if s["n"] >= 2 else max(0, e - 3))
        if r1_full["passed"] != r1_trunc["passed"] or r2_full["passed"] != r2_trunc["passed"]:
            mismatches += 1
        checked += 1

    for s in s13[:20]:
        ch = s["_ch"]
        e, d = s["e"], s["d"]
        if e < 25:
            continue
        r3_full = recognize_exit_danger_k(ch, e, d)
        o_m, h_m, l_m, c_m = ch["o"].copy(), ch["h"].copy(), ch["l"].copy(), ch["c"].copy()
        ch_mut = prepare_kbar_series(o_m[: e + 1], h_m[: e + 1], l_m[: e + 1], c_m[: e + 1])
        r3_trunc = recognize_exit_danger_k(ch_mut, e, d)
        if r3_full["passed"] != r3_trunc["passed"]:
            mismatches += 1
        checked += 1

    return {"checked_samples": checked, "mismatches": mismatches}


def verify_against_run96_json(s10: list[dict], s13: list[dict]) -> dict:
    """Verify bit-for-bit feature and hit-rate match against Run 96 `route_entry.json` and `route_exit.json`."""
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


def evaluate_coverage_and_triggers(s10: list[dict], s13: list[dict]) -> dict:
    re_json = json.loads((RUN96 / "route_entry.json").read_text())
    rx_json = json.loads((RUN96 / "route_exit.json").read_text())
    re_event_map = {r["full_id"]: r["event"] for r in re_json["records"]}
    rx_event_map = {r["full_id"]: r["event"] for r in rx_json["records"]}

    k1_samples = [s for s in s10 if s["n"] == 1]
    kmulti_samples = [s for s in s10 if s["n"] >= 2]

    # Unique charts in STR-V2-0010 and STR-V2-0013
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
        # 1. Sample-direction scan (on each unique (chart_sha, d))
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

        # 2. Bi-directional scan (d=+1 or d=-1 on each unique chart_sha, on all 0010 charts)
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
    # 1. Recognizer 1 (H-22 Single-Bar Entry K) configurations
    # ========================================================================
    r1_configs = {
        "R1_v1_baseline (body>=0.6, R4<=0.086, sl20>=0.021)": dict(
            min_body_atr=0.6, max_t_R4=0.086, min_slope20=0.021
        ),
        "R1_raw_run96 (body>0, R4<=0.086, sl20>=0.021)": dict(
            min_body_atr=0.0, max_t_R4=0.086, min_slope20=0.021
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

        ev_mean, ev_hit, ev_tot = event_mean(r96_hits, re_event_map)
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

    # ========================================================================
    # 2. Recognizer 2 (H-23 Multi-Bar Entry K Group) configurations
    # ========================================================================
    r2_configs = {
        "R2_v1_baseline (body>=0.6, up_run<=2, sl20>=0.097)": dict(
            min_body_atr=0.6, max_up_run=2, min_slope20=0.097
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
                        for k in ("t_body", "up_run", "slope20", "slope10", "t_share", "b_R1", "fan", "close_above_ma", "inside_fractal_any")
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

        ev_mean, ev_hit, ev_tot = event_mean(r96_hits, re_event_map)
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
        "recognizer_1_single_entry_k": r1_results,
        "recognizer_2_multi_entry_k": r2_results,
        "recognizer_3_exit_danger_k": r3_results,
    }


def main() -> None:
    s10, _ = load_study_samples("STR-V2-0010", "entry_candles")
    s13, _ = load_study_samples("STR-V2-0013", "exit_candles")

    causality = verify_causality(s10, s13)
    alignment = verify_against_run96_json(s10, s13)
    eval_res = evaluate_coverage_and_triggers(s10, s13)

    summary = {
        "run_id": 97,
        "description": "Self-check of 3 independent K-bar recognizers (H-22, H-23, H-24) on STR-V2-0010 (142) and STR-V2-0013 (52) — no backtest / no PnL",
        "causality_check": causality,
        "run96_json_alignment": alignment,
        **eval_res,
    }
    (OUT / "self_check_results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))

    print("=== CAUSALITY & ALIGNMENT ===")
    print("Causality:", causality)
    print("Run 96 JSON alignment:", alignment)

    print("\n=== RECOGNIZER 1: SINGLE-BAR ENTRY K (H-22) ===")
    for k, v in eval_res["recognizer_1_single_entry_k"].items():
        a67 = v["all_67"]
        r58 = v["run96_58"]
        tr = v["trigger_rate_per_1000"]
        print(
            f"  {k:55s} | All67: {a67['hit']:2d}/{a67['total']} ({a67['rate']:.1%}) | "
            f"R96_58: {r58['hit']:2d}/{r58['total']} ({r58['sample_rate']:.1%}, ev {r58['event_weighted_rate']:.1%}) | "
            f"@1000同向: {tr['same_dir_per_1000']:5.1f}‰  @1000双向: {tr['bidir_per_1000']:5.1f}‰"
        )

    print("\n=== RECOGNIZER 2: MULTI-BAR ENTRY K GROUP (H-23) ===")
    for k, v in eval_res["recognizer_2_multi_entry_k"].items():
        a75 = v["all_75"]
        r62 = v["run96_62"]
        tr = v["trigger_rate_per_1000"]
        print(
            f"  {k:65s} | All75: {a75['hit']:2d}/{a75['total']} ({a75['rate']:.1%}) | "
            f"R96_62: {r62['hit']:2d}/{r62['total']} ({r62['sample_rate']:.1%}, ev {r62['event_weighted_rate']:.1%}) | "
            f"@1000同向: {tr['same_dir_per_1000']:5.1f}‰  @1000双向: {tr['bidir_per_1000']:5.1f}‰"
        )

    print("\n=== RECOGNIZER 3: EXIT / DANGER K (H-24) ===")
    for k, v in eval_res["recognizer_3_exit_danger_k"].items():
        a52 = v["all_52"]
        c48 = v["counter_last_48"]
        r40 = v["run96_40"]
        r31 = v["run96_kgt3_31"]
        tr = v["trigger_rate_per_1000"]
        print(
            f"  {k:52s} | All52: {a52['hit']:2d}/{a52['total']} ({a52['rate']:.1%}) | "
            f"Cnt48: {c48['hit']:2d}/{c48['total']} ({c48['rate']:.1%}) | "
            f"R96_40: {r40['hit']:2d}/{r40['total']} (ev {r40['event_weighted_rate']:.1%}) | "
            f"R96_K>3_31: {r31['hit']:2d}/{r31['total']} (ev {r31['event_weighted_rate']:.1%}) | "
            f"@1000同向: {tr['same_dir_per_1000']:5.1f}‰  @1000双向: {tr['bidir_per_1000']:5.1f}‰"
        )


if __name__ == "__main__":
    main()
