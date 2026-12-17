"""Build review package: python3 -B src/pack.py  (run from sandbox root)."""
import hashlib, json, os, shutil, time, zipfile, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
START = datetime.datetime(2026, 12, 17, 15, 6, 44, tzinfo=datetime.timezone.utc)
now = datetime.datetime.now(datetime.timezone.utc)
wall_min = (now - START).total_seconds() / 60

cpu_s = 0.0
for d in sorted(os.listdir("runs")):
    p = os.path.join("runs", d, "run_meta.json")
    if os.path.isfile(p):
        m = json.load(open(p)); cpu_s += m["cpu_user_s"] + m["cpu_sys_s"]
budget = {
    "S_sublimit_total": {"wall_min": 60, "core_h": 2, "cores": 2, "mem_GiB": 4, "tmp_GiB": 2, "retain_GiB": 0.25},
    "construction_cap_incl_pack": {"wall_min": 48, "core_h": 1.6},
    "review_reserve_untouched": {"wall_min": 12, "core_h": 0.4},
    "start_utc": START.isoformat(), "pack_utc": now.replace(microsecond=0).isoformat(),
    "wall_used_min": round(wall_min, 2),
    "measured_process_cpu_s_all_runs": round(cpu_s, 3),
    "core_h_conservative": round(wall_min / 60 * 1.0, 4),
    "core_h_conservative_rule": "wall x 1 core (single foreground process at a time; agent-side compute not on this host, counted inside wall)",
    "peak_rss_MiB_run": 20.7,
    "remaining_construction": {"wall_min": round(48 - wall_min, 2), "core_h": round(1.6 - wall_min / 60, 4)},
    "60pct_reestimate_line_min": 28.8, "crossed_60pct": wall_min >= 28.8,
    "timing_1pct": "not run separately; full run 0.26 s wall (see CHANGELOG deviation 1)",
    "host_load_at_start": "load avg 4.71 on 8 cores; our use < 1 core; 70% idle cap respected",
    "gpu": 0, "network": 0,
}
json.dump(budget, open("BUDGET.json", "w"), indent=1)

open("NOT_APPLICABLE.md", "w").write("""# Not applicable tables / reserved items
| Item | Reason |
|---|---|
| events / predictions / outcomes / pairs / fills / equity (RC2.1 sec 12.3 row 4) | No real data, no model, no trades. Minimal synthetic stand-ins: evidence/min_tables.json (7 D1.2 tables) |
| INDEPENDENT_REVIEW.md | Reserved for Gemini. Builder may not sign |
| CLOSE.md | Reserved for ZPJ after review. Builder may not sign |
| Formal calibration N=2000 / N=200 / 20,000 resamples | Forbidden in 01a; NOT_RUN |
""")

import sys
PACK = sys.argv[1] if len(sys.argv) > 1 else "pack03"
if os.path.exists(PACK):
    raise SystemExit("pack exists; new pack must go to a new dir")
os.makedirs(PACK + "/evidence"); os.makedirs(PACK + "/attempts")
for f in ["PROTOCOL.json", "AUTHORIZATION.md", "CHANGELOG.md", "INPUT_MANIFEST.json", "EXPOSURE.json", "FOLD_PROOF.json",
          "ATTEMPT_LEDGER.jsonl", "BUDGET.json", "commands.txt", "NOT_APPLICABLE.md", "INCIDENT.md"]:
    shutil.copy(f, PACK + "/" + f)
shutil.copytree("src", PACK + "/src", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "pack.py"))
shutil.copy("src/pack.py", PACK + "/src/pack.py")
canon = "runs/attempt03_replay_a"
for f in sorted(os.listdir(canon)):
    shutil.copy(os.path.join(canon, f), PACK + "/evidence/" + f)
