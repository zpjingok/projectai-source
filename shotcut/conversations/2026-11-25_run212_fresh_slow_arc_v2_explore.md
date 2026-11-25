# 会话记录：2026-11-25 撤下弃用 `F3` 预备役轨 + `Run 212`（`fsa v2` `S3` 救回与逆慢线禁止消融）

- **日期**：2026-11-25
- **Part 1：撤下并删除 `f3_e3` 预备役轨**
  - 按 ZPJ 对 [`f3_blocked_20_intraday_review.json`](../../strategy-research-v2/MR-%E6%A8%A1%E5%9E%8B%E5%A4%8D%E7%9B%98/research_queues/f3_blocked_20_intraday_review.json) 的 16 卡人工复盘指示，已彻底删除：`live_monitor/incubator/strategies/cand_scurve_v2_t1_5_10_20_f3_e3.py`、`quant_lib/strategies/scurve_v2_t1_5_10_20_f3_e3.py`、`live_monitor/state/incubator/cand_scurve_v2_t1_5_10_20_f3_e3.json`。
  - 清理 [`live_monitor/test_incubator_modular.py`](../../live_monitor/test_incubator_modular.py) 并验证全部通过：`unittest` `14/14 OK`、`core_v1` `17/17 OK`、`node research-ui/tests/test_incubator_signals.cjs` OK、`runner.py --once` 恢复为 **`active_strategies=17, total_signals=30097`**。
  - 原 `cand_scurve_v2_t1_5_10_20`、`cand_scurve_v2_t1_5_10_20_e3`、实盘及 26 席正式影子未动。
- **Part 2：`fsa v2` 与 `Run 212`（`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`, `198.42s`）**
  - 模块：[`quant_lib/regimes/fresh_slow_arc_first_wave/v2.py`](../../quant_lib/regimes/fresh_slow_arc_first_wave/v2.py)（`sha12=02eff11711bc`），累计样本池 [`samples_pool.json`](../../quant_lib/regimes/fresh_slow_arc_first_wave/samples_pool.json)（`9` 正 / `7` 漏 / `10` 反）。
  - 报告与数据：[`quant_lib/backtests/2026-11-25_212_fresh_slow_arc_v2_s3_and_ban_ag_explore/report.md`](../../quant_lib/backtests/2026-11-25_212_fresh_slow_arc_v2_s3_and_ban_ag_explore/report.md)、`results.json`、`samples_manifest.json`（P0 `12` 截断 / `80` 镜像 `0` 差、`core_v1 17/17 OK`、`report_num_verify=True`）。
  - 核心实证数字：
    1. **16 卡逐笔校验**：`V2A_ArcOrS3`（`新鲜圆弧 ∪ 慢线同向 S3 中继`）救回 **`2/3` 大赢家（`+10.20R`：`DCE.lh 15m +7.66R`, `SHFE.ru 15m +2.54R`）** 并仍拦 **`8/10` 确认坏单（`+6.30R` 避损）**。
    2. **全市场 `5/10/20 Track1_B4`（`Design_2025_2026`）**：`V2A_ArcOrS3` 将 `Focus IndepTF StepBE` 从 `+375.53R` 推升至 **`+407.76R (+32.22R, H1 -24.39 / H2 -7.84, DD 34.50->27.28R, Top5% 95.5%)`**（`+E3` 从 `+391.92R -> +418.46R / DD 24.23R`、`All_9TF +379.40R -> +415.67R`），优于 `V1_F3_Ref`；但在 `SharedK1` 仍略低于 `Base`（`+268.96R -> +257.79R`，`+E3 +290.35R -> +271.80R`）。
    3. **`V2B_OppSlowBanOnly` 全盘证伪**：`5/10/20 T1 Focus` 误杀 `137t +54.76R`（`Top5% 85.9%`、`ShK1 +214.62R`）、`10/20/35 T2` 误杀 `75t +53.48R`，因均线滞后在 `S-0005 / S-0607 / S-0479 / S-0027` 反转底/顶窗口反亮禁止灯 `50%~81%` 棒。
    4. **局部微线索（`S2_Guard` = `V2C - V2B`）**：单独在 `5/10/20 T1 Focus` 多挡 `11` 笔净亏 **`-7.87R`**（`SharedK1 +214.62 -> +221.52R`），在 `10/20/35 T2` 多挡 `4` 笔净亏 **`-4.72R`**。
- **下一步**：① 若继续打磨“只在好背景入场”，重点改为**独立消融 `S2_Guard`（慢线冲刺完卡在 S2 未拐入 S3 禁入）**、彻底废弃“≥2 慢线反向就禁入”的滞后均线禁令；② 如暂不打磨，可直接保留现役 `cand_scurve_v2_t1_5_10_20` 与 `cand_scurve_v2_t1_5_10_20_e3` 观察前向。
