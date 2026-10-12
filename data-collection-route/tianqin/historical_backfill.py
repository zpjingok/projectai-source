"""Download one commodity's continuous historical bars for research only."""
import argparse
import csv
import getpass
import json
import os
import time
import uuid
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parents[1]
COMMODITIES = {
    "DCE.p": {
        "label": "棕榈油",
        "main_continuous": "KQ.m@DCE.p",
        "weighted_index": "KQ.i@DCE.p",
    }
}
FREQUENCIES = {"1m": 60, "1d": 86400}


def parse_day(value):
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("日期请使用 YYYY-MM-DD，例如 2025-01-01") from exc


def safe_error_type(exc):
    """Avoid saving server text that could unexpectedly contain credentials."""
    raw = str(exc)
    lowered = raw.lower()
    if "不支持下载历史数据" in raw or "tq_dl" in lowered or "tqsdk-buy" in lowered:
        return "history_download_not_entitled"
    if "auth" in lowered or "login" in lowered or "密码" in raw:
        return "authentication_or_permission_failed"
    return type(exc).__name__


def csv_coverage(path):
    rows, first, last = 0, None, None
    with path.open("r", encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            stamp = row.get("datetime")
            if stamp:
                rows += 1
                first = first or stamp
                last = stamp
    return {"rows": rows, "first_bar_time": first, "last_bar_time": last}


def write_manifest(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def download_one(api, symbol, frequency, start, end, output):
    from tqsdk.tools import DataDownloader
    task = DataDownloader(api, symbol_list=symbol, dur_sec=FREQUENCIES[frequency],
                          start_dt=start, end_dt=end, csv_file_name=str(output))
    next_report = 0.0
    while not task.is_finished():
        api.wait_update()
        if time.monotonic() >= next_report:
            print(f"{symbol} {frequency}: {task.get_progress():.1f}%", flush=True)
            next_report = time.monotonic() + 5
    task._task.result()  # Surface asynchronous download errors instead of reporting success.
    return csv_coverage(output)


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读下载主力连续与加权指数历史K线，不下单")
    parser.add_argument("--commodity", choices=sorted(COMMODITIES), default="DCE.p")
    parser.add_argument("--start", type=parse_day, default=date(2025, 1, 1))
    parser.add_argument("--end", type=parse_day, default=date.today())
    args = parser.parse_args(argv)
    if args.start > args.end:
        parser.error("开始日期不能晚于结束日期")

    spec = COMMODITIES[args.commodity]
    run = (PROJECT_ROOT / "backTs" / "data" / "tqsdk" /
           f"{args.commodity.replace('.', '_')}_{args.start:%Y%m%d}_{args.end:%Y%m%d}_{uuid.uuid4().hex[:8]}")
    run.mkdir(parents=True, exist_ok=False)
    manifest_path = run / "manifest.json"
    manifest = {
        "purpose": "research_and_backtest_only", "status": "starting",
        "requested_commodity": args.commodity, "commodity_label": spec["label"],
        "requested_start": args.start.isoformat(), "requested_end": args.end.isoformat(),
        "downloaded_at_local": datetime.now().astimezone().isoformat(), "series": {},
        "limitations": [
            "主力连续与加权指数均为合成研究序列，不等同于一张可交易单合约。",
            "是否可下载、实际覆盖范围和缺失区间取决于天勤账户权限与数据源返回。",
            "下载完成后仍须核验交易日、夜盘、换月和缺失K线，才能用于回测。",
        ],
    }
    write_manifest(manifest_path, manifest)
    username = os.environ.get("TQ_AUTH_USERNAME") or input("TqSdk account: ").strip()
    password = os.environ.get("TQ_AUTH_PASSWORD") or getpass.getpass("TqSdk password (hidden): ")
    if not username or not password:
        manifest.update(status="failed", error_type="missing_credentials")
        write_manifest(manifest_path, manifest)
        print("未取得账户或密码；没有开始下载。", flush=True)
        return 2

    api = None
    try:
        from tqsdk import TqApi, TqAuth
        api = TqApi(auth=TqAuth(username, password), web_gui=False, debug=None, disable_print=True)
        manifest["status"] = "downloading"
        write_manifest(manifest_path, manifest)
        for series_name, symbol in (("main_continuous", spec["main_continuous"]),
                                    ("weighted_index", spec["weighted_index"])):
            for frequency in ("1m", "1d"):
                target = run / f"{series_name}_{frequency}.csv"
                print(f"开始：{series_name} / {frequency} / {symbol}", flush=True)
                try:
                    coverage = download_one(api, symbol, frequency, args.start, args.end, target)
                    manifest["series"][f"{series_name}_{frequency}"] = {
                        "symbol": symbol, "frequency": frequency, "file": target.name,
                        "status": "completed", **coverage,
                    }
                    write_manifest(manifest_path, manifest)
                except Exception as exc:
                    manifest["series"][f"{series_name}_{frequency}"] = {
                        "symbol": symbol, "frequency": frequency, "file": target.name,
                        "status": "failed", "error_type": safe_error_type(exc),
                    }
                    manifest["status"] = "failed"
                    write_manifest(manifest_path, manifest)
                    print(f"下载未完成：{series_name} / {frequency}（{safe_error_type(exc)}）", flush=True)
                    return 2
        manifest["status"] = "completed"
        write_manifest(manifest_path, manifest)
        print(f"下载完成。记录目录：{run}", flush=True)
        return 0
    except KeyboardInterrupt:
        manifest["status"] = "interrupted"
        write_manifest(manifest_path, manifest)
        print(f"已中断。已写入的文件仅作排障线索，不可直接用于回测。记录目录：{run}", flush=True)
        return 130
    except Exception as exc:
        manifest.update(status="failed", error_type=safe_error_type(exc))
        write_manifest(manifest_path, manifest)
        print(f"初始化或下载失败（{safe_error_type(exc)}）。记录目录：{run}", flush=True)
        return 2
    finally:
        password = None
        if api is not None:
            try:
                api.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
