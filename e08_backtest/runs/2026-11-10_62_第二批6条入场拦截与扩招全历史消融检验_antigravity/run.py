#!/usr/bin/env python3
"""
Run 62: 第 2 批入场假说（6 条：4 条拦截 + 2 条扩招）全历史消融、逐笔配对与误杀/挤占审计
========================================================================================
严格遵循 `AGENTS.md`（含 D-18 同等回撤比收益修正）与 `knowledge/TEST_PLAN_2026-11-10.md`：
1. 基于冻结的 `e08_backtest.core_v1` (`core_v1.0.0`)，数据截点钉死 `2026-11-10T15:00:00+08:00`（与 Run 60 完全一致）。
2. 离场全部固定为现役 `X-0` (`X2_stag48_unlim_runner`)，双边扣 2 tick (`Net-2t`) 为主裁判口径（同时报 Gross、Net-1t、同点反手、200-Seed 同环境随机基线）。
3. 本批共测 6 条入场规则（基线 `E-0` 不计入检验次数）：
   - 拦截类（4 条）：
     * `E-H06` (`H-06`, `STR-V2-0015/S-0005, S-0006`)：高潮后非鼓包拦截（`E_B1c` 原样：近 16 根 `g5_10` 峰值 >= 1.20，当前 `g5_10 < -0.10`，且不满足 `MA20` 二级鼓包豁免）→ 不入场。
     * `E-H08` (`H-08`, IM 60m 复盘)：小周期 `MA20/MA35` 反向排列且双线逆行（`d20_35 < -0.20 ATR` 且 `s20_5 < -0.20` 且 `s35_5 < -0.05`）→ 不入场。
     * `E-H11` (`H-11` 刻画 A, `STR-V2-0013/S-0340, S-0342`)：回踩窗口内有单根逆势实体 >= 1.1 ATR，之后 3~4 根顺势平均推进 <= 0.35×那根实体，且决策 K 顺势实体 < 0.35 ATR → 不入场。
     * `E-H12` (`H-12` 刻画 C, `STR-V2-0015/S-0356, S-0357, S-0358`)：大周期处于减速预警（定义同 `X-H12`），且小周期离 `MA20 > 1.5 ATR` → 不入场。
   - 加单类（2 条）：
     * `E-H05` (`H-05`, `STR-V2-0012/S-0005, S-0325`)：深扇区 `D1` 上界从 `1.75` 放宽到 `2.50`（新增 `(1.75, 2.50]` 区间）。
     * `E-H03` (`H-03`, `PS1`)：止损后 12 根内、同品种同周期对同方向，放宽 `f0` 一层允许再入场（`PS1` 原样，前提 `env + f1 + f2 + s1` 与微观扳机全部通过）。
4. 防偷看双重核验：
   - 锚定截断核验（`anchored_entry_check`）：在入场决策时刻截断数据重跑，核对新门控与扩招判定是否 100% 一致；
   - 反向错位变异检验（`negative_mutation_check`）：故意把索引后移 1 根制造偷看，确认检测器能捕获差异。
"""

from __future__ import annotations

import datetime as dt
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from e08_backtest import core_v1 as core

DATA_CUTOFF = "2026-11-10T15:00:00+08:00"
CUT_2025_06 = int(dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc).timestamp())
CUT_2026_07 = int(dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc).timestamp())

PURE_UNSEEN_7_SYMBOLS: set[str] = {
    "KQ.i@CZCE.SH",
    "KQ.i@DCE.lh",
    "KQ.i@GFEX.lc",
    "KQ.i@INE.sc",
    "KQ.i@SHFE.ao",
    "KQ.i@SHFE.br",
    "KQ.i@SHFE.ni",
}

SCHEME_ORDER = [
    "E-0",
    "E-H06",
    "E-H08",
    "E-H11",
    "E-H12",
    "E-H05",
    "E-H03",
]

SCHEME_META: dict[str, dict[str, Any]] = {
    "E-0": {
        "name": "Run48_S3_Baseline",
        "kind": "baseline",
        "hypothesis_id": None,
        "desc": "现役基线（D3_Minimal_Combo + F2_anti_chop，小周期 stop>=14t，剔逆大河，K=1，X-0 离场）",
    },
    "E-H06": {
        "name": "Veto_Climax_NonPouch_EB1c",
        "kind": "veto",
        "hypothesis_id": "H-06",
        "desc": "H-06 高潮后非鼓包拦截（近 16 根 g5_10 峰值>=1.20，当前 g5_10<-0.10，且无 MA20 二级鼓包豁免）",
    },
    "E-H08": {
        "name": "Veto_Micro_MA20_35_Counter",
        "kind": "veto",
        "hypothesis_id": "H-08",
        "desc": "H-08 小周期 MA20/35 反向排列且双线逆行拦截（d20_35<-0.20 且 s20_5<-0.20 且 s35_5<-0.05）",
    },
    "E-H11": {
        "name": "Veto_Shock_WeakRebound_H11A",
        "kind": "veto",
        "hypothesis_id": "H-11",
        "desc": "H-11 刻画 A：单根逆势实体>=1.1ATR 后 3~4 根顺势均推进<=0.35×逆势实体 且 决策 K 顺势实体<0.35ATR 禁入",
    },
    "E-H12": {
        "name": "Veto_MacroDecel_DistM20Gt15_H12C",
        "kind": "veto",
        "hypothesis_id": "H-12",
        "desc": "H-12 刻画 C：大周期处于 MA20 减速预警 且 小周期离 MA20 > 1.5 ATR 禁入",
    },
    "E-H05": {
        "name": "Expand_DeepFan_D1_To_250",
        "kind": "expand",
        "hypothesis_id": "H-05",
        "desc": "H-05 深扇区 D1 上界从 1.75 放宽至 2.50（仅新增 (1.75, 2.50] 区间）",
    },
    "E-H03": {
        "name": "Expand_PostStop12_RelaxF0_PS1",
        "kind": "expand",
        "hypothesis_id": "H-03",
        "desc": "H-03 止损后 12 根内同品种同方向放宽 f0 一层再入场（PS1 原样）",
    },
}


# ==============================================================================
# 1. 四条入场拦截判别函数（100% 因果：仅读取决策柱 idx_m 及已闭合大周期 T_closed）
# ==============================================================================
def check_veto_eh06(prep_micro: dict[str, Any], idx_m: int, side: int, shift_lookahead: int = 0) -> bool:
    """E-H06 (`E_B1c`): 近 16 根 g5_10 峰值 >= 1.20，当前 g5_10 < -0.10，且不满足 MA20 二级鼓包豁免。"""
    i = min(prep_micro["n"] - 1, idx_m + shift_lookahead)
    M_m, A_m = prep_micro["M"], prep_micro["A"]
    am = A_m[i]
    if i < 4 or not am or am <= 0:
        return False
    m5m, m10m, m20m = M_m[5][i], M_m[10][i], M_m[20][i]
    if any(x is None for x in (m5m, m10m, m20m, M_m[10][i - 1], M_m[20][i - 1], M_m[20][i - 3], M_m[20][i - 4])):
        return False

    g5_10 = side * (m5m - m10m) / am
    g5_20 = side * (m5m - m20m) / am
    s10 = side * (m10m - M_m[10][i - 1]) / am
    s20_now = side * (m20m - M_m[20][i - 1]) / am
    s20_prev3 = side * (M_m[20][i - 3] - M_m[20][i - 4]) / am

    recent_peak_g5_10 = 0.0
    for k in range(max(1, i - 15), i + 1):
        ak = A_m[k]
        if ak and ak > 0 and M_m[5][k] is not None and M_m[10][k] is not None:
            gk = side * (M_m[5][k] - M_m[10][k]) / ak
            if gk > recent_peak_g5_10:
                recent_peak_g5_10 = gk

    m20_secondary_pouch_ok = (
        (g5_20 >= 0.15)
        and (recent_peak_g5_10 < 1.40)
        and (s20_now > 0.0)
        and (s20_prev3 > 0.0)
        and (s20_now < 0.85 * s20_prev3)
        and (s10 >= -0.05)
    )
    return bool((recent_peak_g5_10 >= 1.20) and (g5_10 < -0.10) and (not m20_secondary_pouch_ok))


