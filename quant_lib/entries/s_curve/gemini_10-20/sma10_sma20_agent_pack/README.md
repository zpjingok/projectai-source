# SMA10-SMA20 动态 S 形态量化识别交付包（供本地 Agent 执行）

## 目录清单

1. `formular.md` — 完整数学量化几何公式文档（含纯 SMA 群延迟定律、$3 \times 3$ 双图层蒙版分类学、零切分三大耦合算子 `C1 / C2 / C3 / Tri-Coupled`、跨尺度迁移因子 $\tau_{\text{scale}}$ 及基线分阶段方程）。
2. `策略大白话说明.md` — 盘面直观演变说明、两张透明蒙版配准排雷指南及命令行使用手册。
3. `对话归档记录.md` — 本次研发全流程推演、反路径依赖重构、19 样本分箱与 24.9 万根 K 线盲测结论归档。
4. `coupled_mask_registration.py` — **主力推荐脚本**：零阶段切分、100% 严格因果、100% 多空对称、支持 `--periods` 零调参跨档迁移的双蒙版正交耦合引擎。
5. `sma10_sma20_scurve_scanner.py` — **对照基线脚本**：经典时域分阶段（`L1` 拉开 + `L2` 收敛）状态机扫描器。
6. `run_agent_benchmark.py` — **本地 Agent 一键复验脚本**：直接喂入 `favorite-export-2026-11-29.zip` 或解压目录，自动复现 19/19 样本对账表、$3 \times 3$ 分箱与 249,127 根全量历史 K 线 MFE/MAE 对比报表。

## 本地 Agent 快速执行命令

```bash
# 1. 直接对原始样本压缩包跑一键全量复验并导出 CSV 对账单
python3 run_agent_benchmark.py --export-zip /path/to/favorite-export-2026-11-29.zip --out-dir ./benchmark_out

# 2. 用主力三正交耦合模式扫描任意单份 OHLC CSV 行情
python3 coupled_mask_registration.py --csv your_bars.csv --mode tri_coupled --out signals_10_20.csv

# 3. 零调参跨均线档位迁移扫描（例如迁移至 5-10-20 或 20-35-60）
python3 coupled_mask_registration.py --csv your_bars.csv --periods 3,3,5,10,20 --out signals_5_10.csv
python3 coupled_mask_registration.py --csv your_bars.csv --periods 5,10,20,35,60 --out signals_20_35.csv
```
