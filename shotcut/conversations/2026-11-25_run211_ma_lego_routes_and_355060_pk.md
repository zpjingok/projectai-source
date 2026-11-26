# 2026-11-25 整合收敛：`wave2_decay_exit` 独立抽离 + `Run 211`（`35-50-60` PK 与 `L1..L6` 积木新路线）

## 1. 模块收敛与清理
- 抽出独有在途离场积木：[quant_lib/exits/wave2_decay_exit/v1.py](../../quant_lib/exits/wave2_decay_exit/v1.py)（`sha12=7e9849f18b8f`，[test_v1.py](../../quant_lib/exits/wave2_decay_exit/test_v1.py) **`4/4 OK`**），承接二波斜率坍塌（`SH 15m 11-23`）与持仓均线圆弧顶翻负（`RU 10m MA10 11-24 09:40~09:50`）。
- 标定过渡原型 [meso_wave_evolution/v1.py](../../quant_lib/regimes/meso_wave_evolution/v1.py) 为已拆解封存；锁定已被 `Run 209/210` 引用的 [ma_primitives/arc.py](../../quant_lib/regimes/ma_primitives/arc.py)（`sha12=1f2417721a06`）。

## 2. `Run 211` 核心结果（`Design_2025_2026 ONLY`, `15×9`, `Val_Look=0, MT4_Look=0`）
- **P0 与校验**：`21` 镜像/`6` 截断 `0` 差、`core_v1 17/17`、`ma_primitives 6/6`、`wave2_decay_exit 4/4`、`report_num_verify=True`（详见 [Run 211 report.md](../../quant_lib/backtests/2026-11-25_211_ma_lego_routes_and_355060_pk_ag_explore/report.md)）。
- **Part A（`35-50-60` PK）**：
  - `V2 5_10_20 T1` / `V2 10_20_35 T2` 上 `M0_Base` 全面胜出，`OrbitAB / CondC12 / Fusion` 均大幅负增（Focus 3 轨合计 `-336.75R / -500.95R / -338.70R`），**`V2` 底座禁止加 `35-50-60` 硬门控**；
  - 仅在裸 `Raw_S20` 上 `M2_Orbit_B` 将 `Focus StepBE IndepTF` 从 `+321.84R` 提至 **`+421.74R`**（`All_9TF +431.37R`），裁定保留 **`ma355060_orbit_fsm`**，将 **`ma355060_conduction`** 标为历史对照。
- **Part B（`L1..L6` 新路线）**：
  - `L3_35a2l_20s`（`98.8%` 非 `V2`, `Focus +283.58R/+286.82R`）与 `L4_60a2l_35l_20s`（`98.6%` 非 `V2`, `+211.41R/+240.57R`）证实可覆盖 `V2` 盲区；
  - 无 K 线质量过滤时信号过密（`2,783~10,482` 笔，均 R `+0.033~+0.080R`），仅 **`L2 All_9TF StepBE`**（`6,691t +533.43R/+0.0797R, Δ vs RS +0.0396R, z=+1.24, 20/20`）显著优于随机，且直接并入 `V2 SharedK1` 会抢坑拉低 `Eq15 -27%..-61%`；
  - **`SHALLOW_S` vs `DEEP_S` 剧烈分化**：`L1/2/4/5/6` 上 `SHALLOW_S` 完胜（`L6 Focus Wait3R SHALLOW +549.24R/+0.1004R` vs `DEEP +38.57R/+0.0091R`），而 `L3` 上 `DEEP_S`（`Focus StepBE +191.57R/+0.1027R`）反超 `SHALLOW_S`（`+100.51R/+0.0348R`）。

## 3. 下一步
- 将另一对话刚建好的中性 K 线积木 [kline_primitives/](../../quant_lib/regimes/kline_primitives/FORMULA.md) 与 `Run 211` 筛出的高潜力纯均线骨架（如 `L2_20a2l_10s SHALLOW_S`、`L6_20l_10l_5s SHALLOW_S`、`L3_35a2l_20s DEEP_S + Orbit`）正交叠加去伪（把均 R 从 `+0.08R` 提纯到 `+0.30R+` 后再谈独立配仓），并在另一条探索线单独验证 `wave2_decay_exit/v1.py` 对持仓单的减回吐增益。

