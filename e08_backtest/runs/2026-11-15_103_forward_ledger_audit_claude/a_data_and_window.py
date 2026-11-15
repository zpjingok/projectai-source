"""Run 103 step A/B: data continuity since 2026-11-09 and when 11-09 trades fall out of the 900-bar window.

Read-only. Loads bars exactly the way live_monitor/shadow_strategy_ledger.py does.
Output: a_data_and_window.json
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for p in (ROOT / "live_monitor", ROOT, ROOT / "research-ui"):
    sys.path.insert(0, str(p))

import data_adapter  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402

FREEZE = int(dt.datetime(2026, 11, 9, tzinfo=dt.timezone.utc).timestamp())
TF_SEC = {"5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400}
cfg = json.loads((ROOT / "live_monitor" / "config.json").read_text(encoding="utf-8"))
LB, KL = int(cfg["lookback_bars"]), int(cfg["kline_length"])


def wall(t: int) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


out: dict = {"lookback_bars": LB, "kline_length": KL, "freeze_ts": FREEZE, "symbols": {}}
for item in cfg["symbols"]:
    sym, cid = item["symbol"], item["contract_id"]
    rec: dict = {}
    for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "1d"):
        ds = data_adapter.bars(ROOT, sym, tf, limit=max(1000, LB + KL), contract_id=cid, copy_result=False)
        bars = normalize_completed_bars(ds.get("bars", []), max_bars=LB + KL)
        ts = [int(b["time"]) for b in bars]
        n = len(ts)
        win_start = ts[max(0, n - LB)] if n else None
        since = [t for t in ts if t >= FREEZE]
        days = collections.Counter(wall(t)[:10] for t in since)
        # bars per calendar day key (night session counted on its calendar date)
        per_day = sorted(days.items())
        r = {
            "n_bars": n,
            "first": wall(ts[0]) if n else None,
            "last": wall(ts[-1]) if n else None,
            "window_start": wall(win_start) if win_start else None,
            "bars_since_freeze": len(since),
            "bars_per_calendar_day_since_freeze": per_day,
        }
        if tf in ("5m", "10m"):
            # within-session gaps: consecutive bars farther apart than 1 bar but < 30 min (session breaks are >= 15 min at 10:15)
            gaps = []
            step = TF_SEC[tf]
            for a, b in zip(since, since[1:]):
                d = b - a
                if step < d < 3600 and not (wall(a)[11:] in ("10:15", "10:10") or wall(a)[11:16] in ("11:25", "11:20", "11:30", "14:55", "14:50", "22:55", "22:50", "00:55", "00:50", "02:25", "02:20")):
                    gaps.append([wall(a), wall(b), d // step - 1])
            r["suspicious_gaps"] = gaps
        rec[tf] = r
    out["symbols"][sym] = rec

# window horizon: average bars per trading day since freeze -> trading days until the first forward bar leaves the window
horizon = {}
for sym, rec in out["symbols"].items():
    h = {}
    for tf in ("10m", "15m", "30m", "60m", "120m"):
        r = rec[tf]
        n_days = max(1, len([d for d, c in r["bars_per_calendar_day_since_freeze"] if c > 0]))
        bpd = r["bars_since_freeze"] / n_days
        left = LB - r["bars_since_freeze"]
        h[tf] = {"bars_per_cal_day": round(bpd, 1), "bars_left_before_11_09_drops": left, "approx_cal_days_left": round(left / bpd, 1) if bpd else None}
    horizon[sym] = h
out["window_horizon"] = horizon
(HERE / "a_data_and_window.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

for sym, h in horizon.items():
    print(sym[5:], {tf: (v["bars_per_cal_day"], v["approx_cal_days_left"]) for tf, v in h.items()})
print("gaps:")
for sym, rec in out["symbols"].items():
    for tf in ("5m", "10m"):
        if rec[tf]["suspicious_gaps"]:
            print(" ", sym[5:], tf, rec[tf]["suspicious_gaps"][:8], len(rec[tf]["suspicious_gaps"]))
print("5m per day:")
for sym, rec in out["symbols"].items():
    print(" ", sym[5:], rec["5m"]["bars_per_calendar_day_since_freeze"], "last", rec["5m"]["last"])
