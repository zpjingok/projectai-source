"""Step 0 for STR-V2-0012: inventory every Tianqin contract x timeframe, and check that each
hand-drawn entry sample lines up with the bars the research UI serves.

Read-only. No signals, no PnL. Writes inventory.json + inventory.md next to this script.
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.path.insert(0, str(PROJECT_ROOT / "e08_backtest"))
sys.dont_write_bytecode = True

import data_adapter  # noqa: E402
from run_p_fixed_comparison import ORDERED_TFS  # noqa: E402

HERE = Path(__file__).resolve().parent
SAMPLES = PROJECT_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
WARMUP = 168  # longest MA the samples highlight


def iso(t):
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d") if t else None


def load_one(job):
    cid, symbol, tf = job
    try:
        ds = data_adapter.bars(PROJECT_ROOT, symbol, tf, contract_id=cid, copy_result=False)
    except Exception as exc:  # report, never hide
        return {"contract_id": cid, "timeframe": tf, "error": f"{type(exc).__name__}: {exc}"}
    bars = ds.get("bars") or []
    times = [b["time"] for b in bars]
    gaps = sum(1 for b in bars if b.get("gap_before") in (True, "true", "True", 1, "1"))
    return {"contract_id": cid, "timeframe": tf, "n_bars": len(bars),
            "first": iso(times[0]) if times else None, "last": iso(times[-1]) if times else None,
            "gaps": gaps, "quality_errors": len(ds.get("load_quality_errors") or []),
            "status": ds.get("status"), "dataset_id": ds.get("dataset_id"),
            "series_kind": (ds.get("aggregation_policy") or {}).get("series_kind"),
            "times": times}


def main():
    contracts = data_adapter.contracts(PROJECT_ROOT)
    kinds = {c["id"]: c.get("series_kind") for c in contracts}
    jobs = [(c["id"], c["symbol"], tf) for c in contracts for tf in ORDERED_TFS
            if (c.get("period_status") or {}).get(tf) == "available"]
    with ProcessPoolExecutor(max_workers=6) as ex:
        rows = list(ex.map(load_one, jobs))
    by_key = {(r["contract_id"], r["timeframe"]): r for r in rows}

    samples = []
    for f in sorted(SAMPLES.glob("S-*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("deleted"):
            continue
        cid, tf, jt = d.get("contract_id"), d.get("timeframe"), d.get("main_judgment_time")
        r = by_key.get((cid, tf))
        rec = {"id": d["id"], "contract_id": cid, "timeframe": tf, "direction": d.get("direction"),
               "outcome": d.get("outcome"), "judgment_time": jt,
               "ma_periods": sorted({s.get("period") for s in d.get("ma_segments") or []})}
        if r is None or "error" in r:
            rec["match"] = "no_data"
        elif jt is None:
            rec["match"] = "no_judgment_time"
        else:
            times = r["times"]
            import bisect
            i = bisect.bisect_right(times, jt) - 1
            if i < 0:
                rec["match"] = "before_data"
            else:
                rec["bar_index"] = i
                rec["exact"] = times[i] == jt
                rec["bars_left"] = i + 1
                rec["bars_right"] = len(times) - i - 1
                rec["match"] = "ok" if i + 1 > WARMUP else "short_warmup"
        samples.append(rec)

    for r in rows:
        r.pop("times", None)
    per_tf = defaultdict(lambda: {"datasets": 0, "bars": 0})
    for r in rows:
        if "error" not in r:
            per_tf[r["timeframe"]]["datasets"] += 1
            per_tf[r["timeframe"]]["bars"] += r["n_bars"]
    smatch = Counter(s["match"] for s in samples)
    s_tf = defaultdict(Counter)
    for s in samples:
        s_tf[s["timeframe"]][s["match"]] += 1

    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "contracts": len(contracts),
           "series_kinds": dict(Counter(kinds.values())), "datasets": rows, "per_timeframe": per_tf,
           "samples": samples, "sample_match": dict(smatch)}
    (HERE / "inventory.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    L = ["# 第 0 步：数据盘点（STR-V2-0012）", "",
         f"生成：{out['generated_at']}。只读，没有信号、没有盈亏。", "",
         f"- 代码数：{len(contracts)}，类型：{dict(Counter(kinds.values()))}",
         f"- 数据集：{sum(1 for r in rows if 'error' not in r)} 份可读，{sum(1 for r in rows if 'error' in r)} 份读取报错",
         f"- 样本对齐：{dict(smatch)}（ok = 判断时刻在数据里，且左边超过 {WARMUP} 根）", "",
         "## 按周期", "", "| 周期 | 数据集 | 总K线 | 样本 ok | 样本其它 |", "|---|---:|---:|---:|---|"]
    for tf in ORDERED_TFS:
        if tf in per_tf or tf in s_tf:
            p = per_tf.get(tf, {"datasets": 0, "bars": 0})
            other = {k: v for k, v in s_tf[tf].items() if k != "ok"}
            L.append(f"| {tf} | {p['datasets']} | {p['bars']:,} | {s_tf[tf].get('ok', 0)} | {other or ''} |")
    L += ["", "## 每个代码 × 周期的 K 线数", ""]
    tfs = [tf for tf in ORDERED_TFS if tf in per_tf]
    L.append("| 代码 | 类型 | " + " | ".join(tfs) + " |")
    L.append("|---|---|" + "---:|" * len(tfs))
    for c in contracts:
        cells = []
        for tf in tfs:
            r = by_key.get((c["id"], tf))
            cells.append("" if r is None else ("ERR" if "error" in r else f"{r['n_bars']:,}"))
        L.append(f"| {c['symbol']} | {kinds[c['id']]} | " + " | ".join(cells) + " |")
    errs = [r for r in rows if "error" in r]
    if errs:
        L += ["", "## 读取报错", ""] + [f"- {r['contract_id']} {r['timeframe']}: {r['error']}" for r in errs]
    bad = [s for s in samples if s["match"] != "ok"]
    if bad:
        L += ["", "## 没对齐的样本", ""] + [f"- {s['id']} {s['contract_id']} {s['timeframe']}: {s['match']}"
                                         + (f"（左边 {s.get('bars_left')} 根）" if s.get('bars_left') else "") for s in bad]
    (HERE / "inventory.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:12]))


if __name__ == "__main__":
    main()
