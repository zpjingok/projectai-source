const assert = require('node:assert/strict');
const fs = require('node:fs');
const api = require('../static/paper-ledger.js');
api.filters.basis = 'gross'; // These legacy fixtures contain only gross returns.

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
assert.match(container.innerHTML, /data-pl-row="\d+"/);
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

// Shadow X-CH3 column, Cap-7 portfolios, and standalone strategy leaderboard rendering.
const shadowSample = {
  updated_at: '2026-11-17T18:52:06+08:00',
  forward_freeze_date: '2026-11-09',
  decision_ref: 'D-56 / D-65',
  scopes: {
    forward_since_2026_11_09: [
      { name: 'Run48_Base', open: [{signal_id: 'SHADOW-OPEN', name:'沪锡', direction:'short', micro_tf:'10m'}], closed_count: 4, open_count: 1, open_unbreakeven_count: 1, peak_unbreakeven_positions: 2, win_rate_net2t_pct: 50, net1t_sum_r: 1.5, net2t_sum_r: 1.2, net2t_avg_r: 0.3, xch3_closed_count: 3, xch3_net2t_sum_r: 2.1, xch3_net2t_avg_r: 0.7 },
      { name: 'S-E2_2L3L', closed_count: 2, open_count: 0, open_unbreakeven_count: 0, peak_unbreakeven_positions: 1, win_rate_net2t_pct: 100, net1t_sum_r: 2.0, net2t_sum_r: 1.8, net2t_avg_r: 0.9, xch3_closed_count: 2, xch3_net2t_sum_r: 1.9, xch3_net2t_avg_r: 0.95 },
    ],
    rolling_window: [
      { name: 'Run48_Base', closed_count: 8, open_count: 1, win_rate_net2t_pct: 50, net2t_sum_r: 3.1, net2t_avg_r: 0.39, xch3_closed_count: 7, xch3_net2t_sum_r: 3.5 },
    ],
  },
  portfolios: {
    forward_since_2026_11_09: [
      {
        name: 'PORT_Core3_XCH3_Cap7',
        role: 'primary',
        exit_scheme: 'X-CH3_strict_causal',
        closed_count: 5,
        open_count: 1,
        open_unbreakeven_count: 1,
        peak_unbreakeven_positions: 4,
        skipped_by_cap_count: 2,
        win_rate_net2t_pct: 60.0,
        gross_sum_r: 4.5,
        net1t_sum_r: 4.1,
        net2t_sum_r: 3.7,
        net2t_avg_r: 0.74,
        delta_vs_X0_Cap7_net2t_r: 0.9,
        open: [{ symbol: 'KQ.i@CU', name: '沪铜加权指数', direction: 'long', micro_tf: '10m', branch: 'G1_Sync', bars_held: 2, strategy_source: 'P-H05' }],
      },
    ],
    rolling_window: [
      {
        name: 'PORT_Core3_XCH3_Cap7',
        closed_count: 12,
        open_count: 1,
        open_unbreakeven_count: 1,
        peak_unbreakeven_positions: 5,
        skipped_by_cap_count: 3,
        win_rate_net2t_pct: 58.3,
        net2t_sum_r: 6.4,
        net2t_avg_r: 0.53,
        delta_vs_X0_Cap7_net2t_r: 1.4,
      },
    ],
  },
  standalone_leaderboard: [
    {
      name: 'S-E2_2L3L',
      desc: 'S-trend 严选二三阶段',
      span_years: 6.8,
      hist_n: 312,
      ann_d57_pct: 14.2,
      ann_2t_pct: 12.8,
      max_dd_pct: 5.1,
      win_rate_pct: 44.5,
      payoff_ratio: 2.05,
      fwd_x0_closed: 2,
      fwd_xch3_closed: 2,
      fwd_open: 0,
      fwd_x0_net2t_sum_r: 1.8,
      fwd_xch3_net2t_sum_r: 1.9,
      roll_xch3_closed: 25,
      roll_xch3_net2t_sum_r: 11.4,
    },
  ],
};
api.render(container, { model_version: { run: '48', entry_mode: 'D3_Minimal_Combo', exit_mode: 'X2_stag48_unlim_runner' }, updated_at: '2026-11-09T10:00:00+08:00', rows: r48Rows, shadow: shadowSample }, {});
assert.match(container.innerHTML, /<details class="pl-shadow-open-details"><summary>影子在途持仓（1）/, 'shadow positions start collapsed');
assert.match(container.innerHTML, /data-pl-open="SHADOW-OPEN"/, 'collapsed positions retain chart action');
assert.ok(container.innerHTML.indexOf('pl-detail-panel') < container.innerHTML.indexOf('pl-portfolios'), 'selected strategy details precede portfolios');
assert.match(container.innerHTML, /严格因果 X-CH3 净R（已平）/, 'shadow table shows strict-causal X-CH3 column');
assert.match(container.innerHTML, /Shadow portfolios \(Cap-7\)/, 'renders Cap-7 shadow portfolios section');
assert.match(container.innerHTML, /PORT_Core3_XCH3_Cap7/, 'renders PORT_Core3_XCH3_Cap7 row');
assert.match(container.innerHTML, /P-H05/, 'renders Cap-7 open chip strategy_source');
assert.match(container.innerHTML, /Standalone strategy leaderboard/, 'renders standalone strategy leaderboard section');
assert.match(container.innerHTML, /S-E2_2L3L/, 'renders S-E2_2L3L on leaderboard');