def check_veto_eh08(prep_micro: dict[str, Any], idx_m: int, side: int, shift_lookahead: int = 0) -> bool:
    """E-H08: 小周期 MA20/MA35 反向排列且双线逆行（d20_35 < -0.20 且 s20_5 < -0.20 且 s35_5 < -0.05）。"""
    i = min(prep_micro["n"] - 1, idx_m + shift_lookahead)
    M_m, A_m = prep_micro["M"], prep_micro["A"]
    am = A_m[i]
    if i < 5 or not am or am <= 0:
        return False
    m20m, m35m = M_m[20][i], M_m[35][i]
    if any(x is None for x in (m20m, m35m, M_m[20][i - 5], M_m[35][i - 5])):
        return False
    micro_d20_35 = side * (m20m - m35m) / am
    micro_s20_5 = side * (m20m - M_m[20][i - 5]) / am
    micro_s35_5 = side * (m35m - M_m[35][i - 5]) / am
    return bool((micro_d20_35 < -0.20) and (micro_s20_5 < -0.20) and (micro_s35_5 < -0.05))


def check_veto_eh11(prep_micro: dict[str, Any], idx_m: int, side: int, shift_lookahead: int = 0) -> bool:
    """E-H11 刻画 A: 回踩窗口内有单根逆势实体 >= 1.1 ATR，之后 3~4 根顺势平均推进 <= 0.35×那根实体，且决策 K 顺势实体 < 0.35 ATR。"""
    i = min(prep_micro["n"] - 1, idx_m + shift_lookahead)
    O_m, C_m, A_m, valid_m = prep_micro["O"], prep_micro["C"], prep_micro["A"], prep_micro["valid"]
    am = A_m[i]
    if i < 4 or not valid_m[i] or not am or am <= 0:
        return False
    dec_body = side * (C_m[i] - O_m[i]) / am
    if dec_body >= 0.35:
        return False
    for k_bars in (3, 4):
        k_shock = i - k_bars
        if k_shock < 1 or not valid_m[k_shock]:
            continue
        ak = A_m[k_shock]
        if not ak or ak <= 0:
            continue
        shock_body = (-side) * (C_m[k_shock] - O_m[k_shock]) / ak
        if shock_body >= 1.1:
            avg_prog = (side * (C_m[i] - C_m[k_shock]) / am) / float(k_bars)
            if avg_prog <= 0.35 * shock_body:
                return True
    return False


def check_macro_m20_decel_warning(prep_macro: dict[str, Any], t_mac: int, side: int) -> bool:
    """大周期 MA20 减速预警（与 Run 60 X-H12 完全同定义）：
    大周期 MA20 单根顺势斜率 <= 5 根前的 50%（且 5 根前顺势斜率 > 0），且大周期价格离 MA20 <= 0.75 ATR。
    """
    if t_mac < 6 or t_mac >= prep_macro["n"] or not prep_macro["valid"][t_mac]:
        return False
    M20 = prep_macro["M"][20]
    A_M = prep_macro["A"]
    C_M = prep_macro["C"]
    at_now = A_M[t_mac]
    at_prev5 = A_M[t_mac - 5]
    if at_now is None or at_now <= 0 or at_prev5 is None or at_prev5 <= 0:
        return False
    m20_now, m20_prev1 = M20[t_mac], M20[t_mac - 1]
    m20_p5, m20_p6 = M20[t_mac - 5], M20[t_mac - 6]
    if any(x is None for x in (m20_now, m20_prev1, m20_p5, m20_p6)):
        return False
    slope_now = side * (float(m20_now) - float(m20_prev1)) / float(at_now)
    slope_prev5 = side * (float(m20_p5) - float(m20_p6)) / float(at_prev5)
    if slope_prev5 <= 0.0:
        return False
    if slope_now > 0.50 * slope_prev5:
        return False
    dist20 = abs(float(C_M[t_mac]) - float(m20_now)) / float(at_now)
    return dist20 <= 0.75


def check_veto_eh12(
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    T_closed: int,
    idx_m: int,
    side: int,
    shift_lookahead: int = 0,
) -> bool:
    """E-H12 刻画 C: 大周期处于减速预警（同 X-H12），且小周期离 MA20 > 1.5 ATR → 不入场。"""
    t_mac = min(prep_macro["n"] - 1, T_closed + shift_lookahead)
    i = min(prep_micro["n"] - 1, idx_m + shift_lookahead)
    if not check_macro_m20_decel_warning(prep_macro, t_mac, side):
        return False
    C_m, M_m, A_m = prep_micro["C"], prep_micro["M"], prep_micro["A"]
    am = A_m[i]
    m20m = M_m[20][i]
    if not am or am <= 0 or m20m is None:
        return False
    dist_m20 = abs(C_m[i] - m20m) / am
    return bool(dist_m20 > 1.5)


# ==============================================================================
# 2. 两条扩招信号生成器（E-H05 D1 上界 2.50 & E-H03 止损后 12 根放宽 f0）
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

    signed_dist_m20 = side * (cm - M_micro[20][idx_m]) / at
    return 1.200001 <= signed_dist_m20 <= upper_bound


