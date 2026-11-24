"""Shadow Paper Ledgers for Strategy Candidates P-G120 (Primary), P-H05, P-DRL & Cap-7 Portfolio Layer (D-20).

Tracks standalone candidate strategies (P-G120, P-H05, P-DRL) and separate-slot multi-strategy
portfolios with pre-fixed total concurrent un-breakeven cap <= 7 positions (1R per trade)
from forward_freeze_date (2026-11-09) and over the rolling 900-bar window, without modifying
live_monitor/config.json or the active Run 48 ledger in live_monitor/state/positions.json.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for p in (HERE, PROJECT_ROOT, PROJECT_ROOT / "research-ui"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter
from e08_backtest import core_v1 as core
from paper_ledger import _atomic_write_json
from shadow_exit_ledger import simulate_shadow_exit
from signal_detector import normalize_completed_bars

BJ = dt.timezone(dt.timedelta(hours=8))
FORWARD_FREEZE_DATE = "2026-11-09"
FORWARD_FREEZE_TS = int(dt.datetime(2026, 11, 9, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
# Pin forward scan start at 2026-11-02 (7 days before 2026-11-09 freeze) so 11-09 trades never drop out of the scan window
PINNED_SCAN_START_TS = FORWARD_FREEZE_TS - 7 * 86400
TARGET_CLOSED_TRADES = 100
PORTFOLIO_UNBE_CAP = 7
STRATEGY_FREEZE_DATES: dict[str, str] = {
    "Run48_Base": "2026-11-09",
    "P-G120": "2026-11-09",
    "P-H05": "2026-11-09",
    "P-DRL": "2026-11-09",
    "P-G10m": "2026-11-11",
    "S-E2_2L3L": "2026-11-17",
    "S-B1_Intra": "2026-11-17",
    "M-Fan_Onset": "2026-11-17",
    "M-Chan_Turn": "2026-11-17",
    "F-SB1_StepBE": "2026-11-17",
    "S-B1_StepBE_W25": "2026-11-17",
    "U3-Wave_Tiered": "2026-11-17",
    "P-G10m_StepBE_W25": "2026-11-17",
    "P-G120_Tiered": "2026-11-17",
    "ZP-5m10m_LC6": "2026-11-18",
    "Run48_D6_ContFail": "2026-11-18",
    "NR-P1_B3B_LC6": "2026-11-18",
    "NR-P3_Big_120m2d": "2026-11-18",
    "P-G10m_Char1v2_R2": "2026-11-18",
    "NR-P1_B3B_X1d": "2026-11-18",
    "ZP-5m10m_Skip510": "2026-11-18",
    "P-G10m_Char1v1_R2": "2026-11-18",
    "WTA-E0_ZC3T_Slope": "2026-11-18",
    "WTA-Onset_ZC3T_Slope": "2026-11-18",
    "ZC510_All_NonCR_Wait3R": "2026-11-20",
    "ZC510_All_NonCR_BigA2_Wait3R": "2026-11-20",
}
STRATEGY_PRIORITY_ORDER: dict[str, int] = {
    "Run48_Base": 0,
    "P-G120": 1,
    "P-H05": 2,
    "P-DRL": 3,
    "P-G10m": 4,
    "S-E2_2L3L": 5,
    "S-B1_Intra": 6,
    "M-Fan_Onset": 7,
    "M-Chan_Turn": 8,
    "F-SB1_StepBE": 9,
    "S-B1_StepBE_W25": 10,
    "U3-Wave_Tiered": 11,
    "P-G10m_StepBE_W25": 12,
    "P-G120_Tiered": 13,
    "ZP-5m10m_LC6": 14,
    "Run48_D6_ContFail": 15,
    "NR-P1_B3B_LC6": 16,
    "NR-P3_Big_120m2d": 17,
    "P-G10m_Char1v2_R2": 18,
    "NR-P1_B3B_X1d": 19,
    "ZP-5m10m_Skip510": 20,
    "P-G10m_Char1v1_R2": 21,
    "WTA-E0_ZC3T_Slope": 22,
    "WTA-Onset_ZC3T_Slope": 23,
    "ZC510_All_NonCR_Wait3R": 24,
    "ZC510_All_NonCR_BigA2_Wait3R": 25,
}
STANDALONE_STRATEGIES_ORDER: tuple[str, ...] = (
    "Run48_Base",
    "P-G120",
    "P-H05",
    "P-DRL",
    "P-G10m",
    "S-E2_2L3L",
    "S-B1_Intra",
    "M-Fan_Onset",
    "M-Chan_Turn",
    "F-SB1_StepBE",
    "S-B1_StepBE_W25",
    "U3-Wave_Tiered",
    "P-G10m_StepBE_W25",
    "P-G120_Tiered",
    "ZP-5m10m_LC6",
    "Run48_D6_ContFail",
    "NR-P1_B3B_LC6",
    "NR-P3_Big_120m2d",
    "P-G10m_Char1v2_R2",
    "NR-P1_B3B_X1d",
    "ZP-5m10m_Skip510",
    "P-G10m_Char1v1_R2",
    "WTA-E0_ZC3T_Slope",
    "WTA-Onset_ZC3T_Slope",
    "ZC510_All_NonCR_Wait3R",
    "ZC510_All_NonCR_BigA2_Wait3R",
)


def _pinned_min_sig_idx(bars: list[dict[str, Any]], lb: int | None) -> int:
    """Return scan start index that covers at least the last `lb` bars AND never advances past PINNED_SCAN_START_TS (2026-11-02)."""
    if not lb or lb <= 0:
        return 0
    roll_idx = max(0, len(bars) - lb)
    pin_idx = next((i for i, b in enumerate(bars) if int(b["time"]) >= PINNED_SCAN_START_TS), len(bars))
    return min(roll_idx, pin_idx)


def _trim_bars_keeping_pinned_warmup(bars: list[dict[str, Any]], max_bars: int, warmup_before_pin: int = 650) -> list[dict[str, Any]]:
    """Keep at least `max_bars` recent bars AND at least `warmup_before_pin` bars before PINNED_SCAN_START_TS (2026-11-02)."""
    n = len(bars)
    if n <= max_bars:
        return bars
    roll_start = max(0, n - max_bars)
    pin_idx = next((i for i, b in enumerate(bars) if int(b["time"]) >= PINNED_SCAN_START_TS), n)
    warm_start = max(0, pin_idx - warmup_before_pin)
    start_idx = min(roll_start, warm_start)
    return bars[start_idx:]


def _sync_forward_archive(
    state_dir: Path,
    standalone_map_x0: dict[str, list[dict[str, Any]]],
    standalone_map_xch3: dict[str, list[dict[str, Any]]],
    min_scanned_ts_by_slot: dict[tuple[str, str], int],
    max_bar_close_ts: int,
) -> None:
    """Persist forward trades (>= 2026-11-09) in an append-only archive, freezing CLOSED trades and restoring any trade lost to left-shift/warmup truncation."""
    arch_path = state_dir / "shadow_forward_archive.json"
    arch: dict[str, Any] = {"schema": "e08_shadow_forward_archive/v1", "x0": {}, "xch3": {}}
    if arch_path.is_file():
        try:
            loaded = json.loads(arch_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                arch["x0"] = dict(loaded.get("x0") or {})
                arch["xch3"] = dict(loaded.get("xch3") or {})
        except Exception:
            pass

    for scheme_key, smap in (("x0", standalone_map_x0), ("xch3", standalone_map_xch3)):
        scheme_arch = arch.setdefault(scheme_key, {})
        for s_code, tr_list in smap.items():
            s_arch: dict[str, dict[str, Any]] = dict(scheme_arch.get(s_code) or {})
            by_id: dict[str, dict[str, Any]] = {str(t["signal_id"]): t for t in tr_list}
            # Restore or freeze only CLOSED archived forward trades (never resurrect rejected/transient OPEN entries)
            for sig_id, old_t in s_arch.items():
                e_close = int(old_t.get("entry_close_ts") or 0)
                if e_close < FORWARD_FREEZE_TS or e_close > max_bar_close_ts:
                    continue
                old_closed = (old_t.get("status") == "CLOSED") and (int(old_t.get("exit_close_ts") or 0) <= max_bar_close_ts)
                if old_closed:
                    by_id[sig_id] = old_t
            tr_list[:] = sorted(by_id.values(), key=lambda x: int(x["entry_close_ts"]))
            new_arch = {
                sig_id: old_t
                for sig_id, old_t in s_arch.items()
                if old_t.get("status") == "CLOSED" and int(old_t.get("entry_close_ts") or 0) >= FORWARD_FREEZE_TS
            }
            for t in tr_list:
                if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS:
                    new_arch[str(t["signal_id"])] = t
            scheme_arch[s_code] = new_arch

    arch["updated_at"] = dt.datetime.now(BJ).isoformat(timespec="seconds")
    _atomic_write_json(arch_path, arch)


def _true_local_bend(series: list[float | None], i: int, direction: int, lookback: int = 6) -> tuple[int, float] | None:
    if i < lookback + 1:
        return None
    slopes: list[float] = []
    for j in range(i - lookback, i + 1):
        a, b = series[j], series[j - 1]
        if a is None or b is None:
            return None
        slopes.append(direction * (a - b))
    past = slopes[:-1]
    k = min(range(len(past)), key=lambda t: past[t])
    trough = past[k]
    pace = max(slopes[: k + 1])
    if slopes[-1] <= trough or slopes[-1] <= 0 or pace <= 0 or trough >= pace:
        return None
    ago = lookback - k
    depth = max(0.0, min(2.0, 1.0 - trough / pace))
    return ago, depth


def _check_gear_turn_sync(M: dict[int, list[float | None]], idx: int, side: int, pb_ps: tuple[int, ...], min_depth: float = 0.22) -> bool:
    bends: dict[int, tuple[int, float]] = {}
    for p in pb_ps:
        b = _true_local_bend(M[p], idx, side, lookback=6)
        if b is not None and b[1] >= min_depth:
            bends[p] = b
    if len(bends) < 2:
        return False
    agos = [v[0] for v in bends.values()]
    for idx_a in range(len(agos)):
        synced = sum(1 for idx_b in range(len(agos)) if abs(agos[idx_a] - agos[idx_b]) <= 3)
        if synced >= 2:
            m3_now, m3_prev = M[3][idx], M[3][idx - 1]
            m5_now, m5_prev = M[5][idx], M[5][idx - 1]
            if m3_now is not None and m3_prev is not None and m5_now is not None and m5_prev is not None:
                if side * (m3_now - m3_prev) > 0 and side * (m5_now - m5_prev) >= 0:
                    return True
    return False


def _compute_single_chart_river_state(prep: dict[str, Any], idx: int, side: int) -> str:
    M = prep["M"]
    A = prep["A"]
    at = A[idx]
    if at is None or at <= 0 or idx < 40:
        return "inside_river_tangle"
    m20, m35 = M[20][idx], M[35][idx]
    m120, m168, m300 = M[120][idx], M[168][idx], M[300][idx]
    if m20 is None or m35 is None or m120 is None or m168 is None or m300 is None:
        return "inside_river_tangle"
    s120 = side * (m120 - M[120][idx - 3]) / at if (idx >= 3 and M[120][idx - 3] is not None) else 0.0
    pro_order = (m120 > m168 > m300) if side > 0 else (m120 < m168 < m300)
    con_order = (m120 < m168 < m300) if side > 0 else (m120 > m168 > m300)
    above_river = (m20 > m120 and m35 > m168) if side > 0 else (m20 < m120 and m35 < m168)
    below_river = (m20 < m120 or m35 < m168) if side > 0 else (m20 > m120 or m35 > m168)
    if pro_order and above_river and s120 >= -0.02:
        return "all_aligned_with_river"
    if con_order and below_river and s120 <= 0.02:
        return "counter_river_headwind"
    return "inside_river_tangle"


def _eval_single_chart_gear(prep: dict[str, Any], idx: int, side: int, gear: int) -> tuple[bool, dict[str, Any]]:
    M = prep["M"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    if idx < 42 or idx >= prep["n"] or not prep["valid"][idx]:
        return False, {"reason": "idx<42"}
    at = A[idx]
    if at is None or at <= 0:
        return False, {"reason": "no_atr"}

    if gear == 1:
        pb_ps = (3, 5, 10)
        pb_core = (3, 5)
        ctx_ps = (10, 20, 35)
    elif gear == 2:
        pb_ps = (3, 5, 10, 20)
        pb_core = (3, 5, 10)
        ctx_ps = (20, 35, 60)
    else:
        pb_ps = (3, 5, 10, 20)
        pb_core = (3, 5, 10, 20)
        ctx_ps = (35, 60, 120)

    c0, c1, c2 = ctx_ps[0], ctx_ps[1], ctx_ps[2]
    for p in (3, 5, 10, 20, 35):
        if M[p][idx] is None or M[p][idx - 5] is None:
            return False, {"reason": f"no_ma_{p}"}

    m_c0, m_c1 = M[c0][idx], M[c1][idx]
    if m_c0 is None or m_c1 is None or M[c0][idx - 3] is None or M[c1][idx - 5] is None:
        return False, {"reason": "no_carrier_ma"}
    m_c2 = M[c2][idx] if (M[c2][idx] is not None and M[c2][idx - 5] is not None) else None

    slp3_c0 = side * (m_c0 - M[c0][idx - 3]) / at
    slp5_c1 = side * (m_c1 - M[c1][idx - 5]) / at
    d_c0_c1_now = side * (m_c0 - m_c1) / at
    d_c0_c1_prev3 = side * (M[c0][idx - 3] - M[c1][idx - 3]) / at

    floor_ma_p = c1
    if gear == 3 and (m_c2 is None or d_c0_c1_now <= 0.12):
        d_20_35 = side * (M[20][idx] - M[35][idx]) / at
        slp3_35 = side * (M[35][idx] - M[35][idx - 3]) / at
        if d_20_35 >= 0.35 and slp3_35 >= 0.45:
            floor_ma_p = 35
            d_c0_c1_now = d_20_35
            d_c0_c1_prev3 = d_20_35
            slp5_c1 = slp3_35

    if d_c0_c1_now <= 0.12:
        return False, {"reason": "C1_order_c0_c1"}

    if m_c2 is not None and floor_ma_p == c1:
        slp5_c2 = side * (m_c2 - M[c2][idx - 5]) / at
        c2_aligned = (side * (m_c1 - m_c2) >= 0.0) and (slp5_c2 >= -0.05)
    else:
        c2_aligned = True

    if not c2_aligned and not (slp3_c0 >= 0.45 and slp5_c1 >= 0.25):
        return False, {"reason": "C1_c2_nor_steep"}

    min_slp_c0 = 0.32 if gear == 1 else 0.16
    min_slp_c1 = 0.22 if gear == 1 else 0.08
    if slp3_c0 < min_slp_c0 or slp5_c1 < min_slp_c1:
        return False, {"reason": "C1_slope"}

    if d_c0_c1_now < d_c0_c1_prev3 - 0.05:
        return False, {"reason": "C1_contracting"}

    cross_cnt = 0
    for k in range(max(1, idx - 14), idx + 1):
        if M[c0][k] is not None and M[floor_ma_p][k] is not None and M[c0][k - 1] is not None and M[floor_ma_p][k - 1] is not None:
            d_curr = M[c0][k] - M[floor_ma_p][k]
            d_prev = M[c0][k - 1] - M[floor_ma_p][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
    if cross_cnt > 1:
        return False, {"reason": "C1_chop"}

    rv_state = _compute_single_chart_river_state(prep, idx, side)
    if rv_state == "counter_river_headwind":
        return False, {"reason": "C1_counter_river"}

    om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
    open_dist_c0 = side * (om - m_c0) / at
    close_dist_c0 = side * (cm - m_c0) / at
    ext_adv = lm if side > 0 else hm

    touch_ok = any(
        side * ((L[k] if side > 0 else H[k]) - M[c0][k]) <= 1.40 * at
        for k in range(max(0, idx - 3), idx + 1)
    )
    floor_ok = (side * (cm - M[floor_ma_p][idx]) >= 0.0) and (side * (ext_adv - M[floor_ma_p][idx]) >= -0.35 * at)
    dist_ok = (-0.35 <= open_dist_c0 <= 1.65) and (0.05 <= close_dist_c0 <= 3.00)
    if not (touch_ok and floor_ok and dist_ok):
        return False, {"reason": "C2_dist_touch"}

    pb_vals = [M[p][idx] for p in pb_core]
    pb_spread = (max(pb_vals) - min(pb_vals)) / at
    slp1_m3 = side * (M[3][idx] - M[3][idx - 1]) / at
    slp1_m5 = side * (M[5][idx] - M[5][idx - 1]) / at
    body = side * (cm - om) / at
    candle_dir = (cm > om and cm >= max(pb_vals)) if side > 0 else (cm < om and cm <= min(pb_vals))

    trig_sync = (pb_spread <= 1.00) and _check_gear_turn_sync(M, idx, side, pb_ps) and candle_dir

    pb_slow = pb_core[-1]
    dipped_to_slow = any(
        side * (M[pb_slow][k] - M[3][k]) >= -0.10 * at
        for k in range(idx - 4, idx)
    )
    held_above_c0 = all(
        side * (C[k] - M[c0][k]) >= -0.25 * at
        for k in range(idx - 3, idx + 1)
    )
    trig_min3 = (
        dipped_to_slow
        and held_above_c0
        and (slp1_m3 > 0.05)
        and (slp1_m5 > 0.0)
        and candle_dir
        and (body >= 0.20)
    )

    if not (trig_sync or trig_min3):
        return False, {"reason": "C3_no_trig"}

    return True, {
        "gear": gear,
        "branch": f"G{gear}_{'Sync' if trig_sync else 'Min3'}",
        "river_state": rv_state,
    }


def _scan_single_chart_gear(
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    tick_size: float,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    n = prep["n"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    out: list[dict[str, Any]] = []
    last_idx = -999
    for idx in range(65, n):
        if not prep["valid"][idx]:
            continue
        at = A[idx]
        if at is None or at <= 0:
            continue
        om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
        if hm <= lm or (idx - last_idx < 6):
            continue
        side = 1 if cm > om else (-1 if cm < om else 0)
        if side == 0:
            continue
        matched_info = None
        for g in (2, 3, 1):
            ok, info = _eval_single_chart_gear(prep, idx, side, g)
            if ok:
                matched_info = info
                break
        if matched_info is not None:
            last_idx = idx
            if idx < min_sig_idx:
                continue
            prev_hm, prev_lm = H[idx - 1], L[idx - 1]
            entry_p = cm
            sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
            risk = max(abs(entry_p - sl_p), 0.5 * at)
            out.append({
                "sym": sym,
                "symbol": sym,
                "name": name,
                "sector": sector,
                "side": side,
                "entry_idx": idx,
                "entry_ts": int(bars[idx]["time"]),
                "entry_time": bars[idx].get("source_time", ""),
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "tick_size": tick_size,
                "pair": f"Single:{tf}",
                "macro_tf": tf,
                "micro_tf": tf,
                "gear": matched_info["gear"],
                "branch": matched_info["branch"],
                "river_state": matched_info["river_state"],
                "signal_id": f"{sym}_Single:{tf}_{bars[idx]['time']}_{side}",
            })
    return out


def _check_minimal_3param_5ma_upper(
    M_micro: dict[int, list[float | None]],
    C_micro: list[float],
    O_micro: list[float],
    A_micro: list[float | None],
    idx_m: int,
    side: int,
    upper_bound: float = 2.50,
) -> bool:
    if idx_m < 40 or idx_m >= len(C_micro):
        return False
    at = A_micro[idx_m]
    if at is None or at <= 0:
        return False
    for k in range(idx_m - 4, idx_m + 1):
        if any(M_micro[p][k] is None for p in (3, 5, 10, 20, 35)):
            return False
    d20_35_now = side * (M_micro[20][idx_m] - M_micro[35][idx_m])
    d20_35_prev3 = side * (M_micro[20][idx_m - 3] - M_micro[35][idx_m - 3])
    if d20_35_now <= 0 or d20_35_now < d20_35_prev3:
        return False
    for k in range(idx_m - 3, idx_m + 1):
        if side * (C_micro[k] - M_micro[20][k]) < 0.0:
            return False
    if not any(side * (M_micro[10][k] - M_micro[3][k]) >= -0.05 * at for k in range(idx_m - 3, idx_m)):
        return False
    if side * (M_micro[3][idx_m] - M_micro[3][idx_m - 1]) <= 0 or side * (M_micro[5][idx_m] - M_micro[5][idx_m - 1]) <= 0:
        return False
    cm, om = C_micro[idx_m], O_micro[idx_m]
    if side == -1:
        if not (cm < om and cm <= min(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False
    else:
        if not (cm > om and cm >= max(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False
    signed_dist_m20 = side * (cm - M_micro[20][idx_m]) / at
    return 1.200001 <= signed_dist_m20 <= upper_bound


def _scan_eh05_deep_fan_only(
    pM: dict[str, Any],
    pm: dict[str, Any],
    ds_m: list[dict[str, Any]],
    mp: dict[int, list[int]],
    mtf: str,
    utf: str,
    sym: str,
    name: str,
    sector: str,
    tick_size: float,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    core.ensure_long_mas(pM)
    core.ensure_long_mas(pm)
    use_macro_river = (mtf, utf) in (("15m", "3m"), ("15m", "5m"))
    warmup = 175 if use_macro_river else 65
    n_macro = pM["n"]
    M_macro, A_macro = pM["M"], pM["A"]
    M_micro, A_micro = pm["M"], pm["A"]
    O_micro, H_micro, L_micro, C_micro = pm["O"], pm["H"], pm["L"], pm["C"]
    valid_micro = pm["valid"]
    pk = f"{mtf}->{utf}"

    def _run_mode(is_eh05: bool) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        last_micro_idx = -999
        for T in range(warmup, n_macro - 1):
            at_M = A_macro[T]
            if at_M is None or at_M <= 0:
                continue
            if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
                continue
            if any(M_macro[p][T - 5] is None for p in (10, 20, 35, 60)):
                continue
            m5_M, m10_M, m20_M, m35_M, m60_M = M_macro[5][T], M_macro[10][T], M_macro[20][T], M_macro[35][T], M_macro[60][T]
            is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
            is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
            if not (is_short_env or is_long_env):
                continue
            side = -1 if is_short_env else +1
            slope_m20 = side * (m20_M - M_macro[20][T - 2]) / at_M
            prev_slope_m20 = side * (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
            curvature_m20 = slope_m20 - prev_slope_m20
            fan_spread = abs(m20_M - m60_M) / at_M
            d5_recent = side * (m20_M - M_macro[20][T - 5]) / at_M if T >= 10 and M_macro[20][T - 5] is not None else slope_m20
            d5_prior = side * (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M if T >= 10 and M_macro[20][T - 10] is not None else slope_m20
            true_trend_accel = abs(d5_recent - d5_prior)
            std_m20_ok = (slope_m20 > 0.05) and (curvature_m20 >= -0.15) and (fan_spread <= 3.5) and (true_trend_accel <= 1.2)
            slope_m35_5 = side * (m35_M - M_macro[35][T - 5]) / at_M
            spread_20_35_now = side * (m20_M - m35_M) / at_M
            m35_carrier_ok = (slope_m35_5 >= 0.25) and (spread_20_35_now >= 0.35) and (slope_m20 > -0.10) and (fan_spread <= 3.5) and (true_trend_accel <= 1.2)
            is_m35_unlock_branch = (not std_m20_ok) and m35_carrier_ok
            if not (std_m20_ok or m35_carrier_ok):
                continue
            if use_macro_river:
                if not core.check_macro_river_120_168(M_macro, A_macro, T, side):
                    continue
            else:
                slope_m60_5 = side * (m60_M - M_macro[60][T - 5]) / at_M
                std_f2_order = (m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)
                if not std_f2_order or slope_m60_5 < -0.05 or fan_spread < 0.45:
                    continue
                cross_cnt = 0
                for k in range(max(1, T - 14), T + 1):
                    d_curr = M_macro[10][k] - M_macro[20][k]
                    d_prev = M_macro[10][k - 1] - M_macro[20][k - 1]
                    if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                        cross_cnt += 1
                if cross_cnt > (2 if is_m35_unlock_branch else 1):
                    continue
            bars_m_inside = mp.get(T + 1, [])
            for idx_m in bars_m_inside:
                if idx_m - last_micro_idx < 6 or not valid_micro[idx_m] or idx_m < 35:
                    continue
                at_m = A_micro[idx_m]
                if at_m is None or at_m <= 0 or any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                    continue
                om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
                if hm - lm <= 0:
                    continue
                prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
                m3_m, m5_m, m10_m, m20_m = M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m]
                if is_m35_unlock_branch:
                    if side * (cm - m20_M) < -0.05 * at_M or side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M < -0.03:
                        continue
                if side == -1:
                    touch_ok = ((hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)) and (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
                else:
                    touch_ok = ((lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)) and (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
                if not touch_ok:
                    continue
                signed_dist_m20 = side * (cm - m20_m) / at_m
                signed_dist_m10 = side * (cm - m10_m) / at_m
                is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
                if side == -1:
                    std_sync_trig = is_converged and core.check_true_turn_sync(M_micro, idx_m, side) and (cm < om) and (cm < m5_m)
                else:
                    std_sync_trig = is_converged and core.check_true_turn_sync(M_micro, idx_m, side) and (cm > om) and (cm > m5_m)
                trig_base = (-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0) and std_sync_trig
                trig_min3 = False
                if not trig_base:
                    if is_eh05:
                        trig_min3 = _check_minimal_3param_5ma_upper(M_micro, C_micro, O_micro, A_micro, idx_m, side, 2.50)
                    else:
                        trig_min3 = core.check_minimal_3param_5ma(M_micro, C_micro, O_micro, A_micro, idx_m, side, strict_deep_fan=True)
                if trig_base or trig_min3:
                    last_micro_idx = idx_m
                    if idx_m < min_sig_idx:
                        break
                    entry_p = C_micro[idx_m]
                    sl_p = (max(H_micro[idx_m], prev_hm) + tick_size) if side == -1 else (min(L_micro[idx_m], prev_lm) - tick_size)
                    risk = max(abs(entry_p - sl_p), 0.5 * at_m)
                    rv = core.compute_macro_river_state(pM, T, side)
                    out.append({
                        "sym": sym,
                        "symbol": sym,
                        "name": name,
                        "sector": sector,
                        "side": side,
                        "entry_idx": idx_m,
                        "entry_ts": int(ds_m[idx_m]["time"]),
                        "entry_time": ds_m[idx_m].get("source_time", ""),
                        "entry_p": entry_p,
                        "sl_p": sl_p,
                        "risk": risk,
                        "tick_size": tick_size,
                        "T_closed": T,
                        "macro_tf": mtf,
                        "micro_tf": utf,
                        "pair": pk,
                        "branch": "D1_Ext_250" if (trig_min3 and signed_dist_m20 > 1.75) else "Min3_5MA",
                        "dist_m20": round(signed_dist_m20, 3),
                        "signal_id": f"{sym}_H05_{pk}_{ds_m[idx_m]['time']}_{side}",
                        **rv,
                    })
                    break
        return out

    e0_list = _run_mode(False)
    eh05_list = _run_mode(True)
    e0_keys = {(int(x["entry_idx"]), int(x["side"])) for x in e0_list}
    return [x for x in eh05_list if (int(x["entry_idx"]), int(x["side"])) not in e0_keys]


_FROZEN_SCAN_DEPS: dict[str, Any] | None = None


def _get_frozen_scan_deps() -> dict[str, Any]:
    """Lazily import frozen D-61 / Run 121 scanner modules without circular imports."""
    global _FROZEN_SCAN_DEPS
    if _FROZEN_SCAN_DEPS is not None:
        return _FROZEN_SCAN_DEPS
    import importlib.util
    import numpy as np

    r87_p = PROJECT_ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
    r93_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
    r99_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
    r102_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"
    r116_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"
    r118_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore"
    r121_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore"
    r123_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
    r124_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
    r125_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
    r131_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
    r132_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore"
    r133_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore"
    r134_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore"
    r135_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore"
    r138_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"
    r139_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore"
    r137_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore"
    r141_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore"
    r147_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
    r149_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore"
    r151_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore"
    r152_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore"
    r154_dir = PROJECT_ROOT / "e08_backtest/runs/2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore"
    for d in (
        r93_dir, r99_dir, r102_dir, r116_dir, r118_dir, r121_dir, r123_dir, r124_dir, r125_dir,
        r131_dir, r132_dir, r133_dir, r134_dir, r135_dir, r137_dir, r138_dir, r139_dir, r141_dir,
        r147_dir, r149_dir, r151_dir, r152_dir, r154_dir,
    ):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))

    _saved_qp = dict(core.QUALITY_PRIO)
    spec87 = importlib.util.spec_from_file_location("r87_shadow_live", r87_p)
    assert spec87 is not None and spec87.loader is not None
    r87 = importlib.util.module_from_spec(spec87)
    spec87.loader.exec_module(r87)

    import run116_dynamic_strend_explore as r116_p1
    import run118_unified_same_denom as r118
    import run121_bugfix_zeroparam_ablation as r121
    import run123_strend_3stage_and_standalone_accounts as r123
    import run124_ma20_straight_ma35_arc_small_tf_explore as r124
    import run125_universal_spine_and_1to4_lots_explore as r125
    import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131
    import run133_subvalley_reset_and_shadow_d65_benchmark_explore as r133
    import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134
    import run135_pool1_v2_and_pool123_stack_relay_explore as r135
    import run137_pool1_v3_gap_pierce_and_b3a_subvalley_explore as r137
    import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138
    import run139_terminal_wobble_slow_s_reentry_explore as r139
    import run141_char1_v2_queue_pinch_patch_explore as r141
    import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147
    import run149_universal_phys_gate_and_long_short_routing_explore as r149
    import run151_onset_momdecay_and_multi_account_k1_explore as r151
    import run152_wta_3tier_zc_nodeeplong_and_seat23_24_audit_explore as r152
    import run154_sb1_repro_c1_drawers_tfpair_and_exit_explore as r154
    from s_background_scorer_v2_frozen import BG_MAS, score_s_background
    from s_curve_detector_v2_frozen import check_s_trend_signal
    from s_curve_detector_v2_1_h25 import (
        FIXED3_PAIRS,
        H25_FIVE_PAIRS,
        compute_h25_cluster_stop,
        prepare_chart_arrays,
    )
    from s_fan_relay_v2_frozen import evaluate_fan_relay
    from s_m6_goodk_v22_no_step5_6 import check_m6_multi_entry_k, check_m6_single_entry_k, kbar_frozen

    _FROZEN_SCAN_DEPS = {
        "np": np,
        "r87": r87,
        "r116_p1": r116_p1,
        "r118": r118,
        "r121": r121,
        "r123": r123,
        "r124": r124,
        "r125": r125,
        "r131": r131,
        "r133": r133,
        "r134": r134,
        "r135": r135,
        "r137": r137,
        "r138": r138,
        "r139": r139,
        "r141": r141,
        "r147": r147,
        "r149": r149,
        "r151": r151,
        "r152": r152,
        "r154": r154,
        "cost_table": r123.load_full_cost_table(),
        "BG_MAS": BG_MAS,
        "ALL_MAS": set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120, 168, 300},
        "FIXED3_PAIRS": FIXED3_PAIRS,
        "H25_FIVE_PAIRS": H25_FIVE_PAIRS,
        "score_s_background": score_s_background,
        "check_s_trend_signal": check_s_trend_signal,
        "compute_h25_cluster_stop": compute_h25_cluster_stop,
        "prepare_chart_arrays": prepare_chart_arrays,
        "evaluate_fan_relay": evaluate_fan_relay,
        "check_m6_single_entry_k": check_m6_single_entry_k,
        "check_m6_multi_entry_k": check_m6_multi_entry_k,
        "kbar_frozen": kbar_frozen,
    }
    core.QUALITY_PRIO.clear()
    core.QUALITY_PRIO.update(_saved_qp)
    return _FROZEN_SCAN_DEPS


def _scan_m1_fan_onset_live(
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    tick_size: float,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    """Run 123 M1_FanExpand_Onset scanner for shadow paper ledger."""
    M, O, H, L, C, A = prep["M"], prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    n = prep["n"]
    is_small = tf in ("3m", "5m", "10m", "15m", "30m")
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        last_j = -999
        prev_cond_ok = False
        for j in range(65, n):
            if not prep["valid"][j]:
                prev_cond_ok = False
                continue
            at_j = A[j]
            if at_j is None or at_j <= 0:
                prev_cond_ok = False
                continue
            vals = (M[5][j], M[10][j], M[20][j], M[35][j], M[10][j - 3], M[20][j - 3], M[35][j - 5], M[10][j - 1], M[20][j - 1], M[35][j - 1])
            if any(v is None for v in vals):
                prev_cond_ok = False
                continue
            order_ok = (M[5][j] > M[10][j] > M[20][j] > M[35][j]) if side == 1 else (M[5][j] < M[10][j] < M[20][j] < M[35][j])
            slp_ok = (
                side * (M[10][j] - M[10][j - 3]) > 0.0
                and side * (M[20][j] - M[20][j - 3]) > 0.0
                and side * (M[35][j] - M[35][j - 5]) > 0.0
            )
            dg10_20 = side * ((M[10][j] - M[20][j]) - (M[10][j - 1] - M[20][j - 1]))
            dg20_35 = side * ((M[20][j] - M[35][j]) - (M[20][j - 1] - M[35][j - 1]))
            exp_ok = bool(order_ok and slp_ok and dg10_20 > 0.0 and dg20_35 > 0.0)
            is_onset = exp_ok and (not prev_cond_ok)
            prev_cond_ok = exp_ok
            if not is_onset or (j - last_j < 6):
                continue
            cm, om = C[j], O[j]
            if side * (cm - om) <= 0.0 or side * (cm - M[5][j]) <= 0.0:
                continue
            dist20 = side * (cm - M[20][j]) / at_j
            if not (0.0 < dist20 <= 2.20):
                continue
            rv_state = _compute_single_chart_river_state(prep, j, side)
            if rv_state == "counter_river_headwind":
                continue
            sl_p = (min(L[j], L[j - 1], M[10][j]) - tick_size) if side == 1 else (max(H[j], H[j - 1], M[10][j]) + tick_size)
            stop_dist = max(abs(cm - sl_p), tick_size)
            if is_small and (stop_dist / tick_size) + 1e-9 < 14.0:
                continue
            last_j = j
            if j < min_sig_idx:
                continue
            risk = max(stop_dist, 0.5 * at_j)
            sl_eff = (cm - risk) if side == 1 else (cm + risk)
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j, "entry_ts": int(bars[j]["time"]),
                "entry_time": bars[j].get("source_time", ""),
                "entry_p": cm, "sl_p": sl_eff, "risk": risk, "tick_size": tick_size,
                "pair": f"M1_Fan:{tf}", "macro_tf": tf, "micro_tf": tf,
                "branch": "M1_FanExpand", "river_state": rv_state,
                "signal_id": f"{sym}_M1Fan_{tf}_{bars[j]['time']}_{side}",
            })
    return out


def _scan_m2_chan_turn_live(
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    tick_size: float,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    """Run 123 M2_ChannelPullback_Turn scanner for shadow paper ledger."""
    M, O, H, L, C, A = prep["M"], prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    n = prep["n"]
    is_small = tf in ("3m", "5m", "10m", "15m", "30m")
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        last_j = -999
        for j in range(65, n):
            if not prep["valid"][j] or (j - last_j < 6):
                continue
            at_j = A[j]
            if at_j is None or at_j <= 0:
                continue
            vals = (M[3][j], M[3][j - 1], M[5][j], M[10][j], M[20][j], M[35][j], M[35][j - 5], M[60][j], M[60][j - 5])
            if any(v is None for v in vals):
                continue
            bg_ord = (M[20][j] > M[35][j] > M[60][j]) if side == 1 else (M[20][j] < M[35][j] < M[60][j])
            slp35 = side * (M[35][j] - M[35][j - 5]) / at_j
            slp60 = side * (M[60][j] - M[60][j - 5]) / at_j
            if not (bg_ord and slp35 >= 0.08 and slp60 >= -0.03):
                continue
            cross_cnt = 0
            for k in range(max(1, j - 14), j + 1):
                if M[20][k] is not None and M[35][k] is not None and M[20][k - 1] is not None and M[35][k - 1] is not None:
                    dc = M[20][k] - M[35][k]
                    dp = M[20][k - 1] - M[35][k - 1]
                    if dc * dp <= 0 and (abs(dc) > 1e-9 or abs(dp) > 1e-9):
                        cross_cnt += 1
            if cross_cnt > 1:
                continue
            rv_state = _compute_single_chart_river_state(prep, j, side)
            if rv_state == "counter_river_headwind":
                continue
            touched = False
            held_35 = True
            for k in range(j - 4, j + 1):
                if any(M[p][k] is None for p in (10, 35)):
                    held_35 = False
                    break
                ext_k = L[k] if side == 1 else H[k]
                if side * (ext_k - M[10][k]) <= 0.15 * at_j:
                    touched = True
                if side * (C[k] - M[35][k]) < -0.10 * at_j:
                    held_35 = False
                    break
            if not (touched and held_35):
                continue
            if side * (M[3][j] - M[3][j - 1]) <= 0.0:
                continue
            cm, om = C[j], O[j]
            if side * (cm - om) <= 0.0 or side * (cm - M[5][j]) <= 0.0:
                continue
            dist20 = side * (cm - M[20][j]) / at_j
            if not (0.0 <= dist20 <= 2.00):
                continue
            sl_p = (min(L[j - 2], L[j - 1], L[j]) - tick_size) if side == 1 else (max(H[j - 2], H[j - 1], H[j]) + tick_size)
            stop_dist = max(abs(cm - sl_p), tick_size)
            if is_small and (stop_dist / tick_size) + 1e-9 < 14.0:
                continue
            last_j = j
            if j < min_sig_idx:
                continue
            risk = max(stop_dist, 0.5 * at_j)
            sl_eff = (cm - risk) if side == 1 else (cm + risk)
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j, "entry_ts": int(bars[j]["time"]),
                "entry_time": bars[j].get("source_time", ""),
                "entry_p": cm, "sl_p": sl_eff, "risk": risk, "tick_size": tick_size,
                "pair": f"M2_Chan:{tf}", "macro_tf": tf, "micro_tf": tf,
                "branch": "M2_ChanPB", "river_state": rv_state,
                "signal_id": f"{sym}_M2Chan_{tf}_{bars[j]['time']}_{side}",
            })
    return out


def _scan_sb1_intra_live(
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    tick_size: float,
    min_sig_idx: int = 0,
    prep: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run 121 B1_FixOppK_MA35 intraday scanner (`10m/15m/30m`, stop>=14t) for shadow paper ledger."""
    deps = _get_frozen_scan_deps()
    np = deps["np"]
    if prep is None:
        prep = core.prepare_series(bars, include_long_mas=True)
    ch = deps["prepare_chart_arrays"](bars)
    er15 = deps["r116_p1"].compute_er15(ch["c"])
    kser = deps["kbar_frozen"].prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    n = len(bars)
    m6_memo: dict[tuple[int, int], bool] = {}

    def _get_m6(sd: int, jj: int) -> bool:
        if jj < 35 or jj >= n:
            return False
        k = (sd, int(jj))
        v = m6_memo.get(k)
        if v is None:
            s_ok = bool(deps["check_m6_single_entry_k"](kser, jj, sd, return_features_on_fail=False)["passed"])
            v = s_ok or bool(deps["check_m6_multi_entry_k"](kser, jj, sd, box_len=4, return_features_on_fail=False)["passed"])
            m6_memo[k] = v
        return v

    out: list[dict[str, Any]] = []
    start_j = max(65, int(min_sig_idx))
    if start_j >= n:
        return out
    for side in (1, -1):
        scans, masks = deps["r118"].build_unified_masks(ch, er15, side, min_j=38)
        u2_mask = masks["e2_all"] | masks["shallow"]
        cand_js = [int(x) for x in (np.where(u2_mask[start_j:n])[0] + start_j)]
        for j_c in cand_js:
            g = deps["r121"].gate_b0_b3("B1_FixOppK_MA35", j_c, side, ch, scans, masks, _get_m6(side, j_c), tick_size, is_small=True)
            if g is None:
                continue
            fp, _w, sl_box, risk, stop_dist = g
            if (stop_dist / tick_size) + 1e-9 < 14.0:
                continue
            cm = float(ch["c"][j_c])
            sl_eff = (cm - risk) if side == 1 else (cm + risk)
            rv_state = _compute_single_chart_river_state(prep, j_c, side)
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j_c, "entry_ts": int(bars[j_c]["time"]),
                "entry_time": bars[j_c].get("source_time", ""),
                "entry_p": cm, "sl_p": sl_eff, "risk": risk, "tick_size": tick_size,
                "pair": f"B1:{tf}({fp[0]}/{fp[1]})", "macro_tf": tf, "micro_tf": tf,
                "branch": "S_B1_Intra", "river_state": rv_state,
                "signal_id": f"{sym}_SB1_{tf}_{bars[j_c]['time']}_{side}",
            })
    return out


