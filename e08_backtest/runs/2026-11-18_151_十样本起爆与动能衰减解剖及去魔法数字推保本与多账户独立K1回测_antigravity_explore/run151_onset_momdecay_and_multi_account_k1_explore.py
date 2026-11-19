#!/usr/bin/env python3
"""
Run 151 Explore (`2026-11-18`):
  Module 0: 30-pt causal truncation + mirror symmetry checks + 10-sample verification:
            - 3 Onset entries: STR-V2-0012/S-0584, S-0585, S-0599
            - 7 Momentum-Decay exits: STR-V2-0014/S-0512, S-0524, S-0529, S-0531, S-0556, S-0562, S-0568
  Module 1: Entry Upgrade ablation (`E0_Base`, `E1_Onset_B1Decel`, `E2_AntiExhaustion`, `E3_Full`)
            across universal 15x8 `U_Gate1_PhysActive` / `U_Gate2_LowFriction12` and `LC6_3m_10m`.
  Module 2: Zero-magic-number Momentum-Decay Exit Upgrade (`X0_StepBE` vs `X1_MomDecay_EarlyBE`
            vs `X2_MomDecay_RiverLock` vs `X3_MomDecay_Close_WTB`) paired on identical entries.
  Module 3: Single-account mixed `K=1` vs Multi-Account independent `K=1` architectures:
            - `Acc1_SingleMixed_K1`
            - `Acc2_ByWorkType_2Accounts` (WT_A BigTrend + WT_B NonBig/Onset, independent K=1)
            - `Acc3_ByTFBand_3Accounts` (3m-10m + 15m-60m + 120m-240m, independent K=1)
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN147_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
RUN148_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_148_NR_P1_Fix1B1Reset分支评估与LC6工种B去F2二次延续失败及超短组合增量回测_antigravity_explore"
RUN149_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_149_全15品种全8周期统一物理活跃度门槛与长拿短拿分流普适性回测_antigravity_explore"

for p in (RUN147_DIR, RUN148_DIR, RUN149_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import run148_nr_p1_fix1_and_lc6_wtb_contfail_portfolio_explore as r148  # noqa: E402
import run149_universal_phys_gate_and_long_short_routing_explore as r149  # noqa: E402

r123 = r147.r123
r131 = r147.r131
r132 = r147.r132
r133 = r147.r133
r137 = r147.r137
core = r147.core
si = r147.si

CUTOFF_STR = r147.CUTOFF_STR
CUTOFF_TS = r147.CUTOFF_TS
SPLIT_2025_TS = r147.SPLIT_2025_TS
FORWARD_FREEZE_TS = r147.FORWARD_FREEZE_TS
LOWCOST6_ROOTS = r147.LOWCOST6_ROOTS
LOAD_TFS: Tuple[str, ...] = r149.LOAD_TFS

ONSET_SAMPLES = ("STR-V2-0012/S-0584", "STR-V2-0012/S-0585", "STR-V2-0012/S-0599")
MOMDECAY_SAMPLES = (
    "STR-V2-0014/S-0512", "STR-V2-0014/S-0524", "STR-V2-0014/S-0529",
    "STR-V2-0014/S-0531", "STR-V2-0014/S-0556", "STR-V2-0014/S-0562", "STR-V2-0014/S-0568",
)


def scan_zp_onset_upgraded(ch: Dict[str, Any], tick: float, side: int, *, min_j: int = 125) -> List[Dict[str, Any]]:
    """
    Upgraded zero-constant ZP_SubV scanner (`E1`):
      1. Tracks pullback regime on carrier `MA20 > MA35 & C > MA35` (doesn't abort if MA10
         briefly touches MA20 during 1st-wave pullback/onset like S-0599).
      2. Checks `body > lower_wick` instead of `body > upper_wick` (doesn't veto strong onset
         push bars with normal upper shadows like S-0584 / S-0585).
      3. Trigger requires `m10 > m20` at j AND (`m10[j] > m20[j]` cross-up in [j-2..j] OR sub-valley resume).
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m5, m10, m20, m35, m60 = ma[5], ma[10], ma[20], ma[35], ma[60]
    n = len(c)
    out: List[Dict[str, Any]] = []
    if n <= min_j + 5:
        return out

    in_pb = False
    pb_C = float("inf")
    sub_C = float("inf")
    sub_bounce_high = float("-inf")
    sub_had_below_m5 = False
    recovered_above_m5 = False
    trend_active = False

    for j in range(36, n):
        atr_j = float(atr[j])
        m5j, m10j, m20j, m35j, m60j = float(m5[j]), float(m10[j]), float(m20[j]), float(m35[j]), float(m60[j])
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(m60j) and np.isfinite(m35[j - 5])):
            trend_active = False
            in_pb = False
            continue
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        if m20j <= m35j or cj <= m35j:
            trend_active = False
            in_pb = False
            continue

        if not trend_active:
            trend_active = True
            in_pb = (cj <= m5j) or (cj < oj and lj <= m5j)
            pb_C = lj
            sub_C = lj
            sub_bounce_high = hj
            sub_had_below_m5 = (cj <= m5j)
            recovered_above_m5 = False
            continue

        if not in_pb:
            if (cj <= m5j) or (cj < oj and lj <= m5j) or (lj <= m5j and cj < oj):
                in_pb = True
                pb_C = lj
                sub_C = lj
                sub_bounce_high = hj
                sub_had_below_m5 = (cj <= m5j) or (lj <= m5j)
                recovered_above_m5 = False
        else:
            if recovered_above_m5 and ((cj <= m5j) or (cj < oj and lj <= m5j)):
                sub_C = lj
                sub_had_below_m5 = (cj <= m5j) or (lj <= m5j)
                recovered_above_m5 = False
            else:
                sub_C = min(sub_C, lj)
                if (cj <= m5j) or (cj <= float(c[j - 1])) or (lj <= m5j):
                    sub_had_below_m5 = True
            pb_C = min(pb_C, lj)

            if j >= min_j:
                dm5 = m5j - float(m5[j - 1])
                dm5_p = float(m5[j - 1]) - float(m5[j - 2])
                dm10 = m10j - float(m10[j - 1])
                dm10_p = float(m10[j - 1]) - float(m10[j - 2])
                dm20 = m20j - float(m20[j - 1])
                dm35 = m35j - float(m35[j - 1])

                ma_ok = (m10j > m20j) and (dm20 > 0.0) and (dm35 > 0.0)
                pierce_m5 = (lj <= m5j + 1e-12 or float(l[j - 1]) <= float(m5[j - 1]) + 1e-12) and (cj > m5j)
                lower_wick = min(oj, cj) - lj
                body = cj - oj
                candle_ok = (body > 0.0) and (body > lower_wick)
                accel_ok = (dm5 > max(0.0, dm5_p)) and (dm10 > max(0.0, dm10_p))

                if ma_ok and sub_had_below_m5 and pierce_m5 and candle_ok and accel_ok:
                    rv = r123.compute_river_state_ch(ch, j, side)
                    if rv != "counter_river_headwind":
                        v_low = min(sub_C, lj)
                        stop_dist = max(cj - (v_low - tick), 2.0 * tick)
                        if stop_dist / atr_j <= 2.5 + 1e-9:
                            sl_p = (cj - stop_dist) if side == 1 else -(cj - stop_dist)
                            out.append({
                                "j": int(j),
                                "side": int(side),
                                "sl_p": float(sl_p),
                                "stop_dist": float(stop_dist),
                                "stop_ticks": float(stop_dist / tick),
                                "stop_atr": float(stop_dist / atr_j),
                                "risk": float(max(stop_dist, 0.5 * atr_j, tick)),
                            })

            if cj > m5j:
                if not recovered_above_m5:
                    sub_bounce_high = hj
                else:
                    sub_bounce_high = max(sub_bounce_high, hj)
                recovered_above_m5 = True

    return out


