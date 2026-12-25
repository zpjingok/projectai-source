"""Append-only `runs/evolution_ledger.jsonl` writer (pure Python 3.9.6 stdlib) for Package 04 / EV16.

  --mode {pre-register,final-result} --detail-json evidence/<file>.json

Verifies byte-exactly BEFORE and AFTER every append:
  * pre-CP-3 prefix: 319 lines / 212,541 B / SHA-256 3f95d236...
  * pre-3C prefix (incl. 3A+3B lines 320..329): 329 lines / 224,702 B / SHA-256 62013540...
  * 3A+3B lines 320..329 SHA-256: 17195a3e...
  * every earlier Container 3C row.
Appends sequential trial_id 421 (EV16_PRE_REGISTERED) and 422 (EV16_FINAL_RESULT).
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

import ev16_core as ec  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
LEDGER = REPO_ROOT / "runs/evolution_ledger.jsonl"
APPENDS = SANDBOX_DIR / "evidence/ledger_appends.json"


def _check_prefixes(raw: bytes, prior_rows_sha: str) -> None:
    if hashlib.sha256(raw[: ec.LEDGER_PRE_CP3_BYTES]).hexdigest() != ec.LEDGER_PRE_CP3_SHA256:
        raise SystemExit("LEDGER pre-CP-3 prefix mismatch")
    if hashlib.sha256(raw[: ec.LEDGER_PRE_3C_BYTES]).hexdigest() != ec.LEDGER_PRE_3C_SHA256:
        raise SystemExit("LEDGER pre-3C prefix (incl. 3A+3B lines 320..329) mismatch")
    lines = raw.decode("utf-8").splitlines(keepends=True)
    if hashlib.sha256("".join(lines[319:329]).encode("utf-8")).hexdigest() != ec.LEDGER_3A_3B_LINES_320_329_SHA256:
        raise SystemExit("LEDGER 3A+3B lines 320..329 mismatch")
    if hashlib.sha256(raw[ec.LEDGER_PRE_3C_BYTES:]).hexdigest() != prior_rows_sha:
        raise SystemExit("LEDGER earlier 3C rows changed or foreign rows appended")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["pre-register", "final-result"])
    ap.add_argument("--detail-json", required=True)
    a = ap.parse_args()
    det_path = (SANDBOX_DIR / a.detail_json).resolve()
    if SANDBOX_DIR.resolve() not in det_path.parents:
        raise SystemExit("detail json must live inside the sandbox")
    detail = json.loads(det_path.read_text(encoding="utf-8"))
    log = json.loads(APPENDS.read_text(encoding="utf-8")) if APPENDS.exists() else {"schema_version": "EV16_LEDGER_APPENDS_V1", "appends": []}
    prior_sha = log["appends"][-1]["pkg04_suffix_sha256_after"] if log["appends"] else hashlib.sha256(b"").hexdigest()
    kind = "EV16_PRE_REGISTERED" if a.mode == "pre-register" else "EV16_FINAL_RESULT"
    for e in log["appends"]:
        if e["kind"] == kind:
            raise SystemExit("duplicate append refused: " + kind)
    raw = LEDGER.read_bytes()
    _check_prefixes(raw, prior_sha)
    lines = raw.decode("utf-8").splitlines()
    max_tid = max(int(json.loads(ln).get("trial_id", 0)) for ln in lines if ln.strip())
    tid = max(max_tid + 1, ec.FIRST_TRIAL_ID)
    if log["appends"] and tid != log["appends"][-1]["trial_id"] + 1:
        raise SystemExit("non-sequential trial_id")
    prot_sha = hashlib.sha256((SANDBOX_DIR / "PROTOCOL.json").read_bytes()).hexdigest()
    status = "PRE_REGISTERED" if a.mode == "pre-register" else str(detail.get("final_status", "FINAL_RESULT"))
    rec = {
        "trial_id": tid,
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00"),
        "source_run": "evo_pkg04_ev16_shock_v1",
        "protocol_id": "LC5-EVO-D1.2-CP3-3C-PKG04-EV16-SHOCK-V1",
        "protocol_sha256": prot_sha,
        "git_base_sha": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "family": "lc5_evo_d1_2_cp3_3c_pkg04",
        "track": "cp3_3c_pkg04_ev16_" + a.mode.replace("-", "_"),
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
    suffix_sha = hashlib.sha256(raw2[ec.LEDGER_PRE_3C_BYTES:]).hexdigest()
    _check_prefixes(raw2[: len(raw)], prior_sha)
    log["appends"].append({
        "card": "EV16", "kind": kind, "status": status, "trial_id": tid,
        "line_number": len(raw2.decode("utf-8").splitlines()),
        "line_sha256": hashlib.sha256(line.encode("utf-8")).hexdigest(),
        "ledger_bytes_after": len(raw2),
        "ledger_sha256_after": hashlib.sha256(raw2).hexdigest(),
        "pkg04_suffix_sha256_after": suffix_sha,
        "pre_cp3_prefix_verified": True,
        "pre_3c_prefix_verified": True,
        "lines_320_329_verified": True,
        "detail_json": a.detail_json,
        "detail_sha256": ec.canonical_hash(detail),
    })
    APPENDS.write_text(json.dumps(log, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(log["appends"][-1], indent=2))


if __name__ == "__main__":
    main()
