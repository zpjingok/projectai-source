"""预备役入场轨：E1_Consensus_Causal (10-20-35) F3×F4 零前视因果强共振精选轨（D-73）。

来源：Run 172 & Run 173：
  - F3_Clean (10-20-35) 触发根 j 在 [-2..0] 获 F4_v2 强确认（保留 mean(vS_s2) > mean(vS_s1) 避免稀释纯度）
  - Run 172 因果共振 Wait3R: N=337, D57 +100.13R / 2t +92.39R (+0.2741R), DD 20.71R, z=+2.08 (20/20); 72 卡 0/37 坏卡
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_STRAT_DIR = Path(__file__).resolve().parent
if str(_STRAT_DIR) not in sys.path:
    sys.path.insert(0, str(_STRAT_DIR))

import _duckhead_core as dhc  # noqa: E402

STRATEGY_ID = "cand_duckhead_e1_consensus_10_20_35"
LABEL = "老鸭头E1共振10-20-35"
START_DATE = "2026-11-22"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "X-CH3_Wait3R"


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    f3_sigs = dhc.scan_f3_clean(bars, symbol, triad=(10, 20, 35), require_no_old=True, min_stop_ticks=8.0)
    if not f3_sigs:
        return []
    # Strict slow-line confirmation (drop_mean_vs_s2=False) preserves Run 172 high-purity consensus
    f4_sigs = dhc.scan_f4_v2(
        bars,
        symbol,
        triad=dhc.DuckHeadTriad(10, 20, 35),
        branch="standard",
        drop_mean_vs_s2=False,
        require_no_old=False,
        require_bent=False,
        require_nostril=False,
        min_stop_ticks=0.0,
    )
    f4_by_side: dict[int, set[int]] = {1: set(), -1: set()}
    for s in f4_sigs:
        f4_by_side[int(s["side"])].add(int(s["sig_idx"]))

    out: list[dict[str, Any]] = []
    for s in f3_sigs:
        j = int(s["sig_idx"])
        sd = int(s["side"])
        fs = f4_by_side[sd]
        if (j in fs) or ((j - 1) in fs) or ((j - 2) in fs):
            rec = dict(s)
            rec["note"] = "E1_Consensus " + str(s.get("note", ""))
            out.append(rec)
    return out
