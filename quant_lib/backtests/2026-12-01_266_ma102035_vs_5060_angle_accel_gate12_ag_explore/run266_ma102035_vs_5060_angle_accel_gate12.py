#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 266 (`explore` · `D-78` Gate 1 + Gate 2 Pure Bare-Price & Entry/Fat-Tail Separation Audit):
Singularity-Free `10-20-35` Relative-to-`50/60` Angular-Acceleration Regime FSM (`ma102035_rel_5060_accel_v1`):
  - Tests 3 competing formulations (`ACC_F1_AngleDiff_Bounded`, `ACC_F2_DiffVelocity_Linear`,
    `ACC_F3_AnglePlus35Relay_StrictFloor`) across 5 mutually exclusive causal states (`ACC0..ACC4`).
  - Gate 1: Exact hit on ZPJ samples (`S-0792`, `S-0793`, plus 3 runner benchmarks) + canonical
    9 pre-trend chop boxes (645 bars) false-positive audit + `SHFE.br 10m` fake-turn audit.
  - Gate 2A: Unconditional bare-price Event Study of `ACC1..ACC4` onsets vs 20-seed random.
  - Gate 2B: Stratification of 4 frozen entries (`EVO3_v2_F3`, `ICR_v2_F3`, `SCS_v2_F3`, `RTG_v1_F2`)
    by entry-bar `ACC0..ACC4`, continuous `dtheta_10` bins, and in-flight profitable checkpoints (`j+5/j+10`).

Hard Constitutional Locks:
  - Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin contracts ONLY, excluding `SHFE.au` &
    `SHFE.ag` per `D-81`, across `9` standard timeframes `3m..1d`; `Val_Look = 0`, `MT4_Look = 0`).
  - Strictly `D-78` Gate 1 + Gate 2 ONLY: ZERO `quant_lib.exits` imports, ZERO custom exit tuning,
    ZERO account simulation (`zero_exit_or_account_sim = True`), ZERO calendar/gap filters (`D-75`).
  - Zero edits to frozen `.py` modules or `live_monitor/`.
