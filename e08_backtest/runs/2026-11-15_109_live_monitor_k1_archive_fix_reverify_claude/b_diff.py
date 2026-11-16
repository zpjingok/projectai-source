"""Run 109 step B detail: recompute the shadow strategy ledger into ./work_B (no archive, then with a copy of the
live archive) and list which trades / fields differ from live_monitor/state, by scope and strategy.
The market is open (Beijing Monday), so the bar cache is pinned to the state's own compute time: only bars whose
close (wall-clock-as-UTC open time + tf) <= state updated_at, then the last MAXB of them (as the daemon loads).
Output: b_diff.json
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json  # noqa: E402
import shutil  # noqa: E402
from collections import Counter  # noqa: E402
from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import checks_lib as L  # noqa: E402

sh = L.state_payload()
import datetime as dt  # noqa: E402
T = int(dt.datetime.fromisoformat(sh["updated_at"]).replace(tzinfo=None).replace(tzinfo=dt.timezone.utc).timestamp())


def pinned_cache():
    cache = {}
    for item in L.cfg["symbols"]:
        for tf in L.NEEDED:
            ds = L.data_adapter.bars(L.ROOT, item["symbol"], tf, limit=L.MAXB + 400, contract_id=item["contract_id"], copy_result=False)
            bars = L.normalize_completed_bars(ds.get("bars", []), max_bars=L.MAXB + 400)
            sec = L.ssl.core.TF_SECONDS.get(tf, 86400)
            bars = [b for b in bars if int(b["time"]) + sec <= T] if sec < 86400 else [b for b in bars if int(b["time"]) < T - 6 * 3600]
            cache[(item["symbol"], tf)] = bars[-L.MAXB:]
    return cache

out = {"state_updated_at": sh.get("updated_at"), "state_mtime": L.state_mtime(), "pin_wall": L.wall(T)}
for mode in ("no_archive", "with_live_archive"):
    w = HERE / f"work_B_{mode}"
    shutil.rmtree(w, ignore_errors=True)
    w.mkdir()
    if mode == "with_live_archive":
        shutil.copy2(L.STATE / "shadow_forward_archive.json", w / "shadow_forward_archive.json")
    p = L.ssl.update_shadow_strategy_ledgers(L.cfg, w, pinned_cache(), lookback_bars=L.LB)
    ta, tb = L.trades(sh), L.trades(p)
    fields = Counter()
    by = Counter()
    ex = []
    for k in set(ta) & set(tb):
        a, b = ta[k], tb[k]
        dk = sorted(f for f in set(a) | set(b) if json.dumps(a.get(f), default=str) != json.dumps(b.get(f), default=str))
        if dk:
            fields.update(dk)
            by[(k[0], k[1])] += 1
            if len(ex) < 12:
                ex.append({"key": list(k), "fields": {f: [a.get(f), b.get(f)] for f in dk[:6]}})
    out[mode] = {"n_state": len(ta), "n_recomputed": len(tb),
                 "only_state": [list(k) + [L.wall(ta[k]["entry_close_ts"])] for k in sorted(set(ta) - set(tb))],
                 "only_recomputed": [list(k) + [L.wall(tb[k]["entry_close_ts"])] for k in sorted(set(tb) - set(ta))],
                 "n_trades_with_field_diff": sum(by.values()), "diff_fields": dict(fields.most_common()),
                 "diff_by_scope_strategy": {f"{a}|{b}": n for (a, b), n in by.most_common()}, "examples": ex,
                 "forward_counts_state_vs_recomputed": {
                     c: [sh["standalone_strategies"]["forward_since_2026_11_09"][c]["closed_count"],
                         p["standalone_strategies"]["forward_since_2026_11_09"][c]["closed_count"]]
                     for c in sh["standalone_strategies"]["forward_since_2026_11_09"]}}
    shutil.rmtree(w, ignore_errors=True)
    print(mode, {k: v for k, v in out[mode].items() if k not in ("examples", "only_state", "only_recomputed")}, flush=True)
(HERE / "b_diff.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
