# Batch 1.5 停靠点1独立复验报告 (2026-12-15)
分支 codex/batch1-5-zero-gpu HEAD d114684a 核对一致。
- cloud_recompute_verify: PASS (D1 AUC/Brier/bootstrap20000误差0; D2胜率误差2.2e-16; 几何ARI/NMI误差0; 双账本372-386连续逐行一致, Batch1 346-371完整; freeze/data_boundary PASS; decision BRANCH_0)
- 18项单测: PASS (1.889s)
- 保护文件0/170, Holm90终局不变, GPU 0h, 2025/2026与迁移品种零读取(工件口径)
- D1: M3 frozen128 0.512417 vs init +0.003760 CI跨0, vs FT -0.007381 CI跨0, 128vs112 +0.018998 CI不跨0; H1=False
- A'': S0 54.21 S1 58.35(<60) S2 52.49 S3 53.51 W1-full 59.35 no-order 56.06 BlockB 66.69(自证风险)
- B'同队列净增益 -1.19..+0.86pp CI全跨0; 几何内在ARI0.353跨种子0.1748 Ward0.0526 Jaccard0.1765 NMI0.1855
- D3 <=2023仅9张/6自然波; W2盲封122252验封True
裁决: 工程PASS; 研究证据INSUFFICIENT; 分支BRANCH_0_TEST_REPAIR_NEEDED成立, 不进Stage3/Batch2。
