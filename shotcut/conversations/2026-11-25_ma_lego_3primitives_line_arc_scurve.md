# 2026-11-25 单均线 3 块解耦原子积木（`line.py` · `arc.py` · `single_ma_scurve.py`）与跨周期拼装落地（`D-59`）

## 1. 锁定决策
- 依据 ZPJ 拍板确认：将单根均线的 **直线**、**正反圆弧**、**S 弯** 拆成 3 个只吃单周期 $p$ 的独立原子脚本，默认均线池 **`(3, 5, 10, 20, 35, 50, 60, 120)`**（中慢线以 **`35`** 为主，同时函数原生兼容任意整数 $p \ge 3$，并加相邻层周期比 `[1.30, 3.60]` 防错位拼装护栏）。
- 严格 `D-59` 零盈亏认形阶段：**不跑回测、不动 `Run 196` 底座、不动 `live_monitor/` 与实盘/预备役**。

## 2. 落地文件清单
- 共享运动学与积木调度：[quant_lib/regimes/ma_primitives/__init__.py](../../quant_lib/regimes/ma_primitives/__init__.py)（`p0` 归零仿射镜像 + Wilder 因果 `ATR14` + $\tilde{v}_p = \sqrt{p}v_p$ + $h_p=\max(2,\lfloor 0.25p\rfloor)$ 尺度角速度 $\tilde{a}_p$ + `scan_ma_lego_combo`）
- 积木 1 · 直线巡航：[quant_lib/regimes/ma_primitives/line.py](../../quant_lib/regimes/ma_primitives/line.py)（`LINE_UP / LINE_DOWN / FLAT / TRANSITION` + `is_overfast`）
- 积木 2 · 正反圆弧与圆弧切直线：[quant_lib/regimes/ma_primitives/arc.py](../../quant_lib/regimes/ma_primitives/arc.py)（`ARC_UP / ARC_DOWN`、`rev_arc` 前中后段相位、`ARC_TO_LINE` `<= 1.50p` 窗口）
- 积木 3 · 任意周期 S 弯：[quant_lib/entries/s_curve/single_ma_scurve.py](../../quant_lib/entries/s_curve/single_ma_scurve.py)（统一抓取 `SHALLOW_S` 与 `DEEP_S`，破除 `f<=10` 上限，已在 [quant_lib/entries/s_curve/__init__.py](../../quant_lib/entries/s_curve/__init__.py) 导出）
- 拼装薄配方示例（`60圆弧转直线 + 35直线 + 20S弯`）：[quant_lib/strategies/ma_lego_arc60_line35_s20.py](../../quant_lib/strategies/ma_lego_arc60_line35_s20.py)
- 样本池与单测：[quant_lib/regimes/ma_primitives/samples_pool.json](../../quant_lib/regimes/ma_primitives/samples_pool.json)、[quant_lib/regimes/ma_primitives/test_ma_primitives_and_lego.py](../../quant_lib/regimes/ma_primitives/test_ma_primitives_and_lego.py)
- 索引同步：[quant_lib/INDEX.md](../../quant_lib/INDEX.md)、[NOW.md](../../NOW.md)

## 3. 验证结果
- `test_ma_primitives_and_lego.py` **`5/5` 通过**（AST 禁日历/纯 `stdlib+numpy`、`P'=50000-P` 仿射镜像及 `2.75x` 缩放 `0` 差、`6` 切点因果截断 `0` 差、`16/16` `STR-V2-0012` S 样本召回、`S-0732` 四重圆弧级联有序+`MA35/20/10` 命中 10 月做空 S 弯、`S-0728` `MA35/10/5` 命中 11-24 `14:30~40` 做多 S 弯、`12x` 跨度护栏抛 `ValueError`）。
- `e08_backtest/core_v1/tests` **`17/17` 通过**。

## 4. 下一步
- 等 ZPJ 指定：先把 `ma_lego_arc60_line35_s20` 或其他具体拼装组合（如 `MA35(圆弧/直线)+MA20(直线)+MA10(S)`、`MA20(单S)` 等）送入独立 `Design_2025_2026` 首轮全市场对比，还是继续用新样本校准积木识别边界。

## 5. `STR-V2-0012/S-0734` 校准与两处真实代码修复（`2026-11-25`）
- **样本实况**：`STR-V2-0012/S-0734`（`tianqin:KQ.i@DCE.p` `2d` 多，手画 `MA10 [1044..1062]` `19` 根=`1.90p` 先圆弧再直线、`MA5 [1049..1061]` `13` 根=`2.60p` 深 S）；`Run 196 V2` 跨 `5_10_20/10_20_35` 均漏报（主因外层 `MA20 v=+0.01` 仍在底部躺平）；积木 `MA10(arc_to_line) + MA5(DEEP_S)` 于 `2024-09-13 (j=1057, C=7925, SL=7682.0, rho_v=-0.397, ma_ret=22.1%)` 精准触发，后续 `MAE=-0.03R, MFE=+9.24R`（`10169`）。
- **直接修掉的两处边界 Bug**：
  1. [single_ma_scurve.py](../../quant_lib/entries/s_curve/single_ma_scurve.py)：同一 `i_max=1050` 因滑窗 `r_max` 后移 1 根变成 `i_min=1056` 导致 2 根后重复追单 `1059`，增加 `i_max == last_imax` 与 `|i_min - last_imin| <= val_tol` 去重；
  2. [arc.py](../../quant_lib/regimes/ma_primitives/arc.py)：`MA10` 转直线加速时 `l_rev=14` 仍看到弧底前负值导致 `bars_since_rev` 反复归零，增加 `in_post_line` 状态锁，仅出 `1` 次底部翻转弧 (`1048..1051`) 并严谨计龄 `12` 根 `arc_to_line_up` (`1053..1064`) 至 `1.50p` 窗满过期。
- **验证**：`test_ma_primitives_and_lego.py` **`6/6` 通过**，`D-77` 三库均已追记。
