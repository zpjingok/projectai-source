# 策略回测主干索引 (`MAINLINE_INDEX.md`)

## 唯一现役主干目录与前向检验冻结信息（2026-11-09 冻结）
- **主干路径**：[`e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py)（修复 `post_peak_adv` 与大周期闭合 K 线对齐后 SHA256: `79a4c708786d36f0c51f1bd00f3b9cd2539cf867502c2dae8d9b8f449367247a`）
- **原版历史哈希记录**：`run_v48_frozen.py`（磁盘已移除，git 历史 SHA256: `dbd4b5b0d8443481ea516811275285b063078c76d292f10e71a12b37950d7104`）
- **公共回测核心（`core_v1.0.0`，2026-11-10 冻结只读）**：[`e08_backtest/core_v1/`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/__init__.py)（冻结清单见 [`FROZEN.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/FROZEN.md) 与 [`FROZEN.sha256`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/core_v1/FROZEN.sha256)，核对命令 `cd e08_backtest/core_v1 && shasum -a 256 -c FROZEN.sha256`；对齐与三轮验收报告见 [`Run 58`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-09_58_core_v1与Run48逐笔对齐及17项测试验收_antigravity/report.md) 与 [`Run 59`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-10_59_core_v1_acceptance_claude/report.md)）
- **实盘监控配置冻结（`S3_K1_Stop14t_NoCRAll`）**：[`live_monitor/config.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/config.json)（SHA256: `a3fb45951b97a46b2a4f0924d73c0a131ae1fc9437432b5ab2f23f8d403e2b22`），已启用 `"exclude_counter_river": true` + `"small_min_stop_ticks": 14.0`，自 `"forward_freeze_date": "2026-11-09"` 起冻结规则；2026-11-09 之后产生的新信号计入严格样本外前向检验（攒满 100 笔平仓单后统一评估）。

---

## 1 / 3 / 6 个月后一键复验命令

当积累了 1 个月、3 个月或 6 个月的新行情数据后，只需运行以下单条命令，即可自动在全历史与最新 **6 个月 / 3 个月 / 1 个月** 窗口上对比 `B0`（现役基线）至 `S7`（止损跳数准入 + 剔除逆大河 + `+3R` 断档锁利 + 三层风险预算）8 阶正交消融方案：

```bash
./.venv/bin/python e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py --recheck
```

---

## 已整合进 `Run 48/run.py` 的核心功能清单（原 `Run 49 ~ Run 51` 可直接删除）

| 函数 / 常量名（位于 `Run 48/run.py` 尾部） | 原来源 | 核心作用 |
| :--- | :---: | :--- |
| [`compute_macro_river_state_v49`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py#L1643) | Run 49 | 跨休市清洗 `MA120/168/300` 并分类大均线河道顺逆势状态（`all_aligned_with_river` / `inside_river_tangle` / `counter_river_headwind`）及 `is_surge` |
| [`QUALITY_PRIO_V50`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py#L1622) | Run 50 | 同刻收盘跨周期质量优先级排序（`240->60 > 120->60 > 1d->60 > 120->30 > 60->15 > 120->10 > 60->10`） |
| [`simulate_exit_with_daily_mtm_v51`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py#L1683) | Run 48/51 | 与 `simulate_exit_v46` (`X2_stag48_unlim_runner`) 100% 逐笔等价的离场模拟 + 逐日盯市（`Daily MtM`）+ 可选 `+3.0R` 提档 `+1.2R` 锁利（`lock3r_mode`） |
| [`filter_risk_budget_portfolio_v51`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py#L1860) | Run 49/50/51 | 小周期止损厚度准入（`stop_ticks >= 14`）+ 逆大河过滤（`skip_counter_river="none"|"surge"|"all"`）+ 三层风险预算（单品种 $\le 1R$ / 同板块 $\le 2R$ / 全账户 $\le 5R$） |
| [`compute_comprehensive_metrics_v51`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py#L1927) | Run 51 | 日度盯市最大回撤（`MtM_DD`）、日度 `Sharpe`、等回撤净收益（`EqDD_Net2t`）与按 `(品种, 周)` 聚类的稳健标准误（`Cluster-SE`） |
| [`run_forward_recheck_1_3_6m`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-08_48_全品种复验修复与48根时钟离场解剖及趋势衰减替代研究_antigravity/run.py#L1999) | Run 49~51 | `--recheck` 一键输出 `B0 ~ S7` 八阶方案在全历史与最近 6M / 3M / 1M 的完整对比，保存至 `run48_consolidated_recheck.json` |
