#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
D-60 Layer ②: Static Background Scorer (`s_background_scorer.py`)
Evaluates background alignment around an active S-trend signal `(f, s)` at bar `J`:
1. Mid-MA Straightness (`mid_straight` on `[tc, J]`):
   - Linear fit R² of MA_s (`r2_mid_line >= 0.985`), min speed > 0.02 ATR/bar,
     and Stage-2 speed retention `min(vs_s2) / mean(vs_s1) >= 0.75`.
2. Immediate Underpinning Pair `(s, s_next)` (`base_pair` on `[t_peak, J]`):
   - `g_base(J) >= 0.15 ATR`, `g_base(J) - g_base(t_peak) >= 0.15 ATR`,
     monotone expansion (`min(dg_base_s2) >= -0.01`), and `v_snext(J) > -0.005`.
3. Non-Overlapping Orthogonal 4-Gear Fan Chain (`10/20`, `20/35`, `35/60`, `60/120`):
   - Plus ZPJ 5-item background score (5 pts mid-MA straight + 70 pts across `20/35`, `20/50`, `35/60`, `35/120`;
     with 50 pts Layer-① S-gate => 125 pts total).
4. Layer Sizing Decision (`layers` in {0, 1, 2, 3}):
   - 0 layers if `not s_gate_ok`
   - 3 layers: full orthogonal fan resonance (`n_ortho_active >= 3` or macro `35/60 + 60/120(or 35/120)` active)
   - 2 layers: immediate base expanding + at least 1 outer fan active, or `zpj_bg_pts >= 35`
   - 1 layer: pure S-trend entry without broad background alignment
