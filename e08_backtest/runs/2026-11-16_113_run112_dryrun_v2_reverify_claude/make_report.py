"""Write REPORT_run113.md. Every number comes from analysis.json / probe_tamper.json / results.json / Run 112 results.json.
Run analyze_probe.py first (about 2 s). No P&L anywhere.
"""
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
REF_DIR = ROOT / "e08_backtest/runs/2026-11-16_112_D61零盈亏触发笔数与独立事件空跑v2修正_antigravity"

A = json.loads((HERE / "analysis.json").read_text(encoding="utf-8"))
TP = json.loads((HERE / "probe_tamper.json").read_text(encoding="utf-8"))
REP = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
REF = json.loads((REF_DIR / "results.json").read_text(encoding="utf-8"))


def sha12(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]


def n(x):
    return "—" if x is None else f"{x:,}"


def pct(a, b):
    return f"{100.0 * a / b:.1f}%" if b else "—"


L = []
w = L.append

# ---------- derived numbers ----------
rec = A["recount"]
cells = [(v, k, x["match"]) for v, rv in rec.items() for k, x in rv.items()]
n_cells = len(cells)
n_match = sum(1 for c in cells if c[2])
n_var = len(rec)

lt = A["leak_tests"]
tot = A["leak_tests_total"]
pos = Counter()
neg = Counter()
for k, c in lt.items():
    (pos if k.endswith("|pos") else neg).update(c)
N = tot["n"]
pA = tot["leakA_caught"] / tot["leakA_n"]
pB = tot["leakB_caught"] / tot["leakA_n"]
q = 1 - 0.05 ** (1 / N)  # max per-point diff rate still consistent with 0/N at 95%
fA = min(1.0, q / pA) if pA else 1.0
fB = min(1.0, q / pB) if pB else 1.0
neg_nonE5b = sum(c["n"] for k, c in lt.items() if k.endswith("|neg") and not k.startswith("E5b"))
neg_trivial = tot.get("neg_trivial_all_g_le0", 0)

san = A["signal_sanity"]
san_ok = all(s["after_cutoff"] == 0 and s["bad_footprint_order"] == 0 for s in san.values())
eid_ok = {v: san[v]["n_event_id_H20"] == rec[v]["total"]["mine_sig_a20_u20_a48_u48_weeks"][1] for v in san}
mod_nonzero = {v: {k: c for k, c in s["s_bar_close_mod_900"].items() if not k.endswith(":0")} for v, s in san.items()}
mod_ok = all(not d for d in mod_nonzero.values())

dep_ref = REF["verified_dependency_hashes"]
mods = A["module_origins"]

e5 = rec["E5b_H25_WithM6"]["val_30m_1d"]
e5m = e5["mine_sig_a20_u20_a48_u48_weeks"]
e5mid = rec["E5b_H25_WithM6"]["mid_val"]["mine_sig_a20_u20_a48_u48_weeks"]
mix = A["E5b_val_30m_1d_mix"]
tamp = REF["stratified_tamper_and_lookahead_check"]

# ---------- header ----------
w("# Run 113 · 复验 Run 112 零盈亏空跑 v2（只读，不算盈亏）")
w("")
w(f"> Claude 2026-11-16。不是回测：只数笔数和事件，不算盈亏，`Val_Look_Count` 不变（仍 0）。"
  f"被核对：Run 112 脚本 `run112_dryrun_counts_v2.py` `{A['hash']['script_copy']}`、结果 `results.json` `{A['hash']['ref_results']}`；"
  f"数据截点 `{REF['data_cutoff']}`（与 Run 112 同一个）。本文数字全部由 `make_report.py` 从 `analysis.json`、`probe_tamper.json`、`results.json` 读出。"
  f"本 run 跑前没写 PLAN.md；判据沿用 Claude Run 111 审查（`claude_session_logs/2026-11-16_run111-dryrun-review.md`）定的三条：一字不差复现、篡改 0 差、埋的错要抓得到。")
w("")

# ---------- conclusion ----------
w("## 结论：Run 112 通过，可以进入下一步（写正式盈亏脚本、只在设计段调通）")
w(f"- **一字不差复现**：逐字节拷贝的脚本重跑，`results.json` 除耗时外与 Run 112 完全相同：{A['repro_equal_ref_except_elapsed']}；"
  f"加了探针的副本也相同：{A['probe_equal_ref_except_elapsed']}（探针没改检测和去重逻辑）。")
