"""Finite read-only market capture and five-day alert integration."""
import argparse
import getpass
import json
import logging
import math
import os
import sqlite3
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from engine import Engine

BJ = timezone(timedelta(hours=8))
UTC = timezone.utc
ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parents[1]
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "runtime" / "state" / "tianqin-legacy"

class CollectorError(ValueError):
    pass

def number(value):
    try:
        return None if isinstance(value, bool) or not math.isfinite(float(value)) else float(value)
    except (ValueError, TypeError, OverflowError):
        return None

def normalize_quote_time(value):
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)):
        if number(value) is None or value <= 0:
            raise ValueError("invalid nanoseconds")
        dt = datetime.fromtimestamp(int(value) / 1e9, UTC)
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return (dt.replace(tzinfo=BJ) if dt.tzinfo is None else dt).astimezone(BJ)

def records(value):
    return value.to_dict("records") if hasattr(value, "to_dict") else list(value)

def calendar_map(value):
    result = {}
    for row in records(value):
        d = row["date"]
        d = d.date() if isinstance(d, datetime) else date.fromisoformat(str(d)[:10])
        result[d] = bool(row["trading"])
    return result

def trading_date_for_quote(qdt, calendar):
    """Exchange calendar supplied by SDK, including holidays."""
    qdt = normalize_quote_time(qdt)
    today = qdt.date()
    if today not in calendar:
        return None
    if 6 <= qdt.hour < 18:
        return today if calendar[today] else None
    candidates = sorted(d for d, yes in calendar.items()
                        if yes and (d > today if qdt.hour >= 18 else d >= today))
    return candidates[0] if candidates else None

def daily_context(rows, quote_time, calendar):
    td = trading_date_for_quote(quote_time, calendar)
    if td is None:
        return None, [], "trading_day_unconfirmed"
    expected = sorted(d for d, yes in calendar.items() if yes and d < td)[-5:]
    by_day = {}
    for row in records(rows):
        try:
            if number(row.get("id", 0)) is None or float(row.get("id", 0)) < 0:
                continue
            stamp = normalize_quote_time(row["datetime"])
            day = trading_date_for_quote(stamp, calendar)
            high = number(row.get("high"))
            if day is not None and high is not None:
                by_day[day] = dict(trading_date=day.isoformat(), high=high,
                                  complete=day < td, source_bar_time=stamp.isoformat())
        except (ValueError, TypeError, OverflowError, OSError):
            continue
    if not by_day or max(by_day) != td:
        return td, [], "current_daily_bar_unconfirmed"
    if len(expected) != 5 or any(d not in by_day for d in expected):
        return td, [], "missing_previous_daily_bars"
    return td, [by_day[d] for d in expected], "ready"

def load_config(path=None):
    config = json.loads(Path(path or ROOT / "config.json").read_text(encoding="utf-8-sig"))
    if config.get("enabled") is False:
        raise CollectorError("Realtime trial retired on 2026-09-23; use index_pipeline.py for weighted indices")
    if config.get("trigger_mode", "intraday") != "intraday":
        raise CollectorError("bar_close is reserved, not implemented in this collector")
    if config.get("lookback_days", 5) != 5:
        raise CollectorError("lookback_days is fixed at 5 for this test")
    symbols = config.get("symbols", ["INE.sc2610", "CZCE.SH611"])
    if not isinstance(symbols, list) or not symbols or any(not isinstance(s, str) or not s for s in symbols) or len(set(symbols)) != len(symbols):
        raise CollectorError("symbols must be a nonempty unique string list")
    age = number(config.get("max_age_seconds", 120))
    if age is None or age <= 0:
        raise CollectorError("max_age_seconds must be positive")
    config.update(symbols=symbols, max_age_seconds=age)
    return config

def build_live_api():
    from tqsdk import TqApi, TqAuth, TqSim
    user = os.environ.get("TQ_AUTH_USERNAME") or input("TqSdk account: ").strip()
    password = os.environ.get("TQ_AUTH_PASSWORD") or getpass.getpass("TqSdk password (hidden): ")
    logging.getLogger("TqApi").setLevel(logging.CRITICAL)
    return TqApi(account=TqSim(), auth=TqAuth(user, password),
                 web_gui=False, debug=None, disable_print=True)

def notify(alert, sound):
    print(f"[{alert['source']}] 提醒 {alert['symbol']}：最新价 {alert['last']:g} > 前5日最高价 {alert['prior_high_max']:g}", flush=True)
    if sound and os.name == "nt":
        try:
            import winsound
            winsound.Beep(880, 150)
        except Exception:
            pass

