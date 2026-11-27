# `quant_lib/regimes/forefront_ma_sync_fsm` 数学公式与语义说明 (`v1`, D-72 / D-75 / D-76 / D-78)

> **研究起源**：源自 ZPJ 对预备役前向单 `inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.ni:5m:1795775700:long`（沪镍 `5m` `2026-11-27 09:20 ~ 10:35`）的三段观察：
> 1. `09:20 ~ 10:10`：`MA5` 先极拉后在高位圆顶横移并带动 `5-10` 开口连续 9 根收缩（危险圆顶衰竭）；
> 2. `10:05 ~ 10:35`：`10-20-35` 三线多头形态尚好，但 `MA10` 在 `10:35` 的拐头完全由 10 根前低价滑出窗口（$C_t > C_{t-10}$）驱动，而 `MA5` 仍在持续下压（$C_t < C_{t-5}, \tilde{u}_5 = -0.16 \le 0$），`MA5` 与 `MA10` 失配（且因 `10..168` 共 7 条均线为正，仍满足 `n_ma_pos = 7 >= 7` 放行入 `Tier_A`）；
> 3. 入场 K 线补偿假说：当 `MA5` 与 `MA10` 未配合好时，若入场点只是小实体/长上影弱 K（如沪镍 `5m 10:35`：`0.53 ATR`、上影 `35%`）极易被 `MA5` 压死止损；唯有出现**够大、短上影、长下影吸收或饱满阳线好 K**（或等随后几根 `MA5` 真正重新拐头协同）才适合入场。

---

## 1. 坐标与退窗代数恒等式（零日历时间 `D-75`、严格镜像/缩放不变）

对连续完成 K 线序列平移首棒收盘 $p_0 = C_0$，设 $\text{ATR}_t = \text{SMA}_{14}(\text{TR})_t$，方向极性 $d \in \{+1, -1\}$。
对任意三线组 $(f, m, s)$（如 `(10, 20, 35)` 或 `(5, 10, 20)`），定义其**上游前锋均线**周期为：
$$u = \max(3, \lfloor f / 2 \rfloor) \quad \text{（`10-20-35` 对应 } u=5 \text{ 即 MA5；`5-10-20` 对应 } u=3 \text{ 即 MA3）}$$

各均线有符号斜率、无量纲速度与前锋间距：
$$v_p(t) = d \cdot \frac{\text{SMA}_p(t) - \text{SMA}_p(t-1)}{\text{ATR}_t} = d \cdot \frac{C_t - C_{t-p}}{p \cdot \text{ATR}_t}, \qquad \tilde{u}_p(t) = \sqrt{p}\,v_p(t)$$
$$g_{u,f}(t) = d \cdot \frac{\text{SMA}_u(t) - \text{SMA}_f(t)}{\text{ATR}_t}, \qquad \Delta g_{u,f}(t) = g_{u,f}(t) - g_{u,f}(t-1)$$

**SMA 退窗回声分解恒等式（以 $f=10, u=5$ 为例）**：
$$v_{10}(t) = \frac{1}{2} v_5(t) + \underbrace{\frac{d(C_{t-5} - C_{t-10})}{10 \cdot \text{ATR}_t}}_{\text{echo}_{5\to 10}(t)}$$
当 $v_{10}(t) > 0$ 而 $v_5(t) \le 0$（即 $d(C_t - C_{t-10}) > 0 \land d(C_t - C_{t-5}) \le 0$）时，**`MA10` 的向上拐头 100% 来自 $t-10$ 旧低点滑出窗口的算术回声，而近 5 根真实动量仍在向下压制**。

---

## 2. 三种预先设计的数学刻画（`SYNC_FORMULATIONS` · 对全部运动学有效棒因果评估，覆盖 `Track2` 弯谷早段 $\Delta v_f > 0, \tilde{u}_f \le 0$ 棒）

