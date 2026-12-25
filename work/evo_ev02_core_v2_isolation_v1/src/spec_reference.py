"""Independent clean-room specification reference implementation (`src/spec_reference.py`)
built directly from `knowledge/CORE_V1_SPEC.md` for `test_16` & `test_17` parity verification.

ZERO imports from `core_v2`, `e08_backtest`, `quant_lib`, `live_monitor`, or `research-ui/data_adapter`.
Pure Python 3.9.6 standard library ONLY.
Note: `live_monitor` production cutover is strictly `OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH`.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple


REF_CORE_MAS: Tuple[int, ...] = (3, 5, 10, 20, 35, 60)
REF_LONG_MAS: Tuple[int, ...] = (120, 168, 300)
REF_ALL_MAS: Tuple[int, ...] = REF_CORE_MAS + REF_LONG_MAS

LIVE_MONITOR_CUTOVER_STATUS = "OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH"


def _row_ok(row: Dict[str, Any]) -> bool:
    if not row.get("is_complete", True):
        return False
    if row.get("_load_quality_error") or row.get("source_conflict"):
        return False
    for k in ("open", "high", "low", "close"):
        v = row.get(k)
        if not isinstance(v, (int, float)) or v != v or abs(v) == float("inf"):
            return False
    return True


def _row_gap(row: Dict[str, Any]) -> bool:
    g = row.get("gap_before")
    if g is True or str(g).lower() in ("true", "yes", "1"):
        return True
    try:
        return float(g) > 0
    except (TypeError, ValueError):
        return False


def prepare_series_ref(bars: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Independent reference calculation of causal SMA{3,5,10,20,35,60,120,168,300} and ATR14."""
    n = len(bars)
    valid = [False] * n
    resets = [False] * n
    O = [0.0] * n
    H = [0.0] * n
    L_arr = [0.0] * n
    C = [0.0] * n
    M: Dict[int, List[Optional[float]]] = {p: [None] * n for p in REF_ALL_MAS}
    A: List[Optional[float]] = [None] * n

    seg_closes: List[float] = []
    seg_trs: List[float] = []
    prev_c: Optional[float] = None

    for i, row in enumerate(bars):
        ok = _row_ok(row)
        gap = _row_gap(row)
        valid[i] = ok
        resets[i] = gap
        if not ok or gap:
            seg_closes = []
            seg_trs = []
            prev_c = None
            if not ok:
                continue
        o, h, l_val, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        O[i], H[i], L_arr[i], C[i] = o, h, l_val, c
        seg_closes.append(c)
        for p in REF_ALL_MAS:
            if len(seg_closes) >= p:
                M[p][i] = sum(seg_closes[-p:]) / float(p)
        tr = (h - l_val) if prev_c is None else max(h - l_val, abs(h - prev_c), abs(l_val - prev_c))
        seg_trs.append(tr)
        if len(seg_trs) >= 14:
            A[i] = sum(seg_trs[-14:]) / 14.0
        prev_c = c

    return {
        "n": n,
        "valid": valid,
        "resets": resets,
        "O": O,
        "H": H,
        "L": L_arr,
        "C": C,
        "M": M,
        "A": A,
    }


def _ref_bend(series: List[Optional[float]], i: int, side: int) -> Optional[Tuple[int, float]]:
    lb = 6
    if i < lb + 1:
        return None
    ds: List[float] = []
    for j in range(i - lb, i + 1):
        a, b = series[j], series[j - 1]
        if a is None or b is None:
            return None
        ds.append(side * (a - b))
    past = ds[:-1]
    k = min(range(len(past)), key=lambda idx: past[idx])
    trough = past[k]
    pace = max(ds[: k + 1])
    if ds[-1] <= trough or ds[-1] <= 0 or pace <= 0 or trough >= pace:
        return None
    return lb - k, max(0.0, min(2.0, 1.0 - trough / pace))


def _ref_turn_sync(M_mic: Dict[int, List[Optional[float]]], i: int, side: int) -> bool:
    hits: List[int] = []
    for p in (3, 5, 10, 20):
        b = _ref_bend(M_mic[p], i, side)
        if b is not None and b[1] >= 0.25:
            hits.append(b[0])
    if len(hits) < 2:
        return False
    for a in hits:
        if sum(1 for b in hits if abs(a - b) <= 3) >= 2:
            m3_1, m3_0 = M_mic[3][i], M_mic[3][i - 1]
            m5_1, m5_0 = M_mic[5][i], M_mic[5][i - 1]
            if None not in (m3_1, m3_0, m5_1, m5_0):
                if side * (m3_1 - m3_0) > 0 and side * (m5_1 - m5_0) >= 0:
                    return True
    return False


