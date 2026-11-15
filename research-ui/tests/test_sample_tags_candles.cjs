// K线研究的标签（ZPJ 2026-11-14）：和均线研究分开；K1/K2/K3/K>3 = K线框里几根K，加 顶分型 / 底分型 / 顺势K。
const assert = require('assert');
const path = require('path');
const store = new Map();
globalThis.localStorage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) };
const batch = require(path.join(__dirname, '..', 'static', 'sample-batch.js'));

const goodK = { id: 'STR-V2-0010', purpose: 'entry', research_object: 'candles', folder_path: '/p' };
const dangerK = { id: 'STR-V2-0013', purpose: 'exit', research_object: 'candles', folder_path: '/p' };
const sTrend = { id: 'STR-V2-0012', purpose: 'entry', research_object: 'ma', folder_path: '/p' };
const evolution = { id: 'STR-V2-0015', purpose: 'evolution', folder_path: '/p' };

assert.equal(batch.tagFamily(goodK), 'candles');
assert.equal(batch.tagFamily(dangerK), 'candles');
assert.equal(batch.tagFamily(sTrend), 'ma');
assert.equal(batch.tagFamily(evolution), 'ma', '行情演变 keeps the MA tags');

// Presets are separate: K studies never list the MA tags and the reverse.
assert.deepEqual(batch.allTags([], 'candles'), ['K1', 'K2', 'K3', 'K>3', '顶分型', '底分型', '顺势K']);
assert.deepEqual(batch.allTags([], 'ma'), ['2-MAs', '3-MAs', 'MA5-10', 'MA10-20', 'MA5-20', 'MA20-35']);
// Custom tags are remembered per family.
batch.rememberTag('长下影', 'candles');
batch.rememberTag('S-big', 'ma');
assert.ok(batch.allTags([], 'candles').includes('长下影'));
assert.ok(!batch.allTags([], 'candles').includes('S-big'));
assert.ok(batch.allTags([], 'ma').includes('S-big'));
assert.ok(!batch.allTags([], 'ma').includes('长下影'));

// Rows in a K study: counts, then the three shapes, then custom.
assert.deepEqual(batch.tagRows(['长下影', '顺势K', 'K>3', 'K1', '顶分型'], 'candles'),
  [['count', ['K>3', 'K1']], ['shape', ['顺势K', '顶分型']], ['other', ['长下影']]]);
assert.equal(batch.tagKind('K2', 'ma'), 'other', 'in an MA study "K2" is just a custom tag');

// Bar count -> tag.
assert.deepEqual([0, 1, 2, 3, 4, 9].map(batch.kCountTag), [null, 'K1', 'K2', 'K3', 'K>3', 'K>3']);
const bars = [100, 200, 300, 400, 500].map(time => ({ time }));
const box = (a, b) => ({ start_time: a, end_time: b, low: 1, high: 2 });
assert.deepEqual(batch.suggestTags({ entry_candles: box(200, 200) }, { strategy: goodK, bars }), ['K1']);
assert.deepEqual(batch.suggestTags({ entry_candles: box(200, 400) }, { strategy: goodK, bars }), ['K3']);
assert.deepEqual(batch.suggestTags({ entry_candles: box(100, 500) }, { strategy: goodK, bars }), ['K>3']);
// Counted on real bars, so a box across a session break is not inflated by clock time.
assert.deepEqual(batch.suggestTags({ entry_candles: box(100, 10000) }, { strategy: goodK, bars: bars.slice(0, 2) }), ['K2']);
// 危险K uses the exit box.
assert.deepEqual(batch.suggestTags({ exit_candles: box(300, 400), entry_candles: box(100, 100) }, { strategy: dangerK, bars }), ['K2']);
assert.deepEqual(batch.suggestTags({}, { strategy: goodK, bars }), [], 'no box -> nothing');
assert.deepEqual(batch.suggestTags({ entry_candles: box(200, 300) }, { strategy: goodK, counts: { entry_candles: 5 } }), ['K>3'], 'server count wins');
// MA studies are unchanged.
assert.deepEqual(batch.suggestTags({ ma_segments: [{ period: 5, semantic_role: 'pullback_end_evidence' }, { period: 10, semantic_role: 'pullback_end_evidence' }] }, { strategy: sTrend }), ['2-MAs', 'MA5-10']);

// A new count replaces the old one; shapes and custom tags stay. MA studies only add.
assert.deepEqual(batch.mergeSuggestion(['K1', '顶分型', '长下影'], ['K3'], 'candles'), ['K3', '顶分型', '长下影']);
assert.deepEqual(batch.mergeSuggestion(['K2'], ['K2'], 'candles'), ['K2']);
assert.deepEqual(batch.mergeSuggestion(['我的'], ['2-MAs', 'MA5-10'], 'ma'), ['我的', '2-MAs', 'MA5-10']);
assert.ok(batch.isAutoKind('K2', 'candles') && !batch.isAutoKind('顺势K', 'candles') && batch.isAutoKind('MA5-10', 'ma'));
assert.equal(batch.suggestLabel('candles'), '按K线根数建议');
assert.equal(batch.suggestLabel('ma'), '按S线笔建议');

(async () => {
  // The batch button asks the server for the count (the frozen bars are several MB per sample).
  const asked = [];
  globalThis.fetch = async url => { asked.push(url); return { ok: true, json: async () => ({ entry_candles: 2, exit_candles: null }) }; };
  const change = batch.suggestChange('candles');
  const e = { strategyId: 'STR-V2-0010', sampleId: 'S-0007' };
  assert.deepEqual(await change({ purpose: 'entry', entry_candles: box(1, 2) }, ['K>3', '顺势K'], e), ['K2', '顺势K']);
  assert.equal(asked[0], '/api/strategies/STR-V2-0010/samples/S-0007/candle-bars');
  assert.equal(await change({ purpose: 'entry' }, [], e), null, 'no K box -> skipped, no request');
  assert.equal(asked.length, 1);

  // The saved list in a K study shows the K tags in the filter bar, not the MA ones.
  const html = batch.render([{ id: 'S-0001', updated_at: '2026-11-14T01:00:00Z', research_meta: { groups: ['K2', '顶分型'] } }],
    x => '<div class="sample" data-sample="' + x.id + '"></div>', { strategy: goodK, rerender: () => {} });
  assert.match(html, /data-tag-filter="K2"/);
  console.log('ok test_sample_tags_candles');
})().catch(err => { console.error(err); process.exit(1); });
