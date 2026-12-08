#!/usr/bin/env python3
"""Master serial orchestrator for v5.8.6 Calibration + 120m 7-Sector LOSO-WF + Domestic/MT4 Wave 2.

Execution order (strictly single-process serial for 8GB M1 RAM safety; ZERO 2025/2026 contact):
  1. Step 1: Core_28 Wave 1 v5.8.6 recalibration (240m/120m/60m hgb) + 120m 7-sector LOSO-WF (~35-40 min)
  2. Step 3: MT4 External Pool Wave 2 (240m/60m/30m + USDCNH 30m + 15m + 5m C1 strict spread, ~10-15 min)
  3. Step 2: Domestic Wave 2 (Core_28 30m 2016-2024 + 15m 2021-2024 + 15m 2016-2020 backward +
             Holdout_6/Probes_3 + strict 100% OOF Specific-Contract Audits, ~45-65 min)
  4. Summarize & Render: Wave 2 Stop-Gate JSON + report.md (100% script-generated from JSON)

Hard Vault Lock: data_cutoff = "2024-12-31 23:59:59" (Domestic 2025 = 0/3, MT4 2025 = 0/2, Vault 2026 = 0/1).
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
PYTHON_BIN = str(PROJECT_ROOT / ".venv" / "bin" / "python3")


def _run(script: str, extra: list[str] | None = None) -> None:
    cmd = [PYTHON_BIN, str(HERE / script)] + (extra or [])
    print(f"\n==================== {script} {' '.join(extra or [])} ====================", flush=True)
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT))
    dt_s = time.perf_counter() - t0
    if proc.returncode != 0:
        raise RuntimeError(f"{script} failed with rc={proc.returncode} after {dt_s:.1f}s")
    print(f"[DONE] {script} in {dt_s:.1f}s", flush=True)


def main() -> int:
    t0 = time.perf_counter()
    _run("run_step1_wave1_recal_and_120m_loso.py")
    _run("run_step3_mt4_wave2.py")
    _run("run_step2_domestic_wave2.py")
    if (HERE / "summarize_and_render_wave2.py").is_file():
        _run("summarize_and_render_wave2.py")
    print(f"\nALL v5.8.6 RECAL + WAVE 2 STEPS COMPLETE in {time.perf_counter() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
