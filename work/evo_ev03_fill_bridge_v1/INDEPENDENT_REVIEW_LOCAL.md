# Independent Local RedTeam Review — `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`

```text
Work Order             = LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0
Sandbox Audited        = work/evo_ev03_fill_bridge_v1/
Auditor Role           = redteam-ev03 (fresh zero-history-sharing blank-context independent local auditor)
Audit Window (UTC)     = 2026-12-18T03:58:51Z .. 2026-12-18T04:07:30Z (8.65 min wall; ~0.0020 measured CPU core-h)
Prior-Seal File        = work/evo_ev03_fill_bridge_v1/REDTEAM_PRIOR_SEAL.json
Prior-Seal Created UTC = 2026-12-18T04:00:38Z (16,822 B; SHA-256: de7193806fe286f551590641eb7b356fe0cb29f95be478f3e939afbe45f98929)
Contract Anchors       = EVOLUTION_ADDENDUM_D1_2.md @ ac93aefb6fe14dd1941b3144b2221b010fc1f209 (0c0c795b5e48cf7b0d3c292121a1377b53c28cf8bb2e5ecd9c920c9414199815, 156,708 B)
                         BLUEPRINT_RC2_1.md (8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd, 136,009 B)
Local RedTeam Verdict  = PASS_LOCAL_REDTEAM (0 blocking defects; 5 non-blocking advisories ADV-RT-EV03-01..05)
Scope & Ceiling        = FILL_BRIDGE_G0_ENGINEERING_LOCAL_REDTEAM_ONLY / NO_STRATEGY_EVALUATION / CALIBRATION_NOT_RUN / NEXT_NONE
```

---

## 1. Independence & Prior-Seal Attestation

- **Zero Builder Contamination**: No Builder conversation logs or transcripts were read. Superseded pre-order draft directories (`work/evo_ev02_02a_core_v2_v1/`, `work/evo_ev03_02b_fill_bridge_v1/`) were never read, listed, or touched. Legacy `e08_backtest/core_v1/tests/test_core_v1.py` was never executed.
- **Strict Prior-Seal Ordering**: `work/evo_ev03_fill_bridge_v1/REDTEAM_PRIOR_SEAL.json` was written at `2026-12-18T04:00:38Z` using ONLY the frozen contract specifications (`EVOLUTION_ADDENDUM_D1_2.md @ ac93aefb` and `BLUEPRINT_RC2_1.md`), strictly BEFORE listing, reading, statting, or unpacking ANY file in `work/evo_ev03_fill_bridge_v1/`.
- **Zero Sandbox Mutation**: No Builder files were modified; ONLY `REDTEAM_PRIOR_SEAL.json` and `INDEPENDENT_REVIEW_LOCAL.md` were created. No `git commit` or `git push` was run. All `/tmp/ev03_rt_*` clean-room replay directories were removed upon completion.

---

## 2. Evidence Verification Matrix (Explicit Evidence Tiers)

