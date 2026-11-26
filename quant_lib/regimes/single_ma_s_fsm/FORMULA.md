# Single-MA S-Curve State Machine (`quant_lib/regimes/single_ma_s_fsm/v1.py`)

> **定位（`D-59` 纯认形状态机 · `quant_lib/regimes/`）**：把“前置直线 $\to$ 第 1 减速圆弧 $\to$ 第 2 拐头圆弧 $\to$ 过零确认 $\to$ 后置直线”合成一条单遍 $O(N)$ 严格因果状态机，**不触碰已锁 `ma_primitives/arc.py`、`entries/s_curve/single_ma_scurve.py`、`v2_dual_track_engine.py` 与 `live_monitor/`**，且不含任何 `sl_price` 止损或交易执行耦合。

---

## 1. 定条件前对比的 3 种数学刻画与淘汰原因

1. **方案 A（未选用）：纯 `arc.py` 布尔双弧衔接（`arc_opp` 后紧接 `arc_same`）**
   - **未选原因**：`arc_opp -> arc_same` 本身缺乏前置直线蓄力底线、谷底回吐边界和斜率过零锁。实测 `S-0744` 在 `bar 9752`（`v10=+0.010`，尚未翻空）即触发抢跑，且在无趋势震荡与 `S-0732 MA50/60` 反转大穹顶中大量误报。
2. **方案 B（未选用）：局部滑窗三次多项式拟合（$R^2_{\text{cubic}} \ge 0.90$ 判 S 拐点）**
   - **未选原因**：① $O(N \cdot p)$ 高频 `polyfit` 违反回测工程规范且窗口长度难以适配浅/深 S 跨度（`1.20p ~ 2.60p`）；② 在 `S-0734` 等单段急弯或大斜率直线段中易出现边界龙格振荡且缺乏实时阶段枚举（盘中无法区分 `S1 / S2 / S3_PRE_TURN / S5`）。
3. **方案 C（本模块选定 · `v1` `DualArc_Kinematic_S_FSM`）**：
   - 以 `ma_primitives` 的 `{line.py, arc.py}` 作骨架与抗毛刺底座，内嵌 `single_ma_scurve.py` 经 18 个样本校准的 4 把定量锁，以单遍寄存器状态机 `O(N)` 实时输出 `6` 个连续相位、`SHALLOW_S / DEEP_S` 子型及趋势内波次编号 `wave_num`。

---

## 2. 完整数学公式与变量定义

对任意整数均线周期 $p \ge 3$ 与方向极性 $\text{sgn} \in \{+1, -1\}$（基于 `p0 = C[0]` 偏移坐标 `c_rel, ma_rel` 及因果 Wilder `ATR14`）：

### 2.1 共有运动学坐标（直接只读复用 `ma_primitives`）
$$u(t) = \text{sgn}\cdot \frac{\text{SMA}_p(t) - \text{SMA}_p(t-1)}{\max(\text{ATR}_{14}(t), \varepsilon)}, \quad \tilde{u}(t) = \sqrt{p}\,u(t)$$
$$\bar{u}(t) = \text{SMA}_{k_{\text{sm}}}(\tilde{u})(t), \quad k_{\text{sm}} = \max(1, \lfloor 0.10 p\rfloor)$$
$$\alpha(t) = \text{sgn}\cdot \frac{p\big(\bar{u}(t)-\bar{u}(t-h_p)\big)}{h_p}, \quad h_p = \max(2, \lfloor 0.25 p\rfloor)$$

- **为什么同时使用 $\tilde{u}$ 与 $\bar{u}$**：
  - 对于快中线（$p < 20$），$k_{\text{sm}}=1$ 故 $\bar{u} \equiv \tilde{u}$；
  - 对于慢线（如 `MA60` `$k_{\text{sm}}=6$`，`S-0604`），`u_tilde` 保留不衰减的一阶段脉冲峰值（`[482] ut_max = 0.976 >= 0.85`），而平滑速度 $\bar{u}$ 压制住零轴前 `bar 560` 的退窗毛刺（`u[560]=+0.031` 但 $\bar{u}[560]=-0.159$），仅在真拐头区间 `[584..592]` 过零触发 `S4`。

### 2.2 尺度线性无魔数窗界
$$d_{\min} = \max(2,\lfloor 0.45 p\rfloor), \quad d_{\max} = \max(6,\lceil 1.55 p\rceil), \quad r_{\max} = \max(3,\text{round}(0.50 p))$$
$$\text{tot}_{\min} = \max(5,\lfloor 1.05 p\rfloor), \quad \text{tot}_{\max} = \max(12,\lceil 2.95 p\rceil), \quad \text{max\_up} = \max(5,\lceil 1.50 p\rceil)$$
$$\text{opp\_reset} = \max(3,\text{round}(0.45 p)), \quad \text{thr}_{\bar{u}} = 0.05$$

