#!/usr/bin/env python3
"""Run 77 (Claude), part 3: ZPJ's own fills (futures sheet only), read-only.
Usage: python -I real_fills.py <trades.json made by the stdlib xlsx reader>
1) real fee rate per product vs the exchange rate in cost_table.json  -> what the broker actually adds
2) round trips by FIFO matching inside each contract (the sheet's own P&L column is marked to the previous
   settlement for positions held overnight, so it is not the trade's own P&L)
Writes real_fills.json and real_fills.md next to this script. No names or account numbers are in the sheet."""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from collections import defaultdict, deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sheets = json.load(open(sys.argv[1], encoding="utf-8"))
rows = sheets["xl/worksheets/sheet1.xml"]
hdr = rows[1]
recs = [dict(zip(hdr, r + [None] * (len(hdr) - len(r)))) for r in rows[2:] if r and r[0] and re.match(r"\d{4}-\d{2}-\d{2}", str(r[0]))]

cost = {r["code"].split(".")[1].upper(): r for r in json.loads((HERE / "cost_table.json").read_text(encoding="utf-8"))}
EXTRA = {"AU": (1000, 0.02)}  # multiplier, tick for products outside the 15


def prod(contract):
    return re.match(r"[A-Za-z]+", contract).group(0).upper()


fills = []
for r in recs:
    p = prod(r["合约"])
    c = cost.get(p)
    mult = c["multiplier"] if c else EXTRA.get(p, (None, None))[0]
    tick = c["tick"] if c else EXTRA.get(p, (None, None))[1]
    t = dt.datetime.strptime(f"{r['实际成交日期']} {r['成交时间']}", "%Y-%m-%d %H:%M:%S")
    fills.append({"contract": r["合约"], "prod": p, "t": t, "side": 1 if r["买/卖"] == "买" else -1, "price": float(r["成交价"]), "lots": int(float(r["手数"])),
                  "turnover": float(r["成交额"]), "oc": r["开/平"], "fee": float(r["手续费"] or 0), "mult": mult, "tick": tick})
fills.sort(key=lambda x: x["t"])

# 1) fee rates
fee_stat = defaultdict(lambda: {"n": 0, "turnover": 0.0, "fee": 0.0, "lots": 0, "zero_fee_closes": 0})
for f in fills:
    s = fee_stat[(f["prod"], f["oc"])]
    s["n"] += 1; s["lots"] += f["lots"]
    if f["fee"] == 0:
        s["zero_fee_closes"] += 1
    else:
        s["turnover"] += f["turnover"]; s["fee"] += f["fee"]

# 2) FIFO round trips
book = defaultdict(deque)
trips, unmatched = [], 0
for f in fills:
    q = book[f["contract"]]
    if f["oc"] == "开":
        for _ in range(f["lots"]):
            q.append({**f, "fee1": f["fee"] / f["lots"]})
        continue
    for _ in range(f["lots"]):
        op = next((o for o in q if o["side"] == -f["side"]), None)
        if op is None:
            unmatched += 1
            continue
        q.remove(op)
        pts = op["side"] * (f["price"] - op["price"])
        fee = op["fee1"] + f["fee"] / f["lots"]
        trips.append({"contract": f["contract"], "prod": f["prod"], "side": op["side"], "open_t": op["t"].isoformat(sep=" "), "close_t": f["t"].isoformat(sep=" "),
                      "open_p": op["price"], "close_p": f["price"], "ticks": round(pts / f["tick"], 2) if f["tick"] else None,
                      "gross": round(pts * f["mult"], 2) if f["mult"] else None, "fee": round(fee, 2), "fee_ticks": round(fee / (f["tick"] * f["mult"]), 3) if f["mult"] else None,
                      "hold_min": round((f["t"] - op["t"]).total_seconds() / 60, 1)})
still_open = sum(len(q) for q in book.values())
for t in trips:
    t["net"] = round(t["gross"] - t["fee"], 2) if t["gross"] is not None else None

