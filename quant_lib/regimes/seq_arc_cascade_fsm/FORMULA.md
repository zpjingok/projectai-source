# `seq_arc_cascade_fsm` (`seq_arc_cascade_v1.py`) — 多均线先后圆弧底/顶相位传播状态机公式说明

## 1. 大白话含义（看什么 · 怎么算 · 什么时候会错）
- **在看什么**：底部或顶部大转折向一浪/二浪主升推进时，`MA20 -> MA35 -> MA50 [-> MA60]` 不是乱序缠绕翻折，而是**由快到慢依次画出同向反转圆弧（先后圆弧底/顶）**，且快线速度大于慢线速度形成扇形推力。
- **怎么算**：直接复用已冻结 [`ma_primitives/arc.py`](../ma_primitives/arc.py) 的因果翻转圆弧计时器 `bsr_p(i)`（距最近一次同向 `rev_arc` 过顶点的棒数）与尺度不变平滑速度 $\bar{u}_p(i) = d \cdot \bar{v}_p(i)$：要求相位年龄单调递减 $\text{bsr}_{20}(i) \ge \text{bsr}_{35}(i) \ge \text{bsr}_{50}(i) \ge 0$（对应翻转时刻 $\tau_{20} \le \tau_{35} \le \tau_{50} \le i$）、`MA20` 已站上 `MA35` 同向侧、收盘价站上 `MA20`，且速度呈扇形递进并排除未破压缩箱体 `BC1_ACTIVE_COIL`。
- **什么时候会判错**：① 若行情呈单棒消息跳空 V 形尖底（慢线未走出平滑 `rev_arc`），本状态机保持 `SAC0/SAC1` 不亮（此类行情交由箱体突破灯处理）；② 刚进入 `SAC3` 时只代表一二浪背景就位，具体开仓仍须等快线回踩/曲率重加速或好 K 扳机，不可无扳机盲追。

## 2. 严格数学定义（纯连续 K 线棒序 OHLC + `SMA`，`p0 = C_0` 原点平移，零日历参数 `D-75`）

对方向 $d \in \{+1, -1\}$，记原点平移坐标 $C^{\text{rel}}_i = C_i - C_0$、因果 Wilder $\text{ATR}_{14}(i)$、均线 $\text{SMA}_p(i)$、无量纲间距 $g_{a,b}(i) = \frac{d(\text{SMA}_a(i)-\text{SMA}_b(i))}{\text{ATR}_{14}(i)}$、方向平滑速度 $\bar{u}_p(i) = d \cdot \bar{v}_p(i)$ 及 `arc.py` 输出的同向反转圆弧年龄 $B_p(i) = \text{bars\_since\_rev}_d(p, i) \in \{-1\} \cup [0, \text{round}(\alpha_{\text{age}} p)]$。

### 三种竞争数学刻画（`D-68`）
1. **`SAC_F1_PhaseOrder_Core`（三线纯相位序基础版，$\alpha_{\text{age}}=2.0$）**：
   $$B_{20}(i) \ge B_{35}(i) \ge B_{50}(i) \ge 0 \;\land\; g_{20,35}(i) > 0 \;\land\; \frac{d(C^{\text{rel}}_i - \text{SMA}_{20}(i))}{\text{ATR}_{14}(i)} > 0 \;\land\; \min(\bar{u}_{20}, \bar{u}_{35}, \bar{u}_{50}) > 0$$
2. **`SAC_F2_OrderedFan_NoCoil`（紧凑相位差 + 速度扇形 + 零压缩箱体 · 主刻画，$\alpha_{\text{age}}=1.5$）**：
   在 `SAC_F1` 基础上附加自然周期尺度滞后上界与速度扇形锁（零人为魔数）：
   $$(B_{20} - B_{35} \le 35) \;\land\; (B_{35} - B_{50} \le 50) \;\land\; (B_{50} \le 50) \;\land\; (\bar{u}_{20} \ge \bar{u}_{35}) \;\land\; (\bar{u}_{35} > \bar{u}_{50} \lor g_{35,50} > 0) \;\land\; \neg\text{Coil}(i)$$
