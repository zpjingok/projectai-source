"""Render a source-backed S4/S5 MA-turn timing comparison for visual review."""
from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont


HERE = Path(__file__).resolve().parent
STRATEGY = HERE.parent
PROJECT_ROOT = STRATEGY.parent.parent
UI = PROJECT_ROOT / "research-ui"
OUT_PNG = HERE / "joint_ma_recovery_review.png"
OUT_SVG = HERE / "joint_ma_recovery_review.svg"
PERIODS = (5, 10, 20)
COLORS = {5: "#2586A5", 10: "#30343B", 20: "#B7C6CD"}
INK, MUTED, GRID, ZERO = "#17242D", "#586772", "#E5EAED", "#77838A"
FUTURE, ANCHOR = "#EEF0F1", "#94651B"
WIDTH, HEIGHT = 3200, 2120
PANEL_X = (68, 1630)
PANEL_W = 1500
OFFSETS = tuple(range(-8, 2))


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def gap_before(value):
    if value is True:
        return True
    if value is False or value is None or value == 0 or value == "0":
        return False
    return str(value).strip().casefold() in ("true", "yes", "gap")


def strict_sma(bars, period):
    values, window = {}, []
    for bar in bars:
        close = bar.get("close")
        if gap_before(bar.get("gap_before")) or bar.get("is_complete") is not True or not finite(close):
            window = []
        if bar.get("is_complete") is True and finite(close):
            window.append(float(close))
            window = window[-period:]
            if len(window) == period:
                values[bar["time"]] = sum(window) / period
    return values


def load_data():
    resolver_spec = importlib.util.spec_from_file_location("joint_review_snapshot_resolver", UI / "snapshot_resolver.py")
    if resolver_spec is None or resolver_spec.loader is None:
        raise RuntimeError("Could not load the snapshot resolver")
    resolver = importlib.util.module_from_spec(resolver_spec)
    resolver_spec.loader.exec_module(resolver)

    specs = (
        ("S-0004", 2, "tianqin:KQ.i@CZCE.SH:5d:7df34d51d9745b9d145e", "2026-09-09", "S4 · 5日 · CZCE.SH"),
        ("S-0005", 2, "tianqin:KQ.i@DCE.lh:8d:b9af3bb5c9c17a8447b5", "2025-09-11", "S5 · 8日 · DCE.lh"),
    )
    panels = []
    for sample_id, revision, dataset_id, anchor_label, heading in specs:
        sample_path = STRATEGY / "系统记录" / "samples" / f"{sample_id}.json"
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
        if sample.get("id") != sample_id or sample.get("revision") != revision:
            raise ValueError(f"Unexpected sample identity or revision for {sample_id}")
        if sample.get("dataset_id") != dataset_id:
            raise ValueError(f"Unexpected frozen dataset for {sample_id}")
        anchor = sample.get("entry_time")
        if not isinstance(anchor, (int, float)):
            raise ValueError(f"Missing entry_time anchor for {sample_id}")
        snapshot_path, dataset = resolver.load_verified_snapshot(PROJECT_ROOT, STRATEGY.relative_to(PROJECT_ROOT), sample)
        for key in ("dataset_id", "contract_id", "timeframe"):
            if dataset.get(key) != sample.get(key):
                raise ValueError(f"{sample_id}: frozen snapshot {key} mismatch")
        bars = dataset.get("bars")
        if not isinstance(bars, list):
            raise ValueError(f"{sample_id}: frozen bars are unavailable")
        positions = [i for i, bar in enumerate(bars) if bar.get("time") == anchor]
        if len(positions) != 1:
            raise ValueError(f"{sample_id}: anchor maps to {len(positions)} bars")
        anchor_index = positions[0]
        if anchor_index < 8 or anchor_index + 1 >= len(bars):
            raise ValueError(f"{sample_id}: requested -8..+1 window is out of range")

        mas = {period: strict_sma(bars, period) for period in PERIODS}
        rows = []
        for offset in OFFSETS:
            index = anchor_index + offset
            bar = bars[index]
            row = {"offset": offset, "source_time": bar.get("source_time"), "complete": bar.get("is_complete"),
                   "gap_before": bar.get("gap_before"), "values": {}, "deltas": {}}
            for period in PERIODS:
                value = mas[period].get(bar.get("time"))
                prev = mas[period].get(bars[index - 1].get("time")) if index > 0 else None
                row["values"][period] = value
                row["deltas"][period] = value - prev if value is not None and prev is not None else None
            rows.append(row)
        panels.append({"sample_id": sample_id, "revision": revision, "heading": heading,
                       "anchor_source_time": bars[anchor_index].get("source_time"),
                       "snapshot": str(snapshot_path), "dataset_id": dataset_id, "timeframe": sample.get("timeframe"),
                       "rows": rows})
    return panels


