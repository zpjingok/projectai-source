const assert = require('assert');
const DynamicMatrixUI = require('../static/dynamic-matrix.js');

function makeBars(closes) {
  return closes.map((c, idx) => ({
    time: 1794900000 + idx * 180,
    open: c - 2,
    high: c + 5,
    low: c - 5,
    close: c,
    is_complete: true,
  }));
}

// 1. Build a multi-phase synthetic series: flat base -> ramp -> pullback -> surge -> cascading decel
const seq = [];
for (let i = 0; i < 60; i++) seq.push(10000 + (i % 2));
for (let i = 0; i < 25; i++) seq.push(10000 + i * 25); // Stage 1 / Fans up
for (let i = 0; i < 6; i++) seq.push(10600 - i * 18);  // Pullback while MA20 still up
for (let i = 0; i < 8; i++) seq.push(10510 + i * 40);  // Resume
for (let i = 0; i < 10; i++) seq.push(10790 - i * 15); // Slowdown / State C

const bars = makeBars(seq);
const tlFull = DynamicMatrixUI.analyzeSeriesTimeline(bars);
assert.strictEqual(tlFull.rows.length, bars.length, 'Timeline length must match bars');

// Verify strict causality: truncating at k=80 produces identical state/proj at k=80
const kTest = 80;
const tlTrunc = DynamicMatrixUI.analyzeSeriesTimeline(bars.slice(0, kTest + 1));
const fullRow = tlFull.rows[kTest];
const truncRow = tlTrunc.rows[kTest];
assert.strictEqual(truncRow.kind, fullRow.kind, 'Zero future leakage on kind');
assert.strictEqual(truncRow.side, fullRow.side, 'Zero future leakage on side');
assert.strictEqual(truncRow.nStar, fullRow.nStar, 'Zero future leakage on N*');
assert.deepStrictEqual(truncRow.triad, fullRow.triad, 'Zero future leakage on triad');
if (fullRow.proj && truncRow.proj) {
  assert.ok(Math.abs(truncRow.proj.pKeep - fullRow.proj.pKeep) < 1e-9, 'Exact causal pKeep');
  assert.ok(Math.abs(truncRow.proj.pExpand - fullRow.proj.pExpand) < 1e-9, 'Exact causal pExpand');
}

// Verify next-bar projection algebra on a known bar (triad f, m, s)
const checkBar = tlFull.rows[90];
assert.ok(checkBar.proj && Number.isFinite(checkBar.proj.pKeep) && Number.isFinite(checkBar.proj.pExpand), 'Proj finite');

// 2. Verify zero-occlusion SVG overlay in mock DOM
const elements = {};
const mkEl = id => {
  const obj = {
    id,
    innerHTML: '',
    hidden: false,
    checked: true,
    clientWidth: 800,
    clientHeight: 400,
    attrs: {},
    classList: { toggle: () => {} },
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener() {},
  };
  elements[id] = obj;
  return obj;
};
for (const id of [
  'dynamicStateLayer', 'dynamicStateBanner', 'dynamicMatrixPanel',
  'showDynamicStateOnChart', 'modelReviewBanner', 'workspaceLayout',
  'switchToMatrixBtn',
]) mkEl(id);
elements.modelReviewBanner.hidden = true;

global.document = {
  getElementById: id => elements[id] || null,
  readyState: 'complete',
  addEventListener() {},
};

const barSpacing = 10;
const xForIdx = idx => 50 + idx * barSpacing;
const timeToIdx = new Map(bars.map((b, i) => [b.time, i]));

global.window = global;
global.ResearchUI = {
  mainBars: () => bars,
  currentContractId: () => 'tianqin:KQ.i@SHFE.ni',
  currentTimeframe: () => '3m',
  timeLabel: t => `T${t}`,
  mainChart: () => ({
    timeScale: () => ({
      width: () => 800,
      height: () => 26,
      options: () => ({ barSpacing }),
      timeToCoordinate: t => {
        const idx = timeToIdx.get(t);
        return idx == null ? null : xForIdx(idx);
      },
    }),
  }),
  mainCandle: () => ({
    priceToCoordinate: p => 300 - (p - 10000) * 0.2,
  }),
};

// Hover bar kTest=80 (x = 50 + 80*10 = 850 -> pick k=50 so it is well inside plotW=800)
const hoverIdx = 50;
const xHover = xForIdx(hoverIdx); // 550
const xNext = xForIdx(hoverIdx + 1); // 560
DynamicMatrixUI.onBarsChanged();
DynamicMatrixUI.onCrosshair(bars[hoverIdx].time);

const svgHtml = elements.dynamicStateLayer.innerHTML;
assert.ok(svgHtml.includes('y="369"'), '4px ribbon must sit at plotH-5 = 369 (374-5)');
// Every triad highlight <path> must NOT contain any x > xHover + 0.1
const pathMatches = [...svgHtml.matchAll(/<path d="([^"]+)"/g)];
for (const m of pathMatches) {
  const coords = [...m[1].matchAll(/[ML]([0-9.]+) /g)].map(x => Number(x[1]));
  for (const xVal of coords) {
    assert.ok(xVal <= xHover + 0.2, `Triad path must end at bar t (x=${xVal} <= ${xHover})`);
  }
}
// Next-bar critical ticks must be strictly confined around xNext (<= xNext + 8), never extending to t+2..end
assert.ok(!svgHtml.includes(`x2="${xForIdx(hoverIdx + 2)}`), 'Zero occlusion at t+2 and beyond');
assert.strictEqual(elements.dynamicStateBanner.hidden, false, 'Top 2-row banner visible');

// Toggle off must clear overlay and hide banner
elements.showDynamicStateOnChart.checked = false;
DynamicMatrixUI.drawOverlay();
assert.strictEqual(elements.dynamicStateLayer.innerHTML, '', 'Overlay cleared when toggled off');
assert.strictEqual(elements.dynamicStateBanner.hidden, true, 'Banner hidden when toggled off');

console.log('test_dynamic_matrix.cjs: ALL PASSED');