### 刻画 1 · `F1_ForefrontPress_Desync`（零魔数退窗失配与前锋下压主方案）
不引入任何经验幅度常数，直接按 $d(C_t - C_{t-u})$ 与连续下压/缩口棒数划分 4 态：
- `S1_SYNC_OK (1)`：$\tilde{u}_u(t) > 0 \land (\Delta \tilde{u}_u(t) \ge 0 \lor \Delta g_{u,f}(t) \ge 0 \lor \tilde{u}_3(t) > 0)$（前锋 `MA5` 与 `MA10` 同向共振上扬）；
- `S2_AUX_WARN (2)`：$\tilde{u}_u(t) > 0$ 但 $\Delta \tilde{u}_u(t) < 0 \land \Delta g_{u,f}(t) < 0 \land \tilde{u}_3(t) \le 0$（`MA5` 尚正但减速且 `MA3` 已翻负）；
- `S3_SOFT_DESYNC (3)`：$\tilde{u}_u(t) \le 0$ 且下压棒数 `press_streak_u == 1`、`shrink_streak_uf <= 2`（单棒短暂微压）；
- `S4_HARD_DESYNC (4)`：$\tilde{u}_u(t) \le 0$ 且 `press_streak_u >= 2` 或 `shrink_streak_uf >= 3`（持续前锋下压型假拐头；沪镍 `5m 10:35`：`press_streak_5 = 3, shrink_streak_5_10 = 9` 命中 `S4`）。

### 刻画 2 · `F2_DomeShrink_Then_Press`（前序 `MA5` 危险圆顶缩口 + 持续下压两段耦合状态机）
在因果窗口 $W = 2f$（`[t - 2f .. t - 1]`）内检测前序圆顶缩口 `has_dome_shrink(t)`：
1. 前波充分展开：$g_{\max} = \max g_{u,f} \ge 1.0$ 且 $\tilde{u}_{u,\max} = \max \tilde{u}_u \ge 1.0$，速度峰值时刻 $k_{\text{uv}} \le t - u$；
2. 顶部圆弧衰减与深幅缩口：$g_{u,f}(t) \le \frac{1}{3} g_{\max}$，连续缩口 `shrink_streak_uf >= max(2, u // 2 + 1)`，且 $[k_{\text{uv}}+1 .. t]$ 内出现逆向圆弧 `opp_arc_u` 或二波反弹峰值 $< \frac{1}{2}\tilde{u}_{u,\max}$。
- `S1_SYNC_OK (1)`：无圆顶缩口且 $\tilde{u}_u(t) > 0$（或圆顶后已重新张口 $\tilde{u}_u > 0 \land \Delta g_{u,f} \ge 0$）；
- `S2_AUX_WARN (2)`：**无前序圆顶缩口**但 $\tilde{u}_u(t) \le 0$（单变量剥离“干净急回踩下压”与“圆顶衰竭下压”）；
- `S3_SOFT_DESYNC (3)`：`has_dome_shrink(t)` 且 $\tilde{u}_u(t) > 0 \land \Delta g_{u,f}(t) < 0$；
- `S4_HARD_DESYNC (4)`：`has_dome_shrink(t)` 且 $\tilde{u}_u(t) \le 0$（精准耦合 `09:20~10:10` 圆顶缩口 + `10:05~10:35` `MA5` 下压）。

### 刻画 3 · `F3_SpreadClosing_Inversion`（前锋-触发线速度序倒挂 $\Delta g_{u,f}(t) < 0$ 对照）
- `S1_SYNC_OK (1)`：$\tilde{u}_u(t) > 0 \land \Delta g_{u,f}(t) \ge 0$（$v_u(t) \ge v_f(t) > 0$，前锋快于触发线、开口重新放大）；
- `S3_SOFT_DESYNC (3)`：$\tilde{u}_u(t) > 0 \land \Delta g_{u,f}(t) < 0$（`MA5` 虽正但慢于 `MA10`、间距仍在被动收窄）；
- `S4_HARD_DESYNC (4)`：$\tilde{u}_u(t) \le 0 \land \Delta g_{u,f}(t) < 0$（`MA5` 下跌压迫 `MA10`）。

---