### 2.3 六态因果转移图

```mermaid
flowchart LR
    S0["0: S0_IDLE<br/>空闲/已转反向/V反踢出"] -->|"u_bar > 0.05"| S1["1: S1_LINE_IMPULSE<br/>第一段直线蓄速"]
    S1 -->|"ut_max>=0.85 且 减速/进入arc_opp"| S2["2: S2_DECEL_ARC1<br/>第一减速弧(含断1根容忍)"]
    S2 -->|"ut>=ut_max 且 ub>=ub_max"| S1
    S2 -->|"rho_v<-0.65 或 ma_ret>=0.35<br/>或 超时 -> wave_num清零"| S0
    S2 -->|"re>=1 且 (arc_same 或 ub>ub_min+0.03)"| S3["3: S3_PRE_TURN_ARC2<br/>第二拐头弧预备(未过零确认)"]
    S3 -->|"创新谷/未达标回落"| S2
    S2 & S3 -->|"4把硬锁+防退窗全过"| S4["4: S4_TURN_CONFIRM<br/>单根拐头确认(wave_num+1)"]
    S4 -->|"u_bar > 0.05"| S5["5: S5_POST_S_LINE<br/>S后直线巡航"]
    S5 -->|"次轮减速(s5_utmax>=0.85)"| S2
    S5 -->|"跌破或走入反向趋势"| S0
```

### 2.4 状态 `4: S4_TURN_CONFIRM` 判定四锁与子型输出
1. **时段锁**：$1 \le i - i_{\min} \le r_{\max}$，$d_{\min} \le i_{\min} - i_{\max} \le d_{\max}$，$\text{tot}_{\min} \le i - i_{t_0} \le \text{tot}_{\max}$。
2. **谷深与防反转边界**：
   $$\rho_v = \frac{\bar{u}_{\min}}{\max(\bar{u}_{\max}, 10^{-12})} \in [-0.65, +0.22], \quad \text{ma\_gain} = \text{ma}_{\text{pk}} - \text{ma}_{t_0} > 0.15\,\text{ATR}_{14}[i], \quad \text{ma\_ret} = \frac{\text{ma}_{\text{pk}} - \text{ma}_{\text{dip}}}{\text{ma\_gain}} < 0.35$$
   注：在 `S2/S3` 期间只要均线位置仍在刷新顺势新高（`s_ma[i] >= ma_pk`），同步上移 `ma_pk` 并把 `ma_dip` 重置为 `s_ma[i]`，防止一阶段末端位置未达峰时的伪回吐误算。
3. **斜率与曲率过零锁**：$u[i] > 0.005$ 且 $\bar{u}[i] > 0.02$ 且 $\bar{u}[i] - \bar{u}_{\min} \ge 0.14$ 且 $(\bar{u}[i] > \bar{u}[i-1] \lor \text{arc\_same}[i] \lor \alpha[i] \ge 0)$。
4. **防退窗回声假拐头**：$\neg\big(s_c[i] < s_{\text{ma}}[i] \land s_c[i] \le s_c[i_{\min}]\big)$。
5. **分型与波次标签**：
   - `SHALLOW_S` iff $(\rho_v > -0.12 \land \text{ma\_ret} \le 0.04)$ else `DEEP_S`；
   - `wave_num += 1`；仅当相反方向连续直线 `opp_bars >= opp_reset` 或发生 `ma_ret >= 0.35` / `rho_v < -0.65` 反转踢出时才将 `wave_num` 归零。

---

## 3. 白话含义与适用边界

- **白话**：以前做 S 弯时只有拐头瞬间才有信号，不知道前面是否在减速、也不知道这是第一波 S 还是末尾追高 S；这个状态机按「直线 → 反弧减速 → 正弧初弯 → 过零确认 → 走回直线」实时标注全过程，并直接告诉你当前是浅 S 还是深 S、第几波 S。
- **会错在哪里**：只看单均线无法感知外围更大周期均线是否正在压制或是否发生跨均线二段背离；`S-0744 bar 9769` 虽然也是完整 S 弯，但已是 `wave_num=2` 且回吐达 `28.5%`，下游拼装时必须按需求过滤 `max_wave=1` 或叠加外线 `ARC_TO_LINE` 鲜度窗。
