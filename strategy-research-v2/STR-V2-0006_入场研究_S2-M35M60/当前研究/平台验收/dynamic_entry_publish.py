"""Prepare and execute the two bounded, frozen-data v3 development scans.

This file is intentionally not run as part of authoring.  Execution is gated by
the parent task after the final dynamic_entry_iteration.json has been reviewed.
It uses Store/MatchingStore for rule registration and scan lifecycle, and the
repository snapshot resolver for identity-checked immutable input data.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path(r"E:\BaiduSyncdisk\ProjectAI\123")
ROOT = PROJECT / "strategy-research-v2"
UI = PROJECT / "research-ui"
STRATEGY_REL = Path("strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60")
STRATEGY = PROJECT / STRATEGY_REL
CURRENT = STRATEGY / "当前研究"
MACHINE = STRATEGY / "系统记录"
ACCEPTANCE = CURRENT / "平台验收"
ANALYSIS = CURRENT / "dynamic_entry_iteration.json"
CURRENT_CANDIDATE = CURRENT / "候选规则.json"
RECEIPT = ACCEPTANCE / "dynamic_entry_publish_receipt.json"
SID = "STR-V2-0006"
RULE_ID = "str-v2-0006-s2-m35m60-ma10-return"
RULE_VERSION = "v3"
ENGINE_VERSION = "process-rule-engine/v1.2"

# These are the two explicitly authorized development anchors.  The prior
# completed bar is resolved from each identity-checked frozen dataset at run
# time, so the request window is exactly prior bar through requested bar.
TARGETS = (
    {"sample_id": "S-0005", "revision": 2, "source_time": "2025-08-20T00:00:00+08:00", "direction": "short"},
    {"sample_id": "S-0006", "revision": 1, "source_time": "2026-08-13T10:00:00+08:00", "direction": "long"},
)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_receipt(value: dict) -> None:
    """Atomically update the one-shot receipt; never replace a prior execution."""
    if not RECEIPT.exists():
        ACCEPTANCE.mkdir(parents=True, exist_ok=True)
    tmp = RECEIPT.with_name(f".{RECEIPT.name}.{time.time_ns()}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(RECEIPT)


def snapshot_resolver_module():
    spec = importlib.util.spec_from_file_location("dynamic_entry_snapshot_resolver", UI / "snapshot_resolver.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load the repository snapshot resolver")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_candidate(iteration: dict):
    frozen = iteration.get("frozen_comparison_candidate")
    if not isinstance(frozen, dict) or not isinstance(frozen.get("rule"), dict):
        raise RuntimeError("Final analysis JSON has no frozen comparison candidate")
    rule = frozen["rule"]
    if rule.get("rule_id") != RULE_ID or rule.get("version") != RULE_VERSION:
        raise RuntimeError("Frozen candidate identity is not the expected same-rule v3")
    if rule.get("schema") != "research.process-rule/v1":
        raise RuntimeError("Frozen candidate is not a process rule")
    if rule.get("directions") != ["long", "short"]:
        raise RuntimeError("Frozen candidate must retain the specified long/short mirror directions")
    if frozen.get("engine_format_validated") is not True or frozen.get("engine_version") != ENGINE_VERSION:
        raise RuntimeError("Frozen candidate format/engine evidence is missing or stale")
    sys.path.insert(0, str(UI))
    from rule_engine import validate_rule
    return validate_rule(rule)


def expected_input_hashes(iteration: dict) -> dict:
    hashes = iteration.get("run_manifest", {}).get("input_hashes")
    if not isinstance(hashes, dict):
        raise RuntimeError("Analysis JSON does not contain its measurement-baseline input hashes")
    required = {"sample_index", "candidate", "reviewed_projection", "review_cursor"}
    if required - set(hashes):
        raise RuntimeError("Measurement baseline is missing protected hashes: " + ", ".join(sorted(required - set(hashes))))
    return hashes


def baseline_path_hashes(iteration: dict) -> dict:
    """Recheck fixed inputs captured by the earlier measurement baseline."""
    expected = expected_input_hashes(iteration)
    paths = {
        "sample_index": MACHINE / "samples" / "current-index.json",
        "candidate": CURRENT_CANDIDATE,
        "reviewed_projection": MACHINE / "history" / "current-evaluated-evidence.json",
        "review_cursor": MACHINE / "history" / "review-progress.json",
    }
    for key, path in paths.items():
        if not path.is_file() or sha_file(path) != expected[key]:
            raise RuntimeError(f"A measurement-baseline input changed; refusing publication: {key}")
    return {key: {"path": str(path), "sha256": sha_file(path)} for key, path in paths.items()}


def protect_feedback_files() -> dict:
    """Hash existing human-feedback files; newly created scan files are checked separately."""
    scans = MACHINE / "scans"
    if not scans.exists():
        return {}
    return {str(path): sha_file(path) for path in sorted(scans.glob("*/feedback.json")) if path.is_file()}


def verify_locked_samples(iteration: dict) -> dict:
    """Compare every sample and frozen snapshot with the earlier measurement baseline."""
    refs = iteration.get("baseline", {}).get("samples")
    if not isinstance(refs, list) or not refs:
        raise RuntimeError("Analysis baseline has no sample/snapshot digest inventory")
    protected = {}
    for ref in refs:
        sid = ref.get("id")
        sample_rel = ref.get("sample_path")
        snapshot_rel = ref.get("snapshot_path")
        if not sid or not sample_rel or not snapshot_rel:
            raise RuntimeError("A baseline sample reference is incomplete")
        sample_path = Path(sample_rel)
        sample_path = sample_path if sample_path.is_absolute() else STRATEGY / sample_path
        snapshot_path = Path(snapshot_rel)
        snapshot_path = snapshot_path if snapshot_path.is_absolute() else PROJECT / snapshot_path
        for kind, path, expected in (
            ("sample", sample_path, ref.get("sample_sha256")),
            ("snapshot", snapshot_path, ref.get("snapshot_file_sha256")),
        ):
            if not path.is_file() or not expected or sha_file(path) != expected:
                raise RuntimeError(f"Analysis-protected {kind} changed or is missing: {sid}")
            protected[f"{kind}:{sid}"] = {"path": str(path), "sha256": expected}
    return protected


def verify_baseline_feedback(iteration: dict) -> dict:
    """Confirm measured projection hashes and that their raw review events still agree."""
    matches = iteration.get("baseline", {}).get("reviewed_projection", {}).get("matches", [])
    projection_path = MACHINE / "history" / "current-evaluated-evidence.json"
    projection = read_json(projection_path)
    projected_matches = {}

    def collect(value):
        if isinstance(value, dict):
            run_id, match_id = value.get("run_id"), value.get("match_id")
            if run_id and match_id and isinstance(value.get("latest_feedback"), dict):
                projected_matches[(run_id, match_id)] = value
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(projection)
    protected = {}
    for match in matches:
        run_id, match_id, expected = match.get("run_id"), match.get("match_id"), match.get("feedback_sha256")
        if not run_id or not match_id or not expected:
            raise RuntimeError("Reviewed measurement baseline lacks a raw feedback identity/hash")
        projected = projected_matches.get((run_id, match_id))
        if not projected:
            raise RuntimeError(f"Measured reviewed projection row disappeared: {run_id}/{match_id}")
        feedback = projected["latest_feedback"]
        canonical = json.dumps(feedback, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        projection_digest = sha_bytes(canonical)
        if projection_digest != expected:
            raise RuntimeError(f"Reviewed projection differs from measurement baseline: {run_id}/{match_id}")
        path = MACHINE / "scans" / run_id / "feedback.json"
        events = read_json(path)
        latest = [event for event in events if isinstance(event, dict) and event.get("match_id") == match_id]
        if not latest:
            raise RuntimeError(f"Measured feedback event disappeared: {run_id}/{match_id}")
        event = max(latest, key=lambda value: int(value.get("revision", 0)))
        if any(key not in feedback or feedback[key] != value for key, value in event.items()):
            raise RuntimeError(f"Raw feedback no longer agrees with reviewed projection: {run_id}/{match_id}")
        event_canonical = json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        protected[f"{run_id}/{match_id}"] = {
            "path": str(path), "revision": event.get("revision"),
            "projection_sha256": projection_digest, "raw_event_sha256": sha_bytes(event_canonical),
        }
    return protected


def freeze_targets(store, resolver) -> tuple[dict, list[dict]]:
    samples = {sample["id"]: sample for sample in store.samples(SID)}
    frozen = {}
    evidence = []
    for request in TARGETS:
        sample = samples.get(request["sample_id"])
        if not isinstance(sample, dict) or sample.get("revision") != request["revision"]:
            raise RuntimeError(f"Unexpected sample identity/revision: {request['sample_id']}")
        snapshot_path, dataset = resolver.load_verified_snapshot(PROJECT, STRATEGY_REL, sample)
        for key in ("dataset_id", "contract_id", "timeframe"):
            if dataset.get(key) != sample.get(key):
                raise RuntimeError(f"{request['sample_id']} frozen dataset {key} does not match its sample")
        if sample.get("direction") != request["direction"]:
            raise RuntimeError(f"{request['sample_id']} sample direction changed")
        rows = dataset.get("bars")
        if not isinstance(rows, list) or not rows:
            raise RuntimeError(f"{request['sample_id']} frozen dataset has no bars")
        indices = [i for i, row in enumerate(rows) if row.get("source_time") == request["source_time"]]
        if len(indices) != 1 or indices[0] == 0:
            raise RuntimeError(f"{request['sample_id']} requested source time is missing/non-unique or has no preceding bar")
        signal_index = indices[0]
        previous = rows[signal_index - 1]
        signal = rows[signal_index]
        if previous.get("is_complete") is not True or signal.get("is_complete") is not True:
            raise RuntimeError(f"{request['sample_id']} target and its preceding bar must be completed")
        target_key = (dataset["contract_id"], dataset["timeframe"])
        if target_key in frozen:
            raise RuntimeError("Duplicate frozen dataset target")
        frozen[target_key] = copy.deepcopy(dataset)
        sample_path = MACHINE / "samples" / f"{request['sample_id']}.json"
        evidence.append({
            **request,
            "sample_path": str(sample_path),
            "sample_sha256": sha_file(sample_path),
            "snapshot_path": str(snapshot_path),
            "snapshot_file_sha256": sha_file(snapshot_path),
            "snapshot_resolver_verified": True,
            "dataset_id": dataset["dataset_id"],
            "contract_id": dataset["contract_id"],
            "timeframe": dataset["timeframe"],
            "from_bar": {"source_time": previous["source_time"], "time": previous["time"]},
            "to_bar": {"source_time": signal["source_time"], "time": signal["time"]},
        })
    return frozen, evidence


def prepare() -> dict:
    """Read-only validation and baseline capture.  Does not publish or scan."""
    if RECEIPT.exists():
        raise RuntimeError("A publish receipt already exists; this one-shot execution cannot be repeated")
    iteration_raw = ANALYSIS.read_bytes()
    iteration = json.loads(iteration_raw.decode("utf-8"))
    rule = load_candidate(iteration)
    if iteration.get("baseline", {}).get("sample_index", {}).get("storage_epoch") is None:
        raise RuntimeError("Analysis baseline lacks a storage epoch")

    from store import Store
    store = Store(PROJECT, ROOT)
    item = store._item(SID)
    if item.get("storage_layout") != "continuous/v1":
        raise RuntimeError("Target strategy is not in continuous storage layout")
    current = read_json(CURRENT_CANDIDATE)
    if current.get("strategy_id") != SID or not isinstance(current.get("rule"), dict) or current["rule"].get("version") != "v2":
        raise RuntimeError("Current candidate is not the expected v2 envelope; refusing to replace it")
    old_v2 = MACHINE / "rules" / RULE_ID / "v2.json"
    if not old_v2.is_file():
        raise RuntimeError("The existing imported v2 frozen rule is missing")

    # Baseline hashes must still equal the analysis-time measurements before
    # any receipt, candidate, rule, or scan state is written.
    protected = baseline_path_hashes(iteration)
    protected.update(verify_locked_samples(iteration))
    baseline_feedback = verify_baseline_feedback(iteration)
    index_path = ROOT / "index.json"
    if not index_path.is_file():
        raise RuntimeError("Strategy root index is missing")
    protected["root_index"] = {"path": str(index_path), "sha256": sha_file(index_path)}
    resolver = snapshot_resolver_module()
    frozen, targets = freeze_targets(store, resolver)
    for target in targets:
        baseline_row = next((x for x in iteration.get("baseline", {}).get("samples", []) if x.get("id") == target["sample_id"]), None)
        if not baseline_row or baseline_row.get("revision") != target["revision"] or baseline_row.get("sample_sha256") != target["sample_sha256"] or baseline_row.get("snapshot_file_sha256") != target["snapshot_file_sha256"]:
            raise RuntimeError(f"{target['sample_id']} sample or frozen snapshot changed since measurement baseline")
    cursor_before = store.review_progress(SID)
    feedback_before = protect_feedback_files()
    return {
        "iteration": iteration,
        "iteration_sha256": sha_bytes(iteration_raw),
        "rule": rule,
        "candidate_before": current,
        "candidate_before_raw": CURRENT_CANDIDATE.read_bytes().decode("utf-8"),
        "candidate_before_sha256": sha_file(CURRENT_CANDIDATE),
        "protected_inputs": protected,
        "old_v2_rule_path": str(old_v2),
        "old_v2_rule_sha256": sha_file(old_v2),
        "feedback_before": feedback_before,
        "baseline_feedback_events": baseline_feedback,
        "review_cursor_before": cursor_before,
        "frozen_datasets": frozen,
        "targets": targets,
    }


def assert_inputs_unchanged(prepared: dict) -> None:
    if sha_file(ANALYSIS) != prepared["iteration_sha256"]:
        raise RuntimeError("Final analysis JSON changed after preparation; stop without replacing the candidate")
    iteration = read_json(ANALYSIS)
    current_hashes = baseline_path_hashes(iteration)
    for key, before in prepared["protected_inputs"].items():
        if key in current_hashes and current_hashes[key]["sha256"] != before["sha256"]:
            raise RuntimeError(f"Protected measurement input changed after preparation: {key}")
        if key not in current_hashes and (not Path(before["path"]).is_file() or sha_file(Path(before["path"])) != before["sha256"]):
            raise RuntimeError(f"Protected sample, snapshot, or index changed after preparation: {key}")
    if sha_file(Path(prepared["old_v2_rule_path"])) != prepared["old_v2_rule_sha256"]:
        raise RuntimeError("Existing v2 frozen rule changed after preparation")
    for path, digest in prepared["feedback_before"].items():
        p = Path(path)
        if not p.is_file() or sha_file(p) != digest:
            raise RuntimeError(f"Human feedback changed after preparation: {path}")


def execute(prepared: dict) -> dict:
    """Persist a durable baseline, publish the exact frozen rule, then run two scans."""
    if RECEIPT.exists():
        raise RuntimeError("A receipt already exists; refusing a duplicate or partial rerun")
    assert_inputs_unchanged(prepared)
    rule = prepared["rule"]
    envelope = {"strategy_id": SID, "rule": rule}
    receipt = {
        "schema": "str-v2-0006-dynamic-entry-publish-receipt/v1",
        "status": "baseline_persisted_before_mutation",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "analysis_path": str(ANALYSIS),
        "analysis_sha256": prepared["iteration_sha256"],
        "candidate_path": str(CURRENT_CANDIDATE),
        "candidate_before_sha256": prepared["candidate_before_sha256"],
        "candidate_before": prepared["candidate_before"],
        "candidate": {"rule_id": RULE_ID, "version": RULE_VERSION, "schema": rule["schema"], "sha256": sha_bytes(json.dumps(envelope, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n")},
        "engine_version_expected": ENGINE_VERSION,
        "old_v2_frozen_rule": {"path": prepared["old_v2_rule_path"], "sha256": prepared["old_v2_rule_sha256"]},
        "protected_inputs_before": prepared["protected_inputs"],
        "existing_feedback_before": prepared["feedback_before"],
        "baseline_feedback_events": prepared["baseline_feedback_events"],
        "review_cursor_before": prepared["review_cursor_before"],
        "targets": prepared["targets"],
        "runs": [],
        "human_feedback_submitted": False,
        "sample_or_snapshot_modified": False,
        "review_cursor_modified": False,
        "live_market_adapter_used": False,
        "research_refresh_called": False,
        "run_count_limit": 2,
    }
    # Idempotence boundary: the receipt exists before candidate/rule/scan writes.
    write_receipt(receipt)

    assert_inputs_unchanged(prepared)
    from store import Store
    from matching_store import MatchingStore
    store = Store(PROJECT, ROOT)
    matching = MatchingStore(
        store,
        lambda symbol, timeframe, contract_id: copy.deepcopy(prepared["frozen_datasets"][(contract_id, timeframe)]),
        recover=False,
    )

    # Persist the frozen candidate envelope atomically through Store's JSON writer.
    store._write(CURRENT_CANDIDATE, envelope)
    receipt["status"] = "candidate_envelope_replaced"
    receipt["candidate_after_sha256"] = sha_file(CURRENT_CANDIDATE)
    write_receipt(receipt)

    # The UI's normal rule refresh discovers and imports the current envelope;
    # it is idempotent for an already imported identical (rule_id, version).
    refreshed = matching.list_rules(SID)
    imported = next((item for item in refreshed["rules"] if item.get("rule_id") == RULE_ID and item.get("version") == RULE_VERSION), None)
    if refreshed.get("candidate_status", {}).get("state") != "current" or imported is None:
        raise RuntimeError("MatchingStore refresh did not load the frozen candidate as current")
    if {key: value for key, value in imported.items() if key != "imported_at"} != rule:
        raise RuntimeError("MatchingStore refresh loaded a different rule than the frozen candidate")
    if sha_file(Path(prepared["old_v2_rule_path"])) != prepared["old_v2_rule_sha256"]:
        raise RuntimeError("The pre-existing v2 frozen rule changed during publication")
    receipt["status"] = "rule_imported"
    receipt["imported_rule_path"] = str(MACHINE / "rules" / RULE_ID / f"{RULE_VERSION}.json")
    receipt["imported_rule_sha256"] = sha_file(Path(receipt["imported_rule_path"]))
    write_receipt(receipt)

    for target in prepared["targets"]:
        record = {key: target[key] for key in ("sample_id", "direction", "contract_id", "timeframe", "dataset_id", "from_bar", "to_bar")}
        record.update(status="scan_start_pending", run_id=None)
        receipt["runs"].append(record)
        write_receipt(receipt)
        started = matching.start_scan(SID, {
            "rule_id": RULE_ID,
            "rule_version": RULE_VERSION,
            "targets": [{"contract_id": target["contract_id"], "timeframe": target["timeframe"]}],
            "from_time": target["from_bar"]["time"],
            "to_time": target["to_bar"]["time"],
        })
        record.update(run_id=started["run_id"], status=started["status"], from_time=target["from_bar"]["time"], to_time=target["to_bar"]["time"])
        write_receipt(receipt)
        deadline = time.monotonic() + 180
        while True:
            result = matching.get_run(SID, started["run_id"])
            manifest = result["run"]
            if manifest.get("status") not in ("queued", "running"):
                break
            if time.monotonic() >= deadline:
                record["status"] = "timeout_pending"
                write_receipt(receipt)
                raise TimeoutError(f"Scan remains active; inspect receipt before any retry: {started['run_id']}")
            time.sleep(0.25)
        matches = result.get("matches", [])
        scan_dir = MACHINE / "scans" / started["run_id"]
        record.update({
            "status": manifest.get("status"),
            "match_count": len(matches),
            "matches": [{key: match.get(key) for key in ("match_id", "signal_time", "signal_source_time", "direction", "rule_id", "rule_version", "queue_state", "conditions_evaluated", "process_stages")} for match in matches],
            "coverage": manifest.get("coverage"),
            "errors": manifest.get("errors"),
            "engine_version": manifest.get("engine_version"),
            "quality_policy_version": manifest.get("quality_policy_version"),
            "performance_evaluated": manifest.get("performance_evaluated"),
            "manifest_path": str(scan_dir / "manifest.json"),
            "matches_path": str(scan_dir / "matches.json"),
            "frozen_rule_path": str(scan_dir / "rule.json"),
            "frozen_dataset_path": str(scan_dir / "datasets" / "D-001.json"),
        })
        write_receipt(receipt)
        if manifest.get("status") not in ("completed", "partial"):
            raise RuntimeError(f"Development scan did not complete: {started['run_id']} status={manifest.get('status')}")

    if sha_file(Path(prepared["old_v2_rule_path"])) != prepared["old_v2_rule_sha256"]:
        raise RuntimeError("The pre-existing v2 frozen rule changed during scans")
    for path, digest in prepared["feedback_before"].items():
        p = Path(path)
        if not p.is_file() or sha_file(p) != digest:
            raise RuntimeError(f"Pre-existing human feedback changed during scans: {path}")
    if store.review_progress(SID) != prepared["review_cursor_before"]:
        raise RuntimeError("Review cursor changed during scans")
    iteration_after = read_json(ANALYSIS)
    if sha_file(ANALYSIS) != prepared["iteration_sha256"]:
        raise RuntimeError("Analysis JSON changed during scans")
    verify_locked_samples(iteration_after)
    for key, value in prepared["protected_inputs"].items():
        if key == "candidate":
            continue
        path = Path(value["path"])
        if not path.is_file() or sha_file(path) != value["sha256"]:
            raise RuntimeError(f"Protected input changed during scans: {key}")
    verify_baseline_feedback(iteration_after)
    for record in receipt["runs"]:
        feedback_path = MACHINE / "scans" / record["run_id"] / "feedback.json"
        if not feedback_path.is_file() or read_json(feedback_path) != []:
            raise RuntimeError(f"New scan feedback is not empty/pending: {record['run_id']}")

    receipt["status"] = "completed"
    receipt["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    receipt["candidate_after_sha256"] = sha_file(CURRENT_CANDIDATE)
    receipt["old_v2_rule_unchanged"] = True
    receipt["existing_feedback_unchanged"] = True
    receipt["review_cursor_unchanged"] = True
    receipt["new_scan_feedback_empty"] = True
    write_receipt(receipt)
    return receipt


if __name__ == "__main__":
    raise SystemExit("This one-shot publisher is deliberately not self-starting; call prepare()/execute() only after root authorizes execution.")
