# `quant_lib/exits/parabolic_danger_k/` · 极拉危险 K 离场分支

## 定位与由来
- **样本来源**：ZPJ 于 `2026-11-24` 提交的 `47` 份 `STR-V2-0013`（`groups=['K>3']`，去重后对应 `41` 笔独立物理行情事件），特征为**单波连续急拉脱离均线后，第一根打破层流的危险 K 线**。
- **与已有离场模块的区别（D-77 适配体检）**：
  - `ma5_exhaust`（`TS_MA5_Exhaust`）：需先深回调再二次冲极值，仅覆盖 `11/47`；
  - `ma_spoon`（`MA_Spoon_v1.1`）：需连续 2 根双线缩口，仅覆盖 `7/47`；
  - `Unified_Exhaust_FSM`（Run 188）：需 `S1->S2->S3` 两波结构，覆盖 `0/47`。

## 核心几何公式（`v1.py`）
1. **双尺度橡胶带超伸（为什么“MA 离太远了”）**：
   - 绝对 ATR 超伸：$d_{\text{ext},5}^* \ge 1.20 \land d_{\text{ext},10}^* \ge 1.80 \land I_5 \ge 2.80$；
   - 无量纲载体比超伸 $\Lambda_{10/20}^* = \max_{u \in \{t-2..t\}} \frac{P_{\text{ext}}(u)-M_{10}(u)}{\max(M_{10}(u)-M_{20}(u), 0.35\,\text{ATR})} \ge 2.00$（配 $d_{\text{ext},5}^* \ge 1.00, d_{\text{ext},10}^* \ge 1.20, I_5 \ge 2.40$），覆盖早期刚起爆、`MA10-MA20` 尚未张开的 V 型脉冲。
2. **层流破裂首 K（`k_break` + `snap_m5`）**：仍处于 `MA10` 高位（$(P_C - M_{10})/\text{ATR} \ge -0.30$）时，出现反向实体 / 长阻力影线 / 2 根折返且 $C - M_5$ 较近 2 根峰值收缩 $\ge 0.25\,\text{ATR}$。
3. **五种离场执行策略对比**（见 `simulate_pdk_exit_causal` 与 Run 202 报告）：`P1_DumpAll`、`P2_BarRatchet`、`P3_Chandelier18_Disarm`、`P4_ContextRouted_H1`（`WithRiver` 保肥尾 vs `NonRiver` 快紧损）、`P5_ContFailHalf_H3`（二次延续失败平半仓）。

## 边界说明
- 本目录当前**仅用于研究与回测**；`live_monitor/` 实盘与预备役未改动，需 ZPJ 确认后再决定是否启用挂图。
