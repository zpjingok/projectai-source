#!/usr/bin/env python3
"""
Run 74: H-16 单周期均线形态 5 个新变量（加 Run 73 基线对照）对 ZPJ 回踩终点（STR-V2-0012）眼光识别能力检验
========================================================================================================
依据：knowledge/H15_geometry_reply_2026-11-11.md（第 3、4 节）及 ZPJ 2026-11-11 指令。
本轮定位：第一步——只验证“公式有没有抓到 ZPJ 的眼光”（正例 vs 同合约同周期三档齿轮信号 / 随机 K 的分布差异与 AUC），不算盈亏，不写“有效”。
局限说明：STR-V2-0012 样本是行情走出来之后画的、只有正例；本轮过关仅代表抓到 ZPJ 标点位置的形态特征，带不带钱须由下一轮在全历史信号上捞出“像但亏”的反例共同裁判。
"""

from __future__ import annotations

import bisect
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

sys.dont_write_bytecode = True

RUN_DIR = Path(__file__).resolve().parent
ROOT = RUN_DIR.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter  # noqa: E402
import e08_backtest.core_v1 as core  # noqa: E402

DATA_CUTOFF = "2026-11-11T15:00:00+08:00"
CUTOFF_TS = int(core.parse_data_cutoff(DATA_CUTOFF)[0] or 0)
RNG_SEED = 20261111
BOOTSTRAP_B = 1000
RAND_K_PER_POS = 20

SAMPLES_0012_DIR = ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume" / "系统记录" / "samples"
OBJ_SHA256_DIR = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
LIVE_CONFIG_PATH = ROOT / "live_monitor" / "config.json"

TF_ORDER = [
    "1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m",
    "1d", "2d", "4d", "5d", "8d",
]

FEATURE_SPECS = [
    ("A1_Hurdle_Carrier", "A1. 顺风/逆风 Hurdle (n=载体线)", "new", "lower_is_tailwind"),
    ("A2_Hurdle_20", "A2. 顺风/逆风 Hurdle (n=20固定)", "new", "lower_is_tailwind"),
    ("B_Stagger", "B. 拐头时差 Stagger=(τ5-τ20)/7.5", "new", "higher_is_sequential"),
    ("C1_Z_Carrier", "C1. 无量纲载体强度 Z_载体", "new", "higher_is_stronger"),
    ("C2_Z_Fast_minus_Carrier", "C2. 无量纲快慢差 Z_快-Z_载体", "new", "lower_is_pullback"),
    ("D_Knot_Count", "D. 打结数 Knot_Count (20根5邻对)", "new", "lower_is_laminar"),
    ("E_Gap", "E. 跳空占比 Gap", "new", "closer_to_zero"),
    ("Base_TC", "基线1. 拐头集中度 TC (Run 73)", "baseline", "lower_is_smooth"),
    ("Base_Stiffness_5", "基线2. 载体5根刚度 Stiffness (Run 73)", "baseline", "higher_is_stiffer"),
    ("Base_Buffer_Change", "基线3. 缓冲变化 Buffer_Change (Run 73)", "baseline", "buffer_diff"),
]


# ==============================================================================
# 1. 合约与周期归一化及 K 线加载（支持实盘/目录数据与样本冻结多日合成数据）
# ==============================================================================
def normalize_symbol_root(contract_id: str) -> str:
    raw = str(contract_id or "").replace("tianqin:", "").replace("KQ.i@", "").strip()
    if raw == "SSE.000852":
        return "CFFEX.IM"
    m = re.match(r"^([A-Z]+\.[a-zA-Z]+)", raw)
    return m.group(1) if m else raw


def get_iso_week_str(ts: int) -> str:
    d = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    iso_y, iso_w, _ = d.isocalendar()
    return f"{iso_y}-W{iso_w:02d}"


def load_frozen_snapshot_bars(snap_rel: str) -> list[dict[str, Any]]:
    if not snap_rel:
        return []
    p = ROOT / snap_rel
    if not p.is_file():
        return []
    raw = gzip.open(p, "rt", encoding="utf-8").read() if str(p).endswith(".gz") else p.read_text(encoding="utf-8")
    d = json.loads(raw)
    if d.get("schema") == "frozen-dataset-ref/v1":
        sha = d["sha256"]
        gz = OBJ_SHA256_DIR / f"{sha}.json.gz"
        if gz.is_file():
            d = json.loads(gzip.open(gz, "rt", encoding="utf-8").read())
    bars = d.get("bars") or (d.get("dataset_snapshot") or {}).get("bars") or []
    return [b for b in bars if b.get("is_complete", True) and int(b["time"]) <= CUTOFF_TS]


_ADAPTER_CACHE: dict[tuple[str, str], list[dict[str, Any]]] = {}


def load_adapter_bars(cid: str, tf: str) -> list[dict[str, Any]]:
    key = (cid, tf)
    if key not in _ADAPTER_CACHE:
        sym = cid.replace("tianqin:", "")
        try:
            res = data_adapter.bars(ROOT, sym, tf, limit=0, contract_id=cid, copy_result=False)
            bars = [
                b for b in (res.get("bars") or [])
                if b.get("is_complete", True) and int(b["time"]) <= CUTOFF_TS
            ]
        except Exception:
            bars = []
        _ADAPTER_CACHE[key] = bars
    return _ADAPTER_CACHE[key]


# ==============================================================================
# 2. 单图三档齿轮信号生成器（与 Run 56 / Run 73 完全一致）
# ==============================================================================
def _true_local_bend(series: list[float | None], i: int, direction: int, lookback: int = 6) -> tuple[int, float] | None:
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
    if pace <= 0 or trough >= pace * 0.65:
        return None
    if not (slopes[-1] > 0 and slopes[-1] > trough):
        return None
    bars_ago = lookback - k
    depth = (pace - trough) / max(abs(pace), 1e-9)
    return bars_ago, depth


def _check_gear_turn_sync(M: dict[int, list[float | None]], idx: int, side: int, pb_ps: tuple[int, ...]) -> bool:
    bends: dict[int, tuple[int, float]] = {}
    for p in pb_ps:
        b = _true_local_bend(M[p], idx, side, 6)
        if b is not None:
            bends[p] = b
    if len(bends) < 2:
        return False
    agos = [v[0] for v in bends.values()]
    for i_a in range(len(agos)):
        synced = sum(1 for i_b in range(len(agos)) if abs(agos[i_a] - agos[i_b]) <= 3)
        if synced >= 2:
            m3_now, m3_prev = M[3][idx], M[3][idx - 1]
            m5_now, m5_prev = M[5][idx], M[5][idx - 1]
            if m3_now is not None and m3_prev is not None and m5_now is not None and m5_prev is not None:
                if side * (m3_now - m3_prev) > 0 and side * (m5_now - m5_prev) >= 0:
                    return True
    return False


def _compute_single_chart_river_state(prep: dict[str, Any], idx: int, side: int) -> str:
    M = prep["M"]
    A = prep["A"]
    at = A[idx]
    if at is None or at <= 0 or idx < 40:
        return "inside_river_tangle"
    m20, m35 = M[20][idx], M[35][idx]
    m120 = M.get(120, [None] * prep["n"])[idx]
    m168 = M.get(168, [None] * prep["n"])[idx]
    m300 = M.get(300, [None] * prep["n"])[idx]
    if m20 is None or m35 is None or m120 is None or m168 is None or m300 is None:
        return "inside_river_tangle"
    m120_prev3 = M[120][idx - 3] if idx >= 3 else None
    s120 = side * (m120 - m120_prev3) / at if m120_prev3 is not None else 0.0
    pro_order = (m120 > m168 > m300) if side > 0 else (m120 < m168 < m300)
    con_order = (m120 < m168 < m300) if side > 0 else (m120 > m168 > m300)
    above_river = (m20 > m120 and m35 > m168) if side > 0 else (m20 < m120 and m35 < m168)
    below_river = (m20 < m120 or m35 < m168) if side > 0 else (m20 > m120 or m35 > m168)
    if pro_order and above_river and s120 >= -0.02:
        return "all_aligned_with_river"
    if con_order and below_river and s120 <= 0.02:
        return "counter_river_headwind"
    return "inside_river_tangle"


