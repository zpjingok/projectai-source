"""Unified reader for the single canonical Tianqin Pro Parquet archive (`market-data/tq-pro-archive/`).

Design guarantees:
1. Single source of truth on disk: reads futures weighted indices (`futures_index`),
   specific futures contracts (`futures_contracts`), main continuous (`futures_main_cont`),
   and spot indices (`spot_indices`) directly from `market-data/tq-pro-archive/`.
2. Unified equal-trading-minute `session_bars` for 10m / 15m / 30m / 60m / 120m / 240m across
   all symbols (both indices and specific contracts), sharing the exact same bucketing rule
   (`session_bars_core.py`) as offline `pro_daily_sync.py` and intraday `live_collector.py`.
3. Anti-contamination intraday live merge: for 10m/15m/30m/60m/120m/240m, never merges legacy
   native-clock live JSONs; if the live file lacks `tq_pro_session_bars_from_1m`, automatically
   synthesizes aligned session bars on the fly from live `1m.json`.
4. Tail-slice fast path for large `1m`/`3m`/`5m` Parquets (~900k rows -> <50ms load).
"""
from __future__ import annotations

import json
import re
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SHANGHAI_OFFSET_SEC = 8 * 3600
SHANGHAI_TZ = timezone(timedelta(hours=8))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
if str(TIANQIN_DIR) not in sys.path:
    sys.path.insert(0, str(TIANQIN_DIR))

from session_bars_core import (
    SESSION_BAR_TF_TO_MIN,
    aggregate_df_to_session_bars,
    aggregate_live_1m_bars_to_session_bars,
)

PRO_ARCHIVE_REL = Path("market-data") / "tq-pro-archive"
SESSION_TFS = set(SESSION_BAR_TF_TO_MIN.keys())  # {"10m", "15m", "30m", "60m", "120m", "240m"}
SESSION_ALIAS_MAP = {"s30m": "30m", "s60m": "60m", "s120m": "120m", "s240m": "240m"}
BASE_PRO_TFS = ("1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")

# Core product Chinese names fallback (for symbols beyond index_scope.json)
PRODUCT_CN_NAMES: dict[str, str] = {
    "CFFEX.IM": "中证1000股指",
    "CFFEX.IF": "沪深300股指",
    "CFFEX.IC": "中证500股指",
    "CFFEX.IH": "上证50股指",
    "CZCE.OI": "菜籽油",
    "CZCE.SA": "纯碱",
    "CZCE.SH": "烧碱",
    "CZCE.FG": "玻璃",
    "CZCE.MA": "甲醇",
    "CZCE.TA": "PTA",
    "CZCE.SR": "白糖",
    "CZCE.CF": "棉花",
    "CZCE.RM": "菜粕",
    "CZCE.PX": "对二甲苯",
    "DCE.p": "棕榈油",
    "DCE.jm": "焦煤",
    "DCE.lh": "生猪",
    "DCE.m": "豆粕",
    "DCE.y": "豆油",
    "DCE.i": "铁矿石",
    "DCE.c": "玉米",
    "DCE.eg": "乙二醇",
    "DCE.eb": "苯乙烯",
    "DCE.jd": "鸡蛋",
    "DCE.v": "PVC",
    "DCE.pp": "聚丙烯",
    "DCE.l": "塑料",
    "GFEX.lc": "碳酸锂",
    "GFEX.si": "工业硅",
    "INE.sc": "原油",
    "INE.ec": "集运欧线",
    "SHFE.au": "沪金",
    "SHFE.ag": "沪银",
    "SHFE.ao": "氧化铝",
    "SHFE.br": "丁二烯橡胶",
    "SHFE.ni": "沪镍",
    "SHFE.ru": "天然橡胶",
    "SHFE.sn": "沪锡",
    "SHFE.sp": "纸浆",
    "SHFE.cu": "沪铜",
    "SHFE.al": "沪铝",
    "SHFE.zn": "沪锌",
    "SHFE.rb": "螺纹钢",
    "SHFE.hc": "热卷",
    "SHFE.fu": "燃料油",
    "SHFE.bu": "沥青",
    "SHFE.ss": "不锈钢",
    "SSE.000852": "中证1000指数",
    "SSE.000300": "沪深300指数",
    "SSE.000905": "中证500指数",
    "SSE.000016": "上证50指数",
    "SZSE.399006": "创业板指",
}

