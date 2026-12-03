const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('research-ui/static/model-review.js', 'utf8');
const app = fs.readFileSync('research-ui/static/app.js', 'utf8');
const index = fs.readFileSync('research-ui/static/index.html', 'utf8');
const server = fs.readFileSync('research-ui/server.py', 'utf8');

// Wiring: entry button, panels, script, server whitelist and app.js hooks.
assert.match(index, /id="modelReviewToggleBtn"/, 'topbar has the 模型复盘 entry');
assert.match(index, /id="switchToSignalsBtn"/, 'contracts header has 信号列表 switch');
assert.match(index, /id="modelReviewQueue"/); assert.match(index, /id="modelReviewBanner"/);
assert.match(index, /live-monitor\.js(\?v=[^"]+)?"><\/script><script src="macro-chart\.js(\?v=[^"]+)?"><\/script><script src="model-review\.js/, 'macro-chart.js then model-review.js load after live-monitor.js');
assert.match(server, /"\/model-review\.js"/, 'server whitelists /model-review.js');
assert.match(app, /function liveRefreshBlocked\(\)\{return Boolean\(\(state\.modelReviewCard&&!state\.modelReviewCard\.in_place\)\|\|/, 'live refresh never replaces a frozen card, but allows in-place chart preview');
assert.match(app, /if\(state\.modelReviewCard\)return window\.ModelReviewUI\?\.fileFromWorkbench\?\.\(\)\?\?false;/, 'S inside the mode saves note/ratings');
assert.match(app, /if\(window\.ModelReviewUI\?\.previewOnChart\)void window\.ModelReviewUI\.previewOnChart\(card\.dataset\.mrHistCard\);else void window\.ModelReviewUI\?\.enter\?\.\(card\.dataset\.mrHistCard\);/, 'clicking on-chart signal tag previews entry/stop/exit lines in place');
{
  const exported = app.slice(app.indexOf('window.ResearchUI={'), app.indexOf('window.ResearchUI={') + 1400);
  for (const name of ['modelReviewOverlay', 'loadModelReviewCard', 'showModelReviewOverlayInPlace', 'clearModelReviewOverlayInPlace', 'exitModelReviewCard', 'mainChart:', 'mainCandle:', 'mainBars:', 'modelReviewDraft:', 'timeLabel', 'currentTimeframe', 'currentContractId'])
    assert.ok(exported.includes(name), name + ' is exported on window.ResearchUI');
}
assert.match(app, /out\+=modelReviewOverlay\(svg\);if\(out\)svg\.insertAdjacentHTML/, 'the overlay is drawn on the annotation layer');
for (const cls of ['mr-stop-line', 'live-signal-entry-line', 'live-signal-exit-line']) assert.ok(app.includes(cls), cls + ' is drawn');
assert.match(app, /state\.initialized=true;\}catch\(e\)\{state\.initialized=true;/, 'start-up marks the workbench ready');
assert.match(source, /async function waitReady\(\)/, 'Model Review waits for the workbench to finish starting');
assert.match(source, /\^#model-review\(\?:\\\/\(\[A-Za-z0-9_\]\+\)\)\?\$/, '#model-review/<card id> deep link');

// Fake DOM + fetch + ResearchUI.
const els = {};
const el = id => els[id] || (els[id] = { id, innerHTML: '', hidden: true, value: '', listeners: {}, attrs: {},
  classList: { set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, toggle(c, on) { on ? this.set.add(c) : this.set.delete(c); } },
  setAttribute(k, v) { this.attrs[k] = v; }, addEventListener(type, fn) { this.listeners[type] = fn; } });

const cards = [
  {
    id: 'live_A_10m_1700000000_short', signal_time: 1700000000, source: 'live',
    symbol: 'KQ.i@A', name: '甲加权指数', micro_tf: '10m', direction: 'short', trigger_dt: '2026-11-06 10:00',
    pairs: [{ macro_tf: '60m', signal_id: 'SIG-A60' }, { macro_tf: '120m', signal_id: 'SIG-A120' }],
    strategies: ['P-G10m_Char1v2_R2', 'P-G10m_StepBE_W25'], strategy_tag: 'P-G10m_Char1v2_R2',
    entry: { time: 1700000000, price: 100, stop0: 101, risk: 1 },
    result: { status: 'closed', R: 1.2, reason: 'mfe_decel_exit', pct: 1.2, entry: 100, stop0: 101, risk: 1, exit_time: 1700000600, exit_price: 98.8, bars_held: 2 },
    status: 'todo', label: null,
  },
  {
    id: 'live_B_5m_1700000300_long', signal_time: 1700000300, source: 'live',
    symbol: 'KQ.i@B', name: '乙加权指数', micro_tf: '5m', direction: 'long', trigger_dt: '2026-11-05 09:00',
    pairs: [{ macro_tf: '30m' }],
    strategies: ['WTA-E0_ZC3T_Slope'], strategy_tag: 'WTA-E0_ZC3T_Slope',
    entry: { time: 1700000300, price: 50, stop0: 49, risk: 1 },
    result: null,
    status: 'todo', label: null,
  },
];

const detail = (id, judged) => {
  const row = cards.find(c => c.id === id) || cards[0];
  return {
    card_id: id, revealed: true,
    strategies: row.strategies || ['Run48_Base'],
    event: { ...row, contract_id: 'tianqin:' + id },
    micro: { tf: row.micro_tf || '10m', trigger_time: row.signal_time },
    remark: { rows: [[1, 2, 11, 1.5, 'mfe_decel_exit', 9, 1, false]] },
    macros: [{ tf: '60m', dataset_id: 'tianqin_live_chart:m60', last_closed_time: 1699996400 }],
    datasets: { micro: { dataset_id: 'tianqin_live_chart:abc', bars: [{ time: 1 }, { time: 2 }] }, macros: [{ dataset_id: 'tianqin_live_chart:m60', bars: [{ time: 1 }, { time: 2 }] }] },
    judgment: judged ? { label: 'question', timing: 'pre_exit', reasons: [], note: '测试疑问备注', entry_rating: 'good', exit_rating: 'not_sure' } : null,
    entry: row.entry || { time: row.signal_time, price: 10, stop0: 11, risk: 1 },
    model: row.result ? { source: 'ledger', ...row.result } : { source: 'resim', status: 'closed', R: -1, reason: 'sl_normal', entry: 10, stop0: 11, risk: 1, exit_time: row.signal_time + 600, exit_price: 9, bars_held: 2 },
  };
};

const calls = [], loads = [], inPlaceOverlays = [], copiedTexts = [];
let currentDraft = { pens: [] }, overlayCleared = 0, currentOverlay = null;
const ctx = {
  console, setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {}, AbortController, JSON,
  navigator: { clipboard: { writeText: async txt => { copiedTexts.push(txt); } } },
  document: {
    readyState: 'complete',
    activeElement: null,
    getElementById: el,
    body: { classList: { toggle() {} } },
    addEventListener() {},
    querySelector: () => null,
  },
  localStorage: { getItem: () => null, setItem() {} },
  fetch: async (url, opts = {}) => {
    calls.push({ url, method: opts.method || 'GET', body: opts.body });
    let body;
    if (url === '/api/model-review/cards') body = { cards };
    else if (url === '/api/live-monitor/ledger') body = { rows: [{ signal_id: 'SIG-A120', direction: 'short', status: 'closed', entry_price: 100, exit_price: 99, last_price: 99, ret_r: 1.2, exit_reason: 'mfe_decel_exit' }] };
    else if (url === '/api/live-monitor/shadow-ledgers') body = { scopes: {}, review_memberships: {} };
    else if (url.endsWith('/judgment')) body = detail(decodeURIComponent(url.split('/')[4]), true);
    else body = detail(decodeURIComponent(url.split('/').pop()), false);
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => body };
  },
  MacroChartUI: { create: () => true, setData: () => true, destroy() {} },
  ResearchUI: {
    confirmLiveMonitorChange: () => true,
    loadModelReviewCard: async (card, ds, opts) => { loads.push({ card: card.card_id, ds: ds.dataset_id, bars: ds.bars.length, opts }); currentDraft = opts.draft || { pens: [] }; return true; },
    showModelReviewOverlayInPlace: card => { currentOverlay = card; inPlaceOverlays.push(card.card_id); return true; },
    clearModelReviewOverlayInPlace: () => { currentOverlay = null; overlayCleared++; return true; },
    modelReviewCard: () => currentOverlay,
    modelReviewDraft: () => currentDraft,
    draftHasAnnotations: () => false,
    setModelReviewMine: () => true,
    redrawModelSignals: () => {},
    currentContractId: () => 'tianqin:KQ.i@A',
    currentTimeframe: () => '10m',
    normalizeTimeframe: tf => tf,
    exitModelReviewCard: async () => { loads.push({ exit: true }); return true; },
  },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(source, ctx);
const ui = ctx.ModelReviewUI;

(async () => {
  await new Promise(r => setTimeout(r, 0));
  assert.equal(el('modelReviewBadge').textContent, '2', 'badge counts events still to judge');

  // Top entry opens the ledger without entering signal review or loading a chart.
  const initialLoads = loads.length;
  el('modelReviewToggleBtn').listeners.click();
  await new Promise(r => setTimeout(r, 0));
  assert.equal(ui.state.ledgerPage, true);
  assert.equal(ui.state.on, false);
  assert.equal(loads.length, initialLoads);
  assert.equal(el('modelReviewToggleBtn').attrs['aria-pressed'], 'true');
  ui.onKey({key:'Escape', preventDefault(){}, stopImmediatePropagation(){}});
  assert.equal(ui.state.ledgerPage, false);
  assert.equal(el('modelReviewToggleBtn').attrs['aria-pressed'], 'false');

  // 1. In-place preview directly from normal market chart (no mode switch, no bar replacement!)
  const loadsBeforeInPlace = loads.length;
  assert.equal(await ui.previewOnChart(cards[0].id), true, 'previewOnChart draws entry/stop/exit lines in place');
  assert.equal(ui.state.on, false, 'in-place preview stays on normal market chart mode');
  assert.equal(loads.length, loadsBeforeInPlace, 'in-place preview does not replace chart bars via loadModelReviewCard');
  assert.deepEqual(inPlaceOverlays, [cards[0].id]);
  assert.equal(el('modelReviewBanner').hidden, false, 'banner appears above chart with signal info and note box');
  assert.match(el('modelReviewBanner').innerHTML, /P-G10m_Char1v2_R2[\s\S]*P-G10m_StepBE_W25/, 'banner shows all matched strategies');
  assert.match(el('modelReviewBanner').innerHTML, /入 <b>100<\/b> · 止损 101/, 'banner shows entry and stop loss');
  assert.doesNotMatch(el('modelReviewBanner').innerHTML, /三档齿轮|非鼓包/, 'no noisy gear/warning tags');
  assert.match(el('modelReviewBanner').innerHTML, /class="mr-banner-info" role="button" tabindex="0" data-mr-act="copy-id"/);
  assert.match(el('modelReviewBanner').innerHTML, /<div class="mr-banner-nav"><\/div>/, 'banner navigation leaves only the separately inserted favorite star');
  el('modelReviewBanner').listeners.click({ target: { closest: s => s === '[data-mr-act]' ? { dataset: { mrAct: 'copy-id' } } : null } });
  await new Promise(r => setTimeout(r, 0));
  assert.equal(copiedTexts.at(-1), '信号卡片：live/' + cards[0].id, 'clicking signal summary copies a short unique locator');
  // Toggle off by clicking the same in-place card again
  assert.equal(await ui.previewOnChart(cards[0].id), true);
  assert.equal(overlayCleared, 1, 'second click toggles in-place overlay off without reloading contract');
  assert.equal(el('modelReviewBanner').hidden, true);
  assert.equal(loads.length, loadsBeforeInPlace);

  // 2. Enter left signal queue mode
  await ui.enter();
  assert.equal(el('modelReviewQueue').hidden, false, 'queue shows in signal list mode');
  assert.equal(el('modelReviewSide').hidden, true, 'old duplicate right side panel stays retired/hidden');
  assert.equal(el('modelReviewMacro').hidden, true, 'old macro subchart stays hidden');
  assert.equal(el('modelReviewGates').hidden, true, 'old SVG gate blocks stay hidden');
  assert.equal(el('workspaceLayout').classList.set.has('model-review-mode'), true);
  assert.equal(loads[0].card, cards[0].id, 'entering queue opens newest signal');
  assert.match(el('modelReviewQueue').innerHTML, /<b>甲<\/b> <span class="mr-dir short">空/, 'queue shows name and direction');
  assert.match(el('modelReviewQueue').innerHTML, /contracts-view-switch[\s\S]*to-contracts[\s\S]*合约[\s\S]*to-matrix[\s\S]*矩阵[\s\S]*active[\s\S]*信号[\s\S]*data-mr-queue-tab="view"[\s\S]*视图[\s\S]*data-mr-queue-tab="shadow"[\s\S]*影子[\s\S]*data-mr-queue-tab="incubator"[\s\S]*预备/, 'queue tabs switch contracts/signals and view/shadow/incubator');
  assert.match(el('modelReviewQueue').innerHTML, /P-G10m_Char1v2_R2<\/span> <span class="mr-strat-tag">P-G10m_StepBE_W25<\/span>/, 'multi-strategy tags render in queue row');
  assert.match(el('modelReviewQueue').innerHTML, /60m·120m → 10m/, 'merged TF pairs listed');
  assert.match(el('modelReviewQueue').innerHTML, /<span class="mr-pos closed up">\+1\.20R<\/span>/);

  // 3. Filter and search (including strategy search)
  ui.state.filters.q = 'WTA-E0'; assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), [cards[1].id], 'search by strategy name');
  ui.state.filters.q = '乙'; assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), [cards[1].id], 'search by name');
  ui.state.filters.q = '30m'; assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), [cards[1].id], 'search by TF pair');
  ui.state.filters.q = 'kq.i@a'; assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), [cards[0].id], 'search by code');
  ui.state.filters.q = '';
  assert.match(el('modelReviewQueue').innerHTML, /mr-date">2023-11-14<[\s\S]*mr-time">22:13</, 'queue shows wall-clock bar time');

  // 4. Question bookmark + rating + note + AI batch copy
  const loadsBefore = loads.length;
  el('modelReviewBanner').listeners.click({ target: { closest: s => s === '[data-mr-act]' ? { dataset: { mrAct: 'toggle-question' } } : null } });
  await new Promise(r => setTimeout(r, 0)); await new Promise(r => setTimeout(r, 0));
  const post = calls.find(c => c.method === 'POST');
  assert.ok(post.url.endsWith('/judgment'));
  assert.equal(JSON.parse(post.body).label, 'question');
  assert.equal(loads.length, loadsBefore, 'bookmarking does not reload chart');
  assert.match(el('modelReviewBanner').innerHTML, /mr-banner-q sel/, '📌 疑问 button reflects active question state');
  el('mrNote').value = '关键位形态略拖沓';
  assert.equal(await ui.copySignalsForAI({ single: true }), true, 'copy single signal to clipboard');
  assert.match(copiedTexts.at(-1), /P-G10m_Char1v2_R2, P-G10m_StepBE_W25[\s\S]*关键位形态略拖沓/, 'AI copy includes all matched strategies and live note');
  assert.match(ui.formatSignalForAI(cards[0].id), /P-G10m_Char1v2_R2, P-G10m_StepBE_W25[\s\S]*关键位形态略拖沓/, 'formatSignalForAI also accepts card id string for beacon right-click copy');

  // 5. Strategy filter with membershipSets + cardStrategies fallback
  const trackCards = [
    { id: 'c_wta', signal_time: 1700001001, source: 'live', symbol: 'KQ.i@C', name: '丙', micro_tf: '30m', direction: 'long', trigger_dt: '2026-11-06 11:00', pairs: [{ macro_tf: '30m' }], status: 'todo', label: null, strategies: ['WTA-E0_ZC3T_Slope', 'NR-P1_B3B_X1d'] },
    { id: 'c_u3', signal_time: 1700001002, source: 'live', symbol: 'KQ.i@D', name: '丁', micro_tf: '30m', direction: 'long', trigger_dt: '2026-11-06 11:30', pairs: [{ macro_tf: '30m' }], status: 'todo', label: null, strategies: ['U3-Wave_Tiered'] },
  ];
  ui.state.list.cards.push(...trackCards);
  ui.state.shadow = { scopes: { forward: [{ name: 'WTA-E0_ZC3T_Slope' }, { name: 'U3-Wave_Tiered' }, { name: 'Zero' }] }, review_memberships: { 'WTA-E0_ZC3T_Slope': ['c_wta'], 'U3-Wave_Tiered': ['c_u3'], Zero: [] } };
  ui.state.membershipSets = new Map(Object.entries(ui.state.shadow.review_memberships).map(([name, ids]) => [name, new Set(ids)]));
  ui.state.filters.track = 'WTA-E0_ZC3T_Slope';
  assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), ['live_B_5m_1700000300_long', 'c_wta']);
  ui.state.filters.track = 'NR-P1_B3B_X1d';
  assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), ['c_wta'], 'multi-strategy card matches any of its strategies');
  ui.state.filters.track = 'U3-Wave_Tiered';
  assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), ['c_u3']);
  ui.state.filters.track = 'Zero';
  assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), []);
  ui.state.filters.track = 'all';

  // 6. On-chart signal lookup
  assert.match(index, /id="showModelSignalsOnChart"/, 'chart has toggle for persistent model signals');
  const sigsA = ui.signalsFor('tianqin:KQ.i@A', '10m');
  assert.equal(sigsA.length, 1);
  assert.equal(sigsA[0].id, 'live_A_10m_1700000000_short');
  assert.equal(ui.findNearbySignal('KQ.i@A', '10m', 1700000000, [1699999400, 1700000000, 1700000600])?.offset, 0);

  // 7. Paper Ledger overlay page
  let capturedShadowArg = null;
  ctx.PaperLedgerUI = {
    render(targetEl, ledgerData) {
      capturedShadowArg = ledgerData?.shadow || null;
      if (targetEl) targetEl.innerHTML = `<div class="cap7">${capturedShadowArg?.portfolios?.forward_since_2026_11_09?.[0]?.name || ''}</div>`;
    },
  };
  await ui.refreshList({ silent: true, force: true });
  ui.state.list.shadow_summary = {
    scopes: { forward_since_2026_11_09: [{ name: 'S-E2_2L3L', closed_count: 1 }] },
    portfolios: { forward_since_2026_11_09: [{ name: 'PORT_Core3_XCH3_Cap7', closed_count: 2 }] },
  };
  await ui.openLedgerPage();
  assert.equal(el('modelReviewLedgerPage').hidden, false);
  assert.match(el('modelReviewLedgerBody').innerHTML, /PORT_Core3_XCH3_Cap7/);
  ui.onKey({ key: 'Escape', preventDefault() {}, stopImmediatePropagation() { this.stopped = true; } });
  assert.equal(el('modelReviewLedgerPage').hidden, true);

  // 6. Switch between 视图 / 影子 / 预备 tabs cleanly (no TDZ error on box, renders incubator strategies & rows)
  let incPreviewId = null, incChartLoad = null;
  ctx.ResearchUI.selectTimeframe = async (tf, options) => { incChartLoad = { tf, options }; return true; };
  let selectedInc = null;
  ctx.IncubatorSignalsUI = {
    getSelectedStrategyIds: () => selectedInc,
    strategyFilterLabel: () => selectedInc?.length === 0 ? '不显示' : '全部',
    strategyFilterOptions: () => '<input type="checkbox" value="INC_1">',
    setStrategyFilter: ids => { selectedInc = ids; ui.refreshIncubatorQueue(); },
    getStrategies: () => [{ id: 'INC_1', label: '预备策略一' }],
    state: { data: { strategies: [{ id: 'INC_1', label: '预备策略一' }], signals: [{ id: 'SIG_INC_1', strategy_id: 'INC_1', label: '预备策略一', symbol: 'KQ.i@A', name: '甲', micro_tf: '5m', direction: 'long', signal_time: 1700000000, signal_kind: 'entry', result: { status: 'closed', R: 1.5, net_2t_r: 1.25 } }] } },
    refresh: async () => ctx.IncubatorSignalsUI.state.data,
    previewOnChart: id => { incPreviewId = id; return true; },
    formatSignalForAI: id => id === 'SIG_INC_1' ? 'SIG_INC_1 | 预备策略一 多 2023-11-14 22:13' : '',
  };
  assert.equal(ui.formatSignalRef(cards[0].id), cards[0].id, 'formatSignalRef returns minimal local card id');
  el('modelReviewQueue').listeners.contextmenu({ preventDefault() {}, stopPropagation() {}, target: { closest: s => s === '[data-mr-card]' ? { dataset: { mrCard: cards[0].id } } : null } });
  await new Promise(r => setTimeout(r, 0));
  assert.equal(copiedTexts.at(-1), cards[0].id, 'right-clicking shadow/view card copies minimal local id');
  el('modelReviewQueue').listeners.click({ target: { closest: s => s === '[data-mr-queue-tab]' ? { dataset: { mrQueueTab: 'incubator' } } : null } });
  el('modelReviewQueue').listeners.contextmenu({ preventDefault() {}, stopPropagation() {}, target: { closest: s => s === '[data-mr-inc-sig]' ? { dataset: { mrIncSig: 'SIG_INC_1' } } : null } });
  await new Promise(r => setTimeout(r, 0));
  assert.equal(copiedTexts.at(-1), 'SIG_INC_1 | 预备策略一 多 2023-11-14 22:13', 'right-clicking incubator card copies formatted signal');
  assert.equal(ui.state.queueTab, 'incubator', 'clicking 预备 switches queueTab to incubator');
  assert.match(el('modelReviewQueue').innerHTML, /data-mr-inc-picker[\s\S]*value="INC_1"[\s\S]*data-mr-rows[\s\S]*data-mr-inc-sig="SIG_INC_1"/, 'incubator tab renders strategy select and .mr-row signals');
  el('modelReviewQueue').listeners.click({ target: { closest: s => s === '[data-mr-inc-sig]' ? { dataset: { mrIncSig: 'SIG_INC_1' } } : null } });
  await new Promise(r => setTimeout(r, 0));
  assert.equal(incPreviewId, 'SIG_INC_1', 'clicking an incubator signal previews it');
  ctx.IncubatorSignalsUI.setStrategyFilter(['other']);
  assert.doesNotMatch(el('modelReviewQueue').innerHTML, /data-mr-inc-sig="SIG_INC_1"/);
  ctx.IncubatorSignalsUI.setStrategyFilter(['other', 'INC_1']);
  assert.match(el('modelReviewQueue').innerHTML, /data-mr-inc-sig="SIG_INC_1"/);
  el('modelReviewQueue').listeners.click({ target: { closest: sel => sel === '[data-inc-filter-act]' ? { dataset: { incFilterAct: 'none' } } : null } });
  assert.equal(selectedInc.length, 0);
  assert.doesNotMatch(el('modelReviewQueue').innerHTML, /data-mr-inc-sig="SIG_INC_1"/);
  ctx.IncubatorSignalsUI.setStrategyFilter(null);
  assert.equal(incChartLoad.tf, '5m');
  assert.equal(incChartLoad.options.incubatorSignalTime, 1700000000);
  assert.match(el('modelReviewQueue').innerHTML, /账本净R（扣2跳）">\+1\.25R/);
  el('modelReviewQueue').listeners.click({ target: { closest: s => s === '[data-mr-queue-tab]' ? { dataset: { mrQueueTab: 'shadow' } } : null } });
  assert.equal(ui.state.queueTab, 'shadow', 'switching to 影子 updates queueTab');
  assert.match(el('modelReviewQueue').innerHTML, /全部策略/, 'shadow tab shows shadow strategy dropdown');
  el('modelReviewQueue').listeners.click({ target: { closest: s => s === '[data-mr-queue-tab]' ? { dataset: { mrQueueTab: 'view' } } : null } });
  assert.equal(ui.state.queueTab, 'view', 'switching back to 视图 updates queueTab');

  await ui.exit();
  assert.equal(el('modelReviewQueue').hidden, true);
  assert.deepEqual(loads[loads.length - 1], { exit: true }, 'leaving the mode reloads normal data');
  // The normal sidebar entry opens the list with no implicit chart load.
  ui.state.returnTo = null;
  const beforeSidebar = loads.length;
  assert.equal(await ui.enter(null, { queueOnly: true }), true);
  assert.equal(el('modelReviewQueue').hidden, false);
  assert.equal(loads.length, beforeSidebar);
  assert.equal(ui.state.curId, null);

  console.log('model review frontend ok');
})().catch(err => { console.error(err); process.exit(1); });
