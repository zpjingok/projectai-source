"""Reproduce the S2-M5M10 v1 rule audit from the two frozen inputs."""
from __future__ import annotations
import csv, json, math, sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "engine_snapshot"))
import process_rule_engine as engine
from quality import research_admission

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

data = read(HERE / "inputs" / "D-001.json")
batch = read(HERE / "inputs" / "reviewed-matches.json")
rule = read(HERE / "rules" / "s2-m5m10-ma5-pullback-ma10-v1.json")
engine.validate_rule(rule)
bars = data["bars"]
closes = [float(b["close"]) for b in bars]

def sma(i, n):
    if i + 1 < n: return None
    return sum(closes[i + 1 - n:i + 1]) / n

def slope(i, n):
    a, b = sma(i, n), sma(i - 1, n)
    return None if a is None or b is None else a - b

rows = []
for i, bar in enumerate(bars):
    row = {"index": i, "time": bar.get("time"), "source_time": bar.get("source_time"),
           "open": bar.get("open"), "high": bar.get("high"), "low": bar.get("low"), "close": bar.get("close"),
           "ma5": sma(i, 5), "ma10": sma(i, 10), "ma35": sma(i, 35),
           "slope5": slope(i, 5), "slope10": slope(i, 10), "slope35": slope(i, 35),
           "warmup_sufficient_source": bar.get("warmup_sufficient"),
           "bar_end_source": bar.get("bar_end"), "available_at_source": bar.get("available_at")}
    rows.append(row)
with (HERE / "measurements" / "causal-bar-measurements.csv").open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

run = batch["matching_evidence"]["runs"][0]
feedback = {x["match_id"]: x for x in run["latest_feedback"]}
old_rule = batch["matching_evidence"]["rules"][0]
case_rows = []
for match in run["matches"]:
    idx = int(match["signal_index"]); direction = match["direction"]; sign = 1 if direction == "long" else -1
    stages = {s["id"]: s["box"] for s in match["process_stages"]}
    tr, pb, rs = stages["trend"], stages["pullback"], stages["resume"]
    def all_ok(a, z, fn): return all(fn(j) for j in range(a, z + 1))
    old_t = all_ok(tr["start_index"], tr["end_index"], lambda j: slope(j,5) is not None and sign*slope(j,5)>0 and sign*slope(j,35)>0)
    old_p = all_ok(pb["start_index"], pb["end_index"], lambda j: slope(j,5) is not None and sign*slope(j,5)<=0 and sign*slope(j,35)>0)
    old_r = all_ok(rs["start_index"], rs["end_index"], lambda j: slope(j,5) is not None and sign*slope(j,5)>0 and sign*slope(j,35)>0)
    new_t = all_ok(tr["start_index"], tr["end_index"], lambda j: slope(j,5) is not None and sign*slope(j,5)>0 and sign*slope(j,10)>0)
    new_p = all_ok(pb["start_index"], pb["end_index"], lambda j: slope(j,5) is not None and sign*slope(j,5)<=0 and sign*slope(j,10)>0)
    new_r = all_ok(rs["start_index"], rs["end_index"], lambda j: slope(j,5) is not None and sign*slope(j,5)>0 and sign*slope(j,10)>0)
    fb = feedback[match["match_id"]]
    case_rows.append({"match_id": match["match_id"], "signal_index": idx, "signal_time": match.get("signal_source_time"),
      "direction": direction, "user_box": "未提供/不以机器阶段框代替", "user_pattern_fit": fb.get("pattern_fit"), "user_outcome": fb.get("outcome"),
      "old_trend_ok": old_t, "old_pullback_ok": old_p, "old_resume_ok": old_r,
      "new_trend_ok_same_window": new_t, "new_pullback_ok_same_window": new_p, "new_resume_ok_same_window": new_r,
      "new_rule_same_signal_shape_only": new_t and new_p and new_r,
      "trend_indices": f"{tr['start_index']}-{tr['end_index']}", "pullback_indices": f"{pb['start_index']}-{pb['end_index']}", "resume_index": rs["end_index"],
      "slope10_signal": slope(idx,10), "pullback_slope10_negative_bars": sum(1 for j in range(pb['start_index'],pb['end_index']+1) if sign*slope(j,10)<=0),
      "signal_close_change": closes[idx]-closes[idx-1] if idx else None})
with (HERE / "measurements" / "reviewed-signal-comparison.csv").open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(case_rows[0])); w.writeheader(); w.writerows(case_rows)

# Run the frozen research engine with the rule's actual quality gate and unchanged source rows.
diag = engine.new_diagnostics(len(bars))
admission = research_admission(data)
if not admission["allowed"]: raise RuntimeError(f"frozen dataset not admitted: {admission}")
matches, errors = engine.scan_dataset(rule, data, diagnostics=diag, quality_context={"admitted": True})
engine_signal_keys = {(m["direction"], int(m["signal_index"])) for m in matches}
for case in case_rows:
    case["new_rule_engine_signal_at_same_index"] = (case["direction"], int(case["signal_index"])) in engine_signal_keys
