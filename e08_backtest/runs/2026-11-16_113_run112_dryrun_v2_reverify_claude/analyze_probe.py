"""Independent checks on Run 112 (no P&L, counts only).

Inputs (all in this folder):
  results.json            byte-identical rerun of run112_dryrun_counts_v2.py
  probe_results.json      instrumented copy (must equal results.json except elapsed_sec)
  probe_signals.json.gz   every recorded signal per variant (with event_id_H20)
  probe_tamper.json       module origins + real-pipeline leak tests on the 200 tamper points
Reference: Run 112 results.json in antigravity's folder (read only).
Output: analysis.json
"""
import datetime as dt
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
REF = ROOT / "e08_backtest/runs/2026-11-16_112_D61零盈亏触发笔数与独立事件空跑v2修正_antigravity/results.json"
CUTOFF_TS = int(dt.datetime(2026, 11, 10, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
SPLIT_TS = int(dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc).timestamp())
SMALL = {"3m", "5m", "10m", "15m"}
MID = {"30m", "s60m", "60m", "s120m", "120m"}
HEAVY6 = {"DCE.p", "CZCE.SA", "CZCE.OI", "GFEX.lc", "SHFE.ru", "CFFEX.IM"}
OPEN_TO_CLOSE = {"3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600,
                 "120m": 7200, "240m": 14400, "1d": 86400, "s60m": 900, "s120m": 900}


def sha12(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]


def strip(d):
    d = dict(d)
    d.pop("elapsed_sec", None)
    return d


# ---- independent event counting (written separately from the run's function) ----
def events(sigs, end_key, mode):
    """mode 'union': merge while start <= running max end; 'anchor': merge while start <= first signal's end."""
    groups = defaultdict(list)
    for s in sigs:
        groups[(s["sym"], s["side"])].append((s["close_ts"], s[end_key]))
    total = 0
    sizes = []
    for iv in groups.values():
        iv.sort(key=lambda x: (x[0], -x[1]))
        bound = None
        size = 0
        for st, en in iv:
            if bound is None or st > bound:
                if size:
                    sizes.append(size)
                total += 1
                size = 1
                bound = en
            else:
                size += 1
                if mode == "union" and en > bound:
                    bound = en
        if size:
            sizes.append(size)
    return total, sizes


def weeks(sigs):
    return len({dt.datetime.fromtimestamp(s["close_ts"], tz=dt.timezone.utc).isocalendar()[:2] for s in sigs})


out = {}
ref = json.loads(REF.read_text(encoding="utf-8"))
rep = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
prb = json.loads((HERE / "probe_results.json").read_text(encoding="utf-8"))
out["hash"] = {"script_copy": sha12(HERE / "run112_dryrun_counts_v2.py"), "ref_results": sha12(REF)}
out["repro_equal_ref_except_elapsed"] = strip(rep) == strip(ref)
out["probe_equal_ref_except_elapsed"] = strip(prb) == strip(ref)
out["elapsed"] = {"ref": ref["elapsed_sec"], "repro": rep["elapsed_sec"], "probe": prb["elapsed_sec"]}

sig = json.loads(gzip.decompress((HERE / "probe_signals.json.gz").read_bytes()))
recount = {}
for v, sigs in sig.items():
    S = ref["summary_by_variant"][v]
    subsets = {
        "total": (sigs, None),
        "val_30m_1d": ([s for s in sigs if s["tf"] not in SMALL and s["close_ts"] < SPLIT_TS], S["val_pre2025_30m_1d"]),
        "mid_val": ([s for s in sigs if s["tf"] in MID and s["close_ts"] < SPLIT_TS], None),
        "small_h6": ([s for s in sigs if s["tf"] in SMALL and s["sym"] in HEAVY6], None),
        "small_l9": ([s for s in sigs if s["tf"] in SMALL and s["sym"] not in HEAVY6], None),
    }
    ref_map = {
        "total": (S["total_signals"], S["total_events"], S["total_events_H20_union"], S["total_events_H48_anchor"], S["total_events_H48_union"], None),
        "val_30m_1d": (S["val_pre2025_30m_1d"]["signals"], S["val_pre2025_30m_1d"]["events_H20_anchor"], S["val_pre2025_30m_1d"]["events_H20_union"],
                       S["val_pre2025_30m_1d"]["events_H48_anchor"], S["val_pre2025_30m_1d"]["events_H48_union"], S["val_pre2025_30m_1d"]["calendar_weeks"]),
        "mid_val": (S["merged_Mid_30m_120m"]["val_pre2025_signals"], S["merged_Mid_30m_120m"]["val_pre2025_events"], S["merged_Mid_30m_120m"]["val_pre2025_events_H20_union"],
                    S["merged_Mid_30m_120m"]["val_pre2025_events_H48_anchor"], S["merged_Mid_30m_120m"]["val_pre2025_events_H48_union"], S["merged_Mid_30m_120m"]["val_pre2025_calendar_weeks"]),
        "small_h6": (S["merged_Small_3m_15m"]["seen_heavy6_signals"], S["merged_Small_3m_15m"]["seen_heavy6_events"], S["merged_Small_3m_15m"]["seen_heavy6_events_H20_union"],
                     S["merged_Small_3m_15m"]["seen_heavy6_events_H48_anchor"], None, None),
        "small_l9": (S["merged_Small_3m_15m"]["light_unseen9_signals"], S["merged_Small_3m_15m"]["light_unseen9_events"], S["merged_Small_3m_15m"]["light_unseen9_events_H20_union"],
                     S["merged_Small_3m_15m"]["light_unseen9_events_H48_anchor"], None, None),
    }
    rv = {}
    for name, (sub, _) in subsets.items():
        a20, _ = events(sub, "fp20_end_ts", "anchor")
        u20, sz20 = events(sub, "fp20_end_ts", "union")
        a48, _ = events(sub, "fp48_end_ts", "anchor")
        u48, sz48 = events(sub, "fp48_end_ts", "union")
        mine = (len(sub), a20, u20, a48, u48, weeks(sub))
        theirs = ref_map[name]
        match = all(t is None or t == m for t, m in zip(theirs, mine))
        rv[name] = {"mine_sig_a20_u20_a48_u48_weeks": mine, "ref": theirs, "match": match,
                    "union20_max_cluster": max(sz20) if sz20 else 0,
                    "union48_max_cluster": max(sz48) if sz48 else 0,
                    "union20_share_in_clusters_ge10": round(sum(x for x in sz20 if x >= 10) / max(1, len(sub)), 3)}
    recount[v] = rv
out["recount"] = recount

# per-signal sanity: cutoff, footprint order, close-time offsets, event_id consistency
san = {}
for v, sigs in sig.items():
    bad_cut = sum(1 for s in sigs if s["close_ts"] > CUTOFF_TS)
    bad_fp = sum(1 for s in sigs if not (s["close_ts"] < s["fp20_end_ts"] <= s["fp48_end_ts"]))
    mod = Counter()
    for s in sigs:
        if s["tf"] in ("s60m", "s120m"):
            mod[(s["tf"], (s["close_ts"] % 900))] += 1
    a_ids, _ = None, None
    san[v] = {"after_cutoff": bad_cut, "bad_footprint_order": bad_fp,
              "s_bar_close_mod_900": {f"{k[0]}:{k[1]}": c for k, c in mod.items()},
              "n_event_id_H20": len({s["event_id_H20"] for s in sigs})}
out["signal_sanity"] = san

# E5b val 30m~1d: by symbol / tf / side / pair shares (for the matched random control)
e5 = [s for s in sig["E5b_H25_WithM6"] if s["tf"] not in SMALL and s["close_ts"] < SPLIT_TS]
out["E5b_val_30m_1d_mix"] = {
    "by_tf": dict(Counter(s["tf"] for s in e5)),
    "by_pair": dict(Counter(s["pair"] for s in e5)),
    "by_side": dict(Counter(str(s["side"]) for s in e5)),
    "by_sym": dict(Counter(s["sym"] for s in e5)),
    "first_close": dt.datetime.fromtimestamp(min(s["close_ts"] for s in e5), tz=dt.timezone.utc).isoformat(),
}

# real-pipeline leak tests
tp = json.loads((HERE / "probe_tamper.json").read_text(encoding="utf-8"))
mods = {}
for k, p in tp["modules"].items():
    mods[k] = {"file": p, "sha12": sha12(p) if p and Path(p).is_file() else None}
out["module_origins"] = mods
pts = tp["points"]
agg = defaultdict(lambda: Counter())
for r in pts:
    key = f"{r['vn']}|{'pos' if r['pos'] else 'neg'}"
    c = agg[key]
    c["n"] += 1
    c["tamper_same"] += int(r["tamper_same"])
    if "leakA_caught" in r:
        c["leakA_n"] += 1
        c["leakA_caught"] += int(r["leakA_caught"])
        c["leakB_caught"] += int(r["leakB_caught"])
    if r.get("neg_trivial_all_g_le0"):
        c["neg_trivial_all_g_le0"] += 1
out["leak_tests"] = {k: dict(v) for k, v in sorted(agg.items())}
tot = Counter()
for v in agg.values():
    tot.update(v)
out["leak_tests_total"] = dict(tot)
out["tamper_points_by_tf"] = dict(Counter(r["tf"] for r in pts))
out["tamper_points_by_sym"] = dict(Counter(r["sym"] for r in pts))

(HERE / "analysis.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: out[k] for k in ("hash", "repro_equal_ref_except_elapsed", "probe_equal_ref_except_elapsed", "elapsed",
                                      "leak_tests", "leak_tests_total", "module_origins")}, ensure_ascii=False, indent=1))
for v, rv in recount.items():
    print(v, {k: (x["match"], x["mine_sig_a20_u20_a48_u48_weeks"], x["union20_max_cluster"], x["union48_max_cluster"], x["union20_share_in_clusters_ge10"]) for k, x in rv.items()})
print(json.dumps(san, ensure_ascii=False))
print(json.dumps(out["E5b_val_30m_1d_mix"], ensure_ascii=False))
