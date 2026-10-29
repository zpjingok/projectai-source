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
from .drawings import DRAWINGS, drawing
from .labels import LabelLog, REASONS
from .workspace import LEVELS

FEATURE_TEXT = {
    "s_present": "S 线走出完整 S 形（先顺势、再回调、现在恢复；各段可以只有 1 根）",
    "s_pre_len": "回调前 S 线顺势走了多少根",
    "s_pullback_len": "S 线回调持续根数",
    "s_recovery_len": "S 线恢复顺势已有多少根",
    "s_pullback_depth_atr": "回调深度（按波动幅度 ATR 计）",
    "cross_recent": "近期有更短均线顺势交叉 S 线",
    "cross_bars_ago": "交叉发生在多少根之前",
    "fast_beyond_slow": "相邻更短均线目前在 S 线的顺势一侧",
    "cross_minus_recovery": "交叉相对 S 线恢复的先后（负数为交叉在先）",
    "trend_count": "顺势的较长均线根数",
    "trend_order_ratio": "顺势较长均线的排列整齐程度",
    "trend1_slope3_atr": "最近一根较长均线的顺势速度",
    "trend1_straightness": "最近一根较长均线的笔直程度",
    "trend1_accel": "最近一根较长均线在加速还是减速",
    "trend1_age": "最近一根较长均线持续顺势的根数",
    "slow_minus_trend1_atr": "S 线与较长均线的距离",
    "close_minus_slow_atr": "收盘价离 S 线的距离",
    "close_sweet_spot": "收盘价处于离 S 线 0–1.2 ATR 且约 0.5 ATR 最佳的区间（固定其他变量）",
    "close_overextended_atr": "收盘价超过离 S 线 1.5 ATR 的部分；越大只会降低分数（固定其他变量）",
    "pullback_overdeep_atr": "S 线回调超过 2.5 ATR 的部分；越大只会降低分数（固定其他变量）",
    "support_similarity": "K 形状在请求方向上相对反向模板的支持度；需要方向诊断明确同向，不是胜率或概率",
    "s_pullback_turned": "S 线回调时真的拐头（否则只是走平/放缓）",
    "s_slowdown": "S 线回调时放缓的程度（1＝走平，大于 1＝拐头）",
    "s_pb_min_gap_trend1_atr": "回调中 S 线离下一根较长均线最近时的距离（正数＝没碰到）",
    "trend1_s_recent": "下一根较长均线自己也走了个小 S（嵌套 S）",
    "trend1_slowdown": "下一根较长均线放缓的程度",
    "s_turning": "S 线回调中已经“拐头”（斜率开始回升）",
    "s_since_bottom": "S 线斜率见底后过了几根",
    "s_slope_ratio": "S 线当前斜率相当于回调前的几成",
    "s_group_below": "S 线下方还有几根相邻短均线也在走 S（多线嵌套）",
    "s_group_above": "S 线上方还有几根相邻较长均线也在走 S（多线嵌套）",
    "s_prior_waves": "本段趋势里 S 线之前已经走过几个 S（0＝第一个）",
    "turn_sync_count": "与 S 线差不多同时重新加速的均线根数（含只轻微放缓的慢线，共振）",
    "turn_sync_strength": "这些同步放缓的深度合计（小于 1 是轻微放缓，大于 1 是真拐头）",
    "cross_gap": "交叉均线与 S 线隔了几档（1＝相邻，0＝没有交叉）",
    "s_ma3": "S 线为 MA3",
    "s_ma5": "S 线为 MA5",
    "s_ma10": "S 线为 MA10",
    "s_ma20": "S 线为 MA20",
    "s_ma35": "S 线为 MA35",
    "s_ma50": "S 线为 MA50",
}


def _week(events, start: Date, end: Date):
    return [e for e in events if e.get("queue_date") and start.isoformat() <= e["queue_date"] <= end.isoformat()]


def _rate(events, tf):
    rows = [e for e in events if (tf is None or e["candidate"]["timeframe"] == tf) and e.get("queue_source") == "random"]
    likes = sum(1 for e in rows if e["label"] == "like")
    return likes, len(rows)


def _latest_model(root: Path):
    files = sorted((root / "models").glob("all-*.json"), key=lambda p: p.stat().st_mtime)
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def _capture_feedback(root: Path, start: Date, end: Date):
    """Read isolated capture-review events without mixing legacy labels."""
    counts = {"pattern_fit": Counter(), "explanation_fit": Counter(), "timing": Counter()}
    base = root / "captures" / "records"
    if not base.is_dir():
        return counts
    for path in base.glob("*.events.jsonl"):
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                stamp = event.get("created_at", "")[:10]
                if not stamp or not start.isoformat() <= stamp <= end.isoformat():
                    continue
                request = event.get("request", {})
                for axis in counts:
                    value = request.get(axis)
                    if value is not None:
                        counts[axis][value] += 1
        except (OSError, ValueError, TypeError):
            continue
    return counts


