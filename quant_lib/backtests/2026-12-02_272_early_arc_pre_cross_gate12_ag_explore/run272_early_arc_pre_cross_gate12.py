"""Run 272 (D-78 Gate 1 + Gate 2 ONLY): `early_arc_pre_cross_v1` raw-price & EVO3-blocked conditional audit.

Design_2025_2026 ONLY (`>= 2025-01-01`). Val_Look=0, MT4_Look=0. Zero trading backtest.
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
    EVO3_V2_F3_SHIELDED_HIGHWR,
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
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    precompute_seq_arc_cascade_v2_context,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (  # noqa: E402
    precompute_trend_youth_vigor_context,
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

POSITIVE_SAMPLES = [
    ("STR-V2-0012/S-0795", "KQ.i@CFFEX.IM", "5m", 1794481800, -1, True),
    ("STR-V2-0012/S-0765", "KQ.i@SHFE.ru", "15m", 1795172400, -1, True),
    ("STR-V2-0012/S-0779", "KQ.i@SHFE.ni", "s120m", 1796123700, 1, True),
    ("STR-V2-0012/S-0787", "KQ.i@SHFE.sn", "60m", 1795770000, 1, True),
    ("live_SHFE.sn_10m", "KQ.i@SHFE.sn", "10m", 1795516800, -1, True),
    ("STR-V2-0012/S-0772", "KQ.i@SHFE.ag", "s60m", 1795770000, 1, False),
    ("STR-V2-0012/S-0774", "DCE.lh2703", "s240m", 1784192400, -1, False),
]


def _sma(arr: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(arr), np.nan, dtype=np.float64)
    if len(arr) >= w:
        cs = np.cumsum(np.insert(arr.astype(np.float64), 0, 0.0))
        out[w - 1 :] = (cs[w:] - cs[:-w]) / float(w)
    return out


def _fwd_stats(records: List[Tuple[float, float, float, float, int]]) -> Dict[str, Any]:
    """records: list of (ret10_a, ret20_a, mfe20_a, mae20_a, is_h2)."""
    n = len(records)
    if n == 0:
        return {"n": 0, "ret10_a": 0.0, "ret20_a": 0.0, "mfe20_a": 0.0, "mae20_a": 0.0, "mfe2a_pct": 0.0, "h1_ret20": 0.0, "h2_ret20": 0.0}
    arr = np.array(records, dtype=np.float64)
    h1 = arr[arr[:, 4] == 0]
    h2 = arr[arr[:, 4] == 1]
    return {
        "n": int(n),
        "ret10_a": round(float(np.mean(arr[:, 0])), 4),
        "ret20_a": round(float(np.mean(arr[:, 1])), 4),
        "mfe20_a": round(float(np.mean(arr[:, 2])), 4),
        "mae20_a": round(float(np.mean(arr[:, 3])), 4),
        "mfe2a_pct": round(float(np.mean(arr[:, 2] >= 2.0) * 100.0), 2),
        "h1_n": int(len(h1)),
        "h1_ret20": round(float(np.mean(h1[:, 1])), 4) if len(h1) else 0.0,
        "h2_n": int(len(h2)),
        "h2_ret20": round(float(np.mean(h2[:, 1])), 4) if len(h2) else 0.0,
    }


def main():
    t0 = time.time()
    script_sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    # --- GATE 1: Positive sample recall & reverse-side FP ---
    g1_rows = []
    for sid, sym, tf, ts, sgn, in_univ in POSITIVE_SAMPLES:
        bs = data_adapter.bars(ROOT, sym, tf, limit=15000, contract_id=f"tianqin:{sym}")["bars"]
        times = np.array([int(b["time"]) for b in bs])
        idx = int(np.searchsorted(times, ts))
        o, h, l, c = bars_to_ohlc(bs)
        ctx = precompute_early_arc_pre_cross_context(o, h, l, c)
        g1_rows.append({
            "id": sid, "symbol": sym, "tf": tf, "side": sgn, "in_universe": in_univ,
            "F1": bool(ctx["by_side"][sgn]["F1"][idx]),
            "F2": bool(ctx["by_side"][sgn]["F2"][idx]),
            "F3": bool(ctx["by_side"][sgn]["F3"][idx]),
            "rev_F1": bool(ctx["by_side"][-sgn]["F1"][idx]),
        })

    # --- GATE 1 (coil FP) + GATE 2A (standalone onset) + GATE 2B (EVO3_F2 blocked by F3) ---
    coil_bars_total = 0
    coil_fp_counts = {"F1": 0, "F2": 0, "F3": 0}

    g2a = {k: {"All8": [], "Short": [], "Swing": []} for k in ("F1", "F2", "F3")}
    g2b = {
        k: {
            "ON_All8": [], "OFF_All8": [],
            "ON_Short": [], "OFF_Short": [],
            "ON_Swing": [], "OFF_Swing": [],
        }
        for k in ("F1", "F2", "F3")
    }
    evo3_blocked_total = 0
    evo3_blocked_precross = 0

    for sym in SYMBOLS_15:
        for tf in TFS_8:
            bs = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")["bars"]
            if len(bs) < 200:
                continue
            times = np.array([int(b["time"]) for b in bs], dtype=np.int64)
            o, h, l, c = bars_to_ohlc(bs)
            n = len(c)
            tick = safe_tick(sym, bs)

            tr = np.zeros(n, dtype=np.float64)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr14 = _sma(tr, 14)

            pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60))
            bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
            eapc = precompute_early_arc_pre_cross_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
            sac2 = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
            tyv = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
            evo_ctx = precompute_scurve_evo3_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)

            des_mask = (times >= DESIGN_START_TS) & (np.arange(n) < n - 21) & np.isfinite(atr14) & (atr14 > 0.0)
            is_coil = eapc["is_coil"]
            coil_des = des_mask & is_coil
            coil_bars_total += int(np.sum(coil_des))
            for k in ("F1", "F2", "F3"):
                fp_m = coil_des & (eapc["by_side"][1][k] | eapc["by_side"][-1][k])
                coil_fp_counts[k] += int(np.sum(fp_m))

            bucket = "Swing" if tf in SWING_TFS else "Short"

            # Gate 2A: standalone onset bars (rising edge of mask)
            for sgn in (1, -1):
                s = float(sgn)
                for k in ("F1", "F2", "F3"):
                    m = eapc["by_side"][sgn][k]
                    onset = np.zeros(n, dtype=bool)
                    onset[1:] = m[1:] & (~m[:-1])
                    idxs = np.flatnonzero(onset & des_mask)
                    for j in idxs:
                        at = float(atr14[j])
                        r10 = s * (c[j + 10] - c[j]) / at
                        r20 = s * (c[j + 20] - c[j]) / at
                        if sgn == 1:
                            mfe = (float(np.max(h[j + 1 : j + 21])) - c[j]) / at
                            mae = (c[j] - float(np.min(l[j + 1 : j + 21]))) / at
                        else:
                            mfe = (c[j] - float(np.min(l[j + 1 : j + 21]))) / at
                            mae = (float(np.max(h[j + 1 : j + 21])) - c[j]) / at
                        rec = (r10, r20, mfe, mae, 1 if times[j] >= H2_START_TS else 0)
                        g2a[k]["All8"].append(rec)
                        g2a[k][bucket].append(rec)

            # Gate 2B: EVO3_v2_F2 signals blocked by F3 (exact set diff F2 \ F3)
            for sgn in (1, -1):
                s = float(sgn)
                evs_f2 = scan_scurve_evo3_v2_entries(evo_ctx, sgn, tick=tick, formulation=EVO3_V2_F2_C2_NOCOIL)
                evs_f3 = scan_scurve_evo3_v2_entries(evo_ctx, sgn, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR)
                f3_js = {int(e["j"]) for e in evs_f3}
                for ev in evs_f2:
                    j = int(ev["j"])
                    if not des_mask[j]:
                        continue
                    if j in f3_js:
                        continue  # already allowed by F3
                    evo3_blocked_total += 1
                    if not eapc["by_side"][sgn]["pre_cross"][j]:
                        continue
                    evo3_blocked_precross += 1
                    at = float(atr14[j])
                    r10 = s * (c[j + 10] - c[j]) / at
                    r20 = s * (c[j + 20] - c[j]) / at
                    if sgn == 1:
                        mfe = (float(np.max(h[j + 1 : j + 21])) - c[j]) / at
                        mae = (c[j] - float(np.min(l[j + 1 : j + 21]))) / at
                    else:
                        mfe = (c[j] - float(np.min(l[j + 1 : j + 21]))) / at
                        mae = (float(np.max(h[j + 1 : j + 21])) - c[j]) / at
                    rec = (r10, r20, mfe, mae, 1 if times[j] >= H2_START_TS else 0)
                    for k in ("F1", "F2", "F3"):
                        flag = "ON" if eapc["by_side"][sgn][k][j] else "OFF"
                        g2b[k][f"{flag}_All8"].append(rec)
                        g2b[k][f"{flag}_{bucket}"].append(rec)

    res = {
        "run_id": 272,
        "script_sha12": script_sha12,
        "elapsed_s": round(time.time() - t0, 2),
        "gate1_samples": g1_rows,
        "gate1_coil_bars_total": coil_bars_total,
        "gate1_coil_fp_pct": {k: round(coil_fp_counts[k] / max(coil_bars_total, 1) * 100.0, 3) for k in ("F1", "F2", "F3")},
        "gate2a_standalone": {k: {b: _fwd_stats(v) for b, v in bd.items()} for k, bd in g2a.items()},
        "evo3_blocked_total": evo3_blocked_total,
        "evo3_blocked_precross": evo3_blocked_precross,
        "gate2b_evo3_blocked_precross": {k: {b: _fwd_stats(v) for b, v in bd.items()} for k, bd in g2b.items()},
    }
    (OUT_DIR / "result.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(json.dumps({
        "elapsed_s": res["elapsed_s"],
        "g1_recall": {k: f"{sum(1 for r in g1_rows if r[k])}/{len(g1_rows)}" for k in ("F1", "F2", "F3")},
        "g1_coil_fp_pct": res["gate1_coil_fp_pct"],
        "g2a_All8": {k: res["gate2a_standalone"][k]["All8"] for k in ("F1", "F2", "F3")},
        "g2b_All8": {k: {"ON": res["gate2b_evo3_blocked_precross"][k]["ON_All8"], "OFF": res["gate2b_evo3_blocked_precross"][k]["OFF_All8"]} for k in ("F1", "F2", "F3")},
        "g2b_Swing": {k: {"ON": res["gate2b_evo3_blocked_precross"][k]["ON_Swing"], "OFF": res["gate2b_evo3_blocked_precross"][k]["OFF_Swing"]} for k in ("F1", "F2", "F3")},
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