## 4. `STR-V2-0012/S-0744` 审计结论与 `L2` 提纯线索（`D-77` 零改代码覆盖）
- **样本定位**：`tianqin:KQ.i@CZCE.OI` `3m` 空，`main_judgment_time=1795467780`（`2026-11-23 21:03`, bar `9753`），分组 `['落入夹角', 'MA20-35', 'MA10-20-35']`。
- **命中情况**：
  - **已覆盖**：[single_ma_scurve.py](../../quant_lib/entries/s_curve/single_ma_scurve.py) (`p=10`) 与 **`L2_20a2l_10s`（`MA20 arc_to_line + MA10 S`）在 `dj=0`（`j=9753`）零改代码精准命中**；依 `D-77 §2` 不修改任何入场/原语脚本。
  - **现役 V2 漏报原因**：`Run 196 V2` `10_20_35` 上 `rm_s=ok(age=22, onset=True)` 与 `rf_s=ok` 均通过，但双线走廊 `_eval_t1_pair_raw_corridor` / `_t2_eval_pair_fast_mid_pure` 因 `s1_len=15 > max_s1=12` 报 `onset_time_out(15,9,24)` 拒单（`j>=9754` 转 `old_wave_no_cross`）。
- **几何定量指标**：
  - `MA10` `[9734..9753]`：`tot=19 (1.90p), dn=10 (1.00p), re=3, u_max=+0.3101, u_min=-0.1024, u_j=+0.0652, rho_v=-0.330, ma_ret=4.18%`（紧贴 `4.0%` 浅/深弯边界）；前半弧 `[9740..9750]` 二次拟合 $R^2=0.9935$，后半弧 `[9749..9756]` 二次拟合 $R^2=0.9794$（`[9750..9755]` $0.9625$），整段 `[9738..9756]` 三次拟合 $R^2=0.9593$。
  - 直线载体：`MA20` `[9735..9753]` 线性 $R^2=0.9987$（`20:LINE(19), 20:A2L(19)`）；`MA35` `[9739..9753]` 线性 $R^2=0.9541$（`35:LINE(6), 35:A2L(17)`）。
  - `落入 MA20-35 夹角`：`[9750..9751]` 反抽高点 `9720 / 9718` 分别探入 `[MA20, MA35]` 区间 `39% / 32%` 未破 `MA35`，`j=9753` 时 `MA10` 收敛至 `MA20` 下方 `+0.26 ATR` 未交叉。
- **真实走势与 `L2` vs `L5` 同图对照**：
  - `j=9753`（`C=9692.0, SL=9721.07, Risk=29.07pt`）：`5` 根 `MAE=-0.138R`，`2` 根（`6` 分钟）下杀至 `9639`（`MFE=+1.82R`，若紧止损 `9711` 则 `+2.79R`）。但因 `+1.82R < +2.0R` 阶梯保本线，`StepBE_No48` 仅抬损至 `-0.35R`，在 `[9771] 21:57` 反抽 `9720` 被打出 **`-0.419R` 净 2t**（`Wait3R_No48` 在 `[9772] 22:00` 打满 **`-1.069R` 净 2t**）；而 `ma_arctop_mask` 已于 `[9763] 21:33`（`C=9691.0`）触发平仓告警（若紧止损 `9711` 则 `StepBE` 在 `[9763]` 锁 `+0.045R` 净 `2t`）。
  - `j=9769`（`21:51`, `C=9674.0, SL=9694.24, ma_ret=28.5%`）：`L5_35l_20l_10s` 与 `20line_10s` 追入末端二波，`[9770]` `21:54` `H=9701` 一棒打损（`-1.000R` / `-1.099R 2t`）；**`L2_20a2l_10s` 自动拦掉 `9769`**（`MA20` 在 `[9760..9764]` 滞速至 `-0.029`，且 `9769-9734=35 > 1.50p=30` 使 `20:A2L` 鲜度过期）。
- **提纯线索**：`S-0744` 的 `ma_ret=4.18%`（贴近浅弯）+ 价格 `落入 MA20-35 夹角` 未破外线 + `MA20` `arc_to_line` 鲜度窗，是把 `L2_20a2l_10s` 从 `Run 211` 的 `6,691` 笔提纯为高期望子集的直接结构候选。

