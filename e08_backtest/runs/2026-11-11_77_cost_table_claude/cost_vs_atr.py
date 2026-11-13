#!/usr/bin/env python3
"""Run 77 (Claude), part 2: how big is one round-trip cost compared with one ATR, per instrument and timeframe.
Ticks are not comparable across instruments (IM's ATR is ~100 ticks, SH 5m's is ~3), so cost is expressed as a share of ATR.
Reads cost_table.json. ATR = core_v1 ATR on the KQ.i weighted index, median of the last 2000 completed bars before the cutoff.
Tick used = the current real tick from cost_table.json (lc = 20, not core's 50)."""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402
import e08_backtest.core_v1 as core  # noqa: E402

CUTOFF = int(dt.datetime(2026, 11, 11, 15, 0, tzinfo=dt.timezone.utc).timestamp())  # bar time = Beijing wall clock stored as UTC
TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m")
rows = json.loads((HERE / "cost_table.json").read_text(encoding="utf-8"))
out = []
for r in rows:
    sym = f"KQ.i@{r['code']}"
    rec = {"code": r["code"], "name": r["name"], "tick": r["tick"], "tfs": {}}
    for tf in TFS:
        sec = core.TF_SECONDS[tf]
        raw = data_adapter.bars(ROOT, sym, tf, limit=200000, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
        bb = [b for b in raw if b.get("is_complete", True) and int(b["time"]) + sec <= CUTOFF]
        if len(bb) < 300:
            continue
        p = core.prepare_series(bb)
        a = [x for x in p["A"][-2000:] if x]
        atr_ticks = st.median(a) / r["tick"]
        rec["tfs"][tf] = {
            "n_bars": len(a), "atr_ticks": round(atr_ticks, 2),
            "best_pct_of_atr": round(100 * r["intraday_x1_slip1"] / atr_ticks, 1),
            "worst_pct_of_atr": round(100 * r["intraday_x3_slip2"] / atr_ticks, 1),
        }
    out.append(rec)
(HERE / "cost_vs_atr.json").write_text(json.dumps({"cutoff": "2026-11-11T15:00:00+08:00", "rows": out}, ensure_ascii=False, indent=1), encoding="utf-8")

L = ["\n## 四、一次成本占一根 K 平均波幅（ATR）的百分之几（当天进出）\n",
     "tick 在品种之间不能直接比（股指一根 10m 的 ATR 有一百来个 tick，烧碱 5m 只有三四个）。所以换成：一开一平的成本 ÷ 这个周期一根 K 的 ATR。每格写\"最好 ~ 最差\"：最好 = 只收交易所标准 + 1 tick 滑点，最差 = 3 倍手续费 + 2 tick 滑点。ATR 取加权指数最近 2000 根的中位数，数据截点 2026-11-11 15:00。\n",
     "| 品种 | " + " | ".join(TFS) + " |", "|---|" + "---:|" * len(TFS)]
for rec in out:
    cells = []
    for tf in TFS:
        c = rec["tfs"].get(tf)
        cells.append(f"{c['best_pct_of_atr']:.0f}% ~ {c['worst_pct_of_atr']:.0f}%" if c else "—")
    L.append(f"| {rec['name']} | " + " | ".join(cells) + " |")
L.append("\n每根 K 的 ATR 合多少个 tick：\n")
L.append("| 品种 | " + " | ".join(TFS) + " |")
L.append("|---|" + "---:|" * len(TFS))
for rec in out:
    L.append(f"| {rec['name']} | " + " | ".join(f"{rec['tfs'][tf]['atr_ticks']:.1f}" if tf in rec["tfs"] else "—" for tf in TFS) + " |")
txt = "\n".join(L) + "\n"
md = HERE / "cost_table.md"
base = md.read_text(encoding="utf-8").split("\n## 四、")[0].rstrip("\n") + "\n"
md.write_text(base + txt, encoding="utf-8")
print(txt)
