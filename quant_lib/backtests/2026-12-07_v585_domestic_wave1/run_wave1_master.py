#!/usr/bin/env python3
"""Master serial runner for Domestic Wave 1 (8GB M1 RAM-safe priority order).

Executes serially (each model in its own subprocess so RSS resets to 0 between runs):
1. Core_28 standard WF (`hgb`): 240m -> 120m -> 60m x (sym_1_1, clean_15_075)
   [240m sym_1_1 logistic & hgb already completed -> automatically skipped]
2. Core_28 pullback_fsm_ablation (`logistic` + `hgb`): 240m -> 120m -> 60m x (sym_1_1, clean_15_075)
3. Dom_ExGoldOil_25 standard WF (`hgb`): 240m -> 60m x (sym_1_1, clean_15_075)
4. All 4 zero-cartridge-burn Gauntlet Exams (`run_wave1_step3_gauntlet.py`)

Strictly enforces `data_cutoff = "2024-12-31 23:59:59"`, ZERO access to 2025/2026 (`Val_Look=0, MT4_Look=0`).
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
PYTHON_BIN = str(PROJECT_ROOT / ".venv" / "bin" / "python3")


def _stage(title: str, cmd: list[str]) -> None:
    t0 = time.perf_counter()
    print(f"\n================ {title} ================", flush=True)
    proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT))
    if proc.returncode != 0:
        raise RuntimeError(f"Stage failed ({proc.returncode}): {title}")
    print(f"================ DONE {title} ({time.perf_counter() - t0:.1f}s) ================\n", flush=True)


def main() -> int:
    t_all = time.perf_counter()

    # 1. Core_28 standard WF (`hgb`) across 240m -> 120m -> 60m
    _stage(
        "STAGE 1A: Core_28 standard WF (hgb, 240m->120m->60m)",
        [PYTHON_BIN, str(HERE / "run_wave1_step1_core28.py"), "--tfs", "240m,120m,60m", "--schemes", "standard", "--backends", "hgb"],
    )

    # 2. Core_28 pullback_fsm_ablation (`logistic` + `hgb`) across 240m -> 120m -> 60m
    _stage(
        "STAGE 1B: Core_28 pullback_fsm_ablation (logistic+hgb, 240m->120m->60m)",
        [PYTHON_BIN, str(HERE / "run_wave1_step1_core28.py"), "--tfs", "240m,120m,60m", "--schemes", "pullback_fsm_ablation", "--backends", "logistic,hgb"],
    )

    # 3. Dom_ExGoldOil_25 desensitized WF (`hgb`) across 240m -> 60m
    _stage(
        "STAGE 2: Dom_ExGoldOil_25 standard WF (hgb, 240m->60m)",
        [PYTHON_BIN, str(HERE / "run_wave1_step2_exgoldoil25.py"), "--tfs", "240m,60m", "--backends", "hgb"],
    )

    # 4. All 4 Zero-Burn Gauntlet Exams
    _stage(
        "STAGE 3: All 4 Zero-Burn Gauntlet Exams",
        [PYTHON_BIN, str(HERE / "run_wave1_step3_gauntlet.py")],
    )

    print(f"\nALL DOMESTIC WAVE 1 STAGES COMPLETED IN {time.perf_counter() - t_all:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
