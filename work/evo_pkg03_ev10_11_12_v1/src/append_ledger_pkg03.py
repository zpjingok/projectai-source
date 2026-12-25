"""Append-only `runs/evolution_ledger.jsonl` writer (pure Python 3.9.6 stdlib) for Package 03.

  --card {EV10,EV11,EV12,SEC10_3} --mode {pre-register,final-result} --detail-json evidence/<file>.json

Before AND after every append it verifies byte-exactly: the pre-CP-3 prefix (319 lines / 212,541 B /
3f95d236...), the pre-3B prefix incl. 3A lines 320..321 (321 lines / 215,817 B / 228ad95f...), the 3A lines
320..321 SHA, and every earlier Package-03 row. trial_id is sequential from 413. Records every append in
evidence/ledger_appends.json.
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

import pkg03_core as pc  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
LEDGER = REPO_ROOT / "runs/evolution_ledger.jsonl"
APPENDS = SANDBOX_DIR / "evidence/ledger_appends.json"


def _check_prefixes(raw: bytes, prior_rows_sha: str) -> None:
    if hashlib.sha256(raw[: pc.LEDGER_PRE_CP3_BYTES]).hexdigest() != pc.LEDGER_PRE_CP3_SHA256:
        raise SystemExit("LEDGER pre-CP-3 prefix mismatch")
    if hashlib.sha256(raw[: pc.LEDGER_PRE_3B_BYTES]).hexdigest() != pc.LEDGER_PRE_3B_SHA256:
        raise SystemExit("LEDGER pre-3B prefix (incl. 3A lines 320..321) mismatch")
    lines = raw.decode("utf-8").splitlines(keepends=True)
    if hashlib.sha256("".join(lines[319:321]).encode("utf-8")).hexdigest() != pc.LEDGER_3A_LINES_320_321_SHA256:
        raise SystemExit("LEDGER 3A lines 320..321 mismatch")
    if hashlib.sha256(raw[pc.LEDGER_PRE_3B_BYTES:]).hexdigest() != prior_rows_sha:
        raise SystemExit("LEDGER earlier Package-03 rows changed or foreign rows appended")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True, choices=["EV10", "EV11", "EV12", "SEC10_3"])
    ap.add_argument("--mode", required=True, choices=["pre-register", "final-result"])
    ap.add_argument("--detail-json", required=True)
    a = ap.parse_args()
    det_path = (SANDBOX_DIR / a.detail_json).resolve()
    if SANDBOX_DIR.resolve() not in det_path.parents:
        raise SystemExit("detail json must live inside the sandbox")
    detail = json.loads(det_path.read_text(encoding="utf-8"))
    log = json.loads(APPENDS.read_text(encoding="utf-8")) if APPENDS.exists() else {"schema_version": "PKG03_LEDGER_APPENDS_V1", "appends": []}
    prior_sha = log["appends"][-1]["pkg03_suffix_sha256_after"] if log["appends"] else hashlib.sha256(b"").hexdigest()
    kind_req = "%s_%s" % (a.card, "PRE_REGISTERED" if a.mode == "pre-register" else "FINAL_RESULT")
    for e in log["appends"]:
        if e["kind"] == kind_req:
            raise SystemExit("duplicate append refused: %s %s" % (a.card, a.mode))
    raw = LEDGER.read_bytes()
    _check_prefixes(raw, prior_sha)
    lines = raw.decode("utf-8").splitlines()
    max_tid = max(int(json.loads(ln).get("trial_id", 0)) for ln in lines if ln.strip())
    tid = max(max_tid + 1, pc.FIRST_TRIAL_ID)
    if log["appends"] and tid != log["appends"][-1]["trial_id"] + 1:
        raise SystemExit("non-sequential trial id")
    prot_sha = hashlib.sha256((SANDBOX_DIR / "PROTOCOL.json").read_bytes()).hexdigest()
    kind = "%s_%s" % (a.card, "PRE_REGISTERED" if a.mode == "pre-register" else "FINAL_RESULT")
    status = "PRE_REGISTERED" if a.mode == "pre-register" else str(detail.get("final_status", "FINAL_RESULT"))
    rec = {
        "trial_id": tid,
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00"),
        "source_run": "evo_pkg03_ev10_11_12_v1",
        "protocol_id": "LC5-EVO-D1.2-CP3-3B-PKG03-EV10-EV11-EV12-V1",
        "protocol_sha256": prot_sha,
        "git_base_sha": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "family": "lc5_evo_d1_2_cp3_3b_pkg03",
        "track": "cp3_3b_pkg03_%s_%s" % (a.card.lower(), a.mode.replace("-", "_")),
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
    suffix_sha = hashlib.sha256(raw2[pc.LEDGER_PRE_3B_BYTES:]).hexdigest()
    _check_prefixes(raw2[: len(raw)], prior_sha)
    log["appends"].append({
        "card": a.card, "kind": kind, "status": status, "trial_id": tid, "line_number": len(raw2.decode("utf-8").splitlines()),
        "line_sha256": hashlib.sha256(line.encode("utf-8")).hexdigest(), "ledger_bytes_after": len(raw2),
        "ledger_sha256_after": hashlib.sha256(raw2).hexdigest(), "pkg03_suffix_sha256_after": suffix_sha,
        "pre_cp3_prefix_verified": True, "pre_3b_prefix_verified": True, "lines_320_321_verified": True,
        "detail_json": a.detail_json, "detail_sha256": pc.canonical_hash(detail),
    })
    APPENDS.write_text(json.dumps(log, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(log["appends"][-1], indent=1))


if __name__ == "__main__":
    main()