w(f"- **去重独立重算**：用另写的去重函数在全部信号上重算，{n_var} 个变体 × 5 个口径 = {n_cells} 格，和 Run 112 一致 {n_match}/{n_cells}"
  f"（每格比 笔数、H20/H48 × anchor/union 事件数、日历周数中 Run 112 报了的那些）。")
w(f"- **主判准 `E5b_H25_WithM6` × 检验段 30m~1d**：{n(e5m[0])} 笔，H20 事件 {n(e5m[1])}（anchor）/ {n(e5m[2])}（union），"
  f"H48 事件 {n(e5m[3])} / {n(e5m[4])}，{n(e5m[5])} 个日历周。最保守的 H48 union 也有 {n(e5m[4])} 个事件，远超 30。")
w(f"- **篡改测试成立**：{N} 个点把 t > J 全改成极端值，真管线判决不变 {tot['tamper_same']}/{N}。")
w(f"- **要改的一处（不影响 Run 112 结论）**：Run 112 报的\"埋错探针 {tamp['lookahead_probe_caught']}/{tamp['tested_points']}\"是个玩具探针"
  f"（只看 close[J+1] 比 close[J]，篡改方向本来就是照它选的），必然全抓，说明不了篡改测试对真管线有多灵。"
  f"我把错埋进真管线再测：A 类（拿 J+1 的数据做 J 的判决）抓到 {tot['leakA_caught']}/{N}，B 类（J 的收盘价换成 J+1 的）抓到 {tot['leakB_caught']}/{N}。"
  f"按 0/{N} 反推（95%）：若真有 A 类偷看，最多只可能藏在 {fA:.1%} 的点上；B 类最多 {fB:.1%}。普遍性偷看可以排除，零星个别点排除不了。")
w(f"- **负例几乎没有检出力**：100 个非信号点上 A 类抓到 {neg['leakA_caught']}/{neg['n']}，B 类 {neg['leakB_caught']}/{neg['n']}；"
  f"非 E5b 的 {neg_nonE5b} 个负例里 {neg_trivial} 个是三对固定均线全部\"快线不在顺势一侧\"（g ≤ 0），一眼就不会触发。")
w("")

# ---------- 1 repro ----------
w("## 1. 复现")
w("| 项 | Run 112 原跑 | Run 113 逐字节重跑 | Run 113 探针副本 |")
w("|---|---|---|---|")
w(f"| 脚本 sha256[:12] | `{A['hash']['script_copy']}` | `{sha12(HERE / 'run112_dryrun_counts_v2.py')}` | `{sha12(HERE / 'probe_run112_instrumented.py')}`（由 `make_probe_copy.py` 生成，三处只加不改） |")
w(f"| 结果与原跑相同（去掉耗时） | — | {A['repro_equal_ref_except_elapsed']} | {A['probe_equal_ref_except_elapsed']} |")
w(f"| 耗时 s | {A['elapsed']['ref']} | {A['elapsed']['repro']} | {A['elapsed']['probe']} |")
w(f"| 篡改差异 / 玩具探针抓获 | {tamp['tamper_differences']} / {tamp['lookahead_probe_caught']} | "
  f"{REP['stratified_tamper_and_lookahead_check']['tamper_differences']} / {REP['stratified_tamper_and_lookahead_check']['lookahead_probe_caught']} | 同左（结果文件相同） |")
w(f"| 去重合成单测 | all_passed = {REF['dedup_unit_tests']['all_passed']} | all_passed = {REP['dedup_unit_tests']['all_passed']} | 同左 |")
w("")

# ---------- 2 recount ----------
w("## 2. 去重独立重算（检验段 30m~1d，主判准口径）")
w("anchor = 只和本组第一笔的足迹比、不链式合并；union = 足迹重叠就并（会一路链下去）。")
w("")
w("| 变体 | 笔数 | H20 anchor | H20 union | H48 anchor | H48 union | 日历周 | 与 Run 112 一致 |")
w("|---|---|---|---|---|---|---|---|")
for v, rv in rec.items():
    m = rv["val_30m_1d"]["mine_sig_a20_u20_a48_u48_weeks"]
    w(f"| `{v}` | {n(m[0])} | {n(m[1])} | {n(m[2])} | {n(m[3])} | {n(m[4])} | {n(m[5])} | {rv['val_30m_1d']['match']} |")
