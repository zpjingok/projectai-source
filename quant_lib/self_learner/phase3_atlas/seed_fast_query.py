"""SOP v3.1 Sample Alignment, 4D Dissection & Strategy Co-Distillation Engine (`seed_fast_query.py`).

Surgery Audit (`SL-CO-DISTILL-FSM-20261209` Section 3):
- RETAINED:
  * `_strip_triage_outcomes`, `load_frozen_scaler`, `assert_no_post_2024_timestamps`, `bars[:e_idx + 1]` causal truncation
  * `top5pct_fat_tail_r_retention` fat-tail guard (`_compute_fat_tail_retention`)
  * `read_evolution_ledger_stats` / `append_evolution_ledger` welded to `wrc_ledger_gate` (`WRC / SPA`)
  * `_dedup_seed_cluster_indices` & `load_triage_pool_samples` (upgraded with `AnchorAuditCheck` hard block)
- ABOLISHED (for new sample search & strategy evaluation):
  * `build_pre2025_fast_cache`, scale-blind `_recall_top_k_twins`, `_synthesize_role_verdict`, `run_fast_seed_query`,
    and legacy CLI subcommands `build-cache` / `query-triage` / `query-seeds` (`DeprecatedFastCacheError`).
  * Replaced by `live_bar_window_scanner.py` (`stage1-align` / `stage2-dissect` / `fast-triage`) and
    `strategy_native_distiller.py` (`distill-strategy` with `--anchor-seeds` & `FSM_FEATURE_REGISTRY`).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gc
import hashlib
import json
import re
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from functools import partial

import numpy as np
from scipy.stats import chi2

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from ..data_guard import DESIGN_2025_START_TS, MT4_2025_START_BEIJING_SERVER_TS, MT4_2025_START_UTC
from ..exit_learner import compute_winsorized_top_pct_net_r
from . import LeakageGuardError, __version__
from .atlas_history_audit import (
    CONSTITUTIONAL_ALL_15,
    LOWCOST6_SYMBOLS,
    HistoricalEventPool,
    _compute_symbol_concentration_metrics,
    apply_causal_non_overlap_mask,
    scan_domestic_real_contract_history,
    scan_mt4_history,
)
from .formula_gap_detector import _fmt_ts, _hybrid_distance_to_point
from .sample_atlas import (
    CHI2_18_900,
    CHI2_18_975,
    FrozenRobustScaler,
    Pre2025PurePrototypeBank,
    _describe_cluster_portrait,
    assert_no_post_2024_timestamps,
)
from .sample_loader import (
    STANDARD_FMS_LADDERS,
    MarketSeriesResolver,
    _complete_ladder,
    _is_pullback_inflection,
    _parse_direction,
    deduce_fms_scale,
    load_manual_samples,
    strip_forbidden_outcome_fields,
)
from .wide_context_features import (
    CORE_18_CN_LABELS,
    CORE_18_FEATURE_NAMES,
    SeriesFeatureCache,
    compute_wide_context_18d,
)

FAST_CACHE_SCHEMA = "self_learner_v603_pre2025_fast_cache_v1"
TRIAGE_FORBIDDEN_FIELDS: frozenset[str] = frozenset(
    {
        "net_r",
        "outcome",
        "pnl",
        "r_multiple",
        "result",
        "exit_time",
        "exit_price",
        "exit_reason",
        "mfe",
        "mae",
        "mfe_r",
        "mae_r",
        "r",
        "label",
        "is_win",
        "win",
    }
)
_MA_TOKEN_RE = re.compile(r"MA\s*(\d{1,3})", re.IGNORECASE)
_PAIR_TOKEN_RE = re.compile(r"(?:MA)?(3|5|10|20|35|50|60)\s*[-/x×]\s*(5|10|20|35|50|60)", re.IGNORECASE)


def _strip_triage_outcomes(obj: Any) -> Any:
    """Recursively strip all outcome/PnL/exit fields from triage items (Lock B)."""
    if isinstance(obj, Mapping):
        cleaned = strip_forbidden_outcome_fields(obj)
        return {
            k: _strip_triage_outcomes(v)
            for k, v in cleaned.items()
            if str(k).strip().lower() not in TRIAGE_FORBIDDEN_FIELDS
        }
    if isinstance(obj, list):
        return [_strip_triage_outcomes(v) for v in obj]
    return obj


def load_pure_prototype_bank(path: Path | str) -> Pre2025PurePrototypeBank:
    """Load frozen `<= 2024-12-31` pure prototype bank from JSON."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if str(d.get("history_end_date", ""))[:10] > "2024-12-31":
        raise LeakageGuardError(f"Prototype bank history_end_date={d.get('history_end_date')} > 2024-12-31")
    if int(d.get("max_fit_close_ts", 0)) >= int(DESIGN_2025_START_TS):
        raise LeakageGuardError(f"Prototype bank max_fit_close_ts={d.get('max_fit_close_ts')} >= 2025-01-01")
    return Pre2025PurePrototypeBank(
        k_prototypes=int(d["k_prototypes"]),
        centroids_z=np.asarray(d["centroids_z"], dtype=np.float64),
        diag_vars_z=np.asarray(d["diag_vars_z"], dtype=np.float64),
        weights=np.asarray(d["weights"], dtype=np.float64),
        n_fit_events=int(d["n_fit_events"]),
        max_fit_close_ts=int(d["max_fit_close_ts"]),
        history_end_date=str(d["history_end_date"]),
        scaler_sha256=str(d["scaler_sha256"]),
    )


def load_frozen_scaler(path: Path | str) -> FrozenRobustScaler:
    """Load read-only frozen `<= 2024-12-31` robust scaler."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if str(d.get("history_end_date", ""))[:10] > "2024-12-31":
        raise LeakageGuardError(f"Scaler history_end_date={d.get('history_end_date')} > 2024-12-31")
    if int(d.get("max_fit_close_ts", 0)) >= int(DESIGN_2025_START_TS):
        raise LeakageGuardError(f"Scaler max_fit_close_ts={d.get('max_fit_close_ts')} >= 2025-01-01")
    return FrozenRobustScaler.from_dict(d)


def predict_pure_prototype(
    bank: Pre2025PurePrototypeBank,
    Z: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Assign standardized 18D vectors `Z` to pure `<= 2024` prototypes via diagonal Mahalanobis distance.

    Returns `(nearest_proto_id, min_mahal_sq, mahal_sq_matrix)`.
    """
    Z_arr = np.asarray(Z, dtype=np.float64)
    if Z_arr.ndim == 1:
        Z_arr = Z_arr[None, :]
    if Z_arr.shape[0] == 0:
        return (
            np.empty(0, dtype=np.int32),
            np.empty(0, dtype=np.float64),
            np.empty((0, bank.k_prototypes), dtype=np.float64),
        )
    diff = Z_arr[:, None, :] - bank.centroids_z[None, :, :]
    mahal_sq = np.sum((diff * diff) / np.maximum(bank.diag_vars_z[None, :, :], 0.10), axis=2)
    nearest = np.argmin(mahal_sq, axis=1).astype(np.int32)
    min_d2 = np.min(mahal_sq, axis=1)
    return nearest, min_d2, mahal_sq


def compute_pure_c0_compressed_fan_mask(Z: np.ndarray) -> np.ndarray:
    """Pure `<= 2024` white-box C0 compressed-fan strong-open profile mask (0 bits of >=2025 centroids).

    Captures the 3 defining structural axes of cross-market C0 (`v6.0.3` Preset A):
    - `fm_gap_norm` (idx 2): standardized > 0.0 (fast-mid opened in trend direction)
    - `fan_order_score` (idx 4): standardized > 0.0 (rainbow 3-line fan aligned)
    - `pre_break_comp_ratio` (idx 9): standardized > 0.0 (pre-break volatility compression)
    - `htf2_trend_align` (idx 13): standardized >= -0.25 (not severely fighting macro river)
    """
    Z_arr = np.asarray(Z, dtype=np.float64)
    if Z_arr.size == 0:
        return np.zeros(0, dtype=bool)
    return (
        (Z_arr[:, 2] > 0.0)
        & (Z_arr[:, 4] > 0.0)
        & (Z_arr[:, 9] > 0.0)
        & (Z_arr[:, 13] >= -0.25)
    )