# Weighted indices kept visible in Workbench even outside index_scope.json (read-only from tq-pro-archive)
EXTRA_VISIBLE_WEIGHTED_INDICES: set[str] = {
    "KQ.i@CZCE.CF",
}

_CATALOG_LOCK = threading.RLock()
_CATALOG_CACHE: dict[str, tuple[tuple[Any, ...], list[dict[str, Any]]]] = {}


def pro_archive_root(project: Path) -> Path:
    return Path(project) / PRO_ARCHIVE_REL


def has_pro_archive(project: Path) -> bool:
    root = pro_archive_root(project)
    return (root / "raw_tq" / "futures_index").is_dir()


def canonical_pro_tf(frequency: str) -> str:
    f = str(frequency or "").strip()
    return SESSION_ALIAS_MAP.get(f.lower(), f)


def _safe_dir_name(symbol: str) -> str:
    return symbol.replace("KQ.i@", "").replace("KQ.m@", "").replace(".", "_")


def _split_contract_dir(contract_symbol: str) -> tuple[str, str] | None:
    """Parse 'DCE.p2701' -> ('DCE_p', 'DCE_p2701')."""
    if "." not in contract_symbol or contract_symbol.startswith("KQ."):
        return None
    exch, code = contract_symbol.split(".", 1)
    if exch not in ("CZCE", "DCE", "SHFE", "INE", "CFFEX", "GFEX"):
        return None
    m = re.match(r"^([A-Za-z]+)(\d{3,4})$", code)
    if not m:
        return None
    prod = m.group(1)
    return f"{exch}_{prod}", f"{exch}_{code}"


def _resolve_contract_subdir(base_prod_dir: Path, contract_dir_name: str) -> Path | None:
    """Resolve direct contract dir or latest decade-disambiguated dir (e.g. CZCE_OI701__2026)."""
    direct = base_prod_dir / contract_dir_name
    if direct.is_dir():
        return direct
    if not base_prod_dir.is_dir():
        return None
    cands = sorted(
        d for d in base_prod_dir.iterdir()
        if d.is_dir() and (d.name == contract_dir_name or d.name.startswith(f"{contract_dir_name}__"))
    )
    return cands[-1] if cands else None


