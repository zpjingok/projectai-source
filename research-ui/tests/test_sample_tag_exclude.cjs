const assert = require('node:assert/strict');
const batch = require('../static/sample-batch.js');
const strategy = { id: 'STR-V2-test', purpose: 'entry', research_object: 'candles' };
const groups = tags => ({ research_meta: { groups: tags } });
const samples = [
  { id: 'a', ...groups(['AI:已精剖', 'K1']) },
  { id: 'b', ...groups(['K1']) },
  { id: 'c', ...groups(['K2']) },
  { id: 'd', ...groups([]) },
  { id: 'e', contract_id: 'tianqin:x', ...groups([]) },
];
batch._state.ctx = { strategy };
const ids = () => samples.filter(batch.matchesTagFilters).map(x => x.id);
batch._state.tagExclude.add('AI:*');
batch._state.tagExclude.add('K1');
assert.deepEqual(ids(), ['c', 'd']);
batch._state.tagExclude.delete('AI:*');
batch._state.tagFilter.add('AI:未研究');
assert.deepEqual(ids(), ['e'], 'automatic not-yet-researched tag participates');
batch._state.tagFilter.clear();
batch._state.tagExclude.clear();
batch._state.tagFilter.add('K1');
batch._state.tagExclude.add('AI:*');
assert.deepEqual(ids(), ['b']);
batch._state.tagFilter.clear();
batch._state.tagExclude = new Set(['K1']);
const html = batch.render(samples, x => '<div data-sample="' + x.id + '"></div>', { strategy });
assert.doesNotMatch(html, /data-sample="[ab]"/);
assert.match(html, /data-sample="c"/);
batch.render(samples, () => '', { strategy: { id: 'other' } });
assert.equal(batch._state.tagExclude.size, 0, 'switching studies resets both kinds of filter');
console.log('sample tag exclusion tests passed');