| # | Audit Gate | Evidence Tier | Independent Result | Status |
| ---: | :--- | :--- | :--- | :---: |
| 1 | Outer Hashes, Zip Safety & Manifest Match | `REPLAYED` | `EV03_REVIEW.zip` = `431,023 B` (`0.4111 MB < 5 MB`, SHA-256 `fd4bde637cdf182ba842de5820be194abdf83ec50fb691684f7bc42ef1d69e41`); `41/41` `ARTIFACT_MANIFEST.json` entries (`6,945 B`, `6547e348...`) match zip AND disk `100%` (`0` errors); `EV03_SUMMARY.md` (`3,672 B`, `31d0b9a8...`); `0` forbidden extensions, `0` symlinks, `0` `..`/abs traversals, `0` `/Users/` or `/home/` leaks; `d_only_local/fills_diff.parquet` gitignored (`.gitignore:73`) & excluded from zip | **PASS** |
| 2 | Double Clean-Room Replay (`/tmp/ev03_rt_r1` & `r2`, Python `3.9.6` stdlib, `-B -W error::ResourceWarning`) | `REPLAYED` | Both `r1` & `r2`: `unittest` `11/11 OK` (`0.094s` / `0.073s`), `verify_ev03.py verify` `verified=true` (`0` errors, `41` manifest, `6425` trades, `3` overshoots, `1198` trace, `14` AST files), `tamper-test` `16/16 caught`, `render_report.py --check-only` `report_byte_exact=true`, full re-render `diff -u` = `0` diff lines | **PASS** |
| 3 | Independent `decimal.Decimal` Cash & Equity Conservation (NOT Builder verifier) | `REPLAYED` | Parsed all `6,425` trades in `evidence/account_ledger_sanitized.jsonl` (`1,241,596 B = 1.1841 MB < 1.5 MB`): `max_pnl_err = 0`, `max_cash_err = 0`, `start = 1,000,000.00`, `sum_gross = 784,100.0`, `sum_open_fee = 92,576.3688`, `sum_close_fee = 84,784.8192`, `sum_slip = 493,830.0`, `sum_net = 112,908.8120`, `end_equity = 1,112,908.8120`, cumulative residual = `0.0000 CNY < 1e-9 CNY`. Synthetic non-zero unrealized fixture (`realized = -2,322.0`, `unrealized_net = 10,570.8`, `end_cash = 997,608.80`, `open_mtm_gross = 10,640.0`, `end_equity = 1,008,248.80`): residual = `0.00 CNY`, `end_cash + mtm_gross - end_equity = 0.00 CNY` | **PASS** |
| 4 | Top-3 Worst Stop-Gap Overshoot Hand Recomputation | `REPLAYED` | Independently verified all 3 from raw `gap_bar` OHLC, `5m` sub-bar[0] open, `cost_table.json` mult/tick/fee (`1.2x`), and `1t` slip; cross-checked against ledger AND global ranking across all `283` strictly-positive overshoot fills in `fills_diff.parquet`: #1 `T006183` (`INE.sc2311`, `448` ticks, `44,800.0 CNY`, net `-50,548.00`), #2 `T005099` (`DCE.p2301`, `272` ticks, `21,760.0 CNY`, net `-25,944.00`), #3 `T000802` (`SHFE.ni1709`, `114` ticks, `7,980.0 CNY`, net `-11,950.40`). Exact `0` residual | **PASS** |
| 5 | Dual-Mode `0t / 1t / 2t` Friction Monotonicity & Divergence Attribution | `REPLAYED` | Mode 1 recomputed independently across all `6,425` ledger trades: `606,738.8120 (0t) > 112,908.8120 (1t) > -380,921.1880 (2t)` (`delta = -493,830.0000/tick`, `0` per-trade violations). Mode 2 full closed-loop (`6,803 / 6,425 / 5,817` trades): verified Paasche (`0t->1t`: `eq0_m1 - eq0_m2 = -55,432.6012`) & Laspeyres (`1t->2t`: `eq2_m2 - eq2_m1 = -90,098.8444`) path-divergence decomposition with exact `0.0000` residual (`5,398` & `5,304` diverged events itemized) | **PASS** |
| 6 | Local Gitignored `d_only_local/fills_diff.parquet` Audit (`./.venv/bin/python3`) | `REPLAYED` | `28,963` rows (`28,963` unique `event_uid`), `998,192 B`, SHA-256 `8945c388b85a75bde351561689f1d3a1197d669b6548a745926b33a96b6a0fd6` exact match vs `fills_diff_audit.json`; `max_signal_close_ts = 1703862000 < 1704067200`, `0` post-2023 rows, `0` non-D10 symbols (`10/10` D10); `6,425` accepted (`0` ledger mismatches, `0` non-int lots) + `22,538` rejected = `28,963`, `0` empty/unexplained reasons (`100.0%` coverage) | **PASS** |
| 7 | All 7 Extreme Invariants (Real `< 2024` D10 + Synthetic Twins) | `REPLAYED` | (a) Dual-mode monotonicity verified; (b) `CT = 2,509 / CO = 3,916` trades independently audited: max `CT` duration `66.00h` (Fri night -> Mon day), `0` `CT` crossing `15:15` boundary, `0` `CO` same daytime; `3RD` fee tags (`2,051` trades) & `DCE.lh` `ADV-02B-RT-02` max-fee sizing verified; (c) `283` strictly-positive stop-gap overshoots verified (see `ADV-RT-EV03-01` re `28` exact-open-at-SL trades); (d) `53` signal / `12` account dual-touch (`1` missing-5m ambig trade `T000546` `CZCE.OI701`, spread `5,820.0000 CNY` conservative vs optimistic); (e) `12,660` BE armed, `132` same-bar stop-tested, `1,424` account BE exits strictly `k -> k+1`; (f) `3,996` `REJ_SIZE_LT_1_LOT`, `1,665` exact 1-lot trades, `0` fractional lots; (g) `43` entry limit-lock rejections, `51` tail-bar boundary rejections, `68` roll/cutoff no-next-bar rejections, `82` account forced rollovers on old contract, `0` cross-contract stitching (see `ADV-RT-EV03-02` re exit-side limit-lock deferral scope) | **PASS** |
| 8 | `PROTOCOL.json` & `INPUT_MANIFEST.json` Upstream SHA-256 Chain & `reproduction_snapshot` | `REPLAYED` | Both fields present and identical in BOTH files; live on-disk SHA-256 verification of **`50/50`** upstream dependency files (`02a` incl. `9/9` `core_v2` sources, `01c`, `01b`, `01a_rev2`, `E01`, `core_v1` `11/11`, `AGENTS.md`, `cost_table.json`) = **`0` mismatches**; `ac93aefb6fe14dd1941b3144b2221b010fc1f209` commit verified | **PASS** |
| 9 | Audit Trace Reconciliation, Independent AST Scan, Frozen Repo & Legacy Bug Catalog | `REPLAYED` | `file_access_trace.jsonl`: `1,198` logged (`52` parent + `1,146` subprocess, `100%` distinct subprocess PIDs) + `2` collapsed runtime duplicates = `1,200` raw events; `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`; `test_core_v1.py` read ONLY as static bytes/text (`2` `static_audit_readonly` opens, NEVER executed/imported). Independent AST scan of `14/14` `.py` files = **`0` violations**. `FILL_BRIDGE_G0.json` catalogs `6` legacy bugs (`BUG-LEG-01..06`, `0` copied) & explicitly locks `7` uncertified actions. `e08_backtest/core_v1/FROZEN.sha256` = **`11/11 OK`**. `runs/evolution_ledger.jsonl` = **`319` lines** untouched | **PASS** |
| 10 | Dual Budget Accounting (`BUDGET.json` + RedTeam Audit Overhead) | `REPLAYED` | Formal `02b` Builder: `18.8667 / 35.0 min` wall (`<= 25.0` target, `<= 105.0` sub-cap), `0.010136 / 1.0 core-h` measured CPU (`0.6289 / 7.0 core-h` 2-core ceiling), peak RSS `403.02 MiB`. Formal Package `02` (`02a + 02b` Builder): `61.08 / 240.0 min` (`2.0360 / 16.0 core-h`). Ultra-conservative cumulative Package `02` (incl. `@9d260d72` sunk `87.85 min / 0.5202 core-h` + `02a` `42.2133 min` + `02b` Builder `18.8667 min` = `148.93 min` + `redteam-ev03` `8.65 min` = **`157.58 / 180.0 min`** local ceiling): **`22.42 min`** remaining local headroom before the `60.0 min` Cloud Gemini reserve (`<= 240.0 min` total M-tier cap) | **PASS** |
| 11 | Pre-Sealed Adversarial Counterexamples (`RT-EV03-CE-01..08`) vs Unpacked `src/` | `REPLAYED` | **`8/8 PASS`** directly executed against `/tmp/ev03_rt_r1/src/` under Python `3.9.6 -B -W error::ResourceWarning` (full table in §3) | **PASS** |
| 12 | Full `< 2024` `D10` `331`-Segment Raw Market Parquet Re-Execution | `ARTIFACT_ONLY` | Per G0 RedTeam scope, raw `market-data/` Parquets were not re-read from scratch; instead verified via `d_only_local/fills_diff.parquet`, `account_ledger_sanitized.jsonl`, `overshoot_top3_audit.json` embedded OHLC/`5m` slices, `file_access_trace.jsonl` (`663` whitelisted D10 Parquet opens, `0` locked opens), `ATTEMPT_LEDGER.jsonl` dual-run determinism (`seq_final_1 == seq_final_2`), and `cost_table.json` live parity | **SCOPED** |
| 13 | Downstream Scientific / Trading Performance (`V41`, `A31–A35`, `U20`, `OOT/Vault`) | `UNVERIFIED` | Out of scope for `02b / EV03 / FILL_BRIDGE_G0`; `CALIBRATION_NOT_RUN`, `NO_STRATEGY_EVALUATION`, `NEXT_NONE` | **OUT_OF_SCOPE** |

