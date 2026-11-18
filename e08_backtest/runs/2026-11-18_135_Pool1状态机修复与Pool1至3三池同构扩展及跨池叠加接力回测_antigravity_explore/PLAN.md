# Run 135 探索计划：`Pool 1 v2` 修复（`14/14` + `S-0520` 拒绝）+ `Pool 1 / Pool 2 / Pool 3` 同构三池扩展 + 跨池叠加与接力

- **日期 / 执行者**：`2026-11-18` · `antigravity`（探索轮 `explore` · `D-68` 零新增硬编码常数 · 钉死截点 `2026-11-17 08:00:00`, `CUTOFF_TS = 1794873600`）
- **三池同构参数**：
  - **`Pool 1 (MA35-50-60)`**：`p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60`
  - **`Pool 2 (MA20-35-50)`**：`p_sub=3, p_in=5, p_anchor=10, p_spine=20, p_slow=35, p_outer=50`
  - **`Pool 3 (MA10-20-35)`**：`p_sub=3, p_in=5, p_anchor=5, p_spine=10, p_slow=20, p_outer=35`（跳 `B3A`，扫 `B1/B2A/B2B` 于 `MA5~MA10` 走廊及 `B3B` 于 `MA5` 之上）
- **范围与口径**：全天勤 `15` 品种 × `10` 周期（`3m..2d`）；统一 `D-65` 独立模拟账户（`100万` 资金，`0.5% = 5,000` RMB / `1R`，策略内同品种 `K=1`，`D-57` 与 `2 tick` 口径）。

## 跑前预登记预测（P1 ~ P4）与失败标准
1. **`P1`（`Pool 1 v2` 样本精确校验 & 全库 `STR-V2-0012` 召回）**：`Pool 1 v2` 在 `16` 样本上实现 `14/14` 非期权正效全命中且 `s0520_rejected == True`，`50` 点截断 = `0` 差、镜像对称 = `0` 差；统计全 `STR-V2-0012` 有效入场样本在 `Pool 1 v2 / Pool 2 / Pool 3` 及 `Union(P1, P2, P3)` 下的召回率。
2. **`P2`（三池分周期独立比较）**：比较 `P1 (35-60)`、`P2 (20-35)`、`P3 (10-20)` 在 `Big_120m_2d`、`Mid_15m_60m`、`LowCost6_Small` 上的表现、深洗（`B1/B2A`）vs 彩虹/浅回（`B3A/B3B`）及 `Youth_Strict` vs `AllAge`。
3. **`P3`（同图多池叠加与因果跨周期接力）**：检验同图同向处于 `1_Pool_Only` vs `2_Pools_Stacked` vs `3_Pools_Stacked`，以及因果高一周期 `HTF` 处于 `Pool 1 or Pool 2 Hold/Youth` vs `Isolated` 时的期望、回撤与 `PF` 差异。
4. **`P4`（`D-65` 提纯候补立档）**：为分周期提纯的最优 New Route 组合输出 `standalone_strategies_d65` 对照表（对比 `StepBE` 与 `ContFail_D6`）。
5. **失败标准**：任何截断/镜像差 `!= 0`、`pos_hits != 14` 或 `s0520_rejected != True` 立即终止；若多池叠加或某池扣 `2t` 为负期望则如实记录。
