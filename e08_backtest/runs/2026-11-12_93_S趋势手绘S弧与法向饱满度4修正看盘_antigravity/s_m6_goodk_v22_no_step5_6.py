#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
D-62 Frozen M6 Good-K Module (`v2.2_no_step5_6`) for D-61 Backtest.

Wraps the frozen recognizer `s_kbar_recognizers_v2_final_frozen.py` (`d35d7df6fd17`)
with the exact settings from `e08_backtest/runs/2026-11-15_108_kbar_v22_step_ablation_claude/m6_goodk_v2.2_no_step5_6.json`:
  - `reject_climax_stretch = False` (Step 5 off)
  - `require_fast_ma_slope1_pos = False` (Step 6 off)
  - All other v2.1 + Step 4 parameters preserved unchanged.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
SETTINGS_PATH = ROOT / "e08_backtest/runs/2026-11-15_108_kbar_v22_step_ablation_claude/m6_goodk_v2.2_no_step5_6.json"

_SETTINGS = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
RECOGNIZER_PATH = ROOT / _SETTINGS["recognizer_file"]
RECOGNIZER_SHA12 = hashlib.sha256(RECOGNIZER_PATH.read_bytes()).hexdigest()[:12]
assert RECOGNIZER_SHA12 == _SETTINGS["recognizer_sha256_12"], (
    f"Recognizer hash mismatch: {RECOGNIZER_SHA12} != {_SETTINGS['recognizer_sha256_12']}"
)

_spec_k = importlib.util.spec_from_file_location("s_kbar_recognizers_v2_final_frozen", RECOGNIZER_PATH)
assert _spec_k is not None and _spec_k.loader is not None
kbar_frozen = importlib.util.module_from_spec(_spec_k)
sys.modules["s_kbar_recognizers_v2_final_frozen"] = kbar_frozen
_spec_k.loader.exec_module(kbar_frozen)

M6_VERSION: str = str(_SETTINGS["version"])
M6_SINGLE_KWARGS: Dict[str, Any] = dict(_SETTINGS["single_kwargs"])
M6_MULTI_KWARGS: Dict[str, Any] = dict(_SETTINGS["multi_kwargs"])


def check_m6_single_entry_k(
    series: Dict[str, Any],
    e: int,
    d: int,
    *,
    return_features_on_fail: bool = False,
) -> Dict[str, Any]:
    """Evaluate D-62 single-bar Good-K (`v2.2_no_step5_6`) at bar `e` in direction `d`."""
    return kbar_frozen.recognize_single_entry_k(
        series,
        e,
        d,
        return_features_on_fail=return_features_on_fail,
        **M6_SINGLE_KWARGS,
    )


def check_m6_multi_entry_k(
    series: Dict[str, Any],
    e: int,
    d: int,
    *,
    start_idx: Optional[int] = None,
    box_len: int = 4,
    return_features_on_fail: bool = False,
) -> Dict[str, Any]:
    """Evaluate D-62 multi-bar Good-K (`v2.2_no_step5_6`) at bar `e` in direction `d`."""
    return kbar_frozen.recognize_multi_entry_k(
        series,
        e,
        d,
        start_idx=start_idx,
        box_len=box_len,
        return_features_on_fail=return_features_on_fail,
        **M6_MULTI_KWARGS,
    )


def check_m6_goodk_v22_no_step5_6(
    series: Dict[str, Any],
    e: int,
    d: int,
    *,
    box_len: int = 4,
) -> Dict[str, Any]:
    """Evaluate D-62 M6 (`single OR multi_box4`) at skeleton bar `e` in direction `d`.

    Also returns `is_single` and `is_multi_only` (`multi and not single`) for D-61 single-variable attribution.
    """
    r_single = check_m6_single_entry_k(series, e, d, return_features_on_fail=False)
    r_multi = check_m6_multi_entry_k(series, e, d, box_len=box_len, return_features_on_fail=False)
    is_single = bool(r_single["passed"])
    is_multi = bool(r_multi["passed"])
    return {
        "passed": is_single or is_multi,
        "is_single": is_single,
        "is_multi": is_multi,
        "is_multi_only": bool(is_multi and not is_single),
        "version": M6_VERSION,
    }


