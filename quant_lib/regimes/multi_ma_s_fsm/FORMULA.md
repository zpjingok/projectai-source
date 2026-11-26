# Multi-MA Coupled S-Curve Lifecycle FSM (`quant_lib/regimes/multi_ma_s_fsm/v1.py`)

> **定位（`D-59 / D-75 / D-76 / D-78` 纯认形状态机 · `quant_lib/regimes/`）**：在保留冻结版单均线 [`single_ma_s_fsm/v1.py`](../single_ma_s_fsm/v1.py) 之上，把 `(快线 f, 中线 m, 慢线 s)` 联动时的完整生命周期——**起势展开 $\to$ 回踩中线走廊 $\to$ 耦合 S 弯拐头确认 $\to$ 演化成平滑轨道 $\to$ 中线破坏或二波扩口衰减**——写进逐 K 严格因果状态机，零离场、零止损、零日历时间。

---

## 1. 候选数学刻画对比（3 选 1）

1. **方案 M1（未选）：仅跑单均线 `single_ma_s_fsm/v1`**
   - 缺陷：单根均线看不到中线 `MA_m` 是否同向走直或反顶，也看不到 `S` 拐头后是否顺势演化为三线平滑轨道。
2. **方案 M2（未选）：把 `v3_unified.py` 入场函数包成离散点信号**
   - 缺陷：只有单根触发点 `(j, side)`，无法表达 `MS1` 起势、`MS2` 回调中、`MS4` 演化为轨道、以及 `MS5` 结构衰减等在途状态。
3. **方案 M3（本模块选定 · `v1`）**：
   - 复用冻结 `single_ma_s_fsm/v1`（快线相位与峰谷坐标）+ `ma_primitives`（中线 `LINE / ARC_TO_LINE`）+ `flow_fluency/ma_fluency`（中慢线轨道丝滑度 `M2+`），以 6 态因果 FSM 输出完整耦合生命周期、波次编号 `coupled_wave_num`、载体类型 `carrier_mode` 与慢线背景标签 `slow_context`。

---

## 2. 6 态转移与精确条件

支持任意满足 $3 \le f < m < s$ 的均线三元组（默认 `5_10_20 / 10_20_35 / 20_35_60`），定义方向投影 $sc_t = \text{sgn}\cdot c_{\text{rel}}(t)$、均线差 $\text{gap}_{fm} = (m_f - m_m)/\text{ATR}_{14}$、$\text{gap}_{ms} = (m_m - m_s)/\text{ATR}_{14}$、无量纲速度 $\tilde{u}_p = \text{sgn}\cdot \sqrt{p}\frac{\Delta\text{SMA}_p}{\text{ATR}_{14}}$：

| 状态码 | 名称 | 核心判定条件 |
|---:|---|---|
| `0` | `MS0_IDLE_OR_BROKEN` | 无活跃联动结构或发生反向趋势重置（`coupled_wave_num = 0`） |
| `1` | `MS1_COUPLED_LAUNCH` | 快线处于 `S1/S5` 且 $\text{gap}_{fm} > 0 \land \tilde{u}_m \ge 0.05 \land \neg\text{overfast}_m$ |
| `2` | `MS2_CORRIDOR_PULLBACK` | 快线进入 `S2/S3` 减速回踩，`gap_fm[i_max] > 0` 且 $\tilde{u}_m \ge -0.10 \land \neg\text{overfast}_m$ |
| `3` | `MS3_S_TURN_CONFIRM` | 快线触发 `S4_TURN_CONFIRM` 且中线满足 `(LINE_m or ARC_TO_LINE_m)`、`not overfast_m`、`min(u_tilde_m[i_min..t]) >= -0.10`、谷底分工 `u_tilde_m[i_min] > 0.50 * u_tilde_f[i_min]`、`gap_fm[i_max] > 0` 与 `sc - m_f > -0.25*ATR`（递增 `coupled_wave_num`） |
| `4` | `MS4_EVOLVED_ORBIT` | 进入：`mf > mm > ms`、`gap_ms >= 0.10`、`u_tilde_m >= 0.20`、`u_tilde_s >= 0.15`、中慢线均达 `ma_fluency >= M2(side)`、`sc - mm >= -0.35*ATR`；维持：`mm > ms`、`u_tilde_m >= 0.15`、`u_tilde_s >= 0.15`、`sc - mm >= -0.35*ATR`（若快线再次回踩 `S2/S3` 则切回 `MS2`） |
| `5` | `MS5_DECAY_OR_BREAK` | 从 `MS2/MS3/MS4` 触发：① 中线跌破（`u_tilde_m < -0.10 and sc < mm` 或 `sc - mm < -0.80*ATR`）；② 二波扩口衰减（`coupled_wave_num >= 2` 且本波 `gap_fm` 峰值 `< 0.75 *` 前波峰值且 `u_tilde_f < 0`） |

