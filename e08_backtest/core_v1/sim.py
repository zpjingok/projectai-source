"""Exit trajectory simulator (`X2_stag48_unlim_runner` / `X2_dual_scale_ma20`), intrabar causal
stop/retrace execution, 1-tick & 2-tick cost deduction, and daily mark-to-market (MtM) delta tracking.

Strictly obeys CORE_V1_SPEC.md:
- Gap open stop (`sl_gap`): if bar open `om` crosses `active_sl`, exit immediately at `om` (never at `sl_p`).
- Normal stop (`sl_normal`): if bar high/low crosses `active_sl`, exit at `active_sl`.
- Same-bar scale-out + breakeven/trail arming + retrace (`sl_intrabar_retrace`): when a bar reaches
  `+2.0R` (or `+4.0R`) intra-bar, Leg 1 locks `+2.0R`, Leg 2 stop steps up to `+0.3R` (or `0.55 * MFE`),
  and if the same bar's post-peak adverse excursion (`post_peak_adv`) crosses `new_leg2_sl`, Leg 2 exits
  on that same bar with `exit_reason = 'sl_intrabar_retrace'` at `new_leg2_sl`.
- Supports `no_stop=True` for Self-Check A (long + short at the same bar without stop loss sum to 0).
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from .timeline import TF_SECONDS, infer_tf_label


def simulate_exit_x2(
    tr: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]] | None = None,
    *,
    hold_bars_max: int = 48,
    exit_mode: str = "X2_stag48_unlim_runner",
    intrabar_mode: str = "causal_ohlc",
    no_stop: bool = False,
) -> dict[str, Any]:
    """Simulate exit trajectory for a single trade signal `tr`.

    Supported `exit_mode` values:
      - `"X2_stag48_unlim_runner"` (default active mainline): +2R half scale-out, +0.3R breakeven (+4R -> 0.55*MFE),
        >=3R MA20 cross exit, 48-bar timeout ONLY if +2R was never reached (`stagnant_no2r_48`), unlimited runner
        after +2R is reached.
      - `"X2_dual_scale_ma20"`: same as X2 but capped at `hold_bars_max` for both legs.
      - `"X2_unlim_9999"`: capped at 9999 bars without stagnant timeout.
    When `no_stop=True` (used for Self-Check A symmetry test), all stop-loss, scale-out, and MA exits are
    disabled so the trade holds to `min(entry_idx + hold_bars_max, n_micro - 1)` and exits at `cm`.
    """
    if ds_micro is None:
        ds_micro = prep_micro.get("_bars")

    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m = prep_micro["M"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]
    times_m = prep_micro.get("times")

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    risk = float(tr["risk"])
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)

    is_unlim_runner_mode = (not no_stop) and exit_mode in (
        "X2_unlim_9999",
        "X2_stag48_unlim_runner",
        "X2_stag36_unlim_runner",
        "X2_post48_ma10",
    )
    effective_max_bars = 9999 if is_unlim_runner_mode else hold_bars_max
    end_idx = min(entry_idx + effective_max_bars, n_micro - 1)

    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0

    leg1_closed = False
    leg1_exit_p = entry_p
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    micro_tf = tr.get("micro_tf") or (infer_tf_label(ds_micro) if ds_micro else "60m")
    tf_sec = TF_SECONDS.get(micro_tf, 3600)

    eod_cum_r: dict[str, float] = {}
    if ds_micro is not None and 0 <= entry_idx < len(ds_micro):
        entry_day = dt.datetime.fromtimestamp(
            int(ds_micro[entry_idx]["time"]) + tf_sec, tz=dt.timezone.utc
        ).strftime("%Y-%m-%d")
        eod_cum_r[entry_day] = 0.0

    start_bar_idx = int(tr.get("sim_start_idx", entry_idx + 1))

    for cur_i in range(start_bar_idx, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]

        if no_stop:
            fav = (entry_p - lm) if side == -1 else (hm - entry_p)
            if fav > best_fav:
                best_fav = fav
            final_exit_p = cm
            final_exit_idx = cur_i
            leg1_exit_p = cm
            continue

        day_str = (
            dt.datetime.fromtimestamp(int(ds_micro[cur_i]["time"]) + tf_sec, tz=dt.timezone.utc).strftime("%Y-%m-%d")
            if ds_micro is not None
            else ""
        )
        active_sl = leg2_sl_p if leg1_closed else sl_p

        # 1. Gap open beyond active stop -> fill at open price om
        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p = om
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
            exit_reason = "sl_gap"
            break

        # 2. Intrabar normal stop hit -> fill at active_sl
        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p = active_sl
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
            exit_reason = "sl_normal"
            break

        # 3. Update maximum favorable excursion (MFE)
        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav

        brk_ma20 = (
            (cm > M_m[20][cur_i] and M_m[5][cur_i] > M_m[20][cur_i])
            if side == -1
            else (cm < M_m[20][cur_i] and M_m[5][cur_i] < M_m[20][cur_i])
        )

        # 4. Leg 1: hit +2.0R intra-bar -> limit half scale-out at +2.0R
        if not leg1_closed and best_fav >= 2.0 * risk:
            leg1_closed = True
            leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)

        bars_held = cur_i - entry_idx

        # 5. Leg 2 active profit-taking on MA20 cross after >= +3.0R MFE
        if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
            final_exit_p = cm
            final_exit_idx = cur_i
            exit_reason = "leg2_ma20_cross"
            break

        # 6. Trailing stop step-up (+2R -> +0.3R breakeven; +4R -> 0.55 * MFE)
        new_leg2_sl = leg2_sl_p
        if best_fav >= 4.0 * risk:
            t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
            new_leg2_sl = min(new_leg2_sl, t2) if side == -1 else max(new_leg2_sl, t2)
        elif best_fav >= 2.0 * risk:
            b2 = (entry_p - 0.3 * risk) if side == -1 else (entry_p + 0.3 * risk)
            new_leg2_sl = min(new_leg2_sl, b2) if side == -1 else max(new_leg2_sl, b2)

        if leg1_closed and new_leg2_sl != leg2_sl_p:
            if breakeven_idx is None:
                if (side == -1 and new_leg2_sl <= entry_p) or (side == 1 and new_leg2_sl >= entry_p):
                    breakeven_idx = cur_i

            if intrabar_mode == "worst_hl":
                if (side == -1 and hm >= new_leg2_sl) or (side == 1 and lm <= new_leg2_sl):
                    final_exit_p = new_leg2_sl
                    final_exit_idx = cur_i
                    exit_reason = "sl_intrabar_retrace"
                    break
            else:
                post_peak_adv = (hm if cm > om else cm) if side == -1 else (lm if cm < om else cm)
                if (side == -1 and post_peak_adv >= new_leg2_sl) or (side == 1 and post_peak_adv <= new_leg2_sl):
                    final_exit_p = new_leg2_sl
                    final_exit_idx = cur_i
                    exit_reason = "sl_intrabar_retrace"
                    break

        leg2_sl_p = new_leg2_sl
        final_exit_p = cm
        final_exit_idx = cur_i
        if not leg1_closed:
            leg1_exit_p = cm

        # 7. Stagnant 48-bar timeout if +2.0R was never reached
        if exit_mode in ("X2_stag48_unlim_runner", "X2_post48_ma10") and (not leg1_closed) and bars_held >= hold_bars_max:
            exit_reason = f"stagnant_no2r_{hold_bars_max}"
            break
        if exit_mode == "X2_stag36_unlim_runner" and (not leg1_closed) and bars_held >= 36:
            exit_reason = "stagnant_no2r_36"
            break

        if day_str:
            if leg1_closed:
                r1_d = ((entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)) / risk
                r2_d = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
                eod_cum_r[day_str] = 0.5 * r1_d + 0.5 * r2_d
            else:
                eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk

    pnl1 = (entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)
    pnl2 = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
    pnl = 0.5 * pnl1 + 0.5 * pnl2
    raw_ret_r = pnl / risk
    mfe_ratio = (pnl / best_fav) if best_fav >= 2.0 * risk else None

    entry_open_ts = int(tr.get("entry_ts", ds_micro[entry_idx]["time"] if ds_micro else (times_m[entry_idx] if times_m else 0)))
    exit_open_ts = int(ds_micro[final_exit_idx]["time"] if ds_micro is not None else (times_m[final_exit_idx] if times_m else 0))
    exit_time = ds_micro[final_exit_idx].get("source_time", "") if ds_micro is not None else ""
    be_open_ts = (
        int(ds_micro[breakeven_idx]["time"] if ds_micro is not None else (times_m[breakeven_idx] if times_m else 0))
        if breakeven_idx is not None
        else None
    )

    entry_close_ts = entry_open_ts + tf_sec
    exit_close_ts = exit_open_ts + tf_sec
    breakeven_close_ts = (be_open_ts + tf_sec) if be_open_ts is not None else None

    tick_size = float(tr.get("tick_size") or 0.0)
    if tick_size <= 0:
        stop_ticks = float(tr.get("stop_ticks") or 999.0)
        cost_1t_r = 1.0 / max(stop_ticks, 1.0)
        net_1tick_r = raw_ret_r - cost_1t_r
        net_2tick_r = raw_ret_r - 2.0 * cost_1t_r
    else:
        stop_ticks = max(risk / tick_size, 1.0)
        cost_1t_r = 1.0 / stop_ticks
        net_1tick_r = (pnl - 1.0 * tick_size) / risk
        net_2tick_r = (pnl - 2.0 * tick_size) / risk

    daily_net2t_delta: dict[str, float] = {}
    if ds_micro is not None and 0 <= final_exit_idx < len(ds_micro):
        exit_day = dt.datetime.fromtimestamp(exit_open_ts + tf_sec, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        eod_cum_r[exit_day] = raw_ret_r
        sorted_days = sorted(eod_cum_r.keys())
        prev_val = 0.0
        for idx_d, d_str in enumerate(sorted_days):
            cur_val = eod_cum_r[d_str]
            dn2 = cur_val - prev_val
            if idx_d == 0:
                dn2 -= cost_1t_r
            if idx_d == len(sorted_days) - 1:
                dn2 -= cost_1t_r
            daily_net2t_delta[d_str] = round(dn2, 6)
            prev_val = cur_val

    return {
        **tr,
        "side": side,
        "entry_idx": entry_idx,
        "entry_ts": entry_open_ts,
        "entry_time": tr.get("entry_time", ""),
        "entry_p": entry_p,
        "exit_idx": final_exit_idx,
        "exit_ts": exit_open_ts,
        "exit_time": exit_time,
        "exit_p": final_exit_p,
        "leg1_exit_p": leg1_exit_p,
        "entry_close_ts": entry_close_ts,
        "exit_close_ts": exit_close_ts,
        "breakeven_idx": breakeven_idx,
        "breakeven_ts": be_open_ts,
        "breakeven_close_ts": breakeven_close_ts,
        "pnl": pnl,
        "risk": risk,
        "ret_r": raw_ret_r,
        "ret_r_rounded4": round(raw_ret_r, 4),
        "net_1tick_r": net_1tick_r,
        "net_2tick_r": net_2tick_r,
        "stop_ticks": round(stop_ticks, 2),
        "cost_1t_r": round(cost_1t_r, 4),
        "best_fav_r": best_fav / risk,
        "mfe_ratio": mfe_ratio,
        "captured_mfe_ratio": mfe_ratio,
        "exit_reason": exit_reason,
        "pair": tr.get("pair", ""),
        "branch": tr.get("branch", ""),
        "leg1_closed": leg1_closed,
        "daily_net2t_delta": daily_net2t_delta,
    }
