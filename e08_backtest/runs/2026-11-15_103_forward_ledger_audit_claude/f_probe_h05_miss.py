"""Run 103 step F: why the one P-H05 trade (lc 240m->60m long, entry close 2026-05-11 10:00) was not found
after truncation. Hypothesis: window-start effect (truncated run scans from an earlier start, an earlier
lc trade is still open and un-breakeven, K=1 blocks it) rather than look-ahead.
Test: rerun the truncated cut with lookback_bars large enough that BOTH runs scan the same early history,
and list lc P-H05 trades around T in full vs truncated runs.
"""
from __future__ import annotations

import json
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
src = (HERE / "e_repro_and_truncation.py").read_text(encoding="utf-8")
src = src[: src.index('results = {"pinned_last_bar"')]  # cache + helpers only, no reruns
ns = {"__file__": str(HERE / "e_repro_and_truncation.py"), "__name__": "probe"}
exec(compile(src, "e_repro_and_truncation.py", "exec"), ns)
ssl, cfg, cut_cache, cache, wall = ns["ssl"], ns["cfg"], ns["cut_cache"], ns["cache"], ns["wall"]
T = 1778493600  # 2026-05-11 10:00 wall-clock-as-UTC
assert wall(T) == "2026-05-11 10:00", wall(T)
work = HERE / "work_state_probe"


def lc_h05(p):
    out = []
    for scope in ("rolling_window",):
        v = p["standalone_strategies"][scope]["P-H05"]
        for t in v["closed_positions"] + v["open_positions"]:
            if t["symbol"].endswith("lc") and abs(int(t["entry_close_ts"]) - T) < 40 * 86400:
                out.append({k: t.get(k) for k in ("pair", "side", "entry_close_ts", "breakeven_close_ts", "exit_close_ts", "entry_price", "sl_p", "status")})
    for t in out:
        for k in ("entry_close_ts", "breakeven_close_ts", "exit_close_ts"):
            if t[k]:
                t[k] = wall(t[k])
    return sorted(out, key=lambda x: x["entry_close_ts"])


res = {}
for lb in (900, 5000):
    full = ssl.update_shadow_strategy_ledgers(cfg, work, {k: list(v) for k, v in cache.items()}, lookback_bars=lb)
    trunc = ssl.update_shadow_strategy_ledgers(cfg, work, cut_cache(T), lookback_bars=lb)
    res[f"lookback_{lb}"] = {"full": lc_h05(full), "truncated_at_T": lc_h05(trunc)}
(HERE / "f_probe_h05_miss.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
