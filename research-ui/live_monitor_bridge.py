from __future__ import annotations

import hashlib
import json
import math
import sys
import threading
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Callable, Dict

from ma_annotations import enrich_ma_segments


_CACHE_LOCK = threading.Lock()
_SHADOW_DOC_CACHE: dict[str, tuple[Any, dict[str, Any]]] = {}
_HIST_LB_CACHE: dict[str, tuple[tuple[Any, ...], dict[str, Any], dict[str, Any]]] = {}
_SHADOW_SUMMARY_CACHE: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
_SHADOW_DETAIL_CACHE: dict[tuple[str, str], tuple[Any, dict[str, Any]]] = {}


def _stat_token(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _read_shadow_doc_cached(shadow_path: Path) -> tuple[tuple[int, int] | None, dict[str, Any]]:
    key = str(shadow_path.resolve())
    token = _stat_token(shadow_path)
    with _CACHE_LOCK:
        hit = _SHADOW_DOC_CACHE.get(key)
        if hit and hit[0] == token:
            return token, hit[1]
    doc = _read_json(shadow_path, {})
    if not isinstance(doc, dict):
        doc = {}
    with _CACHE_LOCK:
        if len(_SHADOW_DOC_CACHE) >= 4 and key not in _SHADOW_DOC_CACHE:
            _SHADOW_DOC_CACHE.clear()
        _SHADOW_DOC_CACHE[key] = (token, doc)
    return token, doc


def _live_state_dir(project_root: Path) -> Path:
    return Path(project_root) / "live_monitor" / "state"


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _refresh_markdown_board(project_root: Path) -> None:
    try:
        live_dir = Path(project_root) / "live_monitor"
        if str(live_dir) not in sys.path:
            sys.path.insert(0, str(live_dir))
        import paper_ledger
        paper_ledger.write_markdown_board(_live_state_dir(project_root))
    except Exception:
        pass


def get_summary(project_root: Path) -> Dict[str, Any]:
    state_dir = _live_state_dir(project_root)
    cfg = _read_json(Path(project_root) / "live_monitor" / "config.json", {})
    heartbeat = _read_json(state_dir / "heartbeat.json", {"status": "not_started"})
    signals_doc = _read_json(state_dir / "signals_index.json", {"signals": []})
    positions_doc = _read_json(state_dir / "positions.json", {"open_positions": {}, "closed_positions": []})

    signals = list(signals_doc.get("signals", []))
    raw_open = positions_doc.get("open_positions") or []
    open_positions = list(raw_open.values()) if isinstance(raw_open, dict) else list(raw_open)
    closed_positions = list(positions_doc.get("closed_positions") or [])
    eng_cfg = cfg.get("strategy_engine") or {}
    exclude_cr = bool(eng_cfg.get("exclude_counter_river", True))
    small_min_stop_ticks = float(eng_cfg.get("small_min_stop_ticks", 0.0) or 0.0)
    if exclude_cr:
        signals = [s for s in signals if (s.get("metrics") or {}).get("river_state") != "counter_river_headwind"]
        open_positions = [p for p in open_positions if p.get("river_state") != "counter_river_headwind"]
        closed_positions = [p for p in closed_positions if p.get("river_state") != "counter_river_headwind"]
    if small_min_stop_ticks > 0:
        def _sig_pass_stop_ticks(s: dict[str, Any]) -> bool:
            mtf = s.get("micro_tf") or s.get("timeframe")
            if mtf not in ("30m", "15m", "10m", "5m"):
                return True
            m = s.get("metrics") or {}
            st = float(m.get("stop_ticks") or ((float(m.get("risk_points") or s.get("risk_points") or 0.0) / float(m.get("tick_size") or 1.0)) if float(m.get("tick_size") or 0.0) > 0 else 999.0))
            return st >= small_min_stop_ticks - 1e-9
        def _pos_pass_stop_ticks(p: dict[str, Any]) -> bool:
            mtf = p.get("timeframe")
            if mtf not in ("30m", "15m", "10m", "5m"):
                return True
            st = float(p.get("stop_ticks") or ((float(p.get("risk_points") or 0.0) / float(p.get("tick_size") or 1.0)) if float(p.get("tick_size") or 0.0) > 0 else 999.0))
            return st >= small_min_stop_ticks - 1e-9
        signals = [s for s in signals if _sig_pass_stop_ticks(s)]
        open_positions = [p for p in open_positions if _pos_pass_stop_ticks(p)]
        closed_positions = [p for p in closed_positions if _pos_pass_stop_ticks(p)]

    norm_signals: list[dict[str, Any]] = []
    for s in signals:
        sc = dict(s)
        sc["signal_dt"] = sc.get("signal_dt") or (sc.get("signal_source_time") or "")[:19].replace("T", " ")
        if sc.get("exit_marker"):
            em = dict(sc["exit_marker"])
            if em.get("pnl_pct") is None:
                em["pnl_pct"] = round(float(em.get("realized_return_pct") or 0.0) * 100, 2)
            if em.get("bars_held") is None:
                em["bars_held"] = em.get("hold_bars", 0)
            if not em.get("exit_reason"):
                em["exit_reason"] = em.get("exit_reason_cn") or "平仓"
            sc["exit_marker"] = em
        norm_signals.append(sc)

    norm_open: list[dict[str, Any]] = []
    for p in open_positions:
        pc = dict(p)
        pc["entry_dt"] = pc.get("entry_dt") or (pc.get("signal_source_time") or "")[:19].replace("T", " ")
        pc["bars_held"] = pc.get("bars_held") if pc.get("bars_held") is not None else pc.get("hold_bars", 0)
        pc["last_price"] = pc.get("current_price", pc.get("entry_price"))
        if pc.get("unrealized_pnl_pct") is None:
            pc["unrealized_pnl_pct"] = round(float(pc.get("unrealized_return_pct") or 0.0) * 100, 2)
        norm_open.append(pc)

    norm_closed: list[dict[str, Any]] = []
    for p in closed_positions:
        pc = dict(p)
        pc["entry_dt"] = pc.get("entry_dt") or (pc.get("signal_source_time") or "")[:19].replace("T", " ")
        pc["exit_dt"] = pc.get("exit_dt") or (pc.get("exit_source_time") or "")[:19].replace("T", " ")
        pc["bars_held"] = pc.get("bars_held") if pc.get("bars_held") is not None else pc.get("hold_bars", 0)
        pc["exit_reason"] = pc.get("exit_reason_cn") or pc.get("exit_reason", "平仓")
        pc["last_price"] = pc.get("exit_price", pc.get("current_price", pc.get("entry_price")))
        if pc.get("pnl_pct") is None:
            pc["pnl_pct"] = round(float(pc.get("realized_return_pct") or 0.0) * 100, 2)
        norm_closed.append(pc)

    tier1_count = sum(1 for s in signals if s.get("tier") == "tier1_action")
    tier2_count = sum(1 for s in signals if s.get("tier") == "tier2_watch")
    fractal_count = sum(1 for s in signals if s.get("signal_type") == "fractal_penetration")
    unreviewed_count = sum(1 for s in signals if not s.get("reviewed"))

    return {
        "heartbeat": heartbeat,
        "signals": norm_signals,
        "open_positions": norm_open,
        "closed_positions": norm_closed[:50],
        "counts": {
            "total_signals": len(signals),
            "tier1_count": tier1_count,
            "tier2_count": tier2_count,
            "fractal_count": fractal_count,
            "unreviewed_count": unreviewed_count,
            "open_positions_count": len(open_positions),
        },
        "target_strategy_id": cfg.get("target_strategy_id_for_review", "STR-V2-0012"),
    }


def get_ledger(project_root: Path) -> Dict[str, Any]:
    """Every paper-ledger trade (open and closed), read-only, for the 虚拟持仓统计 view.

    The summary only carries the latest 50 closed trades; statistics need all of them.
    R is the ledger's own `ret_r` (run engine), never recomputed here.
    """
    state_dir = _live_state_dir(project_root)
    cfg = _read_json(Path(project_root) / "live_monitor" / "config.json", {})
    positions_doc = _read_json(state_dir / "positions.json", {"open_positions": {}, "closed_positions": []})
    heartbeat = _read_json(state_dir / "heartbeat.json", {})
    raw_open = positions_doc.get("open_positions") or []
    open_positions = list(raw_open.values()) if isinstance(raw_open, dict) else list(raw_open)
    closed_positions = list(positions_doc.get("closed_positions") or [])
    eng_cfg = cfg.get("strategy_engine") or {}
    exclude_cr = bool(eng_cfg.get("exclude_counter_river", True))
    small_min_stop_ticks = float(eng_cfg.get("small_min_stop_ticks", 0.0) or 0.0)
    if exclude_cr:
        open_positions = [p for p in open_positions if p.get("river_state") != "counter_river_headwind"]
        closed_positions = [p for p in closed_positions if p.get("river_state") != "counter_river_headwind"]
    if small_min_stop_ticks > 0:
        def _pos_pass(p: dict[str, Any]) -> bool:
            mtf = p.get("timeframe")
            if mtf not in ("30m", "15m", "10m", "5m"):
                return True
            st = float(p.get("stop_ticks") or ((float(p.get("risk_points") or 0.0) / float(p.get("tick_size") or 1.0)) if float(p.get("tick_size") or 0.0) > 0 else 999.0))
            return st >= small_min_stop_ticks - 1e-9
        open_positions = [p for p in open_positions if _pos_pass(p)]
        closed_positions = [p for p in closed_positions if _pos_pass(p)]
    _tf_sec = {"1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400}
    rows: list[dict[str, Any]] = []
    for status, items in (("open", open_positions), ("closed", closed_positions)):
        for p in items:
            ret_r = p.get("ret_r")
            ret_r_f = float(ret_r) if ret_r is not None else None
            best_fav_r = p.get("best_fav_r")
            best_fav_f = float(best_fav_r) if best_fav_r is not None else None
            cost_1t = float(p.get("cost_1t_r") or 0.0)
            net_r = p.get("net_ret_r")
            net_r_f = float(net_r) if net_r is not None else (round(ret_r_f - cost_1t, 3) if ret_r_f is not None else None)
            tf = str(p.get("timeframe") or "")
            macro_tf = str(p.get("macro_tf") or "")
            tf_s = _tf_sec.get(tf, 0)
            sig_t = int(p.get("signal_time") or 0)
            ex_t = int(p.get("exit_time") or p.get("last_bar_time") or sig_t)
            e_close = int(p.get("entry_close_ts") or (sig_t + tf_s))
            x_close = int(p.get("exit_close_ts") or (ex_t + tf_s))
            be_close = p.get("breakeven_close_ts")
            if be_close is None and p.get("breakeven_armed"):
                # Fallback if older position record did not persist breakeven_close_ts
                be_close = e_close + tf_s
            rows.append({
                "position_id": p.get("position_id"),
                "signal_id": p.get("signal_id"),
                "symbol": p.get("symbol"),
                "name": p.get("name") or p.get("symbol"),
                "timeframe": tf,
                "macro_tf": macro_tf,
                "pair": f"{macro_tf}→{tf}" if macro_tf else tf,
                "pair_role": p.get("pair_role") or "",
                "sub_branch": p.get("sub_branch") or "L0_Base",
                "strategy_run": p.get("strategy_run") or "",
                "direction": p.get("direction"),
                "status": status,
                "entry_time": p.get("signal_time"),
                "entry_dt": (p.get("signal_source_time") or "")[:16].replace("T", " "),
                "entry_price": p.get("entry_price"),
                "sl_price": p.get("sl_price"),
                **({"risk_points": p["risk_points"]} if "risk_points" in p else {}),
                "active_stop_price": p.get("active_stop_price"),
                "exit_time": p.get("exit_time") if status == "closed" else None,
                "exit_dt": (p.get("exit_source_time") or "")[:16].replace("T", " ") if status == "closed" else "",
                "exit_price": p.get("exit_price") if status == "closed" else None,
                "last_price": p.get("current_price"),
                "ret_r": ret_r_f,
                "net_ret_r": net_r_f,
                "cost_1t_r": round(cost_1t, 4),
                "best_fav_r": best_fav_f,
                "leg1_closed": bool(p.get("leg1_closed", (best_fav_f or 0.0) >= 2.0)),
                "breakeven_armed": bool(p.get("breakeven_armed", False)),
                "exit_reason": p.get("exit_reason") if status == "closed" else "open",
                "exit_reason_cn": p.get("exit_reason_cn") or "",
                "bars_held": p.get("bars_held") if p.get("bars_held") is not None else p.get("hold_bars"),
                "_e_close": e_close,
                "_x_close": x_close,
                "_be_close": int(be_close) if be_close is not None else None,
                "_macro_s": _tf_sec.get(macro_tf, 0),
                "_micro_s": tf_s,
            })

    # Compute Unified_Safe_Pyramiding (cross-TF shared account per symbol, ordered by bar close timestamp)
    by_sym: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_sym.setdefault(str(r.get("symbol") or ""), []).append(r)
    for sym, sym_rows in by_sym.items():
        sym_rows.sort(key=lambda r: (r["_e_close"], -r["_macro_s"], -r["_micro_s"], str(r.get("signal_id") or "")))
        active_u: list[dict[str, Any]] = []
        for r in sym_rows:
            ec = r["_e_close"]
            active_u = [old for old in active_u if old["status"] == "open" or old["_x_close"] >= ec]
            can_add = all(
                (old["_be_close"] is not None and old["_be_close"] < ec)
                for old in active_u
            )
            r["in_unified"] = bool(can_add)
            if can_add:
                active_u.append(r)
    for r in rows:
        for k in ("_e_close", "_x_close", "_be_close", "_macro_s", "_micro_s"):
            r.pop(k, None)
    engine = cfg.get("strategy_engine") or {}
    return {
        "model_version": {
            "run": engine.get("run"),
            "entry_mode": engine.get("entry_mode"),
            "sideways_filter": engine.get("sideways_filter"),
            "exit_mode": engine.get("exit_mode"),
            "position_mode": engine.get("position_mode"),
            "hold_bars_max": engine.get("hold_bars_max"),
        },
        "updated_at": heartbeat.get("updated_at"),
        "rows": rows,
    }


_SHANGHAI = ZoneInfo("Asia/Shanghai")


def _shadow_card_id(p: dict[str, Any]) -> str | None:
    # Match model_review._shadow_ledger_data_uncached: side takes precedence.
    from model_review import card_id_for
    symbol = p.get("symbol") or p.get("sym")
    tf = p.get("micro_tf")
    try:
        ts = int(p.get("signal_time") or p.get("entry_ts") or 0)
        side = int(p.get("side") or (1 if p.get("direction") == "long" else -1))
    except (TypeError, ValueError):
        return None
    if not symbol or not tf or not ts:
        return None
    return card_id_for(symbol, tf, ts, "long" if side > 0 else "short")


def _shadow_time(value: Any) -> tuple[int | None, str]:
    """Return chart wall-clock seconds and Shanghai display, as used by monitor bars."""
    if value is None or value == "":
        return None, ""
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            dt = datetime.fromtimestamp(float(value), timezone.utc).replace(tzinfo=_SHANGHAI)
        else:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_SHANGHAI)
            dt = dt.astimezone(_SHANGHAI)
        return int(dt.replace(tzinfo=timezone.utc).timestamp()), dt.strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError, OverflowError, OSError):
        return None, ""


