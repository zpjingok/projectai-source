"""Strict append-only global ledger writer (pure Python 3.9.6 stdlib) for CP-4 / Container 4C (`X20`).

Verifies byte-exact preservation of:
  * pre-CP-3 319 lines / 212,541 B (SHA-256 3f95d236...)
  * pre-4A 331 lines / 227,694 B (SHA-256 8df1cd39...)
  * pre-4C 335 lines / 232,902 B (SHA-256 b72ff18d...)
Appends sequential trial_id 427 (`X20_PRE_REGISTERED`) and 428 (`X20_FINAL_RESULT`).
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

from protected_snapshot import locate_repo_root  # noqa: E402
import x20_core as xc  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
LEDGER = REPO_ROOT / "runs/evolution_ledger.jsonl"
APPENDS = SANDBOX_DIR / "evidence/ledger_appends.json"

ALLOWED_MODES = {
    "pre-register": ("X20_PRE_REGISTERED", 427),
    "final-result": ("X20_FINAL_RESULT", 428),
}


def _check_prefixes(raw: bytes, prior_rows_sha: str) -> None:
    if hashlib.sha256(raw[: xc.LEDGER_PRE_CP3_BYTES]).hexdigest() != xc.LEDGER_PRE_CP3_SHA256:
        raise SystemExit("LEDGER pre-CP-3 319-line prefix mismatch")
    if hashlib.sha256(raw[: xc.LEDGER_PRE_4A_BYTES]).hexdigest() != xc.LEDGER_PRE_4A_SHA256:
        raise SystemExit("LEDGER pre-4A 331-line prefix mismatch")
    if hashlib.sha256(raw[: xc.LEDGER_PRE_4C_BYTES]).hexdigest() != xc.LEDGER_PRE_4C_SHA256:
        raise SystemExit("LEDGER pre-4C 335-line prefix mismatch")
    if hashlib.sha256(raw[xc.LEDGER_PRE_4C_BYTES:]).hexdigest() != prior_rows_sha:
        raise SystemExit("LEDGER earlier 4C rows changed or foreign rows appended")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["pre-register", "final-result"])
    ap.add_argument("--detail-json", required=True)
    a = ap.parse_args()
    kind, expected_tid = ALLOWED_MODES[a.mode]

    det_path = (SANDBOX_DIR / a.detail_json).resolve()
    if SANDBOX_DIR.resolve() not in det_path.parents:
        raise SystemExit("detail json must live inside the sandbox")
    detail = json.loads(det_path.read_text(encoding="utf-8"))
    log = (
        json.loads(APPENDS.read_text(encoding="utf-8"))
        if APPENDS.exists()
        else {"schema_version": "X20_LEDGER_APPENDS_V1", "appends": []}
    )
    prior_sha = log["appends"][-1]["x20_suffix_sha256_after"] if log["appends"] else hashlib.sha256(b"").hexdigest()
    for e in log["appends"]:
        if e["kind"] == kind or e["trial_id"] == expected_tid:
            raise SystemExit("duplicate append refused: %s / tid=%d" % (kind, expected_tid))

    raw = LEDGER.read_bytes()
    _check_prefixes(raw, prior_sha)
    lines = raw.decode("utf-8").splitlines()
    max_tid = max(int(json.loads(ln).get("trial_id", 0)) for ln in lines if ln.strip())
    tid = max_tid + 1
    if tid != expected_tid:
        raise SystemExit("trial_id mismatch: got %d expected %d" % (tid, expected_tid))

    prot_sha = hashlib.sha256((SANDBOX_DIR / "PROTOCOL.json").read_bytes()).hexdigest()
    status = "PRE_REGISTERED" if a.mode == "pre-register" else str(detail.get("final_status", "FINAL_RESULT"))

    rec = {
        "trial_id": tid,
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00"),
        "source_run": "evo_x20_handoff_bridge_v1",
        "protocol_id": xc.PROTOCOL_ID,
        "protocol_sha256": prot_sha,
        "git_base_sha": xc.GIT_HEAD_CP3,
        "family": "lc5_evo_d1_2_cp4_4c_x20",
        "track": "cp4_4c_x20_%s" % a.mode.replace("-", "_"),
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
    suffix_sha = hashlib.sha256(raw2[xc.LEDGER_PRE_4C_BYTES:]).hexdigest()
    _check_prefixes(raw2[: len(raw)], prior_sha)
    log["appends"].append({
        "card": "X20",
        "kind": kind,
        "status": status,
        "trial_id": tid,
        "line_number": len(raw2.decode("utf-8").splitlines()),
        "line_sha256": hashlib.sha256(line.encode("utf-8")).hexdigest(),
        "ledger_bytes_after": len(raw2),
        "ledger_sha256_after": hashlib.sha256(raw2).hexdigest(),
        "x20_suffix_sha256_after": suffix_sha,
        "pre_cp3_prefix_verified": True,
        "pre_4a_prefix_verified": True,
        "pre_4c_prefix_verified": True,
        "detail_json": a.detail_json,
        "detail_sha256": xc.canonical_hash(detail),
    })
    APPENDS.write_text(json.dumps(log, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(log["appends"][-1], indent=2))


if __name__ == "__main__":
    main()