def _pack_pool_arrays(prefix: str, pool: HistoricalEventPool, scaler: FrozenRobustScaler) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Serialize one `HistoricalEventPool` plus precomputed C-01 non-overlap masks."""
    is_mt4 = pool.track_name.lower().startswith("mt4")
    assert_no_post_2024_timestamps(
        pool.close_ts,
        markets=(["mt4"] * pool.n if is_mt4 else None),
        context=f"fast_cache:{prefix}",
    )
    c01_trail, st_trail = apply_causal_non_overlap_mask(pool, arm="wide_trail_3p")
    c01_fixed, st_fixed = apply_causal_non_overlap_mask(pool, arm="fixed_2r")
    if pool.steplock_exit_ts is not None and pool.steplock_exit_ts.size == pool.n:
        c01_step, st_step = apply_causal_non_overlap_mask(pool, arm="step_lock_short")
    else:
        c01_step, st_step = np.zeros(pool.n, dtype=bool), {"same_symbol_open_violations": 0}
    viol_trail = int(st_trail.get("same_symbol_open_violations", 0))
    viol_fixed = int(st_fixed.get("same_symbol_open_violations", 0))
    viol_step = int(st_step.get("same_symbol_open_violations", 0))

    Z = scaler.transform(pool.features_18.astype(np.float64)).astype(np.float32)
    c0_mask = compute_pure_c0_compressed_fan_mask(Z)

    arrs: dict[str, np.ndarray] = {
        f"{prefix}__features_18": pool.features_18.astype(np.float32),
        f"{prefix}__z_18": Z,
        f"{prefix}__open_ts": pool.open_ts.astype(np.int64),
        f"{prefix}__close_ts": pool.close_ts.astype(np.int64),
        f"{prefix}__entry_ts": pool.entry_ts.astype(np.int64),
        f"{prefix}__sgn": pool.sgn.astype(np.int8),
        f"{prefix}__stop_ticks": pool.stop_ticks.astype(np.float32),
        f"{prefix}__mfe_48h_r": pool.mfe_48h_r.astype(np.float32),
        f"{prefix}__mae_48h_r": pool.mae_48h_r.astype(np.float32),
        f"{prefix}__hit_3r_before_sl": pool.hit_3r_before_sl.astype(bool),
        f"{prefix}__fade_1p5r_to_0r": pool.fade_1p5r_to_0r.astype(bool),
        f"{prefix}__instant_stop": pool.instant_stop.astype(bool),
        f"{prefix}__fixed2r_net_1t": pool.fixed2r_net_1t.astype(np.float32),
        f"{prefix}__fixed2r_net_2t": pool.fixed2r_net_2t.astype(np.float32),
        f"{prefix}__trail3p_net_1t": pool.trail3p_net_1t.astype(np.float32),
        f"{prefix}__trail3p_net_2t": pool.trail3p_net_2t.astype(np.float32),
        f"{prefix}__steplock_net_1t": (
            pool.steplock_net_1t.astype(np.float32)
            if pool.steplock_net_1t is not None
            else np.full(pool.n, np.nan, dtype=np.float32)
        ),
        f"{prefix}__steplock_net_2t": (
            pool.steplock_net_2t.astype(np.float32)
            if pool.steplock_net_2t is not None
            else np.full(pool.n, np.nan, dtype=np.float32)
        ),
        f"{prefix}__cost_1t_r": (
            pool.cost_1t_r_arr.astype(np.float32)
            if pool.cost_1t_r_arr is not None
            else np.full(pool.n, np.nan, dtype=np.float32)
        ),
        f"{prefix}__sym_idx": pool.sym_idx.astype(np.int32),
        f"{prefix}__contract_idx": pool.contract_idx.astype(np.int32),
        f"{prefix}__tf_idx": pool.tf_idx.astype(np.int16),
        f"{prefix}__ladder_idx": pool.ladder_idx.astype(np.int8),
        f"{prefix}__c01_trail3p": c01_trail.astype(bool),
        f"{prefix}__c01_fixed2r": c01_fixed.astype(bool),
        f"{prefix}__c01_steplock": c01_step.astype(bool),
        f"{prefix}__pure_c0_mask": c0_mask.astype(bool),
    }
    meta: dict[str, Any] = {
        "track_name": pool.track_name,
        "n_events": int(pool.n),
        "max_close_ts": int(np.max(pool.close_ts)) if pool.n > 0 else 0,
        "symbols": list(pool.symbols),
        "contracts": list(pool.contracts),
        "timeframes": list(pool.timeframes),
        "ladders": [list(x) for x in pool.ladders],
        "audit_counts": dict(pool.audit_counts),
        "c01_nonoverlap_counts": {
            "trail3p": int(np.sum(c01_trail)),
            "fixed2r": int(np.sum(c01_fixed)),
            "steplock": int(np.sum(c01_step)),
        },
        "c01_same_symbol_violations": {
            "trail3p": int(viol_trail),
            "fixed2r": int(viol_fixed),
            "steplock": int(viol_step),
        },
    }
    return arrs, meta


@dataclass
class CachedPoolView:
    """Lightweight read-only view of one cached `<= 2024-12-31` pool."""

    name: str
    features_18: np.ndarray
    z_18: np.ndarray
    open_ts: np.ndarray
    close_ts: np.ndarray
    entry_ts: np.ndarray
    sgn: np.ndarray
    stop_ticks: np.ndarray
    mfe_48h_r: np.ndarray
    mae_48h_r: np.ndarray
    hit_3r_before_sl: np.ndarray
    fade_1p5r_to_0r: np.ndarray
    instant_stop: np.ndarray
    fixed2r_net_1t: np.ndarray
    fixed2r_net_2t: np.ndarray
    trail3p_net_1t: np.ndarray
    trail3p_net_2t: np.ndarray
    steplock_net_1t: np.ndarray
    steplock_net_2t: np.ndarray
    cost_1t_r: np.ndarray
    sym_idx: np.ndarray
    contract_idx: np.ndarray
    tf_idx: np.ndarray
    ladder_idx: np.ndarray
    c01_trail3p: np.ndarray
    c01_fixed2r: np.ndarray
    c01_steplock: np.ndarray
    pure_c0_mask: np.ndarray
    symbols: list[str]
    contracts: list[str]
    timeframes: list[str]
    ladders: list[tuple[int, int, int]]
    audit_counts: dict[str, Any]

    @property
    def n(self) -> int:
        return int(self.close_ts.shape[0])

    def tf_mask(self, allowed_tfs: Sequence[str]) -> np.ndarray:
        idx_set = {i for i, tf in enumerate(self.timeframes) if tf in allowed_tfs}
        if not idx_set:
            return np.zeros(self.n, dtype=bool)
        return np.isin(self.tf_idx, list(idx_set))

    def sym_mask(self, allowed_syms: Sequence[str]) -> np.ndarray:
        idx_set = {i for i, s in enumerate(self.symbols) if s in allowed_syms}
        if not idx_set:
            return np.zeros(self.n, dtype=bool)
        return np.isin(self.sym_idx, list(idx_set))


@dataclass
class Pre2025FastCache:
    """In-memory loaded read-only `<= 2024-12-31` fast-query cache."""

    meta: dict[str, Any]
    scaler: FrozenRobustScaler
    pure_bank: Pre2025PurePrototypeBank
    global_var: np.ndarray
    dom_all15: CachedPoolView
    dom_short_5m10m: CachedPoolView | None
    mt4: CachedPoolView | None


class DeprecatedFastCacheError(RuntimeError):
    """Raised when abolished legacy `pre2025_fast_cache.npz` build/query entrypoints are invoked."""


def build_pre2025_fast_cache(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """ABOLISHED (`SL-CO-DISTILL-FSM-20261209` Section 3.3): use `build_or_load_compact_bar_base_table`."""
    _ = (args, kwargs)
    raise DeprecatedFastCacheError(
        "build_pre2025_fast_cache is abolished (SL-CO-DISTILL-FSM-20261209 Section 3.3). "
        "Use `live_bar_window_scanner.build_or_load_compact_bar_base_table` (`<= 2024-12-31` compact pure-OHLC base table)."
    )


def _unpack_pool_view(npz: Any, prefix: str, meta_entry: Mapping[str, Any]) -> CachedPoolView:
    close_ts = np.asarray(npz[f"{prefix}__close_ts"], dtype=np.int64)
    is_mt4 = prefix.lower().startswith("mt4")
    assert_no_post_2024_timestamps(
        close_ts,
        markets=(["mt4"] * close_ts.shape[0] if is_mt4 else None),
        context=f"load_fast_cache:{prefix}",
    )
    return CachedPoolView(
        name=prefix,
        features_18=np.asarray(npz[f"{prefix}__features_18"], dtype=np.float32),
        z_18=np.asarray(npz[f"{prefix}__z_18"], dtype=np.float64),
        open_ts=np.asarray(npz[f"{prefix}__open_ts"], dtype=np.int64),
        close_ts=close_ts,
        entry_ts=np.asarray(npz[f"{prefix}__entry_ts"], dtype=np.int64),
        sgn=np.asarray(npz[f"{prefix}__sgn"], dtype=np.int8),
        stop_ticks=np.asarray(npz[f"{prefix}__stop_ticks"], dtype=np.float32),
        mfe_48h_r=np.asarray(npz[f"{prefix}__mfe_48h_r"], dtype=np.float32),
        mae_48h_r=np.asarray(npz[f"{prefix}__mae_48h_r"], dtype=np.float32),
        hit_3r_before_sl=np.asarray(npz[f"{prefix}__hit_3r_before_sl"], dtype=bool),
        fade_1p5r_to_0r=np.asarray(npz[f"{prefix}__fade_1p5r_to_0r"], dtype=bool),
        instant_stop=np.asarray(npz[f"{prefix}__instant_stop"], dtype=bool),
        fixed2r_net_1t=np.asarray(npz[f"{prefix}__fixed2r_net_1t"], dtype=np.float32),
        fixed2r_net_2t=np.asarray(npz[f"{prefix}__fixed2r_net_2t"], dtype=np.float32),
        trail3p_net_1t=np.asarray(npz[f"{prefix}__trail3p_net_1t"], dtype=np.float32),
        trail3p_net_2t=np.asarray(npz[f"{prefix}__trail3p_net_2t"], dtype=np.float32),
        steplock_net_1t=np.asarray(npz[f"{prefix}__steplock_net_1t"], dtype=np.float32),
        steplock_net_2t=np.asarray(npz[f"{prefix}__steplock_net_2t"], dtype=np.float32),
        cost_1t_r=np.asarray(npz[f"{prefix}__cost_1t_r"], dtype=np.float32),
        sym_idx=np.asarray(npz[f"{prefix}__sym_idx"], dtype=np.int32),
        contract_idx=np.asarray(npz[f"{prefix}__contract_idx"], dtype=np.int32),
        tf_idx=np.asarray(npz[f"{prefix}__tf_idx"], dtype=np.int16),
        ladder_idx=np.asarray(npz[f"{prefix}__ladder_idx"], dtype=np.int8),
        c01_trail3p=np.asarray(npz[f"{prefix}__c01_trail3p"], dtype=bool),
        c01_fixed2r=np.asarray(npz[f"{prefix}__c01_fixed2r"], dtype=bool),
        c01_steplock=np.asarray(npz[f"{prefix}__c01_steplock"], dtype=bool),
        pure_c0_mask=np.asarray(npz[f"{prefix}__pure_c0_mask"], dtype=bool),
        symbols=list(meta_entry["symbols"]),
        contracts=list(meta_entry["contracts"]),
        timeframes=list(meta_entry["timeframes"]),
        ladders=[tuple(int(v) for v in lad) for lad in meta_entry["ladders"]],
        audit_counts=dict(meta_entry.get("audit_counts", {})),
    )


def _resolve_cache_artifact_path(path_like: Path | str, *, sibling_dir: Path | None = None) -> Path:
    """Resolve repo-relative cache/scaler/bank paths safely from any working directory ([M-v2-2])."""
    p = Path(path_like)
    if p.exists():
        return p
    if not p.is_absolute():
        repo_cand = Path(_REPO_ROOT) / p
        if repo_cand.exists():
            return repo_cand
    if sibling_dir is not None:
        sib_cand = sibling_dir / p.name
        if sib_cand.exists():
            return sib_cand
    return p


def load_pre2025_fast_cache(*args: Any, **kwargs: Any) -> Pre2025FastCache:
    """ABOLISHED (ZPJ authorized deletion 2026-12-10): `pre2025_fast_cache.npz` deleted; legacy consumers deprecated."""
    _ = (args, kwargs)
    raise DeprecatedFastCacheError(
        "load_pre2025_fast_cache is abolished: pre2025_fast_cache.npz was deleted (source pool built from legacy pullback "
        "trigger only, 0 rows for 35-50-60). Use live_bar_window_scanner.build_or_load_compact_bar_base_table."
    )


# ---------------------------------------------------------------------------
# Triage Pool Direct Adapter (`triage_samples_pool.json` + `triage_bars/*.json`)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FastSeedSample:
    """Outcome-stripped, causally anchored 18D seed record."""

    sample_id: str
    family: str
    symbol: str
    timeframe: str
    sgn: int
    fms: tuple[int, int, int]
    fms_source: str
    anchor_idx: int
    anchor_mode: str
    anchor_shift_bars: int
    anchor_ts: int
    bars_before_anchor: int
    features_18: np.ndarray  # shape (18,), float64


def _infer_triage_fms(
    clean_item: Mapping[str, Any],
    bars_doc: Mapping[str, Any],
    cache: SeriesFeatureCache,
    t_ref: int,
    sgn: int,
) -> tuple[tuple[int, int, int], str]:
    """Deduce canonical `(f, m, s)` from triage `ma_periods` / `annotations` / `ref_id` / `note` or causal fallback."""
    periods: list[int] = []
    src = ""

    # 1. Explicit ma_periods on item or bars_doc
    for container, tag in ((clean_item, "item_ma_periods"), (bars_doc, "bars_ma_periods")):
        raw_p = container.get("ma_periods")
        if isinstance(raw_p, list):
            ps = sorted({int(p) for p in raw_p if isinstance(p, (int, float)) and 3 <= int(p) <= 60})
            if ps:
                periods = ps
                src = tag
                break

    # 2. Annotations period list
    if not periods:
        for container, tag in ((clean_item, "item_annotations"), (bars_doc, "bars_annotations")):
            annos = container.get("annotations")
            if isinstance(annos, list):
                ps = sorted(
                    {
                        int(a["period"])
                        for a in annos
                        if isinstance(a, Mapping) and a.get("period") is not None and 3 <= int(a["period"]) <= 60
                    }
                )
                if ps:
                    periods = ps
                    src = tag
                    break

    # 3. Parse explicit MA tags in ref_id / note (only core MAs 3..60, ignore macro 120/168/250)
    if not periods:
        text_parts = [str(clean_item.get("ref_id") or ""), str(clean_item.get("note") or "")]
        joined = " ".join(text_parts)
        pair_m = _PAIR_TOKEN_RE.search(joined)
        if pair_m:
            ps = sorted({int(pair_m.group(1)), int(pair_m.group(2))})
            periods = ps
            src = "note_ma_pair"
        else:
            ma_hits = [int(m.group(1)) for m in _MA_TOKEN_RE.finditer(joined)]
            ps = sorted({p for p in ma_hits if p in (3, 5, 10, 20, 35, 50, 60)})
            if ps:
                periods = ps[:3]
                src = "note_ma_token"

    if periods:
        # Map MA3 to fast=5 canonical ladder cleanly
        norm_ps = sorted({(5 if p == 3 else p) for p in periods})
        if len(norm_ps) >= 3:
            cand = (norm_ps[0], norm_ps[1], norm_ps[2])
        elif len(norm_ps) == 2:
            cand = _complete_ladder(norm_ps[0], norm_ps[1], None)
        else:
            cand = _complete_ladder(norm_ps[0], None, None)
        best_lad = min(
            STANDARD_FMS_LADDERS,
            key=lambda lad: abs(lad[0] - cand[0]) + abs(lad[1] - cand[1]) + abs(lad[2] - cand[2]),
        )
        return best_lad, src

    # 4. Pure causal auto-ladder fallback (reads strictly <= t_ref)
    return deduce_fms_scale({}, cache, t_ref, sgn), "causal_auto_ladder"


def _causal_anchor_for_triage_window(
    cache: SeriesFeatureCache,
    start_idx: int,
    end_idx: int,
    sgn: int,
    fms: tuple[int, int, int],
) -> tuple[int, str, int]:
    """Strictly causal anchor inside `[start_idx, end_idx]` (NEVER reads any bar > end_idx)."""
    lo = max(6, min(int(start_idx), cache.n - 1))
    hi = max(lo, min(int(end_idx), cache.n - 1))
    if lo == hi:
        # Single-bar marker: check causal lookback [hi-3, hi] only (zero bars > hi!)
        for cand in range(hi, max(6, hi - 3) - 1, -1):
            if _is_pullback_inflection(cache, cand, sgn, fms[0]):
                return cand, "triage_single_causal_inflection", int(cand - hi)
        return hi, "triage_single_exact", 0

    # Multi-bar annotated regime window: search right-to-left inside [lo, hi] for rightmost inflection
    for cand in range(hi, lo - 1, -1):
        if _is_pullback_inflection(cache, cand, sgn, fms[0]):
            return cand, "triage_window_inflection", int(cand - hi)
    return hi, "triage_window_end", 0


def load_triage_pool_samples(
    pool_json_path: Path | str,
    *,
    repo_root: Path | str | None = None,
    families: Sequence[str] | None = None,
    sample_ids: Sequence[str] | None = None,
    min_bars_before_anchor: int = 260,
    strict_anchor_audit: bool = False,
) -> dict[str, Any]:
    """Load & featurize matching items from `triage_samples_pool.json` + `triage_bars/TRG-*.json`.

    Guarantees:
    - Physical stripping of all outcome/PnL/exit fields (`Lock B`).
    - Strict causality: truncates bar slice to `bars[:window_end_idx + 1]` BEFORE building
      `SeriesFeatureCache`, guaranteeing 0-bit dependency on any bar after `window_end_idx`.
    - Optional `strict_anchor_audit=True` enforces SOP v3.1 `AnchorAuditCheck` (`AnchorConfirmationRequiredError`).
    """
    from .sample_loader import audit_sample_anchor
    p_json = Path(pool_json_path)
    root = Path(repo_root) if repo_root else p_json.resolve().parents[2]
    raw_doc = json.loads(p_json.read_text(encoding="utf-8"))
    raw_items = raw_doc.get("items", []) if isinstance(raw_doc, Mapping) else list(raw_doc)

    fam_set = {f.strip() for f in families if f.strip()} if families else None
    id_set = {i.strip() for i in sample_ids if i.strip()} if sample_ids else None

    matched_items: list[Mapping[str, Any]] = []
    for it in raw_items:
        if not isinstance(it, Mapping):
            continue
        if fam_set is not None and str(it.get("family") or "").strip() not in fam_set:
            continue
        if id_set is not None and str(it.get("id") or "").strip() not in id_set:
            continue
        matched_items.append(it)

    records: list[FastSeedSample] = []
    skipped: list[dict[str, Any]] = []

    for raw_it in matched_items:
        clean = _strip_triage_outcomes(raw_it)
        sid = str(clean.get("id") or "UNKNOWN")
        fam = str(clean.get("family") or "unclassified")
        sym = str(clean.get("symbol") or "")
        tf = str(clean.get("timeframe") or "")

        sgn = _parse_direction(clean.get("direction"))
        if sgn is None:
            skipped.append({"id": sid, "family": fam, "symbol": sym, "timeframe": tf, "reason": "missing_direction"})
            continue

        bars_rel = clean.get("bars_file")
        if not bars_rel:
            skipped.append({"id": sid, "family": fam, "symbol": sym, "timeframe": tf, "reason": "missing_bars_file_field"})
            continue
        bf = Path(bars_rel)
        if not bf.is_absolute():
            bf = root / bf
        if not bf.is_file():
            skipped.append({"id": sid, "family": fam, "symbol": sym, "timeframe": tf, "reason": "bars_file_not_found"})
            continue

        bars_doc = _strip_triage_outcomes(json.loads(bf.read_text(encoding="utf-8")))
        bars = bars_doc.get("bars") or []
        if not bars:
            skipped.append({"id": sid, "family": fam, "symbol": sym, "timeframe": tf, "reason": "empty_bars"})
            continue

        s_idx = bars_doc.get("window_start_idx")
        e_idx = bars_doc.get("window_end_idx")
        if e_idx is None:
            e_idx = len(bars) - 1
        if s_idx is None:
            s_idx = e_idx
        e_idx = min(max(0, int(e_idx)), len(bars) - 1)
        s_idx = min(max(0, int(s_idx)), e_idx)

        # PHYSICAL CAUSAL TRUNCATION: slice strictly <= e_idx BEFORE constructing SeriesFeatureCache
        causal_bars = bars[: e_idx + 1]
        if len(causal_bars) < int(min_bars_before_anchor):
            skipped.append(
                {
                    "id": sid,
                    "family": fam,
                    "symbol": sym,
                    "timeframe": tf,
                    "reason": f"insufficient_history_bars:{len(causal_bars)}<{min_bars_before_anchor}",
                }
            )
            continue

        open_ts = np.array([int(b["time"]) for b in causal_bars], dtype=np.int64)
        # Estimate bar period from median positive diff for close_ts
        diffs = np.diff(open_ts)
        pos_diffs = diffs[diffs > 0]
        bar_step = int(np.median(pos_diffs)) if pos_diffs.size > 0 else 60
        close_ts = open_ts + bar_step
        opens = np.array([float(b["open"]) for b in causal_bars], dtype=np.float64)
        highs = np.array([float(b["high"]) for b in causal_bars], dtype=np.float64)
        lows = np.array([float(b["low"]) for b in causal_bars], dtype=np.float64)
        closes = np.array([float(b["close"]) for b in causal_bars], dtype=np.float64)

        cache = SeriesFeatureCache.from_arrays(
            open_ts=open_ts,
            close_ts=close_ts,
            open_p=opens,
            high_p=highs,
            low_p=lows,
            close_p=closes,
            symbol=sym,
            timeframe=tf,
        )
        fms, fms_src = _infer_triage_fms(clean, bars_doc, cache, e_idx, sgn)
        if strict_anchor_audit:
            merged_doc = {**bars_doc, **clean, "id": sid}
            audit_res = audit_sample_anchor(merged_doc, cache, sgn, fms=fms)
            t_star = int(audit_res.confirmed_idx)  # type: ignore[arg-type]
            anchor_mode = str(audit_res.anchor_mode)
            shift = int(audit_res.anchor_shift_bars)
        else:
            t_star, anchor_mode, shift = _causal_anchor_for_triage_window(cache, s_idx, e_idx, sgn, fms)
        if t_star < int(min_bars_before_anchor) - 1:
            skipped.append(
                {
                    "id": sid,
                    "family": fam,
                    "symbol": sym,
                    "timeframe": tf,
                    "reason": f"anchor_bars_lt_min:{t_star + 1}<{min_bars_before_anchor}",
                }
            )
            continue

        feat18 = compute_wide_context_18d(cache, t_star, sgn, fms)
        if not np.all(np.isfinite(feat18)):
            skipped.append({"id": sid, "family": fam, "symbol": sym, "timeframe": tf, "reason": "non_finite_features"})
            continue

        records.append(
            FastSeedSample(
                sample_id=sid,
                family=fam,
                symbol=sym,
                timeframe=tf,
                sgn=int(sgn),
                fms=fms,
                fms_source=fms_src,
                anchor_idx=int(t_star),
                anchor_mode=anchor_mode,
                anchor_shift_bars=int(shift),
                anchor_ts=int(open_ts[t_star]),
                bars_before_anchor=int(t_star + 1),
                features_18=feat18,
            )
        )

    return {
        "n_matched": len(matched_items),
        "n_aligned": len(records),
        "n_skipped": len(skipped),
        "records": records,
        "skipped": skipped,
    }


def _dedup_seed_cluster_indices(records: Sequence[FastSeedSample], gap_sec: int = 86400) -> list[list[int]]:
    """Group same-symbol, same-direction overlapping annotations within `gap_sec` to avoid duplicate bias."""
    if not records:
        return []
    order = sorted(range(len(records)), key=lambda i: (records[i].symbol, records[i].sgn, records[i].anchor_ts))
    groups: list[list[int]] = []
    cur: list[int] = [order[0]]
    last = records[order[0]]
    for idx in order[1:]:
        r = records[idx]
        if r.symbol == last.symbol and r.sgn == last.sgn and abs(r.anchor_ts - last.anchor_ts) <= gap_sec:
            cur.append(idx)
        else:
            groups.append(cur)
            cur = [idx]
        last = r
    groups.append(cur)
    return groups


# ---------------------------------------------------------------------------
# Retained Conditional Fat-Tail Guard & Evolution Ledger (`SL-CO-DISTILL-FSM-20261209` Section 3.3)
# ---------------------------------------------------------------------------


def _evaluate_conditional_ablation(
    pool: CachedPoolView | None,
    centroid_z: np.ndarray,
    inv_var: np.ndarray,
    *,
    slice_name: str,
    base_mask: np.ndarray,
    arm: str = "trail3p",
    quantiles: Sequence[float] = (0.05, 0.15),
) -> dict[str, Any]:
    """Evaluate baseline vs Hard Veto (0x) vs Soft Downweight (0.5x) on a C-01 non-overlapping slice.

    Explicitly tracks Top-5% fat-tail contribution retention to guard against `KF-11 / KF-26`.
    """
    if pool is None or pool.n == 0:
        return {"slice_name": slice_name, "n_baseline": 0}
    idx = np.flatnonzero(base_mask)
    if idx.size < 20:
        return {"slice_name": slice_name, "n_baseline": int(idx.size), "note": "insufficient_events"}

    if arm == "fixed2r":
        r2 = pool.fixed2r_net_2t[idx].astype(np.float64)
        r1 = pool.fixed2r_net_1t[idx].astype(np.float64)
    elif arm == "steplock":
        r2 = pool.steplock_net_2t[idx].astype(np.float64)
        r1 = pool.steplock_net_1t[idx].astype(np.float64)
    else:
        r2 = pool.trail3p_net_2t[idx].astype(np.float64)
        r1 = pool.trail3p_net_1t[idx].astype(np.float64)

    valid = np.isfinite(r2) & np.isfinite(r1)
    idx = idx[valid]
    r2 = r2[valid]
    r1 = r1[valid]
    n = int(idx.size)
    if n < 20:
        return {"slice_name": slice_name, "n_baseline": n, "note": "insufficient_valid_events"}

    dists = _hybrid_distance_to_point(pool.z_18[idx], centroid_z, inv_var)
    base_sum_2t = float(np.sum(r2))
    base_mean_2t = float(np.mean(r2))
    base_winz = float(compute_winsorized_top_pct_net_r(r2, top_pct=0.05, cap_r=1.90))

    # Top-5% fat-tail winners in this baseline slice
    top5_k = max(1, int(np.ceil(0.05 * n)))
    top5_order = np.argsort(r2)[::-1][:top5_k]
    is_top5 = np.zeros(n, dtype=bool)
    is_top5[top5_order] = True
    top5_sum_r = float(np.sum(r2[is_top5]))

    tiers: list[dict[str, Any]] = []
    for q in quantiles:
        thr = float(np.quantile(dists, q))
        in_ball = dists <= thr
        n_in = int(np.sum(in_ball))
        n_out = n - n_in
        if n_in == 0 or n_out == 0:
            continue

        r2_in = r2[in_ball]
        r1_in = r1[in_ball]
        r2_out = r2[~in_ball]
        # Soft downweight 0.5x on matched regime events
        w_soft = np.where(in_ball, 0.5, 1.0)
        r2_soft = r2 * w_soft

        # Fat-tail overlap & retention
        top5_in_cnt = int(np.sum(is_top5 & in_ball))
        top5_in_r = float(np.sum(r2[is_top5 & in_ball]))
        fat_tail_veto_retention = 1.0 - (top5_in_r / max(top5_sum_r, 1e-9)) if top5_sum_r > 0 else 1.0
        fat_tail_soft_retention = 1.0 - (0.5 * top5_in_r / max(top5_sum_r, 1e-9)) if top5_sum_r > 0 else 1.0

        veto_sum = float(np.sum(r2_out))
        veto_winz = float(compute_winsorized_top_pct_net_r(r2_out, top_pct=0.05, cap_r=1.90))
        soft_sum = float(np.sum(r2_soft))
        soft_winz = float(compute_winsorized_top_pct_net_r(r2_soft, top_pct=0.05, cap_r=1.90))

        tiers.append(
            {
                "radius_quantile": float(q),
                "dist_threshold": round(thr, 4),
                "n_matched": n_in,
                "match_rate": round(n_in / float(n), 4),
                "matched_mean_1t_r": round(float(np.mean(r1_in)), 4),
                "matched_mean_2t_r": round(float(np.mean(r2_in)), 4),
                "matched_sum_2t_r": round(float(np.sum(r2_in)), 2),
                "matched_p_mfe_ge_3r": round(float(np.mean(pool.hit_3r_before_sl[idx[in_ball]])), 4),
                "matched_p_instant_stop": round(float(np.mean(pool.instant_stop[idx[in_ball]])), 4),
                "matched_minus_rest_2t_r": round(float(np.mean(r2_in) - np.mean(r2_out)), 4),
                "top5pct_fat_tails_hit_count": top5_in_cnt,
                "top5pct_fat_tails_total_count": top5_k,
                "top5pct_fat_tails_hit_r": round(top5_in_r, 2),
                "hard_veto_0x": {
                    "net_2t_r": round(veto_sum, 2),
                    "delta_net_2t_r": round(veto_sum - base_sum_2t, 2),
                    "winsorized_95_2t_r": round(veto_winz, 2),
                    "delta_winsorized_95_2t_r": round(veto_winz - base_winz, 2),
                    "top5pct_fat_tail_r_retention": round(fat_tail_veto_retention, 4),
                },
                "soft_downweight_0p5x": {
                    "net_2t_r": round(soft_sum, 2),
                    "delta_net_2t_r": round(soft_sum - base_sum_2t, 2),
                    "winsorized_95_2t_r": round(soft_winz, 2),
                    "delta_winsorized_95_2t_r": round(soft_winz - base_winz, 2),
                    "top5pct_fat_tail_r_retention": round(fat_tail_soft_retention, 4),
                },
            }
        )

    return {
        "slice_name": slice_name,
        "arm": arm,
        "n_baseline": n,
        "baseline_mean_1t_r": round(float(np.mean(r1)), 4),
        "baseline_mean_2t_r": round(base_mean_2t, 4),
        "baseline_sum_2t_r": round(base_sum_2t, 2),
        "baseline_winsorized_95_2t_r": round(base_winz, 2),
        "baseline_top5pct_fat_tail_sum_r": round(top5_sum_r, 2),
        "tiers": tiers,
    }


def read_evolution_ledger_stats(ledger_path: Path | str) -> dict[str, Any]:
    p = Path(ledger_path)
    if not p.is_file():
        return {"ledger_path": str(p), "cumulative_trials": 0, "n_passed": 0, "n_rejected": 0, "core_feature_dim": 18}
    rows = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    n_pass = sum(1 for r in rows if str(r.get("verdict", "")).upper() == "PASS")
    n_rej = sum(1 for r in rows if str(r.get("verdict", "")).upper() != "PASS")
    max_trials = max((int(r.get("cumulative_trials", 0)) for r in rows), default=len(rows))
    core_dim = int(rows[-1].get("core_feature_dim", 18)) if rows else 18
    return {
        "ledger_path": str(p),
        "cumulative_trials": max(max_trials, len(rows)),
        "n_passed": n_pass,
        "n_rejected": n_rej,
        "core_feature_dim": core_dim,
    }


def append_evolution_ledger(
    ledger_path: Path | str,
    *,
    formula_name: str,
    cn_name: str,
    seed_ids: Sequence[str],
    f1_pass: bool,
    f2_pass: bool,
    f2_max_rho: float | None,
    f2_vif: float | None,
    f3_pass: bool,
    f3_dom_contract_delta_auc: float | None,
    f3_dom_effect_dir: float | None,
    f3_mt4_effect_dir: float | None,
    f3_cross_market_consistent: bool,
    source_run: str = "manual_evolution_trial",
) -> dict[str, Any]:
    """Append one candidate formula trial to `runs/evolution_ledger.jsonl` (strictly append-only)."""
    stats = read_evolution_ledger_stats(ledger_path)
    passed = bool(f1_pass and f2_pass and f3_pass)
    new_dim = min(24, stats["core_feature_dim"] + (1 if passed else 0))
    entry = {
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_run": source_run,
        "seed_ids": list(seed_ids),
        "formula_name": formula_name,
        "cn_name": cn_name,
        "f1_pass": bool(f1_pass),
        "f2_pass": bool(f2_pass),
        "f2_max_rho": f2_max_rho,
        "f2_vif": f2_vif,
        "f3_pass": bool(f3_pass),
        "f3_dom_contract_delta_auc": f3_dom_contract_delta_auc,
        "f3_dom_effect_dir": f3_dom_effect_dir,
        "f3_mt4_effect_dir": f3_mt4_effect_dir,
        "f3_cross_market_consistent": bool(f3_cross_market_consistent),
        "verdict": "PASS" if passed else "REJECT",
        "cumulative_trials": int(stats["cumulative_trials"]) + 1,
        "core_feature_dim": new_dim,
    }
    p = Path(ledger_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def run_fast_seed_query(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """ABOLISHED (`SL-CO-DISTILL-FSM-20261209` Section 3.3): use `stage1-align` / `stage2-dissect` / `fast-triage`."""
    _ = (args, kwargs)
    raise DeprecatedFastCacheError(
        "run_fast_seed_query against legacy `pre2025_fast_cache.npz` is abolished "
        "(SL-CO-DISTILL-FSM-20261209 Section 3.3: scale-blind recall & 10s verdict without Stage 1 alignment). "
        "Use `run_stage1_align` -> `run_stage2_dissect` (or `run_fast_triage` / `run_distill_strategy`)."
    )


def render_fast_query_report_md(*args: Any, **kwargs: Any) -> str:
    """ABOLISHED (`SL-CO-DISTILL-FSM-20261209` Section 3.3): use `render_stage1_alignment_report_md` / `render_stage2_dissect_report_md`."""
    _ = (args, kwargs)
    raise DeprecatedFastCacheError(
        "render_fast_query_report_md is abolished with `run_fast_seed_query`. "
        "Use `render_stage1_alignment_report_md`, `render_stage2_dissect_report_md`, or `render_distillation_waterfall_md`."
    )


# ===========================================================================
# SOP v3.1 (`SL-SOP-EVOLUTION-V3.1-20261209`) Physically-Isolated Engine:
#   - Stage 1 Zero-PnL Visual Alignment (`stage1-align`) + Workbench Queue
#   - Stage 2 Approval Receipt Gate + 4D Strategy Dissection (`stage2-dissect`)
#   - Mode C Pure-Geometry Blind-Spot Audit (`run_mode_c_blind_spot_audit`)
#   - Channel A Strategy Native Distillation Bridge (`distill-strategy`)
#   - Explicit Fast Triage (`fast-triage`)
# ===========================================================================

DEFAULT_RESEARCH_QUEUES_DIR: Path = (
    Path(_REPO_ROOT) / "strategy-research-v2" / "MR-模型复盘" / "research_queues"
)
STAGE1_QUEUE_SCHEMA = "sop_stage1_confirmed_segments_v2"
STAGE1_FORBIDDEN_PNL_KEYS: frozenset[str] = frozenset(
    {
        "net_r",
        "net_0t",
        "net_1t",
        "net_2t",
        "net_0t_r",
        "net_1t_r",
        "net_2t_r",
        "mean_0t_r",
        "mean_1t_r",
        "mean_2t_r",
        "sum_0t_r",
        "sum_1t_r",
        "sum_2t_r",
        "win_rate",
        "win_rate_0t",
        "win_rate_1t",
        "win_rate_2t",
        "is_win",
        "win",
        "mfe",
        "mae",
        "mfe_r",
        "mae_r",
        "mfe_48h_r",
        "mae_48h_r",
        "trail3p",
        "trail3p_net_1t",
        "trail3p_net_2t",
        "trail3p_net_2t_r",
        "fixed2r",
        "fixed2r_net_1t",
        "fixed2r_net_2t",
        "fixed2r_net_2t_r",
        "steplock",
        "steplock_net_1t",
        "steplock_net_2t",
        "steplock_net_2t_r",
        "pnl",
        "outcome",
        "result",
        "hit_3r",
        "hit_3r_before_sl",
        "instant_stop",
        "winsorized_r",
        "winsorized_95_r",
        "winsorized_95_2t_r",
        "winsorized_95_net_2t_r",
        "r_multiple",
        "exit_price",
        "exit_reason",
        "exit_time",
        "max_dd_2t_r",
        "delta_edge_r",
        "p_hit_2r_before_minus_1r",
    }
)
STAGE1_FORBIDDEN_KEY_SUBSTRINGS: tuple[str, ...] = (
    "net_1t",
    "net_2t",
    "net_0t",
    "win_rate",
    "mfe_",
    "mae_",
    "trail3p",
    "fixed2r",
    "steplock",
    "winsorized",
)
STAGE1_FORBIDDEN_VETO_PHRASES: tuple[str, ...] = (
    "不行",
    "暂不建议立项",
    "建议证伪",
    "证伪",
    "透支",
    "偏追势透支",
)
STAGE1_FORBIDDEN_PNL_TEXT_TOKENS: tuple[str, ...] = (
    "净R",
    "净 R",
    "胜率",
    "缩尾",
    "最大有利波动",
    "最大不利波动",
    "盈亏比",
    "净收益",
    "最大回撤",
    "期望收益",
)
STAGE1_FORBIDDEN_PNL_ASCII_TOKENS: tuple[str, ...] = (
    "trail3p_net",
    "fixed2r_net",
    "win_rate",
    "expectancy",
    "net_1t_r",
    "net_2t_r",
    "net_0t_r",
    "max_dd",
)
STAGE1_FORBIDDEN_R_MULTIPLE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:[+-]?\d+\.\d+|[+-]\d+)\s*R(?![A-Za-z0-9_])"
)
FORBIDDEN_DOMESTIC_SYMBOLS: frozenset[str] = frozenset({"SHFE.au", "SHFE.ag", "au", "ag"})
CONSTITUTIONAL_ALL_15_SET: frozenset[str] = frozenset(CONSTITUTIONAL_ALL_15)
EXIT_AGNOSTIC_HORIZONS: tuple[int, ...] = (4, 8, 16, 32, 64)
FIVE_EXIT_NAMES: tuple[str, ...] = (
    "fixed_16bar",
    "fixed_2r",
    "wide_trail_3p",
    "step_lock",
    "trial_scratch_split50_cusum",
)

_LABEL_CANONICAL_MAP: dict[str, str] = {
    "would_take": "would_take",
    "会做": "would_take",
    "take": "would_take",
    "yes": "would_take",
    "would_skip": "would_skip",
    "会跳过": "would_skip",
    "skip": "would_skip",
    "no": "would_skip",
    "unsure": "unsure",
    "拿不准": "unsure",
    "uncertain": "unsure",
}


class Stage1ZeroPnlViolationError(RuntimeError):
    """Raised whenever Stage 1 queue or report leaks PnL fields or qualitative veto phrases."""


class Stage2ApprovalRequiredError(PermissionError):
    """Raised when Stage 2 dissection or distillation is invoked without a valid Stage 1 approval receipt."""

    exit_code: int = 3

    def __init__(
        self,
        message: str,
        *,
        reason: str = "missing_or_unapproved_receipt",
        mode_c_recommended: bool = False,
        task_id: str | None = None,
        expected_session_hash: str | None = None,
    ) -> None:
        super().__init__(message)
        self.exit_code = 3
        self.reason = str(reason)
        self.mode_c_recommended = bool(mode_c_recommended)
        self.task_id = task_id
        self.expected_session_hash = expected_session_hash


class FastTriageConfirmationRequiredError(PermissionError):
    """Raised when Mode B `fast-triage` is invoked without explicit ZPJ confirmation (P-14)."""

    exit_code: int = 6

    def __init__(self, message: str, *, task_id: str | None = None) -> None:
        super().__init__(message)
        self.exit_code = 6
        self.task_id = task_id


class ScaleMismatchError(ValueError):
    """Pre-flight Gate G1 (exit_code=2): hand-drawn MA scale mismatch or missing explicit `--fms`."""

    exit_code: int = 2

    def __init__(
        self,
        message: str,
        *,
        locked_fms: tuple[int, int, int] = (20, 35, 50),
        fms_explicit: bool = False,
        hand_ma_summary: Sequence[Mapping[str, Any]] = (),
        diagnosis_card: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.exit_code = 2
        self.locked_fms = tuple(int(x) for x in locked_fms)
        self.fms_explicit = bool(fms_explicit)
        self.hand_ma_summary = [dict(x) for x in hand_ma_summary]
        self.diagnosis_card = dict(diagnosis_card) if diagnosis_card is not None else None


class SeedSelfRecallError(RuntimeError):
    """Pre-flight Gate G2 (exit_code=2): golden seed self-recall assertion failed."""

    exit_code: int = 2

    def __init__(
        self,
        message: str,
        *,
        failed_seeds: Sequence[Mapping[str, Any]] = (),
        diagnosis_card: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.exit_code = 2
        self.failed_seeds = [dict(x) for x in failed_seeds]
        self.diagnosis_card = dict(diagnosis_card) if diagnosis_card is not None else None


class FsmZeroActivationError(RuntimeError):
    """Pre-flight Gate G3 (exit_code=2): mounted FSM positive activation below threshold (`mean(val>0) < 25%` or max single `< 50%`)."""

    exit_code: int = 2

    def __init__(
        self,
        message: str,
        *,
        mounted_fsms: Sequence[str] = (),
        mounted_nonzero_rate: float = 0.0,
        mounted_positive_rate: float = 0.0,
        max_single_positive_rate: float = 0.0,
        recommended_fsms: Sequence[str] = (),
        diagnosis_card: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.exit_code = 2
        self.mounted_fsms = list(mounted_fsms)
        self.mounted_nonzero_rate = float(mounted_nonzero_rate)
        self.mounted_positive_rate = float(mounted_positive_rate)
        self.max_single_positive_rate = float(max_single_positive_rate)
        self.recommended_fsms = list(recommended_fsms)
        self.diagnosis_card = dict(diagnosis_card) if diagnosis_card is not None else None


class StrategyPoolCoverageError(RuntimeError):
    """Pre-flight Gate G4 (exit_code=2): legacy strategy triggers on < 50% of golden seeds (+/-3 bars)."""

    exit_code: int = 2

    def __init__(
        self,
        message: str,
        *,
        strategy_id: str = "",
        seed_hit_count: int = 0,
        total_seeds: int = 0,
        hit_rate: float = 0.0,
        per_seed_hits: Sequence[Mapping[str, Any]] = (),
        diagnosis_card: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.exit_code = 2
        self.strategy_id = str(strategy_id)
        self.seed_hit_count = int(seed_hit_count)
        self.total_seeds = int(total_seeds)
        self.hit_rate = float(hit_rate)
        self.per_seed_hits = [dict(x) for x in per_seed_hits]
        self.diagnosis_card = dict(diagnosis_card) if diagnosis_card is not None else None


def _slice_cache_prefix(cache: SeriesFeatureCache, end_n: int) -> SeriesFeatureCache:
    """Zero-copy causal prefix view `[0 : end_n)` preserving exact bar-0 ATR/SMA warmup."""
    n_cut = min(max(1, int(end_n)), int(cache.n))
    if n_cut >= int(cache.n):
        return cache
    return SeriesFeatureCache(
        open_ts=cache.open_ts[:n_cut],
        close_ts=cache.close_ts[:n_cut],
        o_rel=cache.o_rel[:n_cut],
        h_rel=cache.h_rel[:n_cut],
        l_rel=cache.l_rel[:n_cut],
        c_rel=cache.c_rel[:n_cut],
        c0=float(cache.c0),
        atr14=cache.atr14[:n_cut],
        atr60=cache.atr60[:n_cut],
        smas={p: arr[:n_cut] for p, arr in cache.smas.items()},
        symbol=str(cache.symbol),
        timeframe=str(cache.timeframe),
        tf_seconds=int(cache.tf_seconds),
        tick=float(cache.tick),
        tr=(cache.tr[:n_cut] if cache.tr is not None else None),
    )


def extract_sample_hand_ma_periods(
    doc: Mapping[str, Any],
    cache: SeriesFeatureCache | None = None,
    *,
    is_mt4: bool = False,
) -> dict[str, Any]:
    """Extract hand-drawn MA periods (`ma_segments[*].period` + `focus_ma_periods`, core `< 120`) and span bars."""
    from .sample_loader import _parse_epoch_ts

    all_periods_set: set[int] = set()
    segs = doc.get("ma_segments") or []
    seg_records: list[tuple[int | None, int | None, int | None, int]] = []
    if isinstance(segs, Sequence) and not isinstance(segs, (str, bytes)):
        for seg in segs:
            if not isinstance(seg, Mapping):
                continue
            per_raw = seg.get("period")
            per_i: int | None = None
            if per_raw not in (None, ""):
                try:
                    per_i = int(per_raw)
                    if per_i > 0:
                        all_periods_set.add(per_i)
                except (TypeError, ValueError):
                    per_i = None
            ts_s = _parse_epoch_ts(seg.get("start_time"), is_mt4=is_mt4)
            ts_e = _parse_epoch_ts(
                seg.get("pre_judgment_end_time") if seg.get("pre_judgment_end_time") not in (None, "") else seg.get("end_time"),
                is_mt4=is_mt4,
            )
            pts = seg.get("research_points") or seg.get("display_points") or []
            n_pts = len(pts) if isinstance(pts, Sequence) and not isinstance(pts, (str, bytes)) else 0
            if (ts_s is None or ts_e is None) and n_pts > 0:
                pt_ts = [
                    t
                    for t in (_parse_epoch_ts(pt.get("time"), is_mt4=is_mt4) for pt in pts if isinstance(pt, Mapping))
                    if t is not None
                ]
                if pt_ts:
                    if ts_s is None:
                        ts_s = min(pt_ts)
                    if ts_e is None:
                        ts_e = max(pt_ts)
            seg_records.append((per_i, ts_s, ts_e, n_pts))

    focus_raw = doc.get("focus_ma_periods") or []
    if isinstance(focus_raw, Sequence) and not isinstance(focus_raw, (str, bytes)):
        for p in focus_raw:
            try:
                pi = int(p)
                if pi > 0:
                    all_periods_set.add(pi)
            except (TypeError, ValueError):
                continue

    all_periods = sorted(all_periods_set)
    core_periods = [p for p in all_periods if p < 120]

    # Compute hand_span_bars over core (<120) segments (or all segments if none <120)
    core_segs = [r for r in seg_records if r[0] is None or r[0] < 120]
    use_segs = core_segs if core_segs else seg_records
    hand_span_bars: int | None = None
    if use_segs:
        if cache is not None and cache.n > 0:
            open_ts = cache.open_ts
            start_indices: list[int] = []
            end_indices: list[int] = []
            for _p, ts_s, ts_e, _np in use_segs:
                if ts_s is not None:
                    start_indices.append(min(max(0, int(np.searchsorted(open_ts, int(ts_s), side="right")) - 1), cache.n - 1))
                if ts_e is not None:
                    end_indices.append(min(max(0, int(np.searchsorted(open_ts, int(ts_e), side="right")) - 1), cache.n - 1))
            if start_indices and end_indices:
                hand_span_bars = max(0, int(max(end_indices) - min(start_indices)))
        if hand_span_bars is None:
            pt_counts = [r[3] for r in use_segs if r[3] > 0]
            if pt_counts:
                hand_span_bars = int(max(pt_counts))

    return {
        "core_periods": core_periods,
        "all_periods": all_periods,
        "fastest_core_period": (int(core_periods[0]) if core_periods else None),
        "hand_span_bars": hand_span_bars,
    }


def _render_preflight_diagnosis_md(diag: Mapping[str, Any]) -> str:
    """Render terminal Markdown summary for 《种子广角三层与状态机体检卡》 (physically zero PnL)."""
    fms_list = diag.get("locked_fms") or []
    fms_str = "-".join(str(x) for x in fms_list)
    win_bars = int(diag.get("trajectory_window_bars") or 0)
    near_bars = int(diag.get("trajectory_near_window_bars") or 0)
    tfs = diag.get("allowed_timeframes")
    tfs_str = ",".join(tfs) if isinstance(tfs, list) else str(tfs)
    mounted = diag.get("mounted_fsms") or []
    mounted_set = set(str(x) for x in mounted)
    fsm_mode = str(diag.get("fsm_mount_mode") or "explicit")
    pos_rate = float(diag.get("mounted_fsm_positive_rate", 0.0)) * 100.0
    max_single_pos = float(diag.get("mounted_fsm_max_single_positive_rate", 0.0)) * 100.0
    neg_rate = float(diag.get("mounted_fsm_negative_rate", 0.0)) * 100.0
    gates = diag.get("gates") or {}
    g1 = gates.get("G1_scale_align") or {}
    g2 = gates.get("G2_seed_self_recall") or {}
    g3 = gates.get("G3_fsm_activation") or {}
    g4 = gates.get("G4_strategy_pool_coverage") or {}

    lines = [
        f"=== 《种子广角三层与状态机体检卡》 ({diag.get('channel')} | task={diag.get('task_id')}) ===",
        f"- 尺标锁定：--fms {fms_str} (explicit={diag.get('fms_explicit')}) | 双尺度张量 84D(7x12) 远端 W={win_bars} 棒 / 近端 W_near={near_bars} 棒 | 扫描周期档：{tfs_str}",
        f"- 挂载状态机（mode={fsm_mode}）：{mounted if mounted else 'NONE'} | 正向激活率(>0)：{pos_rate:.1f}% (单机最高 {max_single_pos:.1f}% | 负向触发率 {neg_rate:.1f}%)",
        f"- 四锁状态：G1={g1.get('status')} | G2={g2.get('status')} | G3={g3.get('status')} | G4={g4.get('status', 'N/A')}",
        "",
        "[1] 黄金种子 7 通道 K-MA 双尺度特征与手绘跨度核对（100% 因果 <= t*，零盈亏）：",
        "| 种子ID | 品种周期 | 方向 | 手绘核心MA | 手绘跨度/W | t* K距快/中 | 回调K探快/中深 | 影线距慢垫 | 近端最大TR | 快线速(起/谷/现) | 快中距(起/谷/现) | 中慢廊(起/峰/现) | 慢线脊梁速(起/中/现/均) | 自召回距 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in diag.get("seeds") or []:
        g = s.get("wide_3layer_summary") or {}
        ma_str = ",".join(str(x) for x in (s.get("hand_ma_periods_core") or [])) or "无手绘MA"
        span_v = s.get("hand_span_bars")
        span_str = f"{span_v}/{win_bars}" if span_v is not None else f"-/{win_bars}"
        kfm_now = f"{g.get('k_to_fast_now', 0.0):+.2f}/{g.get('k_to_mid_now', 0.0):+.2f}"
        pull_km = f"{g.get('pull_min_k_to_fast', 0.0):+.2f}/{g.get('pull_min_k_to_mid', 0.0):+.2f}"
        wick_pad = f"{g.get('pull_min_wick_to_slow', 0.0):+.2f}"
        tr_max = f"{g.get('max_bar_tr_atr', 0.0):.2f}" if g.get("max_bar_tr_atr") is not None else "-"
        fv = f"{g.get('fast_vel_start', 0.0):+.2f}/{g.get('fast_vel_min', 0.0):+.2f}/{g.get('fast_vel_now', 0.0):+.2f}"
        fg = f"{g.get('fm_gap_start', 0.0):+.2f}/{g.get('fm_gap_min', 0.0):+.2f}/{g.get('fm_gap_now', 0.0):+.2f}"
        ms = f"{g.get('ms_corridor_start', 0.0):+.2f}/{g.get('ms_corridor_max', 0.0):+.2f}/{g.get('ms_corridor_now', 0.0):+.2f}"
        sp = (
            f"{g.get('slow_spine_start', 0.0):+.2f}/{g.get('slow_spine_mid', 0.0):+.2f}/"
            f"{g.get('slow_spine_now', 0.0):+.2f}/{g.get('slow_spine_mean', 0.0):+.2f}"
        )
        lines.append(
            f"| {s.get('anchor_id')} | {s.get('symbol')} {s.get('timeframe')} | {s.get('direction')} | "
            f"{ma_str} | {span_str} | {kfm_now} | {pull_km} | {wick_pad} | {tr_max} | "
            f"{fv} | {fg} | {ms} | {sp} | {float(s.get('self_recall_d_final', 0.0)):.6f} |"
        )

    env = diag.get("seed_phase_envelope") or {}
    lines.append("")
    if bool(env.get("active", False)):
        b = env.get("bounds") or {}
        lines.extend(
            [
                f"[1.5] 零魔数黄金样本簇相位包络锁（M={env.get('n_seeds')} 种子自动导出，种子100%通过={env.get('all_seeds_100pct_passed')}）：",
                f"  - (1a) t* K距快线下界 kf_t >= {b.get('kf_t', {}).get('bound', 0.0):+.3f} (种子区间 [{b.get('kf_t', {}).get('seed_min', 0.0):+.3f}, {b.get('kf_t', {}).get('seed_max', 0.0):+.3f}], 容差 {b.get('kf_t', {}).get('tolerance', 0.0):.3f})",
                f"  - (1b) t* K距中线下界 km_t >= {b.get('km_t', {}).get('bound', 0.0):+.3f} (种子区间 [{b.get('km_t', {}).get('seed_min', 0.0):+.3f}, {b.get('km_t', {}).get('seed_max', 0.0):+.3f}], 容差 {b.get('km_t', {}).get('tolerance', 0.0):.3f})",
                f"  - (2)  近端回踩进袋上界 pull_min_kf <= {b.get('pull_min_kf', {}).get('bound', 0.0):+.3f} (种子区间 [{b.get('pull_min_kf', {}).get('seed_min', 0.0):+.3f}, {b.get('pull_min_kf', {}).get('seed_max', 0.0):+.3f}], 容差 {b.get('pull_min_kf', {}).get('tolerance', 0.0):.3f})",
                f"  - (3)  近端慢线影线净空下界 min_wick_s >= {b.get('min_wick_s', {}).get('bound', 0.0):+.3f} (种子区间 [{b.get('min_wick_s', {}).get('seed_min', 0.0):+.3f}, {b.get('min_wick_s', {}).get('seed_max', 0.0):+.3f}], 容差 {b.get('min_wick_s', {}).get('tolerance', 0.0):.3f})",
                f"  - (4)  近端反异常巨针上界 max_bar_tr <= {b.get('max_bar_tr', {}).get('bound', 0.0):.3f} (种子区间 [{b.get('max_bar_tr', {}).get('seed_min', 0.0):+.3f}, {b.get('max_bar_tr', {}).get('seed_max', 0.0):+.3f}], 容差 {b.get('max_bar_tr', {}).get('tolerance', 0.0):.3f})",
            ]
        )
    else:
        lines.append(
            f"[1.5] 黄金样本簇相位包络锁：未启用（当前锚点数 M={env.get('n_seeds', len(diag.get('seeds') or []))} < 3，仅按距离排序）。"
        )

    lines.extend(
        [
            "",
            "[2] 全量冻结状态机（FSM_01~FSM_12）在黄金种子 t* 处正向/负向激活体检：",
            "| 状态机ID | 编号 | 中文名 | 正向激活(>0) | 负向触发(<0) | 均值 | 推荐(>=50%) | 已挂载 | 逐种子取值 |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for row in diag.get("all_fsms_probe") or []:
        vals_str = ", ".join(f"{k}:{v:+.1f}" for k, v in (row.get("values_by_seed") or {}).items())
        rec_s = "YES" if row.get("recommended_ge_50pct") else "-"
        mnt_s = "MOUNT" if str(row.get("fsm_id")) in mounted_set else "-"
        pos_c = int(row.get("positive_count", 0))
        neg_c = int(row.get("negative_count", 0))
        tot_s = int(row.get("total_seeds", 0))
        pos_r = float(row.get("positive_rate", 0.0)) * 100.0
        neg_r = float(row.get("negative_rate", 0.0)) * 100.0
        mean_v = float(row.get("mean_value", 0.0))
        lines.append(
            f"| {row.get('fsm_id')} | {row.get('fsm_code')} | {row.get('cn_name')} | "
            f"{pos_c}/{tot_s} ({pos_r:.0f}%) | {neg_c}/{tot_s} ({neg_r:.0f}%) | {mean_v:+.2f} | "
            f"{rec_s} | {mnt_s} | {vals_str} |"
        )

    rec_list = diag.get("recommended_fsms") or []
    lines.append(f"- 正向高激活冻结状态机建议清单（pos_rate>=50%）：{rec_list if rec_list else '无'}")
    if g4 and g4.get("status") not in (None, "N/A"):
        lines.append(
            f"- G4 老策略种子覆盖率：{g4.get('strategy_id')} 命中 {g4.get('seed_hit_count')}/{g4.get('total_seeds')} "
            f"({float(g4.get('hit_rate', 0.0)) * 100.0:.1f}%) | 状态={g4.get('status')}"
        )
        if g4.get("warning_message"):
            lines.append(f"  [G4 豁免告警] {g4.get('warning_message')}")
    return "\n".join(lines) + "\n"


def write_preflight_diagnosis_json(
    diagnosis: Mapping[str, Any],
    *,
    task_id: str,
    queues_dir: Path | str | None = None,
    out_dir: Path | str | None = None,
) -> Path | None:
    """Persist `seed_preflight_diagnosis.json` (physically zero PnL)."""
    assert_stage1_zero_pnl_and_veto(diagnosis)
    written: Path | None = None
    payload = json.dumps(dict(diagnosis), ensure_ascii=False, indent=2)
    if out_dir is not None:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        p_out = od / "seed_preflight_diagnosis.json"
        p_out.write_text(payload, encoding="utf-8")
        written = p_out
    # Diagnosis cards are NEVER written into research_queues/ (the Workbench enumerates *.json there as queues).
    if written is None:
        od = Path(out_dir) if out_dir is not None else (
            Path(_REPO_ROOT) / "runs" / "v60_phase3_sample_atlas" / str(task_id).strip()
        )
        od.mkdir(parents=True, exist_ok=True)
        written = od / "seed_preflight_diagnosis.json"
        written.write_text(payload, encoding="utf-8")
    return written


def run_preflight_gates(
    *,
    task_id: str,
    channel: str,
    anchors: Sequence[Mapping[str, Any]],
    locked_fms: tuple[int, int, int],
    fms_explicit: bool = True,
    force_fms: bool = False,
    mounted_fsms: Sequence[str] = (),
    allow_zero_fsm: bool = False,
    allowed_timeframes: Sequence[str] | None = None,
    all_timeframes: bool = False,
    strategy_adapter: Any | None = None,
    allow_low_seed_coverage: bool = False,
    fsm_mount_mode: str = "explicit",
    seed_phase_envelope: Mapping[str, Any] | None = None,
    all_fsms_probe_precomputed: tuple[list[dict[str, Any]], dict[str, list[float]]] | None = None,
) -> dict[str, Any]:
    """Execute SOP v3.3+ Code-Level Pre-flight Hard Locks G1~G4 and emit 《种子广角三层与状态机体检卡》.

    100% strictly causal (`<= t*`) and physically ZERO PnL.
    Raises `ScaleMismatchError` (G1), `SeedSelfRecallError` (G2), `FsmZeroActivationError` (G3),
    or `StrategyPoolCoverageError` (G4) — all carrying `exit_code = 2`.
    """
    from .strategy_native_distiller import (
        FSM_FEATURE_REGISTRY,
        _compute_causal_quantile_wide_distances,
        probe_all_fsms_on_anchors,
    )
    from .wide_context_features import (
        build_seed_phase_envelope,
        check_phase_envelope_pass,
        compute_phase_invariants,
        compute_positive_fsm_and_combined_distances,
        process_trajectory_distance,
        resolve_near_trajectory_window_bars,
        resolve_trajectory_window_bars,
    )

    fms_t = (int(locked_fms[0]), int(locked_fms[1]), int(locked_fms[2]))
    win_bars = int(resolve_trajectory_window_bars(fms_t))
    near_bars = int(resolve_near_trajectory_window_bars(fms_t))
    mounted_list = [str(fid) for fid in mounted_fsms if str(fid) in FSM_FEATURE_REGISTRY]
    k_seeds = len(anchors)
    if k_seeds == 0:
        raise ValueError("run_preflight_gates requires at least 1 golden anchor.")

    # Extract hand MA annotations, 7-channel K-MA dual-scale summaries & phase invariants per seed
    seed_rows: list[dict[str, Any]] = []
    hand_ma_summary: list[dict[str, Any]] = []
    anchor_trajs_84: list[np.ndarray] = []
    seed_invs_for_env: list[dict[str, float]] = []
    all_have_full_invs = True

    for ga in anchors:
        aid = str(ga.get("anchor_id") or "seed")
        doc = ga.get("doc") or {}
        sc = ga.get("cache")
        a_idx_hand = int(ga.get("anchor_idx", 0))
        sc_hand = _slice_cache_prefix(sc, a_idx_hand + 1) if (sc is not None and 0 <= a_idx_hand < sc.n) else sc
        is_mt4 = bool(ga.get("is_mt4", False))
        hand_info = extract_sample_hand_ma_periods(doc, sc_hand, is_mt4=is_mt4)
        x18 = np.asarray(ga["features_18"], dtype=np.float64).reshape(18)
        raw_t = ga.get("trajectory_84") if ga.get("trajectory_84") is not None else ga.get("trajectory_32")
        t84 = np.asarray(raw_t, dtype=np.float64).reshape(84)
        anchor_trajs_84.append(t84)
        mat = t84.reshape(7, 12)

        pinv_raw = ga.get("phase_invariants")
        if isinstance(pinv_raw, Mapping) and all(
            k in pinv_raw for k in ("kf_t", "km_t", "pull_min_kf", "min_wick_s", "max_bar_tr")
        ):
            pinv = {str(k): float(v) for k, v in pinv_raw.items()}
            if "pull_min_km" not in pinv:
                pinv["pull_min_km"] = float(np.min(mat[1, 4:11]))
            seed_invs_for_env.append(pinv)
        elif sc_hand is not None and 0 <= a_idx_hand < sc_hand.n:
            pinv = compute_phase_invariants(sc_hand, a_idx_hand, int(ga.get("sgn", 1)), fms_t)
            seed_invs_for_env.append(pinv)
        else:
            all_have_full_invs = False
            pinv = {
                "kf_t": float(mat[0, 11]),
                "km_t": float(mat[1, 11]),
                "pull_min_kf": float(np.min(mat[0, 4:11])),
                "pull_min_km": float(np.min(mat[1, 4:11])),
                "min_wick_s": float(np.min(mat[2, 4:12])),
                "max_bar_tr": None,  # type: ignore[dict-item]
            }

        wide_3layer = {
            "k_to_fast_now": round(float(pinv["kf_t"]), 4),
            "k_to_mid_now": round(float(pinv["km_t"]), 4),
            "pull_min_k_to_fast": round(float(pinv["pull_min_kf"]), 4),
            "pull_min_k_to_mid": round(float(pinv["pull_min_km"]), 4),
            "pull_min_wick_to_slow": round(float(pinv["min_wick_s"]), 4),
            "max_bar_tr_atr": (round(float(pinv["max_bar_tr"]), 4) if pinv.get("max_bar_tr") is not None else None),
            "fast_vel_start": round(float(mat[3, 0]), 4),
            "fast_vel_min": round(float(np.min(mat[3])), 4),
            "fast_vel_prev": round(float(mat[3, 10]), 4),
            "fast_vel_now": round(float(mat[3, 11]), 4),
            "fm_gap_start": round(float(mat[4, 0]), 4),
            "fm_gap_min": round(float(np.min(mat[4])), 4),
            "fm_gap_now": round(float(mat[4, 11]), 4),
            "ms_corridor_start": round(float(mat[5, 0]), 4),
            "ms_corridor_max": round(float(np.max(mat[5])), 4),
            "ms_corridor_now": round(float(mat[5, 11]), 4),
            "slow_spine_start": round(float(mat[6, 0]), 4),
            "slow_spine_mid": round(float(mat[6, 4]), 4),
            "slow_spine_now": round(float(mat[6, 11]), 4),
            "slow_spine_min": round(float(np.min(mat[6])), 4),
            "slow_spine_mean": round(float(np.mean(mat[6])), 4),
            "f1_slope_now": round(float(x18[0]), 4),
            "f2_curv_now": round(float(x18[1]), 4),
            "f3_fm_gap_now": round(float(x18[2]), 4),
            "f5_fan_order": round(float(x18[4]), 4),
            "f13_htf1_align": round(float(x18[12]), 4),
            "f14_htf2_align": round(float(x18[13]), 4),
            "f15_ma_wall_atr": round(float(x18[14]), 4),
            "f16_swing_wall_atr": round(float(x18[15]), 4),
        }
        hand_ma_summary.append(
            {
                "anchor_id": aid,
                "core_periods": list(hand_info["core_periods"]),
                "all_periods": list(hand_info["all_periods"]),
                "fastest_core_period": hand_info["fastest_core_period"],
                "hand_span_bars": hand_info["hand_span_bars"],
                "window_bars": win_bars,
            }
        )
        seed_rows.append(
            {
                "anchor_id": aid,
                "symbol": str(ga.get("symbol") or ""),
                "timeframe": str(ga.get("timeframe") or ""),
                "direction": "long" if int(ga.get("sgn", 1)) > 0 else "short",
                "anchor_idx": int(ga.get("anchor_idx", 0)),
                "t_star": int(ga.get("t_star", 0)),
                "anchor_mode": str(ga.get("anchor_mode") or "confirmed"),
                "hand_ma_periods_core": list(hand_info["core_periods"]),
                "hand_ma_periods_all": list(hand_info["all_periods"]),
                "hand_span_bars": hand_info["hand_span_bars"],
                "window_bars": win_bars,
                "wide_3layer_summary": wide_3layer,
                "self_recall_d_final": 0.0,
                "mounted_fsm_values": {},
            }
        )

    # Resolve / build adaptive Seed Cluster Phase Envelope (asserts 100% golden seeds pass!)
    if seed_phase_envelope is not None and len(seed_phase_envelope) > 0:
        resolved_envelope = dict(seed_phase_envelope)
        if bool(resolved_envelope.get("active", False)) and all_have_full_invs and len(seed_invs_for_env) == k_seeds:
            for idx_s, inv_s in enumerate(seed_invs_for_env):
                assert check_phase_envelope_pass(inv_s, resolved_envelope), (
                    f"Golden seed #{idx_s} failed supplied adaptive phase envelope!"
                )
    elif all_have_full_invs and len(seed_invs_for_env) == k_seeds:
        resolved_envelope = build_seed_phase_envelope(seed_invs_for_env)
    else:
        resolved_envelope = build_seed_phase_envelope([])

    # Probe ALL registered frozen FSMs on every anchor strictly causally (<= anchor_idx)
    if all_fsms_probe_precomputed is not None:
        all_fsms_probe = [dict(r) for r in all_fsms_probe_precomputed[0]]
        probe_matrix_by_fsm = {k: list(v) for k, v in all_fsms_probe_precomputed[1].items()}
    else:
        all_fsms_probe, probe_matrix_by_fsm = probe_all_fsms_on_anchors(anchors, fms_t)

    mounted_set = set(mounted_list)
    for row in all_fsms_probe:
        row["auto_selected"] = bool(str(row.get("fsm_id")) in mounted_set)

    recommended_fsms = [
        str(r["fsm_id"])
        for r in sorted(
            (r for r in all_fsms_probe if r.get("recommended_ge_50pct")),
            key=lambda r: (-float(r["positive_rate"]), -float(r.get("mean_value", 0.0)), str(r["fsm_code"])),
        )
    ]

    # Pre-assemble base diagnosis card so even gate failures attach full diagnostic telemetry
    if mounted_list:
        F_A = np.vstack(
            [
                np.asarray(ga.get("fsm_vec", np.zeros(len(mounted_list), dtype=np.float64)), dtype=np.float64).reshape(
                    len(mounted_list)
                )
                for ga in anchors
            ]
        )
        mounted_pos_rate = float(np.mean(F_A > 1e-9))
        mounted_neg_rate = float(np.mean(F_A < -1e-9))
        mounted_nz_rate = float(np.mean(np.abs(F_A) > 1e-9))
        per_fsm_pos_rates = [float(np.mean(F_A[:, j] > 1e-9)) for j in range(F_A.shape[1])]
        max_single_pos_rate = float(max(per_fsm_pos_rates)) if per_fsm_pos_rates else 0.0
    else:
        F_A = np.zeros((k_seeds, 0), dtype=np.float64)
        mounted_pos_rate = 0.0
        mounted_neg_rate = 0.0
        mounted_nz_rate = 0.0
        max_single_pos_rate = 0.0

    for s_i, row in enumerate(seed_rows):
        row["mounted_fsm_values"] = {
            fid: round(float(F_A[s_i, f_j]), 4) for f_j, fid in enumerate(mounted_list)
        }

    diag: dict[str, Any] = {
        "schema": "sop_v33_seed_preflight_diagnosis_v2",
        "task_id": str(task_id),
        "channel": str(channel),
        "locked_fms": list(fms_t),
        "fms_explicit": bool(fms_explicit),
        "trajectory_dim": 84,
        "trajectory_shape": [7, 12],
        "trajectory_window_bars": win_bars,
        "trajectory_near_window_bars": near_bars,
        "allowed_timeframes": (list(allowed_timeframes) if allowed_timeframes is not None else "ALL"),
        "all_timeframes_flag": bool(all_timeframes),
        "fsm_mount_mode": str(fsm_mount_mode),
        "mounted_fsms": list(mounted_list),
        "mounted_fsm_positive_rate": round(mounted_pos_rate, 4),
        "mounted_fsm_max_single_positive_rate": round(max_single_pos_rate, 4),
        "mounted_fsm_negative_rate": round(mounted_neg_rate, 4),
        "mounted_fsm_nonzero_rate": round(mounted_nz_rate, 4),
        "recommended_fsms": recommended_fsms,
        "seed_phase_envelope": resolved_envelope,
        "gates": {},
        "seeds": seed_rows,
        "all_fsms_probe": all_fsms_probe,
        "zero_pnl_verified": True,
    }

    # ---------------- Gate G1: Hand-drawn MA Scale Alignment Lock ----------------
    annotated = [h for h in hand_ma_summary if len(h["core_periods"]) > 0]
    missed_fastest = [
        h for h in annotated if h["fastest_core_period"] is not None and int(h["fastest_core_period"]) not in set(fms_t)
    ]
    miss_ratio = float(len(missed_fastest)) / float(len(annotated)) if annotated else 0.0
    g1_detail = {
        "status": "PASS",
        "fms_explicit": bool(fms_explicit),
        "force_fms": bool(force_fms),
        "n_annotated_seeds": len(annotated),
        "n_missed_fastest": len(missed_fastest),
        "missed_fastest_ratio": round(miss_ratio, 4),
        "hand_ma_summary": hand_ma_summary,
    }
    if (not force_fms) and len(annotated) > 0 and ((not fms_explicit) or (miss_ratio >= 0.50 - 1e-12)):
        g1_detail["status"] = "BLOCKED"
        diag["gates"]["G1_scale_align"] = g1_detail
        diag["terminal_summary_md"] = _render_preflight_diagnosis_md(diag)
        detail_lines = "; ".join(
            f"{h['anchor_id']}(core_MA={h['core_periods']}, hand_span={h['hand_span_bars']} vs W={h['window_bars']})"
            for h in hand_ma_summary
        )
        reason_s = (
            "未显式指定 --fms（走了默认尺标）"
            if not fms_explicit
            else f"所传 --fms {'-'.join(str(x) for x in fms_t)} 漏掉了 {len(missed_fastest)}/{len(annotated)} "
            f"({miss_ratio * 100.0:.0f}% >= 50%) 手绘样本的最快核心关注均线"
        )
        raise ScaleMismatchError(
            f"[G1 ScaleMismatchError exit_code=2] {reason_s}。各样本手绘均线与跨度：{detail_lines}。"
            f"请显式传入匹配的 --fms（如 --fms 10-20-35）；若确认刻意跨尺标检索请加 --force-fms。",
            locked_fms=fms_t,
            fms_explicit=fms_explicit,
            hand_ma_summary=hand_ma_summary,
            diagnosis_card=diag,
        )
    if force_fms and len(annotated) > 0 and ((not fms_explicit) or (miss_ratio >= 0.50 - 1e-12)):
        g1_detail["status"] = "EXEMPTED_FORCE_FMS"
    diag["gates"]["G1_scale_align"] = g1_detail

    # ---------------- Gate G2: 100% Seed Self-Recall Hard Assertion ----------------
    A18 = np.vstack([np.asarray(ga["features_18"], dtype=np.float64).reshape(18) for ga in anchors])
    close_ts_A = np.array([int(ga.get("anchor_close_ts") or ga.get("t_star") or (i + 1)) for i, ga in enumerate(anchors)], dtype=np.int64)
    failed_seeds: list[dict[str, Any]] = []

    if not np.all(np.isfinite(A18)):
        for idx_s in range(k_seeds):
            if not np.all(np.isfinite(A18[idx_s])):
                failed_seeds.append({"anchor_id": seed_rows[idx_s]["anchor_id"], "reason": "non_finite_features_18"})
    if not all(np.all(np.isfinite(t)) for t in anchor_trajs_84):
        for idx_s in range(k_seeds):
            if not np.all(np.isfinite(anchor_trajs_84[idx_s])):
                failed_seeds.append({"anchor_id": seed_rows[idx_s]["anchor_id"], "reason": "non_finite_trajectory_84"})
    if mounted_list and not np.all(np.isfinite(F_A)):
        for idx_s in range(k_seeds):
            if not np.all(np.isfinite(F_A[idx_s])):
                failed_seeds.append({"anchor_id": seed_rows[idx_s]["anchor_id"], "reason": "non_finite_fsm_vec"})

    if not failed_seeds:
        d_wide_self = _compute_causal_quantile_wide_distances(A18, A18, close_ts_A)
        d_traj_self = np.empty((k_seeds, k_seeds), dtype=np.float64)
        for idx_s in range(k_seeds):
            for idx_m in range(k_seeds):
                d_traj_self[idx_s, idx_m] = float(
                    process_trajectory_distance(
                        anchor_trajs_84[idx_s], anchor_trajs_84[idx_m], allow_elastic_band1=True
                    )
                )
        d_fin_self, _, _ = compute_positive_fsm_and_combined_distances(
            d_traj_self, d_wide_self, F_A, F_A, consensus_lock=False
        )
        # Diagnostic only: self distance under the production consensus-locked metric (structural residual of seeds
        # that miss a consensus-positive FSM dim). Hard block still uses the independent metric above.
        d_fin_self_cons, _, _ = compute_positive_fsm_and_combined_distances(
            d_traj_self, d_wide_self, F_A, F_A, consensus_lock=True
        )
        max_cons_self = 0.0
        for idx_s in range(k_seeds):
            cons_self = float(d_fin_self_cons[idx_s, idx_s])
            seed_rows[idx_s]["self_recall_d_final_consensus"] = round(cons_self, 9)
            max_cons_self = max(max_cons_self, cons_self)
        for idx_s in range(k_seeds):
            min_d = float(np.min(d_fin_self[idx_s]))
            seed_rows[idx_s]["self_recall_d_final"] = round(min_d, 9)
            if not np.isfinite(min_d) or min_d >= 1e-9:
                failed_seeds.append(
                    {
                        "anchor_id": seed_rows[idx_s]["anchor_id"],
                        "reason": "self_distance_nonzero",
                        "d_final": min_d,
                    }
                )

    g2_detail = {
        "status": "PASS" if not failed_seeds else "BLOCKED",
        "n_seeds_checked": k_seeds,
        "n_passed": k_seeds - len(failed_seeds),
        "failed_seeds": failed_seeds,
    }
    if k_seeds > 0 and "max_cons_self" in locals():
        g2_detail["max_consensus_self_d_final"] = round(float(max_cons_self), 9)
        if max_cons_self > 0.05:
            g2_detail["consensus_heterogeneity_warning"] = (
                f"共识锁下种子自距最大 {max_cons_self:.4f} > 0.05：种子簇状态机正向维存在分歧"
            )
    diag["gates"]["G2_seed_self_recall"] = g2_detail
    if failed_seeds:
        diag["terminal_summary_md"] = _render_preflight_diagnosis_md(diag)
        raise SeedSelfRecallError(
            f"[G2 SeedSelfRecallError exit_code=2] 黄金样本自召回硬断言失败：{failed_seeds}",
            failed_seeds=failed_seeds,
            diagnosis_card=diag,
        )

    # ---------------- Gate G3: Positive-Only FSM Activation Fuse (val > 0, rejects -1.0 freeloading) ----------------
    g3_detail: dict[str, Any] = {
        "status": "PASS",
        "fsm_mount_mode": str(fsm_mount_mode),
        "mounted_fsms": list(mounted_list),
        "mounted_positive_rate": round(mounted_pos_rate, 4),
        "mounted_max_single_positive_rate": round(max_single_pos_rate, 4),
        "mounted_negative_rate": round(mounted_neg_rate, 4),
        "mounted_nonzero_rate": round(mounted_nz_rate, 4),
        "min_required_positive_rate": 0.25,
        "min_required_single_positive_rate": 0.50,
        "allow_zero_fsm": bool(allow_zero_fsm),
        "recommended_fsms": recommended_fsms,
    }
    if len(mounted_list) == 0:
        if str(fsm_mount_mode) == "auto_positive":
            if not allow_zero_fsm:
                g3_detail["status"] = "BLOCKED"
                diag["gates"]["G3_fsm_activation"] = g3_detail
                diag["terminal_summary_md"] = _render_preflight_diagnosis_md(diag)
                raise FsmZeroActivationError(
                    f"[G3 FsmZeroActivationError exit_code=2] 自动正向挂载模式下，12 个冻结状态机在当前 {k_seeds} 个黄金样本上"
                    f"均未达到 >= 50% 正向激活率（val > 0），无可用正向结构锁（严禁将 -1.0 负向退化态充当正向特征）。"
                    f"如确认仅按 84D K-MA 轨迹 + 18D 广角检索，请显式传 --allow-zero-fsm 或 --fsm-preset none。\n"
                    f"{diag['terminal_summary_md']}",
                    mounted_fsms=mounted_list,
                    mounted_nonzero_rate=mounted_nz_rate,
                    mounted_positive_rate=mounted_pos_rate,
                    max_single_positive_rate=max_single_pos_rate,
                    recommended_fsms=recommended_fsms,
                    diagnosis_card=diag,
                )
            g3_detail["status"] = "EXEMPTED_ALLOW_ZERO_FSM"
        else:
            g3_detail["status"] = "NO_FSM_MOUNTED"
    else:
        g3_failed = (mounted_pos_rate < 0.25 - 1e-12) or (max_single_pos_rate < 0.50 - 1e-12)
        if (not allow_zero_fsm) and g3_failed:
            g3_detail["status"] = "BLOCKED"
            diag["gates"]["G3_fsm_activation"] = g3_detail
            diag["terminal_summary_md"] = _render_preflight_diagnosis_md(diag)
            raise FsmZeroActivationError(
                f"[G3 FsmZeroActivationError exit_code=2] 当前挂载状态机 {mounted_list} 在 {k_seeds} 个黄金样本上的"
                f"正向激活率(>0)仅 {mounted_pos_rate * 100.0:.1f}% (需 >= 25%)、单机最高正向率仅 {max_single_pos_rate * 100.0:.1f}% (需 >= 50%)，"
                f"负向触发率(<0)={mounted_neg_rate * 100.0:.1f}%（严禁把 -1.0 护栏/退化态当正向激活！）。"
                f"当前种子正向高激活 (>=50%) 状态机建议清单：{recommended_fsms}。"
                f"请改用默认自动正向挂载、通过 --mount-regimes 指定正向状态机，或用 --fsm-preset none（豁免请加 --allow-zero-fsm）。\n"
                f"{diag['terminal_summary_md']}",
                mounted_fsms=mounted_list,
                mounted_nonzero_rate=mounted_nz_rate,
                mounted_positive_rate=mounted_pos_rate,
                max_single_positive_rate=max_single_pos_rate,
                recommended_fsms=recommended_fsms,
                diagnosis_card=diag,
            )
        elif allow_zero_fsm and g3_failed:
            g3_detail["status"] = "EXEMPTED_ALLOW_ZERO_FSM"
    diag["gates"]["G3_fsm_activation"] = g3_detail

    # ---------------- Gate G4: Legacy Strategy Seed Coverage Pre-check (distill-strategy only) ----------------
    if strategy_adapter is not None:
        per_seed_hits: list[dict[str, Any]] = []
        hit_cnt = 0
        for ga in anchors:
            aid = str(ga.get("anchor_id") or "seed")
            sc = ga.get("cache")
            a_idx = int(ga.get("anchor_idx", 0))
            a_sgn = int(ga.get("sgn", 1))
            is_mt4 = bool(ga.get("is_mt4", False))
            raw_sym = str(ga.get("symbol") or (sc.symbol if sc is not None else ""))
            norm_sym = raw_sym.upper() if is_mt4 else _normalize_domestic_sym(raw_sym)
            tf_s = str(ga.get("timeframe") or (sc.timeframe if sc is not None else ""))
            matched_offsets: list[int] = []
            if sc is not None and 0 <= a_idx < sc.n:
                sc_cov = _slice_cache_prefix(sc, min(sc.n, a_idx + 4))
                emitted = strategy_adapter.emit_signals(norm_sym, tf_s, sc_cov)
                for b_i, s_i, _sl in emitted:
                    if int(s_i) == a_sgn and abs(int(b_i) - a_idx) <= 3:
                        matched_offsets.append(int(b_i) - a_idx)
            is_hit = len(matched_offsets) > 0
            if is_hit:
                hit_cnt += 1
            per_seed_hits.append(
                {
                    "anchor_id": aid,
                    "symbol": norm_sym,
                    "timeframe": tf_s,
                    "anchor_idx": a_idx,
                    "hit_within_pm3": is_hit,
                    "matched_offsets": sorted(set(matched_offsets)),
                }
            )
        hit_rate = float(hit_cnt) / float(max(1, k_seeds))
        g4_msg = (
            f"老策略 {strategy_adapter.strategy_id} 仅在 {hit_cnt}/{k_seeds} 个黄金样本(±3棒)处触发，"
            f"其候选池天然缺失该图形！请先跑 stage1-align 全市场裸扫完成眼机对齐；"
            f"若确需在残缺老策略池内强找近似单，请显式加 --allow-low-seed-coverage"
        )
        g4_detail: dict[str, Any] = {
            "status": "PASS",
            "strategy_id": str(strategy_adapter.strategy_id),
            "seed_hit_count": hit_cnt,
            "total_seeds": k_seeds,
            "hit_rate": round(hit_rate, 4),
            "min_required_rate": 0.50,
            "per_seed_hits": per_seed_hits,
            "warning_exempted": False,
            "warning_message": "",
        }
        if hit_rate < 0.50 - 1e-12:
            if not allow_low_seed_coverage:
                g4_detail["status"] = "BLOCKED"
                diag["gates"]["G4_strategy_pool_coverage"] = g4_detail
                diag["terminal_summary_md"] = _render_preflight_diagnosis_md(diag)
                raise StrategyPoolCoverageError(
                    f"[G4 StrategyPoolCoverageError exit_code=2] {g4_msg}",
                    strategy_id=str(strategy_adapter.strategy_id),
                    seed_hit_count=hit_cnt,
                    total_seeds=k_seeds,
                    hit_rate=hit_rate,
                    per_seed_hits=per_seed_hits,
                    diagnosis_card=diag,
                )
            g4_detail["status"] = "EXEMPTED_LOW_COVERAGE_WARNING"
            g4_detail["warning_exempted"] = True
            g4_detail["warning_message"] = g4_msg
        diag["gates"]["G4_strategy_pool_coverage"] = g4_detail
    else:
        diag["gates"]["G4_strategy_pool_coverage"] = {"status": "N/A"}

    diag["terminal_summary_md"] = _render_preflight_diagnosis_md(diag)
    assert_stage1_zero_pnl_and_veto(diag, text_report=diag["terminal_summary_md"])
    return diag


def normalize_stage1_signal_label(raw_label: Any) -> str:
    """Normalize ZPJ Stage 1 judgment labels (`会做`/`would_take`, `会跳过`/`would_skip`, `拿不准`/`unsure`)."""
    if raw_label is None:
        return "unlabeled"
    s = str(raw_label).strip().lower()
    if not s:
        return "unlabeled"
    return _LABEL_CANONICAL_MAP.get(s, _LABEL_CANONICAL_MAP.get(str(raw_label).strip(), "unlabeled"))


def assert_stage1_zero_pnl_and_veto(payload: Any, *, text_report: str | None = None) -> None:
    """Recursively verify Stage 1 JSON payloads & text contain 0 PnL keys/values/R-multiples and 0 veto phrases (P-14)."""
    bad_keys: list[str] = []
    bad_phrases: list[str] = []

    def _scan_text(text: str, path: str) -> None:
        for ph in STAGE1_FORBIDDEN_VETO_PHRASES:
            if ph in text:
                bad_phrases.append(f"{path}:'{ph}'")
        for pnl_tok in STAGE1_FORBIDDEN_PNL_TEXT_TOKENS:
            if pnl_tok in text:
                bad_phrases.append(f"{path}_pnl:'{pnl_tok}'")
        low = text.lower()
        for asc_tok in STAGE1_FORBIDDEN_PNL_ASCII_TOKENS:
            if asc_tok in low:
                bad_phrases.append(f"{path}_pnl:'{asc_tok}'")
        m_r = STAGE1_FORBIDDEN_R_MULTIPLE_RE.search(text)
        if m_r is not None:
            bad_phrases.append(f"{path}_r_mult:'{m_r.group(0)}'")

    def _walk(node: Any, path: str) -> None:
        if isinstance(node, Mapping):
            for k, v in node.items():
                ks = str(k).strip().lower()
                if ks in STAGE1_FORBIDDEN_PNL_KEYS or any(sub in ks for sub in STAGE1_FORBIDDEN_KEY_SUBSTRINGS):
                    bad_keys.append(f"{path}.{k}")
                _walk(v, f"{path}.{k}")
        elif isinstance(node, (list, tuple)):
            for i, item in enumerate(node):
                _walk(item, f"{path}[{i}]")
        elif isinstance(node, str):
            _scan_text(node, path)

    _walk(payload, "$")
    if text_report is not None:
        _scan_text(text_report, "$text_report")

    if bad_keys or bad_phrases:
        raise Stage1ZeroPnlViolationError(
            f"Stage 1 Zero-PnL Zone violation! forbidden_keys={bad_keys[:10]} forbidden_phrases={bad_phrases[:10]}"
        )


def compute_alignment_session_hash(
    *,
    task_id: str,
    channel: str,
    seed_anchor: Mapping[str, Any],
    signals: Sequence[Mapping[str, Any]],
) -> str:
    """Compute deterministic SHA256 session hash binding Stage 1 queue to Stage 2 approval receipt."""
    canonical = {
        "schema": STAGE1_QUEUE_SCHEMA,
        "task_id": task_id,
        "channel": channel,
        "seed_anchor": dict(seed_anchor),
        "signals": list(signals),
    }
    blob = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def verify_stage2_approval_receipt(
    receipt: Mapping[str, Any] | Path | str | None,
    *,
    expected_session_hash: str | None = None,
    review_queue: Mapping[str, Any] | Path | str | None = None,
    expected_channel: str | None = None,
    expected_task_id: str | None = None,
) -> dict[str, Any]:
    """Hard gate verifying ZPJ Stage 1 visual alignment approval receipt before Stage 2 PnL runs."""
    def _is_diag_tier(obj: Any) -> bool:
        if not isinstance(obj, Mapping):
            return False
        tier = obj.get("queue_tier")
        if tier is not None and str(tier).strip() not in ("", "FORMAL"):
            return True
        return False

    if review_queue is not None:
        if isinstance(review_queue, (Path, str)):
            qp = Path(review_queue)
            if not qp.is_file():
                raise Stage2ApprovalRequiredError(f"Stage 2 blocked: review queue file not found: {qp}", reason="stale_or_missing_queue", mode_c_recommended=False)
            try:
                q = json.loads(qp.read_text(encoding="utf-8"))
            except Exception as exc:
                raise Stage2ApprovalRequiredError(f"Stage 2 blocked: invalid review queue JSON: {exc}", reason="stale_or_missing_queue", mode_c_recommended=False) from exc
        else:
            q = review_queue
        if isinstance(q, Mapping):
            q_parts = [q, q.get("funnel"), q.get("seed_anchor"), *(s for s in (q.get("signals") or []) if isinstance(s, Mapping))]
            if (any(_is_diag_tier(part) for part in q_parts)
                    or str(q.get("task_id") or "").endswith("_diagnostic")
                    or str(q.get("queue_id") or "").endswith("_diagnostic_alignment_queue")):
                raise Stage2ApprovalRequiredError("Diagnostic queue cannot unlock Stage 2", reason="diagnostic_unqualified", mode_c_recommended=False)
    if receipt is None:
        raise Stage2ApprovalRequiredError(
            "Stage 2 blocked: missing Stage 1 visual alignment approval receipt (--approval-receipt).",
            reason="missing_receipt",
            mode_c_recommended=False,
            task_id=expected_task_id,
            expected_session_hash=expected_session_hash,
        )

    raw_doc: Any
    if isinstance(receipt, (Path, str)):
        p = Path(receipt)
        if not p.is_file():
            raise Stage2ApprovalRequiredError(
                f"Stage 2 blocked: approval receipt file not found: {p}",
                reason="receipt_file_not_found",
                mode_c_recommended=False,
                task_id=expected_task_id,
                expected_session_hash=expected_session_hash,
            )
        try:
            raw_doc = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:
            raise Stage2ApprovalRequiredError(
                f"Stage 2 blocked: failed to parse approval receipt JSON {p}: {exc}",
                reason="invalid_receipt_json",
                mode_c_recommended=False,
                task_id=expected_task_id,
                expected_session_hash=expected_session_hash,
            ) from exc
    elif isinstance(receipt, Mapping):
        raw_doc = dict(receipt)
    else:
        raise Stage2ApprovalRequiredError(
            f"Stage 2 blocked: unsupported approval receipt type {type(receipt).__name__}",
            reason="invalid_receipt_type",
            mode_c_recommended=False,
        )

    if not isinstance(raw_doc, Mapping):
        raise Stage2ApprovalRequiredError(
            "Stage 2 blocked: approval receipt must be a JSON object.",
            reason="invalid_receipt_structure",
            mode_c_recommended=False,
        )

    approved = raw_doc.get("approved_for_stage2")
    task_id = str(raw_doc.get("task_id") or "")
    rec_hash = str(raw_doc.get("alignment_session_hash") or "").strip()
    if _is_diag_tier(raw_doc) or task_id.endswith("_diagnostic"):
        raise Stage2ApprovalRequiredError("Diagnostic receipt cannot unlock Stage 2", reason="diagnostic_unqualified", mode_c_recommended=False)

    if approved is False:
        raise Stage2ApprovalRequiredError(
            "Stage 2 physically blocked: ZPJ rejected Stage 1 alignment (approved_for_stage2=False). "
            "Route to Mode C pure-geometry blind-spot audit; NEVER compute fake-twin PnL.",
            reason="rejected_route_to_mode_c",
            mode_c_recommended=True,
            task_id=task_id or expected_task_id,
            expected_session_hash=expected_session_hash or rec_hash,
        )
    if approved is not True:
        raise Stage2ApprovalRequiredError(
            f"Stage 2 blocked: approval receipt requires approved_for_stage2 == True, got {approved!r}.",
            reason="not_approved",
            mode_c_recommended=False,
            task_id=task_id or expected_task_id,
            expected_session_hash=expected_session_hash,
        )
    if not rec_hash:
        raise Stage2ApprovalRequiredError(
            "Stage 2 blocked: approval receipt missing non-empty alignment_session_hash.",
            reason="missing_session_hash",
            mode_c_recommended=False,
            task_id=task_id or expected_task_id,
            expected_session_hash=expected_session_hash,
        )
    if isinstance(review_queue, (str, Path)) and Path(review_queue).is_file():
        review_queue = json.loads(Path(review_queue).read_text(encoding="utf-8"))
    if not isinstance(review_queue, Mapping) or review_queue.get("schema") != STAGE1_QUEUE_SCHEMA:
        raise Stage2ApprovalRequiredError("Stage 2 requires a rescanned current-version review queue.",
                                         reason="stale_or_missing_queue")
    channel = review_queue.get("channel")
    if (task_id != review_queue.get("task_id") or channel not in ("sample_atlas", "strategy_distill")
            or (expected_channel and channel != expected_channel)
            or review_queue.get("scan_status") == "NATIVE_NOISE_CONTRAST"):
        raise Stage2ApprovalRequiredError("Review queue task or channel mismatch.", reason="queue_mismatch")
    digest = compute_alignment_session_hash(task_id=task_id, channel=channel,
                                            seed_anchor=review_queue["seed_anchor"], signals=review_queue["signals"])
    if digest != rec_hash or digest != review_queue.get("alignment_session_hash"):
        raise Stage2ApprovalRequiredError("Approval does not match reviewed queue contents.", reason="session_hash_mismatch")
    if expected_session_hash is not None and rec_hash != str(expected_session_hash).strip():
        raise Stage2ApprovalRequiredError(
            f"Stage 2 blocked: alignment_session_hash mismatch (got {rec_hash[:12]}, expected {str(expected_session_hash)[:12]}).",
            reason="session_hash_mismatch",
            mode_c_recommended=False,
            task_id=task_id or expected_task_id,
            expected_session_hash=expected_session_hash,
        )
    if expected_task_id is not None and task_id and task_id != str(expected_task_id):
        raise Stage2ApprovalRequiredError(
            f"Stage 2 blocked: task_id mismatch (got {task_id!r}, expected {expected_task_id!r}).",
            reason="task_id_mismatch",
            mode_c_recommended=False,
            task_id=task_id,
            expected_session_hash=expected_session_hash,
        )

    raw_labels = raw_doc.get("signal_labels") or {}
    norm_labels: dict[str, str] = {}
    if isinstance(raw_labels, Mapping):
        for sid, lbl in raw_labels.items():
            norm_labels[str(sid)] = normalize_stage1_signal_label(lbl)

    return {
        "review_queue": review_queue,
        "task_id": task_id or str(expected_task_id or ""),
        "alignment_session_hash": rec_hash,
        "approved_for_stage2": True,
        "signal_labels": norm_labels,
        "raw_signal_labels": dict(raw_labels) if isinstance(raw_labels, Mapping) else {},
        "reviewer_note": str(raw_doc.get("reviewer_note") or ""),
    }


def build_stage1_alignment_queue_doc(
    *,
    task_id: str,
    channel: str,
    title: str,
    note: str,
    seed_anchor: Mapping[str, Any],
    funnel: Mapping[str, Any],
    scan_status: str,
    signals: Sequence[Mapping[str, Any]],
    cross_scale_appendix: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Build Workbench-compatible Stage 1 alignment queue JSON and enforce zero-PnL/zero-veto guard."""
    if channel not in ("sample_atlas", "strategy_distill"):
        raise ValueError(f"Unsupported channel: {channel!r}")
    import subprocess
    try:
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=Path(__file__).resolve().parents[3], text=True, stderr=subprocess.DEVNULL).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        commit = "UNVERIFIED"
    sig_list = [dict(s) for s in signals]
    app_list = [dict(s) for s in cross_scale_appendix]
    anchor_copy = dict(seed_anchor)
    funnel_copy = dict(funnel)
    is_diagnostic = (
        str(task_id).endswith("_diagnostic")
        or any(
            isinstance(part, Mapping) and part.get("queue_tier") == "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2"
            for part in (anchor_copy, funnel_copy, *sig_list)
        )
    )
    if is_diagnostic:
        anchor_copy["queue_tier"] = "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2"
        funnel_copy["queue_tier"] = "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2"
    session_hash = compute_alignment_session_hash(
        task_id=task_id,
        channel=channel,
        seed_anchor=anchor_copy,
        signals=sig_list,
    )
    doc: dict[str, Any] = {
        "schema": STAGE1_QUEUE_SCHEMA,
        "queue_id": f"{task_id}_alignment_queue",
        "task_id": str(task_id),
        "channel": str(channel),
        "stage": "stage1_align",
        "alignment_session_hash": session_hash,
        "title": str(title),
        "git_commit": commit,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": str(note),
        "seed_anchor": anchor_copy,
        "funnel": funnel_copy,
        "scan_status": str(scan_status),
        "signals": sig_list,
        "positions": [],
        "cross_scale_appendix": app_list,
    }
    if is_diagnostic:
        doc["queue_tier"] = "DIAGNOSTIC_UNQUALIFIED_NO_STAGE2"
    assert_stage1_zero_pnl_and_veto(doc)
    return doc