def _shadow_rows(ledger: Any) -> list[dict[str, Any]]:
    if not isinstance(ledger, dict):
        return []
    rows = []
    open_k = "xch3_open_positions" if "xch3_open_positions" in ledger else "open_positions"
    closed_k = "xch3_closed_positions" if "xch3_closed_positions" in ledger else "closed_positions"
    for status, key in (("open", open_k), ("closed", closed_k)):
        for p in ledger.get(key) or []:
            if not isinstance(p, dict):
                continue
            entry_ts, entry_dt = _shadow_time(p.get("signal_time") or p.get("entry_ts") or p.get("signal_source_time") or p.get("entry_time"))
            if p.get("signal_source_time") or p.get("entry_time"):
                _, entry_dt = _shadow_time(p.get("signal_source_time") or p.get("entry_time"))
            exit_ts, exit_dt = _shadow_time(p.get("exit_time") or p.get("exit_source_time")) if status == "closed" else (None, "")
            if status == "closed" and p.get("exit_source_time"):
                _, exit_dt = _shadow_time(p.get("exit_source_time"))
            micro, macro = p.get("micro_tf") or "", p.get("macro_tf") or ""
            side = p.get("side")
            direction = ("long" if side > 0 else "short") if isinstance(side, (int, float)) and side else p.get("direction")
            rows.append({
                "position_id": p.get("position_id"), "signal_id": p.get("signal_id"),
                "card_id": _shadow_card_id(p), "symbol": p.get("symbol") or p.get("sym"),
                "name": p.get("name") or p.get("symbol") or p.get("sym"),
                "timeframe": micro, "macro_tf": macro, "pair": (p.get("pair") or (f"{macro}→{micro}" if macro else micro)).replace("->", "→"),
                "sub_branch": p.get("branch") or p.get("sub_branch") or "",
                "direction": direction, "status": status,
                "entry_time": entry_ts, "signal_time": entry_ts, "signal_source_time": p.get("signal_source_time") or p.get("entry_time"),
                "entry_dt": entry_dt, "exit_time": exit_ts, "exit_dt": exit_dt,
                "entry_price": p.get("entry_price") if p.get("entry_price") is not None else p.get("entry_p"),
                "sl_price": p.get("sl_price") if p.get("sl_price") is not None else p.get("sl_p"),
                **({"risk_points": p["risk"]} if "risk" in p else {"risk_points": p["risk_points"]} if "risk_points" in p else {}),
                "exit_price": p.get("exit_price") if status == "closed" else None,
                "last_price": p.get("current_price"), "ret_r": p.get("ret_r"),
                "net_ret_r": p.get("net_1t_r") if p.get("net_1t_r") is not None else p.get("net_ret_r"),
                "net2t_ret_r": p.get("net_2t_r"), "best_fav_r": p.get("best_fav_r"),
                "exit_reason": p.get("exit_reason") if status == "closed" else "open",
                "bars_held": p.get("bars_held") if p.get("bars_held") is not None else p.get("hold_bars"),
            })
    return rows


