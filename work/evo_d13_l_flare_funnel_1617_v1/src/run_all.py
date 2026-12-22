"""End-to-end CPU runner for D13-L-FLARE-FUNNEL-1617-01 V1.0."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

SRC_DIR = Path(__file__).resolve().parent
CARD_DIR = SRC_DIR.parent
REPO_ROOT = CARD_DIR.parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from funnel_eval_and_models import run_funnel_experiments
from intake_multitf_htf import run_intake
from report_builder import build_truth_table_and_report, seal_manifest_zip_and_delivery


def main() -> int:
    t0 = time.time()
    (CARD_DIR / "private_local/tmp").mkdir(parents=True, exist_ok=True)
    intake = run_intake(REPO_ROOT, CARD_DIR)
    t1 = time.time()
    summary = run_funnel_experiments(CARD_DIR)
    t2 = time.time()
    build_truth_table_and_report(CARD_DIR)
    seal_manifest_zip_and_delivery(CARD_DIR)
    t3 = time.time()
    print(json.dumps({
        "status": "OK",
        "elapsed_sec": {"intake": round(t1 - t0, 2), "funnel": round(t2 - t1, 2), "report": round(t3 - t2, 2), "total": round(t3 - t0, 2)},
        "active_symbols_1617": intake["d10_universe"]["active_2016_2017_mature_symbols"],
        "summary": summary,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
