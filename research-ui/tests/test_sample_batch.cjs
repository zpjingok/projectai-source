// 已存样本：按日期分组 + 多选复制路径（static/sample-batch.js）
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ui = path.join(__dirname, '..');
const batch = require('../static/sample-batch.js');
const app = fs.readFileSync(path.join(ui, 'static', 'app.js'), 'utf8');
const index = fs.readFileSync(path.join(ui, 'static', 'index.html'), 'utf8');
const server = fs.readFileSync(path.join(ui, 'server.py'), 'utf8');

// Wiring: module loads after model-review.js, server whitelists it, app.js delegates to it.
assert.match(index, /model-review\.js(\?v=[^"]+)?"><\/script><script src="sample-batch\.js(\?v=[^"]+)?"><\/script>/, 'sample-batch.js loads after model-review.js');
assert.match(index, /id="sampleBatchBar"[^>]*><\/div>/, 'toolbar slot is in the saved-samples pane');
assert.match(server, /"\/sample-batch\.js"/, 'server.py whitelists /sample-batch.js');
assert.match(app, /window\.SampleBatch\?window\.SampleBatch\.render\(shown,sampleRowHtml,\{strategy:s,rerender:renderSamples\}\):shown\.map\(x=>sampleRowHtml\(x\)\)\.join\(''\)/, 'renderSamples falls back to the plain list without the module');
assert.match(app, /addEventListener\('click',async e=>\{if\(window\.SampleBatch\?\.handleClick\(e\)\)return;/, 'selection clicks are handled before opening a sample');
assert.match(app, /window\.ResearchUI=\{[^}]*\brenderSamples,/, 'renderSamples is exposed for the module');
const moduleSource = fs.readFileSync(path.join(ui, 'static', 'sample-batch.js'), 'utf8');
assert.doesNotMatch(moduleSource, /按日期分组|全选列表|>已选 /, 'toolbar shows only 清空 / 复制路径 / 复制路径+编号 (ZPJ 2026-11-09)');

// Local calendar day from the UTC created_at.
const at = (y, m, d, h) => new Date(y, m - 1, d, h, 30).toISOString();
assert.equal(batch.localDay(at(2026, 11, 9, 23)), '2026-11-09');
assert.equal(batch.localDay('not a date'), '');

const strategy = { id: 'STR-V2-0012', name: 'S-Trend', purpose: 'entry', research_object: 'ma', folder_path: '/p/strategy-research-v2/STR-V2-0012_入场研究_S-Trend/' };
const samples = [
  { id: 'S-0001', revision: 3, created_at: at(2026, 11, 7, 10) },
  { id: 'S-0002', revision: 1, created_at: at(2026, 11, 9, 8) },
  { id: 'S-0003', revision: 2, created_at: at(2026, 11, 7, 22) },
  { id: 'S-0004', revision: 1 },
];
assert.deepEqual(batch.groupByDay(samples).map(([day, xs]) => [day, xs.map(x => x.id)]),
  [['2026-11-09', ['S-0002']], ['2026-11-07', ['S-0003', 'S-0001']], ['', ['S-0004']]],
  'newest day first, most recently saved first inside a day, undated last');
// Grouping and order follow the last save (updated_at): an old sample edited today tops today's group (ZPJ 2026-11-09).
const edited = [...samples, { id: 'S-0005', revision: 4, created_at: at(2026, 11, 1, 9), updated_at: at(2026, 11, 9, 23) }];
assert.deepEqual(batch.groupByDay(edited).map(([day, xs]) => [day, xs.map(x => x.id)]),
  [['2026-11-09', ['S-0005', 'S-0002']], ['2026-11-07', ['S-0003', 'S-0001']], ['', ['S-0004']]]);
assert.equal(batch.samplePath(strategy, samples[0]), '/p/strategy-research-v2/STR-V2-0012_入场研究_S-Trend/系统记录/samples/S-0001.json');

// Grouped by date by default (ZPJ 2026-11-09); every row has a checkbox cell next to the unchanged row HTML.
assert.equal(batch._state.groupByDate, true, 'date grouping is on by default');
const row = x => '<div class="sample" data-sample="' + x.id + '">' + x.id + '</div>';
let redraws = 0;
const ctx = { strategy, rerender: () => { redraws++; } };
const grouped = batch.render(samples, row, ctx);
assert.equal((grouped.match(/class="sample-day-head"/g) || []).length, 3);
assert.match(grouped, /<strong>2026-11-07<\/strong><span>2 个<\/span>/);
assert.match(grouped, /<strong>日期未知<\/strong>/);
assert.match(grouped, /data-pick-day="2026-11-07"/, '选这一天 is always available');
assert.equal((grouped.match(/class="sample-pick-box" data-pick="S-000\d"/g) || []).length, 4, 'every row has its own checkbox without pressing 多选');
assert.match(grouped, /<\/span><div class="sample" data-sample="S-0001">S-0001<\/div><\/div>/, 'the row HTML from app.js is kept intact');
assert.equal(batch.render([], row, ctx), '', 'empty list leaves the app.js empty message');
batch._state.groupByDate = false;
assert.equal((batch.render(samples, row, ctx).match(/sample-day-head/g) || []).length, 0, 'grouping can be switched off');
batch._state.groupByDate = true;
batch.render(samples, row, ctx);

// The checkbox cell selects; a click on the row itself is left to app.js (opens the sample chart as before).
const click = (attr, value) => ({ target: { closest: sel => (sel === '[' + attr + ']' ? { dataset: attr === 'data-pick' ? { pick: value } : { pickDay: value } } : null) } });
const rowClick = { target: { closest: () => null } };
assert.equal(batch.handleClick(rowClick), false, 'a row click still opens the sample');
assert.equal(batch.handleClick(click('data-pick', 'S-0002')), true);
assert.equal(batch.handleClick(click('data-pick-day', '2026-11-07')), true);
assert.deepEqual([...batch._state.selected.keys()].sort(), ['STR-V2-0012|S-0001', 'STR-V2-0012|S-0002', 'STR-V2-0012|S-0003']);
assert.equal(batch.handleClick(click('data-pick-day', '2026-11-07')), true, 'clicking the day again unselects it');
assert.deepEqual([...batch._state.selected.keys()], ['STR-V2-0012|S-0002']);
assert.ok(redraws >= 3);
assert.match(batch.render(samples, row, ctx), /class="sample-pick picked"><span class="sample-pick-box" data-pick="S-0002"[^>]*><input[^>]* checked>/, 'selected row is marked');

// Copy text for the ticked samples of this study.
const here = [...batch._state.selected.values()];
assert.equal(batch.buildCopyText(here, 'paths'), '/p/strategy-research-v2/STR-V2-0012_入场研究_S-Trend/系统记录/samples/S-0002.json');
assert.equal(batch.buildCopyText(here, 'ids'), 'STR-V2-0012/S-0002', 'only the names, comma-separated, no instruction text (ZPJ 2026-11-11)');
// Switching study clears the ticks (ZPJ 2026-11-12): copies never carry hidden samples of another study.
const other = { id: 'STR-V2-0010', name: 'K-好K', purpose: 'entry', research_object: 'candles', folder_path: '/p/strategy-research-v2/STR-V2-0010_入场研究_K-好K' };
batch.render([{ id: 'S-0100', revision: 2, created_at: at(2026, 11, 8, 9) }, { id: 'S-0101', revision: 1, created_at: at(2026, 11, 8, 10) }], row, { strategy: other, rerender() {} });
assert.equal(batch._state.selected.size, 0, 'ticks from STR-V2-0012 are gone');
batch.handleClick(click('data-pick', 'S-0100'));
batch.handleClick(click('data-pick', 'S-0101'));
const entries = [...batch._state.selected.values()].sort((a, b) => a.sampleId.localeCompare(b.sampleId));
assert.equal(batch.buildCopyText(entries, 'ids'), 'STR-V2-0010/S-0100,STR-V2-0010/S-0101');
// Type follows purpose + research object, matching the four current strategies.
assert.deepEqual([['entry', 'ma'], ['entry', 'candles'], ['exit', 'ma'], ['exit', 'candles'], ['evolution', null]].map(([purpose, research_object]) => batch.strategyType({ purpose, research_object })),
  ['入场均线', '入场好K', '离场均线', '离场危险K', '行情演变']);
assert.equal(batch.buildCopyText([entries[1]], 'ids'), 'STR-V2-0010/S-0101');
// Compact card (2026-11-15): app.js takes tags on its second line (inlineExtras) so nothing is appended below the card;
// the instrument is shortened (index -> product code, real contract -> code + month).
{
  const tagged = [{ id: 'S-0200', updated_at: '2026-11-15T01:00:00Z', research_meta: { groups: ['3-MAs'] } }];
  const inline = (x, extra = '') => '<div class="sample" data-sample="' + x.id + '"><div class="sample-sub">' + extra + '</div></div>';
  inline.inlineExtras = true;
  const html = batch.render(tagged, inline, { strategy, rerender() {} });
  assert.match(html, /<div class="sample-sub"><span class="sample-tags"><button[^>]*data-tag-filter="3-MAs"/, 'tags go inside the card');
  assert.equal((html.match(/data-tag-filter="3-MAs"/g) || []).length, 1, 'and only there');
  assert.match(batch.render(tagged, x => '<div class="sample">' + x.id + '</div>', { strategy, rerender() {} }), /<\/div><\/div><span class="sample-tags">/, 'a plain rowHtml still gets them after the card');
  const fnSrc = app.match(/function shortContractId\(id\)\{.*?\}\n/s)[0];
  const shortContractId = new Function(fnSrc + 'return shortContractId;')();
  assert.deepEqual(['tianqin:KQ.i@SHFE.br', 'tianqin:CZCE.SA701', 'tianqin:SSE.000300', 'tianqin:SHFE.sn2612P350000', 'mt4:XAUUSD', ''].map(shortContractId),
    ['br', 'SA701', '000300', 'sn2612P350000', 'XAUUSD', '']);
}
assert.match(moduleSource, /data-batch-act="copy-ids"[\s\S]*?data-batch-act="export-samples"[^>]*>导出选中样本<\/button>/, 'export button is placed right next to copy-ids');
assert.match(server, /\/api\/samples\/export/, 'server.py handles /api/samples/export');

console.log('sample batch tests passed');