def _shadow_detail(doc: dict[str, Any], name: str) -> dict[str, Any]:
    strategies = doc.get("standalone_strategies") or {}
    forward = strategies.get("forward_since_2026_11_09") or {}
    rolling = strategies.get("rolling_window") or {}
    if name not in forward and name not in rolling:
        raise KeyError(f"unknown standalone strategy: {name}")
    fwd = _shadow_rows(forward.get(name))
    # Identity includes pair because a card can combine multiple independent trades.
    def key(row: dict[str, Any]) -> tuple:
        return (row.get("symbol"), row.get("pair"), row.get("entry_time"), row.get("direction"))
    fwd_keys = {key(row) for row in fwd}
    since = str(doc.get("forward_freeze_date") or "")[:10]
    replay = [r for r in _shadow_rows(rolling.get(name))
              if r.get("entry_dt") and since and r["entry_dt"][:10] < since and key(r) not in fwd_keys]
    return {"name": name, "scopes": {"forward": fwd, "replay": replay},
            "replay_rolling": True, "forward_freeze_date": doc.get("forward_freeze_date"),
            "updated_at": doc.get("updated_at")}


def _shadow_memberships(doc: dict[str, Any]) -> dict[str, list[str]]:
    strategies = doc.get("standalone_strategies") or {}
    result: dict[str, set[str]] = {}
    for scope in ("rolling_window", "forward_since_2026_11_09"):
        for name, ledger in (strategies.get(scope) or {}).items():
            ids = result.setdefault(name, set())
            if isinstance(ledger, dict):
                open_k = "xch3_open_positions" if "xch3_open_positions" in ledger else "open_positions"
                closed_k = "xch3_closed_positions" if "xch3_closed_positions" in ledger else "closed_positions"
                for key in (open_k, closed_k):
                    for p in ledger.get(key) or []:
                        if isinstance(p, dict):
                            cid = _shadow_card_id(p)
                            if cid:
                                ids.add(cid)
    return {name: sorted(ids) for name, ids in result.items()}


