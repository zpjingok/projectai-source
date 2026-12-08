#!/usr/bin/env python3
"""v5.8.6 Step 1 & Step 2:
  1) Recalibrate Domestic Core_28 Wave 1 (240m / 120m / 60m x sym_1_1, clean_15_075 x hgb)
     under v5.8.6 (trading-day bucketing, matched-coverage MA60, per-fold OOF bundles).
  2) Run pre-fit 7-sector LOSO-WF on Domestic Core_28 120m (clean_15_075, sym_1_1 x hgb).

Strictly enforces:
- Split v2 vault lock: `train_start_year=2016, train_end_year=2024, data_cutoff="2024-12-31 23:59:59"`.
- ZERO contact with 2025 (OOT_2025) or 2026 (Vault_2026).
- Single-process, single-timeframe, single-barrier serial execution for 8GB M1 RAM safety.
- Unified append-only ledger `domestic/core28/core28_v586_ledger.jsonl` shared with Wave 2 30m.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PYTHON_BIN = str(PROJECT_ROOT / ".venv" / "bin" / "python3")
ARCHIVE_DIR = str(PROJECT_ROOT / "market-data" / "tq-pro-archive")
OUT_ROOT = Path(__file__).resolve().parent / "domestic" / "core28"
UNIFIED_LEDGER = OUT_ROOT / "core28_v586_ledger.jsonl"
LOSO_LEDGER = OUT_ROOT / "core28_loso_v586_ledger.jsonl"
DATA_CUTOFF = "2024-12-31 23:59:59"


def _run_serial(cmd: list[str], label: str, expected_file: Path, *, force: bool = False) -> None:
    if expected_file.is_file() and not force:
        print(f"[SKIP] {label} (exists: {expected_file.name})", flush=True)
        return
    t0 = time.perf_counter()
    print(f"[RUN ] {label}", flush=True)
    proc = subprocess.run(
        ["/usr/bin/time", "-l"] + cmd,
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    dt_s = time.perf_counter() - t0
    rss_m = re.search(r"(\d+)\s+maximum resident set size", proc.stderr)
    rss_mb = (int(rss_m.group(1)) / (1024.0 * 1024.0)) if rss_m else -1.0
    if proc.returncode != 0:
        print(f"[FAIL] {label} rc={proc.returncode} ({dt_s:.1f}s, peak_rss={rss_mb:.1f}MB)", flush=True)
        print("STDOUT:", proc.stdout[-1500:], flush=True)
        print("STDERR:", proc.stderr[-1500:], flush=True)
        raise RuntimeError(f"Step failed: {label} (rc={proc.returncode})")
    if not expected_file.is_file():
        raise FileNotFoundError(f"Expected output missing after {label}: {expected_file}")
    print(f"[OK  ] {label} ({dt_s:.1f}s, peak_rss={rss_mb:.1f}MB)", flush=True)


def _step_a_cmd(out_dir: Path, ledger: Path, tf: str, barrier: str, scheme: str) -> list[str]:
    return [
        PYTHON_BIN,
        "-m",
        "quant_lib.self_learner.pipeline",
        "--mode",
        "step_a_2025",
        "--tq-archive-dir",
        ARCHIVE_DIR,
        "--archive-source",
        "session_bars",
        "--train-preset",
        "core_28",
        "--allow-pre2025-train",
        "--train-start-year",
        "2016",
        "--train-end-year",
        "2024",
        "--n-folds",
        "5",
        "--panel-balance",
        "archive_v2",
        "--families",
        "all_abcde",
        "--timeframes",
        tf,
        "--barrier",
        barrier,
        "--backend",
        "hgb",
        "--validation-scheme",
        scheme,
        "--data-cutoff",
        DATA_CUTOFF,
        "--trial-ledger",
        str(ledger),
        "--out-dir",
        str(out_dir),
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", choices=("all", "recal", "loso"), default="all")
    args = ap.parse_args()

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    if args.only in ("all", "recal"):
        od_main = OUT_ROOT / "step_a_main"
        for tf in ("240m", "120m", "60m"):
            for bar in ("sym_1_1", "clean_15_075"):
                exp = od_main / tf / bar / f"step_a_{tf}_{bar}_hgb_report.json"
                cmd = _step_a_cmd(od_main, UNIFIED_LEDGER, tf, bar, "standard")
                _run_serial(cmd, f"Core28 v5.8.6 Recal {tf} {bar} hgb", exp, force=args.force)

    if args.only in ("all", "loso"):
        od_loso = OUT_ROOT / "loso_wf"
        for bar in ("clean_15_075", "sym_1_1"):
            exp = od_loso / "120m" / bar / f"loso_wf_120m_{bar}_hgb_report.json"
            cmd = _step_a_cmd(od_loso, LOSO_LEDGER, "120m", bar, "loso_wf")
            _run_serial(cmd, f"Core28 v5.8.6 7-Sector LOSO-WF 120m {bar} hgb", exp, force=args.force)

    print(f"STEP 1 COMPLETE in {time.perf_counter() - t_all:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
