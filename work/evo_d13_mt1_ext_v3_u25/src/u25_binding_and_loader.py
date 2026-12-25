"""U25 binding, CZCE __2016 generation-routed loader, and strict PRE20/T5 firewall for WO-2 S0.5.

Strictly reuses verified V2.3 closed-form kernels from work/evo_d13_mt1_ext_v3_r2/src/ (read-only)
without modifying a single byte of r2, CORE_V1, or runs/evolution_ledger.jsonl.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

import numpy as np
import pyarrow.parquet as pq

CARD_ROOT: Path = Path(__file__).resolve().parent.parent
REPO_ROOT: Path = CARD_ROOT.parent.parent
R2_ROOT: Path = REPO_ROOT / "work" / "evo_d13_mt1_ext_v3_r2"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (  # noqa: E402
    DOMESTIC_DERIVED_SESSION_TFS_6,
    DOMESTIC_TFS_8,
    DOMESTIC_WALLCLOCK_DEPRECATED_TFS,
    ETA_MAX_DEFAULT,
    FORBID_55_PAIR_PARQUET_MATERIALIZATION,
    FORBID_FIXED_TF_PAIR_MATERIALIZATION,
    FORBIDDEN_SYMBOLS_T5,
    MA_PERIODS_11,
    MAX_SCHEDULED_CLOSURE_SEC,
    ORIGIN_CANONICAL_SESSION_FROM_5M,
    ORIGIN_NATIVE_1D,
    ORIGIN_NATIVE_5M,
    PRE20_CUTOFF_TS,
    PRICE_SCALE,
    SHANGHAI_UTC_OFFSET_SEC,
    TIMEFRAME_ORIGINS,
    TIMEFRAME_SECONDS,
    TQ_CONTRACTS_ROOT_REL,
    TQ_CONT_QUOTES_ROOT_REL,
    UPSTREAM_READONLY_SHA256,
    enforce_pre20_cutoff,
    sha256_file,
    validate_column_names,
)
from work.evo_d13_mt1_ext_v3_r2.src.canonical_session_aggregator import (  # noqa: E402
    aggregate_5m_to_canonical_session_bars,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_stream_loader import (  # noqa: E402
    ObsBlockStream,
    build_obs_block_stream,
)

WORK_ORDER_ID: str = "WO-2-S05-S1-20261225"
VERSION: str = "V2.3-U25"
BASE_SPEC_VERSION: str = "V2.3"
PREDECESSOR_WORK_ORDER_ID: str = "D13-MT1-EXT-V3-02"
PREDECESSOR_COMMIT: str = "8480e49d"
WORK_DIR_REL: str = "work/evo_d13_mt1_ext_v3_u25"

HTF_ANCHOR_CACHE_TFS_7: Tuple[str, ...] = ("10m", "15m", "30m", "60m", "120m", "240m", "1d")
HTF_ANCHOR_CACHE_MAX_TOTAL_MB_U25: float = 260.0
HTF_ANCHOR_CACHE_MAX_TOTAL_BYTES_U25: int = int(HTF_ANCHOR_CACHE_MAX_TOTAL_MB_U25 * 1024 * 1024)
U25_MAX_RSS_MB: float = 1100.0

# Exact 25 domestic commodity symbols & verified PRE20 static statutory tick sizes from WO-1 Task B
U25_TICK_SIZES: Dict[str, float] = {
    "CZCE.AP": 1.0,
    "CZCE.CF": 5.0,
    "CZCE.FG": 1.0,
    "CZCE.MA": 1.0,
    "CZCE.OI": 1.0,
    "CZCE.RM": 1.0,
    "CZCE.SM": 2.0,
    "CZCE.SR": 1.0,
    "CZCE.TA": 2.0,
    "DCE.c": 1.0,
    "DCE.i": 0.5,
    "DCE.jd": 1.0,
    "DCE.jm": 0.5,
    "DCE.m": 1.0,
    "DCE.p": 2.0,
    "DCE.v": 5.0,
    "SHFE.ag": 1.0,
    "SHFE.al": 5.0,
    "SHFE.au": 0.05,
    "SHFE.cu": 10.0,
    "SHFE.hc": 1.0,
    "SHFE.ni": 10.0,
    "SHFE.rb": 1.0,
    "SHFE.ru": 5.0,
    "SHFE.sn": 10.0,
}
U25_SYMBOLS: Tuple[str, ...] = tuple(sorted(U25_TICK_SIZES.keys()))
U25_SYMBOLS_SET: FrozenSet[str] = frozenset(U25_SYMBOLS)

assert len(U25_SYMBOLS) == 25
assert U25_SYMBOLS_SET.isdisjoint(FORBIDDEN_SYMBOLS_T5), "T5 symbol leaked into U25!"


def resolve_pre20_contract_dir_u25(
    sym_contracts_root: Path, contract_id: str, dom_start_date: str
) -> Optional[Path]:
    """Resolve PRE20 contract directory with CZCE __YYYY generation routing (never loading >=2021 dirs)."""
    cid_dir = contract_id.replace(".", "_")
    dom_year = int(dom_start_date[:4]) if dom_start_date and len(dom_start_date) >= 4 else 2018
    gen_cands = sorted(sym_contracts_root.glob(f"{cid_dir}__*"))
    best_gen: Optional[Path] = None
    best_dist = 999
    for gc in gen_cands:
        if not gc.is_dir():
            continue
        m = re.search(r"__(\d{4})$", gc.name)
        if not m:
            continue
        gy = int(m.group(1))
        if gy <= 2020:
            dist = abs(gy - dom_year)
            if dist < best_dist:
                best_dist = dist
                best_gen = gc
    if best_gen is not None and ((best_gen / "5m.parquet").is_file() or (best_gen / "1d.parquet").is_file()):
        return best_gen

    plain = sym_contracts_root / cid_dir
    if plain.is_dir():
        return plain
    return None


def _count_pre20_parquet_u25(path: Path, tf: str) -> Tuple[int, Optional[int], Optional[int]]:
    if not path.is_file():
        return 0, None, None
    tbl = pq.read_table(path, columns=["datetime"])
    validate_column_names(tbl.schema.names, table_label=path.name)
    dts_ns = tbl["datetime"].to_numpy(zero_copy_only=False)
    if dts_ns.size == 0:
        return 0, None, None
    open_ts = (dts_ns // 1_000_000_000).astype(np.int64) + SHANGHAI_UTC_OFFSET_SEC
    close_offset = 54000 if tf == "1d" else TIMEFRAME_SECONDS[tf]
    close_ts = open_ts + close_offset
    mask, _ = enforce_pre20_cutoff(close_ts, mode="truncate", source_label=path.name)
    n_pre = int(np.sum(mask))
    if n_pre == 0:
        return 0, None, None
    return n_pre, int(np.min(open_ts[mask])), int(np.max(close_ts[mask]))


def probe_u25_pre20_sources(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    """Discover all 25 S_research symbols' PRE20 dominant contracts with CZCE __2016 generation routing."""
    repo_root = Path(repo_root).resolve()
    cn_futures: Dict[str, Any] = {}
    total_on_disk = 0
    total_with_5m = 0
    total_with_1d = 0
    generation_routed_contracts: List[Dict[str, str]] = []
    global_max_cts = 0

    for sym in U25_SYMBOLS:
        if sym in FORBIDDEN_SYMBOLS_T5:
            raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{sym}")
        sym_dir = sym.replace(".", "_")
        cq_path = repo_root / TQ_CONT_QUOTES_ROOT_REL / f"{sym_dir}.json"
        cq_rows = json.loads(cq_path.read_text(encoding="utf-8"))
        key_name = f"KQ.m@{sym}"

        pre20_dom_contracts: List[str] = []
        dom_first_date: Dict[str, str] = {}
        for row in cq_rows:
            d_str = str(row.get("date", ""))[:10]
            if d_str and d_str < "2020-01-01":
                cid = str(row.get(key_name, "")).strip()
                if cid and cid not in dom_first_date:
                    dom_first_date[cid] = d_str
                    pre20_dom_contracts.append(cid)

        fc_sym_root = repo_root / TQ_CONTRACTS_ROOT_REL / sym_dir
        contracts_on_disk: List[str] = []
        contracts_with_5m: List[str] = []
        contracts_with_1d: List[str] = []
        contract_dir_map: Dict[str, str] = {}
        tf_cov: Dict[str, int] = {tf: 0 for tf in DOMESTIC_TFS_8}

        for cid in pre20_dom_contracts:
            cdir = resolve_pre20_contract_dir_u25(fc_sym_root, cid, dom_first_date[cid])
            if cdir is None or not cdir.is_dir():
                continue
            contracts_on_disk.append(cid)
            contract_dir_map[cid] = cdir.name
            if "__" in cdir.name:
                generation_routed_contracts.append(
                    {"symbol": sym, "contract_id": cid, "resolved_dir": cdir.name, "first_dom_date": dom_first_date[cid]}
                )
            n5, _, max5 = _count_pre20_parquet_u25(cdir / "5m.parquet", "5m")
            n1d, _, max1d = _count_pre20_parquet_u25(cdir / "1d.parquet", "1d")
            if max5 is not None:
                global_max_cts = max(global_max_cts, max5)
            if max1d is not None:
                global_max_cts = max(global_max_cts, max1d)
            if n5 > 0:
                contracts_with_5m.append(cid)
                for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m"):
                    tf_cov[tf] += 1
            if n1d > 0:
                contracts_with_1d.append(cid)
                tf_cov["1d"] += 1

        total_on_disk += len(contracts_on_disk)
        total_with_5m += len(contracts_with_5m)
        total_with_1d += len(contracts_with_1d)

        cn_futures[sym] = {
            "symbol_dir": sym_dir,
            "tick_size": U25_TICK_SIZES[sym],
            "tick_int": int(round(U25_TICK_SIZES[sym] * PRICE_SCALE)),
            "market_profile": "CN_FUTURES",
            "contracts_root_rel": f"{TQ_CONTRACTS_ROOT_REL}/{sym_dir}",
            "cont_quotes_rel": f"{TQ_CONT_QUOTES_ROOT_REL}/{sym_dir}.json",
            "pre20_dominant_contracts_count": len(pre20_dom_contracts),
            "pre20_dominant_contracts_on_disk_count": len(contracts_on_disk),
            "pre20_dominant_contracts_with_5m_count": len(contracts_with_5m),
            "pre20_dominant_contracts_with_1d_count": len(contracts_with_1d),
            "pre20_dominant_contracts_on_disk": contracts_on_disk,
            "pre20_dominant_contracts_with_5m": contracts_with_5m,
            "pre20_dominant_contracts_with_1d": contracts_with_1d,
            "contract_dir_map": contract_dir_map,
            "dom_first_date_map": dom_first_date,
            "timeframe_contract_counts": tf_cov,
            "status": "ACTIVE_PRE20",
        }

    assert global_max_cts < PRE20_CUTOFF_TS, f"PRE20_CUTOFF_BREACH:{global_max_cts}"
    return {
        "schema_version": "D13_MT1_EXT_V3_U25_SOURCE_BINDING_V2_3",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "predecessor_work_order_id": PREDECESSOR_WORK_ORDER_ID,
        "predecessor_commit": PREDECESSOR_COMMIT,
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "authorized_u25_symbols": list(U25_SYMBOLS),
        "forbidden_symbols_t5": sorted(FORBIDDEN_SYMBOLS_T5),
        "domestic_tfs_8": list(DOMESTIC_TFS_8),
        "htf_anchor_cache_tfs_7": list(HTF_ANCHOR_CACHE_TFS_7),
        "htf_anchor_cache_max_total_mb": HTF_ANCHOR_CACHE_MAX_TOTAL_MB_U25,
        "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_PARQUET_MATERIALIZATION,
        "forbid_fixed_tf_pair_materialization": FORBID_FIXED_TF_PAIR_MATERIALIZATION,
        "strict_max_close_ts_observed": global_max_cts,
        "all_strictly_pre20": True,
        "total_contracts_on_disk": total_on_disk,
        "total_contracts_with_pre20_5m": total_with_5m,
        "total_contracts_with_pre20_1d": total_with_1d,
        "generation_routed_contracts_count": len(generation_routed_contracts),
        "generation_routed_contracts": generation_routed_contracts,
        "domestic_futures_u25": cn_futures,
    }


