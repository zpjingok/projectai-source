#!/usr/bin/env python3
"""核实 Run 48 与 core_v1 的 ret_r 差异是否只是四舍五入到 4 位小数造成的。输出 rounding_check.json。"""

from __future__ import annotations

import json

import accept_core_v1 as A

cut_ts = A.wall_ts(A.CUT_FULL)
c48, cc = [], []
for code, _n, tick in A.r48.UNIVERSE_INSTRUMENTS:
    sym = f"KQ.i@{code}"
    A.R48_CUT[0] = cut_ts
    c48.extend(A.r48_cands(sym, float(tick), A.r48.get_symbol_sector_v51(sym)))
    A.R48_CUT[0] = None
    cc.extend(A.core_cands(sym, float(tick), A.CUT_FULL))
kc = {A.key(t): t for t in cc}
max_raw = max_r4 = 0.0
n_r4_diff = 0
for t in c48:
    c = kc[A.key(t)]
    max_raw = max(max_raw, abs(float(t["ret_r"]) - float(c["ret_r"])))
    d4 = abs(float(t["ret_r"]) - float(c["ret_r_rounded4"]))
    max_r4 = max(max_r4, d4)
    n_r4_diff += int(d4 > 1e-12)
out = {"trades": len(c48), "max_abs_diff_vs_core_full_precision": max_raw,
       "max_abs_diff_vs_core_rounded4": max_r4, "n_diff_vs_core_rounded4": n_r4_diff}
(A.HERE / "rounding_check.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out))