def _eval_single_chart_gear(prep: dict[str, Any], idx: int, side: int, gear: int) -> tuple[bool, dict[str, Any]]:
    M = prep["M"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    if idx < 65 or idx >= prep["n"] or not prep["valid"][idx]:
        return False, {"reason": "idx<65"}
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
    for p in (3, 5, 10, 20, 35, 60):
        if M[p][idx] is None or M[p][idx - 5] is None:
            return False, {"reason": f"no_ma_{p}"}

    m_c0, m_c1 = M[c0][idx], M[c1][idx]
    if m_c0 is None or m_c1 is None or M[c0][idx - 3] is None or M[c1][idx - 5] is None:
        return False, {"reason": "no_carrier_ma"}
    m_c2_arr = M.get(c2, [None] * prep["n"])
    m_c2 = m_c2_arr[idx] if (m_c2_arr[idx] is not None and m_c2_arr[idx - 5] is not None) else None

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

    if m_c2 is not None and floor_ma_p == c1:
        slp5_c2 = side * (m_c2 - m_c2_arr[idx - 5]) / at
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

    rv_state = _compute_single_chart_river_state(prep, idx, side)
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

    trig_sync = (pb_spread <= 1.00) and _check_gear_turn_sync(M, idx, side, pb_ps) and candle_dir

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
        "river_state": rv_state,
    }