def market_state(quote, now):
    """Parse SDK trading_time conservatively; absent/unclear means unknown."""
    schedule = quote.get("trading_time") if hasattr(quote, "get") else None
    if isinstance(schedule, str):
        try: schedule = json.loads(schedule)
        except (TypeError, ValueError): return "unknown"
    if not schedule: return "unknown"
    intervals = []
    if isinstance(schedule, dict):
        for group in schedule.values():
            if isinstance(group, (list, tuple)): intervals.extend(group)
    elif isinstance(schedule, (list, tuple)):
        intervals = schedule
    else: return "unknown"
    local = now.astimezone(BJ)
    now_min = local.hour * 60 + local.minute + local.second / 60
    parsed = 0
    for item in intervals:
        if not isinstance(item, (list, tuple)) or len(item) < 2: continue
        try:
            def mins(value):
                parts = [int(x) for x in str(value).split(":")]
                return parts[0] * 60 + parts[1] + (parts[2] / 60 if len(parts) > 2 else 0)
            start, end = mins(item[0]), mins(item[1]); parsed += 1
            current = now_min + 1440 if start >= 1080 and now_min < start else now_min
            if start <= current <= end: return "scheduled_open"
        except (TypeError, ValueError, IndexError): continue
    return "outside_scheduled_hours" if parsed else "unknown"

