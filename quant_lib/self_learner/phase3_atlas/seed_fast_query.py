"""Fast Offline-Cache Seed Query, Triage Pool Adapter & Conditional Regime Audit (`seed_fast_query.py`, v6.0.3+).

Purpose (aligned with `docs/AGENT_SAMPLE_EVOLUTION_SOP.md` SL-SOP-EVOLUTION-20261208-v2):
1. Build ONCE a read-only `<= 2024-12-31` real-execution historical cache (`pre2025_fast_cache.npz` + meta)
   covering:
   - Domestic `All_15` (constitutional 15 symbols, zero `au`/`ag`) real main contracts (`15m/30m/60m/120m`, `next_open`)
   - Domestic `All_15` `2021-2024` short-TF real main contracts (`5m/10m`, `1m`-subbar locked, `next_open`)
   - MT4 `XAUUSD / OILUSD` (`30m/60m/240m`, `next_open`)
   Strictly enforcing `close_ts < 2025-01-01` (zero `OOT_2025` / `Vault_2026` cartridge consumption) and
   NEVER overwriting frozen `scaler_2016_2024.json` or `centroids_2016_2024_pure.json`.
2. Directly adapt daily `quant_lib/diagnostics/triage_samples_pool.json` + `triage_bars/TRG-*.json` slices
   (as well as `--seed-samples-dir`) into pure-OHLC, outcome-stripped 18D vectors using exact
   `compute_wide_context_18d` without touching any bar beyond `window_end_idx` (strict causality).
3. Run `< 10s` read-only regime recognition & role-aware historical audit (`positive_entry`,
   `negative_avoid`, `regime_recognition`) including:
   - Internal geometric compactness & Top-5 plain-Chinese feature shifts
   - Membership vs pure `<= 2024` prototype bank (`P0..P6`)
   - `Top-80` nine-year twin recall (`Top-20` exported timestamps) across `All_15`, `5m/10m LowCost6`, and `MT4`
   - Conditional ablation (`Hard Veto 0x` vs `Soft Downweight 0.5x` vs `Baseline 1.0x`) measuring Net R,
     `Winsorized_95%` Net R, and Top-5% fat-tail contribution retention (guarding `KF-11 / KF-26`).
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
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.stats import chi2

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from ..data_guard import DESIGN_2025_START_TS, MT4_2025_START_UTC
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


def build_pre2025_fast_cache(
    *,
    domestic_archive: Path | str,
    mt4_sqlite: Path | str | None,
    scaler_path: Path | str,
    pure_bank_path: Path | str,
    cache_npz_path: Path | str,
    history_end_date: str = "2024-12-31",
    domestic_symbols: Sequence[str] = CONSTITUTIONAL_ALL_15,
    timeframes_domestic: Sequence[str] = ("15m", "30m", "60m", "120m"),
    timeframes_mt4: Sequence[str] = ("30m", "60m", "240m"),
    include_short_5m10m: bool = True,
) -> dict[str, Any]:
    """One-time builder for read-only `<= 2024-12-31` fast-query cache (0 cartridge consumption)."""
    t0 = time.time()
    if str(history_end_date)[:10] > "2024-12-31":
        raise LeakageGuardError(
            f"Hard lock rejected history_end_date={history_end_date} (> 2024-12-31)."
        )

    scaler = load_frozen_scaler(scaler_path)
    pure_bank = load_pure_prototype_bank(pure_bank_path)

    # Fail-fast validation of MT4 sqlite schema BEFORE spending minutes scanning domestic contracts
    if mt4_sqlite is not None:
        mp = Path(mt4_sqlite)
        if not mp.is_file():
            raise FileNotFoundError(f"MT4 sqlite not found: {mp}")
        with sqlite3.connect(str(mp)) as con:
            tbls = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "canonical_bars" not in tbls:
            raise ValueError(f"MT4 sqlite {mp} missing required table 'canonical_bars' (found: {sorted(tbls)})")

    print(
        f"[fast-cache 1/3] Scanning domestic All_15 real main contracts (2016–{history_end_date}, {len(domestic_symbols)} syms x {list(timeframes_domestic)})...",
        flush=True,
    )
    dom_all15 = scan_domestic_real_contract_history(
        domestic_archive,
        symbols=domestic_symbols,
        timeframes=timeframes_domestic,
        history_end_date=history_end_date,
        track_name="domestic_contract_all15",
    )
    print(
        f"  -> dom_all15 events={dom_all15.n}, segs={dom_all15.audit_counts['segments_synthesized']}/{dom_all15.audit_counts['segments_total']}, "
        f"subbar_inc={dom_all15.audit_counts['subbar_incomplete_count']}",
        flush=True,
    )

    arr_bundle: dict[str, np.ndarray] = {}
    pools_meta: dict[str, Any] = {}
    a1, m1 = _pack_pool_arrays("dom_all15", dom_all15, scaler)
    arr_bundle.update(a1)
    pools_meta["dom_all15"] = m1
    del dom_all15
    gc.collect()

    # Global variance in standardized 18D space (strictly from <=2024 domestic All_15 pool)
    z_all15 = a1["dom_all15__z_18"].astype(np.float64)
    global_var = np.maximum(np.var(z_all15, axis=0), 0.10) if z_all15.shape[0] > 1 else np.ones(18, dtype=np.float64)
    arr_bundle["global_var"] = global_var.astype(np.float64)

    if include_short_5m10m:
        print(
            f"[fast-cache 2/3] Scanning 2021–{history_end_date} All_15 5m/10m real main contracts (1m subbar lock, stop>=8t)...",
            flush=True,
        )
        dom_short = scan_domestic_real_contract_history(
            domestic_archive,
            symbols=domestic_symbols,
            timeframes=("5m", "10m"),
            history_end_date=history_end_date,
            start_date="2021-01-01",
            min_stop_ticks=8.0,
            track_name="domestic_contract_short_5m10m",
        )
        print(
            f"  -> dom_short_5m10m events={dom_short.n}, segs={dom_short.audit_counts['segments_synthesized']}/{dom_short.audit_counts['segments_total']}, "
            f"subbar_1m_inc={dom_short.audit_counts['subbar_incomplete_count']}",
            flush=True,
        )
        a2, m2 = _pack_pool_arrays("dom_short_5m10m", dom_short, scaler)
        arr_bundle.update(a2)
        pools_meta["dom_short_5m10m"] = m2
        del dom_short
        gc.collect()

    if mt4_sqlite is not None and Path(mt4_sqlite).is_file():
        print(
            f"[fast-cache 3/3] Scanning MT4 XAUUSD/OILUSD (2021–{history_end_date}, {list(timeframes_mt4)}, next_open)...",
            flush=True,
        )
        mt4_pool = scan_mt4_history(
            mt4_sqlite,
            symbols=("XAUUSD", "OILUSD"),
            timeframes=timeframes_mt4,
            history_end_date=history_end_date,
        )
        print(
            f"  -> mt4 events={mt4_pool.n}, subbar_inc={mt4_pool.audit_counts['subbar_incomplete_count']}",
            flush=True,
        )
        a3, m3 = _pack_pool_arrays("mt4", mt4_pool, scaler)
        arr_bundle.update(a3)
        pools_meta["mt4"] = m3

    npz_p = Path(cache_npz_path)
    npz_p.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(npz_p, **arr_bundle)

    h = hashlib.sha256()
    with npz_p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    npz_sha = h.hexdigest()

    max_dom_ts = max(
        int(pools_meta["dom_all15"]["max_close_ts"]),
        int(pools_meta.get("dom_short_5m10m", {}).get("max_close_ts", 0)),
    )
    max_mt4_ts = int(pools_meta.get("mt4", {}).get("max_close_ts", 0))
    meta_doc = {
        "schema": FAST_CACHE_SCHEMA,
        "version": __version__,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(time.time() - t0, 2),
        "history_end_date": history_end_date,
        "execution_fill_mode": "next_open_with_c05_deferral_and_close_clamped_trail",
        "cache_npz_path": str(npz_p),
        "cache_npz_sha256": npz_sha,
        "scaler_path": str(Path(scaler_path)),
        "scaler_sha256": scaler.sha256(),
        "pure_bank_path": str(Path(pure_bank_path)),
        "pure_bank_sha256": pure_bank.sha256(),
        "zero_leakage_proof": {
            "max_domestic_close_ts": max_dom_ts,
            "design_2025_start_ts": int(DESIGN_2025_START_TS),
            "domestic_strictly_pre_2025": bool(max_dom_ts < DESIGN_2025_START_TS),
            "max_mt4_close_ts": max_mt4_ts,
            "mt4_2025_start_utc": int(MT4_2025_START_UTC),
            "mt4_strictly_pre_2025": bool(max_mt4_ts < MT4_2025_START_UTC),
            "vault_cartridge_consumption": 0,
        },
        "pools": pools_meta,
    }
    meta_p = npz_p.with_suffix(".meta.json")
    meta_p.write_text(json.dumps(meta_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[fast-cache DONE] elapsed={meta_doc['elapsed_seconds']}s, sha256={npz_sha[:16]}, out={npz_p}", flush=True)
    return meta_doc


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


def load_pre2025_fast_cache(
    cache_npz_path: Path | str,
    *,
    scaler_path: Path | str | None = None,
    pure_bank_path: Path | str | None = None,
) -> Pre2025FastCache:
    """Load read-only `<= 2024-12-31` cache in < 1 second with hard leakage guards."""
    npz_p = _resolve_cache_artifact_path(cache_npz_path)
    meta_p = npz_p.with_suffix(".meta.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    if str(meta.get("history_end_date", ""))[:10] > "2024-12-31":
        raise LeakageGuardError(f"Cache history_end_date={meta.get('history_end_date')} > 2024-12-31")
    sp = _resolve_cache_artifact_path(
        scaler_path if scaler_path else meta["scaler_path"], sibling_dir=npz_p.parent
    )
    bp = _resolve_cache_artifact_path(
        pure_bank_path if pure_bank_path else meta["pure_bank_path"], sibling_dir=npz_p.parent
    )
    scaler = load_frozen_scaler(sp)
    pure_bank = load_pure_prototype_bank(bp)
    if meta.get("scaler_sha256") and scaler.sha256() != meta["scaler_sha256"]:
        raise ValueError(f"Scaler SHA256 mismatch: cache={meta['scaler_sha256']} vs file={scaler.sha256()}")

    with np.load(npz_p, allow_pickle=False) as npz:
        dom_all15 = _unpack_pool_view(npz, "dom_all15", meta["pools"]["dom_all15"])
        dom_short = (
            _unpack_pool_view(npz, "dom_short_5m10m", meta["pools"]["dom_short_5m10m"])
            if "dom_short_5m10m" in meta["pools"]
            else None
        )
        mt4 = (
            _unpack_pool_view(npz, "mt4", meta["pools"]["mt4"])
            if "mt4" in meta["pools"]
            else None
        )
        global_var = np.asarray(npz["global_var"], dtype=np.float64)

    return Pre2025FastCache(
        meta=meta,
        scaler=scaler,
        pure_bank=pure_bank,
        global_var=global_var,
        dom_all15=dom_all15,
        dom_short_5m10m=dom_short,
        mt4=mt4,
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
) -> dict[str, Any]:
    """Load & featurize matching items from `triage_samples_pool.json` + `triage_bars/TRG-*.json`.

    Guarantees:
    - Physical stripping of all outcome/PnL/exit fields (`Lock B`).
    - Strict causality: truncates bar slice to `bars[:window_end_idx + 1]` BEFORE building
      `SeriesFeatureCache`, guaranteeing 0-bit dependency on any bar after `window_end_idx`.
    - Explicit accounting of skipped samples (never guesses empty direction).
    """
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
# Fast Query & Role-Aware Conditional Audit
# ---------------------------------------------------------------------------


def _summarize_slice(
    pool: CachedPoolView,
    mask: np.ndarray,
    *,
    arm: str = "trail3p",
) -> dict[str, Any]:
    idx = np.flatnonzero(mask)
    n = int(idx.size)
    if n == 0:
        return {"n_events": 0, "arm": arm}
    if arm == "fixed2r":
        r1_full = pool.fixed2r_net_1t
        r2_full = pool.fixed2r_net_2t
    elif arm == "steplock":
        r1_full = pool.steplock_net_1t
        r2_full = pool.steplock_net_2t
    else:
        r1_full = pool.trail3p_net_1t
        r2_full = pool.trail3p_net_2t

    valid_mask = np.asarray(mask, dtype=bool) & np.isfinite(r1_full) & np.isfinite(r2_full)
    idx = np.flatnonzero(valid_mask)
    n = int(idx.size)
    if n == 0:
        return {"n_events": 0, "arm": arm}
    r1 = r1_full[idx].astype(np.float64)
    r2 = r2_full[idx].astype(np.float64)

    sym_conc = _compute_symbol_concentration_metrics(pool, valid_mask, r1_full, r2_full)
    return {
        "arm": arm,
        "n_events": n,
        "mean_1t_r": round(float(np.mean(r1)), 4),
        "mean_2t_r": round(float(np.mean(r2)), 4),
        "sum_1t_r": round(float(np.sum(r1)), 2),
        "sum_2t_r": round(float(np.sum(r2)), 2),
        "win_rate_2t": round(float(np.mean(r2 > 0.0)), 4),
        "winsorized_95_net_2t_r": round(float(compute_winsorized_top_pct_net_r(r2, top_pct=0.05, cap_r=1.90)), 2),
        "p_mfe_ge_3r": round(float(np.mean(pool.hit_3r_before_sl[idx])), 4),
        "p_instant_stop": round(float(np.mean(pool.instant_stop[idx])), 4),
        "ex_top2_symbols_net_2t_r": sym_conc["ex_top2_symbols_net_2t_r"],
        "n_symbols_positive": sym_conc["n_positive_symbols_2t"],
        "n_symbols_active": sym_conc["n_active_symbols"],
        "across_symbol_median_net_2t_r": sym_conc["median_symbol_mean_2t_r"],
    }


def _recall_top_k_twins(
    pool: CachedPoolView | None,
    centroid_z: np.ndarray,
    inv_var: np.ndarray,
    *,
    base_mask: np.ndarray | None = None,
    k_nn: int = 80,
    top_examples: int = 20,
    primary_arm: str = "trail3p",
) -> dict[str, Any]:
    if pool is None or pool.n == 0:
        return {"n_pool": 0, "n_twins": 0, "top20_twins": []}
    m = np.ones(pool.n, dtype=bool) if base_mask is None else np.asarray(base_mask, dtype=bool)
    pool_idx = np.flatnonzero(m)
    if pool_idx.size == 0:
        return {"n_pool": 0, "n_twins": 0, "top20_twins": []}

    dists = _hybrid_distance_to_point(pool.z_18[pool_idx], centroid_z, inv_var)
    k_eff = min(int(k_nn), pool_idx.size)
    loc = np.argpartition(dists, k_eff - 1)[:k_eff] if k_eff < pool_idx.size else np.arange(pool_idx.size)
    loc = loc[np.argsort(dists[loc])]
    abs_idx = pool_idx[loc]

    sel_mask = np.zeros(pool.n, dtype=bool)
    sel_mask[abs_idx] = True

    top_list = [
        {
            "rank": r + 1,
            "symbol": pool.symbols[int(pool.sym_idx[i])],
            "contract": pool.contracts[int(pool.contract_idx[i])],
            "timeframe": pool.timeframes[int(pool.tf_idx[i])],
            "ts_utc_or_wall": _fmt_ts(int(pool.open_ts[i])),
            "open_ts": int(pool.open_ts[i]),
            "sgn": int(pool.sgn[i]),
            "hybrid_dist": round(float(dists[loc[r]]), 4),
            "mfe_48h_r": round(float(pool.mfe_48h_r[i]), 3),
            "hit_3r_before_sl": bool(pool.hit_3r_before_sl[i]),
            "instant_stop": bool(pool.instant_stop[i]),
            "fixed2r_net_2t_r": round(float(pool.fixed2r_net_2t[i]), 3),
            "trail3p_net_2t_r": round(float(pool.trail3p_net_2t[i]), 3),
            "steplock_net_2t_r": (
                round(float(pool.steplock_net_2t[i]), 3) if np.isfinite(pool.steplock_net_2t[i]) else None
            ),
        }
        for r, i in enumerate(abs_idx[:top_examples].tolist())
    ]

    return {
        "n_pool": int(pool_idx.size),
        "n_twins": int(k_eff),
        "median_hybrid_dist": round(float(np.median(dists[loc])), 4),
        "trail3p": _summarize_slice(pool, sel_mask, arm="trail3p"),
        "fixed2r": _summarize_slice(pool, sel_mask, arm="fixed2r"),
        "steplock": (
            _summarize_slice(pool, sel_mask, arm="steplock")
            if primary_arm == "steplock" or np.any(np.isfinite(pool.steplock_net_2t[abs_idx]))
            else {"n_events": 0, "arm": "steplock"}
        ),
        "top20_twins": top_list,
    }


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


def run_fast_seed_query(
    cache: Pre2025FastCache,
    records: Sequence[FastSeedSample],
    *,
    query_label: str,
    role: str = "regime_recognition",  # positive_entry | negative_avoid | regime_recognition
    skipped_samples: Sequence[Mapping[str, Any]] = (),
    ledger_path: Path | str | None = None,
    k_nn: int = 80,
) -> dict[str, Any]:
    """Execute `< 10s` read-only regime recognition & <=2024 dual-track conditional audit."""
    t0 = time.time()
    if role not in ("positive_entry", "negative_avoid", "regime_recognition"):
        raise ValueError(f"Unsupported role: {role}")
    if not records:
        return {
            "query_label": query_label,
            "role": role,
            "n_aligned": 0,
            "n_skipped": len(skipped_samples),
            "skipped_samples": list(skipped_samples),
            "verdict": "NO_ALIGNED_SAMPLES",
        }

    X_seed = np.vstack([r.features_18 for r in records]).astype(np.float64)
    Z_seed = cache.scaler.transform(X_seed)

    # Deduplicate overlapping same-symbol same-direction annotations within 24h for unbiased centroid
    dedup_groups = _dedup_seed_cluster_indices(records, gap_sec=86400)
    Z_dedup = np.vstack([np.mean(Z_seed[g], axis=0) for g in dedup_groups])
    centroid_raw = np.mean(Z_seed, axis=0)
    centroid_dedup = np.mean(Z_dedup, axis=0)
    centroid = centroid_dedup  # Use deduped centroid as primary unbiased representation

    inv_var = 1.0 / np.maximum(cache.global_var, 0.10)

    # 1. Internal geometric cohesion (can the 18D machine recognize this family as ONE consistent pattern?)
    diff_c = Z_seed - centroid[None, :]
    d2_to_centroid = np.sum((diff_c * diff_c) * inv_var[None, :], axis=1)
    c_norm = max(float(np.linalg.norm(centroid)), 1e-12)
    z_norms = np.maximum(np.linalg.norm(Z_seed, axis=1), 1e-12)
    cos_to_centroid = (Z_seed @ centroid) / (z_norms * c_norm)
    med_d2 = float(np.median(d2_to_centroid))
    p75_d2 = float(np.percentile(d2_to_centroid, 75))
    frac_chi90 = float(np.mean(d2_to_centroid <= CHI2_18_900))
    med_cos = float(np.median(cos_to_centroid))

    if len(records) == 1:
        cohesion_label = "SINGLE_SEED"
    elif med_d2 <= 18.0 and med_cos >= 0.45:
        cohesion_label = "COHESIVE_SINGLE_REGIME"
    elif med_d2 <= CHI2_18_900 and med_cos >= 0.25:
        cohesion_label = "MODERATE_SPREAD_REGIME"
    else:
        cohesion_label = "HETEROGENEOUS_MIX_NEEDS_SUBSPLIT"

    # Top-5 feature shifts in plain Chinese
    portrait_cn, top_shifts = _describe_cluster_portrait(centroid)
    top5_shifts = []
    for idx_f in np.argsort(np.abs(centroid))[::-1][:5].tolist():
        val = float(centroid[idx_f])
        top5_shifts.append(
            {
                "feature": CORE_18_FEATURE_NAMES[idx_f],
                "cn_name": CORE_18_CN_LABELS[CORE_18_FEATURE_NAMES[idx_f]],
                "z_shift": round(val, 3),
                "direction_cn": "偏高" if val >= 0 else "偏低",
            }
        )

    # Pure <=2024 prototype assignment (zero post-2024 leakage!)
    p_ids_each, p_d2_each, _ = predict_pure_prototype(cache.pure_bank, Z_seed)
    c_pid, c_min_d2, _ = predict_pure_prototype(cache.pure_bank, centroid[None, :])
    nearest_p = int(c_pid[0])
    min_d2_p = float(c_min_d2[0])
    membership_status = "EXISTING_PROTOTYPE_VARIANT" if min_d2_p <= CHI2_18_900 else "NOVEL_REGIME_GROUP"
    proto_dist = {f"P{k}": int(np.sum(p_ids_each == k)) for k in range(cache.pure_bank.k_prototypes) if int(np.sum(p_ids_each == k)) > 0}
    pure_p_portrait, _ = _describe_cluster_portrait(cache.pure_bank.centroids_z[nearest_p])

    # Timeframe composition of input seeds
    tf_counts: dict[str, int] = {}
    fms_counts: dict[str, int] = {}
    for r in records:
        tf_counts[r.timeframe] = tf_counts.get(r.timeframe, 0) + 1
        fk = f"{r.fms[0]}-{r.fms[1]}-{r.fms[2]}"
        fms_counts[fk] = fms_counts.get(fk, 0) + 1

    # 2. Dual-track <=2024 Top-80 historical twin recall
    dom = cache.dom_all15
    m_dom_all = np.ones(dom.n, dtype=bool)
    m_dom_swing = dom.tf_mask(("60m", "120m"))
    rec_dom_all = _recall_top_k_twins(dom, centroid, inv_var, base_mask=m_dom_all, k_nn=k_nn, top_examples=20, primary_arm="trail3p")
    rec_dom_swing = _recall_top_k_twins(dom, centroid, inv_var, base_mask=m_dom_swing, k_nn=k_nn, top_examples=20, primary_arm="trail3p")

    rec_short_low6: dict[str, Any] = {"n_pool": 0, "n_twins": 0, "top20_twins": []}
    if cache.dom_short_5m10m is not None and cache.dom_short_5m10m.n > 0:
        sh = cache.dom_short_5m10m
        m_low6 = (
            sh.sym_mask(LOWCOST6_SYMBOLS)
            & (sh.stop_ticks >= 14.0)
            & np.isfinite(sh.cost_1t_r)
            & (sh.cost_1t_r <= 0.18)
        )
        rec_short_low6 = _recall_top_k_twins(sh, centroid, inv_var, base_mask=m_low6, k_nn=k_nn, top_examples=20, primary_arm="steplock")

    rec_mt4: dict[str, Any] = {"n_pool": 0, "n_twins": 0, "top20_twins": []}
    if cache.mt4 is not None and cache.mt4.n > 0:
        rec_mt4 = _recall_top_k_twins(cache.mt4, centroid, inv_var, k_nn=min(k_nn, 80), top_examples=10, primary_arm="trail3p")

    # 3. Role-aware conditional ablation (C-01 non-overlapping pools!)
    ablation_all15 = _evaluate_conditional_ablation(
        dom,
        centroid,
        inv_var,
        slice_name="All_15_15m_120m_trail3p",
        base_mask=dom.c01_trail3p,
        arm="trail3p",
    )
    ablation_swing = _evaluate_conditional_ablation(
        dom,
        centroid,
        inv_var,
        slice_name="All_15_60m_120m_trail3p",
        base_mask=dom.c01_trail3p & m_dom_swing,
        arm="trail3p",
    )
    ablation_c0_swing = _evaluate_conditional_ablation(
        dom,
        centroid,
        inv_var,
        slice_name="All_15_60m_120m_PureC0Profile_trail3p",
        base_mask=dom.c01_trail3p & m_dom_swing & dom.pure_c0_mask,
        arm="trail3p",
    )
    ablation_short_low6: dict[str, Any] = {"slice_name": "LowCost6_5m10m_steplock", "n_baseline": 0}
    if cache.dom_short_5m10m is not None and cache.dom_short_5m10m.n > 0:
        sh = cache.dom_short_5m10m
        m_low6_c01 = (
            sh.c01_steplock
            & sh.sym_mask(LOWCOST6_SYMBOLS)
            & (sh.stop_ticks >= 14.0)
            & np.isfinite(sh.cost_1t_r)
            & (sh.cost_1t_r <= 0.18)
        )
        ablation_short_low6 = _evaluate_conditional_ablation(
            sh,
            centroid,
            inv_var,
            slice_name="LowCost6_5m10m_steplock",
            base_mask=m_low6_c01,
            arm="steplock",
        )
    ablation_mt4: dict[str, Any] = {"slice_name": "MT4_30m_240m_trail3p", "n_baseline": 0}
    if cache.mt4 is not None and cache.mt4.n > 0:
        ablation_mt4 = _evaluate_conditional_ablation(
            cache.mt4,
            centroid,
            inv_var,
            slice_name="MT4_30m_240m_trail3p",
            base_mask=cache.mt4.c01_trail3p,
            arm="trail3p",
        )

    # Objective role-aware synthesis verdict
    verdict, verdict_reason = _synthesize_role_verdict(
        role=role,
        cohesion_label=cohesion_label,
        rec_dom_all=rec_dom_all,
        rec_dom_swing=rec_dom_swing,
        rec_mt4=rec_mt4,
        ablation_all15=ablation_all15,
        ablation_swing=ablation_swing,
        ablation_c0_swing=ablation_c0_swing,
        ablation_mt4=ablation_mt4,
    )

    ledger_stats = read_evolution_ledger_stats(ledger_path) if ledger_path else read_evolution_ledger_stats("runs/evolution_ledger.jsonl")

    return {
        "schema": "self_learner_v603_fast_seed_query_result",
        "query_label": query_label,
        "role": role,
        "elapsed_seconds": round(time.time() - t0, 3),
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "zero_leakage_declaration": {
            "history_end_date": cache.meta["history_end_date"],
            "domestic_strictly_pre_2025": cache.meta["zero_leakage_proof"]["domestic_strictly_pre_2025"],
            "mt4_strictly_pre_2025": cache.meta["zero_leakage_proof"]["mt4_strictly_pre_2025"],
            "outcomes_physically_stripped": True,
            "scaler_refitted": False,
            "vault_cartridge_consumption": 0,
        },
        "sample_summary": {
            "n_aligned": len(records),
            "n_unique_symbol_day_events": len(dedup_groups),
            "n_skipped": len(skipped_samples),
            "timeframe_counts": tf_counts,
            "fms_counts": fms_counts,
            "centroid_raw_vs_dedup_l2": round(float(np.linalg.norm(centroid_raw - centroid_dedup)), 4),
            "skipped_samples": list(skipped_samples),
            "aligned_sample_ids": [r.sample_id for r in records],
        },
        "regime_recognition": {
            "cohesion_label": cohesion_label,
            "median_mahal_sq_to_family_centroid": round(med_d2, 3),
            "p75_mahal_sq_to_family_centroid": round(p75_d2, 3),
            "frac_within_chi2_90": round(frac_chi90, 4),
            "median_cosine_to_family_centroid": round(med_cos, 4),
            "portrait_cn": portrait_cn,
            "top5_feature_shifts": top5_shifts,
            "nearest_pure_pre2025_prototype": f"P{nearest_p}",
            "nearest_pure_prototype_portrait_cn": pure_p_portrait,
            "min_mahal_sq_to_pure_bank": round(min_d2_p, 3),
            "chi2_18_900_threshold": round(CHI2_18_900, 3),
            "membership_status": membership_status,
            "member_pure_prototype_distribution": proto_dist,
            "centroid_z_18": [round(float(v), 5) for v in centroid.tolist()],
        },
        "twin_recall_pre2025": {
            "domestic_all15_15m_120m": rec_dom_all,
            "domestic_all15_60m_120m": rec_dom_swing,
            "domestic_lowcost6_5m_10m": rec_short_low6,
            "mt4_xau_oil": rec_mt4,
        },
        "conditional_ablation_pre2025": {
            "all15_15m_120m": ablation_all15,
            "all15_60m_120m": ablation_swing,
            "all15_60m_120m_pure_c0": ablation_c0_swing,
            "lowcost6_5m_10m": ablation_short_low6,
            "mt4_30m_240m": ablation_mt4,
        },
        "verdict": verdict,
        "verdict_reason": verdict_reason,
        "feature_evolution_ledger": ledger_stats,
    }


def _synthesize_role_verdict(
    *,
    role: str,
    cohesion_label: str,
    rec_dom_all: Mapping[str, Any],
    rec_dom_swing: Mapping[str, Any],
    rec_mt4: Mapping[str, Any],
    ablation_all15: Mapping[str, Any],
    ablation_swing: Mapping[str, Any],
    ablation_c0_swing: Mapping[str, Any],
    ablation_mt4: Mapping[str, Any],
) -> tuple[str, str]:
    if role == "positive_entry":
        sw_2t = float(rec_dom_swing.get("trail3p", {}).get("mean_2t_r", -9.0))
        sw_ex2 = float(rec_dom_swing.get("trail3p", {}).get("ex_top2_symbols_net_2t_r", -9.0))
        mt4_2t = float(rec_mt4.get("trail3p", {}).get("mean_2t_r", -9.0))
        if sw_2t > 0.05 and sw_ex2 > 0.0 and mt4_2t > 0.0:
            return (
                "GOLDMINE_CANDIDATE_FOR_WHITEBOX",
                f"60m+120m十五品种2t={sw_2t:+.4f}R(去前二={sw_ex2:+.1f}R)且外盘2t={mt4_2t:+.4f}R双正，可推进白盒验证。",
            )
        if sw_2t <= 0.0 and mt4_2t <= 0.0:
            return (
                "ILLUSION_OR_NOISE_REJECT",
                f"国内与外盘次棒开盘2t双负（国内60/120m={sw_2t:+.4f}R，外盘={mt4_2t:+.4f}R），建议直接证伪封存。",
            )
        return (
            "MIXED_SINGLE_MARKET_OR_WEAK",
            f"单市场偏弱或跨市场分裂（国内60/120m={sw_2t:+.4f}R，外盘={mt4_2t:+.4f}R），暂不立项写策略。",
        )

    # negative_avoid or regime_recognition
    t_all = (ablation_all15.get("tiers") or [{}])[0]
    t_sw = (ablation_swing.get("tiers") or [{}])[0]
    t_c0 = (ablation_c0_swing.get("tiers") or [{}])[0]
    t_mt4 = (ablation_mt4.get("tiers") or [{}])[0]

    in_all_2t = float(t_all.get("matched_mean_2t_r", 0.0))
    in_sw_2t = float(t_sw.get("matched_mean_2t_r", 0.0))
    in_c0_2t = float(t_c0.get("matched_mean_2t_r", 0.0))
    in_mt4_2t = float(t_mt4.get("matched_mean_2t_r", 0.0))
    c0_veto_ret = float(t_c0.get("hard_veto_0x", {}).get("top5pct_fat_tail_r_retention", 1.0))
    sw_veto_ret = float(t_sw.get("hard_veto_0x", {}).get("top5pct_fat_tail_r_retention", 1.0))

    if in_sw_2t > 0.05 or in_c0_2t > 0.05:
        return (
            "WARN_POSITIVE_EXPECTANCY_IN_SWING_DO_NOT_BAN",
            f"在60m+120m真实合约近邻区仍为正期望（全池紧核心2t={in_sw_2t:+.4f}R、C0内={in_c0_2t:+.4f}R），硬拦将误杀盈利与肥尾（肥尾留存仅{min(sw_veto_ret, c0_veto_ret)*100:.1f}%）。",
        )
    if in_all_2t < -0.02 and in_sw_2t <= 0.0 and in_mt4_2t <= 0.0:
        if sw_veto_ret >= 0.95 and c0_veto_ret >= 0.95:
            return (
                "CONFIRMED_TOXIC_CANDIDATE_SOFT_GUARD",
                f"国内全周期({in_all_2t:+.4f}R)、中大周期({in_sw_2t:+.4f}R)与外盘({in_mt4_2t:+.4f}R)紧核心一致偏负，且拦截几乎不伤前5%肥尾（留存{min(sw_veto_ret, c0_veto_ret)*100:.1f}%），可作候选软降权护栏验证。",
            )
        return (
            "TOXIC_MEAN_BUT_CONTAINS_FAT_TAILS_SOFT_ONLY",
            f"均值偏负但仍含部分肥尾（硬禁肥尾留存{min(sw_veto_ret, c0_veto_ret)*100:.1f}%），严禁硬拦截，仅可观察或试0.5x软降权。",
        )
    return (
        "REGIME_LOGGED_NO_UNIFORM_BAN_EDGE",
        f"形态已落入18维识别空间（凝聚度={cohesion_label}），但2024前跨市场失血不够一致（全周期={in_all_2t:+.4f}R，60/120m={in_sw_2t:+.4f}R，外盘={in_mt4_2t:+.4f}R），先保留识别标签待整合研究。",
    )


def render_fast_query_report_md(res: Mapping[str, Any]) -> str:
    """Render standardized 5-item Chinese audit report purely from result JSON (Iron Rule 7)."""
    lines: list[str] = []
    ss = res["sample_summary"]
    rr = res["regime_recognition"]
    tw = res["twin_recall_pre2025"]
    ab = res["conditional_ablation_pre2025"]
    led = res["feature_evolution_ledger"]
    zld = res["zero_leakage_declaration"]

    lines.append(f"# 快速离线形态识别与 2024 前双轨体检报告：{res['query_label']}")
    lines.append("")
    lines.append(
        f"> **生成时间**：`{res['generated_at']}`｜**角色口径**：`{res['role']}`｜**耗时**：`{res['elapsed_seconds']}s`｜"
        f"**历史截断**：`<= {zld['history_end_date']}`｜**弹匣消耗**：`0`"
    )
    lines.append(f"> **综合裁定**：`{res['verdict']}` — {res['verdict_reason']}")
    lines.append("")

    lines.append("## [1] 形态识别与归属")
    lines.append(
        f"- **样本对齐**：有效 `{ss['n_aligned']}` 条（去同品种24h重叠后 `{ss['n_unique_symbol_day_events']}` 个独立事件），跳过 `{ss['n_skipped']}` 条；"
        f"去重前后质心漂移 `{ss['centroid_raw_vs_dedup_l2']}`。"
    )
    lines.append(
        f"- **簇内几何一致性**：`{rr['cohesion_label']}`（到本族质心中位马氏距离平方 `{rr['median_mahal_sq_to_family_centroid']}`，"
        f"75分位 `{rr['p75_mahal_sq_to_family_centroid']}`，`<=25.99` 占比 `{rr['frac_within_chi2_90']*100:.1f}%`，中位余弦相似度 `{rr['median_cosine_to_family_centroid']}`）。"
    )
    lines.append(
        f"- **纯 2024 前原型归属**：`{rr['membership_status']}` → 最近原型 **`{rr['nearest_pure_pre2025_prototype']}`**（马氏距离平方 `{rr['min_mahal_sq_to_pure_bank']}` vs 阈值 `{rr['chi2_18_900_threshold']}`；成员分布 `{rr['member_pure_prototype_distribution']}`）。"
    )
    lines.append("- **机器眼中该形态 Top-5 几何特征偏移**：")
    for s in rr["top5_feature_shifts"]:
        lines.append(f"  - {s['cn_name']}（`{s['feature']}`）：`{s['z_shift']:+.3f}`（{s['direction_cn']}）")
    lines.append("")

    lines.append("## [2] 2024 前双轨历史孪生体检（Top-80 邻域 · 次棒开盘）")
    lines.append("| 历史池 | 离场口径 | 孪生笔数 | 1跳/2跳净期望 | 95%缩尾2跳 | 肥尾率(>=3R) | 速死率 | 去前二品种2跳净R |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for lbl, node, arm in (
        ("国内十五品种 (15m~120m)", tw["domestic_all15_15m_120m"], "trail3p"),
        ("国内十五品种 (60m+120m)", tw["domestic_all15_60m_120m"], "trail3p"),
        ("国内低摩擦六品种 (5m/10m)", tw["domestic_lowcost6_5m_10m"], "steplock"),
        ("外盘 MT4 金油 (30m~240m)", tw["mt4_xau_oil"], "trail3p"),
    ):
        st = node.get(arm, {})
        if st.get("n_events", 0) > 0:
            lines.append(
                f"| {lbl} | `{arm}` | {st['n_events']} | `{st['mean_1t_r']:+.4f}` / `{st['mean_2t_r']:+.4f}` | "
                f"`{st['winsorized_95_net_2t_r']:+.2f}R` | `{st['p_mfe_ge_3r']*100:.1f}%` | "
                f"`{st['p_instant_stop']*100:.1f}%` | `{st['ex_top2_symbols_net_2t_r']:+.2f}R` ({st['n_symbols_positive']}/{st['n_symbols_active']}正) |"
            )
    lines.append("")

    lines.append("### Top-10 最近国内十五品种历史孪生（供按需抽查肉眼一致性）")
    lines.append("| 排名 | 品种/合约 | 周期 | 时间 | 方向 | 混合距离 | 48h最大有利 | 宽吊灯2跳 | 2R框2跳 |")
    lines.append("| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |")
    for r in tw["domestic_all15_15m_120m"].get("top20_twins", [])[:10]:
        lines.append(
            f"| {r['rank']} | `{r['symbol']}` / `{r['contract']}` | {r['timeframe']} | `{r['ts_utc_or_wall']}` | "
            f"{'多' if r['sgn']>0 else '空'} | {r['hybrid_dist']:.3f} | `{r['mfe_48h_r']:+.2f}R` | "
            f"`{r['trail3p_net_2t_r']:+.2f}R` | `{r['fixed2r_net_2t_r']:+.2f}R` |"
        )
    lines.append("")

    lines.append("## [3] 条件增量与前 5% 肥尾防误杀对照（C-01 非重叠真实合约）")
    lines.append("| 检验切片 | 匹配半径(占比) | 命中笔数 | 命中区2跳均值(相对其余差) | 命中前5%肥尾笔数(贡献R) | 硬禁入(0x)净R变/缩尾变/肥尾留存 | 软降权(0.5x)净R变/缩尾变/肥尾留存 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for key, cn_lbl in (
        ("all15_15m_120m", "十五品种全周期(宽吊灯)"),
        ("all15_60m_120m", "十五品种60+120m(宽吊灯)"),
        ("all15_60m_120m_pure_c0", "主力纯C0剖面60+120m"),
        ("lowcost6_5m_10m", "低摩擦六品种5/10m(阶梯锁利)"),
        ("mt4_30m_240m", "外盘金油(宽吊灯)"),
    ):
        node = ab.get(key, {})
        for tr in node.get("tiers", []):
            hv = tr["hard_veto_0x"]
            sv = tr["soft_downweight_0p5x"]
            lines.append(
                f"| {cn_lbl} | Top {int(tr['radius_quantile']*100)}% ({tr['match_rate']*100:.1f}%) | {tr['n_matched']}/{node['n_baseline']} | "
                f"`{tr['matched_mean_2t_r']:+.4f}R` (`{tr['matched_minus_rest_2t_r']:+.4f}R`) | "
                f"{tr['top5pct_fat_tails_hit_count']}/{tr['top5pct_fat_tails_total_count']} (`{tr['top5pct_fat_tails_hit_r']:+.1f}R`) | "
                f"`{hv['delta_net_2t_r']:+.1f}R` / `{hv['delta_winsorized_95_2t_r']:+.1f}R` / `{hv['top5pct_fat_tail_r_retention']*100:.1f}%` | "
                f"`{sv['delta_net_2t_r']:+.1f}R` / `{sv['delta_winsorized_95_2t_r']:+.1f}R` / `{sv['top5pct_fat_tail_r_retention']*100:.1f}%` |"
            )
    lines.append("")

    lines.append("## [4] 特征维度与试次账本状态")
    lines.append(
        f"- 当前核心广角特征池：**`{led['core_feature_dim']} / 24` 维（默认冻结，本次未新增公式）**｜"
        f"账本 [`evolution_ledger.jsonl`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/runs/evolution_ledger.jsonl) "
        f"累计试次 `N_trials = {led['cumulative_trials']}`（通过 `{led['n_passed']}`，驳回 `{led['n_rejected']}`）。"
    )
    lines.append("")

    lines.append("## [5] 防窥探与弹匣声明")
    lines.append(
        f"- 历史严格截断 `<= {zld['history_end_date']}` 验证通过（国内 `{zld['domestic_strictly_pre_2025']}`、外盘 `{zld['mt4_strictly_pre_2025']}`）；"
        f"事后结局物理剥离；未重拟合缩放器；样本外弹匣消耗 `0`（国内 `2025=1/3, 2026=0/1`；外盘 `2025=0/2, 2026=0/1`）。"
    )
    return "\n".join(lines) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Fast <=2024 offline cache builder & triage/seed regime query engine")
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("build-cache", help="One-time build of read-only <=2024 real-contract & MT4 .npz cache")
    pb.add_argument("--domestic-archive", type=str, required=True)
    pb.add_argument("--mt4-sqlite", type=str, default=None)
    pb.add_argument("--scaler-path", type=str, default="runs/v60_phase3_sample_atlas/scaler_2016_2024.json")
    pb.add_argument("--pure-bank-path", type=str, default="runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json")
    pb.add_argument("--cache-out", type=str, default="runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz")
    pb.add_argument("--history-end-date", type=str, default="2024-12-31")
    pb.add_argument("--no-short-5m10m", action="store_true")

    pq = sub.add_parser("query-triage", help="Fast (<10s) query of triage_samples_pool.json families against <=2024 cache")
    pq.add_argument("--cache-npz", type=str, default="runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz")
    pq.add_argument("--triage-pool", type=str, default="quant_lib/diagnostics/triage_samples_pool.json")
    pq.add_argument("--families", type=str, default=None, help="Comma-separated triage family names")
    pq.add_argument("--ids", type=str, default=None, help="Comma-separated TRG-* IDs")
    pq.add_argument("--label", type=str, required=True, help="Human-readable query label")
    pq.add_argument("--role", type=str, default="regime_recognition", choices=("positive_entry", "negative_avoid", "regime_recognition"))
    pq.add_argument("--ledger-path", type=str, default="runs/evolution_ledger.jsonl")
    pq.add_argument("--out-dir", type=str, required=True)
    pq.add_argument("--k-nn", type=int, default=80)

    ps = sub.add_parser("query-seeds", help="Fast (<10s) query of --seed-samples-dir JSONs against <=2024 cache")
    ps.add_argument("--cache-npz", type=str, default="runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz")
    ps.add_argument("--seed-samples-dir", type=str, required=True)
    ps.add_argument("--samples-root", type=str, default="strategy-research-v2")
    ps.add_argument("--domestic-archive", type=str, default="market-data/tq-pro-archive")
    ps.add_argument("--mt4-sqlite", type=str, default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    ps.add_argument("--label", type=str, required=True)
    ps.add_argument("--role", type=str, default="positive_entry", choices=("positive_entry", "negative_avoid", "regime_recognition"))
    ps.add_argument("--ledger-path", type=str, default="runs/evolution_ledger.jsonl")
    ps.add_argument("--out-dir", type=str, required=True)
    ps.add_argument("--k-nn", type=int, default=80)

    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == "build-cache":
        build_pre2025_fast_cache(
            domestic_archive=args.domestic_archive,
            mt4_sqlite=args.mt4_sqlite,
            scaler_path=args.scaler_path,
            pure_bank_path=args.pure_bank_path,
            cache_npz_path=args.cache_out,
            history_end_date=args.history_end_date,
            include_short_5m10m=(not args.no_short_5m10m),
        )
        return 0

    if args.cmd == "query-triage":
        cache = load_pre2025_fast_cache(args.cache_npz)
        fams = [x.strip() for x in args.families.split(",") if x.strip()] if args.families else None
        ids = [x.strip() for x in args.ids.split(",") if x.strip()] if args.ids else None
        loaded = load_triage_pool_samples(args.triage_pool, families=fams, sample_ids=ids)
        res = run_fast_seed_query(
            cache,
            loaded["records"],
            query_label=args.label,
            role=args.role,
            skipped_samples=loaded["skipped"],
            ledger_path=args.ledger_path,
            k_nn=args.k_nn,
        )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "fast_query_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "fast_query_report.md").write_text(render_fast_query_report_md(res), encoding="utf-8")
        print(
            f"[fast-query DONE] label={args.label} aligned={loaded['n_aligned']} skipped={loaded['n_skipped']} "
            f"elapsed={res['elapsed_seconds']}s verdict={res['verdict']} out={out_dir}",
            flush=True,
        )
        return 0

    if args.cmd == "query-seeds":
        cache = load_pre2025_fast_cache(args.cache_npz)
        resolver = MarketSeriesResolver(
            samples_root=Path(args.samples_root),
            domestic_archive=Path(args.domestic_archive),
            mt4_sqlite=(Path(args.mt4_sqlite) if args.mt4_sqlite and Path(args.mt4_sqlite).is_file() else None),
        )
        rep = load_manual_samples(args.seed_samples_dir, resolver=resolver, source_type="seed_sample", compute_probes=False)
        recs = [
            FastSeedSample(
                sample_id=r.record_id,
                family=(r.manual_groups[0] if r.manual_groups else "seed"),
                symbol=r.symbol,
                timeframe=r.timeframe,
                sgn=r.sgn,
                fms=r.fms,
                fms_source="sample_loader",
                anchor_idx=r.anchor_idx,
                anchor_mode=r.anchor_mode,
                anchor_shift_bars=r.anchor_shift_bars,
                anchor_ts=r.anchor_ts,
                bars_before_anchor=r.bars_before_anchor,
                features_18=r.features_18,
            )
            for r in rep.records
        ]
        res = run_fast_seed_query(
            cache,
            recs,
            query_label=args.label,
            role=args.role,
            skipped_samples=rep.unaligned_samples,
            ledger_path=args.ledger_path,
            k_nn=args.k_nn,
        )
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "fast_query_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "fast_query_report.md").write_text(render_fast_query_report_md(res), encoding="utf-8")
        print(
            f"[fast-query DONE] label={args.label} aligned={len(recs)} skipped={len(rep.unaligned_samples)} "
            f"elapsed={res['elapsed_seconds']}s verdict={res['verdict']} out={out_dir}",
            flush=True,
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
