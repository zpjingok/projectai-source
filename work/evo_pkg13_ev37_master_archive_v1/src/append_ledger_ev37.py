"""Strict append-only global ledger writer (pure Python 3.9.6 stdlib) for CP-5 / Container 5A (`EV37`).

Verifies byte-exact triple prefix preservation BEFORE and AFTER appending:
  * L1..L319 (pre-CP-3): 212,541 B, SHA-256 `3f95d236...`
  * L1..L331 (pre-CP-4): 227,694 B, SHA-256 `8df1cd39...`
  * L1..L341 (pre-CP-5): 241,161 B, SHA-256 `a24e8d8d...`

Appends ONLY:
  - L342: `trial_id = 433`, `kind = "EV37_PRE_REGISTERED"`, `status = "PRE_REGISTERED"`
  - L343: `trial_id = 434`, `kind = "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW"`, `status = "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW"`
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

import ev37_core as ec  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
LEDGER = REPO_ROOT / "runs/evolution_ledger.jsonl"
APPENDS = SANDBOX_DIR / "evidence/ledger_appends.json"

ALLOWED_MODES = {
    "ev37-pre-register": ("EV37", "EV37_PRE_REGISTERED", 433, "cp5_5a_ev37_pre_register"),
    "ev37-final-result": ("EV37", "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW", 434, "cp5_5a_ev37_final_result"),
}


def _check_triple_prefixes(raw: bytes, prior_suffix_sha: str) -> None:
    if len(raw) < ec.LEDGER_PRE_CP5_BYTES:
        raise SystemExit("LEDGER shorter than pre-CP-5 341-line prefix")
    if hashlib.sha256(raw[: ec.LEDGER_PRE_CP3_BYTES]).hexdigest() != ec.LEDGER_PRE_CP3_SHA256:
        raise SystemExit("LEDGER pre-CP-3 319-line prefix mismatch")
    if hashlib.sha256(raw[: ec.LEDGER_PRE_CP4_BYTES]).hexdigest() != ec.LEDGER_PRE_CP4_SHA256:
        raise SystemExit("LEDGER pre-CP-4 331-line prefix mismatch")
    if hashlib.sha256(raw[: ec.LEDGER_PRE_CP5_BYTES]).hexdigest() != ec.LEDGER_PRE_CP5_SHA256:
        raise SystemExit("LEDGER pre-CP-5 341-line prefix mismatch")
    if hashlib.sha256(raw[ec.LEDGER_PRE_CP5_BYTES :]).hexdigest() != prior_suffix_sha:
        raise SystemExit("LEDGER earlier 5A rows changed or foreign rows appended")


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
        else {"schema_version": "EV37_LEDGER_APPENDS_V1", "appends": []}
    )
    prior_sha = log["appends"][-1]["ev37_suffix_sha256_after"] if log["appends"] else hashlib.sha256(b"").hexdigest()
    for e in log["appends"]:
        if e["kind"] == kind or int(e["trial_id"]) == expected_tid:
            raise SystemExit("duplicate append refused: %s / tid=%d" % (kind, expected_tid))

    raw = LEDGER.read_bytes()
    _check_triple_prefixes(raw, prior_sha)
    lines = raw.decode("utf-8").splitlines()
    max_tid = max(int(json.loads(ln).get("trial_id", 0)) for ln in lines if ln.strip())
    tid = max_tid + 1
    if tid != expected_tid:
        raise SystemExit("trial_id mismatch: got %d expected %d" % (tid, expected_tid))

    prot_sha = ec.verified_file_digest(SANDBOX_DIR / "PROTOCOL.json")["sha256"]
    status = "PRE_REGISTERED" if "pre-register" in a.mode else str(detail.get("final_status", kind))

    rec = {
        "trial_id": tid,
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00"),
        "source_run": "evo_pkg13_ev37_master_archive_v1",
        "protocol_id": ec.PROTOCOL_ID,
        "protocol_sha256": prot_sha,
        "git_base_sha": ec.GIT_HEAD_CP4,
        "family": "lc5_evo_d1_2_cp5_5a_pkg13_ev37",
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
    _check_triple_prefixes(raw2[: len(raw)], prior_sha)
    suffix_sha = ec.assert_sha256_hex(hashlib.sha256(raw2[ec.LEDGER_PRE_CP5_BYTES :]).hexdigest(), "ev37_suffix")
    sha_after = ec.assert_sha256_hex(hashlib.sha256(raw2).hexdigest(), "ledger_after")

    log["appends"].append({
        "card": card,
        "kind": kind,
        "status": status,
        "trial_id": tid,
        "line_number": len(raw2.decode("utf-8").splitlines()),
        "line_sha256": ec.assert_sha256_hex(hashlib.sha256(line.encode("utf-8")).hexdigest(), "line_sha"),
        "ledger_bytes_after": len(raw2),
        "ledger_sha256_after": sha_after,
        "ev37_suffix_sha256_after": suffix_sha,
        "pre_cp3_319_prefix_verified": True,
        "pre_cp4_331_prefix_verified": True,
        "pre_cp5_341_prefix_verified": True,
        "detail_json": a.detail_json,
        "detail_sha256": ec.canonical_hash(detail),
    })
    APPENDS.write_text(json.dumps(log, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(log["appends"][-1], indent=2))


if __name__ == "__main__":
    main()
