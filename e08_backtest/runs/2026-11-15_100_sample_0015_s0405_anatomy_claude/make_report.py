"""Build report.md for Run 100 from anatomy.json only (Claude, 2026-11-15)."""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent


def main() -> None:
    j = json.loads((OUT / "anatomy.json").read_text())
    s, a, b, c, d, e, f = (
        j["sample"], j["a_pairs"], j["b_carrier_timeline"], j["c_key_bars"],
        j["d_recognizers"], j["e_forward_ledger"], j["f_evidence_lines_in_0012"],
    )
    L = []
    L.append("# Run 100：单样本解剖 STR-V2-0015/S-0405")
    L.append("")
    L.append("> 只描述一个样本，不是统计，不是回测，没有新算盈亏。数字全部由 `make_report.py` 从 `anatomy.json` 生成。")
    L.append("> 第 5 节的盈亏数字是从前向影子账本原样抄来的，读取时账本更新于 " + e["ledger_updated_at"] + "。")
    L.append("")
    L.append("## 1. 样本")
    L.append(f"- {s['contract']}，{s['timeframe']}，方向 {s['direction']}，标签 {s['groups']}，第 {s['revision']} 版。")
    L.append(f"- ZPJ 的标题：{s['title']}")
    L.append("- ZPJ 的说明：" + " ".join(s["narrative"].split()))
    L.append(f"- 标注范围 {s['marked_window'][0]} ~ {s['marked_window'][1]}；好K {s['good_k']}；入场 K {s['entry_k']}；离场框 {s['exit_box'][0]} ~ {s['exit_box'][1]}。")
    L.append(f"- 时间都是 K 线开盘时刻（北京时间）。样本 sha256 `{s['sample_sha256'][:16]}…`，行情快照 `{s['dataset_sha256'][:16]}…`。")
    L.append("")
    L.append("## 2. 每一对均线的间距：鼓包、收口、有没有反穿")
    L.append(f"起点取这段上涨前的最低点（{a['swing_low_anchor']['time']}，{a['swing_low_anchor']['low']:.0f}）。间距 = 两条线的差 ÷ ATR。")
    L.append("")
    L.append("| 均线对 | 检测器扫不扫 | 上穿时间 | 鼓包最大 | 之后 | 好K → 入场 K 之间最小间距 | 这段里间距 ≤ 0 的根数 |")
    L.append("|---|---|---|---|---|---|---|")
    for name, r in a["pairs"].items():
        if r.get("first_cross_up_after_swing_low") is None:
            after = "没有上穿"
        elif r.get("crossed_back_at"):
            after = f"{r['crossed_back_at']} 反穿"
        elif "contraction_trough_gap_atr" in r:
            after = f"没反穿；{r['contraction_trough_time']} 收到 {r['contraction_trough_gap_atr']}（鼓包的 {r['trough_over_peak']:.0%}）"
        else:
            after = "没反穿，还没收口"
        g = r["good_k_to_entry_k"]
        L.append(
            f"| {name} | {'扫' if r['scanned_by_run93_detector'] else '不扫'} | {r.get('first_cross_up_after_swing_low') or '—'} | "
            f"{r.get('bulge_peak_gap_atr', '—')} | {after} | {g['min_gap_atr']}（{g['min_time']}） | {g['bars_with_gap_at_or_below_zero']} |"
        )
    p = a["pairs"]["MA35-MA50"]
    L.append("")
    L.append(f"- MA35-MA50 的收口最低点（{p['contraction_trough_time']}）到好K 相隔 {p['bars_from_trough_to_good_k']} 根。")
    L.append("- Run 93 检测器扫的三对（MA5-MA10、MA10-MA20、MA20-MA35）在第一次回调里都反穿了。")
    L.append("")
    L.append("## 3. 各个时刻，每对均线已经多少根没反穿")
    names = list(a["pairs"].keys())
    L.append("| 时刻 | " + " | ".join(names) + " |")
    L.append("|---|" + "---|" * len(names))
    for k, row in b.items():
        L.append(f"| {k} | " + " | ".join(f"{row[n]['bars_without_cross']}（{row[n]['gap_atr']:+.2f}）" for n in names) + " |")
    L.append("")
    L.append("格子里是：连续没反穿的根数（当时的间距 ÷ ATR）。")
    L.append("")
    L.append("## 4. 关键 K 线")
    L.append("| K | 开 / 高 / 低 / 收 | 实体 | 振幅 | 开盘跳空 | 本节第一根 | 最低点刺穿后收回的均线 | 最低点离 MA20 / MA35 / MA50 / MA60 |")
    L.append("|---|---|---|---|---|---|---|---|")
    rows = [("好K", c["good_k"]), ("入场前一根", c["session_open_bar_before_entry"]), ("入场 K", c["entry_k"])]
    rows += [(f"离场框 {x['time'][-5:]}", x) for x in c["exit_box"][2:]]
    for name, x in rows:
        lm = x["low_minus_ma_atr"]
        L.append(
            f"| {name} {x['time']} | {x['open']:.0f} / {x['high']:.0f} / {x['low']:.0f} / {x['close']:.0f} | {x['body_atr']} | {x['range_atr']} | "
            f"{x['open_gap_vs_prev_close_atr']} | {'是' if x['first_bar_of_session'] else '否'} | {x['low_below_ma_then_close_above']} | "
            f"{lm['MA20']} / {lm['MA35']} / {lm['MA50']} / {lm['MA60']} |"
        )
    L.append("")
    L.append("实体、振幅、跳空、距离的单位都是 ATR（前一根的 14 根 ATR）。")
    L.append(f"- 好K 当时 MA35 / MA50 / MA60 三条线挤在 {c['good_k']['cluster_35_50_60_width_atr']} ATR 以内。")
    L.append("")
    L.append("### Run 97 识别器（基线参数）认不认得")
    L.append("| K | 单根入场 H-22 | 多根入场 H-23 | 危险K H-24 |")
    L.append("|---|---|---|---|")
    drows = [("好K", d["good_k"]), ("入场前一根", d["session_open_bar_before_entry"]), ("入场 K", d["entry_k"])]
    drows += [(f"离场框 {x['time'][-5:]}", x) for x in d["exit_box"][2:]]
    for name, x in drows:
        cell = lambda r: "认出" if r["passed"] else f"没认出（{r['reason']}）"
        L.append(f"| {name} {x['time']} | {cell(x['single_entry_H22'])} | {cell(x['multi_entry_H23'])} | {cell(x['danger_k_H24'])} |")
    L.append("")
    L.append("## 5. 同一段时间，前向影子账本在这个品种上的记录（原样抄录）")
    L.append(f"范围 {e['window'][0]} ~ {e['window'][1]}。Run 48 实盘前向在这个品种上的仓位数：{e['run48_live_positions_on_br_in_window']}。")
    L.append("")
    L.append("| 策略 | 方向 | 入场 | 入场价 | 止损价 | 止损宽度 | 止损比 MA35/50/60 最低那条高多少 | 止损离 MA20 | 结果 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in e["records"]:
        ab = r.get("at_entry_bar")
        L.append(
            f"| {r['strategy']} | {r['direction']} | {r['entry_time'][5:16].replace('T', ' ')} | {r['entry_price']:.0f} | {r['stop_price']:.0f} | "
            f"{(str(ab['risk_atr']) + ' ATR') if ab else str(r['risk_points']) + ' 点'} | {(str(ab['stop_minus_cluster_low_atr']) + ' ATR') if ab else '—'} | "
            f"{(str(ab['stop_minus_ma20_atr']) + ' ATR') if ab else '—'} | "
            f"{'已平' if r['state'] == 'closed' else '未平'}，{r['exit_time'][5:16].replace('T', ' ')} @ {r['exit_price']:.0f}，{r['ret_r']:+.2f}R |"
        )
    L.append("")
    L.append("未平仓的结果是按账本当时最后一根 K 的价格记的，不是最终结果。")
    L.append("")
    L.append("## 6. ZPJ 在 STR-V2-0012 里把哪些均线画成“回调结束的证据”（只数标注）")
    L.append(f"- {f['samples']} 个样本里 {f['samples_with_pullback_end_evidence_lines']} 个画了证据线。")
    L.append(f"- 证据线里包含检测器扫的某一对（MA5-MA10 / MA10-MA20 / MA20-MA35）的：{f['evidence_contains_a_detector_pair_5_10_or_10_20_or_20_35']} 个。")
    L.append(f"- 证据线同时有 MA3 和 MA5 的：{f['evidence_contains_ma3_and_ma5']} 个；只有 MA3 和 / 或 MA5 的：{f['evidence_is_only_ma3_and_or_ma5']} 个。")
    L.append(f"- 证据线里有 MA50 或更慢的：{f['evidence_contains_ma50_or_slower']} 个。")
    L.append("- 最常见的组合：" + "、".join(f"{k}（{v}）" for k, v in f["top_evidence_sets"].items()) + "。")
    L.append("- 注意：这是他画了哪些线，不等于“S 是哪一对线形成的”。比如 3/5/10 可能是 MA5-MA10 的 S 加上 MA3 拐头。")
    L.append("")
    (OUT / "report.md").write_text("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