---

## 3. Pre-Sealed Adversarial Counterexample Results (`RT-EV03-CE-01..08`)

Executed directly against unpacked `/tmp/ev03_rt_r1/src/` with pure stdlib `/usr/bin/python3 -B -W error::ResourceWarning` (Python `3.9.6`):

| Counterexample ID | Adversarial Attack & Target Invariant | Observed Output | Verdict |
| :--- | :--- | :--- | :---: |
| `RT-EV03-CE-01` | 2 closed trades + 1 open long (`unrealized_net = 5,935.0 CNY != 0`) conservation + `0.01 CNY` equity drift + slippage double-count tamper | Clean residual `0.00 CNY` (`passed=True`); `0.01 CNY` drift caught (`passed=False`); double-count slip caught (`passed=False`) | **PASS** |
| `RT-EV03-CE-02` | Close-today (`平今`) vs close-overnight (`平昨`) & night-to-day / Fri-night-to-Mon-day boundary on `DCE.lh` (`59.4432` vs `39.6288 CNY/lot` at `1.2x`) | `same_day=True`, `day_to_night=new`, `night_to_day=same`, `fri_night_to_mon=same`; `4` lots fee `237.7728` vs `158.5152 CNY`, exact PnL delta match (edge probe on hypothetical 1-bar/day night-only series logged as `ADV-RT-EV03-03`) | **PASS** |
| `RT-EV03-CE-03` | `50`-tick stop-gap overshoot (`1000 -> sl 970 -> gap open 920`) + exact additive price mirror (`P' = 2000 - P`, `side = -1`, gap open `1080`) | Long exits `920.0`, Short exits `1080.0`, both `sl_gap_overshoot` (`50` ticks), realized net `-12,222.00` vs `-12,222.00 CNY`, mirror asymmetry = `0.00 CNY` | **PASS** |
| `RT-EV03-CE-04` | `5m` dual-touch 5-way test: (A) TP-first, (B) SL-first, (C) single ambiguous `5m` bar, (D) missing `5m`, (E) `5m` sub-bar gap through stop | (A) `RESOLVED_5M_TP_FIRST` `8060.0`; (B) `RESOLVED_5M_SL_FIRST` `7970.0`; (C) `AMBIGUOUS_SINGLE_5M_BAR` `cons=7970.0 / opt=8060.0` (`ambig=True`); (D) `MISSING_5M_SUBBARS` `cons=7970.0 / opt=8060.0` (`ambig=True`); (E) `RESOLVED_5M_SL_GAP_FIRST` `7950.0` | **PASS** |
| `RT-EV03-CE-05` | Bar-`k+1` protective stop causality (long + short mirror) + same-bar BE+SL retroactive-immunity trap + `1s` late parent `240m` bar | Long & short arm BE on bar `21`, effective bar `22`, survive bar `21` dip & bar `22`, exit bar `23` (`8001.0` / `7999.0`); short retro trap exits `sl_initial` `8030.0` on bar `21` (`be_same_bar_stop_tested=True`); `1s` late parent intercepted (`p_idx=0, late=True`) | **PASS** |
| `RT-EV03-CE-06` | `0.72`-lot risk ratio -> reject `< 1` lot; `1.85`-lot ratio -> integer floor `1` lot; partial-exit / split-sleeve blocked in `FILL_BRIDGE_G0.json` | `0.72 -> REJ_SIZE_LT_1_LOT (acc=0)`; `1.85 -> 1` integer lot; `PARTIAL_SCALE_OUT_MULTI_LEG` & `SPLIT_SLEEVE` explicitly locked | **PASS** |
| `RT-EV03-CE-07` | Forced rollover on old contract (`entry=1000`, `last_dom close=1010`, post-rollover bar `1060`, `+500 CNY` basis jump) | `exit_reason = forced_rollover_old_contract`, `exit_px = 1010.0`, `sig_1lot_gross = 100.0 CNY` (`+500 CNY` basis gap `100%` stripped) | **PASS** |
| `RT-EV03-CE-08` | Adversarial Mode 2 non-monotonic reversal (`2t` skips `-32,000 CNY` gap loss -> `eq(2t) = 1,000,000 > eq(1t) = 967,860.5568`) + exit-side limit-lock probe | Mode 1 strict `PASS`; Mode 2 detects reversal honestly (`end_equity_strictly_0t_gt_1t_gt_2t = False`), exact `0.0000` decomposition residual (`path_div = +32,219.4432`), `passed = True`; limit-lock exit probe logged as `ADV-RT-EV03-02` | **PASS** |

