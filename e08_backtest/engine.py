"""Causal backtest engine for e08 (MA-K-SYN) on Tianqin market data.

Strictly implements `e08/e08_ma-k-synpack.json`:
- Zero lookahead: signal evaluated at close of completed bar `t`, filled at open of `t+1`.
- Exact Long/Short mirror (`s = +1` and `s = -1`): `O'=-O, C'=-C, H'=-L, L'=-H, M'=-M`.
- Supports Core, V1, V2, V3, 4 Baselines, 27-cell pre-registered grid, and gate diagnostics.
- Exit rules:
  1. `default_plus_ma3x5` (User requested): Default (-5% stop / +2% breakeven / >2% 50% profit giveback) + MA3 reverse cross MA5.
  2. `default_plus_ma3x5_combo_stop`: Adds e08's initial `combo_low/high` stop to `default_plus_ma3x5`.
  3. `default_only`: Pure AGENTS.md default exit (-5% stop / +2% breakeven / >2% 50% profit giveback).
  4. `ma3x5_plus_combo_stop`: e08 specification exit (`trail_MA3x5` + `combo_low/high` initial stop).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


@dataclass
class E08Params:
    # MA Environment params
    n_slope: int = 5
    slope_min: float = 0.10
    L: int = 60
    e_min: float = 1.0
    kappa: float = 0.50
    w_re: int = 3
    k_expand: float = 0.15
    w_s: int = 3
    S_min: int = 2
    k_touch: float = 0.25
    k_break: float = 0.25
    # K Trigger params
    body_share: float = 0.60
    b_min: int = 5
    b_max: int = 40
    h_max: float = 2.5
    small_body: float = 0.5
    q_small: float = 0.8
    base_body_mult: float = 2.0
    c_min: int = 2
    c_max: int = 8
    pause_body: float = 0.3
    pause_share: float = 0.25
    imp_n: int = 8
    imp_atr: float = 2.0
    pause_depth: float = 0.38
    resume_body: float = 1.5
    pull_max: int = 15
    reclaim_mult: float = 1.5
    # V1 params
    k_conv_s: float = 1.0
    n_conv_s: int = 8
    w_conv_s: int = 10  # int(1.25 * 8)
    # V3 params
    k_conv_f: float = 2.0
    n_conv_f: int = 15
    w_conv_f: int = 19  # round(1.25 * 15)
    slope_flat: float = 0.05
    S_min_v3: int = 3
    # Chase veto
    chase_veto_n: int = 3
    use_chase_veto: bool = True


def _is_gap(row: dict[str, Any]) -> bool:
    gv = row.get("gap_before")
    if gv is True or str(gv).lower() in ("true", "yes", "1"):
        return True
    try:
        return float(gv) > 0
    except (TypeError, ValueError):
        return False


def _is_valid(row: dict[str, Any]) -> bool:
    if not row.get("is_complete", True):
        return False
    if row.get("_load_quality_error") or row.get("source_conflict"):
        return False
    for k in ("open", "high", "low", "close"):
        v = row.get(k)
        if not isinstance(v, (int, float)) or not math.isfinite(v):
            return False
    return True


def prepare_series(bars: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute causal SMA{3,5,10,20,35,60} and ATR14, resetting on gaps/invalid rows."""
    n = len(bars)
    valid = [False] * n
    resets = [False] * n
    O = [0.0] * n
    H = [0.0] * n
    L_arr = [0.0] * n
    C = [0.0] * n
    times = [""] * n
    contig_run = [0] * n

    ma_periods = (3, 5, 10, 20, 35, 60)
    M: dict[int, list[float | None]] = {p: [None] * n for p in ma_periods}
    A: list[float | None] = [None] * n

    ma_windows: dict[int, list[float]] = {p: [] for p in ma_periods}
    ma_sums: dict[int, float] = {p: 0.0 for p in ma_periods}
    tr_window: list[float] = []
    prev_c: float | None = None
    run = 0

    for i, row in enumerate(bars):
        ok = _is_valid(row)
        gap = _is_gap(row)
        valid[i] = ok
        resets[i] = gap
        times[i] = str(row.get("source_time") or row.get("time") or "")
        if not ok or gap:
            for p in ma_periods:
                ma_windows[p].clear()
                ma_sums[p] = 0.0
            tr_window.clear()
            prev_c = None
            run = 0
            if not ok:
                continue
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        O[i], H[i], L_arr[i], C[i] = o, h, l, c
        run += 1
        contig_run[i] = run

        for p in ma_periods:
            w = ma_windows[p]
            w.append(c)
            ma_sums[p] += c
            if len(w) > p:
                ma_sums[p] -= w.pop(0)
            if len(w) == p:
                M[p][i] = ma_sums[p] / p

        tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
        tr_window.append(tr)
        if len(tr_window) > 14:
            tr_window.pop(0)
        if len(tr_window) == 14:
            A[i] = sum(tr_window) / 14.0
        prev_c = c

    return {
        "n": n,
        "valid": valid,
        "resets": resets,
        "contig_run": contig_run,
        "O": O,
        "H": H,
        "L": L_arr,
        "C": C,
        "M": M,
        "A": A,
        "times": times,
    }


