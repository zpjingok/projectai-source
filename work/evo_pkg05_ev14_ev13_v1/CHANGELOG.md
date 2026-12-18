# Changelog (`work/evo_pkg05_ev14_ev13_v1/`)

Per `ADV-RT-U20-05`, all upfront hardenings and any post-P0/P1 code modifications are logged chronologically.

## Upfront Hardenings (Before First Data Read)

- **H-01 (`core_v2/guards.py`)**: copied `pkg04` hardened `core_v2`; `SANDBOX_REL_DEFAULT = 'work/evo_pkg05_ev14_ev13_v1'`; generalized sealed-sandbox lock (`SEALED_SANDBOX_PREFIXES`: `e01_/e02_/e03_/evo_ev00..03/evo_u20_/evo_pkg03_/evo_pkg04_`) unless a file is explicitly registered read-only.
- **H-02 (`ADV-RT-PKG03-02`, `verify_pkg05.py`)**: exact `trace_total_events` equality + PROTOCOL vs evidence cross-checks + `max_close_ts < 1704067200`.
- **H-03 (`ADV-RT-PKG03-03`)**: P0 bisection `>= 64` rounds/iter + `128`-round confirmation.
- **H-04 (`ADV-CP2-GEM-02`)**: recursive `BLOCKED_` prefix assertion on every `blocked_*` list.
- **H-05 (`ADV-RT-EV16-01`)**: every stage captures `audit_summary` BEFORE `dump_trace_jsonl`; verifier enforces `sum(stage.total_logged_events) == trace lines`.
- **H-06 (`ADV-RT-EV16-02`)**: CP-3 partial Holm snapshots moved under `family_manifest.historical_partial_snapshots`.
- **H-07 (`ADV-RT-EV16-03`)**: REPORT labels bootstrap vs analytic cluster SE.
- **H-08 (`protected_snapshot.py`)**: protected set = core_v1 + AGENTS.md + knowledge/** + handoff/** + all sealed sandboxes.