ok = [t for t in trips if t["net"] is not None]
wins = [t for t in ok if t["net"] > 0]
loss = [t for t in ok if t["net"] <= 0]
summ = {
    "fills": len(fills), "round_trips_lots": len(ok), "closes_without_open_in_window": unmatched, "lots_still_open": still_open,
    "gross": round(sum(t["gross"] for t in ok), 2), "fees": round(sum(t["fee"] for t in ok), 2), "net": round(sum(t["net"] for t in ok), 2),
    "all_fees_in_sheet": round(sum(f["fee"] for f in fills), 2),
    "win_lots": len(wins), "loss_lots": len(loss),
    "avg_win_ticks": round(sum(t["ticks"] for t in wins) / len(wins), 2) if wins else None,
    "avg_loss_ticks": round(sum(t["ticks"] for t in loss) / len(loss), 2) if loss else None,
    "avg_win_yuan": round(sum(t["net"] for t in wins) / len(wins), 2) if wins else None,
    "avg_loss_yuan": round(sum(t["net"] for t in loss) / len(loss), 2) if loss else None,
    "median_hold_min_win": sorted(t["hold_min"] for t in wins)[len(wins) // 2] if wins else None,
    "median_hold_min_loss": sorted(t["hold_min"] for t in loss)[len(loss) // 2] if loss else None,
}
by_prod = defaultdict(lambda: {"lots": 0, "gross": 0.0, "fee": 0.0, "net": 0.0, "wins": 0, "fee_ticks_sum": 0.0})
for t in ok:
    b = by_prod[t["prod"]]
    b["lots"] += 1; b["gross"] += t["gross"]; b["fee"] += t["fee"]; b["net"] += t["net"]; b["wins"] += t["net"] > 0; b["fee_ticks_sum"] += t["fee_ticks"]

out = {"summary": summ, "by_product": {k: {**{a: round(v, 2) if isinstance(v, float) else v for a, v in b.items()}} for k, b in by_prod.items()},
       "fee_rates": {f"{k[0]}|{k[1]}": {**v, "bp_of_turnover": round(1e4 * v["fee"] / v["turnover"], 4) if v["turnover"] else None,
                                        "yuan_per_lot": round(v["fee"] / max(v["lots"] - v["zero_fee_closes"], 1), 3)} for k, v in fee_stat.items()},
       "trips": trips}
(HERE / "real_fills.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

L = ["# ZPJ 自己的成交（2026-10-29 ~ 2026-11-11，期货部分）：实际手续费和进出统计（Claude Run 77）\n",
     "> 输入：`MiniProjects/成交明细_2026-10-29_至_2026-11-11.xlsx` 的期货表（只读）。数字由 `real_fills.py` 生成，见 `real_fills.json`。期权那张表没算。\n",
     "## 一、实际手续费率（和交易所标准比）\n",
     "| 品种 | 开 / 平 | 笔数 | 有收费的成交额 | 手续费 | 合成交额万分之几 | 平均每手 | 免费的平仓笔数（平今免收） |", "|---|---|---:|---:|---:|---:|---:|---:|"]
for k in sorted(out["fee_rates"]):
    v = out["fee_rates"][k]; p, oc = k.split("|")
    L.append(f"| {p} | {oc} | {v['n']} | {v['turnover']:.0f} | {v['fee']:.2f} | {v['bp_of_turnover'] if v['bp_of_turnover'] is not None else '—'} | {v['yuan_per_lot']} | {v['zero_fee_closes']} |")
s = summ
L += ["\n## 二、一进一出的统计（同一合约先开先平配对，按手算）\n",
      f"- 成交 {s['fills']} 笔；配成 {s['round_trips_lots']} 手完整进出；{s['closes_without_open_in_window']} 手平仓的开仓在 10-29 之前（没算）；{s['lots_still_open']} 手到 11-11 还没平（没算）。",
      f"- 毛盈亏 {s['gross']:.0f} 元，手续费 {s['fees']:.0f} 元，净 {s['net']:.0f} 元。（表里全部期货手续费合计 {s['all_fees_in_sheet']:.0f} 元。）",
      f"- 赚的 {s['win_lots']} 手，平均 +{s['avg_win_ticks']} tick / {s['avg_win_yuan']:.0f} 元，持有时间中位数 {s['median_hold_min_win']} 分钟。",
      f"- 亏的 {s['loss_lots']} 手，平均 {s['avg_loss_ticks']} tick / {s['avg_loss_yuan']:.0f} 元，持有时间中位数 {s['median_hold_min_loss']} 分钟。\n",
      "| 品种 | 手数 | 赚的手数 | 毛盈亏 | 手续费 | 净 | 平均每手手续费合几个 tick |", "|---|---:|---:|---:|---:|---:|---:|"]
for p, b in sorted(out["by_product"].items(), key=lambda kv: kv[1]["net"]):
    L.append(f"| {p} | {b['lots']} | {b['wins']} | {b['gross']:.0f} | {b['fee']:.0f} | {b['net']:.0f} | {b['fee_ticks_sum'] / b['lots']:.2f} |")
L += ["\n## 三、逐笔\n", "| 合约 | 方向 | 开仓 | 平仓 | 开价 | 平价 | tick | 毛 | 费 | 净 | 持有分钟 |", "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
for t in trips:
    L.append(f"| {t['contract']} | {'多' if t['side'] == 1 else '空'} | {t['open_t'][5:16]} | {t['close_t'][5:16]} | {t['open_p']:g} | {t['close_p']:g} | {t['ticks']} | {t['gross']} | {t['fee']} | {t['net']} | {t['hold_min']} |")
(HERE / "real_fills.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L[:len(L) - len(trips) - 3]))
print("products without spec:", sorted({f['prod'] for f in fills if f['mult'] is None}))
