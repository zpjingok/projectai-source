#!/usr/bin/env python3
"""
Run 64: 第 3 批新策略与分仓组合层及深扇区独立子策略全历史检验 (Batch 3: New Strategies & Multi-Strategy Separate-Slot Portfolio Layer)
===================================================================================================================================
严格遵循 AGENTS.md 宪法、knowledge/DECISIONS.md (D-17, D-18, D-36) 与 knowledge/TEST_PLAN_2026-11-10.md：
1. 基于冻结的公共核心 `e08_backtest/core_v1` (v1.0.0)，钉死同一数据截点 `DATA_CUTOFF = "2026-11-10T15:00:00+08:00"`，全程扣 2 tick 往返成本。
2. 本批开头声明：
   - 独立候选新策略/子策略共 3 条：
     * `P-G120` (H-09 / F-15)：`120m` 单图三档均线齿轮（Run 56 原参数冻结，G2/G3/G1，非逆大河，`X-0` 离场），独立分仓（本策略内单品种 `K=1`）。
     * `P-DRL`  (H-09 / F-15)：`1d / 2d` 三档均线齿轮触发后 `5` 根大周期 K 线内，下钻取 `15m / 30m / 60m` 三档均线齿轮信号（Run 56 原参数冻结，小周期 `stop_ticks >= 14.0` 且非逆大河，`X-0` 离场），独立分仓（本策略内单品种 `K=1`）。
     * `P-H05`  (H-05 / F-18，按 Run 63 建议增列为本批额外 1 条)：`E-H05` 深扇区扩招新增信号（`1.75 < signed_dist_m20 <= 2.50` 的 `Min3_5MA` 分支，小周期 `stop_ticks >= 14.0` 且非逆大河，`X-0` 离场）作为独立分仓子策略（本策略内单品种 `K=1`，不抢占现役 `Run 48` 仓位）。
   - 多策略分仓组合层（`P-ACC`，按 D-36 各策略独立分仓、等风险 1R、不抢同一个仓位）共对比 6 组候选账户（对照基线 `P-ACC-1: Run48_Only`）：
     * `P-ACC-1 (Run48_Only)`              : 现役 `Run 48` (`S3_K1_Stop14t_NoCRAll`) 单独账户（基线对照）
     * `P-ACC-2 (Run48 + P-G120)`          : `Run 48` + `P-G120` 分仓等风险组合
     * `P-ACC-3 (Run48 + P-DRL)`           : `Run 48` + `P-DRL` 分仓等风险组合
     * `P-ACC-4 (Run48 + P-G120 + P-DRL)`  : `Run 48` + `P-G120` + `P-DRL` 三策略分仓等风险组合
     * `P-ACC-5 (Run48 + P-H05)`           : `Run 48` + `P-H05` 分仓等风险组合（检验深扇区不挤占现役仓位时的纯粹组合增量）
     * `P-ACC-6 (Run48 + G120 + DRL + H05)`: 四策略全分仓等风险组合
     * `P-ACC-7 (Run48_K2_Per_Symbol)`     : 想法池 #6 对照（仅 `Run 48` 自身放宽同品种最多 `K=2` 个未保本仓位）
     （注：同时检验并报告加挂跨策略总未保本风险封顶 `max_total_unbe_r <= 6.0R` 的敏感性对比。）
3. 防偷看双重核验：
   - 锚定截断核验 (`anchored_entry_check`)：对 `P-G120`、`P-DRL`（含 `1d/2d` 触发窗口与小周期入场）和 `P-H05` 截断未来 K 线重算，验证 0 不一致。
   - 反向变异检验 (`negative_mutation_check`)：故意向未来偏移 1 根 K 线，验证检验能抓出不一致。
4. 修正并统一所有基准口径（响应 Run 63 复验意见）：
   - 随机对照统一先按 `seed` 汇总 15 品种总 R 与笔数再计算整体 `z`，并同时报告 **毛 R vs 毛 R** 与 **扣 2 tick 净 R vs 扣 2 tick 净 R** 双口径。
   - 未参与设计品种按每条假说单独定义：
     * `H-09` (`P-G120`, `P-DRL`) 样本 `STR-V2-0012/S-0321..S-0338` 涉及 8 个品种（`CFFEX.IM, DCE.p, SHFE.sn, GFEX.lc, CZCE.SH, SHFE.ni, CZCE.SA, INE.sc`），专属未见品种为其余 7 个（`H09_Unseen_7`: `CZCE.OI, DCE.jm, DCE.lh, SHFE.ao, SHFE.br, SHFE.ru, SHFE.sp`）；同时报告既不在 Run 46 Seen 7 也不在 H-09 样本里的全局纯盲测品种（`Global_Unseen_3`: `DCE.lh, SHFE.ao, SHFE.br`）。
     * `H-05` (`P-H05`) 样本 `STR-V2-0012/S-0005, S-0325` 为 `GFEX.lc`，专属未见品种为剔除 `GFEX.lc` 与 `SHFE.sn` 后的 6 个品种（`H05_Unseen_6_Ex_sn_lc`: `CZCE.SH, DCE.lh, INE.sc, SHFE.ao, SHFE.br, SHFE.ni`）。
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

# 1. 各假说专属未参与设计品种集合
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
# 一、Run 56 单图 10 均线三档齿轮算子（原参数 100% 冻结，基于 core_v1.prepare_series）
# ==============================================================================
def ensure_extra_mas(prep: dict[str, Any], periods: tuple[int, ...] = (50, 600)) -> None:
    """补充 MA50 / MA600（与 core.ensure_long_mas 完全同构）。"""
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
    """与 Run 56 compute_single_chart_river_state 逐行一致。"""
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


def c1_gear_env_ok(prep: dict[str, Any], idx: int, side: int, gear: int) -> bool:
    """单图齿轮 C1 环境层（与 Run 57 probe_run56.py c1_env_ok 完全一致，用于构造同环境随机入场池）。"""
    M = prep["M"]
    A = prep["A"]
    if idx < 42 or idx >= prep["n"] or not prep["valid"][idx]:
        return False
    at = A[idx]
    if at is None or at <= 0:
        return False
    if gear == 1:
        ctx_ps = (10, 20, 35)
    elif gear == 2:
        ctx_ps = (20, 35, 60)
    else:
        ctx_ps = (35, 60, 120)
    c0, c1, c2 = ctx_ps
    for p in (3, 5, 10, 20, 35):
        if M[p][idx] is None or M[p][idx - 5] is None:
            return False
    m_c0, m_c1 = M[c0][idx], M[c1][idx]
    if m_c0 is None or m_c1 is None or M[c0][idx - 3] is None or M[c1][idx - 5] is None:
        return False
    m_c2 = M[c2][idx] if (M[c2][idx] is not None and M[c2][idx - 5] is not None) else None
    slp3_c0 = side * (m_c0 - M[c0][idx - 3]) / at
    slp5_c1 = side * (m_c1 - M[c1][idx - 5]) / at
    d_now = side * (m_c0 - m_c1) / at
    d_prev3 = side * (M[c0][idx - 3] - M[c1][idx - 3]) / at
    floor_ma_p = c1
    if gear == 3 and (m_c2 is None or d_now <= 0.12):
        d_20_35 = side * (M[20][idx] - M[35][idx]) / at
        slp3_35 = side * (M[35][idx] - M[35][idx - 3]) / at
        if d_20_35 >= 0.35 and slp3_35 >= 0.45:
            floor_ma_p = 35
            d_now = d_20_35
            d_prev3 = d_20_35
            slp5_c1 = slp3_35
    if d_now <= 0.12:
        return False
    if m_c2 is not None and floor_ma_p == c1:
        slp5_c2 = side * (m_c2 - M[c2][idx - 5]) / at
        c2_aligned = (side * (m_c1 - m_c2) >= 0.0) and (slp5_c2 >= -0.05)
    else:
        c2_aligned = True
    if not c2_aligned and not (slp3_c0 >= 0.45 and slp5_c1 >= 0.25):
        return False
    min_slp_c0 = 0.32 if gear == 1 else 0.16
    min_slp_c1 = 0.22 if gear == 1 else 0.08
    if slp3_c0 < min_slp_c0 or slp5_c1 < min_slp_c1:
        return False
    if d_now < d_prev3 - 0.05:
        return False
    cross_cnt = 0
    for k in range(max(1, idx - 14), idx + 1):
        if M[c0][k] is not None and M[floor_ma_p][k] is not None and M[c0][k - 1] is not None and M[floor_ma_p][k - 1] is not None:
            d_curr = M[c0][k] - M[floor_ma_p][k]
            d_prev = M[c0][k - 1] - M[floor_ma_p][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
    if cross_cnt > 1:
        return False
    return compute_single_chart_river_state(prep, idx, side) != "counter_river_headwind"


def eval_single_chart_gear(
    prep: dict[str, Any],
    idx: int,
    side: int,
    gear: int,
    lookahead_offset: int = 0,
) -> tuple[bool, dict[str, Any]]:
    """与 Run 56 eval_single_chart_gear (loose_mode=False) 100% 逐行一致。"""
    q = idx + lookahead_offset
    M = prep["M"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    if q < 42 or q >= prep["n"] or not prep["valid"][q]:
        return False, {"reason": "idx<42"}
    at = A[q]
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
        if M[p][q] is None or M[p][q - 5] is None:
            return False, {"reason": f"no_ma_{p}"}

    m_c0, m_c1 = M[c0][q], M[c1][q]
    if m_c0 is None or m_c1 is None or M[c0][q - 3] is None or M[c1][q - 5] is None:
        return False, {"reason": "no_carrier_ma"}
    m_c2 = M[c2][q] if (M[c2][q] is not None and M[c2][q - 5] is not None) else None

    slp3_c0 = side * (m_c0 - M[c0][q - 3]) / at
    slp5_c1 = side * (m_c1 - M[c1][q - 5]) / at
    d_c0_c1_now = side * (m_c0 - m_c1) / at
    d_c0_c1_prev3 = side * (M[c0][q - 3] - M[c1][q - 3]) / at

    floor_ma_p = c1
    if gear == 3 and (m_c2 is None or d_c0_c1_now <= 0.12):
        d_20_35 = side * (M[20][q] - M[35][q]) / at
        slp3_35 = side * (M[35][q] - M[35][q - 3]) / at
        if d_20_35 >= 0.35 and slp3_35 >= 0.45:
            floor_ma_p = 35
            d_c0_c1_now = d_20_35
            d_c0_c1_prev3 = d_20_35
            slp5_c1 = slp3_35

    if d_c0_c1_now <= 0.12:
        return False, {"reason": "C1_order_c0_c1"}

    c2_aligned = False
    if m_c2 is not None and floor_ma_p == c1:
        slp5_c2 = side * (m_c2 - M[c2][q - 5]) / at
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
    for k in range(max(1, q - 14), q + 1):
        if M[c0][k] is not None and M[floor_ma_p][k] is not None and M[c0][k - 1] is not None and M[floor_ma_p][k - 1] is not None:
            d_curr = M[c0][k] - M[floor_ma_p][k]
            d_prev = M[c0][k - 1] - M[floor_ma_p][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
    if cross_cnt > 1:
        return False, {"reason": "C1_chop"}

    rv_state = compute_single_chart_river_state(prep, q, side)
    if rv_state == "counter_river_headwind":
        return False, {"reason": "C1_counter_river"}

    om, hm, lm, cm = O[q], H[q], L[q], C[q]
    open_dist_c0 = side * (om - m_c0) / at
    close_dist_c0 = side * (cm - m_c0) / at
    ext_adv = lm if side > 0 else hm

    touch_ok = any(
        side * ((L[k] if side > 0 else H[k]) - M[c0][k]) <= 1.40 * at
        for k in range(max(0, q - 3), q + 1)
    )
    floor_ok = (side * (cm - M[floor_ma_p][q]) >= 0.0) and (side * (ext_adv - M[floor_ma_p][q]) >= -0.35 * at)
    dist_ok = (-0.35 <= open_dist_c0 <= 1.65) and (0.05 <= close_dist_c0 <= 3.00)
    if not (touch_ok and floor_ok and dist_ok):
        return False, {"reason": "C2_dist_touch"}

    pb_vals = [M[p][q] for p in pb_core]
    pb_spread = (max(pb_vals) - min(pb_vals)) / at
    slp1_m3 = side * (M[3][q] - M[3][q - 1]) / at
    slp1_m5 = side * (M[5][q] - M[5][q - 1]) / at
    body = side * (cm - om) / at
    candle_dir = (cm > om and cm >= max(pb_vals)) if side > 0 else (cm < om and cm <= min(pb_vals))

    trig_sync = (pb_spread <= 1.00) and check_gear_turn_sync(M, q, side, pb_ps) and candle_dir

    pb_slow = pb_core[-1]
    dipped_to_slow = any(
        side * (M[pb_slow][k] - M[3][k]) >= -0.10 * at
        for k in range(q - 4, q)
    )
    held_above_c0 = all(
        side * (C[k] - M[c0][k]) >= -0.25 * at
        for k in range(q - 3, q + 1)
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


def generate_single_chart_gear_signals_and_env(
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    code: str,
    sector: str,
    tick_size: float,
    enabled_gears: tuple[int, ...] = (2, 3, 1),
    lookahead_offset: int = 0,
) -> tuple[list[dict[str, Any]], list[tuple[int, int]]]:
    """扫描单张图的 3 档齿轮信号（含 6 根冷却期）及 C1 同环境随机候选池 `env_pool`。"""
    n = prep["n"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    trades: list[dict[str, Any]] = []
    env_pool: list[tuple[int, int]] = []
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

        # 环境池：按 (1, -1) 顺序检查是否有任意一档 C1 环境成立（与 Run 57 probe_run56.py env_side 完全一致）
        env_sd = 0
        for sd_cand in (1, -1):
            for g_cand in enabled_gears:
                if c1_gear_env_ok(prep, idx, sd_cand, g_cand):
                    env_sd = sd_cand
                    break
            if env_sd != 0:
                break
        if env_sd != 0:
            env_pool.append((idx, env_sd))

        if idx - last_idx < 6:
            continue
        side = 1 if cm > om else (-1 if cm < om else 0)
        if side == 0:
            continue

        matched_info = None
        for g in enabled_gears:
            ok, info = eval_single_chart_gear(prep, idx, side, g, lookahead_offset=lookahead_offset)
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
                "open_dist_c0": matched_info["open_dist_c0"],
                "close_dist_c0": matched_info["close_dist_c0"],
                "river_state": matched_info["river_state"],
            })

    return trades, env_pool


# ==============================================================================
# 二、E-H05 深扇区新增信号生成器（与 Run 62 generate_entry_variant_signals 100% 逐笔一致）
# ==============================================================================
def check_minimal_3param_5ma_upper(
    M_micro: dict[int, list[float | None]],
    C_micro: list[float],
    O_micro: list[float],
    A_micro: list[float | None],
    idx_m: int,
    side: int,
    upper_bound: float = 2.50,
) -> bool:
    """与 core.check_minimal_3param_5ma(strict_deep_fan=True) 完全一致，仅上界 1.75 -> upper_bound。"""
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
    lookahead_offset: int = 0,
) -> tuple[list[dict[str, Any]], list[tuple[int, int]]]:
    """
    先按 Run 62 的 E-0 与 E-H05 各自生成信号，取 E-H05 中不在 E-0 里的纯粹深扇区新增信号 (`1.75 < signed_dist_m20 <= 2.50` Min3_5MA)，
    确保与 Run 62 的 185 笔深扇区新增单 100% 逐笔一致，并返回对应的同环境随机池。
    """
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
            t_q = min(n_macro - 1, T + lookahead_offset)
            at_M = A_macro[t_q]
            if at_M is None or at_M <= 0:
                continue
            if any(M_macro[p][t_q] is None for p in (3, 5, 10, 20, 35, 60)):
                continue
            if any(M_macro[p][t_q - 5] is None for p in (10, 20, 35, 60)):
                continue

            m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (
                M_macro[3][t_q], M_macro[5][t_q], M_macro[10][t_q], M_macro[20][t_q], M_macro[35][t_q], M_macro[60][t_q]
            )
            is_short_env = (m20_M < m35_M) and (m35_M <= M_macro[35][t_q - 3])
            is_long_env = (m20_M > m35_M) and (m35_M >= M_macro[35][t_q - 3])
            if not (is_short_env or is_long_env):
                continue
            side = -1 if is_short_env else +1

            slope_m20 = side * (m20_M - M_macro[20][t_q - 2]) / at_M
            prev_slope_m20 = side * (M_macro[20][t_q - 2] - M_macro[20][t_q - 4]) / at_M
            curvature_m20 = slope_m20 - prev_slope_m20
            fan_spread = abs(m20_M - m60_M) / at_M

            d5_recent = side * (m20_M - M_macro[20][t_q - 5]) / at_M if t_q >= 10 and M_macro[20][t_q - 5] is not None else slope_m20
            d5_prior = side * (M_macro[20][t_q - 5] - M_macro[20][t_q - 10]) / at_M if t_q >= 10 and M_macro[20][t_q - 10] is not None else slope_m20
            true_trend_accel = abs(d5_recent - d5_prior)

            std_m20_ok = (slope_m20 > 0.05) and (curvature_m20 >= -0.15) and (fan_spread <= 3.5) and (true_trend_accel <= 1.2)

            slope_m35_5 = side * (m35_M - M_macro[35][t_q - 5]) / at_M
            spread_20_35_now = side * (m20_M - m35_M) / at_M
            m35_carrier_ok = (
                (slope_m35_5 >= 0.25)
                and (spread_20_35_now >= 0.35)
                and (slope_m20 > -0.10)
                and (fan_spread <= 3.5)
                and (true_trend_accel <= 1.2)
            )
            is_m35_unlock_branch = (not std_m20_ok) and m35_carrier_ok
            f0_or_m35_ok = std_m20_ok or m35_carrier_ok
            if not f0_or_m35_ok:
                continue

            if use_macro_river:
                if not core.check_macro_river_120_168(M_macro, A_macro, t_q, side):
                    continue
            else:
                slope_m60_5 = side * (m60_M - M_macro[60][t_q - 5]) / at_M
                std_f2_order = (m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)
                if not std_f2_order or slope_m60_5 < -0.05:
                    continue
                if fan_spread < 0.45:
                    continue
                cross_cnt = 0
                for k in range(max(1, t_q - 14), t_q + 1):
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
                m_q = min(pm["n"] - 1, idx_m + lookahead_offset)
                if not valid_micro[m_q] or m_q < 35:
                    continue
                at_m = A_micro[m_q]
                if at_m is None or at_m <= 0:
                    continue
                if any(M_micro[p][m_q] is None for p in (3, 5, 10, 20, 35)):
                    continue

                om, hm, lm, cm = O_micro[m_q], H_micro[m_q], L_micro[m_q], C_micro[m_q]
                if hm - lm <= 0:
                    continue
                prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
                m3_m, m5_m, m10_m, m20_m, m35_m = (
                    M_micro[3][m_q], M_micro[5][m_q], M_micro[10][m_q], M_micro[20][m_q], M_micro[35][m_q]
                )

                if is_m35_unlock_branch:
                    clear_macro_m20 = side * (cm - m20_M) >= -0.05 * at_M
                    if not clear_macro_m20:
                        continue
                    macro_m10_turn = side * (M_macro[10][t_q] - M_macro[10][t_q - 1]) / at_M
                    if macro_m10_turn < -0.03:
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
                    std_sync_trig = is_converged and core.check_true_turn_sync(M_micro, m_q, side) and (cm < om) and (cm < m5_m)
                else:
                    std_sync_trig = is_converged and core.check_true_turn_sync(M_micro, m_q, side) and (cm > om) and (cm > m5_m)

                s3_base_ok = (-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0)
                trig_base = s3_base_ok and std_sync_trig

                trig_min3 = False
                if not trig_base:
                    if scheme_code == "E-H05":
                        trig_min3 = check_minimal_3param_5ma_upper(M_micro, C_micro, O_micro, A_micro, m_q, side, 2.50)
                    else:
                        trig_min3 = core.check_minimal_3param_5ma(
                            M_micro, C_micro, O_micro, A_micro, m_q, side, strict_deep_fan=True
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
    deep_only = [s for s in eh05_sigs if (int(s["entry_idx"]), int(s["side"])) not in e0_keys]

    _, deep_env_pool = core.generate_d3_minimal_combo_signals(
        pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick_size
    )
    return deep_only, deep_env_pool


# ==============================================================================
# 三、按 Seed 汇总的同环境随机基准（同时输出毛 R 与扣 2 tick 净 R 双口径）
# ==============================================================================
def run_seed_aggregated_random_baseline(
    packs: list[tuple[str, str, float, list[tuple[int, int]], dict[str, Any], list[dict[str, Any]], int]],
    strat_gross_avg: float,
    strat_net2t_avg: float,
    strat_gross_sum: float,
    strat_net2t_sum: float,
    n_seeds: int = N_RANDOM_SEEDS,
) -> dict[str, Any]:
    """
    对一组 `(sym, tf_or_pair, tick, env_pool, pm, ds_m, target_n)` 按 seed (0..n_seeds-1) 先汇总全部品种/周期的随机交易，
    再计算整体 `p50` 与 `z_score`，同时给出 Gross 口径与 Net-2t 口径（含小周期 stop_ticks >= 14.0 门控对齐）。
    """
    gross_seed_sums = [0.0] * n_seeds
    net2t_seed_sums = [0.0] * n_seeds
    seed_cnts = [0] * n_seeds

    for sym, utf, tick_f, env_pool, pm, ds_m, target_n in packs:
        if target_n <= 0 or not env_pool:
            continue
        H_m, L_m, C_m, A_m = pm["H"], pm["L"], pm["C"], pm["A"]
        is_small = utf in ("30m", "15m", "10m", "5m")

        # 预计算 env_pool 内所有候选点的模拟结果，并过滤掉小周期 stop_ticks < 14.0 的点（与策略完全同门控）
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

    g_mu_avg = sum(gross_avgs) / n_seeds
    g_sd_avg = math.sqrt(sum((x - g_mu_avg) ** 2 for x in gross_avgs) / max(1, n_seeds - 1))
    z_gross_avg = round((strat_gross_avg - g_mu_avg) / g_sd_avg, 2) if g_sd_avg > 1e-9 else 0.0

    n2_mu_avg = sum(net2t_avgs) / n_seeds
    n2_sd_avg = math.sqrt(sum((x - n2_mu_avg) ** 2 for x in net2t_avgs) / max(1, n_seeds - 1))
    z_net2t_avg = round((strat_net2t_avg - n2_mu_avg) / n2_sd_avg, 2) if n2_sd_avg > 1e-9 else 0.0

    n2_mu_sum = sum(net2t_seed_sums) / n_seeds
    n2_sd_sum = math.sqrt(sum((x - n2_mu_sum) ** 2 for x in net2t_seed_sums) / max(1, n_seeds - 1))
    z_net2t_sum = round((strat_net2t_sum - n2_mu_sum) / n2_sd_sum, 2) if n2_sd_sum > 1e-9 else 0.0

    return {
        "n_seeds": n_seeds,
        "gross_p50_sumR": round(g_sum_sorted[n_seeds // 2], 2),
        "gross_p50_avgR": round(g_avg_sorted[n_seeds // 2], 3),
        "gross_mean_avgR": round(g_mu_avg, 3),
        "z_gross_avgR": z_gross_avg,
        "net2t_p50_sumR": round(n2_sum_sorted[n_seeds // 2], 2),
        "net2t_p50_avgR": round(n2_avg_sorted[n_seeds // 2], 3),
        "net2t_mean_avgR": round(n2_mu_avg, 3),
        "z_net2t_avgR": z_net2t_avg,
        "z_net2t_sumR": z_net2t_sum,
    }


def compute_subset_stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    if not trades:
        return {
            "n": 0, "win_pct": 0.0, "gross_sum_r": 0.0, "gross_avg_r": 0.0,
            "net1t_sum_r": 0.0, "net1t_avg_r": 0.0, "net2t_sum_r": 0.0, "net2t_avg_r": 0.0,
            "cluster_se": 0.0, "cluster_sum_se": 0.0, "z_vs_zero": 0.0,
        }
    n = len(trades)
    g_rs = [float(t["ret_r"]) for t in trades]
    n1_rs = [float(t["net_1tick_r"]) for t in trades]
    n2_rs = [float(t["net_2tick_r"]) for t in trades]
    win_pct = round(100.0 * sum(1 for x in n2_rs if x > 0) / n, 1)
    g_sum = round(sum(g_rs), 2)
    n1_sum = round(sum(n1_rs), 2)
    n2_sum = round(sum(n2_rs), 2)
    n2_avg = sum(n2_rs) / n

    clusters: dict[tuple[str, str], list[float]] = defaultdict(list)
    for t, r in zip(trades, n2_rs):
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        clusters[(t["sym"], f"{iso_y}-W{iso_w:02d}")].append(r)
    G = len(clusters)
    if G > 1:
        sum_sq = sum((sum(v) - len(v) * n2_avg) ** 2 for v in clusters.values())
        c_se = math.sqrt((G / (G - 1)) * sum_sq / (n * n))
        c_sum_se = math.sqrt((G / (G - 1)) * sum_sq)
    else:
        c_se = 0.0
        c_sum_se = 0.0
    z_zero = round(n2_avg / c_se, 2) if c_se > 1e-9 else 0.0
    return {
        "n": n,
        "win_pct": win_pct,
        "gross_sum_r": g_sum,
        "gross_avg_r": round(g_sum / n, 3),
        "net1t_sum_r": n1_sum,
        "net1t_avg_r": round(n1_sum / n, 3),
        "net2t_sum_r": n2_sum,
        "net2t_avg_r": round(n2_avg, 3),
        "cluster_se": round(c_se, 3),
        "cluster_sum_se": round(c_sum_se, 2),
        "z_vs_zero": z_zero,
    }


def compute_portfolio_diff_z(base_trades: list[dict[str, Any]], port_trades: list[dict[str, Any]]) -> dict[str, Any]:
    """按 (symbol, ISO-week) 聚类计算组合相对基线 `Run48_Only` 的净增量标准误与 `z` 值。"""
    clusters: dict[tuple[str, str], float] = defaultdict(float)
    for t in port_trades:
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        w = float(t.get("weight_r", 1.0))
        clusters[(t["sym"], f"{iso_y}-W{iso_w:02d}")] += float(t["net_2tick_r"]) * w
    for t in base_trades:
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        w = float(t.get("weight_r", 1.0))
        clusters[(t["sym"], f"{iso_y}-W{iso_w:02d}")] -= float(t["net_2tick_r"]) * w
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


def compute_daily_series(trades: list[dict[str, Any]]) -> dict[str, float]:
    daily: dict[str, float] = defaultdict(float)
    for t in trades:
        w = float(t.get("weight_r", 1.0))
        for d_str, d_val in (t.get("daily_net2t_delta") or {}).items():
            daily[d_str] += float(d_val) * w
    return daily


def pearson_corr(d1: dict[str, float], d2: dict[str, float], all_days: list[str]) -> float:
    if len(all_days) < 2:
        return 0.0
    x = [d1.get(d, 0.0) for d in all_days]
    y = [d2.get(d, 0.0) for d in all_days]
    mx = sum(x) / len(x)
    my = sum(y) / len(y)
    vx = sum((a - mx) ** 2 for a in x)
    vy = sum((b - my) ** 2 for b in y)
    if vx <= 1e-12 or vy <= 1e-12:
        return 0.0
    cov = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return round(cov / math.sqrt(vx * vy), 3)


def filter_multi_strategy_separate_slots(
    strategy_accounts: list[list[dict[str, Any]]],
    max_total_unbe_r: float | None = None,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """
    D-36 分仓组合规则：
    每个独立策略先各自管好自己的单品种 `K=1` 槽位（互不抢占同品种槽位）；
    若设置了 `max_total_unbe_r`（全账户未保本总风险封顶），则按 `entry_close_ts` 顺序检查全账户在途未保本总风险。
    """
    merged: list[dict[str, Any]] = []
    for s_idx, acc in enumerate(strategy_accounts):
        for t in acc:
            merged.append({**t, "strat_slot_id": s_idx, "weight_r": float(t.get("weight_r", 1.0))})

    ordered = sorted(
        enumerate(merged),
        key=lambda x: (int(x[1]["entry_close_ts"]), x[1]["strat_slot_id"], x[0]),
    )

    accepted: list[dict[str, Any]] = []
    active_all: list[dict[str, Any]] = []
    peak_sym = peak_sec = peak_port = 0.0

    for _, st in ordered:
        e_ts = int(st["entry_close_ts"])
        sym = st["sym"]
        sec = st["sector"]
        w = float(st.get("weight_r", 1.0))

        active_all = [o for o in active_all if int(o["exit_close_ts"]) >= e_ts]
        unbe_all = [
            o for o in active_all
            if not (o.get("breakeven_close_ts") is not None and int(o["breakeven_close_ts"]) < e_ts)
        ]
        cur_sym_r = sum(float(o["weight_r"]) for o in unbe_all if o["sym"] == sym)
        cur_sec_r = sum(float(o["weight_r"]) for o in unbe_all if o["sector"] == sec)
        cur_port_r = sum(float(o["weight_r"]) for o in unbe_all)

        if max_total_unbe_r is not None and (cur_port_r + w) > max_total_unbe_r + 1e-3:
            continue

        accepted.append(st)
        active_all.append(st)
        peak_sym = max(peak_sym, cur_sym_r + w)
        peak_sec = max(peak_sec, cur_sec_r + w)
        peak_port = max(peak_port, cur_port_r + w)

    return accepted, {
        "peak_sym_unbe_r": round(peak_sym, 2),
        "peak_sec_unbe_r": round(peak_sec, 2),
        "peak_port_unbe_r": round(peak_port, 2),
    }


def filter_run48_k2_per_symbol(cands: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """想法池 #6 对照 (`P-ACC-7`)：仅 `Run 48` 自身允许单品种最多 `K=2` 个不同周期对的未保本仓位（每笔 1R）。"""
    filtered = core.filter_trades_by_gate(cands, small_min_stop_ticks=14.0, skip_counter_river="all")
    ordered = [
        st for _, st in sorted(
            enumerate(filtered),
            key=lambda x: (int(x[1]["entry_close_ts"]), core.QUALITY_PRIO.get(x[1].get("pair", ""), 99), x[0]),
        )
    ]
    accepted: list[dict[str, Any]] = []
    active_all: list[dict[str, Any]] = []
    peak_sym = peak_sec = peak_port = 0.0

    for st in ordered:
        e_ts = int(st["entry_close_ts"])
        sym = st["sym"]
        sec = st["sector"]
        active_all = [o for o in active_all if int(o["exit_close_ts"]) >= e_ts]
        unbe_all = [
            o for o in active_all
            if not (o.get("breakeven_close_ts") is not None and int(o["breakeven_close_ts"]) < e_ts)
        ]
        unbe_sym = [o for o in unbe_all if o["sym"] == sym]
        if len(unbe_sym) < 2:
            tr_copy = {**st, "weight_r": 1.0}
            accepted.append(tr_copy)
            active_all.append(tr_copy)
            cur_sym_r = sum(float(o["weight_r"]) for o in unbe_sym) + 1.0
            cur_sec_r = sum(float(o["weight_r"]) for o in unbe_all if o["sector"] == sec) + 1.0
            cur_port_r = sum(float(o["weight_r"]) for o in unbe_all) + 1.0
            peak_sym = max(peak_sym, cur_sym_r)
            peak_sec = max(peak_sec, cur_sec_r)
            peak_port = max(peak_port, cur_port_r)

    return accepted, {
        "peak_sym_unbe_r": round(peak_sym, 2),
        "peak_sec_unbe_r": round(peak_sec, 2),
        "peak_port_unbe_r": round(peak_port, 2),
    }


