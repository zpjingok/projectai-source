"""预备役纯认形观察轨 `v3`（软瑕疵全栈共振版：`multi_ma_s_fsm.v3` + `macro_context_fsm.v1` 标签，零离场/零盈亏）。"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from quant_lib.regimes.consolidation_breakout_fsm.v1 import STATE_CODE_TO_NAME as CONS_STATE_NAMES  # noqa: E402
from quant_lib.regimes.macro_context_fsm.v1 import (  # noqa: E402
    STATE_CODE_TO_CN as MACRO_STATE_CN,
    STATE_CODE_TO_NAME as MACRO_STATE_NAME,
    STATE_M4_RANGE_EDGE_CHASE,
    scan_macro_context_for_side,
)
from quant_lib.regimes.multi_ma_s_fsm import (  # noqa: E402
    DEFAULT_TRIADS,
    SLOW_ALIGNED,
    SLOW_COUNTER,
    STATE_MS3_S_TURN_CONFIRM,
    SUBTYPE_SHALLOW_S,
    TIER_T1_CORE,
    TIER_T2_GOOD,
    TIER_T3_WATCH,
    decode_defect_mask,
)
from quant_lib.regimes.multi_ma_s_fsm.v3 import (  # noqa: E402
    precompute_multi_s_v3_context,
    scan_multi_ma_s_v3_fsm,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm  # noqa: E402

STRATEGY_ID = "regime_multi_ma_s_v3"
LABEL = "多线S弯v3·软瑕疵全栈"
START_DATE = "2026-11-26"
TIMEFRAMES = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "PATTERN_BOX"
TRIADS = ("10_20_35", "5_10_20")

# Workbench density & diagnostic visibility switches (zero threshold tuning).
# Pre-agreed rule: T1+T2 emitted 182 boxes (>120), so default SHOW_T2=False displays T1 only (120 boxes).
SHOW_T2 = False
SHOW_T3_ZERO_DEF = False


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Scan recent completed bars and emit `v3` soft-defect full-stack `PATTERN_BOX` overlays."""
    _ = (symbol, tf, bars_by_tf)
    n = len(bars)
    if n < 180:
        return []

    off = max(0, n - 700)
    sub = bars[off:]
    o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
    h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
    l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
    c = np.array([float(b["close"]) for b in sub], dtype=np.float64)

    ctx = precompute_multi_s_v3_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
    j_min_sub = 0 if off == 0 else 260
    out: list[dict[str, Any]] = []

    for tk in TRIADS:
        f_p, _, _ = DEFAULT_TRIADS[tk]
        tk_disp = tk.replace("_", "-")
        fm = scan_multi_ma_s_v3_fsm(ctx, triad=tk)
        sf_all = scan_single_ma_s_fsm(ctx, f_p)

        for side in (1, -1):
            sub_ms = fm[side]
            sub_sf = sf_all[side]
            st_arr = sub_ms["state"]
            w_arr = sub_ms["coupled_wave_num"]
            tier_arr = sub_ms["tier"]
            nd_arr = sub_ms["n_defects"]

            allowed = tier_arr == TIER_T1_CORE
            if SHOW_T2:
                allowed = allowed | (tier_arr == TIER_T2_GOOD)
            if SHOW_T3_ZERO_DEF:
                allowed = allowed | ((tier_arr == TIER_T3_WATCH) & (nd_arr == 0))

            idxs = np.where(
                (st_arr == STATE_MS3_S_TURN_CONFIRM) & (w_arr == 1) & allowed
            )[0]
            idxs = idxs[idxs >= j_min_sub]
            if len(idxs) == 0:
                continue

            sub_mac = scan_macro_context_for_side(ctx, side)
            t0_arr = sub_sf["t0_idx"]

            for j_raw in idxs:
                j_sub = int(j_raw)
                tc = int(tier_arr[j_sub])
                nd = int(nd_arr[j_sub])
                dmask = int(sub_ms["defect_mask"][j_sub])
                defects = decode_defect_mask(dmask)
                n_ma = int(sub_ms["n_ma_pos"][j_sub])
                has_wall = int(sub_ms["wall_ahead"][j_sub]) == 1
                is_charge = int(sub_ms["charge_tag"][j_sub]) == 1
                atr_comp = float(sub_ms["atr_comp_pre"][j_sub])
                er80_pre = float(sub_ms["er_pre80"][j_sub])
                min_c_mm = float(sub_ms["min_c_vs_mm"][j_sub])

                sub_code = int(sub_ms["subtype"][j_sub])
                is_shallow = sub_code == SUBTYPE_SHALLOW_S
                sub_tag = "shl" if is_shallow else "deep"
                sub_cn = "浅S" if is_shallow else "深S"
                gms = float(sub_ms["gap_ms"][j_sub])

                mac_code = int(sub_mac["state"][j_sub])
                mac_name = MACRO_STATE_NAME[mac_code]
                mac_cn = MACRO_STATE_CN[mac_code]
                mac_tag = mac_name.split("_", 1)[0].lower()
                is_m4 = mac_code == STATE_M4_RANGE_EDGE_CHASE

                slc = int(sub_ms["slow_context"][j_sub])
                if slc == SLOW_ALIGNED:
                    sl_tag, sl_cn = "aligned", "顺慢线"
                elif slc == SLOW_COUNTER:
                    sl_tag, sl_cn = "counter", "逆慢线"
                else:
                    sl_tag, sl_cn = "neutral", "中性慢线"

                pk_gfm = float(sub_ms["pk_gfm"][j_sub])
                fm_r2 = float(sub_ms["fm_r2"][j_sub])
                k_s1 = int(sub_ms["k_s1"][j_sub])
                body = float(sub_ms["body_atr"][j_sub])

                er80 = float(sub_mac["er80"][j_sub])
                pos80 = float(sub_mac["pos80"][j_sub])
                q_a60 = float(sub_mac["q_a60"][j_sub])
                c_st = int(sub_mac["cons_state"][j_sub])
                c_len = int(sub_mac["cons_len"][j_sub])
                c_short = CONS_STATE_NAMES[c_st].split("_", 1)[0]
                mac_metrics = (
                    f"er80={er80:.2f} pos80={pos80:.2f} M60弧={q_a60:+.2f} {c_short}({c_len})"
                    if np.isfinite(er80) and np.isfinite(q_a60)
                    else f"{c_short}({c_len})"
                )

                tier_short = f"T{tc}" if tc != TIER_T3_WATCH else "T3·外围未顺"
                label_parts = [f"S弯v3 {tk_disp}", f"{tier_short}·{nd}瑕·{n_ma}/8"]
                if is_charge:
                    label_parts.append("蓄力")
                if is_m4:
                    label_parts.append("⚠箱沿")
                else:
                    label_parts.append(mac_cn)
                box_label = " ".join(label_parts[:2]) + "·" + "·".join(label_parts[2:])

                def_txt = ",".join(defects) if defects else "零瑕疵"
                comp_txt = f"{atr_comp:.2f}" if np.isfinite(atr_comp) else "nan"

                t0_sub = int(t0_arr[j_sub])
                if t0_sub < 0:
                    t0_sub = max(0, j_sub - f_p)
                start_sub = max(0, min(j_sub, max(j_sub - 40, t0_sub)))

                out.append({
                    "sig_idx": off + j_sub,
                    "start_idx": off + start_sub,
                    "side": int(side),
                    "trig": f"ms3v3_{tk}_t{tc}_{sub_tag}_{sl_tag}_{mac_tag}",
                    "box_label": box_label,
                    "note": (
                        f"{tk_disp} W1 {sub_cn} {tier_short} · 瑕疵({nd}):{def_txt} · "
                        f"全栈:{n_ma}/8 墙:{int(has_wall)} 蓄力:{comp_txt} erPre:{er80_pre:.2f} minCMm:{min_c_mm:+.2f} · "
                        f"大背景:{mac_cn}({mac_metrics}) · 慢线:{sl_cn} · "
                        f"pk_fm={pk_gfm:.2f} gms={gms:.2f} r2={fm_r2:.3f} K{k_s1} body={body:.2f}"
                    ),
                })

    out.sort(key=lambda r: (int(r["sig_idx"]), -int(r["side"]), str(r["trig"])))
    return out
