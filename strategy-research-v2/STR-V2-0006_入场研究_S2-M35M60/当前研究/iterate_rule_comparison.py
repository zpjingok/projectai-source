"""Reproduce S2-M35M60 v1/v2/T locally on immutable anchor windows.

Reads only locked sample revision files, the current reviewed-only projection,
its referenced frozen run datasets, immutable sample snapshots resolved through
snapshot_resolver, and rule/engine source. It never traverses matches.json or
unreviewed feedback. Output is a descriptive development comparison, not a
held-out validation or a trading-performance estimate.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent
STRATEGY = HERE.parent
SYSTEM = STRATEGY / "系统记录"
PROJECT = STRATEGY.parent.parent
STRATEGY_REL = Path("strategy-research-v2") / STRATEGY.name
RESEARCH_UI = PROJECT / "research-ui"
sys.path.insert(0, str(RESEARCH_UI))

from process_rule_engine import ENGINE_VERSION, scan_dataset, validate_rule  # noqa: E402
from quality import gap_before_row, parse_flag, research_admission, row_quality  # noqa: E402
from snapshot_resolver import load_verified_snapshot  # noqa: E402


LOCKED_REVISIONS = {
    "S-0001": 4,
    "S-0002": 1,
    "S-0003": 1,
    "S-0004": 2,
    "S-0005": 2,
    "S-0006": 1,
    "S-0007": 1,
}
LOCKED_INDEX_SHA256 = "2c4ddaa63d3b8ae61bdde3486e5c8e952a40733a301e8fd5755caee5877ff71b"
LOCKED_REVIEWED_SNAPSHOT_SHA256 = "d9ffe37891e0e4ed8675c03dc5629d8bc4f70e43451b75f37f35f28d2243d512"
LOCKED_HASHES = {
    "current-evaluated-evidence.json": "d6f5a59edd24620751d6001b9ba3586cf55333c4fa0bca52686d28d8bea28ff0",
    "S-0001.r000004.json": "c3dc5871c4300d7a0ea0603ce0f04f679f50e17ce25413f207cca53dadc03c48",
    "S-0002.r000001.json": "6c2f3a3fb3ee55bdc9c2161f31342901b129a6bda79e5bdbb6dd693642da1217",
    "S-0003.r000001.json": "66467152586a0e29327630a9eac696005663174f932a5461ab717926b906d057",
    "S-0004.r000002.json": "b1f0de44d46c2585aae42b83d04aef2371b0dcc38347dca7b8426eb88a6a8a71",
    "S-0005.r000002.json": "d5e0b37d28f8600834b1e2500f20aa8ee416a9f1671255e964089e2900673991",
    "S-0006.r000001.json": "f4d78dd60184d1f339eb593f39fe25e68b8378dac8e95915c6c1385e73a3788b",
    "S-0007.r000001.json": "52dd92494329ccc14b18bd62204c7c1ce70cf9549de6b613e1bd0365a984da78",
}
LOCKED_REVIEWED = LOCKED_HASHES["current-evaluated-evidence.json"]


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def frozen_ma_series(bars: list[dict], periods=(5, 10, 20, 35, 60)):
    """Strict close SMA with reset on gaps/incomplete/invalid bars; no filling."""
    windows = {p: [] for p in periods}
    previous = {p: None for p in periods}
    out = []
    for i, row in enumerate(bars):
        valid_close = isinstance(row.get("close"), (int, float)) and not isinstance(row.get("close"), bool)
        valid_close = valid_close and row.get("close") == row.get("close") and abs(row["close"]) != float("inf")
        complete = parse_flag(row.get("is_complete"))
        gap = gap_before_row(row)
        row_valid = row_quality(row, research_context=True)[0]
        valid = valid_close and complete is True and row_valid and gap is not None
        point = {"bar_index": i, "time": row.get("time"), "source_time": row.get("source_time"),
                 "close": row.get("close"), "is_complete": row.get("is_complete"), "gap_before": row.get("gap_before"),
                 "valid_completed_bar": valid, "ma": {}, "d_ma": {}}
        for p in periods:
            if gap is not False or not valid:
                windows[p].clear()
            if valid:
                windows[p].append(float(row["close"]))
                if len(windows[p]) > p:
                    windows[p].pop(0)
            ma = sum(windows[p]) / p if valid and len(windows[p]) == p else None
            point["ma"][str(p)] = ma
            # Difference only for adjacent valid completed bars with no boundary.
            point["d_ma"][str(p)] = (ma - previous[p]) if ma is not None and previous[p] is not None and not gap else None
            previous[p] = ma
        out.append(point)
    return out


def make_t_rule(v2: dict) -> dict:
    rule = copy.deepcopy(v2)
    rule["version"] = "v3"
    rule["name"] = "S2-M35M60｜MA10调整后MA5恢复确认（方向镜像，内存比较）"
    rule["description"] = (
        "仅作本轮内存比较：保留v2背景、countermove窗口、质量、去重及多空方向；"
        "resumption额外要求方向归一化MA5 lookback=1斜率大于0。未写入候选规则文件。"
    )
    for stage in rule["stages"]:
        if stage["id"] == "resumption":
            stage["conditions"].append({
                "feature": "ma_slope", "params": {"period": 5, "lookback": 1}, "op": "gt", "threshold": 0
            })
    return rule


def max1_rule(rule: dict) -> dict:
    out = copy.deepcopy(rule)
    for stage in out["stages"]:
        if stage["id"] == "countermove":
            stage["max_bars"] = 1
    return out


def for_direction(rule: dict, direction: str) -> dict:
    out = copy.deepcopy(rule)
    out["directions"] = [direction]
    return out


def crop_for_anchor(dataset: dict, anchor_time: int, before: int = 80, after: int = 3):
    bars = dataset["bars"]
    index = next((i for i, row in enumerate(bars) if row.get("time") == anchor_time), None)
    if index is None:
        return None, None, None
    lo, hi = max(0, index - before), min(len(bars), index + after + 1)
    cropped = {**dataset, "bars": bars[lo:hi]}
    return cropped, index - lo, index


def short_scan(rule: dict, full_dataset: dict, signal_time: int, radius_before: int = 80, radius_after: int = 3):
    crop, local_anchor, absolute_anchor = crop_for_anchor(full_dataset, signal_time, radius_before, radius_after)
    if crop is None:
        return {"anchor_bar_present": False, "signals": [], "errors": []}
    admission = research_admission(full_dataset)
    if not admission["allowed"]:
        return {"anchor_bar_present": True, "admission": admission, "signals": [], "errors": [], "skipped": True}
    validate_rule(rule)
    matches, errors = scan_dataset(rule, crop, quality_context={"admitted": True})
    filtered = []
    for match in matches:
        offset = match["signal_index"] - local_anchor
        if -15 <= offset <= radius_after:
            filtered.append({"signal_time": match["signal_time"], "direction": match.get("direction"), "bar_offset_from_anchor": offset,
                             "overall_range": match.get("overall_range"), "process_stages": match.get("process_stages", [])})
    return {"anchor_bar_present": True, "absolute_anchor_index": absolute_anchor,
            "admission": admission, "signals": filtered, "errors": errors}


def scan_attention_interval(rule: dict, full_dataset: dict, segments: list[dict], anchor_time: int | None):
    """Scan the complete union envelope of all user ma_segments, without calling its end an anchor."""
    start_time = min(x["start_time"] for x in segments)
    end_time = max(x["end_time"] for x in segments)
    bars = full_dataset["bars"]
    start_i = next((i for i, row in enumerate(bars) if row.get("time") == start_time), None)
    end_i = next((i for i, row in enumerate(bars) if row.get("time") == end_time), None)
    if start_i is None or end_i is None or start_i > end_i:
        return {"window_start": start_time, "window_end": end_time, "status": "segment_endpoint_missing_from_frozen_bars", "signals": []}
    lo = max(0, start_i - 80)
    crop = {**full_dataset, "bars": bars[lo:end_i + 1]}
    admission = research_admission(full_dataset)
    if not admission["allowed"]:
        return {"window_start": start_time, "window_end": end_time, "status": "not_admitted", "admission": admission, "signals": []}
    validate_rule(rule)
    matches, errors = scan_dataset(rule, crop, quality_context={"admitted": True})
    anchor_i = next((i for i, row in enumerate(bars) if anchor_time is not None and row.get("time") == anchor_time), None)
    signals = []
    for match in matches:
        absolute_i = lo + match["signal_index"]
        signal_time = match["signal_time"]
        if start_time <= signal_time <= end_time:
            signals.append({"signal_time": signal_time, "direction": match.get("direction"), "source_time": bars[absolute_i].get("source_time"),
                            "bar_index": absolute_i,
                            "offset_from_user_anchor": absolute_i - anchor_i if anchor_i is not None else None,
                            "offset_from_attention_start": absolute_i - start_i,
                            "overall_range": match.get("overall_range"),
                            "process_stages": match.get("process_stages", [])})
    return {"window_start": start_time, "window_end": end_time, "window_start_source_time": bars[start_i].get("source_time"),
            "window_end_source_time": bars[end_i].get("source_time"), "warmup_rows_before_window": start_i - lo,
            "anchor_is_user_provided": anchor_i is not None, "admission": admission, "signals": signals, "errors": errors}


def prefix_reproduction(rule: dict, full_dataset: dict, signal_time: int):
    bars = full_dataset["bars"]
    end = next((i for i, row in enumerate(bars) if row.get("time") == signal_time), None)
    if end is None:
        return {"signal_time": signal_time, "status": "signal_bar_missing"}
    lo = max(0, end - 80)
    crop = {**full_dataset, "bars": bars[lo:end + 1]}
    admission = research_admission(full_dataset)
    if not admission["allowed"]:
        return {"signal_time": signal_time, "status": "not_admitted", "admission": admission}
    matches, errors = scan_dataset(rule, crop, quality_context={"admitted": True})
    return {"signal_time": signal_time, "prefix_ends_at_confirmation_bar": True,
            "reproduced_without_later_bars": any(x["signal_time"] == signal_time for x in matches), "errors": errors}


def mirror_prices(dataset: dict, reflect_constant: float = 100000.0):
    mirrored = copy.deepcopy(dataset)
    mirrored["dataset_id"] = str(dataset.get("dataset_id")) + ":synthetic-price-reflection"
    mirrored["source"] = "synthetic-reflection-of-frozen-development-sample"
    for row in mirrored["bars"]:
        old_low, old_high = float(row["low"]), float(row["high"])
        row["open"] = reflect_constant - float(row["open"])
        row["close"] = reflect_constant - float(row["close"])
        row["low"] = reflect_constant - old_high
        row["high"] = reflect_constant - old_low
    return mirrored


def phase_signature(match: dict):
    return [(s["id"], s["box"].get("start_time"), s["box"].get("end_time")) for s in match.get("process_stages", [])]


def load_locked_inputs():
    idx_path = SYSTEM / "samples" / "current-index.json"
    ev_path = SYSTEM / "history" / "current-evaluated-evidence.json"
    # The index can advance after this iteration is locked. Use its historical
    # digest and frozen revision map below; never expand the input set on rerun.
    current_index = json.loads(idx_path.read_bytes())
    prior_result_path = HERE / "S2-M35M60_iteration_evaluation.json"
    prior = read_json(prior_result_path) if prior_result_path.exists() else {}
    archived_reviewed = prior.get("reviewed_only_snapshot") if prior.get("input_lock", {}).get("reviewed_projection_sha256") == LOCKED_REVIEWED else None
    if archived_reviewed:
        archived_digest = hashlib.sha256(json.dumps(archived_reviewed, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        if archived_digest != LOCKED_REVIEWED_SNAPSHOT_SHA256:
            raise RuntimeError("archived reviewed-only snapshot differs from the locked snapshot")
        evaluated = {"reviewed_count": sum(len(run.get("matches", [])) for run in archived_reviewed),
                     "unreviewed_count": prior.get("input_lock", {}).get("unreviewed_count_excluded"),
                     "runs": archived_reviewed}
    else:
        ev_raw = ev_path.read_bytes()
        if sha_bytes(ev_raw) != LOCKED_REVIEWED:
            raise RuntimeError("reviewed-only projection changed before its reviewed-only snapshot was archived")
        evaluated = json.loads(ev_raw)
    if current_index.get("storage_epoch") != "c1e1f2d91bfa442ea6dfd00e7675e117":
        raise RuntimeError("storage_epoch differs from locked input")
    index = {"storage_epoch": "c1e1f2d91bfa442ea6dfd00e7675e117", "sample_count": len(LOCKED_REVISIONS),
             "locked_index_sha256": LOCKED_INDEX_SHA256}
    samples = {}
    sample_hashes = {}
    for sample_id, revision in LOCKED_REVISIONS.items():
        path = SYSTEM / "samples" / "revisions" / f"{sample_id}.r{revision:06d}.json"
        raw = path.read_bytes()
        digest = sha_bytes(raw)
        if digest != LOCKED_HASHES[path.name]:
            raise RuntimeError(f"immutable sample revision changed: {sample_id} r{revision}")
        samples[sample_id] = (path, json.loads(raw))
        sample_hashes[sample_id] = digest
    if evaluated.get("reviewed_count") != 12:
        raise RuntimeError("reviewed-only projection size differs from locked read")
    return index, evaluated, samples, sample_hashes


def resolve_reviewed_dataset(run: dict, dataset_id: str):
    refs = run.get("dataset_refs", [])
    found = []
    for ref in refs:
        raw_path = ref.get("path") if isinstance(ref, dict) else ref
        if not isinstance(raw_path, str):
            continue
        path = (STRATEGY / Path(raw_path)).resolve()
        if not path.is_file():
            continue
        dataset = read_json(path)
        if dataset.get("dataset_id") == dataset_id:
            found.append((path, dataset))
    if len(found) != 1:
        raise RuntimeError(f"expected one reviewed run dataset ref for {dataset_id}; found {len(found)}")
    manifest_ids = (run.get("manifest") or {}).get("dataset_ids", [])
    metadata_ids = [x.get("dataset_id") for x in run.get("dataset_metadata", []) if isinstance(x, dict)]
    if manifest_ids.count(dataset_id) != 1 or metadata_ids.count(dataset_id) != 1:
        raise RuntimeError(f"dataset identity not uniquely bound by manifest and metadata: {dataset_id}")
    return found[0]


def reviewed_projection_snapshot(evaluated: dict):
    """Persist the 12 reviewed records and their source refs; no unreviewed hit is copied."""
    result = []
    for run in evaluated.get("runs", []):
        matches = []
        for m in run.get("matches", []):
            matches.append({k: m.get(k) for k in (
                "fingerprint", "run_id", "match_id", "rule_id", "rule_version", "dataset_id", "contract_id",
                "symbol", "timeframe", "direction", "signal_time", "signal_source_time", "signal_index",
                "overall_range", "process_stages", "queue_state", "review_revision", "latest_feedback")})
        result.append({"manifest": run.get("manifest"), "rule": run.get("rule"),
                       "dataset_refs": run.get("dataset_refs"), "dataset_metadata": run.get("dataset_metadata"),
                       "matches": matches})
    return result


def main():
    index, evaluated, samples, sample_hashes = load_locked_inputs()
    rv1_dir = SYSTEM / "history" / "research-versions" / "RV-000001"
    v1 = read_json(rv1_dir / "候选规则.json")["rule"]
    v2_envelope_path = HERE / "候选规则.json"
    v2_envelope_bytes = v2_envelope_path.read_bytes()
    v2_envelope = json.loads(v2_envelope_bytes)
    v2 = v2_envelope["rule"]
    t = make_t_rule(v2)
    v1_valid = validate_rule(v1)
    v2_valid = validate_rule(v2)
    t_valid = validate_rule(t)

    rule_sources = {"v1": sha_file(rv1_dir / "候选规则.json"), "v2": sha_bytes(v2_envelope_bytes),
                    "t_memory_only": hashlib.sha256(json.dumps(t, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()}
    engine_hashes = {name: sha_file(RESEARCH_UI / name) for name in
                     ("snapshot_resolver.py", "process_rule_engine.py", "quality.py", "rule_engine.py")}

    sample_results = []
    loaded_snapshots = {}
    for sample_id, (revision_path, sample) in samples.items():
        snapshot_path, dataset = load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
        admission = research_admission(dataset)
        series = frozen_ma_series(dataset["bars"])
        row_i = next((i for i, row in enumerate(dataset["bars"]) if row.get("time") == sample.get("entry_time")), None)
        if row_i is None:
            anchor = None
            signals = {}
            neighbor_rows = []
        else:
            anchor = series[row_i]
            area = list(range(max(0, row_i - 12), min(len(series), row_i + 4)))
            neighbor_rows = []
            for i in area:
                point = dict(series[i])
                point["offset_from_anchor"] = i - row_i
                point["timing_role"] = "post_anchor_observation_only" if i > row_i else "causal_at_or_before_anchor"
                neighbor_rows.append(point)
            direction = sample.get("direction")
            rules = {"v2": for_direction(v2, direction), "T_memory_only": for_direction(t, direction)}
            if direction == "short":
                rules["v1"] = v1
            signals = {name: short_scan(rule, dataset, sample["entry_time"]) for name, rule in rules.items()}
            if direction == "short":
                signals["v2_short_equals_v1_check"] = [x.get("signal_time") for x in signals.get("v2", {}).get("signals", [])] == \
                                                       [x.get("signal_time") for x in signals.get("v1", {}).get("signals", [])]
            # Mechanism check only: reduce countermove's maximum span from 8 to 1.
            reduced = max1_rule(for_direction(v2, direction))
            validate_rule(reduced)
            signals["v2_countermove_max1_diagnostic"] = short_scan(reduced, dataset, sample["entry_time"])
        segs = []
        for seg in sample.get("ma_segments", []):
            segs.append({"period": seg.get("period"), "start_time": seg.get("start_time"), "end_time": seg.get("end_time"),
                         "note": seg.get("note", ""), "quality": seg.get("quality")})
        direction = sample.get("direction")
        attention_rules = {"v2": for_direction(v2, direction), "T_memory_only": for_direction(t, direction),
                           "v2_countermove_max1": max1_rule(for_direction(v2, direction))}
        if direction == "short":
            attention_rules["v1"] = v1
        attention_scan = {name: scan_attention_interval(rule, dataset, sample.get("ma_segments", []), sample.get("entry_time"))
                          for name, rule in attention_rules.items()} if sample.get("ma_segments") else {}
        attention_times = {k: [x["signal_time"] for x in v.get("signals", [])] for k, v in attention_scan.items()}
        if "v2" in attention_times and "v2_countermove_max1" in attention_times:
            attention_scan["max1_mechanism_comparison"] = {
                "same_signal_times_as_max8": attention_times["v2"] == attention_times["v2_countermove_max1"],
                "v2_signal_times": attention_times["v2"], "max1_signal_times": attention_times["v2_countermove_max1"],
                "phase_boxes_differ": {str(time): phase_signature(next(x for x in attention_scan["v2"]["signals"] if x["signal_time"] == time)) !=
                                        phase_signature(next(x for x in attention_scan["v2_countermove_max1"]["signals"] if x["signal_time"] == time))
                                        for time in set(attention_times["v2"]) & set(attention_times["v2_countermove_max1"])}
            }
        sample_results.append({
            "sample_id": sample_id, "revision": sample["revision"], "immutable_revision_path": str(revision_path.relative_to(STRATEGY)),
            "revision_sha256": sample_hashes[sample_id], "contract_id": sample["contract_id"], "timeframe": sample["timeframe"],
            "direction": sample.get("direction"), "entry_time": sample.get("entry_time"), "outcome_original": sample.get("outcome"),
            "category_original": sample.get("category"), "feature_cutoff": sample.get("feature_cutoff"),
            "note": sample.get("note", ""), "ma_segments": segs,
            "freeze": {"snapshot_resolved_path": str(snapshot_path), "snapshot_canonical_sha256": hashlib.sha256(
                json.dumps(dataset, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(),
                "bar_count": len(dataset["bars"]), "source": dataset.get("source"), "status": dataset.get("status"),
                "review_flags": dataset.get("review_flags", []), "research_admission": admission},
            "anchor": anchor,
            "anchor_scan": signals,
            "full_attention_window_scan": attention_scan,
            "anchor_neighborhood_close_ma_deltas": neighbor_rows,
        })
        loaded_snapshots[sample_id] = (dataset, snapshot_path)

    # Minimal causal checks use only representative development-window signals.
    prefixes = []
    for sample_id, rule_key in (("S-0001", "v1"), ("S-0004", "v2"), ("S-0006", "T_memory_only")):
        sample_obj = samples[sample_id][1]
        dataset = loaded_snapshots[sample_id][0]
        row = next(x for x in sample_results if x["sample_id"] == sample_id)
        if sample_id == "S-0004":
            candidates = row.get("anchor_scan", {}).get(rule_key, {}).get("signals", [])
            chosen = next((x for x in candidates if x["bar_offset_from_anchor"] >= 0), None)
        else:
            focus_hits = row.get("full_attention_window_scan", {}).get(rule_key, {}).get("signals", [])
            chosen = next((x for x in focus_hits if x["direction"] == sample_obj["direction"]), None)
        if chosen:
            chosen_rule = {"v1": v1, "v2": v2, "T_memory_only": t}[rule_key]
            prefixes.append({"sample_id": sample_id, "rule": rule_key, **prefix_reproduction(
                for_direction(chosen_rule, sample_obj["direction"]), dataset, chosen["signal_time"])})

    # One synthetic reflection checks direction normalization symmetry only.
    mirror_source = samples["S-0001"][1]
    mirror_dataset = loaded_snapshots["S-0001"][0]
    mirror_original = scan_attention_interval(for_direction(v2, "short"), mirror_dataset,
                                              mirror_source["ma_segments"], mirror_source.get("entry_time"))
    synthetic = mirror_prices(mirror_dataset)
    mirror_reflected = scan_attention_interval(for_direction(v2, "long"), synthetic,
                                               mirror_source["ma_segments"], mirror_source.get("entry_time"))
    original_times = [x["signal_time"] for x in mirror_original.get("signals", [])]
    reflected_times = [x["signal_time"] for x in mirror_reflected.get("signals", [])]

    # Re-run only the 12 observations already present in the reviewed-only projection.
    reviewed_results = []
    classifications = Counter()
    fp_seen = Counter()
    for run in evaluated.get("runs", []):
        for match in run.get("matches", []):
            fp = match.get("fingerprint")
            fp_seen[fp] += 1
            fb = match.get("latest_feedback") or {}
            fit = fb.get("pattern_fit")
            if fit in ("match", "mismatch", "uncertain"):
                shape_class = fit
            else:
                shape_class = "no_shape_rating_outcome_only_or_unrated"
            classifications[shape_class] += 1
            path, dataset = resolve_reviewed_dataset(run, match.get("dataset_id"))
            admission = research_admission(dataset)
            scan = short_scan(for_direction(v1, match["direction"]), dataset, match["signal_time"])
            tscan = short_scan(for_direction(t, match["direction"]), dataset, match["signal_time"])
            one = short_scan(max1_rule(for_direction(v1, match["direction"])), dataset, match["signal_time"])
            v1_exact = any(x["signal_time"] == match["signal_time"] for x in scan.get("signals", []))
            t_exact = any(x["signal_time"] == match["signal_time"] for x in tscan.get("signals", []))
            reviewed_results.append({
                "fingerprint": fp, "source_run_id": match.get("run_id"), "match_id": match.get("match_id"),
                "contract_id": match.get("contract_id"), "timeframe": match.get("timeframe"), "direction": match.get("direction"),
                "signal_time": match.get("signal_time"), "feedback_revision": fb.get("revision"),
                "pattern_fit": fit, "outcome": fb.get("outcome"), "shape_axis_class": shape_class,
                "original_frozen_dataset": str(path.relative_to(PROJECT)), "dataset_sha256": sha_file(path),
                "dataset_identity_verification": "unique D-ref file whose dataset_id matches the reviewed match, manifest.dataset_ids, and dataset_metadata; no independent checksum was provided by the refs/manifest",
                "dataset_id": dataset.get("dataset_id"), "admission": admission,
                "v1_original_time_reproduced": v1_exact, "T_original_time_reproduced": t_exact,
                "v1_nearby_signals": scan.get("signals"), "T_nearby_signals": tscan.get("signals"),
                "v1_countermove_max1_nearby_signals": one.get("signals"),
            })

    # Calendar-time overlap of user-marked spans on the same underlying contract.
    overlap_audit = []
    for i, (a_id, (_, a)) in enumerate(samples.items()):
        for b_id, (_, b) in list(samples.items())[i + 1:]:
            if a["contract_id"].split(":")[-1] != b["contract_id"].split(":")[-1]:
                continue
            for x in a.get("ma_segments", []):
                for y in b.get("ma_segments", []):
                    lo = max(x["start_time"], y["start_time"])
                    hi = min(x["end_time"], y["end_time"])
                    if lo <= hi:
                        overlap_audit.append({"sample_a": a_id, "sample_b": b_id, "same_underlying_contract": True,
                                              "period_a": x["period"], "period_b": y["period"],
                                              "overlap_start": lo, "overlap_end": hi, "overlap_seconds": hi - lo,
                                              "same_timeframe": a["timeframe"] == b["timeframe"]})

    feedback_groups = {}
    for fit, rows in defaultdict(list, {k: [x for x in reviewed_results if x["shape_axis_class"] == k] for k in classifications}).items():
        feedback_groups[fit] = [{"fingerprint": x["fingerprint"], "source_run_id": x["source_run_id"],
                                 "match_id": x["match_id"], "outcome": x["outcome"],
                                 "timeframe": x["timeframe"], "signal_time": x["signal_time"]} for x in rows]

    index_path = SYSTEM / "samples" / "current-index.json"
    evidence_path = SYSTEM / "history" / "current-evaluated-evidence.json"
    output = {
        "schema": "s2-m35m60-iteration-evaluation/v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "cutoff_note": "Locked to the stable current-index read with digest recorded below and immutable revisions S-0001..S-0007; the reviewed-only projection was read unchanged. Later index additions are out of scope and do not expand this run.",
        "scope": {"strategy_id": "STR-V2-0006", "active_sample_count": len(samples), "development_only": True,
                  "independent_holdout_available": False,
                  "reason": "All seven locked current user samples and the 12 reviewed-only observations were used as development evidence; the prior candidate holdout was already consumed."},
        "input_lock": {"storage_epoch": index["storage_epoch"], "current_index_sha256": LOCKED_INDEX_SHA256,
                        "reviewed_projection_sha256": LOCKED_REVIEWED, "reviewed_count": evaluated.get("reviewed_count"),
                        "reviewed_only_snapshot_sha256": LOCKED_REVIEWED_SNAPSHOT_SHA256,
                       "unreviewed_count_excluded": evaluated.get("unreviewed_count"), "sample_revision_sha256": sample_hashes,
                       "candidate_rule_sha256": rule_sources, "engine_source_sha256": engine_hashes,
                       "iteration_script_sha256": sha_file(Path(__file__))},
        "execution": {"engine_version": ENGINE_VERSION, "validator": "process_rule_engine.validate_rule", "validator_passed": True,
                      "all_scans_used_research_admission": True, "unreviewed_matches_traversed": False,
                      "bounded_sample_window": "80 completed-bar rows before each user anchor through 3 rows after; post-anchor rows are displayed only as observations and never enter anchor signal classification.",
                      "signal_window_offsets": [-15, 3], "v1_validated": v1_valid["version"], "v2_validated": v2_valid["version"],
                      "T_validated_memory_only": t_valid["version"], "T_written_to_candidate_file": False},
        "sample_results": sample_results,
        "human_corrections": [{
            "sample_id": "S-0004", "source": "用户于2026-10-12在本轮对话中的明确补充",
            "statement": "只是大致定位，仍等 MA5、MA10 都转下才确认。",
            "original_sample_entry_time_preserved": 1788912000,
            "interpretation": "entry_time只作定位时，候选锚点仍报告相差1根；规则在下一根完成柱（offset +1）确认MA10恢复下行。此次补充说明该偏移符合用户所述确认过程，因此不作为语义反例，也不改写原样本字段。"
        }, {
            "sample_id": "S-0005",
            "source": "user_chat_clarification_2026-10-12",
            "statement": "\u8ba4\u53ef\uff0c\u8c01\u5148\u90fd\u53ef\u4ee5\uff0c\u7b49\u4e24\u6761\u7ebf\u90fd\u5411\u4e0b",
            "interpretation": "\u4e0d\u8981\u5f3a\u5236 MA5 \u5148\u4e8e MA10 \u8f6c\u5411\uff1bshort \u5f85 MA5\u3001MA10 \u90fd\u5411\u4e0b\uff0clong \u955c\u50cf\u4e3a\u4e24\u8005\u90fd\u5411\u4e0a\u3002\u672c\u6b21\u53ea\u8bb0\u5f55\u539f\u59cb\u8bed\u4e49\uff0c\u4e0d\u589e\u52a0\u5148\u540e\u6216\u7b49\u5f85\u6761\u4ef6\uff0c\u4e0d\u91cd\u626b\u3002"
        }],
        "reviewed_only_results": reviewed_results,
        "reviewed_only_snapshot": reviewed_projection_snapshot(evaluated),
        "reviewed_only_summary": {"count": len(reviewed_results), "shape_axis_counts": dict(classifications),
                                  "unique_fingerprint_count": len(fp_seen), "duplicate_fingerprints": {k: n for k, n in fp_seen.items() if n > 1},
                                  "groups_by_shape_axis": feedback_groups},
        "cross_period_sample_window_overlap": overlap_audit,
        "minimal_causality_checks": {"prefix_reproductions": prefixes,
            "synthetic_price_reflection": {"source_sample": "S-0001", "source_direction": "short", "reflected_direction": "long",
                "original_short_signal_times": original_times, "reflected_long_signal_times": reflected_times,
                "signal_times_equal": original_times == reflected_times,
                "meaning": "Program symmetry check on one frozen development window only; not independent market evidence."}},
        "limitations": ["Machine reproduction of a reviewed signal does not validate the human pattern label.",
                        "An outcome label is never used as a shape label.",
                        "All inputs in this iteration are development evidence; no untouched independent window is claimed.",
                        "Nearby signal scan is local to each anchor and is not a full-universe market scan.",
                        "Three bars after an anchor are chart context only and are not used to classify the anchor."]
    }
    output_path = HERE / "S2-M35M60_iteration_evaluation.json"
    write_json(output_path, output)
    print(json.dumps({"output": str(output_path), "sha256": sha_file(output_path), "samples": len(sample_results),
                      "reviewed_only": len(reviewed_results), "shape_counts": dict(classifications),
                      "anchor_offsets": {x["sample_id"]: {k: [a.get("bar_offset_from_anchor") for a in x["anchor_scan"].get(k, {}).get("signals", [])]
                                                              for k in ("v1", "v2", "T_memory_only")}
                                         for x in sample_results},
                      "T_reviewed_reproduced": sum(bool(x.get("T_original_time_reproduced")) for x in reviewed_results)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
