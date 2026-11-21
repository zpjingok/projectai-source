const assert = require('node:assert/strict');
const ui = require('../static/paper-ledger.js');
const row = (name, r) => ({ name, symbol: 'KQ.i@DCE.p', timeframe: '10m', pair: '60m→10m', direction: 'long', status: 'closed', entry_time: 1, exit_time: 2, entry_dt: '2026-11-10 10:00', ret_r: r, net_ret_r: r - 0.1, net2t_ret_r: r - 0.2 });
const data = { shadow: { scopes: { forward: [{ name: 'Run48_Base', net2t_sum_r: 1 }, { name: 'P-G120', net2t_sum_r: 2 }, { name: 'Zero', net2t_sum_r: 0 }] }, review_memberships: { Zero: [] } }, strategyDetails: {
  Run48_Base: { scopes: { forward: [row('base-only', 1)], replay: [row('rolling-only', 8)] }, replay_rolling: true },
  'P-G120': { scopes: { forward: [row('other-only', 2)], replay: [row('other-rolling', 9)] }, replay_rolling: true },
  Zero: { scopes: { forward: [], replay: [] }, replay_rolling: true },
} };
const el = { innerHTML: '' }; const selected = [];
const handlers = { loadStrategy: () => { throw Error('should use preloaded rows'); }, onSelectStrategy: x => selected.push(x) };
assert.equal(ui.filters.basis, 'net');
ui.selectStrategy('Run48_Base'); ui.filters.scope = 'forward'; ui.render(el, data, handlers);
assert.equal(ui.filters.basis, 'net2');
assert.match(el.innerHTML, /base-only/); assert.doesNotMatch(el.innerHTML, /rolling-only|other-only/);
assert.match(el.innerHTML, /value="Zero"/); assert.match(el.innerHTML, /Net 2t/); assert.match(el.innerHTML, /前向 \+ 滚动历史/);
el.onclick({ target: { closest: sel => sel === '[data-pl-strategy]' ? { dataset: { plStrategy: 'P-G120' } } : null } });
assert.deepEqual(selected, ['P-G120']); assert.match(el.innerHTML, /other-only/); assert.doesNotMatch(el.innerHTML, /base-only|other-rolling/);
el.onclick({ target: { closest: sel => sel === '[data-pl-filter]' ? { dataset: { plFilter: 'scope', plValue: 'replay' } } : null } });
assert.match(el.innerHTML, /other-rolling/); assert.doesNotMatch(el.innerHTML, /other-only/);
assert.match(el.innerHTML, /滚动历史（前向起点前/);
Object.assign(ui.filters, {dir: 'short', status: 'open', pair: 'x', symbol: 'x', branch: 'x', window: '7d', from: '2026-01-01', to: '2026-01-02', account: 'unified', basis: 'gross'});
ui.selectStrategy('P-G120');
assert.equal(ui.filters.scope, 'replay'); // Selecting the same strategy preserves deliberate filters.
ui.selectStrategy('Run48_Base');
assert.deepEqual({ ...ui.filters }, {scope:'forward', dir:'all', status:'all', pair:'all', symbol:'all', branch:'all', window:'all', from:'', to:'', account:'all', basis:'net2', curve:'pct'});
ui.selectStrategy('__main__');
assert.equal(ui.filters.basis, 'net');
assert.equal(ui.stats([row('test', 2)], 'net2').sum, 1.8);
assert.equal(ui.stats([{ ...row('missing', 2), net2t_ret_r: null }], 'net2').n, 0);
console.log('strategy ledger ok');
