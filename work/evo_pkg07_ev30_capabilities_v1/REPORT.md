# Container 4B / Package 07 — `EV30` Account Action & Risk Capability Matrix (`Pure G0`)

- **Work Order:** `LC5-EVO-D1.2 / D-88 CP-4 / Container 4B / Package 07 (EV30 Pure G0)`
- **Adapter Version:** `%s` | **Gate:** `G0` (`CALIBRATION_NOT_RUN` / `NO_STRATEGY_EVALUATION` / `NEXT_NONE`)
- **Pure G0 Ledger Immutability:** `runs/evolution_ledger.jsonl` = `335` lines, `232902` B, SHA-256 `b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31` (`byte_identical=True`)
- **Historical Footnote Retained:** `DCE.p` `INC-E01-S2-01` (`new_post_2023_exposure = 0`)

## 1. Six Independent Capability Stamps (`D1.2 §7.1 & EV30` L414-443)

| # | Capability Stamp | Status | Independent Pass | Mother Pool / Scope | Legacy Mode Disposition |
|---:|---|---|:---:|---|---|
| 1 | `LEGACY_COMPAT` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | A2_SB1_MainTF (D10 < 1704067200) | `EXPLICIT_BLOCKED_NEVER_ZERO_EFFECT` |
| 2 | `INITIAL_SIZE` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | D10 (< 1704067200) + Synthetic D1.2 §9.3 L704 & §8.2 T10 | `BLOCKED_LEGACY_RESTRICTION_INITIAL_SIZE` |
| 3 | `REOPEN_SAME_WAVE` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | D10 (< 1704067200) causal wave stream + Synthetic T10/T11/T12/L704 | `BLOCKED_LEGACY_RESTRICTION_REOPEN_SAME_WAVE` |
| 4 | `ADD_PROTECTED` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | Synthetic X05 dual-leg protected add & next-open gap overshoot stress | `BLOCKED_LEGACY_RESTRICTION_ADD_PROTECTED` |
| 5 | `PARTIAL_AND_SPLIT_SLEEVE` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | Synthetic T13 & G-NEW-02 (separately gated PARTIAL_TRIM and SPLIT_SLEEVE) | `PARTIAL=BLOCKED_LEGACY_RESTRICTION_PARTIAL_TRIM, SPLIT_SLEEVE=BLOCKED_LEGACY_RESTRICTION_SPLIT_SLEEVE` |
| 6 | `PRIORITY` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | Synthetic T14 & X05 multi-symbol contention queue | `BLOCKED_LEGACY_RESTRICTION_PRIORITY` |

- Certified stamps: `6 / 6` (`all_6_stamps_certified = True`). Policy: `EACH_STAMP_CERTIFIED_INDEPENDENTLY_ZERO_CROSS_UNLOCK`.

## 2. `LEGACY_COMPAT` 100% Parity vs `EV03` (`D10 < 1704067200`, `A2_SB1_MainTF`)

| Parity Dimension | EV03 Ground Truth | EV30 `LEGACY_COMPAT` | Mismatches | Status |
|---|---:|---:|---:|:---:|
| Total Signals | 28963 | 28963 | 0 | `True` |
| Executed Trades | 6425 | 6425 | 0 | `True` |
| Trading Days Compared | 1906 | 1906 | 0 (max diff `0` CNY) | `True` |
| Reject-Reason Categories | 9 | 9 | 0 | `True` |
| End Equity (CNY) | `1112908.8120` | `1112908.8120` | residual `0.0000` | `True` |

### `ADV-RT-EV03-01` & `ADV-RT-EV03-02` Real `< 1704067200` `D10` Audit

- EV03 `sl_gap_overshoot` total (`311` trades) splits cleanly into `28` `sl_open_exact` (`0` overshoot ticks) + `283` strictly positive `sl_gap_overshoot` (`exact_28_plus_283_eq_311 = True`).
- Exit-side adverse limit-lock deferrals triggered on real `< 1704067200` legacy fills (`ADV-RT-EV03-02`): `0`.

## 3. Frozen `PortfolioRiskConfig` & `LEGACY_COMPAT` vs `EV30_UNIFIED` Diff

