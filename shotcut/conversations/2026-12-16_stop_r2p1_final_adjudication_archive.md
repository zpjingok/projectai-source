# 终审裁决归档：WO-R2-PARSIMONY-01 (`Stop-R2P1`) 独立交叉复验与路线 2/3 封板分流令

- **归档日期**：2026-12-16
- **独立审查与裁决员**：Gemini（洁净 `git archive HEAD` 算术级 + 代码级 + 密码学哈希级独立复验）
- **只读封板审计终点（严禁改动或重跑）**：
  - 分支：`codex/wo-r2-parsimony-zero-gpu` @ `d8fce05b8b39a160a5db698a2f64f29529d27d99`（Commit 1：`48ac54c243e4416d79bea121abf9c8d81f0f8db4`）
  - 上游只读冻结终点：`codex/wo-inc01-zero-gpu` @ `558d1b445abc94ebd60358c22526818a8f0d9732`；归档基线 `ffd39f9b78e140a879545435e1165a8270309ca9`
  - **新只读账本基线前缀**：`runs/evolution_ledger.jsonl` 前 `317` 行（`trial 1..408`，SHA256 `ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563`）正式升格为后续任何分支的只读前缀基线。
  - 新增 GPU 消耗：`0.0000h`；`torch_imported = false`；Batch 1 `M3` 权重 0 读取并维持永久退役。

---

## 1. 4 维度独立终审裁决结论

1. **工程隔离与算术可复算性**：**`PASS`**。
   - 上游 17 个冻结目录（`193/193` 只读跟踪文件 + `r3` `82/82` 常规文件与 `2` 符号链接）0 改动；洁净导出 `cloud_recompute_verify_r2p` 返回 `RC=0, FAIL=0`，4 类算术重算最大误差全部 **`0.0`**；`test_wo_r2_parsimony` 全部 `13/13` 正向契约与 5 类反篡改必败负例通过（`FAIL=0, errors=0, skipped=0`）。
2. **Stop-R2P1 法定协议门**：**`PIPELINE_INVALID`（维持原判，不予豁免）**。
   - `Compact46_minus_Rpure` 实测带符号中位 `+0.003649`、均值 `+0.004033`（`SD=0.014488, N=200`, $t=+3.94, p<10^{-4}$）属真实零假设正偏，代码审计定位两处根因：
     1. `parsimony_models_r2p.py:933–950` 不等长 `(symbol, cal_30d)` 块一维丝带拼接重切片致 `95.87%` 同品种相邻月接缝跨接同一源块（残留跨月正自相关 `r=+0.0665`）；
     2. `run_r2_parsimony.py:303–315` 中 `Rpure` 用动态 `c_Rpure=[0.003, 0.01, 0.01, 1.0]` 而 `Compact46` 固定 `C=0.1`、`Top10` 复用真实标签预筛列，在跨折池化 OOF 排序下引入二阶收缩偏差。
3. **路线 2 实质研究与目标分母裁决**：**`HOLD_PENDING_ATR60_AND_N3V3_FIX`（严禁进入蒸馏）**。
   - `R_pure_plus_tf` 去方向/去时段零损失（`0.5442 vs 0.5462`），永久替代 `R_full`；但其 95%+ 排序力来自单标量 `log(atr14/close)`（单因子 `0.5404`，层内 `0.5845 / +8.49pp`），在同 `(品种×年×周期)` 内近似等价于 `-log(ATR14)`，切至慢分母 `ATR60` 后 Top-30% 净推进归零（`-0.0014 ATR60`）。
   - 字面过门模型 `TrainOnly_Top5_Pure`（`ATR14` 目标 `0.5719`）前 2 特征每年锁定为 `-ATR14/ATR60` 与 `-log(ATR14/close)`，切至慢 `ATR60` 分母即塌陷至 `0.5284`（Top-30% 由 `+0.373 ATR14` 翻负至 `-0.025 ATR60`），`NoStall` 仅 `0.5139 < R_pure 0.5301`；`A1` 上 `K_phys` 与 `W1_block_d_fan` 虽在 `ATR14` 上为正，Top-30% `L1+L2` 早衰率反而恶化 `+1.99pp / +0.95pp`。
4. **路线 3 零 GPU 重设计草案裁决**：**`CONDITIONAL_PASS_FOR_STAGE0_DESIGN`（附 4 项必修订条款，暂不授权开跑 Stage 0 或任何 GPU）**。
   - 修订 1：`ATR14/ATR60` 须在分段连续因果序列预热后再截窗；奇通道改用慢尺度 `ATR60` 作主分母，零跳空/十字星改有界平滑映射（如 `log1p(abs_gap / (0.1*ATR60))` 与 `|body|/max(range, tick_floor)`）。
   - 修订 2：`±12%` 时间伸缩严禁直接插值比率特征通道，须在 `<= t` 因果累积对数价格路径上构造右端点严格锚定于 `t` 收盘的虚拟重采样 OHLC 再因果重算 8D 通道；`Causal Shift` 仅作用于慢波段层。
   - 修订 3：采用多变量**相干 `OHLC-IAAFT`**（先对收盘对数收益率生成 `IAAFT`，再按秩匹配携带单棒相对几何重建合法 OHLC），封堵单棒几何破绽作弊捷径。
   - 修订 4：Stage 2 必须新增**全棒无条件基准 `U`**（`ATR60` 非对称目标 + 自然波留出），不得仅在 `D1/W2` 已知策略触发池终审路线 3。

---

## 2. 挂起待签发的下一步顺序（0 GPU，严禁提前越权开跑）

1. **第 1 步（架构对齐收口）**：先完成 ZPJ × Codex × Gemini《ProjectAI 总体生命周期架构与第一科学问题》交叉会审，统一慢波动率标尺 `ATR60`、非对称推进/失守生存目标与双层正交架构（世界演化层 $\mathcal{W} \perp$ 账户行动层 $\mathcal{A}$）。
2. **第 2 步（待签发 `WO-R2-ATR60-02`）**：修复 `Control-N3_v3`（废除丝带重切片，改等长桶整块置换或独立大步长 `>=180` 天循环平移 + 折内对称选 `C`/重跑折内 `Top-K` + 折内分层与池化双口径）；在 `A2` 与 `A1` 上切换慢 `ATR60` 非对称推进 + `NoStall` 联合生存目标，并以双尺度波动率基线 `R_pure_2scale = [tf_oh, log(ATR60/close), log(ATR14/ATR60), native_sl_atr60]` 重验 10 块与稀疏筛选真实增量。
3. **第 3 步（待签发 `WO-R3V2-STAGE0`）**：按上述 4 项条款修订 `ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md` 为 Rev.2，在 0 GPU 纯 CPU 合成非线性波 + `<=2019` 极小子集上完成 Stage 0 玩具证伪（相干 `OHLC-IAAFT` `AUC >= 0.85`、右锚点时间伸缩零泄漏、镜像误差 `<= 1e-6`），过审前不审批任何 GPU。
- **全局锁定红线不变**：`OOT_2025`、`Vault_2026`、5 个迁移品种（`CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br`）与 `2025+` 手绘图卡继续严格物理封存。
