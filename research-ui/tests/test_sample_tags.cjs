// 样本标签（ZPJ 2026-11-12）：存在 research_meta.groups；按S线笔建议时 MA3 不算；行上标签可点来筛选。
const assert = require('assert');
const path = require('path');
const batch = require(path.join(__dirname, '..', 'static', 'sample-batch.js'));

const pens = (role, ...periods) => periods.map(p => ({ period: p, semantic_role: role }));
// S-Trend S-line pens; MA3 is not counted (ZPJ).
assert.deepEqual(batch.suggestTags({ ma_segments: [...pens('pullback_end_evidence', 3, 5, 10), ...pens('trend_context', 20, 35)] }), ['2-MAs', 'MA5-10']);
assert.deepEqual(batch.suggestTags({ ma_segments: pens('pullback_end_evidence', 5, 10, 20) }), ['3-MAs', 'MA5-10-20']);
assert.deepEqual(batch.suggestTags({ ma_segments: pens('pullback_end_evidence', 10) }), ['1-MA', 'MA10']);
assert.deepEqual(batch.suggestTags({ ma_segments: pens('pullback_end_evidence', 3) }), [], 'only MA3 -> nothing to suggest');
assert.deepEqual(batch.suggestTags({ ma_segments: pens('evolution_entry_ma', 10, 20) }), ['2-MAs', 'MA10-20'], '行情演变 entry pens count too');
assert.deepEqual(batch.suggestTags({ ma_segments: pens('trend_context', 5, 10) }), [], 'trend pens are not S-line pens');

assert.deepEqual(batch.PRESET_TAGS, ['2-MAs', '3-MAs', 'MA5-10', 'MA10-20', 'MA5-20', 'MA20-35']);
assert.equal(batch.cleanTag('  我的 标签 '), '我的-标签', 'spaces / commas become "-" (groups are comma-separated elsewhere)');
assert.equal(batch.cleanTag('a,b'), 'a-b');
assert.deepEqual(batch.tagsOf({ research_meta: { groups: ['2-MAs', '', 'MA5-10'] } }), ['2-MAs', 'MA5-10']);

// Row chips render, and a tag filter hides untagged rows.
const strategy = { id: 'STR-V2-0012', purpose: 'entry', research_object: 'ma', folder_path: '/p' };
const samples = [{ id: 'S-0001', updated_at: '2026-11-12T01:00:00Z', research_meta: { groups: ['2-MAs', 'MA5-10'] } },
  { id: 'S-0002', updated_at: '2026-11-12T02:00:00Z', research_meta: { groups: ['3-MAs'] } }];
const rowHtml = x => '<div class="sample" data-sample="' + x.id + '"></div>';
let html = batch.render(samples, rowHtml, { strategy, rerender: () => {} });
assert.match(html, /data-tag-filter="MA5-10"/);
batch._state.tagFilter = new Set(['MA5-10']);
html = batch.render(samples, rowHtml, { strategy, rerender: () => {} });
assert.match(html, /data-sample="S-0001"/);
assert.doesNotMatch(html, /data-sample="S-0002"/);
batch._state.tagFilter = new Set(['2-MAs', 'MA5-10']);
html = batch.render(samples, rowHtml, { strategy, rerender: () => {} });
assert.match(html, /data-sample="S-0001"/, 'several tags = samples with all of them');
batch._state.tagFilter = new Set();
// Rows by first character: digit = MA count, MA = pair, else custom (ZPJ 2026-11-12).
assert.deepEqual(batch.tagRows(['我的', 'MA5-10', '2-MAs', 'ma10-20', '3-MAs']), [['count', ['2-MAs', '3-MAs']], ['pair', ['MA5-10', 'ma10-20']], ['other', ['我的']]]);
assert.deepEqual([batch.tagKind('1-MA'), batch.tagKind('MA20-35'), batch.tagKind('x')], ['count', 'pair', 'other']);

