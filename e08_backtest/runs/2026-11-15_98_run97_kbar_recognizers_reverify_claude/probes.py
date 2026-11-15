"""Run 98 probes on the Run 97 K-bar recognizers (Claude, 2026-11-15). No PnL anywhere.

P1  Signal-anchored truncation on FULL feature dicts (not only pass/fail), every sample bar
    plus random bars on every sample chart, all three extractors, plus a deliberate-bug test.
P2  Does the "multi-bar" baseline depend on the box at all? (pass for box_len 2..6)
P3  Overlap of baseline hits: single-bar (R1) vs multi-bar (R2), on all STR-V2-0010 charts.
P4  Same decision bar used by both a K1 sample and a K>=2 sample.
P5  Report text vs JSON: numbers in the hard-coded "key finding" paragraph.
"""
from __future__ import annotations

import json
import math
import random
import re
from pathlib import Path

import numpy as np

from s_kbar_recognizers import (
    extract_exit_danger_features,
    extract_multi_entry_features,
    extract_single_entry_features,
    prepare_kbar_series,
    recognize_multi_entry_k,
    recognize_single_entry_k,
)
from self_check_recognizers import load_study_samples

OUT = Path(__file__).resolve().parent
RUN97 = next(OUT.parent.glob("2026-11-15_97_*"))
SEED = 2026111598
START_BAR = 35
RANDOM_BARS_PER_CHART = 40


def same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if a.keys() != b.keys():
        return False
    for k in a:
        x, y = float(a[k]), float(b[k])
        if math.isnan(x) and math.isnan(y):
            continue
        if x != y:
            return False
    return True


def trunc(ch: dict, e: int) -> dict:
    return prepare_kbar_series(ch["o"][: e + 1], ch["h"][: e + 1], ch["l"][: e + 1], ch["c"][: e + 1])


def p1(s10, s13) -> dict:
    rng = random.Random(SEED)
    charts = {}
    for s in s10 + s13:
        charts[s["chart_sha"]] = s["_ch"]
    points = [(s["_ch"], s["e"], s["d"], s["a"]) for s in s10 + s13]
    for sha in sorted(charts):
        ch = charts[sha]
        n = len(ch["c"])
        if n <= START_BAR + 1:
            continue
        for _ in range(RANDOM_BARS_PER_CHART):
            e = rng.randrange(START_BAR, n)
            points.append((ch, e, rng.choice((1, -1)), None))
    checked = mism = 0
    bug_checked = bug_caught = 0
    for ch, e, d, a in points:
        if e < START_BAR:
            continue
        t = trunc(ch, e)
        pairs = [
            (extract_single_entry_features(ch, e, d), extract_single_entry_features(t, e, d)),
            (extract_multi_entry_features(ch, e, d, box_len=4), extract_multi_entry_features(t, e, d, box_len=4)),
            (extract_exit_danger_features(ch, e, d), extract_exit_danger_features(t, e, d)),
        ]
        if a is not None and e - a + 1 >= 2:
            pairs.append((
                extract_multi_entry_features(ch, e, d, start_idx=a),
                extract_multi_entry_features(t, e, d, start_idx=a),
            ))
        for full, cut in pairs:
            checked += 1
            if not same(full, cut):
                mism += 1
        # Deliberate bug: a "feature" that peeks one bar ahead must be caught by the same test.
        if e + 1 < len(ch["c"]):
            bug_checked += 1
            peek_full = float(ch["c"][e + 1] > ch["c"][e])
            peek_cut = float("nan") if e + 1 >= len(t["c"]) else float(t["c"][e + 1] > t["c"][e])
            if not (peek_full == peek_cut):
                bug_caught += 1
    return {
        "points": len(points),
        "feature_dict_comparisons": checked,
        "mismatches": mism,
        "deliberate_bug_checked": bug_checked,
        "deliberate_bug_caught": bug_caught,
    }


def p2(s10) -> dict:
    charts = {s["chart_sha"]: s["_ch"] for s in s10}
    bars = diff = 0
    for sha in sorted(charts):
        ch = charts[sha]
        for e in range(START_BAR, len(ch["c"])):
            for d in (1, -1):
                base = recognize_multi_entry_k(ch, e, d, box_len=4, return_features_on_fail=False)["passed"]
                for bl in (2, 3, 5, 6):
                    bars += 1
                    if recognize_multi_entry_k(ch, e, d, box_len=bl, return_features_on_fail=False)["passed"] != base:
                        diff += 1
    return {"bar_dir_boxlen_checks": bars, "pass_changed_by_box_len": diff}


