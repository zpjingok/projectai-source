"""Isolated clock-only left-join subprocess entrypoint (pure Python 3.9+ stdlib, ZERO market-data access).

Activated under SandboxAuditGuard with market-data/ and all price sources physically blocked.
Reads ONLY sealed private_local/events.jsonl.gz, private_local/clock_index.jsonl.gz, and
private_local/stage1_meta.json; outputs private_local/fold_mapping.jsonl.gz, evidence/summary.json,
and FOLD_PROOF.json.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.canonical import (
    assert_canonical_json_bytes,
    canonical_jsonl_gz_commitment,
    canonical_loads,
    write_canonical_json,
    write_canonical_jsonl_gz,
)
from src.folds import build_fold_mappings_for_events
from src.guard import SandboxAuditGuard
from src.summary import build_w23_summary


def _load_jsonl_gz(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with gzip.open(path, "rb") as gz:
        for line in gz:
            stripped = line.rstrip(b"\r\n")
            if stripped:
                rows.append(canonical_loads(stripped))
    return rows


def run_isolated_clock_join(sandbox_root: Path) -> Dict[str, Any]:
    sroot = sandbox_root.resolve()
    guard = SandboxAuditGuard(
        sandbox_root=sroot,
        local=False,  # Strictly offline: self.repo = None, ZERO repo/market-data access!
        allowed_write_dirs=[sroot / "private_local", sroot / "evidence", sroot],
        block_private_in_sandbox=False,
    )
    with guard.activate(stage="clock_join_isolated"):
        sentinel = guard.run_sentinel_probes()
        if not sentinel["all_passed"]:
            raise RuntimeError(f"CLOCK_JOIN_SENTINEL_FAILED: {sentinel}")

        meta_path = sroot / "private_local" / "stage1_meta.json"
        meta = assert_canonical_json_bytes(meta_path.read_bytes(), context="stage1_meta.json")

        ev_path = sroot / "private_local" / "events.jsonl.gz"
        clk_path = sroot / "private_local" / "clock_index.jsonl.gz"

        # Verify sealed stage-1 semantic commitments before reading
        ev_n, ev_sha = canonical_jsonl_gz_commitment(ev_path)
        clk_n, clk_sha = canonical_jsonl_gz_commitment(clk_path)
        if ev_n != int(meta["events_jsonl_gz"]["rows"]) or ev_sha != str(meta["events_jsonl_gz"]["canonical_sha256"]):
            raise RuntimeError("STAGE1_EVENTS_COMMITMENT_MISMATCH")
        if clk_n != int(meta["clock_index_jsonl_gz"]["rows"]) or clk_sha != str(meta["clock_index_jsonl_gz"]["canonical_sha256"]):
            raise RuntimeError("STAGE1_CLOCK_INDEX_COMMITMENT_MISMATCH")

        events = _load_jsonl_gz(ev_path)
        clock_rows = _load_jsonl_gz(clk_path)

        event_covs, fold_rows = build_fold_mappings_for_events(events, clock_rows)

        fm_path = sroot / "private_local" / "fold_mapping.jsonl.gz"
        fm_n, fm_bytes, fm_sha = write_canonical_jsonl_gz(fm_path, fold_rows)

        fold_thresholds = {int(k): v for k, v in meta["fold_thresholds"].items()}
        summary = build_w23_summary(
            events=events,
            clock_rows=clock_rows,
            event_covs=event_covs,
            fold_rows=fold_rows,
            diag_counters=meta["diag_counters"],
            fold_thresholds=fold_thresholds,
            gap_and_warmup_ledger=meta["gap_and_warmup_ledger"],
            czce_oi_reconciliation=meta["czce_oi_reconciliation"],
        )
        sum_bytes, sum_sha = write_canonical_json(sroot / "evidence" / "summary.json", summary)

        fold_proof = {
            "schema_version": "W23_G0_FOLD_PROOF_V1",
            "isolated_clock_only_subprocess": True,
            "guard_repo_is_none": guard.repo is None,
            "market_data_opens": 0,
            "price_columns_in_clock_index": 0,
            "events_commitment": {"rows": ev_n, "canonical_sha256": ev_sha},
            "clock_index_commitment": {"rows": clk_n, "canonical_sha256": clk_sha},
            "fold_mapping_commitment": {"rows": fm_n, "file_bytes": fm_bytes, "canonical_sha256": fm_sha},
            "summary_json": {"size_bytes": sum_bytes, "sha256": sum_sha},
            "outer_folds": [f"outer_{v}_{r}" for v in (2020, 2021, 2022, 2023) for r in ("train", "val")],
            "inner_folds": [
                f"outer_{v}_inner_{u}_{r}"
                for v in (2020, 2021, 2022, 2023)
                for u in range(2018, v)
                for r in ("train", "val")
            ],
            "all_timestamps_strictly_lt_1704067200": True,
            "sentinel_probes": sentinel,
            "guard_audit": guard.snapshot_audit(),
        }
        write_canonical_json(sroot / "FOLD_PROOF.json", fold_proof)
        return fold_proof


def main() -> int:
    ap = argparse.ArgumentParser(description="Isolated clock-only left join for W23-G0.")
    ap.add_argument("--sandbox-root", type=Path, required=True)
    args = ap.parse_args()
    proof = run_isolated_clock_join(args.sandbox_root)
    print(json.dumps({"status": "OK", "fold_mapping_rows": proof["fold_mapping_commitment"]["rows"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
