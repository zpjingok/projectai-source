"""Run 101 (Claude, 2026-11-15; ZPJ ok): hypothesis ledger updates, append-only.

- H-25 (registered by antigravity from Run 100): add a `status_notes` entry with the Run 101
  recognition result and append the Run 101 sample ids to `samples`. Nothing else is changed.
- H-27, H-28: two ideas from the S-0405 anatomy that H-25 / H-26 do not cover.
Numbers come from ladder.json and the Run 100 anatomy.json.
"""
from __future__ import annotations

import json
from pathlib import Path

H = Path(__file__).resolve().parent
ROOT = H.parents[2]
LEDGER = ROOT / "strategy-research-v2" / "MR-模型复盘" / "hypotheses.json"
RUN101 = "e08_backtest/runs/2026-11-15_101_s_trend_pair_ladder_recognition_claude"
RUN100 = "e08_backtest/runs/2026-11-15_100_sample_0015_s0405_anatomy_claude"
lad = json.loads((H / "ladder.json").read_text())
ana = json.loads((ROOT / RUN100 / "anatomy.json").read_text())
R = lad["results"]["sigma"]["all"]
pct = lambda x: f"{100 * x:.1f}%"


def row(g: str) -> str:
    x = R[g]
    return f"{x['hit']}/{x['n']} = {pct(x['coverage'])}，同图随机 {pct(x['same_chart_random'])}，倍数 {x['lift']}"