def compute_side_signals(
    prep: dict[str, Any],
    s: int,
    params: E08Params,
) -> dict[str, Any]:
    """Evaluate all e08 predicates, variants, and baselines for direction `s` in {+1, -1}."""
    assert s in (1, -1)
    n = prep["n"]
    contig_run = prep["contig_run"]
    A = prep["A"]

    # Mirrored series: O'=-O, C'=-C, H'=-L, L'=-H, M'=-M when s=-1
    if s == 1:
        Op = prep["O"]
        Hp = prep["H"]
        Lp = prep["L"]
        Cp = prep["C"]
        Mp = prep["M"]
    else:
        Op = [-x for x in prep["O"]]
        Hp = [-x for x in prep["L"]]
        Lp = [-x for x in prep["H"]]
        Cp = [-x for x in prep["C"]]
        Mp = {p: ([-x if x is not None else None for x in arr]) for p, arr in prep["M"].items()}

    M5, M10, M20, M35, M60 = Mp[5], Mp[10], Mp[20], Mp[35], Mp[60]

    # Precompute per-bar state arrays
    W: list[float | None] = [None] * n
    E: list[float | None] = [None] * n
    e_vel: list[float | None] = [None] * n
    D_S: list[float | None] = [None] * n
    D_F: list[float | None] = [None] * n
    U: list[int | None] = [None] * n
    consec_bull: list[int] = [0] * n

    run_bull = 0
    for t in range(n):
        if contig_run[t] == 0:
            run_bull = 0
            continue
        if Cp[t] > Op[t]:
            run_bull += 1
        else:
            run_bull = 0
        consec_bull[t] = run_bull

        at = A[t]
        m5, m10, m20, m35, m60 = M5[t], M10[t], M20[t], M35[t], M60[t]
        if at is None or at <= 0 or m5 is None or m10 is None or m20 is None or m35 is None or m60 is None:
            continue
        wt = m5 - m20
        W[t] = wt
        E[t] = wt / at
        if t > 0 and W[t - 1] is not None and A[t - 1] is not None and A[t - 1] > 0:
            e_vel[t] = (wt - W[t - 1]) / A[t - 1]
        D_S[t] = (max(m5, m10, m20) - min(m5, m10, m20)) / at
        D_F[t] = (max(m5, m10, m20, m35, m60) - min(m5, m10, m20, m35, m60)) / at

        if t > 0 and all(Mp[p][t - 1] is not None for p in (5, 10, 20, 35, 60)):
            u_cnt = 0
            for p in (5, 10, 20, 35, 60):
                if Mp[p][t] - Mp[p][t - 1] > 0:
                    u_cnt += 1
            U[t] = u_cnt

    warmup_need = 60 + max(params.n_slope, params.L)

    # Output signal lists: dict[mode, list[dict]]
    signals: dict[str, list[dict[str, Any]]] = {
        "core_veto_on": [],
        "core_veto_off": [],
        "v1": [],
        "v2_d35": [],
        "v2_d60": [],
        "v3": [],
        "any_e08": [],
        "B_donchian": [],
        "B_ma_env_only": [],
        "B_k_trigger_only": [],
        "B_first_order_stack": [],
    }

    # Funnel counters
    funnel = {
        "eligible_bars": 0,
        "E1_backbone": 0,
        "E2_no_mid_cross": 0,
        "E3_prior_impulse": 0,
        "env_pass_E1_E3": 0,
        "env_watch": 0,
        "E4_collapse": 0,
        "E5_recoil": 0,
        "E6_multi_ma_sync": 0,
        "E7_anchor_hold": 0,
        "all_E1_E7": 0,
        "K_bull_and_body_share": 0,
        "T1a_pass": 0,
        "T1b_pass": 0,
        "T2_pass": 0,
        "any_K_trigger_given_E1_E3": 0,
        "core_raw_E1_E7_and_K": 0,
        "blocked_by_chase_veto": 0,
        "blocked_by_episode_latch": 0,
        "core_final_veto_on": 0,
        "core_final_veto_off": 0,
    }

    # Episode latches (track last latched tau_p or pinch start)
    latched_tau_p_veto_on: int | None = None
    latched_tau_p_veto_off: int | None = None
    latched_tau_p_v1: int | None = None
    latched_tau_p_v2_35: int | None = None
    latched_tau_p_v2_60: int | None = None
    latched_tau_p_env_only: int | None = None
    v3_latched: bool = False

    def eval_T1a(t: int, tau_m: int | None, require_tau_m: bool = True) -> bool:
        at = A[t]
        if at is None or at <= 0:
            return False
        # Find largest b in [b_min, b_max] with (max H' - min L' over [t-b, t-1]) / A_t <= h_max
        chosen_b: int | None = None
        for b in range(min(params.b_max, t), params.b_min - 1, -1):
            hi = max(Hp[t - b : t])
            lo = min(Lp[t - b : t])
            if (hi - lo) / at <= params.h_max:
                chosen_b = b
                break
        if chosen_b is None:
            return False
        b = chosen_b
        if require_tau_m and (tau_m is None or not (t - b <= tau_m <= t - 1)):
            return False
        hi = max(Hp[t - b : t])
        if not (Cp[t] > hi):
            return False
        bodies = [abs(Cp[i] - Op[i]) for i in range(t - b, t)]
        small_cnt = sum(1 for bd in bodies if bd <= params.small_body * at)
        if small_cnt < params.q_small * b:
            return False
        mean_body = sum(bodies) / b if b > 0 else 0.0
        body_t = abs(Cp[t] - Op[t])
        return body_t >= params.base_body_mult * mean_body

    def eval_T1b(t: int, tau_m: int | None, require_tau_m: bool = True) -> bool:
        at = A[t]
        if at is None or at <= 0:
            return False
        chosen_c: int | None = None
        for c in range(min(params.c_max, t - params.imp_n - 1), params.c_min - 1, -1):
            ok_bars = True
            for i in range(t - c, t):
                bd = abs(Cp[i] - Op[i])
                rg = Hp[i] - Lp[i]
                if not (bd <= params.pause_body * at or (rg > 0 and bd <= params.pause_share * rg)):
                    ok_bars = False
                    break
            if ok_bars:
                chosen_c = c
                break
        if chosen_c is None:
            return False
        c = chosen_c
        if require_tau_m and (tau_m is None or not (t - c <= tau_m <= t - 1)):
            return False
        imp_start = t - c - params.imp_n
        if imp_start < 0:
            return False
        I_val = Cp[t - c - 1] - min(Lp[imp_start : t - c])
        if I_val < params.imp_atr * at:
            return False
        pause_retr = Cp[t - c - 1] - min(Lp[t - c : t])
        if pause_retr > params.pause_depth * I_val:
            return False
        if not (Cp[t] > max(Hp[t - c : t])):
            return False
        body_t = abs(Cp[t] - Op[t])
        return body_t >= params.resume_body * at

    def eval_T2(t: int, tau_p: int) -> bool:
        if tau_p >= t - 1:
            return False
        # latest argmax of H' over [tau_p, t-1]
        tau_h = tau_p
        max_h = Hp[tau_p]
        for i in range(tau_p, t):
            if Hp[i] >= max_h:
                max_h = Hp[i]
                tau_h = i
        if t - 1 - tau_h > params.pull_max or tau_h >= t - 1:
            return False
        adverse_indices = [i for i in range(tau_h + 1, t) if Cp[i] < Op[i]]
        if not adverse_indices:
            return False
        a_idx = adverse_indices[-1]
        if not (Cp[t] > Hp[a_idx]):
            return False
        body_t = abs(Cp[t] - Op[t])
        mean_adv_body = sum(abs(Cp[i] - Op[i]) for i in adverse_indices) / len(adverse_indices)
        reclaim_ok = body_t >= params.reclaim_mult * mean_adv_body
        engulf_ok = (Op[t] <= Cp[a_idx]) and (Cp[t] >= Op[a_idx])
        return reclaim_ok or engulf_ok

    for t in range(n):
        if contig_run[t] < warmup_need:
            v3_latched = False
            continue
        at = A[t]
        if at is None or at <= 0 or E[t] is None or e_vel[t] is None or U[t] is None:
            continue
        # Ensure window [t-L, t] has valid E and M values
        if any(E[i] is None for i in range(t - params.L, t + 1)):
            continue
        if any(U[i] is None for i in range(t - params.w_s, t + 1)):
            continue

        funnel["eligible_bars"] += 1

        body_t = abs(Cp[t] - Op[t])
        range_t = Hp[t] - Lp[t]
        k_bar_qual = (Cp[t] > Op[t]) and (range_t > 0) and (body_t / range_t >= params.body_share)
        chase_blocked = consec_bull[t] >= params.chase_veto_n

        # --- Baselines that do not need tau_p ---
        # 1. B_donchian: Close beyond prior 20-bar high
        if Cp[t] > max(Hp[t - 20 : t]):
            signals["B_donchian"].append({"t": t, "s": s, "tag": "B_donchian"})

        # 4. B_first_order_stack: M5>M10>M20>M35>M60 and M5 just crossed M10
        if (
            M5[t] > M10[t] > M20[t] > M35[t] > M60[t]
            and M5[t - 1] is not None
            and M10[t - 1] is not None
            and M5[t - 1] <= M10[t - 1]
        ):
            signals["B_first_order_stack"].append({"t": t, "s": s, "tag": "B_first_order_stack"})

        # 3. B_k_trigger_only: price-only T1a, T1b, T2 with higher-low rule
        if k_bar_qual:
            # Direction rule: min L of last 20 bars >= min L of prior 20 bars
            hl_ok = min(Lp[t - 20 : t]) >= min(Lp[t - 40 : t - 20])
            if hl_ok:
                # tau_h = latest 60-bar high
                t1a_k = eval_T1a(t, None, require_tau_m=False)
                t1b_k = eval_T1b(t, None, require_tau_m=False)
                t2_k = eval_T2(t, t - 60)
                if t1a_k or t1b_k or t2_k:
                    signals["B_k_trigger_only"].append({"t": t, "s": s, "tag": "B_k_trigger_only"})

        # --- Compute Fan Phase variables ---
        # tau_p = latest argmax of E_i over i in [t-L, t-1]
        tau_p = t - params.L
        P_t = E[tau_p]
        for i in range(t - params.L, t):
            if E[i] >= P_t:
                P_t = E[i]
                tau_p = i

        # Slopes v_k_t
        v10 = (M10[t] - M10[t - params.n_slope]) / at
        v20 = (M20[t] - M20[t - params.n_slope]) / at
        v35 = (M35[t] - M35[t - params.n_slope]) / at
        v60 = (M60[t] - M60[t - params.n_slope]) / at

        # Sync S_t
        S_t = U[t] - min(U[i] for i in range(t - params.w_s, t))

        # Recoil R_t
        R_t = (W[t] - min(W[i] for i in range(t - params.w_re, t))) / A[t - 1]
        E5 = (e_vel[t] > 0) and (R_t >= params.k_expand)
        E6 = S_t >= params.S_min

        # E1, E2, E3
        E1 = (M20[t] > M35[t] > M60[t]) and (v35 >= params.slope_min) and (v60 >= params.slope_min)
        E2 = all(M20[i] >= M35[i] for i in range(tau_p + 1, t + 1))
        E3 = (P_t >= params.e_min) and (t - 1 > tau_p)

        if E1:
            funnel["E1_backbone"] += 1
        if E2:
            funnel["E2_no_mid_cross"] += 1
        if E3:
            funnel["E3_prior_impulse"] += 1

        env_pass = E1 and E2 and E3
        if env_pass:
            funnel["env_pass_E1_E3"] += 1
        else:
            dM10 = M10[t] - M10[t - 1]
            dM20 = M20[t] - M20[t - 1]
            if M10[t] > M20[t] and dM10 > 0 and dM20 > 0:
                funnel["env_watch"] += 1

        # Episode variables when t - 1 > tau_p
        E4 = False
        E7 = False
        tau_m: int | None = None
        phi_t: float | None = None
        j_star: int | None = None
        first_touch_bar: dict[int, int] = {}

        if t - 1 > tau_p and P_t > 0:
            tau_m = tau_p + 1
            min_e = E[tau_m]
            for i in range(tau_p + 1, t):
                if E[i] <= min_e:
                    min_e = E[i]
                    tau_m = i
            phi_t = min_e / P_t
            E4 = (phi_t <= params.kappa) and (tau_m - tau_p >= 2)

            # j_star: slowest k in {10,20,35,60} with L'_i <= M'_{k,i} + k_touch*A_i for some i in (tau_p, t-1]
            for k_ma in (10, 20, 35, 60):
                for i in range(tau_p + 1, t):
                    if Lp[i] <= Mp[k_ma][i] + params.k_touch * A[i]:
                        first_touch_bar[k_ma] = i
                        j_star = k_ma
                        break

            # E7 anchor hold: j_star in {none, 10, 20}
            if j_star in (None, 10, 20):
                a_ma = 20 if j_star is None else j_star
                start_check = (tau_p + 1) if j_star is None else first_touch_bar[a_ma]
                E7 = all(
                    Cp[i] >= Mp[a_ma][i] - params.k_break * A[i]
                    for i in range(start_check, t)
                )

        if E4:
            funnel["E4_collapse"] += 1
        if E5:
            funnel["E5_recoil"] += 1
        if E6:
            funnel["E6_multi_ma_sync"] += 1
        if E7:
            funnel["E7_anchor_hold"] += 1

        all_E1_E7 = E1 and E2 and E3 and E4 and E5 and E6 and E7
        if all_E1_E7:
            funnel["all_E1_E7"] += 1
            if latched_tau_p_env_only != tau_p:
                latched_tau_p_env_only = tau_p
                signals["B_ma_env_only"].append({"t": t, "s": s, "tag": "B_ma_env_only", "tau_p": tau_p})

        if k_bar_qual:
            funnel["K_bull_and_body_share"] += 1

        # Evaluate K triggers when k_bar_qual and tau_m exists
        t1a_ok = False
        t1b_ok = False
        t2_ok = False
        if k_bar_qual and tau_m is not None:
            t1a_ok = eval_T1a(t, tau_m, require_tau_m=True)
            t1b_ok = eval_T1b(t, tau_m, require_tau_m=True)
            t2_ok = eval_T2(t, tau_p)
            if t1a_ok:
                funnel["T1a_pass"] += 1
            if t1b_ok:
                funnel["T1b_pass"] += 1
            if t2_ok:
                funnel["T2_pass"] += 1
            if env_pass and (t1a_ok or t1b_ok or t2_ok):
                funnel["any_K_trigger_given_E1_E3"] += 1

        k_any = t1a_ok or t1b_ok or t2_ok
        k_type = "T1a" if t1a_ok else ("T1b" if t1b_ok else ("T2" if t2_ok else ""))

        # --- CORE STACK ---
        if all_E1_E7 and k_any:
            funnel["core_raw_E1_E7_and_K"] += 1
            # Veto off arm
            if latched_tau_p_veto_off != tau_p:
                latched_tau_p_veto_off = tau_p
                funnel["core_final_veto_off"] += 1
                signals["core_veto_off"].append({
                    "t": t, "s": s, "tag": f"core_{k_type}", "k_type": k_type,
                    "tau_p": tau_p, "j_star": j_star, "S_t": S_t, "phi_t": phi_t,
                })
            # Veto on arm
            if chase_blocked:
                funnel["blocked_by_chase_veto"] += 1
            elif latched_tau_p_veto_on == tau_p:
                funnel["blocked_by_episode_latch"] += 1
            else:
                latched_tau_p_veto_on = tau_p
                funnel["core_final_veto_on"] += 1
                sig_obj = {
                    "t": t, "s": s, "tag": f"core_{k_type}", "k_type": k_type,
                    "tau_p": tau_p, "j_star": j_star, "S_t": S_t, "phi_t": phi_t,
                }
                signals["core_veto_on"].append(sig_obj)
                signals["any_e08"].append(sig_obj)

        # --- V1: STEP_RECONV ---
        if all_E1_E7 and (t1a_ok or t1b_ok) and not (params.use_chase_veto and chase_blocked):
            pinch_cnt = sum(
                1 for i in range(max(0, t - params.w_conv_s), t)
                if D_S[i] is not None and D_S[i] <= params.k_conv_s
            )
            if pinch_cnt >= params.n_conv_s and M5[t] > M60[t] and M10[t] > M60[t] and M20[t] > M60[t]:
                if latched_tau_p_v1 != tau_p:
                    latched_tau_p_v1 = tau_p
                    sig_v1 = {"t": t, "s": s, "tag": f"V1_{k_type}", "k_type": k_type, "tau_p": tau_p, "j_star": j_star, "S_t": S_t}
                    signals["v1"].append(sig_v1)
                    if not any(x["t"] == t for x in signals["any_e08"]):
                        signals["any_e08"].append(sig_v1)

        # --- V2: ANCHOR_DEPTH ---
        if E3 and E4 and E5 and E6 and t2_ok and j_star is not None and not (params.use_chase_veto and chase_blocked):
            start_check = first_touch_bar[j_star]
            hold_ok = all(Cp[i] >= Mp[j_star][i] - params.k_break * A[i] for i in range(start_check, t))
            if hold_ok:
                backbone_ok = False
                if j_star == 10:
                    backbone_ok = (
                        M10[t] > M20[t] > M35[t] > M60[t]
                        and min(v10, v20, v35, v60) >= params.slope_min
                    )
                elif j_star == 20:
                    backbone_ok = (
                        M20[t] > M35[t] > M60[t]
                        and min(v20, v35, v60) >= params.slope_min
                        and all(M10[i] >= M20[i] for i in range(tau_p + 1, t))
                    )
                elif j_star == 35:
                    backbone_ok = (
                        M35[t] > M60[t]
                        and min(v35, v60) >= params.slope_min
                        and all(M20[i] >= M35[i] for i in range(tau_p + 1, t))
                    )
                elif j_star == 60:
                    backbone_ok = (v60 >= params.slope_min) and (Cp[t] > M60[t])

                if backbone_ok:
                    if j_star in (10, 20, 35) and latched_tau_p_v2_35 != tau_p:
                        latched_tau_p_v2_35 = tau_p
                        sig_v2 = {"t": t, "s": s, "tag": f"V2_d{j_star}_T2", "k_type": "T2", "tau_p": tau_p, "j_star": j_star, "S_t": S_t}
                        signals["v2_d35"].append(sig_v2)
                        if not any(x["t"] == t for x in signals["any_e08"]):
                            signals["any_e08"].append(sig_v2)
                    if j_star in (10, 20, 35, 60) and latched_tau_p_v2_60 != tau_p:
                        latched_tau_p_v2_60 = tau_p
                        signals["v2_d60"].append({"t": t, "s": s, "tag": f"V2_d{j_star}_T2", "k_type": "T2", "tau_p": tau_p, "j_star": j_star, "S_t": S_t})

        # --- V3: FIRST_UNFOLD ---
        pinch_f_cnt = sum(
            1 for i in range(max(0, t - params.w_conv_f), t)
            if D_F[i] is not None and D_F[i] <= params.k_conv_f
        )
        long_pinch = pinch_f_cnt >= params.n_conv_f
        if not long_pinch:
            v3_latched = False
        if (
            long_pinch
            and not v3_latched
            and v20 >= -params.slope_flat
            and v60 >= -params.slope_flat
            and max(E[i] for i in range(t - params.L, t)) < params.e_min
            and Cp[t] > max(M5[t], M10[t], M20[t], M35[t], M60[t])
            and E5
            and S_t >= params.S_min_v3
            and k_bar_qual
            and not (params.use_chase_veto and chase_blocked)
        ):
            # V3 modified T1a: bar t-1 is a pinch bar (D_F <= k_conv_f), min L of base >= min L of 20 bars before base
            if D_F[t - 1] is not None and D_F[t - 1] <= params.k_conv_f:
                chosen_b = None
                for b in range(min(params.b_max, t - 20), params.b_min - 1, -1):
                    if (max(Hp[t - b : t]) - min(Lp[t - b : t])) / at <= params.h_max:
                        chosen_b = b
                        break
                if chosen_b is not None:
                    b = chosen_b
                    bodies = [abs(Cp[i] - Op[i]) for i in range(t - b, t)]
                    small_cnt = sum(1 for bd in bodies if bd <= params.small_body * at)
                    if (
                        small_cnt >= params.q_small * b
                        and Cp[t] > max(Hp[t - b : t])
                        and body_t >= params.base_body_mult * (sum(bodies) / b)
                        and min(Lp[t - b : t]) >= min(Lp[t - b - 20 : t - b])
                    ):
                        v3_latched = True
                        sig_v3 = {"t": t, "s": s, "tag": "V3_T1a", "k_type": "T1a", "tau_p": tau_p, "j_star": None, "S_t": S_t}
                        signals["v3"].append(sig_v3)
                        if not any(x["t"] == t for x in signals["any_e08"]):
                            signals["any_e08"].append(sig_v3)

    return {"signals": signals, "funnel": funnel}


