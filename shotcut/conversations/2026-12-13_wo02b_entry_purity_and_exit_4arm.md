# 会话纪要：前置工程卫生收口与 WO-02B 入场纯信息体检及 4 臂 L3 离场正交拆解

- **日期**：`2026-12-13`
- **工作分支**：`codex/wo02b-entry-purity-exit-4arm`（基于 `origin/main@6c87941d`，隔离 worktree `/Users/zpjing/Downloads/ProjectAI/S_Research_wo02`，零触碰并发 `WO-04` 主工作区与受保护清单 `PROTECTED_BEFORE.json`）
- **数据与品种铁律**：`Route-B` 独立路由；严格锁死 `<= 2024-12-31`（国内 `< 1735689600`），`OOT_2025 / Vault_2026` **0 读取、0 消耗**；宪法 15 品种真实主力单合约（不含 `SHFE.au / SHFE.ag`）；报告数字 100% 由脚本从结构化 JSON 渲染（逐字节一致）。

## 一、Commit 1：独立前置工程卫生提交（`94736af8`）

1. **核查并瘦身 `NOW.md`**：先确认 `NOW.md` 与 `live_bar_window_scanner.py` 均不在 `runs/kaggle_foundation_{v2,r3}/PROTECTED_BEFORE.json` 哈希锁内；将原 7,082 字节历史详述归档至 `shotcut/conversations/2026-12-13_now_md_hygiene_archive.md`，把 `NOW.md` 压缩至 `23` 行 / `3,769` 字节（`<= 5,800` 字节），`test_ut_v21_16` 恢复全绿。
2. **修复退主力后存续棒裁尾暗坑（`live_bar_window_scanner.py:424`）**：去除 `keep_end = c_ts < dom_end_excl` 截断，保留 `< DESIGN_2025_START_TS` 退主力真实合约后续棒仅供已开仓单自然离场结算，新开仓仍由 `CompactBarEntry.dominant_start_ts / dominant_end_excl` 硬锁；新增合成单测 `test_post_dominant_bars_preserved_for_exit_settlement_and_zero_new_entries` 通过。

## 二、Commit 2：`WO-02B` 关键执行发现与漏洞纠偏

### 2.1 首跑异常自查（捕获并修复事后分合约方向前视漏洞）
- 首跑中发现 `120m / 240m` 随机基线 `H_core` 异常高达 `+0.88 ~ +1.73 ATR`（甚至超过候选入场），经代码核查定位：原 Pass B 按单合约段已实现 `(segment, side)` 多空笔数分别抽随机单，等于把 1~3 个月主力段事后涨跌方向透支给了随机基线（趋势核在上涨合约只出多单，随机单遂在上涨合约段开头买多吃完整波）。
- 已立即修正为**仅匹配单合约段无方向总频次 `k_tot = n_long + n_short`**，在因果允许的 `(bar_idx, side)` 集合（`SB1_NoW25` 用因果 `RiverContext` 掩码，`Evo2` 用其自身大周期允许掩码）上均匀抽样 + 同分位 `stop_dist/ATR14` 匹配；复原 `runs/evolution_ledger.jsonl` 至 220 行后重跑全 9 年，随机基线恢复至合理因果区间（`-0.16 ~ +0.10 ATR`）。

### 2.2 Step 1 纯入场几何体检核心实证（21 个单元，严禁偷看 OOF 筛人）
- **晋级 Step 2（严格仅看 `Dev 2023–2024` + `N_indep_9y` 门槛）共 `4` 席**：
  1. `SB1_NoW25 30m`：`N_9y=6,896`，Dev `Delta_H_core=+0.2199 ATR (p=0.0405)`、`Dev +2R=+0.0117 R`；未污染 OOF `+0.2379 ATR (p=0.0025)`；**15/15 品种正增益**。
  2. `SB1_NoW25 60m`：`N_9y=3,531`，Dev `Delta_H_core=+0.4869 ATR (p=0.0020)`、`Dev +2R=+0.1288 R`；未污染 OOF `+0.2127 ATR (p=0.0285)`；**14/15 品种正增益**。
  3. `SB1_NoW25 240m`：`N_9y=1,047`，Dev `Delta_H_core=+0.7443 ATR (p=0.0025)`、`Dev +2R=+0.1863 R`；未污染 OOF `+0.1170 ATR`、Full `+2R=+0.1167 R / +3R=+0.1653 R`；**13/15 品种正增益**。
  4. `Evo2_Tier_B 60m`：`N_9y=319`，Dev `Delta_H_core=+1.1864 ATR (p=0.0190)`、`Dev +2R=+0.3556 R`；但在未污染 OOF 中倒转为 `-0.3198 ATR`（验证反污染门禁成功暴露样本外退化）。