- Static readonly source: `quant_lib/self_learner/portfolio_sim.py` (SHA-256 `eb830f0e32da3ca47b43762373f73c00fc3693cd90cf5516be88b05028e55153`, `110318` B; `0` runtime imports/opens).
- Constants: `initial_equity = 1000000.00` CNY, fixed `R_ref = 5000.00` CNY, `min_allocatable_unit = 0.25u`, pair `1.0u` / sector `2.0u` / unprotected `5.0u` / gross `8.0u`, 3-tier active protection `< 0.08R -> 1.0`, `>= 0.08R -> 0.50`, `>= 1.00R -> 0.35`.
- `LEGACY_COMPAT` (`6425` fills, end equity `1112908.8120` CNY) vs `EV30_UNIFIED_PORTFOLIO_1R` (`5039` fills, end equity `1313279.1168` CNY, delta `200370.3048` CNY, conservation residual `0.0000` CNY, `cap_invariants_all_held = True`).
- Peak live exposures in `EV30_UNIFIED`: unprotected `5.00u <= 5.0u`, gross `5.500u <= 8.0u`; committed `5037.0000u`, actual integer risk `4334.16509360u`, non-refundable rounding slack `702.83490640u`.

## 4. Causal Online Wave Map (`D10 < 1704067200`)

- Signals mapped: `28963` -> `15915` causal online waves (`15915` primary, `13048` non-primary) vs `5536` offline post-hoc merged groups (`3287` post-hoc groups merge multiple causal waves -> strictly forbidden online).
- Causal prefix invariance at `split_ts = 1609459200`: `14366` prefix events checked, `0` mismatches (`prefix_invariant = True`).

## 5. Mandatory Synthetic Counterexamples (`D1.2 §8.2 & §9.3 L704`)

- Suite result: `10 / 10 PASS` (`all_passed = True`), fingerprint `19c3f566572858b2030f348d73eedb47c486050061090dd4b5e69ee8320f150d`.
- `D1.2 §9.3 L704` exact check: `Full = 9` lots, `Half = 4` lots, `stop@90 loss = 420.0` (`rem = 500.00`, `reentry = 9` lots, `episode = 2235.0`), `gap@89 loss = 460.0` (`rem = 500.00`, `reentry = 9` lots, `episode = 2195.0`), `Full + trim-half -> cum_deployed = 1.0 -> reopen = REJ_WAVE_BUDGET_EXHAUSTED`.

| Counterexample ID | D1.2 Reference | Passed | Fingerprint (SHA-256[:16]) |
|---|---|:---:|---|
| `T10` | §8.2 L585 | `True` | `e719145064463f27` |
| `T11` | §8.2 L586 | `True` | `6e2e0c8f8a2da226` |
| `T12` | §8.2 L587 | `True` | `c7c94c06be9a85a9` |
| `T13` | §8.2 L588 | `True` | `237b22eb48a70d2b` |
| `T14` | §8.2 L589 | `True` | `da40a49f76a271db` |
| `G-NEW-02` | §8.2 L598 & §9.3 L700 | `True` | `c510f2da1f91e086` |
| `X05` | §8.2 L606 | `True` | `da5c422bca69561f` |
| `CE_L704_ARITH` | §9.3 L704 | `True` | `eee8e0efef9ee142` |
| `CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP` | EV30 L429 & L436 | `True` | `1f2eef5502b31abc` |
| `CE_ADV_EV30_01_AND_RT_EV03_01_04_AND_LEGACY_BLOCKED` | §3.3.5, EV30 L427-443, ADV-EV30-01, ADV-RT-EV03-01..04 | `True` | `4cbbeaf01e7b9bab` |

## 6. Isolation, Trace Reconciliation & Budget Accounting

- **Hard Cutoff:** `max_close_ts_shanghai = 1703862000 < 1704067200`, `post_2023_rows = 0`, `non_d10_rows = 0`.
- **Audit Trace (`ADV-RT-EV16-01` & `ADV-RT-PKG03-02`):** `parent (83) + worker (1146) = 1229 == trace_total_events (1229)` (`0` self-open delta), `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`.
- **AST & Core V1:** `25` Python files checked (`0` violations); `e08_backtest/core_v1/FROZEN.sha256` = `11/11`; dual-run determinism `seq_final_1 == seq_final_2`: `True`.
- **Budget (`M` tier `240.0 min / 16.0 core-h`):** Builder wall `16.4167 / 120.0 min` target (`0.3929 min` measured execution), CPU `0.006183 / 8.0 core-h` target, peak RSS `416.09 MiB`, `within_all_caps = True`.
