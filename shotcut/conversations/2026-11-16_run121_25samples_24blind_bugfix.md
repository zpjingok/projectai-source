# 2026-11-16 Session Log · antigravity（`25` 归档样本 + `24` 盲审反馈 + Run 121 消融）

- **状态**：已完成（`Val_Look_Count = 0`，不触碰 `Val_Pre2025`）。
- **核心结论**：
  1. **盲审 24 图（[intraday_l3_unseen6_eye_labels.json](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore/intraday_l3_unseen6_eye_labels.json)）**：“阳线空单 / `MA3/5` 下盖压制”的根因为 [run116_dynamic_strend_explore.py](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore/run116_dynamic_strend_explore.py#L256) `scan_pair_dynamic_swing` 的 `own_turn or fast35_ok` 漏查 K 线顺向实体与 `MA5`/`MA3` 位置。`5` 笔反色 K（`#01, #03, #10, #21, #23`）**`5/5` 全败**（`NC = -1.00R ~ -1.30R`），盲审拒掉 `4` `no` + `1` `adjust`。按隐藏组：`L3_Pass` `58.3%` 接受（`6 yes + 1 adjust / 12`）、`Reject_R1` `75%` 拒绝（`3 no / 4`）。
  2. **25 归档样本（`STR-V2-0012/S-0008..S-0053`，`24` 正 + `1` 负 `S-0026`，归并 `20` 物理事件）**：补 `>=12t` 后 `B0` 命中 `16/24` + `S-0026 (-1.05R)`。`6` 个未命中正样本卡 `no_U2`，其中 `5/6`（`S-0014, S-0016, S-0020, S-0031, S-0033`）落入 `(5,10)` 与 `(10,20)` 两档缝隙；Run 118 `R3` 硬阈值（`0.75/0.08`）曾误杀 `S-0053 (+2.61R)`、`S-0041 (+2.65R)`、`S-0042 (+3.52R)`。`StrictUnseen3` `{CZCE.OI, SHFE.sn, SHFE.sp}` 在 `37` 样本中占 `0` 个。
  3. **Run 121 消融（[report.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore/report.md)）**：跳过 `Val_Pre2025` `252,416` 步、随机截断 `0/8064` 差、`12` 原正样本全系 `10/12`、`24` 新正样本 `16 -> 20/24`：
     - **P1（`B1` 修反色 K 与 `MA3/5` 压制 Bug，零新参数）PASS 日内**：`DX` `Intraday_3m_30m` `All15 +0.0795R -> +0.0901R`（`+815.9R`, `R/100=+0.1517`, `z_RS_match=+1.34`），`TrueUnseen6 +0.0294R -> +0.0435R`（`+150.1R`, `R/100=+0.0672`）；`X0` `All15 +0.0528R -> +0.0580R`、`SmallTF TrueUnseen6` 全场仅 `B1` 为正（`+0.0037R`）。
     - **P2（`B2` 零参数外层河道）FAIL**：未救回样本且 `TrueUnseen6` 全线退化（`DX` 日内 `+0.0421R` / 大周期 `+0.0024R`，`X0` 日内 `+0.0041R` / 大周期 `+0.0098R`）。
     - **P3（`B3` 两档缝隙补丁）混合**：仅在 `DX` 救回 `4` 样本（`20/24`）并将日内 `TrueUnseen6` 推高至 `+0.0602R (+208.3R, R/100=+0.0874, z_m=+1.17)`，`X0` 下滑；全系 `z_RS_match <= +1.57 < 2.0`，`StrictUnseen3` 大周期 `60m~2d` 四层全负（`-0.1207R ~ -0.1536R`）。
- **指纹与文档同步**：
  - Run 121：`PLAN.md` (`bbf74f86f060`)、`run121_bugfix_zeroparam_ablation.py` (`ba78420da92b`)、`results_run121.json` (`8318bd878365`)、`report.md` (`a71126164ad1`)。
  - Run 116 / Run 118 关键脚本/结果 SHA256[:12] 未变（`c94cc808d8bf`, `f187ea525490`, `596e49028451`, `22af466c2eeb`）。
  - 已更新 [RUN_REGISTRY.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md) 第 121 行、[FINDINGS.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md) `F-55`、[NOW.md](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)（保留 Claude Run 120 `F-54` 记录），均为 LF（`crlf=0`）。
- **下一步**：
  1. S-trend：`B1` 修 Bug 保留，但整体 `z_RS_match <= +1.57 < 2.0` 且 `StrictUnseen3` 大周期全负，继续锁死 `Val_Pre2025`，禁止并入主干或实盘。
  2. D-61 主线：Claude **Run 120（`F-54`）**已批准 **Run 115**（`0d94ec7c81cd`），待 ZPJ 授权后以 `--unlock-val-token 0d94ec7c81cd` 一次性解锁 `Val_Pre2025` 并另建解锁版报告脚本结案。
