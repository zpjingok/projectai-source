#!/usr/bin/env python3
"""
Run 152 Explore (`2026-11-18`):
  Single-Timeframe 3-Tier Scale-Invariant Zero-Constant Skeleton Filter (`ZC_3Tier`),
  5-Layer Magic-Number Audit for Candidate Seats #23 & #24 (`WT_A_Only`), and Pre-Review Archive.

  - TIERS = (3, 5, 10, 20, 35), (5, 10, 20, 35, 60), (10, 20, 35, 60, 120)
  - All ZC variants use ZERO empirical float magic numbers — only the MA periods themselves
    plus sign (0) and 1:1 / 1:2 midpoint / slope symmetry.
  - Compares against 11-parameter prototype `OldMagicDL` and negative control `NoDL_Damaged3`
    (blocking healthy-skeleton MA3 deep dips), plus 1-bar zero-constant macro carrier `CharA_1bar`.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN147_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
RUN149_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore"
RUN151_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_151_十样本起爆与动能衰减解剖及去魔法数字推保本与多账户独立K1回测_antigravity_explore"

for p in (RUN147_DIR, RUN149_DIR, RUN151_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run151_onset_momdecay_and_multi_account_k1_explore as r151  # noqa: E402

r123 = r151.r123
r131 = r151.r131
r132 = r151.r132
r133 = r151.r133
r137 = r151.r137
core = r151.core
si = r151.si
r147 = r151.r147
r149 = r151.r149

CUTOFF_STR = r151.CUTOFF_STR
CUTOFF_TS = r151.CUTOFF_TS
LOAD_TFS: Tuple[str, ...] = r151.LOAD_TFS
ONSET_SAMPLES = r151.ONSET_SAMPLES
MOMDECAY_SAMPLES = r151.MOMDECAY_SAMPLES

# Fractal skeleton tiers on a single timeframe: (probe p, fast f, mid m, slow s, carrier c)
TIERS: Tuple[Tuple[int, int, int, int, int], ...] = (
    (3, 5, 10, 20, 35),     # Tier 1: MA5-MA10-MA20 skeleton + MA3 probe
    (5, 10, 20, 35, 60),    # Tier 2: MA10-MA20-MA35 skeleton + MA5 probe
    (10, 20, 35, 60, 120),  # Tier 3: MA20-MA35-MA60 skeleton + MA10 probe
)


def compute_macro_big_char_a_1bar(ch: Dict[str, Any], side: int) -> np.ndarray:
    """Zero-constant 1-bar monotonic carrier variant of WT_A (`g35_60[j] >= g35_60[j-1]` instead of `j-5`)."""
    _, _, _, _, atr, ma = r132._mirror_chart_arrays(ch, side)
    m35, m60, m120 = ma[35], ma[60], ma[120]
    n = len(m35)
    out = np.zeros(n, dtype=bool)
    for j in range(125, n):
        aj = float(atr[j])
        aj_p = float(atr[j - 1])
        if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(aj_p) and aj_p > 0.0):
            continue
        m35j, m60j, m120j = float(m35[j]), float(m60[j]), float(m120[j])
        m35p, m60p, m120p = float(m35[j - 1]), float(m60[j - 1]), float(m120[j - 1])
        if not (np.isfinite(m120j) and np.isfinite(m120p)):
            continue
        if (m35j > m60j > m120j) and (m35j > m35p) and (m60j > m60p) and (m120j > m120p):
            if ((m35j - m60j) / aj) >= ((m35p - m60p) / aj_p):
                out[j] = True
    return out


def compute_all_pullback_masks(ch: Dict[str, Any], tick: float, side: int) -> Dict[str, Any]:
    """
    Strictly causal, exact price-mirror-symmetric masks comparing:
      1. `old_deep`, `old_long`, `old_dl` (11-constant prototype from initial exploration)
      2. `zc_t1_mid`, `zc_3tier_mid` (`ZCB` scaled across all 3 tiers: midpoint slope <= 0 & dm_s <= dm_c)
      3. `zc_t1_slope`, `zc_3tier_slope` (`ZCC` scaled across all 3 tiers: 2*dm_s <= dm_c)
      4. `zc_3tier_strict` (union spine weakening + strict zero-constant deep/long across 3 tiers)
      5. `tier1_mid`, `tier2_mid`, `tier3_mid` (per-tier decomposition)
      6. `tier1_slope`, `tier2_slope`, `tier3_slope` (per-tier decomposition)
      7. `dmg3_a` (negative control: blocking MA3 deep dips even when MA5-10-20 skeleton is healthy)
      8. `spring12` (single-chart Tier 1 f=5 & Tier 2 f=10 zero-constant spring triggers)
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3, m5, m10, m20, m35 = ma[3], ma[5], ma[10], ma[20], ma[35]
    n = len(c)

    old_deep = np.zeros(n, dtype=bool)
    old_long = np.zeros(n, dtype=bool)
    old_dl = np.zeros(n, dtype=bool)
    dmg3_a = np.zeros(n, dtype=bool)

    tier_mid: Dict[int, np.ndarray] = {t[1]: np.zeros(n, dtype=bool) for t in TIERS}
    tier_slope: Dict[int, np.ndarray] = {t[1]: np.zeros(n, dtype=bool) for t in TIERS}
    tier_strict: Dict[int, np.ndarray] = {t[1]: np.zeros(n, dtype=bool) for t in TIERS}

    dm3_arr = np.zeros(n, dtype=float)
    dm10_arr = np.zeros(n, dtype=float)
    safe_atr = np.where(np.isfinite(atr) & (atr > 0.0), atr, 1.0)
    dm3_arr[1:] = (m3[1:] - m3[:-1]) / safe_atr[1:]
    dm10_arr[1:] = (m10[1:] - m10[:-1]) / safe_atr[1:]
    g3_5_arr = (m3 - m5) / safe_atr
    g3_10_arr = (m3 - m10) / safe_atr

    # Prototype OldMagicDL & Negative Control dmg3_a on MA5-10-20
    for j in range(40, n):
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(m35[j]) and np.isfinite(m35[j - 5])):
            continue
        w_h25 = h[j - 24 : j + 1]
        pb25 = 24 - int(np.argmax(w_h25))
        v20 = (float(m20[j]) - float(m20[j - 3])) / (3.0 * aj)
        v10_prev = (float(m10[j - 1]) - float(m10[j - 4])) / (3.0 * aj)
        g5_w = (m5[j - 15 : j + 1] - m10[j - 15 : j + 1]) / aj
        g10_w = (m10[j - 15 : j + 1] - m20[j - 15 : j + 1]) / aj
        pk5, pk10 = float(np.max(g5_w)), float(np.max(g10_w))
        m5_b20 = float(np.min(m5[j - 6 : j] - m20[j - 6 : j])) / aj
        d_old = (
            ((pk5 >= 0.70 and pk10 >= 0.70 and g5_w[-1] <= 0.30 * pk5 and g10_w[-1] <= 0.40 * pk10)
             or (m5_b20 <= -0.25 and pk10 >= 0.70 and g10_w[-1] <= 0.35 * pk10))
            and v10_prev <= -0.02
            and v20 <= 0.04
        )
        bc_old = int(np.sum(m5[j - min(pb25, 16) : j] <= m10[j - min(pb25, 16) : j])) if pb25 >= 3 else 0
        l_old = (pb25 >= 14) and (bc_old >= 7) and (v10_prev <= 0.0) and (v20 <= 0.045)
        old_deep[j] = d_old
        old_long[j] = l_old
        old_dl[j] = d_old or l_old

        min_dm3 = float(np.min(dm3_arr[j - 5 : j]))
        min_g35 = float(np.min(g3_5_arr[j - 5 : j]))
        pk_g310 = float(np.max(g3_10_arr[j - 10 : j]))
        min_g310 = float(np.min(g3_10_arr[j - 4 : j + 1]))
        min_dm10 = float(np.min(dm10_arr[j - 3 : j]))
        if min_dm3 <= -0.45 and min_g35 <= -0.35 and pk_g310 >= 1.10 and (pk_g310 - min_g310) >= 1.35:
            if min_dm10 <= 0.0 and g10_w[-1] <= g10_w[-3]:
                dmg3_a[j] = True

    # Single-timeframe 3-Tier Scale-Invariant Zero-Constant Skeleton Damage & Spring Scanner
    tier_spring: List[Dict[str, Any]] = []
    for p, f, m, s, car in TIERS:
        mp_a, mf_a, mm_a, ms_a, mc_a = ma[p], ma[f], ma[m], ma[s], ma[car]
        b_mid = tier_mid[f]
        b_slp = tier_slope[f]
        b_str = tier_strict[f]

        in_pb = False
        sub_C = float("inf")
        had_below = False
        recov = False
        t_act = False

        start_j = max(car + p + 1, s + 5, 65)
        for j in range(start_j, n):
            aj = float(atr[j])
            if not (
                np.isfinite(aj) and aj > 0.0
                and np.isfinite(mc_a[j]) and np.isfinite(mc_a[j - p])
                and np.isfinite(ms_a[j - s]) and np.isfinite(mm_a[j - 1 - p])
            ):
                t_act = False
                in_pb = False
                continue

            dmp_m = float(mm_a[j - 1]) - float(mm_a[j - 1 - p])
            dmp_s = float(ms_a[j]) - float(ms_a[j - p])
            dmp_c = float(mc_a[j]) - float(mc_a[j - p])

            spine_mid = (dmp_m < 0.0) and (dmp_m + dmp_s <= 0.0) and (dmp_s <= dmp_c)
            spine_slp = (dmp_m < 0.0) and (2.0 * dmp_s <= dmp_c)
            spine_uni = (dmp_m < 0.0) and ((dmp_m + dmp_s <= 0.0) or (2.0 * dmp_s <= dmp_c))

            if spine_mid or spine_slp or spine_uni:
                gms_w = mm_a[j - s : j + 1] - ms_a[j - s : j + 1]
                pk_ms = float(np.max(gms_w))
                cur_ms = float(gms_w[-1])
                cur_fm = float(mf_a[j]) - float(mm_a[j])
                gsc_cur = float(ms_a[j]) - float(mc_a[j])
                f_under_s = float(np.min(mf_a[j - f : j] - ms_a[j - f : j])) < 0.0

                w_hs = h[j - s : j + 1]
                pb_s = s - int(np.argmax(w_hs))
                bc_s = int(np.sum(mf_a[j - pb_s : j] <= mm_a[j - pb_s : j])) if pb_s >= p else 0

                deep_b = (pk_ms > gsc_cur) and (2.0 * cur_ms <= pk_ms) and (cur_fm <= 0.0)
                long_b = (2 * pb_s > s) and (bc_s >= f)

                deep_str = (pk_ms > gsc_cur) and (f_under_s or (cur_fm <= 0.0 and 2.0 * cur_ms <= pk_ms)) and (float(mm_a[j]) < float(mm_a[j - f]))
                long_str = (2 * pb_s > s) and (bc_s >= f) and (float(mm_a[j]) <= float(mm_a[j - m]))

                if spine_mid and (deep_b or long_b):
                    b_mid[j] = True
                if spine_slp and (deep_b or long_b):
                    b_slp[j] = True
                if spine_uni and (deep_str or long_str):
                    b_str[j] = True

            # Spring triggers on Tier 1 (f=5) and Tier 2 (f=10)
            if f in (5, 10):
                oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
                mfj, mmj, msj = float(mf_a[j]), float(mm_a[j]), float(ms_a[j])
                if msj <= float(mc_a[j]) or cj <= msj:
                    t_act = False
                    in_pb = False
                    continue
                if not t_act:
                    t_act = True
                    in_pb = (cj <= mfj) or (lj <= mfj)
                    sub_C = lj
                    had_below = in_pb
                    recov = False
                    continue
                if not in_pb:
                    if (cj <= mfj) or (lj <= mfj and cj < oj):
                        in_pb = True
                        sub_C = lj
                        had_below = True
                        recov = False
                else:
                    if recov and ((cj <= mfj) or (cj < oj and lj <= mfj)):
                        sub_C = lj
                        had_below = True
                        recov = False
                    else:
                        sub_C = min(sub_C, lj)
                        if (cj <= mfj) or (lj <= mfj):
                            had_below = True
                    if j >= 125:
                        dmp_now = float(mp_a[j]) - float(mp_a[j - 1])
                        dmp_prv = float(mp_a[j - 1]) - float(mp_a[j - 2])
                        dmf_now = mfj - float(mf_a[j - 1])
                        dmf_prv = float(mf_a[j - 1]) - float(mf_a[j - 2])
                        dmm_now = mmj - float(mm_a[j - 1])
                        dms_now = msj - float(ms_a[j - 1])
                        ma_ok = (mmj > msj) and (dmm_now > 0.0) and (dms_now > 0.0)
                        pierce = (lj <= mfj + 1e-12 or float(l[j - 1]) <= float(mf_a[j - 1]) + 1e-12) and (cj > mfj)
                        body = cj - oj
                        lwick = min(oj, cj) - lj
                        accel = (dmp_now > max(0.0, dmp_prv)) and (dmf_now > max(0.0, dmf_prv))
                        if ma_ok and had_below and pierce and (body > 0.0 and body > lwick) and accel:
                            rv = r123.compute_river_state_ch(ch, j, side)
                            if rv != "counter_river_headwind":
                                v_low = min(sub_C, lj)
                                stop_dist = max(cj - (v_low - tick), 2.0 * tick)
                                if stop_dist / aj <= 2.5 + 1e-9:
                                    sl_p = (cj - stop_dist) if side == 1 else -(cj - stop_dist)
                                    tier_spring.append({
                                        "j": int(j), "side": int(side), "tier_f": int(f),
                                        "sl_p": float(sl_p), "stop_dist": float(stop_dist),
                                        "risk": float(max(stop_dist, 0.5 * aj, tick)),
                                    })
                if cj > mfj:
                    recov = True

    zc_t1_mid = tier_mid[5]
    zc_3tier_mid = tier_mid[5] | tier_mid[10] | tier_mid[20]
    zc_t1_slope = tier_slope[5]
    zc_3tier_slope = tier_slope[5] | tier_slope[10] | tier_slope[20]
    zc_3tier_strict = tier_strict[5] | tier_strict[10] | tier_strict[20]

    return {
        "old_deep": old_deep,
        "old_long": old_long,
        "old_dl": old_dl,
        "dmg3_a": dmg3_a,
        "tier1_mid": tier_mid[5],
        "tier2_mid": tier_mid[10],
        "tier3_mid": tier_mid[20],
        "tier1_slope": tier_slope[5],
        "tier2_slope": tier_slope[10],
        "tier3_slope": tier_slope[20],
        "zc_t1_mid": zc_t1_mid,
        "zc_3tier_mid": zc_3tier_mid,
        "zc_t1_slope": zc_t1_slope,
        "zc_3tier_slope": zc_3tier_slope,
        "zc_3tier_strict": zc_3tier_strict,
        "spring12": tier_spring,
    }


