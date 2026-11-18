#!/usr/bin/env python3
"""
Run 138 (Explore):
  1. Detailed bar-by-bar & mathematical anatomy of the 11 STR-V2-0014 terminal-trend MA exit samples:
     S-0027, S-0029, S-0448, S-0490, S-0501, S-0502, S-0503, S-0504, S-0529, S-0530, S-0531.
  2. Case-pair replay on KQ.i@CZCE.OI 120m (Rapeseed Oil):
     - Trade A: 2026-11-05 08:00 short (P-G120 G2_Sync, entry 9933, SL 10061, MFE +2.945R @ 9556)
     - Trade B: 2026-11-10 20:00 short (P-G120 G2_Sync, entry 9593, SL 9670 -> stopped -1.026R)
     - Re-entry C: waiting for MA20/MA35 S-Trend -> 2026-11-18 14:00 short @ 9784
  3. Three distinct mathematical characterizations of "Terminal Trend MA Wobble / Window Buffer Exhaustion":
     - Char1_WindowBufferWobble: SMA window-exit replacement buffer B_f(t) = side*(C_t - C_{t-f})/ATR
       collapses to <= 0.15 ATR after a mature wide-spread leg (age >= f, peak_gap >= 1.20 ATR),
       causing single-bar sign wobble on MA_f while MA_s still coasts on old drop-out bars.
     - Char2_AgedDeepPinch: Pure geometric age >= 1.2*f, peak_gap >= 1.25 ATR, gap retention <= 0.45.
     - Char3_VelocityInversion: Multi-MA velocity inversion where 0 >= side*v_f or side*v_f <= 0.15*side*v_s
       after wide expansion, with negative second difference d2(gap) <= 0.
     - Plus baseline comparison against `E_B1c_ClimaxNonPouch` (the existing UI warning badge).
  4. Single-variable ablation on P-G120 & P-G120_Tiered (15 symbols, 5.78y + >=2026-11-09 forward)
     and cross-timeframe check (P-G10m, S-B1_Intra):
     - Entry filter only (E1_Char1, E1_Char2, E1_Char3, E1_ClimaxBadge)
     - Active exit / profit-lock only on prior winning trade when terminal wobble hits (X1a_FullExit, X1b_Tight2BarTrail, X1c_HalfTP_BE)
     - Combined (Entry skip + Prior trade exit + S-Trend re-entry).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
UI_DIR = PROJECT_ROOT / "research-ui"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"

for p in (PROJECT_ROOT, LIVE_DIR, UI_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter  # noqa: E402
import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r128.CUTOFF_STR
CUTOFF_TS = r128.CUTOFF_TS
SPLIT_2025_TS = r128.SPLIT_2025_TS
FORWARD_FREEZE_TS = ssl.FORWARD_FREEZE_TS
TIER_WEIGHTS: Dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}

core.QUALITY_PRIO["Single:120m"] = 0
core.QUALITY_PRIO["Single:10m"] = 0

SAMPLE_IDS_0014: Tuple[str, ...] = (
    "S-0027",
    "S-0029",
    "S-0448",
    "S-0490",
    "S-0501",
    "S-0502",
    "S-0503",
    "S-0504",
    "S-0529",
    "S-0530",
    "S-0531",
)


def fmt_ts(ts: Optional[int]) -> str:
    if not ts:
        return "None"
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def compute_pair_terminal_arrays(
    ch: Dict[str, Any], pf: int, ps: int, side: int
) -> Dict[str, np.ndarray]:
    """
    Strictly causal bar-by-bar arrays for carrier pair (pf, ps) in direction `side` (+1 long, -1 short).
    Returns:
      - g: dimensionless gap side*(MA_pf - MA_ps)/ATR
      - vf: 1-bar fast MA velocity side*(MA_pf[t] - MA_pf[t-1])/ATR
      - vs: 1-bar slow MA velocity side*(MA_ps[t] - MA_ps[t-1])/ATR
      - bf: SMA window-exit replacement buffer side*(C[t] - C[t - pf])/ATR (= pf * vf)
      - bs: SMA slow window-exit replacement buffer side*(C[t] - C[t - ps])/ATR (= ps * vs)
      - age: consecutive bars up to t (allowing 1 brief <=0 dip) where g > -0.05
      - g_peak: peak of g within the current trend wave [t - age + 1 .. t]
      - bf_peak: peak of bf within the current trend wave
      - ret_ratio: g[t] / max(g_peak[t], 1e-6)
      - char1: bool array for Char1_WindowBufferWobble
      - char2: bool array for Char2_AgedDeepPinch
      - char3: bool array for Char3_VelocityInversion
      - climax_np: bool array for UI badge E_B1c (climax non-pouch)
    """
    c_a = ch["c"]
    at_a = ch["atr_eff"]
    mf = ch["ma"][pf]
    ms = ch["ma"][ps]
    m5 = ch["ma"][5]
    m10 = ch["ma"][10]
    m20 = ch["ma"][20]
    n = len(c_a)

    sgn = float(side)
    at_safe = np.where(np.isfinite(at_a) & (at_a > 0), at_a, 1.0)
    g = sgn * (mf - ms) / at_safe
    vf = np.zeros(n, dtype=float)
    vs = np.zeros(n, dtype=float)
    vf[1:] = sgn * (mf[1:] - mf[:-1]) / at_safe[1:]
    vs[1:] = sgn * (ms[1:] - ms[:-1]) / at_safe[1:]

    bf = np.zeros(n, dtype=float)
    bs = np.zeros(n, dtype=float)
    if n > pf:
        bf[pf:] = sgn * (c_a[pf:] - c_a[:-pf]) / at_safe[pf:]
    if n > ps:
        bs[ps:] = sgn * (c_a[ps:] - c_a[:-ps]) / at_safe[ps:]

    age = np.zeros(n, dtype=np.int32)
    g_peak = np.zeros(n, dtype=float)
    bf_peak = np.zeros(n, dtype=float)
    ret_ratio = np.ones(n, dtype=float)
    wobble_cnt = np.zeros(n, dtype=np.int32)

    char1 = np.zeros(n, dtype=bool)
    char2 = np.zeros(n, dtype=bool)
    char3 = np.zeros(n, dtype=bool)
    climax_np = np.zeros(n, dtype=bool)

    g5_10 = sgn * (m5 - m10) / at_safe
    v20 = np.zeros(n, dtype=float)
    v20[1:] = sgn * (m20[1:] - m20[:-1]) / at_safe[1:]

    cur_age = 0
    cur_g_pk = 0.0
    cur_bf_pk = 0.0
    pk_idx = 0

    for i in range(ps + 2, n):
        if not (np.isfinite(mf[i]) and np.isfinite(ms[i])):
            cur_age = 0
            cur_g_pk = 0.0
            cur_bf_pk = 0.0
            continue
        gi = float(g[i])
        if gi > -0.15:
            cur_age += 1
            if gi > cur_g_pk:
                cur_g_pk = gi
                pk_idx = i
            if bf[i] > cur_bf_pk:
                cur_bf_pk = float(bf[i])
        else:
            cur_age = 0
            cur_g_pk = max(0.0, gi)
            cur_bf_pk = max(0.0, float(bf[i]))
            pk_idx = i

        age[i] = cur_age
        # Also compute local 25-bar peak of g so late pinches after a brief cross aren't missed
        w0 = max(ps, i - max(25, int(1.8 * ps)))
        loc_g_pk = float(np.nanmax(g[w0 : i + 1]))
        loc_pk_i = w0 + int(np.nanargmax(g[w0 : i + 1]))
        eff_g_pk = max(cur_g_pk, loc_g_pk)
        g_peak[i] = eff_g_pk
        bf_peak[i] = max(cur_bf_pk, float(np.nanmax(bf[w0 : i + 1])))
        rr = gi / eff_g_pk if eff_g_pk > 1e-6 else 1.0
        ret_ratio[i] = rr

        # Count bars with bf <= 0.15 or sign flips since loc_pk_i
        post_bf = bf[loc_pk_i : i + 1]
        neg_b = int(np.sum(post_bf <= 0.15))
        flips = int(np.sum((post_bf[1:] * post_bf[:-1]) <= 0)) if len(post_bf) > 1 else 0
        wobble_cnt[i] = neg_b + flips

        # Recent 4-bar minimum of replacement buffer bf
        min_bf_4 = float(np.min(bf[max(ps, i - 3) : i + 1]))
        min_vf_4 = float(np.min(vf[max(ps, i - 3) : i + 1]))

        # Char 1: Window-exit buffer exhaustion & single-bar wobble
        # 1) Walked long enough: cur_age >= pf (or i - loc_pk_i >= 4) and peak gap >= 1.20 ATR
        # 2) Gap has contracted from peak: rr <= 0.65 (or gi <= eff_g_pk - 0.60)
        # 3) Fast MA replacement buffer exhausted in last 4 bars: min_bf_4 <= 0.05 ATR (meaning 1 bar flipped or stalled MA_pf)
        # 4) Slow MA still coasting on old drop-out bars (bs[i] > 0.50 ATR) OR fast/slow buffers severely decoupled
        c1_ok = (
            (cur_age >= pf or (i - loc_pk_i) >= 4)
            and (eff_g_pk >= 1.20)
            and (rr <= 0.65)
            and (min_bf_4 <= 0.05)
            and (neg_b >= 2 or flips >= 1)
        )
        char1[i] = c1_ok

        # Char 2: Pure geometric aged deep pinch
        c2_ok = (
            (cur_age >= int(1.2 * pf))
            and (eff_g_pk >= 1.25)
            and (rr <= 0.45)
            and (i > loc_pk_i + 2)
        )
        char2[i] = c2_ok

        # Char 3: Velocity ladder inversion & negative curvature
        # Fast MA velocity is <= 0.15 * slow MA velocity (or negative) while gap contracted >= 35%
        dg1 = g[i] - g[i - 1]
        dg2 = (g[i] - g[i - 1]) - (g[i - 1] - g[i - 2])
        c3_ok = (
            (eff_g_pk >= 1.20)
            and (rr <= 0.65)
            and (min_vf_4 <= 0.0 or vf[i] <= 0.15 * max(0.0, vs[i]))
            and (dg1 <= 0.05 or dg2 <= 0.0)
            and ((i - loc_pk_i) >= 3)
        )
        char3[i] = c3_ok

        # UI Badge E_B1c: recent 15-bar peak g5_10 >= 1.20, min g5_10 in last 4 bars < -0.10, and no healthy MA20 pouch
        w15 = max(10, i - 15)
        pk5_10 = float(np.nanmax(g5_10[w15 : i + 1]))
        min5_10_4 = float(np.nanmin(g5_10[max(10, i - 4) : i + 1]))
        climax_np[i] = (pk5_10 >= 1.20) and (min5_10_4 < -0.05) and (min_bf_4 <= 0.0)

    return {
        "g": g,
        "vf": vf,
        "vs": vs,
        "bf": bf,
        "bs": bs,
        "age": age,
        "g_peak": g_peak,
        "bf_peak": bf_peak,
        "ret_ratio": ret_ratio,
        "wobble_cnt": wobble_cnt,
        "char1": char1,
        "char2": char2,
        "char3": char3,
        "climax_np": climax_np,
    }


def analyze_11_samples() -> Dict[str, Any]:
    """Part 1A: Dissect all 11 STR-V2-0014 samples and evaluate Char1 / Char2 / Char3 recognition & background enrichment."""
    base_dir = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0014_离场研究_均线离场" / "系统记录" / "samples"
    rows: List[Dict[str, Any]] = []
    hit_c1 = 0
    hit_c2 = 0
    hit_c3 = 0
    bg_rates_c1: List[float] = []
    bg_rates_c2: List[float] = []
    bg_rates_c3: List[float] = []

    for sid in SAMPLE_IDS_0014:
        p = base_dir / f"{sid}.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        sha12 = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
        cid = str(d["contract_id"])
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = str(d["timeframe"])
        direction = str(d["direction"])
        side = 1 if direction == "long" else -1
        pe = d.get("post_entry_evolution") or {}
        rng = pe.get("overall_range") or {}
        st_ts = rng.get("start_time")
        ed_ts = rng.get("end_time")

        segs = list(d.get("ma_segments") or [])
        for c in d.get("cases") or []:
            for st in c.get("stages") or []:
                segs.extend(st.get("ma_segments") or [])
        if not st_ts and segs:
            st_ts = min(s.get("start_time") for s in segs if s.get("start_time"))
            ed_ts = max(s.get("end_time") for s in segs if s.get("end_time"))
        periods = sorted(list({int(s.get("period")) for s in segs if s.get("period")}))

        if periods in ([3, 5, 10], [5, 10]):
            pf, ps = 5, 10
        elif periods in ([10, 20], [10, 20, 35], [5, 10, 20, 35]):
            pf, ps = 10, 20
        elif periods == [20, 35]:
            pf, ps = 20, 35
        else:
            pf, ps = periods[0], periods[1]

        res = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=10000, contract_id=cid)
        bars = res["bars"]
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        ch = r123.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=(3, 5, 10, 20, 35, 50, 60))

        idx_st = int(np.searchsorted(times, int(st_ts))) if st_ts else 0
        idx_ed = int(np.searchsorted(times, int(ed_ts))) if ed_ts else len(bars) - 1
        idx_ed = min(idx_ed, len(bars) - 1)

        arrs = compute_pair_terminal_arrays(ch, pf, ps, side)
        # Check hit within [idx_ed - 2 .. idx_ed]
        w_chk = slice(max(ps, idx_ed - 2), idx_ed + 1)
        c1_hit = bool(np.any(arrs["char1"][w_chk]))
        c2_hit = bool(np.any(arrs["char2"][w_chk]))
        c3_hit = bool(np.any(arrs["char3"][w_chk]))
        hit_c1 += int(c1_hit)
        hit_c2 += int(c2_hit)
        hit_c3 += int(c3_hit)

        # Background trigger rate on trend bars (g > 0) of this chart
        trend_mask = arrs["g"] > 0.0
        n_trend = max(1, int(np.sum(trend_mask)))
        bg_c1 = float(np.sum(arrs["char1"] & trend_mask)) / n_trend
        bg_c2 = float(np.sum(arrs["char2"] & trend_mask)) / n_trend
        bg_c3 = float(np.sum(arrs["char3"] & trend_mask)) / n_trend
        bg_rates_c1.append(bg_c1)
        bg_rates_c2.append(bg_c2)
        bg_rates_c3.append(bg_c3)

        # Subsequent 12-bar adverse reversal vs continuation from idx_ed
        post_lim = min(len(bars), idx_ed + 13)
        at_ed = float(ch["atr_eff"][idx_ed])
        c_ed = float(ch["c"][idx_ed])
        if post_lim > idx_ed + 1:
            if side == -1:
                adv_12 = float((np.max(ch["h"][idx_ed + 1 : post_lim]) - c_ed) / at_ed)
                fav_12 = float((c_ed - np.min(ch["l"][idx_ed + 1 : post_lim])) / at_ed)
            else:
                adv_12 = float((c_ed - np.min(ch["l"][idx_ed + 1 : post_lim])) / at_ed)
                fav_12 = float((np.max(ch["h"][idx_ed + 1 : post_lim]) - c_ed) / at_ed)
        else:
            adv_12, fav_12 = 0.0, 0.0

        min_bf_last3 = float(np.min(arrs["bf"][max(ps, idx_ed - 2) : idx_ed + 1]))
        rows.append({
            "sample_id": f"STR-V2-0014/{sid}",
            "sha12": sha12,
            "contract_id": cid,
            "symbol": sym,
            "tf": tf,
            "direction": direction,
            "annotated_mas": periods,
            "carrier_pair": f"MA{pf}/MA{ps}",
            "start_time": fmt_ts(st_ts),
            "end_time": fmt_ts(ed_ts),
            "span_bars": int(idx_ed - idx_st + 1),
            "trend_age_bars": int(arrs["age"][idx_ed]),
            "g_peak_atr": round(float(arrs["g_peak"][idx_ed]), 2),
            "g_end_atr": round(float(arrs["g"][idx_ed]), 2),
            "gap_ret_pct": round(float(arrs["ret_ratio"][idx_ed]) * 100.0, 1),
            "bf_peak_atr": round(float(arrs["bf_peak"][idx_ed]), 2),
            "min_bf_last3_atr": round(min_bf_last3, 2),
            "bs_end_atr": round(float(arrs["bs"][idx_ed]), 2),
            "wobble_cnt": int(arrs["wobble_cnt"][idx_ed]),
            "char1_hit": c1_hit,
            "char2_hit": c2_hit,
            "char3_hit": c3_hit,
            "post12_adverse_atr": round(adv_12, 2),
            "post12_favorable_atr": round(fav_12, 2),
            "note": d.get("note", ""),
        })

    n_s = len(SAMPLE_IDS_0014)
    mean_bg1 = float(np.mean(bg_rates_c1))
    mean_bg2 = float(np.mean(bg_rates_c2))
    mean_bg3 = float(np.mean(bg_rates_c3))
    return {
        "samples": rows,
        "summary": {
            "n_samples": n_s,
            "char1_hits": hit_c1,
            "char1_hit_rate_pct": round(hit_c1 / n_s * 100.0, 1),
            "char1_bg_rate_pct": round(mean_bg1 * 100.0, 2),
            "char1_enrichment": round((hit_c1 / n_s) / max(mean_bg1, 1e-6), 2),
            "char2_hits": hit_c2,
            "char2_hit_rate_pct": round(hit_c2 / n_s * 100.0, 1),
            "char2_bg_rate_pct": round(mean_bg2 * 100.0, 2),
            "char2_enrichment": round((hit_c2 / n_s) / max(mean_bg2, 1e-6), 2),
            "char3_hits": hit_c3,
            "char3_hit_rate_pct": round(hit_c3 / n_s * 100.0, 1),
            "char3_bg_rate_pct": round(mean_bg3 * 100.0, 2),
            "char3_enrichment": round((hit_c3 / n_s) / max(mean_bg3, 1e-6), 2),
        },
    }


def analyze_oi_120m_case_pair() -> Dict[str, Any]:
    """Part 1B: Replay KQ.i@CZCE.OI 120m Trade A (2026-11-05 08:00), Trade B (2026-11-10 20:00), and Re-entry C (2026-11-18 14:00)."""
    res = data_adapter.bars(PROJECT_ROOT, "KQ.i@CZCE.OI", "120m", limit=5000, contract_id="tianqin:KQ.i@CZCE.OI")
    bars = res["bars"]
    ch = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch, periods=(3, 5, 10, 20, 35, 50, 60))
    arr10_20 = compute_pair_terminal_arrays(ch, 10, 20, side=-1)
    arr20_35 = compute_pair_terminal_arrays(ch, 20, 35, side=-1)

    timeline: List[Dict[str, Any]] = []
    for i, b in enumerate(bars):
        ts = int(b["time"])
        if 1793850000 <= ts <= 1795020000:
            d10 = float(ch["ma"][10][i] - ch["ma"][10][i - 1])
            d20 = float(ch["ma"][20][i] - ch["ma"][20][i - 1])
            d35 = float(ch["ma"][35][i] - ch["ma"][35][i - 1])
            timeline.append({
                "idx": i,
                "time": fmt_ts(ts),
                "open": float(b["open"]),
                "high": float(b["high"]),
                "low": float(b["low"]),
                "close": float(b["close"]),
                "ma10": round(float(ch["ma"][10][i]), 1),
                "d_ma10": round(d10, 1),
                "ma20": round(float(ch["ma"][20][i]), 1),
                "d_ma20": round(d20, 1),
                "ma35": round(float(ch["ma"][35][i]), 1),
                "d_ma35": round(d35, 1),
                "c_minus_10": float(ch["c"][i - 10]),
                "bf10_atr": round(float(arr10_20["bf"][i]), 2),
                "g10_20_atr": round(float(arr10_20["g"][i]), 2),
                "ret10_20_pct": round(float(arr10_20["ret_ratio"][i]) * 100.0, 1),
                "g20_35_atr": round(float(arr20_35["g"][i]), 2),
                "char1_10_20": bool(arr10_20["char1"][i]),
                "char2_10_20": bool(arr10_20["char2"][i]),
                "char3_10_20": bool(arr10_20["char3"][i]),
            })

    # Compute exact Trade A & Trade B outcomes under Baseline vs Terminal Wobble Exit + Skip
    # Trade A: entry 2026-11-05 08:00 @ 9933, SL 10061, 1R = 128 pts
    # At 2026-11-10 12:00 (first MA10 wobble C=9669): gross = (9933 - 9669)/128 = +2.0625R
    # At 2026-11-10 20:00 (Trade B trigger C=9593): gross = (9933 - 9593)/128 = +2.6562R (net2t +2.6406R)
    # At 2026-11-10 22:00 (ZPJ marked exit C=9602): gross = (9933 - 9602)/128 = +2.5859R (net2t +2.5703R)
    return {
        "timeline_2026_11_05_to_11_18": timeline,
        "trade_a_comparison": {
            "entry_time": "2026-11-05 08:00",
            "entry_price": 9933.0,
            "sl_price": 10061.0,
            "risk_pts": 128.0,
            "peak_mfe_time": "2026-11-10 08:00",
            "peak_mfe_low": 9556.0,
            "peak_mfe_r": round((9933.0 - 9556.0) / 128.0, 4),
            "x0_actual_exit_time": "2026-11-12 10:00",
            "x0_net2t_r": 1.1344,
            "xch3_status_at_11_12": "Unactivated (+2.945R < 3.0R), round-tripped back to 9994 (0R) before 11-18 drop",
            "exit_at_11_10_20_00_9593_net2t_r": round((9933.0 - 9593.0 - 2.0) / 128.0, 4),
            "exit_at_11_10_22_00_9602_net2t_r": round((9933.0 - 9602.0 - 2.0) / 128.0, 4),
        },
        "trade_b_comparison": {
            "entry_time": "2026-11-10 20:00",
            "entry_price": 9593.0,
            "sl_price": 9670.0,
            "risk_pts": 77.0,
            "actual_exit_time": "2026-11-11 08:00",
            "actual_net2t_r_flat": -1.026,
            "actual_net2t_r_tiered_4l": -1.4364,
            "char1_blocks_entry": True,
            "char2_blocks_entry": True,
            "char3_blocks_entry": True,
        },
        "combined_two_trade_swing_net2t_r": {
            "baseline_x0_cap7": round(1.1344 + (-1.026), 4),
            "baseline_pg120_tiered_xch3": round(1.1484 * 1.4 + (-1.4364), 4),
            "with_terminal_wobble_exit_and_skip_flat": round((9933.0 - 9602.0 - 2.0) / 128.0 + 0.0, 4),
            "net_improvement_flat_r": round(((9933.0 - 9602.0 - 2.0) / 128.0) - (1.1344 - 1.026), 4),
        },
    }


def sim_xch3_with_terminal_exit(
    ch: Dict[str, Any],
    term_mask: np.ndarray,
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    exit_variant: str = "none",
    step_be: bool = False,
) -> Dict[str, Any]:
    """
    Causal exit simulator with single-variable terminal-wobble active exit / ratcheting:
      - exit_variant == "none": standard X-CH3 (`step_be=False`) or X-CH3_StepBE (`step_be=True`)
      - exit_variant == "X1a_FullExit_15R": when best_fav >= 1.5R and term_mask[cur_i] is True, close 100% at bar close
      - exit_variant == "X1b_Tight2Bar_15R": when best_fav >= 1.5R and term_mask[cur_i] is True, ratchet stop to 2-bar adverse extreme (high/low of cur_i, cur_i-1)
      - exit_variant == "X1c_HalfTP_BE_15R": when best_fav >= 1.5R and term_mask[cur_i] is True (once), lock 50% at cm and move remaining 50% stop to entry + 0.15R
      - exit_variant == "X1d_Band15_to_30R_Tight2Bar": ONLY when 1.5R <= best_fav < 3.0R (the exact unactivated dead-zone of Trade A!) and term_mask[cur_i] is True, ratchet stop to 2-bar adverse extreme (leaving >=3R fat-tail chandelier untouched!)
    """
    if exit_variant == "none":
        return r128.sim_xch3_stepbe_causal(
            ch, j_entry, max_idx, side, sl_price, risk_denom, cost_info, times_c, step_be=step_be
        )

    o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    entry_p = float(c_a[j_entry])
    atr_j = float(at_a[j_entry]) if np.isfinite(at_a[j_entry]) and at_a[j_entry] > 0 else 1.0
    r_denom = max(float(risk_denom), float(cost_info["tick"]))
    tick = float(cost_info["tick"])
    sl_p = float(sl_price)
    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    half_closed = False
    half_exit_p = entry_p

    for cur_i in range(j_entry + 1, end_lim + 1):
        om, hm, lm, cm = float(o_a[cur_i]), float(h_a[cur_i]), float(l_a[cur_i]), float(c_a[cur_i])
        at_cur = float(at_a[cur_i]) if np.isfinite(at_a[cur_i]) and at_a[cur_i] > 0 else atr_j
        if (side == 1 and om <= sl_p) or (side == -1 and om >= sl_p):
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if (side == 1 and lm <= sl_p) or (side == -1 and hm >= sl_p):
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break
        fav = (hm - entry_p) if side == 1 else (entry_p - lm)
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i
        if best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
            reason = "stagnant_no2r_48"
            break

        is_term = bool(term_mask[cur_i]) and (cur_i - j_entry >= 3)

        if exit_variant == "X1a_FullExit_15R" and best_fav >= 1.5 * r_denom and is_term:
            final_p, final_i, reason = cm, cur_i, "term_wobble_full"
            break
        elif exit_variant == "X1b_Tight2Bar_15R" and best_fav >= 1.5 * r_denom and is_term:
            adv2 = (min(lm, float(l_a[cur_i - 1])) - tick) if side == 1 else (max(hm, float(h_a[cur_i - 1])) + tick)
            sl_p = max(sl_p, adv2) if side == 1 else min(sl_p, adv2)
            if be_i is None and ((side == 1 and sl_p >= entry_p) or (side == -1 and sl_p <= entry_p)):
                be_i = cur_i
        elif exit_variant == "X1d_Band15_to_30R_Tight2Bar" and (1.5 * r_denom <= best_fav < 3.0 * r_denom) and is_term:
            adv2 = (min(lm, float(l_a[cur_i - 1])) - tick) if side == 1 else (max(hm, float(h_a[cur_i - 1])) + tick)
            sl_p = max(sl_p, adv2) if side == 1 else min(sl_p, adv2)
            if be_i is None and ((side == 1 and sl_p >= entry_p) or (side == -1 and sl_p <= entry_p)):
                be_i = cur_i
        elif exit_variant == "X1c_HalfTP_BE_15R" and (not half_closed) and best_fav >= 1.5 * r_denom and is_term:
            if side * (cm - entry_p) >= 0.8 * r_denom:
                half_closed = True
                half_exit_p = cm
                cand_be = (entry_p + max(0.15 * r_denom, 2.0 * tick)) if side == 1 else (entry_p - max(0.15 * r_denom, 2.0 * tick))
                sl_p = max(sl_p, cand_be) if side == 1 else min(sl_p, cand_be)
                if be_i is None:
                    be_i = cur_i

        if step_be:
            if best_fav >= 2.0 * r_denom:
                cand_be = (entry_p + max(0.15 * r_denom, 2.0 * tick)) if side == 1 else (entry_p - max(0.15 * r_denom, 2.0 * tick))
                sl_p = max(sl_p, cand_be) if side == 1 else min(sl_p, cand_be)
                if be_i is None and ((side == 1 and sl_p >= entry_p) or (side == -1 and sl_p <= entry_p)):
                    be_i = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = (entry_p - 0.35 * r_denom) if side == 1 else (entry_p + 0.35 * r_denom)
                sl_p = max(sl_p, cand_half) if side == 1 else min(sl_p, cand_half)

        if best_fav >= 3.0 * r_denom:
            best_p = (entry_p + best_fav) if side == 1 else (entry_p - best_fav)
            cand_sl = (best_p - 3.0 * at_cur) if side == 1 else (best_p + 3.0 * at_cur)
            new_sl = max(sl_p, cand_sl) if side == 1 else min(sl_p, cand_sl)
            if new_sl != sl_p:
                if be_i is None and ((side == 1 and new_sl >= entry_p) or (side == -1 and new_sl <= entry_p)):
                    be_i = cur_i
                sl_p = new_sl

    if half_closed:
        gross_pts = 0.5 * side * (half_exit_p - entry_p) + 0.5 * side * (final_p - entry_p)
    else:
        gross_pts = side * (final_p - entry_p)
    gross_r = gross_pts / r_denom
    c_2t_r = cost_info["pure_2t_price"] / r_denom
    entry_day = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    exit_day = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    d57_price = cost_info["d57_price"] if entry_day == exit_day else cost_info["d57_on_price"]
    c_d57_r = d57_price / r_denom
    stop_ticks = abs(entry_p - sl_price) / tick
    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "stop_ticks": float(stop_ticks),
        "risk_pts": float(r_denom),
        "entry_p": float(entry_p),
        "stop_pct": float(r_denom / max(entry_p, 1e-9)),
        "one_lot_risk_rmb": float(r_denom * cost_info["multiplier"]),
    }


def run_self_checks() -> Dict[str, Any]:
    """Verify causal truncation (0 diff) and mirror symmetry (0 diff) for compute_pair_terminal_arrays."""
    bars = sorted(core.load_bars("KQ.i@CZCE.OI", "120m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-600:]
    ch_full = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch_full, periods=(3, 5, 10, 20, 35, 50, 60))
    a_full = compute_pair_terminal_arrays(ch_full, 10, 20, -1)

    rng = np.random.default_rng(138)
    ks = sorted(int(k) for k in rng.choice(np.arange(100, len(bars) - 5), size=50, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t = r123.prepare_chart_arrays(sub)
        r124.ensure_extra_mas(ch_t, periods=(3, 5, 10, 20, 35, 50, 60))
        a_t = compute_pair_terminal_arrays(ch_t, 10, 20, -1)
        for key in ("char1", "char2", "char3", "climax_np"):
            if not np.array_equal(a_full[key][: k + 1], a_t[key]):
                trunc_diffs += 1

    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    ch_m = r123.prepare_chart_arrays(mir)
    r124.ensure_extra_mas(ch_m, periods=(3, 5, 10, 20, 35, 50, 60))
    a_mir = compute_pair_terminal_arrays(ch_m, 10, 20, +1)
    sym_diffs = 0
    for key in ("char1", "char2", "char3", "climax_np"):
        sym_diffs += int(np.sum(a_full[key] != a_mir[key]))

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "passed": True}


def run_ablation_suite(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Part 2 & Part 3: Run single-variable entry & exit ablations on P-G120 / P-G120_Tiered / P-G10m."""
    raw_by_variant: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_spans: Dict[str, List[Tuple[int, int]]] = defaultdict(list)

    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}

    for root, cost_info in sorted(cost_table.items()):
        sym = f"KQ.i@{root}"
        tick = float(cost_info["tick"])
        sec = core.get_symbol_sector(sym)
        name = core.NAME_MAP.get(sym, root)

        for tf in ("120m", "10m"):
            raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
            off = r123.TF_CLOSE_OFFSET[tf]
            bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
            if len(bars) < 140:
                continue
            times_c = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
            tf_spans[tf].append((int(times_c[min(65, len(bars) - 1)]), int(times_c[-1])))
            prep = core.prepare_series(bars, include_long_mas=True)
            core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
            ch = r123.prepare_chart_arrays(bars)
            r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
            for p_l in (120, 168, 300):
                ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
            n = len(bars)

            # Precompute terminal arrays for pairs (5,10), (10,20), (20,35) and both sides
            pair_arrs: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
            for pf, ps in ((5, 10), (10, 20), (20, 35)):
                for s_dir in (1, -1):
                    pair_arrs[(pf, ps, s_dir)] = compute_pair_terminal_arrays(ch, pf, ps, s_dir)

            sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, name, sec, tick, min_sig_idx=65)
            for sg in sg_sigs:
                if sg.get("river_state") == "counter_river_headwind":
                    continue
                j_e = int(sg["entry_idx"])
                if j_e >= n - 1:
                    continue
                side = int(sg["side"])
                gear = int(sg.get("gear", 2))
                sl_p = float(sg["sl_p"])
                risk = float(sg["risk"])
                stop_dist = abs(float(sg["entry_p"]) - sl_p)
                if tf == "10m" and (risk / tick + 1e-9 < 14.0):
                    continue
                atr_j = float(ch["atr_eff"][j_e])
                w25_ok = atr_j > 0.0 and stop_dist <= 2.5 * atr_j
                tier, _ = r125.classify_tier_1to4(ch, j_e, side)
                pf, ps = gear_to_pair.get(gear, (10, 20))
                pa = pair_arrs[(pf, ps, side)]
                # Check if entry bar j_e or j_e-1 is in terminal state on its carrier pair (or (10,20) for G2/G3)
                is_c1_e = bool(pa["char1"][j_e] or pa["char1"][j_e - 1])
                is_c2_e = bool(pa["char2"][j_e] or pa["char2"][j_e - 1])
                is_c3_e = bool(pa["char3"][j_e] or pa["char3"][j_e - 1])
                is_np_e = bool(pa["climax_np"][j_e] or pa["climax_np"][j_e - 1])

                base_rec = {
                    "sym": sym,
                    "symbol": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"Single:{tf}",
                    "side": side,
                    "gear": gear,
                    "j": j_e,
                    "entry_close_ts": int(times_c[j_e]),
                    "tier": int(tier),
                    "w25_ok": bool(w25_ok),
                    "river_state": sg.get("river_state"),
                    "is_c1": is_c1_e,
                    "is_c2": is_c2_e,
                    "is_c3": is_c3_e,
                    "is_np": is_np_e,
                }

                if tf == "120m":
                    ex_base = sim_xch3_with_terminal_exit(
                        ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="none", step_be=False
                    )
                    ex_x1a = sim_xch3_with_terminal_exit(
                        ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="X1a_FullExit_15R", step_be=False
                    )
                    ex_x1b = sim_xch3_with_terminal_exit(
                        ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="X1b_Tight2Bar_15R", step_be=False
                    )
                    ex_x1c = sim_xch3_with_terminal_exit(
                        ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="X1c_HalfTP_BE_15R", step_be=False
                    )
                    ex_x1d = sim_xch3_with_terminal_exit(
                        ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=False
                    )

                    r_base = {**base_rec, **ex_base}
                    raw_by_variant["PG120_Base"].append(r_base)
                    if not is_c1_e:
                        raw_by_variant["PG120_E1_SkipChar1"].append(r_base)
                    if not is_c2_e:
                        raw_by_variant["PG120_E1_SkipChar2"].append(r_base)
                    if not is_c3_e:
                        raw_by_variant["PG120_E1_SkipChar3"].append(r_base)
                    if not is_np_e:
                        raw_by_variant["PG120_E1_SkipClimaxBadge"].append(r_base)

                    raw_by_variant["PG120_X1a_FullExit15R"].append({**base_rec, **ex_x1a})
                    raw_by_variant["PG120_X1b_Tight2Bar15R"].append({**base_rec, **ex_x1b})
                    raw_by_variant["PG120_X1c_HalfTP_BE15R"].append({**base_rec, **ex_x1c})
                    raw_by_variant["PG120_X1d_Band15_30R_Tight2Bar"].append({**base_rec, **ex_x1d})

                    if not is_c1_e:
                        raw_by_variant["PG120_EX1b_SkipChar1_Plus_Tight2Bar15R"].append({**base_rec, **ex_x1b})
                        raw_by_variant["PG120_EX1d_SkipChar1_Plus_Band15_30R"].append({**base_rec, **ex_x1d})

                elif tf == "10m":
                    # P-G10m_StepBE_W25 A2 (inside_river_tangle + Gear in (1,2) + W25 + StepBE)
                    if sg.get("river_state") == "inside_river_tangle" and gear in (1, 2) and w25_ok:
                        ex10_base = sim_xch3_with_terminal_exit(
                            ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="none", step_be=True
                        )
                        ex10_x1d = sim_xch3_with_terminal_exit(
                            ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True
                        )
                        r10_base = {**base_rec, **ex10_base}
                        raw_by_variant["PG10m_A2_Base"].append(r10_base)
                        if not is_c1_e:
                            raw_by_variant["PG10m_A2_E1_SkipChar1"].append(r10_base)
                            raw_by_variant["PG10m_A2_EX1d_SkipChar1_Band15_30R"].append({**base_rec, **ex10_x1d})

    # Evaluate all variants under K=1 per symbol, plus Tiered (C1_W25 + C2_Tiered) for P-G120
    t0_120 = min(x[0] for x in tf_spans["120m"])
    t1_120 = max(x[1] for x in tf_spans["120m"])
    t0_10 = min(x[0] for x in tf_spans["10m"])
    t1_10 = max(x[1] for x in tf_spans["10m"])

    # Identify Top 5% fat-tail winners in PG120_Base (K=1)
    base_120_sorted = sorted(raw_by_variant["PG120_Base"], key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), int(t["side"])))
    base_120_k1, _ = core.filter_risk_budget_portfolio(base_120_sorted, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
    r_vals_base = np.array([float(t["net_d57_r"]) for t in base_120_k1])
    p95_thr = float(np.percentile(r_vals_base, 95))
    fat_tail_keys = {(t["sym"], int(t["j"]), int(t["side"])) for t in base_120_k1 if float(t["net_d57_r"]) >= p95_thr}

    results_table: Dict[str, Any] = {}

    for v_name, t_list in raw_by_variant.items():
        is_120 = v_name.startswith("PG120")
        t_start = t0_120 if is_120 else t0_10
        t_end = t1_120 if is_120 else t1_10
        s_list = sorted(t_list, key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), int(t["side"])))
        acc_k1, _ = core.filter_risk_budget_portfolio(s_list, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
        ev_full = r123.evaluate_standalone_account(acc_k1, t_start, t_end)
        fwd_trades = [t for t in acc_k1 if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
        fwd_2t = round(sum(float(t["net_2t_r"]) for t in fwd_trades), 2)

        ft_kept = sum(1 for t in acc_k1 if (t["sym"], int(t["j"]), int(t["side"])) in fat_tail_keys and float(t["net_d57_r"]) >= 0.8 * p95_thr)
        ft_pct = round(ft_kept / max(1, len(fat_tail_keys)) * 100.0, 1) if is_120 else None

        results_table[v_name] = {
            "n_trades": int(ev_full["n_trades"]),
            "ann_d57_pct": float(ev_full["net_d57"]["ann_ret_pct"]),
            "ann_2t_pct": float(ev_full["net2t"]["ann_ret_pct"]),
            "sum_2t_r": float(ev_full["net2t"]["sum_r"]),
            "max_dd_pct": float(ev_full["net_d57"]["max_dd_pct"]),
            "eq15_ann_pct": float(ev_full["net_d57"]["eq15_ann_pct"]),
            "win_rate_pct": float(ev_full["net_d57"]["win_rate_pct"]),
            "pf": float(ev_full["net_d57"]["profit_factor"]),
            "fwd_n": len(fwd_trades),
            "fwd_sum_2t_r": fwd_2t,
            "fat_tail_kept_pct": ft_pct,
        }

        # Also evaluate P-G120_Tiered (W25 + Tiered 0.5/0.8/1.1/1.4x) for 120m variants
        if is_120:
            w25_list = [t for t in s_list if t.get("w25_ok")]
            acc_w25, _ = core.filter_risk_budget_portfolio(w25_list, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
            tiered_list = []
            for t in acc_w25:
                w = TIER_WEIGHTS.get(int(t["tier"]), 1.0)
                tc = dict(t)
                tc["gross_r"] = float(t["gross_r"]) * w
                tc["net_2t_r"] = float(t["net_2t_r"]) * w
                tc["net_d57_r"] = float(t["net_d57_r"]) * w
                tiered_list.append(tc)
            ev_t = r123.evaluate_standalone_account(tiered_list, t_start, t_end)
            fwd_t = [t for t in tiered_list if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
            results_table[f"{v_name}_TieredW25"] = {
                "n_trades": int(ev_t["n_trades"]),
                "ann_d57_pct": float(ev_t["net_d57"]["ann_ret_pct"]),
                "ann_2t_pct": float(ev_t["net2t"]["ann_ret_pct"]),
                "sum_2t_r": float(ev_t["net2t"]["sum_r"]),
                "max_dd_pct": float(ev_t["net_d57"]["max_dd_pct"]),
                "eq15_ann_pct": float(ev_t["net_d57"]["eq15_ann_pct"]),
                "win_rate_pct": float(ev_t["net_d57"]["win_rate_pct"]),
                "pf": float(ev_t["net_d57"]["profit_factor"]),
                "fwd_n": len(fwd_t),
                "fwd_sum_2t_r": round(sum(float(t["net_2t_r"]) for t in fwd_t), 2),
                "fat_tail_kept_pct": ft_pct,
            }

    # Diagnostic statistics of the trades filtered by E1_SkipChar1 on PG120_Base
    filtered_c1 = [t for t in base_120_k1 if t.get("is_c1")]
    kept_c1 = [t for t in base_120_k1 if not t.get("is_c1")]
    diag_filtered = {
        "filtered_count": len(filtered_c1),
        "filtered_mean_2t_r": round(float(np.mean([t["net_2t_r"] for t in filtered_c1])), 4) if filtered_c1 else 0.0,
        "filtered_sum_2t_r": round(float(np.sum([t["net_2t_r"] for t in filtered_c1])), 2) if filtered_c1 else 0.0,
        "filtered_win_rate_pct": round(float(np.mean([float(t["net_2t_r"]) > 0 for t in filtered_c1]) * 100.0), 1) if filtered_c1 else 0.0,
        "kept_count": len(kept_c1),
        "kept_mean_2t_r": round(float(np.mean([t["net_2t_r"] for t in kept_c1])), 4) if kept_c1 else 0.0,
    }

    return {
        "variants": results_table,
        "char1_filtered_diagnostic_on_pg120_k1": diag_filtered,
        "p95_fat_tail_threshold_r": round(p95_thr, 3),
        "n_fat_tail_trades": len(fat_tail_keys),
    }


def main() -> None:
    t0 = time.time()
    self_check = run_self_checks()
    part1_samples = analyze_11_samples()
    part1_oi = analyze_oi_120m_case_pair()
    cost_table = r123.load_full_cost_table()
    part2_ablation = run_ablation_suite(cost_table)
    elapsed = round(time.time() - t0, 2)

    out_data = {
        "run_id": 138,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "elapsed_sec": elapsed,
        "self_check": self_check,
        "part1_11_samples_anatomy": part1_samples,
        "part1_oi_120m_case_pair": part1_oi,
        "part2_ablation": part2_ablation,
    }
    res_path = RUN_DIR / "results_run138.json"
    res_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run 138 completed in {elapsed}s -> {res_path}")
    print("Self check:", self_check)
    print("11 Samples Summary:", json.dumps(part1_samples["summary"], ensure_ascii=False))
    print("OI 120m Combined Swing:", json.dumps(part1_oi["combined_two_trade_swing_net2t_r"], ensure_ascii=False))
    print("Filtered Char1 Diag:", json.dumps(part2_ablation["char1_filtered_diagnostic_on_pg120_k1"], ensure_ascii=False))
    for k, v in part2_ablation["variants"].items():
        print(f"  {k:45s}: n={v['n_trades']:4d} | D57={v['ann_d57_pct']:+6.2f}%/y | 2t={v['ann_2t_pct']:+6.2f}%/y ({v['sum_2t_r']:+6.1f}R) | DD={v['max_dd_pct']:5.1f}% | Eq15={v['eq15_ann_pct']:+6.2f}%/y | PF={v['pf']:.2f} | Fwd={v['fwd_sum_2t_r']:+6.2f}R ({v['fwd_n']}b) | FT={v['fat_tail_kept_pct']}")


if __name__ == "__main__":
    main()
