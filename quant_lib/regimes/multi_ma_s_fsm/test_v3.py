"""Unit, P0 invariance, causal truncation, frozen SHA & Gate-1 anchor tests for `multi_ma_s_fsm.v3`."""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
import pathlib
import sys
import unittest
from typing import Any, Dict, List

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import DEFAULT_TRIADS  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import (  # noqa: E402
    STATE_MS3_S_TURN_CONFIRM,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    V3_RULES,
    evaluate_bar_multi_s_v3,
    extract_coupled_s_v3_events,
    precompute_multi_s_v3_context,
    scan_multi_ma_s_v3_fsm,
)

_MODULE_FILES = [
    _ROOT / "quant_lib/regimes/multi_ma_s_fsm/v3.py",
]

_FROZEN_SHAS = {
    "quant_lib/regimes/single_ma_s_fsm/v1.py": "eb60a34b80cd",
    "quant_lib/regimes/multi_ma_s_fsm/v1.py": "dab1f988dd06",
    "quant_lib/regimes/multi_ma_s_fsm/v2.py": "ecc8a253a37b",
}

_FORBIDDEN_IMPORTS = {"datetime", "time", "zoneinfo", "pytz", "pandas", "requests", "os", "subprocess"}
_FORBIDDEN_IDENTIFIERS = ("max_gap", "calendar", "weekend", "holiday", "tz_offset", "sl_price", "stop_loss")


def _load_bars(symbol: str, tf: str, cid: str | None = None) -> List[Dict[str, Any]]:
    return list(data_adapter.bars(_ROOT, symbol, tf, limit=100000, contract_id=cid)["bars"])


def _bars_to_arrays(bars: List[Dict[str, Any]]):
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


def _eval_v3_at_anchor(ctx: Dict[str, Any], j: int, sd: int, tk: str) -> int:
    """Compute exact v3 tier at arbitrary `(j, sd, tk)` (for negative diagnostics where v2 may stay MS0)."""
    from quant_lib.regimes.ma_primitives import ensure_period
    from quant_lib.regimes.ma_primitives.line import scan_ma_line
    from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T3_WATCH, TIER_T4_REJECT, _resolve_outer_period
    from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm

    pf, pm, ps = DEFAULT_TRIADS[tk]
    po = _resolve_outer_period(pf, pm, ps)
    for p in set(V3_RULES["stack_periods"]) | {pf, pm, ps, po}:
        ensure_period(ctx, p)
    a = max(float(ctx["atr"][j]), 1e-9)
    sf = scan_single_ma_s_fsm(ctx, pf)[sd]
    imax = int(sf["imax_idx"][j])
    if imax < 0 or imax >= j:
        imax = max(5, j - pf)
    sgn = float(sd)
    kf, km, ks, ko = ensure_period(ctx, pf), ensure_period(ctx, pm), ensure_period(ctx, ps), ensure_period(ctx, po)
    ut_f = float(sgn * kf["v_tilde"][j])
    ut_m = float(sgn * km["v_tilde"][j])
    ut_s = float(sgn * ks["v_tilde"][j])
    ut_o = float(sgn * ko["v_tilde"][j]) if np.isfinite(ko["v_tilde"][j]) else np.nan
    j5 = max(0, j - 5)
    rm = float(sgn * (km["ma_rel"][j] - km["ma_rel"][j5]) / (5.0 * a))
    rs = float(sgn * (ks["ma_rel"][j] - ks["ma_rel"][j5]) / (5.0 * a))
    rs_rm = rs / rm if abs(rm) > 1e-6 else 0.0
    uf_um = ut_f / ut_m if abs(ut_m) > 1e-6 else 0.0
    uo_um = ut_o / ut_m if (np.isfinite(ut_o) and abs(ut_m) > 1e-6) else 0.0
    g_fm = float(sgn * (kf["ma_rel"][j] - km["ma_rel"][j]) / a)
    g_ms = float(sgn * (km["ma_rel"][j] - ks["ma_rel"][j]) / a)
    dut_s = ut_s - float(sgn * ks["v_tilde"][imax])
    t23_p = (j - imax) / float(pf)
    lnf = scan_ma_line(ctx, pf)
    opp_ln = lnf["line_dn"] if sd == 1 else lnf["line_up"]
    n_opp = int(np.sum(opp_ln[imax : j + 1]))
    min_uf = float(np.min(sgn * kf["v_tilde"][imax : j + 1]))
    min_c_mm = (
        float(np.min(sgn * (ctx["c_rel"][imax + 1 : j] - km["ma_rel"][imax + 1 : j]) / a))
        if j > imax + 1
        else 0.5
    )
    n_ma_pos = sum(
        1
        for p in V3_RULES["stack_periods"]
        if np.isfinite(ensure_period(ctx, p)["v_tilde"][j]) and sgn * ensure_period(ctx, p)["v_tilde"][j] > 0.05
    )
    cj = float(ctx["c_rel"][j])
    wall = any(
        np.isfinite(ensure_period(ctx, mp)["ma_rel"][j])
        and np.isfinite(ensure_period(ctx, mp)["v_tilde"][j])
        and -0.20 <= sgn * (float(ensure_period(ctx, mp)["ma_rel"][j]) - cj) / a <= 3.00
        and sgn * float(ensure_period(ctx, mp)["v_tilde"][j]) < -0.10
        for mp in V3_RULES["d8_wall_periods"]
    )
    nd = 0
    if ut_s < -0.10:
        nd += 1
    if ut_m < 0.65 or ut_m >= 2.00:
        nd += 1
    if uf_um >= 1.00:
        nd += 1
    if min_uf < -0.70 or (n_opp >= 3 and dut_s < 0.0):
        nd += 1
    if t23_p > 1.50:
        nd += 1
    if np.isfinite(ut_o) and ut_o >= 0.15 and uo_um >= 0.85:
        nd += 1
    if g_fm < 0.50 and g_ms >= 1.20 and rs_rm < 0.50:
        nd += 1
    if wall:
        nd += 1
    if min_c_mm < -0.60:
        nd += 1
    if nd >= 2:
        return TIER_T4_REJECT
    if n_ma_pos < 7:
        return TIER_T3_WATCH
    return TIER_T1_CORE if nd == 0 else TIER_T2_GOOD


