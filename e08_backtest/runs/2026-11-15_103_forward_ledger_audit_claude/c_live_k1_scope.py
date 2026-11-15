"""Run 103 step C: the live Run 48 ledger applies Safe_Pyramiding inside each (symbol, pair) slot;
the validated mainline (core_v1 A0_K1_1R == Run 48 filter_risk_budget_portfolio_v51) applies K=1 per symbol across pairs.

Re-filter the live ledger's own closed trades with the validated per-symbol rule and compare.
Read-only. Output: c_live_k1_scope.json
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from e08_backtest import core_v1 as core  # noqa: E402

FREEZE = int(dt.datetime(2026, 11, 9, tzinfo=dt.timezone.utc).timestamp())
pos = json.loads((ROOT / "live_monitor/state/positions.json").read_text(encoding="utf-8"))
closed = pos["closed_positions"]


def wall(t):
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


cands = []
for x in closed:
    cands.append({
        **x,
        "sym": x["symbol"],
        "pair": x["branch_cn"],
        "micro_tf": x["timeframe"],
        "sector": core.get_symbol_sector(x["symbol"]),
    })
acc, peaks = core.filter_risk_budget_portfolio(cands, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
acc_ids = {t["position_id"] for t in acc}


def summ(ts):
    n = len(ts)
    s = sum(float(t["ret_r"]) for t in ts)
    # 2-tick cost: cost_1t_r is the 1-tick cost in R stored by the live ledger
    s2 = sum(float(t["ret_r"]) - 2 * float(t.get("cost_1t_r") or 0) for t in ts)
    return {"n": n, "gross_sumR": round(s, 2), "net2t_sumR": round(s2, 2), "net2t_avgR": round(s2 / n, 4) if n else 0}


dup_key = collections.Counter((x["symbol"], x["timeframe"], x["direction"], x["entry_close_ts"]) for x in closed)
out = {
    "live_closed_all": summ(closed),
    "kept_by_validated_K1_per_symbol": summ([x for x in closed if x["position_id"] in acc_ids]),
    "dropped_by_validated_K1": summ([x for x in closed if x["position_id"] not in acc_ids]),
    "exact_duplicate_entries_same_bar_two_pairs": sum(v - 1 for v in dup_key.values() if v > 1),
    "first_entry": wall(min(x["entry_close_ts"] for x in closed)),
    "last_entry": wall(max(x["entry_close_ts"] for x in closed)),
    "by_pair_dropped": dict(collections.Counter(x["branch_cn"] for x in closed if x["position_id"] not in acc_ids)),
    "by_pair_all": dict(collections.Counter(x["branch_cn"] for x in closed)),
    "forward": {
        "live_all": summ([x for x in closed if x["entry_close_ts"] >= FREEZE]),
        "kept": summ([x for x in closed if x["entry_close_ts"] >= FREEZE and x["position_id"] in acc_ids]),
        "dropped_trades": [
            {"sym": x["symbol"], "pair": x["branch_cn"], "entry": wall(x["entry_close_ts"]), "ret_r": x["ret_r"]}
            for x in closed if x["entry_close_ts"] >= FREEZE and x["position_id"] not in acc_ids
        ],
    },
    "peaks_validated": peaks,
}
(HERE / "c_live_k1_scope.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))
