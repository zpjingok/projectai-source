# 会话纪要：`gemini_10-20` 双蒙版耦合方案拆解与本地 `s_curve` 体系进化讨论

- **日期**：`2026-12-01`（纯技术审查与架构讨论，**零改动 `quant_lib/` 现役代码、零跑回测、`Val_Look_Increment = 0`、`MT4_Look_Increment = 0`**）
- **审查对象**：[`quant_lib/entries/s_curve/gemini_10-20/`](../../quant_lib/entries/s_curve/gemini_10-20)（含交付包 [`sma10_sma20_agent_pack/`](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack) 内的分阶段基线 [`sma10_sma20_scurve_scanner.py`](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/sma10_sma20_scurve_scanner.py)、零切分双蒙版主力 [`coupled_mask_registration.py`](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/coupled_mask_registration.py)、复验脚本 [`run_agent_benchmark.py`](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/run_agent_benchmark.py) 及公式文档 [`formular.md`](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/formular.md)）
- **对照本地模块**：[`v2_dual_track_engine.py`](../../quant_lib/entries/s_curve/v2_dual_track_engine.py)、[`scurve_evolved_v2.py`](../../quant_lib/entries/s_curve/scurve_evolved_v2.py)、[`single_ma_scurve.py`](../../quant_lib/entries/s_curve/single_ma_scurve.py)、[`v3_unified.py`](../../quant_lib/entries/s_curve/v3_unified.py)、[`c8_macro_or_c2.py`](../../quant_lib/entries/s_curve/c8_macro_or_c2.py)、[`midtrend_fast_s_v1.py`](../../quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py)、[`multi_ma_s_fsm`](../../quant_lib/regimes/multi_ma_s_fsm/FORMULA.md)、[`in_trend_s_fsm`](../../quant_lib/regimes/in_trend_s_fsm/FORMULA.md) 及 [`11-28 三代 S 弯解耦蓝图`](2026-11-28_scurve_2ma_fsm_decoupling_gate1_blueprint.md)。

---

## 一、核心定性：“蒙版配准”与本地“状态机积木”是不是一回事？

**结论：在“空间分层”上 80% 就是同一件事；但在“时间轴怎么算耦合”上有 20% 的实质差异，且这 20% 恰好切中了本地 `V2` 的切峰边界痛点。**

### 1.1 空间分层的同构对照表（为什么感觉是一回事）

| `gemini_10-20` 概念 | Gemini 数学定义 | 本地现有对应模块 | 对比结论 |
|---|---|---|---|
| **快线蒙版 `F1 / F2 / F3`**<br>（深圆弧 / 标准微弯 / 平头紧旗） | 腰部窗最小速度 $\hat{v}_{10,\min}$ 分三档：$\le -0.08$、`(-0.08, 0)`、`[0, 0.10 v_max]` | [`single_ma_scurve.py`](../../quant_lib/entries/s_curve/single_ma_scurve.py) / [`single_ma_s_fsm/v1.py`](../../quant_lib/regimes/single_ma_s_fsm/v1.py) 的速度比 $\rho_v = u_{\min}/u_{\max} \in [-0.65, +0.22]$，输出 `DEEP_S` 与 `SHALLOW_S` | **完全同源**：本地早已用连续速度谷统一了圆头弯曲与“以横代调”浅旗形 |
| **中线蒙版 `M2_AccelArch`**<br>（越调越陡顺拱，占样本 57.9%） | 二阶段/一阶段中线均速比 $r_{20} > 1.15$ 且 $\min \hat{v}_{20} \ge 0$ | [`ma_primitives`](../../quant_lib/regimes/ma_primitives) `ARC_TO_LINE`（[`multi_ma_s_fsm/v2..v4`](../../quant_lib/regimes/multi_ma_s_fsm/v4.py)）及 [`v2_dual_track_engine.py`](../../quant_lib/entries/s_curve/v2_dual_track_engine.py) `Track1_B4` 二次凸率 `convex_ratio >= 0.065, s2_over_s1 >= 1.06` | **完全同源**：都在抓“一阶段冲量延后传导至中线重心”的顺拱期 |
| **中线蒙版 `M1_RigidLine`**<br>（笔直铁轨，占样本 36.8%） | $r_{20} \in [0.90, 1.15]$ 且 $\min \hat{v}_{20} \ge 0$ | [`ma_primitives`](../../quant_lib/regimes/ma_primitives) `LINE` + [`in_trend_s_fsm/v1.py`](../../quant_lib/regimes/in_trend_s_fsm/v1.py)（`IT3` 成熟平行巡航） | **完全同源**：本地在 `Evo2` 中靠外接 `Tier_C_IT` 覆盖这一格 |
| **中线蒙版 `M3_DecelDip` 排雷**<br>（`F1 × M3` 双线塌陷勺子） | $r_{20} < 0.90$ 或 $\min \hat{v}_{20} < 0$ | `V2` 的 `keep_ratio >= 0.58`、`role_drop_ratio <= 0.60` 及 `v5 M1` 的 `dum3 >= -0.02 & role_drop <= 0.55` | **目标一致**：都是在拦“前冲量兜不住回调、双线同塌变勺子” |
| **`SMA35` 启动门控 `OnsetGate`** | `g_{20,35}(j) > 0 & v_{35}(j) >= 0 & g_{20,35}(j-12) <= 0.25` | `V2 Track2_b5` 的 `_t2_eval_mid_slow_carrier`（`max_gms_t0=0.65, min_gms_j=0.18`） | **高度重合**（且同样不该写死在通用入场算子内部，见第三节硬伤 1） |

