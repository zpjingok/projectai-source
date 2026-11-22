# F4_DuckHead_Kinematics — Pure-SMA Zero-Magic-Number Detector

## 1. Purpose & Hard Constraints
- **Pure OHLC + Pure SMA only** (no EMA, no volume, no open interest, no order flow).
- **Zero empirical magic floats**: all thresholds use exact signs (`> 0`), integer periods `(N_U, N_F, N_M, N_S)`, or exact integer ratios (`1/3`, `1/2`, `3/4`, `1`, `2`).
- **Strictly causal**: evaluation at index `t` uses only `data[:t+1]`.
- **Exact long/short mirror symmetry** via directional sign `d in {+1, -1}`.
- **Cross-scale support** via `DuckHeadTriad(n_f, n_m, n_s, n_u)`:
  - Standard: `(10, 20, 35)` (`n_u=5`)
  - Micro: `(5, 10, 20)` (`n_u=3`)
  - Mid-Macro: `(35, 50, 60)` (`n_u=20`)
  - Macro: `(60, 120, 168)` (`n_u=30`)

## 2. Two Mutually Exclusive Branches (`sig.regime`)
1. **`STANDARD_DUCKHEAD`** (`detect_duckhead_standard`):
   - `gap_retrace >= 1/3`, `1/3 <= s2_len / s1_len <= 1`, `s2_len in [max(2, n_f//3), n_f]`.
   - Stage `1-1 -> 1-2` two-beat deceleration (`t_mid < t_pk`, `dg_fm[t_pk] < dg_fm[t_mid]`).
   - Fast-line genuine pullback (`2 * min(vF_s2) < max(vF_s1)`), mid-line rigid track (`all(vM_s2 > 0)`, `4 * mean(vM_s2) >= 3 * mean(vM_s1)`, `2 * vM[t] >= mean(vM_s2)`).
   - Slow-line convex arc (`g_ms[t] > g_ms[t_pk]`, `mean(vS_s2) > mean(vS_s1)`, `vS[t] > mean(vS_s1)`).
   - Stage 3 anti-stall resonance (`not (aM[t] < 0 and aS[t] < 0)` + `T1_FastResume | T2_VanguardCross | T3_PinBar`).
2. **`SHALLOW_AERIAL_REFUEL`** (`detect_duckhead_shallow`, e.g. `S-0624` / `S-0638`):
   - `0 < gap_retrace < 1/3`, `s2_len in [1, n_f // 2 + 1]`.
   - Scale-down washout on `(U, F)`: `min(g_uf[t_pk:t]) <= 0` and `g_uf[t] > 0`, `vU[t] > 0`.
   - Fast aerial yield without reversal (`all(vF_s2 > 0)` and `2 * min(vF_s2) < max(vF_s1)`).
   - Mid-slow backbone already wide (`2 * g_ms[t] >= g_fm[t_pk]`, `g_ms[t] > g_ms[t_pk]`, `mean(vM_s2) >= mean(vM_s1)`).
   - Strict triple-line positive acceleration resonance at `t`: `vF[t], vM[t], vS[t] > 0` AND `aF[t], aM[t], aS[t] > 0`, plus `vS[t] > mean(vS_s1)`.

## 3. Quick Usage
```python
from f4_duckhead_pure_sma import DuckHeadTriad, scan_series

# df must have columns: ['open', 'high', 'low', 'close']
triad = DuckHeadTriad(10, 20, 35)
signals = scan_series(df, triad=triad, mode="both")  # "standard" | "shallow" | "both"
for sig in signals:
    print(sig.bar_index, sig.direction, sig.regime, sig.s1_len, sig.s2_len, sig.gap_retrace_ratio, sig.trigger_tags)
```