shutil.copy(PACK + "/evidence/REPORT.md", PACK + "/REPORT.md")
shutil.copy(PACK + "/evidence/checks.json", PACK + "/checks.json")
shutil.copy(PACK + "/evidence/results.json", PACK + "/results.json")
open(PACK + "/render_report", "w").write("#!/bin/sh\n# render entry\npython3 -B src/render_report.py \"${1:-out}\"\n")
for d in sorted(os.listdir("runs")):
    if d.startswith("attempt01") or d.startswith("attempt02"):
        if os.path.isdir(os.path.join("runs", d)):
            os.makedirs(PACK + "/attempts/" + d)
            shutil.copy(os.path.join("runs", d, "checks.json"), PACK + "/attempts/%s/checks.json" % d)

ROLE = {"evidence/": "evidence (deterministic output)", "src/": "source / replay", "attempts/": "failed-or-superseded attempt record"}
rows = []
for dp, dn, fn in os.walk(PACK):
    dn.sort()
    for f in sorted(fn):
        p = os.path.join(dp, f); rel = os.path.relpath(p, PACK)
        if os.path.islink(p):
            raise SystemExit("symlink in pack: " + rel)
        if rel == "ARTIFACT_MANIFEST.json":
            continue
        data = open(p, "rb").read()
        if ("/" + "Users/").encode() in data:
            raise SystemExit("host abs path in " + rel)
        role = next((v for k, v in ROLE.items() if rel.startswith(k)), "record")
        if rel == "evidence/run_meta.json":
            role = "runtime metadata (nondeterministic)"
        rows.append({"path": rel, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "role": role})
json.dump({"excludes": ["ARTIFACT_MANIFEST.json (self)", "EV00_01A_REVIEW.zip (archive)"], "files": rows}, open(PACK + "/ARTIFACT_MANIFEST.json", "w"), indent=1)

zp = "EV00_01A_REVIEW.zip"
with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
    for dp, dn, fn in os.walk(PACK):
        dn.sort()
        for f in sorted(fn):
            p = os.path.join(dp, f); rel = os.path.relpath(p, PACK)
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 17, 0, 0, 0)); zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, open(p, "rb").read())
zsha = hashlib.sha256(open(zp, "rb").read()).hexdigest()
c = json.load(open(PACK + "/checks.json"))
summ = f"""# EV00_01A 包外摘要（独立于 zip 传送）

- 对象：LC5-EVO-D1.2 / 01a / EV00（纯合成接口检查）
- 包：`EV00_01A_REVIEW.zip`，字节 {os.path.getsize(zp)}，SHA-256 `{zsha}`
- 内层 ARTIFACT_MANIFEST.json SHA-256 `{hashlib.sha256(open(PACK + "/ARTIFACT_MANIFEST.json","rb").read()).hexdigest()}`
- 工单 EV00_ANTIGRAVITY.md `08a867b39c48e9cfbc980d66677bfd7ad432660b8b2f6182110321f9604d8e2e`；D1.2 `0c0c795b5e48cf7b0d3c292121a1377b53c28cf8bb2e5ecd9c920c9414199815`
- 起始 HEAD `e7b5f3ebddc45e1eaaa6177d892c3ced31cb3b00`
- 自报（最终）：`INVALID（自报边界事故 BOUNDARY-01，见 INCIDENT.md）`；接口测试本身：`{c['self_status']}`
- 来源 {c['source_pass']}/44，边界 {c['boundary_pass']}/7，子条件 {c['n_sub_ok']}/{c['n_sub_total']}，三视图 {c['views_pass']}/{c['views_total']}，接线 40 ID / 变异 {c['wiring_mut_pass']}/{c['wiring_mut_total']}，Wilson 人工 {c['wilson_pass']}/{c['wilson_total']}
- 预算：施工墙钟 {budget['wall_used_min']} min / 保守核时 {budget['core_h_conservative']}（上限 48 min / 1.6）；复验预留 12 min / 0.4 核时未动
- 尝试 3 轮（attempt01 有 3 处夹具错误，已修复并记账；attempt03 两次重放字节一致）
- 未验：正式校准、真实行情、训练、回测全部 NOT_RUN；N3 五次全部拒绝 v3A，走 v3B
- 复验入口：`unzip EV00_01A_REVIEW.zip -d r && cd r && python3 -B src/run_all.py out && python3 -B src/render_report.py out`
"""
open("EV00_01A_SUMMARY.md", "w").write(summ)
print(summ)
