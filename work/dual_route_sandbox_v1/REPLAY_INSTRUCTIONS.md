# E00 Independent Replay & Verification Instructions (for Gemini)

This portable review bundle (`E00_REVIEW.zip`) contains **pure Python (>= 3.9) standard-library-only** synthetic engineering code, unit tests, raw synthetic inputs, and row-level evidence for **LC5-RC2 E00 / WO-00 Rev.2**.

- **Zero third-party dependencies required** (runs cleanly with system `python3 -B` or `.venv/bin/python -B`).
- **Zero real market data, zero network, zero GPU, zero production module imports, zero personal absolute paths.**
- **Maximum verdict claimed**: `INTERFACE_PASS` / `CALIBRATION_NOT_RUN` / `PENDING_INDEPENDENT_REVIEW`.

## Clean Replay Steps (Never Overwrites Extracted Original Bundle)

Assume you extracted `E00_REVIEW.zip` into a clean directory `e00_extracted/` (do NOT write into `e00_extracted/`):

```bash
cd e00_extracted
mkdir -p ../e00_replay_out ../e00_tmp
export PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$(pwd)/../e00_tmp"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1

# 1. Run full unit tests & all 14 fixtures (zero third-party deps)
PYTHONPATH=src python3 -B -m unittest discover -s tests -v

# 2. Independently verify the extracted original bundle (manifest, sanitization, row-level proofs, math)
PYTHONPATH=src python3 -B src/verify.py --bundle-dir .

# 3. Rebuild ALL 14 fixtures, 40 smoke drills, tamper tests, and REPORT.md into a fresh output directory & diff against original
PYTHONPATH=src python3 -B src/cli.py run-all --source-dir . --out-dir ../e00_replay_out
PYTHONPATH=src python3 -B src/cli.py compare-replay --orig-dir . --replay-dir ../e00_replay_out

# 4. Run 7 tamper negative tests on isolated temp copies (every attack MUST return non-zero exit code)
PYTHONPATH=src python3 -B src/cli.py tamper-test --bundle-dir . --tmp-dir ../e00_tmp
```

## Non-Deterministic Field Exclusions for Replay Comparison

Declared in `PROTOCOL.json` (`replay_nondeterministic_exclude_fields`):
timestamps (`*_utc`), wall/CPU timings (`*_seconds`, `elapsed_ms`), peak RSS (`peak_rss_bytes`), and host/Python platform strings. All deterministic hashes, fixtures, fold proofs, 40 smoke drill metrics, donor traces, action fork checks, and Wilson math outputs must match identically (`exact_replay_match: true`, float64 tolerance `<= 1e-12`).
