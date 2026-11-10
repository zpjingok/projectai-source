#!/usr/bin/env python3
"""
原样运行目标脚本（默认 run56_copy.py = Run 56 run.py 的逐字节拷贝），但把 data_adapter.bars 的输出截到 CUT_WALL。
截法：只保留在 CUT_WALL 之前已经收盘的 K（开盘时间 + 周期秒数 <= CUT_WALL），模拟"当时跑的那一刻"能看到的数据。
时间口径 = 北京墙钟，和 bar["time"] 相同（天勤 bar 的 time 是"北京时间当 UTC 存"）。
用法：CUT_WALL=2026-11-10T14:00 TARGET=run56_copy.py ../../../.venv/bin/python -B repro_with_cutoff.py
不改目标脚本任何一行；只在它 import 之前替换 data_adapter.bars。
"""

from __future__ import annotations

import datetime as dt
import os
import runpy
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402

TF_SEC = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200,
    "240m": 14400, "1d": 86400, "2d": 172800, "4d": 345600, "5d": 432000, "8d": 691200, "20d": 1728000,
}
CUT = int(dt.datetime.fromisoformat(os.environ["CUT_WALL"]).replace(tzinfo=dt.timezone.utc).timestamp())
_orig_bars = data_adapter.bars


def _cut_bars(*args, **kwargs):
    res = _orig_bars(*args, **kwargs)
    freq = kwargs.get("frequency", args[2] if len(args) > 2 else None)
    sec = TF_SEC.get(freq, 0)
    return {**res, "bars": [b for b in res["bars"] if int(b["time"]) + sec <= CUT]}


def install() -> None:
    data_adapter.bars = _cut_bars


if __name__ == "__main__":
    install()
    runpy.run_path(str(HERE / os.environ.get("TARGET", "run56_copy.py")), run_name="__main__")