### 1.2 时间轴机制的真正差异：锚点硬切分（`t0 -> t_pk -> j`） vs 零切分滚动耦合（`Zero-Split`）

- **本地 `V2`（[`v2_dual_track_engine.py`](../../quant_lib/entries/s_curve/v2_dual_track_engine.py)）与 Gemini 基线版（`sma10_sma20_scurve_scanner.py`）**：都必须先在历史窗口里找交叉起点 `t0` 和峰值点 `t_pk`，把序列硬切成 `S1 = [t0+1 .. t_pk]` 和 `S2 = [t_pk+1 .. j]` 再算各段指标。
  - **实战暴露的脆弱性**：只要 `t0` 或 `t_pk` 差 1 根 K 线，整套分段条件就会发生跳变——典型反例就是 `2026-11-28` 刚查明的 **天然橡胶 `SHFE.ru 15m (2026-11-20 11:15)`**（`Track1_B4` 第 `705` 行从 `t0+1` 切片漏算 `t0` 当根极速 `78.4`，致 `crown_ratio = 0.899 > 0.80` 误拒好单）以及 **`STR-V2-0012/S-0744`（菜油 `3m`）** 因 `onset_time_out(15,9,24)` 超出硬分段窗 `1~2` 根被拒。
- **Gemini 主力版（[`coupled_mask_registration.py`](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/coupled_mask_registration.py)）**：彻底取消了 `t0 / t_pk` 找点分段，直接在当前棒 `j` 用固定因果滑窗（`W_waist, W_var, W_wave`）计算 `C1 / C2 / C3` 三个连续物理耦合量。**这种“去分段锚点化”思路，对我们进化高召回底座（如升级 `v3_unified` 或构建 `Evo3` 补漏轨）确实有借鉴价值。**

---

## 二、结合本地现有脚本：真正值得吸收进化的 4 个具体点

在不触碰现役冻结盈利主干 `Evo2 v2`（`15` 品种 `Cap8 +361.34R, MAR 5.322`）的前提下，`gemini_10-20` 有 **4 个具体数学部件** 可以用来改进本地下一代 `s_curve` 入场与诊断工具：