def resolve_pro_archive_source(
    project: Path,
    symbol: str,
    frequency: str,
) -> dict[str, Any] | None:
    """Resolve the exact Parquet file & build mode for a Tianqin symbol under tq-pro-archive.

    Returns dict with keys:
      - `path`: Path to the Parquet file to read
      - `series_kind`: 'weighted_index' | 'futures_contract' | 'main_continuous' | 'market_index'
      - `mode`: 'session_bar_parquet' | 'raw_parquet' | 'synth_session_from_1m' | 'synth_session_from_5m' | 'synth_3m_from_1m'
      - `canonical_tf`: canonical timeframe string
    Returns None if symbol/frequency is not present in tq-pro-archive.
    """
    root = pro_archive_root(project)
    if not root.is_dir():
        return None

    sym = symbol.strip()
    tf = canonical_pro_tf(frequency)

    # 1. Futures weighted index: KQ.i@EXCH.PROD
    if sym.startswith("KQ.i@"):
        s_dir = _safe_dir_name(sym)
        raw_dir = root / "raw_tq" / "futures_index" / s_dir
        sb_dir = root / "session_bars" / "futures_index" / s_dir
        if not raw_dir.is_dir():
            return None
        if tf in SESSION_TFS:
            sb_file = sb_dir / f"{tf}.parquet"
            if sb_file.is_file():
                return {"path": sb_file, "series_kind": "weighted_index", "mode": "session_bar_parquet", "canonical_tf": tf}
            f1m = raw_dir / "1m.parquet"
            if f1m.is_file():
                return {"path": f1m, "series_kind": "weighted_index", "mode": "synth_session_from_1m", "canonical_tf": tf}
            f5m = raw_dir / "5m.parquet"
            if f5m.is_file():
                return {"path": f5m, "series_kind": "weighted_index", "mode": "synth_session_from_5m", "canonical_tf": tf}
        raw_file = raw_dir / f"{tf}.parquet"
        if raw_file.is_file():
            return {"path": raw_file, "series_kind": "weighted_index", "mode": "raw_parquet", "canonical_tf": tf}
        if tf == "3m" and (raw_dir / "1m.parquet").is_file():
            return {"path": raw_dir / "1m.parquet", "series_kind": "weighted_index", "mode": "synth_3m_from_1m", "canonical_tf": tf}
        return None

    # 2. Futures main continuous: KQ.m@EXCH.PROD
    if sym.startswith("KQ.m@"):
        s_dir = _safe_dir_name(sym)
        raw_dir = root / "raw_tq" / "futures_main_cont" / s_dir
        if not raw_dir.is_dir():
            return None
        if tf in SESSION_TFS and (raw_dir / "5m.parquet").is_file():
            return {"path": raw_dir / "5m.parquet", "series_kind": "main_continuous", "mode": "synth_session_from_5m", "canonical_tf": tf}
        raw_file = raw_dir / f"{tf}.parquet"
        if raw_file.is_file():
            return {"path": raw_file, "series_kind": "main_continuous", "mode": "raw_parquet", "canonical_tf": tf}
        return None

    # 3. Specific futures contract: e.g. DCE.p2701, CZCE.OI701, DCE.lh2703
    parsed = _split_contract_dir(sym)
    if parsed is not None:
        prod_dir_name, c_dir_name = parsed
        raw_c_dir = _resolve_contract_subdir(root / "raw_tq" / "futures_contracts" / prod_dir_name, c_dir_name)
        sb_c_dir = _resolve_contract_subdir(root / "session_bars" / "futures_contracts" / prod_dir_name, c_dir_name)
        if raw_c_dir is None:
            return None
        if tf in SESSION_TFS:
            if sb_c_dir is not None and (sb_c_dir / f"{tf}.parquet").is_file():
                return {"path": sb_c_dir / f"{tf}.parquet", "series_kind": "futures_contract", "mode": "session_bar_parquet", "canonical_tf": tf}
            if (raw_c_dir / "1m.parquet").is_file():
                return {"path": raw_c_dir / "1m.parquet", "series_kind": "futures_contract", "mode": "synth_session_from_1m", "canonical_tf": tf}
            if (raw_c_dir / "5m.parquet").is_file():
                return {"path": raw_c_dir / "5m.parquet", "series_kind": "futures_contract", "mode": "synth_session_from_5m", "canonical_tf": tf}
        raw_file = raw_c_dir / f"{tf}.parquet"
        if raw_file.is_file():
            return {"path": raw_file, "series_kind": "futures_contract", "mode": "raw_parquet", "canonical_tf": tf}
        if tf == "3m" and (raw_c_dir / "1m.parquet").is_file():
            return {"path": raw_c_dir / "1m.parquet", "series_kind": "futures_contract", "mode": "synth_3m_from_1m", "canonical_tf": tf}
        return None

    # 4. Spot market indices (e.g. SSE.000852)
    if sym.startswith(("SSE.", "SZSE.")):
        s_dir = _safe_dir_name(sym)
        raw_dir = root / "raw_tq" / "spot_indices" / s_dir
        if raw_dir.is_dir():
            if tf in SESSION_TFS and (raw_dir / "1m.parquet").is_file():
                return {"path": raw_dir / "1m.parquet", "series_kind": "market_index", "mode": "synth_session_from_1m", "canonical_tf": tf}
            raw_file = raw_dir / f"{tf}.parquet"
            if raw_file.is_file():
                return {"path": raw_file, "series_kind": "market_index", "mode": "raw_parquet", "canonical_tf": tf}
            if tf == "3m" and (raw_dir / "1m.parquet").is_file():
                return {"path": raw_dir / "1m.parquet", "series_kind": "market_index", "mode": "synth_3m_from_1m", "canonical_tf": tf}
    return None