w("")
w(f"其余 4 个口径（全部 / Mid 30m~120m 检验段 / Small 重 6 品种 / Small 轻 9 品种）同样全部一致；合计 {n_match}/{n_cells}。")
w("")
w(f"**anchor 和 union 差得多（对 cSE 的有效样本量有影响）**：E5b 检验段 30m~1d 从 H20 anchor {n(e5m[1])} 到 H48 union {n(e5m[4])}（{pct(e5m[4], e5m[1])}）；"
  f"union H20 最大一团 {e5['union20_max_cluster']} 笔、union H48 最大一团 {e5['union48_max_cluster']} 笔，"
  f"{e5['union20_share_in_clusters_ge10']:.1%} 的笔落在 ≥10 笔的 union H20 团里。Mid 检验段：{n(e5mid[1])} → {n(e5mid[4])}。"
  f"E2 / E3 / E4 几乎不受口径影响（笔少、不扎堆）；E4 Mid 检验段不论哪种口径都是 "
  f"{n(rec['E4_V2_WithKBar']['mid_val']['mine_sig_a20_u20_a48_u48_weeks'][1])} 个事件（< 30，\"不够判断\"）。")
w("")

# ---------- 3 per-signal ----------
w("## 3. 逐笔检查（全部 9 个变体）")
w(f"- 截点之后的信号：{sum(s['after_cutoff'] for s in san.values())}；足迹顺序不对（收盘 < H20 终点 ≤ H48 终点 不成立）：{sum(s['bad_footprint_order'] for s in san.values())}。全部正常：{san_ok}。")
w(f"- 每笔带的 `event_id_H20` 去重后个数 = 独立重算的 H20 anchor 事件数：{all(eid_ok.values())}。")
w(f"- s60m / s120m 收盘时刻都落在 15 分钟格上（`close_ts % 900 == 0`）：{mod_ok}。注意这一条分不出 `+0` 和 `+900`（两者都是 900 的倍数）；"
  "`+900` 是读代码确认的（`run112_dryrun_counts_v2.py` 第 126~135 行，s60m / s120m 偏移 900 s），不是这条检查证明的。")
w("")

# ---------- 4 tamper ----------
w("## 4. 篡改测试 + 真管线埋错")
w("- **篡改**：J 之后所有 K 改成极端价（往原 J+1 走势的反方向砸），重算 J 点的判决（检测器 + 触发线对 + 背景层数）。不变 = 没偷看。")
w("- **A 类埋错**：在 J+1 上做判决（等于拿到了 J+1 那根 K），比较原数据和篡改数据。变了 = 篡改测试能抓到这种错。")
w("- **B 类埋错**：把 J 的收盘价换成 J+1 的（高低价跟着撑开），再在 J 上判决，同样比较。")
w("")
w("| 变体 | 正/负例 | 点数 | 篡改后不变 | A 类抓到 | B 类抓到 | 负例里\"一眼不触发\" |")
w("|---|---|---|---|---|---|---|")
for k, c in lt.items():
    v, s = k.split("|")
    w(f"| `{v}` | {'正' if s == 'pos' else '负'} | {c['n']} | {c['tamper_same']} | {c.get('leakA_caught', 0)} | {c.get('leakB_caught', 0)} | "
      f"{c.get('neg_trivial_all_g_le0', 0) if s == 'neg' and not v.startswith('E5b') else '—'} |")
w(f"| **合计** | | {N} | {tot['tamper_same']} | {tot['leakA_caught']} | {tot['leakB_caught']} | {neg_trivial}/{neg_nonE5b} |")
w("")
w(f"- 正例：A {pos['leakA_caught']}/{pos['n']}、B {pos['leakB_caught']}/{pos['n']}；负例：A {neg['leakA_caught']}/{neg['n']}、B {neg['leakB_caught']}/{neg['n']}。")
w(f"- 怎么读（计算）：真管线每点被抓概率 A ≈ {pA:.1%}、B ≈ {pB:.1%}。0/{N} 在 95% 下允许的每点差异率上限 {q:.2%}，"
  f"除以抓获率 → A 类偷看最多藏在 {fA:.1%} 的点上，B 类最多 {fB:.1%}。所以\"0 差\"排除的是普遍性偷看，不是\"一个点都没有\"。")
w("- 为什么抓得少（推测）：判决要过很多道门，J+1 一根 K 变极端，大多数点照样不触发或照样触发；负例尤其如此，几乎都是\"差得远\"的点。")
w("- E5b 负例没算\"一眼不触发\"（它的载体对和三对固定均线不同，探针里跳过了）。")
w("")

