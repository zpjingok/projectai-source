#!/usr/bin/env python3
"""Run 77 (Claude): cost table for the 15 instruments. Not a backtest.

Inputs are typed in below, each with a source tag:
  OFF = official exchange text, taken from ZPJ's collected report
        e08_backtest/runs/cn-futures-costs-2026-11-11.md (settlement prices of 2026-11-11)
  3RD = third-party pages found by Claude's web search on 2026-11-11 (not confirmed against the exchange notice)
  GEN = standard contract spec that the report could not fetch from the exchange (tick matches core_v1 TICK_MAP)
  IDX = price is the last KQ.i weighted-index close in our own data at 2026-11-11 15:00 (proxy, not a settlement price)
Outputs: cost_table.json and cost_table.md (all numbers in the .md come from the .json).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
import e08_backtest.core_v1.data as core_data  # noqa: E402

# fee = ("lot", yuan per lot) or ("bp", parts per ten-thousand of turnover)
ROWS = [
    # code, name, multiplier, tick, price, price_src, fee_open, fee_close_today, fee_close_yday, fee_src, spec_src, note
    ("CFFEX.IM", "中证1000股指", 200, 0.2, 6628.4, "OFF", ("bp", 0.23), ("bp", 2.3), ("bp", 0.23), "OFF", "OFF", ""),
    ("CZCE.OI", "菜油", 10, 1.0, 9844.0, "OFF", ("lot", 2.0), ("lot", 2.0), ("lot", 2.0), "OFF", "GEN", "乘数 10 吨/手是通用规格，报告没取到官方原文"),
    ("CZCE.SA", "纯碱", 20, 1.0, 968.0, "OFF", ("bp", 1.0), ("bp", 1.0), ("bp", 1.0), "3RD", "OFF", "官方表写\"比例值 1\"没写单位；按第三方说的万分之 1 算"),
    ("CZCE.SH", "烧碱", 30, 1.0, 1556.0, "OFF", ("bp", 1.0), ("lot", 0.0), ("bp", 1.0), "3RD", "OFF", "开仓按第三方说的万分之 1 算；平今 0 是官方数"),
    ("DCE.jm", "焦煤", 60, 0.5, 1393.2, "IDX", ("bp", 1.0), ("bp", 1.0), ("bp", 1.0), "3RD", "GEN", "大商所官网没取到"),
    ("DCE.lh", "生猪", 16, 5.0, 10320.0, "IDX", ("bp", 1.0), ("bp", 2.0), ("bp", 1.0), "3RD", "GEN", "大商所官网没取到；另一个第三方页面写开仓万分之 2"),
    ("DCE.p", "棕榈油", 10, 2.0, 9065.0, "IDX", ("lot", 2.5), ("lot", 2.5), ("lot", 2.5), "3RD", "GEN", "大商所官网没取到"),
    ("GFEX.lc", "碳酸锂", 1, 20.0, 88793.0, "IDX", ("bp", 0.8), ("bp", 0.8), ("bp", 0.8), "OFF", "OFF", "最小变动价位 2024-12-17 结算起由 50 改为 20；2026-09-22 起每次开仓至少 2 手"),
    ("INE.sc", "原油", 1000, 0.1, 584.1, "OFF", ("lot", 20.0), ("lot", 0.0), ("lot", 20.0), "OFF", "OFF", ""),
    ("SHFE.ao", "氧化铝", 20, 1.0, 2643.0, "OFF", ("bp", 1.0), ("bp", 1.0), ("bp", 1.0), "OFF", "OFF", ""),
    ("SHFE.br", "丁二烯橡胶", 5, 5.0, 15185.0, "OFF", ("bp", 0.2), ("bp", 0.2), ("bp", 0.2), "OFF", "OFF", ""),
    ("SHFE.ni", "镍", 1, 10.0, 121970.0, "OFF", ("lot", 3.0), ("lot", 3.0), ("lot", 3.0), "OFF", "OFF", ""),
    ("SHFE.ru", "橡胶", 10, 5.0, 19195.0, "OFF", ("lot", 3.0), ("lot", 0.0), ("lot", 3.0), "OFF", "OFF", ""),
    ("SHFE.sn", "锡", 1, 10.0, 349060.0, "OFF", ("lot", 3.0), ("lot", 3.0), ("lot", 3.0), "OFF", "OFF", ""),
    ("SHFE.sp", "纸浆", 10, 2.0, 4692.0, "OFF", ("bp", 0.2), ("bp", 0.0), ("bp", 0.2), "OFF", "OFF", ""),
]


def fee_yuan(fee, turnover):
    kind, v = fee
    return v if kind == "lot" else turnover * v / 10000.0


out = []
for code, name, mult, tick, price, psrc, fo, fct, fcy, fsrc, ssrc, note in ROWS:
    turnover = price * mult
    tick_yuan = tick * mult
    intraday = fee_yuan(fo, turnover) + fee_yuan(fct, turnover)
    overnight = fee_yuan(fo, turnover) + fee_yuan(fcy, turnover)
    core_tick = core_data.get_symbol_tick(code)
    row = {
        "code": code, "name": name, "multiplier": mult, "tick": tick, "tick_yuan": round(tick_yuan, 4),
        "price": price, "price_src": psrc, "fee_src": fsrc, "spec_src": ssrc, "note": note,
        "core_v1_tick": core_tick, "core_tick_matches": abs(core_tick - tick) < 1e-9,
        "fee_intraday_yuan": round(intraday, 3), "fee_intraday_ticks": round(intraday / tick_yuan, 3),
        "fee_overnight_yuan": round(overnight, 3), "fee_overnight_ticks": round(overnight / tick_yuan, 3),
    }
    # all-in scenarios, in ticks per round trip: broker charges k x the exchange fee, plus slippage in ticks
    for k in (1, 3):
        for slip in (1, 2):
            row[f"intraday_x{k}_slip{slip}"] = round(k * intraday / tick_yuan + slip, 2)
            row[f"overnight_x{k}_slip{slip}"] = round(k * overnight / tick_yuan + slip, 2)
    out.append(row)

(HERE / "cost_table.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

L = []
L.append("# 15 个品种的成本表（Claude Run 77，2026-11-11）\n")
L.append("> 不是回测。输入来自 ZPJ 收集的 `e08_backtest/runs/cn-futures-costs-2026-11-11.md`（官方原文，11-11 结算价），缺的部分用 Claude 当天网上搜到的第三方数字补，逐行标了来源。数字由 `build_cost_table.py` 生成，见 `cost_table.json`。\n")
L.append("来源标记：官 = 交易所官方原文；三 = 第三方网页，没对到交易所公告；通 = 通用合约规格，报告没取到官方原文；指 = 价格用我们数据里加权指数 11-11 15:00 前最后一个收盘价代替。\n")
L.append("## 一、交易所手续费，一开一平合几个 tick\n")
L.append("| 品种 | 1 tick 合多少元 / 手 | 当天进出（开仓 + 平今） | 隔夜（开仓 + 平昨） | 来源（费 / 规格 / 价） | 备注 |")
L.append("|---|---:|---:|---:|---|---|")
tag = {"OFF": "官", "3RD": "三", "GEN": "通", "IDX": "指"}
for r in out:
    L.append(f"| {r['name']} `{r['code']}` | {r['tick_yuan']:g} | {r['fee_intraday_yuan']:.2f} 元 = **{r['fee_intraday_ticks']:.2f} tick** | {r['fee_overnight_yuan']:.2f} 元 = {r['fee_overnight_ticks']:.2f} tick | {tag[r['fee_src']]} / {tag[r['spec_src']]} / {tag[r['price_src']]} | {r['note']} |")
L.append("\n## 二、加上期货公司加收和滑点，一开一平总共合几个 tick（当天进出）\n")
L.append("期货公司收多少没有公开的行业数字。这里给两头：只收交易所标准（×1）、收交易所标准的 3 倍（×3，报告里东方财富期货公示上限的例子）。滑点按 1 tick 和 2 tick 各算一遍。ZPJ 自己的费率要看结算单。\n")
L.append("| 品种 | ×1 费 + 1 tick 滑点 | ×1 费 + 2 tick | ×3 费 + 1 tick | ×3 费 + 2 tick | 回测现在扣的 |")
L.append("|---|---:|---:|---:|---:|---|")
for r in out:
    L.append(f"| {r['name']} | {r['intraday_x1_slip1']:.2f} | {r['intraday_x1_slip2']:.2f} | {r['intraday_x3_slip1']:.2f} | {r['intraday_x3_slip2']:.2f} | 1 tick / 2 tick 两行 |")
L.append("\n## 三、和公共核心 tick 表的核对\n")
bad = [r for r in out if not r["core_tick_matches"]]
if bad:
    for r in bad:
        L.append(f"- **{r['name']} `{r['code']}`：核心里写的最小变动价位是 {r['core_v1_tick']:g}，现行是 {r['tick']:g}。** {r['note']}")
else:
    L.append("- 15 个品种全部一致。")
L.append(f"- 其余 {len(out) - len(bad)} 个品种一致。")
(HERE / "cost_table.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
