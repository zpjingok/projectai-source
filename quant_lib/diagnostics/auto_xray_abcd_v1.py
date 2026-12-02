r"""Read-Only `ABCD+M` Post-Trade X-Ray & Frozen-Regime Causal Cross-Tab Pipeline (`auto_xray_abcd_v1`).

Design & Mathematical Specification (`D-68 / D-72 / D-74 / D-75 / D-77 / D-78 / D-80`):
  Two-layer read-only diagnostic architecture with ZERO threshold grid search, ZERO forward-data
  parameter snooping, ZERO volume/OI inputs, and ZERO calendar-time segmentation (`D-75`):

  1. **Universe & Forward Firewall (`15-Symbol Ex-AuAg`)**:
     - Excludes `SHFE.au` and `SHFE.ag` globally across `Design_2025_2026`, `Shadow`, and `Incubator`.
     - Physically splits `Incubator` records by `entry_open_ts >= start_date_ts` (`True Forward`)
       vs `< start_date_ts` (`Rolling History`); never mixes the two denominators.

  2. **Layer 1 (`L1`): Mutually Exclusive & Exhaustive 5-Bucket Partition (`A + B + C + D + N == N_closed`)**:
     Let $r_i = \text{net\_2t\_r}_i$ (net R after 2-tick round-trip cost), $m_i = \text{mfe\_r}_i \ge 0$
     (causal maximum favorable excursion prior to exit), and $h_i = \text{bars\_held}_i$:
     - **Bucket D (`Bucket_D_FatTail`)**: $r_i \ge +4.00$ or ($i \in \text{Top } \lceil 0.05 N \rceil$ by $r_i$ and $r_i > +0.30$).
     - **Bucket A (`Bucket_A_InstantStop`)**: $i \notin D$, $r_i \le -0.80$, and $m_i < +0.50$.
     - **Bucket B (`Bucket_B_Giveback`)**: $i \notin D$, $m_i \ge +2.50$, and $r_i \le +0.30$.
     - **Bucket C (`Bucket_C_SlotZombie`)**: $i \notin \{A, B, D\}$, $h_i \ge 20$, $m_i < +1.00$, and $r_i \le +0.20$.
     - **Bucket N (`Bucket_N_Normal`)**: $i \notin \{A, B, C, D\}$ (exact closure: $\sum_{K} N_K = N$, $\sum_K R_K = R_{\text{total}}$).
     Also computes `Cap_FreeBE` (`default=8`) streaming slot rejection opportunity cost (`Blocked-Signal Shadow R`),
     `MAR_R` ($\text{Annualized Net R} / \max(\text{MaxDD}_R, 1.0)$), `ExTop2_Net_R`, and 15-symbol median R.

  3. **Strictly Causal Milestone Cross-Sections (`t*` & Early Ignition `j+3, j+5, j+8`)**:
     Evaluated strictly on bars $t \in [j + 1, \text{exit\_idx} - 1]$ where the trade is alive at close of bar $t$:
     - First `+2.5R` causal lock (`milestone_25`): locks on the earliest bar $t^*$ hitting either
       - `T_CLOSE25`: $\text{close\_r}(t^*) \ge +2.50$ (closed firmly above `+2.5R`), or
       - `T_WICK25_REJ`: $\text{fav\_bar\_r}(t^*) \ge +2.50 \land \text{close\_r}(t^*) < +1.50$ (intrabar spike rejected).
       Mutually exclusive by construction and invariant to future bars $u > t^*$.
     - Auxiliary `+2.0R` causal lock (`milestone_20`): analogous `T_CLOSE20` ($\ge +2.00$) vs
       `T_WICK20_REJ` ($\text{fav\_bar\_r} \ge +2.00 \land \text{close\_r} < +1.20$) to diagnose `2.0R <= MFE < 3.0R` givebacks.

  4. **Layer 2 (`L2`): Read-Only Frozen Regime Discrete Tagging (`State × Bucket` Cross-Tabs)**:
     Reuses 6 frozen `quant_lib/regimes/` discrete labels at entry bar `j` and milestone bar `t*`:
     `casc_v2_stage`, `floor_5060_state`, `slow_corridor_tier`, `forefront_5_10_sync`, `tsoup_v4_state`,
     and `snr_atr_tick_tier` (`ATR14 / tick >= 15`), plus `puff_10_20_state` at `t*`.

  5. **External `Bucket_M`: Static `samples_pool.json` Coverage & Block-Category Audit**:
     Summarizes 15-symbol `positive_samples` vs `missed_or_blocked_samples` across branch pools,
     classifying misses into `I_Mechanism_Bug` vs `II_Filter_Or_Stage_Gate` and checking `D-74` window hits.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.forefront_ma_sync_fsm import v1 as ff_sync_v1
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (
    CASC_V2_STATE_NAMES,
    precompute_ma_cascade_v2_context,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.regimes.ma_puff_shrink_fsm import v1 as puff_v1
from quant_lib.regimes.turtle_soup_state import v4 as ts_v4
from quant_lib.regimes.twin_ma_floor_fsm import v1 as twin_floor_v1

VERSION = "1.0.0-auto-xray-abcd-m"

EXCLUDED_PRECIOUS_SYMBOLS: Tuple[str, ...] = (
    "KQ.i@SHFE.au",
    "KQ.i@SHFE.ag",
    "SHFE.au",
    "SHFE.ag",
    "XAUUSD",
    "XAGUSD",
)

BUCKET_A_INSTANT_STOP = "Bucket_A_InstantStop"
BUCKET_B_GIVEBACK = "Bucket_B_Giveback"
BUCKET_C_SLOT_ZOMBIE = "Bucket_C_SlotZombie"
BUCKET_D_FAT_TAIL = "Bucket_D_FatTail"
BUCKET_N_NORMAL = "Bucket_N_Normal"

BUCKET_ORDER: Tuple[str, ...] = (
    BUCKET_A_INSTANT_STOP,
    BUCKET_B_GIVEBACK,
    BUCKET_C_SLOT_ZOMBIE,
    BUCKET_D_FAT_TAIL,
    BUCKET_N_NORMAL,
)

MILESTONE_NONE = "NONE"
MILESTONE_CLOSE25 = "T_CLOSE25"
MILESTONE_WICK25_REJ = "T_WICK25_REJ"
MILESTONE_CLOSE20 = "T_CLOSE20"
MILESTONE_WICK20_REJ = "T_WICK20_REJ"

EARLY_CHECKPOINTS: Tuple[int, ...] = (3, 5, 8)


def is_excluded_precious_symbol(symbol: str) -> bool:
    """Return True if symbol belongs to globally excluded precious metals (`au` / `ag`)."""
    s = str(symbol or "").strip()
    if not s:
        return False
    if s in EXCLUDED_PRECIOUS_SYMBOLS:
        return True
    s_low = s.lower()
    for pfx in ("@shfe.au", "@shfe.ag", "shfe.au", "shfe.ag", "xauusd", "xagusd"):
        if pfx in s_low:
            tail = s_low.split(pfx, 1)[1]
            if not tail or not tail[0].isalpha():
                return True
    return False


def extract_causal_holding_trajectory(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    j_entry: int,
    exit_idx: int,
    side: int,
    entry_price: float,
    risk_denom: float,
    *,
    exit_reason: str = "",
) -> Dict[str, Any]:
    """Compute strictly causal holding MFE/MAE, early ignition (`j+3/5/8`), and mutually exclusive `t*` milestones.

    Crucial Zero-Lookahead Guarantees:
      1. Milestones `t*_close25` / `t*_wick25_rej` (and `+2.0R` counterparts) are evaluated ONLY on bars
         `t` where `j_entry < t < exit_idx` (the position is still open at close of bar `t`), and lock
         irreversibly at the FIRST bar meeting either condition — truncating bars `> t*` produces `0` diff.
      2. On the exit bar `t == exit_idx`, if `exit_reason` starts with `"sl"` (stopped out intrabar),
         favorable excursion of bar `exit_idx` is NOT credited, matching `core_v1` / `stre` conservative ordering.
    """
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    if not (math.isfinite(risk_denom) and risk_denom > 0.0):
        raise ValueError(f"risk_denom must be positive finite, got {risk_denom!r}")

    o_arr = np.asarray(o, dtype=np.float64)
    h_arr = np.asarray(h, dtype=np.float64)
    l_arr = np.asarray(l, dtype=np.float64)
    c_arr = np.asarray(c, dtype=np.float64)
    n = len(c_arr)

    j_e = max(0, min(int(j_entry), n - 1))
    i_x = max(j_e, min(int(exit_idx), n - 1))
    ep = float(entry_price)
    r0 = float(risk_denom)
    rsn_low = str(exit_reason or "").strip().lower()
    stopped_intrabar = rsn_low.startswith("sl")

    best_fav_r = 0.0
    worst_adv_r = 0.0

    m25_type = MILESTONE_NONE
    m25_idx: Optional[int] = None
    m25_close_r: Optional[float] = None
    m25_fav_bar_r: Optional[float] = None

    m20_type = MILESTONE_NONE
    m20_idx: Optional[int] = None
    m20_close_r: Optional[float] = None
    m20_fav_bar_r: Optional[float] = None

    early_snaps: Dict[int, Dict[str, Any]] = {}

    for cur_i in range(j_e + 1, i_x + 1):
        if side == 1:
            fav_bar_r = (float(h_arr[cur_i]) - ep) / r0
            adv_bar_r = (float(l_arr[cur_i]) - ep) / r0
            close_r = (float(c_arr[cur_i]) - ep) / r0
            open_r = (float(o_arr[cur_i]) - ep) / r0
        else:
            fav_bar_r = (ep - float(l_arr[cur_i])) / r0
            adv_bar_r = (ep - float(h_arr[cur_i])) / r0
            close_r = (ep - float(c_arr[cur_i])) / r0
            open_r = (ep - float(o_arr[cur_i])) / r0

        if cur_i == i_x and stopped_intrabar:
            if open_r > best_fav_r and rsn_low != "sl_gap":
                pass
            if adv_bar_r < worst_adv_r:
                worst_adv_r = adv_bar_r
            break

        if fav_bar_r > best_fav_r:
            best_fav_r = fav_bar_r
        if adv_bar_r < worst_adv_r:
            worst_adv_r = adv_bar_r

        # Alive-at-close checkpoints & milestones require cur_i < i_x
        if cur_i < i_x:
            k_rel = cur_i - j_e
            if k_rel in EARLY_CHECKPOINTS:
                early_snaps[k_rel] = {
                    "bar_idx": int(cur_i),
                    "mfe_k_r": round(float(best_fav_r), 6),
                    "mae_k_r": round(float(worst_adv_r), 6),
                    "close_k_r": round(float(close_r), 6),
                }

            if m25_type == MILESTONE_NONE:
                if close_r >= 2.50:
                    m25_type = MILESTONE_CLOSE25
                    m25_idx = int(cur_i)
                    m25_close_r = float(close_r)
                    m25_fav_bar_r = float(fav_bar_r)
                elif fav_bar_r >= 2.50 and close_r < 1.50:
                    m25_type = MILESTONE_WICK25_REJ
                    m25_idx = int(cur_i)
                    m25_close_r = float(close_r)
                    m25_fav_bar_r = float(fav_bar_r)

            if m20_type == MILESTONE_NONE:
                if close_r >= 2.00:
                    m20_type = MILESTONE_CLOSE20
                    m20_idx = int(cur_i)
                    m20_close_r = float(close_r)
                    m20_fav_bar_r = float(fav_bar_r)
                elif fav_bar_r >= 2.00 and close_r < 1.20:
                    m20_type = MILESTONE_WICK20_REJ
                    m20_idx = int(cur_i)
                    m20_close_r = float(close_r)
                    m20_fav_bar_r = float(fav_bar_r)

    if best_fav_r < 1.00:
        mfe_band = "MFE_lt_1.0R"
    elif best_fav_r < 2.00:
        mfe_band = "MFE_1.0_to_2.0R"
    elif best_fav_r < 2.50:
        mfe_band = "MFE_2.0_to_2.5R"
    elif best_fav_r < 3.00:
        mfe_band = "MFE_2.5_to_3.0R"
    else:
        mfe_band = "MFE_ge_3.0R"

    return {
        "bars_held": int(i_x - j_e),
        "mfe_r": float(max(0.0, best_fav_r)),
        "mae_r": float(min(0.0, worst_adv_r)),
        "mfe_band": mfe_band,
        "milestone_25_type": m25_type,
        "milestone_25_idx": m25_idx,
        "milestone_25_close_r": round(m25_close_r, 6) if m25_close_r is not None else None,
        "milestone_25_fav_bar_r": round(m25_fav_bar_r, 6) if m25_fav_bar_r is not None else None,
        "milestone_20_type": m20_type,
        "milestone_20_idx": m20_idx,
        "milestone_20_close_r": round(m20_close_r, 6) if m20_close_r is not None else None,
        "milestone_20_fav_bar_r": round(m20_fav_bar_r, 6) if m20_fav_bar_r is not None else None,
        "early_ignition": early_snaps,
    }


def classify_closed_trades_abcd(
    closed_trades: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Assign mutually exclusive & exhaustive `{A, B, C, D, N}` buckets to closed trades.

    Each input trade dict must expose:
      - `net_2t_r`: float
      - `mfe_r`: float (defaults to `max(0.0, net_2t_r)` ONLY when intrabar MFE is unavailable, flagged via `mfe_exact=False`)
      - `bars_held`: int
    Returns shallow copies with `bucket`, `is_top5pct`, and `mfe_exact` populated.
    """
    n = len(closed_trades)
    if n == 0:
        return []

    top5_quota = max(1, int(math.ceil(0.05 * n)))
    ranked_indices = sorted(
        range(n),
        key=lambda idx: (
            float(closed_trades[idx]["net_2t_r"]),
            -int(closed_trades[idx].get("entry_close_ts", closed_trades[idx].get("entry_ts", idx))),
            -idx,
        ),
        reverse=True,
    )
    top5_set = {
        idx for idx in ranked_indices[:top5_quota] if float(closed_trades[idx]["net_2t_r"]) > 0.30
    }

    out: List[Dict[str, Any]] = []
    for idx, tr in enumerate(closed_trades):
        r2t = float(tr["net_2t_r"])
        has_mfe = tr.get("mfe_r") is not None and math.isfinite(float(tr["mfe_r"]))
        mfe_v = float(tr["mfe_r"]) if has_mfe else max(0.0, r2t)
        bh = int(tr.get("bars_held", 0))
        in_top5 = idx in top5_set

        if r2t >= 4.00 or in_top5:
            bkt = BUCKET_D_FAT_TAIL
        elif r2t <= -0.80 and mfe_v < 0.50:
            bkt = BUCKET_A_INSTANT_STOP
        elif mfe_v >= 2.50 and r2t <= 0.30:
            bkt = BUCKET_B_GIVEBACK
        elif bh >= 20 and mfe_v < 1.00 and r2t <= 0.20:
            bkt = BUCKET_C_SLOT_ZOMBIE
        else:
            bkt = BUCKET_N_NORMAL

        rec = dict(tr)
        rec["mfe_r"] = float(mfe_v)
        rec["mfe_exact"] = bool(has_mfe)
        rec["is_top5pct"] = bool(in_top5)
        rec["bucket"] = bkt
        out.append(rec)
    return out