---

## 4. Non-Blocking Technical Advisories (For Downstream `EV30 / A31–A35 / V41` Hardening)

Zero blocking defects were found for `02b / EV03 / FILL_BRIDGE_G0`. The following `5` concrete, code-cited advisories are recorded for future bridge revisions and downstream work orders:

1. **`ADV-RT-EV03-01` (Exact-Open-at-SL Label & Denominator Alignment)**:
   - `src/fill_bridge/engine.py:404` checks `bo <= active_sl` (inclusive) to set `exit_reason = "sl_gap_overshoot"` (`311` account trades in `account_ledger_sanitized.jsonl`), whereas `engine.py:414` gates `overshoot_detail` on `overshoot_px > 0` (strict) so `src/fill_bridge_worker.py:519,636` reports `account_layer_gap_overshoot_count = 283` (`311 - 283 = 28` exact-open-at-SL fills with `0` overshoot ticks), while `fill_bridge_worker.py:635` reports `signal_layer_gap_overshoot_count = 1467` using inclusive `exit_reason == "sl_gap_overshoot"`.
   - **Impact**: Zero price, PnL, conservation, or Top-3 overshoot ranking impact (`28` fills have exact `0` ticks overshoot). **Action**: Split `sl_open_exact` (`bo == active_sl`) vs `sl_gap_overshoot` (strict) and align signal/account predicates before `EV30/V41`.
