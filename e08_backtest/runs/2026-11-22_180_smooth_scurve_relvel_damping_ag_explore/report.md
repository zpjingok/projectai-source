# Run 180：单线流畅 S 弯几何公式 + 中线相对速度、稳态相位滞后超调比 $O_{\text{eq}}$ 与二阶曲率标准差阻尼比 $\kappa_{\text{ratio}}$（严格 `D-59` 零盈亏）

## 1. 核心结论与算法重构

- **执行口径**：严格执行 `D-59` 零盈亏纯认形（`Val_Look_Count_Increment=0`, `MT4_Look_Count_Increment=0`, 队列全卡片 `R=None`），严禁复用已封存的 Run 178（全局 RMSE 模板匹配）。模块 [`smooth_scurve_relvel_lego.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_180_smooth_scurve_relvel_damping_ag_explore/smooth_scurve_relvel_lego.py)（`sha12=ed7f9d411e36`），主脚本 [`run180_smooth_scurve_relvel_damping_explore.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_180_smooth_scurve_relvel_damping_ag_explore/run180_smooth_scurve_relvel_damping_explore.py)（`sha12=d8ecd7f7b369`，耗时 `55.19s`）。
- **两大核心重构**：
  1. **单均线流畅 S 弯公式 `eval_single_ma_smooth_scurve`**（以零 ATR 浮点零漂移的滑窗均线一阶差分 $v_{f,t} = \text{side}\cdot\frac{C_t - C_{t-f}}{f}$ 为基础，仅保留 $v_{f,\max} / \text{ATR}_{14}(j) \ge 0.20$ 防止微米杂波）：
     - **上弧圆润与禁折（Law S1-A）**：达峰末棒上拱比 $\rho_{\text{crown}} = v_{f,S1}[-1] / v_{f,\max} \le 0.80$（`B4`）/ $\le 0.81$（`B3`）；若临近 $t_{\text{pk}}$ 二次抬头（$\alpha_{\text{tail},S1} > 0$）紧接 $v_{f,S2}[0] \le 0$ 急折直接否决，且仅在近零凹陷下容许极微小正向波动（`gold6`: $\le 0.03$ 当 $D_{S1,\text{mid}} \le 0.05$；`all12`: $\le 0.085$ 当 $D_{S1,\text{mid}} \le 0.13$）。
     - **阶段 1 抗凹陷（Law S1-B）**：显式度量中段 V 凹深度 $D_{S1,\text{mid}}$、去前两棒热身后主体 V 凹 $D_{S1,\text{body}}$（`b >= 2`）与末段 V 凹 $D_{S1,\text{late}}$；当 $\rho_{\text{crown}} > 0.65$ 时要求 $D_{S1,\text{late}} \le 0.20$（清零 `#08/#09/#15/#18/#19` 等“凹进去一块 / 有失速又加速”假阳）；在严格导出层 `B5` 更叠加 `strict_monotonic_s1`、$D_{S1,\text{body}} \le 0.13$、$D_{S1,\text{mid}} \le 0.24$、阶段交替落差 $\text{handoff\_drop} > 0$ 与速度总变差流畅效率 $\eta_{v,f} \ge 0.685$。
     - **阶段 2 单峰收口与抗坑洼（Law S2-A / S2-B）**：腰部斜率衰减 $\lambda_v = v_{f,\min,S2}/v_{f,\max} \in [-0.50, -0.025]$（`B4`）/ $[-0.55, +0.095]$（`B3`）；谷底后禁止提前多根连阳拉起；若 $N_{\text{neg},S2} \ge 6$ 则要求 $\rho_{\text{crown}} \le 0.45$（拦 `#02` 尖锐急折）；同时检测严格负域双谷“先跌后升再更深跌”（拦 `#14` 坑坑洼洼）。
  2. **叠加中线积木的零 ATR 相对速度与双微分物理算子 `eval_relvel_overshoot_damping`**：
     - 废除一/二阶段绝对 ATR 经验速度阈值 `0.18 / 0.14`，改用 **快慢线相对速度**（$\gamma_{v,S1} = \bar{v}_{f,S1}/\bar{v}_{m,[t_0,j]}$、$\gamma_{v,\max} = v_{f,\max}/\bar{v}_{m,[t_0,j]}$）；
     - 吸收自对话 `8355feec-de38-48f6-b1b5-cae2a5e46f7c`（`FINDINGS.md` `#53`）的两项无 `ATR` 物理量：**稳态相位滞后超调比** $O_{\text{eq}} = \frac{G_{t_{\text{pk}}}}{\frac{m-f}{2}\bar{v}_{m,[t_0,j]}}$ 与 **二阶曲率标准差阻尼比** $\kappa_{\text{ratio}} = \frac{\text{std}(\Delta^2 \text{MA}_m)}{\text{std}(\Delta^2 \text{MA}_f)}$（`B4`: $\gamma_{v,S1} \ge 1.70, \gamma_{v,\max} \ge 2.15, O_{\text{eq}} \ge 1.75, \kappa_{\text{ratio}} \le 0.625$；`B3`: $\gamma_{v,S1} \ge 1.60, \gamma_{v,\max} \ge 2.05, O_{\text{eq}} \ge 1.58, \kappa_{\text{ratio}} \le 0.78$）。

