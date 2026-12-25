"""Pure Python 3.9.6 standard-library core contracts, mathematical reference operators,
Wilson 95% gates, feature/target contracts, and exact 01c count reconciliation for
LC5-EVO-D1.2 / CP-3 / Container 3A (`U20` Mother Baseline).

ZERO third-party imports so offline replay under `/usr/bin/python3 -B -W error::ResourceWarning`
is 100% self-contained in any clean empty `/tmp` directory.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

D_CUTOFF_SHANGHAI_EXCLUSIVE: int = 1704067200  # 2024-01-01 00:00:00+08:00
D_CUTOFF_UTC_EXCLUSIVE: int = 1704038400  # 2024-01-01 00:00:00Z
SHANGHAI_UTC_OFFSET_SEC: int = 28800
P_TRAIN_END_SHANGHAI_EXCLUSIVE: int = 1577836800  # 2020-01-01 00:00:00+08:00
D_START_2016_SHANGHAI_SEC: int = 1451606400  # 2016-01-01 00:00:00+08:00
SYNC_30D_ORIGIN_SHANGHAI_SEC: int = 1451606400
SYNC_30D_WINDOW_SEC: int = 30 * 86400

D10_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI",
    "CZCE.SA",
    "DCE.jm",
    "DCE.lh",
    "DCE.p",
    "INE.sc",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)
D10_SYMBOL_TO_IDX: Dict[str, int] = {s: i for i, s in enumerate(D10_SYMBOLS)}

OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
FOLD_NAMES: Tuple[str, ...] = ("train_2016_2019", "val_2020", "val_2021", "val_2022", "val_2023")
C_GRID: Tuple[float, ...] = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0)
TEMP_MIN: float = 0.5
TEMP_MAX: float = 2.0

SEED_ROOT: int = 20261216
P1_N_ROUNDS: int = 2000
P2_BOOTSTRAP_B: int = 20000
WILSON_Z_95: float = 1.95996398454
FAMILY_M_U: int = 6
ALPHA_FAMILY: float = 0.05
ALPHA_BONF_U: float = ALPHA_FAMILY / float(FAMILY_M_U)

# Exact verified 01c actuals (work/evo_ev01_01c_d10_v1/evidence/coverage_by_fold.json)
EXACT_01C_ACTUALS: Dict[str, int] = {
    "active_main_source_bars": 107685,
    "eligible_u60_bars": 107092,
    "eligible_bidirectional_endpoints": 214184,
    "non_overlapping_32bar_blocks_anchor": 3350,
    "strict_interior_32bar_blocks_no_straddle": 3314,
    "fold_straddling_32bar_blocks": 36,
    "u20_purged_interior_32bar_blocks_h32_plus4": 3244,
    "symbol_x_30d_calendar_blocks_anchor": 809,
    "cross_symbol_sync_30d_calendar_blocks_anchor": 98,
    "atr240_valid_eligible_bars": 105110,
    "atr240_missing_eligible_bars": 1982,
}

# 4-state first-passage enum
FP_CLEAN_ADVANCE: int = 0
FP_EARLY_BREAKDOWN: int = 1
FP_UNRESOLVED_DRIFT: int = 2
FP_AMBIGUOUS_SAME_BAR: int = 3
FP_RIGHT_CENSORED: int = -1

FP_STATE_NAMES: Dict[int, str] = {
    FP_CLEAN_ADVANCE: "CLEAN_ADVANCE",
    FP_EARLY_BREAKDOWN: "EARLY_BREAKDOWN",
    FP_UNRESOLVED_DRIFT: "UNRESOLVED_DRIFT",
    FP_AMBIGUOUS_SAME_BAR: "AMBIGUOUS_SAME_BAR",
}

# 3-state terminal enum
TERM_UP: int = 0       # r >= +1.0
TERM_FLAT: int = 1     # -1.0 < r < +1.0
TERM_DOWN: int = 2     # r <= -1.0
TERM_CENSORED: int = -1

# Feature sets (100% causal <= t, 100% mirror-symmetric under s -> -s)
SESSION_BUCKETS: Tuple[str, ...] = (
    "sess_night_open",     # 21:00 - 23:59
    "sess_late_night",     # 00:00 - 02:59
    "sess_day_morning",    # 09:00 - 11:59
    "sess_day_afternoon",  # 13:00 - 15:59
)

V0_FEATURE_NAMES: Tuple[str, ...] = tuple("sym_" + s.replace(".", "_") for s in D10_SYMBOLS) + SESSION_BUCKETS

V1_EXTRA_FEATURE_NAMES: Tuple[str, ...] = (
    "b_log_atr60_atr240",
    "mask_missing_atr240",
    "q_log_atr14_atr60",
    "b_sq",
    "q_sq",
    "b_q",
    "log_atr24_atr60",
    "disp_1",
    "disp_4",
    "disp_16",
    "abs_disp_16",
)
V1_FEATURE_NAMES: Tuple[str, ...] = V0_FEATURE_NAMES + V1_EXTRA_FEATURE_NAMES

# U1 adds the 10 fixed causal price features from RC2.1 §06 U20, deduplicating disp_1/4/16 already in V1
U1_EXTRA_FEATURE_NAMES: Tuple[str, ...] = (
    "signed_body",
    "signed_open_gap",
    "signed_wick_asym",
    "bar_range_atr",
    "signed_pos20",
    "path_eff_16",
    "mean_range_16_atr",
    "mask_zero_range20",
    "mask_zero_path16",
)
U1_FEATURE_NAMES: Tuple[str, ...] = V1_FEATURE_NAMES + U1_EXTRA_FEATURE_NAMES

# Pre-CP-3 runs/evolution_ledger.jsonl prefix lock
LEDGER_PRE_CP3_LINES: int = 319
LEDGER_PRE_CP3_BYTES: int = 212541
LEDGER_PRE_CP3_SHA256: str = "3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a"


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_hash(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def wilson_ci_95(k: int, n: int, z: float = WILSON_Z_95) -> Dict[str, Any]:
    """Exact two-sided Wilson 95% interval using z = 1.95996398454 (no rounding before gate)."""
    if n <= 0:
        return {"k": k, "n": n, "rate": None, "low": None, "high": None, "mc_se": None}
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = (p + z2 / (2.0 * float(n))) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    mc_se = math.sqrt(p * (1.0 - p) / float(n))
    return {
        "k": int(k),
        "n": int(n),
        "rate": p,
        "low": max(0.0, center - half),
        "high": min(1.0, center + half),
        "mc_se": mc_se,
    }


def evaluate_fp_gate_2000(k: int, n: int = P1_N_ROUNDS) -> Dict[str, Any]:
    """Exact RC2.1 §4.3 & D1.2 §3.4 Wilson gate for false positives at N=2,000:
    0..126 PASS, 127..173 HOLD, >= 174 FAIL.
    """
    ci = wilson_ci_95(k, n)
    if n != P1_N_ROUNDS:
        verdict = "HOLD_NON_2000_ROUNDS"
    elif k <= 126:
        verdict = "PASS"
    elif k <= 173:
        verdict = "HOLD"
    else:
        verdict = "FAIL"
    ci["verdict"] = verdict
    ci["gate_kind"] = "FALSE_POSITIVE_MAX_126_PASS_127_173_HOLD_GE174_FAIL"
    return ci


def evaluate_power_gate_2000(k: int, n: int = P1_N_ROUNDS) -> Dict[str, Any]:
    """Exact RC2.1 §4.3 & D1.2 §3.4 Wilson gate for power at N=2,000:
    >= 1,636 PASS, 1,565..1,635 HOLD, <= 1,564 FAIL.
    """
    ci = wilson_ci_95(k, n)
    if n != P1_N_ROUNDS:
        verdict = "HOLD_NON_2000_ROUNDS"
    elif k >= 1636:
        verdict = "PASS"
    elif k >= 1565:
        verdict = "HOLD"
    else:
        verdict = "FAIL"
    ci["verdict"] = verdict
    ci["gate_kind"] = "POWER_GE1636_PASS_1565_1635_HOLD_LE1564_FAIL"
    return ci


def classify_session_bucket(open_ts_shanghai: int) -> str:
    """Purely unsigned session bucket from Shanghai wall-clock open hour (D-75 compliant: zero directional shortcut)."""
    hr = dt.datetime.fromtimestamp(int(open_ts_shanghai), tz=dt.timezone.utc).hour
    if 21 <= hr <= 23:
        return "sess_night_open"
    if 0 <= hr <= 5:
        return "sess_late_night"
    if 6 <= hr <= 12:
        return "sess_day_morning"
    return "sess_day_afternoon"


def compute_sync_30d_block_id(close_ts_shanghai: int) -> int:
    val = int(close_ts_shanghai)
    if val < SYNC_30D_ORIGIN_SHANGHAI_SEC or val >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        raise ValueError("close_ts_shanghai out of D domain [2016, 2024): %d" % val)
    return int((val - SYNC_30D_ORIGIN_SHANGHAI_SEC) // SYNC_30D_WINDOW_SEC)


def ts_to_year(ts_shanghai: int) -> int:
    return dt.datetime.fromtimestamp(int(ts_shanghai), tz=dt.timezone.utc).year


def compute_pure_u20_features_at_bar(
    open_arr: Sequence[float],
    high_arr: Sequence[float],
    low_arr: Sequence[float],
    close_arr: Sequence[float],
    open_ts_arr: Sequence[int],
    idx: int,
    symbol: str,
    side: int,
) -> Dict[str, Optional[float]]:
    """Pure Python 3.9.6 reference computation of all causal (<= idx) V0, V1, and U1 features.

    Used directly in offline stdlib unit tests for prefix-truncation invariance,
    mirror symmetry (`O'=2Ct-O, H'=2Ct-L, L'=2Ct-H, C'=2Ct-C, side'=-side`),
    and exact float64 parity against the vectorized NumPy builder.
    """
    if side not in (1, -1):
        raise ValueError("side must be +1 or -1")
    if idx < 60:
        raise ValueError("idx must be >= 60 for own-contract ATR60")

    def _tr(j: int) -> float:
        h, l, pc = float(high_arr[j]), float(low_arr[j]), float(close_arr[j - 1])
        return max(h - l, abs(h - pc), abs(l - pc))

    def _atr(period: int, end_idx: int) -> Optional[float]:
        if end_idx < period:
            return None
        s_tr = 0.0
        for j in range(end_idx - period + 1, end_idx + 1):
            s_tr += _tr(j)
        val = s_tr / float(period)
        return val if (math.isfinite(val) and val > 0.0) else None

    atr14 = _atr(14, idx)
    atr24 = _atr(24, idx)
    atr24_prev = _atr(24, idx - 1)
    atr60 = _atr(60, idx)
    atr240 = _atr(240, idx)
    if atr60 is None or atr14 is None or atr24 is None or atr24_prev is None:
        raise ValueError("Missing required causal ATR at idx=%d" % idx)

    A = atr60
    s_f = float(side)
    o_t = float(open_arr[idx])
    h_t = float(high_arr[idx])
    l_t = float(low_arr[idx])
    c_t = float(close_arr[idx])
    c_m1 = float(close_arr[idx - 1])
    c_m4 = float(close_arr[idx - 4])
    c_m16 = float(close_arr[idx - 16])

    b_val: Optional[float] = math.log(A / atr240) if atr240 is not None else None
    mask_missing_240 = 0.0 if b_val is not None else 1.0
    q_val = math.log(atr14 / A)
    log_atr24_atr60 = math.log(atr24 / A)

    disp_1 = s_f * (c_t - c_m1) / A
    disp_4 = s_f * (c_t - c_m4) / A
    disp_16 = s_f * (c_t - c_m16) / A
    abs_disp_16 = abs(c_t - c_m16) / A

    signed_body = s_f * (c_t - o_t) / A
    signed_open_gap = s_f * (o_t - c_m1) / A
    lower_wick = min(o_t, c_t) - l_t
    upper_wick = h_t - max(o_t, c_t)
    signed_wick_asym = s_f * (lower_wick - upper_wick) / A
    bar_range_atr = (h_t - l_t) / A

    min20 = min(float(low_arr[j]) for j in range(idx - 19, idx + 1))
    max20 = max(float(high_arr[j]) for j in range(idx - 19, idx + 1))
    span20 = max20 - min20
    if span20 > 0.0:
        signed_pos20 = s_f * (2.0 * (c_t - min20) / span20 - 1.0)
        mask_zero_range20 = 0.0
    else:
        signed_pos20 = 0.0
        mask_zero_range20 = 1.0

    path_len_16 = sum(abs(float(close_arr[j]) - float(close_arr[j - 1])) for j in range(idx - 15, idx + 1))
    if path_len_16 > 0.0:
        path_eff_16 = s_f * (c_t - c_m16) / path_len_16
        mask_zero_path16 = 0.0
    else:
        path_eff_16 = 0.0
        mask_zero_path16 = 1.0

    mean_range_16_atr = (
        sum(float(high_arr[j]) - float(low_arr[j]) for j in range(idx - 15, idx + 1)) / (16.0 * A)
    )
    bar_shock_d8 = abs(c_t - o_t) / atr24_prev

    out: Dict[str, Optional[float]] = {}
    for sym in D10_SYMBOLS:
        out["sym_" + sym.replace(".", "_")] = 1.0 if sym == symbol else 0.0
    sess = classify_session_bucket(int(open_ts_arr[idx]))
    for sb in SESSION_BUCKETS:
        out[sb] = 1.0 if sb == sess else 0.0

    out["b_log_atr60_atr240"] = b_val
    out["mask_missing_atr240"] = mask_missing_240
    out["q_log_atr14_atr60"] = q_val
    out["log_atr24_atr60"] = log_atr24_atr60
    out["disp_1"] = disp_1
    out["disp_4"] = disp_4
    out["disp_16"] = disp_16
    out["abs_disp_16"] = abs_disp_16
    out["signed_body"] = signed_body
    out["signed_open_gap"] = signed_open_gap
    out["signed_wick_asym"] = signed_wick_asym
    out["bar_range_atr"] = bar_range_atr
    out["signed_pos20"] = signed_pos20
    out["path_eff_16"] = path_eff_16
    out["mean_range_16_atr"] = mean_range_16_atr
    out["mask_zero_range20"] = mask_zero_range20
    out["mask_zero_path16"] = mask_zero_path16
    out["bar_shock_d8"] = bar_shock_d8
    out["atr60"] = A
    return out


def compute_pure_world_close_h32_targets(
    open_arr: Sequence[float],
    high_arr: Sequence[float],
    low_arr: Sequence[float],
    close_arr: Sequence[float],
    bar_open_ts: Sequence[int],
    bar_close_ts: Sequence[int],
    sub_bars_by_idx: Dict[int, List[Tuple[int, int, float, float, float, float]]],
    idx: int,
    atr60: float,
    side: int,
) -> Dict[str, Any]:
    """Pure Python reference implementation of WORLD_CLOSE (c=0, single-contract) H32 targets
    with strict causal sub-bar tie-breaking (`sub_open_ts >= bar_open_ts` and `sub_close_ts <= bar_close_ts`).
    """
    n = len(close_arr)
    rem = (n - 1) - idx
    c_t = float(close_arr[idx])
    A = float(atr60)
    s_f = float(side)
    up_wall = c_t + 1.5 * A if side == 1 else c_t - 1.5 * A
    dn_wall = c_t - 1.0 * A if side == 1 else c_t + 1.0 * A

    h_max = min(32, rem)
    fp_state = FP_UNRESOLVED_DRIFT if rem >= 32 else FP_RIGHT_CENSORED
    first_hit_bar = 0
    resolved_by = "unhit_complete" if rem >= 32 else "right_censored_lt32"

    for j in range(1, h_max + 1):
        bi = idx + j
        o_j = float(open_arr[bi])
        h_j = float(high_arr[bi])
        l_j = float(low_arr[bi])
        if side == 1:
            hit_up = h_j >= up_wall
            hit_dn = l_j <= dn_wall
            open_up = o_j >= up_wall
            open_dn = o_j <= dn_wall
        else:
            hit_up = l_j <= up_wall
            hit_dn = h_j >= dn_wall
            open_up = o_j <= up_wall
            open_dn = o_j >= dn_wall

        if hit_up and not hit_dn:
            fp_state = FP_CLEAN_ADVANCE
            first_hit_bar = j
            resolved_by = "60m_bar"
            break
        if hit_dn and not hit_up:
            fp_state = FP_EARLY_BREAKDOWN
            first_hit_bar = j
            resolved_by = "60m_bar"
            break
        if hit_up and hit_dn:
            if open_up and not open_dn:
                fp_state = FP_CLEAN_ADVANCE
                first_hit_bar = j
                resolved_by = "60m_open"
                break
            if open_dn and not open_up:
                fp_state = FP_EARLY_BREAKDOWN
                first_hit_bar = j
                resolved_by = "60m_open"
                break
            # Causal sub-bar tie-break strictly within [bar_open_ts, bar_close_ts]
            b_ot = int(bar_open_ts[bi])
            b_ct = int(bar_close_ts[bi])
            subs = sub_bars_by_idx.get(bi, ())
            sub_resolved = FP_AMBIGUOUS_SAME_BAR
            sub_how = "same_bar_no_subbar_tie"
            for sot, sct, so, sh, sl, _sc in subs:
                if sot < b_ot or sct > b_ct:
                    raise ValueError("Causal sub-bar violation: [%d,%d] outside [%d,%d]" % (sot, sct, b_ot, b_ct))
                if side == 1:
                    s_up = sh >= up_wall
                    s_dn = sl <= dn_wall
                    so_up = so >= up_wall
                    so_dn = so <= dn_wall
                else:
                    s_up = sl <= up_wall
                    s_dn = sh >= dn_wall
                    so_up = so <= up_wall
                    so_dn = so >= dn_wall
                if s_up and not s_dn:
                    sub_resolved = FP_CLEAN_ADVANCE
                    sub_how = "5m_subbar"
                    break
                if s_dn and not s_up:
                    sub_resolved = FP_EARLY_BREAKDOWN
                    sub_how = "5m_subbar"
                    break
                if s_up and s_dn:
                    if so_up and not so_dn:
                        sub_resolved = FP_CLEAN_ADVANCE
                        sub_how = "5m_subbar_open"
                    elif so_dn and not so_up:
                        sub_resolved = FP_EARLY_BREAKDOWN
                        sub_how = "5m_subbar_open"
                    else:
                        sub_resolved = FP_AMBIGUOUS_SAME_BAR
                        sub_how = "5m_same_subbar_ambiguous"
                    break
            fp_state = sub_resolved
            first_hit_bar = j
            resolved_by = sub_how
            break

    right_censored_unhit = bool(rem < 32 and fp_state == FP_RIGHT_CENSORED)
    h32_complete = bool(rem >= 32)
    # Common-maturity primary pool excludes rem < 32 cleanly so zero informative censoring bias
    if not h32_complete:
        fp_state_primary = FP_RIGHT_CENSORED
    else:
        fp_state_primary = fp_state

    # Additional path diagnostics
    g_gap = s_f * (c_t - float(open_arr[idx + 1])) / A if rem >= 1 else None
    if rem >= 8:
        o_1 = float(open_arr[idx + 1])
        d8_vals = []
        h_post_vals = []
        for j in range(1, 9):
            d_px = float(low_arr[idx + j]) if side == 1 else float(high_arr[idx + j])
            d8_vals.append(s_f * (c_t - d_px) / A)
            h_post_vals.append(s_f * (o_1 - d_px) / A)
        d8_entry: Optional[float] = max(0.0, max(d8_vals))
        h_post_open: Optional[float] = max(0.0, max(h_post_vals))
        # DD8_peak: max(0, max_{0 <= k < j <= 8} s*(C_{t+k} - D_j)/A)
        best_prev_c = c_t if side == 1 else c_t
        dd8_max = 0.0
        for j in range(1, 9):
            d_px = float(low_arr[idx + j]) if side == 1 else float(high_arr[idx + j])
            dd_j = s_f * (best_prev_c - d_px) / A
            if dd_j > dd8_max:
                dd8_max = dd_j
            c_j = float(close_arr[idx + j])
            if (side == 1 and c_j > best_prev_c) or (side == -1 and c_j < best_prev_c):
                best_prev_c = c_j
        dd8_peak: Optional[float] = dd8_max
    else:
        d8_entry = None
        h_post_open = None
        dd8_peak = None

    if rem >= 32:
        r_h32: Optional[float] = s_f * (float(close_arr[idx + 32]) - c_t) / A
        if r_h32 >= 1.0:
            y_term = TERM_UP
        elif r_h32 <= -1.0:
            y_term = TERM_DOWN
        else:
            y_term = TERM_FLAT
        d32_max = 0.0
        peak_r = 0.0
        peak_bar = 1
        first_dn_wall_j = 0
        recovery_bar = 0
        for j in range(1, 33):
            f_px = float(high_arr[idx + j]) if side == 1 else float(low_arr[idx + j])
            d_px = float(low_arr[idx + j]) if side == 1 else float(high_arr[idx + j])
            u_j = s_f * (f_px - c_t) / A
            d_j = s_f * (c_t - d_px) / A
            if d_j > d32_max:
                d32_max = d_j
            if j == 1 or u_j > peak_r:
                peak_r = max(0.0, u_j)
                peak_bar = j
            if first_dn_wall_j == 0 and d_j >= 1.0:
                first_dn_wall_j = j
                recovery_bar = -1
            if first_dn_wall_j > 0 and recovery_bar == -1 and j >= first_dn_wall_j:
                if s_f * (float(close_arr[idx + j]) - c_t) >= 0.0:
                    recovery_bar = j
        d32: Optional[float] = d32_max
    else:
        r_h32 = None
        y_term = TERM_CENSORED
        d32 = None
        peak_r = None
        peak_bar = -1
        recovery_bar = -2

    return {
        "y_fp_4state": fp_state_primary,
        "y_fp_4state_raw_any_hit": fp_state,
        "y_clean_adv": (1 if fp_state_primary == FP_CLEAN_ADVANCE else 0) if h32_complete else -1,
        "y_clean_adv_ambig_up": (
            1 if fp_state_primary in (FP_CLEAN_ADVANCE, FP_AMBIGUOUS_SAME_BAR) else 0
        ) if h32_complete else -1,
        "y_term_3state": y_term,
        "r_h32": r_h32,
        "d8_entry": d8_entry,
        "d32": d32,
        "g_gap": g_gap,
        "h_post_open": h_post_open,
        "dd8_peak": dd8_peak,
        "peak_r": peak_r,
        "peak_bar": peak_bar,
        "recovery_bar": recovery_bar,
        "first_hit_bar": first_hit_bar,
        "resolved_by": resolved_by,
        "h32_complete_window": h32_complete,
        "right_censored_unhit_h32": right_censored_unhit,
    }


def weighted_roc_auc_pure(y_true: Sequence[int], scores: Sequence[float], weights: Sequence[float]) -> float:
    """Exact pure-Python weighted ROC-AUC with mid-rank tie handling."""
    pairs = sorted(zip(scores, y_true, weights), key=lambda x: x[0])
    total_pos = sum(w for _, y, w in pairs if y == 1)
    total_neg = sum(w for _, y, w in pairs if y == 0)
    if total_pos <= 0.0 or total_neg <= 0.0:
        return float("nan")
    cum_neg = 0.0
    num = 0.0
    i = 0
    n = len(pairs)
    while i < n:
        j = i + 1
        s_val = pairs[i][0]
        while j < n and pairs[j][0] == s_val:
            j += 1
        w_pos = 0.0
        w_neg = 0.0
        for k in range(i, j):
            if pairs[k][1] == 1:
                w_pos += pairs[k][2]
            else:
                w_neg += pairs[k][2]
        num += w_pos * (cum_neg + 0.5 * w_neg)
        cum_neg += w_neg
        i = j
    return num / (total_pos * total_neg)


def weighted_icc_oneway_pure(values: Sequence[float], clusters: Sequence[Any]) -> Dict[str, Any]:
    """One-way random-effects ANOVA ICC(1) on paired-difference residuals grouped by cluster."""
    by_c: Dict[Any, List[float]] = {}
    for v, c in zip(values, clusters):
        by_c.setdefault(c, []).append(float(v))
    groups = [g for g in by_c.values() if len(g) > 0]
    k = len(groups)
    n_total = sum(len(g) for g in groups)
    if k < 2 or n_total <= k:
        return {"icc": 0.0, "n_clusters": k, "n_obs": n_total, "mean_cluster_size": 0.0}
    grand_mean = sum(sum(g) for g in groups) / float(n_total)
    ss_between = 0.0
    ss_within = 0.0
    sum_n2 = 0.0
    for g in groups:
        ng = len(g)
        mg = sum(g) / float(ng)
        ss_between += ng * (mg - grand_mean) ** 2
        ss_within += sum((x - mg) ** 2 for x in g)
        sum_n2 += float(ng * ng)
    ms_between = ss_between / float(k - 1)
    ms_within = ss_within / float(n_total - k)
    k0 = (float(n_total) - sum_n2 / float(n_total)) / float(k - 1)
    denom = ms_between + (k0 - 1.0) * ms_within
    icc = (ms_between - ms_within) / denom if denom > 0.0 else 0.0
    return {
        "icc": max(-1.0, min(1.0, icc)),
        "icc_clipped_nonneg": max(0.0, min(1.0, icc)),
        "n_clusters": k,
        "n_obs": n_total,
        "effective_cluster_size_k0": k0,
        "ms_between": ms_between,
        "ms_within": ms_within,
    }
