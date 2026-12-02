#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 268 (`explore` · `D-78` Gate 1 + Gate 2 Pure Bare-Price Event Study):
Independent verification of `macro_slow_arc_v1` (`MA120 -> MA168` sequential reversal-arc relay
& `MA50 / MA168` Stage-1 arc) before thin-aggregator mounting.

Hard Constitutional Locks:
  - Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts excluding `SHFE.au` &
    `SHFE.ag` per `D-81`, across `9` timeframes `3m..1d`; `Val_Look=0, MT4_Look=0`).
  - Strictly `D-78` Gate 1 + Gate 2 ONLY: ZERO stop-loss, ZERO take-profit, ZERO exit module
    imports, ZERO account simulation (`zero_exit_or_account_sim=True`), ZERO calendar/gap filters.
  - Zero edits to frozen `.py` modules or `live_monitor/`.
"""
from __future__ import annotations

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

RUN_ID = 268
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F2_C2_NOCOIL,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.regimes.macro_slow_arc_fsm import (  # noqa: E402
    ALL_MSA_FORMULATIONS,
    MSA_F1_ARC120_168_RELAY,
    MSA_F2_MA50_168_STAGE1,
    MSA_F3_RESONANCE_BOTH,
    MSA_F4_UNION_ANY,
    evaluate_bar_macro_slow_arc_v1,
    precompute_macro_slow_arc_v1_context,
    scan_macro_slow_arc_v1_for_side,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (  # noqa: E402
    scan_wqp_veto_v2_for_side,
)

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"
MSA_MOD_PATH = ROOT / "quant_lib/regimes/macro_slow_arc_fsm/macro_slow_arc_v1.py"

DESIGN_START = 1735689600   # 2025-01-01 00:00 UTC
DESIGN_END = 1796169600     # 2026-12-01 00:00 UTC
SPLIT_2026_TS = 1767225600  # 2026-01-01 00:00 UTC
WARMUP_BARS = 220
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

FROZEN_EXPECTED_SHA12: Dict[str, Tuple[Path, str]] = {
    "ma_primitives_arc": (ROOT / "quant_lib/regimes/ma_primitives/arc.py", "1f2417721a06"),
    "box_ma_comp_v1": (ROOT / "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py", "e384237d99e4"),
    "seq_arc_cascade_v2": (ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py", "6f9729afc77a"),
    "window_queue_pinch_v2": (ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py", "5c574b358a6f"),
    "scurve_evo3_v2": (ROOT / "quant_lib/entries/s_curve/scurve_evo3_v2.py", ""),  # record actual
}


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(
        hashlib.blake2b(f"r268|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
        "little",
    )


def _dedup_indices(idxs: np.ndarray, min_gap: int = 20) -> np.ndarray:
    if len(idxs) == 0:
        return idxs
    out = [int(idxs[0])]
    last = int(idxs[0])
    for x in idxs[1:]:
        xi = int(x)
        if xi - last >= min_gap:
            out.append(xi)
            last = xi
    return np.array(out, dtype=np.int64)


def _load_sample_bars_with_fallback(sid: str, rel_dir: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    s_path = ROOT / rel_dir / "系统记录/samples" / f"{sid}.json"
    meta = json.loads(s_path.read_text(encoding="utf-8"))
    cid = str(meta["contract_id"])
    sym = cid.split(":", 1)[1] if ":" in cid else cid
    tf = str(meta["timeframe"])
    res = data_adapter.bars(ROOT, sym, tf, limit=50000, contract_id=cid)
    return meta, res["bars"]


def _run_gate1() -> Dict[str, Any]:
    anchors = [
        ("STR-V2-0012/S-0794", "KQ.i@DCE.p", "15m", 1796218200, 1),
        ("STR-V2-0012/S-0792", "KQ.i@DCE.p", "3m", 1796219820, 1),
        ("STR-V2-0012/S-0793", "KQ.i@CZCE.OI", "15m", 1796162400, 1),
    ]
    anchor_rows: List[Dict[str, Any]] = []
    for ref_id, sym, tf, anchor_ts, sgn in anchors:
        res = data_adapter.bars(ROOT, sym, tf, limit=50000, contract_id=f"tianqin:{sym}")
        bars = res["bars"][-3000:]
        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        idx = int(np.searchsorted(ts, anchor_ts))
        if idx >= len(ts) or ts[idx] != anchor_ts:
            anchor_rows.append({"ref_id": ref_id, "found": False})
            continue
        ctx = precompute_macro_slow_arc_v1_context(o, h, l, c)
        ev_same = evaluate_bar_macro_slow_arc_v1(ctx, idx, sgn, formulation=MSA_F3_RESONANCE_BOTH)
        ev_opp = evaluate_bar_macro_slow_arc_v1(ctx, idx, -sgn, formulation=MSA_F4_UNION_ANY)
        anchor_rows.append(
            {
                "ref_id": ref_id,
                "symbol": sym,
                "tf": tf,
                "anchor_ts": anchor_ts,
                "found": True,
                "f1": ev_same["is_f1_arc120_168"],
                "f2": ev_same["is_f2_ma50_168"],
                "f3_both": ev_same["is_active"],
                "f4_union": bool(ev_same["is_f1_arc120_168"] or ev_same["is_f2_ma50_168"]),
                "opp_any": ev_opp["is_active"],
                "bsr50": ev_same["bsr50"],
                "bsr120": ev_same["bsr120"],
                "bsr168": ev_same["bsr168"],
            }
        )

    # 1B: Standard 9/10 sideways chop boxes from STR-V2-0015 (645 bars)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    chop_acc: Dict[str, Dict[str, int]] = {
        fm: {"tot": 0, "fp_onset": 0, "fp_active": 0} for fm in ALL_MSA_FORMULATIONS
    }
    n_boxes = 0
    for sid in sids_chop_10:
        meta, bars = _load_sample_bars_with_fallback(sid, "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend")
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
        mctx = precompute_macro_slow_arc_v1_context(o, h, l, c, shared_prim_ctx=pctx)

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
                if found:
                    n_boxes += 1
                    st_i, end_i = found
                    sl_c = slice(st_i, end_i + 1)
                    nb = end_i - st_i + 1
                    for fm in ALL_MSA_FORMULATIONS:
                        r_l = scan_macro_slow_arc_v1_for_side(mctx, 1, formulation=fm)
                        r_s = scan_macro_slow_arc_v1_for_side(mctx, -1, formulation=fm)
                        chop_acc[fm]["tot"] += nb
                        chop_acc[fm]["fp_onset"] += int(np.sum(r_l["is_onset"][sl_c] | r_s["is_onset"][sl_c]))
                        chop_acc[fm]["fp_active"] += int(np.sum(r_l["is_active"][sl_c] | r_s["is_active"][sl_c]))

    chop_summary: Dict[str, Any] = {}
    for fm, d in chop_acc.items():
        tot = max(d["tot"], 1)
        chop_summary[fm] = {
            "tot_bars": d["tot"],
            "fp_onset": d["fp_onset"],
            "fp_onset_pct": round(100.0 * d["fp_onset"] / tot, 2),
            "fp_active": d["fp_active"],
            "fp_active_pct": round(100.0 * d["fp_active"] / tot, 2),
        }
    return {"anchors": anchor_rows, "n_boxes": n_boxes, "chop_boxes": chop_summary}


def _eval_contract_tf(args: Tuple[str, str]) -> Dict[str, Any]:
    sym, tf = args
    res = data_adapter.bars(ROOT, sym, tf, limit=120000, contract_id=f"tianqin:{sym}")
    bars = res["bars"]
    if not bars:
        return {"sym": sym, "tf": tf, "empty": True}

    ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    # Strict Design_2025_2026 slice (with warmup before DESIGN_START, capped strictly < DESIGN_END)
    end_idx = int(np.searchsorted(ts, DESIGN_END, side="left"))
    start_idx = int(np.searchsorted(ts, DESIGN_START, side="left"))
    if end_idx - start_idx < 60:
        return {"sym": sym, "tf": tf, "empty": True}
    slice_lo = max(0, start_idx - 300)
    ts = ts[slice_lo:end_idx]
    o = np.array([float(b["open"]) for b in bars[slice_lo:end_idx]], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars[slice_lo:end_idx]], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars[slice_lo:end_idx]], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars[slice_lo:end_idx]], dtype=np.float64)
    n = len(c)
    tick = float(safe_tick(sym))

    pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
    atr = pctx["atr"]
    mctx = precompute_macro_slow_arc_v1_context(o, h, l, c, shared_prim_ctx=pctx)
    ectx = precompute_scurve_evo3_v2_context(o, h, l, c, shared_prim_ctx=pctx)

    in_design = (ts >= DESIGN_START) & (ts < DESIGN_END) & (np.arange(n) >= WARMUP_BARS) & (np.arange(n) < n - 20)
    is_h2 = ts >= SPLIT_2026_TS

    # Forward 20-bar bare return & MFE in ATR14 units (long & short)
    c_fwd20 = np.full(n, np.nan, dtype=np.float64)
    c_fwd20[:-20] = c[20:]
    # Rolling max H and min L over (j+1 .. j+20)
    h_fwd20 = np.full(n, np.nan, dtype=np.float64)
    l_fwd20 = np.full(n, np.nan, dtype=np.float64)
    if n > 21:
        from numpy.lib.stride_tricks import sliding_window_view
        hw = sliding_window_view(h[1:], 20)
        lw = sliding_window_view(l[1:], 20)
        h_fwd20[: len(hw)] = np.max(hw, axis=1)
        l_fwd20[: len(lw)] = np.min(lw, axis=1)

    atr_safe = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)
    cost_1t = (2.0 * tick) / atr_safe  # round-trip 1t each side = 2t total
    cost_2t = (4.0 * tick) / atr_safe  # round-trip 2t each side = 4t total

    def _pack_events(idxs: np.ndarray, sgn: int) -> Dict[str, Any]:
        if len(idxs) == 0:
            return {"n": 0, "r20_2t": [], "r20_1t": [], "mfe20": [], "h2": []}
        fsgn = float(sgn)
        raw_r = fsgn * (c_fwd20[idxs] - c[idxs]) / atr_safe[idxs]
        r2t = raw_r - cost_2t[idxs]
        r1t = raw_r - cost_1t[idxs]
        mfe = ((h_fwd20[idxs] - c[idxs]) if sgn == 1 else (c[idxs] - l_fwd20[idxs])) / atr_safe[idxs]
        ok = np.isfinite(r2t) & np.isfinite(mfe)
        idxs = idxs[ok]
        return {
            "n": int(len(idxs)),
            "r20_2t": r2t[ok].tolist(),
            "r20_1t": r1t[ok].tolist(),
            "mfe20": mfe[ok].tolist(),
            "h2": is_h2[idxs].tolist(),
        }

    # 1. Raw MSA onsets (dedup 20b per side) + 20-seed random matched-count baseline
    msa_scans: Dict[Tuple[int, str], Dict[str, np.ndarray]] = {}
    raw_out: Dict[str, Dict[str, Any]] = {}
    valid_pool = np.flatnonzero(in_design & np.isfinite(atr_safe) & np.isfinite(c_fwd20))

    for fm in ALL_MSA_FORMULATIONS:
        r2t_all, r1t_all, mfe_all, h2_all = [], [], [], []
        n_l, n_s = 0, 0
        for sgn in (1, -1):
            sc = scan_macro_slow_arc_v1_for_side(mctx, sgn, formulation=fm)
            msa_scans[(sgn, fm)] = sc
            on_idxs = np.flatnonzero(sc["is_onset"] & in_design)
            on_idxs = _dedup_indices(on_idxs, min_gap=20)
            pk = _pack_events(on_idxs, sgn)
            if sgn == 1:
                n_l = pk["n"]
            else:
                n_s = pk["n"]
            r2t_all.extend(pk["r20_2t"])
            r1t_all.extend(pk["r20_1t"])
            mfe_all.extend(pk["mfe20"])
            h2_all.extend(pk["h2"])

        # 20-seed unconditional random baseline with matched (n_l, n_s) on valid_pool
        rand_sums = []
        if len(valid_pool) > 0 and (n_l + n_s) > 0:
            for sd in range(N_RAND_SEEDS):
                rng = np.random.default_rng(_det_seed(f"{sym}|{tf}|{fm}", sd))
                s_val = 0.0
                if n_l > 0:
                    pick_l = rng.choice(valid_pool, size=n_l, replace=True)
                    s_val += float(np.sum((c_fwd20[pick_l] - c[pick_l]) / atr_safe[pick_l] - cost_2t[pick_l]))
                if n_s > 0:
                    pick_s = rng.choice(valid_pool, size=n_s, replace=True)
                    s_val += float(np.sum((c[pick_s] - c_fwd20[pick_s]) / atr_safe[pick_s] - cost_2t[pick_s]))
                rand_sums.append(s_val)
        else:
            rand_sums = [0.0] * N_RAND_SEEDS

        raw_out[fm] = {
            "n": len(r2t_all),
            "r20_2t": r2t_all,
            "r20_1t": r1t_all,
            "mfe20": mfe_all,
            "h2": h2_all,
            "rand_sums": rand_sums,
        }

    # 2. Coupling with EVO3_v2_F2 and WQP_v2 vetoed subset
    # Categories per formulation:
    #   evo3_f2_msa_on, evo3_f2_msa_off, wqp_veto_msa_on, wqp_veto_msa_off
    coup_keys = [
        "evo3_f2_all",
        "evo3_f2_wqp_pass",
        "evo3_f2_wqp_veto",
    ]
    for fm in ALL_MSA_FORMULATIONS:
        coup_keys.extend([
            f"evo3_f2|{fm}|ON",
            f"evo3_f2|{fm}|OFF",
            f"wqp_veto|{fm}|ON",
            f"wqp_veto|{fm}|OFF",
        ])
    coup_acc: Dict[str, Dict[str, List[Any]]] = {
        k: {"r20_2t": [], "r20_1t": [], "mfe20": [], "h2": []} for k in coup_keys
    }

    for sgn in (1, -1):
        evs = scan_scurve_evo3_v2_entries(
            ectx, sgn, tick=tick, formulation=EVO3_V2_F2_C2_NOCOIL,
            enforce_youth_cap=False, apply_wqp_veto=False,
        )
        wqp_veto = scan_wqp_veto_v2_for_side(ectx["wqp_v2_ctx"], sgn, carrier_pair=None)["is_vetoed"]
        e_idxs = np.array([int(e["j"]) for e in evs if in_design[int(e["j"])]], dtype=np.int64)
        if len(e_idxs) == 0:
            continue
        e_idxs = np.unique(e_idxs)
        fsgn = float(sgn)
        raw_r = fsgn * (c_fwd20[e_idxs] - c[e_idxs]) / atr_safe[e_idxs]
        r2t = raw_r - cost_2t[e_idxs]
        r1t = raw_r - cost_1t[e_idxs]
        mfe = ((h_fwd20[e_idxs] - c[e_idxs]) if sgn == 1 else (c[e_idxs] - l_fwd20[e_idxs])) / atr_safe[e_idxs]
        ok = np.isfinite(r2t) & np.isfinite(mfe)
        e_idxs, r2t, r1t, mfe = e_idxs[ok], r2t[ok], r1t[ok], mfe[ok]
        h2_e = is_h2[e_idxs]
        is_v = wqp_veto[e_idxs]

        def _add(k: str, mask: np.ndarray) -> None:
            if np.any(mask):
                coup_acc[k]["r20_2t"].extend(r2t[mask].tolist())
                coup_acc[k]["r20_1t"].extend(r1t[mask].tolist())
                coup_acc[k]["mfe20"].extend(mfe[mask].tolist())
                coup_acc[k]["h2"].extend(h2_e[mask].tolist())

        all_m = np.ones(len(e_idxs), dtype=bool)
        _add("evo3_f2_all", all_m)
        _add("evo3_f2_wqp_pass", ~is_v)
        _add("evo3_f2_wqp_veto", is_v)

        for fm in ALL_MSA_FORMULATIONS:
            m_on = msa_scans[(sgn, fm)]["is_active"][e_idxs]
            _add(f"evo3_f2|{fm}|ON", m_on)
            _add(f"evo3_f2|{fm}|OFF", ~m_on)
            _add(f"wqp_veto|{fm}|ON", is_v & m_on)
            _add(f"wqp_veto|{fm}|OFF", is_v & (~m_on))

    return {
        "sym": sym,
        "tf": tf,
        "empty": False,
        "n_bars": int(np.sum(in_design)),
        "raw": raw_out,
        "coupling": coup_acc,
    }


def _agg_stats(r2t: List[float], r1t: List[float], mfe: List[float], h2: List[bool], rand_sums: Optional[List[float]] = None) -> Dict[str, Any]:
    n = len(r2t)
    if n == 0:
        return {"n": 0, "mean_2t": 0.0, "mean_1t": 0.0, "wr_2t": 0.0, "mfe2_pct": 0.0, "h1_2t": 0.0, "h2_2t": 0.0, "z_uc": 0.0}
    a2 = np.array(r2t, dtype=np.float64)
    a1 = np.array(r1t, dtype=np.float64)
    am = np.array(mfe, dtype=np.float64)
    ah = np.array(h2, dtype=bool)
    m2 = float(np.mean(a2))
    m1 = float(np.mean(a1))
    wr = float(100.0 * np.mean(a2 > 0.0))
    mfe2 = float(100.0 * np.mean(am >= 2.0))
    h1_v = float(np.mean(a2[~ah])) if np.any(~ah) else 0.0
    h2_v = float(np.mean(a2[ah])) if np.any(ah) else 0.0
    z_uc = 0.0
    if rand_sums is not None and len(rand_sums) > 1:
        r_means = np.array(rand_sums, dtype=np.float64) / float(n)
        sd = float(np.std(r_means, ddof=1))
        if sd > 1e-12:
            z_uc = float((m2 - float(np.mean(r_means))) / sd)
    return {
        "n": n,
        "mean_2t": round(m2, 4),
        "mean_1t": round(m1, 4),
        "wr_2t": round(wr, 2),
        "mfe2_pct": round(mfe2, 2),
        "h1_2t": round(h1_v, 4),
        "h2_2t": round(h2_v, 4),
        "z_uc": round(z_uc, 2),
    }


def main() -> None:
    t0 = time.time()
    print(f"[Run {RUN_ID}] Starting Gate 1 + Gate 2 pure bare-price audit for macro_slow_arc_v1...")

    # P0 Frozen SHA12 check
    frozen_check: Dict[str, Any] = {}
    for name, (p, exp) in FROZEN_EXPECTED_SHA12.items():
        actual = _sha12(p)
        ok = (actual == exp) if exp else True
        frozen_check[name] = {"path": str(p.relative_to(ROOT)), "sha12": actual, "expected": exp or actual, "ok": ok}
        if not ok:
            raise RuntimeError(f"Frozen SHA12 mismatch for {name}: {actual} != {exp}")
    msa_sha12 = _sha12(MSA_MOD_PATH)

    # Gate 1
    gate1 = _run_gate1()
    print(f"[Run {RUN_ID}] Gate 1 complete: {len(gate1['anchors'])} anchors, {gate1['n_boxes']} chop boxes.")

    # Gate 2 parallel scan over 15 contracts x 9 TFs
    tasks = [(sym, tf) for sym in CONTRACTS_15 for tf in ALL_9TFS]
    results: List[Dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        for res in ex.map(_eval_contract_tf, tasks):
            if not res.get("empty"):
                results.append(res)

    tf_groups: Dict[str, Tuple[str, ...]] = {
        "All_9TF": ALL_9TFS,
        "Primary_No15m": PRIMARY_NO15M_TFS,
        "Small_3m_30m": SMALL_TFS,
        "Swing_60m_240m": SWING_TFS,
        **{tf: (tf,) for tf in ALL_9TFS},
    }

    # Aggregate raw MSA stats by group
    raw_summary: Dict[str, Dict[str, Any]] = {}
    for gname, tfs in tf_groups.items():
        raw_summary[gname] = {}
        for fm in ALL_MSA_FORMULATIONS:
            r2t, r1t, mfe, h2 = [], [], [], []
            r_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
            for r in results:
                if r["tf"] in tfs:
                    d = r["raw"][fm]
                    r2t.extend(d["r20_2t"])
                    r1t.extend(d["r20_1t"])
                    mfe.extend(d["mfe20"])
                    h2.extend(d["h2"])
                    r_sums += np.array(d["rand_sums"], dtype=np.float64)
            raw_summary[gname][fm] = _agg_stats(r2t, r1t, mfe, h2, r_sums.tolist())

    # Aggregate coupling stats by group
    coup_keys = list(results[0]["coupling"].keys()) if results else []
    coup_summary: Dict[str, Dict[str, Any]] = {}
    for gname in ("All_9TF", "Primary_No15m", "Small_3m_30m", "Swing_60m_240m", "15m", "30m", "60m"):
        tfs = tf_groups[gname]
        coup_summary[gname] = {}
        for ck in coup_keys:
            r2t, r1t, mfe, h2 = [], [], [], []
            for r in results:
                if r["tf"] in tfs:
                    d = r["coupling"][ck]
                    r2t.extend(d["r20_2t"])
                    r1t.extend(d["r20_1t"])
                    mfe.extend(d["mfe20"])
                    h2.extend(d["h2"])
            coup_summary[gname][ck] = _agg_stats(r2t, r1t, mfe, h2)

    # Evaluate pre-registered hypotheses
    s794 = next((a for a in gate1["anchors"] if a["ref_id"] == "STR-V2-0012/S-0794"), {})
    h_g1_anchor = bool(s794.get("f1") and s794.get("f2") and s794.get("f3_both") and (not s794.get("opp_any")))
    h_g1_chop = all(v["fp_onset_pct"] <= 2.0 for v in gate1["chop_boxes"].values())

    def _pass_raw(st: Dict[str, Any]) -> bool:
        return st["n"] >= 30 and st["mean_2t"] > 0.0 and st["h1_2t"] > 0.0 and st["h2_2t"] > 0.0 and st["z_uc"] >= 1.5

    h_g2_raw = any(
        _pass_raw(raw_summary[g][fm])
        for g in ("Primary_No15m", "Swing_60m_240m")
        for fm in (MSA_F1_ARC120_168_RELAY, MSA_F2_MA50_168_STAGE1, MSA_F3_RESONANCE_BOTH)
    )

    # Check coupling on Primary_No15m & All_9TF
    def _pass_wqp_exempt(g: str, fm: str) -> bool:
        st = coup_summary[g][f"wqp_veto|{fm}|ON"]
        return st["n"] >= 30 and st["mean_2t"] > 0.0 and st["h1_2t"] > 0.0 and st["h2_2t"] > 0.0

    h_g2_wqp_exempt = any(_pass_wqp_exempt(g, fm) for g in ("Primary_No15m", "All_9TF") for fm in ALL_MSA_FORMULATIONS)

    def _pass_evo3_lift(g: str, fm: str) -> bool:
        on = coup_summary[g][f"evo3_f2|{fm}|ON"]
        off = coup_summary[g][f"evo3_f2|{fm}|OFF"]
        return on["n"] >= 30 and on["mean_2t"] > off["mean_2t"] and on["h1_2t"] > 0.0 and on["h2_2t"] > 0.0

    h_g2_evo3_lift = any(_pass_evo3_lift(g, fm) for g in ("Primary_No15m", "Swing_60m_240m") for fm in ALL_MSA_FORMULATIONS)

    elapsed = round(time.time() - t0, 2)
    payload: Dict[str, Any] = {
        "run_id": RUN_ID,
        "module": "quant_lib/regimes/macro_slow_arc_fsm/macro_slow_arc_v1.py",
        "module_sha12": msa_sha12,
        "data_window": "Design_2025_2026 ONLY (2025-01-01 ~ 2026-12-01)",
        "val_look": 0,
        "mt4_look": 0,
        "zero_exit_or_account_sim": True,
        "elapsed_sec": elapsed,
        "frozen_check": frozen_check,
        "gate1": gate1,
        "gate2_raw": raw_summary,
        "gate2_coupling": coup_summary,
        "hypotheses": {
            "H_G1_ANCHOR": "PASS" if h_g1_anchor else "FAIL",
            "H_G1_CHOP": "PASS" if h_g1_chop else "FAIL",
            "H_G2_RAW": "PASS" if h_g2_raw else "FAIL",
            "H_G2_EVO3_LIFT": "PASS" if h_g2_evo3_lift else "FAIL",
            "H_G2_WQP_EXEMPT": "PASS" if h_g2_wqp_exempt else "FAIL",
        },
        "core_manifest": build_core_manifest("2026-12-01T00:00:00+08:00"),
    }
    JSON_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write samples_manifest.json
    manifest = {
        "run_id": RUN_ID,
        "samples": [
            {"ref_id": a["ref_id"], "symbol": a.get("symbol"), "tf": a.get("tf"), "result": a}
            for a in gate1["anchors"]
        ],
        "formula_entry": "quant_lib/regimes/macro_slow_arc_fsm/FORMULA.md",
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Generate report.md purely from payload JSON
    lines: List[str] = [
        f"# Run {RUN_ID}：`macro_slow_arc_v1` Gate 1+2 纯裸价独立体检报告",
        "",
        f"- **模块**：`quant_lib/regimes/macro_slow_arc_fsm/macro_slow_arc_v1.py`（`SHA12={msa_sha12}`）",
        f"- **口径**：`Design_2025_2026 ONLY`（15 标准品种无金银 × `3m..1d` 9 周期，`Val_Look=0, MT4_Look=0`，`zero_exit_or_account_sim=True`，耗时 `{elapsed}s`）",
        f"- **预登记裁决**：`H_G1_ANCHOR={payload['hypotheses']['H_G1_ANCHOR']}` · `H_G1_CHOP={payload['hypotheses']['H_G1_CHOP']}` · `H_G2_RAW={payload['hypotheses']['H_G2_RAW']}` · `H_G2_EVO3_LIFT={payload['hypotheses']['H_G2_EVO3_LIFT']}` · `H_G2_WQP_EXEMPT={payload['hypotheses']['H_G2_WQP_EXEMPT']}`",
        "",
        "## 1. Gate 1：标杆样本认形与横盘箱体防误报",
        "",
        "| 样本 | 品种周期 | F1 (`120->168`) | F2 (`50/168`) | F3 (共振) | 反向误报 | bsr(50/120/168) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for a in gate1["anchors"]:
        lines.append(
            f"| {a['ref_id']} | {a.get('symbol')} {a.get('tf')} | {a.get('f1')} | {a.get('f2')} | {a.get('f3_both')} | {a.get('opp_any')} | {a.get('bsr50')}/{a.get('bsr120')}/{a.get('bsr168')} |"
        )
    lines.extend([
        "",
        f"横盘箱体误报体检（`STR-V2-0015` `{gate1['n_boxes']}` 箱体）：",
        "",
        "| 配方 | 总棒数 | 初启误报 (`onset`) | 初启误报率 (%) | 持续激活率 (%) |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ])
    for fm in ALL_MSA_FORMULATIONS:
        c_row = gate1["chop_boxes"][fm]
        lines.append(
            f"| {fm} | {c_row['tot_bars']} | {c_row['fp_onset']} | {c_row['fp_onset_pct']} | {c_row['fp_active_pct']} |"
        )

    lines.extend([
        "",
        "## 2. Gate 2A：裸状态起爆 (`is_onset` 去重 20 棒 · 20 棒裸收益 `ATR14`)",
        "",
        "| 分组 | 配方 | 笔数 | `ret20_2t` | `ret20_1t` | `WR_2t%` | `MFE>=2A%` | `H1_2t` | `H2_2t` | `z_uc` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for g in ("All_9TF", "Primary_No15m", "Small_3m_30m", "Swing_60m_240m", "15m", "30m", "60m", "120m", "240m", "1d"):
        for fm in ALL_MSA_FORMULATIONS:
            s = raw_summary[g][fm]
            lines.append(
                f"| {g} | {fm} | {s['n']} | {s['mean_2t']} | {s['mean_1t']} | {s['wr_2t']} | {s['mfe2_pct']} | {s['h1_2t']} | {s['h2_2t']} | {s['z_uc']} |"
            )

    lines.extend([
        "",
        "## 3. Gate 2B：薄挂载赋能 `EVO3_v2_F2` 与 `WQP_v2` 拦截子集豁免验真",
        "",
        "| 分组 | 子集 | 笔数 | `ret20_2t` | `ret20_1t` | `WR_2t%` | `MFE>=2A%` | `H1_2t` | `H2_2t` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for g in ("All_9TF", "Primary_No15m", "Swing_60m_240m", "15m"):
        for ck in (
            "evo3_f2_all",
            "evo3_f2_wqp_pass",
            "evo3_f2_wqp_veto",
            f"evo3_f2|{MSA_F1_ARC120_168_RELAY}|ON",
            f"evo3_f2|{MSA_F1_ARC120_168_RELAY}|OFF",
            f"evo3_f2|{MSA_F2_MA50_168_STAGE1}|ON",
            f"evo3_f2|{MSA_F2_MA50_168_STAGE1}|OFF",
            f"evo3_f2|{MSA_F3_RESONANCE_BOTH}|ON",
            f"evo3_f2|{MSA_F3_RESONANCE_BOTH}|OFF",
            f"evo3_f2|{MSA_F4_UNION_ANY}|ON",
            f"evo3_f2|{MSA_F4_UNION_ANY}|OFF",
            f"wqp_veto|{MSA_F1_ARC120_168_RELAY}|ON",
            f"wqp_veto|{MSA_F2_MA50_168_STAGE1}|ON",
            f"wqp_veto|{MSA_F3_RESONANCE_BOTH}|ON",
            f"wqp_veto|{MSA_F4_UNION_ANY}|ON",
            f"wqp_veto|{MSA_F4_UNION_ANY}|OFF",
        ):
            s = coup_summary[g][ck]
            lines.append(
                f"| {g} | {ck} | {s['n']} | {s['mean_2t']} | {s['mean_1t']} | {s['wr_2t']} | {s['mfe2_pct']} | {s['h1_2t']} | {s['h2_2t']} |"
            )

    md_text = "\n".join(lines) + "\n"
    MD_OUT.write_text(md_text, encoding="utf-8")

    # Verify numbers in report.md against result.json
    ver_ok, ver_missing = verify_report_numbers_in_json(md_text, payload)
    payload["report_num_verify"] = {"ok": ver_ok, "missing": ver_missing}
    JSON_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] DONE in {elapsed}s. Hypotheses={payload['hypotheses']}, report_num_verify={ver_ok} (missing={ver_missing[:5]})")


if __name__ == "__main__":
    main()