def compute_b1_decel_and_exhaust_masks(ch: Dict[str, Any], side: int) -> Dict[str, np.ndarray]:
    """
    Strictly causal bar masks for Pool 1 B1 deceleration (rejects 1st-bar micro-touch premature B1)
    and anti-exhaustion (rejects dip_anc_ord >= 3 with >4.5 ATR stretch & shrinking g20_35).
    """
    _, _, _, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3, m5, m10, m20, m35, m50, m60 = ma[3], ma[5], ma[10], ma[20], ma[35], ma[50], ma[60]
    n = len(c)
    b1_decel_ok = np.zeros(n, dtype=bool)
    exhausted = np.zeros(n, dtype=bool)

    ever_sp = False
    in_dip = False
    dip_ord = 0
    saw_decel = False
    in_deep = False

    for j in range(65, n):
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(m60[j]) and np.isfinite(m35[j - 3])):
            ever_sp = False
            in_dip = False
            dip_ord = 0
            saw_decel = False
            in_deep = False
            continue
        if float(m35[j]) <= float(m50[j]):
            ever_sp = False
            in_dip = False
            dip_ord = 0
            saw_decel = False
            in_deep = False
            continue
        if float(m3[j]) > float(m35[j]) and float(m5[j]) > float(m35[j]):
            ever_sp = True
        if not ever_sp:
            continue

        if float(m5[j]) < float(m20[j]):
            if not in_dip:
                dip_ord += 1
                in_dip = True
        else:
            in_dip = False

        if float(m3[j]) < float(m20[j]) or float(m5[j]) < float(m20[j]):
            if not in_deep:
                in_deep = True
                saw_decel = False
            dm3 = float(m3[j]) - float(m3[j - 1])
            dm5 = float(m5[j]) - float(m5[j - 1])
            dm5_p = float(m5[j - 1]) - float(m5[j - 2])
            if dm3 <= 0.0 or dm5 <= dm5_p:
                saw_decel = True
        else:
            in_deep = False

        b1_decel_ok[j] = saw_decel
        g20_35_now = float(m20[j]) - float(m35[j])
        g20_35_prv = float(m20[j - 3]) - float(m35[j - 3])
        if dip_ord >= 3 and (float(c[j]) - float(m60[j])) / aj > 4.5 and (g20_35_now < g20_35_prv):
            exhausted[j] = True

    return {"b1_decel_ok": b1_decel_ok, "exhausted": exhausted}


def precompute_mom_decay_features(ch: Dict[str, Any], side: int) -> Dict[str, np.ndarray]:
    """Causal fast-river momentum-decay mask & rolling wave peaks for self-checks and 7-sample verification."""
    _, _, _, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3, m5, m10, m20 = ma[3], ma[5], ma[10], ma[20]
    n = len(c)
    decay_mask = np.zeros(n, dtype=bool)
    peak_g5 = 0.0
    peak_b5 = 0.0
    in_wave = False

    for j in range(25, n):
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(m20[j]) and np.isfinite(m5[j - 1]) and np.isfinite(m10[j - 1])):
            peak_g5 = 0.0
            peak_b5 = 0.0
            in_wave = False
            continue
        g5_10 = (float(m5[j]) - float(m10[j])) / aj
        b5 = (float(c[j]) - float(c[j - 5])) / aj
        v3 = (float(m3[j]) - float(m3[j - 1])) / aj
        v5 = (float(m5[j]) - float(m5[j - 1])) / aj
        v10 = (float(m10[j]) - float(m10[j - 1])) / aj

        if g5_10 > 0.0:
            if not in_wave:
                in_wave = True
                peak_g5 = g5_10
                peak_b5 = max(b5, 0.0)
            else:
                peak_g5 = max(peak_g5, g5_10)
                peak_b5 = max(peak_b5, b5)
        else:
            # Decay can trigger right on/just after crossing <= 0; reset only after remaining <= 0 for 3 bars
            pass

        if peak_g5 >= 0.60 and g5_10 <= 0.40 * peak_g5:
            if (v3 <= 0.0) or (v5 <= 0.0) or (v10 <= 0.0) or (b5 <= 0.25 * max(peak_b5, 1e-6)):
                decay_mask[j] = True

        if j >= 28 and g5_10 <= -0.15 and ((float(m5[j - 1]) - float(m10[j - 1])) / aj <= -0.15):
            in_wave = False
            peak_g5 = 0.0
            peak_b5 = 0.0

    return {"decay_mask": decay_mask}