def main() -> None:
    led = json.loads(LEDGER.read_text())
    hs = led["hypotheses"]
    ids = [h["id"] for h in hs]
    changed = []

    h25 = next(h for h in hs if h["id"] == "H-25")
    notes = h25.setdefault("status_notes", [])
    if not any("Run 101" in str(n) for n in notes):
        notes.append({
            "date": "2026-11-15", "by": "Claude", "run": "Run 101", "run_link": f"{RUN101}/report.md",
            "kind": "识别检查（无盈亏）；规则、预测、失败标准在 PLAN.md，跑之前写的；用的是一条 5 参数简单 S 规则，不是 Run 93 检测器",
            "result": {
                "固定三对 (5,10)(10,20)(20,35)": row("fixed3 (5-10,10-20,20-35)"),
                "梯子七对 (3,5)~(60,120)": row("ladder7 (3-5 ... 60-120)"),
                "固定三对 + (3,5)": row("fixed3 + 3-5"),
                "固定三对 + (35,50)(50,60)(60,120)": row("fixed3 + slow3 (35-50,50-60,60-120)"),
                "只扫 (3,5)": row("only 3-5"),
                "只扫 (35,50)": row("only 35-50"),
                "只扫 (50,60)": row("only 50-60"),
                "只扫 (60,120)": row("only 60-120"),
                "事后加的一组（不算检验）固定三对 + (35,50)(50,60)": row("POST-HOC fixed3 + 35-50 + 50-60"),
            },
            "reading": "加 (35,50)、(50,60) 有识别上的支持；(3,5) 和 (60,120) 单独看倍数 ≤ 1.5（失败标准触发），在样本附近响得不比随机多多少。"
                       "刻画 A / B 的梯子里 (3,5) 这一档先不要当 S 载体对。预测 2（增量主要来自 3-5）和预测 3（倍数不低于 0.8 倍）不成立。",
            "samples_note": f"Run 101 参加评估的 {lad['samples']['evaluated']} 个 STR-V2-0012 样本已追加进 samples。",
        })
        add = [r["full_id"] for r in lad["per_sample"]]
        h25["samples"] = h25["samples"] + [x for x in add if x not in set(h25["samples"])]
        changed.append("H-25 status_notes + samples")

    b = ana["b_carrier_timeline"]
    gk, ek = b["good K (11-12 21:00)"], b["entry K (11-13 21:10)"]
    c = ana["c_key_bars"]
    new = [
        {
            "id": "H-27",
            "title": "背景分的简单对照：最快的连续不反穿均线对 + 它已经多少根没反穿（Layer ② 打分的两参数对照，也是「行情演变」的一种量化写法）",
            "status": "candidate",
            "status_cn": "🟡 候选（Run 100 单样本描述，没有识别检查，没有回测）",
            "run": "Run 100", "run_link": f"{RUN100}/report.md",
            "merged_to_live": False, "last_reviewed_at": "2026-11-15",
            "keywords": ["H-27", "背景分", "不反穿", "载体对", "行情演变", "Layer ②", "简单对照", "STR-V2-0015/S-0405"],
            "pre_registered_spec": {
                "definitions": "镜像成多；相邻均线对梯子 (3,5)(5,10)(10,20)(20,35)(35,50)(50,60)(60,120)；间距 r = (MAf − MAs) / ATR(14, 前一根)；"
                               "age = 到当前 K 为止 r 连续 > 0 的根数；背景分 = age ≥ N 的最快一对线是哪一对（N 是参数，样本描述里用 20）+ 那一对的 age",
                "source_case": f"STR-V2-0015/S-0405：好K 时 MA10-MA20 已 {gk['MA10-MA20']['bars_without_cross']} 根没反穿、MA35-MA50 {gk['MA35-MA50']['bars_without_cross']} 根；"
                               f"入场 K 时 MA10-MA20 {ek['MA10-MA20']['bars_without_cross']} 根、MA20-MA35 {ek['MA20-MA35']['bars_without_cross']} 根、MA5-MA10 {ek['MA5-MA10']['bars_without_cross']} 根",
                "relation": "H-26 的状态机用 Layer ② 的层数和 dist60 切换模式；本条是给 Layer ② 现有打分（约 11 个门槛）找一个两参数的对照，宪法要求复杂版比简单对照多出信息",
                "to_test": "先做识别检查：在 Layer ② 校准页已标注的图上，比较这个分数和现有打分哪个更能分开 ZPJ 标的 1 / 2 / 3 层；回测放开后（D-61）当 Layer ② 的单变量对照，按周期分开",
            },
            "conclusion": "只有一个样本的描述（Run 100），没有任何统计或盈亏。",
            "samples": ["STR-V2-0015/S-0405"],
        },
        {
            "id": "H-28",
            "title": "好K 子类：顺势背景里，本节第一根 K 逆向跳空开盘 → 探进均线（群）→ 当根收回、收在高位",
            "status": "candidate",
            "status_cn": "🟡 候选（Run 100 单样本里出现两次，没有识别检查，没有回测；挨着「开盘区间不当主入场」的硬边界，算不算由 ZPJ 定）",
            "run": "Run 100", "run_link": f"{RUN100}/report.md",
            "merged_to_live": False, "last_reviewed_at": "2026-11-15",
            "keywords": ["H-28", "好K", "开盘跳空", "夜盘第一根", "探均线", "收回", "甩鞭", "海龟汤", "STR-V2-0015/S-0405"],
            "pre_registered_spec": {
                "definitions": "镜像成多；本节第一根 = 和前一根 K 的间隔大于一根周期；跳空 = (开盘 − 前收) / ATR(14, 前一根) ≤ −G（G 是参数）；"
                               "最低点刺穿至少一条顺势均线且收盘回到它上方；收盘高于开盘、收盘端影线小；背景 = 某一对慢线没反穿（H-25 的载体对）",
                "source_case": f"STR-V2-0015/S-0405：好K {c['good_k']['time']} 低开 {c['good_k']['open_gap_vs_prev_close_atr']} ATR，刺穿后收回的均线 {c['good_k']['low_below_ma_then_close_above']}，"
                               f"最低点离 MA60 {c['good_k']['low_minus_ma_atr']['MA60']} ATR，实体 {c['good_k']['body_atr']} ATR；"
                               f"入场前一根 {c['session_open_bar_before_entry']['time']} 低开 {c['session_open_bar_before_entry']['open_gap_vs_prev_close_atr']} ATR，"
                               f"刺穿后收回 {c['session_open_bar_before_entry']['low_below_ma_then_close_above']}，最低点离 MA20 {c['session_open_bar_before_entry']['low_minus_ma_atr']['MA20']} ATR",
                "relation": "和《Street Smarts》的甩鞭（Whiplash）、海龟汤同一家，但方向是顺势。S-0405 的好K 已经被 H-22 认出，所以要看的是它比 H-22 多出什么。"
                            "这是单根 K 的事件，不是开盘区间箱体。",
                "boundary": "AGENTS.md 硬边界：开盘区间突破 / 时段箱体不当主入场。本条是否越界由 ZPJ 定；没定之前只做计数，不做入场规则。",
                "to_test": "先数：全部数据上这种 K 出现多少次，按周期、按顺势 / 逆势背景分开，和同图随机 K 比；其中多少已被 H-22 认出。回测放开后再谈。",
            },
            "conclusion": "只有一个样本里的两根 K（Run 100），没有任何统计或盈亏。",
            "samples": ["STR-V2-0015/S-0405"],
        },
    ]
    for h in new:
        if h["id"] not in ids:
            hs.append(h)
            changed.append(h["id"])
    if changed:
        led["updated_at"] = "2026-11-15"
        LEDGER.write_text(json.dumps(led, ensure_ascii=False, indent=1) + "\n")
    print("changed:", changed, "| total:", len(hs), "| H-25 samples:", len(h25["samples"]))


if __name__ == "__main__":
    main()