def _prepare_micro_lego_ctx(
    bars: list[dict[str, Any]],
    tick_size: float,
) -> dict[str, Any]:
    """Prepare shared Run 121/124/125/135 chart arrays & river helpers once per (symbol, tf)."""
    deps = _get_frozen_scan_deps()
    np = deps["np"]
    prep = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch = deps["prepare_chart_arrays"](bars)
    deps["r124"].ensure_extra_mas(ch, periods=deps["r125"].EXTRA_SPINE_MAS)
    for p_l in (120, 168, 300):
        ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
    deps["r134"]._ensure_ma50(ch)
    return {"bars": bars, "prep": prep, "ch": ch, "tick": tick_size}


def _scan_sb1_raw_items_live(
    ctx: dict[str, Any],
    tf: str,
    min_sig_idx: int = 0,
) -> dict[int, list[tuple[int, str, float, float, float, float, int, str]]]:
    """Shared causal Run 121 B1_FixOppK_MA35 raw scanner returning per-side tuples."""
    deps = _get_frozen_scan_deps()
    np = deps["np"]
    bars = ctx["bars"]
    ch = ctx["ch"]
    tick_size = float(ctx["tick"])
    n = len(bars)
    start_j = max(125, int(min_sig_idx))
    by_side: dict[int, list[tuple[int, str, float, float, float, float, int, str]]] = {1: [], -1: []}
    if start_j >= n:
        return by_side

    er15 = deps["r116_p1"].compute_er15(ch["c"])
    kser = deps["kbar_frozen"].prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    is_small = tf in ("3m", "5m", "10m", "15m", "30m")
    m6_memo: dict[tuple[int, int], bool] = {}

    def _get_m6(sd: int, jj: int) -> bool:
        if jj < 35 or jj >= n:
            return False
        k = (sd, int(jj))
        v = m6_memo.get(k)
        if v is None:
            v = bool(deps["r118"].check_m6_d62(kser, jj, sd))
            m6_memo[k] = v
        return v

    for side in (1, -1):
        scans, masks = deps["r118"].build_unified_masks(ch, er15, side, min_j=38)
        u2_mask = masks["e2_all"] | masks["shallow"]
        cand_js = [int(x) for x in (np.where(u2_mask[start_j:n])[0] + start_j)]
        for j_c in cand_js:
            g = deps["r121"].gate_b0_b3(
                "B1_FixOppK_MA35", j_c, side, ch, scans, masks, _get_m6(side, j_c), tick_size, is_small=is_small
            )
            if g is None:
                continue
            fp, _w, sl_box, risk, stop_dist = g
            if is_small and (stop_dist / tick_size) + 1e-9 < 14.0:
                continue
            atr_j = float(ch["atr_eff"][j_c])
            tier, rv = deps["r125"].classify_tier_1to4(ch, j_c, side)
            by_side[side].append(
                (j_c, f"{fp[0]}/{fp[1]}", float(sl_box), float(risk), float(stop_dist), atr_j, int(tier), str(rv))
            )
    return by_side


