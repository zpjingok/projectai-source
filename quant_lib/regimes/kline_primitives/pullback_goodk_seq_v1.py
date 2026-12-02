r"""Pullback Body-Decay Sequence & Multi-Bar Three-Methods Relay FSM (`pullback_goodk_seq_v1`).

Mathematical Specification (`D-68 / D-72 / D-75 / D-77 / D-78 / D-80`, pure continuous OHLC):
  Let polarity $\sigma \in \{+1, -1\}$, origin-shifted $(O', H', L', C') = (O, H, L, C) - C_0$,
  $\text{ATR}_{14}[t] = \text{SMA}_{14}(\text{TR})[t]$, bar range $R_t = \max(H'_t - L'_t, 10^{-12})$,
  signed directional body $b_{\text{dir}}(t) = \sigma(C'_t - O'_t)/\text{ATR}_{14}(t)$, and counter body
  $b_{\text{cnt}}(t) = \max(0, -b_{\text{dir}}(t))$.

  1. **Pre-Trigger Pullback Body Sequence State (`pbk_state[t]`)**:
     Look back over consecutive pre-trigger pause/pullback bars $k = t-1, t-2, \dots, t-m$ ($0 \le m \le 8$)
     satisfying $\sigma(C'_k - O'_k)/\text{ATR}_{14}(t) < 0.30$ (non-thrust bars prior to trigger bar $t$):
     - **`PBK_9_EXPANDING_VETO` (`9`)**: $m \ge 2 \;\land\; b_{\text{cnt}}(t-1) > b_{\text{cnt}}(t-2) \;\land\; b_{\text{cnt}}(t-1) \ge 0.40$
       (counter-attack candle expanding right before trigger bar — negative expectancy trap);
     - **`PBK_2_SHRUNK_EXHAUST` (`2`)**: not `9`, $m \ge 3$, least-squares slope of
       $(b_{\text{cnt}}(t-m), \dots, b_{\text{cnt}}(t-1)) < 0$, and $b_{\text{cnt}}(t-1) \le 0.35$
       (Option B multi-bar shrinking pullback exhaustion);
     - **`PBK_1_CRISP_PAUSE` (`1`)**: not `9`, $1 \le m \le 2$, and $\max_{k \in [t-m, t-1]} b_{\text{cnt}}(k) < 0.85$
       (1-to-2 bar crisp shallow pause);
     - **`PBK_0_NEUTRAL` (`0`)**: otherwise.

  2. **Multi-Bar Rising/Falling Three-Methods Relay Box (`relay_3to5b_hit[t]`, fixing `S-0762 / S-0763`)**:
     Scans longest-first span $w \in \{5, 4, 3\}$ ($s = t - w + 1$, preventing `trend_k.py`'s `m=2` truncation
     from discarding mother bar $s$'s stop anchor):
     - Mother bar $s$: $\sigma(C'_s - O'_s)/\text{ATR}_{14}(t) \ge 0.65 \;\land\; \sigma(C'_s - O'_s)/R_s \ge 0.48$;
     - Contained pause bars $k \in [s+1, t-1]$ ($1..3$ bars):
       $$\sigma\big(E_k^{(\sigma)} - E_s^{(\sigma)}\big) \ge -0.10\,\text{ATR}_{14}(t)
         \;\land\; b_{\text{cnt}}(k) \le 0.65
         \;\land\; \text{pbk\_state}[t] \ne 9$$
       where adverse extreme $E_k^{(+1)} = L'_k,\; E_k^{(-1)} = H'_k$;
     - Confirmation bar $t$:
       $$\frac{\sigma(C'_t - O'_t)}{\text{ATR}_{14}(t)} \ge 0.30
         \;\land\; P_{\text{dir}}(t, \sigma) \ge 0.72
         \;\land\; \forall k \in [s+1, t-1]:\; \sigma(C'_t - C'_k) > 0$$
     - Full-pattern span $w^*(t) \in \{3, 4, 5\}$ recorded in `relay_span[t]` so downstream entry stop
       uses exact mother-inclusive `[t - w* + 1 .. t]` adverse extreme $\pm 1\text{ tick}$.
"""
from __future__ import annotations

from typing import Any, Dict, Sequence, Tuple

import numpy as np

from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_atr14, compute_sma

VERSION = "1.0.0-pullback-goodk-seq"

PBK_0_NEUTRAL = 0
PBK_1_CRISP_PAUSE = 1
PBK_2_SHRUNK_EXHAUST = 2
PBK_9_EXPANDING_VETO = 9

PBK_STATE_NAMES: Dict[int, str] = {
    PBK_0_NEUTRAL: "PBK_0_NEUTRAL",
    PBK_1_CRISP_PAUSE: "PBK_1_CRISP_PAUSE",
    PBK_2_SHRUNK_EXHAUST: "PBK_2_SHRUNK_EXHAUST",
    PBK_9_EXPANDING_VETO: "PBK_9_EXPANDING_VETO",
}