def _shadow_net2t_sum_pct(ledger: dict[str, Any]) -> float | None:
    """Use the same closed track as detail; incomplete records never become zero."""
    xch3 = "xch3_closed_positions" in ledger
    positions = ledger.get("xch3_closed_positions" if xch3 else "closed_positions")
    count = ledger.get("xch3_closed_count" if xch3 else "closed_count")
    if not isinstance(positions, list) or type(count) is not int or count < 0 or count != len(positions):
        return None
    def number(value: Any) -> float | None:
        if value is None or isinstance(value, bool) or value == "":
            return None
        try:
            value = float(value)
            return value if math.isfinite(value) else None
        except (TypeError, ValueError, OverflowError):
            return None
    result = 0.0
    for position in positions:
        if not isinstance(position, dict):
            return None
        entry = number(position.get("entry_price") if position.get("entry_price") is not None else position.get("entry_p"))
        ret = number(position.get("net_2t_r"))
        if "risk" in position:
            risk = number(position["risk"])
        elif "risk_points" in position:
            risk = number(position["risk_points"])
        else:
            stop = number(position.get("sl_price") if position.get("sl_price") is not None else position.get("sl_p"))
            risk = abs(entry - stop) if entry is not None and stop is not None else None
        if entry is None or entry <= 0 or ret is None or risk is None or risk <= 0:
            return None
        result += 100 * ret * risk / entry
        if not math.isfinite(result):
            return None
    return result


