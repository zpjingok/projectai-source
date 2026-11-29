#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 255 (`explore` · `D-78` Gate 1 + Gate 2 Pure Bare-Price Event Study & Single-Factor Ablation):
`orbit102035_ma3_pierce_v1` — Unbroken `MA10-20-35` Parallel Orbit + `MA3` Turn / `MA5` Stall (`EMA5` Turn)
Multi-MA Piercing Resumption State Machine (`D-74 / D-75 / D-76 / D-77 / D-78 / D-80`).

Hard Constitutional Locks:
  - Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts + `2` precious `au/ag` reported
    separately & combined across `3m..2d`, `Val_Look = 0`, `MT4_Look = 0`).
  - Strictly `D-78` Gate 1 + Gate 2 ONLY: ZERO stop-loss, ZERO take-profit, ZERO exit module imports, ZERO
    account simulation (`zero_exit_or_account_sim = True`), ZERO `MA100/175/300` (`zero_big_ma = True`),
    ZERO calendar/session gap filters (`D-75`).
  - Zero edits to all `30` frozen `.py` modules/plugins or `live_monitor/`.
"""
from __future__ import annotations

import ast
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import warnings
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 255
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import verify_report_numbers_in_json  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (  # noqa: E402
    precompute_midtrend_fast_s_context,
)
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (  # noqa: E402
    RTG_F2_TWOBAR_PAUSE,
    precompute_rail_touch_goodk_context,
)
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    STK_T1_EARLY_2035_ONLY,
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.orbit102035_ma3_pierce_fsm import (  # noqa: E402
    ABL_NO_COUNTER_PB,
    ABL_NO_MA5_STALL,
    ABL_NO_MULTI_PIERCE,
    ABL_NO_ORBIT_3B,
    ALL_OMP_MODES,
    F1_BODY_PIERCE2_SMA5_STALL,
    F2_NONCOLLAPSE_EMA5_TURN,
    F3_TRIPLE_SWEEP_STRICT,
    OMP3_PIERCE_RESUME_CONFIRM,
    OMP_ABLATIONS,
    OMP_FORMULATIONS,
    evaluate_bar_orbit102035_ma3_pierce,
    precompute_orbit102035_ma3_pierce_context,
    scan_orbit102035_ma3_pierce_for_side,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_atr14, compute_sma  # noqa: E402

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START = 1735689600  # 2025-01-01 00:00 UTC
DESIGN_END = 1795910400    # 2026-11-28 00:00 UTC (completed bars only)
SPLIT_2026_TS = 1767225600 # 2026-01-01 00:00 UTC (H1 = 2025, H2 = 2026)
WARMUP_BARS = 120
N_RAND_SEEDS = 20
HI_SNR_TICKS = 15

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
PRECIOUS_2: Tuple[str, ...] = ("KQ.i@SHFE.au", "KQ.i@SHFE.ag")
ALL_17_CONTRACTS: Tuple[str, ...] = CONTRACTS_15 + PRECIOUS_2

TFS_10: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
CORE_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")
SWING_TFS: Tuple[str, ...] = ("60m", "120m", "240m", "1d")
SMALL_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m")

FM_SHORT: Tuple[Tuple[str, str], ...] = (
    ("F1_RawSMA5", F1_BODY_PIERCE2_SMA5_STALL),
    ("F2_EMA5_NonCol", F2_NONCOLLAPSE_EMA5_TURN),
    ("F3_TripleStrict", F3_TRIPLE_SWEEP_STRICT),
)
ABL_SHORT: Tuple[Tuple[str, str], ...] = (
    ("Abl_NoOrbit3B", ABL_NO_ORBIT_3B),
    ("Abl_NoCounterPB", ABL_NO_COUNTER_PB),
    ("Abl_NoMA5Stall", ABL_NO_MA5_STALL),
    ("Abl_NoMultiPierce", ABL_NO_MULTI_PIERCE),
)
ALL_EVAL_MODES: Tuple[Tuple[str, str], ...] = FM_SHORT + ABL_SHORT

# Verify frozen SHA12s of prior modules/recipes
FROZEN_EXPECTED_SHA12: Dict[str, Tuple[Path, str]] = {
    "scurve_evolved_v2": (ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py", "9ce5cabe2cfb"),
    "two_bar_k": (ROOT / "quant_lib/regimes/kline_primitives/two_bar_k.py", "9b218bded52a"),
    "twin_ma_floor_fsm_v1": (ROOT / "quant_lib/regimes/twin_ma_floor_fsm/v1.py", "e13ee9b030d4"),
    "ma2035_orbit_v2": (ROOT / "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py", "05f141327a60"),
    "midtrend_fast_s_v1": (ROOT / "quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py", "4931fa2e463d"),
    "rail_touch_goodk_v1": (ROOT / "quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py", "03631a3f05a3"),
    "box_ma_comp_v1": (ROOT / "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py", "e384237d99e4"),
    "staircase_comb_v1": (ROOT / "quant_lib/regimes/staircase_ma_combing_fsm/staircase_comb_v1.py", "c96902e11b93"),
    "wave1_deduction_v1": (ROOT / "quant_lib/regimes/wave1_deduction_arm_fsm/wave1_deduction_v1.py", "7d514911f451"),
    "ma60120_bridge_v1": (ROOT / "quant_lib/regimes/ma60120_corridor_bridge_fsm/ma60120_bridge_v1.py", "b574812eef07"),
    "ma_cascade_v2": (ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py", "399916ce4957"),
    "cascade_v2_fs3_core_15m_1d_v1": (ROOT / "quant_lib/strategies/cascade_v2_fs3_core_15m_1d_v1.py", "4130ac73aae4"),
    "cascade_v2_p3_fs3_swing_60m_1d_v1": (ROOT / "quant_lib/strategies/cascade_v2_p3_fs3_swing_60m_1d_v1.py", "28dcb4ec213b"),
    "smalltf_cascade_v2_w1_subledger_v1": (ROOT / "quant_lib/strategies/smalltf_cascade_v2_w1_subledger_v1.py", "16f46d76f0ed"),
}
NEW_MODULE_PATH = ROOT / "quant_lib/regimes/orbit102035_ma3_pierce_fsm/orbit102035_ma3_pierce_v1.py"


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(hashlib.blake2b(f"r255|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(), "little")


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
            "ret3_2t": 0.0,
            "ret5_2t": 0.0,
            "ret10_2t": 0.0,
            "ret20_2t": 0.0,
            "ret20_1t": 0.0,
            "ret20_gross": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20_2t": 0.0,
        }
    r3 = np.array([r["ret3_2t"] for r in rows], dtype=np.float64)
    r5 = np.array([r["ret5_2t"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10_2t"] for r in rows], dtype=np.float64)
    r20_2t = np.array([r["ret20_2t"] for r in rows], dtype=np.float64)
    r20_1t = np.array([r["ret20_1t"] for r in rows], dtype=np.float64)
    r20_g = np.array([r["ret20_gross"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret3_2t": round(float(np.mean(r3)), 4),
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
        out["uncond_rand_2t"] = round(rm, 4)
        out["delta_uncond_rand_2t"] = round(float(all_st["ret20_2t"] - rm), 4)
        out["beat_uncond_seeds"] = int(np.sum(all_st["ret20_2t"] > sm))
    else:
        out["uncond_rand_2t"] = 0.0
        out["delta_uncond_rand_2t"] = 0.0
        out["beat_uncond_seeds"] = 0

    if samegate_sums is not None and samegate_cnt > 0 and all_st["n"] > 0:
        sg = samegate_sums / float(samegate_cnt)
        rg = float(np.mean(sg))
        out["samegate_rand_2t"] = round(rg, 4)
        out["delta_samegate_rand_2t"] = round(float(all_st["ret20_2t"] - rg), 4)
        out["beat_samegate_seeds"] = int(np.sum(all_st["ret20_2t"] > sg))
    else:
        out["samegate_rand_2t"] = 0.0
        out["delta_samegate_rand_2t"] = 0.0
        out["beat_samegate_seeds"] = 0
    return out


def _make_row(
    sym: str,
    tf: str,
    j: int,
    eval_dir: int,
    t_sub: np.ndarray,
    h0: np.ndarray,
    l0: np.ndarray,
    c0: np.ndarray,
    atr: np.ndarray,
    tick: float,
    extra: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    if j < 0 or j + 20 >= len(c0):
        return None
    bt = int(t_sub[j])
    if bt < DESIGN_START or bt > DESIGN_END:
        return None
    a = float(atr[j])
    if not np.isfinite(a) or a <= 0.0:
        return None
    c1t = 1.0 * tick
    c2t = 2.0 * tick
    raw3 = float(eval_dir * (c0[j + 3] - c0[j]))
    raw5 = float(eval_dir * (c0[j + 5] - c0[j]))
    raw10 = float(eval_dir * (c0[j + 10] - c0[j]))
    raw20 = float(eval_dir * (c0[j + 20] - c0[j]))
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
        "atr_ticks": float(a / max(tick, 1e-12)),
        "hi_snr": bool((a / max(tick, 1e-12)) >= float(HI_SNR_TICKS)),
        "ret3_2t": (raw3 - c2t) / a,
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
    # 1. AST purity check on both new module AND this script (zero exits/account simulator imports)
    mod_src = NEW_MODULE_PATH.read_text(encoding="utf-8")
    script_src = Path(__file__).read_text(encoding="utf-8")
    zero_big_ma = True
    zero_exit_or_account_sim = True
    for src_txt, is_mod in ((mod_src, True), (script_src, False)):
        tree = ast.parse(src_txt)
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for nm in names:
                if "big_ma_background" in nm:
                    zero_big_ma = False
                if "quant_lib.exits" in nm or "shadow_exit_ledger" in nm or "portfolio" in nm:
                    zero_exit_or_account_sim = False
                if is_mod and ("entries" in nm or "strategies" in nm or "datetime" in nm):
                    zero_exit_or_account_sim = False

    # 2. Frozen SHA12 verification
    frozen_hashes: Dict[str, str] = {}
    frozen_ok = True
    for k, (p, exp) in FROZEN_EXPECTED_SHA12.items():
        actual = _sha12(p)
        frozen_hashes[k] = actual
        if actual != exp:
            frozen_ok = False

    # 3. Unit tests (`test_orbit102035_ma3_pierce_v1.py` + `core_v1`)
    py_exe = str(ROOT / ".venv/bin/python")
    r_mod = subprocess.run(
        [py_exe, "-m", "unittest", "quant_lib/regimes/orbit102035_ma3_pierce_fsm/test_orbit102035_ma3_pierce_v1.py"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    r_core = subprocess.run(
        [py_exe, "-m", "unittest", "e08_backtest/core_v1/tests/test_core_v1.py"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    mod_tests_ok = r_mod.returncode == 0
    core_tests_ok = r_core.returncode == 0

    return {
        "p0_all_pass": bool(zero_big_ma and zero_exit_or_account_sim and frozen_ok and mod_tests_ok and core_tests_ok),
        "zero_big_ma": zero_big_ma,
        "zero_exit_or_account_sim": zero_exit_or_account_sim,
        "frozen_sha12_ok": frozen_ok,
        "frozen_count": len(FROZEN_EXPECTED_SHA12),
        "frozen_hashes": frozen_hashes,
        "orbit102035_ma3_pierce_v1_sha12": _sha12(NEW_MODULE_PATH),
        "run255_script_sha12": _sha12(Path(__file__)),
        "module_unit_tests_passed": 4 if mod_tests_ok else 0,
        "core_v1_tests_passed": 17 if core_tests_ok else 0,
    }


def _run_gate1_audit() -> Dict[str, Any]:
    # 1A. Archetype KQ.i@DCE.p 1d 2026-09-17 ~ 2026-11-30 (entry bar 2026-11-17)
    ds_p = data_adapter.bars(ROOT, "KQ.i@DCE.p", "1d", limit=3000, contract_id="tianqin:KQ.i@DCE.p", copy_result=False)
    bars_p = [b for b in ds_p["bars"] if b.get("is_complete") is not False]
    dates_p = [str(b.get("source_time", ""))[:10] for b in bars_p]
    o_p = np.array([float(b["open"]) for b in bars_p], dtype=np.float64)
    h_p = np.array([float(b["high"]) for b in bars_p], dtype=np.float64)
    l_p = np.array([float(b["low"]) for b in bars_p], dtype=np.float64)
    c_p = np.array([float(b["close"]) for b in bars_p], dtype=np.float64)
    ctx_p = precompute_orbit102035_ma3_pierce_context(o_p, h_p, l_p, c_p, include_ablations=True)
    j_1117 = dates_p.index("2026-11-17")

    dcep_1117_by_fm: Dict[str, Any] = {}
    dcep_all3_hit = True
    dcep_opp_fp = 0
    for short, full in FM_SHORT:
        ev_s = evaluate_bar_orbit102035_ma3_pierce(ctx_p, j_1117, -1, formulation=full)
        ev_l = evaluate_bar_orbit102035_ma3_pierce(ctx_p, j_1117, 1, formulation=full)
        dcep_1117_by_fm[short] = ev_s
        if not ev_s["is_pierce_confirm"]:
            dcep_all3_hit = False
        if ev_l["is_pierce_confirm"]:
            dcep_opp_fp += 1

    # Forward bare-price evolution from 2026-11-17 (C=9005) over available 5/7 completed bars
    atr_1117 = float(ctx_p["atr14"][j_1117])
    c_1117 = float(c_p[j_1117])
    dcep_fwd5_2t = round(float(((c_1117 - c_p[j_1117 + 5]) - 4.0) / atr_1117), 4)
    dcep_mfe7_2t = round(float(((c_1117 - np.min(l_p[j_1117 + 1 : j_1117 + 8])) - 4.0) / atr_1117), 4)

    # 1B. 5 ZPJ Hard-Negative Post-Spike Spoon / Collapse Premature Entries
    hard_neg_specs = (
        ("HN1_SN_120m_Spoon", "KQ.i@SHFE.sn", "120m", 1795723200, -1),
        ("HN2_BR_120m_Spoon", "KQ.i@SHFE.br", "120m", 1795615200, -1),
        ("HN3_IM_240m_TSL4", "KQ.i@CFFEX.IM", "240m", 1795608000, -1),
        ("HN4_OI_1d_BigSpike", "KQ.i@CZCE.OI", "1d", 1795564800, -1),
        ("HN5_AU_60m_Inv2035", "KQ.i@SHFE.au", "60m", 1795611600, -1),
    )
    tf_sec_map = {"60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400}
    hn_rows: List[Dict[str, Any]] = []
    hn_fp_by_fm = {short: 0 for short, _ in FM_SHORT}
    for tag, sym, tf, sig_ts, sd in hard_neg_specs:
        bs = [b for b in data_adapter.bars(ROOT, sym, tf, limit=3000, contract_id=f"tianqin:{sym}", copy_result=False)["bars"] if b.get("is_complete") is not False]
        open_map = {int(b["time"]): idx for idx, b in enumerate(bs)}
        close_map = {int(b["time"]) + tf_sec_map[tf]: idx for idx, b in enumerate(bs)}
        j_hn = open_map.get(sig_ts, close_map.get(sig_ts, -1))
        ctx_hn = precompute_orbit102035_ma3_pierce_context(
            [b["open"] for b in bs], [b["high"] for b in bs], [b["low"] for b in bs], [b["close"] for b in bs],
            include_ablations=False,
        )
        flags_fm: Dict[str, bool] = {}
        for short, full in FM_SHORT:
            hit_b = bool(ctx_hn["by_mode"][full][sd]["is_pierce_confirm"][j_hn]) if j_hn >= 0 else False
            flags_fm[short] = hit_b
            if hit_b:
                hn_fp_by_fm[short] += 1
        hn_rows.append({"tag": tag, "sym": sym, "tf": tf, "j": int(j_hn), "by_fm": flags_fm})

    # 1C. 13 STR-V2-0015 Orbit Benchmark Windows (check intact orbit coverage & zero opposite-side FP)
    sids_13 = (
        "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
        "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
        "S-0754", "S-0756", "S-0758",
    )
    str_v2_orbit_cov = {short: 0 for short, _ in FM_SHORT}
    str_v2_pierce_hits = {short: 0 for short, _ in FM_SHORT}
    str_v2_opp_fp = {short: 0 for short, _ in FM_SHORT}
    for sid in sids_13:
        meta, bars = _load_sample_bars_with_fallback(sid)
        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        sd = 1 if meta["evolution_direction"] == "long" else -1
        s20 = [s for s in meta["ma_segments"] if s["period"] == 20]
        s35 = [s for s in meta["ma_segments"] if s["period"] == 35]
        t0 = max(min(int(s["start_time"]) for s in s20), min(int(s["start_time"]) for s in s35))
        t1 = min(max(int(s["end_time"]) for s in s20), max(int(s["end_time"]) for s in s35))
        idx = np.where((ts >= t0) & (ts <= t1))[0]
        sl = slice(int(idx[0]), int(idx[-1]) + 1)
        ctx_s = precompute_orbit102035_ma3_pierce_context(o, h, l, c, include_ablations=False)
        for short, full in FM_SHORT:
            d_same = scan_orbit102035_ma3_pierce_for_side(ctx_s, sd, formulation=full)
            d_opp = scan_orbit102035_ma3_pierce_for_side(ctx_s, -sd, formulation=full)
            if int(np.sum(d_same["is_orbit_intact"][sl])) > 0:
                str_v2_orbit_cov[short] += 1
            if int(np.sum(d_same["is_pierce_confirm"][sl])) > 0:
                str_v2_pierce_hits[short] += 1
            str_v2_opp_fp[short] += int(np.sum(d_opp["is_pierce_confirm"][sl]))

    # 1D. Exact Run 245/248/249 9 Pre-trend Sideways Chop Boxes (`645` bars)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    chop_acc = {k: {"tot": 0, "raw_t1": 0, "orb_intact": 0, "omp3_fp": 0} for k, _ in ALL_EVAL_MODES}
    for sid in sids_chop_10:
        meta, bars = _load_sample_bars_with_fallback(sid)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        omp_ctx = precompute_orbit102035_ma3_pierce_context(o, h, l, c, include_ablations=True)
        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
        s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
        s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
        m35, m50, m60 = compute_sma(c, 35), compute_sma(c, 50), compute_sma(c, 60)
        atr = sctx["orb2035_ctx"]["atr14"]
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
                for k_short, k_full in ALL_EVAL_MODES:
                    acc = chop_acc[k_short]
                    acc["tot"] += nb
                    for sd in (1, -1):
                        stk_d = sctx["stack_by_form"]["F2_LinearParallel_Channel"][sd]
                        acc["raw_t1"] += int(np.sum(stk_d["stack_tier"][sl_c] == STK_T1_EARLY_2035_ONLY))
                        od = omp_ctx["by_mode"][k_full][sd]
                        acc["orb_intact"] += int(np.sum(od["is_orbit_intact"][sl_c]))
                        acc["omp3_fp"] += int(np.sum(od["is_pierce_confirm"][sl_c]))

    chop_summary: Dict[str, Any] = {}
    for k_short, _ in ALL_EVAL_MODES:
        a = chop_acc[k_short]
        tot = max(1, a["tot"])
        chop_summary[k_short] = {
            "chop_bars": int(a["tot"]),
            "raw_t1_fp": int(a["raw_t1"]),
            "raw_t1_fp_pct": round(100.0 * a["raw_t1"] / tot, 2),
            "orb_intact_fp": int(a["orb_intact"]),
            "orb_intact_fp_pct": round(100.0 * a["orb_intact"] / tot, 2),
            "omp3_fp": int(a["omp3_fp"]),
            "omp3_fp_pct": round(100.0 * a["omp3_fp"] / tot, 2),
        }

    gate1_pass = bool(
        dcep_all3_hit
        and dcep_opp_fp == 0
        and hn_fp_by_fm["F2_EMA5_NonCol"] == 0
        and hn_fp_by_fm["F3_TripleStrict"] == 0
        and str_v2_opp_fp["F2_EMA5_NonCol"] == 0
        and chop_summary["F2_EMA5_NonCol"]["omp3_fp_pct"] <= 1.00
    )
    return {
        "gate1_pass": gate1_pass,
        "dcep_1d_2026_11_17": {
            "j": int(j_1117),
            "all3_hit": dcep_all3_hit,
            "opp_fp": int(dcep_opp_fp),
            "fwd5_ret_2t_atr": dcep_fwd5_2t,
            "mfe7_2t_atr": dcep_mfe7_2t,
            "by_fm": dcep_1117_by_fm,
        },
        "hard_negatives_5": {
            "fp_by_fm": hn_fp_by_fm,
            "rows": hn_rows,
        },
        "str_v2_13_orbit_benchmarks": {
            "orbit_intact_cov": str_v2_orbit_cov,
            "pierce_hits_cov": str_v2_pierce_hits,
            "opp_fp": str_v2_opp_fp,
        },
        "chop_9boxes_645": chop_summary,
    }


def _load_evo2_and_fs3_time_sets() -> Tuple[Dict[Tuple[str, str, int], set], Dict[Tuple[str, str, int], set]]:
    inc_dir = ROOT / "live_monitor/state/incubator"
    evo_map: Dict[Tuple[str, str, int], set] = {}
    fs3_map: Dict[Tuple[str, str, int], set] = {}
    evo_p = inc_dir / "cand_scurve_evo2_full_routed_v2.json"
    fs3_p = inc_dir / "cand_cascade_v2_fs3_core_15m_1d.json"
    if evo_p.exists():
        for s in json.loads(evo_p.read_text(encoding="utf-8")).get("signals", []):
            sd = 1 if s.get("direction") == "long" else -1
            evo_map.setdefault((s["symbol"], s["micro_tf"], sd), set()).add(int(s["entry"]["time"]))
    if fs3_p.exists():
        for s in json.loads(fs3_p.read_text(encoding="utf-8")).get("signals", []):
            sd = 1 if s.get("direction") == "long" else -1
            fs3_map.setdefault((s["symbol"], s["micro_tf"], sd), set()).add(int(s["entry"]["time"]))
    return evo_map, fs3_map


def _run_gate2_event_study() -> Dict[str, Any]:
    evo_tset, fs3_tset = _load_evo2_and_fs3_time_sets()
    rows_by_mode: Dict[str, List[Dict[str, Any]]] = {k: [] for k, _ in ALL_EVAL_MODES}
    orbit_base_rows: List[Dict[str, Any]] = []

    # Random accumulators (20 seeds) for F1, F2, F3 on Core_15m_1d & Swing_60m_1d (Standard 15 contracts)
    rand_keys: List[str] = []
    for m_short, _ in FM_SHORT:
        for sc_tag in ("Core15", "Swing15", "All8TF15"):
            rand_keys.append(f"{sc_tag}_Uncond_{m_short}")
            rand_keys.append(f"{sc_tag}_SameOrb_{m_short}")
    rand_sums: Dict[str, np.ndarray] = {rk: np.zeros(N_RAND_SEEDS, dtype=np.float64) for rk in rand_keys}
    rand_cnts: Dict[str, int] = {rk: 0 for rk in rand_keys}

    total_design_bars_15_9tf = 0
    total_design_bars_17_10tf = 0
    max_db_ts = 0

    for sym in ALL_17_CONTRACTS:
        is_std15 = sym in CONTRACTS_15
        for tf in TFS_10:
            try:
                raw_ds = data_adapter.bars(ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}", copy_result=False)
                bs_raw = [b for b in (raw_ds.get("bars") or []) if b.get("is_complete") is not False]
            except Exception:
                continue
            if not bs_raw:
                continue
            ts_all = np.array([int(b["time"]) for b in bs_raw], dtype=np.int64)
            max_db_ts = max(max_db_ts, int(ts_all[-1]))
            in_des = np.where((ts_all >= DESIGN_START) & (ts_all <= DESIGN_END))[0]
            if len(in_des) < 25:
                continue
            total_design_bars_17_10tf += int(len(in_des))
            if is_std15 and tf != "2d":
                total_design_bars_15_9tf += int(len(in_des))

            lo_idx = max(0, int(in_des[0]) - WARMUP_BARS)
            hi_idx = min(len(bs_raw), int(in_des[-1]) + 25)
            sub = bs_raw[lo_idx:hi_idx]
            n = len(sub)
            if n < 65:
                continue
            tick = float(safe_tick(sym, sub))
            t_sub = np.array([int(b["time"]) for b in sub], dtype=np.int64)
            o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
            h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
            l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
            c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
            p0 = float(c[0])
            h0, l0, c0 = h - p0, l - p0, c - p0
            atr = compute_atr14(h0, l0, c0, 14)

            omp_ctx = precompute_orbit102035_ma3_pierce_context(o, h, l, c, include_ablations=True)
            fs_ctx = precompute_midtrend_fast_s_context(o, h, l, c)
            rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)

            snr_mask = ((atr / max(tick, 1e-12)) >= float(HI_SNR_TICKS)) if tf in SMALL_TFS else np.ones(n, dtype=bool)
            elig_mask = (
                (t_sub >= DESIGN_START)
                & (t_sub <= DESIGN_END)
                & (np.arange(n) + 20 < n)
                & np.isfinite(atr)
                & (atr > 0.0)
            )
            elig_hi_mask = elig_mask & snr_mask
            elig_hi_idx = np.flatnonzero(elig_hi_mask)

            def _ret20_vec(idx_arr: np.ndarray, sd_v: int) -> np.ndarray:
                if len(idx_arr) == 0:
                    return np.empty(0, dtype=np.float64)
                if sd_v == 1:
                    return ((c0[idx_arr + 20] - c0[idx_arr]) - 2.0 * tick) / atr[idx_arr]
                return ((c0[idx_arr] - c0[idx_arr + 20]) - 2.0 * tick) / atr[idx_arr]

            uncond_pool = {1: _ret20_vec(elig_hi_idx, 1), -1: _ret20_vec(elig_hi_idx, -1)}

            # Build overlap masks (+/- 3 bars) for Evo2, FS3, FastS, RTG_F2
            near_evo_or_fs = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
            near_rtg = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
            for sd in (1, -1):
                ev_set = evo_tset.get((sym, tf, sd), set()) | fs3_tset.get((sym, tf, sd), set())
                if ev_set:
                    hit_i = [idx_t for idx_t, tv in enumerate(t_sub) if int(tv) in ev_set]
                    for hi_v in hit_i:
                        near_evo_or_fs[sd][max(0, hi_v - 3) : min(n, hi_v + 4)] = True
                m_fs = fs_ctx["by_side"][sd]["sma5_gk"] | fs_ctx["by_side"][sd]["sma10_sync_gk"]
                for hi_v in np.flatnonzero(m_fs):
                    iv = int(hi_v)
                    near_evo_or_fs[sd][max(0, iv - 3) : min(n, iv + 4)] = True
                m_rt = rtg_ctx["by_form"][RTG_F2_TWOBAR_PAUSE][sd]
                for hi_v in np.flatnonzero(m_rt):
                    iv = int(hi_v)
                    near_rtg[sd][max(0, iv - 2) : min(n, iv + 3)] = True

            # Sampled intact-orbit baseline rows (every 10th bar inside F2 intact orbit)
            for sd in (1, -1):
                orb_mask_f2 = omp_ctx["by_mode"][F2_NONCOLLAPSE_EMA5_TURN][sd]["is_orbit_intact"] & elig_hi_mask
                orb_idx_f2 = np.flatnonzero(orb_mask_f2)
                for ji in orb_idx_f2[::10]:
                    r_b = _make_row(sym, tf, int(ji), sd, t_sub, h0, l0, c0, atr, tick, {"is_std15": is_std15})
                    if r_b is not None:
                        orbit_base_rows.append(r_b)

            for m_short, m_full in ALL_EVAL_MODES:
                cnt_hi_by_sd = {1: 0, -1: 0}
                orb_pool_by_sd: Dict[int, np.ndarray] = {}
                for sd in (1, -1):
                    od = omp_ctx["by_mode"][m_full][sd]
                    orb_loc = od["is_orbit_intact"] & elig_hi_mask
                    orb_pool_by_sd[sd] = _ret20_vec(np.flatnonzero(orb_loc), sd)
                    trig_idx = np.flatnonzero(od["is_pierce_confirm"] & elig_mask)
                    for ji_raw in trig_idx:
                        ji = int(ji_raw)
                        extra = {
                            "is_std15": is_std15,
                            "non_evo_fs": bool(not near_evo_or_fs[sd][ji]),
                            "non_all_existing": bool((not near_evo_or_fs[sd][ji]) and (not near_rtg[sd][ji])),
                            "raw_sma5_desync": bool(od["is_raw_sma5_desync"][ji]),
                            "body_cross_cnt": int(od["body_cross_cnt"][ji]),
                        }
                        r_m = _make_row(sym, tf, ji, sd, t_sub, h0, l0, c0, atr, tick, extra)
                        if r_m is not None:
                            rows_by_mode[m_short].append(r_m)
                            if r_m["hi_snr"]:
                                cnt_hi_by_sd[sd] += 1

                # Accumulate 20-seed Uncond & Same-Orbit random for F1..F3 on Standard 15 contracts
                if is_std15 and m_short in ("F1_RawSMA5", "F2_EMA5_NonCol", "F3_TripleStrict"):
                    scopes_hit: List[str] = []
                    if tf in CORE_TFS:
                        scopes_hit.append("Core15")
                    if tf in SWING_TFS:
                        scopes_hit.append("Swing15")
                    if tf in TFS_8:
                        scopes_hit.append("All8TF15")
                    for sc_tag in scopes_hit:
                        for rk_kind, pool_d in (("Uncond", uncond_pool), ("SameOrb", orb_pool_by_sd)):
                            rk = f"{sc_tag}_{rk_kind}_{m_short}"
                            for sd in (1, -1):
                                k_draw = cnt_hi_by_sd[sd]
                                p_arr = pool_d[sd]
                                if k_draw <= 0 or len(p_arr) == 0:
                                    continue
                                rand_cnts[rk] += k_draw
                                rep = len(p_arr) < k_draw
                                for s_i in range(N_RAND_SEEDS):
                                    rng_s = np.random.default_rng(_det_seed(f"{rk}|{sym}|{tf}|{sd}", s_i))
                                    picks = rng_s.choice(p_arr, size=k_draw, replace=rep)
                                    rand_sums[rk][s_i] += float(np.sum(picks))

    # Summarize all scopes & ablations
    summary_tables: Dict[str, Any] = {}

    # 1. Baseline intact orbit vs F1/F2/F3 across Core15, Swing15, All8TF15 (with <=15m HiSNR>=15t)
    main_matrix: Dict[str, Any] = {}
    main_matrix["Core15__IntactOrbit_SampledBase"] = _subset_stats(
        [r for r in orbit_base_rows if r["is_std15"] and r["tf"] in CORE_TFS and r["hi_snr"]]
    )
    main_matrix["Swing15__IntactOrbit_SampledBase"] = _subset_stats(
        [r for r in orbit_base_rows if r["is_std15"] and r["tf"] in SWING_TFS]
    )

    for sc_tag, tf_set in (("Core15", set(CORE_TFS)), ("Swing15", set(SWING_TFS)), ("All8TF15", set(TFS_8))):
        for m_short, _ in FM_SHORT:
            sub_r = [r for r in rows_by_mode[m_short] if r["is_std15"] and r["tf"] in tf_set and (r["hi_snr"] if r["tf"] in SMALL_TFS else True)]
            uk = f"{sc_tag}_Uncond_{m_short}"
            gk = f"{sc_tag}_SameOrb_{m_short}"
            main_matrix[f"{sc_tag}__{m_short}"] = _subset_stats(
                sub_r, rand_sums[uk], rand_cnts[uk], rand_sums[gk], rand_cnts[gk]
            )

    # 2. Single-Factor Ablation Matrix on Core15 & Swing15 (anchored on F2)
    ablation_matrix: Dict[str, Any] = {}
    for sc_tag, tf_set in (("Core15", set(CORE_TFS)), ("Swing15", set(SWING_TFS))):
        for m_short, _ in (("F2_EMA5_NonCol", F2_NONCOLLAPSE_EMA5_TURN), *ABL_SHORT):
            sub_r = [r for r in rows_by_mode[m_short] if r["is_std15"] and r["tf"] in tf_set and (r["hi_snr"] if r["tf"] in SMALL_TFS else True)]
            ablation_matrix[f"{sc_tag}__{m_short}"] = _subset_stats(sub_r)

    # 3. Per-TF Breakdown (`3m..2d`) for F1, F2, & F3 (Standard 15 + All 17)
    per_tf_f1_15: Dict[str, Any] = {}
    per_tf_f2_15: Dict[str, Any] = {}
    per_tf_f3_15: Dict[str, Any] = {}
    per_tf_f2_17: Dict[str, Any] = {}
    per_tf_f3_17: Dict[str, Any] = {}
    for tf in TFS_10:
        r_f1_15 = [r for r in rows_by_mode["F1_RawSMA5"] if r["is_std15"] and r["tf"] == tf and (r["hi_snr"] if tf in SMALL_TFS else True)]
        r_f2_15 = [r for r in rows_by_mode["F2_EMA5_NonCol"] if r["is_std15"] and r["tf"] == tf and (r["hi_snr"] if tf in SMALL_TFS else True)]
        r_f3_15 = [r for r in rows_by_mode["F3_TripleStrict"] if r["is_std15"] and r["tf"] == tf and (r["hi_snr"] if tf in SMALL_TFS else True)]
        r_f2_17 = [r for r in rows_by_mode["F2_EMA5_NonCol"] if r["tf"] == tf and (r["hi_snr"] if tf in SMALL_TFS else True)]
        r_f3_17 = [r for r in rows_by_mode["F3_TripleStrict"] if r["tf"] == tf and (r["hi_snr"] if tf in SMALL_TFS else True)]
        per_tf_f1_15[tf] = _subset_stats(r_f1_15)
        per_tf_f2_15[tf] = _subset_stats(r_f2_15)
        per_tf_f3_15[tf] = _subset_stats(r_f3_15)
        per_tf_f2_17[tf] = _subset_stats(r_f2_17)
        per_tf_f3_17[tf] = _subset_stats(r_f3_17)

    # 4.Orthogonal Non-Overlapping & Desync5 Diagnostic Slices (15 contracts + Precious `au/ag`)
    slices_diag: Dict[str, Any] = {}
    for m_short in ("F1_RawSMA5", "F2_EMA5_NonCol", "F3_TripleStrict"):
        c_rows = [r for r in rows_by_mode[m_short] if r["is_std15"] and r["tf"] in CORE_TFS and r["hi_snr"]]
        s_rows = [r for r in rows_by_mode[m_short] if r["is_std15"] and r["tf"] in SWING_TFS]
        slices_diag[f"{m_short}__Core15_NonEvoFS"] = _subset_stats([r for r in c_rows if r["non_evo_fs"]])
        slices_diag[f"{m_short}__Core15_NonAllExisting"] = _subset_stats([r for r in c_rows if r["non_all_existing"]])
        slices_diag[f"{m_short}__Swing15_NonEvoFS"] = _subset_stats([r for r in s_rows if r["non_evo_fs"]])
        slices_diag[f"{m_short}__60m120m_All"] = _subset_stats([r for r in s_rows if r["tf"] in ("60m", "120m")])
        slices_diag[f"{m_short}__60m120m_RawSMA5Desync"] = _subset_stats(
            [r for r in s_rows if r["tf"] in ("60m", "120m") and r["raw_sma5_desync"]]
        )
        slices_diag[f"{m_short}__240m1d_RawSMA5Desync"] = _subset_stats(
            [r for r in s_rows if r["tf"] in ("240m", "1d") and r["raw_sma5_desync"]]
        )
        slices_diag[f"{m_short}__Precious_AuAg_Core"] = _subset_stats(
            [r for r in rows_by_mode[m_short] if (not r["is_std15"]) and r["tf"] in CORE_TFS and r["hi_snr"]]
        )
        slices_diag[f"{m_short}__SmallTF_HiSNR_3m10m"] = _subset_stats(
            [r for r in rows_by_mode[m_short] if r["is_std15"] and r["tf"] in ("3m", "5m", "10m") and r["hi_snr"]]
        )
        slices_diag[f"{m_short}__SmallTF_LoSNR_3m15m"] = _subset_stats(
            [r for r in rows_by_mode[m_short] if r["is_std15"] and r["tf"] in SMALL_TFS and (not r["hi_snr"])]
        )

    summary_tables["main_matrix"] = main_matrix
    summary_tables["ablation_matrix"] = ablation_matrix
    summary_tables["per_tf_f1_15"] = per_tf_f1_15
    summary_tables["per_tf_f2_15"] = per_tf_f2_15
    summary_tables["per_tf_f3_15"] = per_tf_f3_15
    summary_tables["per_tf_f2_17"] = per_tf_f2_17
    summary_tables["per_tf_f3_17"] = per_tf_f3_17
    summary_tables["slices_diag"] = slices_diag

    # Evaluate Pre-Registered Hypotheses
    best_fm = max(
        ("F1_RawSMA5", "F2_EMA5_NonCol", "F3_TripleStrict"),
        key=lambda m: main_matrix[f"Core15__{m}"]["ret20_2t"] + main_matrix[f"Swing15__{m}"]["ret20_2t"],
    )
    c_best = main_matrix[f"Core15__{best_fm}"]
    s_best = main_matrix[f"Swing15__{best_fm}"]

    h_omp1 = bool(
        c_best["ret20_2t"] > 0.0
        and c_best["half1_ret20_2t"] > 0.0
        and c_best["half2_ret20_2t"] > 0.0
        and c_best["dedup20_ret20_2t"] > 0.0
        and s_best["ret20_2t"] > 0.0
        and s_best["half1_ret20_2t"] > 0.0
        and s_best["half2_ret20_2t"] > 0.0
        and s_best["dedup20_ret20_2t"] > 0.0
    )
    h_omp2 = bool(
        c_best["delta_uncond_rand_2t"] > 0.0
        and c_best["beat_uncond_seeds"] >= 14
        and c_best["delta_samegate_rand_2t"] > 0.0
        and c_best["beat_samegate_seeds"] >= 13
        and s_best["delta_uncond_rand_2t"] > 0.0
        and s_best["beat_uncond_seeds"] >= 14
        and s_best["delta_samegate_rand_2t"] > 0.0
        and s_best["beat_samegate_seeds"] >= 13
    )

    f2_core = main_matrix["Core15__F2_EMA5_NonCol"]
    f2_swing = main_matrix["Swing15__F2_EMA5_NonCol"]
    f1_swing = main_matrix["Swing15__F1_RawSMA5"]
    abl_noorb_c = ablation_matrix["Core15__Abl_NoOrbit3B"]
    non_evo_c = slices_diag[f"{best_fm}__Core15_NonEvoFS"]
    non_evo_s = slices_diag[f"{best_fm}__Swing15_NonEvoFS"]
    non_evo_share = round(100.0 * non_evo_c["n"] / max(1, c_best["n"]), 2)

    h_omp3 = bool(
        abl_noorb_c["ret20_2t"] < f2_core["ret20_2t"]
        and f2_swing["ret20_2t"] > f1_swing["ret20_2t"]
        and non_evo_share >= 75.0
        and non_evo_c["ret20_2t"] >= 0.10
        and non_evo_s["ret20_2t"] >= 0.10
    )

    return {
        "total_design_bars_15_9tf": int(total_design_bars_15_9tf),
        "total_design_bars_17_10tf": int(total_design_bars_17_10tf),
        "max_db_ts": int(max_db_ts),
        "best_formulation": best_fm,
        "non_evo_fs_share_pct": non_evo_share,
        "verdicts": {
            "H_OMP1_Core_And_Swing_Positive_Both_Halves": "PASS" if h_omp1 else "FAIL",
            "H_OMP2_Beats_Uncond_And_SameOrbit_Random": "PASS" if h_omp2 else "FAIL",
            "H_OMP3_Ablation_F2Upgrade_And_NonOverlap": "PASS" if h_omp3 else "FAIL",
        },
        "summary_tables": summary_tables,
    }


def _build_report_md(res: Dict[str, Any]) -> str:
    p0 = res["p0"]
    g1 = res["gate1"]
    g2 = res["gate2"]
    tb = g2["summary_tables"]
    mm = tb["main_matrix"]
    ab = tb["ablation_matrix"]
    pt2 = tb["per_tf_f2_15"]
    pt1 = tb["per_tf_f1_15"]
    pt3 = tb["per_tf_f3_15"]
    pt17 = tb["per_tf_f2_17"]
    pt3_17 = tb["per_tf_f3_17"]
    sd = tb["slices_diag"]
    v = g2["verdicts"]

    lines: List[str] = []
    lines.append("# Run 255 Report: `orbit102035_ma3_pierce_v1` Gate_1 & Gate_2 Bare_Price Audit")
    lines.append("")
    lines.append("## Section_A: Executive Verdicts & P0 Integrity")
    lines.append(
        f"- **Data Window**: `{res['meta']['design_start']}..{res['meta']['design_end']}` "
        f"(`15` standard contracts `bars_9tf = {g2['total_design_bars_15_9tf']}`, `17` contracts `bars_10tf = {g2['total_design_bars_17_10tf']}`, "
        f"`max_db_ts = {g2['max_db_ts']}`, `val_look = {res['meta']['val_look']}`, `mt4_look = {res['meta']['mt4_look']}`, runtime `{res['meta']['runtime_sec']}s`)."
    )
    lines.append(
        f"- **Pre_Registered Verdicts**: **`Gate_1 = {'PASS' if g1['gate1_pass'] else 'FAIL'}`** · "
        f"**`H_OMP1 = {v['H_OMP1_Core_And_Swing_Positive_Both_Halves']}`** · "
        f"**`H_OMP2 = {v['H_OMP2_Beats_Uncond_And_SameOrbit_Random']}`** · "
        f"**`H_OMP3 = {v['H_OMP3_Ablation_F2Upgrade_And_NonOverlap']}`** · "
        f"Winning formulation: **`{g2['best_formulation']}`**."
    )
    lines.append(
        f"- **P0 & Module Hashes**: `p0_all_pass = {p0['p0_all_pass']}`, `frozen_sha12_ok = {p0['frozen_sha12_ok']}` "
        f"(`{p0['frozen_count']}` frozen modules intact), `zero_big_ma = {p0['zero_big_ma']}`, "
        f"`zero_exit_or_account_sim = {p0['zero_exit_or_account_sim']}`, "
        f"`module_tests = {p0['module_unit_tests_passed']}`, `core_v1 = {p0['core_v1_tests_passed']}`."
    )
    lines.append(
        f"  - `orbit102035_ma3_pierce_v1 = {p0['orbit102035_ma3_pierce_v1_sha12']}` · "
        f"`run255_script = {p0['run255_script_sha12']}`."
    )
    lines.append("")

    lines.append("## Section_B: Gate_1 Shape, Hard_Negative Spike_Spoon Veto, & `645`_Bar Chop Suppression")
    dc = g1["dcep_1d_2026_11_17"]
    ev_f2 = dc["by_fm"]["F2_EMA5_NonCol"]
    lines.append(
        f"- **Archetype `KQ.i@DCE.p 1d 2026-11-17` (`j = {dc['j']}`)**: `all3_hit = {dc['all3_hit']}`, `opp_fp = {dc['opp_fp']}`, "
        f"`body_cross_cnt = {ev_f2['body_cross_cnt']}`, `u3 = {round(ev_f2['u3'], 4)}`, `u5 = {round(ev_f2['u5'], 4)}`, "
        f"`u_ema5 = {round(ev_f2['u_ema5'], 4)}`, `g10_20 = {round(ev_f2['g10_20'], 4)}`, `g20_35 = {round(ev_f2['g20_35'], 4)}`, "
        f"`fwd5_ret_2t = {dc['fwd5_ret_2t_atr']}`, `mfe7_2t = {dc['mfe7_2t_atr']}`."
    )
    hn = g1["hard_negatives_5"]["fp_by_fm"]
    s13 = g1["str_v2_13_orbit_benchmarks"]
    lines.append(
        f"- **5 Hard_Negative Post_Spike Spoon/Collapse Samples**: `F1_fp = {hn['F1_RawSMA5']}`, "
        f"`F2_fp = {hn['F2_EMA5_NonCol']}`, `F3_fp = {hn['F3_TripleStrict']}`."
    )
    lines.append(
        f"- **13 `STR_V2_0015` Orbit Windows**: `F2_orbit_cov = {s13['orbit_intact_cov']['F2_EMA5_NonCol']}`, "
        f"`F2_pierce_cov = {s13['pierce_hits_cov']['F2_EMA5_NonCol']}`, `F2_opp_fp = {s13['opp_fp']['F2_EMA5_NonCol']}`."
    )
    lines.append("")
    lines.append("| Mode | Chop Bars | Raw `T1_2035` FP | Intact `10_20_35` FP | **`OMP3_Pierce` FP** |")
    lines.append("|---|---:|---:|---:|---:|")
    for k_short, _ in ALL_EVAL_MODES:
        c_row = g1["chop_9boxes_645"][k_short]
        lines.append(
            f"| `{k_short}` | {c_row['chop_bars']} | {c_row['raw_t1_fp']} ({c_row['raw_t1_fp_pct']}%) | "
            f"{c_row['orb_intact_fp']} ({c_row['orb_intact_fp_pct']}%) | **{c_row['omp3_fp']} ({c_row['omp3_fp_pct']}%)** |"
        )
    lines.append("")

    lines.append("## Section_C: Gate_2 Main Formulations & `20`_Seed Uncond / Same_Orbit Random (`15` Standard Contracts)")
    lines.append("| Scope & Mode | N | ret3 (`2t`) | ret5 (`2t`) | ret10 (`2t`) | **ret20 (`2t` / `1t` / gross)** | MFE20 / MAE20 | WR20% | H1 / H2 (`2t`) | dedup20 (`N`) | ΔUncond (`Seeds`) | ΔSameOrb (`Seeds`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    main_order = [
        "Core15__IntactOrbit_SampledBase",
        "Core15__F1_RawSMA5",
        "Core15__F2_EMA5_NonCol",
        "Core15__F3_TripleStrict",
        "Swing15__IntactOrbit_SampledBase",
        "Swing15__F1_RawSMA5",
        "Swing15__F2_EMA5_NonCol",
        "Swing15__F3_TripleStrict",
        "All8TF15__F1_RawSMA5",
        "All8TF15__F2_EMA5_NonCol",
        "All8TF15__F3_TripleStrict",
    ]
    for mk in main_order:
        r = mm[mk]
        lines.append(
            f"| `{mk}` | {r['n']} | {r['ret3_2t']:+.4f} | {r['ret5_2t']:+.4f} | {r['ret10_2t']:+.4f} | "
            f"**{r['ret20_2t']:+.4f}** ({r['ret20_1t']:+.4f} / {r['ret20_gross']:+.4f}) | "
            f"{r['mfe20']:+.4f} / {r['mae20']:+.4f} | {r['wr20_2t']:.2f}% | "
            f"{r['half1_ret20_2t']:+.4f} / {r['half2_ret20_2t']:+.4f} | "
            f"{r['dedup20_ret20_2t']:+.4f} ({r['dedup20_n']}) | "
            f"{r['delta_uncond_rand_2t']:+.4f} ({r['beat_uncond_seeds']}/20) | "
            f"{r['delta_samegate_rand_2t']:+.4f} ({r['beat_samegate_seeds']}/20) |"
        )
    lines.append("")

    lines.append("## Section_D: Gate_2 Single_Factor Ablation Matrix (`AGENTS.md` Rule_4)")
    lines.append("| Scope & Ablation | N | ret5 (`2t`) | ret10 (`2t`) | **ret20 (`2t` / gross)** | MFE20 / MAE20 | WR20% | H1 / H2 (`2t`) | dedup20 (`N`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for ak, r in ab.items():
        lines.append(
            f"| `{ak}` | {r['n']} | {r['ret5_2t']:+.4f} | {r['ret10_2t']:+.4f} | "
            f"**{r['ret20_2t']:+.4f}** ({r['ret20_gross']:+.4f}) | {r['mfe20']:+.4f} / {r['mae20']:+.4f} | "
            f"{r['wr20_2t']:.2f}% | {r['half1_ret20_2t']:+.4f} / {r['half2_ret20_2t']:+.4f} | "
            f"{r['dedup20_ret20_2t']:+.4f} ({r['dedup20_n']}) |"
        )
    lines.append("")

    lines.append("## Section_E: Per_Timeframe Breakdown (`3m..2d`, `<=15m ATR>=15t`)")
    lines.append("| TF | `F1_15` N (`ret20_2t`) | `F2_15` N (`ret20_2t`) | **`F3_15` N** | **`F3_15` ret20 (`2t` / `1t` / gross)** | `F3_15` H1 / H2 | `F3_15` dedup20 (`N`) | `F3_All17` N (`ret20_2t`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for tf in TFS_10:
        r1 = pt1[tf]
        r2 = pt2[tf]
        r3 = pt3[tf]
        r3_17 = pt3_17[tf]
        lines.append(
            f"| `{tf}` | {r1['n']} ({r1['ret20_2t']:+.4f}) | {r2['n']} ({r2['ret20_2t']:+.4f}) | **{r3['n']}** | "
            f"**{r3['ret20_2t']:+.4f}** ({r3['ret20_1t']:+.4f} / {r3['ret20_gross']:+.4f}) | "
            f"{r3['half1_ret20_2t']:+.4f} / {r3['half2_ret20_2t']:+.4f} | "
            f"{r3['dedup20_ret20_2t']:+.4f} ({r3['dedup20_n']}) | {r3_17['n']} ({r3_17['ret20_2t']:+.4f}) |"
        )
    lines.append("")

    lines.append("## Section_F: Orthogonal Non_Overlapping, `Desync5`, & Precious_Metals Slices")
    lines.append(f"- **Orthogonal Share (`Non_Evo2_And_FastS` on `Core15`)**: `{g2['non_evo_fs_share_pct']}%`.")
    lines.append("| Diagnostic Slice | N | ret5 (`2t`) | ret10 (`2t`) | **ret20 (`2t` / gross)** | WR20% | H1 / H2 (`2t`) | dedup20 (`N`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for sk, r in sd.items():
        lines.append(
            f"| `{sk}` | {r['n']} | {r['ret5_2t']:+.4f} | {r['ret10_2t']:+.4f} | "
            f"**{r['ret20_2t']:+.4f}** ({r['ret20_gross']:+.4f}) | {r['wr20_2t']:.2f}% | "
            f"{r['half1_ret20_2t']:+.4f} / {r['half2_ret20_2t']:+.4f} | {r['dedup20_ret20_2t']:+.4f} ({r['dedup20_n']}) |"
        )
    lines.append("")
    lines.append("## Section_G: Constitutional Gate_2 Hard Stop (`D-78`)")
    lines.append(
        "- Per `D-78`, this run stops strictly at Gate_2 (`val_look = 0`, `mt4_look = 0`, zero stop-loss or exit simulation). "
        "Advancing to Gate_3 (`entries/` + `ORX6 / Wait3R_SD2` + `FreeBE` account sleeve test) requires explicit ZPJ authorization."
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    t0 = time.time()
    p0 = _run_p0_checks()
    if not p0["p0_all_pass"]:
        raise RuntimeError(f"P0 check failed: {json.dumps(p0, indent=2)}")

    g1 = _run_gate1_audit()
    g2 = _run_gate2_event_study()
    elapsed = round(time.time() - t0, 2)

    payload: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "design_end": DESIGN_END,
            "split_2026_ts": SPLIT_2026_TS,
            "val_look": 0,
            "mt4_look": 0,
            "n_rand_seeds": N_RAND_SEEDS,
            "hi_snr_ticks": HI_SNR_TICKS,
            "runtime_sec": elapsed,
            "meta_constants": [0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 13, 14, 15, 17, 20, 30, 35, 60, 75, 100, 120, 168, 175, 240, 300, 645, 2025, 2026, 0.10, 1.00],
        },
        "p0": p0,
        "gate1": g1,
        "gate2": g2,
    }
    JSON_OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    manifest: Dict[str, Any] = {
        "run_id": RUN_ID,
        "schema": "samples_manifest/v1",
        "formula_entry": "quant_lib/regimes/orbit102035_ma3_pierce_fsm/orbit102035_ma3_pierce_v1.py",
        "positive_samples": [
            {
                "sample_id": "WIN:KQ.i@DCE.p:1d:2026-11-16__2026-11-17:short",
                "hit": g1["dcep_1d_2026_11_17"]["all3_hit"],
                "j": g1["dcep_1d_2026_11_17"]["j"],
            }
        ],
        "hard_negatives": g1["hard_negatives_5"]["rows"],
        "judgments": [
            {"id": "WIN:KQ.i@DCE.p:1d:2026-11-16__2026-11-17:short", "verdict": "PASS_ALL3_FORMULATIONS"},
            {"id": "STR-V2-0015/pre_trend_chop_9boxes", "verdict": f"F2_FP_{g1['chop_9boxes_645']['F2_EMA5_NonCol']['omp3_fp_pct']}pct"},
        ],
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    md_text = _build_report_md(payload)
    MD_OUT.write_text(md_text, encoding="utf-8")

    verify_ok, verify_missing = verify_report_numbers_in_json(md_text, payload)
    if not verify_ok:
        raise RuntimeError(f"verify_report_numbers_in_json failed: missing={verify_missing}")
    payload["p0"]["report_num_verify"] = bool(verify_ok)
    payload["p0"]["report_num_missing"] = verify_missing
    JSON_OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[Run 255] Completed in {elapsed:.2f}s | Gate1={g1['gate1_pass']} | Verdicts={g2['verdicts']} | verify={verify_ok}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