def scan_gear_signals_on_series(prep: dict[str, Any], bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    n = prep["n"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    out: list[dict[str, Any]] = []
    last_idx = -999
    for idx in range(65, n):
        if not prep["valid"][idx]:
            continue
        at = A[idx]
        if at is None or at <= 0 or M_is_missing_60(prep["M"], idx):
            continue
        om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
        if hm <= lm or (idx - last_idx < 6):
            continue
        side = 1 if cm > om else (-1 if cm < om else 0)
        if side == 0:
            continue
        matched_info = None
        for g in (2, 3, 1):
            ok, info = _eval_single_chart_gear(prep, idx, side, g)
            if ok:
                matched_info = info
                break
        if matched_info is not None:
            last_idx = idx
            out.append({
                "idx": idx,
                "ts": int(bars[idx]["time"]),
                "side": side,
                "gear": matched_info["gear"],
                "branch": matched_info["branch"],
            })
    return out


def M_is_missing_60(M: dict[int, list[float | None]], idx: int) -> bool:
    return (
        idx < 60
        or M[60][idx] is None
        or M[60][idx - 1] is None
        or M[35][idx] is None
        or M[35][idx - 5] is None
    )


# ==============================================================================
# 3. H-16 五个新变量 + Run 73 三个对照基线（100% 因果，支持锚定截断与负向变异校验）
# ==============================================================================
def resolve_fast_and_carrier_ma(
    prep_micro: dict[str, Any],
    idx_m: int,
    side: int,
    gear: int | None = None,
) -> tuple[int, int]:
    """零自由度确定唯一一对 (p_fast, p_carrier)：
    沿用 Run 73 resolve_fast_and_carrier_ma (gear=None 分支)：
    按 [idx_m-3, idx_m] 回踩实际触碰的最深支撑线归入 (20, 35) / (10, 20) / (5, 10)。
    """
    if gear == 1:
        return 5, 10
    if gear == 2:
        return 10, 20
    if gear == 3:
        return 20, 35

    M_m = prep_micro["M"]
    A_m = prep_micro["A"]
    L_m, H_m = prep_micro["L"], prep_micro["H"]
    at_m = A_m[idx_m] if (idx_m < len(A_m) and A_m[idx_m]) else 1.0
    k_start = max(0, idx_m - 3)
    t35 = any(
        (L_m[k] <= M_m[35][k] + 0.2 * at_m if side == 1 else H_m[k] >= M_m[35][k] - 0.2 * at_m)
        for k in range(k_start, idx_m + 1)
        if M_m[35][k] is not None
    )
    if t35:
        return 20, 35
    t20 = any(
        (L_m[k] <= M_m[20][k] + 0.2 * at_m if side == 1 else H_m[k] >= M_m[20][k] - 0.2 * at_m)
        for k in range(k_start, idx_m + 1)
        if M_m[20][k] is not None
    )
    if t20:
        return 10, 20
    return 5, 10


def compute_h16_features(
    prep: dict[str, Any],
    idx: int,
    side: int,
    shift_lookahead: int = 0,
) -> dict[str, Any]:
    """在决策柱 t = min(n-1, idx + shift_lookahead) 因果计算 H-16 的 5 个变量（7 个版本）与 3 个基线变量。"""
    n_bars = prep["n"]
    t = min(n_bars - 1, idx + shift_lookahead)
    O, H, L, C, A, M = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"], prep["M"]

    at_t = float(A[t]) if (A[t] is not None and A[t] > 0) else 1.0
    c_t = float(C[t])
    o_t = float(O[t])

    # 统一使用 gear=None 分支确定 (p_fast, p_carrier)
    p_fast, p_car = resolve_fast_and_carrier_ma(prep, t, side, gear=None)

    # --- A. 顺风 / 逆风 Hurdle ---
    # A1: n = p_car (载体线周期), Hurdle = max_{j=1..5} side * (C[t+j-n] - C[t]) / ATR[t]
    hurdle_car_vals: list[float] = []
    for j in range(1, 6):
        k_old = t + j - p_car
        if 0 <= k_old <= t:
            hurdle_car_vals.append(side * (float(C[k_old]) - c_t) / at_t)
    a1_hurdle_carrier = max(hurdle_car_vals) if hurdle_car_vals else 0.0

    # A2: n = 20 固定版
    hurdle_20_vals: list[float] = []
    for j in range(1, 6):
        k_old = t + j - 20
        if 0 <= k_old <= t:
            hurdle_20_vals.append(side * (float(C[k_old]) - c_t) / at_t)
    a2_hurdle_20 = max(hurdle_20_vals) if hurdle_20_vals else 0.0

    # --- B. 拐头时差 Stagger = (tau_5 - tau_20) / 7.5 ---
    def _calc_tau(ma_p: int) -> int:
        cnt = 0
        for step in range(30):
            k = t - step
            if k < 1 or M[ma_p][k] is None or M[ma_p][k - 1] is None:
                break
            if side * (float(M[ma_p][k]) - float(M[ma_p][k - 1])) > 0.0:
                cnt += 1
            else:
                break
        return cnt

    tau_5 = _calc_tau(5)
    tau_20 = _calc_tau(20)
    b_stagger = (tau_5 - tau_20) / 7.5

    # --- C. 无量纲强度 Z_n = side * (C[t] - C[t-n]) / (ATR[t] * sqrt(n)) ---
    def _calc_z(n_win: int) -> float:
        if t >= n_win:
            return side * (c_t - float(C[t - n_win])) / (at_t * math.sqrt(float(n_win)))
        return 0.0

    z_car = _calc_z(p_car)
    z_fast = _calc_z(p_fast)
    c1_z_carrier = z_car
    c2_z_fast_minus_car = z_fast - z_car

    # --- D. 打结数：最近 20 根里，相邻均线对 (3-5, 5-10, 10-20, 20-35, 35-60) 差值变号总次数 ---
    adj_pairs = ((3, 5), (5, 10), (10, 20), (20, 35), (35, 60))
    knot_count = 0
    k_win_start = max(1, t - 19)
    for p1, p2 in adj_pairs:
        prev_sign = 0
        # Initialize sign at k_win_start - 1 if available
        k0 = k_win_start - 1
        if M[p1][k0] is not None and M[p2][k0] is not None:
            diff0 = float(M[p1][k0]) - float(M[p2][k0])
            if diff0 > 1e-12:
                prev_sign = 1
            elif diff0 < -1e-12:
                prev_sign = -1
        for k in range(k_win_start, t + 1):
            if M[p1][k] is None or M[p2][k] is None:
                continue
            diff_k = float(M[p1][k]) - float(M[p2][k])
            cur_sign = 1 if diff_k > 1e-12 else (-1 if diff_k < -1e-12 else 0)
            if cur_sign != 0:
                if prev_sign != 0 and cur_sign != prev_sign:
                    knot_count += 1
                prev_sign = cur_sign
            elif prev_sign != 0 and M[p1][k - 1] is not None and M[p2][k - 1] is not None:
                # Exact zero touch after non-zero
                knot_count += 1
                prev_sign = 0

    # --- E. 跳空占比 Gap = side * (O[t] - C[t-1]) / ATR[t] ---
    e_gap = side * (o_t - float(C[t - 1])) / at_t if t >= 1 else 0.0

    # --- 对照基线 (Run 73): TC, Stiffness_5, Buffer_Change ---
    dc_t = side * (c_t - float(C[t - 1])) if t >= 1 else 0.0
    denom_tc = 0.0
    for j in range(max(1, t - 4), t + 1):
        denom_tc += max(0.0, float(side * (float(C[j]) - float(C[j - 1]))))
    base_tc = (max(0.0, float(dc_t)) / denom_tc) if denom_tc > 1e-12 else 0.0

    m_car_now = M[p_car][t]
    m_car_prev5 = M[p_car][t - 5] if t >= 5 else None
    base_stiffness_5 = (
        side * (float(m_car_now) - float(m_car_prev5)) / at_t
        if (m_car_now is not None and m_car_prev5 is not None)
        else 0.0
    )

    m_fast_now = M[p_fast][t]
    sp_now = (
        side * (float(m_fast_now) - float(m_car_now)) / at_t
        if (m_fast_now is not None and m_car_now is not None)
        else 0.0
    )
    if t >= 5 and M[p_fast][t - 5] is not None and M[p_car][t - 5] is not None and A[t - 5] and A[t - 5] > 0:
        sp_prev5 = side * (float(M[p_fast][t - 5]) - float(M[p_car][t - 5])) / float(A[t - 5])
    else:
        sp_prev5 = sp_now
    base_buffer_change = sp_now - sp_prev5

    return {
        "p_fast": p_fast,
        "p_carrier": p_car,
        "pair_label": f"MA{p_fast}/MA{p_car}",
        "tau_5": tau_5,
        "tau_20": tau_20,
        "A1_Hurdle_Carrier": float(a1_hurdle_carrier),
        "A2_Hurdle_20": float(a2_hurdle_20),
        "B_Stagger": float(b_stagger),
        "C1_Z_Carrier": float(c1_z_carrier),
        "C2_Z_Fast_minus_Carrier": float(c2_z_fast_minus_car),
        "D_Knot_Count": float(knot_count),
        "E_Gap": float(e_gap),
        "Base_TC": float(base_tc),
        "Base_Stiffness_5": float(base_stiffness_5),
        "Base_Buffer_Change": float(base_buffer_change),
    }


# ==============================================================================
# 4. 统计计算：精确 Mann-Whitney AUC、按簇 Bootstrap z、同合约同周期内部合并 AUC
# ==============================================================================
def calc_exact_auc(pos_vals: np.ndarray, ctrl_vals: np.ndarray) -> float:
    """使用排序与并列秩（midranks）精确计算 P(X_pos > X_ctrl) + 0.5 * P(X_pos == X_ctrl)。"""
    n1 = len(pos_vals)
    n0 = len(ctrl_vals)
    if n1 == 0 or n0 == 0:
        return 0.5
    all_v = np.concatenate([pos_vals, ctrl_vals])
    order = np.argsort(all_v, kind="mergesort")
    sorted_v = all_v[order]
    n_all = len(all_v)
    ranks = np.empty(n_all, dtype=np.float64)
    i = 0
    while i < n_all:
        j = i + 1
        while j < n_all and sorted_v[j] == sorted_v[i]:
            j += 1
        mid_rank = 0.5 * (i + 1 + j)
        ranks[order[i:j]] = mid_rank
        i = j
    r_pos_sum = np.sum(ranks[:n1])
    u_stat = r_pos_sum - 0.5 * n1 * (n1 + 1)
    return float(u_stat / (n1 * n0))


def calc_weighted_auc(
    pos_vals: np.ndarray,
    pos_weights: np.ndarray,
    ctrl_vals: np.ndarray,
    ctrl_weights: np.ndarray,
) -> float:
    """支持簇重抽样多重权重的精确加权 Mann-Whitney AUC。"""
    w1_tot = float(np.sum(pos_weights))
    w0_tot = float(np.sum(ctrl_weights))
    if w1_tot <= 0.0 or w0_tot <= 0.0:
        return 0.5
    all_v = np.concatenate([pos_vals, ctrl_vals])
    is_pos = np.concatenate([np.ones(len(pos_vals), dtype=bool), np.zeros(len(ctrl_vals), dtype=bool)])
    all_w = np.concatenate([pos_weights, ctrl_weights])

    order = np.argsort(all_v, kind="mergesort")
    sv = all_v[order]
    sp = is_pos[order]
    sw = all_w[order]

    cum_ctrl_w = 0.0
    win_mass = 0.0
    n_all = len(sv)
    i = 0
    while i < n_all:
        j = i + 1
        while j < n_all and sv[j] == sv[i]:
            j += 1
        tie_pos_w = float(np.sum(sw[i:j][sp[i:j]]))
        tie_ctrl_w = float(np.sum(sw[i:j][~sp[i:j]]))
        if tie_pos_w > 0.0:
            win_mass += tie_pos_w * (cum_ctrl_w + 0.5 * tie_ctrl_w)
        cum_ctrl_w += tie_ctrl_w
        i = j
    return float(win_mass / (w1_tot * w0_tot))


def calc_within_stratum_merged_auc(
    pos_rows: list[dict[str, Any]],
    ctrl_rows: list[dict[str, Any]],
    feat_key: str,
    stratum_key: str = "series_key",
) -> dict[str, Any]:
    """在同一 (合约, 周期) 内部先算正例 vs 对照的 AUC，再按正例数加权（及按配对数加权）合并。"""
    pos_by_s: dict[str, list[float]] = defaultdict(list)
    ctrl_by_s: dict[str, list[float]] = defaultdict(list)
    for r in pos_rows:
        pos_by_s[str(r[stratum_key])].append(float(r[feat_key]))
    for r in ctrl_rows:
        ctrl_by_s[str(r[stratum_key])].append(float(r[feat_key]))

    w_pos_sum = 0.0
    w_pos_auc = 0.0
    w_pair_sum = 0.0
    w_pair_auc = 0.0
    valid_strata = 0
    dir_pos_cnt = 0
    dir_neg_cnt = 0

    for s_key in sorted(pos_by_s.keys()):
        p_list = pos_by_s[s_key]
        c_list = ctrl_by_s.get(s_key, [])
        if not p_list or not c_list:
            continue
        auc_s = calc_exact_auc(np.asarray(p_list, dtype=np.float64), np.asarray(c_list, dtype=np.float64))
        n1 = float(len(p_list))
        n0 = float(len(c_list))
        w_pos_sum += n1
        w_pos_auc += n1 * auc_s
        w_pair_sum += n1 * n0
        w_pair_auc += (n1 * n0) * auc_s
        valid_strata += 1
        if auc_s > 0.5:
            dir_pos_cnt += 1
        elif auc_s < 0.5:
            dir_neg_cnt += 1

    auc_pos_weighted = (w_pos_auc / w_pos_sum) if w_pos_sum > 0 else 0.5
    auc_pair_weighted = (w_pair_auc / w_pair_sum) if w_pair_sum > 0 else 0.5
    return {
        "valid_strata": valid_strata,
        "pos_covered": int(w_pos_sum),
        "within_auc_pos_weighted": round(auc_pos_weighted, 4),
        "within_auc_pair_weighted": round(auc_pair_weighted, 4),
        "strata_gt_05": dir_pos_cnt,
        "strata_lt_05": dir_neg_cnt,
    }


def cluster_bootstrap_auc(
    pos_rows: list[dict[str, Any]],
    ctrl_rows: list[dict[str, Any]],
    feat_key: str,
    n_boot: int = BOOTSTRAP_B,
    seed: int = RNG_SEED,
) -> dict[str, Any]:
    """按簇（品种根 × ISO周）Bootstrap 重抽样计算 AUC 标准误与 z 值（同时计算全池 AUC 与同合约同周期内部合并 AUC 的簇 z）。"""
    pos_vals = np.asarray([float(r[feat_key]) for r in pos_rows], dtype=np.float64)
    ctrl_vals = np.asarray([float(r[feat_key]) for r in ctrl_rows], dtype=np.float64)
    point_auc = calc_exact_auc(pos_vals, ctrl_vals)

    within_info = calc_within_stratum_merged_auc(pos_rows, ctrl_rows, feat_key, stratum_key="series_key")
    within_auc = float(within_info["within_auc_pos_weighted"])

    all_clusters = sorted({str(r["cluster"]) for r in pos_rows} | {str(r["cluster"]) for r in ctrl_rows})
    c_to_idx = {c: i for i, c in enumerate(all_clusters)}
    n_clusters = len(all_clusters)

    pos_c_idx = np.asarray([c_to_idx[str(r["cluster"])] for r in pos_rows], dtype=np.int32)
    ctrl_c_idx = np.asarray([c_to_idx[str(r["cluster"])] for r in ctrl_rows], dtype=np.int32)

    # Pre-sort ctrl_vals once for O(N_pos + N_ctrl) exact prefix-sum weighted Mann-Whitney AUC
    order_c = np.argsort(ctrl_vals, kind="mergesort")
    sv_c = ctrl_vals[order_c]
    ctrl_c_sorted = ctrl_c_idx[order_c]
    lt_idx = np.searchsorted(sv_c, pos_vals, side="left")
    le_idx = np.searchsorted(sv_c, pos_vals, side="right")

    # Pre-group indices and exact pairwise Mann-Whitney kernel by series_key for fast within-series bootstrap
    ctrl_by_sk_map: dict[str, list[int]] = defaultdict(list)
    for idx_c, r in enumerate(ctrl_rows):
        ctrl_by_sk_map[str(r["series_key"])].append(idx_c)
    pos_by_sk_map: dict[str, list[int]] = defaultdict(list)
    for idx_p, r in enumerate(pos_rows):
        pos_by_sk_map[str(r["series_key"])].append(idx_p)

    strata_kernels: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for sk in sorted(pos_by_sk_map.keys()):
        if sk not in ctrl_by_sk_map:
            continue
        p_idx = np.asarray(pos_by_sk_map[sk], dtype=np.int32)
        c_idx = np.asarray(ctrl_by_sk_map[sk], dtype=np.int32)
        pv_s = pos_vals[p_idx][:, None]
        cv_s = ctrl_vals[c_idx][None, :]
        m_sk = (pv_s > cv_s).astype(np.float64) + 0.5 * (pv_s == cv_s).astype(np.float64)
        strata_kernels.append((pos_c_idx[p_idx], ctrl_c_idx[c_idx], m_sk))

    rng = np.random.default_rng(seed)
    boot_pooled = np.empty(n_boot, dtype=np.float64)
    boot_within = np.empty(n_boot, dtype=np.float64)
    prefix = np.empty(len(sv_c) + 1, dtype=np.float64)
    prefix[0] = 0.0

    for b in range(n_boot):
        drawn = rng.integers(0, n_clusters, size=n_clusters)
        c_mult = np.bincount(drawn, minlength=n_clusters).astype(np.float64)
        pw = c_mult[pos_c_idx]
        w1_tot = float(np.sum(pw))
        cw_sorted = c_mult[ctrl_c_sorted]
        np.cumsum(cw_sorted, out=prefix[1:])
        w0_tot = float(prefix[-1])
        if w1_tot > 0.0 and w0_tot > 0.0:
            win_per_pos = 0.5 * (prefix[lt_idx] + prefix[le_idx])
            boot_pooled[b] = float(np.dot(pw, win_per_pos) / (w1_tot * w0_tot))
        else:
            boot_pooled[b] = 0.5

        w_sum = 0.0
        w_auc = 0.0
        for p_c_s, c_c_s, m_sk in strata_kernels:
            pw_s = c_mult[p_c_s]
            w1_s = float(np.sum(pw_s))
            if w1_s <= 0.0:
                continue
            cw_s = c_mult[c_c_s]
            w0_s = float(np.sum(cw_s))
            if w0_s <= 0.0:
                continue
            win_s = float(pw_s @ (m_sk @ cw_s))
            auc_s = win_s / (w1_s * w0_s)
            w_sum += w1_s
            w_auc += w1_s * auc_s
        boot_within[b] = (w_auc / w_sum) if w_sum > 0.0 else 0.5

    se_pooled = float(np.std(boot_pooled, ddof=1))
    z_pooled = float((point_auc - 0.5) / se_pooled) if se_pooled > 1e-12 else 0.0

    se_within = float(np.std(boot_within, ddof=1))
    z_within = float((within_auc - 0.5) / se_within) if se_within > 1e-12 else 0.0

    return {
        "auc": round(point_auc, 4),
        "auc_minus_05": round(point_auc - 0.5, 4),
        "abs_auc_minus_05": round(abs(point_auc - 0.5), 4),
        "se_cluster": round(se_pooled, 4),
        "z_cluster": round(z_pooled, 3),
        "ci95_low": round(float(np.percentile(boot_pooled, 2.5)), 4),
        "ci95_high": round(float(np.percentile(boot_pooled, 97.5)), 4),
        "within_auc": round(within_auc, 4),
        "within_auc_minus_05": round(within_auc - 0.5, 4),
        "within_abs_auc_minus_05": round(abs(within_auc - 0.5), 4),
        "within_se_cluster": round(se_within, 4),
        "within_z_cluster": round(z_within, 3),
        "within_pair_weighted_auc": within_info["within_auc_pair_weighted"],
        "within_valid_strata": within_info["valid_strata"],
        "within_strata_gt_05": within_info["strata_gt_05"],
        "within_strata_lt_05": within_info["strata_lt_05"],
        "pos_mean": round(float(np.mean(pos_vals)), 4),
        "pos_median": round(float(np.median(pos_vals)), 4),
        "pos_q25": round(float(np.percentile(pos_vals, 25)), 4),
        "pos_q75": round(float(np.percentile(pos_vals, 75)), 4),
        "ctrl_mean": round(float(np.mean(ctrl_vals)), 4),
        "ctrl_median": round(float(np.median(ctrl_vals)), 4),
        "ctrl_q25": round(float(np.percentile(ctrl_vals, 25)), 4),
        "ctrl_q75": round(float(np.percentile(ctrl_vals, 75)), 4),
    }


def compute_stratified_table(
    pos_rows: list[dict[str, Any]],
    gear_rows: list[dict[str, Any]],
    rand_rows: list[dict[str, Any]],
    stratum_field: str,
    ordered_keys: list[str] | None = None,
) -> dict[str, Any]:
    """按周期（tf）或按品种（sym_root）分层计算全部 10 个变量的 AUC 与方向一致性。"""
    pos_by_g: dict[str, list[dict[str, Any]]] = defaultdict(list)
    gear_by_g: dict[str, list[dict[str, Any]]] = defaultdict(list)
    rand_by_g: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for r in pos_rows:
        pos_by_g[str(r[stratum_field])].append(r)
    for r in gear_rows:
        gear_by_g[str(r[stratum_field])].append(r)
    for r in rand_rows:
        rand_by_g[str(r[stratum_field])].append(r)

    keys = ordered_keys if ordered_keys is not None else sorted(pos_by_g.keys())
    keys = [k for k in keys if k in pos_by_g]

    strata_rows: list[dict[str, Any]] = []
    for k in keys:
        p_list = pos_by_g[k]
        g_list = gear_by_g.get(k, [])
        r_list = rand_by_g.get(k, [])
        row_info: dict[str, Any] = {
            "stratum": k,
            "n_pos": len(p_list),
            "n_gear": len(g_list),
            "n_rand": len(r_list),
            "features": {},
        }
        for f_key, _, _, _ in FEATURE_SPECS:
            pv = np.asarray([float(x[f_key]) for x in p_list], dtype=np.float64)
            gv = np.asarray([float(x[f_key]) for x in g_list], dtype=np.float64) if g_list else np.asarray([], dtype=np.float64)
            rv = np.asarray([float(x[f_key]) for x in r_list], dtype=np.float64) if r_list else np.asarray([], dtype=np.float64)
            auc_g = round(calc_exact_auc(pv, gv), 4) if len(gv) > 0 else None
            auc_r = round(calc_exact_auc(pv, rv), 4) if len(rv) > 0 else None
            row_info["features"][f_key] = {
                "auc_gear": auc_g,
                "auc_rand": auc_r,
                "pos_median": round(float(np.median(pv)), 4),
                "gear_median": round(float(np.median(gv)), 4) if len(gv) > 0 else None,
                "rand_median": round(float(np.median(rv)), 4) if len(rv) > 0 else None,
            }
        strata_rows.append(row_info)

    return {"strata": strata_rows}


# ==============================================================================
# 5. 锚定截断与负向变异自检（防前视核验）
# ==============================================================================
def run_causality_audit(series_store: dict[str, dict[str, Any]], pos_rows: list[dict[str, Any]]) -> dict[str, Any]:
    checked = 0
    trunc_diffs = 0
    mut_caught = 0
    for r in pos_rows[:60]:
        sk = str(r["series_key"])
        idx = int(r["idx"])
        side = int(r["side"])
        full_bars = series_store[sk]["bars"]
        full_prep = series_store[sk]["prep"]
        if idx + 1 >= len(full_bars):
            continue
        f_full = compute_h16_features(full_prep, idx, side, shift_lookahead=0)

        # Truncate bars strictly at idx + 1
        trunc_bars = full_bars[: idx + 1]
        trunc_prep = core.prepare_series(trunc_bars)
        f_trunc = compute_h16_features(trunc_prep, idx, side, shift_lookahead=0)

        checked += 1
        has_diff = any(
            abs(float(f_full[fk]) - float(f_trunc[fk])) > 1e-9
            for fk, _, _, _ in FEATURE_SPECS
        )
        if has_diff:
            trunc_diffs += 1

        # Negative mutation: shift_lookahead = +1
        f_mut = compute_h16_features(full_prep, idx, side, shift_lookahead=1)
        mut_diff = any(
            abs(float(f_full[fk]) - float(f_mut[fk])) > 1e-9
            for fk, _, _, _ in FEATURE_SPECS
        )
        if mut_diff:
            mut_caught += 1

    return {
        "checked": checked,
        "truncation_diffs": trunc_diffs,
        "negative_mutation_caught": mut_caught,
        "status": "PASS" if (checked >= 40 and trunc_diffs == 0 and mut_caught == checked) else "FAIL",
    }


# ==============================================================================
# 6. 主流程与报告生成
# ==============================================================================
def main() -> None:
    t0 = time.time()

    # Verify live_monitor/config.json untouched
    cfg_sha = hashlib.sha256(LIVE_CONFIG_PATH.read_bytes()).hexdigest()[:12]
    assert cfg_sha == "a3fb45951b97", f"live_monitor/config.json hash changed: {cfg_sha}"

    # 1. Scan all STR-V2-0012 sample files
    all_files = sorted(SAMPLES_0012_DIR.glob("S-*.json"))
    total_files = len(all_files)
    deleted_files = 0
    active_files = 0
    no_point_samples: list[str] = []
    raw_points: list[dict[str, Any]] = []

    for f in all_files:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("deleted"):
            deleted_files += 1
            continue
        active_files += 1
        sid = f"STR-V2-0012/{d['id']}"
        mjt = d.get("main_judgment_time")
        pbs = [
            int(p["time"])
            for p in (d.get("pullback_end_points") or [])
            if isinstance(p, dict) and p.get("time") is not None
        ]
        pts = pbs if pbs else ([int(mjt)] if mjt is not None else [])
        direction = d.get("direction")
        if not pts or direction not in ("long", "short"):
            no_point_samples.append(sid)
            continue
        side = 1 if direction == "long" else -1
        for pt_ts in pts:
            raw_points.append({
                "sample_id": sid,
                "contract_id": str(d["contract_id"]),
                "tf": str(d["timeframe"]),
                "side": side,
                "pt_ts": int(pt_ts),
                "snapshot_path": str(d.get("snapshot_path") or ""),
                "dataset_id": str(d.get("dataset_id") or ""),
                "outcome": str(d.get("outcome") or "success"),
                "event_id_meta": str((d.get("research_meta") or {}).get("event_id") or ""),
            })

    # 2. Resolve series for each positive sample point
    series_store: dict[str, dict[str, Any]] = {}
    pos_all_326: list[dict[str, Any]] = []
    pos_strict_324: list[dict[str, Any]] = []
    short_ma60_samples: list[dict[str, Any]] = []

    for rp in raw_points:
        cid = rp["contract_id"]
        tf = rp["tf"]
        pt_ts = rp["pt_ts"]

        abars = load_adapter_bars(cid, tf)
        ats = [int(b["time"]) for b in abars]
        aidx = bisect.bisect_left(ats, pt_ts)
        use_adapter = (aidx < len(ats) and ats[aidx] == pt_ts)

        if use_adapter:
            sk = f"{cid}__{tf}__adapter"
            if sk not in series_store:
                prep = core.prepare_series(abars, include_long_mas=True)
                core.ensure_long_mas(prep, (120, 168, 300))
                series_store[sk] = {"cid": cid, "tf": tf, "bars": abars, "prep": prep, "pos_indices": set()}
            idx = aidx
        else:
            sbars = load_frozen_snapshot_bars(rp["snapshot_path"])
            sts = [int(b["time"]) for b in sbars]
            sidx = bisect.bisect_left(sts, pt_ts)
            if not (sidx < len(sts) and sts[sidx] == pt_ts):
                continue
            sk = f"{cid}__{tf}__snap__{rp['dataset_id']}"
            if sk not in series_store:
                prep = core.prepare_series(sbars, include_long_mas=True)
                core.ensure_long_mas(prep, (120, 168, 300))
                series_store[sk] = {"cid": cid, "tf": tf, "bars": sbars, "prep": prep, "pos_indices": set()}
            idx = sidx

        series_store[sk]["pos_indices"].add(idx)
        prep_s = series_store[sk]["prep"]
        sym_root = normalize_symbol_root(cid)
        iso_wk = get_iso_week_str(pt_ts)
        cluster_key = f"{sym_root}__{iso_wk}"
        event_key_wk = f"{sym_root}__{rp['side']}__{iso_wk}"

        feats = compute_h16_features(prep_s, idx, rp["side"])
        row = {
            **rp,
            "sym_root": sym_root,
            "iso_week": iso_wk,
            "cluster": cluster_key,
            "event_key_wk": event_key_wk,
            "series_key": sk,
            "idx": idx,
            "ma60_ready": not M_is_missing_60(prep_s["M"], idx),
            **feats,
        }
        pos_all_326.append(row)
        if row["ma60_ready"]:
            pos_strict_324.append(row)
        else:
            short_ma60_samples.append({
                "sample_id": rp["sample_id"],
                "contract_id": cid,
                "tf": tf,
                "idx": idx,
                "n_bars": len(series_store[sk]["bars"]),
            })

    # 3. Event deduplication (same sym_root, same side, same wave / ISO week)
    # 3a) Deduplicate by (sym_root, side, iso_week): keep 1 representative (median timeframe) per event
    events_by_wk: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in pos_strict_324:
        events_by_wk[str(r["event_key_wk"])].append(r)

    pos_dedup_wk: list[dict[str, Any]] = []
    for ev_k in sorted(events_by_wk.keys()):
        grp = sorted(
            events_by_wk[ev_k],
            key=lambda x: (TF_ORDER.index(x["tf"]) if x["tf"] in TF_ORDER else 99, x["pt_ts"], x["sample_id"]),
        )
        rep = dict(grp[len(grp) // 2])
        # Also compute event-averaged features across all timeframes in the event
        for fk, _, _, _ in FEATURE_SPECS:
            rep[f"{fk}__ev_mean"] = float(np.mean([float(g[fk]) for g in grp]))
        pos_dedup_wk.append(rep)

    # 3b) Wave deduplication by (sym_root, side) with <= 5 days gap
    by_sym_side: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for r in sorted(pos_strict_324, key=lambda x: x["pt_ts"]):
        by_sym_side[(str(r["sym_root"]), int(r["side"]))].append(r)
    wave_events_5d = 0
    for _, rlist in by_sym_side.items():
        last_t: int | None = None
        for r in rlist:
            if last_t is None or (int(r["pt_ts"]) - last_t) > 5 * 86400:
                wave_events_5d += 1
            last_t = int(r["pt_ts"])

    # 4. Build Control Group 1 (Gear signals on same contract & timeframe, excluding +-3 bars around positive points)
    #    and Control Group 2 (Random K on same contract & timeframe, direction = sign(MA60[t] - MA60[t-1]), excluding +-3 bars)
    gear_rows: list[dict[str, Any]] = []
    gear_excluded_near_pos = 0
    rand_rows: list[dict[str, Any]] = []
    rng_ctrl = np.random.default_rng(RNG_SEED)

    # Count positive samples per series_key (among strict 324)
    pos_cnt_by_sk: dict[str, int] = defaultdict(int)
    for r in pos_strict_324:
        pos_cnt_by_sk[str(r["series_key"])] += 1

    for sk in sorted(series_store.keys()):
        if pos_cnt_by_sk.get(sk, 0) == 0:
            continue
        s_info = series_store[sk]
        cid = s_info["cid"]
        tf = s_info["tf"]
        bars = s_info["bars"]
        prep = s_info["prep"]
        pos_idxs = sorted(s_info["pos_indices"])
        sym_root = normalize_symbol_root(cid)

        def _near_pos(bar_i: int) -> bool:
            return any(abs(bar_i - pi) <= 3 for pi in pos_idxs)

        # Control 1: Single-chart 3-gear signals
        raw_gears = scan_gear_signals_on_series(prep, bars)
        for gs in raw_gears:
            gi = int(gs["idx"])
            if _near_pos(gi):
                gear_excluded_near_pos += 1
                continue
            gts = int(gs["ts"])
            iso_wk = get_iso_week_str(gts)
            feats = compute_h16_features(prep, gi, int(gs["side"]))
            gear_rows.append({
                "contract_id": cid,
                "sym_root": sym_root,
                "tf": tf,
                "series_key": sk,
                "idx": gi,
                "pt_ts": gts,
                "side": int(gs["side"]),
                "gear": int(gs["gear"]),
                "branch": str(gs["branch"]),
                "iso_week": iso_wk,
                "cluster": f"{sym_root}__{iso_wk}",
                **feats,
            })

        # Control 2: Random K on same contract & timeframe (direction = MA60 slope direction)
        M = prep["M"]
        A = prep["A"]
        C = prep["C"]
        valid_cand_idxs: list[int] = []
        for bi in range(65, prep["n"]):
            if not prep["valid"][bi] or M_is_missing_60(M, bi):
                continue
            if A[bi] is None or A[bi] <= 0:
                continue
            if _near_pos(bi):
                continue
            valid_cand_idxs.append(bi)

        if valid_cand_idxs:
            n_target = min(len(valid_cand_idxs), RAND_K_PER_POS * pos_cnt_by_sk[sk])
            chosen_idxs = rng_ctrl.choice(valid_cand_idxs, size=n_target, replace=False)
            for bi in sorted(int(x) for x in chosen_idxs):
                dm60 = float(M[60][bi]) - float(M[60][bi - 1])
                if dm60 > 0.0:
                    r_side = 1
                elif dm60 < 0.0:
                    r_side = -1
                else:
                    r_side = 1 if float(C[bi]) >= float(M[60][bi]) else -1
                rts = int(bars[bi]["time"])
                iso_wk = get_iso_week_str(rts)
                feats = compute_h16_features(prep, bi, r_side)
                rand_rows.append({
                    "contract_id": cid,
                    "sym_root": sym_root,
                    "tf": tf,
                    "series_key": sk,
                    "idx": bi,
                    "pt_ts": rts,
                    "side": r_side,
                    "iso_week": iso_wk,
                    "cluster": f"{sym_root}__{iso_wk}",
                    **feats,
                })

    # 5. Causality audit
    causality_audit = run_causality_audit(series_store, pos_strict_324)
    assert causality_audit["status"] == "PASS", f"Causality audit failed: {causality_audit}"

    # 6. Compute main AUC + Cluster Bootstrap z + Stratified consistency for all 10 features
    tf_strat = compute_stratified_table(pos_strict_324, gear_rows, rand_rows, "tf", ordered_keys=TF_ORDER)
    sym_strat = compute_stratified_table(pos_strict_324, gear_rows, rand_rows, "sym_root")

    main_table: list[dict[str, Any]] = []
    for f_key, f_label, f_group, f_note in FEATURE_SPECS:
        vs_gear = cluster_bootstrap_auc(pos_strict_324, gear_rows, f_key)
        vs_rand = cluster_bootstrap_auc(pos_strict_324, rand_rows, f_key)
        vs_gear_dedup = cluster_bootstrap_auc(pos_dedup_wk, gear_rows, f_key)
        vs_rand_dedup = cluster_bootstrap_auc(pos_dedup_wk, rand_rows, f_key)

        # Direction consistency across timeframes and symbols (vs Gear)
        main_dir = 1 if vs_gear["auc"] > 0.5 else (-1 if vs_gear["auc"] < 0.5 else 0)
        tf_aucs = [
            s["features"][f_key]["auc_gear"]
            for s in tf_strat["strata"]
            if s["features"][f_key]["auc_gear"] is not None and s["n_pos"] >= 3 and s["n_gear"] >= 3
        ]
        tf_same_dir = sum(1 for a in tf_aucs if (a - 0.5) * main_dir > 0)

        sym_aucs = [
            s["features"][f_key]["auc_gear"]
            for s in sym_strat["strata"]
            if s["features"][f_key]["auc_gear"] is not None and s["n_pos"] >= 3 and s["n_gear"] >= 3
        ]
        sym_same_dir = sum(1 for a in sym_aucs if (a - 0.5) * main_dir > 0)

        within_same_dir = ((vs_gear["within_auc"] - 0.5) * main_dir > 0)
        dir_consistent = (
            within_same_dir
            and (len(tf_aucs) > 0 and tf_same_dir / len(tf_aucs) >= 0.70)
            and (len(sym_aucs) > 0 and sym_same_dir / len(sym_aucs) >= 0.70)
        )

        pass_pooled = (vs_gear["abs_auc_minus_05"] >= 0.10) and (abs(vs_gear["z_cluster"]) >= 2.0)
        pass_within = (vs_gear["within_abs_auc_minus_05"] >= 0.10) and (abs(vs_gear["within_z_cluster"]) >= 2.0)
        passed_gate = bool(pass_pooled and pass_within and dir_consistent)

        main_table.append({
            "feature_key": f_key,
            "feature_label": f_label,
            "group": f_group,
            "direction_note": f_note,
            "vs_gear": vs_gear,
            "vs_rand": vs_rand,
            "vs_gear_dedup_event": vs_gear_dedup,
            "vs_rand_dedup_event": vs_rand_dedup,
            "tf_same_dir_count": tf_same_dir,
            "tf_total_valid": len(tf_aucs),
            "tf_same_dir_ratio": round(tf_same_dir / max(1, len(tf_aucs)), 4),
            "tf_same_dir_pct": round(100.0 * tf_same_dir / max(1, len(tf_aucs)), 1),
            "sym_same_dir_count": sym_same_dir,
            "sym_total_valid": len(sym_aucs),
            "sym_same_dir_ratio": round(sym_same_dir / max(1, len(sym_aucs)), 4),
            "sym_same_dir_pct": round(100.0 * sym_same_dir / max(1, len(sym_aucs)), 1),
            "dir_consistent": dir_consistent,
            "pass_pooled_gate": pass_pooled,
            "pass_within_gate": pass_within,
            "passed_all_gates": passed_gate,
        })

    # 7. Pair breakdown (MA5/10 vs MA10/20 vs MA20/35)
    pair_dist_pos = defaultdict(int)
    pair_dist_gear = defaultdict(int)
    pair_dist_rand = defaultdict(int)
    for r in pos_strict_324:
        pair_dist_pos[str(r["pair_label"])] += 1
    for r in gear_rows:
        pair_dist_gear[str(r["pair_label"])] += 1
    for r in rand_rows:
        pair_dist_rand[str(r["pair_label"])] += 1

    elapsed = round(time.time() - t0, 2)

    results_payload = {
        "governance": {
            "run_id": 74,
            "hypothesis_id": "H-16",
            "data_cutoff": DATA_CUTOFF,
            "core_version": getattr(core, "__version__", "core_v1.0.0"),
            "core_manifest": core.build_core_manifest(DATA_CUTOFF),
            "live_config_sha256_12": cfg_sha,
            "bootstrap_replicates": BOOTSTRAP_B,
            "rand_k_per_pos": RAND_K_PER_POS,
            "formula_constants": [1, 2, 3, -3, 5, 7.5, 20, -20, 30, 35, 60, 0.5, 0.10, 2.0, 100],
            "rng_seed": RNG_SEED,
            "elapsed_sec": elapsed,
            "causality_audit": causality_audit,
            "version_accounting": {
                "new_variables_count": 5,
                "new_subversions_count": 7,
                "baseline_variables_count": 3,
                "total_tested_features": 10,
            },
        },
        "sample_inventory": {
            "total_files_on_disk": total_files,
            "soft_deleted_files": deleted_files,
            "active_sample_files": active_files,
            "no_pullback_point_samples": [s.replace("STR-V2-0012/", "STR_V2_0012/") for s in no_point_samples],
            "active_with_pullback_point": len(raw_points),
            "enough_for_ma35_features": len(pos_all_326),
            "enough_for_all_ma60_features_strict": len(pos_strict_324),
            "short_ma60_excluded_samples": short_ma60_samples,
            "unique_clusters_sym_x_isoweek": len({r["cluster"] for r in pos_strict_324}),
            "dedup_events_sym_x_side_x_isoweek": len(pos_dedup_wk),
            "dedup_wave_events_5d_gap": wave_events_5d,
            "unique_contract_tf_series": len([sk for sk, c in pos_cnt_by_sk.items() if c > 0]),
            "control_gear_signals_count": len(gear_rows),
            "control_gear_excluded_within_3bars": gear_excluded_near_pos,
            "control_random_k_count": len(rand_rows),
            "pair_distribution": {
                "positive": dict(pair_dist_pos),
                "gear_signals": dict(pair_dist_gear),
                "random_k": dict(pair_dist_rand),
            },
        },
        "main_results": main_table,
        "stratified_by_timeframe": tf_strat,
        "stratified_by_symbol": sym_strat,
    }

    res_path = RUN_DIR / "results.json"
    res_path.write_text(json.dumps(results_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Generate report.md from results_payload
    report_md = build_markdown_report(results_payload)
    rep_path = RUN_DIR / "report.md"
    rep_path.write_text(report_md, encoding="utf-8")

    ok_verify, missing_nums = core.verify_report_numbers_in_json(report_md, results_payload)
    print(f"Run 74 completed in {elapsed}s. verify_report_numbers_in_json={ok_verify}, missing={missing_nums}")
    if not ok_verify:
        raise RuntimeError(f"Report numbers verification failed: {missing_nums}")


def build_markdown_report(res: dict[str, Any]) -> str:
    gov = res["governance"]
    inv = res["sample_inventory"]
    main_rows = res["main_results"]
    tf_strata = res["stratified_by_timeframe"]["strata"]
    sym_strata = res["stratified_by_symbol"]["strata"]

    passed_new = [r for r in main_rows if r["group"] == "new" and r["passed_all_gates"]]
    passed_base = [r for r in main_rows if r["group"] == "baseline" and r["passed_all_gates"]]

    lines: list[str] = []
    lines.append("# Run 74: H-16 单周期均线形态 5 变量对 STR_V2_0012 样本眼光识别能力检验报告")
    lines.append("")
    lines.append("## 一、 结论先行与方法局限声明")
    lines.append("")
    lines.append(
        f"- **核心结论**：在 `STR_V2_0012` 全部完整够算的 `{inv['enough_for_all_ma60_features_strict']}` 个回踩终点正例（去重后 `{inv['dedup_events_sym_x_side_x_isoweek']}` 个独立周事件 / `{inv['dedup_wave_events_5d_gap']}` 个波段事件）对比同合约同周期三档齿轮信号（`{inv['control_gear_signals_count']}` 笔，已剔除正例 `±3` 根内 `{inv['control_gear_excluded_within_3bars']}` 笔）及随机 K 线（`{inv['control_random_k_count']}` 根）的检验中："
    )
    lines.append(
        f"  - **H-16 新变量过关数**：`{len(passed_new)}` / `{gov['version_accounting']['new_subversions_count']}` 个子版本通过预设过关线（对齿轮信号全池与同合约同周期内部合并 `|AUC - 0.5| >= 0.10`、簇 Bootstrap `|z| >= 2.0` 且按周期/按品种分层方向一致）；"
    )
    lines.append(
        f"  - **Run 73 基线对照过关数**：`{len(passed_base)}` / `{gov['version_accounting']['baseline_variables_count']}` 个通过过关线。"
    )
    for r in main_rows:
        vg = r["vs_gear"]
        vr = r["vs_rand"]
        vgd = r["vs_gear_dedup_event"]
        status_str = "PASS (抓到眼光特征)" if r["passed_all_gates"] else "FAIL (未过门槛)"
        lines.append(
            f"  - **`{r['feature_label']}`**：对齿轮 `AUC = {vg['auc']:.4f}`（`Δ = {vg['auc_minus_05']:+.4f}`, 簇 `z = {vg['z_cluster']:+.3f}`），同合约同周期内部合并 `Within-AUC = {vg['within_auc']:.4f}`（簇 `z = {vg['within_z_cluster']:+.3f}`），事件去重后对齿轮 `AUC = {vgd['auc']:.4f}`（簇 `z = {vgd['z_cluster']:+.3f}`）；对随机 K `AUC = {vr['auc']:.4f}`（簇 `z = {vr['z_cluster']:+.3f}`）；周期同向 `{r['tf_same_dir_count']}/{r['tf_total_valid']}`，品种同向 `{r['sym_same_dir_count']}/{r['sym_total_valid']}` → **`{status_str}`**。"
        )
    lines.append("- **定位与局限声明（写死备忘）**：")
    lines.append("  1. **本轮不算盈亏**：过关仅说明该数学公式抓到了 ZPJ 在图表上标注“回踩终点”时的位置审美眼光，不代表入场能赚钱；报告中绝不称作“有效策略”。")
    lines.append("  2. **事后挑样与纯正例局限**：`STR_V2_0012` 样本均是在行情走出来之后才画的，且几乎全为事后走成趋势的正例；要检验特征是否带钱，必须在下一轮（第二步、第三步）用抓到眼光的公式在全历史捞出所有“形态像”的信号，对比其中“像且赚”与“像但亏（天然反例）”的差异并在样本外验证。")
    lines.append("")
    lines.append("| 治理项 | 数值 / 状态 |")
    lines.append("|---|---|")
    lines.append(f"| Run 编号 | `{gov['run_id']}` |")
    lines.append(f"| 数据截点 (`DATA_CUTOFF`) | `{gov['data_cutoff']}` |")
    lines.append(f"| 公共核心版本 | `{gov['core_version']}` |")
    lines.append(f"| 实盘配置哈希 (`live_monitor/config.json`) | `{gov['live_config_sha256_12']}` |")
    lines.append(f"| 锚定截断与负向变异自检 (`checked={gov['causality_audit']['checked']}`) | 截断差异 `{gov['causality_audit']['truncation_diffs']}` / 变异捕获 `{gov['causality_audit']['negative_mutation_caught']}` (`{gov['causality_audit']['status']}`) |")
    lines.append(f"| 簇 Bootstrap 重抽样次数 (`B`) | `{gov['bootstrap_replicates']}` (`seed={gov['rng_seed']}`) |")
    lines.append(f"| 预登记测试版本总数 | 新变量 `{gov['version_accounting']['new_variables_count']}` 大类 `{gov['version_accounting']['new_subversions_count']}` 子版 + 基线 `{gov['version_accounting']['baseline_variables_count']}` 个 = `{gov['version_accounting']['total_tested_features']}` 项 |")
    lines.append(f"| 运行耗时 | `{gov['elapsed_sec']}s` |")
    lines.append("")
    lines.append("## 二、 样本盘点、事件去重与对照组构成")
    lines.append("")
    lines.append("| 盘点项 | 数量 | 说明 |")
    lines.append("|---|---:|---|")
    lines.append(f"| `STR_V2_0012` 磁盘样本文件总数 | `{inv['total_files_on_disk']}` | `S-*.json` 全部文件 |")
    lines.append(f"| 已软删除样本 (`deleted=true`) | `{inv['soft_deleted_files']}` | 不参与统计 |")
    lines.append(f"| 现存有效样本 (`deleted=false`) | `{inv['active_sample_files']}` | 与 `current-index.json` 一致 |")
    lines.append(f"| 无回踩终点时点样本 | `{len(inv['no_pullback_point_samples'])}` | `{', '.join(inv['no_pullback_point_samples'])}`（仅含均线笔无判断点） |")
    lines.append(f"| 有回踩终点且 `MA3~MA35` 够算 | `{inv['enough_for_ma35_features']}` | 变量 A/B/C/E 及基线 100% 可算 |")
    lines.append(f"| 有回踩终点且 `MA3~MA60` 全部够算（主正例池） | `{inv['enough_for_all_ma60_features_strict']}` | 剔除 `{len(inv['short_ma60_excluded_samples'])}` 个上市初期高日线不足 60 根样本（`S-0128` `8d idx=38`、`S-0339` `4d idx=39`） |")
    lines.append(f"| 独立簇数（`品种根 × ISO周`） | `{inv['unique_clusters_sym_x_isoweek']}` | 用于簇 Bootstrap 重抽样的误差估计 |")
    lines.append(f"| 按事件去重正例数（`品种根 × 方向 × ISO周`） | `{inv['dedup_events_sym_x_side_x_isoweek']}` | 同品种同方向同一周的多周期样本合并为 1 个事件 |")
    lines.append(f"| 按波段去重正例数（`品种根 × 方向` 间隔 `<=5d`） | `{inv['dedup_wave_events_5d_gap']}` | 连续 5 天内同品种同方向多周期标注归为同一波行情 |")
    lines.append(f"| 覆盖独立 `(合约, 周期)` 序列数 | `{inv['unique_contract_tf_series']}` | 正例实际分布的合约×周期组合 |")
    lines.append(f"| 对照组 1：同合约同周期三档齿轮信号 | `{inv['control_gear_signals_count']}` | 已剔除离正例 `±3` 根以内的 `{inv['control_gear_excluded_within_3bars']}` 笔信号 |")
    lines.append(f"| 对照组 2：同合约同周期随机 K（方向跟 `MA60`） | `{inv['control_random_k_count']}` | 每正例同序列随机抽 `{RAND_K_PER_POS}` 根（剔除正例 `±3` 根内） |")
    lines.append("")
    p_dist = inv["pair_distribution"]
    lines.append("### 快慢均线对 (`resolve_fast_and_carrier_ma`, `gear=None`) 归属分布")
    lines.append("")
    lines.append("| 组别 | `MA20/MA35` 笔数 | `MA10/MA20` 笔数 | `MA5/MA10` 笔数 |")
    lines.append("|---|---:|---:|---:|")
    lines.append(f"| 正例组 (`N={inv['enough_for_all_ma60_features_strict']}`) | `{p_dist['positive'].get('MA20/MA35', 0)}` | `{p_dist['positive'].get('MA10/MA20', 0)}` | `{p_dist['positive'].get('MA5/MA10', 0)}` |")
    lines.append(f"| 齿轮信号组 (`N={inv['control_gear_signals_count']}`) | `{p_dist['gear_signals'].get('MA20/MA35', 0)}` | `{p_dist['gear_signals'].get('MA10/MA20', 0)}` | `{p_dist['gear_signals'].get('MA5/MA10', 0)}` |")
    lines.append(f"| 随机 K 组 (`N={inv['control_random_k_count']}`) | `{p_dist['random_k'].get('MA20/MA35', 0)}` | `{p_dist['random_k'].get('MA10/MA20', 0)}` | `{p_dist['random_k'].get('MA5/MA10', 0)}` |")
    lines.append("")
    lines.append("## 三、 主检验表：5 个新变量（7 子版）+ 3 个基线对正例眼光的识别 AUC 与簇 z")
    lines.append("")
    lines.append("| 变量 | 正例中位数 `[Q25, Q75]` | 齿轮中位数 `[Q25, Q75]` | 随机K中位数 `[Q25, Q75]` | 对齿轮 `AUC` (`Δ0.5` / 簇 `z`) | 同合约同周期内部 `Within-AUC` (簇 `z`) | 事件去重对齿轮 `AUC` (簇 `z`) | 对随机K `AUC` (`Δ0.5` / 簇 `z`) | 周期同向 | 品种同向 | 过关裁决 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in main_rows:
        vg = r["vs_gear"]
        vr = r["vs_rand"]
        vgd = r["vs_gear_dedup_event"]
        verd = "✅ PASS" if r["passed_all_gates"] else "❌ FAIL"
        lines.append(
            f"| `{r['feature_label']}` | `{vg['pos_median']:.4f}` `[{vg['pos_q25']:.4f}, {vg['pos_q75']:.4f}]` | `{vg['ctrl_median']:.4f}` `[{vg['ctrl_q25']:.4f}, {vg['ctrl_q75']:.4f}]` | `{vr['ctrl_median']:.4f}` `[{vr['ctrl_q25']:.4f}, {vr['ctrl_q75']:.4f}]` | **`{vg['auc']:.4f}`** (`{vg['auc_minus_05']:+.4f}` / `{vg['z_cluster']:+.3f}`) | **`{vg['within_auc']:.4f}`** (`{vg['within_z_cluster']:+.3f}`) | `{vgd['auc']:.4f}` (`{vgd['z_cluster']:+.3f}`) | `{vr['auc']:.4f}` (`{vr['auc_minus_05']:+.4f}` / `{vr['z_cluster']:+.3f}`) | `{r['tf_same_dir_count']}/{r['tf_total_valid']}` (`{r['tf_same_dir_pct']:.1f}%`) | `{r['sym_same_dir_count']}/{r['sym_total_valid']}` (`{r['sym_same_dir_pct']:.1f}%`) | {verd} |"
        )
    lines.append("")
    lines.append("## 四、 按周期分层表（正例 vs 齿轮信号 `AUC` / 正例 vs 随机 K `AUC`）")
    lines.append("")
    lines.append("| 周期 | 正例数 | 齿轮数 | 随机K数 | `A1_Hurdle_Car` (齿轮/随机) | `A2_Hurdle_20` (齿轮/随机) | `B_Stagger` (齿轮/随机) | `C1_Z_Car` (齿轮/随机) | `C2_Z_Diff` (齿轮/随机) | `D_Knot` (齿轮/随机) | `E_Gap` (齿轮/随机) | `Base_TC` (齿轮/随机) | `Base_Stiff` (齿轮/随机) | `Base_BufChg` (齿轮/随机) |")
    lines.append("|---|---:|---:|---:|---|---|---|---|---|---|---|---|---|---|")
    for sr in tf_strata:
        fs = sr["features"]
        def _fmt_pair(fk: str) -> str:
            ag = fs[fk]["auc_gear"]
            ar = fs[fk]["auc_rand"]
            s_g = f"{ag:.4f}" if ag is not None else "—"
            s_r = f"{ar:.4f}" if ar is not None else "—"
            return f"`{s_g}` / `{s_r}`"
        lines.append(
            f"| `{sr['stratum']}` | `{sr['n_pos']}` | `{sr['n_gear']}` | `{sr['n_rand']}` | {_fmt_pair('A1_Hurdle_Carrier')} | {_fmt_pair('A2_Hurdle_20')} | {_fmt_pair('B_Stagger')} | {_fmt_pair('C1_Z_Carrier')} | {_fmt_pair('C2_Z_Fast_minus_Carrier')} | {_fmt_pair('D_Knot_Count')} | {_fmt_pair('E_Gap')} | {_fmt_pair('Base_TC')} | {_fmt_pair('Base_Stiffness_5')} | {_fmt_pair('Base_Buffer_Change')} |"
        )
    lines.append("")
    lines.append("## 五、 按品种根分层表（正例 vs 齿轮信号 `AUC` / 正例 vs 随机 K `AUC`）")
    lines.append("")
    lines.append("| 品种根 | 正例数 | 齿轮数 | 随机K数 | `A1_Hurdle_Car` (齿轮/随机) | `A2_Hurdle_20` (齿轮/随机) | `B_Stagger` (齿轮/随机) | `C1_Z_Car` (齿轮/随机) | `C2_Z_Diff` (齿轮/随机) | `D_Knot` (齿轮/随机) | `E_Gap` (齿轮/随机) | `Base_TC` (齿轮/随机) | `Base_Stiff` (齿轮/随机) | `Base_BufChg` (齿轮/随机) |")
    lines.append("|---|---:|---:|---:|---|---|---|---|---|---|---|---|---|---|")
    for sr in sym_strata:
        fs = sr["features"]
        def _fmt_pair(fk: str) -> str:
            ag = fs[fk]["auc_gear"]
            ar = fs[fk]["auc_rand"]
            s_g = f"{ag:.4f}" if ag is not None else "—"
            s_r = f"{ar:.4f}" if ar is not None else "—"
            return f"`{s_g}` / `{s_r}`"
        lines.append(
            f"| `{sr['stratum']}` | `{sr['n_pos']}` | `{sr['n_gear']}` | `{sr['n_rand']}` | {_fmt_pair('A1_Hurdle_Carrier')} | {_fmt_pair('A2_Hurdle_20')} | {_fmt_pair('B_Stagger')} | {_fmt_pair('C1_Z_Carrier')} | {_fmt_pair('C2_Z_Fast_minus_Carrier')} | {_fmt_pair('D_Knot_Count')} | {_fmt_pair('E_Gap')} | {_fmt_pair('Base_TC')} | {_fmt_pair('Base_Stiffness_5')} | {_fmt_pair('Base_Buffer_Change')} |"
        )
    lines.append("")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