def _build_macro_ok_mask_live(
    pM: dict[str, Any], m2M: dict[int, int] | list[int], n_micro: int, side: int
) -> list[bool]:
    """Strictly causal closed macro bar trend + non-counter-river mask mapped onto micro bars."""
    ma20 = pM["M"][20]
    ma35 = pM["M"][35]
    cM = pM["C"]
    n_M = len(cM)
    ok_T: dict[int, bool] = {}
    out = [False] * n_micro
    for j_c in range(n_micro):
        T_cl = int(m2M[j_c]) if isinstance(m2M, (list, tuple)) else int(m2M.get(j_c, -1))
        if T_cl < 35 or T_cl >= n_M:
            continue
        cached = ok_T.get(T_cl)
        if cached is None:
            m20, m20_p, m35, cv = ma20[T_cl], ma20[T_cl - 1], ma35[T_cl], cM[T_cl]
            if m20 is None or m20_p is None or m35 is None or cv is None:
                cached = False
            else:
                v_ok = (
                    (side * (float(m20) - float(m35)) > 0.0)
                    and (side * (float(m20) - float(m20_p)) > 0.0)
                    and (side * (float(cv) - float(m20)) > 0.0)
                )
                cached = bool(v_ok and core.compute_macro_river_state(pM, T_cl, side).get("river_state") != "counter_river_headwind")
            ok_T[T_cl] = cached
        out[j_c] = cached
    return out


def _scan_sb1_stepbe_w25_live(
    ctx: dict[str, Any],
    sb1_raw: dict[int, list[tuple[int, str, float, float, float, float, int, str]]],
    tf: str,
    sym: str,
    name: str,
    sector: str,
) -> list[dict[str, Any]]:
    """Lego plugin scanner: A1_SingleChart_River x B2_SB1 x C1_W25 (<=2.5*ATR) on 10m/15m/30m."""
    bars = ctx["bars"]
    ch = ctx["ch"]
    tick_size = float(ctx["tick"])
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        for j_c, fp_lbl, sl_box, risk, stop_dist, atr_j, tier, rv in sb1_raw[side]:
            if rv == "counter_river_headwind" or atr_j <= 0.0 or stop_dist > 2.5 * atr_j:
                continue
            cm = float(ch["c"][j_c])
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j_c, "entry_ts": int(bars[j_c]["time"]),
                "entry_time": bars[j_c].get("source_time", ""),
                "entry_p": cm, "sl_p": sl_box, "risk": risk, "tick_size": tick_size,
                "pair": f"S-B1_W25:{tf}", "macro_tf": tf, "micro_tf": tf,
                "tier": tier, "branch": f"B1_W25({fp_lbl})", "river_state": rv,
                "signal_id": f"{sym}_SB1W25_{tf}_{bars[j_c]['time']}_{side}",
            })
    return out


def _scan_u3_wave_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    """Lego plugin scanner: A1_SingleChart_River x B3_U3 (MA7..35 spine resonance) on 10m/30m/60m."""
    deps = _get_frozen_scan_deps()
    np = deps["np"]
    bars = ctx["bars"]
    ch = ctx["ch"]
    tick_size = float(ctx["tick"])
    n = len(bars)
    start_j = max(125, int(min_sig_idx))
    if start_j >= n:
        return []
    is_small = tf in ("3m", "5m", "10m", "15m", "30m")
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        um = deps["r125"].compute_universal_masks(ch, side)
        cand_js = [int(x) for x in (np.where(um["u3"][start_j:n])[0] + start_j)]
        for j_c in cand_js:
            sl_p, r_den, st_ticks = deps["r124"].causal_swing_stop(ch, j_c, side, tick_size, atr_floor=0.5)
            if is_small and st_ticks + 1e-9 < 14.0:
                continue
            tier, rv = deps["r125"].classify_tier_1to4(ch, j_c, side)
            if rv == "counter_river_headwind":
                continue
            cm = float(ch["c"][j_c])
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j_c, "entry_ts": int(bars[j_c]["time"]),
                "entry_time": bars[j_c].get("source_time", ""),
                "entry_p": cm, "sl_p": float(sl_p), "risk": float(r_den), "tick_size": tick_size,
                "pair": f"U3:{tf}", "macro_tf": tf, "micro_tf": tf,
                "tier": int(tier), "branch": f"U3_T{int(tier)}L", "river_state": rv,
                "signal_id": f"{sym}_U3Wave_{tf}_{bars[j_c]['time']}_{side}",
            })
    return out


def _scan_fsb1_fractal_live(
    pM: dict[str, Any],
    m2M_exec: dict[int, int] | list[int],
    ds_m: list[dict[str, Any]],
    sb1_raw: dict[int, list[tuple[int, str, float, float, float, float, int, str]]],
    mtf: str,
    utf: str,
    sym: str,
    name: str,
    sector: str,
    tick_size: float,
) -> list[dict[str, Any]]:
    """Lego plugin scanner: A2_FractalPair_M2m x B2_SB1 x C1_W25 (<=2.5*ATR)."""
    n_m = len(ds_m)
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        mac_ok = _build_macro_ok_mask_live(pM, m2M_exec, n_m, side)
        for j_c, fp_lbl, sl_box, risk, stop_dist, atr_j, tier, _rv_m in sb1_raw[side]:
            if j_c >= n_m or (not mac_ok[j_c]) or atr_j <= 0.0 or stop_dist > 2.5 * atr_j:
                continue
            T_cl = int(m2M_exec[j_c]) if isinstance(m2M_exec, (list, tuple)) else int(m2M_exec.get(j_c, -1))
            rv_M = core.compute_macro_river_state(pM, T_cl, side)
            cm = float(ds_m[j_c]["close"])
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j_c, "entry_ts": int(ds_m[j_c]["time"]),
                "entry_time": ds_m[j_c].get("source_time", ""),
                "entry_p": cm, "sl_p": sl_box, "risk": risk, "tick_size": tick_size,
                "T_closed": T_cl, "pair": f"{mtf}->{utf}", "macro_tf": mtf, "micro_tf": utf,
                "tier": tier, "branch": f"F_SB1({fp_lbl})",
                "river_state": str(rv_M.get("river_state") or "all_aligned_with_river"),
                "signal_id": f"{sym}_FSB1_{mtf}->{utf}_{ds_m[j_c]['time']}_{side}",
            })
    return out


def _apply_tier_weight_to_sim(sim_res: dict[str, Any], weight: float) -> dict[str, Any]:
    """Scale simulated R returns linearly by tier lot weight when a plugin uses C2_Tiered."""
    if abs(weight - 1.0) <= 1e-12:
        return sim_res
    out = dict(sim_res)
    for k in ("ret_r", "net_1t_r", "net_2t_r"):
        if k in out and out[k] is not None:
            out[k] = float(out[k]) * weight
    out["risk_weight"] = float(weight)
    return out


U3_TIER_WEIGHTS: dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}


def _scan_gear_plugin_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
    *,
    max_atr_stop_mult: float = 2.5,
    min_stop_ticks_small: float = 14.0,
    with_tier: bool = False,
    allowed_gears: tuple[int, ...] = (1, 2, 3),
    allowed_river_states: tuple[str, ...] | None = None,
    pair_prefix: str = "Gear",
    sig_tag: str = "Gear",
) -> list[dict[str, Any]]:
    """Shared retro-fit plugin scanner for single-TF 3-gear upgrades (P-G10m_StepBE_W25 & P-G120_Tiered)."""
    deps = _get_frozen_scan_deps()
    ch = ctx["ch"]
    bars = ctx["bars"]
    tick_size = float(ctx["tick"])
    is_small = tf in ("3m", "5m", "10m", "15m", "30m")
    raw_sigs = _scan_single_chart_gear(ctx["prep"], bars, tf, sym, name, sector, tick_size, min_sig_idx=min_sig_idx)
    out: list[dict[str, Any]] = []
    for sg in raw_sigs:
        rv_state = str(sg.get("river_state") or "")
        if rv_state == "counter_river_headwind":
            continue
        if int(sg.get("gear", 0)) not in allowed_gears:
            continue
        if allowed_river_states is not None and rv_state not in allowed_river_states:
            continue
        j_e = int(sg["entry_idx"])
        risk = float(sg["risk"])
        if is_small and (risk / tick_size) + 1e-9 < min_stop_ticks_small:
            continue
        atr_j = float(ch["atr_eff"][j_e])
        stop_dist = abs(float(sg["entry_p"]) - float(sg["sl_p"]))
        if max_atr_stop_mult > 0.0 and (atr_j <= 0.0 or stop_dist > max_atr_stop_mult * atr_j):
            continue
        side = int(sg["side"])
        tier = int(deps["r125"].classify_tier_1to4(ch, j_e, side)[0]) if with_tier else 1
        out.append({
            **sg,
            "pair": f"{pair_prefix}:{tf}",
            "tier": tier,
            "branch": f"{sig_tag}_T{tier}L" if with_tier else f"{sig_tag}_{sg.get('branch', '')}",
            "signal_id": f"{sym}_{sig_tag}_{tf}_{bars[j_e]['time']}_{side}",
        })
    return out


def _scan_zp_subvalley_lc6_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    """Zero-parameter sub-valley FirstResume scanner (`5m + 10m`, LowCost6 symbols, `>=8t & cr_d57<=0.18`)."""
    deps = _get_frozen_scan_deps()
    root = sym.split("@", 1)[-1]
    if root not in deps["r133"].LOWCOST6_ROOTS:
        return []
    cost_info = deps["cost_table"].get(root)
    if not cost_info:
        return []
    bars = ctx["bars"]
    ch = ctx["ch"]
    tick_size = float(ctx["tick"])
    start_j = max(125, int(min_sig_idx))
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        for sg in deps["r133"].scan_zero_param_subvalley_resume(ch, tick_size, side, min_j=start_j):
            rk = float(sg["risk"])
            cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)
            if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_d57 > 0.18 + 1e-9:
                continue
            j_c = int(sg["j"])
            cm = float(ch["c"][j_c])
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j_c, "entry_ts": int(bars[j_c]["time"]),
                "entry_time": bars[j_c].get("source_time", ""),
                "entry_p": cm, "sl_p": float(sg["sl_p"]), "risk": rk, "tick_size": tick_size,
                "pair": f"SubV:{tf}", "macro_tf": tf, "micro_tf": tf,
                "tier": 1, "branch": "ZP_SubV_First", "river_state": str(sg["rv"]),
                "signal_id": f"{sym}_ZPSubV_{tf}_{bars[j_c]['time']}_{side}",
            })
    return out


def _scan_nr_p1_b3b_lc6_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    """Run 135 NR-P1v2_B3B_LC6_Youth scanner (`3m/5m/10m`, LowCost6 symbols, `>=8t & cr_d57<=0.18`)."""
    deps = _get_frozen_scan_deps()
    root = sym.split("@", 1)[-1]
    if root not in deps["r133"].LOWCOST6_ROOTS:
        return []
    cost_info = deps["cost_table"].get(root)
    if not cost_info:
        return []
    bars = ctx["bars"]
    ch = ctx["ch"]
    tick_size = float(ctx["tick"])
    start_j = max(125, int(min_sig_idx))
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        for sg in deps["r135"].scan_pool_v2(
            ch, tick_size, side, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=start_j
        ):
            if str(sg.get("branch")) != "B3B" or not bool(sg.get("youth_strict")):
                continue
            rk = float(sg["risk"])
            cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)
            if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_d57 > 0.18 + 1e-9:
                continue
            j_c = int(sg["j"])
            cm = float(ch["c"][j_c])
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j_c, "entry_ts": int(bars[j_c]["time"]),
                "entry_time": bars[j_c].get("source_time", ""),
                "entry_p": cm, "sl_p": float(sg["sl_p"]), "risk": rk, "tick_size": tick_size,
                "pair": f"P1B3B:{tf}", "macro_tf": tf, "micro_tf": tf,
                "tier": 1, "branch": "NR_P1_B3B_Youth", "river_state": str(sg["rv"]),
                "signal_id": f"{sym}_NRP1B3B_{tf}_{bars[j_c]['time']}_{side}",
            })
    return out


def _scan_nr_p3_big_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    """Run 135 P3|Big_120m_2d (10-20-35 Pool 3) scanner (`120m/240m/1d/2d`, all 15 symbols)."""
    deps = _get_frozen_scan_deps()
    bars = ctx["bars"]
    ch = ctx["ch"]
    tick_size = float(ctx["tick"])
    start_j = max(125, int(min_sig_idx))
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        for sg in deps["r135"].scan_pool_v2(
            ch, tick_size, side, p_sub=3, p_in=5, p_anchor=5, p_spine=10, p_slow=20, p_outer=35, min_j=start_j
        ):
            j_c = int(sg["j"])
            cm = float(ch["c"][j_c])
            rk = float(sg["risk"])
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j_c, "entry_ts": int(bars[j_c]["time"]),
                "entry_time": bars[j_c].get("source_time", ""),
                "entry_p": cm, "sl_p": float(sg["sl_p"]), "risk": rk, "tick_size": tick_size,
                "pair": f"P3Big:{tf}", "macro_tf": tf, "micro_tf": tf,
                "tier": 1, "branch": f"NR_P3_{sg['branch']}", "river_state": str(sg["rv"]),
                "signal_id": f"{sym}_NRP3Big_{tf}_{bars[j_c]['time']}_{side}",
            })
    return out


def _get_pa_v1(ctx: dict[str, Any], pf: int, ps: int, side: int) -> dict[str, Any]:
    cache = ctx.setdefault("pa_v1", {})
    key = (int(pf), int(ps), int(side))
    if key not in cache:
        cache[key] = _get_frozen_scan_deps()["r138"].compute_pair_terminal_arrays(ctx["ch"], pf, ps, side)
    return cache[key]


