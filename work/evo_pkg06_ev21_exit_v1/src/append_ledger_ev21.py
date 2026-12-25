"""Strict append-only global ledger writer (pure Python 3.9.6 stdlib) for CP-4 / Container 4D / Package 06 (`EV21`).

Verifies byte-exact preservation of:
  * pre-CP-3 319 lines / 212,541 B (SHA-256 3f95d236...)
  * pre-4A 331 lines / 227,694 B (SHA-256 8df1cd39...)
  * pre-4C 335 lines / 232,902 B (SHA-256 b72ff18d...)
  * pre-4D 337 lines / 236,153 B (SHA-256 dd2d51e1...)
Appends sequential trial_ids:
  - 429: EV21_PRE_REGISTERED
  - 430: EV21_FINAL_RESULT
  - 431: SEC10_6_3_4_DEFERRED_PRE_REGISTERED
  - 432: SEC10_6_3_4_DEFERRED_FINAL_RESULT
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

import ev21_core as ec  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
LEDGER = REPO_ROOT / "runs/evolution_ledger.jsonl"
APPENDS = SANDBOX_DIR / "evidence/ledger_appends.json"

ALLOWED_MODES = {
    "ev21-pre-register": ("EV21", "EV21_PRE_REGISTERED", 429, "cp4_4d_ev21_pre_register"),
    "ev21-final-result": ("EV21", "EV21_FINAL_RESULT", 430, "cp4_4d_ev21_final_result"),
    "sec10-6-3-4-pre-register": ("SEC10_6_3_4_DEFERRED", "SEC10_6_3_4_DEFERRED_PRE_REGISTERED", 431, "cp4_4d_sec10_6_3_4_pre_register"),
    "sec10-6-3-4-final-result": ("SEC10_6_3_4_DEFERRED", "SEC10_6_3_4_DEFERRED_FINAL_RESULT", 432, "cp4_4d_sec10_6_3_4_final_result"),
}


def _check_prefixes(raw: bytes, prior_rows_sha: str) -> None:
    if hashlib.sha256(raw[: ec.LEDGER_PRE_CP3_BYTES]).hexdigest() != ec.LEDGER_PRE_CP3_SHA256:
        raise SystemExit("LEDGER pre-CP-3 319-line prefix mismatch")
    if hashlib.sha256(raw[: ec.LEDGER_PRE_4A_BYTES]).hexdigest() != ec.LEDGER_PRE_4A_SHA256:
        raise SystemExit("LEDGER pre-4A 331-line prefix mismatch")
    if hashlib.sha256(raw[: ec.LEDGER_PRE_4C_BYTES]).hexdigest() != ec.LEDGER_PRE_4C_SHA256:
        raise SystemExit("LEDGER pre-4C 335-line prefix mismatch")
    if hashlib.sha256(raw[: ec.LEDGER_PRE_4D_BYTES]).hexdigest() != ec.LEDGER_PRE_4D_SHA256:
        raise SystemExit("LEDGER pre-4D 337-line prefix mismatch")
    if hashlib.sha256(raw[ec.LEDGER_PRE_4D_BYTES:]).hexdigest() != prior_rows_sha:
        raise SystemExit("LEDGER earlier 4D rows changed or foreign rows appended")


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
        else {"schema_version": "EV21_LEDGER_APPENDS_V1", "appends": []}
    )
    prior_sha = log["appends"][-1]["ev21_suffix_sha256_after"] if log["appends"] else hashlib.sha256(b"").hexdigest()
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
    status = "PRE_REGISTERED" if "pre-register" in a.mode else str(detail.get("final_status", "FINAL_RESULT"))

    rec = {
        "trial_id": tid,
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00"),
        "source_run": "evo_pkg06_ev21_exit_v1",
        "protocol_id": ec.PROTOCOL_ID,
        "protocol_sha256": prot_sha,
        "git_base_sha": ec.GIT_HEAD_CP3,
        "family": "lc5_evo_d1_2_cp4_4d_pkg06_ev21",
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
    suffix_sha = hashlib.sha256(raw2[ec.LEDGER_PRE_4D_BYTES:]).hexdigest()
    _check_prefixes(raw2[: len(raw)], prior_sha)
    log["appends"].append({
        "card": card,
        "kind": kind,
        "status": status,
        "trial_id": tid,
        "line_number": len(raw2.decode("utf-8").splitlines()),
        "line_sha256": hashlib.sha256(line.encode("utf-8")).hexdigest(),
        "ledger_bytes_after": len(raw2),
        "ledger_sha256_after": hashlib.sha256(raw2).hexdigest(),
        "ev21_suffix_sha256_after": suffix_sha,
        "pre_cp3_prefix_verified": True,
        "pre_4a_prefix_verified": True,
        "pre_4c_prefix_verified": True,
        "pre_4d_prefix_verified": True,
        "detail_json": a.detail_json,
        "detail_sha256": ec.canonical_hash(detail),
    })
    APPENDS.write_text(json.dumps(log, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(log["appends"][-1], indent=2))


if __name__ == "__main__":
    main()
