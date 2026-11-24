"""Run 110 report: numbers read from truncation.json."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
t = json.loads((HERE / "truncation.json").read_text(encoding="utf-8"))
S, LS = t["summary"], t["left_shift"]
sha = {f: hashlib.sha256((ROOT / "live_monitor" / f).read_bytes()).hexdigest()[:12]
       for f in ("shadow_strategy_ledger.py", "shadow_exit_ledger.py", "monitor_daemon.py")}
L = []
a = L.append
a("# Run 110 · 复验存档冻结修复（窗口左移不丢单）\n")
a("> Claude 2026-11-15（北京 11-16 盘中）。只读核对，重算都在本文件夹临时目录、跑完删；数字由 `make_report.py` 从 `truncation.json` 读出。被核对："
  + "、".join(f"`{k}` `{v}`" for k, v in sha.items()) + "。行情钉在实盘账本自己的计算时刻 " + t["pin_wall"] + "（北京墙钟），按新读法（最多 50000 根、保留 11-02 前 650 根）。\n")
a("## 结论")
a(f"- **截断测试照旧不偷看**：{t['n_forward_trades']} 笔前向单（{t['n_entry_times']} 个进场时刻）截到各自进场收盘、空目录重算 {S['n_ok']}/{S['n_checked']} 原样出现；早截一根 {S['control_found_too_early']}/{S['control_n']} 提前出现。基准重算 = 实盘状态：{t['full_equals_state']}。")
rows = []
for d, row in LS.items():
    rows.append(f"起点 {d}：" + "、".join(f"{k} {v['after_shift']}/{v['live_forward']}" for k, v in row.items() if k != "_k1_drops" and v["live_forward"]))
a("- **窗口左移 100% 保留**（带实盘存档副本、把所有行情改成从某天才开始）：" + "；".join(rows) + "。Run 109 时 11-06 起点是 Run48_Base 0/6、P-G120 0/10。")
a(f"- 新读法下暖机够：每个（品种, 周期）在 11-02 之前至少有 {t['warmup_bars_before_pin_min']} 根（最少的是 `{t['warmup_min_slot']}`，那是这条数据本身只有这么长；读法按代码保证只要数据够长就留 650 根）。")
k1 = {d: row["_k1_drops"] for d, row in LS.items()}
a("")
a("## 剩一个小口子（只在模拟里出现，不急）")
a("- 找回来的单是在 K=1 筛完之后才塞回去的。模拟里暖机被切，重算会冒出几笔\"没暖机算出来的新单\"，和塞回去的旧单同品种叠在一起；用 `A0_K1_1R` 重筛会多出：" +
  "；".join(f"{d} " + "、".join(f"{k} {n}" for k, n in v.items() if n) for d, v in k1.items()) + f"（基准 {t['k1_drop_full']}，都是 0）。"
  "只有 P-G10m 受影响。现在读法保证了 650 根暖机，真实运行里不会出现；数据被大改时才可能。修法（以后顺手）：把存档里的冻结单放进候选、再跑 K=1，或者新单若和冻结单冲突就丢掉新单。")
a("")
a("## 文件")
a("- `truncation.py`（在 Run 109 版上改：新读法 + K=1 检查 + 多一个 11-12 起点）→ `truncation.json`；`checks_lib.py` 拷自 Run 109。")
(HERE / "REPORT_run110.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
