(function (root) {
  'use strict';

  // The small second chart in Model Review (模型复盘): the other timeframe of the card (normally the macro TF),
  // view-only, with the workbench's MAs, a red needle at the decision moment and a crosshair synced with the main chart.
  // Only real mouse moves are forwarded (sourceEvent), so the two charts never echo each other.
  const S = { chart: null, candle: null, lines: [], bars: [], sec: 0, node: null, needle: null, decision: null, lastClosedTime: null, observer: null };

  function ui() { return root.ResearchUI || {}; }

  function destroy() {
    S.observer?.disconnect?.();
    try { S.chart?.remove?.(); } catch (_) {}
    S.needle?.remove?.(); S.band?.remove?.(); S.after?.remove?.(); S.mark?.remove?.();
    Object.assign(S, { chart: null, candle: null, lines: [], bars: [], node: null, needle: null, band: null, after: null, mark: null, observer: null });
  }

  function create(node) {
    destroy();
    const L = root.LightweightCharts;
    if (!node || !L) return false;
    const label = t => (ui().timeLabel ? ui().timeLabel(ui().chartTimeToSeconds ? ui().chartTimeToSeconds(t) : t) : String(t));
    S.node = node;
    S.chart = L.createChart(node, {
      layout: { background: { color: '#fff' }, textColor: '#738196' },
      grid: { vertLines: { visible: false }, horzLines: { visible: false } },
      rightPriceScale: { borderVisible: true },
      localization: { timeFormatter: label },
      timeScale: { borderVisible: true, timeVisible: true, secondsVisible: false },
      crosshair: { mode: L.CrosshairMode.Normal },
      handleScale: { mouseWheel: true, pinch: true }, handleScroll: { mouseWheel: true, pressedMouseMove: true },
    });
    S.candle = S.chart.addSeries(L.CandlestickSeries, { upColor: 'rgba(255,255,255,0)', downColor: '#171b22', borderUpColor: '#d64b4b',
      borderDownColor: '#171b22', wickUpColor: '#d64b4b', wickDownColor: '#171b22' });
    S.chart.subscribeCrosshairMove(onOwnCrosshair);
    S.chart.timeScale().subscribeVisibleLogicalRangeChange(placeNeedle);
    S.needle = document.createElement('div');
    S.needle.className = 'mr-needle';
    S.needle.innerHTML = '<span class="mr-needle-label"></span>';
    node.appendChild(S.needle);
    for (const [key, cls] of [['band', 'mr-trigger-band-div'], ['after', 'mr-after-band-div'], ['mark', 'mr-tf-watermark-div']]) {
      S[key] = document.createElement('div'); S[key].className = cls; S[key].hidden = true; node.appendChild(S[key]);
    }
    if (typeof ResizeObserver !== 'undefined') {
      S.observer = new ResizeObserver(() => { if (S.chart) { S.chart.resize(node.clientWidth, node.clientHeight); placeNeedle(); } });
      S.observer.observe(node);
    }
    return true;
  }

  // dataset: frozen review dataset (already cut at the last closed bar while blind); decisionTime: the decision moment;
  // lastClosedTime: the last bar closed at that moment; sec: bar length of this TF.
  // triggerTime: open time of the trigger bar; the needle runs through the middle of this TF's bar that contains it.
  function setData(dataset, { decisionTime = null, lastClosedTime = null, sec = 0, triggerTime = null, role = 'macro', tf = '' } = {}) {
    if (!S.chart || !dataset) return false;
    const L = root.LightweightCharts;
    S.bars = (dataset.bars || []).filter(r => r && r.time != null && [r.open, r.high, r.low, r.close].every(v => Number.isFinite(Number(v))));
    S.decision = decisionTime; S.lastClosedTime = lastClosedTime; S.sec = Number(sec) || 0; S.trigger = triggerTime;
    if (S.mark) { S.mark.textContent = tf ? `${tf} ${role === 'macro' ? '大周期 macro' : '小周期 trigger TF'}` : ''; S.mark.hidden = !tf; }
    S.candle.setData(S.bars.map(r => ({ time: r.time, open: r.open, high: r.high, low: r.low, close: r.close })));
    for (const line of S.lines) { try { S.chart.removeSeries(line); } catch (_) {} }
    S.lines = [];
    for (const ma of ui().MAS || []) {
      const points = (ui().displaySma ? ui().displaySma(S.bars, ma.period) : []).filter(p => p && p.time != null);
      const line = S.chart.addSeries(L.LineSeries, { color: ma.color, lineWidth: ma.period === 20 ? 2 : 1, priceLineVisible: false,
        lastValueVisible: false, crosshairMarkerVisible: false });
      line.setData(points.map(p => (Number.isFinite(Number(p.value)) ? { time: p.time, value: Number(p.value) } : { time: p.time })));
      S.lines.push(line);
    }
    const n = S.bars.length, last = lastClosedTime == null ? n - 1 : S.bars.findIndex(r => r.time === lastClosedTime);
    const anchor = last >= 0 ? last : n - 1;
    S.chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, anchor - 90), to: anchor + 6 });
    placeNeedle();
    // coordinates are only right once the chart has laid out
    const raf = root.requestAnimationFrame || (f => setTimeout(f, 16));
    raf(() => raf(placeNeedle));
    setTimeout(placeNeedle, 150);
    return true;
  }

  // Like the trigger chart's line through the trigger bar: the needle runs through the middle of the bar of this TF that
  // contains the trigger bar. If that bar is not drawn yet (still forming, hidden while blind) it runs through the last drawn
  // bar, the one the decision reads (ZPJ 2026-11-09: an empty slot looked like it was off the chart).
  function placeNeedle() {
    if (!S.chart || !S.needle) return;
    const t = S.trigger ?? S.decision;
    if (t == null || !S.sec || !S.bars.length) { S.needle.hidden = true; return; }
    let k = -1;
    for (let j = 0; j < S.bars.length; j++) { if (S.bars[j].time <= t) k = j; else break; }
    const hideAll = () => { S.needle.hidden = true; if (S.band) S.band.hidden = true; if (S.after) S.after.hidden = true; };
    if (k < 0) { hideAll(); return; }
    const x = S.chart.timeScale().logicalToCoordinate?.(k);
    if (x == null || !Number.isFinite(Number(x))) { hideAll(); return; }
    S.needle.hidden = false;
    S.needle.style.left = Math.round(Number(x)) + 'px';
    // the bands: one bar wide on the trigger's bar, then everything after it up to the price scale
    const ts = S.chart.timeScale(), nx = ts.logicalToCoordinate?.(k + 1), px = k > 0 ? ts.logicalToCoordinate?.(k - 1) : null;
    const sp = nx != null && Number(nx) > Number(x) ? Number(nx) - Number(x) : px != null && Number(x) > Number(px) ? Number(x) - Number(px) : Number(ts.options?.().barSpacing) || 6;
    const pw = Number(ts.width?.()) || S.node?.clientWidth || 0, x0 = Number(x) - sp / 2, x1 = Number(x) + sp / 2;
    if (S.band) { S.band.hidden = x1 <= 0 || x0 >= pw; S.band.style.left = Math.max(0, x0) + 'px'; S.band.style.width = Math.max(0, Math.min(pw, x1) - Math.max(0, x0)) + 'px'; }
    if (S.after) { S.after.hidden = x1 >= pw; S.after.style.left = Math.max(0, x1) + 'px'; S.after.style.width = Math.max(0, pw - Math.max(0, x1)) + 'px'; }
    S.needle.firstChild.textContent = '决策 ' + (ui().timeLabel ? ui().timeLabel(S.decision) : S.decision);
  }

  // main chart → this chart: the bar of this TF that contains the hovered time
  function onMainCrosshair(time) {
    if (!S.chart || !S.candle) return;
    if (time == null) { S.chart.clearCrosshairPosition?.(); return; }
    const t = ui().chartTimeToSeconds ? ui().chartTimeToSeconds(time) : time;
    let hit = null;
    for (const r of S.bars) { if (r.time <= t) hit = r; else break; }
    if (hit && (S.sec ? t < hit.time + S.sec : true)) S.chart.setCrosshairPosition?.(hit.close, hit.time, S.candle);
    else S.chart.clearCrosshairPosition?.();
  }

  // this chart → main chart: the first main bar at or after the hovered bar's open
  function onOwnCrosshair(p) {
    if (!p?.sourceEvent) return;
    const main = ui().mainChart?.(), candle = ui().mainCandle?.(), bars = ui().mainBars?.() || [];
    if (!main || !candle) return;
    if (p.time == null) { main.clearCrosshairPosition?.(); return; }
    const t = ui().chartTimeToSeconds ? ui().chartTimeToSeconds(p.time) : p.time;
    const hit = bars.find(r => r.time >= t);
    if (hit) main.setCrosshairPosition?.(hit.close, hit.time, candle); else main.clearCrosshairPosition?.();
  }

  root.MacroChartUI = { create, setData, destroy, onMainCrosshair, placeNeedle, state: S };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.MacroChartUI;
})(typeof window === 'undefined' ? globalThis : window);