def font(size, bold=False):
    paths = ([Path(r"C:\Windows\Fonts\msyhbd.ttc"), Path(r"C:\Windows\Fonts\msyh.ttc")] if bold
             else [Path(r"C:\Windows\Fonts\msyh.ttc"), Path(r"C:\Windows\Fonts\msyhbd.ttc")])
    for path in paths:
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def svg_text(x, y, value, size=24, color=INK, weight=400, anchor="start", extra=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="Microsoft YaHei, sans-serif" '
            f'font-size="{size}px" font-weight="{weight}" fill="{color}" text-anchor="{anchor}" {extra}>'
            f'{escape(str(value))}</text>')


def date_label(source_time):
    if not isinstance(source_time, str):
        return "未知时间"
    # Keep dates horizontal and readable; the exact source_time remains in SVG title metadata.
    date = source_time[5:10] if len(source_time) >= 10 else source_time
    clock = source_time[11:16] if len(source_time) >= 16 and source_time[11:16] != "00:00" else ""
    return date + (" " + clock if clock else "")


def render(panels):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">',
           '<rect width="100%" height="100%" fill="#FFFFFF"/>',
           '<style>text{font-family:"Microsoft YaHei",sans-serif;font-style:normal}</style>']
    f_title, f_sub, f_head, f_body, f_small, f_tick = (font(48, True), font(27), font(32, True), font(24), font(20), font(18))

    def text(x, y, value, pilfont, color=INK, anchor="la", weight=None, size=None):
        draw.text((x, y), value, font=pilfont, fill=color, anchor=anchor)
        svg.append(svg_text(x, y, value, size or getattr(pilfont, "size", 20), color, weight or (700 if pilfont in (f_title, f_head) else 400),
                            {"la":"start", "ma":"middle", "ra":"end"}.get(anchor, "start")))

    draw.rectangle((0, 0, WIDTH, 214), fill="#F8FAFB")
    svg.append('<rect x="0" y="0" width="3200" height="214" fill="#F8FAFB"/>')
    text(WIDTH / 2, 70, "MA5 / MA10 转向先后：S4 与 S5 的局部对照", f_title, anchor="ma", weight=700, size=48)
    text(WIDTH / 2, 132, "按冻结完成柱 close 重算 · 横轴为有效柱偏移 · 灰底 +1 为原定位之后，仅作观察", f_sub, color=MUTED, anchor="ma", size=27)
    text(WIDTH / 2, 179, "MA20仅作淡色背景；两面板价格轴各自缩放，合约与周期不同，不能比较绝对价格或斜率大小", f_small, color=MUTED, anchor="ma", size=20)

    for panel_index, panel in enumerate(panels):
        left = PANEL_X[panel_index]
        panel_right = left + PANEL_W
        plot_left, plot_right = left + 100, panel_right - 42
        xs = [plot_left + i * (plot_right - plot_left) / (len(OFFSETS) - 1) for i in range(len(OFFSETS))]
        top_box, price_top, price_bottom = 275, 430, 1000
        slope_top, slope_bottom = 1175, 1570
        x_tick_y, date_y = 1620, 1655
        # Panel header and separator.
        draw.rounded_rectangle((left, top_box, panel_right, 1995), radius=22, outline="#DCE3E7", width=2, fill="#FFFFFF")
        svg.append(f'<rect x="{left}" y="{top_box}" width="{PANEL_W}" height="1720" rx="22" fill="#FFFFFF" stroke="#DCE3E7" stroke-width="2"/>')
        text(left + 34, 326, panel["heading"], f_head, size=32, weight=700)
        text(panel_right - 36, 326, f'{panel["sample_id"]} rev{panel["revision"]} · 锚点 source_time {panel["anchor_source_time"]}', f_small, color=MUTED, anchor="ra", size=20)

        # Legend uses stroke pattern as well as color.
        legend_y = 374
        for period, x0 in ((5, left + 38), (10, left + 210), (20, left + 420)):
            c = COLORS[period]
            width = 4 if period != 20 else 3
            draw.line((x0, legend_y, x0 + 55, legend_y), fill=c, width=width)
            svg.append(f'<path d="M{x0} {legend_y} H{x0+55}" stroke="{c}" stroke-width="{width}"/>')
            label = f"MA{period}" + ("（淡色背景）" if period == 20 else "")
            text(x0 + 67, legend_y + 7, label, f_small, color=INK if period != 20 else MUTED, size=20)
        text(panel_right - 36, legend_y + 7, "实线颜色对应图例；下图为每有效柱差分（点/柱）", f_small, color=MUTED, anchor="ra", size=20)

        # Shade the one post-anchor bar as observation only.
        shade_x0 = xs[-1] - (xs[1] - xs[0]) / 2
        shade_x1 = plot_right + (xs[1] - xs[0]) / 2
        draw.rectangle((shade_x0, price_top, shade_x1, slope_bottom), fill=FUTURE)
        svg.append(f'<rect x="{shade_x0:.1f}" y="{price_top}" width="{shade_x1-shade_x0:.1f}" height="{slope_bottom-price_top}" fill="{FUTURE}"/>')
        # Value labels and private domains per panel.
        valid_prices = [r["values"][p] for r in panel["rows"] for p in PERIODS if r["values"][p] is not None]
        if not valid_prices:
            raise ValueError(f'{panel["sample_id"]}: no strict MA points in requested plot window')
        p_lo, p_hi = min(valid_prices), max(valid_prices)
        p_pad = max((p_hi - p_lo) * 0.11, 1e-6)
        p_lo, p_hi = p_lo - p_pad, p_hi + p_pad
        # Price chart grid and y-axis.
        for j in range(5):
            y = price_bottom - j * (price_bottom - price_top) / 4
            value = p_lo + j * (p_hi - p_lo) / 4
            draw.line((plot_left, y, plot_right, y), fill=GRID, width=1)
            svg.append(f'<path d="M{plot_left} {y:.1f} H{plot_right}" stroke="{GRID}" stroke-width="1"/>')
            text(plot_left - 14, y + 6, f"{value:.1f}", f_tick, color=MUTED, anchor="ra", size=18)
        draw.line((plot_left, price_top, plot_left, price_bottom), fill=ZERO, width=2)
        draw.line((plot_left, price_bottom, plot_right, price_bottom), fill=ZERO, width=2)
        svg.append(f'<path d="M{plot_left} {price_top} V{price_bottom} M{plot_left} {price_bottom} H{plot_right}" stroke="{ZERO}" stroke-width="2"/>')
        text(plot_right, price_top - 22, "均线值（价格点；本面板独立纵轴）", f_small, color=MUTED, anchor="ra", size=20)

        def y_price(value):
            return price_bottom - (value - p_lo) * (price_bottom - price_top) / (p_hi - p_lo)

        for period in PERIODS:
            c = COLORS[period]
            width = 5 if period == 5 else 4 if period == 10 else 3
            segments, current = [], []
            for x, row in zip(xs, panel["rows"]):
                value = row["values"][period]
                if value is None or row["complete"] is not True or gap_before(row["gap_before"]):
                    if current: segments.append(current); current = []
                    continue
                current.append((x, y_price(value)))
            if current: segments.append(current)
            for coords in segments:
                if len(coords) < 2: continue
                draw.line(coords, fill=c, width=width)
                svg.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in coords)}" fill="none" stroke="{c}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>')

        # Anchor at offset 0; +1 is separately shaded, never presented as an input.
        anchor_x = xs[8]
        draw.line((anchor_x, price_top, anchor_x, slope_bottom), fill=ANCHOR, width=2)
        svg.append(f'<path d="M{anchor_x:.1f} {price_top} V{slope_bottom}" stroke="{ANCHOR}" stroke-width="2" stroke-dasharray="7 6"/>')
        text(anchor_x, price_top + 30, "原定位", f_small, color=ANCHOR, anchor="ma", size=20)

        # Signed dMA chart with a panel-local symmetric domain around zero.
        deltas = [r["deltas"][p] for r in panel["rows"] for p in (5, 10) if r["deltas"][p] is not None]
        max_abs = max((abs(v) for v in deltas), default=1.0)
        d_lo, d_hi = -max_abs * 1.17, max_abs * 1.17
        def y_delta(value):
            return slope_bottom - (value - d_lo) * (slope_bottom - slope_top) / (d_hi - d_lo)

        for j in (-1, 0, 1):
            val = j * max_abs
            y = y_delta(val)
            draw.line((plot_left, y, plot_right, y), fill=ZERO if j == 0 else GRID, width=2 if j == 0 else 1)
            svg.append(f'<path d="M{plot_left} {y:.1f} H{plot_right}" stroke="{ZERO if j==0 else GRID}" stroke-width="{2 if j==0 else 1}"/>')
            text(plot_left - 14, y + 6, f"{val:.1f}", f_tick, color=MUTED, anchor="ra", size=18)
        draw.line((plot_left, slope_top, plot_left, slope_bottom), fill=ZERO, width=2)
        svg.append(f'<path d="M{plot_left} {slope_top} V{slope_bottom}" stroke="{ZERO}" stroke-width="2"/>')
        text(plot_left, slope_top - 24, "一阶差分 dMA（每有效柱；零线以上上行，以下下行）", f_small, color=MUTED, size=20)

        for period in (5, 10):
            c = COLORS[period]
            segments, current = [], []
            for x, row in zip(xs, panel["rows"]):
                value = row["deltas"][period]
                if value is None or row["complete"] is not True or gap_before(row["gap_before"]):
                    if current: segments.append(current); current = []
                    continue
                current.append((x, y_delta(value)))
            if current: segments.append(current)
            for coords in segments:
                if len(coords) < 2: continue
                draw.line(coords, fill=c, width=5)
                svg.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in coords)}" fill="none" stroke="{c}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')
            for i, row in enumerate(panel["rows"]):
                value = row["deltas"][period]
                if value is None:
                    continue
                x, y = xs[i], y_delta(value)
                draw.ellipse((x-6, y-6, x+6, y+6), fill=c, outline="#FFFFFF", width=2)
                svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="{c}" stroke="#FFFFFF" stroke-width="2"><title>{escape(row["source_time"])} · dMA{period}={value:.6f}</title></circle>')

        # Offset and source_time labels. Full values remain embedded in SVG titles.
        for x, row in zip(xs, panel["rows"]):
            label = f'{row["offset"]:+d}'
            text(x, x_tick_y, label, f_tick, color=INK, anchor="ma", size=18)
            text(x, date_y, date_label(row["source_time"]), f_tick, color=MUTED, anchor="ma", size=18)
            svg.append(f'<title>{escape(row["source_time"])} · offset {row["offset"]:+d} · complete={row["complete"]} · gap_before={row["gap_before"]}</title>')
        text((plot_left + plot_right) / 2, 1710, "有效完成柱偏移（0 = 原定位；+1 为定位后的下一根）", f_small, color=MUTED, anchor="ma", size=20)

        # Exact-value event markers and labels.
        if panel["sample_id"] == "S-0005":
            i10, i5 = 5, 6  # offsets -3 and -2
            p10 = (xs[i10], y_delta(panel["rows"][i10]["deltas"][10]))
            p5 = (xs[i5], y_delta(panel["rows"][i5]["deltas"][5]))
            for x, y, c in ((p10[0], p10[1], COLORS[10]), (p5[0], p5[1], COLORS[5])):
                draw.ellipse((x-10, y-10, x+10, y+10), fill="#FFFFFF", outline=c, width=5)
                svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10" fill="#FFFFFF" stroke="{c}" stroke-width="5"/>')
            # Two distinct, clearly anchored callouts above the slope plot.
            callouts = ((p10[0] - 112, slope_top + 8, "MA10先转下", "MA10 -16.6 / MA5 +52.8", p10, COLORS[10]),
                        (p5[0] + 112, slope_top + 8, "MA5下一根才转下", "MA5 -64.6 / MA10 -13.0", p5, COLORS[5]))
            for cx, cy, title, detail, point, color in callouts:
                bw, bh = 320, 104
                bx = max(left + 10, min(panel_right - bw - 10, cx - bw / 2))
                draw.rounded_rectangle((bx, cy, bx + bw, cy + bh), radius=9, fill="#FFFFFF", outline=color, width=3)
                svg.append(f'<rect x="{bx:.1f}" y="{cy}" width="{bw}" height="{bh}" rx="9" fill="#FFFFFF" stroke="{color}" stroke-width="3"/>')
                text(bx + bw / 2, cy + 34, title, f_small, color=color, anchor="ma", size=20, weight=700)
                text(bx + bw / 2, cy + 77, detail, f_tick, color=INK, anchor="ma", size=18)
                draw.line((bx + bw/2, cy + bh, point[0], point[1] - 15), fill=color, width=3)
                svg.append(f'<path d="M{bx+bw/2:.1f} {cy+bh} L{point[0]:.1f} {point[1]-15:.1f}" stroke="{color}" stroke-width="3"/>')
            note = "-3: MA10先转下，MA5仍上行；-2: MA5才转下。若只在 MA10 转下当根检查 MA5 是否向下，会挡住 -3 信号。"
            note_color = "#39464E"
        else:
            i = 9  # offset +1
            for period in (5, 10):
                x, y = xs[i], y_delta(panel["rows"][i]["deltas"][period])
                c = COLORS[period]
                draw.ellipse((x-9, y-9, x+9, y+9), fill="#FFFFFF", outline=c, width=4)
                svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="9" fill="#FFFFFF" stroke="{c}" stroke-width="4"><title>dMA{period}={panel["rows"][i]["deltas"][period]:.6f}</title></circle>')
            note = "原定位 0 只是用户给出的大致位置；MA5 与 MA10 到 +1 才同时转下。灰底柱是定位后观察，不把定位改成精确确认点。"
            note_color = "#39464E"

        # Note region below each panel's data.
        draw.rounded_rectangle((left + 22, 1790, panel_right - 22, 1900), radius=10, fill="#F7F9FA", outline="#E0E6E9", width=1)
        svg.append(f'<rect x="{left+22}" y="1790" width="{PANEL_W-44}" height="110" rx="10" fill="#F7F9FA" stroke="#E0E6E9"/>')
        # Wrap to two readable lines without reducing type.
        if panel["sample_id"] == "S-0005":
            lines = ("若只在 MA10 转下当根检查 MA5 是否向下，会挡住 -3 信号。", "-2 是双线同向时点，当前规则不会在这里补确认。")
        else:
            lines = ("原定位 0 只是大致位置；两线到 +1 才同时转下。", "灰底 +1 是定位后的观察柱，不据此改写用户原定位。")
        text(left + 42, 1836, lines[0], f_small, color=note_color, size=20)
        text(left + 42, 1875, lines[1], f_small, color=note_color, size=20)

    footer = "来源：STR-V2-0006 当前 S4/S5 样本 revision 与身份核验后的冻结快照；MA = 完成柱 close SMA，gap / 未完成 / 无效 close 后重置；dMA = 相邻有效柱之差。"
    text(WIDTH / 2, 2070, footer, f_small, color=MUTED, anchor="ma", size=20)
    svg.append('</svg>')
    image.save(OUT_PNG, optimize=True)
    OUT_SVG.write_text("\n".join(svg) + "\n", encoding="utf-8")
    return {"png": str(OUT_PNG), "svg": str(OUT_SVG), "samples": panels}


if __name__ == "__main__":
    result = render(load_data())
    print(json.dumps({"png": result["png"], "svg": result["svg"], "datasets": [p["dataset_id"] for p in result["samples"]],
                      "anchors": [p["anchor_source_time"] for p in result["samples"]]}, ensure_ascii=False, indent=2))
