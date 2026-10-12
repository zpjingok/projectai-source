"""Describe frozen holdout matches without changing or tuning the candidate."""
from __future__ import annotations
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
STRATEGY = PROJECT / "STR-V2-0006_入场研究_S2-M35M60"
sys.path.insert(0, str(PROJECT.parent / "research-ui"))
from quality import research_admission, window_quality
from snapshot_resolver import load_verified_snapshot, canonical_snapshot_bytes

ROOT = HERE / "平台验收" / "隔离运行" / "20261011T011647" / "store" / "STR-V2-0006_隔离验收_S2-M35M60" / "系统记录"
RUN = "R-20261010T171659.056272Z-e5b3c3eb"
SCAN = ROOT / "scans" / RUN
DATASET_ID = "tianqin:KQ.i@CFFEX.IM:30m:b9d1a5158053d6e6293e"

def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))

def describe(bars, hit, horizons=(5, 10)):
    i = int(hit["signal_index"])
    if i < 0 or i >= len(bars) or hit.get("signal_time") != bars[i].get("time"):
        raise ValueError("match time/index does not point to frozen bar")
    base = bars[i]
    c0 = float(base["close"])
    item = {"signal_time_key": hit["signal_time"], "source_time": hit.get("signal_source_time"),
            "signal_index": i, "close_at_confirmation": c0,
            "stage_lengths": [s["box"]["end_index"] - s["box"]["start_index"] + 1 for s in hit["process_stages"]],
            "quality_flags": hit.get("quality_flags", [])}
    for h in horizons:
        key = f"h{h}"
        ok, reason = window_quality(bars, i, i+h, research_context=True)
        win = bars[i+1:i+h+1]
        if len(win) != h or not ok:
            item[key] = {"available": False, "reason": reason or "fewer than h following bars"}
            continue
        c_h = float(win[-1]["close"])
        lo = min(float(b["low"]) for b in win)
        hi = max(float(b["high"]) for b in win)
        item[key] = {"available": True, "end_source_time": win[-1].get("source_time"), "bars": h,
                     "short_close_change_points": c0-c_h,
                     "short_close_change_pct": (c0-c_h)/c0*100,
                     "low_side_signed_extension_points": c0-lo,
                     "low_side_signed_extension_pct": (c0-lo)/c0*100,
                     "high_side_signed_extension_points": hi-c0,
                     "high_side_signed_extension_pct": (hi-c0)/c0*100}
    return item

def main():
    manifest = read(SCAN / "manifest.json")
    matches = read(SCAN / "matches.json")
    dataset = read(SCAN / "datasets" / "D-001.json")
    if manifest.get("status") != "completed" or manifest.get("rule_id") != "str-v2-0006-s2-m35m60-ma10-return" or manifest.get("rule_version") != "v1":
        raise SystemExit("unexpected completed holdout manifest or candidate")
    if dataset.get("dataset_id") != DATASET_ID or dataset.get("timeframe") != "30m":
        raise SystemExit("unexpected frozen dataset identity")
    sample = read(STRATEGY / "系统记录" / "samples" / "S-0001.json")
    verified_path, verified = load_verified_snapshot(PROJECT.parent, STRATEGY, sample)
    if canonical_snapshot_bytes(verified) != canonical_snapshot_bytes(dataset):
        raise SystemExit("isolated D-001 is not canonically identical to load_verified_snapshot")
    admission = research_admission(dataset)
    if not admission.get("allowed"):
        raise SystemExit(f"dataset not admitted for research description: {admission}")
    bars = dataset.get("bars")
    if not isinstance(bars, list) or len(bars) != 8056:
        raise SystemExit("unexpected bar count")
    conflicts = {str(x.get("time")) for x in dataset.get("conflicts", []) if isinstance(x, dict) and x.get("time") is not None}
    if conflicts:
        bars = [{**b, "source_conflict": True} if isinstance(b, dict) and str(b.get("time")) in conflicts else b for b in bars]
    outputs = [describe(bars, m) for m in matches]
    gaps = [outputs[i+1]["signal_index"]-outputs[i]["signal_index"] for i in range(len(outputs)-1)]
    overlap = {str(h): [{"earlier": outputs[i]["source_time"], "later": outputs[i+1]["source_time"], "bar_gap": gaps[i]}
                        for i in range(len(gaps)) if gaps[i] <= h] for h in (5, 10)}
    summary = {"schema": "str-v2-0006.holdout-description/v1", "run_id": manifest["run_id"],
               "rule_id": manifest["rule_id"], "rule_version": manifest["rule_version"],
               "engine_version": manifest["engine_version"], "dataset_id": DATASET_ID,
               "scope_time_key": [manifest["from_time"], manifest["to_time"]],
               "source_scope": ["2026-07-01T09:30:00+08:00", "2026-08-31T14:30:00+08:00"],
               "verified_snapshot_path": str(verified_path), "snapshot_canonical_match": True,
               "research_admission": admission, "diagnostics": manifest["diagnostics"],
               "sequential_signal_index_gaps": gaps, "adjacent_horizon_window_overlaps": overlap,
               "signals": outputs,
               "limitations": ["No human shape labels exist for this holdout; machine matches are not accuracy or precision estimates.",
                               "Neighboring signals have overlapping future windows and are not independent events.",
                               "Historical session quality is flagged for review; this is descriptive close/path measurement, not execution or PnL.",
                               "Signed high/low extensions are not clipped at zero and are not trading MFE/MAE."]}
    out = HERE / "S2-M35M60_holdout_descriptive_metrics.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f"wrote {out}; signals={len(outputs)}; adjacent overlaps h5={len(overlap['5'])}, h10={len(overlap['10'])}")
if __name__ == "__main__": main()

