"""Model Review (模型复盘) backend: cards from the live monitor, frozen review datasets, judgments, filing.

Layout (one folder per model version, so each evolved version keeps its own record):
    strategy-research-v2/MR-模型复盘/<version_id>/
        cards/<card_id>.json   frozen card: dataset ids, trigger, gate strips, re-mark table, model trade
        judgments.jsonl        append-only events: label / reasons / note / re-marked entry (latest wins)
        filings.jsonl          append-only events: samples filed from a card

Rules:
- A card is one event: same symbol + micro bar + side; several TF pairs that fired together are merged.
- Bars after the decision bar, the model trade and the re-mark table are only returned once the card is judged.
- Review datasets are immutable content-addressed snapshots (live_market_snapshots), so filed samples point
  at exactly the bars that were reviewed and go through the normal sample save path.
- The model trade is the paper ledger's own numbers; only signals the ledger never accepted are re-simulated.
"""
from __future__ import annotations

import copy
import importlib
import json
import math
import re
import threading
import time
from collections import OrderedDict, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import live_market_snapshots
import live_monitor_bridge
import model_review_engine as mre

importlib.reload(live_monitor_bridge)

MR_DIRNAME = "MR-模型复盘"
LABELS = ("good", "bad", "soso", "question", "clear")  # good/bad/soso kept for read compatibility only
# question = 📌 bookmarked; note = notes / ratings / pens saved without a bookmark (ZPJ 2026-11-16); clear = wipe.
WRITE_LABELS = ("question", "clear", "note")
# Entry and exit are rated separately (ZPJ 2026-11-16, D-44 revised): good = the signal looks like the way I trade,
# the entry / exit I want; not_good = it does not (kept as a counter-example); not_sure = can't tell. Rated with the
# result in view: a label on the sample, not a test of ZPJ's foresight.
RATINGS = ("good", "not_good", "not_sure")
# 「转入 NiceTrend」: several signals of one move become one 行情演变 case (then synced into the sub-studies).
NICETREND_SID = "STR-V2-0015"
_EVO_ROLE = {"trend_context": "evolution_trend_ma", "pullback_end_evidence": "evolution_entry_ma",
             "post_entry_evolution": "evolution_exit_ma"}
RIVER_LABELS = {
    "all_aligned_with_river": "🌊 顺大河共振 (MA20/35与MA120/168/300同向)",
    "inside_river_tangle": "🌀 大均线内部穿插过渡 (Inside River)",
    "counter_river_headwind": "🚫 逆大河压制 (MA120/168/300逆向盖板)",
}
HYPOTHESIS_STATUSES = ("falsified", "candidate", "validated", "merged")
TF_SECONDS = {"1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
              "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400,
              "2d": 172800, "4d": 345600, "5d": 432000, "8d": 691200, "20d": 1728000, "1w": 604800,
              "s30m": 1800, "s60m": 3600, "s120m": 7200, "s240m": 14400}
