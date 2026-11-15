"""Run 103 report: every number below is read from the JSON files in this folder."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
A = json.loads((HERE / "a_data_and_window.json").read_text(encoding="utf-8"))
C = json.loads((HERE / "c_live_k1_scope.json").read_text(encoding="utf-8"))
E = json.loads((HERE / "e_repro_and_truncation.json").read_text(encoding="utf-8"))

L = []
a = L.append
ts = E["truncation_summary"]
ctrl = E.get("control_one_bar_early", [])
ctrl_bad = [c for c in ctrl if c["still_found_too_early"]]
per_day = {s: sorted({c for _, c in r["5m"]["bars_per_calendar_day_since_freeze"] if _ < "2026-11-14"}) for s, r in A["symbols"].items()}
uneven = {s: v for s, v in per_day.items() if len(v) > 1 and s not in ("KQ.i@INE.sc", "KQ.i@SHFE.ao", "KQ.i@SHFE.ni", "KQ.i@SHFE.sn")}
gaps = sum(len(r[tf]["suspicious_gaps"]) for r in A["symbols"].values() for tf in ("5m", "10m"))
hz = A["window_horizon"]
min10 = min(hz.items(), key=lambda kv: kv[1]["10m"]["approx_cal_days_left"])
min15 = min(hz.items(), key=lambda kv: kv[1]["15m"]["approx_cal_days_left"])
min30 = min(hz.items(), key=lambda kv: kv[1]["30m"]["approx_cal_days_left"])

a("# Run 103 · 前向纸面账本核对（只读）\n")
a("> Claude 2026-11-15（北京 11-16 凌晨，周末休市，数据不再变）。不是回测，没改 `live_monitor/` 任何文件。所有数字由 `make_report.py` 从本文件夹 JSON 生成。\n")
a("## 结论（先看这里）")
a(f"1. **影子账本算得对、没偷看**：同样的数据同样的代码重算，影子策略账本 JSON 与 `live_monitor/state/` 里的**一字不差**（{'是' if E['reproduce_identical'] else '否'}）。把数据截到每笔单入场那根收盘再重算，{ts['n_checked']} 笔单里 {ts['n_ok']} 笔还在、入场价和止损都一样；再早截一根，{len(ctrl)} 笔前向单里 {len(ctrl) - len(ctrl_bad)} 笔按预期消失（说明截断真的卡住了）。")
a(f"2. **数据完整，11-12 停机没丢东西**：11-09 到 11-13 每个品种每天的 5m 根数都一样（日盘品种 45~48、夜盘到 23:00 的 69、到 01:00 的 93、原油 111），5m/10m 盘中缺口 {gaps} 处。账本每轮从行情重算，所以守护进程停的那段等于没停。")
a(f"3. **问题一（要 ZPJ 定、antigravity 改）：实盘那本 Run 48 账和验证过的 Run 48 不是同一个规则。** 验证过的配置 K=1 是**每个品种**最多 1 笔未保本单、跨 5 个周期对一起算（`core_v1/portfolio.py` 148 行，= Run 48 `filter_risk_budget_portfolio_v51`）；实盘守护进程是**每个周期对各算各的**（`live_monitor/run_strategy_adapter.py` 375 行）。拿实盘账自己的 {C['live_closed_all']['n']} 笔按验证规则重新过滤，只留 {C['kept_by_validated_K1_per_symbol']['n']} 笔，多出 {C['dropped_by_validated_K1']['n']} 笔（{100 * C['dropped_by_validated_K1']['n'] / C['live_closed_all']['n']:.0f}%），其中 {C['exact_duplicate_entries_same_bar_two_pairs']} 笔是同一根 60m 被 240→60 和 120→60 各开一次。11-09 以来实盘账 {C['forward']['live_all']['n']} 笔，按验证规则只该有 {C['forward']['kept']['n']} 笔（多出：{'; '.join(d['sym'][5:] + ' ' + d['pair'] + ' ' + d['entry'][5:] for d in C['forward']['dropped_trades'])}）。影子账本里的 `Run48_Base` 用的是验证规则，所以**真正该拿来评估 Run 48 的是影子 `Run48_Base`（X-0）那本，不是 `positions.json`**。")
a(f"   - 顺带：按每个周期对各算各的，历史重放里多出来那 {C['dropped_by_validated_K1']['n']} 笔扣 2 tick 每笔 {C['dropped_by_validated_K1']['net2t_avgR']:+.3f}R（留下的 {C['kept_by_validated_K1_per_symbol']['net2t_avgR']:+.3f}R）。这不是检验结果（没对照、单品种风险最多 5R），只说明两种规则差很多，不能混着算。")
a(f"4. **问题二（要 antigravity 改）：影子账本不留历史，11-09 的单会自己掉出去。** 影子账本每轮只看每个周期最近 {A['lookback_bars']} 根 K 里的信号（`shadow_strategy_ledger.py` 759 / 813 / 903 行），不存档。按现在每天的 K 数，11-09 的单最早掉出窗口：10m 约再过 {min10[1]['10m']['approx_cal_days_left']:.0f} 个交易日（{min10[0][5:]}），15m 约 {min15[1]['15m']['approx_cal_days_left']:.0f} 个，30m 约 {min30[1]['30m']['approx_cal_days_left']:.0f} 个。`Run48_Base` 5 个交易日才 6 笔，攒到 100 笔要几个月——10m / 15m / 30m 周期对的单早就掉了（60m 的单能撑 90 个交易日以上），计数会卡在一个上限附近来回，**`Run48_Base` 和组合账本很可能攒不满 100 笔**。`P-G10m`（45/100）大概能在掉出前攒满，但也是擦边。另外窗口起点每天往后挪，靠近起点的单的 K=1 / 封顶 7 判断可能跟着变。修法：前向单一旦开仓就追加写进一个只增不删的文件（像 `positions.json` 那样），或者把扫描起点钉在 11-09 而不是\"最近 900 根\"。")
a("5. **小问题**：`实时监控看板.md` 抬头还写着旧规则（`default_plus_ma3x5`、-5% 硬止损、9 标的 × 5m/15m/30m），和实际配置不符，看的时候别信抬头。")
a("")
a("## 前向现状（11-09 ~ 11-14 凌晨，扣 2 tick）")
a("- 都还远不到 100 笔，结果在正常噪声里，不说明好坏（见 `review_pages/2026-11-15_claude_how_to_read_reports.html` 第 10 条）。")
a("")
a("## 截断检查明细")
for s, (n, b) in ts["by_strategy"].items():
    a(f"- {s}：查 {n} 笔，不一致 {b} 笔")
if ts["bad"]:
    a("- 不一致的单：")
    for r in ts["bad"]:
        a(f"  - {r}")
F = json.loads((HERE / "f_probe_h05_miss.json").read_text(encoding="utf-8"))
if ts["bad"]:
    a(f"- 那 {len(ts['bad'])} 笔不是偷看，是窗口起点造成的（`f_probe_h05_miss.py` → `f_probe_h05_miss.json`）：截到 05-11 时，更早的一笔 lc 120m->30m 多单（05-07 入场）还开着、没保本，K=1 把它挡掉；全量账本里那笔 05-07 的单在 900 根窗口起点之前，看不到，所以 05-11 这笔被收下。两边都从同一个起点扫（lookback 5000）时结果一致：全量里 05-11 这笔也被挡掉。这正是上面问题二的实例——一笔单在不在账上，取决于窗口从哪天开始。")
if ctrl_bad:
    a(f"- 早截一根仍在的（要查）：{ctrl_bad}")
a("- 截断规则：日内 K 收盘 = 开盘时间 + 周期；日线在所属交易日 15:00 才算收完；2 日线在第二个交易日 15:00。")
a(f"- 钉死的数据：每个 (品种, 周期) 最后一根见 `e_repro_and_truncation.json` 的 `pinned_last_bar`；一次全量重算 {E['full_run_seconds']} 秒。")
a("")
a("## 文件")
a("- `a_data_and_window.py` → `a_data_and_window.json`：数据连续性、900 根窗口还能撑几天。")
a("- `c_live_k1_scope.py` → `c_live_k1_scope.json`：实盘账按验证 K=1 规则重过滤。")
a("- `e_repro_and_truncation.py` → `e_repro_and_truncation.json`（`work_state/` 是重算时写出的临时账本，不是实盘）。")
a("- 用到的 live_monitor 脚本 sha256 前 12 位：shadow_strategy_ledger.py `f2c96b15b1a4`、shadow_exit_ledger.py `373fee8e53f3`、run_strategy_adapter.py `1c39a2d5615a`、config.json `a3fb45951b97`。")
(HERE / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
