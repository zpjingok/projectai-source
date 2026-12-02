"""P0 Unit & Structural Audits for `rail_deep_squat_arc_v1.py` (`D-72 / D-75 / D-78 / D-80`).

Verifies:
  1. AST purity: zero `entries/` / `exits/` / `pandas` imports, zero calendar-time / gap params.
  2. Strict causality: truncation at 8 distinct cutpoints produces 0 diff on all outputs.
  3. Bit-exact affine mirror symmetry (`P' = K - P`, `sgn -> -sgn`) produces 0 diff.
  4. Bit-exact positive scale invariance (`P' = alpha * P`, `alpha > 0`) produces 0 diff.
  5. Gate 1 hit check on all 4 ZPJ real samples (1x Scale B + 2x Scale A) with 0 opposite-side FP.
"""
from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path
import sys

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from quant_lib.regimes.rail_deep_squat_arc_fsm import (  # noqa: E402
    ALL_RDS_FORMULATIONS,
    ALL_RDS_SCALES,
    F1_CORE_TOPARC_RESUME,
    F2_STRICT_RAILHOLD_TOPARC,
    F3_NO_TOPARC_CONTROL,
    RDS3_RESUME_CONFIRM,
    SCALE_20_35_DEEP_POCKET,
    SCALE_50_60_BIG_MA10_S,
    evaluate_bar_rail_deep_squat_arc,
    make_rail_deep_squat_arc_gate,
    precompute_rail_deep_squat_arc_context,
    scan_rail_deep_squat_arc_for_side,
)

MODULE_PATH = Path(__file__).resolve().parent / "rail_deep_squat_arc_v1.py"


def _make_synthetic_ohlc(n: int = 360, seed: int = 42):
    rng = np.random.default_rng(seed)
    t = np.arange(n, dtype=np.float64)
    # Trending down with two deep counter-rallies
    drift = -0.35 * t
    rally1 = 14.0 * np.exp(-0.5 * ((t - 220.0) / 7.0) ** 2)
    rally2 = 16.0 * np.exp(-0.5 * ((t - 300.0) / 8.0) ** 2)
    noise = np.cumsum(rng.normal(0.0, 0.8, size=n))
    c = 5000.0 + drift + rally1 + rally2 + noise
    o = np.empty(n, dtype=np.float64)
    o[0] = c[0]
    o[1:] = c[:-1] + rng.normal(0.0, 0.3, size=n - 1)
    spread = np.abs(rng.normal(1.2, 0.4, size=n)) + 0.3
    h = np.maximum(o, c) + spread
    l = np.minimum(o, c) - spread
    return o, h, l, c