"""
from __future__ import annotations

import glob
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

BG_MAS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120)
NEXT_MA_MAP: Dict[int, int] = {5: 10, 10: 20, 20: 35, 35: 60, 60: 120}
ORTHO_GEARS: Tuple[Tuple[int, int], ...] = ((10, 20), (20, 35), (35, 60), (60, 120))
ALL_FAN_PAIRS: Tuple[Tuple[int, int], ...] = (
    (10, 20),
    (20, 35),
    (20, 50),
    (35, 60),
    (35, 120),
    (60, 120),
)
ZPJ_FAN_WEIGHTS: Dict[Tuple[int, int], int] = {
    (20, 35): 15,
    (20, 50): 20,
    (35, 60): 20,
    (35, 120): 15,
}


def _ensure_ma(ser: Dict[str, Any], period: int) -> np.ndarray:
    """Return MA array for `period`, computing simple MA from closes if not cached in `ser["M"]`."""
    M = ser["M"]
    if period in M:
        return np.asarray(M[period], dtype=float)
    C = np.asarray(ser["C"], dtype=float)
    out = np.full(len(C), np.nan, dtype=float)
    if len(C) >= period:
        cs = np.cumsum(np.insert(C, 0, 0.0))
        out[period - 1 :] = (cs[period:] - cs[:-period]) / float(period)
    M[period] = out
    return out


def _get_atr_array(ser: Dict[str, Any]) -> np.ndarray:
    """Compute or retrieve ATR14 array consistent with PairView (`ser["prep"]` or raw bars)."""
    bars = ser["prep"]["_bars"]
    n = len(bars)
    if "_atr14" in ser:
        return np.asarray(ser["_atr14"], dtype=float)
    hi = np.array([float(b["high"]) for b in bars], dtype=float)
    lo = np.array([float(b["low"]) for b in bars], dtype=float)
    cl = np.array([float(b["close"]) for b in bars], dtype=float)
    tr = np.empty(n, dtype=float)
    tr[0] = hi[0] - lo[0]
    if n > 1:
        prev_c = cl[:-1]
        tr[1:] = np.maximum(hi[1:] - lo[1:], np.maximum(np.abs(hi[1:] - prev_c), np.abs(lo[1:] - prev_c)))
    atr = np.full(n, np.nan, dtype=float)
    if n >= 14:
        cs = np.cumsum(np.insert(tr, 0, 0.0))
        atr[13:] = (cs[14:] - cs[:-14]) / 14.0
    ser["_atr14"] = atr
    return atr


def _check_pair_fan(
    ser: Dict[str, Any],
    J: int,
    a: int,
    b: int,
    side: int,
    atr_med: float,
) -> Dict[str, Any]:
    """Check fan state of MA pair `(a, b)` at bar `J`."""
    ma_a = _ensure_ma(ser, a)
    ma_b = _ensure_ma(ser, b)
    key = f"{a}/{b}"
    if J < 3 or not np.isfinite(ma_a[J]) or not np.isfinite(ma_b[J]) or not np.isfinite(ma_a[J - 3]) or not np.isfinite(ma_b[J - 3]):
        return {"pair": key, "g_J": None, "dg3": None, "va_J": None, "vb_J": None, "fan_on": False}
    g_J = float(side * (ma_a[J] - ma_b[J]) / atr_med)
    g_m3 = float(side * (ma_a[J - 3] - ma_b[J - 3]) / atr_med)
    dg3 = g_J - g_m3
    va = float(side * (ma_a[J] - ma_a[J - 1]) / atr_med)
    vb = float(side * (ma_b[J] - ma_b[J - 1]) / atr_med)
    on = bool(g_J >= 0.10 and dg3 > 0.03 and va > 0.0 and vb > -0.005)
    return {
        "pair": key,
        "g_J": round(g_J, 3),
        "dg3": round(dg3, 3),
        "va_J": round(va, 3),
        "vb_J": round(vb, 3),
        "fan_on": on,
    }


def score_s_background(
    ser: Dict[str, Any],
    J: int,
    f: int,
    s: int,
    side: int,
    tc: int,
    t_peak: int,
    t_trough: int,
    s_gate_ok: bool = True,
    atr_arr: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """
    Evaluate D-60 Layer ② static background alignment for an active S-pair `(f, s)` at bar `J`.
    """
    if atr_arr is None:
        atr_arr = _get_atr_array(ser)
    atr_slice = atr_arr[max(0, tc) : J + 1]
    valid_atr = atr_slice[np.isfinite(atr_slice) & (atr_slice > 0)]
    atr_med = float(np.median(valid_atr)) if len(valid_atr) > 0 else float(atr_arr[J])
    if not np.isfinite(atr_med) or atr_med <= 0:
        atr_med = 1e-6

    # 1. Mid-MA Straightness on [tc, J]
    ma_s = _ensure_ma(ser, s)
    ms_seg = side * np.asarray(ma_s[tc : J + 1], dtype=float) / atr_med
    if len(ms_seg) >= 4 and not np.isnan(ms_seg).any():
        tx = np.linspace(0.0, 1.0, len(ms_seg))
        p1 = np.polyval(np.polyfit(tx, ms_seg, 1), tx)
        denom = max(float(np.sum((ms_seg - np.mean(ms_seg)) ** 2)), 1e-9)
        r2_mid_line = float(1.0 - float(np.sum((ms_seg - p1) ** 2)) / denom)
    else:
        r2_mid_line = 0.0

    vs_seg = np.diff(ms_seg)
    s1_len = max(1, min(len(vs_seg) - 1, t_peak - tc))
    vs_s1 = vs_seg[:s1_len]
    vs_s2 = vs_seg[s1_len:] if len(vs_seg) > s1_len else vs_seg[-1:]
    vs1_mean = float(np.mean(vs_s1)) if len(vs_s1) else 0.0
    vs2_min = float(np.min(vs_s2)) if len(vs_s2) else 0.0
    vs_ret = float(vs2_min / max(vs1_mean, 1e-6)) if vs1_mean > 0 else 0.0
    is_mid_straight = bool(
        len(vs_seg) >= 3
        and r2_mid_line >= 0.985
        and float(np.min(vs_seg)) > 0.02
        and vs_ret >= 0.75
    )

    # 2. Immediate Underpinning Pair (s, s_next) on [t_peak, J]
    s_next = NEXT_MA_MAP.get(s)
    is_base_expanding = False
    base_gap_J = 0.0
    base_gain_s2 = 0.0
    base_monotone = False
    v_snext_J = 0.0
    if s_next is not None:
        ma_sn = _ensure_ma(ser, s_next)
        if np.isfinite(ma_sn[t_peak]) and np.isfinite(ma_sn[J]) and np.isfinite(ma_sn[J - 1]):
            g_base_seq = [float(side * (ma_s[t] - ma_sn[t]) / atr_med) for t in range(t_peak, J + 1)]
            base_gap_J = float(g_base_seq[-1])
            base_gain_s2 = float(g_base_seq[-1] - g_base_seq[0])
            dg_base_s2 = np.diff(g_base_seq) if len(g_base_seq) >= 2 else [0.0]
            base_monotone = bool(len(dg_base_s2) > 0 and min(dg_base_s2) >= -0.01)
            v_snext_J = float(side * (ma_sn[J] - ma_sn[J - 1]) / atr_med)
            is_base_expanding = bool(
                base_gap_J >= 0.15
                and base_gain_s2 >= 0.15
                and base_monotone
                and v_snext_J > -0.005
            )

    # 3. Fan Status across orthogonal & ZPJ reference pairs
    fan_map: Dict[str, Dict[str, Any]] = {}
    for a, b in ALL_FAN_PAIRS:
        st = _check_pair_fan(ser, J, a, b, side, atr_med)
        fan_map[st["pair"]] = st

    ortho_slower_gears = [(a, b) for (a, b) in ORTHO_GEARS if a >= s]
    n_ortho_active = sum(1 for (a, b) in ortho_slower_gears if fan_map[f"{a}/{b}"]["fan_on"])
    n_outer_active = sum(1 for (a, b) in ortho_slower_gears if a > s and fan_map[f"{a}/{b}"]["fan_on"])

    zpj_bg_pts = (5 if is_mid_straight else 0) + sum(
        w for (a, b), w in ZPJ_FAN_WEIGHTS.items() if fan_map[f"{a}/{b}"]["fan_on"]
    )
    zpj_total_pts = (50 if s_gate_ok else 0) + zpj_bg_pts

    # 4. Layer Sizing Decision (0..3)
    if not s_gate_ok:
        layers = 0
        tier_label = "0层 (无S不进)"
    elif (n_ortho_active >= 3) or (
        s >= 10
        and n_ortho_active >= 2
        and fan_map["35/60"]["fan_on"]
        and (fan_map["60/120"]["fan_on"] or fan_map["35/120"]["fan_on"])
    ):
        layers = 3
        tier_label = "3层仓 (全扇形彩虹共振)"
    elif (is_base_expanding and n_outer_active >= 1) or (zpj_bg_pts >= 35):
        layers = 2
        tier_label = "2层仓 (托底+中段成扇)"
    else:
        layers = 1
        tier_label = "1层仓 (纯S初段起涨)"

    return {
        "s_gate_ok": bool(s_gate_ok),
        "atr_med": round(atr_med, 4),
        "mid_ma": int(s),
        "s_next": int(s_next) if s_next is not None else None,
        "r2_mid_line": round(r2_mid_line, 4),
        "vs1_mean": round(vs1_mean, 4),
        "vs2_min": round(vs2_min, 4),
        "vs_ret": round(vs_ret, 3),
        "is_mid_straight": is_mid_straight,
        "base_gap_J": round(base_gap_J, 3),
        "base_gain_s2": round(base_gain_s2, 3),
        "base_monotone": base_monotone,
        "v_snext_J": round(v_snext_J, 4),
        "is_base_expanding": is_base_expanding,
        "ortho_slower_count": len(ortho_slower_gears),
        "n_ortho_active": int(n_ortho_active),
        "n_outer_active": int(n_outer_active),
        "zpj_bg_pts": int(zpj_bg_pts),
        "zpj_total_pts": int(zpj_total_pts),
        "layers": int(layers),
        "tier_label": tier_label,
        "fans": fan_map,
    }


if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[3]
    R93_DIR = Path(__file__).resolve().parent
    R92_DIR = ROOT / "e08_backtest/runs/2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity"
    sys.path.insert(0, str(R93_DIR))

    spec87 = importlib.util.spec_from_file_location(
        "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
    )
    r87 = importlib.util.module_from_spec(spec87)
    spec87.loader.exec_module(r87)

    spec76 = importlib.util.spec_from_file_location(
        "r76", ROOT / "e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/run.py"
    )
    r76 = importlib.util.module_from_spec(spec76)
    spec76.loader.exec_module(r76)

    from make_round7 import build_software_cut_bars
    from s_curve_detector import check_s_trend_signal

    benchmarks_out: List[Dict[str, Any]] = []
    print("=== 1. 6 Core Positive Benchmark Samples ===")
    for sid, f, s in [
        ("S-0005", 5, 10),
        ("S-0391", 5, 10),
        ("S-0388", 10, 20),
        ("S-0376", 10, 20),
        ("S-0393", 10, 20),
        ("S-0030", 20, 35),
    ]:
        fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-0012*/系统记录/samples/{sid}.json"))[0]
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        bars = r76.load_frozen_snapshot_bars(d.get("snapshot_path", ""))
        ser = r87.build_series(bars, set(BG_MAS))
        J = r87.find_bar(ser, int(d["main_judgment_time"]), exact=False)
        side = 1 if str(d.get("direction", "")).lower() == "long" else -1
        pv = r87.PairView(ser, f, s, side)
        s_res, s_rsn = check_s_trend_signal(ser, pv, J, f, s, side, mode="either", max_entry_body_atr=2.0)
        assert s_res is not None, f"{sid} failed Layer-1 S gate: {s_rsn}"
        bg = score_s_background(ser, J, f, s, side, s_res["tc"], s_res["t_peak"], s_res["t_trough"], s_gate_ok=True, atr_arr=pv.A)
        benchmarks_out.append({
            "sample_id": sid,
            "symbol": d.get("symbol", ""),
            "tf": d.get("timeframe", ""),
            "pair": f"{f}/{s}",
            "side": side,
            "J": J,
            "s_gate": s_res,
            "background": bg,
        })
        ortho_str = " ".join(f"{a}/{b}:{'ON' if bg['fans'][f'{a}/{b}']['fan_on'] else '-'}" for a, b in ORTHO_GEARS)
        print(
            f"  {sid} ({f}/{s}, side={side:+d}): layers={bg['layers']} [{bg['tier_label']}] | "
            f"bg_pts={bg['zpj_bg_pts']:2d}/75 (tot={bg['zpj_total_pts']:3d}) | "
            f"mid_R2={bg['r2_mid_line']:.4f} str={bg['is_mid_straight']} | "
            f"base({bg['mid_ma']}/{bg['s_next']}): g={bg['base_gap_J']:.2f} +{bg['base_gain_s2']:.2f} exp={bg['is_base_expanding']} | "
            f"{ortho_str}"
        )

    # Evaluate on all 72 charts of Round 6 + Round 7
    r6_keys = json.loads((R92_DIR / "round6_key.json").read_text(encoding="utf-8"))
    r6_lbls = {it["id"]: it for it in json.loads((R92_DIR / "round6_labels.json").read_text(encoding="utf-8"))["items"]}
    r7_keys = json.loads((R93_DIR / "round7_key.json").read_text(encoding="utf-8"))
    r7_lbls = {it["id"]: it for it in json.loads((R93_DIR / "round7_labels.json").read_text(encoding="utf-8"))["items"]}

    cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def get_s(sym: str, tf: str) -> Dict[str, Any]:
        if (sym, tf) not in cache:
            cid = f"tianqin:{sym}"
            if tf.startswith("s"):
                s15 = get_s(sym, "15m")
                grp = {"s30m": 2, "s60m": 4, "s120m": 8}[tf]
                ser = r87.build_series(build_software_cut_bars(s15["prep"]["_bars"], grp), set(BG_MAS))
            else:
                ser = r87.load_series(cid, tf, set(BG_MAS))
            cache[(sym, tf)] = ser
        return cache[(sym, tf)]

    charts_out: List[Dict[str, Any]] = []
    for rnd, keys, lbls in [(6, r6_keys, r6_lbls), (7, r7_keys, r7_lbls)]:
        for k in keys:
            idx = int(k["id"])
            lb = lbls[idx]
            chips = lb.get("chips", [])
            morph_ok = 1 if (lb["choice"] in (None, "yes") or chips == ["入场K太猛/不敢追"]) else 0
            overall_ok = 1 if (lb["choice"] in (None, "yes") and "入场K太猛/不敢追" not in chips) else 0
            ser = get_s(k["symbol"], k["tf"])
            f, s, side = int(k["pf"]), int(k["ps"]), int(k["direction"])
            J, tc, t_peak, t_trough = int(k["J"]), int(k["tc"]), int(k["t_peak"]), int(k["t_trough"])
            pv = r87.PairView(ser, f, s, side)
            _, rb0 = check_s_trend_signal(ser, pv, J, f, s, side, mode="bar0_preturn_filtered", max_entry_body_atr=1.45)
            _, rm1 = check_s_trend_signal(ser, pv, J - 1, f, s, side, mode="m1_preturn", max_entry_body_atr=1.45)
            s_gate = (rb0 == "OK" or rm1 == "OK")
            # Score background unconditionally for chart calibration (with s_gate_ok=True for layer simulation if morph_ok)
            bg = score_s_background(ser, J, f, s, side, tc, t_peak, t_trough, s_gate_ok=True, atr_arr=pv.A)
            charts_out.append({
                "tag": f"R{rnd}#{idx:02d}",
                "round": rnd,
                "id": idx,
                "symbol": k["symbol"],
                "tf": k["tf"],
                "pair": f"{f}/{s}",
                "f": f,
                "s": s,
                "side": side,
                "J": J,
                "tc": tc,
                "t_peak": t_peak,
                "t_trough": t_trough,
                "morph_ok": morph_ok,
                "overall_ok": overall_ok,
                "s_gate_b0m1": s_gate,
                "background": bg,
            })

    ok_charts = [c for c in charts_out if c["morph_ok"] == 1]
    from collections import Counter
    layer_dist_ok = Counter(c["background"]["layers"] for c in ok_charts)
    print("\n=== 2. Round 6 + Round 7 (37 morph_OK charts) Layer Distribution ===")
    for lyr in (3, 2, 1):
        sub = [c for c in ok_charts if c["background"]["layers"] == lyr]
        pts = [c["background"]["zpj_bg_pts"] for c in sub]
        med_pts = float(np.median(pts)) if pts else 0.0
        print(f"  {lyr}层仓: {len(sub):2d} / {len(ok_charts)} | median zpj_bg_pts = {med_pts:.1f} | tags = {[c['tag'] for c in sub[:8]]}...")

    eval_payload = {
        "benchmarks": benchmarks_out,
        "charts_72": charts_out,
        "summary_37_morph_ok": {
            "total": len(ok_charts),
            "layer_counts": {str(k): int(v) for k, v in sorted(layer_dist_ok.items())},
        },
    }
    out_json = R93_DIR / "s_background_eval.json"
    out_json.write_text(json.dumps(eval_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved {out_json}")
