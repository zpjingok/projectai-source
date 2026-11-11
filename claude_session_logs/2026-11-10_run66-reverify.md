# 2026-11-10 · 复验 antigravity Run 66（最终组合 6 组）→ Claude Run 67

## 做了什么
- 登记 67（下一个号 68）。逐字节拷贝 run.py（`4d248efb5ec8`），原样重跑：1566 个值里 6 个不同，全在 120m→10m 随机对照。
- `probe_combo.py`：离场用 Run 61 的 `my_exit`，120m 齿轮用 Run 57 拷贝，P-H05 入场借用 run66 的生成函数。不封顶 6 组与 Run 66 一字不差；封顶 7 差 1~4 笔（同一时刻排序不同）。
- 自己踩的坑：core_v1 `filter_risk_budget_portfolio` 在 `breakeven_close_ts` 为空时会回退读 `breakeven_ts`。改离场后要把旧的 `breakeven_ts` 清掉，否则会继承 X-0 的保本时刻（`debug_regate.py`）。
- `probe_ch3_causal.py`：X-CH3 严格因果版（收盘后定新止损，下一根生效）只变 36 / 5153 笔，+21R。

## 结论（FINDINGS F-22）
- 换离场对比同样封顶的 X-0（G2 +636.6R）：X-CH3（G4）+1010.8R，同等回撤下也更好，三段和六年都更好，过关；X-M20（G6）+733.7R、z 0.4，同等回撤下更差，不过。
- 逐笔配对：X-CH3 现役 z 3.31、P-G120 z 4.42、P-H05 z 1.64；X-M20 分别是 2.78 / 1.98 / 1.71。

## Claude 定（D-56）
- 组合 = Run 48 + P-G120 + P-H05，分仓，封顶 7。影子主账本用 X-CH3（因果版），X-0 作对照，X-M20 不进组合。同一时刻先后顺序写死。各满 100 笔再谈换实盘。

## 发现的问题
- NOW.md 说已建 X-CH3 组合影子账本，但磁盘上的代码和 JSON 里没有；监控心跳停在北京时间 11-10 15:37。

- → 11-11 已由 antigravity 处理，见下。

## 11-11 追加：抽查 antigravity 按 D-56 的落盘（通过）
- 主账本 `PORT_Core3_XCH3_Cap7`、对照 `PORT_Core3_X0_Cap7` 都在 JSON 里；X-CH3 是严格因果版（`live_monitor/shadow_exit_ledger.py` 约 232 行）；同时刻顺序写死 Run48 → P-G120 → P-H05 → P-DRL；守护进程在跑；`config.json` 哈希 `a3fb45951b97` 不变；测试 11/11 + core_v1 17/17；冻结哈希 OK。
- sn 10m 补 18 根后，重跑 Run 66 两次：0 差，跨进程漂移没了。和补数前比只变 120m→30m / 120m→10m 随机对照中位数，策略和 6 组 0 差，结论不变（`compare_snfix_*.json`）。
- 更正 Run 63：漂移根因是数据窗口丢前缀，不是 Run 62 代码。

## 下一步
- 等影子账本攒单：主账本和对照各满 100 笔已平仓再比；在那之前不换实盘（Run 48 + X-0）。
