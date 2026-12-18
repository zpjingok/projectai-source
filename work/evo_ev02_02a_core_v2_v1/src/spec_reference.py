"""Completely independent specification reference implementation for `EV02` Test 16 & Test 17.

ZERO imports from `core_v2`, `e08_backtest`, `quant_lib`, `data_adapter`, or `live_monitor`.
Independently re-derives `prepare_series` (`SMA 3/5/10/20/35/60/120/168/300` + `ATR14` with gap/invalid
reset), `D3_Minimal_Combo + F2_anti_chop` signal generation, `X2_stag48_unlim_runner` exit simulation,
and `Safe_Pyramiding` slot gating straight from `knowledge/CORE_V1_SPEC.md` so `core_v2` can be
verified trade-for-trade and bit-for-bit without touching forbidden legacy packages or `2026` live data.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def _row_ok(row: Dict[str, Any]) -> bool:
    if not row.get("is_complete", True):
        return False
    if row.get("_load_quality_error") or row.get("source_conflict"):
        return False
    for key in ("open", "high", "low", "close"):
        val = row.get(key)
        if not isinstance(val, (int, float)) or isinstance(val, bool):
            return False
        if val != val or abs(val) == float("inf"):
            return False
    return True


def _row_gap(row: Dict[str, Any]) -> bool:
    g = row.get("gap_before")
    if g is True or str(g).lower() in ("true", "yes", "1"):
        return True
    try:
        return float(g) > 0.0
    except (TypeError, ValueError):
        return False


def ref_prepare_series(bars: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Independent O(N*P) direct window summation reference for SMA{3,5,10,20,35,60,120,168,300} + ATR14."""
    periods = (3, 5, 10, 20, 35, 60, 120, 168, 300)
    n = len(bars)
    valid = [_row_ok(r) for r in bars]
    resets = [_row_gap(r) for r in bars]
    O = [float(r["open"]) if ok else 0.0 for r, ok in zip(bars, valid)]
    H = [float(r["high"]) if ok else 0.0 for r, ok in zip(bars, valid)]
    L = [float(r["low"]) if ok else 0.0 for r, ok in zip(bars, valid)]
    C = [float(r["close"]) if ok else 0.0 for r, ok in zip(bars, valid)]

    # Split into contiguous valid segments separated by invalid bars or gap_before=True
    M: Dict[int, List[Optional[float]]] = {p: [None] * n for p in periods}
    A: List[Optional[float]] = [None] * n
    contig_run = [0] * n

    seg_c: List[float] = []
    seg_tr: List[float] = []
    for i in range(n):
        if not valid[i] or resets[i]:
            seg_c = []
            seg_tr = []
            if not valid[i]:
                continue
        prev_c = seg_c[-1] if seg_c else None
        tr = (H[i] - L[i]) if prev_c is None else max(H[i] - L[i], abs(H[i] - prev_c), abs(L[i] - prev_c))
        seg_c.append(C[i])
        seg_tr.append(tr)
        k = len(seg_c)
        contig_run[i] = k
        for p in periods:
            if k >= p:
                M[p][i] = sum(seg_c[k - p : k]) / p
        if k >= 14:
            A[i] = sum(seg_tr[k - 14 : k]) / 14.0

    return {"n": n, "valid": valid, "resets": resets, "contig_run": contig_run, "O": O, "H": H, "L": L, "C": C, "M": M, "A": A}


def _ref_bend(ma_arr: List[Optional[float]], i: int, side: int) -> Optional[Tuple[int, float]]:
    if i < 7:
        return None
    ds: List[float] = []
    for j in range(i - 6, i + 1):
        a, b = ma_arr[j], ma_arr[j - 1]
        if a is None or b is None:
            return None
        ds.append(side * (a - b))
    past = ds[:-1]
    k = min(range(len(past)), key=lambda idx: past[idx])
    trough = past[k]
    pace = max(past[: k + 1])
    if ds[-1] <= trough or ds[-1] <= 0 or pace <= 0 or trough >= pace:
        return None
    depth = max(0.0, min(2.0, 1.0 - trough / pace))
    return (6 - k, depth)


def _ref_turn_sync(M: Dict[int, List[Optional[float]]], i: int, side: int) -> bool:
    hits: List[int] = []
    for p in (3, 5, 10, 20):
        res = _ref_bend(M[p], i, side)
        if res is not None and res[1] >= 0.25:
            hits.append(res[0])
    if len(hits) < 2:
        return False
    for a in hits:
        if sum(1 for b in hits if abs(a - b) <= 3) >= 2:
            m3a, m3b = M[3][i], M[3][i - 1]
            m5a, m5b = M[5][i], M[5][i - 1]
            if m3a is not None and m3b is not None and m5a is not None and m5b is not None:
                if side * (m3a - m3b) > 0 and side * (m5a - m5b) >= 0:
                    return True
    return False


