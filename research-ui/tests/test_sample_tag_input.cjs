const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const callbacks = {}, remembered = [];
const app = { strategy: { research_object: 'candles' }, draft: { research_meta: { family: 'keep' } }, samples: [] };
const field = { value: '', addEventListener() {}, dispatchEvent() {} };
const box = { hidden: false, innerHTML: '', addEventListener(type, fn) { callbacks[type] = fn; } };
const batch = {
  cleanTag: t => t.trim(), tagFamily: () => 'candles',
  rememberTag: (t, family) => remembered.push([t, family]),
  suggestTags: () => ['K1'], allTags: () => [], visibleTags: x => x, tagRows: () => [],
};
const window = {
  SampleBatch: batch, ResearchUI: { evolutionEventState: () => app },
  document: { readyState: 'complete', getElementById: () => field, querySelectorAll: () => [box] },
};
vm.runInNewContext(fs.readFileSync('research-ui/static/sample-tags.js', 'utf8'), { window, Event: class {} });
const input = { value: '穿越均线', classList: { contains: x => x === 'sample-tag-input' } };
const key = { target: input, key: 'Enter', isComposing: true, preventDefault() {}, stopPropagation() {} };
callbacks.keydown(key);
assert.equal(field.value, '', 'IME confirmation keeps composing text out of tags');
callbacks.focusout({ target: input });
assert.equal(field.value, '穿越均线', 'leaving the field commits text before clicking save');
assert.equal(app.draft.research_meta.family, 'keep');
assert.deepEqual([...app.draft.research_meta.groups], ['穿越均线']);
assert.equal(app.draft._tagsManual, true);
assert.deepEqual(remembered, [['穿越均线', 'candles']]);
field.value = app.draft.research_meta.groups.join(', ');
window.SampleTags.render();
assert.equal(field.value, '穿越均线', 'form redraw preserves manually added tag');
input.value = '第二个标签';
callbacks.keydown({ ...key, isComposing: false });
assert.equal(field.value, '穿越均线, 第二个标签');
callbacks.focusout({ target: input });
assert.equal(remembered.length, 2, 'Enter followed by focusout does not duplicate');
assert.deepEqual(JSON.parse(JSON.stringify(app.draft.research_meta)).groups, ['穿越均线', '第二个标签']);
console.log('sample tag input tests passed');
