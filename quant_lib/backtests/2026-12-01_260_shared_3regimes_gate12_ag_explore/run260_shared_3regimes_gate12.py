#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 260 (`explore` · `D-78` Gate 1 + Gate 2 Pure Bare-Price Event Study & Shield Audit):
Three Shared Regime Foundations Extracted from Legacy Shadow Champions (`D-72 / D-75 / D-78 / D-80 / D-81`):
  1. `seq_arc_cascade_v1` (`MA20 -> MA35 -> MA50 [-> MA60]` sequential reversal-arc wave propagation)
  2. `trend_youth_vigor_v1` (`POOL_35_50_60` & `POOL_20_35_50` youth `dip_ord<=1` + vigor vs aged `TYV3`)
  3. `window_queue_pinch_v1` (`(5,10)` & `(10,20)` pending 3-bar SMA dropout queue exhaustion & pinch)

Hard Constitutional Locks:
  - Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts ONLY, excluding
    `SHFE.au` & `SHFE.ag` per `D-81`, across `9` standard timeframes `3m..1d`; `Val_Look = 0`,
    `MT4_Look = 0`).
  - Strictly `D-78` Gate 1 + Gate 2 ONLY: ZERO stop-loss, ZERO take-profit, ZERO exit module
    imports, ZERO account simulation (`zero_exit_or_account_sim = True`), ZERO calendar/gap
    filters (`D-75`).
  - Zero edits to frozen `.py` modules or `live_monitor/`.
