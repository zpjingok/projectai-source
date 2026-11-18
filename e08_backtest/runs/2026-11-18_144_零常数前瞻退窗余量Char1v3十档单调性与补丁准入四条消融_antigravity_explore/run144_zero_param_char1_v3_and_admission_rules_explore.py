#!/usr/bin/env python3
"""
Run 144 (Explore · H-31 Phase 5 · Zero-Parameter Forward Headroom Char1_v3 & Run 142 Admission Rules):
  D1: Causal truncation (30 pts, 0 diff) & long/short mirror symmetry (0 diff).
  D2: Ten-decile monotonicity test of S_f^(1)(t) = side*(C_t - C_{t-f+1})/ATR_t across ALL trend bars
      on 10m (5/10, 10/20) and 120m (10/20) across all 15 symbols.
  D3: Fair enrichment baseline (Run 142 protocol: annot pair + live union 3-bar window + Poisson-binomial p)
      on STR-V2-0014 11 samples + SHFE.br 10m 2026-11-03 10:50 case check.
  D4: Account-level comparison vs previous version (Char1_v1) + +-20% parameter sensitivity test:
      - P-G10m_StepBE_W25 on 10m (Design + SkipOnly/R2) AND 15m+30m Pre2025 (Unseen Admission Rule #2)
      - P-G120 X1d_Band15_to_30R across Pre2025 / Design / Full.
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
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN138_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"
RUN139_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore"
RUN141_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore"
RUN142_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_142_样本到几何公式复审与公平富集基线诊断_antigravity"

for p in (
    PROJECT_ROOT, LIVE_DIR, RESEARCH_UI_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR,
    RUN131_DIR, RUN138_DIR, RUN139_DIR, RUN141_DIR, RUN142_DIR,
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter  # noqa: E402
import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138  # noqa: E402
import run139_terminal_wobble_slow_s_reentry_explore as r139  # noqa: E402
import run141_char1_v2_queue_pinch_patch_explore as r141  # noqa: E402
import run142_fair_enrichment_diagnostic as r142  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS

for _tf_nm, _idx in (("10m", 0), ("15m", 1), ("30m", 2), ("120m", 0)):
    core.QUALITY_PRIO[f"Single:{_tf_nm}"] = _idx

NEXT_SLOW_PAIR: Dict[Tuple[int, int], Tuple[int, int]] = {
    (5, 10): (10, 20),
    (10, 20): (20, 35),
    (20, 35): (35, 60),
}
TIER_WEIGHTS: Dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}


def compute_char1_suite(
    ch: Dict[str, Any],
    pf: int,
    ps: int,
    side: int,
    base_pair: Optional[Dict[str, np.ndarray]] = None,
    next_pair_arr: Optional[Dict[str, np.ndarray]] = None,
) -> Dict[str, np.ndarray]:
    """
    Compute strictly causal bar-by-bar arrays for:
      - `s_f1`, `s_s1`: zero-param lookahead 1-bar flat-close headroom S_f^(1)(t) = side*(C_t - C_{t-f+1})/ATR_t
      - `v3a_wave_med`: zero-param [S_f1<=0 & S_s1>0 & g_t<g_{t-1} & g_t<wave_mean & age>=pf & g_pk > median(completed_past_peaks)]
      - `v3b_cross_scale`: zero-param [S_f1<=0 & S_s1>0 & g_t<g_{t-1} & age>=pf & g_pk > g_next(t)]
      - `v1_100` (`char1_v1`), `v1_strict20`, `v1_loose20` (+-20% perturbation around v1 thresholds)
      - `patchA_100`, `patchA_strict20`, `patchA_loose20` (+-20% perturbation around PatchA)
    """
    base = base_pair if base_pair is not None else r138.compute_pair_terminal_arrays(ch, pf, ps, side)
    if next_pair_arr is None:
        nsf, nss = NEXT_SLOW_PAIR[(pf, ps)]
        next_pair_arr = r138.compute_pair_terminal_arrays(ch, nsf, nss, side)

    c_a = ch["c"]
    at_a = ch["atr_eff"]
    mf = ch["ma"][pf]
    ms = ch["ma"][ps]
    n = len(c_a)
    sgn = float(side)
    at_safe = np.where(np.isfinite(at_a) & (at_a > 0), at_a, 1.0)

    s_f1 = np.zeros(n, dtype=float)
    s_s1 = np.zeros(n, dtype=float)
    if n >= pf:
        s_f1[pf - 1 :] = sgn * (c_a[pf - 1 :] - c_a[: n - pf + 1]) / at_safe[pf - 1 :]
    if n >= ps:
        s_s1[ps - 1 :] = sgn * (c_a[ps - 1 :] - c_a[: n - ps + 1]) / at_safe[ps - 1 :]

    q_pre = np.full(n, 99.0, dtype=float)
    for i in range(pf + 2, n):
        drops = c_a[i - pf : i - pf + 3]
        if len(drops) > 0:
            q_pre[i] = float(np.min(sgn * (float(c_a[i - 1]) - drops) / float(at_safe[i])))

    g = base["g"]
    g_next = next_pair_arr["g"]
    bf = base["bf"]
    vf = base["vf"]
    vs = base["vs"]
    age_base = base["age"]
    g_pk_base = base["g_peak"]
    rr_base = base["ret_ratio"]

    # Causal completed-wave tracker (strictly completed past waves where g > 0)
    v3a = np.zeros(n, dtype=bool)
    v3b = np.zeros(n, dtype=bool)
    v1_strict = np.zeros(n, dtype=bool)
    v1_loose = np.zeros(n, dtype=bool)
    pa_100 = np.zeros(n, dtype=bool)
    pa_strict = np.zeros(n, dtype=bool)
    pa_loose = np.zeros(n, dtype=bool)

    completed_peaks: List[float] = []
    w_age = 0
    w_sum = 0.0
    w_pk = 0.0
    med_hist = 0.0

    loc_win = max(25, int(1.8 * ps))

    for i in range(ps + 2, n):
        if not (np.isfinite(mf[i]) and np.isfinite(ms[i])):
            if w_age > 0:
                completed_peaks.append(w_pk)
                med_hist = float(np.median(completed_peaks))
            w_age = 0
            w_sum = 0.0
            w_pk = 0.0
            continue

        gi = float(g[i])
        gprev = float(g[i - 1])
        if gi > 0.0:
            w_age += 1
            w_sum += gi
            if gi > w_pk:
                w_pk = gi
        else:
            if w_age > 0:
                completed_peaks.append(w_pk)
                med_hist = float(np.median(completed_peaks))
            w_age = 0
            w_sum = 0.0
            w_pk = 0.0

        gn_i = float(g_next[i]) if np.isfinite(g_next[i]) else 0.0
        # Fallback if < 3 completed past waves: self-comparison against next slower pair
        ref_thr = med_hist if len(completed_peaks) >= 3 else gn_i
        headroom_cond = (s_f1[i] <= 0.0) and (s_s1[i] > 0.0) and (gi < gprev) and (w_age >= pf)

        if headroom_cond and w_age > 0:
            w_mean = w_sum / w_age
            if gi < w_mean and w_pk > ref_thr:
                v3a[i] = True
            if w_pk > gn_i:
                v3b[i] = True

        # Sensitivity +-20% on v1 and PatchA
        w0 = max(ps, i - loc_win)
        loc_pk_rel = int(np.nanargmax(g[w0 : i + 1]))
        loc_pk_i = w0 + loc_pk_rel
        bars_since_pk = i - loc_pk_i
        eff_pk = float(g_pk_base[i])
        rri = float(rr_base[i])
        age_i = int(age_base[i])
        min_bf_4 = float(np.min(bf[max(ps, i - 3) : i + 1]))
        post_bf = bf[loc_pk_i : i + 1]
        flips = int(np.sum((post_bf[1:] * post_bf[:-1]) <= 0)) if len(post_bf) > 1 else 0
        neg_b_100 = int(np.sum(post_bf <= 0.15))
        neg_b_str = int(np.sum(post_bf <= 0.12))
        neg_b_loo = int(np.sum(post_bf <= 0.18))

        v1_s = (
            (age_i >= pf or bars_since_pk >= 4)
            and (eff_pk >= 1.44)
            and (rri <= 0.52)
            and (min_bf_4 <= 0.04)
            and (neg_b_str >= 2 or flips >= 1)
        )
        v1_l = (
            (age_i >= pf or bars_since_pk >= 4)
            and (eff_pk >= 0.96)
            and (rri <= 0.78)
            and (min_bf_4 <= 0.06)
            and (neg_b_loo >= 2 or flips >= 1)
        )
        v1_strict[i] = v1_s
        v1_loose[i] = v1_l

        pk_thr = 0.85 if pf == 5 else 1.20
        qp = float(q_pre[i])
        vfi = float(vf[i])
        vsi = float(vs[i])
        v1_base = bool(base["char1"][i])

        qp_100 = (age_i >= pf) and (eff_pk >= pk_thr) and (rri <= 0.55) and (qp <= 0.15) and (vsi > 0.0) and (vfi <= 0.45 * vsi)
        qp_str = (age_i >= pf) and (eff_pk >= pk_thr * 1.2) and (rri <= 0.44) and (qp <= 0.12) and (vsi > 0.0) and (vfi <= 0.36 * vsi)
        qp_loo = (age_i >= pf) and (eff_pk >= pk_thr * 0.8) and (rri <= 0.66) and (qp <= 0.18) and (vsi > 0.0) and (vfi <= 0.54 * vsi)
        pa_100[i] = v1_base or qp_100
        pa_strict[i] = v1_s or qp_str
        pa_loose[i] = v1_l or qp_loo

    return {
        "g": g,
        "bf": bf,
        "vf": vf,
        "vs": vs,
        "s_f1": s_f1,
        "s_s1": s_s1,
        "v1_100": base["char1"],
        "v1_strict20": v1_strict,
        "v1_loose20": v1_loose,
        "patchA_100": pa_100,
        "patchA_strict20": pa_strict,
        "patchA_loose20": pa_loose,
        "v3a_wave_med": v3a,
        "v3b_cross_scale": v3b,
    }


def _build_full_pair_suite(ch: Dict[str, Any]) -> Dict[Tuple[int, int, int], Dict[str, np.ndarray]]:
    base_map: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
    for pf, ps in ((5, 10), (10, 20), (20, 35), (35, 60)):
        for sd in (1, -1):
            base_map[(pf, ps, sd)] = r138.compute_pair_terminal_arrays(ch, pf, ps, sd)
    suite: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
    for pf, ps in ((5, 10), (10, 20), (20, 35)):
        nsf, nss = NEXT_SLOW_PAIR[(pf, ps)]
        for sd in (1, -1):
            suite[(pf, ps, sd)] = compute_char1_suite(
                ch, pf, ps, sd, base_pair=base_map[(pf, ps, sd)], next_pair_arr=base_map[(nsf, nss, sd)]
            )
    return suite


def run_d1_self_checks() -> Dict[str, Any]:
    """D1: 30-pt causal truncation (0 diff) + mirror symmetry (0 diff)."""
    sym = "KQ.i@SHFE.br"
    bars = sorted(core.load_bars(sym, "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-900:]
    ch_full = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch_full, periods=(3, 5, 10, 20, 35, 50, 60))
    s_full = compute_char1_suite(ch_full, 5, 10, -1)

    keys = ("s_f1", "v1_100", "v1_strict20", "v1_loose20", "patchA_100", "patchA_strict20", "patchA_loose20", "v3a_wave_med", "v3b_cross_scale")
    rng = np.random.default_rng(144)
    ks = sorted(int(k) for k in rng.choice(np.arange(150, len(bars) - 5), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t = r123.prepare_chart_arrays(sub)
        r124.ensure_extra_mas(ch_t, periods=(3, 5, 10, 20, 35, 50, 60))
        s_t = compute_char1_suite(ch_t, 5, 10, -1)
        for key in keys:
            if not np.allclose(s_full[key][: k + 1], s_t[key], atol=1e-12, rtol=0.0):
                trunc_diffs += 1

    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])} for b in bars]
    ch_m = r123.prepare_chart_arrays(mir)
    r124.ensure_extra_mas(ch_m, periods=(3, 5, 10, 20, 35, 50, 60))
    s_m = compute_char1_suite(ch_m, 5, 10, +1)
    sym_diffs = sum(1 for key in keys if not np.allclose(s_full[key], s_m[key], atol=1e-12, rtol=0.0))

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")

    # Check SHFE.br 10m 2026-11-03 10:50
    br_all = sorted(data_adapter.bars(PROJECT_ROOT, sym, "10m", limit=5000, contract_id=f"tianqin:{sym}")["bars"], key=lambda b: int(b["time"]))
    ch_br = r123.prepare_chart_arrays(br_all)
    r124.ensure_extra_mas(ch_br, periods=(3, 5, 10, 20, 35, 50, 60))
    su5 = compute_char1_suite(ch_br, 5, 10, -1)
    su10 = compute_char1_suite(ch_br, 10, 20, -1)
    br_idx = next(i for i, b in enumerate(br_all) if dt.datetime.fromtimestamp(int(b["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M") == "2026-11-03 10:50")
    br_case = {
        "idx": br_idx,
        "s_5_1": round(float(su5["s_f1"][br_idx]), 3),
        "s_10_1": round(float(su5["s_s1"][br_idx]), 3),
        "v1": bool(su5["v1_100"][br_idx] or su10["v1_100"][br_idx]),
        "patchA": bool(su5["patchA_100"][br_idx] or su10["patchA_100"][br_idx]),
        "v3a_wave_med": bool(su5["v3a_wave_med"][br_idx] or su10["v3a_wave_med"][br_idx]),
        "v3b_cross_scale": bool(su5["v3b_cross_scale"][br_idx] or su10["v3b_cross_scale"][br_idx]),
    }
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "shfe_br_case": br_case}


def run_d3_fair_enrichment() -> Dict[str, Any]:
    """D3: STR-V2-0014 11-sample fair enrichment (Run 142 protocol) for v1, PatchA, v3a, v3b."""
    base_dir = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0014_离场研究_均线离场" / "系统记录" / "samples"
    methods = ("v1_100", "patchA_100", "v3a_wave_med", "v3b_cross_scale")
    rows: List[Dict[str, Any]] = []
    for sid in r138.SAMPLE_IDS_0014:
        d = json.loads((base_dir / f"{sid}.json").read_text(encoding="utf-8"))
        cid = str(d["contract_id"])
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = str(d["timeframe"])
        side = 1 if str(d["direction"]) == "long" else -1
        pe = d.get("post_entry_evolution") or {}
        ed_ts = (pe.get("overall_range") or {}).get("end_time")
        segs = list(d.get("ma_segments") or [])
        for c in d.get("cases") or []:
            for st in c.get("stages") or []:
                segs.extend(st.get("ma_segments") or [])
        if not ed_ts and segs:
            ed_ts = max(s.get("end_time") for s in segs if s.get("end_time"))
        periods = sorted({int(s.get("period")) for s in segs if s.get("period")})
        pf, ps = r142.pick_pair(periods)

        bs = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=10000, contract_id=cid)["bars"]
        ts_a = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        ch = r123.prepare_chart_arrays(bs)
        r124.ensure_extra_mas(ch, periods=(3, 5, 10, 20, 35, 50, 60))
        idx_ed = min(int(np.searchsorted(ts_a, int(ed_ts))), len(bs) - 1)

        su_annot = compute_char1_suite(ch, pf, ps, side)
        su_510 = compute_char1_suite(ch, 5, 10, side)
        su_1020 = compute_char1_suite(ch, 10, 20, side)
        tr_annot = su_annot["g"] > 0.0
        tr_union = (su_510["g"] > 0.0) | (su_1020["g"] > 0.0)

        row: Dict[str, Any] = {"sample_id": f"STR-V2-0014/{sid}", "annot_pair": f"{pf}/{ps}"}
        for m in methods:
            for scope, mask, tr, ps_lim in (
                ("annot", su_annot[m], tr_annot, ps),
                ("union", su_510[m] | su_1020[m], tr_union, 20),
            ):
                mk = mask.copy()
                mk[: ps_lim + 2] = False
                win3 = r142.window_any(mk, 2, 0)
                val = tr.copy()
                val[: ps_lim + 4] = False
                ntr = max(1, int(val.sum()))
                hit = bool(np.any(mk[max(ps_lim, idx_ed - 2) : idx_ed + 1]))
                row[f"{scope}_{m}"] = {
                    "hit": hit,
                    "bg1": float(np.sum(mk & val)) / ntr,
                    "bg3": float(np.sum(win3 & val)) / ntr,
                }
        rows.append(row)

    summ: Dict[str, Any] = {}
    n = len(rows)
    for scope in ("annot", "union"):
        for m in methods:
            k = f"{scope}_{m}"
            hits = sum(1 for r in rows if r[k]["hit"])
            bg1 = float(np.mean([r[k]["bg1"] for r in rows]))
            bg3 = float(np.mean([r[k]["bg3"] for r in rows]))
            exp_h = float(np.sum([r[k]["bg3"] for r in rows]))
            ps_arr = np.array([r[k]["bg3"] for r in rows])
            dist = np.zeros(n + 1)
            dist[0] = 1.0
            for pk in ps_arr:
                dist[1:] = dist[1:] * (1 - pk) + dist[:-1] * pk
                dist[0] = dist[0] * (1 - pk)
            summ[k] = {
                "hits": hits,
                "n": n,
                "hit_rate": round(hits / n, 4),
                "bg1_mean": round(bg1, 4),
                "bg3_mean": round(bg3, 4),
                "lift_fair_bg3": round((hits / n) / max(bg3, 1e-9), 2),
                "exp_hits": round(exp_h, 2),
                "p_tail": float(dist[hits:].sum()),
            }
    return {"rows": rows, "summary": summ}


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    sec = core.get_symbol_sector(sym)
    tick = float(cost_info["tick"])
    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}

    decile_pts: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in ("10m", "15m", "30m", "120m"):
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        n = len(bars)
        if n < 140:
            continue
        tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        ch = r123.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
        for p_l in (120, 168, 300):
            ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)

        suite = _build_full_pair_suite(ch)

        # D2 Monotonicity collection on 10m (5/10, 10/20) & 120m (10/20)
        if tf in ("10m", "120m"):
            pairs_d2 = ((5, 10), (10, 20)) if tf == "10m" else ((10, 20),)
            H_a, L_a, C_a, A_a = ch["h"], ch["l"], ch["c"], ch["atr_eff"]
            for pf, ps in pairs_d2:
                mf_a = ch["ma"][pf]
                for sd in (1, -1):
                    su = suite[(pf, ps, sd)]
                    g_a = su["g"]
                    sf1_a = su["s_f1"]
                    lbl = f"{tf}_{pf}_{ps}"
                    for i in range(max(65, ps + 2), n - 13):
                        at_i = float(A_a[i])
                        if not (np.isfinite(g_a[i]) and g_a[i] > 0.0 and np.isfinite(at_i) and at_i > 0.0):
                            continue
                        if not (np.isfinite(mf_a[i]) and np.isfinite(mf_a[i + 1])):
                            continue
                        nxt_flip = 1.0 if sd * (float(mf_a[i + 1]) - float(mf_a[i])) <= 0.0 else 0.0
                        ci = float(C_a[i])
                        if sd == 1:
                            fav12 = (float(np.max(H_a[i + 1 : i + 13])) - ci) / at_i
                            adv12 = (ci - float(np.min(L_a[i + 1 : i + 13]))) / at_i
                            net12 = (float(C_a[i + 12]) - ci) / at_i
                        else:
                            fav12 = (ci - float(np.min(L_a[i + 1 : i + 13]))) / at_i
                            adv12 = (float(np.max(H_a[i + 1 : i + 13])) - ci) / at_i
                            net12 = (ci - float(C_a[i + 12])) / at_i
                        decile_pts[lbl]["sf1"].append(float(sf1_a[i]))
                        decile_pts[lbl]["flip"].append(nxt_flip)
                        decile_pts[lbl]["fav12"].append(fav12)
                        decile_pts[lbl]["adv12"].append(adv12)
                        decile_pts[lbl]["net12"].append(net12)

        # D4A & D4B: P-G_A2 on 10m (design + sensitivity) and 15m/30m (Pre2025 quasi-OOS)
        if tf in ("10m", "15m", "30m"):
            sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, sym, sec, tick, min_sig_idx=65)
            mask_names = (
                ("v1_100", "v1_strict20", "v1_loose20", "patchA_100", "patchA_strict20", "patchA_loose20", "v3a_wave_med", "v3b_cross_scale")
                if tf == "10m"
                else ("v1_100", "patchA_100", "v3a_wave_med", "v3b_cross_scale")
            )
            skipped: Dict[str, List[Tuple[int, int, int]]] = {m: [] for m in mask_names}
            scope_key = "10m" if tf == "10m" else "15m30m"

            for sg in sg_sigs:
                if sg.get("river_state") != "inside_river_tangle":
                    continue
                gear = int(sg.get("gear", 0))
                if gear not in (1, 2):
                    continue
                j_e = int(sg["entry_idx"])
                if j_e >= n - 1:
                    continue
                rk = float(sg["risk"])
                if rk / tick + 1e-9 < 14.0:
                    continue
                atr_j = float(ch["atr_eff"][j_e])
                sl_p = float(sg["sl_p"])
                if not (atr_j > 0.0 and abs(float(sg["entry_p"]) - sl_p) <= 2.5 * atr_j):
                    continue
                sd = int(sg["side"])
                ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Single:{tf}", "side": sd, "entry_close_ts": int(tc[j_e]), **ex}
                pools[f"PG_A2_{scope_key}|Base"].append(rec)

                pf, ps = gear_to_pair[gear]
                su = suite[(pf, ps, sd)]
                for m in mask_names:
                    flagged = bool(su[m][j_e] or su[m][j_e - 1])
                    if not flagged:
                        if tf == "10m":
                            pools[f"PG_A2_{scope_key}|{m}_SkipOnly"].append(rec)
                        pools[f"PG_A2_{scope_key}|{m}_R2"].append(rec)
                    else:
                        skipped[m].append((j_e, sd, gear))

            for m in mask_names:
                re_sigs = r139.scan_slow_s_reentry_candidates(prep, ch, bars, suite, tf, sym, sym, sec, tick, skipped[m], mode="R2_BufferResetBreak")
                for rsg in re_sigs:
                    jr = int(rsg["entry_idx"])
                    if jr >= n - 1:
                        continue
                    rk_r = float(rsg["risk"])
                    if rk_r / tick + 1e-9 < 14.0:
                        continue
                    atr_r = float(ch["atr_eff"][jr])
                    sl_r = float(rsg["sl_p"])
                    if not (atr_r > 0.0 and abs(float(rsg["entry_p"]) - sl_r) <= 2.5 * atr_r):
                        continue
                    sd_r = int(rsg["side"])
                    ex_r = r128.sim_xch3_stepbe_causal(ch, jr, n - 1, sd_r, sl_r, rk_r, cost_info, tc, step_be=True)
                    rec_r = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Single:{tf}", "side": sd_r, "entry_close_ts": int(tc[jr]), **ex_r}
                    pools[f"PG_A2_{scope_key}|{m}_R2"].append(rec_r)

        # D4C: P-G120 Tiered W25 with X1d_Band15_to_30R across masks
        if tf == "120m":
            def _scale_res(ex: Dict[str, Any], w: float) -> Dict[str, Any]:
                out = dict(ex)
                out["gross_r"] = float(ex["gross_r"]) * w
                out["net_2t_r"] = float(ex["net_2t_r"]) * w
                out["net_d57_r"] = float(ex["net_d57_r"]) * w
                return out

            sg120 = ssl._scan_single_chart_gear(prep, bars, "120m", sym, sym, sec, tick, min_sig_idx=65)
            x1d_masks = ("v1_100", "patchA_100", "v3a_wave_med", "v3b_cross_scale")
            for sg in sg120:
                if sg.get("river_state") == "counter_river_headwind":
                    continue
                j_e = int(sg["entry_idx"])
                if j_e >= n - 1:
                    continue
                atr_j = float(ch["atr_eff"][j_e])
                sl_p = float(sg["sl_p"])
                if not (atr_j > 0.0 and abs(float(sg["entry_p"]) - sl_p) <= 2.5 * atr_j):
                    continue
                sd = int(sg["side"])
                rk = float(sg["risk"])
                tier = int(r125.classify_tier_1to4(ch, j_e, sd)[0])
                w = float(TIER_WEIGHTS[tier])
                pf, ps = gear_to_pair[int(sg.get("gear", 2))]
                ex_b = _scale_res(r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=False), w)
                pools["PG120_TW25|Base"].append({"sym": sym, "symbol": sym, "tf": "120m", "micro_tf": "120m", "pair": "Single:120m", "side": sd, "entry_close_ts": int(tc[j_e]), **ex_b})
                for m in x1d_masks:
                    ex_x = _scale_res(
                        r138.sim_xch3_with_terminal_exit(ch, suite[(pf, ps, sd)][m], j_e, n - 1, sd, sl_p, rk, cost_info, tc, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=False),
                        w,
                    )
                    pools[f"PG120_TW25|X1d_{m}"].append({"sym": sym, "symbol": sym, "tf": "120m", "micro_tf": "120m", "pair": "Single:120m", "side": sd, "entry_close_ts": int(tc[j_e]), **ex_x})

    return {"root": root, "decile_pts": {k: dict(v) for k, v in decile_pts.items()}, "pools": dict(pools)}


def _summarize_deciles(all_pts: Dict[str, Dict[str, List[float]]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for lbl, cols in sorted(all_pts.items()):
        sf1 = np.array(cols["sf1"], dtype=float)
        flp = np.array(cols["flip"], dtype=float)
        fav = np.array(cols["fav12"], dtype=float)
        adv = np.array(cols["adv12"], dtype=float)
        net = np.array(cols["net12"], dtype=float)
        order = np.argsort(sf1, kind="mergesort")
        splits = np.array_split(order, 10)
        rows = []
        for d_i, idxs in enumerate(splits, start=1):
            s_sub = sf1[idxs]
            fav_m = float(np.mean(fav[idxs]))
            adv_m = float(np.mean(adv[idxs]))
            rows.append({
                "decile": f"D{d_i}",
                "n": int(len(idxs)),
                "sf1_lo": round(float(s_sub[0]), 3),
                "sf1_hi": round(float(s_sub[-1]), 3),
                "sf1_mean": round(float(np.mean(s_sub)), 3),
                "next_flip_pct": round(float(np.mean(flp[idxs])) * 100.0, 2),
                "fav12_mean": round(fav_m, 3),
                "adv12_mean": round(adv_m, 3),
                "net12_mean": round(float(np.mean(net[idxs])), 4),
                "fav_adv_ratio": round(fav_m / max(adv_m, 1e-6), 3),
            })
        out[lbl] = rows
    return out


def _eval_pack(raw: List[Dict[str, Any]], t0: int) -> Dict[str, Any]:
    if not raw:
        return {"Full": {"n_trades": 0}, "Pre2025": {"n_trades": 0}, "Design_2025_2026": {"n_trades": 0}, "fwd_n": 0, "fwd_wr_pct": 0.0, "fwd_sum_2t_r": 0.0}
    t_min = min(t0, min(int(t["entry_close_ts"]) for t in raw))
    fn, fwr, f2r = r131._forward_sum_2t(raw)
    return {
        "Full": r131._eval_split(raw, t_min, CUTOFF_TS),
        "Pre2025": r131._eval_split(raw, t_min, SPLIT_2025_TS - 1) if t_min < SPLIT_2025_TS else {"n_trades": 0},
        "Design_2025_2026": r131._eval_split(raw, max(t_min, SPLIT_2025_TS), CUTOFF_TS),
        "fwd_n": fn,
        "fwd_wr_pct": fwr,
        "fwd_sum_2t_r": f2r,
    }


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    d1 = run_d1_self_checks()
    print(f"[Run 144] D1 Self-check PASS: {json.dumps(d1, ensure_ascii=False)}")
    d3 = run_d3_fair_enrichment()
    print(f"[Run 144] D3 Fair enrichment PASS: {json.dumps(d3['summary'], ensure_ascii=False)}")

    cost_table = r123.load_full_cost_table()
    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(process_symbol_worker, tasks)

    merged_pts: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in outs:
        for lbl, cols in w["decile_pts"].items():
            for ck, lst in cols.items():
                merged_pts[lbl][ck].extend(lst)
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)

    d2 = _summarize_deciles(merged_pts)
    t0_map: Dict[str, int] = {k: min(int(t["entry_close_ts"]) for t in raw) for k, raw in all_pools.items() if raw}
    d4: Dict[str, Any] = {}
    for k in sorted(all_pools.keys()):
        scope = k.split("|")[0]
        bt0 = t0_map.get(f"{scope}|Base", t0_map.get(k, CUTOFF_TS))
        d4[k] = _eval_pack(all_pools[k], bt0)

    elapsed = round(time.time() - t0, 1)
    doc = {
        "run": "144",
        "cutoff_str": CUTOFF_STR,
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "d1_self_checks": d1,
        "d2_deciles": d2,
        "d3_fair_enrichment": d3,
        "d4_accounts": d4,
    }
    (RUN_DIR / "results_run144.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Run 144 探索报告：零常数前瞻退窗余量 `Char1_v3` 十档单调性与补丁准入四条消融",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{CUTOFF_STR}` · **脚本 SHA256**：`{script_sha}` · **耗时**：`{elapsed}s`",
        f"- **D1 因果与对称自检 (`PASS`)**：`{d1['truncation_points']}` 点截断=`{d1['truncation_diffs']}` / 对称=`{d1['symmetry_diffs']}`",
        f"- **`SHFE.br 10m 2026-11-03 10:50`**：`S_5(1)={d1['shfe_br_case']['s_5_1']}, S_10(1)={d1['shfe_br_case']['s_10_1']}` → `v1={d1['shfe_br_case']['v1']}, patchA={d1['shfe_br_case']['patchA']}, v3a={d1['shfe_br_case']['v3a_wave_med']}, v3b={d1['shfe_br_case']['v3b_cross_scale']}`",
        "",
        "## 一、D2：$S_f^{(1)}(t) = \\text{side}\\cdot(C_t - C_{t-f+1})/\\text{ATR}_t$ 全市场十档单调性检验",
    ]
    for lbl, drows in d2.items():
        lines.extend([
            f"### `{lbl}`",
            "| 分档 | 样本数 | $S_f^{(1)}$ 区间 (均值) | 下一根快线翻头率 | 后12根均顺势 `fav12` | 后12根均逆撤 `adv12` | `fav/adv` | 后12根净均值 `net12` |",
            "| :---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for dr in drows:
            lines.append(
                f"| `{dr['decile']}` | `{dr['n']}` | `[{dr['sf1_lo']:+.2f}, {dr['sf1_hi']:+.2f}]` (`{dr['sf1_mean']:+.2f}`) | "
                f"`{dr['next_flip_pct']:.1f}%` | `{dr['fav12_mean']:.3f}` | `{dr['adv12_mean']:.3f}` | **`{dr['fav_adv_ratio']:.3f}`** | `{dr['net12_mean']:+.4f}` |"
            )

    lines.extend([
        "",
        "## 二、D3：`STR-V2-0014` 11 样本公平富集基线（Run 142 口径）",
        "| 口径 · 方法 | 命中 | 单根基线 | 3根窗基线 | 公平富集 (`vs bg3`) | 零假设期望 | `p_tail` |",
        "| :--- | :---: | ---: | ---: | :---: | ---: | ---: |",
    ])
    for k, v in d3["summary"].items():
        lines.append(
            f"| `{k}` | `{v['hits']}/{v['n']}` | `{v['bg1_mean']*100:.1f}%` | `{v['bg3_mean']*100:.1f}%` | **`{v['lift_fair_bg3']:.2f}x`** | `{v['exp_hits']:.2f}` | `{v['p_tail']:.2e}` |"
        )

    lines.extend([
        "",
        "## 三、D4：账户对照（对比上一版 `v1` + `±20%` 常数敏感性 + `15m+30m Pre2025`）",
        "| 域 · 策略变体 | 笔数 | `Full D-57` 年化 (`2t SumR`) | `Max DD` | **`等15%DD`** | `PF` | `Pre2025 D-57 (DD / Eq15)` | 前向 `11-09` (`N/2tR`) |",
        "| :--- | ---: | :---: | ---: | ---: | ---: | :---: | :---: |",
    ])
    for k in sorted(d4.keys()):
        v = d4[k]
        sp = v["Full"]
        pre = v["Pre2025"]
        if sp.get("n_trades", 0) == 0:
            continue
        d57, n2t = sp["net_d57"], sp["net2t"]
        if pre.get("n_trades", 0) > 0:
            pd57 = pre["net_d57"]
            pre_s = f"`{pd57['ann_ret_pct']:+.1f}% ({pd57['max_dd_pct']:.1f}% / {pd57['eq15_ann_pct']:+.1f}%)`"
        else:
            pre_s = "—"
        lines.append(
            f"| `{k}` | `{sp['n_trades']}` | **`{d57['ann_ret_pct']:+.2f}%`** (`{n2t['sum_r']:+.1f}R`) | `{d57['max_dd_pct']:.1f}%` | "
            f"**`{d57['eq15_ann_pct']:+.2f}%`** | `{d57['profit_factor']:.2f}` | {pre_s} | `{v['fwd_n']} / {v['fwd_sum_2t_r']:+.2f}R` |"
        )

    (RUN_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[Run 144] Completed in {elapsed}s -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