def _read_u25_raw_parquet(
    symbol: str,
    cdir: Path,
    raw_tf: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    if raw_tf not in ("5m", "1d"):
        raise ValueError(f"FORBIDDEN_RAW_TF:{raw_tf}")
    if symbol in FORBIDDEN_SYMBOLS_T5:
        raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{symbol}")
    if symbol not in U25_TICK_SIZES:
        raise ValueError(f"UNAUTHORIZED_U25_SYMBOL:{symbol}")

    fp = cdir / f"{raw_tf}.parquet"
    if not fp.is_file():
        ei = np.empty(0, dtype=np.int64)
        ef = np.empty(0, dtype=np.float64)
        return ei, ei, ef, ef, ef, ef

    cols = ["datetime", "open", "high", "low", "close"]
    tbl = pq.read_table(fp, columns=cols)
    validate_column_names(tbl.schema.names, table_label=fp.name)
    dts_ns = tbl["datetime"].to_numpy(zero_copy_only=False).astype(np.int64)
    open_ts = (dts_ns // 1_000_000_000) + SHANGHAI_UTC_OFFSET_SEC
    close_offset = 54000 if raw_tf == "1d" else TIMEFRAME_SECONDS[raw_tf]
    close_ts = open_ts + close_offset
    return (
        open_ts,
        close_ts,
        tbl["open"].to_numpy(zero_copy_only=False),
        tbl["high"].to_numpy(zero_copy_only=False),
        tbl["low"].to_numpy(zero_copy_only=False),
        tbl["close"].to_numpy(zero_copy_only=False),
    )


def load_u25_contract_stream(
    symbol: str,
    contract_id: str,
    timeframe: str,
    *,
    cdir_name: Optional[str] = None,
    dom_start_date: str = "2018-01-01",
    repo_root: Path = REPO_ROOT,
    eta_max: float = ETA_MAX_DEFAULT,
) -> ObsBlockStream:
    """Load one U25 single-contract stream across DOMESTIC_TFS_8 strictly < 1577836800."""
    if symbol in FORBIDDEN_SYMBOLS_T5:
        raise RuntimeError(f"FORBIDDEN_T5_SYMBOL:{symbol}")
    if symbol not in U25_TICK_SIZES:
        raise ValueError(f"UNAUTHORIZED_U25_SYMBOL:{symbol}")
    if timeframe not in DOMESTIC_TFS_8:
        raise ValueError(f"UNSUPPORTED_DOMESTIC_TF:{timeframe}")

    sym_root = Path(repo_root).resolve() / TQ_CONTRACTS_ROOT_REL / symbol.replace(".", "_")
    if cdir_name:
        cdir = sym_root / cdir_name
    else:
        cdir = resolve_pre20_contract_dir_u25(sym_root, contract_id, dom_start_date)
    if cdir is None or not cdir.is_dir():
        return build_obs_block_stream(
            symbol=symbol,
            timeframe=timeframe,
            market_profile="CN_FUTURES",
            tick_size=U25_TICK_SIZES[symbol],
            open_ts=np.empty(0, dtype=np.int64),
            close_ts=np.empty(0, dtype=np.int64),
            contract_id=[],
            open_prices=np.empty(0, dtype=np.float64),
            high_prices=np.empty(0, dtype=np.float64),
            low_prices=np.empty(0, dtype=np.float64),
            close_prices=np.empty(0, dtype=np.float64),
            origin=TIMEFRAME_ORIGINS[timeframe],
            eta_max=eta_max,
            cutoff_mode="reject",
        )

    if timeframe in ("5m", "1d"):
        ots, cts, op, hp, lp, cp = _read_u25_raw_parquet(symbol, cdir, timeframe)
        n = int(ots.shape[0])
        origin = ORIGIN_NATIVE_5M if timeframe == "5m" else ORIGIN_NATIVE_1D
        return build_obs_block_stream(
            symbol=symbol,
            timeframe=timeframe,
            market_profile="CN_FUTURES",
            tick_size=U25_TICK_SIZES[symbol],
            open_ts=ots,
            close_ts=cts,
            contract_id=[contract_id] * n,
            open_prices=op,
            high_prices=hp,
            low_prices=lp,
            close_prices=cp,
            origin=origin,
            eta_max=eta_max,
            cutoff_mode="truncate",
        )

    ots5, cts5, op5, hp5, lp5, cp5 = _read_u25_raw_parquet(symbol, cdir, "5m")
    n5 = int(ots5.shape[0])
    agg = aggregate_5m_to_canonical_session_bars(
        symbol=symbol,
        source_timeframe="5m",
        target_timeframe=timeframe,
        open_ts=ots5,
        close_ts=cts5,
        contract_id=[contract_id] * n5,
        open_prices=op5,
        high_prices=hp5,
        low_prices=lp5,
        close_prices=cp5,
        cutoff_mode="truncate",
        suppress_carry_flat=True,
        market_profile="CN_FUTURES",
    )
    return build_obs_block_stream(
        symbol=symbol,
        timeframe=timeframe,
        market_profile="CN_FUTURES",
        tick_size=U25_TICK_SIZES[symbol],
        open_ts=agg.open_ts,
        close_ts=agg.close_ts,
        contract_id=agg.contract_id,
        open_int=agg.open_int,
        high_int=agg.high_int,
        low_int=agg.low_int,
        close_int=agg.close_int,
        upstream_gap_break=agg.upstream_gap_break,
        bar_minutes=agg.bar_minutes,
        bar_fill_ratio=agg.bar_fill_ratio,
        origin=ORIGIN_CANONICAL_SESSION_FROM_5M,
        eta_max=eta_max,
        cutoff_mode="reject",
    )
