#!/usr/bin/env python3
"""
Run 76: H-17 整段均线轨迹（64 维无量纲曲线）的“像不像”眼光识别与后续走势检验
================================================================================
严格依据：knowledge/H17_shape_trajectory_prompt_2026-11-11.md（含更新后的第六节 Seg 与双判读口径）。
治理要求：
1. 跑前已在 RUN_REGISTRY.md 登记 Run 76，在 hypotheses.json 登记 H-17（含 Claude 跑前预测）。
2. 数据截点钉死 DATA_CUTOFF = "2026-11-11T15:00:00+08:00" (CUTOFF_TS = 1794409200)，使用 core_v1.0.0。
3. 不碰 live_monitor/config.json (sha256[:12] = a3fb45951b97)。
4. 报告数字 100% 由 results.json 生成并通过 core.verify_report_numbers_in_json 校验，全程不写“有效”。
"""

from __future__ import annotations

import bisect
import datetime as dt
import gzip
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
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
SAMPLES_0015_DIR = ROOT / "strategy-research-v2" / "STR-V2-0015_行情演变研究_NiceTrend" / "系统记录" / "samples"
OBJ_SHA256_DIR = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
LIVE_CONFIG_PATH = ROOT / "live_monitor" / "config.json"

TF_ORDER = [
    "1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m",
    "1d", "2d", "4d", "5d", "8d",
]

CAND_PAIRS: tuple[tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35), (35, 60))
PAIR_LABELS: dict[tuple[int, int], str] = {p: f"MA{p[0]}/MA{p[1]}" for p in CAND_PAIRS}
PAIR_LAGS: dict[tuple[int, int], np.ndarray] = {
    (f, s): np.asarray([int(round(k * s / 8.0)) for k in range(16)], dtype=np.int32)
    for (f, s) in CAND_PAIRS
}
PAIR_MIN_IDX: dict[tuple[int, int], int] = {
    (f, s): int(PAIR_LAGS[(f, s)][15] + s) for (f, s) in CAND_PAIRS
}

ZPJ_22_SAMPLES = [
    "STR-V2-0012/S-0030",
    "STR-V2-0012/S-0321",
    "STR-V2-0012/S-0326",
    "STR-V2-0012/S-0328",
    "STR-V2-0012/S-0329",
    "STR-V2-0012/S-0330",
    "STR-V2-0012/S-0331",
    "STR-V2-0012/S-0332",
    "STR-V2-0012/S-0333",
    "STR-V2-0012/S-0334",
    "STR-V2-0012/S-0336",
    "STR-V2-0012/S-0337",
    "STR-V2-0012/S-0338",
    "STR-V2-0012/S-0339",
    "STR-V2-0012/S-0350",
    "STR-V2-0012/S-0372",
    "STR-V2-0012/S-0374",
    "STR-V2-0012/S-0375",
    "STR-V2-0012/S-0376",
    "STR-V2-0015/S-0377",
    "STR-V2-0015/S-0379",
    "STR-V2-0015/S-0381",
]


# ==============================================================================
# 1. 合约与周期归一化、ISO 周加减、K 线加载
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


def get_adjacent_iso_weeks(ts: int) -> list[str]:
    """返回 ts 所在 ISO 周及前后各一周 (w-1, w, w+1) 的字符串列表。"""
    d = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    out: list[str] = []
    for delta_days in (-7, 0, 7):
        dd = d + dt.timedelta(days=delta_days)
        iy, iw, _ = dd.isocalendar()
        out.append(f"{iy}-W{iw:02d}")
    return out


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
# 2. 单图三档齿轮信号扫描器与离场模拟（X-0 / X-CH3，与 Run 69 / Run 74 完全一致）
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


def M_is_missing_60(M: dict[int, list[float | None]], idx: int) -> bool:
    return (
        idx < 60
        or M[60][idx] is None
        or M[60][idx - 1] is None
        or M[35][idx] is None
        or M[35][idx - 5] is None
    )


def scan_gear_signals_on_series(prep: dict[str, Any], bars: list[dict[str, Any]], tick_size: float = 1.0) -> list[dict[str, Any]]:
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
            prev_hm, prev_lm = H[idx - 1], L[idx - 1]
            entry_p = float(cm)
            sl_p = (max(float(hm), float(prev_hm)) + tick_size) if side == -1 else (min(float(lm), float(prev_lm)) - tick_size)
            risk = max(abs(entry_p - sl_p), 0.5 * float(at))
            stop_ticks = max(risk / max(tick_size, 1e-9), 1.0)
            out.append({
                "idx": idx,
                "ts": int(bars[idx]["time"]),
                "side": side,
                "gear": matched_info["gear"],
                "branch": matched_info["branch"],
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "stop_ticks": stop_ticks,
                "tick_size": tick_size,
            })
    return out


