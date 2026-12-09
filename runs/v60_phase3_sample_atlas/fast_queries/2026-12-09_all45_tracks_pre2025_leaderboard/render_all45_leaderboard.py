#!/usr/bin/env python3
"""Generate ALL45_LEADERBOARD_REPORT.md and conversation note strictly from all45_leaderboard.json."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

REPO = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
OUT = REPO / "runs/v60_phase3_sample_atlas/fast_queries/2026-12-09_all45_tracks_pre2025_leaderboard"
CONV = REPO / "shotcut/conversations/2026-12-09_all45_tracks_pre2025_leaderboard.md"


def main() -> None:
    data = json.loads((OUT / "all45_leaderboard.json").read_text(encoding="utf-8"))
    rows = data["rows"]
    valid = [r for r in rows if r.get("n_aligned", 0) > 0]
    zero_or_na = [r for r in rows if r.get("n_aligned", 0) == 0]

    # Classify into clear buckets
    gold_dual = [r for r in valid if r["verdict"] == "GOLDMINE_CANDIDATE_FOR_WHITEBOX"]
    dom_short_gold = [
        r for r in valid
        if r["lc6_mean_2t"] >= 0.25 and r["lc6_winz95_2t"] > 0 and r["lc6_ex2_2t"] > 0
    ]
    dom_swing_gold = [
        r for r in valid
        if r["swing60_mean_2t"] >= 0.25 and r["swing60_winz95_2t"] > 0 and r["swing60_ex2_2t"] > 0
    ]
    trash = [
        r for r in valid
        if r["swing60_mean_2t"] <= 0.05 and r["lc6_mean_2t"] <= 0.05 and r["mt4_mean_2t"] <= 0.0
    ]

    proto_cnt = Counter(r["prototype"] for r in valid)
    verdict_cnt = Counter(r["verdict"] for r in valid)

    lines: list[str] = []
    lines.append("# 全部 47 轨（26 席正式影子 + 15 轨现役预备役 + 6 轨历史归档）2024 前双轨孪生精检全量排行榜")
    lines.append("")
    lines.append(
        f"> **生成时间**：`{data['generated_at']}`｜**扫描耗时**：`{data['elapsed_seconds']}s`｜"
        f"**有效对齐轨数**：`{len(valid)} / {len(rows)}`（零信号/未对齐 `{len(zero_or_na)}` 轨）｜**数据截点**：`<= 2024-12-31`｜**样本外弹匣消耗**：`0`"
    )
    lines.append("> **防窥探**：全部策略信号物理剥离盈亏与离场字段，仅用因果 OHLC 入场锚点投影到冻结 18 维空间并在 `<= 2024-12-31` 真实主力单合约 + 外盘金油缓存上拉取 Top-80 紧邻孪生对质；监控台零改动。")
    lines.append("")
    lines.append("## 一、全局分布速览")
    lines.append("")
    lines.append(f"- **纯 `2024` 前原型归属分布**：" + "、".join(f"`{k}`: {v} 轨" for k, v in proto_cnt.most_common()))
    lines.append(f"- **综合裁定分布**：" + "、".join(f"`{k}`: {v} 轨" for k, v in verdict_cnt.most_common()))
    lines.append(f"- **国内外双正白盒真金候补（`GOLDMINE_CANDIDATE_FOR_WHITEBOX`）**：**`{len(gold_dual)}` 轨**")
    lines.append(f"- **国内 60+120 分钟波段真金（2跳 `>= +0.25R` 且缩尾/去前二双正）**：**`{len(dom_swing_gold)}` 轨**")
    lines.append(f"- **国内低摩擦 6 品种 5/10 分钟真金（2跳 `>= +0.25R` 且缩尾/去前二双正）**：**`{len(dom_short_gold)}` 轨**")
    lines.append(f"- **三线皆废纯淘汰区（波段 `<= +0.05R` 且短线 `<= +0.05R` 且外盘 `<= 0`）**：**`{len(trash)}` 轨**")
    lines.append("")

    # Table 1: Dual-market Goldmines
    lines.append("## 二、白盒真金候补榜（`GOLDMINE_CANDIDATE_FOR_WHITEBOX` · 国内外双正）")
    lines.append("")
    if gold_dual:
        lines.append("| 排名 | 策略代号 | 所属层级 | 纯2024原型(距离) | 60+120m 2跳(缩尾 / 去前2) | 5/10m低摩擦6品 2跳(缩尾 / 去前2 / 正品) | 外盘金油 2跳(缩尾) | 撞否决率 | Top-3 几何特征 |")
        lines.append("|---:|---|---|---|---|---|---|---:|---|")
        for i, r in enumerate(sorted(gold_dual, key=lambda x: (x["lc6_mean_2t"] + x["swing60_mean_2t"]), reverse=True), 1):
            hv = f"`{r['hard_veto_rate']*100:.0f}%`" if r.get("hard_veto_rate") is not None else "—"
            lines.append(
                f"| {i} | `{r['strategy_tag']}` | `{r['tier']}` | `{r['prototype']}` (`{r['proto_dist_sq']:.2f}`) | "
                f"`{r['swing60_mean_2t']:+.4f}R` (`{r['swing60_winz95_2t']:+.1f}R` / `{r['swing60_ex2_2t']:+.1f}R`) | "
                f"`{r['lc6_mean_2t']:+.4f}R` (`{r['lc6_winz95_2t']:+.1f}R` / `{r['lc6_ex2_2t']:+.1f}R` / `{r['lc6_pos_syms']}`) | "
                f"`{r['mt4_mean_2t']:+.4f}R` (`{r['mt4_winz95_2t']:+.1f}R`) | {hv} | {'、'.join(r['top3_feats'])} |"
            )
    else:
        lines.append("*(无)*")
    lines.append("")

    # Table 2: Full leaderboard sorted by max(swing60, lc6)
    lines.append("## 三、全量有效轨道排行榜（按国内波段与低摩擦短线最高 2 跳期望降序）")
    lines.append("")
    lines.append("| 排名 | 策略代号 | 层级 | 样本(独立) | 原型(距离) | 全周期15~120m 2跳 | 波段60+120m 2跳(缩尾/去前2) | 短线低摩擦6品 2跳(缩尾/去前2/正品) | 外盘金油 2跳 | 撞否决率 | 裁定 |")
    lines.append("|---:|---|---|---:|---|---:|---|---|---:|---:|---|")

    sorted_valid = sorted(valid, key=lambda x: max(x["swing60_mean_2t"], x["lc6_mean_2t"]), reverse=True)
    for i, r in enumerate(sorted_valid, 1):
        hv = f"`{r['hard_veto_rate']*100:.0f}%`" if r.get("hard_veto_rate") is not None else "—"
        lines.append(
            f"| {i} | `{r['strategy_tag']}` | `{r['tier']}` | `{r['n_aligned']}`(`{r['n_indep']}`) | `{r['prototype']}`(`{r['proto_dist_sq']:.1f}`) | "
            f"`{r['all15_mean_2t']:+.4f}R` | "
            f"`{r['swing60_mean_2t']:+.4f}R`(`{r['swing60_winz95_2t']:+.1f}`/`{r['swing60_ex2_2t']:+.1f}`) | "
            f"`{r['lc6_mean_2t']:+.4f}R`(`{r['lc6_winz95_2t']:+.1f}`/`{r['lc6_ex2_2t']:+.1f}`/`{r['lc6_pos_syms']}`) | "
            f"`{r['mt4_mean_2t']:+.4f}R` | {hv} | `{r['verdict']}` |"
        )
    lines.append("")

    if zero_or_na:
        lines.append("## 四、零信号 / 未对齐轨道明细")
        lines.append("")
        for r in zero_or_na:
            lines.append(f"- `{r['strategy_tag']}`（`{r['tier']}`）：`{r['verdict']}`（原始信号 `{r['n_raw_anchors']}` 条）")
        lines.append("")

    # Prototype summary table
    lines.append("## 五、按纯 2024 前原型聚合汇总（去重核心：47 轨到底压缩成了几个独立原型？）")
    lines.append("")
    lines.append("| 纯2024原型 | 涵盖轨数 | 代表策略（前3名） | 波段60+120m 中位2跳 | 短线低摩擦6品 中位2跳 | 外盘金油 中位2跳 |")
    lines.append("|---|---:|---|---:|---:|---:|")
    import numpy as np
    for proto, cnt in proto_cnt.most_common():
        sub = [r for r in valid if r["prototype"] == proto]
        sub_s = sorted(sub, key=lambda x: max(x["swing60_mean_2t"], x["lc6_mean_2t"]), reverse=True)
        reps = "、".join(f"`{x['strategy_tag']}`" for x in sub_s[:3])
        med_s60 = float(np.median([x["swing60_mean_2t"] for x in sub]))
        med_lc6 = float(np.median([x["lc6_mean_2t"] for x in sub]))
        med_mt4 = float(np.median([x["mt4_mean_2t"] for x in sub]))
        lines.append(f"| `{proto}` | `{cnt}` | {reps} | `{med_s60:+.4f}R` | `{med_lc6:+.4f}R` | `{med_mt4:+.4f}R` |")

    md = "\n".join(lines) + "\n"
    (OUT / "ALL45_LEADERBOARD_REPORT.md").write_text(md, encoding="utf-8")
    CONV.write_text(md, encoding="utf-8")
    print(f"WROTE {OUT / 'ALL45_LEADERBOARD_REPORT.md'} and {CONV}")


if __name__ == "__main__":
    main()
