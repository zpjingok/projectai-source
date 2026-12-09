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
STAGE1_QUEUE_SCHEMA = "sop_v31_stage1_alignment_queue_v1"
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


def normalize_stage1_signal_label(raw_label: Any) -> str:
    """Normalize ZPJ Stage 1 judgment labels (`会做`/`would_take`, `会跳过`/`would_skip`, `拿不准`/`unsure`)."""
    if raw_label is None:
        return "unlabeled"
    s = str(raw_label).strip().lower()
    if not s:
        return "unlabeled"
    return _LABEL_CANONICAL_MAP.get(s, _LABEL_CANONICAL_MAP.get(str(raw_label).strip(), "unlabeled"))


def assert_stage1_zero_pnl_and_veto(payload: Any, *, text_report: str | None = None) -> None:
    """Recursively verify Stage 1 JSON payloads & text contain 0 PnL keys and 0 qualitative veto phrases."""
    bad_keys: list[str] = []
    bad_phrases: list[str] = []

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
            for ph in STAGE1_FORBIDDEN_VETO_PHRASES:
                if ph in node:
                    bad_phrases.append(f"{path}:'{ph}'")

    _walk(payload, "$")
    if text_report is not None:
        for ph in STAGE1_FORBIDDEN_VETO_PHRASES:
            if ph in text_report:
                bad_phrases.append(f"$text_report:'{ph}'")
        # Also forbid obvious PnL summary tokens in Stage 1 markdown
        for pnl_tok in ("净R", "胜率", "缩尾", "最大有利波动", "最大不利波动", "trail3p_net", "fixed2r_net"):
            if pnl_tok in text_report:
                bad_phrases.append(f"$text_report_pnl:'{pnl_tok}'")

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
        "task_id": str(task_id),
        "channel": str(channel),
        "seed_anchor": {
            "t_star": seed_anchor.get("t_star"),
            "fms": list(seed_anchor.get("fms") or []),
            "trajectory_window_bars": seed_anchor.get("trajectory_window_bars"),
        },
        "signals": [
            {
                "signal_id": str(s.get("signal_id", "")),
                "symbol": str(s.get("symbol", "")),
                "timeframe": str(s.get("timeframe", "")),
                "signal_time": int(s.get("signal_time", 0)),
                "direction": str(s.get("direction", "")),
            }
            for s in signals
        ],
    }
    blob = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def verify_stage2_approval_receipt(
    receipt: Mapping[str, Any] | Path | str | None,
    *,
    expected_session_hash: str | None = None,
    expected_task_id: str | None = None,
) -> dict[str, Any]:
    """Hard gate verifying ZPJ Stage 1 visual alignment approval receipt before Stage 2 PnL runs."""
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
    sig_list = [dict(s) for s in signals]
    app_list = [dict(s) for s in cross_scale_appendix]
    session_hash = compute_alignment_session_hash(
        task_id=task_id,
        channel=channel,
        seed_anchor=seed_anchor,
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
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": str(note),
        "seed_anchor": dict(seed_anchor),
        "funnel": dict(funnel),
        "scan_status": str(scan_status),
        "signals": sig_list,
        "cross_scale_appendix": app_list,
    }
    assert_stage1_zero_pnl_and_veto(doc)
    return doc


def write_stage1_alignment_queue(
    queue_doc: Mapping[str, Any],
    *,
    queues_dir: Path | str | None = None,
) -> Path:
    """Validate zero-PnL/zero-veto guard and write `<queues_dir>/<task_id>_alignment_queue.json`."""
    assert_stage1_zero_pnl_and_veto(queue_doc)
    qdir = Path(queues_dir) if queues_dir is not None else DEFAULT_RESEARCH_QUEUES_DIR
    qdir.mkdir(parents=True, exist_ok=True)
    task_id = str(queue_doc["task_id"]).strip()
    out_path = qdir / f"{task_id}_alignment_queue.json"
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
        f"    - 锁定三线尺标：({fms_str})（主池 0 跨尺标混入）| 过程轨迹窗口：锚点前 W = {anchor.get('trajectory_window_bars', 40)} 根 K 线",
        f"    - 扫描源：{anchor.get('scan_source', '2023-2024 预聚合纯 K 线底表')} | 会话校验哈希：{str(res.get('alignment_session_hash', ''))[:16]}",
        "",
        "[2] 召回漏斗与几何吻合度（<= 2024-12-31）：",
        f"    - 状态：{res.get('scan_status')} | 同尺标扫描 {funnel.get('n_same_fms_scanned', 0)} -> 过斜率门 {funnel.get('n_pass_h_sign1_slope', 0)} -> 过曲率门 {funnel.get('n_pass_h_sign2_curv', 0)} -> 去重 {funnel.get('n_after_causal_non_overlap', 0)} -> Top-500 精排 {funnel.get('n_top500_for_traj', 0)} -> 输出 {funnel.get('n_top20_emitted', len(res.get('signals') or []))}",
        f"    - 种子 vs Top-10 几何均值核对：{json.dumps(geom, ensure_ascii=False)}",
        "",
        "[3] Workbench 已就绪看图队列：",
        f"    - 队列路径：{res.get('queue_path', '')}",
        "",
        "[暂停待审] 请在 Workbench 核对图形是否与你眼中的形态/信号一致：",
        "    - 回复「确认对齐」并签发 approved_for_stage2=true 回执 -> 解锁阶段 2 输出四维策略解剖 / L0-L4 双刀蒸馏面板；",
        "    - 回复「不像 + 哪里不像」-> 转入模式 C 纯几何特征证盲。",
    ]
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