def precompute_pullback_goodk_seq_context(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    *,
    max_pb_bars: int = 8,
) -> Dict[str, Any]:
    """Precompute causal `pbk_state` and `relay_3to5b` arrays for both polarities (`+1 / -1`)."""
    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    if n < 20:
        z_i8 = np.zeros(n, dtype=np.int8)
        z_b = np.zeros(n, dtype=bool)
        return {
            "version": VERSION,
            "n": n,
            "atr14": np.full(n, np.nan, dtype=np.float64),
            "by_side": {
                sgn: {
                    "pbk_state": z_i8.copy(),
                    "pb_len": z_i8.copy(),
                    "is_expanding_veto": z_b.copy(),
                    "is_shrunk_exhaust": z_b.copy(),
                    "is_crisp_pause": z_b.copy(),
                    "relay_3to5b_hit": z_b.copy(),
                    "relay_span": z_i8.copy(),
                    "ma3_turn_ok": z_b.copy(),
                }
                for sgn in (1, -1)
            },
        }

    p0 = float(c_arr[0])
    o0 = o_arr - p0
    h0 = h_arr - p0
    l0 = l_arr - p0
    c0 = c_arr - p0

    atr14 = compute_atr14(h0, l0, c0, period=14)
    ma3 = compute_sma(c0, 3)
    d_ma3 = np.r_[np.nan, ma3[1:] - ma3[:-1]]
    rng = np.maximum(h0 - l0, 1e-12)
    valid = np.isfinite(atr14) & (atr14 > 0.0) & np.isfinite(d_ma3)

    by_side: Dict[int, Dict[str, np.ndarray]] = {}
    max_m = max(3, int(max_pb_bars))

    for sgn in (1, -1):
        sf = float(sgn)
        raw_signed_body = sf * (c0 - o0)
        body_ratio = raw_signed_body / rng
        p_dir = ((c0 - l0) / rng) if sgn == 1 else ((h0 - c0) / rng)
        adv_ext = l0 if sgn == 1 else h0
        ma3_turn_ok = valid & ((sf * d_ma3) > 0.0)

        pbk_state = np.zeros(n, dtype=np.int8)
        pb_len = np.zeros(n, dtype=np.int8)
        relay_hit = np.zeros(n, dtype=bool)
        relay_span = np.zeros(n, dtype=np.int8)

        for t in range(15, n):
            if not valid[t]:
                continue
            at_t = float(atr14[t])
            inv_at = 1.0 / at_t

            # 1) Pullback body sequence over [t-m .. t-1]
            cnt_seq = []
            for m_step in range(1, min(max_m, t) + 1):
                k = t - m_step
                b_dir_k = float(raw_signed_body[k]) * inv_at
                if b_dir_k >= 0.30:
                    break
                cnt_seq.append(max(0.0, -b_dir_k))

            m_cnt = len(cnt_seq)
            pb_len[t] = m_cnt
            if m_cnt >= 2 and (cnt_seq[0] > cnt_seq[1] + 1e-12) and (cnt_seq[0] >= 0.40):
                pbk_state[t] = PBK_9_EXPANDING_VETO
            elif m_cnt >= 3 and (cnt_seq[0] <= 0.35):
                # Chronological order: c_ord[0] = b_cnt(t-m), ..., c_ord[-1] = b_cnt(t-1)
                c_ord = cnt_seq[::-1]
                x_mean = 0.5 * float(m_cnt - 1)
                y_mean = sum(c_ord) / float(m_cnt)
                cov_xy = sum((float(idx_i) - x_mean) * (val_y - y_mean) for idx_i, val_y in enumerate(c_ord))
                if cov_xy < -1e-12:
                    pbk_state[t] = PBK_2_SHRUNK_EXHAUST
            elif 1 <= m_cnt <= 2 and max(cnt_seq) < 0.85:
                pbk_state[t] = PBK_1_CRISP_PAUSE

            # 2) Longest-first 3..5 bar Three-Methods Relay Box (`S-0762 / S-0763`)
            b_dir_t = float(raw_signed_body[t]) * inv_at
            if (
                pbk_state[t] != PBK_9_EXPANDING_VETO
                and b_dir_t >= 0.30
                and float(p_dir[t]) >= 0.72
            ):
                c_t = float(c0[t])
                for w in (5, 4, 3):
                    s = t - w + 1
                    if s < 1:
                        continue
                    b_mother = float(raw_signed_body[s]) * inv_at
                    if b_mother < 0.65 or float(body_ratio[s]) < 0.48:
                        continue
                    ext_s = float(adv_ext[s])
                    ok_mid = True
                    for k in range(s + 1, t):
                        if sf * (float(adv_ext[k]) - ext_s) < -0.10 * at_t:
                            ok_mid = False
                            break
                        b_k = float(raw_signed_body[k]) * inv_at
                        if max(0.0, -b_k) > 0.65:
                            ok_mid = False
                            break
                        if sf * (c_t - float(c0[k])) <= 0.0:
                            ok_mid = False
                            break
                    if ok_mid:
                        relay_hit[t] = True
                        relay_span[t] = w
                        break

        by_side[sgn] = {
            "pbk_state": pbk_state,
            "pb_len": pb_len,
            "is_expanding_veto": pbk_state == PBK_9_EXPANDING_VETO,
            "is_shrunk_exhaust": pbk_state == PBK_2_SHRUNK_EXHAUST,
            "is_crisp_pause": pbk_state == PBK_1_CRISP_PAUSE,
            "relay_3to5b_hit": relay_hit,
            "relay_span": relay_span,
            "ma3_turn_ok": ma3_turn_ok,
        }

    return {
        "version": VERSION,
        "n": n,
        "atr14": atr14,
        "by_side": by_side,
    }


def scan_pullback_goodk_seq_for_side(
    seq_ctx: Dict[str, Any],
    side: int,
) -> Dict[str, np.ndarray]:
    if side not in (1, -1):
        raise ValueError(f"side must be +1 or -1, got {side!r}")
    return seq_ctx["by_side"][side]
