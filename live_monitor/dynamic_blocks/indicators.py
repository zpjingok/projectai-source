"""积木 1：基础只读行情读取与无退窗/有退窗基础序列计算."""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
LIVE_MONITOR_DIR = HERE.parent
ROOT = LIVE_MONITOR_DIR.parent

for _p in (LIVE_MONITOR_DIR, ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter
from signal_detector import normalize_completed_bars

MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120)


def load_completed_bars(
    symbol: str,
    timeframe: str,
    contract_id: Optional[str] = None,
    limit: int = 1000,
) -> List[Dict[str, Any]]:
    """通过 research-ui data_adapter 读取并标准化已收盘 K 线（严格不含未收盘 bar）."""
    cid = contract_id or f"tianqin:{symbol}"
    ds = data_adapter.bars(ROOT, symbol, timeframe, limit=limit, contract_id=cid, copy_result=False)
    return normalize_completed_bars(ds.get("bars", []), max_bars=limit)


def compute_sma(closes: Sequence[float], period: int) -> List[float]:
    n = len(closes)
    out = [math.nan] * n
    if n < period or period <= 0:
        return out
    s = sum(closes[:period])
    out[period - 1] = s / period
    for i in range(period, n):
        s += closes[i] - closes[i - period]
        out[i] = s / period
    return out


def compute_ema(closes: Sequence[float], period: int) -> List[float]:
    n = len(closes)
    out = [math.nan] * n
    if n < period or period <= 0:
        return out
    alpha = 2.0 / (period + 1.0)
    prev = sum(closes[:period]) / period
    out[period - 1] = prev
    for i in range(period, n):
        prev = alpha * closes[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def compute_atr(bars: Sequence[Dict[str, Any]], period: int = 14) -> List[float]:
    n = len(bars)
    out = [math.nan] * n
    if n == 0:
        return out
    trs: List[float] = []
    for i, b in enumerate(bars):
        h = float(b["high"])
        l = float(b["low"])
        if i == 0:
            tr = h - l
        else:
            pc = float(bars[i - 1]["close"])
            tr = max(h - l, abs(h - pc), abs(l - pc))
        trs.append(max(tr, 1e-9))
    if n < period:
        avg = sum(trs) / n
        return [avg] * n
    s = sum(trs[:period])
    out[period - 1] = s / period
    for i in range(period, n):
        s += trs[i] - trs[i - period]
        out[i] = s / period
    for i in range(period - 1):
        out[i] = out[period - 1]
    return out
