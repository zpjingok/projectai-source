# Run 189 Pre-Registered Experiment Plan: 3-Branch S-Curve Head-to-Head Ablation Backtest (`Design_2025_2026` ONLY)

## 1. Hard Boundaries & Data Lock
- **Run ID**: `Run 189` (`2026-11-23_189_scurve_3branch_ablation_ag_explore`; `Run 188` was already assigned in `RUN_REGISTRY.md` to `unified_exhaust_fsm_exit_r1`).
- **Data Lock (Zero Exceptions)**:
  - `DESIGN_START = "2025-01-01T00:00:00+08:00"`
  - `DATA_CUTOFF  = "2026-11-20T02:00:00+08:00"` (exact parity with `Run 172 / Run 173`)
  - `SPLIT_2026   = "2026-01-01T00:00:00+08:00"` (`H1_2025` vs `H2_2026` cross-year consistency)
  - `Val_Pre2025` (2016–2024) and `MT4` strictly locked: **`Val_Look = 0`, `MT4_Look = 0`**.
- **Universe & Timeframes**:
  - All 15 domestic futures (`r172.UNIVERSE_15`: `IM, OI, SA, SH, jm, lh, p, lc, sc, ao, br, ni, ru, sn, sp`)
  - All 9 native timeframes: `ALL_TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")`
  - Grouped into `Focus_5m_120m = ("5m", "10m", "15m", "30m", "60m", "120m")` and `Macro_240m_2d = ("240m", "1d", "2d")`.
  - Strict `2d` bar close alignment via `r172._strict_close_ts`.
- **Scales**:
  - **`10-20-35`** and **`5-10-20`** ONLY, each kept in strictly separate atomic ledgers (never pooled).
  - **`20-35-60` EXCLUDED** per ZPJ confirmation.
- **Read-Only Immutability**:
  - Zero edits to prior runs (`Run 171..188`), `e08_backtest/runs/ma_v4_7_rounded_turn_branch_package/`, or `live_monitor/`.
  - Never import sealed `Run 178`.
  - Assert `ma_three_line_s_relay_v3.py` SHA256 == `bb57230f1e060ca82c3e965698a04b767acebe44e04dc251d353ad9acd5a76cc`.