## 2. P0 因果性与价格仿射镜像对称校验

- **因果截断不变性**：`5` 条国内外序列 × `6` 个截断点 = `30` 次截断，`B3_All12_Smooth_RelVel_FM` 与 `B4_Gold6_Smooth_RelVel_FM` 截断前后信号差异 **`0`**。
- **价格仿射镜像对称性**（$P' = K - P,\; \text{side}' = -\text{side}$）：借助滑窗均值 `_compute_sma_exact` 与精确差分恒等式 `_exact_ma_diff` 消除 IEEE-754 累计浮差，`5` 条序列上 `B3`（`268` 信号）与 `B4`（`50` 信号）镜像多空差异 **`0`**。

## 3. 12 个核心标杆样本逐样实测表（全部 `dj=0` 命中 `B3`）

| 样本全称 | 分组 | 品种 / 周期 / 方向 | 刻度 `(f-m)` | `S1/S2/Tot` | 冠比 `crown` / 凹 `mdent` | `vel_ratio` / `eta_vf` | 相对速 `rel_s1` / `rel_max` | `O_eq` | `kappa` | `B3` / `B4` / `B5` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `STR-V2-0012/S-0584` | `Gold6` | `tianqin:KQ.i@GFEX.lc` `s60m` `long` | `10-20` | `10/5/15` | `0.564` / `0.087` | `-0.061` / `0.914` | `1.830x` / `2.354x` | `1.830` | `0.500` | `1` / `1` / `1` |
| `STR-V2-0012/S-0622` | `Gold6` | `tianqin:SHFE.sp2701` `3m` `long` | `10-20` | `6/8/14` | `0.176` / `0.000` | `-0.412` / `0.864` | `3.048x` / `4.857x` | `3.000` | `0.366` | `1` / `1` / `1` |
| `STR-V2-0012/S-0060` | `Gold6` | `tianqin:CZCE.SA701` `1d` `short` | `10-20` | `5/5/10` | `0.718` / `0.000` | `-0.056` / `0.689` | `2.692x` / `3.034x` | `2.560` | `0.554` | `1` / `1` / `1` |
| `STR-V2-0012/S-0393` | `Gold6` | `tianqin:KQ.i@CFFEX.IM` `60m` `short` | `10-20` | `9/9/18` | `0.644` / `0.007` | `-0.153` / `0.993` | `1.892x` / `2.528x` | `1.799` | `0.396` | `1` / `1` / `1` |
| `STR-V2-0012/S-0654` | `Gold6` | `mt4:XAUUSD` `240m` `short` | `10-20` | `7/5/12` | `0.451` / `0.236` | `-0.317` / `0.837` | `2.274x` / `3.108x` | `2.304` | `0.387` | `1` / `1` / `1` |
| `STR-V2-0012/S-0494` | `Gold6` | `tianqin:KQ.i@CZCE.OI` `s60m` `short` | `10-20` | `7/5/12` | `0.471` / `0.000` | `-0.194` / `0.853` | `2.171x` / `3.014x` | `2.140` | `0.454` | `1` / `1` / `1` |
| `STR-V2-0012/S-0628` | `Ext6` | `mt4:OILUSD` `3m` `short` | `10-20` | `6/3/9` | `0.552` / `0.000` | `+0.065` / `1.000` | `2.598x` / `3.315x` | `2.376` | `0.403` | `1` / `0` / `0` |
| `STR-V2-0012/S-0623` | `Ext6` | `tianqin:KQ.i@CFFEX.IM` `120m` `short` | `10-20` | `8/5/13` | `0.509` / `0.010` | `-0.116` / `0.981` | `2.036x` / `2.446x` | `1.875` | `0.404` | `1` / `0` / `0` |
| `STR-V2-0012/S-0476` | `Ext6` | `tianqin:CZCE.SH701` `2d` `short` | `10-20` | `6/6/12` | `-0.118` / `0.000` | `-0.130` / `0.973` | `2.438x` / `5.613x` | `2.913` | `0.622` | `1` / `0` / `0` |
| `STR-V2-0012/S-0388` | `Ext6` | `tianqin:CZCE.OI701` `s60m` `short` | `10-20` | `7/6/13` | `0.361` / `0.000` | `-0.277` / `0.928` | `2.093x` / `3.165x` | `2.129` | `0.472` | `1` / `1` / `0` |
| `STR-V2-0012/S-0005` | `Ext6` | `tianqin:KQ.i@GFEX.lc` `240m` `long` | `5-10` | `5/3/8` | `0.611` / `0.038` | `-0.043` / `0.955` | `1.764x` / `2.155x` | `1.764` | `0.328` | `1` / `1` / `1` |
| `STR-V2-0012/S-0659` | `Ext6` | `tianqin:KQ.i@CZCE.OI` `30m` `short` | `10-20` | `11/10/21` | `0.633` / `0.127` | `-0.519` / `0.858` | `1.913x` / `2.778x` | `1.997` | `0.508` | `1` / `0` / `0` |

