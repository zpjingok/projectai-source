"""Run 187 Anti-Parallel S1/S2 Kinematic Recognition Lego (`AP1 / AP2 / AP3`).

Strictly causal (Decision_Bar `<= j`, fixed `atr[j]`, affine-mirror exact `_exact_ma_diff`).
Builds read-only on Run 186 `macro_4regime_scurve_lego.py` (`M1_4RegimeMacroCarrier`), enforcing
five targeted anti-parallel stage-1/stage-2 kinematic laws (`AP1_KinematicAntiParallel`) vs two
rejected global/blanket baselines (`AP2_GlobalGapVelocityRatio`, `AP3_BanPositiveVrAndS2Eq2`).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN186_DIR = ROOT / "e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore"
if str(RUN186_DIR) not in sys.path:
    sys.path.insert(0, str(RUN186_DIR))

import macro_4regime_scurve_lego as m4l  # noqa: E402
from macro_4regime_scurve_lego import _exact_ma_diff, precompute_ma_context  # noqa: E402


def compute_anti_parallel_diagnostics(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int,
    m: int,
    base: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute fixed-ATR[j], affine-mirror-invariant S1/S2 anti-parallel kinematics."""
    p = base["p_fm"]
    t0, t_pk = int(p["t0"]), int(p["t_pk"])
    closes = ctx["closes"]
    atr_j = float(ctx["atr"][j])

    vf_s1 = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t0 + 1, t_pk + 1)], dtype=np.float64)
    vm_s1 = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t0 + 1, t_pk + 1)], dtype=np.float64)
    vf_s2 = np.array([_exact_ma_diff(closes, f, side, k) for k in range(t_pk + 1, j + 1)], dtype=np.float64)
    vm_s2 = np.array([_exact_ma_diff(closes, m, side, k) for k in range(t_pk + 1, j + 1)], dtype=np.float64)

    s1_cnt = int(len(vf_s1))
    s2_cnt = int(len(vf_s2))
    vf_pk = float(np.max(vf_s1)) if s1_cnt > 0 else 0.0
    vf_pk_safe = max(vf_pk, 1e-12)

    s1_pk_pos = float(np.argmax(vf_s1)) / float(max(s1_cnt - 1, 1))
    dg_s1 = (vf_s1 - vm_s1) / atr_j
    mean_dg_s1 = float(np.mean(dg_s1))
    max_dg_s1 = float(np.max(dg_s1))
    widen_sum_ratio = float(np.sum(vf_s1 - vm_s1)) / float(max(float(np.sum(vf_s1)), 1e-12))

    vf_pre_s2 = vf_s2[:-1] if s2_cnt >= 2 else vf_s2
    vr = float(base.get("rf", {}).get("vel_ratio", float(np.min(vf_pre_s2)) / vf_pk_safe))
    vfn = float(vf_s2[-1]) / vf_pk_safe
    n_high_pre = int(np.sum(vf_pre_s2 > 0.22 * vf_pk))

    return {
        "t0": t0,
        "t_pk": t_pk,
        "s1_cnt": s1_cnt,
        "s2_cnt": s2_cnt,
        "s1_pk_pos": round(s1_pk_pos, 6),
        "mean_dg_s1": round(mean_dg_s1, 6),
        "max_dg_s1": round(max_dg_s1, 6),
        "widen_sum_ratio": round(widen_sum_ratio, 6),
        "vr": round(vr, 6),
        "vfn": round(vfn, 6),
        "n_high_pre": n_high_pre,
        "vm_s2_first_atr": round(float(vm_s2[0]) / atr_j, 6),
        "vm_s2_last_atr": round(float(vm_s2[-1]) / atr_j, 6),
        "vm_s2_rising": bool(float(vm_s2[-1]) > float(vm_s2[0])),
        "sub_m": str(base.get("rm", {}).get("subtype", "")),
        "sub_f": str(base.get("rf", {}).get("subtype", "")),
    }