def simulate_trades(
    prep: dict[str, Any],
    long_signals: list[dict[str, Any]],
    short_signals: list[dict[str, Any]],
    exit_mode: str = "default_plus_ma3x5",
) -> dict[str, Any]:
    """Simulate trades causally (signal on close of t, enter on open of t+1).

    Signals during an open position are ignored (`one_signal_per_episode` / single position).
    """
    n = prep["n"]
    O, H, L, C = prep["O"], prep["H"], prep["L"], prep["C"]
    M3, M5 = prep["M"][3], prep["M"][5]
    A = prep["A"]
    times = prep["times"]
    valid = prep["valid"]

    # Merge signals sorted by bar index t
    by_bar: dict[int, list[dict[str, Any]]] = {}
    for sig in long_signals + short_signals:
        by_bar.setdefault(sig["t"], []).append(sig)

    trades: list[dict[str, Any]] = []
    i = 0
    while i < n - 1:
        if i not in by_bar or len(by_bar[i]) != 1:
            # If both long and short fire on the exact same bar (impossible under E1, but safe guard), skip
            i += 1
            continue
        sig = by_bar[i][0]
        t_sig = sig["t"]
        s = sig["s"]
        t_ent = t_sig + 1
        if not valid[t_ent] or O[t_ent] <= 0:
            i += 1
            continue

        entry_price = O[t_ent]
        atr_sig = A[t_sig] or (entry_price * 0.01)

        # Combo stop from e08: min L of bar t_sig and 2 bars before it (for long; max H for short)
        lo_win = max(0, t_sig - 2)
        if s == 1:
            combo_stop = min(L[lo_win : t_sig + 1])
        else:
            combo_stop = max(H[lo_win : t_sig + 1])

        # Default hard stop (-5%)
        pct_stop = entry_price * (1.0 - s * 0.05)

        max_fav_ret = 0.0
        max_adv_ret = 0.0
        exit_idx = n - 1
        exit_price = C[n - 1]
        exit_reason = "end_of_data"

        for j in range(t_ent, n):
            if not valid[j]:
                exit_idx = j - 1
                exit_price = C[max(t_ent, j - 1)]
                exit_reason = "invalid_or_gap"
                break

            # Favorable and adverse excursion on bar j
            fav_px = H[j] if s == 1 else L[j]
            adv_px = L[j] if s == 1 else H[j]
            cur_fav_ret = s * (fav_px - entry_price) / entry_price
            cur_adv_ret = s * (adv_px - entry_price) / entry_price

            # 1. Check active stops prior to updating peak from later in the bar (conservative: check stop first)
            # Determine active stop price entering bar j
            active_stop_px: float | None = None
            active_stop_reason = ""

            if exit_mode in ("default_plus_ma3x5", "default_plus_ma3x5_combo_stop", "default_only"):
                active_stop_px = pct_stop
                active_stop_reason = "stop_-5pct"
                if max_fav_ret >= 0.02:
                    # Breakeven (0%) and 50% profit retracement (0.5 * max_fav_ret)
                    trail_ret = max(0.0, 0.5 * max_fav_ret)
                    trail_px = entry_price * (1.0 + s * trail_ret)
                    if (s == 1 and trail_px > active_stop_px) or (s == -1 and trail_px < active_stop_px):
                        active_stop_px = trail_px
                        active_stop_reason = "profit_retrace_50pct" if trail_ret > 0 else "breakeven_2pct"

            if exit_mode in ("default_plus_ma3x5_combo_stop", "ma3x5_plus_combo_stop"):
                if active_stop_px is None:
                    active_stop_px = combo_stop
                    active_stop_reason = "combo_stop"
                else:
                    if (s == 1 and combo_stop > active_stop_px) or (s == -1 and combo_stop < active_stop_px):
                        active_stop_px = combo_stop
                        active_stop_reason = "combo_stop"

            # Check if intrabar price hit active_stop_px
            if active_stop_px is not None:
                hit_stop = (s == 1 and L[j] <= active_stop_px) or (s == -1 and H[j] >= active_stop_px)
                if hit_stop:
                    exit_idx = j
                    # If bar opened beyond stop, fill at open; otherwise fill at stop price
                    if (s == 1 and O[j] <= active_stop_px) or (s == -1 and O[j] >= active_stop_px):
                        exit_price = O[j]
                    else:
                        exit_price = active_stop_px
                    exit_reason = active_stop_reason
                    break

            # Update max excursion using bar j
            if cur_fav_ret > max_fav_ret:
                max_fav_ret = cur_fav_ret
            if cur_adv_ret < max_adv_ret:
                max_adv_ret = cur_adv_ret

            # Also check if within the same bar j, after reaching >=2% prior or earlier, close/low retraced 50%
            # (Already handled for subsequent bars; if we also check close-based retracement on bar j:)
            if exit_mode in ("default_plus_ma3x5", "default_plus_ma3x5_combo_stop", "default_only"):
                close_ret = s * (C[j] - entry_price) / entry_price
                if max_fav_ret >= 0.02 and close_ret <= 0.5 * max_fav_ret:
                    if j + 1 < n and valid[j + 1]:
                        exit_idx = j + 1
                        exit_price = O[j + 1]
                    else:
                        exit_idx = j
                        exit_price = C[j]
                    exit_reason = "profit_retrace_50pct"
                    break

            # 2. Check MA3 reverse cross MA5 at close of bar j -> fill at open of j+1
            if exit_mode in ("default_plus_ma3x5", "default_plus_ma3x5_combo_stop", "ma3x5_plus_combo_stop"):
                if M3[j] is not None and M5[j] is not None and M3[j - 1] is not None and M5[j - 1] is not None:
                    # Reverse cross: previously MA3 was on trend side (>= MA5 for long), now strictly below (< MA5)
                    prev_diff = s * (M3[j - 1] - M5[j - 1])
                    curr_diff = s * (M3[j] - M5[j])
                    if prev_diff >= 0 and curr_diff < 0:
                        if j + 1 < n and valid[j + 1]:
                            exit_idx = j + 1
                            exit_price = O[j + 1]
                        else:
                            exit_idx = j
                            exit_price = C[j]
                        exit_reason = "ma3_cross_ma5"
                        break

        ret_pct = s * (exit_price - entry_price) / entry_price
        ret_atr = s * (exit_price - entry_price) / atr_sig if atr_sig > 0 else 0.0
        trades.append({
            "sig_bar": t_sig,
            "entry_bar": t_ent,
            "exit_bar": exit_idx,
            "hold_bars": exit_idx - t_ent + 1,
            "sig_time": times[t_sig],
            "entry_time": times[t_ent],
            "exit_time": times[exit_idx],
            "direction": "LONG" if s == 1 else "SHORT",
            "s": s,
            "tag": sig.get("tag", ""),
            "k_type": sig.get("k_type", ""),
            "j_star": sig.get("j_star"),
            "S_t": sig.get("S_t"),
            "entry_price": round(entry_price, 2),
            "exit_price": round(exit_price, 2),
            "return_pct": ret_pct,
            "return_atr": ret_atr,
            "mfe_pct": max_fav_ret,
            "mae_pct": max_adv_ret,
            "exit_reason": exit_reason,
        })
        # Advance index to exit_idx so no overlapping positions are opened
        i = max(i + 1, exit_idx)

    return summarize_trades(trades)


