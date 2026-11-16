"""Run 109 (Claude, read-only check of live_monitor/, not a backtest): reverify antigravity's 11-15 fix
(monitor_daemon.py K=1 per symbol across pairs; shadow ledgers pinned scan start 2026-11-02 + append-only archive).

Never writes to live_monitor/state: every recompute goes to ./work_*/ inside this folder.
A  positions.json (new) vs the validated rule:
   - re-filter with core A0_K1_1R -> must keep everything (idempotent);
   - old ledger (state/archive_pre_k1_fix_20261115/positions.json) re-filtered = Run 103's validated set; diff by trade key;
   - forward (entry_close >= 2026-11-09) vs shadow Run48_Base (X-0) trade by trade.
B  shadow_strategy_ledger: recompute into an empty work dir (no archive) and compare all trades with state.
C  archive restore: give a work dir a copy of the live archive, cut every bar cache to start at CUT (so the 11-09/10
   trades are outside the scanned window), check which archived forward trades come back.
D  how long the pin holds: for each timeframe, when the 5000-bar load window no longer reaches back to
   2026-11-02 minus MA600 warm-up.
Output: checks.json
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import datetime as dt  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
from collections import Counter, defaultdict  # noqa: E402
from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LM = ROOT / "live_monitor"
for p in (LM, ROOT, ROOT / "e08_backtest", ROOT / "research-ui", ROOT / "data-collection-route" / "tianqin"):
    sys.path.insert(0, str(p))
from e08_backtest import core_v1 as core  # noqa: E402
import data_adapter  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
from signal_detector import normalize_completed_bars  # noqa: E402

FREEZE = ssl.FORWARD_FREEZE_TS
STATE = LM / "state"
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]  # noqa: E731
wall = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")  # noqa: E731
res: dict = {"shas": {f: sha(LM / f) for f in ("monitor_daemon.py", "shadow_strategy_ledger.py", "shadow_exit_ledger.py",
                                               "paper_ledger.py", "run_strategy_adapter.py", "config.json")}}
cfg = json.loads((LM / "config.json").read_text(encoding="utf-8"))
LB, KL = int(cfg["lookback_bars"]), int(cfg["kline_length"])


# ------------------------------------------------------------------ A
def k1(rows):
    cands = [{**x, "sym": x["symbol"], "pair": x["branch_cn"], "micro_tf": x["timeframe"],
              "sector": core.get_symbol_sector(x["symbol"])} for x in rows]
    acc, _ = core.filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
    return acc


tkey = lambda x: (x["symbol"], x.get("branch_cn") or x.get("pair"), int(x["entry_close_ts"]), str(x["direction"]))  # noqa: E731
new = json.loads((STATE / "positions.json").read_text(encoding="utf-8"))
old = json.loads((STATE / "archive_pre_k1_fix_20261115" / "positions.json").read_text(encoding="utf-8"))
N = new["closed_positions"] + new.get("open_positions", [])
O = old["closed_positions"] + old.get("open_positions", [])
accN = k1(N)
accO = k1(O)
kN, kO = {tkey(x): x for x in N}, {tkey(x): x for x in accO}
same_bar = Counter((x["symbol"], int(x["entry_close_ts"])) for x in N)
A = {"new_total": len(N), "new_open": len(new.get("open_positions", [])), "new_refiltered_kept": len(accN),
     "old_total": len(O), "old_refiltered_kept_run103_rule": len(accO),
     "same_symbol_same_bar_twice_new": sum(1 for v in same_bar.values() if v > 1),
     "in_new_not_in_old_refiltered": sorted(f"{k[0]} {k[1]} {wall(k[2])} {k[3]}" for k in set(kN) - set(kO)),
     "in_old_refiltered_not_in_new": sorted(f"{k[0]} {k[1]} {wall(k[2])} {k[3]}" for k in set(kO) - set(kN))}
# exit / R agreement on common keys
dif = [k for k in set(kN) & set(kO) if (int(kN[k]["exit_close_ts"]) != int(kO[k]["exit_close_ts"])
                                        or abs(float(kN[k]["net_ret_r"]) - float(kO[k]["net_ret_r"])) > 1e-9)]
A["common_with_different_exit_or_R"] = len(dif)
sh = json.loads((STATE / "shadow_strategy_ledgers.json").read_text(encoding="utf-8"))
fw = sh["standalone_strategies"]["forward_since_2026_11_09"]["Run48_Base"]
S48 = fw["closed_positions"] + fw["open_positions"]
live_fwd = sorted([x for x in N if int(x["entry_close_ts"]) >= FREEZE], key=lambda x: int(x["entry_close_ts"]))
skey = lambda x: (x["symbol"], int(x["entry_close_ts"]), str(x["direction"]).lower()[:1])  # noqa: E731
lk = {(x["symbol"], int(x["entry_close_ts"]), str(x["direction"]).lower()[:1]): x for x in live_fwd}
sk = {skey(x): x for x in S48}
rows = []
for k in sorted(set(lk) | set(sk), key=lambda z: z[1]):
    a, b = lk.get(k), sk.get(k)
    rows.append({"symbol": k[0], "entry": wall(k[1]), "dir": k[2],
                 "live_pair": a and a["branch_cn"], "shadow_pair": b and b.get("pair"),
                 "live_exit": a and wall(a["exit_close_ts"]), "shadow_exit": b and wall(b["exit_close_ts"]),
                 "live_net_r": a and round(float(a["net_ret_r"]), 4), "shadow_ret_r": b and round(float(b["ret_r"]), 4),
                 "shadow_net_1t_r": b and round(float(b["net_1t_r"]), 4)})
A["forward_live_vs_shadow_Run48_Base"] = rows
A["forward_live_n"], A["forward_shadow_n"] = len(lk), len(sk)
A["forward_matched_keys"] = len(set(lk) & set(sk))
res["A_positions"] = A
print("A", {k: v for k, v in A.items() if not isinstance(v, list)}, flush=True)


# ------------------------------------------------------------------ B
def trades(payload):
    out = {}
    for scope in ("forward_since_2026_11_09", "rolling_window"):
        for code, v in payload["standalone_strategies"][scope].items():
            for t in v.get("closed_positions", []) + v.get("open_positions", []):
                out[(scope, code, str(t["signal_id"]))] = t
        for code, v in payload["portfolio_ledgers"][scope].items():
            for t in (v.get("closed_positions") or []) + (v.get("open_positions") or []):
                if isinstance(t, dict):
                    out[(scope, "P:" + code, str(t["signal_id"]), t.get("strategy") or t.get("strategy_code") or "")] = t
    return out


def cmp(a, b):
    ta, tb = trades(a), trades(b)
    bad = [k for k in set(ta) & set(tb) if json.dumps(ta[k], sort_keys=True, default=str) != json.dumps(tb[k], sort_keys=True, default=str)]
    return {"n_a": len(ta), "n_b": len(tb), "only_a": sorted(map(str, set(ta) - set(tb)))[:20],
            "only_b": sorted(map(str, set(tb) - set(ta)))[:20], "n_only_a": len(set(ta) - set(tb)),
            "n_only_b": len(set(tb) - set(ta)), "n_field_diff": len(bad), "field_diff": sorted(map(str, bad))[:20]}


needed = list(dict.fromkeys(list(cfg.get("timeframes", [])) + ["120m", "60m", "30m", "15m", "10m", "1d", "2d"]))
MAXB = max(5000, LB + KL)
cache = {}
for item in cfg["symbols"]:
    for tf in needed:
        ds = data_adapter.bars(ROOT, item["symbol"], tf, limit=MAXB, contract_id=item["contract_id"], copy_result=False)
        cache[(item["symbol"], tf)] = normalize_completed_bars(ds.get("bars", []), max_bars=MAXB)
last_bar = max(int(v[-1]["time"]) for v in cache.values() if v)
res["data_last_bar"] = wall(last_bar)
wB = HERE / "work_B"
shutil.rmtree(wB, ignore_errors=True)
wB.mkdir()
pB = ssl.update_shadow_strategy_ledgers(cfg, wB, {k: list(v) for k, v in cache.items()}, lookback_bars=LB)
res["B_recompute_vs_state"] = cmp(sh, pB)
print("B", {k: v for k, v in res["B_recompute_vs_state"].items() if not isinstance(v, list)}, flush=True)

# ------------------------------------------------------------------ C
arch = json.loads((STATE / "shadow_forward_archive.json").read_text(encoding="utf-8"))
CUT = int(dt.datetime(2026, 11, 11, tzinfo=dt.timezone.utc).timestamp())
wC = HERE / "work_C"
shutil.rmtree(wC, ignore_errors=True)
wC.mkdir()
shutil.copy2(STATE / "shadow_forward_archive.json", wC / "shadow_forward_archive.json")
cut_cache = {k: [b for b in v if int(b["time"]) >= CUT] for k, v in cache.items()}
pC = ssl.update_shadow_strategy_ledgers(cfg, wC, cut_cache, lookback_bars=LB)
C = {"cut_wall": wall(CUT), "per_strategy": {}}
for sch, scope_key in (("x0", "x0"),):
    for code, amap in arch[sch].items():
        cur = pC["standalone_strategies"]["forward_since_2026_11_09"][code]
        ids = {str(t["signal_id"]) for t in cur["closed_positions"] + cur["open_positions"]}
        before = [t for t in amap.values() if int(t.get("signal_time") or 0) < CUT]
        after = [t for t in amap.values() if int(t.get("signal_time") or 0) >= CUT]
        C["per_strategy"][code] = {"archived": len(amap), "archived_signal_before_cut": len(before),
                                   "restored": sum(1 for t in before if str(t["signal_id"]) in ids),
                                   "archived_signal_after_cut": len(after),
                                   "after_cut_still_present": sum(1 for t in after if str(t["signal_id"]) in ids),
                                   "after_cut_missing_not_restored": sorted(f"{t['symbol']} {t.get('micro_tf')} {wall(t['signal_time'])}"
                                                                            for t in after if str(t["signal_id"]) not in ids)}
arch_after = json.loads((wC / "shadow_forward_archive.json").read_text(encoding="utf-8"))
C["archive_ids_lost_after_run"] = sum(len(set(arch["x0"][c]) - set(arch_after["x0"].get(c, {}))) for c in arch["x0"])
port_live = sh["portfolio_ledgers"]["forward_since_2026_11_09"]
port_cut = pC["portfolio_ledgers"]["forward_since_2026_11_09"]
C["portfolio_forward_closed_live_vs_cut"] = {c: [port_live[c]["closed_count"], port_cut[c]["closed_count"]] for c in port_live}
res["C_archive_restore"] = C
print("C", json.dumps(C, ensure_ascii=False)[:1500], flush=True)

# ------------------------------------------------------------------ D
D = {}
for tf in needed:
    worst = None
    for item in cfg["symbols"]:
        v = cache.get((item["symbol"], tf)) or []
        if len(v) < 10:
            continue
        pin = next((i for i, b in enumerate(v) if int(b["time"]) >= ssl.PINNED_SCAN_START_TS), len(v))
        since = len(v) - pin
        # bars per calendar day over the last 30 days
        t_end = int(v[-1]["time"])
        n30 = sum(1 for b in v if int(b["time"]) >= t_end - 30 * 86400)
        per_day = n30 / 30.0
        room = MAXB - since - 600  # bars of growth left before MA600 warm-up before 11-02 is cut
        days = room / per_day if per_day > 0 else None
        if days is not None and (worst is None or days < worst[0]):
            worst = (days, item["symbol"], since, round(per_day, 1), len(v))
    if worst:
        D[tf] = {"min_days_left": round(worst[0], 1), "date": wall(last_bar + worst[0] * 86400)[:10], "symbol": worst[1],
                 "bars_since_pin": worst[2], "bars_per_cal_day": worst[3], "bars_loaded": worst[4]}
res["D_pin_horizon"] = D
print("D", D, flush=True)
for w in (wB, wC):
    shutil.rmtree(w, ignore_errors=True)
(HERE / "checks.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("done")
