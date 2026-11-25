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