### 1. 用 `C2`「单侧减速半方差」替代本地双向加速度标准差，一式打通 `M1(铁轨)` 与 `M2(顺拱)`
- **本地现存缺陷**：[`v2_dual_track_engine.py`](../../quant_lib/entries/s_curve/v2_dual_track_engine.py#L620-L640) 与 [L825-L839](../../quant_lib/entries/s_curve/v2_dual_track_engine.py#L825-L839) 使用双向标准差 `std_am = std(diff(vm))` 计算 `kappa_ratio = std_am / std_af <= 0.78` 及 `am_cv <= 0.68`，同时 `Track1_B4` 硬卡 `s2_over_s1 >= 1.06 & convex_ratio >= 0.065`（耗时 `np.polyfit`）。
  - 后果 A：双向 `std(a_m)` **把中线正向提速顺拱（$a_m > 0$，好现象）和中线失速下凹（$a_m < 0$，坏现象）同等惩罚**；
  - 后果 B：`Track1_B4` 硬卡正向二次曲率，把匀速直线铁轨 `M1` 全挡在门外，逼着我们在 `Evo2` 里额外拼一个 `in_trend_s_fsm (IT3)` 才能接回直线轨道。
- **改进写法**：改用尺度归一化速度 $\tilde{u}_p = \sigma\sqrt{p}\Delta\text{SMA}_p/\text{ATR}_{14}$ 与单侧负向加速度 $\min(0, \Delta\tilde{u}_m)^2$：
  $$\operatorname{Var}_{W}(\tilde{u}_f) \ge \kappa_0 \cdot \frac{1}{W}\sum_{k=0}^{W-1} \min\bigl(0,\, \Delta\tilde{u}_{m, j-k}\bigr)^2$$
  - 中线等速直线（$\Delta\tilde{u}_m = 0$）惩罚为 `0` $\implies$ 自动兼容 `M1`；
  - 中线越调越陡（$\Delta\tilde{u}_m > 0$）惩罚也为 `0` $\implies$ 自动兼容 `M2` 且零 `polyfit` 开销；
  - 唯独中线跟着快线一起减速变勺子（$\Delta\tilde{u}_m < 0$）会被平方放大一票否决 $\implies$ 精准狙击 `M3` 勺子陷阱。

### 2. 将 `C1`「纯 SMA 扣抵回声冲量守恒」推广到任意周期比 `(f, m)`，根治退窗假拐头（`F-14`）
- **物理机制**：利用纯 SMA 精确差分恒等式，对**任意**快中周期对 $f < m$（不限于 $m=2f$，兼容 `(20, 35)`），中线速度严格等于当前快线速度与 $f$ 根前滞后块速度的加权和：
  $$\Delta\text{SMA}_m(t) \equiv \frac{f}{m}\Delta\text{SMA}_f(t) + \frac{m - f}{m}\Delta\text{SMA}_{m-f}(t - f)$$
- **改进价值**：
  - 本地 `NI 5m 10:35` 止损反例（[`samples_pool.json` L1666](../../quant_lib/entries/s_curve/samples_pool.json#L1666)）正是因为 `C[t] > C[t-10]` 退窗回声伪造了 `MA10` 微翘，而前序冲量其实已经衰减、`MA5` 正在下压；
  - 直接比较“滞后窗 $\Delta\text{SMA}_{m-f}(t-f)$ 的正回声积分”与“近窗 $\Delta\text{SMA}_f(t)$ 的回调负冲量积分”，无需找 `t0 / t_pk` 即可量化“前一波老本到底兜不兜得住眼前的洗盘”，正好补强 [`v3_unified.py`](../../quant_lib/entries/s_curve/v3_unified.py) 偏宽的载体条件。

### 3. 引入 `C3`「有界切角剪刀—中轴同拍回勾」，消除强扣抵下的 1 棒滞后与跳空斜率畸变
- **本地现存痛点**：
  1. [`single_ma_scurve.py` L70](../../quant_lib/entries/s_curve/single_ma_scurve.py#L70) 与 [`midtrend_fast_s_v1.py`](../../quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py) 死卡触发棒快线斜率必须已翻正（`u_f[j] > 0.005`）。当 `f` 根前恰逢极值扣抵点时，哪怕当根已拉出吞没大好 K、`MA3` 已翘头，快线斜率仍可能卡在 `-0.02 ~ -0.005`——导致棕榈油 `1d 2026-11-17` 滞后 1 天入场（止损风险 `R0` 从 `281` 暴增至 `456`），或天然橡胶 `30m 11-18 13:30`（`dMA5` 减速未翻正）全系 `s_curve` 漏检。
  2. 夜盘单棒 `+5 ATR` 跳空（如 `INE.sc 10m 22:10`）会把线性斜率均值撑爆。
- **改进价值**：
  - 用 $\theta_p = \arctan(\tilde{u}_p) \in (-\frac{\pi}{2}, \frac{\pi}{2})$ 天然压缩极端跳空棒的异常杠杆；
  - 允许快线处于**拐点微负但加速回勾区**（如 $\tilde{u}_f \in [-0.15, 0]$ 且 $\Delta\tilde{u}_f > 0$），只要双线剪刀角 $\Delta(\theta_f - \theta_m) > 0$（走廊停止收口开始重张）、中轴角 $\Delta\frac{\theta_f + \theta_m}{2} > 0$ 且配齐本地严选好 K（收盘站上 `MA_f` + `MA3` 同向），即可在客观拐点当根精准上车，不必等滞后 1 根追宽损。

### 4. 把 `3×3 (F1..F3 × M1..M3)` 蒙版分类器先装进只读诊断包 [`auto_xray_abcd_v1.py`](../../quant_lib/diagnostics/auto_xray_abcd_v1.py)
- 衔接 [`11-28 Evo3 解耦蓝图`](2026-11-28_scurve_2ma_fsm_decoupling_gate1_blueprint.md)：本地 `V3b_RoleAndBar` 已覆盖 `34/41` 样本但裸跑达 `14,585` 笔、最大回撤 `298.3R`。
- 零改入场模块，直接用 `F1/F2/F3 × M1/M2/M3` 给 `Evo2` 与 `V3b` 在 `Design_2025_2026`（15 品种）的所有历史信号打九宫格标签，按扣 `2t` 真走势净 `R` 出表：一眼就能看清 `F3_FlatFlag`、`M3_DecelDip` 等格子在真实成本与结构止损 `R0` 下到底是金矿还是出血点。

---

## 三、冷峻排雷：`gemini_10-20` 不可直接照搬的 6 处设计缺陷与反例

1. **违反 `D-72` 解耦原则：把 `SMA35 OnsetGate` 硬编码进入场，两头误伤**
   - 代码证据：[`coupled_mask_registration.py` L194-L199](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/coupled_mask_registration.py#L194-L199) 要求 `g_{20,35}(j) > 0 & v_{35}(j) >= 0 & g_{20,35}(j-12) <= 0.25 * tau_scale`。
   - 反例 A（杀成熟轨道中继）：`g_{20,35}(j-12) <= 0.25` 直接封死 100% 的成熟平行轨道 S 弯（本地 `Evo2` 主力盈利分支 `Tier_C_IT`、焦煤 `5m 22:55`、沪锡 `15m 14:15`），因为成熟趋势中 `MA20-MA35` 早就张开 `1.0 ~ 2.3 ATR`。
   - 反例 B（杀首波双线转折）：`g_ms(j) > 0 & v_s(j) >= 0` 在迁往 `5-10-20` 时等价于死卡 `v_{20} >= 0`——这正是 `2026-11-28` 查明 `C8` 漏检天然橡胶 `15m 11:15`（当时 `MA5-MA10` 完美空头 S 弯，但 `MA20` 刚走平 `ut_20 = -0.012`）和棕榈油 `2d S-0734` 的同一把错误慢线锁。
   - **本地正确做法**：`s_curve` 内部只管纯双线/三线局部几何，宏观位置一律交给上层 `strategies/` 挂载独立状态机（`顺大河 ∪ 破箱/圆弧首浪`、`ma_cascade_v3`）。

2. **所谓“零调参跨档迁移（`--periods`）”存在两处数学量纲 Bug（伪无魔数）**
   - **Bug 2a（漏乘 $\sqrt{p}$ 随机游走尺度因子）**：[`coupled_mask_registration.py` L156-L161](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/coupled_mask_registration.py#L156-L161) 定义 `v_p = diff(m_p) / atr` 未乘 $\sqrt{p}$。根据布朗运动滤波定律，$\operatorname{std}(\Delta\text{SMA}_p) \propto p^{-1/2}$；当从 `10-20` 切到 `20-35` 时，`v_20` 幅值天然缩小 $\sqrt{2} \approx 1.414$ 倍，但 L252 `psi_max > 0.15` 与 L278 `min_vf_j <= -0.08` 却是写死的绝对常数，跨档必失真（本地 [`ma_primitives`](../../quant_lib/regimes/ma_primitives) 早已用 `v_tilde = sqrt(p) * v` 解决）。
   - **Bug 2b（把 `10-20` 经验值包装成周期分数）**：将 `0.90` 写成 `(n_f - 1)/n_f`、将 `0.10` 写成 `1/n_f`。一旦切到 `5-10`（`n_f=5`），残留率上限放宽一倍至 `0.20`；切到 `20-35`（`n_f=20, n_m=35`），残留率上限腰斩至 `0.05`，半方差刚度 $\gamma^4 = (35/20)^4 = 9.38$（相比 `10-20` 的 `16.0` 缩水 `41%`），且 `C1` 的 `v_f.shift(n_f)` 在 $n_m \neq 2n_f$ 时在 `[t-25..t-20]` 发生 `5` 根重叠计数。

3. **`MicroGate` 的 K 线过滤极其简陋，漏防长逆影线与单棒跳空假信号**
   - [`coupled_mask_registration.py` L205-L212](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/coupled_mask_registration.py#L205-L212) 只要求 `sigma * (c - o) > 0`（收红/收绿即可，哪怕实体仅 `1 tick` 且带 `1.3 ATR` 长上影撞大均线反压墙，如本地 `SHFE.ao 30m 21:00` `-1.10R` 反例），无 `P_dir`（前向影线占比 $\le 0.25$）、无最小实体门槛、无单棒跳空（`gap >= 0.8~2.0 ATR`，如 `IM 15m 09:30`）防护。

4. **评测未过真交易门槛：缺结构止损分母 `R0`、缺 `2 tick` 成本、带窗口后验放宽**
   - [`run_agent_benchmark.py` L48-L57](../../quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack/run_agent_benchmark.py#L48-L57) 仅统计入场后固定 `12` 根 K 线的无止损 `MFE/ATR` 与 `MAE/ATR` 中位数之比（`13.88x`），完全未定义初始止损 `SL` 与风险分母 `R0`（本地 `Run 257` 刚证实 `R0` 撑大 `27%` 即便方向对也会打穿肥尾留存），未扣 `2 tick` 滑点成本，且 L136-L144 在核对 19 样本时先在区间内后验找最大落差 `best_pk` 再放宽 `8~10` 根匹配窗（`[best_pk+2, max(i_end, best_pk+10)]`）。

5. **16 棒短滑窗无多波次与箱体状态记忆**
   - 无法识别“连续 2~3 波 `MA5-MA10` 峰值递减衰竭”（[`samples_pool.json` L1496](../../quant_lib/entries/s_curve/samples_pool.json#L1496) 纯碱 `10m/15m` `-1.10R`，需本地 `ma_puff_shrink_fsm`），也无法识别“未破压缩箱体上沿抢跑”（`Run 256` 查出的 `UNBROKEN_BOX_COIL` `126t -40.88R`，需本地 `box_ma_comp_v1`）。

6. **浮点实现未做 `p0 = closes[0]` 原点平移**
   - 直接对原始高价位序列调用 `pandas.Series.rolling().var()`，在 `P' = K - P` 镜像翻转下会产生尾数舍入漂移，不满足本地 `core_v1` 严格多空镜像逐笔零差标准。

---

## 四、专项核验：Gemini 宣称的“五元组零调参直接迁移 `5-10-20 / 20-35-60`”是真的吗？

**硬裁决：假的（属于典型的“伪尺度协变 / 代数凑数”）。不仅数学量纲推不平，直接拿原包脚本在本地 `STR-V2-0012` 全库（`540` 样本 / `367` 套数据集 / `2,553,673` 根 K 线）上实测，跨档后命中率与触发密度严重失衡崩塌。**

### 4.1 本地全库实测铁证（原封不动调用 `coupled_mask_registration.py`）

| 测试档位与参数五元组 | `STR-V2-0012` 对应均线段样本命中 (`|dj|<=3`) | 本地精选天勤 S 池命中 (`|dj|<=3`) | `255.4万` K 线 `Tri-Coupled` 密度 (`onset=True / False`) | 单算子裸触发数对比 (`onset=False`: `C1 / C2 / C3`) |
|---|---|---|---|---|
| **基准档 `10-20-35`** (`3,5,10,20,35`) | **`34 / 102` (`33.3%`)** | **`14 / 27` (`51.9%`)** | **`0.201%` / `0.410%`** | `43,481` / `28,687` (`66.0%` of C1) / `42,617` |
| **小一档 `5-10-20`** (`3,3,5,10,20`) | **`39 / 332` (`11.7%`)**（跌近 3 倍） | **`5 / 15` (`33.3%`)**（漏 `S-0649/0475/0734`） | `0.268%` / **`0.596%`** | **`88,046`** / `36,600` (`41.6%` of C1) / `80,624` |
| **大一档 `20-35-60`** (`5,10,20,35,60`) | **`5 / 102` (`4.9%`)**（**暴跌近 7 倍**） | **`1 / 9` (`11.1%`)**（漏 `8/9` 大线标杆） | **`0.068%` / `0.118%`**（跌 3~3.5 倍） | **`11,336`** / `10,731` (`94.7%` of C1) / `12,884` |

*(附注：原脚本未对 `atr == 0` 做下界保护，实测在停牌/一字板 K 线上报出大量 `RuntimeWarning: divide by zero encountered in divide`。)*

### 4.2 为什么会跨档失灵？四处精确数学漏洞证明

1. **`C2` 左右物理量纲根本不等价（速度方差 vs 加速度平方，跨档松紧漂移 `5.2` 倍）**：
   - 原方程：$\operatorname{Var}(\hat{v}_F) \ge \gamma^4 \cdot \operatorname{Mean}[\min(0, \hat{a}_M)^2]$，其中 $\hat{v}_N = \frac{C_t - C_{t-N}}{N \cdot A}$。
   - 在随机游走基准（单棒波幅 $A$）下：
     - 左端是**一阶速度方差**：$\operatorname{Var}(\hat{v}_F) \propto \frac{N_F}{N_F^2} = \frac{1}{N_F}$；
     - 右端是**二阶加速度平方**（$\hat{a}_{M,t} = \frac{\Delta C_t - \Delta C_{t-N_M}}{N_M \cdot A}$ 为两独立单棒收益差）：$\mathbb{E}[\min(0, \hat{a}_M)^2] = \frac{1}{N_M^2}$；
     - 左右真实量纲比值为：
       $$\frac{\text{LHS}}{\text{RHS}} \propto \frac{1 / N_F}{(N_M / N_F)^4 \cdot (1 / N_M^2)} = \frac{N_F^3}{N_M^2} = \frac{N_F}{\gamma^2}$$
   - **推论**：该式**根本不具备尺度不变性**，左/右比值随 $N_F$ 线性膨胀！在 `(5,10)` 上基准比值为 `1.25`，`(10,20)` 为 `2.50`，切到 `(20,35)`（$\gamma=1.75$）膨胀至 **`6.53`（比 `5-10` 松了 `5.2` 倍）**——完美解释了上表中 `C2/C1` 通过比为何从 `5-10` 的 `41.6%` 飙到 `20-35` 的 `94.7%`。

2. **速度漏乘 $\sqrt{N}$ + 硬编码切角常数 + 伪无魔数分数，合力扼杀 `20-35-60`**：
   - $\operatorname{Std}(\hat{v}_N) \propto 1/\sqrt{N}$。切到 `(20, 35)` 时单线斜率天然缩水 $\sqrt{2}$ 倍，且周期比从 `2.0` 缩窄为 `35/20 = 1.75`，双线夹角更小，但 `C3` 的 `psi_max > 0.15` 却是写死常数；
   - 同时所谓“无魔数”公式 `(n_f-1)/n_f * tau_scale` 在 `(20,35)` 上把峰值走廊门槛抬高到 **`1.645 ATR`**，把腰部紧旗残留比 `1/n_f` 腰斩到 **`0.05`**（而在 `5-10` 上却放宽到 `0.40 ATR` 与 `0.20`），导致 `C1` 在 `20-35` 触发数只有 `5-10` 的 **`1/7.8`**，大级别样本命中率跌至 `4.9%`。

3. **`C1` 回声恒等式在 $N_M \neq 2 N_F$（如 `20-35`）时代数破产**：
   - 原代码 `vf_echo = v_f.shift(n_f)` 仅在 $N_M = 2 N_F$（`10+10=20`, `5+5=10`）时精确等于中线后半窗；对 `(20, 35)`，`shift(20)` 取的是 `[t-40 .. t-20]`，其中 `t-40 .. t-36` 共 `5` 根 K 线早已跌出 `SMA35` 窗口外，与当前 `SMA35` 斜率毫无物理关系（精确解必须取 $\Delta\text{SMA}_{m-f}(t-f)$ 即 `SMA15(t-20)`）。

4. **`5-10-20` 端前导均线退化重叠**：
   - 传入 `3,3,5,10,20` 时，`eff_n_u = max(3, n_u) = 3` 与 `n_v = 3` 退化为同一根 `SMA3`，五线相位阶梯塌缩为四线，`w_waist = 4`（占快线周期 `80%`，高于 `10-20` 的 `60%`）。

### 4.3 若要改成“真·跨尺度零调参协变”，需要怎么修？（本地已有现成底座）

如果后续我们要把 `C1/C2/C3` 真正做成 `5-10-20 / 10-20-35 / 20-35-60` 通用的无偏算子，必须做以下 4 处硬修正：
1. **统一采用本地 [`ma_primitives`](../../quant_lib/regimes/ma_primitives) 尺度不变量**：所有速度一律乘 $\sqrt{p}$ 化为 $\tilde{u}_p = \sigma\sqrt{p}\Delta\text{SMA}_p / \text{ATR}_{14}$（固定统一标尺 `ATR14` + `max(atr, 1e-9)` 防除零 + `p0` 平移）；
2. **修正 `C2` 量纲平衡**：二阶差分按随机游走方差乘 $p$ 归一化为 $\tilde{a}_m = p_m \cdot \Delta v_m / \text{ATR}_{14}$（使 $\mathbb{E}[\tilde{a}_m^2] \sim O(1)$ 与 $\operatorname{Var}(\tilde{u}_f) \sim O(1)$ 同阶），彻底消除 $N_F/\gamma^2$ 漂移；
3. **修正 `C1` 为任意周期比精确回声**：用 `m * v_m(t) - f * v_f(t) = (m - f) * v_{m-f}(t - f)` 提取真正在 `SMA_m` 肚子里的滞后冲量，兼容 `20-35`（`1.75` 倍）与 `35-60`（`1.71` 倍）；
4. **废除 `1/n_f` 伪无魔数**：在 $\tilde{u}_p$ 与 $\Delta\text{SMA}/\sqrt{p_m - p_f}$ 布朗归一化坐标下，残留比（如 $\rho_v \le 0.15$）与峰值张口（如 $\ge 0.85$）本身就是真正的跨尺度常数（正如本地 [`single_ma_scurve.py`](../../quant_lib/entries/s_curve/single_ma_scurve.py) 已验证支持任意 `p >= 3`）。

---

## 五、后续可落地的进化路线（供 ZPJ 讨论与拍板，当前零施工）

若后续开启下一代 `s_curve`（`Evo3` 或 `V3` 升级）专项，建议按「去糟粕、修量纲、严走 `D-78` 四道闸门」分三步选一推进：

- **选项 A（推荐先做 · 零改策略只读体检）**：将**完成上述 4 项量纲修正后**的 **`3×3 蒙版标签 (F1..F3 × M1..M3)` + 真尺度不变 `C1/C2/C3` 连续分** 接入只读诊断 [`auto_xray_abcd_v1.py`](../../quant_lib/diagnostics/auto_xray_abcd_v1.py)，对现役 `Evo2` 与高召回底座 `V3b_RoleAndBar` 在 15 品种 `Design_2025_2026` 上直接跑一次扣 `2t` 净 `R` 九宫格拆表——先用真账本验证修正后的 `C1/C2/C3` 能否把 `V3b` 的 `298R` 回撤筛成高纯度增量。
- **选项 B（耦合算子升级 `scurve_coupled_v1` · Gate 1+2 探索）**：按 [`11-28 Evo3 解耦蓝图`](2026-11-28_scurve_2ma_fsm_decoupling_gate1_blueprint.md)，锁死 `Evo2 v2` 不动，新建量纲修正后的纯双线零切分入场候选（吸收 **精确 `C1` 回声 + 量纲平衡 `C2` 半方差 + `√p` 归一化 `C3` 切角拐头 + 本地 `GoodK` 严选好 K**，**彻底剥离 `SMA35 OnsetGate`**），先在三档样本池对比原包能否把 `20-35`（`4.9%`）与 `5-10`（`33.3%`）命中率真正拉平。
- **选项 C（暂挂备查）**：将本次拆解与证伪结论留档备查，当前继续观察刚上线的预备役 `cand_cascade_v3_p3_fs3_swing_60m_1d_v2` 与 `Evo2 v2` 前向表现，暂不开新 `s_curve` 模块。

---

## 六、ZPJ 拍板执行 `Option A`（`Run 258` 15 品种只读 X 光跑表）实证结案记录

- **执行产物**：新建只读诊断模块 [`scurve_mask_xray_v1.py`](../../quant_lib/diagnostics/scurve_mask_xray_v1.py)（`be8d809c309e`）+ 单测 [`test_scurve_mask_xray_v1.py`](../../quant_lib/diagnostics/test_scurve_mask_xray_v1.py)（`c2c20dfca17d`，`diagnostics 9/9 + core_v1 17/17 OK`）+ 实验目录 [`2026-12-01_258_scurve_mask_xray_ag_explore/report.md`](../../quant_lib/backtests/2026-12-01_258_scurve_mask_xray_ag_explore/report.md)（`script=63146bf2799a`, `report_num_verify=True`, `32/32` 冻结模块 SHA12 零变, `Val_Look=0, MT4_Look=0`）。
- **核心裁决与留存结论（已写入 [`F-203`](../../knowledge/FINDINGS.md)）**：
  1. **量纲修正成效确认**：在 15 品种 `611,001` 根设计段 K 线上，跨 `(5,10)/(10,20)/(20,35)` 的 `C2/C1` 留存极差从原包的 **`51.86pp`（`42.99% -> 94.84%`）压平至 `9.39pp`（`61.03% / 64.90% / 55.51%`）**，精选天勤 `20_35` 样本命中从 `1/6` 升至 `3/6`（`GoodK |dj|<=3`）/ `4/6`（`|dj|<=5`）。
  2. **锁死现役 `Evo2_v2` 不动**：`Evo2_v2`（`Indep 2,234t +708.97R` / `Cap8 1,560t +361.34R` `0.00R` 对账）内部真凹陷勺子 `M3_NegSpoon` 已是 `0` 笔；黄金四格占总利 `82.48%`（`+584.76R`，唯一负格为平头紧旗顺拱 `F3_FlatFlag × M2_AccelArch` `245t -15.07R`）；反事实硬绑 `Golden4Cell` 或 `SC_Tri` 会误砍桶 D 肥尾至 `78.45% / 55.20% << 95%`（`Cap8 -30.15R / -160.73R`）。
  3. **三大耦合算子优胜劣汰（留 `C2 + GoodK`，废除 `C1 / C3`）**：
     - ✅ **留 `C2_DownSemiVar`（单侧减速半方差）**：在非 `Evo2` 裸 `V3b`（`15,949t -222.60R`，其中 `F1×M3` 单格亏 `-220.87R`）上，通过组 `+112.73R` vs 未过组 `-335.33R`（**净分差 `+448.06R`**）；
     - ✅ **留 `Micro_GoodK`（严选好 K）**：通过组 `+34.87R` vs 未过组 `-257.48R`（**净分差 `+292.35R`**）；
     - ❌ **废除 `C1_EchoRatio`**（已有载体线时 `99.7%` 恒过，纯冗余）与 **`C3_ScissorInflect` 同拍切角锁**（在 `Evo2` [`+0.2453R < +0.4981R`] 与 `V3b` [`-0.0220R < -0.0062R`] 双双反向负选，误杀前一棒先拐、当棒放量突破的大肥尾）。
  4. **账户层面定位**：纯局部 `SC_Tri+GoodK` 裸跑 `All8TF StepBE Cap8` 仍有 `91.33R` 回撤，叠 `ma_cascade_v3`（`V5 Wait3R`）才达 `Cap8 +127.92R (DD 21.64R, MAR 3.138, ExTop2 +71.08R)`、袖珍 `+401.36R (+40.02R, DD 38.19R)`，仍不及现役预备役 `P3_FS3_Swing` 袖珍（`+426.48R, DD 35.35R, MAR 6.403`）。因此**不混入现役预备役抢槽**，仅将去除了 `C3` 的 **`C2_DownSemiVar + GoodK`** 留作后续 `Evo3` 双线补漏底座候选。
  5. **ZPJ 拍板结案（2026-12-01）**：选定**结案归档观察前向**——只读诊断模块 [`scurve_mask_xray_v1.py`](../../quant_lib/diagnostics/scurve_mask_xray_v1.py) 留存 `quant_lib/diagnostics/`；将“留 `C2_DownSemiVar`（单侧减速半方差）+ `Micro_GoodK`（严选好 K）、废除 `C1_EchoRatio`（`99.7%` 冗余）与 `C3_ScissorInflect`（双库反向误杀五成肥尾）”正式封存进未来 `Evo3` 储备；现役策略与 `live_monitor/` 保持零改动，继续观察已上线预备役前向表现。