## 4. `pure_ma1020_foundation_r1` 逐卡归因与 7 套历史队列回归表

### 4.1 `pure_ma1020_foundation_r1` 全部 `9/9 not_good` 精确拦截与 `9/9 good` 完整保留

| 队列分组 | 总卡数 | `B1: MA20稳态` | `B2: +单线流畅S` | `B3: All12+相对速` | `B4: Gold6+相对速` | `B5: Strict单调平滑` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `good`（`#01,#05,#06,#07,#10,#12,#13,#16,#17`） | `9` | `9` | `9` | **`9 (100%)`** | **`9 (100%)`** | `6` |
| `not_good`（`#02,#04,#08,#09,#11,#14,#15,#18,#19`） | `9` | `9` | `7` | **`0 (0%)`** | **`0 (0%)`** | **`0 (0%)`** |
| `unjudged`（`#03,#20`） | `2` | `2` | `2` | `1`（`#20`） | `1`（`#20`） | `1`（`#20`） |

`9` 张 `not_good` 坏卡逐一命中拦截原因：
- `#02 CZCE.SH 60m`（“折的太厉害了”）：`smooth_f:sharp_kink_long_neg_s2(crown=0.70,neg=7)`；
- `#04 USDCNH 15m`（“太细长了”）：`B2_SmoothSCurve_10`；
- `#08 CFFEX.IM 60m`（“ma10凹进去一块”）：`smooth_f:s1_tail_reaccel(0.025)`；
- `#09 OILUSD 60m`（“ma10有失速又加速又回调”）：`smooth_f:s1_crown_unrounded(0.863)`；
- `#11 XAUUSD 60m`（细长加中途多谷）：`B2_SmoothSCurve_10`；
- `#14 GFEX.lc 30m`（“ma10这个阶段坑坑洼洼”）：`smooth_f:s1_tail_reaccel_into_neg(0.021)`；
- `#15 CZCE.OI 30m`（“ma10这里凹进去一块”）：`smooth_f:s1_crown_unrounded(0.857)`；
- `#18 GFEX.lc 240m`（中段重凹上翘）：`smooth_f:s1_crown_unrounded(0.905)`；
- `#19 SHFE.sn 240m`（“这里ma10凹进去一块”）：`smooth_f:s1_crown_unrounded(0.896)`。

