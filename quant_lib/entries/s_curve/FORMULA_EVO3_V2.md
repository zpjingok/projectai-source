# `scurve_evo3_v2.py` 数学公式与耦合修正说明

保持已记哈希 [`scurve_evo3_v1.py`](scurve_evo3_v1.py)（`698a1ef267d0`）零改动，`v2` 仅在背景护盾层修复 `STR-V2-0012/S-0790` 暴露的两处 I 类机制耦合缺陷（`EVO3_V2_F1` 与 `EVO3_V2_F2` 与 `v1` 完全等价）：

1. **解除同尺度 `WQP(f, m)` 腰部缩口自锁**：
   $$\text{veto}_{\text{EVO3\_v2}}(j; f, m) = \begin{cases} \text{WQP}_{10,20}(j), & (f, m) = (5, 10) \\ \text{WQP}_{20,35}(j), & (f, m) = (10, 20) \\ \text{False}, & (f, m) \in \{(20, 35), (35, 50)\} \end{cases}$$
2. **背景许可升级挂载 `SAC2_F2`**：
   $$\text{bg\_ok}_{\text{EVO3\_v2}}(j) = \text{SAC2\_F2}(j) \lor \text{TYV}_{35,50,60}(j) \lor \text{TYV}_{20,35,50}(j)$$
   兼容内层先拐 `20->35->50` 与 `MA35` 先圆弧压顶 + `10-20-35` 同向圆弧扇形双拓扑。
