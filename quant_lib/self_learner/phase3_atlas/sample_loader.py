"""Dual-Source Sample Loader (`manual_sample` + `seed_sample` + `shadow_signal`),
Fake-UTC Wall-Clock & MA Verification, 3-Line Scale Deduction, 3-Tier Causal Anchor
Alignment, and Physical Outcome Stripping / Unilateral-Subset Bias Guard (`v6.0.2`).
"""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import json
import re
import sqlite3
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from e08_backtest.core_v1.timeline import TF_SECONDS
from ..archive_audit import _load_contract_bar_arrays, resolve_contract_dir
from ..data_guard import (
    DESIGN_2025_START_TS,
    MT4_2025_START_UTC,
    MT4_TF_ALIAS,
    SESSION_BAR_TFS,
    SHANGHAI_UTC_OFFSET_SEC,
    archive_symbol_dir_name,
    clamp_session_close_ts,
    get_or_build_cost_spec,
    load_cost_specs,
    normalize_code,
    resolve_tq_archive_parquet_path,
)
from .wide_context_features import (
    STANDARD_FMS_LADDERS,
    SeriesFeatureCache,
    SubSeriesCache,
    UpperSeriesCache,
    compute_wide_and_probes_22d,
)

FORBIDDEN_OUTCOME_FIELDS: frozenset[str] = frozenset(
    {
        "outcome",
        "result",
        "r",
        "pnl",
        "pnl_r",
        "realized_pnl",
        "realized_r",
        "r_multiple",
        "ret_r",
        "net_r",
        "net_0_r",
        "net_0t_r",
        "net_1t_r",
        "net_2t_r",
        "mtm_r",
        "mfe",
        "mae",
        "mfe_r",
        "mae_r",
        "mfe_48h_r",
        "mae_48h_r",
        "win_rate",
        "is_win",
        "win",
        "winsorized_r",
        "exit_time",
        "exit_price",
        "exit_reason",
        "reason",
        "exit_idx",
        "exit_close_ts",
        "exit_source_time",
        "best_fav_r",
        "bars_held",
        "still_open",
        "post_rev_atr",
        "post_cont_atr",
        "exit_ma",
        "exit_candles",
        "exit_review",
        "post_entry_evolution",
    }
)

_EXT_TF_SECONDS: dict[str, int] = {
    **TF_SECONDS,
    "s30m": 1800,
    "s60m": 3600,
    "s120m": 7200,
    "s240m": 14400,
    "2d": 2 * 86400,
    "4d": 4 * 86400,
    "5d": 5 * 86400,
    "8d": 8 * 86400,
    "1w": 7 * 86400,
    "W1": 7 * 86400,
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
}

_UPPER_TF_MAP: dict[str, str] = {
    "1m": "5m",
    "3m": "15m",
    "5m": "30m",
    "10m": "30m",
    "15m": "60m",
    "30m": "120m",
    "s30m": "120m",
    "60m": "240m",
    "s60m": "240m",
    "120m": "1d",
    "s120m": "1d",
    "240m": "1d",
    "s240m": "1d",
}

_SUB_TF_MAP: dict[str, str] = {
    "3m": "1m",
    "5m": "1m",
    "10m": "1m",
    "15m": "1m",
    "30m": "5m",
    "s30m": "5m",
    "60m": "5m",
    "s60m": "5m",
    "120m": "5m",
    "s120m": "5m",
    "240m": "5m",
    "s240m": "5m",
}

# Retired or non-entry incubator files excluded by default so spoon (-329.4R retired) and index aggregation do not pollute entry geometry
RETIRED_INCUBATOR_IDS: frozenset[str] = frozenset(
    {
        "cand_ma_spoon_v1_1",
        "cand_goodk_consec_v2",
        "cand_goodk_fractal_v1",
        "cand_goodk_single_k1_v1",
        "cand_goodk_trend_v1",
    }
)

_NOTE_TRIAD_RE = re.compile(r"\((\d{1,3})[/\-](\d{1,3})(?:[/\-](\d{1,3}))?\)")

# Native MA 3-line gear registry across all 26 formal shadow tracks & 15 active incubator entry tracks
NATIVE_STRATEGY_FMS_PREFIXES: tuple[tuple[str, tuple[int, int, int]], ...] = (
    # Fast (5, 10, 20) micro-valley / 5-10 curvature / youth vigor / Run48 micro-trigger family
    ("ZC510", (5, 10, 20)),
    ("ZP-5m10m", (5, 10, 20)),
    ("NR-P1", (5, 10, 20)),
    ("Run48", (5, 10, 20)),
    ("cand_scurve_v2_t1_5_10_20", (5, 10, 20)),
    ("cand_scurve_v2_t2_5_10_20", (5, 10, 20)),
    ("cand_scurve_evo2", (5, 10, 20)),
    # Mid (10, 20, 35) single-chart gear / S-Trend B1 / U3 spine / WTA / Cascade / HighWR Evo3
    ("NR-P3", (10, 20, 35)),
    ("M-Fan_Onset", (10, 20, 35)),
    ("M-Chan_Turn", (10, 20, 35)),
    ("S-B1", (10, 20, 35)),
    ("F-SB1", (10, 20, 35)),
    ("U3-Wave", (10, 20, 35)),
    ("WTA-", (10, 20, 35)),
    ("P-G10m", (10, 20, 35)),
    ("P-G120", (10, 20, 35)),
    ("P-DRL", (10, 20, 35)),
    ("cand_cascade", (10, 20, 35)),
    ("cand_highwr_evo3", (10, 20, 35)),
    ("cand_highwr_routed", (10, 20, 35)),
    ("cand_scurve_v2_t1_10_20_35", (10, 20, 35)),
    ("cand_scurve_v2_t2_10_20_35", (10, 20, 35)),
    # Orbit / Slow (20, 35, 50) & Deep-Fan (35, 50, 60)
    ("cand_orbit2035", (20, 35, 50)),
    ("S-E2_2L3L", (20, 35, 50)),
    ("P-H05", (35, 50, 60)),
)


def infer_native_strategy_fms(
    clean_row: Mapping[str, Any],
    strategy_tag: str,
) -> tuple[tuple[int, int, int], str]:
    """Route a shadow or incubator signal to its true native `(f, m, s)` MA gear (`v6.0.3` Fix #1).

    Returns `((f, m, s), routing_source)`:
    1. `explicit_fms`: explicit `fms=[f, m, s]` field on the record.
    2. `signal_gear_or_note`: per-signal `gear in {1,2,3}` or `(5/10)`, `(10-20)`, `(20-35)`, `(35-50)` in `branch`/`note`.
    3. `strategy_registry`: canonical strategy family prefix table (`NATIVE_STRATEGY_FMS_PREFIXES`).
    4. `default_fallback`: `(10, 20, 35)` only for unknown third-party test records.
    """
    fms_raw = clean_row.get("fms")
    if isinstance(fms_raw, (list, tuple)) and len(fms_raw) == 3:
        try:
            return (int(fms_raw[0]), int(fms_raw[1]), int(fms_raw[2])), "explicit_fms"
        except (TypeError, ValueError):
            pass

    gear_val = clean_row.get("gear")
    if gear_val is not None and str(gear_val).strip() not in ("", "None", "null"):
        try:
            gi = int(gear_val)
            if gi == 1:
                return (5, 10, 20), "signal_gear_or_note"
            if gi == 2:
                return (10, 20, 35), "signal_gear_or_note"
            if gi >= 3:
                return (20, 35, 50), "signal_gear_or_note"
        except (TypeError, ValueError):
            pass

    for txt_key in ("branch", "note", "sub_branch", "label"):
        txt = str(clean_row.get(txt_key) or "")
        if not txt:
            continue
        m = _NOTE_TRIAD_RE.search(txt)
        if m:
            p1 = int(m.group(1))
            p2 = int(m.group(2))
            p3 = int(m.group(3)) if m.group(3) else None
            if p1 in (3, 5) and p2 == 10:
                return (5, 10, 20), "signal_gear_or_note"
            if p1 == 10 and p2 == 20:
                return (10, 20, 35), "signal_gear_or_note"
            if p1 == 20 and p2 == 35:
                return (20, 35, 50), "signal_gear_or_note"
            if p1 == 35 and p2 in (50, 60):
                return (35, 50, 60), "signal_gear_or_note"
            if p3 is not None and 0 < p1 < p2 < p3:
                return (p1, p2, p3), "signal_gear_or_note"

    st_clean = str(strategy_tag or "").strip()
    for prefix, lad in NATIVE_STRATEGY_FMS_PREFIXES:
        if st_clean.startswith(prefix):
            return lad, "strategy_registry"

    return (10, 20, 35), "default_fallback"


def _strip_value_recursive(val: Any) -> Any:
    if isinstance(val, Mapping):
        # Also drop nested outcome dicts disguised under 'model' when they carry trade exit/status keys
        return {
            k: _strip_value_recursive(v)
            for k, v in val.items()
            if str(k).lower() not in FORBIDDEN_OUTCOME_FIELDS
            and not (
                str(k).lower() == "model"
                and isinstance(v, Mapping)
                and bool({"R", "r", "net_2t_r", "exit_time", "exit_price"} & set(v.keys()))
            )
        }
    if isinstance(val, list):
        return [_strip_value_recursive(x) for x in val]
    return val


