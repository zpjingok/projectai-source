"""Weekly one-page report: aesthetic match rate, dislike reasons, what the scorer learned.

Run from ``research-ui/``::

    ../.venv/bin/python -m aesthetic.report [--end YYYY-MM-DD] [--root <AES dir>]

The match rate uses only ``random`` queue items, so it estimates how often a
plain candidate looks right to the user; boundary and similar items are
chosen on purpose and would bias it.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date as Date, timedelta
from pathlib import Path

from . import scorer
from .labels import LabelLog, REASONS
from .workspace import TIMEFRAMES

FEATURE_TEXT = {
    "s_present": "S 形线走出完整 S 形（先顺势、再回调至少 2 根、现在恢复）",
    "s_pre_len": "回调前 S 形线顺势走了多少根",
    "s_pullback_len": "S 形线回调持续根数",
    "s_recovery_len": "S 形线恢复顺势已有多少根",
    "s_pullback_depth_atr": "回调深度（按波动幅度 ATR 计）",
    "cross_recent": "近期出现快线顺势交叉 S 形线",
    "cross_bars_ago": "交叉发生在多少根之前",
    "fast_beyond_slow": "快线目前在 S 形线的顺势一侧",
    "cross_minus_recovery": "交叉相对 S 形线恢复的先后（负数为交叉在先）",
    "trend_count": "顺势的较长均线根数",
    "trend_order_ratio": "顺势较长均线的排列整齐程度",
    "trend1_slope3_atr": "最近一根较长均线的顺势速度",
    "trend1_straightness": "最近一根较长均线的笔直程度",
    "trend1_accel": "最近一根较长均线在加速还是减速",
    "trend1_age": "最近一根较长均线持续顺势的根数",
    "slow_minus_trend1_atr": "S 形线与较长均线的距离",
    "close_minus_slow_atr": "收盘价离 S 形线的距离",
    "pair_3_5": "短期判断组为 MA3/MA5",
    "pair_5_10": "短期判断组为 MA5/MA10",
    "pair_10_20": "短期判断组为 MA10/MA20",
}


def _week(events, start: Date, end: Date):
    return [e for e in events if e.get("queue_date") and start.isoformat() <= e["queue_date"] <= end.isoformat()]


def _rate(events, tf):
    rows = [e for e in events if e["candidate"]["timeframe"] == tf and e.get("queue_source") == "random"]
    likes = sum(1 for e in rows if e["label"] == "like")
    return likes, len(rows)


def _latest_model(root: Path, tf: str):
    files = sorted((root / "models").glob(f"{tf}-*.json"), key=lambda p: p.stat().st_mtime)
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def build(root: Path, end: Date) -> str:
    current = list(LabelLog(root / "labels.jsonl").current().values())
    start = end - timedelta(days=6)
    this_week = _week(current, start, end)
    last_week = _week(current, start - timedelta(days=7), start - timedelta(days=1))
    lines = [f"# 审美复核周报 {start.isoformat()} 至 {end.isoformat()}", "",
             "说明：符合率只统计随机抽样的条目，反映“机器选出的普通候选里，有几成符合你的审美”。这是审美符合程度，不是交易胜率或盈利结论。", ""]
    lines.append("## 1. 审美符合率")
    for tf in TIMEFRAMES:
        lk, n = _rate(this_week, tf)
        plk, pn = _rate(last_week, tf)
        now = f"{lk}/{n}（{lk / n:.0%}）" if n else "本周无随机样本"
        prev = f"{plk}/{pn}（{plk / pn:.0%}）" if pn else "无"
        note = "；样本少于 20 条，数字波动很大" if 0 < n < 20 else ""
        lines.append(f"- {tf}：本周判像 {now}，上周 {prev}{note}")
    lines += ["", "## 2. 最常见的“不像”原因"]
    reasons = Counter(e["reason"] for e in this_week if e["label"] == "dislike")
    total = sum(reasons.values())
    if total:
        for r in REASONS:
            if reasons[r]:
                lines.append(f"- {r}：{reasons[r]} 次（{reasons[r] / total:.0%}）")
    else:
        lines.append("- 本周没有“不像”的标注")
    lines += ["", "## 3. 打分器学到了什么"]
    for tf in TIMEFRAMES:
        model = _latest_model(root, tf)
        if not model:
            lines.append(f"- {tf}：还没有训练记录"); continue
        head = f"- {tf}：训练用 像 {model['n_like']} 条、不像 {model['n_dislike']} 条"
        if model["kind"] != "logistic":
            lines.append(head + f"；每类不足 {scorer.MIN_PER_CLASS} 条，仍使用按你描述设定的起步打分，尚未从标注中学习"); continue
        lines.append(head + "。影响最大的条件（“+”表示越大越像，“−”表示越大越不像）：")
        for w in scorer.explain(model, 5):
            sign = "+" if w["weight"] > 0 else "−"
            lines.append(f"  - {sign} {FEATURE_TEXT.get(w['feature'], w['feature'])}（权重 {w['weight']}）")
    lines += ["", "## 4. 本周标注量",
              f"- 共 {len(this_week)} 条：像 {sum(1 for e in this_week if e['label'] == 'like')}，"
              f"不像 {sum(1 for e in this_week if e['label'] == 'dislike')}，"
              f"不确定 {sum(1 for e in this_week if e['label'] == 'unsure')}", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", default=Date.today().isoformat())
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2] / "strategy-research-v2" / "AES-审美复核")
    args = ap.parse_args()
    end = Date.fromisoformat(args.end)
    text = build(args.root, end)
    out = args.root / "reports" / f"{end.isoformat()}-周报.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"已保存：{out}")


if __name__ == "__main__":
    main()
