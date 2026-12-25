---
work_order_id: WO-LIGHT-IS-COMPLETE-20261225
source: Muse（云端复验 D3-B 时发现，2026-12-25）/ ZPJ Approved (2026-12-25 15:29 CST「单独开一张小工单修——好」)
received_utc: 2026-12-25T10:06:52Z
execution_started_utc: 2026-12-25T11:19:39Z
baseline_commit: f61a242fe31cbd1e3bab7505fa9481f77318c335
prompt_reference_baseline: a291ceaa6746ab163bfd26ba077931ca54b9dafd (includes 2286385e2389a017454c04559ec157eb1544d679)
supersedes: NONE
upstream_audit_node: TQ-SESSION-CONV-20261224
raw_prompt_sha256: eee0ff3f7b6f65064f9c92bb008f6284d4e310d14234840b5f6fdf12227afe81
---

# 轻量工单：is_complete 夜盘尾棒误标修复

- 来源：Muse（云端复验 D3-B 时发现，2026-12-25）
- 批准状态：ZPJ 已批准（2026-12-25 15:29 CST「单独开一张小工单修——好」），无需再次确认，直接施工
- 基线：main = a291ceaa（含采集收敛 2286385e）；开工先记录实际 HEAD，基线不符不单独停工，工作区脏/分支错才停
- 范围：仅采集线，不碰研究线、封板目录、策略源码、runs/evolution_ledger.jsonl

## 问题

live_collector.py 中 tail_day_closed_hint 逻辑（约 1003/1036 行）把夜盘跨夜尾棒提前标 is_complete=True：D3-B 复验实测 17 根（60m/120m/240m）。当晚信号影响为 0，但标记语义错误，下游若按 is_complete 截断会读到未收完的棒。

## 修复要求（硬约束）

1. is_complete 仅在交易日真正收盘（日终）后置 True；夜盘进行中、跨夜未收盘的尾棒一律 False。删除或收紧 tail_day_closed_hint 的提前置位路径，不留旁路。
2. 不改信号逻辑、不改订阅范围（仍 1m/3m/5m/1d 直订）、不改归档 append 守卫。
3. 施工在独立分支或按现有采集线惯例；提交只含采集线文件，禁止 git add .（工作区有 strategy-research-v2/ 2026 手绘样本未提交，严禁触碰）。

## 验收（全部满足才算过）

1. 单元/回归测试：构造夜盘跨夜场景，尾棒 is_complete=False；日终后=True。现有采集测试全绿（报告写明实际通过数与口径）。
2. 实跑一个完整夜盘：盘中抽查尾棒标记为 False，收盘后转 True；信号输出与修复前同夜回放一致（0 差异或逐条解释）。
3. 报告一页：改动文件/行、测试数、夜盘抽查时间点与结果、提交 SHA。

## 留痕（按 2026-12-25 新规约）

- 开工第 0 步：本工单原文落盘 handoff/workorders/WO-LIGHT-IS-COMPLETE-20261225.md，文件头记 source/received_utc/baseline_commit/supersedes/raw_prompt_sha256。
- 收工登记：NOW.md 更新一行、research_audit/records/ 补登节点（依赖 TQ-SESSION-CONV-20261224）、DELIVERY 清单；audit.py check 全绿。
- 若 WO-2 Step-0 清账尚未完成、audit 硬门禁未上线，本单先按现有规约登记，缺项在报告中列明，不阻塞修复本身。

最终以可复制的 md 格式写一段提示词，交由云端 agent Muse 复验。
