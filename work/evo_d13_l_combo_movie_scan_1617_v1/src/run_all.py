"""End-to-end orchestrator for D13-L-COMBO-MOVIE-SCAN-1617-01."""
from __future__ import annotations

import json
from pathlib import Path
import sys

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from combo_scanner import run_full_scan
from intake_multitf_1617 import run_intake
from report_builder import build_all_reports


def main() -> int:
    repo_root = Path.cwd()
    card_dir = repo_root / "work/evo_d13_l_combo_movie_scan_1617_v1"
    (card_dir / "private_local/tmp").mkdir(parents=True, exist_ok=True)
    intake = run_intake(repo_root, card_dir)
    scan = run_full_scan(card_dir)
    delivery = build_all_reports(card_dir, include_review="--include-review" in sys.argv)
    print(json.dumps({"intake_parity": intake["cross_tf_ohlc_parity"], "scan": scan, "delivery_status": delivery["status"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
