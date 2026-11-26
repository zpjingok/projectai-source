# 2026-11-25 `MA35 圆弧 → MA20×MA35 → 首次回踩夹角 → MA3×MA5`（`ma2035_wedge_pullback` v1 + `Run 215`）

## 1. 决定与边界
- **未改动**：`Run 196 V2`（`ab137549843c`）、`ma_primitives/arc.py`（`1f2417721a06`）、`live_monitor/` 实盘/26席影子/预备役均零改动；`Val_Pre2025` 与 `MT4` 闭卷零触碰（`Val_Look=0, MT4_Look=0`）。
- **裁定**：`Run 215` 在 `Design_2025_2026 ONLY` 全口径判定 `D77_CONDITIONAL_SUSPEND`（不直接挂预备役）。**ZPJ 2026-11-25 最终拍板定位**：本策略作为**入场子策略 / 入场状态机积木**暂存 [`quant_lib/entries/ma2035_wedge_pullback/`](../../quant_lib/entries/ma2035_wedge_pullback/) 库内，不单独全市场裸跑。

## 2. 14 样本全库体检（`STR-V2-0012/S-0664..S-0744`）
- **现有库覆盖**：`Run 196 V2` 仅覆盖 `3/14`（`S-0665, S-0666, S-0686`），漏 `11/14 (78.6%)`；`14` 例入场后 24 棒真走势 `MFE` 全部为正（`+1.73R ~ +17.05R`）。
- **4 类客观分型**：
  1. `11` 例原生 `(20, 35)` 首入夹角（`S-0664, 0665, 0666, 0667, 0669, 0673, 0715, 0735, 0741, 0742, 0744`）：交叉前 `MA35` 命中圆弧，回踩期间 `MA3/MA5` 严守 `MA35` 顺势侧且 `u20 > 0`，`MA3×MA5` 需过滤 `u3 <= 0` 的退窗假叉。
  2. `S-0731 (15m MA168/300)`：`8:1` 跨周期投影，在原生 `120m (20, 35)` 同一物理时刻（`2026-11-20 20:00`）命中。
  3. `S-0686 (10m MA10-20)`：快一档 `(10, 20)`，已被冻结 `V2 (10_20_35 T1)` 当根命中，零改代码归既有底座。
  4. `S-0736 (1d)`：交叉 42 根后缩口 `-40%` 二波样本，隔离给 `W3_PinchOrCross` 检验，未为之放宽主公式。

## 3. 落地文件与哈希
- 模块：`quant_lib/entries/ma2035_wedge_pullback/`（`__init__.py`, `v1.py` `sha12=620b82b54510`, `FORMULA.md`, `samples_pool.json`, `test_v1.py` `4/4 OK`）
- 配方：`quant_lib/strategies/ma2035_wedge_pullback_v1.py`（未接 `live_monitor/incubator/`）
- 回测：`quant_lib/backtests/2026-11-25_215_ma2035_wedge_pullback_ma3x5_ag_explore/`（`run215_ma2035_wedge_pullback_explore.py`, `results.json`, `report.md`, `samples_manifest.json`）
- 台账更新：`quant_lib/INDEX.md`, `e08_backtest/runs/RUN_REGISTRY.md`, `knowledge/FINDINGS.md` (`F-159`), `knowledge/STRATEGY_ROSTER.md`, `NOW.md`

## 4. `Run 215` 关键数字（`Design_2025_2026 ONLY`, `U_Gate2>=8t`, `235.51s`, `report_num_verify=True`）
- **5 变体 `Focus_5m_120m StepBE` / `Wait3R`**：
  - `W1_StrictExpand`: `2712t +50.15R (ΔRS -0.0136, 8/20)` / `2612t +97.67R (ΔRS +0.0117, 12/20)`
  - `W2_DualForwardJaw`: `3697t +85.81R (H1 +58.55/H2 +27.26, ΔRS -0.0026, 12/20)` / `3537t +78.32R (H2 -9.47R, ΔRS -0.0038)`
  - `W3_PinchOrCross`: `5337t +123.74R (ΔRS -0.0136, 6/20)` / `5035t +113.42R (ΔRS -0.0170, 6/20)`
  - `W2_NoArcGate`: 去弧门控仅多 `3` 笔全亏 `-3.55R`（`+82.26R`）
  - `W2_AllowRepeat`: 允许同轮后续再进夹角，在 `All_9TF StepBE` 升至 **`4198t +233.61R (H1 +173.69 / H2 +59.92, ΔRS +0.0191)`**、`Macro StepBE +101.03R (ΔRS +0.1902, 19/20)`
- **强弱分化**：拖累在 `5m`（`W2 -90.58/-110.16R`）与 `SHFE.ni`（`-105.72/-110.16R`）；优势集中在 **`Macro_240m_2d StepBE (+84.31R, Eq15 +37.97%, PF 1.55, 16/20)`**、**`1d (+53.06R, 20/20)`**、**`60m Wait3R (+69.34R, 19/20)`**、**`3m diag (+152.43R / +173.07R, 20/20)`**；与 `V2` 重合仅 `4.1%`。

## 5. 下一步（ZPJ 2026-11-25 拍板双线）
1. **边投喂样本边研究攒库**：ZPJ 继续发新样本，按 `D-77` 边体检对照、边累计存入 [`quant_lib/entries/ma2035_wedge_pullback/samples_pool.json`](../../quant_lib/entries/ma2035_wedge_pullback/samples_pool.json)；
2. **搭配其他策略与新出场组装**：作为入场子状态机积木，挂载上层背景策略（如 `S-line` 或 `大河`）并更换适配的出场策略（`quant_lib/exits/`）进行配对实验。