def get_shadow_ledgers(project_root: Path, strategy: str | None = None) -> Dict[str, Any]:
    """Forward shadow strategies, Cap-7 portfolios, and D-65 standalone leaderboard for the 虚拟持仓 page.

    Read-only summary of live_monitor/state/shadow_strategy_ledgers.json (plus Run 123 historical metrics
    if available on disk): per strategy/portfolio the ledger's own counts and sums plus open positions.
    """
    root_key = str(Path(project_root).resolve())
    shadow_path = _live_state_dir(project_root) / "shadow_strategy_ledgers.json"
    shadow_token, doc = _read_shadow_doc_cached(shadow_path)
    if strategy is not None:
        detail_key = (root_key, strategy)
        with _CACHE_LOCK:
            hit = _SHADOW_DETAIL_CACHE.get(detail_key)
            if hit and hit[0] == shadow_token:
                return hit[1]
        detail = _shadow_detail(doc, strategy)
        with _CACHE_LOCK:
            # Drop stale detail entries for this project root when the underlying file updates.
            stale = [k for k, v in _SHADOW_DETAIL_CACHE.items() if k[0] == root_key and v[0] != shadow_token]
            for k in stale:
                _SHADOW_DETAIL_CACHE.pop(k, None)
            if len(_SHADOW_DETAIL_CACHE) >= 128 and detail_key not in _SHADOW_DETAIL_CACHE:
                _SHADOW_DETAIL_CACHE.clear()
            _SHADOW_DETAIL_CACHE[detail_key] = (shadow_token, detail)
        return detail

    hist_paths = (
        Path(project_root)
        / "e08_backtest/runs/2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity/results_run123.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore/results_run128.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-17_129_存量老策略换装新积木正交回测与全库帕累托前沿总榜_antigravity_explore/results_run129.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-17_130_P-G10m河内盘整与前两档过滤消融及帕累托前沿刷新_antigravity_explore/results_run130.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore/results_run133.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore/results_run135.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-18_140_超短双主力末端摇摆S重接与120m下钻15m30m跨级S重接及UI标签落地_antigravity_explore/results_run140.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore/results_run141.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-18_152_单周期三档同构零常数骨架防深长回调与大趋势WTA起爆双席23_24魔法数字清查_antigravity_explore/results_run152.json",
        Path(project_root)
        / "e08_backtest/runs/2026-11-19_158_explore_ZC510分周期防走老组合与Swing8止损Wait3R及等风险分账本消融回测_antigravity/results_run158.json",
    )
    hist_tokens = tuple(_stat_token(p) for p in hist_paths)
    summary_token = (shadow_token, hist_tokens)
    with _CACHE_LOCK:
        sum_hit = _SHADOW_SUMMARY_CACHE.get(root_key)
        if sum_hit and sum_hit[0] == summary_token:
            return sum_hit[1]

    keep = (
        "closed_count", "open_count", "open_unbreakeven_count", "peak_unbreakeven_positions",
        "target_closed_trades", "progress_to_100_pct", "win_rate_net2t_pct",
        "gross_sum_r", "net1t_sum_r", "net2t_sum_r", "open_float_net2t_r", "mtm_net2t_sum_r", "net2t_avg_r",
        "skipped_by_cap_count",
        "xch3_closed_count", "xch3_net2t_sum_r", "xch3_open_float_net2t_r", "xch3_mtm_net2t_sum_r", "xch3_net2t_avg_r",
        "strategy_freeze_date", "strategy_freeze_ts",
        "post_freeze_xch3_closed_count", "post_freeze_xch3_open_count",
        "post_freeze_xch3_open_float_net2t_r", "post_freeze_xch3_net2t_sum_r", "post_freeze_xch3_mtm_r",
    )
    pos_keep = ("symbol", "name", "direction", "entry_time", "entry_p", "sl_p", "pair", "micro_tf", "branch", "signal_id", "bars_held")
    scopes = {}
    for scope, strategies in (doc.get("standalone_strategies") or {}).items():
        rows = []
        for name, led in (strategies or {}).items():
            if not isinstance(led, dict):
                continue
            opens = led.get("open_positions") if isinstance(led.get("open_positions"), list) else []
            rows.append({
                "name": name,
                **{k: led.get(k) for k in keep},
                "net2t_sum_pct": _shadow_net2t_sum_pct(led),
                "open": [{k: p.get(k) for k in pos_keep} for p in opens if isinstance(p, dict)],
            })
        scopes[scope] = rows

    # Inject active incubator white-box seats into forward scope so Workbench Paper Ledger shows them immediately.
    try:
        cfg_path = Path(project_root) / "live_monitor" / "config.json"
        if cfg_path.exists():
            cfg_doc = json.loads(cfg_path.read_text(encoding="utf-8"))
            inc_strats = cfg_doc.get("telegram_incubator_strategies") or []
            fwd_rows = scopes.setdefault("forward", [])
            existing_names = {r.get("name") for r in fwd_rows if isinstance(r, dict)}
            inc_sig_path = _live_state_dir(project_root) / "incubator" / "signals_index.json"
            inc_sigs: list[dict[str, Any]] = []
            if inc_sig_path.exists():
                raw_sigs = json.loads(inc_sig_path.read_text(encoding="utf-8"))
                if isinstance(raw_sigs, list):
                    inc_sigs = raw_sigs
                elif isinstance(raw_sigs, dict) and isinstance(raw_sigs.get("signals"), list):
                    inc_sigs = raw_sigs["signals"]
            for sname in inc_strats:
                if not isinstance(sname, str) or sname in existing_names:
                    continue
                s_sigs = [x for x in inc_sigs if isinstance(x, dict) and x.get("strategy_id") == sname]
                fwd_rows.append({
                    "name": sname,
                    "closed_count": 0,
                    "open_count": 0,
                    "open_unbreakeven_count": 0,
                    "peak_unbreakeven_positions": 0,
                    "target_closed_trades": 100,
                    "progress_to_100_pct": 0.0,
                    "win_rate_net2t_pct": 0.0,
                    "gross_sum_r": 0.0,
                    "net1t_sum_r": 0.0,
                    "net2t_sum_r": 0.0,
                    "open_float_net2t_r": 0.0,
                    "mtm_net2t_sum_r": 0.0,
                    "net2t_avg_r": 0.0,
                    "skipped_by_cap_count": 0,
                    "xch3_closed_count": 0,
                    "xch3_net2t_sum_r": 0.0,
                    "xch3_open_float_net2t_r": 0.0,
                    "xch3_mtm_net2t_sum_r": 0.0,
                    "xch3_net2t_avg_r": 0.0,
                    "strategy_freeze_date": "2026-12-09",
                    "strategy_freeze_ts": None,
                    "post_freeze_xch3_closed_count": 0,
                    "post_freeze_xch3_open_count": len(s_sigs),
                    "post_freeze_xch3_open_float_net2t_r": 0.0,
                    "post_freeze_xch3_net2t_sum_r": 0.0,
                    "post_freeze_xch3_mtm_r": 0.0,
                    "net2t_sum_pct": 0.0,
                    "open": [],
                })
    except Exception:
        pass

    port_keep = (
        "role", "exit_scheme", "strategies", "unbreakeven_cap",
        "closed_count", "open_count", "open_unbreakeven_count", "peak_unbreakeven_positions",
        "skipped_by_cap_count", "win_rate_net2t_pct", "gross_sum_r", "net1t_sum_r", "net2t_sum_r", "net2t_avg_r",
        "delta_vs_X0_Cap7_net2t_r",
    )
    portfolios: dict[str, list[dict[str, Any]]] = {}
    for scope, ports in (doc.get("portfolio_ledgers") or {}).items():
        p_rows = []
        for name, led in (ports or {}).items():
            if not isinstance(led, dict):
                continue
            opens = led.get("open_positions") if isinstance(led.get("open_positions"), list) else []
            p_rows.append({
                "name": name,
                **{k: led.get(k) for k in port_keep},
                "open": [
                    {**{k: p.get(k) for k in pos_keep}, "strategy_source": p.get("strategy_id") or p.get("strategy_source") or ""}
                    for p in opens
                    if isinstance(p, dict)
                ],
            })
        portfolios[scope] = p_rows

    def _r158_k1_to_full(k1: dict[str, Any]) -> dict[str, Any]:
        wr = float(k1.get("d57_wr_pct") or 0.0)
        pf = float(k1.get("d57_pf") or 0.0)
        payoff = round(pf * (100.0 - wr) / max(wr, 1e-6), 2) if wr > 0.0 else 0.0
        return {
            "Full": {
                "n_trades": int(k1.get("n_trades") or 0),
                "span_years": float(k1.get("span_years") or 0.0),
                "net_d57": {
                    "ann_ret_pct": float(k1.get("d57_ann_pct") or 0.0),
                    "max_dd_pct": float(k1.get("d57_dd_pct") or 0.0),
                    "win_rate_pct": wr,
                    "payoff_ratio": payoff,
                },
                "net2t": {
                    "ann_ret_pct": float(k1.get("net2t_ann_pct") or 0.0),
                },
            }
        }

    with _CACHE_LOCK:
        hist_hit = _HIST_LB_CACHE.get(root_key)
    if hist_hit and hist_hit[0] == hist_tokens:
        hist_lb = hist_hit[1]
    else:
        r123_path, r128_path, r129_path, r130_path, r133_path, r135_path, r140_path, r141_path, r152_path, r158_path = hist_paths
        hist_lb = {}
        hist_lb.update((_read_json(r123_path, {}) or {}).get("part2_leaderboard") or {})
        hist_lb.update((_read_json(r128_path, {}) or {}).get("standalone_strategies_d65") or {})
        hist_lb.update((_read_json(r129_path, {}) or {}).get("standalone_strategies_d65") or {})
        hist_lb.update((_read_json(r130_path, {}) or {}).get("standalone_strategies_d65") or {})
        hist_lb.update((_read_json(r133_path, {}) or {}).get("standalone_strategies_d65") or {})
        r135_doc = _read_json(r135_path, {}) or {}
        hist_lb.update(r135_doc.get("pool_evals") or {})
        hist_lb.update(r135_doc.get("standalone_strategies_d65") or {})
        hist_lb.update((_read_json(r140_path, {}) or {}).get("part1_intraday") or {})
        hist_lb.update((_read_json(r141_path, {}) or {}).get("eval_table") or {})
        hist_lb.update((_read_json(r152_path, {}) or {}).get("main") or {})
        r158_sum = (
            (((_read_json(r158_path, {}) or {}).get("by_exit") or {}).get("Wait3R") or {})
            .get("scopes", {})
            .get("All9TF_SharedK1", {})
            .get("summary", {})
        )
        for code_dst, k1_key in (
            ("ZC510_All_NonCR_Wait3R", "M01_Base_pb"),
            ("ZC510_All_NonCR_BigA2_Wait3R", "M03_BigA2_only_pb"),
        ):
            k1_obj = (r158_sum.get(k1_key) or {}).get("k1") or {}
            if int(k1_obj.get("n_trades") or 0) > 0:
                hist_lb[code_dst] = _r158_k1_to_full(k1_obj)
        with _CACHE_LOCK:
            if len(_HIST_LB_CACHE) >= 4 and root_key not in _HIST_LB_CACHE:
                _HIST_LB_CACHE.clear()
            _HIST_LB_CACHE[root_key] = (hist_tokens, hist_lb, {})

    lb_order = (
        "Run48_Base",
        "P-G120",
        "P-H05",
        "P-DRL",
        "P-G10m",
        "S-E2_2L3L",
        "S-B1_Intra",
        "M-Fan_Onset",
        "M-Chan_Turn",
        "F-SB1_StepBE",
        "S-B1_StepBE_W25",
        "U3-Wave_Tiered",
        "P-G10m_StepBE_W25",
        "P-G120_Tiered",
        "ZP-5m10m_LC6",
        "Run48_D6_ContFail",
        "NR-P1_B3B_LC6",
        "NR-P3_Big_120m2d",
        "P-G10m_Char1v2_R2",
        "NR-P1_B3B_X1d",
        "ZP-5m10m_Skip510",
        "P-G10m_Char1v1_R2",
        "WTA-E0_ZC3T_Slope",
        "WTA-Onset_ZC3T_Slope",
        "ZC510_All_NonCR_Wait3R",
        "ZC510_All_NonCR_BigA2_Wait3R",
    )
    map_hist = {
        "Run48_Base": ("Active_Run48_X0", "现役双周期主干 (X-0)"),
        "P-G120": ("Shadow_PG120_XCH3", "120m 三档均线齿轮 (X-CH3)"),
        "P-H05": ("", "深扇区独立子策略 (1.75<d<=2.50)"),
        "P-DRL": ("", "1d/2d 触发 -> 15m~60m 下钻"),
        "P-G10m": ("Shadow_PG10m_XCH3", "10m 三档均线齿轮 (Stop>=14t, X-CH3)"),
        "S-E2_2L3L": ("S_E2_2L3L_30m1d", "S-Trend D-61 严选 2L+3L (30m~1d)"),
        "S-B1_Intra": ("S_Run121_B1_10m30m_XCH3", "S-Trend Run 121 日内 B1 (10m~30m, >=14t)"),
        "M-Fan_Onset": ("M1_FanExpand_30m1d", "多均线扇形展开首根 (30m~1d, M1, 零随机)"),
        "M-Chan_Turn": ("M2_ChanPB_30m1d", "多均线轨道回踩拐头 (30m~1d, M2, 零随机)"),
        "F-SB1_StepBE": ("F-SB1_StepBE", "周期对 5对 × B2_SB1 × W25 × X-CH3_StepBE"),
        "S-B1_StepBE_W25": ("S-B1_StepBE_W25", "日内 10/15/30m × B2_SB1+River × W25 × X-CH3_StepBE"),
        "U3-Wave_Tiered": ("U3-Wave_Tiered", "日内 10/30/60m × B3_U3+River × C2分层(0.5~1.4x) × X-CH3"),
        "P-G10m_StepBE_W25": ("P-G10m_StepBE_W25", "10m 齿轮 Tangle+G1/G2 × W25 × X-CH3_StepBE (Run 130 A2)"),
        "P-G120_Tiered": ("P-G120_Tiered", "120m 三档齿轮 × W25 × C2分层(0.5~1.4x) × X-CH3"),
        "ZP-5m10m_LC6": ("ZP-5m10m_LC6", "零常数微谷恢复 × LowCost6 (5m+10m · StepBE · D-68)"),
        "Run48_D6_ContFail": ("Run48_D6_ContFail", "实盘 5 周期对 × Run48_D3 × 零常数延续失败分仓滚动 (D6)"),
        "NR-P1_B3B_LC6": ("NR-P1v2_B3B_LC6_Youth|StepBE", "H-30 Pool 1 v2 × B3B Youth × LowCost6 (3m/5m/10m · StepBE)"),
        "NR-P3_Big_120m2d": ("P3|Big_120m_2d|StepBE", "H-30 Pool 3 (10-20-35) 中大周期 (120m~2d · StepBE)"),
        "P-G10m_Char1v2_R2": ("A2_patch_a_Plus_R2", "H-31 10m 齿轮 A2 × Char1_v2 禁入 + R2 慢线 S 重接 (Run 141)"),
        "NR-P1_B3B_X1d": ("NR_X1d_Band15_30R", "H-31 Pool 1 v2 B3B × 1.5R~3.0R 盲区 Char1 2根收紧 (Run 140)"),
        "ZP-5m10m_Skip510": ("ZP_E1_Skip510", "H-31 零常数微谷恢复 × SkipChar1(5/10) 末端禁入 (Run 140)"),
        "P-G10m_Char1v1_R2": ("A2_v1_Plus_R2", "H-31 10m 齿轮 A2 × Char1_v1 禁入 + R2 慢线 S 重接 (Run 139/141)"),
        "WTA-E0_ZC3T_Slope": ("WTA_E0_ZC_3Tier_Slope", "全15×8 零白名单主推：U_Gate2 × WT_A × E0_Base × ~ZC_3Tier_Slope × StepBE (Run 152)"),
        "WTA-Onset_ZC3T_Slope": ("WTA_Onset_ZC_3Tier_Slope", "全15×8 起爆扩招A/B对照：U_Gate2 × WT_A × Onset × ~ZC_3Tier_Slope × StepBE (Run 152)"),
        "ZC510_All_NonCR_Wait3R": ("ZC510_All_NonCR_Wait3R", "全15×9 零常数(5,10)曲率基线：ZC510_Curv_All × NonCR × G_14t_W25 × Wait3R (Run 156 Val 8.91y / Run 158 Des 1.88y)"),
        "ZC510_All_NonCR_BigA2_Wait3R": ("ZC510_All_NonCR_BigA2_Wait3R", "全15×9 零常数(5,10)曲率+大周期顺河关W2+：ZC510_Curv_All × NonCR × BigA2 × Wait3R (Run 158 M03 Des 1.88y)"),
    }
    fwd_strats = (doc.get("standalone_strategies") or {}).get("forward_since_2026_11_09") or {}
    rol_strats = (doc.get("standalone_strategies") or {}).get("rolling_window") or {}
    known_codes = list(dict.fromkeys([*lb_order, *fwd_strats.keys(), *rol_strats.keys()]))
    standalone_leaderboard: list[dict[str, Any]] = []
    for code in known_codes:
        fwd_s = fwd_strats.get(code)
        rol_s = rol_strats.get(code)
        if not isinstance(fwd_s, dict) and not isinstance(rol_s, dict):
            continue
        fwd_s = fwd_s if isinstance(fwd_s, dict) else {}
        rol_s = rol_s if isinstance(rol_s, dict) else {}
        hk, desc = map_hist.get(code, ("", code))
        h_full = (hist_lb.get(hk) or {}).get("Full") or {} if hk else {}
        d57 = h_full.get("net_d57") or {}
        n2t = h_full.get("net2t") or {}
        standalone_leaderboard.append({
            "name": code,
            "desc": desc,
            "strategy_freeze_date": fwd_s.get("strategy_freeze_date"),
            "span_years": h_full.get("span_years"),
            "hist_n": h_full.get("n_trades"),
            "ann_d57_pct": d57.get("ann_ret_pct"),
            "ann_2t_pct": n2t.get("ann_ret_pct"),
            "max_dd_pct": d57.get("max_dd_pct"),
            "win_rate_pct": d57.get("win_rate_pct"),
            "payoff_ratio": d57.get("payoff_ratio"),
            "fwd_x0_closed": fwd_s.get("closed_count"),
            "fwd_xch3_closed": fwd_s.get("xch3_closed_count"),
            "fwd_open": fwd_s.get("open_count"),
            "fwd_x0_net2t_sum_r": fwd_s.get("net2t_sum_r"),
            "fwd_xch3_net2t_sum_r": fwd_s.get("xch3_net2t_sum_r"),
            "fwd_xch3_open_float_net2t_r": fwd_s.get("xch3_open_float_net2t_r"),
            "fwd_xch3_mtm_net2t_sum_r": fwd_s.get("xch3_mtm_net2t_sum_r"),
            "post_freeze_xch3_closed_count": fwd_s.get("post_freeze_xch3_closed_count"),
            "post_freeze_xch3_open_count": fwd_s.get("post_freeze_xch3_open_count"),
            "post_freeze_xch3_net2t_sum_r": fwd_s.get("post_freeze_xch3_net2t_sum_r"),
            "post_freeze_xch3_mtm_r": fwd_s.get("post_freeze_xch3_mtm_r"),
            "roll_xch3_closed": rol_s.get("xch3_closed_count"),
            "roll_xch3_net2t_sum_r": rol_s.get("xch3_net2t_sum_r"),
            "roll_xch3_mtm_net2t_sum_r": rol_s.get("xch3_mtm_net2t_sum_r"),
        })

    summary_payload = {
        "updated_at": doc.get("updated_at"),
        "forward_freeze_date": doc.get("forward_freeze_date"),
        "decision_ref": doc.get("decision_ref"),
        "scopes": scopes,
        "portfolios": portfolios,
        "standalone_leaderboard": standalone_leaderboard,
        "review_memberships": _shadow_memberships(doc),
    }
    with _CACHE_LOCK:
        if len(_SHADOW_SUMMARY_CACHE) >= 4 and root_key not in _SHADOW_SUMMARY_CACHE:
            _SHADOW_SUMMARY_CACHE.clear()
        _SHADOW_SUMMARY_CACHE[root_key] = (summary_token, summary_payload)
    return summary_payload


