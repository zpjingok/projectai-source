"""The user's three hand-drawn high-success MA relationships (2026-10-14).

Reference image: ``shotcut/均线S形态手绘/2026-10-14_三种高成功率均线关系.jpg``.
Periods are not fixed (MA5/10/20 or MA10/20/35 ...), so only the relative
roles are encoded:

* 图1: the S line makes an S (turn or flattening, counted from the bend in
  its slope onward) and stays on the trend side
  of the next longer MA throughout the pullback; that longer MA trends.
* 图2: as 图1, with at least two longer MAs trending and stacked in order.
* 图3: as 图2, but the next longer MA also makes a smaller S of its own.

The tags are descriptions to compare against labels, not rules: the scorer
never sees them.
"""
from __future__ import annotations

from typing import Any

DRAWINGS = ("图1", "图2", "图3")


def drawing(f: dict[str, Any]) -> str | None:
    s_formed = f.get("s_present") or f.get("s_turning")
    if not (s_formed and f.get("s_pb_min_gap_trend1_atr", -1.0) > 0 and f.get("trend_count", 0) >= 1):
        return None
    if f["trend_count"] >= 2 and f.get("trend1_s_recent"):
        return "图3"
    if f["trend_count"] >= 2 and f.get("trend_order_ratio") == 1.0:
        return "图2"
    return "图1"
