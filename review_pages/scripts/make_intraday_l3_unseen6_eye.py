#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate blind eye-review HTML (`review_pages/2026-11-16_antigravity_intraday_l3_unseen6_eye.html`)
for Intraday (`3m ~ 30m`) R1+R2+R3 (`L3_Plus_R3_NextSlowFan`) core skeleton on the 6 strictly unseen
symbols (`TrueUnseen6 = CZCE.OI, DCE.jm, SHFE.ao, SHFE.ru, SHFE.sn, SHFE.sp`), `Val_Look_Count = 0`.

Strictly complies with D-59 #4 & Run 119 review recommendations:
1. Calls Run 118 unified pipeline read-only (`build_unified_masks` + `gate_unified` + `check_r1_to_r5_at_bar`),
   enforcing `close_ts >= 2025-01-01` (`Val_Pre2025` locked) and `is_small and stop_dist / tick >= 12.0`.
2. Draws 24 balanced cards across TrueUnseen6 (2 `L3_Pass` + 2 `L0_Pass_L3_Reject` per symbol):
   - 12 `L3_Pass`: satisfies `L0_Base_U2` + `>=12t` + `R1` + `R2` + `R3`.
   - 12 `L0_Pass_L3_Reject` (4 each): missing only `R1`, missing only `R2`, or missing only `R3`.
3. Strict causal truncation at decision bar `0 (e)` (`[e-55 .. e]`, zero future bars, zero PnL).
4. Blind presentation by default: hides symbol, timeframe, timestamp, and `Pass/Reject` label behind a
   top reveal toggle so annotation reflects visual pattern judgment only.