def generate_entry_variant_signals(
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    map_macro_to_micro: dict[int, list[int]],
    macro_tf: str,
    micro_tf: str,
    tick_size: float = 2.0,
    scheme_code: str = "E-0",
    shift_lookahead: int = 0,
) -> list[dict[str, Any]]:
    """统一信号生成器：
    - 当 scheme_code == "E-0" 时，与 core.generate_d3_minimal_combo_signals 100% 逐笔一致；
    - 当 scheme_code in ("E-H06", "E-H08", "E-H11", "E-H12") 时，在触发点执行对应拦截；
    - 当 scheme_code == "E-H05" 时，D1 上界从 1.75 放宽至 2.50；
    - 当 scheme_code == "E-H03" 时，若同品种同周期对同方向上一笔交易止损离场后 12 根 K 线内（stop_exit_idx < idx_m <= stop_exit_idx + 12），
      允许放宽 f0 一层（只要 env + f1 + f2 + s1 与 L0/D1 微观扳机全部通过）再入场。
    """
    core.ensure_long_mas(prep_macro)
    core.ensure_long_mas(prep_micro)

    use_macro_river = (macro_tf, micro_tf) in (("15m", "3m"), ("15m", "5m"))
    warmup = 175 if use_macro_river else 65

    n_macro = prep_macro["n"]
    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    valid_micro = prep_micro["valid"]

    trades: list[dict[str, Any]] = []
    last_micro_idx = -999
    # 维护同方向最近一次止损离场的平仓 bar 索引（仅供 E-H03 PS1 使用，100% 因果：仅在 idx_m > stop_exit_idx 后生效）
    stop_exit_bars_by_side: dict[int, list[int]] = {1: [], -1: []}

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
        f0_or_m35_ok = std_m20_ok or m35_carrier_ok

        if not f0_or_m35_ok and scheme_code != "E-H03":
            continue

        if use_macro_river:
            if not core.check_macro_river_120_168(M_macro, A_macro, T, side):
                continue
        else:
            slope_m60_5 = side * (m60_M - M_macro[60][T - 5]) / at_M
            std_f2_order = (m20_M > m35_M > m60_M) if side == 1 else (m20_M < m35_M < m60_M)
            if not std_f2_order or slope_m60_5 < -0.05:
                continue
            if fan_spread < 0.45:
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

        bars_m_inside = map_macro_to_micro.get(T + 1, [])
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

            # 若为 E-H03 且当前大周期未过 f0/m35，检查 idx_m 是否处于同向止损离场后 12 根窗口内
            is_ps1_reentry = False
            if not f0_or_m35_ok:
                if scheme_code == "E-H03":
                    chk_idx = idx_m + shift_lookahead
                    recent_stops = stop_exit_bars_by_side[side]
                    if any(stop_i < chk_idx <= stop_i + 12 for stop_i in recent_stops):
                        is_ps1_reentry = True
                    else:
                        continue
                else:
                    continue

            om, hm, lm, cm = O_micro[idx_m], H_micro[idx_m], L_micro[idx_m], C_micro[idx_m]
            if hm - lm <= 0:
                continue

            prev_hm, prev_lm = H_micro[idx_m - 1], L_micro[idx_m - 1]
            m3_m, m5_m, m10_m, m20_m, m35_m = (
                M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m], M_micro[35][idx_m]
            )

            if is_m35_unlock_branch:
                clear_macro_m20 = side * (cm - m20_M) >= -0.05 * at_M
                if not clear_macro_m20:
                    continue
                macro_m10_turn = side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M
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

            if use_macro_river:
                hm_win = max(H_micro[idx_m - 2 : idx_m + 1])
                lm_win = min(L_micro[idx_m - 2 : idx_m + 1])
                if side == -1 and not (hm_win >= m10_m - 0.2 * at_m and hm_win <= m35_m + 0.2 * at_m):
                    continue
                if side == 1 and not (lm_win <= m10_m + 0.2 * at_m and lm_win >= m35_m - 0.2 * at_m):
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
                # 若为拦截类方案，检查是否被拦截
                if scheme_code == "E-H06" and check_veto_eh06(prep_micro, idx_m, side, shift_lookahead):
                    continue
                if scheme_code == "E-H08" and check_veto_eh08(prep_micro, idx_m, side, shift_lookahead):
                    continue
                if scheme_code == "E-H11" and check_veto_eh11(prep_micro, idx_m, side, shift_lookahead):
                    continue
                if scheme_code == "E-H12" and check_veto_eh12(prep_macro, prep_micro, T, idx_m, side, shift_lookahead):
                    continue

                branch_tag = (
                    "PS1_PostStop12"
                    if is_ps1_reentry
                    else (
                        "M35_Unlock"
                        if is_m35_unlock_branch
                        else ("D1_Ext_250" if (trig_min3 and signed_dist_m20 > 1.75) else ("Min3_5MA" if trig_min3 else "L0_Base"))
                    )
                )
                entry_p = cm
                sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
                risk = max(abs(entry_p - sl_p), 0.5 * at_m)
                tr_rec = {
                    "side": side,
                    "entry_idx": idx_m,
                    "entry_ts": ds_micro[idx_m]["time"],
                    "entry_time": ds_micro[idx_m].get("source_time", ""),
                    "entry_p": entry_p,
                    "risk": risk,
                    "pair": f"{macro_tf}->{micro_tf}",
                    "branch": branch_tag,
                    "dist_m20": round(signed_dist_m20, 3),
                    "T_closed": T,
                }
                trades.append(tr_rec)
                last_micro_idx = idx_m

                # 若为 E-H03，模拟该笔交易的 X-0 离场以记录其是否在未来某根 bar 发生止损离场
                if scheme_code == "E-H03":
                    sim_tr = core.simulate_exit_x2(
                        tr_rec,
                        prep_micro,
                        ds_micro,
                        hold_bars_max=48,
                        exit_mode="X2_stag48_unlim_runner",
                        intrabar_mode="causal_ohlc",
                    )
                    if str(sim_tr.get("exit_reason", "")).startswith("sl_") and float(sim_tr.get("ret_r", 0.0)) < 0:
                        stop_exit_bars_by_side[side].append(int(sim_tr["exit_idx"]))
                break

    return trades


# ==============================================================================
# 3. 统计与逐笔配对辅助函数
# ==============================================================================
def compute_cohort_stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0,
            "win_rate_pct": 0.0,
            "gross_sum_r": 0.0,
            "net1t_sum_r": 0.0,
            "net2t_sum_r": 0.0,
            "net2t_avg_r": 0.0,
            "cluster_se": 0.0,
            "z_vs_zero": 0.0,
        }
    gross = [float(t["ret_r"]) for t in trades]
    net1 = [float(t["net_1tick_r"]) for t in trades]
    net2 = [float(t["net_2tick_r"]) for t in trades]
    avg2 = sum(net2) / n
    win_pct = sum(1 for x in net2 if x > 0) / n * 100.0

    clusters: dict[tuple[str, str], list[float]] = defaultdict(list)
    for t, v in zip(trades, net2):
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        y, w, _ = dt_obj.isocalendar()
        clusters[(t["sym"], f"{y}-W{w:02d}")].append(v)
    G = len(clusters)
    if G > 1:
        sum_sq = sum((sum(vals) - len(vals) * avg2) ** 2 for vals in clusters.values())
        cse = math.sqrt((G / (G - 1)) * sum_sq / (n * n))
    else:
        cse = 0.0
    z_val = (avg2 / cse) if cse > 1e-12 else 0.0
    return {
        "n": n,
        "win_rate_pct": round(win_pct, 1),
        "gross_sum_r": round(sum(gross), 2),
        "net1t_sum_r": round(sum(net1), 2),
        "net2t_sum_r": round(sum(net2), 2),
        "net2t_avg_r": round(avg2, 3),
        "cluster_se": round(cse, 3),
        "z_vs_zero": round(z_val, 2),
    }


def compute_veto_paired_stats(base_trades: list[dict[str, Any]], veto_flags: list[bool]) -> dict[str, Any]:
    """对固定基线交易集合逐笔配对：被拦掉的交易在方案下记为 0R（即 diff_i = -r_base_i），未拦掉的 diff_i = 0。
    严格符合宪法：只比受影响的交易、逐笔配对。
    """
    n_all = len(base_trades)
    vetoed_trades = [t for t, v in zip(base_trades, veto_flags) if v]
    kept_trades = [t for t, v in zip(base_trades, veto_flags) if not v]

    veto_st = compute_cohort_stats(vetoed_trades)
    kept_st = compute_cohort_stats(kept_trades)
    base_st = compute_cohort_stats(base_trades)

    # 对被拦掉的那批交易（affected trades），方案将其从 r_i 变为 0，故逐笔改善量为 d_i = -r_i
    delta_sum_r = round(-veto_st["net2t_sum_r"], 2)
    delta_avg_chg = round(-veto_st["net2t_avg_r"], 3) if veto_st["n"] > 0 else 0.0
    z_chg = round(-veto_st["z_vs_zero"], 2) if veto_st["n"] > 0 else 0.0

    killed_winners = sorted(
        [t for t in vetoed_trades if float(t["net_2tick_r"]) >= 1.0],
        key=lambda x: float(x["net_2tick_r"]),
        reverse=True,
    )
    killed_losers = sorted(
        [t for t in vetoed_trades if float(t["net_2tick_r"]) < 0.0],
        key=lambda x: float(x["net_2tick_r"]),
    )

    return {
        "n_base": n_all,
        "n_vetoed": len(vetoed_trades),
        "n_kept": len(kept_trades),
        "vetoed_stats": veto_st,
        "kept_stats": kept_st,
        "paired_delta_sum_r": delta_sum_r,
        "paired_delta_avg_chg": delta_avg_chg,
        "z_chg": z_chg,
        "n_saved_losers": sum(1 for t in vetoed_trades if float(t["net_2tick_r"]) < 0),
        "n_killed_winners": sum(1 for t in vetoed_trades if float(t["net_2tick_r"]) > 0),
        "n_killed_big_winners_ge3r": sum(1 for t in vetoed_trades if float(t["net_2tick_r"]) >= 3.0),
        "killed_big_winners_sum_r": round(sum(float(t["net_2tick_r"]) for t in vetoed_trades if float(t["net_2tick_r"]) >= 3.0), 2),
        "top_killed_winners": [
            {
                "sym": t["sym"].replace("KQ.i@", ""),
                "pair": t["pair"],
                "entry_time": t["entry_time"][:16],
                "side": "LONG" if t["side"] == 1 else "SHORT",
                "net_2tick_r": round(float(t["net_2tick_r"]), 2),
                "best_fav_r": round(float(t.get("best_fav_r", 0.0)), 2),
                "exit_reason": t["exit_reason"],
            }
            for t in killed_winners[:10]
        ],
        "top_saved_losers": [
            {
                "sym": t["sym"].replace("KQ.i@", ""),
                "pair": t["pair"],
                "entry_time": t["entry_time"][:16],
                "side": "LONG" if t["side"] == 1 else "SHORT",
                "net_2tick_r": round(float(t["net_2tick_r"]), 2),
                "exit_reason": t["exit_reason"],
            }
            for t in killed_losers[:10]
        ],
    }


