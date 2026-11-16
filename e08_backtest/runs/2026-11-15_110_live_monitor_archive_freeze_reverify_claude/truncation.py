"""Run 110: same E/F checks as Run 109 truncation.py, on shadow_strategy_ledger.py ca80eb4cb9ea (archive freezes closed trades,
restores any missing forward trade; loads keep >= 650 bars before 2026-11-02). Read-only for live_monitor/.
Added: G = K=1 check (core A0_K1_1R re-filter) on every forward ledger, so restored trades cannot sit on top of new ones;
H = how many bars before the pin the new loader actually keeps per (symbol, tf).

Base cache = bars pinned to the live state's own compute time (market is open), last MAXB=5000 bars, as the daemon loads.
E  Signal-anchored truncation: for every forward trade (entry_close >= 2026-11-09), cut every (symbol, tf) series to
   bars complete at the trade's entry close T, rerun into an EMPTY work dir (no archive, so nothing can be restored),
   and require the trade to be there with the same entry price and stop. Control: cut at T-1 (entry bar not complete)
   -> the trade must NOT be there yet (proves the test can fail).
F  Left-shift scenarios with a copy of the live archive: drop every bar before START (window start moved past the
   2026-11-02 pin), rerun, count per strategy which archived forward trades come back / are lost.
Output: truncation.json
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import datetime as dt  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import checks_lib as L  # noqa: E402

ssl = L.ssl
TF_SEC = {"5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400}
state = L.state_payload()
T_STATE = int(dt.datetime.fromisoformat(state["updated_at"]).replace(tzinfo=None).replace(tzinfo=dt.timezone.utc).timestamp())

cache = {}
for item in L.cfg["symbols"]:
    for tf in L.NEEDED:
        ds = L.data_adapter.bars(L.ROOT, item["symbol"], tf, limit=50000, contract_id=item["contract_id"], copy_result=False)
        bars = L.normalize_completed_bars(ds.get("bars", []), max_bars=50000)
        sec = TF_SEC.get(tf, 86400)
        bars = [b for b in bars if int(b["time"]) + sec <= T_STATE] if tf in TF_SEC else [b for b in bars if int(b["time"]) < T_STATE - 6 * 3600]
        cache[(item["symbol"], tf)] = ssl._trim_bars_keeping_pinned_warmup(bars, L.MAXB, warmup_before_pin=650)
WARM = {}
for k, v in cache.items():
    pin = next((i for i, b in enumerate(v) if int(b["time"]) >= ssl.PINNED_SCAN_START_TS), len(v))
    WARM[f"{k[0]}|{k[1]}"] = pin
from e08_backtest import core_v1 as core  # noqa: E402


def k1_violations(p):
    out = {}
    for code, v in p["standalone_strategies"]["forward_since_2026_11_09"].items():
        rows = v["closed_positions"] + v["open_positions"]
        if not rows:
            continue
        c = [{**t, "sym": t.get("sym") or t["symbol"], "sector": t.get("sector") or core.get_symbol_sector(t["symbol"])} for t in rows]
        acc, _ = core.filter_risk_budget_portfolio(c, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
        out[code] = len(rows) - len(acc)
    return out


def complete_ts(sym, tf):
    bars = cache[(sym, tf)]
    if tf in TF_SEC:
        return [int(b["time"]) + TF_SEC[tf] for b in bars]
    if tf == "1d":
        return [int(b["time"]) + 15 * 3600 for b in bars]
    days = [int(b["time"]) for b in cache[(sym, "1d")]]
    out = []
    for b in bars:
        later = [d for d in days if d > int(b["time"])]
        out.append((later[0] + 15 * 3600) if later else 10**12)
    return out


CLOSE = {k: complete_ts(*k) for k in cache}


def cut_end(T):
    return {k: v[: sum(1 for c in CLOSE[k] if c <= T)] for k, v in cache.items()}


def run(cc, archive=False, tag="e"):
    w = HERE / f"work_{tag}"
    shutil.rmtree(w, ignore_errors=True)
    w.mkdir()
    if archive:
        shutil.copy2(L.STATE / "shadow_forward_archive.json", w / "shadow_forward_archive.json")
    p = ssl.update_shadow_strategy_ledgers(L.cfg, w, cc, lookback_bars=L.LB)
    shutil.rmtree(w, ignore_errors=True)
    return p


def fwd_trades(p):
    out = {}
    for s, v in p["standalone_strategies"]["forward_since_2026_11_09"].items():
        for t in v["closed_positions"] + v["open_positions"]:
            out[(s, t["symbol"], t["pair"], int(t["side"]), int(t["entry_close_ts"]))] = t
    return out


t0 = time.time()
full = run({k: list(v) for k, v in cache.items()})
sk = lambda d: {str(k): v for k, v in d.items()}  # noqa: E731
same_as_state = json.dumps(sk(L.trades(full)), sort_keys=True, default=str) == json.dumps(sk(L.trades(state)), sort_keys=True, default=str)
F0 = fwd_trades(full)
by_T = {}
for k, t in F0.items():
    by_T.setdefault(k[4], []).append((k, t))
res = {"warmup_bars_before_pin_min": min(WARM.values()), "warmup_min_slot": min(WARM, key=WARM.get), "k1_drop_full": k1_violations(full),
       "pin_wall": L.wall(T_STATE), "full_equals_state": same_as_state, "n_forward_trades": len(F0), "n_entry_times": len(by_T),
       "full_run_sec": round(time.time() - t0, 1), "checks": [], "control_one_bar_early": []}
print("full", same_as_state, len(F0), len(by_T), res["full_run_sec"], "s", flush=True)
for i, T in enumerate(sorted(by_T)):
    got = fwd_trades(run(cut_end(T)))
    for k, t in by_T[T]:
        g = got.get(k)
        res["checks"].append({"strategy": k[0], "symbol": k[1], "pair": k[2], "side": k[3], "entry_close": L.wall(T),
                              "found": g is not None,
                              "same_entry": g is not None and abs(float(g["entry_price"]) - float(t["entry_price"])) < 1e-9,
                              "same_sl": g is not None and abs(float(g.get("sl_p") or 0) - float(t.get("sl_p") or 0)) < 1e-9})
    got0 = fwd_trades(run(cut_end(T - 1)))
    for k, t in by_T[T]:
        res["control_one_bar_early"].append({"strategy": k[0], "symbol": k[1], "entry_close": L.wall(T), "found_too_early": k in got0})
    print(f"[{i + 1}/{len(by_T)}] {L.wall(T)} {round(time.time() - t0)}s", flush=True)
bad = [r for r in res["checks"] if not (r["found"] and r["same_entry"] and r["same_sl"])]
early = [r for r in res["control_one_bar_early"] if r["found_too_early"]]
res["summary"] = {"n_checked": len(res["checks"]), "n_ok": len(res["checks"]) - len(bad), "bad": bad,
                  "control_n": len(res["control_one_bar_early"]), "control_found_too_early": len(early), "early": early}
print("E", {k: v for k, v in res["summary"].items() if k not in ("bad", "early")}, flush=True)

arch = json.loads((L.STATE / "shadow_forward_archive.json").read_text(encoding="utf-8"))["x0"]
res["left_shift"] = {}
for start in ("2026-11-06", "2026-11-10", "2026-11-12"):
    S = int(dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc).timestamp())
    p = run({k: [b for b in v if int(b["time"]) >= S] for k, v in cache.items()}, archive=True, tag="f")
    cur = p["standalone_strategies"]["forward_since_2026_11_09"]
    row = {}
    for code, amap in arch.items():
        ids = {str(t["signal_id"]) for t in cur[code]["closed_positions"] + cur[code]["open_positions"]}
        live_ids = {str(t["signal_id"]) for t in state["standalone_strategies"]["forward_since_2026_11_09"][code]["closed_positions"]
                    + state["standalone_strategies"]["forward_since_2026_11_09"][code]["open_positions"]}
        row[code] = {"live_forward": len(live_ids), "after_shift": len(ids & live_ids),
                     "lost": sorted(f"{t['symbol'].split('.')[-1]} {t.get('micro_tf')} {L.wall(t['signal_time'])}"
                                    for sid, t in amap.items() if sid in live_ids and sid not in ids)}
    row["_k1_drops"] = k1_violations(p)
    res["left_shift"][start] = row
    print("F", start, {c: (v["live_forward"], v["after_shift"]) if isinstance(v, dict) and "live_forward" in v else v for c, v in row.items()}, flush=True)
res["elapsed_sec"] = round(time.time() - t0, 1)
(HERE / "truncation.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("done", res["elapsed_sec"])
