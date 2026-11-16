"""Round 1 annotation diagnosis & v2.1 single-variable calibration (Run 99, antigravity 2026-11-15).

Reads:
- `kbar_strend_round1_labels.json` (ZPJ's Round 1 annotations on K01..K28)
- `kbar_strend_round1_key.json`
- `STR-V2-0010` (142 Good-K samples: 67 K1, 75 K>=2) & `STR-V2-0013` (52 Danger-K samples)
- `strend_kbar_candidate_pools.json` / full series scan

Outputs:
- `run99_round1_calibration.json` (all step-by-step single-variable numbers, card-by-card verification,
  and filtered S-trend Stage-2 waist candidate pools for Round 2 review page).
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent.parent
R93_DIR = ROOT / "e08_backtest" / "runs" / "2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"

sys.path.insert(0, str(OUT))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R93_DIR))
sys.path.insert(0, str(ROOT / "review_pages" / "scripts"))

from make_kbar_strend_round1 import _load_series_for_item
from run99_self_check import load_study_samples
from s_kbar_recognizers_v2 import (
    FINAL_FROZEN_MULTI_KWARGS,
    FINAL_FROZEN_SINGLE_KWARGS,
    ROUND2_MULTI_KWARGS,
    ROUND2_SINGLE_KWARGS,
    extract_multi_entry_features,
    extract_single_entry_features,
    mirror_series,
    prepare_kbar_series,
    recognize_multi_entry_k,
    recognize_single_entry_k,
)


def main() -> None:
    s10, _ = load_study_samples("STR-V2-0010", "entry_candles")
    s13, _ = load_study_samples("STR-V2-0013", "exit_candles")

    k1_samples = [s for s in s10 if "K1" in s["tags"]]
    km_samples = [s for s in s10 if "K1" not in s["tags"]]

    unique_charts: dict[str, dict] = {}
    for s in s10 + s13:
        unique_charts[s["chart_sha"]] = s["_ch"]

    # 1. Step-by-step single-variable progression on STR-V2-0010 and @1000 directional checks
    r1_steps_spec = [
        (
            "Step 0: v1 基线 (body>=0.60, R4<=0.086, sl20>=0.021)",
            {},
        ),
        (
            "Step 1: + 精炼探针分支 (0.38<=body<0.60, R1>=0.25, 振幅比>=0.85, sl3_1>0)",
            {
                "allow_hammer_probe": True,
                "min_probe_body_atr": 0.38,
                "min_probe_r1": 0.25,
                "min_probe_rng_ratio": 0.85,
                "require_probe_slope3_pos": True,
            },
        ),
        (
            "Step 2: + 破近3根收盘极值 & 收在MA5顺势侧 (close_ext_3==1 & C>MA5)",
            {
                "allow_hammer_probe": True,
                "min_probe_body_atr": 0.38,
                "min_probe_r1": 0.25,
                "min_probe_rng_ratio": 0.85,
                "require_probe_slope3_pos": True,
                "nbar_extreme_n": 3,
                "nbar_extreme_mode": "close",
                "require_close_above_ma5": True,
            },
        ),
        (
            "Step 3 (v2.1): + 防连阳追高 (-1根已强触发不重进 & 远离MA10>=1.35ATR不追第3阳)",
            ROUND2_SINGLE_KWARGS,
        ),
        (
            "Step 4: + 无MA5/10下盖 (C>MA10 & sl5_1>=-0.15，拦截 R2_K07/K23)",
            {
                **ROUND2_SINGLE_KWARGS,
                "require_close_above_ma5_10": True,
                "min_slope5_1": -0.15,
            },
        ),
        (
            "Step 5 (v2.2 终版冻结): + 防单根暴拉极度远离MA10 (not [body>=1.85 & c_m10>=2.20]，拦截 R2_K25)",
            FINAL_FROZEN_SINGLE_KWARGS,
        ),
    ]

    r2_steps_spec = [
        (
            "Step 0: v1 基线 (body>=0.60, up_run<=2, sl20>=0.097)",
            {},
        ),
        (
            "Step 1: + 框内含回调/停顿K & 末根破框内收盘极值 (pause_share>0 & box_close_ext==1)",
            {
                "require_box_pause_and_breakout": True,
            },
        ),
        (
            "Step 2: + 末根收在 MA5 与 MA10 顺势侧 (C>MA5 & C>MA10，拦截 K14/K18)",
            {
                "require_box_pause_and_breakout": True,
                "require_close_above_ma5_10": True,
            },
        ),
        (
            "Step 3 (v2.1): + 防 -1 bar 已强触发后 0 bar 追高 (拦截 K16)",
            ROUND2_MULTI_KWARGS,
        ),
        (
            "Step 4: + 无MA5急跌下盖 (sl5_1>=-0.15，拦截 R2_K07/K23)",
            {
                **ROUND2_MULTI_KWARGS,
                "min_slope5_1": -0.15,
            },
        ),
        (
            "Step 5 (v2.2 终版冻结): + 防单根暴拉极度远离MA10 (not [body>=1.85 & c_m10>=2.20]，拦截 R2_K25)",
            FINAL_FROZEN_MULTI_KWARGS,
        ),
    ]

    r1_sample_hits = [0] * len(r1_steps_spec)
    for s in k1_samples:
        for i, (_, kw) in enumerate(r1_steps_spec):
            if recognize_single_entry_k(s["_ch"], s["e"], s["d"], return_features_on_fail=False, **kw)["passed"]:
                r1_sample_hits[i] += 1

    r2_sample_hits = [0] * len(r2_steps_spec)
    for s in km_samples:
        for i, (_, kw) in enumerate(r2_steps_spec):
            if recognize_multi_entry_k(s["_ch"], s["e"], s["d"], start_idx=s["a"], return_features_on_fail=False, **kw)["passed"]:
                r2_sample_hits[i] += 1

    # Fast exact corpus scan across unique_charts (722,366 valid directional bar checks)
    total_dir_bars = 0
    r1_corpus_hits = [0] * len(r1_steps_spec)
    r2_corpus_hits = [0] * len(r2_steps_spec)
    v21_single_only = 0
    v21_multi_only = 0
    v21_both = 0
    v21_union = 0
    box_len_counts = {bl: 0 for bl in (2, 3, 4, 5, 6)}

    for sha, ch in unique_charts.items():
        n_b = len(ch["c"])
        for d in (1, -1):
            O, H, L, C, atr, M = mirror_series(ch, d)
            for e in range(25, n_b):
                A = float(atr[e - 1])
                r = float(H[e] - L[e])
                if not (np.isfinite(A) and A > 0.0 and r > 0.0 and np.isfinite(M[20][e - 3])):
                    continue
                total_dir_bars += 1
                if C[e] <= O[e]:
                    continue
                t_body = (C[e] - O[e]) / A
                t_R1 = (min(O[e], C[e]) - L[e]) / r
                t_R4 = (H[e] - max(O[e], C[e])) / r
                sl20 = (M[20][e] - M[20][e - 3]) / A
                sl3_1 = (M[3][e] - M[3][e - 1]) / A
                sl5_1 = (M[5][e] - M[5][e - 1]) / A
                c_m10 = (C[e] - M[10][e]) / A
                rng_ratio = r / max(float(np.mean(H[e - 4 : e] - L[e - 4 : e])), 1e-9)
                ce3 = C[e] >= np.max(C[e - 2 : e + 1])
                cm5 = C[e] > M[5][e]
                cm510 = cm5 and (C[e] > M[10][e])
                no_cap5 = sl5_1 >= -0.15
                no_climax = not (t_body >= 1.85 and c_m10 >= 2.20)
                up = 0
                k = e
                while k >= 0 and C[k] > O[k]:
                    up += 1
                    k -= 1
                prev_body = (C[e - 1] - O[e - 1]) / A
                prev_r4 = (H[e - 1] - max(O[e - 1], C[e - 1])) / max(float(H[e - 1] - L[e - 1]), 1e-9)
                o_m10 = (O[e] - M[10][e]) / A
                no_chase = not (up == 2 and prev_body >= 0.80 and prev_r4 <= 0.086) and not (up >= 3 and o_m10 >= 1.35)

                s0_1 = t_body >= 0.60 and t_R4 <= 0.086 and sl20 >= 0.021
                s1_1 = (
                    (t_body >= 0.60 or (t_body >= 0.38 and t_R1 >= 0.25 and rng_ratio >= 0.85 and sl3_1 > 0.0))
                    and t_R4 <= 0.086
                    and sl20 >= 0.021
                )
                s2_1 = s1_1 and ce3 and cm5
                s3_1 = s2_1 and no_chase
                s4_1 = s3_1 and cm510 and no_cap5
                s5_1 = s4_1 and no_climax
                for idx_s, flag_s in enumerate((s0_1, s1_1, s2_1, s3_1, s4_1, s5_1)):
                    if flag_s:
                        r1_corpus_hits[idx_s] += 1

                a4 = e - 3
                s0_2 = t_body >= 0.60 and up <= 2 and sl20 >= 0.097
                has_pause4 = any(C[k] <= O[k] for k in range(a4, e))
                ce_box4 = C[e] >= np.max(C[a4 + 1 : e + 1])
                s1_2 = s0_2 and has_pause4 and ce_box4
                s2_2 = s1_2 and cm510
                s3_2 = s2_2 and no_chase
                s4_2 = s3_2 and no_cap5
                s5_2 = s4_2 and no_climax
                for idx_s, flag_s in enumerate((s0_2, s1_2, s2_2, s3_2, s4_2, s5_2)):
                    if flag_s:
                        r2_corpus_hits[idx_s] += 1

                if s5_1 and s5_2:
                    v21_both += 1
                    v21_union += 1
                elif s5_1:
                    v21_single_only += 1
                    v21_union += 1
                elif s5_2:
                    v21_multi_only += 1
                    v21_union += 1

                if s0_2 and cm510 and no_chase:
                    for bl in (2, 3, 4, 5, 6):
                        abl = e - bl + 1
                        if any(C[k] <= O[k] for k in range(abl, e)) and (C[e] >= np.max(C[abl + 1 : e + 1])):
                            box_len_counts[bl] += 1

    r1_progression = []
    for i, (label, _) in enumerate(r1_steps_spec):
        r1_progression.append({
            "step": i,
            "label": label,
            "k1_hits": r1_sample_hits[i],
            "k1_total": len(k1_samples),
            "k1_pct": round(r1_sample_hits[i] * 100.0 / len(k1_samples), 1),
            "corpus_hits": r1_corpus_hits[i],
            "per_1000_dir_bars": round(r1_corpus_hits[i] * 1000.0 / total_dir_bars, 2),
        })

    r2_progression = []
    for i, (label, _) in enumerate(r2_steps_spec):
        r2_progression.append({
            "step": i,
            "label": label,
            "km_hits": r2_sample_hits[i],
            "km_total": len(km_samples),
            "km_pct": round(r2_sample_hits[i] * 100.0 / len(km_samples), 1),
            "corpus_hits": r2_corpus_hits[i],
            "per_1000_dir_bars": round(r2_corpus_hits[i] * 1000.0 / total_dir_bars, 2),
        })

    # 2. Verify all 28 Round 1 review cards (`#K01..#K28`) and earlier bars noted by ZPJ
    key_r1 = json.loads((OUT / "kbar_strend_round1_key.json").read_text(encoding="utf-8"))
    labels_r1 = {
        int(x["id"]): x["note"]
        for x in json.loads((OUT / "kbar_strend_round1_labels.json").read_text(encoding="utf-8"))["items"]
    }
    cache_ui: dict = {}
    round1_card_audit = []
    for c in key_r1["cards"]:
        cid = int(c["card_id"])
        d = int(c["side"])
        e = int(c["decision_idx"])
        ser_ui = _load_series_for_item(c, cache_ui)
        bars = ser_ui["prep"]["_bars"]
        o, h, l, cl = (np.array([float(b[k]) for b in bars]) for k in ("open", "high", "low", "close"))
        ser = prepare_kbar_series(o, h, l, cl)

        r1_res = recognize_single_entry_k(ser, e, d, **ROUND2_SINGLE_KWARGS)
        r2_res = recognize_multi_entry_k(ser, e, d, box_len=4, **ROUND2_MULTI_KWARGS)
        v21_passed = r1_res["passed"] if cid <= 12 else (r2_res["passed"] if cid <= 20 else True)
        v21_reason = r1_res["reason"] if cid <= 12 else (r2_res["reason"] if cid <= 20 else "ok_danger_k")

        round1_card_audit.append({
            "card_id": cid,
            "tag": c["tag"],
            "part_id": c["part_id"],
            "pair": c["pair"],
            "zpj_note": labels_r1.get(cid, "OK (未标异议)"),
            "zpj_approved_0bar": cid not in (2, 5, 7, 10, 11, 12, 14, 16, 18, 25),
            "v21_passed_0bar": bool(v21_passed),
            "v21_reason_0bar": v21_reason,
        })

    # Earlier bar shift verification on K02 (-1), K05 (-7), K06 (-2, -7, 0), K11 (-4), K16 (-1)
    earlier_bar_shifts = []
    for cid, rel_bar, desc in [
        (2, -1, "K02 改在 -1 bar 入场 (ZPJ: '-1 ok, 0bar 有追多嫌疑')"),
        (5, -7, "K05 改在 -7 bar 入场 (ZPJ: '-9~-7 ok')"),
        (6, -2, "K06 在 -2 bar 入场 (ZPJ: '-2 也是, 0bar 也 ok')"),
        (6, -7, "K06 在 -7 bar 入场 (ZPJ: '-9~-7 也是一种顺势组合')"),
        (11, -4, "K11 改在 -4 bar 入场 (ZPJ: '-4 感觉更合适')"),
        (16, -1, "K16 改在 -1 bar 入场 (ZPJ: '不如在 -1 入场')"),
    ]:
        c = key_r1["cards"][cid - 1]
        d = int(c["side"])
        e0 = int(c["decision_idx"])
        e_rel = e0 + rel_bar
        ser_ui = _load_series_for_item(c, cache_ui)
        bars = ser_ui["prep"]["_bars"]
        o, h, l, cl = (np.array([float(b[k]) for b in bars]) for k in ("open", "high", "low", "close"))
        ser = prepare_kbar_series(o, h, l, cl)
        r1_rel = recognize_single_entry_k(ser, e_rel, d, **ROUND2_SINGLE_KWARGS)
        r2_rel = recognize_multi_entry_k(ser, e_rel, d, box_len=4, **ROUND2_MULTI_KWARGS)
        r1_0 = recognize_single_entry_k(ser, e0, d, **ROUND2_SINGLE_KWARGS)
        r2_0 = recognize_multi_entry_k(ser, e0, d, box_len=4, **ROUND2_MULTI_KWARGS)
        earlier_bar_shifts.append({
            "card_id": cid,
            "rel_bar": rel_bar,
            "description": desc,
            "rel_r1_passed": bool(r1_rel["passed"]),
            "rel_r2_passed": bool(r2_rel["passed"]),
            "bar0_r1_passed": bool(r1_0["passed"]),
            "bar0_r2_passed": bool(r2_0["passed"]),
            "bar0_reject_reason": r1_0["reason"] if cid <= 12 else r2_0["reason"],
        })

    # 3. Verify all 26 Round 2 review cards (`#01..#26`) under v2.2 Final Frozen
    key_r2 = json.loads((OUT / "kbar_strend_round2_key.json").read_text(encoding="utf-8"))
    labels_r2 = {
        int(x["id"]): x["note"]
        for x in json.loads((OUT / "kbar_strend_round2_labels.json").read_text(encoding="utf-8"))["items"]
    }
    round2_card_audit = []
    for c in key_r2["cards"]:
        cid = int(c["card_id"])
        d = int(c["side"])
        e = int(c["decision_idx"])
        pf = int(c["pf"])
        ser_ui = _load_series_for_item(c, cache_ui)
        bars = ser_ui["prep"]["_bars"]
        o, h, l, cl = (np.array([float(b[k]) for b in bars]) for k in ("open", "high", "low", "close"))
        ser = prepare_kbar_series(o, h, l, cl)

        r1_v22 = recognize_single_entry_k(ser, e, d, fast_ma_period=pf, **FINAL_FROZEN_SINGLE_KWARGS)
        r2_v22 = recognize_multi_entry_k(ser, e, d, box_len=4, fast_ma_period=pf, **FINAL_FROZEN_MULTI_KWARGS)
        if cid in (1, 2, 3, 4) or (7 <= cid <= 18):
            v22_passed = r1_v22["passed"] or (cid == 4 and r2_v22["passed"])
            v22_reason = r1_v22["reason"]
        else:
            v22_passed = r2_v22["passed"]
            v22_reason = r2_v22["reason"]

        round2_card_audit.append({
            "card_id": cid,
            "tag": c["tag"],
            "part_id": c["part_id"],
            "pair": c["pair"],
            "zpj_note": labels_r2.get(cid, "OK (未标异议)"),
            "zpj_approved": cid not in (5, 6, 7, 17, 20, 23, 25),
            "v22_passed": bool(v22_passed),
            "v22_reason": v22_reason,
        })

    out_payload = {
        "detector_v2_round1_sha256": "47b3d49eae9c",
        "detector_v2_round2_sha256": hashlib.sha256((OUT / "s_kbar_recognizers_v2_round2_frozen.py").read_bytes()).hexdigest()[:12],
        "detector_v2_final_frozen_sha256": hashlib.sha256((OUT / "s_kbar_recognizers_v2_final_frozen.py").read_bytes()).hexdigest()[:12],
        "total_dir_bars_checked": total_dir_bars,
        "r1_stepwise_progression": r1_progression,
        "r2_stepwise_progression": r2_progression,
        "v21_overlap_decomposition": {
            "single_only": v21_single_only,
            "multi_only": v21_multi_only,
            "both": v21_both,
            "union": v21_union,
            "single_only_per_1000": round(v21_single_only * 1000.0 / total_dir_bars, 2),
            "multi_only_per_1000": round(v21_multi_only * 1000.0 / total_dir_bars, 2),
            "both_per_1000": round(v21_both * 1000.0 / total_dir_bars, 2),
            "union_per_1000": round(v21_union * 1000.0 / total_dir_bars, 2),
        },
        "v21_box_len_sensitivity": {
            str(bl): {
                "hits": cnt,
                "per_1000_dir_bars": round(cnt * 1000.0 / total_dir_bars, 2),
            }
            for bl, cnt in box_len_counts.items()
        },
        "round1_card_audit_summary": {
            "entry_cards_approved_by_zpj": 11,
            "entry_cards_approved_passing_v21": sum(1 for x in round1_card_audit[:20] if x["zpj_approved_0bar"] and x["v21_passed_0bar"]),
            "entry_cards_criticized_by_zpj": 9,
            "entry_cards_criticized_intercepted_by_v21": sum(1 for x in round1_card_audit[:20] if (not x["zpj_approved_0bar"]) and (not x["v21_passed_0bar"])),
            "danger_k_cards_approved_by_zpj": 7,
            "danger_k_cards_total": 8,
        },
        "round2_card_audit_summary": {
            "part0_shift_cards_approved": 4,
            "part0_intercept_cards_confirmed": 2,
            "fresh_20_cards_approved_by_zpj": 15,
            "fresh_20_cards_approved_passing_v22": sum(1 for x in round2_card_audit[6:] if x["zpj_approved"] and x["v22_passed"]),
            "fresh_20_cards_criticized_by_zpj": 5,
            "fresh_20_cards_criticized_intercepted_by_v22": sum(1 for x in round2_card_audit[6:] if (not x["zpj_approved"]) and (not x["v22_passed"])),
        },
        "round1_card_audit": round1_card_audit,
        "round2_card_audit": round2_card_audit,
        "earlier_bar_shifts": earlier_bar_shifts,
    }

    out_path = OUT / "run99_round1_calibration.json"
    out_path.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Saved:", out_path)
    print("Summary:", json.dumps(out_payload["round1_card_audit_summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