def _get_pa_v2_map(ctx: dict[str, Any]) -> dict[tuple[int, int, int], dict[str, Any]]:
    cache = ctx.get("pa_v2_map")
    if cache is None:
        r141 = _get_frozen_scan_deps()["r141"]
        ch = ctx["ch"]
        cache = {
            (pf, ps, sd): r141.compute_patched_terminal_arrays(ch, pf, ps, sd)
            for pf, ps in ((5, 10), (10, 20), (20, 35))
            for sd in (1, -1)
        }
        ctx["pa_v2_map"] = cache
    return cache


def _scan_pg10m_char1v2_r2_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
    min_stop_ticks_small: float = 14.0,
    *,
    wobble_key: str = "patch_a",
    pair_prefix: str = "G10m_C1v2R2",
    sig_tag: str = "PG10mC1v2R2",
) -> list[dict[str, Any]]:
    """Run 139/141 A2_Char1(v1/v2)+R2 scanner (`10m · Tangle · G1/G2 · W25 · Char1 skip + R2_BufferResetBreak`)."""
    deps = _get_frozen_scan_deps()
    ch = ctx["ch"]
    bars = ctx["bars"]
    tick_size = float(ctx["tick"])
    is_small = tf in ("3m", "5m", "10m", "15m", "30m")
    raw_sigs = _scan_single_chart_gear(ctx["prep"], bars, tf, sym, name, sector, tick_size, min_sig_idx=65)
    pa_map = _get_pa_v2_map(ctx)
    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}
    branch_prefix = sig_tag[:-2] if sig_tag.endswith("R2") else sig_tag

    out: list[dict[str, Any]] = []
    skipped_ev: list[tuple[int, int, int]] = []
    for sg in raw_sigs:
        rv_state = str(sg.get("river_state") or "")
        if rv_state != "inside_river_tangle":
            continue
        gear = int(sg.get("gear", 0))
        if gear not in (1, 2):
            continue
        j_e = int(sg["entry_idx"])
        risk = float(sg["risk"])
        if is_small and (risk / tick_size) + 1e-9 < min_stop_ticks_small:
            continue
        atr_j = float(ch["atr_eff"][j_e])
        stop_dist = abs(float(sg["entry_p"]) - float(sg["sl_p"]))
        if not (atr_j > 0.0 and stop_dist <= 2.5 * atr_j):
            continue
        sd = int(sg["side"])
        pf, ps = gear_to_pair.get(gear, (10, 20))
        pa = pa_map[(pf, ps, sd)]
        is_c1 = bool(pa[wobble_key][j_e] or pa[wobble_key][j_e - 1])
        if is_c1:
            skipped_ev.append((j_e, sd, gear))
        elif j_e >= min_sig_idx:
            out.append({
                **sg,
                "pair": f"{pair_prefix}:{tf}",
                "tier": 1,
                "branch": f"{branch_prefix}_{sg.get('branch', '')}",
                "signal_id": f"{sym}_{sig_tag}_{tf}_{bars[j_e]['time']}_{sd}",
            })

    re_sigs = deps["r139"].scan_slow_s_reentry_candidates(
        ctx["prep"], ch, bars, pa_map, tf, sym, name, sector, tick_size, skipped_ev, mode="R2_BufferResetBreak"
    )
    for rsg in re_sigs:
        jr = int(rsg["entry_idx"])
        if jr < min_sig_idx:
            continue
        rk_r = float(rsg["risk"])
        if is_small and (rk_r / tick_size) + 1e-9 < min_stop_ticks_small:
            continue
        atr_r = float(ch["atr_eff"][jr])
        sl_r = float(rsg["sl_p"])
        if not (atr_r > 0.0 and abs(float(rsg["entry_p"]) - sl_r) <= 2.5 * atr_r):
            continue
        sd_r = int(rsg["side"])
        out.append({
            **rsg,
            "pair": f"{pair_prefix}:{tf}",
            "tier": 1,
            "branch": f"{branch_prefix}_R2",
            "signal_id": f"{sym}_{sig_tag}_{tf}_{bars[jr]['time']}_{sd_r}_R2",
        })
    out.sort(key=lambda x: (int(x["entry_idx"]), int(x["side"])))
    return out


def _scan_zp_subvalley_skip510_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    """Run 140 ZP_E1_Skip510 scanner (`5m + 10m`, LowCost6, skip Char1_v1 on MA5/10)."""
    bars = ctx["bars"]
    base_sigs = _scan_zp_subvalley_lc6_live(ctx, tf, sym, name, sector, min_sig_idx=min_sig_idx)
    out: list[dict[str, Any]] = []
    for sg in base_sigs:
        j_e = int(sg["entry_idx"])
        sd = int(sg["side"])
        c1_510 = _get_pa_v1(ctx, 5, 10, sd)["char1"]
        if j_e > 0 and bool(c1_510[j_e] or c1_510[j_e - 1]):
            continue
        out.append({
            **sg,
            "pair": f"SubVSkip510:{tf}",
            "branch": "ZP_SubV_Skip510",
            "signal_id": f"{sym}_ZPSubVSkip510_{tf}_{bars[j_e]['time']}_{sd}",
        })
    return out


def _scan_nr_p1_b3b_x1d_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
) -> list[dict[str, Any]]:
    """Run 140 NR_X1d_Band15_30R scanner (`3m/5m/10m`, LowCost6, attaches Char1(5/10|10/20) wobble mask for X1d exit)."""
    bars = ctx["bars"]
    base_sigs = _scan_nr_p1_b3b_lc6_live(ctx, tf, sym, name, sector, min_sig_idx=min_sig_idx)
    out: list[dict[str, Any]] = []
    for sg in base_sigs:
        j_e = int(sg["entry_idx"])
        sd = int(sg["side"])
        wob_mask = _get_pa_v1(ctx, 5, 10, sd)["char1"] | _get_pa_v1(ctx, 10, 20, sd)["char1"]
        out.append({
            **sg,
            "pair": f"P1B3BX1d:{tf}",
            "branch": "NR_P1_B3B_X1d",
            "signal_id": f"{sym}_NRP1B3BX1d_{tf}_{bars[j_e]['time']}_{sd}",
            "_wob_mask": wob_mask,
        })
    return out


def _get_wta_zc3t_ctx(ctx: dict[str, Any], tf: str, sym: str) -> dict[str, Any]:
    """Lazily compute and cache exact Run 152 charts, WT_A, ZC_3Tier_Slope, and E0/Onset candidates per (sym, tf)."""
    cache = ctx.get("_wta_zc3t_cache")
    if cache is not None:
        return cache
    deps = _get_frozen_scan_deps()
    np = deps["np"]
    bars = ctx["bars"]
    tick_size = float(ctx["tick"])
    ch, _ = deps["r147"]._prepare_full_ch(bars, prep=None)
    act20 = deps["r149"].compute_active20_ratio(ch, tick_size)
    atr_arr = np.asarray(ch["atr"], dtype=float)
    root = sym.split("@", 1)[-1]
    cost_info = deps["cost_table"].get(root) or {}
    sides: dict[int, dict[str, Any]] = {}
    for sd in (1, -1):
        rk_m = deps["r147"].compute_regime_and_k_masks(ch, tick_size, sd)
        mb_mask = rk_m["macro_big"]
        pm = deps["r152"].compute_all_pullback_masks(ch, tick_size, sd)
        zc_slope_mask = pm["zc_3tier_slope"]
        p1_raw = [
            s
            for s in deps["r137"].scan_pool_v3(
                ch, tick_size, sd, min_j=125, fix_gap_pierce=False, fix_b3a_subvalley=True
            )
            if bool(s["youth_strict"])
        ]
        p1_by_j: dict[int, dict[str, Any]] = {}
        for s in p1_raw:
            jj = int(s["j"])
            if jj not in p1_by_j or float(s["risk"]) < float(p1_by_j[jj]["risk"]):
                p1_by_j[jj] = s
        zp_v0 = {
            int(s["j"]): s
            for s in deps["r133"].scan_zero_param_subvalley_resume(ch, tick_size, sd, min_j=125)
        }
        zp_up = {
            int(s["j"]): s
            for s in deps["r151"].scan_zp_onset_upgraded(ch, tick_size, sd, min_j=125)
        }

        def _merge(zp_map: dict[int, dict[str, Any]]) -> dict[int, dict[str, Any]]:
            m = dict(zp_map)
            for jj, sb in p1_by_j.items():
                if jj not in m or float(sb["risk"]) < float(m[jj]["risk"]):
                    m[jj] = sb
            return m

        sides[sd] = {
            "mb_mask": mb_mask,
            "zc_slope_mask": zc_slope_mask,
            "e0_map": _merge(zp_v0),
            "onset_map": _merge(zp_up),
        }
    cache = {
        "ch": ch,
        "act20": act20,
        "atr_arr": atr_arr,
        "d57_price": float(cost_info.get("d57_price") or 0.0),
        "has_cost": bool(cost_info),
        "n": len(bars),
        "sides": sides,
    }
    ctx["_wta_zc3t_cache"] = cache
    return cache


def _scan_wta_zc3t_slope_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
    *,
    use_onset: bool = False,
    pair_prefix: str = "WTAE0",
    sig_tag: str = "WTAE0ZC3T",
) -> list[dict[str, Any]]:
    """Run 152 WT_A_Only (`All15 x 8TF 3m..240m x U_Gate2 x WT_A x E0/Onset x ~ZC_3Tier_Slope`) scanner."""
    bars = ctx["bars"]
    if len(bars) < 145:
        return []
    cache = _get_wta_zc3t_ctx(ctx, tf, sym)
    if not cache["has_cost"]:
        return []
    deps = _get_frozen_scan_deps()
    np = deps["np"]
    ch = cache["ch"]
    act20 = cache["act20"]
    atr_arr = cache["atr_arr"]
    d57_price = cache["d57_price"]
    tick_size = float(ctx["tick"])
    start_j = max(125, int(min_sig_idx))
    if start_j >= cache["n"]:
        return []
    map_key = "onset_map" if use_onset else "e0_map"
    branch_lbl = "WTA_Onset_ZC3T_Slope" if use_onset else "WTA_E0_ZC3T_Slope"
    out: list[dict[str, Any]] = []
    for sd in (1, -1):
        sdata = cache["sides"][sd]
        mb_mask = sdata["mb_mask"]
        zc_slope = sdata["zc_slope_mask"]
        for j_e, sig in sorted(sdata[map_key].items()):
            if j_e < start_j:
                continue
            if not bool(mb_mask[j_e]) or bool(zc_slope[j_e]):
                continue
            atr_v = float(atr_arr[j_e])
            if not (np.isfinite(atr_v) and atr_v > 0.0):
                continue
            rk = float(sig["risk"])
            sl_p = float(sig["sl_p"])
            if not deps["r149"].gate_passes(
                "U_Gate2_LowFriction12",
                tf,
                rk / tick_size,
                rk / atr_v,
                atr_v / tick_size,
                d57_price / max(rk, 1e-9),
                float(act20[j_e]),
            ):
                continue
            cm = float(ch["c"][j_e])
            rv = str(sig.get("rv") or deps["r123"].compute_river_state_ch(ch, j_e, sd))
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": sd, "entry_idx": j_e, "entry_ts": int(bars[j_e]["time"]),
                "entry_time": bars[j_e].get("source_time", ""),
                "entry_p": cm, "sl_p": sl_p, "risk": rk, "tick_size": tick_size,
                "pair": f"{pair_prefix}:{tf}", "macro_tf": tf, "micro_tf": tf,
                "tier": 1, "branch": branch_lbl, "river_state": rv,
                "signal_id": f"{sym}_{sig_tag}_{tf}_{bars[j_e]['time']}_{sd}",
            })
    out.sort(key=lambda x: (int(x["entry_idx"]), int(x["side"])))
    return out


_ZC510_SMALL_TFS: frozenset[str] = frozenset(("5m", "10m", "15m", "30m"))


def _strict_bar_close_ts(bar: dict[str, Any], tf: str) -> int:
    """Zero-lookahead bar close timestamp matching run155.bar_close_ts_strict (handles 2d weekend/holiday span)."""
    t_open = int(bar["time"])
    t_base = t_open + int(core.TF_SECONDS[tf])
    if tf != "2d":
        return t_base
    cands = [t_base]
    td = bar.get("trading_date")
    if isinstance(td, str) and len(td) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(f"{td[:10]}T00:00:00+08:00") + 86400)
    be = bar.get("bar_end")
    if isinstance(be, str) and len(be) >= 10:
        cands.append(core.epoch_shanghai_wall_clock(be))
    return max(cands)


def _get_zc510_curv_ctx(ctx: dict[str, Any]) -> dict[str, Any]:
    """Lazily run and cache Run 154 `ZC510_Curv_All` scan per (sym, tf) for #25/#26 A/B seats."""
    cache = ctx.get("_zc510_curv_cache")
    if cache is not None:
        return cache
    deps = _get_frozen_scan_deps()
    prep = ctx["prep"]
    ch = ctx["ch"]
    if 3 not in ch["ma"]:
        deps["r131"]._ensure_ma3(ch)
    tick_size = float(ctx["tick"])
    resets = prep["resets"]
    hits_by_side = {
        sd: deps["r154"].scan_zc510_variants(ch, tick_size, sd, min_j=65, resets=resets)["ZC510_Curv_All"]
        for sd in (1, -1)
    }
    cache = {"ch": ch, "hits_by_side": hits_by_side}
    ctx["_zc510_curv_cache"] = cache
    return cache