def build(root: Path, end: Date) -> str:
    current = list(LabelLog(root / "labels.jsonl").current().values())
    start = end - timedelta(days=6)
    this_week = _week(current, start, end)
    last_week = _week(current, start - timedelta(days=7), start - timedelta(days=1))
    lines = [f"# 审美复核周报 {start.isoformat()} 至 {end.isoformat()}", "",
             "说明：符合率只统计随机抽样的条目，反映“机器选出的普通候选里，有几成符合你的审美”。这是审美符合程度，不是交易胜率或盈利结论。", ""]
    lines.append("## 1. 审美符合率")
    present = [None] + [tf for tf in LEVELS if any(e["candidate"]["timeframe"] == tf for e in this_week + last_week)]
    for tf in present:
        lk, n = _rate(this_week, tf)
        plk, pn = _rate(last_week, tf)
        now = f"{lk}/{n}（{lk / n:.0%}）" if n else "本周无随机样本"
        prev = f"{plk}/{pn}（{plk / pn:.0%}）" if pn else "无"
        note = "；样本少于 20 条，数字波动很大" if 0 < n < 20 else ""
        lines.append(f"- {tf or '全部级别'}：本周判像 {now}，上周 {prev}{note}")
    lines += ["", "## 1b. 你手绘的三种关系，在实际行情里判像多少",
              "（不分抽样来源；只统计按新特征保存的标注；参考图 `shotcut/均线S形态手绘/2026-10-14_三种高成功率均线关系.jpg`）"]
    for k in DRAWINGS + (None,):
        rows = [e for e in this_week if "s_pb_min_gap_trend1_atr" in e["candidate"]["features"]
                and drawing(e["candidate"]["features"]) == k and e["label"] in ("like", "dislike")]
        lk = sum(1 for e in rows if e["label"] == "like")
        name = k or "不属于三种"
        lines.append(f"- {name}：判像 {lk}/{len(rows)}" + (f"（{lk / len(rows):.0%}）" if rows else ""))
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
    model = _latest_model(root)
    if not model:
        lines.append("- 还没有训练记录")
    else:
        per = "、".join(f"{tf} 像{c['like']}/不像{c['dislike']}" for tf, c in sorted(
            model["by_level"].items(), key=lambda kv: scorer.level_value(kv[0])))
        head = f"- 所有级别合并训练：像 {model['n_like']} 条、不像 {model['n_dislike']} 条（{per}）"
        if model["kind"] != "logistic":
            lines.append(head + f"；每类不足 {scorer.MIN_PER_CLASS} 条，仍使用按你描述设定的起步打分，尚未从标注中学习")
        else:
            lines.append(head + "。影响最大的条件（“+”表示越大越像，“−”表示越大越不像）：")
            for w in scorer.explain(model, 5):
                sign = "+" if w["weight"] > 0 else "−"
                lines.append(f"  - {sign} {FEATURE_TEXT.get(w['feature'], w['feature'])}（权重 {w['weight']}）")
            if "eval" in model and model["eval"].get("status") == "ready":
                ev = model["eval"]
                lines.append(f"  - 【历史内部诊断（5折交叉验证；不是独立样本外）】未见折总准确率 {ev['accuracy']:.1%}，好形态认出率 {ev['like_recall']:.1%}，劣质排除率 {ev['dislike_recall']:.1%}")
    lines += ["", "## 4. 本周标注量",
              f"- 共 {len(this_week)} 条：像 {sum(1 for e in this_week if e['label'] == 'like')}，"
              f"不像 {sum(1 for e in this_week if e['label'] == 'dislike')}，"
              f"不确定 {sum(1 for e in this_week if e['label'] == 'unsure')}", ""]
    capture_counts = _capture_feedback(root, start, end)
    lines.append("## 5. 捕获复核（三轴语义评价；与旧版像/不像标签分开）")
    for axis, label in (("pattern_fit", "形态符合"), ("explanation_fit", "机器解释符合"), ("timing", "判断时机")):
        values = capture_counts[axis]
        detail = "、".join(f"{key} {values[key]}" for key in sorted(values)) or "本周无反馈"
        lines.append(f"- {label}：{detail}")
    lines.extend(["- 这些反馈只用于复核识别形态、解释和时机，不代表策略盈利表现。", ""])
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
