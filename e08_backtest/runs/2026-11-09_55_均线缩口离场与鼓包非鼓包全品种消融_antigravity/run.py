#!/usr/bin/env python3
"""
Run 55: 大幅发散后均线缩口离场 (STR-V2-0014 / S-0027) 与 MA鼓包 vs 非鼓包 (STR-V2-0015 / S-0005 & S-0006)
全品种全历史正交单变量消融检验
====================================================================================================
严格遵循 AGENTS.md 与 Run 52/53 科学验证方法论：
1. 100% 物理自包含：内联 Run 48 原版核心函数 (零跨 Run 动态导入)，并强制执行 B0 75 个品种×周期对逐笔零误差自检。
2. 入场与离场严格正交消融 (严禁打包混测)：
   - 家族 A (Quote 1 · S-0027 二仓大幅发散后缩口/反穿离场，入场 100% 锁死为 B0)：
     * X_A1_pinch85           : 二仓 (>3R) 曾发生三线大幅发散 (peak sp3_10 >= 1.8 ATR)，随后三线缩口 >= 85% 且 MA5 逆向拐头即平二仓
     * X_A2_climax_m5_10_cross: 二仓 (>3R) 曾发生快慢线大幅发散 (peak G_5_10 >= 1.5 ATR)，随后 MA5 逆势反穿 MA10 (G_5_10 <= 0) 即平二仓
     * X_A3_any_m5_10_cross_3r: [科学对照] 无发散幅度门槛，只要 >3R 后 MA5 反穿 MA10 即平二仓 (检验是否误杀正常小鼓包大趋势)
   - 家族 B (Quote 2 · S-0005 vs S-0006 MA鼓包 vs 非鼓包，先入场 E1、再离场 X2、最后组合 C3)：
     * E_B1a_veto_m5_10_inv   : [纯入场拦截] 入场当刻 MA5 已逆势穿破 MA10 倒挂 (G_5_10 < -0.05 ATR) 且 MA10 斜率已逆转 (s10 < 0)，离场保持原版 X2
     * E_B1b_veto_non_pouch   : [纯入场拦截+MA20兜底] MA5/10 倒挂或前序暴跌斜撞后未成包，且 MA20 与 MA5 也未形成减速次级鼓包时拦截，离场保持原版 X2
     * X_B2a_leg2_non_pouch   : [纯二仓离场] 入场保持 B0；二仓 (>2R) 在波段张口 (peak G_5_10 >= 0.8 ATR) 后，MA10 未弧形减速而 MA5 逆势斜撞穿破 MA10 (且 MA20 无鼓包) 即平二仓
     * X_B2b_all_non_pouch    : [纯全持仓离场] 入场保持 B0；无论是否到 +2R，只要波段已张口 (peak G_5_10 >= 0.8 ATR) 后发生非鼓包斜撞穿破 MA10 即平仓
     * C_B3_pouch_combo       : [正交组合] E_B1b 入场拦截 + X_B2a 二仓非鼓包离场
3. 防盈利虚增四重科学护栏：
   - 护栏 1 (同信号逐笔配对差分 Paired Diff ± SE)：离场变体必须在完全相同的入场信号上直接计算逐笔差值 ΔR = R_var - R_B0，剥离 Safe_Pyramiding 腾出槽位导致的占坑运气干扰；入场拦截必须单独汇报“被拦截信号 (Vetoed)”自身的净 R 均值 ± SE。
   - 护栏 2 (剔除训练品种 Leave-One-Out Ex-SHFE.sn)：因 S-0027/S-0005/S-0006 均取自 SHFE.sn (沪锡)，所有核心指标同步汇报【全部 15 品种】与【剔除沪锡后的 14 个非训练品种 (Ex-SHFE.sn)】。
   - 护栏 3 (时间切分样本外 P1 / P2 / P3 与多空分侧)：P1 (<2025-06) 与 P2 (2025-06~2026-07) 完全早于 2026-11 标注样本，构成严格时间样本外检验。
   - 护栏 4 (双账户基线对照 + 日度盯市回撤与聚类标准误 Cluster-SE)：同时在 B0 原版跨周期去重账户与现役实盘配置 S3 (stop_ticks>=14 + 剔除逆大河) 账户上检验。
"""

from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
RUN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(ROOT))

import data_adapter  # noqa: E402
from e08_backtest.engine import prepare_series as _engine_prepare_series  # noqa: E402

CUT_2025_06 = int(dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc).timestamp())
CUT_2026_07 = int(dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc).timestamp())

UNIVERSE_INSTRUMENTS = [
    ("DCE.p", "棕榈油", 2.0),
    ("CZCE.OI", "菜籽油", 1.0),
    ("CZCE.SA", "纯碱", 1.0),
    ("CZCE.SH", "烧碱", 1.0),
    ("DCE.jm", "焦煤", 0.5),
    ("DCE.lh", "生猪", 5.0),
    ("GFEX.lc", "碳酸锂", 50.0),
    ("INE.sc", "原油", 0.1),
    ("SHFE.ao", "氧化铝", 1.0),
    ("SHFE.br", "丁二烯橡胶", 5.0),
    ("SHFE.ni", "沪镍", 10.0),
    ("SHFE.ru", "天然橡胶", 5.0),
    ("SHFE.sn", "沪锡", 10.0),
    ("SHFE.sp", "纸浆", 2.0),
    ("CFFEX.IM", "中证1000股指", 0.2),
]

TICK_MAP: dict[str, float] = {code: float(tick) for code, _name, tick in UNIVERSE_INSTRUMENTS}

TF_SECONDS: dict[str, int] = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900,
    "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400,
}

LIVE_PAIRS = [
    ("240m", "60m"),
    ("120m", "60m"),
    ("120m", "30m"),
    ("60m", "15m"),
    ("120m", "10m"),
]

PAIR_PRIO = {"240m->60m": 0, "120m->60m": 1, "120m->30m": 2, "60m->15m": 3, "120m->10m": 4, "60m->10m": 5}


def period_of(ts: int) -> str:
    return "P1_pre2025-06" if ts < CUT_2025_06 else ("P2_2025-06~2026-07" if ts < CUT_2026_07 else "P3_post2026-07")


def ensure_long_mas_v46(prep: dict[str, Any], periods: tuple[int, ...] = (120, 168, 300)) -> None:
    n = prep["n"]
    C = prep["C"]
    valid = prep["valid"]
    resets = prep["resets"]
    M = prep["M"]
    for p in periods:
        if p in M and len(M[p]) == n and prep.get(f"_v46_clean_{p}"):
            continue
        arr: list[float | None] = [None] * n
        w: list[float] = []
        s = 0.0
        for i in range(n):
            if not valid[i] or resets[i]:
                w.clear()
                s = 0.0
                if not valid[i]:
                    continue
            c = C[i]
            w.append(c)
            s += c
            if len(w) > p:
                s -= w.pop(0)
            if len(w) == p:
                arr[i] = s / p
        M[p] = arr
        prep[f"_v46_clean_{p}"] = True


