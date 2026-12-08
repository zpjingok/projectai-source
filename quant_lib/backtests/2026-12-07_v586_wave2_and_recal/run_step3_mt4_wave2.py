#!/usr/bin/env python3
"""v5.8.6 MT4 External Independent Pool Wave 2 (hgb only, M0=all_abcde, strictly <= 2024-12-31):
  3A) MT4 240m, 60m, 30m (XAUUSD,OILUSD, 2021-01-01..2024-12-31, 4 folds, --allow-h1-warmup)
      -> unified MT4 2021-2024 v5.8.6 ledger (`mt4/mt4_v586_2021_2024_ledger.jsonl`)
  3B) MT4 30m USDCNH (2023-01-01..2024-12-31) silence probe on both 30m frozen bundles
  3C) MT4 15m (XAUUSD,OILUSD, 2024-02-02..2024-12-31, 3 rolling folds) -> `mt4/mt4_v586_15m_2024_ledger.jsonl`
  3D) MT4 5m Stage S0 Strict-Spread Survival Screen (C1: 2024-07-23..2024-12-31, 3 rolling folds;
      evaluates BOTH primary 0.20/0.030 and strict 0.35/0.050 spreads; ZERO touch on 2025 C2!)

ZERO contact with MT4 C2+C3 (2025) or C4+C5 (2026+).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PYTHON_BIN = str(PROJECT_ROOT / ".venv" / "bin" / "python3")
MT4_DB = str(PROJECT_ROOT / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3")
OUT_ROOT = Path(__file__).resolve().parent / "mt4"
LEDGER_21_24 = OUT_ROOT / "mt4_v586_2021_2024_ledger.jsonl"
LEDGER_15M = OUT_ROOT / "mt4_v586_15m_2024_ledger.jsonl"
LEDGER_5M = OUT_ROOT / "mt4_v586_5m_c1_ledger.jsonl"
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


def _mt4_step_a_cmd(
    out_dir: Path,
    ledger: Path,
    tf: str,
    barrier: str,
    start_date: str,
    end_date: str,
    n_folds: int,
    *,
    allow_h1_warmup: bool = False,
) -> list[str]:
    cmd = [
        PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
        "--mode", "step_a_2025",
        "--mt4-sqlite", MT4_DB,
        "--mt4-symbols", "XAUUSD,OILUSD",
        "--eval-start-date", start_date,
        "--eval-end-date", end_date,
        "--n-folds", str(n_folds),
        "--warmup-bars", "600",
        "--families", "all_abcde",
        "--timeframes", tf,
        "--barrier", barrier,
        "--backend", "hgb",
        "--validation-scheme", "standard",
        "--data-cutoff", DATA_CUTOFF,
        "--trial-ledger", str(ledger),
        "--out-dir", str(out_dir),
    ]
    if allow_h1_warmup:
        cmd.append("--allow-h1-warmup")
    return cmd


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    # 3A: MT4 240m / 60m / 30m (2021-2024, 4 folds -> unified v5.8.6 MT4 ledger)
    od_21_24 = OUT_ROOT / "step_a_2021_2024"
    for tf in ("240m", "60m", "30m"):
        for bar in ("sym_1_1", "clean_15_075"):
            exp = od_21_24 / tf / bar / f"step_a_{tf}_{bar}_hgb_report.json"
            cmd = _mt4_step_a_cmd(
                od_21_24, LEDGER_21_24, tf, bar, "2021-01-01", "2024-12-31", 4, allow_h1_warmup=True
            )
            _run_serial(cmd, f"MT4 v5.8.6 {tf} (2021-2024) {bar} hgb", exp, force=args.force)

    # 3B: MT4 30m USDCNH (2023-2024) silence probe
    for bar in ("sym_1_1", "clean_15_075"):
        mp = od_21_24 / "30m" / bar / f"step_a_30m_{bar}_hgb_manifest.json"
        od_u = OUT_ROOT / "usdcnh_probe" / f"30m_{bar}_hgb"
        exp_u = od_u / "zero_shot_oob_30m_hgb_exam.json"
        cmd_u = [
            PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
            "--mode", "zero_shot_oob",
            "--frozen-manifest", str(mp),
            "--mt4-sqlite", MT4_DB,
            "--mt4-symbols", "USDCNH",
            "--eval-start-date", "2023-01-01",
            "--eval-end-date", "2024-12-31",
            "--warmup-bars", "600",
            "--data-cutoff", DATA_CUTOFF,
            "--n-perms", "300",
            "--out-dir", str(od_u),
        ]
        _run_serial(cmd_u, f"MT4 USDCNH Silence Probe 30m {bar} hgb", exp_u, force=args.force)

    # 3C: MT4 15m (2024-02-02 .. 2024-12-31, 3 rolling folds)
    od_15m = OUT_ROOT / "step_a_15m_2024"
    for bar in ("sym_1_1", "clean_15_075"):
        exp = od_15m / "15m" / bar / f"step_a_15m_{bar}_hgb_report.json"
        cmd = _mt4_step_a_cmd(
            od_15m, LEDGER_15M, "15m", bar, "2024-02-02", "2024-12-31", 3, allow_h1_warmup=False
        )
        _run_serial(cmd, f"MT4 v5.8.6 15m (2024-02..12) {bar} hgb", exp, force=args.force)

    # 3D: MT4 5m Stage S0 Strict-Spread Survival Screen (C1: 2024-07-23 .. 2024-12-31, 3 rolling folds)
    od_5m = OUT_ROOT / "step_a_5m_c1"
    for bar in ("sym_1_1", "clean_15_075"):
        exp = od_5m / "5m" / bar / f"step_a_5m_{bar}_hgb_report.json"
        cmd = _mt4_step_a_cmd(
            od_5m, LEDGER_5M, "5m", bar, "2024-07-23", "2024-12-31", 3, allow_h1_warmup=False
        )
        _run_serial(cmd, f"MT4 v5.8.6 5m Stage S0 (C1 2024-07..12) {bar} hgb", exp, force=args.force)

    print(f"STEP 3 MT4 WAVE 2 COMPLETE in {time.perf_counter() - t_all:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
