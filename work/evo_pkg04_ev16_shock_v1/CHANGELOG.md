# Changelog (`work/evo_pkg04_ev16_shock_v1/`)

Per `ADV-RT-U20-05`, all upfront hardenings and any post-P0/P1 code modifications are logged chronologically.

## Upfront Hardenings (Before First Data Read)

- **H-01 (`core_v2/guards.py`)**: Copied `pkg03` hardened `core_v2` (`ADV-CP2-GEM-01`, `ADV-RT-U20-02/03`) and updated `SANDBOX_REL_DEFAULT = 'work/evo_pkg04_ev16_shock_v1'`.
- **H-02 (`ADV-RT-PKG03-02` in `verify_ev16.py`)**: Exact `tr['total_events'] == int(exp['trace_total_events'])` assertion (`TRACE_TOTAL_EVENTS_MISMATCH`) + dedicated tamper case deleting 5 trailing benign trace lines.
- **H-03 (`ADV-RT-PKG03-03` in `ev16_p1_engine.py` / `run_p0_ev16.py`)**: `>= 64` bisection rounds per iteration + `128`-round confirmation for `P1_delta` & `P1_2delta` gamma calibration.
- **H-04 (`ADV-CP2-GEM-02` in `verify_ev16.py`)**: Recursive `status.startswith('BLOCKED_')` assertion across every `blocked_*` list in `PROTOCOL.json`, `INPUT_MANIFEST.json`, and `p0_blind_precheck.json`.
- **H-05 (`protected_snapshot.py`)**: Added full `work/evo_pkg03_ev10_11_12_v1/**` tree alongside `U20`, `core_v1`, and `AGENTS.md` to `PROTECTED_BEFORE.json` / `PROTECTED_AFTER.json`.

## Post-P2 Formatting Fixes (`ADV-RT-U20-05`)

- **C-01 (`src/render_report.py` L104)**: Escaped literal `%` (`1%` -> `1%%`) inside `render_all()` format string before packaging `EV16_REVIEW.zip`. Zero impact on any P0/P1/P2 computation, forecasts, scores, decompositions, or ledger rows.
