#!/usr/bin/env python3
"""Wave 3 Domestic OOT_2025 Cartridge #1 (1/3) — Serial Read-Only Exam Runner.

Strictly locked to `data_cutoff = "2025-12-31 23:59:59"` (ZERO contact with >= 2026-01-01).
Runs the 4 authorized exams sequentially in isolated subprocesses:
  [2A] Core_28 120m clean_15_075 hgb index OOT_2025 (`step_b_oot_frozen --eval-year 2025`)
  [2B] Core_28 2025 specific main-contract audit (`contract_audit --allow-2025-oot`, full 2016-2024 frozen bundle)
  [2C-1] Holdout_6 2025 zero-shot OOB (`zero_shot_oob --eval-preset holdout_6`)
  [2C-2] Probes_3 2025 zero-shot OOB (`zero_shot_oob --eval-preset probes_3`)
"""
from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
PYTHON = REPO_ROOT / ".venv" / "bin" / "python3"
ARCHIVE_DIR = REPO_ROOT / "market-data" / "tq-pro-archive"
MANIFEST = (
    REPO_ROOT
    / "quant_lib"
    / "backtests"
    / "2026-12-07_v586_wave2_and_recal"
    / "domestic"
    / "core28"
    / "step_a_main"
    / "120m"
    / "clean_15_075"
    / "step_a_120m_clean_15_075_hgb_manifest.json"
)
OUT_W3 = REPO_ROOT / "quant_lib" / "backtests" / "2026-12-08_v586_wave3_oot2025_cartridge1"
DATA_CUTOFF = "2025-12-31 23:59:59"


def run_step(name: str, cmd: list[str]) -> dict:
    print(f"\n=== [{name}] START ===", flush=True)
    print("CMD:", " ".join(cmd), flush=True)
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False)
    elapsed = round(time.time() - t0, 2)
    # On macOS, ru_maxrss is in bytes
    child_rss_mb = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / (1024 * 1024), 2)
    print(f"=== [{name}] EXIT={proc.returncode} elapsed={elapsed}s peak_child_rss={child_rss_mb}MB ===", flush=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Step {name} failed with exit code {proc.returncode}")
    return {
        "name": name,
        "returncode": proc.returncode,
        "elapsed_sec": elapsed,
        "cumulative_peak_child_rss_mb": child_rss_mb,
        "cmd": cmd,
    }


def main() -> int:
    OUT_W3.mkdir(parents=True, exist_ok=True)
    index_exam_json = OUT_W3 / "core28_index_2025" / "step_b_2025_120m_clean_15_075_exam.json"

    steps = [
        (
            "2A_core28_index_2025",
            [
                str(PYTHON),
                "-m",
                "quant_lib.self_learner.pipeline",
                "--mode",
                "step_b_oot_frozen",
                "--eval-year",
                "2025",
                "--frozen-manifest",
                str(MANIFEST),
                "--tq-archive-dir",
                str(ARCHIVE_DIR),
                "--archive-source",
                "auto",
                "--warmup-bars",
                "600",
                "--n-perms",
                "1000",
                "--data-cutoff",
                DATA_CUTOFF,
                "--out-dir",
                str(OUT_W3 / "core28_index_2025"),
            ],
        ),
        (
            "2B_core28_contracts_2025",
            [
                str(PYTHON),
                "-m",
                "quant_lib.self_learner.pipeline",
                "--mode",
                "contract_audit",
                "--frozen-manifest",
                str(MANIFEST),
                "--tq-archive-dir",
                str(ARCHIVE_DIR),
                "--eval-start-date",
                "2025-01-01",
                "--eval-end-date",
                "2025-12-31",
                "--index-ref-report",
                str(index_exam_json),
                "--allow-2025-oot",
                "--data-cutoff",
                DATA_CUTOFF,
                "--out-dir",
                str(OUT_W3 / "core28_contracts_2025"),
            ],
        ),
        (
            "2C1_holdout6_2025",
            [
                str(PYTHON),
                "-m",
                "quant_lib.self_learner.pipeline",
                "--mode",
                "zero_shot_oob",
                "--frozen-manifest",
                str(MANIFEST),
                "--tq-archive-dir",
                str(ARCHIVE_DIR),
                "--eval-preset",
                "holdout_6",
                "--train-start-year",
                "2025",
                "--train-end-year",
                "2025",
                "--eval-start-date",
                "2025-01-01",
                "--eval-end-date",
                "2025-12-31",
                "--warmup-bars",
                "600",
                "--n-perms",
                "500",
                "--data-cutoff",
                DATA_CUTOFF,
                "--out-dir",
                str(OUT_W3 / "holdout6_2025"),
            ],
        ),
        (
            "2C2_probes3_2025",
            [
                str(PYTHON),
                "-m",
                "quant_lib.self_learner.pipeline",
                "--mode",
                "zero_shot_oob",
                "--frozen-manifest",
                str(MANIFEST),
                "--tq-archive-dir",
                str(ARCHIVE_DIR),
                "--eval-preset",
                "probes_3",
                "--train-start-year",
                "2025",
                "--train-end-year",
                "2025",
                "--eval-start-date",
                "2025-01-01",
                "--eval-end-date",
                "2025-12-31",
                "--warmup-bars",
                "600",
                "--n-perms",
                "500",
                "--data-cutoff",
                DATA_CUTOFF,
                "--out-dir",
                str(OUT_W3 / "probes3_2025"),
            ],
        ),
    ]

    meta = {
        "schema": "wave3_oot2025_cartridge1_run_meta",
        "data_cutoff": DATA_CUTOFF,
        "frozen_manifest": str(MANIFEST),
        "cartridge_slot": "domestic_oot_2025_1_of_3",
        "vault_2026_touched": False,
        "steps": [],
    }
    t_all = time.time()
    for name, cmd in steps:
        meta["steps"].append(run_step(name, cmd))
    meta["total_elapsed_sec"] = round(time.time() - t_all, 2)
    (OUT_W3 / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nALL 4 WAVE 3 STEPS COMPLETE in {meta['total_elapsed_sec']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
