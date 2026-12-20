#!/usr/bin/env python3
"""Pure-stdlib offline verifier entrypoint for LC5-EVO-D1.2.1 W23-P0 (Python 3.9+, 0 third-party deps).

Usage:
    python3 -I -B verify.py --public
    python3 -I -B verify.py --tamper-test
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.canonical import canonical_sha256
from src.checks import run_tamper_test_suite, verify_public_package


def main() -> int:
    ap = argparse.ArgumentParser(description="Offline verifier for LC5-EVO-D1.2.1 W23-P0.")
    ap.add_argument("--public", action="store_true", help="Run deterministic double-pass offline public verification.")
    ap.add_argument("--tamper-test", action="store_true", help="Run 34-case adversarial tamper-test suite (with report re-render & manifest re-sign).")
    args = ap.parse_args()

    if not args.public and not args.tamper_test:
        ap.error("Specify --public and/or --tamper-test")

    exit_code = 0
    if args.public:
        r1 = verify_public_package(ROOT, run_guard=True)
        r2 = verify_public_package(ROOT, run_guard=True)
        det_ok = canonical_sha256(r1) == canonical_sha256(r2)
        out = {
            "mode": "public",
            "deterministic_double_run_ok": det_ok,
            "all_passed": bool(r1["all_passed"] and r2["all_passed"] and det_ok),
            "error_count": r1["error_count"],
            "errors": r1["errors"],
            "manifest_file_count": r1.get("manifest_file_count"),
            "guard_repo_is_none": r1.get("guard_repo_is_none"),
            "sentinel_probes_passed": r1.get("sentinel_probes", {}).get("probes_passed"),
            "sentinel_probes_total": r1.get("sentinel_probes", {}).get("probes_total"),
            "synthetic_passed": r1.get("synthetic_self_checks", {}).get("passed"),
            "synthetic_total": r1.get("synthetic_self_checks", {}).get("total"),
            "summary_canonical_sha256": r1.get("summary_canonical_sha256"),
            "report_sha256": r1.get("report_sha256"),
        }
        print(json.dumps(out, sort_keys=True, ensure_ascii=False))
        if not out["all_passed"]:
            exit_code = 1

    if args.tamper_test:
        tr = run_tamper_test_suite(ROOT)
        print(json.dumps({"mode": "tamper-test", **tr}, sort_keys=True, ensure_ascii=False))
        if not tr["all_passed"]:
            exit_code = 1

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