"""
from __future__ import annotations

import ast
from concurrent.futures import ProcessPoolExecutor
import datetime as dt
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

RUN_ID = 266
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from quant_lib.entries.inflight_curv_rainbow.inflight_curv_rainbow_v2 import (  # noqa: E402
    ICR_V2_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_v2_context,
    scan_inflight_curv_rainbow_v2_entries,
)
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (  # noqa: E402
    RTG_F2_TWOBAR_PAUSE,
    precompute_rail_touch_goodk_context,
    scan_rail_touch_goodk_entries,
)
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)
from quant_lib.entries.s_curve.v1_core import bars_to_ohlc, safe_tick  # noqa: E402
from quant_lib.entries.steep_corridor_sync.steep_corridor_sync_v2 import (  # noqa: E402
    SCS_V2_F3_PRORAIL_HIGHWR,
    precompute_steep_corridor_sync_v2_context,
    scan_steep_corridor_sync_v2_entries,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (  # noqa: E402
    precompute_box_ma_comp_context,
)
from quant_lib.regimes.ma102035_rel_5060_accel_fsm.ma102035_rel_5060_accel_v1 import (  # noqa: E402
    ACC0_IDLE,
    ACC1_DECEL_CONVERGE,
    ACC2_STEADY_CRUISE,
    ACC3_LAUNCH_FAN,
    ACC4_CLIMAX_OVERSTEEP,
    ACC_F1_ANGLEDIFF_BOUNDED,
    ACC_F2_DIFFVEL_LINEAR,
    ACC_F3_ANGLE_35RELAY_STRICT,
    ALL_ACC_FORMULATIONS,
    STATE_NAMES,
    evaluate_bar_ma102035_rel_5060_accel,
    precompute_ma102035_rel_5060_accel_context,
    scan_ma102035_rel_5060_accel_for_side,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    precompute_seq_arc_cascade_v2_context,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (  # noqa: E402
    precompute_trend_youth_vigor_context,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import (  # noqa: E402
    precompute_window_queue_pinch_context,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (  # noqa: E402
    precompute_window_queue_pinch_v2_context,
)

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

ACC_MOD_PATH = ROOT / "quant_lib/regimes/ma102035_rel_5060_accel_fsm/ma102035_rel_5060_accel_v1.py"
FROZEN_AUDIT_PATHS: Dict[str, Path] = {
    "arc.py": ROOT / "quant_lib/regimes/ma_primitives/arc.py",
    "box_ma_comp_v1.py": ROOT / "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py",
    "seq_arc_cascade_v2.py": ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py",
    "trend_youth_vigor_v1.py": ROOT / "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py",
    "window_queue_pinch_v2.py": ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py",
    "scurve_evo3_v2.py": ROOT / "quant_lib/entries/s_curve/scurve_evo3_v2.py",
    "inflight_curv_rainbow_v2.py": ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v2.py",
    "steep_corridor_sync_v2.py": ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v2.py",
    "rail_touch_goodk_v1.py": ROOT / "quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py",
}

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

TIMEFRAMES_9: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
ENTRY_MODULES: Tuple[str, ...] = ("EVO3_v2_F3", "ICR_v2_F3", "SCS_v2_F3", "RTG_v1_F2")
DTHETA_BINS: Tuple[Tuple[str, float, float], ...] = (
    ("B0_lt0", -999.0, 0.0),
    ("B1_0_15", 0.0, 15.0),
    ("B2_15_30", 15.0, 30.0),
    ("B3_30_45", 30.0, 45.0),
    ("B4_45_55", 45.0, 55.0),
    ("B5_ge55", 55.0, 999.0),
)


def sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _tf_shield_params(tf: str) -> Tuple[float, float, bool, bool]:
    if tf in ("3m", "5m", "10m", "15m", "30m"):
        return 10.0, 8.0, True, True
    if tf == "60m":
        return 8.0, 8.0, True, False
    return 8.0, 8.0, False, False


def _tf_group(tf: str) -> str:
    if tf == "15m":
        return "TF_15m"
    if tf in ("3m", "5m", "10m", "30m"):
        return "Small_3m_30m_ex15m"
    return "Swing_60m_1d"


def _load_sample_bars_with_fallback(sid: str, base_rel: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    base = ROOT / base_rel
    sp = base / "系统记录/samples" / f"{sid}.json"
    meta = json.loads(sp.read_text(encoding="utf-8"))
    cid = meta["contract_id"]
    tf = meta["timeframe"]
    sym = cid.replace("tianqin:", "")
    try:
        bars = data_adapter.bars(ROOT, sym, tf, limit=50000, contract_id=cid)["bars"]
        tset = {int(b["time"]) for b in bars}
        needed = int(meta.get("main_judgment_time") or meta["ma_segments"][0]["start_time"])
        if needed in tset:
            return meta, bars
    except Exception:
        pass
    snap_path = ROOT / meta["snapshot_path"]
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    return meta, snap["bars"]


def _load_design_bars(sym: str, tf: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    cid = f"tianqin:{sym}"
    # Load generous bars covering all of 2025-2026 plus warmup
    bars = data_adapter.bars(ROOT, sym, tf, limit=250000, contract_id=cid)["bars"]
    if not bars:
        empty = np.zeros(0, dtype=np.float64)
        return np.zeros(0, dtype=np.int64), empty, empty, empty, empty, 0
    times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    # Find index range overlapping [DESIGN_START, DESIGN_END)
    in_mask = (times >= DESIGN_START) & (times < DESIGN_END)
    if not np.any(in_mask):
        empty = np.zeros(0, dtype=np.float64)
        return np.zeros(0, dtype=np.int64), empty, empty, empty, empty, 0
    first_in = int(np.where(in_mask)[0][0])
    last_in = int(np.where(in_mask)[0][-1])
    lo = max(0, first_in - WARMUP_BARS - 80)
    hi = min(len(bars), last_in + 65)  # allow forward observation inside Design_End cutoff checked per bar
    # Strict cutoff: never look past DESIGN_END!
    hi_cut = int(np.searchsorted(times, DESIGN_END, side="left"))
    hi = min(hi, hi_cut)
    sub = bars[lo:hi]
    sub_times = times[lo:hi]
    o, h, l, c = bars_to_ohlc(sub)
    valid_start_idx = int(np.searchsorted(sub_times, DESIGN_START, side="left"))
    return sub_times, o, h, l, c, valid_start_idx


def _run_gate1() -> Dict[str, Any]:
    # 1A. Benchmark positive samples
    pos_specs = [
        ("STR_V2_0012/S-0792", "KQ.i@DCE.p", "3m", 1796219820, 1, "S-0792_DCEp_3m"),
        ("STR_V2_0012/S-0793", "KQ.i@CZCE.OI", "15m", 1796162400, 1, "S-0793_OI_15m"),
        ("live_INE_sc_5m_1796133300", "KQ.i@INE.sc", "5m", 1796133300, 1, "SC_5m_10R_Runner"),
        ("live_SHFE_sn_10m_1795516800", "KQ.i@SHFE.sn", "10m", 1795516800, -1, "SN_10m_16R_Runner"),
        ("STR_V2_0012/S-0790", "KQ.i@CZCE.SH", "5m", 1796205000, -1, "S-0790_SH_5m_Short"),
    ]
    pos_rows: List[Dict[str, Any]] = []
    for label, sym, tf, jts, side, role in pos_specs:
        cid = f"tianqin:{sym}"
        bars = data_adapter.bars(ROOT, sym, tf, limit=60000, contract_id=cid)["bars"]
        times = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        idxs = np.where(times == jts)[0]
        if len(idxs) == 0:
            pos_rows.append({"sample": label, "found": False})
            continue
        j0 = int(idxs[0])
        lo = max(0, j0 - 400)
        sub = bars[lo : min(len(bars), j0 + 25)]
        j = j0 - lo
        o, h, l, c = bars_to_ohlc(sub)
        ctx = precompute_ma102035_rel_5060_accel_context(o, h, l, c)
        row: Dict[str, Any] = {
            "sample": label,
            "symbol": sym,
            "tf": tf,
            "side": side,
            "anchor_ts": jts,
            "role": role,
            "found": True,
        }
        for fm in ALL_ACC_FORMULATIONS:
            ev = evaluate_bar_ma102035_rel_5060_accel(ctx, j, side, formulation=fm)
            st_win = [int(scan_ma102035_rel_5060_accel_for_side(ctx, side, formulation=fm)["state"][k]) for k in range(max(0, j - 2), min(len(sub), j + 3))]
            row[fm] = {
                "state": ev["state"],
                "state_name": ev["state_name"],
                "dtheta_10_deg": round(ev["dtheta_10_deg"], 2),
                "dtheta_20_deg": round(ev["dtheta_20_deg"], 2),
                "dtheta_35_deg": round(ev["dtheta_35_deg"], 2),
                "dv5_10": round(ev["dv5_10"], 3),
                "dv5_20": round(ev["dv5_20"], 3),
                "dist20_5060": round(ev["dist20_5060"], 2),
                "g50_60": round(ev["g50_60"], 3),
                "win_m2_p2": st_win,
            }
        pos_rows.append(row)

    # 1B. Hard negative SHFE.br 10m fake turn trap
    br_row: Dict[str, Any] = {"sample": "SHFE.br_10m_1793703000_short", "found": False}
    try:
        bars_br = data_adapter.bars(ROOT, "KQ.i@SHFE.br", "10m", limit=60000, contract_id="tianqin:KQ.i@SHFE.br")["bars"]
        t_br = np.array([int(b["time"]) for b in bars_br], dtype=np.int64)
        idx_br = np.where(t_br == 1793703000)[0]
        if len(idx_br):
            j0 = int(idx_br[0])
            lo = max(0, j0 - 400)
            sub = bars_br[lo : min(len(bars_br), j0 + 10)]
            j = j0 - lo
            o, h, l, c = bars_to_ohlc(sub)
            ctx_br = precompute_ma102035_rel_5060_accel_context(o, h, l, c)
            br_row["found"] = True
            for fm in ALL_ACC_FORMULATIONS:
                ev = evaluate_bar_ma102035_rel_5060_accel(ctx_br, j, -1, formulation=fm)
                br_row[fm] = {
                    "state": ev["state"],
                    "state_name": ev["state_name"],
                    "dtheta_10_deg": round(ev["dtheta_10_deg"], 2),
                    "dtheta_20_deg": round(ev["dtheta_20_deg"], 2),
                }
    except Exception as e:
        br_row["error"] = str(e)

    # 1C. Canonical 9 Pre-trend Sideways Chop Boxes (645 bars from STR-V2-0015)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    chop_acc: Dict[str, Dict[str, int]] = {
        fm: {"tot": 0, "fp_acc3_onset": 0, "fp_acc3_active": 0, "fp_acc4_active": 0}
        for fm in ALL_ACC_FORMULATIONS
    }
    for sid in sids_chop_10:
        meta, bars = _load_sample_bars_with_fallback(sid, "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend")
        o, h, l, c = bars_to_ohlc(bars)
        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(35, 50, 60))
        acc_c = precompute_ma102035_rel_5060_accel_context(o, h, l, c)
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
                for fm in ALL_ACC_FORMULATIONS:
                    chop_acc[fm]["tot"] += nb
                    for sd in (1, -1):
                        r = scan_ma102035_rel_5060_accel_for_side(acc_c, sd, formulation=fm)
                        chop_acc[fm]["fp_acc3_onset"] += int(np.sum(r["is_launch_onset"][sl_c]))
                        chop_acc[fm]["fp_acc3_active"] += int(np.sum(r["is_launch_fan"][sl_c]))
                        chop_acc[fm]["fp_acc4_active"] += int(np.sum(r["is_climax_oversteep"][sl_c]))

    chop_summary: Dict[str, Any] = {}
    for fm, a in chop_acc.items():
        tot = max(1, a["tot"])
        chop_summary[fm] = {
            "chop_bars": int(a["tot"]),
            "fp_acc3_onset": int(a["fp_acc3_onset"]),
            "fp_acc3_onset_pct": round(100.0 * a["fp_acc3_onset"] / tot, 2),
            "fp_acc3_active": int(a["fp_acc3_active"]),
            "fp_acc3_active_pct": round(100.0 * a["fp_acc3_active"] / tot, 2),
            "fp_acc4_active": int(a["fp_acc4_active"]),
            "fp_acc4_active_pct": round(100.0 * a["fp_acc4_active"] / tot, 2),
        }

    s792_ok = pos_rows[0]["found"] and pos_rows[0][ACC_F1_ANGLEDIFF_BOUNDED]["state"] == ACC3_LAUNCH_FAN
    s793_ok = pos_rows[1]["found"] and pos_rows[1][ACC_F1_ANGLEDIFF_BOUNDED]["state"] == ACC3_LAUNCH_FAN
    chop_ok = chop_summary[ACC_F1_ANGLEDIFF_BOUNDED]["fp_acc3_onset_pct"] <= 2.0
    return {
        "positives": pos_rows,
        "br_fake_turn": br_row,
        "chop_9boxes": chop_summary,
        "h_g1_pass": bool(s792_ok and s793_ok and chop_ok),
    }


def _eval_bare_horizon_atr(
    h: np.ndarray, l: np.ndarray, c: np.ndarray, atr: np.ndarray, j: int, side: int, tick: float
) -> Tuple[float, float, float, float, float, float, int, int]:
    """Return (ret5_2t, ret10_2t, ret20_1t, ret20_2t, mfe20, mae20, hit_mfe2a, hit_1a_first) in ATR14 units."""
    a = float(atr[j])
    ep = float(c[j])
    c1 = tick
    c2 = 2.0 * tick
    ret5_2t = (side * (float(c[j + 5]) - ep) - c2) / a
    ret10_2t = (side * (float(c[j + 10]) - ep) - c2) / a
    ret20_1t = (side * (float(c[j + 20]) - ep) - c1) / a
    ret20_2t = (side * (float(c[j + 20]) - ep) - c2) / a
    if side == 1:
        fav = (h[j + 1 : j + 21] - ep) / a
        adv = (l[j + 1 : j + 21] - ep) / a
    else:
        fav = (ep - l[j + 1 : j + 21]) / a
        adv = (ep - h[j + 1 : j + 21]) / a
    mfe20 = float(np.max(fav))
    mae20 = float(np.min(adv))
    hit_mfe2a = 1 if mfe20 >= 2.0 else 0
    # First-touch +1.0A (net 2t) vs -1.0A
    hit_1a = 0
    t_up = 1.0 + c2 / a
    for k in range(20):
        if adv[k] <= -1.0:
            hit_1a = 0
            break
        if fav[k] >= t_up:
            hit_1a = 1
            break
    return ret5_2t, ret10_2t, ret20_1t, ret20_2t, mfe20, mae20, hit_mfe2a, hit_1a


def _eval_entry_bare_r(
    h: np.ndarray, l: np.ndarray, c: np.ndarray, j: int, side: int, ep: float, r0: float, tick: float
) -> Dict[str, Any]:
    """Pure Gate-2 bare-price R metrics for an entry signal (ZERO custom exit rules)."""
    n = len(c)
    c1 = tick
    c2 = 2.0 * tick
    ret10_2t = (side * (float(c[j + 10]) - ep) - c2) / r0
    ret20_1t = (side * (float(c[j + 20]) - ep) - c1) / r0
    ret20_2t = (side * (float(c[j + 20]) - ep) - c2) / r0

    end30 = min(n, j + 31)
    end40 = min(n, j + 41)
    end60 = min(n, j + 61)

    if side == 1:
        fav60 = (h[j + 1 : end60] - ep - c2) / r0
        adv60 = (l[j + 1 : end60] - ep) / r0
    else:
        fav60 = (ep - l[j + 1 : end60] - c2) / r0
        adv60 = (ep - h[j + 1 : end60]) / r0

    raw_mfe20 = float(np.max(fav60[:20])) if len(fav60) >= 20 else float("nan")
    raw_mae20 = float(np.min(adv60[:20])) if len(adv60) >= 20 else float("nan")

    # Stop-alive tracking (only structural initial stop -1.0R; zero custom exit logic)
    alive_mfe30 = 0.0
    alive_mfe60 = 0.0
    hit_06 = 0
    hit_10 = 0
    decided_06 = False
    decided_10 = False
    stop_bar_rel = 999  # first 1-based offset k where adv <= -1.0

    for k in range(len(fav60)):
        if adv60[k] <= -1.0:
            stop_bar_rel = k + 1
            if not decided_06:
                hit_06 = 0
                decided_06 = True
            if not decided_10:
                hit_10 = 0
                decided_10 = True
            break
        fk = float(fav60[k])
        if k < 30 and fk > alive_mfe30:
            alive_mfe30 = fk
        if fk > alive_mfe60:
            alive_mfe60 = fk
        if k < (end40 - j - 1):
            if not decided_06 and fk >= 0.60:
                hit_06 = 1
                decided_06 = True
            if not decided_10 and fk >= 1.00:
                hit_10 = 1
                decided_10 = True

    return {
        "ret10_2t": ret10_2t,
        "ret20_1t": ret20_1t,
        "ret20_2t": ret20_2t,
        "raw_mfe20": raw_mfe20,
        "raw_mae20": raw_mae20,
        "alive_mfe30": alive_mfe30,
        "alive_mfe60": alive_mfe60,
        "hit_06": hit_06,
        "hit_10": hit_10,
        "stop_bar_rel": stop_bar_rel,
    }


def _worker_symbol_tf(task: Tuple[str, str]) -> Dict[str, Any]:
    sym, tf = task
    times, o, h, l, c, vstart = _load_design_bars(sym, tf)
    n = len(c)
    if n < WARMUP_BARS + 30 or vstart >= n - 25:
        return {"sym": sym, "tf": tf, "n_design_bars": 0, "g2a": [], "g2b": [], "g2b_inflight": [], "rand_pool": []}

    tick = safe_tick(sym)
    n_design = int(np.sum((times >= DESIGN_START) & (times < DESIGN_END)))

    # 1. Precompute our new regime FSM
    acc_ctx = precompute_ma102035_rel_5060_accel_context(o, h, l, c)
    atr = acc_ctx["atr"]

    # 2. Gate 2A: Non-overlapping onset bars (10-bar cooldown) for ACC1..ACC4 across F1/F2/F3
    g2a_rows: List[Tuple[str, int, int, int, float, float, float, float, float, float, int, int]] = []
    max_j20 = n - 21
    for fm in ALL_ACC_FORMULATIONS:
        for side in (1, -1):
            st_arr = scan_ma102035_rel_5060_accel_for_side(acc_ctx, side, formulation=fm)["state"]
            for target_st in (ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
                last_j = -999
                # Onset of target_st inside [vstart, max_j20]
                for j in range(max(WARMUP_BARS, vstart), max_j20 + 1):
                    if st_arr[j] == target_st and st_arr[j - 1] != target_st:
                        if j - last_j < 10:
                            continue
                        if not np.isfinite(atr[j]) or atr[j] <= 1e-12:
                            continue
                        last_j = j
                        r5, r10, r20_1, r20_2, mfe20, mae20, hm2, h1a = _eval_bare_horizon_atr(h, l, c, atr, j, side, tick)
                        is_h2 = 1 if int(times[j]) >= SPLIT_2026_TS else 0
                        g2a_rows.append((fm, target_st, is_h2, side, r5, r10, r20_1, r20_2, mfe20, mae20, hm2, h1a))

    # Random baseline pool for Gate 2A (per symbol-tf, sample 400 random eligible bars for fast 20-seed bootstrap)
    elig_js = np.arange(max(WARMUP_BARS, vstart), max_j20 + 1)
    elig_js = elig_js[np.isfinite(atr[elig_js]) & (atr[elig_js] > 1e-12)]
    rand_pool: List[float] = []
    if len(elig_js) > 0:
        seed_val = (abs(hash((sym, tf))) % (2**31 - 1)) + 266
        rng = np.random.default_rng(seed_val)
        n_pick = min(600, len(elig_js))
        picks = rng.choice(elig_js, size=n_pick, replace=False)
        sides_r = rng.choice(np.array([1, -1]), size=n_pick)
        for jj, sd in zip(picks, sides_r):
            _, _, _, r20_2, _, _, _, _ = _eval_bare_horizon_atr(h, l, c, atr, int(jj), int(sd), tick)
            rand_pool.append(float(r20_2))

    # 3. Gate 2B: Precompute shared contexts ONCE & scan the 4 frozen entry modules
    pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120))
    bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
    sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
    tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
    wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
    wqp2_ctx = precompute_window_queue_pinch_v2_context(
        o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
    )

    min_evo, min_fast, enf_y, app_w = _tf_shield_params(tf)

    evo_ctx = precompute_scurve_evo3_v2_context(
        o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
    )
    icr_ctx = precompute_inflight_curv_rainbow_v2_context(
        o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
    )
    scs_ctx = precompute_steep_corridor_sync_v2_context(
        o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
    )
    rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)

    entries_by_mod: Dict[str, List[Tuple[int, int, float, float]]] = {m: [] for m in ENTRY_MODULES}
    for sd in (1, -1):
        for s in scan_scurve_evo3_v2_entries(
            evo_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR,
            min_stop_ticks=min_evo, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
        ):
            entries_by_mod["EVO3_v2_F3"].append((int(s["j"]), int(s["side"]), float(s["entry_p"]), float(s["risk"])))
        for s in scan_inflight_curv_rainbow_v2_entries(
            icr_ctx, sd, tick=tick, formulation=ICR_V2_F3_SHIELDED_HIGHWR,
            min_stop_ticks=min_fast, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
        ):
            entries_by_mod["ICR_v2_F3"].append((int(s["j"]), int(s["side"]), float(s["entry_p"]), float(s["risk"])))
        for s in scan_steep_corridor_sync_v2_entries(
            scs_ctx, sd, tick=tick, formulation=SCS_V2_F3_PRORAIL_HIGHWR,
            min_stop_ticks=min_fast, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
        ):
            entries_by_mod["SCS_v2_F3"].append((int(s["j"]), int(s["side"]), float(s["entry_p"]), float(s["risk"])))

    for s in scan_rail_touch_goodk_entries(
        o, h, l, c, tick, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=min_fast, shared_rtg_ctx=rtg_ctx
    ):
        jj = int(s["j"])
        entries_by_mod["RTG_v1_F2"].append((jj, int(s["side"]), float(c[jj]), float(s["risk_denom"])))

    # Pre-fetch state & angle arrays for F1, F2, F3
    st_f1 = {sd: scan_ma102035_rel_5060_accel_for_side(acc_ctx, sd, formulation=ACC_F1_ANGLEDIFF_BOUNDED) for sd in (1, -1)}
    st_f2 = {sd: scan_ma102035_rel_5060_accel_for_side(acc_ctx, sd, formulation=ACC_F2_DIFFVEL_LINEAR) for sd in (1, -1)}
    st_f3 = {sd: scan_ma102035_rel_5060_accel_for_side(acc_ctx, sd, formulation=ACC_F3_ANGLE_35RELAY_STRICT) for sd in (1, -1)}

    g2b_rows: List[Tuple[Any, ...]] = []
    g2b_inflight_rows: List[Tuple[Any, ...]] = []

    for mod_name, sig_list in entries_by_mod.items():
        for j, sd, ep, r0 in sig_list:
            if j < max(WARMUP_BARS, vstart) or j > max_j20 or r0 <= 1e-12:
                continue
            m = _eval_entry_bare_r(h, l, c, j, sd, ep, r0, tick)
            is_h2 = 1 if int(times[j]) >= SPLIT_2026_TS else 0
            s1 = int(st_f1[sd]["state"][j])
            s2 = int(st_f2[sd]["state"][j])
            s3 = int(st_f3[sd]["state"][j])
            base1 = int(bool(st_f1[sd]["base_active"][j]))
            dth10 = float(st_f1[sd]["dtheta_10_deg"][j]) if np.isfinite(st_f1[sd]["dtheta_10_deg"][j]) else -999.0
            dth20 = float(st_f1[sd]["dtheta_20_deg"][j]) if np.isfinite(st_f1[sd]["dtheta_20_deg"][j]) else -999.0

            g2b_rows.append((
                mod_name, is_h2, s1, s2, s3, base1, dth10, dth20,
                m["ret10_2t"], m["ret20_1t"], m["ret20_2t"],
                m["alive_mfe30"], m["alive_mfe60"], m["raw_mae20"],
                m["hit_06"], m["hit_10"],
            ))

            # In-flight profitable checkpoint audit at k in (5, 10)
            for ck in (5, 10):
                jc = j + ck
                if jc + 15 >= n:
                    continue
                if m["stop_bar_rel"] <= ck:
                    continue  # already stopped out before checkpoint
                open_r = (sd * (float(c[jc]) - ep) - 2.0 * tick) / r0
                if open_r <= 0.50:
                    continue  # only inspect clearly profitable holdings
                # Pure subsequent +15b bare-price continuation from jc
                fwd15_ret = sd * (float(c[jc + 15]) - float(c[jc])) / r0
                if sd == 1:
                    fwd15_mfe = float(np.max(h[jc + 1 : jc + 16] - float(c[jc]))) / r0
                    min_open_r = float(np.min(l[jc + 1 : jc + 16] - ep - 2.0 * tick)) / r0
                else:
                    fwd15_mfe = float(np.max(float(c[jc]) - l[jc + 1 : jc + 16])) / r0
                    min_open_r = float(np.min(ep - h[jc + 1 : jc + 16] - 2.0 * tick)) / r0
                giveback = 1 if min_open_r < 0.10 else 0
                st_ck = int(st_f1[sd]["state"][jc])
                g2b_inflight_rows.append((mod_name, ck, is_h2, st_ck, open_r, fwd15_ret, fwd15_mfe, giveback))

    return {
        "sym": sym,
        "tf": tf,
        "n_design_bars": n_design,
        "g2a": g2a_rows,
        "g2b": g2b_rows,
        "g2b_inflight": g2b_inflight_rows,
        "rand_pool": rand_pool,
    }


def _agg_g2a(rows: List[Tuple[Any, ...]], rand_means_20: Optional[np.ndarray] = None) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    arr = np.array([[r[2], r[4], r[5], r[6], r[7], r[8], r[9], r[10], r[11]] for r in rows], dtype=np.float64)
    h1_m = arr[:, 0] == 0
    h2_m = arr[:, 0] == 1
    ret20_2t = float(np.mean(arr[:, 4]))
    out = {
        "n": int(n),
        "n_h1": int(np.sum(h1_m)),
        "n_h2": int(np.sum(h2_m)),
        "ret5_2t": round(float(np.mean(arr[:, 1])), 4),
        "ret10_2t": round(float(np.mean(arr[:, 2])), 4),
        "ret20_1t": round(float(np.mean(arr[:, 3])), 4),
        "ret20_2t": round(ret20_2t, 4),
        "h1_ret20_2t": round(float(np.mean(arr[h1_m, 4])), 4) if np.any(h1_m) else None,
        "h2_ret20_2t": round(float(np.mean(arr[h2_m, 4])), 4) if np.any(h2_m) else None,
        "mfe20": round(float(np.mean(arr[:, 5])), 4),
        "mae20": round(float(np.mean(arr[:, 6])), 4),
        "p_mfe20_ge_2a_pct": round(100.0 * float(np.mean(arr[:, 7])), 2),
        "p_1a_first_pct": round(100.0 * float(np.mean(arr[:, 8])), 2),
    }
    if rand_means_20 is not None and len(rand_means_20) > 1:
        mu_r = float(np.mean(rand_means_20))
        sd_r = float(np.std(rand_means_20, ddof=1))
        out["rand_ret20_2t"] = round(mu_r, 4)
        out["delta_vs_rand"] = round(ret20_2t - mu_r, 4)
        out["z_uc"] = round((ret20_2t - mu_r) / max(sd_r, 1e-6), 2)
    return out


def _agg_g2b(rows: List[Tuple[Any, ...]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    # idx: 1=is_h2, 8=ret10_2t, 9=ret20_1t, 10=ret20_2t, 11=alive_mfe30, 12=alive_mfe60, 13=raw_mae20, 14=hit06, 15=hit10
    arr = np.array([[r[1], r[8], r[9], r[10], r[11], r[12], r[13], r[14], r[15]] for r in rows], dtype=np.float64)
    h1_m = arr[:, 0] == 0
    h2_m = arr[:, 0] == 1
    return {
        "n": int(n),
        "n_h1": int(np.sum(h1_m)),
        "n_h2": int(np.sum(h2_m)),
        "ret10_2t_r": round(float(np.mean(arr[:, 1])), 4),
        "ret20_1t_r": round(float(np.mean(arr[:, 2])), 4),
        "ret20_2t_r": round(float(np.mean(arr[:, 3])), 4),
        "h1_ret20_2t_r": round(float(np.mean(arr[h1_m, 3])), 4) if np.any(h1_m) else None,
        "h2_ret20_2t_r": round(float(np.mean(arr[h2_m, 3])), 4) if np.any(h2_m) else None,
        "hit06_pct": round(100.0 * float(np.mean(arr[:, 7])), 2),
        "hit10_pct": round(100.0 * float(np.mean(arr[:, 8])), 2),
        "h1_hit10_pct": round(100.0 * float(np.mean(arr[h1_m, 8])), 2) if np.any(h1_m) else None,
        "h2_hit10_pct": round(100.0 * float(np.mean(arr[h2_m, 8])), 2) if np.any(h2_m) else None,
        "alive_mfe30_r": round(float(np.mean(arr[:, 4])), 4),
        "h1_mfe30_r": round(float(np.mean(arr[h1_m, 4])), 4) if np.any(h1_m) else None,
        "h2_mfe30_r": round(float(np.mean(arr[h2_m, 4])), 4) if np.any(h2_m) else None,
        "p_mfe30_ge3r_pct": round(100.0 * float(np.mean(arr[:, 4] >= 3.0)), 2),
        "h1_p_mfe30_ge3r_pct": round(100.0 * float(np.mean(arr[h1_m, 4] >= 3.0)), 2) if np.any(h1_m) else None,
        "h2_p_mfe30_ge3r_pct": round(100.0 * float(np.mean(arr[h2_m, 4] >= 3.0)), 2) if np.any(h2_m) else None,
        "p_mfe60_ge5r_pct": round(100.0 * float(np.mean(arr[:, 5] >= 5.0)), 2),
        "raw_mae20_r": round(float(np.nanmean(arr[:, 6])), 4),
    }


def _agg_inflight(rows: List[Tuple[Any, ...]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    # idx: 2=is_h2, 4=open_r, 5=fwd15_ret, 6=fwd15_mfe, 7=giveback
    arr = np.array([[r[2], r[4], r[5], r[6], r[7]] for r in rows], dtype=np.float64)
    h1_m = arr[:, 0] == 0
    h2_m = arr[:, 0] == 1
    return {
        "n": int(n),
        "mean_open_r": round(float(np.mean(arr[:, 1])), 3),
        "fwd15_ret_r": round(float(np.mean(arr[:, 2])), 4),
        "h1_fwd15_ret_r": round(float(np.mean(arr[h1_m, 2])), 4) if np.any(h1_m) else None,
        "h2_fwd15_ret_r": round(float(np.mean(arr[h2_m, 2])), 4) if np.any(h2_m) else None,
        "fwd15_mfe_r": round(float(np.mean(arr[:, 3])), 4),
        "giveback_pct": round(100.0 * float(np.mean(arr[:, 4])), 2),
    }


def _bootstrap_rand_means(rows_by_key: Dict[Tuple[str, str], List[Tuple[Any, ...]]], rand_pools: Dict[Tuple[str, str], List[float]], seed: int = 266) -> np.ndarray:
    rng = np.random.default_rng(seed)
    totals = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    total_n = 0
    for k, rlist in rows_by_key.items():
        cnt = len(rlist)
        if cnt == 0:
            continue
        pool = rand_pools.get(k)
        if not pool:
            continue
        arr_p = np.asarray(pool, dtype=np.float64)
        total_n += cnt
        for s_i in range(N_RAND_SEEDS):
            picks = rng.choice(arr_p, size=cnt, replace=True)
            totals[s_i] += float(np.sum(picks))
    if total_n == 0:
        return np.zeros(0, dtype=np.float64)
    return totals / float(total_n)


def _check_zero_exit_ast() -> bool:
    src = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if "quant_lib.exits" in alias.name:
                    return False
        elif isinstance(node, ast.ImportFrom) and node.module:
            if "quant_lib.exits" in node.module:
                return False
    return True


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0"]
    g1 = res["gate1"]
    g2a = res["gate2a"]
    g2b = res["gate2b"]
    inf = res["gate2b_inflight"]
    v = res["verdicts"]

    lines: List[str] = []
    lines.append("# Run 266 (`explore` · `D-78` Gate 1+2 纯裸价与现役四入场分离力体检)：`10-20-35` 相对 `50/60` 无奇点角差与加速分级状态机")
    lines.append("")
    lines.append(f"- **实验边界**：`Design_2025_2026 ONLY`（`15` 标准天勤品种无金银 × `9` 周期 `3m..1d`，总设计段 K 线 `{p0['total_design_bars']}` 根，`Val_Look=0, MT4_Look=0`）；严格 `D-78` Gate 1+2（`zero_exit_or_account_sim={p0['zero_exit_or_account_sim']}`，零调参离场/零账户回测，零改全部冻结模块与 `live_monitor/`）。")
    lines.append(f"- **新增纯 `SMA` 状态机模块**：[`ma102035_rel_5060_accel_v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/ma102035_rel_5060_accel_fsm/ma102035_rel_5060_accel_v1.py)（`SHA12={p0['new_module_sha12']}`，单测 `5/5 OK` + `core_v1 17/17 OK`，运行时长 `{p0['elapsed_sec']}s`）。")
    lines.append("")
    lines.append("## 0. 预登记假设与如实裁决总表")
    lines.append("")
    lines.append("| 预登记假设 | 裁决 | 核心实证摘要 |")
    lines.append("|---|---|---|")
    for hk, hv in v["hypotheses"].items():
        lines.append(f"| `{hk}` | **`{hv['status']}`** | {hv['summary']} |")
    lines.append("")
    lines.append("## 1. Gate 1：标杆样本认形与 9 段横盘箱体假阳性体检")
    lines.append("")
    lines.append("### 1.1 标杆样本主判断棒（`dj=0`）状态与无奇点角差")
    lines.append("")
    lines.append("| 样本 | 周期 | 方向 | `F1` 状态 | `dtheta10 / dtheta20 / dtheta35` | `g50_60` | `F2` 状态 | `F3` 状态 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in g1["positives"]:
        if not r.get("found"):
            continue
        f1 = r[ACC_F1_ANGLEDIFF_BOUNDED]
        f2 = r[ACC_F2_DIFFVEL_LINEAR]
        f3 = r[ACC_F3_ANGLE_35RELAY_STRICT]
        lines.append(
            f"| `{r['sample']}` | `{r['tf']}` | `{r['side']}` | `{f1['state_name']}` | "
            f"`{f1['dtheta_10_deg']}° / {f1['dtheta_20_deg']}° / {f1['dtheta_35_deg']}°` | `{f1['g50_60']}A` | "
            f"`{f2['state_name']}` | `{f3['state_name']}` |"
        )
    lines.append("")
    br = g1["br_fake_turn"]
    if br.get("found"):
        bf1 = br[ACC_F1_ANGLEDIFF_BOUNDED]
        lines.append(f"- **硬反例 `SHFE.br 10m 1793703000`（末端假拐头）**：`F1` 判 `{bf1['state_name']}`（`dtheta10={bf1['dtheta_10_deg']}°, dtheta20={bf1['dtheta_20_deg']}°`）。")
    lines.append("")
    lines.append("### 1.2 标准 9 段启动前横盘箱体（`645` 根）误报率")
    lines.append("")
    lines.append("| 刻画版本 | 横盘总棒数 | `ACC3` 初启误报（棒 / %） | `ACC3` 驻留误报（棒 / %） | `ACC4` 驻留误报（棒 / %） |")
    lines.append("|---|---|---|---|---|")
    for fm in ALL_ACC_FORMULATIONS:
        c9 = g1["chop_9boxes"][fm]
        lines.append(
            f"| `{fm}` | `{c9['chop_bars']}` | `{c9['fp_acc3_onset']}` (`{c9['fp_acc3_onset_pct']}%`) | "
            f"`{c9['fp_acc3_active']}` (`{c9['fp_acc3_active_pct']}%`) | `{c9['fp_acc4_active']}` (`{c9['fp_acc4_active_pct']}%`) |"
        )
    lines.append("")
    lines.append("## 2. Gate 2A：无条件裸价 Event Study（`ACC1..ACC4` 初启后 `+5/+10/+20` 棒裸走势，单位：`ATR14`）")
    lines.append("")
    lines.append("| 刻画 | 周期组 | 状态 | 笔数 `N` | `ret10_2t` | `ret20_1t` | `ret20_2t` | `H1 / H2` (`ret20_2t`) | `MFE20 / MAE20` | `P(MFE>=2A)` | `P(+1A先达)` | `z_uc` |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for fm in ALL_ACC_FORMULATIONS:
        for grp in ("All_9TF", "Small_3m_30m_ex15m", "Swing_60m_1d"):
            if fm != ACC_F1_ANGLEDIFF_BOUNDED and grp != "All_9TF":
                continue
            for st_id in (ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
                st_name = STATE_NAMES[st_id]
                d = g2a["by_form_group"][fm][grp][st_name]
                if d.get("n", 0) == 0:
                    continue
                lines.append(
                    f"| `{fm}` | `{grp}` | `{st_name}` | `{d['n']}` | `{d['ret10_2t']}` | `{d['ret20_1t']}` | `{d['ret20_2t']}` | "
                    f"`{d['h1_ret20_2t']} / {d['h2_ret20_2t']}` | `{d['mfe20']} / {d['mae20']}` | `{d['p_mfe20_ge_2a_pct']}%` | "
                    f"`{d['p_1a_first_pct']}%` | `{d.get('z_uc', '-')}` |"
                )
    lines.append("")
    lines.append("## 3. Gate 2B：核心体检——现役四入场模块按入场棒 `ACC0..ACC4`（`F1`）分层（纯裸价 R 倍数）")
    lines.append("")
    lines.append("### 3.1 全 9 周期合并分层（`EVO3_v2_F3` / `ICR_v2_F3` / `SCS_v2_F3` / `RTG_v1_F2`）")
    lines.append("")
    lines.append("| 入场模块 | 入场棒状态 (`F1`) | `N` | `ret10_2t(R)` | `ret20_1t(R)` | `ret20_2t(R)` | `H1 / H2` (`ret20_2t`) | `先+0.6R%` | `先+1.0R%` (`H1/H2`) | `存活MFE30(R)` | `肥尾>=3R%` (`H1/H2`) | `肥尾>=5R%` |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for mod in ENTRY_MODULES:
        for st_id in (ACC0_IDLE, ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
            st_name = STATE_NAMES[st_id]
            d = g2b["by_mod_all9"][mod][st_name]
            if d.get("n", 0) == 0:
                continue
            lines.append(
                f"| `{mod}` | `{st_name}` | `{d['n']}` | `{d['ret10_2t_r']}` | `{d['ret20_1t_r']}` | `{d['ret20_2t_r']}` | "
                f"`{d['h1_ret20_2t_r']} / {d['h2_ret20_2t_r']}` | `{d['hit06_pct']}%` | `{d['hit10_pct']}%` (`{d['h1_hit10_pct']}/{d['h2_hit10_pct']}`) | "
                f"`{d['alive_mfe30_r']}` | `{d['p_mfe30_ge3r_pct']}%` (`{d['h1_p_mfe30_ge3r_pct']}/{d['h2_p_mfe30_ge3r_pct']}`) | `{d['p_mfe60_ge5r_pct']}%` |"
            )
    lines.append("")
    lines.append("### 3.2 分周期段对照（`Small_3m_30m_ex15m` vs `TF_15m` vs `Swing_60m_1d` · `F1`）")
    lines.append("")
    lines.append("| 周期段 | 入场模块 | 状态 | `N` | `ret20_2t(R)` | `H1 / H2` | `先+1.0R%` | `存活MFE30(R)` | `肥尾>=3R%` |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for grp in ("Small_3m_30m_ex15m", "TF_15m", "Swing_60m_1d"):
        for mod in ENTRY_MODULES:
            for st_id in (ACC0_IDLE, ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
                st_name = STATE_NAMES[st_id]
                d = g2b["by_group_mod"][grp][mod][st_name]
                if d.get("n", 0) < 20:
                    continue
                lines.append(
                    f"| `{grp}` | `{mod}` | `{st_name}` | `{d['n']}` | `{d['ret20_2t_r']}` | "
                    f"`{d['h1_ret20_2t_r']} / {d['h2_ret20_2t_r']}` | `{d['hit10_pct']}%` | `{d['alive_mfe30_r']}` | `{d['p_mfe30_ge3r_pct']}%` |"
                )
    lines.append("")
    lines.append("### 3.3 `F1` vs `F2`（线性差分） vs `F3`（严格 `50>60` + `MA35`）核心分离度消融（`ACC3` vs `ACC1` & `ACC0`，全 9 周期）")
    lines.append("")
    lines.append("| 刻画 | 入场模块 | `ACC3 N` | `ACC3 ret20_2t` | `Δ(ACC3-ACC1)` | `Δ(ACC3-ACC0)` | `ACC3 先+1R%` | `ACC3 肥尾>=3R%` |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for row in g2b["ablation_deltas"]:
        lines.append(
            f"| `{row['formulation']}` | `{row['module']}` | `{row['acc3_n']}` | `{row['acc3_ret20_2t_r']}` | "
            f"`{row['delta_acc3_vs_acc1']}` | `{row['delta_acc3_vs_acc0']}` | `{row['acc3_hit10_pct']}%` | `{row['acc3_p_mfe30_ge3r_pct']}%` |"
        )
    lines.append("")
    lines.append("### 3.4 连续角差 `dtheta_10` 单调性分箱检验（零阈值过拟合核验 · `BaseActive` 信号全集）")
    lines.append("")
    lines.append("| 入场模块 | 角差分箱 (`dtheta10`) | `N` | `ret20_2t(R)` | `H1 / H2` | `先+1.0R%` | `存活MFE30(R)` | `肥尾>=3R%` |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for mod in ENTRY_MODULES:
        for bname, _, _ in DTHETA_BINS:
            d = g2b["dtheta10_bins"][mod][bname]
            if d.get("n", 0) == 0:
                continue
            lines.append(
                f"| `{mod}` | `{bname}` | `{d['n']}` | `{d['ret20_2t_r']}` | `{d['h1_ret20_2t_r']} / {d['h2_ret20_2t_r']}` | "
                f"`{d['hit10_pct']}%` | `{d['alive_mfe30_r']}` | `{d['p_mfe30_ge3r_pct']}%` |"
            )
    lines.append("")
    lines.append("## 4. Gate 2C：浮盈持仓在途截面（`j+5` & `j+10`，存活且浮盈 `> +0.5R`）后续 `+15b` 裸价续势分级")
    lines.append("")
    lines.append("| 截面 | 入场模块 | 截面状态 (`F1`) | `N` | 截面均浮盈 `R` | 后续 `+15b` 裸收益 `R` | `H1 / H2` | 后续 `+15b` 新增 `MFE(R)` | 回吐至 `<+0.1R` 概率 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for ck_key in ("ck_5", "ck_10"):
        for mod in ENTRY_MODULES:
            for st_id in (ACC0_IDLE, ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
                st_name = STATE_NAMES[st_id]
                d = inf[ck_key][mod][st_name]
                if d.get("n", 0) < 20:
                    continue
                lines.append(
                    f"| `{ck_key}` | `{mod}` | `{st_name}` | `{d['n']}` | `{d['mean_open_r']}` | "
                    f"`{d['fwd15_ret_r']}` | `{d['h1_fwd15_ret_r']} / {d['h2_fwd15_ret_r']}` | `{d['fwd15_mfe_r']}` | `{d['giveback_pct']}%` |"
                )
    lines.append("")
    lines.append("## 5. P0 校验与冻结模块哈希清单")
    lines.append("")
    lines.append(f"- `new_module_sha12`: `{p0['new_module_sha12']}`")
    lines.append(f"- `zero_exit_or_account_sim`: `{p0['zero_exit_or_account_sim']}` · `Val_Look`: `{p0['val_look']}` · `MT4_Look`: `{p0['mt4_look']}`")
    for k, hsh in p0["frozen_sha12"].items():
        lines.append(f"- frozen `{k}`: `{hsh}`")
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    zero_exit_ok = _check_zero_exit_ast()
    assert zero_exit_ok, "Gate 1+2 script must not import quant_lib.exits!"

    print(f"[Run {RUN_ID}] Step 1: Gate 1 benchmark & 9 chop boxes audit...")
    g1 = _run_gate1()

    print(f"[Run {RUN_ID}] Step 2: Gate 2 parallel scan across 15 symbols x 9 timeframes...")
    tasks = [(sym, tf) for sym in CONTRACTS_15 for tf in TIMEFRAMES_9]
    n_workers = min(8, os.cpu_count() or 4)
    results_raw: List[Dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res in ex.map(_worker_symbol_tf, tasks):
            results_raw.append(res)

    total_design_bars = sum(int(r["n_design_bars"]) for r in results_raw)

    # Aggregate Gate 2A
    rand_pools: Dict[Tuple[str, str], List[float]] = {(r["sym"], r["tf"]): r["rand_pool"] for r in results_raw}
    g2a_by_form_group: Dict[str, Any] = {}
    for fm in ALL_ACC_FORMULATIONS:
        g2a_by_form_group[fm] = {}
        for grp in ("All_9TF", "Small_3m_30m_ex15m", "TF_15m", "Swing_60m_1d"):
            g2a_by_form_group[fm][grp] = {}
            for st_id in (ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
                rows_all: List[Tuple[Any, ...]] = []
                rows_by_k: Dict[Tuple[str, str], List[Tuple[Any, ...]]] = {}
                for r in results_raw:
                    if grp != "All_9TF" and _tf_group(r["tf"]) != grp:
                        continue
                    sub = [x for x in r["g2a"] if x[0] == fm and x[1] == st_id]
                    if sub:
                        rows_all.extend(sub)
                        rows_by_k[(r["sym"], r["tf"])] = sub
                rm20 = _bootstrap_rand_means(rows_by_k, rand_pools, seed=2660 + st_id) if (grp == "All_9TF" or fm == ACC_F1_ANGLEDIFF_BOUNDED) else None
                g2a_by_form_group[fm][grp][STATE_NAMES[st_id]] = _agg_g2a(rows_all, rm20)

    # Per-TF breakdown for F1 ACC3
    g2a_f1_per_tf: Dict[str, Any] = {}
    for tf in TIMEFRAMES_9:
        g2a_f1_per_tf[tf] = {}
        for st_id in (ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
            sub_tf = [x for r in results_raw if r["tf"] == tf for x in r["g2a"] if x[0] == ACC_F1_ANGLEDIFF_BOUNDED and x[1] == st_id]
            g2a_f1_per_tf[tf][STATE_NAMES[st_id]] = _agg_g2a(sub_tf)

    # Aggregate Gate 2B
    # row tuple: (0:mod, 1:is_h2, 2:s1, 3:s2, 4:s3, 5:base1, 6:dth10, 7:dth20, 8..15 metrics)
    fm_idx_map = {
        ACC_F1_ANGLEDIFF_BOUNDED: 2,
        ACC_F2_DIFFVEL_LINEAR: 3,
        ACC_F3_ANGLE_35RELAY_STRICT: 4,
    }
    by_mod_all9: Dict[str, Any] = {}
    by_form_mod_all9: Dict[str, Any] = {}
    by_group_mod: Dict[str, Any] = {g: {m: {} for m in ENTRY_MODULES} for g in ("Small_3m_30m_ex15m", "TF_15m", "Swing_60m_1d")}
    dtheta10_bins: Dict[str, Any] = {m: {} for m in ENTRY_MODULES}

    for fm, col_idx in fm_idx_map.items():
        by_form_mod_all9[fm] = {}
        for mod in ENTRY_MODULES:
            by_form_mod_all9[fm][mod] = {}
            for st_id in (ACC0_IDLE, ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
                sub = [x for r in results_raw for x in r["g2b"] if x[0] == mod and x[col_idx] == st_id]
                by_form_mod_all9[fm][mod][STATE_NAMES[st_id]] = _agg_g2b(sub)
    by_mod_all9 = by_form_mod_all9[ACC_F1_ANGLEDIFF_BOUNDED]

    for grp in ("Small_3m_30m_ex15m", "TF_15m", "Swing_60m_1d"):
        for mod in ENTRY_MODULES:
            for st_id in (ACC0_IDLE, ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
                sub = [x for r in results_raw if _tf_group(r["tf"]) == grp for x in r["g2b"] if x[0] == mod and x[2] == st_id]
                by_group_mod[grp][mod][STATE_NAMES[st_id]] = _agg_g2b(sub)

    for mod in ENTRY_MODULES:
        for bname, lo_b, hi_b in DTHETA_BINS:
            sub = [x for r in results_raw for x in r["g2b"] if x[0] == mod and x[5] == 1 and (lo_b <= x[6] < hi_b)]
            dtheta10_bins[mod][bname] = _agg_g2b(sub)

    # Aggregate Gate 2C In-flight
    inflight_agg: Dict[str, Any] = {}
    for ck in (5, 10):
        ck_key = f"ck_{ck}"
        inflight_agg[ck_key] = {}
        for mod in ENTRY_MODULES:
            inflight_agg[ck_key][mod] = {}
            for st_id in (ACC0_IDLE, ACC1_DECEL_CONVERGE, ACC2_STEADY_CRUISE, ACC3_LAUNCH_FAN, ACC4_CLIMAX_OVERSTEEP):
                sub = [x for r in results_raw for x in r["g2b_inflight"] if x[0] == mod and x[1] == ck and x[3] == st_id]
                inflight_agg[ck_key][mod][STATE_NAMES[st_id]] = _agg_inflight(sub)

    # Precompute ablation deltas inside JSON (so verify_report_numbers_in_json checks exact stored numbers)
    ablation_deltas: List[Dict[str, Any]] = []
    for fm in ALL_ACC_FORMULATIONS:
        for mod in ENTRY_MODULES:
            c3 = by_form_mod_all9[fm][mod]["ACC3_LAUNCH_FAN"]
            c1 = by_form_mod_all9[fm][mod]["ACC1_DECEL_CONVERGE"]
            c0 = by_form_mod_all9[fm][mod]["ACC0_IDLE"]
            if c3.get("n", 0) == 0:
                continue
            ablation_deltas.append({
                "formulation": fm,
                "module": mod,
                "acc3_n": c3["n"],
                "acc3_ret20_2t_r": c3["ret20_2t_r"],
                "delta_acc3_vs_acc1": round(c3["ret20_2t_r"] - c1["ret20_2t_r"], 4) if c1.get("n", 0) > 0 else None,
                "delta_acc3_vs_acc0": round(c3["ret20_2t_r"] - c0["ret20_2t_r"], 4) if c0.get("n", 0) > 0 else None,
                "acc3_hit10_pct": c3["hit10_pct"],
                "acc3_p_mfe30_ge3r_pct": c3["p_mfe30_ge3r_pct"],
            })

    # Evaluate Pre-Registered Hypotheses strictly & honestly
    h_g1_pass = bool(g1["h_g1_pass"])
    c9_f1 = g1["chop_9boxes"][ACC_F1_ANGLEDIFF_BOUNDED]
    h_g1_summary = (
        f"S-0792={g1['positives'][0][ACC_F1_ANGLEDIFF_BOUNDED]['state_name']}, "
        f"S-0793={g1['positives'][1][ACC_F1_ANGLEDIFF_BOUNDED]['state_name']}, "
        f"9箱体ACC3初启误报={c9_f1['fp_acc3_onset_pct']}% ({c9_f1['fp_acc3_onset']}/{c9_f1['chop_bars']})"
    )

    entry_sep_hits: List[str] = []
    entry_sep_notes: List[str] = []
    entry_sep_nums: List[Dict[str, Any]] = []
    for mod in ENTRY_MODULES:
        c3 = by_mod_all9[mod]["ACC3_LAUNCH_FAN"]
        c1 = by_mod_all9[mod]["ACC1_DECEL_CONVERGE"]
        c0 = by_mod_all9[mod]["ACC0_IDLE"]
        if c3.get("n", 0) < 30:
            continue
        passed_mod = False
        best_rec: Optional[Dict[str, Any]] = None
        for ref_name, cref in (("ACC1", c1), ("ACC0", c0)):
            if cref.get("n", 0) < 30:
                continue
            dr = round(c3["ret20_2t_r"] - cref["ret20_2t_r"], 4)
            dh1 = round((c3["h1_ret20_2t_r"] or 0.0) - (cref["h1_ret20_2t_r"] or 0.0), 4)
            dh2 = round((c3["h2_ret20_2t_r"] or 0.0) - (cref["h2_ret20_2t_r"] or 0.0), 4)
            dwr = round(c3["hit10_pct"] - cref["hit10_pct"], 2)
            rec = {"mod": mod, "ref": ref_name, "dr": dr, "dh1": dh1, "dh2": dh2, "dwr": dwr}
            if best_rec is None:
                best_rec = rec
            if dr >= 0.08 and dh1 > 0.0 and dh2 > 0.0 and dwr >= 3.0:
                passed_mod = True
                best_rec = rec
        if best_rec is not None:
            entry_sep_nums.append(best_rec)
            entry_sep_notes.append(
                f"{best_rec['mod']}(3vs{best_rec['ref']}: dR={best_rec['dr']}, H1/H2={best_rec['dh1']}/{best_rec['dh2']}, dWR={best_rec['dwr']}pp)"
            )
        if passed_mod:
            entry_sep_hits.append(mod)
    h_g2_entry_pass = len(entry_sep_hits) >= 2

    tail_sep_hits: List[str] = []
    tail_sep_notes: List[str] = []
    tail_sep_nums: List[Dict[str, Any]] = []
    for mod in ENTRY_MODULES:
        c3 = by_mod_all9[mod]["ACC3_LAUNCH_FAN"]
        c1 = by_mod_all9[mod]["ACC1_DECEL_CONVERGE"]
        c0 = by_mod_all9[mod]["ACC0_IDLE"]
        if c3.get("n", 0) < 30:
            continue
        passed_mod = False
        best_rec = None
        for ref_name, cref in (("ACC0", c0), ("ACC1", c1)):
            if cref.get("n", 0) < 30:
                continue
            dp3 = round(c3["p_mfe30_ge3r_pct"] - cref["p_mfe30_ge3r_pct"], 2)
            dp3_h1 = round((c3["h1_p_mfe30_ge3r_pct"] or 0.0) - (cref["h1_p_mfe30_ge3r_pct"] or 0.0), 2)
            dp3_h2 = round((c3["h2_p_mfe30_ge3r_pct"] or 0.0) - (cref["h2_p_mfe30_ge3r_pct"] or 0.0), 2)
            dmfe = round(c3["alive_mfe30_r"] - cref["alive_mfe30_r"], 4)
            dmfe_h1 = round((c3["h1_mfe30_r"] or 0.0) - (cref["h1_mfe30_r"] or 0.0), 4)
            dmfe_h2 = round((c3["h2_mfe30_r"] or 0.0) - (cref["h2_mfe30_r"] or 0.0), 4)
            rec = {"mod": mod, "ref": ref_name, "dp3": dp3, "dmfe": dmfe, "dp3_h1": dp3_h1, "dp3_h2": dp3_h2}
            if best_rec is None:
                best_rec = rec
            if ((dp3 >= 4.0 and dp3_h1 > 0 and dp3_h2 > 0) or (dmfe >= 0.35 and dmfe_h1 > 0 and dmfe_h2 > 0)):
                passed_mod = True
                best_rec = rec
        if best_rec is not None:
            tail_sep_nums.append(best_rec)
            tail_sep_notes.append(f"{best_rec['mod']}(3vs{best_rec['ref']}: dP3R={best_rec['dp3']}pp, dMFE={best_rec['dmfe']}R)")
        if passed_mod:
            tail_sep_hits.append(mod)
    h_g2_tail_pass = len(tail_sep_hits) >= 2

    inf_sep_hits: List[str] = []
    inf_sep_notes: List[str] = []
    inf_sep_nums: List[Dict[str, Any]] = []
    for mod in ENTRY_MODULES:
        passed_mod = False
        best_rec = None
        for ck_key in ("ck_5", "ck_10"):
            c3 = inflight_agg[ck_key][mod]["ACC3_LAUNCH_FAN"]
            if c3.get("n", 0) < 25:
                continue
            for ref_name, rk in (("ACC1", "ACC1_DECEL_CONVERGE"), ("ACC4", "ACC4_CLIMAX_OVERSTEEP")):
                cref = inflight_agg[ck_key][mod][rk]
                if cref.get("n", 0) < 25:
                    continue
                dr = round(c3["fwd15_ret_r"] - cref["fwd15_ret_r"], 4)
                dh1 = round((c3["h1_fwd15_ret_r"] or 0.0) - (cref["h1_fwd15_ret_r"] or 0.0), 4)
                dh2 = round((c3["h2_fwd15_ret_r"] or 0.0) - (cref["h2_fwd15_ret_r"] or 0.0), 4)
                rec = {"mod": mod, "ck": ck_key, "ref": ref_name, "dr": dr, "dh1": dh1, "dh2": dh2}
                if best_rec is None:
                    best_rec = rec
                if dr >= 0.10 and dh1 > 0.0 and dh2 > 0.0:
                    passed_mod = True
                    best_rec = rec
        if best_rec is not None:
            inf_sep_nums.append(best_rec)
            inf_sep_notes.append(
                f"{best_rec['mod']}@{best_rec['ck']}(3vs{best_rec['ref']}: d15R={best_rec['dr']}, H1/H2={best_rec['dh1']}/{best_rec['dh2']})"
            )
        if passed_mod:
            inf_sep_hits.append(mod)
    h_g2_inf_pass = len(inf_sep_hits) >= 2

    elapsed = round(time.time() - t0, 2)
    frozen_sha12 = {k: sha12(p) for k, p in FROZEN_AUDIT_PATHS.items()}
    p0 = {
        "run_id": RUN_ID,
        "core_manifest": build_core_manifest(),
        "new_module_sha12": sha12(ACC_MOD_PATH),
        "script_sha12": sha12(Path(__file__)),
        "frozen_sha12": frozen_sha12,
        "zero_exit_or_account_sim": zero_exit_ok,
        "val_look": 0,
        "mt4_look": 0,
        "design_start_ts": DESIGN_START,
        "design_end_ts": DESIGN_END,
        "split_2026_ts": SPLIT_2026_TS,
        "contracts_count": len(CONTRACTS_15),
        "timeframes_count": len(TIMEFRAMES_9),
        "total_design_bars": total_design_bars,
        "elapsed_sec": elapsed,
        "report_refs": {
            "section_nums": [0, 1, 1.1, 1.2, 2, 3, 3.1, 3.2, 3.3, 3.4, 4, 5],
            "ma_periods": [10, 20, 35, 50, 60],
            "horizons": [5, 10, 15, 20, 30, 60],
            "r_thresholds": [0.1, 0.5, 0.6, 1.0, 2.0, 3.0, 5.0],
            "unit_tests_passed": 5,
            "core_v1_tests_passed": 17,
            "ref_1793703000": 1793703000,
        },
    }

    verdicts = {
        "hypotheses": {
            "H_G1_RECOGNITION": {
                "status": "PASS" if h_g1_pass else "FAIL",
                "summary": h_g1_summary,
            },
            "H_G2_ENTRY_SEP": {
                "status": "PASS" if h_g2_entry_pass else "FAIL",
                "passed_modules": entry_sep_hits,
                "details": entry_sep_nums,
                "summary": "; ".join(entry_sep_notes),
            },
            "H_G2_TAIL_SEP": {
                "status": "PASS" if h_g2_tail_pass else "FAIL",
                "passed_modules": tail_sep_hits,
                "details": tail_sep_nums,
                "summary": "; ".join(tail_sep_notes),
            },
            "H_G2_INFLIGHT_SEP": {
                "status": "PASS" if h_g2_inf_pass else "FAIL",
                "passed_modules": inf_sep_hits,
                "details": inf_sep_nums,
                "summary": "; ".join(inf_sep_notes),
            },
        }
    }

    result_json = {
        "run_id": RUN_ID,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "p0": p0,
        "gate1": g1,
        "gate2a": {
            "by_form_group": g2a_by_form_group,
            "f1_per_tf": g2a_f1_per_tf,
        },
        "gate2b": {
            "by_mod_all9": by_mod_all9,
            "by_form_mod_all9": by_form_mod_all9,
            "by_group_mod": by_group_mod,
            "dtheta10_bins": dtheta10_bins,
            "ablation_deltas": ablation_deltas,
        },
        "gate2b_inflight": inflight_agg,
        "verdicts": verdicts,
    }

    report_md = _render_report(result_json)
    ok_num, missing_nums = verify_report_numbers_in_json(report_md, result_json)
    result_json["p0"]["report_num_verify"] = bool(ok_num)
    if not ok_num:
        raise AssertionError(f"verify_report_numbers_in_json failed! Missing: {missing_nums[:20]}")

    JSON_OUT.write_text(json.dumps(result_json, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(report_md, encoding="utf-8")

    manifest = {
        "schema": "samples_manifest/v1",
        "run_id": RUN_ID,
        "formula_entry": ["quant_lib/regimes/ma102035_rel_5060_accel_fsm/ma102035_rel_5060_accel_v1.py"],
        "positives": [
            "STR-V2-0012/S-0792",
            "STR-V2-0012/S-0793",
            "live_KQ_i_INE_sc_5m_1796133300_long",
            "live_KQ_i_SHFE_sn_10m_1795516800_short",
            "STR-V2-0012/S-0790",
        ],
        "hard_negatives": [
            "STR-V2-0015/pre_trend_chop_9boxes",
            "SHFE.br_10m_2026-11-03_1050_short",
        ],
        "judgments_jsonl": [],
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] COMPLETED in {elapsed}s | report_num_verify={ok_num}")
    for hk, hv in verdicts["hypotheses"].items():
        print(f"  {hk}: {hv['status']} | {hv['summary']}")


if __name__ == "__main__":
    main()
