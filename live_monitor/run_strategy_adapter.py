"""Direct Strategy Adapter for /live_monitor/: Single Source of Truth from e08_backtest/runs/.

Eliminates Backtest-to-Monitor drift and manual re-implementation:
- Dynamically imports the target backtest `run.py` (e.g. Run 43, Run 44, Run 45) specified in
  `live_monitor/config.json` or CLI `--run`.
- Calls `run.py`'s native functions (`prepare_series`, `generate_clean_signals`,
  `simulate_single_exit_trajectory`) directly on completed macro & micro bars.
- Supports both historical replay (`--replay-local`) and 5-minute real-time polling
  (`--source local` / `--source tq`).
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any, Sequence

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
RUNS_ROOT = PROJECT_ROOT / "e08_backtest" / "runs"

for p in (HERE, PROJECT_ROOT / "e08_backtest", PROJECT_ROOT / "research-ui"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from signal_detector import PERIOD_LABELS

TF_SECONDS = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400,
}

EXIT_REASON_CN_MAP = {
    "mfe_decel_exit": "MFE峰值均线衰竭主动止盈 (MA3-5缩口+破MA3)",
    "ma5_cross_3r": "浮盈>=3R后顺势跌破MA5保底止盈",
    "leg2_ma20_cross": "半仓+2R落袋后格局仓破MA20止盈",
    "leg2_ma10_cross_post48": "半仓+2R落袋且满48根后破MA10止盈",
    "leg2_decel_or_ma20": "半仓+2R落袋后格局仓减速/破MA20止盈",
    "leg2_mfe_or_ma20": "双轨MFE衰竭/破MA20止盈",
    "stagnant_no2r_48": "持仓满48根未达+2R滞涨超时离场",
    "stagnant_no2r_36": "持仓满36根未达+2R滞涨超时离场",
    "sl_gap": "开盘跳空越过止损线，以开盘价穿透强平",
    "sl_intrabar_retrace": "盘中冲高提档保本/锁利后，当根回吐触发移动止损",
    "sl_normal": "触及止损/移动锁利线离场",
    "time": "持仓满48根小周期K线到期离场",
}


def resolve_run_script(run_spec: str | None = None) -> Path:
    """Resolve a run specification (e.g. '43', 'run43', folder name, or 'latest') to `run.py`."""
    spec = (run_spec or "43").strip()
    candidate_path = Path(spec)
    if candidate_path.is_file():
        return candidate_path.resolve()
    if (RUNS_ROOT / spec / "run.py").is_file():
        return (RUNS_ROOT / spec / "run.py").resolve()

    num_str = spec.lower().replace("run", "").strip("_ -")
    folders = sorted([d for d in RUNS_ROOT.iterdir() if d.is_dir() and (d / "run.py").is_file()])
    if not folders:
        raise FileNotFoundError(f"No valid run folders found under {RUNS_ROOT}")

    if spec.lower() == "latest":
        return (folders[-1] / "run.py").resolve()

    for d in reversed(folders):
        parts = d.name.split("_")
        if len(parts) >= 2 and parts[1] == num_str:
            return (d / "run.py").resolve()

    for d in reversed(folders):
        if spec in d.name:
            return (d / "run.py").resolve()

    raise FileNotFoundError(f"Cannot resolve strategy run '{run_spec}' under {RUNS_ROOT}")


_MODULE_CACHE: dict[str, Any] = {}


def load_run_module(run_spec: str | None = None) -> tuple[Any, Path]:
    """Dynamically import the target `run.py` module and cache it."""
    script_path = resolve_run_script(run_spec)
    key = str(script_path)
    if key in _MODULE_CACHE:
        return _MODULE_CACHE[key], script_path

    mod_name = f"e08_dynamic_run_{script_path.parent.name}"
    spec = importlib.util.spec_from_file_location(mod_name, script_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Failed to load spec from {script_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _MODULE_CACHE[key] = mod
    return mod, script_path


def _sma(vals: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(vals)
    if len(vals) < period or period <= 0:
        return out
    s = sum(vals[:period])
    out[period - 1] = s / period
    for idx in range(period, len(vals)):
        s += vals[idx] - vals[idx - period]
        out[idx] = s / period
    return out


def get_instrument_tick_size(run_mod: Any, symbol: str) -> float:
    """Look up the exact tick_size for `symbol` (e.g. 'KQ.i@DCE.jm' -> 'DCE.jm' -> 0.5) from `run_mod`."""
    clean_sym = symbol.replace("KQ.i@", "").replace("tianqin:", "")
    universe = getattr(run_mod, "UNIVERSE_INSTRUMENTS", [])
    for sym_code, _name, tick in universe:
        if sym_code == clean_sym or symbol.endswith(sym_code):
            return float(tick)
    return 1.0


def build_macro_to_micro_map(
    ds_macro: list[dict[str, Any]],
    ds_micro: list[dict[str, Any]],
    macro_tf: str,
    *,
    enable_live_tail: bool = True,
) -> tuple[list[dict[str, Any]], dict[int, list[int]]]:
    """Build `map_macro_to_micro` matching `run.py` 100% on historical bars, while supporting
    live intra-period micro bars that occur after the last completed macro bar has closed.
    """
    n_macro = len(ds_macro)
    n_micro = len(ds_micro)
    macro_dur = TF_SECONDS.get(macro_tf, 3600)

    # Check if there are live micro bars that occurred AFTER the last completed macro bar closed
    has_live_tail = (
        enable_live_tail
        and n_macro > 0
        and n_micro > 0
        and int(ds_micro[-1]["time"]) >= int(ds_macro[-1]["time"]) + macro_dur
    )

    if has_live_tail:
        sentinel_bar = dict(ds_macro[-1])
        sentinel_bar["time"] = int(ds_macro[-1]["time"]) + macro_dur
        exec_macro = list(ds_macro) + [sentinel_bar]
    else:
        exec_macro = ds_macro

    n_exec = len(exec_macro)
    map_macro_to_micro: dict[int, list[int]] = {i: [] for i in range(n_exec)}
    idx_M = 0
    for idx_m in range(n_micro):
        tm = ds_micro[idx_m]["time"]
        while idx_M + 1 < n_exec and exec_macro[idx_M + 1]["time"] <= tm:
            idx_M += 1
        if exec_macro[idx_M]["time"] <= tm:
            map_macro_to_micro[idx_M].append(idx_m)

    return exec_macro, map_macro_to_micro


def _compute_macro_river_fingerprint(
    prep_macro: dict[str, Any],
    T_closed: int,
    side: int,
) -> dict[str, Any]:
    """Compute causal macro river state (MA120/168/300 vs MA20/35) at last closed macro bar `T_closed`."""
    M_mac = prep_macro["M"]
    river_state = "inside_river_tangle"
    dist_to_m120 = None
    macro_m20_slope5 = 0.0
    macro_sp20_35 = 0.0
    is_surge = False
    if T_closed >= 60 and prep_macro["A"][T_closed]:
        at_T = float(prep_macro["A"][T_closed])
        m20_T, m35_T = M_mac[20][T_closed], M_mac[35][T_closed]
        if m20_T is not None and m35_T is not None and at_T > 0:
            if T_closed >= 5 and M_mac[20][T_closed - 5] is not None:
                macro_m20_slope5 = round(side * (m20_T - M_mac[20][T_closed - 5]) / at_T, 3)
            macro_sp20_35 = round(side * (m20_T - m35_T) / at_T, 3)
            is_surge = bool(macro_m20_slope5 >= 0.45 and macro_sp20_35 >= 0.35)
        m120_T = M_mac.get(120, [None] * (T_closed + 1))[T_closed]
        m168_T = M_mac.get(168, [None] * (T_closed + 1))[T_closed]
        m300_T = M_mac.get(300, [None] * (T_closed + 1))[T_closed]
        if m120_T is not None and m168_T is not None and m300_T is not None and at_T > 0:
            s120 = (
                side * (m120_T - M_mac[120][T_closed - 3]) / at_T
                if (T_closed >= 3 and M_mac[120][T_closed - 3] is not None)
                else 0.0
            )
            pro_order = (m120_T > m168_T > m300_T) if side > 0 else (m120_T < m168_T < m300_T)
            con_order = (m120_T < m168_T < m300_T) if side > 0 else (m120_T > m168_T > m300_T)
            above_river = (m20_T > m120_T and m35_T > m168_T) if side > 0 else (m20_T < m120_T and m35_T < m168_T)
            below_river = (m20_T < m120_T or m35_T < m168_T) if side > 0 else (m20_T > m120_T or m35_T > m168_T)
            if pro_order and above_river and s120 >= -0.02:
                river_state = "all_aligned_with_river"
            elif con_order and below_river and s120 <= 0.02:
                river_state = "counter_river_headwind"
            dist_to_m120 = round(side * (prep_macro["C"][T_closed] - m120_T) / at_T, 3)
    return {
        "river_state": river_state,
        "dist_to_m120": dist_to_m120,
        "macro_m20_slope5": macro_m20_slope5,
        "macro_sp20_35": macro_sp20_35,
        "is_surge": is_surge,
    }


def _pair_char1_at(
    C_m: Sequence[float] | None,
    M_m: dict[int, Any],
    A_m: Sequence[float | None],
    idx_m: int,
    side: int,
    pf: int,
    ps: int,
    peak_thr: float,
) -> tuple[float, float, float, float, int, bool, float, float]:
    """Causal H-31 Char1_v2 window-exit buffer exhaustion, queue depletion & trigger pinch at bar `idx_m`."""
    if not C_m or pf not in M_m or ps not in M_m or idx_m < ps + 2 or idx_m >= len(C_m):
        return 0.0, 0.0, 0.0, 1.0, 0, False, 99.0, 1.0
    lo = max(ps, idx_m - 60)
    g_arr: list[float] = []
    bf_arr: list[float] = []
    cur_age = 0
    cur_g_pk = 0.0
    mf_s, ms_s = M_m[pf], M_m[ps]
    for k in range(lo, idx_m + 1):
        ak_v = A_m[k]
        mf_v, ms_v = mf_s[k], ms_s[k]
        if ak_v is None or float(ak_v) <= 0.0 or mf_v is None or ms_v is None or k < pf:
            cur_age = 0
            cur_g_pk = 0.0
            g_arr.append(0.0)
            bf_arr.append(0.0)
            continue
        ak = float(ak_v)
        gk = side * (float(mf_v) - float(ms_v)) / ak
        bfk = side * (float(C_m[k]) - float(C_m[k - pf])) / ak
        if gk > -0.15:
            cur_age += 1
            if gk > cur_g_pk:
                cur_g_pk = gk
        else:
            cur_age = 0
            cur_g_pk = max(0.0, gk)
        g_arr.append(gk)
        bf_arr.append(bfk)

    bf_now = bf_arr[-1]
    g_now = g_arr[-1]
    w_len = max(25, int(1.8 * ps))
    start_w = max(0, len(g_arr) - w_len - 1)
    g_win = g_arr[start_w:]
    bf_win = bf_arr[start_w:]
    loc_pk_pos = max(range(len(g_win)), key=lambda t: g_win[t])
    eff_g_pk = max(cur_g_pk, g_win[loc_pk_pos])
    ret_ratio = (g_now / eff_g_pk) if eff_g_pk > 1e-6 else 1.0
    post_bf = bf_win[loc_pk_pos:]
    neg_b = sum(1 for x in post_bf if x <= 0.15)
    flips = sum(1 for t in range(1, len(post_bf)) if post_bf[t] * post_bf[t - 1] <= 0.0)
    min_bf_4 = min(bf_arr[max(0, len(bf_arr) - 4) :])
    bars_since_pk = len(post_bf) - 1
    c1_v1 = bool(
        (cur_age >= pf or bars_since_pk >= 4)
        and (eff_g_pk >= peak_thr)
        and (ret_ratio <= 0.65)
        and (min_bf_4 <= 0.05)
        and (neg_b >= 2 or flips >= 1)
    )

    # [Run 141 PatchA] Causal pending window-exit queue exhaustion + trigger-bar velocity pinch
    ak_now = float(A_m[idx_m]) if (A_m[idx_m] and float(A_m[idx_m]) > 0.0) else 1.0
    q_pre = 99.0
    if idx_m >= pf + 2 and pf >= 3:
        q_pre = min(side * (float(C_m[idx_m - 1]) - float(C_m[idx_m - pf + m])) / ak_now for m in (0, 1, 2))
    vf_now = (
        side * (float(mf_s[idx_m]) - float(mf_s[idx_m - 1])) / ak_now
        if (mf_s[idx_m] is not None and mf_s[idx_m - 1] is not None)
        else 0.0
    )
    vs_now = (
        side * (float(ms_s[idx_m]) - float(ms_s[idx_m - 1])) / ak_now
        if (ms_s[idx_m] is not None and ms_s[idx_m - 1] is not None)
        else 0.0
    )
    vf_vs = (vf_now / vs_now) if vs_now > 1e-9 else 1.0
    queue_pinch = bool(
        (cur_age >= pf)
        and (eff_g_pk >= peak_thr)
        and (ret_ratio <= 0.55)
        and (q_pre <= 0.15)
        and (vs_now > 0.0)
        and (vf_now <= 0.45 * vs_now)
    )
    is_char1 = bool(c1_v1 or queue_pinch)
    return round(bf_now, 3), round(min_bf_4, 3), round(g_now, 3), round(ret_ratio, 3), cur_age, is_char1, round(q_pre, 3), round(vf_vs, 3)


def _compute_micro_pouch_fingerprint(
    prep_micro: dict[str, Any],
    idx_m: int,
    side: int,
) -> dict[str, Any]:
    """
    [Run 55 E_B1c + H-31 Char1_v2] Compute causal micro MA5/10/20 pouch & terminal window-buffer wobble state at `idx_m`:
    - is_climax_non_pouch: MA5/10 post-climax inversion without MA20 secondary pouch
    - is_terminal_char1_wobble: H-31 Char1_v2 SMA window-exit buffer/queue exhaustion & trigger-bar pinch
    - is_slow_s_spine_intact: Slow carrier MA20/35 intact & aligned while fast buffer B_f restored (>= 0.30 ATR)
    """
    M_m, A_m, C_m = prep_micro["M"], prep_micro["A"], prep_micro.get("C")
    default_out = {
        "is_climax_non_pouch": False,
        "g5_10": 0.0,
        "recent_peak_g5_10": 0.0,
        "is_micro_ma20_35_counter": False,
        "micro_d20_35": 0.0,
        "micro_s20_5": 0.0,
        "micro_s35_5": 0.0,
        "bf_m5_atr": 0.0,
        "bf_m10_atr": 0.0,
        "min_bf10_4_atr": 0.0,
        "g10_20_ret_ratio": 1.0,
        "q_pre_5_atr": 99.0,
        "vf_over_vs_5_10": 1.0,
        "char1_5_10": False,
        "char1_10_20": False,
        "is_terminal_char1_wobble": False,
        "is_slow_s_spine_intact": False,
    }
    if idx_m < 16 or idx_m >= prep_micro["n"] or not A_m[idx_m] or float(A_m[idx_m]) <= 0:
        return default_out
    at = float(A_m[idx_m])
    m5, m10, m20, m35 = M_m[5][idx_m], M_m[10][idx_m], M_m[20][idx_m], M_m[35][idx_m]
    if any(x is None for x in (m5, m10, m20, m35, M_m[10][idx_m - 1], M_m[20][idx_m - 1], M_m[20][idx_m - 4], M_m[20][idx_m - 5], M_m[35][idx_m - 5])):
        return default_out

    g5_10 = side * (m5 - m10) / at
    g5_20 = side * (m5 - m20) / at
    s10 = side * (m10 - M_m[10][idx_m - 1]) / at
    s20_now = side * (m20 - M_m[20][idx_m - 1]) / at
    s20_prev3 = side * (M_m[20][idx_m - 3] - M_m[20][idx_m - 4]) / at
    micro_d20_35 = side * (m20 - m35) / at
    micro_s20_5 = side * (m20 - M_m[20][idx_m - 5]) / at
    micro_s35_5 = side * (m35 - M_m[35][idx_m - 5]) / at
    is_micro_ma20_35_counter = bool((micro_d20_35 < -0.20) and (micro_s20_5 < -0.20) and (micro_s35_5 < -0.05))

    recent_peak_g5_10 = 0.0
    for k in range(max(1, idx_m - 15), idx_m + 1):
        ak = A_m[k]
        if ak and float(ak) > 0 and M_m[5][k] is not None and M_m[10][k] is not None:
            gk = side * (M_m[5][k] - M_m[10][k]) / float(ak)
            if gk > recent_peak_g5_10:
                recent_peak_g5_10 = gk

    m20_secondary_pouch_ok = (
        (g5_20 >= 0.15)
        and (recent_peak_g5_10 < 1.40)
        and (s20_now > 0.0)
        and (s20_prev3 > 0.0)
        and (s20_now < 0.85 * s20_prev3)
        and (s10 >= -0.05)
    )
    is_climax_non_pouch = bool((recent_peak_g5_10 >= 1.20) and (g5_10 < -0.10) and (not m20_secondary_pouch_ok))

    bf_m5, _, _, _, _, char1_5_10, q_pre_5, vf_vs_5_10 = _pair_char1_at(C_m, M_m, A_m, idx_m, side, 5, 10, 0.85)
    bf_m10, min_bf10_4, g10_20_now, g10_20_rr, _, char1_10_20, _, _ = _pair_char1_at(C_m, M_m, A_m, idx_m, side, 10, 20, 1.20)
    is_terminal_char1_wobble = bool(char1_5_10 or char1_10_20)
    is_slow_s_spine_intact = bool(
        (not is_terminal_char1_wobble)
        and (
            (micro_d20_35 >= 0.15 and s20_now > 0.0 and bf_m10 >= 0.30)
            or (g10_20_now >= 0.20 and s20_now > 0.0 and bf_m5 >= 0.30)
        )
    )

    return {
        "is_climax_non_pouch": is_climax_non_pouch,
        "g5_10": round(g5_10, 3),
        "recent_peak_g5_10": round(recent_peak_g5_10, 3),
        "is_micro_ma20_35_counter": is_micro_ma20_35_counter,
        "micro_d20_35": round(micro_d20_35, 3),
        "micro_s20_5": round(micro_s20_5, 3),
        "micro_s35_5": round(micro_s35_5, 3),
        "bf_m5_atr": bf_m5,
        "bf_m10_atr": bf_m10,
        "min_bf10_4_atr": min_bf10_4,
        "g10_20_ret_ratio": g10_20_rr,
        "q_pre_5_atr": q_pre_5,
        "vf_over_vs_5_10": vf_vs_5_10,
        "char1_5_10": char1_5_10,
        "char1_10_20": char1_10_20,
        "is_terminal_char1_wobble": is_terminal_char1_wobble,
        "is_slow_s_spine_intact": is_slow_s_spine_intact,
    }


def evaluate_pair_with_run_module(
    macro_bars: list[dict[str, Any]],
    micro_bars: list[dict[str, Any]],
    *,
    symbol: str,
    contract_id: str,
    name: str,
    macro_tf: str,
    micro_tf: str,
    pair_role: str,
    pair_tag: str,
    run_spec: str = "43",
    entry_mode: str = "S4B_pure_sync",
    sideways_filter: str = "F2_anti_chop",
    exit_mode: str = "X1_mfe_decel",
    position_mode: str = "Safe_Pyramiding",
    hold_bars_max: int = 48,
    min_signal_idx: int = 0,
    enable_live_tail: bool = True,
    exclude_counter_river: bool = False,
    small_min_stop_ticks: float = 0.0,
) -> dict[str, Any]:
    """Run the exact `run.py` entry + exit + portfolio filter pipeline on `(macro_bars, micro_bars)`."""
    ds_macro = [b for b in macro_bars if b.get("is_complete", True)]
    ds_micro = [b for b in micro_bars if b.get("is_complete", True)]
    if len(ds_macro) < 65 or len(ds_micro) < 65:
        return {"signals": [], "open_positions": [], "closed_positions": [], "raw_accepted": []}

    run_mod, script_path = load_run_module(run_spec)
    tick_size = get_instrument_tick_size(run_mod, symbol)

    exec_macro, map_macro_to_micro = build_macro_to_micro_map(
        ds_macro, ds_micro, macro_tf, enable_live_tail=enable_live_tail
    )
    prep_macro = run_mod.prepare_series(exec_macro)
    for p in (120, 168, 300):
        if p not in prep_macro["M"]:
            prep_macro["M"][p] = _sma(prep_macro["C"], p)
    prep_micro = run_mod.prepare_series(ds_micro)
    T_of_micro: dict[int, int] = {}
    for T_idx, idxs in map_macro_to_micro.items():
        for m_idx in idxs:
            T_of_micro[m_idx] = T_idx - 1

    # 1. Exact entry signal generation from `run.py`
    raw_sigs = run_mod.generate_clean_signals(
        prep_macro,
        prep_micro,
        exec_macro,
        ds_micro,
        map_macro_to_micro,
        entry_mode,
        sideways_filter,
        tick_size,
    )

    # Filter to requested evaluation window if specified
    if min_signal_idx > 0:
        raw_sigs = [tr for tr in raw_sigs if tr["entry_idx"] >= min_signal_idx]

    # Attach causal river fingerprint and optionally drop counter_river_headwind or thin small-TF stops BEFORE portfolio sizing
    filtered_sigs: list[dict[str, Any]] = []
    for tr in raw_sigs:
        stop_ticks = float(tr["risk"]) / float(tick_size) if float(tick_size) > 0 else 999.0
        if small_min_stop_ticks > 0 and micro_tf in ("30m", "15m", "10m", "5m") and stop_ticks < small_min_stop_ticks - 1e-9:
            continue
        fp = _compute_macro_river_fingerprint(
            prep_macro,
            T_of_micro.get(int(tr["entry_idx"]), -1),
            int(tr["side"]),
        )
        if exclude_counter_river and fp["river_state"] == "counter_river_headwind":
            continue
        tr_copy = dict(tr)
        tr_copy["_fp"] = fp
        filtered_sigs.append(tr_copy)
    raw_sigs = filtered_sigs

    # 2. Exact exit trajectory simulation from `run.py`
    sim_trades = [
        run_mod.simulate_single_exit_trajectory(tr, prep_micro, hold_bars_max, exit_mode)
        for tr in raw_sigs
    ]

    # 3. Exact portfolio position filtering (Single_Pos / Safe_Pyramiding / Blind_Overlap) from `run.py`
    accepted_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    active_trades: list[dict[str, Any]] = []
    for tr, st in zip(raw_sigs, sim_trades):
        e_idx = st["entry_idx"]
        active_trades = [old for old in active_trades if old["exit_idx"] >= e_idx]
        if position_mode == "Single_Pos":
            if len(active_trades) > 0:
                continue
        elif position_mode == "Safe_Pyramiding":
            can_pyramid = all(
                (old["breakeven_idx"] is not None and old["breakeven_idx"] < e_idx)
                for old in active_trades
            )
            if not can_pyramid:
                continue
        accepted_pairs.append((tr, st))
        active_trades.append(st)

    # 4. Convert accepted trades into Research-UI signals, open_positions, and closed_positions
    n_micro = len(ds_micro)
    A_micro = prep_micro["A"]
    A_macro = prep_macro["A"]

    ui_signals: list[dict[str, Any]] = []
    open_positions: list[dict[str, Any]] = []
    closed_positions: list[dict[str, Any]] = []

    for tr, st in accepted_pairs:
        e_idx = int(st["entry_idx"])
        x_idx = int(st["exit_idx"])
        side = int(st["side"])
        direction = "long" if side == 1 else "short"
        dir_cn = "做多" if side == 1 else "做空"
        entry_p = float(tr["entry_p"])
        risk = float(st["risk"])
        init_sl = round((entry_p + risk) if side == -1 else (entry_p - risk), 2)
        at_m = float(A_micro[e_idx] or 1.0)
        at_M = float(A_macro[-1] or at_m)

        sig_bar = ds_micro[e_idx]
        sig_time = int(sig_bar["time"])
        sig_source_time = str(sig_bar.get("source_time", ""))
        sig_id = f"FP_{symbol.replace('@', '_').replace('.', '_')}_{macro_tf}_{micro_tf}_{sig_time}_{direction}"

        # Determine if trade is still OPEN at the latest bar `n_micro - 1`
        bars_held = x_idx - e_idx
        best_fav_r = float(st.get("best_fav_r") or 0.0)
        is_unlim_runner = exit_mode in (
            "X2_unlim_9999",
            "X2_stag48_unlim_runner",
            "X2_stag36_unlim_runner",
            "X2_post48_ma10",
        ) and bool(st.get("leg1_closed", best_fav_r >= 2.0))
        effective_hold_max = 9999 if is_unlim_runner else hold_bars_max
        is_still_open = (
            x_idx == n_micro - 1
            and st["exit_reason"] == "time"
            and bars_held < effective_hold_max
        )

        # Compute current active stop price according to exit_mode rules (Run 43 X0/X1 vs Run 46/48 X2/X4)
        best_fav_pts = best_fav_r * risk
        active_sl = init_sl
        if exit_mode in (
            "X2_dual_scale_ma20",
            "X2_unlim_9999",
            "X2_stag48_unlim_runner",
            "X2_stag36_unlim_runner",
            "X2_post48_ma10",
            "X4_limit2r_decel",
        ):
            if best_fav_r >= 4.0:
                trail_sl = (entry_p - 0.55 * best_fav_pts) if side == -1 else (entry_p + 0.55 * best_fav_pts)
                active_sl = round(min(active_sl, trail_sl) if side == -1 else max(active_sl, trail_sl), 2)
            elif best_fav_r >= 2.0:
                be_sl = (entry_p - 0.30 * risk) if side == -1 else (entry_p + 0.30 * risk)
                active_sl = round(min(active_sl, be_sl) if side == -1 else max(active_sl, be_sl), 2)
        else:
            if best_fav_r >= 3.0:
                trail_sl = (entry_p - 0.50 * best_fav_pts) if side == -1 else (entry_p + 0.50 * best_fav_pts)
                active_sl = round(min(active_sl, trail_sl) if side == -1 else max(active_sl, trail_sl), 2)
            elif best_fav_r >= 2.0:
                be_sl = (entry_p - 0.20 * risk) if side == -1 else (entry_p + 0.20 * risk)
                active_sl = round(min(active_sl, be_sl) if side == -1 else max(active_sl, be_sl), 2)

        breakeven_idx_val = st.get("breakeven_idx")
        breakeven_armed = breakeven_idx_val is not None
        leg1_closed = bool(st.get("leg1_closed", best_fav_r >= 2.0))
        sub_branch = str(tr.get("branch") or entry_mode)
        tf_sec = TF_SECONDS.get(micro_tf, 0)
        entry_close_ts = sig_time + tf_sec
        exit_close_ts = int(ds_micro[x_idx]["time"]) + tf_sec
        breakeven_time = (
            int(ds_micro[int(breakeven_idx_val)]["time"])
            if breakeven_idx_val is not None and 0 <= int(breakeven_idx_val) < n_micro
            else None
        )
        breakeven_close_ts = (breakeven_time + tf_sec) if breakeven_time is not None else None
        cost_1t_r = round((2.0 * float(tick_size)) / risk, 4) if risk > 0 else 0.0
        ret_r_val = round(float(st["ret_r"]), 3)
        net_ret_r_val = round(float(st["ret_r"]) - cost_1t_r, 3)

        # Compute structural fingerprint (river_state, is_surge, sweet_m20, dist_to_m120, is_climax_non_pouch) using closed bar data <= trigger
        fp = tr.get("_fp") or _compute_macro_river_fingerprint(prep_macro, T_of_micro.get(e_idx, -1), side)
        pouch_fp = _compute_micro_pouch_fingerprint(prep_micro, e_idx, side)
        river_state = fp["river_state"]
        dist_to_m120 = fp["dist_to_m120"]
        macro_m20_slope5 = fp["macro_m20_slope5"]
        macro_sp20_35 = fp["macro_sp20_35"]
        is_surge = fp["is_surge"]
        is_climax_non_pouch = pouch_fp["is_climax_non_pouch"]
        g5_10 = pouch_fp["g5_10"]
        recent_peak_g5_10 = pouch_fp["recent_peak_g5_10"]
        is_micro_ma20_35_counter = pouch_fp["is_micro_ma20_35_counter"]
        micro_d20_35 = pouch_fp["micro_d20_35"]
        micro_s20_5 = pouch_fp["micro_s20_5"]
        micro_s35_5 = pouch_fp["micro_s35_5"]
        m20_m = prep_micro["M"][20][e_idx]
        sweet_m20 = round(side * (entry_p - m20_m) / at_m, 3) if (m20_m is not None and at_m > 0) else 0.0

        start_seg_idx = max(0, e_idx - 8)
        bg_seg_idx = max(0, e_idx - 25)
        ma_segments = [
            {
                "id": f"fp-sync-ma3-{sig_time}",
                "period": 3,
                "start_time": int(ds_micro[start_seg_idx]["time"]),
                "end_time": sig_time,
                "annotation_role": "ma_attention",
                "semantic_role": "pullback_end_evidence",
                "note": f"微观执行({micro_tf})：MA3 谷底拐头",
            },
            {
                "id": f"fp-sync-ma5-{sig_time}",
                "period": 5,
                "start_time": int(ds_micro[start_seg_idx]["time"]),
                "end_time": sig_time,
                "annotation_role": "ma_attention",
                "semantic_role": "pullback_end_evidence",
                "note": f"微观执行({micro_tf})：MA5 共振突破",
            },
        ]
        for p in (20, 35, 60):
            ma_segments.append({
                "id": f"fp-bg-ma{p}-{sig_time}",
                "period": p,
                "start_time": int(ds_micro[bg_seg_idx]["time"]),
                "end_time": sig_time,
                "annotation_role": "ma_attention",
                "semantic_role": "trend_context",
                "note": f"顺势骨干 MA{p}（{macro_tf} 顺势 · {sideways_filter}）",
            })

        run_label = script_path.parent.name
        k_tag = f"⚡ {entry_mode}·{sub_branch} ({exit_mode})"
        tier_label = f"⚡ {entry_mode} [{sub_branch}] · {pair_role}"
        note_str = (
            f"[{run_label}] {name} ({symbol}) {macro_tf}->{micro_tf} {dir_cn} | "
            f"入场:{entry_mode}({sub_branch}) + 过滤:{sideways_filter} + 离场:{exit_mode} + 仓位:{position_mode} | "
            f"入场 @ {entry_p} | 初始止损 @ {init_sl} (1R={risk:.2f}点, tick={tick_size})"
        )

        pnl_pts = float(st["pnl"])
        ret_pct = pnl_pts / entry_p if entry_p > 0 else 0.0
        mfe_pct = best_fav_pts / entry_p if entry_p > 0 else 0.0
        exit_bar = ds_micro[x_idx]
        exit_price = round(entry_p + (pnl_pts if side == 1 else -pnl_pts), 2)

        raw_reason = str(st["exit_reason"])
        if raw_reason == "sl_normal" and ((side == 1 and active_sl >= entry_p) or (side == -1 and active_sl <= entry_p)):
            reason_code = "trailing_profit_stop"
            reason_cn = f"触及移动保本/锁利线 {active_sl} 离场 ({st['ret_r']:+.2f}R)"
        else:
            reason_code = raw_reason
            base_cn = EXIT_REASON_CN_MAP.get(raw_reason, raw_reason)
            reason_cn = f"{base_cn} ({st['ret_r']:+.2f}R)"

        sig_dict: dict[str, Any] = {
            "signal_id": sig_id,
            "signal_type": "fractal_penetration",
            "tier": "tier1_action",
            "tier_label": tier_label,
            "is_probe_wick": False,
            "ma_dynamic_stars": "★★★★★",
            "macro_status": sideways_filter,
            "pair_role": pair_role,
            "pair_tag": pair_tag,
            "macro_tf": macro_tf,
            "micro_tf": micro_tf,
            "pair_name": f"{macro_tf} -> {micro_tf}",
            "depth_mode": f"fractal_{macro_tf}_{micro_tf}",
            "watch_reason": None,
            "symbol": symbol,
            "contract_id": contract_id,
            "name": name,
            "timeframe": micro_tf,
            "timeframe_label": PERIOD_LABELS.get(micro_tf, micro_tf),
            "direction": direction,
            "direction_cn": dir_cn,
            "bar_index": e_idx,
            "signal_time": sig_time,
            "signal_source_time": sig_source_time,
            "signal_close": entry_p,
            "entry_price": entry_p,
            "sl_price": init_sl,
            "risk_points": round(risk, 2),
            "risk_atr": round(risk / at_m, 2),
            "atr14": round(at_m, 4),
            "macro_atr14": round(at_M, 4),
            "branch": "fractal_penetration",
            "sub_branch": sub_branch,
            "branch_cn": f"{macro_tf}->{micro_tf} ({entry_mode}·{sub_branch})",
            "k_tag": k_tag,
            "reason": f"直通调用 {run_label}: {entry_mode}[{sub_branch}] + {sideways_filter} + {exit_mode}",
            "consec_same_color": 1,
            "highlight_mas": {
                "sync_turning": [3, 5],
                "trend_backbone": [20, 35, 60],
            },
            "metrics": {
                "combo_stop_price": init_sl,
                "sl_price": init_sl,
                "active_stop_price": active_sl,
                "risk_points": round(risk, 2),
                "tick_size": tick_size,
                "stop_ticks": round(risk / float(tick_size), 2) if float(tick_size) > 0 else 0.0,
                "macro_tf": macro_tf,
                "micro_tf": micro_tf,
                "pair_role": pair_role,
                "strategy_run": run_label,
                "entry_mode": entry_mode,
                "sub_branch": sub_branch,
                "sideways_filter": sideways_filter,
                "exit_mode": exit_mode,
                "position_mode": position_mode,
                "ret_r": ret_r_val,
                "net_ret_r": net_ret_r_val,
                "cost_1t_r": cost_1t_r,
                "best_fav_r": round(best_fav_r, 3),
                "leg1_closed": leg1_closed,
                "breakeven_armed": breakeven_armed,
                "breakeven_time": breakeven_time,
                "entry_close_ts": entry_close_ts,
                "exit_close_ts": exit_close_ts,
                "breakeven_close_ts": breakeven_close_ts,
                "river_state": river_state,
                "is_surge": is_surge,
                "is_climax_non_pouch": is_climax_non_pouch,
                "g5_10": g5_10,
                "recent_peak_g5_10": recent_peak_g5_10,
                "is_micro_ma20_35_counter": is_micro_ma20_35_counter,
                "micro_d20_35": micro_d20_35,
                "micro_s20_5": micro_s20_5,
                "micro_s35_5": micro_s35_5,
                "bf_m5_atr": pouch_fp["bf_m5_atr"],
                "bf_m10_atr": pouch_fp["bf_m10_atr"],
                "min_bf10_4_atr": pouch_fp["min_bf10_4_atr"],
                "g10_20_ret_ratio": pouch_fp["g10_20_ret_ratio"],
                "is_terminal_char1_wobble": pouch_fp["is_terminal_char1_wobble"],
                "is_slow_s_spine_intact": pouch_fp["is_slow_s_spine_intact"],
                "macro_m20_slope5": macro_m20_slope5,
                "macro_sp20_35": macro_sp20_35,
                "dist_to_m120": dist_to_m120,
                "sweet_m20": sweet_m20,
            },
            "prefilled_sample_draft": {
                "purpose": "entry",
                "research_object": "ma",
                "contract_id": contract_id,
                "symbol": symbol,
                "timeframe": micro_tf,
                "direction": direction,
                "main_judgment_time": sig_time,
                "entry_time": sig_time,
                "entry_stop_loss": {
                    "start_time": int(ds_micro[start_seg_idx]["time"]),
                    "end_time": sig_time,
                    "price": init_sl,
                    "price_source": "manual",
                    "note": f"结构止损 @ {init_sl} (1R={risk:.2f} 点)",
                },
                "ma_segments": ma_segments,
                "note": note_str,
            },
            "reviewed": False,
            "saved_sample_id": None,
        }

        pos_record: dict[str, Any] = {
            "position_id": f"pos_{sig_id}",
            "signal_id": sig_id,
            "symbol": symbol,
            "contract_id": contract_id,
            "name": name,
            "timeframe": micro_tf,
            "macro_tf": macro_tf,
            "pair_role": pair_role,
            "pair_tag": pair_tag,
            "direction": direction,
            "direction_cn": dir_cn,
            "branch_cn": f"{macro_tf}->{micro_tf}",
            "k_tag": k_tag,
            "signal_type": "fractal_penetration",
            "signal_time": sig_time,
            "signal_source_time": sig_source_time,
            "entry_price": entry_p,
            "sl_price": init_sl,
            "active_stop_price": active_sl,
            "combo_stop_price": init_sl,
            "risk_points": round(risk, 2),
            "atr_at_entry": round(at_m, 4),
            "current_price": float(exit_bar["close"]),
            "last_bar_time": int(exit_bar["time"]),
            "last_bar_source_time": str(exit_bar.get("source_time", "")),
            "hold_bars": bars_held,
            "bars_held": bars_held,
            "mfe_pct": round(mfe_pct, 6),
            "mae_pct": 0.0,
            "breakeven_armed": breakeven_armed,
            "leg1_closed": leg1_closed,
            "breakeven_time": breakeven_time,
            "entry_close_ts": entry_close_ts,
            "exit_close_ts": exit_close_ts,
            "breakeven_close_ts": breakeven_close_ts,
            "sub_branch": sub_branch,
            "strategy_run": run_label,
            "entry_mode": entry_mode,
            "sideways_filter": sideways_filter,
            "exit_mode": exit_mode,
            "position_mode": position_mode,
            "tick_size": round(float(tick_size), 6),
            "stop_ticks": round(risk / float(tick_size), 2) if float(tick_size) > 0 else 0.0,
            "cost_1t_r": cost_1t_r,
            "ret_r": ret_r_val,
            "net_ret_r": net_ret_r_val,
            "best_fav_r": round(best_fav_r, 3),
            "river_state": river_state,
            "is_surge": is_surge,
            "is_climax_non_pouch": is_climax_non_pouch,
            "g5_10": g5_10,
            "recent_peak_g5_10": recent_peak_g5_10,
            "is_micro_ma20_35_counter": is_micro_ma20_35_counter,
            "micro_d20_35": micro_d20_35,
            "micro_s20_5": micro_s20_5,
            "micro_s35_5": micro_s35_5,
            "bf_m5_atr": pouch_fp["bf_m5_atr"],
            "bf_m10_atr": pouch_fp["bf_m10_atr"],
            "min_bf10_4_atr": pouch_fp["min_bf10_4_atr"],
            "g10_20_ret_ratio": pouch_fp["g10_20_ret_ratio"],
            "is_terminal_char1_wobble": pouch_fp["is_terminal_char1_wobble"],
            "is_slow_s_spine_intact": pouch_fp["is_slow_s_spine_intact"],
            "macro_m20_slope5": macro_m20_slope5,
            "macro_sp20_35": macro_sp20_35,
            "dist_to_m120": dist_to_m120,
            "sweet_m20": sweet_m20,
        }

        if is_still_open:
            ur_pct = round(ret_pct * 100, 2)
            sig_dict["position_status"] = "OPEN"
            sig_dict["position_status_cn"] = f"持仓中 ({ur_pct:+.2f}% | {st['ret_r']:+.2f}R | 持 {bars_held} 根)"
            pos_record.update({
                "status": "OPEN",
                "unrealized_return_pct": round(ret_pct, 6),
                "unrealized_pnl_pct": ur_pct,
                "unrealized_return_atr": round(pnl_pts / at_m, 3),
                "exit_time": None,
                "exit_source_time": None,
                "exit_price": None,
                "exit_reason": None,
                "exit_reason_cn": None,
            })
            open_positions.append(pos_record)
        else:
            pnl_pct = round(ret_pct * 100, 2)
            sig_dict["position_status"] = "CLOSED"
            sig_dict["position_status_cn"] = f"已平仓 ({pnl_pct:+.2f}% | {reason_cn})"
            sig_dict["exit_marker"] = {
                "exit_time": int(exit_bar["time"]),
                "exit_source_time": str(exit_bar.get("source_time", "")),
                "exit_price": exit_price,
                "exit_reason": reason_code,
                "exit_reason_cn": reason_cn,
                "realized_return_pct": round(ret_pct, 6),
                "pnl_pct": pnl_pct,
                "realized_return_atr": round(pnl_pts / at_m, 3),
                "hold_bars": bars_held,
                "bars_held": bars_held,
                "ret_r": round(float(st["ret_r"]), 3),
            }
            pos_record.update({
                "status": "CLOSED",
                "exit_time": int(exit_bar["time"]),
                "exit_source_time": str(exit_bar.get("source_time", "")),
                "exit_price": exit_price,
                "exit_reason": reason_code,
                "exit_reason_cn": reason_cn,
                "realized_return_pct": round(ret_pct, 6),
                "pnl_pct": pnl_pct,
                "realized_return_atr": round(pnl_pts / at_m, 3),
                "unrealized_return_pct": round(ret_pct, 6),
            })
            closed_positions.append(pos_record)

        ui_signals.append(sig_dict)

    return {
        "signals": ui_signals,
        "open_positions": open_positions,
        "closed_positions": closed_positions,
        "raw_accepted": accepted_pairs,
        "run_script": str(script_path),
    }
