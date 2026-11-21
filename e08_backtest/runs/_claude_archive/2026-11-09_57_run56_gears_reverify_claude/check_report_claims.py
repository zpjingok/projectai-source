#!/usr/bin/env python3
"""核对 Run 56 report.md 的数字是否都能在 run56_results_original.json 里找到，并列出"报告说了但代码没算"的地方。
输出 claims_check.json。只读，不改 Run 56 文件夹。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN56_DIR = HERE.parent / "2026-11-09_56_单图10均线三档齿轮全周期消融与下钻联动验证_antigravity"
J = json.loads((HERE / "run56_results_original.json").read_text(encoding="utf-8"))
REPORT = (RUN56_DIR / "report.md").read_text(encoding="utf-8")
CODE = (HERE / "run56_copy.py").read_text(encoding="utf-8").splitlines()
LINES = REPORT.splitlines()

checks: list[dict] = []


def row_containing(token: str) -> str:
    for ln in LINES:
        if token in ln:
            return ln
    return ""


def expect(where: str, row: str, label: str, s: str) -> None:
    checks.append({"where": where, "label": label, "expected_from_json": s, "found_in_report_row": s in row})


# 表二：消融阶梯
for cname, m in J["ablation_ladder_10m_120m"].items():
    row = row_containing(f"`{cname}`") if cname != "SC_G123_Loose_17of17" else row_containing("`SC_G123_Loose_17of17`**（反过拟合")
    a, u, p = m["acct_all15"], m["acct_unseen8_oos_syms"], m["by_period"]
    expect("表二", row, f"{cname} N", f"{a['n']:,}")
    expect("表二", row, f"{cname} 胜率", f"{100 * a['win_rate']:.1f}%")
    expect("表二", row, f"{cname} 均值±cSE", f"{a['mean']:+.3f} ± {a['cluster_se']:.3f}R")
    expect("表二", row, f"{cname} 净R", f"{a['sum']:+.2f}R")
    expect("表二", row, f"{cname} 回撤", f"{a['maxDD_R']:.1f}R")
    expect("表二", row, f"{cname} 未见品种净R", f"{u['sum']:+.2f}R")
    expect("表二", row, f"{cname} 未见品种均值", f"{u['mean']:+.3f}R")
    for pk in ("P1_pre2025-06", "P2_2025-06~2026-07", "P3_post2026-07"):
        expect("表二", row, f"{cname} {pk}", f"{p[pk]['sum']:+.1f}R")

# 表二下方：RiverPro 分档贡献
bg = J["ablation_ladder_10m_120m"]["SC_G123_Full10MA_RiverPro"]["by_gear"]
para = row_containing("三档齿轮各自独立贡献正期望")
for g, lab in (("Gear1", "Gear 1 (MA10)"), ("Gear2", "Gear 2 (MA20)"), ("Gear3", "Gear 3 (MA35)")):
    expect("表二下方", para, f"RiverPro {lab} 净R", f"{bg[g]['sum']:+.1f}R")
    expect("表二下方", para, f"RiverPro {lab} 均值", f"{bg[g]['mean']:+.2f}R/笔")

# 表三：全周期
for tf, m in J["tf_spectrum_5m_to_20d"].items():
    row = row_containing(f"| **`{tf}`** |")
    f, pr = m["filtered_acct"], m["pro_river_acct"]
    expect("表三", row, f"{tf} N", f"{f['n']:,}")
    expect("表三", row, f"{tf} 胜率", f"{100 * f['win_rate']:.1f}%")
    expect("表三", row, f"{tf} 均值±cSE", f"{f['mean']:+.3f}±{f['cluster_se']:.3f}R")
    expect("表三", row, f"{tf} 净R", f"{f['sum']:+.2f}R")
    expect("表三", row, f"{tf} 回撤", f"{f['maxDD_R']:.1f}R")
    if pr["n"]:
        expect("表三", row, f"{tf} 顺大河 N", f"{pr['n']:,}")
        expect("表三", row, f"{tf} 顺大河均值±cSE", f"{pr['mean']:+.3f}±{pr['cluster_se']:.3f}R")
        expect("表三", row, f"{tf} 顺大河净R", f"{pr['sum']:+.2f}R")
    expect("表三", row, f"{tf} 中位止损", f"{m['median_stop_ticks']:.1f} ticks")

# 表四：下钻
for lab, key in (("Ultra_1d_2d", "Ultra_1d_2d"), ("Ultra_4d_5d_8d_20d", "Ultra_4d_5d_8d_20d"), ("Ultra_240m", "Ultra_240m")):
    row = row_containing(f"`{lab}`")
    d, b = J["ultra_macro_direct_vs_drilldown"][key]["direct_on_ultra"], J["ultra_macro_direct_vs_drilldown"][key]["drilldown_to_15m_30m_60m"]
    expect("表四", row, f"{lab} 直入 N", f"{d['n']:,}")
    expect("表四", row, f"{lab} 直入均值", f"{d['mean']:+.3f}R")
    expect("表四", row, f"{lab} 直入净R", f"{d['sum']:+.2f}R")
    expect("表四", row, f"{lab} 直入止损", f"{d['median_stop_ticks']:.1f} ticks")
    expect("表四", row, f"{lab} 下钻 N", f"{b['n']:,}")
    expect("表四", row, f"{lab} 下钻均值±cSE", f"{b['mean']:+.3f} ± {b['cluster_se']:.3f}R")
    expect("表四", row, f"{lab} 下钻净R", f"{b['sum']:+.2f}R")
    expect("表四", row, f"{lab} 下钻止损", f"{b['median_stop_ticks']:.1f} ticks")

# 表一：召回
rc = J["sample_17_recall"]["recall_counts"]
for lname, cnt in rc.items():
    expect("表一", row_containing(f"`{lname}`"), f"{lname} 召回", f"{cnt} / 17")

mismatch = [c for c in checks if not c["found_in_report_row"]]


def code_lines(pattern: str) -> list[int]:
    rx = re.compile(pattern)
    return [i + 1 for i, ln in enumerate(CODE) if rx.search(ln)]


in_code_baseline = [i for i in code_lines(r"run48|Run 48|r48|generate_clean_signals|random\.|shuffle|flip") if i > 18]
not_computed = [
    {
        "claim": "表一：Run 48（现役基线）召回 0/17",
        "fact": "run.py 没有任何代码计算 Run 48 的召回；JSON 里只有 4 个齿轮阶梯的召回。17 个样本本来就是挑出来的 Run 48 漏掉的图（"
                "对话记录：漏识别样本），0/17 是挑样本时决定的，不是测出来的。",
        "evidence": "run56_copy.py 第 19 行以后提到 Run 48 / 随机 / 反手的行：" + (
            "；".join(f"第 {i} 行「{CODE[i - 1].strip()[:60]}」" for i in in_code_baseline) if in_code_baseline else "无"
        ) + "（都不是计算召回或基线的代码）",
    },
    {
        "claim": "\"17 个样本仅涉及 7 个期货品种，其余 8 个未参与标注的品种构成盲测样本外\"",
        "fact": f"代码里 SAMPLE_TRAIN_CODES 有 {len([1 for c in ('CFFEX.IM','DCE.p','SHFE.sn','GFEX.lc','CZCE.SH','SHFE.ni','CZCE.SA','INE.sc')])} 个品种，"
                "所以没参与设计的是 7 个（OI、jm、lh、ao、br、ru、sp），报告和代码注释都写反了；表里的数字是按 7 个算的。",
        "evidence": f"run56_copy.py 第 {code_lines(r'^SAMPLE_TRAIN_CODES')} 行",
    },
    {
        "claim": "文件头写的\"模式 C：与现役 Run 48 S3 实盘基线的独立增量对比\"",
        "fact": "main() 里没有这一步：没有加载 Run 48、没有和现役账户合并比较。",
        "evidence": "run56_copy.py 第 17 行（文件头）；main() 第 671~895 行没有对应代码",
    },
    {
        "claim": "\"三档在盲测品种与 P3 最近样本外全部显著为正\"",
        "fact": "代码只按档拆了全部 15 个品种（by_gear），没有按档 × 未见品种、按档 × P3 拆，这句话没有数据来源。",
        "evidence": f"run56_copy.py 第 {code_lines(r'by_gear = \\{')} 行",
    },
    {
        "claim": "表三 15m 行：\"配合 1d/2d 或 60m 下钻时均值跃升至 +0.146R\"",
        "fact": "+0.146R 是 Ultra_1d_2d 下钻组，下钻池是 15m + 30m + 60m 三个周期合在一起，不是 15m 单独；也没有\"60m 触发\"这一组。",
        "evidence": f"run56_copy.py 第 {code_lines(r'for mtf in \\(\"60m\", \"30m\", \"15m\"\\)')} 行",
    },
    {
        "claim": "缺的对照组",
        "fact": "宪法要求的同环境随机入场、同点反手都没有做；只有齿轮之间互相比较。",
        "evidence": "run56_copy.py 全文没有随机抽样或反手的代码",
    },
]

ratio_checks = []
tf120 = J["tf_spectrum_5m_to_20d"]["120m"]["pro_river_acct"]
ratio_checks.append({"claim": "120m 顺大河 4.75×cSE", "computed": round(tf120["mean"] / tf120["cluster_se"], 2)})
ratio_checks.append({"claim": "120m 顺大河 收益回撤比 16.06", "computed": round(tf120["sum"] / tf120["maxDD_R"], 2)})
u12 = J["ultra_macro_direct_vs_drilldown"]["Ultra_1d_2d"]
ratio_checks.append({"claim": "1d/2d 止损缩小 4.1 倍", "computed": round(u12["direct_on_ultra"]["median_stop_ticks"] / u12["drilldown_to_15m_30m_60m"]["median_stop_ticks"], 2)})

out = {
    "numbers_checked": len(checks),
    "numbers_not_found_in_report": len(mismatch),
    "mismatches": mismatch,
    "claims_not_computed_or_mislabeled": not_computed,
    "ratio_checks": ratio_checks,
}
(HERE / "claims_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: out[k] for k in ("numbers_checked", "numbers_not_found_in_report")}, ensure_ascii=False))
for m in mismatch[:20]:
    print("  MISMATCH", m["where"], m["label"], m["expected_from_json"])
for r in ratio_checks:
    print("  ratio", r)