def write_stage1_alignment_queue(
    queue_doc: Mapping[str, Any],
    *,
    queues_dir: Path | str | None = None,
    filename_suffix: str = "_alignment_queue.json",
) -> Path:
    """Validate zero-PnL/zero-veto guard and write `<queues_dir>/<task_id><filename_suffix>`."""
    assert_stage1_zero_pnl_and_veto(queue_doc)
    qdir = Path(queues_dir) if queues_dir is not None else DEFAULT_RESEARCH_QUEUES_DIR
    qdir.mkdir(parents=True, exist_ok=True)
    task_id = str(queue_doc["task_id"]).strip()
    out_path = qdir / f"{task_id}{filename_suffix}"
    out_path.write_text(json.dumps(dict(queue_doc), ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def render_stage1_alignment_report_md(res: Mapping[str, Any]) -> str:
    """Render SOP v3.1 Template A Stage 1 Visual Alignment Checklist (physically zero PnL, zero veto words)."""
    anchor = res.get("seed_anchor") or {}
    funnel = res.get("funnel") or {}
    geom = res.get("seed_vs_top10_geometry") or {}
    channel_cn = "策略蒸馏" if res.get("channel") == "strategy_distill" else "样本解剖"
    fms = anchor.get("fms") or []
    fms_str = "-".join(str(x) for x in fms) if fms else "unknown"
    lines = [
        f"[通道与阶段] {channel_cn} · 阶段 1（眼机对齐关 · 零盈亏禁区）",
        "[1] 锚点与尺标锁定：",
        f"    - 对象 ID：{res.get('task_id')} | 品种周期：{anchor.get('symbol', '')} {anchor.get('timeframe', '')} | 确认锚点 t*：{anchor.get('t_star')} ({anchor.get('anchor_mode', 'confirmed')})",
        f"    - 锁定三线尺标：({fms_str})（主池 0 跨尺标混入）| 过程轨迹窗口：锚点前 W = {anchor.get('trajectory_window_bars', 84)} 根 K 线",
        f"    - 扫描源：{anchor.get('scan_source', '2023-2024 预聚合纯 K 线底表')} | 会话校验哈希：{str(res.get('alignment_session_hash', ''))[:16]}",
        "",
        "[2] 召回漏斗与几何吻合度（<= 2024-12-31）：",
        f"    - 状态：{res.get('scan_status')} | 同尺标扫描 {funnel.get('n_same_fms_scanned', 0)} -> 过相位包络 {funnel.get('n_pass_phase_envelope', funnel.get('n_same_fms_scanned', 0))} -> 全量84D轨迹评估 {funnel.get('n_evaluated_for_traj', 0)} -> 已确认段代表 {funnel.get('n_after_causal_non_overlap', 0)} -> 输出 {funnel.get('n_top20_emitted', len(res.get('signals') or []))}",
        f"    - 种子 vs Top-10 几何均值核对：{json.dumps(geom, ensure_ascii=False)}",
    ]
    near_dist = res.get("nearest_anchor_distribution") or funnel.get("nearest_anchor_distribution")
    if near_dist:
        lines.append(f"    - Top-K 最近锚点分布（nearest_anchor_id）：{json.dumps(near_dist, ensure_ascii=False)}")
    pf_diag = res.get("preflight_diagnosis")
    if isinstance(pf_diag, Mapping) and pf_diag.get("terminal_summary_md"):
        lines.extend(["", str(pf_diag["terminal_summary_md"]).rstrip()])
    if res.get("preflight_diagnosis_path"):
        lines.append(f"    - 体检卡落盘：{res.get('preflight_diagnosis_path')}")
    lines.extend(
        [
            "",
            "[3] Workbench 已就绪看图队列：",
            f"    - 队列路径：{res.get('queue_path', '')}",
            "",
            "[暂停待审] 请在 Workbench 核对图形是否与你眼中的形态/信号一致：",
            "    - 回复「确认对齐」并签发 approved_for_stage2=true 回执 -> 解锁阶段 2 输出四维策略解剖 / L0-L4 双刀蒸馏面板；",
            "    - 回复「不像 + 哪里不像」-> 转入模式 C 纯几何特征证盲。",
        ]
    )
    md = "\n".join(lines) + "\n"
    assert_stage1_zero_pnl_and_veto(res, text_report=md)
    return md


def _normalize_domestic_sym(sym: str) -> str:
    from ..exit_learner import normalize_underlying_symbol

    s = str(sym or "").strip()
    if s.startswith("KQ.i@") or s.startswith("KQ.m@"):
        s = s.split("@", 1)[1]
    return normalize_underlying_symbol(s)


def is_constitutional_domestic_symbol(symbol: str) -> bool:
    """True iff symbol belongs to Constitutional All_15 and is strictly NOT SHFE.au / SHFE.ag."""
    norm = _normalize_domestic_sym(symbol)
    if norm in FORBIDDEN_DOMESTIC_SYMBOLS or norm.endswith(".au") or norm.endswith(".ag"):
        return False
    return norm in CONSTITUTIONAL_ALL_15_SET


def _cache_to_ohlcv_series(
    cache: SeriesFeatureCache,
    *,
    symbol: str,
    contract_id: str,
    timeframe: str,
    is_mt4: bool = False,
) -> Any:
    """Convert `SeriesFeatureCache` into an `OHLCVSeries` strictly validating `<= 2024-12-31`."""
    from ..data_guard import InstrumentCostSpec, OHLCVSeries, get_or_build_cost_spec

    assert_no_post_2024_timestamps(
        cache.close_ts,
        markets=(["mt4"] * cache.n if is_mt4 else None),
        context=f"stage2_cache_to_series:{symbol}:{timeframe}",
    )
    o = (cache.c0 + cache.o_rel).astype(np.float64)
    h = (cache.c0 + cache.h_rel).astype(np.float64)
    l = (cache.c0 + cache.l_rel).astype(np.float64)
    c = (cache.c0 + cache.c_rel).astype(np.float64)
    tf_sec = int(cache.tf_seconds) if int(cache.tf_seconds) > 0 else (
        int(np.median(np.diff(cache.open_ts))) if cache.n > 1 else 900
    )
    code = _normalize_domestic_sym(symbol) if not is_mt4 else str(symbol).upper()
    if is_mt4:
        tick = float(cache.tick) if float(cache.tick) > 1e-6 else (0.01 if "XAU" in code else 0.01)
        cost_spec = InstrumentCostSpec(
            code=code,
            name=code,
            tick=tick,
            sector="MT4_Global",
            fee_intraday_ticks=0.5,
            fee_overnight_ticks=0.5,
        )
    else:
        try:
            cost_spec = get_or_build_cost_spec(code)
            if float(cache.tick) > 1e-6 and abs(float(cost_spec.tick) - float(cache.tick)) > 1e-9 and code not in CONSTITUTIONAL_ALL_15_SET:
                cost_spec = InstrumentCostSpec(
                    code=code,
                    name=cost_spec.name,
                    tick=float(cache.tick),
                    sector=cost_spec.sector,
                    fee_intraday_ticks=cost_spec.fee_intraday_ticks,
                    fee_overnight_ticks=cost_spec.fee_overnight_ticks,
                )
        except Exception:
            tick = float(cache.tick) if float(cache.tick) > 1e-6 else 1.0
            cost_spec = InstrumentCostSpec(
                code=code,
                name=code,
                tick=tick,
                sector="Domestic",
                fee_intraday_ticks=0.5,
                fee_overnight_ticks=0.5,
            )
    return OHLCVSeries(
        symbol=str(contract_id or symbol),
        code=code,
        timeframe=str(timeframe),
        tf_seconds=max(60, tf_sec),
        open_ts=np.asarray(cache.open_ts, dtype=np.int64),
        close_ts=np.asarray(cache.close_ts, dtype=np.int64),
        open=o,
        high=h,
        low=l,
        close=c,
        is_limit_lock=np.zeros(cache.n, dtype=bool),
        cost_spec=cost_spec,
        limit_lock_dir=np.zeros(cache.n, dtype=np.int8),
    )


def _compute_causal_r_struct(
    series: Any,
    cache: SeriesFeatureCache,
    t_idx: int,
    sgn: int,
    *,
    explicit_sl_price: float | None = None,
) -> tuple[float, float, float]:
    """Compute strictly causal `(r_struct, atr14_t, stop_ticks)` at signal bar `t_idx`."""
    atr_t = float(cache.atr14[t_idx])
    if not np.isfinite(atr_t) or atr_t <= 0.0:
        atr_t = max(float(np.nanmedian(cache.atr14[: t_idx + 1])), 1e-6)
    entry_idx = min(t_idx + 1, series.n - 1)
    entry_px = float(series.open[entry_idx])
    if explicit_sl_price is not None and np.isfinite(explicit_sl_price):
        r_struct = abs(entry_px - float(explicit_sl_price))
        if r_struct <= 1e-9:
            r_struct = max(1.5 * atr_t, 1e-6)
    else:
        lo_win = max(0, t_idx - 2)
        if int(sgn) == 1:
            sw = float(np.min(series.low[lo_win : t_idx + 1]))
            sl_px = min(float(series.close[t_idx]) - 1.5 * atr_t, sw - 0.2 * atr_t)
            r_struct = max(entry_px - sl_px, 0.75 * atr_t, 1e-6)
        else:
            sw = float(np.max(series.high[lo_win : t_idx + 1]))
            sl_px = max(float(series.close[t_idx]) + 1.5 * atr_t, sw + 0.2 * atr_t)
            r_struct = max(sl_px - entry_px, 0.75 * atr_t, 1e-6)
    tick = max(float(series.cost_spec.tick), 1e-9)
    stop_ticks = float(r_struct / tick)
    return float(r_struct), float(atr_t), float(stop_ticks)


FRICTION_TIER_A_MAX_COST_1T_R: float = 0.08  # 1t roundtrip friction <= 8% of 1R (C.9 dimensionless)
FRICTION_TIER_B_MAX_COST_1T_R: float = 0.15  # 1t roundtrip friction <= 15% of 1R (C.9 dimensionless)


def classify_friction_tier(cost_1t_r: float) -> str:
    """Classify trade friction into Tier-A/B/C strictly by dimensionless `cost_1t_r = cost_1t / R_struct` (C.9)."""
    c = float(cost_1t_r)
    if not np.isfinite(c) or c < 0.0:
        return "Tier-C"
    if c <= FRICTION_TIER_A_MAX_COST_1T_R + 1e-12:
        return "Tier-A"
    if c <= FRICTION_TIER_B_MAX_COST_1T_R + 1e-12:
        return "Tier-B"
    return "Tier-C"


def classify_stop_ticks_tier(stop_ticks: float, *, cost_1t_r: float | None = None) -> str:
    """Classify friction passport tier (dimensionless `cost_1t_r` primary per C.9; legacy `stop_ticks` fallback)."""
    if cost_1t_r is not None:
        return classify_friction_tier(cost_1t_r)
    st = float(stop_ticks)
    if st >= 16.0:
        return "Tier-A"
    if st >= 10.0:
        return "Tier-B"
    return "Tier-C"


def _simulate_single_event_all_exits(
    series: Any,
    cache: SeriesFeatureCache,
    t_idx: int,
    sgn: int,
    fms: tuple[int, int, int],
    *,
    sub_series: Any | None = None,
    explicit_sl_price: float | None = None,
    scratch_k_star: int = 3,
    scratch_unrealized_thr: float = -0.35,
    scratch_mfe_thr: float = 0.25,
    cusum_min_profit_r: float = 1.50,
    cusum_h_decay: float = 1.10,
) -> dict[str, Any] | None:
    """Evaluate one `<= 2024-12-31` event across exit-agnostic horizons and all 5 SOP v3.1 exits.

    Enforces `next_open`, `D-75` sub-bar `-1R` anti-cheat arbitration, `C-05` limit-lock deferral,
    and `0-cost / 1t / 2t` roundtrip friction breakdown.
    """
    from .atlas_history_audit import (
        _arbitrate_bar_touch_order,
        _calibrate_subbar_break_profile,
        _defer_adverse_limit_lock_exit,
    )
    from ..phase3_relay.cusum_changepoint import (
        CusumExitConfig,
        check_cusum_high_profit_decay_exit,
        compute_post_entry_decay_cusum_series,
    )
    from ..phase3_relay.regime_exit_router import (
        ExitPolicySpec,
        RegimeSpec,
        RelayPolicySpec,
        simulate_regime_exit_trade,
    )
    from ..phase3_relay.scratch_timing_learner import SCRATCH_K_GRID, extract_post_entry_trajectory

    n = series.n
    if t_idx < 0 or t_idx + 1 >= n:
        return None
    d = float(sgn)
    entry_idx = t_idx + 1
    entry_px = float(series.open[entry_idx])
    r_struct, atr_t, stop_ticks = _compute_causal_r_struct(
        series, cache, t_idx, sgn, explicit_sl_price=explicit_sl_price
    )
    c1_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=1.0)) / r_struct
    c2_r = float(series.cost_spec.conservative_roundtrip_cost_price(slippage_ticks=2.0)) / r_struct

    sub_profile = None
    sub_start_ts = 10**18
    sub_end_ts = -1
    if sub_series is not None and sub_series.n > 0:
        sub_start_ts = int(sub_series.open_ts[0])
        sub_end_ts = int(sub_series.close_ts[-1])
        sub_profile = _calibrate_subbar_break_profile(sub_series, parent_series=series)

    def _sub_cov(bo: int, bc: int) -> bool:
        return sub_series is not None and bo >= sub_start_ts and bc <= sub_end_ts

    # 1. Exit-agnostic MFE/MAE & P(hit +2R before -1R) across H in (4, 8, 16, 32, 64)
    # P-10 FIX: Freeze `cum_mfe` once initial `-1R` hard stop is touched so dead stopped-out trades
    # that later V-bounce NEVER inflate `mfe_r` into false "good trades"!
    max_h = max(EXIT_AGNOSTIC_HORIZONS)
    h_metrics: dict[int, dict[str, Any]] = {}
    cum_mfe = 0.0
    cum_mfe_untruncated = 0.0
    cum_mae = 0.0
    first_2r_or_sl: str | None = None
    sl_hit_for_mfe: bool = False
    first_sl_step: int | None = None
    for step in range(1, max_h + 1):
        j = t_idx + step
        if j >= n:
            break
        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        op, hi, lo, cl = float(series.open[j]), float(series.high[j]), float(series.low[j]), float(series.close[j])
        out_c_this_bar: str | None = None
        if first_2r_or_sl is None:
            out_c, _, _ = _arbitrate_bar_touch_order(
                bar_open_ts=bo,
                bar_close_ts=bc,
                bar_open=op,
                bar_high=hi,
                bar_low=lo,
                entry_px=entry_px,
                r_struct=r_struct,
                sgn=sgn,
                sl_r=-1.0,
                tp_r=2.0,
                sub_series=sub_series,
                sub_covers_bar=_sub_cov(bo, bc),
                sub_profile=sub_profile,
            )
            if out_c in ("tp", "sl"):
                first_2r_or_sl = out_c
                out_c_this_bar = out_c
        bar_mfe = (hi - entry_px) / r_struct if sgn == 1 else (entry_px - lo) / r_struct
        bar_mae = (entry_px - lo) / r_struct if sgn == 1 else (hi - entry_px) / r_struct
        cum_mfe_untruncated = max(cum_mfe_untruncated, max(0.0, bar_mfe))
        cum_mae = max(cum_mae, max(0.0, bar_mae))

        if not sl_hit_for_mfe:
            if out_c_this_bar == "sl":
                out_sl = "sl"
            else:
                out_sl, _, _ = _arbitrate_bar_touch_order(
                    bar_open_ts=bo,
                    bar_close_ts=bc,
                    bar_open=op,
                    bar_high=hi,
                    bar_low=lo,
                    entry_px=entry_px,
                    r_struct=r_struct,
                    sgn=sgn,
                    sl_r=-1.0,
                    tp_r=1e9,
                    sub_series=sub_series,
                    sub_covers_bar=_sub_cov(bo, bc),
                    sub_profile=sub_profile,
                )
            if out_sl == "sl":
                sl_hit_for_mfe = True
                first_sl_step = int(step)
                if out_c_this_bar == "tp":
                    # Sub-bar confirmed +2R happened strictly BEFORE -1R on the same bar
                    cum_mfe = max(cum_mfe, max(0.0, bar_mfe))
                else:
                    # Only pre-stop open price excursion can be credited on a stop-out bar
                    op_mfe = float(d * (op - entry_px) / r_struct)
                    cum_mfe = max(cum_mfe, max(0.0, op_mfe))
            else:
                cum_mfe = max(cum_mfe, max(0.0, bar_mfe))

        if step in EXIT_AGNOSTIC_HORIZONS:
            raw_ret = float(d * (cl - entry_px) / r_struct)
            h_metrics[step] = {
                "mfe_r": float(cum_mfe),
                "mfe_r_untruncated": float(cum_mfe_untruncated),
                "stopped_out_before_h": bool(sl_hit_for_mfe),
                "first_sl_step": first_sl_step,
                "mae_r": float(cum_mae),
                "hit_2r_before_minus_1r": bool(first_2r_or_sl == "tp"),
                "raw_ret_r": raw_ret,
            }
    for h_req in EXIT_AGNOSTIC_HORIZONS:
        if h_req not in h_metrics:
            last_j = min(n - 1, t_idx + h_req)
            raw_ret = float(d * (float(series.close[last_j]) - entry_px) / r_struct)
            h_metrics[h_req] = {
                "mfe_r": float(cum_mfe),
                "mfe_r_untruncated": float(cum_mfe_untruncated),
                "stopped_out_before_h": bool(sl_hit_for_mfe),
                "first_sl_step": first_sl_step,
                "mae_r": float(cum_mae),
                "hit_2r_before_minus_1r": bool(first_2r_or_sl == "tp"),
                "raw_ret_r": raw_ret,
            }

    # Helper to package 0t/1t/2t
    def _pack_cost(raw_r: float, reason: str, exit_idx: int, triggered_scratch: bool = False) -> dict[str, Any]:
        return {
            "raw_0t_r": float(raw_r),
            "net_0t_r": float(raw_r),
            "net_1t_r": float(raw_r - c1_r),
            "net_2t_r": float(raw_r - c2_r),
            "exit_reason": str(reason),
            "exit_idx": int(exit_idx),
            "exit_ts": int(series.close_ts[min(exit_idx, n - 1)]),
            "hold_bars": max(1, int(exit_idx - t_idx)),
            "triggered_scratch": bool(triggered_scratch),
        }

    # 2. Exit 1: `fixed_16bar` (-1R hard SL intra-bar checked, else close at bar t+16 -> next_open)
    end_16 = min(n - 1, t_idx + 16)
    ex16_raw = float(d * (float(series.close[end_16]) - entry_px) / r_struct)
    ex16_idx = end_16
    ex16_reason = "time_16bar"
    for j in range(t_idx + 1, end_16 + 1):
        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        out_c, fill_r, _ = _arbitrate_bar_touch_order(
            bar_open_ts=bo,
            bar_close_ts=bc,
            bar_open=float(series.open[j]),
            bar_high=float(series.high[j]),
            bar_low=float(series.low[j]),
            entry_px=entry_px,
            r_struct=r_struct,
            sgn=sgn,
            sl_r=-1.0,
            tp_r=1e9,
            sub_series=sub_series,
            sub_covers_bar=_sub_cov(bo, bc),
            sub_profile=sub_profile,
        )
        if out_c == "sl":
            ex16_raw = float(fill_r)
            ex16_idx = j
            ex16_reason = "sl"
            break
    else:
        nx = min(end_16 + 1, n - 1)
        raw_px = float(series.open[nx]) if end_16 + 1 < n else float(series.close[end_16])
        ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, nx, raw_px, sgn)
        ex16_raw = float(d * (ex_px - entry_px) / r_struct)
        ex16_idx = ex_i
    exit_fixed_16 = _pack_cost(ex16_raw, ex16_reason, ex16_idx)

    # 3. Exit 2: `fixed_2r` (-1R SL / +2R TP)
    max_hold = min(n - 1, t_idx + 64)
    ex2r_raw = float(d * (float(series.close[max_hold]) - entry_px) / r_struct)
    ex2r_idx = max_hold
    ex2r_reason = "timeout"
    for j in range(t_idx + 1, max_hold + 1):
        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        out_c, fill_r, _ = _arbitrate_bar_touch_order(
            bar_open_ts=bo,
            bar_close_ts=bc,
            bar_open=float(series.open[j]),
            bar_high=float(series.high[j]),
            bar_low=float(series.low[j]),
            entry_px=entry_px,
            r_struct=r_struct,
            sgn=sgn,
            sl_r=-1.0,
            tp_r=2.0,
            sub_series=sub_series,
            sub_covers_bar=_sub_cov(bo, bc),
            sub_profile=sub_profile,
        )
        if out_c in ("sl", "tp"):
            ex2r_raw = float(fill_r)
            ex2r_idx = j
            ex2r_reason = out_c
            break
    exit_fixed_2r = _pack_cost(ex2r_raw, ex2r_reason, ex2r_idx)

    # 4. Exit 3: `wide_trail_3p` (-1R SL + close-clamped 3*ATR chandelier trail, up to 96 bars)
    end_tr = min(n - 1, t_idx + 96)
    tr_sl_r = -1.0
    best_r_tr = 0.0
    tr_raw = float(d * (float(series.close[end_tr]) - entry_px) / r_struct)
    tr_idx = end_tr
    tr_reason = "timeout"
    for j in range(t_idx + 1, end_tr + 1):
        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        out_c, fill_r, _ = _arbitrate_bar_touch_order(
            bar_open_ts=bo,
            bar_close_ts=bc,
            bar_open=float(series.open[j]),
            bar_high=float(series.high[j]),
            bar_low=float(series.low[j]),
            entry_px=entry_px,
            r_struct=r_struct,
            sgn=sgn,
            sl_r=tr_sl_r,
            tp_r=1e9,
            sub_series=sub_series,
            sub_covers_bar=_sub_cov(bo, bc),
            sub_profile=sub_profile,
        )
        if out_c == "sl":
            tr_raw = float(fill_r)
            tr_idx = j
            tr_reason = "sl" if tr_sl_r <= -0.999 else "trail_3p"
            break
        cl_r = float(d * (float(series.close[j]) - entry_px) / r_struct)
        hi_r = float((float(series.high[j]) - entry_px) / r_struct if sgn == 1 else (entry_px - float(series.low[j])) / r_struct)
        if hi_r > best_r_tr:
            best_r_tr = hi_r
        aj = float(cache.atr14[j]) if (j < cache.n and np.isfinite(cache.atr14[j]) and cache.atr14[j] > 0) else atr_t
        trail_dist_r = 3.0 * aj / r_struct
        cand_sl = best_r_tr - trail_dist_r
        if cand_sl > tr_sl_r and cl_r > tr_sl_r + 1e-6:
            tr_sl_r = min(cand_sl, cl_r - 1e-6)
    exit_wide_trail = _pack_cost(tr_raw, tr_reason, tr_idx)

    # 5. Exit 4: `step_lock` (stepped breakeven + profit lock)
    st_sl_r = -1.0
    st_best = 0.0
    st_raw = float(d * (float(series.close[end_tr]) - entry_px) / r_struct)
    st_idx = end_tr
    st_reason = "timeout"
    for j in range(t_idx + 1, end_tr + 1):
        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        out_c, fill_r, _ = _arbitrate_bar_touch_order(
            bar_open_ts=bo,
            bar_close_ts=bc,
            bar_open=float(series.open[j]),
            bar_high=float(series.high[j]),
            bar_low=float(series.low[j]),
            entry_px=entry_px,
            r_struct=r_struct,
            sgn=sgn,
            sl_r=st_sl_r,
            tp_r=1e9,
            sub_series=sub_series,
            sub_covers_bar=_sub_cov(bo, bc),
            sub_profile=sub_profile,
        )
        if out_c == "sl":
            st_raw = float(fill_r)
            st_idx = j
            st_reason = "sl" if st_sl_r <= -0.999 else "step_lock"
            break
        cl_r = float(d * (float(series.close[j]) - entry_px) / r_struct)
        hi_r = float((float(series.high[j]) - entry_px) / r_struct if sgn == 1 else (entry_px - float(series.low[j])) / r_struct)
        st_best = max(st_best, hi_r)
        step_floor = st_sl_r
        if st_best >= 2.5:
            step_floor = max(step_floor, 1.5)
        elif st_best >= 1.8:
            step_floor = max(step_floor, 0.8)
        elif st_best >= 1.0:
            step_floor = max(step_floor, 0.05)
        if step_floor > st_sl_r and cl_r > step_floor + 1e-6:
            st_sl_r = min(step_floor, cl_r - 1e-6)
    exit_step_lock = _pack_cost(st_raw, st_reason, st_idx)

    # 5b. Exit 4b: `x_ch3_stepbe` (exact lossless `S-B1_StepBE_W25` X-CH3_StepBE: 1.4R->-0.35R, 2R->+max(0.15R,2t), 3R->3*ATR, 48-bar stagnant)
    from quant_lib.exits.step_be_ch3 import StepBECh3Config, simulate_step_be_ch3_tradable

    sl_for_stepbe = float(entry_px - d * r_struct)
    sim_xch3_sb = simulate_step_be_ch3_tradable(
        series,
        t_idx,
        sgn,
        explicit_sl_price=sl_for_stepbe,
        atr14_arr=cache.atr14,
        atr_eff_at_signal=atr_t,
        sub_series=sub_series,
        sub_profile=sub_profile,
        config=StepBECh3Config(enable_step_be=True),
        use_risk_floor_half_atr=False,
    )
    if sim_xch3_sb.get("executed"):
        exit_x_ch3_stepbe = _pack_cost(
            float(sim_xch3_sb["raw_0t_r"]),
            str(sim_xch3_sb["exit_reason"]),
            int(sim_xch3_sb["exit_idx"]),
        )
    else:
        exit_x_ch3_stepbe = _pack_cost(0.0, str(sim_xch3_sb.get("skip_reason") or "skipped"), entry_idx)

    # 6. Exit 5: `trial_scratch_split50_cusum`
    #    Step A: Extract strictly causal post-entry trajectory with D-75 sub-bar `-1R` anti-cheat lock!
    traj = extract_post_entry_trajectory(
        series,
        t_idx,
        sgn,
        r_struct,
        int(fms[0]),
        atr_t,
        sub_series=sub_series,
        sub_profile=sub_profile,
        k_grid=SCRATCH_K_GRID,
        sl_r=-1.0,
        tp_guard_r=None,
    )
    #    Step B + C: Evaluate combined `scratch + 50% split + >=1.5R CUSUM` across EVERY `k` in `SCRATCH_K_GRID`
    #    (eliminates P-04 dead-parameter bug where L3 chose `best_k_star != 3` but executed hardcoded `k=3`).
    apex_spec = RegimeSpec(
        regime_id="SOP_V31_TRIAL_SPLIT50",
        cn_name="试验态50%拆半仓接力",
        priority=1,
        fallback_regime_id="SOP_V31_TRIAL_SPLIT50",
        pre_entry_rule=lambda x, q: True,
        launch_confirm_rule=None,
        exit_policy=ExitPolicySpec(
            policy_mode="apex_split",
            split_ratio_base=0.50,
            split_tp1_r=2.0,
            runner_be_cushion_r=0.15,
            runner_trail_dist_r=1.8,
            runner_cap_r=6.0,
            sl_r=-1.0,
            max_hold_hours=72,
            enable_cusum_decay_exit=True,
            cusum_min_profit_r=max(1.50, float(cusum_min_profit_r)),
            cusum_h_decay=float(cusum_h_decay),
        ),
        relay_policy=RelayPolicySpec(allow_relay=True, max_relay_legs=2, min_realized_r=1.2),
        scratch_slot="SOP_V31_TRIAL_SPLIT50",
        is_default=True,
    )
    cusum_cfg = CusumExitConfig(
        min_profit_lock_r=max(1.50, float(cusum_min_profit_r)),
        kappa_decay=0.25,
        h_decay=float(cusum_h_decay),
    )

    _combined_memo: dict[tuple[int | None, bool], dict[str, Any]] = {}

    def _eval_combined_for_k(k_cand: int) -> dict[str, Any]:
        blocked_k = bool(traj.first_stop_k is not None and int(traj.first_stop_k) <= int(k_cand))
        scratch_dec_k: int | None = None
        if not blocked_k and traj.alive_at_close.get(int(k_cand), False):
            psi_k = traj.psi_dict(int(k_cand))
            if psi_k is not None:
                if (
                    float(psi_k["unrealized_net_r"]) <= float(scratch_unrealized_thr)
                    and float(psi_k["mfe_to_k_r"]) < float(scratch_mfe_thr)
                ):
                    scratch_dec_k = int(k_cand)
        memo_key = (scratch_dec_k, blocked_k)
        cached = _combined_memo.get(memo_key)
        if cached is not None:
            return {**cached, "scratch_k_used": int(k_cand)}

        sim_apex = simulate_regime_exit_trade(
            series,
            t_idx,
            sgn,
            r_struct,
            int(fms[0]),
            atr_t,
            min_wall_atr=5.0,
            regime_spec=apex_spec,
            scratch_decision_k=scratch_dec_k,
            sub_series=sub_series,
            sub_profile=sub_profile,
        )
        t_1t = float(sim_apex.net_1t_2lot)
        t_2t = float(sim_apex.net_2t_2lot)
        t_0t = float(t_1t + c1_r)
        t_reason = str(sim_apex.exit_reason)
        t_exit_idx = int(sim_apex.exit_bar_idx)
        t_trig_scratch = bool(sim_apex.triggered_scratch)
        if (
            not blocked_k
            and not t_trig_scratch
            and t_reason != "sl"
            and t_exit_idx > t_idx + 1
        ):
            decay_arr = compute_post_entry_decay_cusum_series(
                series, t_idx, t_exit_idx, sgn, atr14_arr=cache.atr14, kappa_decay=0.25
            )
            for step_i in range(decay_arr.shape[0]):
                j = t_idx + 1 + step_i
                if j >= t_exit_idx:
                    break
                cl_r = float(d * (float(series.close[j]) - entry_px) / r_struct)
                if check_cusum_high_profit_decay_exit(
                    unrealized_close_r=cl_r,
                    decay_cusum_val=float(decay_arr[step_i]),
                    cfg=cusum_cfg,
                ):
                    nx = min(j + 1, n - 1)
                    raw_px = float(series.open[nx]) if j + 1 < n else float(series.close[j])
                    ex_i, ex_px, _ = _defer_adverse_limit_lock_exit(series, nx, raw_px, sgn)
                    c_raw = float(d * (ex_px - entry_px) / r_struct)
                    if sim_apex.runner_first_half_exited and sim_apex.breakeven_bar_idx is not None and j >= sim_apex.breakeven_bar_idx:
                        blend_raw = 0.5 * 2.0 + 0.5 * c_raw
                    else:
                        blend_raw = c_raw
                    t_0t = float(blend_raw)
                    t_1t = float(blend_raw - c1_r)
                    t_2t = float(blend_raw - c2_r)
                    t_reason = "cusum_high_profit_lock"
                    t_exit_idx = ex_i
                    break

        out_k = {
            "raw_0t_r": float(t_0t),
            "net_0t_r": float(t_0t),
            "net_1t_r": float(t_1t),
            "net_2t_r": float(t_2t),
            "exit_reason": t_reason,
            "exit_idx": int(t_exit_idx),
            "exit_ts": int(series.close_ts[min(t_exit_idx, n - 1)]),
            "hold_bars": max(1, int(t_exit_idx - t_idx)),
            "triggered_scratch": t_trig_scratch,
            "intrabar_sl_blocked_scratch": blocked_k,
            "first_stop_k": traj.first_stop_k,
            "split_50_activated": bool(sim_apex.runner_first_half_exited),
            "scratch_k_used": int(k_cand),
        }
        _combined_memo[memo_key] = out_k
        return dict(out_k)

    combined_k_table: dict[int, dict[str, Any]] = {int(kv): _eval_combined_for_k(int(kv)) for kv in SCRATCH_K_GRID}
    k_use = int(scratch_k_star) if int(scratch_k_star) in SCRATCH_K_GRID else 3
    exit_trial = dict(combined_k_table[k_use])
    intrabar_sl_blocked_scratch = bool(exit_trial["intrabar_sl_blocked_scratch"])

    # Scratch grid outcomes (strictly respecting D-75 sub-bar `-1R` lock)
    scratch_k_table: dict[int, dict[str, Any]] = {}
    for k_val in SCRATCH_K_GRID:
        alive_k = bool(traj.alive_at_close.get(k_val, False))
        blocked_sl = bool(traj.first_stop_k is not None and int(traj.first_stop_k) <= k_val)
        if alive_k and not blocked_sl and k_val in traj.scratch_net_2t:
            s1 = float(traj.scratch_net_1t[k_val])
            s2 = float(traj.scratch_net_2t[k_val])
            psi_d = traj.psi_dict(k_val) or {}
            scratch_k_table[k_val] = {
                "alive": True,
                "blocked_by_intrabar_sl": False,
                "net_0t_r": float(s1 + c1_r),
                "net_1t_r": s1,
                "net_2t_r": s2,
                "unrealized_net_r": float(psi_d.get("unrealized_net_r", 0.0)),
                "mfe_to_k_r": float(psi_d.get("mfe_to_k_r", 0.0)),
            }
        else:
            sl_1t = float(traj.intrabar_sl_fill_1t) if traj.intrabar_sl_fill_1t is not None else float(-1.0 - c1_r)
            sl_2t = float(traj.intrabar_sl_fill_2t) if traj.intrabar_sl_fill_2t is not None else float(-1.0 - c2_r)
            scratch_k_table[k_val] = {
                "alive": False,
                "blocked_by_intrabar_sl": blocked_sl,
                "net_0t_r": float(sl_1t + c1_r),
                "net_1t_r": sl_1t,
                "net_2t_r": sl_2t,
                "unrealized_net_r": -1.0,
                "mfe_to_k_r": 0.0,
            }

    return {
        "entry_px": entry_px,
        "r_struct": r_struct,
        "atr14_t": atr_t,
        "stop_ticks": stop_ticks,
        "friction_tier": classify_stop_ticks_tier(stop_ticks, cost_1t_r=c1_r),
        "friction_tier_basis": "dimensionless_cost_1t_r",
        "cost_1t_r": c1_r,
        "cost_2t_r": c2_r,
        "horizons": h_metrics,
        "exits": {
            "fixed_16bar": exit_fixed_16,
            "fixed_2r": exit_fixed_2r,
            "wide_trail_3p": exit_wide_trail,
            "step_lock": exit_step_lock,
            "x_ch3_stepbe": exit_x_ch3_stepbe,
            "trial_scratch_split50_cusum": exit_trial,
        },
        "scratch_k_table": scratch_k_table,
        "combined_k_table": combined_k_table,
        "intrabar_sl_blocked_scratch": intrabar_sl_blocked_scratch,
        "first_stop_k": traj.first_stop_k,
        "fast_stop": bool(h_metrics[16]["mfe_r"] < 0.8 and exit_fixed_2r["exit_reason"] == "sl"),
    }


