"""Run 273 (D-78 Gate 2 ONLY): 4-Family Trend Background Orthogonality & Exclusivity Matrix.

Design_2025_2026 ONLY (`15` standard contracts ex-au/ag × `8` active TFs ex-15m).
Val_Look=0, MT4_Look=0. Zero trading backtest, zero edits to frozen modules.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F2_C2_NOCOIL,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (  # noqa: E402
    precompute_box_ma_comp_context,
)
from quant_lib.regimes.early_arc_pre_cross_fsm.early_arc_pre_cross_v1 import (  # noqa: E402
    precompute_early_arc_pre_cross_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v3 import (  # noqa: E402
    precompute_ma_cascade_v3_context,
    scan_ma_cascade_v3_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.macro_trend_bg_fsm.macro_trend_bg_v1 import (  # noqa: E402
    precompute_macro_trend_bg_v1_context,
    scan_macro_trend_bg_v1_for_side,
)
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    SAC2_F2_DUAL_DOME35_FAN,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (  # noqa: E402
    POOL_20_35_50,
    POOL_35_50_60,
    TYV_F2_YOUTHDIP1_VIGOR,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)

OUT_DIR = Path(__file__).resolve().parent

SYMBOLS_15 = [
    "KQ.i@CFFEX.IM", "KQ.i@CZCE.OI", "KQ.i@CZCE.SA", "KQ.i@CZCE.SH",
    "KQ.i@DCE.m", "KQ.i@DCE.p", "KQ.i@GFEX.lc", "KQ.i@INE.sc",
    "KQ.i@SHFE.ao", "KQ.i@SHFE.br", "KQ.i@SHFE.cu", "KQ.i@SHFE.ni",
    "KQ.i@SHFE.ru", "KQ.i@SHFE.sn", "KQ.i@SHFE.sp",
]
TFS_8 = ["3m", "5m", "10m", "30m", "60m", "120m", "240m", "1d"]
SWING_TFS = {"60m", "120m", "240m", "1d"}

DESIGN_START_TS = int(dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc).timestamp())
H2_START_TS = int(dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc).timestamp())

REGIME_NAMES = [
    "TYV",          # Family 1: Orbit Youth-Vigor (part of F3 shield)
    "ORBIT2035",    # Family 1: Zero-magic 20-35 Orbit
    "SAC2",         # Family 2: Sequential Arc Cascade v2 (part of F3 shield)
    "MSA_F3",       # Family 2: Macro Slow Arc (120->168 & 50/168)
    "EAPC_F1",      # Family 2: Early Arc Pre-Cross F1 (Run 272)
    "CAS3",         # Family 3: MA Cascade Progression v3 (active)
    "FAN_10_60",    # Family 3: Zero-magic 5-line Fan (10>20>35>50>60)
    "TWIN_FLOOR",   # Family 4: Twin-MA Floor (50/60 | 120/168)
    "MACRO_BG",     # Family 4: Macro Trend Bg (tier>=1)
]


def _sma(arr: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(arr), np.nan, dtype=np.float64)
    if len(arr) >= w:
        cs = np.cumsum(np.insert(arr.astype(np.float64), 0, 0.0))
        out[w - 1 :] = (cs[w:] - cs[:-w]) / float(w)
    return out


def _stats(recs: List[Tuple[float, float, float, int]]) -> Dict[str, Any]:
    """recs: list of (ret20_a, mfe20_a, mae20_a, is_h2)."""
    n = len(recs)
    if n == 0:
        return {"n": 0, "ret20_a": 0.0, "mfe20_a": 0.0, "mae20_a": 0.0, "h1_ret20": 0.0, "h2_ret20": 0.0}
    arr = np.array(recs, dtype=np.float64)
    h1 = arr[arr[:, 3] == 0]
    h2 = arr[arr[:, 3] == 1]
    return {
        "n": int(n),
        "ret20_a": round(float(np.mean(arr[:, 0])), 4),
        "mfe20_a": round(float(np.mean(arr[:, 1])), 4),
        "mae20_a": round(float(np.mean(arr[:, 2])), 4),
        "h1_ret20": round(float(np.mean(h1[:, 0])), 4) if len(h1) else 0.0,
        "h2_ret20": round(float(np.mean(h2[:, 0])), 4) if len(h2) else 0.0,
    }


def main():
    t0 = time.time()
    script_sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    nr = len(REGIME_NAMES)
    total_side_bars = 0
    bar_counts = np.zeros(nr, dtype=np.int64)
    inter_counts = np.zeros((nr, nr), dtype=np.int64)

    # EVO3_v2_F2 signal buckets
    evo_base = {"All8": [], "Short": [], "Swing": []}
    evo_f3shield = {"All8": [], "Short": [], "Swing": []}
    evo_non_f3 = {"All8": [], "Short": [], "Swing": []}
    evo_on = {rn: {"All8": [], "Short": [], "Swing": []} for rn in REGIME_NAMES}
    evo_excl = {rn: {"All8": [], "Short": [], "Swing": []} for rn in REGIME_NAMES}
    evo_conf = {rn: {"All8": [], "Short": [], "Swing": []} for rn in REGIME_NAMES}

    for sym in SYMBOLS_15:
        for tf in TFS_8:
            bs = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")["bars"]
            if len(bs) < 220:
                continue
            times = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            o, h, l, c = bars_to_ohlc(bs)
            n = len(c)
            tick = safe_tick(sym, bs)

            tr = np.zeros(n, dtype=np.float64)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr14 = _sma(tr, 14)

            p0 = float(c[0])
            c0 = c - p0
            m10, m20, m35, m50, m60 = (_sma(c0, w) for w in (10, 20, 35, 50, 60))
            dm20 = np.zeros(n, dtype=np.float64)
            dm35 = np.zeros(n, dtype=np.float64)
            dm20[1:] = m20[1:] - m20[:-1]
            dm35[1:] = m35[1:] - m35[:-1]

            pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
            bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
            sac_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
            tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
            mbg_ctx = precompute_macro_trend_bg_v1_context(o, h, l, c, shared_prim_ctx=pctx)
            eapc_ctx = precompute_early_arc_pre_cross_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
            cas3_ctx = precompute_ma_cascade_v3_context(o, h, l, c)
            evo_ctx = precompute_scurve_evo3_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)

            des_mask = (times >= DESIGN_START_TS) & (np.arange(n) < n - 21) & np.isfinite(atr14) & (atr14 > 0.0)
            des_idx = np.flatnonzero(des_mask)
            if len(des_idx) == 0:
                continue
            bucket = "Swing" if tf in SWING_TFS else "Short"

            for sgn in (1, -1):
                s = float(sgn)
                tyv20 = np.asarray(
                    scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"],
                    dtype=bool,
                )
                tyv35 = np.asarray(
                    scan_trend_youth_vigor_for_side(tyv_ctx, sgn, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"],
                    dtype=bool,
                )
                m_tyv = tyv20 | tyv35
                m_orb = np.isfinite(m35) & (s * (m20 - m35) > 0.0) & (s * dm20 > 0.0) & (s * dm35 > 0.0)
                m_sac = np.asarray(
                    scan_seq_arc_cascade_v2_for_side(sac_ctx, sgn, formulation=SAC2_F2_DUAL_DOME35_FAN)["is_wave12_cascade"],
                    dtype=bool,
                )
                mbg_r = scan_macro_trend_bg_v1_for_side(mbg_ctx, sgn)
                m_msa = np.asarray(mbg_r["flag_msa_f3"], dtype=bool)
                m_eapc = np.asarray(eapc_ctx["by_side"][sgn]["F1"], dtype=bool)
                m_cas3 = np.asarray(scan_ma_cascade_v3_for_side(cas3_ctx, sgn)["is_any_cascade_active"], dtype=bool)
                m_fan = (
                    np.isfinite(m60)
                    & (s * (m10 - m20) > 0.0)
                    & (s * (m20 - m35) > 0.0)
                    & (s * (m35 - m50) > 0.0)
                    & (s * (m50 - m60) > 0.0)
                    & (s * dm20 > 0.0)
                    & (s * dm35 > 0.0)
                )
                m_twin = np.asarray(mbg_r["flag_floor_5060"], dtype=bool) | np.asarray(mbg_r["flag_floor_120168"], dtype=bool)
                m_mbg = np.asarray(mbg_r["is_any_macro"], dtype=bool)

                masks = [m_tyv, m_orb, m_sac, m_msa, m_eapc, m_cas3, m_fan, m_twin, m_mbg]
                mat = np.vstack([m[des_idx] for m in masks]).astype(np.int32)  # (nr, M)
                total_side_bars += mat.shape[1]
                bar_counts += mat.sum(axis=1)
                inter_counts += mat @ mat.T

                # EVO3_v2_F2 signals
                evs = scan_scurve_evo3_v2_entries(evo_ctx, sgn, tick=tick, formulation=EVO3_V2_F2_C2_NOCOIL)
                f3_shield = m_sac | m_tyv
                for ev in evs:
                    j = int(ev["j"])
                    if not des_mask[j]:
                        continue
                    at = float(atr14[j])
                    r20 = s * (c[j + 20] - c[j]) / at
                    if sgn == 1:
                        mfe = (float(np.max(h[j + 1 : j + 21])) - c[j]) / at
                        mae = (c[j] - float(np.min(l[j + 1 : j + 21]))) / at
                    else:
                        mfe = (c[j] - float(np.min(l[j + 1 : j + 21]))) / at
                        mae = (float(np.max(h[j + 1 : j + 21])) - c[j]) / at
                    rec = (r20, mfe, mae, 1 if times[j] >= H2_START_TS else 0)

                    evo_base["All8"].append(rec)
                    evo_base[bucket].append(rec)
                    in_f3 = bool(f3_shield[j])
                    if in_f3:
                        evo_f3shield["All8"].append(rec)
                        evo_f3shield[bucket].append(rec)
                    else:
                        evo_non_f3["All8"].append(rec)
                        evo_non_f3[bucket].append(rec)

                    for rn, m in zip(REGIME_NAMES, masks):
                        if bool(m[j]):
                            evo_on[rn]["All8"].append(rec)
                            evo_on[rn][bucket].append(rec)
                            if not in_f3:
                                evo_excl[rn]["All8"].append(rec)
                                evo_excl[rn][bucket].append(rec)
                            else:
                                evo_conf[rn]["All8"].append(rec)
                                evo_conf[rn][bucket].append(rec)

    jaccard = {}
    for i, ni in enumerate(REGIME_NAMES):
        jaccard[ni] = {}
        for k, nk in enumerate(REGIME_NAMES):
            inter = int(inter_counts[i, k])
            union = int(bar_counts[i] + bar_counts[k] - inter)
            jaccard[ni][nk] = round(inter / max(union, 1), 3)

    res = {
        "run_id": 273,
        "script_sha12": script_sha12,
        "elapsed_s": round(time.time() - t0, 2),
        "total_side_bars": int(total_side_bars),
        "bar_coverage_pct": {rn: round(int(bar_counts[i]) / max(total_side_bars, 1) * 100.0, 2) for i, rn in enumerate(REGIME_NAMES)},
        "jaccard_matrix": jaccard,
        "evo_base": {b: _stats(v) for b, v in evo_base.items()},
        "evo_f3shield": {b: _stats(v) for b, v in evo_f3shield.items()},
        "evo_non_f3": {b: _stats(v) for b, v in evo_non_f3.items()},
        "evo_on": {rn: {b: _stats(v) for b, v in bd.items()} for rn, bd in evo_on.items()},
        "evo_exclusive_outside_f3": {rn: {b: _stats(v) for b, v in bd.items()} for rn, bd in evo_excl.items()},
        "evo_confluence_with_f3": {rn: {b: _stats(v) for b, v in bd.items()} for rn, bd in evo_conf.items()},
    }
    (OUT_DIR / "result.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(json.dumps({
        "elapsed_s": res["elapsed_s"],
        "bar_coverage_pct": res["bar_coverage_pct"],
        "evo_base_All8": res["evo_base"]["All8"],
        "evo_f3shield_All8": res["evo_f3shield"]["All8"],
        "evo_non_f3_All8": res["evo_non_f3"]["All8"],
        "evo_excl_All8": {rn: res["evo_exclusive_outside_f3"][rn]["All8"] for rn in REGIME_NAMES},
        "evo_excl_Swing": {rn: res["evo_exclusive_outside_f3"][rn]["Swing"] for rn in REGIME_NAMES},
        "evo_conf_All8": {rn: res["evo_confluence_with_f3"][rn]["All8"] for rn in REGIME_NAMES},
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
