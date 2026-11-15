// 行情演变：同一段行情在几个周期各存一个样本，用同一事件编号串起来（static/evolution-event.js + sample-batch.js）
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ui = path.join(__dirname, '..');
const evo = require('../static/evolution-event.js');
const batch = require('../static/sample-batch.js');
const app = fs.readFileSync(path.join(ui, 'static', 'app.js'), 'utf8');
const index = fs.readFileSync(path.join(ui, 'static', 'index.html'), 'utf8');
const server = fs.readFileSync(path.join(ui, 'server.py'), 'utf8');

// Wiring.
assert.match(index, /sample-batch\.js(\?v=[^"]+)?"><\/script><script src="evolution-event\.js(\?v=[^"]+)?"><\/script>/, 'evolution-event.js loads after sample-batch.js');
assert.match(index, /id="evolutionEventPanel"/, 'panel slot in the evolution tools');
assert.match(index, /<svg id="evolutionEventLayer"[^>]*><\/svg>(<svg id="evolutionPartsLayer"[^>]*><\/svg>)?<svg id="savedSampleLayer"/, 'band layer sits under the saved-sample layer');
assert.match(server, /"\/evolution-event\.js"/, 'server.py whitelists /evolution-event.js');
assert.match(app, /function drawAnnotations\(redrawMA=true\)\{window\.EvolutionEvent\?\.drawBands\?\.\(\);/, 'bands redraw with every overlay redraw');
assert.match(app, /window\.ResearchUI=\{evolutionEventState:\(\)=>state,openListedSample,renderEvolutionTools,drawAnnotations,/, 'app exposes what the module needs');
assert.match(app, /await openListedSample\(s\);\}\);/, 'list rows open samples through the shared function');

// Event key: event_id, or the sample's own full name.
assert.equal(evo.eventKey({ id: 'S-0012', research_meta: { event_id: '' } }, 'STR-V2-0015'), 'STR-V2-0015/S-0012');
assert.equal(evo.eventKey({ id: 'S-0013', research_meta: { event_id: ' STR-V2-0015/S-0012 ' } }, 'STR-V2-0015'), 'STR-V2-0015/S-0012');

// Range: every pen and K box; the end runs to that bar's close.
const first = { id: 'S-0012', timeframe: '60m', contract_id: 'tianqin:A', research_meta: { event_id: '' }, updated_at: '2026-11-10T01:00:00Z',
  ma_segments: [{ start_time: 1000, end_time: 9000 }, { start_time: 4000, end_time: 12000 }], entry_candles: { start_time: 500, end_time: 700 } };
const second = { id: 'S-0013', timeframe: '15m', contract_id: 'tianqin:A', research_meta: { event_id: 'STR-V2-0015/S-0012' }, updated_at: '2026-11-10T02:00:00Z',
  ma_segments: [{ start_time: 3000, end_time: 15000 }] };
const other = { id: 'S-0014', timeframe: '15m', contract_id: 'tianqin:A', research_meta: { event_id: '' }, updated_at: '2026-11-10T03:00:00Z', ma_segments: [{ start_time: 1, end_time: 2 }] };
const elsewhere = { id: 'S-0015', timeframe: '5m', contract_id: 'tianqin:B', research_meta: { event_id: 'STR-V2-0015/S-0012' }, ma_segments: [{ start_time: 1, end_time: 2 }] };
assert.deepEqual(evo.sampleRange(first), { start: 500, end: 12000 + 3600 });
assert.equal(evo.sampleRange({ timeframe: '5m' }), null);
const list = evo.members([first, second, other, elsewhere, { ...second, id: 'S-0099', deleted: true }], 'STR-V2-0015/S-0012', 'STR-V2-0015', 'tianqin:A');
assert.deepEqual(list.map(x => x.id), ['S-0012', 'S-0013'], 'same event, same contract, not deleted');
assert.deepEqual(evo.groupRange(list), { start: 500, end: 15000 + 900 });

// Right pane: one row per event (most recently saved member), chips for each timeframe, big to small.
const strategy = { id: 'STR-V2-0015', name: 'NiceTrend', purpose: 'evolution', folder_path: '/p/STR-V2-0015' };
const { rows, groups } = batch.collapseEvents([first, second, other], strategy);
assert.deepEqual(rows.map(x => x.id), ['S-0013', 'S-0014']);
assert.deepEqual(groups.get('S-0013').map(x => x.timeframe), ['60m', '15m']);
const html = batch.render([first, second, other], x => '<button data-sample="' + x.id + '">' + x.id + '</button>', { strategy, rerender() {} });
assert.match(html, /同段<button type="button" class="evo-tf" data-sample="S-0012"[^>]*>60m<\/button><button type="button" class="evo-tf current" data-sample="S-0013"[^>]*>15m<\/button>/);
assert.equal((html.match(/data-pick="/g) || []).length, 2, 'one checkbox per event row');
// Ticking the event row selects every member, so 复制路径 hands the AI the whole move.
batch._state.selected.clear();
batch.handleClick({ target: { closest: sel => (sel === '[data-pick]' ? { dataset: { pick: 'S-0013' } } : null) } });
assert.deepEqual([...batch._state.selected.values()].map(e => e.sampleId).sort(), ['S-0012', 'S-0013']);
batch._state.selected.clear();
// Entry / exit lists are not collapsed.
assert.equal(batch.collapseEvents([first, second], { ...strategy, purpose: 'entry' }).rows.length, 2);

// Panel and continuation, against a fake app state.
const calls = [];
const state = { strategy, contract: { id: 'tianqin:A' }, timeframe: '60m', timeframes: ['5m', '15m', '60m', '1d'], samples: [first, second, other],
  editingId: 'S-0012', draft: { research_meta: { event_id: '' } }, evolution: { title: '大趋势', evolution_direction: 'long', evolution_direction_source: 'manual' }, bars: [], chart: null };
const panel = { hidden: true, innerHTML: '', addEventListener() {} };
global.document = { readyState: 'complete', getElementById: id => (id === 'evolutionEventPanel' ? panel : null) };
global.ResearchUI = {
  evolutionEventState: () => state,
  async selectTimeframe(tf, opts) { calls.push([tf, opts]); state.timeframe = tf; state.editingId = null; state.draft = { research_meta: { event_id: '' } }; state.evolution = { title: '' }; return true; },
  renderEvolutionTools() {}, renderSamples() {}, drawAnnotations() {},
};
assert.equal(evo.currentKey(state), 'STR-V2-0015/S-0012');
evo.renderPanel();
assert.equal(panel.hidden, false);
assert.match(panel.innerHTML, /data-evo-open="S-0012"[^>]*>60m ✓/, 'the open sample timeframe is marked');
assert.match(panel.innerHTML, /data-evo-open="S-0013"[^>]*>15m ✓/, 'other marked timeframe opens its sample');
assert.match(panel.innerHTML, /data-evo-continue="1d"/, 'unmarked timeframe continues');
(async () => {
  assert.equal(await evo.continueOn('5m'), true);
  const [tf, opts] = calls[0];
  assert.equal(tf, '5m');
  assert.ok(opts.jump.visibleRange.from < 500 && opts.jump.visibleRange.to > 15900, 'view covers the whole marked range');
  assert.equal(state.draft.research_meta.event_id, 'STR-V2-0015/S-0012', 'new draft joins the event');
  assert.equal(state.evolution.title, '大趋势', 'title carried over');
  assert.equal(state.evolution.evolution_direction, 'long', 'manual direction carried over');
  assert.equal(state.evolution.narrative, undefined, 'each timeframe writes its own 总阐述');
  assert.equal(state.evolution.evolution_direction_source, 'manual', 'kept as a choice so the new timeframe does not re-suggest');
  assert.match((evo.renderPanel(), panel.innerHTML), /先画至少一笔/, 'says why save is not clickable yet');
  // An automatically suggested direction is carried too (ZPJ 2026-11-10: same direction as the first sample by default).
  Object.assign(state, { timeframe: '60m', editingId: 'S-0012', draft: { research_meta: { event_id: '' } }, evolution: { title: 't', evolution_direction: 'short', evolution_direction_source: 'auto_trend_ma' } });
  assert.equal(await evo.continueOn('1d'), true);
  assert.equal(state.evolution.evolution_direction, 'short');
  // A new unsaved case without an event shows only the hint.
  Object.assign(state, { editingId: null, draft: { research_meta: { event_id: '' } } });
  evo.renderPanel();
  assert.match(panel.innerHTML, /保存这个案例后/);
  // Right after saving a new case the editor is blank again; the panel keeps offering that case's other timeframes.
  state.sampleSaveInFlight = true; evo.renderPanel();
  const saved = { id: 'S-0020', timeframe: '5m', contract_id: 'tianqin:A', research_meta: { event_id: '' }, updated_at: '2026-11-10T05:00:00Z', ma_segments: [{ start_time: 10, end_time: 20 }] };
  state.samples = [...state.samples, saved]; evo.renderPanel();
  state.sampleSaveInFlight = null; evo.renderPanel();
  assert.equal(evo.activeKey(state), 'STR-V2-0015/S-0020');
  assert.match(panel.innerHTML, /data-evo-open="S-0020"/);
  // Starting to draw something new drops that offer.
  state.draft = { research_meta: { event_id: '' }, ma_segments: [{ start_time: 1, end_time: 2 }] };
  assert.equal(evo.activeKey(state), '');
  // A list that merely loads (no save seen) does not count as a save.
  const fresh = { ...state, strategy: { ...strategy, id: 'STR-V2-0099' }, samples: [], draft: { research_meta: { event_id: '' } } };
  global.ResearchUI.evolutionEventState = () => fresh; evo.renderPanel();
  fresh.samples = [{ ...saved, id: 'S-0001' }]; evo.renderPanel();
  assert.equal(evo.activeKey(fresh), '');
  // 其他研究里已有 → 带入 = copy the pens (mapped roles) + link the source sample (ZPJ 2026-11-10).
  const bars = Array.from({ length: 50 }, (_, i) => ({ time: 1000 + i * 900, open: 10 + i, high: 12 + i, low: 9 + i, close: 11 + i, is_complete: i < 49 }));
  const bstate = { strategy, contract: { id: 'tianqin:A' }, timeframe: '15m', timeframes: ['15m'], samples: [], rightPane: 'current', bars, chart: null,
    draft: { research_meta: { event_id: '' }, ma_segments: [{ id: 'own', period: 20, start_time: 1000 + 10 * 900, end_time: 1000 + 20 * 900, semantic_role: 'evolution_trend_ma' }] },
    savedAnnotations: [
      { strategy_id: 'STR-V2-0010', sample_id: 'S-0100', strategy_purpose: 'entry', research_object: 'candles', entry_candles: { start_time: 1000 + 15 * 900, end_time: 1000 + 17 * 900, low: 1, high: 2 }, ma_segments: [] },
      { strategy_id: 'STR-V2-0010', sample_id: 'S-0101', strategy_purpose: 'entry', research_object: 'candles', entry_candles: { start_time: 1000 + 30 * 900, end_time: 1000 + 31 * 900, low: 1, high: 2 }, ma_segments: [] },
      { strategy_id: 'STR-V2-0012', sample_id: 'S-0200', strategy_purpose: 'entry', research_object: 'ma', ma_segments: [
        { period: 20, start_time: 1000 + 12 * 900, end_time: 1000 + 18 * 900, semantic_role: 'trend_context' },
        { period: 5, start_time: 1000 + 16 * 900, end_time: 1000 + 18 * 900, semantic_role: 'pullback_end_evidence' },
        { period: 10, start_time: 1000 + 16 * 900, end_time: 1000 + 18 * 900, semantic_role: 'unclassified' }] },
      { strategy_id: 'STR-V2-0014', sample_id: 'S-0300', strategy_purpose: 'exit', research_object: 'ma', ma_segments: [{ period: 10, start_time: 1000 + 19 * 900, end_time: 1000 + 25 * 900, semantic_role: 'post_entry_evolution' }] },
      { strategy_id: 'STR-V2-0012', sample_id: 'S-0201', strategy_purpose: 'entry', research_object: 'ma', ma_segments: [{ period: 20, start_time: 1000 + 40 * 900, end_time: 1000 + 45 * 900, semantic_role: 'trend_context' }] },
      { strategy_id: 'STR-V2-0015', sample_id: 'S-0012', strategy_purpose: 'evolution', ma_segments: [{ period: 20, start_time: 1000 + 12 * 900, end_time: 1000 + 18 * 900, semantic_role: 'evolution_trend_ma' }] },
    ] };
  let dirtied = 0;
  global.ResearchUI = { evolutionEventState: () => bstate, setDirty() { dirtied++; }, drawAnnotations() {}, setRightPane() { return true; } };
  const rel = evo.relatedSamples(bstate).map(r => r.strategy_id + '/' + r.sample_id);
  assert.deepEqual(rel.sort(), ['STR-V2-0010/S-0100', 'STR-V2-0012/S-0200', 'STR-V2-0014/S-0300'].sort(), 'overlapping samples of other, non-evolution studies only');
  assert.equal(evo.relatedSamples(bstate)[0].sample_id === 'S-0100' || evo.relatedSamples(bstate)[0].sample_id === 'S-0200', true, 'nearest first');
  assert.equal(evo.bringIn('STR-V2-0012/S-0200'), true);
  assert.deepEqual(bstate.draft.ma_segments.slice(1).map(x => x.period + ':' + x.semantic_role), ['20:evolution_trend_ma', '5:evolution_entry_ma'], 'roles mapped; unclassified not copied');
  evo.bringIn('STR-V2-0014/S-0300');
  assert.equal(bstate.draft.ma_segments.at(-1).semantic_role, 'evolution_exit_ma', '入场后演变 → 离场均线笔');
  evo.bringIn('STR-V2-0010/S-0100');
  const { id: firstId, ...firstBox } = bstate.draft.entry_candles;
  assert.ok(firstId);
  assert.deepEqual(firstBox, { start_time: 1000 + 15 * 900, end_time: 1000 + 17 * 900, low: 9 + 15, high: 12 + 17, note: '' }, 'box re-measured on the current bars');
  bstate.draft.research_meta.linked_samples.push('x'); bstate.draft.research_meta.linked_samples.pop();
  bstate.savedAnnotations[1].entry_candles.start_time = 1000 + 16 * 900; bstate.savedAnnotations[1].entry_candles.end_time = 1000 + 17 * 900;  // now overlaps too
  evo.bringIn('STR-V2-0010/S-0101');
  assert.equal(bstate.draft.entry_candles.start_time, 1000 + 15 * 900, 'the first box stays the main box');
  assert.equal(bstate.draft.extra_entry_candles.length, 1, 'the next one is added beside it (全部带入)');
  assert.equal(bstate.draft.extra_entry_candles[0].start_time, 1000 + 16 * 900);
  assert.deepEqual(bstate.draft.research_meta.linked_samples, ['STR-V2-0012/S-0200', 'STR-V2-0014/S-0300', 'STR-V2-0010/S-0100', 'STR-V2-0010/S-0101']);
  assert.equal(dirtied, 4);
  // Direction: taken from a brought-in sample when not picked by hand; a hand-picked one is kept.
  const dstate = { ...bstate, evolution: { evolution_direction: 'short', evolution_direction_source: 'auto_trend_ma' }, draft: { research_meta: {}, ma_segments: [] },
    savedAnnotations: [{ ...bstate.savedAnnotations[0], direction: 'long' }] };
  global.ResearchUI.evolutionEventState = () => dstate;
  evo.bringIn('STR-V2-0010/S-0100');
  assert.deepEqual([dstate.evolution.evolution_direction, dstate.evolution.evolution_direction_source], ['long', 'manual']);
  dstate.draft = { research_meta: {}, ma_segments: [] }; dstate.savedAnnotations[0].direction = 'short';
  evo.bringIn('STR-V2-0010/S-0100');
  assert.equal(dstate.evolution.evolution_direction, 'long', 'hand-picked (or already carried) direction is not overwritten');
  global.ResearchUI.evolutionEventState = () => bstate;
  const before = bstate.draft.ma_segments.length; evo.bringIn('STR-V2-0012/S-0200');
  assert.equal(bstate.draft.ma_segments.length, before, 'bringing the same sample twice does not duplicate pens');
  // 全部带入 (ZPJ 2026-11-15): every listed sample not yet linked, once; a second click finds nothing left.
  const astate = { ...bstate, evolution: {}, draft: { research_meta: { event_id: '' }, ma_segments: [bstate.draft.ma_segments[0]] } };
  global.ResearchUI.evolutionEventState = () => astate;
  assert.equal(evo.bringAll(), 4, 'S-0100, S-0101 (moved to overlap above), S-0200, S-0300 brought in together');
  assert.deepEqual(astate.draft.research_meta.linked_samples.slice().sort(), ['STR-V2-0010/S-0100', 'STR-V2-0010/S-0101', 'STR-V2-0012/S-0200', 'STR-V2-0014/S-0300']);
  assert.equal(astate.draft.extra_entry_candles.length, 1, 'both K boxes kept');
  assert.deepEqual(astate.draft.ma_segments.slice(1).map(x => x.semantic_role).sort(), ['evolution_entry_ma', 'evolution_exit_ma', 'evolution_trend_ma']);
  assert.ok(astate.draft.entry_candles, 'the K box came along');
  assert.equal(evo.bringAll(), 0, 'nothing left to bring');
  global.ResearchUI.evolutionEventState = () => bstate;
  console.log('ok test_evolution_event');
})().catch(e => { console.error(e); process.exit(1); });