3. **`SAC_F3_FourLine_With60`（四线 `20->35->50->60` 全传导严选版）**：
   在 `SAC_F2` 基础上附加第 4 层 `MA60` 圆弧底到位：
   $$(B_{50} \ge B_{60} \ge 0) \;\land\; (B_{50} - B_{60} \le 60) \;\land\; (\bar{u}_{60} > 0) \;\land\; (\bar{u}_{50} > \bar{u}_{60} \lor g_{50,60} > 0)$$

### 五态因果生命周期（`SAC0..SAC4`）
- `SAC0_IDLE (0)`：$B_{20}(i) < 0 \lor \bar{u}_{20}(i) \le 0$。
- `SAC1_LEAD20_ARC (1)`：`MA20` 已成弧转正，等待 `MA35` 跟进。
- `SAC2_MID35_RELAY (2)`：$B_{20} \ge B_{35} \ge 0 \land g_{20,35} > 0 \land \bar{u}_{35} > 0$，等待 `MA50` 成弧。
- `SAC3_WAVE12_CASCADE (3)`：完整满足所选刻画 `F1 / F2 / F3`（一二浪先后圆弧主窗口）。
- `SAC4_MATURE_POST_ARC (4)`：曾进入 `SAC3`，超过新鲜窗口后仍保持 $g_{20,35} > 0 \land \bar{u}_{35} > 0 \land \neg\text{Coil}(i)$。


---

## v2 演进说明（`seq_arc_cascade_v2.py` · 补齐 `MA35` 先圆弧压顶 + `10-20-35` 同向圆弧扇形分支）

- **问题根源（`STR-V2-0012/S-0790` `KQ.i@CZCE.SH 5m` 空头 `1796205000`）**：`v1` 仅刻画内层先拐传导 $\text{bsr}_{20} \ge \text{bsr}_{35} \ge \text{bsr}_{50} \ge 0$；当 `MA35` 先走出大圆弧压顶/托底（$\text{bsr}_{35} = 13 > \text{bsr}_{20} = 8$），内层 `MA10, MA20` 在 `MA35` 穹顶下二次圆弧共振成扇形（$\text{bsr}_{10}=9, \text{bsr}_{50}=5, \text{bsr}_{60}=6$）时，`v1` 卡在 `SAC1` 漏认。
- **三组刻画（`D-68` 零魔数）**：
  1. `SAC2_F1_StrictInnerOrder_V1Ref`：严格等价 `v1` `SAC_F2`（单变量基准）。
  2. `SAC2_F2_DualRelay_Dome35_102035Fan`（主力）：`SAC2_F1` $\lor$ $\big(0 \le \text{bsr}_{20} < \text{bsr}_{35} \land (\text{bsr}_{35}-\text{bsr}_{20}) \le 35 \land \text{bsr}_{10} \ge 0 \land |\text{bsr}_{10}-\text{bsr}_{20}| \le 20 \land \text{bsr}_{35} \ge \text{bsr}_{50} \ge 0 \land (\text{bsr}_{35}-\text{bsr}_{50}) \le 50 \land \text{bsr}_{50} \le 50 \land g_{10,20} > 0 \land g_{20,35} > 0 \land c_{\text{to},10} > 0 \land \bar{u}_{10} \ge \bar{u}_{20} > 0 \land \bar{u}_{35} > 0 \land \bar{u}_{50} > 0 \land ((\bar{u}_{35}>\bar{u}_{50}) \lor (g_{35,50}>0)) \land \neg\text{is\_coil}\big)$。
  3. `SAC2_F3_Pure102035_ArcFan_No50`：仅要求 `(10, 20, 35)` 同向圆弧扇形（不要求 `MA50` 已到弧），检验外层 `MA50` 锚定的必要性。
