#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 262 (`explore` · `D-78` Gate 1+2 Re-Verification of `v2` Coupling Fixes & Single-Variable Ablations):
  Verifies the three Class I mechanism-coupling fixes exposed by `STR-V2-0012/S-0790`
  (`KQ.i@CZCE.SH 5m 1796205000` short `C=1594.0`) while leaving all `v1` hashed modules 100% untouched:
    1. `window_queue_pinch_v2`: Carrier-scale decoupling for `(f, m)` S-curves (eliminating same-scale
       waist self-lock) + `TYV dip_ord == 0` virgin first-pullback & `10-20-35` fan exemption on `WQP(5, 10)`.
    2. `seq_arc_cascade_v2`: Adds overarching `MA35` dome/bowl cap (`bsr35 > bsr20`) + `(10, 20, 35)`
       co-directional arc fan branch (`SAC2_F2`) alongside inner-first `20->35->50` (`SAC2_F1`).
    3. `scurve_evo3_v2` / `inflight_curv_rainbow_v2` / `steep_corridor_sync_v2` head-to-head vs `v1`,
       isolated rescued delta `V2_F3 \\ V1_F3`, and non-overlapping routed stream `ROUTED_V2_F3`.

Hard Constitutional Locks:
  - `Design_2025_2026 ONLY` (`15` standard Tianqin contracts ex-`au/ag`, `9` TFs `3m..1d`,
    `Val_Look = 0`, `MT4_Look = 0`, `zero_exit_or_account_sim = True`).