def apply_anti_parallel_mode(
    base: Dict[str, Any],
    diag: Dict[str, Any],
    f: int,
    mode: str = "AP1",
) -> Dict[str, Any]:
    """
    Apply `AP1` / `AP2` / `AP3` filter on top of an already-evaluated `M1` result `base`.
    Pure function of `(base, diag, f, mode)` so single-pass ablation across `AP1/AP2/AP3`
    is bit-identical to standalone calls.
    """
    b3_m1 = bool(base.get("b3_all12_macro", False))
    b4_m1 = bool(base.get("b4_main_macro", False))
    b5_m1 = bool(base.get("b5_clean_macro", False))
    if not b3_m1:
        return {
            **base,
            "b3_all12_ap": False,
            "b4_main_ap": False,
            "b5_clean_ap": False,
            "ap_mode": mode,
            "ap_diag": diag,
            "ap_reject_b3": [str(base.get("failed_at", "M1_FAIL"))],
            "ap_reject_b4": [str(base.get("failed_at", "M1_FAIL"))],
        }

    reasons_b3: List[str] = []
    reasons_b4: List[str] = []

    s1_cnt = int(diag["s1_cnt"])
    s2_cnt = int(diag["s2_cnt"])
    s1_pk_pos = float(diag["s1_pk_pos"])
    mean_dg_s1 = float(diag["mean_dg_s1"])
    max_dg_s1 = float(diag["max_dg_s1"])
    widen_sum_ratio = float(diag["widen_sum_ratio"])
    vr = float(diag["vr"])
    vfn = float(diag["vfn"])
    n_high_pre = int(diag["n_high_pre"])
    vm_s2_rising = bool(diag["vm_s2_rising"])
    sub_m = str(diag["sub_m"])

    if mode == "AP1":
        # Law 1 (blocks R186 #04): elongated S1 (>=8 bars) peaking at the tail (>=0.78) is parallel creep.
        if s1_cnt >= 8 and s1_pk_pos >= 0.78:
            msg = f"AP1:s1_late_crown(s1={s1_cnt},pkp={s1_pk_pos:.3f})"
            reasons_b3.append(msg)
            reasons_b4.append(msg)

        # Law 2 (blocks R186 #09; keeps B3-only S-0659 and 8d S-0668): elongated S1 needs gap expansion rate.
        if sub_m != "macro_dimensionless_steady_accel" and s1_cnt >= 8:
            if mean_dg_s1 < 0.120:
                msg = f"AP1:s1_weak_mean_dg(mdg={mean_dg_s1:.3f})"
                reasons_b3.append(msg)
                reasons_b4.append(msg)
            elif max_dg_s1 < 0.200:
                reasons_b4.append(f"AP1:s1_weak_max_dg(xdg={max_dg_s1:.3f})")

        # Law 3 (blocks R186 #03; keeps S-0638/0633/0587/0607 and R183_Clean B3):
        # positive fast-line trough requires sustained tail velocity at entry bar j.
        if vr > 0.10 and vfn < 0.55:
            msg = f"AP1:pos_vr_faded_tail(vr={vr:+.3f},vfn={vfn:.3f})"
            reasons_b3.append(msg)
            reasons_b4.append(msg)
        elif vr > 0.0 and vfn < 0.55:
            reasons_b4.append(f"AP1:mild_pos_vr_faded_tail(vr={vr:+.3f},vfn={vfn:.3f})")

        # Law 4 (blocks R186 #13): pre-trough S2 must not hover at parallel high velocity (>=4 bars > 0.22*vf_pk).
        if n_high_pre >= 4:
            msg = f"AP1:s2_parallel_glide(nh={n_high_pre})"
            reasons_b3.append(msg)
            reasons_b4.append(msg)

        # Law 5 (blocks R186 #16, #18; keeps #20 good): ultra-short S2 (<=2 bars) on MA(5,10) needs surge.
        if f == 5 and s2_cnt <= 2:
            if vfn < 0.20 or not vm_s2_rising:
                msg = f"AP1:f5_s2le2_weak(vfn={vfn:.3f},vm_up={vm_s2_rising})"
                reasons_b3.append(msg)
                reasons_b4.append(msg)

    elif mode == "M1":
        pass

    elif mode == "AP2":
        if widen_sum_ratio < 0.56:
            msg = f"AP2:low_widen_sum_ratio({widen_sum_ratio:.3f}<0.56)"
            reasons_b3.append(msg)
            reasons_b4.append(msg)

    elif mode == "AP3":
        if vr > 0.0 or s2_cnt <= 2:
            msg = f"AP3:ban_pos_vr_or_s2le2(vr={vr:+.3f},s2={s2_cnt})"
            reasons_b3.append(msg)
            reasons_b4.append(msg)

    else:
        raise ValueError(f"Unsupported anti-parallel mode: {mode}")

    b3_ap = b3_m1 and (len(reasons_b3) == 0)
    b4_ap = b3_ap and b4_m1 and (len(reasons_b4) == 0)
    b5_ap = b4_ap and b5_m1

    failed_at = "PASS_MAIN" if b4_ap else ("PASS_ALL12" if b3_ap else (reasons_b3[0] if reasons_b3 else str(base.get("failed_at"))))

    return {
        **base,
        "b3_all12_m1": b3_m1,
        "b4_main_m1": b4_m1,
        "b5_clean_m1": b5_m1,
        "b3_all12_ap": b3_ap,
        "b4_main_ap": b4_ap,
        "b5_clean_ap": b5_ap,
        "ap_mode": mode,
        "ap_diag": diag,
        "ap_reject_b3": reasons_b3,
        "ap_reject_b4": reasons_b4,
        "failed_at": failed_at,
    }