def _compute_max_drawdown_r(r_arr: np.ndarray) -> float:
    if r_arr.size == 0:
        return 0.0
    eq = np.cumsum(r_arr, dtype=np.float64)
    peaks = np.maximum.accumulate(np.concatenate(([0.0], eq)))[1:]
    dd = peaks - eq
    return float(np.max(dd)) if dd.size > 0 else 0.0


def _compute_fat_tail_retention(
    base_r: np.ndarray,
    cand_r: np.ndarray,
    *,
    top_pct: float = 0.05,
) -> float:
    """Compute Top-5% fat-tail total contribution retention ratio of `cand_r` relative to `base_r`."""
    n = int(base_r.size)
    if n == 0:
        return 1.0
    k = max(1, int(np.ceil(float(top_pct) * n)))
    top_idx = np.argsort(base_r)[::-1][:k]
    base_top_sum = float(np.sum(base_r[top_idx]))
    if base_top_sum <= 1e-9:
        return 1.0
    cand_top_sum = float(np.sum(cand_r[top_idx]))
    return float(cand_top_sum / base_top_sum)


def _summarize_r_array(
    r0: np.ndarray,
    r1: np.ndarray,
    r2: np.ndarray,
    *,
    baseline_r2: np.ndarray | None = None,
) -> dict[str, Any]:
    n = int(r2.size)
    if n == 0:
        return {
            "n_trades": 0,
            "0_cost": {"net_r": 0.0, "mean_r": 0.0, "win_rate": 0.0, "max_dd_r": 0.0, "winsorized_95_r": 0.0},
            "1t": {"net_r": 0.0, "mean_r": 0.0, "win_rate": 0.0, "max_dd_r": 0.0, "winsorized_95_r": 0.0},
            "2t": {"net_r": 0.0, "mean_r": 0.0, "win_rate": 0.0, "max_dd_r": 0.0, "winsorized_95_r": 0.0},
            "top5pct_fat_tail_retention": 1.0,
        }

    def _one(arr: np.ndarray) -> dict[str, float]:
        return {
            "net_r": round(float(np.sum(arr)), 4),
            "mean_r": round(float(np.mean(arr)), 4),
            "win_rate": round(float(np.mean(arr > 0.0)), 4),
            "max_dd_r": round(_compute_max_drawdown_r(arr), 4),
            "winsorized_95_r": round(float(compute_winsorized_top_pct_net_r(arr, top_pct=0.05, cap_r=1.90)), 4),
        }

    ft_ret = 1.0
    if baseline_r2 is not None and baseline_r2.shape == r2.shape:
        ft_ret = _compute_fat_tail_retention(baseline_r2, r2, top_pct=0.05)

    return {
        "n_trades": n,
        "0_cost": _one(r0),
        "1t": _one(r1),
        "2t": _one(r2),
        "top5pct_fat_tail_retention": round(float(ft_ret), 4),
    }