// Chart label clicked -> the saved list shows only that sample (ZPJ 2026-11-12).
batch._state.labelFocus = { strategyId: 'STR-V2-0012', sampleId: 'S-0002' };
html = batch.render(samples, rowHtml, { strategy, rerender: () => {} });
assert.match(html, /data-sample="S-0002"/);
assert.doesNotMatch(html, /data-sample="S-0001"/);
batch._state.labelFocus = { strategyId: 'STR-V2-0010', sampleId: 'S-0001' };
html = batch.render(samples, rowHtml, { strategy, rerender: () => {} });
assert.match(html, /data-sample="S-0001"/, 'a label of another study does not filter this list');
assert.match(html, /data-sample="S-0002"/);
batch._state.labelFocus = null;
// Deleting a preset hides it from the catalog and suggestions without changing historical samples.
const storage = new Map();
globalThis.localStorage = { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)) };
const before = JSON.stringify(samples);
assert.equal(batch.deleteTag('2-MAs', 'ma'), true);
assert.ok(!batch.allTags(samples, 'ma').includes('2-MAs'));
assert.deepEqual(batch.suggestTags({ ma_segments: pens('pullback_end_evidence', 5, 10) }), ['MA5-10']);
assert.equal(JSON.stringify(samples), before, 'historical samples are untouched');
assert.ok(batch.allTags([], 'candles').includes('K2'), 'catalog families are independent');
batch.rememberTag('2-MAs', 'ma');
assert.ok(batch.allTags(samples, 'ma').includes('2-MAs'), 'explicitly re-adding restores the tag');
assert.ok(batch.suggestTags({ ma_segments: pens('pullback_end_evidence', 5, 10) }).includes('2-MAs'));

// Non-intrusive read-only AI:* sample tags (2026-11-17): shown & filterable for real contract_id samples, isolated from userTagsOf / allTags.
assert.deepEqual(batch.aiTagsOf(samples[0], 'STR-V2-0012'), [], 'stub sample without contract_id has no synthetic AI tag');
const unstudiedReal = { id: 'S-9998', strategy_id: 'STR-V2-0012', contract_id: 'tianqin:KQ.i@DCE.p', updated_at: '2026-11-17T01:00:00Z', research_meta: { groups: ['2-MAs'] } };
const studiedReal = { id: 'S-9999', strategy_id: 'STR-V2-0012', contract_id: 'tianqin:KQ.i@DCE.p', updated_at: '2026-11-17T02:00:00Z', research_meta: { groups: ['MA5-10'] } };
batch.AI_SAMPLE_TAGS['STR-V2-0012/S-9999'] = ['AI:已精剖', 'AI:S-Trend'];
try {
  assert.deepEqual(batch.aiTagsOf(unstudiedReal), ['AI:未研究']);
  assert.deepEqual(batch.aiTagsOf(studiedReal), ['AI:已精剖', 'AI:S-Trend']);
  assert.deepEqual(batch.userTagsOf(studiedReal), ['MA5-10'], 'userTagsOf never includes AI:*');
  assert.deepEqual(batch.tagsOf(studiedReal), ['MA5-10', 'AI:已精剖', 'AI:S-Trend']);
  assert.ok(!batch.allTags([studiedReal, unstudiedReal], 'ma').includes('AI:已精剖'), 'allTags for user editor excludes AI:*');
  assert.equal(batch.tagKind('AI:已精剖', 'ma'), 'ai');
  assert.deepEqual(batch.tagRows(['MA5-10', 'AI:已精剖'], 'ma'), [['pair', ['MA5-10']], ['ai', ['AI:已精剖']]]);
  batch._state.tagFilter = new Set(['AI:已精剖']);
  const filteredHtml = batch.render([unstudiedReal, studiedReal], rowHtml, { strategy, rerender: () => {} });
  assert.match(filteredHtml, /data-sample="S-9999"/);
  assert.doesNotMatch(filteredHtml, /data-sample="S-9998"/);
  assert.match(filteredHtml, /data-tag-filter="AI:已精剖"/);
  batch._state.tagFilter = new Set(['AI:未研究']);
  const unstudiedHtml = batch.render([unstudiedReal, studiedReal], rowHtml, { strategy, rerender: () => {} });
  assert.match(unstudiedHtml, /data-sample="S-9998"/);
  assert.doesNotMatch(unstudiedHtml, /data-sample="S-9999"/);
  batch._state.tagFilter = new Set();
} finally {
  delete batch.AI_SAMPLE_TAGS['STR-V2-0012/S-9999'];
}
console.log('ok test_sample_tags');
