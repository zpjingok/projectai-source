# Changelog — `work/evo_u20_mother_baseline_v1/` (`CP-3 / 3A / U20`)

- Copied certified `core_v2.0.0` from `work/evo_ev02_core_v2_isolation_v1/src/core_v2/` into `src/core_v2/` and immediately applied CP-2 advisories:
  - `ADV-CP2-GEM-01`: `src/core_v2/data.py` sets `REPO_ROOT = HERE.parents[min(3, len(HERE.parents) - 1)]`.
  - `ADV-RT-EV02-02`: `src/core_v2/guards.py` verifies intermediate parent directories contain zero escaping symlinks.
  - `ADV-RT-EV02-04`: `src/core_v2/features.py` removes `1e-6` dead-zone (`1.200001` -> strict `1.2 < dist_m20 <= 1.75`) and 3-decimal rounding on tight feature bounds.
  - `ADV-CP2-GEM-02`: `src/verify_u20.py` explicitly asserts `str(item["status"]).startswith("BLOCKED_")` on every entry of every `blocked_*` list.
- Implemented `P0 -> P1 (N = 2,000) -> P2 (B = 20,000)` three-stage lock, physically blinded train-Y mirror Parquet, warm-started damped Newton-IRLS L2 logistic & 4-state multinomial softmax (`< 1e-10` vs `sklearn(newton-cg)`), coherent synthetic OHLC path generator for `G2`, isolated read-only `score_p2_u20.py`, and 18-case offline tamper harness.
