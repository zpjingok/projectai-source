# 2026-11-25 会话记录：走势流畅度双层逐 K 状态机 (`quant_lib/regimes/flow_fluency`)

## 1. 核心决定与范围边界
- **起源**：ZPJ 明确要求将 `regimes/` 的「**逐 K 连续状态流**」专门独立扩研至 **一段走势的流畅度**，确定：
  1. **分层架构**：**K 线层流 + 均线轨迹丝滑度分层独立输出**（既能单独用 K 线去重度重叠/毛刺/单棒脉冲，也能单独用任意均线 `p >= 3` 看丝滑推进 vs 顿挫折角，还可按需拼装）。
  2. **推进节奏**：先在 `quant_lib/regimes/` 落盘纯因果状态机 + `samples_pool.json` + P0/样本单测核验状态流，**暂不跑全市场回测**，**零修改既有 `.py` 文件、零修改 `live_monitor/`**。

## 2. 落盘模块与固定哈希
| 文件 | 作用 | `sha256[:12]` |
|---|---|---|
| [`quant_lib/regimes/flow_fluency/kline_fluency.py`](../../quant_lib/regimes/flow_fluency/kline_fluency.py) | Layer A：纯 OHLC `W >= 4`（默认 `W=8`）K 线层流 4 态（`K0_CHOP_OVERLAP / K1_SPIKY_JUMP / K2_STEADY_FLOW / K3_LAMINAR_STREAM` + `laminar_break`） | `9e028e7b7741` |
| [`quant_lib/regimes/flow_fluency/ma_fluency.py`](../../quant_lib/regimes/flow_fluency/ma_fluency.py) | Layer B：任意 `p >= 3`（$L_p=\max(6,\text{round}(0.80 p))$）均线丝滑度 4 态（`M0_FLAT_TANGLE / M1_JERKY_KINK / M2_SMOOTH_CURVE / M3_SILKY_TREND` + `silky_break`） | `19c5f3ccd9b7` |
| [`quant_lib/regimes/flow_fluency/v1.py`](../../quant_lib/regimes/flow_fluency/v1.py) | 上下文无损挂载（`ensure_fluency_caches` / `precompute_fluency_context`）、综合单棒评估与 `make_fluency_regime_gate` / `REGIME_FN` | `47437ea3b554` |
| [`quant_lib/regimes/flow_fluency/__init__.py`](../../quant_lib/regimes/flow_fluency/__init__.py) | 统一公开导出接口 | `f4f273a70ff4` |
| [`quant_lib/regimes/flow_fluency/FORMULA.md`](../../quant_lib/regimes/flow_fluency/FORMULA.md) | 候选数学刻画对比（K1~K3 / M1~M3）、精确公式与失效边界 | — |
| [`quant_lib/regimes/flow_fluency/samples_pool.json`](../../quant_lib/regimes/flow_fluency/samples_pool.json) | 累积样本池（7 正 + 5 反，含 `S-0744 / S-0604 / STR-V2-0013`） | — |
| [`quant_lib/regimes/flow_fluency/test_v1.py`](../../quant_lib/regimes/flow_fluency/test_v1.py) | AST + `K=50000/1e9` 镜像 + `3.7x` 缩放 + `10` 截断 + 合成反例 + 真实样本单测 | — |

## 3. 验证实测关键数字
- **测试全绿**：`flow_fluency/test_v1.py` **`7/7 OK`**（`4.248s`）+ `single_ma_s_fsm/test_v1.py` **`7/7 OK`**（`16.792s`）+ `e08_backtest/core_v1/tests` **`17/17 OK`**（`41.919s`）。
- **浮点容差实证修复**：首次 `3.7x` 缩放测试在 `KQ.i@SHFE.ru 5m` 第 `870` 根暴露 `133/350 = 0.3800000000000000` 与 `0.3800000000000045` 的 IEEE-754 刻度碰撞；在 `kline_fluency.py` 阈值比较加入 `eps_tol = 1e-11` 后，所有离散状态与事件实现全量 `0` 差。
- **典型样本行为（`STR-V2-0012/S-0744` · `KQ.i@CZCE.OI 3m`）**：
  - 1 段下跌 `9742..9748`：`MA10` 连续 `M3_SILKY_TREND(-1)` + `K3_LAMINAR_STREAM`；
  - 回调蓄势 `9750..9756`：`MA10` 回落减速，但 `MA20` 全程维持不断裂的 `M3_SILKY_TREND(-1)` 托底载体；
  - 3 段恢复 `9758..9764`：`MA10` 再次切换回 `M3_SILKY_TREND(-1)`；
  - 末段陷阱 `9766..9769`：K 线层跌落 `K0_CHOP_OVERLAP`、`MA10` 跌入 `M1_JERKY_KINK`，双层门控均拒绝继续按顺势流畅放行。
- **跨尺度一致性**：`OI 3m`（`MA5..MA60` `M3` 占比 `20.8%..33.7%`）与 `JM 1d`（`25.7%..33.6%`）落在同质稳态区间；全过程中**未触碰** `v1_relay_scorer.py`、`single_ma_scurve.py` 或 5 个历史错位文件（遵 ZPJ“先不动”指令）。

## 4. 下一步可选动作
1. 按需要挑选典型合约区间出 `review_pages/` 可视化卡对照人眼复核 `K0..K3` 与 `M0..M3` 分段边界；
2. 将 `flow_fluency` 作为独立 `REGIME_FN / gate` 挂载到 `V3`（`C8`）或 `ma2035_wedge_pullback` 做解耦因子 X 光与消融回测（或将 `laminar_break` / `silky_break` 接到离场端检验止盈/减仓增量）。
