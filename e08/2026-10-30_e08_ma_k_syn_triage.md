# e08 MA-K-SYN 筛包纪要（策略研究员，2026-10-30）

假说源：`hypothesis_factory/entry/e08_ma-k-syn/pack.json`  
交卷：Claude策略调度（e08 / Opus xhigh，例外开）  
筛包结论：**PASS_WITH_NOTES**（推荐：先测 **core**；V1/V2/V3 作分层，不先并列三套主测）  
宇宙（规格侧，不进 brief）：`m14_intraday`  
离场冻：**trail_MA3×5**  
状态：`hypothesis_only_unverified` — **未证明边**；筛过 ≠ 有效。

站规依据：`CLAUDE.md` 评包三问 + Multi-MA sync 一等；章程主路径 MA&K；固定模板 judge 行。

---

## Verdict

**PASS_WITH_NOTES**

- **过**：主路径是入场 MA&K 落盘形式化（非 OR/开盘箱）；两层独立（扇形相位环境 + 情节绑定关键 K）；多均线同步拐头 `S_t` 作一等证据且明确禁消融；有可证伪 kill、对照臂、识别 QC 字段。
- **注**：包体偏重（core + V1/V2/V3 + chase 双臂 + 大量 `[draft:new]`）；`recognition_notes` 仅据记录文字预期映射，**尚未在行情上核对**。正式 OOS 前须先 recognition-first；主测锁 **core**，变体只分层报告。

研究员终裁权仍在本角色；本稿 = 明确推荐。

---

## 三问

### 1. 是否忠实表达 MA&K 观察？

**是（精神过；细节见 Notes）。**

- **原始观察（pack `raw_prior` / `source`）**：摘要吸收 MA 组 C、B10–B60、A、镜像 D/F（约 108 条成员）+ K 族 F1/F2/F3/F7 与 `pullback_end`（约 120 唯一 ID）；点开 8 条记录核对叙事。
- **现象**：倾斜（或 V3 平坦）均线骨干上，短扇宽 `M5−M20` **塌缩 → 止跌 → 回弹**，同时多条均线一起拐头；一根有影响力 K **收盘穿过**含塌缩的小平台/回调结构。入场 = 该「回弹 + 关键 K」事件，不是单均线排列或单破位。
- **形式化选择**：在三候选表征里选了 *signed fan-width phase cycle + multi-MA velocity sync*（拒单均线二阶差分作主变量、拒「阻尼路径碰锚均线」作唯一主变量——与摘要多组覆盖一致）。
- **ZPJ 一等观察**：`E6 multi-MA sync: S_t >= S_min`，且 `ablation_policy` 写明 **不对 multi-MA sync 作机械噪声消融**，改为按 `S_t` 分层——与站规一致。

### 2. 是否可证伪？

**是。**

- `kill_criteria`：IS 赢 / OOS 输 → 弃且不拧；相对 B_donchian、ma_env_only、k_trigger_only、B_first_order_stack 无增量 → 弃；识别命中率阈值；装饰闸（≥80% 与单层对照重合）；脆弱/集中/镜像失败/样本不足等。
- `comparison_protocol`：四基线定义清楚；`pre_registered_grid` 27 格（`kappa × k_expand × S_min`）声明先于触数冻结。
- `recognition_first`：PnL 前先在引用记录的品种/周期/日期上跑冻默认，报 hit/miss/early-late + lookalike。

### 3. 相对简单基线有无增量主张？

**有明确主张；须实测，不作胜率承诺。**

- `incremental_claim`：同一离场/成本/宇宙/划分下，扇形相位绑定信号的持出前向结果分布应优于各基线——相位给同形 K 破位加信息，关键 K 给同相位加信息，二阶相位优于一阶多均线堆叠；任一条失败则综合未兑现。
- 对照：**B_donchian** / **B_ma_env_only** / **B_k_trigger_only** / **B_first_order_stack**（非「SMA 同步消融」——符合 ZPJ）。
- 层间消融保留：env vs K、价破 vs 全栈。

---

## Hard checks

| 检查 | 结果 |
|------|------|
| 主路径：形式化入场 MA&K，非教科书 OR/开盘箱？ | **过** — 扇形相位 + sync + 情节绑定 K；无 session box / ORB 主机制 |
| 至少两层独立条件？ | **过** — MA 环境（E1–E7，含相位与 sync）× K 触发（T1a/T1b/T2）；`env_pass` 才允许 K 开火 |
| 纯 K+时间禁？ | **过** — 无 clock/开盘窗 alone |
| `recognition_notes`（true / lookalike / miss）？ | **过** — 有三段；注明尚未在 bar 上验证 |
| 无因果话术（主力/吸筹等）？ | **过** — 无 smart-money / absorption 断言 |
| 多均线同步作保留特征、非算术否定？ | **过** — E6 一等；ablation 明确禁消融 sync；`open_ambiguities` 承认 SMA 窗口移出可造成符号翻，但用 **K 触发作护栏**，不是拿恒等式先否掉观察 |

