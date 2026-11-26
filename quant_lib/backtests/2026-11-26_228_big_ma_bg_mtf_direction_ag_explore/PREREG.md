# Run 228 Pre-registration (`D-78` Gate 1 + Gate 2 · Big-MA Background S vs J Family)

- **Scope & Constraints**:
  - `Design_2025_2026` ONLY (`1735689600 .. 1795140000`), `15` `KQ.i` contracts, micro TFs `5m, 15m, 30m`.
  - **ZERO trading backtests, ZERO exits, ZERO `Val_Pre2025` / `MT4` look (`Val_Look=0, MT4_Look=0`)**.
  - Evaluation node: single run (`2026-11-26_228_big_ma_bg_mtf_direction_ag_explore`), halves split by design midpoint.

- **Pre-registered Hypotheses**:
  1. **H1 (方向许可有效)**: For `S1 (60m 100/175/300)` and `J1d (1d 20/35/60)`, `F1 (theta=0.20)` on `SC` (`scurve_evolved_v2` `gold_a_it`): `ret20(WITH) - ret20(AGAINST) > 0` across **all**, **half1**, **half2**, and **dedup20**. FAIL => background permission does not separate these signals; stop at Gate 2.
  2. **H2 (同周期 vs 跳周期)**: Prefer the variant (`S1` vs `J1d`, and `S2` vs `J2d`) with larger `Delta = ret20(WITH) - ret20(AGAINST)` in both halves. If `|Delta_S - Delta_J| < 0.05` ATR in either half => **"equivalent"**, then prefer the one with positive median lag (earlier F1=WITH transition on `15m`, `±200` micro bars); disagreement cells `(S_state, J_state)` decide who is right when they differ.
  3. **H3 (ZPJ 反弹多空两亏)**: On `AGAINST` bucket signals: `ret20 < WITH ret20` AND `r20_10 < 0` (early small gain followed by give-back); `F2 W_PULLBACK` signals have `ret20 > AGAINST ret20`.
  4. **H4 (大周期阶梯 `J120..J8d`)**: Descriptive only; report state means and `UNAVAILABLE` coverage share.

- **Gate-1 Shape Check (`tianqin:SSE.000852`, micro `15m`, `side=-1`, `2026-09-15..2026-11-26`)**:
  - `(a)` `2026-11-05..11-12`: `S1-F1` and `J1d-F1` equal `WITH` on every trading day's last `15m` bar.
  - `(b)` `2026-11-11` or `11-12`: at least one intraday `15m` bar has `F2 == W_PULLBACK` for each of `S1` and `J1d`.
  - `(c)` `2026-11-20..11-26`: `S1-F2` and `J1d-F2` equal `W_TREND` on `>= 4` of `5` trading days' last `15m` bar.
