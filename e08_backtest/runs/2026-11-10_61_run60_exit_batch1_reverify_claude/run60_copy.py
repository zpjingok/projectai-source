#!/usr/bin/env python3
"""Run 60: 第一批离场假说（8 条）全历史逐笔配对、账户盯市回撤与肥尾损耗检验
==========================================================================
严格执行 `knowledge/TEST_PLAN_2026-11-10.md` 第 1 批（只换离场，入场 100% 锁定基线信号）：
- 底座：冻结的 `e08_backtest/core_v1` (`core_v1.0.0`)，结果 JSON 含完整 `manifest`。
- 数据截点：钉死 `2026-11-10T15:00:00+08:00`（与 Run 59 验收截点一致，4,577 原始信号 / 1,791 笔 S3 实盘口径交易）。
- 8 条待测离场（与对照 `X-0` = `X2_stag48_unlim_runner` 逐笔配对）：
  1. `X-T48`：只保留初始止损，第 48 根收盘平仓（参照尺，不进实盘）
  2. `X-T96`：只保留初始止损，第 96 根收盘平仓（参照尺，不进实盘）
  3. `X-CH3`：不平半仓；浮盈到过 >=3R 后，止损 = 持仓以来最有利价 ∓ 3*ATR（本周期，只朝有利方向移动；未到 2R 仍受 48 根停滞超时约束）
  4. `X-M20`：不平半仓；浮盈到过 >=2R 后，大周期（macro）已收盘 K 收在大周期 MA20 反向一侧就平（未到 2R 仍受 48 根停滞超时约束）
  5. `X-H10`：在 X-0 上加一条：小一级周期出现 (MA20 - 极值)/ATR >= 3.5 之后，小一级 K 收盘站回 MA5 反侧，剩余仓位全平
  6. `X-H11`：在 X-0 上加一条：浮盈 >=1R 时，本周期出现单根逆势实体 >=1.1 ATR，之后连续 3 根收盘都没回到它开盘价的顺势一侧，平仓
  7. `X-H12`：在 X-0 上加开关：大周期 MA20 单根顺势斜率 <= 5 根前的 50%（且 5 根前顺势斜率 > 0），且大周期价格离 MA20 <=0.75 ATR，为"减速预警"。预警期内、浮盈到过 >=0.8R 的单，小一级周期 g3_5 = 方向*(MA3-MA5)/ATR <= 0.15 且 |ΔMA3|/ATR <= 0.10 时平仓
  8. `X-BRK`：在 X-0 上加一条：浮盈 >=2R 时，在午休 / 收盘休市前最后一根 K 收盘把剩余仓位平掉
"""
from __future__ import annotations

import bisect
from collections import defaultdict
import datetime as dt
import json
import math
from pathlib import Path
import random
import sys
import time
from typing import Any

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import e08_backtest.core_v1 as core  # noqa: E402

DATA_CUTOFF = "2026-11-10T15:00:00+08:00"
CUT_2025_06 = int(dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc).timestamp())
CUT_2026_07 = int(dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc).timestamp())

SUB_TF_MAP: dict[str, str] = {
    "60m": "30m",
    "30m": "15m",
    "15m": "5m",
    "10m": "5m",
}

EXIT_SCHEMES: list[tuple[str, str, str]] = [
    ("X-0", "对照基线 (X2_stag48_unlim_runner)", "baseline"),
    ("X-T48", "纯初始止损 + 第48根收盘平仓 (参照尺)", "reference"),
    ("X-T96", "纯初始止损 + 第96根收盘平仓 (参照尺)", "reference"),
    ("X-CH3", "不平半仓 + >=3R后本周期3*ATR吊灯止损", "candidate"),
    ("X-M20", "不平半仓 + >=2R后大周期已收盘K反穿大周期MA20平仓", "candidate"),
    ("X-H10", "X-0 + 小一级周期(MA20-极值)/ATR>=3.5后收盘站回MA5反侧全平", "candidate"),
    ("X-H11", "X-0 + >=1R后本周期单根逆势实体>=1.1ATR且连3根收盘未回其开盘顺势侧全平", "candidate"),
    ("X-H12", "X-0 + 大周期MA20减速预警期>=0.8R且小一级周期g3_5<=0.15&|dMA3|<=0.10全平", "candidate"),
    ("X-BRK", "X-0 + >=2R后在午休/收盘休市前最后一根K收盘平剩余仓位 (跳空对照)", "candidate"),
]

# 7 pure unseen symbols (neither in RUN46_SEEN_SYMBOLS nor used in H-10/H-11/H-12 sample design)
PURE_UNSEEN_7_SYMBOLS: set[str] = {
    "KQ.i@CZCE.SH",
    "KQ.i@DCE.lh",
    "KQ.i@GFEX.lc",
    "KQ.i@INE.sc",
    "KQ.i@SHFE.ao",
    "KQ.i@SHFE.br",
    "KQ.i@SHFE.ni",
}


def period_label(entry_close_ts: int) -> str:
    if entry_close_ts < CUT_2025_06:
        return "P1"
    if entry_close_ts < CUT_2026_07:
        return "P2"
    return "P3"


def is_session_break_close(symbol: str, micro_tf: str, bar_open_ts: int) -> bool:
    """Determine strictly from `bar_open_ts + tf_sec` (Shanghai wall-clock time) whether a micro bar
    is the final bar before midday break (11:30 / 12:00 on 60m), afternoon close (15:00), or night close.
    Zero forward peeking (`cur_i + 1` is never accessed).
    """
    tf_sec = core.TF_SECONDS.get(micro_tf, 3600)
    close_ts = int(bar_open_ts) + tf_sec
    hm = dt.datetime.fromtimestamp(close_ts, tz=dt.timezone.utc).strftime("%H:%M")
    # Midday break & afternoon close apply to all 15 instruments
    if micro_tf == "60m":
        if hm in ("12:00", "15:00"):
            return True
    else:
        if hm in ("11:30", "15:00"):
            return True
    clean = symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    if clean in ("DCE.lh", "GFEX.lc", "CFFEX.IM"):
        return False
    if clean == "INE.sc":
        return hm == ("03:00" if micro_tf == "60m" else "02:30")
    if clean in ("SHFE.ao", "SHFE.ni", "SHFE.sn"):
        return hm == "01:00"
    return hm == "23:00"


def build_causal_alignment_maps(
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    ds_sub: list[dict[str, Any]] | None,
    macro_tf: str,
    micro_tf: str,
    sub_tf: str | None,
    *,
    shift_macro_lookahead: int = 0,
    shift_sub_lookahead: int = 0,
) -> tuple[list[int], list[list[int]]]:
    """For each micro bar `i`, precompute:
      1. `macro_closed_at_micro_close[i]`: index `T` of the latest macro bar whose close time
         `int(ds_macro[T]['time']) + macro_sec <= int(ds_micro[i]['time']) + micro_sec` (or `-1` if none).
      2. `sub_bars_in_micro[i]`: list of indices `j` in `ds_sub` whose bar opens at or after
         `int(ds_micro[i]['time'])` and whose close time `int(ds_sub[j]['time']) + sub_sec <= int(ds_micro[i]['time']) + micro_sec`.
    `shift_macro_lookahead` and `shift_sub_lookahead` are 0 in normal execution and set to `+1` ONLY
    in the negative mutation test to verify that lookahead is immediately caught by anchored truncation.
    """
    macro_sec = core.TF_SECONDS[macro_tf]
    micro_sec = core.TF_SECONDS[micro_tf]
    macro_close_times = [int(b["time"]) + macro_sec for b in ds_macro]

    macro_closed_at_micro_close: list[int] = []
    for b_m in ds_micro:
        m_close = int(b_m["time"]) + micro_sec
        idx = bisect.bisect_right(macro_close_times, m_close) - 1 + shift_macro_lookahead
        if idx >= len(ds_macro):
            idx = len(ds_macro) - 1
        macro_closed_at_micro_close.append(idx)

    sub_bars_in_micro: list[list[int]] = [[] for _ in range(len(ds_micro))]
    if ds_sub and sub_tf:
        sub_sec = core.TF_SECONDS[sub_tf]
        sub_open_times = [int(b["time"]) for b in ds_sub]
        n_sub = len(ds_sub)
        for i, b_m in enumerate(ds_micro):
            m_open = int(b_m["time"])
            m_close = m_open + micro_sec
            j_start = bisect.bisect_left(sub_open_times, m_open)
            j = j_start
            bucket: list[int] = []
            while j < n_sub and int(ds_sub[j]["time"]) + sub_sec <= m_close:
                bucket.append(j)
                j += 1
            if shift_sub_lookahead > 0 and j < n_sub:
                bucket.append(min(n_sub - 1, j + shift_sub_lookahead - 1))
            sub_bars_in_micro[i] = bucket

    return macro_closed_at_micro_close, sub_bars_in_micro


