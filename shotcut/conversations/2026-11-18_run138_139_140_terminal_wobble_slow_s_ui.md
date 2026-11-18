# Run 138 ~ Run 141 协作记录：`H-31` 趋势末端快线退窗失稳（`Char1_v2`）与慢线 S 二次接回及研究台/Telegram 只读诊断落地（2026-11-18）

## 1. 锁定的核心结论与样本台账
- **假说入库**：`H-31` 已登记至 [`hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-%E6%A8%A1%E5%9E%8B%E5%A4%8D%E7%9B%98/hypotheses.json)（11 样本：`STR-V2-0014/S-0027, S-0029, S-0448, S-0490, S-0501, S-0502, S-0503, S-0504, S-0529, S-0530, S-0531`），`sample_intake.py --sync` 完成同步。
- **物理机制（`Char1_v2`）**：
  - `Char1_v1`：SMA 退窗缓冲 $B_f(t)=\text{side}\cdot(C_t - C_{t-f})/\text{ATR}$ 经长龄（$\text{age}\ge f$）和大开口（$g_{\text{peak}}\ge 1.20\text{ ATR}$）并深缩口（留存 $\le 0.65$）后坍缩至 $\le 0.05\text{ ATR}$，导致单根 K 线即可翻转快线斜率；11 样本在 `[e-2..e]` 命中 **`10/11 (90.9%, 5.53x)`**（`S-0490` 发生在 `MA20/35`）。
  - **Run 141 补丁 `PatchA_QueueAndPinch` (`Char1_v2`)**：针对 `KQ.i@SHFE.br 10m 2026-11-03 10:50`（`B_5=+0.174 ATR` 未破 `0.05` 但前 3 根待退窗队列耗尽 $Q_f^{\text{pre}}\le 0.15\text{ ATR}$ 且当根夹角速度缩口 $v_f\le 0.45\cdot v_s$、留存 $\le 0.55$、`age >= f`、`g_peak >= peak_thr`），并入 `Char1_v2 = c1_v1 or queue_pinch`。
- **昨日修改边界核实**：`StepBE` 与 `Run48_D6_ContFail` 已在 `P-G10m_StepBE_W25 / F-SB1 / S-B1_StepBE / ZP-5m10m / Run48_D6 / NR-P1 / NR-P3` 影子运行；`P-G120 / P-G120_Tiered / Cap7主组合` 保留 `Wait3R`，按 ZPJ 决定不新增离场影子账本。

## 2. 回测结果（Run 138 ~ Run 141 · `CUTOFF = 2026-11-17 08:00:00`）
1. **Run 139（`10m P-G10m_StepBE_W25` vs `120m P-G120`）**：
   - `STR-V2-0014/S-0531` (`DCE.p 10m`) `14:00 (8862)` 触发 `Char1`，`R1_SlowS` 与 `R2_BufferResetBreak` 于 `14:50 (8830)` 精确二次接回。
   - `P-G10m_StepBE_W25`：`E1_SkipChar1 + R1_SlowSReentry` 将等 15%DD 从 `+125.82%` 提至 **`+136.88%/y`（DD `13.0%`, PF `1.57`, 前向 `+17.57R`）**；`E1 + R2_BufferReset` 提至 **`+151.05%/y`（DD `11.9%`, PF `1.60`）**。
2. **Run 140（方向 1 超短双主力 + 方向 2 `120m -> 30m/15m` 下钻 + 方向 3 只读 UI/TG）**：
   - **`NR-P1_B3B_LC6`**（`3m/5m/10m LowCost6`）：**`NR_X1d_Band15_30R` 全线破顶**——`1,533` 笔 **`D-57 +164.93%/y (+0.307R/笔) / 2t +159.11%/y (+454.4R) / DD 21.9% / 等15%DD +113.13%/y (vs +107.01%) / PF 1.49 / 胜率 40.4% / 前向 +50.50R`**；`E1+R1` 压 DD 至 `19.0%`（等 15%DD `+107.89%/y`）但前向降至 `+24.63R`，故 `NR` 只推荐 `X1d` 不拦入口。
   - **`ZP-5m10m_LC6`**（`5m+10m LowCost6`）：**`ZP_E1_Skip510`** 将 `Max DD` 从 `26.4%` 砍至 **`17.0%`**、`PF` `1.32->1.36`、**`等15%DD` `+56.73% -> +60.11%/y`**、**前向 `+22.31R -> +31.28R`（`SkipChar1` `+34.74R`）**；`R1/R2` 强行重接拉低 `等15%DD` 至 `+27.7%/+24.5%/y`。
   - **`120m -> 30m/15m` 下钻**：`Sub30m_Gear_StepBE (+83.7R, +0.229R/笔)` / `Sub30m_SubV_Wait3R (+75.1R, +0.281R/笔)` / `Sub15m_Gear_Wait3R (+34.1R, +0.156R/笔)` 独立均正期望，但合回 `P-G120 (K=1)` 后均弱于不拦截原版 `PG120_Base_TieredW25`（`+95.65%/y, 等15%DD +51.74%`），保持 `P-G120` 原版不动。`KQ.i@CZCE.OI` 在 `11-10 22:00` 后单边拉升至 `9985` 并翻转 `120m MA20 > MA35`，因果门控全程拒绝接飞刀。
3. **Run 141（`Char1_v2` 末端队列耗尽补丁 + `P-G10m` 消融 · [`report.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-18_141_%E6%9C%AB%E7%AB%AF%E5%BE%85%E9%80%80%E7%AA%97%E9%98%9F%E5%88%97%E8%80%97%E5%B0%BD%E4%B8%8E%E5%BD%93%E6%A0%B9%E7%BC%A9%E5%8F%A3%E5%81%87%E6%8B%90%E5%A4%B4Char1v2%E8%A1%A5%E4%B8%81%E5%8F%8AP-G10m%E6%B6%88%E8%9E%8D_antigravity_explore/report.md) · SHA `f6ba26573c4f`）**：
   - **案例核验**：`KQ.i@SHFE.br 10m 2026-11-03 10:50 (idx=8029)` 由 `v1=False` 转为 `PatchA=True`（`Q_pre=-0.24ATR`, `rr=0.453`, `vf/vs=0.316`, `sweet_m20=3.978ATR`），`STR-V2-0014` 保住 `10/11`；30 点截断差 `0` / 多空对称差 `0`。
   - **边际拦截拆解与反例否决**：相对 `Char1_v1`，`PatchA` 在 `A2 (P-G10m_StepBE_W25)` 多拦 **`98` 笔（`D-57 -19.0R / -0.1937R`, `2t -20.3R`, 胜率 `30.6%`）**、在 `Raw` 多拦 **`201` 笔（`D-57 -37.1R / -0.1846R`, `2t -39.9R`, 胜率 `24.9%`）**；**`PatchB`（硬截过度伸展 `OverExt>=2.5 ATR`）** 多拦 `321` 笔却切走 **`+114.2R (+0.3559R/笔)` 趋势赢单（胜率 `38.0%`）**，全账户跌至 `+98.64%/y, DD 21.8%`，明确否决。
   - **账户全维度对比（`P-G10m_StepBE_W25`）**：**`A2_patch_a_Plus_R2`**（`842 (238)` 笔）在 **年化（`+123.35%/y` vs `+122.83%`）、扣 2t（`+119.11%/y / +345.9R` vs `+117.67% / +341.8R`）、最大回撤（`12.9%` vs `14.6%`）、等 15%DD（`+143.33%/y` vs `+125.82%`）、PF（`1.64` vs `1.50`）与前向（`+16.59R` vs `+15.15R`）** 上全指标反超基准；`A2_patch_a_Plus_R1` 亦全线优于基准（`+123.85%/y, DD 13.7%, 等15%DD +135.32%/y, PF 1.62, 前向 +18.72R`）。

