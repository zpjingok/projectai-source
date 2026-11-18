# Run 141 实验方案（探索轮 · `H-31` 四期：`SHFE.br 10m 2026-11-03 10:50` 末端假拐头补丁验证）

## 1. 缘起与样本线索
- `KQ.i@SHFE.br 10m 2026-11-03 10:50` 空单（`P-G10m` `G1_Sync`，`entry=16027, sl=16126, 4b -1.00R`）在连跌 19 根 / `-10.7 ATR` 后触发：
  - 触发前一根（`10:40`）$Q_5^{\text{pre}} = \min_{m\in\{0,1,2\}} \text{side}\cdot(C_{t-1}-C_{t-5+m})/\text{ATR}_t = -0.240\text{ ATR} \le 0.15$，待退窗低价已追平当前价；
  - `10:50` 当根靠一根 `-56` 点阴线把 `MA5` 斜率维持 `-13.0`，致第一版 `Char1`（仅看滞后 `B_5`）未亮灯；但当根 $v_5 / v_{10} = 0.316 \le 0.45$、`MA5/10` 间距从峰值 `2.02` 缩口至 `0.91 ATR`（留存 `0.45`）且价格距 `MA20` 已达 `3.80 ATR`。

## 2. 数据区间、标的与变体
- **数据截点 (`CUTOFF`)**：`2026-11-17 08:00:00`（`CUTOFF_TS = 1794873600`；前向 `>= 2026-11-09` `FORWARD_FREEZE_TS = 1794182400`），天勤全部 `15` 主连。
- **候选补丁刻画**（均加在 `Char1_v1` 上并作因果截断 `0` 差 / 镜像对称 `0` 差校验）：
  1. **`PatchA_QueueAndPinch` (`Char1_v2_Pure`)**：`Char1_v1` **OR** (`age >= pf`, `g_peak >= thr`, `ret_ratio <= 0.55`, `Q_pre <= 0.15 ATR`, `vf <= 0.45 * vs`)。
  2. **`PatchB_OverExt25ATR`**：`Char1_v1` **OR** (`sweet_m20 >= 2.50 ATR` and `age >= pf`)。
  3. **`PatchC_QueuePinch_Ext18` (`Char1_v2_Focused`)**：`Char1_v1` **OR** (`PatchA_QueueAndPinch` and `sweet_m20 >= 1.80 ATR`)。
- **评估矩阵**：
  - `P-G10m_StepBE_W25` (`A2`：河内盘整 + `G1/G2` + `W25` + `StepBE`) 与 `P-G10m (Raw)`（`Stop>=14t + X-CH3`）两套基线，对比 `E1_SkipOnly` 与 `E1 + R1_SlowSReentry` / `E1 + R2_BufferReset`，并**专门拆出相对 `Char1_v1` 新增拦截的那批交易（盈亏分布与前向贡献）**。

## 3. 跑前预测与失败标准
- **P1（样本命中）**：`PatchA / PatchC` 须 `100%` 命中 `SHFE.br 10m 2026-11-03 10:50` (`idx=8029`)，且保持 `STR-V2-0014` 11 样本及 `OI 120m` 命中不降。
- **P2（新增拦截单质量与账户增效）**：在 `P-G10m_StepBE_W25 (A2)` 上，`PatchA / PatchC` 新增拦截的边际交易均值须劣于保留单（或呈负期望 / 高止损率），并在 `E1+R1/R2` 下相对 `Char1_v1` 提升 `等15%DD` 年化或 `PF`（而不出现像 `OverExt25ATR` 那样误杀大单导致净收益暴跌的退化）。
