const assert = require('assert');
const fs = require('fs');
const path = require('path');

const uiDir = path.resolve(__dirname, '..');
const indexHtml = fs.readFileSync(path.join(uiDir, 'static', 'index.html'), 'utf8');
const stylesCss = fs.readFileSync(path.join(uiDir, 'static', 'styles.css'), 'utf8');
const poolsJsSrc = fs.readFileSync(path.join(uiDir, 'static', 'dynamic-pools.js'), 'utf8');

// 0. Verify 2-column horizontal grid and no inner card vertical scroll
assert.ok(/\.dp-grid\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(stylesCss), '.dp-grid must be 2-column horizontal grid');
const cardBodyMatch = stylesCss.match(/\.dp-card-body\s*\{([^}]*)\}/);
assert.ok(cardBodyMatch, '.dp-card-body rule exists');
assert.ok(!cardBodyMatch[1].includes('max-height'), '.dp-card-body must not clamp max-height');
assert.ok(cardBodyMatch[1].includes('overflow-y:visible'), '.dp-card-body must use overflow-y:visible (no inner vertical scroll)');

// 1. Verify HTML mounts and placement
const mrBtnIdx = indexHtml.indexOf('id="modelReviewToggleBtn"');
const dpBtnIdx = indexHtml.indexOf('id="dynamicPoolsToggleBtn"');
const lmBtnIdx = indexHtml.indexOf('id="liveMonitorToggleBtn"');
assert.ok(mrBtnIdx > 0 && dpBtnIdx > mrBtnIdx && lmBtnIdx > dpBtnIdx, 'dynamicPoolsToggleBtn must sit right after modelReviewToggleBtn');