def simulate_cap_freebe_with_shadow(
    candidates: Sequence[Dict[str, Any]],
    *,
    cap_freebe: int = 8,
    per_symbol_k1: bool = False,
    strict_same_close_busy: bool = False,
) -> Dict[str, Any]:
    """Stream candidates under `Cap_FreeBE` and compute `Blocked-Signal Shadow R` attribution.

    Candidate dicts require:
      `sym`, `tf`, `side`, `entry_close_ts`, `exit_close_ts`, `breakeven_close_ts` (or None),
      `net_2t_r`, `mfe_r`, `bars_held` (plus optional `weight_r`, `tf_prio`).
    """
    ordered = sorted(
        enumerate(candidates),
        key=lambda pair: (
            int(pair[1]["entry_close_ts"]),
            int(pair[1].get("book_prio", 0)),
            int(pair[1].get("tf_prio", 99)),
            str(pair[1]["sym"]),
            str(pair[1].get("tf", "")),
            int(pair[1].get("side", 0)),
            pair[0],
        ),
    )

    accepted: List[Dict[str, Any]] = []
    rejected_cap: List[Dict[str, Any]] = []
    rejected_sym_k1: List[Dict[str, Any]] = []
    # Active item: [acc_pos_index, sym, exit_close_ts, breakeven_close_ts]
    active: List[Tuple[int, str, int, Optional[int]]] = []
    crowded_pro_rata_r: List[float] = []
    crowded_count: List[float] = []

    for _, cand in ordered:
        ent_ts = int(cand["entry_close_ts"])
        sym = str(cand["sym"])
        if strict_same_close_busy:
            active = [a for a in active if a[2] >= ent_ts]
            unfree = [a for a in active if not (a[3] is not None and int(a[3]) < ent_ts)]
        else:
            active = [a for a in active if a[2] > ent_ts]
            unfree = [a for a in active if (a[3] is None or int(a[3]) > ent_ts)]
        if per_symbol_k1 and any(a[1] == sym for a in unfree):
            rejected_sym_k1.append(dict(cand))
            continue

        if len(unfree) >= cap_freebe:
            rej_copy = dict(cand)
            rejected_cap.append(rej_copy)
            r_rej = float(cand["net_2t_r"]) * float(cand.get("weight_r", 1.0))
            share = 1.0 / float(len(unfree))
            for acc_idx, _, _, _ in unfree:
                crowded_pro_rata_r[acc_idx] += r_rej * share
                crowded_count[acc_idx] += share
            continue

        acc_idx = len(accepted)
        acc_copy = dict(cand)
        accepted.append(acc_copy)
        crowded_pro_rata_r.append(0.0)
        crowded_count.append(0.0)
        be_ts = int(cand["breakeven_close_ts"]) if cand.get("breakeven_close_ts") is not None else None
        active.append((acc_idx, sym, int(cand["exit_close_ts"]), be_ts))

    classified_acc = classify_closed_trades_abcd(accepted)
    for i, rec in enumerate(classified_acc):
        rec["shadow_crowded_n"] = round(float(crowded_count[i]), 4)
        rec["shadow_crowded_2t_r"] = round(float(crowded_pro_rata_r[i]), 4)

    rej_r_vals = [float(x["net_2t_r"]) * float(x.get("weight_r", 1.0)) for x in rejected_cap]
    shadow_by_bucket: Dict[str, Dict[str, Any]] = {}
    for bkt in BUCKET_ORDER:
        sub = [r for r in classified_acc if r["bucket"] == bkt]
        shadow_by_bucket[bkt] = {
            "holder_n": len(sub),
            "crowded_equiv_signals": round(sum(float(r["shadow_crowded_n"]) for r in sub), 2),
            "crowded_shadow_sum_2t_r": round(sum(float(r["shadow_crowded_2t_r"]) for r in sub), 2),
        }

    return {
        "cap_freebe": int(cap_freebe),
        "candidate_n": len(candidates),
        "accepted_trades": classified_acc,
        "rejected_by_cap_n": len(rejected_cap),
        "rejected_by_sym_k1_n": len(rejected_sym_k1),
        "blocked_signal_sum_2t_r": round(sum(rej_r_vals), 2),
        "blocked_signal_avg_2t_r": round(sum(rej_r_vals) / len(rej_r_vals), 4) if rej_r_vals else 0.0,
        "blocked_signal_pos_pct": round(100.0 * sum(1 for v in rej_r_vals if v > 0.0) / len(rej_r_vals), 2)
        if rej_r_vals
        else 0.0,
        "shadow_crowding_by_holder_bucket": shadow_by_bucket,
    }


