#!/usr/bin/env python3
"""
Run 66: 最终组合检验 —— 三策略独立分仓 (Run 48 + P-G120 + P-H05) × 三种统一离场 (X-0 / X-CH3 / X-M20) × 总风险封顶对比 (不封顶 vs 封顶 7 笔)
========================================================================================================================================
严格遵循 AGENTS.md 宪法、knowledge/DECISIONS.md (D-17, D-18, D-19, D-20, D-36) 与 knowledge/TEST_PLAN_2026-11-10.md：
1. 基于冻结的公共核心 `e08_backtest/core_v1` (v1.0.0)，钉死同一数据截点 `DATA_CUTOFF = "2026-11-10T15:00:00+08:00"`，全程扣 2 tick 往返成本（同时报 1 tick）。
2. 本轮预登记声明（按 D-20 严格只跑预登记的 6 组候选账户，不加别的，对照基线 `REF_R48_X0`）：
   - 策略组固定为前 3 批全部过关的 3 个策略分仓组合：`Run 48` + `P-G120` (`120m` 单图三档齿轮) + `P-H05` (深扇区 `(1.75, 2.50]` `Min3_5MA` 独立子策略)，各策略独立管理单品种 `K=1` 槽位（每笔 `1.0R`）。
   - 离场规则在组合内三策略统一切换为以下三者之一（100% 沿用 Run 60 原参数，0 调参）：
     * `X-0`   : 现役离场 (`X2_stag48_unlim_runner`：`+2R` 平半仓 + 保本移至 `+0.3R` + `+3R` 后微周期 `C & MA5` 反穿 `MA20` 平剩余半仓 + 48 根未达 `2R` 滞涨平仓)
     * `X-CH3` : 宽吊灯止损 (`No_Half_Scale`：不平半仓；最高浮盈 `>=3R` 后止损 = 最有利价 `∓ 3×ATR` 只朝有利方向移动；48 根未达 `2R` 滞涨平仓)
     * `X-M20` : 大周期 MA20 反穿离场 (`No_Half_Scale`：不平半仓；最高浮盈 `>=2R` 后已收盘大周期 K 收在大周期 `MA20` 反向一侧即平仓；48 根未达 `2R` 滞涨平仓)
   - 总风险封顶方式（每种离场各报 2 个账户，共 `3 × 2 = 6` 组）：
     * `Uncapped` (`不封顶`)   : 各策略自身单品种 `K=1`，跨策略总未保本仓位数不设上限
     * `Cap7`     (`封顶 7 笔`) : 各策略自身单品种 `K=1`，且全账户同时在途未保本仓位 `<= 7` 笔（`= 7.0R`，等于现役 `Run 48` 单独历史最高并发未保本峰值，按收盘时间戳先到先得）
3. 必报完备指标：
   - 笔数 `N`、扣 1 tick 净 R、扣 2 tick 净 R、单笔均值 ± (品种, 周) 聚类 SE、相对 `Run 48 (X-0)` 净增量 `ΔR` 及聚类 `z`
   - 账户回撤（同时报告 **逐日盯市回撤 `MtM DD`** 与 **已平仓权益回撤 `Closed DD`**）
   - 同等回撤下净 R（按 D-18 分别缩放到与 `Run 48 (X-0)` 相同的 `MtM DD = 45.13R` 与 `Closed DD = 47.43R`）
   - 全账户同时未保本峰值（`Peak Un-breakeven Positions`）与数据末尾仍未平仓笔数（`Open at Data End`）
   - 三段时期表现：`P1 (<2025-06-01)`、`P2 (2025-06-01~2026-07-01)`、`P3 (>=2026-07-01)`
   - 未参与设计品种表现：`Global Unseen 3 (DCE.lh, SHFE.ao, SHFE.br)`、`H09 Unseen 7`、`H05 Unseen 6 (Ex-lc)`、`Pure Unseen 7 (Run48 Ex-sn)`
   - 逐年表现（`2021` ~ `2026`）与组合内三策略各自贡献拆解
   - 同时输出“各策略按当前离场独立做单品种 K=1 占仓（实盘真实执行口径）”与“固定 X-0 的 K=1 入场集合仅替换离场（Run 61 配对复验口径）”双口径结果供交叉核对。
"""
from __future__ import annotations

import bisect
from collections import defaultdict
import datetime as dt
import json
import math
import random
import sys
import time
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import e08_backtest.core_v1 as core  # noqa: E402

DATA_CUTOFF = "2026-11-10T15:00:00+08:00"
CUT_2025_06 = int(dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc).timestamp())
CUT_2026_07 = int(dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc).timestamp())
N_RANDOM_SEEDS = 200

PURE_UNSEEN_7_RUN48 = {
    "KQ.i@CZCE.SH", "KQ.i@DCE.lh", "KQ.i@GFEX.lc", "KQ.i@INE.sc",
    "KQ.i@SHFE.ao", "KQ.i@SHFE.br", "KQ.i@SHFE.ni",
}
H09_SEEN_8_CODES = {"CFFEX.IM", "DCE.p", "SHFE.sn", "GFEX.lc", "CZCE.SH", "SHFE.ni", "CZCE.SA", "INE.sc"}
H09_UNSEEN_7_SYMS = {f"KQ.i@{c}" for c, _n, _t in core.UNIVERSE_INSTRUMENTS if c not in H09_SEEN_8_CODES}
H05_UNSEEN_6_EX_LC_SYMS = PURE_UNSEEN_7_RUN48 - {"KQ.i@GFEX.lc"}
GLOBAL_STRICT_UNSEEN_3_SYMS = H09_UNSEEN_7_SYMS & PURE_UNSEEN_7_RUN48  # DCE.lh, SHFE.ao, SHFE.br


def period_label(ts: int) -> str:
    if ts < CUT_2025_06:
        return "P1"
    if ts < CUT_2026_07:
        return "P2"
    return "P3"


def year_label(ts: int) -> str:
    return str(dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).year)


# ==============================================================================
# 一、P-G120 (Run 56 原参数 120m 单图三档齿轮) 与 P-H05 (Run 62/64 深扇区独立子策略)
# ==============================================================================
def ensure_extra_mas(prep: dict[str, Any], periods: tuple[int, ...] = (50, 600)) -> None:
    core.ensure_long_mas(prep, periods)


def true_local_bend(series: list[float | None], i: int, direction: int, lookback: int = 6) -> tuple[int, float] | None:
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


def check_gear_turn_sync(M: dict[int, list[float | None]], idx: int, side: int, pb_ps: tuple[int, ...], min_depth: float = 0.22) -> bool:
    bends: dict[int, tuple[int, float]] = {}
    for p in pb_ps:
        b = true_local_bend(M[p], idx, side, lookback=6)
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


def compute_single_chart_river_state(prep: dict[str, Any], idx: int, side: int) -> str:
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


def eval_single_chart_gear(
    prep: dict[str, Any],
    idx: int,
    side: int,
    gear: int,
) -> tuple[bool, dict[str, Any]]:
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

    c2_aligned = False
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

    rv_state = compute_single_chart_river_state(prep, idx, side)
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

    trig_sync = (pb_spread <= 1.00) and check_gear_turn_sync(M, idx, side, pb_ps) and candle_dir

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
        "open_dist_c0": round(open_dist_c0, 3),
        "close_dist_c0": round(close_dist_c0, 3),
        "body_atr": round(body, 3),
        "river_state": rv_state,
    }


