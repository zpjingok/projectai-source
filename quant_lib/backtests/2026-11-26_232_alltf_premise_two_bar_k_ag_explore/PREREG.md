# Run 232 Pre-registration (`D-78` Gate 1 + Gate 2 Explore · `two_bar_k` + All-TF Dynamic Premise Dual-Branch)

- **Scope & Constraints**:
  - `Design_2025_2026` ONLY (`1735689600 .. 1795140000`, `WARMUP_BARS = 200`), `15` domestic `KQ.i` futures contracts (same universe as Run 228/229), `min_atr = 1.0 * get_symbol_tick(sym)` (continuous `ATR14` via `compute_atr14` and gap-reset `atr` inside `kline_primitives`).
  - Timeframes loaded per contract: `ALL_TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")` (`4d/8d` serve strictly as parent premise layers; child signals evaluated on `5m..240m` in Branch B and `15m..2d` in Branch A).
  - `SSE.000852` used strictly for Gate 1 recognition audit.
  - **`Val_Look = 0`, `MT4_Look = 0`, ZERO trading backtests, ZERO exit simulations**, zero edits to frozen `big_ma_background/v1.py`, `v2.py`, `scurve_evolved_v2.py`, `kline_primitives/{single_k,consec_k,fractal,fractal_seq,trend_k}.py`, or `live_monitor/`.

