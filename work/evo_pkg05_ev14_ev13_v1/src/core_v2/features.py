"""Signal feature operators and mainline entry generator (`D3_Minimal_Combo + F2_anti_chop`)
for isolated `core_v2.0.0`.

Pure Python 3.9.6 standard library ONLY.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .data import ensure_long_mas, get_symbol_sector, get_symbol_tick
from .timeline import TF_MINUTES, TF_SECONDS, build_macro_to_micro_map, infer_tf_label

RESONANCE_LOOKBACK = 6
RESONANCE_SYNC = 3


def signed_dist_ma(close: float, ma: float, atr: float, side: int) -> float:
    """Compute signed ATR-normalized distance from `ma` along `side` (`+1` long, `-1` short)."""
    if atr <= 0:
        raise ValueError("atr must be > 0, got %r" % (atr,))
    if side not in (1, -1):
        raise ValueError("side must be +1 or -1, got %r" % (side,))
    return float(side) * (float(close) - float(ma)) / float(atr)


def check_touch_ma_bounded(
    hm: float,
    lm: float,
    cm: float,
    m5_M: float,
    m10_M: float,
    m20_M: float,
    m35_M: float,
    at_M: float,
    side: int,
) -> bool:
    """Bounded pullback touch to macro MA5/10/20 without crashing through macro MA35; exact long/short mirror."""
    if at_M <= 0:
        return False
    if side == -1:
        touch_legacy = (
            (hm >= m5_M - 0.2 * at_M)
            or (hm >= m10_M - 0.2 * at_M)
            or (hm >= m20_M - 0.4 * at_M)
        )
        return bool(touch_legacy and (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M))
    if side == 1:
        touch_legacy = (
            (lm <= m5_M + 0.2 * at_M)
            or (lm <= m10_M + 0.2 * at_M)
            or (lm <= m20_M + 0.4 * at_M)
        )
        return bool(touch_legacy and (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M))
    raise ValueError("side must be +1 or -1, got %r" % (side,))


def true_local_bend(
    series: List[Optional[float]],
    i: int,
    direction: int,
    lookback: int = RESONANCE_LOOKBACK,
) -> Optional[Tuple[int, float]]:
    """Detect genuine local pullback/deceleration bend followed by trend-direction recovery."""
    if i < lookback + 1:
        return None
    slopes: List[float] = []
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


def check_true_turn_sync(
    M_micro: Dict[int, List[Optional[float]]],
    idx_m: int,
    side: int,
    min_depth: float = 0.25,
) -> bool:
    """Check all 4 elements of multi-MA synchronous bend and turn recovery (`turn_sync`)."""
    bends: Dict[int, Tuple[int, float]] = {}
    for p in (3, 5, 10, 20):
        b = true_local_bend(M_micro[p], idx_m, side, lookback=RESONANCE_LOOKBACK)
        if b is not None and b[1] >= min_depth:
            bends[p] = b
    if len(bends) < 2:
        return False
    agos = [v[0] for v in bends.values()]
    for idx_a in range(len(agos)):
        synced = sum(1 for idx_b in range(len(agos)) if abs(agos[idx_a] - agos[idx_b]) <= RESONANCE_SYNC)
        if synced >= 2:
            m3_now, m3_prev = M_micro[3][idx_m], M_micro[3][idx_m - 1]
            m5_now, m5_prev = M_micro[5][idx_m], M_micro[5][idx_m - 1]
            if m3_now is not None and m3_prev is not None and m5_now is not None and m5_prev is not None:
                if side * (m3_now - m3_prev) > 0 and side * (m5_now - m5_prev) >= 0:
                    return True
    return False


def check_minimal_3param_5ma(
    M_micro: Dict[int, List[Optional[float]]],
    C_micro: List[float],
    O_micro: List[float],
    A_micro: List[Optional[float]],
    idx_m: int,
    side: int,
    strict_deep_fan: bool = True,
) -> bool:
    """De-fitted 3-Parameter 5-MA Coupling (`Min3_5MA`) with strict branch isolation (`1.2 < dist_m20 <= 1.75`)."""
    if idx_m < 40:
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
    touched_m10 = any(side * (M_micro[10][k] - M_micro[3][k]) >= -0.05 * at for k in range(idx_m - 3, idx_m))
    if not touched_m10:
        return False

    dm3 = side * (M_micro[3][idx_m] - M_micro[3][idx_m - 1])
    dm5 = side * (M_micro[5][idx_m] - M_micro[5][idx_m - 1])
    if dm3 <= 0 or dm5 <= 0:
        return False

    cm, om = C_micro[idx_m], O_micro[idx_m]
    if side == -1:
        if not (cm < om and cm <= min(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False
    else:
        if not (cm > om and cm >= max(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False

    dist_m20 = signed_dist_ma(cm, M_micro[20][idx_m], at, side)
    # ADV-RT-EV02-04: exact strict inequality (no 1e-6 dead-zone)
    if strict_deep_fan:
        return (1.2 < dist_m20 <= 1.75)
    return (0.0 <= dist_m20 <= 1.75)


def check_macro_river_120_168(
    M_macro: Dict[int, List[Optional[float]]],
    A_macro: List[Optional[float]],
    T: int,
    side: int,
) -> bool:
    if T < 175:
        return False
    at_M = A_macro[T]
    if at_M is None or at_M <= 0:
        return False
    m20_M = M_macro[20][T]
    m35_M = M_macro[35][T]
    m120_M = M_macro[120][T]
    m168_M = M_macro[168][T]
    if any(x is None for x in (m20_M, m35_M, m120_M, m168_M, M_macro[120][T - 5], M_macro[168][T - 5])):
        return False
    slope_m120_5 = side * (m120_M - M_macro[120][T - 5]) / at_M
    slope_m168_5 = side * (m168_M - M_macro[168][T - 5]) / at_M
    if side == 1:
        if not (m20_M > m35_M > m120_M > m168_M) or slope_m120_5 < -0.02 or slope_m168_5 < -0.02:
            return False
    else:
        if not (m20_M < m35_M < m120_M < m168_M) or slope_m120_5 < -0.02 or slope_m168_5 < -0.02:
            return False
    if abs(m20_M - m120_M) / at_M < 0.60:
        return False
    for k in range(max(1, T - 14), T + 1):
        d_curr = M_macro[20][k] - M_macro[35][k]
        d_prev = M_macro[20][k - 1] - M_macro[35][k - 1]
        if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
            return False
    return True


def compute_macro_river_state(
    prep_macro: Dict[str, Any],
    T_closed: int,
    side: int,
) -> Dict[str, Any]:
    ensure_long_mas(prep_macro, (120, 168, 300))
    M_mac = prep_macro["M"]
    river_state = "inside_river_tangle"
    dist_to_m120 = None
    macro_m20_slope5 = 0.0
    macro_sp20_35 = 0.0
    is_surge = False
    if 60 <= T_closed < prep_macro["n"] and prep_macro["A"][T_closed]:
        at_T = float(prep_macro["A"][T_closed])
        m20_T, m35_T = M_mac[20][T_closed], M_mac[35][T_closed]
        if m20_T is not None and m35_T is not None and at_T > 0:
            if T_closed >= 5 and M_mac[20][T_closed - 5] is not None:
                macro_m20_slope5 = float(side * (m20_T - M_mac[20][T_closed - 5]) / at_T)
            macro_sp20_35 = float(side * (m20_T - m35_T) / at_T)
            is_surge = bool(macro_m20_slope5 >= 0.45 and macro_sp20_35 >= 0.35)
        m120_T = M_mac[120][T_closed]
        m168_T = M_mac[168][T_closed]
        m300_T = M_mac[300][T_closed]
        if m120_T is not None and m168_T is not None and m300_T is not None and at_T > 0:
            s120 = (
                side * (m120_T - M_mac[120][T_closed - 3]) / at_T
                if (T_closed >= 3 and M_mac[120][T_closed - 3] is not None)
                else 0.0
            )
            pro_order = (m120_T > m168_T > m300_T) if side > 0 else (m120_T < m168_T < m300_T)
            con_order = (m120_T < m168_T < m300_T) if side > 0 else (m120_T > m168_T > m300_T)
            above_river = (m20_T > m120_T and m35_T > m168_T) if side > 0 else (m20_T < m120_T and m35_T < m168_T)
            below_river = (m20_T < m120_T or m35_T < m168_T) if side > 0 else (m20_T > m120_T or m35_T > m168_T)
            if pro_order and above_river and s120 >= -0.02:
                river_state = "all_aligned_with_river"
            elif con_order and below_river and s120 <= 0.02:
                river_state = "counter_river_headwind"
            dist_to_m120 = float(side * (prep_macro["C"][T_closed] - m120_T) / at_T)
    return {
        "river_state": river_state,
        "dist_to_m120": dist_to_m120,
        "macro_m20_slope5": macro_m20_slope5,
        "macro_sp20_35": macro_sp20_35,
        "is_surge": is_surge,
    }


def generate_d3_minimal_combo_signals(
    prep_macro: Dict[str, Any],
    prep_micro: Dict[str, Any],
    ds_macro: List[Dict[str, Any]],
    ds_micro: List[Dict[str, Any]],
    map_macro_to_micro: Optional[Dict[int, List[int]]] = None,
    macro_tf: Optional[str] = None,
    micro_tf: Optional[str] = None,
    *,
    tick_size: Optional[float] = None,
    symbol: Optional[str] = None,
    strict_min3_deep_fan: bool = True,
    use_minimal_3param_5ma: bool = True,
    use_minimal_m35_unlock: bool = True,
    disable_f2_chop: bool = False,
    exclude_counter_river: bool = False,
    small_min_stop_ticks: float = 0.0,
) -> Tuple[List[Dict[str, Any]], List[Tuple[int, int]]]:
    """Generate active mainline signals (`D3_Minimal_Combo + F2_anti_chop`) and `env_pool`."""
    if tick_size is None:
        if symbol is not None:
            tick_size = get_symbol_tick(symbol)
        else:
            raise ValueError("Either tick_size or symbol must be provided")
    tick_f = float(tick_size)

    resolved_macro_tf = macro_tf or infer_tf_label(ds_macro)
    resolved_micro_tf = micro_tf or infer_tf_label(ds_micro)
    micro_bar_minutes = TF_MINUTES.get(resolved_micro_tf, 60)
    micro_dur_sec = TF_SECONDS.get(resolved_micro_tf, 3600)
    macro_dur_sec = TF_SECONDS.get(resolved_macro_tf, 14400)

    if map_macro_to_micro is None:
        _, map_macro_to_micro, _ = build_macro_to_micro_map(
            ds_macro, ds_micro, resolved_macro_tf, micro_tf=resolved_micro_tf, enable_live_tail=False
        )

    ensure_long_mas(prep_macro, (120, 168, 300))
    ensure_long_mas(prep_micro, (120, 168, 300))

    use_macro_river = (resolved_macro_tf, resolved_micro_tf) in (("15m", "3m"), ("15m", "5m"))
    warmup = 175 if use_macro_river else 65

    n_macro = prep_macro["n"]
    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = (
        prep_micro["O"],
        prep_micro["H"],
        prep_micro["L"],
        prep_micro["C"],
    )
    valid_micro = prep_micro["valid"]

    trades: List[Dict[str, Any]] = []
    env_pool: List[Tuple[int, int]] = []
    last_micro_idx = -999
    sec = get_symbol_sector(symbol) if symbol else "Other"

    for T in range(warmup, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue
        if any(M_macro[p][T - 5] is None for p in (10, 20, 35, 60)):
            continue

        m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (
            M_macro[3][T],
            M_macro[5][T],
            M_macro[10][T],
            M_macro[20][T],
            M_macro[35][T],
            M_macro[60][T],
        )

        is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][T - 3])
        is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][T - 3])
        if not (is_short_env or is_long_env):
            continue
        side = -1 if is_short_env else +1

        slope_m20 = side * (m20_M - M_macro[20][T - 2]) / at_M
        prev_slope_m20 = side * (M_macro[20][T - 2] - M_macro[20][T - 4]) / at_M
        curvature_m20 = slope_m20 - prev_slope_m20
        fan_spread = abs(m20_M - m60_M) / at_M

        d5_recent = (
            side * (m20_M - M_macro[20][T - 5]) / at_M
            if T >= 10 and M_macro[20][T - 5] is not None
            else slope_m20
        )
        d5_prior = (
            side * (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M
            if T >= 10 and M_macro[20][T - 10] is not None
            else slope_m20
        )
        true_trend_accel = abs(d5_recent - d5_prior)

        std_m20_ok = (
            (slope_m20 > 0.05)
            and (curvature_m20 >= -0.15)
            and (fan_spread <= 3.5)
            and (true_trend_accel <= 1.2)
        )

        m35_carrier_ok = False
        if use_minimal_m35_unlock:
            slope_m35_5 = side * (m35_M - M_macro[35][T - 5]) / at_M
            spread_20_35_now = side * (m20_M - m35_M) / at_M
            if (
                (slope_m35_5 >= 0.25)
                and (spread_20_35_now >= 0.35)
                and (slope_m20 > -0.10)
                and (fan_spread <= 3.5)
                and (true_trend_accel <= 1.2)
            ):
                m35_carrier_ok = True

        is_m35_unlock_branch = (not std_m20_ok) and m35_carrier_ok

        if not (std_m20_ok or m35_carrier_ok):
            continue

        if use_macro_river:
            if not check_macro_river_120_168(M_macro, A_macro, T, side):
                continue
        elif not disable_f2_chop:
            slope_m60_5 = side * (m60_M - M_macro[60][T - 5]) / at_M
            std_f2_order = (m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)
            if (not std_f2_order) or slope_m60_5 < -0.05:
                continue
            if fan_spread < 0.45:
                continue

            cross_cnt = 0
            for k in range(max(1, T - 14), T + 1):
                d_curr = M_macro[10][k] - M_macro[20][k]
                d_prev = M_macro[10][k - 1] - M_macro[20][k - 1]
                if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                    cross_cnt += 1
            max_cross = 2 if (use_minimal_m35_unlock and is_m35_unlock_branch) else 1
            if cross_cnt > max_cross:
                continue

        bars_m_inside = map_macro_to_micro.get(T + 1, [])
        if not bars_m_inside:
            continue

        for idx_m in bars_m_inside:
            if valid_micro[idx_m] and idx_m >= 35 and A_micro[idx_m] is not None and A_micro[idx_m] > 0:
                if not any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                    env_pool.append((idx_m, side))

        parent_bar = ds_macro[T]
        parent_close = int(parent_bar.get("close_ts", int(parent_bar["time"]) + macro_dur_sec))
        parent_avail = int(parent_bar.get("available_ts", parent_close))

        for idx_m in bars_m_inside:
            if idx_m - last_micro_idx < 6:
                continue
            if not valid_micro[idx_m] or idx_m < 35:
                continue
            at_m = A_micro[idx_m]
            if at_m is None or at_m <= 0:
                continue
            if any(M_micro[p][idx_m] is None for p in (3, 5, 10, 20, 35)):
                continue

            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            bar_range = hm - lm
            if bar_range <= 0:
                continue

            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
            m3_m, m5_m, m10_m, m20_m, m35_m = (
                M_micro[3][idx_m],
                M_micro[5][idx_m],
                M_micro[10][idx_m],
                M_micro[20][idx_m],
                M_micro[35][idx_m],
            )

            if is_m35_unlock_branch:
                clear_macro_m20 = side * (cm - m20_M) >= -0.05 * at_M
                if not clear_macro_m20:
                    continue
                if use_minimal_m35_unlock:
                    macro_m10_turn = side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M
                    if macro_m10_turn < -0.03:
                        continue

            if not check_touch_ma_bounded(hm, lm, cm, m5_M, m10_M, m20_M, m35_M, at_M, side):
                continue

            if use_macro_river:
                hm_win = max(H_micro[idx_m - 2 : idx_m + 1])
                lm_win = min(L_micro[idx_m - 2 : idx_m + 1])
                if side == -1 and not (hm_win >= m10_m - 0.2 * at_m and hm_win <= m35_m + 0.2 * at_m):
                    continue
                if side == 1 and not (lm_win <= m10_m + 0.2 * at_m and lm_win >= m35_m - 0.2 * at_m):
                    continue

            dist_m20 = signed_dist_ma(cm, m20_m, at_m, side)
            dist_m10 = signed_dist_ma(cm, m10_m, at_m, side)
            is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
            if side == -1:
                std_sync_trig = (
                    is_converged
                    and check_true_turn_sync(M_micro, idx_m, side)
                    and (cm < om)
                    and (cm < m5_m)
                )
            else:
                std_sync_trig = (
                    is_converged
                    and check_true_turn_sync(M_micro, idx_m, side)
                    and (cm > om)
                    and (cm > m5_m)
                )

            s3_base_ok = (-0.3 <= dist_m20 <= 1.2) and (dist_m10 <= 1.0)
            trig_base = s3_base_ok and std_sync_trig

            trig_min3 = False
            if use_minimal_3param_5ma and not trig_base:
                trig_min3 = check_minimal_3param_5ma(
                    M_micro,
                    C_micro,
                    O_micro,
                    A_micro,
                    idx_m,
                    side,
                    strict_deep_fan=strict_min3_deep_fan,
                )

            if trig_base or trig_min3:
                branch_tag = (
                    "M35_Unlock"
                    if is_m35_unlock_branch
                    else ("Min3_5MA" if trig_min3 else "L0_Base")
                )
                entry_p = cm
                sl_p = (max(hm, prev_hm) + tick_f) if side == -1 else (min(lm, prev_lm) - tick_f)
                risk = max(abs(entry_p - sl_p), 0.5 * at_m)
                stop_ticks = risk / tick_f if tick_f > 0 else 999.0
                rv_info = compute_macro_river_state(prep_macro, T, side)

                m_bar = ds_micro[idx_m]
                entry_open = int(m_bar.get("open_ts", m_bar["time"]))
                entry_close = int(m_bar.get("close_ts", entry_open + micro_dur_sec))
                if not (parent_close <= entry_close and parent_avail <= entry_close):
                    raise AssertionError(
                        "ADV-01C-RT-01 violation at signal: parent (%d, %d) > micro_close %d"
                        % (parent_close, parent_avail, entry_close)
                    )

                sig_item: Dict[str, Any] = {
                    "side": side,
                    "entry_idx": idx_m,
                    "entry_ts": entry_open,
                    "entry_open_ts": entry_open,
                    "entry_close_ts": entry_close,
                    "bar_minutes": int(m_bar.get("bar_minutes", micro_bar_minutes)),
                    "entry_time": m_bar.get("source_time", ""),
                    "entry_p": entry_p,
                    "sl_p": sl_p,
                    "risk": risk,
                    "stop_ticks": round(stop_ticks, 2),
                    "tick_size": tick_f,
                    "pair": "%s->%s" % (resolved_macro_tf, resolved_micro_tf),
                    "macro_tf": resolved_macro_tf,
                    "micro_tf": resolved_micro_tf,
                    "branch": branch_tag,
                    "dist_m20": float(dist_m20),
                    "T_closed": T,
                    "parent_close_ts": parent_close,
                    "parent_available_ts": parent_avail,
                }
                sig_item.update(rv_info)
                if symbol:
                    sig_item["sym"] = symbol
                    sig_item["symbol"] = symbol
                    sig_item["sector"] = sec

                trades.append(sig_item)
                last_micro_idx = idx_m
                break

    if exclude_counter_river or small_min_stop_ticks > 0:
        filtered: List[Dict[str, Any]] = []
        for tr in trades:
            st_ticks = float(tr["risk"]) / tick_f if tick_f > 0 else 999.0
            if (
                small_min_stop_ticks > 0
                and resolved_micro_tf in ("30m", "15m", "10m", "5m")
                and st_ticks < small_min_stop_ticks - 1e-9
            ):
                continue
            if exclude_counter_river and tr.get("river_state") == "counter_river_headwind":
                continue
            filtered.append(tr)
        trades = filtered

    return trades, env_pool
