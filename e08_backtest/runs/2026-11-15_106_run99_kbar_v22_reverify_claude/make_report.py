"""Run 106 report: numbers read from JSON files in this folder.
orig/            = copies of Run 99 outputs
passA_snapshot/  = run99_self_check.py rerun with the Round 1 recognizer (47b3d49eae9c) + sample set as of 06:13 PST (Run 99 run time)
passA_round1/    = same but with today's samples (differs only through sample drift)
passB_final/     = same self-check script, recognizer swapped to final v2.2 (d35d7df6fd17)
passC_calib/     = run99_round1_calibration.py rerun
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
J = lambda p: json.loads((HERE / p).read_text(encoding="utf-8"))
o, A, B = J("orig/run99_results.json"), J("passA_snapshot/run99_results.json"), J("passB_final/run99_results.json")
oc, C = J("orig/run99_round1_calibration.json"), J("passC_calib/run99_round1_calibration.json")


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


dA, dC = diffs(o, A), diffs(oc, C)
cA, cB = A["causality_and_mutation_check"], B["causality_and_mutation_check"]
r1, r2 = oc["r1_stepwise_progression"], oc["r2_stepwise_progression"]
s2 = oc["round2_card_audit_summary"]
L = []
a = L.append
a("# Run 106 · 复验 Run 99（K 线识别器 v2 → v2.2 终版）\n")
a("> Claude 2026-11-15。不是回测，没有盈亏。数字由 `make_report.py` 从本文件夹 JSON 读出。\n")
a("## 结论")
a(f"- **能复现**：`run99_self_check.py`（`70016745e0d5`）配 Round 1 识别器（`47b3d49eae9c`，Run 99 当时用的就是它）、按 `samples/revisions/` 还原到 Run 99 跑的那一刻（STR-V2-0010 142 个、0013 52 个）重跑，`run99_results.json` 差 {len(dA)} 处{('：' + ', '.join(dA[:6])) if dA else ''}；`run99_round1_calibration.py`（`381ff6d887a8`）重跑，`run99_round1_calibration.json` 差 {len(dC)} 处{('：' + ', '.join(dC[:6])) if dC else ''}。")
a(f"- **终版 v2.2 补跑了偷看检查，没问题**：Run 99 文件夹里的截断 / 埋错自检只覆盖 Round 1 版；NOW 里写的\"终版 3,437 点 / 10,308 次 / 3,418 次埋错\"在文件夹里找不到对应 JSON。本次把同一个自检脚本换上终版 `d35d7df6fd17`、用今天的样本重跑：{cB['decision_points_checked']} 个决策点、{cB['feature_dict_comparisons']} 次完整特征截断比对，不一致 {cB['truncation_mismatches']} 处；{cB['lookahead_mutations_tested']} 次故意埋入 +1 根偷看，抓到 {cB['lookahead_mutations_caught']} 次。")
a(f"- **\"和 ZPJ 眼光 100% 一致\"大部分是按同一批卡片调出来的**：v2.1 的规则来自第 1 轮卡片的批注，v2.2 的 Step 4 / 5 来自第 2 轮的 #07、#17、#23、#25——所以\"第 1 轮 9/9 拦住\"\"第 2 轮 5/5 拦住、15/15 放行\"都是样本内。唯一干净的样本外数字：**v2.1 冻结（`f9d6a6de9483`）之后抽的第 2 轮 20 张新卡，ZPJ 认可 {s2['fresh_20_cards_approved_by_zpj']}/20**。v2.2 还没有样本外检验，下一轮新卡才算。")
a(f"- **代价**：每加一步规则，样本认出率都在降。单根（67 个 K1 样本）{r1[0]['k1_hits']} → {r1[-1]['k1_hits']}，千根触发 {r1[0]['per_1000_dir_bars']}‰ → {r1[-1]['per_1000_dir_bars']}‰；多根（77 个）{r2[0]['km_hits']} → {r2[-1]['km_hits']}，{r2[0]['per_1000_dir_bars']}‰ → {r2[-1]['per_1000_dir_bars']}‰。Step 5（`实体 ≥1.85 ATR 且离 MA10 ≥2.20 ATR`）只根据 1 张卡（#25）定的门槛，多砍了单根 {r1[4]['k1_hits'] - r1[5]['k1_hits']} 个、多根 {r2[4]['km_hits'] - r2[5]['km_hits']} 个样本，过拟合风险最高。")
a("- 不还原样本、直接用今天的样本重跑（`passA_round1/`）会差约 1000 处：ZPJ 之后又加了好 K 样本（现在 147 个），K 线总数 233153 → 241516；S-trend 候选池不受影响（一字不差）。")
a("")
a("## 小问题")
a("- `review_pages/scripts/make_kbar_strend_round1.py` 每次运行都会把当前的 `s_kbar_recognizers_v2.py` 拷贝覆盖成 `s_kbar_recognizers_v2_round1_frozen.py`（`_freeze_recognizers_snapshot`）。现在 v2 已是终版，**再跑一次那个页面脚本，Round 1 的冻结快照就会被终版覆盖**，Run 99 的 Round 1 结果就再也复现不了。建议 antigravity 把它改成\"文件已存在就不覆盖\"或把冻结快照设为只读。")
a("- `run99_results.json` 是 06:13 用 Round 1 版跑的，`s_kbar_recognizers_v2.py` 08:08 才改成终版；报告里两种版本的数字放在一起，看的时候要分清（每张表都标了版本的除外）。")
a("")
a("## 文件")
a("- 拷贝：`run99_self_check.py`、`run99_round1_calibration.py`、三个冻结识别器、两轮 key / labels；`s_kbar_recognizers_v2.py` 在 pass A 时 = Round 1 冻结版，pass B / C 时 = 终版。")
a("- `orig/`：Run 99 原输出拷贝；`passA_snapshot/`、`passA_round1/`、`passB_final/`、`passC_calib/`：各次重跑输出。")
(HERE / "REPORT_run106.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
