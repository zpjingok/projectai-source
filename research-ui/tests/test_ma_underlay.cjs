'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../static/ma-underlay.js'), 'utf8');
const html = fs.readFileSync(path.join(__dirname, '../static/index.html'), 'utf8').replace(/\r\n/g, '\n');
const inlineStart = html.indexOf('<script>\n');
// Script URLs may carry a cache-busting query such as ?v=20261106_v6.
const inlineTail = html.slice(inlineStart).search(/\n<\/script><script src="bars-dataset-cache\.js(?:\?v=[^"]*)?"><\/script><script src="app\.js(?:\?v=[^"]*)?"><\/script>/);
const inlineEnd = inlineTail < 0 ? -1 : inlineStart + inlineTail;
assert.ok(inlineStart >= 0 && inlineEnd > inlineStart, 'the inline helper and bars cache are loaded before app.js');
assert.equal(html.slice(inlineStart + '<script>\n'.length, inlineEnd).trim(), source.trim(), 'the inline runtime helper must match its standalone tested source');

function createEnvironment() {
  const removed = [];
  const added = [];
  const context = {
    LightweightCharts: { LineSeries: { name: 'LineSeries' } },
  };
  vm.runInNewContext(source, context);
  let candleOrder = null;
  const candle = {
    options: () => ({ priceFormat: { type: 'price', precision: 3, minMove: 0.001 } }),
    setSeriesOrder(order) { candleOrder = order; },
  };
  const chart = {
    addSeries(type, options) {
      const record = {
        type,
        options,
        data: null,
        order: null,
        setData(data) { this.data = data; },
        applyOptions(next) { this.options = next; },
        setSeriesOrder(order) { this.order = order; },
      };
      added.push(record);
      return record;
    },
    removeSeries(series) { removed.push(series); },
  };
  return { api: context.ResearchMAUnderlay, chart, candle, added, removed, candleOrder: () => candleOrder };
}

const env = createEnvironment();
const segments = [{
  id: 'saved-1',
  period: 5,
  display_points: [
    { time: 10, value: 10 },
    { time: 20, value: 11 },
    { time: 30, value: null },
    { time: 40, value: 12, gap_before: 'yes' },
    { time: 50, value: 13 },
    { time: 60, value: 14, gap_before: 1 },
  ],
}];

let result = env.api.sync({ chart: env.chart, candle: env.candle, segments, maConfig: [{ period: 5, color: '#abc123' }] });
assert.equal(result.runCount, 3, 'gaps, invalid values, and one-point runs form separate native series');
assert.equal(result.seriesCount, 3);
assert.equal(env.added.length, 3);
assert.equal(JSON.stringify(env.added[0].data), JSON.stringify([{ time: 10, value: 10 }, { time: 20, value: 11 }]));
assert.equal(JSON.stringify(env.added[1].data), JSON.stringify([{ time: 40, value: 12 }, { time: 50, value: 13 }]));
assert.equal(JSON.stringify(env.added[2].data), JSON.stringify([{ time: 60, value: 14 }]));
assert.equal(env.added[0].options.color, '#abc123', 'MA config supplies the matching period color');
assert.equal(env.added[0].options.lineWidth, 4, 'native Lightweight Charts line width is capped at four pixels');
assert.equal(env.added[2].options.lineVisible, false);
assert.equal(env.added[2].options.pointMarkersVisible, true);
assert.equal(env.added[2].options.pointMarkersRadius, 4.5);
for (const series of env.added) {
  assert.equal(series.options.priceScaleId, 'right');
  assert.equal(series.options.autoscaleInfoProvider(), null);
  assert.equal(series.options.lastValueVisible, false);
  assert.equal(series.options.priceLineVisible, false);
  assert.equal(series.options.crosshairMarkerVisible, false);
  assert.equal(JSON.stringify(series.options.priceFormat), JSON.stringify({ type: 'price', precision: 3, minMove: 0.001 }));
}
assert.equal(JSON.stringify(env.added.map(series => series.order)), JSON.stringify([0, 1, 2]), 'underlay series are ordered below the candle series');
assert.equal(env.candleOrder(), 3);

result = env.api.sync({ chart: env.chart, candle: env.candle, segments, maConfig: [{ period: 5, color: '#abc123' }] });
assert.equal(result.seriesCount, 3);
assert.equal(env.added.length, 3, 'unchanged redraw reuses series instead of rebuilding them');

env.api.sync({ chart: env.chart, candle: env.candle, segments, maConfig: [{ period: 5, color: '#abc123' }], hiddenMa: new Set([5]) });
assert.equal(env.removed.length, 3, 'hidden MA removes its underlay strokes');
assert.equal(env.candleOrder(), 0);

const nextChart = createEnvironment();
env.api.sync({ chart: env.chart, candle: env.candle, segments: [{ id: 'draft', period: 5, display_points: [{ time: 1, value: 3 }, { time: 2, value: 4 }] }] });
env.api.sync({ chart: nextChart.chart, candle: nextChart.candle, segments: [{ id: 'draft', period: 5, display_points: [{ time: 1, value: 3 }, { time: 2, value: 4 }] }] });
assert.equal(env.removed.length, 4, 'switching charts releases all prior helper series');
assert.equal(nextChart.added.length, 1);
env.api.clear(nextChart.chart);
assert.equal(nextChart.removed.length, 1, 'clear removes helper series before chart teardown');
assert.equal(nextChart.candleOrder(), 0);

const bounded = createEnvironment();
const boundedPoints = [
  { time: 5, value: 5 },
  { time: 10, value: 10 },
  { time: 15, value: 15, gap_before: '0' },
  { time: 20, value: 20, gap_before: 'TRUE' },
  { time: 25, value: 25, gap_before: 'false' },
  { time: 30, value: 30, gap_before: '0' },
  { time: 35, value: 35 },
];
bounded.api.sync({
  chart: bounded.chart,
  candle: bounded.candle,
  segments: [{ id: 'bounded', period: 5, start_time: 10, end_time: 30, display_points: boundedPoints }],
  maConfig: [{ period: 5, color: '#abc123' }],
});
assert.equal(bounded.added.length, 2, 'positive string/numeric gaps split while false and zero do not');
assert.equal(JSON.stringify(bounded.added[0].data), JSON.stringify([{ time: 10, value: 10 }, { time: 15, value: 15 }]));
assert.equal(JSON.stringify(bounded.added[1].data), JSON.stringify([{ time: 20, value: 20 }, { time: 25, value: 25 }, { time: 30, value: 30 }]));
assert.equal(JSON.stringify(boundedPoints), JSON.stringify([
  { time: 5, value: 5 },
  { time: 10, value: 10 },
  { time: 15, value: 15, gap_before: '0' },
  { time: 20, value: 20, gap_before: 'TRUE' },
  { time: 25, value: 25, gap_before: 'false' },
  { time: 30, value: 30, gap_before: '0' },
  { time: 35, value: 35 },
]), 'range filtering and gap handling do not mutate stored display points');

console.log('ma-underlay tests passed');
