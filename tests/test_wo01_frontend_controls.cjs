// WO-01 frontend verification: active_ma_periods, full scoring span via ResearchUI.mainChart(),
// fixed rank order (#01..#K), future_visible async race safety, clear semantics, and error alerts.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const mrSrc = fs.readFileSync('research-ui/static/model-review.js', 'utf8');
const appSrc = fs.readFileSync('research-ui/static/app.js', 'utf8');

// 1. Static check: model-review.js must NOT touch __ruleMatchTest; uses official ResearchUI.mainChart().
assert.doesNotMatch(mrSrc, /__ruleMatchTest/, 'model-review.js must not rely on test-only __ruleMatchTest');
assert.match(mrSrc, /ResearchUI\?\.mainChart\?\.\(\)/, 'model-review.js uses official ResearchUI.mainChart()');
assert.match(appSrc, /card\.event\?\.active_ma_periods/, 'app.js restricts activeMaConfig to card.event.active_ma_periods');
assert.match(appSrc, /card\.event\?\.scoring_window_start_ts/, 'app.js frames scoring_window_start_ts in loadModelReviewCard');

// 2. Runtime VM test on model-review.js with a research queue.
const els = {};
const el = id => els[id] || (els[id] = {
  id, innerHTML: '', hidden: true, value: '', textContent: '', listeners: {}, attrs: {},
  classList: { set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, toggle(c, on) { on ? this.set.add(c) : this.set.delete(c); } },
  setAttribute(k, v) { this.attrs[k] = v; }, addEventListener(type, fn) { this.listeners[type] = fn; },
  querySelector: () => null, querySelectorAll: () => [],
});

const times = Array.from({ length: 140 }, (_, i) => 1700000000 + i * 1800);
const rqCards = [
  { id: 'c2', rank_index: 2, signal_time: times[115], symbol: 'SHFE.ao2501', name: 'SHFE.ao2501', micro_tf: '30m', direction: 'long', pairs: [{ macro_tf: '30m' }], status: 'todo' },
  { id: 'c1', rank_index: 1, signal_time: times[100], symbol: 'SHFE.br2501', name: 'SHFE.br2501', micro_tf: '30m', direction: 'long', pairs: [{ macro_tf: '30m' }], status: 'todo' },
];
const fullCard = (id, j = null, bridgeSync = { ok: true }) => ({
  card_id: id, queue_id: 'wo01_q', revealed: true, bridge_sync: bridgeSync,
  event: {
    id, rank_index: id === 'c1' ? 1 : 2, symbol: id === 'c1' ? 'SHFE.br2501' : 'SHFE.ao2501',
    name: id === 'c1' ? 'SHFE.br2501' : 'SHFE.ao2501', micro_tf: '30m', direction: 'long',
    signal_time: times[100], scoring_window_start_ts: times[10], scoring_span_bars: 91,
    active_ma_periods: [20, 35, 50, 60], pairs: [{ macro_tf: '30m' }],
  },
  micro: { tf: '30m', trigger_time: times[100] },
  datasets: { micro: { dataset_id: 'ds_' + id, bars: times.map(t => ({ time: t, open: 10, high: 11, low: 9, close: 10.5 })) }, macros: [] },
  macros: [], judgment: j, entry: { time: times[100], price: 10.5, stop0: 9.5, risk: 1 }, model: null,
});

const visibleRanges = [];
const loads = [];
const posts = [];
let loadGate = null;
let loadShouldFail = false;
let cardFetchShouldError = false;
let nextBridgeSync = { ok: true };

const ctx = {
  console, setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {}, AbortController, JSON,
  requestAnimationFrame: fn => setTimeout(fn, 0),
  navigator: { clipboard: { writeText: async () => {} } },
  document: {
    readyState: 'complete', activeElement: null, getElementById: el,
    body: { classList: { toggle() {} } }, addEventListener() {}, querySelector: () => null,
  },
  localStorage: { getItem: () => null, setItem() {} },
  fetch: async (url, opts = {}) => {
    if (url === '/api/research-queues') return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ queues: [{ id: 'wo01_q', title: 'WO-01 Queue', count: 2 }] }) };
    if (url === '/api/research-queues/wo01_q') return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ queue_id: 'wo01_q', cards: rqCards }) };
    if (url === '/api/model-review/cards') return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ cards: [] }) };
    if (url === '/api/live-monitor/ledger') return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ rows: [] }) };
    if (url === '/api/live-monitor/shadow-ledgers') return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ scopes: {}, review_memberships: {} }) };
    if (url.endsWith('/judgment')) {
      const body = JSON.parse(opts.body);
      posts.push(body);
      return { ok: true, status: 200, headers: { get: () => null }, json: async () => fullCard('c1', body, nextBridgeSync) };
    }
    if (cardFetchShouldError) {
      return { ok: false, status: 400, headers: { get: () => null }, json: async () => ({ error: 'AnchorTimestampNotFoundError: SHFE.br2501 30m missing' }) };
    }
    const id = decodeURIComponent(url.split('/').pop());
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => fullCard(id) };
  },
  MacroChartUI: { create: () => true, setData: () => true, destroy() {} },
  ResearchUI: {
    confirmLiveMonitorChange: () => true,
    mainChart: () => ({ timeScale: () => ({ setVisibleRange: r => visibleRanges.push(r) }) }),
    loadModelReviewCard: async (card, ds, opts) => {
      if (loadGate) await loadGate;
      loads.push({ id: card.card_id, bars: ds.bars.length, lastTime: ds.bars.at(-1).time, opts });
      return !loadShouldFail;
    },
    modelReviewDraft: () => ({ pens: [] }),
    draftHasAnnotations: () => false,
    setModelReviewMine: () => true,
    redrawModelSignals: () => {},
    exitModelReviewCard: async () => true,
  },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(mrSrc, ctx);