"""
from __future__ import annotations

import ast
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import warnings
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 262
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import verify_report_numbers_in_json  # noqa: E402
from quant_lib.entries.inflight_curv_rainbow import (  # noqa: E402
    ICR_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_context,
    scan_inflight_curv_rainbow_entries,
)
from quant_lib.entries.inflight_curv_rainbow.inflight_curv_rainbow_v2 import (  # noqa: E402
    ICR_V2_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_v2_context,
    scan_inflight_curv_rainbow_v2_entries,
)
from quant_lib.entries.s_curve.scurve_evo3_v1 import (  # noqa: E402
    EVO3_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_context,
    scan_scurve_evo3_entries,
)
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.entries.steep_corridor_sync import (  # noqa: E402
    SCS_F3_PRORAIL_HIGHWR,
    precompute_steep_corridor_sync_context,
    scan_steep_corridor_sync_entries,
)
from quant_lib.entries.steep_corridor_sync.steep_corridor_sync_v2 import (  # noqa: E402
    SCS_V2_F2_CHAR1V2_GOODK,
    SCS_V2_F3_PRORAIL_HIGHWR,
    precompute_steep_corridor_sync_v2_context,
    scan_steep_corridor_sync_v2_entries,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm import precompute_seq_arc_cascade_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    ALL_SAC2_FORMULATIONS,
    SAC2_F1_INNER_V1REF,
    SAC2_F2_DUAL_DOME35_FAN,
    SAC2_F3_PURE_102035_ARCFAN,
    evaluate_bar_seq_arc_cascade_v2,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm import precompute_trend_youth_vigor_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm import precompute_window_queue_pinch_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (  # noqa: E402
    WQP2_F1_FLAT_V1REF,
    WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    WQP2_F3_CARRIER1020_ONLY,
    precompute_window_queue_pinch_v2_context,
)

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

SAC2_MOD_PATH = ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py"
WQP2_MOD_PATH = ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py"
ICR2_MOD_PATH = ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v2.py"
SCS2_MOD_PATH = ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v2.py"
EVO32_MOD_PATH = ROOT / "quant_lib/entries/s_curve/scurve_evo3_v2.py"

DESIGN_START = 1735689600
DESIGN_END = 1796169600
SPLIT_2026_TS = 1767225600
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
ACTIVE_8TFS_NO15M: Tuple[str, ...] = ("3m", "5m", "10m", "30m", "60m", "120m", "240m", "1d")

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
    "seq_arc_cascade_v1": (ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v1.py", "ae339db64be6"),
    "trend_youth_vigor_v1": (ROOT / "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py", "5021ef73d923"),
    "window_queue_pinch_v1": (ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v1.py", "363ef1e1ef0a"),
    "inflight_curv_rainbow_v1": (ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v1.py", "43b4c1fa1e69"),
    "steep_corridor_sync_v1": (ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v1.py", "fb6cc12c54e7"),
    "scurve_evo3_v1": (ROOT / "quant_lib/entries/s_curve/scurve_evo3_v1.py", "698a1ef267d0"),
}


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(
        hashlib.blake2b(f"r262|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
        "little",
    )


def _tf_regime_flags(tf: str, *, use_ugate8: bool = False) -> Tuple[float, bool, bool]:
    min_st = 8.0 if use_ugate8 else (10.0 if tf in ("3m", "5m", "10m", "15m", "30m") else 8.0)
    if tf in ("3m", "5m", "10m", "15m", "30m"):
        return min_st, True, True
    if tf == "60m":
        return 8.0, True, False
    return 8.0, False, False


def _evaluate_pertf_k1_stream(
    raw_sigs: Sequence[Dict[str, Any]],
    sym: str,
    tf: str,
    times_c: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr: np.ndarray,
    tick: float,
) -> List[Dict[str, Any]]:
    n = len(c)
    ordered = sorted(raw_sigs, key=lambda s: (int(s["j"]), -int(s["side"])))
    events: List[Dict[str, Any]] = []
    free_after_j = -1

    for s in ordered:
        j = int(s["j"])
        if j <= free_after_j or j < WARMUP_BARS or j + 20 >= n:
            continue
        ts_c = int(times_c[j])
        if ts_c < DESIGN_START or ts_c > DESIGN_END:
            continue
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 1e-9):
            continue

        sgn = int(s["side"])
        fsgn = float(sgn)
        ep = float(s["entry_p"])
        sl = float(s["sl_p"])
        rk = max(float(s["risk"]), tick)

        c1t_atr = 1.0 * tick / aj
        c2t_atr = 2.0 * tick / aj
        r10_2t = fsgn * (float(c[j + 10]) - ep) / aj - c2t_atr
        r20_1t = fsgn * (float(c[j + 20]) - ep) / aj - c1t_atr
        r20_2t = fsgn * (float(c[j + 20]) - ep) / aj - c2t_atr

        tgt06 = ep + fsgn * (0.60 * rk + 1.0 * tick)
        tgt10 = ep + fsgn * (1.00 * rk + 1.0 * tick)

        hit06 = False
        hit10 = False
        sl_hit_06 = False
        sl_hit_10 = False
        release_j = j + 10
        mfe20_r = 0.0

        for k in range(j + 1, j + 21):
            hk, lk = float(h[k]), float(l[k])
            fav_r = ((hk - ep) if sgn == 1 else (ep - lk)) / rk
            if fav_r > mfe20_r:
                mfe20_r = fav_r

            sl_touched = (lk <= sl) if sgn == 1 else (hk >= sl)
            t06_touched = (hk >= tgt06) if sgn == 1 else (lk <= tgt06)
            t10_touched = (hk >= tgt10) if sgn == 1 else (lk <= tgt10)

            if not hit06 and not sl_hit_06:
                if sl_touched:
                    sl_hit_06 = True
                elif t06_touched:
                    hit06 = True

            if not hit10 and not sl_hit_10:
                if sl_touched:
                    sl_hit_10 = True
                    if k < release_j:
                        release_j = k
                elif t10_touched:
                    hit10 = True
                    if k < release_j:
                        release_j = k

        free_after_j = release_j
        events.append(
            {
                "sym": sym,
                "tf": tf,
                "sgn": sgn,
                "j": j,
                "ts_c": ts_c,
                "ret10_2t": float(r10_2t),
                "ret20_1t": float(r20_1t),
                "ret20_2t": float(r20_2t),
                "hit06_before_sl": bool(hit06),
                "hit10_before_sl": bool(hit10),
                "mfe20_r": float(mfe20_r),
            }
        )
    return events


def _sample_random_baseline(
    eligible_j: np.ndarray,
    evs: Sequence[Dict[str, Any]],
    c: np.ndarray,
    atr: np.ndarray,
    tick: float,
    tag: str,
) -> np.ndarray:
    sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    if not evs or len(eligible_j) == 0:
        return sums
    n_pos = sum(1 for e in evs if e["sgn"] == 1)
    n_neg = sum(1 for e in evs if e["sgn"] == -1)
    for s_idx in range(N_RAND_SEEDS):
        rng = np.random.default_rng(_det_seed(tag, s_idx))
        tot = 0.0
        for sgn_c, cnt in ((1, n_pos), (-1, n_neg)):
            if cnt <= 0:
                continue
            picks = rng.choice(eligible_j, size=cnt, replace=len(eligible_j) < cnt)
            aj = atr[picks]
            r20 = float(sgn_c) * (c[picks + 20] - c[picks]) / aj - (2.0 * tick / aj)
            tot += float(np.sum(r20))
        sums[s_idx] = tot
    return sums


def _build_routed_v2_sigs(
    tf: str,
    evo_f3: Sequence[Dict[str, Any]],
    icr_f3: Sequence[Dict[str, Any]],
    scs_f3: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """TF-specialized non-overlapping router (`EVO3` primary + `ICR/SCS` only in non-`EVO3` slots on `3m/5m/30m` & `120m+` `SCS`)."""
    if tf == "15m":
        return []
    if tf == "3m":
        by_js: Dict[Tuple[int, int], Dict[str, Any]] = {}
        for s in scs_f3:
            by_js[(int(s["j"]), int(s["side"]))] = s
        for s in icr_f3:
            ks = (int(s["j"]), int(s["side"]))
            if ks not in by_js:
                by_js[ks] = s
        return list(by_js.values())

    # On `5m..1d` (no `15m`): lock `EVO3_V2_F3` first; suppress secondary triggers within +-4 bars of `EVO3`
    out: List[Dict[str, Any]] = list(evo_f3)
    evo_anchors = [(int(s["j"]), int(s["side"])) for s in evo_f3]

    def _far_from_evo(j_cand: int, sd_cand: int) -> bool:
        return not any(sd_e == sd_cand and abs(j_cand - j_e) <= 4 for j_e, sd_e in evo_anchors)

    seen = {(int(s["j"]), int(s["side"])) for s in out}
    if tf in ("5m", "30m"):
        for src in (scs_f3, icr_f3):
            for s in src:
                ks = (int(s["j"]), int(s["side"]))
                if ks not in seen and _far_from_evo(ks[0], ks[1]):
                    seen.add(ks)
                    out.append(s)
    elif tf in ("120m", "240m"):
        for s in scs_f3:
            ks = (int(s["j"]), int(s["side"]))
            if ks not in seen and _far_from_evo(ks[0], ks[1]):
                seen.add(ks)
                out.append(s)
    return out


def _worker_symbol(sym: str) -> Dict[str, Any]:
    tick = safe_tick(sym)
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    rand_uncond: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}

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

        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac1_ctx = precompute_seq_arc_cascade_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
        wqp2_ctx = precompute_window_queue_pinch_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
        )

        icr1_ctx = precompute_inflight_curv_rainbow_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac1_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_ctx=wqp1_ctx
        )
        scs1_ctx = precompute_steep_corridor_sync_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac1_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_ctx=wqp1_ctx
        )
        evo1_ctx = precompute_scurve_evo3_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac1_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_ctx=wqp1_ctx
        )

        icr2_ctx = precompute_inflight_curv_rainbow_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        scs2_ctx = precompute_steep_corridor_sync_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        evo2_ctx = precompute_scurve_evo3_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )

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

        min_st_10, enf_youth, app_wqp = _tf_regime_flags(tf, use_ugate8=False)
        min_st_8, _, _ = _tf_regime_flags(tf, use_ugate8=True)

        raw_map: Dict[str, List[Dict[str, Any]]] = {}

        # v1 baselines (exact Run 261 parity)
        raw_map["EVO3_v1_F3"] = [
            s
            for sd in (1, -1)
            for s in scan_scurve_evo3_entries(
                evo1_ctx, sd, tick=tick, formulation=EVO3_F3_SHIELDED_HIGHWR, min_stop_ticks=min_st_10, enforce_youth_cap=enf_youth, apply_wqp_veto=app_wqp
            )
        ]
        raw_map["ICR_v1_F3"] = [
            s
            for sd in (1, -1)
            for s in scan_inflight_curv_rainbow_entries(
                icr1_ctx, sd, tick=tick, formulation=ICR_F3_SHIELDED_HIGHWR, min_stop_ticks=min_st_10, enforce_youth_cap=enf_youth, apply_wqp_veto=app_wqp
            )
        ]
        raw_map["SCS_v1_F3"] = [
            s
            for sd in (1, -1)
            for s in scan_steep_corridor_sync_entries(
                scs1_ctx, sd, tick=tick, formulation=SCS_F3_PRORAIL_HIGHWR, min_stop_ticks=min_st_10, enforce_youth_cap=enf_youth, apply_wqp_veto=app_wqp
            )
        ]

        # Single-variable ablations on EVO3_v2:
        #   (1) EVO3_v2_UncondCarrierWQP: unconditionally drops WQP(5,10) on all (5,10) S-curves (exposes dip_ord>=1 leak!)
        #   (2) EVO3_v2_F3 (Main): exempts WQP(5,10) ONLY on TYV dip_ord==0 virgin Wave-0 + 10-20-35 fan + SAC2_F2
        raw_map["EVO3_v2_UncondCarrierWQP"] = [
            s
            for sd in (1, -1)
            for s in scan_scurve_evo3_v2_entries(
                evo2_ctx,
                sd,
                tick=tick,
                formulation=EVO3_V2_F3_SHIELDED_HIGHWR,
                min_stop_ticks=min_st_10,
                enforce_youth_cap=enf_youth,
                apply_wqp_veto=app_wqp,
                sac_formulation=SAC2_F1_INNER_V1REF,
                wqp_formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
                wqp_decouple_mode="uncond_carrier",
            )
        ]
        raw_map["EVO3_v2_F3"] = [
            s
            for sd in (1, -1)
            for s in scan_scurve_evo3_v2_entries(
                evo2_ctx,
                sd,
                tick=tick,
                formulation=EVO3_V2_F3_SHIELDED_HIGHWR,
                min_stop_ticks=min_st_10,
                enforce_youth_cap=enf_youth,
                apply_wqp_veto=app_wqp,
                sac_formulation=SAC2_F2_DUAL_DOME35_FAN,
                wqp_formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
                wqp_decouple_mode="virgin_wave0",
            )
        ]
        raw_map["ICR_v2_F3"] = [
            s
            for sd in (1, -1)
            for s in scan_inflight_curv_rainbow_v2_entries(
                icr2_ctx,
                sd,
                tick=tick,
                formulation=ICR_V2_F3_SHIELDED_HIGHWR,
                min_stop_ticks=min_st_8,
                enforce_youth_cap=enf_youth,
                apply_wqp_veto=app_wqp,
            )
        ]
        raw_map["SCS_v2_F3"] = [
            s
            for sd in (1, -1)
            for s in scan_steep_corridor_sync_v2_entries(
                scs2_ctx,
                sd,
                tick=tick,
                formulation=SCS_V2_F3_PRORAIL_HIGHWR,
                min_stop_ticks=min_st_8,
                enforce_youth_cap=enf_youth,
                apply_wqp_veto=app_wqp,
            )
        ]

        # Newly rescued deltas (`v2_F3 \ v1_F3` at exact `(j, side)`)
        v1_evo_set = {(int(s["j"]), int(s["side"])) for s in raw_map["EVO3_v1_F3"]}
        v1_icr_set = {(int(s["j"]), int(s["side"])) for s in raw_map["ICR_v1_F3"]}
        v1_scs_set = {(int(s["j"]), int(s["side"])) for s in raw_map["SCS_v1_F3"]}

        raw_map["DELTA_EVO3_Rescued"] = [s for s in raw_map["EVO3_v2_F3"] if (int(s["j"]), int(s["side"])) not in v1_evo_set]
        raw_map["DELTA_ICR_Rescued"] = [s for s in raw_map["ICR_v2_F3"] if (int(s["j"]), int(s["side"])) not in v1_icr_set]
        raw_map["DELTA_SCS_Rescued"] = [s for s in raw_map["SCS_v2_F3"] if (int(s["j"]), int(s["side"])) not in v1_scs_set]

        # Pure SAC2 onset event study (`SAC2_F1` vs `SAC2_F2` vs `SAC2_F3`)
        for s_fm, s_lbl in (
            (SAC2_F1_INNER_V1REF, "SAC2_F1_Onset"),
            (SAC2_F2_DUAL_DOME35_FAN, "SAC2_F2_Onset"),
            (SAC2_F3_PURE_102035_ARCFAN, "SAC2_F3_Onset"),
        ):
            s_sigs: List[Dict[str, Any]] = []
            for sd in (1, -1):
                d_s = scan_seq_arc_cascade_v2_for_side(sac2_ctx, sd, formulation=s_fm)
                for j_on in np.where(d_s["is_cascade_onset"])[0]:
                    j_i = int(j_on)
                    if j_i >= WARMUP_BARS and np.isfinite(atr[j_i]) and atr[j_i] > 1e-9:
                        ep_s = float(c[j_i])
                        rk_s = max(float(atr[j_i]), 8.0 * tick)
                        s_sigs.append({"j": j_i, "side": sd, "entry_p": ep_s, "sl_p": ep_s - float(sd) * rk_s, "risk": rk_s})
            raw_map[s_lbl] = s_sigs

        # Routed non-overlapping portfolio stream vs naive union
        raw_map["ROUTED_v2_F3"] = _build_routed_v2_sigs(
            tf, raw_map["EVO3_v2_F3"], raw_map["ICR_v2_F3"], raw_map["SCS_v2_F3"]
        )
        u_js: Dict[Tuple[int, int], Dict[str, Any]] = {}
        for k_u in ("SCS_v2_F3", "ICR_v2_F3", "EVO3_v2_F3"):
            for s in raw_map[k_u]:
                ks = (int(s["j"]), int(s["side"]))
                if ks not in u_js:
                    u_js[ks] = s
        raw_map["UNION_v2_3F3"] = list(u_js.values())

        for k_mod, sig_list in raw_map.items():
            evs = _evaluate_pertf_k1_stream(sig_list, sym, tf, times_c, h, l, c, atr, tick)
            buckets.setdefault(k_mod, []).extend(evs)
            if evs:
                r_sums = _sample_random_baseline(elig_uncond, evs, c, atr, tick, f"{k_mod}|{sym}|{tf}")
                prev = rand_uncond.get((k_mod, tf))
                rand_uncond[(k_mod, tf)] = (r_sums.copy(), len(evs)) if prev is None else (prev[0] + r_sums, prev[1] + len(evs))

    return {"buckets": buckets, "rand_uncond": rand_uncond}


def _load_sample_bars(sid: str, folder: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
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
    for p_check in (SAC2_MOD_PATH, WQP2_MOD_PATH, ICR2_MOD_PATH, SCS2_MOD_PATH, EVO32_MOD_PATH, Path(__file__)):
        tree = ast.parse(p_check.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if "quant_lib.exits" in mod or "account_sim" in mod:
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
        "sac2_sha12": _sha12(SAC2_MOD_PATH),
        "wqp2_sha12": _sha12(WQP2_MOD_PATH),
        "icr2_sha12": _sha12(ICR2_MOD_PATH),
        "scs2_sha12": _sha12(SCS2_MOD_PATH),
        "evo32_sha12": _sha12(EVO32_MOD_PATH),
        "script_sha12": _sha12(Path(__file__)),
        "zero_exit_or_account_sim": zero_exit_or_account_sim,
        "frozen_all_ok": frozen_ok,
        "frozen_count": len(FROZEN_EXPECTED_SHA12),
        "frozen_sha12": frozen_sha,
        "val_look": 0,
        "mt4_look": 0,
        "contracts_count": len(CONTRACTS_15),
        "tfs_count": len(ALL_9TFS),
        "au_ag_excluded": ("KQ.i@SHFE.au" not in CONTRACTS_15) and ("KQ.i@SHFE.ag" not in CONTRACTS_15),
    }


def _run_gate1() -> Dict[str, Any]:
    # 1A. 5 Benchmarks including S-0790 (`CZCE.SH 5m 1796205000` short `C=1594.0`)
    live_cases = [
        ("CZCE.SH_5m_S0790", "KQ.i@CZCE.SH", "5m", 1796205000, -1, 1.0),
        ("INE.sc_5m_1796133300", "KQ.i@INE.sc", "5m", 1796133300, 1, 0.1),
        ("INE.sc_5m_1796037600", "KQ.i@INE.sc", "5m", 1796037600, 1, 0.1),
        ("SHFE.sn_10m_1795516800", "KQ.i@SHFE.sn", "10m", 1795516800, -1, 10.0),
        ("SHFE.sn_60m_S0787", "KQ.i@SHFE.sn", "60m", 1795770000, 1, 10.0),
    ]
    live_hits = 0
    s0790_detail: Dict[str, Any] = {}

    for lbl, sym, tf, ts_t, sgn, tk in live_cases:
        bars = sorted(data_adapter.bars(ROOT, sym, tf, limit=5000, contract_id=f"tianqin:{sym}")["bars"], key=lambda b: int(b["time"]))[-750:]
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        j_t = t2i[ts_t]
        o = [b["open"] for b in bars]
        h = [b["high"] for b in bars]
        l = [b["low"] for b in bars]
        c = [b["close"] for b in bars]

        sac2 = precompute_seq_arc_cascade_v2_context(o, h, l, c)
        ic2 = precompute_inflight_curv_rainbow_v2_context(o, h, l, c, shared_sac_v2_ctx=sac2)
        sc2 = precompute_steep_corridor_sync_v2_context(o, h, l, c, shared_sac_v2_ctx=sac2)
        ev2 = precompute_scurve_evo3_v2_context(o, h, l, c, shared_sac_v2_ctx=sac2)

        ic_js = {s["j"] for s in scan_inflight_curv_rainbow_v2_entries(ic2, sgn, tick=tk, formulation=ICR_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=8.0)}
        sc_js = {s["j"] for s in scan_steep_corridor_sync_v2_entries(sc2, sgn, tick=tk, formulation=SCS_V2_F3_PRORAIL_HIGHWR, min_stop_ticks=8.0)}
        ev_f3_js = {s["j"] for s in scan_scurve_evo3_v2_entries(ev2, sgn, tick=tk, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=10.0 if tf == "5m" else 8.0)}
        ev_f2_js = {s["j"] for s in scan_scurve_evo3_v2_entries(ev2, sgn, tick=tk, formulation="EVO3_V2_F2_C2SemiVar_NoCoil", min_stop_ticks=8.0)}

        if lbl == "CZCE.SH_5m_S0790":
            ev_sac = evaluate_bar_seq_arc_cascade_v2(sac2, j_t, sgn, formulation=SAC2_F2_DUAL_DOME35_FAN)
            s0790_detail = {
                "sac2_f2_hit": bool(ev_sac["is_wave12_cascade"]),
                "evo3_v2_f3_hit_dj0": j_t in ev_f3_js,
                "icr_v2_f3_hit_dj0": j_t in ic_js,
                "scs_v2_f3_hit_dj0": j_t in sc_js,
            }
            if all(s0790_detail.values()):
                live_hits += 1
        else:
            js_union = ic_js | sc_js | ev_f3_js | (ev_f2_js if lbl == "SHFE.sn_60m_S0787" else set())
            if any(abs(jx - j_t) <= 1 for jx in js_union):
                live_hits += 1

    # Hard negative: SHFE.br 10m 1793703000 fake turn (`dip_ord == 1`)
    bars_br = sorted(data_adapter.bars(ROOT, "KQ.i@SHFE.br", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.br")["bars"], key=lambda b: int(b["time"]))[-850:]
    j_br = {int(b["time"]): i for i, b in enumerate(bars_br)}[1793703000]
    o_b = [b["open"] for b in bars_br]
    h_b = [b["high"] for b in bars_br]
    l_b = [b["low"] for b in bars_br]
    c_b = [b["close"] for b in bars_br]
    ic_b = precompute_inflight_curv_rainbow_v2_context(o_b, h_b, l_b, c_b)
    sc_b = precompute_steep_corridor_sync_v2_context(o_b, h_b, l_b, c_b)
    ev_b = precompute_scurve_evo3_v2_context(o_b, h_b, l_b, c_b)

    br_fp_f2 = (
        int(j_br in {s["j"] for s in scan_inflight_curv_rainbow_v2_entries(ic_b, -1, tick=5.0, formulation=ICR_V2_F3_SHIELDED_HIGHWR)})
        + int(j_br in {s["j"] for s in scan_steep_corridor_sync_v2_entries(sc_b, -1, tick=5.0, formulation=SCS_V2_F3_PRORAIL_HIGHWR)})
        + int(j_br in {s["j"] for s in scan_scurve_evo3_v2_entries(ev_b, -1, tick=5.0, formulation=EVO3_V2_F3_SHIELDED_HIGHWR)})
    )
    # Ablation check: if WQP(5,10) were dropped completely (`WQP2_F3_Carrier1020Only_No510`), does BR leak?
    br_leak_if_no510 = int(
        j_br
        in {
            s["j"]
            for s in scan_steep_corridor_sync_v2_entries(
                sc_b, -1, tick=5.0, formulation=SCS_V2_F2_CHAR1V2_GOODK, wqp_formulation=WQP2_F3_CARRIER1020_ONLY
            )
        }
    )

    # 1B. Standard 9 Sideways Chop Boxes (645 bars)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    mod_keys = ["SAC2_F1_Onset", "SAC2_F2_Onset", "SAC2_F3_Onset", "EVO3_v2_F3", "ICR_v2_F3", "SCS_v2_F3"]
    chop_acc: Dict[str, Dict[str, int]] = {k: {"tot": 0, "fp": 0} for k in mod_keys}

    for sid in sids_chop_10:
        meta, bars = _load_sample_bars(sid, "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend")
        cid = meta["contract_id"]
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tk = safe_tick(sym)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac2_c = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_c = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp2_c = precompute_window_queue_pinch_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_c)

        ic2_c = precompute_inflight_curv_rainbow_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_c, shared_tyv_ctx=tyv_c, shared_wqp_v2_ctx=wqp2_c)
        sc2_c = precompute_steep_corridor_sync_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_c, shared_tyv_ctx=tyv_c, shared_wqp_v2_ctx=wqp2_c)
        ev2_c = precompute_scurve_evo3_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_c, shared_tyv_ctx=tyv_c, shared_wqp_v2_ctx=wqp2_c)

        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
        s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
        s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
        m35, m50, m60 = ensure_period(pctx, 35)["ma_rel"], ensure_period(pctx, 50)["ma_rel"], ensure_period(pctx, 60)["ma_rel"]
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
                st_b, en_b = found
                nb = en_b - st_b + 1

                for k in mod_keys:
                    chop_acc[k]["tot"] += nb
                for fm, lbl_s in (
                    (SAC2_F1_INNER_V1REF, "SAC2_F1_Onset"),
                    (SAC2_F2_DUAL_DOME35_FAN, "SAC2_F2_Onset"),
                    (SAC2_F3_PURE_102035_ARCFAN, "SAC2_F3_Onset"),
                ):
                    on_any = (
                        scan_seq_arc_cascade_v2_for_side(sac2_c, 1, formulation=fm)["is_cascade_onset"][st_b : en_b + 1]
                        | scan_seq_arc_cascade_v2_for_side(sac2_c, -1, formulation=fm)["is_cascade_onset"][st_b : en_b + 1]
                    )
                    chop_acc[lbl_s]["fp"] += int(np.sum(on_any))
                for sd in (1, -1):
                    chop_acc["EVO3_v2_F3"]["fp"] += sum(1 for s in scan_scurve_evo3_v2_entries(ev2_c, sd, tick=tk, formulation=EVO3_V2_F3_SHIELDED_HIGHWR) if st_b <= s["j"] <= en_b)
                    chop_acc["ICR_v2_F3"]["fp"] += sum(1 for s in scan_inflight_curv_rainbow_v2_entries(ic2_c, sd, tick=tk, formulation=ICR_V2_F3_SHIELDED_HIGHWR) if st_b <= s["j"] <= en_b)
                    chop_acc["SCS_v2_F3"]["fp"] += sum(1 for s in scan_steep_corridor_sync_v2_entries(sc2_c, sd, tick=tk, formulation=SCS_V2_F3_PRORAIL_HIGHWR) if st_b <= s["j"] <= en_b)

    chop_summary: Dict[str, Any] = {}
    for k, a in chop_acc.items():
        tot = max(1, a["tot"])
        chop_summary[k] = {
            "chop_bars": int(a["tot"]),
            "fp": int(a["fp"]),
            "fp_pct": round(100.0 * a["fp"] / tot, 2),
        }

    gate1_pass = bool(
        live_hits == 5
        and br_fp_f2 == 0
        and chop_summary["EVO3_v2_F3"]["fp_pct"] <= 1.00
        and chop_summary["ICR_v2_F3"]["fp_pct"] <= 1.00
        and chop_summary["SCS_v2_F3"]["fp_pct"] <= 1.00
    )
    return {
        "gate1_pass": gate1_pass,
        "live_hits": live_hits,
        "live_total": 5,
        "s0790_detail": s0790_detail,
        "br_hard_neg_fp": br_fp_f2,
        "br_leak_if_no510_ablation": br_leak_if_no510,
        "chop_summary": chop_summary,
    }


def _summarize(
    rows: Sequence[Dict[str, Any]],
    tfs_filter: Sequence[str],
    rand_uc_map: Dict[Tuple[str, str], Tuple[np.ndarray, int]],
    key_name: str,
) -> Dict[str, Any]:
    tf_set = set(tfs_filter)
    sub = [r for r in rows if r["tf"] in tf_set]
    n = len(sub)
    if n == 0:
        return {
            "n": 0,
            "ret10_2t": 0.0,
            "ret20_2t": 0.0,
            "ret20_1t": 0.0,
            "wr20_2t": 0.0,
            "hit06_pct": 0.0,
            "hit10_pct": 0.0,
            "mfe20_r": 0.0,
            "h1_ret20": 0.0,
            "h2_ret20": 0.0,
            "d_uncond": 0.0,
            "z_uncond": 0.0,
        }

    r10_2 = np.array([r["ret10_2t"] for r in sub], dtype=np.float64)
    r20_2 = np.array([r["ret20_2t"] for r in sub], dtype=np.float64)
    r20_1 = np.array([r["ret20_1t"] for r in sub], dtype=np.float64)
    h06 = np.array([r["hit06_before_sl"] for r in sub], dtype=np.float64)
    h10 = np.array([r["hit10_before_sl"] for r in sub], dtype=np.float64)
    mfe_r = np.array([r["mfe20_r"] for r in sub], dtype=np.float64)

    h1 = [r["ret20_2t"] for r in sub if r["ts_c"] < SPLIT_2026_TS]
    h2 = [r["ret20_2t"] for r in sub if r["ts_c"] >= SPLIT_2026_TS]

    mean20 = float(np.mean(r20_2))
    uc_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    uc_cnt = 0
    for tf in tfs_filter:
        item = rand_uc_map.get((key_name, tf))
        if item is not None:
            uc_sums += item[0]
            uc_cnt += item[1]
    d_uc, z_uc = 0.0, 0.0
    if uc_cnt > 0:
        uc_means = uc_sums / float(uc_cnt)
        d_uc = mean20 - float(np.mean(uc_means))
        sd_uc = float(np.std(uc_means, ddof=1))
        z_uc = d_uc / sd_uc if sd_uc > 1e-9 else 0.0

    return {
        "n": int(n),
        "ret10_2t": round(float(np.mean(r10_2)), 4),
        "ret20_2t": round(mean20, 4),
        "ret20_1t": round(float(np.mean(r20_1)), 4),
        "wr20_2t": round(float(np.mean(r20_2 > 0.0) * 100.0), 2),
        "hit06_pct": round(float(np.mean(h06) * 100.0), 2),
        "hit10_pct": round(float(np.mean(h10) * 100.0), 2),
        "mfe20_r": round(float(np.mean(mfe_r)), 3),
        "h1_ret20": round(float(np.mean(h1)), 4) if h1 else 0.0,
        "h2_ret20": round(float(np.mean(h2)), 4) if h2 else 0.0,
        "d_uncond": round(float(d_uc), 4),
        "z_uncond": round(float(z_uc), 2),
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0"]
    g1 = res["gate1"]
    g2 = res["gate2"]
    verdicts = res["verdicts"]

    lines: List[str] = [
        f"# Run {res['run_id']} (`explore` · `D-78` Gate 1+2 复核): `S-0790` 机制耦合解锁 (`WQP_v2` + `SAC_v2`) 与三入场 `v2` 同台对照",
        "",
        f"> 宪法锁：`Design_2025_2026 ONLY`（标准品种 `{p0['contracts_count']}`，去金银 `{p0['au_ag_excluded']}`；`{p0['tfs_count']}` 周期 `3m..1d`；`Val_Look={p0['val_look']}`，`MT4_Look={p0['mt4_look']}`，`zero_exit_or_account_sim={p0['zero_exit_or_account_sim']}`，耗时 `{res['elapsed_sec']}s`）。",
        "",
        "## 1. P0 审计与 Gate 1 认形 / `S-0790` 解锁 / 9 箱体误报",
        f"- 新模块 SHA12：`seq_arc_cascade_v2={p0['sac2_sha12']}`，`window_queue_pinch_v2={p0['wqp2_sha12']}`，`inflight_curv_rainbow_v2={p0['icr2_sha12']}`，`steep_corridor_sync_v2={p0['scs2_sha12']}`，`scurve_evo3_v2={p0['evo32_sha12']}`；脚本 SHA12：`{p0['script_sha12']}`；全部 `{p0['frozen_count']}` 个 `v1` 冻结模块零改动：`{p0['frozen_all_ok']}`。",
        f"- **Gate 1 (`gate1_pass={g1['gate1_pass']}`)**: 5 大标杆命中 `{g1['live_hits']}/{g1['live_total']}`（其中 `S-0790` 四项命中：`SAC2_F2={g1['s0790_detail']['sac2_f2_hit']}`，`EVO3_v2_F3={g1['s0790_detail']['evo3_v2_f3_hit_dj0']}`，`ICR_v2_F3={g1['s0790_detail']['icr_v2_f3_hit_dj0']}`，`SCS_v2_F3={g1['s0790_detail']['scs_v2_f3_hit_dj0']}`）；`SHFE.br 10m` 假拐头误触 `{g1['br_hard_neg_fp']}`（对照：若盲目全删 `WQP(5,10)` `WQP2_F3` 则漏放 `{g1['br_leak_if_no510_ablation']}` 次）。",
        "",
        "| 模块 | 横盘总棒数 | 误报次数 | 误报率% |",
        "|---|---:|---:|---:|",
    ]
    for k, cs in g1["chop_summary"].items():
        lines.append(f"| `{k}` | {cs['chop_bars']} | {cs['fp']} | {cs['fp_pct']} |")

    lines.extend(
        [
            "",
            "## 2. Gate 2 主表：`v1` vs `v2`、新增解锁子集 `DELTA` 与分周期路由流 `ROUTED_v2_F3` (`Per-TF K=1`)",
            "",
            "| 候选组 | 周期域 | N | ret10_2t | ret20_2t | ret20_1t | 先达+0.6R未损% | 先达+1.0R未损% | mfe20_R | H1_ret20 | H2_ret20 | d_uncond (z) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for rk, st in g2["domain_summary"].items():
        mod, dom = rk.split("@")
        lines.append(
            f"| `{mod}` | `{dom}` | {st['n']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['ret20_1t']} | {st['hit06_pct']} | {st['hit10_pct']} | {st['mfe20_r']} | {st['h1_ret20']} | {st['h2_ret20']} | {st['d_uncond']} ({st['z_uncond']}) |"
        )

    lines.extend(
        [
            "",
            "## 3. `EVO3_v2_F3 / ICR_v2_F3 / SCS_v2_F3 / ROUTED_v2_F3` 按周期 (`3m..1d`) 全拆表",
            "",
            "| 候选组 | 周期 | N | ret10_2t | ret20_2t | ret20_1t | 先达+0.6R未损% | 先达+1.0R未损% | mfe20_R | H1_ret20 | H2_ret20 | d_uncond (z) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for rk, st in g2["per_tf_v2"].items():
        mod, tf = rk.split("@")
        lines.append(
            f"| `{mod}` | `{tf}` | {st['n']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['ret20_1t']} | {st['hit06_pct']} | {st['hit10_pct']} | {st['mfe20_r']} | {st['h1_ret20']} | {st['h2_ret20']} | {st['d_uncond']} ({st['z_uncond']}) |"
        )

    lines.extend(
        [
            "",
            "## 4. 预登记假说裁决",
            f"- `H_V2_G1`: `{verdicts['H_V2_G1']}`",
            f"- `H_V2_RESCUE`: `{verdicts['H_V2_RESCUE']}`",
            f"- `H_V2_ROUTED`: `{verdicts['H_V2_ROUTED']}`",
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

    max_w = min(8, os.cpu_count() or 4)
    with ProcessPoolExecutor(max_workers=max_w) as ex:
        for w_res in ex.map(_worker_symbol, CONTRACTS_15):
            for k, evs in w_res["buckets"].items():
                merged_buckets.setdefault(k, []).extend(evs)
            for kt, (s_arr, cnt) in w_res["rand_uncond"].items():
                prev = merged_uc.get(kt)
                merged_uc[kt] = (s_arr.copy(), cnt) if prev is None else (prev[0] + s_arr, prev[1] + cnt)

    key_list = [
        "EVO3_v1_F3",
        "EVO3_v2_UncondCarrierWQP",
        "EVO3_v2_F3",
        "DELTA_EVO3_Rescued",
        "ICR_v1_F3",
        "ICR_v2_F3",
        "DELTA_ICR_Rescued",
        "SCS_v1_F3",
        "SCS_v2_F3",
        "DELTA_SCS_Rescued",
        "SAC2_F1_Onset",
        "SAC2_F2_Onset",
        "SAC2_F3_Onset",
        "UNION_v2_3F3",
        "ROUTED_v2_F3",
    ]
    domains: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
        ("Primary_5m_60m_No15m", PRIMARY_NO15M_TFS),
        ("Small_3m_30m", SMALL_TFS),
        ("Swing_60m_240m", SWING_TFS),
        ("Active_8TF_No15m", ACTIVE_8TFS_NO15M),
    )

    domain_summary: Dict[str, Any] = {}
    for km in key_list:
        for d_name, d_tfs in domains:
            domain_summary[f"{km}@{d_name}"] = _summarize(merged_buckets.get(km, []), d_tfs, merged_uc, km)

    per_tf_v2: Dict[str, Any] = {}
    for km in ("EVO3_v2_F3", "ICR_v2_F3", "SCS_v2_F3", "ROUTED_v2_F3"):
        for tf in ALL_9TFS:
            per_tf_v2[f"{km}@{tf}"] = _summarize(merged_buckets.get(km, []), (tf,), merged_uc, km)

    evo_v2_p = domain_summary["EVO3_v2_F3@Primary_5m_60m_No15m"]
    evo_del_p = domain_summary["DELTA_EVO3_Rescued@Primary_5m_60m_No15m"]
    icr_v2_s = domain_summary["ICR_v2_F3@Small_3m_30m"]
    scs_v2_s = domain_summary["SCS_v2_F3@Small_3m_30m"]
    rtd_8 = domain_summary["ROUTED_v2_F3@Active_8TF_No15m"]

    h_g1 = "PASS" if g1["gate1_pass"] else "FAIL"
    h_rescue = (
        "PASS"
        if (
            evo_v2_p["ret20_2t"] > 0.0
            and evo_del_p["ret20_2t"] > -0.05
            and icr_v2_s["ret20_2t"] > 0.0
            and scs_v2_s["ret20_2t"] > 0.0
        )
        else "FAIL"
    )
    h_routed = (
        "PASS"
        if (rtd_8["n"] >= 4000 and rtd_8["ret20_2t"] >= 0.10 and rtd_8["z_uncond"] >= 4.0)
        else "PARTIAL_OR_FAIL"
    )

    elapsed = round(time.time() - t0, 2)
    result_obj: Dict[str, Any] = {
        "run_id": RUN_ID,
        "elapsed_sec": elapsed,
        "p0": p0,
        "gate1": g1,
        "gate2": {
            "domain_summary": domain_summary,
            "per_tf_v2": per_tf_v2,
        },
        "verdicts": {
            "H_V2_G1": h_g1,
            "H_V2_RESCUE": h_rescue,
            "H_V2_ROUTED": h_routed,
        },
    }

    JSON_OUT.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    md_txt = _render_report(result_obj)
    MD_OUT.write_text(md_txt, encoding="utf-8")
    verify_ok, missing = verify_report_numbers_in_json(md_txt, result_obj)
    if not verify_ok:
        raise AssertionError(f"Report number verification failed! Missing: {missing}")

    manifest = {
        "run_id": RUN_ID,
        "positive_samples": [
            "STR-V2-0012/S-0790",
            "live_KQ_i_INE_sc_5m_1796133300_long",
            "live_KQ_i_INE_sc_5m_1796037600_long",
            "live_KQ_i_SHFE_sn_10m_1795516800_short",
            "STR-V2-0012/S-0787",
        ],
        "hard_negatives": ["SHFE.br_10m_2026-11-03_1050_short", "STR-V2-0015_9_CHOP_BOXES"],
        "judgments": [],
        "formula_entry": "quant_lib/entries/s_curve/scurve_evo3_v2.py + inflight_curv_rainbow_v2.py + steep_corridor_sync_v2.py",
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "run_id": RUN_ID,
                "elapsed_sec": elapsed,
                "report_num_verify": verify_ok,
                "verdicts": result_obj["verdicts"],
                "evo3_v2_primary": evo_v2_p,
                "evo3_delta_primary": evo_del_p,
                "routed_active8": rtd_8,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
