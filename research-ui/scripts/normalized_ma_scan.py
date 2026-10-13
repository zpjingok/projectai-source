#!/usr/bin/env python3
"""Run the normalized MA mode-3 candidates on verified frozen sources.

The receipt is an idempotency guard. The script never edits source samples,
snapshots, research evidence, or review feedback. STR-V2-0007 runs are marked
as cross-topic machine exploration because that strategy currently has no
eligible human samples.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[2]
UI = PROJECT / "research-ui"
STUDY_ROOT = PROJECT / "strategy-research-v2"
RECEIPT = PROJECT / "runtime" / "logs" / "normalized-ma-20261013-receipt.json"
SCAN_BARS = 1000
STRATEGIES = {
    "STR-V2-0006": "STR-V2-0006_入场研究_S2-M35M60",
    "STR-V2-0007": "STR-V2-0007_入场研究_S3-M5M10M20",
}
sys.path.insert(0, str(UI))

from matching_store import MatchingStore  # noqa: E402
from process_rule_engine import scan_dataset, validate_rule  # noqa: E402
from quality import research_admission, row_quality  # noqa: E402
from snapshot_resolver import canonical_snapshot_bytes, load_verified_snapshot  # noqa: E402
from store import Store  # noqa: E402


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def digest_file(path: Path) -> str:
    return digest_bytes(path.read_bytes())


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sample_sources(store: Store, strategy_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    item = store._item(strategy_id)
    folder = store._folder_path(item)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    sample_refs: list[dict[str, Any]] = []
    errors: list[str] = []
    for sample in store.samples(strategy_id):
        if sample.get("deleted"):
            continue
        try:
            path, dataset = load_verified_snapshot(PROJECT, folder, sample)
            contract = sample.get("contract_id")
            timeframe = sample.get("timeframe")
            if not isinstance(contract, str) or not isinstance(timeframe, str):
                raise ValueError("current sample has no contract_id/timeframe")
            if dataset.get("contract_id") != contract or dataset.get("timeframe") != timeframe:
                raise ValueError("snapshot identity differs from the current sample")
            identity = canonical_snapshot_bytes(dataset)
            ref = {
                "sample_id": sample["id"], "revision": sample.get("revision"),
                "sample_updated_at": sample.get("updated_at"),
                "contract_id": contract, "timeframe": timeframe,
                "dataset_id": dataset.get("dataset_id"),
                "digest": digest_bytes(identity),
                "snapshot_path": str(path.relative_to(PROJECT)),
                "entry_time": sample.get("entry_time", sample.get("decision_time")),
                "direction": sample.get("direction"),
                "dataset": dataset, "selected_for_scan": False,
            }
            ref["shape"] = check_snapshot_shape(ref)
            sample_refs.append(ref)
            grouped.setdefault((contract, timeframe), []).append(ref)
        except Exception as exc:
            errors.append(f"{sample.get('id', '<unknown>')}: {type(exc).__name__}: {exc}")
    if errors:
        raise RuntimeError(f"{strategy_id} has unreadable or invalid active frozen samples: " + "; ".join(errors))
    if not grouped:
        raise RuntimeError(f"{strategy_id} has no current valid frozen samples")
    sources = []
    for key, candidates in sorted(grouped.items()):
        # Prefer the broadest frozen range, then the newest current revision;
        # never combine bars from distinct snapshots.
        chosen = max(candidates, key=lambda ref: (
            ref["shape"]["row_count"],
            float(ref["shape"]["last_time"])-float(ref["shape"]["first_time"]),
            float(ref["shape"]["last_time"]),
            int(ref.get("revision") or 0),
            str(ref.get("sample_updated_at") or ""),
            str(ref["dataset_id"]),
        ))
        chosen["selected_for_scan"] = True
        admitted_rows = []
        for index, bar in enumerate(chosen["dataset"]["bars"]):
            okay, _, _ = row_quality(bar, research_context=True)
            if okay:
                admitted_rows.append((index, float(bar["time"])))
        if not admitted_rows:
            raise RuntimeError(f"no research-admitted completed bars in {chosen['dataset_id']}")
        window = admitted_rows[-SCAN_BARS:]
        chosen["scan_range"] = {
            "bars_requested": SCAN_BARS,
            "eligible_completed_bars_in_source": len(admitted_rows),
            "eligible_completed_bars_selected": len(window),
            "from_time": window[0][1], "to_time": window[-1][1],
            "from_row_index": window[0][0], "to_row_index": window[-1][0],
        }
        chosen["research_admission"] = research_admission(chosen["dataset"])
        if not chosen["research_admission"].get("allowed"):
            raise RuntimeError(f"research admission denied for {chosen['dataset_id']}: {chosen['research_admission'].get('blocking_reasons')}")
        chosen["source_sample_ids"] = sorted(ref["sample_id"] for ref in candidates)
        chosen["source_refs"] = [{k: ref[k] for k in ("sample_id", "revision", "dataset_id", "digest", "snapshot_path", "shape", "selected_for_scan", "entry_time", "direction")} for ref in candidates]
        sources.append(chosen)
    return sources, sample_refs


def check_snapshot_shape(source: dict[str, Any]) -> dict[str, Any]:
    dataset = source["dataset"]
    bars = dataset.get("bars")
    if not isinstance(bars, list) or not bars:
        raise ValueError(f"empty or invalid bars in {source['dataset_id']}")
    times = []
    for index, bar in enumerate(bars):
        if not isinstance(bar, dict) or isinstance(bar.get("time"), bool):
            raise ValueError(f"invalid completed-bar time at row {index} in {source['dataset_id']}")
        try:
            stamp = float(bar["time"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"missing or invalid completed-bar time at row {index} in {source['dataset_id']}")
        if not math.isfinite(stamp):
            raise ValueError(f"non-finite completed-bar time at row {index} in {source['dataset_id']}")
        if times and stamp <= times[-1]:
            raise ValueError(f"bar times are not strictly increasing in {source['dataset_id']}")
        times.append(stamp)
    return {
        "row_count": len(bars),
        "first_time": bars[0].get("time"),
        "last_time": bars[-1].get("time"),
        "first_source_time": bars[0].get("source_time", bars[0].get("time")),
        "last_source_time": bars[-1].get("source_time", bars[-1].get("time")),
        "time_basis": dataset.get("time_basis"),
        "source": dataset.get("source"),
        "status": dataset.get("status"),
        "review_flags": dataset.get("review_flags") or [],
        "conflicts_count": len(dataset.get("conflicts") or []),
    }


def protected_files(store: Store, source_files: list[Path]) -> list[Path]:
    paths = [STUDY_ROOT / "index.json"]
    for strategy_id, folder_name in STRATEGIES.items():
        folder = PROJECT / "strategy-research-v2" / folder_name
        for relative in (
            "当前研究/研究依据.json",
            "当前研究/已评价命中.json",
            "系统记录/history/review-progress.json",
            "系统记录/samples/current-index.json",
        ):
            candidate = folder / relative
            if candidate.exists():
                paths.append(candidate)
        sample_dir = folder / "系统记录" / "samples"
        if sample_dir.exists():
            paths.extend(p for p in sample_dir.rglob("*") if p.is_file())
        scan_root = folder / "系统记录" / "scans"
        if scan_root.exists():
            paths.extend(p for p in scan_root.glob("*/feedback.json") if p.is_file())
    paths.extend(source_files)
    return sorted(set(p.resolve() for p in paths))


def file_snapshot(paths: list[Path]) -> dict[str, str]:
    return {p.relative_to(PROJECT).as_posix(): digest_file(p) for p in paths}


def load_rule(path: Path, strategy_id: str) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    envelope = json.loads(raw)
    if set(envelope) != {"strategy_id", "rule"} or envelope["strategy_id"] != strategy_id:
        raise ValueError(f"candidate envelope invalid: {path}")
    rule = validate_rule(envelope["rule"])
    if rule["version"] != "v1" or rule["status"] != "candidate" or rule["purpose"] != "entry":
        raise ValueError(f"candidate status/version/purpose mismatch: {path}")
    return rule, digest_bytes(raw)


def hit_signature(hit: dict[str, Any]) -> dict[str, Any]:
    return {key: hit.get(key) for key in ("direction", "signal_time", "time", "start_time", "end_time", "overall_range", "stages")}


def prefix_validation(rule: dict[str, Any], dataset: dict[str, Any], official_hits: list[dict[str, Any]], from_time: float, to_time: float) -> dict[str, Any]:
    bars = dataset["bars"]
    admission = research_admission(dataset)
    if not admission.get("allowed"):
        raise ValueError(f"prefix check research admission denied: {admission.get('blocking_reasons')}")
    if official_hits:
        cutoff = max(float(hit.get("signal_time", hit.get("time"))) for hit in official_hits)
    else:
        cutoff = to_time
    prefix_bars = [bar for bar in bars if float(bar["time"]) <= cutoff]
    if not prefix_bars:
        raise ValueError("prefix cutoff removed the complete input prefix")
    admitted = {"admitted": True, "policy_version": admission["policy_version"]}
    full_hits, full_errors = scan_dataset(rule, dataset, from_time=from_time, to_time=cutoff, quality_context=admitted)
    prefix_dataset = {**dataset, "bars": prefix_bars}
    prefix_hits, prefix_errors = scan_dataset(rule, prefix_dataset, from_time=from_time, to_time=cutoff, quality_context=admitted)
    left = [hit_signature(hit) for hit in full_hits]
    right = [hit_signature(hit) for hit in prefix_hits]
    left_hash = digest_bytes(canonical_json(left).encode("utf-8"))
    right_hash = digest_bytes(canonical_json(right).encode("utf-8"))
    return {
        "cutoff_time": cutoff,
        "cutoff_source_time": prefix_bars[-1].get("source_time", prefix_bars[-1].get("time")),
        "prefix_row_count": len(prefix_bars),
        "full_dataset_row_count": len(bars),
        "full_prefix_match_count": len(left),
        "truncated_prefix_match_count": len(right),
        "full_prefix_signature_sha256": left_hash,
        "truncated_prefix_signature_sha256": right_hash,
        "same_matches_through_cutoff": left == right,
        "full_scan_error_count": len(full_errors),
        "truncated_scan_error_count": len(prefix_errors),
    }


def anchor_reconciliation(source: dict[str, Any], matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bars = source["dataset"]["bars"]
    time_to_index = {float(row["time"]): index for index, row in enumerate(bars)}
    match_rows = []
    for hit in matches:
        signal_time = hit.get("signal_time", hit.get("time"))
        if signal_time is None or float(signal_time) not in time_to_index:
            continue
        match_rows.append((time_to_index[float(signal_time)], hit))
    range_from = float(source["scan_range"]["from_time"])
    range_to = float(source["scan_range"]["to_time"])
    result = []
    for ref in source["source_refs"]:
        anchor = ref.get("entry_time")
        row = {"sample_id": ref["sample_id"], "revision": ref.get("revision"), "anchor_time": anchor, "direction": ref.get("direction"), "selected_dataset_id": source["dataset_id"], "sample_dataset_id": ref["dataset_id"]}
        if anchor is None:
            row.update(status="unknown_no_precise_user_anchor", exact_hit=None, nearest_signal_bars=None)
        elif ref["dataset_id"] != source["dataset_id"] or ref["digest"] != source["digest"]:
            row.update(status="unknown_alternate_snapshot_not_formally_scanned", exact_hit=None, nearest_signal_bars=None)
        elif float(anchor) < range_from or float(anchor) > range_to:
            row.update(status="unknown_outside_fixed_scan_range", exact_hit=None, nearest_signal_bars=None)
        elif float(anchor) not in time_to_index:
            row.update(status="anchor_time_not_in_source_bars", exact_hit=False, nearest_signal_bars=None)
        else:
            anchor_index = time_to_index[float(anchor)]
            exact = any(hit.get("direction") == ref.get("direction") and float(hit.get("signal_time", hit.get("time", -1))) == float(anchor) for _, hit in match_rows)
            nearest = min(match_rows, key=lambda pair: abs(pair[0]-anchor_index), default=None)
            row.update(
                status="checked_in_fixed_scan_range",
                exact_hit=exact,
                nearest_signal_time=(nearest[1].get("signal_time", nearest[1].get("time")) if nearest else None),
                nearest_signal_direction=(nearest[1].get("direction") if nearest else None),
                nearest_signal_bars=(nearest[0]-anchor_index if nearest else None),
            )
        result.append(row)
    return result


def run_record(store: Store, matching: MatchingStore, strategy_id: str, rule: dict[str, Any], source: dict[str, Any], target_record: dict[str, Any], receipt: dict[str, Any]) -> None:
    runs = matching.list_runs(strategy_id)
    if target_record.get("run_id"):
        run_id = target_record["run_id"]
    else:
        prior = [run for run in runs if run.get("rule_id") == rule["rule_id"] and run.get("rule_version") == rule["version"] and run.get("targets") == [{"contract_id": source["contract_id"], "timeframe": source["timeframe"]}] and run.get("from_time") == source["scan_range"]["from_time"] and run.get("to_time") == source["scan_range"]["to_time"] and run.get("created_at", "") >= receipt["started_at"]]
        if len(prior) > 1:
            raise RuntimeError(f"ambiguous prior run for {strategy_id} {source['dataset_id']}; refusing to duplicate")
        if prior:
            run_id = prior[0]["run_id"]
        else:
            created = matching.start_scan(strategy_id, {
                "rule_id": rule["rule_id"],
                "rule_version": rule["version"],
                "targets": [{"contract_id": source["contract_id"], "timeframe": source["timeframe"]}],
                "from_time": source["scan_range"]["from_time"],
                "to_time": source["scan_range"]["to_time"],
            })
            run_id = created["run_id"]
        target_record["run_id"] = run_id
        target_record["status"] = "running"
        write_json(RECEIPT, receipt)
    folder = store._machine_dir(store._item(strategy_id), "scans") / run_id
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        manifest = read_json(folder / "manifest.json")
        if manifest.get("status") not in ("queued", "running"):
            break
        time.sleep(1)
    else:
        target_record.update({"status": "timeout", "manifest_path": str((folder / "manifest.json").relative_to(PROJECT))})
        write_json(RECEIPT, receipt)
        raise TimeoutError(f"scan timeout: {strategy_id}/{run_id}")
    matches = read_json(folder / "matches.json")
    directions = {"long": 0, "short": 0}
    for match in matches:
        if match.get("direction") in directions:
            directions[match["direction"]] += 1
    coverage = manifest.get("coverage") or []
    if len(coverage) != 1:
        raise RuntimeError(f"expected one scan target in {run_id}, found {len(coverage)}")
    target_record.update({
        "status": manifest.get("status"),
        "engine_version": manifest.get("engine_version"),
        "quality_policy_version": manifest.get("quality_policy_version"),
        "dataset_ids": manifest.get("dataset_ids"),
        "match_count": manifest.get("match_count"),
        "direction_counts": directions,
        "evaluated_candidates": manifest.get("diagnostics", {}).get("evaluated_candidates"),
        "excluded_candidates": manifest.get("diagnostics", {}).get("excluded_candidates"),
        "target_outcomes": manifest.get("target_outcomes"),
        "errors": manifest.get("errors"),
        "coverage": coverage[0],
        "manifest_path": str((folder / "manifest.json").relative_to(PROJECT)),
        "matches_path": str((folder / "matches.json").relative_to(PROJECT)),
        "scan_range": source["scan_range"],
        "anchor_reconciliation": anchor_reconciliation(source, matches),
        "prefix_validation": prefix_validation(rule, source["dataset"], matches, source["scan_range"]["from_time"], source["scan_range"]["to_time"]),
    })
    if manifest.get("status") != "completed" or manifest.get("errors"):
        raise RuntimeError(f"scan did not complete cleanly: {strategy_id}/{run_id} status={manifest.get('status')} errors={manifest.get('errors')}")
    if not target_record["prefix_validation"]["same_matches_through_cutoff"] or target_record["prefix_validation"]["full_scan_error_count"] or target_record["prefix_validation"]["truncated_scan_error_count"]:
        raise RuntimeError(f"prefix truncation validation failed: {strategy_id}/{run_id}")
    write_json(RECEIPT, receipt)


def main() -> int:
    store = Store(PROJECT, STUDY_ROOT)
    cache: dict[tuple[str, str], dict[str, Any]] = {}
    sources_0006, sample_refs_0006 = sample_sources(store, "STR-V2-0006")
    for source in sources_0006:
        cache[(source["contract_id"], source["timeframe"])] = source
    source_files = sorted({PROJECT / ref["snapshot_path"] for ref in sample_refs_0006})
    selected_by_key = {(source["contract_id"], source["timeframe"]): source for source in sources_0006}
    sample_ref_mappings = []
    for ref in sample_refs_0006:
        selected = selected_by_key[(ref["contract_id"], ref["timeframe"])]
        sample_ref_mappings.append({
            key: ref[key] for key in ("sample_id", "revision", "contract_id", "timeframe", "dataset_id", "digest", "snapshot_path", "entry_time", "direction", "selected_for_scan")
        } | {"selected_dataset_id": selected["dataset_id"], "selected_snapshot_path": selected["snapshot_path"]})
    rules: dict[str, dict[str, Any]] = {}
    rule_hashes: dict[str, str] = {}
    for sid in STRATEGIES:
        item = store._item(sid)
        rule_path = store._folder_path(item) / "当前研究" / "候选规则.json"
        rules[sid], rule_hashes[sid] = load_rule(rule_path, sid)
    receipt_exists = RECEIPT.exists()
    matching = MatchingStore(store, lambda symbol, timeframe, cid: copy.deepcopy(cache[(cid, timeframe)]["dataset"]), recover=False)
    for sid, rule in rules.items():
        imported = matching.put_rule(sid, rule)
        if imported.get("rule_id") != rule["rule_id"] or imported.get("version") != rule["version"]:
            raise RuntimeError(f"MatchingStore did not import the expected candidate: {sid}")
    target_groups = {
        "STR-V2-0006": [{**source, "classification": "development_fit_on_current_strategy_frozen_sources"} for source in sources_0006],
        "STR-V2-0007": [{**source, "classification": "cross_topic_machine_exploration_only_not_human_sample_evidence"} for source in sources_0006],
    }
    signature = {
        sid: [{key: source[key] for key in ("contract_id", "timeframe", "dataset_id", "digest", "scan_range")} for source in target_groups[sid]]
        for sid in STRATEGIES
    }
    if receipt_exists:
        receipt = read_json(RECEIPT)
        if receipt.get("candidate_sha256") != rule_hashes or receipt.get("source_signature") != signature:
            raise RuntimeError("existing receipt belongs to different candidates or inputs; inspect it before retrying")
        if receipt.get("status") == "completed":
            print(json.dumps({"already_complete": True, "receipt": str(RECEIPT.relative_to(PROJECT))}, ensure_ascii=False))
            return 0
    else:
        preexisting = {sid: [run.get("run_id") for run in matching.list_runs(sid) if run.get("rule_id") == rules[sid]["rule_id"] and run.get("rule_version") == rules[sid]["version"]] for sid in STRATEGIES}
        if any(preexisting.values()):
            raise RuntimeError(f"candidate version already has runs but no idempotency receipt: {preexisting}")
        receipt = {
            "schema": "normalized-ma-scan-receipt/v1",
            "campaign_id": "normalized-ma-20261013",
            "started_at": utc_now(),
            "status": "running",
            "candidate_sha256": rule_hashes,
            "source_signature": signature,
            "source_count_unique_contract_timeframe": len(sources_0006),
            "source_sample_ref_count": len(sample_refs_0006),
            "human_evidence_before": {
                sid: {
                    "sample_count": len(read_json(PROJECT / "strategy-research-v2" / STRATEGIES[sid] / "系统记录/samples/current-index.json").get("samples", [])),
                    "reviewed_count": read_json(PROJECT / "strategy-research-v2" / STRATEGIES[sid] / "当前研究/研究依据.json").get("reviewed_count"),
                    "review_progress": read_json(PROJECT / "strategy-research-v2" / STRATEGIES[sid] / "系统记录/history/review-progress.json"),
                } for sid in STRATEGIES
            },
            "sources": [{key: source[key] for key in ("contract_id", "timeframe", "dataset_id", "digest", "snapshot_path", "source_sample_ids", "source_refs", "shape", "scan_range", "research_admission")} for source in sources_0006],
            "sample_ref_to_selected_source": sample_ref_mappings,
            "runs": {sid: [] for sid in STRATEGIES},
            "protected_before": file_snapshot(protected_files(store, source_files)),
            "limitations": [
                "每个唯一合约/周期固定扫描选中快照最近至多1000根research-admitted完成柱；特征预热仍读取完整冻结历史。",
                "机器扫描命中不是人工形态标签、交易绩效或独立样本外验证。",
                "STR-V2-0007 当前有效样本和已评价证据为零；其 0006 冻结行情扫描仅作跨主题机器探索。",
            ],
        }
        write_json(RECEIPT, receipt)
    for sid in STRATEGIES:
        by_signature = {(row["contract_id"], row["timeframe"], row["dataset_id"]): row for row in receipt["runs"][sid]}
        for source in target_groups[sid]:
            key = (source["contract_id"], source["timeframe"], source["dataset_id"])
            record = by_signature.get(key)
            if record and record.get("status") == "completed" and record.get("prefix_validation", {}).get("same_matches_through_cutoff") is True:
                continue
            if record is None:
                record = {
                    "contract_id": source["contract_id"],
                    "timeframe": source["timeframe"],
                    "dataset_id": source["dataset_id"],
                    "source_sample_ids": source["source_sample_ids"],
                    "classification": source["classification"],
                    "status": "pending",
                }
                receipt["runs"][sid].append(record)
                by_signature[key] = record
                write_json(RECEIPT, receipt)
            run_record(store, matching, sid, rules[sid], source, record, receipt)
    after = file_snapshot(protected_files(store, source_files))
    receipt["protected_after"] = after
    receipt["protected_unchanged"] = receipt["protected_before"] == after
    receipt["completed_at"] = utc_now()
    receipt["status"] = "completed" if receipt["protected_unchanged"] else "failed_protection_check"
    write_json(RECEIPT, receipt)
    summaries = {}
    for sid in STRATEGIES:
        records = receipt["runs"][sid]
        summaries[sid] = {
            "run_count": len(records),
            "target_count": len(records),
            "matched_run_count": sum(1 for row in records if row.get("match_count", 0) > 0),
            "match_count": sum(int(row.get("match_count") or 0) for row in records),
            "direction_counts": {direction: sum(int(row.get("direction_counts", {}).get(direction, 0)) for row in records) for direction in ("long", "short")},
            "statuses": {status: sum(1 for row in records if row.get("status") == status) for status in sorted({row.get("status") for row in records})},
            "prefix_checks_passed": all(row.get("prefix_validation", {}).get("same_matches_through_cutoff") is True for row in records),
        }
    print(json.dumps({"receipt": str(RECEIPT.relative_to(PROJECT)), "protected_unchanged": receipt["protected_unchanged"], "summaries": summaries}, ensure_ascii=False, indent=2))
    return 0 if receipt["status"] == "completed" and all(s["statuses"].get("completed", 0) == s["target_count"] and s["prefix_checks_passed"] for s in summaries.values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
