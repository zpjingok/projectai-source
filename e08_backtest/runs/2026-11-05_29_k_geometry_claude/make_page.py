"""Draw the K templates from results.json as candles (offline, bilingual): k_templates.html.
Medians of ZPJ's picks vs solid lookalikes vs ordinary in-trend bars. Shorts are mirrored and drawn as longs."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
F = R["features"]


def single(which):
    b, tw, pw = F["body_share"][which], F["trend_wick_share"][which], F["pull_wick_share"][which]
    tot = b + tw + pw
    b, tw, pw = b / tot, tw / tot, pw / tot
    return [[pw, 1.0, 0.0, pw + b]]           # O H L C in a 0..1 frame


def frame3(which):
    v = R["frame3"]
    return [[v[f"bar{j}_{p}"][which] for p in ("O", "H", "L", "C")] for j in ("t-2", "t-1", "t")]


panels = [
    {"en": "One bar: your good K", "zh": "单根：你的好 K", "bars": single("pick_median"), "h": F["range_u"]["pick_median"],
     "note_en": f"Body {F['body_share']['pick_median']:.0%} of the bar, upper wick {F['trend_wick_share']['pick_median']:.0%}, lower wick {F['pull_wick_share']['pick_median']:.0%}. Size {F['range_u']['pick_median']:.2f}u.",
     "note_zh": f"实体占 {F['body_share']['pick_median']:.0%}，上影 {F['trend_wick_share']['pick_median']:.0%}，下影 {F['pull_wick_share']['pick_median']:.0%}，长 {F['range_u']['pick_median']:.2f}u。"},
    {"en": "One bar: solid K you never drew", "zh": "单根：形状结实但你没画的", "bars": single("look_median"), "h": F["range_u"]["look_median"],
     "note_en": f"Body {F['body_share']['look_median']:.0%}, upper wick {F['trend_wick_share']['look_median']:.0%}, lower wick {F['pull_wick_share']['look_median']:.0%}. Size {F['range_u']['look_median']:.2f}u.",
     "note_zh": f"实体 {F['body_share']['look_median']:.0%}，上影 {F['trend_wick_share']['look_median']:.0%}，下影 {F['pull_wick_share']['look_median']:.0%}，长 {F['range_u']['look_median']:.2f}u。"},
    {"en": "Last 3 bars: your good K", "zh": "最后 3 根：你的好 K", "bars": frame3("pick"), "h": None,
     "note_en": "Bar t-1 is a small pause with a lower high; bar t opens at its close, dips, and closes at the top of all three.",
     "note_zh": "前一根是小的停顿 K，高点更低；这一根从它的收盘开，先往下探，再收在三根的最高处。"},
    {"en": "Last 3 bars: solid K you never drew", "zh": "最后 3 根：结实但没画的", "bars": frame3("look"), "h": None,
     "note_en": "Same overall picture; the last bar dips less (low higher in the frame).", "note_zh": "整体差不多；最后一根往下探得更少。"},
]
for k, en, zh in (("4", "Your circled 4-bar combos", "你圈的 4 根组合"), ("3", "Your circled 3-bar combos", "你圈的 3 根组合"),
                  ("5", "Your circled 5-bar combos", "你圈的 5 根组合")):
    h = R["highlight"].get(k)
    if h:
        bodies = " / ".join(f"{b:+.2f}" for b in h["median_body_u"])
        panels.append({"en": f"{en} (n={h['n']})", "zh": f"{zh}（{h['n']} 个）", "bars": h["median_frame"], "h": None,
                       "note_en": f"Body of each bar in u: {bodies}. Most common colors: {', '.join(list(h['colors'])[:3])}.",
                       "note_zh": f"每根实体（u）：{bodies}。最常见的颜色顺序：{'、'.join(list(h['colors'])[:3])}（+ 阳、− 阴）。"})

html = (HERE / "template.html").read_text(encoding="utf-8").replace("__DATA__", json.dumps({"panels": panels, "n": R["n_picks"], "n_look": R["n_look"]}, ensure_ascii=False))
(HERE / "k_templates.html").write_text(html, encoding="utf-8")
print("wrote k_templates.html", len(panels), "panels")