def _ref_min3_5ma(
    M_mic: Dict[int, List[Optional[float]]],
    C_mic: List[float],
    O_mic: List[float],
    A_mic: List[Optional[float]],
    i: int,
    side: int,
) -> bool:
    if i < 40:
        return False
    at = A_mic[i]
    if at is None or at <= 0:
        return False
    for k in range(i - 4, i + 1):
        if any(M_mic[p][k] is None for p in (3, 5, 10, 20, 35)):
            return False
    sp_now = side * (M_mic[20][i] - M_mic[35][i])
    sp_prev = side * (M_mic[20][i - 3] - M_mic[35][i - 3])
    if sp_now <= 0 or sp_now < sp_prev:
        return False
    for k in range(i - 3, i + 1):
        if side * (C_mic[k] - M_mic[20][k]) < 0.0:
            return False
    if not any(side * (M_mic[10][k] - M_mic[3][k]) >= -0.05 * at for k in range(i - 3, i)):
        return False
    if side * (M_mic[3][i] - M_mic[3][i - 1]) <= 0 or side * (M_mic[5][i] - M_mic[5][i - 1]) <= 0:
        return False
    cm, om = C_mic[i], O_mic[i]
    if side == -1:
        if not (cm < om and cm <= min(M_mic[3][i], M_mic[5][i], M_mic[10][i])):
            return False
    else:
        if not (cm > om and cm >= max(M_mic[3][i], M_mic[5][i], M_mic[10][i])):
            return False
    d20 = side * (cm - M_mic[20][i]) / at
    return 1.200001 <= d20 <= 1.75


def _ref_river_state(prep_M: Dict[str, Any], T: int, side: int) -> str:
    M = prep_M["M"]
    A = prep_M["A"]
    if 60 <= T < prep_M["n"] and A[T]:
        at_T = float(A[T])
        m20, m35 = M[20][T], M[35][T]
        m120, m168, m300 = M[120][T], M[168][T], M[300][T]
        if None not in (m20, m35, m120, m168, m300) and at_T > 0:
            s120 = (side * (m120 - M[120][T - 3]) / at_T) if (T >= 3 and M[120][T - 3] is not None) else 0.0
            pro = (m120 > m168 > m300) if side > 0 else (m120 < m168 < m300)
            con = (m120 < m168 < m300) if side > 0 else (m120 > m168 > m300)
            above = (m20 > m120 and m35 > m168) if side > 0 else (m20 < m120 and m35 < m168)
            below = (m20 < m120 or m35 < m168) if side > 0 else (m20 > m120 or m35 > m168)
            if pro and above and s120 >= -0.02:
                return "all_aligned_with_river"
            if con and below and s120 <= 0.02:
                return "counter_river_headwind"
    return "inside_river_tangle"


