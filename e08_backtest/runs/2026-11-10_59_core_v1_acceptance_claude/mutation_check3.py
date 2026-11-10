#!/usr/bin/env python3
"""故意放错检验 第三步（只在内存里改，不碰文件）：
M3 让小周期 K 用到"它所在的、还没收盘的那根大周期 K"（最常见的偷看未来）：
   把大小周期映射整体错一位 new_map[k] = old_map[k-1]，于是 map[T+1] 里的小周期 K 会用到包含它自己的大周期 K = T。
检验：① 全量数据上信号变了多少；② 新的 test_01（3 个截点）能不能抓到；③ 锚在信号上的截断能不能抓到。
输出 mutation3_results.json。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mutation_check as MC  # noqa: E402  (run_test01；导入时会先跑一遍 M0/M1，结果另存)
import mutation_check2 as M2  # noqa: E402  (sigs_for / anchored / key)
import e08_backtest.core_v1.data as D  # noqa: E402

orig = D.build_macro_to_micro_map


def shifted(ds_macro, ds_micro, macro_tf, enable_live_tail=False):
    exec_macro, mp, tco = orig(ds_macro, ds_micro, macro_tf, enable_live_tail=enable_live_tail)
    return exec_macro, {k: mp.get(k - 1, []) for k in mp}, tco


out = {}
total = changed = 0
for code, tick in M2.SYMS:
    sym = f"KQ.i@{code}"
    for mtf, utf in M2.core.LIVE_5_FRACTAL_PAIRS:
        a, _ = M2.sigs_for(sym, tick, mtf, utf, M2.CUT_FULL, False)
        D.build_macro_to_micro_map = shifted
        b, _ = M2.sigs_for(sym, tick, mtf, utf, M2.CUT_FULL, False)
        D.build_macro_to_micro_map = orig
        ka = {M2.key(x) for x in a}
        kb = {M2.key(x) for x in b}
        total += len(a)
        changed += len(ka ^ kb)
out["1_patch_effect_full_data"] = {"signals_unmodified": total, "signals_added_or_removed": changed}
D.build_macro_to_micro_map = shifted
out["2_new_test01_on_peeking_code"] = MC.run_test01()
out["3_anchored_on_peeking_code"] = M2.anchored(3, 11)
D.build_macro_to_micro_map = orig
out["verdict"] = {
    "test01_caught": out["2_new_test01_on_peeking_code"]["failures"] + out["2_new_test01_on_peeking_code"]["errors"] > 0,
    "anchored_caught": out["3_anchored_on_peeking_code"]["mismatches"] > 0,
}
(HERE / "mutation3_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False))
