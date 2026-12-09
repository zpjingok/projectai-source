"""Generate clean spot-check twin guide with exact MA ladders for both P3 trend-pullback arc and pure rounded-bottom arc."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_lib.self_learner.phase3_atlas.seed_fast_query import load_pre2025_fast_cache


def _find_ladder(pool, contract: str, tf: str, open_ts: int, sgn: int) -> str:
    c_idx = pool.contracts.index(contract) if contract in pool.contracts else -1
    t_idx = pool.timeframes.index(tf) if tf in pool.timeframes else -1
    m = (
        (pool.contract_idx == c_idx)
        & (pool.tf_idx == t_idx)
        & (pool.open_ts == int(open_ts))
        & (pool.sgn == int(sgn))
    )
    idxs = [int(i) for i in m.nonzero()[0]]
    if not idxs:
        return "MA10-20-35"
    lad = pool.ladders[int(pool.ladder_idx[idxs[0]])]
    return f"MA{lad[0]}-{lad[1]}-{lad[2]}"


def main() -> None:
    cache = load_pre2025_fast_cache(
        REPO_ROOT / "runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz",
        scaler_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/scaler_2016_2024.json",
        pure_bank_path=REPO_ROOT / "runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json",
    )
    res_p3 = json.loads(
        (
            REPO_ROOT
            / "runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_triage_good_patterns_batch/good_ma_smooth_arc_benchmark_4/fast_query_result.json"
        ).read_text(encoding="utf-8")
    )
    res_bot = json.loads(
        (
            REPO_ROOT
            / "runs/v60_phase3_sample_atlas/fast_queries/2026-12-08_clean_arc_bottom_spotcheck/fast_query_result.json"
        ).read_text(encoding="utf-8")
    )

    lines = [
        "# 圆弧标杆九年历史孪生抽查核对清单与收件池混标去污说明（`<= 2024-12-31`）",
        "",
        "> [!WARNING] **收件池方向混标去污修正（重要）**",
        "> 展开核对 `good_ma_smooth_arc_benchmark` 原始 4 条原油 15 分钟样本发现：",
        "> - `TRG-0088`（11-28~11-30 MA20 底弧）与 `TRG-0089`（12-01 MA10 底弧）为真正的**做多圆弧蓄势底**；",
        "> - `TRG-0087`（11-30 MA20 饱满圆弧顶，末端斜率 `-0.235`）与 `TRG-0084`（12-02~12-03 MA35 涨完 62 根全程顶弧，末端斜率 `-0.102`）实为**见顶拐弯弧度示意**，池内 `direction` 误标成了 `long`。",
        "> - **去污复核结果**：",
        ">   1. **纯左侧圆弧蓄势底做多（`0088+0089`）**：余弦凝聚度高达 `0.915`，但国内 `60/120m` 仅 `+0.0113R`、外盘 `-0.1553R`（纯左侧逆势抄圆弧底跨市场无优势，对齐 `KF-10`）；",
        ">   2. **把 `0087` 修正为空单圆弧顶后三样本合并**：凝聚度 `0.885`，国内 `60/120m` `+0.1747R`、全周期 `-0.1924R`、外盘 `-0.0736R`；",
        ">   3. **原 4 条混标之所以撞出国内 `60/120m` `+0.6160R`（11/14 品种正、缩尾 `+35.0R`）与外盘紧核心 `+0.4063R`**，是因为质心恰好落入了纯历史原型 **`P3`（宏观大均线顺向托底 + 快中均线回踩收拢未张口 + 未拉大阳大阴追高的「顺大河浅蹲潜伏区」）**。",
        "",
        "---",
        "",
        "## 清单 A：跨市场双正（国内 60/120m `+0.616R` · 外盘紧核 `+0.406R`）的「顺大河收口浅蹲潜伏区（P3 邻域）」看盘抽查表",
        "> **看盘核对重点**：打开对应合约与周期，调出表中**对应三线梯队 + MA120/250 大均线**，看这种「大均线顺向、快中线回踩贴合尚未张大口、未出巨幅追高 K 线」的顺势潜伏点，是不是你愿意收编进系统的形态：",
        "",
        "### A1. 国内十五标准品种 `60m / 120m` 最近 Top-10 历史孪生（北京时间）",
        "| 排名 | 品种 / 真实主力合约 | 周期 | 信号K开盘时间(北京) | 方向 | 对应三线梯队 | 混合距离 | 48h最大有利 | 宽吊灯两跳净R | 2R框两跳净R |",
        "| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for tw in res_p3["twin_recall_pre2025"]["domestic_all15_60m_120m"]["top20_twins"][:10]:
        lad = _find_ladder(cache.dom_all15, tw["contract"], tw["timeframe"], tw["open_ts"], tw["sgn"])
        dir_cn = "做多" if tw["sgn"] > 0 else "做空"
        lines.append(
            f"| {tw['rank']} | `{tw['symbol']}` / `{tw['contract']}` | `{tw['timeframe']}` | `{tw['ts_utc_or_wall']}` | "
            f"{dir_cn} | `{lad}` | {tw['hybrid_dist']:.3f} | `{tw['mfe_48h_r']:+.2f}R` | "
            f"`{tw['trail3p_net_2t_r']:+.2f}R` | `{tw['fixed2r_net_2t_r']:+.2f}R` |"
        )

    lines.extend(
        [
            "",
            "### A2. 外盘 `XAUUSD / OILUSD` 最近 Top-5 历史孪生（MT4 UTC 时间）",
            "| 排名 | 外盘品种 | 周期 | 信号K开盘时间(UTC) | 方向 | 对应三线梯队 | 混合距离 | 48h最大有利 | 宽吊灯两跳净R | 2R框两跳净R |",
            "| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for tw in res_p3["twin_recall_pre2025"]["mt4_xau_oil"]["top20_twins"][:5]:
        lad = _find_ladder(cache.mt4, tw["contract"], tw["timeframe"], tw["open_ts"], tw["sgn"])
        dir_cn = "做多" if tw["sgn"] > 0 else "做空"
        lines.append(
            f"| {tw['rank']} | `{tw['symbol']}` | `{tw['timeframe']}` | `{tw['ts_utc_or_wall']}` | "
            f"{dir_cn} | `{lad}` | {tw['hybrid_dist']:.3f} | `{tw['mfe_48h_r']:+.2f}R` | "
            f"`{tw['trail3p_net_2t_r']:+.2f}R` | `{tw['fixed2r_net_2t_r']:+.2f}R` |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 清单 B：去污后的「纯左侧圆弧底拐点（`TRG-0088 + TRG-0089`）」最近 Top-10 国内历史孪生（供对照为何左侧逆大河抄圆弧底优势弱）",
            "| 排名 | 品种 / 真实主力合约 | 周期 | 信号K开盘时间(北京) | 方向 | 对应三线梯队 | 混合距离 | 48h最大有利 | 宽吊灯两跳净R | 2R框两跳净R |",
            "| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for tw in res_bot["twin_recall_pre2025"]["domestic_all15_15m_120m"]["top20_twins"][:10]:
        lad = _find_ladder(cache.dom_all15, tw["contract"], tw["timeframe"], tw["open_ts"], tw["sgn"])
        dir_cn = "做多" if tw["sgn"] > 0 else "做空"
        lines.append(
            f"| {tw['rank']} | `{tw['symbol']}` / `{tw['contract']}` | `{tw['timeframe']}` | `{tw['ts_utc_or_wall']}` | "
            f"{dir_cn} | `{lad}` | {tw['hybrid_dist']:.3f} | `{tw['mfe_48h_r']:+.2f}R` | "
            f"`{tw['trail3p_net_2t_r']:+.2f}R` | `{tw['fixed2r_net_2t_r']:+.2f}R` |"
        )

    out_p = Path(__file__).resolve().parent / "spotcheck_twins_guide.md"
    out_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Wrote:", out_p)


if __name__ == "__main__":
    main()
