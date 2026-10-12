"""One-shot frozen-snapshot execution of two narrowly bounded v2 scan windows.

Rerunning after a receipt exists is refused so the same execution cannot be duplicated.
This deliberately imports MatchingStore directly with an immutable snapshot loader;
it never imports the live data adapter or calls the running research server.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
UI = PROJECT / "research-ui"
STRATEGY_REL = Path("strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60")
STRATEGY = PROJECT / STRATEGY_REL
MACHINE = STRATEGY / "系统记录"
RECEIPT = HERE / "iteration_v2_execution.json"
SID = "STR-V2-0006"
RULE_ID = "str-v2-0006-s2-m35m60-ma10-return"
RULE_VERSION = "v2"

TARGETS = (
    {"sample_id": "S-0004", "revision": 2, "expected_direction": "short",
     "signal_source_time": "2026-09-16T00:00:00+08:00", "window_start_source_time": "2026-09-09T00:00:00+08:00"},
    {"sample_id": "S-0006", "revision": 1, "expected_direction": "long",
     "signal_source_time": "2026-08-13T10:00:00+08:00", "window_start_source_time": "2026-08-13T09:00:00+08:00"},
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_receipt(value):
    tmp = RECEIPT.with_name("." + RECEIPT.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(RECEIPT)


def snapshot_module():
    path = UI / "snapshot_resolver.py"
    spec = importlib.util.spec_from_file_location("iteration_snapshot_resolver", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load the repository snapshot resolver")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def freeze_inputs(resolver):
    snapshots = {}
    sample_rows = {}
    for request in TARGETS:
        sample_path = MACHINE / "samples" / f"{request['sample_id']}.json"
        raw_sample = sample_path.read_bytes()
        sample = json.loads(raw_sample.decode("utf-8"))
        if sample.get("id") != request["sample_id"] or sample.get("revision") != request["revision"]:
            raise RuntimeError(f"Unexpected sample identity/revision for {request['sample_id']}")
        snapshot_path, dataset = resolver.load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
        if snapshot_path.resolve() != Path(sample["snapshot_path"]).resolve() if Path(sample["snapshot_path"]).is_absolute() else snapshot_path.resolve() != (PROJECT / sample["snapshot_path"]).resolve():
            raise RuntimeError(f"Resolver returned an unexpected frozen snapshot path for {request['sample_id']}")
        for key in ("dataset_id", "contract_id", "timeframe"):
            if dataset.get(key) != sample.get(key):
                raise RuntimeError(f"{request['sample_id']} frozen dataset {key} mismatch")
        times = [bar.get("source_time") for bar in dataset.get("bars", [])]
        if times.count(request["signal_source_time"]) != 1 or times.count(request["window_start_source_time"]) != 1:
            raise RuntimeError(f"{request['sample_id']} requested source_time does not map uniquely")
        start_bar = next(bar for bar in dataset["bars"] if bar.get("source_time") == request["window_start_source_time"])
        signal_bar = next(bar for bar in dataset["bars"] if bar.get("source_time") == request["signal_source_time"])
        for name, bar in (("window start", start_bar), ("signal", signal_bar)):
            if bar.get("is_complete") is not True:
                raise RuntimeError(f"{request['sample_id']} {name} is not a completed bar")
        if start_bar.get("gap_before") not in (False, None, 0, "0"):
            raise RuntimeError(f"{request['sample_id']} window starts with a gap")
        key = (dataset["contract_id"], dataset["timeframe"])
        if key in snapshots:
            raise RuntimeError("Duplicate frozen scan target")
        snapshots[key] = copy.deepcopy(dataset)
        sample_rows[request["sample_id"]] = {
            "sample_path": str(sample_path), "sample_sha256": sha(raw_sample),
            "snapshot_path": str(snapshot_path), "snapshot_sha256": sha(snapshot_path.read_bytes()),
            "snapshot_resolver_verified": True, "dataset_id": dataset["dataset_id"],
            "contract_id": dataset["contract_id"], "timeframe": dataset["timeframe"],
            "window_start": {"source_time": start_bar["source_time"], "time": start_bar["time"]},
            "signal": {"source_time": signal_bar["source_time"], "time": signal_bar["time"]},
            "expected_direction": request["expected_direction"], "revision": sample["revision"],
        }
    return snapshots, sample_rows


def protected_state():
    rules_dir = MACHINE / "rules" / RULE_ID
    candidate = STRATEGY / "当前研究" / "候选规则.json"
    index = PROJECT / "strategy-research-v2" / "index.json"
    progress = MACHINE / "history" / "review-progress.json"
    paths = {
        "candidate_rule": candidate,
        "imported_v1": rules_dir / "v1.json",
        "imported_v2": rules_dir / "v2.json",
        "root_index": index,
        "review_progress_file": progress,
    }
    for sid in ("S-0001", "S-0002", "S-0003", "S-0004", "S-0005", "S-0006"):
        paths[f"sample_{sid}"] = MACHINE / "samples" / f"{sid}.json"
    for item in TARGETS:
        sample = read_json(MACHINE / "samples" / f"{item['sample_id']}.json")
        raw = Path(sample["snapshot_path"])
        snap = raw if raw.is_absolute() else PROJECT / raw
        paths[f"snapshot_{item['sample_id']}"] = snap
    missing = [key for key, path in paths.items() if not path.is_file()]
    if missing:
        raise RuntimeError("Missing protected inputs: " + ", ".join(missing))
    protected = {key: {"path": str(path), "sha256": sha(path.read_bytes())} for key, path in paths.items()}
    old_feedback = {}
    scans = MACHINE / "scans"
    if scans.exists():
        for path in sorted(scans.glob("*/feedback.json")):
            old_feedback[str(path)] = sha(path.read_bytes())
    protected["existing_feedback_files"] = old_feedback
    index_data = read_json(index)
    progress_data = read_json(progress)
    root_cursor = index_data["strategies"][SID].get("review_progress")
    if root_cursor != progress_data:
        raise RuntimeError("Root index and standalone review-progress file disagree before scan")
    protected["review_cursor_value"] = root_cursor
    return protected


def verify_protected(before):
    paths = {key: Path(value["path"]) for key, value in before.items() if isinstance(value, dict) and "path" in value}
    after = {key: {"path": str(path), "sha256": sha(path.read_bytes())} for key, path in paths.items()}
    for key, old in before.get("existing_feedback_files", {}).items():
        path = Path(key)
        if not path.is_file() or sha(path.read_bytes()) != old:
            raise RuntimeError(f"Existing feedback changed: {path}")
    index_data = read_json(PROJECT / "strategy-research-v2" / "index.json")
    progress_data = read_json(MACHINE / "history" / "review-progress.json")
    cursor = index_data["strategies"][SID].get("review_progress")
    if cursor != before.get("review_cursor_value") or progress_data != before.get("review_cursor_value"):
        raise RuntimeError("Review cursor changed during scan")
    changed = {key: {"before": before[key]["sha256"], "after": after[key]["sha256"]}
               for key in paths if before[key]["sha256"] != after[key]["sha256"]}
    return {"protected_files_after": after, "existing_feedback_unchanged": True,
            "review_cursor_unchanged": True, "review_cursor": cursor, "changed_protected_files": changed}


def main():
    # Existing receipt blocks every rerun, including partial/crashed executions.
    if RECEIPT.exists():
        print(json.dumps({"refused": True, "reason": "receipt_already_exists_no_repeat_scan", "receipt": str(RECEIPT)}, ensure_ascii=False))
        return 3

    resolver = snapshot_module()
    snapshots, sample_rows = freeze_inputs(resolver)
    candidate = read_json(STRATEGY / "当前研究" / "候选规则.json")
    if candidate.get("strategy_id") != SID or candidate.get("rule", {}).get("rule_id") != RULE_ID or candidate.get("rule", {}).get("version") != RULE_VERSION:
        raise RuntimeError("Current candidate is not the expected STR-V2-0006 v2 rule")
    rule_path = MACHINE / "rules" / RULE_ID / f"{RULE_VERSION}.json"
    rule_file = read_json(rule_path)
    imported = {k: v for k, v in rule_file.items() if k != "imported_at"}
    if imported != candidate["rule"]:
        raise RuntimeError("Imported v2 rule differs from the current candidate bytes")
    if candidate["rule"].get("directions") != ["long", "short"]:
        raise RuntimeError("Expected v2 long/short mirror rule")

    before = protected_state()
    receipt = {
        "schema": "str-v2-0006-minimal-v2-execution/v1", "status": "started",
        "purpose": "narrow execution-path check only; machine matches remain unreviewed and are not new independent validation",
        "rule": {"strategy_id": SID, "rule_id": RULE_ID, "version": RULE_VERSION,
                 "candidate_path": str(STRATEGY / "当前研究" / "候选规则.json"), "imported_rule_path": str(rule_path),
                 "sha256": before["candidate_rule"]["sha256"], "v1_sha256": before["imported_v1"]["sha256"],
                 "v2_sha256": before["imported_v2"]["sha256"], "directions": candidate["rule"]["directions"]},
        "samples": sample_rows, "before": before, "runs": [],
        "run_count_limit": 2, "match_count_limit_per_window": 1,
        "live_adapter_used": False, "research_refresh_called": False,
        "human_feedback_submitted": False, "review_cursor_updated": False,
        "new_run_feedback_files_initialized_empty_by_matching_store": True,
    }
    write_receipt(receipt)

    sys.path.insert(0, str(UI))
    from store import Store
    from matching_store import MatchingStore

    store = Store(PROJECT)
    matching = MatchingStore(store, lambda symbol, timeframe, contract_id: copy.deepcopy(snapshots[(contract_id, timeframe)]), recover=False)
    for request in TARGETS:
        sample_info = sample_rows[request["sample_id"]]
        target = {"contract_id": sample_info["contract_id"], "timeframe": sample_info["timeframe"]}
        body = {"rule_id": RULE_ID, "rule_version": RULE_VERSION, "targets": [target],
                "from_time": sample_info["window_start"]["time"], "to_time": sample_info["signal"]["time"]}
        started = matching.start_scan(SID, body)
        run_record = {"run_id": started["run_id"], "requested_sample_id": request["sample_id"],
                      "expected_direction": request["expected_direction"], "target": target,
                      "from_time": body["from_time"], "to_time": body["to_time"],
                      "from_source_time": sample_info["window_start"]["source_time"],
                      "to_source_time": sample_info["signal"]["source_time"], "status": started["status"]}
        receipt["runs"].append(run_record)
        receipt["status"] = "running"
        write_receipt(receipt)

        deadline = time.monotonic() + 180
        while True:
            result = matching.get_run(SID, started["run_id"])
            manifest = result["run"]
            if manifest.get("status") not in ("queued", "running"):
                break
            if time.monotonic() >= deadline:
                run_record["status"] = "timeout_pending"
                write_receipt(receipt)
                raise TimeoutError(f"Scan remains active: {started['run_id']}")
            time.sleep(0.25)

        matches = result.get("matches", [])
        run_record.update({
            "status": manifest.get("status"), "match_count": len(matches),
            "matches": [{"match_id": match.get("match_id"), "signal_time": match.get("signal_time"),
                         "signal_source_time": match.get("signal_source_time"), "direction": match.get("direction"),
                         "rule_id": match.get("rule_id"), "rule_version": match.get("rule_version"),
                         "queue_state": match.get("queue_state"), "quality_flags": match.get("quality_flags"),
                         "process_stages": match.get("process_stages")} for match in matches],
            "target_outcomes": manifest.get("target_outcomes"), "coverage": manifest.get("coverage"),
            "errors": manifest.get("errors"), "engine_version": manifest.get("engine_version"),
            "quality_policy_version": manifest.get("quality_policy_version"),
            "performance_evaluated": manifest.get("performance_evaluated"),
            "frozen_rule_path": str(MACHINE / "scans" / started["run_id"] / "rule.json"),
            "frozen_dataset_path": str(MACHINE / "scans" / started["run_id"] / "datasets" / "D-001.json"),
        })
        write_receipt(receipt)
        if len(matches) > 1:
            raise RuntimeError(f"Window exceeded the one-match limit: {started['run_id']} has {len(matches)} matches")
        if manifest.get("status") not in ("completed", "partial"):
            raise RuntimeError(f"Scan did not complete successfully: {started['run_id']} status={manifest.get('status')}")
        if len(matches) == 1:
            match = matches[0]
            if match.get("direction") != request["expected_direction"]:
                raise RuntimeError(f"Unexpected direction in {started['run_id']}: {match.get('direction')}")
            if match.get("signal_time") != sample_info["signal"]["time"]:
                raise RuntimeError(f"Match did not occur at the requested signal bar in {started['run_id']}")
            if match.get("rule_version") != RULE_VERSION:
                raise RuntimeError(f"Run match has unexpected frozen rule version in {started['run_id']}")
            if match.get("queue_state") != "pending":
                raise RuntimeError(f"New machine match was not pending/unreviewed in {started['run_id']}")

    receipt["protection"] = verify_protected(before)
    if receipt["protection"]["changed_protected_files"]:
        receipt["status"] = "protection_failure"
        write_receipt(receipt)
        raise RuntimeError("A protected file changed during the execution")
    receipt["status"] = "completed"
    receipt["completed_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    write_receipt(receipt)
    print(json.dumps({"receipt": str(RECEIPT), "status": receipt["status"],
                      "runs": [{"run_id": r["run_id"], "status": r["status"], "match_count": r["match_count"],
                                "matches": r["matches"]} for r in receipt["runs"]],
                      "protection": receipt["protection"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