def check_macro_m20_decel_warning(
    prep_macro: dict[str, Any],
    T_c: int,
    side: int,
) -> bool:
    """Check H-12 macro MA20 deceleration warning at completed macro bar `T_c`:
    - Macro MA20 1-bar trend-side slope `<= 50%` of the 1-bar trend-side slope 5 bars ago (`T_c - 5`),
      with `slope_prev5 > 0`.
    - Macro close distance to macro MA20 `<= 0.75 ATR`.
    """
    if T_c < 6 or T_c >= prep_macro["n"] or not prep_macro["valid"][T_c]:
        return False
    M20 = prep_macro["M"][20]
    A_M = prep_macro["A"]
    C_M = prep_macro["C"]
    at_now = A_M[T_c]
    at_prev5 = A_M[T_c - 5]
    if at_now is None or at_now <= 0 or at_prev5 is None or at_prev5 <= 0:
        return False
    m20_now, m20_prev1 = M20[T_c], M20[T_c - 1]
    m20_p5, m20_p6 = M20[T_c - 5], M20[T_c - 6]
    if any(x is None for x in (m20_now, m20_prev1, m20_p5, m20_p6)):
        return False
    slope_now = side * (float(m20_now) - float(m20_prev1)) / float(at_now)
    slope_prev5 = side * (float(m20_p5) - float(m20_p6)) / float(at_prev5)
    if slope_prev5 <= 0.0:
        return False
    if slope_now > 0.50 * slope_prev5:
        return False
    dist20 = abs(float(C_M[T_c]) - float(m20_now)) / float(at_now)
    return dist20 <= 0.75


def simulate_exit_batch1(
    tr: dict[str, Any],
    scheme: str,
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    prep_sub: dict[str, Any] | None,
    macro_closed_at_micro_close: list[int],
    sub_bars_in_micro: list[list[int]],
) -> dict[str, Any]:
    """Simulate a trade signal `tr` under one of the Batch 1 exit schemes (`X-0` .. `X-BRK`)."""
    if scheme == "X-0":
        res = core.simulate_exit_x2(tr, prep_micro, ds_micro, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
        res["hold_bars"] = int(res["exit_idx"]) - int(res["entry_idx"])
        return res

    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m = prep_micro["M"]
    A_m = prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    risk = float(tr["risk"])
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)

    symbol = str(tr.get("sym") or tr.get("symbol") or "")
    micro_tf = str(tr.get("micro_tf") or "60m")
    tf_sec = core.TF_SECONDS.get(micro_tf, 3600)

    # Pure time-stop reference rulers: X-T48 and X-T96
    if scheme in ("X-T48", "X-T96"):
        max_bars = 48 if scheme == "X-T48" else 96
    else:
        max_bars = 9999
    end_idx = min(entry_idx + max_bars, n_micro - 1)

    # Whether half scale-out at +2R is enabled:
    # X-T48, X-T96, X-CH3, X-M20 do NOT scale out half at +2R;
    # X-H10, X-H11, X-H12, X-BRK are built on top of X-0 so they keep X-0's mechanics.
    use_x0_base = scheme in ("X-H10", "X-H11", "X-H12", "X-BRK")

    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0

    leg1_closed = False
    leg1_exit_p = entry_p
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    eod_cum_r: dict[str, float] = {}
    if 0 <= entry_idx < len(ds_micro):
        entry_day = dt.datetime.fromtimestamp(
            int(ds_micro[entry_idx]["time"]) + tf_sec, tz=dt.timezone.utc
        ).strftime("%Y-%m-%d")
        eod_cum_r[entry_day] = 0.0

    start_bar_idx = int(tr.get("sim_start_idx", entry_idx + 1))
    h10_climax_armed = False

    for cur_i in range(start_bar_idx, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        day_str = dt.datetime.fromtimestamp(int(ds_micro[cur_i]["time"]) + tf_sec, tz=dt.timezone.utc).strftime("%Y-%m-%d")

        active_sl = leg2_sl_p if (use_x0_base and leg1_closed) else sl_p

        # 1. Gap open stop
        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p = om
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
            exit_reason = "sl_gap"
            break

        # 2. Intrabar normal stop
        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p = active_sl
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
            exit_reason = "sl_normal"
            break

        # 3. Update MFE
        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav

        bars_held = cur_i - entry_idx

        # --- Reference rulers: X-T48 / X-T96 ---
        if scheme in ("X-T48", "X-T96"):
            final_exit_p = cm
            final_exit_idx = cur_i
            leg1_exit_p = cm
            if bars_held >= max_bars:
                exit_reason = f"time_{max_bars}"
                break
            eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
            continue

        # --- X-CH3: No half scale-out; after best_fav >= 3R, chandelier stop = best_p ∓ 3*ATR ---
        if scheme == "X-CH3":
            at_cur = A_m[cur_i]
            if best_fav >= 3.0 * risk and at_cur is not None and at_cur > 0:
                best_p = (entry_p - best_fav) if side == -1 else (entry_p + best_fav)
                cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
                new_sl = min(sl_p, cand_sl) if side == -1 else max(sl_p, cand_sl)
                if new_sl != sl_p:
                    if breakeven_idx is None:
                        if (side == -1 and new_sl <= entry_p) or (side == 1 and new_sl >= entry_p):
                            breakeven_idx = cur_i
                    post_peak_adv = (hm if cm > om else cm) if side == -1 else (lm if cm < om else cm)
                    if (side == -1 and post_peak_adv >= new_sl) or (side == 1 and post_peak_adv <= new_sl):
                        final_exit_p = new_sl
                        final_exit_idx = cur_i
                        leg1_exit_p = new_sl
                        exit_reason = "sl_intrabar_retrace"
                        break
                    sl_p = new_sl
            final_exit_p = cm
            final_exit_idx = cur_i
            leg1_exit_p = cm
            if best_fav < 2.0 * risk and bars_held >= 48:
                exit_reason = "stagnant_no2r_48"
                break
            eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
            continue

        # --- X-M20: No half scale-out; after best_fav >= 2R, completed macro bar closes across macro MA20 ---
        if scheme == "X-M20":
            if best_fav >= 2.0 * risk:
                T_c = macro_closed_at_micro_close[cur_i]
                if 0 <= T_c < prep_macro["n"] and prep_macro["valid"][T_c]:
                    m20_M = prep_macro["M"][20][T_c]
                    c_M = prep_macro["C"][T_c]
                    if m20_M is not None:
                        if (side == -1 and c_M > m20_M) or (side == 1 and c_M < m20_M):
                            final_exit_p = cm
                            final_exit_idx = cur_i
                            leg1_exit_p = cm
                            exit_reason = "macro_ma20_cross"
                            break
            final_exit_p = cm
            final_exit_idx = cur_i
            leg1_exit_p = cm
            if best_fav < 2.0 * risk and bars_held >= 48:
                exit_reason = "stagnant_no2r_48"
                break
            eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
            continue

        # --- Below are schemes built on top of X-0: X-H10, X-H11, X-H12, X-BRK ---
        brk_ma20 = (
            (cm > M_m[20][cur_i] and M_m[5][cur_i] > M_m[20][cur_i])
            if side == -1
            else (cm < M_m[20][cur_i] and M_m[5][cur_i] < M_m[20][cur_i])
        )

        # 4. Leg 1: hit +2.0R intra-bar -> half scale-out at +2.0R
        if not leg1_closed and best_fav >= 2.0 * risk:
            leg1_closed = True
            leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)

        # 4b. Additional early exit trigger for X-H10 / X-H11 / X-H12 / X-BRK
        extra_triggered = False
        extra_reason = ""

        if scheme == "X-H10" and prep_sub is not None:
            V_s = prep_sub["valid"]
            H_s, L_s, C_s = prep_sub["H"], prep_sub["L"], prep_sub["C"]
            M_s = prep_sub["M"]
            A_s = prep_sub["A"]
            for j in sub_bars_in_micro[cur_i]:
                if not V_s[j]:
                    continue
                at_s = A_s[j]
                m20_s = M_s[20][j]
                m5_s = M_s[5][j]
                if at_s is None or at_s <= 0 or m20_s is None or m5_s is None:
                    continue
                dev20_s = ((float(m20_s) - float(L_s[j])) / float(at_s)) if side == -1 else ((float(H_s[j]) - float(m20_s)) / float(at_s))
                if dev20_s >= 3.5:
                    h10_climax_armed = True
                if h10_climax_armed:
                    if (side == -1 and C_s[j] > m5_s) or (side == 1 and C_s[j] < m5_s):
                        extra_triggered = True
                        extra_reason = "x_h10_sub_climax_ma5"
                        break

        elif scheme == "X-H11":
            if best_fav >= 1.0 * risk and cur_i - entry_idx >= 4:
                k_shock = cur_i - 3
                if valid_m[k_shock] and A_m[k_shock] is not None and A_m[k_shock] > 0:
                    c_body = (-side) * (C_m[k_shock] - O_m[k_shock]) / float(A_m[k_shock])
                    if c_body >= 1.1:
                        shock_open = O_m[k_shock]
                        if all(
                            valid_m[m] and (side * (C_m[m] - shock_open) <= 0.0)
                            for m in (cur_i - 2, cur_i - 1, cur_i)
                        ):
                            extra_triggered = True
                            extra_reason = "x_h11_shock_stall3"

        elif scheme == "X-H12" and prep_sub is not None:
            if best_fav >= 0.8 * risk:
                T_c = macro_closed_at_micro_close[cur_i]
                if check_macro_m20_decel_warning(prep_macro, T_c, side):
                    V_s = prep_sub["valid"]
                    M_s = prep_sub["M"]
                    A_s = prep_sub["A"]
                    for j in sub_bars_in_micro[cur_i]:
                        if j < 1 or not V_s[j] or not V_s[j - 1]:
                            continue
                        at_s = A_s[j]
                        m3_now, m3_prev, m5_now = M_s[3][j], M_s[3][j - 1], M_s[5][j]
                        if at_s is None or at_s <= 0 or m3_now is None or m3_prev is None or m5_now is None:
                            continue
                        g3_5 = side * (float(m3_now) - float(m5_now)) / float(at_s)
                        abs_dm3 = abs(float(m3_now) - float(m3_prev)) / float(at_s)
                        if g3_5 <= 0.15 and abs_dm3 <= 0.10:
                            extra_triggered = True
                            extra_reason = "x_h12_macro_decel_sub_pinch"
                            break

        elif scheme == "X-BRK":
            if best_fav >= 2.0 * risk and is_session_break_close(symbol, micro_tf, int(ds_micro[cur_i]["time"])):
                extra_triggered = True
                extra_reason = "x_brk_session_close"

        if extra_triggered:
            final_exit_p = cm
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = cm
            exit_reason = extra_reason
            break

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
        if (not leg1_closed) and bars_held >= 48:
            exit_reason = "stagnant_no2r_48"
            break

        if leg1_closed:
            r1_d = ((entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)) / risk
            r2_d = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
            eod_cum_r[day_str] = 0.5 * r1_d + 0.5 * r2_d
        else:
            eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk

    if use_x0_base:
        pnl1 = (entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)
        pnl2 = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
        pnl = 0.5 * pnl1 + 0.5 * pnl2
    else:
        pnl = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)

    raw_ret_r = pnl / risk
    mfe_ratio = (pnl / best_fav) if best_fav >= 2.0 * risk else None

    entry_open_ts = int(tr.get("entry_ts", ds_micro[entry_idx]["time"]))
    exit_open_ts = int(ds_micro[final_exit_idx]["time"])
    exit_time = ds_micro[final_exit_idx].get("source_time", "")
    be_open_ts = int(ds_micro[breakeven_idx]["time"]) if breakeven_idx is not None else None

    entry_close_ts = entry_open_ts + tf_sec
    exit_close_ts = exit_open_ts + tf_sec
    breakeven_close_ts = (be_open_ts + tf_sec) if be_open_ts is not None else None

    tick_size = float(tr.get("tick_size") or 0.0)
    stop_ticks = max(risk / tick_size, 1.0) if tick_size > 0 else float(tr.get("stop_ticks") or 999.0)
    cost_1t_r = 1.0 / stop_ticks
    net_1tick_r = (pnl - 1.0 * tick_size) / risk if tick_size > 0 else (raw_ret_r - cost_1t_r)
    net_2tick_r = (pnl - 2.0 * tick_size) / risk if tick_size > 0 else (raw_ret_r - 2.0 * cost_1t_r)

    daily_net2t_delta: dict[str, float] = {}
    if 0 <= final_exit_idx < len(ds_micro):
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
        "hold_bars": final_exit_idx - entry_idx,
        "daily_net2t_delta": daily_net2t_delta,
    }


