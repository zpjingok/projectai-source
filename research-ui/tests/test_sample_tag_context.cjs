const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const handlers = {}, menuHandlers = {};
let menu, menuRemoved = false, patches = [];
const row = { dataset: { tagSample: 'S-0001' } };
const samples = [
  { id: 'S-0001', revision: 2, research_meta: { groups: ['custom'], family: 'preserve' } },
  { id: 'S-0002', revision: 1, research_meta: { groups: [] } },
];
const strategy = { id: 'STR-V2-0012', research_object: 'ma' };
const app = { strategy, samples };
const document = {
  readyState: 'complete', activeElement: null,
  getElementById: id => id === 'sampleList' ? { addEventListener: (type, fn) => { handlers[type] = fn; } } : null,
  addEventListener() {},
  body: { appendChild() {} },
  createElement: () => menu = {
    style: {}, setAttribute() {}, remove() { menuRemoved = true; },
    getBoundingClientRect: () => ({ width: 220, height: 260 }),
    addEventListener(type, fn) { menuHandlers[type] = fn; },
    querySelector: () => ({ focus() {} }),
  },
};
const window = {
  document, innerWidth: 300, innerHeight: 300, addEventListener() {},
  ResearchUI: { evolutionEventState: () => app },
  fetch: async (url, opts) => {
    if (!opts) return { json: async () => ({ sample: samples[0] }) };
    const body = JSON.parse(opts.body);
    patches.push({ url, body });
    samples[0] = { ...samples[0], revision: samples[0].revision + 1, research_meta: body.research_meta };
    return { ok: true, json: async () => ({ sample: samples[0] }) };
  },
  alert() {},
};
vm.runInNewContext(fs.readFileSync('research-ui/static/sample-batch.js', 'utf8'), { window, console, setTimeout, clearTimeout });
const batch = window.SampleBatch;
batch._state.ctx = { strategy, all: samples, rerender() {} };
batch._state.selected.set('unrelated', { strategyId: strategy.id, sampleId: 'S-0002' });
function open() {
  let prevented = false;
  handlers.contextmenu({ target: { closest: () => row }, clientX: 295, clientY: 295, preventDefault() { prevented = true; } });
  assert.ok(prevented);
  assert.match(menu.innerHTML, /aria-checked="true" data-context-tag="custom"/);
  assert.doesNotMatch(menu.innerHTML, /data-context-tag="AI:/);
  assert.equal(menu.style.left, '76px');
}
const settle = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  open();
  menuHandlers.click({ target: { closest: () => ({ dataset: { contextTag: '2-MAs' } }) } });
  await settle();
  assert.ok(menuRemoved);
  assert.deepEqual(patches[0].body.research_meta, { groups: ['custom', '2-MAs'], family: 'preserve' });
  assert.equal(patches[0].body.expected_revision, 2);
  assert.match(patches[0].url, /S-0001$/);
  open();
  menuHandlers.click({ target: { closest: () => ({ dataset: { contextTag: '2-MAs' } }) } });
  await settle();
  assert.deepEqual(patches[1].body.research_meta.groups, ['custom']);
  assert.equal(patches[1].body.expected_revision, 3);
  assert.equal(batch._state.selected.size, 1);
  const before = JSON.stringify(samples);
  window.fetch = async () => { throw new Error('simulated save failure'); };
  open();
  menuHandlers.click({ target: { closest: () => ({ dataset: { contextTag: '2-MAs' } }) } });
  await settle();
  assert.equal(JSON.stringify(samples), before);
  assert.equal(batch._state.tagBusy, false);
  console.log('sample tag context tests passed');
})().catch(err => { console.error(err); process.exitCode = 1; });
