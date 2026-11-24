"""Run 103 step D/E.

D  Reproduce: run live_monitor/shadow_strategy_ledger.update_shadow_strategy_ledgers on the same bars
   (market closed, data pinned by last-bar times recorded below) into this folder, compare with
   live_monitor/state/shadow_strategy_ledgers.json.
E  Signal-anchored truncation: for each target trade, cut every (symbol, tf) series to bars that were
   complete at the trade's entry close time, rerun, and check the trade is still there with the same
   entry price and stop. A trade that disappears or changes = the scanner used data from after entry.
   1d bar = complete at 15:00 of its trading day; 2d bar = complete at 15:00 of its second trading day.
   Deliberate-bug control: rerun one target with the bar AFTER entry left in; must still be detected
   as "different data" only if the code peeks (we just report it, not required to differ).

Read-only for live_monitor/ (state_dir points here). Output: e_repro_and_truncation.json
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for p in (ROOT / "live_monitor", ROOT, ROOT / "research-ui"):
    sys.path.insert(0, str(p))

import data_adapter  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402

TF_SEC = {"5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400}
cfg = json.loads((ROOT / "live_monitor/config.json").read_text(encoding="utf-8"))
LB, KL = int(cfg["lookback_bars"]), int(cfg["kline_length"])
LIMIT_TARGETS = int(sys.argv[1]) if len(sys.argv) > 1 else 10**9


def wall(t):
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


# ---- full cache, same calls as ssl.update_shadow_strategy_ledgers
needed = list(dict.fromkeys(list(cfg.get("timeframes", [])) + ["120m", "60m", "30m", "15m", "10m", "1d", "2d"]))
cache = {}
for item in cfg["symbols"]:
    for tf in needed:
        ds = data_adapter.bars(ROOT, item["symbol"], tf, limit=max(1000, LB + KL), contract_id=item["contract_id"], copy_result=False)
        cache[(item["symbol"], tf)] = normalize_completed_bars(ds.get("bars", []), max_bars=LB + KL)
pin = {f"{s}|{tf}": wall(v[-1]["time"]) for (s, tf), v in cache.items() if v}


def complete_ts(sym, tf):
    """close timestamp of each bar in cache[(sym, tf)]"""
    bars = cache[(sym, tf)]
    if tf in TF_SEC:
        return [int(b["time"]) + TF_SEC[tf] for b in bars]
    if tf == "1d":
        return [int(b["time"]) + 15 * 3600 for b in bars]
    if tf == "2d":
        days = [int(b["time"]) for b in cache[(sym, "1d")]]
        out = []
        for b in bars:
            t = int(b["time"])
            later = [d for d in days if d > t]
            out.append((later[0] + 15 * 3600) if later else 10**12)
        return out
    raise ValueError(tf)


CLOSE = {k: complete_ts(*k) for k in cache}


def cut_cache(T, extra_bar=False):
    out = {}
    for k, bars in cache.items():
        cl = CLOSE[k]
        n = sum(1 for c in cl if c <= T)
        if extra_bar:
            n = min(len(bars), n + 1)
        out[k] = bars[:n]
    return out


def all_trades(payload):
    """(strategy, scope, trade) for X-0 standalone lists"""
    res = []
    for scope in ("forward_since_2026_11_09", "rolling_window"):
        for s, v in payload["standalone_strategies"][scope].items():
            for t in v["closed_positions"] + v["open_positions"]:
                res.append((s, scope, t))
    return res


def key(s, t):
    return (s, t["symbol"], t["pair"], int(t["side"]), int(t["entry_close_ts"]))


def strip(payload):
    p = json.loads(json.dumps(payload))
    p.pop("updated_at", None)
    return p


results = {"pinned_last_bar": pin}
work = HERE / "work_state"

# ---- D reproduce
t0 = time.time()
full = ssl.update_shadow_strategy_ledgers(cfg, work, {k: list(v) for k, v in cache.items()}, lookback_bars=LB)
results["full_run_seconds"] = round(time.time() - t0, 1)
live = json.loads((ROOT / "live_monitor/state/shadow_strategy_ledgers.json").read_text(encoding="utf-8"))
same = strip(full) == strip(live)
diff = {}
if not same:
    for scope in ("forward_since_2026_11_09", "rolling_window"):
        for grp in ("standalone_strategies", "portfolio_ledgers"):
            for s in full[grp][scope]:
                a, b = full[grp][scope][s], live[grp][scope].get(s, {})
                if a != b:
                    diff[f"{grp}/{scope}/{s}"] = {k: [a.get(k), b.get(k)] for k in ("closed_count", "open_count", "net2t_sum_r") if a.get(k) != b.get(k)}
results["reproduce_identical"] = same
results["reproduce_diffs"] = diff
print("reproduce identical:", same, diff, results["full_run_seconds"], "s", flush=True)

# ---- E truncation targets: every forward trade + the 40 most recent rolling trades per strategy
fwd = [(s, t) for s, sc, t in all_trades(full) if sc == "forward_since_2026_11_09"]
roll = {}
for s, sc, t in all_trades(full):
    if sc == "rolling_window" and int(t["entry_close_ts"]) < ssl.FORWARD_FREEZE_TS:
        roll.setdefault(s, []).append(t)
targets = list(fwd)
for s, lst in roll.items():
    targets += [(s, t) for t in sorted(lst, key=lambda x: -int(x["entry_close_ts"]))[:40]]
uniq = {}
for s, t in targets:
    uniq.setdefault(key(s, t), (s, t))
by_T = {}
for k, (s, t) in uniq.items():
    by_T.setdefault(int(t["entry_close_ts"]), []).append((s, t))
Ts = sorted(by_T)[-LIMIT_TARGETS:]
print("targets", len(uniq), "unique entry times", len(by_T), "running", len(Ts), flush=True)

checks = []
for i, T in enumerate(Ts):
    p = ssl.update_shadow_strategy_ledgers(cfg, work, cut_cache(T), lookback_bars=LB)
    got = {}
    for s, sc, t in all_trades(p):
        got[key(s, t)] = t
    for s, t in by_T[T]:
        g = got.get(key(s, t))
        row = {
            "strategy": s, "symbol": t["symbol"], "pair": t["pair"], "side": t["side"],
            "entry_close": wall(T), "entry_price": t["entry_price"], "sl_p": t.get("sl_p"),
            "found": g is not None,
        }
        if g is not None:
            row["same_entry_price"] = abs(float(g["entry_price"]) - float(t["entry_price"])) < 1e-9
            row["same_sl"] = abs(float(g.get("sl_p") or 0) - float(t.get("sl_p") or 0)) < 1e-9
            row["trunc_status"] = g.get("status")
        checks.append(row)
    # control: one bar earlier (entry bar itself not complete yet) -> the trade must NOT be there yet
    if any(sc_t[0] in {s for s, _ in fwd} and int(sc_t[1]["entry_close_ts"]) >= ssl.FORWARD_FREEZE_TS for sc_t in by_T[T]):
        p0 = ssl.update_shadow_strategy_ledgers(cfg, work, cut_cache(T - 1), lookback_bars=LB)
        got0 = {key(s, t) for s, sc, t in all_trades(p0)}
        for s, t in by_T[T]:
            if int(t["entry_close_ts"]) >= ssl.FORWARD_FREEZE_TS:
                results.setdefault("control_one_bar_early", []).append(
                    {"strategy": s, "symbol": t["symbol"], "entry_close": wall(T), "still_found_too_early": key(s, t) in got0})
    print(f"[{i+1}/{len(Ts)}] {wall(T)} n={len(by_T[T])} ok={sum(1 for r in checks[-len(by_T[T]):] if r['found'] and r.get('same_entry_price') and r.get('same_sl'))}", flush=True)

results["truncation_checks"] = checks
bad = [r for r in checks if not (r["found"] and r.get("same_entry_price") and r.get("same_sl"))]
results["truncation_summary"] = {
    "n_checked": len(checks),
    "n_ok": len(checks) - len(bad),
    "by_strategy": {s: [sum(1 for r in checks if r["strategy"] == s), sum(1 for r in bad if r["strategy"] == s)] for s in sorted({r["strategy"] for r in checks})},
    "bad": bad,
}
(HERE / "e_repro_and_truncation.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(results["truncation_summary"], ensure_ascii=False, indent=1))
