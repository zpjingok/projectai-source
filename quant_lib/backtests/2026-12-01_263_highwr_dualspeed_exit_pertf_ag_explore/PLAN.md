# Run 263 实验方案（`exit` · `D-78` Gate 3：1 手全进全出双速离场与分周期路由沙盒）

1. **数据区间、品种与模块锁死**：
   - `Design_2025_2026 ONLY`（`2025-01-01 ~ 2026-12-01`，天勤 15 标准主连品种去 `SHFE.au / ag`，活跃 8 周期 `3m, 5m, 10m, 30m, 60m, 120m, 240m, 1d`［物理剔除 `15m`］；`Val_Look=0, MT4_Look=0`）。
   - 100% 锁死 `Run 262` 验证后的 `v2` 状态与入场模块（零改入场参数），仅横向对比 5 套 1 手全进全出离场（`X0_StepBE_Base`、`X1_ORX6_OrbitPuff`、`DS1_DualSpeed_RunnerHold_BurstHarvest`、`DS2_HighWR_BE080_NonDumpRatchet`、`DS3_UltraWR_BE065_FastLock`）。
2. **两步配对与账户口径（`D-72 / D-81`）**：
   - **Step 3A（1 对 1 同单配对）**：固定 `X1_ORX6` 流式入场单集，分拆慢轨主升桶（`ever_grand_runner=True`，核验 `Top 5%` 肥尾留存 `>= 95%`）与无外轨局部波桶（`ever_grand_runner=False`，核验 $\Delta R > 0$ 与胜率跃升）。
   - **Step 3B（流式独立重跑）**：① 各原子独立 `Per-TF K=1`；② 分周期正交路由 `ROUTED_v2_F3` 逐周期 `Per-TF K=1`；③ 全账户单品种严格单槽 `Global K=1`（同物理时刻去重）及 `100W RMB (1R=0.5%, Cap_FreeBE=8)` 组合账本，汇报 `WR_1t/2t%`、`Net_1t / D57 / 2t R`、`MaxDD_R`、`MAR_R`、`ExTop2_R`、15 品种中位数、`Blocked-Signal Shadow R` 及 20 种子同离场随机增量。
3. **预登记假说与失败标准**：
   - `H_G3_PAIR`（Step 3A 双速配对增效与肥尾守恒）：`DS1` 或 `DS2` 在 `ROUTED_v2_F3` 同单配对上满足局部波桶 $\Delta\text{Net}_{2t} > 0$ 且慢轨桶 `Top 5%` 肥尾留存 `>= 95.0%`；若肥尾留存 `< 95%` 或局部桶净亏判 `FAIL`。
   - `H_G3_WR_FRONTIER`（胜率与净利帕累托前沿）：实测量化 `DS1 / DS2 / DS3` 相对 `X1_ORX6` 的真实胜率提升幅度与净 R 交换比；`DS1/DS2` 流式 `Per-TF K=1` 及 `Global K=1 / Cap8` 扣 `2t` 净 R、`H1/H2`、`ExTop2_R` 与品种中位数须全正。
   - `H_G3_ROUTED_FREQ`（多子策略正交路由扩频有效）：`ROUTED_v2_F3` 在不劣化 `MAR_R` 的前提下，使活跃 8 周期年均总成交笔数较单一 `EVO3_v2_F3` 翻倍以上（`>= 2.0x`），且跑赢 20 种子同离场随机基准。
