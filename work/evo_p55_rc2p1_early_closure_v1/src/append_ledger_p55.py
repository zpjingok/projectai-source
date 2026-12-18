"""Strict append-only global ledger writer (pure Python 3.9.6 stdlib) for CP-5 / Container 5B (`P55`).

Verifies byte-exact quadruple prefix preservation BEFORE and AFTER appending:
  * L1..L319 (pre-CP-3): 212,541 B, SHA-256 `3f95d236...`
  * L1..L331 (pre-CP-4): 227,694 B, SHA-256 `8df1cd39...`
  * L1..L341 (pre-CP-5): 241,161 B, SHA-256 `a24e8d8d...`
  * L1..L343 (post-5A):  243,412 B, SHA-256 `ba1f74b1...`

Appends ONLY:
  - L344: `trial_id = 435`, `kind = "P55_PRE_REGISTERED"`, `status = "PRE_REGISTERED"`
  - L345: `trial_id = 436`, `kind = "P55_EARLY_CLOSURE_NO_CANDIDATE_PENDING_REVIEW"`, `status = "P55_EARLY_CLOSURE_NO_CANDIDATE_PENDING_REVIEW"`

Finalizes `evidence/ledger_prefix_chain.json` with exact 345-line byte size & 64-hex SHA-256.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import p55_core as pc  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
LEDGER = REPO_ROOT / "runs/evolution_ledger.jsonl"
APPENDS = SANDBOX_DIR / "evidence/ledger_appends.json"
PREFIX_CHAIN = SANDBOX_DIR / "evidence/ledger_prefix_chain.json"

ALLOWED_MODES = {
    "p55-pre-register": ("P55", "P55_PRE_REGISTERED", 435, "cp5_5b_p55_pre_register"),
    "p55-final-result": ("P55", "P55_EARLY_CLOSURE_NO_CANDIDATE_PENDING_REVIEW", 436, "cp5_5b_p55_final_result"),
}


def _check_quad_prefixes(raw: bytes, prior_suffix_sha: str) -> None:
    qc = pc.verify_ledger_quad_prefixes(raw)
    if not qc["all_four_prefixes_verified"]:
        raise SystemExit("LEDGER quadruple prefix verification failed: " + json.dumps(qc["prefixes"]))
    if hashlib.sha256(raw[pc.LEDGER_POST_5A_BYTES :]).hexdigest() != prior_suffix_sha:
        raise SystemExit("LEDGER earlier 5B rows changed or foreign rows appended")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=sorted(ALLOWED_MODES.keys()))
    ap.add_argument("--detail-json", required=True)
    a = ap.parse_args()
    card, kind, expected_tid, track = ALLOWED_MODES[a.mode]

    det_path = (SANDBOX_DIR / a.detail_json).resolve()
    if SANDBOX_DIR.resolve() not in det_path.parents:
        raise SystemExit("detail json must live inside the sandbox")
    detail = json.loads(det_path.read_text(encoding="utf-8"))

    log = (
        json.loads(APPENDS.read_text(encoding="utf-8"))
        if APPENDS.exists()
        else {"schema_version": "P55_LEDGER_APPENDS_V1", "appends": []}
    )
    prior_sha = log["appends"][-1]["p55_suffix_sha256_after"] if log["appends"] else hashlib.sha256(b"").hexdigest()
    for e in log["appends"]:
        if e["kind"] == kind or int(e["trial_id"]) == expected_tid:
            raise SystemExit("duplicate append refused: %s / tid=%d" % (kind, expected_tid))

    raw = LEDGER.read_bytes()
    _check_quad_prefixes(raw, prior_sha)
    lines = raw.decode("utf-8").splitlines()
    max_tid = max(int(json.loads(ln).get("trial_id", 0)) for ln in lines if ln.strip())
    tid = max_tid + 1
    if tid != expected_tid:
        raise SystemExit("trial_id mismatch: got %d expected %d" % (tid, expected_tid))

    prot_sha = pc.verified_file_digest(SANDBOX_DIR / "PROTOCOL.json")["sha256"]
    status = "PRE_REGISTERED" if "pre-register" in a.mode else str(detail.get("final_status", kind))

    rec = {
        "trial_id": tid,
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00"),
        "source_run": "evo_p55_rc2p1_early_closure_v1",
        "protocol_id": pc.PROTOCOL_ID,
        "protocol_sha256": prot_sha,
        "git_base_sha": pc.GIT_HEAD_CP4,
        "family": "lc5_evo_d1_2_cp5_5b_p55_early_closure",
        "track": track,
        "revision": 0,
        "kind": kind,
        "status": status,
        "detail": detail,
    }
    line = json.dumps(rec, ensure_ascii=False, sort_keys=False) + "\n"
    if not raw.endswith(b"\n"):
        raise SystemExit("ledger does not end with newline")
    with LEDGER.open("ab") as fh:
        fh.write(line.encode("utf-8"))

    raw2 = LEDGER.read_bytes()
    if raw2[: len(raw)] != raw:
        raise SystemExit("LEDGER prefix changed during append")
    _check_quad_prefixes(raw2[: len(raw)], prior_sha)
    qc_after = pc.verify_ledger_quad_prefixes(raw2)
    assert qc_after["all_four_prefixes_verified"] is True

    suffix_sha = pc.assert_sha256_hex(hashlib.sha256(raw2[pc.LEDGER_POST_5A_BYTES :]).hexdigest(), "p55_suffix")
    sha_after = qc_after["current_sha256"]
    line_num = qc_after["current_total_lines"]

    log["appends"].append({
        "card": card,
        "kind": kind,
        "status": status,
        "trial_id": tid,
        "line_number": line_num,
        "line_sha256": pc.assert_sha256_hex(hashlib.sha256(line.encode("utf-8")).hexdigest(), "line_sha"),
        "ledger_bytes_after": len(raw2),
        "ledger_sha256_after": sha_after,
        "p55_suffix_sha256_after": suffix_sha,
        "pre_cp3_319_prefix_verified": True,
        "pre_cp4_331_prefix_verified": True,
        "pre_cp5_341_prefix_verified": True,
        "post_5a_343_prefix_verified": True,
        "detail_json": a.detail_json,
        "detail_sha256": pc.canonical_hash(detail),
    })
    APPENDS.write_text(json.dumps(log, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    # Update evidence/ledger_prefix_chain.json when final 345th line lands
    if PREFIX_CHAIN.is_file():
        pc_doc = json.loads(PREFIX_CHAIN.read_text(encoding="utf-8"))
        pc_doc["all_four_prefixes_verified"] = True
        pc_doc["prefixes"] = qc_after["prefixes"]
        pc_doc["appended_rows_5b"] = [
            {
                "trial_id": x["trial_id"],
                "line_number": x["line_number"],
                "kind": x["kind"],
                "status": x["status"],
                "line_sha256": x["line_sha256"],
            }
            for x in log["appends"]
        ]
        pc_doc["final_345_line_ledger"] = {
            "status": "FINAL_345_LINES_VERIFIED" if line_num == pc.LEDGER_POST_5B_LINES else "INTERMEDIATE_APPEND",
            "expected_lines": pc.LEDGER_POST_5B_LINES,
            "total_lines": line_num,
            "total_bytes": len(raw2),
            "sha256": sha_after,
        }
        PREFIX_CHAIN.write_text(json.dumps(pc_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    print(json.dumps(log["appends"][-1], indent=2))


if __name__ == "__main__":
    main()
