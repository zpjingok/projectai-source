# Run 231 Pre-registration (`D-78` Gate 1 + Gate 2 · `ma_puff_shrink_fsm/v1` 呼吸囊缩口状态机体检)

- **Scope & Isolation**:
  - Dataset: `Design_2025_2026` ONLY (`1735689600 .. 1795140000`), `15` `KQ.i` contracts × `10` timeframes (`3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d, 2d`) + `200`-bar warmup; also report `All_9TF (5m..2d)`.
  - **ZERO trading backtests, ZERO exits, `Val_Look=0, MT4_Look=0`**, zero edits to any frozen `.py` or `live_monitor/`.
- **Signal Pool & Reconciliation**:
  - Frozen `scurve_evolved_v2.py` (`sha12=9ce5cabe2cfb`, `mode="gold_a_it"`, `Tier_A + Tier_C_IT`).
  - Must exactly reconcile with `GATE12_EVO_STEP_A_AUDIT.md`: `Gold_Core_A_IT == 1,797` (`ret20_mean ≈ +0.5227`), `Tier_A == 1,513` (`+0.5127`), `Tier_C_IT == 284` (`+0.5755`), tolerance `<= 1e-4`.
- **Gate-1 Anchors (must all pass)**:
  1. `SH 10m 2026-11-25 14:00 long` (`5_10`) → `PS4_MULTI_SHRINK` & `PB3_WEDGE_CHOP_EXHAUST`
  2. `SH 15m 2026-11-25 11:15 long` (`5_10`) → `state_a >= PS3_DEEP_SHRINK`
  3. `JM 5m 2026-11-24 22:55 long` (`5_10`) → `PS1_EXPANDING` & `PB1_HEALTHY_EXPAND`
  4. `SH 120m 2026-10-08 14:00 short` (`5_10`) → `PS1_EXPANDING` & `PB1_HEALTHY_EXPAND`
  5. `OI 5m 2026-11-11 10:30 long` (`5_10`) → record exact state (healthy pullback winner audit)
- **Evaluated Pair Perspectives**:
  - `fixed_5_10`: always evaluate `(5, 10)` on every signal (`5_10_20` and `10_20_35`).
  - `scale_matched`: evaluate `(5, 10)` on `5_10_20` signals and `(10, 20)` on `10_20_35` signals.
- **Evaluated Gate Policies (all fixed pre-run, zero post-hoc tuning)**:
  - **Formulation A (`state_a`)**:
    - `PA1_VetoPS4`: veto `PS4_MULTI_SHRINK (4)`
    - `PA2_VetoPS34`: veto `{PS3_DEEP_SHRINK (3), PS4_MULTI_SHRINK (4)}`
    - `PA3_VetoAllShrink234`: veto `{PS2_SOFT_SHRINK (2), PS3_DEEP_SHRINK (3), PS4_MULTI_SHRINK (4)}`
  - **Formulation B (`state_b`)**:
    - `PB1_VetoPB34`: veto `{PB3_WEDGE_CHOP_EXHAUST (3), PB4_STALL_NO_NEW_HIGH (4)}`
    - `PB2_VetoPB3`: veto `{PB3_WEDGE_CHOP_EXHAUST (3)}`
    - `PB3_VetoPB4`: veto `{PB4_STALL_NO_NEW_HIGH (4)}`
  - **Formulation C (minimal subtraction controls)**:
    - `PC1_VetoWave2`: veto `wave_num >= 2` (`coupled_wave_num` on `IT3`, `single_ma_s_fsm` `wave_num` on `Tier_A`)
    - `PC2_VetoRun25`: veto `ma_run_p >= 2.5` (from `score_event_stack_v4`)
    - `PC3_VetoWave2OrRun25`: veto `wave_num >= 2 or ma_run_p >= 2.5`
- **5 Pre-registered Hypotheses (`H_PS1 .. H_PS5`)**:
  1. **`H_PS1` (Puff Shrinkage Discrimination)**: On `Gold_Core_A_IT` (`All_10TF`), at least one of `{PA2_VetoPS34, PB1_VetoPB34}` under `fixed_5_10` or `scale_matched` has `Vetoed N >= 100`, `ret20_mean(Vetoed) < ret20_mean(Kept)` in **all, half1, half2, and dedup20**, AND `ret20_mean(Kept) > ret20_mean(Base_All)` in both `half1` and `half2`.
  2. **`H_PS2` (Formulation B Separates Healthy Pullback vs Chop/Stall)**: On `Gold_Core_A_IT` (`All_10TF`, `fixed_5_10`), `ret20_mean(PB3 + PB4) < ret20_mean(PS2 + PS3 + PS4)`, AND `PB2_CLEAN_PULLBACK_SHRINK` maintains `ret20_mean > 0` in both `half1` and `half2`.
  3. **`H_PS3` (Tier Differentiation: `Tier_C_IT` vs `Tier_A`)**: Independently audit `{PA2_VetoPS34, PB1_VetoPB34}` on `Tier_C_IT` and `Tier_A` for `Kept > Vetoed` across `all, half1, half2` (`PASS` if either or both show consistent `half1 & half2` edge; record exact scope: global / `Tier_C_IT`-only / `Tier_A`-only / fail).
  4. **`H_PS4` (Incremental Value vs Minimal Subtraction Control C)**: On `Tier_C_IT` and `Gold_Core_A_IT`, compare `{PA1..PA3, PB1..PB3}` against `{PC1_VetoWave2, PC2_VetoRun25, PC3_VetoWave2OrRun25}`; `PASS` iff at least one A/B policy achieves strictly higher `Kept ret20_mean` at comparable retention (`|N_kept_AB - N_kept_C| <= 10% * N_total` or higher `N_kept_AB` AND higher `Kept ret20_mean`) OR strictly lower `Vetoed ret20_mean` in both `half1` and `half2`.
  5. **`H_PS5` (`fixed_5_10` vs `scale_matched` on `10_20_35` Divergent Subset)**: Directly compare `fixed_5_10` vs `scale_matched (10, 20)` on the `10_20_35` subset across `all, half1, half2` using `ret20_mean(Kept) - ret20_mean(Vetoed)` under `PA2_VetoPS34` and `PB1_VetoPB34`.