const mainCloseIdx = indexHtml.indexOf('</main>');
const ledgerIdx = indexHtml.indexOf('id="modelReviewLedgerPage"');
const dpPageIdx = indexHtml.indexOf('id="dynamicPoolsPage"');
assert.ok(dpPageIdx > ledgerIdx && ledgerIdx > mainCloseIdx, 'dynamicPoolsPage must be mounted outside </main> alongside modelReviewLedgerPage');
assert.ok(/dynamic-matrix\.js\?v=[^"]+"><\/script><script src="dynamic-pools\.js\?v=[^"]+">/.test(indexHtml), 'index.html includes dynamic-pools.js after dynamic-matrix.js with ?v=');

// 2. Enforce pure data-driven frontend: zero hardcoded pool IDs or MA rules
for (const forbidden of [
  'opp_resonance_boost', 'opp_s3_s1_impulse', 'opp_parallel_orbit',
  'opp_standalone_pair', 'opp_pullback_arc', 'risk_wave2_decay',
  'risk_state_c', 'risk_state_b', 'risk_arc_failed_shift', 'risk_handover_decay',
]) {
  assert.ok(!poolsJsSrc.includes(forbidden), `dynamic-pools.js must not hardcode backend pool_id ${forbidden}`);
}

// 3. Mock DOM + trace verification
const trace = [];
const elements = {};
function mkEl(id) {
  let _hidden = id === 'dynamicPoolsPage';
  let _checked = id !== 'showDynamicStateOnChart';
  const listeners = Object.create(null);
  const el = {
    id,
    innerHTML: '',
    value: '',
    attrs: {},
    classList: {
      set: new Set(),
      add(c) { this.set.add(c); },
      remove(c) { this.set.delete(c); },
      toggle(c, f) { if (f) this.set.add(c); else this.set.delete(c); },
    },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatchEvent(ev) {
      if (id === 'showDynamicStateOnChart' && ev.type === 'change') trace.push('ensureDynamicOverlay');
      for (const fn of (listeners[ev.type] || [])) fn(ev);
    },
  };
  Object.defineProperty(el, 'hidden', {
    get() { return _hidden; },
    set(v) {
      _hidden = Boolean(v);
      if (id === 'dynamicPoolsPage' && _hidden) trace.push('hidePools');
      if (id === 'workspaceLayout' && !_hidden) trace.push('showWorkspace');
    },
  });
  Object.defineProperty(el, 'checked', {
    get() { return _checked; },
    set(v) { _checked = Boolean(v); },
  });
  elements[id] = el;
  return el;
}

for (const id of [
  'dynamicPoolsToggleBtn', 'modelReviewToggleBtn', 'workspaceLayout',
  'dynamicPoolsPage', 'showDynamicStateOnChart',
]) mkEl(id);

const docListeners = Object.create(null);
global.document = {
  getElementById: id => elements[id] || null,
  readyState: 'complete',
  addEventListener(ev, fn) { (docListeners[ev] = docListeners[ev] || []).push(fn); },
};
global.Event = class Event { constructor(type) { this.type = type; } };
global.window = global;

let activeContract = 'tianqin:KQ.i@CZCE.SA';
let activeTf = '15m';
global.ResearchUI = {
  currentContractId: () => activeContract,
  currentTimeframe: () => activeTf,
  selectContract: async cid => { trace.push('selectContract'); activeContract = cid; return true; },
  selectTimeframe: async tf => { trace.push('selectTimeframe'); activeTf = tf; return true; },
  jumpChartToTime: t => { trace.push('jumpChartToTime'); },
};
global.DynamicMatrixUI = {
  KIND_META: { STAGE3: { bg: '#dcfce7', text: '#14532d', border: '#16a34a' } },
  resolveFocusPillTime: (s, e) => s,
  setFocusRange: (s, e, meta) => { trace.push('setFocusRange'); },
  setLockedTime: t => { trace.push('setLockedTime'); },
};

let fetchCount = 0;
let nextPayload = null;
global.fetch = async url => {
  fetchCount += 1;
  return { ok: true, status: 200, json: async () => nextPayload };
};

const DynamicPoolsUI = require('../static/dynamic-pools.js');
DynamicPoolsUI.resetStateForTest();

// Open must NOT auto-fetch
DynamicPoolsUI.open();
assert.strictEqual(fetchCount, 0, 'Opening DynamicPoolsUI must not automatically fetch');
assert.strictEqual(elements.workspaceLayout.hidden, true);
assert.strictEqual(elements.dynamicPoolsPage.hidden, false);

// Unknown pool IDs from hypothetical future v5 backend render zero-code-change
nextPayload = {
  version: 'v5-future',
  generated_at: '2026-11-19 16:00:00',
  query: { start_date: '2026-11-15', end_date: '2026-11-19', mode: 'as_of', timeframes: ['60m', '15m'] },
  available_symbols: [
    { contract_id: 'tianqin:KQ.i@DCE.p', symbol: 'KQ.i@DCE.p', name: '棕榈油' },
    { contract_id: 'tianqin:KQ.i@SHFE.ni', symbol: 'KQ.i@SHFE.ni', name: '沪镍' },
  ],
  summary: { total_items: 3, opportunity_items: 2, risk_items: 1, scanned_series: 2, skipped_count: 0 },
  skipped: [],
  pools: [
    {
      id: 'future_v5_momentum_pool',
      section: 'opportunity',
      order: 1,
      title: '✨ V5 未知新机会池',
      subtitle: '未来引擎动态扩展池',
      count: 2,
      items: [
        {
          pool_id: 'future_v5_momentum_pool',
          section: 'opportunity',
          symbol: 'KQ.i@SHFE.ni',
          symbol_name: '沪镍',
          contract_id: 'tianqin:KQ.i@SHFE.ni',
          timeframe: '15m',
          timeframe_label: '15m',
          side: 'SHORT',
          side_int: -1,
          badge_kind: 'ORBIT',
          badge_text: '🟦V5动量',
          badge_style: { bg: '#e0f2fe', text: '#075985', border: '#0284c7' },
          ma_group_label: '10-20-35',
          opposing_macro_ma: null,
          wide_corridor_hint: '',
          entry_time: 100,
          entry_time_str: '2026-11-18 10:00',
          duration_bars: 5,
          duration_text: '5根 (1.2h)',
          is_active: true,
        },
        {
          pool_id: 'future_v5_momentum_pool',
          section: 'opportunity',
          symbol: 'KQ.i@DCE.p',
          symbol_name: '棕榈油',
          contract_id: 'tianqin:KQ.i@DCE.p',
          timeframe: '60m',
          timeframe_label: '60m(点)',
          side: 'LONG',
          side_int: 1,
          badge_kind: 'STAGE3',
          badge_text: '🚀V5火箭',
          badge_style: { bg: '#dcfce7', text: '#14532d', border: '#16a34a' },
          ma_group_label: '5-10-20-35-60',
          opposing_macro_ma: 120,
          wide_corridor_hint: '宽距 MA10-20 0.85ATR',
          entry_time: 300,
          entry_time_str: '2026-11-19 14:00',
          duration_bars: 2,
          duration_text: '2根 (2h)',
          is_active: true,
        },
      ],
    },
    {
      id: 'future_v5_risk_pool',
      section: 'risk',
      order: 1,
      title: '🛑 V5 未知新风险池',
      subtitle: '未来引擎风险池',
      count: 1,
      items: [
        {
          pool_id: 'future_v5_risk_pool',
          section: 'risk',
          symbol: 'KQ.i@SHFE.ni',
          symbol_name: '沪镍',
          contract_id: 'tianqin:KQ.i@SHFE.ni',
          timeframe: '15m',
          timeframe_label: '15m',
          side: 'SHORT',
          side_int: -1,
          badge_kind: 'STATE_C',
          badge_text: '🔴V5预警',
          badge_style: { bg: '#fee2e2', text: '#7f1d1d', border: '#dc2626' },
          ma_group_label: '5-10-20',
          entry_time: 200,
          entry_time_str: '2026-11-19 09:00',
          duration_bars: 1,
          duration_text: '1根 (15m)',
          is_active: true,
        },
      ],
    },
  ],
};

(async () => {
  await DynamicPoolsUI.refresh();
  assert.strictEqual(fetchCount, 1, 'Manual refresh triggers single fetch');
  const html = elements.dynamicPoolsPage.innerHTML;
  assert.ok(html.includes('✨ V5 未知新机会池'), 'Unknown opportunity pool rendered automatically');
  assert.ok(html.includes('🛑 V5 未知新风险池'), 'Unknown risk pool rendered automatically');
  assert.ok(html.includes('dp-dir-long') && html.includes('dp-dir-short'), 'Long=red and Short=green classes rendered');
  assert.ok(html.includes('⚠️逆120'), 'Opposing 120 macro badge rendered');
  assert.ok(html.includes('宽距 MA10-20 0.85ATR'), 'Wide corridor hint rendered');
  assert.ok(html.indexOf('棕榈油') < html.indexOf('沪镍'), 'Newest entry_time=300 sorted above entry_time=100');

  // Verify jumpToRow strict 4-step call trace
  trace.length = 0;
  const rows = DynamicPoolsUI.getState().renderedRows;
  const targetRow = rows.find(r => r.contract_id === 'tianqin:KQ.i@DCE.p');
  assert.ok(targetRow, 'Target row exists in renderedRows');
  const ok = await DynamicPoolsUI.jumpToRow(targetRow);
  assert.strictEqual(ok, true);
  assert.deepStrictEqual(
    trace,
    ['hidePools', 'showWorkspace', 'ensureDynamicOverlay', 'selectContract', 'selectTimeframe', 'jumpChartToTime', 'setFocusRange', 'setLockedTime'],
    'jumpToRow must follow exact 4-step restore-before-jump order with focus range & lock',
  );
  assert.strictEqual(elements.showDynamicStateOnChart.checked, true);

  // 4. Verify real DynamicMatrixUI draws .dyn-focus-band and forced .dyn-pill.active when segment has no native inflection badge
  const synthCloses = [];
  for (let i = 0; i < 40; i++) synthCloses.push(1000 + (i % 2));
  for (let i = 0; i < 20; i++) synthCloses.push(1000 + i * 25);
  const synthBars = synthCloses.map((c, idx) => ({
    time: 1795000000 + idx * 3600,
    open: c - 2,
    high: c + 5,
    low: c - 5,
    close: c,
    is_complete: true,
    gap_before: false,
  }));
  const dynLayer = {
    id: 'dynamicStateLayer',
    innerHTML: '',
    clientWidth: 800,
    clientHeight: 400,
    setAttribute() {},
    addEventListener() {},
  };
  const dynBanner = { id: 'dynamicStateBanner', innerHTML: '', hidden: false, addEventListener() {} };
  const prevDocGet = global.document.getElementById;
  global.document.getElementById = id => {
    if (id === 'dynamicStateLayer') return dynLayer;
    if (id === 'dynamicStateBanner') return dynBanner;
    return prevDocGet(id);
  };
  global.document.querySelectorAll = () => [];
  const barIdxMap = new Map(synthBars.map((b, i) => [b.time, i]));
  global.ResearchUI.mainBars = () => synthBars;
  global.ResearchUI.currentContractId = () => 'tianqin:KQ.i@DCE.p';
  global.ResearchUI.currentTimeframe = () => '60m';
  global.ResearchUI.timeLabel = t => `T${t}`;
  global.ResearchUI.syncMAUnderlay = () => {};
  global.ResearchUI.evolutionEventState = () => ({ contract: { id: 'tianqin:KQ.i@DCE.p' }, timeframe: '60m', datasetId: 'ds' });
  global.ResearchUI.mainChart = () => ({
    timeScale: () => ({
      width: () => 800,
      height: () => 26,
      options: () => ({ barSpacing: 10 }),
      timeToCoordinate: t => {
        const idx = barIdxMap.get(t);
        return idx == null ? null : 60 + idx * 10;
      },
    }),
  });
  global.ResearchUI.mainCandle = () => ({ priceToCoordinate: p => 300 - (p - 1000) * 0.2 });

  const RealMatrix = require('../static/dynamic-matrix.js');
  const tl = RealMatrix.analyzeSeriesTimeline(synthBars);
  const s1NoBadge = tl.rows.find(r => r.stage === 'Stage1_ImpulseExpand' && !r.badge) || tl.rows[tl.rows.length - 5];
  const endBar = tl.rows[tl.rows.length - 1];
  RealMatrix.onBarsChanged();
  RealMatrix.setFocusRange(s1NoBadge.time, endBar.time, {
    badgeText: '🟢S1拉开',
    badgeStyle: { bg: '#d1fae5', text: '#065f46', border: '#10b981' },
  });
  RealMatrix.setLockedTime(s1NoBadge.time);
  assert.ok(dynLayer.innerHTML.includes('class="dyn-focus-band"'), 'Focus band rendered for target segment');
  assert.ok(dynLayer.innerHTML.includes('dyn-pill active'), 'Active pill rendered and highlighted for target bar');
  assert.ok(dynLayer.innerHTML.includes('class="dyn-pill-ring"'), 'Active pill ring rendered');
  assert.ok(!dynLayer.innerHTML.includes('<path '), 'No <path> in #dynamicStateLayer');
  RealMatrix.setLockedTime(null);
  assert.ok(!dynLayer.innerHTML.includes('class="dyn-focus-band"'), 'Unlocking clears focus band');
  console.log('test_dynamic_pools.cjs: ALL PASSED');
})().catch(err => {
  console.error(err);
  process.exit(1);
});
