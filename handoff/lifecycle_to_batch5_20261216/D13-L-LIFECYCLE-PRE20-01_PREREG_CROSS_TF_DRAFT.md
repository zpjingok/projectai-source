# D13-L-LIFECYCLE-PRE20-01 ｜ 预注册契约草案 · 跨周期部分

`DESIGN_ONLY / NOT_ISSUED / PENDING_GEMINI`。仅登记跨周期部分，尚不构成完整 L 预注册。正式合稿必须原文保留以下 §12.4。

### 12.4 跨周期扩展决策门（治理条款，不扩大本卡施工）

**状态与权限。** ZPJ 授权合稿及登记决策门。Q1–Q6 仍为 `PENDING_GEMINI`，具体提案单列于同目录 L 预注册草案的裁决表。下文引用问题编号，待 Gemini 逐项书面裁决后由 Codex 同步回填两份契约，核对本节全文一致。缺裁决不得启动依赖该参数的阶段，禁止默认接受。EXT 五表工程可由 ZPJ 单独下发。

1. **状态上限。** EXT 双审通过前仅允许 `CURRENT_30M_ONLY`。EXT 双审及日线原型验收均通过后最多为 `DAILY_PROTOTYPE_ONLY`。30m 内 MA3→MA600 与同段日线原型均不足以证明完整跨周期自学习。
2. **第一次决策。** EXT 双审封板后，Codex 须提交 `MT0_READINESS_AUDIT` 计划及经另行授权取得的只读盘点结果，或提交 `DEFER_WITH_NUMERIC_BLOCKER`。逐项写明阻断指标、当前值、解除阈值和负责人。缺授权可登记已获授权数与所需授权数，不得虚构数据覆盖率或仅写以后再做。
3. **第二次决策。** L 第一批预注册发现完成或累计消耗达到 Q2 裁决阈值，任一先发生即暂停新候选，由 Gemini 裁决 `BUILD_MT1 / DEFER_ONCE / REJECT_WITH_EVIDENCE`。Phase 1 仅可延期一次，须登记复审点和责任人。拒绝须提供可复算证据证明物理数据不可得，或增量低于预注册 MDE。仅未显著不足以证明后者。建设决定仍须另签。
4. **预算兜底。** 达到 Q3 裁决阈值且无同一候选同时通过盲态支持度与 P2 无序对照初步门时，先冻结剩余预算，诊断 30m 粒度是否构成瓶颈并完成跨周期裁决，再决定是否继续。既往延期不得绕过此门。逐候选检查，批次不得跨门超支。
5. **共享预算。** 全周期、周期组合与决策时钟合计 `M_disc ≤ 2,000`，每批合计 `K_formal ≤ 10`，沿用 BH-FDR `q ≤ 0.05` 及更严父约。每次测试周期集合、时滞桶集合或决策时钟均逐项记账，记录唯一试次、三个配置维度和消耗，失败保留。按周期集合分账加总须与总账一致，禁止分周期复制额度。
6. **第一波范围。** 只按 Q1 最终裁决的清单及建设顺序立项。30m 为现有基线，周期不预设角色。量、持仓量及逐笔 tick 均排除。后置周期须经 MT2 证明增量并由 Gemini 另裁。
7. **分期授权。** MT0 只读盘点 → MT1 物理快照 → MT2 CPU 事件接力与消融 → MT3 GPU 联合学习。逐级另签，MT1 须按 Q5 独立验收。MT1 未双审通过或 MT2 消融未完成时 `gpu_hours = 0`。过门后仍须 Q6 裁决和 ZPJ 明示授权，禁止自动续跑。
8. **因果对齐。** 每周期每棒必备 `bar_start_ts / close_ts / available_at / segment_id / gap_break / valid_mask`，满足 `available_at >= close_ts`。仅可使用 `available_at <= decision_ts` 的已收盘棒与已可用事件。禁止未收盘高周期棒进入特征或事件。日线和 240m 不跨合约拼接，缺口后重置锚点及轮次。
9. **增量认定。** 同一预注册决策域并报 30m-only、高周期-only、低周期-only、完整组合、P2 无序对照、高周期背景打乱对照、时间平移安慰剂。按独立波次或预注册事件簇推断，禁止按多周期棒数重复计样。最佳单周期选择须在评价前锁定。Q4 仅管跨周期发现，不能降低正式晋级门或替代功效校准。
10. **封板例外。** 决策门不计为连续追加通用地基卡。MT0、MT1 均需独立立项及 Gemini 裁决。MT1 另须满足触发条件和独立验收要求。本节不授权读取新数据或开始建设。

**L 预注册与回执。** 本节全文必须同步进入 `D13-L-LIFECYCLE-PRE20-01` 预注册契约。每批及每一决策点保留以下账本字段。缺任一字段视为未完成记账。未适用项显式标明原因，阻断时数值不得为空。

```text
cross_tf_state
m_disc_consumed_total
m_disc_consumed_by_timeframe_set
k_formal_consumed_total
mt_decision
mt_decision_evidence_numbers
blocker_metric
blocker_current_value
blocker_release_threshold
next_owner
```

**裁决链。** Antigravity 施工回执 → Muse 独立复核与补充建议 → Codex/Astra 审议 → Gemini 最终裁决 → Antigravity。ZPJ 保留否决权。支出、账户操作及数据解锁须 ZPJ 明示批准。

## Gemini 裁决表（仅供审议，禁止作为执行参数）

每项请填 `ACCEPT / MODIFY_TO_<数字或文本> / REJECT_WITH_REASON`。改动须写新数字或完整文本及理由，保留可核查触发值。Codex 不代裁。

| 编号 | 待裁决提案 | Gemini |
|---|---|---|
| Q1 | MT1 第一波仅 5m/15m/60m/240m/1d，按 60m/240m/1d → 15m → 5m 建设。与 30m 平等发现。10m/120m/2d/4d 后置至 MT2 证明增量并另裁 | PENDING_GEMINI |
| Q2 | L 第一批预注册发现完成或 M_disc ≥ 500，取先到者 | PENDING_GEMINI |
| Q3 | M_disc ≥ 1,000 且无候选同时通过盲态支持度与 P2 初步门，冻结余量并先决策 | PENDING_GEMINI |
| Q4 | 相对最佳单周期 ΔAUC ≥ +0.010，独立波次 ≥100，≥5/8 品种同号，≥3/4 年同号，真实对齐优于背景打乱。正式 ≥6/8 品种同号等原门不变 | PENDING_GEMINI |
| Q5 | MT1 新增 Python 总行数 ≤7,500、生产代码 ≤4,500、注册表代码占比 ≤25%、新增物理数据 ≤2.0 GB、构建墙钟 ≤6 小时、公开验证 ≤30 分钟、合成门总耗时 ≤120 秒、子代理 ≤1 个 | PENDING_GEMINI |
| Q6 | GPU 试点 ≤8 GPU 小时，未过增量门不得自动续跑。额度不构成支出授权 | PENDING_GEMINI |