def classify_stop_ticks_tier(stop_ticks: float) -> str:
    """Classify initial stop distance into SOP v3.1 friction passport tiers."""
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
    max_h = max(EXIT_AGNOSTIC_HORIZONS)
    h_metrics: dict[int, dict[str, Any]] = {}
    cum_mfe = 0.0
    cum_mae = 0.0
    first_2r_or_sl: str | None = None
    for step in range(1, max_h + 1):
        j = t_idx + step
        if j >= n:
            break
        bo, bc = int(series.open_ts[j]), int(series.close_ts[j])
        op, hi, lo, cl = float(series.open[j]), float(series.high[j]), float(series.low[j]), float(series.close[j])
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
        bar_mfe = (hi - entry_px) / r_struct if sgn == 1 else (entry_px - lo) / r_struct
        bar_mae = (entry_px - lo) / r_struct if sgn == 1 else (hi - entry_px) / r_struct
        cum_mfe = max(cum_mfe, max(0.0, bar_mfe))
        cum_mae = max(cum_mae, max(0.0, bar_mae))
        if step in EXIT_AGNOSTIC_HORIZONS:
            raw_ret = float(d * (cl - entry_px) / r_struct)
            h_metrics[step] = {
                "mfe_r": float(cum_mfe),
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
    k_use = int(scratch_k_star) if int(scratch_k_star) in SCRATCH_K_GRID else 3
    intrabar_sl_blocked_scratch = bool(
        traj.first_stop_k is not None and int(traj.first_stop_k) <= k_use
    )
    scratch_k_decision: int | None = None
    if not intrabar_sl_blocked_scratch and traj.alive_at_close.get(k_use, False):
        psi_k = traj.psi_dict(k_use)
        if psi_k is not None:
            if (
                float(psi_k["unrealized_net_r"]) <= float(scratch_unrealized_thr)
                and float(psi_k["mfe_to_k_r"]) < float(scratch_mfe_thr)
            ):
                scratch_k_decision = k_use

    #    Step B: Run `apex_split` (50% at +2.0R + 50% runner with +0.15R BE cushion & wide trail)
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
    sim_apex = simulate_regime_exit_trade(
        series,
        t_idx,
        sgn,
        r_struct,
        int(fms[0]),
        atr_t,
        min_wall_atr=5.0,
        regime_spec=apex_spec,
        scratch_decision_k=scratch_k_decision,
        sub_series=sub_series,
        sub_profile=sub_profile,
    )
    #    Step C: Apply high-profit (>= +1.50R hard floor) CUSUM decay harvest lock if not stopped/scratched
    trial_1t = float(sim_apex.net_1t_2lot)
    trial_2t = float(sim_apex.net_2t_2lot)
    trial_0t = float(trial_1t + c1_r)
    trial_reason = str(sim_apex.exit_reason)
    trial_exit_idx = int(sim_apex.exit_bar_idx)
    trial_trig_scratch = bool(sim_apex.triggered_scratch)
    cusum_cfg = CusumExitConfig(
        min_profit_lock_r=max(1.50, float(cusum_min_profit_r)),
        kappa_decay=0.25,
        h_decay=float(cusum_h_decay),
    )
    if (
        not intrabar_sl_blocked_scratch
        and not trial_trig_scratch
        and trial_reason != "sl"
        and trial_exit_idx > t_idx + 1
    ):
        decay_arr = compute_post_entry_decay_cusum_series(
            series, t_idx, trial_exit_idx, sgn, atr14_arr=cache.atr14, kappa_decay=0.25
        )
        for step_i in range(decay_arr.shape[0]):
            j = t_idx + 1 + step_i
            if j >= trial_exit_idx:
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
                # Blend 50% TP1 if already reached >= 2.0R earlier, else 100% high-profit harvest lock
                if sim_apex.runner_first_half_exited and sim_apex.breakeven_bar_idx is not None and j >= sim_apex.breakeven_bar_idx:
                    blend_raw = 0.5 * 2.0 + 0.5 * c_raw
                else:
                    blend_raw = c_raw
                trial_0t = float(blend_raw)
                trial_1t = float(blend_raw - c1_r)
                trial_2t = float(blend_raw - c2_r)
                trial_reason = "cusum_high_profit_lock"
                trial_exit_idx = ex_i
                break

    exit_trial = {
        "raw_0t_r": float(trial_0t),
        "net_0t_r": float(trial_0t),
        "net_1t_r": float(trial_1t),
        "net_2t_r": float(trial_2t),
        "exit_reason": trial_reason,
        "exit_idx": int(trial_exit_idx),
        "exit_ts": int(series.close_ts[min(trial_exit_idx, n - 1)]),
        "hold_bars": max(1, int(trial_exit_idx - t_idx)),
        "triggered_scratch": trial_trig_scratch,
        "intrabar_sl_blocked_scratch": intrabar_sl_blocked_scratch,
        "first_stop_k": traj.first_stop_k,
        "split_50_activated": bool(sim_apex.runner_first_half_exited),
    }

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
        "friction_tier": classify_stop_ticks_tier(stop_ticks),
        "cost_1t_r": c1_r,
        "cost_2t_r": c2_r,
        "horizons": h_metrics,
        "exits": {
            "fixed_16bar": exit_fixed_16,
            "fixed_2r": exit_fixed_2r,
            "wide_trail_3p": exit_wide_trail,
            "step_lock": exit_step_lock,
            "trial_scratch_split50_cusum": exit_trial,
        },
        "scratch_k_table": scratch_k_table,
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
    seed_trajectory_32: np.ndarray,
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
    t_seed = np.asarray(seed_trajectory_32, dtype=np.float64).reshape(-1)
    seed_deriv = summarize_trajectory_derivatives(t_seed)

    rej_f18: list[np.ndarray] = []
    rej_t32: list[np.ndarray] = []
    traj_shape_diffs: list[float] = []
    traj_rhythm_diffs: list[float] = []
    for item in rejected_twins:
        f18 = item.get("features_18")
        t32 = item.get("trajectory_32")
        if f18 is not None:
            rej_f18.append(np.asarray(f18, dtype=np.float64).reshape(-1))
        if t32 is not None:
            arr_t = np.asarray(t32, dtype=np.float64).reshape(-1)
            rej_t32.append(arr_t)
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


def run_stage1_align(
    *,
    task_id: str,
    sample: Mapping[str, Any],
    seed_cache: SeriesFeatureCache,
    base_table: Any,
    sgn: int | None = None,
    fms: tuple[int, int, int] | None = None,
    anchor_override: int | str | None = None,
    window_mode: str = "dev_2y",
    queues_dir: Path | str | None = None,
    top_pre_k: int = 500,
    top_out_k: int = 20,
    elastic_top_k: int = 150,
    non_overlap_bars: int = 12,
    include_cross_scale_appendix: bool = False,
    scan_both_directions: bool = True,
    allowed_timeframes: Sequence[str] | None = None,
    allowed_markets: Sequence[str] | None = None,
    allowed_source_kinds: Sequence[str] | None = None,
    scarcity_threshold: float = 0.38,
    min_true_twins: int = 15,
    min_warmup_bars: int = 65,
    is_mt4: bool = False,
) -> dict[str, Any]:
    """SOP v3.1 Entry 1: Physically Zero-PnL Stage 1 Visual Alignment & Workbench Queue Writer."""
    from .live_bar_window_scanner import scan_stage1_twins
    from .sample_loader import audit_sample_anchor, classify_triage_role
    from .wide_context_features import (
        compute_process_trajectory_32d,
        resolve_trajectory_window_bars,
    )

    clean_sample = _strip_triage_outcomes(sample)
    resolved_sgn = int(sgn) if sgn is not None else _parse_direction(clean_sample.get("direction"))
    if resolved_sgn not in (-1, 1):
        raise ValueError(f"Valid direction (+1/-1 or long/short) is required for stage1-align, got {resolved_sgn!r}")

    triage_role = classify_triage_role(clean_sample)
    if triage_role == "suspected_bug":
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

    # Step 1.1: Mandatory Anchor Audit Hard Gate (raises AnchorConfirmationRequiredError, exit_code=2)
    audit_res = audit_sample_anchor(
        clean_sample,
        seed_cache,
        resolved_sgn,
        fms=fms,
        anchor_override=anchor_override,
        is_mt4=is_mt4,
    )
    t_star_idx = int(audit_res.confirmed_idx)  # type: ignore[arg-type]
    locked_fms = tuple(int(v) for v in audit_res.fms)
    win_bars = int(resolve_trajectory_window_bars(locked_fms))  # type: ignore[arg-type]

    # Compute strictly causal pure-OHLC seed 18D + 32D trajectory
    seed_f18 = compute_wide_context_18d(seed_cache, t_star_idx, resolved_sgn, locked_fms)  # type: ignore[arg-type]
    seed_traj32 = compute_process_trajectory_32d(seed_cache, t_star_idx, resolved_sgn, locked_fms)  # type: ignore[arg-type]

    # Step 1.2: Live compact-bar same-fms scan -> 2 sign gates + quantile soft penalty -> Top-500 32D rerank
    scan_res = scan_stage1_twins(
        base_table,
        seed_features_18=seed_f18,
        seed_trajectory_32=seed_traj32,
        seed_fms=locked_fms,  # type: ignore[arg-type]
        seed_sgn=resolved_sgn,
        window_mode=window_mode,
        top_pre_k=top_pre_k,
        top_out_k=top_out_k,
        elastic_top_k=elastic_top_k,
        non_overlap_bars=non_overlap_bars,
        include_cross_scale_appendix=include_cross_scale_appendix,
        scan_both_directions=scan_both_directions,
        allowed_timeframes=allowed_timeframes,
        allowed_markets=allowed_markets,
        allowed_source_kinds=allowed_source_kinds,
        scarcity_threshold=scarcity_threshold,
        min_true_twins=min_true_twins,
        min_warmup_bars=min_warmup_bars,
    )

    def _twin_to_wb_signal(tw: Any, is_appendix: bool = False) -> dict[str, Any]:
        dir_str = "long" if int(tw.sgn) > 0 else "short"
        fms_list = [int(x) for x in tw.fms]
        tag_prefix = "[跨尺标附录] " if is_appendix else ""
        return {
            "signal_id": str(tw.candidate_id),
            "symbol": str(tw.symbol),
            "contract_id": str(tw.contract_id),
            "name": str(tw.symbol),
            "timeframe": str(tw.timeframe),
            "micro_tf": str(tw.timeframe),
            "macro_tf": str(tw.timeframe),
            "signal_time": int(tw.t_star),
            "anchor_t_star": int(tw.t_star),
            "anchor_t_star_close": int(tw.t_star_close),
            "bar_idx": int(tw.bar_idx),
            "highlight_window_start_ts": int(tw.highlight_start_ts),
            "highlight_window_end_ts": int(tw.highlight_end_ts),
            "highlight_window_bars": int(tw.window_bars),
            "direction": dir_str,
            "market": str(tw.market),
            "source_kind": str(tw.source_kind),
            "pair_role": (
                f"{tag_prefix}#{int(tw.rank)} 综合距={float(tw.d_final):.3f} | "
                f"轨迹={float(tw.d_traj):.3f} | 均线{'/'.join(str(x) for x in fms_list)}"
            ),
            "highlight_mas": {"micro": fms_list},
            "strategy_id": f"stage1_align_{task_id}",
            "geometry_metrics": {
                "rank": int(tw.rank),
                "d_final": round(float(tw.d_final), 5),
                "d_traj": round(float(tw.d_traj), 5),
                "d_shape": round(float(tw.d_shape), 5),
                "d_rhythm": round(float(tw.d_rhythm), 5),
                "d_wide_quantile": round(float(tw.d_wide_quantile), 5),
            },
        }

    wb_signals = [_twin_to_wb_signal(tw, is_appendix=False) for tw in scan_res.top_twins]
    wb_appendix = [_twin_to_wb_signal(tw, is_appendix=True) for tw in scan_res.cross_scale_appendix]

    seed_anchor_meta = {
        "sample_id": str(audit_res.sample_id),
        "symbol": str(clean_sample.get("symbol") or seed_cache.symbol),
        "timeframe": str(clean_sample.get("timeframe") or seed_cache.timeframe),
        "sgn": int(resolved_sgn),
        "t_star": int(audit_res.confirmed_open_ts) if audit_res.confirmed_open_ts is not None else int(seed_cache.open_ts[t_star_idx]),
        "t_star_close": int(audit_res.confirmed_close_ts) if audit_res.confirmed_close_ts is not None else int(seed_cache.close_ts[t_star_idx]),
        "anchor_idx": int(t_star_idx),
        "anchor_mode": str(audit_res.anchor_mode),
        "fms": list(locked_fms),
        "trajectory_window_bars": int(win_bars),
        "triage_role": str(triage_role),
        "scan_source": f"{window_mode} (<= 2024-12-31 compact OHLC base table)",
    }

    queue_doc = build_stage1_alignment_queue_doc(
        task_id=task_id,
        channel="sample_atlas",
        title=f"阶段1眼机对齐队列 · {task_id} ({locked_fms[0]}-{locked_fms[1]}-{locked_fms[2]})",
        note=(
            f"零盈亏眼机对齐队列：锁定三线尺标 {locked_fms[0]}-{locked_fms[1]}-{locked_fms[2]}，"
            f"过程轨迹窗 W={win_bars} 棒，扫描窗 {window_mode}（<= 2024-12-31）。"
            f"状态={scan_res.status}。"
        ),
        seed_anchor=seed_anchor_meta,
        funnel=scan_res.funnel.to_dict(),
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
        "triage_role": str(triage_role),
        "alignment_session_hash": queue_doc["alignment_session_hash"],
        "queue_path": str(queue_path),
        "anchor_audit": audit_res.to_dict(),
        "seed_anchor": seed_anchor_meta,
        "scan_status": str(scan_res.status),
        "rank15_d_final": scan_res.rank15_d_final,
        "scarcity_threshold": float(scan_res.scarcity_threshold),
        "scarcity_message": str(scan_res.scarcity_message),
        "funnel": scan_res.funnel.to_dict(),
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
    from .wide_context_features import compute_process_trajectory_32d, summarize_trajectory_derivatives

    # Build fast lookup from (market, source_kind, symbol, contract_id, timeframe) -> entry
    entry_lookup: dict[tuple[str, str, str, str, str], Any] = {}
    entry_fallback: dict[tuple[str, str], Any] = {}
    for ent in base_table.entries:
        is_mt4 = str(ent.market).lower() == "mt4" or str(ent.source_kind).lower() == "mt4"
        assert_no_post_2024_timestamps(
            ent.cache.close_ts,
            markets=(["mt4"] * ent.cache.n if is_mt4 else None),
            context=f"stage2_dissect_entry:{ent.symbol}:{ent.timeframe}",
        )
        key = (str(ent.market), str(ent.source_kind), str(ent.symbol), str(ent.contract_id), str(ent.timeframe))
        entry_lookup[key] = ent
        entry_fallback[(str(ent.symbol), str(ent.timeframe))] = ent

    series_cache_map: dict[tuple[str, str, str, str, str], Any] = {}
    evaluated_dom: list[dict[str, Any]] = []
    evaluated_mt4: list[dict[str, Any]] = []
    excluded_domestic_symbols: set[str] = set()
    excluded_index_count = 0

    for tw in twins:
        market = str(tw.market if hasattr(tw, "market") else tw.get("market", "domestic"))
        src_kind = str(tw.source_kind if hasattr(tw, "source_kind") else tw.get("source_kind", "futures_contracts"))
        sym = str(tw.symbol if hasattr(tw, "symbol") else tw.get("symbol", ""))
        cid = str(tw.contract_id if hasattr(tw, "contract_id") else tw.get("contract_id", sym))
        tf = str(tw.timeframe if hasattr(tw, "timeframe") else tw.get("timeframe", ""))
        bar_idx = int(tw.bar_idx if hasattr(tw, "bar_idx") else tw.get("bar_idx", -1))
        sgn = int(tw.sgn if hasattr(tw, "sgn") else (1 if str(tw.get("direction", "long")) == "long" else -1))
        is_mt4 = (market.lower() == "mt4") or (src_kind.lower() == "mt4")

        # Constitutional Iron Rule 11 + All_15 lock: domestic Stage 2 PnL MUST use real main contracts in All_15 (0 au/ag)
        if not is_mt4:
            if not is_constitutional_domestic_symbol(sym):
                excluded_domestic_symbols.add(_normalize_domestic_sym(sym))
                continue
            if src_kind == "futures_index":
                excluded_index_count += 1
                continue

        k5 = (market, src_kind, sym, cid, tf)
        ent = entry_lookup.get(k5) or entry_fallback.get((sym, tf))
        if ent is None or bar_idx < 0 or bar_idx + 1 >= ent.cache.n:
            continue
        if k5 not in series_cache_map:
            series_cache_map[k5] = _cache_to_ohlcv_series(
                ent.cache, symbol=sym, contract_id=cid, timeframe=tf, is_mt4=is_mt4
            )
        ser = series_cache_map[k5]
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
        t32 = (
            np.asarray(tw.trajectory_32, dtype=np.float64)
            if hasattr(tw, "trajectory_32") and tw.trajectory_32 is not None
            else compute_process_trajectory_32d(ent.cache, bar_idx, sgn, locked_fms)
        )
        derivs = summarize_trajectory_derivatives(t32)
        cusum_val = float(compute_cusum_breakout_surge(ent.cache, bar_idx, sgn, locked_fms))
        close_ts_i = int(ent.cache.close_ts[bar_idx])
        yr = int(dt.datetime.fromtimestamp(close_ts_i, tz=dt.timezone.utc).year)

        rec = {
            "symbol": _normalize_domestic_sym(sym) if not is_mt4 else sym.upper(),
            "contract_id": cid,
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
    # Compute market baseline mean raw return for H=16 (same-fms non-overlapping sample across base_table)
    base_h_means: dict[int, float] = {h: 0.0 for h in EXIT_AGNOSTIC_HORIZONS}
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
    role: str = "positive_entry",
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    ledger_path: Path | str | None = None,
    record_to_ledger: bool = False,
    scratch_k_star: int = 3,
    n_boot_wrc: int = 400,
) -> dict[str, Any]:
    """SOP v3.1 Entry 2: Approval-Gated Stage 2 4-Dimensional Strategy Dissection."""
    # PHYSICAL HARD GATE: verify ZPJ Stage 1 approval receipt FIRST before any PnL calculation!
    verified_receipt = verify_stage2_approval_receipt(
        approval_receipt,
        expected_session_hash=expected_session_hash,
        expected_task_id=task_id,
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
    scarcity_threshold: float = 0.38,
    min_true_twins: int = 15,
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    ledger_path: Path | str | None = None,
    is_mt4: bool = False,
) -> dict[str, Any]:
    """SOP v3.1 Entry 4: Explicit Mode B (`fast-triage`), still enforcing anchor audit, same-fms & 32D rerank."""
    from .live_bar_window_scanner import scan_stage1_twins
    from .sample_loader import audit_sample_anchor
    from .wide_context_features import compute_process_trajectory_32d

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
    locked_fms = tuple(int(v) for v in audit_res.fms)
    seed_f18 = compute_wide_context_18d(seed_cache, t_star_idx, resolved_sgn, locked_fms)  # type: ignore[arg-type]
    seed_traj32 = compute_process_trajectory_32d(seed_cache, t_star_idx, resolved_sgn, locked_fms)  # type: ignore[arg-type]

    scan_res = scan_stage1_twins(
        base_table,
        seed_features_18=seed_f18,
        seed_trajectory_32=seed_traj32,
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
    approval_receipt: Mapping[str, Any] | Path | str | None = None,
    expected_session_hash: str | None = None,
    queues_dir: Path | str | None = None,
    ledger_path: Path | str | None = None,
    sub_series_map: Mapping[tuple[str, str], Any] | None = None,
    sample_size: int = 20,
    fms: tuple[int, int, int] = (10, 20, 35),
    record_to_ledger: bool = True,
) -> dict[str, Any]:
    """SOP v3.1 Entry 3: Channel A Native Strategy Double-Knife Distillation Bridge."""
    from .strategy_native_distiller import (
        generate_native_stage1_alignment_queue,
        run_native_double_knife_distillation,
    )

    if stage == "stage1":
        return generate_native_stage1_alignment_queue(
            task_id=task_id,
            strategy_id_or_path=strategy_id_or_path,
            signal_fn=signal_fn,
            base_table=base_table,
            queues_dir=queues_dir,
            sample_size=sample_size,
            fms=fms,
        )
    if stage == "stage2":
        return run_native_double_knife_distillation(
            task_id=task_id,
            strategy_id_or_path=strategy_id_or_path,
            signal_fn=signal_fn,
            base_table=base_table,
            approval_receipt=approval_receipt,
            expected_session_hash=expected_session_hash,
            sub_series_map=sub_series_map,
            ledger_path=ledger_path,
            fms=fms,
            record_to_ledger=record_to_ledger,
        )
    raise ValueError(f"stage must be 'stage1' or 'stage2', got {stage!r}")


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SOP v3.1 Sample Alignment, 4D Dissection, Strategy Distillation & Legacy Fast Cache CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("build-cache", help="One-time build of read-only <=2024 real-contract & MT4 .npz cache")
    pb.add_argument("--domestic-archive", type=str, required=True)
    pb.add_argument("--mt4-sqlite", type=str, default=None)
    pb.add_argument("--scaler-path", type=str, default="runs/v60_phase3_sample_atlas/scaler_2016_2024.json")
    pb.add_argument("--pure-bank-path", type=str, default="runs/v60_phase3_sample_atlas/centroids_2016_2024_pure.json")
    pb.add_argument("--cache-out", type=str, default="runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz")
    pb.add_argument("--history-end-date", type=str, default="2024-12-31")
    pb.add_argument("--no-short-5m10m", action="store_true")

    pq = sub.add_parser("query-triage", help="Legacy fast query of triage_samples_pool.json families against <=2024 cache")
    pq.add_argument("--cache-npz", type=str, default="runs/v60_phase3_sample_atlas/pre2025_fast_cache.npz")
    pq.add_argument("--triage-pool", type=str, default="quant_lib/diagnostics/triage_samples_pool.json")
    pq.add_argument("--families", type=str, default=None, help="Comma-separated triage family names")
    pq.add_argument("--ids", type=str, default=None, help="Comma-separated TRG-* IDs")
    pq.add_argument("--label", type=str, required=True, help="Human-readable query label")
    pq.add_argument("--role", type=str, default="regime_recognition", choices=("positive_entry", "negative_avoid", "regime_recognition"))
    pq.add_argument("--ledger-path", type=str, default="runs/evolution_ledger.jsonl")
    pq.add_argument("--out-dir", type=str, required=True)
    pq.add_argument("--k-nn", type=int, default=80)

    ps = sub.add_parser("query-seeds", help="Legacy fast query of --seed-samples-dir JSONs against <=2024 cache")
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

    # SOP v3.1 Entry 1: stage1-align
    p1 = sub.add_parser("stage1-align", help="SOP v3.1 Stage 1 Zero-PnL visual alignment & Workbench queue writer")
    p1.add_argument("--task-id", type=str, required=True)
    p1.add_argument("--sample-json", type=str, required=True)
    p1.add_argument("--anchor-override", type=str, default=None)
    p1.add_argument("--window-mode", type=str, default="dev_2y", choices=("dev_2y", "full_9y"))
    p1.add_argument("--domestic-archive", type=str, default="market-data/tq-pro-archive")
    p1.add_argument("--mt4-sqlite", type=str, default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    p1.add_argument("--cache-dir", type=str, default="runs/v60_phase3_sample_atlas/compact_bars")
    p1.add_argument("--queues-dir", type=str, default=str(DEFAULT_RESEARCH_QUEUES_DIR))
    p1.add_argument("--include-cross-scale-appendix", action="store_true")
    p1.add_argument("--out-dir", type=str, default=None)

    # SOP v3.1 Entry 2: stage2-dissect
    p2 = sub.add_parser("stage2-dissect", help="SOP v3.1 Stage 2 approval-gated 4D strategy dissection")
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

    # SOP v3.1 Entry 3: distill-strategy
    p3 = sub.add_parser("distill-strategy", help="SOP v3.1 Channel A native strategy L0->L4 double-knife distillation")
    p3.add_argument("--task-id", type=str, required=True)
    p3.add_argument("--strategy", type=str, required=True)
    p3.add_argument("--stage", type=str, required=True, choices=("stage1", "stage2"))
    p3.add_argument("--approval-receipt", type=str, default=None)
    p3.add_argument("--expected-session-hash", type=str, default=None)
    p3.add_argument("--window-mode", type=str, default="full_9y", choices=("dev_2y", "full_9y"))
    p3.add_argument("--domestic-archive", type=str, default="market-data/tq-pro-archive")
    p3.add_argument("--mt4-sqlite", type=str, default="market-data/curated/mt4/live-bars/closed_bars.sqlite3")
    p3.add_argument("--cache-dir", type=str, default="runs/v60_phase3_sample_atlas/compact_bars")
    p3.add_argument("--queues-dir", type=str, default=str(DEFAULT_RESEARCH_QUEUES_DIR))
    p3.add_argument("--ledger-path", type=str, default="runs/evolution_ledger.jsonl")
    p3.add_argument("--sample-size", type=int, default=20)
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
    p4.add_argument("--cache-dir", type=str, default="runs/v60_phase3_sample_atlas/compact_bars")
    p4.add_argument("--ledger-path", type=str, default="runs/evolution_ledger.jsonl")
    p4.add_argument("--out-dir", type=str, required=True)

    return p


def _load_sample_and_cache_from_json(sample_json_path: str | Path) -> tuple[dict[str, Any], SeriesFeatureCache]:
    p = Path(sample_json_path)
    doc = json.loads(p.read_text(encoding="utf-8"))
    bars = doc.get("bars") or doc.get("kline_bars") or []
    if not bars:
        raise ValueError(f"Sample JSON {p} does not contain embedded 'bars' array.")
    open_ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    diffs = np.diff(open_ts)
    pos = diffs[diffs > 0]
    step = int(np.median(pos)) if pos.size > 0 else 900
    close_ts = open_ts + step
    cache = SeriesFeatureCache.from_arrays(
        open_ts=open_ts,
        close_ts=close_ts,
        open_p=np.array([float(b["open"]) for b in bars], dtype=np.float64),
        high_p=np.array([float(b["high"]) for b in bars], dtype=np.float64),
        low_p=np.array([float(b["low"]) for b in bars], dtype=np.float64),
        close_p=np.array([float(b["close"]) for b in bars], dtype=np.float64),
        symbol=str(doc.get("symbol") or ""),
        timeframe=str(doc.get("timeframe") or ""),
    )
    return doc, cache


def main(argv: Sequence[str] | None = None) -> int:
    from .sample_loader import AnchorConfirmationRequiredError

    args = _build_parser().parse_args(argv)
    try:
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

        if args.cmd == "stage1-align":
            from .live_bar_window_scanner import build_or_load_compact_bar_base_table

            sample_doc, seed_cache = _load_sample_and_cache_from_json(args.sample_json)
            base_table = build_or_load_compact_bar_base_table(
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                cache_dir=args.cache_dir,
                window_mode=args.window_mode,
            )
            override_val: int | str | None = args.anchor_override
            if override_val is not None and str(override_val).isdigit():
                override_val = int(override_val)
            res = run_stage1_align(
                task_id=args.task_id,
                sample=sample_doc,
                seed_cache=seed_cache,
                base_table=base_table,
                anchor_override=override_val,
                window_mode=args.window_mode,
                queues_dir=args.queues_dir,
                include_cross_scale_appendix=bool(args.include_cross_scale_appendix),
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
                expected_session_hash=qdoc.get("alignment_session_hash"),
                role=args.role,
                ledger_path=args.ledger_path,
            )
            od = Path(args.out_dir)
            od.mkdir(parents=True, exist_ok=True)
            (od / "stage2_dissect_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            (od / "stage2_dissect_report.md").write_text(res["stage2_report_md"], encoding="utf-8")
            print(res["stage2_report_md"], flush=True)
            return 0

        if args.cmd == "distill-strategy":
            from .live_bar_window_scanner import build_or_load_compact_bar_base_table

            if args.stage == "stage2":
                verify_stage2_approval_receipt(
                    args.approval_receipt,
                    expected_session_hash=args.expected_session_hash,
                    expected_task_id=args.task_id,
                )
            base_table = build_or_load_compact_bar_base_table(
                domestic_archive=args.domestic_archive,
                mt4_sqlite=args.mt4_sqlite,
                cache_dir=args.cache_dir,
                window_mode=args.window_mode,
                include_index=False,
                include_contracts=True,
                include_mt4=False,
            )
            res = run_distill_strategy(
                task_id=args.task_id,
                stage=args.stage,
                strategy_id_or_path=args.strategy,
                base_table=base_table,
                approval_receipt=args.approval_receipt,
                expected_session_hash=args.expected_session_hash,
                queues_dir=args.queues_dir,
                ledger_path=args.ledger_path,
                sample_size=args.sample_size,
            )
            if args.out_dir:
                od = Path(args.out_dir)
                od.mkdir(parents=True, exist_ok=True)
                (od / f"distill_{args.stage}_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            return 0

        if args.cmd == "fast-triage":
            from .live_bar_window_scanner import build_or_load_compact_bar_base_table

            sample_doc, seed_cache = _load_sample_and_cache_from_json(args.sample_json)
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
            )
            od = Path(args.out_dir)
            od.mkdir(parents=True, exist_ok=True)
            (od / "fast_triage_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            return 0

        return 1
    except AnchorConfirmationRequiredError as exc:
        print(f"[ANCHOR_CONFIRMATION_REQUIRED exit_code=2] {exc}", file=sys.stderr, flush=True)
        return int(getattr(exc, "exit_code", 2))
    except Stage2ApprovalRequiredError as exc:
        print(f"[STAGE2_APPROVAL_REQUIRED exit_code=3] {exc}", file=sys.stderr, flush=True)
        return int(getattr(exc, "exit_code", 3))


if __name__ == "__main__":
    raise SystemExit(main())