def compute_cluster_paired_stats(
    base_trades: list[dict[str, Any]],
    var_trades: list[dict[str, Any]],
    *,
    only_changed: bool = False,
) -> dict[str, Any]:
    """Compute paired differences `d_i = net2t_var_i - net2t_base_i` and `(symbol, ISO-week)`
    cluster-robust SE and z-score.
    """
    diffs: list[float] = []
    clusters: dict[tuple[str, str], list[float]] = defaultdict(list)
    n_improved = 0
    n_worsened = 0
    sum_gain = 0.0
    sum_loss = 0.0

    for b, v in zip(base_trades, var_trades):
        nb = float(b["ret_r_rounded4"]) - 2.0 * float(b["cost_1t_r"])
        nv = float(v["ret_r_rounded4"]) - 2.0 * float(v["cost_1t_r"])
        d = nv - nb
        changed = (abs(d) > 1e-9) or (int(b["exit_ts"]) != int(v["exit_ts"])) or (str(b["exit_reason"]) != str(v["exit_reason"]))
        if only_changed and not changed:
            continue
        diffs.append(d)
        if d > 1e-9:
            n_improved += 1
            sum_gain += d
        elif d < -1e-9:
            n_worsened += 1
            sum_loss += d
        dt_obj = dt.datetime.fromtimestamp(int(b["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        sym_k = str(b.get("sym") or b.get("symbol") or "UNKNOWN")
        clusters[(sym_k, f"{iso_y}-W{iso_w:02d}")].append(d)

    n = len(diffs)
    if n == 0:
        return {
            "n": 0,
            "diff_sum_r": 0.0,
            "diff_avg_r": 0.0,
            "cluster_se": 0.0,
            "z_score": 0.0,
            "n_improved": 0,
            "n_worsened": 0,
            "avg_gain_r": 0.0,
            "avg_loss_r": 0.0,
        }
    diff_sum = sum(diffs)
    diff_avg = diff_sum / n
    G = len(clusters)
    if G > 1:
        sum_sq = sum((sum(vals) - len(vals) * diff_avg) ** 2 for vals in clusters.values())
        se = math.sqrt((G / (G - 1)) * sum_sq / (n * n))
    else:
        se = 0.0
    z = (diff_avg / se) if se > 1e-9 else 0.0
    return {
        "n": n,
        "diff_sum_r": round(diff_sum, 2),
        "diff_avg_r": round(diff_avg, 3),
        "cluster_se": round(se, 3),
        "z_score": round(z, 2),
        "n_improved": n_improved,
        "n_worsened": n_worsened,
        "avg_gain_r": round(sum_gain / n_improved, 2) if n_improved > 0 else 0.0,
        "avg_loss_r": round(sum_loss / n_worsened, 2) if n_worsened > 0 else 0.0,
    }


def compute_subset_net_metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute Net-1t, Net-2t, Gross R, avg hold bars, and cluster SE on any trade list."""
    if not trades:
        return {
            "n": 0,
            "gross_sum_r": 0.0,
            "net1t_sum_r": 0.0,
            "net1t_avg_r": 0.0,
            "net2t_sum_r": 0.0,
            "net2t_avg_r": 0.0,
            "cluster_se": 0.0,
            "avg_hold_bars": 0.0,
        }
    n = len(trades)
    raw_rs = [float(t.get("ret_r_rounded4", round(float(t["ret_r"]), 4))) for t in trades]
    c1s = [float(t["cost_1t_r"]) for t in trades]
    n1s = [r - c for r, c in zip(raw_rs, c1s)]
    n2s = [r - 2.0 * c for r, c in zip(raw_rs, c1s)]
    holds = [int(t.get("hold_bars", int(t["exit_idx"]) - int(t["entry_idx"]))) for t in trades]

    net2_avg = sum(n2s) / n
    clusters: dict[tuple[str, str], list[float]] = defaultdict(list)
    for t, val in zip(trades, n2s):
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        sym_k = str(t.get("sym") or t.get("symbol") or "UNKNOWN")
        clusters[(sym_k, f"{iso_y}-W{iso_w:02d}")].append(val)
    G = len(clusters)
    if G > 1:
        sum_sq = sum((sum(vals) - len(vals) * net2_avg) ** 2 for vals in clusters.values())
        se = math.sqrt((G / (G - 1)) * sum_sq / (n * n))
    else:
        se = 0.0

    return {
        "n": n,
        "gross_sum_r": round(sum(raw_rs), 2),
        "net1t_sum_r": round(sum(n1s), 2),
        "net1t_avg_r": round(sum(n1s) / n, 3),
        "net2t_sum_r": round(sum(n2s), 2),
        "net2t_avg_r": round(net2_avg, 3),
        "cluster_se": round(se, 3),
        "avg_hold_bars": round(sum(holds) / n, 1),
    }


def run_anchored_lookahead_verification(
    cached_data: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    """Run signal/exit anchored truncation check on the new Batch 1 exit simulators (`X-0` .. `X-BRK`),
    plus a deliberate 1-bar forward lookahead mutation test on `X-M20`, `X-H10`, and `X-H12`.
    """
    rng = random.Random(60)
    sample_syms = ["DCE.p", "SHFE.sn", "CZCE.SA", "INE.sc", "CFFEX.IM"]
    checked = 0
    mismatches = 0
    mismatch_examples: list[dict[str, Any]] = []

    for code in sample_syms:
        sym = f"KQ.i@{code}"
        tick = core.get_symbol_tick(sym)
        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            pack = cached_data[(sym, mtf, utf)]
            sigs = pack["signals"]
            if not sigs:
                continue
            ds_m = pack["ds_micro"]
            last_ts = int(ds_m[-1]["time"])
            sec_u = core.TF_SECONDS[utf]
            sub_tf = SUB_TF_MAP[utf]

            picked_sigs = rng.sample(sigs, min(2, len(sigs)))
            for s in picked_sigs:
                for sch_code, _, _ in EXIT_SCHEMES:
                    sim_full = simulate_exit_batch1(
                        s,
                        sch_code,
                        pack["prep_macro"],
                        pack["prep_micro"],
                        pack["ds_micro"],
                        pack["prep_sub"],
                        pack["macro_closed_at_micro_close"],
                        pack["sub_bars_in_micro"],
                    )
                    if int(sim_full["exit_ts"]) >= last_ts:
                        continue
                    cut_ts = int(sim_full["exit_ts"]) + sec_u
                    ds_M_c, ds_m_c, pM_c, pm_c, mp_c, _ = core.load_pair_data(
                        sym, mtf, utf, data_cutoff=cut_ts, enable_live_tail=True
                    )
                    sigs_c, _ = core.generate_d3_minimal_combo_signals(
                        pM_c, pm_c, ds_M_c, ds_m_c, mp_c, mtf, utf, symbol=sym, tick_size=tick
                    )
                    by_key = {(int(x["entry_ts"]), int(x["side"])): x for x in sigs_c}
                    k = (int(s["entry_ts"]), int(s["side"]))
                    checked += 1
                    if k not in by_key:
                        mismatches += 1
                        continue
                    ds_s_c = core.load_bars(sym, sub_tf, data_cutoff=cut_ts)
                    ps_c = core.prepare_series(ds_s_c, include_long_mas=False)
                    mac_map_c, sub_map_c = build_causal_alignment_maps(
                        ds_M_c, ds_m_c, ds_s_c, mtf, utf, sub_tf
                    )
                    sim_cut = simulate_exit_batch1(
                        by_key[k], sch_code, pM_c, pm_c, ds_m_c, ps_c, mac_map_c, sub_map_c
                    )
                    if any(sim_cut[f] != sim_full[f] for f in ("exit_ts", "exit_reason", "ret_r")):
                        mismatches += 1
                        if len(mismatch_examples) < 5:
                            mismatch_examples.append({
                                "sym": sym,
                                "pair": f"{mtf}->{utf}",
                                "scheme": sch_code,
                                "entry_ts": s["entry_ts"],
                                "full": [sim_full["exit_ts"], sim_full["exit_reason"], sim_full["ret_r"]],
                                "cut": [sim_cut["exit_ts"], sim_cut["exit_reason"], sim_cut["ret_r"]],
                            })

    # Negative mutation test: shift macro/sub mapping by +1 bar to create intentional lookahead
    neg_checked = 0
    neg_caught = 0
    for code in sample_syms:
        sym = f"KQ.i@{code}"
        tick = core.get_symbol_tick(sym)
        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            pack = cached_data[(sym, mtf, utf)]
            sigs = pack["signals"]
            if not sigs:
                continue
            ds_m = pack["ds_micro"]
            last_ts = int(ds_m[-1]["time"])
            sec_u = core.TF_SECONDS[utf]
            sub_tf = SUB_TF_MAP[utf]
            bad_mac_map, bad_sub_map = build_causal_alignment_maps(
                pack["ds_macro"],
                pack["ds_micro"],
                pack["ds_sub"],
                mtf,
                utf,
                sub_tf,
                shift_macro_lookahead=1,
                shift_sub_lookahead=1,
            )
            for s in sigs:
                for sch_code in ("X-M20", "X-H10", "X-H12"):
                    sim_bad_full = simulate_exit_batch1(
                        s,
                        sch_code,
                        pack["prep_macro"],
                        pack["prep_micro"],
                        pack["ds_micro"],
                        pack["prep_sub"],
                        bad_mac_map,
                        bad_sub_map,
                    )
                    sim_clean_full = simulate_exit_batch1(
                        s,
                        sch_code,
                        pack["prep_macro"],
                        pack["prep_micro"],
                        pack["ds_micro"],
                        pack["prep_sub"],
                        pack["macro_closed_at_micro_close"],
                        pack["sub_bars_in_micro"],
                    )
                    if sim_bad_full["exit_ts"] == sim_clean_full["exit_ts"] and sim_bad_full["ret_r"] == sim_clean_full["ret_r"]:
                        continue
                    if int(sim_bad_full["exit_ts"]) >= last_ts:
                        continue
                    neg_checked += 1
                    cut_ts = int(sim_bad_full["exit_ts"]) + sec_u
                    ds_M_c, ds_m_c, pM_c, pm_c, mp_c, _ = core.load_pair_data(
                        sym, mtf, utf, data_cutoff=cut_ts, enable_live_tail=True
                    )
                    sigs_c, _ = core.generate_d3_minimal_combo_signals(
                        pM_c, pm_c, ds_M_c, ds_m_c, mp_c, mtf, utf, symbol=sym, tick_size=tick
                    )
                    by_key = {(int(x["entry_ts"]), int(x["side"])): x for x in sigs_c}
                    k = (int(s["entry_ts"]), int(s["side"]))
                    if k not in by_key:
                        neg_caught += 1
                        break
                    ds_s_c = core.load_bars(sym, sub_tf, data_cutoff=cut_ts)
                    ps_c = core.prepare_series(ds_s_c, include_long_mas=False)
                    bad_mac_c, bad_sub_c = build_causal_alignment_maps(
                        ds_M_c,
                        ds_m_c,
                        ds_s_c,
                        mtf,
                        utf,
                        sub_tf,
                        shift_macro_lookahead=1,
                        shift_sub_lookahead=1,
                    )
                    sim_bad_cut = simulate_exit_batch1(
                        by_key[k], sch_code, pM_c, pm_c, ds_m_c, ps_c, bad_mac_c, bad_sub_c
                    )
                    if any(sim_bad_cut[f] != sim_bad_full[f] for f in ("exit_ts", "exit_reason", "ret_r")):
                        neg_caught += 1
                        break
                if neg_caught >= 15:
                    break
            if neg_caught >= 15:
                break
        if neg_caught >= 15:
            break

    return {
        "anchored_exit_checked": checked,
        "anchored_exit_mismatches": mismatches,
        "mismatch_examples": mismatch_examples,
        "negative_mutation_checked": neg_checked,
        "negative_mutation_caught": neg_caught,
        "passed": (mismatches == 0) and (neg_caught > 0),
    }


def main() -> None:
    t0 = time.time()
    print(f"[Run 60] Loading 15 instruments x 5 pairs up to {DATA_CUTOFF}...", flush=True)

    # Cache sub_tf bar series per (symbol, sub_tf) so we only prepare each once
    sub_cache: dict[tuple[str, str], tuple[list[dict[str, Any]], dict[str, Any]]] = {}
    cached_data: dict[tuple[str, str, str], dict[str, Any]] = {}

    all_sims_by_scheme: dict[str, list[dict[str, Any]]] = {code: [] for code, _, _ in EXIT_SCHEMES}
    pair_sims_by_scheme: dict[str, dict[str, list[dict[str, Any]]]] = {
        code: defaultdict(list) for code, _, _ in EXIT_SCHEMES
    }

    # For baseline per-pair random & flip rows required by constitution #3
    baseline_flip_by_pair: dict[str, list[dict[str, Any]]] = defaultdict(list)
    baseline_env_by_pair: dict[str, list[tuple[str, float, list[tuple[int, int]], dict[str, Any], list[dict[str, Any]], int]]] = defaultdict(list)

    for code, cn_name, tick in core.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        tick_f = float(tick)
        for sub_tf in ("30m", "15m", "5m"):
            if (sym, sub_tf) not in sub_cache:
                ds_s = core.load_bars(sym, sub_tf, data_cutoff=DATA_CUTOFF)
                ps = core.prepare_series(ds_s, include_long_mas=False)
                sub_cache[(sym, sub_tf)] = (ds_s, ps)

        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            pk = f"{mtf}->{utf}"
            sub_tf = SUB_TF_MAP[utf]
            ds_s, ps = sub_cache[(sym, sub_tf)]
            ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(
                sym, mtf, utf, data_cutoff=DATA_CUTOFF, enable_live_tail=False
            )
            sigs, env_pool = core.generate_d3_minimal_combo_signals(
                pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick_f
            )
            mac_map, sub_map = build_causal_alignment_maps(ds_M, ds_m, ds_s, mtf, utf, sub_tf)
            cached_data[(sym, mtf, utf)] = {
                "ds_macro": ds_M,
                "ds_micro": ds_m,
                "prep_macro": pM,
                "prep_micro": pm,
                "ds_sub": ds_s,
                "prep_sub": ps,
                "signals": sigs,
                "env_pool": env_pool,
                "macro_closed_at_micro_close": mac_map,
                "sub_bars_in_micro": sub_map,
                "tick_size": tick_f,
            }

            for sch_code, _, _ in EXIT_SCHEMES:
                sims = [
                    simulate_exit_batch1(s, sch_code, pM, pm, ds_m, ps, mac_map, sub_map)
                    for s in sigs
                ]
                all_sims_by_scheme[sch_code].extend(sims)
                acc_pair = core.filter_portfolio_mode(
                    sims,
                    "Safe_Pyramiding",
                    small_min_stop_ticks=14.0,
                    skip_counter_river="all",
                )
                pair_sims_by_scheme[sch_code][pk].extend(acc_pair)
                if sch_code == "X-0":
                    flip_res = core.run_true_flip_baseline(
                        sigs, pm, ds_m, tick_size=tick_f, exit_mode="X2_stag48_unlim_runner", portfolio_mode="Safe_Pyramiding"
                    )
                    flip_s3 = core.filter_trades_by_gate(
                        flip_res["flipped_trades"], small_min_stop_ticks=14.0, skip_counter_river="all"
                    )
                    baseline_flip_by_pair[pk].extend(flip_s3)
                    baseline_env_by_pair[pk].append((sym, tick_f, env_pool, pm, ds_m, len(acc_pair)))

    print(f"[{time.time() - t0:5.1f}s] Running anchored truncation & negative lookahead checks...", flush=True)
    lookahead_audit = run_anchored_lookahead_verification(cached_data)
    if not lookahead_audit["passed"]:
        raise RuntimeError(f"Lookahead audit failed: {lookahead_audit}")
    print(
        f"[{time.time() - t0:5.1f}s] Lookahead audit PASSED: "
        f"checked={lookahead_audit['anchored_exit_checked']} mismatches={lookahead_audit['anchored_exit_mismatches']} "
        f"neg_caught={lookahead_audit['negative_mutation_caught']}/{lookahead_audit['negative_mutation_checked']}",
        flush=True,
    )

    # 1. Build S3_K1_Stop14t_NoCRAll accounts for each scheme (and lock X-0's 1,791 accepted entries for exact paired comparison)
    s3_account_trades: dict[str, list[dict[str, Any]]] = {}
    s3_account_heat: dict[str, dict[str, float]] = {}
    for sch_code, _, _ in EXIT_SCHEMES:
        acc, heat = core.filter_risk_budget_portfolio(
            all_sims_by_scheme[sch_code],
            scheme="A0_K1_1R",
            small_min_stop_ticks=14.0,
            skip_counter_river="all",
        )
        s3_account_trades[sch_code] = acc
        s3_account_heat[sch_code] = heat

    ref_mtm_dd = core.compute_comprehensive_metrics(
        s3_account_trades["X-0"], s3_account_heat["X-0"]
    )["mtm_dd_net2"]

    # Map every simulated trade by unique key (symbol, pair, entry_ts, side) for exact same-entry pairing
    def _tkey(t: dict[str, Any]) -> tuple[str, str, int, int]:
        return (
            str(t.get("sym") or t.get("symbol") or ""),
            str(t.get("pair") or ""),
            int(t.get("entry_open_ts") if "entry_open_ts" in t else t["entry_ts"]),
            int(t["side"]),
        )

    sim_lookup_by_scheme: dict[str, dict[tuple[str, str, int, int], dict[str, Any]]] = {
        sch_code: {_tkey(t): t for t in all_sims_by_scheme[sch_code]}
        for sch_code, _, _ in EXIT_SCHEMES
    }

    x0_fixed_keys = [_tkey(t) for t in s3_account_trades["X-0"]]
    fixed_x0_trades_by_scheme: dict[str, list[dict[str, Any]]] = {
        sch_code: [sim_lookup_by_scheme[sch_code][k] for k in x0_fixed_keys]
        for sch_code, _, _ in EXIT_SCHEMES
    }

    # Also all S3-gated signals (3,108 signals before K=1 slot competition)
    s3_gated_by_scheme: dict[str, list[dict[str, Any]]] = {
        sch_code: core.filter_trades_by_gate(
            all_sims_by_scheme[sch_code], small_min_stop_ticks=14.0, skip_counter_river="all"
        )
        for sch_code, _, _ in EXIT_SCHEMES
    }

    # Compute random baseline per pair for X-0
    by_pair_baseline: dict[str, Any] = {}
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        pk = f"{mtf}->{utf}"
        strat_m = core.compute_r_metrics(pair_sims_by_scheme["X-0"][pk])
        flip_m = core.compute_r_metrics(baseline_flip_by_pair[pk])
        # Aggregate 30 seeds across symbols for this pair
        n_seeds = 30
        seed_sums = [0.0] * n_seeds
        seed_cnts = [0] * n_seeds
        for sym, tick_f, env_pool, pm, ds_m, target_n in baseline_env_by_pair[pk]:
            if target_n <= 0 or not env_pool:
                continue
            r_sym = core.run_same_env_random_baseline(
                env_pool,
                pm,
                ds_m,
                target_n,
                0.0,
                0.0,
                portfolio_mode="Safe_Pyramiding",
                exit_mode="X2_stag48_unlim_runner",
                n_seeds=n_seeds,
                tick_size=tick_f,
                base_seed=1000,
            )
            for idx_s, sr in enumerate(r_sym["seed_results"]):
                seed_sums[idx_s] += float(sr["sumR"])
                seed_cnts[idx_s] += int(sr["n"])
        seed_avgs = [s / max(1, c) for s, c in zip(seed_sums, seed_cnts)]
        s_sorted = sorted(seed_sums)
        a_sorted = sorted(seed_avgs)
        m_avg = sum(seed_avgs) / n_seeds
        sd_avg = math.sqrt(sum((x - m_avg) ** 2 for x in seed_avgs) / max(1, n_seeds - 1))
        z_avg = (strat_m["avgR"] - m_avg) / sd_avg if sd_avg > 1e-9 else 0.0
        by_pair_baseline[pk] = {
            "strategy": strat_m,
            "flip": flip_m,
            "random": {
                "p50_sumR": round(s_sorted[n_seeds // 2], 2),
                "p50_avgR": round(a_sorted[n_seeds // 2], 3),
                "z_avgR": round(z_avg, 3),
            },
        }

    # Evaluate all schemes across:
    # A. Fixed X-0 S3 Entries (N=1,791) — Paired comparison (All & Changed-only)
    # B. All S3-Gated Signals (N=3,108) — Paired comparison (All & Changed-only)
    # C. Re-gated S3 Account (K=1) — MtM DD, Sharpe, Equal-DD Net2t
    # D. Breakdowns: Per-Pair, Unseen_7_Pure & Unseen_8_Run46, P1/P2/P3, True Flip
    scheme_evaluations: dict[str, Any] = {}
    account_summary: dict[str, Any] = {}

    for sch_code, sch_desc, sch_role in EXIT_SCHEMES:
        # C. Re-gated S3 Account metrics
        acc_m = core.compute_comprehensive_metrics(
            s3_account_trades[sch_code],
            s3_account_heat[sch_code],
            ref_mtm_dd=ref_mtm_dd,
        )
        acc_sub = compute_subset_net_metrics(s3_account_trades[sch_code])
        acc_m["net1t_sum_r"] = acc_sub["net1t_sum_r"]
        acc_m["net1t_avg_r"] = acc_sub["net1t_avg_r"]
        acc_m["gross_sum_r"] = acc_sub["gross_sum_r"]
        acc_m["avg_hold_bars"] = acc_sub["avg_hold_bars"]
        acc_m["dd_ratio_vs_x0"] = round(acc_m["mtm_dd_net2"] / max(ref_mtm_dd, 1e-9), 2)
        account_summary[sch_code] = acc_m

        # A. Fixed X-0 S3 Entries (1,791 trades)
        fixed_trades = fixed_x0_trades_by_scheme[sch_code]
        fixed_sub = compute_subset_net_metrics(fixed_trades)
        paired_fixed_all = compute_cluster_paired_stats(
            fixed_x0_trades_by_scheme["X-0"], fixed_trades, only_changed=False
        )
        paired_fixed_chg = compute_cluster_paired_stats(
            fixed_x0_trades_by_scheme["X-0"], fixed_trades, only_changed=True
        )

        # B. All S3-Gated Signals (3,108 signals)
        gated_trades = s3_gated_by_scheme[sch_code]
        gated_sub = compute_subset_net_metrics(gated_trades)
        paired_gated_all = compute_cluster_paired_stats(
            s3_gated_by_scheme["X-0"], gated_trades, only_changed=False
        )
        paired_gated_chg = compute_cluster_paired_stats(
            s3_gated_by_scheme["X-0"], gated_trades, only_changed=True
        )

        # D1. Per-pair paired diff on Fixed X-0 S3 Entries
        per_pair_fixed: dict[str, Any] = {}
        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            pk = f"{mtf}->{utf}"
            b_pk = [t for t in fixed_x0_trades_by_scheme["X-0"] if t["pair"] == pk]
            v_pk = [t for t in fixed_trades if t["pair"] == pk]
            sub_pk = compute_subset_net_metrics(v_pk)
            diff_pk = compute_cluster_paired_stats(b_pk, v_pk, only_changed=False)
            diff_pk_chg = compute_cluster_paired_stats(b_pk, v_pk, only_changed=True)
            per_pair_fixed[pk] = {
                **sub_pk,
                "diff_sum_r": diff_pk["diff_sum_r"],
                "diff_avg_r": diff_pk["diff_avg_r"],
                "z_all": diff_pk["z_score"],
                "n_changed": diff_pk_chg["n"],
                "z_changed": diff_pk_chg["z_score"],
            }

        # D2. Unseen symbols (7 Pure Unseen & 8 Run46 Unseen) on Fixed X-0 S3 Entries
        b_u7 = [t for t in fixed_x0_trades_by_scheme["X-0"] if t["sym"] in PURE_UNSEEN_7_SYMBOLS]
        v_u7 = [t for t in fixed_trades if t["sym"] in PURE_UNSEEN_7_SYMBOLS]
        u7_sub = compute_subset_net_metrics(v_u7)
        u7_diff_all = compute_cluster_paired_stats(b_u7, v_u7, only_changed=False)
        u7_diff_chg = compute_cluster_paired_stats(b_u7, v_u7, only_changed=True)

        b_u8 = [t for t in fixed_x0_trades_by_scheme["X-0"] if t["sym"] not in core.RUN46_SEEN_SYMBOLS]
        v_u8 = [t for t in fixed_trades if t["sym"] not in core.RUN46_SEEN_SYMBOLS]
        u8_sub = compute_subset_net_metrics(v_u8)
        u8_diff_all = compute_cluster_paired_stats(b_u8, v_u8, only_changed=False)
        u8_diff_chg = compute_cluster_paired_stats(b_u8, v_u8, only_changed=True)

        # D3. P1 / P2 / P3 time periods on Fixed X-0 S3 Entries
        by_period: dict[str, Any] = {}
        for p_tag in ("P1", "P2", "P3"):
            b_p = [t for t in fixed_x0_trades_by_scheme["X-0"] if period_label(int(t["entry_close_ts"])) == p_tag]
            v_p = [t for t in fixed_trades if period_label(int(t["entry_close_ts"])) == p_tag]
            p_sub = compute_subset_net_metrics(v_p)
            p_diff_all = compute_cluster_paired_stats(b_p, v_p, only_changed=False)
            p_diff_chg = compute_cluster_paired_stats(b_p, v_p, only_changed=True)
            by_period[p_tag] = {
                **p_sub,
                "diff_sum_r": p_diff_all["diff_sum_r"],
                "diff_avg_r": p_diff_all["diff_avg_r"],
                "z_all": p_diff_all["z_score"],
                "n_changed": p_diff_chg["n"],
                "z_changed": p_diff_chg["z_score"],
            }

        # D4. Same-bar True Flip under this exact exit scheme (on S3-gated signals)
        flip_sims_scheme: list[dict[str, Any]] = []
        for (sym, mtf, utf), pack in cached_data.items():
            for s in pack["signals"]:
                flip_s = {
                    **s,
                    "side": -int(s["side"]),
                    "sl_p": (float(s["entry_p"]) + float(s["risk"])) if (-int(s["side"])) == -1 else (float(s["entry_p"]) - float(s["risk"])),
                }
                flip_sims_scheme.append(
                    simulate_exit_batch1(
                        flip_s,
                        sch_code,
                        pack["prep_macro"],
                        pack["prep_micro"],
                        pack["ds_micro"],
                        pack["prep_sub"],
                        pack["macro_closed_at_micro_close"],
                        pack["sub_bars_in_micro"],
                    )
                )
        flip_acc_scheme, _ = core.filter_risk_budget_portfolio(
            flip_sims_scheme,
            scheme="A0_K1_1R",
            small_min_stop_ticks=14.0,
            skip_counter_river="all",
        )
        flip_sub = compute_subset_net_metrics(flip_acc_scheme)

        # Gate evaluation per D-17 & TEST_PLAN
        passes_gate = bool(
            sch_role == "candidate"
            and paired_fixed_chg["n"] >= 30
            and paired_fixed_chg["z_score"] >= 2.0
            and u7_diff_all["diff_sum_r"] > 0.0
            and by_period["P3"]["net2t_sum_r"] >= 0.0
            and acc_m["dd_ratio_vs_x0"] <= 1.20
        )

        scheme_evaluations[sch_code] = {
            "description": sch_desc,
            "role": sch_role,
            "account_s3": acc_m,
            "fixed_s3_entries": {
                **fixed_sub,
                "paired_all": paired_fixed_all,
                "paired_changed": paired_fixed_chg,
            },
            "all_s3_signals": {
                **gated_sub,
                "paired_all": paired_gated_all,
                "paired_changed": paired_gated_chg,
            },
            "per_pair_fixed": per_pair_fixed,
            "unseen_7_pure": {
                **u7_sub,
                "paired_all": u7_diff_all,
                "paired_changed": u7_diff_chg,
            },
            "unseen_8_run46": {
                **u8_sub,
                "paired_all": u8_diff_all,
                "paired_changed": u8_diff_chg,
            },
            "by_period_fixed": by_period,
            "true_flip_s3": flip_sub,
            "passes_d17_gate": passes_gate,
        }

    # 2. "砍掉的肥尾" (Top 20 largest winning trades in X-0 S3 account and what they become under each scheme)
    x0_sorted_winners = sorted(
        range(len(fixed_x0_trades_by_scheme["X-0"])),
        key=lambda idx: float(fixed_x0_trades_by_scheme["X-0"][idx]["ret_r_rounded4"]) - 2.0 * float(fixed_x0_trades_by_scheme["X-0"][idx]["cost_1t_r"]),
        reverse=True,
    )[:20]

    top20_fat_tail_rows: list[dict[str, Any]] = []
    top20_totals_by_scheme: dict[str, float] = {sch_code: 0.0 for sch_code, _, _ in EXIT_SCHEMES}

    for rank_idx, trade_idx in enumerate(x0_sorted_winners, start=1):
        t_x0 = fixed_x0_trades_by_scheme["X-0"][trade_idx]
        row: dict[str, Any] = {
            "rank": rank_idx,
            "sym": str(t_x0["sym"]).replace("KQ.i@", ""),
            "pair": str(t_x0["pair"]),
            "entry_time": str(t_x0["entry_time"])[:16],
            "side": "LONG" if int(t_x0["side"]) == 1 else "SHORT",
        }
        for sch_code, _, _ in EXIT_SCHEMES:
            t_v = fixed_x0_trades_by_scheme[sch_code][trade_idx]
            net2_v = round(float(t_v["ret_r_rounded4"]) - 2.0 * float(t_v["cost_1t_r"]), 2)
            row[sch_code] = f"{net2_v:+.2f}"
            row[f"{sch_code}_num"] = net2_v
            top20_totals_by_scheme[sch_code] += net2_v
        top20_fat_tail_rows.append(row)

    x0_top20_sum = round(top20_totals_by_scheme["X-0"], 2)
    top20_summary_by_scheme: dict[str, dict[str, float]] = {}
    for sch_code, _, _ in EXIT_SCHEMES:
        s_val = round(top20_totals_by_scheme[sch_code], 2)
        top20_summary_by_scheme[sch_code] = {
            "top20_sum_r": s_val,
            "diff_vs_x0_r": round(s_val - x0_top20_sum, 2),
        }

    # 3. Overlap between X-H10 and X-BRK on Fixed X-0 S3 Entries (1,791 trades) & All S3 Signals (3,108)
    def _compute_h10_brk_overlap(pool_by_scheme: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
        b_list = pool_by_scheme["X-0"]
        h10_list = pool_by_scheme["X-H10"]
        brk_list = pool_by_scheme["X-BRK"]
        h10_chg_idx = set()
        brk_chg_idx = set()
        same_exit_bar_idx = set()
        for idx, (b, h, k) in enumerate(zip(b_list, h10_list, brk_list)):
            h_changed = (int(h["exit_ts"]) != int(b["exit_ts"])) or (str(h["exit_reason"]) != str(b["exit_reason"]))
            k_changed = (int(k["exit_ts"]) != int(b["exit_ts"])) or (str(k["exit_reason"]) != str(b["exit_reason"]))
            if h_changed:
                h10_chg_idx.add(idx)
            if k_changed:
                brk_chg_idx.add(idx)
            if h_changed and k_changed and int(h["exit_ts"]) == int(k["exit_ts"]):
                same_exit_bar_idx.add(idx)
        both = h10_chg_idx & brk_chg_idx
        union = h10_chg_idx | brk_chg_idx
        return {
            "h10_changed_n": len(h10_chg_idx),
            "brk_changed_n": len(brk_chg_idx),
            "both_changed_n": len(both),
            "same_exit_bar_n": len(same_exit_bar_idx),
            "jaccard_pct": round(100.0 * len(both) / max(1, len(union)), 1),
            "pct_of_h10_in_brk": round(100.0 * len(both) / max(1, len(h10_chg_idx)), 1),
        }

    h10_brk_overlap = {
        "fixed_s3_1791": _compute_h10_brk_overlap(fixed_x0_trades_by_scheme),
        "all_s3_3108": _compute_h10_brk_overlap(s3_gated_by_scheme),
    }

    # 4. Machine Counter-Example Mining (Top 5 Positive Saves & Top 5 Counter-Examples per candidate exit)
    counter_examples: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for sch_code, _, sch_role in EXIT_SCHEMES:
        if sch_role != "candidate":
            continue
        changed_records: list[dict[str, Any]] = []
        for b, v in zip(fixed_x0_trades_by_scheme["X-0"], fixed_x0_trades_by_scheme[sch_code]):
            nb = round(float(b["ret_r_rounded4"]) - 2.0 * float(b["cost_1t_r"]), 2)
            nv = round(float(v["ret_r_rounded4"]) - 2.0 * float(v["cost_1t_r"]), 2)
            diff_r = round(nv - nb, 2)
            if abs(diff_r) > 1e-9 or int(b["exit_ts"]) != int(v["exit_ts"]):
                changed_records.append({
                    "sym": str(b["sym"]),
                    "pair": str(b["pair"]),
                    "side": int(b["side"]),
                    "entry_time": str(b["entry_time"]),
                    "x0_exit_time": str(b["exit_time"]),
                    "x0_exit_reason": str(b["exit_reason"]),
                    "x0_net2t_r": nb,
                    "var_exit_time": str(v["exit_time"]),
                    "var_exit_reason": str(v["exit_reason"]),
                    "var_net2t_r": nv,
                    "diff_net2t_r": diff_r,
                })
        pos_top5 = sorted([r for r in changed_records if r["diff_net2t_r"] > 0], key=lambda x: x["diff_net2t_r"], reverse=True)[:5]
        neg_top5 = sorted([r for r in changed_records if r["diff_net2t_r"] < 0], key=lambda x: x["diff_net2t_r"])[:5]
        counter_examples[sch_code] = {
            "top5_positive_saves": pos_top5,
            "top5_counter_examples_chopped": neg_top5,
        }

    (HERE / "counter_examples.json").write_text(
        json.dumps(counter_examples, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 5. Build structured sections for deterministic Markdown report generation via core.write_json_and_report
    paired_summary_rows: list[dict[str, Any]] = []
    for sch_code, sch_desc, sch_role in EXIT_SCHEMES:
        ev = scheme_evaluations[sch_code]
        fx = ev["fixed_s3_entries"]
        pa = fx["paired_all"]
        pc = fx["paired_changed"]
        u7 = ev["unseen_7_pure"]["paired_all"]
        p3 = ev["by_period_fixed"]["P3"]
        acc = ev["account_s3"]
        paired_summary_rows.append({
            "scheme": sch_code,
            "n_total": fx["n"],
            "net1t_sum": f"{fx['net1t_sum_r']:+.2f}",
            "net2t_sum": f"{fx['net2t_sum_r']:+.2f}",
            "net2t_avg": f"{fx['net2t_avg_r']:+.3f}",
            "hold_bars": f"{fx['avg_hold_bars']:.1f}",
            "diff_all_sum": f"{pa['diff_sum_r']:+.2f}",
            "z_all": f"{pa['z_score']:+.2f}",
            "n_chg": pc["n"],
            "n_imp_wor": f"{pc['n_improved']}/{pc['n_worsened']}",
            "diff_chg_avg": f"{pc['diff_avg_r']:+.3f}",
            "z_chg": f"{pc['z_score']:+.2f}",
            "u7_diff": f"{u7['diff_sum_r']:+.2f}",
            "p3_diff": f"{p3['diff_sum_r']:+.2f}",
            "dd_ratio": f"{acc['dd_ratio_vs_x0']:.2f}",
            "gate": "PASS" if ev["passes_d17_gate"] else ("REF" if sch_role == "reference" else ("BASE" if sch_role == "baseline" else "FAIL")),
        })

    all_s3_signals_rows: list[dict[str, Any]] = []
    for sch_code, _, _ in EXIT_SCHEMES:
        ev = scheme_evaluations[sch_code]
        gs = ev["all_s3_signals"]
        pa = gs["paired_all"]
        pc = gs["paired_changed"]
        fl = ev["true_flip_s3"]
        all_s3_signals_rows.append({
            "scheme": sch_code,
            "n": gs["n"],
            "net1t_sum": f"{gs['net1t_sum_r']:+.2f}",
            "net2t_sum": f"{gs['net2t_sum_r']:+.2f}",
            "net2t_avg": f"{gs['net2t_avg_r']:+.3f}",
            "diff_sum": f"{pa['diff_sum_r']:+.2f}",
            "z_all": f"{pa['z_score']:+.2f}",
            "n_chg": pc["n"],
            "diff_chg_avg": f"{pc['diff_avg_r']:+.3f}",
            "z_chg": f"{pc['z_score']:+.2f}",
            "flip_net2t_sum": f"{fl['net2t_sum_r']:+.2f}",
            "flip_net2t_avg": f"{fl['net2t_avg_r']:+.3f}",
        })

    per_pair_rows: list[dict[str, Any]] = []
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        pk = f"{mtf}->{utf}"
        row_p: dict[str, Any] = {
            "pair": pk,
            "n": scheme_evaluations["X-0"]["per_pair_fixed"][pk]["n"],
        }
        for sch_code, _, _ in EXIT_SCHEMES:
            pm = scheme_evaluations[sch_code]["per_pair_fixed"][pk]
            row_p[sch_code] = f"{pm['net2t_sum_r']:+.2f} ({pm['diff_sum_r']:+.2f})"
        per_pair_rows.append(row_p)

    period_unseen_rows: list[dict[str, Any]] = []
    for sch_code, _, _ in EXIT_SCHEMES:
        ev = scheme_evaluations[sch_code]
        p1 = ev["by_period_fixed"]["P1"]
        p2 = ev["by_period_fixed"]["P2"]
        p3 = ev["by_period_fixed"]["P3"]
        u7 = ev["unseen_7_pure"]
        u8 = ev["unseen_8_run46"]
        period_unseen_rows.append({
            "scheme": sch_code,
            "p1": f"{p1['net2t_sum_r']:+.2f} ({p1['diff_sum_r']:+.2f})",
            "p2": f"{p2['net2t_sum_r']:+.2f} ({p2['diff_sum_r']:+.2f})",
            "p3": f"{p3['net2t_sum_r']:+.2f} ({p3['diff_sum_r']:+.2f})",
            "u7_sum": f"{u7['net2t_sum_r']:+.2f} ({u7['paired_all']['diff_sum_r']:+.2f}, z={u7['paired_changed']['z_score']:+.2f})",
            "u8_sum": f"{u8['net2t_sum_r']:+.2f} ({u8['paired_all']['diff_sum_r']:+.2f}, z={u8['paired_changed']['z_score']:+.2f})",
        })

    # Add summary total row to top20_fat_tail_rows
    top20_table_rows = list(top20_fat_tail_rows)
    total_row: dict[str, Any] = {
        "rank": "TOTAL_20",
        "sym": "ALL_TOP20",
        "pair": "ALL",
        "entry_time": "SUM (Δ vs X-0)",
        "side": "BOTH",
    }
    for sch_code, _, _ in EXIT_SCHEMES:
        tsum = top20_summary_by_scheme[sch_code]["top20_sum_r"]
        tdiff = top20_summary_by_scheme[sch_code]["diff_vs_x0_r"]
        total_row[sch_code] = f"{tsum:+.2f} ({tdiff:+.2f})"
    top20_table_rows.append(total_row)

    ov_f = h10_brk_overlap["fixed_s3_1791"]
    ov_a = h10_brk_overlap["all_s3_3108"]

    sections: list[dict[str, Any]] = [
        {
            "heading": "Batch 1 Declaration & Anti-Lookahead Pre-Flight Check",
            "bullets": [
                f"本批共测试 8 条离场规则（对照基线 `X-0` 不计入检验次数；其中 `X-T48`、`X-T96` 共 2 条为纯时间参照尺，即使过线也不进实盘；实际候选共 6 条：`X-CH3`、`X-M20`、`X-H10`、`X-H11`、`X-H12`、`X-BRK`）。",
                f"所有参数严格执行 `knowledge/TEST_PLAN_2026-11-10.md` 预登记原样版本，跑前 0 调参、跑后 0 改参；数据截点钉死 `{DATA_CUTOFF}`。",
                f"防偷看锚定截断核验（`anchored_check`）：抽样核验 `{lookahead_audit['anchored_exit_checked']}` 笔交易离场时刻截断（`enable_live_tail=True`），离场时间、原因与 R 值不一致笔数 = `{lookahead_audit['anchored_exit_mismatches']}`。",
                f"反向错位变异检验（`negative_mutation_check`）：将大小周期与小一级周期映射故意前移 1 根制造偷看，在 `{lookahead_audit['negative_mutation_checked']}` 笔受影响信号中捕获 `{lookahead_audit['negative_mutation_caught']}` 笔不一致，防偷看测试有效。",
            ],
        },
        {
            "heading": "1. 固定 X-0 实盘账户入场集合（N=1791 笔）同信号逐笔配对检验（主裁判表）",
            "table": {
                "columns": [
                    ("scheme", "Scheme"),
                    ("n_total", "N"),
                    ("net1t_sum", "Net-1t SumR"),
                    ("net2t_sum", "Net-2t SumR"),
                    ("net2t_avg", "Net-2t AvgR"),
                    ("hold_bars", "Avg Bars"),
                    ("diff_all_sum", "ΔSumR (All)"),
                    ("z_all", "z (All)"),
                    ("n_chg", "N_Changed"),
                    ("n_imp_wor", "Imp/Wor"),
                    ("diff_chg_avg", "ΔAvgR (Chg)"),
                    ("z_chg", "z (Chg)"),
                    ("u7_diff", "Unseen7 ΔR"),
                    ("p3_diff", "P3 ΔR"),
                    ("dd_ratio", "DD Ratio"),
                    ("gate", "D-17 Gate"),
                ],
                "rows": paired_summary_rows,
            },
        },
        {
            "heading": "2. 全量 S3 合格信号池（N=3108 笔，不经 K=1 占仓）逐笔配对与同点反手（True Flip）",
            "table": {
                "columns": [
                    ("scheme", "Scheme"),
                    ("n", "N_Signals"),
                    ("net1t_sum", "Net-1t SumR"),
                    ("net2t_sum", "Net-2t SumR"),
                    ("net2t_avg", "Net-2t AvgR"),
                    ("diff_sum", "ΔSumR vs X-0"),
                    ("z_all", "z (All)"),
                    ("n_chg", "N_Changed"),
                    ("diff_chg_avg", "ΔAvgR (Chg)"),
                    ("z_chg", "z (Chg)"),
                    ("flip_net2t_sum", "Flip S3 Net-2t SumR"),
                    ("flip_net2t_avg", "Flip S3 Net-2t AvgR"),
                ],
                "rows": all_s3_signals_rows,
            },
        },
        {
            "heading": "3. 按周期对拆解（Fixed S3 N=1791 · Net-2t SumR 及相对 X-0 差值 ΔR）",
            "table": {
                "columns": [
                    ("pair", "Pair"),
                    ("n", "N"),
                    ("X-0", "X-0"),
                    ("X-T48", "X-T48"),
                    ("X-T96", "X-T96"),
                    ("X-CH3", "X-CH3"),
                    ("X-M20", "X-M20"),
                    ("X-H10", "X-H10"),
                    ("X-H11", "X-H11"),
                    ("X-H12", "X-H12"),
                    ("X-BRK", "X-BRK"),
                ],
                "rows": per_pair_rows,
            },
        },
        {
            "heading": "4. P1 / P2 / P3 三段时间切分与未参与设计品种（Unseen 7 & Unseen 8）表现",
            "table": {
                "columns": [
                    ("scheme", "Scheme"),
                    ("p1", "P1 (<2025-06-01) Net2t (ΔR)"),
                    ("p2", "P2 (2025-06-01~2026-07-01) Net2t (ΔR)"),
                    ("p3", "P3 (>=2026-07-01) Net2t (ΔR)"),
                    ("u7_sum", "Pure Unseen 7 (Ex-sn) Net2t (ΔR, z_chg)"),
                    ("u8_sum", "Run46 Unseen 8 Net2t (ΔR, z_chg)"),
                ],
                "rows": period_unseen_rows,
            },
        },
        {
            "heading": "5. 砍掉的肥尾专表：基线 X-0 盈利最大的前 20 笔交易在各离场下的 Net-2t R",
            "table": {
                "columns": [
                    ("rank", "Rank"),
                    ("sym", "Symbol"),
                    ("pair", "Pair"),
                    ("entry_time", "Entry Time"),
                    ("side", "Side"),
                    ("X-0", "X-0"),
                    ("X-T48", "X-T48"),
                    ("X-T96", "X-T96"),
                    ("X-CH3", "X-CH3"),
                    ("X-M20", "X-M20"),
                    ("X-H10", "X-H10"),
                    ("X-H11", "X-H11"),
                    ("X-H12", "X-H12"),
                    ("X-BRK", "X-BRK"),
                ],
                "rows": top20_table_rows,
            },
        },
        {
            "heading": "6. X-H10（小周期高潮乖离站回 MA5）与 X-BRK（浮盈>=2R休市前平仓）改判重叠度分析",
            "bullets": [
                f"在固定 S3 账户 `1791` 笔交易中：`X-H10` 改判 `{ov_f['h10_changed_n']}` 笔，`X-BRK` 改判 `{ov_f['brk_changed_n']}` 笔，两者共同改判 `{ov_f['both_changed_n']}` 笔（占 `X-H10` 改判数的 `{ov_f['pct_of_h10_in_brk']}%`，Jaccard 重叠率 `{ov_f['jaccard_pct']}%`），在同一根 K 线同时平仓的有 `{ov_f['same_exit_bar_n']}` 笔。",
                f"在全量 S3 合格信号池 `3108` 笔中：`X-H10` 改判 `{ov_a['h10_changed_n']}` 笔，`X-BRK` 改判 `{ov_a['brk_changed_n']}` 笔，两者共同改判 `{ov_a['both_changed_n']}` 笔（占 `X-H10` 改判数的 `{ov_a['pct_of_h10_in_brk']}%`，Jaccard 重叠率 `{ov_a['jaccard_pct']}%`），在同一根 K 线同时平仓的有 `{ov_a['same_exit_bar_n']}` 笔。",
            ],
        },
    ]

    result_json: dict[str, Any] = {
        "title": "Run 60: 第一批离场假说（8 条）全历史逐笔配对、账户盯市回撤与肥尾损耗检验报告",
        "batch_info": {
            "batch_number": 1,
            "total_schemes_tested": 8,
            "reference_rulers_count": 2,
            "candidate_hypotheses_count": 6,
            "fixed_ s3_baseline_n": 1791,
            "all_s3_signals_n": 3108,
        },
        "manifest": core.build_core_manifest(DATA_CUTOFF),
        "lookahead_audit": lookahead_audit,
        "account_summary": account_summary,
        "by_pair": by_pair_baseline,
        "scheme_evaluations": scheme_evaluations,
        "top20_fat_tail_rows": top20_fat_tail_rows,
        "top20_summary_by_scheme": top20_summary_by_scheme,
        "h10_brk_overlap": h10_brk_overlap,
        "counter_examples_summary": counter_examples,
        "sections": sections,
    }

    core.write_json_and_report(
        result_json=result_json,
        json_path=HERE / "results.json",
        report_path=HERE / "report.md",
    )
    print(f"[{time.time() - t0:5.1f}s] Run 60 finished. Saved results.json, report.md, counter_examples.json.", flush=True)


if __name__ == "__main__":
    main()