---

## 3. 白话含义与适用边界

- **白话**：以前做三线 S 弯只能看到“下单那一根”，不知道“拐头后到底长没长成平稳轨道、还是很快破位衰减了”。`multi_ma_s_fsm` 从起步到回调、拐头、轨道持有再到结构破坏全程逐根打标。
- **会错在哪里**：当慢线刚刚由反向压制转为水平但中线尚未走直时，拐头会延后到中线达到 `LINE/ARC_TO_LINE` 后才进入状态或停在 `MS0`；`slow_context` 只标标签（`COUNTER/NEUTRAL/ALIGNED`），逆慢线起爆波（如 `S-0607`）需由下游按需要决定是否过滤。

---

## 4. `v2` 净化版（[`v2.py`](v2.py) · 基于 ZPJ 10 标杆样本 Gate 1 精修）

针对 `v1` 在 Workbench 吐出 `1,391` 框（大量粘连 `gap_fm=0.02`、锯齿中线、反色影线 K 与末端 `W4`）的实测诊断，提取 ZPJ 点名的 `9/9` 命中标杆共同满足的 **5 条纯 OHLC 承重约束**（`v1` 原文件保持冻结不变）：
1. **中线载体新鲜度**：`is_a2l_m[t] == True`（必须处在中线 `ARC_TO_LINE` 鲜度窗内，踢除走老直线的旧波）。
2. **一阶段快中真张开**：`max(gap_fm[t0 : imin + 1]) >= 1.00`（剔除均线粘连伪 S 弯）。
3. **中慢分离与中线光滑度**：`gap_ms[t] >= 0.15` 且 `fl_m["r2_quad"][t] >= 0.96`（踢除锯齿/缠绕中线）。
4. **一阶段裸 K 层流度**：`max(fl_k["state"][t0 : imax + 2]) >= K2_STEADY_FLOW`（踢除乱扫影线震荡起势）。
5. **触发 K 线顺向实体确认**：`(sc[t] - so[t]) / ATR_t >= 0.20`、收盘位于当根前 `50%`（`cpos >= 0.50`）且 `sc[t] > mf[t]`。

---

## 5. `v3` 软瑕疵 × 全 8 根均线共振版（[`v3.py`](v3.py) · 经 `Design_2025_2026` 独立复验与 Gate 1/2 过检）

在冻结 [`v2.py`](v2.py) 之上，解决旧版靠一刀切（`M4` / `gap_ms >= 1.20`）误杀标杆或未看外围全均线导致亏损的问题。

