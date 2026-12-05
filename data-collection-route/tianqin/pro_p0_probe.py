#!/usr/bin/env python3
"""P0 首日自动起点与可用性探测脚本（零全量 1m 下载，仅探 1d 全跨度 + 窄窗 1m + 换月清单 + ETF 复权校验）。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
sys.path.insert(0, str(TIANQIN_DIR))

from credentials import resolve_credentials
from tqsdk import TqApi, TqAuth

ARCHIVE_DIR = PROJECT_ROOT / "market-data" / "tq-pro-archive"
MANIFEST_DIR = ARCHIVE_DIR / "manifests"
CONT_QUOTES_DIR = MANIFEST_DIR / "cont_quotes"

TIER1_NEW = [
    "KQ.i@SHFE.rb", "KQ.i@SHFE.hc", "KQ.i@DCE.i",
    "KQ.i@SHFE.cu", "KQ.i@SHFE.al",
    "KQ.i@CZCE.MA", "KQ.i@CZCE.TA", "KQ.i@CZCE.FG", "KQ.i@DCE.eg",
    "KQ.i@DCE.m", "KQ.i@CZCE.SR", "KQ.i@DCE.c", "KQ.i@CZCE.CF",
    "KQ.i@CFFEX.IF", "KQ.i@CFFEX.IC", "KQ.i@CFFEX.T", "KQ.i@CFFEX.TL",
]
TIER2_NEW = [
    "KQ.i@CZCE.AP", "KQ.i@DCE.jd", "KQ.i@CZCE.CJ",
]
SPOT_INDICES = [
    "SSE.000016", "SSE.000300", "SSE.000905", "SSE.000852", "SSE.000001",
]
BROAD_ETFS = [
    "SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100", "SZSE.159915", "SSE.588000",
]
LEGACY_CONTRACTS = [
    ("DCE.i1405", datetime(2013, 10, 1), datetime(2014, 5, 31)),
    ("SHFE.rb1405", datetime(2013, 10, 1), datetime(2014, 5, 31)),
]


def _ns_to_iso(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).astimezone(SHANGHAI).isoformat()


def _ns_to_dt(ns: int) -> datetime:
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).astimezone(SHANGHAI).replace(tzinfo=None)


def _safe_series(api: TqApi, symbol: str, dur_sec: int, start_dt: datetime, end_dt: datetime, adj_type=None):
    try:
        kwargs = {"adj_type": adj_type} if adj_type is not None else {}
        df = api.get_kline_data_series(symbol, dur_sec, start_dt, end_dt, **kwargs)
        if df is None or len(df) == 0:
            return None, None
        clean = df.dropna(subset=["close"])
        if len(clean) == 0:
            return None, None
        return clean, None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _probe_symbol(api: TqApi, symbol: str, category: str, check_extra_windows: bool = False, check_etf_adj: bool = False) -> dict:
    rec: dict = {"symbol": symbol, "category": category}
    df_1d, err_1d = _safe_series(api, symbol, 86400, datetime(2010, 1, 1), datetime(2026, 12, 5))
    if err_1d:
        rec["status"] = "error"
        rec["error_1d"] = err_1d
        return rec
    if df_1d is None:
        rec["status"] = "empty"
        rec["1d_rows"] = 0
        return rec

    first_1d_ns = int(df_1d["datetime"].iloc[0])
    last_1d_ns = int(df_1d["datetime"].iloc[-1])
    first_dt = _ns_to_dt(first_1d_ns)
    rec["status"] = "ok"
    rec["1d_rows"] = int(len(df_1d))
    rec["1d_first"] = _ns_to_iso(first_1d_ns)
    rec["1d_last"] = _ns_to_iso(last_1d_ns)

    # 窄窗探测 1m（严格限制在 [first_day-3d, first_day+7d]，绝不请求全跨度 1m）
    win_start = first_dt - timedelta(days=3)
    win_end = first_dt + timedelta(days=7)
    df_1m, err_1m = _safe_series(api, symbol, 60, win_start, win_end)
    if err_1m:
        rec["1m_probe_error"] = err_1m
        rec["1m_first_in_1d_window"] = None
    elif df_1m is not None:
        rec["1m_first_in_1d_window"] = _ns_to_iso(int(df_1m["datetime"].iloc[0]))
        rec["1m_probe_rows"] = int(len(df_1m))
    else:
        rec["1m_first_in_1d_window"] = None
        rec["1m_probe_rows"] = 0

    if check_extra_windows:
        extra = {}
        for tag, s_dt, e_dt in [
            ("win_2018_01", datetime(2018, 1, 1), datetime(2018, 1, 15)),
            ("win_2022_04", datetime(2022, 4, 1), datetime(2022, 4, 20)),
            ("win_2024_01", datetime(2024, 1, 1), datetime(2024, 1, 15)),
        ]:
            d_ex, e_ex = _safe_series(api, symbol, 60, s_dt, e_dt)
            if e_ex:
                extra[tag] = {"error": e_ex}
            elif d_ex is not None:
                extra[tag] = {"rows": int(len(d_ex)), "first": _ns_to_iso(int(d_ex["datetime"].iloc[0]))}
            else:
                extra[tag] = {"rows": 0}
        rec["1m_extra_windows"] = extra

    if check_etf_adj:
        adj_res = {}
        for adj_label, adj_val in [("adj_B", "B"), ("adj_None", None)]:
            d1, e1 = _safe_series(api, symbol, 86400, datetime(2015, 1, 1), datetime(2026, 12, 5), adj_type=adj_val)
            dm, em = _safe_series(api, symbol, 60, datetime(2024, 1, 2), datetime(2024, 1, 10), adj_type=adj_val)
            min_price_1d = float(d1[["open", "high", "low", "close"]].min().min()) if d1 is not None else None
            min_price_1m = float(dm[["open", "high", "low", "close"]].min().min()) if dm is not None else None
            adj_res[adj_label] = {
                "1d_rows": int(len(d1)) if d1 is not None else 0,
                "1d_first": _ns_to_iso(int(d1["datetime"].iloc[0])) if d1 is not None else None,
                "1d_min_price": min_price_1d,
                "1d_all_positive": bool(min_price_1d is not None and min_price_1d > 0),
                "1m_2024_rows": int(len(dm)) if dm is not None else 0,
                "1m_all_positive": bool(min_price_1m is not None and min_price_1m > 0),
                "error": e1 or em,
            }
        rec["etf_adj_check"] = adj_res

    return rec


def main() -> int:
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    CONT_QUOTES_DIR.mkdir(parents=True, exist_ok=True)

    scope_path = TIANQIN_DIR / "index_scope.json"
    scope_data = json.loads(scope_path.read_text(encoding="utf-8"))
    existing_17 = [
        p["symbol"] for p in scope_data.get("products", [])
        if p.get("series_kind") == "weighted_index" and p.get("enabled", True)
    ]

    print(f"[P0] 核对现役期货指数 ({len(existing_17)} 个): {', '.join(existing_17)}", flush=True)

    cred_file = PROJECT_ROOT / "data-collection-route" / "新建文本文档.txt"
    user, pwd = resolve_credentials(default_file=cred_file)
    api = TqApi(auth=TqAuth(user, pwd), disable_print=True)

    try:
        all_futures = []
        seen = set()
        for cat, lst in [("existing_17", existing_17), ("tier1_new", TIER1_NEW), ("tier2_new", TIER2_NEW)]:
            for s in lst:
                if s not in seen:
                    seen.add(s)
                    all_futures.append((s, cat))

        futures_results = []
        cont_quotes_summary = {}
        for idx, (sym, cat) in enumerate(all_futures, 1):
            print(f"[P0 期货 {idx}/{len(all_futures)}] 探测 {sym} ({cat})...", flush=True)
            res = _probe_symbol(api, sym, cat)
            futures_results.append(res)

            # 拉取 KQ.m@ 换月清单
            m_sym = sym.replace("KQ.i@", "KQ.m@")
            try:
                cq = api.query_his_cont_quotes(m_sym, n=1000)
                if cq is not None and len(cq) > 0:
                    cq_records = cq.to_dict(orient="records")
                    for r in cq_records:
                        if "date" in r and hasattr(r["date"], "isoformat"):
                            r["date"] = r["date"].isoformat()
                        else:
                            r["date"] = str(r.get("date", ""))
                    out_file = CONT_QUOTES_DIR / f"{sym.replace('KQ.i@', '').replace('.', '_')}.json"
                    out_file.write_text(json.dumps(cq_records, ensure_ascii=False, indent=2), encoding="utf-8")
                    cont_quotes_summary[sym] = {
                        "count": len(cq_records),
                        "first_date": cq_records[0]["date"],
                        "last_date": cq_records[-1]["date"],
                        "file": str(out_file.relative_to(PROJECT_ROOT)),
                    }
                else:
                    cont_quotes_summary[sym] = {"count": 0}
            except Exception as exc:
                cont_quotes_summary[sym] = {"error": f"{type(exc).__name__}: {exc}"}

        spot_results = []
        for sym in SPOT_INDICES:
            print(f"[P0 现货指数] 探测 {sym}...", flush=True)
            spot_results.append(_probe_symbol(api, sym, "spot_index", check_extra_windows=True))

        etf_results = []
        for sym in BROAD_ETFS:
            print(f"[P0 宽基ETF] 探测 {sym} (含 adj_B / adj_None 校验)...", flush=True)
            etf_results.append(_probe_symbol(api, sym, "broad_etf", check_extra_windows=True, check_etf_adj=True))

        legacy_results = []
        for sym, s_dt, e_dt in LEGACY_CONTRACTS:
            print(f"[P0 老合约抽测] {sym} ({s_dt.date()} ~ {e_dt.date()})...", flush=True)
            d1, e1 = _safe_series(api, sym, 86400, s_dt, e_dt)
            d5, e5 = _safe_series(api, sym, 300, s_dt, e_dt)
            legacy_results.append({
                "symbol": sym,
                "1d_rows": int(len(d1)) if d1 is not None else 0,
                "1d_first": _ns_to_iso(int(d1["datetime"].iloc[0])) if d1 is not None else None,
                "1d_error": e1,
                "5m_rows": int(len(d5)) if d5 is not None else 0,
                "5m_first": _ns_to_iso(int(d5["datetime"].iloc[0])) if d5 is not None else None,
                "5m_error": e5,
            })

        manifest = {
            "generated_at": datetime.now(timezone.utc).astimezone(SHANGHAI).isoformat(timespec="seconds"),
            "existing_17_symbols": existing_17,
            "futures_count": len(futures_results),
            "futures": futures_results,
            "cont_quotes_summary": cont_quotes_summary,
            "spot_indices": spot_results,
            "broad_etfs": etf_results,
            "legacy_2014_contracts": legacy_results,
        }
        out_path = MANIFEST_DIR / "p0_earliest_manifest.json"
        out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[P0 完成] 清单已写入 {out_path}", flush=True)
        return 0
    finally:
        api.close()


if __name__ == "__main__":
    raise SystemExit(main())