def generate_single_chart_gear_signals(
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    code: str,
    sector: str,
    tick_size: float,
    enabled_gears: tuple[int, ...] = (2, 3, 1),
) -> list[dict[str, Any]]:
    n = prep["n"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    trades: list[dict[str, Any]] = []
    last_idx = -999

    for idx in range(65, n - 1):
        if not prep["valid"][idx]:
            continue
        at = A[idx]
        if at is None or at <= 0:
            continue
        om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
        if hm <= lm:
            continue
        if idx - last_idx < 6:
            continue
        side = 1 if cm > om else (-1 if cm < om else 0)
        if side == 0:
            continue

        matched_info = None
        for g in enabled_gears:
            ok, info = eval_single_chart_gear(prep, idx, side, g)
            if ok:
                matched_info = info
                break

        if matched_info is not None:
            prev_hm, prev_lm = H[idx - 1], L[idx - 1]
            entry_p = cm
            sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
            risk = max(abs(entry_p - sl_p), 0.5 * at)
            last_idx = idx
            trades.append({
                "sym": sym,
                "symbol": sym,
                "code": code,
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
            })
    return trades


def check_minimal_3param_5ma_upper(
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

    signed_dist_m20 = side * (cm - M_micro[20][idx_m]) / at
    return 1.200001 <= signed_dist_m20 <= upper_bound


def generate_eh05_deep_fan_only_signals(
    pM: dict[str, Any],
    pm: dict[str, Any],
    ds_M: list[dict[str, Any]],
    ds_m: list[dict[str, Any]],
    mp: dict[int, list[int]],
    mtf: str,
    utf: str,
    sym: str,
    code: str,
    sector: str,
    tick_size: float,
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

    def _scan_scheme(scheme_code: str) -> list[dict[str, Any]]:
        trades: list[dict[str, Any]] = []
        last_micro_idx = -999
        for T in range(warmup, n_macro - 1):
            at_M = A_macro[T]
            if at_M is None or at_M <= 0:
                continue
            if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
                continue
            if any(M_macro[p][T - 5] is None for p in (10, 20, 35, 60)):
                continue

            m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (
                M_macro[3][T], M_macro[5][T], M_macro[10][T], M_macro[20][T], M_macro[35][T], M_macro[60][T]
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

            d5_recent = side * (m20_M - M_macro[20][T - 5]) / at_M if T >= 10 and M_macro[20][T - 5] is not None else slope_m20
            d5_prior = side * (M_macro[20][T - 5] - M_macro[20][T - 10]) / at_M if T >= 10 and M_macro[20][T - 10] is not None else slope_m20
            true_trend_accel = abs(d5_recent - d5_prior)

            std_m20_ok = (slope_m20 > 0.05) and (curvature_m20 >= -0.15) and (fan_spread <= 3.5) and (true_trend_accel <= 1.2)

            slope_m35_5 = side * (m35_M - M_macro[35][T - 5]) / at_M
            spread_20_35_now = side * (m20_M - m35_M) / at_M
            m35_carrier_ok = (
                (slope_m35_5 >= 0.25)
                and (spread_20_35_now >= 0.35)
                and (slope_m20 > -0.10)
                and (fan_spread <= 3.5)
                and (true_trend_accel <= 1.2)
            )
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
                max_cross = 2 if is_m35_unlock_branch else 1
                if cross_cnt > max_cross:
                    continue

            bars_m_inside = mp.get(T + 1, [])
            if not bars_m_inside:
                continue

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
                if hm - lm <= 0:
                    continue
                prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
                m3_m, m5_m, m10_m, m20_m = M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m]

                if is_m35_unlock_branch:
                    if side * (cm - m20_M) < -0.05 * at_M:
                        continue
                    if side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M < -0.03:
                        continue

                if side == -1:
                    touch_legacy = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                    touch_bounded = touch_legacy and (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
                else:
                    touch_legacy = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                    touch_bounded = touch_legacy and (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
                if not touch_bounded:
                    continue

                signed_dist_m20 = side * (cm - m20_m) / at_m
                signed_dist_m10 = side * (cm - m10_m) / at_m
                is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
                if side == -1:
                    std_sync_trig = is_converged and core.check_true_turn_sync(M_micro, idx_m, side) and (cm < om) and (cm < m5_m)
                else:
                    std_sync_trig = is_converged and core.check_true_turn_sync(M_micro, idx_m, side) and (cm > om) and (cm > m5_m)

                s3_base_ok = (-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0)
                trig_base = s3_base_ok and std_sync_trig

                trig_min3 = False
                if not trig_base:
                    if scheme_code == "E-H05":
                        trig_min3 = check_minimal_3param_5ma_upper(M_micro, C_micro, O_micro, A_micro, idx_m, side, 2.50)
                    else:
                        trig_min3 = core.check_minimal_3param_5ma(
                            M_micro, C_micro, O_micro, A_micro, idx_m, side, strict_deep_fan=True
                        )

                if trig_base or trig_min3:
                    entry_p = C_micro[idx_m]
                    sl_p = (max(H_micro[idx_m], prev_hm) + tick_size) if side == -1 else (min(L_micro[idx_m], prev_lm) - tick_size)
                    risk = max(abs(entry_p - sl_p), 0.5 * (A_micro[idx_m] or at_m))
                    rv = core.compute_macro_river_state(pM, T, side)
                    trades.append({
                        "sym": sym,
                        "symbol": sym,
                        "code": code,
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
                        "pair": f"{mtf}->{utf}",
                        "branch": "D1_Ext_250" if (trig_min3 and signed_dist_m20 > 1.75) else ("Min3_5MA" if trig_min3 else "L0_Base"),
                        "dist_m20": round(signed_dist_m20, 3),
                        **rv,
                    })
                    last_micro_idx = idx_m
                    break
        return trades

    e0_sigs = _scan_scheme("E-0")
    eh05_sigs = _scan_scheme("E-H05")
    e0_keys = {(int(s["entry_idx"]), int(s["side"])) for s in e0_sigs}
    return [s for s in eh05_sigs if (int(s["entry_idx"]), int(s["side"])) not in e0_keys]


# ==============================================================================
# 二、三种统一离场模拟器 (`X-0`, `X-CH3`, `X-M20`) —— 与 Run 60 / Run 61 100% 逐笔一致
# ==============================================================================
def build_macro_closed_index_map(ds_macro: list[dict[str, Any]], ds_micro: list[dict[str, Any]], mtf: str, utf: str) -> list[int]:
    """对每根小周期 K 线 `i`（收盘时刻 `open_ts + sec_micro`），返回当时最近一根已收盘大周期 K 线的下标 `T_c`。"""
    sec_M = core.TF_SECONDS[mtf]
    sec_m = core.TF_SECONDS[utf]
    macro_closes = [int(b["time"]) + sec_M for b in ds_macro]
    out: list[int] = []
    for b_m in ds_micro:
        m_close = int(b_m["time"]) + sec_m
        idx_c = bisect.bisect_right(macro_closes, m_close) - 1
        out.append(idx_c)
    return out


def simulate_exit_unified(
    tr: dict[str, Any],
    scheme: str,
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    macro_closed_at_micro_close: list[int],
    lookahead_offset: int = 0,
) -> dict[str, Any]:
    """
    在 `X-0`、`X-CH3`、`X-M20` 下模拟单笔信号 `tr`（与 Run 60 `simulate_exit_batch1` 及 Run 61 `my_exit` 100% 一致）。
    """
    if scheme == "X-0" and lookahead_offset == 0:
        res = core.simulate_exit_x2(
            tr, prep_micro, ds_micro, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner", intrabar_mode="causal_ohlc"
        )
        res["hold_bars"] = int(res["exit_idx"]) - int(res["entry_idx"])
        res["open_at_data_end"] = False
        return res

    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    A_m = prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

    side = int(tr["side"])
    entry_idx = int(tr["entry_idx"])
    entry_p = float(tr["entry_p"])
    risk = float(tr["risk"])
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)

    micro_tf = str(tr.get("micro_tf") or "60m")
    tf_sec = core.TF_SECONDS.get(micro_tf, 3600)

    sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "open_at_data_end"
    exited = False

    eod_cum_r: dict[str, float] = {}
    if 0 <= entry_idx < len(ds_micro):
        entry_day = dt.datetime.fromtimestamp(
            int(ds_micro[entry_idx]["time"]) + tf_sec, tz=dt.timezone.utc
        ).strftime("%Y-%m-%d")
        eod_cum_r[entry_day] = 0.0

    for cur_i in range(entry_idx + 1, n_micro):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        day_str = dt.datetime.fromtimestamp(int(ds_micro[cur_i]["time"]) + tf_sec, tz=dt.timezone.utc).strftime("%Y-%m-%d")

        # 1. 跳空止损
        if (side == -1 and om >= sl_p) or (side == 1 and om <= sl_p):
            final_exit_p = om
            final_exit_idx = cur_i
            exit_reason = "sl_gap"
            exited = True
            break

        # 2. 盘中常规止损
        if (side == -1 and hm >= sl_p) or (side == 1 and lm <= sl_p):
            final_exit_p = sl_p
            final_exit_idx = cur_i
            exit_reason = "sl_normal"
            exited = True
            break

        # 3. 更新最大浮盈 MFE
        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav

        bars_held = cur_i - entry_idx

        if scheme == "X-CH3":
            q_i = min(n_micro - 1, cur_i + lookahead_offset)
            at_cur = A_m[q_i]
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
                        exit_reason = "sl_intrabar_retrace"
                        exited = True
                        break
                    sl_p = new_sl
            final_exit_p = cm
            final_exit_idx = cur_i
            if best_fav < 2.0 * risk and bars_held >= 48:
                exit_reason = "stagnant_no2r_48"
                exited = True
                break
            eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
            continue

        if scheme == "X-M20":
            if best_fav >= 2.0 * risk:
                T_c = min(prep_macro["n"] - 1, macro_closed_at_micro_close[cur_i] + lookahead_offset)
                if 0 <= T_c < prep_macro["n"] and prep_macro["valid"][T_c]:
                    m20_M = prep_macro["M"][20][T_c]
                    c_M = prep_macro["C"][T_c]
                    if m20_M is not None:
                        if (side == -1 and c_M > m20_M) or (side == 1 and c_M < m20_M):
                            final_exit_p = cm
                            final_exit_idx = cur_i
                            exit_reason = "macro_ma20_cross"
                            exited = True
                            break
            final_exit_p = cm
            final_exit_idx = cur_i
            if best_fav < 2.0 * risk and bars_held >= 48:
                exit_reason = "stagnant_no2r_48"
                exited = True
                break
            eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk
            continue

    pnl = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
    raw_ret_r = pnl / risk
    ret_r_rounded4 = round(raw_ret_r, 4)

    entry_open_ts = int(tr.get("entry_ts", ds_micro[entry_idx]["time"]))
    exit_open_ts = int(ds_micro[final_exit_idx]["time"])
    be_open_ts = int(ds_micro[breakeven_idx]["time"]) if breakeven_idx is not None else None

    entry_close_ts = entry_open_ts + tf_sec
    exit_close_ts = exit_open_ts + tf_sec
    breakeven_close_ts = (be_open_ts + tf_sec) if be_open_ts is not None else None

    tick_size = float(tr.get("tick_size") or 0.0)
    stop_ticks = max(risk / tick_size, 1.0) if tick_size > 0 else float(tr.get("stop_ticks") or 999.0)
    cost_1t_r = 1.0 / stop_ticks
    net_1tick_r = ret_r_rounded4 - cost_1t_r
    net_2tick_r = ret_r_rounded4 - 2.0 * cost_1t_r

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
            daily_net2t_delta[d_str] = dn2
            prev_val = cur_val

    return {
        **tr,
        "exit_idx": final_exit_idx,
        "exit_ts": exit_open_ts,
        "exit_time": ds_micro[final_exit_idx].get("source_time", ""),
        "entry_close_ts": entry_close_ts,
        "exit_close_ts": exit_close_ts,
        "breakeven_close_ts": breakeven_close_ts,
        "exit_p": final_exit_p,
        "exit_reason": exit_reason if exited else "open_at_data_end",
        "open_at_data_end": (not exited),
        "ret_r": raw_ret_r,
        "ret_r_rounded4": ret_r_rounded4,
        "mfe_r": round(best_fav / risk, 4),
        "stop_ticks": round(stop_ticks, 2),
        "cost_1t_r": round(cost_1t_r, 6),
        "net_1tick_r": round(net_1tick_r, 6),
        "net_2tick_r": round(net_2tick_r, 6),
        "hold_bars": final_exit_idx - entry_idx,
        "daily_net2t_delta": daily_net2t_delta,
    }


# ==============================================================================
# 三、组合封顶与评估函数（与 Claude Run 65 probe_portfolio.py 100% 同构对齐）
# ==============================================================================
def compute_closed_equity_dd(trades: list[dict[str, Any]]) -> float:
    """按已平仓时间顺序 `(exit_close_ts, entry_close_ts)` 计算已平仓权益最大回撤（与 Run 61 / Run 65 `dd()` 完全一致）。"""
    eq = pk = m = 0.0
    for t in sorted(trades, key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"]))):
        w = float(t.get("weight_r", 1.0))
        eq += float(t["net_2tick_r"]) * w
        pk = max(pk, eq)
        m = max(m, pk - eq)
    return round(m, 2)


def compute_peak_unbreakeven(trades: list[dict[str, Any]]) -> int:
    """
    计算全账户同时在途未保本峰值笔数（与 Run 65 `probe_portfolio.py` `peak_unbe()` 完全一致）：
    同一时间戳 `ts` 先处理平仓/保本事件 `(ts, -1)`，再处理新开仓事件 `(ts, +1)`。
    """
    ev: list[tuple[int, int]] = []
    for t in trades:
        e_ts = int(t["entry_close_ts"])
        be_ts = t.get("breakeven_close_ts")
        end_ts = int(be_ts) if be_ts is not None else int(t["exit_close_ts"])
        ev.append((e_ts, 1))
        ev.append((end_ts, -1))
    cur = mx = 0
    for _ts, d in sorted(ev, key=lambda z: (z[0], z[1])):
        cur += d
        mx = max(mx, cur)
    return mx


def combine_multi_strategy_accounts(
    strat_accounts: list[tuple[str, int, list[dict[str, Any]]]],
    cap_unbe: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """
    将各独立策略已过滤好各自单品种 `K=1` 的交易列表合并：
    - `cap_unbe is None`：不封顶（各策略分仓 `1R`，全部保留）
    - `cap_unbe == 7`   ：全账户同时未保本 `<= 7` 笔（与 Run 65 `probe_portfolio.py` `capped(trades, 7)` 100% 一致：
      按 `(entry_close_ts, strat_order, sym, pair)` 排序，在 `entry_close_ts` 时刻统计 `(be or exit) > entry_close_ts` 的在途未保本单数，`< cap_unbe` 则开仓）。
    """
    merged: list[dict[str, Any]] = []
    for s_name, s_ord, acc in strat_accounts:
        for idx_t, t in enumerate(acc):
            merged.append({
                **t,
                "strat_name": s_name,
                "strat_order": s_ord,
                "orig_idx": idx_t,
                "weight_r": 1.0,
            })

    ordered = sorted(
        merged,
        key=lambda t: (int(t["entry_close_ts"]), int(t["strat_order"]), str(t["sym"]), str(t["pair"]), int(t["orig_idx"])),
    )

    if cap_unbe is None:
        accepted = ordered
    else:
        accepted = []
        active: list[dict[str, Any]] = []
        for t in ordered:
            e_ts = int(t["entry_close_ts"])
            active = [
                o for o in active
                if int(o["breakeven_close_ts"] if o.get("breakeven_close_ts") is not None else o["exit_close_ts"]) > e_ts
            ]
            if len(active) < cap_unbe:
                accepted.append(t)
                active.append(t)

    # 计算品种、板块与全组合未保本峰值
    peak_port = float(compute_peak_unbreakeven(accepted))
    peak_sym = 0.0
    for sym_k in {t["sym"] for t in accepted}:
        peak_sym = max(peak_sym, float(compute_peak_unbreakeven([t for t in accepted if t["sym"] == sym_k])))
    peak_sec = 0.0
    for sec_k in {t["sector"] for t in accepted}:
        peak_sec = max(peak_sec, float(compute_peak_unbreakeven([t for t in accepted if t["sector"] == sec_k])))

    return accepted, {
        "peak_sym_unbe_r": round(peak_sym, 2),
        "peak_sec_unbe_r": round(peak_sec, 2),
        "peak_port_unbe_r": round(peak_port, 2),
    }


def compute_portfolio_diff_z(base_trades: list[dict[str, Any]], port_trades: list[dict[str, Any]]) -> dict[str, Any]:
    clusters: dict[tuple[str, str], float] = defaultdict(float)
    for t in port_trades:
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        clusters[(t["sym"], f"{iso_y}-W{iso_w:02d}")] += float(t["net_2tick_r"])
    for t in base_trades:
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        clusters[(t["sym"], f"{iso_y}-W{iso_w:02d}")] -= float(t["net_2tick_r"])
    non_zero = [v for v in clusters.values() if abs(v) > 1e-9]
    G = len(non_zero)
    delta_sum = sum(non_zero)
    if G > 1:
        mu = delta_sum / G
        se_sum = math.sqrt((G / (G - 1)) * sum((v - mu) ** 2 for v in non_zero))
        z = round(delta_sum / se_sum, 2) if se_sum > 1e-9 else 0.0
    else:
        se_sum = 0.0
        z = 0.0
    return {
        "delta_sum_r": round(delta_sum, 2),
        "delta_cluster_se_r": round(se_sum, 2),
        "z_delta": z,
        "active_clusters": G,
    }


def run_seed_aggregated_random_baseline(
    packs: list[tuple[str, str, float, list[tuple[int, int]], dict[str, Any], list[dict[str, Any]], int]],
    strat_gross_avg: float,
    strat_net2t_avg: float,
    n_seeds: int = N_RANDOM_SEEDS,
) -> dict[str, Any]:
    gross_seed_sums = [0.0] * n_seeds
    net2t_seed_sums = [0.0] * n_seeds
    seed_cnts = [0] * n_seeds

    for sym, utf, tick_f, env_pool, pm, ds_m, target_n in packs:
        if target_n <= 0 or not env_pool:
            continue
        H_m, L_m, C_m, A_m = pm["H"], pm["L"], pm["C"], pm["A"]
        is_small = utf in ("30m", "15m", "10m", "5m")
        eligible_pool: list[tuple[int, int]] = []
        sim_cache: dict[tuple[int, int], dict[str, Any]] = {}
        for idx_m, sd in env_pool:
            if (idx_m, sd) in sim_cache:
                continue
            at_m = float(A_m[idx_m] or 1.0)
            ep = C_m[idx_m]
            sl = (max(H_m[idx_m], H_m[idx_m - 1]) + tick_f) if sd == -1 else (min(L_m[idx_m], L_m[idx_m - 1]) - tick_f)
            rk = max(abs(ep - sl), 0.5 * at_m)
            if is_small and (rk / tick_f) < 14.0 - 1e-9:
                continue
            tr = {
                "sym": sym,
                "symbol": sym,
                "pair": f"Rand:{utf}",
                "micro_tf": utf,
                "side": sd,
                "entry_idx": idx_m,
                "entry_ts": int(ds_m[idx_m]["time"]),
                "entry_p": ep,
                "risk": rk,
                "tick_size": tick_f,
            }
            sim_cache[(idx_m, sd)] = core.simulate_exit_x2(tr, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner")
            eligible_pool.append((idx_m, sd))

        if not eligible_pool:
            continue

        n_bars = pm["n"]
        for s_idx in range(n_seeds):
            rng = random.Random(1000 + s_idx)
            shuffled = list(eligible_pool)
            rng.shuffle(shuffled)
            blocked = bytearray(n_bars + 12)
            picked: list[tuple[int, int]] = []
            for cand in shuffled:
                c_idx = cand[0]
                if blocked[c_idx]:
                    continue
                for k in range(max(0, c_idx - 5), min(n_bars, c_idx + 6)):
                    blocked[k] = 1
                picked.append(cand)
                if len(picked) >= target_n:
                    break
            picked.sort(key=lambda x: x[0])
            sims = [sim_cache[c] for c in picked]
            acc = core.filter_portfolio_mode(sims, "Safe_Pyramiding")
            gross_seed_sums[s_idx] += sum(float(t["ret_r"]) for t in acc)
            net2t_seed_sums[s_idx] += sum(float(t["net_2tick_r"]) for t in acc)
            seed_cnts[s_idx] += len(acc)

    gross_avgs = [s / max(1, c) for s, c in zip(gross_seed_sums, seed_cnts)]
    net2t_avgs = [s / max(1, c) for s, c in zip(net2t_seed_sums, seed_cnts)]
    g_sum_sorted = sorted(gross_seed_sums)
    g_avg_sorted = sorted(gross_avgs)
    n2_sum_sorted = sorted(net2t_seed_sums)
    n2_avg_sorted = sorted(net2t_avgs)

    g_mu = sum(gross_avgs) / n_seeds
    g_sd = math.sqrt(sum((x - g_mu) ** 2 for x in gross_avgs) / max(1, n_seeds - 1))
    z_g = round((strat_gross_avg - g_mu) / g_sd, 2) if g_sd > 1e-9 else 0.0

    n2_mu = sum(net2t_avgs) / n_seeds
    n2_sd = math.sqrt(sum((x - n2_mu) ** 2 for x in net2t_avgs) / max(1, n_seeds - 1))
    z_n2 = round((strat_net2t_avg - n2_mu) / n2_sd, 2) if n2_sd > 1e-9 else 0.0

    return {
        "p50_sumR": round(g_sum_sorted[n_seeds // 2], 2),
        "p50_avgR": round(g_avg_sorted[n_seeds // 2], 3),
        "z_avgR": z_g,
        "net2t_p50_sumR": round(n2_sum_sorted[n_seeds // 2], 2),
        "net2t_p50_avgR": round(n2_avg_sorted[n_seeds // 2], 3),
        "z_net2t_avgR": z_n2,
    }


def evaluate_portfolio_group(
    group_code: str,
    group_desc: str,
    exit_scheme: str,
    cap_mode: str,
    trades: list[dict[str, Any]],
    heat: dict[str, float],
    ref_trades_r48: list[dict[str, Any]],
    ref_mtm_dd: float,
    ref_closed_dd: float,
    base_p_sums: dict[str, float],
    base_u_sums: dict[str, float],
) -> dict[str, Any]:
    cm = core.compute_comprehensive_metrics(trades, heat, ref_mtm_dd=ref_mtm_dd)
    closed_dd = compute_closed_equity_dd(trades)
    net1t_sum = round(sum(float(t["net_1tick_r"]) for t in trades), 2)
    net2t_sum = round(float(cm["net2t_sum_r"]), 2)
    eq_closed_dd_net2t = round(net2t_sum * ref_closed_dd / closed_dd, 2) if closed_dd > 1e-9 else 0.0
    peak_unbe_pos = compute_peak_unbreakeven(trades)
    open_end_cnt = sum(1 for t in trades if t.get("open_at_data_end", False))
    closed_only_net2t = round(sum(float(t["net_2tick_r"]) for t in trades if not t.get("open_at_data_end", False)), 2)

    diff_vs_r48 = compute_portfolio_diff_z(ref_trades_r48, trades)

    by_p: dict[str, Any] = {}
    for p_tag in ("P1", "P2", "P3"):
        s_val = round(sum(float(t["net_2tick_r"]) for t in trades if period_label(int(t["entry_close_ts"])) == p_tag), 2)
        by_p[p_tag] = {
            "sum_r": s_val,
            "delta_vs_r48_r": round(s_val - base_p_sums[p_tag], 2),
        }

    by_y: dict[str, float] = {}
    for y_str in ("2021", "2022", "2023", "2024", "2025", "2026"):
        by_y[y_str] = round(sum(float(t["net_2tick_r"]) for t in trades if year_label(int(t["entry_close_ts"])) == y_str), 2)

    u_sets = {
        "global_unseen3": round(sum(float(t["net_2tick_r"]) for t in trades if t["sym"] in GLOBAL_STRICT_UNSEEN_3_SYMS), 2),
        "h09_unseen7": round(sum(float(t["net_2tick_r"]) for t in trades if t["sym"] in H09_UNSEEN_7_SYMS), 2),
        "h05_unseen6": round(sum(float(t["net_2tick_r"]) for t in trades if t["sym"] in H05_UNSEEN_6_EX_LC_SYMS), 2),
        "pure_unseen7_run48": round(sum(float(t["net_2tick_r"]) for t in trades if t["sym"] in PURE_UNSEEN_7_RUN48), 2),
    }
    u_deltas = {k: round(u_sets[k] - base_u_sums[k], 2) for k in u_sets}

    by_strat: dict[str, dict[str, Any]] = {}
    for s_tag in ("Run48", "P-G120", "P-H05"):
        s_tr = [t for t in trades if t.get("strat_name") == s_tag]
        by_strat[s_tag] = {
            "n": len(s_tr),
            "net2t_sum_r": round(sum(float(t["net_2tick_r"]) for t in s_tr), 2),
            "open_at_end": sum(1 for t in s_tr if t.get("open_at_data_end", False)),
        }

    return {
        "group_code": group_code,
        "description": group_desc,
        "exit_scheme": exit_scheme,
        "cap_mode": cap_mode,
        "n": cm["n"],
        "net1t_sum_r": net1t_sum,
        "net2t_sum_r": net2t_sum,
        "net2t_avg_r": cm["net2t_avg_r"],
        "cluster_se": cm["cluster_se_net2"],
        "mtm_dd_r": cm["mtm_dd_net2"],
        "mtm_equal_dd_net2t_r": cm["equal_dd_net2t"],
        "mtm_sharpe": cm["mtm_sharpe"],
        "closed_dd_r": closed_dd,
        "closed_equal_dd_net2t_r": eq_closed_dd_net2t,
        "peak_unbreakeven_positions": peak_unbe_pos,
        "open_at_data_end_count": open_end_cnt,
        "closed_only_net2t_sum_r": closed_only_net2t,
        "diff_vs_run48_x0": diff_vs_r48,
        "by_period": by_p,
        "by_year": by_y,
        "unseen_sums": u_sets,
        "unseen_deltas_vs_run48_x0": u_deltas,
        "by_strategy_contribution": by_strat,
        "comprehensive_metrics": cm,
    }


def main() -> None:
    t0 = time.time()
    print(f"=== Run 66: Final 6-Group Combination Test (Run48 + P-G120 + P-H05 × X-0/X-CH3/X-M20 × Uncapped/Cap7) on {core.CORE_VERSION} ===", flush=True)
    core.QUALITY_PRIO["Single:120m"] = 0

    EXITS = ("X-0", "X-CH3", "X-M20")
    r48_cands_by_exit: dict[str, list[dict[str, Any]]] = {ex: [] for ex in EXITS}
    h05_cands_by_exit: dict[str, list[dict[str, Any]]] = {ex: [] for ex in EXITS}
    g120_cands_by_exit: dict[str, list[dict[str, Any]]] = {ex: [] for ex in EXITS}
    g120_cands_xm20_240m: list[dict[str, Any]] = []  # 诊断：若 P-G120 的 X-M20 用 240m MA20

    # 保存每个信号在三种离场下的逐笔映射，用于同时输出“固定 X-0 K=1 入场集合仅替换离场”口径
    r48_sim_by_key: dict[str, dict[tuple[str, str, int, int], dict[str, Any]]] = {ex: {} for ex in EXITS}
    h05_sim_by_key: dict[str, dict[tuple[str, str, int, int], dict[str, Any]]] = {ex: {} for ex in EXITS}
    g120_sim_by_key: dict[str, dict[tuple[str, str, int, int], dict[str, Any]]] = {ex: {} for ex in EXITS}

    by_pair_strat_trades: dict[str, list[dict[str, Any]]] = {f"{m}->{u}": [] for m, u in core.LIVE_5_FRACTAL_PAIRS}
    by_pair_flip_trades: dict[str, list[dict[str, Any]]] = {f"{m}->{u}": [] for m, u in core.LIVE_5_FRACTAL_PAIRS}
    by_pair_env_packs: dict[str, list[tuple[str, str, float, list[tuple[int, int]], dict[str, Any], list[dict[str, Any]], int]]] = {
        f"{m}->{u}": [] for m, u in core.LIVE_5_FRACTAL_PAIRS
    }

    anchored_checked = 0
    anchored_mismatches = 0
    neg_checked = 0
    neg_caught = 0

    for sym_idx, (code, _name, tick) in enumerate(core.UNIVERSE_INSTRUMENTS):
        sym = f"KQ.i@{code}"
        cid = f"tianqin:{sym}"
        tick_f = float(tick)
        sector = core.get_symbol_sector(sym)

        # A. 5 个实盘分形周期对 (Run 48 & P-H05)
        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            pk = f"{mtf}->{utf}"
            ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(
                sym, mtf, utf, contract_id=cid, data_cutoff=DATA_CUTOFF, enable_live_tail=False
            )
            macro_map = build_macro_closed_index_map(ds_M, ds_m, mtf, utf)

            # 1) Run 48 信号与三离场模拟
            sigs_r48, env_r48 = core.generate_d3_minimal_combo_signals(
                pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick_f
            )
            x0_pair_sims: list[dict[str, Any]] = []
            for s in sigs_r48:
                rv = core.compute_macro_river_state(pM, s["T_closed"], s["side"])
                base_tr = {
                    **s,
                    **rv,
                    "sym": sym,
                    "symbol": sym,
                    "code": code,
                    "sector": sector,
                    "macro_tf": mtf,
                    "micro_tf": utf,
                    "pair": pk,
                    "tick_size": tick_f,
                }
                s_key = (sym, pk, int(s["entry_idx"]), int(s["side"]))
                for ex in EXITS:
                    sim_ex = simulate_exit_unified(base_tr, ex, pM, pm, ds_m, macro_map)
                    r48_sim_by_key[ex][s_key] = sim_ex
                    if not ((utf in ("30m", "15m", "10m", "5m") and float(sim_ex["stop_ticks"]) < 14.0) or sim_ex.get("river_state") == "counter_river_headwind"):
                        r48_cands_by_exit[ex].append(sim_ex)
                    if ex == "X-0":
                        x0_pair_sims.append(sim_ex)

            acc_pair_r48 = core.filter_portfolio_mode(
                x0_pair_sims, "Safe_Pyramiding", small_min_stop_ticks=14.0, skip_counter_river="all"
            )
            by_pair_strat_trades[pk].extend(acc_pair_r48)
            by_pair_env_packs[pk].append((sym, utf, tick_f, env_r48, pm, ds_m, len(acc_pair_r48)))

            flip_res_r48 = core.run_true_flip_baseline(
                sigs_r48, pm, ds_m, tick_size=tick_f, exit_mode="X2_stag48_unlim_runner", portfolio_mode="Safe_Pyramiding"
            )
            flip_s3_r48 = core.filter_trades_by_gate(
                flip_res_r48["flipped_trades"], small_min_stop_ticks=14.0, skip_counter_river="all"
            )
            by_pair_flip_trades[pk].extend(flip_s3_r48)

            # 2) P-H05 深扇区独立子策略信号与三离场模拟
            sigs_h05 = generate_eh05_deep_fan_only_signals(
                pM, pm, ds_M, ds_m, mp, mtf, utf, sym, code, sector, tick_f
            )
            for s in sigs_h05:
                s_key = (sym, pk, int(s["entry_idx"]), int(s["side"]))
                for ex in EXITS:
                    sim_h = simulate_exit_unified(s, ex, pM, pm, ds_m, macro_map)
                    h05_sim_by_key[ex][s_key] = sim_h
                    if not ((utf in ("30m", "15m", "10m", "5m") and float(sim_h["stop_ticks"]) < 14.0) or sim_h.get("river_state") == "counter_river_headwind"):
                        h05_cands_by_exit[ex].append(sim_h)

        # B. P-G120 (120m 单图三档齿轮) 与三离场模拟
        bars_120 = core.load_bars(sym, "120m", contract_id=cid, data_cutoff=DATA_CUTOFF)
        bars_240 = core.load_bars(sym, "240m", contract_id=cid, data_cutoff=DATA_CUTOFF)
        if len(bars_120) >= 70:
            prep_120 = core.prepare_series(bars_120, include_long_mas=True)
            ensure_extra_mas(prep_120, (50, 600))
            prep_240 = core.prepare_series(bars_240, include_long_mas=True)
            map_120_self = list(range(len(bars_120)))
            map_240_to_120 = build_macro_closed_index_map(bars_240, bars_120, "240m", "120m")

            sigs_120 = generate_single_chart_gear_signals(
                prep_120, bars_120, "120m", sym, code, sector, tick_f, enabled_gears=(2, 3, 1)
            )
            for s in sigs_120:
                s_key = (sym, "Single:120m", int(s["entry_idx"]), int(s["side"]))
                for ex in EXITS:
                    sim_120 = simulate_exit_unified(s, ex, prep_120, prep_120, bars_120, map_120_self)
                    g120_sim_by_key[ex][s_key] = sim_120
                    g120_cands_by_exit[ex].append(sim_120)
                # 额外记录若 P-G120 在 X-M20 下用 240m 作为上级大周期的模拟结果
                sim_120_m240 = simulate_exit_unified(s, "X-M20", prep_240, prep_120, bars_120, map_240_to_120)
                g120_cands_xm20_240m.append(sim_120_m240)

            # 对 P-G120 在 X-CH3 / X-M20 下做离场时刻锚定截断防偷看核验与反向变异检验
            if sym_idx < 6 and sigs_120:
                for s_chk in sigs_120[:4]:
                    for ex_chk in ("X-CH3", "X-M20"):
                        full_sim = simulate_exit_unified(s_chk, ex_chk, prep_120, prep_120, bars_120, map_120_self)
                        if full_sim["open_at_data_end"]:
                            continue
                        cut_idx = int(full_sim["exit_idx"]) + 1
                        sub_bars = bars_120[:cut_idx]
                        sub_prep = core.prepare_series(sub_bars, include_long_mas=True)
                        ensure_extra_mas(sub_prep, (50, 600))
                        sub_map = list(range(len(sub_bars)))
                        sub_sim = simulate_exit_unified(s_chk, ex_chk, sub_prep, sub_prep, sub_bars, sub_map)
                        anchored_checked += 1
                        if (int(full_sim["exit_idx"]) != int(sub_sim["exit_idx"])) or (abs(float(full_sim["ret_r"]) - float(sub_sim["ret_r"])) > 1e-9):
                            anchored_mismatches += 1
                        mut_sim = simulate_exit_unified(s_chk, ex_chk, prep_120, prep_120, bars_120, map_120_self, lookahead_offset=1)
                        neg_checked += 1
                        if (int(full_sim["exit_idx"]) != int(mut_sim["exit_idx"])) or (abs(float(full_sim["ret_r"]) - float(mut_sim["ret_r"])) > 1e-9):
                            neg_caught += 1

        print(
            f"[{time.time() - t0:5.1f}s] Scanned {code:9s} | R48_X0={len(r48_cands_by_exit['X-0']):4d} "
            f"G120_X0={len(g120_cands_by_exit['X-0']):4d} H05_X0={len(h05_cands_by_exit['X-0']):3d}",
            flush=True,
        )

    assert anchored_mismatches == 0, f"Anchored lookahead check failed: {anchored_mismatches}"
    assert neg_caught > 0, "Negative mutation check caught 0 differences!"
    lookahead_audit = {
        "anchored_exit_checked": anchored_checked,
        "anchored_exit_mismatches": anchored_mismatches,
        "negative_mutation_checked": neg_checked,
        "negative_mutation_caught": neg_caught,
        "passed": True,
    }
    print(f"[{time.time() - t0:5.1f}s] Lookahead audit PASSED: {lookahead_audit}", flush=True)

    # 2. 计算 core_v1 标准 `by_pair` 基线表
    by_pair_baseline: dict[str, Any] = {}
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        pk = f"{mtf}->{utf}"
        strat_m = core.compute_r_metrics(by_pair_strat_trades[pk])
        flip_m = core.compute_r_metrics(by_pair_flip_trades[pk])
        rnd_m = run_seed_aggregated_random_baseline(
            by_pair_env_packs[pk],
            strat_gross_avg=strat_m["avgR"],
            strat_net2t_avg=strat_m["net_2tick_avgR"],
            n_seeds=N_RANDOM_SEEDS,
        )
        by_pair_baseline[pk] = {
            "strategy": strat_m,
            "flip": flip_m,
            "random": rnd_m,
        }

    # 3. 各策略在三种离场下的独立单品种 K=1 账户
    r48_k1_by_exit: dict[str, list[dict[str, Any]]] = {}
    g120_k1_by_exit: dict[str, list[dict[str, Any]]] = {}
    h05_k1_by_exit: dict[str, list[dict[str, Any]]] = {}

    for ex in EXITS:
        r48_k1_by_exit[ex], _ = core.filter_risk_budget_portfolio(
            r48_cands_by_exit[ex], scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
        )
        g120_k1_by_exit[ex], _ = core.filter_risk_budget_portfolio(
            g120_cands_by_exit[ex], scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
        )
        h05_k1_by_exit[ex], _ = core.filter_risk_budget_portfolio(
            h05_cands_by_exit[ex], scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
        )

    # 固定 X-0 K=1 入场集合、仅替换离场（Run 61 配对复验口径）
    r48_fixed_x0_by_exit: dict[str, list[dict[str, Any]]] = {}
    g120_fixed_x0_by_exit: dict[str, list[dict[str, Any]]] = {}
    h05_fixed_x0_by_exit: dict[str, list[dict[str, Any]]] = {}
    for ex in EXITS:
        r48_fixed_x0_by_exit[ex] = [
            r48_sim_by_key[ex][(t["sym"], t["pair"], int(t["entry_idx"]), int(t["side"]))]
            for t in r48_k1_by_exit["X-0"]
        ]
        g120_fixed_x0_by_exit[ex] = [
            g120_sim_by_key[ex][(t["sym"], t["pair"], int(t["entry_idx"]), int(t["side"]))]
            for t in g120_k1_by_exit["X-0"]
        ]
        h05_fixed_x0_by_exit[ex] = [
            h05_sim_by_key[ex][(t["sym"], t["pair"], int(t["entry_idx"]), int(t["side"]))]
            for t in h05_k1_by_exit["X-0"]
        ]

    # 基线参照：现役 Run 48 (X-0) 单独账户 (N=1,791, +225.97R, MtM DD=45.13R, Closed DD=47.43R, Peak Unbe=7)
    ref_r48_trades, ref_r48_heat = combine_multi_strategy_accounts(
        [("Run48", 0, r48_k1_by_exit["X-0"])], cap_unbe=None
    )
    ref_r48_cm = core.compute_comprehensive_metrics(ref_r48_trades, ref_r48_heat)
    ref_mtm_dd = float(ref_r48_cm["mtm_dd_net2"])
    ref_closed_dd = compute_closed_equity_dd(ref_r48_trades)

    base_p_sums = {
        p_tag: round(sum(float(t["net_2tick_r"]) for t in ref_r48_trades if period_label(int(t["entry_close_ts"])) == p_tag), 2)
        for p_tag in ("P1", "P2", "P3")
    }
    base_u_sums = {
        "global_unseen3": round(sum(float(t["net_2tick_r"]) for t in ref_r48_trades if t["sym"] in GLOBAL_STRICT_UNSEEN_3_SYMS), 2),
        "h09_unseen7": round(sum(float(t["net_2tick_r"]) for t in ref_r48_trades if t["sym"] in H09_UNSEEN_7_SYMS), 2),
        "h05_unseen6": round(sum(float(t["net_2tick_r"]) for t in ref_r48_trades if t["sym"] in H05_UNSEEN_6_EX_LC_SYMS), 2),
        "pure_unseen7_run48": round(sum(float(t["net_2tick_r"]) for t in ref_r48_trades if t["sym"] in PURE_UNSEEN_7_RUN48), 2),
    }

    # 4. 评估预登记的 6 组组合（加基线参照 REF_R48_X0）
    PRE_REGISTERED_6_GROUPS = [
        ("G1_X0_Uncapped", "Run48 + P-G120 + P-H05 · X-0 · 不封顶", "X-0", None),
        ("G2_X0_Cap7", "Run48 + P-G120 + P-H05 · X-0 · 封顶7笔", "X-0", 7),
        ("G3_XCH3_Uncapped", "Run48 + P-G120 + P-H05 · X-CH3 · 不封顶", "X-CH3", None),
        ("G4_XCH3_Cap7", "Run48 + P-G120 + P-H05 · X-CH3 · 封顶7笔", "X-CH3", 7),
        ("G5_XM20_Uncapped", "Run48 + P-G120 + P-H05 · X-M20 · 不封顶", "X-M20", None),
        ("G6_XM20_Cap7", "Run48 + P-G120 + P-H05 · X-M20 · 封顶7笔", "X-M20", 7),
    ]

    account_summary: dict[str, Any] = {"REF_R48_X0": ref_r48_cm}
    ref_eval = evaluate_portfolio_group(
        "REF_R48_X0",
        "现役 Run 48 单独 · X-0 (基准标尺)",
        "X-0",
        "Baseline_K1",
        ref_r48_trades,
        ref_r48_heat,
        ref_r48_trades,
        ref_mtm_dd,
        ref_closed_dd,
        base_p_sums,
        base_u_sums,
    )

    six_group_evaluations: dict[str, Any] = {"REF_R48_X0": ref_eval}
    fixed_x0_entry_evaluations: dict[str, Any] = {}
    main_table_rows: list[dict[str, Any]] = []
    period_unseen_rows: list[dict[str, Any]] = []
    yearly_strat_rows: list[dict[str, Any]] = []
    fixed_entry_comparison_rows: list[dict[str, Any]] = []

    def _append_report_rows(ev: dict[str, Any]) -> None:
        g_code = ev["group_code"]
        main_table_rows.append({
            "group": g_code,
            "exit_cap": f"{ev['exit_scheme']} / {ev['cap_mode']}",
            "n": ev["n"],
            "net1t_sum": f"{ev['net1t_sum_r']:+.2f}",
            "net2t_sum": f"{ev['net2t_sum_r']:+.2f}",
            "delta_z": f"{ev['diff_vs_run48_x0']['delta_sum_r']:+.2f} (z={ev['diff_vs_run48_x0']['z_delta']:+.2f})",
            "mtm_dd": f"{ev['mtm_dd_r']:.2f}",
            "mtm_eq_dd": f"{ev['mtm_equal_dd_net2t_r']:+.2f}",
            "closed_dd": f"{ev['closed_dd_r']:.2f}",
            "closed_eq_dd": f"{ev['closed_equal_dd_net2t_r']:+.2f}",
            "peak_unbe": ev["peak_unbreakeven_positions"],
            "open_end": ev["open_at_data_end_count"],
        })
        by_p = ev["by_period"]
        u_s = ev["unseen_sums"]
        u_d = ev["unseen_deltas_vs_run48_x0"]
        period_unseen_rows.append({
            "group": g_code,
            "p1": f"{by_p['P1']['sum_r']:+.2f} ({by_p['P1']['delta_vs_r48_r']:+.2f})",
            "p2": f"{by_p['P2']['sum_r']:+.2f} ({by_p['P2']['delta_vs_r48_r']:+.2f})",
            "p3": f"{by_p['P3']['sum_r']:+.2f} ({by_p['P3']['delta_vs_r48_r']:+.2f})",
            "u_g3": f"{u_s['global_unseen3']:+.2f} ({u_d['global_unseen3']:+.2f})",
            "u_h09": f"{u_s['h09_unseen7']:+.2f} ({u_d['h09_unseen7']:+.2f})",
            "u_h05": f"{u_s['h05_unseen6']:+.2f} ({u_d['h05_unseen6']:+.2f})",
            "u_r48": f"{u_s['pure_unseen7_run48']:+.2f} ({u_d['pure_unseen7_run48']:+.2f})",
        })
        by_y = ev["by_year"]
        by_s = ev["by_strategy_contribution"]
        yearly_strat_rows.append({
            "group": g_code,
            "y2021": f"{by_y['2021']:+.2f}",
            "y2022": f"{by_y['2022']:+.2f}",
            "y2023": f"{by_y['2023']:+.2f}",
            "y2024": f"{by_y['2024']:+.2f}",
            "y2025": f"{by_y['2025']:+.2f}",
            "y2026": f"{by_y['2026']:+.2f}",
            "r48_contrib": f"{by_s['Run48']['n']} / {by_s['Run48']['net2t_sum_r']:+.2f}",
            "g120_contrib": f"{by_s['P-G120']['n']} / {by_s['P-G120']['net2t_sum_r']:+.2f}",
            "h05_contrib": f"{by_s['P-H05']['n']} / {by_s['P-H05']['net2t_sum_r']:+.2f}",
        })

    _append_report_rows(ref_eval)

    for g_code, g_desc, ex_code, cap_val in PRE_REGISTERED_6_GROUPS:
        cap_label = "Uncapped" if cap_val is None else f"Cap{cap_val}"

        # 口径 A（主表）：各策略在该离场下独立执行单品种 K=1 占仓，再做组合层 Uncapped / Cap7
        strat_list_a = [
            ("Run48", 0, r48_k1_by_exit[ex_code]),
            ("P-G120", 1, g120_k1_by_exit[ex_code]),
            ("P-H05", 2, h05_k1_by_exit[ex_code]),
        ]
        trades_a, heat_a = combine_multi_strategy_accounts(strat_list_a, cap_unbe=cap_val)
        ev_a = evaluate_portfolio_group(
            g_code, g_desc, ex_code, cap_label, trades_a, heat_a,
            ref_r48_trades, ref_mtm_dd, ref_closed_dd, base_p_sums, base_u_sums
        )
        six_group_evaluations[g_code] = ev_a
        account_summary[g_code] = ev_a["comprehensive_metrics"]
        _append_report_rows(ev_a)

        # 口径 B（交叉复验表）：固定各策略在 X-0 下的 K=1 入场集合 (1791 + 3163 + 199 = 5153 笔)，仅将离场替换为 X-0/X-CH3/X-M20 后做 Uncapped / Cap7
        strat_list_b = [
            ("Run48", 0, r48_fixed_x0_by_exit[ex_code]),
            ("P-G120", 1, g120_fixed_x0_by_exit[ex_code]),
            ("P-H05", 2, h05_fixed_x0_by_exit[ex_code]),
        ]
        trades_b, heat_b = combine_multi_strategy_accounts(strat_list_b, cap_unbe=cap_val)
        ev_b = evaluate_portfolio_group(
            f"{g_code}_FixedX0K1", f"{g_desc} (固定X-0入场集合)", ex_code, cap_label, trades_b, heat_b,
            ref_r48_trades, ref_mtm_dd, ref_closed_dd, base_p_sums, base_u_sums
        )
        fixed_x0_entry_evaluations[g_code] = ev_b
        fixed_entry_comparison_rows.append({
            "group": g_code,
            "regat_n_net2t": f"{ev_a['n']} / {ev_a['net2t_sum_r']:+.2f}",
            "regat_dd_eq": f"{ev_a['mtm_dd_r']:.2f} ({ev_a['mtm_equal_dd_net2t_r']:+.2f}) / {ev_a['closed_dd_r']:.2f} ({ev_a['closed_equal_dd_net2t_r']:+.2f})",
            "fixed_n_net2t": f"{ev_b['n']} / {ev_b['net2t_sum_r']:+.2f}",
            "fixed_dd_eq": f"{ev_b['mtm_dd_r']:.2f} ({ev_b['mtm_equal_dd_net2t_r']:+.2f}) / {ev_b['closed_dd_r']:.2f} ({ev_b['closed_equal_dd_net2t_r']:+.2f})",
            "fixed_p1_p2_p3": f"{ev_b['by_period']['P1']['sum_r']:+.1f} / {ev_b['by_period']['P2']['sum_r']:+.1f} / {ev_b['by_period']['P3']['sum_r']:+.1f}",
            "fixed_peak_unbe": ev_b["peak_unbreakeven_positions"],
        })

    # 额外记录若 G5/G6 中 P-G120 的 X-M20 使用 240m 作为上级大周期 MA20 的诊断结果
    g120_k1_xm20_240m, _ = core.filter_risk_budget_portfolio(
        g120_cands_xm20_240m, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
    )
    diag_g5_240m_trades, diag_g5_240m_heat = combine_multi_strategy_accounts(
        [("Run48", 0, r48_k1_by_exit["X-M20"]), ("P-G120", 1, g120_k1_xm20_240m), ("P-H05", 2, h05_k1_by_exit["X-M20"])],
        cap_unbe=None,
    )
    diag_g6_240m_trades, diag_g6_240m_heat = combine_multi_strategy_accounts(
        [("Run48", 0, r48_k1_by_exit["X-M20"]), ("P-G120", 1, g120_k1_xm20_240m), ("P-H05", 2, h05_k1_by_exit["X-M20"])],
        cap_unbe=7,
    )
    diag_xm20_240m = {
        "G5_XM20_G120Uses240m_Uncapped": evaluate_portfolio_group(
            "G5_XM20_240m_Uncapped", "G5 (P-G120 用 240m MA20) · 不封顶", "X-M20", "Uncapped",
            diag_g5_240m_trades, diag_g5_240m_heat, ref_r48_trades, ref_mtm_dd, ref_closed_dd, base_p_sums, base_u_sums
        ),
        "G6_XM20_G120Uses240m_Cap7": evaluate_portfolio_group(
            "G6_XM20_240m_Cap7", "G6 (P-G120 用 240m MA20) · 封顶7笔", "X-M20", "Cap7",
            diag_g6_240m_trades, diag_g6_240m_heat, ref_r48_trades, ref_mtm_dd, ref_closed_dd, base_p_sums, base_u_sums
        ),
    }

    sections: list[dict[str, Any]] = [
        {
            "heading": "Pre-Registration Declaration (D-20) & Anti-Lookahead Audit",
            "bullets": [
                f"本轮严格执行 `DECISIONS.md` `D-20` 预登记指令：**只跑预登记的 `6` 组最终组合**（策略组固定为 `Run 48 + P-G120 + P-H05` 三策略独立分仓、每笔 `1.0R`；离场统一换成 `X-0` / `X-CH3` / `X-M20` 之一；每种离场各报 `Uncapped` 不封顶与 `Cap7` 全账户同时未保本 `<= 7` 笔两个账户），不加任何额外策略或调参版本。",
                f"所有参数原样沿用 `Run 48`（`79a4c708786d`）、`Run 56`（`416d9bde938f`）、`Run 60`（`4244abfe72d2`）、`Run 62/64`（`b6265649834a`）冻结参数；数据截点钉死 `{DATA_CUTOFF}`，全程扣 `2` tick 往返成本。",
                f"防偷看锚定截断核验（`anchored_exit_check`）：对 `P-G120` 在新离场 `X-CH3` / `X-M20` 下抽检 `{lookahead_audit['anchored_exit_checked']}` 笔交易离场时刻截断重算，不一致笔数 = `{lookahead_audit['anchored_exit_mismatches']}`；反向变异检验（`negative_mutation_check`）在 `{lookahead_audit['negative_mutation_checked']}` 次测试中捕获 `{lookahead_audit['negative_mutation_caught']}` 次差异。",
            ],
        },
        {
            "heading": "1. 最终组合 6 组主裁判表（净 R、双口径回撤 MtM DD / Closed DD、同等回撤下净 R、同时未保本峰值）",
            "bullets": [
                f"基准标尺 `REF_R48_X0`（现役 `Run 48` 单独 + `X-0` 离场）：`{ref_eval['n']}` 笔，扣 `2` tick 净 R `{ref_eval['net2t_sum_r']:+.2f}R`，逐日盯市回撤 `MtM DD = {ref_mtm_dd:.2f}R`，已平仓权益回撤 `Closed DD = {ref_closed_dd:.2f}R`，全账户同时未保本峰值 `{ref_eval['peak_unbreakeven_positions']}` 笔。",
                "`MtM Equal-DD Net2t` 为按 D-18 将组合仓位缩放到与 `REF_R48_X0` 相同的逐日盯市回撤（`45.13R`）时的净收益；`Closed Equal-DD Net2t` 为缩放到与 `REF_R48_X0` 相同的已平仓权益回撤（`47.43R`，与 Claude `Run 61/65` `dd()` 同口径）时的净收益。",
                "为什么 `G4_XCH3_Cap7` 与 `G6_XM20_Cap7` 的总笔数比 `G2_X0_Cap7` 少？因为 `X-0` 在浮盈达到 `+2.0R` 时平半仓并将止损移至 `+0.3R` 保本，立刻释放“未保本”风险额度；而 `X-CH3` 需等浮盈 `>=3.0R` 且 `3×ATR` 吊灯止损跨过入场价才释放未保本额度，`X-M20` 全程不移动初始止损（直到大周期 `MA20` 反穿平仓才释放未保本额度），因此单笔占用未保本额度的时长更长。",
            ],
            "table": {
                "columns": [
                    ("group", "Group"),
                    ("exit_cap", "Exit / Cap"),
                    ("n", "N"),
                    ("net1t_sum", "Net-1t SumR"),
                    ("net2t_sum", "Net-2t SumR"),
                    ("delta_z", "ΔNet2t vs R48 (z)"),
                    ("mtm_dd", "MtM DD"),
                    ("mtm_eq_dd", "MtM Equal-DD R"),
                    ("closed_dd", "Closed DD"),
                    ("closed_eq_dd", "Closed Equal-DD R"),
                    ("peak_unbe", "Peak Unbe"),
                    ("open_end", "Open@End"),
                ],
                "rows": main_table_rows,
            },
        },
        {
            "heading": "2. 最终组合 6 组分时期（P1 / P2 / P3）与四套未参与设计品种表现（净 R 及相对 REF_R48_X0 增量 ΔR）",
            "bullets": [
                "`P1` (`<2025-06-01`)、`P2` (`2025-06-01~2026-07-01`)、`P3` (`>=2026-07-01`) 括号内为相对 `REF_R48_X0` 的净增量 `ΔR`。",
                "`Global Unseen3` 为全项目从未用于任何样本设计的 3 个纯盲测品种（`DCE.lh, SHFE.ao, SHFE.br`）；`H09 Unseen7` 为剔除 `H-09` 样本 8 品种后的 7 个品种（`CZCE.OI, DCE.jm, DCE.lh, SHFE.ao, SHFE.br, SHFE.ru, SHFE.sp`）；`H05 Unseen6` 为剔除 `GFEX.lc` 与 `SHFE.sn` 后的 6 个品种（`CZCE.SH, DCE.lh, INE.sc, SHFE.ao, SHFE.br, SHFE.ni`）；`Pure Unseen7` 为 `Run 48` 剔除 `SHFE.sn` 后的 7 个品种。",
            ],
            "table": {
                "columns": [
                    ("group", "Group"),
                    ("p1", "P1 (<2025-06-01) R (Δ)"),
                    ("p2", "P2 (2025-06-01~2026-07-01) R (Δ)"),
                    ("p3", "P3 (>=2026-07-01) R (Δ)"),
                    ("u_g3", "Global Unseen3 R (Δ)"),
                    ("u_h09", "H09 Unseen7 R (Δ)"),
                    ("u_h05", "H05 Unseen6 R (Δ)"),
                    ("u_r48", "Pure Unseen7 R (Δ)"),
                ],
                "rows": period_unseen_rows,
            },
        },
        {
            "heading": "3. 最终组合 6 组逐年表现（2021 ~ 2026）与组合内三策略各自贡献拆解",
            "bullets": [
                "逐年净收益按入场收盘时刻归属年份统计（扣 `2` tick 往返成本）；右侧三列列出组合内 `Run 48`、`P-G120`、`P-H05` 各自实际成交的笔数与扣 `2` tick 净 R 贡献。",
                f"注：针对 `P-G120`（`120m` 单图策略）在 `X-M20` 离场下的大周期定义，主表按其策略自身的 `macro_tf = 120m`（收盘反穿 `120m MA20`）计算；若将 `P-G120` 的上级大周期设为 `240m`（收盘反穿 `240m MA20`），则不封顶 `G5` 为 `{diag_xm20_240m['G5_XM20_G120Uses240m_Uncapped']['n']}` 笔 / `{diag_xm20_240m['G5_XM20_G120Uses240m_Uncapped']['net2t_sum_r']:+.2f}R`（`MtM DD {diag_xm20_240m['G5_XM20_G120Uses240m_Uncapped']['mtm_dd_r']:.2f}R`，`MtM Equal-DD {diag_xm20_240m['G5_XM20_G120Uses240m_Uncapped']['mtm_equal_dd_net2t_r']:+.2f}R`），封顶 7 笔 `G6` 为 `{diag_xm20_240m['G6_XM20_G120Uses240m_Cap7']['n']}` 笔 / `{diag_xm20_240m['G6_XM20_G120Uses240m_Cap7']['net2t_sum_r']:+.2f}R`（`MtM DD {diag_xm20_240m['G6_XM20_G120Uses240m_Cap7']['mtm_dd_r']:.2f}R`，`MtM Equal-DD {diag_xm20_240m['G6_XM20_G120Uses240m_Cap7']['mtm_equal_dd_net2t_r']:+.2f}R`）。",
            ],
            "table": {
                "columns": [
                    ("group", "Group"),
                    ("y2021", "2021 R"),
                    ("y2022", "2022 R"),
                    ("y2023", "2023 R"),
                    ("y2024", "2024 R"),
                    ("y2025", "2025 R"),
                    ("y2026", "2026 R"),
                    ("r48_contrib", "Run48 (N / R)"),
                    ("g120_contrib", "P-G120 (N / R)"),
                    ("h05_contrib", "P-H05 (N / R)"),
                ],
                "rows": yearly_strat_rows,
            },
        },
        {
            "heading": "4. 双口径交叉核对表：各策略按新离场重做 K=1 占仓（主表实盘口径） vs 固定 X-0 的 K=1 入场集合仅替换离场（Run 61 配对口径）",
            "bullets": [
                "主表（`Re-gated K=1 per Exit`）反映实盘真实运行：各策略自身的单品种 `K=1` 槽位何时释放由当前离场规则（`X-0 / X-CH3 / X-M20`）的真实保本/平仓时刻决定。",
                "对照口径（`Fixed X-0 K=1 Entries`）固定 `X-0` 下各策略已接受的 `1791 + 3163 + 199 = 5153` 笔入场交易不变，仅将每笔离场替换为 `X-0 / X-CH3 / X-M20` 后再做 `Uncapped / Cap7` 组合过滤，便于与 `Run 60/61` 固定入场配对表直接对照。",
            ],
            "table": {
                "columns": [
                    ("group", "Group"),
                    ("regat_n_net2t", "ReGated K1: N / Net2t R"),
                    ("regat_dd_eq", "ReGated: MtM DD (EqR) / Closed DD (EqR)"),
                    ("fixed_n_net2t", "Fixed X0 K1: N / Net2t R"),
                    ("fixed_dd_eq", "Fixed X0: MtM DD (EqR) / Closed DD (EqR)"),
                    ("fixed_p1_p2_p3", "Fixed X0: P1 / P2 / P3 R"),
                    ("fixed_peak_unbe", "Fixed Peak Unbe"),
                ],
                "rows": fixed_entry_comparison_rows,
            },
        },
    ]

    result_json: dict[str, Any] = {
        "title": "Run 66: 最终组合检验（Run 48 + P-G120 + P-H05 三策略分仓 × X-0 / X-CH3 / X-M20 × 不封顶 / 封顶 7 笔）全历史报告",
        "batch_info": {
            "pre_registered_groups_count": 6,
            "cap_unbreakeven_limit": 7,
            "data_cutoff": DATA_CUTOFF,
            "n_random_seeds": N_RANDOM_SEEDS,
            "years_covered": [2021, 2022, 2023, 2024, 2025, 2026],
            "group_index_tokens": [1, 2, 3, 4, 5, 6, 7],
            "fixed_x0_k1_counts": {"Run48": 1791, "P_G120": 3163, "P_H05": 199, "Total": 5153},
            "reference_hashes": {
                "run48": "79a4c708786d",
                "run56": "416d9bde938f",
                "run60": "4244abfe72d2",
                "run64": "b6265649834a",
            },
        },
        "manifest": core.build_core_manifest(DATA_CUTOFF),
        "lookahead_audit": lookahead_audit,
        "account_summary": account_summary,
        "by_pair": by_pair_baseline,
        "six_group_evaluations": six_group_evaluations,
        "fixed_x0_entry_evaluations": fixed_x0_entry_evaluations,
        "diagnostic_xm20_g120_uses_240m": diag_xm20_240m,
        "sections": sections,
    }

    core.write_json_and_report(
        result_json=result_json,
        json_path=HERE / "results.json",
        report_path=HERE / "report.md",
    )
    print(f"[{time.time() - t0:5.1f}s] Run 66 completed! Saved results.json and report.md.", flush=True)


if __name__ == "__main__":
    main()