### 4.2 其余 `6` 套研究队列回归对照表

| 队列名称 | 类别 | 总卡数 | `B1: MA20稳态` | `B2: +单线流畅S` | `B3: All12+相对速` | `B4: Gold6+相对速` | `B5: Strict单调平滑` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `lego_ma1020_pure_r1` | `good` | `13` | `13` | `13` | `12` | `8` | `6` |
| `lego_ma1020_pure_r1` | `not_good` | `7` | `0` | `0` | **`0`** | **`0`** | **`0`** |
| `atomic_single_and_pair_r1` | `good` | `2` | `2` | `2` | **`2`** | `0` | `0` |
| `atomic_single_and_pair_r1` | `unjudged` | `18` | `17` | `12` | `7` | `2` | `2` |
| `lego_ma1020_template_r2` | `unjudged` | `20` | `15` | `13` | `9` | `2` | `1` |
| `lego_ma102035_r1` | `good` | `5` | `4` | `3` | `1` | `1` | `1` |
| `lego_ma102035_r1` | `unjudged` | `15` | `7` | `4` | **`0`** | **`0`** | **`0`** |
| `d1_diff_breathing_r1` | `good` | `5` | `3` | `1` | `1` | `1` | `1` |
| `d1_diff_breathing_r1` | `not_good` | `5` | `2` | `1` | **`0`** | **`0`** | **`0`** |
| `d1_diff_breathing_r1` | `unjudged` | `20` | `6` | `2` | `1` | `1` | `1` |
| `duckhead_geo_v2_r1` | `good` | `5` | `1` | `1` | `0` | `0` | `0` |
| `duckhead_geo_v2_r1` | `not_good` | `3` | `0` | `0` | **`0`** | **`0`** | **`0`** |
| `duckhead_geo_v2_r1` | `unjudged` | `22` | `3` | `0` | **`0`** | **`0`** | **`0`** |

## 5. 全市场 `40` 序列（`92,710` K 线）漏斗与新一轮 `20` 卡纯流畅 `MA10-20` 队列

- **全市场波次去重漏斗（每序列末尾最多 `2400` 根，合计 `40` 序列 / `92710` K 线）**：
  `B1_Steady_M (2166)` -> `B2_Plus_SmoothSCurve_F (749)` -> `B3_All12_Smooth_RelVel_FM (234)` -> `B4_Gold6_Smooth_RelVel_FM (78)` -> `B5_Gold6_StrictMonotonicS1 (55)`（剔除全历史队列与样本重叠后，`B4 / B5` 均余 `35` 个全新未见候选）。
