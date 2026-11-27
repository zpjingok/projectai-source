// 复制时间（ZPJ 2026-11-15）：右键「复制时间」+ 不开工具时 Shift + 拖动复制一段的起止时间（static/app.js）。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const app = fs.readFileSync(path.join(__dirname, '..', 'static', 'app.js'), 'utf8');
const css = fs.readFileSync(path.join(__dirname, '..', 'static', 'styles.css'), 'utf8');
const grab = name => app.match(new RegExp('function ' + name + '\\(.*?\\n', 's'))[0];
const make = state => new Function('state', grab('copyTimeLabel') + grab('nearestBarTime') + grab('timeRangeLabel') +
  'return { barTimeLabel: copyTimeLabel, nearestBarTime, timeRangeLabel };')(state);

// Bar time = wall clock stored as UTC, so 2026-11-12 21:00 Beijing is Date.UTC(2026, 10, 12, 21, 0) / 1000.
const T = (d, h, m = 0) => Date.UTC(2026, 10, d, h, m) / 1000;
const state = { timeframe: '10m', bars: [{ time: T(11, 14, 50) }, { time: T(11, 15, 0) }, { time: T(12, 21, 0) }] };
const f = make(state);
assert.equal(f.barTimeLabel(T(12, 21, 0)), '2026-11-12 21:00', 'intraday: date + clock as on the chart');
assert.equal(f.timeRangeLabel(T(12, 21, 0), T(11, 14, 50)), '2026-11-11 14:50 ~ 2026-11-12 21:00', 'range is ordered start ~ end');
assert.equal(f.timeRangeLabel(T(11, 15), T(11, 15)), '2026-11-11 15:00', 'one bar -> one time');
assert.equal(f.nearestBarTime(T(11, 14, 54)), T(11, 14, 50), 'snaps to the nearest bar');
assert.equal(f.nearestBarTime(T(11, 14, 56)), T(11, 15, 0));
assert.equal(f.nearestBarTime(T(1, 0)), T(11, 14, 50), 'before the data -> first bar');
assert.equal(f.nearestBarTime(T(20, 0)), T(12, 21, 0), 'after the data -> last bar');
for (const tf of ['1d', '2d', '1w', '1mo']) { state.timeframe = tf; assert.equal(f.barTimeLabel(T(12, 0)), '2026-11-12', tf + ': date only'); }
state.timeframe = 's60m'; assert.equal(f.barTimeLabel(T(12, 9, 0)), '2026-11-12 09:00');
state.contract = { id: 'tianqin:KQ.i@GFEX.lc', symbol: 'KQ.i@GFEX.lc', name: '碳酸锂加权指数' };
assert.equal(
  f.timeRangeLabel(Date.UTC(2025, 9, 17, 9, 0) / 1000, Date.UTC(2025, 9, 22, 11, 15) / 1000),
  '碳酸锂_KQ.i@GFEX.lc_60m 2025-10-17 09:00 ~ 2025-10-22 11:15',
  'weighted index includes short symbol name, symbol code, and stripped s-prefix tf joined by underscore',
);
assert.equal(
  f.timeRangeLabel(Date.UTC(2025, 9, 17, 9, 0) / 1000, Date.UTC(2025, 9, 17, 9, 0) / 1000),
  '碳酸锂_KQ.i@GFEX.lc_60m 2025-10-17 09:00',
  'single-bar Shift+click also includes name_symbol_tf',
);
state.contract = { id: 'tianqin:CZCE.OI701', symbol: 'CZCE.OI701', name: '菜籽油 OI2701' };
state.timeframe = 's30m';
assert.equal(
  f.timeRangeLabel(Date.UTC(2025, 9, 17, 9, 0) / 1000, Date.UTC(2025, 9, 22, 11, 15) / 1000),
  '菜籽油 OI2701_CZCE.OI701_30m 2025-10-17 09:00 ~ 2025-10-22 11:15',
  'numbered futures contract separates name, code, and tf with underscore',
);

// Wiring: the menu offers the copy, Command + drag only when no tool is on, a plain drag still pans the chart.
assert.match(app, /data-context-copy-time="'\+copyBar\+'"/, 'right-click menu has 复制时间');
assert.match(app, /data-context-copy-time[\s\S]{0,120}timeRangeLabel\(t,t\)/, 'right-click 复制时间 copies contract+tf+time via timeRangeLabel');
assert.match(app, /if\(e\.button!==0\|\|!e\.metaKey\|\|state\.mode\|\|/, 'Command + drag only without a tool');
assert.match(app, /function installInteractions\(\)\{installTimeCopyDrag\(\$\('chart'\)\);/);
assert.match(app, /handleScroll:\{mouseWheel:true,pressedMouseMove:true\}/, 'plain drag keeps panning');
assert.match(css, /\.copy-time-band\{/);
console.log('time copy tests passed');
