#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 259 (`explore` · `D-78` Gate 1 + Gate 2 Pure Bare-Price Event Study & Top-Arc Ablation):
`rail_deep_squat_arc_v1` — Dual-Scale Isomorphic Rail Deep-Squat & Top-Deceleration-Arc FSM
(`D-72 / D-75 / D-78 / D-80 / D-81`).

Hard Constitutional Locks:
  - Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts ONLY, excluding
    `SHFE.au` & `SHFE.ag` per `D-81`, across `15m, 30m, 60m, 120m, 240m, 1d`; `Val_Look = 0`,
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
import multiprocessing as mp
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

RUN_ID = 259
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import verify_report_numbers_in_json  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (  # noqa: E402
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    precompute_rail_touch_goodk_context,
)
from quant_lib.entries.s_curve.scurve_evolved_v2 import scan_scurve_evolved_v2  # noqa: E402
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v3 import (  # noqa: E402
    precompute_ma_cascade_v3_context,
    scan_ma_cascade_v3_for_side,
)
from quant_lib.regimes.rail_deep_squat_arc_fsm import (  # noqa: E402
    ALL_RDS_FORMULATIONS,
    ALL_RDS_SCALES,
    F1_CORE_TOPARC_RESUME,
    F2_STRICT_RAILHOLD_TOPARC,
    F3_NO_TOPARC_CONTROL,
    SCALE_20_35_DEEP_POCKET,
    SCALE_50_60_BIG_MA10_S,
    precompute_rail_deep_squat_arc_context,
    scan_rail_deep_squat_arc_for_side,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_atr14, compute_sma  # noqa: E402

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"
NEW_MODULE_PATH = ROOT / "quant_lib/regimes/rail_deep_squat_arc_fsm/rail_deep_squat_arc_v1.py"

DESIGN_START = 1735689600   # 2025-01-01 00:00 UTC
DESIGN_END = 1796169600     # 2026-12-01 00:00 UTC (completed bars only)
SPLIT_2026_TS = 1767225600  # 2026-01-01 00:00 UTC (H1 = 2025, H2 = 2026)
WARMUP_BARS = 180
N_RAND_SEEDS = 20

# D-81: 15 standard contracts ONLY (exclude SHFE.au & SHFE.ag)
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
CORE_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")
SWING_TFS: Tuple[str, ...] = ("60m", "120m", "240m")
INTRADAY_TFS: Tuple[str, ...] = ("15m", "30m")

FROZEN_EXPECTED_SHA12: Dict[str, Tuple[Path, str]] = {
    "scurve_evolved_v2": (ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py", "9ce5cabe2cfb"),
    "twin_ma_floor_fsm_v1": (ROOT / "quant_lib/regimes/twin_ma_floor_fsm/v1.py", "e13ee9b030d4"),
    "ma2035_orbit_v2": (ROOT / "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py", "05f141327a60"),
    "rail_touch_goodk_v1": (ROOT / "quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py", "03631a3f05a3"),
}


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(
        hashlib.blake2b(f"r259|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
        "little",
    )


def _dedup_min_gap(rows: Sequence[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], int(r["eval_dir"])), []).append(r)
    kept: List[Dict[str, Any]] = []
    for grp in by_bucket.values():
        grp.sort(key=lambda x: int(x["j_local"]))
        last_j = -(10**9)
        for r in grp:
            j = int(r["j_local"])
            if j - last_j >= min_gap:
                kept.append(r)
                last_j = j
    return kept


def _agg(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "ret5_2t": 0.0,
            "ret10_2t": 0.0,
            "ret20_2t": 0.0,
            "ret20_1t": 0.0,
            "ret20_gross": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20_2t": 0.0,
        }
    r5 = np.array([r["ret5_2t"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10_2t"] for r in rows], dtype=np.float64)
    r20_2t = np.array([r["ret20_2t"] for r in rows], dtype=np.float64)
    r20_1t = np.array([r["ret20_1t"] for r in rows], dtype=np.float64)
    r20_g = np.array([r["ret20_gross"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret5_2t": round(float(np.mean(r5)), 4),
        "ret10_2t": round(float(np.mean(r10)), 4),
        "ret20_2t": round(float(np.mean(r20_2t)), 4),
        "ret20_1t": round(float(np.mean(r20_1t)), 4),
        "ret20_gross": round(float(np.mean(r20_g)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20_2t": round(float(np.mean(r20_2t > 0.0) * 100.0), 2),
    }


def _subset_stats(
    rows: Sequence[Dict[str, Any]],
    uncond_sums: Optional[np.ndarray] = None,
    uncond_cnt: int = 0,
    samegate_sums: Optional[np.ndarray] = None,
    samegate_cnt: int = 0,
) -> Dict[str, Any]:
    all_st = _agg(rows)
    h1_st = _agg([r for r in rows if r["half"] == 1])
    h2_st = _agg([r for r in rows if r["half"] == 2])
    d20_st = _agg(_dedup_min_gap(rows, 20))
    out: Dict[str, Any] = {
        **all_st,
        "half1_n": h1_st["n"],
        "half1_ret20_2t": h1_st["ret20_2t"],
        "half2_n": h2_st["n"],
        "half2_ret20_2t": h2_st["ret20_2t"],
        "dedup20_n": d20_st["n"],
        "dedup20_ret20_2t": d20_st["ret20_2t"],
    }
    if uncond_sums is not None and uncond_cnt > 0 and all_st["n"] > 0:
        sm = uncond_sums / float(uncond_cnt)
        rm = float(np.mean(sm))
        rs = float(np.std(sm, ddof=1)) if len(sm) > 1 else 0.0
        out["uncond_rand_ret20_2t"] = round(rm, 4)
        out["delta_vs_uncond"] = round(all_st["ret20_2t"] - rm, 4)
        out["z_vs_uncond"] = round((all_st["ret20_2t"] - rm) / rs, 2) if rs > 1e-9 else 0.0
    if samegate_sums is not None and samegate_cnt > 0 and all_st["n"] > 0:
        sm = samegate_sums / float(samegate_cnt)
        rm = float(np.mean(sm))
        rs = float(np.std(sm, ddof=1)) if len(sm) > 1 else 0.0
        out["samegate_rand_ret20_2t"] = round(rm, 4)
        out["delta_vs_samegate"] = round(all_st["ret20_2t"] - rm, 4)
        out["z_vs_samegate"] = round((all_st["ret20_2t"] - rm) / rs, 2) if rs > 1e-9 else 0.0
    return out


def _eval_event_row(
    sym: str,
    tf: str,
    j: int,
    eval_dir: int,
    ts_arr: np.ndarray,
    h0: np.ndarray,
    l0: np.ndarray,
    c0: np.ndarray,
    atr: np.ndarray,
    tick: float,
    extra: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    n = len(c0)
    if j + 20 >= n:
        return None
    a = float(atr[j])
    if not (np.isfinite(a) and a > 0.0):
        return None
    bt = int(ts_arr[j])
    c1t = 1.0 * tick
    c2t = 2.0 * tick
    s = float(eval_dir)
    raw5 = s * float(c0[j + 5] - c0[j])
    raw10 = s * float(c0[j + 10] - c0[j])
    raw20 = s * float(c0[j + 20] - c0[j])
    if eval_dir == 1:
        mfe20 = float((np.max(h0[j + 1 : j + 21] - c0[j]) - c2t) / a)
        mae20 = float((np.min(l0[j + 1 : j + 21] - c0[j]) - c2t) / a)
    else:
        mfe20 = float((np.max(c0[j] - l0[j + 1 : j + 21]) - c2t) / a)
        mae20 = float((np.min(c0[j] - h0[j + 1 : j + 21]) - c2t) / a)
    row: Dict[str, Any] = {
        "sym": sym,
        "tf": tf,
        "eval_dir": int(eval_dir),
        "j_local": int(j),
        "ts": bt,
        "half": 1 if bt < SPLIT_2026_TS else 2,
        "ret5_2t": (raw5 - c2t) / a,
        "ret10_2t": (raw10 - c2t) / a,
        "ret20_2t": (raw20 - c2t) / a,
        "ret20_1t": (raw20 - c1t) / a,
        "ret20_gross": raw20 / a,
        "mfe20": mfe20,
        "mae20": mae20,
    }
    if extra:
        row.update(extra)
    return row


def _load_sample_bars_with_fallback(sid: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    sdir = ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"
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
    # AST check on new module & this script
    mod_src = NEW_MODULE_PATH.read_text(encoding="utf-8")
    script_src = Path(__file__).read_text(encoding="utf-8")
    zero_exit_or_account_sim = True
    for src_txt, is_mod in ((mod_src, True), (script_src, False)):
        tree = ast.parse(src_txt)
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
        "new_module_sha12": _sha12(NEW_MODULE_PATH),
        "script_sha12": _sha12(Path(__file__)),
        "zero_exit_or_account_sim": zero_exit_or_account_sim,
        "frozen_all_ok": frozen_ok,
        "frozen_sha12": frozen_sha,
        "val_look": 0,
        "mt4_look": 0,
        "contracts_count": len(CONTRACTS_15),
        "au_ag_excluded": ("KQ.i@SHFE.au" not in CONTRACTS_15) and ("KQ.i@SHFE.ag" not in CONTRACTS_15),
    }


def _run_gate1() -> Dict[str, Any]:
    # 1A. 4 ZPJ real samples (1x Scale B + 2x Scale A = 8 windows)
    zpj_cases = [
        ("RDS-POS-001-1x", "KQ.i@DCE.p", "s120m", "2026-11-12 09:00", "2026-11-20 09:00", -1, SCALE_50_60_BIG_MA10_S),
        ("RDS-POS-002-1x", "KQ.i@CFFEX.IM", "s120m", "2026-11-10 09:00", "2026-11-17 15:00", -1, SCALE_50_60_BIG_MA10_S),
        ("RDS-POS-003-1x", "KQ.i@CFFEX.IM", "30m", "2026-11-24 09:30", "2026-11-25 15:00", -1, SCALE_50_60_BIG_MA10_S),
        ("RDS-POS-004-1x", "KQ.i@SHFE.sn", "s60m", "2026-11-24 11:00", "2026-11-25 09:00", -1, SCALE_50_60_BIG_MA10_S),
        ("RDS-POS-001-2x", "KQ.i@DCE.p", "s240m", "2026-11-12 09:00", "2026-11-20 09:00", -1, SCALE_20_35_DEEP_POCKET),
        ("RDS-POS-002-2x", "KQ.i@CFFEX.IM", "s240m", "2026-11-10 09:00", "2026-11-17 15:00", -1, SCALE_20_35_DEEP_POCKET),
        ("RDS-POS-003-2x", "KQ.i@CFFEX.IM", "s60m", "2026-11-24 09:30", "2026-11-25 15:00", -1, SCALE_20_35_DEEP_POCKET),
        ("RDS-POS-004-2x", "KQ.i@SHFE.sn", "s120m", "2026-11-24 11:00", "2026-11-25 09:00", -1, SCALE_20_35_DEEP_POCKET),
    ]
    sample_results: List[Dict[str, Any]] = []
    f2_hits_total = 0
    f2_opp_fp_total = 0
    for cid, sym, fq, t0, t1, sgn, sc in zpj_cases:
        res = data_adapter.bars(ROOT, sym, fq, limit=4000, contract_id=f"tianqin:{sym}")
        bars = res["bars"] if isinstance(res, dict) else res
        o = np.array([b["open"] for b in bars], dtype=np.float64)
        h = np.array([b["high"] for b in bars], dtype=np.float64)
        l = np.array([b["low"] for b in bars], dtype=np.float64)
        c = np.array([b["close"] for b in bars], dtype=np.float64)
        ts = [dt.datetime.fromtimestamp(int(b["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M") for b in bars]
        idxs = [i for i, s in enumerate(ts) if t0 <= s <= t1]
        ctx = precompute_rail_deep_squat_arc_context(o, h, l, c, scales=(sc,))
        per_fm: Dict[str, Any] = {}
        for fm in ALL_RDS_FORMULATIONS:
            d_same = scan_rail_deep_squat_arc_for_side(ctx, sgn, scale=sc, formulation=fm)
            d_opp = scan_rail_deep_squat_arc_for_side(ctx, -sgn, scale=sc, formulation=fm)
            sh = [ts[i] for i in idxs if d_same["is_resume_confirm"][i]]
            oh = [ts[i] for i in idxs if d_opp["is_resume_confirm"][i]]
            per_fm[fm] = {"same_hits": sh, "opp_fp": oh}
            if fm == F2_STRICT_RAILHOLD_TOPARC:
                if len(sh) >= 1:
                    f2_hits_total += 1
                f2_opp_fp_total += len(oh)
        sample_results.append({"id": cid, "sym": sym, "tf": fq, "scale": sc, "by_form": per_fm})

    # 1B. Exact Run 245/248/249/255 9 Pre-trend Sideways Chop Boxes (645 bars)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    chop_acc: Dict[str, Dict[str, int]] = {}
    for sc in ALL_RDS_SCALES:
        for fm in ALL_RDS_FORMULATIONS:
            chop_acc[f"{sc}|{fm}"] = {"tot": 0, "fp": 0}
    for sid in sids_chop_10:
        meta, bars = _load_sample_bars_with_fallback(sid)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        rds_ctx = precompute_rail_deep_squat_arc_context(o, h, l, c)
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
        s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
        s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
        m35, m50, m60 = compute_sma(c, 35), compute_sma(c, 50), compute_sma(c, 60)
        atr = compute_atr14(h, l, c)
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
                for sc in ALL_RDS_SCALES:
                    for fm in ALL_RDS_FORMULATIONS:
                        acc = chop_acc[f"{sc}|{fm}"]
                        acc["tot"] += nb
                        for sd in (1, -1):
                            d = scan_rail_deep_squat_arc_for_side(rds_ctx, sd, scale=sc, formulation=fm)
                            acc["fp"] += int(np.sum(d["is_resume_confirm"][sl_c]))

    chop_summary: Dict[str, Any] = {}
    for k, a in chop_acc.items():
        tot = max(1, a["tot"])
        chop_summary[k] = {
            "chop_bars": int(a["tot"]),
            "fp": int(a["fp"]),
            "fp_pct": round(100.0 * a["fp"] / tot, 2),
        }

    gate1_pass = bool(
        f2_hits_total == 8
        and f2_opp_fp_total == 0
        and chop_summary[f"{SCALE_20_35_DEEP_POCKET}|{F2_STRICT_RAILHOLD_TOPARC}"]["fp_pct"] <= 1.00
        and chop_summary[f"{SCALE_50_60_BIG_MA10_S}|{F2_STRICT_RAILHOLD_TOPARC}"]["fp_pct"] <= 1.00
    )
    return {
        "gate1_pass": gate1_pass,
        "zpj_8_samples_f2_hits": f2_hits_total,
        "zpj_8_samples_f2_opp_fp": f2_opp_fp_total,
        "sample_results": sample_results,
        "chop_summary": chop_summary,
    }


def _worker_symbol(sym: str) -> Dict[str, Any]:
    """Process one contract across all 6 timeframes in Design_2025_2026."""
    tick = safe_tick(sym)
    events: Dict[str, List[Dict[str, Any]]] = {
        f"{sc}|{fm}": [] for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    uncond_sums: Dict[str, Dict[str, np.ndarray]] = {
        f"{sc}|{fm}": {tf: np.zeros(N_RAND_SEEDS, dtype=np.float64) for tf in CORE_TFS}
        for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    uncond_cnts: Dict[str, Dict[str, int]] = {
        f"{sc}|{fm}": {tf: 0 for tf in CORE_TFS}
        for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    samegate_sums: Dict[str, Dict[str, np.ndarray]] = {
        f"{sc}|{fm}": {tf: np.zeros(N_RAND_SEEDS, dtype=np.float64) for tf in CORE_TFS}
        for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    samegate_cnts: Dict[str, Dict[str, int]] = {
        f"{sc}|{fm}": {tf: 0 for tf in CORE_TFS}
        for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    post_preext_rows: Dict[str, List[Dict[str, Any]]] = {
        SCALE_20_35_DEEP_POCKET: [],
        SCALE_50_60_BIG_MA10_S: [],
    }
    evo2_veto_rows: List[Dict[str, Any]] = []
    evo2_nonveto_rows: List[Dict[str, Any]] = []
    overlap_acc: Dict[str, Dict[str, int]] = {
        f"{sc}|{F2_STRICT_RAILHOLD_TOPARC}": {"total": 0, "hit_evo2": 0, "hit_casc": 0, "hit_any": 0}
        for sc in ALL_RDS_SCALES
    }

    for tf in CORE_TFS:
        res = data_adapter.bars(ROOT, sym, tf, limit=25000, contract_id=f"tianqin:{sym}")
        bars = res["bars"] if isinstance(res, dict) else res
        if not bars or len(bars) < WARMUP_BARS + 30:
            continue
        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        # Keep only completed bars <= DESIGN_END
        valid_end = int(np.searchsorted(ts, DESIGN_END, side="right"))
        if valid_end < WARMUP_BARS + 30:
            continue
        bars = bars[:valid_end]
        ts = ts[:valid_end]
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        n = len(c)

        rds_ctx = precompute_rail_deep_squat_arc_context(o, h, l, c)
        pctx = rds_ctx["prim_ctx"]
        atr = pctx["atr"]

        # Precompute active Evo2_v2 & Cascade_v3 x RTG_v1 masks for non-overlap & veto audits
        evo2_res = scan_scurve_evolved_v2(o, h, l, c, times=ts, mode="gold_a_it")
        evo2_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        for ev in evo2_res.get("events", []):
            j_ev = int(ev["j"])
            sd_ev = 1 if ev.get("side") == "long" else -1
            if 0 <= j_ev < n:
                evo2_mask[sd_ev][j_ev] = True

        casc_ctx = precompute_ma_cascade_v3_context(o, h, l, c)
        rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)
        casc_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        for sd in (1, -1):
            c_d = scan_ma_cascade_v3_for_side(casc_ctx, sd)
            c_ok = c_d["cascade_state"] >= 2
            r1 = rtg_ctx["by_form"][RTG_F1_RAIL_POCKET][sd]
            r2 = rtg_ctx["by_form"][RTG_F2_TWOBAR_PAUSE][sd]
            if isinstance(r1, dict):
                r1 = r1["is_trigger"]
            if isinstance(r2, dict):
                r2 = r2["is_trigger"]
            casc_mask[sd] = c_ok & (r1 | r2)

        in_design = (ts >= DESIGN_START) & (ts <= DESIGN_END)
        valid_j_mask = in_design & (np.arange(n) >= WARMUP_BARS) & (np.arange(n) < n - 20) & np.isfinite(atr) & (atr > 0.0)
        uncond_pool = np.flatnonzero(valid_j_mask)

        # Counter-trend veto audit: Evo2_v2 events vs opposite-side Scale B RDS1_REBOUND_TO_RAIL
        d_b_pos = scan_rail_deep_squat_arc_for_side(rds_ctx, 1, scale=SCALE_50_60_BIG_MA10_S, formulation=F2_STRICT_RAILHOLD_TOPARC)
        d_b_neg = scan_rail_deep_squat_arc_for_side(rds_ctx, -1, scale=SCALE_50_60_BIG_MA10_S, formulation=F2_STRICT_RAILHOLD_TOPARC)
        for ev in evo2_res.get("events", []):
            j_ev = int(ev["j"])
            if not (0 <= j_ev < n and valid_j_mask[j_ev]):
                continue
            sd_ev = 1 if ev.get("side") == "long" else -1
            opp_reb = bool((d_b_neg if sd_ev == 1 else d_b_pos)["is_rebound_to_rail"][j_ev])
            row = _eval_event_row(sym, tf, j_ev, sd_ev, ts, h, l, c, atr, tick, {"tier": ev.get("tier", "")})
            if row is not None:
                if opp_reb:
                    evo2_veto_rows.append(row)
                else:
                    evo2_nonveto_rows.append(row)

        # Evaluate all (scale, formulation) combinations
        for sc in ALL_RDS_SCALES:
            for fm in ALL_RDS_FORMULATIONS:
                key = f"{sc}|{fm}"
                for sd in (1, -1):
                    d = scan_rail_deep_squat_arc_for_side(rds_ctx, sd, scale=sc, formulation=fm)
                    trig_js = np.flatnonzero(d["is_resume_confirm"] & valid_j_mask)
                    if len(trig_js) == 0:
                        continue
                    for j in trig_js:
                        row = _eval_event_row(sym, tf, int(j), sd, ts, h, l, c, atr, tick)
                        if row is not None:
                            events[key].append(row)
                            if fm == F2_STRICT_RAILHOLD_TOPARC:
                                lo = max(0, int(j) - 3)
                                hi = min(n, int(j) + 4)
                                h_e = bool(np.any(evo2_mask[sd][lo:hi]))
                                h_c = bool(np.any(casc_mask[sd][lo:hi]))
                                oa = overlap_acc[key]
                                oa["total"] += 1
                                if h_e:
                                    oa["hit_evo2"] += 1
                                if h_c:
                                    oa["hit_casc"] += 1
                                if h_e or h_c:
                                    oa["hit_any"] += 1

                    # Same-rail-gate pool (bars where rail_ok holds for same scale & side)
                    if sc == SCALE_50_60_BIG_MA10_S:
                        f56 = rds_ctx["floor_states"][(50, 60)][sd]
                        rail_mask = (f56 == 2) if fm != F1_CORE_TOPARC_RESUME else (f56 >= 1)
                    else:
                        m20 = float(sd) * pctx["kin"][20]["ma_rel"]
                        m35 = float(sd) * pctx["kin"][35]["ma_rel"]
                        u35 = float(sd) * pctx["kin"][35]["v_tilde"]
                        g2035 = (m20 - m35) / np.where(atr > 0.0, atr, np.nan)
                        rail_mask = (g2035 > (0.20 if fm != F1_CORE_TOPARC_RESUME else 0.10)) & (
                            u35 > (0.15 if fm != F1_CORE_TOPARC_RESUME else 0.0)
                        )
                    sg_pool = np.flatnonzero(valid_j_mask & rail_mask)

                    k_n = len(trig_js)
                    # Unconditional & Same-gate 20-seed random controls
                    if len(uncond_pool) > 0:
                        for s_idx in range(N_RAND_SEEDS):
                            rng = np.random.default_rng(_det_seed(f"uc|{sym}|{tf}|{key}|{sd}", s_idx))
                            picks = rng.choice(uncond_pool, size=k_n, replace=(k_n > len(uncond_pool)))
                            rets = (float(sd) * (c[picks + 20] - c[picks]) - 2.0 * tick) / atr[picks]
                            uncond_sums[key][tf][s_idx] += float(np.sum(rets))
                        uncond_cnts[key][tf] += k_n
                    if len(sg_pool) > 0:
                        for s_idx in range(N_RAND_SEEDS):
                            rng = np.random.default_rng(_det_seed(f"sg|{sym}|{tf}|{key}|{sd}", s_idx))
                            picks = rng.choice(sg_pool, size=k_n, replace=(k_n > len(sg_pool)))
                            rets = (float(sd) * (c[picks + 20] - c[picks]) - 2.0 * tick) / atr[picks]
                            samegate_sums[key][tf][s_idx] += float(np.sum(rets))
                        samegate_cnts[key][tf] += k_n

                # Post-pre-extreme exhaustion bars (`RDS4_POST_PREEXT_LATE`, post_preext_bars == 3)
                if fm == F2_STRICT_RAILHOLD_TOPARC:
                    for sd in (1, -1):
                        d = scan_rail_deep_squat_arc_for_side(rds_ctx, sd, scale=sc, formulation=fm)
                        late_js = np.flatnonzero(d["is_post_preext_late"] & (d["post_preext_bars"] == 3) & valid_j_mask)
                        for j in late_js:
                            row = _eval_event_row(sym, tf, int(j), sd, ts, h, l, c, atr, tick)
                            if row is not None:
                                post_preext_rows[sc].append(row)

    return {
        "sym": sym,
        "events": events,
        "uncond_sums": uncond_sums,
        "uncond_cnts": uncond_cnts,
        "samegate_sums": samegate_sums,
        "samegate_cnts": samegate_cnts,
        "post_preext_rows": post_preext_rows,
        "evo2_veto_rows": evo2_veto_rows,
        "evo2_nonveto_rows": evo2_nonveto_rows,
        "overlap_acc": overlap_acc,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_audit"]
    g1 = res["gate1"]
    g2 = res["gate2"]
    lines: List[str] = []
    lines.append("# Run 259 (`explore` · `D-78` Gate 1+2 纯裸价体检): `rail_deep_squat_arc_v1` 双尺度深蹲与顶部减速反弧状态机")
    lines.append("")
    lines.append("> 宪法锁：`Design_2025_2026 ONLY`（15 个标准天勤指数品种，按 `D-81` 彻底剔除 `SHFE.au / SHFE.ag`；`15m..1d` 6 周期；`Val_Look=0`、`MT4_Look=0`、`zero_exit_or_account_sim=True`）。")
    lines.append("")
    lines.append("## 1. P0 审计与门控总表")
    lines.append(f"- 模块 SHA12：`{p0['new_module_sha12']}`；脚本 SHA12：`{p0['script_sha12']}`；冻结模块全校验：`{p0['frozen_all_ok']}`；`zero_exit_or_account_sim={p0['zero_exit_or_account_sim']}`；标准品种数：`{p0['contracts_count']}`（`au/ag` 已剔除：`{p0['au_ag_excluded']}`）。")
    lines.append(f"- **Gate 1 裁决**：`gate1_pass={g1['gate1_pass']}`；ZPJ 4 样本双尺度 8 窗口 `F2` 命中：`{g1['zpj_8_samples_f2_hits']}/8`，反向误报：`{g1['zpj_8_samples_f2_opp_fp']}`。")
    lines.append(f"- **9 震荡箱体（645 根）`F2` 误报率**：Scale A (`20_35`) `{g1['chop_summary'][f'{SCALE_20_35_DEEP_POCKET}|{F2_STRICT_RAILHOLD_TOPARC}']['fp_pct']}%` (`{g1['chop_summary'][f'{SCALE_20_35_DEEP_POCKET}|{F2_STRICT_RAILHOLD_TOPARC}']['fp']}` 次)；Scale B (`50_60`) `{g1['chop_summary'][f'{SCALE_50_60_BIG_MA10_S}|{F2_STRICT_RAILHOLD_TOPARC}']['fp_pct']}%` (`{g1['chop_summary'][f'{SCALE_50_60_BIG_MA10_S}|{F2_STRICT_RAILHOLD_TOPARC}']['fp']}` 次)。")
    lines.append("")
    lines.append("## 2. Gate 2 全市场纯裸价分布汇总（15 品种 × 6 周期，`15m..1d` vs `60m..240m` 波段）")
    lines.append("")
    lines.append("| 尺度 | 表述 | 区间 | N | ret10_2t | ret20_2t | wr20_2t% | H1_ret20 | H2_ret20 | d_uncond (z) | d_samegate (z) |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for sc_lbl, sc in (("ScaleA_2035", SCALE_20_35_DEEP_POCKET), ("ScaleB_5060", SCALE_50_60_BIG_MA10_S)):
        for fm_lbl, fm in (("F1_Core", F1_CORE_TOPARC_RESUME), ("F2_StrictTopArc", F2_STRICT_RAILHOLD_TOPARC), ("F3_NoTopArc", F3_NO_TOPARC_CONTROL)):
            k = f"{sc}|{fm}"
            for grp_lbl, grp_key in (("All_15m_1d", "all_6tf"), ("Swing_60_240", "swing_60_240")):
                st = g2["by_mode"][k][grp_key]
                lines.append(
                    f"| {sc_lbl} | {fm_lbl} | {grp_lbl} | {st['n']} | {st['ret10_2t']} | {st['ret20_2t']} | {st['wr20_2t']} | "
                    f"{st['half1_ret20_2t']} | {st['half2_ret20_2t']} | {st.get('delta_vs_uncond', 0.0)} ({st.get('z_vs_uncond', 0.0)}) | "
                    f"{st.get('delta_vs_samegate', 0.0)} ({st.get('z_vs_samegate', 0.0)}) |"
                )
    lines.append("")
    lines.append("## 3. `F2_StrictRailHold_TopArc` 分周期拆表（15 品种）")
    lines.append("")
    lines.append("| 尺度 | 周期 | N | ret5_2t | ret10_2t | ret20_2t | wr20_2t% | mfe20 | mae20 | H1_ret20 | H2_ret20 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for sc_lbl, sc in (("ScaleA_2035", SCALE_20_35_DEEP_POCKET), ("ScaleB_5060", SCALE_50_60_BIG_MA10_S)):
        k = f"{sc}|{F2_STRICT_RAILHOLD_TOPARC}"
        for tf in CORE_TFS:
            st = g2["by_mode"][k]["by_tf"][tf]
            lines.append(
                f"| {sc_lbl} | {tf} | {st['n']} | {st['ret5_2t']} | {st['ret10_2t']} | {st['ret20_2t']} | "
                f"{st['wr20_2t']} | {st['mfe20']} | {st['mae20']} | {st['half1_ret20_2t']} | {st['half2_ret20_2t']} |"
            )
    lines.append("")
    lines.append("## 4. 关键专项消融与生态审计")
    lines.append("")
    for sc_lbl, sc in (("ScaleA_2035", SCALE_20_35_DEEP_POCKET), ("ScaleB_5060", SCALE_50_60_BIG_MA10_S)):
        ab = g2["top_arc_ablation"][sc]
        ov = g2["overlap_vs_active"][f"{sc}|{F2_STRICT_RAILHOLD_TOPARC}"]
        lt = g2["post_preext_exhaustion"][sc]
        lines.append(
            f"- **{sc_lbl} 顶部减速反弧消融 (`F2` vs `F3\\F2` 尖顶无弧子集)**：`F2` 全周期 `N={ab['f2_n']}`, `ret20_2t={ab['f2_ret20_2t']}`；"
            f"`F3\\F2`（被顶弧拦截的尖顶无弧反抽）`N={ab['rejected_no_arc']['n']}`, `ret20_2t={ab['rejected_no_arc']['ret20_2t']}`, `wr20_2t={ab['rejected_no_arc']['wr20_2t']}%`。"
        )
        lines.append(
            f"- **{sc_lbl} 与现役 `Evo2_v2 ∪ Cascade_v3` 重叠审计 (`±3` 根)**：总事件 `{ov['total']}`，非重叠率 `{ov['non_overlap_pct']}%`（命中 `Evo2={ov['hit_evo2']}`，命中 `CascV3={ov['hit_casc']}`）。"
        )
        lines.append(
            f"- **{sc_lbl} 破前极值后末段衰竭 (`RDS4_POST_PREEXT_LATE`, `bar=3`)**：`N={lt['n']}`, `ret10_2t={lt['ret10_2t']}`, `ret20_2t={lt['ret20_2t']}`, `wr20_2t={lt['wr20_2t']}%`。"
        )
    vt = g2["counter_rebound_veto_audit"]
    lines.append(
        f"- **反向否决开关审计 (`Evo2_v2` 撞上反向 Scale B `RDS1_REBOUND_TO_RAIL`)**：被拦截子集 `N={vt['vetoed']['n']}`, `ret20_2t={vt['vetoed']['ret20_2t']}`, `wr20_2t={vt['vetoed']['wr20_2t']}%`；未拦截子集 `N={vt['non_vetoed']['n']}`, `ret20_2t={vt['non_vetoed']['ret20_2t']}`, `wr20_2t={vt['non_vetoed']['wr20_2t']}%`。"
    )
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = _run_p0_checks()
    g1 = _run_gate1()

    ctx = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=6, mp_context=ctx) as ex:
        worker_results = list(ex.map(_worker_symbol, CONTRACTS_15))

    # Merge worker results
    all_events: Dict[str, List[Dict[str, Any]]] = {
        f"{sc}|{fm}": [] for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    uc_sums: Dict[str, Dict[str, np.ndarray]] = {
        f"{sc}|{fm}": {tf: np.zeros(N_RAND_SEEDS, dtype=np.float64) for tf in CORE_TFS}
        for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    uc_cnts: Dict[str, Dict[str, int]] = {
        f"{sc}|{fm}": {tf: 0 for tf in CORE_TFS}
        for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    sg_sums: Dict[str, Dict[str, np.ndarray]] = {
        f"{sc}|{fm}": {tf: np.zeros(N_RAND_SEEDS, dtype=np.float64) for tf in CORE_TFS}
        for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    sg_cnts: Dict[str, Dict[str, int]] = {
        f"{sc}|{fm}": {tf: 0 for tf in CORE_TFS}
        for sc in ALL_RDS_SCALES for fm in ALL_RDS_FORMULATIONS
    }
    post_preext: Dict[str, List[Dict[str, Any]]] = {
        SCALE_20_35_DEEP_POCKET: [],
        SCALE_50_60_BIG_MA10_S: [],
    }
    evo2_veto: List[Dict[str, Any]] = []
    evo2_nonveto: List[Dict[str, Any]] = []
    overlap_tot: Dict[str, Dict[str, int]] = {
        f"{sc}|{F2_STRICT_RAILHOLD_TOPARC}": {"total": 0, "hit_evo2": 0, "hit_casc": 0, "hit_any": 0}
        for sc in ALL_RDS_SCALES
    }

    for wr in worker_results:
        for k, rows in wr["events"].items():
            all_events[k].extend(rows)
            for tf in CORE_TFS:
                uc_sums[k][tf] += wr["uncond_sums"][k][tf]
                uc_cnts[k][tf] += wr["uncond_cnts"][k][tf]
                sg_sums[k][tf] += wr["samegate_sums"][k][tf]
                sg_cnts[k][tf] += wr["samegate_cnts"][k][tf]
        for sc in ALL_RDS_SCALES:
            post_preext[sc].extend(wr["post_preext_rows"][sc])
            ok = f"{sc}|{F2_STRICT_RAILHOLD_TOPARC}"
            for fld in ("total", "hit_evo2", "hit_casc", "hit_any"):
                overlap_tot[ok][fld] += wr["overlap_acc"][ok][fld]
        evo2_veto.extend(wr["evo2_veto_rows"])
        evo2_nonveto.extend(wr["evo2_nonveto_rows"])

    by_mode: Dict[str, Any] = {}
    for sc in ALL_RDS_SCALES:
        for fm in ALL_RDS_FORMULATIONS:
            k = f"{sc}|{fm}"
            rows = all_events[k]
            by_tf = {}
            for tf in CORE_TFS:
                t_rows = [r for r in rows if r["tf"] == tf]
                by_tf[tf] = _subset_stats(t_rows, uc_sums[k][tf], uc_cnts[k][tf], sg_sums[k][tf], sg_cnts[k][tf])

            def _rollup(tfs: Tuple[str, ...]) -> Dict[str, Any]:
                sub_rows = [r for r in rows if r["tf"] in tfs]
                us = sum(uc_sums[k][tf] for tf in tfs)
                uc = sum(uc_cnts[k][tf] for tf in tfs)
                ss = sum(sg_sums[k][tf] for tf in tfs)
                sc_c = sum(sg_cnts[k][tf] for tf in tfs)
                return _subset_stats(sub_rows, us, uc, ss, sc_c)

            by_mode[k] = {
                "all_6tf": _rollup(CORE_TFS),
                "swing_60_240": _rollup(SWING_TFS),
                "intraday_15_30": _rollup(INTRADAY_TFS),
                "daily_1d": by_tf["1d"],
                "by_tf": by_tf,
            }

    # Top-arc ablation: isolate F3 \ F2 (events firing without top arc)
    top_arc_ablation: Dict[str, Any] = {}
    for sc in ALL_RDS_SCALES:
        f2_rows = all_events[f"{sc}|{F2_STRICT_RAILHOLD_TOPARC}"]
        f3_rows = all_events[f"{sc}|{F3_NO_TOPARC_CONTROL}"]
        f2_keys = {(r["sym"], r["tf"], r["eval_dir"], r["j_local"]) for r in f2_rows}
        rej_rows = [r for r in f3_rows if (r["sym"], r["tf"], r["eval_dir"], r["j_local"]) not in f2_keys]
        top_arc_ablation[sc] = {
            "f2_n": len(f2_rows),
            "f2_ret20_2t": by_mode[f"{sc}|{F2_STRICT_RAILHOLD_TOPARC}"]["all_6tf"]["ret20_2t"],
            "f3_n": len(f3_rows),
            "f3_ret20_2t": by_mode[f"{sc}|{F3_NO_TOPARC_CONTROL}"]["all_6tf"]["ret20_2t"],
            "rejected_no_arc": _subset_stats(rej_rows),
        }

    overlap_vs_active: Dict[str, Any] = {}
    for k, oa in overlap_tot.items():
        tot = max(1, oa["total"])
        overlap_vs_active[k] = {
            **oa,
            "non_overlap_pct": round(100.0 * (oa["total"] - oa["hit_any"]) / tot, 2),
        }

    result: Dict[str, Any] = {
        "run_id": RUN_ID,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_audit": p0,
        "gate1": g1,
        "gate2": {
            "by_mode": by_mode,
            "top_arc_ablation": top_arc_ablation,
            "overlap_vs_active": overlap_vs_active,
            "post_preext_exhaustion": {
                sc: _subset_stats(post_preext[sc]) for sc in ALL_RDS_SCALES
            },
            "counter_rebound_veto_audit": {
                "vetoed": _subset_stats(evo2_veto),
                "non_vetoed": _subset_stats(evo2_nonveto),
            },
        },
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    md_text = _render_report(result)
    MD_OUT.write_text(md_text, encoding="utf-8")

    # Verify every number in report.md exists in result.json
    ver_ok = verify_report_numbers_in_json(md_text, result)
    result["p0_audit"]["report_num_verify"] = bool(ver_ok)
    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write D-77 samples_manifest.json
    manifest = {
        "schema": "run_samples_manifest/v1",
        "run_id": RUN_ID,
        "formula_entry": "quant_lib/regimes/rail_deep_squat_arc_fsm/rail_deep_squat_arc_v1.py",
        "positives": [r["id"] for r in g1["sample_results"]],
        "hard_negatives": ["9_pretrend_chop_boxes_645bars"],
        "judgments_summary": {
            "zpj_8_samples_f2_hits": g1["zpj_8_samples_f2_hits"],
            "zpj_8_samples_f2_opp_fp": g1["zpj_8_samples_f2_opp_fp"],
            "gate1_pass": g1["gate1_pass"],
        },
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Run {RUN_ID} finished in {result['elapsed_sec']}s | gate1_pass={g1['gate1_pass']} | report_num_verify={ver_ok}")
    for sc_lbl, sc in (("ScaleA_2035", SCALE_20_35_DEEP_POCKET), ("ScaleB_5060", SCALE_50_60_BIG_MA10_S)):
        for fm_lbl, fm in (("F1", F1_CORE_TOPARC_RESUME), ("F2", F2_STRICT_RAILHOLD_TOPARC), ("F3", F3_NO_TOPARC_CONTROL)):
            k = f"{sc}|{fm}"
            s_all = by_mode[k]["all_6tf"]
            s_sw = by_mode[k]["swing_60_240"]
            print(
                f"  {sc_lbl:11s} {fm_lbl:2s} | ALL: N={s_all['n']:4d} ret20={s_all['ret20_2t']:+.4f} (WR={s_all['wr20_2t']:5.2f}%, H1={s_all['half1_ret20_2t']:+.4f}, H2={s_all['half2_ret20_2t']:+.4f}, z_uc={s_all.get('z_vs_uncond',0):+.2f}, z_sg={s_all.get('z_vs_samegate',0):+.2f})"
                f" | SWING: N={s_sw['n']:4d} ret20={s_sw['ret20_2t']:+.4f} (WR={s_sw['wr20_2t']:5.2f}%, H1={s_sw['half1_ret20_2t']:+.4f}, H2={s_sw['half2_ret20_2t']:+.4f})"
            )
    print("  Top-Arc Ablation (F3\\F2 rejected no-arc):")
    for sc in ALL_RDS_SCALES:
        rj = top_arc_ablation[sc]["rejected_no_arc"]
        print(f"    {sc}: N={rj['n']} ret20={rj['ret20_2t']:+.4f} WR={rj['wr20_2t']:.2f}%")
    print("  Overlap vs Active (F2):")
    for k, ov in overlap_vs_active.items():
        print(f"    {k}: tot={ov['total']} non_overlap={ov['non_overlap_pct']:.2f}% (evo2={ov['hit_evo2']} casc={ov['hit_casc']})")
    print("  Post-PreExt Late (bar=3):")
    for sc in ALL_RDS_SCALES:
        lt = result["gate2"]["post_preext_exhaustion"][sc]
        print(f"    {sc}: N={lt['n']} ret10={lt['ret10_2t']:+.4f} ret20={lt['ret20_2t']:+.4f} WR={lt['wr20_2t']:.2f}%")
    vt = result["gate2"]["counter_rebound_veto_audit"]
    print(
        f"  Evo2 Counter-Rebound Veto: vetoed N={vt['vetoed']['n']} ret20={vt['vetoed']['ret20_2t']:+.4f} WR={vt['vetoed']['wr20_2t']:.2f}% "
        f"| non_vetoed N={vt['non_vetoed']['n']} ret20={vt['non_vetoed']['ret20_2t']:+.4f} WR={vt['non_vetoed']['wr20_2t']:.2f}%"
    )


if __name__ == "__main__":
    main()
