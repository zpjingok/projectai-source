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
    S.needle?.remove?.();
    Object.assign(S, { chart: null, candle: null, lines: [], bars: [], node: null, needle: null, observer: null });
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
    if (typeof ResizeObserver !== 'undefined') {
      S.observer = new ResizeObserver(() => { if (S.chart) { S.chart.resize(node.clientWidth, node.clientHeight); placeNeedle(); } });
      S.observer.observe(node);
    }
    return true;
  }

  // dataset: frozen review dataset (already cut at the last closed bar while blind); decisionTime: the decision moment;
  // lastClosedTime: the last bar closed at that moment; sec: bar length of this TF.
  // triggerTime: open time of the trigger bar; the needle runs through the middle of this TF's bar that contains it.
  function setData(dataset, { decisionTime = null, lastClosedTime = null, sec = 0, triggerTime = null } = {}) {
    if (!S.chart || !dataset) return false;
    const L = root.LightweightCharts;
    S.bars = (dataset.bars || []).filter(r => r && r.time != null && [r.open, r.high, r.low, r.close].every(v => Number.isFinite(Number(v))));
    S.decision = decisionTime; S.lastClosedTime = lastClosedTime; S.sec = Number(sec) || 0; S.trigger = triggerTime;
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
  // contains the trigger bar. If that bar is not drawn yet (still forming, hidden while blind) it goes in that bar's slot.
  function placeNeedle() {
    if (!S.chart || !S.needle) return;
    const t = S.trigger ?? S.decision;
    if (t == null || !S.sec || !S.bars.length) { S.needle.hidden = true; return; }
    let k = -1;
    for (let j = 0; j < S.bars.length; j++) { if (S.bars[j].time <= t) k = j; else break; }
    if (k < 0) { S.needle.hidden = true; return; }
    // logicalToCoordinate only handles whole bar indexes here; slots after the last drawn bar use the bar spacing.
    const ts = S.chart.timeScale(), xk = ts.logicalToCoordinate?.(k);
    if (xk == null || !Number.isFinite(Number(xk))) { S.needle.hidden = true; return; }
    const prev = k > 0 ? ts.logicalToCoordinate?.(k - 1) : null;
    const spacing = prev != null && Number.isFinite(Number(prev)) && Number(xk) > Number(prev) ? Number(xk) - Number(prev) : Number(ts.options?.().barSpacing) || 6;
    const slots = t < S.bars[k].time + S.sec ? 0 : Math.floor((t - S.bars[k].time) / S.sec);
    const x = Number(xk) + slots * spacing;
    S.needle.hidden = false;
    S.needle.style.left = Math.round(Number(x)) + 'px';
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
