const assert = require('assert');
const D = require('../static/dynamic-matrix.js');
const bars = Array.from({length: 2100}, (_, i) => {
  const close = 1000 + i * 0.2 + Math.sin(i / 7) * 30;
  return {time: 1700000000 + i * 60, open: close - 1, high: close + 3, low: close - 4, close, gap_before: i === 400};
});
const expected = D.analyzeSeriesTimeline(bars);
const generator = D.analyzeSeriesTimelineV4Chunked(bars);
let step, yields = 0;
do { step = generator.next(); if (!step.done) yields++; } while (!step.done);
assert.ok(yields > 100);
assert.deepStrictEqual(step.value, expected, 'chunked result must preserve every field and map entry');
const visible = {getVisibleRange: () => ({from: bars[35].time, to: bars[60].time})};
assert.deepStrictEqual(D.visibleIndexBounds(visible, bars), [33, 63]);
assert.deepStrictEqual(D.visibleIndexBounds({}, bars), [0, bars.length]);
assert.deepStrictEqual(D.visibleIndexBounds({getVisibleRange: () => ({from: {}, to: {}})}, bars), [0, bars.length]);

const svg = {innerHTML: '', clientWidth: 800, clientHeight: 400, setAttribute() {}};
const check = {checked: true};
const nodes = {dynamicStateLayer: svg, showDynamicStateOnChart: check};
global.document = {getElementById: id => nodes[id] || null};
let currentBars = bars, queue = [], now = 0;
const oldTimeout = global.setTimeout, oldRAF = global.requestAnimationFrame, oldPerf = global.performance;
global.setTimeout = f => {queue.push(f); return queue.length;};
global.requestAnimationFrame = f => {queue.push(f); return queue.length;};
global.performance = {now: () => (now += 10)};
global.ResearchUI = {
  mainBars: () => currentBars, currentContractId: () => 'test', currentTimeframe: () => '1m',
  mainChart: () => ({timeScale: () => ({width: () => 800, height: () => 20, options: () => ({barSpacing: 6}), timeToCoordinate: () => null})}),
  mainCandle: () => ({priceToCoordinate: () => null}), syncMAUnderlay() {},
};
const runOne = () => { assert.ok(queue.length); queue.shift()(); };
const drain = () => { let n = 0; while (queue.length && n++ < 5000) runOne(); assert.ok(n < 5000); };
D.onBarsChanged();
assert.strictEqual(D.getState().cachedTimeline, null, 'no full analysis during initial render');
runOne(); runOne(); runOne(); // frames and first chunk
const replacement = bars.map(b => ({...b}));
currentBars = replacement;
D.drawOverlay();
drain();
assert.strictEqual(D.getState().cachedTimeline.bars, replacement, 'old array cannot publish');
assert.deepStrictEqual(D.getState().cachedTimeline.rows, expected.rows);
D.onBarsChanged();
runOne(); runOne(); runOne();
replacement[replacement.length - 1].close += 5;
D.drawOverlay();
drain();
assert.strictEqual(D.getState().cachedTimeline.rows.at(-1).close, Math.round(replacement.at(-1).close * 1e4) / 1e4, 'same-count tail update cancels old job');
D.onBarsChanged();
runOne(); runOne(); runOne();
check.checked = false;
D.drawOverlay();
drain();
assert.strictEqual(D.getState().cachedTimeline, null, 'disabled overlay cancels pending work');
assert.strictEqual(svg.innerHTML, '');
// Empty data cancels a queued job even if the chart no longer calls onBarsChanged.
check.checked = true;
currentBars = bars;
D.onBarsChanged();
runOne(); runOne(); runOne();
currentBars = [];
drain();
assert.strictEqual(D.getState().cachedTimeline, null, 'empty selection cannot publish old bars');
// A version change invalidates an in-flight V4 job.
currentBars = bars;
D.onBarsChanged();
runOne(); runOne(); runOne();
D.getState().matrixVersion = 'v3';
D.drawOverlay();
const v3 = D.getState().cachedTimeline;
drain();
assert.strictEqual(D.getState().cachedTimeline, v3, 'V4 job cannot overwrite changed version');
D.getState().matrixVersion = 'v4';
// The bounded draw must produce the exact same SVG, including pill ordering and lanes.
check.checked = true;
currentBars = bars.slice(0, 300);
let bounded = false;
const start = 100, end = 180;
global.ResearchUI.mainChart = () => ({timeScale: () => ({
  width: () => 800, height: () => 20, options: () => ({barSpacing: 10}),
  getVisibleRange: () => bounded ? {from: currentBars[start].time, to: currentBars[end].time} : null,
  timeToCoordinate: t => ((t - currentBars[start].time) / 60) * 10,
})});
D.onBarsChanged();
const oldSvg = svg.innerHTML;
bounded = true;
D.drawOverlay();
assert.strictEqual(svg.innerHTML, oldSvg, 'visible-range draw matches full scan');
global.setTimeout = oldTimeout; global.requestAnimationFrame = oldRAF; global.performance = oldPerf;
console.log('test_dynamic_matrix_chunked.cjs: ALL PASSED');