def _ref_min3_5ma(M: Dict[int, List[Optional[float]]], C: List[float], O: List[float], A: List[Optional[float]], i: int, side: int) -> bool:
    if i < 40:
        return False
    at = A[i]
    if at is None or at <= 0:
        return False
    for k in range(i - 4, i + 1):
        if any(M[p][k] is None for p in (3, 5, 10, 20, 35)):
            return False
    sp_now = side * (M[20][i] - M[35][i])
    sp_prev3 = side * (M[20][i - 3] - M[35][i - 3])
    if sp_now <= 0 or sp_now < sp_prev3:
        return False
    if any(side * (C[k] - M[20][k]) < 0.0 for k in range(i - 3, i + 1)):
        return False
    if not any(side * (M[10][k] - M[3][k]) >= -0.05 * at for k in range(i - 3, i)):
        return False
    if side * (M[3][i] - M[3][i - 1]) <= 0 or side * (M[5][i] - M[5][i - 1]) <= 0:
        return False
    cm, om = C[i], O[i]
    if side == 1:
        if not (cm > om and cm >= max(M[3][i], M[5][i], M[10][i])):
            return False
    else:
        if not (cm < om and cm <= min(M[3][i], M[5][i], M[10][i])):
            return False
    dist20 = side * (cm - M[20][i]) / at
    return 1.200001 <= dist20 <= 1.75


def _ref_river(pM: Dict[str, Any], T: int, side: int) -> str:
    M = pM["M"]
    if not (60 <= T < pM["n"] and pM["A"][T]):
        return "inside_river_tangle"
    at = float(pM["A"][T])
    m20, m35, m120, m168, m300 = M[20][T], M[35][T], M[120][T], M[168][T], M[300][T]
    if any(x is None for x in (m20, m35, m120, m168, m300)) or at <= 0:
        return "inside_river_tangle"
    s120 = side * (m120 - M[120][T - 3]) / at if (T >= 3 and M[120][T - 3] is not None) else 0.0
    pro = (m120 > m168 > m300) if side > 0 else (m120 < m168 < m300)
    con = (m120 < m168 < m300) if side > 0 else (m120 > m168 > m300)
    above = (m20 > m120 and m35 > m168) if side > 0 else (m20 < m120 and m35 < m168)
    below = (m20 < m120 or m35 < m168) if side > 0 else (m20 > m120 or m35 > m168)
    if pro and above and s120 >= -0.02:
        return "all_aligned_with_river"
    if con and below and s120 <= 0.02:
        return "counter_river_headwind"
    return "inside_river_tangle"


