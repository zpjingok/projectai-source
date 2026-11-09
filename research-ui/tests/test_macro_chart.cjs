const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('research-ui/static/macro-chart.js', 'utf8');

// Fake lightweight-charts: records what the macro chart does.
const made = [];
function fakeChart() {
  const series = [], crosshair = [];
  let crossHandler = null;
  const chart = {
    series, crosshair,
    addSeries(type, opts) { const s = { type, opts, data: null, setData(d) { this.data = d; } }; series.push(s); return s; },
    removeSeries(s) { series.splice(series.indexOf(s), 1); },
    subscribeCrosshairMove(fn) { crossHandler = fn; },
    fire(p) { crossHandler(p); },
    setCrosshairPosition(price, time, s) { crosshair.push({ price, time }); },
    clearCrosshairPosition() { crosshair.push(null); },
    timeScale: () => ({ subscribeVisibleLogicalRangeChange() {}, setVisibleLogicalRange(r) { chart.range = r; }, logicalToCoordinate: l => l * 10 }),
    resize() {}, remove() { chart.removed = true; },
  };
  made.push(chart);
  return chart;
}
const needle = { hidden: true, style: {}, firstChild: { textContent: '' }, remove() {} };
const els = [];
const node = { clientWidth: 600, clientHeight: 220, children: [], appendChild(c) { this.children.push(c); } };
const main = { crosshair: [], setCrosshairPosition(price, time) { this.crosshair.push({ price, time }); }, clearCrosshairPosition() { this.crosshair.push(null); } };
const mainBars = [{ time: 3000, close: 7 }, { time: 3600, close: 8 }, { time: 4200, close: 9 }];
const ctx = {
  console, Number, Math, String, Array, setTimeout, requestAnimationFrame: f => setTimeout(f, 0),
  // the first element made is the needle; then the trigger band, the after-band and the TF watermark
  document: { createElement: () => { const el = els.length ? { hidden: true, style: {}, firstChild: { textContent: '' }, remove() {} } : needle; els.push(el); return el; } },
  LightweightCharts: { createChart: () => fakeChart(), CandlestickSeries: 'candle', LineSeries: 'line', CrosshairMode: { Normal: 0 } },
  ResearchUI: {
    MAS: [{ period: 3, color: '#111' }, { period: 20, color: '#e52db7' }],
    displaySma: (rows, p) => rows.map((r, i) => (i >= p - 1 ? { time: r.time, value: r.close } : { time: r.time })),
    timeLabel: s => 'T' + s, chartTimeToSeconds: t => t,
    mainChart: () => main, mainCandle: () => ({}), mainBars: () => mainBars,
  },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(source, ctx);
const mc = ctx.MacroChartUI;

assert.equal(mc.create(node), true);
const bars = [0, 3600, 7200].map((t, i) => ({ time: t, open: 1, high: 2, low: 0.5, close: 1 + i }));
// trigger bar (opens 7500) lies inside the last drawn 60m bar (7200–10800)
mc.setData({ bars }, { decisionTime: 7200 + 3600 + 900, lastClosedTime: 7200, sec: 3600, triggerTime: 7500 });
const chart = made[0];
assert.equal(chart.series.length, 3, 'one candle series + one line per workbench MA');
assert.equal(chart.series[0].data.length, 3);
assert.deepEqual(chart.series[1].data.map(p => p.value), [undefined, undefined, 3], 'MA3 line uses the workbench MA calculation (whitespace until warm)');
assert.ok(chart.series[2].data.every(p => p.value === undefined), 'MA20 has no values on 3 bars');
assert.equal(chart.series[2].opts.lineWidth, 2, 'MA20 is drawn thicker, like the workbench');
assert.equal(needle.hidden, false);
assert.equal(needle.style.left, '20px', 'needle runs through the middle of the bar that contains the trigger bar');
assert.match(needle.firstChild.textContent, /决策 T11700/);
// mockup UI (ZPJ 2026-11-09): yellow band on the trigger's bar, grey wash after it, TF watermark
const [, band, after] = els;
assert.equal(band.hidden, false, 'the trigger bar gets the yellow band');
assert.ok(parseFloat(band.style.left) < 20 && parseFloat(band.style.left) + parseFloat(band.style.width) > 20, 'the band is centred on the needle');
assert.equal(after.hidden, false); assert.ok(parseFloat(after.style.left) > 20, 'the grey wash starts right of the trigger bar');
// trigger inside the next, not-yet-drawn 60m bar (10800–14400, hidden while blind) → the last drawn bar, not the empty slot
mc.setData({ bars }, { decisionTime: 11700, lastClosedTime: 7200, sec: 3600, triggerTime: 11100 });
assert.equal(needle.style.left, '20px', 'needle stays on the last drawn bar while the bar containing the trigger is still hidden');

// main → macro: the macro bar containing the hovered micro time
mc.onMainCrosshair(3700);
assert.deepEqual(chart.crosshair.at(-1), { price: 2, time: 3600 });
mc.onMainCrosshair(null);
assert.equal(chart.crosshair.at(-1), null);

// macro → main only for real mouse moves (no echo loop)
chart.fire({ time: 3600 });
assert.equal(main.crosshair.length, 0, 'programmatic crosshair moves are not forwarded');
chart.fire({ time: 3600, sourceEvent: {} });
assert.deepEqual(main.crosshair.at(-1), { price: 8, time: 3600 }, 'first main bar at or after the macro bar open');

mc.destroy();
assert.equal(chart.removed, true);
console.log('macro chart ok');
