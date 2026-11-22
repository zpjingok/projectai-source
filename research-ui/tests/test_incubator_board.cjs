const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const indexHtml = fs.readFileSync('research-ui/static/index.html', 'utf8');
const serverPy = fs.readFileSync('research-ui/server.py', 'utf8');
const boardJs = fs.readFileSync('research-ui/static/incubator-board.js', 'utf8');
const dpJs = fs.readFileSync('research-ui/static/dynamic-pools.js', 'utf8');
const mrJs = fs.readFileSync('research-ui/static/model-review.js', 'utf8');

// 1. Static wiring checks
assert.match(indexHtml, /id="dynamicPoolsToggleBtn"[^>]*>[^<]*<\/button>\s*<button id="incubatorBoardToggleBtn"/, 'topbar places incubatorBoardToggleBtn right next to dynamicPoolsToggleBtn');
assert.match(indexHtml, /id="incubatorBoardPage"[^>]*hidden/, 'incubatorBoardPage section exists and starts hidden');
assert.match(indexHtml, /incubator-signals\.js[\s\S]*incubator-board\.js[\s\S]*favorites\.js/, 'incubator-board.js loads after incubator-signals.js');
assert.match(serverPy, /"\/incubator-board\.js"/, 'server whitelists /incubator-board.js');
assert.match(dpJs, /IncubatorBoardUI[\s\S]*?\.close/, 'dynamic-pools closes incubator board on open');
assert.match(mrJs, /IncubatorBoardUI[\s\S]*?\.close/, 'model-review closes incubator board on openLedgerPage');

// 2. Sandbox harness
const els = {};
const mkEl = id => (els[id] = {
  id,
  hidden: id === 'incubatorBoardPage',
  checked: false,
  innerHTML: '',
  attrs: {},
  classes: new Set(),
  listeners: {},
  classList: {
    add(c) { els[id].classes.add(c); },
    remove(c) { els[id].classes.delete(c); },
    toggle(c, on) { if (on) els[id].classes.add(c); else els[id].classes.delete(c); },
  },
  setAttribute(k, v) { this.attrs[k] = v; },
  addEventListener(type, fn) { this.listeners[type] = fn; },
  dispatchEvent() {},
});
['workspaceLayout', 'incubatorBoardPage', 'incubatorBoardToggleBtn', 'showIncubatorSignalsOnChart'].forEach(mkEl);

let dpClosed = 0;
let ledgerClosed = 0;
let previewId = null;
let jumpedTime = null;
let selectedContract = null;
let selectedTf = null;

const nowSec = 1795000000;
const samplePayload = {
  updated_at: '2026-11-22T02:00:00+08:00',
  strategies: [
    { id: 'cand_a', label: '预备A' },
    { id: 'cand_b', label: '预备B' },
  ],
  signals: [
    {
      id: 'sig1',
      strategy_id: 'cand_a',
      label: '预备A',
      symbol: 'KQ.i@SHFE.rb',
      contract_id: 'tianqin:KQ.i@SHFE.rb',
      name: '螺纹',
      micro_tf: '60m',
      direction: 'long',
      signal_kind: 'entry',
      signal_time: nowSec - 3600,
      trigger_dt: '2026-11-22 01:00',
      note: '顺势启动',
    },
    {
      id: 'sig2',
      strategy_id: 'cand_b',
      label: '预备B',
      symbol: 'KQ.i@DCE.p',
      contract_id: 'tianqin:KQ.i@DCE.p',
      name: '棕榈',
      micro_tf: '15m',
      direction: 'short',
      signal_kind: 'exit_alert',
      signal_time: nowSec - 2 * 86400,
      trigger_dt: '2026-11-20 01:00',
      note: '背离预警',
    },
    {
      id: 'sig3',
      strategy_id: 'cand_a',
      label: '预备A',
      symbol: 'KQ.i@SHFE.rb',
      contract_id: 'tianqin:KQ.i@SHFE.rb',
      name: '螺纹',
      micro_tf: '15m',
      direction: 'short',
      signal_kind: 'entry',
      signal_time: nowSec - 5 * 86400,
      trigger_dt: '2026-11-17 01:00',
      note: '较早空单',
    },
  ],
};