"""
from __future__ import annotations

import hashlib
import html
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
R116_DIR = ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"
R118_DIR = ROOT / "e08_backtest/runs/2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore"

OUT_HTML = ROOT / "review_pages/2026-11-16_antigravity_intraday_l3_unseen6_eye.html"
OUT_KEY = R118_DIR / "intraday_l3_unseen6_eye_key.json"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(R116_DIR))
sys.path.insert(0, str(R118_DIR))
sys.path.insert(0, str(ROOT / "review_pages/scripts"))

import run116_adaptive_dualtrack_fast as r116  # noqa: E402
import run115_d61_backtest_engine_v2 as r115  # noqa: E402
import run118_unified_same_denom as r118  # noqa: E402
import run118_part2_r1_r4_ablation as r118_p2  # noqa: E402
import s_kbar_recognizers_v2_final_frozen as kbar_frozen  # noqa: E402
from make_kbar_strend_round1 import CHIP_GROUPS, MA_COLORS, fmt_ts, render_truncated_kbar_svg  # noqa: E402
from s_curve_detector_v2_1_h25 import NEXT_SLOW_MA, prepare_chart_arrays  # noqa: E402

TRUE_UNSEEN_6: Tuple[str, ...] = (
    "CZCE.OI",
    "DCE.jm",
    "SHFE.ao",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)
INTRADAY_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m")
RNG_SEED = 2026111603


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def load_intraday_series(
    root: str, tf: str, cost_info: Dict[str, float]
) -> Dict[str, Any] | None:
    """Load bar series identically to `run118.load_tf` and also retain `ser_cut` for SVG rendering."""
    cid = f"tianqin:KQ.i@{root}"
    ser = r115.r87.load_series(cid, tf, r118.ALL_MAS)
    if ser is None:
        return None
    bars_raw = ser["prep"]["_bars"]
    close_off = r118.TF_CLOSE_OFFSET[tf]
    bars_cut = [
        b
        for b, t in zip(bars_raw, ser["times"])
        if (int(t) + close_off) <= r116.CUTOFF_TS
    ]
    if len(bars_cut) < 80:
        return None
    ser_cut = r115.r87.build_series(bars_cut, r118.ALL_MAS)
    n = ser_cut["n"]
    times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)
    is_small = tf in r116.SMALL_TFS
    if is_small:
        first = 45
    else:
        idx = np.where(times_c >= r116.SPLIT_2025_TS)[0]
        if len(idx) == 0:
            return None
        first = int(idx[0])

    ch = prepare_chart_arrays(bars_cut)
    for pm in (3, 60):
        if pm not in ch["ma"]:
            ch["ma"][pm] = np.array(
                [x if x is not None else np.nan for x in ser_cut["prep"]["M"][pm]],
                dtype=float,
            )
    kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    er15 = r116.compute_er15(ch["c"])
    return {
        "ser_cut": ser_cut,
        "ch": ch,
        "kser": kser,
        "er15": er15,
        "n": n,
        "first": first,
        "is_small": is_small,
        "times_c": times_c,
        "cost": cost_info,
    }


def _pick_balanced_for_symbol(
    pool: List[Dict[str, Any]],
    k: int,
    rng: random.Random,
    used_events: Set[Tuple[str, str, int]],
    global_tf_counts: Counter,
    global_pair_counts: Counter,
    global_side_counts: Counter,
) -> List[Dict[str, Any]]:
    """Pick `k` well-spaced, TF/pair/side-diverse candidates from `pool`."""
    cands = list(pool)
    rng.shuffle(cands)
    picked: List[Dict[str, Any]] = []

    def _is_close(it: Dict[str, Any]) -> bool:
        sym, tf, j = it["symbol"], it["tf"], int(it["decision_idx"])
        return any((sym, tf, j + d) in used_events for d in range(-15, 16))

    local_tfs: Counter = Counter()
    for _ in range(k):
        avail = [c for c in cands if not _is_close(c)]
        if not avail:
            break
        # Prefer unseen TF within symbol, then globally underrepresented TF/pair/side
        avail.sort(
            key=lambda x: (
                local_tfs[x["tf"]],
                global_tf_counts[x["tf"]],
                global_pair_counts[x["pair"]],
                global_side_counts[int(x["side"])],
            )
        )
        # Tie-break randomly among lowest-penalty top tier
        best_key = (
            local_tfs[avail[0]["tf"]],
            global_tf_counts[avail[0]["tf"]],
            global_pair_counts[avail[0]["pair"]],
            global_side_counts[int(avail[0]["side"])],
        )
        top_tier = [
            x
            for x in avail
            if (
                local_tfs[x["tf"]],
                global_tf_counts[x["tf"]],
                global_pair_counts[x["pair"]],
                global_side_counts[int(x["side"])],
            )
            == best_key
        ]
        chosen = rng.choice(top_tier)
        cands.remove(chosen)
        picked.append(chosen)
        used_events.add((chosen["symbol"], chosen["tf"], int(chosen["decision_idx"])))
        local_tfs[chosen["tf"]] += 1
        global_tf_counts[chosen["tf"]] += 1
        global_pair_counts[chosen["pair"]] += 1
        global_side_counts[int(chosen["side"])] += 1

    return picked


def main() -> None:
    cost_table = r115.load_cost_table()
    rng = random.Random(RNG_SEED)

    pools_by_group_sym: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        "L3_Pass": defaultdict(list),
        "Reject_R1_NoGoodKOnLightBulge": defaultdict(list),
        "Reject_R2_CloseBelowFastMA": defaultdict(list),
        "Reject_R3_NoNextSlowFan": defaultdict(list),
    }
    raw_counts: Counter = Counter()
    series_store: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for root in TRUE_UNSEEN_6:
        cost_info = cost_table[root]
        tick = float(cost_info["tick"])
        for tf in INTRADAY_TFS:
            d = load_intraday_series(root, tf, cost_info)
            if d is None:
                continue
            series_store[(root, tf)] = d["ser_cut"]
            ch, kser, er15 = d["ch"], d["kser"], d["er15"]
            n, first, is_small, times_c = d["n"], d["first"], d["is_small"], d["times_c"]
            atr = ch["atr_eff"]

            for side in (1, -1):
                scans, masks = r118.build_unified_masks(ch, er15, side, max(38, first))
                for j in range(max(55, first), n - 2):
                    if int(times_c[j]) < int(r116.SPLIT_2025_TS):
                        continue
                    m6_now = r118.check_m6_d62(kser, j, side)
                    base_g = r118.gate_unified(
                        "U2_AllSwing_S1", j, side, ch, scans, masks, m6_now, tick
                    )
                    if base_g is None:
                        continue
                    fp, w, sl_box, _risk = base_g
                    stop_dist = max(abs(float(ch["c"][j]) - sl_box), tick)
                    if is_small and stop_dist / tick < 12.0:
                        continue

                    atr_j = max(float(atr[j]), 1e-9)
                    flags = r118_p2.check_r1_to_r5_at_bar(ch, scans, fp, side, j, m6_now)
                    r1, r2, r3 = flags["R1"], flags["R2"], flags["R3"]

                    if r1 and r2 and r3:
                        grp = "L3_Pass"
                    elif (not r1) and r2 and r3:
                        grp = "Reject_R1_NoGoodKOnLightBulge"
                    elif r1 and (not r2) and r3:
                        grp = "Reject_R2_CloseBelowFastMA"
                    elif r1 and r2 and (not r3):
                        grp = "Reject_R3_NoNextSlowFan"
                    else:
                        grp = "Reject_Multi"

                    raw_counts[f"{tf}|{grp}"] += 1
                    raw_counts[f"ALL|{grp}"] += 1
                    if grp == "Reject_Multi":
                        continue

                    st_i = int(scans[fp]["tc_idx"][j])
                    pk_i = int(scans[fp]["pk_idx"][j])
                    g_pk = float(scans[fp]["r"][pk_i]) if pk_i >= 0 else 0.0
                    next_p = NEXT_SLOW_MA.get(fp[1], 60)
                    m_next = ch["ma"].get(next_p, ch["ma"][60])
                    next_gap = (
                        side * float(ch["ma"][fp[1]][j] - m_next[j]) / atr_j
                        if np.isfinite(m_next[j])
                        else 0.0
                    )
                    v_next_3 = (
                        side * float(m_next[j] - m_next[max(0, j - 3)]) / (3.0 * atr_j)
                        if (j >= 3 and np.isfinite(m_next[max(0, j - 3)]))
                        else 0.0
                    )
                    close_vs_fast = side * float(ch["c"][j] - ch["ma"][fp[0]][j]) / atr_j

                    pools_by_group_sym[grp][root].append(
                        {
                            "symbol": root,
                            "tf": tf,
                            "side": int(side),
                            "pair": f"{fp[0]}/{fp[1]}",
                            "pf": int(fp[0]),
                            "ps": int(fp[1]),
                            "decision_idx": int(j),
                            "entry_idx": int(j),
                            "tc": int(st_i if st_i >= 0 else max(0, j - 12)),
                            "t_peak": int(pk_i if pk_i >= 0 else max(0, j - 4)),
                            "decision_close_time": fmt_ts(int(times_c[j])),
                            "close_ts": int(times_c[j]),
                            "group": grp,
                            "is_l3_pass": bool(grp == "L3_Pass"),
                            "m6_now": bool(m6_now),
                            "weight": float(w),
                            "stop_atr": round(stop_dist / atr_j, 2),
                            "stop_ticks": round(stop_dist / tick, 1),
                            "g_pk": round(g_pk, 2),
                            "close_vs_fast_atr": round(close_vs_fast, 2),
                            "next_p": int(next_p),
                            "next_gap_atr": round(next_gap, 2),
                            "v_next_3_atr": round(v_next_3, 3),
                            "r4_pass": bool(flags["R4"]),
                            "r5_pass": bool(flags["R5"]),
                        }
                    )

    print("Raw pool counts on TrueUnseen6 Intraday (3m~30m):", flush=True)
    for k in sorted(raw_counts.keys()):
        if k.startswith("ALL|"):
            print(f"  {k}: {raw_counts[k]}", flush=True)

    used_events: Set[Tuple[str, str, int]] = set()
    g_tf_pos: Counter = Counter()
    g_pair_pos: Counter = Counter()
    g_side_pos: Counter = Counter()

    pos_cards: List[Dict[str, Any]] = []
    for root in TRUE_UNSEEN_6:
        picked = _pick_balanced_for_symbol(
            pools_by_group_sym["L3_Pass"][root],
            2,
            rng,
            used_events,
            g_tf_pos,
            g_pair_pos,
            g_side_pos,
        )
        if len(picked) != 2:
            raise RuntimeError(f"Expected 2 L3_Pass cards for {root}, got {len(picked)}")
        pos_cards.extend(picked)

    # Balanced assignment of 3 reject sub-groups (4 each = 12 total, exactly 2 per symbol)
    syms_perm = list(TRUE_UNSEEN_6)
    rng.shuffle(syms_perm)
    reject_assign: Dict[str, Tuple[str, ...]] = {
        "Reject_R1_NoGoodKOnLightBulge": tuple(syms_perm[0:4]),
        "Reject_R2_CloseBelowFastMA": tuple(syms_perm[4:6] + syms_perm[0:2]),
        "Reject_R3_NoNextSlowFan": tuple(syms_perm[2:6]),
    }

    g_tf_rej: Counter = Counter()
    g_pair_rej: Counter = Counter()
    g_side_rej: Counter = Counter()
    neg_cards: List[Dict[str, Any]] = []

    for r_grp, sym_list in reject_assign.items():
        for root in sym_list:
            cand_pool = pools_by_group_sym[r_grp][root]
            picked = _pick_balanced_for_symbol(
                cand_pool,
                1,
                rng,
                used_events,
                g_tf_rej,
                g_pair_rej,
                g_side_rej,
            )
            if not picked:
                raise RuntimeError(f"No {r_grp} card found for {root}")
            neg_cards.extend(picked)

    all_cards = pos_cards + neg_cards
    rng.shuffle(all_cards)

    GROUP_CN = {
        "L3_Pass": "✅ 规则放行 (L3: R1+R2+R3)",
        "Reject_R1_NoGoodKOnLightBulge": "❌ 拒入·缺 R1 (轻鼓包无好K)",
        "Reject_R2_CloseBelowFastMA": "❌ 拒入·缺 R2 (收盘未站回快线)",
        "Reject_R3_NoNextSlowFan": "❌ 拒入·缺 R3 (下一级慢线未成扇形)",
    }

    for idx, c in enumerate(all_cards, start=1):
        c["card_id"] = idx
        c["blind_tag"] = f"U{idx:02d}"
        c["full_tag"] = f"U{idx:02d} · {c['symbol']} {c['tf']} · {c['group']}"

    hashes = {
        "run118_unified_same_denom.py": _sha12(R118_DIR / "run118_unified_same_denom.py"),
        "run118_part2_r1_r4_ablation.py": _sha12(R118_DIR / "run118_part2_r1_r4_ablation.py"),
        "make_kbar_strend_round1.py": _sha12(ROOT / "review_pages/scripts/make_kbar_strend_round1.py"),
    }

    key_payload = {
        "review": "intraday_l3_unseen6_eye",
        "rng_seed": RNG_SEED,
        "val_look_count": 0,
        "cutoff_ts": int(r116.CUTOFF_TS),
        "design_start_ts": int(r116.SPLIT_2025_TS),
        "true_unseen_6": list(TRUE_UNSEEN_6),
        "intraday_tfs": list(INTRADAY_TFS),
        "code_hashes": hashes,
        "raw_pool_counts": dict(sorted(raw_counts.items())),
        "summary_distribution": {
            "total_cards": len(all_cards),
            "by_group": dict(Counter(c["group"] for c in all_cards)),
            "by_symbol": dict(Counter(c["symbol"] for c in all_cards)),
            "by_tf": dict(Counter(c["tf"] for c in all_cards)),
            "by_pair": dict(Counter(c["pair"] for c in all_cards)),
            "by_side": dict(Counter(c["side"] for c in all_cards)),
        },
        "cards": all_cards,
    }
    OUT_KEY.write_text(json.dumps(key_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build card HTML markup (blind by default; `.blind-meta` revealed only on toggle)
    cards_markup_list: List[str] = []
    for c in all_cards:
        cid = int(c["card_id"])
        ser = series_store[(c["symbol"], c["tf"])]
        svg_str = render_truncated_kbar_svg(ser, c, str(cid))
        dir_lbl = "做多 LONG" if int(c["side"]) == 1 else "做空 SHORT"
        dir_cls = "long" if int(c["side"]) == 1 else "short"
        grp_cls = "pass" if c["is_l3_pass"] else "rej"
        grp_lbl = GROUP_CN[c["group"]]

        diag_html = (
            f"<span class='grp-pill {grp_cls}'>{html.escape(grp_lbl)}</span> · "
            f"<code>R1(g_pk={c['g_pk']:.2f}, M6={'1' if c['m6_now'] else '0'})</code> · "
            f"<code>R2(C-MA{c['pf']}={c['close_vs_fast_atr']:+.2f}ATR)</code> · "
            f"<code>R3(MA{c['ps']}-MA{c['next_p']}={c['next_gap_atr']:.2f}ATR, v{c['next_p']}={c['v_next_3_atr']:+.3f})</code> · "
            f"<code>SL={c['stop_ticks']:.1f}t</code>"
        )

        chip_groups_html: List[str] = []
        for g_title, g_col, chips in CHIP_GROUPS:
            btns = "".join(
                f'<button type="button" class="chip" data-chip="{html.escape(ch)}" onclick="toggleChip({cid}, this)">{html.escape(ch.split(":", 1)[1])}</button>'
                for ch in chips
            )
            chip_groups_html.append(
                f'<div class="chip-group"><span class="chip-group-label" style="color:{g_col}">{html.escape(g_title)}：</span>{btns}</div>'
            )

        cards_markup_list.append(
            f"""
        <div class="card" id="card-{cid}" data-id="{cid}" data-tag="{html.escape(c['blind_tag'])}" data-pair="{html.escape(c['pair'])}" data-side="{int(c['side'])}">
          <div class="card-hdr">
            <div>
              <span class="card-num">#{cid:02d} ({html.escape(c['blind_tag'])})</span>
              <span class="dir-badge {dir_cls}">{dir_lbl}</span>
              <span class="pair-badge">载体 MA{html.escape(c['pair'])}</span>
              <span class="stop-badge">止损跨度 {c['stop_atr']:.2f} ATR</span>
              <span class="blind-meta sym-tag">{html.escape(c['symbol'])} · {html.escape(c['tf'])}</span>
              <span class="blind-meta grp-badge {grp_cls}">{html.escape(grp_lbl)}</span>
            </div>
            <div class="blind-meta ts-txt">决策K收盘：{html.escape(c['decision_close_time'])}</div>
          </div>
          <div class="feat-bar">
            <span>盲审模式：仅看价格、均线走势与决策 K <code>0 (入场K)</code> 结构；</span>
            <span class="blind-meta">{diag_html}</span>
          </div>
          {svg_str}
          <div class="ctrl-row">
            <div class="choice-btns">
              <button type="button" class="cbtn yes" onclick="setChoice({cid}, 'yes', this)">✅ 符合 S-trend 可入场</button>
              <button type="button" class="cbtn adjust" onclick="setChoice({cid}, 'adjust', this)">⚠️ 勉强·需微调</button>
              <button type="button" class="cbtn no" onclick="setChoice({cid}, 'no', this)">❌ 不符合·假信号</button>
            </div>
            <div class="chips-wrap">
              {"".join(chip_groups_html)}
            </div>
            <input type="text" class="note-inp" id="note-{cid}" placeholder="补充备注（例如：没扇形托底 / 没好K太弱 / 回踩太深 / 想进但位置差1根...）" oninput="saveState()"/>
          </div>
        </div>
        """
        )

    legend_items = " · ".join(
        f'<span style="color:{MA_COLORS[m]};font-weight:700">MA{m}</span>'
        for m in (3, 5, 10, 20, 35, 50, 60, 120)
    )

    full_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>TrueUnseen6 日内 (3m~30m) L3 核心骨架 (R1+R2+R3) · 盲审看图页 (D-59)</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 18px 22px 60px; background: #090b10; color: #e2e8f0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  body:not(.show-meta) .blind-meta {{ display: none !important; }}
  .top-bar {{ position: sticky; top: 0; z-index: 99; background: rgba(15,17,23,0.96); backdrop-filter: blur(8px); border: 1px solid #1e293b; border-radius: 10px; padding: 12px 18px; margin-bottom: 18px; display: flex; justify-content: space-between; align-items: center; gap: 14px; flex-wrap: wrap; }}
  .top-title {{ font-size: 16px; font-weight: 700; color: #f8fafc; }}
  .top-sub {{ font-size: 12px; color: #94a3b8; margin-top: 3px; line-height: 1.5; }}
  .top-actions {{ display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }}
  .btn-copy {{ background: #2563eb; color: #fff; border: none; border-radius: 6px; padding: 8px 14px; font-size: 13px; font-weight: 700; cursor: pointer; }}
  .btn-copy:hover {{ background: #1d4ed8; }}
  .btn-reveal {{ background: #312e81; color: #e0e7ff; border: 1px solid #4f46e5; border-radius: 6px; padding: 7px 12px; font-size: 12px; font-weight: 600; cursor: pointer; }}
  body.show-meta .btn-reveal {{ background: #065f46; border-color: #10b981; color: #ecfdf5; }}
  .btn-clear {{ background: #1e293b; color: #cbd5e1; border: 1px solid #334155; border-radius: 6px; padding: 7px 11px; font-size: 12px; cursor: pointer; }}
  .grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }}
  @media (max-width: 1360px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  .card {{ background: #121621; border: 1px solid #1e2536; border-radius: 10px; padding: 12px 14px; display: flex; flex-direction: column; gap: 8px; }}
  .card.st-yes {{ border-color: #10b981; box-shadow: 0 0 0 1px rgba(16,185,129,0.28); }}
  .card.st-adjust {{ border-color: #f59e0b; box-shadow: 0 0 0 1px rgba(245,158,11,0.28); }}
  .card.st-no {{ border-color: #ef4444; box-shadow: 0 0 0 1px rgba(239,68,68,0.28); }}
  .card-hdr {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 6px; }}
  .card-num {{ font-weight: 800; color: #fbbf24; font-size: 14px; margin-right: 6px; }}
  .sym-tag {{ font-weight: 700; color: #f8fafc; font-size: 12.5px; margin-right: 5px; background: #1e293b; padding: 2px 7px; border-radius: 4px; }}
  .dir-badge {{ font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 4px; margin-right: 5px; }}
  .dir-badge.long {{ background: rgba(239,68,68,0.18); color: #fca5a5; border: 1px solid rgba(239,68,68,0.4); }}
  .dir-badge.short {{ background: rgba(34,197,94,0.18); color: #86efac; border: 1px solid rgba(34,197,94,0.4); }}
  .pair-badge {{ font-size: 11px; background: #1e293b; color: #38bdf8; padding: 2px 7px; border-radius: 4px; margin-right: 5px; }}
  .stop-badge {{ font-size: 11px; background: #1e1b4b; color: #c4b5fd; padding: 2px 7px; border-radius: 4px; margin-right: 5px; }}
  .grp-badge, .grp-pill {{ font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 4px; }}
  .grp-badge.pass, .grp-pill.pass {{ background: rgba(16,185,129,0.2); color: #6ee7b7; border: 1px solid rgba(16,185,129,0.45); }}
  .grp-badge.rej, .grp-pill.rej {{ background: rgba(239,68,68,0.2); color: #fca5a5; border: 1px solid rgba(239,68,68,0.45); }}
  .ts-txt {{ font-size: 11.5px; color: #94a3b8; }}
  .feat-bar {{ font-size: 12px; color: #cbd5e1; background: #0d1017; padding: 5px 9px; border-radius: 6px; border: 1px solid #1e2433; line-height: 1.5; }}
  .feat-bar code {{ color: #38bdf8; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  .xhair-bar {{ font-size: 11.5px; color: #94a3b8; background: #0b0e14; padding: 4px 8px; border-radius: 5px; border: 1px solid #1a202c; }}
  .ctrl-row {{ display: flex; flex-direction: column; gap: 7px; margin-top: 2px; }}
  .choice-btns {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .cbtn {{ border: 1px solid #334155; background: #1e293b; color: #cbd5e1; padding: 5px 12px; border-radius: 6px; font-size: 12px; font-weight: 600; cursor: pointer; }}
  .cbtn.yes.active {{ background: #065f46; border-color: #10b981; color: #ecfdf5; }}
  .cbtn.adjust.active {{ background: #78350f; border-color: #f59e0b; color: #fffbeb; }}
  .cbtn.no.active {{ background: #7f1d1d; border-color: #ef4444; color: #fef2f2; }}
  .chips-wrap {{ display: flex; flex-direction: column; gap: 4px; background: #0d1018; padding: 6px 8px; border-radius: 6px; border: 1px solid #1b2232; }}
  .chip-group {{ display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }}
  .chip-group-label {{ font-size: 11px; font-weight: 700; margin-right: 2px; }}
  .chip {{ border: 1px solid #2d3748; background: #161b26; color: #94a3b8; padding: 2px 8px; border-radius: 12px; font-size: 11px; cursor: pointer; }}
  .chip.active {{ background: #1e3a8a; border-color: #60a5fa; color: #eff6ff; font-weight: 600; }}
  .note-inp {{ width: 100%; background: #0b0e14; border: 1px solid #283142; color: #f1f5f9; border-radius: 6px; padding: 6px 10px; font-size: 12px; }}
</style>
</head>
<body>
  <div class="top-bar">
    <div>
      <div class="top-title">TrueUnseen6 日内 (3m~30m) L3 核心骨架 (R1+R2+R3) · 盲审对眼光页（共 {len(all_cards)} 张）</div>
      <div class="top-sub">
        严格盲审截断至决策 K <code>0 (入场K)</code>（无未来K、无盈亏、12张放行 + 12张仅缺 R1/R2/R3 混洗） · 仅来自真零接触 6 品种 <code>OI / jm / ao / ru / sn / sp</code>（<code>2025+ & stop≥12t</code>）<br/>
        均线颜色：{legend_items}（加粗线 = 当前入场载体对；蓝底 = 一阶段拉开，橙底 = 二阶段回踩）
      </div>
    </div>
    <div class="top-actions">
      <span id="stat-counter" style="font-size:12.5px;color:#38bdf8;font-weight:700">已标 0 / {len(all_cards)}</span>
      <button type="button" class="btn-reveal" id="btn-reveal" onclick="toggleReveal()">👁️ 切换显示品种/时间/规则组别（建议标完再开）</button>
      <button type="button" class="btn-copy" onclick="copyAnnotations()">📋 复制标注 JSON</button>
      <button type="button" class="btn-clear" onclick="clearAnnotations()">清空重标</button>
    </div>
  </div>

  <div class="grid">
    {"".join(cards_markup_list)}
  </div>

<script>
const STORAGE_KEY = "agy_intraday_l3_unseen6_eye_v1";
const CODE_HASH = "{hashes['run118_part2_r1_r4_ablation.py']}";
let state = {{}};

function toggleReveal() {{
  document.body.classList.toggle("show-meta");
}}

function loadState() {{
  try {{
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) state = JSON.parse(raw) || {{}};
  }} catch (e) {{ state = {{}}; }}
  Object.keys(state).forEach(id => {{
    const card = document.getElementById("card-" + id);
    if (!card) return;
    const st = state[id];
    if (st.choice) {{
      card.classList.remove("st-yes", "st-adjust", "st-no");
      card.classList.add("st-" + st.choice);
      card.querySelectorAll(".cbtn").forEach(b => {{
        if (b.classList.contains(st.choice)) b.classList.add("active");
      }});
    }}
    if (Array.isArray(st.chips)) {{
      card.querySelectorAll(".chip").forEach(ch => {{
        if (st.chips.includes(ch.getAttribute("data-chip"))) ch.classList.add("active");
      }});
    }}
    const inp = document.getElementById("note-" + id);
    if (inp && st.note) inp.value = st.note;
  }});
  updateCounter();
}}

function saveState() {{
  document.querySelectorAll(".card").forEach(card => {{
    const id = card.getAttribute("data-id");
    const inp = document.getElementById("note-" + id);
    if (!state[id]) state[id] = {{ choice: null, chips: [], note: "" }};
    state[id].note = inp ? inp.value.trim() : "";
  }});
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  updateCounter();
}}

function setChoice(id, choice, btn) {{
  const card = document.getElementById("card-" + id);
  if (!state[id]) state[id] = {{ choice: null, chips: [], note: "" }};
  if (state[id].choice === choice) {{
    state[id].choice = null;
    card.classList.remove("st-yes", "st-adjust", "st-no");
    btn.classList.remove("active");
  }} else {{
    state[id].choice = choice;
    card.classList.remove("st-yes", "st-adjust", "st-no");
    card.classList.add("st-" + choice);
    card.querySelectorAll(".cbtn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
  }}
  saveState();
}}

function toggleChip(id, btn) {{
  if (!state[id]) state[id] = {{ choice: null, chips: [], note: "" }};
  const val = btn.getAttribute("data-chip");
  const idx = state[id].chips.indexOf(val);
  if (idx >= 0) {{
    state[id].chips.splice(idx, 1);
    btn.classList.remove("active");
  }} else {{
    state[id].chips.push(val);
    btn.classList.add("active");
  }}
  saveState();
}}

function updateCounter() {{
  let cnt = 0;
  document.querySelectorAll(".card").forEach(card => {{
    const id = card.getAttribute("data-id");
    const st = state[id];
    if (st && (st.choice || (st.chips && st.chips.length > 0) || (st.note && st.note.length > 0))) cnt++;
  }});
  document.getElementById("stat-counter").textContent = `已标 ${{cnt}} / {len(all_cards)}`;
}}

function copyAnnotations() {{
  saveState();
  const items = [];
  document.querySelectorAll(".card").forEach(card => {{
    const id = parseInt(card.getAttribute("data-id"), 10);
    const st = state[id] || {{}};
    if (st.choice || (st.chips && st.chips.length) || st.note) {{
      items.push({{
        card_id: id,
        blind_tag: card.getAttribute("data-tag"),
        pair: card.getAttribute("data-pair"),
        side: parseInt(card.getAttribute("data-side"), 10),
        choice: st.choice || null,
        chips: st.chips || [],
        note: st.note || ""
      }});
    }}
  }});
  const payload = {{
    review: "intraday_l3_unseen6_eye",
    rng_seed: {RNG_SEED},
    code_hash: CODE_HASH,
    exported_at: new Date().toISOString(),
    items: items
  }};
  navigator.clipboard.writeText(JSON.stringify(payload, null, 2)).then(() => {{
    alert(`已复制 ${{items.length}} 张图的盲审标注 JSON！直接粘贴发给 AI 即可对照揭示答案。`);
  }});
}}

function clearAnnotations() {{
  if (!confirm("确定清空本页所有标注吗？")) return;
  localStorage.removeItem(STORAGE_KEY);
  location.reload();
}}

// Interactive SVG Crosshair (with timestamp hidden unless `.show-meta` is toggled)
document.querySelectorAll(".chart-svg").forEach(svg => {{
  const uid = svg.getAttribute("data-uid");
  const pair = svg.getAttribute("data-pair");
  const padL = parseFloat(svg.getAttribute("data-padl"));
  const pw = parseFloat(svg.getAttribute("data-pw"));
  const n = parseInt(svg.getAttribute("data-n"), 10);
  const bars = JSON.parse(svg.getAttribute("data-bars"));
  const barEl = document.getElementById("xhair-" + uid);
  const vLine = svg.querySelector(".xh-v");
  const hLine = svg.querySelector(".xh-h");
  const dot = svg.querySelector(".xh-dot");
  const box = svg.querySelector(".xh-box");
  const txt = svg.querySelector(".xh-txt");
  let locked = false;

  function renderAt(k) {{
    if (k < 0 || k >= bars.length) return;
    const b = bars[k];
    vLine.setAttribute("x1", b.x);
    vLine.setAttribute("x2", b.x);
    vLine.style.display = "";
    hLine.setAttribute("y1", b.yc);
    hLine.setAttribute("y2", b.yc);
    hLine.style.display = "";
    dot.setAttribute("cx", b.x);
    dot.setAttribute("cy", b.yc);
    dot.style.display = "";
    const bx = Math.max(padL + 2, Math.min(padL + pw - 66, b.x - 32));
    box.setAttribute("x", bx);
    box.style.display = "";
    txt.setAttribute("x", bx + 32);
    txt.textContent = (b.rel >= 0 ? "+" : "") + b.rel + " bar";
    txt.style.display = "";
    const lockTag = locked ? "🔒 [已锁定，点击解锁] " : "";
    barEl.innerHTML = `${{lockTag}}<b>rel=${{b.rel >= 0 ? "+" : ""}}${{b.rel}} bar</b> <span class="blind-meta">(${{b.ts}})</span> · C=<code>${{b.c}}</code> · 顺向实体=<code>${{b.body}} ATR</code> · 开盘影线R1=<code>${{b.r1}}</code> · 收盘影线R4=<code>${{b.r4}}</code> · MA${{pair}}间距=<code>${{b.g}} ATR</code> (快角<code>${{b.df}}°</code>/慢角<code>${{b.ds}}°</code>)`;
  }}

  svg.addEventListener("mousemove", ev => {{
    if (locked) return;
    const rect = svg.getBoundingClientRect();
    const scaleX = 940.0 / rect.width;
    const mx = (ev.clientX - rect.left) * scaleX;
    const k = Math.max(0, Math.min(n - 1, Math.floor(((mx - padL) / pw) * n)));
    renderAt(k);
  }});
  svg.addEventListener("click", ev => {{
    locked = !locked;
    if (!locked) {{
      const rect = svg.getBoundingClientRect();
      const scaleX = 940.0 / rect.width;
      const mx = (ev.clientX - rect.left) * scaleX;
      const k = Math.max(0, Math.min(n - 1, Math.floor(((mx - padL) / pw) * n)));
      renderAt(k);
    }}
  }});
}});

loadState();
</script>
</body>
</html>
"""
    OUT_HTML.write_text(full_html, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({len(all_cards)} cards) and {OUT_KEY}", flush=True)


if __name__ == "__main__":
    main()