### 5.1 核心数学定义（集中存放于 `V3_RULES`，纯 OHLC 严格因果）
对每个 `v2` `MS3_S_TURN_CONFIRM` 且 `coupled_wave_num == 1` 的触发棒 `j`，设三线组 `(f, m, s)` 对应外围参照线 `p_o ∈ {50 (5-10-20), 60 (10-20-35), 120 (20-35-60)}`、`a = max(ATR_14[j], 1e-9)`，`i_max, t_0` 取自 `single_ma_s_fsm/v1(f)[side]`（无效回退 `max(5, j-f)` / `max(1, i_max-f)`）：
- **斜率与比值**：$\tilde{u}_x = \text{sgn}\cdot v_{\text{tilde},x}(j)$，$r_x = \text{sgn}\cdot \frac{m_x(j)-m_x(j-5)}{5a}$，$rs\_rm = r_s/r_m$，$uf\_um = \tilde{u}_f/\tilde{u}_m$，$uo\_um = \tilde{u}_o/\tilde{u}_m$；$\Delta\tilde{u}_s = \tilde{u}_s(j) - \tilde{u}_s(i_{\max})$；回调相对时长 $T_{23} = (j - i_{\max}) / f$。
- **回调快线反向直线与守中线**：$n_{\text{opp\_ln}} = \sum_{k=i_{\max}}^j \text{opp\_line}_f(k)$，$\min \tilde{u}_f = \min_{k \in [i_{\max}, j]} \tilde{u}_f(k)$，$\min C_{\text{mm}} = \min_{k \in (i_{\max}, j)} \text{sgn}\cdot\frac{C_k - m_m(k)}{a}$（若 $j = i_{\max}+1$ 取 `0.5`）。
- **全 8 根均线共振与大均线反压墙**：`n_ma_pos` = `{5, 10, 20, 35, 50, 60, 120, 168}` 中满足 $\text{sgn}\cdot v_{\text{tilde},p}(j) > 0.05$ 的根数；`wall_ahead` = `{60, 120, 168}` 中存在均线位于前方 `[-0.2, +3.0] ATR` 且反向倾斜（$\tilde{u}_p < -0.10$）。
- **启动前蓄力标签（`[-80..t0]`）**：`atr_comp_pre` = `mean(ATR[max(20,t0-15):t0+1]) / mean(ATR[max(20,t0-80):max(21,t0-15)])`，`charge_tag = (atr_comp_pre < 0.85)`；前 80 棒效率 `er_pre80 = |C_{t0} - C_{p0}| / (\max H - \min L)`。

### 5.2 `9` 项结构瑕疵位掩码 (`D1..D9`) 与 `Tier` 分级
| 编号 | 公式条件 | 白话含义 |
|---|---|---|
| `D1_slow_opp` | $\tilde{u}_s < -0.10$ | 慢线仍反向压制 |
| `D2_mid_angle` | $\tilde{u}_m < 0.65 \lor \tilde{u}_m \ge 2.00$ | 中线仰角太平（未推起来）或过热见顶 |
| `D3_trig_overspeed` | $uf\_um \ge 1.00$ | 触发棒快线猛冲反超中线 |
| `D4_counter_line_pb` | $\min \tilde{u}_f < -0.70 \lor (n_{\text{opp\_ln}} \ge 3 \land \Delta\tilde{u}_s < 0)$ | 回调走成急/持续反向直线且拖慢慢线 |
| `D5_pb_toolong` | $T_{23} > 1.50$ | 回调耗时过长 |
| `D6_outer_stale` | $\tilde{u}_o \ge 0.15 \land uo\_um \ge 0.85$ | 外围大线已顺，局部却走平走老 |
| `D7_scissor_split` | $g_{fm} < 0.50 \land g_{ms} \ge 1.20 \land rs\_rm < 0.50$ | 深贴粘连且中慢线剪刀劈叉 |
| `D8_big_wall` | `wall_ahead == True` | 前方 0~3 ATR 紧贴大均线反压墙 |
| `D9_pierced_mid` | $\min C_{\text{mm}} < -0.60$ | 回调 K 线收盘深穿中线 |

- **`Tier` 分级（软容忍 `0~1` 瑕疵 + 全栈 `7~8/8` 共振）**：
  - **`T1_CORE`（核心零瑕共振）**：`n_defects == 0` 且 `n_ma_pos >= 7`
  - **`T2_GOOD`（优良单瑕共振）**：`n_defects == 1` 且 `n_ma_pos >= 7`
  - **`T3_WATCH`（外围未顺观察）**：`n_defects <= 1` 且 `n_ma_pos <= 6`（含部分反转首浪/盘整初启标杆，默认不在核心放行区，仅供独立研究诊断）
  - **`T4_REJECT`（多重瑕疵拒绝）**：`n_defects >= 2`