- **大线背景统计（`B4` `78` 次，仅作描述标签不设硬门槛）**：`20-35` `{'MacroAligned': 72, 'MacroTurning': 6}`；`35-60` `{'MacroAligned': 45, 'CounterMacroReversal': 33}`。
- **导出并校验通过的新盲审队列**：[`smooth_scurve_relvel_ma1020_r1.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-模型复盘/research_queues/smooth_scurve_relvel_ma1020_r1.json)（从 `35` 个未见 `B5` 候选池均衡抽样 `20` 张，经 `ModelReview.research_queue_card` 逐张校验 `20/20` 通过，`R=None`；`highlight_mas={"micro":[10,20]}`，仅用 `2` 条 `[t0, j]` `machine_pens` 高亮 `MA10` 与 `MA20`；全 `20` 卡 `s1_body_dent <= 0.127`, `eta_vf ∈ [0.688, 0.995]`, `O_eq ∈ [1.769, 3.704]`, `κ_ratio ∈ [0.232, 0.570]`）。

| 序号 | 信号 ID | 合约 / 周期 / 方向 | 触发 (UTC) | `S1/S2/Tot` | `crown` / `bdent` / `eta` | `rel_s1` / `rel_max` | `O_eq` / `kappa` | `20-35` / `35-60` |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `01` | `R180_SMOOTH1020_01_XAUUSD_60m_1782975600_long` | `mt4:XAUUSD` `60m` `long` | `2026-07-02 07:00` | `6/8/14` | `0.318` / `0.000` / `0.947` | `2.45x` / `3.34x` | `2.47` / `0.319` | `MacroAligned` / `MacroAligned` |
| `02` | `R180_SMOOTH1020_02_OILUSD_240m_1771329600_short` | `mt4:OILUSD` `240m` `short` | `2026-02-17 12:00` | `7/8/15` | `0.368` / `0.045` / `0.688` | `2.58x` / `3.81x` | `2.59` / `0.439` | `MacroAligned` / `CounterMacroReversal` |
| `03` | `R180_SMOOTH1020_03_DCE_p_240m_1704744000_short` | `tianqin:KQ.i@DCE.p` `240m` `short` | `2024-01-08 20:00` | `6/6/12` | `0.355` / `0.015` / `0.889` | `2.73x` / `3.67x` | `2.27` / `0.249` | `MacroAligned` / `MacroAligned` |
| `04` | `R180_SMOOTH1020_04_DCE_p_10m_1787916000_long` | `tianqin:KQ.i@DCE.p` `10m` `long` | `2026-08-28 11:20` | `6/6/12` | `0.336` / `0.000` / `0.921` | `2.39x` / `3.39x` | `2.44` / `0.462` | `MacroAligned` / `MacroAligned` |
| `05` | `R180_SMOOTH1020_05_CZCE_SH_15m_1784286000_short` | `tianqin:KQ.i@CZCE.SH` `15m` `short` | `2026-07-17 11:00` | `9/6/15` | `0.449` / `0.020` / `0.902` | `1.85x` / `2.53x` | `1.79` / `0.409` | `MacroAligned` / `MacroAligned` |
| `06` | `R180_SMOOTH1020_06_SHFE_sn_240m_1728590400_long` | `tianqin:KQ.i@SHFE.sn` `240m` `long` | `2024-10-10 20:00` | `7/4/11` | `0.077` / `0.000` / `0.938` | `2.29x` / `4.06x` | `2.42` / `0.547` | `MacroAligned` / `MacroAligned` |
| `07` | `R180_SMOOTH1020_07_USDCNH_240m_1784001600_short` | `mt4:USDCNH` `240m` `short` | `2026-07-14 04:00` | `6/8/14` | `0.577` / `0.000` / `0.695` | `2.35x` / `2.96x` | `1.85` / `0.348` | `MacroAligned` / `CounterMacroReversal` |
| `08` | `R180_SMOOTH1020_08_GFEX_lc_30m_1767187800_short` | `tianqin:KQ.i@GFEX.lc` `30m` `short` | `2025-12-31 13:30` | `6/7/13` | `0.704` / `0.000` / `0.912` | `2.64x` / `3.15x` | `2.59` / `0.418` | `MacroAligned` / `CounterMacroReversal` |
| `09` | `R180_SMOOTH1020_09_CZCE_OI_120m_1768204800_short` | `tianqin:KQ.i@CZCE.OI` `120m` `short` | `2026-01-12 08:00` | `7/4/11` | `0.452` / `0.127` / `0.824` | `2.21x` / `3.25x` | `2.34` / `0.484` | `MacroAligned` / `MacroAligned` |
| `10` | `R180_SMOOTH1020_10_XAUUSD_10m_1794269400_long` | `mt4:XAUUSD` `10m` `long` | `2026-11-10 00:10` | `8/7/15` | `0.752` / `0.022` / `0.738` | `2.06x` / `2.29x` | `1.95` / `0.232` | `MacroAligned` / `MacroAligned` |
| `11` | `R180_SMOOTH1020_11_OILUSD_10m_1794489000_short` | `mt4:OILUSD` `10m` `short` | `2026-11-12 13:10` | `8/7/15` | `0.246` / `0.000` / `0.895` | `1.96x` / `3.58x` | `1.97` / `0.386` | `MacroAligned` / `CounterMacroReversal` |
| `12` | `R180_SMOOTH1020_12_CZCE_OI_15m_1787950800_long` | `tianqin:KQ.i@CZCE.OI` `15m` `long` | `2026-08-28 21:00` | `5/7/12` | `0.333` / `0.000` / `0.795` | `2.26x` / `3.45x` | `1.92` / `0.440` | `MacroAligned` / `MacroAligned` |
| `13` | `R180_SMOOTH1020_13_USDCNH_15m_1793630700_long` | `mt4:USDCNH` `15m` `long` | `2026-11-02 14:45` | `7/8/15` | `0.363` / `0.000` / `0.934` | `2.45x` / `3.27x` | `2.24` / `0.418` | `MacroAligned` / `CounterMacroReversal` |
| `14` | `R180_SMOOTH1020_14_SHFE_sn_60m_1767186000_short` | `tianqin:KQ.i@SHFE.sn` `60m` `short` | `2025-12-31 13:00` | `6/7/13` | `0.249` / `0.000` / `0.935` | `2.41x` / `3.35x` | `2.64` / `0.408` | `MacroAligned` / `MacroAligned` |
| `15` | `R180_SMOOTH1020_15_CFFEX_IM_15m_1782727200_short` | `tianqin:KQ.i@CFFEX.IM` `15m` `short` | `2026-06-29 10:00` | `7/8/15` | `0.540` / `0.000` / `0.837` | `2.10x` / `2.60x` | `1.82` / `0.313` | `MacroAligned` / `MacroAligned` |
| `16` | `R180_SMOOTH1020_16_CZCE_SH_240m_1747051200_long` | `tianqin:KQ.i@CZCE.SH` `240m` `long` | `2025-05-12 12:00` | `6/5/11` | `0.353` / `0.010` / `0.992` | `2.60x` / `3.88x` | `2.44` / `0.459` | `MacroAligned` / `MacroAligned` |
| `17` | `R180_SMOOTH1020_17_CZCE_SA_120m_1753905600_short` | `tianqin:KQ.i@CZCE.SA` `120m` `short` | `2025-07-30 20:00` | `5/7/12` | `0.122` / `0.000` / `0.952` | `3.76x` / `5.06x` | `3.70` / `0.313` | `MacroAligned` / `CounterMacroReversal` |
| `18` | `R180_SMOOTH1020_18_CFFEX_IM_120m_1754899200_long` | `tianqin:KQ.i@CFFEX.IM` `120m` `long` | `2025-08-11 08:00` | `8/5/13` | `0.532` / `0.026` / `0.936` | `1.88x` / `2.39x` | `1.77` / `0.570` | `MacroAligned` / `MacroAligned` |
| `19` | `R180_SMOOTH1020_19_GFEX_lc_10m_1786371000_long` | `tianqin:KQ.i@GFEX.lc` `10m` `long` | `2026-08-10 14:10` | `7/6/13` | `0.051` / `0.005` / `0.995` | `2.48x` / `3.80x` | `2.42` / `0.292` | `MacroAligned` / `MacroAligned` |
| `20` | `R180_SMOOTH1020_20_DCE_p_60m_1793221200_short` | `tianqin:KQ.i@DCE.p` `60m` `short` | `2026-10-28 21:00` | `10/4/14` | `0.416` / `0.082` / `0.845` | `1.86x` / `2.76x` | `1.86` / `0.403` | `MacroAligned` / `MacroAligned` |

## 6. 专项复验结论（$O_{\text{eq}}$ 与 $\kappa_{\text{ratio}}$ 口径核查 · 2026-11-22）

1. **核心数学与工程无误**：[`eval_relvel_overshoot_damping`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-22_180_smooth_scurve_relvel_damping_ag_explore/smooth_scurve_relvel_lego.py#L343-L421) 内 `lag_diff = 0.5*(m-f)`、$O_{\text{eq}}$（原始价差峰值除以 `lag_diff * mean_vm`）与 $\kappa_{\text{ratio}} = \text{std}(\Delta^2\text{MA}_m)/\text{std}(\Delta^2\text{MA}_f)$（慢线在分子、快线在分母）量纲及方向完全正确，函数内部零 `ATR` 依赖，P0 截断与仿射镜像均 `0` 差，全市场 `40` 序列跨断档越界为 `0`。
2. **检出 4 项实现细节与阈值偏差（原脚本带哈希保留不动，留待下轮顺延修正）**：
   - **`tpk` 沿用 `argmax(G/ATR)` 而非纯均线峰 `argmax(MA_f - MA_m)`**：`40` 序列被检窗口中 **`225/536 (42.0%)`** 出现 `tpk_atr != tpk_raw`（如 `STR-V2-0012/S-0393` `tpk_diff=-3`，令 $O_{\text{eq}}$ 从 `1.874` 降至 `1.799`；`S-0476` `tpk_diff=+1`，令 $O_{\text{eq}}$ 从 `3.173` 降至 `2.913`），且上游 `eval_pair_fast_mid_pure` 仍保留 `pk_g_atr >= 0.98`，属于叠在 `ATR` 门上的二次约束。
   - **$\kappa_{\text{ratio}}$ 切片漏掉交叉后首根加速度 $a_{t_0+1}$**：`vf_w`/`vm_w` 从 `t0+1` 起算导致 `np.diff` 仅取 `[t0+2 .. j]`（如 `S-0654` $\kappa_{\text{ratio}}$ 从 `0.498` 缩至 `0.387`、`S-0476` 从 `0.535` 跳至 `0.622` 贴近 `B4` 红线）。
   - **`B4`（`gold6`）把 `max_kappa` 收紧回 `0.625`、`min_o_eq` 收紧至 `1.75`**：与 `FINDINGS.md` `#53` 建议的宽松阈值（$\kappa_{\text{ratio}} \le 0.80, O_{\text{eq}} \ge 1.65$）及 `B3`（`max_kappa=0.78, min_o_eq=1.58`）不一致，直接导致 `lego_ma1020_pure_r1` 好卡 `R176_MA1020_11_USDCNH_10m_1795092600_long` 因 `low_O_eq(1.593 < 1.75)` 在 `B4` 被误杀（同时贴近 `S-0005` `1.764`、`S-0393` `1.799`）。
   - **全市场边际消融正交性分化**：$O_{\text{eq}}$ 因与 $\gamma_{v,S1}$ 高度共线，在 `40` 序列上仅独立否决 `3/431`（`B3`）与 `2/105`（`B4`）；而 $\kappa_{\text{ratio}}$ 与速度/超调完全正交，两档的 `8/8` 拦截均为独立贡献。`pure_ma1020_foundation_r1` 中 `9/9` 坏卡的拦截主力仍是 `eval_single_ma_smooth_scurve`（坏卡 $O_{\text{eq}}\in[1.689,2.633]$、$\kappa_{\text{ratio}}\in[0.233,0.638]$）。
