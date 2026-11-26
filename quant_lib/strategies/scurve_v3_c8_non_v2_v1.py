"""策略组装配方：S弯v3·C8新增补漏（`C8_MacroOrC2` 5m..1d + `C8_MacroOrC2_3mC2Only` 3m，严格因果去重 V2 重合点）。

定位：
  - 严格保留全周期看图视角（含 `15m`、`3m` 及 `5m..1d`），仅供 `live_monitor/incubator/` 预备役看板日常看图与事后真走势观察，不改冻结 `Run 196 V2`、`c8_macro_or_c2.py`、`v3_unified.py` 及正式影子 `#1~#26`。
  - **数学定义与因果规则**：
    1. 入场底座：
       - `3m` 启用高纯度 `variant = "C8_MacroOrC2_3mC2Only"`（在 `C8_MacroOrC2` 基础上强制 `is_c2_cons == True`，即大块盘整 `CI_40>=56 & ER_40<=0.20 & flips_35>=4 & len>=10` 初破同向离箱 `C2_POST_CONS_DEPARTURE`）；
       - `5m..1d`（含 `15m`）启用 `variant = "C8_MacroOrC2"`（`V3b_RoleAndBar` 跨 `5_10_20 / 10_20_35 / 20_35_60` 三尺度并集 + `C8` 结构门控：`wave_causal == 1`、`s_line_or_a2l`、强棒 `u_max_sp>=1.50 & ut_m>=0.70` 豁免实体门槛；`5m..120m` 要求顺大线 `WithMacroTrend` 或 `is_c2_cons == True`），统一 `min_stop_ticks = 8.0` 脉冲极值止损。
    2. **严格因果 Non-V2 去重（仅看 `0 <= j - j_V2 <= 2`，严禁读取 `j_V2 > j`）**：
       - 对 `tf != "3m"`（预备役面板已同时挂载 `V2` 四条基础流 `("5_10_20", "10_20_35") x ("track1_b4", "track2_b5")`），单次预计算 `v2_dual_track_engine.precompute_engine_context` 并扫描全部 4 条流（带 `min_stop_ticks = 8.0` 统一止损过滤），若同 `(sym, tf, side)` 在当前棒或前 2 根内（`{j, j-1, j-2}`）已出现过 `V2` 入场信号，则跳过该 `C8` 信号；
       - 白话含义：图上 `V2` 标签保留高盈亏比原生买点，本配方只补充 `V2` 未抓住的 `20-35-60` 慢轨与 `S-0744 / S-0584` 盘整初破补漏点，消灭同位置刷屏叠标。
    3. 离场标尺：挂载 `runner.py` 原生因果 `X-CH3_Wait3R`（`enable_live_tail=True`）。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.entries.s_curve import c8_macro_or_c2 as c8_eng  # noqa: E402
from quant_lib.entries.s_curve import v2_core, v2_dual_track_engine as eng_v2  # noqa: E402
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, compute_unified_stop, safe_tick  # noqa: E402

STRATEGY_ID = "cand_scurve_v3_c8_non_v2"
LABEL = "S弯v3·C8新增补漏"
START_DATE = "2026-11-25"
TIMEFRAMES = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
EXIT_SCHEME = "X-CH3_Wait3R"

MIN_STOP_TICKS = 8.0
CAUSAL_V2_LOOKBACK_BARS = 2


def ENTRY_FN(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Scan C8_MacroOrC2 (C8_MacroOrC2_3mC2Only on 3m) and causally filter V2 overlaps in [j-2, j]."""
    _ = bars_by_tf
    if not bars or len(bars) < 70:
        return []

    tick = float(safe_tick(symbol, bars))
    if not (math.isfinite(tick) and tick > 0.0):
        return []

    o_raw, h_raw, l_raw, c_raw = bars_to_ohlc(bars)
    variant = "C8_MacroOrC2_3mC2Only" if tf == "3m" else "C8_MacroOrC2"
    hits = c8_eng.scan_c8_macro_or_c2(
        o_raw,
        h_raw,
        l_raw,
        c_raw,
        tf,
        tick=tick,
        min_stop_ticks=MIN_STOP_TICKS,
        min_j=0,
        variant=variant,
    )
    if not hits:
        return []

    v2_js_by_side: dict[int, set[int]] = {1: set(), -1: set()}
    if tf != "3m":
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tf_sec = int(v2_core._TF_SECONDS.get(tf, 3600))
        ctx_v2 = eng_v2.precompute_engine_context(
            o_raw, h_raw, l_raw, c_raw, times, tf_sec=tf_sec, shift_p0=True
        )
        for sc in v2_core.SUPPORTED_SCALES:
            scans = eng_v2.scan_series_dual_track(ctx_v2, scale_key=sc, min_j=0)
            for tk in v2_core.SUPPORTED_TRACKS:
                for vh in scans[tk]:
                    jv = int(vh["j"])
                    sdv = int(vh["side"])
                    tpk = int(vh["t_pk"])
                    ep_v = float(c_raw[jv])
                    if not (math.isfinite(ep_v) and ep_v > 0.0):
                        continue
                    sl_v, rk_v = compute_unified_stop(h_raw, l_raw, c_raw, tpk, jv, sdv, tick)
                    if math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and (rk_v / tick) >= MIN_STOP_TICKS:
                        v2_js_by_side[sdv].add(jv)

    out: list[dict[str, Any]] = []
    for ev in hits:
        j = int(ev["j"])
        side = int(ev["side"])
        v2_set = v2_js_by_side[side]
        # Strictly causal check: only j_v2 in [j - CAUSAL_V2_LOOKBACK_BARS, j] (never j_v2 > j)
        if any((j - lag) in v2_set for lag in range(CAUSAL_V2_LOOKBACK_BARS + 1)):
            continue

        entry_p = float(ev["entry_p"])
        sl_p = float(ev["sl_p"])
        risk = float(ev["risk"])
        if not (
            math.isfinite(entry_p)
            and entry_p > 0.0
            and math.isfinite(sl_p)
            and sl_p > 0.0
            and math.isfinite(risk)
            and risk > 0.0
        ):
            continue

        scale_str = str(ev["scale_key"]).replace("_", "-")
        src_tag = "C2初破" if ev["is_c2_cons"] else "顺大线"
        stop_t = int(round(risk / tick))
        out.append({
            "sig_idx": j,
            "side": side,
            "sl_price": sl_p,
            "entry_idx": j,
            "entry_p": entry_p,
            "note": f"S弯v3·C8补漏({scale_str},{src_tag}) stop={stop_t}t",
        })
    return out


detect_signals = ENTRY_FN