def evaluate_anti_parallel_single_scale(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    f: int = 10,
    m: int = 20,
    mode: str = "AP1",
    base_m1_res: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate `AP1 / AP2 / AP3` on scale `(f, m)` at decision bar `j`."""
    base = base_m1_res if base_m1_res is not None else m4l.evaluate_macro_scurve_single_scale(
        ctx, j, side, f=f, m=m, mode="M1"
    )
    if not base.get("b3_all12_macro", False):
        return apply_anti_parallel_mode(base, {}, f, mode=mode)
    diag = compute_anti_parallel_diagnostics(ctx, j, side, f, m, base)
    return apply_anti_parallel_mode(base, diag, f, mode=mode)


def combine_multiscale_ap(
    scale_results: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Select `(10, 20)` over `(5, 10)` using the exact `Run 186` priority rule."""
    best_b4: Optional[Dict[str, Any]] = None
    best_b3: Optional[Dict[str, Any]] = None
    best_m1_fail: Optional[Dict[str, Any]] = None
    last_res: Optional[Dict[str, Any]] = None

    for res in scale_results:
        last_res = res
        if res["b4_main_ap"] and best_b4 is None:
            best_b4 = res
            break
        if res["b3_all12_ap"] and best_b3 is None:
            best_b3 = res
        if res.get("b3_all12_macro") and best_m1_fail is None:
            best_m1_fail = res

    chosen = best_b4 or best_b3 or best_m1_fail or last_res
    assert chosen is not None
    return {
        **chosen,
        "matched_scale": chosen["scale_fm"],
        "triad_fms": (chosen["scale_fm"][0], chosen["scale_fm"][1], chosen["carrier_s"]),
        "any_b3": bool(best_b4 or best_b3),
        "any_b4": bool(best_b4),
        "any_b5": bool(best_b4 and best_b4["b5_clean_ap"]),
    }


def evaluate_anti_parallel_multiscale(
    ctx: Dict[str, Any],
    j: int,
    side: int,
    scales: Tuple[Tuple[int, int], ...] = ((10, 20), (5, 10)),
    mode: str = "AP1",
) -> Dict[str, Any]:
    """Evaluate `(10, 20) U (5, 10)` union at bar `j` under `AP1 / AP2 / AP3`."""
    results: List[Dict[str, Any]] = []
    for f, m in scales:
        res = evaluate_anti_parallel_single_scale(ctx, j, side, f=f, m=m, mode=mode)
        results.append(res)
        if res["b4_main_ap"]:
            break
    return combine_multiscale_ap(results)


def scan_series_anti_parallel(
    ctx: Dict[str, Any],
    scales: Tuple[Tuple[int, int], ...] = ((10, 20), (5, 10)),
    mode: str = "AP1",
    min_j: int = 0,
    dedup_bars: int = 10,
) -> Dict[str, List[Dict[str, Any]]]:
    """Strictly causal scan over `[start_j, n)` with causal `dedup_bars` + `wave_key` dedup."""
    return scan_series_anti_parallel_multi_mode(
        ctx, scales=scales, modes=(mode,), min_j=min_j, dedup_bars=dedup_bars
    )[mode]


def scan_series_anti_parallel_multi_mode(
    ctx: Dict[str, Any],
    scales: Tuple[Tuple[int, int], ...] = ((10, 20), (5, 10)),
    modes: Tuple[str, ...] = ("AP1", "AP2", "AP3"),
    min_j: int = 0,
    dedup_bars: int = 10,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Compute `M1` once per `(j, side, scale)` and evaluate every mode in `modes` in a single pass,
    maintaining independent causal deduplicators per mode (`0` semantic change vs calling each mode
    separately, ~3x faster on the 40-series comparison).
    """
    n = int(ctx["n"])
    keys = ("B3_All12_AP", "B4_Main_AP", "B5_Clean_AP")
    outputs: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        md: {k: [] for k in keys} for md in modes
    }
    last_j: Dict[str, Dict[Tuple[str, int], int]] = {md: {} for md in modes}
    seen_t0: Dict[str, set[Tuple[str, int, int, int, int]]] = {md: set() for md in modes}

    max_m = max(m for _, m in scales)
    max_f = max(f for f, _ in scales)
    start_j = max(max_m + max_f + 4, int(min_j))

    for j in range(start_j, n):
        for side in (1, -1):
            base_by_scale: List[Tuple[int, Dict[str, Any], Dict[str, Any]]] = []
            for f, m in scales:
                base = m4l.evaluate_macro_scurve_single_scale(ctx, j, side, f=f, m=m, mode="M1")
                diag = (
                    compute_anti_parallel_diagnostics(ctx, j, side, f, m, base)
                    if base.get("b3_all12_macro", False)
                    else {}
                )
                base_by_scale.append((f, base, diag))

            for md in modes:
                per_scale = [
                    apply_anti_parallel_mode(base, diag, f_s, mode=md)
                    for f_s, base, diag in base_by_scale
                ]
                res = combine_multiscale_ap(per_scale)
                if not res["any_b3"]:
                    continue

                f_m, m_m = res["matched_scale"]
                t0_w = int(res.get("p_fm", {}).get("t0", j))
                stages = (
                    ("B3_All12_AP", res["any_b3"]),
                    ("B4_Main_AP", res["any_b4"]),
                    ("B5_Clean_AP", res["any_b5"]),
                )
                lj_md = last_j[md]
                st_md = seen_t0[md]
                out_md = outputs[md]
                for k_name, flag in stages:
                    if not flag:
                        continue
                    prev = lj_md.get((k_name, side), -999999)
                    wave_key = (k_name, side, f_m, m_m, t0_w)
                    if (dedup_bars <= 0 or (j - prev) > dedup_bars) and wave_key not in st_md:
                        lj_md[(k_name, side)] = j
                        st_md.add(wave_key)
                        out_md[k_name].append({"j": int(j), "side": int(side), **res})

    return outputs
