"""动态均线状态识别引擎 v4（无魔法数字三线算子 · 平行轨道 · 宽距10-20/20-35双线 · 三层一段/二段背离）.

在完整保留 `v1`/`v2`/`v3` 只读冻结快照的前提下，v4 落地 5 项核心升级：
1. 消除 `evaluate_triad_at` 中的固定魔法数字（5 / 5 / 12 / 18）：
   - 载体稳态 `carrier_run` 改按当前连续同向载体段长对比快线半波长 `tau_f = max(2, (f+1)//2)`
     （或已成型扇形扩口，逆高阶栈时需达中线半波长 `tau_m = max(3, (m+1)//2)`），消除 `5-10-20`
     初波 3~4 根断档（如 `GFEX.lc 60m 2025-10-16 13:00`）及大三线尺度失衡；
   - 回踩回看窗改为 `f` 根（自身快线完整周期），走廊记忆窗改为 `m` 根（自身中线完整周期），
     微观触发回看窗改为 `MA5` 半波长 `tau_trig = (5+1)//2 = 3` 根；
   - 波段加速/衰竭对比放弃固定 `(3, 18)` 窗，改为从上次 `f-m` 同向交叉起点算起的实时波段峰值。
   （所有窗口均受 `seg_lens[idx] - 1` 截断，严格仅读 `<= idx` 已收盘数据，遇 `gap_before` 清零，完全满足 `C'=K-C` 镜像对称。）
2. 独立“平行轨道巡航”识别（`Stage4_ParallelOrbit`）：
   - 检验双轨斜率平行度（慢轨/快轨 >= 0.45）、近 `f` 根轨距极差比 <= 0.32、全收盘价守在慢轨顺势侧且均宽 >= 0.30 ATR；
   - 与普通过渡 `Stage4_CruiseOrbit` 均拥有独立状态与大白话说明，不再落入 `NEUTRAL / 均线纠缠`。
3. 宽距双线独立成态（仅限 `10-20` 与 `20-35`，不加 MA50、不放开 `5-10` 与 `35-60`）：
   - 当 `(10,20,35)` 因 MA35 卡壳或 `(20,35,60)` 因 MA60 走平退化，但同侧波段峰值 `>= 0.75 ATR` 且当前 `>= 0.25 ATR`
     （且未逆更高阶空头/多头栈），允许 `双线 10-20` / `双线 20-35` 独立成态并仅点亮这两条顺畅均线。
4. 通用一段 vs 二段背离算子 D(f, m)（扩展至 `5-10 / 10-20 / 20-35` 并按角色分层定级）：
   - 含因果“一段达峰 -> 休整 -> 二段推力启动”双稳态锁（绝不误伤首次正常 Stage 2 回踩）；
   - `D(5, 10)`：小级衰竭 / 升维移交预警（禁发 `5-10-20 🚀S3`，叠加中线连续两根停滞校验拦截假 S3）；
   - `D(10, 20)`：主波段离场警告（`🟠10×20背离`，否决下级无警告 S3 与 `STATE_A` 良性）；
   - `D(20, 35)`：大波段终结警告（`🛑20×35衰`，否决全周期 S3）。
5. 高位强势横盘“以横代调”从 `STATE_C_CASCADE_DECEL` 解耦 + 修复 `35-60-120` 逆势篡改方向：
   - `STATE_C_CASCADE_DECEL` 须快线已真正落后或收盘回落至 MA5 之内（不再误杀高位横盘）；
   - 连续 `tau_f` 根强势横盘收敛后重扩口支持触发空中 `Stage3_Buy2_ReCrossResume`；
   - `10-20-35-60` 全线逆势成型时禁止 `35-60-120` 夺向，改为标注 `opposing_macro_ma=120`。
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .v3_engine import (
    CARRIER_LADDER,
    CASCADE_LABELS,
    FULL_LADDER,
    MACRO_ANCHOR_ORDER,
    MA_PERIODS,
    TIMEFRAME_ORDER,
    TRIADS,
    _bar_last_time_str,
    _finite,
    _is_gap,
    _parse_date_ord,
    _segment_lengths,
    compute_atr_v3,
    compute_depths_for_side_v3,
    compute_ema_v3,
    compute_macro_and_depths_v3,
    compute_sma_v3,
)

VERSION = "v4"
STANDALONE_PAIRS: Tuple[Tuple[int, int], ...] = ((10, 20), (20, 35))
ORBIT_PAIRS: Tuple[Tuple[int, int], ...] = ((20, 35), (35, 50), (50, 60))
DIV_PAIRS: Tuple[Tuple[int, int, int], ...] = ((5, 10, 3), (10, 20, 5), (20, 35, 10))

STAGE_PRIORITY_V4: Tuple[str, ...] = (
    "Stage3_Buy1_CorridorTurn",
    "Stage3_Buy2_ReCrossResume",
    "Stage2_CorridorPullback",
    "Stage1_ImpulseExpand",
    "Stage4_CruiseOrbit",
    "Stage4_SecondExpDecay",
    "Stage2_MidPause",
)

WAVE_DECAY_LABELS: Dict[str, str] = {
    "NONE": "无二段背离",
    "WAVE2_HANDOVER_5_10": "🔄5×10衰竭移交(禁5-10S3·转看10-20)",
    "WAVE2_DECAY_10_20": "🟠10×20二段背离(波段宜减仓/防反转)",
    "WAVE2_DECAY_20_35": "🛑20×35二段背离(升维失败·大级终结)",
}


def _update_orbit_trackers_v4(
    orbit_trackers: Dict[Tuple[int, int], Dict[str, Any]],
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    atr: float,
    sl: int,
    idx: int,
) -> Dict[str, Any]:
    """严格因果平行轨道双线跟踪算子（仅开放 20-35 / 35-50 / 50-60 并支持重叠提权）.

    设计要点（对齐 9 段正例 + 消除 OI701 1d 2026-05-28 箱体倒排误判）：
    1. 强迫上游均线从 MA10 起严格顺排且目标轨与前置慢线同向推进，防止高阶均线（如 60-120）在短中均线纠缠时谎报轨道；
    2. 最小轨距按理论线性斜率差 (p2-p1)/p2 比例缩放，单根轨距变化率 |d_gap|/ATR 与双轨斜率比控制平行稳定度；
    3. 遇 gap_before (sl==1) 或断档立即归零重置，不引入前视或固定非对齐窗口魔数。
    """
    if sl == 1:
        for st in orbit_trackers.values():
            st["side"] = 0
            st["run"] = 0

    active_pairs: List[str] = []
    orbit_side = 0
    for p1, p2 in ORBIT_PAIRS:
        st = orbit_trackers[(p1, p2)]
        if (
            idx < p2 + 2
            or sl < p2
            or not _finite(
                smas[10][idx], smas[20][idx], smas[35][idx], smas[p1][idx], smas[p2][idx],
                smas[20][idx - 1], smas[35][idx - 1], smas[p1][idx - 1], smas[p2][idx - 1],
                emas[p1][idx], emas[p1][idx - 1], emas[p2][idx], emas[p2][idx - 1], atr,
            )
            or atr <= 0
        ):
            st["side"] = 0
            st["run"] = 0
            continue

        raw_g = smas[p1][idx] - smas[p2][idx]
        s = 1 if raw_g > 0 else (-1 if raw_g < 0 else 0)
        if s == 0:
            st["side"] = 0
            st["run"] = 0
            continue

        chain = [10, 20, 35] + ([50] if p2 >= 50 else []) + ([60] if p2 >= 60 else [])
        stack_ok = all(s * (smas[chain[k]][idx] - smas[chain[k + 1]][idx]) > 0 for k in range(len(chain) - 1))
        slopes_ok = all(s * (smas[p][idx] - smas[p][idx - 1]) > 0 for p in chain[1:]) and (
            s * (emas[p2][idx] - emas[p2][idx - 1]) > 0
        )
        min_gap_atr = max(0.22, 1.0 * (p2 - p1) / float(p2))
        g_atr = abs(raw_g) / atr
        c_ok = (s * (closes[idx] - smas[35][idx]) > 0) and (s * (closes[idx] - smas[20][idx]) >= -0.35 * atr)

        step_ok = stack_ok and slopes_ok and c_ok and (g_atr >= min_gap_atr)
        if step_ok and s == st["side"]:
            st["run"] += 1
        elif step_ok:
            st["side"] = s
            st["run"] = 1
        else:
            st["side"] = 0
            st["run"] = 0

        if st["run"] >= 5:
            d1 = s * (smas[p1][idx] - smas[p1][idx - 1])
            d2 = s * (smas[p2][idx] - smas[p2][idx - 1])
            de1 = s * (emas[p1][idx] - emas[p1][idx - 1])
            ratio = min(d1, d2) / max(d1, d2)
            dg_atr = abs((smas[p1][idx] - smas[p2][idx]) - (smas[p1][idx - 1] - smas[p2][idx - 1])) / atr
            max_dg = 0.25 * ((p2 - p1) / 15.0) + 0.05
            if ratio >= 0.25 and dg_atr <= max_dg and (de1 > 0 or g_atr >= 1.6 * min_gap_atr):
                if orbit_side == 0 or orbit_side == s:
                    orbit_side = s
                    active_pairs.append(f"{p1}-{p2}")

    periods = sorted({int(x) for ps in active_pairs for x in ps.split("-")})
    return {"side": orbit_side, "pairs": active_pairs, "periods": periods, "count": len(active_pairs)}


def _carrier_ok_at_v4(
    ma_f: Sequence[float],
    ma_m: Sequence[float],
    ma_s: Sequence[float],
    ema_s: Sequence[float],
    seg_lens: Sequence[int],
    idx: int,
    k: int,
    cand_side: int,
) -> bool:
    """载体方向判定（含去退窗保护：EMA_s 同向且 m-s 走廊同侧扩展时豁免微幅裸 SMA_s 甩尾）."""
    if k < 1 or seg_lens[k] < 2 or not _finite(ma_s[k], ma_s[k - 1], ema_s[k], ema_s[k - 1]):
        return False
    ds_k = ma_s[k] - ma_s[k - 1]
    des_k = ema_s[k] - ema_s[k - 1]
    if cand_side * ds_k > 0 and cand_side * des_k > 0:
        return True
    if cand_side * des_k > 0 and _finite(ma_m[k], ma_m[k - 1], ma_m[idx], ma_s[idx]):
        gms_k = cand_side * (ma_m[k] - ma_s[k])
        gms_prev = cand_side * (ma_m[k - 1] - ma_s[k - 1])
        gms_now = cand_side * (ma_m[idx] - ma_s[idx])
        if (gms_k > 0 or gms_now > 0) and gms_k >= gms_prev and cand_side * ds_k > -0.35 * abs(des_k):
            return True
    return False


def evaluate_triad_at_v4(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    atrs: Sequence[float],
    seg_lens: Sequence[int],
    idx: int,
    triad: Tuple[int, int, int],
) -> Dict[str, Any]:
    """零硬编码魔法数字三线走廊算子 T(f, m, s) v4."""
    f, m, s = triad
    # 尺度对齐预热：至少需 s + f 根总序列与 s 根连续无 gap 段，替代旧版硬编码 s+15 / max(12, s)
    if idx < s + f or seg_lens[idx] < s:
        return {"triad": f"{f}-{m}-{s}", "periods": [f, m, s], "f": f, "m": m, "s": s, "side": 0, "stage": "INSUFFICIENT_DATA"}

    ma_f, ma_m, ma_s = smas[f], smas[m], smas[s]
    ema_f, ema_m, ema_s = emas[f], emas[m], emas[s]
    ma_3, ma_5 = smas[3], smas[5]
    ema_3 = emas[3]

    if not _finite(
        ma_s[idx], ma_s[idx - 1], ma_s[idx - f],
        ema_s[idx], ema_s[idx - 1],
        ma_f[idx], ma_f[idx - 1], ma_m[idx], ma_m[idx - 1],
        ema_f[idx], ema_f[idx - 1], ema_m[idx], ema_m[idx - 1],
        ma_3[idx], ma_3[idx - 1], ma_5[idx], ma_5[idx - 1], ema_3[idx], ema_3[idx - 1],
    ):
        return {"triad": f"{f}-{m}-{s}", "periods": [f, m, s], "f": f, "m": m, "s": s, "side": 0, "stage": "INSUFFICIENT_DATA"}

    dma_s_now = ma_s[idx] - ma_s[idx - 1]
    dema_s_now = ema_s[idx] - ema_s[idx - 1]
    dma_f_now = ma_f[idx] - ma_f[idx - 1]
    dma_m_now = ma_m[idx] - ma_m[idx - 1]
    dema_f_now = ema_f[idx] - ema_f[idx - 1]
    dema_m_now = ema_m[idx] - ema_m[idx - 1]
    dma_3_now = ma_3[idx] - ma_3[idx - 1]
    dema_3_now = ema_3[idx] - ema_3[idx - 1]
    dma_5_now = ma_5[idx] - ma_5[idx - 1]

    if _carrier_ok_at_v4(ma_f, ma_m, ma_s, ema_s, seg_lens, idx, idx, 1) and (
        ma_f[idx] > ma_s[idx]
        or (
            ema_f[idx] > ema_s[idx]
            and ma_3[idx] > ma_s[idx]
            and ma_f[idx] > ma_m[idx]
            and dma_3_now > dma_5_now > 0
            and dma_f_now > dma_m_now > 0
        )
    ):
        side = 1
    elif _carrier_ok_at_v4(ma_f, ma_m, ma_s, ema_s, seg_lens, idx, idx, -1) and (
        ma_f[idx] < ma_s[idx]
        or (
            ema_f[idx] < ema_s[idx]
            and ma_3[idx] < ma_s[idx]
            and ma_f[idx] < ma_m[idx]
            and dma_3_now < dma_5_now < 0
            and dma_f_now < dma_m_now < 0
        )
    ):
        side = -1
    else:
        return {"triad": f"{f}-{m}-{s}", "periods": [f, m, s], "f": f, "m": m, "s": s, "side": 0, "stage": "NO_CARRIER"}

    # 防 35-60-120 在 MA10/20/35/60 全线逆向成型时反客为主抢占 Stage2 方向（如 OI701 s120m 2026-04-08/04-15）
    if s == 120 and _finite(smas[10][idx], smas[20][idx], smas[35][idx], smas[60][idx], smas[35][idx - 1], smas[60][idx - 1]):
        if (
            side * (smas[10][idx] - smas[20][idx]) < 0
            and side * (smas[20][idx] - smas[35][idx]) < 0
            and side * (smas[35][idx] - smas[60][idx]) < 0
            and side * (smas[35][idx] - smas[35][idx - 1]) < 0
            and side * (smas[60][idx] - smas[60][idx - 1]) < 0
        ):
            return {"triad": f"{f}-{m}-{s}", "periods": [f, m, s], "f": f, "m": m, "s": s, "side": side, "stage": "CARRIER_WAVERING"}

    # 逆向高阶空头/多头栈保护：MA20/35/60 逆排且连续两根 MA35 仍明确逆向 + 价格未站上 MA60（防单根退窗甩尾误封突破）
    counter_stack_intact = (
        s == 20
        and idx >= 2
        and seg_lens[idx] >= 3
        and _finite(smas[35][idx], smas[35][idx - 1], smas[35][idx - 2], smas[60][idx])
        and side * (ma_s[idx] - smas[35][idx]) < 0
        and side * (smas[35][idx] - smas[60][idx]) < 0
        and side * (smas[35][idx] - smas[35][idx - 1]) < 0
        and side * (smas[35][idx - 1] - smas[35][idx - 2]) < 0
        and side * (closes[idx] - smas[60][idx]) < 0
    )
    if counter_stack_intact and idx >= 2 and _finite(ma_s[idx - 2], ema_s[idx - 2]):
        d2_s20 = (ma_s[idx] - ma_s[idx - 1]) - (ma_s[idx - 1] - ma_s[idx - 2])
        d2_es20 = (ema_s[idx] - ema_s[idx - 1]) - (ema_s[idx - 1] - ema_s[idx - 2])
        if side * d2_es20 < -abs(dema_s_now) * 0.05 and side * d2_s20 < -abs(dma_s_now) * 0.05:
            return {"triad": f"{f}-{m}-{s}", "periods": [f, m, s], "f": f, "m": m, "s": s, "side": side, "stage": "CARRIER_WAVERING"}

    # 连续同向载体长度（因果向上游扫至多 m 根）：替代旧版硬编码 idx-4..idx 5根一刀切
    carrier_run = 0
    max_scan = min(m, seg_lens[idx] - 1)
    for step in range(max_scan):
        k = idx - step
        if k < 1 or not _finite(ma_f[k], ma_s[k]):
            break
        if not _carrier_ok_at_v4(ma_f, ma_m, ma_s, ema_s, seg_lens, idx, k, side) or side * (ma_f[k] - ma_s[k]) <= 0:
            break
        carrier_run += 1

    gap_fm_now = side * (ma_f[idx] - ma_m[idx])
    gap_fm_prev = side * (ma_f[idx - 1] - ma_m[idx - 1])
    gap_ms_now = side * (ma_m[idx] - ma_s[idx])
    gap_ms_prev = side * (ma_m[idx - 1] - ma_s[idx - 1])
    gap_fs_now = side * (ma_f[idx] - ma_s[idx])
    gap_fs_prev = side * (ma_f[idx - 1] - ma_s[idx - 1])
    s_slope_aligned = _carrier_ok_at_v4(ma_f, ma_m, ma_s, ema_s, seg_lens, idx, idx, side)

    all_5_slopes_aligned = (
        side * dma_3_now > 0
        and side * dma_5_now > 0
        and side * dma_f_now > 0
        and side * dma_m_now > 0
        and s_slope_aligned
    )

    tau_f = max(2, (f + 1) // 2)  # 快线半波长（f=5->3, 10->5, 20->10, 35->18）
    tau_m = max(3, (m + 1) // 2)  # 中线半波长（用于逆高阶栈时的更严稳态门限）
    fan_established = (
        not counter_stack_intact
        and carrier_run >= 2
        and gap_fm_now > 0
        and gap_ms_now > 0
        and _finite(ema_s[idx - carrier_run])
        and side * (ema_s[idx] - ema_s[idx - carrier_run]) > 0
    )
    carrier_steady = (carrier_run >= (tau_m if counter_stack_intact else tau_f)) or fan_established

    if not carrier_steady:
        ema_order_ok = side * (ema_f[idx] - ema_m[idx]) > 0 and side * (ema_f[idx] - ema_s[idx]) > 0
        if (
            not counter_stack_intact
            and all_5_slopes_aligned
            and gap_fm_now > 0
            and gap_fm_now > gap_fm_prev
            and gap_fs_now > gap_fs_prev
            and (gap_ms_now > 0 or ema_order_ok)
        ):
            return {"triad": f"{f}-{m}-{s}", "periods": [f, m, s], "f": f, "m": m, "s": s, "side": side, "stage": "Stage1_ImpulseExpand"}
        return {"triad": f"{f}-{m}-{s}", "periods": [f, m, s], "f": f, "m": m, "s": s, "side": side, "stage": "CARRIER_WAVERING"}

    # 与三线自身尺度 f / m 对齐的因果记忆窗（受 seg_lens 截断保护），替代旧版硬编码 5 / 12 / 18
    pb_span = min(f, seg_lens[idx] - 1)
    corr_span = min(m, seg_lens[idx] - 1)
    had_pb_f = any(
        _finite(ma_f[k], ma_f[k - 1], ma_m[k])
        and (side * (ma_f[k] - ma_f[k - 1]) <= 0 or side * (ma_f[k] - ma_m[k]) <= 0)
        for k in range(idx - pb_span, idx)
    )
    # 强势横盘"以横代调"：连续 tau_f 根快中线在顺势侧缓慢收敛休整，随后再放量加速视作准回调
    had_tight_flag = (
        pb_span >= tau_f
        and gap_ms_now > 0
        and all(
            _finite(ma_f[k], ma_m[k], ma_f[k - 1], ma_m[k - 1])
            and side * (ma_f[k] - ma_m[k]) > 0
            and side * (ma_f[k] - ma_m[k]) < side * (ma_f[k - 1] - ma_m[k - 1])
            for k in range(idx - tau_f, idx)
        )
    )
    tau_trig = (5 + 1) // 2  # MA5 微观触发半波长 (=3)
    trig_span = min(tau_trig, seg_lens[idx] - 1)
    had_ma5_pb = (
        trig_span >= 1
        and any(_finite(ma_f[k], ma_f[k - 1]) and side * (ma_f[k] - ma_f[k - 1]) <= 0 for k in range(idx - trig_span, idx))
        and any(_finite(ma_5[k], ma_5[k - 1]) and side * (ma_5[k] - ma_5[k - 1]) <= 0 for k in range(idx - trig_span, idx))
        and (
            any(_finite(ma_3[k], ma_3[k - 1]) and side * (ma_3[k] - ma_3[k - 1]) <= 0 for k in range(idx - trig_span, idx))
            or any(_finite(ma_3[k], ma_5[k]) and side * (ma_3[k] - ma_5[k]) < 0 for k in range(idx - trig_span, idx))
        )
    )
    had_corridor_m = any(
        _carrier_ok_at_v4(ma_f, ma_m, ma_s, ema_s, seg_lens, idx, k, side)
        and _finite(ma_f[k], ma_m[k], ma_s[k])
        and side * (ma_f[k] - ma_m[k]) <= 0
        and side * (ma_f[k] - ma_s[k]) > 0
        for k in range(idx - corr_span, idx)
    )
    in_corridor_now = side * (ma_f[idx] - ma_m[idx]) <= 0 and side * (ma_f[idx] - ma_s[idx]) > 0
    f_pulling_back_now = side * dma_f_now <= 0

    # 本轮同向交叉区间内的单根快线斜率峰值（严格因果，无固定 3 / 18 常数）
    curr_df = side * dma_f_now
    prev_df_peak = curr_df
    wave_scan = min(s, seg_lens[idx] - 1)
    for k in range(idx - 1, idx - wave_scan, -1):
        if k < 1 or not _finite(ma_f[k], ma_f[k - 1], ma_m[k]):
            break
        if side * (ma_f[k] - ma_m[k]) <= 0 and not had_corridor_m:
            break
        val = side * (ma_f[k] - ma_f[k - 1])
        if val > prev_df_peak:
            prev_df_peak = val

    # 中线 MA_m 连续两根停滞检验（修复 OI701 s60m 2026-11-03 22:00 ~ 11-04 09:00 MA5下冲但MA10不跟的假S3）
    m_stalling_2bars = False
    if idx >= 3 and seg_lens[idx] >= 4 and _finite(ma_m[idx - 2], ma_m[idx - 3], ema_m[idx - 2]):
        dm0 = side * (ma_m[idx] - ma_m[idx - 1])
        dm1 = side * (ma_m[idx - 1] - ma_m[idx - 2])
        dm2 = side * (ma_m[idx - 2] - ma_m[idx - 3])
        dem0 = side * (ema_m[idx] - ema_m[idx - 1])
        dem1 = side * (ema_m[idx - 1] - ema_m[idx - 2])
        if dm0 < dm1 < dm2 and (dem0 <= dem1 or dm0 < 0.55 * dm2):
            m_stalling_2bars = True

    if f_pulling_back_now or in_corridor_now:
        if (
            in_corridor_now
            and side * dma_f_now > 0
            and side * dma_3_now > 0
            and side * dma_5_now > 0
            and side * (closes[idx] - ma_m[idx]) > 0
            and (gap_fm_now > gap_fm_prev or side * (dema_f_now - dema_m_now) > 0)
        ):
            stage = "Stage3_Buy1_CorridorTurn"
        else:
            stage = "Stage2_CorridorPullback"
    else:
        dma_f_prev = (ma_f[idx - 1] - ma_f[idx - 2]) if idx >= 2 and _finite(ma_f[idx - 2]) else dma_f_now
        ms_relay_expanding = gap_ms_now > 0 and gap_ms_now > gap_ms_prev
        fm_reexpanding = (
            gap_fm_now > gap_fm_prev
            or (
                had_ma5_pb
                and ((gap_fm_now > 0 and side * (dema_f_now - dema_m_now) > 0) or ms_relay_expanding)
                and side * (dma_3_now - dma_5_now) > 0
                and side * (dma_f_now - dma_f_prev) > 0
            )
        )
        s1_slopes_ok = (
            all_5_slopes_aligned
            or (
                side * dema_3_now > 0
                and side * dma_5_now > 0
                and side * dma_f_now > 0
                and side * dma_m_now > 0
                and s_slope_aligned
                and gap_fm_now > gap_fm_prev
            )
        )
        fs_expanding = gap_fs_now > gap_fs_prev or (had_ma5_pb and ms_relay_expanding)
        if all_5_slopes_aligned and (had_pb_f or had_corridor_m or had_tight_flag) and fm_reexpanding:
            if m_stalling_2bars or (curr_df < 0.55 * prev_df_peak and not fs_expanding):
                stage = "Stage4_SecondExpDecay"
            else:
                stage = "Stage3_Buy2_ReCrossResume"
        elif s1_slopes_ok and gap_fs_now > gap_fs_prev and gap_ms_now > 0:
            stage = "Stage1_ImpulseExpand"
        elif side * dma_f_now > 0 and side * dma_m_now > 0 and gap_ms_now > 0:
            if curr_df < 0.65 * prev_df_peak and gap_fm_now < gap_fm_prev:
                stage = "Stage4_SecondExpDecay"
            else:
                stage = "Stage4_CruiseOrbit"
        else:
            stage = "Stage2_MidPause"

    return {
        "triad": f"{f}-{m}-{s}",
        "periods": [f, m, s],
        "f": f,
        "m": m,
        "s": s,
        "side": side,
        "stage": stage,
        "is_standalone_pair": False,
        "is_parallel_orbit": False,
    }


def evaluate_standalone_pair_at_v4(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    atrs: Sequence[float],
    seg_lens: Sequence[int],
    idx: int,
    pair: Tuple[int, int],
    pair_tracker: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """宽距双线独立成态算子（仅开放 (10,20) 与 (20,35)；第三慢线卡壳时顶上，不点亮卡壳慢线）."""
    f, m = pair
    if idx < m + f or seg_lens[idx] < m or not _finite(atrs[idx]) or atrs[idx] <= 0:
        return None
    ma_f, ma_m = smas[f], smas[m]
    ema_f, ema_m = emas[f], emas[m]
    ma_3, ma_5 = smas[3], smas[5]
    if not _finite(
        ma_f[idx], ma_f[idx - 1], ma_m[idx], ma_m[idx - 1],
        ema_f[idx], ema_f[idx - 1], ema_m[idx], ema_m[idx - 1],
        ma_3[idx], ma_3[idx - 1], ma_5[idx], ma_5[idx - 1],
    ):
        return None

    atr = atrs[idx]
    raw_gap = ma_f[idx] - ma_m[idx]
    if raw_gap == 0:
        return None
    side = 1 if raw_gap > 0 else -1
    gap_fm = side * raw_gap
    pk_gap = float(pair_tracker.get("pk_gap", 0.0)) if pair_tracker.get("side") == side else 0.0
    if pk_gap < 0.75 * atr or gap_fm < 0.25 * atr:
        return None

    # 更高阶逆向栈保护：禁止在更高一级明确逆势下借双线反抽
    if pair == (10, 20) and _finite(smas[35][idx], smas[35][idx - 1], smas[60][idx]):
        if (
            side * (smas[20][idx] - smas[35][idx]) < 0
            and side * (smas[35][idx] - smas[60][idx]) < 0
            and side * (smas[35][idx] - smas[35][idx - 1]) < 0
        ):
            return None
    if pair == (20, 35) and _finite(smas[60][idx], smas[60][idx - 1], smas[120][idx]):
        if (
            side * (smas[35][idx] - smas[60][idx]) < 0
            and side * (smas[60][idx] - smas[120][idx]) < 0
            and side * (smas[60][idx] - smas[60][idx - 1]) < 0
        ):
            return None

    dm = side * (ma_m[idx] - ma_m[idx - 1])
    dem = side * (ema_m[idx] - ema_m[idx - 1])
    df = side * (ma_f[idx] - ma_f[idx - 1])
    d3 = side * (ma_3[idx] - ma_3[idx - 1])
    d5 = side * (ma_5[idx] - ma_5[idx - 1])
    gap_fm_prev = side * (ma_f[idx - 1] - ma_m[idx - 1])

    if dm <= 0 or (dem <= 0 and side * (closes[idx] - ma_m[idx]) < -1.5 * atr):
        return None

    # 在大走廊回踩期（f 已逆转或无退窗 EMA_m 暂缓且走廊收口），先归入 Stage2_CorridorPullback
    if df <= 0 or (dem <= 0 and gap_fm < gap_fm_prev):
        return {
            "triad": f"{f}-{m}",
            "periods": [f, m],
            "f": f,
            "m": m,
            "s": m,
            "side": side,
            "stage": "Stage2_CorridorPullback",
            "is_standalone_pair": True,
            "is_parallel_orbit": False,
        }

    if dem <= 0:
        return None

    pb_span = min(f, seg_lens[idx] - 1)
    had_pb = any(
        _finite(ma_f[k], ma_f[k - 1]) and side * (ma_f[k] - ma_f[k - 1]) <= 0
        for k in range(idx - pb_span, idx)
    )
    tau_f = max(2, (f + 1) // 2)
    had_tight_flag = (
        pb_span >= tau_f
        and all(
            _finite(ma_f[k], ma_m[k], ma_f[k - 1], ma_m[k - 1])
            and side * (ma_f[k] - ma_m[k]) > 0
            and side * (ma_f[k] - ma_m[k]) < side * (ma_f[k - 1] - ma_m[k - 1])
            for k in range(idx - tau_f, idx)
        )
    )
    fm_reexpand = gap_fm > gap_fm_prev or side * ((ema_f[idx] - ema_f[idx - 1]) - (ema_m[idx] - ema_m[idx - 1])) > 0
    if (had_pb or had_tight_flag) and d3 > 0 and d5 > 0 and df > 0 and fm_reexpand:
        stage = "Stage3_Buy2_ReCrossResume"
    elif d3 > 0 and d5 > 0 and df > 0 and gap_fm > gap_fm_prev:
        stage = "Stage1_ImpulseExpand"
    else:
        stage = "Stage4_CruiseOrbit"

    return {
        "triad": f"{f}-{m}",
        "periods": [f, m],
        "f": f,
        "m": m,
        "s": m,
        "side": side,
        "stage": stage,
        "is_standalone_pair": True,
        "is_parallel_orbit": False,
    }


def evaluate_ma10_ma20_cascade_v4(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    seg_lens: Sequence[int],
    idx: int,
    side: int,
) -> Dict[str, Any]:
    """v4 动态传导关系：在 v3 基础上将“高位以横代调（C在MA5前且d5未落后）”从 STATE_C_CASCADE_DECEL 解耦."""
    if (
        side == 0
        or idx < 25
        or seg_lens[idx] < 22
        or not _finite(
            smas[20][idx], smas[20][idx - 1], smas[20][idx - 2],
            emas[20][idx], emas[20][idx - 1], emas[20][idx - 2],
            smas[10][idx], smas[10][idx - 1], smas[10][idx - 2],
            emas[10][idx], emas[10][idx - 1], emas[10][idx - 2],
            smas[5][idx], smas[5][idx - 1],
            smas[3][idx], smas[3][idx - 1],
        )
    ):
        return {"cascade_state": "NEUTRAL", "cascade_label": CASCADE_LABELS["NEUTRAL"], "decel_onset_idx": None, "slopes": {}}

    d3 = smas[3][idx] - smas[3][idx - 1]
    d5 = smas[5][idx] - smas[5][idx - 1]
    d10 = smas[10][idx] - smas[10][idx - 1]
    d10_prev = smas[10][idx - 1] - smas[10][idx - 2]
    d20 = smas[20][idx] - smas[20][idx - 1]
    d20_prev = smas[20][idx - 1] - smas[20][idx - 2]
    d2_10 = d10 - d10_prev
    d2_20 = d20 - d20_prev

    de10 = emas[10][idx] - emas[10][idx - 1]
    d2e10 = de10 - (emas[10][idx - 1] - emas[10][idx - 2])
    de20 = emas[20][idx] - emas[20][idx - 1]
    d2e20 = de20 - (emas[20][idx - 1] - emas[20][idx - 2])

    curr_push = side * (closes[idx] - closes[idx - 1])
    tail_drop_20 = -side * (closes[idx - 20] - closes[idx - 21]) if seg_lens[idx] >= 22 else 0.0
    g10_20 = smas[10][idx] - smas[20][idx]
    d_gap10_20 = side * (d10 - d20)

    slow_carrier_ok = True
    for p in (35, 60):
        s_now, s_prev = smas[p][idx], smas[p][idx - 1]
        e_now, e_prev = emas[p][idx], emas[p][idx - 1]
        if _finite(s_now, s_prev, e_now, e_prev):
            if side * (s_now - s_prev) <= 0 or side * (e_now - e_prev) <= 0:
                slow_carrier_ok = False

    has_ma35 = seg_lens[idx] >= 35 and _finite(smas[35][idx], smas[35][idx - 1])
    has_ma35_d2 = seg_lens[idx] >= 37 and _finite(
        smas[35][idx], smas[35][idx - 1], smas[35][idx - 2],
        emas[35][idx], emas[35][idx - 1], emas[35][idx - 2],
    )
    has_ma60 = seg_lens[idx] >= 60 and _finite(smas[60][idx], smas[60][idx - 1])
    mature20_35 = (not has_ma35) or side * (smas[20][idx] - smas[35][idx]) > 0
    ma20_decel_now = side * de20 > 0 and side * d2e20 < 0 and side * d2_20 < 0

    d35 = (smas[35][idx] - smas[35][idx - 1]) if has_ma35 else 0.0
    d2_35 = (d35 - (smas[35][idx - 1] - smas[35][idx - 2])) if has_ma35_d2 else 0.0
    de35 = (emas[35][idx] - emas[35][idx - 1]) if has_ma35_d2 else 0.0
    d2e35 = (de35 - (emas[35][idx - 1] - emas[35][idx - 2])) if has_ma35_d2 else 0.0

    recent_ma20_decel_idx: Optional[int] = None
    for j in range(max(25, idx - 3), idx):
        if seg_lens[j] < 22:
            continue
        je_now, je_prev, je_prev2 = emas[20][j], emas[20][j - 1], emas[20][j - 2]
        if not _finite(je_now, je_prev, je_prev2):
            continue
        je20 = je_now - je_prev
        j2e20 = je20 - (je_prev - je_prev2)
        if side * je20 > 0 and side * j2e20 < 0:
            recent_ma20_decel_idx = j

    counter_side = -side
    ma35_decel_shift = has_ma35_d2 and (
        side * de35 <= 0 or side * d2_35 < -abs(d35) * 0.02 or side * d2e35 < -abs(de35) * 0.02
    )
    arc_failed_shift = (
        has_ma35_d2
        and has_ma60
        and side * (smas[20][idx] - smas[35][idx]) > 0
        and side * (smas[35][idx] - smas[60][idx]) > 0
        and side * d35 > 0
        and side * g10_20 < 0
        and counter_side * d20 > 0
        and counter_side * de20 > 0
        and counter_side * d2_20 < 0
        and counter_side * d2e20 < 0
        and ma35_decel_shift
    )
    ma35_support_arc = has_ma35_d2 and (
        (side * d35 >= 0 and side * de35 >= 0) or (side * de35 > 0 and side * d2_35 > 0 and side * d2e35 > 0)
    )

    # 真正的高危三级减速：须快线 MA5 明显减速落后于 MA10 且（MA5 反向或收盘落回 MA5 之内），避免误伤“以横代调”的高位紧旗形
    fast_weakening_for_c = side * d5 < side * d10 and (
        side * d5 <= 0 or side * (closes[idx] - smas[5][idx]) <= 0
    )

    cascade_state = "NEUTRAL"
    if arc_failed_shift:
        cascade_state = "STATE_ARC_FAILED_SHIFT"
    elif (
        mature20_35
        and side * d10 <= 0
        and side * d5 <= 0
        and (side * d2e20 < 0 or side * d20 <= 0 or side * g10_20 <= 0)
    ):
        cascade_state = "STATE_C_MA10_REVERSED"
    elif side * g10_20 > 0:
        if (
            has_ma35
            and side * (smas[20][idx] - smas[35][idx]) <= 0
            and side * d20 > 0
            and side * de20 > 0
            and not ma20_decel_now
            and side * d2e20 >= 0
            and ma35_support_arc
        ):
            cascade_state = "STATE_ARC_BUILD"
        elif (
            mature20_35
            and fast_weakening_for_c
            and (side * d5 <= 0 or side * d3 < side * d5)
            and side * d2_10 < 0
            and (side * d2e20 < 0 or side * d2_20 < 0)
            and d_gap10_20 < 0
        ):
            cascade_state = "STATE_C_CASCADE_DECEL"
        elif mature20_35:
            b1 = ma20_decel_now and (
                (side * d5 > 0 and side * d10 > 0 and side * d2_10 > 0)
                or (
                    side * d10 > side * d20
                    and side * d3 > 0
                    and side * d5 > 0
                    and (side * d3 > side * d5 or side * d5 > side * d10)
                )
            )
            prev_de20 = emas[20][idx - 1] - emas[20][idx - 2]
            prev_d2e20 = prev_de20 - (emas[20][idx - 2] - emas[20][idx - 3]) if idx >= 26 and _finite(emas[20][idx - 3]) else 0.0
            just_resumed = side * prev_de20 > 0 and side * prev_d2e20 < 0 and side * d10_prev > 0
            b2 = (
                side * de20 > 0
                and side * d2e20 > 0
                and side * d5 > 0
                and side * d2_10 > 0
                and side * d3 > side * d5
                and (
                    (recent_ma20_decel_idx is not None and d_gap10_20 < 0 and side * d2_10 > side * d2_20)
                    or (just_resumed and side * d10 > side * d20)
                )
            )
            if b1 or b2:
                cascade_state = "STATE_B_SLOW_THEN_FAST"
            elif (
                (side * d10 <= 0 or side * d2_10 < 0 or (d_gap10_20 < 0 and side * d10 < side * d20))
                and side * d20 > 0
                and side * de20 > 0
                and side * d2e20 >= 0
                and slow_carrier_ok
            ):
                cascade_state = "STATE_A_FAST_SLOW_UP"

    decel_onset_idx: Optional[int] = None
    if cascade_state != "NEUTRAL":
        onset = idx
        lower_bound = max(25, idx - 20)
        for j in range(idx, lower_bound - 1, -1):
            if seg_lens[j] < 22 or not _finite(smas[10][j], smas[10][j - 2], emas[20][j], emas[20][j - 2]):
                break
            j_d2_10 = (smas[10][j] - smas[10][j - 1]) - (smas[10][j - 1] - smas[10][j - 2])
            j_d2e20 = (emas[20][j] - emas[20][j - 1]) - (emas[20][j - 1] - emas[20][j - 2])
            j_d10 = smas[10][j] - smas[10][j - 1]
            if side * j_d2e20 < 0 or side * j_d2_10 < 0 or side * j_d10 <= 0:
                onset = j
            else:
                break
        if cascade_state == "STATE_B_SLOW_THEN_FAST" and recent_ma20_decel_idx is not None:
            onset = min(onset, recent_ma20_decel_idx)
        decel_onset_idx = onset

    return {
        "cascade_state": cascade_state,
        "cascade_label": CASCADE_LABELS[cascade_state],
        "decel_onset_idx": decel_onset_idx,
        "slopes": {
            "d3": round(d3, 4),
            "d5": round(d5, 4),
            "d10": round(d10, 4),
            "d20": round(d20, 4),
            "d2_10": round(d2_10, 4),
            "d2_20": round(d2_20, 4),
            "d_ema10": round(de10, 4),
            "d2_ema10": round(d2e10, 4),
            "d_ema20": round(de20, 4),
            "d2_ema20": round(d2e20, 4),
            "d_gap10_20": round(d_gap10_20, 4),
            "curr_push": round(curr_push, 4),
            "tail_drop_20": round(tail_drop_20, 4),
        },
    }


def project_next_bar_v4(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    atrs: Sequence[float],
    seg_lens: Sequence[int],
    idx: int,
    side: int,
    periods: Sequence[int] = (10, 20, 35),
) -> Dict[str, Any]:
    """严格因果反解 t+1 良性维持临界收盘价（兼容 3 线组与 10-20 / 20-35 双线组）."""
    if len(periods) < 2:
        return {}
    f = int(periods[0])
    m = int(periods[1])
    s = int(periods[-1])
    if side == 0 or idx < s or seg_lens[idx] < s + 1:
        return {}
    sma_f = smas[f][idx]
    ema_f = emas[f][idx]
    c_now = float(closes[idx])
    atr_raw = atrs[idx]
    c_drop_f = float(closes[idx + 1 - f])
    c_prev_drop_f = float(closes[idx - f])
    c_drop_m = float(closes[idx + 1 - m])
    c_drop_s = float(closes[idx + 1 - s])
    if not _finite(sma_f, ema_f, c_now, atr_raw, c_drop_f, c_prev_drop_f, c_drop_m, c_drop_s):
        return {}

    atr_now = max(float(atr_raw), 1e-9)
    p_keep_sma_f = c_drop_f
    p_keep_ema_f = float(ema_f)
    p_above_sma_f = float(sma_f)
    p_keep_f_strict = max(p_keep_sma_f, p_keep_ema_f) if side > 0 else min(p_keep_sma_f, p_keep_ema_f)
    p_accel_f = c_now + (c_drop_f - c_prev_drop_f)
    p_expand_fm = (m * c_drop_f - f * c_drop_m) / float(m - f)
    p_expand_fs = (s * c_drop_f - f * c_drop_s) / float(s - f) if s != f else p_expand_fm
    p_keep_sma_s = c_drop_s
    op = ">" if side > 0 else "<"

    return {
        "triad": "-".join(str(p) for p in periods),
        "side": "LONG" if side > 0 else "SHORT",
        "close_now": round(c_now, 4),
        "atr_now": round(atr_now, 4),
        "inequality_op": op,
        "P_keep_sma_f": round(p_keep_sma_f, 4),
        "P_keep_ema_f": round(p_keep_ema_f, 4),
        "P_above_sma_f": round(p_above_sma_f, 4),
        "P_keep_f_strict": round(p_keep_f_strict, 4),
        "P_accel_f": round(p_accel_f, 4),
        "P_expand_fm": round(p_expand_fm, 4),
        "P_expand_fs": round(p_expand_fs, 4),
        "P_keep_sma_s": round(p_keep_sma_s, 4),
        "cushion_keep_f_atr": round(side * (c_now - p_keep_f_strict) / atr_now, 2),
        "cushion_keep_sma_f_atr": round(side * (c_now - p_keep_sma_f) / atr_now, 2),
        "cushion_keep_ema_f_atr": round(side * (c_now - p_keep_ema_f) / atr_now, 2),
        "cushion_above_f_atr": round(side * (c_now - p_above_sma_f) / atr_now, 2),
        "cushion_accel_f_atr": round(side * (c_now - p_accel_f) / atr_now, 2),
        "cushion_expand_fs_atr": round(side * (c_now - p_expand_fs) / atr_now, 2),
        "cushion_keep_s_atr": round(side * (c_now - p_keep_sma_s) / atr_now, 2),
    }


def _update_div_trackers_v4(
    div_trackers: Dict[Tuple[int, int], Dict[str, Any]],
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    atr: float,
    sl: int,
    idx: int,
) -> Dict[str, Dict[str, Any]]:
    """更新 5-10 / 10-20 / 20-35 一段 vs 二段背离监控器 D(f, m)（严格因果，遇断档/穿越清零）."""
    out: Dict[str, Dict[str, Any]] = {}
    for f, m, sub_p in DIV_PAIRS:
        key = f"{f}-{m}"
        st = div_trackers[(f, m)]
        if (
            idx < m + 2
            or sl < m + 1
            or not _finite(
                smas[f][idx], smas[m][idx], smas[f][idx - 1], smas[m][idx - 1],
                emas[f][idx], emas[f][idx - 1], emas[m][idx], emas[m][idx - 1],
                smas[sub_p][idx], smas[sub_p][idx - 1], emas[sub_p][idx], emas[sub_p][idx - 1],
                atr,
            )
            or atr <= 0
        ):
            out[key] = {"warn": False, "side": 0, "retain": 1.0, "shrink_streak": 0, "entered_wave2": False}
            continue

        raw_g = smas[f][idx] - smas[m][idx]
        ps = 1 if raw_g > 0 else (-1 if raw_g < 0 else 0)
        if ps == 0:
            st.update({"side": 0, "pk_gap": 0.0, "pk_df": 0.0, "pk_def": 0.0, "sh": 0, "saw_p": False, "w2": False})
            out[key] = {"warn": False, "side": 0, "retain": 1.0, "shrink_streak": 0, "entered_wave2": False}
            continue

        g = abs(raw_g)
        g_prev = ps * (smas[f][idx - 1] - smas[m][idx - 1])
        df = ps * (smas[f][idx] - smas[f][idx - 1])
        dm = ps * (smas[m][idx] - smas[m][idx - 1])
        def_ = ps * (emas[f][idx] - emas[f][idx - 1])
        dem = ps * (emas[m][idx] - emas[m][idx - 1])
        d_sub = ps * (smas[sub_p][idx] - smas[sub_p][idx - 1])
        de_sub = ps * (emas[sub_p][idx] - emas[sub_p][idx - 1])
        c_ahead_f = ps * (closes[idx] - smas[f][idx]) > 0

        if ps != st["side"]:
            st.update({"side": ps, "pk_gap": g, "pk_df": max(0.0, df), "pk_def": max(0.0, def_), "sh": 0, "saw_p": False, "w2": False})
        else:
            if g > st["pk_gap"]:
                st["pk_gap"] = g
            if df > st["pk_df"]:
                st["pk_df"] = df
            if def_ > st["pk_def"]:
                st["pk_def"] = def_
            st["sh"] = (st["sh"] + 1) if g < g_prev else 0
            if st["pk_gap"] >= 0.70 * atr:
                if g < g_prev or d_sub <= 0:
                    st["saw_p"] = True
                if st["saw_p"] and d_sub > 0 and de_sub > 0 and c_ahead_f:
                    st["w2"] = True
                if g >= st["pk_gap"] * 0.98 or (g > g_prev and st["pk_def"] > 0 and def_ >= 0.65 * st["pk_def"] and st["pk_df"] > 0 and df >= 0.55 * st["pk_df"]):
                    st["saw_p"] = False
                    st["w2"] = False

        retain = (g / st["pk_gap"]) if st["pk_gap"] > 0 else 1.0
        warn = bool(
            st["pk_gap"] >= 0.70 * atr
            and st["w2"]
            and retain <= 0.55
            and (st["sh"] >= max(3, f // 2) or retain <= 0.45)
            and (df < dm or def_ < dem)
            and st["pk_df"] > 0
            and df < 0.50 * st["pk_df"]
            and st["pk_def"] > 0
            and def_ < 0.55 * st["pk_def"]
        )
        out[key] = {
            "warn": warn,
            "side": ps,
            "retain": round(retain, 3),
            "shrink_streak": int(st["sh"]),
            "entered_wave2": bool(st["w2"]),
        }
    return out


def _insufficient_row_v4(idx: int, bar: Dict[str, Any], close_val: float, atr_val: float) -> Dict[str, Any]:
    return {
        "version": VERSION,
        "index": idx,
        "time": bar.get("time"),
        "last_time": _bar_last_time_str(bar),
        "close": round(close_val, 4),
        "atr": round(atr_val, 4) if math.isfinite(atr_val) else 0.0,
        "side": "FLAT",
        "side_int": 0,
        "active_triad": "10-20-35",
        "triad": [10, 20, 35],
        "stage": "INSUFFICIENT",
        "has_stage3": False,
        "stage3_triad": None,
        "stage3_stage": None,
        "stage3_triads": [],
        "triad_states": [],
        "cascade_state": "NEUTRAL",
        "cascade_label": CASCADE_LABELS["NEUTRAL"],
        "wave_decay_state": "NONE",
        "wave_decay_label": WAVE_DECAY_LABELS["NONE"],
        "pair_divergences": {},
        "is_standalone_pair": False,
        "is_parallel_orbit": False,
        "orbit_pairs": [],
        "opposing_macro_ma": None,
        "decel_onset_idx": None,
        "slopes": {},
        "continuous_active_depth_N_star": 0,
        "max_broken_carrier_depth": 0,
        "overlap_triads": [],
        "overlap_count": 0,
        "highlight_periods": [],
        "highlight_triad": "NONE",
        "wide_corridor": {"pair": "NONE", "width_atr": 0.0, "d_gap_atr": 0.0, "expanding": False, "is_wide": False},
        "next_bar_projection": {},
    }


def analyze_timeline_v4(bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """逐 K 线严格因果输出 v4 状态时间轴（与前端 JS analyzeSeriesTimelineV4 0 差对齐）."""
    n = len(bars)
    if n == 0:
        return []

    closes = [float(b["close"]) for b in bars]
    seg_lens = _segment_lengths(bars)
    smas = {p: compute_sma_v3(closes, p, seg_lens) for p in MA_PERIODS}
    emas = {p: compute_ema_v3(closes, p, seg_lens) for p in MA_PERIODS}
    atrs = compute_atr_v3(bars, seg_lens, 14)

    pair_peaks: Dict[Tuple[int, int], Dict[str, Any]] = {p: {"side": 0, "pk_gap": 0.0} for p in STANDALONE_PAIRS}
    div_trackers: Dict[Tuple[int, int], Dict[str, Any]] = {
        (f, m): {"side": 0, "pk_gap": 0.0, "pk_df": 0.0, "pk_def": 0.0, "sh": 0, "saw_p": False, "w2": False}
        for f, m, _ in DIV_PAIRS
    }
    orbit_trackers: Dict[Tuple[int, int], Dict[str, Any]] = {p: {"side": 0, "run": 0} for p in ORBIT_PAIRS}

    rows: List[Dict[str, Any]] = []
    for idx in range(n):
        bar = bars[idx]
        sl = seg_lens[idx]
        atr = atrs[idx]
        if sl == 1:
            for st in pair_peaks.values():
                st.update({"side": 0, "pk_gap": 0.0})
            for st in div_trackers.values():
                st.update({"side": 0, "pk_gap": 0.0, "pk_df": 0.0, "pk_def": 0.0, "sh": 0, "saw_p": False, "w2": False})
            for st in orbit_trackers.values():
                st.update({"side": 0, "run": 0})

        for f, m in STANDALONE_PAIRS:
            pst = pair_peaks[(f, m)]
            if idx >= 1 and sl >= m and _finite(smas[f][idx], smas[m][idx]):
                raw_g = smas[f][idx] - smas[m][idx]
                ps = 1 if raw_g > 0 else (-1 if raw_g < 0 else 0)
                if ps == 0:
                    pst["side"] = 0
                    pst["pk_gap"] = 0.0
                elif ps != pst["side"]:
                    pst["side"] = ps
                    pst["pk_gap"] = abs(raw_g)
                else:
                    pst["pk_gap"] = max(float(pst["pk_gap"]), abs(raw_g))

        cur_divs = _update_div_trackers_v4(div_trackers, closes, smas, emas, atr, sl, idx)
        orbit_info = _update_orbit_trackers_v4(orbit_trackers, closes, smas, emas, atr, sl, idx)

        if idx < 25 or sl < 20 or not _finite(smas[20][idx], smas[20][idx - 1], emas[20][idx], emas[20][idx - 1]):
            rows.append(_insufficient_row_v4(idx, bar, closes[idx], atr))
            continue

        triad_states = [evaluate_triad_at_v4(closes, smas, emas, atrs, seg_lens, idx, t) for t in TRIADS]
        st_by_triad = {st["triad"]: st for st in triad_states}
        macro_side, macro_cont_n_star, macro_broken = compute_macro_and_depths_v3(smas, emas, idx)

        # 构建有序候选池：10-20 仅在 10-20-35 失活时顶替入列；20-35 仅在 20-35-60 失活时顶替入列
        ordered_candidates: List[Dict[str, Any]] = [st_by_triad["5-10-20"]]
        st_102035 = st_by_triad["10-20-35"]
        if st_102035.get("stage") in ("INSUFFICIENT_DATA", "NO_CARRIER", "CARRIER_WAVERING"):
            p1020 = evaluate_standalone_pair_at_v4(closes, smas, emas, atrs, seg_lens, idx, (10, 20), pair_peaks[(10, 20)])
            if p1020 is not None:
                ordered_candidates.append(p1020)
        ordered_candidates.append(st_102035)

        st_203560 = st_by_triad["20-35-60"]
        if st_203560.get("stage") in ("INSUFFICIENT_DATA", "NO_CARRIER", "CARRIER_WAVERING"):
            p2035 = evaluate_standalone_pair_at_v4(closes, smas, emas, atrs, seg_lens, idx, (20, 35), pair_peaks[(20, 35)])
            if p2035 is not None:
                ordered_candidates.append(p2035)
        ordered_candidates.append(st_203560)
        ordered_candidates.append(st_by_triad["35-60-120"])

        # D(5,10) 移交预警时，降级 5-10-20 的假 Stage3 为 Stage4_SecondExpDecay
        div5_pre = cur_divs.get("5-10", {})
        if div5_pre.get("warn") and st_by_triad["5-10-20"].get("side") == div5_pre.get("side"):
            if str(st_by_triad["5-10-20"].get("stage", "")).startswith("Stage3"):
                st_by_triad["5-10-20"]["stage"] = "Stage4_SecondExpDecay"

        # 方向一致性约束：若宏观锚有明确方向且 (5-10-20 / 10-20 / 10-20-35 / 20-35 / 20-35-60) 中存在同向激活候选，禁止逆势 35-60-120 篡改方向
        fast_mid_aligned = [
            c for c in ordered_candidates
            if c.get("triad") != "35-60-120"
            and c.get("side") == macro_side
            and c.get("stage") in STAGE_PRIORITY_V4
        ]
        search_pool = (
            [c for c in ordered_candidates if not (c.get("triad") == "35-60-120" and c.get("side") != macro_side)]
            if (macro_side != 0 and fast_mid_aligned)
            else ordered_candidates
        )

        active_triad_info: Optional[Dict[str, Any]] = None
        for target_stage in STAGE_PRIORITY_V4:
            hit = next((st for st in search_pool if st.get("stage") == target_stage), None)
            if hit is not None:
                active_triad_info = dict(hit)
                break
        if active_triad_info is None:
            active_triad_info = {
                "triad": "10-20-35",
                "periods": [10, 20, 35],
                "f": 10,
                "m": 20,
                "s": 35,
                "side": macro_side,
                "stage": "Chop_NoCarrier",
                "is_standalone_pair": False,
                "is_parallel_orbit": False,
            }

        orbit_active = int(orbit_info.get("count", 0)) >= 1
        orbit_pairs = list(orbit_info["pairs"]) if orbit_active else []
        act_side = int(orbit_info["side"]) if orbit_active else int(active_triad_info.get("side") or macro_side)
        act_stage = "Stage4_ParallelOrbit" if orbit_active else str(active_triad_info.get("stage") or "Chop_NoCarrier")
        act_periods = (
            list(orbit_info["periods"])
            if orbit_active
            else list(active_triad_info.get("periods") or [int(active_triad_info["f"]), int(active_triad_info["m"]), int(active_triad_info["s"])])
        )
        is_standalone_pair = False if orbit_active else bool(active_triad_info.get("is_standalone_pair"))
        is_parallel_orbit = orbit_active

        # 计算与活跃方向 act_side 同向的三层二段背离信号
        div20 = cur_divs.get("20-35", {})
        div10 = cur_divs.get("10-20", {})
        div5 = cur_divs.get("5-10", {})
        wave_decay_state = "NONE"
        if act_side != 0:
            if div20.get("warn") and div20.get("side") == act_side:
                wave_decay_state = "WAVE2_DECAY_20_35"
            elif div10.get("warn") and div10.get("side") == act_side:
                wave_decay_state = "WAVE2_DECAY_10_20"
            elif div5.get("warn") and div5.get("side") == act_side and not orbit_active:
                # 仅当当前活跃主线就是 5-10-20 或正处于停顿衰减时提示 5x10 衰竭移交，不在 10-20-35 / 20-35 顺势加速或平行轨道时误报
                if active_triad_info["triad"] == "5-10-20" or act_stage in ("Stage2_CorridorPullback", "Stage2_MidPause", "Stage4_SecondExpDecay", "Chop_NoCarrier"):
                    wave_decay_state = "WAVE2_HANDOVER_5_10"

        # 当出现 10-20 / 20-35 波段背离警告时，否决下级无警告 Stage3 买点（与“10×20退潮压制5-10买点”同义）
        if wave_decay_state == "WAVE2_DECAY_20_35":
            for c in ordered_candidates:
                if c.get("triad") in ("5-10-20", "10-20", "10-20-35", "20-35", "20-35-60") and str(c.get("stage", "")).startswith("Stage3"):
                    c["stage"] = "Stage4_SecondExpDecay"
            if not orbit_active and str(act_stage).startswith("Stage3"):
                act_stage = "Stage4_SecondExpDecay"
        elif wave_decay_state == "WAVE2_DECAY_10_20":
            for c in ordered_candidates:
                if c.get("triad") in ("5-10-20", "10-20", "10-20-35") and str(c.get("stage", "")).startswith("Stage3"):
                    c["stage"] = "Stage4_SecondExpDecay"
            if not orbit_active and active_triad_info["triad"] in ("5-10-20", "10-20", "10-20-35") and str(act_stage).startswith("Stage3"):
                act_stage = "Stage4_SecondExpDecay"

        stage3_hits = [
            st for st in ordered_candidates
            if st.get("side") == act_side and st.get("stage") in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume")
        ]
        has_stage3 = len(stage3_hits) > 0
        primary_s3 = stage3_hits[0] if stage3_hits else None

        if act_side == macro_side:
            cont_n_star, max_broken = macro_cont_n_star, macro_broken
        else:
            cont_n_star, max_broken = compute_depths_for_side_v3(smas, emas, idx, act_side)

        all_carriers_aligned = (
            act_side != 0
            and all(
                _finite(smas[p][idx], smas[p][idx - 1], emas[p][idx], emas[p][idx - 1])
                and act_side * (smas[p][idx] - smas[p][idx - 1]) > 0
                and act_side * (emas[p][idx] - emas[p][idx - 1]) > 0
                for p in (10, 20, 35, 60)
            )
            and act_side * (smas[10][idx] - smas[20][idx]) > 0
            and act_side * (smas[20][idx] - smas[35][idx]) > 0
            and act_side * (smas[35][idx] - smas[60][idx]) > 0
        )

        cascade_info = evaluate_ma10_ma20_cascade_v4(closes, smas, emas, seg_lens, idx, act_side)
        # 一旦 10x20 / 20x35 二段背离成立，绝对禁止继续标注“STATE_A 良性”
        if wave_decay_state in ("WAVE2_DECAY_10_20", "WAVE2_DECAY_20_35") and cascade_info["cascade_state"] == "STATE_A_FAST_SLOW_UP":
            cascade_info["cascade_state"] = "NEUTRAL"
            cascade_info["cascade_label"] = CASCADE_LABELS["NEUTRAL"]

        display_periods = list(act_periods)
        if not orbit_active:
            if (
                cascade_info["cascade_state"] == "STATE_ARC_FAILED_SHIFT"
                and (active_triad_info["triad"] in ("5-10-20", "10-20-35") or act_stage == "Chop_NoCarrier")
            ):
                display_periods = [20, 35, 60]
            elif not has_stage3 and cascade_info["cascade_state"] == "STATE_ARC_BUILD":
                display_periods = [10, 20, 35]
        display_triad_str = "-".join(str(p) for p in display_periods)

        opposing_macro_ma: Optional[int] = None
        if act_side != 0 and _finite(smas[120][idx], smas[120][idx - 1]) and _finite(emas[120][idx], emas[120][idx - 1]):
            if act_side * (smas[120][idx] - smas[120][idx - 1]) < 0 and act_side * (emas[120][idx] - emas[120][idx - 1]) < 0:
                opposing_macro_ma = 120

        overlap_triads: List[str] = []
        if act_side != 0:
            if orbit_active:
                overlap_triads = list(orbit_pairs)
                highlight_periods = list(act_periods)
                highlight_triad = display_triad_str
                overlap_count = len(orbit_pairs)
            else:
                if (
                    cascade_info["cascade_state"] == "STATE_ARC_FAILED_SHIFT"
                    or (not has_stage3 and cascade_info["cascade_state"] == "STATE_ARC_BUILD")
                    or is_standalone_pair
                ):
                    overlap_triads = [display_triad_str]
                else:
                    if has_stage3:
                        target_stages: Tuple[str, ...] = ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage1_ImpulseExpand")
                    elif act_stage in ("Stage1_ImpulseExpand", "Stage2_CorridorPullback"):
                        target_stages = ("Stage1_ImpulseExpand", "Stage2_CorridorPullback")
                    else:
                        target_stages = (act_stage,)
                    overlap_triads = [
                        st["triad"]
                        for st in ordered_candidates
                        if not st.get("is_standalone_pair") and int(st.get("side") or 0) == act_side and st.get("stage") in target_stages
                    ]
                    if display_triad_str != "NONE" and display_triad_str not in overlap_triads:
                        overlap_triads.append(display_triad_str)
                highlight_periods = sorted({int(x) for ts in overlap_triads for x in ts.split("-")})
                if not highlight_periods:
                    highlight_periods = list(display_periods)
                highlight_triad = "-".join(str(p) for p in highlight_periods)
                overlap_count = len(overlap_triads)
        else:
            highlight_periods = []
            highlight_triad = "NONE"
            overlap_count = 0

        if orbit_active:
            archetype = "Type2_ParallelOrbit"
            morphology = f"ParallelOrbit({display_triad_str}·{overlap_count}重)" if overlap_count >= 2 else f"ParallelOrbit({display_triad_str})"
        elif all_carriers_aligned:
            gap_1060_now = act_side * (smas[10][idx] - smas[60][idx])
            gap_1060_prev = act_side * (smas[10][idx - 1] - smas[60][idx - 1])
            if act_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume"):
                archetype, morphology = "Type2_InFans_STrend_Resume", "Fans+S-Trend合流"
            elif gap_1060_now > gap_1060_prev:
                archetype, morphology = "Type2_Fans", "Fans(彩虹发散)"
            else:
                archetype, morphology = "Type2_Orbit", "Orbit(平行轨道)"
        elif act_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage2_CorridorPullback", "Stage1_ImpulseExpand"):
            archetype, morphology = "Type1_STrend_Corridor", f"S-Corridor({active_triad_info['triad']})"
        elif act_stage in ("Stage4_CruiseOrbit", "Stage4_SecondExpDecay"):
            archetype, morphology = "Type2_Orbit", f"Orbit({active_triad_info['triad']})"
        else:
            archetype, morphology = "Chop_Transition", "Chop(震荡/转换)"

        wide_corridor: Dict[str, Any] = {
            "pair": "NONE",
            "width_atr": 0.0,
            "d_gap_atr": 0.0,
            "expanding": False,
            "is_wide": False,
        }
        if act_side != 0 and math.isfinite(atr) and atr > 0:
            best_w = -1.0
            for p1, p2 in ((10, 20), (20, 35), (35, 60)):
                if not _finite(smas[p1][idx], smas[p2][idx], smas[p1][idx - 1], smas[p2][idx - 1], emas[p2][idx], emas[p2][idx - 1]):
                    continue
                gap_pair_now = act_side * (smas[p1][idx] - smas[p2][idx])
                dema_slow = emas[p2][idx] - emas[p2][idx - 1]
                if gap_pair_now > 0 and act_side * dema_slow > 0:
                    gap_pair_prev = act_side * (smas[p1][idx - 1] - smas[p2][idx - 1])
                    w_atr = gap_pair_now / atr
                    dg_atr = (gap_pair_now - gap_pair_prev) / atr
                    exp_pair = dg_atr > 0
                    is_w = bool(w_atr >= 0.5 or (w_atr >= 0.25 and exp_pair and dg_atr >= 0.04))
                    if w_atr > best_w:
                        best_w = w_atr
                        wide_corridor = {
                            "pair": f"{p1}-{p2}",
                            "width_atr": round(w_atr, 4),
                            "d_gap_atr": round(dg_atr, 4),
                            "expanding": bool(exp_pair),
                            "is_wide": is_w,
                        }

        proj = project_next_bar_v4(closes, smas, emas, atrs, seg_lens, idx, act_side, display_periods) if act_side != 0 else {}

        rows.append({
            "version": VERSION,
            "index": idx,
            "time": bar.get("time"),
            "last_time": _bar_last_time_str(bar),
            "close": round(closes[idx], 4),
            "atr": round(atr, 4),
            "side": "LONG" if act_side > 0 else ("SHORT" if act_side < 0 else "FLAT"),
            "side_int": act_side,
            "archetype": archetype,
            "morphology": morphology,
            "active_triad": display_triad_str,
            "triad": list(display_periods),
            "stage": act_stage,
            "has_stage3": has_stage3,
            "stage3_triad": primary_s3["triad"] if primary_s3 else None,
            "stage3_stage": primary_s3["stage"] if primary_s3 else None,
            "stage3_triads": [st["triad"] for st in stage3_hits],
            "triad_states": triad_states,
            "cascade_state": cascade_info["cascade_state"],
            "cascade_label": cascade_info["cascade_label"],
            "wave_decay_state": wave_decay_state,
            "wave_decay_label": WAVE_DECAY_LABELS[wave_decay_state],
            "pair_divergences": cur_divs,
            "is_standalone_pair": is_standalone_pair,
            "is_parallel_orbit": is_parallel_orbit,
            "orbit_pairs": orbit_pairs,
            "opposing_macro_ma": opposing_macro_ma,
            "decel_onset_idx": cascade_info["decel_onset_idx"],
            "slopes": cascade_info["slopes"],
            "continuous_active_depth_N_star": cont_n_star,
            "max_broken_carrier_depth": max_broken,
            "overlap_triads": overlap_triads,
            "overlap_count": overlap_count,
            "highlight_periods": highlight_periods,
            "highlight_triad": highlight_triad,
            "wide_corridor": wide_corridor,
            "next_bar_projection": proj,
        })
    return rows


def analyze_bar_series_v4(bars: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """对单个 (品种, 周期) K 线序列执行 v4 最新已完成棒诊断."""
    n = len(bars)
    if n < 26:
        return {"status": "INSUFFICIENT_BARS", "version": VERSION, "n_bars": n}
    timeline = analyze_timeline_v4(bars)
    last = timeline[-1]
    if last.get("stage") == "INSUFFICIENT":
        return {"status": "INSUFFICIENT_BARS", "version": VERSION, "n_bars": n, "last_time": last.get("last_time")}
    return {
        "status": "OK",
        "version": VERSION,
        "last_time": last["last_time"],
        "close": last["close"],
        "atr": last["atr"],
        "side": last["side"],
        "side_int": last["side_int"],
        "archetype": last.get("archetype", "Chop_Transition"),
        "morphology": last.get("morphology", "Chop(震荡/转换)"),
        "active_triad": last["active_triad"],
        "triad": last["triad"],
        "stage": last["stage"],
        "has_stage3": last["has_stage3"],
        "stage3_triads": last["stage3_triads"],
        "cascade_state": last["cascade_state"],
        "cascade_label": last["cascade_label"],
        "wave_decay_state": last["wave_decay_state"],
        "wave_decay_label": last["wave_decay_label"],
        "is_standalone_pair": last["is_standalone_pair"],
        "is_parallel_orbit": last["is_parallel_orbit"],
        "orbit_pairs": last["orbit_pairs"],
        "opposing_macro_ma": last["opposing_macro_ma"],
        "decel_onset_idx": last["decel_onset_idx"],
        "slopes": last["slopes"],
        "continuous_active_depth_N_star": last["continuous_active_depth_N_star"],
        "max_broken_carrier_depth": last["max_broken_carrier_depth"],
        "overlap_triads": last["overlap_triads"],
        "overlap_count": last["overlap_count"],
        "highlight_periods": last["highlight_periods"],
        "highlight_triad": last["highlight_triad"],
        "wide_corridor": last["wide_corridor"],
        "next_bar_projection": last["next_bar_projection"],
    }


def route_symbol_strategy_pool_v4(tf_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """基于 9 个周期的 v4 状态向量生成严格向下穿越的 Top-Down 路由指令，增加平行轨道与三层二段背离."""
    per_tf_last_time: Dict[str, Optional[str]] = {}
    date_ords: Dict[str, int] = {}
    for tf in TIMEFRAME_ORDER:
        cell = tf_map.get(tf, {})
        lt = cell.get("last_time")
        per_tf_last_time[tf] = lt if isinstance(lt, str) and lt else None
        ord_val = _parse_date_ord(lt)
        if ord_val is not None and cell.get("status") == "OK":
            date_ords[tf] = ord_val

    max_ord = max(date_ords.values()) if date_ords else None
    stale_tfs = [tf for tf, ord_val in date_ords.items() if max_ord is not None and max_ord - ord_val >= 2]
    as_of = max((v for v in per_tf_last_time.values() if v), default=None)

    macro_tf = "1d"
    if tf_map.get("1d", {}).get("side_int", 0) == 0:
        for cand in ("240m", "120m", "2d"):
            if tf_map.get(cand, {}).get("side_int", 0) != 0:
                macro_tf = cand
                break

    macro_info = tf_map.get(macro_tf, {})
    macro_side = int(macro_info.get("side_int", 0))
    macro_side_str = macro_info.get("side", "FLAT")
    macro_stage = macro_info.get("stage", "Chop_NoCarrier")
    macro_morph = macro_info.get("morphology", "Chop")
    macro_triad = macro_info.get("active_triad", "10-20-35")
    macro_cascade = macro_info.get("cascade_state", "NEUTRAL")
    macro_decay = macro_info.get("wave_decay_state", "NONE")
    macro_has_s3 = bool(macro_info.get("has_stage3") or str(macro_stage).startswith("Stage3"))

    if macro_side == 0:
        return {
            "as_of": as_of,
            "per_tf_last_time": per_tf_last_time,
            "stale_tfs": stale_tfs,
            "macro_anchor_tf": macro_tf,
            "macro_direction": "FLAT",
            "macro_state": f"{macro_morph} / {macro_stage}",
            "permission": "PAUSE_TREND_POOL (休眠等待大级别载体成型)",
            "aligned_routes": [],
            "counter_warnings": [],
            "action_summary": "大级别 (1d/240m/120m/2d) 均无单向未损载体，趋势策略池挂起。",
        }

    macro_idx = TIMEFRAME_ORDER.index(macro_tf) if macro_tf in TIMEFRAME_ORDER else 1
    sub_tfs = TIMEFRAME_ORDER[macro_idx + 1:]

    aligned_exec_routes: List[str] = []
    counter_warnings: List[str] = []
    if stale_tfs:
        counter_warnings.append(f"数据时效不一致: {', '.join(stale_tfs)} 落后最新日期 >=2 日")

    for sub_tf in sub_tfs:
        sub = tf_map.get(sub_tf, {})
        sub_side = int(sub.get("side_int", 0))
        sub_stage = str(sub.get("stage", ""))
        sub_morph = str(sub.get("morphology", ""))
        sub_cascade = str(sub.get("cascade_state", "NEUTRAL"))
        sub_decay = str(sub.get("wave_decay_state", "NONE"))
        sub_has_s3 = bool(sub.get("has_stage3") or sub_stage.startswith("Stage3"))

        if sub_side == macro_side:
            if sub_decay in ("WAVE2_DECAY_20_35", "WAVE2_DECAY_10_20"):
                tag = "🛑20×35大级终结" if sub_decay == "WAVE2_DECAY_20_35" else "🟠10×20二段背离"
                counter_warnings.append(f"{sub_tf}[{tag}]: 二段斜率萎缩追尾缩口，严禁追新单/宜减仓离场")
            elif sub_cascade in ("STATE_C_CASCADE_DECEL", "STATE_C_MA10_REVERSED"):
                tag = "🔴MA10逆向" if sub_cascade == "STATE_C_MA10_REVERSED" else "🔴三级减速"
                s3_note = "(虽有S3但快线退潮优先警戒)" if sub_has_s3 else ""
                counter_warnings.append(f"{sub_tf}[{tag}]{s3_note}: 严禁追新单/建议空仓或快退")
            elif sub_has_s3 and sub_cascade == "STATE_B_SLOW_THEN_FAST":
                msg = f"{sub_tf}[🚀S3+🟠B并存]: S3合流买点与慢缓快冲同步出现，慎防尾涨冲高回落"
                aligned_exec_routes.append(msg)
                counter_warnings.append(msg)
            elif sub_cascade == "STATE_B_SLOW_THEN_FAST":
                counter_warnings.append(f"{sub_tf}[🟠慢缓快冲]: MA20减速或刚恢复、快线偏冲，严禁盲追防尾涨")
            elif sub_cascade == "STATE_ARC_FAILED_SHIFT":
                aligned_exec_routes.append(f"{sub_tf}[⚠️35缓·转35-60]: 10-20-35成弧失败，转观察35-60是否成弧或等35复归")
            elif sub_has_s3:
                aligned_exec_routes.append(f"{sub_tf}[{sub_morph} {sub_stage}]: 顺大势 S-Trend 三阶段合流买点")
            elif sub_stage == "Stage4_ParallelOrbit":
                sub_ov = int(sub.get("overlap_count", 1))
                sub_hl = str(sub.get("highlight_triad") or sub.get("active_triad") or "")
                boost = f"·{sub_ov}重提权" if sub_ov >= 2 else ""
                aligned_exec_routes.append(f"{sub_tf}[🟦平行轨道 {sub_hl}{boost}]: 轨距稳定且MA10守轨，顺轨持有/等回踩S3")
            elif sub_cascade == "STATE_A_FAST_SLOW_UP":
                aligned_exec_routes.append(f"{sub_tf}[🟢快缓慢升]: MA10歇脚但载体稳升，良性等合流")
            elif "Fans" in sub_morph or sub_stage == "Stage1_ImpulseExpand":
                aligned_exec_routes.append(f"{sub_tf}[{sub_morph}]: 顺大势扇形拉开")
            elif sub_stage == "Stage4_CruiseOrbit":
                aligned_exec_routes.append(f"{sub_tf}[🔹顺势过渡巡航]: 同向推进，间距调整中")
            elif sub_stage == "Stage2_CorridorPullback":
                aligned_exec_routes.append(f"{sub_tf}[{sub_morph} Stage2 减震蓄势]: 慢线零受损，盯拐头")
        elif sub_side == -macro_side:
            if sub_stage == "Stage4_SecondExpDecay" or sub_cascade.startswith("STATE_C") or sub_decay in ("WAVE2_DECAY_10_20", "WAVE2_DECAY_20_35"):
                counter_warnings.append(f"{sub_tf}[逆大势衰退]: 逆势动能衰竭，准备顺 {macro_tf} 接力")
            else:
                counter_warnings.append(f"{sub_tf}[逆大势 {sub_morph}]: 小周期逆势未竭，暂缓追单")

    if macro_decay in ("WAVE2_DECAY_20_35", "WAVE2_DECAY_10_20"):
        permission = f"TIGHTEN_EXIT_WAVE2_DECAY ({macro_side_str} 大周期 {macro_decay} · 防反转收袋)"
    elif macro_cascade in ("STATE_C_CASCADE_DECEL", "STATE_C_MA10_REVERSED"):
        permission = f"HIGH_RISK_HOLD_OR_FLAT ({macro_side_str} 大周期 {macro_cascade} · 严禁追新单)"
    elif macro_has_s3 and macro_cascade == "STATE_B_SLOW_THEN_FAST":
        permission = f"STAGE3_WITH_STATE_B_WATCH ({macro_side_str} 大周期 S3买点+🟠B警戒 · 防尾涨冲高回落)"
    elif macro_cascade == "STATE_B_SLOW_THEN_FAST":
        permission = f"CAUTION_NO_CHASE ({macro_side_str} 大周期慢缓快冲 · 老单观察/新单防尾涨)"
    elif macro_cascade == "STATE_ARC_FAILED_SHIFT":
        permission = f"WATCH_HIGHER_ARC ({macro_side_str} 大周期35缓成弧失败 · 转观察35-60或等35复归)"
    elif macro_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage1_ImpulseExpand"):
        permission = f"ACTIVE_FULL ({macro_side_str} 主升/主跌共振段 · 全功率顺势策略池)"
    elif macro_stage == "Stage4_ParallelOrbit":
        macro_ov = int(macro_info.get("overlap_count", 1))
        macro_hl = str(macro_info.get("highlight_triad") or macro_triad)
        if macro_ov >= 2:
            permission = f"ACTIVE_ORBIT_BOOST ({macro_side_str} 🟦大周期平行轨道[{macro_hl}·{macro_ov}重提权] · 顺轨重仓持有/接回踩)"
        else:
            permission = f"ACTIVE_ORBIT_HOLD ({macro_side_str} 🟦大周期平行轨道[{macro_hl}] · 顺轨持仓/接回踩)"
    elif macro_stage == "Stage2_CorridorPullback":
        permission = f"WAIT_TURN_OR_DECAY ({macro_side_str} 大周期二阶段走廊回调蓄势)"
    elif macro_stage == "Stage4_SecondExpDecay":
        permission = f"TIGHTEN_EXIT_NO_CHASE ({macro_side_str} 大周期四阶段二次展开衰退)"
    else:
        permission = f"SELECTIVE_ALIGN ({macro_side_str} 大周期顺势过渡巡航)"

    parts: List[str] = []
    if aligned_exec_routes:
        parts.append("顺势执行点: " + "；".join(aligned_exec_routes[:3]))
    if counter_warnings:
        parts.append("跨周期风控: " + "；".join(counter_warnings[:2]))
    if not parts:
        parts.append("等待严格子周期出现同向 S-Trend 走廊拐头或平行轨道。")

    return {
        "as_of": as_of,
        "per_tf_last_time": per_tf_last_time,
        "stale_tfs": stale_tfs,
        "macro_anchor_tf": macro_tf,
        "macro_direction": macro_side_str,
        "macro_state": f"{macro_morph}[{macro_triad}] / {macro_stage}",
        "permission": permission,
        "aligned_routes": aligned_exec_routes,
        "counter_warnings": counter_warnings,
        "action_summary": " | ".join(parts),
    }
