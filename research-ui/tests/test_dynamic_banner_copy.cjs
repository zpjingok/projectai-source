const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
(async () => {
 const listeners = {}, writes = [];
 let legacy = false, removed = 0, restored = 0, fallbackText = '';
 const banner = { addEventListener(type, fn) { listeners[type] = fn; } };
 const toast = { textContent: '', classList: { add() {}, remove() {} } };
 const document = {
  readyState: 'complete', addEventListener() {},
  getElementById(id) { return id === 'dynamicStateBanner' ? banner : id === 'toast' ? toast : null; },
  activeElement: { focus() { restored++; } },
  createElement() { return { style: {}, setAttribute() {}, select() { fallbackText = this.value; }, remove() { removed++; } }; },
  body: { appendChild() {} }, execCommand() { if (legacy === 'throw') throw Error('blocked'); return legacy; }
 };
 const sandbox = { document, navigator: { clipboard: { async writeText(text) { writes.push(text); } } }, setTimeout() {}, clearTimeout() {}, console };
 vm.runInNewContext(fs.readFileSync(require.resolve('../static/dynamic-matrix.js'), 'utf8'), sandbox);
 const fullText = '🚀S3②  空 菜籽油\n 三线20-35-60 · ' + '完整描述'.repeat(80);
 const info = { textContent: fullText };
 const event = { target: { closest(sel) { return sel === '.dyn-banner-copy' ? info : null; } } };
 listeners.click(event); await new Promise(resolve => setImmediate(resolve));
 assert.equal(writes[0], fullText.replace(/\s+/g, ' ').trim());
 assert.equal(toast.textContent, '已复制动态状态信息');
 let prevented = 0;
 listeners.keydown({ ...event, key: 'Enter', preventDefault() { prevented++; }, stopPropagation() {} });
 await new Promise(resolve => setImmediate(resolve));
 assert.equal(writes.length, 2); assert.equal(prevented, 1);
 sandbox.navigator.clipboard.writeText = async () => { throw Error('denied'); };
 legacy = true;
 listeners.click(event); await new Promise(resolve => setImmediate(resolve));
 assert.equal(fallbackText, writes[0]); assert.equal(removed, 1); assert.equal(restored, 1);
 legacy = 'throw';
 listeners.click(event); await new Promise(resolve => setImmediate(resolve));
 assert.match(toast.textContent, /复制失败/); assert.equal(removed, 2);
 console.log('dynamic banner copy tests passed');
})().catch(e => { console.error(e); process.exitCode = 1; });