def get_signal_detail(project_root: Path, signal_id: str) -> Dict[str, Any]:
    state_dir = _live_state_dir(project_root)
    signals_doc = _read_json(state_dir / "signals_index.json", {"signals": []})
    signals = signals_doc.get("signals", [])
    sig = next((s for s in signals if s.get("signal_id") == signal_id), None)
    if sig is None:
        raise KeyError(f"live signal not found: {signal_id}")

    rel_snap = sig.get("snapshot_path") or f"snapshots/{signal_id}.json"
    snap_path = (state_dir / rel_snap).resolve()
    if not snap_path.is_file() or not snap_path.is_relative_to(state_dir.resolve()):
        raise KeyError(f"live signal snapshot not found: {signal_id}")

    snapshot = _read_json(snap_path, None)
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("bars"), list):
        raise ValueError(f"live signal snapshot is invalid: {signal_id}")

    raw_draft = dict(sig.get("prefilled_sample_draft") or {})
    rows = snapshot.get("bars", [])
    main_jt = raw_draft.get("main_judgment_time")
    raw_segments = list(raw_draft.get("ma_segments") or [])
    try:
        enriched_segments = enrich_ma_segments(
            raw_segments,
            rows,
            purpose="entry",
            research_object="ma",
            main_judgment_time=main_jt,
        )
    except Exception:
        enriched_segments = raw_segments

    enriched_draft = {
        **raw_draft,
        "contract_id": snapshot.get("contract_id", sig.get("contract_id")),
        "timeframe": snapshot.get("timeframe", sig.get("timeframe")),
        "dataset_id": snapshot.get("dataset_id", sig.get("dataset_id")),
        "ma_segments": enriched_segments,
    }
    return {
        "signal": sig,
        "dataset": snapshot,
        "enriched_draft": enriched_draft,
    }


