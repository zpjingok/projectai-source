#!/usr/bin/env python3
"""故意放错检验（只在内存里改，不碰任何文件）：
M1 把大河状态改成偷看下一根大周期 K（T -> T+1），新的 test_01 必须报红；
M0 不改任何东西时 test_01 必须通过（对照）。
输出 mutation_results.json。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

import e08_backtest.core_v1.features as F  # noqa: E402
from e08_backtest.core_v1.tests import test_core_v1 as T  # noqa: E402


def run_test01() -> dict:
    suite = unittest.TestSuite()
    cls = next(c for c in vars(T).values() if isinstance(c, type) and issubclass(c, unittest.TestCase) and hasattr(c, "test_01_no_lookahead_truncation_invariance"))
    suite.addTest(cls("test_01_no_lookahead_truncation_invariance"))
    res = unittest.TextTestRunner(verbosity=0, stream=open("/dev/null", "w")).run(suite)
    return {"ran": res.testsRun, "failures": len(res.failures), "errors": len(res.errors),
            "first_message": (res.failures or res.errors or [[None, ""]])[0][1].strip().splitlines()[-1][:200] if (res.failures or res.errors) else ""}


out = {"M0_unmodified": run_test01()}
orig = F.compute_macro_river_state


def peeking(prep_macro, T_idx, side, *a, **k):
    return orig(prep_macro, min(T_idx + 1, prep_macro["n"] - 1), side, *a, **k)


F.compute_macro_river_state = peeking
out["M1_river_peeks_next_macro_bar"] = run_test01()
F.compute_macro_river_state = orig
out["verdict"] = {"M0_passes": out["M0_unmodified"]["failures"] + out["M0_unmodified"]["errors"] == 0,
                  "M1_caught": out["M1_river_peeks_next_macro_bar"]["failures"] + out["M1_river_peeks_next_macro_bar"]["errors"] > 0}
(HERE / "mutation_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False))