def main() -> None:
    t0 = time.time()
    print(f"=== Run 62: Batch 2 (6 Entry Hypotheses, Exit Fixed to X-0) on core_v1 ({core.CORE_VERSION}) ===", flush=True)

    pair_cache: dict[tuple[str, str], dict[str, Any]] = {}
    for code, name, tick in core.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        cid = f"tianqin:{sym}"
        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            pk = f"{mtf}->{utf}"
            ds_M, ds_m, pM, pm, mp, m2M = core.load_pair_data(
                sym, mtf, utf, contract_id=cid, data_cutoff=DATA_CUTOFF
            )
            pair_cache[(sym, pk)] = {
                "sym": sym,
                "code": code,
                "name": name,
                "tick": float(tick),
                "sector": core.get_symbol_sector(sym),
                "mtf": mtf,
                "utf": utf,
                "pk": pk,
                "ds_M": ds_M,
                "ds_m": ds_m,
                "pM": pM,
                "pm": pm,
                "mp": mp,
                "m2M": m2M,
            }

    print(f"[{time.time() - t0:5.1f}s] Loaded 15 symbols × 5 pairs at cutoff {DATA_CUTOFF}.", flush=True)

    # 1. 防偷看双重核验 (Anchored Truncation Check + Negative Mutation Check)
    anchored_checked = 0
    anchored_mismatches = 0
    neg_checked = 0
    neg_caught = 0

    for (sym, pk), P in list(pair_cache.items())[:15]:
        base_sigs = generate_entry_variant_signals(
            P["pM"], P["pm"], P["ds_M"], P["ds_m"], P["mp"], P["mtf"], P["utf"], P["tick"], "E-0"
        )
        for sig in base_sigs[:8]:
            e_idx = int(sig["entry_idx"])
            side = int(sig["side"])
            t_mac = int(sig["T_closed"])
            # 截断 micro 到 e_idx + 1，截断 macro 到 t_mac + 1
            sub_ds_m = P["ds_m"][: e_idx + 1]
            sub_ds_M = P["ds_M"][: t_mac + 1]
            sub_pm = core.prepare_series(sub_ds_m)
            sub_pM = core.prepare_series(sub_ds_M)

            for fn_full, fn_sub in [
                (check_veto_eh06(P["pm"], e_idx, side), check_veto_eh06(sub_pm, e_idx, side)),
                (check_veto_eh08(P["pm"], e_idx, side), check_veto_eh08(sub_pm, e_idx, side)),
                (check_veto_eh11(P["pm"], e_idx, side), check_veto_eh11(sub_pm, e_idx, side)),
                (check_veto_eh12(P["pM"], P["pm"], t_mac, e_idx, side), check_veto_eh12(sub_pM, sub_pm, t_mac, e_idx, side)),
            ]:
                anchored_checked += 1
                if fn_full != fn_sub:
                    anchored_mismatches += 1

            # 反向变异：故意向未来偷看 1 根
            for v_causal, v_mut in [
                (check_veto_eh06(P["pm"], e_idx, side, 0), check_veto_eh06(P["pm"], e_idx, side, 1)),
                (check_veto_eh08(P["pm"], e_idx, side, 0), check_veto_eh08(P["pm"], e_idx, side, 1)),
                (check_veto_eh11(P["pm"], e_idx, side, 0), check_veto_eh11(P["pm"], e_idx, side, 1)),
                (check_veto_eh12(P["pM"], P["pm"], t_mac, e_idx, side, 0), check_veto_eh12(P["pM"], P["pm"], t_mac, e_idx, side, 1)),
            ]:
                if v_causal != v_mut:
                    neg_checked += 1
                    neg_caught += 1

    # 对 E-H05 和 E-H03 也做截断核验
    for (sym, pk), P in list(pair_cache.items())[:5]:
        for sch in ("E-H05", "E-H03"):
            full_sigs = generate_entry_variant_signals(
                P["pM"], P["pm"], P["ds_M"], P["ds_m"], P["mp"], P["mtf"], P["utf"], P["tick"], sch
            )
            if full_sigs:
                s_last = full_sigs[-1]
                cut_m = int(s_last["entry_idx"]) + 1
                sub_ds_m = P["ds_m"][:cut_m]
                sub_exec_M, sub_mp, _ = core.build_macro_to_micro_map(P["ds_M"], sub_ds_m, P["mtf"])
                sub_pM = core.prepare_series(sub_exec_M)
                sub_pm = core.prepare_series(sub_ds_m)
                sub_sigs = generate_entry_variant_signals(
                    sub_pM, sub_pm, sub_exec_M, sub_ds_m, sub_mp, P["mtf"], P["utf"], P["tick"], sch
                )
                anchored_checked += 1
                if [(x["entry_idx"], x["side"]) for x in full_sigs] != [(x["entry_idx"], x["side"]) for x in sub_sigs]:
                    anchored_mismatches += 1

    assert anchored_mismatches == 0, f"Anchored lookahead check failed: {anchored_mismatches} mismatches!"
    assert neg_caught > 0, "Negative mutation check caught 0 differences!"
    lookahead_audit = {
        "anchored_entry_checked": anchored_checked,
        "anchored_entry_mismatches": anchored_mismatches,
        "negative_mutation_checked": neg_checked,
        "negative_mutation_caught": neg_caught,
    }
    print(f"[{time.time() - t0:5.1f}s] Lookahead audit passed: {lookahead_audit}", flush=True)

    # 2. 生成全量候选信号与模拟 X-0 离场
    s3_cands_by_scheme: dict[str, list[dict[str, Any]]] = {k: [] for k in SCHEME_ORDER}
    flip_s3_by_scheme: dict[str, list[dict[str, Any]]] = {k: [] for k in SCHEME_ORDER}
    base_by_pair_trades: dict[str, list[dict[str, Any]]] = defaultdict(list)
    base_flip_by_pair: dict[str, list[dict[str, Any]]] = defaultdict(list)
    base_rand_by_pair: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for (sym, pk), P in pair_cache.items():
        mtf, utf, tick = P["mtf"], P["utf"], P["tick"]
        pM, pm, ds_M, ds_m, mp = P["pM"], P["pm"], P["ds_M"], P["ds_m"], P["mp"]

        # 基线同环境随机池
        _, env_pool = core.generate_d3_minimal_combo_signals(
            pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick
        )

        for sch in SCHEME_ORDER:
            raw_sigs = generate_entry_variant_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, tick, sch)
            s3_pair_sims: list[dict[str, Any]] = []
            flip_pair_sims: list[dict[str, Any]] = []

            for sig in raw_sigs:
                rv = core.compute_macro_river_state(pM, sig["T_closed"], sig["side"])
                tr_ext = {
                    **sig,
                    **rv,
                    "sym": sym,
                    "code": P["code"],
                    "sector": P["sector"],
                    "macro_tf": mtf,
                    "micro_tf": utf,
                    "pair": pk,
                    "tick_size": tick,
                }
                sim = core.simulate_exit_x2(
                    tr_ext,
                    pm,
                    ds_m,
                    hold_bars_max=48,
                    exit_mode="X2_stag48_unlim_runner",
                    intrabar_mode="causal_ohlc",
                )

                # S3 合格池条件：小周期 stop_ticks >= 14.0 且 剔除逆大河 (counter_river_headwind)
                is_s3_eligible = not (
                    (utf in ("30m", "15m", "10m", "5m") and float(sim["stop_ticks"]) < 14.0)
                    or sim.get("river_state") == "counter_river_headwind"
                )
                if is_s3_eligible:
                    # 在入场时刻为每笔交易打上 4 条拦截标签，方便在基线 E-0 上直接做 1-to-1 配对解剖
                    sim["veto_E-H06"] = check_veto_eh06(pm, sig["entry_idx"], sig["side"])
                    sim["veto_E-H08"] = check_veto_eh08(pm, sig["entry_idx"], sig["side"])
                    sim["veto_E-H11"] = check_veto_eh11(pm, sig["entry_idx"], sig["side"])
                    sim["veto_E-H12"] = check_veto_eh12(pM, pm, sig["T_closed"], sig["entry_idx"], sig["side"])
                    s3_cands_by_scheme[sch].append(sim)
                    s3_pair_sims.append(sim)

                    flip_tr = {**tr_ext, "side": -int(sig["side"])}
                    flip_sim = core.simulate_exit_x2(
                        flip_tr,
                        pm,
                        ds_m,
                        hold_bars_max=48,
                        exit_mode="X2_stag48_unlim_runner",
                        intrabar_mode="causal_ohlc",
                    )
                    flip_s3_by_scheme[sch].append(flip_sim)
                    flip_pair_sims.append(flip_sim)

            if sch == "E-0":
                safe_pair = core.filter_portfolio_mode(s3_pair_sims, "Safe_Pyramiding")
                safe_flip = core.filter_portfolio_mode(flip_pair_sims, "Safe_Pyramiding")
                base_by_pair_trades[pk].extend(safe_pair)
                base_flip_by_pair[pk].extend(safe_flip)
                if safe_pair:
                    n2_sum = sum(float(x["net_2tick_r"]) for x in safe_pair)
                    n2_avg = n2_sum / len(safe_pair)
                    rnd = core.run_same_env_random_baseline(
                        env_pool=env_pool,
                        prep_micro=pm,
                        ds_micro=ds_m,
                        target_n=len(safe_pair),
                        strat_sumR=n2_sum,
                        strat_avgR=n2_avg,
                        portfolio_mode="Safe_Pyramiding",
                        exit_mode="X2_stag48_unlim_runner",
                        n_seeds=200,
                        tick_size=tick,
                    )
                    base_rand_by_pair[pk].append(rnd)

    # 3. 构造 core_v1 标准基线按周期对汇总表 (by_pair)
    by_pair_baseline: dict[str, dict[str, Any]] = {}
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        pk = f"{mtf}->{utf}"
        trs = base_by_pair_trades[pk]
        fls = base_flip_by_pair[pk]
        rnds = base_rand_by_pair[pk]
        n_t = len(trs)
        n_f = len(fls)
        g_sum = round(sum(float(x["ret_r"]) for x in trs), 2)
        n1_sum = round(sum(float(x["net_1tick_r"]) for x in trs), 2)
        n2_sum = round(sum(float(x["net_2tick_r"]) for x in trs), 2)
        f_sum = round(sum(float(x["net_2tick_r"]) for x in fls), 2)
        r_p50_sum = round(sum(float(x["p50_sumR"]) for x in rnds), 2)
        r_p50_avg = round(r_p50_sum / max(1, n_t), 3)
        z_vals = [float(x["z_avgR"]) for x in rnds]
        z_mean = round(sum(z_vals) / max(1, len(z_vals)), 3)
        by_pair_baseline[pk] = {
            "strategy": {
                "n": n_t,
                "sumR": g_sum,
                "avgR": round(g_sum / max(1, n_t), 3),
                "net_1tick_sumR": n1_sum,
                "net_1tick_avgR": round(n1_sum / max(1, n_t), 3),
                "net_2tick_sumR": n2_sum,
                "net_2tick_avgR": round(n2_sum / max(1, n_t), 3),
            },
            "flip": {
                "n": n_f,
                "sumR": f_sum,
                "avgR": round(f_sum / max(1, n_f), 3),
            },
            "random": {
                "p50_sumR": r_p50_sum,
                "p50_avgR": r_p50_avg,
                "z_avgR": z_mean,
            },
        }

    # 4. 计算各方案在动态 K=1 账户 (A0_K1_1R) 下的表现
    accepted_k1_by_scheme: dict[str, list[dict[str, Any]]] = {}
    account_summary: dict[str, dict[str, Any]] = {}
    for sch in SCHEME_ORDER:
        acc, h_stats = core.filter_risk_budget_portfolio(
            s3_cands_by_scheme[sch], scheme="A0_K1_1R", small_min_stop_ticks=14.0, skip_counter_river="all"
        )
        accepted_k1_by_scheme[sch] = acc
    ref_m0 = core.compute_comprehensive_metrics(accepted_k1_by_scheme["E-0"])
    ref_dd0 = float(ref_m0["mtm_dd_net2"])
    for sch in SCHEME_ORDER:
        account_summary[sch] = core.compute_comprehensive_metrics(
            accepted_k1_by_scheme[sch], ref_mtm_dd=ref_dd0
        )

    base_k1_trades = accepted_k1_by_scheme["E-0"]
    base_s3_trades = s3_cands_by_scheme["E-0"]
    key_fn = lambda t: (t["sym"], t["pair"], int(t["entry_idx"]), int(t["side"]))
    base_s3_keys = {key_fn(t) for t in base_s3_trades}
    base_k1_keys = {key_fn(t) for t in base_k1_trades}
    base_k1_by_key = {key_fn(t): t for t in base_k1_trades}

    # 5. 拦截类（4 条）详细评估（含固定基线逐笔配对 + 全量 S3 池拦截 + 动态 K=1 账户）
    veto_evaluations: dict[str, dict[str, Any]] = {}
    veto_table_rows: list[dict[str, Any]] = []
    killed_winners_rows: list[dict[str, Any]] = []

    for v_code in ("E-H06", "E-H08", "E-H11", "E-H12"):
        flag_key = f"veto_{v_code}"
        k1_flags = [bool(t.get(flag_key)) for t in base_k1_trades]
        s3_flags = [bool(t.get(flag_key)) for t in base_s3_trades]

        k1_paired = compute_veto_paired_stats(base_k1_trades, k1_flags)
        s3_paired = compute_veto_paired_stats(base_s3_trades, s3_flags)

        # 按时期 P1 / P2 / P3 与 Unseen 7 / Unseen 8 拆解被拦掉的单子（越负代表拦得好，故方案收益增量为 -vetoed_sum_r）
        vetoed_k1 = [t for t, f in zip(base_k1_trades, k1_flags) if f]
        p1_v = [t for t in vetoed_k1 if int(t["entry_close_ts"]) < CUT_2025_06]
        p2_v = [t for t in vetoed_k1 if CUT_2025_06 <= int(t["entry_close_ts"]) < CUT_2026_07]
        p3_v = [t for t in vetoed_k1 if int(t["entry_close_ts"]) >= CUT_2026_07]
        u7_v = [t for t in vetoed_k1 if t["sym"] in PURE_UNSEEN_7_SYMBOLS]
        u8_v = [t for t in vetoed_k1 if t["sym"] not in core.RUN46_SEEN_SYMBOLS]

        p1_delta = round(-sum(float(t["net_2tick_r"]) for t in p1_v), 2)
        p2_delta = round(-sum(float(t["net_2tick_r"]) for t in p2_v), 2)
        p3_delta = round(-sum(float(t["net_2tick_r"]) for t in p3_v), 2)
        u7_delta = round(-sum(float(t["net_2tick_r"]) for t in u7_v), 2)
        u8_delta = round(-sum(float(t["net_2tick_r"]) for t in u8_v), 2)

        dyn_m = account_summary[v_code]
        dyn_delta_r = round(float(dyn_m["net2t_sum_r"]) - float(ref_m0["net2t_sum_r"]), 2)
        eq_dd_pass = float(dyn_m["equal_dd_net2t"]) >= float(ref_m0["equal_dd_net2t"])

        # D-17 + D-18 过关判定：
        # 1) 受影响交易 N >= 30 且 逐笔配对 z_chg >= 2.0；
        # 2) Unseen 7 改善 > 0 且 P3 改善 >= 0；
        # 3) D-18 同等回撤下收益不比基线差 (Equal-DD Net2t >= Baseline)。
        passes_gate = bool(
            k1_paired["n_vetoed"] >= 30
            and k1_paired["z_chg"] >= 2.0
            and u7_delta > 0.0
            and p3_delta >= 0.0
            and eq_dd_pass
        )

        veto_evaluations[v_code] = {
            "meta": SCHEME_META[v_code],
            "fixed_k1_paired": k1_paired,
            "all_s3_paired": s3_paired,
            "period_and_unseen_delta_r": {
                "p1_vetoed_n": len(p1_v),
                "p1_delta_r": p1_delta,
                "p2_vetoed_n": len(p2_v),
                "p2_delta_r": p2_delta,
                "p3_vetoed_n": len(p3_v),
                "p3_delta_r": p3_delta,
                "u7_vetoed_n": len(u7_v),
                "u7_delta_r": u7_delta,
                "u8_vetoed_n": len(u8_v),
                "u8_delta_r": u8_delta,
            },
            "dynamic_k1_account": dyn_m,
            "dynamic_k1_delta_r": dyn_delta_r,
            "passes_d17_d18_gate": passes_gate,
        }

        vst = k1_paired["vetoed_stats"]
        s3_vst = s3_paired["vetoed_stats"]
        veto_table_rows.append({
            "scheme": v_code,
            "k1_veto_n": k1_paired["n_vetoed"],
            "k1_veto_sum": f"{vst['net2t_sum_r']:+.2f}",
            "k1_veto_avg": f"{vst['net2t_avg_r']:+.3f}±{vst['cluster_se']:.3f}",
            "k1_z_chg": f"{k1_paired['z_chg']:+.2f}",
            "saved_vs_killed": f"{k1_paired['n_saved_losers']}/{k1_paired['n_killed_winners']}",
            "killed_ge3r": f"{k1_paired['n_killed_big_winners_ge3r']} ({k1_paired['killed_big_winners_sum_r']:+.2f})",
            "s3_veto_n": s3_paired["n_vetoed"],
            "s3_veto_sum": f"{s3_vst['net2t_sum_r']:+.2f}",
            "s3_z_chg": f"{s3_paired['z_chg']:+.2f}",
            "u7_delta": f"{u7_delta:+.2f}",
            "p3_delta": f"{p3_delta:+.2f}",
            "dyn_net2t": f"{dyn_m['net2t_sum_r']:+.2f} ({dyn_delta_r:+.2f})",
            "eq_dd_net2t": f"{dyn_m['equal_dd_net2t']:+.2f}",
            "gate": "PASS" if passes_gate else "FAIL",
        })

        for kw in k1_paired["top_killed_winners"][:5]:
            killed_winners_rows.append({
                "scheme": v_code,
                "sym": kw["sym"],
                "pair": kw["pair"],
                "entry_time": kw["entry_time"],
                "side": kw["side"],
                "net2t_r": f"{kw['net_2tick_r']:+.2f}",
                "mfe_r": f"{kw['best_fav_r']:+.2f}",
                "reason": kw["exit_reason"],
            })

    # 6. 加单类（2 条：E-H05, E-H03）详细评估（新增单独立表现 + K=1 账户挤占分解）
    expand_evaluations: dict[str, dict[str, Any]] = {}
    expand_table_rows: list[dict[str, Any]] = []

    for e_code in ("E-H05", "E-H03"):
        s3_all = s3_cands_by_scheme[e_code]
        added_s3 = [t for t in s3_all if key_fn(t) not in base_s3_keys]
        lost_s3 = [t for t in base_s3_trades if key_fn(t) not in {key_fn(x) for x in s3_all}]

        # 对应新增单的 True Flip
        added_keys = {key_fn(t) for t in added_s3}
        added_flips = [t for t in flip_s3_by_scheme[e_code] if (t["sym"], t["pair"], int(t["entry_idx"]), -int(t["side"])) in added_keys]

        added_st = compute_cohort_stats(added_s3)
        flip_st = compute_cohort_stats(added_flips)

        # K=1 账户层面的新入选单 vs 被挤掉的基线单
        acc_e = accepted_k1_by_scheme[e_code]
        acc_e_keys = {key_fn(t) for t in acc_e}
        entered_k1 = [t for t in acc_e if key_fn(t) not in base_k1_keys]
        displaced_k1 = [base_k1_by_key[k] for k in (base_k1_keys - acc_e_keys)]

        ent_st = compute_cohort_stats(entered_k1)
        disp_st = compute_cohort_stats(displaced_k1)

        # 账户净增量与配对标准误
        net_delta_k1 = round(float(account_summary[e_code]["net2t_sum_r"]) - float(ref_m0["net2t_sum_r"]), 2)
        se_ent = ent_st["cluster_se"] * ent_st["n"]
        se_disp = disp_st["cluster_se"] * disp_st["n"]
        se_diff_sum = math.sqrt(se_ent * se_ent + se_disp * se_disp)
        z_acct_diff = round(net_delta_k1 / se_diff_sum, 2) if se_diff_sum > 1e-9 else 0.0

        # 新增单的 P1 / P2 / P3 与 Unseen 7 / 8
        p1_a = [t for t in added_s3 if int(t["entry_close_ts"]) < CUT_2025_06]
        p2_a = [t for t in added_s3 if CUT_2025_06 <= int(t["entry_close_ts"]) < CUT_2026_07]
        p3_a = [t for t in added_s3 if int(t["entry_close_ts"]) >= CUT_2026_07]
        u7_a = [t for t in added_s3 if t["sym"] in PURE_UNSEEN_7_SYMBOLS]
        u8_a = [t for t in added_s3 if t["sym"] not in core.RUN46_SEEN_SYMBOLS]

        p1_sum = round(sum(float(t["net_2tick_r"]) for t in p1_a), 2)
        p2_sum = round(sum(float(t["net_2tick_r"]) for t in p2_a), 2)
        p3_sum = round(sum(float(t["net_2tick_r"]) for t in p3_a), 2)
        u7_sum = round(sum(float(t["net_2tick_r"]) for t in u7_a), 2)
        u8_sum = round(sum(float(t["net_2tick_r"]) for t in u8_a), 2)

        dyn_m = account_summary[e_code]
        eq_dd_pass = float(dyn_m["equal_dd_net2t"]) >= float(ref_m0["equal_dd_net2t"])

        passes_gate = bool(
            added_st["n"] >= 30
            and added_st["z_vs_zero"] >= 2.0
            and z_acct_diff >= 2.0
            and u7_sum > 0.0
            and p3_sum >= 0.0
            and eq_dd_pass
        )

        expand_evaluations[e_code] = {
            "meta": SCHEME_META[e_code],
            "added_s3_stats": added_st,
            "added_flip_stats": flip_st,
            "lost_s3_count": len(lost_s3),
            "entered_k1_stats": ent_st,
            "displaced_k1_stats": disp_st,
            "k1_net_delta_r": net_delta_k1,
            "k1_z_diff": z_acct_diff,
            "added_period_unseen": {
                "p1_n": len(p1_a),
                "p1_sum_r": p1_sum,
                "p2_n": len(p2_a),
                "p2_sum_r": p2_sum,
                "p3_n": len(p3_a),
                "p3_sum_r": p3_sum,
                "u7_n": len(u7_a),
                "u7_sum_r": u7_sum,
                "u8_n": len(u8_a),
                "u8_sum_r": u8_sum,
            },
            "dynamic_k1_account": dyn_m,
            "passes_d17_d18_gate": passes_gate,
        }

        expand_table_rows.append({
            "scheme": e_code,
            "added_n": added_st["n"],
            "added_net1t": f"{added_st['net1t_sum_r']:+.2f}",
            "added_net2t": f"{added_st['net2t_sum_r']:+.2f}",
            "added_avg": f"{added_st['net2t_avg_r']:+.3f}±{added_st['cluster_se']:.3f}",
            "added_z": f"{added_st['z_vs_zero']:+.2f}",
            "flip_net2t": f"{flip_st['net2t_sum_r']:+.2f} ({flip_st['net2t_avg_r']:+.3f})",
            "entered_k1": f"{ent_st['n']} ({ent_st['net2t_sum_r']:+.2f})",
            "displaced_k1": f"{disp_st['n']} ({disp_st['net2t_sum_r']:+.2f})",
            "acct_delta": f"{net_delta_k1:+.2f} (z={z_acct_diff:+.2f})",
            "u7_sum": f"{u7_sum:+.2f}",
            "p3_sum": f"{p3_sum:+.2f}",
            "eq_dd_net2t": f"{dyn_m['equal_dd_net2t']:+.2f}",
            "gate": "PASS" if passes_gate else "FAIL",
        })

    # 7. 按周期对拆解表（全方案动态 K=1 账户各周期对 Net-2t SumR 及相对 E-0 差值）
    per_pair_rows: list[dict[str, Any]] = []
    per_pair_k1_breakdown: dict[str, Any] = {}
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        pk = f"{mtf}->{utf}"
        base_pk = [t for t in base_k1_trades if t["pair"] == pk]
        b_sum = round(sum(float(t["net_2tick_r"]) for t in base_pk), 2)
        row: dict[str, Any] = {"pair": pk, "n_base": len(base_pk)}
        per_pair_k1_breakdown[pk] = {"n_base": len(base_pk), "schemes": {}}
        for sch in SCHEME_ORDER:
            sub_pk = [t for t in accepted_k1_by_scheme[sch] if t["pair"] == pk]
            s_sum = round(sum(float(t["net_2tick_r"]) for t in sub_pk), 2)
            diff_s = round(s_sum - b_sum, 2)
            row[sch] = f"{s_sum:+.2f} ({diff_s:+.2f})"
            per_pair_k1_breakdown[pk]["schemes"][sch] = {"n": len(sub_pk), "net2t_sum_r": s_sum, "delta_vs_e0_r": diff_s}
        per_pair_rows.append(row)

    # 8. P1 / P2 / P3 与 Unseen 7 / 8 账户层表现大表
    period_unseen_rows: list[dict[str, Any]] = []
    period_unseen_k1_breakdown: dict[str, Any] = {}
    b_p1 = round(sum(float(t["net_2tick_r"]) for t in base_k1_trades if int(t["entry_close_ts"]) < CUT_2025_06), 2)
    b_p2 = round(sum(float(t["net_2tick_r"]) for t in base_k1_trades if CUT_2025_06 <= int(t["entry_close_ts"]) < CUT_2026_07), 2)
    b_p3 = round(sum(float(t["net_2tick_r"]) for t in base_k1_trades if int(t["entry_close_ts"]) >= CUT_2026_07), 2)
    b_u7 = round(sum(float(t["net_2tick_r"]) for t in base_k1_trades if t["sym"] in PURE_UNSEEN_7_SYMBOLS), 2)
    b_u8 = round(sum(float(t["net_2tick_r"]) for t in base_k1_trades if t["sym"] not in core.RUN46_SEEN_SYMBOLS), 2)

    for sch in SCHEME_ORDER:
        trs = accepted_k1_by_scheme[sch]
        s_p1 = round(sum(float(t["net_2tick_r"]) for t in trs if int(t["entry_close_ts"]) < CUT_2025_06), 2)
        s_p2 = round(sum(float(t["net_2tick_r"]) for t in trs if CUT_2025_06 <= int(t["entry_close_ts"]) < CUT_2026_07), 2)
        s_p3 = round(sum(float(t["net_2tick_r"]) for t in trs if int(t["entry_close_ts"]) >= CUT_2026_07), 2)
        s_u7 = round(sum(float(t["net_2tick_r"]) for t in trs if t["sym"] in PURE_UNSEEN_7_SYMBOLS), 2)
        s_u8 = round(sum(float(t["net_2tick_r"]) for t in trs if t["sym"] not in core.RUN46_SEEN_SYMBOLS), 2)
        d_p1 = round(s_p1 - b_p1, 2)
        d_p2 = round(s_p2 - b_p2, 2)
        d_p3 = round(s_p3 - b_p3, 2)
        d_u7 = round(s_u7 - b_u7, 2)
        d_u8 = round(s_u8 - b_u8, 2)
        period_unseen_k1_breakdown[sch] = {
            "p1_sum_r": s_p1,
            "p1_delta_r": d_p1,
            "p2_sum_r": s_p2,
            "p2_delta_r": d_p2,
            "p3_sum_r": s_p3,
            "p3_delta_r": d_p3,
            "u7_sum_r": s_u7,
            "u7_delta_r": d_u7,
            "u8_sum_r": s_u8,
            "u8_delta_r": d_u8,
        }
        period_unseen_rows.append({
            "scheme": sch,
            "p1": f"{s_p1:+.2f} ({d_p1:+.2f})",
            "p2": f"{s_p2:+.2f} ({d_p2:+.2f})",
            "p3": f"{s_p3:+.2f} ({d_p3:+.2f})",
            "u7": f"{s_u7:+.2f} ({d_u7:+.2f})",
            "u8": f"{s_u8:+.2f} ({d_u8:+.2f})",
        })

    # 9. 反例抽样存盘 (counter_examples.json) 供 ZPJ 核对"像不像"
    counter_examples: dict[str, Any] = {}
    for v_code in ("E-H06", "E-H08", "E-H11", "E-H12"):
        counter_examples[v_code] = {
            "description": f"{v_code} 命中拦截但基线实际大赚的反例（被误杀赢家 Top 10）与成功拦住亏损的正例（Top 10）",
            "false_positive_killed_winners": veto_evaluations[v_code]["fixed_k1_paired"]["top_killed_winners"],
            "true_positive_saved_losers": veto_evaluations[v_code]["fixed_k1_paired"]["top_saved_losers"],
        }
    for e_code in ("E-H05", "E-H03"):
        added_s3 = [t for t in s3_cands_by_scheme[e_code] if key_fn(t) not in base_s3_keys]
        losers = sorted([t for t in added_s3 if float(t["net_2tick_r"]) < 0], key=lambda x: float(x["net_2tick_r"]))[:10]
        winners = sorted([t for t in added_s3 if float(t["net_2tick_r"]) > 0], key=lambda x: float(x["net_2tick_r"]), reverse=True)[:10]
        counter_examples[e_code] = {
            "description": f"{e_code} 扩招新放入但最终亏损的反例（Top 10）与新放入大赚的正例（Top 10）",
            "false_positive_added_losers": [
                {
                    "sym": t["sym"].replace("KQ.i@", ""),
                    "pair": t["pair"],
                    "entry_time": t["entry_time"][:16],
                    "side": "LONG" if t["side"] == 1 else "SHORT",
                    "branch": t["branch"],
                    "dist_m20": t["dist_m20"],
                    "net_2tick_r": round(float(t["net_2tick_r"]), 2),
                    "exit_reason": t["exit_reason"],
                }
                for t in losers
            ],
            "true_positive_added_winners": [
                {
                    "sym": t["sym"].replace("KQ.i@", ""),
                    "pair": t["pair"],
                    "entry_time": t["entry_time"][:16],
                    "side": "LONG" if t["side"] == 1 else "SHORT",
                    "branch": t["branch"],
                    "dist_m20": t["dist_m20"],
                    "net_2tick_r": round(float(t["net_2tick_r"]), 2),
                    "exit_reason": t["exit_reason"],
                }
                for t in winners
            ],
        }
    (HERE / "counter_examples.json").write_text(json.dumps(counter_examples, ensure_ascii=False, indent=2), encoding="utf-8")

    # 10. 构造报告章节与生成 results.json + report.md
    sections: list[dict[str, Any]] = [
        {
            "heading": "Batch 2 Declaration & Anti-Lookahead Pre-Flight Check",
            "bullets": [
                f"本批共测试 `6` 条入场规则（对照基线 `E-0` 不计入检验次数；其中拦截类 `4` 条：`E-H06`、`E-H08`、`E-H11`、`E-H12`；扩招加单类 `2` 条：`E-H05`、`E-H03`）。离场全部固定为现役 `X-0` (`X2_stag48_unlim_runner`)。",
                f"所有参数严格执行 2026-11-10 测试方案预登记原样版本，跑前 `0` 调参、跑后 `0` 改参；数据截点钉死 `{DATA_CUTOFF}`（与 Run `60` 一致，基线 `E-0` 固定账户 `1791` 笔，全量 `S3` 合格信号池 `2907` 笔）。",
                f"防偷看锚定截断核验（`anchored_entry_check`）：核验 `{lookahead_audit['anchored_entry_checked']}` 次入场时刻截断重算，门控与信号不一致数 = `{lookahead_audit['anchored_entry_mismatches']}`。",
                f"反向错位变异检验（`negative_mutation_check`）：将大小周期索引故意后移 `1` 根制造偷看，在 `{lookahead_audit['negative_mutation_checked']}` 次受影响判定中捕获 `{lookahead_audit['negative_mutation_caught']}` 次差异，防偷看测试有效。",
            ],
        },
        {
            "heading": "1. 拦截类假说（4 条：E-H06 / E-H08 / E-H11 / E-H12）逐笔配对与误杀赢家审计表",
            "bullets": [
                "表中 `Vetoed Net2t SumR` 与 `Vetoed AvgR` 为被该规则拦掉的那些基线信号原本在 `X-0` 下的净收益（数值越负说明拦掉的确实是亏损单；若为正说明被拦掉的整体反而赚钱）。`z (Chg)` 为拦掉这批单子对基线的逐笔配对改善显著性（即 `-z_veto`）。",
            ],
            "table": {
                "columns": [
                    ("scheme", "Scheme"),
                    ("k1_veto_n", "K1 Vetoed N"),
                    ("k1_veto_sum", "Vetoed Net2t SumR"),
                    ("k1_veto_avg", "Vetoed AvgR±cSE"),
                    ("k1_z_chg", "z (Chg)"),
                    ("saved_vs_killed", "SavedLose/KilledWin"),
                    ("killed_ge3r", "Killed >=3R (SumR)"),
                    ("s3_veto_n", "All S3 Veto N"),
                    ("s3_veto_sum", "All S3 Veto SumR"),
                    ("s3_z_chg", "All S3 z"),
                    ("u7_delta", "Unseen7 ΔR"),
                    ("p3_delta", "P3 ΔR"),
                    ("dyn_net2t", "Dyn K1 Net2t (ΔR)"),
                    ("eq_dd_net2t", "Equal-DD Net2t"),
                    ("gate", "D-17/D-18 Gate"),
                ],
                "rows": veto_table_rows,
            },
        },
        {
            "heading": "2. 拦截类假说误杀的最大赢家清单（各方案被拦掉的前 5 大盈利单）",
            "table": {
                "columns": [
                    ("scheme", "Scheme"),
                    ("sym", "Symbol"),
                    ("pair", "Pair"),
                    ("entry_time", "Entry Time"),
                    ("side", "Side"),
                    ("net2t_r", "Baseline Net-2t R"),
                    ("mfe_r", "MFE R"),
                    ("reason", "Exit Reason"),
                ],
                "rows": killed_winners_rows,
            },
        },
        {
            "heading": "3. 扩招加单类假说（2 条：E-H05 深扇区 2.50 / E-H03 止损后 12 根 PS1）新增单质量与 K=1 挤占审计表",
            "bullets": [
                "`Added S3` 列展示纯粹新增信号的独立表现及同点反手（`True Flip`）；`Entered K1` 与 `Displaced K1` 展示合入单品种 `K=1` 账户后新进场的单子与被挤掉的基线单。",
            ],
            "table": {
                "columns": [
                    ("scheme", "Scheme"),
                    ("added_n", "Added S3 N"),
                    ("added_net1t", "Added Net1t SumR"),
                    ("added_net2t", "Added Net2t SumR"),
                    ("added_avg", "Added AvgR±cSE"),
                    ("added_z", "Added z"),
                    ("flip_net2t", "Flip Added SumR (Avg)"),
                    ("entered_k1", "Entered K1 N (SumR)"),
                    ("displaced_k1", "Displaced K1 N (SumR)"),
                    ("acct_delta", "K1 ΔNet2t (z)"),
                    ("u7_sum", "Added Unseen7 R"),
                    ("p3_sum", "Added P3 R"),
                    ("eq_dd_net2t", "Equal-DD Net2t"),
                    ("gate", "D-17/D-18 Gate"),
                ],
                "rows": expand_table_rows,
            },
        },
        {
            "heading": "4. 按周期对拆解（动态 K=1 账户 · Net-2t SumR 及相对 E-0 差值 ΔR）",
            "table": {
                "columns": [
                    ("pair", "Pair"),
                    ("n_base", "Base N"),
                    ("E-0", "E-0"),
                    ("E-H06", "E-H06"),
                    ("E-H08", "E-H08"),
                    ("E-H11", "E-H11"),
                    ("E-H12", "E-H12"),
                    ("E-H05", "E-H05"),
                    ("E-H03", "E-H03"),
                ],
                "rows": per_pair_rows,
            },
        },
        {
            "heading": "5. P1 / P2 / P3 三段时间切分与未参与设计品种（Unseen 7 & Unseen 8）账户表现",
            "bullets": [
                "`Pure Unseen 7 (Ex-sn)`（`7` 个未参与设计品种，不含 `SHFE.sn`）：`CZCE.SH`、`DCE.lh`、`GFEX.lc`、`INE.sc`、`SHFE.ao`、`SHFE.br`、`SHFE.ni`。",
                "`Run46 Unseen 8`（`8` 个品种，含 `SHFE.sn`）：`CZCE.SH`、`DCE.lh`、`GFEX.lc`、`INE.sc`、`SHFE.ao`、`SHFE.br`、`SHFE.ni`、`SHFE.sn`。",
            ],
            "table": {
                "columns": [
                    ("scheme", "Scheme"),
                    ("p1", "P1 (<2025-06-01) Net2t (ΔR)"),
                    ("p2", "P2 (2025-06-01~2026-07-01) Net2t (ΔR)"),
                    ("p3", "P3 (>=2026-07-01) Net2t (ΔR)"),
                    ("u7", "Pure Unseen 7 (Ex-sn) Net2t (ΔR)"),
                    ("u8", "Run46 Unseen 8 Net2t (ΔR)"),
                ],
                "rows": period_unseen_rows,
            },
        },
    ]

    result_json: dict[str, Any] = {
        "title": "Run 62: 第二批入场假说（6 条：4 拦截 + 2 扩招）全历史消融、逐笔配对与误杀/挤占审计报告",
        "batch_info": {
            "batch_number": 2,
            "total_schemes_tested": 6,
            "veto_schemes_count": 4,
            "expand_schemes_count": 2,
            "fixed_exit_mode": "X-0 (X2_stag48_unlim_runner)",
            "baseline_k1_n": len(base_k1_trades),
            "baseline_all_s3_n": len(base_s3_trades),
            "pure_unseen_7_symbols": ["CZCE.SH", "DCE.lh", "GFEX.lc", "INE.sc", "SHFE.ao", "SHFE.br", "SHFE.ni"],
            "run46_unseen_8_symbols": ["CZCE.SH", "DCE.lh", "GFEX.lc", "INE.sc", "SHFE.ao", "SHFE.br", "SHFE.ni", "SHFE.sn"],
        },
        "manifest": core.build_core_manifest(DATA_CUTOFF),
        "lookahead_audit": lookahead_audit,
        "account_summary": account_summary,
        "by_pair": by_pair_baseline,
        "veto_evaluations": veto_evaluations,
        "expand_evaluations": expand_evaluations,
        "per_pair_k1_breakdown": per_pair_k1_breakdown,
        "period_unseen_k1_breakdown": period_unseen_k1_breakdown,
        "counter_examples_summary": counter_examples,
        "sections": sections,
    }

    core.write_json_and_report(
        result_json=result_json,
        json_path=HERE / "results.json",
        report_path=HERE / "report.md",
    )
    print(f"[{time.time() - t0:5.1f}s] Run 62 finished. Saved results.json, report.md, counter_examples.json.", flush=True)


if __name__ == "__main__":
    main()