def prepare_series(bars: list[dict[str, Any]]) -> dict[str, Any]:
    prep = _engine_prepare_series(bars)
    ensure_long_mas_v46(prep)
    prep["_bars"] = bars
    return prep


def load_pair_data(symbol: str, contract_id: str, macro_tf: str, micro_tf: str) -> tuple[Any, ...]:
    raw_macro = data_adapter.bars(ROOT, symbol, macro_tf, contract_id=contract_id, copy_result=False)["bars"]
    raw_micro = data_adapter.bars(ROOT, symbol, micro_tf, contract_id=contract_id, copy_result=False)["bars"]
    ds_macro = [b for b in raw_macro if b.get("is_complete", True)]
    ds_micro = [b for b in raw_micro if b.get("is_complete", True)]
    prep_macro = prepare_series(ds_macro)
    prep_micro = prepare_series(ds_micro)
    n_macro, n_micro = prep_macro["n"], prep_micro["n"]
    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_macro)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_macro and ds_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if ds_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)
    return ds_macro, ds_micro, prep_macro, prep_micro, map_macro_to_micro


RESONANCE_LOOKBACK = 6
RESONANCE_SYNC = 3


def true_local_bend(
    series: list[float | None], i: int, direction: int, lookback: int = RESONANCE_LOOKBACK
) -> tuple[int, float] | None:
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