def p3(s10) -> dict:
    charts = {s["chart_sha"]: (s["_ch"], s["tf"]) for s in s10}
    tot = {"bars": 0, "r1": 0, "r2": 0, "both": 0}
    by_tf: dict[str, dict[str, int]] = {}
    for sha in sorted(charts):
        ch, tf = charts[sha]
        b = by_tf.setdefault(tf, {"bars": 0, "r1": 0, "r2": 0, "both": 0})
        for e in range(START_BAR, len(ch["c"])):
            for d in (1, -1):
                h1 = recognize_single_entry_k(ch, e, d, return_features_on_fail=False)["passed"]
                h2 = recognize_multi_entry_k(ch, e, d, return_features_on_fail=False)["passed"]
                for t in (tot, b):
                    t["r1"] += h1
                    t["r2"] += h2
                    t["both"] += h1 and h2
            tot["bars"] += 1
            b["bars"] += 1

    def rates(t: dict) -> dict:
        return {
            **t,
            "share_of_r1_also_r2": round(t["both"] / t["r1"], 4) if t["r1"] else None,
            "share_of_r2_also_r1": round(t["both"] / t["r2"], 4) if t["r2"] else None,
            "r2_only": t["r2"] - t["both"],
            "r1_only": t["r1"] - t["both"],
            "union_per_1000_bars": round(1000.0 * (t["r1"] + t["r2"] - t["both"]) / t["bars"], 2) if t["bars"] else None,
        }

    return {"all": rates(tot), "by_tf": {tf: rates(v) for tf, v in sorted(by_tf.items())}}


def p4(s10) -> dict:
    k1 = {(s["chart_sha"], s["e"], s["d"]): s["full_id"] for s in s10 if s["n"] == 1}
    shared = []
    for s in s10:
        if s["n"] >= 2:
            key = (s["chart_sha"], s["e"], s["d"])
            if key in k1:
                shared.append([k1[key], s["full_id"]])
    return {
        "k1_samples": len([s for s in s10 if s["n"] == 1]),
        "kmulti_samples": len([s for s in s10 if s["n"] >= 2]),
        "kmulti_whose_last_bar_is_a_k1_sample": len(shared),
        "pairs": shared,
    }


def p5() -> dict:
    j = json.loads((RUN97 / "self_check_results.json").read_text())
    r1 = j["recognizer_1_single_entry_k"]
    base = next(v for k, v in r1.items() if k.startswith("R1_v1_baseline"))
    raw = next(v for k, v in r1.items() if k.startswith("R1_raw_run96"))
    h19 = next(v for k, v in r1.items() if "R1_in_0.1_0.5" in k)
    text = (RUN97 / "report.md").read_text()
    para = next(l for l in text.splitlines() if l.startswith("> **关键发现"))
    in_text = [float(x) for x in re.findall(r"`(\d+\.\d+)‰`", para)]
    body_only = sorted(
        m["features"]["t_body"] for m in base["missed_all_67"] if m["reason"] == "t_body<0.6"
    )
    claimed = re.search(r"`t_body` 落在 `([\d.]+) ~ ([\d.]+) ATR`", para)
    return {
        "paragraph_body_range_claimed": [float(claimed.group(1)), float(claimed.group(2))] if claimed else None,
        "json_missed_only_by_body": {"n": len(body_only), "min": body_only[0], "max": body_only[-1]},
        "paragraph_per_1000_numbers": in_text,
        "json_same_dir_per_1000": {
            "baseline": base["trigger_rate_per_1000"]["same_dir_per_1000"],
            "raw": raw["trigger_rate_per_1000"]["same_dir_per_1000"],
            "baseline+R1_in": h19["trigger_rate_per_1000"]["same_dir_per_1000"],
            "baseline+R1_in_bidir": h19["trigger_rate_per_1000"]["bidir_per_1000"],
        },
    }


def main() -> None:
    s10, _ = load_study_samples("STR-V2-0010", "entry_candles")
    s13, _ = load_study_samples("STR-V2-0013", "exit_candles")
    out = {
        "run_id": 98,
        "note": "Probes on Run 97 recognizers. Recognition checks only, no PnL.",
        "seed": SEED,
        "samples": {"STR-V2-0010": len(s10), "STR-V2-0013": len(s13)},
        "p1_truncation_full_features": p1(s10, s13),
        "p4_shared_decision_bar": p4(s10),
        "p5_report_text_vs_json": p5(),
        "p3_overlap_r1_r2": p3(s10),
        "p2_multi_baseline_box_dependence": p2(s10),
    }
    (OUT / "probes.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    for k in ("p1_truncation_full_features", "p2_multi_baseline_box_dependence"):
        print(k, out[k])
    print("p3 all", out["p3_overlap_r1_r2"]["all"])
    print("p4", {k: v for k, v in out["p4_shared_decision_bar"].items() if k != "pairs"})
    print("p5", out["p5_report_text_vs_json"])


if __name__ == "__main__":
    main()