def _compute_curve_dd_and_mar(
    closed_trades: Sequence[Dict[str, Any]],
    *,
    span_years: Optional[float] = None,
) -> Dict[str, float]:
    if not closed_trades:
        return {"max_dd_r": 0.0, "span_years": 0.0, "ann_net_r": 0.0, "mar_r": 0.0}

    ordered = sorted(
        closed_trades,
        key=lambda r: (
            int(r.get("exit_close_ts", r.get("entry_close_ts", 0))),
            str(r.get("sym", "")),
            str(r.get("tf", "")),
        ),
    )
    eq = 0.0
    pk = 0.0
    max_dd = 0.0
    for tr in ordered:
        w = float(tr.get("weight_r", 1.0))
        eq += float(tr["net_2t_r"]) * w
        if eq > pk:
            pk = eq
        dd = pk - eq
        if dd > max_dd:
            max_dd = dd

    if span_years is None:
        t_min = min(int(r.get("entry_close_ts", 0)) for r in ordered)
        t_max = max(int(r.get("exit_close_ts", r.get("entry_close_ts", 0))) for r in ordered)
        yrs = max((t_max - t_min) / (365.25 * 86400.0), 1.0 / 12.0) if t_max > t_min else 1.0
    else:
        yrs = max(float(span_years), 1.0 / 12.0)

    ann_r = eq / yrs
    mar_r = ann_r / max(max_dd, 1.0)
    return {
        "max_dd_r": round(float(max_dd), 2),
        "span_years": round(float(yrs), 4),
        "ann_net_r": round(float(ann_r), 2),
        "mar_r": round(float(mar_r), 3),
    }