def verify_d62_check_numbers() -> Dict[str, Any]:
    """Reproduce and assert the exact Run 108 / D-62 check numbers on STR-V2-0012 (335) and STR-V2-0010 (147)."""
    r99_dir = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
    r102_dir = ROOT / "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"
    sys.modules["s_kbar_recognizers_v2"] = kbar_frozen

    spec99 = importlib.util.spec_from_file_location("run99_self_check", r99_dir / "run99_self_check.py")
    assert spec99 is not None and spec99.loader is not None
    m99 = importlib.util.module_from_spec(spec99)
    sys.modules["run99_self_check"] = m99
    spec99.loader.exec_module(m99)

    spec102 = importlib.util.spec_from_file_location("run102_self_check", r102_dir / "run102_self_check.py")
    assert spec102 is not None and spec102.loader is not None
    r102 = importlib.util.module_from_spec(spec102)
    sys.modules["run102_self_check"] = r102
    spec102.loader.exec_module(r102)
    h25 = r102.h25_mod

    # 1. STR-V2-0010 (147 good-K samples) + per-1000 trigger rate across 91 sample charts
    s10, _ = m99.load_study_samples("STR-V2-0010", "entry_candles")
    s13, _ = m99.load_study_samples("STR-V2-0013", "exit_candles")
    k1_samples = [s for s in s10 if "K1" in s["tags"]]
    km_samples = [s for s in s10 if "K1" not in s["tags"]]

    k1_hits = sum(1 for s in k1_samples if check_m6_single_entry_k(s["_ch"], s["e"], s["d"])["passed"])
    multi_hits = sum(1 for s in km_samples if check_m6_multi_entry_k(s["_ch"], s["e"], s["d"], start_idx=s["a"])["passed"])
    either_hits = sum(1 for s in s10 if check_m6_goodk_v22_no_step5_6(s["_ch"], s["e"], s["d"])["passed"])

    charts = {s["chart_sha"]: s["_ch"] for s in (s10 + s13)}
    dir_bars = 0
    either_fires = 0
    for ch in charts.values():
        n_b = len(ch["c"])
        for d in (1, -1):
            O, H, L, C, atr, M = m99.mirror_series(ch, d)
            for e in range(25, n_b):
                A = float(atr[e - 1])
                r = float(H[e] - L[e])
                if not (np.isfinite(A) and A > 0.0 and r > 0.0 and np.isfinite(M[20][e - 3])):
                    continue
                dir_bars += 1
                body_raw = d * (ch["c"][e] - ch["o"][e])
                a_raw = ch["atr"][e - 1]
                if body_raw <= 0.0 or not (a_raw > 0.0) or body_raw / a_raw < 0.38:
                    continue
                if check_m6_goodk_v22_no_step5_6(ch, e, d)["passed"]:
                    either_fires += 1
    either_per_1000 = round(1000.0 * either_fires / dir_bars, 3)

    # 2. STR-V2-0012 (335 judgment points, M6 = H-25 5-pair skeleton + D-62 Good-K, +-2 bars)
    study12 = next((ROOT / "strategy-research-v2").glob("STR-V2-0012_*"))
    idx12 = json.loads((study12 / "系统记录" / "samples" / "current-index.json").read_text(encoding="utf-8"))
    cache12: Dict[str, Any] = {}
    pts = []
    for rrow in idx12["samples"]:
        s = json.loads((study12 / rrow["sample_path"]).read_text(encoding="utf-8"))
        if s.get("deleted") or s.get("main_judgment_time") is None:
            continue
        ch = r102.load_snapshot_chart(s["snapshot_path"], cache12)
        j = int(np.searchsorted(ch["t"], int(s["main_judgment_time"])))
        if j >= ch["n"] or int(ch["t"][j]) != int(s["main_judgment_time"]):
            continue
        pts.append({
            "full_id": f"STR-V2-0012/{s['id']}",
            "tf": s["timeframe"],
            "d": 1 if s["direction"] == "long" else -1,
            "underlying": r102.underlying(s["contract_id"]),
            "mjt": int(s["main_judgment_time"]),
            "j": j,
            "chart": s["snapshot_path"],
            "_ch": ch,
        })

    # Assign events (same underlying + direction within 3 coarse bars)
    parent = list(range(len(pts)))
    def _find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    by_ud = defaultdict(list)
    for i, it in enumerate(pts):
        by_ud[(it["underlying"], it["d"])].append(i)
    for ids in by_ud.values():
        for a in ids:
            for b in ids:
                if a < b and abs(pts[a]["mjt"] - pts[b]["mjt"]) <= 3 * max(r102.tf_seconds(pts[a]["tf"]), r102.tf_seconds(pts[b]["tf"])):
                    parent[_find(a)] = _find(b)
    for i, it in enumerate(pts):
        it["event"] = _find(i)

    tol = r102.TOL
    scan = {}
    for p in pts:
        key = (p["chart"], p["d"])
        if key in scan:
            continue
        ch, d, n = p["_ch"], p["d"], p["_ch"]["n"]
        ps = {pr: h25.scan_pair_simple5(ch, pr[0], pr[1], d, scale_mode="sqrt_s", win_mode="scaled_f") for pr in h25.H25_FIVE_PAIRS}
        raw = np.zeros(n, dtype=bool)
        for i in range(15, n):
            body_raw = d * (ch["c"][i] - ch["o"][i])
            a_raw = ch["atr"][i - 1]
            k_possible = bool(i >= 1 and body_raw > 0.0 and a_raw > 0.0 and body_raw / a_raw >= 0.38)
            if not k_possible:
                continue
            for pr in h25.H25_FIVE_PAIRS:
                sp = ps[pr]
                if not sp["fire"][i]:
                    continue
                tc, tp = int(sp["tc_idx"][i]), int(sp["pk_idx"][i])
                if tc < 0 or tp <= tc or i <= tp:
                    continue
                if check_m6_goodk_v22_no_step5_6(ch, i, d)["passed"]:
                    raw[i] = True
                    break
        da = r102.dilate_bool(raw, tol)
        scan[key] = {"arr": da, "rate_all": float(da[15:].mean()) if n > 15 else 0.0}

    hits_0012 = [p["full_id"] for p in pts if scan[(p["chart"], p["d"])]["arr"][p["j"]]]
    ev_0012 = {p["event"] for p in pts if scan[(p["chart"], p["d"])]["arr"][p["j"]]}
    rnd_0012 = float(np.mean([scan[(p["chart"], p["d"])]["rate_all"] for p in pts]))
    cov_0012 = len(hits_0012) / len(pts)
    lift_0012 = round(cov_0012 / rnd_0012, 2)

    out = {
        "version": M6_VERSION,
        "recognizer_sha256_12": RECOGNIZER_SHA12,
        "M6_on_STR-V2-0012_335_points": {
            "hit": len(hits_0012),
            "events": len(ev_0012),
            "same_chart_random": round(rnd_0012, 4),
            "lift": lift_0012,
        },
        "STR-V2-0010_147": {
            "k1_hits_of_67": k1_hits,
            "multi_hits_of_80": multi_hits,
            "either_box4_of_147": either_hits,
            "either_per_1000_dir_bars": either_per_1000,
        },
    }
    exp = _SETTINGS["expected_check_numbers"]
    assert out["M6_on_STR-V2-0012_335_points"] == exp["M6_on_STR-V2-0012_335_points"], (
        f"0012 mismatch: {out['M6_on_STR-V2-0012_335_points']} != {exp['M6_on_STR-V2-0012_335_points']}"
    )
    assert out["STR-V2-0010_147"] == exp["STR-V2-0010_147"], (
        f"0010 mismatch: {out['STR-V2-0010_147']} != {exp['STR-V2-0010_147']}"
    )
    return out


if __name__ == "__main__":
    res = verify_d62_check_numbers()
    mod_sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    res["m6_module_sha256_12"] = mod_sha12
    print(json.dumps(res, ensure_ascii=False, indent=2))
