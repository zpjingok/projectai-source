"""Run 95 (Claude, 2026-11-14): record the N-bar-extreme idea (param_space A5, H-19 note, H-21 source fix,
FINDINGS, session log). Numbers come from nbar_extreme.json."""
import json
from pathlib import Path

H = Path(__file__).resolve().parent
ROOT = H.parents[2]
R = json.loads((H / "nbar_extreme.json").read_text())["rows"]
pc = lambda k, w: f"{100 * R[k][w]:.0f}%"
lows = "/".join(pc(f"low_ext{n}", "sample") for n in (3, 4, 5, 8))
lows_c = "/".join(pc(f"low_ext{n}", "same_size") for n in (3, 4, 5, 8))

# 1. param_space A5
p = H / "param_space.md"
s = p.read_text()
if "A5 是最近 N 根的极点" not in s:
    row = (f"| A5 是最近 N 根的极点（ZPJ 11-14） | 空：这根的低点 / 收盘是最近 N 根里最低；多镜像 | "
           f"低点是 3/4/5/8 根最低：样本 {lows}，同大小 {lows_c}（46 个单根，nbar_extreme.json） | N = 3 / 4 / 5 / 8；低点版、收盘版各一版 |\n")
    i = s.index("| A4 实体 ÷ 开盘端影线 R3")
    j = s.index("\n", i) + 1
    p.write_text(s[:j] + row + s[j:])

# 2. ledger: H-19 note, H-21 source
h = ROOT / "strategy-research-v2" / "MR-模型复盘" / "hypotheses.json"
d = json.loads(h.read_text())
before = [x for x in d["hypotheses"] if x["id"] not in ("H-19", "H-21")]
for x in d["hypotheses"]:
    if x["id"] == "H-19":
        x["pre_registered_spec"]["nbar_extreme_param"] = (
            f"ZPJ 11-14：单根好K 同时是最近 3/4/5 根的最低点（空；多镜像最高点）更好。46 个单根：低点是 3 根最低 "
            f"{pc('low_ext3', 'sample')}（同大小 {pc('low_ext3', 'same_size')}），形状 + 3 根最低 {pc('low_ext3+h19_shape', 'sample')}"
            f"（同大小 {pc('low_ext3+h19_shape', 'same_size')}）；当参数 N 调（param_space.md A5，nbar_extreme.json）")
        x["last_reviewed_at"] = "2026-11-14"
    if x["id"] == "H-21":
        x["pre_registered_spec"]["source_revision"] = (
            "ZPJ 11-14 确认 STR-V2-0010/S-0354 改成 06-04 单根是对的（和 STR-V2-0010/S-0064 同一根）。H-21 的三根框（07-07~07-13）"
            "不再是好K 样本，来源改记为行情演变 STR-V2-0015/S-0400 的 extra_entry_candles 框 box-mwdyqy6m-yolxlg；"
            "旧样本修订 STR-V2-0010/S-0354 r1 留作出处。")
        x["samples"] = ["STR-V2-0015/S-0400", "STR-V2-0010/S-0353"]
        x["last_reviewed_at"] = "2026-11-14"
h.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
d2 = json.loads(h.read_text())
assert [x for x in d2["hypotheses"] if x["id"] not in ("H-19", "H-21")] == before

# 3. FINDINGS
f = ROOT / "knowledge" / "FINDINGS.md"
s = f.read_text()
anchor = "参数清单 `e08_backtest/runs/2026-11-12_95_goodk_sample_anatomy_claude/param_space.md`。"
assert s.count(anchor) == 1
if "最近 3/4/5 根的最低点" not in s:
    s = s.replace(anchor, anchor + (
        f"\n  - **ZPJ 11-14：单根好K 同时是最近 3/4/5 根的最低点（空；多镜像）更好**。46 个单根（`nbar_extreme.json`）："
        f"低点是 3/4/5/8 根最低 {lows}，同大小顺势 K {lows_c}——单看「是 N 根最低」区分很弱（大阴线本来多半就是新低）；"
        f"H-19 形状 {pc('h19_shape', 'sample')} vs {pc('h19_shape', 'same_size')} 才是主力；两者都满足（N=3）"
        f"{pc('low_ext3+h19_shape', 'sample')} vs {pc('low_ext3+h19_shape', 'same_size')}。作参数 N 进 param_space A5。"))
    f.write_text(s)

# 4. session log
q = ROOT / "claude_session_logs" / "2026-11-12_goodk-sample-anatomy.md"
s = q.read_text()
s = s.replace("等 ZPJ 在研究台把 S-0354 框改回 07-07~07-13。",
              "~~等 ZPJ 改回~~ → ZPJ 11-14 看了说改成单根是对的。H-21 来源改记为 STR-V2-0015/S-0400 的三根框；"
              "S-0354 现在和 S-0064 是同一根 K（统计按事件去重，不影响）。")
if "11-14 ZPJ 新说法" not in s:
    s = s.replace("## 下一步（待 ZPJ 定）", (
        "## 11-14 ZPJ 新说法：单根好K + 是最近 3/4/5 根最低点（空；多镜像）= 很棒\n"
        f"- `nbar_extreme.py` → `nbar_extreme.json`（46 个单根；SA701 短合约对照不足 20 个被剔）。"
        f"「是 N 根最低」单独区分弱（3 根 {pc('low_ext3', 'sample')} vs 同大小 {pc('low_ext3', 'same_size')}）；"
        f"形状 {pc('h19_shape', 'sample')} vs {pc('h19_shape', 'same_size')}；两者都满足 {pc('low_ext3+h19_shape', 'sample')} vs {pc('low_ext3+h19_shape', 'same_size')}。\n"
        "- 记成参数 N（param_space A5；H-19 里加了一条说明）。\n\n## 下一步（待 ZPJ 定）"))
q.write_text(s)
print("recorded")