const ctx = {
  console, setTimeout, clearTimeout, JSON, Date, Event: function () {},
  document: {
    readyState: 'complete',
    getElementById: id => els[id] || null,
    addEventListener() {},
  },
  dispatchEvent() {},
  IncubatorSignalsUI: {
    state: { data: samplePayload, error: null },
    refresh: async () => samplePayload,
    previewOnChart: id => { previewId = id; return true; },
  },
  DynamicPoolsUI: {
    state: { open: true },
    close: () => { dpClosed++; ctx.DynamicPoolsUI.state.open = false; },
  },
  ModelReviewUI: {
    closeLedgerPage: () => { ledgerClosed++; },
  },
  ResearchUI: {
    currentContractId: () => selectedContract,
    currentTimeframe: () => selectedTf,
    selectContract: async c => { selectedContract = c; return true; },
    selectTimeframe: async tf => { selectedTf = tf; return true; },
    jumpChartToTime: ts => { jumpedTime = ts; },
  },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(boardJs, ctx);

(async () => {
  const { filterSignals, buildMatrix } = ctx.IncubatorBoardUI._test;

  // Filter checks
  assert.equal(filterSignals(samplePayload.signals, { strategy: 'cand_a' }, nowSec).length, 2);
  assert.equal(filterSignals(samplePayload.signals, { kind: 'exit_alert' }, nowSec).length, 1);
  assert.equal(filterSignals(samplePayload.signals, { direction: 'long' }, nowSec).length, 1);
  assert.equal(filterSignals(samplePayload.signals, { tf: '15m' }, nowSec).length, 2);
  assert.equal(filterSignals(samplePayload.signals, { windowDays: '1' }, nowSec).length, 1);
  assert.equal(filterSignals(samplePayload.signals, { query: '背离' }, nowSec).length, 1);

  // Matrix grouping & canonical TF ordering
  const mat = buildMatrix(samplePayload.signals);
  assert.deepEqual(Array.from(mat.timeframes), ['15m', '60m']);
  assert.equal(mat.rows.length, 2);
  assert.equal(mat.rows[0].symbol, 'KQ.i@SHFE.rb');
  assert.equal(mat.rows[0].cells.get('60m')[0].id, 'sig1');

  // Open & mutual exclusion
  ctx.IncubatorBoardUI.open();
  assert.equal(ctx.IncubatorBoardUI.isOpen(), true);
  assert.equal(dpClosed, 1);
  assert.equal(ledgerClosed, 1);
  assert.equal(els.workspaceLayout.hidden, true);
  assert.equal(els.incubatorBoardPage.hidden, false);
  assert.match(els.incubatorBoardPage.innerHTML, /inc-matrix-table/);
  assert.match(els.incubatorBoardPage.innerHTML, /预备A/);

  // Feed view render
  ctx.IncubatorBoardUI.state.view = 'feed';
  ctx.IncubatorBoardUI.render();
  assert.match(els.incubatorBoardPage.innerHTML, /inc-feed-table/);

  // Jump to chart closes board, checks toggle, switches contract/tf, jumps & previews
  const jumped = await ctx.IncubatorBoardUI.jumpToSignal(samplePayload.signals[0]);
  assert.equal(jumped, true);
  assert.equal(ctx.IncubatorBoardUI.isOpen(), false);
  assert.equal(els.workspaceLayout.hidden, false);
  assert.equal(els.showIncubatorSignalsOnChart.checked, true);
  assert.equal(selectedContract, 'tianqin:KQ.i@SHFE.rb');
  assert.equal(selectedTf, '60m');
  assert.equal(jumpedTime, samplePayload.signals[0].signal_time);
  assert.equal(previewId, 'sig1');

  console.log('ALL test_incubator_board checks PASSED');
})().catch(err => {
  console.error(err);
  process.exit(1);
});