def collect(mode, config, seconds=300, output_root=None, api=None, clock=None, sound=True):
    if mode not in {"demo", "live"} or not math.isfinite(seconds) or seconds <= 0:
        raise CollectorError("invalid mode or duration")
    if config.get("trigger_mode", "intraday") != "intraday":
        raise CollectorError("bar_close is not implemented")
    clock = clock or (lambda: datetime.now(UTC))
    source = mode.upper()
    # This retired trial's state is isolated from active research and collection data.
    base = Path(output_root or DEFAULT_OUTPUT_ROOT) / mode
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "_" + uuid.uuid4().hex[:8]
    run = base / "runs" / run_id
    run.mkdir(parents=True, exist_ok=False)
    summary = dict(source=source, status="starting", run_directory=str(run), alerts=[], symbols={}, error_type=None, market_state={},
                   stage="starting", account_initialization="pending", quote_subscription="pending",
                   history_subscription="pending", stream_wait="pending")
    for s in config["symbols"]:
        summary["symbols"][s] = dict(raw_records=0, initial_snapshots=0, valid_initial_snapshots=0, received_updates=0, valid_recent_quotes=0, distinct_quote_times=0,
                                     strategy_ready=False, first_quote_time=None, last_quote_time=None, latest_quote_age_seconds=None,
                                     latest_observed_quote_time=None, latest_observed_age_seconds=None, latest_observed_last=None)
    db = sqlite3.connect(run / "quotes.sqlite3")
    db.execute("CREATE TABLE quotes(id INTEGER PRIMARY KEY,source TEXT,symbol TEXT,quote_time TEXT,received_time TEXT,last REAL,bid1 REAL,ask1 REAL,volume REAL,valid INTEGER,reason TEXT,record_type TEXT)")
    engine = Engine(run / "signals.sqlite3" if mode == "demo" else base / "signals.sqlite3", config)
    # Keep delivered-alert deduplication across runs, but do not infer a crossing
    # over a period when this collector was not observing the market.
    for symbol in config["symbols"]:
        engine.conn.execute("DELETE FROM baselines WHERE source=? AND symbol=?", (source, symbol))
    engine.conn.commit()
    summary["signals_database"] = engine.db_path
    raw = (run / "quotes.jsonl").open("a", encoding="utf-8")
    times = {s: set() for s in config["symbols"]}
    initial_times = {}
    started = time.monotonic()

    def ingest(symbol, q, daily, calendar, received, record_type="stream_update"):
        stats = summary["symbols"][symbol]
        stats["raw_records"] += 1
        has_snapshot = bool(q.get("datetime")) and number(q.get("last_price")) is not None
        if record_type == "initial_snapshot":
            if has_snapshot: stats["initial_snapshots"] += 1
        else:
            stats["received_updates"] += 1
        received = received.astimezone(UTC)
        rec = dict(source=source,symbol=symbol,quote_time=None,received_time=received.isoformat(),
                   last=number(q.get("last_price")),bid1=number(q.get("bid_price1")),
                   ask1=number(q.get("ask_price1")),volume=number(q.get("volume")),valid=False,reason="invalid_quote")
        qt = None
        try:
            qt = normalize_quote_time(q.get("datetime"))
            rec["quote_time"] = qt.isoformat()
            age = (received-qt).total_seconds()
            stats["latest_observed_quote_time"] = rec["quote_time"]
            stats["latest_observed_age_seconds"] = round(max(0.0, age), 3)
            stats["latest_observed_last"] = rec["last"]
            if q.get("instrument_id") != symbol: rec["reason"] = "identity_mismatch"
            elif q.get("expired") is not False: rec["reason"] = "expired_or_unavailable"
            elif rec["last"] is None: rec["reason"] = "invalid_price"
            elif age < 0: rec["reason"] = "future_quote"
            elif age > config["max_age_seconds"]: rec["reason"] = "stale_quote"
            else: rec["valid"] = True; rec["reason"] = "valid"
        except (ValueError, TypeError, OverflowError, OSError):
            pass
        td, history, readiness = daily_context(daily, qt, calendar) if qt else (None, [], "invalid_quote_time")
        rec["strategy_status"] = readiness
        stats["strategy_ready"] = bool(rec["valid"] and readiness == "ready" and record_type != "initial_snapshot")
        stats["latest_quote_age_seconds"] = round(max(0.0, age), 3) if qt and rec["valid"] else stats["latest_quote_age_seconds"]
        summary["market_state"][symbol] = market_state(q, received)
        rec["record_type"] = record_type
        raw.write(json.dumps(rec,ensure_ascii=False,allow_nan=False)+"\n")
        raw.flush()
        db.execute("INSERT INTO quotes(source,symbol,quote_time,received_time,last,bid1,ask1,volume,valid,reason,record_type) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (source,symbol,rec["quote_time"],rec["received_time"],rec["last"],rec["bid1"],rec["ask1"],rec["volume"],int(rec["valid"]),rec["reason"],record_type))
        db.commit()
        if rec["valid"]:
            if record_type == "initial_snapshot": stats["valid_initial_snapshots"] += 1
            else: stats["valid_recent_quotes"] += 1
            if record_type == "initial_snapshot":
                initial_times[symbol] = rec["quote_time"]
            elif rec["quote_time"] != initial_times.get(symbol):
                times[symbol].add(rec["quote_time"])
            stats["distinct_quote_times"] = len(times[symbol])
            stats["first_quote_time"] = stats["first_quote_time"] or rec["quote_time"]
            stats["last_quote_time"] = rec["quote_time"]
        if td is not None and record_type != "initial_snapshot":
            engine.now_fn = lambda: received
            observation = dict(source=source,symbol=symbol,trading_date=td.isoformat(),
                               bar_id=str(stats["received_updates"]),ts=rec["quote_time"],received_time=rec["received_time"],
                               last=rec["last"] if rec["valid"] else None,high=number(q.get("highest",rec["last"])),
                               closed=False,history=history,strategy_status=readiness)
            alert = engine.process_bar(observation)
            if alert:
                alert.update(quote_time=rec["quote_time"],received_time=rec["received_time"])
                summary["alerts"].append(alert)
                notify(alert,sound)
        elif record_type != "initial_snapshot":
            engine.conn.execute("DELETE FROM baselines WHERE source=? AND symbol=?", (source,symbol))
            engine.conn.commit()

    try:
        if mode == "demo":
            print("DEMO：以下为合成测试数据，不是真实市场价格。",flush=True)
            t0 = datetime(2026,9,10,9,30,tzinfo=BJ)
            calendar = {t0.date()+timedelta(days=i):(t0.date()+timedelta(days=i)).weekday()<5 for i in range(-20,10)}
            days = sorted(d for d,yes in calendar.items() if yes and d<=t0.date())[-6:]
            daily = [dict(id=i,datetime=datetime.combine(d,datetime.min.time(),BJ).isoformat(),high=103 if d==t0.date() else 100) for i,d in enumerate(days)]
            for i,price in enumerate([99,100,101,102,99,101]):
                qt = t0+timedelta(seconds=i)
                for symbol in config["symbols"]:
                    ingest(symbol,dict(instrument_id=symbol,expired=False,datetime=qt.isoformat(),
                                       last_price=price,highest=103,bid_price1=price-1,ask_price1=price+1,volume=i+1),
                           daily,calendar,qt.astimezone(UTC))
            summary["status"] = "demo_completed"
        else:
            api = api or build_live_api()
            summary["account_initialization"] = "completed"
            print("账户初始化已完成，正在获取行情。", flush=True)
            summary["stage"] = "quote_subscription"
            quotes = {}
            for s in config["symbols"]:
                q = quotes[s] = api.get_quote(s)
                ingest(s, q, [], {}, clock(), record_type="initial_snapshot")
            summary["quote_subscription"] = "completed"
            calendar, calendar_day = {}, None
            today = clock().astimezone(BJ).date()
            try:
                calendar = calendar_map(api.get_trading_calendar(today-timedelta(days=45),today+timedelta(days=15)))
                calendar_day = today
            except Exception:
                print("交易日历不可用：继续保存行情，暂停条件判断。",flush=True)
            summary["stage"] = "history_subscription"
            summary["history_subscription"] = "running"
            serials = {}
            for s in config["symbols"]:
                try:
                    serials[s] = api.get_kline_serial(s,86400,data_length=30)
                except Exception as exc:
                    serials[s] = None
                    summary.setdefault("history_error_types", {})[s] = type(exc).__name__
            summary["history_subscription"] = "completed" if all(v is not None for v in serials.values()) else "partial"
            summary["stage"] = "stream_wait"
            summary["stream_wait"] = "running"
            last_update = {s:None for s in quotes}
            started = time.monotonic()
            next_status = started
            while time.monotonic()-started < seconds:
                today = clock().astimezone(BJ).date()
                if calendar_day != today:
                    calendar_day = today
                    try:
                        calendar = calendar_map(api.get_trading_calendar(today-timedelta(days=45),today+timedelta(days=15)))
                    except Exception:
                        calendar = {}
                        print("交易日历不可用：继续保存行情，暂停条件判断。",flush=True)
                remaining = seconds-(time.monotonic()-started)
                if remaining <= 0:
                    break
                if api.wait_update(deadline=time.time()+min(1,remaining)):
                    for s,q in quotes.items():
                        if not api.is_changing(q) or not q.get("datetime"):
                            continue
                        serial = serials.get(s)
                        daily = records(serial) if serial is not None and api.is_serial_ready(serial) else []
                        ingest(s,q,daily,calendar,clock())
                        last_update[s] = time.monotonic()
                if time.monotonic() >= next_status:
                    print(" | ".join(f"{s}: 最新{summary['symbols'][s]['latest_observed_quote_time'] or '无'}，陈旧{summary['symbols'][s]['latest_observed_age_seconds'] if summary['symbols'][s]['latest_observed_age_seconds'] is not None else '-'}秒，原始{summary['symbols'][s]['raw_records']}条，流更新{summary['symbols'][s]['received_updates']}条，条件{'就绪' if summary['symbols'][s]['strategy_ready'] else '等待数据'}" for s in quotes),flush=True)
                    for s in quotes:
                        if last_update[s] is None or time.monotonic()-last_update[s] > config["max_age_seconds"]:
                            print(f"{s}: 尚无近期更新；不能据此区分休市与断流。",flush=True)
                    next_status = time.monotonic()+15
            values = summary["symbols"].values()
            if all(v["distinct_quote_times"]>=2 for v in values):
                summary["status"] = "quotes_verified"
            elif any(v["received_updates"] for v in values):
                summary["status"] = "partial_data"
            elif any(v["initial_snapshots"] for v in values):
                states = list(summary["market_state"].values())
                summary["status"] = "market_closed" if states and all(x == "outside_scheduled_hours" for x in states) else ("snapshot_only" if any(v["valid_initial_snapshots"] for v in values) else "awaiting_updates")
            else:
                summary["status"] = "no_data"
    except KeyboardInterrupt:
        summary["status"] = "interrupted"
    except Exception as exc:
        summary["status"] = "error"
        summary["error_type"] = type(exc).__name__
        print(f"采集未完成（{type(exc).__name__}）。请检查账户、权限和网络；不输出可能包含凭据的详细异常。",flush=True)
    finally:
        summary["stage"] = "finished"
        if summary.get("stream_wait") == "running":
            summary["stream_wait"] = "completed"
        if api is not None:
            try:
                api.close()
            except Exception:
                summary["close_error"] = True
        engine.close()
        raw.close()
        db.close()
        summary["duration_seconds"] = round(time.monotonic()-started,3)
        (run/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
        print(f"结果：{summary['status']}\n记录目录：{run}",flush=True)
    return summary

def main(argv=None):
    parser = argparse.ArgumentParser(description="只采集行情并提醒，不下单")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--demo",action="store_true")
    modes.add_argument("--live",action="store_true")
    parser.add_argument("--seconds",type=float,default=300)
    parser.add_argument("--config",type=Path,default=ROOT/"config.json")
    parser.add_argument("--output-root",type=Path,help="可选隔离输出根；省略时写入 runtime/state/tianqin-legacy")
    args = parser.parse_args(argv)
    try:
        result = collect("demo" if args.demo else "live",load_config(args.config),args.seconds,output_root=args.output_root)
        return 0 if result["status"] in {"demo_completed","quotes_verified"} else 2
    except (ValueError,OSError,TypeError) as exc:
        print(f"启动失败：{type(exc).__name__}；请检查配置和文件权限。",flush=True)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())

