"""Bind the accepted Batch 1 study and validated package to the first-arm code."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from .common import OUT, ROOT, ledger, sha

HANDOFF = ROOT / "handoff/kaggle_batch1_20261213"
PARENT = ROOT / "handoff/kaggle_foundation_r3/PROTOCOL.json"
SOURCE = ROOT / "quant_lib/self_learner/kaggle_seq/batch1"

def write_json(path, value):
    with path.open("x") as file:
        json.dump(value, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("rank_evidence", type=Path)
    args = parser.parse_args()
    destination = HANDOFF / "protocol_r4"
    if destination.exists():
        raise FileExistsError(destination)

    parent = json.loads(PARENT.read_text())
    package = json.loads((OUT / "r4_package_verification.json").read_text())
    rank = json.loads(args.rank_evidence.read_text())
    assert package["status"] == "PASS_LOCAL_NOT_FORMAL_FREEZE_NOT_UPLOADED"
    assert (package["pre2019_original_endpoints"], package["eligible_w128"],
            package["eligible_terminal_invalid_report_only"]) == (643020, 632777, 178)
    manifest_path = OUT / "upload_candidate_r4/manifest.json"
    assert rank["rank_windows"] == 4096 and rank["rank_duplicates"] == 0
    assert rank["config"]["expected_dataset_fingerprint"] == package["npz_fingerprint"]
    assert rank["script_sha256"] == sha(args.kernel)
    local = json.loads((OUT / "first_arm_local_verification_v2.json").read_text())
    assert local["status"] == "PASS" and local["generated_script_sha256"] == sha(args.kernel)
    assert local["rank_fingerprint"] == rank["rank_fingerprint"]
    ranks_hash = sha(args.rank_evidence)
    metadata = json.loads(args.metadata.read_text())
    assert metadata["id"] == "pjingz/batch1-r4-m3-b2-seed17"
    assert metadata["dataset_sources"] == ["pjingz/pattern-tensors-2016-2021-r4"]
    assert metadata["is_private"] and metadata["enable_gpu"] and not metadata["enable_internet"]
    source_digests = {file.name: sha(file) for file in sorted(SOURCE.glob("*.py"))}
    scope = {
        "authorization": "ZPJ: Batch 1 zero-ATR v2, 施工 go",
        "inherited_r3_sha256": sha(PARENT),
        "research_definition": "RESEARCH_DRAFT.md contains the approved Batch 1 training design; the old draft freeze does not define r4 data validity or authorize later phases.",
        "research_definition_sha256": sha(HANDOFF / "RESEARCH_DRAFT.md"),
        "prior_r3_core": "Metric, frozen OOF, samples, 90 family, threshold, Holm, and 2024 identity are inherited verbatim.",
        "inner_selection": "None in Batch 1. Replacement continuation decision rules are in the approved Batch 1 research definition.",
        "data": {
            "dataset": metadata["dataset_sources"][0],
            "files": 279,
            "total_bytes": package["total_bytes"],
            "manifest_sha256": sha(manifest_path),
            "npz_fingerprint": package["npz_fingerprint"],
            "cutoff_exclusive_shanghai_wall": "2020-01-01 00:00:00",
            "mask_scope": "All W128 rows must be eligible by close and availability",
            "retained_w64_endpoints": 643020,
            "eligible_w128_endpoints": 632777,
            "terminal_invalid_w128_report_only": 178,
        },
        "numerical_domain": {
            "entry": "quant_lib.self_learner.kaggle_seq.batch1.adapter_r4.features89",
            "invalid": "After warmup ATR14 == 0 or abs(close)/ATR14 > 100000",
            "feature_layout": package["contract"],
            "mask": "All 89 channels zero/invalid on direct domain failure. Only channels 72/77/82 propagate to the next bar, and their warmup requires current and prior role availability.",
            "preservation": "Preserve row order and window_ends; invalid targets excluded from loss and denominator.",
            "sequence_fraction_limit_exclusive_failure": 0.02,
            "sequence_run_minimum_failure": 128,
            "package_fraction_limit_exclusive_failure": 0.005,
            "diagnosis": "OHLC cannot distinguish flat filling, halted/limit markets, illiquidity and sub-tick drift.",
        },
        "first_arm": {
            "kernel": metadata["id"],
            "kernel_sha256": sha(args.kernel),
            "metadata_sha256": sha(args.metadata),
            "code_sha256": source_digests,
            "rank_sampling": rank,
            "rank_evidence_sha256": ranks_hash,
            "level": "M3",
            "seed": 17,
            "planned_updates": 4800,
            "runtime_limit_seconds": 10800,
            "quota_cap_hours": 20,
            "manual_review_hours": 12,
            "stop": "After audit 1–7 and budget estimate, stop before any fine-tuning or remaining pretrains.",
        },
    }
    updated = dict(parent, version="foundation_protocol_r4",
                   execution="Batch 1 approved first-arm cloud pretraining and on-device audit. Stop for independent review.",
                   adapter="Use the separately bound r4 features89 data contract and WO-04 backbone. Keep r3 source unchanged.",
                   batch1_r4=scope)
    changed = {k for k in set(updated) | set(parent) if updated.get(k) != parent.get(k)}
    assert changed == {"version", "execution", "adapter", "batch1_r4"}
    timestamp = datetime.now(timezone.utc).isoformat()

    destination.mkdir()
    protocol = destination / "PROTOCOL.json"
    write_json(protocol, updated)
    (destination / "DIFF.md").write_text(
        "# r3 to r4\n\n"
        "Changed top-level fields are version, execution, adapter and batch1_r4. "
        "The original r3 protocol remains the parent of this freeze.\n\n"
        "The new scope binds the Batch 1 research definition, zero ATR contract, "
        "local package hashes, audit anchors, and the first-arm script.\n"
    )
    (destination / "PROTOCOL.md").write_text(
        "# Foundation r4 Batch 1\n\n"
        "See [protocol](PROTOCOL.json) for the final data, code and audit bindings. "
        "See [r3 diff](DIFF.md) and the [research definition](../RESEARCH_DRAFT.md).\n\n"
        "The first-arm result will be reviewed independently before any other pretraining "
        "or supervised fine-tuning.\n"
    )
    frozen = {
        "version": updated["version"],
        "frozen_at_utc": timestamp,
        "parent_sha256": sha(PARENT),
        "files": {p.name: sha(p) for p in sorted(destination.iterdir())},
    }
    write_json(destination / "FREEZE.json", frozen)
    assert all(sha(destination / name) == value for name, value in frozen["files"].items())
    event = ledger("R4_FORMAL_FREEZE", "FROZEN", dict(frozen, freeze_sha256=sha(destination / "FREEZE.json")))
    print(json.dumps({"trial_id": event["trial_id"], "freeze": frozen}, indent=2))

if __name__ == "__main__":
    main()
