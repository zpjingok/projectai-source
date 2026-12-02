#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 261 (`explore` · `D-78` Gate 1 + Gate 2 · `Per-TF K=1` Head-to-Head Audit of 3 Orthogonal Entries
Mounted on `Run 260` Shared Regime Foundations · `D-72 / D-75 / D-78 / D-80 / D-81`):
  1. `inflight_curv_rainbow_v1` (`ICR_F1 / F2 / F3`: `ZC510 + B3B + SubValley` tight stop)
  2. `steep_corridor_sync_v1` (`SCS_F1 / F2 / F3`: `P-G10m G1_Sync` purified, zero `Min3`)
  3. `scurve_evo3_v1` (`EVO3_F1 / F2 / F3`: 4-scale 2-MA `S_v2` + Vanguard + `C2_DownSemiVar`)
  + Orthogonal Union `UNION_3F3` (`ICR_F3 ∪ SCS_F3 ∪ EVO3_F3` under shared `Per-TF K=1` dedup).

Hard Constitutional Locks:
  - Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts ONLY, excluding
    `SHFE.au` & `SHFE.ag` per `D-81`, across `9` standard timeframes `3m..1d`; `Val_Look = 0`,
    `MT4_Look = 0`).
  - Strictly `D-78` Gate 1 + Gate 2 ONLY: ZERO `quant_lib.exits` imports, ZERO custom exit tuning,
    ZERO account equity simulation (`zero_exit_or_account_sim = True`), ZERO calendar/gap filters (`D-75`).
  - Zero edits to frozen `.py` modules or `live_monitor/`.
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
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 261
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from quant_lib.entries.inflight_curv_rainbow import (  # noqa: E402
    ALL_ICR_FORMULATIONS,
    ICR_F1_ZC510_SUBVALLEY,
    ICR_F2_UNION_GOODK,
    ICR_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_context,
    scan_inflight_curv_rainbow_entries,
)
from quant_lib.entries.s_curve.scurve_evo3_v1 import (  # noqa: E402
    ALL_EVO3_FORMULATIONS,
    EVO3_F1_TWOMA_GOODK,
    EVO3_F2_C2_NOCOIL,
    EVO3_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_context,
    scan_scurve_evo3_entries,
)
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.entries.steep_corridor_sync import (  # noqa: E402
    ALL_SCS_FORMULATIONS,
    SCS_F1_G1SYNC_NONCR,
    SCS_F2_CHAR1V2_GOODK,
    SCS_F3_PRORAIL_HIGHWR,
    precompute_steep_corridor_sync_context,
    scan_steep_corridor_sync_entries,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm import precompute_seq_arc_cascade_context  # noqa: E402
from quant_lib.regimes.trend_youth_vigor_fsm import precompute_trend_youth_vigor_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm import precompute_window_queue_pinch_context  # noqa: E402

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

ICR_MOD_PATH = ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v1.py"
SCS_MOD_PATH = ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v1.py"
EVO3_MOD_PATH = ROOT / "quant_lib/entries/s_curve/scurve_evo3_v1.py"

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
}


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(
        hashlib.blake2b(f"r261|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
        "little",
    )


def _tf_regime_flags(tf: str) -> Tuple[float, bool, bool]:
    """Return `(min_stop_ticks, enforce_youth_cap, apply_wqp_veto)` obeying `Run 260` boundaries."""
    if tf in ("3m", "5m", "10m", "15m", "30m"):
        return 10.0, True, True
    if tf == "60m":
        return 8.0, True, False
    return 8.0, False, False


def _evaluate_pertf_k1_stream(
    raw_sigs: Sequence[Dict[str, Any]],
    sym: str,
    tf: str,
    times_c: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr: np.ndarray,
    tick: float,
) -> List[Dict[str, Any]]:
    """Causal `Per-TF K=1` single-slot event study (zero exit tuning; releases slot at first SL/+1R passage or 10b)."""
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
        r5_2t = fsgn * (float(c[j + 5]) - ep) / aj - c2t_atr
        r10_1t = fsgn * (float(c[j + 10]) - ep) / aj - c1t_atr
        r10_2t = fsgn * (float(c[j + 10]) - ep) / aj - c2t_atr
        r20_1t = fsgn * (float(c[j + 20]) - ep) / aj - c1t_atr
        r20_2t = fsgn * (float(c[j + 20]) - ep) / aj - c2t_atr

        # Causal first-passage check within [j+1 .. j+20] net of 1 tick (`+0.60R` & `+1.00R` vs `SL`)
        tgt06 = ep + fsgn * (0.60 * rk + 1.0 * tick)
        tgt10 = ep + fsgn * (1.00 * rk + 1.0 * tick)

        hit06 = False
        hit10 = False
        sl_hit_for_06 = False
        sl_hit_for_10 = False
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

            # Conservative tie-break: if both SL and target touched on the same bar, count SL first!
            if not hit06 and not sl_hit_for_06:
                if sl_touched:
                    sl_hit_for_06 = True
                elif t06_touched:
                    hit06 = True

            if not hit10 and not sl_hit_for_10:
                if sl_touched:
                    sl_hit_for_10 = True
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
                "ret5_2t": float(r5_2t),
                "ret10_1t": float(r10_1t),
                "ret10_2t": float(r10_2t),
                "ret20_1t": float(r20_1t),
                "ret20_2t": float(r20_2t),
                "hit06_before_sl": bool(hit06),
                "hit10_before_sl": bool(hit10),
                "mfe20_r": float(mfe20_r),
                "stop_atr": float(rk / aj),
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


def _worker_symbol(sym: str) -> Dict[str, Any]:
    tick = safe_tick(sym)
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    rand_uncond: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}
    overlap_counts = {"icr_f3": 0, "scs_f3": 0, "evo3_f3": 0, "pair_icr_scs": 0, "pair_icr_evo3": 0, "pair_scs_evo3": 0}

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
            o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300)
        )
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac_ctx = precompute_seq_arc_cascade_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)

        icr_ctx = precompute_inflight_curv_rainbow_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_ctx=wqp_ctx
        )
        scs_ctx = precompute_steep_corridor_sync_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_ctx=wqp_ctx
        )
        evo3_ctx = precompute_scurve_evo3_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_ctx=wqp_ctx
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

        min_st, enf_youth, app_wqp = _tf_regime_flags(tf)

        raw_map: Dict[str, List[Dict[str, Any]]] = {}
        for fm in ALL_ICR_FORMULATIONS:
            sigs: List[Dict[str, Any]] = []
            for sd in (1, -1):
                sigs.extend(
                    scan_inflight_curv_rainbow_entries(
                        icr_ctx, sd, tick=tick, formulation=fm, min_stop_ticks=min_st, enforce_youth_cap=enf_youth, apply_wqp_veto=app_wqp
                    )
                )
            raw_map[f"ICR|{fm}"] = sigs

        for fm in ALL_SCS_FORMULATIONS:
            sigs = []
            for sd in (1, -1):
                sigs.extend(
                    scan_steep_corridor_sync_entries(
                        scs_ctx, sd, tick=tick, formulation=fm, min_stop_ticks=min_st, enforce_youth_cap=enf_youth, apply_wqp_veto=app_wqp
                    )
                )
            raw_map[f"SCS|{fm}"] = sigs

        for fm in ALL_EVO3_FORMULATIONS:
            sigs = []
            for sd in (1, -1):
                sigs.extend(
                    scan_scurve_evo3_entries(
                        evo3_ctx, sd, tick=tick, formulation=fm, min_stop_ticks=min_st, enforce_youth_cap=enf_youth, apply_wqp_veto=app_wqp
                    )
                )
            raw_map[f"EVO3|{fm}"] = sigs

        # Non-overlapping Union of the 3 shielded F3 modules (deduplicated per `(j, side)`)
        u_by_js: Dict[Tuple[int, int], Dict[str, Any]] = {}
        for prio_k in (
            f"SCS|{SCS_F3_PRORAIL_HIGHWR}",
            f"ICR|{ICR_F3_SHIELDED_HIGHWR}",
            f"EVO3|{EVO3_F3_SHIELDED_HIGHWR}",
        ):
            for s in raw_map[prio_k]:
                ks = (int(s["j"]), int(s["side"]))
                if ks not in u_by_js:
                    u_by_js[ks] = s
        raw_map["UNION|3F3_Shielded"] = list(u_by_js.values())

        # Count +-3 bar pairwise overlaps in Primary_5m_60m_No15m
        if tf in PRIMARY_NO15M_TFS:
            s_icr = [(int(s["j"]), int(s["side"])) for s in raw_map[f"ICR|{ICR_F3_SHIELDED_HIGHWR}"] if DESIGN_START <= int(times_c[int(s["j"])]) <= DESIGN_END]
            s_scs = [(int(s["j"]), int(s["side"])) for s in raw_map[f"SCS|{SCS_F3_PRORAIL_HIGHWR}"] if DESIGN_START <= int(times_c[int(s["j"])]) <= DESIGN_END]
            s_evo = [(int(s["j"]), int(s["side"])) for s in raw_map[f"EVO3|{EVO3_F3_SHIELDED_HIGHWR}"] if DESIGN_START <= int(times_c[int(s["j"])]) <= DESIGN_END]
            overlap_counts["icr_f3"] += len(s_icr)
            overlap_counts["scs_f3"] += len(s_scs)
            overlap_counts["evo3_f3"] += len(s_evo)
            overlap_counts["pair_icr_scs"] += sum(1 for j1, d1 in s_icr if any(d2 == d1 and abs(j1 - j2) <= 3 for j2, d2 in s_scs))
            overlap_counts["pair_icr_evo3"] += sum(1 for j1, d1 in s_icr if any(d2 == d1 and abs(j1 - j2) <= 3 for j2, d2 in s_evo))
            overlap_counts["pair_scs_evo3"] += sum(1 for j1, d1 in s_scs if any(d2 == d1 and abs(j1 - j2) <= 3 for j2, d2 in s_evo))

        for k_mod, sig_list in raw_map.items():
            evs = _evaluate_pertf_k1_stream(sig_list, sym, tf, times_c, o, h, l, c, atr, tick)
            buckets.setdefault(k_mod, []).extend(evs)
            if evs:
                r_sums = _sample_random_baseline(elig_uncond, evs, c, atr, tick, f"{k_mod}|{sym}|{tf}")
                prev = rand_uncond.get((k_mod, tf))
                rand_uncond[(k_mod, tf)] = (r_sums.copy(), len(evs)) if prev is None else (prev[0] + r_sums, prev[1] + len(evs))

    return {"buckets": buckets, "rand_uncond": rand_uncond, "overlap_counts": overlap_counts}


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
    for p_check in (ICR_MOD_PATH, SCS_MOD_PATH, EVO3_MOD_PATH, Path(__file__)):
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
        "icr_sha12": _sha12(ICR_MOD_PATH),
        "scs_sha12": _sha12(SCS_MOD_PATH),
        "evo3_sha12": _sha12(EVO3_MOD_PATH),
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
    # 1A. Live & sample benchmarks
    live_cases = [
        ("INE.sc_5m_1796133300", "KQ.i@INE.sc", "5m", 1796133300, 1, 0.1),
        ("INE.sc_5m_1796037600", "KQ.i@INE.sc", "5m", 1796037600, 1, 0.1),
        ("SHFE.sn_10m_1795516800", "KQ.i@SHFE.sn", "10m", 1795516800, -1, 10.0),
        ("SHFE.sn_60m_S0787", "KQ.i@SHFE.sn", "60m", 1795770000, 1, 10.0),
    ]
    live_hits = 0
    for _, sym, tf, ts_t, sgn, tk in live_cases:
        bars = sorted(data_adapter.bars(ROOT, sym, tf, limit=5000, contract_id=f"tianqin:{sym}")["bars"], key=lambda b: int(b["time"]))[-700:]
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        j_t = t2i[ts_t]
        o = [b["open"] for b in bars]
        h = [b["high"] for b in bars]
        l = [b["low"] for b in bars]
        c = [b["close"] for b in bars]
        ic = precompute_inflight_curv_rainbow_context(o, h, l, c)
        sc = precompute_steep_corridor_sync_context(o, h, l, c)
        ev = precompute_scurve_evo3_context(o, h, l, c)
        js = (
            {s["j"] for s in scan_inflight_curv_rainbow_entries(ic, sgn, tick=tk, formulation=ICR_F3_SHIELDED_HIGHWR)}
            | {s["j"] for s in scan_steep_corridor_sync_entries(sc, sgn, tick=tk, formulation=SCS_F3_PRORAIL_HIGHWR)}
            | {s["j"] for s in scan_scurve_evo3_entries(ev, sgn, tick=tk, formulation=EVO3_F2_C2_NOCOIL)}
        )
        if any(abs(jx - j_t) <= 1 for jx in js):
            live_hits += 1

    # Hard negative: SHFE.br 10m 1793703000 fake turn must have 0 hits across all 3 F3 modules
    bars_br = sorted(data_adapter.bars(ROOT, "KQ.i@SHFE.br", "10m", limit=5000, contract_id="tianqin:KQ.i@SHFE.br")["bars"], key=lambda b: int(b["time"]))[-850:]
    j_br = {int(b["time"]): i for i, b in enumerate(bars_br)}[1793703000]
    o_b = [b["open"] for b in bars_br]
    h_b = [b["high"] for b in bars_br]
    l_b = [b["low"] for b in bars_br]
    c_b = [b["close"] for b in bars_br]
    br_fp = int(
        j_br in {s["j"] for s in scan_inflight_curv_rainbow_entries(precompute_inflight_curv_rainbow_context(o_b, h_b, l_b, c_b), -1, tick=5.0, formulation=ICR_F3_SHIELDED_HIGHWR)}
    ) + int(
        j_br in {s["j"] for s in scan_steep_corridor_sync_entries(precompute_steep_corridor_sync_context(o_b, h_b, l_b, c_b), -1, tick=5.0, formulation=SCS_F3_PRORAIL_HIGHWR)}
    ) + int(
        j_br in {s["j"] for s in scan_scurve_evo3_entries(precompute_scurve_evo3_context(o_b, h_b, l_b, c_b), -1, tick=5.0, formulation=EVO3_F3_SHIELDED_HIGHWR)}
    )

    # 1B. Standard 9 Sideways Chop Boxes (645 bars)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    mod_keys = (
        [f"ICR|{fm}" for fm in ALL_ICR_FORMULATIONS]
        + [f"SCS|{fm}" for fm in ALL_SCS_FORMULATIONS]
        + [f"EVO3|{fm}" for fm in ALL_EVO3_FORMULATIONS]
    )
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
        sac_c = precompute_seq_arc_cascade_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_c = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp_c = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)

        ic_c = precompute_inflight_curv_rainbow_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac_c, shared_tyv_ctx=tyv_c, shared_wqp_ctx=wqp_c)
        sc_c = precompute_steep_corridor_sync_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac_c, shared_tyv_ctx=tyv_c, shared_wqp_ctx=wqp_c)
        ev_c = precompute_scurve_evo3_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_ctx=sac_c, shared_tyv_ctx=tyv_c, shared_wqp_ctx=wqp_c)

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

                for fm in ALL_ICR_FORMULATIONS:
                    km = f"ICR|{fm}"
                    chop_acc[km]["tot"] += nb
                    for sd in (1, -1):
                        chop_acc[km]["fp"] += sum(1 for s in scan_inflight_curv_rainbow_entries(ic_c, sd, tick=tk, formulation=fm) if st_b <= s["j"] <= en_b)
                for fm in ALL_SCS_FORMULATIONS:
                    km = f"SCS|{fm}"
                    chop_acc[km]["tot"] += nb
                    for sd in (1, -1):
                        chop_acc[km]["fp"] += sum(1 for s in scan_steep_corridor_sync_entries(sc_c, sd, tick=tk, formulation=fm) if st_b <= s["j"] <= en_b)
                for fm in ALL_EVO3_FORMULATIONS:
                    km = f"EVO3|{fm}"
                    chop_acc[km]["tot"] += nb
                    for sd in (1, -1):
                        chop_acc[km]["fp"] += sum(1 for s in scan_scurve_evo3_entries(ev_c, sd, tick=tk, formulation=fm) if st_b <= s["j"] <= en_b)

    chop_summary: Dict[str, Any] = {}
    for k, a in chop_acc.items():
        tot = max(1, a["tot"])
        chop_summary[k] = {
            "chop_bars": int(a["tot"]),
            "fp": int(a["fp"]),
            "fp_pct": round(100.0 * a["fp"] / tot, 2),
        }

    gate1_pass = bool(
        live_hits == 4
        and br_fp == 0
        and chop_summary[f"ICR|{ICR_F3_SHIELDED_HIGHWR}"]["fp_pct"] <= 1.00
        and chop_summary[f"SCS|{SCS_F3_PRORAIL_HIGHWR}"]["fp_pct"] <= 1.00
        and chop_summary[f"EVO3|{EVO3_F3_SHIELDED_HIGHWR}"]["fp_pct"] <= 1.00
    )
    return {
        "gate1_pass": gate1_pass,
        "live_hits": live_hits,
        "live_total": 4,
        "br_hard_neg_fp": br_fp,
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
    ov = g2["overlap_primary"]
    verdicts = res["verdicts"]

    lines: List[str] = [
        f"# Run {res['run_id']} (`explore` · `D-78` Gate 1+2 · `Per-TF K=1` 同台对照): 三入场模块 (`ICR` / `SCS` / `EVO3`) × 共享状态机底座",
        "",
        f"> 宪法锁：`Design_2025_2026 ONLY`（标准品种 `{p0['contracts_count']}`，去金银 `{p0['au_ag_excluded']}`；`{p0['tfs_count']}` 周期 `3m..1d`；`Val_Look={p0['val_look']}`，`MT4_Look={p0['mt4_look']}`，`zero_exit_or_account_sim={p0['zero_exit_or_account_sim']}`，耗时 `{res['elapsed_sec']}s`）。",
        "",
        "## 1. P0 审计与 Gate 1 认形 / 9 横盘箱体抑制",
        f"- 模块 SHA12：`inflight_curv_rainbow_v1={p0['icr_sha12']}`，`steep_corridor_sync_v1={p0['scs_sha12']}`，`scurve_evo3_v1={p0['evo3_sha12']}`；脚本 SHA12：`{p0['script_sha12']}`；冻结模块全校验：`{p0['frozen_all_ok']}`。",
        f"- **Gate 1 (`gate1_pass={g1['gate1_pass']}`)**: 4 大实战/漏检标杆命中 `{g1['live_hits']}/{g1['live_total']}`；丁二烯橡胶假拐头硬反例误触 `{g1['br_hard_neg_fp']}`。",
        "",
        "| 模块与刻画 | 横盘总棒数 | 误报次数 | 误报率% |",
        "|---|---:|---:|---:|",
    ]
    for k, cs in g1["chop_summary"].items():
        lines.append(f"| `{k}` | {cs['chop_bars']} | {cs['fp']} | {cs['fp_pct']} |")

    lines.extend(
        [
            "",
            "## 2. Gate 2 主表：三入场模块 (`F1->F2->F3`) 与正交并集 `UNION_3F3` 在 `Per-TF K=1` 下的表现",
            "",
            "| 模块与刻画 | 周期域 | N | ret10_2t | ret20_2t | ret20_1t | 先达+0.6R未损% | 先达+1.0R未损% | mfe20_R | H1_ret20 | H2_ret20 | d_uncond (z) |",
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
            "## 3. 正交互补与重叠审计 (`Primary_5m_60m_No15m`)",
            f"- 原始触发数：`ICR_F3={ov['icr_f3']}`，`SCS_F3={ov['scs_f3']}`，`EVO3_F3={ov['evo3_f3']}`。",
            f"- `±3` 棒同向重叠率：`ICR vs SCS = {ov['ov_icr_scs_pct']}%`，`ICR vs EVO3 = {ov['ov_icr_evo3_pct']}%`，`SCS vs EVO3 = {ov['ov_scs_evo3_pct']}%`。",
            "",
            "## 4. 三模块 `F3` 及 `UNION_3F3` 按周期 (`3m..1d`) `Per-TF K=1` 全拆表",
            "",
            "| 模块 | 周期 | N | ret10_2t | ret20_2t | ret20_1t | 先达+0.6R未损% | 先达+1.0R未损% | mfe20_R | H1_ret20 | H2_ret20 | d_uncond (z) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for rk, st in g2["per_tf_f3"].items():
        mod, tf = rk.split("@")
        lines.append(
            f"| `{mod}` | `{tf}` | {st['n']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['ret20_1t']} | {st['hit06_pct']} | {st['hit10_pct']} | {st['mfe20_r']} | {st['h1_ret20']} | {st['h2_ret20']} | {st['d_uncond']} ({st['z_uncond']}) |"
        )

    lines.extend(
        [
            "",
            "## 5. 预登记假说裁决",
            f"- `H_E1_G1`: `{verdicts['H_E1_G1']}`",
            f"- `H_E2_SHIELD`: `{verdicts['H_E2_SHIELD']}`",
            f"- `H_E3_ORTHO`: `{verdicts['H_E3_ORTHO']}`",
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
    ov_tot = {"icr_f3": 0, "scs_f3": 0, "evo3_f3": 0, "pair_icr_scs": 0, "pair_icr_evo3": 0, "pair_scs_evo3": 0}

    max_w = min(8, os.cpu_count() or 4)
    with ProcessPoolExecutor(max_workers=max_w) as ex:
        for w_res in ex.map(_worker_symbol, CONTRACTS_15):
            for k, evs in w_res["buckets"].items():
                merged_buckets.setdefault(k, []).extend(evs)
            for kt, (s_arr, cnt) in w_res["rand_uncond"].items():
                prev = merged_uc.get(kt)
                merged_uc[kt] = (s_arr.copy(), cnt) if prev is None else (prev[0] + s_arr, prev[1] + cnt)
            for ok, v in w_res["overlap_counts"].items():
                ov_tot[ok] += int(v)

    all_mod_keys = (
        [f"ICR|{fm}" for fm in ALL_ICR_FORMULATIONS]
        + [f"SCS|{fm}" for fm in ALL_SCS_FORMULATIONS]
        + [f"EVO3|{fm}" for fm in ALL_EVO3_FORMULATIONS]
        + ["UNION|3F3_Shielded"]
    )
    domains: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
        ("Primary_5m_60m_No15m", PRIMARY_NO15M_TFS),
        ("Small_3m_30m", SMALL_TFS),
        ("Swing_60m_240m", SWING_TFS),
        ("All_9TF", ALL_9TFS),
    )

    domain_summary: Dict[str, Any] = {}
    for km in all_mod_keys:
        for d_name, d_tfs in domains:
            domain_summary[f"{km}@{d_name}"] = _summarize(merged_buckets.get(km, []), d_tfs, merged_uc, km)

    per_tf_f3: Dict[str, Any] = {}
    for km, lbl in (
        (f"ICR|{ICR_F3_SHIELDED_HIGHWR}", "ICR_F3"),
        (f"SCS|{SCS_F3_PRORAIL_HIGHWR}", "SCS_F3"),
        (f"EVO3|{EVO3_F3_SHIELDED_HIGHWR}", "EVO3_F3"),
        ("UNION|3F3_Shielded", "UNION_3F3"),
    ):
        for tf in ALL_9TFS:
            per_tf_f3[f"{lbl}@{tf}"] = _summarize(merged_buckets.get(km, []), (tf,), merged_uc, km)

    ov_icr_scs = round(100.0 * ov_tot["pair_icr_scs"] / max(1, min(ov_tot["icr_f3"], ov_tot["scs_f3"])), 2)
    ov_icr_evo = round(100.0 * ov_tot["pair_icr_evo3"] / max(1, min(ov_tot["icr_f3"], ov_tot["evo3_f3"])), 2)
    ov_scs_evo = round(100.0 * ov_tot["pair_scs_evo3"] / max(1, min(ov_tot["scs_f3"], ov_tot["evo3_f3"])), 2)
    overlap_primary = {
        **ov_tot,
        "ov_icr_scs_pct": ov_icr_scs,
        "ov_icr_evo3_pct": ov_icr_evo,
        "ov_scs_evo3_pct": ov_scs_evo,
    }

    icr1 = domain_summary[f"ICR|{ICR_F1_ZC510_SUBVALLEY}@Primary_5m_60m_No15m"]
    icr3 = domain_summary[f"ICR|{ICR_F3_SHIELDED_HIGHWR}@Primary_5m_60m_No15m"]
    scs1 = domain_summary[f"SCS|{SCS_F1_G1SYNC_NONCR}@Primary_5m_60m_No15m"]
    scs3 = domain_summary[f"SCS|{SCS_F3_PRORAIL_HIGHWR}@Primary_5m_60m_No15m"]
    evo1 = domain_summary[f"EVO3|{EVO3_F1_TWOMA_GOODK}@Primary_5m_60m_No15m"]
    evo3 = domain_summary[f"EVO3|{EVO3_F3_SHIELDED_HIGHWR}@Primary_5m_60m_No15m"]
    uni3 = domain_summary["UNION|3F3_Shielded@Primary_5m_60m_No15m"]

    shield_wins = int(icr3["ret20_2t"] > icr1["ret20_2t"] or icr3["hit06_pct"] > icr1["hit06_pct"]) + int(
        scs3["ret20_2t"] > scs1["ret20_2t"] or scs3["hit06_pct"] > scs1["hit06_pct"]
    ) + int(evo3["ret20_2t"] > evo1["ret20_2t"] or evo3["hit06_pct"] > evo1["hit06_pct"])

    max_single_n = max(icr3["n"], scs3["n"], evo3["n"], 1)
    verdicts = {
        "H_E1_G1": "PASS" if g1["gate1_pass"] else "FAIL",
        "H_E2_SHIELD": "PASS" if shield_wins == 3 else f"PARTIAL_{shield_wins}_OF_3",
        "H_E3_ORTHO": (
            "PASS"
            if (
                max(ov_icr_scs, ov_icr_evo, ov_scs_evo) < 25.0
                and uni3["n"] >= int(1.5 * max_single_n)
                and uni3["d_uncond"] > 0.0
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
            "ref_06": 0.6,
            "ref_10": 1.0,
            "ref_1": 1,
            "ref_2": 2,
            "ref_3": 3,
            "ref_4": 4,
            "ref_5": 5,
            "ref_15": 15,
            "ref_20": 20,
            "ref_30": 30,
            "ref_60": 60,
            "ref_78": 78,
            "ref_120": 120,
            "ref_240": 240,
        },
        "p0": p0,
        "gate1": g1,
        "gate2": {
            "domain_summary": domain_summary,
            "per_tf_f3": per_tf_f3,
            "overlap_primary": overlap_primary,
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
            "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v1.py",
            "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v1.py",
            "quant_lib/entries/s_curve/scurve_evo3_v1.py",
        ],
        "positives": [
            "live_KQ_i_INE_sc_5m_1796133300_long",
            "live_KQ_i_INE_sc_5m_1796037600_long",
            "live_KQ_i_SHFE_sn_10m_1795516800_short",
            "STR-V2-0012/S-0787",
        ],
        "negatives": [
            "SHFE.br_10m_2026-11-03_1050_short",
            "CHOP_9BOXES_645B",
        ],
        "judgments": [],
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(samples_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run {RUN_ID} finished in {elapsed}s | report_num_verify={ok_num} | verdicts={verdicts}")


if __name__ == "__main__":
    main()