2. **`ADV-RT-EV03-02` (Exit-Side Limit-Lock Deferral Scope Boundary)**:
   - `engine.py:353` enforces entry-side limit-lock rejection (`REJ_ENTRY_LIMIT_LOCK = 43` real signals), matching `FILL_BRIDGE_G0.json`'s certified scope (`limit-lock & tail-bar boundary rejection`). However, `RT-EV03-CE-08` Part B confirmed exit-side stop/rollover/time fills (`engine.py:394-520`) do NOT defer across adverse limit-locked bars (`limit_lock_dir[k] == -side`, e.g., long stop on a limit-down locked bar). (Confirmed none of the Top-3 overshoot exit bars were limit-locked.)
   - **Impact**: Non-blocking for `EV03 G0` scope; **required hardening before `EV30 / A31–A35 / V41`** per `D1.2 §3.3.5` ("若停牌或停板顺延至首个可成交事件并计入风险至实际平仓").
3. **`ADV-RT-EV03-03` (`assign_settlement_day_ids` Guard Before Future `1d / 2d / 4d` Expansion)**:
   - Across all `6,425` real `30m/60m/240m` trades, settlement-day classification had **`0`** errors (`0` `CT` crossing `15:15`, `0` `CO` same daytime). However, `RT-EV03-CE-02`'s edge probe proved `src/fill_bridge/costs.py:310-335` does NOT increment `cur_id` if a series has only `1` bar/day opening at night (`21:00`, never hitting `[09:00, 15:15)`).
   - **Impact**: Zero impact on `30m/60m/240m`; **must add bar-close / calendar fallback before Tier-2/3 (`1d/2d/4d`) expansion**.
4. **`ADV-RT-EV03-04` (`5m` Sub-Bar Slice Bound & Realized-Cash vs MTM Risk Sizing)**:
   - (i) `engine.py:147` filters `s_c[idx] <= bar_close_ts + 300`; harmless on aligned `5m` grids (Top-3 overshoots verified strictly within `[bar_open_ts, bar_close_ts]`), recommend tightening to `<= bar_close_ts`. (ii) `engine.py:763` computes `risk_budget_cny = cash_cny * risk_budget_frac` from realized cash only (avoids pyramiding unrealized profits, but ignores unrealized drawdown on concurrent open positions); recommend `min(cash_cny, equity_mtm)` in `EV30 / P50`.
5. **`ADV-RT-EV03-05` (`Mode 2` Paasche/Laspeyres Anchor Labeling)**:
   - `engine.py:975` computes `path_divergence_delta = total_delta - direct_friction_delta_mode1` (exact Paasche decomposition anchored at `path_1t` for `0t -> 1t` and Laspeyres anchored at `path_1t` for `1t -> 2t`, independently verified to `0.0000` residual). Downstream `EV30 / V41` tables should explicitly annotate the `path_1t` anchor convention alongside the exact decomposition identity.

---

## 5. Final Verdict & Authority Boundary

- **Verdict**: **`PASS_LOCAL_REDTEAM`** (`LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`).
- **Authorized Scope**: Local RedTeam engineering sign-off for `work/evo_ev03_fill_bridge_v1/` (`EV03_REVIEW.zip` SHA-256 `fd4bde637cdf182ba842de5820be194abdf83ec50fb691684f7bc42ef1d69e41`) covering ONLY the `6` certified G0 actions listed in `evidence/FILL_BRIDGE_G0.json` on `< 1704067200` `D10` `30m/60m/240m`.
- **Remains Blocked / Uncertified**: All `7` locked actions in `FILL_BRIDGE_G0.json`, Cloud Gemini CP-2 final sign-off, strategy evaluation (`V41`, `A31–A35`, `U20`), `>= 2024` / `T5` / `OOT` / `Vault`, `EV30`, and production/live cutover. **`NEXT_NONE`** until coordinator & Cloud Gemini / ZPJ formal release.