def sim_momdecay_exit_causal(
    ch: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    exit_mode: str,
    danger_mask_side: np.ndarray,
    macro_big_mask_side: np.ndarray,
) -> Dict[str, Any]:
    """
    Strictly causal exit simulator comparing magic-number `X0_StepBE` vs zero-magic-number Momentum-Decay exits:
      - X0_StepBE: +1.4R->-0.35R, +2.0R->+max(0.15R,2t), >=3R 3-ATR chandelier, 48-bar no-2R clock
      - X1_MomDecay_EarlyBE: X0 + if best_fav>=0.60R & wave peak g5_10>=0.60 ATR & fast-river momentum decays,
                             immediately ratchet stop to net BE (if close > net_be) or -0.35R (if close > -0.35R)
      - X2_MomDecay_RiverLock: X1 + in 1.5R..3.0R blind spot on momentum decay, lock +0.45*MFE (non-big)
                               or max(net_be, MA20 - 0.5*ATR, +0.35*MFE) (macro_big), always <= close - tick
      - X3_MomDecay_Close_WTB: X1 stops + if best_fav>=0.80R & mom_decay & (c<MA10 or B10<=0 or DangerK)
                               & NOT macro_big, close at open[cur_i+1]
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3, m5, m10, m20 = ma[3], ma[5], ma[10], ma[20]
    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    entry_p = float(c[j_entry])
    atr_j = float(atr[j_entry]) if np.isfinite(atr[j_entry]) and atr[j_entry] > 0.0 else 1.0
    sl_p = float(sl_price) if side == 1 else -float(sl_price)
    sl_init_mir = sl_p
    net_be_p = entry_p + max(0.15 * r_denom, 2.0 * tick)
    half_loss_p = entry_p - 0.35 * r_denom

    # Causal rolling peaks seeded from recent wave context [max(20, j_entry-4) .. j_entry]
    peak_g5 = 0.0
    peak_g10 = 0.0
    peak_b5 = 0.0
    for k0 in range(max(20, j_entry - 4), j_entry + 1):
        ak0 = float(atr[k0]) if np.isfinite(atr[k0]) and atr[k0] > 0.0 else atr_j
        if np.isfinite(m5[k0]) and np.isfinite(m10[k0]):
            peak_g5 = max(peak_g5, (float(m5[k0]) - float(m10[k0])) / ak0)
        if np.isfinite(m10[k0]) and np.isfinite(m20[k0]):
            peak_g10 = max(peak_g10, (float(m10[k0]) - float(m20[k0])) / ak0)
        if k0 >= 5:
            peak_b5 = max(peak_b5, (float(c[k0]) - float(c[k0 - 5])) / ak0)

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    pending_exit = False
    early_be_hits = 0
    lock_hits = 0
    end_lim = min(j_entry + 9999, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om, hm, lm, cm = float(o[cur_i]), float(h[cur_i]), float(l[cur_i]), float(c[cur_i])
        at_cur = float(atr[cur_i]) if np.isfinite(atr[cur_i]) and atr[cur_i] > 0.0 else atr_j

        if pending_exit:
            final_p, final_i, reason = om, cur_i, "momdecay_close_wtb"
            break

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = hm - entry_p
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i

        # 48-bar stagnant check kept for exact parity with X0_StepBE
        if best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
            reason = "stagnant_no2r_48"
            break

        # Baseline X0_StepBE stops
        if best_fav >= 2.0 * r_denom:
            if net_be_p > sl_p:
                sl_p = net_be_p
                if be_i is None:
                    be_i = cur_i
        elif best_fav >= 1.4 * r_denom:
            if half_loss_p > sl_p:
                sl_p = half_loss_p

        if best_fav >= 3.0 * r_denom:
            cand_ch = (entry_p + best_fav) - 3.0 * at_cur
            if cand_ch > sl_p:
                sl_p = cand_ch
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        if exit_mode in ("X1_MomDecay_EarlyBE", "X2_MomDecay_RiverLock", "X3_MomDecay_Close_WTB"):
            g5 = (float(m5[cur_i]) - float(m10[cur_i])) / at_cur if np.isfinite(m10[cur_i]) else 0.0
            g10 = (float(m10[cur_i]) - float(m20[cur_i])) / at_cur if np.isfinite(m20[cur_i]) else 0.0
            b5 = (cm - float(c[cur_i - 5])) / at_cur if cur_i >= 5 else 0.0
            b10 = (cm - float(c[cur_i - 10])) / at_cur if cur_i >= 10 else 0.0
            v3 = (float(m3[cur_i]) - float(m3[cur_i - 1])) / at_cur if np.isfinite(m3[cur_i - 1]) else 0.0
            v5 = (float(m5[cur_i]) - float(m5[cur_i - 1])) / at_cur if np.isfinite(m5[cur_i - 1]) else 0.0
            v10 = (float(m10[cur_i]) - float(m10[cur_i - 1])) / at_cur if np.isfinite(m10[cur_i - 1]) else 0.0

            peak_g5 = max(peak_g5, g5)
            peak_g10 = max(peak_g10, g10)
            peak_b5 = max(peak_b5, b5)

            mom_decay = (
                (peak_g5 >= 0.60)
                and (g5 <= 0.40 * peak_g5)
                and (v3 <= 0.0 or v5 <= 0.0 or v10 <= 0.0 or b5 <= 0.25 * max(peak_b5, 1e-6))
            )

            if best_fav >= 0.60 * r_denom and mom_decay:
                if cm > net_be_p + tick:
                    if net_be_p > sl_p:
                        sl_p = net_be_p
                        early_be_hits += 1
                        if be_i is None:
                            be_i = cur_i
                elif cm > half_loss_p + tick:
                    if half_loss_p > sl_p:
                        sl_p = half_loss_p
                        early_be_hits += 1

            is_big = bool(macro_big_mask_side[cur_i])
            if exit_mode == "X2_MomDecay_RiverLock" and best_fav >= 1.5 * r_denom:
                decay_1020 = (peak_g10 >= 0.60 and g10 <= 0.45 * peak_g10 and v10 <= 0.0)
                if mom_decay or decay_1020:
                    if is_big and np.isfinite(m20[cur_i]):
                        raw_lock = max(net_be_p, float(m20[cur_i]) - 0.5 * at_cur, entry_p + 0.35 * best_fav)
                    else:
                        raw_lock = max(net_be_p, entry_p + 0.45 * best_fav)
                    cand_lock = min(raw_lock, cm - tick)
                    if cand_lock > sl_p and cm > entry_p:
                        sl_p = cand_lock
                        lock_hits += 1
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i

            if exit_mode == "X3_MomDecay_Close_WTB" and best_fav >= 0.80 * r_denom and mom_decay and (not is_big):
                below_m10 = np.isfinite(m10[cur_i]) and cm < float(m10[cur_i])
                if below_m10 or b10 <= 0.0 or bool(danger_mask_side[cur_i]):
                    pending_exit = True

    gross_r = (final_p - entry_p) / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    d57_p = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"])
    c_d57_r = d57_p / r_denom
    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "early_be_hits": int(early_be_hits),
        "lock_hits": int(lock_hits),
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "stop_ticks": float(abs(entry_p - sl_init_mir) / tick),
        "risk_pts": float(r_denom),
        "entry_p": float(entry_p if side == 1 else -entry_p),
        "stop_pct": float(r_denom / max(abs(entry_p), 1e-9)),
        "one_lot_risk_rmb": float(r_denom * float(cost_info["multiplier"])),
    }


def run_module0_checks_and_10samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    cinfo = cost_table["SHFE.br"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@SHFE.br", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-700:]
    ch_full, _ = r147._prepare_full_ch(bars)
    tc_full = np.array([int(b["time"]) + 600 for b in bars], dtype=np.int64)
    danger_full = r131.precompute_h24_danger_mask(bars)

    def _collect(ch_x: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
        out: Dict[int, Dict[str, Any]] = {}
        for sd in (1, -1):
            out[sd] = {
                "rk": r147.compute_regime_and_k_masks(ch_x, tick, sd),
                "zp_up": {(int(s["j"]), round(float(s["sl_p"]), 6)) for s in scan_zp_onset_upgraded(ch_x, tick, sd, min_j=125)},
                "b1ex": compute_b1_decel_and_exhaust_masks(ch_x, sd),
                "md": precompute_mom_decay_features(ch_x, sd)["decay_mask"],
            }
        return out

    full_res = _collect(ch_full)
    rng = np.random.default_rng(151)
    ks = sorted(int(k) for k in rng.choice(np.arange(260, len(bars) - 20), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t, _ = r147._prepare_full_ch(sub)
        sub_res = _collect(ch_t)
        for sd in (1, -1):
            if {x for x in full_res[sd]["zp_up"] if x[0] <= k} != sub_res[sd]["zp_up"]:
                trunc_diffs += 1
            for mk in ("b1_decel_ok", "exhausted"):
                if not np.array_equal(full_res[sd]["b1ex"][mk][: k + 1], sub_res[sd]["b1ex"][mk]):
                    trunc_diffs += 1
            if not np.array_equal(full_res[sd]["md"][: k + 1], sub_res[sd]["md"]):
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
        for mk in ("b1_decel_ok", "exhausted"):
            if not np.array_equal(full_res[sd]["b1ex"][mk], mir_res[-sd]["b1ex"][mk]):
                sym_diffs += 1
        if not np.array_equal(full_res[sd]["md"], mir_res[-sd]["md"]):
            sym_diffs += 1

    sim_sym_diff = 0.0
    for s in scan_zp_onset_upgraded(ch_full, tick, 1, min_j=125)[:8]:
        je = int(s["j"])
        if je >= len(bars) - 2:
            continue
        sl_l, rk_l = float(s["sl_p"]), float(s["risk"])
        for exm in ("X0_StepBE", "X1_MomDecay_EarlyBE", "X2_MomDecay_RiverLock", "X3_MomDecay_Close_WTB"):
            a = sim_momdecay_exit_causal(ch_full, je, len(bars) - 1, 1, sl_l, rk_l, cinfo, tc_full,
                                         exit_mode=exm, danger_mask_side=danger_full[1],
                                         macro_big_mask_side=full_res[1]["rk"]["macro_big"])
            b = sim_momdecay_exit_causal(ch_mir, je, len(bars) - 1, -1, -sl_l, rk_l, cinfo, tc_full,
                                         exit_mode=exm, danger_mask_side=danger_mir[-1],
                                         macro_big_mask_side=mir_res[-1]["rk"]["macro_big"])
            sim_sym_diff = max(sim_sym_diff, abs(a["net_2t_r"] - b["net_2t_r"]), abs(a["bars_held"] - b["bars_held"]))

    # Verify 3 Onset entry samples (STR-V2-0012/S-0584, S-0585, S-0599)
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
        zp_v0 = {int(x["j"]) for x in r133.scan_zero_param_subvalley_resume(ch_s, tick_s, side_s, min_j=65)}
        zp_up = {int(x["j"]) for x in scan_zp_onset_upgraded(ch_s, tick_s, side_s, min_j=65)}
        p1_v = {int(x["j"]) for x in r137.scan_pool_v3(ch_s, tick_s, side_s, min_j=65, fix_gap_pierce=False, fix_b3a_subvalley=True) if bool(x["youth_strict"])}
        h_v0 = any(abs(k - j_idx) <= 2 for k in zp_v0)
        h_zp_up = any(abs(k - j_idx) <= 2 for k in zp_up)
        h_p1 = any(abs(k - j_idx) <= 2 for k in p1_v)
        onset_rows.append({
            "sample_id": sid_full, "tf": smp.get("timeframe"),
            "ZP_V0": h_v0, "ZP_OnsetUp": h_zp_up, "NR_P1_Youth": h_p1,
            "E1_Union": (h_zp_up or h_p1),
        })

    # Verify 7 Momentum-Decay exit samples (STR-V2-0014/...)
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
        md_s = precompute_mom_decay_features(ch_s, side_s)["decay_mask"]
        dm_s = r131.precompute_h24_danger_mask(bars_s)[side_s]
        h24_hit = bool(np.any(dm_s[max(0, j_idx - 1) : min(len(bars_s), j_idx + 2)]))
        md_hit = bool(np.any(md_s[max(0, j_idx - 1) : min(len(bars_s), j_idx + 2)]))
        w3 = r147._window_any(md_s, 1, 1)
        bg3 = float(np.mean(w3[65 : j_idx + 2])) * 100.0
        mom_rows.append({
            "sample_id": sid_full, "contract": (smp.get("contract_id") or "").split("@")[-1],
            "tf": smp.get("timeframe"), "MomDecay_j1": md_hit, "H24_Danger_j1": h24_hit,
            "bg3_cov_pct": round(bg3, 1),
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
    is_lc6 = root in LOWCOST6_ROOTS

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        n = len(bars)
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        ch, _ = r147._prepare_full_ch(bars)
        dm_map = r131.precompute_h24_danger_mask(bars)
        act20 = r149.compute_active20_ratio(ch, tick)
        atr_arr = np.asarray(ch["atr"], dtype=float)

        sim_cache: Dict[Tuple[int, int, float, str], Dict[str, Any]] = {}

        def _get_ex(sd: int, j_e: int, sl_p: float, rk: float, exm: str, mb_mask: np.ndarray) -> Dict[str, Any]:
            k = (sd, j_e, round(sl_p, 8), exm)
            if k not in sim_cache:
                sim_cache[k] = sim_momdecay_exit_causal(
                    ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc,
                    exit_mode=exm, danger_mask_side=dm_map[sd], macro_big_mask_side=mb_mask,
                )
            return sim_cache[k]

        for sd in (1, -1):
            rk_m = r147.compute_regime_and_k_masks(ch, tick, sd)
            mb_mask = rk_m["macro_big"]
            b1ex = compute_b1_decel_and_exhaust_masks(ch, sd)

            zp_v0 = {int(s["j"]): s for s in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125) if int(s["j"]) < n - 1}
            zp_up = {int(s["j"]): s for s in scan_zp_onset_upgraded(ch, tick, sd, min_j=125) if int(s["j"]) < n - 1}
            p1_raw = [
                s for s in r137.scan_pool_v3(ch, tick, sd, min_j=125, fix_gap_pierce=False, fix_b3a_subvalley=True)
                if int(s["j"]) < n - 1 and bool(s["youth_strict"])
            ]
            p1_base: Dict[int, Dict[str, Any]] = {}
            p1_decel: Dict[int, Dict[str, Any]] = {}
            for s in p1_raw:
                jj = int(s["j"])
                if jj not in p1_base or float(s["risk"]) < float(p1_base[jj]["risk"]):
                    p1_base[jj] = s
                if str(s["branch"]) == "B1" and not bool(b1ex["b1_decel_ok"][jj]):
                    continue
                if jj not in p1_decel or float(s["risk"]) < float(p1_decel[jj]["risk"]):
                    p1_decel[jj] = s

            def _union(m_a: Dict[int, Dict[str, Any]], m_b: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
                res = dict(m_a)
                for jj, sb in m_b.items():
                    if jj not in res or float(sb["risk"]) < float(res[jj]["risk"]):
                        res[jj] = sb
                return res

            e0_map = _union(zp_v0, p1_base)
            e1_map = _union(zp_up, p1_decel)
            e2_map = {jj: sg for jj, sg in e0_map.items() if not bool(b1ex["exhausted"][jj])}
            e3_map = {jj: sg for jj, sg in e1_map.items() if not bool(b1ex["exhausted"][jj])}

            # Build per-gate union of candidates to avoid simulating unused entries
            all_js = sorted(set(e0_map.keys()) | set(e3_map.keys()))
            for j_e in all_js:
                atr_v = float(atr_arr[j_e])
                if not (np.isfinite(atr_v) and atr_v > 0.0):
                    continue
                for vname, emap in (("E0_Base", e0_map), ("E1_Onset_B1Decel", e1_map),
                                    ("E2_AntiExhaustion", e2_map), ("E3_Full", e3_map)):
                    sig = emap.get(j_e)
                    if sig is None:
                        continue
                    rk = float(sig["risk"])
                    sl_p = float(sig["sl_p"])
                    st_t = rk / tick
                    st_atr = rk / atr_v
                    atr_t = atr_v / tick
                    cr_d57 = d57_price / max(rk, 1e-9)
                    act_v = float(act20[j_e])

                    pass_u1 = r149.gate_passes("U_Gate1_PhysActive", tf, st_t, st_atr, atr_t, cr_d57, act_v)
                    pass_u2 = r149.gate_passes("U_Gate2_LowFriction12", tf, st_t, st_atr, atr_t, cr_d57, act_v)
                    pass_lc6 = is_lc6 and (tf in ("3m", "5m", "10m")) and (st_t + 1e-9 >= 8.0) and (cr_d57 <= 0.18 + 1e-9)
                    if not (pass_u1 or pass_u2 or pass_lc6):
                        continue

                    ex_list = ("X0_StepBE", "X1_MomDecay_EarlyBE", "X2_MomDecay_RiverLock", "X3_MomDecay_Close_WTB") if vname in ("E0_Base", "E3_Full") else ("X0_StepBE", "X2_MomDecay_RiverLock")
                    is_big = bool(mb_mask[j_e])
                    tf_band = "TF_S" if tf in ("3m", "5m", "10m") else ("TF_M" if tf in ("15m", "30m", "60m") else "TF_L")

                    for exm in ex_list:
                        ex = _get_ex(sd, j_e, sl_p, rk, exm, mb_mask)
                        rec = {
                            "sym": sym, "symbol": sym, "root": root, "tf": tf, "micro_tf": tf,
                            "pair": f"{vname}:{tf}", "side": sd, "j": j_e,
                            "entry_close_ts": int(tc[j_e]), "tier": 1,
                            "is_macro_big": is_big, "tf_band": tf_band, **ex,
                        }
                        if pass_u1:
                            pools[f"U1|{vname}|{exm}"].append(rec)
                        if pass_u2:
                            pools[f"U2|{vname}|{exm}"].append(rec)
                        if pass_lc6:
                            pools[f"LC6|{vname}|{exm}"].append(rec)

            # Collect exact E3 vs E0 marginal diffs under U_Gate1 (using X0_StepBE)
            for j_e in sorted(set(e3_map.keys()) ^ set(e0_map.keys())):
                sig = e3_map.get(j_e) or e0_map.get(j_e)
                atr_v = float(atr_arr[j_e])
                if not (np.isfinite(atr_v) and atr_v > 0.0):
                    continue
                rk = float(sig["risk"])
                sl_p = float(sig["sl_p"])
                if not r149.gate_passes("U_Gate1_PhysActive", tf, rk / tick, rk / atr_v, atr_v / tick, d57_price / max(rk, 1e-9), float(act20[j_e])):
                    continue
                ex = _get_ex(sd, j_e, sl_p, rk, "X0_StepBE", mb_mask)
                rec = {"sym": sym, "symbol": sym, "tf": tf, "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), **ex}
                if j_e in e3_map and j_e not in e0_map:
                    pools["Marg|U1|Added_By_E3"].append(rec)
                else:
                    pools["Marg|U1|Blocked_By_E3"].append(rec)

    return {"root": root, "pools": dict(pools)}


def _paired_exit_diff(base_raw: Sequence[Dict[str, Any]], test_raw: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    b_map = {(t["sym"], t["tf"], int(t["side"]), int(t["entry_close_ts"])): t for t in base_raw}
    t_map = {(t["sym"], t["tf"], int(t["side"]), int(t["entry_close_ts"])): t for t in test_raw}
    common = sorted(set(b_map.keys()) & set(t_map.keys()))
    changed, d57_sum, d2t_sum, saved_losers, lost_big = 0, 0.0, 0.0, 0, 0
    for k in common:
        tb, tt = b_map[k], t_map[k]
        df2 = float(tt["net_2t_r"]) - float(tb["net_2t_r"])
        df57 = float(tt["net_d57_r"]) - float(tb["net_d57_r"])
        if int(tt["exit_idx"]) != int(tb["exit_idx"]) or abs(df2) > 1e-9:
            changed += 1
            d57_sum += df57
            d2t_sum += df2
            if float(tb["net_2t_r"]) < -0.5 and float(tt["net_2t_r"]) >= -0.2:
                saved_losers += 1
            if float(tb["net_2t_r"]) >= 3.0 and df2 < -1.0:
                lost_big += 1
    return {
        "common": len(common), "changed": changed,
        "saved_losers": saved_losers, "hurt_big3R": lost_big,
        "d57_delta_r": round(d57_sum, 2), "d2t_delta_r": round(d2t_sum, 2),
    }


def _render_report(res: Dict[str, Any]) -> str:
    sc = res["selfchecks"]
    L: List[str] = [
        "# Run 151 探索报告：10 样本起爆与动能衰减解剖 + 去魔法数字离场 + 入场升级 + 多账户独立 `K=1` 对比",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha12']}` · **耗时**：`{res['elapsed_sec']}s`",
        f"- **因果与对称自检 (`{'PASS' if sc['passed'] else 'FAIL'}`)**：`30` 点截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}` / 模拟器镜像最大误差=`{sc['sim_symmetry_max_diff']}`",
        "",
        "## 一、Module 0：10 份新样本解剖与识别验证",
        "",
        "### 1.1 `3` 份起爆入场样本（`GFEX.lc 2025-10-22` 多周期孪生）",
        "",
        "| 样本全称 | 周期 | 原版 `ZP_V0` | 升级 `ZP_OnsetUp` | `NR_P1_Youth` | `E1` 并集 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in sc["onset_samples"]:
        L.append(f"| `{r['sample_id']}` | `{r['tf']}` | `{r['ZP_V0']}` | `{r['ZP_OnsetUp']}` | `{r['NR_P1_Youth']}` | **`{r['E1_Union']}`** |")
    L.extend([
        "",
        "### 1.2 `7` 份动能衰减离场样本（`STR-V2-0014` · `j±1` 命中率与全图背景覆盖）",
        "",
        "| 样本全称 | 品种 · 周期 | 零魔法数字 `MomDecay (j±1)` | 旧 `H-24 危险K (j±1)` | `MomDecay` 全图背景覆盖 |",
        "| :--- | :---: | :---: | :---: | ---: |",
    ])
    for r in sc["momdecay_samples"]:
        L.append(f"| `{r['sample_id']}` | `{r['contract']} {r['tf']}` | **`{r['MomDecay_j1']}`** | `{r['H24_Danger_j1']}` | `{r['bg3_cov_pct']:.1f}%` |")
    L.extend([
        "",
        "## 二、Module 1：入场改进单变量消融（`E0 -> E1 -> E2 -> E3`）与边际单拆",
        "",
        "| 门槛 · 入场变体 · 离场 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57` | `Des25-26 D-57` | `11-09` 前向 | 肥尾保留% |",
        "| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: |",
    ])
    L.extend(res["m1_table"])
    L.extend([
        "",
        "### 2.1 `U_Gate1` 下 `E3_Full` 净新增与净拦截边际交易",
        "",
        "| 边际集合 | 笔数 | `D-57 SumR (均R)` | `2t SumR (均R)` | 胜率 | `11-09` 前向 |",
        "| :--- | ---: | :---: | :---: | ---: | :---: |",
    ])
    L.extend(res["m1_marg_table"])
    L.extend([
        "",
        "## 三、Module 2：去魔法数字“动能衰减推保本 & 盲区锁利”离场配对（固定同入场）",
        "",
        "| 域 · 入场 · 离场方案 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `11-09` 前向 | 肥尾保留% | 配对改变数(`救回损单`/`伤3R单`) · `D-57/2t ΔR` |",
        "| :--- | ---: | :---: | ---: | ---: | :---: | :---: | ---: | :---: |",
    ])
    L.extend(res["m2_table"])
    L.extend([
        "",
        "## 四、Module 3：单账户混跑 `K=1` vs 多账户独立 `K=1`（全 `15×8` 同总风险 `1R=0.5%` 等权）",
        "",
        "| 门槛 · 架构（各账户独立 `K=1` 等权或分权） | 账户数 | 总笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 / Des` | `11-09` 前向 | 峰值并发 / 峰值保证金 |",
        "| :--- | ---: | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: |",
    ])
    L.extend(res["m3_table"])
    L.append("")
    return "\n".join(L) + "\n"


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    sc = run_module0_checks_and_10samples(cost_table)
    print(f"[Run 151] Self-checks done in {time.time()-t0:.1f}s: passed={sc['passed']} "
          f"(trunc={sc['truncation_diffs']}, sym={sc['symmetry_diffs']}, sim={sc['sim_symmetry_max_diff']})", flush=True)
    if not sc["passed"]:
        raise RuntimeError(f"Self-check failed: {sc}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    merged: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    with Pool(processes=6) as pool:
        for res_sym in pool.map(process_symbol_worker, tasks):
            for pk, trs in res_sym["pools"].items():
                merged[pk].extend(trs)

    def _std_row(label: str, raw: Sequence[Dict[str, Any]], base_acc: Optional[Sequence[Dict[str, Any]]] = None) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
        acc = r147._k1_select(raw)
        ev = r147._eval_pack(raw, do_k1=True)
        f, p, d, fw = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"], ev["Forward"]
        if f.get("n_trades", 0) == 0:
            return f"| `{label}` | `0` | — | — | — | — | — | — | — | — |", ev, acc
        ft = r147._fat_tail_retain_pct(base_acc, acc) if base_acc is not None else 100.0
        pre_s = f"`{p['net_d57']['ann_ret_pct']:+.1f}%`" if p.get("n_trades", 0) >= 5 else "`—`"
        des_s = f"`{d['net_d57']['ann_ret_pct']:+.1f}%`" if d.get("n_trades", 0) > 0 else "`—`"
        row = (
            f"| `{label}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
            f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
            f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | {pre_s} | {des_s} | "
            f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{ft:.1f}%` |"
        )
        return row, ev, acc

    # Module 1: Entry Upgrade Ablation
    m1_rows, m1_json = [], {}
    for gk in ("U1", "U2", "LC6"):
        b_acc = r147._k1_select(merged.get(f"{gk}|E0_Base|X0_StepBE", []))
        for vn in ("E0_Base", "E1_Onset_B1Decel", "E2_AntiExhaustion", "E3_Full"):
            for exm in ("X0_StepBE", "X2_MomDecay_RiverLock"):
                k = f"{gk}|{vn}|{exm}"
                row, ev, _ = _std_row(k, merged.get(k, []), b_acc if not (vn == "E0_Base" and exm == "X0_StepBE") else None)
                m1_rows.append(row)
                m1_json[k] = ev

    m1_marg_rows, m1_marg_json = [], {}
    for mk in ("Marg|U1|Added_By_E3", "Marg|U1|Blocked_By_E3"):
        ms = r147._marginal_summary(merged.get(mk, []))
        m1_marg_json[mk] = ms
        m1_marg_rows.append(
            f"| `{mk}` | `{ms['n']}` | `{ms['sum_d57_r']:+.1f}R ({ms['avg_d57_r']:+.4f})` | "
            f"`{ms['sum_2t_r']:+.1f}R ({ms['avg_2t_r']:+.4f})` | `{ms['wr_pct']:.1f}%` | `{ms['fwd_n']} / {ms['fwd_2t_r']:+.2f}R` |"
        )

    # Module 2: Exit Pairing on E0_Base & E3_Full
    m2_rows, m2_json = [], {}
    for gk in ("U1", "U2", "LC6"):
        for vn in ("E0_Base", "E3_Full"):
            raw0 = merged.get(f"{gk}|{vn}|X0_StepBE", [])
            acc0 = r147._k1_select(raw0)
            for exm in ("X0_StepBE", "X1_MomDecay_EarlyBE", "X2_MomDecay_RiverLock", "X3_MomDecay_Close_WTB"):
                k = f"{gk}|{vn}|{exm}"
                raw = merged.get(k, [])
                acc = r147._k1_select(raw)
                ev = r147._eval_pack(raw, do_k1=True)
                pd = _paired_exit_diff(raw0, raw) if exm != "X0_StepBE" else {
                    "common": len(raw0), "changed": 0, "saved_losers": 0, "hurt_big3R": 0, "d57_delta_r": 0.0, "d2t_delta_r": 0.0
                }
                ft = r147._fat_tail_retain_pct(acc0, acc) if exm != "X0_StepBE" else 100.0
                m2_json[k] = {"account": ev, "paired": pd, "ft_pct": ft}
                f, fw = ev["Full"], ev["Forward"]
                if f.get("n_trades", 0) == 0:
                    continue
                m2_rows.append(
                    f"| `{k}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
                    f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
                    f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | "
                    f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{ft:.1f}%` | "
                    f"`{pd['changed']} ({pd['saved_losers']}/{pd['hurt_big3R']})` · `{pd['d57_delta_r']:+.1f}R / {pd['d2t_delta_r']:+.1f}R` |"
                )

    # Module 3: Single Mixed Account K=1 vs Multi-Account Independent K=1
    m3_rows, m3_json = [], {}
    for gk in ("U1", "U2"):
        for vn in ("E0_Base", "E3_Full"):
            for exm in ("X0_StepBE", "X2_MomDecay_RiverLock"):
                raw_all = merged.get(f"{gk}|{vn}|{exm}", [])
                raw_wta = [t for t in raw_all if bool(t["is_macro_big"])]
                raw_wtb = [t for t in raw_all if not bool(t["is_macro_big"])]
                raw_wtb_close = [t for t in merged.get(f"{gk}|{vn}|X3_MomDecay_Close_WTB", []) if not bool(t["is_macro_big"])]
                raw_s = [t for t in raw_all if t["tf_band"] == "TF_S"]
                raw_m = [t for t in raw_all if t["tf_band"] == "TF_M"]
                raw_l = [t for t in raw_all if t["tf_band"] == "TF_L"]

                configs = [
                    (f"{gk}|{vn}|{exm}|Acc1_SingleMixed_K1", [("Mixed", r147._k1_select(raw_all))]),
                    (f"{gk}|{vn}|{exm}|Acc1_Solo_WTA_Only", [("WTA", r147._k1_select(raw_wta))]),
                    (f"{gk}|{vn}|{exm}|Acc2_WT_A_Plus_WT_B_2Acc (50/50)", [
                        ("WT_A", r147._k1_select(raw_wta)),
                        ("WT_B", r147._k1_select(raw_wtb)),
                    ]),
                    (f"{gk}|{vn}|{exm}|Acc2_WT_A_Plus_WTB_Close_2Acc (50/50)", [
                        ("WT_A", r147._k1_select(raw_wta)),
                        ("WT_B_Close", r147._k1_select(raw_wtb_close)),
                    ]),
                    (f"{gk}|{vn}|{exm}|Acc3_TFBand_SML_3Acc (1/3 each)", [
                        ("TF_S", r147._k1_select(raw_s)),
                        ("TF_M", r147._k1_select(raw_m)),
                        ("TF_L", r147._k1_select(raw_l)),
                    ]),
                ]
                for cname, seats in configs:
                    ev = r148._eval_portfolio_equal_risk(seats)
                    m3_json[cname] = ev
                    f, p, d, fw = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"], ev["Forward"]
                    if f.get("n_trades", 0) == 0:
                        continue
                    pre_d = f"`{p['net_d57']['ann_ret_pct']:+.1f}%`" if p.get("n_trades", 0) >= 5 else "`—`"
                    des_d = f"`{d['net_d57']['ann_ret_pct']:+.1f}%`" if d.get("n_trades", 0) > 0 else "`—`"
                    m3_rows.append(
                        f"| `{cname}` | `{ev['n_seats']}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
                        f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
                        f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | {pre_d} / {des_d} | "
                        f"`{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{f['peak_pos']} / {f['peak_margin_pct']:.1f}%` |"
                    )

    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    res = {
        "run_id": 151,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha12": sha12,
        "elapsed_sec": round(time.time() - t0, 1),
        "selfchecks": sc,
        "m1": m1_json,
        "m1_table": m1_rows,
        "m1_marg": m1_marg_json,
        "m1_marg_table": m1_marg_rows,
        "m2": m2_json,
        "m2_table": m2_rows,
        "m3": m3_json,
        "m3_table": m3_rows,
    }
    (RUN_DIR / "results_run151.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
    (RUN_DIR / "report.md").write_text(_render_report(res), encoding="utf-8")
    print(f"[Run 151] Finished in {res['elapsed_sec']}s. SHA={sha12}", flush=True)


if __name__ == "__main__":
    main()
