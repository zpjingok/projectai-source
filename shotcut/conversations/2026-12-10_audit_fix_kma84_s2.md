# 2026-12-10 外部审计修复 + s2 重扫（仅 Stage 1，零盈亏）
修复（均在 quant_lib/self_learner/phase3_atlas/）：
- 缺陷2：D_fsm 改为种子集共识正向锁，全负锚点不再免罚（G2 自召回用 consensus_lock=False）。F.3 复现：{A_POS:20, A_NEG:0}。
- 缺陷4：包络同号时不跨 0；下侧容差改由 (中位数-最小值) 驱动。s2 的 min_wick_s 下界 = 0.0（旧 -0.572）。
- 缺陷3：①d_rhythm 同步弹性对齐 ②Ch3/Ch6 倍数 p/h → sqrt(p)/h ③稀缺阈值 = max(0.38, 种子间留一法最近 D_final 中位数) ④max_dt 只取近端。
- 缺陷1：从 6b050c6 恢复 19 个 research_queues 文件；体检卡不再写入 research_queues/。
- 缺陷5：删死字典；40000 常量命名 DEDUP_EXACT_18D_POOL_LIMIT；auto_positive 无锚点回退发 RuntimeWarning。
- 新增 4 条单测（TestAuditFixes）。全套 79 条，仅余 4 条旧失败（test_16/17/19, ut04），审计已证实父提交同样失败。
s2 重扫 wide_angle_6seeds_kma84_s2：6895→2704 候选（包络 11184 通过），20 条全部 d_final<=0.38（0.30~0.38），rank15=0.332，状态通过。
最近锚点分布：S-0833=8, S-0837=7, IM=2, S-0839=1, S-0843=1, sp=1（仍偏斜）。d_rhythm 0.46~0.60（旧 0.59~0.69）。
队列：strategy-research-v2/MR-模型复盘/research_queues/wide_angle_6seeds_kma84_s2_alignment_queue.json
下一步：ZPJ 核图，回复「确认对齐」或「不像+哪里不像」。未 commit/push，未跑 Stage 2。
遗留：research_queues/ 里 s1/s0374 等旧体检卡文件未删（待你批准）；s1 结果作废（已被 s2 取代）。
