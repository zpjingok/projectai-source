#!/usr/bin/env python3
"""故意放错检验 第二步（只在内存里改，不碰文件）：
1 改动是否生效：全量数据上，偷看版 vs 原版，有多少信号的大河状态变了。
2 "锚在信号上的截断"：随机抽一批信号，每个都把数据截在它自己的收盘时刻再算一次，信号字段必须不变。
  原版必须全部一致；偷看版必须被抓到。
输出 mutation2_results.json。
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

import e08_backtest.core_v1 as core  # noqa: E402
import e08_backtest.core_v1.features as F  # noqa: E402

CUT_FULL = "2026-11-09T15:00:00+08:00"
SYMS = [("DCE.p", 2.0), ("SHFE.ni", 10.0), ("INE.sc", 0.1), ("CFFEX.IM", 0.2), ("GFEX.lc", 50.0)]
FIELDS = ("entry_p", "risk", "river_state", "branch")
orig = F.compute_macro_river_state


def peeking(prep_macro, T_idx, side, *a, **k):
    return orig(prep_macro, min(T_idx + 1, prep_macro["n"] - 1), side, *a, **k)


def sigs_for(sym, tick, mtf, utf, cut, live_tail):
    ds_M, ds_m, pM, pm, mp, _ = core.load_pair_data(sym, mtf, utf, data_cutoff=cut, enable_live_tail=live_tail)
    s, _ = core.generate_d3_minimal_combo_signals(pM, pm, ds_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
    return s, ds_m


def key(t):
    return (t["sym"], t["pair"], int(t["entry_ts"]), int(t["side"]))


def anchored(n_per_sym: int, seed: int) -> dict:
    rng = random.Random(seed)
    checked = mism = 0
    for code, tick in SYMS:
        sym = f"KQ.i@{code}"
        for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
            full, ds_m = sigs_for(sym, tick, mtf, utf, CUT_FULL, False)
            if not full:
                continue
            for s in rng.sample(full, min(n_per_sym, len(full))):
                close_ts = int(s["entry_ts"]) + core.TF_SECONDS[utf]
                tr, _ = sigs_for(sym, tick, mtf, utf, close_ts, True)
                m = {key(x): x for x in tr}
                checked += 1
                t = m.get(key(s))
                if t is None or any(t[f] != s[f] for f in FIELDS):
                    mism += 1
    return {"signals_checked": checked, "mismatches": mism}


out = {}
changed = total = 0
for code, tick in SYMS:
    sym = f"KQ.i@{code}"
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        a, _ = sigs_for(sym, tick, mtf, utf, CUT_FULL, False)
        F.compute_macro_river_state = peeking
        b, _ = sigs_for(sym, tick, mtf, utf, CUT_FULL, False)
        F.compute_macro_river_state = orig
        kb = {key(x): x for x in b}
        total += len(a)
        changed += sum(1 for x in a if key(x) not in kb or kb[key(x)]["river_state"] != x["river_state"])
out["1_patch_effect_full_data"] = {"signals": total, "river_state_or_signal_changed": changed}
out["2a_anchored_unmodified"] = anchored(3, 11)
F.compute_macro_river_state = peeking
out["2b_anchored_peeking"] = anchored(3, 11)
F.compute_macro_river_state = orig
(HERE / "mutation2_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False))
