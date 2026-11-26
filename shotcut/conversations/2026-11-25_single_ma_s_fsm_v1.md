# 2026-11-25 独立单均线 6 态 S 弯状态机建档（`quant_lib/regimes/single_ma_s_fsm/v1.py`）

## 1. 立项决策
- 依据 ZPJ 指示单开纯零盈亏（`D-59`）S 单线状态机分支，将“直线 → 反弧减速 → 正弧初弯 → 过零确认 → 后置直线”统一为单遍 $O(N)$ 因果状态机。
- **绝对不触碰既有源码**：`ma_primitives/line.py` (`56ac0464cb0a`)、`ma_primitives/arc.py` (`1f2417721a06`)、`entries/s_curve/single_ma_scurve.py` (`4a45dd3d14fc`)、`v2_dual_track_engine.py` (`ab137549843c`)、`exits/scurve_traj_river/v1.py` (`76aefdd6065b`) 与 `live_monitor/` 全部保持零改动。

## 2. 落地文件清单
- 核心状态机：[quant_lib/regimes/single_ma_s_fsm/v1.py](../../quant_lib/regimes/single_ma_s_fsm/v1.py)（`sha12=eb60a34b80cd`）及 [\_\_init\_\_.py](../../quant_lib/regimes/single_ma_s_fsm/__init__.py)
- 完整公式与备选对照：[quant_lib/regimes/single_ma_s_fsm/FORMULA.md](../../quant_lib/regimes/single_ma_s_fsm/FORMULA.md)
- 样本池（`18` 正例 + `4` 负例/边界）：[quant_lib/regimes/single_ma_s_fsm/samples_pool.json](../../quant_lib/regimes/single_ma_s_fsm/samples_pool.json)
- 单元测试：[quant_lib/regimes/single_ma_s_fsm/test_v1.py](../../quant_lib/regimes/single_ma_s_fsm/test_v1.py)
- 同步登记：[quant_lib/INDEX.md](../../quant_lib/INDEX.md)、[knowledge/FINDINGS.md](../../knowledge/FINDINGS.md) (`F-160`)、[NOW.md](../../NOW.md)

## 3. 验证结果
- `quant_lib/regimes/single_ma_s_fsm/test_v1.py` **`7/7 OK`** + `ma_primitives/test_ma_primitives_and_lego.py` **`6/6 OK`**（共 `13` 项，`23.041s`）：
  - AST 零日历/零 `pandas`/零 `entries` 或 `exits` 跨层引用/零止损字段；
  - `DCE.p2701 1d` & `SHFE.ru 5m` 跨 `p=(5,10,20,35,50,60)` 的 `P'=50000-P`、`P'=1e9-P` 与 `2.75x` 缩放全 `0` 差；
  - `8` 切点严格因果前缀截断全 `0` 差；
  - `18/18` 正例全召回且子型全对，含 `S-0604 MA60`（抑制 `[560]` 毛刺并在 `599` 进入 `S5_POST_S_LINE`）与 `S-0744`（`9735..9744 S1 -> 9745..9750 S2 -> 9751..9752 S3_PRE_TURN -> 9753 S4[wave=1] -> 9754..9758 S5`，且 `9769` 标为 `wave=2` 供 `max_wave=1` 过滤）；
  - `S-0732 MA50/60` 反转穹顶及合成退窗回声 `0` 误发。
- `e08_backtest/core_v1/tests` **`17/17 OK`**（`42.448s`）。

## 4. 下一步
- 可按 `D-72` 将 `single_ma_s_fsm`（如 `max_wave=1` 或 `S3_PRE_TURN -> S4_TURN_CONFIRM`）作为独立 `REGIME_FN / REGIME_GATE_FN` 拼入 `L2_20a2l_10s` 或其它均线/K 线策略做第 2 阶对比；暂未运行回测，也未挂载预备役。
