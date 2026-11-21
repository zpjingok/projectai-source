# Run 163 负面结案与中止记录（`F2_v5` 第 5 轮看图复核否决 · ABANDONED）

- **状态**：**`【已中止 / 负面结案封存 · 暂停纯 2MA 尝试】`**
- **结论日期**：`2026-11-21`
- **裁决来源**：ZPJ 研究台人工逐卡看图裁决（[`run163_f2v5_2pairs_w1_round5.judgments.jsonl`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/run163_f2v5_2pairs_w1_round5.judgments.jsonl) 及对话反馈）

---

## 一、实测裁决结果（样本内全胜 vs 新队列崩盘）

| 维度 | 实测表现 | 结论 |
| :--- | :--- | :---: |
| `15` 金标 + `3` 标尺（回溯对照） | `15/15 J==0` + `3/3 J==0` | 样本内过拟合 |
| `R1~R4` 已评 `67` 张盲审回溯重扫 | `24 good / 0 not_good / 1 not_sure`（`96.0%`） | 样本内过拟合 |
| **第 5 轮全新 `20` 卡看图盲审** | 锚点 `2/2 good`；`18` 张盲审仅 **`8/18 (44.4%) good`、`7 not_good`、`3 not_sure`**（`5-10: 6/9=66.7%`，**`10-20: 2/9=22.2%`**；`#20` 无星但批注“这也不好看”按 `not_good` 结算） | **人工否决 FAIL** |

- **ZPJ 对话原文定位**：
  - `2026-11-21` 第 5 轮看完：*"感觉 163 这一轮都不如之前几轮了。"*
  - `2026-11-21` 叠跑 Run 164 第 6 轮看完后最终拍板：***"几乎统统都不行. 163 164 的文件夹里记录一下. 我们暂时不再尝试了."***

---

## 二、根本失败原因（不讳言）

1. **只盯 `2MA` 脱离外围大均线背景，局部补丁陷入过拟合**：`F2_v5` 虽通过 `FixZ + FixE + FixF` 在 `15` 金标与 `R1~R4` 旧卡达到 `96.0%` 回溯纯度，但面对真实新分布（尤其 `10-20` 仅 `2/9 = 22.2% good`）仍大量放出假波形。
2. **具体技术病灶（Run 164 复盘核实）**：
   - 将本属 `5-10`（`103.3%` 缩口）的 `STR-V2-0012/S-0626` 错当成 `10-20` 兼容靶点，导致 `F2_v5` 放行 K 线全程悬空、双线缩口仅 `13.4%~23.9%` 的 `SMA` 滑窗退窗假浅 `S`（`#10, #16, #17, #18, #20`），且 `#20 (09:00)` 先设 `fired=True` 锁死了同日 `10:00` 棕榈油正常买点；
   - 第一阶段未限长度与中段坑洼漏放（`#16 s1_len=28`、`#12/#13/#14`）、第二阶段放行高位箱体（`#05/#11/#16`）；
   - 第 5 轮人为将全市场不足两成的 `真浅S` 超配至 `10/18 (55.6%)`，放大劣质信号比例。
3. **本方法论停试定位**：遵循 `MODULAR_RESEARCH_AND_BACKTEST_SOP.md` 原则——孤立纯 `2MA` 不结合外围 `3MA/4MA` 均线带/河道背景，靠叠局部斜率/比率补丁已连续多轮耗尽泛化空间，**本支线正式封存暂停**。

---

## 三、原始证据与哈希完整性

- 本文件夹原始复现脚本 [`run163_f2v5_2pairs_slow_weight_gold15_and_round5_queue_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_163_两档纯2MA收官F2v5慢线动态主权重与僵尸锁段修复15金标及第5轮看图队列_antigravity_explore/run163_f2v5_2pairs_slow_weight_gold15_and_round5_queue_explore.py)（`sha12=39627a4818fa`）、[`results.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-21_163_两档纯2MA收官F2v5慢线动态主权重与僵尸锁段修复15金标及第5轮看图队列_antigravity_explore/results.json) 及人类评价原始文件 [`run163_f2v5_2pairs_w1_round5.judgments.jsonl`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/run163_f2v5_2pairs_w1_round5.judgments.jsonl) 均**原封未动**。