- **其他重要观察（不放松门禁，原样记录）**：
  - `SB1_NoW25 10m / 15m` 具有正 ATR 几何偏度（13/15 与 14/15 品种正增益），但 `Dev +2R` 扣 `1t` 摩擦后为负（`-0.0135 / -0.0211 R`），止步 Step 1；
  - `Evo2_Tier_A 60m` 全 9 年中位数增量高达 `+1.0046 ATR`（12/15 品种，OOF `p=0.0180`，Full `+2R +0.1704 R / +3R +0.3036 R`），因 Dev 仅 `72` 笔检验功效不足（`Dev p=0.2474`）未过 Dev 门禁；`Evo2_Tier_C_IT` 样本稀薄（`21~157` 笔）全线淘汰。

### 2.3 Step 2 4 臂零拟合离场正交拆解与 WRC/SPA 终裁
- **`SB1_NoW25` 幸存中大周期组合（`30m + 60m + 240m`，原始可执行 `35,437` 笔）**：
  - **`E0`（原版 `StepBECh3` 基线）**：Dev `+92.14 / +67.72 R`，**未污染 OOF `+366.29 / +309.83 R`**，Full 9 年 `4,639` 笔 **`+460.30 R (1t) / +379.44 R (2t)`**，`MaxDD 78.28 R`，`MAR_R = 5.88`（较 WO-02 `C0` 的 `MAR 0.62` 提升近 10 倍），15 品种中位数 `+14.17 R`，剔 Top2 品种 `+262.53 R`，峰值保证金 `79.7%`。
  - **`E1`（纯 `3*ATR` 宽幅吊灯，无早提损）**：Dev `+118.22 / +98.50 R`（`+26.08 R`），OOF `+395.99 / +349.09 R`（`+29.70 R`），Full 9 年 `3,759` 笔 **`+512.78 R (1t) / +446.19 R (2t)`**（相对 `E0` 增 `+52.48 R (1t) / +66.75 R (2t)`），`MaxDD` 降至 **`59.75 R`**，**`MAR_R` 升至 `8.58`**，15 品种中位数 **`+25.86 R`**，8/9 年盈利（仅 2018 `-7.2 R`）；但 `Dev` 联合 `WRC/SPA` `p = 0.3908`（跨族 `M=6` `p = 0.6082`）未达 `alpha_adj = 0.02128`，严格判 **`REJECT`**（不放松门禁）。
  - **`E2`（延迟 `2.5R` 保本）**：Full `+481.73 / +409.15 R`，`MAR 7.39`，15 品种中位数 `+27.69 R`，因 Dev 略低于 `E0`（`-3.09 R`）且 WRC 未过判 `REJECT`。
  - **`E3`（`1R` 武装 `MA20/MA35` 破位次棒开盘离场）**：Dev 最强（`+147.78 R`, `+55.64 R`），但 OOF 反转掉 `-58.83 R`，判 `REJECT`。
  - **`L3` 伪亏迁移真相**：去掉早提损（`E1`）后，`L3` 伪亏单反而由 `340 笔 (-146.8 R)` 增至 `404 笔 (-408.0 R)`（因为未达 `3R` 回落时不再按 `-0.35R` 或保本止损），但 `E1` 通过减少 880 笔反复扫损换仓与释放 `60m` 盈利（`E0 +42.4 R -> E1 +118.8 R / E2 +126.7 R`）仍实现净收益与 `MAR_R` 双升。
- **`Evo2_Tier_B`（`60m`）**：Dev 4 臂均赚 `+64 ~ +70 R`，但未污染 OOF 全线大亏（`-43.95 ~ -72.48 R`），全部 `REJECT`（确认 `Tier_B 60m` 为 `2023–2024` 局部行情过拟合）。

## 三、产出、台账与下一步

- **产物**：[wo02b_entry_purity_and_exit_4arm_results.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/wo02b_entry_purity_and_exit_4arm_results.json)、[wo02b_entry_purity_and_exit_4arm_report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research_wo02/runs/wo02b_entry_purity_and_exit_4arm_report.md)、`runs/evolution_ledger.jsonl`（220 行原封不动 + 追加 10 条 = 230 行）。
- **下一步**：推送 `codex/wo02b-entry-purity-exit-4arm` 供云端 Gemini 独立复验（未获复验 PASS 前不合入 `main`）。核心战略收获已明确：`SB1_NoW25` 切至 **`30m + 60m + 240m`（剥离 `W25` 与 `10m/15m` 摩擦泥潭）** 后，即使最朴素的 `E0 / E1` 在 9 年真实主力单合约双成本下已跑出 `MAR 5.88 ~ 8.58`、`+379 ~ +446 R (2t)`、15 品种中位数 `+14 ~ +26 R`，后续可进入 `Route-D` 真实离散整手与账户终审，或对 `Evo2_Tier_A (60m+)` 做全池样本扩充复核。
