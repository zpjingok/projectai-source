"""Build a two-signal IM 30m comparison from verified frozen bars and official matches."""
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
SAMPLE_PATH = STRATEGY / "系统记录" / "samples" / "S-0001.json"
MATCHES_PATH = STRATEGY / "系统记录" / "scans" / "R-20261010T172029.112734Z-f12f3fc2" / "matches.json"
OUT_PNG = HERE / "IM_two_signal_comparison.png"
OUT_SVG = HERE / "IM_two_signal_comparison.svg"
OUT_JSON = HERE / "IM_two_signal_comparison.json"
SIGNAL_INDICES = (8037, 8040)
PERIODS = (3, 5, 10, 35, 60)
OFFSETS = tuple(range(-18, 1))
COLORS = {3: "#777777", 5: "#3699B5", 10: "#17191C", 35: "#F07818", 60: "#2D871B"}
PHASES = (("background", "背景 5", "#E6F0E7"), ("countermove", "逆向片段", "#FFF0D7"), ("resumption", "确认 1", "#F8E4E2"))


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def gap_before(value):
    if value is True:
        return True
    if value is False or value is None or value == 0 or value == "0":
        return False
    return str(value).strip().casefold() in ("true", "yes", "gap")


def load_verified_bars(sample):
    spec = importlib.util.spec_from_file_location("im_comparison_snapshot_resolver", UI / "snapshot_resolver.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("snapshot_resolver.py could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path, dataset = module.load_verified_snapshot(PROJECT_ROOT, STRATEGY.relative_to(PROJECT_ROOT), sample)
    return path, dataset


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


def fmt_time(source_time):
    return source_time[:16].replace("T", " ")


def collect():
    sample = read_json(SAMPLE_PATH)
    if sample.get("id") != "S-0001" or sample.get("revision") != 4:
        raise ValueError("expected system-record sample S-0001 revision 4")
    if sample.get("dataset_id") != "tianqin:KQ.i@CFFEX.IM:30m:b9d1a5158053d6e6293e" or sample.get("timeframe") != "30m":
        raise ValueError("sample dataset identity or timeframe differs from requested IM 30m scope")
    matches = read_json(MATCHES_PATH)
    if not isinstance(matches, list):
        raise ValueError("official matches file must be an array")
    hit_by_index = {int(hit["signal_index"]): hit for hit in matches if int(hit.get("signal_index", -1)) in SIGNAL_INDICES}
    if set(hit_by_index) != set(SIGNAL_INDICES):
        raise ValueError("one or both requested signal bars are missing from official matches")
    snapshot_path, dataset = load_verified_bars(sample)
    if dataset.get("dataset_id") != sample["dataset_id"] or dataset.get("timeframe") != "30m":
        raise ValueError("identity-verified snapshot does not match the sample")
    bars = dataset["bars"]
    if len(bars) != 8056:
        raise ValueError(f"unexpected frozen snapshot bar count: {len(bars)}")
    times = [bar["time"] for bar in bars]
    if times != sorted(times) or len(times) != len(set(times)):
        raise ValueError("frozen timestamps are not unique and ordered")
    by_index = {i: bar for i, bar in enumerate(bars)}
    positions = {bar["time"]: i for i, bar in enumerate(bars)}
    mas = {p: strict_sma(bars, p) for p in PERIODS}
    panels = []
    for signal_index in SIGNAL_INDICES:
        hit = hit_by_index[signal_index]
        if hit.get("dataset_id") != dataset["dataset_id"] or hit.get("timeframe") != "30m":
            raise ValueError("official match data identity mismatch")
        if hit.get("signal_time") != by_index[signal_index]["time"]:
            raise ValueError("official signal timestamp does not match its index")
        start_index = signal_index - 18
        window_bars = bars[start_index:signal_index + 1]
        if len(window_bars) != 19:
            raise ValueError("signal window is not exactly 19 bars")
        rows = []
        for offset, bar in zip(OFFSETS, window_bars):
            if bar.get("is_complete") is not True or gap_before(bar.get("gap_before")):
                raise ValueError("signal window contains a gap or incomplete bar")
            row = {"offset": offset, "time": bar["time"], "source_time": bar["source_time"], "close": float(bar["close"])}
            for period in PERIODS:
                computed = mas[period].get(bar["time"])
                if computed is None or not finite(bar.get(f"ma{period}")) or not math.isclose(computed, float(bar[f"ma{period}"]), rel_tol=1e-11, abs_tol=1e-8):
                    raise ValueError(f"strict SMA does not match snapshot MA{period} at {bar['time']}")
                row[f"ma{period}"] = computed
                prev = bars[signal_index + offset - 1]
                row[f"dma{period}"] = computed - mas[period][prev["time"]]
            row["ma5_minus_ma10"] = row["ma5"] - row["ma10"]
            rows.append(row)
        stages = []
        for stage in hit.get("process_stages", []):
            box = stage["box"]
            a, b = positions[box["start_time"]], positions[box["end_time"]]
            stages.append({"id": stage["id"], "start_offset": a - signal_index, "end_offset": b - signal_index,
                           "bar_count": b - a + 1, "start_source_time": bars[a]["source_time"],
                           "end_source_time": bars[b]["source_time"]})
        expected = [5, 8 if signal_index == 8037 else 2, 1]
        if [stage["bar_count"] for stage in stages] != expected:
            raise ValueError(f"official machine stage lengths changed for {signal_index}")
        panels.append({"signal_index": signal_index, "signal_time": hit["signal_time"], "source_time": hit["signal_source_time"],
                       "match_id": hit.get("match_id"), "stages": stages, "bars": rows})
    left, right = panels
    expected_measures = ((2.61, -0.76, 4.47, -1.57), (0.47, -8.38, -11.11, -14.07))
    for panel, expected in zip(panels, expected_measures):
        prior, last = panel["bars"][-2:]
        observed = (prior["dma10"], last["dma10"], prior["ma5_minus_ma10"], last["ma5_minus_ma10"])
        if any(not math.isclose(x, y, abs_tol=0.015) for x, y in zip(observed, expected)):
            raise ValueError(f"independent endpoint measures disagree: {observed}")
    evidence = {
        "schema": "im-two-signal-comparison/v1",
        "inputs": {"sample": str(SAMPLE_PATH), "sample_id": sample["id"], "sample_revision": sample["revision"],
                   "snapshot": str(snapshot_path), "snapshot_identity_verified": True, "dataset_id": dataset["dataset_id"],
                   "matches": str(MATCHES_PATH), "matches_shape": "array", "signal_indices": list(SIGNAL_INDICES)},
        "method": {"window_offsets": [-18, 0], "source_time_display": "Asia/Shanghai source_time, unchanged", "time_axis": "equal spacing by valid completed bar",
                   "SMA": "recomputed from completed closes; reset on gap, incomplete bar, or invalid close; gap_before string '0' is continuous",
                   "dMA10": "MA10[t] - MA10[t-1], in price points per bar", "MA5_minus_MA10": "raw signed spacing in price points",
                   "stages": "machine process_stages from the two official matches; not user-drawn attention segments",
                   "future_bars_included": False, "interpretation": "Descriptive visual comparison only; the left endpoint crosses MA5 below MA10, while the right endpoint is already below and widens."},
        "panels": panels, "outputs": {"png": str(OUT_PNG), "svg": str(OUT_SVG)}
    }
    return evidence


def font(size, bold=False):
    paths = [Path(r"C:\Windows\Fonts\msyhbd.ttc"), Path(r"C:\Windows\Fonts\msyh.ttc")]
    if not bold:
        paths.reverse()
    for path in paths:
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def render(evidence):
    W, H = 1900, 1280
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    title_f, heading_f, label_f, small_f = font(30, True), font(23, True), font(17), font(14)
    ink, grid, muted = "#1D2935", "#E2E7EB", "#566370"
    d.text((W/2, 20), "IM 30分钟：两个信号时点并排比较", font=title_f, fill=ink, anchor="ma")
    d.text((W/2, 59), "每列截至信号柱；横轴为等距有效完成柱 · 价轴及下方两行分别共用尺度", font=small_f, fill=muted, anchor="ma")
    lefts = (105, 1010)
    colw = 820
    xpad_l, xpad_r = 62, 18
    panelx = lambda col: (lefts[col] + xpad_l, lefts[col] + colw - xpad_r)
    y_price = (160, 630)
    y_d = (730, 910)
    y_spread = (1000, 1167)
    # Derive shared scales across all displayed points.
    all_price = [r[k] for p in evidence["panels"] for r in p["bars"] for k in ("close",) + tuple(f"ma{n}" for n in PERIODS)]
    pmin, pmax = min(all_price), max(all_price)
    pp = (pmax-pmin)*0.07 or 1
    pmin -= pp; pmax += pp
    all_d = [r["dma10"] for p in evidence["panels"] for r in p["bars"]]
    dmin, dmax = min(all_d), max(all_d)
    dp = max((dmax-dmin)*0.12, 0.6); dmin -= dp; dmax += dp
    all_sp = [r["ma5_minus_ma10"] for p in evidence["panels"] for r in p["bars"]]
    smin, smax = min(all_sp), max(all_sp)
    sp = max((smax-smin)*0.14, 1.0); smin -= sp; smax += sp

    def x_at(col, off):
        x0, x1 = panelx(col)
        return x0 + (off + 18) / 18 * (x1-x0)

    def y_at(value, limits, interval):
        lo, hi = limits; top, bottom = interval
        return bottom - (value-lo)/(hi-lo)*(bottom-top)

    def vertical_label(text, x, center_y):
        layer = Image.new("RGBA", (240, 36), (255, 255, 255, 0))
        ImageDraw.Draw(layer).text((120, 18), text, font=small_f, fill=ink, anchor="mm")
        rotated = layer.rotate(90, expand=True, resample=Image.Resampling.BICUBIC)
        img.paste(rotated, (int(x), int(center_y-rotated.height/2)), rotated)

    def setup_axis(col, y, limits, ticks, axis_label, zero=False):
        x0, x1 = panelx(col)
        top, bottom = y
        for value in ticks:
            if zero and abs(value) <= (limits[1]-limits[0]) * 0.10:
                continue
            yy = y_at(value, limits, y)
            d.line((x0, yy, x1, yy), fill=grid, width=1)
            d.text((x0-9, yy), f"{value:.1f}", font=small_f, fill=muted, anchor="rm")
        if zero and limits[0] <= 0 <= limits[1]:
            yy = y_at(0, limits, y)
            d.line((x0, yy, x1, yy), fill="#404B55", width=2)
            d.text((x0-9, yy), "0", font=small_f, fill=ink, anchor="rm")
        d.line((x0, top, x0, bottom), fill="#74808A", width=1)
        vertical_label(axis_label, lefts[col]-90, (top+bottom)/2)

    for col, panel in enumerate(evidence["panels"]):
        day = fmt_time(panel["source_time"])
        heading = ("左：刚下穿" if col == 0 else "右：已在下方、再次下行") + "  |  " + day
        d.text((lefts[col], 110), heading, font=heading_f, fill=ink)
    # Price and moving averages, shared y-range.
    p_ticks = [pmin + i*(pmax-pmin)/5 for i in range(6)]
    for col, panel in enumerate(evidence["panels"]):
        setup_axis(col, y_price, (pmin,pmax), p_ticks, "价格 / 均线（点）")
        # Light close line behind the SMA lines.
        rows = panel["bars"]
        d.line([(x_at(col,r["offset"]), y_at(r["close"], (pmin,pmax), y_price)) for r in rows], fill="#BCC4CB", width=2)
        for period in PERIODS:
            pts = [(x_at(col,r["offset"]), y_at(r[f"ma{period}"], (pmin,pmax), y_price)) for r in rows]
            d.line(pts, fill=COLORS[period], width=3, joint="curve")
            # Mark only the signal endpoint.
            xx, yy = pts[-1]
            d.ellipse((xx-5, yy-5, xx+5, yy+5), fill=COLORS[period], outline="white", width=1)
        d.line((x_at(col,0), y_price[0], x_at(col,0), y_price[1]), fill="#52606D", width=2)
        for off in (-18,-12,-6,0):
            row = rows[off+18]
            d.text((x_at(col,off), y_price[1]+10), f"{off} · {row['source_time'][5:16].replace('T',' ')}", font=small_f, fill=muted, anchor="ma")
    # Shared legend.
    legend_y = 670
    lx = 310
    for period in PERIODS:
        d.line((lx,legend_y+8,lx+28,legend_y+8), fill=COLORS[period], width=4)
        d.text((lx+35,legend_y), f"MA{period}", font=label_f, fill=ink)
        lx += 120
    d.line((lx,legend_y+8,lx+28,legend_y+8), fill="#BCC4CB", width=3)
    d.text((lx+35,legend_y), "收盘价", font=label_f, fill=ink)
    # dMA10 panel with one common scale and zero line.
    dticks = [dmin+i*(dmax-dmin)/4 for i in range(5)]
    for col, panel in enumerate(evidence["panels"]):
        setup_axis(col, y_d, (dmin,dmax), dticks, "dMA10（点/柱）", zero=True)
        rows = panel["bars"]
        pts = [(x_at(col,r["offset"]), y_at(r["dma10"], (dmin,dmax), y_d)) for r in rows]
        d.line(pts, fill="#17191C", width=4, joint="curve")
        for xx,yy in pts[-2:]: d.ellipse((xx-5,yy-5,xx+5,yy+5),fill="#17191C",outline="white",width=1)
        a,b=rows[-2]["dma10"],rows[-1]["dma10"]
        d.text((panelx(col)[1], y_d[0]-29), f"前根 → 信号根：{a:+.2f} → {b:+.2f} 点/柱", font=label_f, fill=ink, anchor="ra")
    # MA5-MA10 panel, common scale and zero line.
    stick_ticks = [smin+i*(smax-smin)/4 for i in range(5)]
    for col, panel in enumerate(evidence["panels"]):
        setup_axis(col, y_spread, (smin,smax), stick_ticks, "MA5−MA10（点）", zero=True)
        rows = panel["bars"]
        pts = [(x_at(col,r["offset"]), y_at(r["ma5_minus_ma10"], (smin,smax), y_spread)) for r in rows]
        d.line(pts, fill=COLORS[5], width=4, joint="curve")
        for xx,yy in pts[-2:]: d.ellipse((xx-5,yy-5,xx+5,yy+5),fill=COLORS[5],outline="white",width=1)
        a,b=rows[-2]["ma5_minus_ma10"],rows[-1]["ma5_minus_ma10"]
        note = "由正转负" if a>0>b else "负值继续扩大" if a<0 and b<a else ""
        d.text((panelx(col)[1], y_spread[0]-27), f"前根 → 信号根：{a:+.2f} → {b:+.2f} 点  {note}", font=label_f, fill=ink, anchor="ra")
    # Official machine stage strip (the chart is still cut off at the signal).
    strip_y, strip_h = 1192, 28
    for col, panel in enumerate(evidence["panels"]):
        for stage in panel["stages"]:
            x0 = x_at(col, stage["start_offset"]-0.5)
            x1 = x_at(col, stage["end_offset"]+0.5)
            _, label, color = next(p for p in PHASES if p[0] == stage["id"])
            d.rectangle((x0,strip_y,x1,strip_y+strip_h), fill=color, outline="#AAB3BA")
            if x1-x0 > 42:
                d.text(((x0+x1)/2,strip_y+strip_h/2), label, font=small_f, fill=ink, anchor="mm")
        d.text((lefts[col], strip_y+strip_h+12), "正式扫描命中中的机器阶段，末段为确认 1；不是人工笔段。阶段柱数：" + "+".join(str(s["bar_count"]) for s in panel["stages"]), font=small_f, fill=muted)
    d.text((W/2, 1260), "左：MA5−MA10 在信号柱由正转负；右：此前已为负，信号柱继续扩大。MA10 斜率显示左由小幅上行转下行，右下行加速。", font=small_f, fill=ink, anchor="ms")
    img.save(OUT_PNG, format="PNG", optimize=True)
    render_svg_fallback(evidence, W, H, pmin, pmax, dmin, dmax, smin, smax)


def render_svg_fallback(evidence, W, H, pmin, pmax, dmin, dmax, smin, smax):
    lefts, colw, xpad_l, xpad_r = (105, 1010), 820, 62, 18
    yp, yd, ys = (160, 630), (730, 910), (1000, 1167)
    ink, grid, muted = "#1D2935", "#E2E7EB", "#566370"
    p_ticks = [pmin+i*(pmax-pmin)/5 for i in range(6)]
    d_ticks = [dmin+i*(dmax-dmin)/4 for i in range(5)]
    s_ticks = [smin+i*(smax-smin)/4 for i in range(5)]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<style>text{font-family:"Microsoft YaHei","微软雅黑",sans-serif;font-style:normal;fill:#1D2935}.grid{stroke:#E2E7EB;stroke-width:1}.axis{stroke:#74808A;stroke-width:1}.thin{fill:none;stroke-linejoin:round;stroke-linecap:round}.dot{stroke:white;stroke-width:1}</style>',
           '<text x="950" y="48" text-anchor="middle" font-size="30" font-weight="bold">IM 30分钟：两个信号时点并排比较</text>',
           '<text x="950" y="78" text-anchor="middle" font-size="17" fill="#566370">每列截至信号柱；横轴为等距有效完成柱 · 价轴及下方两行分别共用尺度</text>']
    x0s = [x+xpad_l for x in lefts]
    x1s = [x+colw-xpad_r for x in lefts]
    def xx(col, off): return x0s[col]+(off+18)/18*(x1s[col]-x0s[col])
    def yy(v, lim, interval): return interval[1]-(v-lim[0])/(lim[1]-lim[0])*(interval[1]-interval[0])
    def text(x,y,value,size=14,anchor="start",weight="normal",color=ink,transform=""):
        tr = f' transform="{transform}"' if transform else ""
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{color}"{tr}>{escape(str(value))}</text>')
    def line(x1,y1,x2,y2,color,width=1,cls=""):
        out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{width}" class="{cls}"/>')
    def path(points,color,width):
        coords=" ".join(f'{x:.1f},{y:.1f}' for x,y in points)
        out.append(f'<polyline points="{coords}" stroke="{color}" stroke-width="{width}" class="thin"/>')
    titles=("左：刚下穿", "右：已在下方、再次下行")
    for col,panel in enumerate(evidence["panels"]):
        text(lefts[col],135,f'{titles[col]}  |  {fmt_time(panel["source_time"])}',23,"start","bold")
    # Shared price panel scale.
    for col,panel in enumerate(evidence["panels"]):
        for tick in p_ticks:
            y=yy(tick,(pmin,pmax),yp); line(x0s[col],y,x1s[col],y,grid)
            text(x0s[col]-9,y+5,f'{tick:.1f}',14,"end",color=muted)
        line(x0s[col],yp[0],x0s[col],yp[1],"#74808A")
        text(lefts[col]+15,(yp[0]+yp[1])/2,"价格 / 均线（点）",14,"middle",transform=f'translate({lefts[col]+15},{(yp[0]+yp[1])/2}) rotate(-90) translate({-(lefts[col]+15)},{-(yp[0]+yp[1])/2})')
        rows=panel["bars"]
        path([(xx(col,r["offset"]),yy(r["close"],(pmin,pmax),yp)) for r in rows],"#BCC4CB",2)
        for period in PERIODS:
            pts=[(xx(col,r["offset"]),yy(r[f"ma{period}"],(pmin,pmax),yp)) for r in rows]
            path(pts,COLORS[period],3)
            x,y=pts[-1]; out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{COLORS[period]}" class="dot"/>')
        for off in (-18,-12,-6,0):
            row=rows[off+18]; text(xx(col,off),yp[1]+22,f'{off} · {row["source_time"][5:16].replace("T"," ")}',14,"middle",color=muted)
    # Legend.
    lx=310
    for period in PERIODS:
        line(lx,679,lx+28,679,COLORS[period],4); text(lx+35,684,f'MA{period}',17); lx+=120
    line(lx,679,lx+28,679,"#BCC4CB",3); text(lx+35,684,"收盘价",17)
    # dMA10 panels with a common scale and explicit zero line.
    for col,panel in enumerate(evidence["panels"]):
        for tick in d_ticks:
            if abs(tick)<(dmax-dmin)*.10: continue
            y=yy(tick,(dmin,dmax),yd); line(x0s[col],y,x1s[col],y,grid)
            text(x0s[col]-9,y+5,f'{tick:.1f}',14,"end",color=muted)
        y0=yy(0,(dmin,dmax),yd); line(x0s[col],y0,x1s[col],y0,"#404B55",2); text(x0s[col]-9,y0+5,"0",14,"end")
        line(x0s[col],yd[0],x0s[col],yd[1],"#74808A")
        text(lefts[col]+15,(yd[0]+yd[1])/2,"dMA10（点/柱）",14,"middle",transform=f'translate({lefts[col]+15},{(yd[0]+yd[1])/2}) rotate(-90) translate({-(lefts[col]+15)},{-(yd[0]+yd[1])/2})')
        rows=panel["bars"]; path([(xx(col,r["offset"]),yy(r["dma10"],(dmin,dmax),yd)) for r in rows],"#17191C",4)
        for r in rows[-2:]:
            x,y=xx(col,r["offset"]),yy(r["dma10"],(dmin,dmax),yd); out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#17191C" class="dot"/>')
        text(x1s[col],yd[0]-15,f'前根 → 信号根：{rows[-2]["dma10"]:+.2f} → {rows[-1]["dma10"]:+.2f} 点/柱',17,"end","bold")
    # MA5-MA10 panels with a common scale and explicit zero line.
    for col,panel in enumerate(evidence["panels"]):
        for tick in s_ticks:
            if abs(tick)<(smax-smin)*.10: continue
            y=yy(tick,(smin,smax),ys); line(x0s[col],y,x1s[col],y,grid)
            text(x0s[col]-9,y+5,f'{tick:.1f}',14,"end",color=muted)
        y0=yy(0,(smin,smax),ys); line(x0s[col],y0,x1s[col],y0,"#404B55",2); text(x0s[col]-9,y0+5,"0",14,"end")
        line(x0s[col],ys[0],x0s[col],ys[1],"#74808A")
        text(lefts[col]+15,(ys[0]+ys[1])/2,"MA5−MA10（点）",14,"middle",transform=f'translate({lefts[col]+15},{(ys[0]+ys[1])/2}) rotate(-90) translate({-(lefts[col]+15)},{-(ys[0]+ys[1])/2})')
        rows=panel["bars"]; path([(xx(col,r["offset"]),yy(r["ma5_minus_ma10"],(smin,smax),ys)) for r in rows],COLORS[5],4)
        for r in rows[-2:]:
            x,y=xx(col,r["offset"]),yy(r["ma5_minus_ma10"],(smin,smax),ys); out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{COLORS[5]}" class="dot"/>')
        a,b=rows[-2]["ma5_minus_ma10"],rows[-1]["ma5_minus_ma10"]
        note="由正转负" if a>0>b else "负值继续扩大" if a<0 and b<a else ""
        text(x1s[col],ys[0]-14,f'前根 → 信号根：{a:+.2f} → {b:+.2f} 点  {note}',17,"end","bold")
    # Official machine stage strips.
    for col,panel in enumerate(evidence["panels"]):
        for stage in panel["stages"]:
            a,b=xx(col,stage["start_offset"]-.5),xx(col,stage["end_offset"]+.5)
            _,label,color=next(item for item in PHASES if item[0]==stage["id"])
            out.append(f'<rect x="{a:.1f}" y="1192" width="{b-a:.1f}" height="28" fill="{color}" stroke="#AAB3BA"/>')
            if b-a>42: text((a+b)/2,1211,label,14,"middle")
        text(lefts[col],1244,"正式扫描命中中的机器阶段，末段为确认 1；不是人工笔段。阶段柱数："+"+".join(str(s["bar_count"]) for s in panel["stages"]),14,color=muted)
    text(950,1270,"左：MA5−MA10 在信号柱由正转负；右：此前已为负，信号柱继续扩大。MA10 斜率左转下行，右下行加速。",14,"middle")
    out.append("</svg>")
    OUT_SVG.write_text("\n".join(out),encoding="utf-8")


def main():
    evidence = collect()
    OUT_JSON.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    render(evidence)
    print(json.dumps({"png": str(OUT_PNG), "svg": str(OUT_SVG), "json": str(OUT_JSON),
                      "signal_times": [p["source_time"] for p in evidence["panels"]],
                      "stage_counts": [[s["bar_count"] for s in p["stages"]] for p in evidence["panels"]],
                      "left_dma10": [r["dma10"] for r in evidence["panels"][0]["bars"][-2:]],
                      "right_dma10": [r["dma10"] for r in evidence["panels"][1]["bars"][-2:]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