### 5.3 样本池驱动的后续迭代流程（ZPJ 持续投喂新样本时）
1. 将新样本（含 `STR-V2-xxxx/S-xxxx` 或 `contract + tf + dir + window_ui`）追加入 [`samples_pool.json`](samples_pool.json)；
2. 运行 [`.venv/bin/python quant_lib/regimes/multi_ma_s_fsm/gate1_samples_check.py`](gate1_samples_check.py) 查看命中、`tier` 与 `defects` 归因；
3. 若发生疑似误杀或漏放，先在该池条目的 `v3_review` 字段登记原因，**不当场改阈值**；
4. 同构问题攒满 `>= 5` 个样本后，统一升级 `v3.x` 并重跑 [`gate12_v3_audit.py`](gate12_v3_audit.py) 做 `Design_2025_2026` 全量 Gate 2 验真。

---

## 6. `v4` 几何斜率修正版（[`v4.py`](v4.py) · 修复 `D6` `sqrt` 尺度失真 + 全栈平行 `D2` + 因果时长）

保持 `v1/v2/v3` 冻结不变，`v4` 基于 `JM 3m (09:45 / 14:39)` 与 `S-0624 / S-0628` 实证缺陷做两处无偏几何修正，并暴露时长特征供 `A` 体检：
1. **`D6_outer_stale` 改用几何斜率比 `vo_vm`**：
   - 原 `v3` 计算 $\tilde{u}_o / \tilde{u}_m = \sqrt{p_o / p_m} \cdot (v_o / v_m)$，对 `10-20-35` ($p_o=60, p_m=20$) 会把原始点数斜率比放大 $\sqrt{3} = 1.732$ 倍；`v4` 改为 $vo\_vm = (\text{sgn}\cdot v_o) / (\text{sgn}\cdot v_m)$（当 $\text{sgn}\cdot v_m > 10^{-9}$），当 $\tilde{u}_o \ge 0.15 \land vo\_vm \ge 0.85$ 时才触发 `D6`。
2. **`D2_mid_angle` 全栈平行通道下限区分**：
   - 当全 8 均线同向 $\ge 7/8$ 且慢线已推稳（$\tilde{u}_s \ge 0.40$）时，$d_{2,\text{lo}} = 0.50$（其余维持 $0.65$），触发条件 $\tilde{u}_m < d_{2,\text{lo}} \lor \tilde{u}_m \ge 2.00$。
3. **新增因果输出字段**：`vo_vm`、$T_{01} = (i_{\max} - t_0)/f$、$T_{23} = (j - i_{\max})/f$、`ma_run_p` = `pos_streak_f[i_max] / f`。

---

## 7. 跨周期宏观背景自动扫描器（[`macro_tf_scanner.py`](macro_tf_scanner.py) · 路线 `B`）

不额外发明跨周期公式，直接复跑单尺度 `v4` + `single_ma_s_fsm/v1` 到高一级已**收盘完成**的大周期 `macro_tf` 上（通过 `core_v1.timeline.build_macro_to_micro_map(..., enable_live_tail=True)` 严格只看 `macro_open + tf_sec <= micro_open` 的已收盘棒）：
- **输出 5 态**：`0: M_UNAVAILABLE`｜`1: M_S_TURN_WINDOW`（`MS3` **或** `MS2 + S3`（`ARC_TO_LINE/LINE`）**或**活跃回踩 `t23_raw<=1.20 & u_m>=0.40 & u_s>=0.05`）｜`2: M_TREND_ORBIT`（`MS4` 或 `MS1 & ma_pos>=6`）｜`3: M_DECAY_OR_STALE`（`MS5` 或 `MA60 S2/S3 & u60>0.05 & u10<0.30`）｜`4: M_COUNTER_OR_IDLE`。

---

## 8. `v5` 局部点火精筛版（[`v5_ignition_refined.py`](v5_ignition_refined.py) · 进化 2 纯 `regimes/` 层）

