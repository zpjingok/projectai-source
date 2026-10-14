"""Recognition check: does the machine see the S where the user marked it?

Run from ``research-ui/`` whenever enough new samples have been drawn::

    ../.venv/bin/python -m aesthetic.recognition

For every user sample of the MA entry strategies (and frozen ones), it looks
at the user's decision bar and the S line the user highlighted with the
pullback-end pen (machine-inferred when not highlighted), and reports which
part of the S definition failed.  The output is a diagnostic for adjusting
the feature code; it is not a strategy result.  "Nearby event" looks up to
EVENT_WINDOW bars after the decision bar as well, which is fine for a
diagnostic but must never feed the scorer.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date as Date
from pathlib import Path
from typing import Any

from . import features as F
from .candidates import is_event
from .drawings import drawing

EVENT_WINDOW = 3


def _check(prep, seed) -> dict[str, Any]:
    d = 1.0 if seed["direction"] == "long" else -1.0
    s, idx = seed["s_period"], seed["index"]
    feats = F.compute(prep, seed["direction"], s)
    f = feats[idx]
    sw = F._Swing()
    for i in range(idx + 1):
        sw.update(i, prep["ma"][s], d)
    near = [i - idx for i in range(max(0, idx - EVENT_WINDOW), min(len(feats), idx + EVENT_WINDOW + 1))
            if feats[i] is not None and is_event(feats[i], None)]
    formed = bool(f["s_present"] or f["s_turning"])
    if formed:
        why = "已识别"
    elif f["trend_count"] < 1:
        why = "没有顺势的较长均线"
    elif sw.neg_run == 0 and not sw.recovering:
        why = "机器认为 S 线没有在回调（斜率没降到回调前的 1/3 以下）"
    elif sw.pre_len < 2:
        why = "回调前的顺势段太短（少于 2 根）"
    elif sw.neg_run > 0 and sw.since_bottom(idx) == 0:
        why = "S 线斜率还在变差，尚未拐头"
    elif sw.recovering and sw.pb_len < 2:
        why = "回调太短（少于 2 根）"
    else:
        why = "其他"
    return {"formed": formed, "why": why, "near_events": near, "drawing": drawing(f),
            "slope_ratio": round(f["s_slope_ratio"], 2), "pullback_len": int(f["s_pullback_len"]),
            "since_bottom": int(f["s_since_bottom"]), "gap_trend1": round(f["s_pb_min_gap_trend1_atr"], 2),
            "group": f"下{int(f['s_group_below'])}/上{int(f['s_group_above'])}", "prior_waves": int(f["s_prior_waves"])}


def build(ws) -> str:
    seeds = ws.seeds()
    samples = [s for s in seeds["seeds"] if s["source"]["kind"] == "user_sample"]
    cache, rows = {}, []
    for s in samples:
        key = (s["contract_id"], s["timeframe"])
        if key not in cache:
            cache[key] = F.prepare(ws.load(*key)["bars"])
        rows.append((s, _check(cache[key], s)))
    missing = [x for x in seeds["skipped"] if x.get("kind") == "user_sample"]
    whys = Counter(r["why"] for _, r in rows)
    lines = [f"# S 形识别核对 {Date.today().isoformat()}", "",
             "对象：研究台中均线入场策略的用户样本（已删除策略的样本不在此列）。看用户的决策柱（回调结束判断点）上，机器是否认出 S 形。"
             "这是给代码调整用的诊断，不是策略结论。", "",
             f"## 汇总", f"- 样本 {len(rows)} 个；已识别 {whys.get('已识别', 0)} 个",
             f"- S 线由用户用回调结束判断高亮笔指定的 {sum(1 for s, _ in rows if s.get('s_source') == 'user')} 个，其余为机器推断",
             f"- 因缺少决策点或方向而无法核对：{len(missing)} 个"]
    user_rows = [r for s, r in rows if s.get("s_source") == "user"]
    lines.append(f"- 其中用户指定 S 线的样本已识别 {sum(1 for r in user_rows if r['formed'])}/{len(user_rows)}"
                 "（这一项才是真正的核对；机器推断 S 线时会挑最像的那根，识别率天然偏高）")
    for why, n in whys.most_common():
        if why != "已识别":
            lines.append(f"- 未识别原因“{why}”：{n} 个")
    unsupported = [(s, p) for s, _ in rows for p in s["source"].get("pullback_end_periods", []) if p not in F.S_LINES]
    if unsupported:
        lines.append("- 用户用回调结束判断高亮笔标了机器不支持作 S 线的均线（目前支持 "
                     + "、".join(f"MA{p}" for p in F.S_LINES) + "）："
                     + "；".join(f"{s['source']['sample_id']} MA{p}" for s, p in unsupported))
    lines += ["", "## 逐个样本",
              "| 策略 | 样本 | 品种 | 级别 | 方向 | S 线 | 指定方式（用户标的均线） | 结果 | 当前斜率/回调前 | 回调根数 | 拐头后根数 | 离下一根较长均线(ATR) | 同时走S的相邻均线 | 之前已走过的S | 前后3根内的候选事件 | 对应手绘 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s, r in rows:
        src = s["source"]
        lines.append(f"| {src['strategy']} | {src['sample_id']} | {s['contract_id'].split(':')[-1]} | {s['timeframe']} | "
                     f"{'多' if s['direction'] == 'long' else '空'} | MA{s['s_period']} | {'用户' if s.get('s_source') == 'user' else '推断'}"
                     f"{'（' + '、'.join(f'MA{p}' for p in src.get('pullback_end_periods', [])) + '）' if src.get('pullback_end_periods') else ''} | "
                     f"{r['why']} | {r['slope_ratio']} | {r['pullback_len']} | {r['since_bottom']} | {r['gap_trend1']} | {r['group']} | {r['prior_waves']} | "
                     f"{', '.join(f'{x:+d}' for x in r['near_events']) or '无'} | {r['drawing'] or '—'} |")
    if missing:
        lines += ["", "## 无法核对的样本"]
        lines += [f"- {x['strategy']} {x['sample_id']}：{x['reason']}" for x in missing]
    lines += ["", "## 怎么读",
              "- “当前斜率/回调前”：决策柱上 S 线斜率相当于回调前平均斜率的几成；进入回调的门槛是 1/3，恢复的门槛是 1/2。",
              "- “前后3根内的候选事件”：负数在决策柱之前、正数在之后；之后的那几根只用于诊断，打分从不使用。",
              "- 同一原因反复出现时，再考虑改阈值或定义；单个样本不改代码。", ""]
    return "\n".join(lines)


def main():
    from .api import workspace
    import sys
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from data_adapter import bars, contracts
    project = root.parent
    ap = argparse.ArgumentParser()
    ap.parse_args()
    ws = workspace(project, lambda cid, tf: bars(project, cid.split(":")[-1], tf, 0, cid),
                   lambda: [c["id"] for c in contracts(project)])
    text = build(ws)
    out = ws.root / "reports" / f"{Date.today().isoformat()}-S形识别核对.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"已保存：{out}")


if __name__ == "__main__":
    main()
