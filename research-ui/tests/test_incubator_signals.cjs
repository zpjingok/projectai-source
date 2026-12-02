const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const indexHtml = fs.readFileSync('research-ui/static/index.html', 'utf8');
const stylesCss = fs.readFileSync('research-ui/static/styles.css', 'utf8');
const serverPy = fs.readFileSync('research-ui/server.py', 'utf8');
const appJs = fs.readFileSync('research-ui/static/app.js', 'utf8');
const incJs = fs.readFileSync('research-ui/static/incubator-signals.js', 'utf8');

// 1. Static wiring checks
assert.match(indexHtml, /id="showIncubatorSignalsOnChart"[^>]*type="checkbox"[^>]*checked/, 'index.html exposes checked incubator toggle');
assert.match(indexHtml, /model-review\.js[\s\S]*incubator-signals\.js[\s\S]*favorites\.js/, 'incubator-signals.js loads after model-review.js and before favorites.js');
assert.match(serverPy, /"\/incubator-signals\.js"/, 'server whitelists /incubator-signals.js');
assert.match(serverPy, /"\/api\/incubator\/signals"/, 'server exposes /api/incubator/signals');

const mrStyleMatch = stylesCss.match(/\.annotation-layer \.mr-hist-card rect\s*\{[^}]+\}/);
const incStyleMatch = stylesCss.match(/\.annotation-layer \.inc-hist-card rect\s*\{[^}]+\}/);
assert.ok(mrStyleMatch && incStyleMatch, 'both shadow and incubator card styles exist');
assert.notEqual(mrStyleMatch[0], incStyleMatch[0], 'incubator card uses a distinct background/border color from formal shadow cards');
assert.match(incStyleMatch[0], /rgba\(99,\s*102,\s*241/, 'incubator card uses indigo tint');

assert.match(appJs, /function incubatorSignalsOverlay\(svg\)/);
assert.match(appJs, /function appendIncubatorSignalCards\(svg\)/);
assert.match(appJs, /data-inc-hist-card/);
assert.match(appJs, /\$\('showIncubatorSignalsOnChart'\)\?\.addEventListener\('change'/);
assert.match(appJs, /collectRects\(svg\.querySelectorAll\?\.\('\.mr-hist-card rect'\)\)/, 'incubator cards avoid formal shadow cards when stacking');

// 2. Sandbox behavior of incubator-signals.js
const els = {};
const mkClassList = () => {
  const set = new Set();
  return {
    set,
    toggle(name, force) {
      if (force === undefined) { if (set.has(name)) set.delete(name); else set.add(name); }
      else if (force) set.add(name);
      else set.delete(name);
    },
    contains: name => set.has(name),
  };
};
const el = id => els[id] || (els[id] = {
  id,
  value: '',
  checked: id === 'showIncubatorSignalsOnChart',
  children: [],
  classList: mkClassList(),
  listeners: {},
  replaceChildren(...nodes) { this.children = nodes; },
  addEventListener(type, fn) { this.listeners[type] = fn; },
});
el('showIncubatorSignalsOnChart');
el('incubatorStrategyFilter');
el('topbarIncubatorPicker');

const storage = new Map();
const payload = {
  schema: 'incubator_signals_index/v1',
  updated_at: '2026-11-21T12:00:00+08:00',
  strategies: [{ id: 'cand_ma', label: '预备A', start_date: '2026-11-21', exit_scheme: 'X-CH3_StepBE', timeframes: ['60m'], forward_closed: 1, forward_open: 0, forward_net_r: 1.5, forward_net_2t_r: 1.45 }],
  signals: [{
    id: 'inc:cand_ma:KQ.i@A:60m:1700000000:long',
    strategy_id: 'cand_ma',
    label: '预备A',
    start_date: '2026-11-21',
    symbol: 'KQ.i@A',
    micro_tf: '60m',
    direction: 'long',
    signal_time: 1700000000,
    trigger_dt: '2026-11-21 10:00',
    is_forward: true,
    note: '测试信号',
    entry: { time: 1700003600, price: 100.0, stop0: 98.0, risk: 2.0 },
    model: { status: 'closed', exit_time: 1700007200, exit_price: 103.0, reason: 'sl_normal', R: 1.5, net_2t_r: 1.45, bars_held: 2 },
    result: { status: 'closed', R: 1.5, net_2t_r: 1.45 },
  }],
};

let mockEtag = '"etag1"';
let redraws = 0, overlay = null, cleared = 0, bannerCleared = 0, fetchCalls = 0;
const ctx = {
  console, setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {}, AbortController, JSON,
  localStorage: {
    getItem: k => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
  },
  document: {
    readyState: 'complete',
    hidden: false,
    getElementById: el,
    addEventListener() {},
    createElement(tag) {
      return { tag, value: '', textContent: '', label: '', children: [], appendChild(c) { this.children.push(c); } };
    },
  },
  fetch: async (url, opts = {}) => {
    fetchCalls++;
    assert.equal(url, '/api/incubator/signals');
    if (opts.headers && opts.headers['If-None-Match'] === mockEtag) {
      return { ok: true, status: 304, headers: { get: () => mockEtag }, json: async () => null };
    }
    return { ok: true, status: 200, headers: { get: k => (k === 'ETag' ? mockEtag : null) }, json: async () => payload };
  },
  ModelReviewUI: {
    state: { on: false, inPlacePreview: true },
    onCardLeft() { bannerCleared++; this.state.inPlacePreview = false; },
  },
  ResearchUI: {
    isReady: () => true,
    redrawModelSignals: () => { redraws++; },
    modelReviewCard: () => overlay,
    showModelReviewOverlayInPlace: c => { overlay = { ...c, in_place: true }; return true; },
    clearModelReviewOverlayInPlace: () => { overlay = null; cleared++; return true; },
  },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(incJs, ctx);

(async () => {
  await new Promise(r => setTimeout(r, 10));
  assert.ok(fetchCalls >= 1, 'initial refresh runs');
  assert.ok(redraws >= 1, 'redrawModelSignals runs after initial load');
  assert.equal(ctx.IncubatorSignalsUI.getStrategies().length, 1);

  const hits = ctx.IncubatorSignalsUI.signalsFor('tianqin:KQ.i@A', '60m');
  assert.equal(hits.length, 1);
  assert.equal(hits[0].id, payload.signals[0].id);

  // 304 check
  const prevRedraws = redraws;
  await ctx.IncubatorSignalsUI.refresh({ silent: true });
  assert.equal(redraws, prevRedraws, '304 response skips redundant redraw');

  // Preview on chart & toggle off
  assert.equal(ctx.IncubatorSignalsUI.previewOnChart(hits[0].id), true);
  assert.equal(bannerCleared, 1, 'clears stale in-place model review banner');
  assert.equal(overlay.card_id, hits[0].id);
  assert.deepEqual(JSON.parse(JSON.stringify(overlay.strategies)), ['🧪 cand_ma']);

  assert.equal(ctx.IncubatorSignalsUI.previewOnChart(hits[0].id), true);
  assert.equal(cleared, 1, 'second click clears in-place overlay');
  assert.equal(overlay, null);

  // Toggle persistence
  el('showIncubatorSignalsOnChart').checked = false;
  el('showIncubatorSignalsOnChart').listeners.change();
  assert.equal(storage.get('research:show-incubator-signals'), '0');

  // Verify app.js overlay and card markup when toggle is on vs off
  const overlayFnMatch = appJs.match(/function incubatorSignalsOverlay\(svg\)\{[\s\S]*?\n(?=function appendIncubatorSignalCards)/);
  const cardFnMatch = appJs.match(/function appendIncubatorSignalCards\(svg\)\{[\s\S]*?\n(?=function installModelSignalCards)/);
  assert.ok(overlayFnMatch && cardFnMatch);

  const svg = {
    clientWidth: 800,
    clientHeight: 400,
    innerHTML: '',
    querySelectorAll: sel => sel.includes('.mr-hist-card') ? [{ getAttribute: k => ({ x: '367', y: '340', width: '66', height: '30' }[k]) }] : [],
    insertAdjacentHTML(_pos, html) { this.innerHTML += html; },
  };
  const renderCtx = {
    $: el,
    esc: v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
    timeLabel: t => '2026-11-21 10:00',
    coord: (t, p) => ({ x: 400, y: 200 }),
    candleBoxCoordinates: b => ({ x: 394, right: 406, y: 180, bottom: 220 }),
    currentChartSymbol: () => 'KQ.i@A',
    state: {
      chart: { timeScale: () => ({ width: () => 800, height: () => 30, timeToCoordinate: () => 400 }) },
      bars: [{ time: 1700000000, open: 99, high: 101, low: 98, close: 100 }],
      timeframe: '60m',
      scanEvidence: null,
      aestheticCapture: null,
      modelReviewCard: null,
    },
    window: { IncubatorSignalsUI: ctx.IncubatorSignalsUI },
  };
  vm.runInNewContext(overlayFnMatch[0] + '\n' + cardFnMatch[0], renderCtx);

  // Hidden when unchecked
  el('showIncubatorSignalsOnChart').checked = false;
  assert.equal(renderCtx.incubatorSignalsOverlay(svg), '');
  renderCtx.appendIncubatorSignalCards(svg);
  assert.equal(svg.innerHTML, '');

  // Visible when checked, stacking above mr-hist-card (y < 340)
  el('showIncubatorSignalsOnChart').checked = true;
  const ovHtml = renderCtx.incubatorSignalsOverlay(svg);
  assert.match(ovHtml, /class="inc-hist-signal"/);
  assert.match(ovHtml, /🧪多 \+1\.5R/);
  renderCtx.appendIncubatorSignalCards(svg);
  assert.match(svg.innerHTML, /class="inc-hist-card long"/);
  assert.match(svg.innerHTML, /🧪预备 <tspan class="inc-hist-dir">多<\/tspan>/);
  assert.match(svg.innerHTML, /\+1\.50R/);
  const yMatch = svg.innerHTML.match(/y="([0-9.]+)"/);
  assert.ok(yMatch && Number(yMatch[1]) < 340, 'incubator card stacks above formal shadow card without overlap');

  // Exit alert signal (EXIT_ALERT mode): previewOnChart + overlay + rose exit-alert card
  const exitSig = {
    id: 'inc:exit_ts_ma5_exhaust_v1:KQ.i@A:60m:1700003600:short',
    strategy_id: 'exit_ts_ma5_exhaust_v1',
    label: 'TS极陡MA5失速离场',
    signal_kind: 'exit_alert',
    start_date: '2026-11-21',
    symbol: 'KQ.i@A',
    micro_tf: '60m',
    direction: 'short',
    signal_time: 1700003600,
    trigger_dt: '2026-11-21 11:00',
    is_forward: true,
    note: 'T1_Reject · W1=4.5A PB=35% rv5=0.30',
    entry: { time: 1700003600, price: 99.0, stop0: 97.5, risk: 1.5 },
    model: { status: 'verified', exit_time: 1700003600, exit_price: 99.0, reason: 'T1_Reject', R: null, net_2t_r: null, bars_held: 5, post_rev_atr: 1.4, post_cont_atr: 0.2 },
    result: { status: 'verified', R: null, net_2t_r: null, post_rev_atr: 1.4, post_cont_atr: 0.2 },
  };
  payload.strategies = [
    { id: 'exit_ts_ma5_exhaust_v1', label: 'TS极陡MA5失速离场', signal_kind: 'exit_alert', start_date: '2026-11-21', exit_scheme: 'EXIT_ALERT', timeframes: ['60m'], forward_alerts: 1, forward_closed: 1, forward_open: 0, forward_net_r: 0, forward_net_2t_r: 0 },
  ];
  payload.signals = [exitSig];
  mockEtag = '"etag2"';
  await ctx.IncubatorSignalsUI.refresh({ silent: true });

  renderCtx.state.bars = [
    { time: 1700000000, open: 99, high: 101, low: 98, close: 100 },
    { time: 1700003600, open: 100, high: 102, low: 97.5, close: 99 },
  ];
  assert.equal(ctx.IncubatorSignalsUI.previewOnChart(exitSig.id), true);
  assert.equal(overlay.signal_kind, 'exit_alert');
  assert.equal(overlay.note, exitSig.note);
  assert.deepEqual(JSON.parse(JSON.stringify(overlay.strategies)), ['⚠️ exit_ts_ma5_exhaust_v1']);
  assert.equal(ctx.IncubatorSignalsUI.previewOnChart(exitSig.id), true);
  assert.equal(overlay, null);

  svg.innerHTML = '';
  const exitOvHtml = renderCtx.incubatorSignalsOverlay(svg);
  assert.match(exitOvHtml, /class="inc-hist-signal inc-exit-alert"/);
  assert.match(exitOvHtml, /⚠️平空 反\+1\.4A/);
  renderCtx.appendIncubatorSignalCards(svg);
  assert.match(svg.innerHTML, /class="inc-hist-card exit-alert short"/);
  assert.match(svg.innerHTML, /⚠️离场 <tspan class="inc-hist-dir">平空<\/tspan>/);
  assert.match(svg.innerHTML, /反\+1\.4A/);
  assert.match(appJs, /⚠️ 预备离场/);
  assert.match(appJs, /二波极值参考/);
  assert.match(stylesCss, /\.annotation-layer \.inc-hist-card\.exit-alert/);

  // 4. Multi-select strategy filter & pattern_box multi-strategy support
  assert.match(indexHtml, /id="incubatorFilterBtn"/, 'index.html exposes multi-select incubator filter button');
  assert.match(indexHtml, /id="incubatorFilterMenu"/, 'index.html exposes multi-select incubator filter menu');
  assert.doesNotMatch(indexHtml, /id="showGoodKOnChart"/, 'old showGoodKOnChart checkbox is replaced');
  assert.deepEqual(JSON.parse(JSON.stringify(ctx.IncubatorSignalsUI.inferHighlightMas({ strategy_id: 'cand_duckhead_f3_5_10_20_macro' }))), [5, 10, 20]);
  assert.deepEqual(JSON.parse(JSON.stringify(ctx.IncubatorSignalsUI.inferHighlightMas({ strategy_id: 'cand_duckhead_f3_v4_10_20_35' }))), [5, 10, 20, 35]);
  assert.deepEqual(JSON.parse(JSON.stringify(ctx.IncubatorSignalsUI.inferHighlightMas({ strategy_id: 'cand_duckhead_20_35_60' }))), [10, 20, 35, 60]);
  assert.deepEqual(JSON.parse(JSON.stringify(ctx.IncubatorSignalsUI.inferHighlightMas(exitSig))), [3, 5, 10, 20]);

  ctx.IncubatorSignalsUI.setStrategyFilter('other_strategy');
  assert.equal(ctx.IncubatorSignalsUI.signalsFor('KQ.i@A', '60m').length, 0, 'strategy filter hides non-matching strategies');
  ctx.IncubatorSignalsUI.setStrategyFilter('exit_ts_ma5_exhaust_v1');
  assert.equal(ctx.IncubatorSignalsUI.signalsFor('KQ.i@A', '60m').length, 1, 'strategy filter shows matching strategy');
  assert.equal(el('topbarIncubatorPicker').classList.contains('is-filtered'), true);

  // Multi-select array supports multiple strategies simultaneously
  ctx.IncubatorSignalsUI.setStrategyFilter(['other_strategy', 'exit_ts_ma5_exhaust_v1']);
  assert.equal(ctx.IncubatorSignalsUI.signalsFor('KQ.i@A', '60m').length, 1, 'multi-select shows signals matching any selected strategy');
  assert.deepEqual(JSON.parse(JSON.stringify(ctx.IncubatorSignalsUI.getSelectedStrategyIds())), ['other_strategy', 'exit_ts_ma5_exhaust_v1']);

  ctx.IncubatorSignalsUI.setStrategyFilter('');
  assert.equal(ctx.IncubatorSignalsUI.signalsFor('KQ.i@A', '60m').length, 1, 'clearing filter restores all strategies');
  assert.equal(ctx.IncubatorSignalsUI.getSelectedStrategyIds(), null);

  // '__none__' turns off chart toggle & returns empty
  ctx.IncubatorSignalsUI.setStrategyFilter('__none__', { persist: true, redraw: true, syncToggle: true });
  assert.equal(storage.get('research:incubator-strategy-filter'), '__none__');
  assert.equal(el('showIncubatorSignalsOnChart').checked, false, 'selecting __none__ turns off chart toggle');
  assert.equal(el('topbarIncubatorPicker').classList.contains('is-off'), true);
  assert.equal(ctx.IncubatorSignalsUI.signalsFor('KQ.i@A', '60m').length, 0);

  // Re-checking chart toggle when filter is '__none__' restores all strategies
  el('showIncubatorSignalsOnChart').checked = true;
  el('showIncubatorSignalsOnChart').listeners.change();
  assert.equal(ctx.IncubatorSignalsUI.getStrategyFilter(), '');

  // Selecting a non-K1 pattern_box strategy (or multi-selecting it) renders its box on the chart
  const fractalBoxSig = {
    id: 'inc:cand_goodk_fractal_v1:KQ.i@A:60m:1700000000:long',
    strategy_id: 'cand_goodk_fractal_v1',
    label: '好K识别·顶底分型',
    signal_kind: 'pattern_box',
    symbol: 'KQ.i@A',
    micro_tf: '60m',
    direction: 'long',
    signal_time: 1700000000,
    trigger_dt: '2026-11-21 10:00',
    box: { start_time: 1700000000, end_time: 1700003600, high: 102, low: 98, label: '底分型' },
  };
  payload.strategies = [
    { id: 'cand_goodk_single_k1_v1', label: '好K识别·单K(K1)', signal_kind: 'pattern_box' },
    { id: 'cand_goodk_fractal_v1', label: '好K识别·顶底分型', signal_kind: 'pattern_box' },
  ];
  payload.signals = [fractalBoxSig];
  mockEtag = '"etag3"';
  await ctx.IncubatorSignalsUI.refresh({ silent: true });
  assert.equal(renderCtx.incubatorSignalsOverlay(svg), '', 'when filter is all, non-K1 pattern_box stays hidden to avoid clutter');
  ctx.IncubatorSignalsUI.setStrategyFilter(['cand_goodk_single_k1_v1', 'cand_goodk_fractal_v1'], { syncToggle: true });
  assert.match(renderCtx.incubatorSignalsOverlay(svg), /class="inc-pattern-box long"[\s\S]*多·底分型/, 'multi-selecting fractal pattern_box renders its box');

  console.log('incubator signals frontend ok');
})().catch(err => { console.error(err); process.exit(1); });
