"""Independent Tianqin Real-Time Market Data Collector Daemon.

Reads collection scope directly from data-collection-route/tianqin/index_scope.json,
subscribes to all enabled contracts across native timeframes, and continuously updates
atomic live bar JSON files under runtime/state/tianqin-live-market/.

Both research-ui and live_monitor can consume these live bar files without
maintaining separate TqApi connections.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import signal
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
DEFAULT_STATE_DIR = PROJECT_ROOT / "runtime" / "state" / "tianqin-live-market"
DEFAULT_SCOPE_PATH = TIANQIN_DIR / "index_scope.json"
CREDENTIAL_CANDIDATES = [
    PROJECT_ROOT / "data-collection-route" / "tianqin.txt",
    TIANQIN_DIR / "tianqin.txt",
    PROJECT_ROOT / "data-collection-route" / "新建文本文档.txt",
    TIANQIN_DIR / "新建文本文档.txt",
]

SHANGHAI = ZoneInfo("Asia/Shanghai")

TF_SECONDS = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
    "2d": 86400 * 2,
    "4d": 86400 * 4,
    "5d": 86400 * 5,
    "8d": 86400 * 8,
    "20d": 86400 * 20,
    "1w": 86400 * 7,
    "2w": 86400 * 14,
}

# Ensure local imports work
if str(TIANQIN_DIR) not in sys.path:
    sys.path.insert(0, str(TIANQIN_DIR))
if str(RESEARCH_UI_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_UI_DIR))

try:
    from credentials import resolve_credentials
except ImportError:
    resolve_credentials = None

try:
    from live_market_serial import normalize_serial
except ImportError:
    normalize_serial = None

try:
    from live_market_merge import merge_chart_rows
except ImportError:
    merge_chart_rows = None

from index_pipeline import _calendar, _safe_quote, _tail_completion_decision
from session_bars_core import (
    SESSION_BAR_TF_TO_MIN,
    aggregate_live_1m_bars_to_session_bars,
)


def _normalize_with_completion(records, duration_seconds, captured_at, quote_meta, calendar_payload):
    """Decide completion on the validated tail, never on raw placeholder slots."""
    max_future = max(86400 * 4, duration_seconds + 86400 * 4) if duration_seconds >= 86400 else max(300, duration_seconds)
    bars = normalize_serial(records, captured_at=captured_at, max_future_seconds=max_future)
    tail = bars[-1] if bars else None
    identity = ({"datetime": tail["timestamp_ns"], "id": tail["serial_id"]}
                if tail else None)
    decision = _tail_completion_decision(identity, duration_seconds, quote_meta,
                                         calendar_payload, captured_at)
    if tail:
        # Only the validated tail changes; normalization and OHLC stay intact.
        tail["is_complete"] = bool(decision.get("closed", False))
    return bars, {**decision, "captured_at": captured_at,
                  "timestamp_ns": tail["timestamp_ns"] if tail else None,
                  "serial_id": tail["serial_id"] if tail else None}


def _refresh_calendar_for_date(api, day, previous_day, calendar_payload):
    """At most one request per Shanghai date, including after a failed request."""
    if day != previous_day:
        try:
            calendar_payload = _calendar(api)
        except Exception as exc:
            print(f"[LiveCollector] 交易日历不可用: {exc}", flush=True)
        previous_day = day
    return previous_day, calendar_payload


def load_enabled_scope(scope_path: Path = DEFAULT_SCOPE_PATH) -> List[Dict[str, Any]]:
    """Load enabled products from the research workbench collection scope."""
    if not scope_path.is_file():
        raise FileNotFoundError(f"Scope file not found: {scope_path}")
    data = json.loads(scope_path.read_text(encoding="utf-8-sig"))
    products = data.get("products", [])
    enabled = [p for p in products if p.get("enabled", True)]
    return enabled


def resolve_tq_creds() -> tuple[str, str]:
    """Find credentials from file candidates or environment."""
    for p in CREDENTIAL_CANDIDATES:
        if p.is_file() and resolve_credentials is not None:
            try:
                user, pwd = resolve_credentials(default_file=p)
                if user and pwd:
                    return user, pwd
            except Exception:
                pass
    user = os.environ.get("TQ_AUTH_USERNAME", "").strip()
    pwd = os.environ.get("TQ_AUTH_PASSWORD", "")
    if user and pwd:
        return user, pwd
    raise RuntimeError("天勤凭据缺失：请配置 data-collection-route/新建文本文档.txt 或 TQ_AUTH_* 环境变量")


# ZPJ 2026-11-11: the collector feeds strategy research, nobody watches it live; small periods are saved
# once every 30 minutes (not on every new bar). Revisit when a strategy goes to real-time trading.
SMALL_TFS = ("1m", "3m", "5m", "10m", "15m")
SESSION_IDLE_SECONDS = 120.0     # tail bar ended this long ago and no new bar: session break / close
UNSETTLED_RECHECK_SECONDS = 30.0  # how often an unfinished saved tail is re-checked without new ticks


def _get_timeframe_throttle_seconds(tf: str) -> float:
    """分层节流阈值（非盯盘后台模式）：盘中两次落盘的最小间隔。
    1m~30m、60m：30 分钟；更大周期：60 分钟。30m 及以上周期在某根 K 线收线时还会立即落盘；
    小周期不按每根收线落盘，只在 30 分钟到点、或收盘 / 休市时（_should_flush）落盘。
    """
    if tf in SMALL_TFS or tf in ("30m", "60m"):
        return 1800.0
    return 3600.0


def _should_flush(tf: str, *, is_initial: bool, is_closed: bool, prev_closed: bool, new_bar_advanced: bool,
                  elapsed: float, tail_end_ts: float, now_ts: float) -> bool:
    """Write this period's file now?
    The last bar of a session used to stay half-written until the next session (ZPJ 2026-11-11: SH701 30m
    14:30 bar kept its first seconds): after the close no ticks arrive, so nothing triggered a save.
    A saved tail that is unfinished is now re-checked on the clock, and saved once it has closed."""
    if is_initial or elapsed >= _get_timeframe_throttle_seconds(tf):
        return True
    just_closed = is_closed and not prev_closed
    if tf in SMALL_TFS:
        # Only at a break / close: the tail has closed and no new bar followed for a while.
        return just_closed and now_ts - tail_end_ts >= SESSION_IDLE_SECONDS
    return just_closed or new_bar_advanced


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    try:
        raw = json.dumps(data, ensure_ascii=False, indent=2 if path.name == "heartbeat.json" else None)
        tmp_path.write_text(raw, encoding="utf-8")
        tmp_path.replace(path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _incremental_normalize(
    sr: Any,
    cached_bars: Optional[list],
    duration_seconds: int,
    captured_at: str,
    quote_meta: dict,
    calendar_payload: Any,
) -> tuple[list, dict]:
    """Incremental tail normalization: avoid re-normalizing all 8000 rows on every flush."""
    if cached_bars and len(cached_bars) >= 16 and hasattr(sr, "iloc"):
        try:
            tail_records = sr.iloc[-12:].to_dict("records")
            tail_bars, decision = _normalize_with_completion(
                tail_records, duration_seconds, captured_at, quote_meta, calendar_payload
            )
            if tail_bars:
                first_tail_id = tail_bars[0]["serial_id"]
                cut_idx = None
                for idx in range(len(cached_bars) - 1, max(-1, len(cached_bars) - 30), -1):
                    if cached_bars[idx]["serial_id"] < first_tail_id:
                        cut_idx = idx + 1
                        break
                if (
                    cut_idx is not None
                    and cut_idx > 0
                    and cached_bars[cut_idx - 1]["serial_id"] + 1 == first_tail_id
                    and int(cached_bars[cut_idx - 1]["timestamp_ns"]) < int(tail_bars[0]["timestamp_ns"])
                ):
                    tail_bars[0]["gap_before"] = False
                    merged = cached_bars[:cut_idx] + tail_bars
                    if len(merged) > 50000:
                        merged = merged[-50000:]
                    return merged, decision
        except Exception:
            pass

    records = sr.to_dict("records") if hasattr(sr, "to_dict") else list(sr)
    if not records:
        return [], {"closed": False, "reason": "empty_records"}
    return _normalize_with_completion(
        records, duration_seconds, captured_at, quote_meta, calendar_payload
    )


def run_live_collector(
    *,
    scope_path: Path = DEFAULT_SCOPE_PATH,
    state_dir: Path = DEFAULT_STATE_DIR,
    timeframes: Optional[List[str]] = None,
    symbols_filter: Optional[List[str]] = None,
    kline_length: int = 8000,
    once: bool = False,
    flush_interval: float = 5.0,
    init_timeout: float = 60.0,
) -> None:
    """Main loop for the Tianqin live collector daemon."""
    from tqsdk import TqApi, TqAuth, TqSim

    user, pwd = resolve_tq_creds()
    products = load_enabled_scope(scope_path)
    if symbols_filter:
        filter_set = set(symbols_filter)
        products = [p for p in products if p["symbol"] in filter_set]

    if not products:
        raise ValueError("无可用有效采集合约 (enabled products is empty)")

    if not timeframes:
        timeframes = [
            "1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d"
        ]

    valid_tfs = [tf for tf in timeframes if tf in TF_SECONDS]
    if not valid_tfs:
        raise ValueError(f"指定周期无效: {timeframes}")

    # When 1m is subscribed, synthesize equal-trading-minute session_bars (10m/30m/60m/120m/240m)
    # directly from 1m via session_bars_core so intraday live bars match tq-pro-archive/session_bars bit-for-bit.
    if "1m" in valid_tfs:
        synth_session_tfs = [tf for tf in valid_tfs if tf in SESSION_BAR_TF_TO_MIN]
        subscribe_tfs = [tf for tf in valid_tfs if tf not in SESSION_BAR_TF_TO_MIN]
    else:
        synth_session_tfs = []
        subscribe_tfs = list(valid_tfs)

    state_dir.mkdir(parents=True, exist_ok=True)
    bars_dir = state_dir / "bars"
    bars_dir.mkdir(parents=True, exist_ok=True)

    # Acquire single-writer lock
    lock_file = (state_dir / ".collector.lock").open("a+")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        raise RuntimeError("天勤实时采集器已有运行进程 (.collector.lock 已被占用)") from None

    running = True

    def _signal_handler(signum, frame):
        nonlocal running
        print(f"\n[LiveCollector] 收到停止信号 ({signum})，正在安全退出...", flush=True)
        running = False

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    print(
        f"[LiveCollector] 正在启动独立实时采集器 (PID: {os.getpid()})\n"
        f"  - 监控合约数: {len(products)}\n"
        f"  - 输出周期: {valid_tfs} (直订={subscribe_tfs}, 1m合成session_bars={synth_session_tfs})\n"
        f"  - 订阅总序列数: {len(products) * len(subscribe_tfs)}\n"
        f"  - 存储目录: {state_dir}",
        flush=True,
    )

    _atomic_write_json(
        state_dir / "heartbeat.json",
        {
            "status": "initializing",
            "pid": os.getpid(),
            "mode": "once" if once else "daemon",
            "updated_at": datetime.now(timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds"),
            "cycles": 0,
            "symbols_count": len(products),
            "serials_ready": 0,
            "serials_total": len(products) * len(subscribe_tfs),
            "last_bar_times": {},
        },
    )

    api = None
    try:
        api = TqApi(TqSim(), auth=TqAuth(user, pwd), disable_print=True)
        serials: Dict[tuple[str, str], Any] = {}
        quotes: Dict[str, Any] = {}

        t_sub_start = time.time()
        total_serials = len(products) * len(subscribe_tfs)
        done_serials = 0
        last_hb_time = 0.0

        for p in products:
            sym = p["symbol"]
            try:
                quotes[sym] = api.get_quote(sym)
            except Exception as exc:
                print(f"[LiveCollector] 合约交易时段不可用 ({sym}): {exc}", flush=True)
            for tf in subscribe_tfs:
                sec = TF_SECONDS[tf]
                serials[(sym, tf)] = api.get_kline_serial(sym, sec, data_length=kline_length)
                done_serials += 1
                if time.time() - last_hb_time >= 3.0:
                    last_hb_time = time.time()
                    _atomic_write_json(
                        state_dir / "heartbeat.json",
                        {
                            "status": "initializing",
                            "pid": os.getpid(),
                            "mode": "once" if once else "daemon",
                            "updated_at": datetime.now(timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds"),
                            "cycles": 0,
                            "symbols_count": len(products),
                            "serials_ready": done_serials,
                            "serials_total": total_serials,
                            "last_bar_times": {},
                        },
                    )

        deadline = time.time() + init_timeout
        last_init_hb = 0.0
        while running and not all(api.is_serial_ready(sr) for sr in serials.values()):
            api.wait_update(deadline=min(deadline, time.time() + 1.0))
            if time.time() - last_init_hb >= 3.0:
                last_init_hb = time.time()
                cur_ready = sum(1 for sr in serials.values() if api.is_serial_ready(sr))
                _atomic_write_json(
                    state_dir / "heartbeat.json",
                    {
                        "status": "initializing",
                        "pid": os.getpid(),
                        "mode": "once" if once else "daemon",
                        "updated_at": datetime.now(timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds"),
                        "cycles": 0,
                        "symbols_count": len(products),
                        "serials_ready": cur_ready,
                        "serials_total": len(serials),
                        "last_bar_times": {},
                    },
                )
            if time.time() >= deadline:
                break

        ready_count = sum(1 for sr in serials.values() if api.is_serial_ready(sr))
        print(f"[LiveCollector] 序列就绪: {ready_count}/{len(serials)} (耗时 {time.time()-t_sub_start:.1f}s)", flush=True)

        # 清空 TqApi 初始化订阅期间因内部 _task 累积在 _sync_diffs 中的全量历史数据包，
        # 避免后续 api.is_changing() 在无新行情时永远返回 True 并导致内存驻留。
        if hasattr(api, "_sync_diffs") and isinstance(api._sync_diffs, list):
            api._sync_diffs.clear()
        if hasattr(api, "_diffs") and isinstance(api._diffs, list):
            api._diffs.clear()

        cycle = 0
        last_flush_time = 0.0
        last_known_bar_times: Dict[str, str] = {}
        calendar_day, calendar_payload = None, None
        cached_norm_bars: Dict[tuple[str, str], list] = {}
        quote_meta_cache: Dict[str, dict] = {}
        dirty_serials: set[tuple[str, str]] = set(serials.keys())
        last_serial_signature: Dict[tuple[str, str], tuple[Any, ...]] = {}
        last_flushed_at: Dict[tuple[str, str], float] = {}
        last_persisted_tail_id: Dict[tuple[str, str], int] = {}
        last_persisted_tail_closed: Dict[tuple[str, str], bool] = {}
        unsettled: set[tuple[str, str]] = set()          # latest state not saved yet, or saved tail unfinished
        last_recheck: Dict[tuple[str, str], float] = {}
        last_manifest_flush = 0.0
        last_heartbeat_flush = 0.0

        while running:
            cycle += 1
            now_utc = datetime.now(timezone.utc)
            now_iso = now_utc.isoformat()
            now_shanghai_iso = now_utc.astimezone(SHANGHAI).isoformat(timespec="seconds")
            prev_day = calendar_day
            calendar_day, calendar_payload = _refresh_calendar_for_date(
                api, now_utc.astimezone(SHANGHAI).date(), calendar_day, calendar_payload)
            if calendar_day != prev_day:
                quote_meta_cache.clear()

            # Extract bars from ready serials
            updated_any = False
            now_ts = time.time()
            for p in products:
                sym = p["symbol"]
                if sym not in quote_meta_cache:
                    meta = _safe_quote(quotes[sym]) if sym in quotes else {}
                    if meta or sym not in quotes:
                        quote_meta_cache[sym] = meta
                    else:
                        quote_meta = {}
                if sym in quote_meta_cache:
                    quote_meta = quote_meta_cache[sym]
                for tf in subscribe_tfs:
                    sr = serials.get((sym, tf))
                    if sr is None or not api.is_serial_ready(sr):
                        continue

                    # 性能优化 1: 如果已初始化且自上次扫描以来天勤无任何变更，直接跳过计算
                    is_initial_flush = (sym, tf) not in last_flushed_at
                    recheck = (sym, tf) in unsettled and now_ts - last_recheck.get((sym, tf), 0.0) >= UNSETTLED_RECHECK_SECONDS
                    if not is_initial_flush and (sym, tf) not in dirty_serials and not recheck:
                        continue
                    if recheck:
                        last_recheck[(sym, tf)] = now_ts
                    dirty_serials.discard((sym, tf))

                    try:
                        sr_len = len(sr)
                        if sr_len == 0:
                            continue

                        # 性能优化 2: 采用底层标量提取替代重度 iloc[-1] 打包 Series
                        if hasattr(sr, "iloc"):
                            try:
                                dt_arr = sr["datetime"].values
                                close_arr = sr["close"].values
                                vol_arr = sr["volume"].values
                                tail_dt = int(dt_arr[-1])
                                tail_close = float(close_arr[-1])
                                tail_vol = float(vol_arr[-1])
                                if "id" in sr.columns:
                                    raw_id = sr["id"].values[-1]
                                    tail_id = int(raw_id) if raw_id == raw_id else 0
                                else:
                                    tail_id = 0
                            except Exception:
                                tail_row = sr.iloc[-1]
                                tail_dt = int(tail_row["datetime"])
                                tail_id = int(tail_row["id"]) if "id" in tail_row and tail_row["id"] == tail_row["id"] else 0
                                tail_close = float(tail_row["close"])
                                tail_vol = float(tail_row["volume"])
                        else:
                            tail_row = sr[-1] if hasattr(sr, "__getitem__") else sr.iloc[-1]
                            tail_dt = int(tail_row["datetime"])
                            tail_id = int(tail_row["id"]) if "id" in tail_row and tail_row["id"] == tail_row["id"] else 0
                            tail_close = float(tail_row["close"])
                            tail_vol = float(tail_row["volume"])

                        duration_sec = TF_SECONDS[tf]

                        # Check completion decision on the tail
                        captured_at = now_iso
                        tail_ident = {"datetime": tail_dt, "id": tail_id}
                        tail_decision = _tail_completion_decision(
                            tail_ident, duration_sec, quote_meta, calendar_payload, captured_at
                        )
                        is_closed = bool(tail_decision.get("closed", False))

                        sig = (sr_len, tail_id, tail_dt, tail_close, tail_vol, is_closed)
                        key_str = f"{sym}_{tf}"

                        if (sym, tf) in last_serial_signature and last_serial_signature[(sym, tf)] == sig:
                            continue

                        # 性能优化 3: 严格真节流，严禁盘中跳动的新未完结bar重复刷盘
                        # 但当 K 线推进到新的一根 (tail_id 增加) 说明前一根 K 线已自然收线，或当前尾根刚完结时，必须立即落盘
                        prev_tail_id = last_persisted_tail_id.get((sym, tf))
                        new_bar_advanced = (prev_tail_id is not None and tail_id > prev_tail_id)
                        elapsed = now_ts - last_flushed_at.get((sym, tf), 0.0)
                        if not _should_flush(tf, is_initial=is_initial_flush, is_closed=is_closed,
                                             prev_closed=last_persisted_tail_closed.get((sym, tf), False),
                                             new_bar_advanced=new_bar_advanced, elapsed=elapsed,
                                             tail_end_ts=tail_dt / 1e9 + duration_sec, now_ts=now_ts):
                            # Not saved now: keep watching on the clock, so the close is not missed without ticks.
                            # (The signature is not recorded, so the next check re-evaluates this state.)
                            unsettled.add((sym, tf))
                            continue

                        norm_bars, completion_decision = _incremental_normalize(
                            sr,
                            cached_norm_bars.get((sym, tf)),
                            duration_sec,
                            captured_at,
                            quote_meta,
                            calendar_payload,
                        )
                        if not norm_bars:
                            continue

                        bar_file = bars_dir / sym / f"{tf}.json"

                        # 首次加载该序列时，将磁盘已有的更早历史前缀直接合并入 cached_norm_bars，
                        # 避免同时常驻 persisted_prefix 与 cached_norm_bars 两份全量列表导致内存翻倍。
                        if (sym, tf) not in cached_norm_bars and bar_file.is_file():
                            first_norm_time = norm_bars[0]["time"]
                            try:
                                old_data = json.loads(bar_file.read_text(encoding="utf-8"))
                                old_bars = old_data.get("bars", [])
                                if old_bars:
                                    prefix = [
                                        {k: b[k] for k in ("time", "open", "high", "low", "close", "volume", "open_interest", "is_complete", "source_time", "serial_id", "timestamp_ns") if k in b}
                                        for b in old_bars if b.get("time", 0) < first_norm_time
                                    ]
                                    if prefix:
                                        norm_bars = (prefix + norm_bars)[-50000:]
                            except Exception as exc:
                                print(f"[LiveCollector] 读取已有历史前缀 ({sym}, {tf}) 失败: {exc}", flush=True)

                        cached_norm_bars[(sym, tf)] = norm_bars
                        final_bars = norm_bars

                        latest_bar = final_bars[-1]
                        latest_src_time = latest_bar.get("source_time")

                        bar_payload = {
                            "symbol": sym,
                            "timeframe": tf,
                            "contract_id": f"tianqin:{sym}",
                            "name": p.get("name", sym),
                            "updated_at": now_shanghai_iso,
                            "bars_count": len(final_bars),
                            "latest_source_time": latest_src_time,
                            "is_tail_complete": latest_bar.get("is_complete", False),
                            "native_tail_completion_decision": completion_decision,
                            "bars": final_bars,
                        }
                        _atomic_write_json(bar_file, bar_payload)
                        last_flushed_at[(sym, tf)] = now_ts
                        last_persisted_tail_id[(sym, tf)] = tail_id
                        last_persisted_tail_closed[(sym, tf)] = is_closed
                        if is_closed:
                            unsettled.discard((sym, tf))
                        else:
                            unsettled.add((sym, tf))
                        last_known_bar_times[key_str] = str(latest_src_time)
                        last_serial_signature[(sym, tf)] = sig
                        updated_any = True

                        # Synthesize canonical equal-minute session_bars directly from 1m
                        if tf == "1m" and synth_session_tfs:
                            for stf in synth_session_tfs:
                                try:
                                    n_min = SESSION_BAR_TF_TO_MIN[stf]
                                    sb_bars = aggregate_live_1m_bars_to_session_bars(
                                        final_bars,
                                        n_min,
                                        drop_leading_partial_day=True,
                                        tail_day_closed_hint=is_closed,
                                    )
                                    if not sb_bars:
                                        continue
                                    sb_latest = sb_bars[-1]
                                    sb_payload = {
                                        "symbol": sym,
                                        "timeframe": stf,
                                        "contract_id": f"tianqin:{sym}",
                                        "name": p.get("name", sym),
                                        "updated_at": now_shanghai_iso,
                                        "aggregation_policy": "tq_pro_session_bars_from_1m",
                                        "bars_count": len(sb_bars),
                                        "latest_source_time": sb_latest.get("source_time"),
                                        "is_tail_complete": bool(sb_latest.get("is_complete", False)),
                                        "bars": sb_bars,
                                    }
                                    _atomic_write_json(bars_dir / sym / f"{stf}.json", sb_payload)
                                    last_known_bar_times[f"{sym}_{stf}"] = str(sb_latest.get("source_time"))
                                except Exception as sb_exc:
                                    print(f"[LiveCollector] 合成 ({sym}, {stf}) session_bars 异常: {sb_exc}", flush=True)

                    except Exception as e:
                        print(f"[LiveCollector] 提取 ({sym}, {tf}) 发生异常: {e}", flush=True)

            # Update manifest 每 15 分钟 (900 秒) 或有初始更新时写入
            now_write_ts = time.time()
            if (updated_any and not last_manifest_flush) or (now_write_ts - last_manifest_flush >= 900.0):
                manifest = {
                    "schema": "tianqin_live_market_manifest/v1",
                    "updated_at": now_shanghai_iso,
                    "symbols_count": len(products),
                    "timeframes": valid_tfs,
                    "symbols": [p["symbol"] for p in products],
                    "latest_bar_times": last_known_bar_times,
                }
                _atomic_write_json(state_dir / "manifest.json", manifest)
                last_manifest_flush = now_write_ts

            # Update heartbeat 每 15 分钟 (900 秒) 写入一次，避免无谓磁盘损耗
            if (now_write_ts - last_heartbeat_flush >= 900.0) or once:
                heartbeat = {
                    "schema": "tianqin_live_collector_heartbeat/v1",
                    "status": "running",
                    "mode": "once" if once else "daemon",
                    "pid": os.getpid(),
                    "cycle": cycle,
                    "last_heartbeat": now_shanghai_iso,
                    "symbols_count": len(products),
                    "serials_count": len(serials),
                    "ready_count": ready_count,
                }
                _atomic_write_json(state_dir / "heartbeat.json", heartbeat)
                last_heartbeat_flush = now_write_ts

            if once:
                print(f"[LiveCollector] 单轮采集完成，已落盘全部可用行情数据。", flush=True)
                break

            # Wait for next update or flush interval: 累加记录变更序列 + 休眠限频，杜绝死循环与漏检
            next_deadline = time.time() + flush_interval
            while running and time.time() < next_deadline:
                has_update = api.wait_update(deadline=min(next_deadline, time.time() + 1.0))
                if has_update is not False:
                    if hasattr(api, "is_changing"):
                        for k, s_obj in serials.items():
                            if k not in dirty_serials and api.is_changing(s_obj):
                                dirty_serials.add(k)
                    else:
                        dirty_serials.update(serials.keys())
                rem = next_deadline - time.time()
                if rem > 0.05:
                    time.sleep(min(1.0, rem))

    finally:
        # Mark stopped in heartbeat
        try:
            hb = {
                "schema": "tianqin_live_collector_heartbeat/v1",
                "status": "stopped",
                "pid": os.getpid(),
                "stopped_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
            }
            _atomic_write_json(state_dir / "heartbeat.json", hb)
        except Exception:
            pass

        if api is not None:
            try:
                api.close()
            except Exception:
                pass
        try:
            lock_file.close()
            (state_dir / ".collector.lock").unlink(missing_ok=True)
        except Exception:
            pass
        print("[LiveCollector] 采集器已安全停止并释放锁。", flush=True)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="天勤独立实时行情采集器 (Live Market Data Collector)")
    parser.add_argument("--scope", type=Path, default=DEFAULT_SCOPE_PATH, help="天勤采集清单文件路径")
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR, help="输出状态及行情存储目录")
    parser.add_argument("--timeframes", nargs="+", default=None, help="采集周期列表，默认全部 10 个原生周期")
    parser.add_argument("--symbols", nargs="+", default=None, help="指定合约代码筛选，默认读取清单全部启用合约")
    parser.add_argument("--kline-length", type=int, default=8000, help="每周期请求的 K 线长度 (默认 8000，取天勤最大上限)")
    parser.add_argument("--once", action="store_true", help="单轮执行后退出 (测试/定时增量采集模式)")
    parser.add_argument("--flush-interval", type=float, default=5.0, help="落盘与心跳检查间隔秒数")
    parser.add_argument("--init-timeout", type=float, default=60.0, help="初始化序列等待超时秒数")

    args = parser.parse_args(argv)
    try:
        run_live_collector(
            scope_path=args.scope,
            state_dir=args.state_dir,
            timeframes=args.timeframes,
            symbols_filter=args.symbols,
            kline_length=args.kline_length,
            once=args.once,
            flush_interval=args.flush_interval,
            init_timeout=args.init_timeout,
        )
        return 0
    except KeyboardInterrupt:
        print("\n[LiveCollector] 用户中断退出。")
        return 0
    except Exception as e:
        print(f"\n[LiveCollector 致命错误] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
