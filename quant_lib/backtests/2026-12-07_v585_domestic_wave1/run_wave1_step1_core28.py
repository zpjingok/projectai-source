#!/usr/bin/env python3
"""Domestic Wave 1 Step 1: `Core_28` (`2016-2024`, 5-fold annual expanding WF, `240m -> 120m -> 60m`).

Strictly enforces:
- Single-process, single-timeframe, single-(barrier, backend) serial execution for 8GB M1 RAM safety.
- Split v2 vault lock: `train_start_year=2016, train_end_year=2024, data_cutoff="2024-12-31 23:59:59"`.
- ZERO access to `2025 (OOT_2025)` or `2026 (Vault_2026)` (`Val_Look = 0, MT4_Look = 0`).
- Two-stage causal panel balance (`--panel-balance archive_v2`) + `session_bars` + lazy `5m` sub-bar arbitration.
- Shared append-only trial ledger (`core28_wave1_ledger.jsonl`) for homogeneous White Reality Check (WRC).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PYTHON_BIN = str(PROJECT_ROOT / ".venv" / "bin" / "python3")
ARCHIVE_DIR = str(PROJECT_ROOT / "market-data" / "tq-pro-archive")
OUT_ROOT = Path(__file__).resolve().parent / "core28"
LEDGER_PATH = OUT_ROOT / "core28_wave1_ledger.jsonl"
DATA_CUTOFF = "2024-12-31 23:59:59"


def _run_serial(cmd: list[str], label: str, expected_file: Path, *, force: bool = False) -> None:
    if expected_file.is_file() and not force:
        print(f"[SKIP] {label} (exists: {expected_file.name})", flush=True)
        return
    t0 = time.perf_counter()
    print(f"[RUN ] {label}", flush=True)
    # Use macOS `/usr/bin/time -l` to log exact peak RSS in MB for 8GB M1 safety audit
    wrapped = ["/usr/bin/time", "-l"] + cmd
    proc = subprocess.run(
        wrapped,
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


def _base_cmd(out_dir: Path, tf: str, barrier: str, backend: str, scheme: str) -> list[str]:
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
        "--timeframes",
        tf,
        "--barrier",
        barrier,
        "--backend",
        backend,
        "--validation-scheme",
        scheme,
        "--data-cutoff",
        DATA_CUTOFF,
        "--trial-ledger",
        str(LEDGER_PATH),
        "--out-dir",
        str(out_dir),
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tfs", default="240m,120m,60m")
    ap.add_argument("--schemes", default="standard,pullback_fsm_ablation", help="Comma list: standard,pullback_fsm_ablation,loso_wf")
    ap.add_argument("--backends", default="logistic,hgb")
    ap.add_argument("--barriers", default="sym_1_1,clean_15_075")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    tfs = [x.strip() for x in args.tfs.split(",") if x.strip()]
    schemes = [x.strip() for x in args.schemes.split(",") if x.strip()]
    backends = [x.strip() for x in args.backends.split(",") if x.strip()]
    barriers = [x.strip() for x in args.barriers.split(",") if x.strip()]

    t_all = time.perf_counter()
    for scheme in schemes:
        for tf in tfs:
            for bar in barriers:
                for bk in backends:
                    if scheme == "standard":
                        od = OUT_ROOT / "step_a_main"
                        exp = od / tf / bar / f"step_a_{tf}_{bar}_{bk}_report.json"
                    elif scheme == "pullback_fsm_ablation":
                        od = OUT_ROOT / "fsm_ablation"
                        exp = od / tf / bar / f"pullback_fsm_ablation_{tf}_{bar}_{bk}_report.json"
                    elif scheme == "loso_wf":
                        od = OUT_ROOT / "loso_wf"
                        exp = od / tf / bar / f"loso_wf_{tf}_{bar}_{bk}_report.json"
                    else:
                        raise ValueError(f"Unknown scheme: {scheme}")
                    cmd = _base_cmd(od, tf, bar, bk, scheme)
                    _run_serial(cmd, f"Core28 {scheme} {tf} {bar} {bk}", exp, force=args.force)

    print(f"ALL REQUESTED Core_28 RUNS COMPLETE in {time.perf_counter() - t_all:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