def mark_signal_reviewed(
    project_root: Path,
    signal_id: str,
    *,
    reviewed: bool = True,
    review_note: str | None = None,
) -> Dict[str, Any]:
    state_dir = _live_state_dir(project_root)
    idx_path = state_dir / "signals_index.json"
    signals_doc = _read_json(idx_path, {"signals": []})
    signals = signals_doc.get("signals", [])
    sig = next((s for s in signals if s.get("signal_id") == signal_id), None)
    if sig is None:
        raise KeyError(f"live signal not found: {signal_id}")
    sig["reviewed"] = bool(reviewed)
    if review_note is not None:
        sig["review_note"] = str(review_note)
    _atomic_write_json(idx_path, signals_doc)
    _refresh_markdown_board(project_root)
    return {"signal": sig}


def save_reviewed_sample(
    project_root: Path,
    store: Any,
    signal_id: str,
    body: Dict[str, Any],
    bind_strategy_context_fn: Callable[..., Dict[str, Any]],
    enrich_sample_fn: Callable[..., Dict[str, Any]],
) -> Dict[str, Any]:
    detail = get_signal_detail(project_root, signal_id)
    sig = detail["signal"]
    snapshot = detail["dataset"]

    cfg = _read_json(Path(project_root) / "live_monitor" / "config.json", {})
    default_sid = cfg.get("target_strategy_id_for_review", "STR-V2-0012")
    requested_sid = body.get("strategy_id") or default_sid

    payload = dict(body.get("sample") if isinstance(body.get("sample"), dict) else body)
    has_exit_marks = bool(
        payload.get("post_entry_evolution")
        or payload.get("exit_candles")
        or any(
            isinstance(s, dict) and s.get("semantic_role") == "post_entry_evolution"
            for s in (payload.get("ma_segments") or [])
        )
    )
    strategies = store.list()
    target_strategy = next((s for s in strategies if s["id"] == requested_sid), None)
    if target_strategy is None or (target_strategy.get("purpose") != "entry" and not has_exit_marks):
        # Never fall back to an exit / evolution strategy when the draft is an unannotated entry MA sample.
        target_strategy = next(
            (s for s in strategies if s.get("purpose") == "entry" and s.get("research_object") == "ma"),
            None,
        )
    if target_strategy is None:
        raise ValueError("no available entry MA strategy found in store")

    sid = target_strategy["id"]
    payload.pop("strategy_id", None)
    payload.pop("manual_capture_source", None)
    payload.pop("source_match_capture", None)
    payload["contract_id"] = snapshot["contract_id"]
    payload["timeframe"] = snapshot["timeframe"]
    payload["dataset_id"] = snapshot["dataset_id"]
    payload.setdefault("direction", sig.get("direction", "long"))
    payload.setdefault("category", "pending")
    payload.setdefault("outcome", "pending")  # a machine-proposed entry is not a known success
    payload.setdefault("ma_config", {"periods": list(target_strategy.get("focus_ma_periods") or [3, 5, 10, 20, 35, 50, 60])})

    bound = bind_strategy_context_fn(store, sid, payload)
    enriched = enrich_sample_fn(bound, snapshot)
    saved_sample = store.add_sample(sid, enriched, render_chart=False)

    # Update signal status in signals_index.json
    state_dir = _live_state_dir(project_root)
    idx_path = state_dir / "signals_index.json"
    signals_doc = _read_json(idx_path, {"signals": []})
    for row in signals_doc.get("signals", []):
        if row.get("signal_id") == signal_id:
            row["reviewed"] = True
            row["saved_sample_id"] = saved_sample["id"]
            row["saved_strategy_id"] = sid
            sig = row
            break
    _atomic_write_json(idx_path, signals_doc)
    _refresh_markdown_board(project_root)

    updated_strategy = next(x for x in store.list() if x["id"] == sid)
    return {
        "sample": saved_sample,
        "strategy": updated_strategy,
        "signal": sig,
    }


