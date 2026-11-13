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

// Return % (ZPJ 2026-11-09): R x initial risk / entry; equals the price move entry -> exit on gross R.
const pr = (id, extra) => row(id, { entry_price: 100, sl_price: 102, ...extra });  // short, risk 2 = 2% of entry
assert.ok(Math.abs(api.pctOf(pr('p1', { ret_r: 1.5, exit_price: 97 })) - 3) < 1e-9, 'short 100 -> 97 is +3%, = 1.5R x 2%');
assert.ok(Math.abs(api.pctOf(pr('p2', { ret_r: -1, exit_price: 102 })) + 2) < 1e-9);
assert.ok(Math.abs(api.pctOf(row('p3', { entry_price: 50, exit_price: 51, direction: 'long', ret_r: null })) - 2) < 1e-9, 'no stop price: plain price move');
const sp = api.stats([pr('p1', { ret_r: 1.5, exit_price: 97 }), pr('p2', { ret_r: -1, exit_price: 102 })]);
assert.ok(Math.abs(sp.sumPct - 1) < 1e-9 && Math.abs(sp.avgPct - 0.5) < 1e-9, 'stats carry avg / sum return %');
assert.deepEqual(api.equity([pr('p1', { ret_r: 1.5, exit_price: 97, exit_time: 1 }), pr('p2', { ret_r: -1, exit_price: 102, exit_time: 2 })], 'gross', 'pct').points.map(p => Math.round(p.v * 100) / 100), [3, 1], 'the equity curve can run in %');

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

// Forward vs replay (ZPJ 2026-11-13): default view = forward only (entered on/after the forward start day).
assert.equal(api.filters.scope, 'forward');
const dated = [row('f1', { entry_dt: '2026-11-10 09:00' }), row('f2', { entry_dt: '2026-11-08 21:00' }), row('f3', { entry_dt: '2025-03-01 10:00' })];
assert.deepEqual(api.scopeRows(dated, 'forward', '2026-11-09').map(r => r.position_id), ['f1']);
assert.deepEqual(api.scopeRows(dated, 'replay', '2026-11-09').map(r => r.position_id), ['f2', 'f3']);
assert.equal(api.scopeRows(dated, 'all', '2026-11-09').length, 3);
// The 🛡️+2R tag follows the trade's real peak, not leg1_closed (set on almost every row).
assert.equal(api.reached2R({ best_fav_r: 2.1, leg1_closed: true }), true);
assert.equal(api.reached2R({ best_fav_r: 0, leg1_closed: true }), false);
api.filters.scope = 'all';   // the rows below carry no year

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

// Run 48 exit reasons, sub-branch breakdown, Unified account mode, Net 1t R basis, and time-window filtering.
const r48Rows = [
  row('r1', { ret_r: 3.2, net_ret_r: 3.0, best_fav_r: 4.1, leg1_closed: true, exit_reason: 'leg2_ma20_cross', sub_branch: 'Min3_5MA', in_unified: true, entry_time: 1000, exit_time: 1500, entry_dt: '2026-10-01 10:00' }),
  row('r2', { ret_r: -0.4, net_ret_r: -0.6, best_fav_r: 1.1, leg1_closed: false, exit_reason: 'stagnant_no2r_48', sub_branch: 'M35_Unlock', in_unified: false, entry_time: 1000 + 40 * 86400, exit_time: 1000 + 41 * 86400, entry_dt: '2026-11-08 10:00' }),
];
api.render(container, { model_version: { run: '48', entry_mode: 'D3_Minimal_Combo', exit_mode: 'X2_stag48_unlim_runner' }, updated_at: '2026-11-09T10:00:00+08:00', rows: r48Rows }, {});
assert.match(container.innerHTML, /二仓破MA20止盈/, 'Run 48 leg2_ma20_cross renders Chinese label');
assert.match(container.innerHTML, /48根未达2R清理/, 'Run 48 stagnant_no2r_48 renders Chinese label');
assert.match(container.innerHTML, /按入场子分支/, 'By sub-branch breakdown is rendered');
assert.match(container.innerHTML, /Min3_5MA 深扇区3参数耦合/);
assert.equal(api.filterRows(r48Rows, { ...api.filters, account: 'unified' }).length, 1, 'Unified filter excludes overlapping cross-TF trades');
assert.equal(api.filterRows(r48Rows, { ...api.filters, window: '30d' }).length, 1, '30d window keeps only the recent month');
assert.equal(api.filterRows(r48Rows, { ...api.filters, window: '90d' }).length, 2, '90d window keeps 3 months');
assert.ok(Math.abs(api.stats(r48Rows, 'net').sum - 2.4) < 1e-9, 'net basis uses net_ret_r');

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
