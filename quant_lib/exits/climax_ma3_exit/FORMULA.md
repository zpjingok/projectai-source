# `climax_ma3_exit` 模块数学公式与路由说明 (`v1`, D-72 / D-75 / D-77)

## 1. 设计原则（状态-出场解耦）
本模块本身**不重新计算行情走势分类**，只消费 [`climax_orbit_fsm/v1.py`](../../regimes/climax_orbit_fsm/v1.py) 产出的因果状态流 `state` 与事件流 `climax_opp_bar_sig` / `climax_ma3_exit_sig`：
- 若持仓期间全程未进入 `R3_CLIMAX_DETACH`（始终处于 `R0/R1/R2_STEADY_ORBIT`），则完全等价于原基线 `StepBE_No48` / `Wait3R_No48`（逐笔 `0.0000R` 差）。
- 一旦持仓中途 `cur_i > j_entry` 进入 `R3_CLIMAX_DETACH`（高速推进 + 远离 `MA10`），即按所选策略在净盈利保护下执行快收或收紧止损，并立刻释放 `(sym, tf)` 的 `K=1` 槽位。

## 2. 四种策略变体公式
设方向映射坐标为 `p0` 平移后的 `(o0_m, h0_m, l0_m, c0_m)`，`entry_p = c0_m[j_entry]`，净利门槛 `in_net_profit := (c0_m[cur_i] - entry_p) > pure_2t_price`：
1. **`CX1_Climax_MA3Cross`**：`R3` 态下若 `in_net_profit` 且 `climax_ma3_exit_sig[cur_i]`（收盘反穿 `MA3`），以 `c0_m[cur_i]` 全部平仓（`climax_ma3_tp`）。
2. **`CX2_Climax_OppBarOrMA3`**：`R3` 态下若 `in_net_profit` 且满足 `climax_ma3_exit_sig[cur_i]` 或 `(climax_opp_bar_sig[cur_i] and dc_f[cur_i] >= 2.0)`，以 `c0_m[cur_i]` 全部平仓。
3. **`CX3_Climax_MA3Cross_NonSilky`**：仅当该波 `R3` 启动前尚未处于 `strict_silky_orbit`（`not climax_was_silky[cur_i]`）时执行 `CX1` 快平；已成型丝滑轨道中的冲高仍留给宽吊灯。
4. **`CX4_Climax_RatchetBar`**：`R3` 态且 `MFE >= 1.0R` 时若出现 `opp_bar_high` 或 `cross_ma3`，将止损上移至 `max(be_net, l0_m[cur_i] - 2*tick)`（仅在低于 `c0_m[cur_i]` 时生效）。

## 3. v2 早段暴冲门控变体（M1/M2/M3 · Run 225）
针对 [`Run 224`](../../backtests/2026-11-25_224_climax_orbit_exit_reentry_ag_explore/report.md) 暴露的“`10m/60m` 成熟主升段加速误判全平砍肥尾”问题，[`v2.py`](v2.py) 新增 **3 类严格因果入场初期门控**（`v1.py` 原型保持冻结零改）：
- **追踪变量**：`ever_orbit`（自 `j_entry` 起任意在途棒曾进入 `R2_STEADY_ORBIT` 则永久置 `True`）、`is_r3_onset`（在途连续 `R3` 段首棒，`k = cur_i - j_entry >= 1`）。
1. **M1 棒数早段窗（`k_onset <= 6`）**：仅当该波 `R3` 首棒落在 `1 <= k <= 6` 内才锁定整波段快平资格，离开 `R3` 即解除，后续 `k >= 7` 新 `R3` 段彻底 `0` 干预：
   - **`EC1_Early6_MA3Cross`**：早段 `R3` 内净利状态下收盘反穿 `MA3` 全部平仓（`early6_ma3_tp`）。
   - **`EC2_Early6_OppOrMA3`**：早段 `R3` 内净利状态下出现 `opp_bar_high`（反向 K 且 `dc_f >= 2.0`）或反穿 `MA3` 全部平仓。
2. **M2 零常数先轨状态门控（`D-68`）**：
   - **`EC3_PreOrbit_MA3Cross`**：不用棒数常数 `6`，仅当 `(not ever_orbit) and (not climax_was_silky)` 时启动的 `R3` 才允许触发 `MA3` 快平（`preorbit_ma3_tp`）；一旦交易曾进入 `R2_STEADY_ORBIT`，后续所有 `R3` 全部交回原离场。
3. **M3 早段未触 `3R` 吊灯盲区门控**：
   - **`EC4_Early6_Pre3R_MA3Cross`**：在 `EC1` 基础上再加 `best_fav < 3.0 * r_denom`，一旦交易已推进至 `>= 3.0R` 并激活原策略 `3 ATR` 移动吊灯，不再用 `MA3` 100% 全平。