def _purged_oof_1d_auc(x: np.ndarray, y: np.ndarray, n_splits: int = 5, purge: int = 1) -> float:
    """Strictly chronological 5-fold Purged Time-Series CV 1D rank AUC."""
    from sklearn.metrics import roc_auc_score

    n = int(y.shape[0])
    if n < 10 or len(np.unique(y)) < 2:
        return 0.5
    k_eff = min(int(n_splits), max(2, n // 4))
    edges = np.linspace(0, n, k_eff + 1, dtype=int)
    oof_scores = np.full(n, np.nan, dtype=np.float64)
    for fi in range(k_eff):
        lo, hi = int(edges[fi]), int(edges[fi + 1])
        if hi <= lo:
            continue
        tr_mask = np.ones(n, dtype=bool)
        tr_mask[max(0, lo - purge) : min(n, hi + purge)] = False
        if int(np.sum(tr_mask)) < 4 or len(np.unique(y[tr_mask])) < 2:
            continue
        pos_m = float(np.median(x[tr_mask & (y == 1)]))
        neg_m = float(np.median(x[tr_mask & (y == 0)]))
        sign_dir = 1.0 if pos_m >= neg_m else -1.0
        oof_scores[lo:hi] = sign_dir * x[lo:hi]
    valid = np.isfinite(oof_scores)
    if int(np.sum(valid)) < 6 or len(np.unique(y[valid])) < 2:
        return 0.5
    try:
        return float(roc_auc_score(y[valid], oof_scores[valid]))
    except Exception:
        return 0.5


def run_mode_c_blind_spot_audit(
    *,
    task_id: str,
    seed_features_18: np.ndarray,
    seed_trajectory_84: np.ndarray | None = None,
    seed_trajectory_32: np.ndarray | None = None,
    rejected_twins: Sequence[Mapping[str, Any]],
    zpj_feedback: str = "",
    ledger_path: Path | str | None = None,
    record_to_ledger: bool = False,
) -> dict[str, Any]:
    """Mode C pure-geometry blind-spot audit (strictly ZERO PnL computation)."""
    from .wide_context_features import (
        process_trajectory_distance,
        summarize_trajectory_derivatives,
    )

    f_seed = np.asarray(seed_features_18, dtype=np.float64).reshape(-1)
    raw_seed_t = seed_trajectory_84 if seed_trajectory_84 is not None else seed_trajectory_32
    if raw_seed_t is None:
        raise ValueError("run_mode_c_blind_spot_audit requires seed_trajectory_84 (or legacy seed_trajectory_32).")
    t_seed = np.asarray(raw_seed_t, dtype=np.float64).reshape(-1)
    seed_deriv = summarize_trajectory_derivatives(t_seed)

    rej_f18: list[np.ndarray] = []
    rej_t84: list[np.ndarray] = []
    traj_shape_diffs: list[float] = []
    traj_rhythm_diffs: list[float] = []
    for item in rejected_twins:
        f18 = item.get("features_18")
        t84 = item.get("trajectory_84") if item.get("trajectory_84") is not None else item.get("trajectory_32")
        if f18 is not None:
            rej_f18.append(np.asarray(f18, dtype=np.float64).reshape(-1))
        if t84 is not None:
            arr_t = np.asarray(t84, dtype=np.float64).reshape(-1)
            rej_t84.append(arr_t)
            comp = process_trajectory_distance(t_seed, arr_t, return_components=True)
            if isinstance(comp, Mapping):
                traj_shape_diffs.append(float(comp.get("d_shape", 0.0)))
                traj_rhythm_diffs.append(float(comp.get("d_rhythm", 0.0)))

    divergence_axes: list[dict[str, Any]] = []
    if rej_f18:
        mat = np.vstack(rej_f18)
        med = np.median(mat, axis=0)
        mad = np.maximum(np.median(np.abs(mat - med[None, :]), axis=0), 0.15)
        z_gap = (f_seed - med) / mad
        for idx_f in np.argsort(np.abs(z_gap))[::-1][:5].tolist():
            fname = CORE_18_FEATURE_NAMES[idx_f]
            cn_safe = CORE_18_CN_LABELS.get(fname, fname).replace("透支", "延伸偏离")
            divergence_axes.append(
                {
                    "feature": fname,
                    "cn_name": cn_safe,
                    "seed_val": round(float(f_seed[idx_f]), 4),
                    "rejected_median": round(float(med[idx_f]), 4),
                    "normalized_gap": round(float(z_gap[idx_f]), 4),
                }
            )

    out: dict[str, Any] = {
        "schema": "sop_v31_mode_c_blind_spot_audit_v1",
        "task_id": str(task_id),
        "mode": "BLIND_SPOT_AUDIT",
        "zero_pnl_verified": True,
        "zpj_feedback": str(zpj_feedback),
        "n_rejected_false_twins": len(rejected_twins),
        "seed_trajectory_derivatives": {k: round(float(v), 4) for k, v in seed_deriv.items()},
        "mean_false_twin_d_shape": round(float(np.mean(traj_shape_diffs)), 4) if traj_shape_diffs else None,
        "mean_false_twin_d_rhythm": round(float(np.mean(traj_rhythm_diffs)), 4) if traj_rhythm_diffs else None,
        "top_geometric_divergence_axes": divergence_axes,
        "candidate_formula_proposals": [
            {
                "proposal_id": "mode_c_traj_rhythm_continuity",
                "description_cn": "连续无量纲纯OHLC中线轨迹平滑度与快中线收口节奏联合诊断因子（需经F1/F2/F3三门盲审）",
            }
        ],
    }
    if record_to_ledger and ledger_path is not None:
        entry = append_evolution_ledger(
            ledger_path,
            formula_name=f"mode_c_blindspot_{task_id}",
            cn_name=f"模式C证盲候选({task_id})",
            seed_ids=[str(task_id)],
            f1_pass=True,
            f2_pass=False,
            f2_max_rho=None,
            f2_vif=None,
            f3_pass=False,
            f3_dom_contract_delta_auc=None,
            f3_dom_effect_dir=None,
            f3_mt4_effect_dir=None,
            f3_cross_market_consistent=False,
            source_run="sop_v31_mode_c_blind_spot",
        )
        out["ledger_entry"] = entry
    assert_stage1_zero_pnl_and_veto(out)
    return out


def _parse_multi_sample_tokens(raw_items: Sequence[str] | str | None) -> list[str]:
    """Parse repeated or comma-separated `--sample-json` / `--anchor-seeds` tokens."""
    if raw_items is None:
        return []
    seq = [raw_items] if isinstance(raw_items, str) else list(raw_items)
    out: list[str] = []
    for item in seq:
        for tok in str(item).split(","):
            t = tok.strip()
            if t:
                out.append(t)
    return out


def run_stage1_align(
    *,
    task_id: str,
    sample: Mapping[str, Any] | None = None,
    seed_cache: SeriesFeatureCache | None = None,
    base_table: Any = None,
    sgn: int | None = None,
    fms: tuple[int, int, int] | None = None,
    anchor_override: int | str | None = None,
    window_mode: str = "dev_2y",
    queues_dir: Path | str | None = None,
    top_pre_k: int = 500,
    top_out_k: int = 20,
    elastic_top_k: int = 150,
    non_overlap_bars: int = 12,
    wave_mode: str = "natural",
    include_cross_scale_appendix: bool = False,
    scan_both_directions: bool = True,
    allowed_timeframes: Sequence[str] | None = None,
    allowed_markets: Sequence[str] | None = None,
    allowed_source_kinds: Sequence[str] | None = None,
    scarcity_threshold: float | None = None,
    min_true_twins: int = 15,
    min_warmup_bars: int = 65,
    is_mt4: bool = False,
    samples: Sequence[Mapping[str, Any] | str | Path] | None = None,
    seed_caches: Sequence[SeriesFeatureCache] | None = None,
    anchor_seeds: Sequence[Mapping[str, Any] | str | Path] | None = None,
    fms_explicit: bool | None = None,
    force_fms: bool = False,
    fsm_preset: str = "auto_positive",
    mount_regimes: Sequence[str] | str | None = None,
    allow_zero_fsm: bool = False,
    all_timeframes: bool = False,
    domestic_archive: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str | None = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    samples_root: Path | str = "strategy-research-v2",
    out_dir: Path | str | None = None,
    preflight_only: bool = False,
) -> dict[str, Any]:
    """SOP v3.3+ Entry 1: Physically Zero-PnL Stage 1 Visual Alignment & Workbench Queue Writer.

    Supports single or multi-anchor golden samples (`sample` / `samples` / `anchor_seeds`),
    executes Pre-flight Hard Locks G1~G3 (`ScaleMismatchError`, `SeedSelfRecallError`,
    `FsmZeroActivationError`), builds zero-magic-number Seed Cluster Phase Envelope (`M >= 3`),
    auto-mounts Top-4 positive frozen FSMs (`pos_rate >= 50%`), emits 《种子广角三层与状态机体检卡》,
    and evaluates 100% of causal non-overlapping candidates on the 84D (`7x12`) K-MA dual-scale
    trajectory with trajectory-dominant weights (`65/20/15`, or `65:20` when anchor has 0 positive FSMs).
    """
    from .live_bar_window_scanner import scan_stage1_twins
    from .sample_loader import audit_sample_anchor, classify_triage_role
    from .strategy_native_distiller import (
        auto_select_positive_fsm_ids,
        probe_all_fsms_on_anchors,
        resolve_mounted_fsm_ids,
        resolve_same_tier_timeframes,
    )
    from .wide_context_features import (
        build_seed_phase_envelope,
        compute_phase_invariants,
        compute_process_trajectory_84d,
        resolve_near_trajectory_window_bars,
        resolve_trajectory_window_bars,
    )

    # 1. Normalize input sample(s) into a unified list of (doc, cache, override, is_mt4_flag)
    raw_inputs: list[tuple[dict[str, Any], SeriesFeatureCache, int | str | None, bool]] = []
    multi_items = list(samples) if samples is not None else (list(anchor_seeds) if anchor_seeds is not None else [])
    if multi_items:
        for idx_m, item in enumerate(multi_items):
            ov_i: int | str | None = anchor_override if len(multi_items) == 1 else None
            if isinstance(item, Mapping):
                clean_doc = _normalize_external_sample_doc(item)
                if "anchor_override" in item and item.get("anchor_override") is not None:
                    ov_i = item.get("anchor_override")
                if "cache" in item and isinstance(item["cache"], SeriesFeatureCache):
                    sc_i = item["cache"]
                elif seed_caches is not None and idx_m < len(seed_caches):
                    sc_i = seed_caches[idx_m]
                else:
                    bars = clean_doc.get("bars") or clean_doc.get("kline_bars") or []
                    if not bars:
                        raise ValueError(f"Sample mapping #{idx_m} missing 'cache' or 'bars'.")
                    e_idx = clean_doc.get("window_end_idx")
                    c_bars = bars[: int(e_idx) + 1] if e_idx is not None else bars
                    ots = np.array([int(b["time"]) for b in c_bars], dtype=np.int64)
                    diffs = np.diff(ots)
                    pos = diffs[diffs > 0]
                    step = int(np.median(pos)) if pos.size > 0 else 900
                    sc_i = SeriesFeatureCache.from_arrays(
                        open_ts=ots,
                        close_ts=ots + step,
                        open_p=np.array([float(b["open"]) for b in c_bars], dtype=np.float64),
                        high_p=np.array([float(b["high"]) for b in c_bars], dtype=np.float64),
                        low_p=np.array([float(b["low"]) for b in c_bars], dtype=np.float64),
                        close_p=np.array([float(b["close"]) for b in c_bars], dtype=np.float64),
                        symbol=str(clean_doc.get("symbol") or ""),
                        timeframe=str(clean_doc.get("timeframe") or ""),
                    )
                mt4_i = bool(is_mt4 or str(clean_doc.get("contract_id") or "").lower().startswith("mt4:"))
            else:
                raw_tok = str(item).strip()
                if "@" in raw_tok and not Path(raw_tok).exists():
                    raw_tok, ov_raw = raw_tok.rsplit("@", 1)
                    ov_i = int(ov_raw) if ov_raw.isdigit() else ov_raw
                clean_doc, sc_i = _load_sample_and_cache_from_json(
                    raw_tok,
                    domestic_archive=domestic_archive,
                    mt4_sqlite=mt4_sqlite,
                    samples_root=samples_root,
                )
                mt4_i = bool(is_mt4 or str(clean_doc.get("contract_id") or "").lower().startswith("mt4:"))
            raw_inputs.append((clean_doc, sc_i, ov_i, mt4_i))
    elif sample is not None and seed_cache is not None:
        clean_doc = _normalize_external_sample_doc(sample)
        mt4_i = bool(is_mt4 or str(clean_doc.get("contract_id") or "").lower().startswith("mt4:"))
        raw_inputs.append((clean_doc, seed_cache, anchor_override, mt4_i))
    else:
        raise ValueError("stage1-align requires either (sample, seed_cache) or non-empty samples / anchor_seeds.")

    # Single-sample suspected_bug short-circuit (preserved from SOP v3.1)
    first_role = classify_triage_role(raw_inputs[0][0])
    if len(raw_inputs) == 1 and first_role == "suspected_bug":
        out_bug = {
            "schema": "sop_v31_stage1_align_result_v1",
            "stage": "stage1_align",
            "channel": "sample_atlas",
            "task_id": str(task_id),
            "triage_role": "suspected_bug",
            "scan_status": "ROUTED_TO_BUG_INVESTIGATION",
            "zero_pnl_verified": True,
            "note": "样本归类为 suspected_bug，直接转入代码排查修复，不进形态检索。",
        }
        assert_stage1_zero_pnl_and_veto(out_bug)
        return out_bug

    # 2. Resolve explicit vs default --fms (default fallback (20, 35, 50) for G1 audit)
    is_fms_explicit = (fms is not None) if fms_explicit is None else bool(fms_explicit)
    candidate_fms: tuple[int, int, int] = (
        (int(fms[0]), int(fms[1]), int(fms[2])) if fms is not None else (20, 35, 50)
    )

    # 3. Step 1.1: Audit every anchor and causally featurize (18D + 84D K-MA + phase invariants)
    #    Note: >= 2025 samples/live cards ARE permitted in Stage 1 (strictly zero-PnL visual search only!).
    anchor_records: list[dict[str, Any]] = []
    audit_results: list[Any] = []
    for idx_a, (doc_a, sc_a, ov_a, mt4_a) in enumerate(raw_inputs):
        sgn_a = int(sgn) if (sgn is not None and len(raw_inputs) == 1) else _parse_direction(doc_a.get("direction"))
        if sgn_a not in (-1, 1):
            raise ValueError(
                f"Valid direction (+1/-1 or long/short) is required for stage1-align anchor #{idx_a}, got {sgn_a!r}"
            )
        aud_a = audit_sample_anchor(
            doc_a,
            sc_a,
            sgn_a,
            fms=candidate_fms,
            anchor_override=ov_a,
            is_mt4=mt4_a,
        )
        audit_results.append(aud_a)
        t_idx_a = int(aud_a.confirmed_idx)  # type: ignore[arg-type]
        sc_causal_a = _slice_cache_prefix(sc_a, t_idx_a + 1)
        f18_a = compute_wide_context_18d(sc_causal_a, t_idx_a, sgn_a, candidate_fms)
        t84_a = compute_process_trajectory_84d(sc_causal_a, t_idx_a, sgn_a, candidate_fms)
        pinv_a = compute_phase_invariants(sc_causal_a, t_idx_a, sgn_a, candidate_fms)
        anchor_records.append(
            {
                "anchor_id": str(doc_a.get("id") or aud_a.sample_id or f"seed_{idx_a}"),
                "symbol": str(doc_a.get("symbol") or sc_a.symbol),
                "timeframe": str(doc_a.get("timeframe") or sc_a.timeframe),
                "sgn": int(sgn_a),
                "anchor_idx": t_idx_a,
                "t_star": int(aud_a.confirmed_open_ts) if aud_a.confirmed_open_ts is not None else int(sc_a.open_ts[t_idx_a]),
                "anchor_close_ts": int(aud_a.confirmed_close_ts) if aud_a.confirmed_close_ts is not None else int(sc_a.close_ts[t_idx_a]),
                "anchor_mode": str(aud_a.anchor_mode),
                "is_mt4": bool(mt4_a),
                "fms": list(candidate_fms),
                "features_18": np.asarray(f18_a, dtype=np.float64),
                "trajectory_84": np.asarray(t84_a, dtype=np.float64),
                "phase_invariants": pinv_a,
                "fsm_vec": np.zeros(0, dtype=np.float64),
                "doc": doc_a,
                "cache": sc_a,
            }
        )

    locked_fms = candidate_fms
    win_bars = int(resolve_trajectory_window_bars(locked_fms))
    near_bars = int(resolve_near_trajectory_window_bars(locked_fms))

    # 3b. Resolve FSMs (default: auto-mount Top-4 positive frozen FSMs with pos_rate >= 50% strictly causally!)
    if mount_regimes is None and str(fsm_preset) == "auto_positive":
        mounted_fsms, probe_rows, probe_mat = auto_select_positive_fsm_ids(
            anchor_records, locked_fms, max_mounted=4, min_pos_rate=0.50
        )
        fsm_mount_mode = "auto_positive"
    else:
        mounted_fsms = resolve_mounted_fsm_ids(
            fsm_preset=fsm_preset,
            mount_regimes=mount_regimes,
            resolved_strategy_path=None,
        )
        probe_rows, probe_mat = probe_all_fsms_on_anchors(anchor_records, locked_fms)
        fsm_mount_mode = "explicit" if mount_regimes is not None else str(fsm_preset)

    for idx_a, rec_a in enumerate(anchor_records):
        rec_a["fsm_vec"] = np.array([float(probe_mat[fid][idx_a]) for fid in mounted_fsms], dtype=np.float64)

    # 3c. Build zero-magic-number Seed Cluster Phase Envelope (active iff M >= 3, asserts 100% golden seeds pass)
    seed_phase_envelope = build_seed_phase_envelope([a["phase_invariants"] for a in anchor_records])

    # 4. Same-tier timeframe isolation (unless explicitly overridden or --all-timeframes)
    if allowed_timeframes is not None:
        eff_allowed_tfs: tuple[str, ...] | None = tuple(str(t).strip() for t in allowed_timeframes if str(t).strip())
    else:
        eff_allowed_tfs = resolve_same_tier_timeframes(
            [str(a["timeframe"]) for a in anchor_records],
            all_timeframes=all_timeframes,
        )

    # 5. Pre-flight Hard Locks G1 -> G2 -> G3 + 《种子广角三层与状态机体检卡》
    preflight_diag = run_preflight_gates(
        task_id=task_id,
        channel="stage1_align",
        anchors=anchor_records,
        locked_fms=locked_fms,
        fms_explicit=is_fms_explicit,
        force_fms=force_fms,
        mounted_fsms=mounted_fsms,
        allow_zero_fsm=allow_zero_fsm,
        allowed_timeframes=eff_allowed_tfs,
        all_timeframes=all_timeframes,
        strategy_adapter=None,
        fsm_mount_mode=fsm_mount_mode,
        seed_phase_envelope=seed_phase_envelope,
        all_fsms_probe_precomputed=(probe_rows, probe_mat),
    )
    if preflight_only:
        return {
            "preflight_diagnosis": preflight_diag,
            "locked_fms": locked_fms,
            "allowed_timeframes": eff_allowed_tfs,
            "mounted_fsms": list(mounted_fsms),
            "fsm_mount_mode": fsm_mount_mode,
            "seed_phase_envelope": seed_phase_envelope,
            "anchor_records": anchor_records,
        }

    if base_table is None:
        raise ValueError("base_table is required when preflight_only=False.")

    preflight_path = write_preflight_diagnosis_json(
        preflight_diag,
        task_id=task_id,
        queues_dir=queues_dir,
        out_dir=out_dir,
    )

    # 6. Step 1.2: Full 84D K-MA dual-scale scan (NO Top-500 static truncation; adaptive phase envelope + positive FSM)
    primary_anchor = anchor_records[0]
    scan_res = scan_stage1_twins(
        base_table,
        seed_features_18=primary_anchor["features_18"],
        seed_trajectory_84=primary_anchor["trajectory_84"],
        seed_fms=locked_fms,
        seed_sgn=int(primary_anchor["sgn"]),
        window_mode=window_mode,
        top_pre_k=top_pre_k,
        top_out_k=top_out_k,
        elastic_top_k=elastic_top_k,
        non_overlap_bars=non_overlap_bars,
        wave_mode=wave_mode,
        include_cross_scale_appendix=include_cross_scale_appendix,
        scan_both_directions=scan_both_directions,
        allowed_timeframes=eff_allowed_tfs,
        allowed_markets=allowed_markets,
        allowed_source_kinds=allowed_source_kinds,
        scarcity_threshold=scarcity_threshold,
        min_true_twins=min_true_twins,
        min_warmup_bars=min_warmup_bars,
        seed_anchors=anchor_records,
        mounted_fsm_ids=mounted_fsms,
        seed_phase_envelope=seed_phase_envelope,
    )

    def _twin_to_wb_signal(tw: Any, is_appendix: bool = False) -> dict[str, Any]:
        dir_str = "long" if int(tw.sgn) > 0 else "short"
        fms_list = [int(x) for x in tw.fms]
        tag_prefix = "[跨尺标附录] " if is_appendix else ""
        _src_cid = str(tw.contract_id)
        _is_mt4_tw = str(tw.market).lower() == "mt4" or _src_cid.lower().startswith("mt4:")
        _wb_symbol = _src_cid.removeprefix("tianqin:").removeprefix("mt4:")
        _wb_cid = _src_cid if _src_cid.startswith(("mt4:", "tianqin:")) else (("mt4:" if _is_mt4_tw else "tianqin:") + _wb_symbol)
        _actual_span = int(tw.bar_idx) - max(0, int(tw.bar_idx) - int(tw.window_bars)) + 1
        near_aid = str(getattr(tw, "nearest_anchor_id", "") or primary_anchor["anchor_id"])
        d_fsm_val = float(getattr(tw, "d_fsm", 0.0))
        return {
            "signal_id": re.sub(r"[^A-Za-z0-9_.-]", "_", str(tw.candidate_id)),  # URL-safe: Workbench card API 404s on ':' '@'
            "symbol": _wb_symbol,
            "contract_id": _wb_cid,
            "source_contract_id": _src_cid,
            "scoring_contract_id": _src_cid,
            "candidate_uid": f"{task_id}:{_src_cid}:{tw.timeframe}:{tw.t_star_close}",
            "run_id": task_id, "rank_index": int(tw.rank),
            "scoring_window_start_ts": int(tw.highlight_start_ts),
            "scoring_decision_ts": int(tw.t_star_close), "scoring_span_bars": _actual_span,
            "active_ma_periods": fms_list,
            "role_assignment": {"trigger": fms_list[:1], "context": fms_list[1:]},
            "name": _wb_symbol,
            "timeframe": str(tw.timeframe),
            "micro_tf": str(tw.timeframe),
            "macro_tf": str(tw.timeframe),
            "signal_time": int(tw.t_star),
            "anchor_t_star": int(tw.t_star),
            "anchor_t_star_close": int(tw.t_star_close),
            "representative_confirmed_at": tw.representative_confirmed_at,
            "wave_first_eligible_ts": tw.wave_first_eligible_ts,
            "wave_span_bars": tw.wave_span_bars,
            "bar_idx": int(tw.bar_idx),
            "highlight_window_start_ts": int(tw.highlight_start_ts),
            "highlight_window_end_ts": int(tw.highlight_end_ts),
            "highlight_window_bars": int(tw.window_bars),
            "direction": dir_str,
            "market": str(tw.market),
            "source_kind": str(tw.source_kind),
            "nearest_anchor_id": near_aid,
            "pair_role": (
                f"{tag_prefix}#{int(tw.rank):02d} 近邻({near_aid}) | 波段 {tw.wave_span_bars} 棒 | 综合距={float(tw.d_final):.3f} | "
                f"轨迹={float(tw.d_traj):.3f} | 广角={float(tw.d_wide_quantile):.3f} | FSM={d_fsm_val:.3f}"
            ),
            "highlight_mas": {"micro": sorted({3, 5, 10, 20, 35, 50, 60, *fms_list})},
            "strategy_id": f"stage1_align_{task_id}",
            "geometry_metrics": {
                "rank": int(tw.rank),
                "nearest_anchor_id": near_aid,
                "d_final": round(float(tw.d_final), 5),
                "d_traj": round(float(tw.d_traj), 5),
                "d_shape": round(float(tw.d_shape), 5),
                "d_rhythm": round(float(tw.d_rhythm), 5),
                "d_wide_quantile": round(float(tw.d_wide_quantile), 5),
                "d_fsm": round(d_fsm_val, 5),
            },
        }

    wb_signals = [_twin_to_wb_signal(tw, is_appendix=False) for tw in scan_res.top_twins]
    wb_appendix = [_twin_to_wb_signal(tw, is_appendix=True) for tw in scan_res.cross_scale_appendix]
    nearest_dist: dict[str, int] = {str(a["anchor_id"]): 0 for a in anchor_records}
    for s_wb in wb_signals:
        aid_s = str(s_wb["nearest_anchor_id"])
        nearest_dist[aid_s] = nearest_dist.get(aid_s, 0) + 1

    seed_anchor_meta = {
        "sample_id": ",".join(str(a["anchor_id"]) for a in anchor_records),
        "golden_anchor_ids": [str(a["anchor_id"]) for a in anchor_records],
        "symbol": ",".join(dict.fromkeys(str(a["symbol"]) for a in anchor_records)),
        "timeframe": ",".join(dict.fromkeys(str(a["timeframe"]) for a in anchor_records)),
        "sgn": int(primary_anchor["sgn"]),
        "t_star": int(primary_anchor["t_star"]),
        "t_star_close": int(primary_anchor["anchor_close_ts"]),
        "anchor_idx": int(primary_anchor["anchor_idx"]),
        "anchor_mode": str(primary_anchor["anchor_mode"]),
        "fms": list(locked_fms),
        "trajectory_dim": 84,
        "trajectory_window_bars": int(win_bars),
        "trajectory_near_window_bars": int(near_bars),
        "mounted_fsms": list(mounted_fsms),
        "fsm_mount_mode": fsm_mount_mode,
        "allowed_timeframes": list(eff_allowed_tfs) if eff_allowed_tfs is not None else "ALL",
        "triage_role": str(first_role),
        "scan_source": f"{window_mode} (<= 2024-12-31 compact OHLC base table)",
    }

    funnel_dict = {
        **scan_res.funnel.to_dict(),
        "mounted_fsms": list(mounted_fsms),
        "fsm_mount_mode": fsm_mount_mode,
        "allowed_timeframes": list(eff_allowed_tfs) if eff_allowed_tfs is not None else "ALL",
        "nearest_anchor_distribution": nearest_dist,
    }

    queue_doc = build_stage1_alignment_queue_doc(
        task_id=task_id,
        channel="sample_atlas",
        title=f"阶段1眼机对齐队列 · {task_id} ({locked_fms[0]}-{locked_fms[1]}-{locked_fms[2]})",
        note=(
            f"零盈亏眼机对齐队列：锁定三线尺标 {locked_fms[0]}-{locked_fms[1]}-{locked_fms[2]}，"
            f"84D(7x12) K-MA 双尺度序时张量(W={win_bars}/W_near={near_bars})，锚点数={len(anchor_records)}，"
            f"正向挂载状态机({fsm_mount_mode})={list(mounted_fsms)}，扫描窗 {window_mode}（<= 2024-12-31）。状态={scan_res.status}。"
        ),
        seed_anchor=seed_anchor_meta,
        funnel=funnel_dict,
        scan_status=str(scan_res.status),
        signals=wb_signals,
        cross_scale_appendix=wb_appendix,
    )
    queue_path = write_stage1_alignment_queue(queue_doc, queues_dir=queues_dir)

    result: dict[str, Any] = {
        "schema": "sop_v31_stage1_align_result_v1",
        "stage": "stage1_align",
        "channel": "sample_atlas",
        "task_id": str(task_id),
        "triage_role": str(first_role),
        "alignment_session_hash": queue_doc["alignment_session_hash"],
        "queue_path": str(queue_path),
        "anchor_audit": audit_results[0].to_dict(),
        "anchor_audits": [ar.to_dict() for ar in audit_results],
        "seed_anchor": seed_anchor_meta,
        "golden_anchor_ids": [str(a["anchor_id"]) for a in anchor_records],
        "mounted_fsms": list(mounted_fsms),
        "fsm_mount_mode": fsm_mount_mode,
        "seed_phase_envelope": dict(seed_phase_envelope),
        "allowed_timeframes": list(eff_allowed_tfs) if eff_allowed_tfs is not None else "ALL",
        "nearest_anchor_distribution": nearest_dist,
        "preflight_diagnosis": preflight_diag,
        "preflight_diagnosis_path": str(preflight_path) if preflight_path is not None else None,
        "scan_status": str(scan_res.status),
        "rank15_d_final": scan_res.rank15_d_final,
        "scarcity_threshold": float(scan_res.scarcity_threshold),
        "scarcity_message": str(scan_res.scarcity_message),
        "funnel": funnel_dict,
        "seed_vs_top10_geometry": dict(scan_res.seed_vs_top10_geometry),
        "signals": wb_signals,
        "cross_scale_appendix": wb_appendix,
        "zero_pnl_verified": True,
    }
    result["stage1_report_md"] = render_stage1_alignment_report_md(result)
    assert_stage1_zero_pnl_and_veto(result, text_report=result["stage1_report_md"])
    return result


def _evaluate_dissection_panels(
    *,
    task_id: str,
    role: str,
    locked_fms: tuple[int, int, int],
    base_table: Any,
    twins: Sequence[Any],
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    ledger_path: Path | str | None = None,
    record_to_ledger: bool = False,
    scratch_k_star: int = 3,
    n_boot_wrc: int = 400,
) -> dict[str, Any]:
    """Core 4-dimensional Stage 2 dissection evaluator shared by `stage2-dissect` and `fast-triage`."""
    from ..phase3_relay.cusum_changepoint import CUSUM_PROBE_CN_NAME, CUSUM_PROBE_NAME, compute_cusum_breakout_surge
    from ..phase3_relay.wrc_ledger_gate import evaluate_multiple_testing_gate, record_rule_or_probe_trial_to_ledger
    from .wide_context_features import compute_process_trajectory_84d, summarize_trajectory_derivatives

    # Build fast lookup from (market, source_kind, symbol, contract_id, timeframe) -> entry
    # plus contract-id and domestic real-contract bridging lookup (fixes P-07 + Workbench contract_id rewrite).
    entry_lookup: dict[tuple[str, str, str, str, str], Any] = {}
    entry_by_cid_tf: dict[tuple[str, str], Any] = {}
    entry_fallback: dict[tuple[str, str], Any] = {}
    domestic_contracts_by_sym_tf: dict[tuple[str, str], list[Any]] = {}
    eligible_entries_by_mkt_sym_tf: dict[tuple[str, str, str], list[Any]] = {}

    for ent in base_table.entries:
        is_mt4 = str(ent.market).lower() == "mt4" or str(ent.source_kind).lower() == "mt4"
        assert_no_post_2024_timestamps(
            ent.cache.close_ts,
            markets=(["mt4"] * ent.cache.n if is_mt4 else None),
            context=f"stage2_dissect_entry:{ent.symbol}:{ent.timeframe}",
        )
        key = (str(ent.market), str(ent.source_kind), str(ent.symbol), str(ent.contract_id), str(ent.timeframe))
        entry_lookup[key] = ent
        entry_by_cid_tf[(str(ent.contract_id), str(ent.timeframe))] = ent
        entry_fallback[(str(ent.symbol), str(ent.timeframe))] = ent
        norm_s = str(ent.symbol).upper() if is_mt4 else _normalize_domestic_sym(ent.symbol)
        if is_mt4:
            eligible_entries_by_mkt_sym_tf.setdefault(("mt4", norm_s, str(ent.timeframe)), []).append(ent)
        elif is_constitutional_domestic_symbol(norm_s) and str(ent.source_kind) != "futures_index":
            domestic_contracts_by_sym_tf.setdefault((norm_s, str(ent.timeframe)), []).append(ent)
            eligible_entries_by_mkt_sym_tf.setdefault(("domestic", norm_s, str(ent.timeframe)), []).append(ent)

    for c_list in domestic_contracts_by_sym_tf.values():
        # Cached legacy entries lack dominance dates but end at each roll.
        c_list.sort(key=lambda e: (int(e.cache.close_ts[-1]), int(e.cache.open_ts[0]), e.contract_id)
                    if e.cache.n else (0, 0, e.contract_id))

    def _bridge_domestic_index_to_real_contract(
        norm_sym: str,
        tf_str: str,
        sig_ts: int,
        confirmation: int | None,
    ) -> tuple[Any, int] | None:
        """Bridge a Stage 1 `futures_index` twin timestamp onto the active real `futures_contracts` entry."""
        if sig_ts <= 0:
            return None
        cands = domestic_contracts_by_sym_tf.get((norm_sym, tf_str)) or []
        best_match: tuple[int, Any, int] | None = None
        decision_ts = confirmation or sig_ts
        for cand_ent in cands:
            if cand_ent.dominant_start_ts is not None and decision_ts < cand_ent.dominant_start_ts:
                continue
            if cand_ent.dominant_end_excl is not None and decision_ts >= cand_ent.dominant_end_excl:
                continue
            if confirmation:
                closes = cand_ent.cache.close_ts
                idx = int(np.searchsorted(closes, confirmation))
                if not len(closes) or confirmation < closes[0] or confirmation > closes[-1]:
                    continue
                if idx + 1 >= len(closes) or closes[idx] != confirmation:
                    return None
                return cand_ent, idx
            ots = cand_ent.cache.open_ts
            if cand_ent.cache.n < 2:
                continue
            tf_tol = max(int(cand_ent.cache.tf_seconds or 60), 60)
            if sig_ts < int(ots[0]) - tf_tol or sig_ts > int(ots[-1]) + tf_tol:
                continue
            pos = int(np.searchsorted(ots, sig_ts, side="left"))
            for p_i in (pos - 1, pos):
                if 0 <= p_i < cand_ent.cache.n - 1:
                    diff_s = abs(int(ots[p_i]) - sig_ts)
                    if diff_s <= tf_tol:
                        if best_match is None or diff_s < best_match[0]:
                            best_match = (diff_s, cand_ent, int(p_i))
        if best_match is None:
            return None
        return best_match[1], best_match[2]

    series_cache_map: dict[tuple[str, str, str, str, str], Any] = {}
    evaluated_dom: list[dict[str, Any]] = []
    evaluated_mt4: list[dict[str, Any]] = []
    excluded_domestic_symbols: set[str] = set()
    excluded_index_count = 0
    index_bridged_to_contract_count = 0

    for tw in twins:
        market = str(tw.market if hasattr(tw, "market") else tw.get("market", "domestic"))
        src_kind = str(tw.source_kind if hasattr(tw, "source_kind") else tw.get("source_kind", "futures_contracts"))
        sym = str(tw.symbol if hasattr(tw, "symbol") else tw.get("symbol", ""))
        # Prefer `source_contract_id` when present so Workbench-rewritten `tianqin:KQ.i@...` cards still hit real contracts.
        cid = str(
            tw.contract_id
            if hasattr(tw, "contract_id")
            else (tw.get("source_contract_id") or tw.get("contract_id") or sym)
        )
        tf = str(tw.timeframe if hasattr(tw, "timeframe") else tw.get("timeframe", ""))
        bar_idx = int(tw.bar_idx if hasattr(tw, "bar_idx") else tw.get("bar_idx", -1))
        sig_ts = int(
            tw.t_star
            if hasattr(tw, "t_star")
            else (tw.get("anchor_t_star") or tw.get("signal_time") or 0)
        )
        sgn = int(tw.sgn if hasattr(tw, "sgn") else (1 if str(tw.get("direction", "long")) == "long" else -1))
        is_mt4 = (market.lower() == "mt4") or (src_kind.lower() == "mt4") or cid.lower().startswith("mt4:")

        confirmation = (tw.get("representative_confirmed_at") if isinstance(tw, Mapping)
                        else getattr(tw, "representative_confirmed_at", None))
        # Constitutional Iron Rule 11 + All_15 lock: domestic Stage 2 PnL MUST use real main contracts in All_15 (0 au/ag).
        # If Stage 1 emitted a `futures_index` twin, bridge it by timestamp onto the real main contract in `base_table`.
        ent = None
        if not is_mt4:
            norm_sym_tw = _normalize_domestic_sym(sym)
            if not is_constitutional_domestic_symbol(norm_sym_tw):
                excluded_domestic_symbols.add(norm_sym_tw)
                continue
            is_idx_twin = (
                src_kind == "futures_index"
                or cid.startswith("KQ.i@")
                or cid.startswith("tianqin:KQ.i@")
            )
            if is_idx_twin:
                bridged = _bridge_domestic_index_to_real_contract(norm_sym_tw, tf, sig_ts, confirmation)
                if bridged is None:
                    excluded_index_count += 1
                    continue
                ent, bar_idx = bridged
                src_kind = str(ent.source_kind)
                cid = str(ent.contract_id)
                sym = str(ent.symbol)
                index_bridged_to_contract_count += 1
            else:
                k5 = (market, src_kind, norm_sym_tw, cid, tf)
                ent = (
                    entry_lookup.get((market, src_kind, sym, cid, tf))
                    or entry_lookup.get(k5)
                    or entry_by_cid_tf.get((cid, tf))
                    or entry_fallback.get((norm_sym_tw, tf))
                    or entry_fallback.get((sym, tf))
                )
        else:
            k5 = (market, src_kind, sym, cid, tf)
            ent = entry_lookup.get(k5) or entry_by_cid_tf.get((cid, tf)) or entry_fallback.get((sym, tf))

        if ent is not None and confirmation:
            # A reviewed segment winner is observable only at the confirming close.
            bar_idx = int(np.searchsorted(ent.cache.close_ts, confirmation))
            if bar_idx >= ent.cache.n or ent.cache.close_ts[bar_idx] != confirmation:
                continue
        if ent is None or bar_idx < 0 or bar_idx + 1 >= ent.cache.n:
            continue
        k5_eff = (str(ent.market), str(ent.source_kind), str(ent.symbol), str(ent.contract_id), str(ent.timeframe))
        if k5_eff not in series_cache_map:
            series_cache_map[k5_eff] = _cache_to_ohlcv_series(
                ent.cache, symbol=str(ent.symbol), contract_id=str(ent.contract_id), timeframe=str(ent.timeframe), is_mt4=is_mt4
            )
        ser = series_cache_map[k5_eff]
        sub_ser = None
        if sub_series_map is not None:
            sub_ser = sub_series_map.get((cid, tf)) or sub_series_map.get((sym, tf)) or sub_series_map.get((_normalize_domestic_sym(sym), tf))

        sim = _simulate_single_event_all_exits(
            ser,
            ent.cache,
            bar_idx,
            sgn,
            locked_fms,
            sub_series=sub_ser,
            scratch_k_star=scratch_k_star,
        )
        if sim is None:
            continue

        f18 = (
            np.asarray(tw.features_18, dtype=np.float64)
            if hasattr(tw, "features_18") and tw.features_18 is not None
            else compute_wide_context_18d(ent.cache, bar_idx, sgn, locked_fms)
        )
        t84 = (
            np.asarray(tw.trajectory_84, dtype=np.float64)
            if hasattr(tw, "trajectory_84") and tw.trajectory_84 is not None
            else (
                np.asarray(tw.trajectory_32, dtype=np.float64)
                if hasattr(tw, "trajectory_32") and tw.trajectory_32 is not None
                else compute_process_trajectory_84d(ent.cache, bar_idx, sgn, locked_fms)
            )
        )
        derivs = summarize_trajectory_derivatives(t84)
        cusum_val = float(compute_cusum_breakout_surge(ent.cache, bar_idx, sgn, locked_fms))
        close_ts_i = int(ent.cache.close_ts[bar_idx])
        yr = int(dt.datetime.fromtimestamp(close_ts_i, tz=dt.timezone.utc).year)

        rec = {
            "symbol": _normalize_domestic_sym(ent.symbol) if not is_mt4 else str(ent.symbol).upper(),
            "contract_id": str(ent.contract_id),
            "timeframe": tf,
            "market": "mt4" if is_mt4 else "domestic",
            "bar_idx": bar_idx,
            "close_ts": close_ts_i,
            "year": yr,
            "sgn": sgn,
            "d_final": float(tw.d_final if hasattr(tw, "d_final") else tw.get("d_final", 0.0)),
            "features_18": f18,
            "traj_derivatives": derivs,
            "cusum_breakout_surge": cusum_val,
            **sim,
        }
        if is_mt4:
            evaluated_mt4.append(rec)
        else:
            evaluated_dom.append(rec)

    all_eval = evaluated_dom + evaluated_mt4

    # ---------------- Panel 1: Exit-Agnostic MFE/MAE Edge (H in 4, 8, 16, 32, 64) ----------------
    # Compute true stratified non-overlapping market baseline matched by `(market, symbol, timeframe, sgn)`
    # (fixes P-07 where `base_h_means` was hardcoded to 0.0).
    base_h_means: dict[int, float] = {h: 0.0 for h in EXIT_AGNOSTIC_HORIZONS}
    baseline_n_anchors = 0
    baseline_method = "no_events"
    if all_eval:
        strata_counts: dict[tuple[str, str, str, int], int] = {}
        for r in all_eval:
            sk = (str(r["market"]), str(r["symbol"]), str(r["timeframe"]), int(r["sgn"]))
            strata_counts[sk] = strata_counts.get(sk, 0) + 1
        max_h_val = max(EXIT_AGNOSTIC_HORIZONS)
        weighted_sum_h: dict[int, float] = {h: 0.0 for h in EXIT_AGNOSTIC_HORIZONS}
        weight_tot_h: dict[int, float] = {h: 0.0 for h in EXIT_AGNOSTIC_HORIZONS}

        for (mkt_s, sym_s, tf_s, sgn_s), cnt_s in strata_counts.items():
            ents_s = eligible_entries_by_mkt_sym_tf.get((mkt_s, sym_s, tf_s)) or []
            if not ents_s:
                continue
            stratum_rets: dict[int, list[float]] = {h: [] for h in EXIT_AGNOSTIC_HORIZONS}
            is_mt4_s = mkt_s == "mt4"
            for b_ent in ents_s:
                sc = b_ent.cache
                if sc.n < 25:
                    continue
                k5_b = (str(b_ent.market), str(b_ent.source_kind), str(b_ent.symbol), str(b_ent.contract_id), str(b_ent.timeframe))
                if k5_b not in series_cache_map:
                    series_cache_map[k5_b] = _cache_to_ohlcv_series(
                        sc, symbol=str(b_ent.symbol), contract_id=str(b_ent.contract_id), timeframe=str(b_ent.timeframe), is_mt4=is_mt4_s
                    )
                b_ser = series_cache_map[k5_b]
                min_b = 65 if sc.n > 90 else max(15, sc.n // 4)
                stride_b = max(16, min(max_h_val, max(16, (sc.n - min_b) // 8)))
                for t_b in range(min_b, sc.n - 2, stride_b):
                    r_st_b, _, _ = _compute_causal_r_struct(b_ser, sc, t_b, sgn_s)
                    if r_st_b <= 1e-9:
                        continue
                    ent_px_b = float(b_ser.open[t_b + 1])
                    d_b = float(sgn_s)
                    baseline_n_anchors += 1
                    for h in EXIT_AGNOSTIC_HORIZONS:
                        j_h = min(sc.n - 1, t_b + h)
                        stratum_rets[h].append(float(d_b * (float(b_ser.close[j_h]) - ent_px_b) / r_st_b))
            for h in EXIT_AGNOSTIC_HORIZONS:
                if stratum_rets[h]:
                    weighted_sum_h[h] += float(cnt_s) * float(np.mean(stratum_rets[h]))
                    weight_tot_h[h] += float(cnt_s)

        for h in EXIT_AGNOSTIC_HORIZONS:
            if weight_tot_h[h] > 0.0:
                base_h_means[h] = float(weighted_sum_h[h] / weight_tot_h[h])
        baseline_method = (
            "stratified_non_overlapping_same_symbol_tf_dir"
            if baseline_n_anchors > 0
            else "unavailable_zero_baseline_anchors"
        )

    panel_1_horizons: dict[str, Any] = {}
    for h in EXIT_AGNOSTIC_HORIZONS:
        if all_eval:
            mfes = np.array([r["horizons"][h]["mfe_r"] for r in all_eval], dtype=np.float64)
            maes = np.array([r["horizons"][h]["mae_r"] for r in all_eval], dtype=np.float64)
            hit2 = np.array([1.0 if r["horizons"][h]["hit_2r_before_minus_1r"] else 0.0 for r in all_eval], dtype=np.float64)
            raws = np.array([r["horizons"][h]["raw_ret_r"] for r in all_eval], dtype=np.float64)
            p1_h = {
                "n_events": len(all_eval),
                "mfe_r": {
                    "p25": round(float(np.percentile(mfes, 25)), 4),
                    "median": round(float(np.percentile(mfes, 50)), 4),
                    "p75": round(float(np.percentile(mfes, 75)), 4),
                    "mean": round(float(np.mean(mfes)), 4),
                },
                "mae_r": {
                    "p25": round(float(np.percentile(maes, 25)), 4),
                    "median": round(float(np.percentile(maes, 50)), 4),
                    "p75": round(float(np.percentile(maes, 75)), 4),
                    "mean": round(float(np.mean(maes)), 4),
                },
                "p_hit_2r_before_minus_1r": round(float(np.mean(hit2)), 4),
                "mean_raw_ret_r": round(float(np.mean(raws)), 4),
                "baseline_mean_r": round(float(base_h_means[h]), 4),
                "delta_edge_r": round(float(np.mean(raws) - base_h_means[h]), 4),
            }
        else:
            p1_h = {
                "n_events": 0,
                "mfe_r": {"p25": 0.0, "median": 0.0, "p75": 0.0, "mean": 0.0},
                "mae_r": {"p25": 0.0, "median": 0.0, "p75": 0.0, "mean": 0.0},
                "p_hit_2r_before_minus_1r": 0.0,
                "mean_raw_ret_r": 0.0,
                "baseline_mean_r": 0.0,
                "delta_edge_r": 0.0,
            }
        panel_1_horizons[str(h)] = p1_h

    panel_1 = {
        "horizons": panel_1_horizons,
        "n_domestic_events": len(evaluated_dom),
        "n_mt4_events": len(evaluated_mt4),
        "index_bridged_to_contract_count": int(index_bridged_to_contract_count),
        "excluded_unbridged_index_count": int(excluded_index_count),
        "baseline_n_anchors": int(baseline_n_anchors),
        "baseline_method": baseline_method,
    }

    # ---------------- Panel 2: Stop-Ticks Friction Tiers x 0-cost/1t/2t x 5 Exits + 3D Slices ----------------
    def _build_5exit_table(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        if not rows:
            return {ex: _summarize_r_array(np.empty(0), np.empty(0), np.empty(0)) for ex in FIVE_EXIT_NAMES}
        base_r2 = np.array([r["exits"]["wide_trail_3p"]["net_2t_r"] for r in rows], dtype=np.float64)
        out_5: dict[str, Any] = {}
        for ex in FIVE_EXIT_NAMES:
            r0 = np.array([r["exits"][ex]["net_0t_r"] for r in rows], dtype=np.float64)
            r1 = np.array([r["exits"][ex]["net_1t_r"] for r in rows], dtype=np.float64)
            r2 = np.array([r["exits"][ex]["net_2t_r"] for r in rows], dtype=np.float64)
            out_5[ex] = _summarize_r_array(r0, r1, r2, baseline_r2=base_r2)
            if ex == "trial_scratch_split50_cusum":
                out_5[ex]["intrabar_sl_blocked_scratch_count"] = int(
                    sum(1 for r in rows if r["exits"][ex].get("intrabar_sl_blocked_scratch"))
                )
                out_5[ex]["split_50_activated_count"] = int(
                    sum(1 for r in rows if r["exits"][ex].get("split_50_activated"))
                )
        return out_5

    primary_rows = evaluated_dom if evaluated_dom else all_eval
    stop_ticks_tiers: dict[str, Any] = {}
    for tier_name in ("Tier-A", "Tier-B", "Tier-C", "ALL"):
        sub = primary_rows if tier_name == "ALL" else [r for r in primary_rows if r["friction_tier"] == tier_name]
        stop_ticks_tiers[tier_name] = {
            "n_trades": len(sub),
            "exits_5way": _build_5exit_table(sub),
        }

    short_tfs = {"3m", "5m", "10m", "15m"}
    slices_3d = {
        "by_tf_bucket": {
            "short_3m_15m": _build_5exit_table([r for r in primary_rows if r["timeframe"] in short_tfs]),
            "swing_30m_240m": _build_5exit_table([r for r in primary_rows if r["timeframe"] not in short_tfs]),
        },
        "by_river_align": {
            "with_river": _build_5exit_table([r for r in primary_rows if float(r["features_18"][13]) > 0.0]),
            "counter_river": _build_5exit_table([r for r in primary_rows if float(r["features_18"][13]) <= 0.0]),
        },
        "by_wall_dist": {
            "wall_lt_2p5_atr": _build_5exit_table([r for r in primary_rows if float(r["features_18"][14]) < 2.5]),
            "wall_ge_2p5_atr": _build_5exit_table([r for r in primary_rows if float(r["features_18"][14]) >= 2.5]),
        },
    }

    # Negative-avoid Hard Veto 0x vs Soft Downweight 0.5x fat-tail guard
    neg_avoid_guard: dict[str, Any] | None = None
    if primary_rows and (role == "negative_avoid" or len(primary_rows) >= 5):
        r2_all = np.array([r["exits"]["wide_trail_3p"]["net_2t_r"] for r in primary_rows], dtype=np.float64)
        dists_all = np.array([r["d_final"] for r in primary_rows], dtype=np.float64)
        thr_q = float(np.quantile(dists_all, 0.25)) if dists_all.size > 0 else 0.38
        in_core = dists_all <= thr_q
        r2_veto = np.where(in_core, 0.0, r2_all)
        r2_soft = np.where(in_core, 0.5 * r2_all, r2_all)
        neg_avoid_guard = {
            "n_total": int(r2_all.size),
            "n_matched_core": int(np.sum(in_core)),
            "baseline_net_2t_r": round(float(np.sum(r2_all)), 4),
            "baseline_winsorized_95_2t_r": round(float(compute_winsorized_top_pct_net_r(r2_all, top_pct=0.05, cap_r=1.90)), 4),
            "hard_veto_0x": {
                "net_2t_r": round(float(np.sum(r2_veto)), 4),
                "winsorized_95_2t_r": round(float(compute_winsorized_top_pct_net_r(r2_veto, top_pct=0.05, cap_r=1.90)), 4),
                "top5pct_fat_tail_r_retention": round(_compute_fat_tail_retention(r2_all, r2_veto), 4),
            },
            "soft_downweight_0p5x": {
                "net_2t_r": round(float(np.sum(r2_soft)), 4),
                "winsorized_95_2t_r": round(float(compute_winsorized_top_pct_net_r(r2_soft, top_pct=0.05, cap_r=1.90)), 4),
                "top5pct_fat_tail_r_retention": round(_compute_fat_tail_retention(r2_all, r2_soft), 4),
            },
        }

    panel_2 = {
        "domestic_constitutional_symbols": sorted({r["symbol"] for r in evaluated_dom}),
        "excluded_domestic_symbols": sorted(excluded_domestic_symbols),
        "excluded_domestic_index_count": int(excluded_index_count),
        "stop_ticks_tiers": stop_ticks_tiers,
        "exits_5way": _build_5exit_table(primary_rows),
        "slices_3d": slices_3d,
        "negative_avoid_fat_tail_guard": neg_avoid_guard,
        "mt4_track": {
            "n_trades": len(evaluated_mt4),
            "symbols": sorted({r["symbol"] for r in evaluated_mt4}),
            "exits_5way": _build_5exit_table(evaluated_mt4),
        },
    }

    # ---------------- Panel 3: Big Winners (Top-25%) vs Fast Stops Watershed Top-5 (+ CUSUM) ----------------
    watershed_names = list(CORE_18_FEATURE_NAMES) + [
        "traj_cohesion_duration",
        "traj_slope_smoothness",
        "traj_slow_adherence",
        CUSUM_PROBE_NAME,
    ]
    watershed_cn = {
        **CORE_18_CN_LABELS,
        "traj_cohesion_duration": "32维轨迹粘合持续度",
        "traj_slope_smoothness": "32维中线坡度平滑度",
        "traj_slow_adherence": "32维慢线贴合度",
        CUSUM_PROBE_NAME: CUSUM_PROBE_CN_NAME,
    }
    watershed_rows: list[dict[str, Any]] = []
    cusum_metrics_entry: dict[str, Any] | None = None
    if len(all_eval) >= 4:
        ord_eval = sorted(all_eval, key=lambda r: int(r["close_ts"]))
        r_perf = np.array([r["exits"]["wide_trail_3p"]["net_2t_r"] for r in ord_eval], dtype=np.float64)
        q75 = float(np.percentile(r_perf, 75.0))
        is_win = r_perf >= q75
        is_fast = np.array([bool(r["fast_stop"]) for r in ord_eval], dtype=bool)
        if int(np.sum(is_fast)) < 2:
            q25 = float(np.percentile(r_perf, 25.0))
            is_fast = (r_perf <= q25) & (~is_win)
        sub_mask = is_win | is_fast
        if int(np.sum(is_win)) >= 1 and int(np.sum(is_fast)) >= 1:
            mat_22 = np.vstack(
                [
                    np.concatenate(
                        [
                            r["features_18"],
                            np.array(
                                [
                                    r["traj_derivatives"]["traj_cohesion_duration"],
                                    r["traj_derivatives"]["traj_slope_smoothness"],
                                    r["traj_derivatives"]["traj_slow_adherence"],
                                    r["cusum_breakout_surge"],
                                ],
                                dtype=np.float64,
                            ),
                        ]
                    )
                    for r in ord_eval
                ]
            )
            y_bin = is_win[sub_mask].astype(np.int32)
            mat_sub = mat_22[sub_mask]
            for j_f, fname in enumerate(watershed_names):
                col_w = mat_22[is_win, j_f]
                col_l = mat_22[is_fast, j_f]
                m_w = float(np.mean(col_w))
                m_l = float(np.mean(col_l))
                v_w = float(np.var(col_w)) if col_w.size > 1 else 0.0
                v_l = float(np.var(col_l)) if col_l.size > 1 else 0.0
                pooled_sd = max(float(np.sqrt(0.5 * (v_w + v_l))), 1e-6)
                cohens_d = float((m_w - m_l) / pooled_sd)
                oof_auc = _purged_oof_1d_auc(mat_sub[:, j_f], y_bin)
                tear_idx = float(abs(cohens_d) * max(0.0, oof_auc - 0.5) * 2.0)
                item_ws = {
                    "feature": fname,
                    "cn_name": watershed_cn.get(fname, fname),
                    "winner_median": round(float(np.median(col_w)), 4),
                    "fast_stop_median": round(float(np.median(col_l)), 4),
                    "cohens_d": round(cohens_d, 4),
                    "purged_oof_auc": round(oof_auc, 4),
                    "tear_index": round(tear_idx, 4),
                }
                watershed_rows.append(item_ws)
                if fname == CUSUM_PROBE_NAME:
                    cusum_metrics_entry = item_ws
            watershed_rows.sort(key=lambda d: (abs(d["cohens_d"]) + d["tear_index"]), reverse=True)

    panel_3 = {
        "n_big_winners": int(sum(1 for r in all_eval if r["exits"]["wide_trail_3p"]["net_2t_r"] > 0)),
        "n_fast_stops": int(sum(1 for r in all_eval if r["fast_stop"])),
        "feature_pool_names": watershed_names,
        "top5_features": watershed_rows[:5],
        "cusum_breakout_surge": cusum_metrics_entry,
    }

    # ---------------- Panel 4: Refinement Plan, 2016-2022 / 2016-2024 Blind Check & WRC/SPA Gate ----------------
    ord_primary = sorted(primary_rows, key=lambda r: int(r["close_ts"]))
    dev_rows = [r for r in ord_primary if r["year"] in (2023, 2024)]
    blind_rows = [r for r in ord_primary if 2016 <= r["year"] <= 2022]
    full_rows = [r for r in ord_primary if 2016 <= r["year"] <= 2024]

    # Pick top watershed feature on dev_rows (or fallback to all primary_rows <= 2024)
    fit_rows = dev_rows if len(dev_rows) >= 6 else ord_primary
    best_ws = watershed_rows[0] if watershed_rows else None
    rule_desc = "Tier-A(>=16t) + trial_scratch_split50_cusum"
    if best_ws is not None:
        rule_desc = f"{best_ws['feature']} ({best_ws['cn_name']}) + Tier-A(>=16t)"

    def _apply_tier_a_rule(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        if not rows:
            return {"n_trades": 0, "baseline_net_2t_r": 0.0, "refined_net_2t_r": 0.0}
        b_r2 = np.array([r["exits"]["wide_trail_3p"]["net_2t_r"] for r in rows], dtype=np.float64)
        t_r2 = np.array(
            [
                r["exits"]["trial_scratch_split50_cusum"]["net_2t_r"] if r["friction_tier"] != "Tier-C" else 0.0
                for r in rows
            ],
            dtype=np.float64,
        )
        return {
            "n_trades": len(rows),
            "n_kept": int(sum(1 for r in rows if r["friction_tier"] != "Tier-C")),
            "baseline_net_2t_r": round(float(np.sum(b_r2)), 4),
            "refined_net_2t_r": round(float(np.sum(t_r2)), 4),
            "delta_net_2t_r": round(float(np.sum(t_r2) - np.sum(b_r2)), 4),
            "top5pct_fat_tail_retention": round(_compute_fat_tail_retention(b_r2, t_r2), 4),
        }

    by_year: dict[str, Any] = {}
    for yr_val in sorted({r["year"] for r in full_rows}):
        by_year[str(yr_val)] = _apply_tier_a_rule([r for r in full_rows if r["year"] == yr_val])

    # Mandatory WRC/SPA multiple-testing gate
    wrc_dict: dict[str, Any]
    if ord_primary:
        base_r2_arr = np.array([r["exits"]["wide_trail_3p"]["net_2t_r"] for r in ord_primary], dtype=np.float64)
        ts_arr = np.array([int(r["close_ts"]) for r in ord_primary], dtype=np.int64)
        trial_map = {
            ex: np.array([r["exits"][ex]["net_2t_r"] for r in ord_primary], dtype=np.float64)
            for ex in FIVE_EXIT_NAMES
            if ex != "wide_trail_3p"
        }
        is_mt4_gate = bool(not evaluated_dom and evaluated_mt4)
        wrc_v = evaluate_multiple_testing_gate(
            trial_map,
            base_r2_arr,
            ts_arr,
            is_mt4=is_mt4_gate,
            ledger_path=(ledger_path if ledger_path is not None else "runs/evolution_ledger.jsonl"),
            n_boot=n_boot_wrc,
        )
        wrc_dict = wrc_v.to_dict()
        if record_to_ledger and ledger_path is not None:
            record_rule_or_probe_trial_to_ledger(
                formula_name=f"stage2_dissect_{task_id}",
                cn_name=f"阶段2四维解剖({task_id})",
                seed_ids=[str(task_id)],
                f1_pass=True,
                f2_pass=True,
                f2_max_rho=0.0,
                f2_vif=1.0,
                f3_pass=bool(wrc_v.gate_passed),
                f3_dom_contract_delta_auc=(best_ws["purged_oof_auc"] - 0.5 if best_ws else 0.0),
                f3_dom_effect_dir=(best_ws["cohens_d"] if best_ws else 0.0),
                f3_mt4_effect_dir=0.0,
                f3_cross_market_consistent=bool(evaluated_dom and evaluated_mt4),
                wrc_verdict=wrc_v,
                source_run="sop_v31_stage2_dissect",
                ledger_path=ledger_path,
            )
    else:
        wrc_dict = {"valid": False, "gate_passed": False, "rejection_reason": "NO_EVALUATED_EVENTS"}

    panel_4 = {
        "refinement_hypotheses": [
            f"摩擦通行证：剥离 stop_ticks < 10 的 Tier-C，聚焦 Tier-A (>=16 跳) 高弹性池",
            f"离场换挡：对比 5 种离场并检验 k*={scratch_k_star} 起跑 Scratch + 50% 拆半仓 + >=1.5R CUSUM 锁利",
            f"前置分水岭：{rule_desc}",
        ],
        "dev_2023_2024_fit": _apply_tier_a_rule(fit_rows),
        "blind_2016_2022": _apply_tier_a_rule(blind_rows),
        "full_2016_2024": _apply_tier_a_rule(full_rows),
        "by_year": by_year,
        "wrc_spa_gate": wrc_dict,
    }

    return {
        "panel_1_exit_agnostic_edge": panel_1,
        "panel_2_friction_and_5exits": panel_2,
        "panel_3_watershed_top5": panel_3,
        "panel_4_refinement_and_9y_blind_check": panel_4,
    }


def render_stage2_dissect_report_md(res: Mapping[str, Any]) -> str:
    """Render SOP v3.1 Template B Stage 2 4-Dimensional Dissection Brief purely from JSON."""
    p1 = res["panel_1_exit_agnostic_edge"]
    p2 = res["panel_2_friction_and_5exits"]
    p3 = res["panel_3_watershed_top5"]
    p4 = res["panel_4_refinement_and_9y_blind_check"]
    h16 = p1["horizons"].get("16", {})
    ta = p2["stop_ticks_tiers"]["Tier-A"]["exits_5way"]["wide_trail_3p"]["2t"]
    all_tr = p2["exits_5way"]["wide_trail_3p"]["2t"]
    trial_tr = p2["exits_5way"]["trial_scratch_split50_cusum"]["2t"]
    lines = [
        f"[通道与阶段] 阶段 2 四维策略解剖与打磨报告（task_id={res['task_id']}，已绑核图放行回执）",
        "[1] 离场无关原始方向优势（4 / 8 / 16 / 32 / 64 棒）：",
        f"    - 16棒 MFE 中位={h16.get('mfe_r', {}).get('median', 0.0):.3f}R vs MAE 中位={h16.get('mae_r', {}).get('median', 0.0):.3f}R | 先到+2R胜率={h16.get('p_hit_2r_before_minus_1r', 0.0)*100:.1f}% | 超额 Delta_Edge_R={h16.get('delta_edge_r', 0.0):+.4f}R",
        "",
        "[2] 止损跳数摩擦分层与 5 种离场对照（国内 15 标准品种真实单合约 0-cost/1t/2t + 外盘）：",
        f"    - 纳入国内标准品种：{p2['domestic_constitutional_symbols']}（排除非标/金银：{p2['excluded_domestic_symbols']}）",
        f"    - Tier-A(>=16跳) 宽吊灯2t净R={ta['net_r']:+.2f}R vs 全池={all_tr['net_r']:+.2f}R | 试验态(Scratch+50%拆仓+CUSUM) 2t净R={trial_tr['net_r']:+.2f}R（95%缩尾={trial_tr['winsorized_95_r']:+.2f}R）",
        "",
        "[3] 大赢单 vs 速死单前置分水岭 Top-5（含 32 维衍生 + CUSUM 变点）：",
    ]
    for f in p3.get("top5_features", [])[:5]:
        lines.append(
            f"    - {f['cn_name']} (`{f['feature']}`): Cohen's d={f['cohens_d']:+.3f}, Purged OOF AUC={f['purged_oof_auc']:.3f}, tear={f['tear_index']:.3f}"
        )
    wrc = p4.get("wrc_spa_gate", {})
    lines.extend(
        [
            "",
            "[4] 跨牛熊盲测复核（2016-2022 独立段 & 2016-2024 全 9 年）与 WRC/SPA 安检闸门：",
            f"    - 2023-2024 拟合净R={p4['dev_2023_2024_fit']['refined_net_2t_r']:+.2f}R | 2016-2022 盲测净R={p4['blind_2016_2022']['refined_net_2t_r']:+.2f}R | 全9年净R={p4['full_2016_2024']['refined_net_2t_r']:+.2f}R",
            f"    - WRC/SPA 闸门：gate_passed={wrc.get('gate_passed', False)}, hansen_spa_p={wrc.get('hansen_spa_p', 1.0)}, reason={wrc.get('rejection_reason', '')}",
            "    - 防窥探声明：严格截断 <= 2024-12-31 | 2025/2026 弹匣消耗 = 0",
        ]
    )
    return "\n".join(lines) + "\n"


def run_stage2_dissect(
    *,
    task_id: str,
    approval_receipt: Mapping[str, Any] | Path | str | None,
    base_table: Any,
    twins: Sequence[Any],
    locked_fms: tuple[int, int, int] = (10, 20, 35),
    expected_session_hash: str | None = None,
    review_queue: Mapping[str, Any] | Path | str | None = None,
    role: str = "positive_entry",
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    ledger_path: Path | str | None = None,
    record_to_ledger: bool = False,
    scratch_k_star: int = 3,
    n_boot_wrc: int = 400,
    seed_anchor: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """SOP v3.1 Entry 2: Approval-Gated Stage 2 4-Dimensional Strategy Dissection."""
    # PHYSICAL HARD GATE: verify ZPJ Stage 1 approval receipt FIRST before any PnL calculation!
    verified_receipt = verify_stage2_approval_receipt(
        approval_receipt, review_queue=review_queue, expected_channel="sample_atlas",
        expected_session_hash=expected_session_hash,
        expected_task_id=task_id,
    )
    queue = verified_receipt.pop("review_queue")
    if list(twins) != queue["signals"] or (seed_anchor is not None and seed_anchor != queue["seed_anchor"]):
        raise Stage2ApprovalRequiredError("Stage 2 inputs differ from reviewed queue.", reason="queue_mismatch")
    seed_anchor = queue["seed_anchor"]
    # P-09 HARD LOCK: Block >= 2025-01-01 seed anchors from entering Stage 2 PnL dissection!
    if isinstance(seed_anchor, Mapping):
        t_seed_raw = (
            seed_anchor.get("anchor_close_ts")
            or seed_anchor.get("anchor_t_star_close")
            or seed_anchor.get("t_star")
            or seed_anchor.get("anchor_t_star")
        )
        if t_seed_raw is not None:
            t_seed_i = int(t_seed_raw)
            if t_seed_i >= 1_000_000_000:
                sym_s = str(seed_anchor.get("symbol") or "").upper()
                mkt_s = str(seed_anchor.get("market") or "").strip().lower()
                is_mt4_seed = (mkt_s == "mt4") or sym_s.startswith("MT4:") or sym_s in ("XAUUSD", "OILUSD", "EURUSD", "USDJPY")
                cutoff_seed = int(MT4_2025_START_BEIJING_SERVER_TS if is_mt4_seed else DESIGN_2025_START_TS)
                if t_seed_i >= cutoff_seed:
                    raise LeakageGuardError(
                        f"Stage 2 dissection blocked (P-09): post-2024 seed_anchor (t_star={t_seed_i} >= {cutoff_seed}) "
                        "is strictly restricted to Stage 1 visual pattern search and forbidden in Stage 2 PnL evaluation."
                    )
    panels = _evaluate_dissection_panels(
        task_id=task_id,
        role=role,
        locked_fms=tuple(int(x) for x in locked_fms),  # type: ignore[arg-type]
        base_table=base_table,
        twins=twins,
        sub_series_map=sub_series_map,
        ledger_path=ledger_path,
        record_to_ledger=record_to_ledger,
        scratch_k_star=scratch_k_star,
        n_boot_wrc=n_boot_wrc,
    )
    res: dict[str, Any] = {
        "schema": "sop_v31_stage2_dissect_result_v1",
        "stage": "stage2_dissect",
        "channel": "sample_atlas",
        "task_id": str(task_id),
        "role": str(role),
        "locked_fms": list(locked_fms),
        "approval_receipt_verified": True,
        "alignment_session_hash": verified_receipt["alignment_session_hash"],
        "zero_leakage_declaration": {
            "history_end_date": "2024-12-31",
            "vault_cartridge_consumption": 0,
            "domestic_au_ag_excluded": True,
        },
        **panels,
    }
    res["stage2_report_md"] = render_stage2_dissect_report_md(res)
    return res


def run_fast_triage(
    *,
    task_id: str,
    sample: Mapping[str, Any],
    seed_cache: SeriesFeatureCache,
    base_table: Any,
    sgn: int | None = None,
    fms: tuple[int, int, int] | None = None,
    anchor_override: int | str | None = None,
    role: str = "positive_entry",
    window_mode: str = "dev_2y",
    top_pre_k: int = 500,
    top_out_k: int = 20,
    scarcity_threshold: float | None = None,
    min_true_twins: int = 15,
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    ledger_path: Path | str | None = None,
    is_mt4: bool = False,
    confirm_mode_b_explicit: bool = False,
) -> dict[str, Any]:
    """SOP v3.1 Entry 4: Explicit Mode B (`fast-triage`), requiring explicit confirmation plus anchor audit & 32D rerank."""
    if not bool(confirm_mode_b_explicit):
        raise FastTriageConfirmationRequiredError(
            "Mode B `fast-triage` bypasses Stage 1 human visual alignment and requires explicit ZPJ confirmation "
            "(`confirm_mode_b_explicit=True` / CLI `--confirm-mode-b-explicit`). Default route is Mode A (`stage1-align`).",
            task_id=task_id,
        )
    from .live_bar_window_scanner import scan_stage1_twins
    from .sample_loader import audit_sample_anchor
    from .wide_context_features import compute_process_trajectory_84d

    clean_sample = _strip_triage_outcomes(sample)
    resolved_sgn = int(sgn) if sgn is not None else _parse_direction(clean_sample.get("direction"))
    if resolved_sgn not in (-1, 1):
        raise ValueError(f"Valid direction required for fast-triage, got {resolved_sgn!r}")

    # Anchor ambiguity STILL hard-blocks even in fast-triage (SOP v3.1 Red Line 1 / Mode B)
    audit_res = audit_sample_anchor(
        clean_sample,
        seed_cache,
        resolved_sgn,
        fms=fms,
        anchor_override=anchor_override,
        is_mt4=is_mt4,
    )
    t_star_idx = int(audit_res.confirmed_idx)  # type: ignore[arg-type]
    # P-09 HARD LOCK: fast-triage executes Stage 2 PnL panels immediately -> block >= 2025 seeds!
    seed_close_ts_i = int(seed_cache.close_ts[t_star_idx])
    if seed_close_ts_i >= 1_000_000_000:
        cutoff_ft = int(MT4_2025_START_BEIJING_SERVER_TS if is_mt4 else DESIGN_2025_START_TS)
        if seed_close_ts_i >= cutoff_ft:
            raise LeakageGuardError(
                f"fast-triage blocked (P-09): post-2024 seed (close_ts={seed_close_ts_i} >= {cutoff_ft}) "
                "cannot enter Stage 2 PnL triage; use stage1-align for visual pattern search only."
            )
    locked_fms = tuple(int(v) for v in audit_res.fms)
    seed_f18 = compute_wide_context_18d(seed_cache, t_star_idx, resolved_sgn, locked_fms)  # type: ignore[arg-type]
    seed_traj84 = compute_process_trajectory_84d(seed_cache, t_star_idx, resolved_sgn, locked_fms)  # type: ignore[arg-type]

    scan_res = scan_stage1_twins(
        base_table,
        seed_features_18=seed_f18,
        seed_trajectory_84=seed_traj84,
        seed_fms=locked_fms,  # type: ignore[arg-type]
        seed_sgn=resolved_sgn,
        window_mode=window_mode,
        top_pre_k=top_pre_k,
        top_out_k=top_out_k,
        scarcity_threshold=scarcity_threshold,
        min_true_twins=min_true_twins,
    )
    panels = _evaluate_dissection_panels(
        task_id=task_id,
        role=role,
        locked_fms=locked_fms,  # type: ignore[arg-type]
        base_table=base_table,
        twins=scan_res.top_twins,
        sub_series_map=sub_series_map,
        ledger_path=ledger_path,
        record_to_ledger=False,
    )
    return {
        "schema": "sop_v31_fast_triage_result_v1",
        "mode": "FAST_TRIAGE",
        "task_id": str(task_id),
        "role": str(role),
        "anchor_audit": audit_res.to_dict(),
        "scan_status": str(scan_res.status),
        "funnel": scan_res.funnel.to_dict(),
        "locked_fms": list(locked_fms),
        "zero_leakage_declaration": {
            "history_end_date": "2024-12-31",
            "vault_cartridge_consumption": 0,
            "domestic_au_ag_excluded": True,
        },
        **panels,
    }


def run_distill_strategy(
    *,
    task_id: str,
    stage: str,
    strategy_id_or_path: str | Path | None = None,
    signal_fn: Any = None,
    base_table: Any = None,
    base_table_loader: Callable[[], Any] | None = None,
    approval_receipt: Mapping[str, Any] | Path | str | None = None,
    expected_session_hash: str | None = None,
    review_queue: Mapping[str, Any] | Path | str | None = None,
    queues_dir: Path | str | None = None,
    ledger_path: Path | str | None = None,
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    sample_size: int = 20,
    noise_sample_size: int = 10,
    fms: tuple[int, int, int] | None = (10, 20, 35),
    anchor_seeds: Sequence[str | Path | Mapping[str, Any]] | None = None,
    fsm_preset: str = "auto_positive",
    mount_regimes: Sequence[str] | str | None = None,
    diagnose_all_fsms: bool = False,
    domestic_archive: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str | None = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    samples_root: Path | str = "strategy-research-v2",
    record_to_ledger: bool = True,
    strict_label_bridge: bool = True,
    fms_explicit: bool | None = None,
    force_fms: bool = False,
    allow_zero_fsm: bool = False,
    allow_low_seed_coverage: bool = False,
    all_timeframes: bool = False,
    allowed_timeframes: Sequence[str] | None = None,
    out_dir: Path | str | None = None,
) -> dict[str, Any]:
    """SOP v3.2 Entry 3: Channel A Native Strategy + FSM + Golden-Anchor Co-Distillation Bridge."""
    from .strategy_native_distiller import (
        generate_native_stage1_alignment_queue,
        run_native_double_knife_distillation,
    )

    is_fms_explicit = (fms is not None) if fms_explicit is None else bool(fms_explicit)
    eff_fms = (int(fms[0]), int(fms[1]), int(fms[2])) if fms is not None else (20, 35, 50)
    st_norm = "stage1" if stage in ("stage1", "align_only") else ("stage2" if stage in ("stage2", "distill") else stage)
    if st_norm == "stage1":
        return generate_native_stage1_alignment_queue(
            task_id=task_id,
            strategy_id_or_path=strategy_id_or_path,
            signal_fn=signal_fn,
            base_table=base_table,
            queues_dir=queues_dir,
            sample_size=sample_size,
            noise_sample_size=noise_sample_size,
            fms=eff_fms,
            anchor_seeds=anchor_seeds,
            fsm_preset=fsm_preset,
            mount_regimes=mount_regimes,
            domestic_archive=domestic_archive,
            mt4_sqlite=mt4_sqlite,
            samples_root=samples_root,
            fms_explicit=is_fms_explicit,
            force_fms=force_fms,
            allow_zero_fsm=allow_zero_fsm,
            allow_low_seed_coverage=allow_low_seed_coverage,
            all_timeframes=all_timeframes,
            allowed_timeframes=allowed_timeframes,
            out_dir=out_dir,
        )
    if st_norm == "stage2":
        return run_native_double_knife_distillation(
            base_table_loader=base_table_loader,
            task_id=task_id,
            strategy_id_or_path=strategy_id_or_path,
            signal_fn=signal_fn,
            base_table=base_table,
            approval_receipt=approval_receipt,
            review_queue=review_queue,
            expected_session_hash=expected_session_hash,
            sub_series_map=sub_series_map,
            ledger_path=ledger_path,
            fms=eff_fms,
            anchor_seeds=anchor_seeds,
            fsm_preset=fsm_preset,
            mount_regimes=mount_regimes,
            diagnose_all_fsms=diagnose_all_fsms,
            domestic_archive=domestic_archive,
            mt4_sqlite=mt4_sqlite,
            samples_root=samples_root,
            record_to_ledger=record_to_ledger,
            strict_label_bridge=strict_label_bridge,
        )
    raise ValueError(f"stage must be 'stage1'/'align_only' or 'stage2'/'distill', got {stage!r}")


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="SOP v3.2 Frozen Engine CLI: stage1-align | stage2-dissect | distill-strategy | fast-triage"
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    # SOP v3.2 Entry 1: stage1-align (supports multi-sample, FSM mounting, G1~G3 pre-flight, same-tier TF)
    p1 = sub.add_parser("stage1-align", help="SOP v3.2 Stage 1 Zero-PnL visual alignment & Workbench queue writer")
    p1.add_argument("--non-overlap-bars", type=int, default=12,
                    help="1 confirms each strict close. In fixed_window mode this sets the window width.")
    p1.add_argument("--wave-mode", choices=("natural", "fixed_window"), default="natural")
    p1.add_argument("--task-id", type=str, required=True)
    p1.add_argument(
        "--sample-json",
        "--anchor-seeds",
        "--golden-anchors",
        dest="sample_json",
        action="append",
        required=True,
        help="One or more golden sample IDs or JSON paths (comma-separated or repeated flag).",
    )
    p1.add_argument("--fms", type=str, default=None, help="Locked MA triad scale (5-10-20 / 10-20-35 / 20-35-50 / 35-50-60); explicit required for annotated seeds unless --force-fms")
    p1.add_argument("--force-fms", action="store_true", default=False, help="Exempt G1 ScaleMismatchError gate.")
    p1.add_argument("--fsm-preset", type=str, default="auto_positive", choices=("auto_positive", "core4", "core4_plus_native", "none"))
    p1.add_argument("--mount-regimes", type=str, default=None, help="Explicit comma-separated frozen FSM IDs (e.g. slow_ma_spine,sac2,tyv)")
    p1.add_argument("--allow-zero-fsm", action="store_true", default=False, help="Exempt G3 FsmZeroActivationError gate.")
    p1.add_argument("--all-timeframes", action="store_true", default=False, help="Scan across all timeframes instead of default same-tier (+/-1) isolation.")
    p1.add_argument("--sample-size", type=int, default=20)
    p1.add_argument("--anchor-override", type=str, default=None)
    p1.add_argument("--window-mode", type=str, default="dev_2y", choices=("dev_2y", "full_9y"))
    p1.add_argument("--domestic-archive", type=str, default="market-data/tq-pro-archive")
    p1.add_argument("--mt4-sqlite", type=str, default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    p1.add_argument("--samples-root", type=str, default="strategy-research-v2")
    p1.add_argument("--cache-dir", type=str, default="runs/v60_phase3_sample_atlas/compact_bars")
    p1.add_argument("--queues-dir", type=str, default=str(DEFAULT_RESEARCH_QUEUES_DIR))
    p1.add_argument("--include-cross-scale-appendix", action="store_true")
    p1.add_argument("--out-dir", type=str, default=None)

    # SOP v3.2 Entry 2: stage2-dissect
    p2 = sub.add_parser("stage2-dissect", help="SOP v3.2 Stage 2 approval-gated 4D strategy dissection")
    p2.add_argument("--task-id", type=str, required=True)
    p2.add_argument("--queue-json", type=str, required=True)
    p2.add_argument("--approval-receipt", type=str, required=True)
    p2.add_argument("--role", type=str, default="positive_entry", choices=("positive_entry", "negative_avoid", "regime_recognition"))
    p2.add_argument("--window-mode", type=str, default="full_9y", choices=("dev_2y", "full_9y"))
    p2.add_argument("--domestic-archive", type=str, default="market-data/tq-pro-archive")
    p2.add_argument("--mt4-sqlite", type=str, default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    p2.add_argument("--cache-dir", type=str, default="runs/v60_phase3_sample_atlas/compact_bars")
    p2.add_argument("--ledger-path", type=str, default="runs/evolution_ledger.jsonl")
    p2.add_argument("--out-dir", type=str, required=True)

    # SOP v3.2 Entry 3: distill-strategy
    p3 = sub.add_parser("distill-strategy", help="SOP v3.2 Channel A native strategy + FSM + golden-anchor L0->L4 distillation")
    p3.add_argument("--task-id", type=str, required=True)
    p3.add_argument("--strategy", type=str, required=True)
    p3.add_argument("--stage", type=str, required=True, choices=("stage1", "align_only", "stage2", "distill"))
    p3.add_argument("--anchor-seeds", "--golden-anchors", dest="anchor_seeds", action="append", default=None, help="Golden sample IDs or JSON paths (comma-separated or repeated)")
    p3.add_argument("--fms", type=str, default=None, help="Locked MA triad scale (5-10-20 / 10-20-35 / 20-35-50 / 35-50-60)")
    p3.add_argument("--force-fms", action="store_true", default=False, help="Exempt G1 ScaleMismatchError gate.")
    p3.add_argument("--fsm-preset", type=str, default="auto_positive", choices=("auto_positive", "core4", "core4_plus_native", "none"))
    p3.add_argument("--mount-regimes", type=str, default=None, help="Explicit comma-separated FSM regime IDs (e.g. slow_ma_spine,sac2,tyv)")
    p3.add_argument("--allow-zero-fsm", action="store_true", default=False, help="Exempt G3 FsmZeroActivationError gate.")
    p3.add_argument("--allow-low-seed-coverage", action="store_true", default=False, help="Exempt G4 StrategyPoolCoverageError gate with explicit warning.")
    p3.add_argument("--all-timeframes", action="store_true", default=False, help="Scan across all timeframes instead of default same-tier (+/-1) isolation.")
    p3.add_argument("--diagnose-all-fsms", action="store_true", help="Run univariate diagnostic table across standby FSMs (at most Top-1 promoted)")
    p3.add_argument("--enable-scratch-v61", action="store_true", default=True, help="Enable v6.1 sub-bar locked Scratch + 50% split + CUSUM L3 arm")
    p3.add_argument("--verify-9y", action="store_true", help="Force full_9y (2016-2024) base table for 2016-2022 independent blind verification")
    p3.add_argument("--approval-receipt", type=str, default=None)
    p3.add_argument("--queue-json", help="Current reviewed Stage 1 alignment queue for Stage 2")
    p3.add_argument("--expected-session-hash", type=str, default=None)
    p3.add_argument("--window", "--window-mode", dest="window_mode", type=str, default="dev_2y", choices=("dev_2y", "full_9y"))
    p3.add_argument("--domestic-archive", type=str, default="market-data/tq-pro-archive")
    p3.add_argument("--mt4-sqlite", type=str, default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    p3.add_argument("--samples-root", type=str, default="strategy-research-v2")
    p3.add_argument("--cache-dir", type=str, default="runs/v60_phase3_sample_atlas/compact_bars")
    p3.add_argument("--queues-dir", type=str, default=str(DEFAULT_RESEARCH_QUEUES_DIR))
    p3.add_argument("--ledger-path", type=str, default="runs/evolution_ledger.jsonl")
    p3.add_argument("--sample-size", type=int, default=20)
    p3.add_argument("--noise-sample-size", type=int, default=10)
    p3.add_argument("--out-dir", type=str, default=None)

    # SOP v3.1 Entry 4: fast-triage
    p4 = sub.add_parser("fast-triage", help="SOP v3.1 explicit Mode B fast-triage (anchor hard stop + 32D + 5 exits)")
    p4.add_argument("--task-id", type=str, required=True)
    p4.add_argument("--sample-json", type=str, required=True)
    p4.add_argument("--anchor-override", type=str, default=None)
    p4.add_argument("--role", type=str, default="positive_entry", choices=("positive_entry", "negative_avoid", "regime_recognition"))
    p4.add_argument("--window-mode", type=str, default="dev_2y", choices=("dev_2y", "full_9y"))
    p4.add_argument("--domestic-archive", type=str, default="market-data/tq-pro-archive")
    p4.add_argument("--mt4-sqlite", type=str, default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    p4.add_argument("--samples-root", type=str, default="strategy-research-v2")
    p4.add_argument("--cache-dir", type=str, default="runs/v60_phase3_sample_atlas/compact_bars")
    p4.add_argument("--ledger-path", type=str, default="runs/evolution_ledger.jsonl")
    p4.add_argument("--out-dir", type=str, required=True)
    p4.add_argument(
        "--confirm-mode-b-explicit",
        action="store_true",
        default=False,
        help="Required anti-misclick guard confirming ZPJ explicitly requested Mode B fast-triage (P-14).",
    )

    return p


def _normalize_external_sample_doc(raw_doc: Mapping[str, Any], path_hint: Path | None = None) -> dict[str, Any]:
    """Normalize `S-*.json`, `TRG-*.json`, or Workbench `live_*.json` card into standard sample schema."""
    doc = _strip_triage_outcomes(dict(raw_doc))
    # Adapt Workbench `live_*.json` card schema (`event` + `micro`)
    if isinstance(doc.get("event"), Mapping) and not doc.get("contract_id"):
        ev = dict(doc["event"])
        mic = dict(doc.get("micro") or {})
        cid = str(ev.get("contract_id") or ev.get("symbol") or "")
        tf = str(ev.get("micro_tf") or mic.get("tf") or "")
        sig_t = ev.get("signal_time") or mic.get("trigger_time")
        doc.update(
            {
                "id": str(doc.get("card_id") or ev.get("id") or (path_hint.stem if path_hint else "live_card")),
                "contract_id": cid,
                "symbol": str(ev.get("symbol") or cid.replace("tianqin:", "")),
                "timeframe": tf,
                "direction": ev.get("direction"),
                "entry_time": sig_t,
                "exact_signal_anchor": True,
                "dataset_id": mic.get("dataset_id") or doc.get("dataset_id"),
            }
        )
    if not doc.get("id") and path_hint is not None:
        doc["id"] = path_hint.stem
    return doc


def _resolve_sample_json_path(token: str | Path, samples_root: Path | str = "strategy-research-v2") -> Path:
    """Resolve bare sample/card ID (`S-0837`, `TRG-0001`, `live_...`) or explicit path to JSON file."""
    raw = str(token).strip()
    p = Path(raw)
    if p.is_file():
        return p
    p_repo = Path(_REPO_ROOT) / raw
    if p_repo.is_file():
        return p_repo
    s_root = Path(samples_root)
    if not s_root.is_absolute():
        s_root = Path(_REPO_ROOT) / s_root
    stem = Path(raw).stem
    if s_root.is_dir():
        hits = sorted(s_root.glob(f"**/{stem}.json"))
        if hits:
            return hits[0]
    triage_cand = Path(_REPO_ROOT) / "quant_lib" / "diagnostics" / "triage_bars" / f"{stem}.json"
    if triage_cand.is_file():
        return triage_cand
    raise FileNotFoundError(f"Sample JSON '{token}' not found directly or under {s_root}")


def _load_sample_and_cache_from_json(
    sample_json_path: str | Path,
    *,
    domestic_archive: Path | str = "market-data/tq-pro-archive",
    mt4_sqlite: Path | str | None = "market-data/curated/mt4/live-bars/closed_bars.sqlite3",
    samples_root: Path | str = "strategy-research-v2",
) -> tuple[dict[str, Any], SeriesFeatureCache]:
    from .sample_loader import _parse_epoch_ts

    p = _resolve_sample_json_path(sample_json_path, samples_root=samples_root)
    doc = _normalize_external_sample_doc(json.loads(p.read_text(encoding="utf-8")), path_hint=p)
    bars = doc.get("bars") or doc.get("kline_bars") or []
    if bars:
        e_idx = doc.get("window_end_idx")
        causal_bars = bars[: int(e_idx) + 1] if e_idx is not None else bars
        open_ts = np.array([int(b["time"]) for b in causal_bars], dtype=np.int64)
        diffs = np.diff(open_ts)
        pos = diffs[diffs > 0]
        step = int(np.median(pos)) if pos.size > 0 else 900
        close_ts = open_ts + step
        cache = SeriesFeatureCache.from_arrays(
            open_ts=open_ts,
            close_ts=close_ts,
            open_p=np.array([float(b["open"]) for b in causal_bars], dtype=np.float64),
            high_p=np.array([float(b["high"]) for b in causal_bars], dtype=np.float64),
            low_p=np.array([float(b["low"]) for b in causal_bars], dtype=np.float64),
            close_p=np.array([float(b["close"]) for b in causal_bars], dtype=np.float64),
            symbol=str(doc.get("symbol") or doc.get("contract_id") or ""),
            timeframe=str(doc.get("timeframe") or ""),
        )
        return doc, cache

    # Resolve market history via MarketSeriesResolver (`tq-pro-archive` / `mt4` / frozen `_objects`)
    s_root = Path(samples_root) if Path(samples_root).is_absolute() else (Path(_REPO_ROOT) / samples_root)
    d_arch = Path(domestic_archive) if Path(domestic_archive).is_absolute() else (Path(_REPO_ROOT) / domestic_archive)
    m_sql = (
        (Path(mt4_sqlite) if Path(mt4_sqlite).is_absolute() else (Path(_REPO_ROOT) / mt4_sqlite))
        if mt4_sqlite
        else None
    )
    resolver = MarketSeriesResolver(
        samples_root=(s_root if s_root.is_dir() else None),
        domestic_archive=(d_arch if d_arch.is_dir() else None),
        mt4_sqlite=(m_sql if m_sql is not None and m_sql.is_file() else None),
    )
    is_mt4 = str(doc.get("contract_id") or "").lower().startswith("mt4:")
    t_hint = None
    for k_t in ("entry_time", "confirmation_time", "main_judgment_time", "decision_time"):
        t_hint = _parse_epoch_ts(doc.get(k_t), is_mt4=is_mt4)
        if t_hint is not None:
            break
    sc, _ = resolver.resolve_for_sample(doc, t_hint=t_hint)
    if sc is None:
        raise ValueError(f"Unable to resolve OHLC series for sample JSON {p} (contract_id={doc.get('contract_id')!r}).")
    return doc, sc


def _parse_fms_arg(fms_str: str) -> tuple[int, int, int]:
    parts = [int(x.strip()) for x in str(fms_str).replace("/", "-").replace(",", "-").split("-") if x.strip()]
    if len(parts) != 3:
        raise ValueError(f"--fms must be a 3-MA triad like '10-20-35' or '20-35-50', got {fms_str!r}")
    lad = (parts[0], parts[1], parts[2])
    if lad not in STANDARD_FMS_LADDERS:
        raise ValueError(f"--fms {lad} not in standard ladders {STANDARD_FMS_LADDERS}")
    return lad


def main(argv: Sequence[str] | None = None) -> int:
    from .sample_loader import AnchorConfirmationRequiredError

    if argv is not None and len(argv) > 0 and str(argv[0]) in ("build-cache", "query-triage", "query-seeds"):
        raise DeprecatedFastCacheError(
            f"Legacy command '{argv[0]}' against `pre2025_fast_cache.npz` is abolished "
            "(SL-CO-DISTILL-FSM-20261209 Section 3.3). Use `stage1-align`, `stage2-dissect`, `distill-strategy`, or `fast-triage`."
        )
    if argv is None and len(sys.argv) > 1 and str(sys.argv[1]) in ("build-cache", "query-triage", "query-seeds"):
        print(
            f"[DEPRECATED_FAST_CACHE] Legacy command '{sys.argv[1]}' is abolished (SL-CO-DISTILL-FSM-20261209 Section 3.3). "
            "Use stage1-align / stage2-dissect / distill-strategy / fast-triage.",
            file=sys.stderr,
            flush=True,
        )
        return 4

    args = _build_parser().parse_args(argv)
    try:
        if args.cmd == "stage1-align":
            from .live_bar_window_scanner import build_or_load_compact_bar_base_table

            sample_tokens = _parse_multi_sample_tokens(args.sample_json)
            if not sample_tokens:
                raise ValueError("--sample-json requires at least one golden sample ID or path.")
            fms_explicit_cli = args.fms is not None
            fms_t = _parse_fms_arg(args.fms) if fms_explicit_cli else (20, 35, 50)
            regimes_list = [x.strip() for x in str(args.mount_regimes).split(",") if x.strip()] if args.mount_regimes else None
            override_val: int | str | None = args.anchor_override
            if override_val is not None and str(override_val).isdigit():
                override_val = int(override_val)

            # Fast-fail Pre-flight (AnchorAudit + G1~G3) BEFORE loading heavy compact-bar archives!
            pf_check = run_stage1_align(
                task_id=args.task_id,
                samples=sample_tokens,
                fms=fms_t,
                fms_explicit=fms_explicit_cli,
                force_fms=bool(args.force_fms),
                fsm_preset=args.fsm_preset,
                mount_regimes=regimes_list,
                allow_zero_fsm=bool(args.allow_zero_fsm),
                all_timeframes=bool(args.all_timeframes),
                anchor_override=override_val,
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                samples_root=args.samples_root,
                preflight_only=True,
            )
            eff_tfs_cli = pf_check.get("allowed_timeframes")
            base_table = build_or_load_compact_bar_base_table(
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                cache_dir=args.cache_dir,
                window_mode=args.window_mode,
                timeframes=eff_tfs_cli,
                include_index=True,
                include_contracts=False,
                include_mt4=True,
            )
            res = run_stage1_align(
                task_id=args.task_id,
                samples=sample_tokens,
                base_table=base_table,
                non_overlap_bars=args.non_overlap_bars,
                wave_mode=args.wave_mode,
                fms=fms_t,
                fms_explicit=fms_explicit_cli,
                force_fms=bool(args.force_fms),
                fsm_preset=args.fsm_preset,
                mount_regimes=regimes_list,
                allow_zero_fsm=bool(args.allow_zero_fsm),
                all_timeframes=bool(args.all_timeframes),
                top_out_k=int(args.sample_size),
                anchor_override=override_val,
                window_mode=args.window_mode,
                queues_dir=args.queues_dir,
                include_cross_scale_appendix=bool(args.include_cross_scale_appendix),
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                samples_root=args.samples_root,
                out_dir=args.out_dir,
            )
            if args.out_dir:
                od = Path(args.out_dir)
                od.mkdir(parents=True, exist_ok=True)
                (od / "stage1_align_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
                (od / "stage1_align_report.md").write_text(res["stage1_report_md"], encoding="utf-8")
            print(res["stage1_report_md"], flush=True)
            return 0

        if args.cmd == "stage2-dissect":
            from .live_bar_window_scanner import build_or_load_compact_bar_base_table

            qdoc = json.loads(Path(args.queue_json).read_text(encoding="utf-8"))
            # Verify receipt BEFORE loading heavy bar tables!
            verify_stage2_approval_receipt(
                args.approval_receipt,
                review_queue=qdoc,
                expected_channel="sample_atlas",
                expected_session_hash=qdoc.get("alignment_session_hash"),
                expected_task_id=args.task_id,
            )
            base_table = build_or_load_compact_bar_base_table(
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                cache_dir=args.cache_dir,
                window_mode=args.window_mode,
                include_index=False,
                include_contracts=True,
                include_mt4=True,
            )
            fms_list = (qdoc.get("seed_anchor") or {}).get("fms") or [10, 20, 35]
            res = run_stage2_dissect(
                task_id=args.task_id,
                approval_receipt=args.approval_receipt,
                base_table=base_table,
                twins=qdoc.get("signals") or [],
                locked_fms=(int(fms_list[0]), int(fms_list[1]), int(fms_list[2])),
                review_queue=qdoc,
                expected_session_hash=qdoc.get("alignment_session_hash"),
                role=args.role,
                ledger_path=args.ledger_path,
                seed_anchor=qdoc.get("seed_anchor"),
            )
            od = Path(args.out_dir)
            od.mkdir(parents=True, exist_ok=True)
            (od / "stage2_dissect_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            (od / "stage2_dissect_report.md").write_text(res["stage2_report_md"], encoding="utf-8")
            print(res["stage2_report_md"], flush=True)
            return 0

        if args.cmd == "distill-strategy":
            from .live_bar_window_scanner import build_or_load_compact_bar_base_table
            from .strategy_native_distiller import (
                _resolve_golden_anchor_representations,
                resolve_mounted_fsm_ids,
                resolve_same_tier_timeframes,
                resolve_strategy_adapter,
            )

            st_norm = "stage1" if args.stage in ("stage1", "align_only") else "stage2"
            win_mode = "full_9y" if (bool(args.verify_9y) or st_norm == "stage2") else args.window_mode
            if st_norm == "stage2":
                verify_stage2_approval_receipt(
                    args.approval_receipt,
                    review_queue=args.queue_json, expected_channel="strategy_distill",
                    expected_session_hash=args.expected_session_hash,
                    expected_task_id=args.task_id,
                )
            seeds_list = _parse_multi_sample_tokens(args.anchor_seeds) or None
            fms_explicit_cli = args.fms is not None
            fms_t = _parse_fms_arg(args.fms) if fms_explicit_cli else ((20, 35, 50) if seeds_list else (10, 20, 35))
            regimes_list = [x.strip() for x in str(args.mount_regimes).split(",") if x.strip()] if args.mount_regimes else None
            use_index_s1 = bool(st_norm == "stage1" and seeds_list)

            eff_tfs_distill: tuple[str, ...] | None = None
            if st_norm == "stage1" and seeds_list:
                # Fast-fail G1~G4 pre-flight BEFORE loading heavy compact-bar archives!
                from .strategy_native_distiller import (
                    auto_select_positive_fsm_ids,
                    probe_all_fsms_on_anchors,
                )
                from .wide_context_features import build_seed_phase_envelope

                adapter_pf = resolve_strategy_adapter(args.strategy, fms=fms_t)
                anchors_pf = _resolve_golden_anchor_representations(
                    seeds_list,
                    fms=fms_t,
                    mounted_fsm_ids=(),
                    domestic_archive=args.domestic_archive,
                    mt4_sqlite=args.mt4_sqlite,
                    samples_root=args.samples_root,
                    allow_post_2024_anchors=True,
                )
                if regimes_list is None and str(args.fsm_preset) == "auto_positive":
                    mounted_pf, probe_rows_pf, probe_mat_pf = auto_select_positive_fsm_ids(
                        anchors_pf, fms_t, max_mounted=4, min_pos_rate=0.50
                    )
                    fsm_mode_pf = "auto_positive"
                else:
                    mounted_pf = resolve_mounted_fsm_ids(
                        fsm_preset=args.fsm_preset,
                        mount_regimes=regimes_list,
                        resolved_strategy_path=adapter_pf.resolved_path,
                    )
                    probe_rows_pf, probe_mat_pf = probe_all_fsms_on_anchors(anchors_pf, fms_t)
                    fsm_mode_pf = "explicit" if regimes_list is not None else str(args.fsm_preset)
                for idx_p, apf in enumerate(anchors_pf):
                    apf["fsm_vec"] = np.array([float(probe_mat_pf[fid][idx_p]) for fid in mounted_pf], dtype=np.float64)
                env_pf = build_seed_phase_envelope([apf["phase_invariants"] for apf in anchors_pf])
                eff_tfs_distill = resolve_same_tier_timeframes(
                    [str(a.get("timeframe") or "") for a in anchors_pf],
                    all_timeframes=bool(args.all_timeframes),
                )
                run_preflight_gates(
                    task_id=args.task_id,
                    channel="distill_strategy",
                    anchors=anchors_pf,
                    locked_fms=fms_t,
                    fms_explicit=fms_explicit_cli,
                    force_fms=bool(args.force_fms),
                    mounted_fsms=mounted_pf,
                    allow_zero_fsm=bool(args.allow_zero_fsm),
                    allowed_timeframes=eff_tfs_distill,
                    all_timeframes=bool(args.all_timeframes),
                    strategy_adapter=adapter_pf,
                    allow_low_seed_coverage=bool(args.allow_low_seed_coverage),
                    fsm_mount_mode=fsm_mode_pf,
                    seed_phase_envelope=env_pf,
                    all_fsms_probe_precomputed=(probe_rows_pf, probe_mat_pf),
                )

            load_base_table = partial(build_or_load_compact_bar_base_table,
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                cache_dir=args.cache_dir,
                window_mode=win_mode,
                timeframes=eff_tfs_distill,
                include_index=use_index_s1,
                include_contracts=(not use_index_s1),
                include_mt4=use_index_s1,
            )
            res = run_distill_strategy(
                task_id=args.task_id,
                stage=st_norm,
                strategy_id_or_path=args.strategy,
                base_table=load_base_table() if st_norm == "stage1" else None,
                base_table_loader=load_base_table if st_norm == "stage2" else None,
                approval_receipt=args.approval_receipt,
                review_queue=args.queue_json,
                expected_session_hash=args.expected_session_hash,
                queues_dir=args.queues_dir,
                ledger_path=args.ledger_path,
                sample_size=args.sample_size,
                noise_sample_size=args.noise_sample_size,
                fms=fms_t,
                anchor_seeds=seeds_list,
                fsm_preset=args.fsm_preset,
                mount_regimes=regimes_list,
                diagnose_all_fsms=bool(args.diagnose_all_fsms),
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                samples_root=args.samples_root,
                fms_explicit=fms_explicit_cli,
                force_fms=bool(args.force_fms),
                allow_zero_fsm=bool(args.allow_zero_fsm),
                allow_low_seed_coverage=bool(args.allow_low_seed_coverage),
                all_timeframes=bool(args.all_timeframes),
                allowed_timeframes=eff_tfs_distill,
                out_dir=args.out_dir,
            )
            if args.out_dir:
                od = Path(args.out_dir)
                od.mkdir(parents=True, exist_ok=True)
                (od / f"distill_{st_norm}_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
                md_key = "stage1_report_md" if st_norm == "stage1" else "waterfall_report_md"
                if md_key in res:
                    (od / f"distill_{st_norm}_report.md").write_text(res[md_key], encoding="utf-8")
            print(res.get("stage1_report_md") or res.get("waterfall_report_md") or "", flush=True)
            return 0

        if args.cmd == "fast-triage":
            if not bool(args.confirm_mode_b_explicit):
                raise FastTriageConfirmationRequiredError(
                    "CLI `fast-triage` (Mode B) blocked (P-14): requires `--confirm-mode-b-explicit` after explicit ZPJ "
                    "'快查排雷' instruction. Use `stage1-align` -> `stage2-dissect` for default Mode A.",
                    task_id=args.task_id,
                )
            from .live_bar_window_scanner import build_or_load_compact_bar_base_table

            sample_doc, seed_cache = _load_sample_and_cache_from_json(
                args.sample_json,
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                samples_root=args.samples_root,
            )
            base_table = build_or_load_compact_bar_base_table(
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                cache_dir=args.cache_dir,
                window_mode=args.window_mode,
            )
            override_val2: int | str | None = args.anchor_override
            if override_val2 is not None and str(override_val2).isdigit():
                override_val2 = int(override_val2)
            res = run_fast_triage(
                task_id=args.task_id,
                sample=sample_doc,
                seed_cache=seed_cache,
                base_table=base_table,
                anchor_override=override_val2,
                role=args.role,
                window_mode=args.window_mode,
                ledger_path=args.ledger_path,
                confirm_mode_b_explicit=True,
            )
            od = Path(args.out_dir)
            od.mkdir(parents=True, exist_ok=True)
            (od / "fast_triage_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            return 0

        return 1
    except AnchorConfirmationRequiredError as exc:
        print(f"[ANCHOR_CONFIRMATION_REQUIRED exit_code=2] {exc}", file=sys.stderr, flush=True)
        return int(getattr(exc, "exit_code", 2))
    except (ScaleMismatchError, SeedSelfRecallError, FsmZeroActivationError, StrategyPoolCoverageError) as exc:
        print(f"[{exc.__class__.__name__.upper()} exit_code=2] {exc}", file=sys.stderr, flush=True)
        return int(getattr(exc, "exit_code", 2))
    except LeakageGuardError as exc:
        print(f"[LEAKAGE_GUARD exit_code=3] {exc}", file=sys.stderr, flush=True)
        return 3
    except Stage2ApprovalRequiredError as exc:
        print(f"[STAGE2_APPROVAL_REQUIRED exit_code=3] {exc}", file=sys.stderr, flush=True)
        return int(getattr(exc, "exit_code", 3))
    except FastTriageConfirmationRequiredError as exc:
        print(f"[FAST_TRIAGE_CONFIRMATION_REQUIRED exit_code=6] {exc}", file=sys.stderr, flush=True)
        return int(getattr(exc, "exit_code", 6))
    except ValueError as exc:
        if exc.__class__.__name__ == "Stage2LabelBridgeError":
            print(f"[STAGE2_LABEL_BRIDGE_BLOCKED exit_code=5] {exc}", file=sys.stderr, flush=True)
            return int(getattr(exc, "exit_code", 5))
        raise


if __name__ == "__main__":
    raise SystemExit(main())
