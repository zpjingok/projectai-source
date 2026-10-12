"""Dynamic, reviewed-only entry-rule iteration for STR-V2-0006.

Reads the seven live sample revisions, verified sample snapshots, current
candidate, review cursor, and matching-evidence-reviewed/v1 projection. It
never reads scan matches.json or raw feedback.json. Feedback note text is only
digested; output contains labels and hashes, never note contents.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
STRATEGY = HERE.parent
PROJECT = STRATEGY.parents[1]
SYSTEM = STRATEGY / "系统记录"
STRATEGY_REL = Path("strategy-research-v2") / STRATEGY.name
sys.path.insert(0, str(PROJECT / "research-ui"))
from snapshot_resolver import load_verified_snapshot  # noqa: E402
from quality import gap_before_row, parse_flag, row_quality, new_diagnostics, research_admission  # noqa: E402
from process_rule_engine import ENGINE_VERSION as PROCESS_ENGINE_VERSION  # noqa: E402
from process_rule_engine import scan_dataset, validate_rule  # noqa: E402

OUT = HERE / "dynamic_entry_iteration.json"
INDEX_PATH = SYSTEM / "samples" / "current-index.json"
EVIDENCE_PATH = HERE / "已评价命中.json"
CANDIDATE_PATH = HERE / "候选规则.json"
CURSOR_PATH = SYSTEM / "history" / "review-progress.json"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def raw_hash(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def canonical_hash(value) -> str:
    return sha256_bytes(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":")).encode("utf-8"))


def admitted_scan(rule, dataset, **kwargs):
    admission = research_admission(dataset)
    diagnostics = kwargs.get("diagnostics")
    if not admission.get("allowed"):
        if diagnostics is not None:
            diagnostics.update(total_rows=len(dataset.get("bars", [])),
                               in_range_rows=0, evaluated_candidates=0,
                               matched_candidates=0, excluded_candidates=0)
        return [], [{"type": "research_admission_blocked", "research_admission": admission}], admission
    found, errors = scan_dataset(rule, dataset, quality_context={"admitted": True}, **kwargs)
    return found, errors, admission


def checkpoint(stage, input_hashes, **fields):
    if not OUT.exists():
        return
    saved = read_json(OUT)
    locked = saved.get("run_manifest", {}).get("input_hashes", {})
    if locked and locked != input_hashes:
        raise RuntimeError("protected baseline source changed; refusing partial update")
    saved.setdefault("partial_results", {}).update(fields)
    saved["status"] = "partial_" + stage
    saved["last_completed_stage"] = stage
    saved["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def segment_measure(segment: dict, direction: str, bars: list[dict]):
    pts = segment.get("research_points") or []
    index_by_time = {row.get("time"): i for i, row in enumerate(bars)}
    values = [(p.get("time"), p.get("value"), index_by_time.get(p.get("time")))
              for p in pts if finite(p.get("value"))]
    diffs = []
    skipped = 0
    for (ta, va, ia), (tb, vb, ib) in zip(values, values[1:]):
        if tb <= ta or ia is None or ib is None or ib != ia + 1:
            skipped += 1
            continue
        row = bars[ib]
        if (gap_before_row(row) is not False or parse_flag(row.get("is_complete")) is not True
                or not row_quality(row, research_context=True)[0]):
            skipped += 1
            continue
        diffs.append((tb, float(vb) - float(va)))
    sign = 1 if direction == "long" else -1 if direction == "short" else None
    pos = sum(d * sign > 0 for _, d in diffs) if sign else None
    neg = sum(d * sign < 0 for _, d in diffs) if sign else None
    flat = sum(d == 0 for _, d in diffs)
    flips = sum((a[1] > 0 > b[1]) or (a[1] < 0 < b[1])
                for a, b in zip(diffs, diffs[1:])) if sign else None
    return {
        "segment_id": segment.get("id"), "period": segment.get("period"),
        "start_time": segment.get("start_time"), "end_time": segment.get("end_time"),
        "research_point_count": len(values), "valid_adjacent_change_count": len(diffs),
        "non_comparable_adjacent_pair_count": skipped,
        "direction_normalized_change_counts": {
            "with_sample_direction": pos, "against_sample_direction": neg, "flat": flat,
            "sign_reversals": flips,
        },
        "net_change": round(values[-1][1] - values[0][1], 10) if len(values) >= 2 else None,
        "first_change": round(diffs[0][1], 10) if diffs else None,
        "last_change": round(diffs[-1][1], 10) if diffs else None,
        "quality": segment.get("quality"),
    }


def read_and_lock_inputs():
    index = read_json(INDEX_PATH)
    if index.get("strategy_id") != "STR-V2-0006":
        raise ValueError("current sample index belongs to a different strategy")
    entries = index.get("samples")
    if not isinstance(entries, list) or len(entries) != index.get("sample_count"):
        raise ValueError("sample index count mismatch")
    samples = []
    for e in entries:
        sid, revision = e["id"], int(e["revision"])
        rev_path = SYSTEM / "samples" / "revisions" / f"{sid}.r{revision:06d}.json"
        current_path = STRATEGY / e["sample_path"]
        sample = read_json(rev_path)
        if sample != read_json(current_path):
            raise ValueError(f"current sample differs from indexed revision: {sid}")
        if sample.get("dataset_id") != e.get("dataset_id"):
            raise ValueError(f"sample dataset id mismatch: {sid}")
        snapshot_path, snapshot = load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
        if snapshot.get("dataset_id") != e["dataset_id"]:
            raise ValueError(f"verified sample snapshot identity mismatch: {sid}")
        if len(snapshot.get("bars", [])) == 0:
            raise ValueError(f"empty frozen dataset: {sid}")
        direction = sample.get("direction")
        segs = sample.get("ma_segments") or []
        samples.append({
            "id": sid, "cohort": "S1-S3_original" if int(sid[-4:]) <= 3 else "S4-S7_added",
            "revision": revision, "direction": direction,
            "contract_id": e["contract_id"], "timeframe": e["timeframe"],
            "dataset_id": e["dataset_id"], "sample_path": e["sample_path"],
            "sample_sha256": raw_hash(rev_path),
            "snapshot_path": str(snapshot_path.relative_to(PROJECT)),
            "snapshot_sha256": canonical_hash(snapshot),
            "snapshot_identity_sha256": canonical_hash(snapshot),
            "snapshot_file_sha256": raw_hash(snapshot_path),
            "snapshot_bar_count": len(snapshot["bars"]),
            "attention_segments": [segment_measure(s, direction, snapshot.get("bars", [])) for s in segs],
        })

    evidence = read_json(EVIDENCE_PATH)
    if evidence.get("schema_version") != "matching-evidence-reviewed/v1":
        raise ValueError("unexpected evidence projection")
    matches = []
    for run in evidence.get("runs", []):
        manifest = run.get("manifest") or {}
        run_id = manifest.get("run_id")
        refs = run.get("dataset_refs") or []
        metadata = run.get("dataset_metadata") or []
        dataset_ids = manifest.get("dataset_ids") or []
        for m in run.get("matches", []):
            if m.get("queue_state") != "reviewed" or not m.get("latest_feedback"):
                raise ValueError("reviewed-only projection contains a non-reviewed row")
            did = m.get("dataset_id")
            if dataset_ids.count(did) != 1 or sum(x.get("dataset_id") == did for x in metadata) != 1:
                raise ValueError(f"reviewed dataset binding mismatch: {run_id}/{m.get('match_id')}")
            found = []
            for ref in refs:
                ref_path = STRATEGY / ref
                if not ref_path.is_file():
                    continue
                ds = read_json(ref_path)
                if ds.get("dataset_id") == did:
                    found.append((ref_path, ds))
            if len(found) != 1:
                raise ValueError(f"reviewed run dataset binding is not unique: {run_id}/{did}")
            ref_path, ds = found[0]
            idx = m.get("signal_index")
            bars = ds.get("bars") or []
            if not isinstance(idx, int) or idx < 0 or idx >= len(bars):
                raise ValueError(f"reviewed signal index outside bound snapshot: {run_id}/{m.get('match_id')}")
            if bars[idx].get("time") != m.get("signal_time") or bars[idx].get("source_time") != m.get("signal_source_time"):
                raise ValueError(f"reviewed signal time/index mismatch: {run_id}/{m.get('match_id')}")
            fb = m["latest_feedback"]
            feedback_digest = canonical_hash(fb)
            matches.append({
                "run_id": run_id, "match_id": m.get("match_id"),
                "fingerprint": m.get("fingerprint"), "review_revision": m.get("review_revision"),
                "dataset_id": did, "contract_id": m.get("contract_id"),
                "timeframe": m.get("timeframe"), "direction": m.get("direction"),
                "signal_time": m.get("signal_time"), "signal_source_time": m.get("signal_source_time"),
                "signal_index": idx, "overall_range": m.get("overall_range"),
                "old_rule_version": m.get("rule_version"),
                "old_stage_lengths": [{"stage_id": s.get("id"), "start_index": (s.get("box") or {}).get("start_index"),
                                       "end_index": (s.get("box") or {}).get("end_index"),
                                       "bar_count": ((s.get("box") or {}).get("end_index", -1) - (s.get("box") or {}).get("start_index", 0) + 1)}
                                      for s in (m.get("process_stages") or [])],
                "pattern_fit": fb.get("pattern_fit"), "outcome": fb.get("outcome"),
                "feedback_sha256": feedback_digest,
                "feedback_source": "reviewed_projection/latest_feedback; payload omitted",
                "bound_dataset_path": str(ref_path.relative_to(PROJECT)),
                "bound_dataset_sha256": canonical_hash(ds),
                "bound_dataset_identity_sha256": canonical_hash(ds),
                "bound_dataset_file_sha256": raw_hash(ref_path),
                "bound_dataset_bar_count": len(bars),
            })
    if len(matches) != evidence.get("reviewed_count"):
        raise ValueError("reviewed projection count does not match eligible rows")
    if len({m["fingerprint"] for m in matches}) != len(matches):
        raise ValueError("duplicate reviewed fingerprint")

    candidate = read_json(CANDIDATE_PATH)
    cursor = read_json(CURSOR_PATH)
    return index, samples, evidence, matches, candidate, cursor


def build_frozen_candidate():
    def cond(feature, params, op, threshold=0):
        return {"feature": feature, "params": params, "op": op, "threshold": threshold}
    slow = [cond("ma_slope", {"period": p, "lookback": 1}, "gt") for p in (35, 60)]
    fast = [cond("ma_slope", {"period": p, "lookback": 1}, "gt") for p in (5, 10)]
    all_four = slow + fast
    rule = {
        "schema": "research.process-rule/v1",
        "rule_id": "str-v2-0006-s2-m35m60-ma10-return", "version": "v3",
        "name": "S2-M35M60｜动态趋势背景·MA5/10调整后共同恢复（多空镜像）",
        "status": "candidate", "purpose": "entry", "directions": ["long", "short"],
        "decision": "completed_bar_close", "dedup": "first_confirmation",
        "quality": {"require_warmup_sufficient": True},
        "stages": [
            {"id": "slow_background", "name": "慢线趋势背景", "min_bars": 1, "max_bars": 108, "max_failures": 0, "conditions": slow},
            {"id": "pre_adjustment", "name": "调整前四线同向边界", "min_bars": 1, "max_bars": 1, "max_failures": 0, "conditions": all_four},
            {"id": "joint_wait", "name": "完整等待双短线调整过程", "min_bars": 1, "max_bars": 16, "max_failures": 0,
             "conditions": slow + [cond("ma_pair_slope_min", {"period": 5, "other_period": 10, "lookback": 1}, "lte")]},
            {"id": "resume", "name": "MA5与MA10最早共同恢复", "min_bars": 1, "max_bars": 1, "max_failures": 0, "conditions": all_four},
        ],
        "description": "本轮冻结比较候选：慢线趋势背景最多计算和展示108柱，超过108柱不视为无效趋势；两条短线共同调整等待最多16柱，这是现有样本覆盖的探索上限，超过范围尚未覆盖。首阶段至少需要1根可计算背景柱，因此历史不足的SSE样本可能漏检。MA35/60方向持续一致不等于速度恒定；一柱边界与确认条件是可执行的形态识别条件，不代表稳定市场常数。仅使用完成柱及方向归一斜率，形态识别与后续走势分开，不含鱼尾或趋势年龄过滤，仅为形态候选。",
    }
    validated = validate_rule(rule)
    return validated


def smoke_sample(rule, sample_id):
    index = read_json(INDEX_PATH)
    entry = next(e for e in index["samples"] if e["id"] == sample_id)
    sample = read_json(STRATEGY / entry["sample_path"])
    snapshot_path, dataset = load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
    anchor = sample.get("entry_time")
    bars = dataset["bars"]
    exact = [i for i, b in enumerate(bars) if b.get("time") == anchor]
    if len(exact) != 1:
        raise ValueError("S-0005 anchor is not unique on its verified frozen snapshot")
    anchor_idx = exact[0]
    lo, hi = max(0, anchor_idx - 3), min(len(bars), anchor_idx + 17)
    diag = new_diagnostics(len(bars))
    started = datetime.now(timezone.utc)
    found, errors, admission = admitted_scan(rule, dataset, from_time=bars[lo].get("time"),
                                             to_time=bars[hi - 1].get("time"), diagnostics=diag)
    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    return {
        "scope": "full_dataset_focused_range_smoke_only_no_threshold_tuning",
        "sample_id": sample_id, "revision": entry["revision"], "anchor_time": anchor,
        "anchor_global_index": anchor_idx, "window_global_index_start": lo,
        "window_global_index_end": hi - 1, "window_bar_count": hi - lo,
        "dataset_bar_count": len(bars),
        "snapshot_sha256": canonical_hash(dataset), "snapshot_path": str(snapshot_path.relative_to(PROJECT)),
        "engine_version": PROCESS_ENGINE_VERSION, "elapsed_seconds": round(elapsed, 4),
        "research_admission": admission,
        "diagnostics": diag,
        "matches_near_anchor": [{"direction": m.get("direction"), "signal_time": m.get("signal_time"),
                                 "signal_source_time": m.get("signal_source_time"),
                                 "signal_index_global": m.get("signal_index"),
                                 "bars_from_anchor": m.get("signal_index", 0) - anchor_idx}
                                for m in found],
        "errors": errors,
        "first_confirmation_context": "full earlier frozen dataset processed by engine; from/to restrict reported anchors only",
        "limitations": ["Only the stated target range is reported; this smoke run does not prove rule correctness or generalization."],
    }


def compare_reviewed_anchors(rule, old_rule, input_hashes):
    """Run the frozen v3 rule only around the 13 eligible reviewed anchors."""
    evidence = read_json(EVIDENCE_PATH)
    known = {}
    for e in read_json(INDEX_PATH)["samples"]:
        sample = read_json(STRATEGY / e["sample_path"])
        _, ds = load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
        known[e["dataset_id"]] = ds
    datasets, anchors = {}, []
    for run in evidence.get("runs", []):
        manifest = run.get("manifest") or {}
        run_id = manifest.get("run_id")
        for m in run.get("matches", []):
            if m.get("queue_state") != "reviewed" or not m.get("latest_feedback"):
                continue
            did = m.get("dataset_id")
            refs = run.get("dataset_refs") or []
            if len(refs) != 1:
                raise ValueError(f"reviewed run must have one frozen dataset ref: {run_id}")
            path = STRATEGY / refs[0]
            ds = read_json(path)
            if ds.get("dataset_id") != did or (manifest.get("dataset_ids") or []).count(did) != 1:
                raise ValueError(f"reviewed dataset identity mismatch: {run_id}/{did}")
            base = known.get(did)
            if base is not None and (ds.get("contract_id") != base.get("contract_id") or ds.get("timeframe") != base.get("timeframe") or ds.get("bars") != base.get("bars")):
                raise ValueError(f"reviewed bars differ from indexed frozen sample snapshot: {did}")
            digest = canonical_hash(ds)
            if did in datasets and datasets[did]["sha256"] != digest:
                raise ValueError(f"same dataset identity resolves to differing snapshot: {did}")
            datasets[did] = {"dataset": ds, "sha256": digest, "path": str(path.relative_to(PROJECT))}
            i, bars = m.get("signal_index"), ds.get("bars") or []
            if not isinstance(i, int) or i < 0 or i >= len(bars) or bars[i].get("time") != m.get("signal_time") or bars[i].get("source_time") != m.get("signal_source_time"):
                raise ValueError(f"reviewed index/time not aligned: {run_id}/{m.get('match_id')}")
            anchors.append({"run_id": run_id, "match_id": m.get("match_id"), "dataset_id": did,
                            "contract_id": m.get("contract_id"), "timeframe": m.get("timeframe"),
                            "direction": m.get("direction"), "index": i, "time": m.get("signal_time"),
                            "pattern_fit": m["latest_feedback"].get("pattern_fit"),
                            "outcome": m["latest_feedback"].get("outcome"),
                            "old_stage_lengths": [{"stage_id": s.get("id"), "bar_count": (s.get("box") or {}).get("end_index", -1) - (s.get("box") or {}).get("start_index", 0) + 1}
                                                  for s in (m.get("process_stages") or [])]})

    compared, total_seconds, old_rule_seconds = [], 0.0, 0.0
    for a in anchors:
        ds = datasets[a["dataset_id"]]["dataset"]
        bars, i = ds["bars"], a["index"]
        # Report from one bar before the reviewed point through the full joint
        # wait horizon. The engine still processes full frozen history, so its
        # first-confirmation state and full-dataset indices remain intact.
        lo, hi = max(0, i - 1), min(len(bars), i + 17)
        diag = new_diagnostics(len(bars))
        started = datetime.now(timezone.utc)
        from_time, to_time = bars[lo].get("time"), bars[hi - 1].get("time")
        found_all, errors, admission = admitted_scan(rule, ds, from_time=from_time,
                                                     to_time=to_time, diagnostics=diag)
        seconds = (datetime.now(timezone.utc) - started).total_seconds()
        total_seconds += seconds
        found = [x for x in found_all if x.get("direction") == a["direction"]]
        old_diag = new_diagnostics(len(bars))
        old_started = datetime.now(timezone.utc)
        old_found_all, old_errors, old_admission = admitted_scan(
            old_rule, ds, from_time=from_time, to_time=to_time, diagnostics=old_diag)
        old_seconds = (datetime.now(timezone.utc) - old_started).total_seconds()
        old_rule_seconds += old_seconds
        old_found = [x for x in old_found_all if x.get("direction") == a["direction"]]
        hit_indices = [int(x.get("signal_index", 0)) for x in found]
        def wait_covers(hit, anchor_index):
            wait = next((s for s in (hit.get("process_stages") or []) if s.get("id") == "joint_wait"), None)
            box = (wait or {}).get("box") or {}
            return box.get("start_index", 10**12) <= anchor_index <= box.get("end_index", -1)
        if i in hit_indices:
            label, selected = "same_point", i
        elif any(i < h <= i + 16 and wait_covers(x, i) for x in found for h in [int(x.get("signal_index", -1))]):
            label, selected = "same_adjustment_delayed", min(int(x.get("signal_index")) for x in found
                                                               if i < int(x.get("signal_index", -1)) <= i + 16 and wait_covers(x, i))
        elif any(i < h <= i + 16 for h in hit_indices):
            label, selected = "later_separate_candidate", min(h for h in hit_indices if i < h <= i + 16)
        elif any(max(lo, i - 126) <= h < i for h in hit_indices):
            label, selected = "earlier_candidate", max(h for h in hit_indices if max(lo, i - 126) <= h < i)
        else:
            label, selected = "missed_at_or_after_anchor", None
        matched = next((x for x in found if int(x.get("signal_index", 0)) == selected), None)
        stages = []
        prefix_check = None
        if matched:
            for s in matched.get("process_stages") or []:
                box = s.get("box") or {}
                stages.append({"stage_id": s.get("id"), "start_index_global": box.get("start_index", 0),
                               "end_index_global": box.get("end_index", 0),
                               "bar_count": box.get("end_index", -1) - box.get("start_index", 0) + 1})
            prefix_diag = new_diagnostics(len(bars))
            prefix_ds = {**ds, "bars": bars[:selected + 1]}
            prefix_matches, prefix_errors, prefix_admission = admitted_scan(
                rule, prefix_ds, from_time=bars[max(0, selected - 1)].get("time"),
                to_time=bars[selected].get("time"), diagnostics=prefix_diag)
            prefix_check = {
                "prefix_ends_at_confirmation_bar": len(prefix_ds["bars"]) - 1 == selected,
                "reproduced_same_index_direction": any(int(x.get("signal_index", -1)) == selected and x.get("direction") == matched.get("direction") for x in prefix_matches),
                "prefix_match_indices": [x.get("signal_index") for x in prefix_matches],
                "errors": prefix_errors, "research_admission": prefix_admission,
                "stage_and_condition_evidence_matches_full_run": any(
                    int(x.get("signal_index", -1)) == selected and x.get("direction") == matched.get("direction")
                    and x.get("process_stages") == matched.get("process_stages")
                    and x.get("confirmation_conditions") == matched.get("confirmation_conditions")
                    for x in prefix_matches),
            }
        compared.append({**a, "comparison": label, "candidate_signal_index": selected,
                         "candidate_signal_time": bars[selected].get("time") if selected is not None else None,
                         "candidate_delay_bars": selected - i if selected is not None else None,
                         "candidate_stage_lengths": stages, "candidate_signal_indices_in_window": hit_indices,
                         "prefix_causality_check": prefix_check,
                         "window": {"global_start_index": lo, "global_end_index": hi - 1,
                                    "reported_bar_count": hi - lo, "dataset_bar_count": len(bars),
                                    "first_confirmation_state_before_window": "reconstructed by processing full frozen dataset"},
                         "engine_elapsed_seconds": round(seconds, 4),
                         "research_admission": admission,
                         "current_v2_recheck": {
                             "rule_version": old_rule.get("version"),
                             "same_direction_signal_indices": [int(x.get("signal_index", -1)) for x in old_found],
                             "exact_at_reviewed_anchor": any(int(x.get("signal_index", -1)) == i for x in old_found),
                             "signal_times": [{"index": int(x.get("signal_index", -1)),
                                               "time": x.get("signal_time"), "direction": x.get("direction")}
                                              for x in old_found],
                             "research_admission": old_admission, "errors": old_errors,
                             "elapsed_seconds": round(old_seconds, 4),
                         },
                         "diagnostics": {k: diag.get(k) for k in ("evaluated_candidates", "matched_candidates", "excluded_candidates", "unprocessed_candidates")},
                         "errors": errors})
        checkpoint("reviewed_anchor_comparison_running", input_hashes,
                   reviewed_anchor_comparison_partial={"processed_anchor_count": len(compared),
                     "total_anchor_count": len(anchors), "anchors": compared,
                     "candidate_engine_seconds": round(total_seconds,4),
                     "current_v2_engine_seconds": round(old_rule_seconds,4)})
        print(json.dumps({"stage":"reviewed_anchor_comparison", "processed":len(compared),
                          "total":len(anchors), "v3_seconds":round(seconds,3),
                          "v2_seconds":round(old_seconds,3)}, ensure_ascii=False), flush=True)
    return {"status": "targeted_reviewed_anchor_comparison", "engine_version": PROCESS_ENGINE_VERSION,
            "anchor_count": len(anchors), "distinct_reviewed_datasets": len(datasets),
            "reviewed_dataset_bindings": [{"dataset_id": did, "path": v["path"], "sha256": v["sha256"], "bar_count": len(v["dataset"].get("bars", []))}
                                           for did, v in datasets.items()],
            "classification_counts": dict(Counter(x["comparison"] for x in compared)),
            "total_engine_seconds": round(total_seconds, 4),
            "current_v2_recheck_seconds": round(old_rule_seconds, 4), "anchors": compared,
            "limitations": ["Full frozen datasets were scanned with from/to bounds for each reviewed anchor; only the anchor and necessary later window were returned.",
                            "Maximum candidate stage span is 126 bars (108+1+16+1) with 60-bar MA dependencies. This is a reviewed-anchor comparison, not a holdout or full-history yield report.",
                            "The output assesses shape-rule recognition only; it does not infer performance from outcome labels."]}


def scan_attention_windows(rule, old_rule, input_hashes):
    """Scan complete human MA attention spans; these are not entry labels."""
    index = read_json(INDEX_PATH)
    results = []
    for e in index["samples"]:
        sample = read_json(STRATEGY / e["sample_path"])
        _, ds = load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
        bars = ds["bars"]
        spans = sample.get("ma_segments") or []
        by_time = {b.get("time"): i for i, b in enumerate(bars)}
        mapped = []
        unmapped = []
        for seg in spans:
            a, z = by_time.get(seg.get("start_time")), by_time.get(seg.get("end_time"))
            if a is None or z is None or z < a:
                unmapped.append(seg.get("id"))
            else:
                mapped.append({"id": seg.get("id"), "period": seg.get("period"), "start_index": a,
                               "end_index": z, "bar_count": z-a+1})
        if not mapped:
            results.append({"sample_id": e["id"], "cohort": "S1-S3_original" if int(e["id"][-4:]) <= 3 else "S4-S7_added",
                            "status": "no_mappable_attention_span", "segment_count": len(spans), "unmapped_segment_ids": unmapped})
            continue
        lo, hi = min(s["start_index"] for s in mapped), max(s["end_index"] for s in mapped)
        diag = new_diagnostics(len(bars))
        start = datetime.now(timezone.utc)
        hits, errors, admission = admitted_scan(rule, ds, from_time=bars[lo].get("time"), to_time=bars[hi].get("time"),
                                               diagnostics=diag)
        seconds = (datetime.now(timezone.utc)-start).total_seconds()
        inside = [x for x in hits if any(s["start_index"] <= int(x.get("signal_index", -1)) <= s["end_index"] for s in mapped)]
        direction_hits = [x for x in inside if x.get("direction") == sample.get("direction")]
        old_diag = new_diagnostics(len(bars))
        old_start = datetime.now(timezone.utc)
        old_hits, old_errors, old_admission = admitted_scan(old_rule, ds, from_time=bars[lo].get("time"),
                                                            to_time=bars[hi].get("time"), diagnostics=old_diag)
        old_seconds = (datetime.now(timezone.utc)-old_start).total_seconds()
        old_inside = [x for x in old_hits if any(s["start_index"] <= int(x.get("signal_index", -1)) <= s["end_index"] for s in mapped)]
        def hitmap(items):
            return {(int(x.get("signal_index", -1)), x.get("direction")): x for x in items}
        new_map, old_map = hitmap(inside), hitmap(old_inside)
        def hit_rows(keys, source):
            return [{"signal_index": i, "signal_time": source[(i,d)].get("signal_time"),
                     "direction": d, "stage_lengths": [{"stage_id": s.get("id"),
                     "bar_count": (s.get("box") or {}).get("end_index", -1)-(s.get("box") or {}).get("start_index", 0)+1}
                     for s in (source[(i,d)].get("process_stages") or [])]} for i,d in sorted(keys)]
        results.append({"sample_id": e["id"], "cohort": "S1-S3_original" if int(e["id"][-4:]) <= 3 else "S4-S7_added",
                        "direction": sample.get("direction"), "has_user_entry_anchor": sample.get("entry_time") is not None,
                        "segment_count": len(spans), "mapped_segment_count": len(mapped),
                        "unmapped_segment_ids": unmapped,
                        "separate_attention_segments": mapped,
                        "whole_attention_envelope": {"start_index": lo, "end_index": hi, "bar_count": hi-lo+1},
                        "candidate_hits_inside_attention_segments": [{"signal_index": x.get("signal_index"),
                            "signal_time": x.get("signal_time"), "direction": x.get("direction"),
                            "stage_lengths": [{"stage_id": s.get("id"), "bar_count": (s.get("box") or {}).get("end_index", -1)-(s.get("box") or {}).get("start_index", 0)+1}
                                              for s in (x.get("process_stages") or [])]} for x in inside],
                        "candidate_hit_count_inside_attention_segments": len(inside),
                        "candidate_hit_counts_by_direction": dict(Counter(x.get("direction") for x in inside)),
                        "candidate_hit_count_sample_direction": len(direction_hits),
                        "current_v2_rule_version": old_rule.get("version"),
                        "current_v2_hit_count_inside_attention_segments": len(old_inside),
                        "current_v2_sample_direction_hit_count": sum(x.get("direction") == sample.get("direction") for x in old_inside),
                        "v2_vs_v3_hits": {
                            "shared_index_direction": hit_rows(new_map.keys() & old_map.keys(), new_map),
                            "removed_v2_only": hit_rows(old_map.keys() - new_map.keys(), old_map),
                            "added_v3_only": hit_rows(new_map.keys() - old_map.keys(), new_map),
                        },
                        "engine_elapsed_seconds": round(seconds,4), "errors": errors,
                        "current_v2_engine_elapsed_seconds": round(old_seconds,4),
                        "current_v2_errors": old_errors,
                        "candidate_research_admission": admission,
                        "current_v2_research_admission": old_admission,
                        "interpretation": "attention span is user focus only; hit is AI candidate and does not set entry/confirmation"})
        checkpoint("attention_windows_running", input_hashes,
                   human_attention_window_scans_partial={"processed_sample_count":len(results),
                       "total_sample_count":len(index["samples"]), "samples":results})
        print(json.dumps({"stage":"attention_windows", "processed":len(results),
                          "total":len(index["samples"]), "v3_seconds":round(seconds,3),
                          "v2_seconds":round(old_seconds,3)}, ensure_ascii=False), flush=True)
    return {"engine_version": PROCESS_ENGINE_VERSION, "sample_count": len(results),
            "cohort_counts": {"S1-S3_original": 3, "S4-S7_added": 4}, "samples": results,
            "no_independent_holdout": True}


def synthetic_mirror_check(rule):
    """Verify direction-symmetric code behavior on a synthetic mirrored S5 series."""
    index = read_json(INDEX_PATH)
    e = next(x for x in index["samples"] if x["id"] == "S-0005")
    sample = read_json(STRATEGY / e["sample_path"])
    _, ds = load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
    bars = ds["bars"]
    by_time = {b.get("time"): i for i, b in enumerate(bars)}
    ai = by_time.get(sample.get("entry_time"))
    if ai is None:
        raise ValueError("S-0005 anchor missing in verified snapshot")
    lo, hi = max(0, ai-3), min(len(bars), ai+17)
    k = max(float(b["high"]) for b in bars) + max(float(b["close"]) for b in bars)
    mirror_bars = []
    for b in bars:
        row = dict(b)
        row["open"], row["close"] = k-float(b["open"]), k-float(b["close"])
        row["high"], row["low"] = k-float(b["low"]), k-float(b["high"])
        mirror_bars.append(row)
    mirror = {**ds, "dataset_id": str(ds.get("dataset_id"))+":synthetic-mirror", "bars": mirror_bars}
    def scan(one):
        diag = new_diagnostics(len(one["bars"]))
        return scan_dataset(rule, one, from_time=bars[lo].get("time"), to_time=bars[hi-1].get("time"),
                            diagnostics=diag, quality_context={"admitted": True})
    started = datetime.now(timezone.utc)
    original_hits, original_errors = scan(ds)
    mirrored_hits, mirror_errors = scan(mirror)
    seconds = (datetime.now(timezone.utc)-started).total_seconds()
    original = {(x.get("signal_index"), x.get("direction")) for x in original_hits}
    mirrored = {(x.get("signal_index"), "short" if x.get("direction")=="long" else "long") for x in mirrored_hits}
    def normalized_evidence(items, invert=False):
        result = {}
        for x in items:
            direction = x.get("direction")
            if invert: direction = "short" if direction == "long" else "long"
            stages = []
            for s in x.get("process_stages") or []:
                box = s.get("box") or {}
                stages.append((s.get("id"), box.get("start_index"), box.get("end_index")))
            result[(x.get("signal_index"), direction)] = tuple(stages)
        return result
    original_evidence = normalized_evidence(original_hits)
    mirrored_evidence = normalized_evidence(mirrored_hits, invert=True)
    return {"source_sample": "S-0005", "source_direction": sample.get("direction"),
            "synthetic_only": True, "formula": "OHLC reflected as K-price with high/low swapped; rule engine recomputes SMA from close",
            "reported_range": {"start_index": lo, "end_index": hi-1},
            "original_direction_normalized_hits": sorted([list(x) for x in original]),
            "mirrored_hits_flipped_back": sorted([list(x) for x in mirrored]),
            "symmetric_index_direction_pairs": original == mirrored,
            "symmetric_stage_id_start_end_evidence": original_evidence == mirrored_evidence,
            "original_errors": original_errors, "mirrored_errors": mirror_errors,
            "elapsed_seconds": round(seconds,4),
            "limitation": "program symmetry on a synthetic series only; no evidence of equal long/short market performance"}


def run_incremental_v2_rechecks(prior, old_rule, input_hashes):
    """Add direct current-v2 rescans without repeating completed v3/prefix work."""
    index = read_json(INDEX_PATH)
    prior_samples = {x["sample_id"]: x for x in prior.get("human_attention_window_scans", {}).get("samples", [])}
    if len(prior_samples) != 7:
        raise RuntimeError("completed v3 attention-window scans are unavailable for incremental v2 comparison")
    for e in index["samples"]:
        sid = e["id"]
        old_sample_output = prior_samples[sid]
        sample = read_json(STRATEGY / e["sample_path"])
        _, ds = load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
        bars = ds["bars"]
        spans = old_sample_output.get("separate_attention_segments") or []
        lo, hi = old_sample_output["whole_attention_envelope"]["start_index"], old_sample_output["whole_attention_envelope"]["end_index"]
        diag = new_diagnostics(len(bars))
        started = datetime.now(timezone.utc)
        hits, errors, admission = admitted_scan(old_rule, ds, from_time=bars[lo].get("time"),
                                               to_time=bars[hi].get("time"), diagnostics=diag)
        elapsed = (datetime.now(timezone.utc) - started).total_seconds()
        inside = [x for x in hits if any(s["start_index"] <= int(x.get("signal_index", -1)) <= s["end_index"] for s in spans)]
        new_map = {(int(x.get("signal_index", -1)), x.get("direction")): x for x in old_sample_output.get("candidate_hits_inside_attention_segments", [])}
        old_map = {(int(x.get("signal_index", -1)), x.get("direction")): x for x in inside}
        def format_rows(keys, hitmap):
            rows=[]
            for key in sorted(keys):
                hit=hitmap[key]; idx,direction=key
                rows.append({"signal_index":idx,"signal_time":hit.get("signal_time"),"direction":direction,
                    "stage_lengths":hit.get("stage_lengths") or [{"stage_id":s.get("id"),"bar_count":(s.get("box") or {}).get("end_index",-1)-(s.get("box") or {}).get("start_index",0)+1}
                                     for s in (hit.get("process_stages") or [])]})
            return rows
        old_sample_output["current_v2_rule_version"] = old_rule.get("version")
        old_sample_output["current_v2_hit_count_inside_attention_segments"] = len(inside)
        old_sample_output["current_v2_sample_direction_hit_count"] = sum(x.get("direction") == sample.get("direction") for x in inside)
        old_sample_output["v2_vs_v3_hits"] = {
            "shared_index_direction": format_rows(new_map.keys() & old_map.keys(), new_map),
            "removed_v2_only": format_rows(old_map.keys() - new_map.keys(), old_map),
            "added_v3_only": format_rows(new_map.keys() - old_map.keys(), new_map),
        }
        old_sample_output["current_v2_engine_elapsed_seconds"] = round(elapsed, 4)
        old_sample_output["current_v2_research_admission"] = admission
        old_sample_output["candidate_research_admission"] = {**admission,
            "basis":"same verified frozen dataset; admission is dataset-level and applies to both v2 and v3 scans"}
        old_sample_output["current_v2_errors"] = errors
        prior["human_attention_window_scans"]["samples"] = [old_sample_output if x["sample_id"] == sid else x for x in prior_samples.values()]
        prior_samples[sid] = old_sample_output
        checkpoint("current_v2_attention_running", input_hashes,
                   human_attention_window_scans_partial={"processed_sample_count": len([x for x in prior_samples.values() if "current_v2_rule_version" in x]),
                       "total_sample_count": 7, "samples": list(prior_samples.values())})
        print(json.dumps({"stage":"current_v2_attention", "sample_id":sid,
                          "v2_seconds":round(elapsed,3)}, ensure_ascii=False), flush=True)

    projection = read_json(EVIDENCE_PATH)
    anchor_records = {(a.get("run_id"), a.get("match_id")): a for a in prior.get("reviewed_anchor_comparison", {}).get("anchors", [])}
    sample_by_dataset = {}
    for e in index["samples"]:
        sample = read_json(STRATEGY / e["sample_path"])
        _, ds = load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
        sample_by_dataset[e["dataset_id"]] = ds
    seconds_total, done = 0.0, 0
    for run in projection.get("runs", []):
        man = run.get("manifest") or {}
        run_id = man.get("run_id")
        refs = run.get("dataset_refs") or []
        if len(refs) != 1: raise ValueError(f"reviewed run dataset ref is not unique: {run_id}")
        ds_path = STRATEGY / refs[0]
        ds = read_json(ds_path)
        bars = ds.get("bars") or []
        for m in run.get("matches", []):
            if m.get("queue_state") != "reviewed" or not m.get("latest_feedback"): continue
            key = (run_id, m.get("match_id")); target = anchor_records.get(key)
            if target is None: raise ValueError(f"missing cached v3 anchor result: {key}")
            i = int(m.get("signal_index")); direction = m.get("direction")
            if i < 0 or i >= len(bars) or bars[i].get("time") != m.get("signal_time"):
                raise ValueError(f"reviewed anchor no longer maps to frozen bars: {key}")
            lo, hi = max(0, i-1), min(len(bars), i+17)
            diag = new_diagnostics(len(bars)); started = datetime.now(timezone.utc)
            hits, errors, admission = admitted_scan(old_rule, ds, from_time=bars[lo].get("time"),
                                                    to_time=bars[hi-1].get("time"), diagnostics=diag)
            elapsed = (datetime.now(timezone.utc) - started).total_seconds(); seconds_total += elapsed
            hits = [x for x in hits if x.get("direction") == direction]
            target["source_run_rule_version"] = m.get("rule_version")
            target["current_v2_recheck"] = {
                "rule_version": old_rule.get("version"), "same_direction_signal_indices": [int(x.get("signal_index",-1)) for x in hits],
                "exact_at_reviewed_anchor": any(int(x.get("signal_index",-1)) == i for x in hits),
                "signal_times": [{"index":int(x.get("signal_index",-1)),"time":x.get("signal_time"),"direction":x.get("direction")} for x in hits],
                "research_admission": admission, "errors": errors, "elapsed_seconds":round(elapsed,4)}
            done += 1
            checkpoint("current_v2_reviewed_running", input_hashes,
                       current_v2_reviewed_partial={"processed_anchor_count":done,"total_anchor_count":13,
                           "anchors":[x for x in anchor_records.values() if "current_v2_recheck" in x],
                           "elapsed_seconds":round(seconds_total,4)})
            print(json.dumps({"stage":"current_v2_reviewed", "processed":done,
                              "total":13, "seconds":round(elapsed,3)}, ensure_ascii=False), flush=True)
    prior["human_attention_window_scans"]["current_v2_total_engine_seconds"] = round(sum(x.get("current_v2_engine_elapsed_seconds",0) for x in prior_samples.values()),4)
    prior["human_attention_window_scans"]["coverage_change_summary"] = {
        cohort:{"current_v2_attention_hits":sum(x.get("current_v2_hit_count_inside_attention_segments",0) for x in prior_samples.values() if x.get("cohort")==cohort),
                "candidate_v3_attention_hits":sum(x.get("candidate_hit_count_inside_attention_segments",0) for x in prior_samples.values() if x.get("cohort")==cohort),
                "interpretation":"scan coverage count only; not a pattern-fit or performance improvement claim"}
        for cohort in ("S1-S3_original","S4-S7_added")}
    prior["reviewed_anchor_comparison"]["current_v2_recheck_seconds"] = round(seconds_total,4)
    prior["reviewed_anchor_comparison"]["anchors"] = list(anchor_records.values())
    prior["reviewed_anchor_comparison"]["source_run_rule_versions"] = dict(Counter(x.get("source_run_rule_version") for x in anchor_records.values()))
    prior["reviewed_anchor_comparison"]["comparison_counts_by_pattern_fit"] = {
        fit:dict(Counter(x.get("comparison") for x in anchor_records.values() if x.get("pattern_fit")==fit))
        for fit in ("match","mismatch","uncertain","pending")}
    prior["run_manifest"]["executed_scan"] += "; current-v2 rescans of same 7 attention windows and 13 reviewed anchors"
    prior["status"] = "candidate_frozen_reviewed_anchor_and_attention_comparisons_complete"
    prior["last_completed_stage"] = "current_v2_reviewed_and_attention_complete"
    prior["finalization_findings"] = {
        "improvements": ["规则不再预设MA5/MA10谁先恢复：双短线进入调整后，第一次两条短线都恢复顺势才确认；在S5样本中，v2邻近命中在全局索引138，v3候选在139，需人工确认这1柱移动是否更符合形态观察。",
                         "S1一处共同等待持续14柱，S5一处持续16柱；v3可表达最长16柱的完整等待，而不是只看更短的调整片段。",
                         "四个人工形态match中，三处仍在原评价锚点精确命中；其中两处IM认可案例均保持exact。以上只说明形态识别覆盖，未验证后续表现。"],
        "regressions": ["四个人工形态match中仅三处exact；新增SSE M1原评价锚点未exact复现，4柱后出现的是不覆盖原锚点的另一轮候选，不能视为重现。",
                        "S1-S3与S4-S7人工注意窗内，v3候选总数为18、v2为13，增加的候选需要用户复核；候选增多不等于改进。",
                        "原人工mismatch点在v3下延后9柱，落到已有failure走势评价的另一个命中点；原mismatch评价仍留在原点，不能迁移标签，也不能据此推断收益变好或变坏。"],
        "unknowns": ["SSE M1慢线计算历史不足未强行对应候选；其状态为unknown。",
                     "新增MA5相关候选仍待用户进行形态复核，命中变化不等于改进。",
                     "没有独立holdout；108背景和16等待是本轮搜索/显示与现有样本覆盖上限，范围外仍未知。"]}
    prior["independent_review_notes"] = [{"reviewer":"Astra","scope":"frozen-input read-only audit",
        "method":"checked 7 frozen dataset admissions, recomputed 41 MA segments / 740 research points, validated 13 reviewed anchor index-time mappings",
        "reported_findings":{"all_seven_research_admission_allowed":True,"all_seven_source_status":"review_required",
                             "segment_recompute_differences":0,"reviewed_anchor_time_mappings_valid":13},
        "boundary":"independent code/input audit only; not independent market validation or holdout evidence"}]
    return prior


def main():
    index, samples, evidence, matches, candidate, cursor = read_and_lock_inputs()
    input_hashes = {"sample_index": raw_hash(INDEX_PATH), "candidate": raw_hash(CANDIDATE_PATH),
                    "reviewed_projection": raw_hash(EVIDENCE_PATH), "review_cursor": raw_hash(CURSOR_PATH)}
    candidate_v3 = build_frozen_candidate()
    current_v2_rule = validate_rule((candidate.get("rule") or {}))
    if OUT.exists():
        prior = read_json(OUT)
        locked_hashes = prior.get("run_manifest", {}).get("input_hashes", {})
        if prior.get("status") == "candidate_frozen_reviewed_anchor_and_attention_comparisons_complete" and locked_hashes == input_hashes and len(prior.get("reviewed_anchor_comparison", {}).get("anchors", [])) == 13 and prior.get("mirror_symmetry_check", {}).get("symmetric_stage_id_start_end_evidence"):
            old_samples={x["id"]:x for x in prior.get("baseline",{}).get("samples",[])}
            new_samples={x["id"]:x for x in samples}
            if set(old_samples)!=set(new_samples): raise RuntimeError("protected sample baseline set changed")
            for sid,old in old_samples.items():
                new=new_samples[sid]
                if old.get("revision")!=new.get("revision") or old.get("sample_sha256")!=new.get("sample_sha256") or old.get("snapshot_identity_sha256",old.get("snapshot_sha256"))!=new.get("snapshot_identity_sha256") or old.get("snapshot_file_sha256")!=new.get("snapshot_file_sha256"):
                    raise RuntimeError(f"protected sample/snapshot baseline changed: {sid}")
            old_matches={(x["run_id"],x["match_id"]):x for x in prior.get("baseline",{}).get("reviewed_projection",{}).get("matches",[])}
            new_matches={(x["run_id"],x["match_id"]):x for x in matches}
            if set(old_matches)!=set(new_matches): raise RuntimeError("protected reviewed projection set changed")
            for key,old in old_matches.items():
                new=new_matches[key]
                if old.get("feedback_sha256")!=new.get("feedback_sha256") or old.get("bound_dataset_identity_sha256",old.get("bound_dataset_sha256"))!=new.get("bound_dataset_identity_sha256") or old.get("bound_dataset_file_sha256")!=new.get("bound_dataset_file_sha256"):
                    raise RuntimeError(f"protected reviewed input baseline changed: {key}")
            prior = run_incremental_v2_rechecks(prior, current_v2_rule, input_hashes)
            prior["frozen_comparison_candidate"]["rule"] = candidate_v3
            prior["baseline"]["candidate"]["rule"] = {"rule_id": current_v2_rule.get("rule_id"), "version": current_v2_rule.get("version"),
                "name": current_v2_rule.get("name"), "directions": current_v2_rule.get("directions"),
                "decision": current_v2_rule.get("decision"), "dedup": current_v2_rule.get("dedup")}
            by_key = {(x["run_id"],x["match_id"]):x for x in matches}
            for old in prior.get("baseline",{}).get("reviewed_projection",{}).get("matches",[]):
                cur=by_key[(old["run_id"],old["match_id"])]
                old["old_rule_version"]=cur.get("old_rule_version")
                old["old_stage_lengths"]=cur.get("old_stage_lengths")
            prior["baseline"]["snapshot_hash_semantics"] = {
                "snapshot_identity_sha256":"canonical JSON digest (sorted keys, compact separators, UTF-8) of resolved snapshot object",
                "snapshot_file_sha256":"raw SHA-256 of the verified snapshot file bytes",
                "snapshot_sha256_legacy_alias":"same value as snapshot_identity_sha256 for backwards reading"}
            prior["status"] = "candidate_frozen_reviewed_anchor_and_attention_comparisons_complete"
            prior["run_manifest"]["input_hashes"] = input_hashes
            OUT.write_text(json.dumps(prior, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
            print(json.dumps({"output":str(OUT),"status":prior["status"],"attention_v2_seconds":prior["human_attention_window_scans"].get("current_v2_total_engine_seconds"),
                              "reviewed_v2_seconds":prior["reviewed_anchor_comparison"].get("current_v2_recheck_seconds"),
                              "pattern_comparisons":prior["reviewed_anchor_comparison"].get("classification_counts")},ensure_ascii=False),flush=True)
            return
    smoke = {"S-0005": smoke_sample(candidate_v3, "S-0005"),
             "S-0006": smoke_sample(candidate_v3, "S-0006")}
    checkpoint("focused_smoke_complete", input_hashes, focused_range_smoke=smoke)
    attention_windows = scan_attention_windows(candidate_v3, current_v2_rule, input_hashes)
    checkpoint("attention_windows_complete", input_hashes, human_attention_window_scans=attention_windows)
    anchor_comparison = compare_reviewed_anchors(candidate_v3, current_v2_rule, input_hashes)
    checkpoint("reviewed_anchor_comparison_complete", input_hashes, reviewed_anchor_comparison=anchor_comparison)
    mirror = synthetic_mirror_check(candidate_v3)
    checkpoint("mirror_check_complete", input_hashes, mirror_symmetry_check=mirror)
    revision_counts = Counter(s["revision"] for s in samples)
    sample_signs = Counter(s["direction"] for s in samples)
    segment_counts = Counter(seg["period"] for s in samples for seg in s["attention_segments"])
    reviewed_axes = Counter((m["pattern_fit"], m["outcome"]) for m in matches)
    run_counts = Counter(m["run_id"] for m in matches)
    output = {
        "schema": "str-v2-0006-dynamic-entry-iteration/v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "candidate_frozen_reviewed_anchor_and_attention_comparisons_complete",
        "scope": {
            "strategy_id": "STR-V2-0006", "strategy_name": "S2-M35M60",
            "research_object": "ma", "purpose": "entry",
            "research_line": "trend -> countertrend adjustment -> earliest joint resumption candidate",
            "boundaries": [
                "No tail/age exclusion was introduced.",
                "No event is inferred as a unique user entry from a rough anchor or MA attention endpoint.",
                "Shape fit and later outcome are separate labels.",
                "Reviewed hit outcome labels are never used to tune rule thresholds.",
                "An exact-time v3 miss remains an original-anchor miss; a later v3 joint-resumption point is reported as a shift/replacement candidate, never inheriting the old point's pattern-fit label.",
                "The one reviewed mismatch, four matches, two uncertain labels, and six pending shape labels stay separate; pending is not a negative label.",
                "S1-S3 and added S4-S7 use distinct sample cohorts; rough S4 and no-entry S7 are never promoted to unique user confirmation times.",
                "No independent holdout has been identified in the locked inputs.",
            ],
        },
        "baseline": {
            "sample_index": {"path": str(INDEX_PATH.relative_to(PROJECT)), "sha256": raw_hash(INDEX_PATH),
                             "storage_epoch": index.get("storage_epoch"), "refreshed_at": index.get("refreshed_at"),
                             "sample_count": len(samples)},
            "samples": samples,
            "candidate": {"path": str(CANDIDATE_PATH.relative_to(PROJECT)), "sha256": raw_hash(CANDIDATE_PATH),
            "rule": {"rule_id": (candidate.get("rule") or {}).get("rule_id"),
                     "version": (candidate.get("rule") or {}).get("version"),
                     "name": (candidate.get("rule") or {}).get("name"),
                     "directions": (candidate.get("rule") or {}).get("directions"),
                     "decision": (candidate.get("rule") or {}).get("decision"),
                     "dedup": (candidate.get("rule") or {}).get("dedup")}},
            "cursor": {"path": str(CURSOR_PATH.relative_to(PROJECT)), "sha256": raw_hash(CURSOR_PATH),
                       "state": cursor},
            "reviewed_projection": {"path": str(EVIDENCE_PATH.relative_to(PROJECT)),
                                    "sha256": raw_hash(EVIDENCE_PATH), "reviewed_count": len(matches),
                                    "unreviewed_count_reported": evidence.get("unreviewed_count"),
                                    "unreviewed_match_details_read": False,
                                    "matches": matches},
        },
        "frozen_comparison_candidate": {
            "rule": candidate_v3,
            "parameter_provenance": {
                "108_bar_background_cap": "Astra/root proposal; current computable continuous-background search/display cap, not exclusion of trends older than 108; supports testing reviewed old IM M-000007 near common-direction age 109.",
                "one_bar_pre_adjustment_and_resume": "minimum executable boundary/confirmation span; not established as stable from sample statistics.",
                "16_bar_joint_wait": "complete adjustment exploration span carried from S-0005; longer adjustments are outside the currently represented search, not judged invalid.",
                "first_stage_minimum": "engine requires at least one computable background bar; historical SSE context without enough slow-line feature history can be missed and is an explicit coverage limit.",
                "slow_line_speed": "direction consistency does not imply constant speed; no speed-stability assumption or tail-age filtering is introduced.",
                "ma_pair_slope_min": "direction-normalized minimum of MA5 and MA10 one-bar SMA slopes, <=0 during joint wait, engine semantics from rule_engine._feature.",
            },
            "engine_format_validated": True,
            "engine_version": PROCESS_ENGINE_VERSION,
            "published_to_official_candidate_file": False,
        },
        "focused_range_smoke": smoke,
        "human_attention_window_scans": attention_windows,
        "reviewed_anchor_comparison": anchor_comparison,
        "mirror_symmetry_check": mirror,
        "independent_review_notes": [
            {"reviewer": "Astra", "scope": "read-only audit of frozen inputs and retained research points",
             "method": "checked all 7 snapshot admissions, recomputed 41 MA segments / 740 research points, and verified 13 reviewed anchor index-time mappings",
             "reported_findings": {"all_seven_research_admission_allowed": True,
                                   "all_seven_source_status": "review_required",
                                   "segment_recompute_differences": 0,
                                   "reviewed_anchor_time_mappings_valid": 13},
             "boundary": "independent code/input audit only; not independent market validation, not holdout evidence"}
        ],
        "finalization_findings": {
            "improvements": [],
            "regressions": [],
            "unknowns": ["SSE M1历史不足：该新样本所需慢线窗口/背景未能完整复现，作为unknown，不硬配未重现信号。",
                         "S4-S7新增样本中新增的MA5相关候选只说明规则覆盖不同，仍待用户形态复核，不作为已验证改进。",
                         "当前锁定资料没有独立holdout；108背景和16等待分别是本轮计算显示上限和现有样本覆盖上限，范围之外未知。"]
        },
        "input_summary": {
            "sample_revisions": sorted([[s["id"], s["revision"]] for s in samples]),
            "sample_directions": dict(sample_signs), "attention_segment_counts_by_period": dict(segment_counts),
            "cohorts": {
                "S1-S3_original": {"samples": 3, "attention_segments": sum(len(s["attention_segments"]) for s in samples if s["cohort"] == "S1-S3_original")},
                "S4-S7_added": {"samples": 4, "attention_segments": sum(len(s["attention_segments"]) for s in samples if s["cohort"] == "S4-S7_added")},
            },
            "reviewed_count": len(matches), "reviewed_runs": dict(run_counts),
            "pattern_fit_by_label": dict(Counter(m["pattern_fit"] for m in matches)),
            "outcome_by_label": dict(Counter(str(m["outcome"]) for m in matches)),
            "pattern_fit_x_outcome": [{"pattern_fit": fit, "outcome": outcome, "count": count}
                                       for (fit, outcome), count in sorted(reviewed_axes.items(), key=lambda x: str(x[0]))],
        },
        "measurement_protocol": {
            "attention_lengths": "count persisted strict research_points per human ma_segment; not treated as entry/confirmation",
            "line_direction": "count adjacent persisted strict research point changes in/out of sample direction; no interpolation",
            "joint_recovery": "to be computed from frozen bars using complete-bar SMA and continuity/quality resets; earliest bar where both short lines resume sample direction",
            "old_vs_candidate": "frozen current v2 is rescanned on all 7 human attention windows and all 13 reviewed anchors; v3 is reported beside it by global index, direction, and signal time",
            "causality": "candidate conditions must be available at confirmation time; prefix checks required",
            "mirror": "test real long/short candidate and synthetic series symmetry separately; synthetic check only demonstrates program symmetry",
            "review_feedback_handling": {
                "exact_old_point_miss": "retain as a miss at the original reviewed anchor",
                "later_joint_recovery": "record as a shift/replacement candidate with its bar delay; do not transfer the old point's pattern_fit or outcome label",
                "pattern_fit_axes": {"match": 4, "mismatch": 1, "uncertain": 2, "pending": 6},
                "pending_is_negative": False,
                "mismatch_case": "explicitly retain whether the sole reviewed mismatch is removed at the old point or appears later",
                "match_cases": "report all four reviewed shape matches individually, preserving exact/delayed/missed status",
                "uncertain_cases": "report two uncertain cases separately from matches and mismatches",
            },
            "sample_cohorts": {
                "S1-S3_original": "report their attention-window counts and candidate semantic confirmation time separately",
                "S4-S7_added": "report separately; S4 anchor is rough, S7 has no entry anchor",
            },
        },
        "run_manifest": {
            "run_id": "research-dynamic-reviewed-anchor-comparison",
            "executed_scan": "S-0005/S-0006 focused ranges, 7 complete sample attention envelopes, 13 reviewed-anchor focused ranges, prefix checks, synthetic mirror",
            "candidate_frozen": True,
            "input_hashes": input_hashes,
        },
    }
    if OUT.exists():
        prior = read_json(OUT)
        old_hashes = prior.get("run_manifest", {}).get("input_hashes", {})
        current_hashes = output["run_manifest"]["input_hashes"]
        if old_hashes and old_hashes != current_hashes:
            raise RuntimeError("protected baseline source changed since initial lock; refusing to overwrite")
        locked = prior.get("baseline", output["baseline"])
        current_samples = {x["id"]: x for x in output["baseline"]["samples"]}
        for old_sample in locked.get("samples", []):
            current_sample = current_samples.get(old_sample.get("id"))
            if not current_sample or old_sample.get("revision") != current_sample.get("revision"):
                raise RuntimeError("protected sample revision changed; refusing to update baseline")
            if old_sample.get("sample_sha256") != current_sample.get("sample_sha256"):
                raise RuntimeError("protected sample content changed without revision change; refusing to update baseline")
            if old_sample.get("snapshot_sha256") != current_sample.get("snapshot_identity_sha256"):
                raise RuntimeError("verified snapshot identity digest changed; refusing to update baseline")
            old_sample["snapshot_identity_sha256"] = old_sample["snapshot_sha256"]
            old_sample["snapshot_file_sha256"] = current_sample["snapshot_file_sha256"]
        current_matches = {(x["run_id"], x["match_id"]): x for x in output["baseline"]["reviewed_projection"]["matches"]}
        for old_match in locked.get("reviewed_projection", {}).get("matches", []):
            current_match = current_matches.get((old_match.get("run_id"), old_match.get("match_id")))
            if not current_match or old_match.get("feedback_sha256") != current_match.get("feedback_sha256"):
                raise RuntimeError("protected reviewed feedback digest changed; refusing to update baseline")
            old_match["bound_dataset_identity_sha256"] = old_match.get("bound_dataset_sha256")
            old_match["bound_dataset_file_sha256"] = current_match["bound_dataset_file_sha256"]
        locked["snapshot_hash_semantics"] = {
            "snapshot_identity_sha256": "canonical JSON digest (sorted keys, compact separators, UTF-8) of resolved snapshot object",
            "snapshot_file_sha256": "raw SHA-256 of the verified snapshot file bytes",
            "snapshot_sha256_legacy_alias": "same value as snapshot_identity_sha256 for backwards reading",
        }
        output["baseline"] = locked
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUT), "samples": len(samples), "reviewed": len(matches),
                      "runs": dict(run_counts), "segments_by_period": dict(segment_counts),
                      "smoke_seconds": {k: v["elapsed_seconds"] for k, v in smoke.items()},
                      "comparison": anchor_comparison["classification_counts"],
                      "comparison_seconds": anchor_comparison["total_engine_seconds"],
                      "attention_seconds": sum(x.get("engine_elapsed_seconds",0) for x in attention_windows["samples"]),
                      "mirror_symmetric": mirror["symmetric_index_direction_pairs"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
