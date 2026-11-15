"""Run 105 report: every number below is read from the JSON files in this folder."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ORIG_DIR = ROOT / "e08_backtest/runs/2026-11-12_89_S趋势统一两阶段鼓包结构核对_antigravity"
o = json.loads((HERE / "orig_results.json").read_text(encoding="utf-8"))
s = json.loads((HERE / "repro_snapshot/results.json").read_text(encoding="utf-8"))
c = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def diffs(a, b, p=""):
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in set(a) | set(b):
            out += diffs(a.get(k), b.get(k), f"{p}/{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out += diffs(x, y, f"{p}[{i}]")
    elif a != b:
        out.append(p)
    return out


d_snap = diffs(o, s)
d_now = diffs(o, c)
pct = lambda x: f"{100 * x:.1f}%"
S = lambda r, g, k: r["summary"][g][k]
W = lambda r, k: r["within_L4_pos_vs_gear"][k]
L = []
a = L.append
a("# Run 105 · 复验 Run 89（统一两阶段鼓包结构核对）\n")
a("> Claude 2026-11-15。不是回测，没有盈亏。所有数字由 `make_report.py` 从本文件夹的 JSON 生成。\n")
a("## 结论")
a(f"- **能完全复现**：脚本逐字节拷贝（`run89_copy.py` sha `{sha(HERE / 'run89_copy.py')}` = 原 `{sha(ORIG_DIR / 'run.py')}`），用 Run 89 跑的那一刻的样本快照重跑，JSON 只差 {len(d_snap)} 处：{', '.join(d_snap)}（运行耗时）。")
a(f"- **结论对样本变动稳**：用今天的样本（{S(c,'pos_drawn','n')} 个，原 {S(o,'pos_drawn','n')} 个）重跑，L4 正例 {pct(S(o,'pos_drawn','L4_vs_all_pos'))} → {pct(S(c,'pos_drawn','L4_vs_all_pos'))}，齿轮 {pct(S(o,'gear_SC_G123','L4_vs_all_pos'))} → {pct(S(c,'gear_SC_G123','L4_vs_all_pos'))}；L4 内部峰值间距 z {W(o,'g_peak_atr')['z']:+.2f} → {W(c,'g_peak_atr')['z']:+.2f}，留存率 z {W(o,'keep_ratio')['z']:+.2f} → {W(c,'keep_ratio')['z']:+.2f}，慢线加速 z {W(o,'L4_vs_accel')['z']:+.2f} → {W(c,'L4_vs_accel')['z']:+.2f}。")
a("- **没看到偷看**：`eval_unified_two_stage` 只用 `[t_c, J]` 的间距、速度和 `A[J]`；速度是相邻两根均线之差，均线和 ATR 都是往回算的。这一条是读代码，不是截断实验。")
a("")
a("## 要改的两处（不影响 P1~P4 的判定）")
a(f"1. **L3（鼓包没被吃光）实际上只查判断点那一根**。代码取的是判断点前**最后一次**交叉当 `t_c`；如果快线中途穿回去又穿回来，`t_c` 就挪到后一次交叉，前面那次穿回被抹掉。所以只要判断点那根 `g > 0`，L3 必然成立。证据：随机组 L2 = {pct(S(o,'rand_g_gt0','L2_close_dg_neg'))}、L3 = {pct(S(o,'rand_g_gt0','L3_bulge_kept'))}，一模一样（随机点抽的时候就要求 `g > 0`）。正例 L3 不过的那 {S(o,'pos_drawn','n_L2_close_dg_neg') - S(o,'pos_drawn','n_L3_bulge_kept')} 个，是 ZPJ 标的那根快线已经碰到或略穿慢线。报告里\"全程 g>0、快线未反穿\"的说法要改成\"判断点 g>0\"；真想查\"中途没穿回\"，要从这一段趋势的第一次交叉算起。")
a(f"2. **\"L4 正例 {pct(S(o,'pos_drawn','L4_vs_all_pos'))} 对随机 {pct(S(o,'rand_g_gt0','L4_vs_all_pos'))}，z {o['pos_vs_rand']['L4_vs_all_pos']['z']:+.1f}\" 大半是定义带出来的**：L2 要求间距峰值在判断点之前，而 ZPJ 标的本来就是回调结束那一根；随机点有一半落在间距还在拉开的时候，按定义就过不了 L2（随机 L2 只有 {pct(S(o,'rand_g_gt0','L2_close_dg_neg'))}）。能说明问题的是和齿轮比：正例 {pct(S(o,'pos_drawn','L4_vs_all_pos'))} 对齿轮 {pct(S(o,'gear_SC_G123','L4_vs_all_pos'))}，几乎一样，即两阶段结构是\"回调后入场\"共有的，分不开 ZPJ 和齿轮——Run 89 报告自己也是这么写的，这里只是提醒 z {o['pos_vs_rand']['L4_vs_all_pos']['z']:+.1f} 不要单独引用。")
a("")
a("## 方法提醒（给以后的复验）")
a("- Run 89 钉了行情截点，但样本是现读的。11-12 之后 ZPJ 加了 8 个样本、删了 2 个（S-0386、S-0241），约 330 个样本文件 11-12 16:00 UTC 前后被批量重写过。要逐字复现，必须按 `samples/revisions/` 取当时的版本（本文件夹 `repro_with_sample_snapshot.py`）。以后的 run 最好在 JSON 里记下用到的样本 id 和每个文件的 sha。")
a("")
a("## 文件")
a("- `run89_copy.py`：原脚本逐字节拷贝；`orig_results.json` / `orig_report.md`：原结果拷贝。")
a("- `repro_with_sample_snapshot.py` → `samples_snapshot/`（当时的样本版本，只读拷贝）+ `repro_snapshot/results.json`。")
a("- `results.json` / `report.md` 不是本报告：那是直接用今天样本重跑 `run89_copy.py` 时它自己写出的结果（本报告引用为\"今天的样本\"）。本报告是 `REPORT_run105.md`。")
(HERE / "REPORT_run105.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