const ui = ctx.ModelReviewUI;

(async () => {
  await new Promise(r => setTimeout(r, 10));
  await ui.enter(null, { queueOnly: true });
  // Switch to research queue wo01_q
  el('modelReviewQueue').listeners.change({ target: { closest: s => s === '[data-mr-queue]' ? { value: 'wo01_q' } : null } });
  await new Promise(r => setTimeout(r, 20));

  // Fixed rank order: c1 (#01) before c2 (#02) even though c2 has later signal_time!
  assert.deepEqual(ui.visible().map(c => c.id), ['c1', 'c2'], 'research queue preserves fixed rank_index order');
  assert.match(el('modelReviewQueue').innerHTML, /#01[\s\S]*#02/, 'queue renders #01 then #02');

  // AnchorTimestampNotFoundError alert displays even before any card is open.
  cardFetchShouldError = true;
  el('modelReviewQueue').listeners.click({ target: { closest: s => s === '[data-mr-card]' ? { dataset: { mrCard: 'c1' } } : null } });
  await new Promise(r => setTimeout(r, 20));
  assert.equal(el('modelReviewBanner').hidden, false, 'error banner stays visible when first card fails');
  assert.match(el('modelReviewBanner').innerHTML, /AnchorTimestampNotFoundError/, 'exact anchor error rendered');
  cardFetchShouldError = false;

  // Open c1 cleanly and verify full scoring range is passed via ResearchUI.mainChart().
  el('modelReviewQueue').listeners.click({ target: { closest: s => s === '[data-mr-card]' ? { dataset: { mrCard: 'c1' } } : null } });
  await new Promise(r => setTimeout(r, 30));
  assert.equal(ui.state.curId, 'c1');
  assert.equal(ui.state.renderedFutureVisible, true);
  assert.deepEqual(JSON.parse(JSON.stringify(visibleRanges.at(-1))), { from: times[10], to: times[139] });
  assert.match(el('modelReviewBanner').innerHTML, /#01 · SHFE\.br2501/);

  // Async toggle-future race: while reload is in flight, saving MUST be blocked;
  // after reload resolves, renderedFutureVisible flips to false and visible range ends at trigger_time.
  let releaseLoad;
  loadGate = new Promise(r => { releaseLoad = r; });
  el('modelReviewBanner').listeners.click({ target: { closest: s => s === '[data-mr-act]' ? { dataset: { mrAct: 'toggle-future' } } : null } });
  assert.equal(ui.state.togglingFuture, true);
  // Attempt to click MATCH while toggle reload is still in flight -> must NOT post!
  el('modelReviewBanner').listeners.click({ target: { closest: s => s === '[data-mr-rate]' ? { dataset: { mrRate: 'shape_label', mrValue: 'MATCH' } } : null } });
  await new Promise(r => setTimeout(r, 10));
  assert.equal(posts.length, 0, 'rating click during in-flight future toggle does not submit stale future_visible');
  releaseLoad(); loadGate = null;
  await new Promise(r => setTimeout(r, 30));
  assert.equal(ui.state.togglingFuture, false);
  assert.equal(ui.state.renderedFutureVisible, false);
  assert.equal(loads.at(-1).bars, 101, 'future bars clipped at trigger_time');
  assert.equal(loads.at(-1).opts.keepDraft, true, 'toggling future preserves unsaved draft');
  assert.deepEqual(JSON.parse(JSON.stringify(visibleRanges.at(-1))), { from: times[10], to: times[100] });

  // Failed toggle reload keeps renderedFutureVisible=false (does NOT lie about displayed state).
  loadShouldFail = true;
  el('modelReviewBanner').listeners.click({ target: { closest: s => s === '[data-mr-act]' ? { dataset: { mrAct: 'toggle-future' } } : null } });
  await new Promise(r => setTimeout(r, 30));
  assert.equal(ui.state.renderedFutureVisible, false);
  assert.equal(ui.state.futureVisible, false);
  loadShouldFail = false;

  // Now rate MATCH with bridge_sync={ok:false}: card updates, future_visible=false recorded, warning toasted (no retry loop).
  nextBridgeSync = { ok: false, error: 'ledger locked' };
  el('modelReviewBanner').listeners.click({ target: { closest: s => s === '[data-mr-rate]' ? { dataset: { mrRate: 'shape_label', mrValue: 'MATCH' } } : null } });
  await new Promise(r => setTimeout(r, 20));
  assert.equal(posts.length, 1);
  assert.equal(posts[0].shape_label, 'MATCH');
  assert.equal(posts[0].future_visible, false);
  assert.equal(ui.state.card.judgment.shape_label, 'MATCH');
  assert.match(el('toast').textContent, /双账本同步失败/);

  // 3. Direct runtime check of app.js loadModelReviewCard & exitModelReviewCard:
  //    active_ma_periods restricts activeMaConfig + clears hiddenMa, frames full scoring span, and restores on exit.
  const lmStart = appSrc.indexOf('async function loadModelReviewCard(');
  const lmEnd = appSrc.indexOf('\nfunction showModelReviewOverlayInPlace(', lmStart);
  const emStart = appSrc.indexOf('function exitModelReviewCard(');
  const emEnd = appSrc.indexOf('\nfunction clearActiveLiveSignal(', emStart);
  const MAS = [3, 5, 10, 20, 35, 50, 60, 120].map(p => ({ period: p, color: '#000', width: 1.5 }));
  const logicalRanges = [];
  let legendCalls = 0;
  const appState = {
    contracts: [], strategies: [], strategy: null, activeMaConfig: MAS, hiddenMa: new Set([35]),
    chart: { timeScale: () => ({ setVisibleLogicalRange: r => logicalRanges.push(r), getVisibleLogicalRange: () => null }) },
    bars: [], rightPane: 'current', draft: {}, dirty: false,
  };
  const appHarness = new Function(
    'state', 'MAS', '$', 'invalidateReviewCaptureSession', 'clearScanEvidence', 'normalizeTimeframe',
    'syncLiveRefreshToggle', 'captureChartDensity', 'emptyDraft', 'modelReviewPrefill', 'clearMaSegmentUndo',
    'syncFormFromDraft', 'setRightPane', 'renderTimeframes', 'renderLegend', 'renderChart', 'renderPeriodStatus',
    'refreshSavedAnnotations', 'renderMaSegmentTools', 'renderQuickDrawingTools', 'requestAnimationFrame',
    'jumpChartToTime', 'drawAnnotations', 'drawMALayer', 'selectContract', 'window',
    appSrc.slice(lmStart, lmEnd) + '\n' + appSrc.slice(emStart, emEnd) + '\nreturn { loadModelReviewCard, exitModelReviewCard };'
  )(
    appState, MAS, () => null, () => true, () => {}, tf => tf,
    () => {}, () => null, () => ({}), () => ({}), () => {},
    () => {}, () => {}, () => {}, () => { legendCalls++; }, () => {}, () => {},
    () => Promise.resolve(), () => {}, () => {}, fn => fn(),
    () => { logicalRanges.push('JUMP_FALLBACK'); }, () => {}, () => {}, () => true, {}
  );
  const card = fullCard('c1');
  await appHarness.loadModelReviewCard(card, card.datasets.micro, { keepRightPane: true });
  assert.deepEqual(appState.activeMaConfig.map(m => m.period), [20, 35, 50, 60], 'only active_ma_periods rendered');
  assert.equal(appState.hiddenMa.size, 0, 'user hiddenMa temporarily cleared so active MAs are never hidden');
  assert.ok(legendCalls >= 1, 'legend re-rendered for active_ma_periods');
  assert.deepEqual(logicalRanges.at(-1), { from: 8, to: 139 }, 'full scoring span framed instead of jumpChartToTime truncation');
  appHarness.exitModelReviewCard({ restoreChart: false });
  assert.deepEqual(appState.activeMaConfig.map(m => m.period), MAS.map(m => m.period), 'MAS restored on exit');
  assert.deepEqual([...appState.hiddenMa], [35], 'user hiddenMa restored on exit');

  console.log('wo01 frontend controls ok');
})().catch(err => { console.error(err); process.exit(1); });
