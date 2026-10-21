const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor(tag = 'div') { this.tagName = tag.toUpperCase(); this.children = []; this.classList = { toggle() {} }; this.value = ''; this.disabled = false; this.checked = false; this.attributes = {}; }
  replaceChildren(...children) { this.children = children; if (this.tagName === 'SELECT') this.value = children[0]?.value ?? ''; }
  append(...children) { this.children.push(...children); }
  add(child) { this.append(child); }
  setAttribute(key, value) { this.attributes[key] = value; }
  querySelectorAll(selector) { const tag = selector.toUpperCase(); return this.children.flatMap(child => child instanceof Element ? [...(child.tagName === tag ? [child] : []), ...child.querySelectorAll(selector)] : []); }
}
class Option { constructor(text, value) { this.text = text; this.value = value; } }

(async () => {
  const ids = ['contracts', 'indexes', 'product', 'year', 'month', 'save', 'status', 'saveAdd', 'contractPreview'];
  const elements = Object.fromEntries(ids.map(id => [id, new Element(id === 'product' || id === 'year' || id === 'month' ? 'select' : 'div')]));
  const document = { getElementById: id => elements[id], createElement: tag => new Element(tag) };
  const html = fs.readFileSync('research-ui/static/tianqin-scope.html', 'utf8');
  const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
  let scope = {
    version: 'v1', contracts: [
      { symbol: 'DCE.a2701', name: '豆一 A2701', contract_month: '2027-01', enabled: true },
      { symbol: 'SHFE.rb2701', name: '螺纹钢 RB2701', contract_month: '2027-01', enabled: true },
    ], indexes: [], products: [{ exchange: 'DCE', product: 'a', name: '豆一' }], year_options: [2026, 2027, 2028],
  };
  const posts = [];
  let rejectNext = false;
  const fetch = async (_url, options = {}) => {
    if (!options.method) return { ok: true, json: async () => structuredClone(scope) };
    const payload = JSON.parse(options.body); posts.push(payload);
    if (rejectNext) { rejectNext = false; return { ok: false, json: async () => ({ error: 'fixture failure' }) }; }
    const removed = new Set(payload.remove_contracts || []);
    scope.contracts = scope.contracts.filter(item => !removed.has(item.symbol));
    for (const item of scope.contracts) item.enabled = payload.enabled_contracts.includes(item.symbol);
    if (payload.add) {
      const suffix = payload.add.contract_month.slice(2).replace('-', '');
      const added = { symbol: `DCE.${payload.add.product}${suffix}`, name: '豆一 A2812', contract_month: payload.add.contract_month, enabled: true };
      scope.contracts.push(added);
    }
    scope.version += 'x';
    return { ok: true, json: async () => ({ scope: structuredClone(scope), changed: true }) };
  };
  const context = { document, Option, fetch, Map, Set, Error, console };
  vm.runInNewContext(script, context);
  await new Promise(resolve => setImmediate(resolve));

  const boxes = () => elements.contracts.querySelectorAll('input');
  const deleteButtons = () => elements.contracts.querySelectorAll('button');
  boxes()[1].checked = false; // An unsaved checkbox draft.
  elements.product.value = 'DCE|a'; elements.year.value = '2028'; elements.month.value = '12';
  await deleteButtons()[0].onclick();
  assert.deepEqual(posts[0].enabled_contracts, ['SHFE.rb2701']);
  assert.deepEqual(posts[0].remove_contracts, ['DCE.a2701']);
  assert.equal(boxes()[0].checked, false, 'deletion retains another row checkbox draft');
  assert.equal(elements.product.value, 'DCE|a', 'deletion retains the unfinished add form');
  assert.equal(elements.year.value, '2028'); assert.equal(elements.month.value, '12');

  elements.saveAdd.onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(posts[1].add.contract_month, '2028-12');
  assert.equal(boxes()[0].checked, false, 'addition retains checkbox drafts');
  assert.equal(elements.product.value, '', 'successful add clears the form');

  elements.product.value = 'DCE|a'; elements.year.value = '2027'; elements.month.value = '11';
  rejectNext = true; elements.saveAdd.onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(elements.product.value, 'DCE|a', 'failed add keeps the form');
  assert.equal(elements.year.value, '2027'); assert.equal(elements.month.value, '11');
  assert.match(elements.status.textContent, /fixture failure/);
  console.log('Tianqin scope inline UI behavior OK');
})().catch(error => { console.error(error); process.exitCode = 1; });
