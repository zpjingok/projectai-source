const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('research-ui/static/model-review.js', 'utf8');
const app = fs.readFileSync('research-ui/static/app.js', 'utf8');
const index = fs.readFileSync('research-ui/static/index.html', 'utf8');
const server = fs.readFileSync('research-ui/server.py', 'utf8');

// Wiring: entry button, panels, script, server whitelist and the app.js hooks.
assert.match(index, /id="modelReviewToggleBtn"/, 'topbar has the 模型复盘 entry');
assert.doesNotMatch(index, /href="\/aesthetic\.html">每日审美复核/, 'the daily aesthetic link is replaced by 模型复盘');
assert.match(index, /id="modelReviewQueue"/); assert.match(index, /id="modelReviewSide"/); assert.match(index, /id="modelReviewBanner"/);
assert.match(index, /live-monitor\.js(\?v=[^"]+)?"><\/script><script src="macro-chart\.js(\?v=[^"]+)?"><\/script><script src="model-review\.js/, 'macro-chart.js then model-review.js load after live-monitor.js');
assert.match(index, /id="modelReviewMacro"/, 'the small second chart has a panel');
assert.match(server, /"\/macro-chart\.js"/, 'server whitelists /macro-chart.js');
assert.match(app, /if\(p\?\.sourceEvent&&state\.modelReviewCard\)window\.MacroChartUI\?\.onMainCrosshair\?\.\(p\.time\?\?null\);/, 'the main chart forwards real mouse moves only');
assert.match(app, /state\.draft=opts\.draft\|\|/, 'each TF keeps its own draft on swap');
assert.match(server, /"\/model-review\.js"/, 'server whitelists /model-review.js');
assert.match(app, /function liveRefreshBlocked\(\)\{return Boolean\(state\.modelReviewCard\|\|/, 'live refresh never replaces a frozen card');
assert.match(app, /if\(state\.modelReviewCard\)return window\.ModelReviewUI\?\.fileFromWorkbench\?\.\(\)\?\?false;/, 'S inside the mode does not save an unjudged sample');
{
  const exported = app.slice(app.indexOf('window.ResearchUI={'), app.indexOf('window.ResearchUI={') + 1200);
  for (const name of ['modelReviewOverlay', 'loadModelReviewCard', 'exitModelReviewCard', 'mainChart:', 'mainCandle:', 'mainBars:', 'modelReviewDraft:', 'timeLabel'])
    assert.ok(exported.includes(name), name + ' is exported on window.ResearchUI');
}
// Chart overlay: model highlights dashed + entry + initial stop always; exit only once revealed (model is null while blind).
assert.match(app, /model:opts\.overlay===false\|\|!card\.revealed\?null:card\.model\|\|null\}/, 'the exit (model trade) is only kept for a revealed card, and only on the trigger TF');
assert.match(app, /out\+=modelReviewOverlay\(svg\);if\(out\)svg\.insertAdjacentHTML/, 'the overlay is drawn on the annotation layer');
for (const cls of ['mr-stop-line', 'live-signal-entry-line', 'live-signal-exit-line']) assert.ok(app.includes(cls), cls + ' is drawn');
assert.match(app, /state\.draft=opts\.draft\|\|\(opts\.overlay===false\?emptyDraft\(\):modelReviewPrefill\(card\)\)/, 'the model highlights load into the draft on the trigger TF, like 实时信号复盘');
assert.match(app, /state\.initialized=true;\}catch\(e\)\{state\.initialized=true;/, 'start-up marks the workbench ready');
assert.match(source, /async function waitReady\(\)/, 'Model Review waits for the workbench to finish starting');
assert.match(index, /id="modelReviewGates"/, 'gate strips have a place under the chart');
assert.match(source, /\^#model-review\(\?:\\\/\(\[A-Za-z0-9_\]\+\)\)\?\$/, '#model-review/<card id> deep link (the mockup links here)');

// Fake DOM + fetch + ResearchUI.
const els = {};
const el = id => els[id] || (els[id] = { id, innerHTML: '', hidden: true, value: '', listeners: {}, attrs: {},
  classList: { set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, toggle(c, on) { on ? this.set.add(c) : this.set.delete(c); } },
  setAttribute(k, v) { this.attrs[k] = v; }, addEventListener(type, fn) { this.listeners[type] = fn; } });
const cards = [
  { id: 'live_A_10m_1700000000_short', signal_time: 1700000000, source: 'live', symbol: 'KQ.i@A', name: '甲加权指数', micro_tf: '10m', direction: 'short', trigger_dt: '2026-11-06 10:00', pairs: [{ macro_tf: '60m', signal_id: 'SIG-A60' }, { macro_tf: '120m', signal_id: 'SIG-A120' }], status: 'todo', label: null },
  { id: 'live_B_5m_1700000300_long', signal_time: 1700000300, source: 'live', symbol: 'KQ.i@B', name: '乙加权指数', micro_tf: '5m', direction: 'long', trigger_dt: '2026-11-05 09:00', pairs: [{ macro_tf: '30m' }], status: 'todo', label: null },
];
// No blind judging (ZPJ 2026-11-09): every card comes with the later bars and the model trade; judged only adds the rating.
const detail = (id, judged) => ({ card_id: id, revealed: true, event: { ...cards.find(c => c.id === id), contract_id: 'tianqin:' + id },
  micro: { tf: '10m', trigger_time: 1700000000, gates_at: { env: true }, gate_scope: 'run43_base_layers', gates_verified: true },
  remark: { rows: [[1, 2, 11, 1.5, 'mfe_decel_exit', 9, 1, false], [2, 2, 11, 0.5, 'time', 9, 1, false]] },
  gate_names: [['env', 'Macro trend', '大周期环境', 'rule']], version: { label: 'run 46 · test' },
  macros: [{ tf: '60m', role: 'trigger', dataset_id: 'tianqin_live_chart:m60', last_closed_time: 1699996400 }],
  datasets: { micro: { dataset_id: 'tianqin_live_chart:abc', bars: [{ time: 1 }, { time: 2 }] },
    macros: [{ dataset_id: 'tianqin_live_chart:m60', bars: [{ time: 1 }, { time: 2 }, { time: 3 }] }] },
  fingerprint: { river_state: 'counter_river_headwind', river_label: '🚫 逆大河压制 (MA120/168/300逆向盖板)', active_branch: 'L0_Base', sweet_m20: 0.45, dist_to_m120: -0.15 },
  cohort_stats: {
    cutoff_dt: '2026-11-09 10:30',
    all_prior: { n: 400, win_rate: 42.0, avg_r: 0.15, se_r: 0.07, sum_r: 60.0, winners_n: 168, winners_sum_r: 220.0 },
    same_river: { n: 50, win_rate: 34.0, avg_r: -0.05, se_r: 0.18, sum_r: -2.5, winners_n: 17, winners_sum_r: 28.0 },
    same_branch: { n: 320, win_rate: 41.5, avg_r: 0.14, se_r: 0.08, sum_r: 44.8, winners_n: 133, winners_sum_r: 175.0 },
    same_river_and_branch: { n: 40, win_rate: 35.0, avg_r: -0.04, se_r: 0.20, sum_r: -1.6, winners_n: 14, winners_sum_r: 22.0 },
    river_comparison: {
      all_aligned_with_river: { n: 150, win_rate: 45.0, avg_r: 0.33, se_r: 0.11, sum_r: 49.5, winners_n: 68, winners_sum_r: 95.0 },
      inside_river_tangle: { n: 200, win_rate: 40.0, avg_r: 0.10, se_r: 0.09, sum_r: 20.0, winners_n: 80, winners_sum_r: 97.0 },
      counter_river_headwind: { n: 50, win_rate: 34.0, avg_r: -0.05, se_r: 0.18, sum_r: -2.5, winners_n: 17, winners_sum_r: 28.0 },
    },
  },
  near_misses: [{ time: 2, dt: '2026-11-06 21:30', kind: 'post_stop', bars_after_stop: 2, in_position: false, failed_gates: ['f0', 'f2'], R: -0.8, mfe_r: 0.4 }],
  gate_opportunity_cost: { f2: { n: 5, sum_r: -1.0, winners_n: 2, winners_sum_r: 1.8, run49_n: 1218, run49_net1t_avg_r: -0.048, run49_verdict: 'Run 49 全品种单卡 f2 (N=1,218): 扣1t均值 -0.048R±0.029R → 有效保护墙，严禁放开' } },
  hypotheses: [{ id: 'H-01', title: 'MA20 二阶差分减速过滤 (E1~E3)', status: 'falsified', status_cn: '❌ 已证伪 (Run 48)', run: 'Run 48', conclusion: '已证伪结论' }],
  matched_hypotheses: judged ? [{ id: 'H-01', title: 'MA20 二阶差分减速过滤 (E1~E3)', status: 'falsified', status_cn: '❌ 已证伪 (Run 48)', run: 'Run 48', conclusion: '已证伪结论' }] : [],
  judgment: judged ? { label: 'question', timing: 'pre_exit', hypothesis_id: 'H-01', reasons: ['🚫 大周期压制/为何入场'], note: '测试疑问备注' } : null,
  model: { source: 'ledger', status: 'closed', R: -1, reason: 'sl_normal', entry: 10, stop0: 11, risk: 1, exit_price: 11, bars_held: 3 } });
const calls = [], loads = [], macroCalls = [];
let currentDraft = { pens: [] }, restored = null;
const pens = [], mines = [];
const fakeChart = { handlers: [], subscribeClick(fn) { this.handlers.push(fn); }, unsubscribeClick(fn) { this.handlers = this.handlers.filter(h => h !== fn); }, click(p) { [...this.handlers].forEach(h => h(p)); } };
const ctx = {
  console, setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {}, AbortController, JSON,
  document: { readyState: 'complete', getElementById: el, body: { classList: { toggle() {} } }, addEventListener() {} },
  localStorage: { getItem: () => null, setItem() {} },
  fetch: async (url, opts = {}) => {
    calls.push({ url, method: opts.method || 'GET', body: opts.body });
    let body;
    if (url === '/api/model-review/cards') body = { cards };
    else if (url === '/api/live-monitor/ledger') body = { rows: [{ signal_id: 'SIG-A120', direction: 'short', status: 'closed', entry_price: 100, exit_price: 99, last_price: 99, ret_r: 1.2, exit_reason: 'mfe_decel_exit' }] };
    else if (url.endsWith('/judgment')) body = detail(decodeURIComponent(url.split('/')[4]), true);
    else if (url === '/api/strategies') body = { strategies: [['STR-V2-0010', 'entry', 'candles'], ['STR-V2-0012', 'entry', 'ma'], ['STR-V2-0013', 'exit', 'candles'], ['STR-V2-0014', 'exit', 'ma']].map(([id, purpose, research_object]) => ({ id, purpose, research_object })) };
    else if (url.endsWith('/file')) body = { saved: JSON.parse(opts.body).items.map((x, i) => ({ strategy_id: x.strategy_id, sample_id: 'S-900' + i, timeframe: x.sample.timeframe })), card: { filings: [] } };
    else body = detail(decodeURIComponent(url.split('/').pop()), false);
    return { ok: true, json: async () => body };
  },
  MacroChartUI: { create: () => true, setData: (ds, view) => { macroCalls.push({ ds: ds.dataset_id, view }); return true; }, destroy() {} },
  ResearchUI: {
    confirmLiveMonitorChange: () => true,
    loadModelReviewCard: async (card, ds, opts) => { loads.push({ card: card.card_id, ds: ds.dataset_id, bars: ds.bars.length, opts }); currentDraft = opts.draft || { pens: [] }; return true; },
    modelReviewDraft: () => currentDraft,
    startModelReviewPen: kind => { pens.push(kind); return true; },
    restoreModelReviewDraft: d => { currentDraft = d; restored = d; return true; },
    draftHasAnnotations: d => Boolean(d && ((d.ma_segments || []).length || d.exit_candles)),
    setModelReviewMine: m => { mines.push(m); return true; },
    mainChart: () => fakeChart, chartTimeToSeconds: t => t,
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
  await ui.enter();
  assert.equal(el('modelReviewQueue').hidden, false, 'queue shows in the mode');
  assert.equal(el('workspaceLayout').classList.set.has('model-review-mode'), true);
  assert.equal(loads[0].card, cards[0].id, 'entering opens the newest card to judge');
  assert.equal(loads[0].bars, 2, 'the card opens with the later bars (no blind judging)');
  assert.equal(loads[0].opts.strategyId, 'STR-V2-0012', 'reviews draw with the entry-MA pens');
  assert.match(el('modelReviewSide').innerHTML, /-1\.00R/, 'the model trade shows before any rating');
  assert.equal(el('modelReviewOpenWbBtn').hidden, false, 'the top-bar Open in the workbench button shows while a card is open (ZPJ 2026-11-09)');
  assert.match(el('modelReviewSide').innerHTML, /mr-title-row[\s\S]*mr-card-title[\s\S]*mr-next-btn mr-next-top[\s\S]*💾 保存 <kbd>S<\/kbd>[\s\S]*data-mr-act="nicetrend"/, 'Next on the title line; one 💾 save; To NiceTrend (ZPJ 2026-11-16)');
  assert.doesNotMatch(el('modelReviewSide').innerHTML, /mr-side-bot/, 'no bottom bar any more');
  assert.match(el('modelReviewSide').innerHTML, /-1\.00R · -10\.00%/, 'return % beside R: -1R x risk 1 / entry 10 = -10% (ZPJ 2026-11-09)');
  assert.match(el('modelReviewQueue').innerHTML, /<b>甲<\/b> <span class="mr-dir short">空/, 'mockup-style direction tag (ZPJ 2026-11-09)');
  assert.match(el('modelReviewQueue').innerHTML, /mr-tabs[\s\S]*Review[\s\S]*data-mr-act="ledger-page"[\s\S]*Paper ledger/, 'Review / Paper ledger tabs');
  assert.match(el('modelReviewQueue').innerHTML, /60m·120m → 10m/, 'merged TF pairs are listed on one row');
  // ZPJ 2026-11-09: each row shows its paper-ledger position (short 100 → 99 = +1.00%); events the ledger never took say 未入账
  assert.match(el('modelReviewQueue').innerHTML, /已平 <b class="up">\+1\.00%<\/b>/);
  assert.match(el('modelReviewQueue').innerHTML, /未入账/);
  assert.match(el('modelReviewQueue').innerHTML, /虚拟持仓 · 0 持 \/ 1 平 · 胜率 100\.0% · 合计 \+1\.20R/);
  ui.state.filters.pos = 'none';
  assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))).includes(cards[1].id), true);
  ui.state.filters.pos = 'all';
  // queue search (ZPJ 2026-11-09): code, name, TF pair
  ui.state.filters.q = '乙'; assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), [cards[1].id], 'search by name');
  ui.state.filters.q = '30m'; assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), [cards[1].id], 'search by TF pair');
  ui.state.filters.q = 'kq.i@a'; assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), [cards[0].id], 'search by code, any case');
  ui.state.filters.q = '';
  assert.match(el('modelReviewQueue').innerHTML, /data-mr-search/, 'the queue has a search box');
  // bar times are Beijing wall-clock stored as UTC: 1700000000 shows as 2023-11-14 22:13, never shifted another +8h
  assert.match(el('modelReviewQueue').innerHTML, /mr-date">2023-11-14<[\s\S]*mr-time">22:13</, 'queue shows the wall-clock time of the bar');

  // Question / Hypothesis Bookmark: posts the question bookmark; the chart is not reloaded, so the pens stay.
  const loadsBefore = loads.length;
  el('modelReviewSide').listeners.click({ target: { closest: s => s === '[data-mr-label]' ? { dataset: { mrLabel: 'question' } } : null } });
  await new Promise(r => setTimeout(r, 0)); await new Promise(r => setTimeout(r, 0));
  const post = calls.find(c => c.method === 'POST');
  assert.ok(post.url.endsWith('/judgment'));
  assert.equal(JSON.parse(post.body).label, 'question');
  assert.equal(loads.length, loadsBefore, 'bookmarking does not reload the chart');
  assert.match(el('modelReviewSide').innerHTML, /Question \/ Hypothesis/, 'question/hypothesis block appears');
  assert.match(el('modelReviewSide').innerHTML, /🚫 大周期压制\/为何入场/, 'objective question chips appear directly');
  assert.match(el('modelReviewSide').innerHTML, /同类结构指纹历史统计/, 'A: cohort stats block renders');
  assert.match(el('modelReviewSide').innerHTML, /差一层与止损后拦截台账/, 'B: near-miss & post-stop ledger renders');
  assert.match(el('modelReviewSide').innerHTML, /出结果前打标 \(pre_exit\)/, 'C: pre_exit timing badge renders');
  assert.match(el('modelReviewSide').innerHTML, /H-01 ❌ 已证伪 \(Run 48\)/, 'D: falsified hypothesis callout renders');

  // The marked current card stays in the "Unmarked" list until you move on; the direction filter splits long / short.
  cards[0].status = 'judged';
  assert.deepEqual(ui.visible().map(c => c.id), [cards[0].id, cards[1].id]);
  ui.state.filters.dir = 'long';
  assert.deepEqual(ui.visible().map(c => c.id), [cards[1].id]);
  ui.state.filters.dir = 'all';
  assert.equal(ui.fileFromWorkbench(), false, 'S inside the mode = 💾 save this card (no sample filed)');
  await new Promise(r => setTimeout(r, 0)); await new Promise(r => setTimeout(r, 0));
  const saved = JSON.parse(calls.filter(c => c.method === 'POST').at(-1).body);
  assert.ok(calls.filter(c => c.method === 'POST').at(-1).url.endsWith('/judgment'));
  assert.equal(saved.label, 'question', 'a bookmarked card stays bookmarked when saved');
  assert.ok('entry_rating' in saved && 'exit_rating' in saved, 'ratings go with every save');

  // T swap: the macro TF becomes the main chart (no card overlay there), each TF keeps its own draft, the small chart shows the other TF.
  assert.equal(macroCalls.at(-1).ds, 'tianqin_live_chart:m60', 'the small chart shows the macro TF');
  const microDraft = { pens: ['micro trend pen'] }; currentDraft = microDraft;
  assert.equal(await ui.swap(), true);
  let last = loads.at(-1);
  assert.equal(last.ds, 'tianqin_live_chart:m60', 'after T the macro TF is the main chart');
  assert.equal(last.opts.overlay, false, 'the micro entry / exit overlay is not drawn on the macro chart');
  assert.equal(last.opts.draft, null, 'the macro TF starts with its own empty draft');
  assert.equal(macroCalls.at(-1).ds, 'tianqin_live_chart:abc', 'the small chart now shows the micro TF');
  assert.match(el('modelReviewBanner').innerHTML, /主图 = 60m/);
  const macroDraft = { pens: ['macro pen'] }; currentDraft = macroDraft;
  assert.equal(await ui.swap(), true);
  last = loads.at(-1);
  assert.equal(last.ds, 'tianqin_live_chart:abc');
  assert.equal(last.opts.draft, microDraft, 'swapping back restores the micro draft');
  assert.equal(ui.state.drafts['macro:60m'], macroDraft, 'the macro draft is kept for the next swap');
  ui.onKey({ key: 'T', code: 'KeyT', shiftKey: true, target: { tagName: 'BODY' }, preventDefault() {} });
  assert.equal(ui.state.macroOpen, false, '⇧T collapses the small chart');
  ui.onKey({ key: 't', code: 'KeyT', target: { tagName: 'INPUT' }, preventDefault() {} });
  assert.equal(loads.at(-1), last, 'T while typing does nothing');
  ui.state.macroOpen = true;

  // ---- P6: keymap v3 (capture phase), pens 4/5/6, Q bookmark, Esc + ⌘Z, filing ----
  const tick = () => new Promise(r => setTimeout(r, 0));
  const keyEv = (key, extra = {}) => ({ key, code: '', target: { tagName: 'BODY' }, preventDefault() { this.prevented = true; }, stopImmediatePropagation() { this.stopped = true; }, ...extra });
  const postsBefore = calls.filter(c => c.url.endsWith('/judgment')).length;
  let ev = keyEv('q'); ui.onKey(ev); await tick(); await tick();
  assert.equal(ev.stopped, true, 'Q bookmarks a question here');
  assert.equal(JSON.parse(calls.filter(c => c.url.endsWith('/judgment')).at(-1).body).label, 'question');
  assert.equal(calls.filter(c => c.url.endsWith('/judgment')).length, postsBefore + 1);
  // P1: W and E shortcuts are removed (do not post bad/soso)
  ev = keyEv('w'); ui.onKey(ev); await tick();
  assert.equal(ev.stopped, undefined, 'W shortcut is removed');
  assert.equal(calls.filter(c => c.url.endsWith('/judgment')).length, postsBefore + 1);
  ev = keyEv('e'); ui.onKey(ev); await tick();
  assert.equal(ev.stopped, undefined, 'E shortcut is removed');
  assert.equal(calls.filter(c => c.url.endsWith('/judgment')).length, postsBefore + 1);
  ev = keyEv('1'); ui.onKey(ev); assert.equal(ev.stopped, undefined, '1 / 2 / 3 stay the workbench pens');
  ev = keyEv('s'); ui.onKey(ev); assert.equal(ev.stopped, undefined, 'S goes through the workbench save, which hands over to filing');
  ui.onKey(keyEv('4')); assert.equal(pens.at(-1), 'entryk', '4 = entry K box');
  ui.onKey(keyEv('6')); assert.equal(pens.at(-1), 'evo', '6 = post-entry evolution pen (card is revealed)');
  ev = keyEv('t', { target: { tagName: 'TEXTAREA' } }); ui.onKey(ev); assert.equal(ev.stopped, undefined, 'no shortcuts while typing');

  // R: click a bar → your entry, with the run's own exit for it once revealed
  ui.onKey(keyEv('r')); fakeChart.click({ time: 2 }); await tick(); await tick();
  assert.equal(ui.state.remark[cards[0].id], 2);
  assert.deepEqual(JSON.parse(JSON.stringify(mines.at(-1))), { time: 2, exit_time: 2, exit_price: 11, R: 0.5, reason: 'time', stop0: 9, risk: 1 });
  assert.equal(JSON.parse(calls.filter(c => c.url.endsWith('/judgment')).at(-1).body).remark_entry_time, 2, 'the re-marked entry is saved with the judgment');

  // Esc backs the draft up; ⌘Z brings it back once the workbench has cleared it
  const drawn = { ma_segments: [{ id: 'a', period: 20, start_time: 1, end_time: 2, semantic_role: 'trend_context' }], main_judgment_time: 2,
    exit_candles: { start_time: 2, end_time: 2, low: 1, high: 2 } };
  currentDraft = drawn; ui.onKey(keyEv('Escape'));
  currentDraft = { ma_segments: [] };
  ev = keyEv('z', { metaKey: true }); ui.onKey(ev);
  assert.equal(restored, drawn, '⌘Z restores the draft Esc cleared'); assert.equal(ev.stopped, true);

  // Filing: the trigger-TF draft splits into the samples each strategy expects; nothing is ticked by default.
  const c0 = ui.state.card;
  assert.deepEqual(JSON.parse(JSON.stringify(ui.filingRows(c0).map(r => r.kind + '|' + r.key))), ['ma|micro', 'kexit|micro']);
  assert.equal(await ui.fileSelected(), false, 'nothing ticked → nothing filed');
  ui.state.file[c0.card_id] = { on: { 'ma|micro': true, 'kexit|micro': true }, evoState: '', evoBg: true };
  assert.equal(await ui.fileSelected(), true);
  const filed = JSON.parse(calls.filter(c => c.url.endsWith('/file')).at(-1).body).items;
  assert.deepEqual(filed.map(x => x.strategy_id), ['STR-V2-0012', 'STR-V2-0013']);
  assert.deepEqual(filed[0].sample.ma_segments.map(s => s.semantic_role), ['trend_context']);
  assert.equal(filed[0].sample.main_judgment_time, 2);
  assert.equal(filed[0].sample.dataset_id, 'tianqin_live_chart:abc', 'filed on the card frozen dataset');
  assert.equal(filed[0].sample.outcome, 'pending');
  assert.deepEqual(JSON.parse(JSON.stringify(filed[1].sample.exit_candles)), { start_time: 2, end_time: 2, low: 1, high: 2 });
  // 0014 needs a state; the trend pens go along as entry background
  currentDraft = { ma_segments: [{ id: 'e', period: 5, start_time: 2, end_time: 2, semantic_role: 'post_entry_evolution' }, { id: 'a', period: 20, start_time: 1, end_time: 2, semantic_role: 'trend_context' }] };
  const evoRow = ui.filingRows(c0).find(r => r.kind === 'evo');
  const evoPayload = ui.samplePayload(c0, evoRow, { evoState: 'adverse', evoBg: true });
  assert.equal(evoPayload.post_entry_evolution.state, 'adverse');
  assert.deepEqual(JSON.parse(JSON.stringify(evoPayload.ma_segments.map(s => s.semantic_role))), ['post_entry_evolution', 'entry_background']);
  // Bad with no better entry: the entry rows are blocked (negative)
  ui.state.remark[c0.card_id] = null;
  currentDraft = drawn;
  ui.state.card = { ...c0, judgment: { label: 'bad', reasons: [] } };
  ui.state.file[c0.card_id] = { on: { 'ma|micro': true }, evoState: '', evoBg: true };
  const sideEl = el('modelReviewSide');
  ui.onCardLeft; // (no-op reference)
  assert.equal(await ui.fileSelected(), false, 'a negative card files nothing into the entry strategy');

  // 📈 虚拟持仓 opens a full-page dashboard; Esc returns to the review
  // Queue renders all new track filter options (DRL, S-E2, S-B1, M1 扇形, M2 轨道).
  for (const [trk, en, zh] of [
    ['drl', '🎯DRL', '下钻'],
    ['se2', '📐S-E2', '严选'],
    ['sb1', '⚡S-B1', '日内'],
    ['mfan', '🌈M1', '扇形'],
    ['mchan', '🛤️M2', '轨道'],
  ]) {
    assert.match(
      el('modelReviewQueue').innerHTML,
      new RegExp(`value="${trk}"[^>]*>${en}[\\s\\S]*?${zh}`),
      `queue renders track filter option ${trk}`
    );
  }

  // Fallback: when /api/live-monitor/shadow-ledgers lacks portfolios (e.g. un-restarted 8780),
  // openLedgerPage() falls back to state.list.shadow_summary so Cap-7 and leaderboard still render.
  let capturedShadowArg = null;
  const origPaperLedgerUI = ctx.PaperLedgerUI;
  ctx.PaperLedgerUI = {
    render(targetEl, ledgerData) {
      capturedShadowArg = ledgerData?.shadow || null;
      if (targetEl) targetEl.innerHTML = `<div class="cap7">${capturedShadowArg?.portfolios?.forward_since_2026_11_09?.[0]?.name || ''}</div><div class="lb">${capturedShadowArg?.standalone_leaderboard?.[0]?.name || ''}</div>`;
    },
  };
  await ui.refreshList({ silent: true });
  ui.state.list.shadow_summary = {
    scopes: { forward_since_2026_11_09: [{ name: 'S-E2_2L3L', closed_count: 1, open_count: 0, net2t_sum_r: 1.5, xch3_closed_count: 1, xch3_net2t_sum_r: 1.5 }], rolling_window: [] },
    portfolios: { forward_since_2026_11_09: [{ name: 'PORT_Core3_XCH3_Cap7', closed_count: 2, open_count: 1, net2t_sum_r: 1.1 }], rolling_window: [] },
    standalone_leaderboard: [{ name: 'S-E2_2L3L', span_years: 6.8, hist_n: 312, ann_2t_pct: 12.8, max_dd_pct: 5.1 }],
  };
  await ui.openLedgerPage();
  assert.equal(el('modelReviewLedgerPage').hidden, false);
  assert.match(el('modelReviewLedgerPage').innerHTML, /mr-tabs[\s\S]*Review[\s\S]*class="on">Paper ledger/, 'the dashboard shows the tabs with Paper ledger on');
  assert.equal(capturedShadowArg?.portfolios?.forward_since_2026_11_09?.[0]?.name, 'PORT_Core3_XCH3_Cap7', 'openLedgerPage falls back to state.list.shadow_summary when shadow-ledgers lacks portfolios');
  assert.equal(capturedShadowArg?.standalone_leaderboard?.[0]?.name, 'S-E2_2L3L', 'openLedgerPage passes standalone_leaderboard from shadow_summary fallback');
  assert.match(el('modelReviewLedgerBody').innerHTML, /PORT_Core3_XCH3_Cap7[\s\S]*S-E2_2L3L/, 'ledger body receives Cap-7 and leaderboard');
  ctx.PaperLedgerUI = origPaperLedgerUI;
  ev = keyEv('Escape'); ui.onKey(ev);
  assert.equal(el('modelReviewLedgerPage').hidden, true, 'Esc closes the dashboard');
  assert.equal(ev.stopped, true, 'that Esc does not also clear the draft');

  // Track filtering for drl / se2 / sb1 / mfan / mchan (and exclusion from r48), plus queue badges.
  const trackCards = [
    { id: 'c_drl', signal_time: 1700001001, source: 'live', symbol: 'KQ.i@C', name: '丙', micro_tf: '30m', direction: 'long', trigger_dt: '2026-11-06 11:00', pairs: [{ macro_tf: '30m' }], status: 'todo', label: null, is_drl_entry: true },
    { id: 'c_se2', signal_time: 1700001002, source: 'live', symbol: 'KQ.i@D', name: '丁', micro_tf: '30m', direction: 'long', trigger_dt: '2026-11-06 11:30', pairs: [{ macro_tf: '30m' }], status: 'todo', label: null, is_se2_entry: true },
    { id: 'c_sb1', signal_time: 1700001003, source: 'live', symbol: 'KQ.i@E', name: '戊', micro_tf: '10m', direction: 'short', trigger_dt: '2026-11-06 12:00', pairs: [{ macro_tf: '10m' }], status: 'todo', label: null, is_sb1_entry: true },
    { id: 'c_mfan', signal_time: 1700001004, source: 'live', symbol: 'KQ.i@F', name: '己', micro_tf: '60m', direction: 'long', trigger_dt: '2026-11-06 13:00', pairs: [{ macro_tf: '60m' }], status: 'todo', label: null, is_mfan_entry: true },
    { id: 'c_mchan', signal_time: 1700001005, source: 'live', symbol: 'KQ.i@G', name: '庚', micro_tf: '120m', direction: 'short', trigger_dt: '2026-11-06 14:00', pairs: [{ macro_tf: '120m' }], status: 'todo', label: null, is_mchan_entry: true },
  ];
  ui.state.list.cards.push(...trackCards);
  for (const [trk, cid] of [['drl', 'c_drl'], ['se2', 'c_se2'], ['sb1', 'c_sb1'], ['mfan', 'c_mfan'], ['mchan', 'c_mchan']]) {
    ui.state.filters.track = trk;
    assert.deepEqual(JSON.parse(JSON.stringify(ui.visible().map(c => c.id))), [cid], `track filter ${trk} selects only ${cid}`);
  }
  ui.state.filters.track = 'r48';
  const r48Ids = JSON.parse(JSON.stringify(ui.visible().map(c => c.id)));
  for (const c of trackCards) assert.equal(r48Ids.includes(c.id), false, `r48 excludes ${c.id}`);
  el('modelReviewQueue').listeners.click({ target: { closest: s => s === '[data-mr-filter]' ? { dataset: { mrFilter: 'track', mrValue: 'all' } } : null } });
  for (const badge of ['🎯DRL', '📐S-E2', '⚡S-B1', '🌈M1', '🛤️M2']) {
    assert.ok(el('modelReviewQueue').innerHTML.includes(badge), `queue row renders ${badge} badge`);
  }

  // On-chart machine signal lookup & nearby signal check (prevents accidentally re-annotating already-signaled bars as missed signals)
  assert.match(index, /id="showModelSignalsOnChart"/, 'chart has toggle for persistent model signals');
  const sigsA = ui.signalsFor('tianqin:KQ.i@A', '10m');
  assert.equal(sigsA.length, 1);
  assert.equal(sigsA[0].id, 'live_A_10m_1700000000_short');
  assert.equal(ui.findNearbySignal('KQ.i@A', '10m', 1700000000, [1699999400, 1700000000, 1700000600])?.offset, 0);
  assert.equal(ui.findNearbySignal('KQ.i@A', '10m', 1700000600, [1699999400, 1700000000, 1700000600])?.offset, -1);
  assert.equal(ui.findNearbySignal('KQ.i@A', '10m', 1700009999, [1699999400, 1700000000, 1700000600, 1700009999]), null);

  // Banner badges render for all 5 tracks when a tagged card is opened.
  ui.state.list.cards.push({ id: 'c_all_tracks', signal_time: 1700001006, source: 'live', symbol: 'KQ.i@H', name: '辛', micro_tf: '30m', direction: 'long', trigger_dt: '2026-11-06 15:00', pairs: [{ macro_tf: '30m' }], status: 'todo', label: null, is_drl_entry: true, is_se2_entry: true, is_sb1_entry: true, is_mfan_entry: true, is_mchan_entry: true });
  el('modelReviewQueue').listeners.click({ target: { closest: s => s === '[data-mr-card]' ? { dataset: { mrCard: 'c_all_tracks' } } : null } });
  await new Promise(r => setTimeout(r, 0)); await new Promise(r => setTimeout(r, 0));
  for (const bBadge of ['🎯DRL下钻', '📐S-E2严选', '⚡S-B1日内', '🌈M1扇形', '🛤️M2轨道']) {
    assert.ok(el('modelReviewBanner').innerHTML.includes(bBadge), `banner renders ${bBadge} badge`);
  }

  await ui.exit();
  assert.equal(el('modelReviewQueue').hidden, true);
  assert.equal(el('modelReviewOpenWbBtn').hidden, true, 'the top-bar button hides when leaving the mode');
  assert.deepEqual(loads[loads.length - 1], { exit: true }, 'leaving the mode reloads normal data');
  console.log('model review frontend ok');
})().catch(err => { console.error(err); process.exit(1); });