// Wiring: the module is served, loaded before live-monitor.js, and the panel has the stats sub-tab.
const index = fs.readFileSync('research-ui/static/index.html', 'utf8');
assert.match(index, /paper-ledger\.js(\?v=[^"]+)?"><\/script><script src="live-monitor\.js/, 'paper-ledger.js loads before live-monitor.js');
const server = fs.readFileSync('research-ui/server.py', 'utf8');
assert.match(server, /"\/paper-ledger\.js"/, 'server.py whitelists /paper-ledger.js');
assert.match(server, /\/api\/live-monitor\/ledger/, 'server.py routes the ledger endpoint');
const live = fs.readFileSync('research-ui/static/live-monitor.js', 'utf8');
assert.match(live, /data-lm-subtab="stats"/, 'the 虚拟持仓 view has a 统计 sub-tab');
assert.match(live, /api\('\/api\/live-monitor\/ledger'\)/, 'the stats tab reads the full ledger');
assert.match(live, /api\('\/api\/live-monitor\/shadow-ledgers'\)/, 'refreshLedger reads /api/live-monitor/shadow-ledgers');
console.log('paper ledger ok');

// The actual R denominator may differ from the stop distance.
assert.equal(api.pctOf(pr('risk', { risk_points: 5, net_ret_r: 2 }), 'net'), 10);
assert.ok(Number.isNaN(api.pctOf(pr('bad-risk', { risk_points: null, net_ret_r: 2 }), 'net')));
const sortShadow = { scopes: { forward_since_2026_11_09: [
  { name: 'neg', net2t_sum_pct: -2, net2t_sum_r: 3 },
  { name: 'missing', net2t_sum_pct: null, net2t_sum_r: null },
  { name: 'zero', net2t_sum_pct: 0, net2t_sum_r: -1 },
  { name: 'tie1', net2t_sum_pct: 3, net2t_sum_r: 2 },
  { name: 'tie2', net2t_sum_pct: 3, net2t_sum_r: 2 },
] } };
const sortData = { rows: [pr('main', { entry_dt: '2026-11-10', net_ret_r: 2, risk_points: 5 })], shadow: sortShadow };
api.render(container, sortData, {});
const order = () => [...container.innerHTML.matchAll(/<b>(neg|missing|zero|tie1|tie2)<\/b>/g)].map(x => x[1]);
const clickSort = key => container.onclick({ target: { closest: selector => selector === '[data-pl-sort]' ? { dataset: { plSort: key } } : null } });
assert.match(container.innerHTML, /\+10\.00% <span class="pl-zh">\(1t\)/);
assert.deepEqual(order(), ['neg', 'missing', 'zero', 'tie1', 'tie2']);
clickSort('net2t_sum_pct');
assert.deepEqual(order(), ['neg', 'zero', 'tie1', 'tie2', 'missing']);
assert.match(container.innerHTML, /aria-sort="ascending"[^>]*><button[^>]*data-pl-sort="net2t_sum_pct"/);
assert.ok(container.innerHTML.indexOf('Run48 主模型（原账本）') < container.innerHTML.indexOf('<b>neg</b>'));
clickSort('net2t_sum_pct');
assert.deepEqual(order(), ['tie1', 'tie2', 'zero', 'neg', 'missing']);
clickSort('net2t_sum_pct');
assert.deepEqual(order(), ['neg', 'missing', 'zero', 'tie1', 'tie2']);
clickSort('net2t_sum_pct');
clickSort('net2t_sum_r');
assert.deepEqual(order(), ['zero', 'tie1', 'tie2', 'neg', 'missing']);
api.render(container, { ...sortData, rows: [...sortData.rows, pr('partial', { entry_dt: '2026-11-10', net_ret_r: null })] }, {});
assert.match(container.innerHTML, /— <span class="pl-zh">\(1t\)/, 'incomplete main returns stay unknown');
assert.match(container.innerHTML, /🧪 预备役前向观察区[\s\S]*当前暂无活跃预备役策略/, 'empty incubator placeholder renders at bottom');

// Incubator section: strategy summary (count, net2t win rate, net2t sum R) and click-to-chart jump.
let incOpened = null;
const incSample = {
  updated_at: '2026-11-22T00:10:00+08:00',
  strategies: [{
    id: 'cand_ma102035',
    label: 'F3启动',
    start_date: '2026-11-21',
    exit_scheme: 'X-CH3_StepBE',
    timeframes: ['60m', '120m'],
    forward_closed: 2,
    forward_open: 1,
    forward_net_r: 1.5,
    forward_net_2t_r: 1.4,
  }],
  signals: [
    { id: 'inc:cand_ma102035:KQ.i@DCE.p:60m:1763700000:long', strategy_id: 'cand_ma102035', label: 'F3启动', symbol: 'KQ.i@DCE.p', micro_tf: '60m', direction: 'long', signal_time: 1763700000, trigger_dt: '2026-11-21 10:00', is_forward: true, model: { status: 'closed', reason: 'sl_normal', R: 2.5, net_2t_r: 2.45 }, result: { status: 'closed', R: 2.5, net_2t_r: 2.45 } },
    { id: 'inc:cand_ma102035:KQ.i@DCE.jm:60m:1763690000:short', strategy_id: 'cand_ma102035', label: 'F3启动', symbol: 'KQ.i@DCE.jm', micro_tf: '60m', direction: 'short', signal_time: 1763690000, trigger_dt: '2026-11-21 08:00', is_forward: true, model: { status: 'closed', reason: 'sl_normal', R: -1.0, net_2t_r: -1.05 }, result: { status: 'closed', R: -1.0, net_2t_r: -1.05 } },
  ],
};
api.render(container, { ...sortData, incubator: incSample }, { onOpen: (id, rowMeta) => { incOpened = { id, rowMeta }; } });
assert.match(container.innerHTML, /F3启动[\s\S]*cand_ma102035[\s\S]*50\.0%[\s\S]*\+1\.40R/, 'incubator summary shows label, win rate, and net2t R');
container.onclick({ target: { closest: sel => sel === '[data-pl-inc-idx]' ? { dataset: { plIncIdx: '0' } } : null } });
assert.deepEqual(incOpened, {
  id: 'inc:cand_ma102035:KQ.i@DCE.p:60m:1763700000:long',
  rowMeta: { symbol: 'KQ.i@DCE.p', timeframe: '60m', signal_time: 1763700000 },
});

// Whole-row click support (<tr data-pl-strategy>), extended sort columns, overview filter/search, and unified openRows scope.
const extShadow = {
  updated_at: '2026-11-25T06:00:00+08:00',
  forward_freeze_date: '2026-11-09',
  scopes: {
    forward_since_2026_11_09: [
      { name: 'StratA', closed_count: 10, open_count: 1, net2t_sum_r: 2.5, xch3_net2t_sum_r: 1.2 },
      { name: 'StratB', closed_count: 5, open_count: 0, net2t_sum_r: -1.4, xch3_net2t_sum_r: 4.8 },
    ],
  },
  standalone_leaderboard: [
    { name: 'StratA', desc: 'Alpha trend', ann_d57_pct: 18.0 },
    { name: 'StratB', desc: 'Beta break', ann_d57_pct: 32.0 },
  ],
};
const extRows = [
  row('o1', { status: 'open', exit_time: null, exit_reason: 'open', direction: 'long', entry_dt: '2026-11-10 09:00', net_ret_r: 0.2 }),
  row('o2', { status: 'open', exit_time: null, exit_reason: 'open', direction: 'short', entry_dt: '2026-11-10 10:00', net_ret_r: -0.1 }),
  row('c1', { status: 'closed', exit_time: 500, direction: 'long', entry_dt: '2026-11-10 11:00', net_ret_r: 1.0 }),
];
api.selectStrategy('__main__');
api.filters.scope = 'forward';
api.filters.dir = 'long';
api.render(container, { rows: extRows, shadow: extShadow }, { loadStrategy: () => ({ scopes: { forward: [], replay: [] } }) });
assert.match(container.innerHTML, /<tr class="pl-strategy-row[^"]*" data-pl-strategy="StratA"/, 'overview row itself carries data-pl-strategy for whole-row click');
assert.match(container.innerHTML, /当前筛选下持仓（1 \/ 全账本共 2 笔）/, 'openRows respects active dir filter and reports full count');
api.filters.dir = 'all';

// Extended sort on xch3_net2t_sum_r and ann_d57_pct
const orderAB = () => [...container.innerHTML.matchAll(/<b>(StratA|StratB)<\/b>/g)].map(x => x[1]);
clickSort('xch3_net2t_sum_r');
assert.deepEqual(orderAB(), ['StratA', 'StratB']); // asc: 1.2 < 4.8
clickSort('xch3_net2t_sum_r');
assert.deepEqual(orderAB(), ['StratB', 'StratA']); // desc: 4.8 > 1.2
clickSort('ann_d57_pct');
assert.deepEqual(orderAB(), ['StratA', 'StratB']); // asc: 18 < 32

// Overview quick-filter (profit vs loss) and search
container.onclick({ target: { closest: sel => sel === '[data-pl-ov-group]' ? { dataset: { plOvGroup: 'loss' } } : null } });
assert.deepEqual(orderAB(), ['StratB'], 'loss filter keeps only negative net2t_sum_r strategy');
container.onclick({ target: { closest: sel => sel === '[data-pl-ov-group]' ? { dataset: { plOvGroup: 'all' } } : null } });
api.uiState.overviewQuery = 'Beta';
api.render(container, { rows: extRows, shadow: extShadow }, { loadStrategy: () => ({ scopes: { forward: [], replay: [] } }) });
assert.deepEqual(orderAB(), ['StratB'], 'overviewQuery filters strategies by name/desc');
api.uiState.overviewQuery = '';
console.log('paper ledger extended tests ok');

// Switch top overview to incubator strategies and click an incubator row to drive the detail panel.
api.render(container, { ...sortData, incubator: incSample }, { loadStrategy: () => ({ scopes: { forward: [], replay: [] } }) });
assert.match(container.innerHTML, /data-pl-ov-source="incubator"[^>]*>🧪 预备役 \(1\)/, 'overview header exposes incubator switch');
const overviewHeading = () => container.innerHTML.match(/pl-overview-table"><thead>([\s\S]*?)<\/thead>/)[1].replace(/>\s+</g, '><');
const shadowHeading = overviewHeading();
container.onclick({ target: { closest: sel => sel === '[data-pl-ov-source]' ? { dataset: { plOvSource: 'incubator' } } : null } });
assert.equal(overviewHeading(), shadowHeading, 'both overview tables use identical columns and sort keys');
assert.match(container.innerHTML, /🧪 预备役策略前向收益总览/, 'switches overview table to incubator view');
assert.match(container.innerHTML, /data-pl-strategy="inc:cand_ma102035"/, 'incubator row is selectable');
assert.match(container.innerHTML, /50\.0%[\s\S]*\+1\.40R/, 'incubator overview shows win rate and net2t R');

container.onclick({ target: { closest: sel => sel === '[data-pl-strategy]' ? { dataset: { plStrategy: 'inc:cand_ma102035' } } : null } });
assert.equal(api.filters.basis, 'net2');
assert.match(container.innerHTML, /🧪 预备役 \(cand_ma102035\)/, 'detail panel links to selected incubator strategy');
assert.match(container.innerHTML, /前向（2026-11-09 起，2 笔）/, 'detail panel counts forward incubator trades');
assert.match(container.innerHTML, /\+1\.40R/, 'detail panel sums incubator net2t R');
// Reset state for cleanliness
api.uiState.overviewSource = 'shadow';
api.selectStrategy('__main__');
console.log('incubator overview linkage ok');
