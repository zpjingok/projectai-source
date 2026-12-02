# `rail_deep_squat_arc_v1` — 双尺度同构外轨深蹲与顶部减速反弧状态机公式说明

> 对应实现：[rail_deep_squat_arc_v1.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/rail_deep_squat_arc_fsm/rail_deep_squat_arc_v1.py)
> 遵循规范：`D-72 / D-75 / D-78 / D-80`（纯连续 K 线棒序、零自然时间参数、零止损/出场/仓位耦合、严格因果、仿射镜像与正尺度严格不变）。

## 1. 共享无量纲坐标（多空严格镜像）
设趋势方向 $\sigma \in \{+1, -1\}$（$+1$ 为多头，$-1$ 为空头），以首根收盘 $p_0 = C_0$ 做原点平移并使用严格因果 Wilder $\text{ATR}_{14}(t)$：
- 方向收盘与实体：$\tilde{C}_t = \sigma(C_t - p_0)$，$\tilde{O}_t = \sigma(O_t - p_0)$，$\text{body}_t = (\tilde{C}_t - \tilde{O}_t)/\text{ATR}_{14}(t)$
- 方向极值：顺势极值 $E^{\text{same}}_t = H_t - p_0$（多）或 $-(L_t - p_0)$（空）；反抽极值 $E^{\text{opp}}_t = L_t - p_0$（多）或 $-(H_t - p_0)$（空）
- 收盘位置：$\text{pos}_t = (\tilde{C}_t - E^{\text{opp}}_t)/\max(H_t - L_t, 10^{-12})$
- 方向均线与尺不变速度：$\tilde{M}_p(t) = \sigma(\text{SMA}_p(t) - p_0)$，$u_p(t) = \sigma \sqrt{p} \cdot \Delta \text{SMA}_p(t)/\text{ATR}_{14}(t)$
- 均线间距与外轨守卫：$g_{a,b}(t) = (\tilde{M}_a(t) - \tilde{M}_b(t))/\text{ATR}_{14}(t)$，$d_{\text{outer}}(t) = (\tilde{C}_t - \tilde{M}_{\text{outer}}(t))/\text{ATR}_{14}(t)$
- 顶部减速反弧：复用 `ma_primitives/arc.py` 的 `rev_arc_same`（多头取 `rev_arc_up`，空头取 `rev_arc_dn`），衡量反抽冲向轨道时均线曲率减速并过弧顶拐回顺势。

## 2. 双尺度同构参数表（同一套因果状态机引擎）

| 维度 | `SCALE_20_35_DEEP_POCKET`（A 尺度 · `2x` 深夹角口袋） | `SCALE_50_60_BIG_MA10_S`（B 尺度 · `1x` 大轨道大 `MA10` S 弯） |
|---|---|---|
| 外轨托底 | 几何走廊连续守恒：$g_{20,35} > 0.10$（`F1`）/$0.20$（`F2/F3`）且 $u_{35} > 0$（`F1`）/$0.15$（`F2/F3`） | `twin_ma_floor_fsm(50, 60)` 且 `120/168` 同向（`floor>=1` 或 $g_{120,168}>0$） |
| 内轨 / 外轨 | `MA20` / `MA35` | `MA20` / `MA60` |
| 深蹲判定 | 反抽极值刺入 `MA20` 至少 $0.15\,\text{ATR}$（或 $g_{3,20}<0$）且 `MA3` 压入 `MA10`（或 $u_5<0$） | `MA3` 反穿 `MA20`（$g_{3,20}<0$）且 `MA10` 反穿 `MA20`（$g_{10,20}<0$）或 $u_{10}<0$ 持续 $\ge 4$ 根 |
| 顶部减速反弧 | `MA5` 的 `rev_arc_same`（有效期 $\le 8$ 根） | `MA10` 的 `rev_arc_same`（有效期 $\le 12$ 根） |
| 顺势重启条件 | `MA3` 重回 `MA10` 顺势侧（重穿后 $\le 6$ 根）、$u_3>0$、$(u_5\ge -0.10 \lor \Delta u_5>0)$ + 顺势好 K | `MA3` 重回 `MA20` 顺势侧（重穿后 $\le 6$ 根）、$u_3>0$、$u_5>0$、$(u_{10}\ge -0.15 \lor \Delta u_{10}>0)$ + 顺势好 K |
| 顺势好 K | $\text{body}_t \ge 0.25\,\text{ATR}$ 且 $\tilde{C}_t > \tilde{C}_{t-1}$ 且 $\text{pos}_t \ge 0.55$ | 同左 |

## 3. 五态生命周期（`RDS0..RDS4`）
- `RDS0_IDLE (0)`：外轨未就绪，或反抽收盘有效击穿外轨（`F2/F3`: $d_{\text{outer}}<0$；`F1`: $d_{\text{outer}}<-0.15/-0.25$）导致波次作废。
- `RDS1_REBOUND_TO_RAIL (1)`：外轨完好且深蹲反抽正在向轨道推进（同时可作为反向否决开关 `veto_counter_rebound`，拦截在反抽顶部逆大轨开的假多/假空单）。
- `RDS2_TOP_ARC_ARMED (2)`：深蹲波次内已捕获到顶部减速反弧 `rev_arc_same`，进入待启动武装态。
- `RDS3_RESUME_CONFIRM (3)`：`MA3` 重穿回顺势侧并配齐顺势好 K 与均线协同拐头，确认波次重启。
- `RDS4_POST_PREEXT_LATE (4)`：重启后收盘突破回调前波段极值 $\text{pre\_ext} = \max_{t \in [t_0-L, t_0]} E^{\text{same}}_t$，标记进入“破前极值后末段衰竭区”。

## 4. 三组零魔数竞争表述（`D-68`）
1. `F1_Core_TopArc_Resume`：基础版（`floor >= 1`，允许外轨收盘轻微虚破容差 `-0.15A / -0.25A`，要求顶部减速反弧）。
2. `F2_StrictRailHold_TopArc`（主候选）：严格守轨版（`floor == FLOOR_ACTIVE (2)` 且整段反抽收盘零击穿外轨 $d_{\text{outer}} \ge 0$ + 要求顶部减速反弧）。
3. `F3_NoTopArc_Control`（消融对照）：与 `F2` 完全一致，仅**移除顶部减速反弧 `rev_arc_same` 要求**，直接定量检验顶部圆弧的增量价值。

## 5. 白话含义与失效边界
- **在看什么**：大/中轨趋势没坏的前提下，行情走出一次大幅深撤（`1x` 上 `MA10` 反向跨过 `MA20` 画出大 S 弯、`2x` 上深蹲进 `MA20-35` 口袋），但收盘始终守住外轨，反抽到顶减速拐出圆弧后，由 `MA3` 重新顺势穿回并走出顺势实体好 K。
- **什么时候会判错**：(1) 日线（`1d`）等极大周期上深度反抽往往直接演化为大级别反转而非顺势延续；(2) 无顶部减速反弧的 V 型尖刺假破容易在震荡箱体里误触发（由 `F2 vs F3` 消融量化）；(3) 突破前波极值进入 `RDS4` 末段后追单容易吃 V 反。