def strip_forbidden_outcome_fields(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Return a deep copy with ALL post-hoc outcome/PnL/exit fields physically removed recursively."""
    return {
        k: _strip_value_recursive(v)
        for k, v in raw.items()
        if str(k).lower() not in FORBIDDEN_OUTCOME_FIELDS
        and not (
            str(k).lower() == "model"
            and isinstance(v, Mapping)
            and bool({"R", "r", "net_2t_r", "exit_time", "exit_price"} & set(v.keys()))
        )
    }


def _normalize_tf(tf: str) -> tuple[str, bool]:
    """Return `(base_tf, prefer_session_bar)`."""
    s = str(tf or "").strip()
    if s.startswith("s") and s[1:] in ("30m", "60m", "120m", "240m"):
        return s[1:], True
    rev_mt4 = {"M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "60m", "H4": "240m", "D1": "1d", "W1": "1w"}
    if s in rev_mt4:
        return rev_mt4[s], False
    return s, s in SESSION_BAR_TFS


def _parse_direction(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, np.integer)):
        iv = int(val)
        return 1 if iv > 0 else (-1 if iv < 0 else None)
    s = str(val).strip().lower()
    if s in ("long", "buy", "+1", "1", "up", "bull"):
        return 1
    if s in ("short", "sell", "-1", "down", "bear"):
        return -1
    return None


def _parse_epoch_ts(val: Any, *, is_mt4: bool = False) -> int | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float, np.integer, np.floating)):
        fv = float(val)
        if not np.isfinite(fv) or fv <= 0:
            return None
        iv = int(round(fv))
        if abs(iv) >= 10**15:
            iv //= 1_000_000_000
        elif abs(iv) >= 10**12:
            iv //= 1_000_000
        elif abs(iv) >= 10**10:
            iv //= 1_000
        return iv
    s = str(val).strip()
    if not s:
        return None
    try:
        return _parse_epoch_ts(float(s), is_mt4=is_mt4)
    except ValueError:
        pass
    try:
        ts_obj = pd.Timestamp(s)
        if ts_obj.tzinfo is not None:
            # Convert to UTC epoch, then +28800s for domestic fake-UTC wall clock
            utc_sec = int(ts_obj.tz_convert("UTC").timestamp())
            return utc_sec if is_mt4 else (utc_sec + SHANGHAI_UTC_OFFSET_SEC)
        # Naive datetime text treated directly as wall-clock epoch seconds
        return int(ts_obj.tz_localize("UTC").timestamp())
    except Exception:
        return None


def _extract_raw_outcome_diag(r: Mapping[str, Any]) -> dict[str, Any] | None:
    """Extract diagnostic-only outcome summary BEFORE stripping (physically isolated from AtlasRecord!).

    Supports both top-level `shadow_forward_archive.json` fields and nested `incubator/*.json` `result` dicts.
    """
    res_sub = r.get("result") if isinstance(r.get("result"), Mapping) else {}
    mod_sub = r.get("model") if isinstance(r.get("model"), Mapping) else {}

    def _first_float(*keys: str) -> float | None:
        for src in (r, res_sub, mod_sub):
            for k in keys:
                v = src.get(k)
                if v is not None and v != "":
                    try:
                        fv = float(v)
                        if np.isfinite(fv):
                            return fv
                    except (TypeError, ValueError):
                        pass
        return None

    net_2t = _first_float("net_2t_r")
    net_1t = _first_float("net_1t_r")
    raw_r = _first_float("r_multiple", "ret_r", "R", "r", "pnl_r")
    pnl_v = _first_float("pnl")
    stop_t = _first_float("stop_ticks")

    status_raw = str(r.get("status") or res_sub.get("status") or mod_sub.get("status") or "").strip().lower()
    is_closed = status_raw in ("closed", "settled", "done") or (status_raw == "" and (net_2t is not None or raw_r is not None or r.get("outcome") is not None))

    lbl: bool | None = None
    if r.get("outcome") is not None and str(r.get("outcome")).strip() != "":
        oc = str(r.get("outcome")).strip().lower()
        if oc in ("win", "success", "profit", "positive", "tp", "1", "true"):
            lbl = True
        elif oc in ("loss", "fail", "failure", "negative", "sl", "stop", "0", "-1", "false", "breakeven"):
            lbl = False
    primary_r = net_2t if net_2t is not None else (net_1t if net_1t is not None else (raw_r if raw_r is not None else pnl_v))
    if lbl is None and primary_r is not None:
        lbl = bool(primary_r > 0.0)

    if lbl is None and primary_r is None:
        return None
    return {
        "is_positive": lbl,
        "primary_net_r": (None if primary_r is None else round(float(primary_r), 4)),
        "net_2t_r": (None if net_2t is None else round(float(net_2t), 4)),
        "net_1t_r": (None if net_1t is None else round(float(net_1t), 4)),
        "raw_r": (None if raw_r is None else round(float(raw_r), 4)),
        "stop_ticks": (None if stop_t is None else round(float(stop_t), 2)),
        "is_closed": bool(is_closed),
    }


def _detect_unilateral_win_bias(raw_rows: Sequence[Mapping[str, Any]]) -> tuple[bool, dict[str, int]]:
    """Inspect raw shadow/incubator records (including nested `result`) BEFORE stripping outcomes."""
    n_labeled = 0
    n_pos = 0
    n_nonpos = 0
    for r in raw_rows:
        diag = _extract_raw_outcome_diag(r)
        if diag is not None and diag.get("is_positive") is not None:
            n_labeled += 1
            if bool(diag["is_positive"]):
                n_pos += 1
            else:
                n_nonpos += 1
    biased = bool(n_labeled >= 5 and n_pos == n_labeled and n_nonpos == 0)
    return biased, {"n_labeled": n_labeled, "n_positive": n_pos, "n_nonpositive": n_nonpos}


@dataclass
class AtlasRecord:
    """Normalized, outcome-free event record for Track 1 / Track 3 projection."""

    record_id: str
    sample_id: str
    source_type: str               # "manual_sample" | "seed_sample" | "shadow_signal"
    strategy_tag: str
    contract_id: str
    symbol: str
    timeframe: str                 # normalized base tf (e.g. "30m", "15m")
    raw_timeframe: str             # original tf (e.g. "s30m")
    sgn: int                       # +1 or -1
    t_star: int                    # anchor bar open_ts
    t_star_close: int              # anchor bar close_ts
    t_raw: int                     # raw reference bar open_ts
    fms: tuple[int, int, int]
    anchor_mode: str
    anchor_shift_bars: int
    features_18: np.ndarray        # shape (18,)
    probes_4: np.ndarray           # shape (4,)
    probe_flags: dict[str, bool] = field(default_factory=dict)
    manual_groups: tuple[str, ...] = ()
    purpose: str = "entry"
    market: str = "domestic"       # "domestic" | "mt4"
    ma_check_passed: bool = True
    ma_check_max_err: float | None = None
    n_history_bars: int = 0
    data_source_used: str = ""
    is_post_2024: bool = False
    biased_subset_warning: bool = False
    source_path: str = ""

    def to_metadata_dict(self) -> dict[str, Any]:
        """Serialize metadata safely (guaranteed ZERO outcome/PnL/exit fields)."""
        return {
            "record_id": self.record_id,
            "sample_id": self.sample_id,
            "source_type": self.source_type,
            "strategy_tag": self.strategy_tag,
            "contract_id": self.contract_id,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "raw_timeframe": self.raw_timeframe,
            "sgn": int(self.sgn),
            "t_star": int(self.t_star),
            "t_star_close": int(self.t_star_close),
            "t_raw": int(self.t_raw),
            "fms": list(self.fms),
            "anchor_mode": self.anchor_mode,
            "anchor_shift_bars": int(self.anchor_shift_bars),
            "manual_groups": list(self.manual_groups),
            "purpose": self.purpose,
            "market": self.market,
            "ma_check_passed": bool(self.ma_check_passed),
            "ma_check_max_err": (None if self.ma_check_max_err is None else float(self.ma_check_max_err)),
            "n_history_bars": int(self.n_history_bars),
            "data_source_used": self.data_source_used,
            "is_post_2024": bool(self.is_post_2024),
            "biased_subset_warning": bool(self.biased_subset_warning),
            "probe_flags": dict(self.probe_flags),
            "source_path": self.source_path,
        }


@dataclass
class SampleLoadReport:
    records: list[AtlasRecord]
    unaligned_samples: list[dict[str, Any]]
    stats: dict[str, Any]
    # Physically separated read-only diagnostic outcome table (record_id -> outcome summary), NEVER attached to AtlasRecord
    outcome_side_table: dict[str, dict[str, Any]] = field(default_factory=dict)


class _LRUSeriesCache:
    """Bounded LRU cache keeping RAM strictly controlled on 8GB M1."""

    _MISSING = object()

    def __init__(self, max_items: int = 40) -> None:
        self._max = max(4, int(max_items))
        self._data: OrderedDict[Any, Any] = OrderedDict()

    def has(self, key: Any) -> bool:
        return key in self._data

    def get(self, key: Any) -> Any:
        val = self._data.get(key, self._MISSING)
        if val is not self._MISSING:
            self._data.move_to_end(key)
            return val
        return None

    def put(self, key: Any, val: Any) -> None:
        self._data[key] = val
        self._data.move_to_end(key)
        while len(self._data) > self._max:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()


class MarketSeriesResolver:
    """Read-only market data resolver for manual/seed/shadow unsupervised projection."""

    def __init__(
        self,
        *,
        samples_root: Path | None = None,
        domestic_archive: Path | None = None,
        mt4_sqlite: Path | None = None,
        max_cache_items: int = 32,
    ) -> None:
        self.samples_root = Path(samples_root) if samples_root is not None else None
        self.domestic_archive = Path(domestic_archive) if domestic_archive is not None else None
        self.mt4_sqlite = Path(mt4_sqlite) if mt4_sqlite is not None else None
        self.cost_specs = load_cost_specs()
        self._cache = _LRUSeriesCache(max_items=max_cache_items)
        self._raw_cache = _LRUSeriesCache(max_items=20)
        self._aux_cache = _LRUSeriesCache(max_items=24)
        self._dataset_ref_map: dict[str, str] = {}
        self._objects_dir: Path | None = None
        if self.samples_root is not None and self.samples_root.is_dir():
            obj_dir = self.samples_root / "_objects" / "datasets" / "v1" / "sha256"
            if obj_dir.is_dir():
                self._objects_dir = obj_dir
            self._index_dataset_refs(self.samples_root)

    def _index_dataset_refs(self, root: Path) -> None:
        for p in root.glob("**/datasets/*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                sha = d.get("sha256")
                if sha:
                    prefix = p.stem.rsplit("-", 1)[0]
                    self._dataset_ref_map[prefix] = str(sha)
            except Exception:
                continue

    def _resolve_frozen_object_path(self, dataset_id: str | None) -> Path | None:
        if not dataset_id or self._objects_dir is None:
            return None
        norm = str(dataset_id).replace(":", "_")
        sha = self._dataset_ref_map.get(norm)
        if sha is None:
            for pref, s_val in self._dataset_ref_map.items():
                if len(pref) >= 40 and norm.startswith(pref):
                    sha = s_val
                    break
        if not sha:
            return None
        cand = self._objects_dir / f"{sha}.json.gz"
        return cand if cand.is_file() else None

    def _load_frozen_dataset(
        self,
        gz_path: Path,
        symbol: str,
        raw_tf: str,
        is_mt4: bool,
    ) -> SeriesFeatureCache | None:
        key = ("frozen", str(gz_path))
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        try:
            with gzip.open(gz_path, "rt", encoding="utf-8") as f:
                ds = json.load(f)
            bars = ds.get("bars") or []
            if len(bars) < 20:
                return None
            o_ts = np.fromiter((int(b["time"]) for b in bars), dtype=np.int64, count=len(bars))
            o = np.fromiter((float(b["open"]) for b in bars), dtype=np.float64, count=len(bars))
            h = np.fromiter((float(b["high"]) for b in bars), dtype=np.float64, count=len(bars))
            l = np.fromiter((float(b["low"]) for b in bars), dtype=np.float64, count=len(bars))
            c = np.fromiter((float(b["close"]) for b in bars), dtype=np.float64, count=len(bars))
        except Exception:
            return None

        order = np.argsort(o_ts, kind="mergesort")
        o_ts, o, h, l, c = o_ts[order], o[order], h[order], l[order], c[order]
        if o_ts.size > 1:
            keep = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
            o_ts, o, h, l, c = o_ts[keep], o[keep], h[keep], l[keep], c[keep]
        base_tf, _ = _normalize_tf(raw_tf)
        tf_sec = int(_EXT_TF_SECONDS.get(raw_tf, _EXT_TF_SECONDS.get(base_tf, 1800)))
        if is_mt4:
            c_ts = o_ts + tf_sec
        else:
            code = normalize_code(symbol)
            c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)
        spec = get_or_build_cost_spec(normalize_code(symbol), cost_specs=self.cost_specs)
        sc = SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=o,
            high_p=h,
            low_p=l,
            close_p=c,
            symbol=symbol,
            timeframe=base_tf,
            tf_seconds=tf_sec,
            tick=float(spec.tick),
        )
        self._cache.put(key, sc)
        return sc

    def _load_csv_source(self, csv_path: Path, symbol: str, raw_tf: str) -> SeriesFeatureCache | None:
        if not csv_path.is_file():
            return None
        key = ("csv", str(csv_path))
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        try:
            df = pd.read_csv(csv_path)
            if df.empty or not {"open", "high", "low", "close"}.issubset(df.columns):
                return None
            if "timestamp_ns" in df.columns:
                ts_ns = pd.to_numeric(df["timestamp_ns"], errors="coerce").dropna()
                df = df.loc[ts_ns.index]
                o_ts = (ts_ns.to_numpy(dtype=np.int64) // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
            elif "time" in df.columns:
                t_parsed = pd.to_datetime(df["time"], utc=True, errors="coerce")
                valid = t_parsed.notna()
                df = df.loc[valid]
                o_ts = (t_parsed.loc[valid].astype("int64").to_numpy() // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
            else:
                return None
            o = df["open"].to_numpy(dtype=np.float64)
            h = df["high"].to_numpy(dtype=np.float64)
            l = df["low"].to_numpy(dtype=np.float64)
            c = df["close"].to_numpy(dtype=np.float64)
        except Exception:
            return None
        valid = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (c > 0)
        o_ts, o, h, l, c = o_ts[valid], o[valid], h[valid], l[valid], c[valid]
        if o_ts.size < 20:
            return None
        order = np.argsort(o_ts, kind="mergesort")
        o_ts, o, h, l, c = o_ts[order], o[order], h[order], l[order], c[order]
        if o_ts.size > 1:
            keep = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
            o_ts, o, h, l, c = o_ts[keep], o[keep], h[keep], l[keep], c[keep]
        base_tf, _ = _normalize_tf(raw_tf)
        tf_sec = int(_EXT_TF_SECONDS.get(raw_tf, _EXT_TF_SECONDS.get(base_tf, 1800)))
        code = normalize_code(symbol)
        c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)
        spec = get_or_build_cost_spec(code, cost_specs=self.cost_specs)
        sc = SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=o,
            high_p=h,
            low_p=l,
            close_p=c,
            symbol=symbol,
            timeframe=base_tf,
            tf_seconds=tf_sec,
            tick=float(spec.tick),
        )
        self._cache.put(key, sc)
        return sc

    def _load_domestic_raw_arrays(
        self,
        contract_id: str,
        raw_tf: str,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, float, str, str] | None:
        """Load deduplicated sorted raw OHLC arrays without computing 12 SMAs."""
        if self.domestic_archive is None or not self.domestic_archive.is_dir():
            return None
        base_tf, pref_sess = _normalize_tf(raw_tf)
        clean = str(contract_id).replace("tianqin:", "").strip()
        is_index = clean.startswith("KQ.i@") or clean.startswith("KQ.m@") or (
            "." in clean and not any(ch.isdigit() for ch in clean.split(".")[-1])
        )
        code = normalize_code(clean)
        rkey = ("raw_dom", clean if not is_index else code, base_tf, pref_sess)
        if self._raw_cache.has(rkey):
            return self._raw_cache.get(rkey)

        o_ts: np.ndarray | None = None
        c_ts: np.ndarray | None = None
        o = h = l = c = None
        if is_index:
            try:
                pq_path, is_sb = resolve_tq_archive_parquet_path(
                    self.domestic_archive,
                    code,
                    base_tf,
                    source="session_bars" if (pref_sess and base_tf in SESSION_BAR_TFS) else "auto",
                )
            except FileNotFoundError:
                self._raw_cache.put(rkey, None)
                return None
            cols = ["open_ts", "close_ts", "open", "high", "low", "close"] if is_sb else ["datetime", "open", "high", "low", "close"]
            df = pd.read_parquet(pq_path, columns=cols)
            if df.empty:
                self._raw_cache.put(rkey, None)
                return None
            if is_sb:
                o_ts = df["open_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
                c_ts = df["close_ts"].to_numpy(dtype=np.int64) + SHANGHAI_UTC_OFFSET_SEC
            else:
                dv = df["datetime"].to_numpy(dtype=np.int64)
                o_ts = (dv // 1_000_000_000 if abs(int(dv[0])) >= 10**15 else dv) + SHANGHAI_UTC_OFFSET_SEC
            o = df["open"].to_numpy(dtype=np.float64)
            h = df["high"].to_numpy(dtype=np.float64)
            l = df["low"].to_numpy(dtype=np.float64)
            c = df["close"].to_numpy(dtype=np.float64)
        else:
            c_sym_root = self.domestic_archive / "raw_tq" / "futures_contracts" / archive_symbol_dir_name(code)
            if not c_sym_root.is_dir():
                self._raw_cache.put(rkey, None)
                return None
            cdir = resolve_contract_dir(c_sym_root, clean, "2020-01-01", "2026-12-31")
            if cdir is None:
                self._raw_cache.put(rkey, None)
                return None
            try:
                o_ts, c_ts, o, h, l, c, _ = _load_contract_bar_arrays(cdir, base_tf, code)
            except (FileNotFoundError, ValueError):
                self._raw_cache.put(rkey, None)
                return None

        if o_ts is None or o is None or o_ts.size < 20:
            self._raw_cache.put(rkey, None)
            return None
        if not bool(np.all(o_ts[:-1] < o_ts[1:])):
            order = np.argsort(o_ts, kind="mergesort")
            o_ts, o, h, l, c = o_ts[order], o[order], h[order], l[order], c[order]
            if c_ts is not None:
                c_ts = c_ts[order]
        valid = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (c > 0)
        if not bool(np.all(valid)):
            o_ts, o, h, l, c = o_ts[valid], o[valid], h[valid], l[valid], c[valid]
            if c_ts is not None:
                c_ts = c_ts[valid]
        if o_ts.size > 1 and not bool(np.all(o_ts[:-1] < o_ts[1:])):
            keep = np.concatenate([o_ts[:-1] < o_ts[1:], [True]])
            o_ts, o, h, l, c = o_ts[keep], o[keep], h[keep], l[keep], c[keep]
            if c_ts is not None:
                c_ts = c_ts[keep]
        tf_sec = int(_EXT_TF_SECONDS.get(base_tf, 1800))
        if c_ts is None:
            c_ts = clamp_session_close_ts(o_ts, tf_sec, code, is_24x7=False)
        spec = get_or_build_cost_spec(code, cost_specs=self.cost_specs)
        res = (o_ts, c_ts, o, h, l, c, tf_sec, float(spec.tick), clean, base_tf)
        self._raw_cache.put(rkey, res)
        return res

    def _load_domestic_archive(
        self,
        contract_id: str,
        raw_tf: str,
        *,
        t_hint: int | None = None,
    ) -> SeriesFeatureCache | None:
        base_tf, pref_sess = _normalize_tf(raw_tf)
        clean = str(contract_id).replace("tianqin:", "").strip()
        is_index = clean.startswith("KQ.i@") or clean.startswith("KQ.m@") or (
            "." in clean and not any(ch.isdigit() for ch in clean.split(".")[-1])
        )
        code = normalize_code(clean)
        key = ("tq_arch", clean if not is_index else code, base_tf, pref_sess)
        if self._cache.has(key):
            return self._cache.get(key)

        raw = self._load_domestic_raw_arrays(contract_id, raw_tf)
        if raw is None:
            self._cache.put(key, None)
            return None
        o_ts, c_ts, o, h, l, c, tf_sec, tick, label, btf = raw

        # For very high-frequency series (> 120k bars, e.g. 1m/3m/5m), slice a causal window around t_hint
        if o_ts.size > 120_000 and t_hint is not None:
            idx_h = int(np.searchsorted(o_ts, t_hint, side="right")) - 1
            if 0 <= idx_h < o_ts.size:
                a = max(0, idx_h - 4000)
                b = min(o_ts.size, idx_h + 200)
                return SeriesFeatureCache.from_arrays(
                    open_ts=o_ts[a:b],
                    close_ts=c_ts[a:b],
                    open_p=o[a:b],
                    high_p=h[a:b],
                    low_p=l[a:b],
                    close_p=c[a:b],
                    symbol=label,
                    timeframe=btf,
                    tf_seconds=tf_sec,
                    tick=tick,
                )

        sc = SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=o,
            high_p=h,
            low_p=l,
            close_p=c,
            symbol=label,
            timeframe=btf,
            tf_seconds=tf_sec,
            tick=tick,
        )
        self._cache.put(key, sc)
        return sc

    def _load_mt4_projection_series(self, symbol: str, raw_tf: str) -> SeriesFeatureCache | None:
        if self.mt4_sqlite is None or not self.mt4_sqlite.is_file():
            return None
        base_tf, _ = _normalize_tf(raw_tf)
        sym = symbol.replace("mt4:", "").strip()
        mt4_tf = MT4_TF_ALIAS.get(base_tf, base_tf)
        key = ("mt4_proj", sym, mt4_tf)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        con = sqlite3.connect(f"file:{self.mt4_sqlite}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "SELECT bar_time_server_epoch, open, high, low, close FROM canonical_bars "
                "WHERE symbol = ? AND timeframe = ? AND is_closed = 1 ORDER BY bar_time_server_epoch ASC",
                (sym, mt4_tf),
            ).fetchall()
        finally:
            con.close()
        if len(rows) < 20:
            return None
        o_ts = np.fromiter((int(r[0]) for r in rows), dtype=np.int64, count=len(rows))
        o = np.fromiter((float(r[1]) for r in rows), dtype=np.float64, count=len(rows))
        h = np.fromiter((float(r[2]) for r in rows), dtype=np.float64, count=len(rows))
        l = np.fromiter((float(r[3]) for r in rows), dtype=np.float64, count=len(rows))
        c = np.fromiter((float(r[4]) for r in rows), dtype=np.float64, count=len(rows))
        tf_sec = int(_EXT_TF_SECONDS.get(base_tf, 3600))
        c_ts = o_ts + tf_sec
        tick = 0.1 if sym.upper() == "XAUUSD" else (0.015 if sym.upper() == "OILUSD" else 0.001)
        sc = SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=o,
            high_p=h,
            low_p=l,
            close_p=c,
            symbol=sym,
            timeframe=base_tf,
            tf_seconds=tf_sec,
            tick=tick,
        )
        self._cache.put(key, sc)
        return sc

    def _splice_archive_prefix(
        self,
        primary: SeriesFeatureCache,
        archive: SeriesFeatureCache | None,
        target_pre_bars: int = 540,
    ) -> SeriesFeatureCache:
        """Prepend strictly earlier archive bars before `primary.open_ts[0]` if primary lacks 520-bar history."""
        if archive is None or primary.n == 0:
            return primary
        first_open = int(primary.open_ts[0])
        pre_mask = archive.close_ts <= first_open
        pre_idx = np.where(pre_mask)[0]
        if pre_idx.size == 0:
            return primary
        # Continuity sanity check at splice boundary (avoid splicing mismatched contract vs index)
        arch_last_c = float(archive.c_rel[int(pre_idx[-1])] + archive.c0)
        prim_first_o = float(primary.o_rel[0] + primary.c0)
        if prim_first_o <= 0.0 or abs(arch_last_c - prim_first_o) / prim_first_o > 0.05:
            return primary
        take = pre_idx[-int(target_pre_bars) :]
        o_ts = np.concatenate([archive.open_ts[take], primary.open_ts])
        c_ts = np.concatenate([archive.close_ts[take], primary.close_ts])
        o_p = np.concatenate([archive.o_rel[take] + archive.c0, primary.o_rel + primary.c0])
        h_p = np.concatenate([archive.h_rel[take] + archive.c0, primary.h_rel + primary.c0])
        l_p = np.concatenate([archive.l_rel[take] + archive.c0, primary.l_rel + primary.c0])
        c_p = np.concatenate([archive.c_rel[take] + archive.c0, primary.c_rel + primary.c0])
        return SeriesFeatureCache.from_arrays(
            open_ts=o_ts,
            close_ts=c_ts,
            open_p=o_p,
            high_p=h_p,
            low_p=l_p,
            close_p=c_p,
            symbol=primary.symbol,
            timeframe=primary.timeframe,
            tf_seconds=primary.tf_seconds,
            tick=primary.tick,
        )

    def get_aux_caches(
        self,
        contract_id: str,
        raw_tf: str,
        is_mt4: bool,
        *,
        t_hint: int | None = None,
    ) -> tuple[UpperSeriesCache | None, SubSeriesCache | None]:
        """Resolve optional upper-TF (`4x`) and sub-TF (`5m`/`1m`) caches directly from raw arrays."""
        base_tf, _ = _normalize_tf(raw_tf)
        up_tf = _UPPER_TF_MAP.get(base_tf)
        sub_tf = _SUB_TF_MAP.get(base_tf)
        up_c: UpperSeriesCache | None = None
        sub_c: SubSeriesCache | None = None

        if up_tf:
            k_up = ("upper", contract_id, up_tf, is_mt4)
            if self._aux_cache.has(k_up):
                up_c = self._aux_cache.get(k_up)
            else:
                if is_mt4:
                    sc_up = self._load_mt4_projection_series(contract_id, up_tf)
                    if sc_up is not None:
                        up_c = UpperSeriesCache.from_arrays(
                            open_ts=sc_up.open_ts,
                            close_ts=sc_up.close_ts,
                            open_p=sc_up.o_rel + sc_up.c0,
                            high_p=sc_up.h_rel + sc_up.c0,
                            low_p=sc_up.l_rel + sc_up.c0,
                            close_p=sc_up.c_rel + sc_up.c0,
                            timeframe=up_tf,
                        )
                else:
                    raw_up = self._load_domestic_raw_arrays(contract_id, up_tf)
                    if raw_up is not None:
                        o_ts, c_ts, o, h, l, c, *_ = raw_up
                        up_c = UpperSeriesCache.from_arrays(
                            open_ts=o_ts, close_ts=c_ts, open_p=o, high_p=h, low_p=l, close_p=c, timeframe=up_tf
                        )
                self._aux_cache.put(k_up, up_c)

        if sub_tf:
            k_sub = ("sub", contract_id, sub_tf, is_mt4)
            if not is_mt4 and sub_tf == "1m" and t_hint is not None:
                raw_sub = self._load_domestic_raw_arrays(contract_id, sub_tf)
                if raw_sub is not None:
                    o_ts, c_ts, o, h, l, c, *_ = raw_sub
                    idx_h = int(np.searchsorted(o_ts, t_hint, side="right")) - 1
                    if 0 <= idx_h < o_ts.size:
                        a = max(0, idx_h - 4000)
                        b = min(o_ts.size, idx_h + 200)
                        sub_c = SubSeriesCache.from_arrays(
                            open_ts=o_ts[a:b], close_ts=c_ts[a:b],
                            open_p=o[a:b], high_p=h[a:b], low_p=l[a:b], close_p=c[a:b],
                            timeframe=sub_tf,
                        )
            elif self._aux_cache.has(k_sub):
                sub_c = self._aux_cache.get(k_sub)
            else:
                if is_mt4:
                    sc_sub = self._load_mt4_projection_series(contract_id, sub_tf)
                    if sc_sub is not None:
                        sub_c = SubSeriesCache.from_arrays(
                            open_ts=sc_sub.open_ts,
                            close_ts=sc_sub.close_ts,
                            open_p=sc_sub.o_rel + sc_sub.c0,
                            high_p=sc_sub.h_rel + sc_sub.c0,
                            low_p=sc_sub.l_rel + sc_sub.c0,
                            close_p=sc_sub.c_rel + sc_sub.c0,
                            timeframe=sub_tf,
                        )
                else:
                    raw_sub = self._load_domestic_raw_arrays(contract_id, sub_tf)
                    if raw_sub is not None:
                        o_ts, c_ts, o, h, l, c, *_ = raw_sub
                        sub_c = SubSeriesCache.from_arrays(
                            open_ts=o_ts, close_ts=c_ts, open_p=o, high_p=h, low_p=l, close_p=c, timeframe=sub_tf
                        )
                self._aux_cache.put(k_sub, sub_c)
        return up_c, sub_c

    def resolve_for_sample(
        self,
        sample: Mapping[str, Any],
        t_hint: int | None,
    ) -> tuple[SeriesFeatureCache | None, str]:
        """Resolve best OHLC history for a manual/seed/shadow event (prioritizing archive + seamless frozen splice)."""
        cid = str(sample.get("contract_id") or "")
        raw_tf = str(sample.get("timeframe") or "")
        is_mt4 = cid.lower().startswith("mt4:")
        base_tf, _ = _normalize_tf(raw_tf)
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        ma_segs = sample.get("ma_segments") or []

        def _covers_and_ok(sc: SeriesFeatureCache | None) -> bool:
            if sc is None or sc.n < 30:
                return False
            if t_hint is not None:
                if t_hint < int(sc.open_ts[0]) or t_hint > int(sc.close_ts[-1]):
                    return False
                idx = int(np.searchsorted(sc.open_ts, t_hint, side="right")) - 1
                if idx < 25:
                    return False
            if ma_segs:
                ok, _, _ = verify_ma_research_points(sc, ma_segs)
                return ok
            return True

        # 1. Try archive first for longest >=520-bar history (domestic tq-pro-archive or MT4 sqlite)
        arch_sc = (
            self._load_mt4_projection_series(sym, raw_tf)
            if is_mt4
            else self._load_domestic_archive(cid, raw_tf, t_hint=t_hint)
        )
        if _covers_and_ok(arch_sc):
            return arch_sc, ("mt4_sqlite" if is_mt4 else "tq_pro_archive")

        # 2. Try frozen dataset object (`_objects/datasets/v1/sha256/<sha>.json.gz`) — exact UI match for 2026 live / session bars
        gz_path = self._resolve_frozen_object_path(sample.get("dataset_id"))
        if gz_path is not None:
            fr_sc = self._load_frozen_dataset(gz_path, sym, raw_tf, is_mt4=is_mt4)
            if fr_sc is not None:
                # If fewer than 520 bars precede t_hint, splice earlier archive history seamlessly
                if t_hint is not None:
                    idx_f = int(np.searchsorted(fr_sc.open_ts, t_hint, side="right")) - 1
                    if idx_f < 520 and arch_sc is not None:
                        spliced = self._splice_archive_prefix(fr_sc, arch_sc, target_pre_bars=540)
                        if _covers_and_ok(spliced):
                            return spliced, "tq_archive+frozen_dataset"
                if _covers_and_ok(fr_sc):
                    return fr_sc, "frozen_dataset_sha256"

        # 3. Try local `source_paths` CSV fallback
        for sp in sample.get("source_paths") or []:
            p = Path(str(sp))
            if p.suffix.lower() == ".csv" and p.is_file():
                csv_sc = self._load_csv_source(p, sym, raw_tf)
                if _covers_and_ok(csv_sc):
                    return csv_sc, "source_paths_csv"

        # 4. Return best available series even if MA check fails so caller logs exact MA error in `unaligned_samples`
        if gz_path is not None:
            fr_sc = self._load_frozen_dataset(gz_path, sym, raw_tf, is_mt4=is_mt4)
            if fr_sc is not None:
                return fr_sc, "frozen_dataset_sha256_unverified"
        if arch_sc is not None:
            return arch_sc, ("mt4_sqlite_unverified" if is_mt4 else "tq_pro_archive_unverified")
        for sp in sample.get("source_paths") or []:
            p = Path(str(sp))
            if p.suffix.lower() == ".csv" and p.is_file():
                csv_sc = self._load_csv_source(p, sym, raw_tf)
                if csv_sc is not None:
                    return csv_sc, "source_paths_csv_unverified"
        return None, "missing_market_data"


def verify_ma_research_points(
    cache: SeriesFeatureCache,
    ma_segments: Sequence[Mapping[str, Any]],
) -> tuple[bool, float | None, int]:
    """Verify recomputed SMA against >= 3 `research_points` per Spec Section 3.1.

    Tolerance: `|recomputed_MA - rp_value| <= max(2 * tick, 0.001 * close)`.
    Returns `(passed, max_rel_or_abs_err_ratio, n_points_checked)`.
    """
    if not ma_segments:
        return True, None, 0
    open_ts = cache.open_ts
    n = cache.n
    tick = float(cache.tick)
    max_abs_err = 0.0
    max_rel_err = 0.0
    n_checked = 0
    n_failed = 0

    for seg in ma_segments:
        per = seg.get("period")
        rps = seg.get("research_points") or seg.get("display_points") or []
        if not per or not rps:
            continue
        per_i = int(per)
        if per_i <= 0 or per_i >= n:
            continue
        sma_abs = cache.get_sma(per_i) + cache.c0
        # Pick >= 3 representative points (first, middle, last, plus quartiles if many)
        m_pts = len(rps)
        if m_pts <= 5:
            pick_idxs = list(range(m_pts))
        else:
            pick_idxs = sorted({0, m_pts // 4, m_pts // 2, (3 * m_pts) // 4, m_pts - 1})
        for pi in pick_idxs:
            rp = rps[pi]
            t_rp = _parse_epoch_ts(rp.get("time"))
            v_rp = rp.get("value")
            if t_rp is None or v_rp is None:
                continue
            v_f = float(v_rp)
            idx = int(np.searchsorted(open_ts, t_rp, side="left"))
            if idx >= n or int(open_ts[idx]) != t_rp:
                # Timestamp alignment miss
                n_failed += 1
                n_checked += 1
                continue
            if idx < per_i - 1:
                continue
            recomp = float(sma_abs[idx])
            c_abs = float(cache.c_rel[idx] + cache.c0)
            tol = max(2.0 * tick, 0.001 * abs(c_abs))
            err = abs(recomp - v_f)
            rel = err / max(abs(c_abs), 1e-12)
            max_abs_err = max(max_abs_err, err)
            max_rel_err = max(max_rel_err, rel)
            n_checked += 1
            if err > tol:
                n_failed += 1
        if n_checked >= 6:
            break

    if n_checked == 0:
        return True, None, 0
    return (n_failed == 0), float(max_rel_err), int(n_checked)


def _complete_ladder(f_p: int, m_p: int | None = None, s_p: int | None = None) -> tuple[int, int, int]:
    """Complete missing `(m, s)` onto canonical ladders: `5->10->20`, `10->20->35`, `20->35->50`, `35->50->60`."""
    steps = (5, 10, 20, 35, 50, 60, 120, 168)
    f_val = int(f_p)
    if m_p is None or int(m_p) <= f_val:
        m_val = next((x for x in steps if x > f_val), f_val * 2)
    else:
        m_val = int(m_p)
    if s_p is None or int(s_p) <= m_val:
        s_val = next((x for x in steps if x > m_val), m_val + (m_val - f_val))
    else:
        s_val = int(s_p)
    return (f_val, m_val, s_val)


def deduce_fms_scale(
    sample: Mapping[str, Any],
    cache: SeriesFeatureCache,
    t_ref_idx: int,
    sgn: int,
) -> tuple[int, int, int]:
    """Deduce canonical 3-line scale `(f, m, s)` from `ma_segments` or auto-ladder scoring (Section 3.1)."""
    segs = sample.get("ma_segments") or []
    p_pb = sorted({int(s["period"]) for s in segs if s.get("semantic_role") == "pullback_end_evidence" and s.get("period")})
    p_ctx = sorted({int(s["period"]) for s in segs if s.get("semantic_role") == "trend_context" and s.get("period")})

    if p_pb and p_ctx:
        f_p = max(p_pb) if max(p_pb) < min(p_ctx) else min(p_pb)
        m_cands = [p for p in p_ctx if p > f_p]
        m_p = min(m_cands) if m_cands else None
        s_cands = [p for p in p_ctx if (m_p is not None and p > m_p)]
        s_p = min(s_cands) if s_cands else None
        return _complete_ladder(f_p, m_p, s_p)

    all_p = sorted({int(s["period"]) for s in segs if s.get("period")})
    if all_p:
        if len(all_p) >= 3:
            cand = (all_p[0], all_p[1], all_p[2])
        elif len(all_p) == 2:
            cand = _complete_ladder(all_p[0], all_p[1], None)
        else:
            cand = _complete_ladder(all_p[0], None, None)
        # Snap to nearest of the 4 standard ladders
        best_lad = min(
            STANDARD_FMS_LADDERS,
            key=lambda lad: abs(lad[0] - cand[0]) + abs(lad[1] - cand[1]) + abs(lad[2] - cand[2]),
        )
        return best_lad

    # Pure candle / unannotated seed fallback: score (5,10,20), (10,20,35), (20,35,50) by fan_order_score + f_curv_norm
    best_score = -1e18
    best_ladder = (10, 20, 35)
    idx_safe = min(max(3, int(t_ref_idx)), cache.n - 1)
    d = float(sgn)
    a_t = max(float(cache.atr14[idx_safe]), 1e-12)
    for lad in STANDARD_FMS_LADDERS[:3]:
        fp, mp, sp = lad
        mf = cache.get_sma(fp)
        mm = cache.get_sma(mp)
        ms = cache.get_sma(sp)
        mm_t, ms_t = d * float(mm[idx_safe]), d * float(ms[idx_safe])
        mm_t3, ms_t3 = d * float(mm[idx_safe - 3]), d * float(ms[idx_safe - 3])
        fan = (mm_t - ms_t) / a_t + 0.5 * ((mm_t - mm_t3) + (ms_t - ms_t3)) / (3.0 * a_t)
        mf0 = d * float(mf[idx_safe])
        mf1 = d * float(mf[idx_safe - 1])
        mf2 = d * float(mf[idx_safe - 2])
        mf3 = d * float(mf[idx_safe - 3])
        curv = ((mf0 - mf1) - (mf2 - mf3)) / a_t
        score = float(fan + 0.5 * curv)
        if score > best_score:
            best_score = score
            best_ladder = lad
    return best_ladder


def _is_pullback_inflection(cache: SeriesFeatureCache, idx: int, sgn: int, fast_period: int) -> bool:
    """Objective pullback-end inflection at bar `idx`:
    `sgn * ΔMA_fast[idx] > 0`, prior 1..5 bars contain `sgn * ΔMA_fast <= 0`, and `sgn * (C[idx] - MA_fast[idx]) > 0`."""
    if idx < 6 or idx >= cache.n:
        return False
    d = float(sgn)
    mf = cache.get_sma(fast_period)
    a_t = max(float(cache.atr14[idx]), 1e-12)
    tol = 1e-10 * a_t
    dm_now = d * float(mf[idx] - mf[idx - 1])
    if dm_now <= tol:
        return False
    c_above = d * float(cache.c_rel[idx] - mf[idx])
    if c_above <= tol:
        return False
    for back in range(1, 6):
        k = idx - back
        if k >= 1 and d * float(mf[k] - mf[k - 1]) <= tol:
            return True
    return False


def align_anchor_t_star(
    sample: Mapping[str, Any],
    cache: SeriesFeatureCache,
    sgn: int,
    fms: tuple[int, int, int],
    *,
    is_mt4: bool = False,
) -> tuple[int, int, str, int] | None:
    """3-Tier causal anchor `t*` alignment (Section 3.1).

    Returns `(idx_star, idx_raw, anchor_mode, anchor_shift_bars)` or `None` if no valid time reference exists.
    """
    open_ts = cache.open_ts
    n = cache.n
    if n < 10:
        return None

    def _ts_to_idx(ts_val: int) -> int:
        pos = int(np.searchsorted(open_ts, ts_val, side="right")) - 1
        return min(max(0, pos), n - 1)

    # Tier 1: explicit entry_time / confirmation_time / main_judgment_time / decision_time / trigger_time
    for t_key in ("entry_time", "confirmation_time", "main_judgment_time", "decision_time", "trigger_time"):
        t_val = _parse_epoch_ts(sample.get(t_key), is_mt4=is_mt4)
        if t_val is not None:
            t0 = _ts_to_idx(t_val)
            # Search [t0 - 3, t0 + 2] for closest objective inflection
            best_i: int | None = None
            best_dist = 999
            for cand in range(max(6, t0 - 3), min(n - 1, t0 + 2) + 1):
                if _is_pullback_inflection(cache, cand, sgn, fms[0]):
                    dist = abs(cand - t0)
                    if dist < best_dist:
                        best_dist = dist
                        best_i = cand
            if best_i is not None:
                return best_i, t0, "tier1_explicit_inflection", int(best_i - t0)
            return t0, t0, "tier1_explicit_exact", 0

    # Tier 2: fastest `pullback_end_evidence` segment `[start_time, end_time]`, right-to-left scan
    segs = sample.get("ma_segments") or []
    pb_segs = [s for s in segs if s.get("semantic_role") == "pullback_end_evidence" and s.get("period")]
    if pb_segs:
        fastest = min(pb_segs, key=lambda s: int(s["period"]))
        p_fast = int(fastest["period"])
        t_s = _parse_epoch_ts(fastest.get("start_time"), is_mt4=is_mt4)
        t_e = _parse_epoch_ts(fastest.get("end_time"), is_mt4=is_mt4)
        if t_s is not None and t_e is not None:
            i_lo = _ts_to_idx(t_s)
            i_hi = _ts_to_idx(t_e)
            if i_hi < i_lo:
                i_lo, i_hi = i_hi, i_lo
            for cand in range(i_hi, max(6, i_lo) - 1, -1):
                if _is_pullback_inflection(cache, cand, sgn, p_fast):
                    return cand, i_hi, "tier2_pullback_inflection", int(cand - i_hi)
            # Fallback to segment end_time
            return i_hi, i_hi, "segment_end_fallback", 0

    # Tier 3: trend_context segment or entry_candles box
    ctx_segs = [s for s in segs if s.get("end_time")]
    t_right: int | None = None
    if ctx_segs:
        t_right = max(
            t for t in (_parse_epoch_ts(s.get("end_time"), is_mt4=is_mt4) for s in ctx_segs) if t is not None
        )
    elif isinstance(sample.get("entry_candles"), Mapping):
        t_right = _parse_epoch_ts(sample["entry_candles"].get("end_time"), is_mt4=is_mt4)
    elif isinstance(sample.get("overall_range"), Mapping):
        t_right = _parse_epoch_ts(sample["overall_range"].get("end_time"), is_mt4=is_mt4)

    if t_right is not None:
        t_end = _ts_to_idx(t_right)
        t_ref = max(6, t_end - 2)
        for cand in range(min(n - 1, t_end), max(6, t_ref - 3) - 1, -1):
            if _is_pullback_inflection(cache, cand, sgn, fms[0]):
                return cand, t_end, "tier3_context_inflection", int(cand - t_end)
        return t_end, t_end, "tier3_end_fallback", 0

    return None


def _extract_t_hint(sample: Mapping[str, Any], *, is_mt4: bool = False) -> int | None:
    for k in ("entry_time", "confirmation_time", "main_judgment_time", "decision_time", "trigger_time"):
        v = _parse_epoch_ts(sample.get(k), is_mt4=is_mt4)
        if v is not None:
            return v
    segs = sample.get("ma_segments") or []
    pb_ends = [
        _parse_epoch_ts(s.get("end_time"), is_mt4=is_mt4)
        for s in segs
        if s.get("semantic_role") == "pullback_end_evidence"
    ]
    pb_ends = [x for x in pb_ends if x is not None]
    if pb_ends:
        return max(pb_ends)
    all_ends = [_parse_epoch_ts(s.get("end_time"), is_mt4=is_mt4) for s in segs]
    all_ends = [x for x in all_ends if x is not None]
    if all_ends:
        return max(all_ends)
    if isinstance(sample.get("entry_candles"), Mapping):
        return _parse_epoch_ts(sample["entry_candles"].get("end_time"), is_mt4=is_mt4)
    return None


def _discover_sample_files(root: Path) -> list[Path]:
    """Recursively find active `S-*.json` (or seed `*.json`) files, excluding revisions (`*.r0*.json`)."""
    if root.is_file():
        return [root]
    out: list[Path] = []
    for p in sorted(root.rglob("*.json")):
        parts = set(p.parts)
        if "revisions" in parts or "datasets" in parts or "_objects" in parts or "scans" in parts:
            continue
        name = p.name
        if ".r0" in name or name in ("index.json", "checkpoint.json", "manifest.json"):
            continue
        if name.startswith("S-") or (root.name != "strategy-research-v2" and "samples" not in str(root)):
            # For strategy-research-v2 require `S-*.json`; for custom `--seed-samples-dir` allow any sample JSON
            out.append(p)
    return out


def load_manual_samples(
    samples_root: Path | str,
    *,
    resolver: MarketSeriesResolver,
    source_type: str = "manual_sample",
    include_non_entry: bool = False,
    min_history_bars: int = 260,
    compute_probes: bool = True,
) -> SampleLoadReport:
    """Load manual or seed JSON samples, strip outcome fields, verify MA alignment, and extract 18D+4D features."""
    root = Path(samples_root)
    files = _discover_sample_files(root)
    records: list[AtlasRecord] = []
    unaligned: list[dict[str, Any]] = []
    counts = {
        "files_scanned": len(files),
        "deleted_skipped": 0,
        "non_entry_skipped": 0,
        "missing_direction_skipped": 0,
        "unaligned_count": 0,
        "aligned_count": 0,
        "post_2024_count": 0,
        "pre_2025_count": 0,
        "short_history_260_520": 0,
    }

    # Pre-read JSON headers to group by (contract_id, raw_tf) so each market parquet is read at most once
    staged: list[tuple[str, str, Path, dict[str, Any]]] = []
    for fp in files:
        try:
            raw = json.loads(fp.read_text(encoding="utf-8"))
        except Exception as exc:
            unaligned.append({"file": str(fp), "reason": f"json_parse_error: {exc}"})
            counts["unaligned_count"] += 1
            continue
        if not isinstance(raw, dict):
            continue
        if raw.get("deleted") is True:
            counts["deleted_skipped"] += 1
            continue
        purpose = str(raw.get("purpose") or ("seed" if source_type == "seed_sample" else "entry")).strip().lower()
        if (not include_non_entry) and source_type == "manual_sample" and purpose not in ("entry", "", "seed"):
            counts["non_entry_skipped"] += 1
            continue
        staged.append((str(raw.get("contract_id") or ""), str(raw.get("timeframe") or ""), fp, raw))
    staged.sort(key=lambda x: (x[0], x[1], str(x[2])))

    for _cid_k, _tf_k, fp, raw in staged:
        purpose = str(raw.get("purpose") or ("seed" if source_type == "seed_sample" else "entry")).strip().lower()

        # Lock B: PHYSICALLY strip outcome / PnL / exit fields before any feature processing
        clean = strip_forbidden_outcome_fields(raw)
        sgn = _parse_direction(clean.get("direction"))
        if sgn is None:
            counts["missing_direction_skipped"] += 1
            unaligned.append({"file": str(fp), "sample_id": fp.stem, "reason": "missing_or_unknown_direction"})
            counts["unaligned_count"] += 1
            continue

        cid = str(clean.get("contract_id") or "")
        raw_tf = str(clean.get("timeframe") or "")
        base_tf, _ = _normalize_tf(raw_tf)
        is_mt4 = cid.lower().startswith("mt4:")
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        t_hint = _extract_t_hint(clean, is_mt4=is_mt4)

        cache, src_used = resolver.resolve_for_sample(clean, t_hint)
        if cache is None:
            unaligned.append(
                {
                    "file": str(fp),
                    "sample_id": fp.stem,
                    "contract_id": cid,
                    "timeframe": raw_tf,
                    "reason": "missing_market_data",
                }
            )
            counts["unaligned_count"] += 1
            continue

        # MA wall-clock verification
        ma_ok, ma_err, ma_n = verify_ma_research_points(cache, clean.get("ma_segments") or [])
        if not ma_ok:
            unaligned.append(
                {
                    "file": str(fp),
                    "sample_id": fp.stem,
                    "contract_id": cid,
                    "timeframe": raw_tf,
                    "data_source_used": src_used,
                    "ma_check_max_rel_err": ma_err,
                    "ma_points_checked": ma_n,
                    "reason": "ma_research_points_mismatch",
                }
            )
            counts["unaligned_count"] += 1
            continue

        # Preliminary ref index for scale deduction
        if t_hint is not None:
            t_ref_idx = int(np.searchsorted(cache.open_ts, t_hint, side="right")) - 1
            t_ref_idx = min(max(0, t_ref_idx), cache.n - 1)
        else:
            t_ref_idx = cache.n - 1

        fms = deduce_fms_scale(clean, cache, t_ref_idx, sgn)
        aligned = align_anchor_t_star(clean, cache, sgn, fms, is_mt4=is_mt4)
        if aligned is None:
            unaligned.append(
                {
                    "file": str(fp),
                    "sample_id": fp.stem,
                    "contract_id": cid,
                    "timeframe": raw_tf,
                    "reason": "anchor_t_star_not_found",
                }
            )
            counts["unaligned_count"] += 1
            continue

        idx_star, idx_raw, anchor_mode, anchor_shift = aligned
        if idx_star < min_history_bars:
            unaligned.append(
                {
                    "file": str(fp),
                    "sample_id": fp.stem,
                    "contract_id": cid,
                    "timeframe": raw_tf,
                    "n_history_bars": int(idx_star + 1),
                    "min_required": int(min_history_bars),
                    "reason": "insufficient_pre_anchor_history",
                }
            )
            counts["unaligned_count"] += 1
            continue
        if idx_star < 520:
            counts["short_history_260_520"] += 1

        up_c, sub_c = (
            resolver.get_aux_caches(cid, raw_tf, is_mt4=is_mt4, t_hint=int(cache.open_ts[idx_star]))
            if compute_probes
            else (None, None)
        )
        x18, p4, pflags = compute_wide_and_probes_22d(
            cache,
            idx_star,
            sgn,
            fms=fms,
            upper_cache=up_c,
            sub_cache=sub_c,
        )
        if not bool(np.all(np.isfinite(x18))):
            unaligned.append(
                {
                    "file": str(fp),
                    "sample_id": fp.stem,
                    "reason": "non_finite_features",
                }
            )
            counts["unaligned_count"] += 1
            continue

        t_star_open = int(cache.open_ts[idx_star])
        t_star_close = int(cache.close_ts[idx_star])
        t_raw_open = int(cache.open_ts[idx_raw])
        cutoff_2025 = MT4_2025_START_UTC if is_mt4 else DESIGN_2025_START_TS
        is_post = bool(t_star_close >= cutoff_2025)
        if is_post:
            counts["post_2024_count"] += 1
        else:
            counts["pre_2025_count"] += 1

        # Extract strategy dir tag & manual research_meta groups
        strat_tag = str(clean.get("strategy_id") or "")
        for part in fp.parts:
            if part.startswith("STR-V2-"):
                strat_tag = part
                break
        if not strat_tag:
            strat_tag = fp.parent.name
        meta = clean.get("research_meta") if isinstance(clean.get("research_meta"), Mapping) else {}
        groups = tuple(str(g).strip() for g in (meta.get("groups") or []) if str(g).strip())
        sample_id = str(clean.get("id") or fp.stem)
        rec_id = f"{strat_tag}:{sample_id}" if source_type == "manual_sample" else f"{source_type}:{sample_id}"

        records.append(
            AtlasRecord(
                record_id=rec_id,
                sample_id=sample_id,
                source_type=source_type,
                strategy_tag=strat_tag,
                contract_id=cid,
                symbol=normalize_code(sym) if not is_mt4 else sym,
                timeframe=base_tf,
                raw_timeframe=raw_tf,
                sgn=int(sgn),
                t_star=t_star_open,
                t_star_close=t_star_close,
                t_raw=t_raw_open,
                fms=fms,
                anchor_mode=anchor_mode,
                anchor_shift_bars=int(anchor_shift),
                features_18=x18,
                probes_4=p4,
                probe_flags=pflags,
                manual_groups=groups,
                purpose=purpose,
                market="mt4" if is_mt4 else "domestic",
                ma_check_passed=True,
                ma_check_max_err=ma_err,
                n_history_bars=int(idx_star + 1),
                data_source_used=src_used,
                is_post_2024=is_post,
                biased_subset_warning=False,
                source_path=str(fp),
            )
        )
        counts["aligned_count"] += 1

    records.sort(key=lambda r: r.record_id)
    records.sort(key=lambda r: r.record_id)
    return SampleLoadReport(records=records, unaligned_samples=unaligned, stats=counts)


def _iter_raw_shadow_rows(
    shadow_paths: Path | str | Sequence[Path | str],
    *,
    exclude_retired_incubator: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Read raw shadow & incubator signal entries from CSV, JSONL, JSON list, `shadow_forward_archive.json`, or `incubator/*.json`.

    - Skips aggregate index file `signals_index.json` when scanning directories to prevent duplicate `None`-id rows.
    - Propagates top-level `strategy_id` onto child `signals` items for `incubator/*.json`.
    - Filters out non-entry probes (`exit_alert`, `pattern_box`) and optionally retired incubator files (`cand_ma_spoon_v1_1`).
    """
    if isinstance(shadow_paths, (str, Path)):
        raw_parts = [x.strip() for x in str(shadow_paths).split(",") if x.strip()] if "," in str(shadow_paths) else [str(shadow_paths)]
        path_list = [Path(x) for x in raw_parts]
    else:
        path_list = [Path(x) for x in shadow_paths]

    files: list[Path] = []
    for sp in path_list:
        if sp.is_file():
            files.append(sp)
        elif sp.is_dir():
            for fp in sorted(sp.rglob("*")):
                if not fp.is_file() or fp.suffix.lower() not in (".csv", ".jsonl", ".json"):
                    continue
                if fp.name == "signals_index.json":
                    continue
                files.append(fp)

    rows: list[dict[str, Any]] = []
    filter_counts = {"non_entry_probe_skipped": 0, "retired_incubator_skipped": 0, "files_read": len(files)}

    def _maybe_append(item: dict[str, Any], fp: Path, ledger_tier: str, parent_strat_id: str = "") -> None:
        st_id = str(item.get("strategy_tag") or item.get("strategy") or item.get("strategy_id") or parent_strat_id or "").strip()
        if exclude_retired_incubator and st_id in RETIRED_INCUBATOR_IDS:
            filter_counts["retired_incubator_skipped"] += 1
            return
        sk = str(item.get("signal_kind") or "").strip().lower()
        if sk and sk not in ("entry", "shadow_entry", "trade"):
            filter_counts["non_entry_probe_skipped"] += 1
            return
        it = dict(item)
        if st_id and not it.get("strategy_tag"):
            it["strategy_tag"] = st_id
        it.setdefault("_ledger_tier", ledger_tier)
        it.setdefault("_source_file", str(fp))
        rows.append(it)

    for fp in files:
        suf = fp.suffix.lower()
        is_inc_file = "incubator" in str(fp).lower()
        tier_default = "incubator" if is_inc_file else "formal_shadow"
        if suf == ".csv":
            with fp.open("r", encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    _maybe_append(dict(r), fp, tier_default)
        elif suf == ".jsonl":
            with fp.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        _maybe_append(obj, fp, tier_default)
        elif suf == ".json":
            obj = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(obj, list):
                for it in obj:
                    if isinstance(it, dict):
                        _maybe_append(it, fp, tier_default)
            elif isinstance(obj, dict):
                parent_sid = str(obj.get("strategy_id") or obj.get("strategy_tag") or "").strip()
                if exclude_retired_incubator and parent_sid in RETIRED_INCUBATOR_IDS:
                    n_sk = len(obj.get("signals") or []) if isinstance(obj.get("signals"), list) else 1
                    filter_counts["retired_incubator_skipped"] += int(n_sk)
                    continue
                # Support live_monitor `shadow_forward_archive.json` (`{"x0": {strat: {sig_id: {...}}}}`)
                if "x0" in obj and isinstance(obj["x0"], dict):
                    for strat_name, sig_map in obj["x0"].items():
                        if not isinstance(sig_map, dict):
                            continue
                        for sig_id, rec in sig_map.items():
                            if not isinstance(rec, dict):
                                continue
                            it = dict(rec)
                            it.setdefault("strategy_tag", strat_name)
                            it.setdefault("signal_id", sig_id)
                            _maybe_append(it, fp, "formal_shadow", strat_name)
                elif "signals" in obj and isinstance(obj["signals"], list):
                    tier_here = "incubator" if (is_inc_file or "strategy_id" in obj) else tier_default
                    for it in obj["signals"]:
                        if isinstance(it, dict):
                            _maybe_append(it, fp, tier_here, parent_sid)
                elif "records" in obj and isinstance(obj["records"], list):
                    for it in obj["records"]:
                        if isinstance(it, dict):
                            _maybe_append(it, fp, tier_default, parent_sid)
                elif "contract_id" in obj or "symbol" in obj or "sym" in obj:
                    _maybe_append(obj, fp, tier_default, parent_sid)
    return rows, filter_counts


def load_shadow_signals(
    shadow_path: Path | str | Sequence[Path | str],
    *,
    resolver: MarketSeriesResolver,
    min_history_bars: int = 260,
    compute_probes: bool = False,
    series_override: Mapping[tuple[str, str], SeriesFeatureCache] | None = None,
    exclude_retired_incubator: bool = True,
) -> SampleLoadReport:
    """Load formal shadow + incubator full signal set (`source_type="shadow_signal"`),
    route each signal to its native `(f, m, s)` MA gear (`v6.0.3`), detect unilateral win-only bias,
    physically strip ALL outcome/PnL/exit fields (while storing isolated read-only diagnostic outcomes
    in `SampleLoadReport.outcome_side_table`), and project to 18D."""
    raw_rows, filter_counts = _iter_raw_shadow_rows(
        shadow_path,
        exclude_retired_incubator=exclude_retired_incubator,
    )
    biased_flag, bias_stats = _detect_unilateral_win_bias(raw_rows)

    records: list[AtlasRecord] = []
    unaligned: list[dict[str, Any]] = []
    outcome_side_table: dict[str, dict[str, Any]] = {}
    seen_keys: set[tuple[str, str, str, int, int]] = set()
    fms_routing_counts: dict[str, int] = {
        "explicit_fms": 0,
        "signal_gear_or_note": 0,
        "strategy_registry": 0,
        "default_fallback": 0,
    }
    ledger_tier_counts: dict[str, int] = {"formal_shadow": 0, "incubator": 0}
    counts: dict[str, Any] = {
        "raw_rows": len(raw_rows),
        "aligned_count": 0,
        "unaligned_count": 0,
        "duplicates_skipped": 0,
        "non_entry_probe_skipped": filter_counts["non_entry_probe_skipped"],
        "retired_incubator_skipped": filter_counts["retired_incubator_skipped"],
        "post_2024_count": 0,
        "pre_2025_count": 0,
        "biased_subset_warning": bool(biased_flag),
        "bias_audit": bias_stats,
        "fms_routing_breakdown": fms_routing_counts,
        "ledger_tier_breakdown": ledger_tier_counts,
    }

    # Sort shadow rows by (contract_id/symbol, timeframe) so each parquet is read at most once
    def _row_sort_key(r: Mapping[str, Any]) -> tuple[str, str]:
        return (
            str(r.get("contract_id") or r.get("symbol") or r.get("sym") or ""),
            str(r.get("timeframe") or r.get("micro_tf") or r.get("tf") or r.get("pair") or ""),
        )

    raw_rows = sorted(raw_rows, key=_row_sort_key)
    for idx_row, raw in enumerate(raw_rows):
        # Extract isolated diagnostic outcome summary BEFORE physical stripping
        raw_diag = _extract_raw_outcome_diag(raw)

        # Lock B: strip ALL outcome/PnL/exit fields (including nested `result` / `model` dicts) BEFORE feature computation
        clean = strip_forbidden_outcome_fields(raw)
        cid_raw = str(clean.get("contract_id") or clean.get("symbol") or clean.get("sym") or "").strip()
        if not cid_raw:
            unaligned.append({"row_index": idx_row, "reason": "missing_contract_id"})
            counts["unaligned_count"] += 1
            continue
        is_mt4 = cid_raw.lower().startswith("mt4:") or cid_raw.upper() in ("XAUUSD", "OILUSD", "USDCNH")
        cid = cid_raw if ":" in cid_raw else (f"mt4:{cid_raw}" if is_mt4 else f"tianqin:{cid_raw}")
        sym = cid.split(":", 1)[1]

        raw_tf = str(clean.get("timeframe") or clean.get("micro_tf") or clean.get("tf") or "").strip()
        if not raw_tf and clean.get("pair") and "->" in str(clean.get("pair")):
            raw_tf = str(clean["pair"]).split("->")[-1].strip()
        base_tf, _ = _normalize_tf(raw_tf)
        if not base_tf:
            unaligned.append({"row_index": idx_row, "contract_id": cid, "reason": "missing_timeframe"})
            counts["unaligned_count"] += 1
            continue

        sgn = _parse_direction(clean.get("direction") if clean.get("direction") is not None else clean.get("side"))
        if sgn is None:
            unaligned.append({"row_index": idx_row, "contract_id": cid, "reason": "missing_direction"})
            counts["unaligned_count"] += 1
            continue

        t_trig = None
        for tk in (
            "trigger_time",
            "signal_time",
            "entry_ts",
            "entry_time",
            "bar_open_ts",
            "signal_bar_ts",
            "t_star",
            "timestamp",
        ):
            t_trig = _parse_epoch_ts(clean.get(tk), is_mt4=is_mt4)
            if t_trig is not None:
                break
        if t_trig is None:
            unaligned.append({"row_index": idx_row, "contract_id": cid, "reason": "missing_trigger_time"})
            counts["unaligned_count"] += 1
            continue

        strat_tag = str(
            clean.get("strategy_tag")
            or clean.get("strategy")
            or clean.get("strategy_id")
            or "shadow_unknown"
        ).strip()
        dedup_k = (strat_tag, cid, base_tf, int(t_trig), int(sgn))
        if dedup_k in seen_keys:
            counts["duplicates_skipped"] += 1
            continue
        seen_keys.add(dedup_k)

        fms, fms_src = infer_native_strategy_fms(clean, strat_tag)

        cache: SeriesFeatureCache | None = None
        src_used = ""
        if series_override is not None:
            cache = series_override.get((cid, base_tf)) or series_override.get((sym, base_tf)) or series_override.get((normalize_code(sym), base_tf))
            if cache is not None:
                src_used = "series_override"
        if cache is None:
            cache, src_used = resolver.resolve_for_sample(
                {"contract_id": cid, "timeframe": base_tf, "ma_segments": []},
                t_trig,
            )
        if cache is None:
            unaligned.append({"row_index": idx_row, "contract_id": cid, "timeframe": base_tf, "reason": "missing_market_data"})
            counts["unaligned_count"] += 1
            continue

        if t_trig < int(cache.open_ts[0]) or t_trig > int(cache.close_ts[-1]):
            unaligned.append({"row_index": idx_row, "contract_id": cid, "timeframe": base_tf, "reason": "timestamp_outside_series"})
            counts["unaligned_count"] += 1
            continue

        idx_star = int(np.searchsorted(cache.open_ts, t_trig, side="right")) - 1
        if idx_star < min_history_bars:
            unaligned.append(
                {
                    "row_index": idx_row,
                    "contract_id": cid,
                    "timeframe": base_tf,
                    "n_history_bars": int(idx_star + 1),
                    "reason": "insufficient_pre_anchor_history",
                }
            )
            counts["unaligned_count"] += 1
            continue

        up_c, sub_c = resolver.get_aux_caches(cid, base_tf, is_mt4=is_mt4, t_hint=int(cache.open_ts[idx_star])) if compute_probes else (None, None)
        x18, p4, pflags = compute_wide_and_probes_22d(cache, idx_star, sgn, fms=fms, upper_cache=up_c, sub_cache=sub_c)
        if not bool(np.all(np.isfinite(x18))):
            unaligned.append({"row_index": idx_row, "reason": "non_finite_features"})
            counts["unaligned_count"] += 1
            continue

        t_star_open = int(cache.open_ts[idx_star])
        t_star_close = int(cache.close_ts[idx_star])
        cutoff_2025 = MT4_2025_START_UTC if is_mt4 else DESIGN_2025_START_TS
        is_post = bool(t_star_close >= cutoff_2025)
        if is_post:
            counts["post_2024_count"] += 1
        else:
            counts["pre_2025_count"] += 1

        sig_id = str(clean.get("signal_id") or clean.get("id") or f"SH-{idx_row:05d}")
        ledger_tier = str(clean.get("_ledger_tier") or "formal_shadow")
        ledger_tier_counts[ledger_tier] = ledger_tier_counts.get(ledger_tier, 0) + 1
        fms_routing_counts[fms_src] = fms_routing_counts.get(fms_src, 0) + 1
        rec_id = f"shadow:{strat_tag}:{sig_id}"
        if raw_diag is not None and not is_post:
            outcome_side_table[rec_id] = {
                **raw_diag,
                "strategy_tag": strat_tag,
                "ledger_tier": ledger_tier,
                "timeframe": base_tf,
                "symbol": normalize_code(sym) if not is_mt4 else sym,
                "fms": list(fms),
                "is_post_2024": is_post,
            }
        records.append(
            AtlasRecord(
                record_id=rec_id,
                sample_id=sig_id,
                source_type="shadow_signal",
                strategy_tag=strat_tag,
                contract_id=cid,
                symbol=normalize_code(sym) if not is_mt4 else sym,
                timeframe=base_tf,
                raw_timeframe=raw_tf,
                sgn=int(sgn),
                t_star=t_star_open,
                t_star_close=t_star_close,
                t_raw=t_star_open,
                fms=fms,
                anchor_mode=f"shadow_exact:{fms_src}",
                anchor_shift_bars=0,
                features_18=x18,
                probes_4=p4,
                probe_flags=pflags,
                manual_groups=(strat_tag, ledger_tier),
                purpose=("incubator_entry" if ledger_tier == "incubator" else "shadow"),
                market="mt4" if is_mt4 else "domestic",
                ma_check_passed=True,
                ma_check_max_err=None,
                n_history_bars=int(idx_star + 1),
                data_source_used=src_used,
                is_post_2024=is_post,
                biased_subset_warning=bool(biased_flag),
                source_path=str(clean.get("_source_file") or shadow_path),
            )
        )
        counts["aligned_count"] += 1

    n_aln = max(1, counts["aligned_count"])
    counts["native_fms_alignment_rate"] = round(
        1.0 - float(fms_routing_counts.get("default_fallback", 0)) / float(n_aln),
        4,
    )
    records.sort(key=lambda r: r.record_id)
    return SampleLoadReport(
        records=records,
        unaligned_samples=unaligned,
        stats=counts,
        outcome_side_table=outcome_side_table,
    )


# ==============================================================================
# SOP v3.1: Anchor Integrity Hard-Audit & Triage Role Classifier (Contract A)
# ==============================================================================

TRIAGE_VALID_ROLES: frozenset[str] = frozenset(
    {
        "suspected_bug",
        "exit",
        "negative_avoid",
        "positive_entry",
        "morphology_shape_demo",
    }
)


def _format_wall_ts_str(ts_val: int) -> str:
    return dt.datetime.fromtimestamp(int(ts_val), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _segment_end_ts(seg: Mapping[str, Any], *, is_mt4: bool = False) -> int | None:
    t_end = _parse_epoch_ts(seg.get("end_time"), is_mt4=is_mt4)
    if t_end is not None:
        return t_end
    pts = seg.get("research_points") or seg.get("display_points") or []
    if isinstance(pts, Sequence) and not isinstance(pts, (str, bytes)):
        for pt in reversed(pts):
            if isinstance(pt, Mapping):
                t_pt = _parse_epoch_ts(pt.get("time"), is_mt4=is_mt4)
                if t_pt is not None:
                    return t_pt
    return None


@dataclass(frozen=True)
class AnchorCandidate:
    """Ranked candidate anchor point presented to ZPJ when anchor confirmation is required."""

    rank: int
    role_tag: str
    bar_idx: int
    open_ts: int
    close_ts: int
    time_str: str
    note_cn: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": int(self.rank),
            "role_tag": self.role_tag,
            "bar_idx": int(self.bar_idx),
            "open_ts": int(self.open_ts),
            "close_ts": int(self.close_ts),
            "time_str": self.time_str,
            "note_cn": self.note_cn,
        }


@dataclass(frozen=True)
class AnchorAuditResult:
    """Structured result of SOP v3.1 Step 1.1 `audit_sample_anchor` check."""

    sample_id: str
    passed: bool
    fms: tuple[int, int, int]
    confirmed_idx: int | None
    confirmed_open_ts: int | None
    confirmed_close_ts: int | None
    anchor_mode: str
    anchor_shift_bars: int
    ma_end_span_bars: int
    max_allowed_span_bars: int
    trigger_reasons: tuple[str, ...]
    candidates: tuple[AnchorCandidate, ...]
    triage_role: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_id": self.sample_id,
            "passed": bool(self.passed),
            "fms": list(self.fms),
            "confirmed_idx": (None if self.confirmed_idx is None else int(self.confirmed_idx)),
            "confirmed_open_ts": (None if self.confirmed_open_ts is None else int(self.confirmed_open_ts)),
            "confirmed_close_ts": (None if self.confirmed_close_ts is None else int(self.confirmed_close_ts)),
            "anchor_mode": self.anchor_mode,
            "anchor_shift_bars": int(self.anchor_shift_bars),
            "ma_end_span_bars": int(self.ma_end_span_bars),
            "max_allowed_span_bars": int(self.max_allowed_span_bars),
            "trigger_reasons": list(self.trigger_reasons),
            "candidates": [c.to_dict() for c in self.candidates],
            "triage_role": self.triage_role,
        }


AnchorAuditCheck = AnchorAuditResult


class AnchorConfirmationRequiredError(RuntimeError):
    """Hard-blocking error (exit_code=2) raised when a sample has ambiguous or misaligned anchor `t*`."""

    exit_code: int = 2

    def __init__(
        self,
        message: str,
        *,
        sample_id: str,
        audit_result: AnchorAuditResult,
        candidates: Sequence[AnchorCandidate] | None = None,
        reasons: Sequence[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.exit_code: int = 2
        self.sample_id: str = str(sample_id)
        self.audit_result: AnchorAuditResult = audit_result
        self.candidates: tuple[AnchorCandidate, ...] = (
            tuple(candidates) if candidates is not None else tuple(audit_result.candidates)
        )
        self.reasons: tuple[str, ...] = (
            tuple(reasons) if reasons is not None else tuple(audit_result.trigger_reasons)
        )


def classify_triage_role(sample: Mapping[str, Any]) -> str:
    """Classify a sample or `triage_samples_pool.json` record into one of the 5 SOP v3.1 roles:
    `suspected_bug` | `exit` | `negative_avoid` | `positive_entry` | `morphology_shape_demo`.
    """
    for direct_key in ("triage_role", "sample_role", "role"):
        val = str(sample.get(direct_key) or "").strip().lower()
        if val in TRIAGE_VALID_ROLES:
            return val

    issue = str(sample.get("issue_type") or "").strip().lower()
    purpose = str(sample.get("purpose") or "").strip().lower()
    meta = sample.get("research_meta") if isinstance(sample.get("research_meta"), Mapping) else {}
    meta_role = str(meta.get("role") or meta.get("triage_role") or "").strip().lower()
    if meta_role in TRIAGE_VALID_ROLES:
        return meta_role

    if issue in ("suspected_bug", "bug", "code_bug") or purpose in ("suspected_bug", "bug"):
        return "suspected_bug"
    if issue in ("early_exit", "late_exit", "bad_stop", "exit") or purpose in ("exit", "exit_review", "stop"):
        return "exit"
    if issue in ("false_entry", "negative_avoid", "avoid", "bad_entry", "negative") or purpose in (
        "negative_avoid",
        "negative",
        "avoid",
        "filter_out",
    ):
        return "negative_avoid"

    if (
        issue in ("morphology_shape_demo", "shape_demo", "morphology")
        or purpose in ("morphology_shape_demo", "shape_demo", "morphology", "arc_demo", "background_shape")
        or sample.get("morphology_only") is True
        or sample.get("has_confirmation_bar") is False
    ):
        return "morphology_shape_demo"

    # Detect slow-MA arc background without any right-side confirmation bar
    has_confirm = any(
        sample.get(k) not in (None, "")
        for k in ("entry_time", "confirmation_time", "main_judgment_time", "entry_candles")
    )
    segs = sample.get("ma_segments") or []
    if not has_confirm and isinstance(segs, Sequence) and len(segs) > 0:
        has_pb_seg = any(
            isinstance(s, Mapping) and str(s.get("semantic_role") or "") == "pullback_end_evidence"
            for s in segs
        )
        periods = [int(s["period"]) for s in segs if isinstance(s, Mapping) and s.get("period")]
        txt = " ".join(
            str(sample.get(k) or "") for k in ("note", "family", "label", "title", "description")
        ).lower()
        if (not has_pb_seg) and periods and min(periods) >= 35 and any(
            tok in txt for tok in ("圆弧", "arc", "shape_demo", "morphology", "筑底背景", "无确认")
        ):
            return "morphology_shape_demo"

    return "positive_entry"


def audit_sample_anchor(
    sample: Mapping[str, Any],
    cache: SeriesFeatureCache,
    sgn: int,
    fms: tuple[int, int, int] | None = None,
    *,
    anchor_override: int | str | None = None,
    is_mt4: bool = False,
) -> AnchorAuditResult:
    """SOP v3.1 Step 1.1 Hard Anchor Integrity Audit (`AnchorAuditCheck`).

    Unless `anchor_override` is explicitly supplied, raises `AnchorConfirmationRequiredError(exit_code=2)`
    whenever ANY of the following holds:
    1. `entry_time / confirmation_time / main_judgment_time` are all missing (`missing_explicit_entry_time`);
    2. >= 2 non-empty `ma_segments` have right-end index span `max(end_idx) - min(end_idx) > max(4, round(0.25 * f))`
       (`ma_segment_end_span_exceeded`);
    3. Auto-inflection correction shifts by `|anchor_shift_bars| > 3` (`auto_inflection_shift_gt_3`).
    """
    if cache.n < 1:
        raise ValueError("Cannot audit anchor on an empty SeriesFeatureCache.")
    s_i = int(sgn)
    if s_i not in (-1, 1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")

    clean = strip_forbidden_outcome_fields(sample)
    sample_id = str(clean.get("id") or clean.get("sample_id") or clean.get("ref_id") or "unknown")
    triage_role = classify_triage_role(clean)
    open_ts = cache.open_ts
    n = cache.n

    def _ts_to_idx(ts_val: int) -> int:
        pos = int(np.searchsorted(open_ts, int(ts_val), side="right")) - 1
        return min(max(0, pos), n - 1)

    # 1. Inspect all non-empty ma_segments right-end bar indices
    seg_infos: list[dict[str, Any]] = []
    for seg in clean.get("ma_segments") or []:
        if not isinstance(seg, Mapping):
            continue
        t_end = _segment_end_ts(seg, is_mt4=is_mt4)
        if t_end is None:
            continue
        per_raw = seg.get("period")
        per_i = int(per_raw) if per_raw not in (None, "") else None
        seg_infos.append(
            {
                "period": per_i,
                "semantic_role": str(seg.get("semantic_role") or "").strip(),
                "end_ts": int(t_end),
                "end_idx": _ts_to_idx(t_end),
            }
        )

    # Determine explicit anchor time if supplied on sample
    explicit_ts: int | None = None
    explicit_key: str | None = None
    for t_key in ("entry_time", "confirmation_time", "main_judgment_time"):
        t_val = _parse_epoch_ts(clean.get(t_key), is_mt4=is_mt4)
        if t_val is not None:
            explicit_ts = t_val
            explicit_key = t_key
            break

    # Identify fast/mid segment right-end index (NEVER slow-MA tail when distinct periods exist)
    fast_mid_segs: list[dict[str, Any]] = []
    if seg_infos:
        pb_segs = [s for s in seg_infos if s["semantic_role"] == "pullback_end_evidence"]
        if pb_segs:
            fast_mid_segs = pb_segs
        else:
            known_periods = sorted({int(s["period"]) for s in seg_infos if s["period"] is not None})
            if len(known_periods) >= 2:
                max_p = known_periods[-1]
                fast_mid_segs = [s for s in seg_infos if s["period"] is not None and int(s["period"]) < max_p]
            if not fast_mid_segs:
                fast_mid_segs = list(seg_infos)

    if fast_mid_segs:
        # Prefer fastest period among fast/mid segments (e.g., MA20/35 rather than MA50 tail)
        primary_seg = min(
            fast_mid_segs,
            key=lambda s: (int(s["period"]) if s["period"] is not None else 10**9, int(s["end_idx"])),
        )
        t_ref_idx = int(primary_seg["end_idx"])
    elif explicit_ts is not None:
        t_ref_idx = _ts_to_idx(explicit_ts)
    else:
        t_hint_any = _extract_t_hint(clean, is_mt4=is_mt4)
        t_ref_idx = _ts_to_idx(t_hint_any) if t_hint_any is not None else (n - 1)

    if fms is None:
        fms_resolved = deduce_fms_scale(clean, cache, t_ref_idx, s_i)
    else:
        fms_resolved = (int(fms[0]), int(fms[1]), int(fms[2]))

    # Exclude macro background lines (>=120) from right-end span audit when >= 2 core segments exist
    core_seg_infos = [s for s in seg_infos if s["period"] is None or int(s["period"]) < 120]
    span_segs = core_seg_infos if len(core_seg_infos) >= 2 else seg_infos

    if len(span_segs) >= 2:
        min_end_idx = int(min(s["end_idx"] for s in span_segs))
        max_end_idx = int(max(s["end_idx"] for s in span_segs))
        ma_end_span_bars = int(max_end_idx - min_end_idx)
    elif len(span_segs) == 1:
        min_end_idx = int(span_segs[0]["end_idx"])
        max_end_idx = min_end_idx
        ma_end_span_bars = 0
    else:
        min_end_idx = t_ref_idx
        max_end_idx = t_ref_idx
        ma_end_span_bars = 0

    max_allowed_span_bars = int(max(4, round(0.25 * float(fms_resolved[0]))))

    # 2. Construct deterministic 3-rank candidate recommendation table
    fm_end_idx = t_ref_idx
    rank1_idx = fm_end_idx
    for cand in range(fm_end_idx, max(6, fm_end_idx - 3) - 1, -1):
        if _is_pullback_inflection(cache, cand, s_i, fms_resolved[0]):
            rank1_idx = cand
            break

    def _make_cand(rank: int, role_tag: str, b_idx: int, note_cn: str) -> AnchorCandidate:
        idx_c = min(max(0, int(b_idx)), n - 1)
        ots = int(cache.open_ts[idx_c])
        cts = int(cache.close_ts[idx_c])
        return AnchorCandidate(
            rank=rank,
            role_tag=role_tag,
            bar_idx=idx_c,
            open_ts=ots,
            close_ts=cts,
            time_str=_format_wall_ts_str(ots),
            note_cn=note_cn,
        )

    candidates: tuple[AnchorCandidate, ...] = (
        _make_cand(
            1,
            "primary_fast_mid_pullback_end",
            rank1_idx,
            f"首选：快/中线末端[{max(0, fm_end_idx - 3)}..{fm_end_idx}]拐点/末端锚点（fms={fms_resolved}）",
        ),
        _make_cand(
            2,
            "secondary_common_overlap_min_end",
            min_end_idx,
            "次选：各非空均线段公共交叠右端 min(end_idx)",
        ),
        _make_cand(
            3,
            "tertiary_slow_ma_tail_warning",
            max_end_idx,
            "末选：最右均线段尾端 max(end_idx) [慢线拖尾/可能已走透]",
        ),
    )

    # 3. Explicit --anchor-override path bypasses ambiguity halt cleanly
    if anchor_override is not None:
        ov_idx: int
        if isinstance(anchor_override, (int, np.integer)) and 0 <= int(anchor_override) < n:
            ov_idx = int(anchor_override)
        elif isinstance(anchor_override, str) and anchor_override.strip().isdigit():
            iv = int(anchor_override.strip())
            if 0 <= iv < n:
                ov_idx = iv
            else:
                ov_ts = _parse_epoch_ts(iv, is_mt4=is_mt4)
                if ov_ts is None:
                    raise ValueError(f"Invalid anchor_override={anchor_override!r}")
                ov_idx = _ts_to_idx(ov_ts)
        else:
            ov_ts = _parse_epoch_ts(anchor_override, is_mt4=is_mt4)
            if ov_ts is None:
                raise ValueError(f"Invalid anchor_override={anchor_override!r}")
            ov_idx = _ts_to_idx(ov_ts)
        return AnchorAuditResult(
            sample_id=sample_id,
            passed=True,
            fms=fms_resolved,
            confirmed_idx=ov_idx,
            confirmed_open_ts=int(cache.open_ts[ov_idx]),
            confirmed_close_ts=int(cache.close_ts[ov_idx]),
            anchor_mode="anchor_override",
            anchor_shift_bars=0,
            ma_end_span_bars=ma_end_span_bars,
            max_allowed_span_bars=max_allowed_span_bars,
            trigger_reasons=(),
            candidates=candidates,
            triage_role=triage_role,
        )

    # 4. Strict 3-condition ambiguity audit
    reasons: list[str] = []
    idx_star: int | None = None
    anchor_mode = "unconfirmed"
    anchor_shift = 0

    if explicit_ts is None:
        reasons.append("missing_explicit_entry_time")
        aligned = align_anchor_t_star(clean, cache, s_i, fms_resolved, is_mt4=is_mt4)
        if aligned is not None:
            _, _, anchor_mode, anchor_shift = aligned
    else:
        t0 = _ts_to_idx(explicit_ts)
        if bool(clean.get("exact_signal_anchor")):
            idx_star = t0
            anchor_shift = 0
            anchor_mode = f"tier1_{explicit_key}_exact"
        else:
            best_i: int | None = None
            best_dist = 999
            for cand in range(max(6, t0 - 3), min(n - 1, t0 + 2) + 1):
                if _is_pullback_inflection(cache, cand, s_i, fms_resolved[0]):
                    dist = abs(cand - t0)
                    if dist < best_dist:
                        best_dist = dist
                        best_i = cand
            if best_i is not None:
                idx_star = best_i
                anchor_shift = int(best_i - t0)
                anchor_mode = f"tier1_{explicit_key}_inflection"
            else:
                idx_star = t0
                anchor_shift = 0
                anchor_mode = f"tier1_{explicit_key}_exact"

    raw_shift_meta = clean.get("anchor_shift_bars")
    if raw_shift_meta is not None:
        try:
            rs_i = int(raw_shift_meta)
            if abs(rs_i) > abs(anchor_shift):
                anchor_shift = rs_i
        except (TypeError, ValueError):
            pass

    if len(seg_infos) >= 2 and ma_end_span_bars > max_allowed_span_bars:
        reasons.append("ma_segment_end_span_exceeded")

    if abs(int(anchor_shift)) > 3:
        reasons.append("auto_inflection_shift_gt_3")

    if reasons:
        audit_res = AnchorAuditResult(
            sample_id=sample_id,
            passed=False,
            fms=fms_resolved,
            confirmed_idx=None,
            confirmed_open_ts=None,
            confirmed_close_ts=None,
            anchor_mode=anchor_mode,
            anchor_shift_bars=int(anchor_shift),
            ma_end_span_bars=ma_end_span_bars,
            max_allowed_span_bars=max_allowed_span_bars,
            trigger_reasons=tuple(reasons),
            candidates=candidates,
            triage_role=triage_role,
        )
        cand_lines = "; ".join(
            f"#{c.rank} {c.time_str} (idx={c.bar_idx}, {c.note_cn})" for c in candidates
        )
        raise AnchorConfirmationRequiredError(
            f"Anchor confirmation required for sample '{sample_id}' "
            f"(reasons={reasons}, span={ma_end_span_bars} > max={max_allowed_span_bars}, "
            f"shift={anchor_shift}). Candidates: {cand_lines}",
            sample_id=sample_id,
            audit_result=audit_res,
            candidates=candidates,
            reasons=tuple(reasons),
        )

    assert idx_star is not None
    return AnchorAuditResult(
        sample_id=sample_id,
        passed=True,
        fms=fms_resolved,
        confirmed_idx=int(idx_star),
        confirmed_open_ts=int(cache.open_ts[idx_star]),
        confirmed_close_ts=int(cache.close_ts[idx_star]),
        anchor_mode=anchor_mode,
        anchor_shift_bars=int(anchor_shift),
        ma_end_span_bars=ma_end_span_bars,
        max_allowed_span_bars=max_allowed_span_bars,
        trigger_reasons=(),
        candidates=candidates,
        triage_role=triage_role,
    )
