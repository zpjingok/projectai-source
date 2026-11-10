#!/usr/bin/env python3
"""
原样运行 run48_frozen_copy.py（Run 48 run_v48_frozen.py 的逐字节拷贝），但把 data_adapter.bars 的输出截到 CUT_WALL 之前。
原因：tianqin_live 每天往数据里追加新 K 线，Run 48 的 run48_results.json 是 2026-11-09 09:41（北京时间）跑出来的。
用法：CUT_WALL=2026-11-07T03:00 python -B repro_with_cutoff.py   （时间 = 北京墙钟，和 bar["time"] 同一口径）
不改 Run 48 任何一行代码；只在 import 之前替换 data_adapter.bars。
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

CUT = int(dt.datetime.fromisoformat(os.environ["CUT_WALL"]).replace(tzinfo=dt.timezone.utc).timestamp())
_orig_bars = data_adapter.bars


def _cut_bars(*args, **kwargs):
    res = _orig_bars(*args, **kwargs)
    return {**res, "bars": [b for b in res["bars"] if int(b["time"]) < CUT]}


data_adapter.bars = _cut_bars
runpy.run_path(str(HERE / os.environ.get("TARGET", "run48_frozen_copy.py")), run_name="__main__")
