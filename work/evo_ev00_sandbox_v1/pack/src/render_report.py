"""render_report: python3 src/render_report.py <outdir>  -> <outdir>/REPORT.md (numbers only from JSON)."""
import json, os, sys


def main(out):
    c = json.load(open(os.path.join(out, "checks.json")))
    r = json.load(open(os.path.join(out, "results.json")))
    wl = [json.loads(l) for l in open(os.path.join(out, "smoke_trace.jsonl"))]
    md = json.load(open(os.path.join(out, "mutation_diff.json")))
    L = ["# EV00 / 01a 合成接口检查报告（脚本渲染）", "",
         f"- 自报状态：`{c['self_status']}`（最高自报；独立复验与 CLOSE 未签）",
         f"- 来源 ID：{c['source_pass']}/{c['n_source_ids']}；边界 ID：{c['boundary_pass']}/{c['n_boundary_ids']}；子条件：{c['n_sub_ok']}/{c['n_sub_total']}",
         f"- 三视图检查：{c['views_pass']}/{c['views_total']}；接线 ID：{c['wiring_unique']} 唯一 / 种子唯一 {c['wiring_seeds_unique']}；接线变异：{c['wiring_mut_pass']}/{c['wiring_mut_total']}",
         f"- Wilson 人工计数（不计实测）：{c['wilson_pass']}/{c['wilson_total']}；同种子重放一致：{c['replay_same_seed_identical']}；锁域守卫文件系统调用：{c['fs_calls_from_guard']}",
         f"- 失败 ID：{c['failed_ids']}；崩溃：{c['crashes']}", "",
         "## 1 来源与边界 ID 逐项", "", "| ID | 子条件数 | 通过 | 负向变更数 | 科学结论 |", "|---|---|---|---|---|"]
    for g in ("source_ids", "boundary_ids"):
        for k, v in r["cases"][g].items():
            nm = sum(1 for s in v["subs"] if s["expected_reject"])
            L.append(f"| {k} | {v.get('n_sub', 0)} | {v['ok']} | {nm} | {v.get('science', 'NOT_RUN')} |")
    L += ["", "## 2 子条件明细（真值 / 实际 / 误差 / 应拒 / 实拒）", "", "| ID | 子条件 | 真值 | 实际 | 误差 | 应拒因 | 实拒因 | 通过 |", "|---|---|---|---|---|---|---|---|"]
    for g in ("source_ids", "boundary_ids"):
        for k, v in r["cases"][g].items():
            for s in v["subs"]:
                tv = s["truth"].replace("|", "/")[:60]; av = s["actual"].replace("|", "/")[:60]
                L.append(f"| {k} | {s['sub']} | {tv} | {av} | {s['err']:.3g} | {s['expected_reject']} | {s['actual_reject']} | {s['ok']} |")
    L += ["", "## 3 三视图与七表", "", "| 检查 | 通过 |", "|---|---|"]
    for v in r["views"]:
        L.append(f"| {v['check']} | {v['ok']} |")
    L += ["", "## 4 接线 40 ID（8 环境 × 5）", "", "| ID | 路线 | 实际路线 | 行数 | 种子串 | 可交换权重 |", "|---|---|---|---|---|---|"]
    for w in wl:
        L.append(f"| {w['id']} | {w['route']} | {w['route_taken']} | {w['n_rows']} | `{w['seed_str']}` | {w.get('v3a_exchangeable_weight', '-')} |")
    L += ["", "### 接线变异", "", "| 变异 | 应拒 | 实拒 | 通过 |", "|---|---|---|---|"]
    for m in md["wiring_mutations"]:
        L.append(f"| {m['mutation']} | {m['expected_reject']} | {m['actual_reject']} | {m['ok']} |")
    L += ["", "## 5 Wilson（人工计数，绝不计作实测）", "", "| 类型 | k | 下界 | 上界 | 期望 | 实判 | 通过 |", "|---|---|---|---|---|---|---|"]
    for w in r["wilson_manual"]:
        if w["kind"] == "no_vote":
            L.append(f"| 无票:{w['case']} | - | - | - | {w['expected_reject']} | {w['actual_reject']} | {w['ok']} |")
        else:
            L.append(f"| {w['kind']} | {w['k']} | {w['lo']:.10f} | {w['hi']:.10f} | {w['expected']} | {w['vote']} | {w['ok']} |")
    L += ["", "## 6 未运行与边界", "", "- 正式校准（N=2,000）、N=200、20,000 重采、真实行情、模型训练、策略回测：全部 NOT_RUN。",
          "- 科学结论：CALIBRATION_NOT_RUN / MARKET_NOT_TESTED；执行权限：NEXT_NONE。", ""]
    open(os.path.join(out, "REPORT.md"), "w").write("\n".join(L))
    print("rendered", os.path.join(out, "REPORT.md"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "out")