def generate_and_simulate_pair_ref(
    ds_macro: List[Dict[str, Any]],
    ds_micro: List[Dict[str, Any]],
    *,
    macro_tf: str,
    micro_tf: str,
    symbol: str,
    tick_size: float,
    exclude_counter_river: bool = True,
    small_min_stop_ticks: float = 14.0,
) -> List[Dict[str, Any]]:
    """Independent end-to-end signal + X2 exit + Safe_Pyramiding pipeline per `CORE_V1_SPEC.md`."""
    pM = prepare_series_ref(ds_macro)
    pm = prepare_series_ref(ds_micro)

    # Causal macro-to-micro map
    nM = len(ds_macro)
    nm = len(ds_micro)
    mp: Dict[int, List[int]] = {i: [] for i in range(nM)}
    idx_M = 0
    for idx_m in range(nm):
        tm_o = int(ds_micro[idx_m]["open_ts"])
        tm_c = int(ds_micro[idx_m]["close_ts"])
        while idx_M + 1 < nM and int(ds_macro[idx_M + 1]["open_ts"]) <= tm_o:
            idx_M += 1
        if int(ds_macro[idx_M]["open_ts"]) <= tm_o:
            c_idx = idx_M - 1
            while c_idx >= 0 and (
                int(ds_macro[c_idx]["close_ts"]) > tm_c
                or int(ds_macro[c_idx].get("available_ts", ds_macro[c_idx]["close_ts"])) > tm_c
            ):
                c_idx -= 1
            if c_idx >= 0:
                mp.setdefault(c_idx + 1, []).append(idx_m)

    MM, AM = pM["M"], pM["A"]
    Mm, Am = pm["M"], pm["A"]
    Om, Hm, Lm, Cm = pm["O"], pm["H"], pm["L"], pm["C"]
    vm = pm["valid"]
    tick_f = float(tick_size)

    raw_sigs: List[Dict[str, Any]] = []
    last_idx = -999

    for T in range(65, nM - 1):
        at_M = AM[T]
        if at_M is None or at_M <= 0:
            continue
        if any(MM[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue
        if any(MM[p][T - 5] is None for p in (10, 20, 35, 60)):
            continue
        m5, m10, m20, m35, m60 = MM[5][T], MM[10][T], MM[20][T], MM[35][T], MM[60][T]
        is_s = (m20 < m35) and (m35 <= MM[35][T - 3])
        is_l = (m20 > m35) and (m35 >= MM[35][T - 3])
        if not (is_s or is_l):
            continue
        side = -1 if is_s else 1

        sl20 = side * (m20 - MM[20][T - 2]) / at_M
        psl20 = side * (MM[20][T - 2] - MM[20][T - 4]) / at_M
        curv = sl20 - psl20
        fan = abs(m20 - m60) / at_M
        d5r = side * (m20 - MM[20][T - 5]) / at_M if (T >= 10 and MM[20][T - 5] is not None) else sl20
        d5p = side * (MM[20][T - 5] - MM[20][T - 10]) / at_M if (T >= 10 and MM[20][T - 10] is not None) else sl20
        acc = abs(d5r - d5p)

        std_ok = (sl20 > 0.05) and (curv >= -0.15) and (fan <= 3.5) and (acc <= 1.2)
        sl35 = side * (m35 - MM[35][T - 5]) / at_M
        sp2035 = side * (m20 - m35) / at_M
        m35_ok = (sl35 >= 0.25) and (sp2035 >= 0.35) and (sl20 > -0.10) and (fan <= 3.5) and (acc <= 1.2)
        is_unlock = (not std_ok) and m35_ok
        if not (std_ok or m35_ok):
            continue

        # F2 anti-chop
        sl60 = side * (m60 - MM[60][T - 5]) / at_M
        f2_ord = (m20 > m35 > m60) if side == 1 else (m20 < m35 < m60)
        if (not f2_ord) or sl60 < -0.05 or fan < 0.45:
            continue
        crosses = 0
        for k in range(max(1, T - 14), T + 1):
            dc = MM[10][k] - MM[20][k]
            dp = MM[10][k - 1] - MM[20][k - 1]
            if dc * dp <= 0 and (abs(dc) > 1e-9 or abs(dp) > 1e-9):
                crosses += 1
        if crosses > (2 if is_unlock else 1):
            continue

        for idx_m in mp.get(T + 1, []):
            if idx_m - last_idx < 6 or not vm[idx_m] or idx_m < 35:
                continue
            at_m = Am[idx_m]
            if at_m is None or at_m <= 0 or any(Mm[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                continue
            om, hm, lm, cm = Om[idx_m], Hm[idx_m], Lm[idx_m], Cm[idx_m]
            if hm <= lm:
                continue
            if is_unlock:
                if side * (cm - m20) < -0.05 * at_M:
                    continue
                if side * (MM[10][T] - MM[10][T - 1]) / at_M < -0.03:
                    continue
            # touch_ma_bounded
            if side == -1:
                t_ok = ((hm >= m5 - 0.2 * at_M) or (hm >= m10 - 0.2 * at_M) or (hm >= m20 - 0.4 * at_M)) and (cm <= m35) and (hm <= m35 + 0.5 * at_M)
            else:
                t_ok = ((lm <= m5 + 0.2 * at_M) or (lm <= m10 + 0.2 * at_M) or (lm <= m20 + 0.4 * at_M)) and (cm >= m35) and (lm >= m35 - 0.5 * at_M)
            if not t_ok:
                continue

            m3m, m5m, m10m, m20m = Mm[3][idx_m], Mm[5][idx_m], Mm[10][idx_m], Mm[20][idx_m]
            d20 = side * (cm - m20m) / at_m
            d10 = side * (cm - m10m) / at_m
            conv = (max(m3m, m5m, m10m) - min(m3m, m5m, m10m)) <= 0.8 * at_m
            sync_ok = conv and _ref_turn_sync(Mm, idx_m, side) and ((cm < om and cm < m5m) if side == -1 else (cm > om and cm > m5m))
            tb = (-0.3 <= d20 <= 1.2) and (d10 <= 1.0) and sync_ok
            tm3 = False if tb else _ref_min3_5ma(Mm, Cm, Om, Am, idx_m, side)
            if tb or tm3:
                sl_p = (max(hm, Hm[idx_m - 1]) + tick_f) if side == -1 else (min(lm, Lm[idx_m - 1]) - tick_f)
                risk = max(abs(cm - sl_p), 0.5 * at_m)
                rv = _ref_river_state(pM, T, side)
                st_ticks = risk / tick_f
                if small_min_stop_ticks > 0 and micro_tf in ("30m", "15m", "10m", "5m") and st_ticks < small_min_stop_ticks - 1e-9:
                    pass
                elif exclude_counter_river and rv == "counter_river_headwind":
                    pass
                else:
                    raw_sigs.append(
                        {
                            "symbol": symbol,
                            "pair": "%s->%s" % (macro_tf, micro_tf),
                            "side": side,
                            "entry_idx": idx_m,
                            "entry_p": cm,
                            "risk": risk,
                            "branch": "M35_Unlock" if is_unlock else ("Min3_5MA" if tm3 else "L0_Base"),
                        }
                    )
                last_idx = idx_m
                break

    # Independent X2 exit simulation
    sims: List[Dict[str, Any]] = []
    for tr in raw_sigs:
        side = tr["side"]
        e_idx = tr["entry_idx"]
        ep = tr["entry_p"]
        rk = tr["risk"]
        sl_p = (ep + rk) if side == -1 else (ep - rk)
        l2_sl = sl_p
        be_idx: Optional[int] = None
        best_fav = 0.0
        l1_closed = False
        l1_ep = ep
        f_ep = ep
        f_idx = e_idx
        reason = "time"
        end_i = min(e_idx + 9999, nm - 1)
        for ci in range(e_idx + 1, end_i + 1):
            if not vm[ci]:
                continue
            om, hm, lm, cm = Om[ci], Hm[ci], Lm[ci], Cm[ci]
            act_sl = l2_sl if l1_closed else sl_p
            if (side == -1 and om >= act_sl) or (side == 1 and om <= act_sl):
                f_ep, f_idx, reason = om, ci, "sl_gap"
                if not l1_closed:
                    l1_closed, l1_ep = True, om
                break
            if (side == -1 and hm >= act_sl) or (side == 1 and lm <= act_sl):
                f_ep, f_idx, reason = act_sl, ci, "sl_normal"
                if not l1_closed:
                    l1_closed, l1_ep = True, act_sl
                break
            fav = (ep - lm) if side == -1 else (hm - ep)
            if fav > best_fav:
                best_fav = fav
            m5c, m20c = Mm[5][ci], Mm[20][ci]
            brk20 = ((cm > m20c and m5c > m20c) if side == -1 else (cm < m20c and m5c < m20c)) if (m5c is not None and m20c is not None) else False
            if not l1_closed and best_fav >= 2.0 * rk:
                l1_closed = True
                l1_ep = (ep - 2.0 * rk) if side == -1 else (ep + 2.0 * rk)
            if l1_closed and best_fav >= 3.0 * rk and brk20:
                f_ep, f_idx, reason = cm, ci, "leg2_ma20_cross"
                break
            new_sl = l2_sl
            if best_fav >= 4.0 * rk:
                t2 = (ep - 0.55 * best_fav) if side == -1 else (ep + 0.55 * best_fav)
                new_sl = min(new_sl, t2) if side == -1 else max(new_sl, t2)
            elif best_fav >= 2.0 * rk:
                b2 = (ep - 0.3 * rk) if side == -1 else (ep + 0.3 * rk)
                new_sl = min(new_sl, b2) if side == -1 else max(new_sl, b2)
            if l1_closed and new_sl != l2_sl:
                if be_idx is None and ((side == -1 and new_sl <= ep) or (side == 1 and new_sl >= ep)):
                    be_idx = ci
                ppa = (hm if cm > om else cm) if side == -1 else (lm if cm < om else cm)
                if (side == -1 and ppa >= new_sl) or (side == 1 and ppa <= new_sl):
                    f_ep, f_idx, reason = new_sl, ci, "sl_intrabar_retrace"
                    break
            l2_sl = new_sl
            f_ep, f_idx = cm, ci
            if not l1_closed:
                l1_ep = cm
            if (not l1_closed) and (ci - e_idx) >= 48:
                reason = "stagnant_no2r_48"
                break
        pnl1 = (ep - l1_ep) if side == -1 else (l1_ep - ep)
        pnl2 = (ep - f_ep) if side == -1 else (f_ep - ep)
        sims.append(
            {
                **tr,
                "exit_idx": f_idx,
                "breakeven_idx": be_idx,
                "exit_reason": reason,
                "ret_r": (0.5 * pnl1 + 0.5 * pnl2) / rk,
            }
        )

    # Independent Safe_Pyramiding filter
    accepted: List[Dict[str, Any]] = []
    active_by_slot: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for st in sims:
        sk = (st["symbol"], st["pair"])
        ei = st["entry_idx"]
        act = [o for o in active_by_slot[sk] if o["exit_idx"] >= ei]
        active_by_slot[sk] = act
        if all(o["breakeven_idx"] is not None and o["breakeven_idx"] < ei for o in act):
            accepted.append(st)
            act.append(st)
    return accepted