def test_ast_purity():
    src = MODULE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden_modules = {"pandas", "datetime", "time", "calendar", "zoneinfo"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                assert root_mod not in forbidden_modules, f"Forbidden import: {alias.name}"
                assert "entries" not in alias.name and "exits" not in alias.name, f"Forbidden coupling: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root_mod = mod.split(".")[0]
            assert root_mod not in forbidden_modules, f"Forbidden import-from: {mod}"
            assert "quant_lib.entries" not in mod and "quant_lib.exits" not in mod, f"Forbidden coupling: {mod}"
    for tok in ("max_gap", "dt_sec", "weekday", "timestamp", "stop_loss", "take_profit"):
        assert tok not in src, f"Forbidden token in pure regime module: {tok}"


def test_causality_truncation():
    o, h, l, c = _make_synthetic_ohlc(360, seed=101)
    full = precompute_rail_deep_squat_arc_context(o, h, l, c)
    cutpoints = [180, 200, 215, 230, 250, 285, 310, 345]
    keys = (
        "state",
        "is_rebound_to_rail",
        "is_top_arc_armed",
        "is_resume_confirm",
        "is_resume_first",
        "is_post_preext_late",
        "post_preext_bars",
    )
    for k in cutpoints:
        sub = precompute_rail_deep_squat_arc_context(o[:k], h[:k], l[:k], c[:k])
        for sc in ALL_RDS_SCALES:
            for fm in ALL_RDS_FORMULATIONS:
                for sgn in (1, -1):
                    d_full = scan_rail_deep_squat_arc_for_side(full, sgn, scale=sc, formulation=fm)
                    d_sub = scan_rail_deep_squat_arc_for_side(sub, sgn, scale=sc, formulation=fm)
                    for key in keys:
                        assert np.array_equal(d_full[key][:k], d_sub[key]), (
                            f"Causality violation at cut={k}, {sc}, {fm}, sgn={sgn}, key={key}"
                        )


def test_mirror_and_scale_invariance():
    o, h, l, c = _make_synthetic_ohlc(360, seed=202)
    base = precompute_rail_deep_squat_arc_context(o, h, l, c)

    # Affine mirror: P' = K - P (highs and lows swap)
    K = 12345.67
    mir = precompute_rail_deep_squat_arc_context(K - o, K - l, K - h, K - c)

    # Positive scale: P'' = alpha * P
    alpha = 7.25
    scl = precompute_rail_deep_squat_arc_context(alpha * o, alpha * h, alpha * l, alpha * c)

    keys = (
        "state",
        "is_rebound_to_rail",
        "is_top_arc_armed",
        "is_resume_confirm",
        "is_resume_first",
        "is_post_preext_late",
        "post_preext_bars",
    )
    for sc in ALL_RDS_SCALES:
        for fm in ALL_RDS_FORMULATIONS:
            for sgn in (1, -1):
                db = scan_rail_deep_squat_arc_for_side(base, sgn, scale=sc, formulation=fm)
                dm = scan_rail_deep_squat_arc_for_side(mir, -sgn, scale=sc, formulation=fm)
                ds = scan_rail_deep_squat_arc_for_side(scl, sgn, scale=sc, formulation=fm)
                for key in keys:
                    assert np.array_equal(db[key], dm[key]), (
                        f"Mirror mismatch: {sc}, {fm}, sgn={sgn}, key={key}"
                    )
                    assert np.array_equal(db[key], ds[key]), (
                        f"Scale mismatch: {sc}, {fm}, sgn={sgn}, key={key}"
                    )


def test_gate_and_evaluate_api():
    o, h, l, c = _make_synthetic_ohlc(260, seed=303)
    ctx = precompute_rail_deep_squat_arc_context(o, h, l, c)
    g_res = make_rail_deep_squat_arc_gate(SCALE_50_60_BIG_MA10_S, F2_STRICT_RAILHOLD_TOPARC, "resume_confirm")
    g_veto = make_rail_deep_squat_arc_gate(SCALE_50_60_BIG_MA10_S, F2_STRICT_RAILHOLD_TOPARC, "veto_counter_rebound")
    ev = evaluate_bar_rail_deep_squat_arc(ctx, 250, -1)
    assert isinstance(ev["state"], int)
    assert isinstance(g_res(ctx, 250, -1), bool)
    assert isinstance(g_veto(ctx, 250, 1), bool)


def test_four_zpj_real_samples():
    """Verify Gate 1 hit on all 4 ZPJ samples (1x Scale B & 2x Scale A) with 0 opposite-side FP."""
    cases = [
        ("KQ.i@DCE.p", "s120m", "2026-11-12 09:00", "2026-11-20 09:00", -1, SCALE_50_60_BIG_MA10_S),
        ("KQ.i@CFFEX.IM", "s120m", "2026-11-10 09:00", "2026-11-17 15:00", -1, SCALE_50_60_BIG_MA10_S),
        ("KQ.i@CFFEX.IM", "30m", "2026-11-24 09:30", "2026-11-25 15:00", -1, SCALE_50_60_BIG_MA10_S),
        ("KQ.i@SHFE.sn", "s60m", "2026-11-24 11:00", "2026-11-25 09:00", -1, SCALE_50_60_BIG_MA10_S),
        ("KQ.i@DCE.p", "s240m", "2026-11-12 09:00", "2026-11-20 09:00", -1, SCALE_20_35_DEEP_POCKET),
        ("KQ.i@CFFEX.IM", "s240m", "2026-11-10 09:00", "2026-11-17 15:00", -1, SCALE_20_35_DEEP_POCKET),
        ("KQ.i@CFFEX.IM", "s60m", "2026-11-24 09:30", "2026-11-25 15:00", -1, SCALE_20_35_DEEP_POCKET),
        ("KQ.i@SHFE.sn", "s120m", "2026-11-24 11:00", "2026-11-25 09:00", -1, SCALE_20_35_DEEP_POCKET),
    ]
    for sym, fq, t0, t1, sgn, sc in cases:
        res = data_adapter.bars(ROOT, sym, fq, limit=4000, contract_id=f"tianqin:{sym}")
        bars = res["bars"] if isinstance(res, dict) else res
        o = np.array([b["open"] for b in bars], dtype=np.float64)
        h = np.array([b["high"] for b in bars], dtype=np.float64)
        l = np.array([b["low"] for b in bars], dtype=np.float64)
        c = np.array([b["close"] for b in bars], dtype=np.float64)
        ts = [datetime.fromtimestamp(int(b["time"]), tz=timezone.utc).strftime("%Y-%m-%d %H:%M") for b in bars]
        idxs = [i for i, s in enumerate(ts) if t0 <= s <= t1]
        assert len(idxs) > 0, f"No bars in window for {sym} {fq}"
        ctx = precompute_rail_deep_squat_arc_context(o, h, l, c)
        d_same = scan_rail_deep_squat_arc_for_side(
            ctx, sgn, scale=sc, formulation=F2_STRICT_RAILHOLD_TOPARC
        )
        d_opp = scan_rail_deep_squat_arc_for_side(
            ctx, -sgn, scale=sc, formulation=F2_STRICT_RAILHOLD_TOPARC
        )
        hits_same = [ts[i] for i in idxs if d_same["is_resume_confirm"][i]]
        hits_opp = [ts[i] for i in idxs if d_opp["is_resume_confirm"][i]]
        print(f"[Gate1 {sc} F2] {sym} {fq}: same_hits={hits_same}, opp_fp={hits_opp}")
        assert len(hits_same) >= 1, f"Missed ZPJ sample {sym} {fq} ({sc}) in [{t0}..{t1}]"
        assert len(hits_opp) == 0, f"Opposite FP on {sym} {fq} ({sc}): {hits_opp}"


if __name__ == "__main__":
    test_ast_purity()
    print("test_ast_purity OK")
    test_causality_truncation()
    print("test_causality_truncation OK")
    test_mirror_and_scale_invariance()
    print("test_mirror_and_scale_invariance OK")
    test_gate_and_evaluate_api()
    print("test_gate_and_evaluate_api OK")
    test_four_zpj_real_samples()
    print("test_four_zpj_real_samples OK")
    print("ALL TESTS PASSED")