def build_l1_ledger_report(
    raw_trades: Sequence[Dict[str, Any]],
    *,
    universe_symbols: Optional[Sequence[str]] = None,
    span_years: Optional[float] = None,
    top_pain_k: int = 10,
) -> Dict[str, Any]:
    """Build complete Layer-1 `ABCD` ledger summary with exact `0.00R` reconciliation & 15-symbol breadth."""
    excluded_auag_n = 0
    filtered: List[Dict[str, Any]] = []
    for tr in raw_trades:
        sym = str(tr.get("sym", tr.get("symbol", "")))
        if is_excluded_precious_symbol(sym):
            excluded_auag_n += 1
            continue
        rec = dict(tr)
        rec["sym"] = sym
        filtered.append(rec)

    classified = classify_closed_trades_abcd(filtered)
    n_tot = len(classified)
    w_r = [float(r["net_2t_r"]) * float(r.get("weight_r", 1.0)) for r in classified]
    total_r = sum(w_r)
    wins = [v for v in w_r if v > 0.0]
    losses = [-v for v in w_r if v < 0.0]
    pf = (sum(wins) / sum(losses)) if losses else (99.0 if wins else 0.0)

    buckets_summary: Dict[str, Dict[str, Any]] = {}
    sum_bkt_n = 0
    sum_bkt_r_raw = 0.0
    for bkt in BUCKET_ORDER:
        sub = [r for r in classified if r["bucket"] == bkt]
        sub_r = [float(r["net_2t_r"]) * float(r.get("weight_r", 1.0)) for r in sub]
        s_r = sum(sub_r)
        sum_bkt_n += len(sub)
        sum_bkt_r_raw += s_r
        buckets_summary[bkt] = {
            "n": len(sub),
            "share_pct": round(100.0 * len(sub) / n_tot, 2) if n_tot else 0.0,
            "sum_2t_r": round(s_r, 2),
            "avg_2t_r": round(s_r / len(sub), 4) if sub else 0.0,
            "avg_mfe_r": round(sum(float(r["mfe_r"]) for r in sub) / len(sub), 3) if sub else 0.0,
            "avg_bars_held": round(sum(int(r.get("bars_held", 0)) for r in sub) / len(sub), 1) if sub else 0.0,
        }

    reconcile_n_diff = int(sum_bkt_n - n_tot)
    reconcile_r_diff = round(abs(sum_bkt_r_raw - total_r), 8)
    assert reconcile_n_diff == 0, f"Bucket count mismatch: {sum_bkt_n} != {n_tot}"
    assert reconcile_r_diff < 1e-6, f"Bucket R sum mismatch: {sum_bkt_r_raw} vs {total_r}"

    # 15-symbol breadth (include 0.0R symbols if universe_symbols supplied)
    sym_r_map: Dict[str, float] = {}
    if universe_symbols:
        for s in universe_symbols:
            if not is_excluded_precious_symbol(s):
                sym_r_map[str(s)] = 0.0
    for r in classified:
        s = str(r["sym"])
        sym_r_map[s] = sym_r_map.get(s, 0.0) + float(r["net_2t_r"]) * float(r.get("weight_r", 1.0))

    sym_vals_sorted = sorted(sym_r_map.items(), key=lambda kv: kv[1], reverse=True)
    ex_top2_r = sum(v for _, v in sym_vals_sorted[2:]) if len(sym_vals_sorted) > 2 else 0.0
    sym_median_r = float(np.median([v for _, v in sym_vals_sorted])) if sym_vals_sorted else 0.0
    pos_sym_n = sum(1 for _, v in sym_vals_sorted if v > 0.0)

    # TF breakdown & Symbol×TF bleed matrix
    tf_map: Dict[str, List[float]] = {}
    sym_tf_map: Dict[str, float] = {}
    for r in classified:
        tf = str(r.get("tf", r.get("micro_tf", "NA")))
        rv = float(r["net_2t_r"]) * float(r.get("weight_r", 1.0))
        tf_map.setdefault(tf, []).append(rv)
        key_st = f"{r['sym']}|{tf}"
        sym_tf_map[key_st] = sym_tf_map.get(key_st, 0.0) + rv

    by_tf = {
        tf: {
            "n": len(vals),
            "sum_2t_r": round(sum(vals), 2),
            "avg_2t_r": round(sum(vals) / len(vals), 4),
            "wr_pct": round(100.0 * sum(1 for x in vals if x > 0.0) / len(vals), 2),
        }
        for tf, vals in sorted(tf_map.items())
    }
    worst_sym_tf = [
        {"sym_tf": k, "sum_2t_r": round(v, 2)}
        for k, v in sorted(sym_tf_map.items(), key=lambda kv: kv[1])[:top_pain_k]
    ]

    # H1 / H2 split if year_bucket present
    h1_r = sum(
        float(r["net_2t_r"]) * float(r.get("weight_r", 1.0))
        for r in classified
        if r.get("year_bucket") == "H1_2025"
    )
    h2_r = sum(
        float(r["net_2t_r"]) * float(r.get("weight_r", 1.0))
        for r in classified
        if r.get("year_bucket") == "H2_2026"
    )

    # MFE band & 2.0R..3.0R giveback special lens
    mfe_band_stats: Dict[str, Dict[str, Any]] = {}
    for band in ("MFE_lt_1.0R", "MFE_1.0_to_2.0R", "MFE_2.0_to_2.5R", "MFE_2.5_to_3.0R", "MFE_ge_3.0R"):
        sub = [r for r in classified if r.get("mfe_band") == band]
        if not sub:
            mfe_band_stats[band] = {"n": 0, "sum_2t_r": 0.0, "avg_2t_r": 0.0, "giveback_le_030r_n": 0}
            continue
        sr = sum(float(r["net_2t_r"]) for r in sub)
        gb_n = sum(1 for r in sub if float(r["net_2t_r"]) <= 0.30)
        mfe_band_stats[band] = {
            "n": len(sub),
            "sum_2t_r": round(sr, 2),
            "avg_2t_r": round(sr / len(sub), 4),
            "giveback_le_030r_n": int(gb_n),
            "giveback_le_030r_pct": round(100.0 * gb_n / len(sub), 2),
        }

    # Top pain trades (Bucket A worst net_2t_r & Bucket B largest (mfe_r - net_2t_r) giveback)
    pain_a = sorted(
        [r for r in classified if r["bucket"] == BUCKET_A_INSTANT_STOP],
        key=lambda r: float(r["net_2t_r"]),
    )[:top_pain_k]
    pain_b = sorted(
        [r for r in classified if r["bucket"] == BUCKET_B_GIVEBACK],
        key=lambda r: float(r["mfe_r"]) - float(r["net_2t_r"]),
        reverse=True,
    )[:top_pain_k]

    def _slim_pain(r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "sym": r["sym"],
            "tf": r.get("tf", r.get("micro_tf", "")),
            "side": int(r.get("side", 0)),
            "entry_dt": r.get("entry_dt", r.get("trigger_dt", r.get("entry_close_ts"))),
            "bars_held": int(r.get("bars_held", 0)),
            "mfe_r": round(float(r["mfe_r"]), 3),
            "net_2t_r": round(float(r["net_2t_r"]), 3),
            "giveback_r": round(float(r["mfe_r"]) - float(r["net_2t_r"]), 3),
            "exit_reason": str(r.get("exit_reason", "")),
            "milestone_25_type": r.get("milestone_25_type", MILESTONE_NONE),
        }

    dd_mar = _compute_curve_dd_and_mar(classified, span_years=span_years)

    return {
        "version": VERSION,
        "excluded_auag_count": int(excluded_auag_n),
        "n_closed": int(n_tot),
        "wr_2t_pct": round(100.0 * len(wins) / n_tot, 2) if n_tot else 0.0,
        "pf_2t": round(float(pf), 3),
        "sum_2t_r": round(float(total_r), 2),
        "avg_2t_r": round(float(total_r / n_tot), 4) if n_tot else 0.0,
        "h1_2025_2t_r": round(float(h1_r), 2),
        "h2_2026_2t_r": round(float(h2_r), 2),
        **dd_mar,
        "breadth_15sym": {
            "n_symbols": len(sym_vals_sorted),
            "pos_symbols_n": int(pos_sym_n),
            "ex_top2_sum_2t_r": round(float(ex_top2_r), 2),
            "symbol_median_2t_r": round(float(sym_median_r), 2),
            "top2_symbols": [{"sym": k, "sum_2t_r": round(v, 2)} for k, v in sym_vals_sorted[:2]],
            "bottom3_symbols": [{"sym": k, "sum_2t_r": round(v, 2)} for k, v in sym_vals_sorted[-3:]],
            "per_symbol_2t_r": {k: round(v, 2) for k, v in sym_vals_sorted},
        },
        "reconciliation": {
            "sum_bucket_n": int(sum_bkt_n),
            "n_diff": int(reconcile_n_diff),
            "r_abs_diff": float(reconcile_r_diff),
            "exact_zero_diff": bool(reconcile_n_diff == 0 and reconcile_r_diff < 1e-6),
        },
        "buckets": buckets_summary,
        "mfe_bands": mfe_band_stats,
        "by_tf": by_tf,
        "worst_sym_tf": worst_sym_tf,
        "top_pain_bucket_a": [_slim_pain(r) for r in pain_a],
        "top_pain_bucket_b": [_slim_pain(r) for r in pain_b],
        "classified_trades": classified,
    }