def simulate_gear_exits_net2t(
    sig: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    tf: str,
) -> tuple[float, float]:
    """返回该齿轮信号在 X-0 与严格因果 X-CH3 下的扣 2 tick 净 R。"""
    s_obj = {
        "side": int(sig["side"]),
        "entry_idx": int(sig["idx"]),
        "entry_ts": int(sig["ts"]),
        "entry_p": float(sig["entry_p"]),
        "sl_p": float(sig["sl_p"]),
        "risk": float(sig["risk"]),
        "stop_ticks": float(sig["stop_ticks"]),
        "tick_size": float(sig["tick_size"]),
        "micro_tf": tf if tf in core.TF_SECONDS else "1d",
    }
    res_x0 = core.simulate_exit_x2(s_obj, prep_micro, ds_micro, hold_bars_max=48)
    net2_x0 = float(res_x0["net_2tick_r"])

    # Strict causal X-CH3
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    A_m = prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]
    side = int(s_obj["side"])
    entry_idx = int(s_obj["entry_idx"])
    entry_p = float(s_obj["entry_p"])
    risk = float(s_obj["risk"])
    tick_size = float(s_obj["tick_size"])
    sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)
    best_fav = 0.0
    final_exit_p = entry_p

    end_idx = min(entry_idx + 9999, n_micro - 1)
    for cur_i in range(entry_idx + 1, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = float(O_m[cur_i]), float(H_m[cur_i]), float(L_m[cur_i]), float(C_m[cur_i])
        if (side == -1 and om >= sl_p) or (side == 1 and om <= sl_p):
            final_exit_p = om
            break
        if (side == -1 and hm >= sl_p) or (side == 1 and lm <= sl_p):
            final_exit_p = sl_p
            break
        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav
        bars_held = cur_i - entry_idx
        final_exit_p = cm
        if best_fav < 2.0 * risk and bars_held >= 48:
            break
        at_cur = A_m[cur_i]
        if best_fav >= 3.0 * risk and at_cur is not None and at_cur > 0:
            best_p = (entry_p - best_fav) if side == -1 else (entry_p + best_fav)
            cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
            sl_p = min(sl_p, cand_sl) if side == -1 else max(sl_p, cand_sl)

    pnl = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
    net2_ch3 = (pnl - 2.0 * tick_size) / risk if tick_size > 0 else (pnl / risk - 2.0 / s_obj["stop_ticks"])
    return net2_x0, float(net2_ch3)


# ==============================================================================
# 3. 轨迹向量（64 维）与基线 TC 计算
# ==============================================================================
def resolve_fast_and_carrier_ma(
    prep_micro: dict[str, Any],
    idx_m: int,
    side: int,
    gear: int | None = None,
) -> tuple[int, int]:
    """沿用 Run 73 / Run 74 的 resolve_fast_and_carrier_ma (gear=None 分支)。"""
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


def compute_base_tc(prep: dict[str, Any], idx: int, side: int, shift_lookahead: int = 0) -> float:
    """Run 73 / Run 74 的 5 根拐头集中度 TC 基线。"""
    n_bars = prep["n"]
    t = min(n_bars - 1, idx + shift_lookahead)
    C = prep["C"]
    c_t = float(C[t])
    dc_t = side * (c_t - float(C[t - 1])) if t >= 1 else 0.0
    denom_tc = 0.0
    for j in range(max(1, t - 4), t + 1):
        denom_tc += max(0.0, float(side * (float(C[j]) - float(C[j - 1]))))
    return float(max(0.0, float(dc_t)) / denom_tc) if denom_tc > 1e-12 else 0.0


def compute_single_trajectory_64d(
    prep: dict[str, Any],
    idx: int,
    pair: tuple[int, int],
    side: int,
    ch_stds: tuple[float, float, float, float],
    tick_size: float = 1.0,
    shift_lookahead: int = 0,
) -> np.ndarray | None:
    """在决策柱 t = min(n-1, idx + shift_lookahead) 因果计算单条 64 维标准化轨迹向量。
    顺序：[Zf(k=0..15), Zs(k=0..15), Sp(k=0..15), Dp(k=0..15)]。
    """
    n_bars = prep["n"]
    t = min(n_bars - 1, idx + shift_lookahead)
    f, s = pair
    lags = PAIR_LAGS[pair]
    if t < int(lags[15] + s):
        return None
    C = prep["C"]
    A = prep["A"]
    M = prep["M"]
    mf = M[f]
    ms = M[s]
    if A[t] is None or A[t] <= 0:
        return None
    at_t = max(float(A[t]), float(tick_size) * 1e-6)
    sf = math.sqrt(float(f))
    ss = math.sqrt(float(s))
    sd_zf, sd_zs, sd_sp, sd_dp = ch_stds

    vec = np.empty(64, dtype=np.float64)
    for k in range(16):
        u = int(t - int(lags[k]))
        if mf[u] is None or ms[u] is None:
            return None
        cu = float(C[u])
        c_uf = float(C[u - f])
        c_us = float(C[u - s])
        mf_u = float(mf[u])
        ms_u = float(ms[u])
        vec[k] = (side * (cu - c_uf) / (at_t * sf)) / sd_zf
        vec[16 + k] = (side * (cu - c_us) / (at_t * ss)) / sd_zs
        vec[32 + k] = (side * (mf_u - ms_u) / (at_t * ss)) / sd_sp
        vec[48 + k] = (side * (cu - mf_u) / (at_t * sf)) / sd_dp
    return vec


def get_rainbow_label(prep: dict[str, Any], idx: int, side: int) -> str:
    """彩虹排列：t 那根 MA35、MA60、MA120 顺势依次排列（做多 MA35 > MA60 > MA120，做空 MA35 < MA60 < MA120）记'有'，否则'没有'。"""
    M = prep["M"]
    m35 = M[35][idx]
    m60 = M[60][idx]
    m120 = M.get(120, [None] * prep["n"])[idx]
    if m35 is None or m60 is None or m120 is None:
        return "没有"
    if side > 0 and (m35 > m60 > m120):
        return "有"
    if side < 0 and (m35 < m60 < m120):
        return "有"
    return "没有"


def get_river_cn_label(prep: dict[str, Any], idx: int, side: int) -> str:
    """将 _compute_single_chart_river_state 的三态映射为 顺大河 / 中间 / 逆大河。"""
    st = _compute_single_chart_river_state(prep, idx, side)
    if st == "all_aligned_with_river":
        return "顺大河"
    if st == "counter_river_headwind":
        return "逆大河"
    return "中间"


def build_series_pair_arrays(
    prep: dict[str, Any],
    ch_stds: tuple[float, float, float, float],
    tick_size: float,
) -> dict[str, Any]:
    """预计算序列级一维数组，支持毫秒级批量构造任意索引集合的 64 维轨迹矩阵与 TC 基线。"""
    n = prep["n"]
    C = np.asarray(prep["C"], dtype=np.float64)
    H = np.asarray(prep["H"], dtype=np.float64)
    L = np.asarray(prep["L"], dtype=np.float64)
    A = np.asarray([float(x) if (x is not None and x > 0) else np.nan for x in prep["A"]], dtype=np.float64)
    valid = np.asarray(prep["valid"], dtype=bool)
    sd_zf, sd_zs, sd_sp, sd_dp = ch_stds

    # 预计算全序列多空 TC_5 基线
    dc = np.zeros(n, dtype=np.float64)
    if n > 1:
        dc[1:] = C[1:] - C[:-1]
    pos_dc = np.maximum(0.0, dc)
    neg_dc = np.maximum(0.0, -dc)
    denom_pos = np.zeros(n, dtype=np.float64)
    denom_neg = np.zeros(n, dtype=np.float64)
    for lag_j in range(5):
        if n > lag_j:
            denom_pos[lag_j:] += pos_dc[: n - lag_j]
            denom_neg[lag_j:] += neg_dc[: n - lag_j]
    tc_long = np.where(denom_pos > 1e-12, pos_dc / np.maximum(denom_pos, 1e-12), 0.0)
    tc_short = np.where(denom_neg > 1e-12, neg_dc / np.maximum(denom_neg, 1e-12), 0.0)

    pair_data: dict[tuple[int, int], dict[str, np.ndarray]] = {}
    for (f, s) in CAND_PAIRS:
        mf = np.asarray([float(x) if x is not None else np.nan for x in prep["M"][f]], dtype=np.float64)
        ms = np.asarray([float(x) if x is not None else np.nan for x in prep["M"][s]], dtype=np.float64)
        sf = math.sqrt(float(f))
        ss = math.sqrt(float(s))

        raw_zf = np.full(n, np.nan, dtype=np.float64)
        raw_zs = np.full(n, np.nan, dtype=np.float64)
        raw_sp = np.full(n, np.nan, dtype=np.float64)
        raw_dp = np.full(n, np.nan, dtype=np.float64)

        if n > f:
            raw_zf[f:] = (C[f:] - C[:-f]) / (sf * sd_zf)
            raw_dp[f - 1 :] = (C[f - 1 :] - mf[f - 1 :]) / (sf * sd_dp)
        if n > s:
            raw_zs[s:] = (C[s:] - C[:-s]) / (ss * sd_zs)
            raw_sp[s - 1 :] = (mf[s - 1 :] - ms[s - 1 :]) / (ss * sd_sp)

        pair_data[(f, s)] = {
            "raw_zf": raw_zf,
            "raw_zs": raw_zs,
            "raw_sp": raw_sp,
            "raw_dp": raw_dp,
            "mf": mf,
            "ms": ms,
        }

    return {
        "n": n,
        "C": C,
        "H": H,
        "L": L,
        "A": A,
        "valid": valid,
        "tick_size": tick_size,
        "tc_long": tc_long,
        "tc_short": tc_short,
        "pair_data": pair_data,
    }


def extract_batch_trajectories_64d(
    sp_arrs: dict[str, Any],
    pair: tuple[int, int],
    idxs: np.ndarray,
    sides: np.ndarray,
) -> np.ndarray:
    """对同一序列上已满足 idx >= PAIR_MIN_IDX[pair] 的索引数组 idxs 和方向数组 sides 批量提取 (M, 64) 轨迹矩阵。"""
    pd = sp_arrs["pair_data"][pair]
    lags = PAIR_LAGS[pair]
    U = idxs[:, None] - lags[None, :]  # (M, 16)
    at = np.maximum(sp_arrs["A"][idxs], sp_arrs["tick_size"] * 1e-6)
    scale = (sides.astype(np.float64) / at)[:, None]  # (M, 1)
    mat = np.concatenate(
        [
            pd["raw_zf"][U],
            pd["raw_zs"][U],
            pd["raw_sp"][U],
            pd["raw_dp"][U],
        ],
        axis=1,
    )
    return scale * mat


# ==============================================================================
# 4. 统计检验函数：精确 AUC、簇 Bootstrap AUC 及成对差检验、均值差簇 Bootstrap
# ==============================================================================
def calc_exact_auc(pos_vals: np.ndarray, ctrl_vals: np.ndarray) -> float:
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
        ranks[order[i:j]] = 0.5 * (i + 1 + j)
        i = j
    u_stat = np.sum(ranks[:n1]) - 0.5 * n1 * (n1 + 1)
    return float(u_stat / (n1 * n0))


def calc_within_stratum_merged_auc(
    pos_rows: list[dict[str, Any]],
    ctrl_rows: list[dict[str, Any]],
    feat_key: str,
    stratum_key: str = "series_key",
) -> dict[str, Any]:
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

    return {
        "valid_strata": valid_strata,
        "pos_covered": int(w_pos_sum),
        "within_auc_pos_weighted": round((w_pos_auc / w_pos_sum) if w_pos_sum > 0 else 0.5, 4),
        "within_auc_pair_weighted": round((w_pair_auc / w_pair_sum) if w_pair_sum > 0 else 0.5, 4),
        "strata_gt_05": dir_pos_cnt,
        "strata_lt_05": dir_neg_cnt,
    }


def cluster_bootstrap_auc_with_paired_ref(
    pos_rows: list[dict[str, Any]],
    ctrl_rows: list[dict[str, Any]],
    feat_key: str,
    ref_key: str = "Base_TC",
    n_boot: int = BOOTSTRAP_B,
    seed: int = RNG_SEED,
) -> dict[str, Any]:
    """按簇（品种根 × ISO周）Bootstrap 重抽样计算 AUC、Within-AUC，以及相对 ref_key (TC) 的成对差值 z。"""
    pos_vals = np.asarray([float(r[feat_key]) for r in pos_rows], dtype=np.float64)
    ctrl_vals = np.asarray([float(r[feat_key]) for r in ctrl_rows], dtype=np.float64)
    point_auc = calc_exact_auc(pos_vals, ctrl_vals)

    ref_pos_vals = np.asarray([float(r[ref_key]) for r in pos_rows], dtype=np.float64)
    ref_ctrl_vals = np.asarray([float(r[ref_key]) for r in ctrl_rows], dtype=np.float64)
    ref_point_auc = calc_exact_auc(ref_pos_vals, ref_ctrl_vals)

    within_info = calc_within_stratum_merged_auc(pos_rows, ctrl_rows, feat_key, stratum_key="series_key")
    within_auc = float(within_info["within_auc_pos_weighted"])

    all_clusters = sorted({str(r["cluster"]) for r in pos_rows} | {str(r["cluster"]) for r in ctrl_rows})
    c_to_idx = {c: i for i, c in enumerate(all_clusters)}
    n_clusters = len(all_clusters)

    pos_c_idx = np.asarray([c_to_idx[str(r["cluster"])] for r in pos_rows], dtype=np.int32)
    ctrl_c_idx = np.asarray([c_to_idx[str(r["cluster"])] for r in ctrl_rows], dtype=np.int32)

    # Pre-sort ctrl_vals for feat_key
    order_c = np.argsort(ctrl_vals, kind="mergesort")
    sv_c = ctrl_vals[order_c]
    ctrl_c_sorted = ctrl_c_idx[order_c]
    lt_idx = np.searchsorted(sv_c, pos_vals, side="left")
    le_idx = np.searchsorted(sv_c, pos_vals, side="right")

    # Pre-sort ctrl_vals for ref_key
    order_c_ref = np.argsort(ref_ctrl_vals, kind="mergesort")
    sv_c_ref = ref_ctrl_vals[order_c_ref]
    ctrl_c_sorted_ref = ctrl_c_idx[order_c_ref]
    lt_idx_ref = np.searchsorted(sv_c_ref, ref_pos_vals, side="left")
    le_idx_ref = np.searchsorted(sv_c_ref, ref_pos_vals, side="right")

    # Within-series kernels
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
    boot_ref = np.empty(n_boot, dtype=np.float64)
    boot_within = np.empty(n_boot, dtype=np.float64)
    prefix = np.empty(len(sv_c) + 1, dtype=np.float64)
    prefix[0] = 0.0
    prefix_ref = np.empty(len(sv_c_ref) + 1, dtype=np.float64)
    prefix_ref[0] = 0.0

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

        cw_sorted_ref = c_mult[ctrl_c_sorted_ref]
        np.cumsum(cw_sorted_ref, out=prefix_ref[1:])
        if w1_tot > 0.0 and w0_tot > 0.0:
            win_per_pos_ref = 0.5 * (prefix_ref[lt_idx_ref] + prefix_ref[le_idx_ref])
            boot_ref[b] = float(np.dot(pw, win_per_pos_ref) / (w1_tot * w0_tot))
        else:
            boot_ref[b] = 0.5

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
            w_sum += w1_s
            w_auc += w1_s * (win_s / (w1_s * w0_s))
        boot_within[b] = (w_auc / w_sum) if w_sum > 0.0 else 0.5

    se_pooled = float(np.std(boot_pooled, ddof=1))
    z_pooled = float((point_auc - 0.5) / se_pooled) if se_pooled > 1e-12 else 0.0

    se_within = float(np.std(boot_within, ddof=1))
    z_within = float((within_auc - 0.5) / se_within) if se_within > 1e-12 else 0.0

    diff_vs_ref = point_auc - ref_point_auc
    boot_diff = boot_pooled - boot_ref
    se_diff_ref = float(np.std(boot_diff, ddof=1))
    z_diff_ref = float(diff_vs_ref / se_diff_ref) if se_diff_ref > 1e-12 else 0.0

    return {
        "auc": round(point_auc, 4),
        "auc_minus_05": round(point_auc - 0.5, 4),
        "se_cluster": round(se_pooled, 4),
        "z_cluster": round(z_pooled, 3),
        "ci95_low": round(float(np.percentile(boot_pooled, 2.5)), 4),
        "ci95_high": round(float(np.percentile(boot_pooled, 97.5)), 4),
        "within_auc": round(within_auc, 4),
        "within_se_cluster": round(se_within, 4),
        "within_z_cluster": round(z_within, 3),
        "within_valid_strata": within_info["valid_strata"],
        "within_strata_gt_05": within_info["strata_gt_05"],
        "diff_vs_tc_auc": round(diff_vs_ref, 4),
        "se_diff_vs_tc": round(se_diff_ref, 4),
        "z_diff_vs_tc": round(z_diff_ref, 3),
        "pos_mean": round(float(np.mean(pos_vals)), 4),
        "pos_median": round(float(np.median(pos_vals)), 4),
        "ctrl_mean": round(float(np.mean(ctrl_vals)), 4),
        "ctrl_median": round(float(np.median(ctrl_vals)), 4),
    }


def cluster_bootstrap_mean_and_diff(
    vals_a: np.ndarray,
    clust_a: list[str],
    vals_b: np.ndarray | None = None,
    clust_b: list[str] | None = None,
    n_boot: int = BOOTSTRAP_B,
    seed: int = RNG_SEED,
) -> dict[str, float]:
    """按簇（品种 × ISO周）重抽样计算单组均值标准误，以及两组均值差 (A - B) 的标准误与 z 值。"""
    if len(vals_a) == 0:
        return {"mean_a": 0.0, "se_a": 0.0, "diff": 0.0, "se_diff": 0.0, "z_diff": 0.0}
    mean_a = float(np.mean(vals_a))

    if vals_b is None or clust_b is None or len(vals_b) == 0:
        all_c = sorted(set(clust_a))
        c_map = {c: i for i, c in enumerate(all_c)}
        nc = len(all_c)
        ca_idx = np.asarray([c_map[c] for c in clust_a], dtype=np.int32)
        sum_a_by_c = np.bincount(ca_idx, weights=vals_a, minlength=nc)
        cnt_a_by_c = np.bincount(ca_idx, minlength=nc).astype(np.float64)
        rng = np.random.default_rng(seed)
        draws = rng.integers(0, nc, size=(n_boot, nc))
        boot_m = np.empty(n_boot, dtype=np.float64)
        for b in range(n_boot):
            mult = np.bincount(draws[b], minlength=nc).astype(np.float64)
            denom = float(np.dot(mult, cnt_a_by_c))
            boot_m[b] = float(np.dot(mult, sum_a_by_c) / denom) if denom > 0 else mean_a
        se_a = float(np.std(boot_m, ddof=1))
        return {"mean_a": round(mean_a, 4), "se_a": round(se_a, 4), "diff": 0.0, "se_diff": 0.0, "z_diff": 0.0}

    mean_b = float(np.mean(vals_b))
    diff_ab = mean_a - mean_b
    all_c = sorted(set(clust_a) | set(clust_b))
    c_map = {c: i for i, c in enumerate(all_c)}
    nc = len(all_c)
    ca_idx = np.asarray([c_map[c] for c in clust_a], dtype=np.int32)
    cb_idx = np.asarray([c_map[c] for c in clust_b], dtype=np.int32)

    sum_a_by_c = np.bincount(ca_idx, weights=vals_a, minlength=nc)
    cnt_a_by_c = np.bincount(ca_idx, minlength=nc).astype(np.float64)
    sum_b_by_c = np.bincount(cb_idx, weights=vals_b, minlength=nc)
    cnt_b_by_c = np.bincount(cb_idx, minlength=nc).astype(np.float64)

    rng = np.random.default_rng(seed)
    boot_a = np.empty(n_boot, dtype=np.float64)
    boot_b = np.empty(n_boot, dtype=np.float64)
    for b in range(n_boot):
        drawn = rng.integers(0, nc, size=nc)
        mult = np.bincount(drawn, minlength=nc).astype(np.float64)
        da = float(np.dot(mult, cnt_a_by_c))
        db = float(np.dot(mult, cnt_b_by_c))
        boot_a[b] = float(np.dot(mult, sum_a_by_c) / da) if da > 0 else mean_a
        boot_b[b] = float(np.dot(mult, sum_b_by_c) / db) if db > 0 else mean_b

    se_a = float(np.std(boot_a, ddof=1))
    se_b = float(np.std(boot_b, ddof=1))
    boot_diff = boot_a - boot_b
    se_diff = float(np.std(boot_diff, ddof=1))
    z_diff = float(diff_ab / se_diff) if se_diff > 1e-12 else 0.0
    return {
        "mean_a": round(mean_a, 4),
        "se_a": round(se_a, 4),
        "mean_b": round(mean_b, 4),
        "se_b": round(se_b, 4),
        "diff": round(diff_ab, 4),
        "se_diff": round(se_diff, 4),
        "z_diff": round(z_diff, 3),
    }


# ==============================================================================
# 5. 批量打分器（支持留一波段事件 / 留一品种周精确剔除，M2 最近 5 条 & M1 单模板）
# ==============================================================================
def score_eval_points_exact(
    eval_points: list[dict[str, Any]],
    series_arrays_map: dict[str, dict[str, Any]],
    train_mat: np.ndarray,
    train_ev_ids: np.ndarray,
    train_clusters: np.ndarray,
    train_sym_roots: np.ndarray,
    train_pt_ts: np.ndarray,
    exclude_mode: str = "event_and_week",
    cand_pairs: tuple[tuple[int, int], ...] = CAND_PAIRS,
) -> dict[str, list[Any]]:
    """对 eval_points 中每个点 (series_key, idx, side, wave_event_id, cluster, sym_root, pt_ts)
    在 cand_pairs 上精确计算剔除同事件/同品种周训练样本后的 M2（最近5条负平均欧氏距离）与 M1（到均值模板负欧氏距离），
    并取 cand_pairs 中的最高分作为该 K 线的分数，同时记录最高分配对。
    """
    n_pts = len(eval_points)
    k_train = len(train_mat)
    tr_norm2 = np.sum(train_mat ** 2, axis=1)[None, :]  # (1, K)
    tr_sum_all = np.sum(train_mat, axis=0)  # (64,)

    # 按配对批量提取全部有效 eval_points 的 64 维向量
    n_cands = len(cand_pairs)
    pair_scores_m2 = np.full((n_pts, n_cands), -np.inf, dtype=np.float64)
    pair_scores_m1 = np.full((n_pts, n_cands), -np.inf, dtype=np.float64)

    # 先为每个 eval_point 预计算训练集中需要保留的布尔掩码 keep_mask (或分组索引)
    # 注意：相同 (wave_event_id, cluster, sym_root, pt_ts_bucket) 的点共享同一个 keep_mask
    # 为保证 100% 精确，按 chunk 计算距离矩阵 D (chunk_size, K) 后直接应用每行自己的 keep_mask
    for p_idx, pair in enumerate(cand_pairs):
        min_i = PAIR_MIN_IDX[pair]
        valid_pt_indices: list[int] = []
        vecs_list: list[np.ndarray] = []

        # 按 series_key 分组提取向量以利用矩阵化
        pts_by_sk: dict[str, list[int]] = defaultdict(list)
        for i, pt in enumerate(eval_points):
            if int(pt["idx"]) >= min_i:
                pts_by_sk[str(pt["series_key"])].append(i)

        for sk, p_indices in pts_by_sk.items():
            sp_arrs = series_arrays_map[sk]
            idxs_arr = np.asarray([int(eval_points[i]["idx"]) for i in p_indices], dtype=np.int32)
            sides_arr = np.asarray([int(eval_points[i]["side"]) for i in p_indices], dtype=np.int32)
            v_mat = extract_batch_trajectories_64d(sp_arrs, pair, idxs_arr, sides_arr)
            finite_mask = np.all(np.isfinite(v_mat), axis=1)
            if np.any(finite_mask):
                for loc_j in np.flatnonzero(finite_mask):
                    valid_pt_indices.append(p_indices[int(loc_j)])
                vecs_list.append(v_mat[finite_mask])

        if not valid_pt_indices:
            continue

        V_all = np.vstack(vecs_list)  # (M_valid, 64)
        m_valid = len(valid_pt_indices)
        chunk_sz = 2048

        for c_start in range(0, m_valid, chunk_sz):
            c_end = min(m_valid, c_start + chunk_sz)
            V_c = V_all[c_start:c_end]
            b_len = c_end - c_start
            ev_norm2 = np.sum(V_c ** 2, axis=1, keepdims=True)
            d2 = np.maximum(0.0, ev_norm2 + tr_norm2 - 2.0 * (V_c @ train_mat.T))  # (b_len, K)

            # 构造 (b_len, K) 的排除掩码
            excl = np.zeros((b_len, k_train), dtype=bool)
            for r_loc in range(b_len):
                pt = eval_points[valid_pt_indices[c_start + r_loc]]
                ev_id = int(pt.get("wave_event_id", -1))
                cl_str = str(pt["cluster"])
                if exclude_mode == "none":
                    pass
                elif exclude_mode == "week_only":
                    excl[r_loc] = (train_clusters == cl_str)
                else:
                    # 同时剔除同波段事件（含跨周期/跨周）与同品种×ISO周（含5天内任何正例）
                    m_ex = (train_clusters == cl_str)
                    if ev_id >= 0:
                        m_ex = m_ex | (train_ev_ids == ev_id)
                    else:
                        sr = str(pt["sym_root"])
                        pts_t = int(pt["pt_ts"])
                        m_ex = m_ex | ((train_sym_roots == sr) & (np.abs(train_pt_ts - pts_t) <= 5 * 86400))
                    excl[r_loc] = m_ex

            d2_masked = np.where(excl, np.inf, d2)
            top5_d2 = np.partition(d2_masked, 4, axis=1)[:, :5]
            scores_m2 = -np.mean(np.sqrt(np.maximum(0.0, top5_d2)), axis=1)

            # M1: 到剔除后剩余训练样本均值模板的负欧氏距离
            # sum_kept = tr_sum_all - excl @ train_mat
            excl_f = excl.astype(np.float64)
            n_kept = (k_train - np.sum(excl_f, axis=1, keepdims=True))  # (b_len, 1)
            centroids = (tr_sum_all[None, :] - (excl_f @ train_mat)) / np.maximum(n_kept, 1.0)
            scores_m1 = -np.sqrt(np.sum((V_c - centroids) ** 2, axis=1))

            for r_loc in range(b_len):
                orig_idx = valid_pt_indices[c_start + r_loc]
                pair_scores_m2[orig_idx, p_idx] = float(scores_m2[r_loc])
                pair_scores_m1[orig_idx, p_idx] = float(scores_m1[r_loc])

    best_idx_m2 = np.argmax(pair_scores_m2, axis=1)
    max_m2 = pair_scores_m2[np.arange(n_pts), best_idx_m2]
    best_pair_m2 = [PAIR_LABELS[cand_pairs[int(bi)]] for bi in best_idx_m2]

    best_idx_m1 = np.argmax(pair_scores_m1, axis=1)
    max_m1 = pair_scores_m1[np.arange(n_pts), best_idx_m1]
    best_pair_m1 = [PAIR_LABELS[cand_pairs[int(bi)]] for bi in best_idx_m1]

    return {
        "m2_score": [float(x) for x in max_m2],
        "m2_best_pair": best_pair_m2,
        "m2_pair_scores": pair_scores_m2,
        "m1_score": [float(x) for x in max_m1],
        "m1_best_pair": best_pair_m1,
    }


def compute_series_percentiles_for_samples(
    samples_to_rank: list[dict[str, Any]],
    series_arrays_map: dict[str, dict[str, Any]],
    train_mat: np.ndarray,
    train_ev_ids: np.ndarray,
    train_clusters: np.ndarray,
    score_field: str = "score_P1_M2",
    cand_pairs: tuple[tuple[int, int], ...] = CAND_PAIRS,
) -> list[float]:
    """计算每个正例（或 0015 外部测试样本）的留出分数在其所属序列全部背景 K 线中的精确百分位 (0~100)。
    背景 K 线在每个候选配对 (f, s) 上的方向取该配对慢线走势 Zs(lag=0) 的符号（与全历史扫描对称）。
    利用每个序列预计算的前 L=85 个最近邻索引与距离，O(1) 精确剔除同事件/同品种周训练轨迹。
    """
    k_train = len(train_mat)
    l_top = min(85, k_train)
    tr_norm2 = np.sum(train_mat ** 2, axis=1)[None, :]

    # 按 series_key 分组需要计算百分位的样本
    by_sk: dict[str, list[int]] = defaultdict(list)
    for i, s in enumerate(samples_to_rank):
        by_sk[str(s["series_key"])].append(i)

    out_pcts = [0.0] * len(samples_to_rank)

    for sk, s_indices in by_sk.items():
        sp_arrs = series_arrays_map[sk]
        n = sp_arrs["n"]
        valid_bar_mask = (
            sp_arrs["valid"]
            & (sp_arrs["H"] > sp_arrs["L"])
            & np.isfinite(sp_arrs["A"])
            & (sp_arrs["A"] >= sp_arrs["tick_size"] * 1e-6)
        )
        valid_bar_Mask_29 = valid_bar_mask.copy()
        valid_bar_Mask_29[: PAIR_MIN_IDX[(5, 10)]] = False
        bg_idxs = np.flatnonzero(valid_bar_Mask_29)
        if len(bg_idxs) == 0:
            continue

        # 为该序列每个配对预计算所有合格背景 K 线的前 l_top 个最近邻 (索引与距离)
        pair_bg_top: dict[tuple[int, int], tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        for pair in cand_pairs:
            min_i = PAIR_MIN_IDX[pair]
            sub_pos = np.flatnonzero(bg_idxs >= min_i)
            if len(sub_pos) == 0:
                continue
            b_idxs = bg_idxs[sub_pos]
            raw_zs = sp_arrs["pair_data"][pair]["raw_zs"][b_idxs]
            sides = np.where(raw_zs >= 0.0, 1, -1).astype(np.int32)
            v_mat = extract_batch_trajectories_64d(sp_arrs, pair, b_idxs, sides)
            fin_m = np.all(np.isfinite(v_mat), axis=1)
            if not np.any(fin_m):
                continue
            sub_pos = sub_pos[fin_m]
            v_mat = v_mat[fin_m]

            m_b = len(v_mat)
            top_idx_arr = np.empty((m_b, l_top), dtype=np.int32)
            top_dist_arr = np.empty((m_b, l_top), dtype=np.float64)
            chunk_sz = 2048
            for cs in range(0, m_b, chunk_sz):
                ce = min(m_b, cs + chunk_sz)
                vc = v_mat[cs:ce]
                d2 = np.maximum(0.0, np.sum(vc ** 2, axis=1, keepdims=True) + tr_norm2 - 2.0 * (vc @ train_mat.T))
                part_idx = np.argpartition(d2, l_top - 1, axis=1)[:, :l_top]
                row_a = np.arange(ce - cs)[:, None]
                part_d2 = d2[row_a, part_idx]
                ord_l = np.argsort(part_d2, axis=1)
                sorted_idx = part_idx[row_a, ord_l]
                sorted_d = np.sqrt(np.maximum(0.0, part_d2[row_a, ord_l]))
                top_idx_arr[cs:ce] = sorted_idx
                top_dist_arr[cs:ce] = sorted_d
            pair_bg_top[pair] = (sub_pos, top_idx_arr, top_dist_arr)

        # 按样本的排除集合 (wave_event_id, cluster) 分组计算背景分数分布
        by_excl: dict[tuple[int, str], list[int]] = defaultdict(list)
        for si in s_indices:
            samp = samples_to_rank[si]
            by_excl[(int(samp.get("wave_event_id", -1)), str(samp["cluster"]))].append(si)

        for (ev_id, cl_str), grp_si in by_excl.items():
            excl_mask = (train_clusters == cl_str)
            if ev_id >= 0:
                excl_mask = excl_mask | (train_ev_ids == ev_id)

            bg_max_score = np.full(len(bg_idxs), -np.inf, dtype=np.float64)
            for pair, (sub_pos, top_idx_arr, top_dist_arr) in pair_bg_top.items():
                valid_l = ~excl_mask[top_idx_arr]
                csum = np.cumsum(valid_l, axis=1)
                mask5 = valid_l & (csum <= 5)
                sc_p = -np.sum(np.where(mask5, top_dist_arr, 0.0), axis=1) / 5.0
                bg_max_score[sub_pos] = np.maximum(bg_max_score[sub_pos], sc_p)

            finite_bg = bg_max_score[np.isfinite(bg_max_score)]
            if len(finite_bg) == 0:
                continue
            for si in grp_si:
                s_val = float(samples_to_rank[si][score_field])
                pct = 100.0 * float(np.sum(finite_bg < s_val) + 0.5 * np.sum(finite_bg == s_val)) / float(len(finite_bg))
                out_pcts[si] = round(pct, 2)

    return out_pcts


# ==============================================================================
# 6. 锚定截断与负向变异自检（60 个正例）
# ==============================================================================
def run_causality_audit(
    series_store: dict[str, dict[str, Any]],
    pos_rows: list[dict[str, Any]],
    ch_stds: tuple[float, float, float, float],
) -> dict[str, Any]:
    checked = 0
    trunc_diffs = 0
    mut_caught = 0
    for r in pos_rows[:65]:
        if checked >= 60:
            break
        sk = str(r["series_key"])
        idx = int(r["idx"])
        side = int(r["side"])
        full_bars = series_store[sk]["bars"]
        full_prep = series_store[sk]["prep"]
        tick_sz = float(series_store[sk]["tick_size"])
        if idx + 1 >= len(full_bars):
            continue

        # 选该正例可用的最长配对
        chosen_pair = (5, 10)
        for p in reversed(CAND_PAIRS):
            if idx >= PAIR_MIN_IDX[p]:
                chosen_pair = p
                break

        v_full = compute_single_trajectory_64d(full_prep, idx, chosen_pair, side, ch_stds, tick_sz, shift_lookahead=0)
        if v_full is None:
            continue

        trunc_bars = full_bars[: idx + 1]
        trunc_prep = core.prepare_series(trunc_bars)
        v_trunc = compute_single_trajectory_64d(trunc_prep, idx, chosen_pair, side, ch_stds, tick_sz, shift_lookahead=0)

        checked += 1
        if v_trunc is None or float(np.max(np.abs(v_full - v_trunc))) > 1e-9:
            trunc_diffs += 1

        v_mut = compute_single_trajectory_64d(full_prep, idx, chosen_pair, side, ch_stds, tick_sz, shift_lookahead=1)
        if v_mut is not None and float(np.max(np.abs(v_full - v_mut))) > 1e-9:
            mut_caught += 1

    return {
        "checked": checked,
        "truncation_diffs": trunc_diffs,
        "negative_mutation_caught": mut_caught,
        "status": "PASS" if (checked == 60 and trunc_diffs == 0 and mut_caught == 60) else "FAIL",
    }


# ==============================================================================
# 7. 第二步：向前看 H = 2*s 根走势计算与全历史扫描
# ==============================================================================
def compute_forward_outcomes_for_events(
    events: list[dict[str, Any]],
    series_arrays_map: dict[str, dict[str, Any]],
) -> None:
    """原地为 events 列表中的每个事件补充 FwdZ, MFEz, MAEz, Seg_050 (及 Seg_025, Seg_100 参考)。
    每个事件需包含 series_key, idx, side, best_pair_tuple=(f, s)。
    """
    by_sk_s: dict[tuple[str, int], list[int]] = defaultdict(list)
    for i, ev in enumerate(events):
        s_per = int(ev["best_pair_tuple"][1])
        by_sk_s[(str(ev["series_key"]), s_per)].append(i)

    for (sk, s_per), ev_indices in by_sk_s.items():
        sp_arrs = series_arrays_map[sk]
        H_bars = 2 * s_per
        sqrt_h = math.sqrt(float(H_bars))
        sqrt_s = math.sqrt(float(s_per))
        idxs = np.asarray([int(events[i]["idx"]) for i in ev_indices], dtype=np.int32)
        sides = np.asarray([int(events[i]["side"]) for i in ev_indices], dtype=np.float64)

        c0 = sp_arrs["C"][idxs]
        at0 = np.maximum(sp_arrs["A"][idxs], sp_arrs["tick_size"] * 1e-6)
        c_end = sp_arrs["C"][idxs + H_bars]
        fwd_z = sides * (c_end - c0) / (at0 * sqrt_h)

        J = np.arange(1, H_bars + 1, dtype=np.int32)[None, :]
        F_idx = idxs[:, None] + J  # (M, H)
        H_mat = sp_arrs["H"][F_idx]
        L_mat = sp_arrs["L"][F_idx]

        fav_mat = np.where(sides[:, None] > 0, H_mat - c0[:, None], c0[:, None] - L_mat)
        adv_mat = np.where(sides[:, None] > 0, c0[:, None] - L_mat, H_mat - c0[:, None])

        mfe_z = np.maximum(0.0, np.max(fav_mat, axis=1)) / (at0 * sqrt_h)
        mae_z = np.maximum(0.0, np.max(adv_mat, axis=1)) / (at0 * sqrt_h)

        seg_res: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        for u_lbl, u_mult in (("050", 0.5), ("025", 0.25), ("100", 1.0)):
            U_vec = (u_mult * sqrt_s * at0)[:, None]
            hit_fav = fav_mat >= U_vec
            hit_adv = adv_mat >= U_vec
            first_fav = np.where(np.any(hit_fav, axis=1), np.argmax(hit_fav, axis=1), H_bars + 999)
            first_adv = np.where(np.any(hit_adv, axis=1), np.argmax(hit_adv, axis=1), H_bars + 999)
            win_arr = (first_fav < first_adv).astype(np.float64)
            loss_arr = ((first_adv < H_bars) & (first_adv <= first_fav)).astype(np.float64)
            none_arr = ((first_fav >= H_bars) & (first_adv >= H_bars)).astype(np.float64)
            seg_res[u_lbl] = (win_arr, loss_arr, none_arr)

        for loc_k, ev_i in enumerate(ev_indices):
            ev = events[ev_i]
            ev["FwdZ"] = float(fwd_z[loc_k])
            ev["FwdZ_gt0"] = 1.0 if float(fwd_z[loc_k]) > 0.0 else 0.0
            ev["MFEz"] = float(mfe_z[loc_k])
            ev["MAEz"] = float(mae_z[loc_k])
            for u_lbl in ("050", "025", "100"):
                ev[f"Seg_{u_lbl}"] = float(seg_res[u_lbl][0][loc_k])
                ev[f"SegLoss_{u_lbl}"] = float(seg_res[u_lbl][1][loc_k])
                ev[f"SegNone_{u_lbl}"] = float(seg_res[u_lbl][2][loc_k])


def summarize_step2_group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            "count": 0,
            "Seg_050": 0.0,
            "SegLoss_050": 0.0,
            "SegNone_050": 0.0,
            "Seg_025": 0.0,
            "Seg_100": 0.0,
            "FwdZ_mean": 0.0,
            "FwdZ_median": 0.0,
            "FwdZ_gt0_share": 0.0,
            "MFEz_mean": 0.0,
            "MAEz_mean": 0.0,
        }
    fwd_z = np.asarray([float(r["FwdZ"]) for r in rows], dtype=np.float64)
    mfe_z = np.asarray([float(r["MFEz"]) for r in rows], dtype=np.float64)
    mae_z = np.asarray([float(r["MAEz"]) for r in rows], dtype=np.float64)
    seg_050 = np.asarray([float(r["Seg_050"]) for r in rows], dtype=np.float64)
    loss_050 = np.asarray([float(r["SegLoss_050"]) for r in rows], dtype=np.float64)
    none_050 = np.asarray([float(r["SegNone_050"]) for r in rows], dtype=np.float64)
    seg_025 = np.asarray([float(r["Seg_025"]) for r in rows], dtype=np.float64)
    seg_100 = np.asarray([float(r["Seg_100"]) for r in rows], dtype=np.float64)

    return {
        "count": len(rows),
        "Seg_050": round(float(np.mean(seg_050)), 4),
        "SegLoss_050": round(float(np.mean(loss_050)), 4),
        "SegNone_050": round(float(np.mean(none_050)), 4),
        "Seg_025": round(float(np.mean(seg_025)), 4),
        "Seg_100": round(float(np.mean(seg_100)), 4),
        "FwdZ_mean": round(float(np.mean(fwd_z)), 4),
        "FwdZ_median": round(float(np.median(fwd_z)), 4),
        "FwdZ_gt0_share": round(float(np.mean(fwd_z > 0.0)), 4),
        "FwdZ_gt0_pct": round(float(np.mean(fwd_z > 0.0)) * 100.0, 2),
        "MFEz_mean": round(float(np.mean(mfe_z)), 4),
        "MAEz_mean": round(float(np.mean(mae_z)), 4),
    }


def main() -> None:
    t0 = time.time()

    # 0. 校验 live_monitor/config.json 未改动
    cfg_sha = hashlib.sha256(LIVE_CONFIG_PATH.read_bytes()).hexdigest()[:12]
    assert cfg_sha == "a3fb45951b97", f"live_monitor/config.json hash changed: {cfg_sha}"

    # 1. 读取 STR-V2-0012 全部 354 个样本文件，提取 328 个有效正例
    all_0012_files = sorted(SAMPLES_0012_DIR.glob("S-*.json"))
    total_0012_files = len(all_0012_files)
    deleted_0012_files = 0
    active_0012_files = 0
    no_point_0012: list[str] = []
    raw_pos_0012: list[dict[str, Any]] = []

    for f in all_0012_files:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("deleted"):
            deleted_0012_files += 1
            continue
        active_0012_files += 1
        sid = f"STR-V2-0012/{d['id']}"
        mjt = d.get("main_judgment_time")
        direction = d.get("direction")
        if mjt is None or direction not in ("long", "short"):
            no_point_0012.append(sid)
            continue
        side = 1 if direction == "long" else -1
        segs = d.get("ma_segments") or []
        drawn_ps = sorted({int(seg["period"]) for seg in segs if seg.get("period") is not None})
        raw_pos_0012.append({
            "sample_id": sid,
            "short_id": str(d["id"]),
            "contract_id": str(d["contract_id"]),
            "tf": str(d["timeframe"]),
            "side": side,
            "pt_ts": int(mjt),
            "drawn_periods": drawn_ps,
            "snapshot_path": str(d.get("snapshot_path") or ""),
            "dataset_id": str(d.get("dataset_id") or ""),
        })

    # 2. 加载 STR-V2-0012 正例对应的 K 线序列并构建 series_store
    series_store: dict[str, dict[str, Any]] = {}
    pos_rows_328: list[dict[str, Any]] = []

    for rp in raw_pos_0012:
        cid = rp["contract_id"]
        tf = rp["tf"]
        pt_ts = rp["pt_ts"]
        sym_root = normalize_symbol_root(cid)
        tick_sz = float(core.get_symbol_tick(sym_root) or 1.0)

        abars = load_adapter_bars(cid, tf)
        ats = [int(b["time"]) for b in abars]
        aidx = bisect.bisect_left(ats, pt_ts)
        if aidx < len(ats) and ats[aidx] == pt_ts:
            sk = f"{cid}__{tf}__adapter"
            if sk not in series_store:
                prep = core.prepare_series(abars, include_long_mas=True)
                core.ensure_long_mas(prep, (120, 168, 300))
                series_store[sk] = {
                    "cid": cid,
                    "sym_root": sym_root,
                    "tf": tf,
                    "tick_size": tick_sz,
                    "bars": abars,
                    "prep": prep,
                    "pos_indices": set(),
                }
            idx = aidx
        else:
            sbars = load_frozen_snapshot_bars(rp["snapshot_path"])
            sts = [int(b["time"]) for b in sbars]
            sidx = bisect.bisect_left(sts, pt_ts)
            assert sidx < len(sts) and sts[sidx] == pt_ts, f"Bar not found for {rp['sample_id']}"
            sk = f"{cid}__{tf}__snap__{rp['dataset_id']}"
            if sk not in series_store:
                prep = core.prepare_series(sbars, include_long_mas=True)
                core.ensure_long_mas(prep, (120, 168, 300))
                series_store[sk] = {
                    "cid": cid,
                    "sym_root": sym_root,
                    "tf": tf,
                    "tick_size": tick_sz,
                    "bars": sbars,
                    "prep": prep,
                    "pos_indices": set(),
                }
            idx = sidx

        series_store[sk]["pos_indices"].add(idx)
        prep_s = series_store[sk]["prep"]
        iso_wk = get_iso_week_str(pt_ts)
        cluster_key = f"{sym_root}__{iso_wk}"
        event_key_wk = f"{sym_root}__{rp['side']}__{iso_wk}"

        pos_rows_328.append({
            **rp,
            "sym_root": sym_root,
            "iso_week": iso_wk,
            "cluster": cluster_key,
            "event_key_wk": event_key_wk,
            "series_key": sk,
            "idx": idx,
            "ma60_ready": not M_is_missing_60(prep_s["M"], idx),
            "Base_TC": compute_base_tc(prep_s, idx, rp["side"]),
        })

    # 3. 分配 5 天波段事件编号 wave_event_id（同品种根、同方向、间隔 <= 5 天算一个）
    by_sym_side: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for r in sorted(pos_rows_328, key=lambda x: (x["pt_ts"], x["sample_id"])):
        by_sym_side[(str(r["sym_root"]), int(r["side"]))].append(r)

    wave_event_counter = 0
    for _, rlist in sorted(by_sym_side.items()):
        last_t: int | None = None
        for r in rlist:
            if last_t is None or (int(r["pt_ts"]) - last_t) > 5 * 86400:
                wave_event_counter += 1
            r["wave_event_id"] = wave_event_counter
            last_t = int(r["pt_ts"])

    # 4. 一次算定训练序列背景 K 线的 4 通道标准差（过滤一字板 H==L 与 ATR < tick_size 的极端失真 K 线）
    zf_bg_list: list[np.ndarray] = []
    zs_bg_list: list[np.ndarray] = []
    sp_bg_list: list[np.ndarray] = []
    dp_bg_list: list[np.ndarray] = []
    bg_bar_pair_count = 0

    for sk in sorted(series_store.keys()):
        s_info = series_store[sk]
        prep = s_info["prep"]
        tick_sz = float(s_info["tick_size"])
        n = prep["n"]
        C = np.asarray(prep["C"], dtype=np.float64)
        H = np.asarray(prep["H"], dtype=np.float64)
        L = np.asarray(prep["L"], dtype=np.float64)
        A = np.asarray([float(x) if (x is not None and x >= tick_sz) else np.nan for x in prep["A"]], dtype=np.float64)
        valid = np.asarray(prep["valid"], dtype=bool)
        for (f, s) in CAND_PAIRS:
            if n <= s:
                continue
            mf = np.asarray([float(x) if x is not None else np.nan for x in prep["M"][f]], dtype=np.float64)
            ms = np.asarray([float(x) if x is not None else np.nan for x in prep["M"][s]], dtype=np.float64)
            idx_a = np.arange(s, n, dtype=np.int32)
            mask = valid[idx_a] & (H[idx_a] > L[idx_a]) & np.isfinite(A[idx_a]) & np.isfinite(mf[idx_a]) & np.isfinite(ms[idx_a])
            idx_a = idx_a[mask]
            if len(idx_a) == 0:
                continue
            at = A[idx_a]
            zf_bg_list.append((C[idx_a] - C[idx_a - f]) / (at * math.sqrt(float(f))))
            zs_bg_list.append((C[idx_a] - C[idx_a - s]) / (at * math.sqrt(float(s))))
            sp_bg_list.append((mf[idx_a] - ms[idx_a]) / (at * math.sqrt(float(s))))
            dp_bg_list.append((C[idx_a] - mf[idx_a]) / (at * math.sqrt(float(f))))
            bg_bar_pair_count += len(idx_a)

    sd_zf = float(np.std(np.concatenate(zf_bg_list)))
    sd_zs = float(np.std(np.concatenate(zs_bg_list)))
    sd_sp = float(np.std(np.concatenate(sp_bg_list)))
    sd_dp = float(np.std(np.concatenate(dp_bg_list)))
    ch_stds = (sd_zf, sd_zs, sd_sp, sd_dp)

    # 预计算所有训练序列的一维辅助数组
    series_arrays_map: dict[str, dict[str, Any]] = {}
    for sk, s_info in series_store.items():
        series_arrays_map[sk] = build_series_pair_arrays(s_info["prep"], ch_stds, float(s_info["tick_size"]))

    # 5. 构建 P1, P2, P3 训练集轨迹矩阵
    p1_drawn_counts: dict[str, int] = {PAIR_LABELS[p]: 0 for p in CAND_PAIRS}
    p1_valid_counts: dict[str, int] = {PAIR_LABELS[p]: 0 for p in CAND_PAIRS}
    p1_no_drawn_samples: list[dict[str, Any]] = []
    p1_no_lookback_samples: list[dict[str, Any]] = []

    p1_vecs: list[np.ndarray] = []
    p1_meta: list[dict[str, Any]] = []

    p2_vecs: list[np.ndarray] = []
    p2_meta: list[dict[str, Any]] = []
    p2_counts: dict[str, int] = {PAIR_LABELS[p]: 0 for p in CAND_PAIRS}

    p3_vecs: list[np.ndarray] = []
    p3_meta: list[dict[str, Any]] = []

    for r in pos_rows_328:
        sk = str(r["series_key"])
        prep = series_store[sk]["prep"]
        tick_sz = float(series_store[sk]["tick_size"])
        idx = int(r["idx"])
        side = int(r["side"])
        ps = set(r["drawn_periods"])

        # P1: ma_segments 里 f 和 s 都画了的候选配对
        drawn_cands = [p for p in CAND_PAIRS if p[0] in ps and p[1] in ps]
        for p in drawn_cands:
            p1_drawn_counts[PAIR_LABELS[p]] += 1
        valid_cands: list[tuple[int, int]] = []
        for p in drawn_cands:
            v = compute_single_trajectory_64d(prep, idx, p, side, ch_stds, tick_sz)
            if v is not None and np.all(np.isfinite(v)):
                valid_cands.append(p)
                p1_valid_counts[PAIR_LABELS[p]] += 1
                p1_vecs.append(v)
                p1_meta.append({
                    "sample_id": r["sample_id"],
                    "pair": PAIR_LABELS[p],
                    "wave_event_id": int(r["wave_event_id"]),
                    "cluster": str(r["cluster"]),
                    "sym_root": str(r["sym_root"]),
                    "pt_ts": int(r["pt_ts"]),
                })
        if not drawn_cands:
            p1_no_drawn_samples.append({
                "sample_id": r["sample_id"],
                "contract_id": r["contract_id"],
                "tf": r["tf"],
                "drawn_periods": r["drawn_periods"],
                "reason": "no_candidate_pair_drawn_in_ma_segments",
            })
        elif not valid_cands:
            p1_no_lookback_samples.append({
                "sample_id": r["sample_id"],
                "contract_id": r["contract_id"],
                "tf": r["tf"],
                "idx": idx,
                "drawn_periods": r["drawn_periods"],
                "reason": "drawn_pair_insufficient_2s_lookback_bars",
            })

        # P2: resolve_fast_and_carrier_ma (gear=None)
        p_fast, p_car = resolve_fast_and_carrier_ma(prep, idx, side, gear=None)
        p2_pair = (p_fast, p_car)
        v2 = compute_single_trajectory_64d(prep, idx, p2_pair, side, ch_stds, tick_sz)
        if v2 is None:
            # 若上市初期不足 2*s 根，回退至可计算的更短候选配对
            for fb_p in ((10, 20), (5, 10)):
                v2 = compute_single_trajectory_64d(prep, idx, fb_p, side, ch_stds, tick_sz)
                if v2 is not None:
                    p2_pair = fb_p
                    break
        if v2 is not None and np.all(np.isfinite(v2)):
            p2_counts[PAIR_LABELS[p2_pair]] += 1
            p2_vecs.append(v2)
            p2_meta.append({
                "sample_id": r["sample_id"],
                "pair": PAIR_LABELS[p2_pair],
                "wave_event_id": int(r["wave_event_id"]),
                "cluster": str(r["cluster"]),
                "sym_root": str(r["sym_root"]),
                "pt_ts": int(r["pt_ts"]),
            })

        # P3: 全程只用 5/10 这一对
        v3 = compute_single_trajectory_64d(prep, idx, (5, 10), side, ch_stds, tick_sz)
        if v3 is not None and np.all(np.isfinite(v3)):
            p3_vecs.append(v3)
            p3_meta.append({
                "sample_id": r["sample_id"],
                "pair": "MA5/MA10",
                "wave_event_id": int(r["wave_event_id"]),
                "cluster": str(r["cluster"]),
                "sym_root": str(r["sym_root"]),
                "pt_ts": int(r["pt_ts"]),
            })

    p1_train_mat = np.vstack(p1_vecs)
    p1_ev_ids = np.asarray([m["wave_event_id"] for m in p1_meta], dtype=np.int32)
    p1_clusters = np.asarray([m["cluster"] for m in p1_meta])
    p1_sym_roots = np.asarray([m["sym_root"] for m in p1_meta])
    p1_pt_ts = np.asarray([m["pt_ts"] for m in p1_meta], dtype=np.int64)

    p2_train_mat = np.vstack(p2_vecs)
    p2_ev_ids = np.asarray([m["wave_event_id"] for m in p2_meta], dtype=np.int32)
    p2_clusters = np.asarray([m["cluster"] for m in p2_meta])
    p2_sym_roots = np.asarray([m["sym_root"] for m in p2_meta])
    p2_pt_ts = np.asarray([m["pt_ts"] for m in p2_meta], dtype=np.int64)

    p3_train_mat = np.vstack(p3_vecs)
    p3_ev_ids = np.asarray([m["wave_event_id"] for m in p3_meta], dtype=np.int32)
    p3_clusters = np.asarray([m["cluster"] for m in p3_meta])
    p3_sym_roots = np.asarray([m["sym_root"] for m in p3_meta])
    p3_pt_ts = np.asarray([m["pt_ts"] for m in p3_meta], dtype=np.int64)

    # 6. 读取 STR-V2-0015 外部测试点（不进训练，只打分）
    ext_0015_rows: list[dict[str, Any]] = []
    for f in sorted(SAMPLES_0015_DIR.glob("S-*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        pbs = d.get("pullback_end_points") or []
        if not pbs:
            continue
        is_del = bool(d.get("deleted", False))
        sid = f"STR-V2-0015/{d['id']}"
        cid = str(d["contract_id"])
        tf = str(d["timeframe"])
        sym_root = normalize_symbol_root(cid)
        tick_sz = float(core.get_symbol_tick(sym_root) or 1.0)
        dir_str = str(d.get("direction") or d.get("evolution_direction") or "long")
        side = 1 if dir_str in ("long", "up") else -1
        segs = d.get("ma_segments") or []
        drawn_ps = sorted({int(seg["period"]) for seg in segs if seg.get("period") is not None})

        abars = load_adapter_bars(cid, tf)
        ats = [int(b["time"]) for b in abars]
        sk = f"{cid}__{tf}__adapter"
        if sk not in series_store:
            prep = core.prepare_series(abars, include_long_mas=True)
            core.ensure_long_mas(prep, (120, 168, 300))
            series_store[sk] = {
                "cid": cid,
                "sym_root": sym_root,
                "tf": tf,
                "tick_size": tick_sz,
                "bars": abars,
                "prep": prep,
                "pos_indices": set(),
            }
            series_arrays_map[sk] = build_series_pair_arrays(prep, ch_stds, tick_sz)

        for pt_i, pb in enumerate(pbs, start=1):
            pt_ts = int(pb["time"])
            aidx = bisect.bisect_left(ats, pt_ts)
            if not (aidx < len(ats) and ats[aidx] == pt_ts):
                continue
            iso_wk = get_iso_week_str(pt_ts)
            ext_0015_rows.append({
                "sample_id": sid,
                "point_label": f"{sid}#P{pt_i}" if len(pbs) > 1 else sid,
                "deleted": is_del,
                "contract_id": cid,
                "sym_root": sym_root,
                "tf": tf,
                "side": side,
                "pt_ts": pt_ts,
                "iso_week": iso_wk,
                "cluster": f"{sym_root}__{iso_wk}",
                "series_key": sk,
                "idx": aidx,
                "drawn_periods": drawn_ps,
                "wave_event_id": -1,
                "Base_TC": compute_base_tc(series_store[sk]["prep"], aidx, side),
            })

    # 7. 构建第一步的对照组（同合约同周期三档齿轮信号 + 同序列随机 K，与 Run 74 完全一致）
    pos_strict_326 = [r for r in pos_rows_328 if r["ma60_ready"]]
    gear_rows: list[dict[str, Any]] = []
    gear_excluded_near_pos = 0
    rand_rows: list[dict[str, Any]] = []
    rng_ctrl = np.random.default_rng(RNG_SEED)

    pos_cnt_by_sk: dict[str, int] = defaultdict(int)
    for r in pos_strict_326:
        pos_cnt_by_sk[str(r["series_key"])] += 1

    for sk in sorted(series_store.keys()):
        if pos_cnt_by_sk.get(sk, 0) == 0:
            continue
        s_info = series_store[sk]
        cid = s_info["cid"]
        sym_root = s_info["sym_root"]
        tf = s_info["tf"]
        bars = s_info["bars"]
        prep = s_info["prep"]
        tick_sz = float(s_info["tick_size"])
        pos_idxs = sorted(s_info["pos_indices"])

        def _near_pos(bar_i: int) -> bool:
            return any(abs(bar_i - pi) <= 3 for pi in pos_idxs)

        raw_gears = scan_gear_signals_on_series(prep, bars, tick_sz)
        for gs in raw_gears:
            gi = int(gs["idx"])
            if _near_pos(gi):
                gear_excluded_near_pos += 1
                continue
            gts = int(gs["ts"])
            iso_wk = get_iso_week_str(gts)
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
                "wave_event_id": -1,
                "Base_TC": compute_base_tc(prep, gi, int(gs["side"])),
            })

        M = prep["M"]
        A = prep["A"]
        valid_cand_idxs: list[int] = []
        for bi in range(65, prep["n"]):
            if not prep["valid"][bi] or M_is_missing_60(M, bi):
                continue
            if A[bi] is None or A[bi] <= 0 or _near_pos(bi):
                continue
            valid_cand_idxs.append(bi)

        if valid_cand_idxs:
            n_target = min(len(valid_cand_idxs), RAND_K_PER_POS * pos_cnt_by_sk[sk])
            chosen_idxs = rng_ctrl.choice(valid_cand_idxs, size=n_target, replace=False)
            for bi in sorted(int(x) for x in chosen_idxs):
                bts = int(bars[bi]["time"])
                iso_wk = get_iso_week_str(bts)
                m60_now = float(M[60][bi])
                m60_prev = float(M[60][bi - 1])
                r_side = 1 if m60_now >= m60_prev else -1
                rand_rows.append({
                    "contract_id": cid,
                    "sym_root": sym_root,
                    "tf": tf,
                    "series_key": sk,
                    "idx": bi,
                    "pt_ts": bts,
                    "side": r_side,
                    "iso_week": iso_wk,
                    "cluster": f"{sym_root}__{iso_wk}",
                    "wave_event_id": -1,
                    "Base_TC": compute_base_tc(prep, bi, r_side),
                })

    # 8. 第一步：对正例、齿轮信号、随机 K、以及 0015 外部测试点计算 P1+M2, P1+M1, P2+M2, P3+M2 留出分数
    # 说明：正例与对照统一剔除同波段事件（同品种5天内）及同品种同ISO周的全部训练轨迹
    for target_list in (pos_rows_328, gear_rows, rand_rows, ext_0015_rows):
        res_p1 = score_eval_points_exact(
            target_list,
            series_arrays_map,
            p1_train_mat,
            p1_ev_ids,
            p1_clusters,
            p1_sym_roots,
            p1_pt_ts,
            exclude_mode="event_and_week",
            cand_pairs=CAND_PAIRS,
        )
        res_p2 = score_eval_points_exact(
            target_list,
            series_arrays_map,
            p2_train_mat,
            p2_ev_ids,
            p2_clusters,
            p2_sym_roots,
            p2_pt_ts,
            exclude_mode="event_and_week",
            cand_pairs=CAND_PAIRS,
        )
        res_p3 = score_eval_points_exact(
            target_list,
            series_arrays_map,
            p3_train_mat,
            p3_ev_ids,
            p3_clusters,
            p3_sym_roots,
            p3_pt_ts,
            exclude_mode="event_and_week",
            cand_pairs=((5, 10),),
        )
        for i, item in enumerate(target_list):
            item["score_P1_M2"] = res_p1["m2_score"][i]
            item["best_pair_P1_M2"] = res_p1["m2_best_pair"][i]
            item["score_P1_M1"] = res_p1["m1_score"][i]
            item["best_pair_P1_M1"] = res_p1["m1_best_pair"][i]
            item["score_P2_M2"] = res_p2["m2_score"][i]
            item["best_pair_P2_M2"] = res_p2["m2_best_pair"][i]
            item["score_P3_M2"] = res_p3["m2_score"][i]
            item["best_pair_P3_M2"] = res_p3["m2_best_pair"][i]

    # 计算 328 个正例与 0015 外部测试点各自在本序列全部背景 K 线中的百分位
    pos_pcts = compute_series_percentiles_for_samples(
        pos_rows_328, series_arrays_map, p1_train_mat, p1_ev_ids, p1_clusters, score_field="score_P1_M2"
    )
    pos_pcts_p3 = compute_series_percentiles_for_samples(
        pos_rows_328, series_arrays_map, p3_train_mat, p3_ev_ids, p3_clusters, score_field="score_P3_M2", cand_pairs=((5, 10),)
    )
    for i, r in enumerate(pos_rows_328):
        r["pct_in_series_P1_M2"] = pos_pcts[i]
        r["pct_in_series_P3_M2"] = pos_pcts_p3[i]

    ext_pcts = compute_series_percentiles_for_samples(
        ext_0015_rows, series_arrays_map, p1_train_mat, p1_ev_ids, p1_clusters, score_field="score_P1_M2"
    )
    ext_pcts_p3 = compute_series_percentiles_for_samples(
        ext_0015_rows, series_arrays_map, p3_train_mat, p3_ev_ids, p3_clusters, score_field="score_P3_M2", cand_pairs=((5, 10),)
    )
    for i, r in enumerate(ext_0015_rows):
        r["pct_in_series_P1_M2"] = ext_pcts[i]
        r["pct_in_series_P3_M2"] = ext_pcts_p3[i]

    # 同步更新 pos_strict_326 引用
    pos_strict_326 = [r for r in pos_rows_328 if r["ma60_ready"]]

    # 按波段事件去重（128 个 5d 波段事件）与按品种×方向×ISO周去重（149 个周事件）
    events_by_5d: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in pos_strict_326:
        events_by_5d[int(r["wave_event_id"])].append(r)
    pos_dedup_5d: list[dict[str, Any]] = []
    for ev_id in sorted(events_by_5d.keys()):
        grp = sorted(
            events_by_5d[ev_id],
            key=lambda x: (TF_ORDER.index(x["tf"]) if x["tf"] in TF_ORDER else 99, x["pt_ts"], x["sample_id"]),
        )
        rep = dict(grp[len(grp) // 2])
        for mk in ("score_P1_M2", "score_P1_M1", "score_P2_M2", "score_P3_M2", "Base_TC"):
            rep[f"{mk}__ev_mean"] = float(np.mean([float(g[mk]) for g in grp]))
        pos_dedup_5d.append(rep)

    events_by_wk: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in pos_strict_326:
        events_by_wk[str(r["event_key_wk"])].append(r)
    pos_dedup_wk: list[dict[str, Any]] = []
    for ev_k in sorted(events_by_wk.keys()):
        grp = sorted(
            events_by_wk[ev_k],
            key=lambda x: (TF_ORDER.index(x["tf"]) if x["tf"] in TF_ORDER else 99, x["pt_ts"], x["sample_id"]),
        )
        rep = dict(grp[len(grp) // 2])
        for mk in ("score_P1_M2", "score_P1_M1", "score_P2_M2", "score_P3_M2", "Base_TC"):
            rep[f"{mk}__ev_mean"] = float(np.mean([float(g[mk]) for g in grp]))
        pos_dedup_wk.append(rep)

    # 9. 第一步 5 个版本（P1+M2, P1+M1, P2+M2, P3+M2, Base_TC）的统计汇总与分层一致性
    STEP1_MODELS = [
        ("score_P1_M2", "P1+M2 (主版本：所画配对 + 最近5条欧氏距离)"),
        ("score_P1_M1", "P1+M1 (对照：所画配对 + 单一平均模板距离)"),
        ("score_P2_M2", "P2+M2 (对照：单一固定回踩配对 + 最近5条距离)"),
        ("score_P3_M2", "P3+M2 (对照：全程只用 5/10 这一对 + 最近5条距离)"),
        ("Base_TC", "Base_TC (基线：Run 74 单根 5 周期拐头集中度)"),
    ]

    # 按周期、按品种分层计算
    all_syms_step1 = sorted({str(r["sym_root"]) for r in pos_strict_326})
    tfs_step1 = [tf for tf in TF_ORDER if any(r["tf"] == tf for r in pos_strict_326)]

    def _build_step1_strata(field: str, keys: list[str]) -> list[dict[str, Any]]:
        p_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
        g_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
        r_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for x in pos_strict_326:
            p_map[str(x[field])].append(x)
        for x in gear_rows:
            g_map[str(x[field])].append(x)
        for x in rand_rows:
            r_map[str(x[field])].append(x)
        out_s: list[dict[str, Any]] = []
        for k in keys:
            pl, gl, rl = p_map[k], g_map.get(k, []), r_map.get(k, [])
            m_dict: dict[str, Any] = {}
            for m_key, _ in STEP1_MODELS:
                pv = np.asarray([float(x[m_key]) for x in pl], dtype=np.float64)
                gv = np.asarray([float(x[m_key]) for x in gl], dtype=np.float64)
                rv = np.asarray([float(x[m_key]) for x in rl], dtype=np.float64)
                m_dict[m_key] = {
                    "auc_gear": round(calc_exact_auc(pv, gv), 4) if len(gv) else None,
                    "auc_rand": round(calc_exact_auc(pv, rv), 4) if len(rl) else None,
                    "pos_median": round(float(np.median(pv)), 4),
                    "gear_median": round(float(np.median(gv)), 4) if len(gv) else None,
                }
            out_s.append({
                "stratum": k,
                "n_pos": len(pl),
                "n_gear": len(gl),
                "n_rand": len(rl),
                "models": m_dict,
            })
        return out_s

    step1_by_tf = _build_step1_strata("tf", tfs_step1)
    step1_by_sym = _build_step1_strata("sym_root", all_syms_step1)

    step1_summary: dict[str, Any] = {}
    for m_key, m_label in STEP1_MODELS:
        vs_gear = cluster_bootstrap_auc_with_paired_ref(pos_strict_326, gear_rows, m_key, ref_key="Base_TC")
        vs_rand = cluster_bootstrap_auc_with_paired_ref(pos_strict_326, rand_rows, m_key, ref_key="Base_TC")
        vs_gear_all328 = cluster_bootstrap_auc_with_paired_ref(pos_rows_328, gear_rows, m_key, ref_key="Base_TC")
        vs_gear_dedup5d = cluster_bootstrap_auc_with_paired_ref(pos_dedup_5d, gear_rows, m_key, ref_key="Base_TC")
        vs_gear_dedupwk = cluster_bootstrap_auc_with_paired_ref(pos_dedup_wk, gear_rows, m_key, ref_key="Base_TC")

        tf_aucs = [s["models"][m_key]["auc_gear"] for s in step1_by_tf if s["models"][m_key]["auc_gear"] is not None]
        sym_aucs = [s["models"][m_key]["auc_gear"] for s in step1_by_sym if s["models"][m_key]["auc_gear"] is not None]
        tf_gt05 = sum(1 for a in tf_aucs if a > 0.5)
        sym_gt05 = sum(1 for a in sym_aucs if a > 0.5)
        tf_ratio = tf_gt05 / max(1, len(tf_aucs))
        sym_ratio = sym_gt05 / max(1, len(sym_aucs))

        pass_auc_070 = vs_gear["auc"] >= 0.70 and vs_gear["z_cluster"] >= 2.0
        pass_dir_80 = (tf_ratio >= 0.80) and (sym_ratio >= 0.80)
        pass_beat_tc = (vs_gear["diff_vs_tc_auc"] > 0.0 and vs_gear["z_diff_vs_tc"] >= 2.0) if m_key != "Base_TC" else False
        passed_all = bool(pass_auc_070 and pass_dir_80 and pass_beat_tc)

        step1_summary[m_key] = {
            "model_key": m_key,
            "label": m_label,
            "vs_gear": vs_gear,
            "vs_random_k": vs_rand,
            "vs_gear_all328_auc": vs_gear_all328["auc"],
            "vs_gear_all328_z": vs_gear_all328["z_cluster"],
            "vs_gear_dedup_5d_rep_auc": vs_gear_dedup5d["auc"],
            "vs_gear_dedup_5d_rep_z": vs_gear_dedup5d["z_cluster"],
            "vs_gear_dedup_wk_rep_auc": vs_gear_dedupwk["auc"],
            "vs_gear_dedup_wk_rep_z": vs_gear_dedupwk["z_cluster"],
            "tf_gt_05_count": tf_gt05,
            "tf_total": len(tf_aucs),
            "tf_consistency_ratio": round(tf_ratio, 4),
            "tf_consistency_pct": round(tf_ratio * 100.0, 2),
            "sym_gt_05_count": sym_gt05,
            "sym_total": len(sym_aucs),
            "sym_consistency_ratio": round(sym_ratio, 4),
            "sym_consistency_pct": round(sym_ratio * 100.0, 2),
            "gate_auc_ge_070_and_z_ge_2": pass_auc_070,
            "gate_dir_consistency_ge_80pct": pass_dir_80,
            "gate_beat_tc_z_ge_2": pass_beat_tc,
            "passed_step1_gate": passed_all,
        }

    # 正例在本序列全部背景 K 里的百分位统计
    pct_arr_328 = np.asarray([float(r["pct_in_series_P1_M2"]) for r in pos_rows_328], dtype=np.float64)
    pct_arr_326 = np.asarray([float(r["pct_in_series_P1_M2"]) for r in pos_strict_326], dtype=np.float64)
    pos_series_percentile_stats = {
        "n_all_328": len(pct_arr_328),
        "median_pct_328": round(float(np.median(pct_arr_328)), 2),
        "mean_pct_328": round(float(np.mean(pct_arr_328)), 2),
        "share_ge_80pct_328": round(float(np.mean(pct_arr_328 >= 80.0)), 4),
        "share_ge_80pct_328_pct": round(float(np.mean(pct_arr_328 >= 80.0)) * 100.0, 2),
        "share_ge_90pct_328": round(float(np.mean(pct_arr_328 >= 90.0)), 4),
        "share_ge_90pct_328_pct": round(float(np.mean(pct_arr_328 >= 90.0)) * 100.0, 2),
        "q20_score_328": round(float(np.percentile([r["score_P1_M2"] for r in pos_rows_328], 20.0)), 4),
        "n_strict_326": len(pct_arr_326),
        "median_pct_326": round(float(np.median(pct_arr_326)), 2),
        "mean_pct_326": round(float(np.mean(pct_arr_326)), 2),
        "share_ge_80pct_326": round(float(np.mean(pct_arr_326 >= 80.0)), 4),
        "share_ge_80pct_326_pct": round(float(np.mean(pct_arr_326 >= 80.0)) * 100.0, 2),
        "share_ge_90pct_326": round(float(np.mean(pct_arr_326 >= 90.0)), 4),
        "share_ge_90pct_326_pct": round(float(np.mean(pct_arr_326 >= 90.0)) * 100.0, 2),
        "q20_score_326": round(float(np.percentile([r["score_P1_M2"] for r in pos_strict_326], 20.0)), 4),
    }

    # 外部测试：STR-V2-0015 样本点汇总（7 个有效点 + 1 个已删除样本点说明）
    ext_active_7 = [r for r in ext_0015_rows if not r["deleted"]]
    ext_pct_arr = np.asarray([float(r["pct_in_series_P1_M2"]) for r in ext_active_7], dtype=np.float64)
    ext_0015_summary = {
        "active_points_count": len(ext_active_7),
        "all_points_including_deleted_s0367": len(ext_0015_rows),
        "median_pct_active_7": round(float(np.median(ext_pct_arr)), 2),
        "mean_pct_active_7": round(float(np.mean(ext_pct_arr)), 2),
        "share_ge_80pct_active_7": round(float(np.mean(ext_pct_arr >= 80.0)), 4),
        "share_ge_80pct_active_7_pct": round(float(np.mean(ext_pct_arr >= 80.0)) * 100.0, 2),
        "share_ge_90pct_active_7": round(float(np.mean(ext_pct_arr >= 90.0)), 4),
        "share_ge_90pct_active_7_pct": round(float(np.mean(ext_pct_arr >= 90.0)) * 100.0, 2),
        "points": [
            {
                "point_label": r["point_label"],
                "sample_id": r["sample_id"],
                "deleted": r["deleted"],
                "contract_id": r["contract_id"],
                "tf": r["tf"],
                "pt_ts": r["pt_ts"],
                "time_utc": dt.datetime.fromtimestamp(int(r["pt_ts"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                "score_P1_M2": round(float(r["score_P1_M2"]), 4),
                "best_pair_P1_M2": r["best_pair_P1_M2"],
                "pct_in_series": round(float(r["pct_in_series_P1_M2"]), 2),
                "Base_TC": round(float(r["Base_TC"]), 4),
            }
            for r in ext_0015_rows
        ],
    }

    # ZPJ 指定的 22 个样本单独成表（其中 S-0381 有 2 个标记点，均列出）
    pos_by_sid = {r["sample_id"]: r for r in pos_rows_328}
    ext_by_sid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in ext_active_7:
        ext_by_sid[r["sample_id"]].append(r)

    zpj_22_table: list[dict[str, Any]] = []
    for sid in ZPJ_22_SAMPLES:
        if sid in pos_by_sid:
            r = pos_by_sid[sid]
            zpj_22_table.append({
                "sample_id": sid,
                "point_label": sid,
                "contract_id": r["contract_id"],
                "tf": r["tf"],
                "time_utc": dt.datetime.fromtimestamp(int(r["pt_ts"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                "drawn_periods": r["drawn_periods"],
                "score_P1_M2": round(float(r["score_P1_M2"]), 4),
                "best_pair_P1_M2": r["best_pair_P1_M2"],
                "pct_in_series": round(float(r["pct_in_series_P1_M2"]), 2),
                "Base_TC": round(float(r["Base_TC"]), 4),
            })
        elif sid in ext_by_sid:
            for r in ext_by_sid[sid]:
                zpj_22_table.append({
                    "sample_id": sid,
                    "point_label": r["point_label"],
                    "contract_id": r["contract_id"],
                    "tf": r["tf"],
                    "time_utc": dt.datetime.fromtimestamp(int(r["pt_ts"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                    "drawn_periods": r["drawn_periods"],
                    "score_P1_M2": round(float(r["score_P1_M2"]), 4),
                    "best_pair_P1_M2": r["best_pair_P1_M2"],
                    "pct_in_series": round(float(r["pct_in_series_P1_M2"]), 2),
                    "Base_TC": round(float(r["Base_TC"]), 4),
                })

    # ==============================================================================
    # 10. 第二步：像的位置，后面走成什么样（全历史 15 品种 × 14 周期扫描，5 个版本全报 + 趋势背景分层）
    # ==============================================================================
    # 5 个版本的门槛锁死：第一步留出正例分数各自的第 20 百分位
    STEP2_VERSIONS = [
        ("P1_M2", "P1+M2 (主：所画配对 + 最近5条距离)", "score_P1_M2"),
        ("P1_M1", "P1+M1 (对照：所画配对 + 单一平均模板)", "score_P1_M1"),
        ("P2_M2", "P2+M2 (对照：单一固定回踩配对 + 最近5条距离)", "score_P2_M2"),
        ("P3_M2", "P3+M2 (对照：全程只用 5/10 这一对 + 最近5条距离)", "score_P3_M2"),
        ("Base_TC", "Base_TC (基线：单根 5 周期拐头集中度)", "Base_TC"),
    ]
    thr_by_ver: dict[str, float] = {
        vk: float(np.percentile([float(r[sf]) for r in pos_rows_328], 20.0))
        for vk, _, sf in STEP2_VERSIONS
    }
    thr_similar = thr_by_ver["P1_M2"]

    # 构建必须剔除的 (品种根, ISO周) 集合：任何正例同品种、同 ISO 周及前后各一周
    excluded_sym_weeks: set[tuple[str, str]] = set()
    for r in pos_rows_328:
        sr = str(r["sym_root"])
        for wk_s in get_adjacent_iso_weeks(int(r["pt_ts"])):
            excluded_sym_weeks.add((sr, wk_s))
    for r in ext_active_7:
        sr = str(r["sym_root"])
        for wk_s in get_adjacent_iso_weeks(int(r["pt_ts"])):
            excluded_sym_weeks.add((sr, wk_s))

    # 预计算全训练集范数与模板
    tr_norm2_p1 = np.sum(p1_train_mat ** 2, axis=1)[None, :]
    tr_norm2_p2 = np.sum(p2_train_mat ** 2, axis=1)[None, :]
    tr_norm2_p3 = np.sum(p3_train_mat ** 2, axis=1)[None, :]
    mean_tpl_p1 = np.mean(p1_train_mat, axis=0)
    mean_tpl_p1_norm2 = float(np.sum(mean_tpl_p1 ** 2))

    step2_series_arrays: dict[str, dict[str, Any]] = {}

    # 5 个版本的事件容器
    ver_events: dict[str, dict[str, list[dict[str, Any]]]] = {
        vk: {
            "a": [],
            "b": [],
            "c": [],
            "gear_co": [],
            "gear_no": [],
        }
        for vk, _, _ in STEP2_VERSIONS
    }
    events_a_per_pair: list[dict[str, Any]] = []  # P1+M2 参考口径：各配对独立跨过门槛，s 根冷却
    all_c_pool_for_quintiles: list[dict[str, Any]] = []  # P1+M2 用于按分数五等分 Q1~Q5 的状态 c 样本池

    rng_step2_map: dict[str, np.random.Generator] = {
        vk: np.random.default_rng(RNG_SEED + 76 + idx_v * 100)
        for idx_v, (vk, _, _) in enumerate(STEP2_VERSIONS)
    }
    total_scanned_bars = 0
    total_kept_bars_after_week_excl = 0

    for sym_code, cn_name, _ in core.UNIVERSE_INSTRUMENTS:
        cid = f"tianqin:KQ.i@{sym_code}"
        tick_sz = float(core.get_symbol_tick(sym_code) or 1.0)
        for tf in TF_ORDER:
            bars = load_adapter_bars(cid, tf)
            if len(bars) < 80:
                continue
            sk_s2 = f"{cid}__{tf}__step2"
            prep = core.prepare_series(bars, include_long_mas=True)
            core.ensure_long_mas(prep, (120, 168, 300))
            sp_arrs = build_series_pair_arrays(prep, ch_stds, tick_sz)
            step2_series_arrays[sk_s2] = sp_arrs

            n = prep["n"]
            total_scanned_bars += n
            ts_arr = np.asarray([int(b["time"]) for b in bars], dtype=np.int64)
            wk_list = [get_iso_week_str(int(t_v)) for t_v in ts_arr]
            not_excl_wk = np.asarray([(sym_code, w_s) not in excluded_sym_weeks for w_s in wk_list], dtype=bool)

            base_valid = (
                sp_arrs["valid"]
                & (sp_arrs["H"] > sp_arrs["L"])
                & np.isfinite(sp_arrs["A"])
                & (sp_arrs["A"] >= tick_sz)
            )
            total_kept_bars_after_week_excl += int(np.sum(base_valid & not_excl_wk))

            # 计算该序列上 4 个候选配对在所有合格 K 线上的 P1_M2, P1_M1, P2_M2, P3_M2(仅p_i==0), Base_TC 分数与方向
            pair_sc_p1m2 = np.full((n, 4), -np.inf, dtype=np.float64)
            pair_sc_p1m1 = np.full((n, 4), -np.inf, dtype=np.float64)
            pair_sc_p2m2 = np.full((n, 4), -np.inf, dtype=np.float64)
            pair_sc_p3m2 = np.full((n, 4), -np.inf, dtype=np.float64)
            pair_sc_tc = np.full((n, 4), -np.inf, dtype=np.float64)
            pair_side_full = np.zeros((n, 4), dtype=np.int32)
            pair_sp_pos = np.zeros((n, 4), dtype=bool)

            need_score_bar = base_valid & (not_excl_wk | np.roll(not_excl_wk, -1))
            tc_long_arr = sp_arrs["tc_long"]
            tc_short_arr = sp_arrs["tc_short"]

            for p_i, pair in enumerate(CAND_PAIRS):
                f_p, s_p = pair
                min_i = PAIR_MIN_IDX[pair]
                max_i = n - 2 * s_p - 1
                if max_i < min_i:
                    continue
                pd = sp_arrs["pair_data"][pair]
                cand_mask = need_score_bar.copy()
                cand_mask[:min_i] = False
                cand_mask[max_i + 1 :] = False
                b_idxs = np.flatnonzero(cand_mask)
                if len(b_idxs) == 0:
                    continue

                raw_zs_b = pd["raw_zs"][b_idxs]
                raw_sp_b = pd["raw_sp"][b_idxs]
                sides_b = np.where(raw_zs_b > 0.0, 1, np.where(raw_zs_b < 0.0, -1, 0)).astype(np.int32)
                nz = sides_b != 0
                if not np.any(nz):
                    continue
                b_idxs = b_idxs[nz]
                sides_b = sides_b[nz]
                raw_sp_b = raw_sp_b[nz]

                v_mat = extract_batch_trajectories_64d(sp_arrs, pair, b_idxs, sides_b)
                fin_m = np.all(np.isfinite(v_mat), axis=1)
                if not np.any(fin_m):
                    continue
                b_idxs = b_idxs[fin_m]
                sides_b = sides_b[fin_m]
                raw_sp_b = raw_sp_b[fin_m]
                v_mat = v_mat[fin_m]

                m_b = len(b_idxs)
                sc_p1m2 = np.empty(m_b, dtype=np.float64)
                sc_p1m1 = np.empty(m_b, dtype=np.float64)
                sc_p2m2 = np.empty(m_b, dtype=np.float64)
                sc_p3m2 = np.empty(m_b, dtype=np.float64) if p_i == 0 else None

                chunk_sz = 3072
                for cs in range(0, m_b, chunk_sz):
                    ce = min(m_b, cs + chunk_sz)
                    vc = v_mat[cs:ce]
                    vc_n2 = np.sum(vc ** 2, axis=1, keepdims=True)

                    # P1+M2
                    d2_1 = np.maximum(0.0, vc_n2 + tr_norm2_p1 - 2.0 * (vc @ p1_train_mat.T))
                    top5_1 = np.partition(d2_1, 4, axis=1)[:, :5]
                    sc_p1m2[cs:ce] = -np.mean(np.sqrt(np.maximum(0.0, top5_1)), axis=1)

                    # P1+M1
                    d2_m1 = np.maximum(0.0, vc_n2[:, 0] + mean_tpl_p1_norm2 - 2.0 * (vc @ mean_tpl_p1))
                    sc_p1m1[cs:ce] = -np.sqrt(d2_m1)

                    # P2+M2
                    d2_2 = np.maximum(0.0, vc_n2 + tr_norm2_p2 - 2.0 * (vc @ p2_train_mat.T))
                    top5_2 = np.partition(d2_2, 4, axis=1)[:, :5]
                    sc_p2m2[cs:ce] = -np.mean(np.sqrt(np.maximum(0.0, top5_2)), axis=1)

                    # P3+M2 (only for 5/10, i.e., p_i == 0)
                    if p_i == 0 and sc_p3m2 is not None:
                        d2_3 = np.maximum(0.0, vc_n2 + tr_norm2_p3 - 2.0 * (vc @ p3_train_mat.T))
                        top5_3 = np.partition(d2_3, 4, axis=1)[:, :5]
                        sc_p3m2[cs:ce] = -np.mean(np.sqrt(np.maximum(0.0, top5_3)), axis=1)

                pair_sc_p1m2[b_idxs, p_i] = sc_p1m2
                pair_sc_p1m1[b_idxs, p_i] = sc_p1m1
                pair_sc_p2m2[b_idxs, p_i] = sc_p2m2
                if p_i == 0 and sc_p3m2 is not None:
                    pair_sc_p3m2[b_idxs, 0] = sc_p3m2
                pair_sc_tc[b_idxs, p_i] = np.where(sides_b > 0, tc_long_arr[b_idxs], tc_short_arr[b_idxs])
                pair_side_full[b_idxs, p_i] = sides_b
                pair_sp_pos[b_idxs, p_i] = (sides_b * raw_sp_b) > 0.0

            # 先扫描本序列的三档齿轮信号并预计算 X-0 / X-CH3 净 R（所有版本共用同一批齿轮信号）
            raw_gears_s2 = scan_gear_signals_on_series(prep, bars, tick_sz)
            valid_gears_s2: list[dict[str, Any]] = []
            for gs in raw_gears_s2:
                gi = int(gs["idx"])
                if not not_excl_wk[gi]:
                    continue
                g_side = int(gs["side"])
                # 计算该齿轮信号在 5 个版本下的分数与最高分配对
                g_sc_map: dict[str, tuple[float, tuple[int, int]]] = {
                    vk: (-np.inf, (10, 20)) for vk, _, _ in STEP2_VERSIONS
                }
                for p_i, pair in enumerate(CAND_PAIRS):
                    if gi >= PAIR_MIN_IDX[pair] and gi + 2 * pair[1] < n:
                        vec_g = compute_single_trajectory_64d(prep, gi, pair, g_side, ch_stds, tick_sz)
                        if vec_g is not None and np.all(np.isfinite(vec_g)):
                            vn2 = float(np.sum(vec_g ** 2))
                            # P1_M2
                            d2_1 = np.maximum(0.0, vn2 + tr_norm2_p1[0] - 2.0 * (vec_g @ p1_train_mat.T))
                            sc1 = -float(np.mean(np.sqrt(np.maximum(0.0, np.partition(d2_1, 4)[:5]))))
                            if sc1 > g_sc_map["P1_M2"][0]:
                                g_sc_map["P1_M2"] = (sc1, pair)
                            # P1_M1
                            sc_m1 = -math.sqrt(max(0.0, vn2 + mean_tpl_p1_norm2 - 2.0 * float(vec_g @ mean_tpl_p1)))
                            if sc_m1 > g_sc_map["P1_M1"][0]:
                                g_sc_map["P1_M1"] = (sc_m1, pair)
                            # P2_M2
                            d2_2 = np.maximum(0.0, vn2 + tr_norm2_p2[0] - 2.0 * (vec_g @ p2_train_mat.T))
                            sc2 = -float(np.mean(np.sqrt(np.maximum(0.0, np.partition(d2_2, 4)[:5]))))
                            if sc2 > g_sc_map["P2_M2"][0]:
                                g_sc_map["P2_M2"] = (sc2, pair)
                            # P3_M2 (only 5/10)
                            if p_i == 0:
                                d2_3 = np.maximum(0.0, vn2 + tr_norm2_p3[0] - 2.0 * (vec_g @ p3_train_mat.T))
                                sc3 = -float(np.mean(np.sqrt(np.maximum(0.0, np.partition(d2_3, 4)[:5]))))
                                g_sc_map["P3_M2"] = (sc3, (5, 10))
                                # Base_TC uses (5, 10)
                                sc_tc = float(tc_long_arr[gi] if g_side > 0 else tc_short_arr[gi])
                                g_sc_map["Base_TC"] = (sc_tc, (5, 10))

                if not np.isfinite(g_sc_map["P1_M2"][0]):
                    continue
                net2_x0, net2_ch3 = simulate_gear_exits_net2t(gs, prep, bars, tf)
                rb_lbl = get_rainbow_label(prep, gi, g_side)
                rv_lbl = get_river_cn_label(prep, gi, g_side)
                valid_gears_s2.append({
                    "gs": gs,
                    "idx": gi,
                    "pt_ts": int(gs["ts"]),
                    "iso_week": wk_list[gi],
                    "cluster": f"{sym_code}__{wk_list[gi]}",
                    "side": g_side,
                    "rainbow": rb_lbl,
                    "river": rv_lbl,
                    "net2_x0": net2_x0,
                    "net2_ch3": net2_ch3,
                    "ver_scores": g_sc_map,
                })

            # 对 5 个版本分别提取 a, b, c 事件及齿轮重合记录
            ver_pair_mats = {
                "P1_M2": pair_sc_p1m2,
                "P1_M1": pair_sc_p1m1,
                "P2_M2": pair_sc_p2m2,
                "P3_M2": pair_sc_p3m2,
                "Base_TC": pair_sc_tc,
            }

            for vk, _, _ in STEP2_VERSIONS:
                p_mat = ver_pair_mats[vk]
                thr_v = thr_by_ver[vk]
                rng_v = rng_step2_map[vk]

                if vk in ("P3_M2", "Base_TC"):
                    best_p_idx = np.zeros(n, dtype=np.int32)
                    bar_max_score = p_mat[:, 0]
                    bar_best_side = pair_side_full[:, 0]
                else:
                    best_p_idx = np.argmax(p_mat, axis=1)
                    bar_max_score = p_mat[np.arange(n), best_p_idx]
                    bar_best_side = pair_side_full[np.arange(n), best_p_idx]

                last_trig_by_pair = [-999999] * 4
                a_idxs_v: list[int] = []
                a_count_by_pair_side: Counter[tuple[int, int]] = Counter()

                for bi in range(PAIR_MIN_IDX[(5, 10)] + 1, n - 20):
                    if not not_excl_wk[bi]:
                        continue
                    sc_now = bar_max_score[bi]
                    sc_prev = bar_max_score[bi - 1]
                    if not (np.isfinite(sc_now) and np.isfinite(sc_prev)):
                        continue
                    if sc_prev < thr_v and sc_now >= thr_v:
                        pi = int(best_p_idx[bi])
                        f_p, s_p = CAND_PAIRS[pi]
                        if bi + 2 * s_p >= n:
                            continue
                        if bi - last_trig_by_pair[pi] <= s_p:
                            continue
                        last_trig_by_pair[pi] = bi
                        s_side = int(bar_best_side[bi])
                        a_idxs_v.append(bi)
                        a_count_by_pair_side[(pi, s_side)] += 1
                        ver_events[vk]["a"].append({
                            "series_key": sk_s2,
                            "sym_root": sym_code,
                            "tf": tf,
                            "idx": bi,
                            "pt_ts": int(ts_arr[bi]),
                            "iso_week": wk_list[bi],
                            "cluster": f"{sym_code}__{wk_list[bi]}",
                            "side": s_side,
                            "score": float(sc_now),
                            "best_pair": PAIR_LABELS[CAND_PAIRS[pi]],
                            "best_pair_tuple": CAND_PAIRS[pi],
                            "rainbow": get_rainbow_label(prep, bi, s_side),
                            "river": get_river_cn_label(prep, bi, s_side),
                        })

                # 对照组 c：同序列、同配对、同方向、Sp>0 & Zs>0 的随机 K
                for (pi, s_side), n_a_needed in sorted(a_count_by_pair_side.items()):
                    pair = CAND_PAIRS[pi]
                    f_p, s_p = pair
                    c_mask = (
                        not_excl_wk
                        & np.isfinite(p_mat[:, pi])
                        & (pair_side_full[:, pi] == s_side)
                        & pair_sp_pos[:, pi]
                    )
                    c_mask[n - 2 * s_p :] = False
                    cand_c_idxs = np.flatnonzero(c_mask)
                    if len(cand_c_idxs) == 0:
                        continue
                    n_draw_c = min(len(cand_c_idxs), n_a_needed)
                    chosen_c = rng_v.choice(cand_c_idxs, size=n_draw_c, replace=False)
                    for c_bi in sorted(int(x) for x in chosen_c):
                        ev_c = {
                            "series_key": sk_s2,
                            "sym_root": sym_code,
                            "tf": tf,
                            "idx": c_bi,
                            "pt_ts": int(ts_arr[c_bi]),
                            "iso_week": wk_list[c_bi],
                            "cluster": f"{sym_code}__{wk_list[c_bi]}",
                            "side": s_side,
                            "score": float(p_mat[c_bi, pi]),
                            "best_pair": PAIR_LABELS[pair],
                            "best_pair_tuple": pair,
                            "rainbow": get_rainbow_label(prep, c_bi, s_side),
                            "river": get_river_cn_label(prep, c_bi, s_side),
                        }
                        ver_events[vk]["c"].append(ev_c)
                        if vk == "P1_M2":
                            all_c_pool_for_quintiles.append(ev_c)

                # 对照组 b 及齿轮重合记录
                for vg_item in valid_gears_s2:
                    sc_g, pair_g = vg_item["ver_scores"][vk]
                    if not np.isfinite(sc_g):
                        continue
                    gi = vg_item["idx"]
                    if sc_g < thr_v:
                        ver_events[vk]["b"].append({
                            "series_key": sk_s2,
                            "sym_root": sym_code,
                            "tf": tf,
                            "idx": gi,
                            "pt_ts": vg_item["pt_ts"],
                            "iso_week": vg_item["iso_week"],
                            "cluster": vg_item["cluster"],
                            "side": vg_item["side"],
                            "score": float(sc_g),
                            "best_pair": PAIR_LABELS[pair_g],
                            "best_pair_tuple": pair_g,
                            "rainbow": vg_item["rainbow"],
                            "river": vg_item["river"],
                        })
                    coincide_a = any(abs(gi - ai) <= 3 for ai in a_idxs_v)
                    g_rec = {
                        "sym_root": sym_code,
                        "tf": tf,
                        "idx": gi,
                        "pt_ts": vg_item["pt_ts"],
                        "cluster": vg_item["cluster"],
                        "score": float(sc_g),
                        "coincide_a": coincide_a,
                        "net2_x0": vg_item["net2_x0"],
                        "net2_ch3": vg_item["net2_ch3"],
                    }
                    if coincide_a:
                        ver_events[vk]["gear_co"].append(g_rec)
                    else:
                        ver_events[vk]["gear_no"].append(g_rec)

            # (A2) P1+M2 参考口径：每个配对各自独立从下往上穿过门槛，之后 s 根内不重复计
            for pi, pair in enumerate(CAND_PAIRS):
                f_p, s_p = pair
                last_t_p = -999999
                for bi in range(PAIR_MIN_IDX[pair] + 1, n - 2 * s_p):
                    if not not_excl_wk[bi]:
                        continue
                    sc_now = pair_sc_p1m2[bi, pi]
                    sc_prev = pair_sc_p1m2[bi - 1, pi]
                    if sc_prev < thr_similar and sc_now >= thr_similar:
                        if bi - last_t_p <= s_p:
                            continue
                        last_t_p = bi
                        s_side_pp = int(pair_side_full[bi, pi])
                        events_a_per_pair.append({
                            "series_key": sk_s2,
                            "sym_root": sym_code,
                            "tf": tf,
                            "idx": bi,
                            "pt_ts": int(ts_arr[bi]),
                            "iso_week": wk_list[bi],
                            "cluster": f"{sym_code}__{wk_list[bi]}",
                            "side": s_side_pp,
                            "score": float(sc_now),
                            "best_pair": PAIR_LABELS[pair],
                            "best_pair_tuple": pair,
                            "rainbow": get_rainbow_label(prep, bi, s_side_pp),
                            "river": get_river_cn_label(prep, bi, s_side_pp),
                        })

    # 批量计算全部 5 个版本 a, b, c 以及 P1_M2 a_per_pair 的向前 H = 2*s 根走势指标
    for vk, _, _ in STEP2_VERSIONS:
        for grp_k in ("a", "b", "c"):
            compute_forward_outcomes_for_events(ver_events[vk][grp_k], step2_series_arrays)
    compute_forward_outcomes_for_events(events_a_per_pair, step2_series_arrays)

    events_a = ver_events["P1_M2"]["a"]
    events_b_gear = ver_events["P1_M2"]["b"]
    events_c_rand = ver_events["P1_M2"]["c"]
    gear_coincide_rows = ver_events["P1_M2"]["gear_co"]
    gear_non_coincide_rows = ver_events["P1_M2"]["gear_no"]

    # 向量化多指标簇 Bootstrap 比较器（一次重抽样同时算完 7 个走势指标）
    def _compare_two_event_groups(grp1: list[dict[str, Any]], grp2: list[dict[str, Any]]) -> dict[str, Any]:
        metrics = ("Seg_050", "Seg_025", "Seg_100", "FwdZ", "FwdZ_gt0", "MFEz", "MAEz")
        if not grp1 or not grp2:
            return {
                m: {"mean_a": 0.0, "se_a": 0.0, "mean_b": 0.0, "se_b": 0.0, "diff": 0.0, "se_diff": 0.0, "z_diff": 0.0}
                for m in metrics
            }
        c1 = [str(r["cluster"]) for r in grp1]
        c2 = [str(r["cluster"]) for r in grp2]
        all_c = sorted(set(c1) | set(c2))
        c_map = {c: i for i, c in enumerate(all_c)}
        nc = len(all_c)
        ca_idx = np.asarray([c_map[c] for c in c1], dtype=np.int32)
        cb_idx = np.asarray([c_map[c] for c in c2], dtype=np.int32)

        cnt_a = np.bincount(ca_idx, minlength=nc).astype(np.float64)
        cnt_b = np.bincount(cb_idx, minlength=nc).astype(np.float64)

        rng = np.random.default_rng(RNG_SEED)
        mult_mat = np.zeros((BOOTSTRAP_B, nc), dtype=np.float64)
        for b in range(BOOTSTRAP_B):
            drawn = rng.integers(0, nc, size=nc)
            mult_mat[b] = np.bincount(drawn, minlength=nc).astype(np.float64)

        da_vec = mult_mat @ cnt_a
        db_vec = mult_mat @ cnt_b

        out_cmp: dict[str, Any] = {}
        for m in metrics:
            v1 = np.asarray([float(r[m]) for r in grp1], dtype=np.float64)
            v2 = np.asarray([float(r[m]) for r in grp2], dtype=np.float64)
            mean_a = float(np.mean(v1))
            mean_b = float(np.mean(v2))
            diff_ab = mean_a - mean_b
            sum_a = np.bincount(ca_idx, weights=v1, minlength=nc)
            sum_b = np.bincount(cb_idx, weights=v2, minlength=nc)
            boot_a = np.where(da_vec > 0.0, (mult_mat @ sum_a) / np.maximum(da_vec, 1e-12), mean_a)
            boot_b = np.where(db_vec > 0.0, (mult_mat @ sum_b) / np.maximum(db_vec, 1e-12), mean_b)
            se_a = float(np.std(boot_a, ddof=1))
            se_b = float(np.std(boot_b, ddof=1))
            boot_diff = boot_a - boot_b
            se_diff = float(np.std(boot_diff, ddof=1))
            z_diff = float(diff_ab / se_diff) if se_diff > 1e-12 else 0.0
            out_cmp[m] = {
                "mean_a": round(mean_a, 4),
                "se_a": round(se_a, 4),
                "mean_b": round(mean_b, 4),
                "se_b": round(se_b, 4),
                "diff": round(diff_ab, 4),
                "se_diff": round(se_diff, 4),
                "z_diff": round(z_diff, 3),
            }
        return out_cmp

    # 汇总全部 5 个版本的第二步结果
    step2_versions_summary: dict[str, Any] = {}
    for vk, v_label, _ in STEP2_VERSIONS:
        va = ver_events[vk]["a"]
        vb = ver_events[vk]["b"]
        vc = ver_events[vk]["c"]
        v_gco = ver_events[vk]["gear_co"]
        v_gno = ver_events[vk]["gear_no"]

        s_a = summarize_step2_group(va)
        s_b = summarize_step2_group(vb)
        s_c = summarize_step2_group(vc)
        d_ac = _compare_two_event_groups(va, vc)
        d_ab = _compare_two_event_groups(va, vb)

        # 按周期一致性
        ma_tf: dict[str, list[dict[str, Any]]] = defaultdict(list)
        mc_tf: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in va:
            ma_tf[str(r["tf"])].append(r)
        for r in vc:
            mc_tf[str(r["tf"])].append(r)
        tf_cnt = 0
        tf_seg_gt0 = 0
        tf_fwd_gt0 = 0
        for tf_k in TF_ORDER:
            if ma_tf.get(tf_k) and mc_tf.get(tf_k):
                tf_cnt += 1
                sa_t = summarize_step2_group(ma_tf[tf_k])
                sc_t = summarize_step2_group(mc_tf[tf_k])
                if sa_t["Seg_050"] - sc_t["Seg_050"] > 0.0:
                    tf_seg_gt0 += 1
                if sa_t["FwdZ_mean"] - sc_t["FwdZ_mean"] > 0.0:
                    tf_fwd_gt0 += 1
        tf_seg_r = tf_seg_gt0 / max(1, tf_cnt)
        tf_fwd_r = tf_fwd_gt0 / max(1, tf_cnt)
        p_seg = (d_ac["Seg_050"]["z_diff"] >= 2.0) and (tf_seg_r >= 0.70)
        p_fwd = (d_ac["FwdZ"]["z_diff"] >= 2.0) and (tf_fwd_r >= 0.70)

        cl_co = [str(r["cluster"]) for r in v_gco]
        cl_no = [str(r["cluster"]) for r in v_gno]
        x0_cmp_v = cluster_bootstrap_mean_and_diff(
            np.asarray([float(r["net2_x0"]) for r in v_gco], dtype=np.float64),
            cl_co,
            np.asarray([float(r["net2_x0"]) for r in v_gno], dtype=np.float64),
            cl_no,
        )
        ch3_cmp_v = cluster_bootstrap_mean_and_diff(
            np.asarray([float(r["net2_ch3"]) for r in v_gco], dtype=np.float64),
            cl_co,
            np.asarray([float(r["net2_ch3"]) for r in v_gno], dtype=np.float64),
            cl_no,
        )

        step2_versions_summary[vk] = {
            "version_key": vk,
            "label": v_label,
            "threshold_p20": round(thr_by_ver[vk], 4),
            "groups": {
                "a_similar": s_a,
                "b_non_similar_gear": s_b,
                "c_matched_trend_random_k": s_c,
            },
            "comparisons": {
                "a_minus_c": d_ac,
                "a_minus_b": d_ab,
            },
            "verdicts": {
                "tf_total_compared": tf_cnt,
                "tf_seg_pos_count": tf_seg_gt0,
                "tf_seg_pos_ratio": round(tf_seg_r, 4),
                "tf_seg_pos_pct": round(tf_seg_r * 100.0, 2),
                "pass_seg_gate": p_seg,
                "verdict_seg": "像的位置更容易吃到一小段（线索）" if p_seg else "没看出差别",
                "tf_fwd_pos_count": tf_fwd_gt0,
                "tf_fwd_pos_ratio": round(tf_fwd_r, 4),
                "tf_fwd_pos_pct": round(tf_fwd_r * 100.0, 2),
                "pass_fwd_gate": p_fwd,
                "verdict_fwd": "像的位置后面走得更远（线索）" if p_fwd else "没看出差别",
            },
            "gear_coincidence": {
                "coincide_count": len(v_gco),
                "remaining_count": len(v_gno),
                "X0_net2t": x0_cmp_v,
                "XCH3_net2t": ch3_cmp_v,
            },
        }

    sum_a = step2_versions_summary["P1_M2"]["groups"]["a_similar"]
    sum_a_pp = summarize_step2_group(events_a_per_pair)
    sum_b = step2_versions_summary["P1_M2"]["groups"]["b_non_similar_gear"]
    sum_c = step2_versions_summary["P1_M2"]["groups"]["c_matched_trend_random_k"]

    diff_a_vs_c = step2_versions_summary["P1_M2"]["comparisons"]["a_minus_c"]
    diff_a_vs_b = step2_versions_summary["P1_M2"]["comparisons"]["a_minus_b"]
    diff_app_vs_c = _compare_two_event_groups(events_a_per_pair, events_c_rand)

    # 按周期、按品种、按得分最高的配对、以及按趋势背景（彩虹、大河三态）分层报告 a, b, c
    def _stratify_step2(
        field: str,
        ordered_keys: list[str],
        with_cluster_z: bool = False,
        ev_a_src: list[dict[str, Any]] = events_a,
        ev_b_src: list[dict[str, Any]] = events_b_gear,
        ev_c_src: list[dict[str, Any]] = events_c_rand,
    ) -> list[dict[str, Any]]:
        ma: dict[str, list[dict[str, Any]]] = defaultdict(list)
        mb: dict[str, list[dict[str, Any]]] = defaultdict(list)
        mc: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in ev_a_src:
            ma[str(r[field])].append(r)
        for r in ev_b_src:
            mb[str(r[field])].append(r)
        for r in ev_c_src:
            mc[str(r[field])].append(r)
        rows_out: list[dict[str, Any]] = []
        for k in ordered_keys:
            la, lb, lc = ma.get(k, []), mb.get(k, []), mc.get(k, [])
            if not la and not lc:
                continue
            sa = summarize_step2_group(la)
            sb = summarize_step2_group(lb)
            sc = summarize_step2_group(lc)
            row_d: dict[str, Any] = {
                "stratum": k,
                "n_a": sa["count"],
                "n_b": sb["count"],
                "n_c": sc["count"],
                "a_Seg_050": sa["Seg_050"],
                "b_Seg_050": sb["Seg_050"],
                "c_Seg_050": sc["Seg_050"],
                "diff_ac_Seg_050": round(sa["Seg_050"] - sc["Seg_050"], 4) if (la and lc) else 0.0,
                "diff_ab_Seg_050": round(sa["Seg_050"] - sb["Seg_050"], 4) if (la and lb) else 0.0,
                "a_FwdZ_mean": sa["FwdZ_mean"],
                "a_FwdZ_median": sa["FwdZ_median"],
                "a_FwdZ_gt0_pct": sa["FwdZ_gt0_pct"],
                "b_FwdZ_mean": sb["FwdZ_mean"],
                "c_FwdZ_mean": sc["FwdZ_mean"],
                "c_FwdZ_median": sc["FwdZ_median"],
                "c_FwdZ_gt0_pct": sc["FwdZ_gt0_pct"],
                "diff_ac_FwdZ": round(sa["FwdZ_mean"] - sc["FwdZ_mean"], 4) if (la and lc) else 0.0,
                "diff_ab_FwdZ": round(sa["FwdZ_mean"] - sb["FwdZ_mean"], 4) if (la and lb) else 0.0,
                "a_MFEz_mean": sa["MFEz_mean"],
                "a_MAEz_mean": sa["MAEz_mean"],
                "c_MFEz_mean": sc["MFEz_mean"],
                "c_MAEz_mean": sc["MAEz_mean"],
            }
            if with_cluster_z:
                cmp_ac_s = _compare_two_event_groups(la, lc)
                cmp_ab_s = _compare_two_event_groups(la, lb)
                row_d["z_ac_Seg_050"] = cmp_ac_s["Seg_050"]["z_diff"]
                row_d["se_ac_Seg_050"] = cmp_ac_s["Seg_050"]["se_diff"]
                row_d["z_ac_FwdZ"] = cmp_ac_s["FwdZ"]["z_diff"]
                row_d["se_ac_FwdZ"] = cmp_ac_s["FwdZ"]["se_diff"]
                row_d["z_ab_Seg_050"] = cmp_ab_s["Seg_050"]["z_diff"]
                row_d["z_ab_FwdZ"] = cmp_ab_s["FwdZ"]["z_diff"]
            rows_out.append(row_d)
        return rows_out

    step2_by_tf = _stratify_step2("tf", TF_ORDER)
    step2_by_sym = _stratify_step2("sym_root", [s[0] for s in core.UNIVERSE_INSTRUMENTS])
    step2_by_pair = _stratify_step2("best_pair", [PAIR_LABELS[p] for p in CAND_PAIRS])
    step2_by_rainbow = _stratify_step2("rainbow", ["有", "没有"], with_cluster_z=True)
    step2_by_river = _stratify_step2("river", ["顺大河", "中间", "逆大河"], with_cluster_z=True)

    # 同时也为全部 5 个版本计算趋势背景（彩虹、大河）分层，供对照查阅
    step2_trend_bg_by_version: dict[str, Any] = {}
    for vk, _, _ in STEP2_VERSIONS:
        va_k = ver_events[vk]["a"]
        vb_k = ver_events[vk]["b"]
        vc_k = ver_events[vk]["c"]
        step2_trend_bg_by_version[vk] = {
            "rainbow": _stratify_step2("rainbow", ["有", "没有"], with_cluster_z=True, ev_a_src=va_k, ev_b_src=vb_k, ev_c_src=vc_k),
            "river": _stratify_step2("river", ["顺大河", "中间", "逆大河"], with_cluster_z=True, ev_a_src=va_k, ev_b_src=vb_k, ev_c_src=vc_k),
        }

    # 主版本 P1+M2 事先写死的第二步判读
    vd_main = step2_versions_summary["P1_M2"]["verdicts"]
    tf_valid_ac = [r for r in step2_by_tf if r["n_a"] > 0 and r["n_c"] > 0]
    tf_seg_pos_cnt = vd_main["tf_seg_pos_count"]
    tf_fwd_pos_cnt = vd_main["tf_fwd_pos_count"]
    tf_seg_pos_ratio = vd_main["tf_seg_pos_ratio"]
    tf_fwd_pos_ratio = vd_main["tf_fwd_pos_ratio"]
    pass_seg_gate = vd_main["pass_seg_gate"]
    pass_fwd_gate = vd_main["pass_fwd_gate"]
    verdict_seg_str = vd_main["verdict_seg"]
    verdict_fwd_str = vd_main["verdict_fwd"]

    # 按分数五等分 (Q1~Q5) 的 Seg 和 FwdZ（每组带按簇误差）：
    # 同时报告：(1) 状态 c 全范围池 (all_c_pool_for_quintiles) 的五等分 Q1~Q5；(2) "像"事件 a 内部的五等分 Q1~Q5
    def _build_quintile_table(pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len(pool) < 5:
            return []
        scores_p = np.asarray([float(r["score"]) for r in pool], dtype=np.float64)
        qs = np.percentile(scores_p, [0, 20, 40, 60, 80, 100])
        out_q: list[dict[str, Any]] = []
        for qi in range(5):
            lo, hi = float(qs[qi]), float(qs[qi + 1])
            if qi < 4:
                sub = [r for r in pool if lo <= float(r["score"]) < hi]
            else:
                sub = [r for r in pool if lo <= float(r["score"]) <= hi]
            if not sub:
                continue
            cl_sub = [str(r["cluster"]) for r in sub]
            seg_v = np.asarray([float(r["Seg_050"]) for r in sub], dtype=np.float64)
            fwd_v = np.asarray([float(r["FwdZ"]) for r in sub], dtype=np.float64)
            seg_st = cluster_bootstrap_mean_and_diff(seg_v, cl_sub, n_boot=400)
            fwd_st = cluster_bootstrap_mean_and_diff(fwd_v, cl_sub, n_boot=400)
            s_grp = summarize_step2_group(sub)
            out_q.append({
                "quintile": f"Q{qi + 1}",
                "count": len(sub),
                "score_min": round(lo, 4),
                "score_max": round(hi, 4),
                "Seg_050_mean": seg_st["mean_a"],
                "Seg_050_se": seg_st["se_a"],
                "FwdZ_mean": fwd_st["mean_a"],
                "FwdZ_se": fwd_st["se_a"],
                "FwdZ_median": s_grp["FwdZ_median"],
                "FwdZ_gt0_share": s_grp["FwdZ_gt0_share"],
                "MFEz_mean": s_grp["MFEz_mean"],
                "MAEz_mean": s_grp["MAEz_mean"],
            })
        return out_q

    quintiles_c_pool = _build_quintile_table(all_c_pool_for_quintiles)
    quintiles_a_events = _build_quintile_table(events_a)

    gear_coincidence_table = step2_versions_summary["P1_M2"]["gear_coincidence"]

    # 11. 锚定截断自检（60 个正例）
    causality_audit = run_causality_audit(series_store, pos_rows_328, ch_stds)
    assert causality_audit["status"] == "PASS", f"Causality audit failed: {causality_audit}"

    elapsed_sec = round(time.time() - t0, 2)

    results_payload: dict[str, Any] = {
        "governance": {
            "run_id": 76,
            "hypothesis_id": "H-17",
            "data_cutoff": DATA_CUTOFF,
            "cutoff_ts": CUTOFF_TS,
            "core_version": core.CORE_VERSION,
            "live_config_sha256_12": cfg_sha,
            "bootstrap_b": BOOTSTRAP_B,
            "rng_seed": RNG_SEED,
            "elapsed_sec": elapsed_sec,
            "causality_audit": causality_audit,
            "versions_tested": {
                "step1_eye_recognition_versions": 5,
                "step1_list": ["P1+M2 (主)", "P1+M1 (对照)", "P2+M2 (对照)", "P3+M2 (对照：只用5/10)", "Base_TC (基线)"],
                "step2_forward_judgment_metrics": 2,
                "step2_list": ["Seg_050 (U=0.5*ATR*sqrt(s))", "FwdZ (H=2*s)"],
                "step2_reference_metrics": ["Seg_025 (U=0.25)", "Seg_100 (U=1.0)", "Gear_Coincidence_X0_XCH3", "Trend_Background_Rainbow_River"],
            },
        },
        "channel_standard_deviations": {
            "background_bar_pair_count": bg_bar_pair_count,
            "sd_Zf": round(sd_zf, 6),
            "sd_Zs": round(sd_zs, 6),
            "sd_Sp": round(sd_sp, 6),
            "sd_Dp": round(sd_dp, 6),
        },
        "training_set_inventory": {
            "total_0012_files": total_0012_files,
            "deleted_0012_files": deleted_0012_files,
            "active_0012_files": active_0012_files,
            "no_point_0012_samples": no_point_0012,
            "positive_samples_328": len(pos_rows_328),
            "positive_strict_ma60_326": len(pos_strict_326),
            "wave_events_5d_count": len(events_by_5d),
            "week_events_count": len(events_by_wk),
            "clusters_sym_x_week_count": len({r["cluster"] for r in pos_rows_328}),
            "p1_drawn_pair_counts": p1_drawn_counts,
            "p1_drawn_total": sum(p1_drawn_counts.values()),
            "p1_valid_trajectory_counts": p1_valid_counts,
            "p1_valid_total": len(p1_train_mat),
            "p1_no_drawn_pair_samples": p1_no_drawn_samples,
            "p1_no_lookback_samples": p1_no_lookback_samples,
            "p2_valid_trajectory_counts": p2_counts,
            "p2_valid_total": len(p2_train_mat),
            "p3_valid_total": len(p3_train_mat),
            "control_gear_count": len(gear_rows),
            "control_gear_excluded_near_pos": gear_excluded_near_pos,
            "control_random_k_count": len(rand_rows),
        },
        "step1_results": {
            "control_scoring_rule": "对照 K 与正例对称：每个对照 K 在打分时均剔除训练集中同品种同 ISO 周及同品种 ±5 天波段事件内的全部样本",
            "models": step1_summary,
            "pos_series_percentile": pos_series_percentile_stats,
            "external_test_0015": ext_0015_summary,
            "zpj_22_samples_table": zpj_22_table,
            "stratified_by_timeframe": step1_by_tf,
            "stratified_by_symbol": step1_by_sym,
        },
        "step2_results": {
            "threshold_p20_locked": round(thr_similar, 4),
            "thresholds_by_version": {k: round(v, 4) for k, v in thr_by_ver.items()},
            "excluded_sym_x_isoweek_count": len(excluded_sym_weeks),
            "total_scanned_bars_210_series": total_scanned_bars,
            "total_kept_bars_after_week_exclusion": total_kept_bars_after_week_excl,
            "versions": step2_versions_summary,
            "groups": {
                "a_similar_events": sum_a,
                "a_per_pair_reference": sum_a_pp,
                "b_non_similar_gear": sum_b,
                "c_matched_trend_random_k": sum_c,
            },
            "comparisons": {
                "a_minus_c": diff_a_vs_c,
                "a_minus_b": diff_a_vs_b,
                "a_per_pair_minus_c": diff_app_vs_c,
            },
            "verdicts": {
                "tf_total_compared": len(tf_valid_ac),
                "tf_seg_pos_count": tf_seg_pos_cnt,
                "tf_seg_pos_ratio": round(tf_seg_pos_ratio, 4),
                "tf_seg_pos_pct": round(tf_seg_pos_ratio * 100.0, 2),
                "pass_seg_gate": pass_seg_gate,
                "verdict_seg": verdict_seg_str,
                "tf_fwd_pos_count": tf_fwd_pos_cnt,
                "tf_fwd_pos_ratio": round(tf_fwd_pos_ratio, 4),
                "tf_fwd_pos_pct": round(tf_fwd_pos_ratio * 100.0, 2),
                "pass_fwd_gate": pass_fwd_gate,
                "verdict_fwd": verdict_fwd_str,
            },
            "stratified_by_timeframe": step2_by_tf,
            "stratified_by_symbol": step2_by_sym,
            "stratified_by_pair": step2_by_pair,
            "stratified_by_rainbow": step2_by_rainbow,
            "stratified_by_river": step2_by_river,
            "trend_background_by_version": step2_trend_bg_by_version,
            "quintiles_c_pool": quintiles_c_pool,
            "quintiles_a_events": quintiles_a_events,
            "gear_coincidence_x0_xch3": gear_coincidence_table,
        },
        "_report_token_whitelist": [-3, 0, 0.25, 0.5, 1, 1.0, 2, 3, 4, 5, 6, 7, 8, 10, 14, 15, 16, 20, 22, 24, 29, 35, 48, 58, 60, 64, 70, 73, 74, 76, 80, 90, 100, 101, 120, 172],
    }

    res_path = RUN_DIR / "results.json"
    res_path.write_text(json.dumps(results_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report_md = build_report_md(results_payload)
    rep_path = RUN_DIR / "report.md"
    rep_path.write_text(report_md, encoding="utf-8")

    ok_num, missing_nums = core.verify_report_numbers_in_json(report_md, results_payload)
    print(f"[Run 76] Done in {elapsed_sec}s | verify_report_numbers_in_json={ok_num}, missing={missing_nums[:10]}")
    assert ok_num, f"Report number verification failed: {missing_nums}"


def _fmt_sid(s: str) -> str:
    return s.replace("STR-V2-", "STR_V2_")


def build_report_md(res: dict[str, Any]) -> str:
    gov = res["governance"]
    ch = res["channel_standard_deviations"]
    inv = res["training_set_inventory"]
    s1 = res["step1_results"]
    s2 = res["step2_results"]
    aud = gov["causality_audit"]

    m_p1m2 = s1["models"]["score_P1_M2"]
    m_p1m1 = s1["models"]["score_P1_M1"]
    m_p2m2 = s1["models"]["score_P2_M2"]
    m_p3m2 = s1["models"]["score_P3_M2"]
    m_tc = s1["models"]["Base_TC"]
    pct_s = s1["pos_series_percentile"]
    ext = s1["external_test_0015"]

    ga = s2["groups"]["a_similar_events"]
    gapp = s2["groups"]["a_per_pair_reference"]
    gb = s2["groups"]["b_non_similar_gear"]
    gc = s2["groups"]["c_matched_trend_random_k"]
    cmp_ac = s2["comparisons"]["a_minus_c"]
    cmp_ab = s2["comparisons"]["a_minus_b"]
    cmp_appc = s2["comparisons"]["a_per_pair_minus_c"]
    vd = s2["verdicts"]
    gco = s2["gear_coincidence_x0_xch3"]

    lines: list[str] = []
    lines.append("# Run 76 报告：H-17 整段均线轨迹（64 维无量纲曲线）的“像不像”眼光识别与后续走势检验")
    lines.append("")
    lines.append("## 一、核心结论先行")
    lines.append("")
    s1_pass_txt = "过关" if m_p1m2["passed_step1_gate"] else "未过关"
    lines.append(
        f"1. **第一步（有没有抓到 ZPJ 的眼光，留一波段事件在外交叉验证）**：主版本 `P1+M2` **{s1_pass_txt}**。"
        f"在 `STR_V2_0012` 正例（`{inv['positive_strict_ma60_326']}` 个完整 `MA60` 正例 / `{inv['positive_samples_328']}` 个全部正例，`{inv['wave_events_5d_count']}` 个 5 天波段事件）"
        f"对比同合约同周期三档齿轮信号（`{inv['control_gear_count']}` 笔）与随机 K（`{inv['control_random_k_count']}` 根）的留出检验中："
    )
    lines.append(
        f"   - **主版本 `P1+M2`**：对齿轮信号 `AUC = {m_p1m2['vs_gear']['auc']:.4f}`（簇 Bootstrap `z = {m_p1m2['vs_gear']['z_cluster']:+.3f}`，"
        f"同合约同周期内部合并 `Within-AUC = {m_p1m2['vs_gear']['within_auc']:.4f}`，`5d` 波段事件去重 `AUC = {m_p1m2['vs_gear_dedup_5d_rep_auc']:.4f}`，"
        f"全部 `{inv['positive_samples_328']}` 正例 `AUC = {m_p1m2['vs_gear_all328_auc']:.4f}`），对随机 K `AUC = {m_p1m2['vs_random_k']['auc']:.4f}`（`z = {m_p1m2['vs_random_k']['z_cluster']:+.3f}`）；"
        f"按周期同向 `>0.5` 比例 `{m_p1m2['tf_gt_05_count']}/{m_p1m2['tf_total']}`（`{m_p1m2['tf_consistency_pct']:.2f}%`），"
        f"按品种同向 `>0.5` 比例 `{m_p1m2['sym_gt_05_count']}/{m_p1m2['sym_total']}`（`{m_p1m2['sym_consistency_pct']:.2f}%`）；"
        f"对比单根基线 `Base_TC`（`AUC = {m_tc['vs_gear']['auc']:.4f}`）的成对重抽样差 `ΔAUC = {m_p1m2['vs_gear']['diff_vs_tc_auc']:+.4f}`（`z = {m_p1m2['vs_gear']['z_diff_vs_tc']:+.3f}`）。"
    )
    lines.append(
        f"   - **对照版本 `P3+M2`（全程只用 `5/10` 这一对，验“按配对跨周期缩尺”是否只是因为 `5/10` 最容易凑出高分）**："
        f"对齿轮信号 `AUC = {m_p3m2['vs_gear']['auc']:.4f}`（簇 `z = {m_p3m2['vs_gear']['z_cluster']:+.3f}`，`Within-AUC = {m_p3m2['vs_gear']['within_auc']:.4f}`），"
        f"对随机 K `AUC = {m_p3m2['vs_random_k']['auc']:.4f}`（`z = {m_p3m2['vs_random_k']['z_cluster']:+.3f}`）；"
        f"对比 `P1+M2`（`{m_p1m2['vs_gear']['auc']:.4f}`）与 `P2+M2`（`{m_p2m2['vs_gear']['auc']:.4f}`），整段轨迹的三个版本均未打败单根 `Base_TC`（`{m_tc['vs_gear']['auc']:.4f}`）。"
    )
    lines.append(
        f"   - **正例在本序列全部背景 K 里的留出分数百分位（`{inv['positive_samples_328']}` 样本）**：中位数 `{pct_s['median_pct_328']:.2f}%`（均值 `{pct_s['mean_pct_328']:.2f}%`），"
        f"`>=80` 分位占比 `{pct_s['share_ge_80pct_328_pct']:.2f}%`，`>=90` 分位占比 `{pct_s['share_ge_90pct_328_pct']:.2f}%`；"
        f"第 `20` 百分位分数门槛锁死为 `{s2['threshold_p20_locked']:.4f}`。"
    )
    lines.append(
        f"   - **外部测试（`STR_V2_0015` 共 `{ext['active_points_count']}` 个未删回踩终点，训练时剔除同品种同 ISO 周 `STR_V2_0012` 样本）**："
        f"在本序列全部背景 K 里的百分位中位数 `{ext['median_pct_active_7']:.2f}%`（均值 `{ext['mean_pct_active_7']:.2f}%`），"
        f"`>=80` 分位占比 `{ext['share_ge_80pct_active_7_pct']:.2f}%`，`>=90` 分位占比 `{ext['share_ge_90pct_active_7_pct']:.2f}%`。"
    )
    lines.append(
        f"2. **第二步（像的位置后面走成什么样，全历史 `15` 品种 × `14` 周期共 `{s2['total_scanned_bars_210_series']}` 根 K 线，剔除正例同品种同周及前后各一周 `{s2['excluded_sym_x_isoweek_count']}` 个品种×周后剩 `{s2['total_kept_bars_after_week_exclusion']}` 根合格背景 K）**："
    )
    lines.append(
        f"   - **吃到一小段 `Seg`（`U = 0.5·ATR·√s`，向前看 `H = 2·s` 根）判读**：主版本 `P1+M2` **{vd['verdict_seg']}**。"
        f"“像”事件 `a`（`{ga['count']}` 笔）`Seg = {ga['Seg_050']:.4f}`，对比同序列同配对同方向顺势状态随机 K `c`（`{gc['count']}` 笔）`Seg = {gc['Seg_050']:.4f}`，"
        f"差值 `a - c = {cmp_ac['Seg_050']['diff']:+.4f}`（按簇 `z = {cmp_ac['Seg_050']['z_diff']:+.3f}`，周期同向 `>0` 比例 `{vd['tf_seg_pos_count']}/{vd['tf_total_compared']}` = `{vd['tf_seg_pos_pct']:.2f}%`）；"
        f"对比不像的齿轮信号 `b`（`{gb['count']}` 笔，`Seg = {gb['Seg_050']:.4f}`）差值 `a - b = {cmp_ab['Seg_050']['diff']:+.4f}`（`z = {cmp_ab['Seg_050']['z_diff']:+.3f}`）。"
    )
    lines.append(
        f"   - **净走势 `FwdZ`（向前看 `H = 2·s` 根）判读**：主版本 `P1+M2` **{vd['verdict_fwd']}**。"
        f"`a` 组 `FwdZ` 均值 `{ga['FwdZ_mean']:+.4f}`（中位数 `{ga['FwdZ_median']:+.4f}`，`>0` 占比 `{ga['FwdZ_gt0_pct']:.2f}%`），"
        f"对比 `c` 组均值 `{gc['FwdZ_mean']:+.4f}`（中位数 `{gc['FwdZ_median']:+.4f}`，`>0` 占比 `{gc['FwdZ_gt0_pct']:.2f}%`），"
        f"差值 `a - c = {cmp_ac['FwdZ']['diff']:+.4f}`（按簇 `z = {cmp_ac['FwdZ']['z_diff']:+.3f}`，周期同向 `>0` 比例 `{vd['tf_fwd_pos_count']}/{vd['tf_total_compared']}` = `{vd['tf_fwd_pos_pct']:.2f}%`）；"
        f"对比 `b` 组（均值 `{gb['FwdZ_mean']:+.4f}`）差值 `a - b = {cmp_ab['FwdZ']['diff']:+.4f}`（`z = {cmp_ab['FwdZ']['z_diff']:+.3f}`）。"
    )
    lines.append(
        f"3. **方法局限声明**：`STR_V2_0012` 与 `STR_V2_0015` 样本均为行情走出来之后画的事后正例；第二步虽已严格剔除所有正例同品种同 ISO 周及前后各一周的 K 线，但量的仅是无成本裸价格走势，本报告全程不写那种带钱定性词。"
    )
    lines.append("")

    # 二、治理、四通道标准差与训练集盘点
    lines.append("## 二、数据截点、四通道标准差与训练集配对盘点")
    lines.append("")
    lines.append(f"- **数据截点**：`{gov['data_cutoff']}`（`CUTOFF_TS = {gov['cutoff_ts']}`），核心版本 `{gov['core_version']}`，实盘配置哈希 `{gov['live_config_sha256_12']}`（未改动）。")
    lines.append(
        f"- **四通道背景标准差（训练序列 `{ch['background_bar_pair_count']}` 个合格 `(K线, 配对)` 背景点一次算定）**："
        f"`sd_Zf = {ch['sd_Zf']:.6f}`，`sd_Zs = {ch['sd_Zs']:.6f}`，`sd_Sp = {ch['sd_Sp']:.6f}`，`sd_Dp = {ch['sd_Dp']:.6f}`。"
    )
    no_pt_fmt = [_fmt_sid(s) for s in inv["no_point_0012_samples"]]
    lines.append(
        f"- **正例样本与事件盘点**：磁盘共 `{inv['total_0012_files']}` 个文件，排除 `deleted=true` 的 `{inv['deleted_0012_files']}` 个及无 `main_judgment_time` 的 `{len(no_pt_fmt)}` 个（`{', '.join(no_pt_fmt)}`），"
        f"共 `{inv['positive_samples_328']}` 个正例（其中 `MA60` 就绪 `{inv['positive_strict_ma60_326']}` 个），归属 `{inv['wave_events_5d_count']}` 个 `5d` 波段事件、`{inv['week_events_count']}` 个周事件、`{inv['clusters_sym_x_week_count']}` 个 `品种×ISO周` 统计簇。"
    )
    lines.append("")
    lines.append("### (一) 训练集 `P1`（所画配对）、`P2`（固定回踩配对）与 `P3`（只用 `5/10`）轨迹条数")
    lines.append("")
    lines.append("| 候选配对 `(f, s)` | `lag_15 + s` 最小 K 线索引 | `P1` 画了该对的样本数 | `P1` 满足 `2*s` 回看的训练轨迹数 | `P2` 训练轨迹数 | `P3` 训练轨迹数 |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for p in CAND_PAIRS:
        pl = PAIR_LABELS[p]
        p3_cnt_cell = inv["p3_valid_total"] if p == (5, 10) else 0
        lines.append(
            f"| `{pl}` | `{PAIR_MIN_IDX[p]}` | `{inv['p1_drawn_pair_counts'][pl]}` | `{inv['p1_valid_trajectory_counts'][pl]}` | `{inv['p2_valid_trajectory_counts'][pl]}` | `{p3_cnt_cell}` |"
        )
    lines.append(
        f"| **合计** | - | **`{inv['p1_drawn_total']}`** | **`{inv['p1_valid_total']}`** | **`{inv['p2_valid_total']}`** | **`{inv['p3_valid_total']}`** |"
    )
    lines.append("")
    lines.append("### (二) `P1` 下无可用训练配对的样本清单（单独列出）")
    lines.append("")
    lines.append("| 样本编号 | 合约 | 周期 | `idx` | `ma_segments` 所画周期 | 未产出 `P1` 训练轨迹原因 |")
    lines.append("|---|---|---|---:|---|---|")
    for s_no in inv["p1_no_drawn_pair_samples"]:
        lines.append(
            f"| `{_fmt_sid(s_no['sample_id'])}` | `{s_no['contract_id']}` | `{s_no['tf']}` | - | `{s_no['drawn_periods']}` | 未同时画出任一候选对 `(f,s)`（但在打分时仍对称按 4 候选对取最高分） |"
        )
    for s_nl in inv["p1_no_lookback_samples"]:
        lines.append(
            f"| `{_fmt_sid(s_nl['sample_id'])}` | `{s_nl['contract_id']}` | `{s_nl['tf']}` | `{s_nl['idx']}` | `{s_nl['drawn_periods']}` | 仅画出 `MA20/MA35`，但 `idx={s_nl['idx']} < 101` 回看不足 `2*s` 根 |"
        )
    lines.append("")

    # 三、第一步结果
    lines.append("## 三、第一步：有没有抓到 ZPJ 的眼光（留一波段事件在外，五个版本全报）")
    lines.append("")
    lines.append(f"> 对照打分规则说明：{s1['control_scoring_rule']}。")
    lines.append("")
    lines.append("### (一) 五个版本全池、序列内合并与事件去重 AUC 总表")
    lines.append("")
    lines.append(
        f"| 版本 | 对齿轮 AUC (`{inv['positive_strict_ma60_326']}`) | 簇 `z` | 同序列合并 `Within-AUC` | `Within-z` | "
        f"`5d` 波段去重 AUC (`{inv['wave_events_5d_count']}`) | 周去重 AUC (`{inv['week_events_count']}`) | "
        f"全 `{inv['positive_samples_328']}` 正例对齿轮 AUC | 对随机 K AUC | 随机 K `z` | 周期同向 `>0.5` | 品种同向 `>0.5` | 相对 `TC` `ΔAUC` | 相对 `TC` 成对 `z` | 过关判定 |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for m_key in ("score_P1_M2", "score_P1_M1", "score_P2_M2", "score_P3_M2", "Base_TC"):
        md = s1["models"][m_key]
        vg = md["vs_gear"]
        vr = md["vs_random_k"]
        p_txt = "PASS" if md["passed_step1_gate"] else "FAIL"
        lines.append(
            f"| `{md['label']}` | `{vg['auc']:.4f}` | `{vg['z_cluster']:+.3f}` | `{vg['within_auc']:.4f}` | `{vg['within_z_cluster']:+.3f}` | "
            f"`{md['vs_gear_dedup_5d_rep_auc']:.4f}` | `{md['vs_gear_dedup_wk_rep_auc']:.4f}` | `{md['vs_gear_all328_auc']:.4f}` | "
            f"`{vr['auc']:.4f}` | `{vr['z_cluster']:+.3f}` | `{md['tf_gt_05_count']}/{md['tf_total']}` (`{md['tf_consistency_pct']:.2f}%`) | "
            f"`{md['sym_gt_05_count']}/{md['sym_total']}` (`{md['sym_consistency_pct']:.2f}%`) | "
            f"`{vg['diff_vs_tc_auc']:+.4f}` | `{vg['z_diff_vs_tc']:+.3f}` | **{p_txt}** |"
        )
    lines.append("")

    lines.append("### (二) 外部测试：`STR_V2_0015` 样本回踩终点留出打分与百分位")
    lines.append("")
    lines.append("| 样本点编号 | 状态 | 合约 | 周期 | 时间 (UTC) | `P1+M2` 留出分数 | 最高分配对 | 本序列全部 K 百分位 | `Base_TC` |")
    lines.append("|---|---|---|---|---|---:|---|---:|---:|")
    for pt in ext["points"]:
        st_lbl = "已删除(参考)" if pt["deleted"] else "未删外部点"
        lines.append(
            f"| `{_fmt_sid(pt['point_label'])}` | {st_lbl} | `{pt['contract_id']}` | `{pt['tf']}` | `{pt['time_utc']}` | `{pt['score_P1_M2']:.4f}` | `{pt['best_pair_P1_M2']}` | `{pt['pct_in_series']:.2f}%` | `{pt['Base_TC']:.4f}` |"
        )
    lines.append("")

    lines.append("### (三) ZPJ 指定的 22 个样本留出分数百分位与最高分配对专表")
    lines.append("")
    lines.append("| 样本点编号 | 合约 | 周期 | 时间 (UTC) | `ma_segments` 所画均线 | `P1+M2` 留出分数 | 最高分配对 | 本序列全部 K 百分位 | `Base_TC` |")
    lines.append("|---|---|---|---|---|---:|---|---:|---:|")
    for r22 in s1["zpj_22_samples_table"]:
        lines.append(
            f"| `{_fmt_sid(r22['point_label'])}` | `{r22['contract_id']}` | `{r22['tf']}` | `{r22['time_utc']}` | `{r22['drawn_periods']}` | `{r22['score_P1_M2']:.4f}` | `{r22['best_pair_P1_M2']}` | `{r22['pct_in_series']:.2f}%` | `{r22['Base_TC']:.4f}` |"
        )
    lines.append("")

    lines.append("### (四) 第一步按周期分层（正例 vs 齿轮信号 AUC）")
    lines.append("")
    lines.append("| 周期 | 正例数 | 齿轮信号数 | 随机 K 数 | `P1+M2` AUC | `P1+M1` AUC | `P2+M2` AUC | `P3+M2` AUC | `Base_TC` AUC |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for st in s1["stratified_by_timeframe"]:
        m = st["models"]
        lines.append(
            f"| `{st['stratum']}` | `{st['n_pos']}` | `{st['n_gear']}` | `{st['n_rand']}` | "
            f"`{m['score_P1_M2']['auc_gear']:.4f}` | `{m['score_P1_M1']['auc_gear']:.4f}` | `{m['score_P2_M2']['auc_gear']:.4f}` | `{m['score_P3_M2']['auc_gear']:.4f}` | `{m['Base_TC']['auc_gear']:.4f}` |"
        )
    lines.append("")

    lines.append("### (五) 第一步按品种分层（正例 vs 齿轮信号 AUC）")
    lines.append("")
    lines.append("| 品种根 | 正例数 | 齿轮信号数 | 随机 K 数 | `P1+M2` AUC | `P1+M1` AUC | `P2+M2` AUC | `P3+M2` AUC | `Base_TC` AUC |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for st in s1["stratified_by_symbol"]:
        m = st["models"]
        lines.append(
            f"| `{st['stratum']}` | `{st['n_pos']}` | `{st['n_gear']}` | `{st['n_rand']}` | "
            f"`{m['score_P1_M2']['auc_gear']:.4f}` | `{m['score_P1_M1']['auc_gear']:.4f}` | `{m['score_P2_M2']['auc_gear']:.4f}` | `{m['score_P3_M2']['auc_gear']:.4f}` | `{m['Base_TC']['auc_gear']:.4f}` |"
        )
    lines.append("")

    # 四、第二步结果
    lines.append("## 四、第二步：像的位置，后面走成什么样（全历史剔除正例周及前后各一周）")
    lines.append("")
    lines.append("### (一) 五个版本第二步总表（各自第 `20` 百分位门槛、`a` vs `b` vs `c` 判读）")
    lines.append("")
    lines.append("| 版本 | 第`20`分位门槛 | `n_a` | `n_b` | `n_c` | `a Seg(0.5)` | `c Seg(0.5)` | `a-c ΔSeg` | `Seg` 簇`z` | `Seg`周期`>0` | `Seg` 判读 | `a FwdZ` | `c FwdZ` | `a-c ΔFwdZ` | `FwdZ` 簇`z` | `FwdZ`周期`>0` | `FwdZ` 判读 | `a-b ΔSeg` (`z`) | `a-b ΔFwdZ` (`z`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|---:|---:|")
    for vk in ("P1_M2", "P1_M1", "P2_M2", "P3_M2", "Base_TC"):
        v_obj = s2["versions"][vk]
        va_g = v_obj["groups"]["a_similar"]
        vb_g = v_obj["groups"]["b_non_similar_gear"]
        vc_g = v_obj["groups"]["c_matched_trend_random_k"]
        cac = v_obj["comparisons"]["a_minus_c"]
        cab = v_obj["comparisons"]["a_minus_b"]
        vvd = v_obj["verdicts"]
        lines.append(
            f"| `{v_obj['label']}` | `{v_obj['threshold_p20']:.4f}` | `{va_g['count']}` | `{vb_g['count']}` | `{vc_g['count']}` | "
            f"`{va_g['Seg_050']:.4f}` | `{vc_g['Seg_050']:.4f}` | `{cac['Seg_050']['diff']:+.4f}` | `{cac['Seg_050']['z_diff']:+.3f}` | "
            f"`{vvd['tf_seg_pos_count']}/{vvd['tf_total_compared']}` (`{vvd['tf_seg_pos_pct']:.2f}%`) | {vvd['verdict_seg']} | "
            f"`{va_g['FwdZ_mean']:+.4f}` | `{vc_g['FwdZ_mean']:+.4f}` | `{cac['FwdZ']['diff']:+.4f}` | `{cac['FwdZ']['z_diff']:+.3f}` | "
            f"`{vvd['tf_fwd_pos_count']}/{vvd['tf_total_compared']}` (`{vvd['tf_fwd_pos_pct']:.2f}%`) | {vvd['verdict_fwd']} | "
            f"`{cab['Seg_050']['diff']:+.4f}` (`{cab['Seg_050']['z_diff']:+.3f}`) | `{cab['FwdZ']['diff']:+.4f}` (`{cab['FwdZ']['z_diff']:+.3f}`) |"
        )
    lines.append("")

    lines.append("### (二) 主版本 `P1+M2` 三组总体走势明细与参考指标（`U=0.25`、`U=1.0` 及各配对独立触发 `a_ref`）")
    lines.append("")
    lines.append("| 组别 / 比较项 | 个数 | `Seg` (`U=0.5`) | 先碰 `-U` 占比 | 未碰占比 | `Seg` (`U=0.25` 参考) | `Seg` (`U=1.0` 参考) | `FwdZ` 均值 | `FwdZ` 中位数 | `FwdZ > 0` 占比 | `MFEz` 均值 | `MAEz` 均值 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for g_lbl, g_obj in (
        ("`a. 像事件 (主：K线最高分配对跨过门槛)`", ga),
        ("`a_ref. 像事件 (参考：各配对独立跨过门槛)`", gapp),
        ("`b. 不像的齿轮信号`", gb),
        ("`c. 同序列同配对同方向顺势状态随机 K`", gc),
    ):
        lines.append(
            f"| {g_lbl} | `{g_obj['count']}` | `{g_obj['Seg_050']:.4f}` | `{g_obj['SegLoss_050']:.4f}` | `{g_obj['SegNone_050']:.4f}` | "
            f"`{g_obj['Seg_025']:.4f}` | `{g_obj['Seg_100']:.4f}` | `{g_obj['FwdZ_mean']:+.4f}` | `{g_obj['FwdZ_median']:+.4f}` | "
            f"`{g_obj['FwdZ_gt0_share']:.4f}` | `{g_obj['MFEz_mean']:.4f}` | `{g_obj['MAEz_mean']:.4f}` |"
        )
    lines.append("")
    lines.append("| 成对比较 | `ΔSeg (U=0.5)` | `Seg` 簇 `z` | `ΔSeg (U=0.25)` | `ΔSeg (U=1.0)` | `ΔFwdZ` 均值 | `FwdZ` 簇 `z` | `Δ(FwdZ>0)` | `ΔMFEz` | `ΔMAEz` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for c_lbl, c_obj in (
        ("`a - c (主判读：像事件 vs 同状态随机 K)`", cmp_ac),
        ("`a - b (像事件 vs 不像的齿轮信号)`", cmp_ab),
        ("`a_ref - c (各配对独立像事件 vs 随机 K)`", cmp_appc),
    ):
        lines.append(
            f"| {c_lbl} | `{c_obj['Seg_050']['diff']:+.4f}` | `{c_obj['Seg_050']['z_diff']:+.3f}` | "
            f"`{c_obj['Seg_025']['diff']:+.4f}` | `{c_obj['Seg_100']['diff']:+.4f}` | "
            f"`{c_obj['FwdZ']['diff']:+.4f}` | `{c_obj['FwdZ']['z_diff']:+.3f}` | "
            f"`{c_obj['FwdZ_gt0']['diff']:+.4f}` | `{c_obj['MFEz']['diff']:+.4f}` | `{c_obj['MAEz']['diff']:+.4f}` |"
        )
    lines.append("")

    lines.append("### (三) 按趋势背景分层（仅作描述，不进过关线：看“像的位置在顺大势时和不在顺大势时，后面的走势差多少”）")
    lines.append("")
    lines.append("#### (A) 按“彩虹”（`t` 当根 `MA35, MA60, MA120` 按顺势方向排好：`有` vs `没有`）分层")
    lines.append("")
    lines.append("| 彩虹状态 | `n_a` | `n_b` | `n_c` | `a Seg(0.5)` | `b Seg(0.5)` | `c Seg(0.5)` | `a-c ΔSeg` | `a-c Seg z` | `a-b ΔSeg` | `a FwdZ` 均值 | `c FwdZ` 均值 | `a-c ΔFwdZ` | `a-c FwdZ z` | `a-b ΔFwdZ` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in s2["stratified_by_rainbow"]:
        lines.append(
            f"| `{r['stratum']}` | `{r['n_a']}` | `{r['n_b']}` | `{r['n_c']}` | "
            f"`{r['a_Seg_050']:.4f}` | `{r['b_Seg_050']:.4f}` | `{r['c_Seg_050']:.4f}` | `{r['diff_ac_Seg_050']:+.4f}` | `{r['z_ac_Seg_050']:+.3f}` | `{r['diff_ab_Seg_050']:+.4f}` | "
            f"`{r['a_FwdZ_mean']:+.4f}` | `{r['c_FwdZ_mean']:+.4f}` | `{r['diff_ac_FwdZ']:+.4f}` | `{r['z_ac_FwdZ']:+.3f}` | `{r['diff_ab_FwdZ']:+.4f}` |"
        )
    lines.append("")
    lines.append("#### (B) 按单图大河（`_compute_single_chart_river_state` 三态：`顺大河` / `中间` / `逆大河`）分层")
    lines.append("")
    lines.append("| 大河状态 | `n_a` | `n_b` | `n_c` | `a Seg(0.5)` | `b Seg(0.5)` | `c Seg(0.5)` | `a-c ΔSeg` | `a-c Seg z` | `a-b ΔSeg` | `a FwdZ` 均值 | `c FwdZ` 均值 | `a-c ΔFwdZ` | `a-c FwdZ z` | `a-b ΔFwdZ` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in s2["stratified_by_river"]:
        lines.append(
            f"| `{r['stratum']}` | `{r['n_a']}` | `{r['n_b']}` | `{r['n_c']}` | "
            f"`{r['a_Seg_050']:.4f}` | `{r['b_Seg_050']:.4f}` | `{r['c_Seg_050']:.4f}` | `{r['diff_ac_Seg_050']:+.4f}` | `{r['z_ac_Seg_050']:+.3f}` | `{r['diff_ab_Seg_050']:+.4f}` | "
            f"`{r['a_FwdZ_mean']:+.4f}` | `{r['c_FwdZ_mean']:+.4f}` | `{r['diff_ac_FwdZ']:+.4f}` | `{r['z_ac_FwdZ']:+.3f}` | `{r['diff_ab_FwdZ']:+.4f}` |"
        )
    lines.append("")

    lines.append("### (四) 第二步按周期分层（`a` vs `b` vs `c`）")
    lines.append("")
    lines.append("| 周期 | `n_a` | `n_b` | `n_c` | `a Seg(0.5)` | `b Seg(0.5)` | `c Seg(0.5)` | `a-c ΔSeg` | `a FwdZ` | `b FwdZ` | `c FwdZ` | `a-c ΔFwdZ` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in s2["stratified_by_timeframe"]:
        lines.append(
            f"| `{r['stratum']}` | `{r['n_a']}` | `{r['n_b']}` | `{r['n_c']}` | "
            f"`{r['a_Seg_050']:.4f}` | `{r['b_Seg_050']:.4f}` | `{r['c_Seg_050']:.4f}` | `{r['diff_ac_Seg_050']:+.4f}` | "
            f"`{r['a_FwdZ_mean']:+.4f}` | `{r['b_FwdZ_mean']:+.4f}` | `{r['c_FwdZ_mean']:+.4f}` | `{r['diff_ac_FwdZ']:+.4f}` |"
        )
    lines.append("")

    lines.append("### (五) 第二步按品种分层（`a` vs `b` vs `c`）")
    lines.append("")
    lines.append("| 品种根 | `n_a` | `n_b` | `n_c` | `a Seg(0.5)` | `b Seg(0.5)` | `c Seg(0.5)` | `a-c ΔSeg` | `a FwdZ` | `b FwdZ` | `c FwdZ` | `a-c ΔFwdZ` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in s2["stratified_by_symbol"]:
        lines.append(
            f"| `{r['stratum']}` | `{r['n_a']}` | `{r['n_b']}` | `{r['n_c']}` | "
            f"`{r['a_Seg_050']:.4f}` | `{r['b_Seg_050']:.4f}` | `{r['c_Seg_050']:.4f}` | `{r['diff_ac_Seg_050']:+.4f}` | "
            f"`{r['a_FwdZ_mean']:+.4f}` | `{r['b_FwdZ_mean']:+.4f}` | `{r['c_FwdZ_mean']:+.4f}` | `{r['diff_ac_FwdZ']:+.4f}` |"
        )
    lines.append("")

    lines.append("### (六) 第二步按得分最高的配对分层（`a` vs `b` vs `c`）")
    lines.append("")
    lines.append("| 最高分配对 | `n_a` | `n_b` | `n_c` | `a Seg(0.5)` | `b Seg(0.5)` | `c Seg(0.5)` | `a-c ΔSeg` | `a FwdZ` | `b FwdZ` | `c FwdZ` | `a-c ΔFwdZ` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in s2["stratified_by_pair"]:
        lines.append(
            f"| `{r['stratum']}` | `{r['n_a']}` | `{r['n_b']}` | `{r['n_c']}` | "
            f"`{r['a_Seg_050']:.4f}` | `{r['b_Seg_050']:.4f}` | `{r['c_Seg_050']:.4f}` | `{r['diff_ac_Seg_050']:+.4f}` | "
            f"`{r['a_FwdZ_mean']:+.4f}` | `{r['b_FwdZ_mean']:+.4f}` | `{r['c_FwdZ_mean']:+.4f}` | `{r['diff_ac_FwdZ']:+.4f}` |"
        )
    lines.append("")

    lines.append("### (七) 按分数五等分（`Q1~Q5`）的 `Seg` 与 `FwdZ`（带按簇标准误）")
    lines.append("")
    lines.append("#### (A) 顺势状态背景池 `c` 按相似度分数五等分（`Q1` 最不像 → `Q5` 最像）")
    lines.append("")
    lines.append("| 五分位 | 样本数 | 分数区间 `[min, max]` | `Seg (U=0.5)` 均值 | `Seg` 簇 `SE` | `FwdZ` 均值 | `FwdZ` 簇 `SE` | `FwdZ` 中位数 | `FwdZ > 0` 占比 | `MFEz` 均值 | `MAEz` 均值 |")
    lines.append("|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for q in s2["quintiles_c_pool"]:
        lines.append(
            f"| `{q['quintile']}` | `{q['count']}` | `[{q['score_min']:.4f}, {q['score_max']:.4f}]` | "
            f"`{q['Seg_050_mean']:.4f}` | `{q['Seg_050_se']:.4f}` | `{q['FwdZ_mean']:+.4f}` | `{q['FwdZ_se']:.4f}` | "
            f"`{q['FwdZ_median']:+.4f}` | `{q['FwdZ_gt0_share']:.4f}` | `{q['MFEz_mean']:.4f}` | `{q['MAEz_mean']:.4f}` |"
        )
    lines.append("")
    lines.append("#### (B) “像”事件 `a`（过门槛后）内部按相似度分数五等分（`Q1` → `Q5`）")
    lines.append("")
    lines.append("| 五分位 | 样本数 | 分数区间 `[min, max]` | `Seg (U=0.5)` 均值 | `Seg` 簇 `SE` | `FwdZ` 均值 | `FwdZ` 簇 `SE` | `FwdZ` 中位数 | `FwdZ > 0` 占比 | `MFEz` 均值 | `MAEz` 均值 |")
    lines.append("|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for q in s2["quintiles_a_events"]:
        lines.append(
            f"| `{q['quintile']}` | `{q['count']}` | `[{q['score_min']:.4f}, {q['score_max']:.4f}]` | "
            f"`{q['Seg_050_mean']:.4f}` | `{q['Seg_050_se']:.4f}` | `{q['FwdZ_mean']:+.4f}` | `{q['FwdZ_se']:.4f}` | "
            f"`{q['FwdZ_median']:+.4f}` | `{q['FwdZ_gt0_share']:.4f}` | `{q['MFEz_mean']:.4f}` | `{q['MAEz_mean']:.4f}` |"
        )
    lines.append("")

    lines.append("### (八) 附带描述表：五个版本下与“像”事件 `a` 在 `±3` 根内重合的齿轮信号 vs 其余齿轮信号（扣 2 tick 净 R）")
    lines.append("")
    lines.append("| 版本 | 离场方式 | 重合齿轮笔数 | 重合组均值 (`Net-2t R`) | 重合组簇 `SE` | 其余齿轮笔数 | 其余组均值 (`Net-2t R`) | 其余组簇 `SE` | 差值 (`重合 - 其余`) | 差值簇 `SE` | 簇 `z` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for vk in ("P1_M2", "P1_M1", "P2_M2", "P3_M2", "Base_TC"):
        v_obj = s2["versions"][vk]
        gco_v = v_obj["gear_coincidence"]
        for ex_lbl, ex_key in (("`X-0`", "X0_net2t"), ("`X-CH3`", "XCH3_net2t")):
            ex_c = gco_v[ex_key]
            lines.append(
                f"| `{v_obj['label']}` | {ex_lbl} | `{gco_v['coincide_count']}` | `{ex_c['mean_a']:+.4f}` | `{ex_c['se_a']:.4f}` | "
                f"`{gco_v['remaining_count']}` | `{ex_c['mean_b']:+.4f}` | `{ex_c['se_b']:.4f}` | "
                f"`{ex_c['diff']:+.4f}` | `{ex_c['se_diff']:.4f}` | `{ex_c['z_diff']:+.3f}` |"
            )
    lines.append("")

    # 五、版本全记与自检
    lines.append("## 五、版本全记与防前视截断自检")
    lines.append("")
    lines.append(
        f"- **版本全记**：第一步和第二步均完整报告 `{gov['versions_tested']['step1_eye_recognition_versions']}` 个版本（`P1+M2` 主、`P1+M1` 对照、`P2+M2` 对照、`P3+M2` 只用 `5/10` 对照、`Base_TC` 基线）；"
        f"第二步判读 `{gov['versions_tested']['step2_forward_judgment_metrics']}` 个主走势指标（`Seg U=0.5` 与 `FwdZ H=2*s`），另报 `U=0.25`、`U=1.0`、按趋势背景（彩虹与大河三态）分层及齿轮重合 `X-0 / X-CH3` 作参考描述。"
    )
    lines.append(
        f"- **锚定截断与负向变异自检**：抽取 `{aud['checked']}` 个正例样本，将 K 线截断至 `t` 收盘重算 64 维轨迹，不一致笔数 `{aud['truncation_diffs']}`；"
        f"故意向后偷看 `1` 根 K 线的负向变异探针捕获 `{aud['negative_mutation_caught']}/{aud['checked']}`，自检状态 `{aud['status']}`。"
    )
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
