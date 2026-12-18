"""Authorized append-only ledger writer for `runs/evolution_ledger.jsonl` (`U20` Container 3A).

Pure Python 3.9.6 standard library ONLY.
Verifies pre-CP-3 prefix (lines 1..319, 212,541 bytes, SHA-256
`3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a`) BEFORE and AFTER appending!

Authorized appends ONLY:
  - `--mode pre-register` -> trial_id = 411 (`U20`, `PRE_REGISTERED`), BEFORE P2 unblinding.
  - `--mode final-result` -> trial_id = 412 (`U20`, `FINAL_RESULT`), AFTER P2 scoring or P1 stop.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
REPO_ROOT = SANDBOX_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from u20_core import (  # noqa: E402
    FAMILY_M_U,
    LEDGER_PRE_CP3_BYTES,
    LEDGER_PRE_CP3_LINES,
    LEDGER_PRE_CP3_SHA256,
    sha256_file,
)


def _verify_prefix(ledger_path: Path) -> bytes:
    raw = ledger_path.read_bytes()
    if len(raw) < LEDGER_PRE_CP3_BYTES:
        raise RuntimeError("Ledger shorter than pre-CP-3 prefix: %d < %d" % (len(raw), LEDGER_PRE_CP3_BYTES))
    prefix_sha = hashlib.sha256(raw[:LEDGER_PRE_CP3_BYTES]).hexdigest()
    if prefix_sha != LEDGER_PRE_CP3_SHA256:
        raise RuntimeError("PRE-CP-3 PREFIX SHA-256 BREACH: %s != %s" % (prefix_sha, LEDGER_PRE_CP3_SHA256))
    return raw


def _git_head() -> str:
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("pre-register", "final-result"), required=True)
    args = parser.parse_args()

    ledger_path = REPO_ROOT / "runs" / "evolution_ledger.jsonl"
    raw_before = _verify_prefix(ledger_path)
    lines_before = raw_before.decode("utf-8").splitlines()
    existing_ids = set()
    for ln in lines_before:
        if ln.strip():
            obj = json.loads(ln)
            if "trial_id" in obj and obj["trial_id"] is not None:
                existing_ids.add(int(obj["trial_id"]))

    proto_path = SANDBOX_DIR / "PROTOCOL.json"
    proto = json.loads(proto_path.read_text(encoding="utf-8"))
    proto_sha = sha256_file(proto_path)
    fam_sha = sha256_file(SANDBOX_DIR / "evidence" / "family_manifest.json")
    p0_doc = json.loads((SANDBOX_DIR / "evidence" / "p0_blind_precheck.json").read_text(encoding="utf-8"))
    p1_doc = json.loads((SANDBOX_DIR / "evidence" / "p1_calibration_n3v3.json").read_text(encoding="utf-8"))
    ts_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00")
    git_sha = _git_head()

    if args.mode == "pre-register":
        target_id = 411
        if target_id in existing_ids:
            raise RuntimeError("trial_id=411 already exists in evolution_ledger.jsonl!")
        if max(existing_ids) != 410:
            raise RuntimeError("Expected last trial_id == 410 before appending 411, got %d" % max(existing_ids))
        row: Dict[str, Any] = {
            "trial_id": target_id,
            "timestamp": ts_utc,
            "source_run": "evo_u20_mother_baseline_v1",
            "protocol_id": proto["protocol_id"],
            "protocol_sha256": proto_sha,
            "git_base_sha": git_sha,
            "family": "lc5_evo_d1_2_cp3_3a_u20_mother_baseline",
            "track": "cp3_3a_u20_preregistered_before_p2_unblind",
            "revision": 0,
            "kind": "U20_PRE_REGISTERED",
            "status": "PRE_REGISTERED",
            "detail": {
                "work_order_id": "CP-3 / 3A / U20",
                "role": "MOTHER_BASELINE_ANCHOR",
                "voting_slots_consumed": 0,
                "family_m_U": FAMILY_M_U,
                "family_manifest_sha256": fam_sha,
                "p0_verdict": p0_doc["p0_verdict"],
                "p1_verdict": p1_doc["p1_verdict"],
                "p1_n_pass": p1_doc["n_pass"],
                "p1_n_hold": p1_doc["n_hold"],
                "p1_n_fail": p1_doc["n_fail"],
                "p1_n_rounds_per_env": p1_doc["n_rounds_per_env"],
                "p2_unblinding_authorized": bool(p1_doc["p2_unblinding_authorized"]),
                "historical_incident": "INC-E01-S2-01",
            },
        }
    else:
        target_id = 412
        if target_id in existing_ids:
            raise RuntimeError("trial_id=412 already exists in evolution_ledger.jsonl!")
        if 411 not in existing_ids:
            raise RuntimeError("trial_id=411 PRE_REGISTERED must be appended before trial_id=412 FINAL_RESULT!")
        p2_path = SANDBOX_DIR / "evidence" / "p2_u20_scores.json"
        anchor_path = SANDBOX_DIR / "evidence" / "u20_baseline_anchor.json"
        if p1_doc["p1_verdict"] == "CALIBRATION_PASS" and p2_path.is_file() and anchor_path.is_file():
            anchor = json.loads(anchor_path.read_text(encoding="utf-8"))
            p2_doc = json.loads(p2_path.read_text(encoding="utf-8"))
            final_status = "U20_MOTHER_ANCHOR_COMPLETE_PENDING_REVIEW"
            detail: Dict[str, Any] = {
                "work_order_id": "CP-3 / 3A / U20",
                "role": "MOTHER_BASELINE_ANCHOR",
                "voting_slots_consumed": 0,
                "family_m_U": FAMILY_M_U,
                "family_manifest_sha256": fam_sha,
                "p0_verdict": p0_doc["p0_verdict"],
                "p1_verdict": p1_doc["p1_verdict"],
                "p1_n_pass": p1_doc["n_pass"],
                "p2_bootstrap_B": p2_doc["bootstrap_B"],
                "outer_scorable_endpoints": p2_doc["outer_scorable_endpoints"],
                "outer_unique_block_32": p2_doc["outer_unique_block_32"],
                "anchor_metrics_g1": anchor["anchor_metrics_g1"],
                "anchor_metrics_g2": anchor["anchor_metrics_g2"],
                "ambig_sign_flipped_u1_vs_v1": p2_doc["ambiguous_same_bar_sensitivity"]["sign_flipped_between_ambig_bounds_U1_vs_V1"],
                "mother_pool_sha256": anchor["mother_pool_parquet"]["sha256"],
                "outer_forecasts_sha256": anchor["outer_forecasts_parquet"]["sha256"],
                "p2_scores_sha256": anchor["p2_scores_sha256"],
                "historical_incident": "INC-E01-S2-01",
            }
        else:
            final_status = "STOPPED_AT_P1_" + str(p1_doc["p1_verdict"])
            detail = {
                "work_order_id": "CP-3 / 3A / U20",
                "role": "MOTHER_BASELINE_ANCHOR",
                "voting_slots_consumed": 0,
                "family_m_U": FAMILY_M_U,
                "family_manifest_sha256": fam_sha,
                "p0_verdict": p0_doc["p0_verdict"],
                "p1_verdict": p1_doc["p1_verdict"],
                "p1_n_pass": p1_doc["n_pass"],
                "p1_n_hold": p1_doc["n_hold"],
                "p1_n_fail": p1_doc["n_fail"],
                "p2_unblinding_skipped_by_hard_gate": True,
                "historical_incident": "INC-E01-S2-01",
            }
        row = {
            "trial_id": target_id,
            "timestamp": ts_utc,
            "source_run": "evo_u20_mother_baseline_v1",
            "protocol_id": proto["protocol_id"],
            "protocol_sha256": proto_sha,
            "git_base_sha": git_sha,
            "family": "lc5_evo_d1_2_cp3_3a_u20_mother_baseline",
            "track": "cp3_3a_u20_final_result",
            "revision": 0,
            "kind": "U20_FINAL_RESULT",
            "status": final_status,
            "detail": detail,
        }

    line_bytes = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
    with ledger_path.open("ab") as fh:
        fh.write(line_bytes)

    raw_after = _verify_prefix(ledger_path)
    lines_after = raw_after.decode("utf-8").splitlines()
    if len(lines_after) != len(lines_before) + 1:
        raise RuntimeError("Unexpected line count after append!")

    # Save exact audit copy inside sandbox evidence/
    out_snap = SANDBOX_DIR / "evidence" / f"ledger_append_{args.mode.replace('-', '_')}.json"
    out_snap.write_text(
        json.dumps(
            {
                "mode": args.mode,
                "trial_id": target_id,
                "pre_cp3_prefix_lines": LEDGER_PRE_CP3_LINES,
                "pre_cp3_prefix_bytes": LEDGER_PRE_CP3_BYTES,
                "pre_cp3_prefix_sha256_verified": LEDGER_PRE_CP3_SHA256,
                "ledger_lines_after": len(lines_after),
                "ledger_bytes_after": len(raw_after),
                "appended_row": row,
            },
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "status": "LEDGER_APPENDED_OK",
                "mode": args.mode,
                "trial_id": target_id,
                "pre_cp3_prefix_sha256_verified": True,
                "ledger_lines_after": len(lines_after),
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