---

## Mechanism summary（机制摘要）

1. 在触发周期上算 SMA{5,10,20,35/30,60} 与 ATR14；一切用 ≤t 收盘可知量，信号收盘确认、次开成交。  
2. **环境**：有向短扇宽 `E_t=(M5−M20)/ATR` 先冲高再塌缩（`phi`），再出现回弹 `e_t>0` 与 `R_t`；骨干倾斜且中段不破序；窗口内多均线新拐头数 `S_t≥S_min`；回调深度锚 `j_star` 持住。  
3. **状态**：`env_pass` 才可触发；仅 M10/M20 对齐为 `env_watch`（只记不进）。  
4. **关键 K**：阳线且实体占比够；且满足 T1a 平台破、T1b 停顿续、或 T2 回调结束之一；平台/回调须含扇形谷（或同情节）。  
5. **追涨否决（臂）**：连续同色 ≥n（默认 3，含本棒）则挡新多，改等下一 T2；默认与 veto_off 成对比。  
6. **变体**：V1 阶梯夹紧；V2 用 `j_star` 量深度；V3 平坦纠缠后首次展开（更强 sync）。  
7. 初止损：信号棒与前 2 根低点组合；每情节闩锁一信号。

---

## Risks / open_ambiguities

摘自 pack + 筛包读后：

1. **事后漂亮案例库**：正样本支持识别，**不等于**已有边；正式胜率只能来自连续行情持出检验。  
2. **多空不对称**：多 88 / 空 19 → 镜像（D/F/F7）证据薄；短侧失败则撤镜像主张。  
3. **参数草案多**：大量 `[draft:new]`；预注册只冻 3 维 × 3，其余须冻默认，防隐网格。  
4. **识别未落地**：`recognition_notes.basis` 自承未在 bar 上核对；命中率闸（可解析正样本 &lt;50% 在 ±3 棒内开火）可能先于 PnL 叫停。  
5. **股期均线族**：股常 MA30、期常 MA35；混周期/期权权利金图/未标注截图可能共用一套 ATR 标度不稳。  
6. **复杂度**：core+三变体+aging 分层+chase 双臂 — 若不锁「先 core」，易变相多假设。  
7. **追涨计数**：关键 K 本身是第三同色则挡 — 与部分记录「关键 K 可进」张力已决策写入，须在识别 QC 里显式验收。  
8. **JM2701 类提前记笔记**：包会偏晚或漏 — 属编码边界，勿事后拧参去贴。

---

## Suggested pairing if PASS

| 项 | 锁定建议 |
|----|----------|
| 入场 | **e08 core**（MA-K-SYN）；V1/V2/V3 只作 `report_strata`，不先三套并列主闸 |
| 离场 | 冻 **trail_MA3×5** |
| 宇宙 | `m14_intraday`（OOS 规格写；不进 Claude brief） |
| 对照 | B_donchian、B_ma_env_only、B_k_trigger_only、B_first_order_stack；chase veto_on vs off |
| 顺序 | **recognition-first** → 再 IS/OOS 持出；未过识别闸不谈盈亏 |
| TF | 包声明 `same_tf_only`；规格侧按 m14 桶选可编码分钟族（具体桶写 OOS，本稿不编造） |
| 网格 | 预注册 27 格仅 IS 选；邻格脆弱 → 不冻参 |

**本稿不写完整 OOS 规格**（待研究员另开 `*_oos_spec.md`）。

---

## 大白话草稿（给 ZPJ）

这套叫 **MA-K-SYN**：不是「均线多头排列就买」，也不是「随便一根大阳线就追」。

它要等的是你肉眼里那种过程——**短均线扇子先收窄（甚至塌掉），再重新张开，同时好几根均线一起往上拐**；并且在这同一段情节里，出现一根**收盘打穿小平台或打穿回调高点**的有影响力 K。两边都到了才算信号；光环境好看、或光长得像突破但扇子没走完那套相位，都不进。

多均线一起拐头被当成**要保留的动态支持**（不是拿均线公式当废话先否掉）。追着连阳硬冲，默认先挡一挡，改等下一轮回调结束那种 K。

**第一次回测离场先冻你们现成的 MA3×5 跟踪**；先查程序认的图是不是你要的图，再谈赚不赚钱。现在**没有任何胜率或边的结论**。

---

## 筛包备忘（给站内）

- INDEX / 配对计划：过筛后由研究员登记；本稿不改 INDEX。  
- lit 短轮：章程假说轮 SKIP；本包 `citations[]` 空可接受。  
- 若终裁升为正式过筛：下一步写 OOS 规格再丢回测群；成绩单回来前不对 ZPJ 宣称有效。