## 3. 本轮代码落地与回归验收
- **修改文件（未改动实盘 `config.json` / `positions.json` 与 18 席影子交易规则，不提交 git）**：
  - [`live_monitor/run_strategy_adapter.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/run_strategy_adapter.py) (`_pair_char1_at`, `_compute_micro_pouch_fingerprint`：Run 140 上线 + Run 141 升级 `Char1_v2 / PatchA_QueueAndPinch`，输出 `q_pre_5_atr`、`vf_over_vs_5_10`)
  - [`research-ui/model_review_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review_engine.py) (`PairEngine.gates`)
  - [`research-ui/model_review.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/model_review.py) (队列/桶统计/旧卡按需因果补算含 `q_pre_5_atr`、`vf_over_vs_5_10`/自动关联 `H-31`)
  - [`research-ui/static/model-review.js`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/static/model-review.js) (`⚠️末端摇摆`、`🔄慢线S脊梁完整` 横幅/指纹/队列与统计表行)
  - [`live_monitor/telegram_notifier.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/live_monitor/telegram_notifier.py) (`format_position_caption` 末端只读提示)
  - [`RUN_REGISTRY.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/RUN_REGISTRY.md)、[`FINDINGS.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/FINDINGS.md) (`F-74`、`F-75`)、[`STRATEGY_ROSTER.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/knowledge/STRATEGY_ROSTER.md)、[`NOW.md`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/NOW.md)、[`hypotheses.json`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/strategy-research-v2/MR-%E6%A8%A1%E5%9E%8B%E5%A4%8D%E7%9B%98/hypotheses.json)
- **Run 141 终版验收通过**：
  - `research-ui/tests` Python：`558 tests OK (skipped=11)`；`research-ui/tests/*.cjs`：`30/30` 通过；`live_monitor/test_*.py`：`12/12 OK`。
  - **UI 卡片实测**：`ModelReview.card("live_KQ_i_SHFE_br_10m_1793703000_short")` → `char1=True, slow_s=False, q_pre=-0.229, vf_vs=0.316, hyps=['H-31']`；`ModelReview.card("live_KQ_i_CZCE_OI_120m_1794340800_short")` → `char1=True, slow_s=False, q_pre=-0.877, vf_vs=0.231, hyps=['H-06', 'H-31']`。（注：历史已冻结事件若未重跑实盘扫描，`list_cards()` 队列旧行读自历史 `signals_index.json` 仍为 `False`，点开卡片即按因果补算显示新标签；后续新触发事件将直接写入索引。）
- **下一步**：研究台 UI 浏览器刷新/重启 8780 可见新标签（按 `research-ui/CLAUDE.md` 不自行重启用户服务）；`P-G10m_StepBE_W25 + PatchA_QueueAndPinch + R2_BufferReset` 维持预备役对照，待 ZPJ 授权切换实盘或影子席位。
