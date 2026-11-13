// 右栏已存样本的搜索框（ZPJ 2026-11-12）：按品种名 / 合约代码 / 周期 / 样本编号过滤，多个词都要命中。
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const ui = path.join(__dirname, '..');
const index = fs.readFileSync(path.join(ui, 'static', 'index.html'), 'utf8');
const app = fs.readFileSync(path.join(ui, 'static', 'app.js'), 'utf8');

assert.match(index, /<input id="sampleSearch" type="search"[^>]*>/, 'search box in the saved-samples pane');
assert.match(index, /id="sampleSearchCount"/, 'match counter next to it');
assert.match(app, /\$\('sampleSearch'\)\?\.addEventListener\('input',\(\)=>renderSamples\(\)\)/, 'typing re-renders the list');
assert.match(app, /function sampleSearchText\(x\)\{const c=state\.contracts\.find\(c=>c\.id===x\.contract_id\);return \[x\.contract_id,c\?\.name,c\?\.symbol,x\.timeframe,x\.id,x\.title\]/, 'matches contract id, Chinese name, symbol, timeframe, sample id, title');
assert.match(app, /words\.every\(w=>t\.includes\(w\)\)/, 'every word must match (e.g. "jm 60m")');
assert.match(app, /没有匹配的样本/, 'empty-result message');
console.log('ok test_sample_search');
