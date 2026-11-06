"""Causal signal detector and snapshot builder for /live_monitor/.

Evaluates completed bars under `STR-LIB-0002` (`6_adaptive_depth_sync` + Tier 2 watch)
and builds a frozen 300-bar dataset snapshot + `prefilled_sample_draft` (with
machine-identified `ma_segments` and `main_judgment_time` / `entry_time`)
that is 100% compatible with `/research-ui/`.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import importlib.util

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))

_e08_spec = importlib.util.spec_from_file_location("e08_engine", PROJECT_ROOT / "e08_backtest" / "engine.py")
assert _e08_spec and _e08_spec.loader
_e08_mod = importlib.util.module_from_spec(_e08_spec)
sys.modules["e08_engine"] = _e08_mod
_e08_spec.loader.exec_module(_e08_mod)
E08Params = _e08_mod.E08Params
prepare_series = _e08_mod.prepare_series

MA_PERIODS = [3, 5, 10, 20, 35, 50, 60, 120, 168]
MA_COLORS = ["#6D7C95", "#3699B5", "#000000", "#E52DB7", "#FF5400", "#C9DDC5", "#2D871B", "#D2D2F4", "#5252EA"]
MA_WIDTHS = [2, 2, 2, 2, 2, 2, 2, 2, 2]
PERIOD_LABELS = {
    "1m": "1分", "3m": "3分", "5m": "5分", "10m": "10分", "15m": "15分",
    "30m": "30分", "60m": "60分", "120m": "120分", "240m": "240分", "1d": "日线",
}


def epoch_shanghai_wall_clock(value: str) -> int:
    """Match research-ui data_adapter._epoch_shanghai_wall_clock."""
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S")
    wall = parsed.replace(tzinfo=None)
    return int(wall.replace(tzinfo=timezone.utc).timestamp())


def normalize_completed_bars(raw_bars: list[dict[str, Any]], max_bars: int = 300) -> list[dict[str, Any]]:
    """Normalize completed bars into research-ui canonical bar dict format."""
    cleaned: list[dict[str, Any]] = []
    for row in raw_bars:
        if not isinstance(row, dict):
            continue
        if row.get("is_complete") is False:
            continue
        try:
            o = float(row["open"])
            h = float(row["high"])
            l = float(row["low"])
            c = float(row["close"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(o) and math.isfinite(h) and math.isfinite(l) and math.isfinite(c)):
            continue
        if min(o, h, l, c) <= 0 or h < max(o, c, l) or l > min(o, c, h):
            continue
        src_time = str(row.get("source_time") or row.get("time") or "")
        if not src_time:
            continue
        t_val = row.get("time")
        if not isinstance(t_val, int):
            t_val = epoch_shanghai_wall_clock(src_time)
        cleaned.append({
            "time": int(t_val),
            "source_time": src_time,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": float(row.get("volume") or 0.0),
            "open_interest": float(row.get("open_interest") or 0.0),
            "is_complete": True,
            "gap_before": bool(row.get("gap_before") in (True, "True", "true", 1, "1")),
        })
    if len(cleaned) > max_bars:
        cleaned = cleaned[-max_bars:]
    return cleaned


def build_snapshot_dataset(
    bars: list[dict[str, Any]],
    *,
    symbol: str,
    contract_id: str,
    name: str,
    timeframe: str,
    signal_id: str,
) -> dict[str, Any]:
    """Build a dataset payload identical to research-ui data_adapter.bars()."""
    norm_bars = normalize_completed_bars(bars, max_bars=320)
    ma: dict[str, list[dict[str, Any]]] = {}
    for p, color, width in zip(MA_PERIODS, MA_COLORS, MA_WIDTHS):
        pts: list[dict[str, Any]] = []
        win: list[float] = []
        for b in norm_bars:
            if b.get("gap_before"):
                win = []
            win.append(float(b["close"]))
            if len(win) > p:
                win.pop(0)
            if len(win) == p:
                pts.append({"time": b["time"], "value": round(sum(win) / p, 4)})
        ma[f"MA{p}"] = pts

    digest = hashlib.sha256(
        json.dumps(
            [(b["time"], b["open"], b["high"], b["low"], b["close"]) for b in norm_bars],
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()[:16]

    return {
        "contract_id": contract_id,
        "symbol": symbol,
        "name": name,
        "source": "Tianqin",
        "timeframe": timeframe,
        "timeframe_label": PERIOD_LABELS.get(timeframe, timeframe),
        "dataset_id": f"live_snapshot:{signal_id}:{digest}",
        "bars": norm_bars,
        "ma": ma,
        "ma_meta": [
            {"key": f"MA{p}", "period": p, "color": c, "width": w}
            for p, c, w in zip(MA_PERIODS, MA_COLORS, MA_WIDTHS)
        ],
    }


def evaluate_bar_index(
    bars: list[dict[str, Any]],
    t: int,
    *,
    symbol: str,
    contract_id: str,
    name: str,
    timeframe: str,
    params: E08Params | None = None,
) -> list[dict[str, Any]]:
    """Evaluate bar index `t` for both Long (s=+1) and Short (s=-1).

    Returns a list of detected signal dicts (0, 1, or rarely 2) at index `t`.
    Includes both `tier1_action` (official `6_adaptive_depth_sync` signal)
    and `tier2_watch` (blocked by chase veto, or env ready with bull/bear bar).
    """
    if params is None:
        params = E08Params()
    prep = prepare_series(bars)
    n = prep["n"]
    if t < 0 or t >= n:
        return []

    contig_run = prep["contig_run"]
    A = prep["A"]
    warmup_need = 60 + max(params.n_slope, params.L)
    if contig_run[t] < warmup_need:
        return []
    at = A[t]
    if at is None or at <= 0:
        return []

    detected: list[dict[str, Any]] = []

    for s in (+1, -1):
        if s == 1:
            Op, Hp, Lp, Cp = prep["O"], prep["H"], prep["L"], prep["C"]
            Mp = prep["M"]
            direction = "long"
            dir_cn = "做多"
        else:
            Op = [-x for x in prep["O"]]
            Hp = [-x for x in prep["L"]]
            Lp = [-x for x in prep["H"]]
            Cp = [-x for x in prep["C"]]
            Mp = {p: ([-x if x is not None else None for x in arr]) for p, arr in prep["M"].items()}
            direction = "short"
            dir_cn = "做空"

        M3, M5, M10, M20, M35, M60 = Mp[3], Mp[5], Mp[10], Mp[20], Mp[35], Mp[60]
        if any(Mp[p][t] is None for p in (3, 5, 10, 20, 35, 60)):
            continue

        # Compute E, e_vel, U5, U6 over [t - L - 2, t]
        start_i = max(0, t - params.L - 5)
        W: dict[int, float] = {}
        E: dict[int, float] = {}
        e_vel: dict[int, float] = {}
        U5: dict[int, int] = {}
        U6: dict[int, int] = {}

        for i in range(start_i, t + 1):
            ai = A[i]
            if ai is None or ai <= 0 or any(Mp[p][i] is None for p in (3, 5, 10, 20, 35, 60)):
                continue
            wi = M5[i] - M20[i]
            W[i] = wi
            E[i] = wi / ai
            if (i - 1) in W and A[i - 1] is not None and A[i - 1] > 0:
                e_vel[i] = (wi - W[i - 1]) / A[i - 1]
            if i > 0 and all(Mp[p][i - 1] is not None for p in (3, 5, 10, 20, 35, 60)):
                U5[i] = sum(1 for p in (5, 10, 20, 35, 60) if Mp[p][i] - Mp[p][i - 1] > 0)
                U6[i] = sum(1 for p in (3, 5, 10, 20, 35, 60) if Mp[p][i] - Mp[p][i - 1] > 0)

        if any(i not in E for i in range(t - params.L, t + 1)):
            continue
        if any(i not in U5 or i not in U6 for i in range(t - params.w_s, t + 1)):
            continue
        if t not in e_vel:
            continue

        # Consecutive bull/bear count ending at t
        consec_bull = 0
        for i in range(t, -1, -1):
            if contig_run[i] == 0:
                break
            if Cp[i] > Op[i]:
                consec_bull += 1
            else:
                break

        # E1: Backbone order & slope
        v35 = (M35[t] - M35[t - params.n_slope]) / at
        v60 = (M60[t] - M60[t - params.n_slope]) / at
        E1 = (M20[t] > M35[t] > M60[t]) and (v35 >= params.slope_min) and (v60 >= params.slope_min)
        if not E1:
            continue

        # Prior peak P_t and tau_p in [t - L, t - 1]
        tau_p = t - params.L
        P_t = E[tau_p]
        for i in range(t - params.L, t):
            if E[i] >= P_t:
                P_t = E[i]
                tau_p = i

        E2 = all(M20[i] >= M35[i] for i in range(tau_p + 1, t + 1))
        E3 = P_t >= params.e_min
        if not (E2 and E3) or (t - 1 < tau_p + 1):
            continue

        # Trough tau_m in [tau_p + 1, t - 1]
        tau_m = tau_p + 1
        min_e = E[tau_m]
        for i in range(tau_p + 1, t):
            if E[i] <= min_e:
                min_e = E[i]
                tau_m = i

        phi_t = min_e / P_t
        R_t = E[t] - min_e
        E4 = (phi_t <= params.kappa) and (tau_p < tau_m <= t - 1)
        E5 = (t - tau_m <= params.w_re) and (R_t >= params.k_expand) and (e_vel[t] > 0)
        if not (E4 and E5):
            continue

        # E6 variants
        min_u5 = min(U5[i] for i in range(t - params.w_s, t))
        S_t_5 = U5[t] - min_u5
        E6_orig = (S_t_5 >= params.S_min) and ((M5[t] - M5[t - 1]) > 0) and ((M10[t] - M10[t - 1]) > 0)

        min_u6 = min(U6[i] for i in range(t - params.w_s, t))
        S_t_6 = U6[t] - min_u6
        E6_ma3 = (S_t_6 >= params.S_min) and ((M3[t] - M3[t - 1]) > 0) and ((M5[t] - M5[t - 1]) > 0)

        # E7 variants
        j_star_orig: int | str = "none"
        for p in (60, 35, 20, 10):
            touched = False
            for i in range(tau_p + 1, t):
                if A[i] is not None and (Lp[i] - Mp[p][i]) <= params.k_touch * A[i]:
                    touched = True
                    break
            if touched:
                j_star_orig = p
                break
        if j_star_orig == "none":
            E7_orig = True
        elif j_star_orig in (10, 20):
            E7_orig = all(
                A[i] is not None and Cp[i] >= Mp[j_star_orig][i] - params.k_break * A[i]
                for i in range(tau_p + 1, t)
            )
        else:
            E7_orig = False

        tau_h = tau_p
        max_h = Hp[tau_p]
        for i in range(tau_p, t):
            if Hp[i] >= max_h:
                max_h = Hp[i]
                tau_h = i
        pb_start = max(tau_p + 1, tau_h)
        E7_hold20 = (
            all(A[i] is not None and Cp[i] >= M20[i] - params.k_break * A[i] for i in range(pb_start, t))
            and (Cp[t] > M20[t])
        )

        shallow_pass = E6_ma3 and E7_orig
        deep_pass = E6_orig and E7_hold20
        if not (shallow_pass or deep_pass):
            continue

        branch = "shallow_ma3_ma5" if shallow_pass else "deep_ma5_ma10"
        branch_cn = "浅回调 MA3+MA5 共振" if shallow_pass else "深回调 MA5+MA10 共振"

        # Evaluate K triggers at bar t
        rng_t = Hp[t] - Lp[t]
        body_t = abs(Cp[t] - Op[t])
        bull_t = Cp[t] > Op[t]
        k_common = bull_t and (rng_t > 0) and ((body_t / rng_t) >= params.body_share)

        t1a = False
        t1b = False
        t2 = False
        base_start_idx = pb_start

        if k_common:
            # T1a
            chosen_b = None
            for b in range(min(params.b_max, t), params.b_min - 1, -1):
                if (max(Hp[t - b : t]) - min(Lp[t - b : t])) / at <= params.h_max:
                    chosen_b = b
                    break
            if chosen_b is not None:
                b = chosen_b
                if (t - b <= tau_m <= t - 1) and (Cp[t] > max(Hp[t - b : t])):
                    bodies = [abs(Cp[i] - Op[i]) for i in range(t - b, t)]
                    if sum(1 for bd in bodies if bd <= params.small_body * at) >= params.q_small * b:
                        if body_t >= params.base_body_mult * (sum(bodies) / b):
                            t1a = True
                            base_start_idx = t - b

            # T1b
            chosen_c = None
            for c in range(min(params.c_max, t - params.imp_n - 1), params.c_min - 1, -1):
                ok = True
                for i in range(t - c, t):
                    bd = abs(Cp[i] - Op[i])
                    rg = Hp[i] - Lp[i]
                    if not (bd <= params.pause_body * at or (rg > 0 and bd <= params.pause_share * rg)):
                        ok = False
                        break
                if ok:
                    chosen_c = c
                    break
            if chosen_c is not None:
                c = chosen_c
                imp_start = t - c - params.imp_n
                if (t - c <= tau_m <= t - 1) and imp_start >= 0:
                    I_val = Cp[t - c - 1] - min(Lp[imp_start : t - c])
                    if (
                        I_val >= params.imp_atr * at
                        and (Cp[t - c - 1] - min(Lp[t - c : t])) <= params.pause_depth * I_val
                        and Cp[t] > max(Hp[t - c : t])
                        and body_t >= params.resume_body * at
                    ):
                        t1b = True
                        base_start_idx = t - c

            # T2
            if (t - 1 - tau_h <= params.pull_max) and (tau_h < t - 1):
                adv = [i for i in range(tau_h + 1, t) if Cp[i] < Op[i]]
                if adv:
                    a_idx = adv[-1]
                    if Cp[t] > Hp[a_idx]:
                        mean_adv = sum(abs(Cp[i] - Op[i]) for i in adv) / len(adv)
                        if (body_t >= params.reclaim_mult * mean_adv) or (Op[t] <= Cp[a_idx] and Cp[t] >= Op[a_idx]):
                            t2 = True
                            base_start_idx = tau_h

        k_pass = t1a or t1b or t2
        k_tag = "T1a_平台突破" if t1a else ("T1b_停顿续涨" if t1b else ("T2_回调突破" if t2 else "K_未达标"))
        veto = consec_bull >= 3

        if k_pass and not veto:
            tier = "tier1_action"
            tier_label = "Tier 1 · 正式建仓信号"
            watch_reason = None
        elif k_pass and veto:
            tier = "tier2_watch"
            tier_label = "Tier 2 · 观察哨（连三同色防追高拦截）"
            watch_reason = "blocked_by_chase_veto"
        elif bull_t and (body_t / at >= 0.45) and not veto:
            tier = "tier2_watch"
            tier_label = "Tier 2 · 观察哨（均线共振已就绪，K线差临门一脚）"
            watch_reason = "env_ready_awaiting_key_k"
        else:
            continue

        # Build machine-identified MA segments for research-ui
        sig_time = int(bars[t]["time"])
        sig_source_time = str(bars[t]["source_time"])
        sync_start_idx = max(0, tau_m - 2)
        bg_start_idx = max(0, tau_p)

        sync_periods = [3, 5] if shallow_pass else [5, 10]
        # Also include MA10 in shallow if it is turning up, or MA20 in deep if turning up
        if shallow_pass and (M10[t] - M10[t - 1] > 0):
            sync_periods.append(10)
        elif not shallow_pass and (M3[t] - M3[t - 1] > 0):
            sync_periods.insert(0, 3)

        ma_segments: list[dict[str, Any]] = []
        for p in sync_periods:
            ma_segments.append({
                "id": f"live-sync-ma{p}-{sig_time}",
                "period": p,
                "start_time": int(bars[sync_start_idx]["time"]),
                "end_time": sig_time,
                "annotation_role": "ma_attention",
                "semantic_role": "pullback_end_evidence",
                "note": f"机器识别：{branch_cn}（MA{p} 同步拐头段）",
            })
        for p in (20, 35, 60):
            ma_segments.append({
                "id": f"live-bg-ma{p}-{sig_time}",
                "period": p,
                "start_time": int(bars[bg_start_idx]["time"]),
                "end_time": sig_time,
                "annotation_role": "ma_attention",
                "semantic_role": "trend_context",
                "note": f"机器识别：顺势骨干 MA{p}（斜率达标）",
            })

        combo_stop = (
            min(bars[max(0, t - 2)]["low"], bars[max(0, t - 1)]["low"], bars[t]["low"])
            if s == 1
            else max(bars[max(0, t - 2)]["high"], bars[max(0, t - 1)]["high"], bars[t]["high"])
        )
        hard_stop_5pct = round(bars[t]["close"] * (0.95 if s == 1 else 1.05), 2)

        sig_id = f"{symbol.replace('@', '_').replace('.', '_')}_{timeframe}_{sig_time}_{direction}"
        note_str = (
            f"[{tier_label}] {name} ({symbol}) {timeframe} {dir_cn} | "
            f"{branch_cn} + {k_tag} | 扇宽峰值 P={P_t:.2f} ATR -> 谷底 {min_e:.2f} ATR (塌缩比 {phi_t:.2f}) -> "
            f"当前 E={E[t]:.2f} ATR | K线实体={body_t/at:.2f} ATR"
        )

        detected.append({
            "signal_id": sig_id,
            "tier": tier,
            "tier_label": tier_label,
            "watch_reason": watch_reason,
            "symbol": symbol,
            "contract_id": contract_id,
            "name": name,
            "timeframe": timeframe,
            "timeframe_label": PERIOD_LABELS.get(timeframe, timeframe),
            "direction": direction,
            "direction_cn": dir_cn,
            "bar_index": t,
            "signal_time": sig_time,
            "signal_source_time": sig_source_time,
            "signal_close": float(bars[t]["close"]),
            "atr14": round(float(at), 4),
            "branch": branch,
            "branch_cn": branch_cn,
            "k_tag": k_tag,
            "consec_same_color": consec_bull,
            "metrics": {
                "P_t": round(P_t, 3),
                "min_E": round(min_e, 3),
                "E_t": round(E[t], 3),
                "collapse_ratio_phi": round(phi_t, 3),
                "recoil_R_t": round(R_t, 3),
                "S_t_6": int(S_t_6),
                "S_t_5": int(S_t_5),
                "v35_atr": round(v35, 3),
                "v60_atr": round(v60, 3),
                "body_atr": round(body_t / at, 3),
                "tau_p_time": int(bars[tau_p]["time"]),
                "tau_m_time": int(bars[tau_m]["time"]),
                "base_start_time": int(bars[base_start_idx]["time"]),
                "combo_stop_price": float(combo_stop),
                "hard_stop_5pct_price": float(hard_stop_5pct),
            },
            "prefilled_sample_draft": {
                "purpose": "entry",
                "research_object": "ma",
                "contract_id": contract_id,
                "symbol": symbol,
                "timeframe": timeframe,
                "direction": direction,
                "main_judgment_time": sig_time,
                "entry_time": sig_time,
                "ma_segments": ma_segments,
                "note": note_str,
            },
            "reviewed": False,
            "saved_sample_id": None,
        })

    return detected
