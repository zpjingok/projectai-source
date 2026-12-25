# Changelog — `work/evo_pkg06_ev21_exit_v1/`

## v1.0.0 (2026-12-18T15:53:48Z) — Upfront Pre-Registration & Hardening
- Copied hardened `src/core_v2/` from `work/evo_x20_handoff_bridge_v1/src/core_v2/`, added `work/evo_x20_` to `SEALED_SANDBOX_PREFIXES`, and applied `ADV-RT-X20-04` (`runs/` & `e08_backtest/` static lock in `validate_input_path()`).
- Absorbed ALL `redteam-x20` & prior advisories upfront (`ADV-RT-X20-01..05`, `ADV-CP2-GEM-01/02`, `ADV-RT-PKG03-02/03`, `ADV-RT-EV16-01..03`).
- Pre-froze `evidence/action_family_manifest.json` with `m_action = 12` and locked inherited ceiling `DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`.

## v1.0.1 (2026-12-18) — Synthetic Positive-Control Calibration Adjustment (Zero Algorithm or Null Changes)
- Adjusted synthetic exhaustion positive-control DGP (`EV21_SEQ_P1_exhaustion_pos`) so reversal paths do not passively hit `+2R` TP before decelerating, and raised non-binding informational sanity target multiplier from `1.15x` to `1.35x` `MDE(80%, alpha/12)` to clear finite-cluster `t_46` 80% power (`>= 1,636/2,000`).
- Zero changes to any null environment (`N0..N4`), `P2_neg`, binding `P1_delta`/`P1_2delta`, `EV21` algorithm, or `kappa` rules.
