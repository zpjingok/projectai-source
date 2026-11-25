# Run 203 Pre-Registered Experiment Plan (`exit` · Route A)

## 1. Objective
Decoupled two-step exit ablation (`D-72`) evaluating [`quant_lib/exits/scurve_traj_river/v1.py`](../../exits/scurve_traj_river/v1.py) on locked **Run 196 V2** entries (`5/10/20` & `10/20/35` × `Track1_B4 / Track2_b5 / Combo_Base`, `U_Gate2 >= 14t`, baselines `Wait3R_No48` & `StepBE_No48`). Zero edits to `Run 196` or `live_monitor/`.

## 2. Hard Locks & Evaluation Boundary
- **Dataset**: Domestic `Design_2025_2026 ONLY` (`2025-01-01 00:00` .. `2026-11-20 02:00`, split `2026-01-01 00:00`, `15` symbols × `9` TFs = `614,406` bars).
- **Locked Out-of-Sample Guards**: `Val_Look = 0`, `MT4_Look = 0`.
- **D-75 Continuous Bar Sequence**: Zero calendar/holiday/`max_gap` cuts; `dt <= 0` guard only.

## 3. Single-Variable & Combined Candidate Exits
1. `E1_MidBreak`: Pre-BE early exit when carrier midline `MA_m` (`MA10` on `5/10/20`, `MA20` on `10/20/35`) flips `vm <= 0`.
2. `E2_StallKill`: Scale-adaptive (`3` bars on `5/10/20`, `5` bars on `10/20/35`) kill if price never broke S1 peak and `open_R < +0.20R`.
3. `E3_PeakRejectTight`: When touching/stalling near S1 peak (`MFE >= +0.50R`) within `1..f` bars, tighten stop to entry-bar floor instead of market-selling.
4. `E4a_CR_SmallTF_Ratchet` & `E4b_CR_SmallTF_CloseTP`: Routed **ONLY** to `5m~30m` under causal `counter_river_headwind` upon `MA120` rejection or `Parabolic Danger-K`; `60m~2d` CR bottom-reversals remain untouched.
5. Combinations: `C1_EarlyInv` (`E1+E2+E3`), `C2_FullTrajRatchet` (`C1+E4a`), `C3_FullTrajCloseTP` (`C1+E4b`).

## 4. Pre-Registered Predictions & Admission Criteria
- **P1**: `Base` matches `Run 196` `60/60` cells (`dN=0, dR=0.0000R`), and `compute_counter_river_mask` matches `core_v1.compute_macro_river_state` (`0` mismatches).
- **P2 (`60m~2d` Protection)**: `E4a/E4b` leave `60m~2d` `counter_river_headwind` `Top 5%` fat tails at exact `100.0%` retention (`0` trades altered in `60m~2d`).
- **P3 (Admission for Step-2 Out-of-Sample / Incubator Shadow Candidate)**:
  - Paired Step 3A `delta_sum_2t_r > 0` across both `H1_2025` and `H2_2026`, even after removing top-1 improved trade;
  - Same-exit random increment `ddelta_vs_base_rs_2t > 0`;
  - Full-stream `Top5%` retention `>= 90%` and lower or comparable `MaxDD 2t` (`Eq15%` improves on `Focus_5m_120m` or `SharedK1`).
- **Failure Criteria**: If `E1..E4b` / `C1..C3` reduce net `2t R`, fail outlier-removal check, collapse `Top 5%` retention `< 90%`, or fail any P0 parity/mirror/truncation test -> reject or conditionally archive per `D-77`.
