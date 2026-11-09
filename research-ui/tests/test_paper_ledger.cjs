const assert = require('node:assert/strict');
const fs = require('node:fs');
const api = require('../static/paper-ledger.js');

const row = (id, extra) => ({ position_id: id, signal_id: 'SIG-' + id, symbol: 'KQ.i@DCE.p', name: '棕榈油加权指数', timeframe: '10m',
  macro_tf: '60m', pair: '60m→10m', direction: 'short', status: 'closed', entry_time: 100, entry_dt: '11-01 10:00',
  exit_time: 200, ret_r: 0, exit_reason: 'sl_normal', bars_held: 3, ...extra });
const rows = [
  row('a', { ret_r: -1, exit_time: 300 }),
  row('b', { ret_r: 3.5, exit_time: 100, exit_reason: 'mfe_decel_exit' }),
  row('c', { ret_r: -1, exit_time: 200, direction: 'long', pair: '120m→10m' }),
  row('d', { ret_r: 0.2, status: 'open', exit_time: null, exit_reason: 'open' }),
];

const s = api.stats(rows);
assert.equal(s.n, 3, 'open trades are not counted as closed');
assert.equal(s.wins, 1);
assert.ok(Math.abs(s.sum - 1.5) < 1e-9);
assert.ok(Math.abs(s.avg - 0.5) < 1e-9);

const eq = api.equity(rows);
assert.deepEqual(eq.points.map(p => p.v), [3.5, 2.5, 1.5], 'equity is cumulative R in exit-time order');
assert.equal(eq.maxDD, 2, 'max drawdown is the largest peak-to-trough drop');

const byDir = Object.fromEntries(api.groupStats(rows, r => r.direction));
assert.equal(byDir.short.n, 2);
assert.equal(byDir.long.n, 1);
assert.equal(byDir.long.sum, -1);

assert.equal(api.filterRows(rows, { dir: 'long', status: 'all', pair: 'all', symbol: 'all' }).length, 1);
assert.equal(api.filterRows(rows, { dir: 'all', status: 'open', pair: 'all', symbol: 'all' }).length, 1);
assert.equal(api.filterRows(rows, { dir: 'all', status: 'all', pair: '120m→10m', symbol: 'all' }).length, 1);

// Rendering: stat cards, filter buttons and "看图" opening the signal.
const container = { innerHTML: '', onclick: null, onchange: null };
let opened = null;
api.render(container, { model_version: { run: '43', entry_mode: 'S4B_pure_sync' }, updated_at: '2026-11-08T10:00:00+08:00', rows }, { onOpen: id => { opened = id; } });
assert.match(container.innerHTML, /Win rate/);
assert.match(container.innerHTML, /\+1\.50R/, 'sum R is shown');
assert.match(container.innerHTML, /-2\.00R/, 'max drawdown is shown as a negative R');
assert.match(container.innerHTML, /data-pl-open="SIG-a"/);
container.onclick({ target: { closest: sel => sel === '[data-pl-open]' ? { dataset: { plOpen: 'SIG-b' } } : null } });
assert.equal(opened, 'SIG-b', 'clicking 看图 opens that signal');
container.onclick({ target: { closest: sel => sel === '[data-pl-filter]' ? { dataset: { plFilter: 'dir', plValue: 'long' } } : null } });
assert.equal(api.filters.dir, 'long', 'filter buttons update the shared filter');
assert.match(container.innerHTML, /笔数[\s\S]*?pl-stat-v">1</, 'after filtering only the long trade is counted');
api.filters.dir = 'all';

// Wiring: the module is served, loaded before live-monitor.js, and the panel has the stats sub-tab.
const index = fs.readFileSync('research-ui/static/index.html', 'utf8');
assert.match(index, /paper-ledger\.js(\?v=[^"]+)?"><\/script><script src="live-monitor\.js/, 'paper-ledger.js loads before live-monitor.js');
const server = fs.readFileSync('research-ui/server.py', 'utf8');
assert.match(server, /"\/paper-ledger\.js"/, 'server.py whitelists /paper-ledger.js');
assert.match(server, /\/api\/live-monitor\/ledger/, 'server.py routes the ledger endpoint');
const live = fs.readFileSync('research-ui/static/live-monitor.js', 'utf8');
assert.match(live, /data-lm-subtab="stats"/, 'the 虚拟持仓 view has a 统计 sub-tab');
assert.match(live, /api\('\/api\/live-monitor\/ledger'\)/, 'the stats tab reads the full ledger');
console.log('paper ledger ok');