- **Mathematical Formulations**:
  1. **`two_bar_k.py` (`TB1_StrictEngulf`, `TB2_SweepReclaim`, `TB3_OutsideBreak`)**:
     - Base 2-bar box `[t-1, t]` (`ic[t-1] & ic[t] & ~gb[t]`, `0.80 <= R_box/ATR14(t) <= 4.50`): `g_{t-1}.body_ratio <= -0.30`, `g_t.body_ratio >= 0.35`, `P_dir(C_t, L_box, H_box, side) >= 2/3`.
     - `TB1_StrictEngulf`: `side * (C_t - O_{t-1}) > 0`
     - `TB2_SweepReclaim` (Primary): `swept_adv` (`L_t < L_{t-1}` for `+1`, `H_t > H_{t-1}` for `-1`) AND `reclaim_ratio = side * (C_t - C_{t-1}) / B_prev >= 0.75`
     - `TB3_OutsideBreak`: `(L_t < L_{t-1} & H_t > H_{t-1})` AND `side * (C_t - 0.5*(H_{t-1}+L_{t-1})) > 0`
     - Tested both `ma_interact=False` (raw) and `ma_interact=True` (`>=1` cross or zero-lag turn on `MA(3,5,10,20,35,60)`).
  2. **Same-TF Premise States (`big_ma_background/v2.py` `(20, 35, 60)`, `M2_EnvelopeBreak`, `theta=0.20`)**:
     - `PRM_PULLBACK_RESUME`: `any(f2_m2[max(0, t-3):t] == F2M_W_PULLBACK)` AND `f2_m2[t] in (F2M_W_TREND, F2M_W_PULLBACK)`
     - `PRM_STRICT_TREND`: `f2_m2[t] == F2M_W_TREND` AND not `PRM_PULLBACK_RESUME`
     - `PRM_TURN_WITH`: `f2_m2[t] == F2M_MX_TURN_WITH`
     - `PRM_CHOP`: `f2_m2[t] == F2M_MX_CHOP`
     - `PRM_AGAINST`: `f2_m2[t] in (F2M_AGAINST, F2M_MX_TURN_AGAINST)`
     - `Active_Premise` = `PRM_PULLBACK_RESUME ∪ PRM_STRICT_TREND`
  3. **Dynamic Scale-Separation Ratio (Continuous Bar-Count Ratio `D-75`, Zero Calendar Distortion)**:
     - For each symbol and pair `(TF_p, TF_c)` with `TF_p > TF_c`: $K_{\text{bars}} = N_{\text{design}}(TF_c) / \max(N_{\text{design}}(TF_p), 1)$.
     - Bands: `Band_Near: 1.5 <= K_bars < 3.5`, `Band_Core: 3.5 <= K_bars <= 16.0`, `Band_Wide: 3.5 <= K_bars <= 24.0`.
     - Strict causal macro alignment: `build_macro_to_micro_map(ds_parent, sub_child, macro_tf=tf_p, enable_live_tail=False)` (completed `TF_p` bars only).
     - `DYN_P1_Confirm`: among completed `TF_p` with $K_{\text{bars}} \in [3.5, 24.0]$, at least one `TF_p` has `f2_m2 in (W_TREND, MX_TURN_WITH)` AND the nearest qualifying `TF_p` (smallest $K_{\text{bars}} \ge 3.5$) is NOT in `(MX_CHOP, W_PULLBACK)`.
     - `DYN_P2_VetoChopPB`: the nearest qualifying `TF_p` ($K_{\text{bars}} \in [3.5, 24.0]$) is NOT in `(MX_CHOP, W_PULLBACK)`. (Generalizes Run 229's `P2` across all TFs with zero fixed TF pairs and `D-72` 1-signal-1-trade deduplication).

- **Gate-1 Criteria (`G1_1`..`G1_4`, `tianqin:SSE.000852`)**:
  - `G1_1`: `1d 2026-11-12` (`side=-1`) fires `TB2_SweepReclaim` (`ma_interact=True`) at `j=0` inside `PRM_PULLBACK_RESUME`.
  - `G1_2`: `15m 2026-11-26 14:15` (`side=+1`) fires `TB2_SweepReclaim` (`ma_interact=False`) at `j=0`, while `15m 2026-11-26 09:30..10:30` has `0` `side=+1` `TB2` false hits.
  - `G1_3`: Dynamic `K_bars` rule after `1d` triggers `W_TREND` (`2026-11-12`) unlocks `60m / 30m / 15m` (`K_bars` inside `[3.5, 24.0]`) while rejecting `60m -> 30m` (`K_bars ~= 2.0 < 3.5`).
  - `G1_4`: `test_two_bar_k.py` (`5/5 OK`) and `test_kline_primitives.py` (`4/4 OK`) pass.

- **Pre-registered Gate-2 Hypotheses (`ret20 = side * (C[j+20] - C[j]) / ATR14[j]`, 20-seed matched-state random `RS`)**:
  1. **`H_A1` (2-Bar Formulation Selection, `15m..2d` `Active_Premise`, `ma_interact=True`)**: `TB2_SweepReclaim` achieves `N >= 100`, `ret20_mean > 0` in both `half1` and `half2`, `Δrand_ret20 >= +0.10`, and `unique_vs_single_k_pct >= 25.0%` (`min |t - s| > 1`).
  2. **`H_A2` (Same-TF Premise Value on `TB2_SweepReclaim`, `15m..2d`)**: `Active_Premise` beats `PRM_CHOP` by `>= +0.15R` on `ret20_mean` AND `Active_Premise > PRM_CHOP` in both `half1` and `half2` (evaluate both `ma_interact=True` and `False`, primary is `ma_interact=True`).
  3. **`H_B1` (Continuous Bar-Ratio Scale Law on Child `SC`, `5m..240m`)**: Using nearest parent `TF_p` inside each band, `Band_Core` `PRM_BROAD_TURN (W_TREND ∪ MX_TURN_WITH)` beats `Band_Near` `PRM_BROAD_TURN` by `>= +0.15R`, AND `PRM_BROAD_TURN > MX_CHOP` inside both `Band_Core` and `Band_Wide`.
  4. **`H_B2` (Zero-Fixed-Pair Dynamic All-TF Gate on Child `SC`, `ORB`, and Child `TB2`, `5m..240m`)**: At least one of `DYN_P1_Confirm` or `DYN_P2_VetoChopPB` achieves on `SC`: `Kept - Vetoed >= +0.25R` on `ret20_mean` with `Kept > Vetoed` in both `half1` and `half2`, AND `Kept > Vetoed` on both `ORB` and child `TB2`.
  5. **`H_AB` (Diagnostic Branch A vs Branch B Comparison)**: Report per-TF, `dedup20`, 20-seed `Δrand`, and cross-branch overlap cleanly without retroactive threshold editing.
