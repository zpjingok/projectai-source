# E01 Step 1 Independent Replay & Verification Instructions (for Gemini)

This portable review bundle (`E01_STEP1_REVIEW.zip`) contains **ZERO real OHLC/subbar data, ZERO Parquet/NPZ files, ZERO `I_*/M_*` payloads, ZERO personal absolute paths, and ZERO symlinks**.

All code verification, unit tests, `OBS-01` rational boundary checks, `OBS-02` cross-arch tolerance checks, 5-sentinel pre-load guards, and 6 tamper attacks run using **pure Python >= 3.9 standard library ONLY**.

## Verification Tier Honesty Notice
- In a **cloud session without local D-domain files**: running the commands below constitutes **`CODE_AND_SYNTHETIC_FULL_REPLAY`** for `e01_contracts.py` / `e01_verify.py` / unit tests / tamper tests, and **`REAL_METADATA_ARTIFACT_ONLY`** for the local `source_manifest.json` / `data_access_log.jsonl` footer inventory (do NOT inflate to real-data `FULL_REPLAY` without local read-only verification).

## Clean Replay Commands (Inside Extracted Copy — Never Overwrites Original)

```bash
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1

# 1. Run pure-stdlib unit tests (whitelist, dual-maturity cutoff, zero-I/M NPZ header, prewarm mask, OBS-01, OBS-02, 0t trap)
PYTHONPATH=src python3 -B -m unittest discover -s tests -v

# 2. Run independent Step 1 bundle verifier (manifest SHA-256, zero raw data, zero payload access log, OBS-01/02 recompute)
PYTHONPATH=src python3 -B src/e01_verify.py verify --bundle-dir .

# 3. Run 6 isolated tamper attacks (all 6 must return non-zero exit code)
PYTHONPATH=src python3 -B src/e01_verify.py tamper-test --bundle-dir . --tmp-dir ../e01_tamper_tmp

# 4. Re-render REPORT.md into a fresh file and verify exact match with packaged REPORT.md
PYTHONPATH=src python3 -B -c "from pathlib import Path; from render_step1_report import render_step1_report; p = render_step1_report(Path('.'), Path('../rebuilt_REPORT.md')); assert p.read_text() == Path('REPORT.md').read_text(); print('REPORT_EXACT_MATCH: True')"
```
