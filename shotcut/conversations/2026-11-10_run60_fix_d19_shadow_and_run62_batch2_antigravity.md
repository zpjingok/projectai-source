# 2026-11-10 Run 60 报告更正、D-19 影子离场账本落地与第 2 批入场假说（Run 62）

## 决定与执行
- **D-18 / Run 60 报告更正**：未触碰 `Run 60/run.py`（sha256 `4244abfe72d2`），在 `results.json` 与 `report.md` 中将全量 S3 合格信号池总数 `3108` 更正为实际 `2907`，注明 `Pure Unseen 7 (Ex-sn)` 7 个品种（`CZCE.SH、DCE.lh、GFEX.lc、INE.sc、SHFE.ao、SHFE.br、SHFE.ni`），并按 `D-18`（同等回撤比收益）将 `X-CH3`（`+313.70R`）与 `X-M20`（`+349.50R`）标为 `PASS`。
- **D-19 影子离场账本**：新增 `live_monitor/shadow_exit_ledger.py` 并接入 `live_monitor/monitor_daemon.py`，输出 `live_monitor/state/shadow_exit_ledgers.json` 与 `live_monitor/state/影子离场账本看板.md`。`live_monitor/config.json`（`a3fb45951b97`）与 `positions.json`（`X-0`）未动。`live_monitor/test_live_monitor.py` 10/10 通过。
- **Run 62（第 2 批：6 条入场假说，离场固定 `X-0`，截点 `2026-11-10T15:00:00+08:00`）**：
  - 路径：`e08_backtest/runs/2026-11-10_62_第二批6条入场拦截与扩招全历史消融检验_antigravity/`
  - 防偷看：锚定截断 490 次 0 不一致；反向变异 9/9 捕获；`verify_report_numbers_in_json` 通过。
  - 结果：
    - 拦截 4 条均未过 `D-17/D-18`：`E-H06`（拦 235 笔，`-21.76R`，`z=+0.82`，误杀 12 笔 >=3R 大单，`Unseen7` `-19.22R`）、`E-H08`（拦 95 笔，`-21.23R`，动态账户 `+253.05R`、`DD` `42.17R`、`Unseen7` `+6.81R`、`P3` `+12.86R`，但逐笔配对 `z=+1.22 < 2.0`）、`E-H11`（仅 24 笔，`z=+0.90`，全量 S3 37 笔反赚 `+4.73R`）、`E-H12`（仅 6 笔，`-4.05R`，`z=+1.99`，样本量 `<30`）。
    - 加单 2 条：`E-H05` 独立信号池过线（新增 235 笔，`+81.14R`，`z=+2.07`，`Unseen7` `+78.91R`），但合入单品种 `K=1` 账户被挤占稀释（进 162 笔 `+53.73R`，挤掉 57 笔 `+16.66R`，净增 `+37.08R`，`z=+1.09 < 2.0`）；`E-H03` 新增 67 笔 `+25.46R`（`z=+1.32 < 2.0`），账户净增 `+27.84R`（`z=+1.54 < 2.0`）。

## 下一步
- 交 Claude 复验 `Run 62`（编号 `Run 63`），复验后再开第 3 批（新策略与分仓组合层）。
