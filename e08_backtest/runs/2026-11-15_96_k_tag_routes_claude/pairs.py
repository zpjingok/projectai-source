"""Run 96 part 4: the good-K / danger-K boxes that overlap with the SAME direction (entry and exit of one move).
Where does the good K end inside the danger box (0 = at its first bar, 1 = at its last bar), and, when both are on
the same contract, how far price went from the good K's close to the danger K's close (in ATR of the good-K chart
at entry; mirrored, with the trade > 0). Description of what ZPJ drew (success samples only) — not a result.
Writes pairs.json.
"""
import json

import numpy as np

import lib

G = {s["full_id"]: s for s in lib.load_study("STR-V2-0010", "entry_candles")}
X = {s["full_id"]: s for s in lib.load_study("STR-V2-0013", "exit_candles")}
ov = json.loads((lib.HERE / "overlaps.json").read_text())["good_vs_danger"]["pairs_list"]
rows = []
for p in ov:
    if p["bars_point_same_way"]:
        continue
    g, x = G[p["good"]], X[p["danger"]]
    x0, x1 = x["start"], x["end"] + lib.tf_seconds(x["tf"])
    g_end = g["end"] + lib.tf_seconds(g["tf"])
    row = {"good": g["full_id"], "danger": x["full_id"], "good_tf": g["tf"], "danger_tf": x["tf"], "direction": g["direction"],
           "good_tags": g["tags"], "pos_in_danger_box": float(np.clip((g_end - x0) / max(x1 - x0, 1), 0, 1.5)),
           "same_contract": g["contract"] == x["contract"]}
    if row["same_contract"]:
        ch, d = g["_ch"], g["d"]
        A = ch["atr"][g["e"] - 1]
        exit_close = x["_ch"]["c"][x["e"]]
        row["move_atr"] = float(d * (exit_close - ch["c"][g["e"]]) / A)
        row["good_ends_before_danger_ends"] = bool(g_end <= x1)
    rows.append(row)
pos = [r["pos_in_danger_box"] for r in rows]
mv = [r["move_atr"] for r in rows if "move_atr" in r and r.get("good_ends_before_danger_ends") and r["pos_in_danger_box"] < 0.999]
out = {"pairs": len(rows), "pos_median": float(np.median(pos)),
       "pos_first_third": sum(p <= 1 / 3 for p in pos), "pos_middle": sum(1 / 3 < p <= 2 / 3 for p in pos),
       "pos_last_third": sum(2 / 3 < p < 0.999 for p in pos), "pos_at_or_after_end": sum(p >= 0.999 for p in pos),
       "moves_n": len(mv), "move_atr_median": float(np.median(mv)) if mv else None,
       "move_atr_min": float(min(mv)) if mv else None, "move_atr_max": float(max(mv)) if mv else None, "rows": rows}
(lib.HERE / "pairs.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
print({k: v for k, v in out.items() if k != "rows"})
for r in rows:
    print(" ", r["good"], r["good_tf"], "->", r["danger"], r["danger_tf"], f"pos {r['pos_in_danger_box']:.2f}", f"move {r.get('move_atr', float('nan')):+.1f}" if "move_atr" in r else "")