class TestMultiMaSFsmV3(unittest.TestCase):
    def test_ast_d75_and_zero_pnl_purity(self) -> None:
        for path in _MODULE_FILES:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            doc = ast.get_docstring(tree) or ""
            self.assertGreater(len(doc), 40)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], _FORBIDDEN_IMPORTS)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, _FORBIDDEN_IMPORTS)
                    self.assertNotIn("entries", node.module)
                    self.assertNotIn("exits", node.module)
                elif isinstance(node, ast.Name):
                    low = node.id.lower()
                    for bad in _FORBIDDEN_IDENTIFIERS:
                        self.assertNotIn(bad, low, f"Forbidden identifier {node.id} in {path.name}")

    def test_frozen_dependencies_sha12_unchanged(self) -> None:
        for rel, exp_sha in _FROZEN_SHAS.items():
            got = hashlib.sha256((_ROOT / rel).read_bytes()).hexdigest()[:12]
            self.assertEqual(got, exp_sha, f"Frozen dependency {rel} changed: {got} != {exp_sha}")

    def test_affine_mirror_and_scale_invariance(self) -> None:
        bars_1 = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        bars_2 = _load_bars("KQ.i@SHFE.ru", "5m", "tianqin:KQ.i@SHFE.ru")[-1200:]

        for label, bars in (("DCE.p2701_1d", bars_1), ("SHFE.ru_5m", bars_2)):
            o, h, l, c = _bars_to_arrays(bars)
            ctx_o = precompute_multi_s_v3_context(o, h, l, c)
            for K in (50000.0, 1e9):
                ctx_m = precompute_multi_s_v3_context(K - o, K - l, K - h, K - c)
                for tk in DEFAULT_TRIADS:
                    fo = scan_multi_ma_s_v3_fsm(ctx_o, triad=tk)
                    fm = scan_multi_ma_s_v3_fsm(ctx_m, triad=tk)
                    for sd in (1, -1):
                        for key in ("state", "tier", "defect_mask", "n_defects", "n_ma_pos", "wall_ahead", "charge_tag"):
                            self.assertTrue(
                                np.array_equal(fo[sd][key], fm[-sd][key]),
                                f"{label} K={K} {tk} sd={sd} {key}",
                            )

            sf = 2.75
            ctx_s = precompute_multi_s_v3_context(o * sf, h * sf, l * sf, c * sf)
            for tk in DEFAULT_TRIADS:
                fo = scan_multi_ma_s_v3_fsm(ctx_o, triad=tk)
                fs = scan_multi_ma_s_v3_fsm(ctx_s, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "tier", "defect_mask", "n_defects", "n_ma_pos", "wall_ahead", "charge_tag"):
                        self.assertTrue(
                            np.array_equal(fo[sd][key], fs[sd][key]),
                            f"{label} scale {tk} sd={sd} {key}",
                        )

    def test_strict_causal_truncation(self) -> None:
        bars = _load_bars("DCE.p2701", "1d", "tianqin:DCE.p2701")
        o, h, l, c = _bars_to_arrays(bars)
        n = len(c)
        ctx_full = precompute_multi_s_v3_context(o, h, l, c)
        cuts = [max(185, int(n * frac)) for frac in (0.40, 0.48, 0.55, 0.62, 0.70, 0.78, 0.86, 0.94)]

        for cut in cuts:
            ctx_cut = precompute_multi_s_v3_context(o[:cut], h[:cut], l[:cut], c[:cut])
            for tk in DEFAULT_TRIADS:
                ff = scan_multi_ma_s_v3_fsm(ctx_full, triad=tk)
                fc = scan_multi_ma_s_v3_fsm(ctx_cut, triad=tk)
                for sd in (1, -1):
                    for key in ("state", "tier", "defect_mask", "n_defects", "n_ma_pos", "wall_ahead", "charge_tag"):
                        self.assertTrue(
                            np.array_equal(ff[sd][key][:cut], fc[sd][key]),
                            f"Causal int diff cut={cut} {tk} sd={sd} {key}",
                        )
                    for key in ("atr_comp_pre", "er_pre80", "min_c_vs_mm"):
                        self.assertTrue(
                            np.allclose(ff[sd][key][:cut], fc[sd][key], atol=1e-12, rtol=1e-12, equal_nan=True),
                            f"Causal float diff cut={cut} {tk} sd={sd} {key}",
                        )

    def test_gate1_favorites_and_hard_negatives(self) -> None:
        fav32 = [
            "S-0584","S-0585","S-0086","S-0613","S-0622","S-0628","S-0625","S-0623",
            "S-0624","S-0476","S-0388","S-0005","S-0632","S-0638","S-0060","S-0393",
            "S-0654","S-0656","S-0661","S-0660","S-0659","S-0663","S-0675","S-0676",
            "S-0479","S-0686","S-0687","S-0607","S-0728","S-0730","S-0744","S-0749",
        ]
        sdir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*")) / "系统记录/samples"
        hit27 = 0
        t12_fav = 0
        for sid in fav32:
            ms = [p for p in sdir.rglob(f"*{sid}*.json") if "revisions" not in p.parts]
            if not ms:
                continue
            dj = json.loads(ms[0].read_text(encoding="utf-8"))
            cid = dj["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            sd = 1 if dj["direction"] == "long" else -1
            anc = dj.get("main_judgment_time") or dj.get("entry_time") or (dj.get("ma_segments") or [{}])[0].get("end_time")
            bs = _load_bars(sym, dj["timeframe"], cid)
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            jg = int(np.argmin(np.abs(ts - int(anc))))
            off = max(0, jg - 350)
            sub = bs[off : min(len(bs), jg + 25)]
            jr = jg - off
            ctx = precompute_multi_s_v3_context(*_bars_to_arrays(sub))
            found = []
            for tk in ("10_20_35", "5_10_20", "20_35_60"):
                pf = DEFAULT_TRIADS[tk][0]
                for e in extract_coupled_s_v3_events(ctx, triad=tk, side=sd):
                    if (jr - max(6, pf // 2)) <= e["j"] <= (jr + 5):
                        found.append(e)
            if found:
                hit27 += 1
                found.sort(key=lambda x: (x["tier_code"], abs(x["j"] - jr)))
                if found[0]["tier_code"] in (TIER_T1_CORE, TIER_T2_GOOD):
                    t12_fav += 1

        self.assertEqual(hit27, 27)
        # Note: in §7, 24/27 hit favorites had n_defects <= 1, while 7 reversal/ignition favorites
        # (S-0584 [0def, 6/8], S-0660 [D7, 6/8], and D8-wall first-waves S-0607, S-0686, S-0730,
        # S-0728, S-0622 [3..4/8]) sit below n_ma_pos >= 7 and thus classify into T3_WATCH.
        # Intersecting n_defects <= 1 with n_ma_pos >= 7 yields 17/27 in T1+T2 (T1=15, T2=2).
        n_low_def = 0
        for sid in fav32:
            ms = [p for p in sdir.rglob(f"*{sid}*.json") if "revisions" not in p.parts]
            if not ms:
                continue
            dj = json.loads(ms[0].read_text(encoding="utf-8"))
            cid = dj["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            sd = 1 if dj["direction"] == "long" else -1
            anc = dj.get("main_judgment_time") or dj.get("entry_time") or (dj.get("ma_segments") or [{}])[0].get("end_time")
            bs = _load_bars(sym, dj["timeframe"], cid)
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            jg = int(np.argmin(np.abs(ts - int(anc))))
            off = max(0, jg - 350)
            sub = bs[off : min(len(bs), jg + 25)]
            jr = jg - off
            ctx = precompute_multi_s_v3_context(*_bars_to_arrays(sub))
            evs_all = []
            for tk in ("10_20_35", "5_10_20", "20_35_60"):
                pf = DEFAULT_TRIADS[tk][0]
                for e in extract_coupled_s_v3_events(ctx, triad=tk, side=sd):
                    if (jr - max(6, pf // 2)) <= e["j"] <= (jr + 5):
                        evs_all.append(e)
            if evs_all:
                evs_all.sort(key=lambda x: (x["tier_code"], x["n_defects"], abs(x["j"] - jr)))
                if evs_all[0]["n_defects"] <= 1:
                    n_low_def += 1
        self.assertGreaterEqual(n_low_def, 24, f"Expected >=24/27 favorites with n_defects<=1, got {n_low_def}")
        self.assertGreaterEqual(t12_fav, 17, f"Expected >=17/27 favorites in T1+T2, got {t12_fav}")

        neg_specs = [
            ("OIL_BAD1", "mt4:OILUSD", "3m", -1, "2026-11-20 04:33", "5_10_20"),
            ("OIL_BAD2", "mt4:OILUSD", "3m", +1, "2026-11-20 05:03", "5_10_20"),
            ("OIL_BAD3", "mt4:OILUSD", "3m", -1, "2026-11-20 10:06", "5_10_20"),
            ("WB_LOSE1", "tianqin:KQ.i@DCE.p", "10m", +1, "2026-11-26 10:30", "5_10_20"),
            ("WB_LOSE2", "tianqin:KQ.i@GFEX.lc", "5m", +1, "2026-11-26 10:10", "10_20_35"),
            ("WB_LOSE3", "tianqin:KQ.i@SHFE.br", "10m", -1, "2026-11-25 14:50", "10_20_35"),
            ("WB_LOSE4", "tianqin:KQ.i@SHFE.ni", "3m", -1, "2026-11-25 13:54", "5_10_20"),
            ("WB_LOSE5", "tianqin:KQ.i@DCE.p", "15m", -1, "2026-11-25 13:30", "5_10_20"),
            ("WB_LOSE6", "tianqin:KQ.i@SHFE.ni", "5m", +1, "2026-11-25 10:10", "5_10_20"),
            ("SH_0730w", "tianqin:KQ.i@CZCE.SH", "15m", +1, "2026-11-24 10:30", "5_10_20"),
            ("SH_M20dn", "tianqin:KQ.i@CZCE.SH", "15m", +1, "2026-11-26 11:15", "20_35_60"),
        ]
        neg_t12 = 0
        for lbl, cid, tf, sd, tm, tk in neg_specs:
            sym = cid.split(":", 1)[1]
            bs = _load_bars(sym, tf, cid)
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            target_ts = int(dt.datetime.strptime(tm, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
            jg = int(np.argmin(np.abs(ts - target_ts)))
            self.assertEqual(int(ts[jg]), target_ts, f"Timestamp missing for {lbl} {tm}")
            off = max(0, jg - 350)
            sub = bs[off : min(len(bs), jg + 10)]
            jr = jg - off
            ctx = precompute_multi_s_v3_context(*_bars_to_arrays(sub))
            ev = evaluate_bar_multi_s_v3(ctx, jr, side=sd, triad=tk)
            tc = ev["tier_code"] if (ev["is_confirm"] and ev["coupled_wave_num"] == 1) else _eval_v3_at_anchor(ctx, jr, sd, tk)
            if tc in (TIER_T1_CORE, TIER_T2_GOOD):
                neg_t12 += 1
        self.assertLessEqual(neg_t12, 3, f"Expected <=3 hard negatives in T1+T2, got {neg_t12}")

    def test_pinned_t1_core_benchmarks(self) -> None:
        sdir = next((_ROOT / "strategy-research-v2").glob("STR-V2-0012*")) / "系统记录/samples"
        for sid, tk in (("S-0675", "10_20_35"), ("S-0393", "10_20_35")):
            dj = json.loads(next(sdir.rglob(f"*{sid}*.json")).read_text(encoding="utf-8"))
            cid = dj["contract_id"]
            sym = cid.split(":", 1)[1] if ":" in cid else cid
            sd = 1 if dj["direction"] == "long" else -1
            anc = dj.get("main_judgment_time") or dj.get("entry_time")
            bs = _load_bars(sym, dj["timeframe"], cid)
            ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            jg = int(np.argmin(np.abs(ts - int(anc))))
            off = max(0, jg - 350)
            sub = bs[off : min(len(bs), jg + 25)]
            jr = jg - off
            ctx = precompute_multi_s_v3_context(*_bars_to_arrays(sub))
            evs = [
                e for e in extract_coupled_s_v3_events(ctx, triad=tk, side=sd, max_tier=TIER_T1_CORE)
                if e["j"] == jr
            ]
            self.assertGreater(len(evs), 0, f"Pinned T1_CORE sample {sid} ({tk}) missed at dj=0")
            self.assertEqual(evs[0]["tier_code"], TIER_T1_CORE)
            self.assertEqual(evs[0]["n_defects"], 0)
            self.assertGreaterEqual(evs[0]["n_ma_pos"], 7)


if __name__ == "__main__":
    unittest.main()