with (HERE / "measurements" / "reviewed-signal-comparison.csv").open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(case_rows[0])); w.writeheader(); w.writerows(case_rows)
report = {"engine_version": engine.ENGINE_VERSION, "rule_id": rule["rule_id"], "rule_version": rule["version"],
          "dataset_id": data.get("dataset_id"), "bars": len(bars), "quality_gate": rule["quality"],
          "source_rows_with_warmup_true": sum(b.get("warmup_sufficient") is True for b in bars),
          "source_rows_with_warmup_missing_or_unknown": sum(b.get("warmup_sufficient") is not True and b.get("warmup_sufficient") is not False for b in bars),
          "bar_end_available_at_missing_count": sum(b.get("bar_end") is None or b.get("available_at") is None for b in bars),
          "admission": admission, "diagnostics": diag, "matches": matches, "errors": errors}
(HERE / "validation" / "isolated-engine-scan.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

# Causal prefix check for the reviewed M13 signal: no row after confirmation is supplied.
m13 = next(x for x in case_rows if x["match_id"] == "M-000013")
prefix = bars[:m13["signal_index"] + 1]
prefix_dataset = {**data, "bars": prefix}
prefix_diag = engine.new_diagnostics(len(prefix))
prefix_matches, prefix_errors = engine.scan_dataset(rule, prefix_dataset, diagnostics=prefix_diag, quality_context={"admitted": True})
prefix_native = next((m for m in prefix_matches if m["direction"] == "long" and int(m["signal_index"]) == m13["signal_index"]), None)
prefix_closes = [float(b["close"]) for b in prefix]
def prefix_sma(i, n):
    if i + 1 < n: return None
    return sum(prefix_closes[i + 1 - n:i + 1]) / n
def prefix_slope(i, n):
    a, b = prefix_sma(i,n), prefix_sma(i-1,n)
    return None if a is None or b is None else a-b
def stage_check(seq, period, op):
    vals=[]
    for i in seq:
        v=prefix_slope(i,period)
        if v is None: return False
        vals.append(v)
    return all(op(v) for v in vals)
sgn = 1
prefix_m13 = {"bars_supplied_through_signal_index": len(prefix)-1, "signal_index": m13["signal_index"],
  "no_future_bars_supplied": len(prefix)==m13["signal_index"]+1,
  "trend_ma5_ma10_positive": stage_check(range(250,253),5,lambda x:x>0) and stage_check(range(250,253),10,lambda x:x>0),
  "pullback_ma5_nonpositive_ma10_positive": stage_check(range(253,256),5,lambda x:x<=0) and stage_check(range(253,256),10,lambda x:x>0),
  "resume_ma5_ma10_positive": stage_check([256],5,lambda x:x>0) and stage_check([256],10,lambda x:x>0),
  "native_engine_emits_signal_at_256": prefix_native is not None,
  "native_engine_stage_ranges": [{"id":s["id"],"start_index":s["box"]["start_index"],"end_index":s["box"]["end_index"]} for s in (prefix_native or {}).get("process_stages",[])],
  "native_engine_errors": prefix_errors, "native_engine_diagnostics": prefix_diag,
  "slope5_250_256": [prefix_slope(i,5) for i in range(250,257)], "slope10_250_256": [prefix_slope(i,10) for i in range(250,257)],
  "ma5_minus_ma10_250_256": [prefix_sma(i,5)-prefix_sma(i,10) for i in range(250,257)]}
full_m13 = next(m for m in matches if m["direction"] == "long" and int(m["signal_index"]) == m13["signal_index"])
full_ranges = [(s["id"],s["box"]["start_index"],s["box"]["end_index"]) for s in full_m13["process_stages"]]
prefix_ranges = [(s["id"],s["box"]["start_index"],s["box"]["end_index"]) for s in (prefix_native or {}).get("process_stages",[])]
prefix_m13["prefix_vs_full_same_stages"] = prefix_native is not None and not prefix_errors and prefix_ranges == full_ranges
assert prefix_m13["prefix_vs_full_same_stages"], "native prefix/full scan stage mismatch"
(HERE / "validation" / "m13-causal-prefix.json").write_text(json.dumps(prefix_m13,ensure_ascii=False,indent=2),encoding="utf-8")

# Human-readable seven-case reconciliation; machine frames are not user-drawn boxes.
with (HERE / "validation" / "7-case-reconciliation.md").open("w",encoding="utf-8") as f:
    f.write("| ID | 时点/方向 | 旧规则三段 | 新规则同区间三段 | 复算形态 | 引擎扫到原signal | 用户形态反馈 | 用户走势标签 |\n|---|---|---|---|---|---|---|---|\n")
    for x in case_rows:
        old="/".join("过" if x[k] else "未过" for k in ("old_trend_ok","old_pullback_ok","old_resume_ok"))
        new="/".join("过" if x[k] else "未过" for k in ("new_trend_ok_same_window","new_pullback_ok_same_window","new_resume_ok_same_window"))
        f.write(f"| {x['match_id']} | {x['signal_time']} {x['direction']} | {old} | {new} | {'满足' if x['new_rule_same_signal_shape_only'] else '不满足'} | {'是' if x['new_rule_engine_signal_at_same_index'] else '否'} | {x['user_pattern_fit']} | {x['user_outcome']} |\n")
    f.write("\n说明：阶段边界取冻结机器匹配的阶段框，只用于同一 signal 复算；它们不是用户手绘框。`pending` 保持待定。\n")

# Dependency-free SVG: only completed bars through M13 signal, with stage shading.
start,end=241,256
W,H=1120,620; left,right,top,bottom=82,30,50,80
subset=bars[start:end+1]
lo=min(float(x["low"]) for x in subset); hi=max(float(x["high"]) for x in subset); pad=(hi-lo)*0.08; lo-=pad; hi+=pad
def xx(i): return left+(i-start)*(W-left-right)/(end-start)
def yy(v): return top+(hi-v)*(H-top-bottom)/(hi-lo)
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', '<rect width="100%" height="100%" fill="white"/>', '<style>text{font-family:Microsoft YaHei,sans-serif;fill:#202b3a}.grid{stroke:#e5eaf0}.ma5{fill:none;stroke:#3699B5;stroke-width:3}.ma10{fill:none;stroke:#000000;stroke-width:3}.wick{stroke:#425466;stroke-width:1.4}.body{stroke:#425466;stroke-width:1}</style>', '<text x="82" y="28" font-size="19" font-weight="bold">M13｜完成柱上的 MA5 / MA10 阶段示意（截至信号柱）</text>']
for tick in range(5):
    v=lo+(hi-lo)*tick/4; y=yy(v); svg.append(f'<line class="grid" x1="{left}" y1="{y:.1f}" x2="{W-right}" y2="{y:.1f}"/><text x="8" y="{y+5:.1f}" font-size="12">{v:.1f}</text>')
for a,z,color,label in [(250,252,"#e8f3ed","趋势 3 根"),(253,255,"#fff2dc","调整 3 根"),(256,256,"#e6edff","恢复 1 根")]:
    x1,x2=xx(a)-12,xx(z)+12; svg.append(f'<rect x="{x1:.1f}" y="{top}" width="{max(20,x2-x1):.1f}" height="{H-top-bottom}" fill="{color}" opacity="0.78"/><text x="{(x1+x2)/2:.1f}" y="{top+18}" text-anchor="middle" font-size="12">{label}</text>')
for i,b in enumerate(subset,start):
    x=xx(i); o,h,l,c=map(float,(b["open"],b["high"],b["low"],b["close"]))
    svg.append(f'<line class="wick" x1="{x:.1f}" y1="{yy(h):.1f}" x2="{x:.1f}" y2="{yy(l):.1f}"/>')
    y1,y2=sorted((yy(o),yy(c))); svg.append(f'<rect class="body" x="{x-5:.1f}" y="{y1:.1f}" width="10" height="{max(1,y2-y1):.1f}" fill="{"#df6b5b" if c>=o else "#6f91b5"}"/>')
for n,cls in [(5,"ma5"),(10,"ma10")]:
    pts=[]
    for i in range(start,end+1): pts.append(f"{xx(i):.1f},{yy(sum(closes[i+1-n:i+1])/n):.1f}")
    svg.append(f'<polyline class="{cls}" points="{" ".join(pts)}"/>')
for i in (start,250,253,256):
    anchor="end" if i==256 else "middle"
    svg.append(f'<text x="{xx(i):.1f}" y="{H-bottom+24}" text-anchor="{anchor}" font-size="11">{bars[i].get("source_time","")[:10]}</text>')
svg.extend(['<line x1="870" y1="32" x2="902" y2="32" class="ma5"/><text x="908" y="37" font-size="13">MA5</text>','<line x1="968" y1="32" x2="1000" y2="32" class="ma10"/><text x="1006" y="37" font-size="13">MA10</text>', '<text x="82" y="590" font-size="12">阶段阴影仅标注冻结 M13 的机器阶段区间；图中不显示确认柱之后的行情。</text>','</svg>'])
(HERE / "figures" / "m13-ma5-ma10-stages.svg").write_text("\n".join(svg),encoding="utf-8")

print(json.dumps({"rule_valid": True, "reviewed_cases":len(case_rows), "same_signal_shape_matches":sum(x["new_rule_same_signal_shape_only"] for x in case_rows),
 "same_signal_shape_nonmatches":[x["match_id"] for x in case_rows if not x["new_rule_same_signal_shape_only"]],
 "engine_scan_matches":len(matches), "engine_diagnostics":diag, "m13_prefix":prefix_m13},ensure_ascii=False,indent=2))