def _df_to_chart_rows(df: pd.DataFrame, *, is_session_bar: bool, source_label: str) -> list[dict[str, Any]]:
    """Fast vectorized conversion of archive Parquet DataFrame to Workbench normalized bar dicts."""
    if df is None or df.empty:
        return []
    if is_session_bar and "open_ts" in df.columns:
        utc_secs = df["open_ts"].to_numpy(dtype=np.int64)
        close_secs = df["close_ts"].to_numpy(dtype=np.int64) if "close_ts" in df.columns else None
        bar_mins = df["bar_minutes"].to_numpy(dtype=np.int32) if "bar_minutes" in df.columns else None
    else:
        dt_raw = df["datetime"].to_numpy(dtype=np.int64)
        if dt_raw.size > 0 and abs(int(dt_raw[0])) >= 10**15:
            utc_secs = dt_raw // 1_000_000_000
        elif dt_raw.size > 0 and abs(int(dt_raw[0])) >= 10**12:
            utc_secs = dt_raw // 1_000_000
        else:
            utc_secs = dt_raw
        close_secs = None
        bar_mins = None

    opens = df["open"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    closes = df["close"].to_numpy(dtype=np.float64)
    vols = df["volume"].to_numpy(dtype=np.float64) if "volume" in df.columns else np.zeros(len(df), dtype=np.float64)
    if "close_oi" in df.columns:
        ois = df["close_oi"].to_numpy(dtype=np.float64)
    elif "open_oi" in df.columns:
        ois = df["open_oi"].to_numpy(dtype=np.float64)
    else:
        ois = np.zeros(len(df), dtype=np.float64)

    # Filter NaN/invalid OHLC fast
    valid = (
        np.isfinite(opens) & np.isfinite(highs) & np.isfinite(lows) & np.isfinite(closes)
        & (highs >= np.maximum(opens, closes)) & (lows <= np.minimum(opens, closes)) & (lows <= highs)
    )
    if not np.all(valid):
        utc_secs = utc_secs[valid]
        opens, highs, lows, closes, vols, ois = opens[valid], highs[valid], lows[valid], closes[valid], vols[valid], ois[valid]
        if close_secs is not None:
            close_secs = close_secs[valid]
        if bar_mins is not None:
            bar_mins = bar_mins[valid]

    wall_times = utc_secs + SHANGHAI_OFFSET_SEC
    agg_policy = "tq_pro_session_bars_from_1m" if is_session_bar else "tq_pro_native_parquet"
    rows: list[dict[str, Any]] = []
    n = int(utc_secs.size)
    for i in range(n):
        u = int(utc_secs[i])
        wt = int(wall_times[i])
        src_time = datetime.fromtimestamp(u, timezone.utc).astimezone(SHANGHAI_TZ).isoformat(timespec="seconds")
        rec: dict[str, Any] = {
            "time": wt,
            "source_time": src_time,
            "timestamp_ns": str(u * 1_000_000_000),
            "open": float(opens[i]),
            "high": float(highs[i]),
            "low": float(lows[i]),
            "close": float(closes[i]),
            "volume": float(vols[i]) if np.isfinite(vols[i]) else 0.0,
            "open_interest": float(ois[i]) if np.isfinite(ois[i]) else 0.0,
            "is_complete": True,
            "gap_before": False,
            "row_source": source_label,
            "origin": source_label,
            "aggregation_policy": agg_policy,
        }
        if close_secs is not None:
            c_u = int(close_secs[i])
            rec["bar_start"] = src_time
            rec["bar_end"] = datetime.fromtimestamp(c_u, timezone.utc).astimezone(SHANGHAI_TZ).isoformat(timespec="seconds")
        if bar_mins is not None:
            rec["components_count"] = int(bar_mins[i])
            rec["bar_minutes"] = int(bar_mins[i])
        rows.append(rec)
    return rows


def load_pro_archive_rows(
    project: Path,
    symbol: str,
    frequency: str,
    *,
    tail: int | None = None,
    around: int | None = None,
    warmup_bars: int = 650,
) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """Load historical bars directly from `tq-pro-archive` with fast tail/around slicing."""
    resolved = resolve_pro_archive_source(project, symbol, frequency)
    if resolved is None:
        return None

    path: Path = resolved["path"]
    mode: str = resolved["mode"]
    tf: str = resolved["canonical_tf"]

    df = pd.read_parquet(path)
    if df.empty:
        return [], resolved

    if mode == "synth_session_from_1m":
        n_min = SESSION_BAR_TF_TO_MIN[tf]
        df = aggregate_df_to_session_bars(df, n_min, sub_minutes=1)
        is_sb = True
    elif mode == "synth_session_from_5m":
        n_min = SESSION_BAR_TF_TO_MIN[tf]
        df = aggregate_df_to_session_bars(df, n_min, sub_minutes=5)
        is_sb = True
    elif mode == "synth_3m_from_1m":
        df = aggregate_df_to_session_bars(df, 3, sub_minutes=1)
        is_sb = True
    elif mode == "session_bar_parquet":
        is_sb = True
    else:
        is_sb = False

    # Fast pre-slice before Python dict conversion for massive 1m/3m/5m archives
    if around is not None and len(df) > 4000:
        around_utc = int(around) - SHANGHAI_OFFSET_SEC
        if is_sb and "open_ts" in df.columns:
            secs = df["open_ts"].to_numpy(dtype=np.int64)
        else:
            raw = df["datetime"].to_numpy(dtype=np.int64)
            secs = raw // 1_000_000_000 if abs(int(raw[0])) >= 10**15 else raw
        pos = int(np.searchsorted(secs, around_utc, side="left"))
        lo = max(0, pos - (800 + warmup_bars))
        hi = min(len(df), pos + 1700)
        df = df.iloc[lo:hi].reset_index(drop=True)
    elif tail is not None and len(df) > (tail + warmup_bars + 200):
        df = df.iloc[-(tail + warmup_bars + 100):].reset_index(drop=True)

    rows = _df_to_chart_rows(df, is_session_bar=is_sb, source_label="TianqinPro")
    return rows, resolved


def load_live_bars_unified(project: Path, symbol: str, frequency: str) -> tuple[list[dict[str, Any]], list[Path]]:
    """Load intraday live bars aligned strictly with `tq-pro-archive` cutting semantics.

    For 10m/15m/30m/60m/120m/240m:
      - Accepts `<tf>.json` ONLY when `aggregation_policy == 'tq_pro_session_bars_from_1m'`.
      - Otherwise synthesizes aligned session bars on the fly from live `1m.json` so legacy
        native-clock live JSONs can never contaminate equal-minute session bars.
    """
    tf = canonical_pro_tf(frequency)
    bars_dir = Path(project) / "runtime" / "state" / "tianqin-live-market" / "bars" / symbol
    direct_file = bars_dir / f"{tf}.json"
    f1m = bars_dir / "1m.json"

    if tf in SESSION_TFS:
        if direct_file.is_file():
            try:
                payload = json.loads(direct_file.read_text(encoding="utf-8-sig"))
                if payload.get("aggregation_policy") == "tq_pro_session_bars_from_1m":
                    return list(payload.get("bars") or []), [direct_file]
            except Exception:
                pass
        if f1m.is_file():
            try:
                payload_1m = json.loads(f1m.read_text(encoding="utf-8-sig"))
                raw_1m = payload_1m.get("bars") or []
                is_1m_closed = bool(payload_1m.get("is_tail_complete", False))
                synth = aggregate_live_1m_bars_to_session_bars(
                    raw_1m,
                    SESSION_BAR_TF_TO_MIN[tf],
                    drop_leading_partial_day=True,
                    tail_day_closed_hint=is_1m_closed,
                )
                return synth, [f1m]
            except Exception:
                return [], []
        return [], []

    if direct_file.is_file():
        try:
            payload = json.loads(direct_file.read_text(encoding="utf-8-sig"))
            return list(payload.get("bars") or []), [direct_file]
        except Exception:
            return [], []
    return [], []


def live_dependency_paths_unified(project: Path, symbol: str, frequency: str) -> set[Path]:
    tf = canonical_pro_tf(frequency)
    bars_dir = Path(project) / "runtime" / "state" / "tianqin-live-market" / "bars" / symbol
    deps: set[Path] = set()
    f_direct = bars_dir / f"{tf}.json"
    if f_direct.is_file():
        deps.add(f_direct)
    if tf in SESSION_TFS:
        f1m = bars_dir / "1m.json"
        if f1m.is_file():
            deps.add(f1m)
    return deps


def _stat_sig(path: Path) -> tuple[str, int | None, int | None]:
    try:
        st = path.stat()
        return (str(path), st.st_size, st.st_mtime_ns)
    except OSError:
        return (str(path), None, None)


def _format_contract_name(sym: str, scope_names: dict[str, str]) -> str:
    if sym in scope_names:
        return scope_names[sym]
    if sym.startswith("KQ.i@"):
        base = sym.replace("KQ.i@", "")
        cn = PRODUCT_CN_NAMES.get(base, base)
        return f"{cn}加权指数"
    if sym.startswith("KQ.m@"):
        base = sym.replace("KQ.m@", "")
        cn = PRODUCT_CN_NAMES.get(base, base)
        return f"{cn}主力连续"
    parsed = _split_contract_dir(sym)
    if parsed:
        exch_prod, _ = parsed
        exch, prod = exch_prod.split("_", 1)
        code = sym.split(".", 1)[1]
        cn = PRODUCT_CN_NAMES.get(f"{exch}.{prod}", prod.upper())
        return f"{cn} {code.upper()}"
    return PRODUCT_CN_NAMES.get(sym, sym)


def pro_archive_contracts(project: Path) -> list[dict[str, Any]]:
    """Build fast, cached contract catalog directly from `market-data/tq-pro-archive/`."""
    root = pro_archive_root(project)
    if not has_pro_archive(project):
        return []

    p0_path = root / "manifests" / "p0_earliest_manifest.json"
    sync_path = root / "manifests" / "pro_daily_sync_manifest.json"
    scope_path = Path(project) / "data-collection-route" / "tianqin" / "index_scope.json"
    sig = (_stat_sig(p0_path), _stat_sig(sync_path), _stat_sig(scope_path))
    cache_key = str(root.resolve())
    with _CATALOG_LOCK:
        hit = _CATALOG_CACHE.get(cache_key)
        if hit and hit[0] == sig:
            return [dict(item) for item in hit[1]]

    scope_names: dict[str, str] = {}
    scope_contracts: set[str] = set()
    allowed_scope_syms: set[str] = set()
    if scope_path.is_file():
        try:
            sc = json.loads(scope_path.read_text(encoding="utf-8-sig"))
            for p in sc.get("products", []):
                sym_p = str(p.get("symbol") or "").strip()
                if not sym_p:
                    continue
                scope_names[sym_p] = p.get("name") or sym_p
                if p.get("series_kind") == "futures_contract":
                    # Keep archived specific contracts visible in Workbench even when collection is stopped (enabled: false).
                    scope_contracts.add(sym_p)
                if p.get("enabled", True):
                    allowed_scope_syms.add(sym_p)
        except Exception:
            pass

    sync_data = {}
    if sync_path.is_file():
        try:
            sync_data = json.loads(sync_path.read_text(encoding="utf-8"))
        except Exception:
            sync_data = {}

    p0_data = {}
    if p0_path.is_file():
        try:
            p0_data = json.loads(p0_path.read_text(encoding="utf-8"))
        except Exception:
            p0_data = {}

    items: list[dict[str, Any]] = []
    seen_syms: set[str] = set()

    def _build_item(sym: str, series_kind: str, available_tfs: list[str], last_str: str | None = None, oi_sem: str | None = None) -> dict[str, Any]:
        period_status = {tf: "available" for tf in available_tfs}
        period_meta = {
            tf: {
                "native": tf not in SESSION_TFS,
                "aggregation_policy": "tq_pro_session_bars_from_1m" if tf in SESSION_TFS else "tq_pro_native_parquet",
                "series_kind": series_kind,
            }
            for tf in available_tfs
        }
        entry: dict[str, Any] = {
            "id": f"tianqin:{sym}",
            "symbol": sym,
            "name": _format_contract_name(sym, scope_names),
            "source": "Tianqin",
            "time_basis": "Asia/Shanghai",
            "timeframes": list(available_tfs),
            "first": None,
            "last": last_str,
            "status": "available",
            "versions": ["tq-pro-archive"],
            "series_kind": series_kind,
            "aggregation_policy": "tq_pro_session_bars_from_1m",
            "review_flags": [],
            "period_status": period_status,
            "period_metadata": period_meta,
        }
        if oi_sem:
            entry["open_interest_semantics"] = oi_sem
        return entry

    # 1. Futures weighted indices (all directories under raw_tq/futures_index)
    idx_root = root / "raw_tq" / "futures_index"
    core17 = set(p0_data.get("existing_17_symbols") or [])
    sync_idx = sync_data.get("futures_index") or {}
    for d in sorted(idx_root.iterdir()):
        if not d.is_dir() or "_" not in d.name:
            continue
        exch, prod = d.name.split("_", 1)
        sym = f"KQ.i@{exch}.{prod}"
        if allowed_scope_syms and sym not in allowed_scope_syms and sym not in EXTRA_VISIBLE_WEIGHTED_INDICES:
            continue
        has_1m = (d / "1m.parquet").is_file()
        has_5m = (d / "5m.parquet").is_file()
        tfs = []
        for tf in BASE_PRO_TFS:
            if tf in SESSION_TFS:
                if (root / "session_bars" / "futures_index" / d.name / f"{tf}.parquet").is_file() or has_1m or has_5m:
                    tfs.append(tf)
            elif (d / f"{tf}.parquet").is_file() or (tf == "3m" and has_1m):
                tfs.append(tf)
        if not tfs:
            continue
        last_str = (sync_idx.get(sym) or {}).get("last_1m")
        it = _build_item(sym, "weighted_index", tfs, last_str=last_str)
        it["is_core17"] = sym in core17
        items.append(it)
        seen_syms.add(sym)

    # 2. Specific futures contracts: show all archived contracts declared in index_scope.json
    #    (including contracts with enabled=false whose collection was stopped, without resuming downloads).
    sync_contracts = sync_data.get("futures_contracts") or {}
    candidate_contracts: set[str] = set(scope_contracts)
    if not allowed_scope_syms:
        active_main_vals = set((sync_data.get("active_main_contracts") or {}).values())
        candidate_contracts |= set(sync_contracts.keys()) | active_main_vals

    contracts_root = root / "raw_tq" / "futures_contracts"

    for c_sym in sorted(candidate_contracts):
        if c_sym in seen_syms:
            continue
        parsed = _split_contract_dir(c_sym)
        if not parsed:
            continue
        prod_dir_name, c_dir_name = parsed
        raw_c_dir = _resolve_contract_subdir(contracts_root / prod_dir_name, c_dir_name)
        sb_c_dir = _resolve_contract_subdir(root / "session_bars" / "futures_contracts" / prod_dir_name, c_dir_name)
        if raw_c_dir is None:
            continue
        has_1m = (raw_c_dir / "1m.parquet").is_file()
        has_5m = (raw_c_dir / "5m.parquet").is_file()
        tfs = []
        for tf in BASE_PRO_TFS:
            if tf in SESSION_TFS:
                if (sb_c_dir is not None and (sb_c_dir / f"{tf}.parquet").is_file()) or has_1m or has_5m:
                    tfs.append(tf)
            elif (raw_c_dir / f"{tf}.parquet").is_file() or (tf == "3m" and has_1m):
                tfs.append(tf)
        if not tfs:
            continue
        last_str = (sync_contracts.get(c_sym) or {}).get("last_bar")
        items.append(_build_item(c_sym, "futures_contract", tfs, last_str=last_str))
        seen_syms.add(c_sym)

    # 3. Spot indices (only enabled base ones from index_scope.json, e.g. SSE.000852)
    spot_root = root / "raw_tq" / "spot_indices"
    if spot_root.is_dir():
        for d in sorted(spot_root.iterdir()):
            if not d.is_dir() or "_" not in d.name:
                continue
            exch, code = d.name.split("_", 1)
            sym = f"{exch}.{code}"
            if sym in seen_syms or (allowed_scope_syms and sym not in allowed_scope_syms):
                continue
            has_1m = (d / "1m.parquet").is_file()
            tfs = [tf for tf in BASE_PRO_TFS if (d / f"{tf}.parquet").is_file() or ((tf in SESSION_TFS or tf == "3m") and has_1m)]
            if not tfs:
                continue
            items.append(_build_item(sym, "market_index", tfs, oi_sem="not_applicable"))
            seen_syms.add(sym)

    with _CATALOG_LOCK:
        _CATALOG_CACHE[cache_key] = (sig, [dict(x) for x in items])
    return items
