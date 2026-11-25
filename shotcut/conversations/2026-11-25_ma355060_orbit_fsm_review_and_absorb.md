# 2026-11-25 `MA 35-50/60` 双阶段轨道与初生试错状态机审查与吸纳记录

## 结论与定位
- 已将上传包 `ma35_50_60_regime_fsm_codex_bundle.zip` 内的状态机审查修复后吸纳进 [`quant_lib/regimes/ma355060_orbit_fsm/`](../../quant_lib/regimes/ma355060_orbit_fsm/v1.py)（`VERSION = "1.0.0-orbit-fsm"`, `sha12 = 708f2861224b`）。
- 定位：与既有 [`ma355060_conduction/v1.py`](../../quant_lib/regimes/ma355060_conduction/v1.py)（10K 速度序 + ER + 防脉冲权重）和 [`ma5060_dynamic_support/v1.py`](../../quant_lib/regimes/ma5060_dynamic_support/v1.py)（窗口内 MA50/60 拖底分类）互补，负责以因果迟滞双阶段 FSM 区分 **初生试错态 `A_Ignition (1)`** 与 **稳态曲率阻尼轨道 `B_Cruise (2)`**。
- **未动项**：未跑策略回测，未改 `Run 48`、`V2` 研究底座、`live_monitor/` 实盘/影子/预备役或闭卷数据。

## 原稿查出的 5 处问题与修复
1. **`STATE_IDLE` 计数抢占漏洞（命中 7 次）**：原 `if cruise_enter: ... a_streak = 0 elif ign_enter:` 在 `a_streak=1` 时遇单根同时满足 `cruise_enter & ign_enter` 的加速棒会把 `a_streak` 清零且因 `b_streak=1 < 2` 仍停留在 `IDLE`。实测在 `S-0700 / S-0702` (`KQ.i@DCE.p s60m`) 的 `bar 1660..1668` 吞掉连续 `9` 根小时线 `State A`。已改为 `a_streak` 与 `b_streak` 独立计数后再裁决升级。
2. **`State A` 内单棒 `cruise_enter` 绕过 `ign_hold` 漏洞**：原 `State A` 遇到单根 `cruise_enter` (`b_streak=1`) 时跳过 `not ign_hold` 退出检查（即使 `bias > 3.00` 也多留 1 根 `State A`）。已改为未达 2 根确认 `State B` 时仍校验 `ign_hold`，不满足即回落 `Idle` 且保留 `b_streak=1`。
3. **`pandas` 依赖、`ATR min_periods=5` 误差与仿射镜像浮点漂移**：原 `P' = K - P` 在 $K=10^8 / 10^{12}$ 下分别出现 `1.773e-08 / 1.490e-04` 误差，且 `ATR14` 使用 `min_periods=5` 与规范公式不符。已改为纯 `stdlib + numpy`（`c0 = c - c[0]` 原点偏移 + `sliding_window_view` 向量化计算），`K=1e9` 镜像与 `3.7x` 缩放精确 `0` 差。
4. **`_resample_completed_bars` 下标取整脆弱性**：`np.arange // tf_mult` 在滑动尾窗移动 1 根时会整体漂移分组边界；按规范主结论锁定本级别连续 OHLC 棒序（`D-75`），不内置 Index 分组重采样。
5. **诊断字段与遗漏同批样本 `STR-V2-0015/S-0705`**：补全 `zh2/zh3` 与多空统一查询输出 `evaluate_bar_orbit_fsm` + 策略配方适配器 `REGIME_FN / make_regime_gate`；补测 `S-0705`（`DCE.p s60m long`, `LagA=+15b, LagB=+23b, HoldB=100.0%, ExitLag=+9b`），修复全库遍历 `STR-V2-0015` 缺 50/60 段会 `ValueError` 崩溃的问题。

## 关键文件与验证数字
- 核心实现：[`quant_lib/regimes/ma355060_orbit_fsm/v1.py`](../../quant_lib/regimes/ma355060_orbit_fsm/v1.py)（`sha12=708f2861224b`）、[`__init__.py`](../../quant_lib/regimes/ma355060_orbit_fsm/__init__.py)
- 公式与样本资产：[`FORMULA.md`](../../quant_lib/regimes/ma355060_orbit_fsm/FORMULA.md)、[`samples_pool.json`](../../quant_lib/regimes/ma355060_orbit_fsm/samples_pool.json)（`11` 正例 + `9` 前置震荡/尾段负例）
- 索引与状态：[`quant_lib/INDEX.md`](../../quant_lib/INDEX.md)、[`NOW.md`](../../NOW.md)
- 验证结果：
  - `.venv/bin/python -m unittest quant_lib/regimes/ma355060_orbit_fsm/test_v1.py -v` → **`4/4 OK (6.468s)`**（含 AST 纯净、`KQ.i@DCE.p 60m` & `KQ.i@SHFE.ni 10m` 10 刀截断 / `K=1e9` 镜像 / `3.7x` 缩放 `0` 差、2 项 FSM 漏洞回归、`STR-V2-0015` 10 快照 `11` 段正例基准 0 误差复现）
  - `.venv/bin/python -m unittest discover -s e08_backtest/core_v1/tests -v` → **`17/17 OK (42.512s)`**

## 下一步
- 若需用于入场前背景过滤或仓位分档（`State A 0.30` / `State B 1.00`），在 `quant_lib/strategies/` 新建薄配方挂载 `ma355060_orbit_fsm.REGIME_FN` + `make_regime_gate`，按 `Design_2025_2026` 跑 1 对 1 与流式 `K=1` 对照消融（对比 `Base` 与 `ma355060_conduction`）。