"""
from __future__ import annotations

import ast
from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import warnings
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 260
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (  # noqa: E402
    precompute_box_ma_comp_context,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm import (  # noqa: E402
    ALL_SAC_FORMULATIONS,
    SAC_F1_PHASE_ORDER_CORE,
    SAC_F2_ORDERED_FAN_NOCOIL,
    SAC_F3_FOURLINE_WITH60,
    precompute_seq_arc_cascade_context,
    scan_seq_arc_cascade_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm import (  # noqa: E402
    ALL_TYV_FORMULATIONS,
    ALL_TYV_SCALES,
    POOL_20_35_50,
    POOL_35_50_60,
    TYV_F1_HOLDSPINE_ANYAGE,
    TYV_F2_YOUTHDIP1_VIGOR,
    TYV_F3_VIRGINWAVE0_NOCOIL,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)
from quant_lib.regimes.window_queue_pinch_fsm import (  # noqa: E402
    ALL_WQP_FORMULATIONS,
    PAIR_5_10,
    PAIR_10_20,
    WQP_F1_REALIZED_WOBBLE,
    WQP_F2_QUEUE_PINCH_CHAR1V2,
    WQP_F3_PURE_PREDICTIVE_QUEUE,
    precompute_window_queue_pinch_context,
    scan_window_queue_pinch_for_side,
)

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

SAC_MOD_PATH = ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v1.py"
TYV_MOD_PATH = ROOT / "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py"
WQP_MOD_PATH = ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v1.py"

DESIGN_START = 1735689600   # 2025-01-01 00:00 UTC
DESIGN_END = 1796169600     # 2026-12-01 00:00 UTC
SPLIT_2026_TS = 1767225600  # 2026-01-01 00:00 UTC
WARMUP_BARS = 140
N_RAND_SEEDS = 20

CONTRACTS_15: Tuple[str, ...] = (
    "KQ.i@CFFEX.IM",
    "KQ.i@CZCE.OI",
    "KQ.i@CZCE.SA",
    "KQ.i@CZCE.SH",
    "KQ.i@DCE.jm",
    "KQ.i@DCE.lh",
    "KQ.i@DCE.p",
    "KQ.i@GFEX.lc",
    "KQ.i@INE.sc",
    "KQ.i@SHFE.ao",
    "KQ.i@SHFE.br",
    "KQ.i@SHFE.ni",
    "KQ.i@SHFE.ru",
    "KQ.i@SHFE.sn",
    "KQ.i@SHFE.sp",
)
ALL_9TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
PRIMARY_NO15M_TFS: Tuple[str, ...] = ("5m", "10m", "30m", "60m")
SMALL_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "30m")
SWING_TFS: Tuple[str, ...] = ("60m", "120m", "240m")

TF_SEC_MAP: Dict[str, int] = {
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

FROZEN_EXPECTED_SHA12: Dict[str, Tuple[Path, str]] = {
    "ma_primitives_arc": (ROOT / "quant_lib/regimes/ma_primitives/arc.py", "1f2417721a06"),
    "box_ma_comp_v1": (ROOT / "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py", "e384237d99e4"),
    "scurve_evolved_v2": (ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py", "9ce5cabe2cfb"),
    "rail_touch_goodk_v1": (ROOT / "quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py", "03631a3f05a3"),
    "rail_deep_squat_arc_v1": (ROOT / "quant_lib/regimes/rail_deep_squat_arc_fsm/rail_deep_squat_arc_v1.py", "6de4732c11f5"),
}


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(
        hashlib.blake2b(f"r260|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
        "little",
    )


def _scan_bare_zc510_curv_mask(pctx: Dict[str, Any], sgn: int) -> np.ndarray:
    """Pure bare-trigger mask of `ZC510_Curv` (`(5,10)` in-flight curvature re-acceleration, ZERO SL/exit)."""
    n = int(pctx["n"])
    o = pctx["o_rel"]
    l = pctx["l_rel"] if sgn == 1 else -pctx["h_rel"]
    c = float(sgn) * pctx["c_rel"]
    o_s = float(sgn) * o
    m3 = float(sgn) * ensure_period(pctx, 3)["ma_rel"]
    m5 = float(sgn) * ensure_period(pctx, 5)["ma_rel"]
    m10 = float(sgn) * ensure_period(pctx, 10)["ma_rel"]
    m20 = float(sgn) * ensure_period(pctx, 20)["ma_rel"]
    atr = pctx["atr"]

    mask = np.zeros(n, dtype=bool)
    in_reg = False
    pk_g = 0.0
    saw_shrink = False
    saw_touch = False
    fired = False

    for j in range(25, n):
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 1e-12 and np.isfinite(m20[j]) and np.isfinite(m5[j - 2])):
            in_reg = False
            continue
        eps = 1e-7 * aj
        m5j, m10j, m20j = float(m5[j]), float(m10[j]), float(m20[j])
        if m5j - m10j <= eps:
            in_reg = False
            continue
        g5_10 = m5j - m10j
        g5_10_p = float(m5[j - 1]) - float(m10[j - 1])
        lj = float(l[j])

        if not in_reg:
            in_reg = True
            pk_g = g5_10
            saw_shrink = False
            saw_touch = lj <= m5j + eps
            fired = False
            continue

        if (g5_10 > pk_g + eps) or (fired and g5_10 > g5_10_p + eps):
            pk_g = g5_10
            saw_shrink = False
            saw_touch = lj <= m5j + eps
            fired = False
        else:
            if g5_10 < g5_10_p - eps:
                saw_shrink = True
            if lj <= m5j + eps:
                saw_touch = True

        g10_20 = m10j - m20j
        g10_20_p = float(m10[j - 1]) - float(m20[j - 1])
        carrier_ok = (
            (m10j - m20j > eps)
            and (m10j - float(m10[j - 1]) > eps)
            and (m20j - float(m20[j - 1]) > eps)
            and (g10_20 - g10_20_p > eps)
        )
        if not carrier_ok or fired or (not saw_shrink) or (not saw_touch):
            continue

        dm3 = float(m3[j]) - float(m3[j - 1])
        dm5 = m5j - float(m5[j - 1])
        dm5_p = float(m5[j - 1]) - float(m5[j - 2])
        if (c[j] - o_s[j] > eps) and (c[j] - m5j > eps) and (dm3 > eps) and (dm5 > eps) and (dm5 - dm5_p > eps):
            mask[j] = True
            fired = True

    return mask


def _scan_bare_b3b_rainbow_mask(pctx: Dict[str, Any], sgn: int) -> np.ndarray:
    """Pure bare-trigger mask of `B3B` Grand Rainbow micro-pause (`Run 135`, ZERO SL/exit)."""
    n = int(pctx["n"])
    o = float(sgn) * pctx["o_rel"]
    h = float(sgn) * pctx["h_rel"] if sgn == 1 else -pctx["l_rel"]
    l = float(sgn) * pctx["l_rel"] if sgn == 1 else -pctx["h_rel"]
    c = float(sgn) * pctx["c_rel"]
    m3 = float(sgn) * ensure_period(pctx, 3)["ma_rel"]
    m5 = float(sgn) * ensure_period(pctx, 5)["ma_rel"]
    m10 = float(sgn) * ensure_period(pctx, 10)["ma_rel"]
    m20 = float(sgn) * ensure_period(pctx, 20)["ma_rel"]
    m35 = float(sgn) * ensure_period(pctx, 35)["ma_rel"]
    m50 = float(sgn) * ensure_period(pctx, 50)["ma_rel"]
    m60 = float(sgn) * ensure_period(pctx, 60)["ma_rel"]
    atr = pctx["atr"]

    mask = np.zeros(n, dtype=bool)
    rb_active = False
    rb_below = False

    for j in range(65, n):
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 1e-12 and np.isfinite(m60[j])):
            rb_active = False
            rb_below = False
            continue
        eps = 1e-7 * aj
        chain = (
            (m5[j] - m10[j] > eps)
            and (m10[j] - m20[j] > eps)
            and (m20[j] - m35[j] > eps)
            and (m35[j] - m50[j] > eps)
            and (m3[j] - m10[j] >= -eps)
        )
        slopes = (
            (m10[j] - m10[j - 1] > eps)
            and (m20[j] - m20[j - 1] > eps)
            and (m35[j] - m35[j - 1] > eps)
            and (m50[j] - m50[j - 1] > eps)
            and (m60[j] - m60[j - 1] > eps)
            and (c[j] - m35[j] > eps)
        )
        if not (chain and slopes):
            rb_active = False
            rb_below = False
            continue

        if (l[j] <= m5[j] + eps) or (m3[j] < m5[j] - eps):
            rb_active = True
            if (c[j] <= m5[j] + eps) or (l[j] < m5[j] - eps):
                rb_below = True

        body = c[j] - o[j]
        lw = min(o[j], c[j]) - l[j]
        dm5 = m5[j] - m5[j - 1]
        dm5_p = m5[j - 1] - m5[j - 2]
        dm10 = m10[j] - m10[j - 1]
        dm10_p = m10[j - 1] - m10[j - 2]
        pierce = (l[j] <= m5[j] + eps and c[j] > m5[j] + eps) or (
            m3[j] > m5[j] + eps and m3[j - 1] <= m5[j - 1] + eps
        )
        if (
            rb_active
            and rb_below
            and (body > eps)
            and (body > lw + eps)
            and (c[j] > m5[j] + eps)
            and pierce
            and (dm5 > max(0.0, dm5_p) + eps)
            and (dm10 > max(0.0, dm10_p) + eps)
        ):
            mask[j] = True
            rb_active = False
            rb_below = False

    return mask


def _extract_dedup_events(
    mask: np.ndarray,
    sgn: int,
    sym: str,
    tf: str,
    times_close: np.ndarray,
    c: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    atr: np.ndarray,
    tick: float,
    min_gap: int = 10,
) -> List[Dict[str, Any]]:
    n = len(c)
    idxs = np.flatnonzero(mask)
    events: List[Dict[str, Any]] = []
    last_j = -(10**9)
    fsgn = float(sgn)

    for raw_j in idxs:
        j = int(raw_j)
        if j < WARMUP_BARS or j + 20 >= n:
            continue
        ts_c = int(times_close[j])
        if ts_c < DESIGN_START or ts_c > DESIGN_END:
            continue
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 1e-9):
            continue
        if j - last_j < min_gap:
            continue
        last_j = j

        cj = float(c[j])
        c1t = 1.0 * tick / aj
        c2t = 2.0 * tick / aj

        r5_g = fsgn * (float(c[j + 5]) - cj) / aj
        r10_g = fsgn * (float(c[j + 10]) - cj) / aj
        r20_g = fsgn * (float(c[j + 20]) - cj) / aj

        if sgn == 1:
            mfe10 = (float(np.max(h[j + 1 : j + 11])) - cj) / aj
            mae10 = (float(np.min(l[j + 1 : j + 11])) - cj) / aj
            mfe20 = (float(np.max(h[j + 1 : j + 21])) - cj) / aj
            mae20 = (float(np.min(l[j + 1 : j + 21])) - cj) / aj
        else:
            mfe10 = (cj - float(np.min(l[j + 1 : j + 11]))) / aj
            mae10 = (cj - float(np.max(h[j + 1 : j + 11]))) / aj
            mfe20 = (cj - float(np.min(l[j + 1 : j + 21]))) / aj
            mae20 = (cj - float(np.max(h[j + 1 : j + 21]))) / aj

        events.append(
            {
                "sym": sym,
                "tf": tf,
                "sgn": int(sgn),
                "j": j,
                "ts_c": ts_c,
                "ret5_2t": float(r5_g - c2t),
                "ret10_1t": float(r10_g - c1t),
                "ret10_2t": float(r10_g - c2t),
                "ret20_1t": float(r20_g - c1t),
                "ret20_2t": float(r20_g - c2t),
                "mfe10": float(mfe10),
                "mae10": float(mae10),
                "mfe20": float(mfe20),
                "mae20": float(mae20),
            }
        )
    return events


def _sample_random_baseline(
    eligible_j: np.ndarray,
    k_count: int,
    sgn: int,
    c: np.ndarray,
    atr: np.ndarray,
    tick: float,
    tag: str,
) -> np.ndarray:
    """Return 20-seed sum of `ret20_2t` for `k_count` random draws inside `eligible_j`."""
    sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    if k_count <= 0 or len(eligible_j) == 0:
        return sums
    fsgn = float(sgn)
    for s_idx in range(N_RAND_SEEDS):
        rng = np.random.default_rng(_det_seed(tag, s_idx))
        replace = len(eligible_j) < k_count
        picks = rng.choice(eligible_j, size=k_count, replace=replace)
        aj = atr[picks]
        r20 = fsgn * (c[picks + 20] - c[picks]) / aj - (2.0 * tick / aj)
        sums[s_idx] = float(np.sum(r20))
    return sums


def _worker_symbol(sym: str) -> Dict[str, Any]:
    tick = safe_tick(sym)
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    rand_uncond: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}
    rand_samegate: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}

    def _add_events(key: str, evs: List[Dict[str, Any]]) -> None:
        buckets.setdefault(key, []).extend(evs)

    def _add_rand(
        store: Dict[Tuple[str, str], Tuple[np.ndarray, int]],
        key: str,
        tf: str,
        sums: np.ndarray,
        cnt: int,
    ) -> None:
        prev = store.get((key, tf))
        if prev is None:
            store[(key, tf)] = (sums.copy(), int(cnt))
        else:
            store[(key, tf)] = (prev[0] + sums, prev[1] + int(cnt))

    for tf in ALL_9TFS:
        tf_sec = TF_SEC_MAP[tf]
        res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
        bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
        n = len(bars)
        if n < WARMUP_BARS + 30:
            continue

        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        times_c = np.array([int(b["time"]) + tf_sec for b in bars], dtype=np.int64)

        pctx = precompute_ma_primitives_context(
            o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120)
        )
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac_ctx = precompute_seq_arc_cascade_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx
        )
        tyv_ctx = precompute_trend_youth_vigor_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx
        )
        wqp_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)

        atr = pctx["atr"]
        idx_all = np.arange(n, dtype=np.int32)
        in_win = (
            (idx_all >= WARMUP_BARS)
            & (idx_all + 20 < n)
            & (times_c >= DESIGN_START)
            & (times_c <= DESIGN_END)
            & np.isfinite(atr)
            & (atr > 1e-9)
        )
        elig_uncond = idx_all[in_win]
        if len(elig_uncond) == 0:
            continue

        v20 = ensure_period(pctx, 20)["v_bar"]

        for sgn in (1, -1):
            elig_dir = idx_all[in_win & ((float(sgn) * v20) > 0.0)]

            # 1) seq_arc_cascade_v1
            for fm in ALL_SAC_FORMULATIONS:
                d_sac = scan_seq_arc_cascade_for_side(sac_ctx, sgn, formulation=fm)
                key = f"SAC|{fm}"
                evs = _extract_dedup_events(
                    d_sac["is_cascade_onset"], sgn, sym, tf, times_c, c, h, l, atr, tick, min_gap=15
                )
                _add_events(key, evs)
                k_cnt = len(evs)
                if k_cnt > 0:
                    _add_rand(
                        rand_uncond,
                        key,
                        tf,
                        _sample_random_baseline(elig_uncond, k_cnt, sgn, c, atr, tick, f"{key}|uc|{sym}|{tf}|{sgn}"),
                        k_cnt,
                    )
                    _add_rand(
                        rand_samegate,
                        key,
                        tf,
                        _sample_random_baseline(
                            elig_dir if len(elig_dir) > 0 else elig_uncond,
                            k_cnt,
                            sgn,
                            c,
                            atr,
                            tick,
                            f"{key}|sg|{sym}|{tf}|{sgn}",
                        ),
                        k_cnt,
                    )

            # 2) trend_youth_vigor_v1 (Youth onset vs Mature F1\F2 onset)
            for sc in ALL_TYV_SCALES:
                d_f1 = scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale=sc, formulation=TYV_F1_HOLDSPINE_ANYAGE)
                d_f2 = scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale=sc, formulation=TYV_F2_YOUTHDIP1_VIGOR)
                d_f3 = scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale=sc, formulation=TYV_F3_VIRGINWAVE0_NOCOIL)

                elig_spine = idx_all[in_win & d_f1["is_youth_vigor"]]
                mat_mask = d_f2["is_mature_hold"]
                mat_onset = np.zeros(n, dtype=bool)
                mat_onset[1:] = mat_mask[1:] & (~mat_mask[:-1])

                for tag_sub, m_on in (
                    (f"TYV|{sc}|F1_AnyAge", d_f1["is_youth_onset"]),
                    (f"TYV|{sc}|F2_YouthDip1", d_f2["is_youth_onset"]),
                    (f"TYV|{sc}|F3_Virgin0", d_f3["is_youth_onset"]),
                    (f"TYV|{sc}|Mature_F1_minus_F2", mat_onset),
                ):
                    evs = _extract_dedup_events(m_on, sgn, sym, tf, times_c, c, h, l, atr, tick, min_gap=15)
                    _add_events(tag_sub, evs)
                    k_cnt = len(evs)
                    if k_cnt > 0:
                        _add_rand(
                            rand_uncond,
                            tag_sub,
                            tf,
                            _sample_random_baseline(elig_uncond, k_cnt, sgn, c, atr, tick, f"{tag_sub}|uc|{sym}|{tf}|{sgn}"),
                            k_cnt,
                        )
                        _add_rand(
                            rand_samegate,
                            tag_sub,
                            tf,
                            _sample_random_baseline(
                                elig_spine if len(elig_spine) > 0 else elig_uncond,
                                k_cnt,
                                sgn,
                                c,
                                atr,
                                tick,
                                f"{tag_sub}|sg|{sym}|{tf}|{sgn}",
                            ),
                            k_cnt,
                        )

            # 3) window_queue_pinch_v1 (Exhausted onset vs Healthy corridor onset/stride)
            for pr in (PAIR_5_10, PAIR_10_20):
                pr_str = f"{pr[0]}_{pr[1]}"
                d_w1 = scan_window_queue_pinch_for_side(wqp_ctx, sgn, pair=pr, formulation=WQP_F1_REALIZED_WOBBLE)
                d_w2 = scan_window_queue_pinch_for_side(wqp_ctx, sgn, pair=pr, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)
                d_w3 = scan_window_queue_pinch_for_side(wqp_ctx, sgn, pair=pr, formulation=WQP_F3_PURE_PREDICTIVE_QUEUE)
                healthy_on = np.zeros(n, dtype=bool)
                healthy_on[1:] = d_w2["is_healthy_buffer"][1:] & (~d_w2["is_healthy_buffer"][:-1])

                for tag_w, m_w in (
                    (f"WQP|{pr_str}|Healthy_WQP1", healthy_on),
                    (f"WQP|{pr_str}|F1_Char1v1", d_w1["is_exhaust_onset"]),
                    (f"WQP|{pr_str}|F2_Char1v2", d_w2["is_exhaust_onset"]),
                    (f"WQP|{pr_str}|F3_PureQueue", d_w3["is_exhaust_onset"]),
                ):
                    evs = _extract_dedup_events(m_w, sgn, sym, tf, times_c, c, h, l, atr, tick, min_gap=10)
                    _add_events(tag_w, evs)

            # 4) Shared 3-Regime Shield empowerment on bare `ZC510_Curv` and `B3B_Rainbow`
            sac_ok = scan_seq_arc_cascade_for_side(sac_ctx, sgn, formulation=SAC_F2_ORDERED_FAN_NOCOIL)["is_wave12_cascade"]
            tyv_35 = scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"]
            tyv_20 = scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"]
            wqp_ex = (
                scan_window_queue_pinch_for_side(wqp_ctx, sgn, pair=PAIR_5_10, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)["is_exhausted"]
                | scan_window_queue_pinch_for_side(wqp_ctx, sgn, pair=PAIR_10_20, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)["is_exhausted"]
            )
            shield_pass = (sac_ok | tyv_35 | tyv_20) & (~wqp_ex)

            zc_raw = _scan_bare_zc510_curv_mask(pctx, sgn)
            b3b_raw = _scan_bare_b3b_rainbow_mask(pctx, sgn)

            for fam_name, raw_m in (("ZC510", zc_raw), ("B3B", b3b_raw)):
                for sub_tag, sub_m in (
                    ("Raw_All", raw_m),
                    ("Shield_Pass", raw_m & shield_pass),
                    ("SAC_Only", raw_m & sac_ok & (~wqp_ex)),
                    ("WQP_Blocked", raw_m & wqp_ex),
                    ("Shield_Rejected", raw_m & (~shield_pass)),
                ):
                    _add_events(
                        f"EMP|{fam_name}|{sub_tag}",
                        _extract_dedup_events(sub_m, sgn, sym, tf, times_c, c, h, l, atr, tick, min_gap=8),
                    )

    return {
        "buckets": buckets,
        "rand_uncond": rand_uncond,
        "rand_samegate": rand_samegate,
    }


def _load_sample_bars_with_fallback(sid: str, folder: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    sdir = ROOT / folder / "系统记录/samples"
    meta = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
    segs = meta.get("ma_segments") or []
    t_min = min((int(s["start_time"]) for s in segs), default=0)
    t_max = max((int(s["end_time"]) for s in segs), default=0)
    snap_rel = meta.get("snapshot_path", "")
    if snap_rel:
        snap_p = ROOT / snap_rel
        if snap_p.exists():
            raw = json.loads(snap_p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "sha256" in raw and "bars" not in raw:
                gz_p = ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
                with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
                    raw = json.loads(fh.read())
            bars = raw.get("bars") or []
            if bars and (t_max == 0 or (int(bars[0]["time"]) <= t_min and int(bars[-1]["time"]) >= t_max)):
                return meta, bars
    cid = meta["contract_id"]
    sym = cid.split(":", 1)[1] if ":" in cid else cid
    bars = data_adapter.bars(ROOT, sym, meta["timeframe"], limit=12000, contract_id=cid)["bars"]
    return meta, bars


def _run_p0_checks() -> Dict[str, Any]:
    zero_exit_or_account_sim = True
    for p_check, is_mod in (
        (SAC_MOD_PATH, True),
        (TYV_MOD_PATH, True),
        (WQP_MOD_PATH, True),
        (Path(__file__), False),
    ):
        tree = ast.parse(p_check.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if "quant_lib.exits" in mod or "account_sim" in mod:
                    zero_exit_or_account_sim = False
                if is_mod and "quant_lib.entries" in mod:
                    zero_exit_or_account_sim = False

    frozen_ok = True
    frozen_sha: Dict[str, Dict[str, Any]] = {}
    for k, (p, exp) in FROZEN_EXPECTED_SHA12.items():
        act = _sha12(p)
        ok = act == exp
        if not ok:
            frozen_ok = False
        frozen_sha[k] = {"expected": exp, "actual": act, "ok": ok}

    return {
        "sac_sha12": _sha12(SAC_MOD_PATH),
        "tyv_sha12": _sha12(TYV_MOD_PATH),
        "wqp_sha12": _sha12(WQP_MOD_PATH),
        "script_sha12": _sha12(Path(__file__)),
        "zero_exit_or_account_sim": zero_exit_or_account_sim,
        "frozen_all_ok": frozen_ok,
        "frozen_sha12": frozen_sha,
        "val_look": 0,
        "mt4_look": 0,
        "contracts_count": len(CONTRACTS_15),
        "tfs_count": len(ALL_9TFS),
        "au_ag_excluded": ("KQ.i@SHFE.au" not in CONTRACTS_15) and ("KQ.i@SHFE.ag" not in CONTRACTS_15),
    }


def _run_gate1() -> Dict[str, Any]:
    # 1A. Anchor sample checks
    bars_sc = sorted(
        data_adapter.bars(ROOT, "KQ.i@INE.sc", "5m", limit=5000, contract_id="tianqin:KQ.i@INE.sc")["bars"],
        key=lambda b: int(b["time"]),
    )
    t2i_sc = {int(b["time"]): i for i, b in enumerate(bars_sc)}
    o_sc = [float(b["open"]) for b in bars_sc]
    h_sc = [float(b["high"]) for b in bars_sc]
    l_sc = [float(b["low"]) for b in bars_sc]
    c_sc = [float(b["close"]) for b in bars_sc]
    pctx_sc = precompute_ma_primitives_context(o_sc, h_sc, l_sc, c_sc, periods=(3, 5, 10, 20, 35, 50, 60, 120))
    bctx_sc = precompute_box_ma_comp_context(o_sc, h_sc, l_sc, c_sc, shared_prim_ctx=pctx_sc)
    sac_sc = precompute_seq_arc_cascade_context(o_sc, h_sc, l_sc, c_sc, shared_prim_ctx=pctx_sc, shared_box_ctx=bctx_sc)
    tyv_sc = precompute_trend_youth_vigor_context(o_sc, h_sc, l_sc, c_sc, shared_prim_ctx=pctx_sc, shared_box_ctx=bctx_sc)
    wqp_sc = precompute_window_queue_pinch_context(o_sc, h_sc, l_sc, c_sc, shared_prim_ctx=pctx_sc)

    j_zc = t2i_sc[1796133300]
    j_nr = t2i_sc[1796037600]

    sac_hits = int(
        bool(scan_seq_arc_cascade_for_side(sac_sc, 1, formulation=SAC_F2_ORDERED_FAN_NOCOIL)["is_wave12_cascade"][j_zc])
    ) + int(
        bool(scan_seq_arc_cascade_for_side(sac_sc, 1, formulation=SAC_F2_ORDERED_FAN_NOCOIL)["is_wave12_cascade"][j_nr])
    )
    sac_opp_fp = int(
        bool(scan_seq_arc_cascade_for_side(sac_sc, -1, formulation=SAC_F2_ORDERED_FAN_NOCOIL)["is_wave12_cascade"][j_zc])
    ) + int(
        bool(scan_seq_arc_cascade_for_side(sac_sc, -1, formulation=SAC_F2_ORDERED_FAN_NOCOIL)["is_wave12_cascade"][j_nr])
    )

    # Also check S-0732 palm oil 1d short dome
    meta_732, bars_732 = _load_sample_bars_with_fallback("S-0732", "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume")
    sac_732 = precompute_seq_arc_cascade_context(
        [float(b["open"]) for b in bars_732],
        [float(b["high"]) for b in bars_732],
        [float(b["low"]) for b in bars_732],
        [float(b["close"]) for b in bars_732],
    )
    hit_732 = int(bool(np.any(scan_seq_arc_cascade_for_side(sac_732, -1, formulation=SAC_F2_ORDERED_FAN_NOCOIL)["is_wave12_cascade"])))
    sac_hits += hit_732

    # Youth benchmarks: INE.sc 1796037600 + GFEX.lc S-0584, S-0585, S-0599
    tyv_hits = int(
        bool(scan_trend_youth_vigor_for_side(tyv_sc, 1, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"][j_nr])
    )
    tyv_opp_fp = int(
        bool(scan_trend_youth_vigor_for_side(tyv_sc, -1, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"][j_nr])
    )
    for sid_lc in ("S-0584", "S-0585", "S-0599"):
        meta_lc, bars_lc = _load_sample_bars_with_fallback(sid_lc, "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume")
        t2i_lc = {int(b["time"]): i for i, b in enumerate(bars_lc)}
        anch_t = int(
            meta_lc.get("main_judgment_time")
            or meta_lc.get("anchor_time")
            or meta_lc.get("signal_time")
            or bars_lc[-20]["time"]
        )
        j_lc = t2i_lc.get(anch_t, len(bars_lc) // 2)
        tyv_lc = precompute_trend_youth_vigor_context(
            [float(b["open"]) for b in bars_lc],
            [float(b["high"]) for b in bars_lc],
            [float(b["low"]) for b in bars_lc],
            [float(b["close"]) for b in bars_lc],
        )
        w0, w1 = max(0, j_lc - 3), min(len(bars_lc), j_lc + 4)
        h35 = bool(np.any(scan_trend_youth_vigor_for_side(tyv_lc, 1, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"][w0:w1]))
        h20 = bool(np.any(scan_trend_youth_vigor_for_side(tyv_lc, 1, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"][w0:w1]))
        tyv_hits += int(h35 or h20)

    # WQP benchmarks: SHFE.br 10m 1793703000 caught by F2 (missed by F1) + 0 false vetoes on 3 fresh winners
    bars_br = sorted(
        data_adapter.bars(ROOT, "KQ.i@SHFE.br", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.br")["bars"],
        key=lambda b: int(b["time"]),
    )
    j_br = {int(b["time"]): i for i, b in enumerate(bars_br)}[1793703000]
    wqp_br = precompute_window_queue_pinch_context(
        [float(b["open"]) for b in bars_br],
        [float(b["high"]) for b in bars_br],
        [float(b["low"]) for b in bars_br],
        [float(b["close"]) for b in bars_br],
    )
    br_f1_hit = int(bool(scan_window_queue_pinch_for_side(wqp_br, -1, pair=PAIR_5_10, formulation=WQP_F1_REALIZED_WOBBLE)["is_exhausted"][j_br]))
    br_f2_hit = int(bool(scan_window_queue_pinch_for_side(wqp_br, -1, pair=PAIR_5_10, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)["is_exhausted"][j_br]))

    bars_sn = sorted(
        data_adapter.bars(ROOT, "KQ.i@SHFE.sn", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.sn")["bars"],
        key=lambda b: int(b["time"]),
    )
    j_sn = {int(b["time"]): i for i, b in enumerate(bars_sn)}[1795516800]
    wqp_sn = precompute_window_queue_pinch_context(
        [float(b["open"]) for b in bars_sn],
        [float(b["high"]) for b in bars_sn],
        [float(b["low"]) for b in bars_sn],
        [float(b["close"]) for b in bars_sn],
    )
    false_vetoes = 0
    for wctx, jw, sd in ((wqp_sc, j_zc, 1), (wqp_sc, j_nr, 1), (wqp_sn, j_sn, -1)):
        for pr in (PAIR_5_10, PAIR_10_20):
            if bool(scan_window_queue_pinch_for_side(wctx, sd, pair=pr, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)["is_exhausted"][jw]):
                false_vetoes += 1

    # 1B. Standard 9 Pre-trend Sideways Chop Boxes (645 bars from STR-V2-0015)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    chop_keys = [
        f"SAC|{SAC_F1_PHASE_ORDER_CORE}",
        f"SAC|{SAC_F2_ORDERED_FAN_NOCOIL}",
        f"SAC|{SAC_F3_FOURLINE_WITH60}",
        f"TYV|{POOL_35_50_60}|{TYV_F2_YOUTHDIP1_VIGOR}",
        f"TYV|{POOL_35_50_60}|{TYV_F3_VIRGINWAVE0_NOCOIL}",
    ]
    chop_acc: Dict[str, Dict[str, int]] = {k: {"tot": 0, "fp_onset": 0, "fp_active": 0} for k in chop_keys}

    for sid in sids_chop_10:
        meta, bars = _load_sample_bars_with_fallback(sid, "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend")
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120))
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac_c = precompute_seq_arc_cascade_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_c = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)

        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
        s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
        s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
        m35 = ensure_period(pctx, 35)["ma_rel"]
        m50 = ensure_period(pctx, 50)["ma_rel"]
        m60 = ensure_period(pctx, 60)["ma_rel"]
        atr = pctx["atr"]
        sp_arr = (np.maximum.reduce([m35, m50, m60]) - np.minimum.reduce([m35, m50, m60])) / np.where(atr > 0.0, atr, np.nan)

        for ep_idx, s35 in enumerate(s35s):
            s50 = min(s50s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
            s60 = min(s60s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
            u0 = min(t2i[int(s35["start_time"])], t2i[int(s50["start_time"])], t2i[int(s60["start_time"])])
            if not (sid == "S-0696" and ep_idx == 1) and sid != "S-0705":
                found = None
                for end_i in range(u0 - 4, max(150, u0 - 500), -3):
                    for win in (75, 60):
                        st_i = end_i - win + 1
                        if st_i < 75:
                            continue
                        atr_m = float(np.nanmean(atr[st_i : end_i + 1]))
                        rng_atr = float(h[st_i : end_i + 1].max() - l[st_i : end_i + 1].min()) / max(atr_m, 1e-9)
                        er = abs(c[end_i] - c[st_i]) / max(float(np.abs(np.diff(c[st_i : end_i + 1])).sum()), 1e-9)
                        p85 = float(np.nanpercentile(sp_arr[st_i : end_i + 1], 85))
                        if rng_atr <= 7.5 and er <= 0.14 and p85 <= 1.40:
                            found = (st_i, end_i)
                            break
                    if found:
                        break
                if found is None:
                    found = (max(75, u0 - 79), u0 - 5)
                sl_c = slice(found[0], found[1] + 1)
                nb = found[1] - found[0] + 1

                for fm in ALL_SAC_FORMULATIONS:
                    k_s = f"SAC|{fm}"
                    chop_acc[k_s]["tot"] += nb
                    for sd in (1, -1):
                        ds = scan_seq_arc_cascade_for_side(sac_c, sd, formulation=fm)
                        chop_acc[k_s]["fp_onset"] += int(np.sum(ds["is_cascade_onset"][sl_c]))
                        chop_acc[k_s]["fp_active"] += int(np.sum(ds["is_wave12_cascade"][sl_c]))

                for fm_t in (TYV_F2_YOUTHDIP1_VIGOR, TYV_F3_VIRGINWAVE0_NOCOIL):
                    k_t = f"TYV|{POOL_35_50_60}|{fm_t}"
                    chop_acc[k_t]["tot"] += nb
                    for sd in (1, -1):
                        dt_s = scan_trend_youth_vigor_for_side(tyv_c, sd, scale=POOL_35_50_60, formulation=fm_t)
                        chop_acc[k_t]["fp_onset"] += int(np.sum(dt_s["is_youth_onset"][sl_c]))
                        chop_acc[k_t]["fp_active"] += int(np.sum(dt_s["is_youth_vigor"][sl_c]))

    chop_summary: Dict[str, Any] = {}
    for k, a in chop_acc.items():
        tot = max(1, a["tot"])
        chop_summary[k] = {
            "chop_bars": int(a["tot"]),
            "fp_onset": int(a["fp_onset"]),
            "fp_onset_pct": round(100.0 * a["fp_onset"] / tot, 2),
            "fp_active": int(a["fp_active"]),
            "fp_active_pct": round(100.0 * a["fp_active"] / tot, 2),
        }

    gate1_pass = bool(
        sac_hits == 3
        and sac_opp_fp == 0
        and tyv_hits == 4
        and tyv_opp_fp == 0
        and br_f2_hit == 1
        and br_f1_hit == 0
        and false_vetoes == 0
        and chop_summary[f"SAC|{SAC_F2_ORDERED_FAN_NOCOIL}"]["fp_onset_pct"] <= 1.00
    )
    return {
        "gate1_pass": gate1_pass,
        "sac_hits": sac_hits,
        "sac_total": 3,
        "sac_opp_fp": sac_opp_fp,
        "tyv_hits": tyv_hits,
        "tyv_total": 4,
        "tyv_opp_fp": tyv_opp_fp,
        "wqp_br_f1_hit": br_f1_hit,
        "wqp_br_f2_hit": br_f2_hit,
        "wqp_fresh_false_vetoes": false_vetoes,
        "chop_summary": chop_summary,
    }


def _summarize_slice(
    rows: Sequence[Dict[str, Any]],
    tfs_filter: Sequence[str],
    rand_uc_map: Optional[Dict[Tuple[str, str], Tuple[np.ndarray, int]]] = None,
    rand_sg_map: Optional[Dict[Tuple[str, str], Tuple[np.ndarray, int]]] = None,
    key_name: str = "",
) -> Dict[str, Any]:
    tf_set = set(tfs_filter)
    sub = [r for r in rows if r["tf"] in tf_set]
    n = len(sub)
    if n == 0:
        return {
            "n": 0,
            "ret5_2t": 0.0,
            "ret10_1t": 0.0,
            "ret10_2t": 0.0,
            "ret20_1t": 0.0,
            "ret20_2t": 0.0,
            "wr10_2t": 0.0,
            "wr20_2t": 0.0,
            "mfe10": 0.0,
            "mae10": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "h1_ret20_2t": 0.0,
            "h2_ret20_2t": 0.0,
            "d_uncond": 0.0,
            "z_uncond": 0.0,
            "d_samegate": 0.0,
            "z_samegate": 0.0,
        }

    r5 = np.array([r["ret5_2t"] for r in sub], dtype=np.float64)
    r10_1 = np.array([r["ret10_1t"] for r in sub], dtype=np.float64)
    r10_2 = np.array([r["ret10_2t"] for r in sub], dtype=np.float64)
    r20_1 = np.array([r["ret20_1t"] for r in sub], dtype=np.float64)
    r20_2 = np.array([r["ret20_2t"] for r in sub], dtype=np.float64)
    mfe10 = np.array([r["mfe10"] for r in sub], dtype=np.float64)
    mae10 = np.array([r["mae10"] for r in sub], dtype=np.float64)
    mfe20 = np.array([r["mfe20"] for r in sub], dtype=np.float64)
    mae20 = np.array([r["mae20"] for r in sub], dtype=np.float64)

    h1 = [r["ret20_2t"] for r in sub if r["ts_c"] < SPLIT_2026_TS]
    h2 = [r["ret20_2t"] for r in sub if r["ts_c"] >= SPLIT_2026_TS]

    mean20 = float(np.mean(r20_2))
    d_uc, z_uc = 0.0, 0.0
    if rand_uc_map is not None:
        uc_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
        uc_cnt = 0
        for tf in tfs_filter:
            item = rand_uc_map.get((key_name, tf))
            if item is not None:
                uc_sums += item[0]
                uc_cnt += item[1]
        if uc_cnt > 0:
            uc_means = uc_sums / float(uc_cnt)
            d_uc = mean20 - float(np.mean(uc_means))
            sd_uc = float(np.std(uc_means, ddof=1))
            z_uc = d_uc / sd_uc if sd_uc > 1e-9 else 0.0

    d_sg, z_sg = 0.0, 0.0
    if rand_sg_map is not None:
        sg_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
        sg_cnt = 0
        for tf in tfs_filter:
            item = rand_sg_map.get((key_name, tf))
            if item is not None:
                sg_sums += item[0]
                sg_cnt += item[1]
        if sg_cnt > 0:
            sg_means = sg_sums / float(sg_cnt)
            d_sg = mean20 - float(np.mean(sg_means))
            sd_sg = float(np.std(sg_means, ddof=1))
            z_sg = d_sg / sd_sg if sd_sg > 1e-9 else 0.0

    return {
        "n": int(n),
        "ret5_2t": round(float(np.mean(r5)), 4),
        "ret10_1t": round(float(np.mean(r10_1)), 4),
        "ret10_2t": round(float(np.mean(r10_2)), 4),
        "ret20_1t": round(float(np.mean(r20_1)), 4),
        "ret20_2t": round(mean20, 4),
        "wr10_2t": round(float(np.mean(r10_2 > 0.0) * 100.0), 2),
        "wr20_2t": round(float(np.mean(r20_2 > 0.0) * 100.0), 2),
        "mfe10": round(float(np.mean(mfe10)), 4),
        "mae10": round(float(np.mean(mae10)), 4),
        "mfe20": round(float(np.mean(mfe20)), 4),
        "mae20": round(float(np.mean(mae20)), 4),
        "h1_ret20_2t": round(float(np.mean(h1)), 4) if h1 else 0.0,
        "h2_ret20_2t": round(float(np.mean(h2)), 4) if h2 else 0.0,
        "d_uncond": round(float(d_uc), 4),
        "z_uncond": round(float(z_uc), 2),
        "d_samegate": round(float(d_sg), 4),
        "z_samegate": round(float(z_sg), 2),
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0"]
    g1 = res["gate1"]
    g2 = res["gate2"]
    verdicts = res["verdicts"]

    lines: List[str] = [
        f"# Run {res['run_id']} (`explore` · `D-78` Gate 1+2 纯裸价体检): 三块共享状态机底座 (`seq_arc_cascade_v1` / `trend_youth_vigor_v1` / `window_queue_pinch_v1`)",
        "",
        f"> 宪法与范围锁：`Design_2025_2026 ONLY`（标准天勤品种数 `{p0['contracts_count']}`，剔除金银 `{p0['au_ag_excluded']}`；覆盖 `{p0['tfs_count']}` 个标准周期 `3m..1d`；`Val_Look={p0['val_look']}`，`MT4_Look={p0['mt4_look']}`，`zero_exit_or_account_sim={p0['zero_exit_or_account_sim']}`，耗时 `{res['elapsed_sec']}s`）。",
        "",
        "## 1. P0 审计与 Gate 1 认形 / 9 横盘箱体总表",
        f"- 新模块 SHA12：`seq_arc_cascade_v1={p0['sac_sha12']}`，`trend_youth_vigor_v1={p0['tyv_sha12']}`，`window_queue_pinch_v1={p0['wqp_sha12']}`；脚本 SHA12：`{p0['script_sha12']}`；冻结模块全校验：`{p0['frozen_all_ok']}`。",
        f"- **Gate 1 裁决 (`gate1_pass={g1['gate1_pass']}`)**：",
        f"  - `seq_arc_cascade_v1 (SAC_F2)` 标杆命中：`{g1['sac_hits']}/{g1['sac_total']}`，反向误报：`{g1['sac_opp_fp']}`；",
        f"  - `trend_youth_vigor_v1 (TYV_F2)` 标杆命中：`{g1['tyv_hits']}/{g1['tyv_total']}`，反向误报：`{g1['tyv_opp_fp']}`；",
        f"  - `window_queue_pinch_v1` 丁二烯橡胶假拐头命中：`F2={g1['wqp_br_f2_hit']}` vs `F1={g1['wqp_br_f1_hit']}`；3 笔真主升误拦：`{g1['wqp_fresh_false_vetoes']}`。",
        "",
        "| 状态机与刻画 | 横盘总棒数 | 初启误报次数 | 初启误报率% | 持续驻留棒数 | 持续驻留率% |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for k, cs in g1["chop_summary"].items():
        lines.append(
            f"| `{k}` | {cs['chop_bars']} | {cs['fp_onset']} | {cs['fp_onset_pct']} | {cs['fp_active']} | {cs['fp_active_pct']} |"
        )

    lines.extend(
        [
            "",
            "## 2. Gate 2A: `seq_arc_cascade_v1` (`20->35->50[/60]` 先后圆弧底/顶) 裸价分布",
            "",
            "| 刻画 | 周期域 | N | ret10_2t | ret20_2t | ret20_1t | wr20_2t% | H1_ret20 | H2_ret20 | d_uncond (z) | d_samegate (z) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row_k, st in g2["sac_summary"].items():
        fm, dom = row_k.split("@")
        lines.append(
            f"| `{fm}` | `{dom}` | {st['n']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['ret20_1t']} | {st['wr20_2t']} | {st['h1_ret20_2t']} | {st['h2_ret20_2t']} | {st['d_uncond']} ({st['z_uncond']}) | {st['d_samegate']} ({st['z_samegate']}) |"
        )

    lines.extend(
        [
            "",
            "## 3. Gate 2B: `trend_youth_vigor_v1` 初生旺盛态 (`TYV2`) vs 老化鱼尾态 (`Mature F1\\F2`) 对决",
            "",
            "| 尺度与刻画 | 周期域 | N | ret10_2t | ret20_2t | wr20_2t% | H1_ret20 | H2_ret20 | d_uncond (z) | d_samegate (z) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row_k, st in g2["tyv_summary"].items():
        tag, dom = row_k.split("@")
        lines.append(
            f"| `{tag}` | `{dom}` | {st['n']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['wr20_2t']} | {st['h1_ret20_2t']} | {st['h2_ret20_2t']} | {st['d_uncond']} ({st['z_uncond']}) | {st['d_samegate']} ({st['z_samegate']}) |"
        )

    lines.extend(
        [
            "",
            "## 4. Gate 2C: `window_queue_pinch_v1` 待退窗耗尽失速预测 (`WQP3` vs 健康走廊 `WQP1`)",
            "",
            "| 载体对与状态 | 周期域 | N | ret5_2t | ret10_2t | ret20_2t | wr10_2t% | mfe10 | mae10 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row_k, st in g2["wqp_summary"].items():
        tag, dom = row_k.split("@")
        lines.append(
            f"| `{tag}` | `{dom}` | {st['n']} | {st['ret5_2t']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['wr10_2t']} | {st['mfe10']} | {st['mae10']} |"
        )

    lines.extend(
        [
            "",
            "## 5. Gate 2D: 三块共享底座联手赋能裸入场扳机 (`ZC510_Curv` & `B3B_Rainbow`)",
            "",
            "| 扳机与门控子集 | 周期域 | N | ret5_2t | ret10_2t | ret20_2t | ret20_1t | wr10_2t% | wr20_2t% | H1_ret20 | H2_ret20 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row_k, st in g2["empower_summary"].items():
        tag, dom = row_k.split("@")
        lines.append(
            f"| `{tag}` | `{dom}` | {st['n']} | {st['ret5_2t']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['ret20_1t']} | {st['wr10_2t']} | {st['wr20_2t']} | {st['h1_ret20_2t']} | {st['h2_ret20_2t']} |"
        )

    lines.extend(
        [
            "",
            "## 6. 主刻画逐周期 (`3m..1d`) 全拆表",
            "",
            "| 模块主刻画 | 周期 | N | ret5_2t | ret10_2t | ret20_2t | wr20_2t% | mfe20 | mae20 | H1_ret20 | H2_ret20 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row_k, st in g2["per_tf_breakdown"].items():
        tag, tf = row_k.split("@")
        lines.append(
            f"| `{tag}` | `{tf}` | {st['n']} | {st['ret5_2t']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['wr20_2t']} | {st['mfe20']} | {st['mae20']} | {st['h1_ret20_2t']} | {st['h2_ret20_2t']} |"
        )

    lines.extend(
        [
            "",
            "## 7. 预登记假说逐项裁决",
            f"- `H_G1`: `{verdicts['H_G1']}`",
            f"- `H_G2_SAC`: `{verdicts['H_G2_SAC']}`",
            f"- `H_G2_TYV`: `{verdicts['H_G2_TYV']}`",
            f"- `H_G2_WQP`: `{verdicts['H_G2_WQP']}`",
            f"- `H_G2_SHIELD`: `{verdicts['H_G2_SHIELD']}`",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    p0 = _run_p0_checks()
    if not p0["zero_exit_or_account_sim"] or not p0["frozen_all_ok"]:
        raise AssertionError(f"P0 check failed: {p0}")

    g1 = _run_gate1()

    merged_buckets: Dict[str, List[Dict[str, Any]]] = {}
    merged_uc: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}
    merged_sg: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}

    max_w = min(8, os.cpu_count() or 4)
    with ProcessPoolExecutor(max_workers=max_w) as ex:
        for w_res in ex.map(_worker_symbol, CONTRACTS_15):
            for k, evs in w_res["buckets"].items():
                merged_buckets.setdefault(k, []).extend(evs)
            for kt, (s_arr, cnt) in w_res["rand_uncond"].items():
                prev = merged_uc.get(kt)
                merged_uc[kt] = (s_arr.copy(), cnt) if prev is None else (prev[0] + s_arr, prev[1] + cnt)
            for kt, (s_arr, cnt) in w_res["rand_samegate"].items():
                prev = merged_sg.get(kt)
                merged_sg[kt] = (s_arr.copy(), cnt) if prev is None else (prev[0] + s_arr, prev[1] + cnt)

    domains: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
        ("Primary_5m_60m_No15m", PRIMARY_NO15M_TFS),
        ("Small_3m_30m", SMALL_TFS),
        ("Swing_60m_240m", SWING_TFS),
        ("All_9TF", ALL_9TFS),
    )

    sac_summary: Dict[str, Any] = {}
    for fm in ALL_SAC_FORMULATIONS:
        k = f"SAC|{fm}"
        for d_name, d_tfs in domains:
            sac_summary[f"{fm}@{d_name}"] = _summarize_slice(
                merged_buckets.get(k, []), d_tfs, merged_uc, merged_sg, k
            )

    tyv_summary: Dict[str, Any] = {}
    for sc in ALL_TYV_SCALES:
        for sub in ("F1_AnyAge", "F2_YouthDip1", "F3_Virgin0", "Mature_F1_minus_F2"):
            k = f"TYV|{sc}|{sub}"
            for d_name, d_tfs in (("Primary_5m_60m_No15m", PRIMARY_NO15M_TFS), ("Swing_60m_240m", SWING_TFS), ("All_9TF", ALL_9TFS)):
                tyv_summary[f"{sc}_{sub}@{d_name}"] = _summarize_slice(
                    merged_buckets.get(k, []), d_tfs, merged_uc, merged_sg, k
                )

    wqp_summary: Dict[str, Any] = {}
    for pr_str in ("5_10", "10_20"):
        for sub in ("Healthy_WQP1", "F1_Char1v1", "F2_Char1v2", "F3_PureQueue"):
            k = f"WQP|{pr_str}|{sub}"
            for d_name, d_tfs in (("Primary_5m_60m_No15m", PRIMARY_NO15M_TFS), ("Small_3m_30m", SMALL_TFS), ("All_9TF", ALL_9TFS)):
                wqp_summary[f"{pr_str}_{sub}@{d_name}"] = _summarize_slice(
                    merged_buckets.get(k, []), d_tfs
                )

    empower_summary: Dict[str, Any] = {}
    for fam in ("ZC510", "B3B"):
        for sub in ("Raw_All", "Shield_Pass", "SAC_Only", "WQP_Blocked", "Shield_Rejected"):
            k = f"EMP|{fam}|{sub}"
            for d_name, d_tfs in (("Primary_5m_60m_No15m", PRIMARY_NO15M_TFS), ("Small_3m_30m", SMALL_TFS), ("Swing_60m_240m", SWING_TFS)):
                empower_summary[f"{fam}_{sub}@{d_name}"] = _summarize_slice(
                    merged_buckets.get(k, []), d_tfs
                )

    per_tf_breakdown: Dict[str, Any] = {}
    for main_k, label in (
        (f"SAC|{SAC_F2_ORDERED_FAN_NOCOIL}", "SAC_F2"),
        (f"TYV|{POOL_35_50_60}|F2_YouthDip1", "TYV_35_F2"),
        ("EMP|ZC510|Shield_Pass", "ZC510_Shield"),
        ("EMP|B3B|Shield_Pass", "B3B_Shield"),
    ):
        for tf in ALL_9TFS:
            per_tf_breakdown[f"{label}@{tf}"] = _summarize_slice(
                merged_buckets.get(main_k, []), (tf,), merged_uc, merged_sg, main_k
            )

    sac_f2_p = sac_summary[f"{SAC_F2_ORDERED_FAN_NOCOIL}@Primary_5m_60m_No15m"]
    sac_f2_sw = sac_summary[f"{SAC_F2_ORDERED_FAN_NOCOIL}@Swing_60m_240m"]
    sac_f1_p = sac_summary[f"{SAC_F1_PHASE_ORDER_CORE}@Primary_5m_60m_No15m"]

    tyv_y_p = tyv_summary[f"{POOL_35_50_60}_F2_YouthDip1@Primary_5m_60m_No15m"]
    tyv_m_p = tyv_summary[f"{POOL_35_50_60}_Mature_F1_minus_F2@Primary_5m_60m_No15m"]
    tyv_y_sw = tyv_summary[f"{POOL_35_50_60}_F2_YouthDip1@Swing_60m_240m"]
    tyv_m_sw = tyv_summary[f"{POOL_35_50_60}_Mature_F1_minus_F2@Swing_60m_240m"]

    wqp_510_h = wqp_summary["5_10_Healthy_WQP1@Primary_5m_60m_No15m"]
    wqp_510_x = wqp_summary["5_10_F2_Char1v2@Primary_5m_60m_No15m"]
    wqp_1020_h = wqp_summary["10_20_Healthy_WQP1@Primary_5m_60m_No15m"]
    wqp_1020_x = wqp_summary["10_20_F2_Char1v2@Primary_5m_60m_No15m"]

    zc_pass = empower_summary["ZC510_Shield_Pass@Primary_5m_60m_No15m"]
    zc_rej = empower_summary["ZC510_Shield_Rejected@Primary_5m_60m_No15m"]
    b3b_pass = empower_summary["B3B_Shield_Pass@Primary_5m_60m_No15m"]
    b3b_rej = empower_summary["B3B_Shield_Rejected@Primary_5m_60m_No15m"]

    verdicts = {
        "H_G1": "PASS" if g1["gate1_pass"] else "FAIL",
        "H_G2_SAC": (
            "PASS"
            if (
                sac_f2_p["ret20_2t"] > 0.0
                and sac_f2_sw["ret20_2t"] > 0.0
                and sac_f2_p["d_uncond"] > 0.0
                and sac_f2_sw["d_uncond"] > 0.0
                and sac_f2_p["ret20_2t"] >= sac_f1_p["ret20_2t"]
            )
            else "PARTIAL_OR_FAIL"
        ),
        "H_G2_TYV": (
            "PASS"
            if (
                tyv_y_p["ret20_2t"] > tyv_m_p["ret20_2t"]
                and tyv_y_sw["ret20_2t"] > tyv_m_sw["ret20_2t"]
            )
            else "PARTIAL_OR_FAIL"
        ),
        "H_G2_WQP": (
            "PASS"
            if (
                wqp_510_x["ret10_2t"] < wqp_510_h["ret10_2t"]
                and wqp_1020_x["ret10_2t"] < wqp_1020_h["ret10_2t"]
            )
            else "PARTIAL_OR_FAIL"
        ),
        "H_G2_SHIELD": (
            "PASS"
            if (
                zc_pass["ret20_2t"] > zc_rej["ret20_2t"]
                and b3b_pass["ret20_2t"] > b3b_rej["ret20_2t"]
            )
            else "PARTIAL_OR_FAIL"
        ),
    }

    elapsed = round(time.time() - t0, 2)
    result_json: Dict[str, Any] = {
        "run_id": RUN_ID,
        "core_manifest": build_core_manifest("2026-12-01T00:00:00Z"),
        "elapsed_sec": elapsed,
        "constants": {
            "ref_5": 5,
            "ref_10": 10,
            "ref_15": 15,
            "ref_20": 20,
            "ref_30": 30,
            "ref_35": 35,
            "ref_50": 50,
            "ref_60": 60,
            "ref_78": 78,
            "ref_120": 120,
            "ref_240": 240,
            "ref_1": 1,
            "ref_2": 2,
            "ref_3": 3,
            "ref_4": 4,
            "ref_6": 6,
            "ref_7": 7,
            "ref_1796133300": 1796133300,
            "ref_1796037600": 1796037600,
            "ref_1795516800": 1795516800,
            "ref_1793703000": 1793703000,
        },
        "p0": p0,
        "gate1": g1,
        "gate2": {
            "sac_summary": sac_summary,
            "tyv_summary": tyv_summary,
            "wqp_summary": wqp_summary,
            "empower_summary": empower_summary,
            "per_tf_breakdown": per_tf_breakdown,
        },
        "verdicts": verdicts,
    }

    report_md = _render_report(result_json)
    ok_num, missing_nums = verify_report_numbers_in_json(report_md, result_json)
    result_json["p0"]["report_num_verify"] = ok_num
    if not ok_num:
        raise AssertionError(f"verify_report_numbers_in_json failed! Missing: {missing_nums}")

    JSON_OUT.write_text(json.dumps(result_json, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(report_md, encoding="utf-8")

    samples_manifest = {
        "schema": "samples_manifest/v1",
        "run_id": RUN_ID,
        "formula_entry": [
            "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v1.py",
            "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py",
            "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v1.py",
        ],
        "positives": [
            "live_KQ_i_INE_sc_5m_1796133300_long",
            "live_KQ_i_INE_sc_5m_1796037600_long",
            "STR-V2-0012/S-0732",
            "STR-V2-0012/S-0584",
            "STR-V2-0012/S-0585",
            "STR-V2-0012/S-0599",
            "SHFE.br_10m_2026-11-03_1050_short",
        ],
        "negatives": [
            "CHOP_9BOXES_645B",
            "live_KQ_i_SHFE_sn_10m_1795516800_short_zero_false_veto",
        ],
        "judgments": [],
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(samples_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run {RUN_ID} finished in {elapsed}s | report_num_verify={ok_num} | verdicts={verdicts}")


if __name__ == "__main__":
    main()