## 3. 入场 K 线好 K 补偿算子（`K_COMP_MODES`）与延迟重协同（`find_causal_resync_bar`）

设当根振幅 $R_t = H_t - L_t$，顺向实体 $B_t = d(C_t - O_t)$，逆向影线 $w_{\text{rev}}$（多头下影、空头上影），顺向影线 $w_{\text{fwd}}$（多头上影、空头下影）：
1. **`K1_Frozen_SK_TB2`**：当根命中冻结 `single_k`（`SK1_StrongBody / SK1_WickAbsorb`）或冻结双 K 假破收回 `TB2_SweepReclaim`；
2. **`K2_DirReject_075`（零魔数三不等式顺向好 K）**：
   $$B_t > 0 \quad \land \quad \frac{R_t}{\text{ATR}_t} \ge \frac{3}{4} \quad \land \quad \frac{w_{\text{fwd}}}{R_t} \le \frac{1}{4}$$
   注：在 $B_t > 0$ 下，$\frac{w_{\text{fwd}}}{R_t} \le \frac{1}{4}$ 代数等价于收盘方向锁定率 $P_{\text{dir}}(t, d) = \frac{B_t + w_{\text{rev}}}{R_t} \ge \frac{3}{4}$，天然覆盖“长下影短上影锤子阳线”与“短上影饱满大阳线”两类有效承接 K，同时将沪镍 `5m 10:35`（$R_t = 0.53\,\text{ATR}, w_{\text{fwd}}/R_t = 0.35$）与反色柱完全排除；
3. **`K3_LongWick_Pin`（严格“长下影 + 短上影 + 阳线稍微大 K”子型）**：
   $$\text{K2\_DirReject\_075}(t) \quad \land \quad \frac{w_{\text{rev}}}{R_t} \ge \frac{1}{3} \quad \land \quad w_{\text{rev}} \ge \frac{3}{2} w_{\text{fwd}}$$
   专门剥离纯光脚大阳（`K2_BigBody_Only = K2 & ~K3`）与长下影探底吸收阳 K（`K3`），用于检验两者在 `MA5` 下压时的真实补偿差异；
4. **`find_causal_resync_bar`（上膛等待 `MA5` 重协同）**：当 $j$ 处于 `DESYNC_WEAKK` 时，在后续最多 $W_{\text{wait}} = u$ 根内逐棒因果检查：若先跌破 $[j-u..j]$ 回调极值或 $g_{f,m} \le 0$ / $\tilde{u}_m \le 0$ 则立即作废（如沪镍 `5m` 在 `10:40~10:55` 死叉破位作废，零损失）；若先出现 $\tilde{u}_f(k) > 0 \land \tilde{u}_u(k) > 0 \land \Delta g_{u,f}(k) \ge 0 \land B_k > 0$ 则在 $k$ 完成协同确认（如 `STR-V2-0012/S-0494` 空单在 `dj=-1` 判失配后等待 2 根于 `dj=+1` 即 `J±1` 完成重协同）。

---

## 4. 大白话含义与失效边界
- **大白话在看什么**：把 `10-20-35` 里“真拐头（`MA5` 先拐头向上领跑拉起 `MA10`）”和“退窗假拐头（`MA5` 在高位打弯后一路往下压，仅仅因为 10 根前有根低收盘滑出均线窗才显得 `MA10` 往上翘）”彻底分开；如果遇到 `MA5` 还在往下压，除非当根打出一根实打实的“够大、短上影、长下影/大阳”好 K 硬顶回去，否则就是虚晃一枪。
- **什么时候会判错**：① 在更小刻度 `5-10-20` 上，前锋线变成极敏感的 `MA3`，`MA3` 单根微阴不一定代表趋势坏死，故必须把 `10-20-35` 与 `5-10-20` 分开检验，严禁跨尺度盲目混用（`D-72`）；② 辅助反转核 `Tier_B` 专做早期深回调首浪反转，其最佳买点本就紧贴前波下杀末端，不能未经检验把顺势核 `Gold_Core` 的门控强套到 `Tier_B`。
