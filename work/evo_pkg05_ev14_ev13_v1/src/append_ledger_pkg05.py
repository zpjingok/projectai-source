"""Strict append-only global ledger writer (pure Python 3.9.6 stdlib) for CP-4 / Container 4A / Package 05.

Verifies byte-exact preservation of:
  * pre-CP-3 319 lines / 212,541 B (SHA-256 3f95d236...)
  * pre-4A 331 lines / 227,694 B (SHA-256 8df1cd39...)
  * lines 320..331 (SHA-256 f24eb377...)
  * every earlier Container 4A row.
Appends sequential trial_id 423..426 for EV14 and EV13.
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

import pkg05_core as pc  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)
LEDGER = REPO_ROOT / "runs/evolution_ledger.jsonl"
APPENDS = SANDBOX_DIR / "evidence/ledger_appends.json"
GIT_BASE_SHA = "a136a19501688d7c1077cdb1c3eba55c84519e1f"
PROTOCOL_ID = "LC5-EVO-D1.2-CP4-4A-PKG05-EV14-EV13-V1"

ALLOWED_KINDS = {
    ("EV14", "pre-register"): ("EV14_PRE_REGISTERED", 423),
    ("EV14", "final-result"): ("EV14_FINAL_RESULT", 424),
    ("EV13", "pre-register"): ("EV13_PRE_REGISTERED", 425),
    ("EV13", "conditional-gate"): ("EV13_CONDITIONAL_GATE_EVALUATED", 425),
    ("EV13", "final-result"): ("EV13_FINAL_RESULT", 426),
}


def _check_prefixes(raw: bytes, prior_rows_sha: str) -> None:
    if hashlib.sha256(raw[: pc.LEDGER_PRE_CP3_BYTES]).hexdigest() != pc.LEDGER_PRE_CP3_SHA256:
        raise SystemExit("LEDGER pre-CP-3 prefix mismatch")
    if hashlib.sha256(raw[: pc.LEDGER_PRE_3C_BYTES]).hexdigest() != pc.LEDGER_PRE_3C_SHA256:
        raise SystemExit("LEDGER pre-3C prefix mismatch")
    if hashlib.sha256(raw[: pc.LEDGER_PRE_4A_BYTES]).hexdigest() != pc.LEDGER_PRE_4A_SHA256:
        raise SystemExit("LEDGER pre-4A 331-line prefix mismatch")
    lines = raw.decode("utf-8").splitlines(keepends=True)
    if hashlib.sha256("".join(lines[319:331]).encode("utf-8")).hexdigest() != pc.LEDGER_LINES_320_331_SHA256:
        raise SystemExit("LEDGER lines 320..331 mismatch")
    if hashlib.sha256(raw[pc.LEDGER_PRE_4A_BYTES:]).hexdigest() != prior_rows_sha:
        raise SystemExit("LEDGER earlier 4A rows changed or foreign rows appended")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True, choices=["EV14", "EV13"])
    ap.add_argument("--mode", required=True, choices=["pre-register", "conditional-gate", "final-result"])
    ap.add_argument("--detail-json", required=True)
    a = ap.parse_args()
    if (a.card, a.mode) not in ALLOWED_KINDS:
        raise SystemExit("Invalid card/mode pair: %s / %s" % (a.card, a.mode))
    kind, expected_tid = ALLOWED_KINDS[(a.card, a.mode)]

    det_path = (SANDBOX_DIR / a.detail_json).resolve()
    if SANDBOX_DIR.resolve() not in det_path.parents:
        raise SystemExit("detail json must live inside the sandbox")
    detail = json.loads(det_path.read_text(encoding="utf-8"))
    log = (
        json.loads(APPENDS.read_text(encoding="utf-8"))
        if APPENDS.exists()
        else {"schema_version": "PKG05_LEDGER_APPENDS_V1", "appends": []}
    )
    prior_sha = log["appends"][-1]["pkg05_suffix_sha256_after"] if log["appends"] else hashlib.sha256(b"").hexdigest()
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
    if a.mode == "pre-register":
        status = "PRE_REGISTERED"
    elif a.mode == "conditional-gate":
        status = str(detail.get("conditional_gate_status", "DEFERRED_NO_UPSTREAM_U_POSITIVE"))
    else:
        status = str(detail.get("final_status", "FINAL_RESULT"))

    rec = {
        "trial_id": tid,
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00"),
        "source_run": "evo_pkg05_ev14_ev13_v1",
        "protocol_id": PROTOCOL_ID,
        "protocol_sha256": prot_sha,
        "git_base_sha": GIT_BASE_SHA,
        "family": "lc5_evo_d1_2_cp4_4a_pkg05",
        "track": "cp4_4a_pkg05_%s_%s" % (a.card.lower(), a.mode.replace("-", "_")),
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
    suffix_sha = hashlib.sha256(raw2[pc.LEDGER_PRE_4A_BYTES:]).hexdigest()
    _check_prefixes(raw2[: len(raw)], prior_sha)
    log["appends"].append({
        "card": a.card,
        "kind": kind,
        "status": status,
        "trial_id": tid,
        "line_number": len(raw2.decode("utf-8").splitlines()),
        "line_sha256": hashlib.sha256(line.encode("utf-8")).hexdigest(),
        "ledger_bytes_after": len(raw2),
        "ledger_sha256_after": hashlib.sha256(raw2).hexdigest(),
        "pkg05_suffix_sha256_after": suffix_sha,
        "pre_cp3_prefix_verified": True,
        "pre_4a_prefix_verified": True,
        "lines_320_331_verified": True,
        "detail_json": a.detail_json,
        "detail_sha256": pc.canonical_hash(detail),
    })
    APPENDS.write_text(json.dumps(log, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(log["appends"][-1], indent=2))


if __name__ == "__main__":
    main()