RUN49_GATE_OPPORTUNITY_COST: dict[str, dict[str, Any]] = {
    "conv": {"run49_n": 86, "run49_net1t_avg_r": -0.266, "run49_verdict": "强保护层 (Run 49 全品种 Net1t -0.266R/笔，拦截显著负期望)"},
    "f1": {"run49_n": 1278, "run49_net1t_avg_r": -0.019, "run49_verdict": "有效过滤层 (Run 49 全品种 Net1t -0.019R/笔，扣费后负期望)"},
    "s1": {"run49_n": 1706, "run49_net1t_avg_r": -0.007, "run49_verdict": "有效过滤层 (Run 49 全品种 Net1t -0.007R/笔，防凌空追单)"},
    "sync": {"run49_n": 8982, "run49_net1t_avg_r": 0.020, "run49_verdict": "核心提纯层 (Run 49 全品种 Net1t +0.020R/笔，远低于正选 +0.076R)"},
    "kbar": {"run49_n": 2306, "run49_net1t_avg_r": 0.065, "run49_verdict": "中性保护层 (Run 49 全品种 Net1t +0.065R/笔，保护顺势收盘确认)"},
    "f0": {"run49_n": 2591, "run49_net1t_avg_r": 0.086, "run49_verdict": "止损后12根内放宽 f0 (PS1) 挽回174笔 V反 (+0.395R±0.164R)，候选观察"},
    "f2": {"run49_n": 764, "run49_net1t_avg_r": 0.115, "run49_verdict": "止损后放宽 f2 (PS2) 在 Unified 下倒亏 -0.49R，严禁放宽防横盘"},
    "s3": {"run49_n": 4226, "run49_net1t_avg_r": 0.109, "run49_verdict": "深扇区 >1.2ATR 已由 D1 (Min3_5MA) 择优回收"},
}
MICRO_BEFORE = 1200      # enough history for the workbench's MA600 on the review window
MICRO_AFTER = 180        # run 48 unlim_runner exits have no hold limit; ledger max is 157 bars (2026-11-09)
MACRO_BEFORE = 600
GATE_BARS = 300          # gate strips cover this many bars up to the trigger
REMARK_BEFORE, REMARK_AFTER = 100, 48
_SH = timezone(timedelta(hours=8))
_ID = re.compile(r"^live_[A-Za-z0-9_]+_(?:\d+m|\d+d|1w)_\d{9,11}_(?:long|short)$")
_LOCK = threading.Lock()
_LOCK_ENGINE = threading.Lock()


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _atomic_write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _append(path: Path, event: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def _events(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _now() -> str:
    return datetime.now(_SH).isoformat(timespec="seconds")


REFREEZE_SEC = 300  # the live monitor polls every 5 minutes


def _card_datasets(card: dict) -> dict:
    """dataset id -> timeframe for the card's frozen micro and macro charts."""
    return {card["micro"]["dataset_id"]: card["micro"]["tf"], **{m["dataset_id"]: m["tf"] for m in card["macros"]}}


def _age_sec(stamp: str | None) -> float:
    try:
        return (datetime.now(_SH) - datetime.fromisoformat(str(stamp))).total_seconds()
    except (TypeError, ValueError):
        return float("inf")


def version_from_engine(eng: dict[str, Any]) -> dict[str, Any]:
    """Model version = the engine that produced a signal (run + entry + filter + exit + position modes)."""
    run = str(eng.get("run") or "")
    m = re.search(r"_(\d+)_", run)
    run_no = m.group(1) if m else run.lower().replace("run", "").strip("_ -") or run
    vid = f"run{run_no}_{eng.get('entry_mode')}_{eng.get('sideways_filter')}_{eng.get('exit_mode')}_{eng.get('position_mode')}"
    return {"id": re.sub(r"[^A-Za-z0-9_]", "_", vid), "engine": eng,
            "label": f"run {run_no} · {eng.get('entry_mode')} + {eng.get('sideways_filter')} + {eng.get('exit_mode')} + {eng.get('position_mode')}"}


def version(project: Path) -> dict[str, Any]:
    """The monitor's current version (from its config)."""
    return version_from_engine(mre.engine_config(project))


def version_dir(project: Path, research_root: Path, version_id: str) -> Path:
    return Path(research_root) / MR_DIRNAME / version_id


def card_id_for(symbol: str, micro_tf: str, signal_time: int, direction: str) -> str:
    return f"live_{re.sub(r'[^A-Za-z0-9]', '_', symbol)}_{micro_tf}_{int(signal_time)}_{direction}"


def _candidates_3gear_data(project: Path) -> dict[str, list[dict]]:
    cand_path = Path(project) / "strategy-research-v2" / MR_DIRNAME / "candidates_3gear_signals.json"
    data = _read_json(cand_path, {})
    return {
        "signals": list(data.get("signals") or []),
        "positions": list(data.get("positions") or []),
    }


HIGH_RETURN_REVIEW_STRATEGIES = (
    "Run48_Base",
    "NR-P1_B3B_X1d",
    "NR-P1_B3B_LC6",
    "P-G10m_Char1v2_R2",
    "P-G10m_Char1v1_R2",
    "P-G10m_StepBE_W25",
    "ZP-5m10m_Skip510",
    "ZP-5m10m_LC6",
    "P-G120_Tiered",
    "P-G120",
    "U3-Wave_Tiered",
    "S-B1_StepBE_W25",
    "F-SB1_StepBE",
    "P-H05",
    "WTA-E0_ZC3T_Slope",
    "WTA-Onset_ZC3T_Slope",
    "ZC510_All_NonCR_Wait3R",
    "ZC510_All_NonCR_BigA2_Wait3R",
)


def _shadow_ledger_data_uncached(project: Path) -> dict[str, Any]:
    shadow_path = Path(project) / "live_monitor" / "state" / "shadow_strategy_ledgers.json"
    exit_path = Path(project) / "live_monitor" / "state" / "shadow_exit_ledgers.json"
    data = _read_json(shadow_path, {})
    exit_data = _read_json(exit_path, {})

    cap7_sig_ids: set[str] = set()
    cap7_card_ids: set[str] = set()
    xch3_by_signal: dict[str, dict[str, Any]] = {}
    xch3_by_card_id: dict[str, dict[str, Any]] = {}
    for scope_name in ("forward_since_2026_11_09", "rolling_window"):
        cap7_sec = data.get("portfolio_ledgers", {}).get(scope_name, {}).get("PORT_Core3_XCH3_Cap7", {})
        for p in list(cap7_sec.get("closed_positions", [])) + list(cap7_sec.get("open_positions", [])):
            sid = p.get("signal_id")
            if sid:
                cap7_sig_ids.add(str(sid))
                if str(sid) not in xch3_by_signal:
                    xch3_by_signal[str(sid)] = {
                        "ret_r": p.get("ret_r"),
                        "exit_reason": p.get("exit_reason"),
                        "exit_time": p.get("exit_time"),
                        "exit_price": p.get("exit_price"),
                    }
            sym = p.get("symbol") or p.get("sym")
            micro_tf = p.get("micro_tf")
            sig_t = int(p.get("signal_time") or p.get("entry_ts") or 0)
            direction = p.get("direction") or ("long" if (p.get("side") or 0) > 0 else "short")
            if sym and micro_tf and sig_t and direction:
                cid = card_id_for(sym, micro_tf, sig_t, direction)
                cap7_card_ids.add(cid)
                if cid not in xch3_by_card_id:
                    xch3_by_card_id[cid] = {
                        "ret_r": p.get("ret_r"),
                        "exit_reason": p.get("exit_reason"),
                        "exit_time": p.get("exit_time"),
                        "exit_price": p.get("exit_price"),
                    }

    for scope_name in ("forward_since_2026_11_09", "rolling_window"):
        xch3_sec = exit_data.get(scope_name, {}).get("X-CH3", {})
        for p in list(xch3_sec.get("closed_positions", [])) + list(xch3_sec.get("open_positions", [])):
            sid = p.get("signal_id")
            sym = p.get("symbol") or p.get("sym")
            micro_tf = p.get("micro_tf")
            sig_t = int(p.get("signal_time") or p.get("entry_ts") or 0)
            direction = p.get("direction") or ("long" if (p.get("side") or 0) > 0 else "short")
            if sid and str(sid) not in xch3_by_signal:
                xch3_by_signal[str(sid)] = {
                    "ret_r": p.get("ret_r"),
                    "exit_reason": p.get("exit_reason"),
                    "exit_time": p.get("exit_time"),
                    "exit_price": p.get("exit_price"),
                }
            if sym and micro_tf and sig_t and direction:
                cid = card_id_for(sym, micro_tf, sig_t, direction)
                if cid not in xch3_by_card_id:
                    xch3_by_card_id[cid] = {
                        "ret_r": p.get("ret_r"),
                        "exit_reason": p.get("exit_reason"),
                        "exit_time": p.get("exit_time"),
                        "exit_price": p.get("exit_price"),
                    }

    strategy_by_card_id: dict[str, str] = {}
    strategies_by_card_id: dict[str, list[str]] = defaultdict(list)
    signals: list[dict[str, Any]] = []
    positions: list[dict[str, Any]] = []
    rw = data.get("standalone_strategies", {}).get("rolling_window", {})
    fw = data.get("standalone_strategies", {}).get("forward_since_2026_11_09", {})
    for strat_code in HIGH_RETURN_REVIEW_STRATEGIES:
        seen_strat_keys: set[tuple[str, str, int, int]] = set()
        trades: list[dict[str, Any]] = []
        for scope_sec in (fw.get(strat_code, {}), rw.get(strat_code, {})):
            if not isinstance(scope_sec, dict):
                continue
            if strat_code == "Run48_Base":
                scope_trades = list(scope_sec.get("open_positions", [])) + list(scope_sec.get("closed_positions", []))
            else:
                scope_trades = list(scope_sec.get("xch3_open_positions", scope_sec.get("open_positions", []))) + list(
                    scope_sec.get("xch3_closed_positions", scope_sec.get("closed_positions", []))
                )
            for p in scope_trades:
                sym = p.get("symbol") or p.get("sym")
                micro_tf = p.get("micro_tf")
                sig_t = int(p.get("signal_time") or p.get("entry_ts") or 0)
                if not sym or not micro_tf or not sig_t:
                    continue
                side = int(p.get("side") or (1 if p.get("direction") == "long" else -1))
                tkey = (str(sym), str(micro_tf), sig_t, side)
                if tkey in seen_strat_keys:
                    continue
                seen_strat_keys.add(tkey)
                trades.append(p)
        for p in trades:
            sym = p.get("symbol") or p.get("sym")
            micro_tf = p.get("micro_tf")
            macro_tf = p.get("macro_tf") or micro_tf
            sig_t = int(p.get("signal_time") or p.get("entry_ts") or 0)
            if not sym or not micro_tf or not sig_t:
                continue
            side = int(p.get("side") or (1 if p.get("direction") == "long" else -1))
            direction = "long" if side > 0 else "short"
            cid = card_id_for(sym, micro_tf, sig_t, direction)
            if cid not in strategy_by_card_id:
                strategy_by_card_id[cid] = strat_code
            if strat_code not in strategies_by_card_id[cid]:
                strategies_by_card_id[cid].append(strat_code)
            if strat_code == "Run48_Base":
                continue
            pair = p.get("pair") or f"{macro_tf}->{micro_tf}"
            sig_id = str(p.get("signal_id") or f"{sym}_{pair}_{sig_t}_{side}")
            xch3_info = {
                "ret_r": p.get("ret_r"),
                "exit_reason": p.get("exit_reason"),
                "exit_time": p.get("exit_time"),
                "exit_price": p.get("exit_price"),
            }
            if sig_id not in xch3_by_signal:
                xch3_by_signal[sig_id] = xch3_info
            if cid not in xch3_by_card_id:
                xch3_by_card_id[cid] = xch3_info
            branch = str(p.get("branch") or "")
            is_open = bool(p.get("still_open") or p.get("status") == "OPEN")
            tick_sz = float(p.get("tick_size") or 1.0)
            risk_pts = float(p.get("risk") or 0.0)
            stop_ticks_val = float(p.get("stop_ticks") or ((risk_pts / tick_sz) if tick_sz > 0 and risk_pts > 0 else 999.0))

            sig = {
                "signal_id": sig_id,
                "symbol": sym,
                "contract_id": p.get("contract_id") or ("tianqin:" + sym if not sym.startswith("tianqin:") else sym),
                "name": p.get("name") or sym,
                "timeframe": micro_tf,
                "micro_tf": micro_tf,
                "macro_tf": macro_tf,
                "signal_time": sig_t,
                "direction": direction,
                "pair_role": pair,
                "risk_points": risk_pts,
                "entry_price": float(p.get("entry_p") or p.get("entry_price") or 0.0),
                "sl_price": float(p.get("sl_p") or 0.0),
                "tick_size": tick_sz,
                "stop_ticks": stop_ticks_val,
                "highlight_mas": {"sync_turning": [3, 5], "trend_backbone": [20, 35, 60]},
                "strategy_id": strat_code,
                "metrics": {
                    "strategy_id": strat_code,
                    "pair_role": pair,
                    "macro_tf": macro_tf,
                    "micro_tf": micro_tf,
                    "river_state": p.get("river_state") or "all_aligned_with_river",
                    "is_surge": bool(p.get("is_surge")),
                    "stop_ticks": stop_ticks_val,
                    "tick_size": tick_sz,
                    "risk_points": risk_pts,
                    "dist_m20": float(p.get("dist_m20") or 0.0) if p.get("dist_m20") is not None else None,
                    "is_h05_entry": (strat_code == "P-H05"),
                    "h05_branch": branch if strat_code == "P-H05" else None,
                    "is_3gear_entry": ("Single:" in pair or strat_code in ("P-G120", "P-G120_Tiered", "P-G10m", "P-G10m_StepBE_W25", "P-G10m_Char1v2_R2", "P-G10m_Char1v1_R2")),
                    "is_drl_entry": (strat_code == "P-DRL"),
                    "is_se2_entry": (strat_code == "S-E2_2L3L"),
                    "is_sb1_entry": (strat_code in ("S-B1_Intra", "S-B1_StepBE_W25", "F-SB1_StepBE")),
                    "is_mfan_entry": (strat_code == "M-Fan_Onset"),
                    "is_mchan_entry": (strat_code == "M-Chan_Turn"),
                    "is_nrp1_entry": (strat_code in ("NR-P1_B3B_LC6", "NR-P1_B3B_X1d")),
                    "is_zp_entry": (strat_code in ("ZP-5m10m_LC6", "ZP-5m10m_Skip510")),
                    "is_u3_entry": (strat_code == "U3-Wave_Tiered"),
                    "is_wta_entry": (strat_code in ("WTA-E0_ZC3T_Slope", "WTA-Onset_ZC3T_Slope")),
                    "is_zc510_entry": (strat_code in ("ZC510_All_NonCR_Wait3R", "ZC510_All_NonCR_BigA2_Wait3R")),
                    "gear": p.get("gear"),
                    "gear_branch": branch,
                    "gear_label": (
                        f"🌿深扇区 {branch}" if strat_code == "P-H05"
                        else (f"🚀NR-P1 {branch}" if strat_code in ("NR-P1_B3B_LC6", "NR-P1_B3B_X1d")
                        else (f"🏔️微谷ZP {branch}" if strat_code in ("ZP-5m10m_LC6", "ZP-5m10m_Skip510")
                        else (f"⏱️10m齿轮 {branch}" if strat_code in ("P-G10m", "P-G10m_StepBE_W25", "P-G10m_Char1v2_R2", "P-G10m_Char1v1_R2")
                        else (f"⚙️120m齿轮 {branch}" if strat_code in ("P-G120", "P-G120_Tiered")
                        else (f"🌊U3共振 {branch}" if strat_code == "U3-Wave_Tiered"
                        else (f"⚡WTA起爆 {branch}" if strat_code in ("WTA-E0_ZC3T_Slope", "WTA-Onset_ZC3T_Slope")
                        else (f"🌀ZC510 {branch}" if strat_code in ("ZC510_All_NonCR_Wait3R", "ZC510_All_NonCR_BigA2_Wait3R")
                        else (f"🧩分形B1 {branch}" if strat_code == "F-SB1_StepBE"
                        else (f"⚡S日内B1 {branch}" if strat_code in ("S-B1_Intra", "S-B1_StepBE_W25")
                        else (f"🎯下钻 {branch}" if strat_code == "P-DRL"
                        else (f"📐S严选 {branch}" if strat_code == "S-E2_2L3L"
                        else (f"🌈扇形首根 {branch}" if strat_code == "M-Fan_Onset"
                        else (f"🛤️轨道拐头 {branch}" if strat_code == "M-Chan_Turn" else branch)))))))))))))
                    ),
                    "in_core3_cap7": (sig_id in cap7_sig_ids),
                },
            }
            signals.append(sig)

            pos_item = {
                "signal_id": sig_id,
                "symbol": sym,
                "contract_id": sig["contract_id"],
                "name": sig["name"],
                "timeframe": micro_tf,
                "micro_tf": micro_tf,
                "macro_tf": macro_tf,
                "signal_time": sig_t,
                "direction": direction,
                "entry_price": float(p.get("entry_p") or p.get("entry_price") or 0.0),
                "sl_price": float(p.get("sl_p") or 0.0),
                "risk_points": float(p.get("risk") or 0.0),
                "exit_time": None if is_open else p.get("exit_time"),
                "exit_price": None if is_open else p.get("exit_price"),
                "last_time": p.get("last_bar_time") or p.get("exit_time"),
                "last_price": p.get("current_price") or p.get("last_price") or p.get("exit_price"),
                "ret_r": p.get("ret_r"),
                "exit_reason": p.get("exit_reason"),
                "hold_bars": p.get("bars_held"),
                "status": "open" if is_open else "closed",
                "_status": "open" if is_open else "closed",
                "strategy_tag": strat_code,
                "in_core3_cap7": (sig_id in cap7_sig_ids),
                "xch3": xch3_by_signal.get(sig_id),
            }
            positions.append(pos_item)

    return {
        "signals": signals,
        "positions": positions,
        "cap7_signal_ids": cap7_sig_ids,
        "cap7_card_ids": cap7_card_ids,
        "xch3_by_signal": xch3_by_signal,
        "xch3_by_card_id": xch3_by_card_id,
        "strategy_by_card_id": strategy_by_card_id,
        "strategies_by_card_id": dict(strategies_by_card_id),
    }


_FILE_CACHE: dict[tuple, tuple[tuple, Any]] = {}


def _files_token(paths: list[Path]) -> tuple:
    out = []
    for p in paths:
        try:
            st = p.stat()
            out.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((str(p), None))
    return tuple(out)


def _cached_on_files(name: str, project: Path, paths: list[Path], build: Callable[[], Any]) -> Any:
    """Reuse build() until one of its input files changes (shared, read-only result: callers must not mutate it)."""
    key = (name, str(project))
    token = _files_token(paths)
    hit = _FILE_CACHE.get(key)
    if hit and hit[0] == token:
        return hit[1]
    value = build()
    _FILE_CACHE[key] = (token, value)
    return value


def _shadow_ledger_data(project: Path) -> dict[str, Any]:
    paths = [
        Path(project) / "live_monitor" / "state" / "shadow_strategy_ledgers.json",
        Path(project) / "live_monitor" / "state" / "shadow_exit_ledgers.json",
    ]
    return _cached_on_files("shadow_ledger", project, paths, lambda: _shadow_ledger_data_uncached(project))


def _ledger_inputs(project: Path) -> list[Path]:
    return [
        Path(project) / "live_monitor" / "state" / "positions.json",
        Path(project) / "live_monitor" / "state" / "shadow_strategy_ledgers.json",
        Path(project) / "live_monitor" / "state" / "shadow_exit_ledgers.json",
        Path(project) / "strategy-research-v2" / MR_DIRNAME / "candidates_3gear_signals.json",
    ]


def _ledger_by_signal(project: Path) -> dict[str, dict]:
    return _cached_on_files("ledger", project, _ledger_inputs(project), lambda: _ledger_by_signal_uncached(project))


def live_events(project: Path) -> list[dict]:
    """Live monitor signals merged into events (same symbol + micro bar + side), newest first. Shared, read-only."""
    paths = _ledger_inputs(project) + [Path(project) / "live_monitor" / "state" / "signals_index.json",
                                        Path(project) / "live_monitor" / "config.json"]
    return _cached_on_files("events", project, paths, lambda: _live_events_uncached(project))


def _ledger_by_signal_uncached(project: Path) -> dict[str, dict]:
    pos = _read_json(Path(project) / "live_monitor" / "state" / "positions.json", {})
    raw_open = pos.get("open_positions") or []
    rows = list(raw_open.values()) if isinstance(raw_open, dict) else list(raw_open)
    out = {}
    for p in rows:
        out[p.get("signal_id")] = {**p, "_status": "open"}
    for p in pos.get("closed_positions") or []:
        out[p.get("signal_id")] = {**p, "_status": "closed"}
    for p in _candidates_3gear_data(project)["positions"]:
        sid = p.get("signal_id")
        if sid and sid not in out:
            out[sid] = {**p, "_status": p.get("_status", "closed")}
    shadow = _shadow_ledger_data(project)
    for p in shadow["positions"]:
        sid = p.get("signal_id")
        if sid and sid not in out:
            out[sid] = p
        elif sid and sid in out:
            if p.get("strategy_tag") and not out[sid].get("strategy_tag"):
                out[sid]["strategy_tag"] = p["strategy_tag"]
            if p.get("xch3") and not out[sid].get("xch3"):
                out[sid]["xch3"] = p["xch3"]
            if p.get("in_core3_cap7"):
                out[sid]["in_core3_cap7"] = True
    xch3_map = shadow.get("xch3_by_signal", {})
    cap7_set = shadow.get("cap7_signal_ids", set())
    for sid, p in out.items():
        if sid in xch3_map and not p.get("xch3"):
            p["xch3"] = xch3_map[sid]
        if sid in cap7_set:
            p["in_core3_cap7"] = True
    return out


def _live_events_uncached(project: Path) -> list[dict]:
    sigs = list(_read_json(Path(project) / "live_monitor" / "state" / "signals_index.json", {}).get("signals", []))
    sigs.extend(_candidates_3gear_data(project)["signals"])
    sigs.extend(_shadow_ledger_data(project)["signals"])
    eng_cfg = mre.engine_config(project)
    exclude_cr = bool(eng_cfg.get("exclude_counter_river", True))
    small_min_stop_ticks = float(eng_cfg.get("small_min_stop_ticks", 0.0) or 0.0)
    ledger = _ledger_by_signal(project)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for s in sigs:
        m = s.get("metrics") or {}
        if exclude_cr and m.get("river_state") == "counter_river_headwind":
            continue
        micro_tf = s.get("micro_tf") or s.get("timeframe")
        if small_min_stop_ticks > 0 and micro_tf in ("30m", "15m", "10m", "5m", "3m") and s.get("strategy_id") != "S-E2_2L3L":
            eff_min_ticks = (
                8.0
                if s.get("strategy_id") in ("ZP-5m10m_LC6", "ZP-5m10m_Skip510", "NR-P1_B3B_LC6", "NR-P1_B3B_X1d")
                else small_min_stop_ticks
            )
            stop_ticks = float(
                m.get("stop_ticks")
                or (
                    float(m.get("risk_points") or s.get("risk_points") or 0.0) / float(m.get("tick_size") or 1.0)
                    if float(m.get("tick_size") or 0.0) > 0
                    else 999.0
                )
            )
            if stop_ticks < eff_min_ticks - 1e-9:
                continue
        if not s.get("symbol") or micro_tf not in TF_SECONDS or s.get("signal_time") is None:
            continue
        groups[(s["symbol"], micro_tf, int(s["signal_time"]), s.get("direction"))].append(s)
    shadow_data = _shadow_ledger_data(project)
    strat_priority = {name: i for i, name in enumerate(HIGH_RETURN_REVIEW_STRATEGIES)}
    events = []
    shadow_strats = (set(HIGH_RETURN_REVIEW_STRATEGIES) - {"Run48_Base"}) | {
        "P-G10m", "P-DRL", "S-E2_2L3L", "S-B1_Intra", "M-Fan_Onset", "M-Chan_Turn",
    }
    for (symbol, micro_tf, t, direction), group in groups.items():
        group.sort(key=lambda s: (
            1 if ((s.get("metrics") or {}).get("is_3gear_entry") or s.get("strategy_id") in shadow_strats) else 0,
            TF_SECONDS.get(s.get("macro_tf"), 0),
        ))
        cid = card_id_for(symbol, micro_tf, t, direction)
        pairs = [{"macro_tf": s.get("macro_tf"), "signal_id": s.get("signal_id"), "pair_role": s.get("pair_role") or "",
                  "in_ledger": s.get("signal_id") in ledger} for s in group]
        v = version_from_engine(mre.signal_engine(project, group[0]))
        m0 = group[0].get("metrics") or {}
        s_3g = next((s for s in group if (s.get("metrics") or {}).get("is_3gear_entry")), None)
        m_3g = (s_3g.get("metrics") or {}) if s_3g else {}
        s_h05 = next((s for s in group if (s.get("metrics") or {}).get("is_h05_entry")), None)
        m_h05 = (s_h05.get("metrics") or {}) if s_h05 else {}
        s_g10m = next((s for s in group if (s.get("metrics") or {}).get("is_g10m_entry") or (s.get("metrics") or {}).get("strategy_id") in ("P-G10m", "P-G10m_StepBE_W25", "P-G10m_Char1v2_R2", "P-G10m_Char1v1_R2")), None)
        s_drl = next((s for s in group if (s.get("metrics") or {}).get("strategy_id") == "P-DRL"), None)
        s_se2 = next((s for s in group if (s.get("metrics") or {}).get("strategy_id") == "S-E2_2L3L"), None)
        s_sb1 = next((s for s in group if (s.get("metrics") or {}).get("is_sb1_entry") or (s.get("metrics") or {}).get("strategy_id") in ("S-B1_Intra", "S-B1_StepBE_W25", "F-SB1_StepBE")), None)
        s_mfan = next((s for s in group if (s.get("metrics") or {}).get("strategy_id") == "M-Fan_Onset"), None)
        s_mchan = next((s for s in group if (s.get("metrics") or {}).get("strategy_id") == "M-Chan_Turn"), None)
        s_nrp1 = next((s for s in group if (s.get("metrics") or {}).get("is_nrp1_entry") or (s.get("metrics") or {}).get("strategy_id") in ("NR-P1_B3B_LC6", "NR-P1_B3B_X1d")), None)
        s_zp = next((s for s in group if (s.get("metrics") or {}).get("is_zp_entry") or (s.get("metrics") or {}).get("strategy_id") in ("ZP-5m10m_LC6", "ZP-5m10m_Skip510")), None)
        s_u3 = next((s for s in group if (s.get("metrics") or {}).get("is_u3_entry") or (s.get("metrics") or {}).get("strategy_id") == "U3-Wave_Tiered"), None)
        s_wta = next((s for s in group if (s.get("metrics") or {}).get("is_wta_entry") or (s.get("metrics") or {}).get("strategy_id") in ("WTA-E0_ZC3T_Slope", "WTA-Onset_ZC3T_Slope")), None)
        s_zc510 = next((s for s in group if (s.get("metrics") or {}).get("is_zc510_entry") or (s.get("metrics") or {}).get("strategy_id") in ("ZC510_All_NonCR_Wait3R", "ZC510_All_NonCR_BigA2_Wait3R")), None)
        raw_strats: list[str] = []
        for s in group:
            sid_tag = str(s.get("strategy_id") or "").strip()
            if sid_tag:
                raw_strats.append(sid_tag)
            elif s.get("signal_id") in ledger or (s.get("metrics") or {}).get("strategy_run"):
                raw_strats.append("Run48_Base")
        for sid_tag in shadow_data.get("strategies_by_card_id", {}).get(cid, []):
            raw_strats.append(str(sid_tag))
        strategies = sorted(dict.fromkeys(x for x in raw_strats if x), key=lambda name: (strat_priority.get(name, 999), raw_strats.index(name)))
        if not strategies:
            strategies = ["Run48_Base"]
        strat_tag = strategies[0]
        in_cap7 = any((s.get("metrics") or {}).get("in_core3_cap7") or (s.get("signal_id") in ledger and ledger[s["signal_id"]].get("in_core3_cap7")) for s in group) or (cid in shadow_data.get("cap7_card_ids", set()))
        events.append({
            "version_id": v["id"], "version_label": v["label"], "engine": v["engine"],
            "id": cid, "source": "live", "symbol": symbol,
            "contract_id": group[0].get("contract_id") or "tianqin:" + symbol, "name": group[0].get("name") or symbol,
            "micro_tf": micro_tf, "direction": direction, "signal_time": t,
            "decision_time": t + TF_SECONDS[micro_tf], "trigger_dt": datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M"),  # bar times are Beijing wall-clock stored as UTC
            "pairs": pairs, "highlight_mas": group[0].get("highlight_mas") or {},
            "entry_price": group[0].get("entry_price"),
            "sl_price": group[0].get("sl_price") if group[0].get("sl_price") is not None else m0.get("sl_price"),
            "risk_points": group[0].get("risk_points") if group[0].get("risk_points") is not None else m0.get("risk_points"),
            "is_climax_non_pouch": bool(m0.get("is_climax_non_pouch")),
            "g5_10": m0.get("g5_10"),
            "recent_peak_g5_10": m0.get("recent_peak_g5_10"),
            "is_micro_ma20_35_counter": bool(m0.get("is_micro_ma20_35_counter")),
            "micro_d20_35": m0.get("micro_d20_35"),
            "micro_s20_5": m0.get("micro_s20_5"),
            "micro_s35_5": m0.get("micro_s35_5"),
            "bf_m5_atr": m0.get("bf_m5_atr"),
            "bf_m10_atr": m0.get("bf_m10_atr"),
            "min_bf10_4_atr": m0.get("min_bf10_4_atr"),
            "g10_20_ret_ratio": m0.get("g10_20_ret_ratio"),
            "is_terminal_char1_wobble": bool(m0.get("is_terminal_char1_wobble")),
            "is_slow_s_spine_intact": bool(m0.get("is_slow_s_spine_intact")),
            "is_3gear_entry": bool(m_3g.get("is_3gear_entry")),
            "gear": m_3g.get("gear"),
            "gear_branch": m_3g.get("gear_branch"),
            "gear_label": m_3g.get("gear_label"),
            "open_dist_c0": m_3g.get("open_dist_c0"),
            "is_h05_entry": bool(s_h05),
            "h05_branch": m_h05.get("h05_branch"),
            "is_g10m_entry": bool(s_g10m),
            "is_drl_entry": bool(s_drl),
            "is_se2_entry": bool(s_se2),
            "is_sb1_entry": bool(s_sb1),
            "is_mfan_entry": bool(s_mfan),
            "is_mchan_entry": bool(s_mchan),
            "is_nrp1_entry": bool(s_nrp1),
            "is_zp_entry": bool(s_zp),
            "is_u3_entry": bool(s_u3),
            "is_wta_entry": bool(s_wta),
            "is_zc510_entry": bool(s_zc510),
            "strategy_tag": strat_tag,
            "strategies": strategies,
            "in_core3_cap7": in_cap7,
            # The model's own MA highlights (the signal's prefilled draft); shown dashed, never counted as the reviewer's pens.
            "machine_pens": [{"period": s.get("period"), "start_time": s.get("start_time"), "end_time": s.get("end_time"),
                              "role": s.get("semantic_role")}
                             for s in (group[0].get("prefilled_sample_draft") or {}).get("ma_segments") or []
                             if s.get("period") and s.get("start_time") is not None and s.get("end_time") is not None],
        })
    events.sort(key=lambda e: -e["signal_time"])
    return events


def _latest(events: list[dict], card_id: str) -> dict | None:
    hit = [e for e in events if e.get("card_id") == card_id]
    return hit[-1] if hit else None


def _model_from_ledger(event: dict, ledger: dict[str, dict], shadow_data: dict[str, Any] | Path | None = None) -> dict | None:
    res = None
    for p in event["pairs"]:
        led = ledger.get(p["signal_id"])
        if not led:
            continue
        is_open = led["_status"] == "open"
        res = {"source": "ledger", "signal_id": p["signal_id"], "status": "open" if is_open else "closed",
               "entry": led.get("entry_price"), "stop0": led.get("sl_price"), "risk": led.get("risk_points"),
               "exit_time": None if is_open else led.get("exit_time"), "exit_price": None if is_open else led.get("exit_price"),
               # The bridge keeps an open trade's last evaluated bar in last_time (exit_time is blank while open). Without it
               # the stale-ledger check never fired and a stopped-out trade kept showing open (ZPJ 2026-11-13: 棕榈油 10m long).
               "last_time": led.get("last_bar_time") or led.get("last_time") or led.get("exit_time"), "last_price": led.get("current_price") or led.get("last_price") or led.get("exit_price"),
               "R": led.get("ret_r"), "reason": "open" if is_open else led.get("exit_reason"),
               "bars_held": led.get("bars_held") if led.get("bars_held") is not None else led.get("hold_bars"),
               "xch3": led.get("xch3"),
               "in_core3_cap7": bool(led.get("in_core3_cap7", False)),
               "strategy_tag": led.get("strategy_tag")}
        break
    if res and shadow_data:
        shadow = _shadow_ledger_data(shadow_data) if isinstance(shadow_data, Path) else shadow_data
        cid = event.get("id")
        if not res.get("strategy_tag") and cid in shadow.get("strategy_by_card_id", {}):
            res["strategy_tag"] = shadow["strategy_by_card_id"][cid]
        if not res.get("in_core3_cap7") and (cid in shadow.get("cap7_card_ids", set())):
            res["in_core3_cap7"] = True
        if not res.get("xch3") and cid in shadow.get("xch3_by_card_id", {}):
            res["xch3"] = shadow["xch3_by_card_id"][cid]
    return res


_LATEST_BAR_CACHE: dict[tuple, tuple[float, int | None]] = {}
_LATEST_BAR_TTL = 60.0


def _latest_complete_time(project: Path, symbol: str, tf: str, contract_id: str) -> int | None:
    """Newest complete local bar time for (symbol, tf); cached for a minute so the queue stays fast."""
    key = (str(project), symbol, tf, contract_id)
    hit = _LATEST_BAR_CACHE.get(key)
    now = time.monotonic()
    if hit and now - hit[0] < _LATEST_BAR_TTL:
        return hit[1]
    try:
        rows = mre.complete_bars(project, symbol, tf, contract_id)["bars"]
        value = int(rows[-1]["time"]) if rows else None
    except Exception:
        value = None
    _LATEST_BAR_CACHE[key] = (now, value)
    return value


def _ledger_stale(model: dict | None, latest_complete_time: int | None) -> bool:
    """The paper ledger only advances while the live monitor runs. An open ledger trade whose last bar is older than
    the newest complete local bar is stale: its R / last price stop at that bar (ZPJ 2026-11-10: a 沪锡 5m short still
    showed 'open +0.10R' from 14:55 after the 21:00 night bar had already closed it)."""
    return bool(model and model.get("source") == "ledger" and model.get("status") == "open"
                and latest_complete_time is not None and model.get("last_time") is not None
                and int(model["last_time"]) < int(latest_complete_time))


def _freeze(project: Path, rows_ds: dict, lo: int, hi: int, extra_tail: list[dict] | None = None) -> str:
    """Immutable review dataset for bars[lo:hi] (+ optional live forming tail bar); returns its dataset id."""
    ds = {k: v for k, v in rows_ds.items() if k not in ("dataset_id", "bars")}
    ds["bars"] = list(rows_ds["bars"][lo:hi]) + list(extra_tail or [])
    return live_market_snapshots.put_snapshot(Path(project), ds)["dataset_id"]


def _last_closed(rows: list[dict], sec: int, decision: int) -> int | None:
    for k in range(len(rows) - 1, -1, -1):
        if int(rows[k]["time"]) + sec <= decision:
            return k
    return None


def _fmt_dt(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d %H:%M")


def _bucket_stat(vals: list[float]) -> dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "win_rate": 0.0, "avg_r": 0.0, "se_r": 0.0, "sum_r": 0.0, "winners_n": 0, "winners_sum_r": 0.0}
    wins = [v for v in vals if v > 0]
    avg_r = sum(vals) / n
    var = sum((v - avg_r) ** 2 for v in vals) / max(1, n - 1) if n > 1 else 0.0
    se_r = math.sqrt(var) / math.sqrt(n) if n > 1 else 0.0
    return {
        "n": n,
        "win_rate": round(len(wins) / n * 100.0, 1),
        "avg_r": round(avg_r, 3),
        "se_r": round(se_r, 3),
        "sum_r": round(sum(vals), 2),
        "winners_n": len(wins),
        "winners_sum_r": round(sum(wins), 2),
    }


def load_hypotheses(project: Path, research_root: Path | None = None) -> list[dict[str, Any]]:
    """Load hypothesis registry from strategy-research-v2/MR-模型复盘/hypotheses.json."""
    candidates = []
    if research_root is not None:
        candidates.append(Path(research_root) / MR_DIRNAME / "hypotheses.json")
    candidates.append(Path(project) / "strategy-research-v2" / MR_DIRNAME / "hypotheses.json")
    for p in candidates:
        data = _read_json(p, None)
        if isinstance(data, dict) and isinstance(data.get("hypotheses"), list):
            return data["hypotheses"]
        if isinstance(data, list):
            return data
    return []


def _match_hypotheses(hyps: list[dict[str, Any]], reasons: list[str] | None, note: str | None, hypothesis_id: str | None = None) -> list[dict[str, Any]]:
    hay = " ".join(list(reasons or []) + [str(note or "")]).lower()
    matched = []
    for h in hyps:
        if hypothesis_id and h["id"] == hypothesis_id:
            matched.append(h)
        elif any(kw.lower() in hay for kw in h.get("keywords", [])):
            matched.append(h)
    return matched


def _nicetrend_by_card(filings: list[dict]) -> dict[str, str]:
    """card id -> the NiceTrend case it was transferred into ("STR-V2-0015/S-xxxx"); the latest filing wins."""
    out: dict[str, str] = {}
    for f in filings:
        for it in f.get("items") or []:
            if it.get("kind") == "nicetrend":
                out[f.get("card_id")] = f"{it.get('strategy_id')}/{it.get('sample_id')}"
    return out


def _closed_rows_uncached(project: Path) -> list[dict]:
    pos = _read_json(Path(project) / "live_monitor" / "state" / "positions.json", {})
    closed_rows = list(pos.get("closed_positions") or [])
    closed_rows.extend([p for p in _candidates_3gear_data(project)["positions"] if p.get("_status") == "closed"])
    return closed_rows


_COHORT_CACHE: "OrderedDict[tuple, tuple[Any, dict]]" = OrderedDict()
_COHORT_CACHE_MAX = 512
_LOCK_COHORT = threading.Lock()


def _cohort_stats(project: Path, event: dict, fingerprint: dict[str, Any]) -> dict[str, Any]:
    """Strictly causal historical cohort stats: closed trades whose exit_close_ts <= event['decision_time'],
    excluding this event's own signals and deduplicating same-micro-bar events.
    Reused per card until the closed-trade table is rebuilt (~0.1 s per card open otherwise; shared, read-only result)."""
    closed_rows = _cached_on_files("closed_rows", project, _ledger_inputs(project), lambda: _closed_rows_uncached(project))
    key = (str(project), int(event["decision_time"]), event.get("trigger_dt"), tuple(sorted(str(p.get("signal_id")) for p in event.get("pairs") or [])),
           fingerprint.get("river_state"), fingerprint.get("active_branch"), bool(fingerprint.get("is_surge")))
    with _LOCK_COHORT:
        hit = _COHORT_CACHE.get(key)
        if hit is not None and hit[0] is closed_rows:
            _COHORT_CACHE.move_to_end(key)
            return hit[1]
    out = _cohort_stats_uncached(event, fingerprint, closed_rows)
    with _LOCK_COHORT:
        _COHORT_CACHE[key] = (closed_rows, out)
        while len(_COHORT_CACHE) > _COHORT_CACHE_MAX:
            _COHORT_CACHE.popitem(last=False)
    return out


def _cohort_stats_uncached(event: dict, fingerprint: dict[str, Any], closed_rows: list[dict]) -> dict[str, Any]:
    cutoff = int(event["decision_time"])
    self_sigs = {p["signal_id"] for p in event.get("pairs") or []}
    seen_events: set[tuple] = set()
    prior: list[dict[str, Any]] = []
    for r in closed_rows:
        if r.get("signal_id") in self_sigs or r.get("ret_r") is None:
            continue
        tf = str(r.get("timeframe") or "15m")
        tf_sec = TF_SECONDS.get(tf, 900)
        exit_ts = r.get("exit_close_ts")
        if exit_ts is None:
            raw_exit = r.get("exit_time") or r.get("last_bar_time")
            exit_ts = (int(raw_exit) + tf_sec) if raw_exit is not None else None
        if exit_ts is None or int(exit_ts) > cutoff:
            continue
        ev_key = (r.get("symbol"), tf, int(r.get("signal_time") or 0), r.get("direction"))
        if ev_key in seen_events:
            continue
        seen_events.add(ev_key)
        prior.append(r)
    river = fingerprint.get("river_state") or "inside_river_tangle"
    branch = fingerprint.get("active_branch") or "L0_Base"
    surge = bool(fingerprint.get("is_surge"))
    return {
        "cutoff_dt": event.get("trigger_dt"),
        "cutoff_ts": cutoff,
        "all_prior": _bucket_stat([float(r["ret_r"]) for r in prior]),
        "same_river": _bucket_stat([float(r["ret_r"]) for r in prior if (r.get("river_state") or "inside_river_tangle") == river]),
        "same_branch": _bucket_stat([float(r["ret_r"]) for r in prior if (r.get("sub_branch") or "L0_Base") == branch]),
        "same_river_and_branch": _bucket_stat([
            float(r["ret_r"]) for r in prior
            if (r.get("river_state") or "inside_river_tangle") == river and (r.get("sub_branch") or "L0_Base") == branch
        ]),
        "same_river_and_surge": _bucket_stat([
            float(r["ret_r"]) for r in prior
            if (r.get("river_state") or "inside_river_tangle") == river and bool(r.get("is_surge")) == surge
        ]),
        "river_comparison": {
            "all_aligned_with_river": _bucket_stat([float(r["ret_r"]) for r in prior if (r.get("river_state") or "inside_river_tangle") == "all_aligned_with_river"]),
            "inside_river_tangle": _bucket_stat([float(r["ret_r"]) for r in prior if (r.get("river_state") or "inside_river_tangle") == "inside_river_tangle"]),
            "counter_river_headwind": _bucket_stat([float(r["ret_r"]) for r in prior if (r.get("river_state") or "inside_river_tangle") == "counter_river_headwind"]),
            "counter_river_surge": _bucket_stat([
                float(r["ret_r"]) for r in prior
                if (r.get("river_state") or "inside_river_tangle") == "counter_river_headwind" and bool(r.get("is_surge"))
            ]),
            "counter_river_early": _bucket_stat([
                float(r["ret_r"]) for r in prior
                if (r.get("river_state") or "inside_river_tangle") == "counter_river_headwind" and not bool(r.get("is_surge"))
            ]),
            "climax_non_pouch": _bucket_stat([
                float(r["ret_r"]) for r in prior if bool(r.get("is_climax_non_pouch"))
            ]),
            "micro_ma20_35_counter": _bucket_stat([
                float(r["ret_r"]) for r in prior if bool(r.get("is_micro_ma20_35_counter"))
            ]),
            "terminal_char1_wobble": _bucket_stat([
                float(r["ret_r"]) for r in prior if bool(r.get("is_terminal_char1_wobble"))
            ]),
            "three_gear_entry": _bucket_stat([
                float(r["ret_r"]) for r in prior if bool(r.get("is_3gear_entry"))
            ]),
        },
    }


_ENGINE_CACHE: "OrderedDict[tuple, Any]" = OrderedDict()
_ENGINE_CACHE_MAX = 24


def _pair_engine(project: Path, event: dict, macro_ds: dict, micro_ds: dict, macro_tf: str) -> Any:
    """PairEngine for one (macro, micro) pair, reused while both datasets and the engine settings are unchanged.
    Preparing the run's full-history series is most of a card rebuild; the engine only reads it afterwards."""
    key = (str(project), event["symbol"], event["contract_id"], macro_tf, macro_ds.get("dataset_id"), micro_ds.get("dataset_id"),
           len(macro_ds["bars"]), len(micro_ds["bars"]), json.dumps(event.get("engine") or {}, sort_keys=True, default=str))
    with _LOCK_ENGINE:
        hit = _ENGINE_CACHE.get(key)
        if hit is not None:
            _ENGINE_CACHE.move_to_end(key)
            return hit
    engine = mre.PairEngine(project, event["symbol"], event["contract_id"], macro_ds["bars"], micro_ds["bars"], macro_tf, eng=event["engine"])
    with _LOCK_ENGINE:
        _ENGINE_CACHE[key] = engine
        while len(_ENGINE_CACHE) > _ENGINE_CACHE_MAX:
            _ENGINE_CACHE.popitem(last=False)
    return engine


def build_card(project: Path, event: dict) -> dict:
    """Freeze one event: review datasets for the micro and each macro TF, gate strips, re-mark table, model trade,
    structural fingerprint, and near-miss / post-stop diagnostic ledger."""
    side = 1 if event["direction"] == "long" else -1
    micro_ds = mre.complete_bars(project, event["symbol"], event["micro_tf"], event["contract_id"])
    micro = micro_ds["bars"]
    times = [int(b["time"]) for b in micro]
    if event["signal_time"] not in times:
        raise ValueError("signal bar not in local market data")
    i = times.index(event["signal_time"])
    model = _model_from_ledger(event, _ledger_by_signal(project), project)
    stale_ledger = model if _ledger_stale(model, times[-1]) else None
    req_after = MICRO_AFTER
    if model and model.get("exit_time") in times:
        req_after = max(MICRO_AFTER, times.index(int(model["exit_time"])) - i + 20)
    lo, hi = max(0, i - MICRO_BEFORE + 1), min(len(micro), i + 1 + req_after)
    last_complete_time = int(micro[hi - 1]["time"])
    micro_tail: list[dict] = []
    if hi == len(micro):
        # Read the cached dataset without a deep copy (8000+ bars) and copy only the tail rows kept here.
        full_micro = mre.data_adapter.bars(project, event["symbol"], event["micro_tf"], 0, event["contract_id"], copy_result=False).get("bars") or []
        micro_tail = [dict(b) for b in full_micro[-3:] if int(b["time"]) > last_complete_time]
    tail_bar = micro_tail[-1] if micro_tail else micro[hi - 1]
    macros, engine = [], None
    last_micro_close = times[hi - 1] + TF_SECONDS[event["micro_tf"]]
    for p in event["pairs"]:
        tf = p["macro_tf"]
        if tf not in TF_SECONDS or any(m["tf"] == tf for m in macros):
            continue
        mds = mre.complete_bars(project, event["symbol"], tf, event["contract_id"])
        mrows = mds["bars"]
        j = _last_closed(mrows, TF_SECONDS[tf], event["decision_time"])
        if j is None:
            continue
        mlo, mhi = max(0, j - MACRO_BEFORE + 1), j + 1
        while mhi < len(mrows) and int(mrows[mhi]["time"]) < last_micro_close:
            mhi += 1
        macro_tail: list[dict] = []
        if mhi == len(mrows) and mrows:
            full_macro = mre.data_adapter.bars(project, event["symbol"], tf, 0, event["contract_id"], copy_result=False).get("bars") or []
            macro_tail = [dict(b) for b in full_macro[-3:] if int(b["time"]) > int(mrows[mhi - 1]["time"])]
        macros.append({"tf": tf, "role": "trigger", "dataset_id": _freeze(project, mds, mlo, mhi, macro_tail),
                       "last_closed_time": int(mrows[j]["time"])})
        if engine is None:
            engine = _pair_engine(project, event, mds, micro_ds, tf)
    if engine is None:
        tf_self = event["micro_tf"]
        macros.append({"tf": tf_self, "role": "trigger", "dataset_id": _freeze(project, micro_ds, lo, hi, micro_tail),
                       "last_closed_time": int(micro[i]["time"])})
        engine = _pair_engine(project, event, micro_ds, micro_ds, tf_self)
    g_lo = max(lo, i - GATE_BARS + 1)
    gates = {k: [] for k, *_ in mre.GATES}
    per_bar_gates: dict[int, tuple[dict, dict]] = {}
    for k in range(g_lo, hi):
        g, raw_k = engine.gates(k, side)
        per_bar_gates[k] = (g, raw_k)
        for key in gates:
            gates[key].append(None if g[key] is None else int(g[key]))
    gates_at, raw_at = per_bar_gates.get(i) or engine.gates(i, side)
    remark = []
    r_lo, r_hi = max(lo + 2, i - REMARK_BEFORE), min(hi - 1, i + REMARK_AFTER + 1)
    sim_cache: dict[int, dict[str, Any]] = {}
    for k in range(r_lo, r_hi):
        sim = engine.simulate(k, side)
        sim_cache[k] = sim
        remark.append([times[k], sim["exit_time"], round(sim["exit_price"], 6), sim["R"], sim["reason"],
                       round(sim["stop0"], 6), round(sim["risk"], 6), sim["still_open"]])
    if model is None or stale_ledger:
        # Same exit path as the ledger (the run's own simulate_single_exit_trajectory) over the newest complete bars.
        sim = sim_cache.get(i) or engine.simulate(i, side)
        model = {"source": "resim (ledger stale)" if stale_ledger else "resim (not in ledger)",
                 "signal_id": stale_ledger.get("signal_id") if stale_ledger else None,
                 "status": "open" if sim["still_open"] else "closed",
                 "entry": sim["entry"], "stop0": sim["stop0"], "risk": sim["risk"], "exit_time": sim["exit_time"],
                 "exit_price": sim["exit_price"], "R": sim["R"], "reason": sim["reason"], "bars_held": sim["exit_idx"] - i}
        if stale_ledger:
            model.update({"ledger_stale": True, "ledger_last_time": stale_ledger.get("last_time"),
                          "ledger_last_price": stale_ledger.get("last_price"), "ledger_R": stale_ledger.get("R")})
    base_ok = all(gates_at.get(k) is True for k in ("env", "f0", "f1", "f2", "s1", "s3", "conv", "sync", "kbar"))
    d3_ok = bool(
        gates_at.get("env")
        and (gates_at.get("f0") or gates_at.get("m35_carrier"))
        and gates_at.get("f1")
        and gates_at.get("f2")
        and gates_at.get("s1")
        and ((gates_at.get("s3") and gates_at.get("conv") and gates_at.get("sync") and gates_at.get("kbar")) or gates_at.get("min3_5ma"))
    )
    active_branch = (
        event.get("gear_branch") if (not (d3_ok or base_ok) and event.get("is_3gear_entry"))
        else (
            "M35_Unlock" if (not gates_at.get("f0") and gates_at.get("m35_carrier"))
            else ("Min3_5MA" if (not base_ok and gates_at.get("min3_5ma")) else "L0_Base")
        )
    )
    river_state = str(raw_at.get("river_state") or "inside_river_tangle")
    sweet_m20 = float(raw_at.get("sweet_m20") or 0.0)
    dist_bucket = "tight_<=0.6" if sweet_m20 <= 0.6 else ("sweet_0.6_1.2" if sweet_m20 <= 1.2 else "deep_>1.2")
    fingerprint = {
        "river_state": river_state,
        "river_label": RIVER_LABELS.get(river_state, river_state),
        "is_surge": bool(raw_at.get("is_surge")),
        "is_climax_non_pouch": bool(raw_at.get("is_climax_non_pouch")),
        "g5_10": raw_at.get("g5_10"),
        "recent_peak_g5_10": raw_at.get("recent_peak_g5_10"),
        "is_micro_ma20_35_counter": bool(raw_at.get("is_micro_ma20_35_counter")),
        "micro_d20_35": raw_at.get("micro_d20_35"),
        "micro_s20_5": raw_at.get("micro_s20_5"),
        "micro_s35_5": raw_at.get("micro_s35_5"),
        "bf_m5_atr": raw_at.get("bf_m5_atr"),
        "bf_m10_atr": raw_at.get("bf_m10_atr"),
        "min_bf10_4_atr": raw_at.get("min_bf10_4_atr"),
        "g10_20_ret_ratio": raw_at.get("g10_20_ret_ratio"),
        "q_pre_5_atr": raw_at.get("q_pre_5_atr"),
        "vf_over_vs_5_10": raw_at.get("vf_over_vs_5_10"),
        "is_terminal_char1_wobble": bool(raw_at.get("is_terminal_char1_wobble")),
        "is_slow_s_spine_intact": bool(raw_at.get("is_slow_s_spine_intact")),
        "is_3gear_entry": bool(event.get("is_3gear_entry")),
        "gear": event.get("gear"),
        "gear_branch": event.get("gear_branch"),
        "gear_label": event.get("gear_label"),
        "open_dist_c0": event.get("open_dist_c0"),
        "macro_m20_slope5": raw_at.get("macro_m20_slope5"),
        "macro_sp20_35": raw_at.get("macro_sp20_35"),
        "active_branch": active_branch,
        "dist_bucket": dist_bucket,
        "sweet_m20": sweet_m20,
        "dist_to_m120": raw_at.get("dist_to_m120"),
        "macro_m120_slope3": raw_at.get("macro_m120_slope3"),
    }

    # Build Near-Miss (差一层) & Post-Stop Rebound (止损后反弹拦截) diagnostic ledger
    sim_i = sim_cache.get(i) or engine.simulate(i, side)
    sim_cache[i] = sim_i
    trade_exit_idx = times.index(int(model["exit_time"])) if model.get("exit_time") in times else int(sim_i["exit_idx"])
    be_idx = sim_i.get("breakeven_idx")
    stop_exit_idx: int | None = None
    if model.get("exit_time") in times and (
        str(model.get("reason") or "").startswith("sl_") or (model.get("R") is not None and float(model["R"]) < 0)
    ):
        stop_exit_idx = times.index(int(model["exit_time"]))
    near_misses: list[dict[str, Any]] = []
    by_gate_vals: dict[str, list[float]] = defaultdict(list)
    prev_nm_bar: int | None = None
    for k in range(g_lo, hi - 1):
        if k == i:
            prev_nm_bar = None
            continue
        g, raw_k = per_bar_gates[k]
        if g.get("env") is None:
            prev_nm_bar = None
            continue
        eff_failed: list[str] = []
        if not g.get("env"):
            eff_failed.append("env")
        if not (g.get("f0") or g.get("m35_carrier")):
            eff_failed.append("f0")
        if not g.get("f1"):
            eff_failed.append("f1")
        if not g.get("f2"):
            eff_failed.append("f2")
        if not g.get("s1"):
            eff_failed.append("s1")
        if not g.get("min3_5ma"):
            for gk in ("s3", "conv", "sync", "kbar"):
                if not g.get(gk):
                    eff_failed.append(gk)
        is_post_stop = (
            stop_exit_idx is not None
            and stop_exit_idx < k <= min(hi - 2, stop_exit_idx + 12)
            and (g.get("kbar") is True or side * (float(micro[k]["close"]) - float(micro[k]["open"])) > 0)
            and 1 <= len(eff_failed) <= 4
        )
        raw_near_miss = len(eff_failed) == 1
        if raw_near_miss:
            is_first_nm = prev_nm_bar is None or k > prev_nm_bar + 1
            prev_nm_bar = k
        else:
            is_first_nm = False
            prev_nm_bar = None
        is_near_miss = raw_near_miss and is_first_nm
        in_position = (i < k <= trade_exit_idx) and (be_idx is None or k <= int(be_idx))
        if is_near_miss or is_post_stop:
            sim = sim_cache.get(k) or engine.simulate(k, side)
            sim_cache[k] = sim
            if is_near_miss and not in_position:
                by_gate_vals[eff_failed[0]].append(float(sim["R"]))
            near_misses.append({
                "time": times[k],
                "dt": _fmt_dt(times[k]),
                "kind": "post_stop" if is_post_stop else "near_miss",
                "in_position": in_position,
                "rel_bar": k - i,
                "bars_after_stop": (k - stop_exit_idx) if is_post_stop and stop_exit_idx is not None else None,
                "failed_gates": eff_failed,
                "R": sim["R"],
                "mfe_r": sim.get("mfe_r", 0.0),
                "reason": sim["reason"],
                "sweet_m20": raw_k.get("sweet_m20"),
            })
    gate_opp = {}
    for gk, vals in by_gate_vals.items():
        ref = RUN49_GATE_OPPORTUNITY_COST.get(gk, {})
        wins = [v for v in vals if v > 0]
        gate_opp[gk] = {
            "n": len(vals),
            "sum_r": round(sum(vals), 2),
            "winners_n": len(wins),
            "winners_sum_r": round(sum(wins), 2),
            "run49_n": ref.get("run49_n"),
            "run49_net1t_avg_r": ref.get("run49_net1t_avg_r"),
            "run49_verdict": ref.get("run49_verdict", "见 Run 49 全品种结论"),
        }
    return {
        "card_id": event["id"], "event": event, "frozen_at": _now(),
        "micro": {"tf": event["micro_tf"], "dataset_id": _freeze(project, micro_ds, lo, hi, micro_tail), "trigger_time": event["signal_time"],
                  "bars_after": hi - 1 - i,
                  "last_complete_time": last_complete_time,
                  "last_bar_time": int(tail_bar["time"]),
                  "last_bar_close": float(tail_bar["close"]),
                  "gate_start_time": times[g_lo], "gates": gates, "gates_at": gates_at, "raw_at": raw_at, "gate_macro": macros[0]["tf"],
                  "gate_scope": "run48_d3_strict_v4", "gates_verified": d3_ok or base_ok, "active_branch": active_branch},
        "fingerprint": fingerprint,
        "near_misses": near_misses,
        "gate_opportunity_cost": gate_opp,
        "macros": macros,
        "remark": {"columns": ["entry_time", "exit_time", "exit_price", "R", "reason", "stop0", "risk", "still_open"], "rows": remark},
        "model": model,
    }


class AnchorTimestampNotFoundError(ValueError):
    """The scoring anchor is absent in the exact scored series."""


def scoring_chart_rows(project, sig, tf):
    scoring = sig.get('scoring_contract_id') or sig.get('source_contract_id')
    raw_id = str(scoring or sig.get('contract_id') or sig['symbol']).strip()
    if raw_id.lower().startswith('mt4:'):
        prefix, symbol = 'mt4', raw_id.split(':', 1)[1]
    elif raw_id.lower().startswith('tianqin:'):
        prefix, symbol = 'tianqin', raw_id.split(':', 1)[1]
    else:
        existing_cid = str(sig.get('contract_id') or '').lower()
        is_mt4 = str(sig.get('market') or '').lower() == 'mt4' or existing_cid.startswith('mt4:')
        prefix, symbol = ('mt4' if is_mt4 else 'tianqin'), raw_id
    cid = f'{prefix}:{symbol}'
    decision = sig.get('scoring_decision_ts')
    tf_sec = sig.get('tf_seconds') or TF_SECONDS.get(tf)
    open_hint = sig.get('anchor_t_star') if sig.get('anchor_t_star') is not None else sig.get('signal_time')
    if open_hint is not None:
        anchor = int(open_hint)
    elif decision is not None:
        if not tf_sec:
            raise AnchorTimestampNotFoundError(f'AnchorTimestampNotFoundError: unknown timeframe {tf}')
        anchor = int(decision) - int(tf_sec)
    else:
        raise AnchorTimestampNotFoundError(f'AnchorTimestampNotFoundError: {symbol} {tf} missing anchor')
    ds = mre.complete_bars(project, symbol, tf, cid, around=anchor)
    bars = ds['bars']
    times = [int(b['time']) for b in bars]
    if anchor not in times:
        raise AnchorTimestampNotFoundError(f'AnchorTimestampNotFoundError: {symbol} {tf} {decision or anchor}')
    idx = times.index(anchor)
    if decision is not None:
        dec_i = int(decision)
        if sig.get('anchor_t_star_close') is not None and int(sig['anchor_t_star_close']) != dec_i:
            raise AnchorTimestampNotFoundError(f'AnchorTimestampNotFoundError: decision mismatch {symbol} {tf} {dec_i}')
        bar = bars[idx]
        if bar.get('bar_end') is not None:
            be = datetime.fromisoformat(str(bar['bar_end']).replace('Z', '+00:00'))
            expected_close = (
                int(be.timestamp()) + (28800 if prefix == 'tianqin' else 0)
                if be.tzinfo is not None
                else int(be.replace(tzinfo=timezone.utc).timestamp())
            )
        elif prefix == 'tianqin' and ('source_time' in bar or 'row_source' in bar):
            if not tf_sec:
                raise AnchorTimestampNotFoundError(f'AnchorTimestampNotFoundError: unknown timeframe {tf}')
            import sys as _sys
            import numpy as _np
            proj_s = str(Path(project).resolve())
            if proj_s not in _sys.path:
                _sys.path.insert(0, proj_s)
            from quant_lib.self_learner.data_guard import clamp_session_close_ts
            seq = [anchor, times[idx + 1]] if idx + 1 < len(times) else [anchor]
            expected_close = int(clamp_session_close_ts(_np.asarray(seq, dtype=_np.int64), int(tf_sec), symbol, is_24x7=False)[0])
        else:
            if not tf_sec:
                raise AnchorTimestampNotFoundError(f'AnchorTimestampNotFoundError: unknown timeframe {tf}')
            expected_close = anchor + int(tf_sec)
        if expected_close != dec_i:
            raise AnchorTimestampNotFoundError(f'AnchorTimestampNotFoundError: close mismatch {symbol} {tf} {dec_i} != {expected_close}')
    start = sig.get('scoring_window_start_ts')
    if start is not None:
        start_i = int(start)
        if start_i not in times:
            raise AnchorTimestampNotFoundError('Scoring window is incomplete in the exact series')
        start_idx = times.index(start_i)
        expected_span = sig.get('scoring_span_bars')
        if start_idx > idx or (expected_span is not None and idx - start_idx + 1 != int(expected_span)):
            raise AnchorTimestampNotFoundError('Scoring window is incomplete in the exact series')
    return ds, cid, idx


class ModelReview:
    def __init__(self, project: Path, research_root: Path):
        self.project = Path(project)
        self.research_root = Path(research_root)

    # -- storage (one folder per model version; a card lives under the version that produced its signal) --
    def _vdir(self, version_id: str) -> Path:
        return version_dir(self.project, self.research_root, version_id)

    def _card_path(self, d: Path, card_id: str) -> Path:
        if not _ID.fullmatch(card_id):
            raise ValueError("invalid card id")
        return d / "cards" / f"{card_id}.json"

    def _event(self, card_id: str) -> dict:
        if not _ID.fullmatch(card_id):
            raise ValueError("invalid card id")
        hit = next((e for e in live_events(self.project) if e["id"] == card_id), None)
        if hit is None:
            raise KeyError("card not found")
        return copy.deepcopy(hit)

    def _frozen(self, card_id: str) -> tuple[dict, Path, dict]:
        """The card's frozen record. Until it holds MICRO_AFTER bars after the trigger, or while its ledger trade is open,
        it is refrozen every REFREEZE_SEC so the later bars follow the market; a filed card stays as filed."""
        event = self._event(card_id)
        v = version_from_engine(event["engine"])
        d = self._vdir(v["id"])
        path = self._card_path(d, card_id)
        with _LOCK:
            card = old = _read_json(path, None)
            if card is not None and not self._filed(d, card_id):
                # Any open model trade (ledger or re-simulated over a stale ledger) keeps following the market.
                is_open = card.get("model", {}).get("status") == "open"
                led = _ledger_by_signal(self.project).get(card["model"].get("signal_id")) if is_open and card["model"].get("signal_id") else None
                held = int(card.get("model", {}).get("bars_held") or 0)
                bars_after = int(card["micro"].get("bars_after") or 0)
                growing = is_open or bars_after < max(MICRO_AFTER, held)
                legacy_gates = card["micro"].get("gate_scope") != "run48_d3_strict_v4"
                market_advanced = False
                if growing:
                    full_bars = mre.data_adapter.bars(self.project, event["symbol"], event["micro_tf"], 0, event["contract_id"], copy_result=False).get("bars") or []  # read-only
                    if full_bars:
                        live_tail = full_bars[-1]
                        live_comp = next((b for b in reversed(full_bars) if b.get("is_complete") is not False), None)
                        market_advanced = (
                            card["micro"].get("last_complete_time") != (int(live_comp["time"]) if live_comp else None)
                            or card["micro"].get("last_bar_time") != int(live_tail["time"])
                            or card["micro"].get("last_bar_close") != float(live_tail["close"])
                        )
                if legacy_gates or held > bars_after or (led and led["_status"] == "closed") or (growing and (market_advanced or _age_sec(card.get("frozen_at")) > REFREEZE_SEC)):
                    card = None
            if card is None:
                card = build_card(self.project, event)
                card["version_id"] = v["id"]
                if old is not None:  # pens drawn on an earlier freeze of this card can still be filed
                    card["prior_datasets"] = {**old.get("prior_datasets", {}), **_card_datasets(old)}
                _atomic_write(path, card)
        return v, d, card

    def _filed(self, d: Path, card_id: str) -> list[dict]:
        return [e for e in _events(d / "filings.jsonl") if e.get("card_id") == card_id]

    # -- API -----------------------------------------------------------
    def list_cards(self) -> dict:
        """Queue rows; reused until a judgment, filing, card freeze, signal or ledger file changes, or for at most
        _LATEST_BAR_TTL seconds (stale-ledger checks follow new bars). Shared, read-only result."""
        mr = Path(self.research_root) / MR_DIRNAME
        paths = _ledger_inputs(self.project) + [
            Path(self.project) / "live_monitor" / "state" / "signals_index.json",
            Path(self.project) / "live_monitor" / "config.json",
            mr, mr / "hypotheses.json", Path(self.project) / "strategy-research-v2" / MR_DIRNAME / "hypotheses.json"]
        for d in sorted(p for p in mr.glob("*") if p.is_dir()):
            paths += [d, d / "judgments.jsonl", d / "filings.jsonl", d / "cards"]
        token = (_files_token(paths), str(self.research_root))
        key = ("list", str(self.project))
        hit = _FILE_CACHE.get(key)
        now = time.monotonic()
        if hit and hit[0][0] == token and now - hit[0][1] < _LATEST_BAR_TTL:
            return hit[1]
        value = self._list_cards_uncached()
        _FILE_CACHE[key] = ((token, now), value)
        return value

    def _list_cards_uncached(self) -> dict:
        logs: dict[str, tuple[list[dict], set]] = {}
        latest_by_card: dict[str, dict[str, dict]] = {}
        versions: dict[str, dict] = {}
        nice_by_card: dict[str, str] = {}
        ledger = _ledger_by_signal(self.project)
        shadow = _shadow_ledger_data(self.project)
        cards = []
        pre_r: list[float] = []
        post_r: list[float] = []
        unmarked_r: list[float] = []
        for e in live_events(self.project):
            if e["version_id"] not in logs:
                d = self._vdir(e["version_id"])
                filings = _events(d / "filings.jsonl")
                logs[e["version_id"]] = (_events(d / "judgments.jsonl"), {x.get("card_id") for x in filings})
                nice_by_card.update(_nicetrend_by_card(filings))
                latest_by_card[e["version_id"]] = {x.get("card_id"): x for x in logs[e["version_id"]][0]}
                versions[e["version_id"]] = {"id": e["version_id"], "label": e["version_label"], "engine": e["engine"]}
            judgments, filed_ids = logs[e["version_id"]]
            j = latest_by_card[e["version_id"]].get(e["id"])
            if j and j.get("label") == "clear":
                j = None
            row = {k: e[k] for k in ("id", "source", "version_id", "symbol", "name", "micro_tf", "direction", "signal_time", "decision_time", "trigger_dt", "pairs")}
            row["is_climax_non_pouch"] = bool(e.get("is_climax_non_pouch"))
            row["g5_10"] = e.get("g5_10")
            row["recent_peak_g5_10"] = e.get("recent_peak_g5_10")
            row["is_micro_ma20_35_counter"] = bool(e.get("is_micro_ma20_35_counter"))
            row["micro_d20_35"] = e.get("micro_d20_35")
            row["micro_s20_5"] = e.get("micro_s20_5")
            row["micro_s35_5"] = e.get("micro_s35_5")
            row["bf_m5_atr"] = e.get("bf_m5_atr")
            row["bf_m10_atr"] = e.get("bf_m10_atr")
            row["min_bf10_4_atr"] = e.get("min_bf10_4_atr")
            row["g10_20_ret_ratio"] = e.get("g10_20_ret_ratio")
            row["is_terminal_char1_wobble"] = bool(e.get("is_terminal_char1_wobble"))
            row["is_slow_s_spine_intact"] = bool(e.get("is_slow_s_spine_intact"))
            row["is_3gear_entry"] = bool(e.get("is_3gear_entry"))
            row["gear"] = e.get("gear")
            row["gear_branch"] = e.get("gear_branch")
            row["gear_label"] = e.get("gear_label")
            row["open_dist_c0"] = e.get("open_dist_c0")
            row["is_h05_entry"] = bool(e.get("is_h05_entry"))
            row["h05_branch"] = e.get("h05_branch")
            row["is_g10m_entry"] = bool(e.get("is_g10m_entry"))
            row["is_drl_entry"] = bool(e.get("is_drl_entry"))
            row["is_se2_entry"] = bool(e.get("is_se2_entry"))
            row["is_sb1_entry"] = bool(e.get("is_sb1_entry"))
            row["is_mfan_entry"] = bool(e.get("is_mfan_entry"))
            row["is_mchan_entry"] = bool(e.get("is_mchan_entry"))
            row["is_nrp1_entry"] = bool(e.get("is_nrp1_entry"))
            row["is_zp_entry"] = bool(e.get("is_zp_entry"))
            row["is_u3_entry"] = bool(e.get("is_u3_entry"))
            row["is_wta_entry"] = bool(e.get("is_wta_entry"))
            row["strategy_tag"] = e.get("strategy_tag")
            row["strategies"] = list(e.get("strategies") or ([e["strategy_tag"]] if e.get("strategy_tag") else ["Run48_Base"]))
            row["in_core3_cap7"] = bool(e.get("in_core3_cap7"))
            row["status"] = ("judged" if j.get("label") == "question" else "noted") if j else "todo"
            row["filed_count"] = 1 if e["id"] in filed_ids else 0
            row["nicetrend"] = nice_by_card.get(e["id"])
            row["entry_rating"] = j.get("entry_rating") if j else None
            row["exit_rating"] = j.get("exit_rating") if j else None
            row["label"] = j.get("label") if j else None
            row["note"] = j.get("note", "") if j else ""
            row["reasons"] = j.get("reasons", []) if j else []
            row["timing"] = j.get("timing") if j else None
            row["hypothesis_id"] = j.get("hypothesis_id") if j else None
            m = _model_from_ledger(e, ledger, shadow)  # no blind judging (ZPJ 2026-11-09): results always shown
            stale = False
            if m and m["status"] == "open" and m.get("last_time") is not None:
                if _ledger_stale(m, _latest_complete_time(self.project, e["symbol"], e["micro_tf"], e["contract_id"])):
                    stale = True
                    # An opened card has already re-simulated the trade over the newest bars; otherwise say the
                    # ledger is behind instead of showing its frozen profit.
                    frozen_m = (_read_json(self._card_path(self._vdir(e["version_id"]), e["id"]), None) or {}).get("model") or {}
                    m = frozen_m if frozen_m.get("ledger_stale") else {**m, "status": "stale", "R": None, "reason": "ledger_stale"}
            row["entry"] = {
                "time": e["signal_time"],
                "price": (m.get("entry") if m else None) if (m and m.get("entry") is not None) else e.get("entry_price"),
                "stop0": (m.get("stop0") if m else None) if (m and m.get("stop0") is not None) else e.get("sl_price"),
                "risk": (m.get("risk") if m else None) if (m and m.get("risk") is not None) else e.get("risk_points"),
            }
            if m:
                side_mult = 1.0 if e.get("direction") == "long" else -1.0
                entry_p = float(m.get("entry") or 0.0)
                end_p = float((m.get("exit_price") if m.get("status") == "closed" else m.get("last_price") if m.get("status") == "open" else None) or 0.0)
                pct = round(side_mult * (end_p - entry_p) / entry_p * 100.0, 4) if entry_p > 0 and end_p > 0 else None
                row["result"] = {
                    "status": m["status"],
                    "R": m["R"],
                    "reason": m["reason"],
                    "pct": pct,
                    "entry": m.get("entry"),
                    "stop0": m.get("stop0"),
                    "risk": m.get("risk"),
                    "exit_time": m.get("exit_time"),
                    "exit_price": m.get("exit_price"),
                    "bars_held": m.get("bars_held"),
                    "strategies": row["strategies"],
                }
                if m.get("xch3"):
                    row["result"]["xch3_R"] = m["xch3"].get("ret_r")
                    row["result"]["xch3_reason"] = m["xch3"].get("exit_reason")
                    row["result"]["xch3_exit_time"] = m["xch3"].get("exit_time")
                    row["result"]["xch3_exit_price"] = m["xch3"].get("exit_price")
                if m.get("in_core3_cap7"):
                    row["result"]["in_core3_cap7"] = True
                if m.get("strategy_tag"):
                    row["result"]["strategy_tag"] = m["strategy_tag"]
                if stale:
                    row["result"]["ledger_stale"] = True
            else:
                row["result"] = None
            if m and m["status"] == "closed" and m.get("R") is not None:
                rv = float(m["R"])
                if j and j.get("label") == "question":
                    if j.get("timing") == "pre_exit":
                        pre_r.append(rv)
                    else:
                        post_r.append(rv)
                else:  # not bookmarked (a card with only notes / ratings counts as unmarked here)
                    unmarked_r.append(rv)
            cards.append(row)
        pre_st = _bucket_stat(pre_r)
        unm_st = _bucket_stat(unmarked_r)
        ready = pre_st["n"] >= 30
        diff_r = round(unm_st["avg_r"] - pre_st["avg_r"], 3) if pre_st["n"] > 0 and unm_st["n"] > 0 else 0.0
        joint_se = round(math.hypot(pre_st["se_r"], unm_st["se_r"]), 3) if pre_st["n"] > 0 and unm_st["n"] > 0 else 0.0
        sig_alpha = ready and joint_se > 0 and abs(diff_r) >= 1.5 * joint_se
        intuition_stats = {
            "pre_exit_marked": pre_st,
            "post_exit_marked": _bucket_stat(post_r),
            "unmarked": unm_st,
            "min_required": 30,
            "ready": ready,
            "diff_r": diff_r,
            "joint_se": joint_se,
            "verdict": (
                f"出结果前打标已满 {pre_st['n']} 笔（≥30）：{'差异显著，可作为仓位因子检验' if sig_alpha else '差异不足 1.5×SE，人工盘感不介入执行'}"
                if ready
                else f"出结果前打标累计 {pre_st['n']} / 30 笔（暂未满 30 笔，人工盘感不介入执行）"
            ),
        }
        hyps = load_hypotheses(self.project, self.research_root)
        saved_reasons: set[str] = set()
        for j_list, _ in logs.values():
            for ev_j in j_list:
                for r_str in ev_j.get("reasons") or []:
                    if isinstance(r_str, str) and r_str.strip():
                        saved_reasons.add(r_str.strip())
        return {
            "current_version": version(self.project),
            "versions": list(versions.values()),
            "hypotheses": hyps,
            "saved_reasons": sorted(saved_reasons),
            "intuition_stats": intuition_stats,
            "shadow_summary": live_monitor_bridge.get_shadow_ledgers(self.project),
            "cards": cards,
        }

    def card(self, card_id: str) -> dict:
        v, d, card = self._frozen(card_id)
        j = _latest(_events(d / "judgments.jsonl"), card_id)
        if j and j.get("label") == "clear":
            j = None
        datasets = self._datasets(card)
        event = card["event"]
        if "machine_pens" not in event:  # cards frozen before machine pens were recorded
            event = {**event, "machine_pens": next((e.get("machine_pens", []) for e in live_events(self.project) if e["id"] == card_id), [])}
        m = dict(card["model"])
        shadow = _shadow_ledger_data(self.project)
        merged_strats = list(dict.fromkeys([
            *(event.get("strategies") or []),
            *(shadow.get("strategies_by_card_id", {}).get(card_id, [])),
            *([m.get("strategy_tag")] if m.get("strategy_tag") else []),
            *([event.get("strategy_tag")] if event.get("strategy_tag") else []),
        ]))
        if not merged_strats:
            merged_strats = ["Run48_Base"]
        event = {**event, "strategies": merged_strats, "strategy_tag": event.get("strategy_tag") or merged_strats[0]}
        if not m.get("strategy_tag") and card_id in shadow.get("strategy_by_card_id", {}):
            m["strategy_tag"] = shadow["strategy_by_card_id"][card_id]
        m["strategies"] = merged_strats
        if not m.get("in_core3_cap7") and (card_id in shadow.get("cap7_card_ids", set())):
            m["in_core3_cap7"] = True
        if not m.get("xch3") and card_id in shadow.get("xch3_by_card_id", {}):
            m["xch3"] = shadow["xch3_by_card_id"][card_id]
        # Known at the decision bar (entry at the trigger close, initial stop / 1R), so shown before judging too.
        entry = {"time": card["micro"]["trigger_time"], "price": m.get("entry"), "stop0": m.get("stop0"), "risk": m.get("risk")}
        fp = dict(card.get("fingerprint") or {
            "river_state": (card["micro"].get("raw_at") or {}).get("river_state") or "inside_river_tangle",
            "river_label": RIVER_LABELS.get((card["micro"].get("raw_at") or {}).get("river_state") or "inside_river_tangle", ""),
            "active_branch": card["micro"].get("active_branch") or "L0_Base",
        })
        if (
            "is_climax_non_pouch" not in fp
            or "is_micro_ma20_35_counter" not in fp
            or "is_terminal_char1_wobble" not in fp
        ):
            raw_at = dict(card.get("micro", {}).get("raw_at") or {})
            live_ev = next((e for e in live_events(self.project) if e["id"] == card_id), None) or {}
            fp["is_climax_non_pouch"] = bool(fp.get("is_climax_non_pouch", raw_at.get("is_climax_non_pouch", live_ev.get("is_climax_non_pouch"))))
            fp["g5_10"] = fp.get("g5_10", raw_at.get("g5_10", live_ev.get("g5_10")))
            fp["recent_peak_g5_10"] = fp.get("recent_peak_g5_10", raw_at.get("recent_peak_g5_10", live_ev.get("recent_peak_g5_10")))
            fp["is_micro_ma20_35_counter"] = bool(fp.get("is_micro_ma20_35_counter", raw_at.get("is_micro_ma20_35_counter", live_ev.get("is_micro_ma20_35_counter"))))
            fp["micro_d20_35"] = fp.get("micro_d20_35", raw_at.get("micro_d20_35", live_ev.get("micro_d20_35")))
            fp["micro_s20_5"] = fp.get("micro_s20_5", raw_at.get("micro_s20_5", live_ev.get("micro_s20_5")))
            fp["micro_s35_5"] = fp.get("micro_s35_5", raw_at.get("micro_s35_5", live_ev.get("micro_s35_5")))
            fp["bf_m5_atr"] = raw_at.get("bf_m5_atr", fp.get("bf_m5_atr", live_ev.get("bf_m5_atr")))
            fp["bf_m10_atr"] = raw_at.get("bf_m10_atr", fp.get("bf_m10_atr", live_ev.get("bf_m10_atr")))
            fp["min_bf10_4_atr"] = raw_at.get("min_bf10_4_atr", fp.get("min_bf10_4_atr", live_ev.get("min_bf10_4_atr")))
            fp["g10_20_ret_ratio"] = raw_at.get("g10_20_ret_ratio", fp.get("g10_20_ret_ratio", live_ev.get("g10_20_ret_ratio")))
            fp["q_pre_5_atr"] = raw_at.get("q_pre_5_atr", fp.get("q_pre_5_atr"))
            fp["vf_over_vs_5_10"] = raw_at.get("vf_over_vs_5_10", fp.get("vf_over_vs_5_10"))
            fp["is_terminal_char1_wobble"] = bool(raw_at.get("is_terminal_char1_wobble", fp.get("is_terminal_char1_wobble", live_ev.get("is_terminal_char1_wobble"))))
            fp["is_slow_s_spine_intact"] = bool(raw_at.get("is_slow_s_spine_intact", fp.get("is_slow_s_spine_intact", live_ev.get("is_slow_s_spine_intact"))))
        cohort_stats = _cohort_stats(self.project, event, fp)
        hyps = load_hypotheses(self.project, self.research_root)
        matched_hyps = _match_hypotheses(hyps, j.get("reasons") if j else None, j.get("note") if j else None, j.get("hypothesis_id") if j else None)
        if fp.get("is_micro_ma20_35_counter") and not any(h["id"] == "H-08" for h in matched_hyps):
            matched_hyps.extend(h for h in hyps if h["id"] == "H-08")
        if fp.get("is_climax_non_pouch") and not any(h["id"] == "H-06" for h in matched_hyps):
            matched_hyps.extend(h for h in hyps if h["id"] == "H-06")
        if fp.get("is_terminal_char1_wobble") and not any(h["id"] == "H-31" for h in matched_hyps):
            matched_hyps.extend(h for h in hyps if h["id"] == "H-31")
        out = {"version": v, "card_id": card_id, "event": event, "frozen_at": card["frozen_at"], "entry": entry,
               "micro": {k: card["micro"].get(k) for k in ("tf", "dataset_id", "trigger_time", "gate_start_time", "gates", "gates_at", "raw_at",
                                                           "gate_macro", "gate_scope", "gates_verified", "active_branch")},
               "fingerprint": fp, "cohort_stats": cohort_stats,
               "near_misses": card.get("near_misses") or [],
               "gate_opportunity_cost": card.get("gate_opportunity_cost") or {},
               "hypotheses": hyps, "matched_hypotheses": matched_hyps,
               "macros": card["macros"], "datasets": datasets, "judgment": j, "revealed": True,
               "filings": self._filed(d, card_id), "gate_names": [list(g) for g in mre.GATES],
               "model": m, "remark": card["remark"]}
        return out

    def _datasets(self, card: dict) -> dict:
        """The frozen datasets, later bars included (no blind judging, ZPJ 2026-11-09)."""
        ev = card["event"]

        def load(dataset_id: str, tf: str) -> dict:
            return live_market_snapshots.get_snapshot(self.project, dataset_id, ev["contract_id"], tf)

        return {"micro": load(card["micro"]["dataset_id"], card["micro"]["tf"]),
                "macros": [load(m["dataset_id"], m["tf"]) for m in card["macros"]]}

    def judge(self, card_id: str, body: dict) -> dict:
        label = body.get("label")
        if label not in WRITE_LABELS:
            raise ValueError("label must be question, note or clear")
        for key in ("entry_rating", "exit_rating"):
            if body.get(key) not in (None, *RATINGS):
                raise ValueError(key + " must be good, not_good or not_sure")
        reasons = body.get("reasons") or []
        if not isinstance(reasons, list) or len(reasons) > 30 or not all(isinstance(r, str) and 0 < len(r) <= 60 for r in reasons):
            raise ValueError("reasons must be a list of short strings")
        note = body.get("note") or ""
        if not isinstance(note, str) or len(note) > 2000:
            raise ValueError("note must be a string up to 2000 characters")
        hyps = load_hypotheses(self.project, self.research_root)
        hypothesis_id = body.get("hypothesis_id") or None
        if hypothesis_id is not None and not any(h["id"] == hypothesis_id for h in hyps):
            raise ValueError("unknown hypothesis_id")
        v, d, card = self._frozen(card_id)
        remark_time = body.get("remark_entry_time")
        if remark_time is not None:
            allowed = {row[0] for row in card["remark"]["rows"]}
            if remark_time not in allowed:
                raise ValueError("remark_entry_time is not a bar in this card's re-mark range")
        prev = _latest(_events(d / "judgments.jsonl"), card_id)
        live_m = _model_from_ledger(card["event"], _ledger_by_signal(self.project), self.project) or card.get("model") or {}
        tf_sec = TF_SECONDS.get(card["micro"]["tf"], 900)
        wall_now_ts = int(body.get("judged_at_ts") or int(datetime.now(_SH).replace(tzinfo=timezone.utc).timestamp()))
        if label == "clear":
            timing = None
        elif prev and prev.get("label") != "clear" and prev.get("timing") in ("pre_exit", "post_exit") and body.get("judged_at_ts") is None:
            timing = prev["timing"]
        elif live_m.get("status") == "open" or not live_m.get("exit_time"):
            timing = "pre_exit"
        else:
            exit_close_ts = int(live_m["exit_time"]) + tf_sec
            timing = "pre_exit" if wall_now_ts < exit_close_ts else "post_exit"
        matched = [h["id"] for h in _match_hypotheses(hyps, reasons, note, hypothesis_id)]
        raw_marks = body.get("draft_marks")
        if label == "clear":
            draft_marks = None
        elif isinstance(raw_marks, dict) and raw_marks:
            draft_marks = raw_marks
        else:
            draft_marks = prev.get("draft_marks") if prev else None
        ratings = {}
        for key in ("entry_rating", "exit_rating"):  # not sent = keep the previous rating
            ratings[key] = None if label == "clear" else (body[key] if key in body else (prev or {}).get(key))
        event = {"card_id": card_id, "at": _now(), "judged_wall_ts": wall_now_ts, "timing": timing,
                 "label": label, **ratings, "reasons": reasons, "note": note, "hypothesis_id": hypothesis_id or (matched[0] if matched else None),
                 "remark_entry_time": remark_time, "draft_marks": draft_marks,
                 "changed_after_reveal": bool(prev and prev.get("label") != label) or bool(prev and prev.get("changed_after_reveal")),
                 "signal_ids": [p["signal_id"] for p in card["event"]["pairs"]]}
        with _LOCK:
            _append(d / "judgments.jsonl", event)
        return self.card(card_id)

    def file(self, card_id: str, body: dict, store: Any, bind_strategy_context_fn: Callable, enrich_sample_fn: Callable,
             dataset_for_sample_fn: Callable) -> dict:
        """Save samples drawn on this card's frozen datasets into strategies (the card's filings.jsonl links them).
        body {"nicetrend": {...}}: several signals of one move into one NiceTrend case instead (_file_nicetrend)."""
        if isinstance(body.get("nicetrend"), dict):
            return self._file_nicetrend(card_id, body["nicetrend"], store, bind_strategy_context_fn, enrich_sample_fn, dataset_for_sample_fn)
        v, d, card = self._frozen(card_id)
        j = _latest(_events(d / "judgments.jsonl"), card_id) or {}  # a rating is optional
        items = body.get("items")
        if not isinstance(items, list) or not items or len(items) > 8:
            raise ValueError("items must list 1 to 8 samples")
        allowed = {**card.get("prior_datasets", {}), **_card_datasets(card)}
        strategies = {s["id"]: s for s in store.list()}
        prepared = []
        for item in items:
            sid, sample = item.get("strategy_id"), item.get("sample")
            if sid not in strategies:
                raise ValueError(f"unknown strategy: {sid}")
            if j.get("label") == "bad" and j.get("remark_entry_time") is None and strategies[sid].get("purpose") == "entry":
                raise ValueError("judged Bad with no better entry: kept as a negative, not filed into an entry strategy")
            if not isinstance(sample, dict):
                raise ValueError("sample must be an object")
            ds_id = sample.get("dataset_id")
            if ds_id not in allowed or sample.get("timeframe") != allowed[ds_id] or sample.get("contract_id") != card["event"]["contract_id"]:
                raise ValueError("sample must be drawn on one of this card's frozen review datasets")
            payload = {k: val for k, val in sample.items() if k not in ("model_review", "strategy_id", "manual_capture_source", "source_match_capture")}
            payload.setdefault("outcome", "pending")
            payload.setdefault("ma_config", {"periods": list(strategies[sid].get("focus_ma_periods") or [3, 5, 10, 20, 35, 50, 60])})
            prepared.append((sid, payload))
        saved = []
        for sid, payload in prepared:
            data = dataset_for_sample_fn(payload)
            bound = bind_strategy_context_fn(store, sid, payload)
            enriched = enrich_sample_fn(bound, data)
            sample = store.add_sample(sid, enriched, render_chart=False)
            saved.append({"strategy_id": sid, "sample_id": sample["id"], "timeframe": sample.get("timeframe")})
        with _LOCK:
            _append(d / "filings.jsonl", {"card_id": card_id, "at": _now(), "items": saved})
        return {"saved": saved, "card": self.card(card_id)}

    def _signal_record(self, card_id: str, v: dict, card: dict, j: dict | None) -> dict:
        """What a NiceTrend case keeps about one signal. The model result is known only after the trigger:
        a record for reading the case, never an entry feature."""
        ev = card["event"]
        m = _model_from_ledger(ev, _ledger_by_signal(self.project), self.project) or card.get("model") or {}
        j = j or {}
        return {
            "card_id": card_id, "model_version": v.get("id"), "model_label": v.get("label"),
            "signal_ids": [p["signal_id"] for p in ev.get("pairs") or []],
            "symbol": ev.get("symbol"), "timeframe": card["micro"].get("tf"), "direction": ev.get("direction"),
            "signal_time": ev.get("signal_time"), "decision_time": ev.get("decision_time"), "trigger_dt": ev.get("trigger_dt"),
            "pairs": [{"macro_tf": p.get("macro_tf"), "pair_role": p.get("pair_role")} for p in ev.get("pairs") or []],
            "model_entry": {"time": card["micro"].get("trigger_time"), "price": m.get("entry"), "stop0": m.get("stop0"), "risk": m.get("risk")},
            "model_result": {"status": m.get("status"), "R": m.get("R"), "exit_reason": m.get("reason"),
                             "exit_time": m.get("exit_time"), "exit_price": m.get("exit_price")},
            "gates_at_trigger": card["micro"].get("gates_at"),
            "entry_rating": j.get("entry_rating"), "exit_rating": j.get("exit_rating"),
            "bookmarked": j.get("label") == "question", "reasons": list(j.get("reasons") or []),
            "note": j.get("note") or "", "hypothesis_id": j.get("hypothesis_id"),
            "your_entry_time": j.get("remark_entry_time"),
        }

    def _file_nicetrend(self, card_id: str, spec: dict, store: Any, bind: Callable, enrich: Callable, dataset_fn: Callable) -> dict:
        """「转入 NiceTrend」(ZPJ 2026-11-16): the ticked signals of one move (same contract, TF, side) become one
        行情演变 case in STR-V2-0015. Pens come from each card's saved marks (trigger TF only); the case keeps a
        model_review list, one entry per signal. A card already in a case updates that case (its bars stay fixed,
        so only marks inside them are added). Saving the case syncs it into the sub-studies like a hand-drawn one."""
        ids = spec.get("card_ids") or [card_id]
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids) or len(ids) > 20:
            raise ValueError("card_ids must list up to 20 cards")
        ids = list(dict.fromkeys([card_id, *ids]))
        infos = []
        for cid in ids:
            v, d, card = self._frozen(cid)
            j = _latest(_events(d / "judgments.jsonl"), cid)
            infos.append((cid, v, d, card, None if j and j.get("label") == "clear" else j))
        ev0 = infos[0][3]["event"]
        for cid, _, _, card, _ in infos:
            ev = card["event"]
            if (ev["contract_id"], card["micro"]["tf"], ev["direction"]) != (ev0["contract_id"], infos[0][3]["micro"]["tf"], ev0["direction"]):
                raise ValueError("一起转入的信号要同品种、同周期、同方向：" + cid)
        strategies = {s["id"]: s for s in store.list()}
        sid = NICETREND_SID
        if strategies.get(sid, {}).get("purpose") != "evolution":
            raise ValueError(sid + " 不是行情演变研究，不能转入")
        cases: set[str] = set()
        for cid, _, d, _, _ in infos:
            for f in self._filed(d, cid):
                for it in f.get("items", []):
                    if it.get("kind") == "nicetrend" and it.get("strategy_id") == sid:
                        cases.add(it["sample_id"])
        old = None
        for sample_id in sorted(cases):
            try:
                s = store.sample(sid, sample_id)
            except (KeyError, StopIteration, ValueError):
                s = None
            if s and not s.get("deleted"):
                if old is not None:
                    raise ValueError("这些信号已分别在不同的 NiceTrend 案例里：" + "、".join(sid + "/" + x for x in sorted(cases)))
                old = s
        tf = infos[0][3]["micro"]["tf"]
        # Marks saved on each card (trigger TF only; the model's own pens are not ZPJ's).
        marks = []
        for cid, _, _, _, j in infos:
            m = ((j or {}).get("draft_marks") or {}).get("micro")
            if isinstance(m, dict):
                marks.append((cid, m))

        def covered(data: dict) -> tuple[set[int], int]:
            times = {int(b["time"]) for b in data.get("bars") or [] if b.get("time") is not None and b.get("is_complete") is not False}
            hits = 0
            for _, m in marks:
                for s in m.get("ma_segments") or []:
                    hits += int(int(s["start_time"]) in times and int(s["end_time"]) in times)
                for key in ("entry_candles", "exit_candles"):
                    b = m.get(key)
                    hits += int(bool(b) and int(b["start_time"]) in times and int(b["end_time"]) in times)
                hits += int(m.get("main_judgment_time") is not None and int(m["main_judgment_time"]) in times)
            return times, hits

        if old is not None:
            data = dataset_fn({"contract_id": old["contract_id"], "timeframe": old["timeframe"], "dataset_id": old["dataset_id"]})
        else:  # the card whose bars hold the most marks (ties: the latest signal)
            best = None
            for cid, _, _, card, _ in sorted(infos, key=lambda x: -int(x[3]["event"]["signal_time"])):
                ds = dataset_fn({"contract_id": card["event"]["contract_id"], "timeframe": tf, "dataset_id": card["micro"]["dataset_id"]})
                score = covered(ds)[1]
                if best is None or score > best[0]:
                    best = (score, ds)
            data = best[1]
        times = covered(data)[0]

        def new_id(prefix: str, n: list[int] = [0]) -> str:
            n[0] += 1
            return f"mr-{prefix}-{int(time.time() * 1000)}-{n[0]}"

        segs = [dict(s) for s in (old or {}).get("ma_segments") or []]
        seg_keys = {(s.get("semantic_role"), int(s["period"]), int(s["start_time"]), int(s["end_time"])) for s in segs}
        boxes = {"entry_candles": [], "exit_candles": []}
        for key in boxes:
            for b in ([old.get(key)] if old and old.get(key) else []) + list((old or {}).get("extra_" + key) or []):
                boxes[key].append(dict(b))
        points = [dict(p) for p in (old or {}).get("pullback_end_points") or []]
        skipped, added = [], {"pens": 0, "entry_candles": 0, "exit_candles": 0, "points": 0}
        for cid, m in marks:
            for s in m.get("ma_segments") or []:
                role = _EVO_ROLE.get(s.get("semantic_role"))
                if not role or str(s.get("id", "")).startswith("model-"):
                    continue
                k = (role, int(s["period"]), int(s["start_time"]), int(s["end_time"]))
                if k in seg_keys:
                    continue
                if k[2] not in times or k[3] not in times:
                    skipped.append(cid + " 均线笔")
                    continue
                seg_keys.add(k)
                segs.append({"id": new_id("seg"), "period": k[1], "start_time": k[2], "end_time": k[3], "semantic_role": role,
                             "annotation_role": "ma_attention", "note": str(s.get("note") or "")})
                added["pens"] += 1
            for key in boxes:
                b = m.get(key)
                if not b:
                    continue
                a, z = int(b["start_time"]), int(b["end_time"])
                if any(int(x["start_time"]) == a and int(x["end_time"]) == z for x in boxes[key]):
                    continue
                if a not in times or z not in times:
                    skipped.append(cid + (" 入场K线框" if key == "entry_candles" else " 离场K线框"))
                    continue
                boxes[key].append({"id": new_id("box"), "start_time": a, "end_time": z, "low": float(b["low"]), "high": float(b["high"]), "note": str(b.get("note") or "")})
                added[key] += 1
            t = m.get("main_judgment_time")
            if t is not None and not any(int(p["time"]) == int(t) for p in points):
                if int(t) in times:
                    points.append({"id": new_id("point"), "time": int(t), "note": ""})
                    added["points"] += 1
                else:
                    skipped.append(cid + " 回调结束点")
        for key in boxes:
            boxes[key].sort(key=lambda b: int(b["start_time"]))
        points.sort(key=lambda p: int(p["time"]))
        if not (segs or boxes["entry_candles"] or boxes["exit_candles"] or points):
            raise ValueError("这些信号上还没有画笔（均线笔 / K线框 / 回调结束点）：先在卡上画好并保存，再转入")
        records = {r["card_id"]: r for r in ((old or {}).get("model_review") or {}).get("signals") or []}
        for cid, v, _, card, j in infos:
            records[cid] = self._signal_record(cid, v, card, j)
        signals = sorted(records.values(), key=lambda r: int(r.get("signal_time") or 0))
        geometry = {
            "ma_segments": segs,
            "entry_candles": boxes["entry_candles"][0] if boxes["entry_candles"] else None,
            "extra_entry_candles": boxes["entry_candles"][1:],
            "exit_candles": boxes["exit_candles"][0] if boxes["exit_candles"] else None,
            "extra_exit_candles": boxes["exit_candles"][1:],
            "pullback_end_points": points,
            "model_review": {"source": "model_review", "signals": signals, "filed_at": _now(),
                             "note": "模型结果（model_result）是触发之后才知道的信息，只作记录，不作入场特征。"},
        }
        if old is None:
            zh = {"long": "多", "short": "空"}.get(ev0["direction"], "")
            name = str(ev0.get("name") or ev0.get("symbol") or "").split()[0]
            title = str(spec.get("title") or "").strip() or f"{name} {tf} {zh} · 模型复盘 {len(signals)} 个信号"
            payload = {"schema_version": 3, "purpose": "evolution", "contract_id": ev0["contract_id"], "timeframe": tf,
                       "dataset_id": data["dataset_id"],
                       "ma_config": [{"period": p, "color": c, "width": w} for p, c, w in zip(mre.data_adapter.MA_PERIODS, mre.data_adapter.MA_COLORS, mre.data_adapter.MA_WIDTHS)],
                       "title": title[:200], "narrative": "", "overall_range": None, "stages": [], "relations": [],
                       "evolution_direction": ev0["direction"], "evolution_direction_source": "manual",
                       "research_meta": {"family": "", "groups": [], "main_ma": [], "aux_ma": [], "event_id": "", "hypotheses": "", "linked_samples": []},
                       **geometry}
            saved = store.add_sample(sid, enrich(bind(store, sid, payload), data), render_chart=False)
        else:
            patch = bind(store, sid, dict(geometry), old=old)
            saved = store.update_sample(sid, old["id"], enrich({**old, **patch}, data), render_chart=False)
        sync = {}
        try:
            import evolution_sync
            sync = evolution_sync.sync_case(store, sid, saved, trusted=data, bind=bind, enrich=lambda p, dd: enrich(p, dd))
        except Exception as exc:  # the case is saved; report, never fail
            sync = {"errors": [{"error": str(exc)}], "created": [], "updated": [], "deleted": []}
        item = {"strategy_id": sid, "sample_id": saved["id"], "timeframe": tf, "kind": "nicetrend", "cards": ids}
        with _LOCK:
            for cid, _, d, _, _ in infos:
                _append(d / "filings.jsonl", {"card_id": cid, "at": _now(), "items": [item]})
        return {"saved": [{"strategy_id": sid, "sample_id": saved["id"], "timeframe": tf}], "updated": old is not None,
                "added": added, "skipped": skipped, "signals": len(signals), "sync": sync, "card": self.card(card_id)}

    def negatives(self) -> dict:
        """Latest judgment is Bad with no better entry marked: kept as lookalike-false negatives, per model version."""
        root = Path(self.research_root) / MR_DIRNAME
        out = []
        for d in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
            latest: dict[str, dict] = {}
            for e in _events(d / "judgments.jsonl"):
                latest[e.get("card_id")] = e
            out += [{**e, "version_id": d.name} for e in latest.values() if e.get("label") == "bad" and e.get("remark_entry_time") is None]
        return {"negatives": out}

    # ---- Drop-in Research JSON Queues (strategy-research-v2/MR-模型复盘/research_queues/*.json) ----
    def _rq_dir(self) -> Path:
        return Path(self.research_root) / MR_DIRNAME / "research_queues"

    def _rq_file(self, queue_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", str(queue_id or "")):
            raise ValueError("invalid research queue id")
        p = self._rq_dir() / f"{queue_id}.json"
        if not p.is_file():
            backup = Path(self.research_root) / MR_DIRNAME / ".backup_research_queues" / f"{queue_id}.json"
            if backup.is_file():
                return backup
            raise FileNotFoundError(f"research queue not found: {queue_id}")
        return p

    def clear_research_queues(self) -> dict:
        deleted = 0
        import shutil

        bak = self._rq_dir() / ".backup_research_queues"
        for path in self._rq_dir().glob("*.json"):
            if not path.is_file():
                continue
            data = _read_json(path, {})
            if not isinstance(data, dict) or "signals" not in data:
                continue  # never touch non-queue JSON
            bak.mkdir(exist_ok=True)
            dst = bak / path.name
            if dst.exists():
                import time as _time
                dst = bak / f"{path.stem}.{int(_time.time() * 1000)}.json"
            shutil.move(str(path), str(dst))
            deleted += 1
        return {"deleted": deleted, **self.list_research_queues()}

    def list_research_queues(self) -> dict:
        d = self._rq_dir()
        queues = []
        if d.is_dir():
            for p in sorted(d.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
                data = _read_json(p, {})
                if not isinstance(data, dict) or "signals" not in data:
                    continue  # skip non-queue JSON (e.g. legacy preflight diagnosis cards)
                sigs = data.get("signals") or []
                queues.append({
                    "id": p.stem,
                    "title": str(data.get("title") or p.stem),
                    "count": len(sigs),
                    "path": str(p),
                })
        return {"queues": queues}

    def research_queue_cards(self, queue_id: str) -> dict:
        p = self._rq_file(queue_id)
        data = _read_json(p, {})
        sigs = list(data.get("signals") or [])
        pos_by_sid = {str(x.get("signal_id")): x for x in (data.get("positions") or []) if x.get("signal_id")}
        j_map: dict[str, dict] = {}
        for ev in _events(self._rq_dir() / f"{queue_id}.judgments.jsonl"):
            j_map[str(ev.get("card_id"))] = ev
        cards = []
        for s in sigs:
            sid = str(s.get("signal_id") or "")
            if not sid:
                continue
            tf = str(s.get("micro_tf") or s.get("timeframe") or "15m")
            sig_t = int(s.get("signal_time") or 0)
            direction = str(s.get("direction") or "long")
            strat = str(s.get("strategy_id") or (s.get("metrics") or {}).get("strategy_id") or "Research")
            pos = pos_by_sid.get(sid)
            j = j_map.get(sid)
            if j and j.get("label") == "clear":
                j = None
            result = None
            if pos:
                ret_r = pos.get("ret_2t_r", pos.get("ret_r"))
                result = {
                    "status": "open" if pos.get("_status") == "open" else "closed",
                    "R": ret_r,
                    "reason": pos.get("exit_reason") or "closed",
                    "entry": pos.get("entry_price") or s.get("entry_price"),
                    "stop0": pos.get("sl_price") or s.get("sl_price"),
                    "risk": pos.get("risk_points") or s.get("risk_points"),
                    "exit_time": pos.get("exit_time"),
                    "bars_held": pos.get("bars_held"),
                    "strategies": [strat],
                    "strategy_tag": strat,
                }
            cards.append({
                "id": sid,
                "rank_index": s.get("rank_index", s.get("rank")),
                "version_id": f"rq_{queue_id}",
                "symbol": s.get("symbol"),
                "contract_id": s.get("contract_id") or ("tianqin:" + str(s.get("symbol"))),
                "name": s.get("name") or s.get("symbol"),
                "micro_tf": tf,
                "direction": direction,
                "signal_time": sig_t,
                "trigger_dt": _fmt_dt(sig_t),
                "pairs": [{"macro_tf": s.get("macro_tf") or tf, "signal_id": sid, "pair_role": s.get("pair_role") or strat, "in_ledger": pos is not None}],
                "strategies": [strat],
                "strategy_tag": strat,
                "status": "judged" if (j and j.get("label") == "question") else ("noted" if (j and (j.get("note") or j.get("entry_rating") or j.get("exit_rating") or j.get("shape_label") or j.get("entry_label"))) else "todo"),
                "note": (j or {}).get("note"),
                "reasons": (j or {}).get("reasons") or [],
                "entry_rating": (j or {}).get("entry_rating"),
                **{k: (j or {}).get(k) for k in ("shape_label", "entry_label", "timing_label", "diff_tags", "future_visible")},
                "exit_rating": (j or {}).get("exit_rating"),
                "result": result,
            })
        cards.sort(key=lambda c: (c.get("rank_index") or 10**9, -int(c.get("signal_time") or 0)))
        return {
            "queue_id": queue_id,
            "title": str(data.get("title") or queue_id),
            "hypotheses": load_hypotheses(self.project, self.research_root),
            "saved_reasons": [],
            "cards": cards,
        }

    def research_queue_card(self, queue_id: str, card_id: str) -> dict:
        p = self._rq_file(queue_id)
        data = _read_json(p, {})
        sig = next((s for s in (data.get("signals") or []) if str(s.get("signal_id")) == card_id), None)
        if sig is None:
            raise FileNotFoundError(f"card not found in research queue {queue_id}: {card_id}")
        pos = next((x for x in (data.get("positions") or []) if str(x.get("signal_id")) == card_id), None)
        tf = str(sig.get("micro_tf") or sig.get("timeframe") or "15m")
        sig_t = int(sig.get("signal_time") or 0)
        direction = str(sig.get("direction") or "long")
        strat = str(sig.get("strategy_id") or (sig.get("metrics") or {}).get("strategy_id") or "Research")
        rows_ds, cid, idx = scoring_chart_rows(self.project, sig, tf)
        bars = rows_ds["bars"]
        times = [int(b["time"]) for b in bars]
        sig_t = times[idx]
        exit_t = int(pos["exit_time"]) if (pos and pos.get("exit_time") is not None) else sig_t
        exit_idx = times.index(exit_t) if exit_t in times else idx
        lo = max(0, min(idx - MICRO_BEFORE + 1, times.index(int(sig["scoring_window_start_ts"])) - max(sig.get("active_ma_periods") or [1]) + 1)) if sig.get("scoring_window_start_ts") is not None else max(0, idx - MICRO_BEFORE + 1)
        hi = min(len(bars), max(idx + MICRO_AFTER + 1, exit_idx + 20))
        ds_id = _freeze(self.project, rows_ds, lo, hi)
        micro_ds = live_market_snapshots.get_snapshot(self.project, ds_id, cid, tf)
        j = _latest(_events(self._rq_dir() / f"{queue_id}.judgments.jsonl"), card_id)
        if j and j.get("label") == "clear":
            j = None
        entry_p = float((pos or {}).get("entry_price") or sig.get("entry_price") or bars[idx]["close"])
        sl_p = float((pos or {}).get("sl_price") or sig.get("sl_price") or entry_p)
        risk = float((pos or {}).get("risk_points") or sig.get("risk_points") or abs(entry_p - sl_p) or 1.0)
        model = {
            "source": f"research_queue:{queue_id}",
            "signal_id": card_id,
            "status": "open" if (pos and pos.get("_status") == "open") else "closed",
            "entry": entry_p,
            "stop0": sl_p,
            "risk": risk,
            "exit_time": (pos or {}).get("exit_time"),
            "exit_price": None,
            "R": (pos or {}).get("ret_2t_r", (pos or {}).get("ret_r")),
            "reason": (pos or {}).get("exit_reason") or "closed",
            "bars_held": (pos or {}).get("bars_held"),
            "strategy_tag": strat,
            "strategies": [strat],
        }
        event_sym = cid.split(':', 1)[1] if ':' in cid else sig["symbol"]
        event = {
            "id": card_id,
            "symbol": event_sym,
            "contract_id": cid,
            "name": sig.get("name") or event_sym,
            "micro_tf": tf,
            "direction": direction,
            "signal_time": sig_t,
            "decision_time": int(sig["scoring_decision_ts"]) if sig.get("scoring_decision_ts") is not None else sig_t + TF_SECONDS.get(tf, 900),
            "trigger_dt": _fmt_dt(sig_t),
            "pairs": [{"macro_tf": sig.get("macro_tf") or tf, "signal_id": card_id, "pair_role": sig.get("pair_role") or strat, "in_ledger": pos is not None}],
            "highlight_mas": {"micro": sig["active_ma_periods"]} if sig.get("active_ma_periods") else sig.get("highlight_mas") or {},
            **{k: sig[k] for k in ("candidate_uid", "rank_index", "scoring_window_start_ts", "scoring_span_bars", "scoring_contract_id", "scoring_decision_ts", "active_ma_periods", "role_assignment") if k in sig},
            "entry_price": entry_p,
            "sl_price": sl_p,
            "risk_points": risk,
            "strategies": [strat],
            "strategy_tag": strat,
            "machine_pens": [
                {
                    "period": int(p["period"]),
                    "start_time": int(p["start_time"]),
                    "end_time": int(p["end_time"]),
                    "role": str(p.get("role") or p.get("semantic_role") or "unclassified"),
                }
                for p in (sig.get("machine_pens") or (sig.get("prefilled_sample_draft") or {}).get("ma_segments") or [])
                if isinstance(p, dict) and p.get("period") is not None and p.get("start_time") is not None and p.get("end_time") is not None
            ],
        }
        return {
            "version": {"id": f"rq_{queue_id}", "label": str(data.get("title") or queue_id)},
            "card_id": card_id,
            "queue_id": queue_id,
            "event": event,
            "entry": {"time": sig_t, "price": entry_p, "stop0": sl_p, "risk": risk},
            "micro": {"tf": tf, "dataset_id": ds_id, "trigger_time": sig_t, "gates": {}},
            "fingerprint": {"river_state": (sig.get("metrics") or {}).get("river_state") or "inside_river_tangle"},
            "hypotheses": load_hypotheses(self.project, self.research_root),
            "matched_hypotheses": [],
            "macros": [],
            "datasets": {"micro": micro_ds, "macros": []},
            "judgment": j,
            "revealed": True,
            "filings": [],
            "gate_names": [],
            "model": model,
            "remark": [],
        }

    def judge_research_queue_card(self, queue_id: str, card_id: str, body: dict) -> dict:
        self._rq_file(queue_id)
        label = body.get("label")
        if label not in WRITE_LABELS:
            raise ValueError("label must be question, clear, good, bad, soso, or note")
        rec = {
            "card_id": card_id,
            "at": _now(),
            "label": label,
            "reasons": list(body.get("reasons") or []),
            "note": str(body.get("note") or ""),
            "entry_rating": body.get("entry_rating"),
            "exit_rating": body.get("exit_rating"),
        }
        for key, allowed in {"shape_label": {"MATCH", "PARTIAL", "MISMATCH", "UNSURE"}, "entry_label": {"TAKE", "SKIP", "UNSURE"}, "timing_label": {"EARLY", "ON_TIME", "LATE", "UNFORMED"}}.items():
            if body.get(key) is not None and body[key] not in allowed:
                raise ValueError(f'Invalid {key}')
            rec[key] = body.get(key)
        tags = body.get('diff_tags') or []
        if not isinstance(tags, list) or set(tags) - {'bg_trend', 'ma_arc', 'deduction_fake', 'kline_choppy', 'space_wall', 'overextended'}:
            raise ValueError('Invalid diff_tags')
        rec.update(diff_tags=tags, future_visible=bool(body.get('future_visible', True)))
        queue = _read_json(self._rq_file(queue_id), {})
        rec.update(queue_version=queue.get('alignment_session_hash'), git_commit=queue.get('git_commit'), metric_version=queue.get('metric_version') or queue.get('seed_anchor', {}).get('metric_version'))
        bridge_sync: dict[str, Any] = {"ok": True}
        with _LOCK:
            _append(self._rq_dir() / f"{queue_id}.judgments.jsonl", rec)
            try:
                from quant_lib.self_learner.feedback_bridge import sync_workbench_judgments
                sync_workbench_judgments(self.project, queue_id=queue_id)
            except Exception as exc:
                bridge_sync = {"ok": False, "error": str(exc)}
        card = self.research_queue_card(queue_id, card_id)
        card["bridge_sync"] = bridge_sync
        return card