def run_module0_checks_and_samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    cinfo = cost_table["SHFE.br"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@SHFE.br", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-700:]
    ch_full, _ = r147._prepare_full_ch(bars)
    tc_full = np.array([int(b["time"]) + 600 for b in bars], dtype=np.int64)
    danger_full = r131.precompute_h24_danger_mask(bars)

    def _collect(ch_x: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        out: Dict[int, Dict[str, Any]] = {}
        for sd in (1, -1):
            pm = compute_all_pullback_masks(ch_x, tick, sd)
            sp_set = {(int(s["j"]), int(s["tier_f"]), round(float(s["sl_p"]), 6)) for s in pm["spring12"]}
            out[sd] = {
                "mb_1b": compute_macro_big_char_a_1bar(ch_x, sd),
                "zp_up": {(int(s["j"]), round(float(s["sl_p"]), 6)) for s in r151.scan_zp_onset_upgraded(ch_x, tick, sd, min_j=125)},
                "sp": sp_set,
                "masks": {k: pm[k] for k in (
                    "old_dl", "dmg3_a", "zc_t1_mid", "zc_3tier_mid", "zc_t1_slope", "zc_3tier_slope", "zc_3tier_strict"
                )},
            }
        return out

    full_res = _collect(ch_full)
    rng = np.random.default_rng(152)
    ks = sorted(int(k) for k in rng.choice(np.arange(260, len(bars) - 20), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t, _ = r147._prepare_full_ch(sub)
        sub_res = _collect(ch_t)
        for sd in (1, -1):
            if {x for x in full_res[sd]["zp_up"] if x[0] <= k} != sub_res[sd]["zp_up"]:
                trunc_diffs += 1
            if {x for x in full_res[sd]["sp"] if x[0] <= k} != sub_res[sd]["sp"]:
                trunc_diffs += 1
            if not np.array_equal(full_res[sd]["mb_1b"][: k + 1], sub_res[sd]["mb_1b"]):
                trunc_diffs += 1
            for mk, arr in full_res[sd]["masks"].items():
                if not np.array_equal(arr[: k + 1], sub_res[sd]["masks"][mk]):
                    trunc_diffs += 1

    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]),
            "low": -float(b["high"]), "close": -float(b["close"])} for b in bars]
    ch_mir, _ = r147._prepare_full_ch(mir)
    mir_res = _collect(ch_mir)
    danger_mir = r131.precompute_h24_danger_mask(mir)
    sym_diffs = 0
    for sd in (1, -1):
        if {(j, -sl) for j, sl in full_res[sd]["zp_up"]} != mir_res[-sd]["zp_up"]:
            sym_diffs += 1
        if {(j, tf_i, -sl) for j, tf_i, sl in full_res[sd]["sp"]} != mir_res[-sd]["sp"]:
            sym_diffs += 1
        if not np.array_equal(full_res[sd]["mb_1b"], mir_res[-sd]["mb_1b"]):
            sym_diffs += 1
        for mk, arr in full_res[sd]["masks"].items():
            if not np.array_equal(arr, mir_res[-sd]["masks"][mk]):
                sym_diffs += 1

    sim_sym_diff = 0.0
    rk_pos = r147.compute_regime_and_k_masks(ch_full, tick, 1)["macro_big"]
    rk_neg = r147.compute_regime_and_k_masks(ch_mir, tick, -1)["macro_big"]
    for s in r151.scan_zp_onset_upgraded(ch_full, tick, 1, min_j=125)[:8]:
        je = int(s["j"])
        if je >= len(bars) - 2:
            continue
        sl_l, rk_l = float(s["sl_p"]), float(s["risk"])
        a = r151.sim_momdecay_exit_causal(ch_full, je, len(bars) - 1, 1, sl_l, rk_l, cinfo, tc_full,
                                          exit_mode="X0_StepBE", danger_mask_side=danger_full[1], macro_big_mask_side=rk_pos)
        b = r151.sim_momdecay_exit_causal(ch_mir, je, len(bars) - 1, -1, -sl_l, rk_l, cinfo, tc_full,
                                          exit_mode="X0_StepBE", danger_mask_side=danger_mir[-1], macro_big_mask_side=rk_neg)
        sim_sym_diff = max(sim_sym_diff, abs(a["net_2t_r"] - b["net_2t_r"]), abs(a["bars_held"] - b["bars_held"]))

    # Verify 3 Positive Onset Samples (S-0584, S-0585, S-0599) are hit and 0/3 blocked
    s12_dir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
    onset_rows = []
    for sid_full in ONSET_SAMPLES:
        sid = sid_full.split("/")[-1]
        smp = json.loads((s12_dir / "系统记录/samples" / f"{sid}.json").read_text())
        bars_s = si.load_sample_bars(smp, s12_dir)
        times_s = [int(b["time"]) for b in bars_s]
        j_idx = times_s.index(int(smp["main_judgment_time"]))
        side_s = 1 if (smp.get("direction") or "long") != "short" else -1
        tick_s = float((cost_table.get((smp.get("contract_id") or "").split("@")[-1]) or {}).get("tick") or 50.0)
        ch_s, _ = r147._prepare_full_ch(bars_s)
        pm_s = compute_all_pullback_masks(ch_s, tick_s, side_s)
        zp_v0 = {int(x["j"]) for x in r133.scan_zero_param_subvalley_resume(ch_s, tick_s, side_s, min_j=65)}
        zp_up = {int(x["j"]) for x in r151.scan_zp_onset_upgraded(ch_s, tick_s, side_s, min_j=65)}
        p1_v = {int(x["j"]) for x in r137.scan_pool_v3(ch_s, tick_s, side_s, min_j=65, fix_gap_pierce=False, fix_b3a_subvalley=True) if bool(x["youth_strict"])}
        sp_js = {int(x["j"]) for x in pm_s["spring12"]}
        hit_j = next((k for k in sorted(zp_up | p1_v | sp_js) if abs(k - j_idx) <= 2), j_idx)
        onset_rows.append({
            "sample_id": sid_full,
            "tf": smp.get("timeframe"),
            "ZP_V0": any(abs(k - j_idx) <= 2 for k in zp_v0),
            "ZP_OnsetUp": any(abs(k - j_idx) <= 2 for k in zp_up),
            "NR_P1_Youth": any(abs(k - j_idx) <= 2 for k in p1_v),
            "Spring3T": any(abs(k - j_idx) <= 2 for k in sp_js),
            "Blk_OldMagic": bool(pm_s["old_dl"][hit_j]),
            "Blk_ZC_Mid": bool(pm_s["zc_3tier_mid"][hit_j]),
            "Blk_ZC_Slope": bool(pm_s["zc_3tier_slope"][hit_j]),
            "Blk_ZC_Strict": bool(pm_s["zc_3tier_strict"][hit_j]),
        })

    # Verify 7 Negative Exit Samples (STR-V2-0014/...) detection rates on Tier 1..3 ZC_Mid & ZC_Slope
    s14_dir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0014*"))
    mom_rows = []
    for sid_full in MOMDECAY_SAMPLES:
        sid = sid_full.split("/")[-1]
        smp = json.loads((s14_dir / "系统记录/samples" / f"{sid}.json").read_text())
        pee = smp.get("post_entry_evolution") or {}
        segs = smp.get("ma_segments") or []
        bars_s = si.load_sample_bars(smp, s14_dir)
        times_s = [int(b["time"]) for b in bars_s]
        side_s = 1 if (smp.get("direction") or "long") != "short" else -1
        j_ts = smp.get("main_judgment_time") or pee.get("evidence_cutoff") or (segs[-1].get("end_time") if segs else times_s[-1])
        j_idx = times_s.index(int(j_ts)) if int(j_ts) in times_s else int(np.argmin([abs(t - int(j_ts)) for t in times_s]))
        ch_s, _ = r147._prepare_full_ch(bars_s)
        pm_s = compute_all_pullback_masks(ch_s, 1.0, side_s)
        lo, hi = max(0, j_idx - 2), min(len(bars_s), j_idx + 3)
        mom_rows.append({
            "sample_id": sid_full,
            "contract": (smp.get("contract_id") or "").split("@")[-1],
            "tf": smp.get("timeframe"),
            "OldMagic_hit": bool(np.any(pm_s["old_dl"][lo:hi])),
            "ZC_3Tier_Mid_hit": bool(np.any(pm_s["zc_3tier_mid"][lo:hi])),
            "ZC_3Tier_Slope_hit": bool(np.any(pm_s["zc_3tier_slope"][lo:hi])),
            "bg_ZC_Mid_pct": round(float(np.mean(pm_s["zc_3tier_mid"][130 : j_idx + 2])) * 100.0, 1) if j_idx >= 135 else round(float(np.mean(pm_s["zc_3tier_mid"])) * 100.0, 1),
            "bg_ZC_Slope_pct": round(float(np.mean(pm_s["zc_3tier_slope"][130 : j_idx + 2])) * 100.0, 1) if j_idx >= 135 else round(float(np.mean(pm_s["zc_3tier_slope"])) * 100.0, 1),
        })

    return {
        "truncation_points": 30,
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "sim_symmetry_max_diff": round(float(sim_sym_diff), 12),
        "passed": (trunc_diffs == 0 and sym_diffs == 0 and sim_sym_diff <= 1e-9),
        "onset_samples": onset_rows,
        "momdecay_samples": mom_rows,
    }


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    d57_price = float(cost_info["d57_price"])

    pool_keys = (
        "WTA_E0",
        "WTA_E0_OldMagicDL",
        "WTA_E0_ZC_T1_Mid",
        "WTA_E0_ZC_3Tier_Mid",
        "WTA_E0_ZC_T1_Slope",
        "WTA_E0_ZC_3Tier_Slope",
        "WTA_E0_ZC_3Tier_Strict",
        "WTA_E0_CharA1b_ZC_3Tier_Slope",
        "WTA_Onset",
        "WTA_Onset_OldMagicDL",
        "WTA_Onset_ZC_T1_Mid",
        "WTA_Onset_ZC_3Tier_Mid",
        "WTA_Onset_ZC_T1_Slope",
        "WTA_Onset_ZC_3Tier_Slope",
        "WTA_Onset_ZC_3Tier_Strict",
        "WTA_Onset_CharA1b_ZC_3Tier_Mid",
        "WTA_Onset_NoDL_Damaged3",
        "WTA_Spring3T_ZC_3Tier_Mid",
        "Marg_Healthy_Slope",
        "Marg_Blk_OldMagic_Deep",
        "Marg_Blk_OldMagic_Long",
        "Marg_Blk_OldMagic_Union",
        "Marg_Blk_ZC_T1_Slope",
        "Marg_Blk_ZC_T2_Slope_Extra",
        "Marg_Blk_ZC_T3_Slope_Extra",
        "Marg_Blk_ZC_3Tier_Slope",
        "Marg_Blk_ZC_T1_Mid",
        "Marg_Blk_ZC_T2_Mid_Extra",
        "Marg_Blk_ZC_T3_Mid_Extra",
        "Marg_Blk_ZC_3Tier_Mid",
        "Marg_Blk_MA3Dip_Healthy",
    )
    pools: Dict[str, List[Dict[str, Any]]] = {k: [] for k in pool_keys}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 145:
            continue
        n = len(bars)
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        ch, _ = r147._prepare_full_ch(bars)
        dm_map = r131.precompute_h24_danger_mask(bars)
        act20 = r149.compute_active20_ratio(ch, tick)
        atr_arr = np.asarray(ch["atr"], dtype=float)

        sim_cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

        def _get_ex(sd: int, j_e: int, sl_p: float, rk: float, mb_mask: np.ndarray) -> Dict[str, Any]:
            k = (sd, j_e, round(sl_p, 8))
            if k not in sim_cache:
                sim_cache[k] = r151.sim_momdecay_exit_causal(
                    ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc,
                    exit_mode="X0_StepBE", danger_mask_side=dm_map[sd], macro_big_mask_side=mb_mask,
                )
            return sim_cache[k]

        for sd in (1, -1):
            rk_m = r147.compute_regime_and_k_masks(ch, tick, sd)
            mb_mask = rk_m["macro_big"]
            mb_1b = compute_macro_big_char_a_1bar(ch, sd)
            pm = compute_all_pullback_masks(ch, tick, sd)

            zp_v0 = {int(s["j"]): s for s in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125) if int(s["j"]) < n - 1}
            zp_up = {int(s["j"]): s for s in r151.scan_zp_onset_upgraded(ch, tick, sd, min_j=125) if int(s["j"]) < n - 1}
            p1_raw = [
                s for s in r137.scan_pool_v3(ch, tick, sd, min_j=125, fix_gap_pierce=False, fix_b3a_subvalley=True)
                if int(s["j"]) < n - 1 and bool(s["youth_strict"])
            ]

            def _union_with_p1(base_m: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
                out_m = dict(base_m)
                for s in p1_raw:
                    jj = int(s["j"])
                    if jj not in out_m or float(s["risk"]) < float(out_m[jj]["risk"]):
                        out_m[jj] = s
                return out_m

            e0_map = _union_with_p1(zp_v0)
            onset_map = _union_with_p1(zp_up)
            sp_map = dict(onset_map)
            for s in pm["spring12"]:
                jj = int(s["j"])
                if jj < n - 1 and (jj not in sp_map or float(s["risk"]) < float(sp_map[jj]["risk"])):
                    sp_map[jj] = s

            for j_e, sig in sorted(e0_map.items()):
                is_mb = bool(mb_mask[j_e])
                is_mb1b = bool(mb_1b[j_e])
                if not (is_mb or is_mb1b):
                    continue
                atr_v = float(atr_arr[j_e])
                if not (np.isfinite(atr_v) and atr_v > 0.0):
                    continue
                rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
                if not r149.gate_passes("U_Gate2_LowFriction12", tf, rk / tick, rk / atr_v, atr_v / tick, d57_price / max(rk, 1e-9), float(act20[j_e])):
                    continue
                ex = _get_ex(sd, j_e, sl_p, rk, mb_mask)
                rec = {"sym": sym, "symbol": sym, "root": root, "tf": tf, "micro_tf": tf, "pair": f"E0:{tf}", "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, **ex}

                if is_mb1b and not bool(pm["zc_3tier_slope"][j_e]):
                    pools["WTA_E0_CharA1b_ZC_3Tier_Slope"].append(rec)
                if not is_mb:
                    continue

                pools["WTA_E0"].append(rec)
                if not bool(pm["old_dl"][j_e]):
                    pools["WTA_E0_OldMagicDL"].append(rec)
                if not bool(pm["zc_t1_mid"][j_e]):
                    pools["WTA_E0_ZC_T1_Mid"].append(rec)
                if not bool(pm["zc_3tier_mid"][j_e]):
                    pools["WTA_E0_ZC_3Tier_Mid"].append(rec)
                if not bool(pm["zc_t1_slope"][j_e]):
                    pools["WTA_E0_ZC_T1_Slope"].append(rec)
                if not bool(pm["zc_3tier_slope"][j_e]):
                    pools["WTA_E0_ZC_3Tier_Slope"].append(rec)
                    pools["Marg_Healthy_Slope"].append(rec)
                if not bool(pm["zc_3tier_strict"][j_e]):
                    pools["WTA_E0_ZC_3Tier_Strict"].append(rec)

                # Marginal anatomy pools (on E0 WT_A signals)
                if bool(pm["old_deep"][j_e]):
                    pools["Marg_Blk_OldMagic_Deep"].append(rec)
                if bool(pm["old_long"][j_e]):
                    pools["Marg_Blk_OldMagic_Long"].append(rec)
                if bool(pm["old_dl"][j_e]):
                    pools["Marg_Blk_OldMagic_Union"].append(rec)

                t1s, t2s, t3s = bool(pm["tier1_slope"][j_e]), bool(pm["tier2_slope"][j_e]), bool(pm["tier3_slope"][j_e])
                if t1s:
                    pools["Marg_Blk_ZC_T1_Slope"].append(rec)
                elif t2s:
                    pools["Marg_Blk_ZC_T2_Slope_Extra"].append(rec)
                elif t3s:
                    pools["Marg_Blk_ZC_T3_Slope_Extra"].append(rec)
                if t1s or t2s or t3s:
                    pools["Marg_Blk_ZC_3Tier_Slope"].append(rec)

                t1m, t2m, t3m = bool(pm["tier1_mid"][j_e]), bool(pm["tier2_mid"][j_e]), bool(pm["tier3_mid"][j_e])
                if t1m:
                    pools["Marg_Blk_ZC_T1_Mid"].append(rec)
                elif t2m:
                    pools["Marg_Blk_ZC_T2_Mid_Extra"].append(rec)
                elif t3m:
                    pools["Marg_Blk_ZC_T3_Mid_Extra"].append(rec)
                if t1m or t2m or t3m:
                    pools["Marg_Blk_ZC_3Tier_Mid"].append(rec)

                if bool(pm["dmg3_a"][j_e]) and not bool(pm["zc_3tier_slope"][j_e]):
                    pools["Marg_Blk_MA3Dip_Healthy"].append(rec)

            for j_e, sig in sorted(onset_map.items()):
                is_mb = bool(mb_mask[j_e])
                is_mb1b = bool(mb_1b[j_e])
                if not (is_mb or is_mb1b):
                    continue
                atr_v = float(atr_arr[j_e])
                if not (np.isfinite(atr_v) and atr_v > 0.0):
                    continue
                rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
                if not r149.gate_passes("U_Gate2_LowFriction12", tf, rk / tick, rk / atr_v, atr_v / tick, d57_price / max(rk, 1e-9), float(act20[j_e])):
                    continue
                ex = _get_ex(sd, j_e, sl_p, rk, mb_mask)
                rec = {"sym": sym, "symbol": sym, "root": root, "tf": tf, "micro_tf": tf, "pair": f"On:{tf}", "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, **ex}

                if is_mb1b and not bool(pm["zc_3tier_mid"][j_e]):
                    pools["WTA_Onset_CharA1b_ZC_3Tier_Mid"].append(rec)
                if not is_mb:
                    continue

                pools["WTA_Onset"].append(rec)
                if not bool(pm["old_dl"][j_e]):
                    pools["WTA_Onset_OldMagicDL"].append(rec)
                if not bool(pm["zc_t1_mid"][j_e]):
                    pools["WTA_Onset_ZC_T1_Mid"].append(rec)
                if not bool(pm["zc_3tier_mid"][j_e]):
                    pools["WTA_Onset_ZC_3Tier_Mid"].append(rec)
                if not bool(pm["zc_t1_slope"][j_e]):
                    pools["WTA_Onset_ZC_T1_Slope"].append(rec)
                if not bool(pm["zc_3tier_slope"][j_e]):
                    pools["WTA_Onset_ZC_3Tier_Slope"].append(rec)
                if not bool(pm["zc_3tier_strict"][j_e]):
                    pools["WTA_Onset_ZC_3Tier_Strict"].append(rec)
                if not (bool(pm["zc_3tier_mid"][j_e]) or bool(pm["dmg3_a"][j_e])):
                    pools["WTA_Onset_NoDL_Damaged3"].append(rec)

            for j_e, sig in sorted(sp_map.items()):
                if not bool(mb_mask[j_e]) or bool(pm["zc_3tier_mid"][j_e]):
                    continue
                atr_v = float(atr_arr[j_e])
                if not (np.isfinite(atr_v) and atr_v > 0.0):
                    continue
                rk, sl_p = float(sig["risk"]), float(sig["sl_p"])
                if not r149.gate_passes("U_Gate2_LowFriction12", tf, rk / tick, rk / atr_v, atr_v / tick, d57_price / max(rk, 1e-9), float(act20[j_e])):
                    continue
                ex = _get_ex(sd, j_e, sl_p, rk, mb_mask)
                rec = {"sym": sym, "symbol": sym, "root": root, "tf": tf, "micro_tf": tf, "pair": f"Sp:{tf}", "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, **ex}
                pools["WTA_Spring3T_ZC_3Tier_Mid"].append(rec)

    return {"root": root, "pools": pools}


def _audit_table_lines() -> List[str]:
    return [
        "| 策略层级 | 候选组件 | 出现的数字 / 参数 | 是否属魔法数字 | 代码事实与实验依据（零捏造） |",
        "| :--- | :--- | :--- | :---: | :--- |",
        "| **第 1 层：大趋势背景** | `WT_A_MacroBig` | `MA35>MA60>MA120`, 斜率 `j>j-1`, 扩口 `j-5` | 近零常数 | `35/60/120` 为既定均线簇定义；`5` 等于 `MA5` 周期；同步对照了 `1-bar` 单根扩口 `CharA1b`（全零常数） |",
        "| **第 2 层：入场扫描** | `E0_Base` / `Onset` | `ZP` 状态机（零常数）+ `NR_P1_Youth` (`B3A`修/留`B1`) + `W25` (`<=2.5 ATR`) + `min_j=125` | 近零常数（含 `W25`） | `min_j=125` 仅防 `MA120` 预热期无效指标；`W25` 为防极宽止损风险上限；不删 `B1` 因 `WTA` 中 `553` 笔 `B1` 均赚 `+0.4570R` |",
        "| **第 3 层：原坏回调滤网** | `OldMagicDL` (`Proto`) | `24, 15, 0.70, 0.30, 0.40, -0.25, -0.02, 0.04, 14, 7, 0.045` | **是（11 个经验常数）** | 初版验证用经验阈值，`#23/#24` 上正式接入**禁止直接用这版**，须由下方零常数版替换 |",
        "| **第 3 层：零常数替代** | **`ZC_3Tier_Mid / Slope`** | 三档 `(3,5,10,20,35)/(5,10,20,35,60)/(10,20,35,60,120)` + 符号 `0` 与 `1:1`/`1:2` 对称 | **否（0 魔法数字）** | 所有回看窗 (`p, f, m, s, c`) 全等于均线周期自身，`1:2` 即中点/半衰、`0` 为符号反转，完全替换上面 11 个常数且效果持平略优 |",
        "| **第 4 层：物理执行门槛** | `U_Gate2_LowFriction12` | `ATR>=8t`, `stop>=12t`, `stop<=2.5 ATR`, `cr_d57<=12%`, `act20>=85%` | 物理执行底线 | 用于自动剔除 `SA/sp 3m/5m` 等死盘与滑点占比失真合约；属于真实可执行底线而非入场信号拟合参数 |",
        "| **第 5 层：离场与仓位** | `X0_StepBE` + `K=1` | `+1.4R->-0.35R`, `+2.0R->max(0.15R,2t)`, `>=3R` `3-ATR` 吊灯, `48` 根时钟, `K=1` | 既有冻结离场 | `Run 151` 已证伪“删 `+1.4R/+2.0R` 提前推保本”（净亏 `-522.6R~-1,206.1R`）；`3-ATR` 与 `48` 根沿用现役公用离场零件 |",
    ]


def _render_report(res: Dict[str, Any]) -> str:
    sc = res["selfchecks"]
    L: List[str] = [
        "# Run 152 探索报告：单周期三档同构零常数骨架防深长回调（`#23/#24` 候选）与全五层魔法数字清查",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha12']}` · **耗时**：`{res['elapsed_sec']}s`",
        f"- **因果与对称自检 (`{'PASS' if sc['passed'] else 'FAIL'}`)**：`30` 点截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}` / 模拟器镜像最大误差=`{sc['sim_symmetry_max_diff']}`",
        "",
        "## 一、Module 0：碳酸锂 `3` 份起爆样零误杀检验与 `7` 份 `STR-V2-0014` 样本覆盖率",
        "",
        "### 1.1 `3` 份起爆样（`STR-V2-0012/S-0584, S-0585, S-0599`）识别与误杀检验（`0/3` 被拦为通过）",
        "",
        "| 样本全称 | 周期 | `ZP_V0` | `ZP_OnsetUp` | `NR_P1_Youth` | `Spring3T` | `Blk_OldMagic` | `Blk_ZC_Mid` | `Blk_ZC_Slope` | `Blk_ZC_Strict` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in sc["onset_samples"]:
        L.append(
            f"| `{r['sample_id']}` | `{r['tf']}` | `{r['ZP_V0']}` | **`{r['ZP_OnsetUp']}`** | `{r['NR_P1_Youth']}` | `{r['Spring3T']}` | "
            f"`{r['Blk_OldMagic']}` | **`{r['Blk_ZC_Mid']}`** | **`{r['Blk_ZC_Slope']}`** | `{r['Blk_ZC_Strict']}` |"
        )

    L.extend([
        "",
        "### 1.2 `7` 份 `STR-V2-0014` 样本上 `ZC_3Tier`（三档深/长坏回调）触发覆盖率（只作入场过滤，不用于持仓中推保本）",
        "",
        "| 样本全称 | 品种 · 周期 | `OldMagicDL` 命中 | `ZC_3Tier_Mid` 命中 | `ZC_3Tier_Slope` 命中 | 背景率 (`Mid / Slope`) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ])
    for r in sc["momdecay_samples"]:
        L.append(
            f"| `{r['sample_id']}` | `{r['contract']} {r['tf']}` | `{r['OldMagic_hit']}` | `{r['ZC_3Tier_Mid_hit']}` | "
            f"`{r['ZC_3Tier_Slope_hit']}` | `{r['bg_ZC_Mid_pct']:.1f}% / {r['bg_ZC_Slope_pct']:.1f}%` |"
        )

    L.extend([
        "",
        "## 二、Module 1：`#23` 与 `#24` 全五层魔法数字清查总表",
        "",
        *_audit_table_lines(),
        "",
        "## 三、Module 2：全 `15` 品种 × `8` 周期（`U_Gate2 · WT_A_Only · StepBE · K=1`）6 年回测消融",
        "",
        "| 候选策略变体 | 成交笔数 | 6年 D-57 年化 (扣2t总R) | MaxDD | 等15%DD | 胜率 / PF | 5年 Pre25 | Des (25-26) | Fwd (8天) | FT保留 |",
        "| :--- | ---: | ---: | ---: | ---: | :---: | ---: | ---: | :---: | ---: |",
    ])
    L.extend(res["main_table"])
    L.extend([
        "",
        "### 3.1 边际被拦截信号结构解剖（全量 `WT_A` `E0` 原始信号池）",
        "",
        "| 被拦截/分层信号组 | 原始笔数 | D-57 总R | 均R (`D-57`) | 2t 均R | 胜率 | `MFE >= 3R` 比例 | 平均最大推进 (`avg_mfe`) | 含义解读 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    L.extend(res["marg_table"])
    L.append("")
    return "\n".join(L) + "\n"


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    sc = run_module0_checks_and_samples(cost_table)
    print(f"[Run 152] Self-checks done in {time.time() - t0:.1f}s: passed={sc['passed']} "
          f"(trunc={sc['truncation_diffs']}, sym={sc['symmetry_diffs']}, sim={sc['sim_symmetry_max_diff']})", flush=True)
    if not sc["passed"]:
        raise RuntimeError(f"Self-check failed: {sc}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    merged: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    with Pool(processes=6) as pool:
        for res_sym in pool.map(process_symbol_worker, tasks):
            for pk, trs in res_sym["pools"].items():
                merged[pk].extend(trs)

    acc_e0 = r147._k1_select(merged["WTA_E0"])
    acc_on = r147._k1_select(merged["WTA_Onset"])

    order_main = [
        ("WTA_E0", None),
        ("WTA_E0_OldMagicDL", acc_e0),
        ("WTA_E0_ZC_T1_Mid", acc_e0),
        ("WTA_E0_ZC_3Tier_Mid", acc_e0),
        ("WTA_E0_ZC_T1_Slope", acc_e0),
        ("WTA_E0_ZC_3Tier_Slope", acc_e0),
        ("WTA_E0_ZC_3Tier_Strict", acc_e0),
        ("WTA_E0_CharA1b_ZC_3Tier_Slope", acc_e0),
        ("WTA_Onset", acc_on),
        ("WTA_Onset_OldMagicDL", acc_on),
        ("WTA_Onset_ZC_T1_Mid", acc_on),
        ("WTA_Onset_ZC_3Tier_Mid", acc_on),
        ("WTA_Onset_ZC_T1_Slope", acc_on),
        ("WTA_Onset_ZC_3Tier_Slope", acc_on),
        ("WTA_Onset_ZC_3Tier_Strict", acc_on),
        ("WTA_Onset_CharA1b_ZC_3Tier_Mid", acc_on),
        ("WTA_Onset_NoDL_Damaged3", acc_on),
        ("WTA_Spring3T_ZC_3Tier_Mid", acc_on),
    ]
    main_rows, main_json = [], {}
    for k, ref_acc in order_main:
        raw = merged.get(k, [])
        acc = r147._k1_select(raw)
        ev = r147._eval_pack(raw, do_k1=True)
        main_json[k] = ev
        f, p, d, fw = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"], ev["Forward"]
        ft = r147._fat_tail_retain_pct(ref_acc, acc) if ref_acc is not None else 100.0
        main_rows.append(
            f"| `{k}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
            f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
            f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | "
            f"`{p['net_d57']['ann_ret_pct']:+.1f}%` | `{d['net_d57']['ann_ret_pct']:+.1f}%` | "
            f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{ft:.1f}%` |"
        )

    marg_specs = [
        ("Marg_Healthy_Slope", "零常数 Slope 版放行的健康大趋势买点"),
        ("Marg_Blk_OldMagic_Deep", "11 常数原型：过深部分"),
        ("Marg_Blk_OldMagic_Long", "11 常数原型：过长部分"),
        ("Marg_Blk_OldMagic_Union", "11 常数原型并集"),
        ("Marg_Blk_ZC_T1_Slope", "零常数 Slope 第 1 档 (`MA5-10-20`)"),
        ("Marg_Blk_ZC_T2_Slope_Extra", "零常数 Slope 第 2 档 (`MA10-20-35`) 额外补充拦截"),
        ("Marg_Blk_ZC_T3_Slope_Extra", "零常数 Slope 第 3 档 (`MA20-35-60`) 额外补充拦截"),
        ("Marg_Blk_ZC_3Tier_Slope", "零常数 Slope 三档并集（`#23_ZC` 候选过滤规则）"),
        ("Marg_Blk_ZC_T1_Mid", "零常数 Mid 第 1 档 (`MA5-10-20`)"),
        ("Marg_Blk_ZC_T2_Mid_Extra", "零常数 Mid 第 2 档 (`MA10-20-35`) 额外补充拦截"),
        ("Marg_Blk_ZC_T3_Mid_Extra", "零常数 Mid 第 3 档 (`MA20-35-60`) 额外补充拦截"),
        ("Marg_Blk_ZC_3Tier_Mid", "零常数 Mid 三档并集（`#24_ZC` 候选过滤规则）"),
        ("Marg_Blk_MA3Dip_Healthy", "反例：`MA5-10-20` 健康时若误杀 `MA3` 深蹲会损失的高赚单"),
    ]
    marg_rows, marg_json = [], {}
    for mk, desc in marg_specs:
        arr = merged.get(mk, [])
        ms = r147._marginal_summary(arr)
        ft3 = float(np.mean([float(x["mfe_r"]) >= 3.0 for x in arr]) * 100.0) if arr else 0.0
        avg_mfe = float(np.mean([float(x["mfe_r"]) for x in arr])) if arr else 0.0
        marg_json[mk] = {**ms, "mfe_ge_3r_pct": round(ft3, 1), "avg_mfe_r": round(avg_mfe, 2)}
        marg_rows.append(
            f"| `{mk}` | `{ms['n']}` | `{ms['sum_d57_r']:+.1f}R` | **`{ms['avg_d57_r']:+.4f}R`** | "
            f"`{ms['avg_2t_r']:+.4f}R` | `{ms['wr_pct']:.1f}%` | `{ft3:.1f}%` | `{avg_mfe:.2f}R` | {desc} |"
        )

    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    res = {
        "run_id": 152,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha12": sha12,
        "elapsed_sec": round(time.time() - t0, 1),
        "selfchecks": sc,
        "main": main_json,
        "main_table": main_rows,
        "marg": marg_json,
        "marg_table": marg_rows,
    }
    (RUN_DIR / "results_run152.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
    (RUN_DIR / "report.md").write_text(_render_report(res), encoding="utf-8")
    print(f"[Run 152] Finished in {res['elapsed_sec']}s. SHA={sha12}", flush=True)


if __name__ == "__main__":
    main()