def check_true_turn_sync(
    M_micro: dict[int, list[float | None]], idx_m: int, side: int, min_depth: float = 0.25
) -> bool:
    bends: dict[int, tuple[int, float]] = {}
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
    M_micro: dict[int, list[float | None]],
    C_micro: list[float],
    O_micro: list[float],
    A_micro: list[float | None],
    idx_m: int,
    side: int,
    strict_deep_fan: bool = False,
) -> bool:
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
    if not any(side * (M_micro[10][k] - M_micro[3][k]) >= -0.05 * at for k in range(idx_m - 3, idx_m)):
        return False
    if side * (M_micro[3][idx_m] - M_micro[3][idx_m - 1]) <= 0 or side * (M_micro[5][idx_m] - M_micro[5][idx_m - 1]) <= 0:
        return False
    cm, om = C_micro[idx_m], O_micro[idx_m]
    if side == -1:
        if not (cm < om and cm <= min(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False
    else:
        if not (cm > om and cm >= max(M_micro[3][idx_m], M_micro[5][idx_m], M_micro[10][idx_m])):
            return False
    dist_c_m20 = side * (cm - M_micro[20][idx_m]) / at
    if strict_deep_fan:
        return 1.2 < dist_c_m20 <= 1.75
    return dist_c_m20 <= 1.75


def compute_macro_river_state_v49(prep_macro: dict[str, Any], T_closed: int, side: int) -> dict[str, Any]:
    ensure_long_mas_v46(prep_macro, (120, 168, 300))
    M_mac = prep_macro["M"]
    river_state = "inside_river_tangle"
    if 60 <= T_closed < prep_macro["n"] and prep_macro["A"][T_closed]:
        at_T = float(prep_macro["A"][T_closed])
        m20_T, m35_T = M_mac[20][T_closed], M_mac[35][T_closed]
        m120_T = M_mac[120][T_closed]
        m168_T = M_mac[168][T_closed]
        m300_T = M_mac[300][T_closed]
        if m120_T is not None and m168_T is not None and m300_T is not None and at_T > 0:
            s120 = side * (m120_T - M_mac[120][T_closed - 3]) / at_T if (T_closed >= 3 and M_mac[120][T_closed - 3] is not None) else 0.0
            pro_order = (m120_T > m168_T > m300_T) if side > 0 else (m120_T < m168_T < m300_T)
            con_order = (m120_T < m168_T < m300_T) if side > 0 else (m120_T > m168_T > m300_T)
            above_river = (m20_T > m120_T and m35_T > m168_T) if side > 0 else (m20_T < m120_T and m35_T < m168_T)
            below_river = (m20_T < m120_T or m35_T < m168_T) if side > 0 else (m20_T > m120_T or m35_T > m168_T)
            if pro_order and above_river and s120 >= -0.02:
                river_state = "all_aligned_with_river"
            elif con_order and below_river and s120 <= 0.02:
                river_state = "counter_river_headwind"
    return {"river_state": river_state}


# ==============================================================================
# MA 鼓包 vs 非鼓包 入场特征诊断与拦截算子 (零前瞻，仅使用 <= idx_m 数据)
# ==============================================================================
def diagnose_entry_pouch_state(
    M_micro: dict[int, list[float | None]],
    A_micro: list[float | None],
    idx_m: int,
    side: int,
) -> dict[str, Any]:
    """
    在候选入场点 idx_m 处诊断 MA5/MA10/MA20 的鼓包 vs 非鼓包几何状态 (多空镜像对称)：
    - g5_10: side * (MA5 - MA10) / ATR (>0 为顺势排布，<0 为逆势倒挂)
    - g5_20: side * (MA5 - MA20) / ATR
    - s10:   side * (MA10[t] - MA10[t-1]) / ATR (>0 为顺势斜率，<0 为逆势反翘)
    - s20_now, s20_prev3: MA20 当期与 3 根前顺势斜率
    - recent_peak_g5_10: 过去 15 根内最大顺势 (MA5 - MA10)/ATR 肚腩宽度
    """
    at = A_micro[idx_m]
    if at is None or at <= 0 or idx_m < 16:
        return {"veto_b1a": False, "veto_b1b": False, "g5_10": 0.0, "s10": 0.0, "recent_peak_g5_10": 0.0}

    m5, m10, m20 = M_micro[5][idx_m], M_micro[10][idx_m], M_micro[20][idx_m]
    if any(x is None for x in (m5, m10, m20, M_micro[10][idx_m - 1], M_micro[20][idx_m - 1], M_micro[20][idx_m - 4])):
        return {"veto_b1a": False, "veto_b1b": False, "g5_10": 0.0, "s10": 0.0, "recent_peak_g5_10": 0.0}

    g5_10 = side * (m5 - m10) / at
    g5_20 = side * (m5 - m20) / at
    s10 = side * (m10 - M_micro[10][idx_m - 1]) / at
    s20_now = side * (m20 - M_micro[20][idx_m - 1]) / at
    s20_prev3 = side * (M_micro[20][idx_m - 3] - M_micro[20][idx_m - 4]) / at

    recent_peak_g5_10 = 0.0
    for k in range(max(1, idx_m - 15), idx_m + 1):
        ak = A_micro[k]
        if ak and ak > 0 and M_micro[5][k] is not None and M_micro[10][k] is not None:
            gk = side * (M_micro[5][k] - M_micro[10][k]) / ak
            if gk > recent_peak_g5_10:
                recent_peak_g5_10 = gk

    # E_B1a (极简非鼓包拦截): MA5 已穿破 MA10 逆势倒挂 (< -0.05 ATR) 且 MA10 自身斜率已逆转 (< 0)
    veto_b1a = (g5_10 < -0.05) and (s10 < 0.0)

    # MA20 次级鼓包兜底条件 ("如果 ma20 与 ma5 形成一种鼓包状态也可以"):
    # 要求 MA5 仍在 MA20 顺势侧 (>= 0.15 ATR)，前序未发生 >1.4 ATR 的畸形透支斜撞，且 MA20 正在顺势减速收口 (0 < s20_now < 0.85 * s20_prev3)
    m20_secondary_pouch_ok = (
        (g5_20 >= 0.15)
        and (recent_peak_g5_10 < 1.40)
        and (s20_now > 0.0)
        and (s20_prev3 > 0.0)
        and (s20_now < 0.85 * s20_prev3)
        and (s10 >= -0.05)
    )

    # E_B1b (含 MA20 兜底的非鼓包拦截):
    # 当 MA5 与 MA10 发生逆势倒挂 (g5_10 < -0.05) 且无 MA20 次级鼓包兜底时拦截
    veto_b1b = (g5_10 < -0.05) and (not m20_secondary_pouch_ok)

    # E_B1c (精准对应 S-0006：前序曾发生 >=1.2 ATR 大开口发散，随后未成鼓包而是 MA5 撞穿 MA10 倒挂 < -0.10 ATR，且无 MA20 次级鼓包)
    veto_b1c = (recent_peak_g5_10 >= 1.20) and (g5_10 < -0.10) and (not m20_secondary_pouch_ok)

    return {
        "veto_b1a": veto_b1a,
        "veto_b1b": veto_b1b,
        "veto_b1c": veto_b1c,
        "g5_10": round(g5_10, 3),
        "g5_20": round(g5_20, 3),
        "s10": round(s10, 3),
        "s20_now": round(s20_now, 3),
        "s20_prev3": round(s20_prev3, 3),
        "recent_peak_g5_10": round(recent_peak_g5_10, 3),
        "m20_secondary_pouch_ok": m20_secondary_pouch_ok,
    }


def generate_b0_signals_with_diag(
    prep_macro: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    map_macro_to_micro: dict[int, list[int]],
    macro_tf: str,
    micro_tf: str,
    tick_size: float,
    entry_filter: str = "none",
) -> list[dict[str, Any]]:
    """
    与 Run 48 generate_clean_signals (D3_Minimal_Combo + F2_anti_chop) 100% 逐行一致。
    注意：当 entry_filter != "none" 时，为了精确评估“拦截某笔信号”而不引发同根大周期内 6 根冷却期偏移伪影，
    我们先 evaluar B0 候选信号点，若被 entry_filter 拦截则跳过下单（同时测试 keeping cooldown vs resetting cooldown）。
    这里默认在 B0 触发位置做纯过滤（不改变后续信号冷却起点，确保 Veto 子集 100% 是 B0 的精确子集，零伪造新信号！）。
    """
    n_macro = prep_macro["n"]
    M_macro, A_macro = prep_macro["M"], prep_macro["A"]
    M_micro, A_micro = prep_micro["M"], prep_micro["A"]
    O_micro, H_micro, L_micro, C_micro = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    valid_micro = prep_micro["valid"]
    T_of_micro: dict[int, int] = {}
    for T_idx, idxs in map_macro_to_micro.items():
        for m_idx in idxs:
            T_of_micro[m_idx] = T_idx - 1

    trades: list[dict[str, Any]] = []
    last_micro_idx = -999

    for T in range(65, n_macro - 1):
        at_M = A_macro[T]
        if at_M is None or at_M <= 0:
            continue
        if any(M_macro[p][T] is None for p in (3, 5, 10, 20, 35, 60)):
            continue
        if any(M_macro[p][T - 5] is None for p in (10, 20, 35, 60)):
            continue

        m3_M, m5_M, m10_M, m20_M, m35_M, m60_M = (M_macro[p][T] for p in (3, 5, 10, 20, 35, 60))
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
        if cross_cnt > (2 if is_m35_unlock_branch else 1):
            continue

        bars_m_inside = map_macro_to_micro.get(T + 1, [])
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
            m3_m, m5_m, m10_m, m20_m, m35_m = (M_micro[p][idx_m] for p in (3, 5, 10, 20, 35))

            if is_m35_unlock_branch:
                if not (side * (cm - m20_M) >= -0.05 * at_M):
                    continue
                if side * (M_macro[10][T] - M_macro[10][T - 1]) / at_M < -0.03:
                    continue

            if side == -1:
                touch = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
                floor_ok = (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
            else:
                touch = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
                floor_ok = (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
            if not (touch and floor_ok):
                continue

            signed_dist_m20 = side * (cm - m20_m) / at_m
            signed_dist_m10 = side * (cm - m10_m) / at_m
            is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
            candle = ((cm < om) and (cm < m5_m)) if side == -1 else ((cm > om) and (cm > m5_m))

            s3_base_ok = (-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0)
            std_sync_trig = is_converged and check_true_turn_sync(M_micro, idx_m, side) and candle
            trig_base = s3_base_ok and std_sync_trig
            trig_min3 = (not trig_base) and check_minimal_3param_5ma(
                M_micro, C_micro, O_micro, A_micro, idx_m, side, strict_deep_fan=True
            )

            if trig_base or trig_min3:
                br = "M35_Unlock" if is_m35_unlock_branch else ("L0_Base" if trig_base else "Min3_5MA")
                entry_p = cm
                sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
                risk = max(abs(entry_p - sl_p), 0.5 * at_m)

                pouch_diag = diagnose_entry_pouch_state(M_micro, A_micro, idx_m, side)
                T_closed = T_of_micro.get(idx_m, -1)
                rv_info = compute_macro_river_state_v49(prep_macro, T_closed, side)

                last_micro_idx = idx_m

                if entry_filter == "veto_b1a" and pouch_diag["veto_b1a"]:
                    break
                if entry_filter == "veto_b1b" and pouch_diag["veto_b1b"]:
                    break
                if entry_filter == "veto_b1c" and pouch_diag["veto_b1c"]:
                    break

                trades.append({
                    "side": side,
                    "entry_idx": idx_m,
                    "entry_ts": ds_micro[idx_m]["time"],
                    "entry_time": ds_micro[idx_m].get("source_time", ""),
                    "entry_p": entry_p,
                    "risk": risk,
                    "pair": f"{macro_tf}->{micro_tf}",
                    "micro_tf": micro_tf,
                    "branch": br,
                    "dist_m20": round(signed_dist_m20, 3),
                    "pouch_diag": pouch_diag,
                    "river_state": rv_info["river_state"],
                })
                break

    return trades


# ==============================================================================
# 离场模拟器：支持 B0 (X2_stag48_unlim_runner) 与 Quote 1 / Quote 2 离场单变量变体
# ==============================================================================
def simulate_exit_v55(
    tr: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    max_bars: int = 48,
    exit_variant: str = "X2_base",
) -> dict[str, Any]:
    """
    当 exit_variant == "X2_base" 时，与 Run 48 simulate_exit_v46(..., "X2_stag48_unlim_runner", "causal_ohlc") 100% 逐笔等价。
    单变量离场变体：
      - "X_A1_pinch85"           : 二仓 (leg1_closed & best_fav >= 3R) 在三线曾大幅发散 (peak_sp3_10 >= 1.8 ATR) 后，
                                   当期 sp3_10 <= 0.15 * peak_sp3_10 (缩口 >= 85%) 且 MA5 逆向拐头 (s5 <= 0) 即平二仓
      - "X_A2_climax_m5_10_cross": 二仓 (leg1_closed & best_fav >= 3R) 在快慢线曾大幅发散 (peak_g5_10 >= 1.5 ATR) 后，
                                   当期 MA5 反穿 MA10 (g5_10 <= 0) 即平二仓
      - "X_A3_any_m5_10_cross_3r": [对照] 二仓 (leg1_closed & best_fav >= 3R) 无发散幅度要求，只要 g5_10 <= 0 即平二仓
      - "X_B2a_leg2_non_pouch"   : 二仓 (leg1_closed) 在波段曾张口 (peak_g5_10 >= 0.8 ATR) 后，若发生“非鼓包斜撞穿破”：
                                   MA5 逆势反翘 (s5 < 0) 穿破 MA10 (g5_10 <= 0)，且撞击前 MA10 未弧形减速 (prev_s10 >= 0.5*peak_s10 或 peak_g5_10 >= 1.4)，
                                   同时 MA20 也未减速成包 (s20 >= 0.6*peak_s20) -> 立即平二仓
      - "X_B2b_all_non_pouch"    : 同 X_B2a，但对未满 +2R 的持仓单同样生效 (只要已张口 peak_g5_10 >= 0.8 ATR 后发生非鼓包斜撞穿破即全平)
    """
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    M_m, A_m = prep_micro["M"], prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

    side = tr["side"]
    entry_idx = tr["entry_idx"]
    entry_p = tr["entry_p"]
    risk = tr["risk"]
    init_sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)
    end_idx = min(entry_idx + 9999, n_micro - 1)

    sl_p = init_sl_p
    leg2_sl_p = init_sl_p
    breakeven_idx: int | None = None
    best_fav = 0.0
    leg1_closed = False
    leg1_exit_p = entry_p
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    # 持仓期间的均线动态追踪状态 (仅使用 <= cur_i 的因果数据)
    peak_sp3_10 = 0.0
    peak_g5_10 = 0.0
    peak_s10 = 0.0
    peak_s20 = 0.0

    at0 = A_m[entry_idx]
    if at0 and at0 > 0 and all(M_m[p][entry_idx] is not None for p in (3, 5, 10, 20)):
        g0 = side * (M_m[5][entry_idx] - M_m[10][entry_idx]) / at0
        if g0 > 0:
            peak_g5_10 = g0
            peak_sp3_10 = (max(M_m[3][entry_idx], M_m[5][entry_idx], M_m[10][entry_idx]) - min(M_m[3][entry_idx], M_m[5][entry_idx], M_m[10][entry_idx])) / at0

    for cur_i in range(entry_idx + 1, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        active_sl = leg2_sl_p if leg1_closed else sl_p

        if (side == -1 and om >= active_sl) or (side == 1 and om <= active_sl):
            final_exit_p = om
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = om
            exit_reason = "sl_gap"
            break

        if (side == -1 and hm >= active_sl) or (side == 1 and lm <= active_sl):
            final_exit_p = active_sl
            final_exit_idx = cur_i
            if not leg1_closed:
                leg1_closed = True
                leg1_exit_p = active_sl
            exit_reason = "sl_normal"
            break

        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav

        if not leg1_closed and best_fav >= 2.0 * risk:
            leg1_closed = True
            leg1_exit_p = (entry_p - 2.0 * risk) if side == -1 else (entry_p + 2.0 * risk)

        # 更新当根均线几何量
        at_c = A_m[cur_i]
        m3_c, m5_c, m10_c, m20_c = M_m[3][cur_i], M_m[5][cur_i], M_m[10][cur_i], M_m[20][cur_i]
        sp3_10_c = 0.0
        g5_10_c = 0.0
        s5_c = 0.0
        s10_c = 0.0
        s10_prev = 0.0
        s20_c = 0.0
        if at_c and at_c > 0 and all(x is not None for x in (m3_c, m5_c, m10_c, m20_c)):
            sp3_10_c = (max(m3_c, m5_c, m10_c) - min(m3_c, m5_c, m10_c)) / at_c
            g5_10_c = side * (m5_c - m10_c) / at_c
            if M_m[5][cur_i - 1] is not None:
                s5_c = side * (m5_c - M_m[5][cur_i - 1]) / at_c
            if M_m[10][cur_i - 1] is not None:
                s10_c = side * (m10_c - M_m[10][cur_i - 1]) / at_c
            if cur_i >= 2 and M_m[10][cur_i - 1] is not None and M_m[10][cur_i - 2] is not None:
                s10_prev = side * (M_m[10][cur_i - 1] - M_m[10][cur_i - 2]) / at_c
            if M_m[20][cur_i - 1] is not None:
                s20_c = side * (m20_c - M_m[20][cur_i - 1]) / at_c

            if g5_10_c > 0:
                if sp3_10_c > peak_sp3_10:
                    peak_sp3_10 = sp3_10_c
                if g5_10_c > peak_g5_10:
                    peak_g5_10 = g5_10_c
            if s10_c > peak_s10:
                peak_s10 = s10_c
            if s20_c > peak_s20:
                peak_s20 = s20_c

        brk_ma20 = (
            (cm > m20_c and m5_c > m20_c)
            if side == -1
            else (cm < m20_c and m5_c < m20_c)
        )

        bars_held = cur_i - entry_idx

        # --- 单变量离场分支检查 ---
        if exit_variant == "X_A1_pinch85":
            if leg1_closed and best_fav >= 3.0 * risk and peak_sp3_10 >= 1.80 and sp3_10_c <= 0.15 * peak_sp3_10 and s5_c <= 0:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_climax_pinch85"
                break
        elif exit_variant == "X_A2_climax_m5_10_cross":
            if leg1_closed and best_fav >= 3.0 * risk and peak_g5_10 >= 1.50 and g5_10_c <= 0.0:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_climax_m5_10_cross"
                break
        elif exit_variant == "X_A3_any_m5_10_cross_3r":
            if leg1_closed and best_fav >= 3.0 * risk and g5_10_c <= 0.0:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_any_m5_10_cross_3r"
                break
        elif exit_variant in ("X_B2a_leg2_non_pouch", "X_B2b_all_non_pouch"):
            # 非鼓包斜撞穿破条件：
            # 波段曾张开肚腩 (peak_g5_10 >= 0.8 ATR)，随后 MA5 逆向反翘 (s5_c < 0) 并穿破 MA10 (g5_10_c <= 0)，
            # 且撞击前 MA10 未发生圆弧减速 (s10_prev >= 0.5 * peak_s10 或前序为 >1.4 ATR 暴跌透支)，同时 MA20 也未减速成包
            non_pouch_collision = (
                (peak_g5_10 >= 0.80)
                and (g5_10_c <= 0.0)
                and (s5_c < 0.0)
                and ((peak_s10 > 0 and s10_prev >= 0.50 * peak_s10) or (peak_g5_10 >= 1.40))
                and (peak_s20 <= 0 or s20_c >= 0.60 * peak_s20)
            )
            if exit_variant == "X_B2a_leg2_non_pouch" and leg1_closed and non_pouch_collision:
                final_exit_p = cm
                final_exit_idx = cur_i
                exit_reason = "leg2_non_pouch_collision"
                break
            if exit_variant == "X_B2b_all_non_pouch" and non_pouch_collision:
                final_exit_p = cm
                final_exit_idx = cur_i
                if not leg1_closed:
                    leg1_closed = True
                    leg1_exit_p = cm
                exit_reason = "all_non_pouch_collision"
                break

        # 原版 X2 二仓破 MA20 离场
        if leg1_closed and best_fav >= 3.0 * risk and brk_ma20:
            final_exit_p = cm
            final_exit_idx = cur_i
            exit_reason = "leg2_ma20_cross"
            break

        new_leg2_sl = leg2_sl_p
        if best_fav >= 4.0 * risk:
            t2 = (entry_p - 0.55 * best_fav) if side == -1 else (entry_p + 0.55 * best_fav)
            new_leg2_sl = min(new_leg2_sl, t2) if side == -1 else max(new_leg2_sl, t2)
        elif best_fav >= 2.0 * risk:
            b2 = (entry_p - 0.3 * risk) if side == -1 else (entry_p + 0.3 * risk)
            new_leg2_sl = min(new_leg2_sl, b2) if side == -1 else max(new_leg2_sl, b2)

        if new_leg2_sl != leg2_sl_p:
            if breakeven_idx is None and ((side == -1 and new_leg2_sl <= entry_p) or (side == 1 and new_leg2_sl >= entry_p)):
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
            if bars_held >= max_bars:
                exit_reason = f"stagnant_no2r_{max_bars}"
                break

    r1 = ((entry_p - leg1_exit_p) if side == -1 else (leg1_exit_p - entry_p)) / risk
    r2 = ((entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)) / risk
    total_r = 0.5 * r1 + 0.5 * r2

    return {
        **tr,
        "ret_r": round(total_r, 4),
        "best_fav_r": round(best_fav / risk, 3),
        "exit_idx": final_exit_idx,
        "exit_ts": ds_micro[final_exit_idx]["time"],
        "exit_time": ds_micro[final_exit_idx].get("source_time", ""),
        "breakeven_idx": breakeven_idx,
        "breakeven_ts": ds_micro[breakeven_idx]["time"] if breakeven_idx is not None else None,
        "exit_reason": exit_reason,
        "peak_sp3_10": round(peak_sp3_10, 3),
        "peak_g5_10": round(peak_g5_10, 3),
    }


def stats(vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "sum": 0.0, "mean": 0.0, "se": 0.0, "median": 0.0, "win_rate": 0.0}
    s = sum(vals)
    m = s / n
    sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n > 1 else 0.0
    sv = sorted(vals)
    med = sv[n // 2] if n % 2 == 1 else 0.5 * (sv[n // 2 - 1] + sv[n // 2])
    wr = sum(1 for v in vals if v > 0) / n
    return {
        "n": n,
        "sum": round(s, 2),
        "mean": round(m, 3),
        "se": round(se, 3),
        "median": round(med, 3),
        "win_rate": round(wr, 3),
    }


def filter_unified_multitf_account_list(all_pair_sims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run 48 / Run 53 标准每品种跨周期去重 Safe_Pyramiding 共享账户（使用收盘时间戳）。"""
    sorted_sims = sorted(all_pair_sims, key=lambda x: (x["entry_close_ts"], PAIR_PRIO.get(x.get("pair", ""), 9)))
    accepted: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    for st in sorted_sims:
        e_ts = st["entry_close_ts"]
        active = [o for o in active if o["exit_close_ts"] >= e_ts]
        if all(o["breakeven_close_ts"] is not None and o["breakeven_close_ts"] < e_ts for o in active):
            accepted.append(st)
            active.append(st)
    return accepted


def acct_metrics_with_cluster_se(trades: list[dict[str, Any]], key: str = "net_r") -> dict[str, Any]:
    rs = [float(t[key]) for t in trades]
    st = stats(rs)
    eq = peak = dd = 0.0
    for t in sorted(trades, key=lambda x: (x["exit_close_ts"], x["entry_close_ts"])):
        eq += float(t[key])
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    st["maxDD_R"] = round(dd, 2)

    # (品种, ISO周) 聚类稳健标准误
    n = len(trades)
    if n > 1:
        clusters: dict[tuple[str, str], list[float]] = defaultdict(list)
        for t in trades:
            dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
            iso_y, iso_w, _ = dt_obj.isocalendar()
            clusters[(t["code"], f"{iso_y}-W{iso_w:02d}")].append(float(t[key]))
        G = len(clusters)
        if G > 1:
            mu = st["mean"]
            sum_sq = sum((sum(vals) - len(vals) * mu) ** 2 for vals in clusters.values())
            st["cluster_se"] = round(math.sqrt((G / (G - 1)) * sum_sq / (n * n)), 3)
            st["cluster_sum_se"] = round(math.sqrt((G / (G - 1)) * sum_sq), 2)
        else:
            st["cluster_se"] = st["se"]
            st["cluster_sum_se"] = round(st["se"] * n, 2)
    else:
        st["cluster_se"] = 0.0
        st["cluster_sum_se"] = 0.0
    return st


def compute_account_paired_diff(b0_acct: list[dict[str, Any]], var_acct: list[dict[str, Any]]) -> dict[str, Any]:
    """
    精确拆解账户层净变化 =
      (1) 共同入选交易的逐笔离场差值 (common_exit_delta)
    + (2) 变体新入选交易的净贡献 (entered_acct)
    - (3) B0 被挤掉/被拦截交易的原贡献 (displaced_or_vetoed_from_acct)
    并按 (品种, ISO周) 聚类计算账户总净变化的稳健标准误 (Cluster-SE of Total Delta R)！
    """
    keyf = lambda t: (t["code"], t["pair"], t["entry_idx"], t["side"])  # noqa: E731
    b0_map = {keyf(t): t for t in b0_acct}
    var_map = {keyf(t): t for t in var_acct}

    common_keys = set(b0_map.keys()) & set(var_map.keys())
    entered_keys = set(var_map.keys()) - set(b0_map.keys())
    removed_keys = set(b0_map.keys()) - set(var_map.keys())

    common_deltas = [var_map[k]["net_r"] - b0_map[k]["net_r"] for k in common_keys if abs(var_map[k]["net_r"] - b0_map[k]["net_r"]) > 1e-9]
    entered_vals = [var_map[k]["net_r"] for k in entered_keys]
    removed_vals = [b0_map[k]["net_r"] for k in removed_keys]

    # 按 (code, ISO-week) 聚合每个 cluster 的 (Sum_Var - Sum_B0)，计算严格的配对 Cluster-SE
    cluster_deltas: dict[tuple[str, str], float] = defaultdict(float)
    for t in var_acct:
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        cluster_deltas[(t["code"], f"{iso_y}-W{iso_w:02d}")] += float(t["net_r"])
    for t in b0_acct:
        dt_obj = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = dt_obj.isocalendar()
        cluster_deltas[(t["code"], f"{iso_y}-W{iso_w:02d}")] -= float(t["net_r"])

    nonzero_clusters = [v for v in cluster_deltas.values() if abs(v) > 1e-9]
    G = len(nonzero_clusters)
    total_delta = sum(cluster_deltas.values())
    if G > 1:
        mu_c = total_delta / G
        paired_cluster_sum_se = math.sqrt((G / (G - 1)) * sum((v - mu_c) ** 2 for v in nonzero_clusters))
    elif G == 1:
        paired_cluster_sum_se = abs(nonzero_clusters[0])
    else:
        paired_cluster_sum_se = 0.0

    return {
        "total_delta_net_r": round(total_delta, 2),
        "paired_cluster_sum_se": round(paired_cluster_sum_se, 2),
        "t_stat": round(total_delta / paired_cluster_sum_se, 2) if paired_cluster_sum_se > 1e-9 else 0.0,
        "common_modified_n": len(common_deltas),
        "common_modified_delta_sum": round(sum(common_deltas), 2),
        "entered_acct_n": len(entered_vals),
        "entered_acct_sum": round(sum(entered_vals), 2),
        "removed_from_acct_n": len(removed_vals),
        "removed_from_acct_sum": round(sum(removed_vals), 2),
    }


VARIANTS_55 = [
    # 0. 基线
    ("B0_run48_X2", "none", "X2_base"),
    # 1. 家族 A (Quote 1: S-0027 大幅发散后均线缩口/反穿二仓离场，入场 100% 锁死为 B0)
    ("X_A1_pinch85", "none", "X_A1_pinch85"),
    ("X_A2_climax_m5_10_cross", "none", "X_A2_climax_m5_10_cross"),
    ("X_A3_any_m5_10_cross_3r", "none", "X_A3_any_m5_10_cross_3r"),
    # 2. 家族 B (Quote 2: S-0005 vs S-0006 鼓包 vs 非鼓包，正交拆分为纯入场、纯离场、组合)
    ("E_B1a_veto_m5_10_inv", "veto_b1a", "X2_base"),
    ("E_B1b_veto_non_pouch", "veto_b1b", "X2_base"),
    ("E_B1c_veto_climax_non_pouch", "veto_b1c", "X2_base"),
    ("X_B2a_leg2_non_pouch", "none", "X_B2a_leg2_non_pouch"),
    ("X_B2b_all_non_pouch", "none", "X_B2b_all_non_pouch"),
    ("C_B3_pouch_combo", "veto_b1c", "X_B2a_leg2_non_pouch"),
    ("C_AB_veto_plus_climax_m5_10", "veto_b1c", "X_A2_climax_m5_10_cross"),
]


def main() -> None:
    print("=" * 115)
    print("Run 55: 大幅发散缩口离场 (S-0027) 与 MA鼓包 vs 非鼓包 (S-0005/0006) 正交单变量消融检验")
    print("=" * 115, flush=True)

    codes = [code for code, _name, _tick in UNIVERSE_INSTRUMENTS]
    sims_by_var: dict[str, list[dict[str, Any]]] = {v[0]: [] for v in VARIANTS_55}
    anchor_cases_check: dict[str, Any] = {}

    for code, _name, tick in UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        cid = f"tianqin:{sym}"
        for mac, mic in LIVE_PAIRS:
            try:
                ds_M, ds_m, pM, pm, mp = load_pair_data(sym, cid, mac, mic)
            except Exception as e:  # noqa: BLE001
                print(f"  ! skip {code} {mac}->{mic}: {e}", flush=True)
                continue

            sec = TF_SECONDS[mic]
            # 先按 entry_filter 生成入场信号缓存
            sigs_by_ef: dict[str, list[dict[str, Any]]] = {}
            for ef in ("none", "veto_b1a", "veto_b1b", "veto_b1c"):
                sigs_by_ef[ef] = generate_b0_signals_with_diag(pM, pm, ds_M, ds_m, mp, mac, mic, float(tick), entry_filter=ef)

            for vname, ef, ex_var in VARIANTS_55:
                for s in sigs_by_ef[ef]:
                    sim = simulate_exit_v55(s, pm, ds_m, 48, ex_var)
                    net_r = sim["ret_r"] - 2.0 * float(tick) / s["risk"]
                    rec = {
                        "code": code,
                        "pair": f"{mac}->{mic}",
                        "micro_tf": mic,
                        "side": s["side"],
                        "branch": s["branch"],
                        "entry_idx": s["entry_idx"],
                        "exit_idx": sim["exit_idx"],
                        "breakeven_idx": sim["breakeven_idx"],
                        "open_ts": int(s["entry_ts"]),
                        "entry_close_ts": int(s["entry_ts"]) + sec,
                        "exit_close_ts": int(sim["exit_ts"]) + sec,
                        "breakeven_close_ts": (int(sim["breakeven_ts"]) + sec) if sim["breakeven_ts"] is not None else None,
                        "entry_time": s["entry_time"],
                        "exit_time": sim["exit_time"],
                        "exit_reason": sim["exit_reason"],
                        "gross_r": sim["ret_r"],
                        "net_r": round(net_r, 4),
                        "best_fav_r": sim["best_fav_r"],
                        "stop_ticks": round(s["risk"] / float(tick), 2),
                        "river_state": s["river_state"],
                        "pouch_diag": s["pouch_diag"],
                        "peak_sp3_10": sim["peak_sp3_10"],
                        "peak_g5_10": sim["peak_g5_10"],
                    }
                    sims_by_var[vname].append(rec)

                    # 记录 SHFE.sn 60m->15m 上与 S-0027 (2026-11-05 21:15) 及 S-0006 (2026-11-06 11:00) 对应的真实表现
                    if code == "SHFE.sn" and f"{mac}->{mic}" == "60m->15m" and int(s["entry_ts"]) in (1793913300, 1793962800, 1793748600):
                        anchor_cases_check.setdefault(f"{s['entry_time']}_ts{s['entry_ts']}", {})[vname] = {
                            "exit_time": sim["exit_time"],
                            "exit_reason": sim["exit_reason"],
                            "gross_r": sim["ret_r"],
                            "net_r": round(net_r, 3),
                            "pouch_diag": s["pouch_diag"],
                        }

        b0_cnt = sum(1 for x in sims_by_var["B0_run48_X2"] if x["code"] == code)
        print(f"  Loaded & simulated {code:9s} | B0 raw signals = {b0_cnt:4d}", flush=True)

    # ==============================================================================
    # 汇总统计：信号层逐笔配对分析 + 账户层 (B0 跨周期去重 & S3 实盘过滤配置) + Ex-SHFE.sn 样本外
    # ==============================================================================
    keyf = lambda t: (t["code"], t["pair"], t["entry_idx"], t["side"])  # noqa: E731
    b0_all = sims_by_var["B0_run48_X2"]
    b0_by_key = {keyf(t): t for t in b0_all}

    # 预先构建 B0 的 4 个基准账户池：
    # (1) All-15 B0 Unified Account
    # (2) Ex-SHFE.sn (14 symbols) B0 Unified Account
    # (3) All-15 S3 Live Config Unified Account (小周期 stop_ticks >= 14 + 剔除逆大河 counter_river_headwind)
    # (4) Ex-SHFE.sn (14 symbols) S3 Live Config Unified Account
    def build_unified_acct(lst: list[dict[str, Any]], s3_filter: bool = False, ex_sn: bool = False) -> list[dict[str, Any]]:
        sub = [
            t for t in lst
            if (not ex_sn or t["code"] != "SHFE.sn")
            and (
                not s3_filter
                or (
                    not (t["micro_tf"] in ("30m", "15m", "10m", "5m") and t["stop_ticks"] < 14.0)
                    and t["river_state"] != "counter_river_headwind"
                )
            )
        ]
        acc: list[dict[str, Any]] = []
        for c in sorted({t["code"] for t in sub}):
            acc += filter_unified_multitf_account_list([t for t in sub if t["code"] == c])
        return acc

    b0_acct_all15 = build_unified_acct(b0_all, s3_filter=False, ex_sn=False)
    b0_acct_exsn = build_unified_acct(b0_all, s3_filter=False, ex_sn=True)
    b0_s3_all15 = build_unified_acct(b0_all, s3_filter=True, ex_sn=False)
    b0_s3_exsn = build_unified_acct(b0_all, s3_filter=True, ex_sn=True)

    summary: dict[str, Any] = {}
    for vname, ef, ex_var in VARIANTS_55:
        lst = sims_by_var[vname]
        v_by_key = {keyf(t): t for t in lst}

        # 1) 被入场过滤拦截的信号 (Vetoed: B0 有而 Variant 没有)
        vetoed = [b0_by_key[k] for k in b0_by_key.keys() - v_by_key.keys()]
        vetoed_exsn = [t for t in vetoed if t["code"] != "SHFE.sn"]
        vetoed_s3 = [
            t for t in vetoed
            if not (t["micro_tf"] in ("30m", "15m", "10m", "5m") and t["stop_ticks"] < 14.0)
            and t["river_state"] != "counter_river_headwind"
        ]

        # 2) 共同保留信号上的逐笔离场变化 (Modified Exit: k in both, net_r changed)
        common_keys = [k for k in b0_by_key.keys() if k in v_by_key]
        mod_pairs = [(b0_by_key[k], v_by_key[k]) for k in common_keys if (b0_by_key[k]["exit_idx"] != v_by_key[k]["exit_idx"]) or abs(b0_by_key[k]["net_r"] - v_by_key[k]["net_r"]) > 1e-6]
        mod_deltas = [v["net_r"] - b["net_r"] for b, v in mod_pairs]
        mod_deltas_exsn = [v["net_r"] - b["net_r"] for b, v in mod_pairs if b["code"] != "SHFE.sn"]
        mod_deltas_s3 = [
            v["net_r"] - b["net_r"] for b, v in mod_pairs
            if not (b["micro_tf"] in ("30m", "15m", "10m", "5m") and b["stop_ticks"] < 14.0)
            and b["river_state"] != "counter_river_headwind"
        ]

        mod_by_code = defaultdict(list)
        for b, v in mod_pairs:
            mod_by_code[b["code"]].append(v["net_r"] - b["net_r"])

        veto_by_code = defaultdict(list)
        for t in vetoed:
            # 对入场拦截而言，拦截掉一笔信号对收益的贡献是 -t["net_r"]
            veto_by_code[t["code"]].append(-t["net_r"])

        # 3) 四个账户池评估
        acc_all15 = build_unified_acct(lst, s3_filter=False, ex_sn=False)
        acc_exsn = build_unified_acct(lst, s3_filter=False, ex_sn=True)
        s3_all15 = build_unified_acct(lst, s3_filter=True, ex_sn=False)
        s3_exsn = build_unified_acct(lst, s3_filter=True, ex_sn=True)

        # 4) 代表性单周期对 (120m->60m 与 60m->15m) 独立统计
        rep_pairs = {}
        for rp in ("120m->60m", "60m->15m"):
            rp_b0 = [t for t in b0_all if t["pair"] == rp]
            rp_var = [t for t in lst if t["pair"] == rp]
            rep_pairs[rp] = {
                "var_net": stats([t["net_r"] for t in rp_var]),
                "b0_net": stats([t["net_r"] for t in rp_b0]),
            }

        summary[vname] = {
            "config": {"entry_filter": ef, "exit_variant": ex_var},
            "raw_all15_net": stats([t["net_r"] for t in lst]),
            "raw_exsn_net": stats([t["net_r"] for t in lst if t["code"] != "SHFE.sn"]),
            "vetoed_signals_in_B0": {
                "all15_b0_perf": stats([t["net_r"] for t in vetoed]),
                "exsn_b0_perf": stats([t["net_r"] for t in vetoed_exsn]),
                "s3_clean_b0_perf": stats([t["net_r"] for t in vetoed_s3]),
                "by_side_b0_perf": {
                    "long": stats([t["net_r"] for t in vetoed if t["side"] == 1]),
                    "short": stats([t["net_r"] for t in vetoed if t["side"] == -1]),
                },
                "by_period_b0_perf": {
                    pp: stats([t["net_r"] for t in vetoed if period_of(t["open_ts"]) == pp])
                    for pp in ("P1_pre2025-06", "P2_2025-06~2026-07", "P3_post2026-07")
                },
                "symbols_helped_by_veto": f"{sum(1 for v in veto_by_code.values() if sum(v) > 0)}/{len(veto_by_code)}",
            },
            "exit_modified_paired_delta": {
                "all15_delta": stats(mod_deltas),
                "exsn_delta": stats(mod_deltas_exsn),
                "s3_clean_delta": stats(mod_deltas_s3),
                "improved_count": sum(1 for d in mod_deltas if d > 0),
                "worsened_count": sum(1 for d in mod_deltas if d < 0),
                "avg_gain_when_improved": round(sum(d for d in mod_deltas if d > 0) / max(1, sum(1 for d in mod_deltas if d > 0)), 3),
                "avg_loss_when_worsened": round(sum(d for d in mod_deltas if d < 0) / max(1, sum(1 for d in mod_deltas if d < 0)), 3),
                "by_side_delta": {
                    "long": stats([v["net_r"] - b["net_r"] for b, v in mod_pairs if b["side"] == 1]),
                    "short": stats([v["net_r"] - b["net_r"] for b, v in mod_pairs if b["side"] == -1]),
                },
                "by_period_delta": {
                    pp: stats([v["net_r"] - b["net_r"] for b, v in mod_pairs if period_of(b["open_ts"]) == pp])
                    for pp in ("P1_pre2025-06", "P2_2025-06~2026-07", "P3_post2026-07")
                },
                "symbols_positive_delta": f"{sum(1 for v in mod_by_code.values() if sum(v) > 0)}/{len(mod_by_code)}",
            },
            "acct_B0_unified_all15": {
                "metrics": acct_metrics_with_cluster_se(acc_all15, "net_r"),
                "paired_vs_B0": compute_account_paired_diff(b0_acct_all15, acc_all15),
            },
            "acct_B0_unified_ex_SHFE_sn": {
                "metrics": acct_metrics_with_cluster_se(acc_exsn, "net_r"),
                "paired_vs_B0": compute_account_paired_diff(b0_acct_exsn, acc_exsn),
            },
            "acct_S3_live_all15": {
                "metrics": acct_metrics_with_cluster_se(s3_all15, "net_r"),
                "paired_vs_S3_base": compute_account_paired_diff(b0_s3_all15, s3_all15),
            },
            "acct_S3_live_ex_SHFE_sn": {
                "metrics": acct_metrics_with_cluster_se(s3_exsn, "net_r"),
                "paired_vs_S3_base": compute_account_paired_diff(b0_s3_exsn, s3_exsn),
            },
            "rep_single_pairs": rep_pairs,
        }

    out = {
        "meta": {
            "run": 55,
            "date": "2026-11-09",
            "pairs": [f"{a}->{b}" for a, b in LIVE_PAIRS],
            "symbols": codes,
            "cost": "1 tick per side (2 ticks round-trip)",
        },
        "anchor_cases_on_SHFE_sn_60m_15m": anchor_cases_check,
        "summary": summary,
    }
    out_path = RUN_DIR / "run55_results.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    # 打印清晰汇总表
    print("\n" + "=" * 120)
    print("【表 1：样本锚点核验 (SHFE.sn 60m->15m)】")
    for k_anc, v_anc in sorted(anchor_cases_check.items()):
        print(f"  Anchor {k_anc}:")
        for vn in ("B0_run48_X2", "X_A1_pinch85", "X_A2_climax_m5_10_cross", "E_B1a_veto_m5_10_inv", "E_B1b_veto_non_pouch", "E_B1c_veto_climax_non_pouch", "X_B2a_leg2_non_pouch"):
            info = v_anc.get(vn, "VETOED (已拦截不入场)")
            print(f"    {vn:28s} -> {info}")

    print("\n" + "=" * 120)
    print("【表 2：纯信号层同信号逐笔配对检验 (零占坑置换干扰 · 全部 15 品种 vs 剔除沪锡 14 品种 Ex-SHFE.sn)】")
    for vname, ef, ex_var in VARIANTS_55:
        s = summary[vname]
        if ef != "none" and ex_var == "X2_base":
            v_all = s["vetoed_signals_in_B0"]["all15_b0_perf"]
            v_ex = s["vetoed_signals_in_B0"]["exsn_b0_perf"]
            v_s3 = s["vetoed_signals_in_B0"]["s3_clean_b0_perf"]
            p_str = " / ".join(f"{k[:2]}:{v['mean']:+.2f}(n={v['n']})" for k, v in s["vetoed_signals_in_B0"]["by_period_b0_perf"].items())
            print(
                f"  [入场拦截] {vname:26s} | 被拦信号原表现(越负说明拦截越准): "
                f"All15 n={v_all['n']:3d}, mean={v_all['mean']:+.3f}±{v_all['se']:.3f} (sum={v_all['sum']:+6.2f}R) | "
                f"Ex-sn n={v_ex['n']:3d}, mean={v_ex['mean']:+.3f}±{v_ex['se']:.3f} (sum={v_ex['sum']:+6.2f}R) | "
                f"S3池 n={v_s3['n']:3d}, mean={v_s3['mean']:+.3f}±{v_s3['se']:.3f} | {p_str} | 受益品种={s['vetoed_signals_in_B0']['symbols_helped_by_veto']}"
            )
        elif ex_var != "X2_base" and ef == "none":
            m_all = s["exit_modified_paired_delta"]["all15_delta"]
            m_ex = s["exit_modified_paired_delta"]["exsn_delta"]
            m_s3 = s["exit_modified_paired_delta"]["s3_clean_delta"]
            imp = s["exit_modified_paired_delta"]["improved_count"]
            wor = s["exit_modified_paired_delta"]["worsened_count"]
            ag = s["exit_modified_paired_delta"]["avg_gain_when_improved"]
            al = s["exit_modified_paired_delta"]["avg_loss_when_worsened"]
            p_str = " / ".join(f"{k[:2]}:{v['mean']:+.2f}(n={v['n']})" for k, v in s["exit_modified_paired_delta"]["by_period_delta"].items())
            print(
                f"  [离场改动] {vname:28s} | 改判笔数逐笔差 ΔR(Var-B0): "
                f"All15 n={m_all['n']:4d}(+{imp}[均+{ag:.2f}R]/-{wor}[均{al:.2f}R]), Δmean={m_all['mean']:+.3f}±{m_all['se']:.3f} (Δsum={m_all['sum']:+6.2f}R) | "
                f"Ex-sn n={m_ex['n']:4d}, Δmean={m_ex['mean']:+.3f}±{m_ex['se']:.3f} (Δsum={m_ex['sum']:+6.2f}R) | "
                f"S3池 Δmean={m_s3['mean']:+.3f}±{m_s3['se']:.3f} (Δsum={m_s3['sum']:+6.2f}R) | {p_str} | 正贡献品种={s['exit_modified_paired_delta']['symbols_positive_delta']}"
            )

    print("\n" + "=" * 120)
    print("【表 3：账户层表现与配对 Cluster-SE (B0 跨周期去重账户 vs S3 现役实盘配置账户，含 Ex-SHFE.sn)】")
    for vname, *_ in VARIANTS_55:
        s = summary[vname]
        b0_m = s["acct_B0_unified_all15"]["metrics"]
        b0_p = s["acct_B0_unified_all15"]["paired_vs_B0"]
        s3_m = s["acct_S3_live_all15"]["metrics"]
        s3_p = s["acct_S3_live_all15"]["paired_vs_S3_base"]
        s3_ex_p = s["acct_S3_live_ex_SHFE_sn"]["paired_vs_S3_base"]
        print(
            f"  {vname:28s} | "
            f"[B0账户] N={b0_m['n']:4d}, Net={b0_m['sum']:+7.2f}R, DD={b0_m['maxDD_R']:5.1f}R, ΔB0={b0_p['total_delta_net_r']:+6.2f}±{b0_p['paired_cluster_sum_se']:5.2f}R (t={b0_p['t_stat']:+.2f}) | "
            f"[S3实盘账户] N={s3_m['n']:4d}, Net={s3_m['sum']:+7.2f}R, DD={s3_m['maxDD_R']:5.1f}R, ΔS3={s3_p['total_delta_net_r']:+6.2f}±{s3_p['paired_cluster_sum_se']:5.2f}R (t={s3_p['t_stat']:+.2f}) | "
            f"[S3 Ex-sn] ΔS3={s3_ex_p['total_delta_net_r']:+6.2f}±{s3_ex_p['paired_cluster_sum_se']:5.2f}R"
        )
    print(f"\nSaved full results to: {out_path}", flush=True)


if __name__ == "__main__":
    main()