def _scan_zc510_curv_live(
    ctx: dict[str, Any],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    min_sig_idx: int = 0,
    *,
    use_big_a2: bool = False,
    pair_prefix: str = "ZC510All",
    sig_tag: str = "ZC510W3",
    strict_close_ts: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Run 155/156/158 `ZC510_Curv_All + NonCR + G_14t_W25` (+ optional `BigA2`) scanner."""
    bars = ctx["bars"]
    if len(bars) < 100:
        return []
    start_j = max(65, int(min_sig_idx))
    if start_j >= len(bars):
        return []
    deps = _get_frozen_scan_deps()
    np = deps["np"]
    zctx = _get_zc510_curv_ctx(ctx)
    ch = zctx["ch"]
    tick_size = float(ctx["tick"])
    is_small = tf in _ZC510_SMALL_TFS
    branch_prefix = "ZC510_BigA2" if use_big_a2 else "ZC510_All"
    out: list[dict[str, Any]] = []
    for sd in (1, -1):
        for sig in zctx["hits_by_side"][sd]:
            j_e = int(sig["j"])
            if j_e < start_j:
                continue
            aj = float(ch["atr_eff"][j_e])
            if not (np.isfinite(aj) and aj > 0.0):
                continue
            if float(sig["stop_atr"]) > 2.5 + 1e-9:
                continue
            if is_small and float(sig["stop_ticks"]) + 1e-9 < 14.0:
                continue
            rv = str(deps["r123"].compute_river_state_ch(ch, j_e, sd))
            if rv == "counter_river_headwind":
                continue
            w_ord = int(sig["wave_ord"])
            if use_big_a2 and (not is_small) and rv == "all_aligned_with_river" and w_ord >= 2:
                continue
            cm = float(ch["c"][j_e])
            out.append({
                "sym": sym,
                "symbol": sym,
                "name": name,
                "sector": sector,
                "side": sd,
                "entry_idx": j_e,
                "entry_ts": int(bars[j_e]["time"]),
                "entry_time": bars[j_e].get("source_time", ""),
                "entry_p": cm,
                "sl_p": float(sig["sl_p"]),
                "risk": float(sig["risk"]),
                "tick_size": tick_size,
                "pair": f"{pair_prefix}:{tf}",
                "macro_tf": tf,
                "micro_tf": tf,
                "tier": 1,
                "branch": f"{branch_prefix}_W{w_ord}",
                "wave_ord": w_ord,
                "river_state": rv,
                "signal_id": f"{sym}_{sig_tag}_{tf}_{bars[j_e]['time']}_{sd}",
                "_atr_eff": ch["atr_eff"],
                "_strict_close_ts": strict_close_ts,
            })
    out.sort(key=lambda x: (int(x["entry_idx"]), int(x["side"])))
    return out


SHADOW_PLUGIN_SPECS: tuple[dict[str, Any], ...] = (
    {
        "strategy": "F-SB1_StepBE",
        "mode": "fractal_pair",
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "tier_weights": None,
        "desc": "周期对下钻 S-Trend B1 + 阶梯保本 (`5对 · <=2.5ATR · X-CH3_StepBE`)",
    },
    {
        "strategy": "S-B1_StepBE_W25",
        "mode": "single_tf",
        "timeframes": ("30m", "15m", "10m"),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "tier_weights": None,
        "desc": "日内 S-Trend B1 + 宽止损过滤 + 阶梯保本 (`10m~30m · <=2.5ATR · X-CH3_StepBE`)",
    },
    {
        "strategy": "U3-Wave_Tiered",
        "mode": "single_tf",
        "timeframes": ("60m", "30m", "10m"),
        "primary_exit": "X-CH3",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "tier_weights": U3_TIER_WEIGHTS,
        "desc": "通用 S-Trend 脊线共振 + 1~4档手数 (`10/30/60m · 0.5~1.4x · X-CH3`)",
    },
    {
        "strategy": "P-G10m_StepBE_W25",
        "mode": "single_tf",
        "timeframes": ("10m",),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "all",
        "tier_weights": None,
        "desc": "10m 齿轮河内盘整(Tangle)+G1/G2前两档 × <=2.5ATR × X-CH3_StepBE (原版 P-G10m 保留不动 · Run 130 A2)",
    },
    {
        "strategy": "P-G120_Tiered",
        "mode": "single_tf",
        "timeframes": ("120m",),
        "primary_exit": "X-CH3",
        "control_exit": "X-0",
        "skip_counter_river": "all",
        "tier_weights": U3_TIER_WEIGHTS,
        "desc": "120m 三档齿轮换装 `<=2.5ATR + C2分层(0.5~1.4x) + X-CH3` (稳健全榜前列)",
    },
    {
        "strategy": "ZP-5m10m_LC6",
        "mode": "single_tf",
        "timeframes": ("10m", "5m"),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "min_stop_ticks_small": 8.0,
        "tier_weights": None,
        "desc": "零参数次谷恢复 × 低摩擦6品种 (`5m+10m · cr<=18% · X-CH3_StepBE · D-68`)",
    },
    {
        "strategy": "Run48_D6_ContFail",
        "mode": "fractal_pair",
        "primary_exit": "X-ContFail_D6",
        "control_exit": "X-0",
        "skip_counter_river": "all",
        "tier_weights": None,
        "desc": "实盘 5 周期对 × 零常数二次延续失败分仓滚动 (`X-ContFail_D6 · D-68`)",
    },
    {
        "strategy": "NR-P1_B3B_LC6",
        "mode": "single_tf",
        "timeframes": ("10m", "5m", "3m"),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "min_stop_ticks_small": 8.0,
        "tier_weights": None,
        "desc": "Pool 1 v2 (35-50-60) × B3B 青少年旺盛期 × 低摩擦6品种 (`3m+5m+10m · cr<=18% · X-CH3_StepBE · Run 135`)",
    },
    {
        "strategy": "NR-P3_Big_120m2d",
        "mode": "single_tf",
        "timeframes": ("2d", "1d", "240m", "120m"),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "tier_weights": None,
        "desc": "Pool 3 (10-20-35) 中大周期趋势池 (`120m~2d` · 全15品种 · `X-CH3_StepBE` · Run 135)",
    },
    {
        "strategy": "P-G10m_Char1v2_R2",
        "mode": "single_tf",
        "timeframes": ("10m",),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "all",
        "min_stop_ticks_small": 14.0,
        "tier_weights": None,
        "desc": "10m 齿轮 A2 × Char1_v2 (PatchA) 末端禁入 + R2 慢线 S 缓冲恢复重接 (`Run 141`)",
    },
    {
        "strategy": "NR-P1_B3B_X1d",
        "mode": "single_tf",
        "timeframes": ("10m", "5m", "3m"),
        "primary_exit": "X-CH3_StepBE_Char1X1d",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "min_stop_ticks_small": 8.0,
        "tier_weights": None,
        "desc": "Pool 1 v2 B3B Youth × LowCost6 × [1.5R,3.0R)盲区 Char1 收紧 2-bar 极值 (`Run 140`)",
    },
    {
        "strategy": "ZP-5m10m_Skip510",
        "mode": "single_tf",
        "timeframes": ("10m", "5m"),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "min_stop_ticks_small": 8.0,
        "tier_weights": None,
        "desc": "零常数次谷恢复 × LowCost6 × SkipChar1(5/10) 末端禁入 (`Run 140`)",
    },
    {
        "strategy": "P-G10m_Char1v1_R2",
        "mode": "single_tf",
        "timeframes": ("10m",),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "all",
        "min_stop_ticks_small": 14.0,
        "tier_weights": None,
        "desc": "10m 齿轮 A2 × Char1_v1 末端禁入 + R2 慢线 S 缓冲恢复重接 (`Run 139/141` 并列对照)",
    },
    {
        "strategy": "WTA-E0_ZC3T_Slope",
        "mode": "single_tf",
        "timeframes": ("240m", "120m", "60m", "30m", "15m", "10m", "5m", "3m"),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "min_stop_ticks_small": 0.0,
        "tier_weights": None,
        "desc": "全15×8 零白名单大趋势主推基线：U_Gate2 × WT_A × E0_Base × ~ZC_3Tier_Slope × X-CH3_StepBE (`Run 152`)",
    },
    {
        "strategy": "WTA-Onset_ZC3T_Slope",
        "mode": "single_tf",
        "timeframes": ("240m", "120m", "60m", "30m", "15m", "10m", "5m", "3m"),
        "primary_exit": "X-CH3_StepBE",
        "control_exit": "X-0",
        "skip_counter_river": "none",
        "min_stop_ticks_small": 0.0,
        "tier_weights": None,
        "desc": "全15×8 零白名单起爆扩招A/B对照：U_Gate2 × WT_A × Onset(ZP_OnsetUp∪P1) × ~ZC_3Tier_Slope × X-CH3_StepBE (`Run 152`)",
    },
    {
        "strategy": "ZC510_All_NonCR_Wait3R",
        "mode": "single_tf",
        "timeframes": ("2d", "1d", "240m", "120m", "60m", "30m", "15m", "10m", "5m"),
        "primary_exit": "X-CH3_Wait3R",
        "control_exit": "X-0",
        "skip_counter_river": "all",
        "min_stop_ticks_small": 0.0,
        "tier_weights": None,
        "desc": "全15×9 零常数(5,10)曲率基线：ZC510_Curv_All × NonCR × G_14t_W25 × SharedK1 × Wait3R (`Run 156 Val 8.91y 过线 / Run 158 M01`)",
    },
    {
        "strategy": "ZC510_All_NonCR_BigA2_Wait3R",
        "mode": "single_tf",
        "timeframes": ("2d", "1d", "240m", "120m", "60m", "30m", "15m", "10m", "5m"),
        "primary_exit": "X-CH3_Wait3R",
        "control_exit": "X-0",
        "skip_counter_river": "all",
        "min_stop_ticks_small": 0.0,
        "tier_weights": None,
        "desc": "全15×9 零常数(5,10)曲率+大周期顺河关W2+ A/B对照：ZC510_Curv_All × NonCR × BigA2(60m..2d) × G_14t_W25 × Wait3R (`Run 158 M03`)",
    },
)


def _scan_se2_2l3l_live(
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    tick_size: float,
    min_sig_idx: int = 0,
    prep: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run 115 / 122 E2_V2_Main (`2L+3L`, no `TAIL_CAP`) scanner (`30m~1d`) for shadow paper ledger."""
    deps = _get_frozen_scan_deps()
    np = deps["np"]
    if prep is None:
        prep = core.prepare_series(bars, include_long_mas=True)
    ser_cut = deps["r87"].build_series(bars, deps["ALL_MAS"])
    ch = deps["prepare_chart_arrays"](bars)
    n = len(bars)
    start_j = max(65, int(min_sig_idx))
    if start_j >= n:
        return []
    out: list[dict[str, Any]] = []
    for side in (1, -1):
        pvs = {p: deps["r87"].PairView(ser_cut, p[0], p[1], side) for p in deps["FIXED3_PAIRS"]}
        any_pos = np.zeros(n, dtype=bool)
        for p in deps["FIXED3_PAIRS"]:
            any_pos |= (pvs[p].g > 0.0)
        pos_js = [int(x) for x in (np.where(any_pos[start_j:n])[0] + start_j)]
        for j_c in pos_js:
            matched = None
            for fp in deps["FIXED3_PAIRS"]:
                pv = pvs[fp]
                if float(pv.g[j_c]) <= 0.0:
                    continue
                ev_int, _ = deps["check_s_trend_signal"](ser_cut, pv, j_c, fp[0], fp[1], side, mode="either", ruler="intrinsic")
                if ev_int is not None:
                    matched = (fp, int(ev_int["tc"]), int(ev_int["t_peak"]), int(ev_int["t_trough"]), pv.A)
                    break
            if matched is None:
                continue
            fp, tc_i, pk_i, tr_i, atr_a = matched
            bg_r = deps["score_s_background"](ser_cut, j_c, fp[0], fp[1], side, tc_i, pk_i, tr_i, atr_arr=atr_a)
            rel_r = deps["evaluate_fan_relay"](ser_cut, j_c, fp[0], fp[1], side, tc=tc_i, t_peak=pk_i, bg_info=bg_r, atr_arr=atr_a, post_horizon=16)
            if int(bg_r.get("layers", 1)) < 2 or bool(rel_r.get("tail_warning")):
                continue
            st = deps["compute_h25_cluster_stop"](ch, fp[0], fp[1], side, pk_i, j_c)
            sl_p = float(st["sl_box_price"])
            atr_j = max(float(ch["atr_eff"][j_c]), 1e-9)
            cm = float(ch["c"][j_c])
            risk = max(abs(cm - sl_p), 0.5 * atr_j, tick_size)
            sl_eff = (cm - risk) if side == 1 else (cm + risk)
            rv_state = _compute_single_chart_river_state(prep, j_c, side)
            out.append({
                "sym": sym, "symbol": sym, "name": name, "sector": sector,
                "side": side, "entry_idx": j_c, "entry_ts": int(bars[j_c]["time"]),
                "entry_time": bars[j_c].get("source_time", ""),
                "entry_p": cm, "sl_p": sl_eff, "risk": risk, "tick_size": tick_size,
                "pair": f"E2:{tf}({fp[0]}/{fp[1]})", "macro_tf": tf, "micro_tf": tf,
                "branch": f"E2_{bg_r.get('layers', 2)}L", "river_state": rv_state,
                "signal_id": f"{sym}_E2_{tf}_{bars[j_c]['time']}_{side}",
            })
    return out


def _peak_unbreakeven_count(trades: list[dict[str, Any]]) -> int:
    ev: list[tuple[int, int]] = []
    for t in trades:
        e_ts = int(t["entry_close_ts"])
        be_ts = t.get("breakeven_close_ts")
        if be_ts is not None:
            end_ts = int(be_ts)
        elif t.get("still_open"):
            end_ts = int(t["exit_close_ts"]) + 86400 * 365
        else:
            end_ts = int(t["exit_close_ts"])
        ev.append((e_ts, 1))
        ev.append((end_ts, -1))
    cur = mx = 0
    for _ts, d in sorted(ev, key=lambda z: (z[0], z[1])):
        cur += d
        mx = max(mx, cur)
    return mx


def _combine_separate_slots_with_cap(
    strat_lists: list[tuple[str, int, list[dict[str, Any]]]],
    cap: int | None = PORTFOLIO_UNBE_CAP,
) -> tuple[list[dict[str, Any]], int]:
    """Combine per-strategy K=1 accepted trade lists under total un-breakeven cap.

    Hardcoded same-timestamp tie-breaking order (D-56):
      1) entry_close_ts (ascending)
      2) strategy priority: Run48_Base (0) -> P-G120 (1) -> P-H05 (2) -> P-DRL (3)
      3) symbol code alphabetical order (e.g. CFFEX.IM < CZCE.OI2701 < ... < SHFE.sp2701)
      4) fractal pair alphabetical order (e.g. 120m->10m < 120m->15m < ... < Single:120m)
    """
    merged: list[dict[str, Any]] = []
    for s_name, s_ord, tr_list in strat_lists:
        prio = int(STRATEGY_PRIORITY_ORDER.get(s_name, s_ord))
        for idx_t, t in enumerate(tr_list):
            sym_code = str(t.get("symbol") or t.get("sym") or "")
            pair_code = str(t.get("pair") or "")
            merged.append({**t, "strategy_id": s_name, "strat_order": prio, "symbol": sym_code, "pair": pair_code, "orig_idx": idx_t})
    ordered = sorted(
        merged,
        key=lambda t: (
            int(t["entry_close_ts"]),
            int(STRATEGY_PRIORITY_ORDER.get(str(t.get("strategy_id", "")), int(t.get("strat_order", 99)))),
            str(t.get("symbol", "")),
            str(t.get("pair", "")),
            int(t.get("side", 0)),
            int(t["orig_idx"]),
        ),
    )
    if cap is None:
        return ordered, 0
    accepted: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    skipped_by_cap = 0
    for t in ordered:
        e_ts = int(t["entry_close_ts"])
        new_active: list[dict[str, Any]] = []
        for o in active:
            be_ts = o.get("breakeven_close_ts")
            if be_ts is not None:
                end_ts = int(be_ts)
            elif o.get("still_open"):
                end_ts = int(o["exit_close_ts"]) + 86400 * 365
            else:
                end_ts = int(o["exit_close_ts"])
            if end_ts > e_ts:
                new_active.append(o)
        active = new_active
        if len(active) < cap:
            accepted.append(t)
            active.append(t)
        else:
            skipped_by_cap += 1
    return accepted, skipped_by_cap


def _summarize_ledger(trades: list[dict[str, Any]], skipped_by_cap: int = 0) -> dict[str, Any]:
    open_pos = [t for t in trades if t.get("still_open")]
    closed_pos = [t for t in trades if not t.get("still_open")]
    open_unbe = [t for t in open_pos if t.get("breakeven_close_ts") is None]
    n_c = len(closed_pos)
    gross_sum = round(sum(float(t["ret_r"]) for t in closed_pos), 2)
    net1_sum = round(sum(float(t["net_1t_r"]) for t in closed_pos), 2)
    net2_sum = round(sum(float(t["net_2t_r"]) for t in closed_pos), 2)
    open_float_net2 = round(sum(float(t.get("net_2t_r") or 0.0) for t in open_pos), 2)
    mtm_net2_sum = round(net2_sum + open_float_net2, 2)
    net2_avg = round(net2_sum / n_c, 3) if n_c > 0 else 0.0
    win_rate = round(sum(1 for t in closed_pos if float(t["net_2t_r"]) > 0) / n_c * 100.0, 1) if n_c > 0 else 0.0

    return {
        "closed_count": n_c,
        "open_count": len(open_pos),
        "open_unbreakeven_count": len(open_unbe),
        "peak_unbreakeven_positions": _peak_unbreakeven_count(trades),
        "skipped_by_cap_count": skipped_by_cap,
        "target_closed_trades": TARGET_CLOSED_TRADES,
        "progress_to_100_pct": round(min(100.0, n_c / TARGET_CLOSED_TRADES * 100.0), 1),
        "win_rate_net2t_pct": win_rate,
        "gross_sum_r": gross_sum,
        "net1t_sum_r": net1_sum,
        "net2t_sum_r": net2_sum,
        "open_float_net2t_r": open_float_net2,
        "mtm_net2t_sum_r": mtm_net2_sum,
        "net2t_avg_r": net2_avg,
        "open_positions": sorted(open_pos, key=lambda x: int(x["signal_time"]), reverse=True),
        "closed_positions": sorted(closed_pos, key=lambda x: int(x["exit_close_ts"]), reverse=True),
    }


def render_shadow_strategy_dashboard_md(payload: dict[str, Any]) -> str:
    lines = [
        "# 影子策略与分仓封顶组合纸面账本看板（D-20 / D-56：Run48 + P-G120 + P-H05 × 严格因果 X-CH3 × 封顶 7）",
        "",
        f"- **更新时间**：`{payload['updated_at']}`",
        f"- **前向冻结起点**：`{payload['forward_freeze_date']}`（`ts >= {payload['forward_freeze_ts']}`，不改实盘 `live_monitor/config.json`，不影响 11-09 起 `Run 48 + X-0` 前向检验）",
        f"- **组合层预登记硬规则（D-20 / D-56）**：各策略独立分仓（本策略内单品种 `K=1`、每笔 `1.0R`），**全账户同时在途未保本仓位上限 `<= {PORTFOLIO_UNBE_CAP}` 笔**；同时刻信号优先级写死：`Run48_Base (0) -> P-G120 (1) -> P-H05 (2) -> P-DRL (3)`，同策略内按品种代码字母序、再按周期对字母序。`X-M20` 不进组合。",
        f"- **主账本与对照（D-56）**：主账本 `PORT_Core3_XCH3_Cap7`（三策略 × 严格因果 `X-CH3` × 封顶 7，收盘后用本根 ATR 定新止损、下一根才生效，同根不按新止损离场）；对照账本 `PORT_Core3_X0_Cap7`（三策略 × `X-0` × 封顶 7）。各攒满 `{TARGET_CLOSED_TRADES}` 笔已平仓单后按门槛评估。",
        "",
        "## 1. 独立策略影子账本 —— 2026-11-09 起前向样本外进度（Forward OOS >= 2026-11-09）",
        "",
        "| 策略编号 | 角色说明 | 冻结上线 | 已平仓 / 目标 | 在途(未保本) | X-0 扣2t SumR | 主离场 已平 (`在途浮盈`) -> **盯市 MtM** | 冻结后真前向 (平仓/MtM) |",
        "| :--- | :--- | :---: | ---: | ---: | ---: | :---: | :---: |",
    ]
    strat_roles = {
        "Run48_Base": "现役双周期主干基线 (5 周期对)",
        "P-G120": "主候选影子账 (120m 单图三档均线齿轮)",
        "P-H05": "深扇区独立子策略影子账 (1.75<d<=2.50)",
        "P-DRL": "日线/2日线触发->15m~60m 下钻影子账",
        "P-G10m": "小周期 B 批过线影子账 (10m 单图三档齿轮 · Stop>=14t · Run 69)",
        "S-E2_2L3L": "S-Trend D-61 严选 2L+3L (`30m~1d` · PF 2.38 · 低回撤)",
        "S-B1_Intra": "S-Trend Run 121 日内 B1 (`10m~30m` · Stop>=14t · 修反色K Bug)",
        "M-Fan_Onset": "多均线展开首根顺势 K (`30m~1d` · M1 确定性落地 · 零随机)",
        "M-Chan_Turn": "多均线轨道回踩拐头首根 K (`30m~1d` · M2 确定性落地 · 零随机)",
        "F-SB1_StepBE": "积木插件：周期对 5对 × B2_SB1 × W25 × `X-CH3_StepBE` (主推轨为阶梯保本)",
        "S-B1_StepBE_W25": "积木插件：单图 `10/15/30m` × B2_SB1+River × W25 × `X-CH3_StepBE` (主推轨为阶梯保本)",
        "U3-Wave_Tiered": "积木插件：单图 `10/30/60m` × B3_U3+River × C2分层(0.5~1.4x) × `X-CH3`",
        "P-G10m_StepBE_W25": "换装升级：10m 齿轮河内盘整(Tangle)+G1/G2前两档 × W25 × `X-CH3_StepBE` (Run 130 A2 · 原版 `P-G10m` 保留不动)",
        "P-G120_Tiered": "换装升级：120m 齿轮 × W25 × C2分层(0.5~1.4x) × `X-CH3` (原版 `P-G120` 保留不动并列对照)",
        "ZP-5m10m_LC6": "零常数超短：自然微谷首恢复 × 低摩擦6品种 (`5m+10m · >=8t & cr<=18% · StepBE · D-68`)",
        "Run48_D6_ContFail": "零常数分仓：实盘 5 周期对 × `Run48_D3` × `X-ContFail_D6` 二次延续失败平半保本+滚动 (`D-68`)",
        "NR-P1_B3B_LC6": "H-30超短：`Pool 1 v2 (35-50-60)` × `B3B 青少年旺盛期` × 低摩擦6品种 (`3m+5m+10m · cr<=18% · StepBE · Run 135`)",
        "NR-P3_Big_120m2d": "H-30大周期：`Pool 3 (10-20-35)` 趋势池 (`120m~2d · 全15品种 · StepBE · Run 135`)",
        "P-G10m_Char1v2_R2": "H-31 10m升级：`A2` × `Char1_v2 (PatchA)` 禁入 + `R2` 慢线S重接 × `StepBE` (`Run 141`)",
        "NR-P1_B3B_X1d": "H-31超短锁利：`NR-P1_B3B_LC6` × `1.5R~3.0R` 盲区 `Char1` 2根收紧 (`X1d · Run 140`)",
        "ZP-5m10m_Skip510": "H-31低撤版：`ZP-5m10m_LC6` × `SkipChar1(5/10)` 末端禁入 × `StepBE` (`Run 140`)",
        "P-G10m_Char1v1_R2": "H-31 10m对照：`A2` × `Char1_v1` 禁入 + `R2` 慢线S重接 × `StepBE` (`Run 139/141`)",
        "WTA-E0_ZC3T_Slope": "全15×8 零白名单主推基线：`U_Gate2` × `WT_A` × `E0_Base` × `~ZC_3Tier_Slope` × `StepBE` (`Run 152` · `K=1`)",
        "WTA-Onset_ZC3T_Slope": "全15×8 零白名单起爆A/B对照：`U_Gate2` × `WT_A` × `Onset` × `~ZC_3Tier_Slope` × `StepBE` (`Run 152` · `K=1`)",
        "ZC510_All_NonCR_Wait3R": "全15×9 零常数(5,10)曲率基线：`ZC510_Curv_All` × `NonCR` × `G_14t_W25` × `Wait3R` (`Run 156 Val 8.91y 过线 / Run 158 M01`)",
        "ZC510_All_NonCR_BigA2_Wait3R": "全15×9 零常数(5,10)曲率+大周期顺河关W2+ A/B对照：`ZC510_Curv_All` × `NonCR` × `BigA2(60m..2d)` × `Wait3R` (`Run 158 M03`)",
    }
    for code in STANDALONE_STRATEGIES_ORDER:
        s = payload["standalone_strategies"]["forward_since_2026_11_09"][code]
        f_date = s.get("strategy_freeze_date", "2026-11-09")
        lines.append(
            f"| `{code}` | {strat_roles[code]} | `{f_date}` | `{s['closed_count']} / {s['target_closed_trades']}` | "
            f"`{s['open_count']} ({s['open_unbreakeven_count']})` | "
            f"`{s['net2t_sum_r']:+.2f}R` | `{s.get('xch3_net2t_sum_r', 0.0):+.2f}R` (`{s.get('xch3_open_float_net2t_r', 0.0):+.2f}R`) -> **`{s.get('xch3_mtm_net2t_sum_r', 0.0):+.2f}R`** | "
            f"`{s.get('post_freeze_xch3_closed_count', 0)}` 笔 / `{s.get('post_freeze_xch3_mtm_r', 0.0):+.2f}R` |"
        )

    lines.extend([
        "",
        "## 2. 分仓封顶组合影子账本（全账户同时未保本 ≤ 7 笔 · D-56）—— 2026-11-09 起前向表现",
        "",
        "| 组合账本编号 | 组合构成与角色（D-56） | 离场规则 | 已平仓笔数 | 在途(未保本) | 同时未保本峰值 | 因超7笔跳过 | 扣1t SumR | 扣2t SumR | 扣2t AvgR |",
        "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    port_order = (
        "PORT_Core3_XCH3_Cap7",
        "PORT_Core3_X0_Cap7",
        "PORT_Core3_XCH3_Uncapped",
        "PORT_Core3_X0_Uncapped",
        "PORT_R48_G120_XCH3_Cap7",
        "PORT_R48_G120_X0_Cap7",
    )
    port_roles = {
        "PORT_Core3_XCH3_Cap7": "主账本：Run48 + P-G120 + P-H05 (分仓 · 封顶≤7)",
        "PORT_Core3_X0_Cap7": "对照账本：Run48 + P-G120 + P-H05 (分仓 · 封顶≤7)",
        "PORT_Core3_XCH3_Uncapped": "参考：Run48 + P-G120 + P-H05 (分仓 · 不封顶)",
        "PORT_Core3_X0_Uncapped": "参考：Run48 + P-G120 + P-H05 (分仓 · 不封顶)",
        "PORT_R48_G120_XCH3_Cap7": "参考：Run48 + P-G120 (分仓 · 封顶≤7)",
        "PORT_R48_G120_X0_Cap7": "参考：Run48 + P-G120 (分仓 · 封顶≤7)",
    }
    for p_code in port_order:
        p = payload["portfolio_ledgers"]["forward_since_2026_11_09"][p_code]
        lines.append(
            f"| `{p_code}` | {port_roles[p_code]} | `{p['exit_scheme']}` | `{p['closed_count']}` | `{p['open_count']} ({p['open_unbreakeven_count']})` | "
            f"`{p['peak_unbreakeven_positions']}` | `{p['skipped_by_cap_count']}` | "
            f"`{p['net1t_sum_r']:+.2f}R` | `{p['net2t_sum_r']:+.2f}R` | `{p['net2t_avg_r']:+.3f}R` |"
        )

    lines.extend([
        "",
        "## 3. 最近 900 根 K 线滚动窗口对账（Rolling Window 参照）",
        "",
        "| 账本编号 | 类别 / 离场 | 已平仓笔数 | 在途(未保本) | 同时未保本峰值 | 因超7笔跳过 | 毛 SumR | 扣1t SumR | 扣2t SumR | 扣2t AvgR |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for code in STANDALONE_STRATEGIES_ORDER:
        r = payload["standalone_strategies"]["rolling_window"][code]
        lines.append(
            f"| `{code}` | 独立策略 (`X-0` / `X-CH3`: `{r.get('xch3_net2t_sum_r', 0.0):+.2f}R`) | `{r['closed_count']}` | `{r['open_count']} ({r['open_unbreakeven_count']})` | "
            f"`{r['peak_unbreakeven_positions']}` | `0` | `{r['gross_sum_r']:+.2f}R` | "
            f"`{r['net1t_sum_r']:+.2f}R` | `{r['net2t_sum_r']:+.2f}R` | `{r['net2t_avg_r']:+.3f}R` |"
        )
    for p_code in port_order:
        r = payload["portfolio_ledgers"]["rolling_window"][p_code]
        lines.append(
            f"| `{p_code}` | 分仓组合 (`{r['exit_scheme']}`) | `{r['closed_count']}` | `{r['open_count']} ({r['open_unbreakeven_count']})` | "
            f"`{r['peak_unbreakeven_positions']}` | `{r['skipped_by_cap_count']}` | `{r['gross_sum_r']:+.2f}R` | "
            f"`{r['net1t_sum_r']:+.2f}R` | `{r['net2t_sum_r']:+.2f}R` | `{r['net2t_avg_r']:+.3f}R` |"
        )
    lines.append("")
    return "\n".join(lines)


def render_standalone_leaderboard_md(payload: dict[str, Any]) -> str:
    """Render unified Standalone Strategy Leaderboard combining Run 123, 128, 129, 130 metrics + Live OOS ledgers."""
    r123_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/results_run123.json"
    )
    r128_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore/results_run128.json"
    )
    r129_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore/results_run129.json"
    )
    r130_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-17_130_P-G10m河内盘整与前两档过滤消融及帕累托前沿刷新_antigravity_explore/results_run130.json"
    )
    r133_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore/results_run133.json"
    )
    r135_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore/results_run135.json"
    )
    r140_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore/results_run140.json"
    )
    r141_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore/results_run141.json"
    )
    r152_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/results_run152.json"
    )
    r158_path = (
        PROJECT_ROOT
        / "e08_backtest/runs/2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/results_run158.json"
    )
    hist_lb: dict[str, Any] = {}
    if r123_path.is_file():
        try:
            hist_lb.update(json.loads(r123_path.read_text(encoding="utf-8")).get("part2_leaderboard") or {})
        except Exception:
            pass
    for extra_p in (r128_path, r129_path, r130_path, r133_path):
        if extra_p.is_file():
            try:
                hist_lb.update(json.loads(extra_p.read_text(encoding="utf-8")).get("standalone_strategies_d65") or {})
            except Exception:
                pass
    if r135_path.is_file():
        try:
            r135_doc = json.loads(r135_path.read_text(encoding="utf-8"))
            hist_lb.update(r135_doc.get("pool_evals") or {})
            hist_lb.update(r135_doc.get("standalone_strategies_d65") or {})
        except Exception:
            pass
    if r140_path.is_file():
        try:
            hist_lb.update(json.loads(r140_path.read_text(encoding="utf-8")).get("part1_intraday") or {})
        except Exception:
            pass
    if r141_path.is_file():
        try:
            hist_lb.update(json.loads(r141_path.read_text(encoding="utf-8")).get("eval_table") or {})
        except Exception:
            pass
    if r152_path.is_file():
        try:
            hist_lb.update(json.loads(r152_path.read_text(encoding="utf-8")).get("main") or {})
        except Exception:
            pass
    if r158_path.is_file():
        try:
            r158_doc = json.loads(r158_path.read_text(encoding="utf-8"))
            r158_sum = (
                ((r158_doc.get("by_exit") or {}).get("Wait3R") or {})
                .get("scopes", {})
                .get("All9TF_SharedK1", {})
                .get("summary", {})
            )

            def _r158_k1_to_full(k1: dict[str, Any]) -> dict[str, Any]:
                wr = float(k1.get("d57_wr_pct") or 0.0)
                pf = float(k1.get("d57_pf") or 0.0)
                payoff = round(pf * (100.0 - wr) / max(wr, 1e-6), 2) if wr > 0.0 else 0.0
                return {
                    "Full": {
                        "n_trades": int(k1.get("n_trades") or 0),
                        "span_years": float(k1.get("span_years") or 0.0),
                        "net_d57": {
                            "ann_ret_pct": float(k1.get("d57_ann_pct") or 0.0),
                            "max_dd_pct": float(k1.get("d57_dd_pct") or 0.0),
                            "win_rate_pct": wr,
                            "payoff_ratio": payoff,
                        },
                        "net2t": {
                            "ann_ret_pct": float(k1.get("net2t_ann_pct") or 0.0),
                        },
                    }
                }

            for code_dst, k1_key in (
                ("ZC510_All_NonCR_Wait3R", "M01_Base_pb"),
                ("ZC510_All_NonCR_BigA2_Wait3R", "M03_BigA2_only_pb"),
            ):
                k1_obj = (r158_sum.get(k1_key) or {}).get("k1") or {}
                if int(k1_obj.get("n_trades") or 0) > 0:
                    hist_lb[code_dst] = _r158_k1_to_full(k1_obj)
        except Exception:
            pass

    map_hist = {
        "Run48_Base": ("Active_Run48_X0", "现役双周期主干 (`X-0`)"),
        "P-G120": ("Shadow_PG120_XCH3", "120m 三档均线齿轮 (`X-CH3`)"),
        "P-G10m": ("Shadow_PG10m_XCH3", "10m 三档均线齿轮 (`Stop>=14t`, `X-CH3`)"),
        "S-E2_2L3L": ("S_E2_2L3L_30m1d", "S-Trend D-61 严选 `2L+3L` (`30m~1d`)"),
        "S-B1_Intra": ("S_Run121_B1_10m30m_XCH3", "S-Trend Run 121 日内 `B1` (`10m~30m`, `>=14t`)"),
        "M-Fan_Onset": ("M1_FanExpand_30m1d", "多均线扇形展开首根 (`30m~1d`, `M1`, 零随机)"),
        "M-Chan_Turn": ("M2_ChanPB_30m1d", "多均线轨道回踩拐头 (`30m~1d`, `M2`, 零随机)"),
        "F-SB1_StepBE": ("F-SB1_StepBE", "周期对 5对 × `B2_SB1` × `W25` × `X-CH3_StepBE`"),
        "S-B1_StepBE_W25": ("S-B1_StepBE_W25", "日内 `10/15/30m` × `B2_SB1+River` × `W25` × `X-CH3_StepBE`"),
        "U3-Wave_Tiered": ("U3-Wave_Tiered", "日内 `10/30/60m` × `B3_U3+River` × `C2分层(0.5~1.4x)` × `X-CH3`"),
        "P-G10m_StepBE_W25": ("P-G10m_StepBE_W25", "10m 齿轮 `Tangle+G1/G2` × `W25` × `X-CH3_StepBE` (`Run 130 A2`)"),
        "P-G120_Tiered": ("P-G120_Tiered", "120m 三档齿轮 × `W25` × `C2分层(0.5~1.4x)` × `X-CH3`"),
        "ZP-5m10m_LC6": ("ZP-5m10m_LC6", "零常数微谷恢复 × `LowCost6` (`5m+10m · StepBE · D-68`)"),
        "Run48_D6_ContFail": ("Run48_D6_ContFail", "实盘 5 周期对 × `Run48_D3` × 零常数延续失败分仓滚动 (`D6`)"),
        "NR-P1_B3B_LC6": ("NR-P1v2_B3B_LC6_Youth|StepBE", "H-30 `Pool 1 v2` × `B3B Youth` × `LowCost6` (`3m/5m/10m · StepBE`)"),
        "NR-P3_Big_120m2d": ("P3|Big_120m_2d|StepBE", "H-30 `Pool 3 (10-20-35)` 中大周期 (`120m~2d · StepBE`)"),
        "P-G10m_Char1v2_R2": ("A2_patch_a_Plus_R2", "H-31 10m 齿轮 A2 × `Char1_v2` 禁入 + `R2` 慢线 S 重接 (`Run 141`)"),
        "NR-P1_B3B_X1d": ("NR_X1d_Band15_30R", "H-31 `Pool 1 v2 B3B` × `1.5R~3.0R` 盲区 `Char1` 2根收紧 (`Run 140`)"),
        "ZP-5m10m_Skip510": ("ZP_E1_Skip510", "H-31 零常数微谷恢复 × `SkipChar1(5/10)` 末端禁入 (`Run 140`)"),
        "P-G10m_Char1v1_R2": ("A2_v1_Plus_R2", "H-31 10m 齿轮 A2 × `Char1_v1` 禁入 + `R2` 慢线 S 重接 (`Run 139/141`)"),
        "WTA-E0_ZC3T_Slope": ("WTA_E0_ZC_3Tier_Slope", "全15×8 零白名单主推：`U_Gate2` × `WT_A` × `E0_Base` × `~ZC_3Tier_Slope` (`Run 152`)"),
        "WTA-Onset_ZC3T_Slope": ("WTA_Onset_ZC_3Tier_Slope", "全15×8 零白名单起爆A/B：`U_Gate2` × `WT_A` × `Onset` × `~ZC_3Tier_Slope` (`Run 152`)"),
        "ZC510_All_NonCR_Wait3R": ("ZC510_All_NonCR_Wait3R", "全15×9 零常数(5,10)曲率基线：`ZC510_Curv_All` × `NonCR` × `G_14t_W25` × `Wait3R` (`Run 156 Val 8.91y / Run 158 Des 1.88y`)"),
        "ZC510_All_NonCR_BigA2_Wait3R": ("ZC510_All_NonCR_BigA2_Wait3R", "全15×9 零常数(5,10)曲率+大周期顺河关W2+：`ZC510_Curv_All` × `NonCR` × `BigA2` × `Wait3R` (`Run 158 M03 Des 1.88y`)"),
    }
    lines = [
        "# 独立策略模拟账户年化、回撤与前向影子总榜（D-65 标准）",
        "",
        f"- **最后更新**：`{payload['updated_at']}` ｜ **前向冻结起点**：`{payload['forward_freeze_date']}`",
        "- **独立账户口径**：`1,000,000` RMB 初始资金 · 单笔固定风险 `1R = 0.5% = 5,000` RMB · 本策略内单品种并发 `K=1`（按平仓/保本释放，各策略互不抢仓；`F-SB1_StepBE` 与 `S-B1_StepBE_W25` 的主推荐离场轨为 `X-CH3_StepBE`）。",
        "",
        "## 一、全历史回测 vs 前向样本外对照（`D-57` 真实成本与 `2 tick`）",
        "",
        "| 策略代码 | 定位说明 | 历史跨度 (年) | 历史 N | 历史年化 (`D-57` / `2t`) | 历史最大回撤 | 胜率 / 盈亏比 | 前向 >=11-09 平仓(在途) | 前向已平 / **盯市 MtM** (`2t SumR`) | 近 900 根已平 / **MtM** (`2t SumR` · N) |",
        "| :--- | :--- | ---: | ---: | :---: | ---: | :---: | ---: | :---: | :---: |",
    ]
    for code in STANDALONE_STRATEGIES_ORDER:
        fwd = payload["standalone_strategies"]["forward_since_2026_11_09"][code]
        rol = payload["standalone_strategies"]["rolling_window"][code]
        hk, desc = map_hist.get(code, ("", code))
        h_full = (hist_lb.get(hk) or {}).get("Full", {}) if hk else {}
        if h_full.get("n_trades", 0) > 0:
            span_s = f"`{h_full['span_years']:.2f}y`"
            hn_s = f"`{h_full['n_trades']}`"
            ann_s = f"**`{h_full['net_d57']['ann_ret_pct']:+.2f}%`** / `{h_full['net2t']['ann_ret_pct']:+.2f}%`"
            dd_s = f"`{h_full['net_d57']['max_dd_pct']:.1f}%`"
            wp_s = f"`{h_full['net_d57']['win_rate_pct']:.1f}% / {h_full['net_d57']['payoff_ratio']:.2f}`"
        else:
            span_s = "—"
            hn_s = "—"
            ann_s = "—"
            dd_s = "—"
            wp_s = "—"
        lines.append(
            f"| `{code}` | {desc} | {span_s} | {hn_s} | {ann_s} | {dd_s} | {wp_s} | "
            f"`{fwd['xch3_closed_count']} ({fwd['open_count']})` | "
            f"`{fwd.get('xch3_net2t_sum_r', 0.0):+.2f}R` / **`{fwd.get('xch3_mtm_net2t_sum_r', 0.0):+.2f}R`** | "
            f"`{rol.get('xch3_net2t_sum_r', 0.0):+.2f}R` / **`{rol.get('xch3_mtm_net2t_sum_r', 0.0):+.2f}R`** (`{rol.get('xch3_closed_count', 0)}`) |"
        )
    lines.append("")
    return "\n".join(lines)


