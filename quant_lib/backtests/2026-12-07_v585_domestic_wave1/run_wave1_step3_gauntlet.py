#!/usr/bin/env python3
"""Domestic Wave 1 Step 3: All 4 Zero-Cartridge-Burn Gauntlet Exams (`<= 2024-12-31`, `Val_Look=0, MT4_Look=0`).

1. Domestic New Listings Holdout (`ARCHIVE_NEW_LISTINGS_HOLDOUT_6`: `IM,TL,ao,lc,br,SH`, `2023-2024`).
2. Domestic Heterogeneous Stress Probes (`ARCHIVE_STRESS_PROBES_3`: `jd,AP,CJ`, `2016-2024`).
3. Cross-Market Bidirectional Desensitized Exam:
   - Channel A: `Dom_ExGoldOil_25` (`240m, 60m`) -> MT4 `XAUUSD,OILUSD` (`2021-2024`).
   - Channel B: Frozen MT4 Seeds (`MT4_240m_sym_1_1_hgb`, `MT4_60m_clean_15_075_hgb`) ->
     (i) Domestic `Dom_ExGoldOil_25` (`2016-2024`) and
     (ii) Domestic `SHFE.au,SHFE.ag` (`2016-2020`, strictly non-overlapping with MT4 `2021-2024`).
4. Real Specific Main-Contract Zero-Stitching Audit (`>=75%` retention, `<=3%` WR decay)
   + Broad A-Share ETF `T+1` Long-Only Transfer Probe (`2018-2024`) on Top `Core_28` candidates.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PYTHON_BIN = str(PROJECT_ROOT / ".venv" / "bin" / "python3")
ARCHIVE_DIR = str(PROJECT_ROOT / "market-data" / "tq-pro-archive")
MT4_SQLITE = str(PROJECT_ROOT / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3")
WAVE1_DIR = Path(__file__).resolve().parent
CORE28_MAIN = WAVE1_DIR / "core28" / "step_a_main"
EXGO25_MAIN = WAVE1_DIR / "dom_ex_gold_oil_25" / "step_a_main"
MT4_STAGE1_MAIN = (
    PROJECT_ROOT
    / "quant_lib"
    / "backtests"
    / "2026-12-06_v585_wave0_and_mt4_stage1"
    / "mt4_stage1"
    / "step_a_main"
)
GAUNTLET_ROOT = WAVE1_DIR / "gauntlet"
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
        raise RuntimeError(f"Gauntlet failed: {label} (rc={proc.returncode})")
    if not expected_file.is_file():
        raise FileNotFoundError(f"Expected output missing after {label}: {expected_file}")
    print(f"[OK  ] {label} ({dt_s:.1f}s, peak_rss={rss_mb:.1f}MB)", flush=True)


def _select_top_core28_candidates() -> list[tuple[str, str, str, Path, Path, float]]:
    """Select best candidate per TF (`240m`, `120m`, `60m`) + any other overall top-3 positive candidate."""
    all_cands: list[tuple[str, str, str, Path, Path, float, int]] = []
    for tf in ("240m", "120m", "60m"):
        for bar in ("sym_1_1", "clean_15_075"):
            for bk in ("hgb", "logistic"):
                rep_p = CORE28_MAIN / tf / bar / f"step_a_{tf}_{bar}_{bk}_report.json"
                man_p = CORE28_MAIN / tf / bar / f"step_a_{tf}_{bar}_{bk}_manifest.json"
                if not (rep_p.is_file() and man_p.is_file()):
                    continue
                d = json.loads(rep_p.read_text(encoding="utf-8"))
                cw = (d.get("candidate_scorecard") or {}).get("cluster_equal_weighted") or {}
                exp1 = float(cw.get("cluster_expectancy_net_1t_sigma", -99.0))
                n_cl = int(cw.get("n_clusters", 0))
                all_cands.append((tf, bar, bk, man_p, rep_p, exp1, n_cl))

    selected_keys: set[tuple[str, str, str]] = set()
    chosen: list[tuple[str, str, str, Path, Path, float]] = []
    # Best per TF (requiring >= 100 clusters when available)
    for tf in ("240m", "120m", "60m"):
        tf_pool = [c for c in all_cands if c[0] == tf and c[6] >= 100] or [c for c in all_cands if c[0] == tf]
        if tf_pool:
            best = max(tf_pool, key=lambda x: x[5])
            key = (best[0], best[1], best[2])
            if key not in selected_keys:
                selected_keys.add(key)
                chosen.append(best[:6])
    # Also ensure overall top 3 (with >= 100 clusters and positive 1t exp) are included
    for c in sorted([x for x in all_cands if x[6] >= 100 and x[5] > 0], key=lambda x: x[5], reverse=True)[:3]:
        key = (c[0], c[1], c[2])
        if key not in selected_keys:
            selected_keys.add(key)
            chosen.append(c[:6])
    return chosen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--skip-contracts", action="store_true")
    args = ap.parse_args()

    GAUNTLET_ROOT.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    # 1. Domestic New Listings Holdout (`holdout_6`, `2023-2024`) on `Core_28` 60m & 120m
    for tf in ("120m", "60m"):
        for bar in ("sym_1_1", "clean_15_075"):
            for bk in ("hgb", "logistic"):
                man = CORE28_MAIN / tf / bar / f"step_a_{tf}_{bar}_{bk}_manifest.json"
                if not man.is_file():
                    continue
                od = GAUNTLET_ROOT / "1_holdout_6" / tf / bar / bk
                exp = od / f"zero_shot_oob_{tf}_{bk}_exam.json"
                cmd = [
                    PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                    "--mode", "zero_shot_oob",
                    "--frozen-manifest", str(man),
                    "--tq-archive-dir", ARCHIVE_DIR,
                    "--archive-source", "session_bars",
                    "--eval-preset", "holdout_6",
                    "--train-start-year", "2023",
                    "--train-end-year", "2024",
                    "--eval-start-date", "2023-01-01",
                    "--eval-end-date", "2024-12-31",
                    "--allow-pre2025-train",
                    "--warmup-bars", "600",
                    "--data-cutoff", DATA_CUTOFF,
                    "--out-dir", str(od),
                ]
                _run_serial(cmd, f"Exam1 Holdout6 {tf} {bar} {bk}", exp, force=args.force)

    # 2. Domestic Heterogeneous Stress Probes (`probes_3`, `2016-2024`) on `Core_28` 240m / 120m / 60m
    for tf in ("240m", "120m", "60m"):
        for bar in ("sym_1_1", "clean_15_075"):
            for bk in ("hgb", "logistic"):
                man = CORE28_MAIN / tf / bar / f"step_a_{tf}_{bar}_{bk}_manifest.json"
                if not man.is_file():
                    continue
                od = GAUNTLET_ROOT / "2_probes_3" / tf / bar / bk
                exp = od / f"zero_shot_oob_{tf}_{bk}_exam.json"
                cmd = [
                    PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                    "--mode", "zero_shot_oob",
                    "--frozen-manifest", str(man),
                    "--tq-archive-dir", ARCHIVE_DIR,
                    "--archive-source", "session_bars",
                    "--eval-preset", "probes_3",
                    "--train-start-year", "2016",
                    "--train-end-year", "2024",
                    "--allow-pre2025-train",
                    "--warmup-bars", "600",
                    "--data-cutoff", DATA_CUTOFF,
                    "--out-dir", str(od),
                ]
                _run_serial(cmd, f"Exam2 Probes3 {tf} {bar} {bk}", exp, force=args.force)

    # 3A. Cross-Market Channel A: `Dom_ExGoldOil_25` -> MT4 `XAUUSD,OILUSD` (`2021-2024`)
    for tf in ("240m", "60m"):
        for bar in ("sym_1_1", "clean_15_075"):
            for bk in ("hgb", "logistic"):
                man = EXGO25_MAIN / tf / bar / f"step_a_{tf}_{bar}_{bk}_manifest.json"
                if not man.is_file():
                    continue
                od = GAUNTLET_ROOT / "3a_dom25_to_mt4" / tf / bar / bk
                exp = od / f"zero_shot_oob_{tf}_{bk}_exam.json"
                cmd = [
                    PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                    "--mode", "zero_shot_oob",
                    "--frozen-manifest", str(man),
                    "--mt4-sqlite", MT4_SQLITE,
                    "--mt4-symbols", "XAUUSD,OILUSD",
                    "--eval-start-date", "2021-01-01",
                    "--eval-end-date", "2024-12-31",
                    "--allow-h1-warmup",
                    "--warmup-bars", "600",
                    "--allow-pre2025-train",
                    "--data-cutoff", DATA_CUTOFF,
                    "--out-dir", str(od),
                ]
                _run_serial(cmd, f"Exam3A Dom25->MT4 {tf} {bar} {bk}", exp, force=args.force)

    # 3B. Cross-Market Channel B: MT4 Frozen Seeds -> Domestic `Dom_ExGoldOil_25 (2016-2024)` & `SHFE.au+ag (2016-2020)`
    mt4_seeds = [
        ("MT4_240m_sym_1_1_hgb", "240m", "hgb", MT4_STAGE1_MAIN / "240m" / "sym_1_1" / "hgb" / "step_a_240m_sym_1_1_hgb_manifest.json"),
        ("MT4_60m_clean_15_075_hgb", "60m", "hgb", MT4_STAGE1_MAIN / "60m" / "clean_15_075" / "hgb" / "step_a_60m_clean_15_075_hgb_manifest.json"),
    ]
    for seed_name, tf, bk, man in mt4_seeds:
        if not man.is_file():
            raise FileNotFoundError(f"Missing frozen MT4 seed manifest: {man}")
        # Target (i): Domestic Dom_ExGoldOil_25 (2016-2024)
        od1 = GAUNTLET_ROOT / "3b_mt4_to_dom25" / seed_name
        exp1 = od1 / f"zero_shot_oob_{tf}_{bk}_exam.json"
        cmd1 = [
            PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
            "--mode", "zero_shot_oob",
            "--frozen-manifest", str(man),
            "--tq-archive-dir", ARCHIVE_DIR,
            "--archive-source", "session_bars",
            "--eval-preset", "core_ex_gold_oil_25",
            "--train-start-year", "2016",
            "--train-end-year", "2024",
            "--allow-pre2025-train",
            "--warmup-bars", "600",
            "--data-cutoff", DATA_CUTOFF,
            "--out-dir", str(od1),
        ]
        _run_serial(cmd1, f"Exam3B {seed_name}->Dom25(2016-2024)", exp1, force=args.force)

        # Target (ii): Domestic SHFE.au + SHFE.ag (2016-2020 strictly non-overlapping with MT4 2021-2024)
        od2 = GAUNTLET_ROOT / "3b_mt4_to_dom_au_ag_2016_2020" / seed_name
        exp2 = od2 / f"zero_shot_oob_{tf}_{bk}_exam.json"
        cmd2 = [
            PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
            "--mode", "zero_shot_oob",
            "--frozen-manifest", str(man),
            "--tq-archive-dir", ARCHIVE_DIR,
            "--archive-source", "session_bars",
            "--eval-preset", "gold_silver_2",
            "--train-start-year", "2016",
            "--train-end-year", "2020",
            "--eval-start-date", "2016-01-01",
            "--eval-end-date", "2020-12-31",
            "--allow-pre2025-train",
            "--warmup-bars", "600",
            "--data-cutoff", "2020-12-31 23:59:59",
            "--out-dir", str(od2),
        ]
        _run_serial(cmd2, f"Exam3B {seed_name}->SHFE.au+ag(2016-2020)", exp2, force=args.force)

    # 4. Specific Main-Contract Zero-Stitching Audit + Broad ETF T+1 Long-Only Probe on Top Core_28 candidates
    if not args.skip_contracts:
        top_cands = _select_top_core28_candidates()
        print("Selected Top Core_28 candidates for Exam 4 (Contract Audit + ETF T+1 Probe):", flush=True)
        for tf, bar, bk, man, rep, exp1 in top_cands:
            print(f"  - {tf} / {bar} / {bk} (cluster_exp_1t={exp1:+.4f})", flush=True)
        for tf, bar, bk, man, rep, _ in top_cands:
            od_ca = GAUNTLET_ROOT / "4a_contract_audit" / f"{tf}_{bar}_{bk}"
            exp_ca = od_ca / f"contract_audit_{tf}_{bar}_{bk}.json"
            cmd_ca = [
                PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                "--mode", "contract_audit",
                "--frozen-manifest", str(man),
                "--tq-archive-dir", ARCHIVE_DIR,
                "--index-ref-report", str(rep),
                "--eval-start-date", "2016-01-01",
                "--eval-end-date", "2024-12-31",
                "--data-cutoff", DATA_CUTOFF,
                "--out-dir", str(od_ca),
            ]
            _run_serial(cmd_ca, f"Exam4A ContractAudit {tf} {bar} {bk}", exp_ca, force=args.force)

            od_etf = GAUNTLET_ROOT / "4b_etf_t1_probe" / f"{tf}_{bar}_{bk}"
            exp_etf = od_etf / f"etf_t1_probe_{tf}_{bar}_{bk}.json"
            cmd_etf = [
                PYTHON_BIN, "-m", "quant_lib.self_learner.pipeline",
                "--mode", "etf_t1_probe",
                "--frozen-manifest", str(man),
                "--tq-archive-dir", ARCHIVE_DIR,
                "--eval-start-date", "2018-01-01",
                "--eval-end-date", "2024-12-31",
                "--data-cutoff", DATA_CUTOFF,
                "--out-dir", str(od_etf),
            ]
            _run_serial(cmd_etf, f"Exam4B ETF_T1 {tf} {bar} {bk}", exp_etf, force=args.force)

    print(f"ALL GAUNTLET EXAMS COMPLETE in {time.perf_counter() - t_all:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