保持 `v1..v4` 与 `in_trend_s_fsm/v1` 冻结零改动，`v5` 将 `Run 196 V2` 的局部载体不减速 + 快线谷底真实加速拐头基因提取为 `M1` 点火精筛，直接作用于 `v4 (MS3 W1)` $\cup$ `in_trend (IT3)`：

### 8.1 三选一数学刻画（选定 `M1`，记录 `M2/M3` 作对照）
设三线组 `(f, m, s)`、`sgn in {+1, -1}`、单均线 `S` 弯状态机 `single_ma_s_fsm(f)` 给出的波段锚点 `(t0, imax)`（无效回退 `imax = max(5, t-f)`、`t0 = max(1, imax-f)`）：
1. **`M1`（选定主方案 · 中线载体守稳 + 快线谷底真实反加速）**：
   - 中线 3 根不骤失速：`dum3 = sgn * (km["v_tilde"][t] - km["v_tilde"][max(0, t-3)]) >= -0.02`
   - 阶段 2 中/快分工锁：`role_drop = (max(sgn * vm[imax..t]) - min(sgn * vm[imax..t])) / max(max(sgn * vf[t0+1..t]) - min(sgn * vf[imax..t]), 1e-12*ATR_t) <= 0.55`
   - 快线谷底真实重启：`duf_turn = uf[t] - min(uf[imax..t]) >= 0.25` 且 `duf_ratio = duf_turn / max(max(uf[t0..imax]), 1e-6) >= 0.16`
   - `MA3` 前锋带头：`u3 = sgn * k3["v_tilde"][t] >= 0.15`
2. **`M2`（未选对照 · `MA_m` 累计斜率二次拟合 `R2 >= 0.96 & c2/M(1) >= 0.0`）**：
   - 拒选原因：成熟稳推中线（`JM 5m 22:55` / `JM 3m 14:39`）二次项接近 0 或微负，硬套会复刻 `V2` 盲区而非互补；代码同步保留 `passed_m2` 字段供 Gate-2 单变量消融直出。
3. **`M3`（未选对照 · 触发单K实体扩展 `body_atr >= 0.45`）**：
   - 拒选原因：防不住中线失速陷阱（漏过 `WB_br_10m_1450` `bd=0.45`），且误杀大/日内温和拐头（`S-0625`, `JM 5m 22:55`）。

### 8.2 辅助门控 `eval_premature_5_10_20_guard`
- 专抓 `5_10_20` 嵌套在 `MA10` 未弯完直线冲刺内的早熟信号：`(not is_a2l_10[j]) and rv10_atr > 0 and rv10_atr >= 1.50 * max(rv20_atr, 0) and g10_20[j] > g10_20[j-3]`（纯连续 OHLC，无日历/PnL）。

---

## 9. `v4` 温和缓起探针（[`gentle_v4_probe.py`](gentle_v4_probe.py) · 选项 A 拆路反证与非急刺三选一）

因 `v5 M1` 对 `FSM_v4_NonV2` 给出负向筛选（`Tier_C_v4` `ret20=+0.0195` vs `Rejected +0.3092`），新增独立探针在不改动 `v4/v5` 前提下，提取 `M1` 5 项原子开关并检验 3 种“中线不失速 + 限制单棒刺穿”温和缓起刻画（`t` 为 `v4 MS3 W1` 触发棒，`c_vs_mf = sgn*(C-m_f)/ATR`, `body_atr = sgn*(C-O)/ATR`）：
1. **`G1`（选定主刻画 · 守载体 + 抑刺穿/防过冲）**：`dum3 >= -0.02 & role_drop <= 0.55 & c_vs_mf <= 1.25 & u3 <= 0.90 & body_atr <= 1.25`。
2. **`G2`（对照 2 · 纯温和拐头带宽）**：`dum3 >= -0.02 & duf_turn < 0.35 & u3 < 0.65`。
3. **`G3`（对照 3 · `M1` 守载体补集）**：`dum3 >= -0.02 & (not passed_m1)`。





