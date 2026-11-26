# Run 229 Pre-registration (`D-78` Gate 1 + Gate 2 · `big_ma_background v2` 3-Way `MIXED` Split)

- **Scope & Constraints**:
  - `Design_2025_2026` ONLY (`1735689600 .. 1795140000`), `15` `KQ.i` contracts × `5m, 15m, 30m`, `min_atr = 1.0 * get_symbol_tick(sym)`.
  - Signals: `SC` (`scurve_evolved_v2` `gold_a_it`, `N=880`) and `ORB` (`ma355060_orbit_fsm` `entered_b`, 20-bar cooldown, `N=4,607`), `20`-seed matched same-state random controls.
  - Background variants: `S1 (60m 100/175/300)`, `S2 (60m 200/350/600)`, `J120`, `J240`, `J1d`, `J2d` (`20/35/60`) × 3 `v2` formulations (`M1_FastLead`, `M2_EnvelopeBreak`, `M3_SlopeAccel`, `theta=0.20`).
  - **ZERO trading backtests, ZERO exits, `Val_Look=0, MT4_Look=0`**, no `v1.py` or `live_monitor/` edits.

- **Gate-1 Check (`tianqin:SSE.000852`, micro `15m`, `side=-1`)**:
  1. `(g1_v1_repro)`: Run 228 Gate-1 `(a)(b)(c)` remain `True` (`S1` and `J1d`).
  2. `(g1_0924_0928_turn)`: Across `15m` bars in `2026-09-24 14:15 .. 2026-09-28 14:00` where `S1` `v1.f1 == MIXED`, `>= 70%` are classified as `MX_TURN_WITH` by `S1` (`M1`, `M2`, or `M3`).
  3. `(g1_0922_0923_opp)`: Across `15m` bars in `2026-09-22 09:30 .. 2026-09-23 15:00` (`side=-1`, rally top), `0` bars are falsely classified as `MX_TURN_WITH` by `S1` (`M1`, `M2`, `M3`).

- **Pre-registered Gate-2 Hypotheses**:
  1. **`H_M1` (`MX_TURN_WITH` beats `MX_CHOP`)**: On `S1` `SC`, for at least one formulation in `{M1, M2, M3}`, `MX_TURN_WITH` has `N >= 50` AND `ret20_mean(MX_TURN_WITH) > ret20_mean(MX_CHOP)` in **all, half1, half2, and dedup20** (pick primary winner by `min(h1_diff, h2_diff)`).
  2. **`H_M2` (`MX_CHOP` is low-edge mud)**: For the primary formulation on `S1`, `ret20_mean(MX_CHOP) < ret20_mean(WITH)` in **all, half1, half2, dedup20** on BOTH `SC` and `ORB`, AND on `ORB` `ret20_mean(MX_CHOP) <= 0.05`.
  3. **`H_M3` (`P1_KeepTurnAndRev` beats `P0_Base_All`)**: On `SC` under `S1` primary formulation `f2_m*`:
     - `P0_Base_All` (`N=880`, all `SC`)
     - `P1_KeepTurnAndRev` = `W_TREND (1) ∪ MX_TURN_WITH (4) ∪ AGAINST (7)` (primary)
     - `P2_VetoChopAndPB` = all EXCEPT `W_PULLBACK (2) ∪ W_BROKEN (3) ∪ MX_CHOP (5)`
     - `P3_StrictWTrend` = `W_TREND (1)`
     `H_M3` PASS iff `P1_KeepTurnAndRev` has `N >= 480` AND beats `P0_Base_All` on `ret20_mean` in **all, half1, half2, and dedup20**, AND its complement `Vetoed_P1` has `ret20_mean < P0_Base_All` in **both half1 and half2**.
  4. **`H_M4` (`S` vs `J` under `v2`)**: Compare `S1` vs `J1d` and `J240` on `H_M1` and `H_M3` half-stability and across micro TFs (`5m, 15m, 30m`).
