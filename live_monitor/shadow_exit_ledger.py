"""Shadow Paper Ledgers for Exit Candidates X-CH3 (Primary) and X-M20 (D-19).

Tracks X-CH3 and X-M20 alongside active baseline X-0 from forward_freeze_date (2026-11-09)
using their exact Run 60 parameters on core_v1.0.0, without modifying live_monitor/config.json
or the active X-0 ledger in live_monitor/state/positions.json.
Each shadow ledger accumulates forward closed trades toward the 100-trade evaluation target.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for p in (HERE, PROJECT_ROOT, PROJECT_ROOT / "research-ui"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter
from e08_backtest import core_v1 as core
from paper_ledger import _atomic_write_json
from signal_detector import normalize_completed_bars

BJ = dt.timezone(dt.timedelta(hours=8))
FORWARD_FREEZE_DATE = "2026-11-09"
# Note: data_adapter stores Beijing wall-clock times as UTC epoch seconds
FORWARD_FREEZE_TS = int(dt.datetime(2026, 11, 9, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
# Pin forward scan start at 2026-11-02 (7 days before 2026-11-09 freeze) so 11-09 trades never drop out of the scan window
PINNED_SCAN_START_TS = FORWARD_FREEZE_TS - 7 * 86400
TARGET_CLOSED_TRADES = 100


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


def _sync_exit_forward_archive(
    state_dir: Path,
    accepted_by_scheme: dict[str, list[dict[str, Any]]],
    min_scanned_ts_by_slot: dict[tuple[str, str], int],
    max_bar_close_ts: int,
) -> None:
    """Persist forward exit-ledger trades (>= 2026-11-09) in an append-only archive, freezing CLOSED trades and restoring any trade lost to left-shift/warmup truncation."""
    arch_path = state_dir / "shadow_exit_forward_archive.json"
    arch: dict[str, Any] = {"schema": "e08_shadow_exit_forward_archive/v1", "schemes": {}}
    if arch_path.is_file():
        try:
            loaded = json.loads(arch_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                arch["schemes"] = dict(loaded.get("schemes") or {})
        except Exception:
            pass

    schemes_arch = arch.setdefault("schemes", {})
    for code, tr_list in accepted_by_scheme.items():
        s_arch: dict[str, dict[str, Any]] = dict(schemes_arch.get(code) or {})
        by_id: dict[str, dict[str, Any]] = {str(t["signal_id"]): t for t in tr_list}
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
        schemes_arch[code] = new_arch

    arch["updated_at"] = dt.datetime.now(BJ).isoformat(timespec="seconds")
    _atomic_write_json(arch_path, arch)


def _finalize_shadow_trade(
    tr: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    tf_sec: int,
    final_exit_idx: int,
    final_exit_p: float,
    leg1_closed: bool,
    leg1_exit_p: float,
    use_half_scale: bool,
    breakeven_idx: int | None,
    best_fav: float,
    exit_reason: str,
    still_open: bool,
    *,
    strict_close_ts: Sequence[int] | None = None,
) -> dict[str, Any]:
    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    risk = float(tr["risk"])

    if use_half_scale:
        r1 = ((entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)) / risk
        r2 = ((entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)) / risk
        total_r = 0.5 * r1 + 0.5 * r2
        pnl = total_r * risk
    else:
        total_r = ((entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)) / risk
        pnl = total_r * risk

    tick_size = float(tr.get("tick_size", 1.0))
    stop_ticks = max(risk / tick_size, 1.0)
    cost_1t_r = 1.0 / stop_ticks
    cost_2t_r = 2.0 / stop_ticks
    net_1t_r = total_r - cost_1t_r
    net_2t_r = total_r - cost_2t_r

    entry_open_ts = int(ds_micro[entry_idx]["time"])
    exit_open_ts = int(ds_micro[final_exit_idx]["time"])
    if strict_close_ts is not None:
        entry_close_ts = int(strict_close_ts[entry_idx])
        exit_close_ts = int(strict_close_ts[final_exit_idx])
        breakeven_close_ts = int(strict_close_ts[breakeven_idx]) if breakeven_idx is not None else None
    else:
        entry_close_ts = entry_open_ts + tf_sec
        exit_close_ts = exit_open_ts + tf_sec
        breakeven_close_ts = (int(ds_micro[breakeven_idx]["time"]) + tf_sec) if breakeven_idx is not None else None

    return {
        "signal_id": tr.get("signal_id", f"{tr.get('sym')}_{tr.get('pair')}_{entry_open_ts}_{side}"),
        "symbol": tr.get("sym"),
        "name": tr.get("name", tr.get("sym")),
        "pair": tr.get("pair"),
        "macro_tf": tr.get("macro_tf"),
        "micro_tf": tr.get("micro_tf"),
        "side": side,
        "direction": "long" if side == 1 else "short",
        "entry_idx": entry_idx,
        "exit_idx": final_exit_idx,
        "bars_held": final_exit_idx - entry_idx,
        "signal_time": entry_open_ts,
        "signal_source_time": ds_micro[entry_idx].get("source_time", ""),
        "entry_close_ts": entry_close_ts,
        "exit_time": exit_open_ts,
        "exit_source_time": ds_micro[final_exit_idx].get("source_time", ""),
        "exit_close_ts": exit_close_ts,
        "breakeven_idx": breakeven_idx,
        "breakeven_close_ts": breakeven_close_ts,
        "entry_price": round(entry_p, 4),
        "exit_price": round(final_exit_p, 4),
        "risk": round(risk, 4),
        "stop_ticks": round(stop_ticks, 2),
        "pnl": round(pnl, 4),
        "ret_r": round(total_r, 4),
        "net_1t_r": round(net_1t_r, 4),
        "net_2t_r": round(net_2t_r, 4),
        "best_fav_r": round(best_fav / risk, 4),
        "exit_reason": "open_live_tail" if still_open else exit_reason,
        "still_open": still_open,
        "status": "OPEN" if still_open else "CLOSED",
    }


def simulate_shadow_exit(
    tr: dict[str, Any],
    scheme_code: str,
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    prep_macro: dict[str, Any],
    micro_to_closed_macro: list[int],
    enable_live_tail: bool = True,
) -> dict[str, Any]:
    """Simulate X-0, X-CH3, X-CH3_StepBE, X-CH3_Wait3R, X-M20, or zero-param X-ContFail_D6 causally."""
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m, A_m = prep_micro["M"], prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    risk = float(tr["risk"])
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)
    micro_tf = str(tr.get("micro_tf") or core.infer_tf_label(ds_micro))
    tf_sec = core.TF_SECONDS.get(micro_tf, 3600)
    tick_size = float(tr.get("tick_size", 1.0))

    if scheme_code == "X-ContFail_D6":
        end_idx = min(entry_idx + 9999, n_micro - 1)
        core_alive = True
        core_sl = init_sl_p
        core_best_fav = 0.0
        breakeven_idx: int | None = None

        swing_alive = True
        swing_entry_p = entry_p
        swing_sl = init_sl_p
        swing_pending_exit = False
        swing_pending_entry = False
        pending_swing_sl = init_sl_p

        phase = 0
        seen_profitable_close = False
        h1_p = entry_p
        l1_p = entry_p
        w2_peak = entry_p
        rolls_done = 0
        realized_swing_r = 0.0
        final_exit_p = entry_p
        final_exit_idx = entry_idx
        exit_reason = "time"
        exited = False

        start_bar_idx = int(tr.get("sim_start_idx", entry_idx + 1))
        for cur_i in range(start_bar_idx, end_idx + 1):
            if not valid_m[cur_i]:
                continue
            om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
            at_cur = A_m[cur_i]

            if swing_pending_exit and swing_alive:
                realized_swing_r += 0.5 * (side * (om - swing_entry_p) / risk)
                swing_alive = False
                swing_pending_exit = False

            if swing_pending_entry and (not swing_alive) and core_alive:
                swing_pending_entry = False
                if (side == 1 and om > core_sl) or (side == -1 and om < core_sl):
                    swing_alive = True
                    swing_entry_p = om
                    if side == 1:
                        swing_sl = min(om - 2.0 * tick_size, max(pending_swing_sl, om - risk, core_sl))
                    else:
                        swing_sl = max(om + 2.0 * tick_size, min(pending_swing_sl, om + risk, core_sl))
                    rolls_done += 1
                    phase = 0
                    h1_p = max(h1_p, om) if side == 1 else min(h1_p, om)

            if swing_alive:
                if (side == 1 and om <= swing_sl) or (side == -1 and om >= swing_sl):
                    realized_swing_r += 0.5 * (side * (om - swing_entry_p) / risk)
                    swing_alive = False
                elif (side == 1 and lm <= swing_sl) or (side == -1 and hm >= swing_sl):
                    realized_swing_r += 0.5 * (side * (swing_sl - swing_entry_p) / risk)
                    swing_alive = False

            if (side == 1 and om <= core_sl) or (side == -1 and om >= core_sl):
                final_exit_p, final_exit_idx, exit_reason, exited = om, cur_i, "sl_gap", True
                core_alive = False
            elif (side == 1 and lm <= core_sl) or (side == -1 and hm >= core_sl):
                final_exit_p, final_exit_idx, exit_reason, exited = core_sl, cur_i, "sl_normal", True
                core_alive = False
            else:
                fav = (entry_p - lm) if side == -1 else (hm - entry_p)
                if fav > core_best_fav:
                    core_best_fav = fav
                final_exit_p, final_exit_idx = cm, cur_i

            if not core_alive:
                if swing_alive:
                    realized_swing_r += 0.5 * (side * (final_exit_p - swing_entry_p) / risk)
                    swing_alive = False
                break

            bars_held = cur_i - entry_idx
            if core_best_fav < 2.0 * risk and bars_held >= 48:
                final_exit_p, final_exit_idx, exit_reason, exited = cm, cur_i, "stagnant_no2r_48", True
                if swing_alive:
                    realized_swing_r += 0.5 * (side * (cm - swing_entry_p) / risk)
                    swing_alive = False
                core_alive = False
                break

            if core_best_fav >= 2.0 * risk:
                be_offset = max(0.15 * risk, 2.0 * tick_size)
                cand_be = (entry_p - be_offset) if side == -1 else (entry_p + be_offset)
                core_sl = min(core_sl, cand_be) if side == -1 else max(core_sl, cand_be)
                if breakeven_idx is None and ((side == -1 and core_sl <= entry_p) or (side == 1 and core_sl >= entry_p)):
                    breakeven_idx = cur_i
            elif core_best_fav >= 1.4 * risk:
                cand_half = (entry_p + 0.35 * risk) if side == -1 else (entry_p - 0.35 * risk)
                core_sl = min(core_sl, cand_half) if side == -1 else max(core_sl, cand_half)

            if core_best_fav >= 3.0 * risk and at_cur is not None and at_cur > 0:
                best_p = (entry_p - core_best_fav) if side == -1 else (entry_p + core_best_fav)
                cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
                new_sl = min(core_sl, cand_sl) if side == -1 else max(core_sl, cand_sl)
                if new_sl != core_sl:
                    if breakeven_idx is None and ((side == -1 and new_sl <= entry_p) or (side == 1 and new_sl >= entry_p)):
                        breakeven_idx = cur_i
                    core_sl = new_sl

            if cur_i >= end_idx:
                break

            m3_i, m5_i = M_m[3][cur_i], M_m[5][cur_i]
            if m3_i is None or m5_i is None or M_m[5][cur_i - 1] is None:
                continue
            if side * (cm - entry_p) > 2.0 * tick_size:
                seen_profitable_close = True

            if swing_alive:
                if phase == 0:
                    if (side == 1 and hm > h1_p) or (side == -1 and lm < h1_p):
                        h1_p = hm if side == 1 else lm
                    if seen_profitable_close and (side * (cm - m5_i) < 0.0) and (side * (h1_p - entry_p) > 0.0):
                        phase = 1
                        l1_p = lm if side == 1 else hm
                elif phase == 1:
                    if (side == 1 and lm < l1_p) or (side == -1 and hm > l1_p):
                        l1_p = lm if side == 1 else hm
                    if side * (cm - m5_i) > 0.0:
                        if side * (cm - h1_p) > 0.0:
                            h1_p = hm if side == 1 else lm
                            phase = 0
                        else:
                            phase = 2
                            w2_peak = hm if side == 1 else lm
                else:
                    if (side == 1 and hm > w2_peak) or (side == -1 and lm < w2_peak):
                        w2_peak = hm if side == 1 else lm
                    if side * (cm - h1_p) > 0.0:
                        h1_p = w2_peak
                        phase = 0
                    elif (side * (cm - m5_i) < 0.0 and side * (m3_i - m5_i) < 0.0) or (side == 1 and lm < l1_p) or (side == -1 and hm > l1_p):
                        swing_pending_exit = True
                        cand_be = (entry_p - 2.0 * tick_size) if side == -1 else (entry_p + 2.0 * tick_size)
                        core_sl = min(core_sl, cand_be) if side == -1 else max(core_sl, cand_be)
                        if breakeven_idx is None:
                            breakeven_idx = cur_i
            else:
                if (not swing_pending_exit) and rolls_done < 2 and cur_i < end_idx - 1:
                    if side * (cm - h1_p) > 0.0 and side * (cm - m5_i) > 0.0 and side * (m5_i - M_m[5][cur_i - 1]) > 0.0:
                        lo_s = max(entry_idx, cur_i - 2)
                        pending_swing_sl = (min(L_m[lo_s : cur_i + 1]) - tick_size) if side == 1 else (max(H_m[lo_s : cur_i + 1]) + tick_size)
                        swing_pending_entry = True

            if swing_alive and rolls_done == 0:
                swing_sl = min(swing_sl, core_sl) if side == -1 else max(swing_sl, core_sl)

        still_open = bool(enable_live_tail and (not exited) and final_exit_idx == (n_micro - 1))
        total_swing_r = realized_swing_r + (0.5 * (side * (final_exit_p - swing_entry_p) / risk) if swing_alive else 0.0)
        total_r = 0.5 * (side * (final_exit_p - entry_p) / risk) + total_swing_r
        cost_mult = 1.0 + 0.5 * rolls_done
        out = _finalize_shadow_trade(
            tr=tr, ds_micro=ds_micro, tf_sec=tf_sec,
            final_exit_idx=final_exit_idx, final_exit_p=final_exit_p,
            leg1_closed=False, leg1_exit_p=final_exit_p, use_half_scale=False,
            breakeven_idx=breakeven_idx, best_fav=core_best_fav,
            exit_reason=f"{exit_reason}(r={rolls_done})", still_open=still_open,
        )
        stop_ticks = max(risk / tick_size, 1.0)
        out["pnl"] = round(total_r * risk, 4)
        out["ret_r"] = round(total_r, 4)
        out["net_1t_r"] = round(total_r - cost_mult * (1.0 / stop_ticks), 4)
        out["net_2t_r"] = round(total_r - cost_mult * (2.0 / stop_ticks), 4)
        out["rolls_done"] = rolls_done
        return out

    atr_eff_arr = tr.get("_atr_eff") if scheme_code == "X-CH3_Wait3R" else None
    atr_entry_fallback = 1.0
    if atr_eff_arr is not None and entry_idx < len(atr_eff_arr):
        av0 = float(atr_eff_arr[entry_idx])
        if math.isfinite(av0) and av0 > 0.0:
            atr_entry_fallback = av0

    sl_p = float(tr["sl_p"]) if (scheme_code == "X-CH3_Wait3R" and tr.get("sl_p") is not None) else init_sl_p
    leg2_sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0
    leg1_closed = False
    leg1_exit_p = entry_p
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"
    exited = False

    end_idx = min(entry_idx + 9999, n_micro - 1)
    use_half_scale = scheme_code == "X-0"

    start_bar_idx = int(tr.get("sim_start_idx", entry_idx + 1))
    for cur_i in range(start_bar_idx, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        active_sl = leg2_sl_p if (use_half_scale and leg1_closed) else sl_p

        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p = om
            final_exit_idx = cur_i
            if use_half_scale and not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
            exit_reason = "sl_gap"
            exited = True
            break

        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p = active_sl
            final_exit_idx = cur_i
            if use_half_scale and not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
            exit_reason = "sl_normal"
            exited = True
            break

        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav

        bars_held = cur_i - entry_idx

        if scheme_code == "X-0":
            brk_ma20 = (
                (cm > M_m[20][cur_i] and M_m[5][cur_i] > M_m[20][cur_i])
                if side == -1
                else (cm < M_m[20][cur_i] and M_m[5][cur_i] < M_m[20][cur_i])
            )
            if not leg1_closed and best_fav >= 2.0 * risk:
                leg1_closed = True
                leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)

            if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_ma20_cross"
                exited = True
                break

            new_leg2_sl = leg2_sl_p
            if best_fav >= 4.0 * risk:
                t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
                new_leg2_sl = min(new_leg2_sl, t2) if side == -1 else max(new_leg2_sl, t2)
            elif best_fav >= 2.0 * risk:
                b2 = (entry_p - 0.3 * risk) if side == -1 else (entry_p + 0.3 * risk)
                new_leg2_sl = min(new_leg2_sl, b2) if side == -1 else max(new_leg2_sl, b2)

            if leg1_closed and new_leg2_sl != leg2_sl_p:
                if breakeven_idx is None and ((side == -1 and new_leg2_sl <= entry_p) or (side == 1 and new_leg2_sl >= entry_p)):
                    breakeven_idx = cur_i
                post_peak_adv = (hm if cm > om else cm) if side == -1 else (lm if cm < om else cm)
                if (side == -1 and post_peak_adv >= new_leg2_sl) or (side == 1 and post_peak_adv <= new_leg2_sl):
                    final_exit_p = new_leg2_sl
                    final_exit_idx = cur_i
                    exit_reason = "sl_intrabar_retrace"
                    exited = True
                    break
            leg2_sl_p = new_leg2_sl
            final_exit_p = cm
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_exit_p = cm
                if bars_held >= 48:
                    exit_reason = "stagnant_no2r_48"
                    exited = True
                    break

        elif scheme_code in ("X-CH3", "X-CH3_StepBE", "X-CH3_StepBE_Char1X1d"):
            final_exit_p = cm
            final_exit_idx = cur_i
            if best_fav < 2.0 * risk and bars_held >= 48:
                exit_reason = "stagnant_no2r_48"
                exited = True
                break

            if scheme_code == "X-CH3_StepBE_Char1X1d":
                wob_mask = tr.get("_wob_mask")
                is_term = bool(wob_mask[cur_i]) if (wob_mask is not None and cur_i < len(wob_mask)) else False
                if (1.5 * risk <= best_fav < 3.0 * risk) and bars_held >= 3 and is_term:
                    adv2 = (min(lm, float(L_m[cur_i - 1])) - tick_size) if side == 1 else (max(hm, float(H_m[cur_i - 1])) + tick_size)
                    sl_p = min(sl_p, adv2) if side == -1 else max(sl_p, adv2)
                    if breakeven_idx is None:
                        if (side == -1 and sl_p <= entry_p) or (side == 1 and sl_p >= entry_p):
                            breakeven_idx = cur_i

            # Strict causal X-CH3 / X-CH3_StepBE / X-CH3_StepBE_Char1X1d: compute new_sl at bar close using risk & A_m[cur_i];
            # effective starting NEXT bar (cur_i + 1), never exit on bar cur_i via new_sl.
            if scheme_code in ("X-CH3_StepBE", "X-CH3_StepBE_Char1X1d"):
                if best_fav >= 2.0 * risk:
                    be_offset = max(0.15 * risk, 2.0 * tick_size)
                    cand_be = (entry_p - be_offset) if side == -1 else (entry_p + be_offset)
                    sl_p = min(sl_p, cand_be) if side == -1 else max(sl_p, cand_be)
                    if breakeven_idx is None:
                        if (side == -1 and sl_p <= entry_p) or (side == 1 and sl_p >= entry_p):
                            breakeven_idx = cur_i
                elif best_fav >= 1.4 * risk:
                    cand_half = (entry_p + 0.35 * risk) if side == -1 else (entry_p - 0.35 * risk)
                    sl_p = min(sl_p, cand_half) if side == -1 else max(sl_p, cand_half)

            at_cur = A_m[cur_i]
            if best_fav >= 3.0 * risk and at_cur is not None and at_cur > 0:
                best_p = (entry_p - best_fav) if side == -1 else (entry_p + best_fav)
                cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
                new_sl = min(sl_p, cand_sl) if side == -1 else max(sl_p, cand_sl)
                if new_sl != sl_p:
                    if breakeven_idx is None:
                        if (side == -1 and new_sl <= entry_p) or (side == 1 and new_sl >= entry_p):
                            breakeven_idx = cur_i
                    sl_p = new_sl

        elif scheme_code == "X-CH3_Wait3R":
            final_exit_p = cm
            final_exit_idx = cur_i
            if best_fav < 2.0 * risk and bars_held >= 48:
                exit_reason = "stagnant_no2r_48"
                exited = True
                break

            # Strict causal Wait3R (Run 156/158): NO StepBE at +1.4R/+2.0R; >=3R trails 3-ATR chandelier (effective cur_i + 1)
            if atr_eff_arr is not None and cur_i < len(atr_eff_arr):
                av = float(atr_eff_arr[cur_i])
                at_cur = av if (math.isfinite(av) and av > 0.0) else atr_entry_fallback
            else:
                at_cur = A_m[cur_i]
            if best_fav >= 3.0 * risk and at_cur is not None and at_cur > 0:
                best_p = (entry_p - best_fav) if side == -1 else (entry_p + best_fav)
                cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
                new_sl = min(sl_p, cand_sl) if side == -1 else max(sl_p, cand_sl)
                if new_sl != sl_p:
                    if breakeven_idx is None:
                        if (side == -1 and new_sl <= entry_p) or (side == 1 and new_sl >= entry_p):
                            breakeven_idx = cur_i
                    sl_p = new_sl

        elif scheme_code == "X-M20":
            if best_fav >= 2.0 * risk:
                t_mac = micro_to_closed_macro[cur_i]
                if 0 <= t_mac < prep_macro["n"] and prep_macro["valid"][t_mac] and prep_macro["M"][20][t_mac] is not None:
                    c_mac = prep_macro["C"][t_mac]
                    m20_mac = prep_macro["M"][20][t_mac]
                    if (side == 1 and c_mac < m20_mac) or (side == -1 and c_mac > m20_mac):
                        final_exit_p = cm
                        final_exit_idx = cur_i
                        exit_reason = "macro_ma20_rev_cross"
                        exited = True
                        break
            final_exit_p = cm
            final_exit_idx = cur_i
            if best_fav < 2.0 * risk and bars_held >= 48:
                exit_reason = "stagnant_no2r_48"
                exited = True
                break

    still_open = bool(enable_live_tail and (not exited) and final_exit_idx == (n_micro - 1))
    return _finalize_shadow_trade(
        tr=tr,
        ds_micro=ds_micro,
        tf_sec=tf_sec,
        final_exit_idx=final_exit_idx,
        final_exit_p=final_exit_p,
        leg1_closed=leg1_closed,
        leg1_exit_p=leg1_exit_p,
        use_half_scale=use_half_scale,
        breakeven_idx=breakeven_idx,
        best_fav=best_fav,
        exit_reason=exit_reason,
        still_open=still_open,
        strict_close_ts=tr.get("_strict_close_ts") if scheme_code == "X-CH3_Wait3R" else None,
    )


def _summarize_trades(trades: list[dict[str, Any]], ref_closed_by_id: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    open_pos = [t for t in trades if t.get("still_open")]
    closed_pos = [t for t in trades if not t.get("still_open")]
    n_c = len(closed_pos)
    gross_sum = round(sum(float(t["ret_r"]) for t in closed_pos), 2)
    net1_sum = round(sum(float(t["net_1t_r"]) for t in closed_pos), 2)
    net2_sum = round(sum(float(t["net_2t_r"]) for t in closed_pos), 2)
    net2_avg = round(net2_sum / n_c, 3) if n_c > 0 else 0.0
    win_rate = round(sum(1 for t in closed_pos if float(t["net_2t_r"]) > 0) / n_c * 100.0, 1) if n_c > 0 else 0.0

    paired_n = 0
    paired_delta_net2t = 0.0
    if ref_closed_by_id is not None:
        for t in closed_pos:
            sid = t["signal_id"]
            if sid in ref_closed_by_id:
                paired_n += 1
                paired_delta_net2t += float(t["net_2t_r"]) - float(ref_closed_by_id[sid]["net_2t_r"])

    return {
        "closed_count": n_c,
        "open_count": len(open_pos),
        "target_closed_trades": TARGET_CLOSED_TRADES,
        "progress_to_100_pct": round(min(100.0, n_c / TARGET_CLOSED_TRADES * 100.0), 1),
        "win_rate_net2t_pct": win_rate,
        "gross_sum_r": gross_sum,
        "net1t_sum_r": net1_sum,
        "net2t_sum_r": net2_sum,
        "net2t_avg_r": net2_avg,
        "paired_closed_n": paired_n,
        "paired_delta_net2t_r": round(paired_delta_net2t, 2),
        "open_positions": sorted(open_pos, key=lambda x: int(x["signal_time"]), reverse=True),
        "closed_positions": sorted(closed_pos, key=lambda x: int(x["exit_close_ts"]), reverse=True),
    }


def render_shadow_dashboard_md(payload: dict[str, Any]) -> str:
    lines = [
        "# 影子离场纸面账本看板（D-19：X-CH3 主候选 & X-M20 对照 X-0）",
        "",
        f"- **更新时间**：`{payload['updated_at']}`",
        f"- **前向冻结起点**：`{payload['forward_freeze_date']}`（`ts >= {payload['forward_freeze_ts']}`，不改实盘 `live_monitor/config.json`）",
        f"- **评估门槛（D-17 / D-18 / D-19）**：各攒满 `{TARGET_CLOSED_TRADES}` 笔前向已平仓单后，按扣 2 tick 逐笔配对（`z >= 2`）及同等回撤收益不劣化评估是否切换。",
        "",
        "## 1. 2026-11-09 起前向样本外账本进度（Forward OOS >= 2026-11-09）",
        "",
        "| 账本编号 | 角色说明 | 已平仓 / 目标 | 进度 | 在途持仓 | 扣1t SumR | 扣2t SumR | 扣2t AvgR | 相对 X-0 同单配对 ΔNet2t |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    roles = {
        "X-0": "现役实盘离场基线 (+2R半仓+保本+MA20)",
        "X-CH3": "主候选影子账 (不平半仓+3R起3ATR吊灯)",
        "X-M20": "副候选影子账 (不平半仓+2R起大周期MA20反穿)",
    }
    for code in ("X-0", "X-CH3", "X-M20"):
        s = payload["forward_since_2026_11_09"][code]
        lines.append(
            f"| `{code}` | {roles[code]} | `{s['closed_count']} / {s['target_closed_trades']}` | `{s['progress_to_100_pct']:.1f}%` | "
            f"`{s['open_count']}` | `{s['net1t_sum_r']:+.2f}R` | `{s['net2t_sum_r']:+.2f}R` | `{s['net2t_avg_r']:+.3f}R` | "
            f"`{s['paired_delta_net2t_r']:+.2f}R` (n={s['paired_closed_n']}) |"
        )

    lines.extend([
        "",
        "## 2. 最近 900 根 K 线滚动窗口对账（Rolling Window 参照）",
        "",
        "| 账本编号 | 已平仓笔数 | 在途持仓 | 毛总收益 SumR | 扣1t SumR | 扣2t SumR | 扣2t AvgR | 相对 X-0 同单配对 ΔNet2t |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for code in ("X-0", "X-CH3", "X-M20"):
        r = payload["rolling_window"][code]
        lines.append(
            f"| `{code}` | `{r['closed_count']}` | `{r['open_count']}` | `{r['gross_sum_r']:+.2f}R` | "
            f"`{r['net1t_sum_r']:+.2f}R` | `{r['net2t_sum_r']:+.2f}R` | `{r['net2t_avg_r']:+.3f}R` | "
            f"`{r['paired_delta_net2t_r']:+.2f}R` (n={r['paired_closed_n']}) |"
        )
    lines.append("")
    return "\n".join(lines)


def update_shadow_exit_ledgers(
    config: dict[str, Any],
    state_dir: Path,
    all_bars_cache: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
    *,
    lookback_bars: int | None = 900,
) -> dict[str, Any]:
    """Compute and persist shadow paper ledgers for X-0, X-CH3, and X-M20."""
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)

    symbols = config["symbols"]
    fractal_pairs = config.get("fractal_pairs", [])
    eng_cfg = config.get("strategy_engine") or {}
    small_min_stop_ticks = float(eng_cfg.get("small_min_stop_ticks", 14.0))
    exclude_counter_river = bool(eng_cfg.get("exclude_counter_river", True))
    kline_len = int(config.get("kline_length", 300))
    lb = int(lookback_bars if lookback_bars is not None else config.get("lookback_bars", 900))

    max_load_bars = max(5000, lb + kline_len)
    if all_bars_cache is None:
        all_bars_cache = {}
        for item in symbols:
            sym = item["symbol"]
            cid = item["contract_id"]
            for tf in config["timeframes"]:
                ds = data_adapter.bars(
                    PROJECT_ROOT, sym, tf, limit=50000, contract_id=cid, copy_result=False
                )
                norm_b = normalize_completed_bars(ds.get("bars", []), max_bars=50000)
                all_bars_cache[(sym, tf)] = _trim_bars_keeping_pinned_warmup(norm_b, max_load_bars, warmup_before_pin=650)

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

    cands_by_scheme: dict[str, list[dict[str, Any]]] = {"X-0": [], "X-CH3": [], "X-M20": []}

    for item in symbols:
        sym = item["symbol"]
        name = item["name"]
        tick = core.get_symbol_tick(sym)
        sec = core.get_symbol_sector(sym)
        for pair in fractal_pairs:
            mtf = pair["macro"]
            utf = pair["micro"]
            pk = f"{mtf}->{utf}"
            macro_bars = all_bars_cache.get((sym, mtf))
            micro_bars = all_bars_cache.get((sym, utf))
            if not macro_bars or not micro_bars or len(macro_bars) < 65 or len(micro_bars) < 65:
                continue

            ds_M = [b for b in macro_bars if b.get("is_complete", True)]
            ds_m = [b for b in micro_bars if b.get("is_complete", True)]
            if len(ds_M) < 65 or len(ds_m) < 65:
                continue

            exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=True)
            pM = core.prepare_series(exec_M)
            pM_closed = core.prepare_series(ds_M)
            pm = core.prepare_series(ds_m)
            macro_sec = core.TF_SECONDS[mtf]
            micro_sec = core.TF_SECONDS[utf]
            macro_close_times = [int(b["time"]) + macro_sec for b in ds_M]
            import bisect
            m2M = [
                min(len(ds_M) - 1, bisect.bisect_right(macro_close_times, int(b_m["time"]) + micro_sec) - 1)
                for b_m in ds_m
            ]
            min_sig_idx = _pinned_min_sig_idx(ds_m, lb)

            sigs, _ = core.generate_d3_minimal_combo_signals(
                pM, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick
            )
            for sig in sigs:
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
                for code in ("X-0", "X-CH3", "X-M20"):
                    sim = simulate_shadow_exit(sig_ext, code, pm, ds_m, pM_closed, m2M, enable_live_tail=True)
                    cands_by_scheme[code].append({**sig_ext, **sim})

    accepted_by_scheme: dict[str, list[dict[str, Any]]] = {}
    for code in ("X-0", "X-CH3", "X-M20"):
        acc, _ = core.filter_risk_budget_portfolio(
            cands_by_scheme[code],
            scheme="A0_K1_1R",
            small_min_stop_ticks=small_min_stop_ticks,
            skip_counter_river="all" if exclude_counter_river else "none",
        )
        accepted_by_scheme[code] = acc

    _sync_exit_forward_archive(state_dir, accepted_by_scheme, min_scanned_ts_by_slot, max_bar_close_ts)

    x0_roll_closed = {t["signal_id"]: t for t in accepted_by_scheme["X-0"] if not t.get("still_open")}
    x0_fwd_closed = {
        t["signal_id"]: t
        for t in accepted_by_scheme["X-0"]
        if not t.get("still_open") and int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS
    }

    rolling_summary: dict[str, Any] = {}
    forward_summary: dict[str, Any] = {}
    for code in ("X-0", "X-CH3", "X-M20"):
        roll_trades = accepted_by_scheme[code]
        fwd_trades = [t for t in roll_trades if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
        rolling_summary[code] = _summarize_trades(roll_trades, x0_roll_closed)
        forward_summary[code] = _summarize_trades(fwd_trades, x0_fwd_closed)

    payload = {
        "schema": "e08_shadow_exit_ledgers/v1",
        "decision_ref": "D-19 (X-CH3 primary shadow candidate, X-M20 secondary shadow candidate, X-0 active forward baseline)",
        "updated_at": dt.datetime.now(BJ).isoformat(timespec="seconds"),
        "forward_freeze_date": FORWARD_FREEZE_DATE,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "target_closed_trades": TARGET_CLOSED_TRADES,
        "forward_since_2026_11_09": forward_summary,
        "rolling_window": rolling_summary,
    }

    json_path = state_dir / "shadow_exit_ledgers.json"
    md_path = state_dir / "影子离场账本看板.md"
    _atomic_write_json(json_path, payload)
    md_path.write_text(render_shadow_dashboard_md(payload), encoding="utf-8")
    return payload


if __name__ == "__main__":
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    res = update_shadow_exit_ledgers(cfg, HERE / "state", None, lookback_bars=int(cfg.get("lookback_bars", 900)))
    for k in ("X-0", "X-CH3", "X-M20"):
        f = res["forward_since_2026_11_09"][k]
        r = res["rolling_window"][k]
        print(
            f"[{k}] Forward(>=11-09): closed={f['closed_count']}/{f['target_closed_trades']}, open={f['open_count']}, "
            f"Net2t={f['net2t_sum_r']:+.2f}R (ΔvsX0={f['paired_delta_net2t_r']:+.2f}R) | "
            f"Rolling900: closed={r['closed_count']}, open={r['open_count']}, Net2t={r['net2t_sum_r']:+.2f}R"
        )
