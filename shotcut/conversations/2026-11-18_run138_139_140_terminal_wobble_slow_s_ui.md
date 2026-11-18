# Run 138 ~ Run 140 协作记录：`H-31` 趋势末端快线退窗失稳（`Char1`）与慢线 S 二次接回及研究台/Telegram 只读诊断落地（2026-11-18）

## 1. 锁定的核心结论与样本台账
- **假说入库**：`H-31` 已登记至 [`hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-%E6%A8%A1%E5%9E%8B%E5%A4%8D%E7%9B%98/hypotheses.json)（11 样本：`STR-V2-0014/S-0027, S-0029, S-0448, S-0490, S-0501, S-0502, S-0503, S-0504, S-0529, S-0530, S-0531`），`sample_intake.py --sync` 完成同步。
- **物理机制（`Char1_WindowBufferWobble`）**：SMA 退窗缓冲 $B_f(t)=\text{side}\cdot(C_t - C_{t-f})/\text{ATR}$ 经长龄（$\text{age}\ge f$）和大开口（$g_{\text{peak}}\ge 1.20\text{ ATR}$）并深缩口（留存 $\le 0.65$）后坍缩至 $\le 0.05\text{ ATR}$，导致单根 K 线即可翻转快线斜率；11 样本在 `[e-2..e]` 命中 **`10/11 (90.9%, 5.53x)`**（`S-0490` 发生在 `MA20/35`）。
- **昨日修改边界核实**：`StepBE` 与 `Run48_D6_ContFail` 已在 `P-G10m_StepBE_W25 / F-SB1 / S-B1_StepBE / ZP-5m10m / Run48_D6 / NR-P1 / NR-P3` 影子运行；`P-G120 / P-G120_Tiered / Cap7主组合` 保留 `Wait3R`，按 ZPJ 决定不新增离场影子账本。

## 2. 回测结果（Run 138 ~ Run 140 · `CUTOFF = 2026-11-17 08:00:00`）
1. **Run 139（`10m P-G10m_StepBE_W25` vs `120m P-G120`）**：
   - `STR-V2-0014/S-0531` (`DCE.p 10m`) `14:00 (8862)` 触发 `Char1`，`R1_SlowS` 与 `R2_BufferResetBreak` 于 `14:50 (8830)` 精确二次接回。
   - `P-G10m_StepBE_W25`：`E1_SkipChar1 + R1_SlowSReentry` 将等 15%DD 从 `+125.82%` 提至 **`+136.88%/y`（DD `13.0%`, PF `1.57`, 前向 `+17.57R`）**；`E1 + R2_BufferReset` 提至 **`+151.05%/y`（DD `11.9%`, PF `1.60`）**。
2. **Run 140（方向 1 超短双主力 + 方向 2 `120m -> 30m/15m` 下钻 + 方向 3 只读 UI/TG）**：
   - **`NR-P1_B3B_LC6`**（`3m/5m/10m LowCost6`）：**`NR_X1d_Band15_30R` 全线破顶**——`1,533` 笔 **`D-57 +164.93%/y (+0.307R/笔) / 2t +159.11%/y (+454.4R) / DD 21.9% / 等15%DD +113.13%/y (vs +107.01%) / PF 1.49 / 胜率 40.4% / 前向 +50.50R`**；`E1+R1` 压 DD 至 `19.0%`（等 15%DD `+107.89%/y`）但前向降至 `+24.63R`，故 `NR` 只推荐 `X1d` 不拦入口。
   - **`ZP-5m10m_LC6`**（`5m+10m LowCost6`）：**`ZP_E1_Skip510`** 将 `Max DD` 从 `26.4%` 砍至 **`17.0%`**、`PF` `1.32->1.36`、**`等15%DD` `+56.73% -> +60.11%/y`**、**前向 `+22.31R -> +31.28R`（`SkipChar1` `+34.74R`）**；`R1/R2` 强行重接拉低 `等15%DD` 至 `+27.7%/+24.5%/y`。
   - **`120m -> 30m/15m` 下钻**：`Sub30m_Gear_StepBE (+83.7R, +0.229R/笔)` / `Sub30m_SubV_Wait3R (+75.1R, +0.281R/笔)` / `Sub15m_Gear_Wait3R (+34.1R, +0.156R/笔)` 独立均正期望，但合回 `P-G120 (K=1)` 后均弱于不拦截原版 `PG120_Base_TieredW25`（`+95.65%/y, 等15%DD +51.74%`），保持 `P-G120` 原版不动。`KQ.i@CZCE.OI` 在 `11-10 22:00` 后单边拉升至 `9985` 并翻转 `120m MA20 > MA35`，因果门控全程拒绝接飞刀。

## 3. 本轮代码落地与回归验收
- **修改文件（未改动实盘 `config.json` / `positions.json` 与影子交易规则，不提交 git）**：
  - [`live_monitor/run_strategy_adapter.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/run_strategy_adapter.py) (`_pair_char1_at`, `_compute_micro_pouch_fingerprint`)
  - [`research-ui/model_review_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review_engine.py) (`PairEngine.gates`)
  - [`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py) (队列/桶统计/旧卡按需因果补算/自动关联 `H-31`)
  - [`research-ui/static/model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js) (`⚠️末端摇摆`、`🔄慢线S脊梁完整` 横幅/指纹/队列与统计表行)
  - [`live_monitor/telegram_notifier.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/telegram_notifier.py) (`format_position_caption` 末端只读提示)
  - [`RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md)、[`FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md) (`F-74`)、[`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)、[`hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-%E6%A8%A1%E5%9E%8B%E5%A4%8D%E7%9B%98/hypotheses.json)
- **测试通过**：`research-ui/tests` Python (`558 tests OK, skipped=11`), `research-ui/tests/*.cjs` (`28/28`), `live_monitor/test_live_monitor.py` (`12/12 OK`)；已用 `OI 120m 2026-11-10 20:00` 实盘卡片验证 `is_terminal_char1_wobble=True` 与 `matched_hyps=['H-06','H-31']`。
- **下一步**：研究台 UI 浏览器刷新可见新标签（`model_review.py` 若需队列/卡片接口即时更新，按 `research-ui/CLAUDE.md` 由用户或指定时机重启 8780）；若需将 `NR_X1d_Band15_30R` 或 `P-G10m_E1_R2` 挂入新影子对照席位，需经 ZPJ 确认并同轮更新 [`STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md)。