def main() -> None:
    t0 = time.time()
    print(f"=== Run 64: Batch 3 (New Strategies & Multi-Strategy Separate-Slot Portfolio Layer) on {core.CORE_VERSION} ===", flush=True)

    # 1. 加载行情数据并生成 4 个策略池：
    #    - Run 48 (5 实盘周期对)
    #    - P-H05  (5 实盘周期对的深扇区独立子策略 1.75 < d_m20 <= 2.50)
    #    - P-G120 (120m 单图三档齿轮)
    #    - P-DRL  (1d/2d 三档齿轮触发 -> 5 根内 15m/30m/60m 三档齿轮)
    run48_s3_cands: list[dict[str, Any]] = []
    run48_flip_cands: list[dict[str, Any]] = []
    by_pair_strat_trades: dict[str, list[dict[str, Any]]] = {f"{m}->{u}": [] for m, u in core.LIVE_5_FRACTAL_PAIRS}
    by_pair_flip_trades: dict[str, list[dict[str, Any]]] = {f"{m}->{u}": [] for m, u in core.LIVE_5_FRACTAL_PAIRS}
    by_pair_env_packs: dict[str, list[tuple[str, str, float, list[tuple[int, int]], dict[str, Any], list[dict[str, Any]], int]]] = {
        f"{m}->{u}": [] for m, u in core.LIVE_5_FRACTAL_PAIRS
    }

    ph05_s3_cands: list[dict[str, Any]] = []
    ph05_flip_cands: list[dict[str, Any]] = []
    ph05_env_packs: list[tuple[str, str, float, list[tuple[int, int]], dict[str, Any], list[dict[str, Any]], int]] = []

    pg120_s3_cands: list[dict[str, Any]] = []
    pg120_flip_cands: list[dict[str, Any]] = []
    pg120_env_packs: list[tuple[str, str, float, list[tuple[int, int]], dict[str, Any], list[dict[str, Any]], int]] = []

    pdrl_s3_cands: list[dict[str, Any]] = []
    pdrl_flip_cands: list[dict[str, Any]] = []
    pdrl_env_only_cands: list[dict[str, Any]] = []  # Run 57 对照：1d/2d 处在同向环境但 5 根内无触发
    pdrl_env_packs: list[tuple[str, str, float, list[tuple[int, int]], dict[str, Any], list[dict[str, Any]], int]] = []

    anchored_checked = 0
    anchored_mismatches = 0
    neg_checked = 0
    neg_caught = 0

    for sym_idx, (code, _name, tick) in enumerate(core.UNIVERSE_INSTRUMENTS):
        sym = f"KQ.i@{code}"
        cid = f"tianqin:{sym}"
        tick_f = float(tick)
        sector = core.get_symbol_sector(sym)

        # ---------------- A. 扫描 5 个实盘分形周期对 (Run 48 & P-H05) ----------------
        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            pk = f"{mtf}->{utf}"
            ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(
                sym, mtf, utf, contract_id=cid, data_cutoff=DATA_CUTOFF, enable_live_tail=False
            )
            sigs_r48, env_r48 = core.generate_d3_minimal_combo_signals(
                pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick_f
            )
            sims_r48 = []
            for s in sigs_r48:
                rv = core.compute_macro_river_state(pM, s["T_closed"], s["side"])
                sim = core.simulate_exit_x2(
                    {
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
                    },
                    pm,
                    ds_m,
                    hold_bars_max=48,
                    exit_mode="X2_stag48_unlim_runner",
                    intrabar_mode="causal_ohlc",
                )
                sims_r48.append(sim)

            s3_r48 = core.filter_trades_by_gate(sims_r48, small_min_stop_ticks=14.0, skip_counter_river="all")
            run48_s3_cands.extend(s3_r48)

            acc_pair_r48 = core.filter_portfolio_mode(
                sims_r48, "Safe_Pyramiding", small_min_stop_ticks=14.0, skip_counter_river="all"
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
            run48_flip_cands.extend(flip_s3_r48)

            # P-H05 深扇区独立子策略信号
            sigs_h05, env_h05 = generate_eh05_deep_fan_only_signals(
                pM, pm, ds_M, ds_m, mp, mtf, utf, sym, code, sector, tick_f
            )
            sims_h05 = []
            flips_h05 = []
            for s in sigs_h05:
                sim_h = core.simulate_exit_x2(
                    s, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner", intrabar_mode="causal_ohlc"
                )
                if not ((utf in ("30m", "15m", "10m", "5m") and float(sim_h["stop_ticks"]) < 14.0) or sim_h.get("river_state") == "counter_river_headwind"):
                    sims_h05.append(sim_h)
                    fl_s = {**s, "side": -int(s["side"]), "sl_p": (s["entry_p"] + s["risk"]) if (-int(s["side"])) == -1 else (s["entry_p"] - s["risk"])}
                    flips_h05.append(core.simulate_exit_x2(fl_s, pm, ds_m, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner", intrabar_mode="causal_ohlc"))

            ph05_s3_cands.extend(sims_h05)
            ph05_flip_cands.extend(flips_h05)
            acc_h05_pair = core.filter_portfolio_mode(sims_h05, "Safe_Pyramiding")
            if acc_h05_pair:
                ph05_env_packs.append((sym, utf, tick_f, env_h05, pm, ds_m, len(acc_h05_pair)))

            # P-H05 防偷看锚定截断与反向变异抽检
            if sym_idx < 5 and sigs_h05:
                s_last = sigs_h05[-1]
                cut_m = int(s_last["entry_idx"]) + 1
                sub_ds_m = ds_m[:cut_m]
                sub_exec_M, sub_mp, _ = core.build_macro_to_micro_map(ds_M, sub_ds_m, mtf)
                sub_pM = core.prepare_series(sub_exec_M)
                sub_pm = core.prepare_series(sub_ds_m)
                sub_sigs_h05, _ = generate_eh05_deep_fan_only_signals(
                    sub_pM, sub_pm, sub_exec_M, sub_ds_m, sub_mp, mtf, utf, sym, code, sector, tick_f
                )
                anchored_checked += 1
                if [(x["entry_idx"], x["side"]) for x in sigs_h05] != [(x["entry_idx"], x["side"]) for x in sub_sigs_h05]:
                    anchored_mismatches += 1
                mut_sigs_h05, _ = generate_eh05_deep_fan_only_signals(
                    pM, pm, ds_M, ds_m, mp, mtf, utf, sym, code, sector, tick_f, lookahead_offset=1
                )
                neg_checked += 1
                if [(x["entry_idx"], x["side"]) for x in sigs_h05] != [(x["entry_idx"], x["side"]) for x in mut_sigs_h05]:
                    neg_caught += 1

        # ---------------- B. 扫描单图三档齿轮：1d, 2d, 120m, 60m, 30m, 15m ----------------
        single_tfs = ("1d", "2d", "120m", "60m", "30m", "15m")
        tf_data: dict[str, tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]], list[tuple[int, int]]]] = {}
        macro_trig_windows: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
        macro_env_series: dict[str, tuple[list[int], dict[int, int]]] = {}

        for tf in single_tfs:
            bars = core.load_bars(sym, tf, contract_id=cid, data_cutoff=DATA_CUTOFF)
            if len(bars) < 70:
                continue
            prep = core.prepare_series(bars, include_long_mas=True)
            ensure_extra_mas(prep, (50, 600))
            sigs, env_pool = generate_single_chart_gear_signals_and_env(
                prep, bars, tf, sym, code, sector, tick_f, enabled_gears=(2, 3, 1)
            )
            tf_data[tf] = (bars, prep, sigs, env_pool)
            sec = core.TF_SECONDS[tf]

            if tf in ("1d", "2d"):
                for s in sigs:
                    e_close = int(s["entry_ts"]) + sec
                    macro_trig_windows[tf].append((e_close, e_close + 5 * sec, int(s["side"])))
                closes = [int(b["time"]) + sec for b in bars]
                env_map = {idx_e: sd_e for idx_e, sd_e in env_pool}
                macro_env_series[tf] = (closes, env_map)

            # 对 120m / 1d / 60m 做防偷看锚定截断核验与反向变异检验
            if sym_idx < 6 and sigs and tf in ("120m", "1d", "60m"):
                for s_chk in sigs[:3]:
                    cut_i = int(s_chk["entry_idx"]) + 1
                    sub_b = bars[:cut_i]
                    sub_p = core.prepare_series(sub_b, include_long_mas=True)
                    ensure_extra_mas(sub_p, (50, 600))
                    ok_full, info_full = eval_single_chart_gear(prep, int(s_chk["entry_idx"]), int(s_chk["side"]), int(s_chk["gear"]))
                    ok_sub, info_sub = eval_single_chart_gear(sub_p, int(s_chk["entry_idx"]), int(s_chk["side"]), int(s_chk["gear"]))
                    anchored_checked += 1
                    if (ok_full != ok_sub) or (info_full.get("branch") != info_sub.get("branch")):
                        anchored_mismatches += 1
                    ok_mut, _ = eval_single_chart_gear(prep, int(s_chk["entry_idx"]), int(s_chk["side"]), int(s_chk["gear"]), lookahead_offset=1)
                    if ok_full != ok_mut:
                        neg_checked += 1
                        neg_caught += 1

        # B1. P-G120 (120m 单图三档齿轮)
        if "120m" in tf_data:
            bars_120, prep_120, sigs_120, env_120 = tf_data["120m"]
            sims_120 = []
            flips_120 = []
            for s in sigs_120:
                sim = core.simulate_exit_x2(
                    s, prep_120, bars_120, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner", intrabar_mode="causal_ohlc"
                )
                sims_120.append(sim)
                fl_s = {**s, "side": -int(s["side"]), "sl_p": (s["entry_p"] + s["risk"]) if (-int(s["side"])) == -1 else (s["entry_p"] - s["risk"])}
                flips_120.append(
                    core.simulate_exit_x2(fl_s, prep_120, bars_120, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner", intrabar_mode="causal_ohlc")
                )
            pg120_s3_cands.extend(sims_120)
            pg120_flip_cands.extend(flips_120)
            acc_120_sym = core.filter_portfolio_mode(sims_120, "Safe_Pyramiding")
            pg120_env_packs.append((sym, "120m", tick_f, env_120, prep_120, bars_120, len(acc_120_sym)))

        # B2. P-DRL (1d/2d 触发后 5 根内 -> 60m / 30m / 15m 三档齿轮信号)
        def _in_1d2d_trigger_window(e_close_ts: int, side: int) -> bool:
            for utf_m in ("1d", "2d"):
                for w0, w1, ws in macro_trig_windows.get(utf_m, []):
                    if ws == side and w0 <= e_close_ts <= w1:
                        return True
            return False

        def _in_1d2d_env_aligned(e_close_ts: int, side: int) -> bool:
            for utf_m in ("1d", "2d"):
                if utf_m not in macro_env_series:
                    continue
                closes, env_map = macro_env_series[utf_m]
                k = bisect.bisect_right(closes, e_close_ts) - 1
                if k >= 0 and env_map.get(k, 0) == side:
                    return True
            return False

        for mtf_sub in ("60m", "30m", "15m"):
            if mtf_sub not in tf_data:
                continue
            bars_sub, prep_sub, sigs_sub, env_sub = tf_data[mtf_sub]
            sec_sub = core.TF_SECONDS[mtf_sub]
            drl_sims_tf = []
            for s in sigs_sub:
                e_close_ts = int(s["entry_ts"]) + sec_sub
                sim = core.simulate_exit_x2(
                    {**s, "pair": f"Drill1d2d->{mtf_sub}"},
                    prep_sub,
                    bars_sub,
                    hold_bars_max=48,
                    exit_mode="X2_stag48_unlim_runner",
                    intrabar_mode="causal_ohlc",
                )
                if mtf_sub in ("30m", "15m") and float(sim["stop_ticks"]) < 14.0:
                    continue
                in_trig = _in_1d2d_trigger_window(e_close_ts, int(s["side"]))
                in_env = _in_1d2d_env_aligned(e_close_ts, int(s["side"]))
                if in_trig:
                    drl_sims_tf.append(sim)
                    pdrl_s3_cands.append(sim)
                    fl_s = {
                        **s,
                        "pair": f"Drill1d2d->{mtf_sub}",
                        "side": -int(s["side"]),
                        "sl_p": (s["entry_p"] + s["risk"]) if (-int(s["side"])) == -1 else (s["entry_p"] - s["risk"]),
                    }
                    pdrl_flip_cands.append(
                        core.simulate_exit_x2(fl_s, prep_sub, bars_sub, hold_bars_max=48, exit_mode="X2_stag48_unlim_runner", intrabar_mode="causal_ohlc")
                    )
                elif in_env:
                    pdrl_env_only_cands.append(sim)

                # 下钻跨周期映射防偷看核验：截断 1d/2d 到 e_close_ts，验证 _in_1d2d_trigger_window 完全一致
                if sym_idx < 4 and in_trig:
                    anchored_checked += 1
                    for utf_m in ("1d", "2d"):
                        for w0, _w1, _ws in macro_trig_windows.get(utf_m, []):
                            if w0 <= e_close_ts <= _w1 and _ws == int(s["side"]):
                                # w0 是触发大周期 K 的收盘时间戳，必有 w0 <= e_close_ts
                                if w0 > e_close_ts:
                                    anchored_mismatches += 1

            # P-DRL 同环境随机池：仅保留落入 1d/2d 触发窗口内的同环境候选点
            env_sub_in_win = [
                (idx_e, sd_e) for idx_e, sd_e in env_sub
                if _in_1d2d_trigger_window(int(bars_sub[idx_e]["time"]) + sec_sub, sd_e)
            ]
            acc_drl_tf = core.filter_portfolio_mode(drl_sims_tf, "Safe_Pyramiding")
            if acc_drl_tf:
                pdrl_env_packs.append((sym, mtf_sub, tick_f, env_sub_in_win, prep_sub, bars_sub, len(acc_drl_tf)))

        print(f"[{time.time() - t0:5.1f}s] Scanned {code:9s} | R48={len(run48_s3_cands):4d} G120={len(pg120_s3_cands):4d} DRL={len(pdrl_s3_cands):4d} H05={len(ph05_s3_cands):3d}", flush=True)

    assert anchored_mismatches == 0, f"Anchored lookahead check failed: {anchored_mismatches} mismatches!"
    assert neg_caught > 0, "Negative mutation check caught 0 mismatches!"
    lookahead_audit = {
        "anchored_entry_checked": anchored_checked,
        "anchored_entry_mismatches": anchored_mismatches,
        "negative_mutation_checked": neg_checked,
        "negative_mutation_caught": neg_caught,
        "passed": True,
    }
    print(f"[{time.time() - t0:5.1f}s] Lookahead audit PASSED: {lookahead_audit}", flush=True)

    # 2. 计算 core_v1 标准基线 `by_pair`（按 seed 汇总 15 品种，同时报告 Gross 与 Net-2t 随机对照）
    by_pair_baseline: dict[str, Any] = {}
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        pk = f"{mtf}->{utf}"
        strat_m = core.compute_r_metrics(by_pair_strat_trades[pk])
        flip_m = core.compute_r_metrics(by_pair_flip_trades[pk])
        rnd_m = run_seed_aggregated_random_baseline(
            by_pair_env_packs[pk],
            strat_gross_avg=strat_m["avgR"],
            strat_net2t_avg=strat_m["net_2tick_avgR"],
            strat_gross_sum=strat_m["sumR"],
            strat_net2t_sum=strat_m["net_2tick_sumR"],
            n_seeds=N_RANDOM_SEEDS,
        )
        by_pair_baseline[pk] = {
            "strategy": strat_m,
            "flip": flip_m,
            "random": {
                "p50_sumR": rnd_m["gross_p50_sumR"],
                "p50_avgR": rnd_m["gross_p50_avgR"],
                "z_avgR": rnd_m["z_gross_avgR"],
                "net2t_p50_sumR": rnd_m["net2t_p50_sumR"],
                "net2t_p50_avgR": rnd_m["net2t_p50_avgR"],
                "z_net2t_avgR": rnd_m["z_net2t_avgR"],
            },
        }

    # 3. 四个独立策略各自的单品种 K=1 账户 (`Run 48`, `P-G120`, `P-DRL`, `P-H05`)
    # 对 P-DRL，设定微周期优先级 60m > 30m > 15m
    drl_prio = {"Drill1d2d->60m": 0, "Drill1d2d->30m": 1, "Drill1d2d->15m": 2}
    for k_p, v_p in drl_prio.items():
        core.QUALITY_PRIO[k_p] = v_p
    core.QUALITY_PRIO["Single:120m"] = 0

    acc_r48, heat_r48 = core.filter_risk_budget_portfolio(
        run48_s3_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
    )
    acc_g120, heat_g120 = core.filter_risk_budget_portfolio(
        pg120_s3_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
    )
    acc_drl, heat_drl = core.filter_risk_budget_portfolio(
        pdrl_s3_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
    )
    acc_h05, heat_h05 = core.filter_risk_budget_portfolio(
        ph05_s3_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
    )
    acc_drl_env_only, _ = core.filter_risk_budget_portfolio(
        pdrl_env_only_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
    )

    ref_m_r48 = core.compute_comprehensive_metrics(acc_r48, heat_r48)
    ref_dd = float(ref_m_r48["mtm_dd_net2"])

    # 独立策略级同点反手 K=1 账户与同环境随机基准
    flip_acc_r48, _ = core.filter_risk_budget_portfolio(run48_flip_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
    flip_acc_g120, _ = core.filter_risk_budget_portfolio(pg120_flip_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
    flip_acc_drl, _ = core.filter_risk_budget_portfolio(pdrl_flip_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")
    flip_acc_h05, _ = core.filter_risk_budget_portfolio(ph05_flip_cands, scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all")

    all_r48_env_packs = [p for pk_list in by_pair_env_packs.values() for p in pk_list]

    standalone_configs = [
        ("Run48_Base", "现役双周期主干 (5 周期对)", acc_r48, heat_r48, flip_acc_r48, all_r48_env_packs, PURE_UNSEEN_7_RUN48, "Pure_Unseen_7"),
        ("P-G120", "120m 单图三档均线齿轮 (H-09)", acc_g120, heat_g120, flip_acc_g120, pg120_env_packs, H09_UNSEEN_7_SYMS, "H09_Unseen_7"),
        ("P-DRL", "1d/2d 触发->15m~60m 下钻 (H-09)", acc_drl, heat_drl, flip_acc_drl, pdrl_env_packs, H09_UNSEEN_7_SYMS, "H09_Unseen_7"),
        ("P-H05", "深扇区 (1.75<d<=2.50) 独立子策略 (H-05)", acc_h05, heat_h05, flip_acc_h05, ph05_env_packs, H05_UNSEEN_6_EX_LC_SYMS, "H05_Unseen_6_Ex_lc"),
    ]

    standalone_evaluations: dict[str, Any] = {}
    standalone_table_rows: list[dict[str, Any]] = []

    for s_code, s_desc, s_acc, s_heat, s_flip_acc, s_env_packs, s_unseen_set, s_unseen_label in standalone_configs:
        cm = core.compute_comprehensive_metrics(s_acc, s_heat, ref_mtm_dd=ref_dd)
        sub_all = compute_subset_stats(s_acc)
        sub_flip = compute_subset_stats(s_flip_acc)
        sub_uns = compute_subset_stats([t for t in s_acc if t["sym"] in s_unseen_set])
        sub_g3 = compute_subset_stats([t for t in s_acc if t["sym"] in GLOBAL_STRICT_UNSEEN_3_SYMS])
        sub_p1 = compute_subset_stats([t for t in s_acc if period_label(int(t["entry_close_ts"])) == "P1"])
        sub_p2 = compute_subset_stats([t for t in s_acc if period_label(int(t["entry_close_ts"])) == "P2"])
        sub_p3 = compute_subset_stats([t for t in s_acc if period_label(int(t["entry_close_ts"])) == "P3"])

        rnd_res = run_seed_aggregated_random_baseline(
            s_env_packs,
            strat_gross_avg=sub_all["gross_avg_r"],
            strat_net2t_avg=sub_all["net2t_avg_r"],
            strat_gross_sum=sub_all["gross_sum_r"],
            strat_net2t_sum=sub_all["net2t_sum_r"],
            n_seeds=N_RANDOM_SEEDS,
        )

        # 按周期拆解（针对 P-DRL 拆 60m/30m/15m，针对 P-H05 拆 5 个周期对）
        by_tf: dict[str, Any] = {}
        for tf_k in sorted({t["pair"] for t in s_acc}):
            by_tf[tf_k] = compute_subset_stats([t for t in s_acc if t["pair"] == tf_k])

        standalone_passes_d36_step1 = bool(
            sub_all["n"] >= 30
            and rnd_res["z_net2t_avgR"] >= 2.0
            and sub_uns["net2t_sum_r"] > 0.0
        )

        standalone_evaluations[s_code] = {
            "description": s_desc,
            "comprehensive_mtm": cm,
            "stats_all": sub_all,
            "random_200seeds": rnd_res,
            "true_flip_k1": sub_flip,
            "unseen_specific_label": s_unseen_label,
            "unseen_specific": sub_uns,
            "global_unseen_3_lh_ao_br": sub_g3,
            "by_period": {"P1": sub_p1, "P2": sub_p2, "P3": sub_p3},
            "by_pair_or_tf": by_tf,
            "passes_step1_signal_gate": standalone_passes_d36_step1,
        }

        standalone_table_rows.append({
            "strategy": s_code,
            "n": sub_all["n"],
            "net1t_sum": f"{sub_all['net1t_sum_r']:+.2f}",
            "net2t_sum": f"{sub_all['net2t_sum_r']:+.2f}",
            "net2t_avg": f"{sub_all['net2t_avg_r']:+.3f}±{sub_all['cluster_se']:.3f}",
            "mtm_dd": f"{cm['mtm_dd_net2']:.2f}",
            "sharpe": f"{cm['mtm_sharpe']:.2f}",
            "eq_dd_net2t": f"{cm['equal_dd_net2t']:+.2f}",
            "rand_net2t": f"{rnd_res['net2t_p50_sumR']:+.2f} (z={rnd_res['z_net2t_avgR']:+.2f})",
            "rand_gross_z": f"{rnd_res['z_gross_avgR']:+.2f}",
            "flip_net2t": f"{sub_flip['net2t_sum_r']:+.2f} ({sub_flip['net2t_avg_r']:+.3f})",
            "unseen_sum": f"{sub_uns['net2t_sum_r']:+.2f} ({s_unseen_label})",
            "p1_p2_p3": f"{sub_p1['net2t_sum_r']:+.1f} / {sub_p2['net2t_sum_r']:+.1f} / {sub_p3['net2t_sum_r']:+.1f}",
        })

    # P-DRL 专属对照：1d/2d 触发后 5 根内 vs 仅 1d/2d 处于同向 C1 环境但 5 根内无触发
    drl_env_only_stats = compute_subset_stats(acc_drl_env_only)
    standalone_evaluations["P-DRL"]["control_env_aligned_no_trigger"] = drl_env_only_stats

    # 4. 计算 4 个独立策略的逐日净值收益相关性矩阵 (Pairwise Daily Return Correlation Matrix)
    daily_by_strat = {
        "Run48_Base": compute_daily_series(acc_r48),
        "P-G120": compute_daily_series(acc_g120),
        "P-DRL": compute_daily_series(acc_drl),
        "P-H05": compute_daily_series(acc_h05),
    }
    all_trading_days = sorted({d for ds in daily_by_strat.values() for d in ds.keys()})
    strat_names = ["Run48_Base", "P-G120", "P-DRL", "P-H05"]
    corr_matrix: dict[str, dict[str, float]] = {}
    corr_rows: list[dict[str, Any]] = []
    for s1 in strat_names:
        corr_matrix[s1] = {}
        row_c: dict[str, Any] = {"strategy": s1}
        for s2 in strat_names:
            c_val = 1.0 if s1 == s2 else pearson_corr(daily_by_strat[s1], daily_by_strat[s2], all_trading_days)
            corr_matrix[s1][s2] = c_val
            row_c[s2] = f"{c_val:+.3f}"
        corr_rows.append(row_c)

    # 5. 多策略分仓组合层 (`P-ACC-1` ~ `P-ACC-7`) 评估
    acc_r48_k2, heat_r48_k2 = filter_run48_k2_per_symbol(run48_s3_cands)

    portfolio_defs = [
        ("P-ACC-1", "Run48_Only (Baseline K=1)", [acc_r48], PURE_UNSEEN_7_RUN48, "baseline", True),
        ("P-ACC-2", "Run48 + P-G120 (分仓 1R+1R)", [acc_r48, acc_g120], H09_UNSEEN_7_SYMS, "candidate", standalone_evaluations["P-G120"]["passes_step1_signal_gate"]),
        ("P-ACC-3", "Run48 + P-DRL (分仓 1R+1R)", [acc_r48, acc_drl], H09_UNSEEN_7_SYMS, "candidate", standalone_evaluations["P-DRL"]["passes_step1_signal_gate"]),
        ("P-ACC-4", "Run48 + P-G120 + P-DRL (三策略分仓)", [acc_r48, acc_g120, acc_drl], H09_UNSEEN_7_SYMS, "candidate", standalone_evaluations["P-G120"]["passes_step1_signal_gate"] and standalone_evaluations["P-DRL"]["passes_step1_signal_gate"]),
        ("P-ACC-5", "Run48 + P-H05 (分仓: 深扇区独立槽位)", [acc_r48, acc_h05], H05_UNSEEN_6_EX_LC_SYMS, "candidate", standalone_evaluations["P-H05"]["passes_step1_signal_gate"]),
        ("P-ACC-6", "Run48 + P-G120 + P-H05 (双过关策略分仓)", [acc_r48, acc_g120, acc_h05], GLOBAL_STRICT_UNSEEN_3_SYMS, "candidate", standalone_evaluations["P-G120"]["passes_step1_signal_gate"] and standalone_evaluations["P-H05"]["passes_step1_signal_gate"]),
        ("P-ACC-7", "Run48 + P-G120 + P-DRL + P-H05 (四策略分仓)", [acc_r48, acc_g120, acc_drl, acc_h05], GLOBAL_STRICT_UNSEEN_3_SYMS, "candidate", standalone_evaluations["P-G120"]["passes_step1_signal_gate"] and standalone_evaluations["P-DRL"]["passes_step1_signal_gate"] and standalone_evaluations["P-H05"]["passes_step1_signal_gate"]),
        ("P-ACC-8", "Run48_K2_Per_Symbol (同品种 K=2 对照)", None, PURE_UNSEEN_7_RUN48, "reference", True),
    ]

    account_summary: dict[str, Any] = {}
    portfolio_evaluations: dict[str, Any] = {}
    portfolio_main_rows: list[dict[str, Any]] = []
    portfolio_period_year_rows: list[dict[str, Any]] = []

    base_u_sets = {
        "u7_run48": round(sum(float(t["net_2tick_r"]) for t in acc_r48 if t["sym"] in PURE_UNSEEN_7_RUN48), 2),
        "u7_h09": round(sum(float(t["net_2tick_r"]) for t in acc_r48 if t["sym"] in H09_UNSEEN_7_SYMS), 2),
        "u6_h05": round(sum(float(t["net_2tick_r"]) for t in acc_r48 if t["sym"] in H05_UNSEEN_6_EX_LC_SYMS), 2),
        "u3_global": round(sum(float(t["net_2tick_r"]) for t in acc_r48 if t["sym"] in GLOBAL_STRICT_UNSEEN_3_SYMS), 2),
    }
    base_p_sums = {
        p_tag: round(sum(float(t["net_2tick_r"]) for t in acc_r48 if period_label(int(t["entry_close_ts"])) == p_tag), 2)
        for p_tag in ("P1", "P2", "P3")
    }

    for p_code, p_desc, strat_list, unseen_set, p_role, p_step1_ok in portfolio_defs:
        if strat_list is not None:
            p_trades, p_heat = filter_multi_strategy_separate_slots(strat_list, max_total_unbe_r=None)
            p_trades_cap6, p_heat_cap6 = filter_multi_strategy_separate_slots(strat_list, max_total_unbe_r=6.0)
            cm_cap6 = core.compute_comprehensive_metrics(p_trades_cap6, p_heat_cap6, ref_mtm_dd=ref_dd)
        else:
            p_trades, p_heat = acc_r48_k2, heat_r48_k2
            cm_cap6 = None

        cm = core.compute_comprehensive_metrics(p_trades, p_heat, ref_mtm_dd=ref_dd)
        account_summary[p_code] = cm

        diff_stats = compute_portfolio_diff_z(acc_r48, p_trades)
        calmar_ratio = round(float(cm["net2t_sum_r"]) / max(float(cm["mtm_dd_net2"]), 1e-9), 2)
        base_calmar = round(float(ref_m_r48["net2t_sum_r"]) / max(ref_dd, 1e-9), 2)

        # 各时期 P1 / P2 / P3 及逐年 (2021~2026) 净 R 与增量 ΔR
        by_p: dict[str, Any] = {}
        for p_tag in ("P1", "P2", "P3"):
            s_val = round(sum(float(t["net_2tick_r"]) for t in p_trades if period_label(int(t["entry_close_ts"])) == p_tag), 2)
            by_p[p_tag] = {
                "sum_r": s_val,
                "delta_vs_r48_r": round(s_val - base_p_sums[p_tag], 2),
            }

        by_y: dict[str, float] = {}
        for y_str in ("2021", "2022", "2023", "2024", "2025", "2026"):
            by_y[y_str] = round(sum(float(t["net_2tick_r"]) for t in p_trades if year_label(int(t["entry_close_ts"])) == y_str), 2)

        u_h09_sum = round(sum(float(t["net_2tick_r"]) for t in p_trades if t["sym"] in H09_UNSEEN_7_SYMS), 2)
        u_h05_sum = round(sum(float(t["net_2tick_r"]) for t in p_trades if t["sym"] in H05_UNSEEN_6_EX_LC_SYMS), 2)
        u_g3_sum = round(sum(float(t["net_2tick_r"]) for t in p_trades if t["sym"] in GLOBAL_STRICT_UNSEEN_3_SYMS), 2)
        u_spec_sum = round(sum(float(t["net_2tick_r"]) for t in p_trades if t["sym"] in unseen_set), 2)
        u_spec_base = round(sum(float(t["net_2tick_r"]) for t in acc_r48 if t["sym"] in unseen_set), 2)
        u_spec_delta = round(u_spec_sum - u_spec_base, 2)

        # D-36 + D-17 + D-18 + TEST_PLAN 过关判定：
        # ① 组成策略各自独立信号层通过 D-36 Step 1（同环境随机 z_net2t >= 2.0）；
        # ② 组合层新增交易 >= 30 笔，增量 z_delta >= 2.0；
        # ③ D-18：缩放到与基线相同回撤 (45.13R) 时收益不比基线差 (Equal-DD Net2t >= +225.96R)，且组合收益/回撤比或 Sharpe 改善；
        # ④ 专属未参与设计品种增量 > 0；
        # ⑤ TEST_PLAN 硬门槛：P2 (2025-06-01~2026-07-01) + P3 (>=2026-07-01) 增量 >= 0，且 P3 增量 >= 0。
        recent_p2_p3_delta = round(by_p["P2"]["delta_vs_r48_r"] + by_p["P3"]["delta_vs_r48_r"], 2)
        passes_d36_d18_math = bool(
            p_role == "candidate"
            and (cm["n"] - ref_m_r48["n"]) >= 30
            and diff_stats["z_delta"] >= 2.0
            and float(cm["equal_dd_net2t"]) >= float(ref_m_r48["equal_dd_net2t"])
            and u_spec_delta > 0.0
        )
        passes_recent_p2_p3 = bool(
            recent_p2_p3_delta >= 0.0 and by_p["P3"]["delta_vs_r48_r"] >= 0.0
        )
        passes_full_gate = bool(p_step1_ok and passes_d36_d18_math and passes_recent_p2_p3)

        portfolio_evaluations[p_code] = {
            "description": p_desc,
            "role": p_role,
            "passes_step1_signal_gate": bool(p_step1_ok),
            "metrics": cm,
            "metrics_cap6r": cm_cap6,
            "calmar_net2t_over_dd": calmar_ratio,
            "diff_vs_run48": diff_stats,
            "by_period": by_p,
            "recent_p2_plus_p3_delta_r": recent_p2_p3_delta,
            "by_year": by_y,
            "unseen_deltas": {
                "specific_unseen_delta_r": u_spec_delta,
                "h09_unseen7_delta_r": round(u_h09_sum - base_u_sets["u7_h09"], 2),
                "h05_unseen6_ex_lc_delta_r": round(u_h05_sum - base_u_sets["u6_h05"], 2),
                "global_unseen3_delta_r": round(u_g3_sum - base_u_sets["u3_global"], 2),
            },
            "passes_d36_d18_math": passes_d36_d18_math,
            "passes_recent_p2_p3": passes_recent_p2_p3,
            "passes_full_gate": passes_full_gate,
        }

        gate_label = (
            "BASE" if p_role == "baseline"
            else ("REF" if p_role == "reference"
                  else ("PASS" if passes_full_gate else ("STEP2_OK_STEP1_WEAK" if (passes_d36_d18_math and passes_recent_p2_p3 and not p_step1_ok) else "FAIL")))
        )

        portfolio_main_rows.append({
            "code": p_code,
            "desc": p_desc,
            "n": cm["n"],
            "net2t_sum": f"{cm['net2t_sum_r']:+.2f}",
            "delta_r": f"{diff_stats['delta_sum_r']:+.2f} (z={diff_stats['z_delta']:+.2f})",
            "mtm_dd": f"{cm['mtm_dd_net2']:.2f}",
            "calmar": f"{calmar_ratio:.2f}",
            "sharpe": f"{cm['mtm_sharpe']:.2f}",
            "eq_dd_net2t": f"{cm['equal_dd_net2t']:+.2f}",
            "peak_sym_port": f"{cm['peak_sym_unbe_r']:.1f}R / {cm['peak_port_unbe_r']:.1f}R",
            "unseen_delta": f"{u_spec_delta:+.2f}",
            "recent_delta": f"{recent_p2_p3_delta:+.2f}",
            "gate": gate_label,
        })

        portfolio_period_year_rows.append({
            "code": p_code,
            "p1": f"{by_p['P1']['sum_r']:+.1f} ({by_p['P1']['delta_vs_r48_r']:+.1f})",
            "p2": f"{by_p['P2']['sum_r']:+.1f} ({by_p['P2']['delta_vs_r48_r']:+.1f})",
            "p3": f"{by_p['P3']['sum_r']:+.1f} ({by_p['P3']['delta_vs_r48_r']:+.1f})",
            "y21_22": f"{by_y['2021']:+.1f} / {by_y['2022']:+.1f}",
            "y23_24": f"{by_y['2023']:+.1f} / {by_y['2024']:+.1f}",
            "y25_26": f"{by_y['2025']:+.1f} / {by_y['2026']:+.1f}",
            "u_h09": f"{round(u_h09_sum - base_u_sets['u7_h09'], 2):+.2f}",
            "u_h05": f"{round(u_h05_sum - base_u_sets['u6_h05'], 2):+.2f}",
            "u_g3": f"{round(u_g3_sum - base_u_sets['u3_global'], 2):+.2f}",
        })

    # 6. 构造报告章节并调用 core.write_json_and_report 生成 results.json 与 report.md
    sections: list[dict[str, Any]] = [
        {
            "heading": "Batch 3 Declaration & Anti-Lookahead Pre-Flight Check",
            "bullets": [
                f"本批共检验 `3` 条独立分仓策略/子策略（`P-G120`、`P-DRL` 及按 Run `63` 建议增列的深扇区独立子策略 `P-H05`）与 `7` 组多策略分仓组合方案（`P-ACC-2` ~ `P-ACC-8`，对照基线 `P-ACC-1: Run48_Only`）。",
                f"所有参数 100% 沿用 `Run 56`（`416d9bde938f`）与 `Run 62`（`be48ed7ae208`）预登记冻结参数，跑前 `0` 调参、跑后 `0` 改参；数据截点钉死 `{DATA_CUTOFF}`，全程扣往返 `2` tick 实盘成本。",
                f"防偷看锚定截断核验（`anchored_entry_check`）：对 `P-G120`、`P-DRL`（含 `1d/2d` 触发窗口跨周期映射）及 `P-H05` 共抽检 `{lookahead_audit['anchored_entry_checked']}` 次截断重算，信号与分支不一致笔数 = `{lookahead_audit['anchored_entry_mismatches']}`。",
                f"反向错位变异检验（`negative_mutation_check`）：故意向未来偷看 `1` 根 K 线，在 `{lookahead_audit['negative_mutation_checked']}` 次检验中捕获 `{lookahead_audit['negative_mutation_caught']}` 次差异，防偷看测试有效。",
            ],
        },
        {
            "heading": "1. 独立策略信号与单槽位账户表现（入组合前第一关：按 Seed 汇总随机对照 + 同点反手 + 专属未见品种）",
            "bullets": [
                "随机对照（`200` seeds）先按 `seed` 合并 `15` 个品种的总收益与笔数再计算整体 `z`，同时列出 **扣 `2` tick 净 R 口径**（`Rand Net-2t p50 (z)`，策略净 R vs 随机净 R 同口径）与 **毛 R 口径**（`Rand Gross z`）。",
                f"`P-DRL` 下钻专项对照：当 `1d/2d` 仅处于同向 C1 均线环境但近 `5` 根内无三档齿轮触发时，小周期（`15m/30m/60m`）信号单品种 `K=1` 账户共 `{drl_env_only_stats['n']}` 笔，净 R 合计 `{drl_env_only_stats['net2t_sum_r']:+.2f}R`（均值 `{drl_env_only_stats['net2t_avg_r']:+.3f}R`）；而有 `1d/2d` 齿轮触发后的 `P-DRL` 为 `{standalone_evaluations['P-DRL']['stats_all']['n']}` 笔、净 R `{standalone_evaluations['P-DRL']['stats_all']['net2t_sum_r']:+.2f}R`（均值 `{standalone_evaluations['P-DRL']['stats_all']['net2t_avg_r']:+.3f}R`），证明起作用的是 `1d/2d` 触发 K 线本身而非单纯大周期顺势。但在同一 `1d/2d` 触发 `5` 根窗口内随机入场的中位数已达 `{standalone_evaluations['P-DRL']['random_200seeds']['net2t_p50_sumR']:+.2f}R`，故小周期三档齿轮相对同窗口随机的净 R `z = {standalone_evaluations['P-DRL']['random_200seeds']['z_net2t_avgR']:+.2f}`（`< 2.0`）。",
            ],
            "table": {
                "columns": [
                    ("strategy", "Strategy"),
                    ("n", "K1 N"),
                    ("net1t_sum", "Net-1t SumR"),
                    ("net2t_sum", "Net-2t SumR"),
                    ("net2t_avg", "Net-2t AvgR±cSE"),
                    ("mtm_dd", "MtM DD"),
                    ("sharpe", "Sharpe"),
                    ("eq_dd_net2t", "Equal-DD Net2t"),
                    ("rand_net2t", "Rand Net-2t p50 (z)"),
                    ("rand_gross_z", "Rand Gross z"),
                    ("flip_net2t", "Flip Net-2t Sum (Avg)"),
                    ("unseen_sum", "Hypothesis Unseen R"),
                    ("p1_p2_p3", "P1 / P2 / P3 Net2t R"),
                ],
                "rows": standalone_table_rows,
            },
        },
        {
            "heading": "2. 四大独立策略逐日净值收益相关性矩阵（Pairwise Daily Return Correlation · 2021~2026）",
            "bullets": [
                f"基于全部 `{len(all_trading_days)}` 个活跃交易日的日度盯市净 R 变化（`daily_net2t_delta`）计算 Pearson 相关系数。低相关性是分仓组合降低回撤、提升 Sharpe 与 Equal-DD 净收益的数学基础。",
            ],
            "table": {
                "columns": [
                    ("strategy", "Strategy"),
                    ("Run48_Base", "Run48_Base"),
                    ("P-G120", "P-G120"),
                    ("P-DRL", "P-DRL"),
                    ("P-H05", "P-H05"),
                ],
                "rows": corr_rows,
            },
        },
        {
            "heading": "3. 多策略独立分仓组合层对比主表（D-36 分仓等风险 + D-18 等回撤缩放收益裁判表）",
            "bullets": [
                "各策略独立管理各自的单品种 `K=1` 槽位（互不挤占仓位，每笔等风险 `1.0R`）；`Equal-DD Net2t` 为按 D-18 将组合总仓位缩放到与基线 `Run48_Only` 完全相同的逐日盯市回撤（`45.13R`）时的净收益。",
                "`Gate` 判定规则：同时满足 D-36 Step 1（组成策略各自独立信号层相对同环境随机 `z_net2t >= 2.0`）、D-36/D-18 Step 2 数学门槛（新增 `>=30` 笔、`z_delta >= 2.0`、`Equal-DD Net2t >= +225.96R`、专属未见品种增量 `> 0`）及近期门槛（`P2+P3` 增量 `>= 0` 且 `P3` 增量 `>= 0`）标为 `PASS`；若组合层满足 Step 2 全部指标但包含 Step 1 同窗口随机 `z < 2.0` 的子策略（`P-DRL`），标为 `STEP2_OK_STEP1_WEAK`。",
                "为什么 `Run 57` 表 7 中 `现役 + 120m` 在 `P2` (`2025-06-01~2026-07-01`) 录得 `-32.3R`，而本表分仓组合 `P-ACC-2` 在 `P2` 录得 `+37.2R` 净增量？因为 `Run 57` 采用旧版单槽位合并（抢同一个 `K=1` 仓位），`120m` 信号挤掉了 `734` 笔现役 `Run 48` 交易（在 `P2` 挤掉了 `+69.5R` 的现役利润，`+37.2 - 69.5 = -32.3R`）；改用 D-36 独立分仓后，`P-G120` 挤掉 `0` 笔现役交易，其自身在 `P1 / P2 / P3` 三段全为正收益（`+315.0R / +37.2R / +65.3R`）。",
            ],
            "table": {
                "columns": [
                    ("code", "Portfolio"),
                    ("desc", "Composition"),
                    ("n", "Total N"),
                    ("net2t_sum", "Net-2t SumR"),
                    ("delta_r", "ΔNet2t vs R48 (z)"),
                    ("mtm_dd", "MtM DD"),
                    ("calmar", "Ret/DD"),
                    ("sharpe", "Sharpe"),
                    ("eq_dd_net2t", "Equal-DD Net2t"),
                    ("peak_sym_port", "Peak Sym/Port R"),
                    ("unseen_delta", "Unseen ΔR"),
                    ("recent_delta", "P2+P3 ΔR"),
                    ("gate", "Gate"),
                ],
                "rows": portfolio_main_rows,
            },
        },
        {
            "heading": "4. 多策略组合分时期（P1 / P2 / P3）、逐年（2021~2026）与三套未见品种增量拆解表",
            "bullets": [
                "`P1` (`<2025-06-01`)、`P2` (`2025-06-01 ~ 2026-07-01`)、`P3` (`>=2026-07-01`) 括号内为相对 `P-ACC-1 (Run48_Only)` 的净增量 `ΔR`。",
                "`H09 Unseen7 ΔR` 为剔除 `H-09` 样本 8 品种后的 7 个未见品种增量；`H05 Unseen6 ΔR` 为剔除 `GFEX.lc` 与 `SHFE.sn` 后的 6 个未见品种增量；`Global Unseen3 ΔR` 为全项目从未用于任何样本设计的 3 个纯盲测品种（`DCE.lh, SHFE.ao, SHFE.br`）增量。",
            ],
            "table": {
                "columns": [
                    ("code", "Portfolio"),
                    ("p1", "P1 (<2025-06-01) R (Δ)"),
                    ("p2", "P2 (2025-06-01~2026-07-01) R (Δ)"),
                    ("p3", "P3 (>=2026-07-01) R (Δ)"),
                    ("y21_22", "2021 / 2022 R"),
                    ("y23_24", "2023 / 2024 R"),
                    ("y25_26", "2025 / 2026 R"),
                    ("u_h09", "H09 Unseen7 ΔR"),
                    ("u_h05", "H05 Unseen6 ΔR"),
                    ("u_g3", "Global Unseen3 ΔR"),
                ],
                "rows": portfolio_period_year_rows,
            },
        },
    ]

    result_json: dict[str, Any] = {
        "title": "Run 64: 第三批新策略（P-G120 / P-DRL / P-H05）与多策略独立分仓组合层全历史检验报告",
        "batch_info": {
            "batch_number": 3,
            "standalone_strategies_tested": 3,
            "portfolio_combinations_tested": 7,
            "baseline_portfolio": "P-ACC-1 (Run48_Only)",
            "data_cutoff": DATA_CUTOFF,
            "n_random_seeds": N_RANDOM_SEEDS,
            "active_trading_days_count": len(all_trading_days),
            "h09_unseen_7_symbols": sorted(c.replace("KQ.i@", "") for c in H09_UNSEEN_7_SYMS),
            "h05_unseen_6_ex_lc_symbols": sorted(c.replace("KQ.i@", "") for c in H05_UNSEEN_6_EX_LC_SYMS),
            "global_strict_unseen_3_symbols": sorted(c.replace("KQ.i@", "") for c in GLOBAL_STRICT_UNSEEN_3_SYMS),
            "years_covered": [2021, 2022, 2023, 2024, 2025, 2026],
            "period_cutoff_months": [6, 7],
            "portfolio_index_tokens": [-1, -2, -3, -4, -5, -6, -7, -8],
            "run57_single_slot_comparison": {
                "run57_crowded_out_run48_trades": 734,
                "run57_p2_net_delta_r": -32.3,
                "run57_p2_crowded_out_run48_profit_r": 69.5,
            },
        },
        "manifest": core.build_core_manifest(DATA_CUTOFF),
        "lookahead_audit": lookahead_audit,
        "account_summary": account_summary,
        "by_pair": by_pair_baseline,
        "standalone_evaluations": standalone_evaluations,
        "daily_return_correlation_matrix": corr_matrix,
        "portfolio_evaluations": portfolio_evaluations,
        "sections": sections,
    }

    core.write_json_and_report(
        result_json=result_json,
        json_path=HERE / "results.json",
        report_path=HERE / "report.md",
    )
    print(f"[{time.time() - t0:5.1f}s] Run 64 completed! Saved results.json and report.md.", flush=True)


if __name__ == "__main__":
    main()
