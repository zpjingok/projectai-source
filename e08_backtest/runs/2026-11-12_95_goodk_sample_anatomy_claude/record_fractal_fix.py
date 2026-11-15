"""Run 95 (Claude, 2026-11-15): record ZPJ's correction — 顶/底分型 needs 3+ bars inside the drawn box; K1 / K2 never.
Numbers from fractal_tags_v2_plan.json / fractal_tags_v2_log_k12.json."""
import json
from collections import Counter
from pathlib import Path

H = Path(__file__).resolve().parent
ROOT = H.parents[2]
plan = json.loads((H / "fractal_tags_v2_plan.json").read_text())
n12 = len(json.loads((H / "fractal_tags_v2_log_k12.json").read_text()))
ch = Counter()
for p in plan["plan"]:
    if p["now"] != p["want"] and p["n_bars"] >= 3:
        ch["K3" if p["n_bars"] == 3 else "K>3"] += 1
keep = Counter()
for p in plan["plan"]:
    if p["want"] and p["want"][0] != "顺势K":
        keep[p["want"][0]] += 1
NOTE = ("ZPJ 11-15 纠正：顶/底分型一般 3 根以上，标签说的是他画的这组 K 自己，K1 / K2 不该有。"
        "本文件里单根的「完成分型」= 这根 K 和框前面的 K 一起凑成分型（上下文），不是 ZPJ 的标签含义；多根的「框内更早完成」也包含分型顶在框外的情况。")

# report + generator
for name in ("kgroup_report.md",):
    p = H / name
    s = p.read_text()
    if "ZPJ 11-15 纠正" not in s:
        p.write_text(s.replace("## 1. 各组多少个", f"> **{NOTE}**\n\n## 1. 各组多少个", 1))
g = H / "record_kgroup.py"
s = g.read_text()
if "ZPJ 11-15 纠正" not in s:
    old = '     "## 1. 各组多少个", "",'
    assert s.count(old) == 1
    g.write_text(s.replace(old, f'     "> **{NOTE}**", "",\n' + old))

# FINDINGS
f = ROOT / "knowledge" / "FINDINGS.md"
s = f.read_text()
anchor = "研究台标签硬盘上 0/142，按机械定义算。"
assert s.count(anchor) == 1
if "ZPJ 11-15 纠正" not in s:
    f.write_text(s.replace(anchor, anchor + " " + NOTE))

# session log
q = ROOT / "claude_session_logs" / "2026-11-12_goodk-sample-anatomy.md"
s = q.read_text()
if "## 11-15 ZPJ 纠正分型标签" not in s:
    s = s.replace("## 下一步（待 ZPJ 定）", (
        "## 11-15 ZPJ 纠正分型标签：K1 / K2 不该有顶/底分型（分型一般 3 根以上）\n"
        "- 我的错：v1 规则把「和框前面的 K 一起凑成的分型」也算了；ZPJ 的标签说的是他画的这组 K 自己。\n"
        f"- 已改：K1 / K2 上的顶/底分型 {n12} 个已去掉（`fractal_tags_v2.py --apply --k12-only`，记录 `fractal_tags_v2_log_k12.json`；经研究台接口、各多一个修订）。顺势K 47 个没动。\n"
        f"- 待 ZPJ 定：严格规则（完整 3 根分型都在框里）下，K3 还有 {ch['K3']} 个、K>3 还有 {ch['K>3']} 个要去掉（其中 6 个是分型顶在框里、只有左边那根在框外；10 个是分型顶在框前）；"
        f"去掉后剩 顶分型 {keep['顶分型']}、底分型 {keep['底分型']}。方案 `fractal_tags_v2_plan.json`。\n"
        "- `kgroup_report.md` / FINDINGS F-36 加了说明：报告里单根的「完成分型」是上下文意义，不是 ZPJ 标签含义。\n\n"
        "## 下一步（待 ZPJ 定）"))
    q.write_text(s)

# NOW
n = ROOT / "NOW.md"
s = n.read_text()
old = "顶分型 59 / 底分型 22 / 顺势K 47 已按机械定义打上（ZPJ ok；14 个单根不打；`fractal_tags_plan.json` / `fractal_tags_log.json`）。"
assert s.count(old) == 1
n.write_text(s.replace(old, old + (
    f" ZPJ 纠正：分型要 3 根以上、说的是框里这组 K → K1 / K2 上的 {n12} 个分型标签已去掉；"
    f"K3 / K>3 还有 {ch['K3'] + ch['K>3']} 个分型不完全在框里，去不去等 ZPJ 定（`fractal_tags_v2_plan.json`）。")))
print("recorded", n12, dict(ch), dict(keep))