# ---------- 5 modules ----------
w("## 5. 模块来源（防同名文件顶替）")
w("| 模块 | 实际加载的文件 | sha256[:12] | Run 112 启动断言的哈希 | 一致 |")
w("|---|---|---|---|---|")
for k, m in mods.items():
    f = m["file"]
    rel = str(Path(f).resolve().relative_to(ROOT)) if f else None
    exp = dep_ref.get(rel) if rel else None
    ok = (m["sha12"] == exp) if exp else None
    w(f"| `{k}` | {'`' + rel + '`' if rel else '不在 sys.modules'} | {'`' + m['sha12'] + '`' if m['sha12'] else '—'} | {'`' + exp + '`' if exp else '—'} | {ok if ok is not None else '—'} |")
r87_rel = "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
w(f"\n`r87` 不在 `sys.modules` 是正常的：脚本第 91~95 行用 `spec_from_file_location` 按绝对路径加载 Run 87 `run.py`，不登记模块名；"
  f"该文件启动时已断言哈希 `{dep_ref.get(r87_rel)}`。`r87_core` 是 `r87.core`，即 `core_v1/__init__.py`。")
w("")

# ---------- 6 E5b mix ----------
w("## 6. E5b 检验段 30m~1d 的构成（给正式回测的配对随机对照用）")
tf_tot = sum(mix["by_tf"].values())
w(f"- 共 {n(tf_tot)} 笔，最早一笔收盘 {mix['first_close'][:10]}；多 / 空 = {n(mix['by_side'].get('1', 0))} / {n(mix['by_side'].get('-1', 0))}；{len(mix['by_sym'])} 个品种。")
w("- 周期：" + "、".join(f"{k} {n(c)}（{pct(c, tf_tot)}）" for k, c in mix["by_tf"].items()))
w("- 载体对：" + "、".join(f"{k} {n(c)}（{pct(c, tf_tot)}）" for k, c in sorted(mix["by_pair"].items(), key=lambda x: -x[1])))
w("- 品种：" + "、".join(f"{k} {n(c)}" for k, c in sorted(mix["by_sym"].items(), key=lambda x: -x[1])))
w("")

# ---------- 7 next ----------
w("## 7. 给正式脚本的建议（不阻塞）")
w("1. 埋错对照换成\"真管线埋错\"（本 run 的 A / B 两类），报抓获率和\"最多能藏在几成点上\"；玩具探针可留但不当证据。负例改抽\"差一点就触发\"的点（过了大部分门），否则负例那一半没检出力。")
w(f"2. 事件口径：主报 H20 anchor（方案原定），加一行 H48 union 作保守敏感性（E5b 检验段 {n(e5m[1])} → {n(e5m[4])}）；cSE 两种都算，看 z 变多少。")
w("3. 随机对照按第 6 节的 品种 × 周期 × 载体对 × 方向（再加季度）配，笔数一致。")
w("")
w("## 本 run 没查的")
w("- 检测器本身对不对（只证明了可复现、不偷看）；E4 独立冷却的代码逻辑没逐行看，只核了笔数复现；想法池 #20 / #21 的基础频率只随结果文件一起复现，没独立重算。")
w("")

# ---------- files ----------
w("## 文件（本文件夹）")
for fn, what in [
    ("run112_dryrun_counts_v2.py", "Run 112 脚本逐字节拷贝"),
    ("results.json", "逐字节重跑输出"),
    ("repro_stdout.txt", "重跑日志"),
    ("make_probe_copy.py", "生成探针副本（只加：模块来源、真管线埋错、导出信号）"),
    ("probe_run112_instrumented.py", "探针副本"),
    ("probe_results.json", "探针副本输出（应与原跑相同）"),
    ("probe_signals.json.gz", "全部信号逐笔（含 event_id_H20）"),
    ("probe_tamper.json", "200 点篡改 / 埋错记录 + 模块来源"),
    ("probe_stdout.txt", "探针日志"),
    ("analyze_probe.py", "独立重算与汇总 → analysis.json（约 2 s）"),
    ("analysis.json", "本报告的数据源"),
    ("make_report.py", "生成本报告"),
]:
    p = HERE / fn
    w(f"- `{fn}` `{sha12(p) if p.exists() else '缺'}`：{what}")

(HERE / "REPORT_run113.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("wrote REPORT_run113.md", len(L), "lines")
