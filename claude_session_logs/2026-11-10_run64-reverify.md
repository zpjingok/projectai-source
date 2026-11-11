# 2026-11-10 · 复验 antigravity Run 64（第 3 批组合层）→ Claude Run 65

## 做了什么
- 登记 65（下一个号 66）。逐字节拷贝 run.py（`b6265649834a`），原样重跑：1649 个值 0 处不同。
- `probe_portfolio.py`：Run 48 一侧用 core_v1，120m 齿轮一侧用 Run 57 的 run56_copy，独立重算 P-ACC-2，并补测总风险封顶 3 / 5 / 7 笔。

## 结论
- 结论成立：P-G120、P-H05 过关，P-DRL 偏弱（FINDINGS F-20）。
- 偏离方案：没有总风险封顶，同时未保本最多 18~21 笔。封顶 7 笔时增量照样在（+226 → +617R）。
- data_adapter 改了多日 K 的拼法，P-DRL 的数字不能和 Run 56/57 直接比。

## Claude 定（ZPJ 交给 Claude，D-20）
- P-G120 / P-H05 / P-DRL 都开影子账本，全账户同时未保本 ≤7 笔，事先定死。
- 最终组合检验事先登记 6 组：Run 48 + P-G120 + P-H05 × 离场 X-0 / X-CH3 / X-M20 × 不封顶 / 封顶 7。

## 下一步
- antigravity 施工影子账本 + 跑最终组合检验 → Claude 复验。