def summarize_trades(trades: list[dict[str, Any]]) -> dict[str, Any]:
    cnt = len(trades)
    if cnt == 0:
        return {
            "count": 0,
            "long_count": 0,
            "short_count": 0,
            "win_rate": 0.0,
            "avg_ret_pct": 0.0,
            "sum_ret_pct": 0.0,
            "cum_ret_pct": 0.0,
            "avg_ret_atr": 0.0,
            "profit_factor": 0.0,
            "payoff_ratio": 0.0,
            "max_dd_pct": 0.0,
            "avg_hold_bars": 0.0,
            "exit_reasons": {},
            "trades": [],
        }

    wins = [t for t in trades if t["return_pct"] > 0]
    losses = [t for t in trades if t["return_pct"] <= 0]
    longs = [t for t in trades if t["s"] == 1]
    shorts = [t for t in trades if t["s"] == -1]

    win_rate = len(wins) / cnt
    avg_ret = sum(t["return_pct"] for t in trades) / cnt
    sum_ret = sum(t["return_pct"] for t in trades)
    avg_atr = sum(t["return_atr"] for t in trades) / cnt

    gross_win = sum(t["return_pct"] for t in wins)
    gross_loss = abs(sum(t["return_pct"] for t in losses))
    pf = (gross_win / gross_loss) if gross_loss > 1e-12 else (99.9 if gross_win > 0 else 0.0)

    avg_win = (gross_win / len(wins)) if wins else 0.0
    avg_loss = (gross_loss / len(losses)) if losses else 0.0
    payoff = (avg_win / avg_loss) if avg_loss > 1e-12 else (99.9 if avg_win > 0 else 0.0)

    # Equity curve & max drawdown (compounded and additive)
    eq = 1.0
    peak = 1.0
    max_dd = 0.0
    for t in trades:
        eq *= (1.0 + t["return_pct"])
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak
        if dd > max_dd:
            max_dd = dd

    reasons: dict[str, int] = {}
    for t in trades:
        r = t["exit_reason"]
        reasons[r] = reasons.get(r, 0) + 1

    return {
        "count": cnt,
        "long_count": len(longs),
        "short_count": len(shorts),
        "win_rate": win_rate,
        "avg_ret_pct": avg_ret,
        "sum_ret_pct": sum_ret,
        "cum_ret_pct": eq - 1.0,
        "avg_ret_atr": avg_atr,
        "profit_factor": pf,
        "payoff_ratio": payoff,
        "max_dd_pct": max_dd,
        "avg_hold_bars": sum(t["hold_bars"] for t in trades) / cnt,
        "exit_reasons": reasons,
        "trades": trades,
    }
