# `dualspeed_rail_fast_exit_v1.py` 1 手全进全出双速离场数学公式说明

## 1. 物理现象与双速分流定义（100% 纯 `SMA + OHLC`，零拆仓）
设原点偏移方向投影价格 $c_i^{(s)} = s \cdot (C_i - C_0)$（多 $s=+1$，空 $s=-1$），初始风险分母 $R_0 = \max(\text{risk}, \text{tick})$，含费净保本位 $\text{BE}_{\text{net}} = c_{j_0}^{(s)} + \max(0.10 R_0, 2\cdot\text{tick})$。

在入场棒 $j_0$ 及持仓棒 $i > j_0$ 实时因果判定是否具备**多层细轨/顺大河/先后圆弧主升托举**（`ever_grand_runner` 一旦激活即锁定为慢轨模式）：
$$\text{is\_grand\_runner}(i) = \Big(\text{pro\_50\_60}(i) \land \text{orb}_{20,35}(i)\Big) \lor \text{pro\_macro}_{120,168,300}(i) \lor \text{SAC2\_F2}(i)$$

## 2. 五组同台对照方案（`DUALSPEED_EXIT_POLICIES`）
1. **`X0_StepBE_Base`**：逐比特委托 `ORX0_StepBE_Base`（`+1.4R -> -0.35R`，`+2.0R -> BE`，`>=3.0R -> 3.0 ATR` 吊灯）。
2. **`X1_ORX6_OrbitPuff`**：逐比特委托 `ORX6_OrbitHold_PuffV1_Baton`（`+2.0R -> BE`，`20-35` 轨道豁免死吊灯并挂呼吸囊接力）。
3. **`DS1_DualSpeed_RunnerHold_BurstHarvest`（均衡双速主方案）**：
   - **`ever_grand_runner = True`（如 `SHFE.sn 10m +14.95R`、`INE.sc 5m +10.00R`）**：保留 `ORX6` 起步呼吸空间（`+1.40R -> -0.35R`，`+2.00R -> BE_net`）；仅在未入 `20-35` 轨道的 $[1.80R, 3.00R)$ 盲区挂 `WQP(5,10)` 2-bar 棘轮（`X1d`）；一旦入轨或 $\ge 3.00R$ 全权交 `ORX6`（`MA20 - 0.25 ATR` 封顶 + 呼吸囊接力）吃满肥尾。
   - **`ever_grand_runner = False`（无细轨局部波，如 `S-0607`、`S-0784~0787`）**：`+0.70R` 减损至 `-0.35R`，`+1.00R` 推 `BE_net`；当处于净盈利且超伸（$\text{ext}_{20} = (H_{\text{peak}}-M_{20})/\text{ATR} \ge 2.0$ 或 $\text{best\_fav} \ge 1.50 R_0$）时，若跌破 `SMA5` 扣抵保速价（$c_i^{(s)} < c_{i-4}^{(s)}$）且伴随快缓慢冲失速（$u_3 \le 0.02\text{ATR} < u_5$、双棒缩幅滞涨或反向吞没），当根收盘落袋。
4. **`DS2_HighWR_BE080_NonDumpRatchet`（纯棘轮高胜率方案）**：慢轨同 `ORX6`；局部波 `+0.80R` 即锁 `BE_net`（`+0.55R -> -0.35R`），并在 $\text{ext}_{20}\ge 2.0 \lor \text{best\_fav}\ge 1.20 R_0$ 且触发 `brk_pk5 / WQP3` 时棘轮收紧至 $\min(L_i, L_{i-1}) - 1\text{t}$。
5. **`DS3_UltraWR_BE065_FastLock`（冲击 `70%+` 胜率前沿探针）**：全单 $\max(0.65 R_0, 3\text{t})$ 即锁 `BE_net`，检验激进一刀切早保本的胜率上限与肥尾折损代价。

---

## 3. `v2` 新增左侧追尾失速方案（[`dualspeed_rail_fast_exit_v2.py`](dualspeed_rail_fast_exit_v2.py) · 零改冻结 `v1`）
在逐比特委派保留 `v1` 三组基准（`X0_StepBE_Base` / `X1_ORX6_OrbitPuff` / `DS1`）的基础上，挂载 [`fast_ma_overtake_stall_v1`](../../regimes/fast_ma_overtake_stall_fsm/FORMULA.md) 的 `FMS_F2`（`MA5` 追尾刹车中的 `MA3` + `MA10` 相对近 5 棒峰值斜率掉速 $\ge 22\%$），定义硬大轨保护集合 $\text{ever\_hard\_rail} = (\text{pro\_50\_60} \land \text{orb}_{20,35}) \lor \text{pro\_macro}_{120,168,300}$，并新增四组配对方案：
1. **`FMS_H1_ShortWR_ActiveTP_085R`（短线高胜率主动落袋）**：全单 `best_fav >= 0.85 R_0` 且收盘净盈利 $\ge \max(0.35 R_0, c_{2t}+2\text{t})$ 时，一旦触发 `FMS_F2` 立即当根收盘平仓（`+0.70R -> -0.35R`, `+1.00R -> BE_net`）。实测可将 `EVO3` 胜率拉高 `+9~10pp` 至 `WR_1t 50.3% / WR_2t 47.4%`，但削去近半大肥尾（仅 `30m` 净利略胜 `DS1`）。
2. **`FMS_H2_Sub2R_ActiveTP_GrandSafe`（硬大轨保护 + `[0.85R, 2.00R)` 失速主动平）**：仅在 `~ever_hard_rail` 且浮盈滞留在 $[0.85 R_0, 2.00 R_0)$ 尚未冲破 `2.0R` 时，于净盈利区遇 `FMS_F2` 当根收盘平仓（救回 `S-0790` 至 `+0.44R` 且 `0.00R` 差保住 `sn 10m / sc 5m` 大跑手）。
3. **`FMS_H3_RatchetOnly_NoMarketDump`（纯 2 棒棘轮收紧 · 零市价平仓，推荐）**：与 `FMS_H2` 同触发域，但不市价平仓，改为将保护止损推至 $\max(\text{BE}_{\text{net}}, \min(L_t, L_{t-1})-1\text{t})$。在纯 S 弯 `EVO3` 上同单配对增效 `+6.81R`、`Top5%` 肥尾留存 `99.98%` 且 5 个周期同步正改善。
4. **`M3X5_Clean_Ctrl`（右侧滞后对照）**：收盘出现 $m_3(t) < m_5(t) \land c_s(t) < m_5(t)$ 平仓，验证其仅局部有效于 `30m`、在 `3m/5m/10m` 显著负向。