## 2. Research Question & Exact 20 Competitors
Compare the 3 parallel S-curve MA recognition branches (with lookahead defects fixed in read-only causal wrappers), a minimal control stripping 60+ blind-review patches, and deployed incubator anchors:
- **`10-20-35` Ledger (10 Atomic Models)**:
  1. `R187_B3_10`, `R187_B4_10`: Branch B full (`Run 187 AP1`, `B3_All12_AP` & `B4_Main_AP`)
  2. `R183_B3_10`, `R183_B4_10`: Branch B minimal control (`Run 183`, stripping `Run 185~187`'s 60+ rescue/macro/anti-parallel patches)
  3. `R185b_b5_10`, `R185b_b6_10`: Branch A causal-fixed (`Run 185b` `evaluate_stunning_fms_turn_confirm`, strictly first-hit per `(t0, side)` wave — eliminating `scan_series_stunning_relay`'s 35.3% lookahead overwrites)
  4. `V47_Both_OK_10`, `V47_NoBgTMA_OK_10`: Branch C causal-fixed (`V4.7` in `strategy_branch="both"` and `--ignore-bg-ma --tma-mid-smooth` modes, with ascending `trigger_j_idx` first-hit dedup replacing lines 1245–1261 grade-DESC lookahead)
  5. `F3_Clean_10`, `F4v2_Clean_10`: Deployed incubator anchors (`Run 173`)
- **`5-10-20` Ledger (10 Atomic Models)**:
  - Symmetric 10 models on `(5, 10, 20)`: `R187_B3_5`, `R187_B4_5`, `R183_B3_5`, `R183_B4_5`, `R185b_b5_5`, `R185b_b6_5`, `V47_Both_OK_5`, `V47_NoBgTMA_OK_5`, `F3_Clean_5`, `F4v2_Clean_5`.

## 3. Pre-Registered Predictions
1. **Patch Ablation (`R187 AP1` vs `R183` minimal control)**: If `Run 185~187`'s 60+ local/macro/anti-parallel patches overfitted blind-review aesthetics, `R183` will match or outperform `R187` on `2 tick` `AvgR`, `DD`, and `H1_2025 / H2_2026` consistency; if the patches captured genuine edge, `R187` will beat `R183` across both years without losing sample usability.
2. **Branch C (`V4.7`)**: Signal frequency will be ultra-low (~50–150 signals across all 9 TFs); test whether extreme selectivity yields higher `AvgR` and positive `ΔAvgR_2t` or suffers `n < 30` per-TF sparsity and overlap with `F3_Clean / R187`.
3. **`5-10-20` vs `10-20-35`**: Based on Run 173 (`F3_5_10_20_Clean` negative on `Focus`), `5-10-20` is expected to suffer stronger friction drag on `5m~15m` and possibly work better on `30m~2d`; per-native-TF reporting isolates whether any branch unlocks `5-10-20`.

## 4. Acceptance, Elimination & Accounting Table
- **Primary Accounting (`IndepTF`, D-72 Stage 2)**:
  - Per-model × per-native-TF independent accounts: `1,000,000 RMB` notional, `1R = 5,000 RMB (0.5%)`, per-symbol un-BE `K = 1` (`r172._k1_filter_single_tf`), aggregated separately for each of the 9 TFs + `Focus_5m_120m` sum + `Macro_240m_2d` sum.
- **Auxiliary Accounting (`SharedK1`)**:
  - Cross-TF `SharedK1` with larger-TF priority (`2d > 1d > 240m > 120m > 60m > 30m > 15m > 10m > 5m`), same-close-timestamp cross-TF dedup, un-BE `K = 1` with `FreeBE` independent exit unlock, on `Focus_5m_120m` and `Macro_240m_2d`.
- **Unified Stop, Gates, Exits, Costs & Baseline**:
  - Stop: `r172.compute_unified_stop(h, l, c, t_pk, j, side, tick)` (`extreme(t_pk..j) ± 1 tick`, `risk >= 2*tick`).
  - Gate: Primary `U_Gate2` (`stop_ticks >= 8.0`); diagnostic slice `NonCR_UGate2` (`river_ma60_120 != CounterRiver`).
  - Exits: Primary D-72 no-48-bar `Wait3R_No48` & `StepBE_No48`; Run 173 parity `Wait3R` & `StepBE`; entry timing diagnostic `H3_WithSL`.
  - Dual Costs: `D-57` real cost + harsh `2 tick`.
  - Baseline: 20-seed matched `(sym, tf, side, risk)` same-gate RS + cluster-robust SE by `(sym, ISO-year-week)` (`ΔAvgR_2t`, `z_2t`, `beat_rs_seeds/20`).
  - Diagnostics: `D-70` three-bucket attribution, `Eq15%DD` annualized, `PF`, `R/100 bars`, 15-symbol breadth, pairwise `±2` bar overlap & unique-signal incremental P&L vs `F3_Clean ∪ F4v2_Clean`.
- **Elimination Criteria (on `Focus_5m_120m U_Gate2` under `Wait3R_No48` & `StepBE_No48`)**:
  - Eliminate from standalone consolidation if:
    1. `2t` net R `<= 0` or `ΔAvgR_2t <= 0` vs 20-seed RS on both `Wait3R_No48` and `StepBE_No48`; OR
    2. Both `H1_2025` and `H2_2026` have negative `2t AvgR`, or severe sign flip leaving negative full-period `2t` net R; OR
    3. `> 75%` signal overlap (`±2` bars) with deployed `F3_Clean ∪ F4v2_Clean` AND unique (non-overlapping) signals have negative `2t` net R.
- **Consolidation Action Deferred**: Do NOT consolidate code or modify `live_monitor/` in Run 189; present results to ZPJ first.
