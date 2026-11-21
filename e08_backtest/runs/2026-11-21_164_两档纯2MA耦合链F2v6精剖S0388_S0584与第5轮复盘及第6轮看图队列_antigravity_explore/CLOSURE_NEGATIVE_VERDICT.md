# Run 164 负面结案与中止记录（`F2_v6` 第 6 轮看图否决 · 暂停纯 `2MA` 局部修补支线 · ABANDONED）

- **状态**：**`【已中止 / 负面结案封存 · 暂停纯 2MA 尝试】`**
- **结论日期**：`2026-11-21`
- **裁决来源**：ZPJ 查看第 6 轮队列（[`run164_f2v6_2pairs_w1_round6.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/run164_f2v6_2pairs_w1_round6.json)）后的明确暂停指令

---

## 一、实测裁决结果（样本内 `100%` 过拟合 vs 新队列样本外否决）

| 评估对象 | 实测数字 | 结论 |
| :--- | :--- | :---: |
| `16` 金标 + `6` 标尺（回溯对照） | `16/16 J==0` + `6/6 J==0` | 样本内命中 |
| `R1~R5` 已评 `85` 张历史盲审重扫 | `21 good / 0 not_good / 0 not_sure`（`100.0%`；同时把已评好卡从 `32` 删到 `21`） | **样本内过拟合** |
| `STR-V2-0012`（`396` 有效样本）双审召回 | 两档 `J±1` 从 `v4 89 (22.47%) -> v5 81 (20.45%) ->` **`70 (17.68%)`**（对比 `v4_engine S3` `345 / 396 = 87.12%`） | **覆盖萎缩** |
| **第 6 轮全新 `20` 卡队列人工看图** | JSONL 仅标 `#19`（`CZCE.SH 2d` `good`）1 条，随即整轮否决：***"几乎统统都不行. 163 164 的文件夹里记录一下. 我们暂时不再尝试了."*** | **人工否决 · 暂停路线** |

---

## 二、结构性失败归因（为什么 `F2_v6` 在纸面指标全对后依然看图不行）

对照 `knowledge/MODULAR_RESEARCH_AND_BACKTEST_SOP.md` 铁律 1、2、5，连续 `6` 轮（`Run 159 -> 164`，`F2_v1 -> F2_v6`）已清楚证伪“**脱离外围多均线背景、只靠孤立 `2MA (5-10 / 10-20)` 局部几何修补**”的可行性：
1. **局部补丁陷入历史卡面过拟合陷阱**：`F2_v1 -> F2_v6` 每轮把历史盲审里的 `not_good` 当成几何条件去加限制，累计靠 `ChainS1 + ChainS2 + FixA..FixF` 把 `R1~R5` 旧 `85` 张卡压到 `100.0%`，代价却是把原本过关的好图也从 `32` 砍剩 `21`、`STR-V2-0012` 召回跌到 `17.68%`；一旦抽一组全新的 `20` 张信号（且包含 `85%` 河道纠缠段或非典型形态），依然“几乎统统都不行”。
2. **核心缺失不在快慢两根线内部，而在外围均线格局（`3MA/4MA` 与多周期大河环境）**：
   - `Design_2025_2026` 统计显示，`F2_v6` 发出的信号里 **`5-10` 有 `68.2%`、`10-20` 有 `75.0%` 落在“河内震荡/非顺大河”环境**，真正顺大河只占 `17.1%` / `22.5%`；
   - 看图判“好看/不好看”，人眼第一眼看到的是 **外围 `MA20 / MA35 / MA60 / MA120` 扇形展开、平行轨道与背景是否混乱**（这正是 `v4_engine` 在 `STR-V2-0012` 达到 **`87.12%`** 而孤立 `2MA` 仅有 `17.68%` 的原因）。
3. **正式停试决定**：尊重第 5 轮与第 6 轮的真实人工看图裁决，**正式中止并封存 `Run 159 ~ Run 164`（`F2_v1 ~ F2_v6`）孤立纯 `2MA` 局部修补探索线，不再继续叠 `F2_v7` 或在纯 `2MA` 上继续调优。**

---

## 三、原始证据与哈希完整性

- 本文件夹原始复现脚本 [`run164_f2v6_coupled_2ma_s0388_s0584_and_round6_queue_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_164_两档纯2MA耦合链F2v6精剖S0388_S0584与第5轮复盘及第6轮看图队列_antigravity_explore/run164_f2v6_coupled_2ma_s0388_s0584_and_round6_queue_explore.py)（`sha12=86b4fbc08b7d`）、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_164_两档纯2MA耦合链F2v6精剖S0388_S0584与第5轮复盘及第6轮看图队列_antigravity_explore/results.json) 与队列裁决原始记录 [`run164_f2v6_2pairs_w1_round6.judgments.jsonl`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/run164_f2v6_2pairs_w1_round6.judgments.jsonl) 均**原封未动**。
