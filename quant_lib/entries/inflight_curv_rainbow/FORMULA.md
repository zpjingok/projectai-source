# `inflight_curv_rainbow` (`inflight_curv_rainbow_v1.py`) — 空中加油曲率重加速与大彩虹微顿入场公式说明

## 1. 大白话含义（看什么 · 怎么算 · 什么时候会错）
- **在看什么**：提炼自老影子前向冠军群 `ZC510_Curv`（`Run 154`）、`NR-P1_B3B`（`Run 135`）与 `ZP-SubValley`（`Run 133`），专抓**强主升一二浪中快线 `MA5` 斜率全程保持 $>0$（不跌回零轴形成标准 S 弯）的浅顿再加速买点**（如原油 `5m 1796133300 +10.00R` 与 `1796037600 MFE +3.25R`）。
- **怎么算**：在 `(5,10,20)` 张口走廊或 `5>10>20>35>50` 大彩虹顺排中，价格轻触 `MA5` 且 `5-10` 间距微缩后，当根收出顺势实体好 K（`body > 逆向影线`, $P_{\text{dir}} \ge 0.62$）使 `MA5` 曲率重新放大（$\Delta M_5(j) > \Delta M_5(j-1) > 0$）；止损锚定于本次微回踩的局部次高谷 `sub_C - 1 tick`（不挂陈旧深谷），并在主刻画 `ICR_F3` 中挂载 `Run 260` 三底座护盾（`SAC_F2` 先后圆弧底 $\lor$ `TYV_F2` 初生度，且 `<=30m` 排除 `WQP_F2` 退窗耗尽）。
- **什么时候会判错**：在无先后圆弧底或末端第 3+ 波鱼尾段中裸开 `ICR_F1/F2` 容易买在冲高回落顶（故 `ICR_F3` 强制配 `Run 260` 共享护盾拦截）。

## 2. 严格数学定义（纯连续 K 线棒序 OHLC + `SMA`，零硬编码离场，`D-75`）

对方向 $d \in \{+1, -1\}$，记 $M_p(j) = d \cdot \text{SMA}_p^{\text{rel}}(j)$、$\Delta M_p(j) = M_p(j) - M_p(j-1)$：
1. **轨道 A（`ZC510_SubValley`）**：$M_5 > M_{10} > M_{20}$、$\Delta M_{10} > 0$、$\Delta M_{20} > 0$、$(M_{10}-M_{20})_j > (M_{10}-M_{20})_{j-1}$，自本轮 $(M_5-M_{10})$ 峰值以来出现过收窄 `saw_shrink` 与触碰 $L_d \le M_5$ `saw_touch`，当根 $C_d > O_d \land C_d > M_5 \land \Delta M_3 > 0 \land \Delta M_5(j) > \Delta M_5(j-1) > 0$；若反弹站稳 $M_5$ 后再次轻触 $M_5$，局部谷底 `sub_C` 自动重置为新微谷低点。
2. **轨道 B（`B3B_Rainbow`）**：$M_5 > M_{10} > M_{20} > M_{35} > M_{50} \land M_3 \ge M_{10}$ 且 $M_{10..60}$ 五线正斜率，前序轻刺 $M_5$ 后当根顺势阳线收回 $M_5$ 之上且 $\Delta M_5(j) > \max(0, \Delta M_5(j-1)) \land \Delta M_{10}(j) > \max(0, \Delta M_{10}(j-1))$。
3. **三种竞争刻画**：
   - `ICR_F1_ZC510_SubValley`：纯轨道 A + 次高谷紧止损（`Stop >= min_stop_ticks`, `Stop <= 2.5 ATR`）；
   - `ICR_F2_Union_ZC510_B3B_GoodK`：`(轨道 A ∪ 轨道 B)` + 好 K 锁（$\text{body} > \text{adv\_wick} \land P_{\text{dir}} \ge 0.62$）；
   - `ICR_F3_Shielded_Wave12Youth`（主刻画）：`ICR_F2` $\land$ `(SAC_F2 ∪ TYV)` $\land$ `~WQP_F2`（按 `Run 260` 分尺度纪律挂载）。


---

## v2 演进说明（`inflight_curv_rainbow_v2.py`）
保持 `v1`（`43b4c1fa1e69`）冻结不改，`ICR_V2_F3_Shielded_Wave12Youth` 升级挂载 `seq_arc_cascade_v2`（`SAC2_F2`）与 `window_queue_pinch_v2`（`WQP2_F2`, `carrier_pair=None`），解除 `TYV dip_ord == 0` 首波处女回踩 + `10-20-35` 扇形下的 `WQP(5,10)` 误否决，救回 `STR-V2-0012/S-0790` 且对 `SHFE.br 10m` 假拐头维持零误放。
