"""Run 109 report: numbers read from checks.json (A, C, D) and b_diff.json (B, cache pinned to state time)."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
c = json.loads((HERE / "checks.json").read_text(encoding="utf-8"))
b = json.loads((HERE / "b_diff.json").read_text(encoding="utf-8"))
A, C, D = c["A_positions"], c["C_archive_restore"], c["D_pin_horizon"]
B0, B1 = b["no_archive"], b["with_live_archive"]
r103 = json.loads((HERE.parent / "2026-11-15_103_forward_ledger_audit_claude" / "c_live_k1_scope.json").read_text(encoding="utf-8"))
import datetime as dt  # noqa: E402
last = dt.datetime.strptime(c["data_last_bar"], "%Y-%m-%d %H:%M")
days_fwd = (last - dt.datetime(2026, 11, 9)).days + 1
per_week = A["forward_shadow_n"] / days_fwd * 7
eta = (dt.datetime(2026, 11, 9) + dt.timedelta(days=100 / (A["forward_shadow_n"] / days_fwd))).strftime("%Y-%m")
fw = A["forward_live_vs_shadow_Run48_Base"]
big = max(fw, key=lambda r: abs(r["live_net_r"] - r["shadow_net_1t_r"]))
big_sym = big["symbol"].split(".")[-1]
n_unpinned = c["B_recompute_vs_state"]["n_field_diff"]
same_exit = sum(1 for r in fw if r["live_exit"] == r["shadow_exit"] and r["live_pair"] == r["shadow_pair"])
ps = C["per_strategy"]
lost = {k: v["after_cut_missing_not_restored"] for k, v in ps.items() if v["after_cut_missing_not_restored"]}
n_lost = sum(len(v) for v in lost.values())
n_rest = sum(v["restored"] for v in ps.values())
n_before = sum(v["archived_signal_before_cut"] for v in ps.values())
tr = json.loads((HERE / "truncation.json").read_text(encoding="utf-8"))
TS, LS = tr["summary"], tr["left_shift"]
ls_txt = "；".join(f"起点 {d}：" + "、".join(f"{k} {v['after_shift']}/{v['live_forward']}" for k, v in row.items() if v["live_forward"])
                  for d, row in LS.items())

L = []
a = L.append
a("# Run 109 · 复验 live_monitor 修复（K=1 按品种 + 影子账本钉起点 + 只增不删存档）\n")
a("> Claude 2026-11-15（北京 11-16 周一盘中）。只读核对，所有重算写在本文件夹的临时目录，跑完删掉；没碰 `live_monitor/state`。数字由 `make_report.py` 从 `checks.json` / `b_diff.json` 读出。\n")
a("被核对的文件：" + "、".join(f"`{k}` `{v}`" for k, v in c["shas"].items()) + "。`config.json` 没变。\n")
a("## 结论")
a(f"- **K=1 修对了**：新 `positions.json` 共 {A['new_total']} 笔（未平 {A['new_open']}），用验证过的 `A0_K1_1R`（每品种跨 5 个周期对）再筛一遍仍是 {A['new_refiltered_kept']} 笔——一笔不多；"
  f"同品种同一根 K 开两次的 {A['same_symbol_same_bar_twice_new']} 处（修前 {r103["exact_duplicate_entries_same_bar_two_pairs"]} 处，Run 103）。"
  f"11-09 起实盘 {A['forward_live_n']} 笔、影子 `Run48_Base` {A['forward_shadow_n']} 笔，{A['forward_matched_keys']} 笔对上，周期对、进场、出场时间 {same_exit}/{len(fw)} 一致"
  f"（两套代码路径不同：实盘走 `run_strategy_adapter`，影子走 `core_v1`）。R 值差几个百分点（最大一笔 {big_sym} {big['live_net_r']} 对 {big['shadow_net_1t_r']}），是两边扣成本的写法不同（实盘 `net_ret_r`、影子 `net_1t_r`），不影响笔数和方向。")
a(f"- **影子账本重算一字不差**：把行情钉在账本自己的计算时刻（{b['pin_wall']}，北京墙钟），在空目录重算：{B0['n_state']} 对 {B0['n_recomputed']} 笔，字段不同 {B0['n_trades_with_field_diff']} 处；带上实盘存档副本再算一次也是 {B1['n_trades_with_field_diff']} 处。"
  f"（不钉时刻会差 {n_unpinned} 处，几乎都是 `entry_idx` / `exit_idx`，那是周一开盘后新来了 2 根 10m、5000 根窗口整体后移造成的，不是算错。）")
a(f"- **存档能把\"滑出左边\"的单找回来**：模拟把所有行情从 {C['cut_wall']} 才开始（11-09 / 10 的单都在扫描窗口外），存档里信号早于起点的 {n_before} 笔前向单 {n_rest} 笔全部找回，存档本身一条没丢（{C['archive_ids_lost_after_run']}）。")
a(f"- `实时监控看板.md` 抬头已改成现役规则（`X-0`、每品种跨 5 个周期对 K=1）；`test_live_monitor.py` 12/12、`test_model_review.py` 13/13 都过（Claude 跑过）。")
a(f"- **截断测试依然不偷看（新代码）**：{tr['n_forward_trades']} 笔前向单（{tr['n_entry_times']} 个进场时刻），把所有行情截到各自进场那根收盘、在空目录（没有存档可借）重算："
  f"{TS['n_ok']}/{TS['n_checked']} 笔原样出现（进场价、止损都一样）；对照：截到早一根（进场那根还没收盘），{TS['control_found_too_early']}/{TS['control_n']} 笔提前出现——测试有分辨力。"
  f"基准重算与实盘状态完全一致：{tr['full_equals_state']}。")
a(f"- **窗口左移会丢单（更现实的模拟）**：把所有行情改成从某天才开始、带上实盘存档副本重算，前向单剩下 / 原有——{ls_txt}。"
  "起点 11-10 时，信号早于 11-10 的单都被存档找回，丢的全是\"信号在窗口内、但没暖机算不出来\"的单；起点 11-06（钉点 11-02 之后、冻结日之前）时 Run48_Base、P-G120 一笔不剩，存档一笔都没找回，因为这些单的信号都晚于新起点。"
  "所以\"窗口左移时不会丢单\"**现在只对\"整笔滑出左边\"成立，对\"暖机被切掉\"不成立**；按下面口子 2 的估算，10m 约 2027-02-26 才会真的碰到。")
a("")
a("## 还剩的两个口子（建议 antigravity 补，不急）")
a(f"1. **存档只找回\"滑出左边\"的单，不找回\"重算后变了 / 没了\"的单**。`_sync_forward_archive` 只恢复信号时间早于扫描起点的旧单；信号在窗口内、但因为暖机不够或数据修订而重算没了的单，存档里还有，账本里就没了。"
  f"同一个模拟里这样丢了 {n_lost} 笔（" + "；".join(f"{k} {len(v)}" for k, v in lost.items()) + "）——这是故意切得很狠的极端情形，平时起点钉在 11-02、暖机很长，不会发生。"
  "Run 103 里那笔 P-H05 就是\"窗口起点一动、单子变了\"的例子。修法：**11-09 之后已平仓的单以存档为准（冻结），重算只追加新单、更新未平单**。")
d10, d15 = D.get("10m", {}), D.get("15m", {})
a(f"2. **钉住 11-02 有期限**：程序最多读 5000 根。按现在每天的根数，10m 最早在 **{d10.get('date')}**（{d10.get('symbol')}，还剩约 {d10.get('min_days_left')} 天）读不到 11-02 之前 600 根的暖机（MA600），"
  f"15m 在 {d15.get('date')}；60m 及以上几年内没事。到那时就会出现口子 1 的情况。`Run48_Base` 11-09 起 {days_fwd} 天 {A["forward_shadow_n"]} 笔（约每周 {per_week:.1f} 笔），照这个速度攒满 100 笔约在 {eta}——**和 10m 的期限撞在一起**。"
  "修法任选其一：口子 1 那样把已平仓单冻结；或者把读取根数改成\"从 11-02 往前 600 根起\"，不设 5000 上限。")
a("")
a("## 小事")
a(f"- 修前 / 修后全历史：旧账 {A['old_total']} 笔用验证规则重筛 = {A['old_refiltered_kept_run103_rule']} 笔（Run 103 的数），新账 {A['new_total']} 笔。两边各有几笔不同"
  f"（新有旧无 {len(A['in_new_not_in_old_refiltered'])}、旧有新无 {len(A['in_old_refiltered_not_in_new'])}，都在 jm / ni / sn）："
  "旧账的候选是每个周期对先各自减过仓的，K=1 又是按品种一路串下来的，候选池不同，后面的取舍就会连锁变。新账是\"各周期对全收、再统一 K=1\"，和影子 `Run48_Base`（`core_v1`：各周期对候选全收、再 `A0_K1_1R`）的做法一致，以新账为准。只影响历史展示，前向评估本来就用影子 `Run48_Base`。")
a("- 未平仓单在 K=1 里把离场时间临时加 365 天（还没出场就一直占着名额），已保本的单按 `breakeven_close_ts` 让出名额——和 core 的规则一致。")
a("")
a("## 文件")
a("- `checks.py` → `checks.json`（A 实盘账 K=1、C 存档恢复模拟、D 钉起点期限；B 那段没钉时刻，以 `b_diff.json` 为准）；`b_diff.py` → `b_diff.json`；`checks_lib.py` 共用的只读函数。")
(HERE / "REPORT_run109.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
