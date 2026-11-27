# Run 242 Pre-Registration (`D-78` Gate 3 Explore — Track A `Evo2 v2 × v4 F2` + Track B `15m..1d TrendK Orbit`)

- **Run Directory**: `quant_lib/backtests/2026-11-27_242_evo2_v4f2_gate3_and_trendk_orbit_ag_explore`
- **Data Partition & Hard Locks**:
  - `Design_2025_2026 ONLY` (`r189.DESIGN_START .. r189.DATA_CUTOFF`, `15` Tianqin index contracts, `Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to frozen `.py` modules (`scurve_evolved_v2.py`, `scurve_tier_routed_exit/v1.py`, `two_bar_k.py`, `trend_k.py`, `turtle_soup_state/v3.py`, `turtle_soup_state/v4.py`) and zero touches to `live_monitor/`.
  - Strictly zero `MA100/175/300` (`big_ma_background` AST-banned).
  - Dual cost reporting (`D-57` CFMMC realistic fee + strict `2-tick` stress test) on `1,000,000 RMB` account (`1R = 5,000 RMB = 0.5%`, `Cap_FreeBE = 8`).

## Pre-Registered Hypotheses & Pass/Fail Criteria

### Track A (`Evo2 v2` × `v4 F2_MA20_NoSuppress_Hollow` & `v3 S4` Gate 3 Sandbox, `5m..1d`)
- **Baselines (`0.00R` exact reconciliation required)**:
  - `V0_Evo2_V1_Ref`: `SplitBook_ShK1_Cap8 = +328.18R`, `SplitBook_Indep_Cap8 = +401.32R`, `IndepTF = +702.89R`, `Gold_Cap8 = +263.53R`.
  - `M0_Evo2_V2_Base` (`V1_Gold_HTF_OppTB2MA` active benchmark): `SplitBook_ShK1_Cap8 = +361.34R`, `Gold_Cap8 = +280.37R`, `IndepTF = +708.97R`.
- **Single-Variable & Synergy Candidates on Top of `M0_Evo2_V2_Base`**:
  - `M1_V2_SameF2`: Veto Same-TF `v4 F2 (L3 ∪ L4)` on both `Gold_Core` & `Tier_B`.
  - `M2_V2_AsymHTF_F2`: Veto HTF `v4 F2` asymmetrically (`K_bars in [3.5, 24.0]`): `Gold_Core` allows `HTF_L3` & bans `HTF_L4`; `Tier_B` bans `HTF_L3 ∪ HTF_L4`.
  - `M3_V2_Full_V4F2`: `M1 ∪ M2` (Full `v4 F2` `MA20` non-suppression gate).
  - `M4_V2_Run240_V3S4`: `M0` + `v3 F1 S4_DANGER` (Same-TF `DZ_LateChase` ban on all + HTF `DZ_LateChase` ban on `Tier_B`).
  - `M5_V2_Synergy_F2_V3S4`: `M3 ∪ M4` (`v4 F2` + `v3 S4`).
  - `M6_Ctrl_PureF1_L4Ban`: Falsification control adding pure `v4 F1` (`MA5` single spoon without `MA20` check) `HTF_L4` ban on `Gold_Core`.
- **Pass Criterion (`H_A_Evo2_Gate3`)**:
  Relative to `M0_Evo2_V2_Base`:
  1. `Step 3A` (marginal trades vetoed beyond `M0` on `IndepTF`): `marginal_vetoed avg_2t_r <= 0.00R` AND `Top 5%` fat-tail retention vs `M0` `>= 95.0%`;
  2. `Step 3B` (`SplitBook_ShK1_Cap8`): `delta_vs_m0_2t_r >= +10.0R` AND `MaxDD_2t% <= M0 MaxDD_2t%` (`18.02%`) AND non-negative marginal gain in both `H1_2025` and `H2_2026`.

### Track B (`15m..1d` `TrendK` Orbit-Purified Independent Sub-Strategy, `D-72` Separate Ledger)
- **Universe & Scopes**: `All_15m_1d = ("15m", "30m", "60m", "120m", "240m", "1d")` and `Swing_60m_1d = ("60m", "120m", "240m", "1d")`, `U_Gate2 >= 8t`, `risk <= 3.5 * ATR_eff`, tested separately under `StepBE_No48` and `Wait3R_SD2` (never mixed into `Evo2` `K=1` pool).
- **Models**:
  - `TK0_Raw`: Raw `scan_trend_k`.
  - `TK1_NoF2`: Veto Same-TF `F2 (L3∪L4)` & HTF `F2 (L3∪L4)`.
  - `TK2_SameL2_NoF2`: Require Same-TF `F2 == L2_SteadyOrbit_Allow` & no HTF `F2 (L3∪L4)`.
  - `TK3_DualOrbit_NoF2`: Require HTF `F2 == HTF_L2_Orbit_Allow` & Same-TF `F2 == L2_SteadyOrbit_Allow`.
  - `TK4_DualOrbit_CleanAll`: `TK3` + veto `v3 F1 S4` (`Same-TF & HTF DZ_LateChase`) + veto `HTF Opp_TB2_MA`.
- **Pass Criterion (`H_B_TrendK_SubStrategy`)**:
  At least one model (`TK1..TK4`) on `All_15m_1d` or `Swing_60m_1d` (`N >= 60` trades) achieves:
  1. Positive `net_2t_r` in BOTH `H1_2025` and `H2_2026` on `IndepTF` AND standalone `100万 Cap8` (`SharedK1` `net_2t_r >= +30.0R`, `PF >= 1.15`, `MaxDD <= 20.0%`);
  2. Beats `20`-seed matched-gate, matched-exit random entry baseline (`delta_rand_2t >= +0.05R/t`, `>= 16/20` seeds).