def precompute_l2_frozen_regime_tags(
    o: Sequence[float] | np.ndarray,
    h: Sequence[float] | np.ndarray,
    l: Sequence[float] | np.ndarray,
    c: Sequence[float] | np.ndarray,
    tick: float,
    *,
    shared_sctx: Optional[Dict[str, Any]] = None,
    shared_cctx_v2: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute read-only discrete tags from frozen `quant_lib/regimes/` modules on `(o, h, l, c)`."""
    o_f = np.asarray(o, dtype=np.float64)
    h_f = np.asarray(h, dtype=np.float64)
    l_f = np.asarray(l, dtype=np.float64)
    c_f = np.asarray(c, dtype=np.float64)
    tk = float(tick) if (math.isfinite(tick) and tick > 0.0) else 1.0

    sctx = shared_sctx if shared_sctx is not None else precompute_four_layer_stack_v2_context(o_f, h_f, l_f, c_f)
    cctx = (
        shared_cctx_v2
        if shared_cctx_v2 is not None
        else precompute_ma_cascade_v2_context(o_f, h_f, l_f, c_f, shared_stack_v2_ctx=sctx, include_ablations=False)
    )
    casc_by_side = {
        1: scan_ma_cascade_v2_for_side(cctx, 1, formulation="F2_TriGenesis_FluxAndBridge"),
        -1: scan_ma_cascade_v2_for_side(cctx, -1, formulation="F2_TriGenesis_FluxAndBridge"),
    }

    tf5060_ctx = twin_floor_v1.precompute_twin_floor_context(o_f, h_f, l_f, c_f, pair=(50, 60))
    tf5060_by_side = {
        1: twin_floor_v1.scan_twin_floor_for_side(tf5060_ctx, 1),
        -1: twin_floor_v1.scan_twin_floor_for_side(tf5060_ctx, -1),
    }

    ff_ctx = ff_sync_v1.precompute_forefront_sync_context(o_f, h_f, l_f, c_f, periods=(3, 5, 10, 20, 35))
    ff_102035 = {
        1: ff_sync_v1.scan_forefront_sync_for_side(ff_ctx, 1, triad="10_20_35"),
        -1: ff_sync_v1.scan_forefront_sync_for_side(ff_ctx, -1, triad="10_20_35"),
    }

    ts4_ctx = ts_v4.precompute_turtle_soup_v4(o_f, h_f, l_f, c_f)

    puff_ctx = puff_v1.precompute_ma_puff_shrink_context(o_f, h_f, l_f, c_f)
    puff_1020_by_side = {
        1: puff_v1.scan_ma_puff_shrink_for_side(puff_ctx, 1, pair=(10, 20)),
        -1: puff_v1.scan_ma_puff_shrink_for_side(puff_ctx, -1, pair=(10, 20)),
    }
    puff_510_by_side = {
        1: puff_v1.scan_ma_puff_shrink_for_side(puff_ctx, 1, pair=(5, 10)),
        -1: puff_v1.scan_ma_puff_shrink_for_side(puff_ctx, -1, pair=(5, 10)),
    }

    atr14 = tf5060_ctx["atr14"]
    snr_ticks = np.where(np.isfinite(atr14) & (atr14 > 0.0), atr14 / tk, np.nan)

    return {
        "n": len(c_f),
        "tick": tk,
        "casc_by_side": casc_by_side,
        "tf5060_by_side": tf5060_by_side,
        "ff_102035": ff_102035,
        "ts4_ctx": ts4_ctx,
        "puff_510_by_side": puff_510_by_side,
        "puff_1020_by_side": puff_1020_by_side,
        "snr_ticks": snr_ticks,
    }


_FF_STATE_LABELS: Dict[int, str] = {
    0: "FF0_WARMUP",
    1: "FF1_FULL_SYNC",
    2: "FF2_TURN_EXPAND",
    3: "FF3_MILD_DESYNC",
    4: "FF4_HARD_DESYNC",
}

_FLOOR_STATE_LABELS: Dict[int, str] = {
    0: "FL0_IDLE",
    1: "FL1_TURN_FLOOR",
    2: "FL2_CRUISE_FLOOR",
}

_PUFF_STATE_LABELS: Dict[int, str] = {
    0: "PF0_IDLE",
    1: "PF1_PUFF_EXPAND",
    2: "PF2_SHRINK_HOLD",
    3: "PF3_REEXPAND_C2",
    4: "PF4_DEEP_EXHAUST",
}


def tag_bar_l2_frozen_regimes(
    l2_ctx: Dict[str, Any],
    bar_idx: int,
    side: int,
) -> Dict[str, str]:
    """Read-only discrete frozen-regime snapshot at causal index `bar_idx` for direction `side`."""
    n = int(l2_ctx["n"])
    idx = max(0, min(int(bar_idx), n - 1))
    sd = 1 if int(side) >= 0 else -1
    opp = -sd

    c_self = l2_ctx["casc_by_side"][sd]
    c_opp = l2_ctx["casc_by_side"][opp]
    st_code = int(c_self["cascade_state"][idx])
    casc_lbl = CASC_V2_STATE_NAMES.get(st_code, f"CSV2_{st_code}")
    if bool(c_self["is_late_exhaust"][idx]):
        exhaust_lbl = "LATE_EXHAUST_ON"
    elif bool(c_self["in_unbroken_coil"][idx]) or bool(c_opp["in_unbroken_coil"][idx]):
        exhaust_lbl = "UNBROKEN_BOX_COIL"
    else:
        exhaust_lbl = "CLEAN_NON_EXHAUST"

    # Slow floor tier (50/60 & 120/168)
    fl5060_self = int(l2_ctx["tf5060_by_side"][sd]["state"][idx])
    fl5060_opp = int(l2_ctx["tf5060_by_side"][opp]["state"][idx])
    if fl5060_opp >= 1 and fl5060_self == 0:
        floor_5060_lbl = "FL_OPP_5060_COUNTER"
    else:
        floor_5060_lbl = _FLOOR_STATE_LABELS.get(fl5060_self, f"FL_{fl5060_self}")

    if bool(c_self["is_t3_grand_120168"][idx]):
        slow_corridor_lbl = "CORR_T3_120168_SELF"
    elif bool(c_self["is_t25_bridge_60120"][idx]):
        slow_corridor_lbl = "CORR_T25_60120_BRIDGE"
    elif bool(c_opp["is_t3_grand_120168"][idx]) or bool(c_opp["is_t25_bridge_60120"][idx]):
        slow_corridor_lbl = "CORR_OPP_60_168_PRESS"
    else:
        slow_corridor_lbl = "CORR_NEUTRAL_PRE_BRIDGE"

    # Forefront 5-10 sync state
    ff_arr = l2_ctx["ff_102035"][sd]["modes"]["F1_ForefrontPress_Desync"]
    ff_code = int(ff_arr[idx]) if 0 <= idx < len(ff_arr) else 0
    ff_lbl = _FF_STATE_LABELS.get(ff_code, f"FF_{ff_code}")

    # Turtle Soup v4 state
    ts_lbl = str(ts_v4.classify_ts_v4_same_tf(l2_ctx["ts4_ctx"], "F3_Combo_SpoonOrHollow", idx, sd))

    # SNR ATR14 / tick tier
    snr_v = float(l2_ctx["snr_ticks"][idx]) if np.isfinite(l2_ctx["snr_ticks"][idx]) else 0.0
    if snr_v < 15.0:
        snr_lbl = "SNR_lt_15t_HighFriction"
    elif snr_v < 30.0:
        snr_lbl = "SNR_15_to_30t_Mid"
    else:
        snr_lbl = "SNR_ge_30t_LowFriction"

    # Puff-shrink breathing state (useful at t* milestone)
    pf510_code = int(l2_ctx["puff_510_by_side"][sd]["state_b"][idx])
    pf1020_code = int(l2_ctx["puff_1020_by_side"][sd]["state_b"][idx])

    return {
        "casc_v2_stage": casc_lbl,
        "casc_coil_exhaust": exhaust_lbl,
        "floor_5060_state": floor_5060_lbl,
        "slow_corridor_tier": slow_corridor_lbl,
        "forefront_5_10_sync": ff_lbl,
        "tsoup_v4_state": ts_lbl,
        "snr_atr_tick_tier": snr_lbl,
        "puff_5_10_state": _PUFF_STATE_LABELS.get(pf510_code, f"PF_{pf510_code}"),
        "puff_10_20_state": _PUFF_STATE_LABELS.get(pf1020_code, f"PF_{pf1020_code}"),
    }


def _crosstab_tag_vs_buckets(
    classified_trades: Sequence[Dict[str, Any]],
    tag_dict_field: str,
    tag_key: str,
) -> Dict[str, Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for tr in classified_trades:
        td = tr.get(tag_dict_field)
        if not isinstance(td, dict) or tag_key not in td:
            continue
        lbl = str(td[tag_key])
        groups.setdefault(lbl, []).append(tr)

    out: Dict[str, Dict[str, Any]] = {}
    for lbl, sub in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        n = len(sub)
        vals = [float(r["net_2t_r"]) * float(r.get("weight_r", 1.0)) for r in sub]
        sr = sum(vals)
        b_counts = {b: 0 for b in BUCKET_ORDER}
        b_sums = {b: 0.0 for b in BUCKET_ORDER}
        for r in sub:
            bk = str(r["bucket"])
            b_counts[bk] += 1
            b_sums[bk] += float(r["net_2t_r"]) * float(r.get("weight_r", 1.0))
        out[lbl] = {
            "n": n,
            "sum_2t_r": round(sr, 2),
            "avg_2t_r": round(sr / n, 4),
            "wr_2t_pct": round(100.0 * sum(1 for x in vals if x > 0.0) / n, 2),
            "bucket_A_pct": round(100.0 * b_counts[BUCKET_A_INSTANT_STOP] / n, 2),
            "bucket_B_pct": round(100.0 * b_counts[BUCKET_B_GIVEBACK] / n, 2),
            "bucket_C_pct": round(100.0 * b_counts[BUCKET_C_SLOT_ZOMBIE] / n, 2),
            "bucket_D_pct": round(100.0 * b_counts[BUCKET_D_FAT_TAIL] / n, 2),
            "bucket_counts": b_counts,
            "bucket_sum_2t_r": {k: round(v, 2) for k, v in b_sums.items()},
        }
    return out


def build_l2_regime_crosstab_report(
    classified_trades: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Aggregate deterministic `State × {A, B, C, D, N}` cross-tabs at entry `j` and milestone `t*`."""
    entry_keys = (
        "casc_v2_stage",
        "casc_coil_exhaust",
        "floor_5060_state",
        "slow_corridor_tier",
        "forefront_5_10_sync",
        "tsoup_v4_state",
        "snr_atr_tick_tier",
    )
    entry_crosstabs = {
        k: _crosstab_tag_vs_buckets(classified_trades, "l2_entry_tags", k) for k in entry_keys
    }

    # Milestone 2.5R split: T_CLOSE25 vs T_WICK25_REJ
    m25_summary: Dict[str, Any] = {}
    for mtype in (MILESTONE_CLOSE25, MILESTONE_WICK25_REJ):
        sub = [r for r in classified_trades if r.get("milestone_25_type") == mtype]
        if not sub:
            m25_summary[mtype] = {"n": 0}
            continue
        sr = sum(float(r["net_2t_r"]) for r in sub)
        b_cnt = {b: sum(1 for r in sub if r["bucket"] == b) for b in BUCKET_ORDER}
        m25_summary[mtype] = {
            "n": len(sub),
            "sum_2t_r": round(sr, 2),
            "avg_2t_r": round(sr / len(sub), 4),
            "giveback_B_pct": round(100.0 * b_cnt[BUCKET_B_GIVEBACK] / len(sub), 2),
            "fattail_D_pct": round(100.0 * b_cnt[BUCKET_D_FAT_TAIL] / len(sub), 2),
            "bucket_counts": b_cnt,
            "by_slow_corridor": _crosstab_tag_vs_buckets(sub, "l2_m25_tags", "slow_corridor_tier"),
            "by_puff_5_10": _crosstab_tag_vs_buckets(sub, "l2_m25_tags", "puff_5_10_state"),
            "by_puff_10_20": _crosstab_tag_vs_buckets(sub, "l2_m25_tags", "puff_10_20_state"),
            "by_casc_exhaust": _crosstab_tag_vs_buckets(sub, "l2_m25_tags", "casc_coil_exhaust"),
        }

    # Milestone 2.0R split + specifically `2.0R <= MFE < 3.0R` subset (for orbit_rail_exit_v3 verdict!)
    m20_to_30_sub = [
        r for r in classified_trades if 2.00 <= float(r.get("mfe_r", 0.0)) < 3.00
    ]
    m20_30_r = sum(float(r["net_2t_r"]) for r in m20_to_30_sub)
    m20_30_le03 = [r for r in m20_to_30_sub if float(r["net_2t_r"]) <= 0.30]
    m20_summary = {
        "mfe_20_to_30_total_n": len(m20_to_30_sub),
        "mfe_20_to_30_sum_2t_r": round(m20_30_r, 2),
        "mfe_20_to_30_avg_2t_r": round(m20_30_r / len(m20_to_30_sub), 4) if m20_to_30_sub else 0.0,
        "mfe_20_to_30_giveback_le030_n": len(m20_30_le03),
        "mfe_20_to_30_giveback_le030_pct": round(
            100.0 * len(m20_30_le03) / len(m20_to_30_sub), 2
        )
        if m20_to_30_sub
        else 0.0,
        "m20_close20_n": sum(1 for r in classified_trades if r.get("milestone_20_type") == MILESTONE_CLOSE20),
        "m20_wick20_rej_n": sum(
            1 for r in classified_trades if r.get("milestone_20_type") == MILESTONE_WICK20_REJ
        ),
        "mfe_20_to_30_by_m20_type": {},
    }
    for mt20 in (MILESTONE_CLOSE20, MILESTONE_WICK20_REJ, MILESTONE_NONE):
        s20 = [r for r in m20_to_30_sub if r.get("milestone_20_type") == mt20]
        if s20:
            sr20 = sum(float(r["net_2t_r"]) for r in s20)
            gb20 = sum(1 for r in s20 if float(r["net_2t_r"]) <= 0.30)
            m20_summary["mfe_20_to_30_by_m20_type"][mt20] = {
                "n": len(s20),
                "sum_2t_r": round(sr20, 2),
                "avg_2t_r": round(sr20 / len(s20), 4),
                "giveback_le030_n": int(gb20),
                "giveback_le030_pct": round(100.0 * gb20 / len(s20), 2),
            }

    # Early ignition comparison (j+3, j+5, j+8 alive trades: Bucket C/A vs Bucket D)
    early_ignition_summary: Dict[str, Any] = {}
    for k_step in EARLY_CHECKPOINTS:
        by_bkt: Dict[str, Any] = {}
        for bkt in (BUCKET_A_INSTANT_STOP, BUCKET_C_SLOT_ZOMBIE, BUCKET_D_FAT_TAIL, BUCKET_N_NORMAL):
            alive = [
                r["early_ignition"][k_step]
                for r in classified_trades
                if r["bucket"] == bkt and isinstance(r.get("early_ignition"), dict) and k_step in r["early_ignition"]
            ]
            if alive:
                by_bkt[bkt] = {
                    "alive_n": len(alive),
                    "avg_close_k_r": round(sum(float(x["close_k_r"]) for x in alive) / len(alive), 4),
                    "avg_mfe_k_r": round(sum(float(x["mfe_k_r"]) for x in alive) / len(alive), 4),
                    "avg_mae_k_r": round(sum(float(x["mae_k_r"]) for x in alive) / len(alive), 4),
                    "pos_close_pct": round(
                        100.0 * sum(1 for x in alive if float(x["close_k_r"]) > 0.0) / len(alive), 2
                    ),
                }
        early_ignition_summary[f"j_plus_{k_step}"] = by_bkt

    return {
        "entry_crosstabs": entry_crosstabs,
        "milestone_25_crosstabs": m25_summary,
        "milestone_20_and_2to3r_lens": m20_summary,
        "early_ignition_summary": early_ignition_summary,
    }


_BUG_KEYWORDS: Tuple[str, ...] = (
    "inflated_atr",
    "atr14",
    "echo",
    "crown_ratio",
    "t0",
    "conflict",
    "flash",
    "闪退",
    "退窗",
    "漏算",
    "截断",
    "wick_expanded",
)


def _classify_miss_cause(item: Dict[str, Any]) -> str:
    txt = " ".join(
        str(item.get(k, ""))
        for k in ("block_reason", "blocked_reason", "cluster_hint", "role", "note", "scale_bucket")
    ).lower()
    for kw in _BUG_KEYWORDS:
        if kw in txt:
            return "Class_I_Mechanism_Or_Boundary_Bug"
    return "Class_II_Stage_Gate_Or_Missing_Route"


def audit_samples_pools_static(
    pool_paths: Sequence[Path],
    *,
    universe_15: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Static `Bucket_M` audit across `samples_pool.json` files (15-symbol scope vs out-of-scope)."""
    u15_set = set(universe_15) if universe_15 else None
    per_pool: List[Dict[str, Any]] = []
    tot_pos_15 = 0
    tot_miss_15 = 0
    tot_hneg_15 = 0
    tot_auag_skipped = 0
    tot_non_u15_other = 0
    miss_class_counts = {
        "Class_I_Mechanism_Or_Boundary_Bug": 0,
        "Class_II_Stage_Gate_Or_Missing_Route": 0,
    }
    miss_details_15: List[Dict[str, Any]] = []

    def _in_scope(contract: str) -> str:
        c_str = str(contract or "").strip()
        if is_excluded_precious_symbol(c_str):
            return "excluded_auag"
        if not c_str or "multi(" in c_str:
            return "in_15"
        if u15_set is not None:
            if c_str in u15_set:
                return "in_15"
            # Map specific delivery contract like DCE.p2701 -> KQ.i@DCE.p
            for u_sym in u15_set:
                root = u_sym.replace("KQ.i@", "")
                if c_str.startswith(root) and (len(c_str) == len(root) or c_str[len(root)].isdigit()):
                    return "in_15"
            return "other_instrument"
        return "in_15"

    for p in pool_paths:
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        pos_list = data.get("positive_samples") or []
        miss_list = data.get("missed_or_blocked_samples") or data.get("blocked_misses") or []
        neg_list = data.get("hard_negative_samples") or data.get("hard_negatives") or []

        p_pos15 = 0
        p_miss15 = 0
        p_neg15 = 0

        for item in pos_list:
            ct = item.get("contract", item.get("symbol", "")) if isinstance(item, dict) else str(item)
            sc = _in_scope(ct)
            if sc == "in_15":
                p_pos15 += 1
            elif sc == "excluded_auag":
                tot_auag_skipped += 1
            else:
                tot_non_u15_other += 1

        for item in miss_list:
            ct = item.get("contract", item.get("symbol", "")) if isinstance(item, dict) else str(item)
            sc = _in_scope(ct)
            if sc == "in_15":
                p_miss15 += 1
                if isinstance(item, dict):
                    cls_name = _classify_miss_cause(item)
                    miss_class_counts[cls_name] += 1
                    miss_details_15.append({
                        "pool": f"{p.parent.name}/{p.name}",
                        "sample_id": str(item.get("sample_id", item.get("id", ""))),
                        "contract": str(ct),
                        "tf": str(item.get("tf", "")),
                        "cause_class": cls_name,
                        "reason": str(
                            item.get("block_reason")
                            or item.get("blocked_reason")
                            or item.get("role")
                            or item.get("note", "")
                        )[:140],
                    })
            elif sc == "excluded_auag":
                tot_auag_skipped += 1
            else:
                tot_non_u15_other += 1

        for item in neg_list:
            ct = item.get("contract", item.get("symbol", "")) if isinstance(item, dict) else str(item)
            sc = _in_scope(ct)
            if sc == "in_15":
                p_neg15 += 1
            elif sc == "excluded_auag":
                tot_auag_skipped += 1

        tot_pos_15 += p_pos15
        tot_miss_15 += p_miss15
        tot_hneg_15 += p_neg15
        denom = p_pos15 + p_miss15
        per_pool.append({
            "pool": f"{p.parent.parent.name}/{p.parent.name}",
            "pos_15": p_pos15,
            "miss_15": p_miss15,
            "hard_neg_15": p_neg15,
            "static_recall_15_pct": round(100.0 * p_pos15 / denom, 2) if denom > 0 else None,
        })

    tot_denom = tot_pos_15 + tot_miss_15
    return {
        "pools_scanned": len(per_pool),
        "u15_positive_entries": int(tot_pos_15),
        "u15_missed_or_blocked_entries": int(tot_miss_15),
        "u15_hard_negative_entries": int(tot_hneg_15),
        "u15_static_coverage_pct": round(100.0 * tot_pos_15 / tot_denom, 2) if tot_denom > 0 else 0.0,
        "excluded_auag_entries": int(tot_auag_skipped),
        "other_instrument_entries": int(tot_non_u15_other),
        "missed_cause_split_15": miss_class_counts,
        "per_pool": per_pool,
        "missed_samples_15": miss_details_15,
    }