def ref_evaluate_pair_end_to_end(
    ds_macro: List[Dict[str, Any]],
    ds_micro: List[Dict[str, Any]],
    macro_tf: str,
    micro_tf: str,
    *,
    tick_size: float,
    exclude_counter_river: bool = True,
    small_min_stop_ticks: float = 14.0,
) -> List[Dict[str, Any]]:
    """Independent end-to-end reference pipeline: causal map -> D3_Minimal_Combo + F2 -> X2 -> Safe_Pyramiding."""
    tf_sec = {"5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400}
    m_close = [int(b["close_ts"]) if b.get("close_ts") is not None else int(b["time"]) + tf_sec[macro_tf] for b in ds_macro]
    m_avail = [max(mc, int(b["available_ts"])) if b.get("available_ts") is not None else mc for mc, b in zip(m_close, ds_macro)]
    m_open = [int(b["time"]) for b in ds_macro]

    mp: Dict[int, List[int]] = {i: [] for i in range(len(ds_macro))}
    idx_M = 0
    for idx_m, bm in enumerate(ds_micro):
        tm_o = int(bm["time"])
        tm_c = int(bm["close_ts"]) if bm.get("close_ts") is not None else tm_o + tf_sec[micro_tf]
        while idx_M + 1 < len(ds_macro) and m_open[idx_M + 1] <= tm_o:
            idx_M += 1
        if len(ds_macro) == 0 or m_open[idx_M] > tm_o:
            continue
        t_c = idx_M - 1
        while t_c >= 0 and not (m_close[t_c] <= tm_o and m_close[t_c] <= tm_c and m_avail[t_c] <= tm_c):
            t_c -= 1
        mp[t_c + 1].append(idx_m)

    pM = ref_prepare_series(ds_macro)
    pm = ref_prepare_series(ds_micro)
    M_M, A_M = pM["M"], pM["A"]
    M_m, A_m = pm["M"], pm["A"]
    O_m, H_m, L_m, C_m, V_m = pm["O"], pm["H"], pm["L"], pm["C"], pm["valid"]

    raw_sigs: List[Dict[str, Any]] = []
    last_i = -999
    for T in range(65, len(ds_macro) - 1):
        atM = A_M[T]
        if atM is None or atM <= 0:
            continue
        if any(M_M[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue
        if any(M_M[p][T - 5] is None for p in (10, 20, 35, 60)):
            continue
        m5M, m10M, m20M, m35M, m60M = M_M[5][T], M_M[10][T], M_M[20][T], M_M[35][T], M_M[60][T]
        is_sh = (m20M < m35M) and (m35M <= M_M[35][T - 3])
        is_lg = (m20M > m35M) and (m35M >= M_M[35][T - 3])
        if not (is_sh or is_lg):
            continue
        side = -1 if is_sh else 1

        slp20 = side * (m20M - M_M[20][T - 2]) / atM
        pslp20 = side * (M_M[20][T - 2] - M_M[20][T - 4]) / atM
        curv20 = slp20 - pslp20
        fan = abs(m20M - m60M) / atM
        d5r = side * (m20M - M_M[20][T - 5]) / atM if (T >= 10 and M_M[20][T - 5] is not None) else slp20
        d5p = side * (M_M[20][T - 5] - M_M[20][T - 10]) / atM if (T >= 10 and M_M[20][T - 10] is not None) else slp20
        acc = abs(d5r - d5p)

        std_ok = (slp20 > 0.05) and (curv20 >= -0.15) and (fan <= 3.5) and (acc <= 1.2)
        slp35_5 = side * (m35M - M_M[35][T - 5]) / atM
        sp20_35 = side * (m20M - m35M) / atM
        m35_ok = (slp35_5 >= 0.25) and (sp20_35 >= 0.35) and (slp20 > -0.10) and (fan <= 3.5) and (acc <= 1.2)
        if not (std_ok or m35_ok):
            continue
        is_m35_br = (not std_ok) and m35_ok

        slp60_5 = side * (m60M - M_M[60][T - 5]) / atM
        ord_ok = (m20M > m35M > m60M) if side == 1 else (m20M < m35M < m60M)
        if (not ord_ok) or slp60_5 < -0.05 or fan < 0.45:
            continue
        cc = 0
        for k in range(max(1, T - 14), T + 1):
            dc = M_M[10][k] - M_M[20][k]
            dp = M_M[10][k - 1] - M_M[20][k - 1]
            if dc * dp <= 0 and (abs(dc) > 1e-9 or abs(dp) > 1e-9):
                cc += 1
        if cc > (2 if is_m35_br else 1):
            continue

        for i in mp.get(T + 1, []):
            if i - last_i < 6 or not V_m[i] or i < 35:
                continue
            atm = A_m[i]
            if atm is None or atm <= 0 or any(M_m[p][i] is None for p in (3, 5, 10, 20, 35)):
                continue
            om, hm, lm, cm = O_m[i], H_m[i], L_m[i], C_m[i]
            if hm - lm <= 0:
                continue
            if is_m35_br:
                if side * (cm - m20M) < -0.05 * atM:
                    continue
                if side * (M_M[10][T] - M_M[10][T - 1]) / atM < -0.03:
                    continue
            if side == 1:
                tch = (lm <= m5M + 0.2 * atM or lm <= m10M + 0.2 * atM or lm <= m20M + 0.4 * atM) and (cm >= m35M) and (lm >= m35M - 0.5 * atM)
            else:
                tch = (hm >= m5M - 0.2 * atM or hm >= m10M - 0.2 * atM or hm >= m20M - 0.4 * atM) and (cm <= m35M) and (hm <= m35M + 0.5 * atM)
            if not tch:
                continue

            d20 = side * (cm - M_m[20][i]) / atm
            d10 = side * (cm - M_m[10][i]) / atm
            conv = (max(M_m[3][i], M_m[5][i], M_m[10][i]) - min(M_m[3][i], M_m[5][i], M_m[10][i])) <= 0.8 * atm
            trig_base = (
                (-0.3 <= d20 <= 1.2)
                and (d10 <= 1.0)
                and conv
                and _ref_turn_sync(M_m, i, side)
                and ((cm > om and cm > M_m[5][i]) if side == 1 else (cm < om and cm < M_m[5][i]))
            )
            trig_min3 = (not trig_base) and _ref_min3_5ma(M_m, C_m, O_m, A_m, i, side)
            if trig_base or trig_min3:
                sl = (max(hm, H_m[i - 1]) + tick_size) if side == -1 else (min(lm, L_m[i - 1]) - tick_size)
                rk = max(abs(cm - sl), 0.5 * atm)
                rv = _ref_river(pM, T, side)
                raw_sigs.append({
                    "entry_idx": i,
                    "side": side,
                    "entry_p": cm,
                    "risk": rk,
                    "river_state": rv,
                    "branch": "M35_Unlock" if is_m35_br else ("Min3_5MA" if trig_min3 else "L0_Base"),
                })
                last_i = i
                break

    # Apply gate + X2 simulation + Safe_Pyramiding
    sims: List[Dict[str, Any]] = []
    for sig in raw_sigs:
        if small_min_stop_ticks > 0 and micro_tf in ("30m", "15m", "10m", "5m") and (sig["risk"] / tick_size) < small_min_stop_ticks - 1e-9:
            continue
        if exclude_counter_river and sig["river_state"] == "counter_river_headwind":
            continue
        e_i = sig["entry_idx"]
        side = sig["side"]
        ep = sig["entry_p"]
        rk = sig["risk"]
        sl1 = (ep + rk) if side == -1 else (ep - rk)
        sl2 = sl1
        be_i: Optional[int] = None
        best = 0.0
        l1_done = False
        l1_p = ep
        ex_p = ep
        ex_i = e_i
        rsn = "time"
        for k in range(e_i + 1, min(e_i + 9999, len(ds_micro) - 1) + 1):
            if not V_m[k]:
                continue
            om, hm, lm, cm = O_m[k], H_m[k], L_m[k], C_m[k]
            asl = sl2 if l1_done else sl1
            if (side == -1 and om >= asl) or (side == 1 and om <= asl):
                ex_p, ex_i, rsn = om, k, "sl_gap"
                if not l1_done:
                    l1_done, l1_p = True, om
                break
            if (side == -1 and hm >= asl) or (side == 1 and lm <= asl):
                ex_p, ex_i, rsn = asl, k, "sl_normal"
                if not l1_done:
                    l1_done, l1_p = True, asl
                break
            fav = (ep - lm) if side == -1 else (hm - ep)
            if fav > best:
                best = fav
            m20k, m5k = M_m[20][k], M_m[5][k]
            brk = False
            if m20k is not None and m5k is not None:
                brk = (cm > m20k and m5k > m20k) if side == -1 else (cm < m20k and m5k < m20k)
            if not l1_done and best >= 2.0 * rk:
                l1_done = True
                l1_p = (ep - 2.0 * rk) if side == -1 else (ep + 2.0 * rk)
            if l1_done and best >= 3.0 * rk and brk:
                ex_p, ex_i, rsn = cm, k, "leg2_ma20_cross"
                break
            nsl2 = sl2
            if best >= 4.0 * rk:
                t2 = (ep - 0.55 * best) if side == -1 else (ep + 0.55 * best)
                nsl2 = min(nsl2, t2) if side == -1 else max(nsl2, t2)
            elif best >= 2.0 * rk:
                b2 = (ep - 0.3 * rk) if side == -1 else (ep + 0.3 * rk)
                nsl2 = min(nsl2, b2) if side == -1 else max(nsl2, b2)
            if l1_done and nsl2 != sl2:
                if be_i is None and ((side == -1 and nsl2 <= ep) or (side == 1 and nsl2 >= ep)):
                    be_i = k
                ppa = (hm if cm > om else cm) if side == -1 else (lm if cm < om else cm)
                if (side == -1 and ppa >= nsl2) or (side == 1 and ppa <= nsl2):
                    ex_p, ex_i, rsn = nsl2, k, "sl_intrabar_retrace"
                    break
            sl2 = nsl2
            ex_p, ex_i = cm, k
            if not l1_done:
                l1_p = cm
            if (not l1_done) and (k - e_i) >= 48:
                rsn = "stagnant_no2r_48"
                break
        p1 = (ep - l1_p) if side == -1 else (l1_p - ep)
        p2 = (ep - ex_p) if side == -1 else (ex_p - ep)
        sims.append({
            "entry_idx": e_i,
            "exit_idx": ex_i,
            "breakeven_idx": be_i,
            "side": side,
            "entry_p": ep,
            "exit_p": ex_p,
            "ret_r": (0.5 * p1 + 0.5 * p2) / rk,
            "exit_reason": rsn,
            "branch": sig["branch"],
        })

    # Safe_Pyramiding filter
    accepted: List[Dict[str, Any]] = []
    active: List[Dict[str, Any]] = []
    for st in sims:
        e_i = st["entry_idx"]
        active = [o for o in active if o["exit_idx"] >= e_i]
        if all(o["breakeven_idx"] is not None and o["breakeven_idx"] < e_i for o in active):
            accepted.append(st)
            active.append(st)
    return accepted