def _live_snapshot_digest(bars: list) -> str:
    # Same digest as live_monitor/signal_detector.py build_snapshot_dataset().
    return hashlib.sha256(
        json.dumps([(b["time"], b["open"], b["high"], b["low"], b["close"]) for b in bars],
                   separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]


def resolve_live_snapshot_dataset(
    project_root: Path,
    contract_id: str,
    timeframe: str,
    dataset_id: str,
) -> Dict[str, Any] | None:
    """Resolve a `live_snapshot:<signal_id>:<digest>` dataset for normal sample saving (`POST /api/strategies/<sid>/samples`).

    Fails closed (returns None) when the snapshot file is gone, changed, or
    belongs to another contract/timeframe.  Rebuilding bars from current local
    data would save a different dataset under the same frozen id.
    """
    if not isinstance(dataset_id, str) or not dataset_id.startswith("live_snapshot:"):
        return None
    parts = dataset_id.split(":")
    if len(parts) != 3 or not parts[1] or not parts[2]:
        return None
    signal_id, digest = parts[1], parts[2]
    state_dir = _live_state_dir(project_root)
    snap_path = (state_dir / "snapshots" / f"{signal_id}.json").resolve()
    if not snap_path.is_file() or not snap_path.is_relative_to(state_dir.resolve()):
        return None
    snap = _read_json(snap_path, None)
    if not isinstance(snap, dict) or not isinstance(snap.get("bars"), list):
        return None
    if (snap.get("dataset_id") != dataset_id
            or snap.get("contract_id") != contract_id
            or snap.get("timeframe") != timeframe):
        return None
    try:
        if _live_snapshot_digest(snap["bars"]) != digest:
            return None
    except (KeyError, TypeError):
        return None
    return snap