def _clean_for_k1_filter(cand: dict[str, Any]) -> dict[str, Any]:
    """Ensure no stale breakeven_ts, numpy mask/array, or temp timestamp list enters core.filter_risk_budget_portfolio or JSON state."""
    out = dict(cand)
    out.pop("breakeven_ts", None)
    out.pop("_wob_mask", None)
    out.pop("_atr_eff", None)
    out.pop("_strict_close_ts", None)
    return out


def update_shadow_strategy_ledgers(
    config: dict[str, Any],
    state_dir: Path,
    all_bars_cache: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
    *,
    lookback_bars: int | None = 900,
) -> dict[str, Any]:
    """Compute and persist D-20 / D-56 shadow paper ledgers for P-G120, P-H05, P-DRL and Cap-7 portfolios."""
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)

    symbols = config["symbols"]
    fractal_pairs = config.get("fractal_pairs", [])
    eng_cfg = config.get("strategy_engine") or {}
    small_min_stop_ticks = float(eng_cfg.get("small_min_stop_ticks", 14.0))
    exclude_counter_river = bool(eng_cfg.get("exclude_counter_river", True))
    kline_len = int(config.get("kline_length", 300))
    lb = int(lookback_bars if lookback_bars is not None else config.get("lookback_bars", 900))

    if all_bars_cache is None:
        all_bars_cache = {}
    # Ensure required timeframes (including 1d and 2d for P-DRL/NR-P3, 3m for NR-P1, 120m for P-G120) are cached
    needed_tfs = list(dict.fromkeys(list(config.get("timeframes", [])) + ["240m", "120m", "60m", "30m", "15m", "10m", "5m", "3m", "1d", "2d"]))
    max_load_bars = max(3000, lb + kline_len)
    strict_2d_close_by_sym: dict[str, dict[int, int]] = {}
    for item in symbols:
        sym = item["symbol"]
        cid = item["contract_id"]
        for tf in needed_tfs:
            if (sym, tf) not in all_bars_cache:
                ds = data_adapter.bars(
                    PROJECT_ROOT, sym, tf, limit=max(3000, max_load_bars), contract_id=cid, copy_result=False
                )
                raw_list = ds.get("bars", [])
                if tf == "2d":
                    strict_2d_close_by_sym[sym] = {
                        int(b["time"]): _strict_bar_close_ts(b, "2d")
                        for b in raw_list
                        if isinstance(b, dict) and b.get("time") is not None and b.get("is_complete") is not False
                    }
                norm_b = normalize_completed_bars(raw_list, max_bars=max(3000, max_load_bars))
                all_bars_cache[(sym, tf)] = _trim_bars_keeping_pinned_warmup(norm_b, max_load_bars, warmup_before_pin=650)
        if sym not in strict_2d_close_by_sym:
            try:
                ds2 = data_adapter.bars(
                    PROJECT_ROOT, sym, "2d", limit=max(3000, max_load_bars), contract_id=cid, copy_result=False
                )
                strict_2d_close_by_sym[sym] = {
                    int(b["time"]): _strict_bar_close_ts(b, "2d")
                    for b in (ds2.get("bars") or [])
                    if isinstance(b, dict) and b.get("time") is not None and b.get("is_complete") is not False
                }
            except Exception:
                strict_2d_close_by_sym[sym] = {}

    min_scanned_ts_by_slot: dict[tuple[str, str], int] = {}
    max_bar_close_ts = 0
    for (sym_k, tf_k), b_list in all_bars_cache.items():
        if b_list:
            tf_s = core.TF_SECONDS.get(tf_k, 3600)
            c_ts = int(b_list[-1]["time"]) + tf_s
            if c_ts > max_bar_close_ts:
                max_bar_close_ts = c_ts
            m_idx = _pinned_min_sig_idx(b_list, lb)
            min_scanned_ts_by_slot[(sym_k, tf_k)] = int(b_list[m_idx]["time"]) if m_idx < len(b_list) else 0

    _get_frozen_scan_deps()
    for k_p, v_p in (("Drill1d2d->60m", 0), ("Drill1d2d->30m", 1), ("Drill1d2d->15m", 2), ("Single:120m", 0), ("Single:10m", 0), ("G10m_W25:10m", 0), ("G10m_C1v2R2:10m", 0), ("G10m_C1v1R2:10m", 0), ("G120_Tiered:120m", 0)):
        core.QUALITY_PRIO[k_p] = v_p
    for tf_idx, tf_nm in enumerate(("2d", "1d", "240m", "120m", "60m", "30m", "15m", "10m", "5m", "3m")):
        core.QUALITY_PRIO[f"M1_Fan:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"M2_Chan:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"S-B1_W25:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"U3:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"SubV:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"SubVSkip510:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"P1B3B:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"P1B3BX1d:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"P3Big:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"WTAE0:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"WTAOn:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"ZC510All:{tf_nm}"] = tf_idx
        core.QUALITY_PRIO[f"ZC510BigA2:{tf_nm}"] = tf_idx

    cands_r48_x0: list[dict[str, Any]] = []
    cands_r48_xch3: list[dict[str, Any]] = []
    cands_h05_x0: list[dict[str, Any]] = []
    cands_h05_xch3: list[dict[str, Any]] = []
    cands_g120_x0: list[dict[str, Any]] = []
    cands_g120_xch3: list[dict[str, Any]] = []
    cands_drl_x0: list[dict[str, Any]] = []
    cands_drl_xch3: list[dict[str, Any]] = []
    cands_g10m_x0: list[dict[str, Any]] = []
    cands_g10m_xch3: list[dict[str, Any]] = []
    cands_se2_x0: list[dict[str, Any]] = []
    cands_se2_xch3: list[dict[str, Any]] = []
    cands_sb1_x0: list[dict[str, Any]] = []
    cands_sb1_xch3: list[dict[str, Any]] = []
    cands_mfan_x0: list[dict[str, Any]] = []
    cands_mfan_xch3: list[dict[str, Any]] = []
    cands_mchan_x0: list[dict[str, Any]] = []
    cands_mchan_xch3: list[dict[str, Any]] = []
    plugin_cands_x0: dict[str, list[dict[str, Any]]] = {sp["strategy"]: [] for sp in SHADOW_PLUGIN_SPECS}
    plugin_cands_xprimary: dict[str, list[dict[str, Any]]] = {sp["strategy"]: [] for sp in SHADOW_PLUGIN_SPECS}
    spec_by_name: dict[str, dict[str, Any]] = {sp["strategy"]: sp for sp in SHADOW_PLUGIN_SPECS}

    for item in symbols:
        sym = item["symbol"]
        name = item["name"]
        tick = core.get_symbol_tick(sym)
        sec = core.get_symbol_sector(sym)

        # Precompute shared Run 121/124/125/133/135 chart context & B2_SB1 candidates once per (sym, tf)
        micro_lego_ctx: dict[str, dict[str, Any]] = {}
        micro_sb1_raw: dict[str, dict[int, list[tuple[int, str, float, float, float, float, int, str]]]] = {}
        micro_min_idx: dict[str, int] = {}
        for m_tf in ("2d", "1d", "240m", "120m", "60m", "30m", "15m", "10m", "5m", "3m"):
            m_bars = [b for b in (all_bars_cache.get((sym, m_tf)) or []) if b.get("is_complete", True)]
            if len(m_bars) >= 140:
                ctx_m = _prepare_micro_lego_ctx(m_bars, tick)
                m_idx = _pinned_min_sig_idx(m_bars, lb)
                micro_lego_ctx[m_tf] = ctx_m
                micro_min_idx[m_tf] = m_idx
                if m_tf in ("60m", "30m", "15m", "10m"):
                    micro_sb1_raw[m_tf] = _scan_sb1_raw_items_live(ctx_m, m_tf, min_sig_idx=m_idx)

        # 1. Run 48, P-H05 & Fractal Lego Plugins across 5 live fractal pairs
        for pair in fractal_pairs:
            mtf = pair["macro"]
            utf = pair["micro"]
            pk = f"{mtf}->{utf}"
            macro_bars = all_bars_cache.get((sym, mtf)) or []
            micro_bars = all_bars_cache.get((sym, utf)) or []
            ds_M = [b for b in macro_bars if b.get("is_complete", True)]
            ds_m = [b for b in micro_bars if b.get("is_complete", True)]
            if len(ds_M) < 65 or len(ds_m) < 65:
                continue

            exec_M, mp, m2M_exec = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=True)
            pM = core.prepare_series(exec_M)
            pM_closed = core.prepare_series(ds_M)
            pm = core.prepare_series(ds_m)
            macro_sec = core.TF_SECONDS[mtf]
            micro_sec = core.TF_SECONDS[utf]
            macro_close_times = [int(b["time"]) + macro_sec for b in ds_M]
            m2M = [
                min(len(ds_M) - 1, bisect.bisect_right(macro_close_times, int(b_m["time"]) + micro_sec) - 1)
                for b_m in ds_m
            ]
            min_sig_idx = _pinned_min_sig_idx(ds_m, lb)

            sigs_48, _ = core.generate_d3_minimal_combo_signals(
                pM, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick
            )
            for sig in sigs_48:
                if int(sig["entry_idx"]) < min_sig_idx:
                    continue
                rv = core.compute_macro_river_state(pM, sig["T_closed"], sig["side"])
                sig_ext = {
                    **sig,
                    **rv,
                    "sym": sym,
                    "name": name,
                    "sector": sec,
                    "macro_tf": mtf,
                    "micro_tf": utf,
                    "pair": pk,
                    "tick_size": tick,
                    "signal_id": f"{sym}_{pk}_{ds_m[sig['entry_idx']]['time']}_{sig['side']}",
                }
                sim_x0 = simulate_shadow_exit(sig_ext, "X-0", pm, ds_m, pM_closed, m2M, enable_live_tail=True)
                sim_xch3 = simulate_shadow_exit(sig_ext, "X-CH3", pm, ds_m, pM_closed, m2M, enable_live_tail=True)
                cands_r48_x0.append(_clean_for_k1_filter({**sig_ext, **sim_x0}))
                cands_r48_xch3.append(_clean_for_k1_filter({**sig_ext, **sim_xch3}))

                sp_r48_d6 = spec_by_name.get("Run48_D6_ContFail")
                if sp_r48_d6 is not None:
                    sim_r48_d6 = simulate_shadow_exit(
                        sig_ext, sp_r48_d6["primary_exit"], pm, ds_m, pM_closed, m2M, enable_live_tail=True
                    )
                    plugin_cands_x0["Run48_D6_ContFail"].append(_clean_for_k1_filter({**sig_ext, **sim_x0}))
                    plugin_cands_xprimary["Run48_D6_ContFail"].append(_clean_for_k1_filter({**sig_ext, **sim_r48_d6}))

            sigs_h05 = _scan_eh05_deep_fan_only(
                pM, pm, ds_m, mp, mtf, utf, sym, name, sec, tick, min_sig_idx=min_sig_idx
            )
            for sig_h in sigs_h05:
                sim_h_x0 = simulate_shadow_exit(sig_h, "X-0", pm, ds_m, pM_closed, m2M, enable_live_tail=True)
                sim_h_xch3 = simulate_shadow_exit(sig_h, "X-CH3", pm, ds_m, pM_closed, m2M, enable_live_tail=True)
                cands_h05_x0.append(_clean_for_k1_filter({**sig_h, **sim_h_x0}))
                cands_h05_xch3.append(_clean_for_k1_filter({**sig_h, **sim_h_xch3}))

            # Fractal Lego Plugins (e.g. F-SB1_StepBE)
            sp_fsb1 = spec_by_name.get("F-SB1_StepBE")
            if sp_fsb1 and utf in micro_sb1_raw and len(ds_m) == len(micro_lego_ctx[utf]["bars"]):
                for sig_f1 in _scan_fsb1_fractal_live(
                    pM, m2M_exec, ds_m, micro_sb1_raw[utf], mtf, utf, sym, name, sec, tick
                ):
                    sim_f1_x0 = simulate_shadow_exit(
                        sig_f1, sp_fsb1["control_exit"], pm, ds_m, pM_closed, m2M, enable_live_tail=True
                    )
                    sim_f1_pr = simulate_shadow_exit(
                        sig_f1, sp_fsb1["primary_exit"], pm, ds_m, pM_closed, m2M, enable_live_tail=True
                    )
                    plugin_cands_x0["F-SB1_StepBE"].append(_clean_for_k1_filter({**sig_f1, **sim_f1_x0}))
                    plugin_cands_xprimary["F-SB1_StepBE"].append(_clean_for_k1_filter({**sig_f1, **sim_f1_pr}))

        # 2. P-G120 (120m single-chart 3-gear)
        bars_120 = [b for b in (all_bars_cache.get((sym, "120m")) or []) if b.get("is_complete", True)]
        if len(bars_120) >= 70:
            prep_120 = core.prepare_series(bars_120, include_long_mas=True)
            core.ensure_long_mas(prep_120, (50, 600))
            min_idx_120 = _pinned_min_sig_idx(bars_120, lb)
            sigs_120 = _scan_single_chart_gear(prep_120, bars_120, "120m", sym, name, sec, tick, min_sig_idx=min_idx_120)
            m2M_120 = list(range(len(bars_120)))
            for s120 in sigs_120:
                sim_120_x0 = simulate_shadow_exit(s120, "X-0", prep_120, bars_120, prep_120, m2M_120, enable_live_tail=True)
                sim_120_xch3 = simulate_shadow_exit(s120, "X-CH3", prep_120, bars_120, prep_120, m2M_120, enable_live_tail=True)
                cands_g120_x0.append(_clean_for_k1_filter({**s120, **sim_120_x0}))
                cands_g120_xch3.append(_clean_for_k1_filter({**s120, **sim_120_xch3}))

        # 2b. P-G10m (10m single-chart 3-gear, Stop>=14t, passed Run 69 Batch B)
        bars_10 = [b for b in (all_bars_cache.get((sym, "10m")) or []) if b.get("is_complete", True)]
        if len(bars_10) >= 70:
            prep_10 = core.prepare_series(bars_10, include_long_mas=True)
            core.ensure_long_mas(prep_10, (50, 600))
            min_idx_10 = _pinned_min_sig_idx(bars_10, lb)
            sigs_10 = _scan_single_chart_gear(prep_10, bars_10, "10m", sym, name, sec, tick, min_sig_idx=min_idx_10)
            m2M_10 = list(range(len(bars_10)))
            for s10 in sigs_10:
                if float(s10["risk"]) / float(tick) + 1e-9 < small_min_stop_ticks:
                    continue
                sim_10_x0 = simulate_shadow_exit(s10, "X-0", prep_10, bars_10, prep_10, m2M_10, enable_live_tail=True)
                sim_10_xch3 = simulate_shadow_exit(s10, "X-CH3", prep_10, bars_10, prep_10, m2M_10, enable_live_tail=True)
                cands_g10m_x0.append(_clean_for_k1_filter({**s10, **sim_10_x0}))
                cands_g10m_xch3.append(_clean_for_k1_filter({**s10, **sim_10_xch3}))

        # 3. P-DRL (1d/2d trigger -> 5 macro bars window -> 60m/30m/15m 3-gear)
        macro_trig_windows: list[tuple[int, int, int]] = []
        for mtf_d in ("1d", "2d"):
            bars_d = [b for b in (all_bars_cache.get((sym, mtf_d)) or []) if b.get("is_complete", True)]
            if len(bars_d) < 70:
                continue
            prep_d = core.prepare_series(bars_d, include_long_mas=True)
            core.ensure_long_mas(prep_d, (50, 600))
            sigs_d = _scan_single_chart_gear(prep_d, bars_d, mtf_d, sym, name, sec, tick, min_sig_idx=0)
            sec_d = core.TF_SECONDS[mtf_d]
            for sd in sigs_d:
                e_close = int(sd["entry_ts"]) + sec_d
                macro_trig_windows.append((e_close, e_close + 5 * sec_d, int(sd["side"])))

        if macro_trig_windows:
            for utf_sub in ("60m", "30m", "15m"):
                bars_sub = [b for b in (all_bars_cache.get((sym, utf_sub)) or []) if b.get("is_complete", True)]
                if len(bars_sub) < 70:
                    continue
                prep_sub = core.prepare_series(bars_sub, include_long_mas=True)
                core.ensure_long_mas(prep_sub, (50, 600))
                min_idx_sub = _pinned_min_sig_idx(bars_sub, lb)
                sigs_sub = _scan_single_chart_gear(prep_sub, bars_sub, utf_sub, sym, name, sec, tick, min_sig_idx=min_idx_sub)
                sec_sub = core.TF_SECONDS[utf_sub]
                m2M_sub = list(range(len(bars_sub)))
                for s_sub in sigs_sub:
                    e_close_sub = int(s_sub["entry_ts"]) + sec_sub
                    side_sub = int(s_sub["side"])
                    if any(w_side == side_sub and w0 <= e_close_sub <= w1 for w0, w1, w_side in macro_trig_windows):
                        s_drl = {
                            **s_sub,
                            "pair": f"Drill1d2d->{utf_sub}",
                            "signal_id": f"{sym}_Drill1d2d->{utf_sub}_{bars_sub[s_sub['entry_idx']]['time']}_{side_sub}",
                        }
                        sim_drl_x0 = simulate_shadow_exit(s_drl, "X-0", prep_sub, bars_sub, prep_sub, m2M_sub, enable_live_tail=True)
                        sim_drl_xch3 = simulate_shadow_exit(s_drl, "X-CH3", prep_sub, bars_sub, prep_sub, m2M_sub, enable_live_tail=True)
                        cands_drl_x0.append(_clean_for_k1_filter({**s_drl, **sim_drl_x0}))
                        cands_drl_xch3.append(_clean_for_k1_filter({**s_drl, **sim_drl_xch3}))

        # 4. S-E2_2L3L & M-Fan_Onset & M-Chan_Turn (`30m, 60m, 120m, 240m, 1d`)
        for tf_m in ("1d", "240m", "120m", "60m", "30m"):
            bars_m = [b for b in (all_bars_cache.get((sym, tf_m)) or []) if b.get("is_complete", True)]
            if len(bars_m) < 70:
                continue
            prep_m = core.prepare_series(bars_m, include_long_mas=True)
            core.ensure_long_mas(prep_m, (50, 600))
            min_idx_m = _pinned_min_sig_idx(bars_m, lb)
            m2M_m = list(range(len(bars_m)))

            for sig_f in _scan_m1_fan_onset_live(prep_m, bars_m, tf_m, sym, name, sec, tick, min_sig_idx=min_idx_m):
                cands_mfan_x0.append(_clean_for_k1_filter({**sig_f, **simulate_shadow_exit(sig_f, "X-0", prep_m, bars_m, prep_m, m2M_m, enable_live_tail=True)}))
                cands_mfan_xch3.append(_clean_for_k1_filter({**sig_f, **simulate_shadow_exit(sig_f, "X-CH3", prep_m, bars_m, prep_m, m2M_m, enable_live_tail=True)}))

            for sig_c in _scan_m2_chan_turn_live(prep_m, bars_m, tf_m, sym, name, sec, tick, min_sig_idx=min_idx_m):
                cands_mchan_x0.append(_clean_for_k1_filter({**sig_c, **simulate_shadow_exit(sig_c, "X-0", prep_m, bars_m, prep_m, m2M_m, enable_live_tail=True)}))
                cands_mchan_xch3.append(_clean_for_k1_filter({**sig_c, **simulate_shadow_exit(sig_c, "X-CH3", prep_m, bars_m, prep_m, m2M_m, enable_live_tail=True)}))

            for sig_e2 in _scan_se2_2l3l_live(bars_m, tf_m, sym, name, sec, tick, min_sig_idx=min_idx_m, prep=prep_m):
                cands_se2_x0.append(_clean_for_k1_filter({**sig_e2, **simulate_shadow_exit(sig_e2, "X-0", prep_m, bars_m, prep_m, m2M_m, enable_live_tail=True)}))
                cands_se2_xch3.append(_clean_for_k1_filter({**sig_e2, **simulate_shadow_exit(sig_e2, "X-CH3", prep_m, bars_m, prep_m, m2M_m, enable_live_tail=True)}))

        # 5. S-B1_Intra (`10m, 15m, 30m` Run 121 B1_FixOppK_MA35, stop >= 14t)
        for tf_b1 in ("30m", "15m", "10m"):
            bars_b1 = [b for b in (all_bars_cache.get((sym, tf_b1)) or []) if b.get("is_complete", True)]
            if len(bars_b1) < 70:
                continue
            prep_b1 = core.prepare_series(bars_b1, include_long_mas=True)
            min_idx_b1 = _pinned_min_sig_idx(bars_b1, lb)
            m2M_b1 = list(range(len(bars_b1)))
            for sig_b1 in _scan_sb1_intra_live(bars_b1, tf_b1, sym, name, sec, tick, min_sig_idx=min_idx_b1, prep=prep_b1):
                cands_sb1_x0.append(_clean_for_k1_filter({**sig_b1, **simulate_shadow_exit(sig_b1, "X-0", prep_b1, bars_b1, prep_b1, m2M_b1, enable_live_tail=True)}))
                cands_sb1_xch3.append(_clean_for_k1_filter({**sig_b1, **simulate_shadow_exit(sig_b1, "X-CH3", prep_b1, bars_b1, prep_b1, m2M_b1, enable_live_tail=True)}))

        # 6. Declarative Single-TF Lego Plugins (S-B1_StepBE_W25 & U3-Wave_Tiered)
        for sp in SHADOW_PLUGIN_SPECS:
            if sp["mode"] != "single_tf":
                continue
            sname = sp["strategy"]
            tw_map = sp.get("tier_weights")
            for tf_p in sp["timeframes"]:
                ctx_p = micro_lego_ctx.get(tf_p)
                if ctx_p is None:
                    continue
                bars_p = ctx_p["bars"]
                prep_p = ctx_p["prep"]
                m2M_p = list(range(len(bars_p)))
                if sname == "S-B1_StepBE_W25":
                    sigs_p = _scan_sb1_stepbe_w25_live(ctx_p, micro_sb1_raw[tf_p], tf_p, sym, name, sec)
                elif sname == "U3-Wave_Tiered":
                    sigs_p = _scan_u3_wave_live(ctx_p, tf_p, sym, name, sec, min_sig_idx=micro_min_idx[tf_p])
                elif sname == "P-G10m_StepBE_W25":
                    sigs_p = _scan_gear_plugin_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                        max_atr_stop_mult=2.5,
                        min_stop_ticks_small=small_min_stop_ticks,
                        with_tier=False,
                        allowed_gears=(1, 2),
                        allowed_river_states=("inside_river_tangle",),
                        pair_prefix="G10m_W25",
                        sig_tag="PG10mW25",
                    )
                elif sname == "P-G120_Tiered":
                    sigs_p = _scan_gear_plugin_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                        max_atr_stop_mult=2.5,
                        min_stop_ticks_small=small_min_stop_ticks,
                        with_tier=True,
                        pair_prefix="G120_Tiered",
                        sig_tag="PG120T",
                    )
                elif sname == "ZP-5m10m_LC6":
                    sigs_p = _scan_zp_subvalley_lc6_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                    )
                elif sname == "NR-P1_B3B_LC6":
                    sigs_p = _scan_nr_p1_b3b_lc6_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                    )
                elif sname == "NR-P3_Big_120m2d":
                    sigs_p = _scan_nr_p3_big_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                    )
                elif sname == "P-G10m_Char1v2_R2":
                    sigs_p = _scan_pg10m_char1v2_r2_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                        min_stop_ticks_small=float(sp.get("min_stop_ticks_small", small_min_stop_ticks)),
                    )
                elif sname == "P-G10m_Char1v1_R2":
                    sigs_p = _scan_pg10m_char1v2_r2_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                        min_stop_ticks_small=float(sp.get("min_stop_ticks_small", small_min_stop_ticks)),
                        wobble_key="char1_v1",
                        pair_prefix="G10m_C1v1R2",
                        sig_tag="PG10mC1v1R2",
                    )
                elif sname == "NR-P1_B3B_X1d":
                    sigs_p = _scan_nr_p1_b3b_x1d_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                    )
                elif sname == "ZP-5m10m_Skip510":
                    sigs_p = _scan_zp_subvalley_skip510_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                    )
                elif sname == "WTA-E0_ZC3T_Slope":
                    sigs_p = _scan_wta_zc3t_slope_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                        use_onset=False,
                        pair_prefix="WTAE0",
                        sig_tag="WTAE0ZC3T",
                    )
                elif sname == "WTA-Onset_ZC3T_Slope":
                    sigs_p = _scan_wta_zc3t_slope_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                        use_onset=True,
                        pair_prefix="WTAOn",
                        sig_tag="WTAOnZC3T",
                    )
                elif sname in ("ZC510_All_NonCR_Wait3R", "ZC510_All_NonCR_BigA2_Wait3R"):
                    strict_close_ts_p = ctx_p.get("_strict_close_ts_list")
                    if strict_close_ts_p is None:
                        if tf_p == "2d":
                            d2_map = strict_2d_close_by_sym.get(sym, {})
                            strict_close_ts_p = [
                                max(_strict_bar_close_ts(b, "2d"), d2_map.get(int(b["time"]), 0))
                                for b in bars_p
                            ]
                        else:
                            tf_sec_p = int(core.TF_SECONDS[tf_p])
                            strict_close_ts_p = [int(b["time"]) + tf_sec_p for b in bars_p]
                        ctx_p["_strict_close_ts_list"] = strict_close_ts_p
                    use_a2 = sname == "ZC510_All_NonCR_BigA2_Wait3R"
                    sigs_p = _scan_zc510_curv_live(
                        ctx_p,
                        tf_p,
                        sym,
                        name,
                        sec,
                        min_sig_idx=micro_min_idx[tf_p],
                        use_big_a2=use_a2,
                        pair_prefix="ZC510BigA2" if use_a2 else "ZC510All",
                        sig_tag="ZC510BigA2W3" if use_a2 else "ZC510W3",
                        strict_close_ts=strict_close_ts_p,
                    )
                else:
                    sigs_p = []
                for sig_p in sigs_p:
                    w = float(tw_map.get(int(sig_p.get("tier", 1)), 1.0)) if tw_map else 1.0
                    s_x0 = _apply_tier_weight_to_sim(
                        simulate_shadow_exit(sig_p, sp["control_exit"], prep_p, bars_p, prep_p, m2M_p, enable_live_tail=True),
                        w,
                    )
                    s_pr = _apply_tier_weight_to_sim(
                        simulate_shadow_exit(sig_p, sp["primary_exit"], prep_p, bars_p, prep_p, m2M_p, enable_live_tail=True),
                        w,
                    )
                    plugin_cands_x0[sname].append(_clean_for_k1_filter({**sig_p, **s_x0}))
                    plugin_cands_xprimary[sname].append(_clean_for_k1_filter({**sig_p, **s_pr}))

    # Per-strategy K=1 filtering under X-0 and under strict causal X-CH3
    skip_cr = "all" if exclude_counter_river else "none"
    acc_r48_x0, _ = core.filter_risk_budget_portfolio(cands_r48_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_g120_x0, _ = core.filter_risk_budget_portfolio(cands_g120_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_h05_x0, _ = core.filter_risk_budget_portfolio(cands_h05_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_drl_x0, _ = core.filter_risk_budget_portfolio(cands_drl_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_g10m_x0, _ = core.filter_risk_budget_portfolio(cands_g10m_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_se2_x0, _ = core.filter_risk_budget_portfolio(cands_se2_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river="none")
    acc_sb1_x0, _ = core.filter_risk_budget_portfolio(cands_sb1_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river="none")
    acc_mfan_x0, _ = core.filter_risk_budget_portfolio(cands_mfan_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_mchan_x0, _ = core.filter_risk_budget_portfolio(cands_mchan_x0, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)

    acc_r48_xch3, _ = core.filter_risk_budget_portfolio(cands_r48_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_g120_xch3, _ = core.filter_risk_budget_portfolio(cands_g120_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_h05_xch3, _ = core.filter_risk_budget_portfolio(cands_h05_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_drl_xch3, _ = core.filter_risk_budget_portfolio(cands_drl_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_g10m_xch3, _ = core.filter_risk_budget_portfolio(cands_g10m_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_se2_xch3, _ = core.filter_risk_budget_portfolio(cands_se2_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river="none")
    acc_sb1_xch3, _ = core.filter_risk_budget_portfolio(cands_sb1_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river="none")
    acc_mfan_xch3, _ = core.filter_risk_budget_portfolio(cands_mfan_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)
    acc_mchan_xch3, _ = core.filter_risk_budget_portfolio(cands_mchan_xch3, scheme="A0_K1_1R", small_min_stop_ticks=small_min_stop_ticks, skip_counter_river=skip_cr)

    standalone_map_x0 = {
        "Run48_Base": acc_r48_x0,
        "P-G120": acc_g120_x0,
        "P-H05": acc_h05_x0,
        "P-DRL": acc_drl_x0,
        "P-G10m": acc_g10m_x0,
        "S-E2_2L3L": acc_se2_x0,
        "S-B1_Intra": acc_sb1_x0,
        "M-Fan_Onset": acc_mfan_x0,
        "M-Chan_Turn": acc_mchan_x0,
    }
    standalone_map_xch3 = {
        "Run48_Base": acc_r48_xch3,
        "P-G120": acc_g120_xch3,
        "P-H05": acc_h05_xch3,
        "P-DRL": acc_drl_xch3,
        "P-G10m": acc_g10m_xch3,
        "S-E2_2L3L": acc_se2_xch3,
        "S-B1_Intra": acc_sb1_xch3,
        "M-Fan_Onset": acc_mfan_xch3,
        "M-Chan_Turn": acc_mchan_xch3,
    }
    for sp in SHADOW_PLUGIN_SPECS:
        sname = sp["strategy"]
        skip_mode = str(sp.get("skip_counter_river") or "none")
        min_st = float(sp.get("min_stop_ticks_small", small_min_stop_ticks))
        acc_p_x0, _ = core.filter_risk_budget_portfolio(
            plugin_cands_x0[sname], scheme="A0_K1_1R", small_min_stop_ticks=min_st, skip_counter_river=skip_mode
        )
        acc_p_pr, _ = core.filter_risk_budget_portfolio(
            plugin_cands_xprimary[sname], scheme="A0_K1_1R", small_min_stop_ticks=min_st, skip_counter_river=skip_mode
        )
        standalone_map_x0[sname] = acc_p_x0
        standalone_map_xch3[sname] = acc_p_pr

    # Persist forward trades (>= 2026-11-09) to append-only shadow_forward_archive.json and restore any left-edge slide-offs
    _sync_forward_archive(state_dir, standalone_map_x0, standalone_map_xch3, min_scanned_ts_by_slot, max_bar_close_ts)

    standalone_rolling: dict[str, Any] = {}
    standalone_forward: dict[str, Any] = {}
    for s_code, s_trades in standalone_map_x0.items():
        s_trades_xch3 = standalone_map_xch3[s_code]
        sum_roll_x0 = _summarize_ledger(s_trades)
        sum_roll_xch3 = _summarize_ledger(s_trades_xch3)
        sum_roll_x0["xch3_closed_count"] = sum_roll_xch3["closed_count"]
        sum_roll_x0["xch3_net2t_sum_r"] = sum_roll_xch3["net2t_sum_r"]
        sum_roll_x0["xch3_open_float_net2t_r"] = sum_roll_xch3["open_float_net2t_r"]
        sum_roll_x0["xch3_mtm_net2t_sum_r"] = sum_roll_xch3["mtm_net2t_sum_r"]
        sum_roll_x0["xch3_net2t_avg_r"] = sum_roll_xch3["net2t_avg_r"]
        sum_roll_x0["xch3_open_positions"] = sum_roll_xch3["open_positions"]
        sum_roll_x0["xch3_closed_positions"] = sum_roll_xch3["closed_positions"]
        standalone_rolling[s_code] = sum_roll_x0

        fwd_s = [t for t in s_trades if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
        fwd_s_xch3 = [t for t in s_trades_xch3 if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
        sum_fwd_x0 = _summarize_ledger(fwd_s)
        sum_fwd_xch3 = _summarize_ledger(fwd_s_xch3)
        f_date = STRATEGY_FREEZE_DATES.get(s_code, FORWARD_FREEZE_DATE)
        f_ts = int(dt.datetime.strptime(f_date, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())
        post_xch3 = [t for t in s_trades_xch3 if int(t["entry_close_ts"]) >= f_ts]
        sum_post_xch3 = _summarize_ledger(post_xch3)

        sum_fwd_x0["xch3_closed_count"] = sum_fwd_xch3["closed_count"]
        sum_fwd_x0["xch3_net2t_sum_r"] = sum_fwd_xch3["net2t_sum_r"]
        sum_fwd_x0["xch3_open_float_net2t_r"] = sum_fwd_xch3["open_float_net2t_r"]
        sum_fwd_x0["xch3_mtm_net2t_sum_r"] = sum_fwd_xch3["mtm_net2t_sum_r"]
        sum_fwd_x0["xch3_net2t_avg_r"] = sum_fwd_xch3["net2t_avg_r"]
        sum_fwd_x0["xch3_open_positions"] = sum_fwd_xch3["open_positions"]
        sum_fwd_x0["xch3_closed_positions"] = sum_fwd_xch3["closed_positions"]
        sum_fwd_x0["strategy_freeze_date"] = f_date
        sum_fwd_x0["strategy_freeze_ts"] = f_ts
        sum_fwd_x0["post_freeze_xch3_closed_count"] = sum_post_xch3["closed_count"]
        sum_fwd_x0["post_freeze_xch3_open_count"] = sum_post_xch3["open_count"]
        sum_fwd_x0["post_freeze_xch3_open_float_net2t_r"] = sum_post_xch3["open_float_net2t_r"]
        sum_fwd_x0["post_freeze_xch3_net2t_sum_r"] = sum_post_xch3["net2t_sum_r"]
        sum_fwd_x0["post_freeze_xch3_mtm_r"] = sum_post_xch3["mtm_net2t_sum_r"]
        standalone_forward[s_code] = sum_fwd_x0

    # Multi-strategy separate-slot portfolio ledgers under D-56 (no X-M20; Primary = Core3 x X-CH3 strict causal x Cap 7, Control = Core3 x X-0 x Cap 7)
    portfolio_configs = [
        (
            "PORT_Core3_XCH3_Cap7",
            "primary",
            "X-CH3_strict_causal",
            [("Run48_Base", 0, acc_r48_xch3), ("P-G120", 1, acc_g120_xch3), ("P-H05", 2, acc_h05_xch3)],
            PORTFOLIO_UNBE_CAP,
        ),
        (
            "PORT_Core3_X0_Cap7",
            "control",
            "X-0",
            [("Run48_Base", 0, acc_r48_x0), ("P-G120", 1, acc_g120_x0), ("P-H05", 2, acc_h05_x0)],
            PORTFOLIO_UNBE_CAP,
        ),
        (
            "PORT_Core3_XCH3_Uncapped",
            "diagnostic",
            "X-CH3_strict_causal",
            [("Run48_Base", 0, acc_r48_xch3), ("P-G120", 1, acc_g120_xch3), ("P-H05", 2, acc_h05_xch3)],
            None,
        ),
        (
            "PORT_Core3_X0_Uncapped",
            "diagnostic",
            "X-0",
            [("Run48_Base", 0, acc_r48_x0), ("P-G120", 1, acc_g120_x0), ("P-H05", 2, acc_h05_x0)],
            None,
        ),
        (
            "PORT_R48_G120_XCH3_Cap7",
            "diagnostic",
            "X-CH3_strict_causal",
            [("Run48_Base", 0, acc_r48_xch3), ("P-G120", 1, acc_g120_xch3)],
            PORTFOLIO_UNBE_CAP,
        ),
        (
            "PORT_R48_G120_X0_Cap7",
            "diagnostic",
            "X-0",
            [("Run48_Base", 0, acc_r48_x0), ("P-G120", 1, acc_g120_x0)],
            PORTFOLIO_UNBE_CAP,
        ),
    ]

    portfolio_rolling: dict[str, Any] = {}
    portfolio_forward: dict[str, Any] = {}
    for p_code, p_role, p_exit, s_lists, cap_v in portfolio_configs:
        roll_acc, roll_skip = _combine_separate_slots_with_cap(s_lists, cap=cap_v)
        r_sum = _summarize_ledger(roll_acc, skipped_by_cap=roll_skip)
        r_sum["role"] = p_role
        r_sum["exit_scheme"] = p_exit
        r_sum["strategies"] = [sn for sn, _, _ in s_lists]
        r_sum["unbreakeven_cap"] = cap_v
        portfolio_rolling[p_code] = r_sum

        fwd_lists = [
            (sn, so, [t for t in sl if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS])
            for sn, so, sl in s_lists
        ]
        fwd_acc, fwd_skip = _combine_separate_slots_with_cap(fwd_lists, cap=cap_v)
        f_sum = _summarize_ledger(fwd_acc, skipped_by_cap=fwd_skip)
        f_sum["role"] = p_role
        f_sum["exit_scheme"] = p_exit
        f_sum["strategies"] = [sn for sn, _, _ in s_lists]
        f_sum["unbreakeven_cap"] = cap_v
        portfolio_forward[p_code] = f_sum

    # Annotate primary vs control deltas (PORT_Core3_XCH3_Cap7 vs PORT_Core3_X0_Cap7)
    for scope_dict in (portfolio_rolling, portfolio_forward):
        base_net2t = scope_dict["PORT_Core3_X0_Cap7"]["net2t_sum_r"]
        scope_dict["PORT_Core3_XCH3_Cap7"]["delta_vs_X0_Cap7_net2t_r"] = round(
            scope_dict["PORT_Core3_XCH3_Cap7"]["net2t_sum_r"] - base_net2t, 2
        )

    payload = {
        "schema": "e08_shadow_strategy_ledgers/v2",
        "decision_ref": "D-20 / D-56 (Primary portfolio = Run48 + P-G120 + P-H05 x strict causal X-CH3 x Cap 7; Control = Core3 x X-0 x Cap 7; X-M20 excluded)",
        "updated_at": dt.datetime.now(BJ).isoformat(timespec="seconds"),
        "forward_freeze_date": FORWARD_FREEZE_DATE,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "target_closed_trades": TARGET_CLOSED_TRADES,
        "portfolio_unbreakeven_cap": PORTFOLIO_UNBE_CAP,
        "same_timestamp_priority_order": {
            "strategy_order": ["Run48_Base", "P-G120", "P-H05", "P-DRL"],
            "tie_breakers": ["entry_close_ts", "strategy_order", "symbol_alphabetical", "pair_alphabetical", "side"],
        },
        "standalone_strategies": {
            "forward_since_2026_11_09": standalone_forward,
            "rolling_window": standalone_rolling,
        },
        "portfolio_ledgers": {
            "forward_since_2026_11_09": portfolio_forward,
            "rolling_window": portfolio_rolling,
        },
    }

    json_path = state_dir / "shadow_strategy_ledgers.json"
    md_path = state_dir / "影子策略与组合账本看板.md"
    lb_md_path = state_dir / "独立策略年化与回撤总榜.md"
    _atomic_write_json(json_path, payload)
    md_path.write_text(render_shadow_strategy_dashboard_md(payload), encoding="utf-8")
    lb_md_path.write_text(render_standalone_leaderboard_md(payload), encoding="utf-8")
    return payload


if __name__ == "__main__":
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    res = update_shadow_strategy_ledgers(cfg, HERE / "state", None, lookback_bars=int(cfg.get("lookback_bars", 900)))
    for k in STANDALONE_STRATEGIES_ORDER:
        f = res["standalone_strategies"]["forward_since_2026_11_09"][k]
        r = res["standalone_strategies"]["rolling_window"][k]
        print(
            f"[Strategy {k:10s}] Forward(>=11-09): closed={f['closed_count']}/{f['target_closed_trades']}, open={f['open_count']}, "
            f"X0_Net2t={f['net2t_sum_r']:+.2f}R, XCH3_Net2t={f['xch3_net2t_sum_r']:+.2f}R | "
            f"Rolling900: closed={r['closed_count']}, open={r['open_count']}, X0_Net2t={r['net2t_sum_r']:+.2f}R, XCH3_Net2t={r['xch3_net2t_sum_r']:+.2f}R"
        )
    for k in (
        "PORT_Core3_XCH3_Cap7",
        "PORT_Core3_X0_Cap7",
        "PORT_Core3_XCH3_Uncapped",
        "PORT_Core3_X0_Uncapped",
        "PORT_R48_G120_XCH3_Cap7",
        "PORT_R48_G120_X0_Cap7",
    ):
        f = res["portfolio_ledgers"]["forward_since_2026_11_09"][k]
        r = res["portfolio_ledgers"]["rolling_window"][k]
        print(
            f"[Portfolio {k:26s}] Forward(>=11-09): closed={f['closed_count']}, open={f['open_count']} (unbe={f['open_unbreakeven_count']}), "
            f"peak_unbe={f['peak_unbreakeven_positions']}, skipped={f['skipped_by_cap_count']}, Net2t={f['net2t_sum_r']:+.2f}R | "
            f"Rolling900: closed={r['closed_count']}, peak_unbe={r['peak_unbreakeven_positions']}, skipped={r['skipped_by_cap_count']}, Net2t={r['net2t_sum_r']:+.2f}R"
        )
