// Model Review card switching (ZPJ 2026-11-15「点击不同的信号切换行情有点卡顿」): a row click only moves the queue
// highlight instead of rebuilding the queue twice, and resting on a row prefetches its card (static/model-review.js).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'model-review.js'), 'utf8');
const grab = name => { const i = src.indexOf('  function ' + name + '('); assert.ok(i >= 0, name); return src.slice(i, src.indexOf('\n  }\n', i) + 4); };

// markQueueRows: toggles active / loading; false when the row is not on screen (caller rebuilds the queue).
{
  const mk = (id) => ({ dataset: { mrCard: id }, cls: new Set(), classList: { toggle(c, on) { on ? this.o.cls.add(c) : this.o.cls.delete(c); } } });
  const rows = ['a', 'b', 'c'].map(mk); rows.forEach(r => { r.classList.o = r; });
  rows[0].cls.add('active');
  const state = { curId: 'a', loadingId: 'b' };
  const $ = () => ({ querySelectorAll: () => rows });
  const markQueueRows = new Function('$', 'state', grab('markQueueRows') + 'return markQueueRows;')($, state);
  assert.equal(markQueueRows(), true);
  assert.deepEqual(rows.map(r => [...r.cls].sort().join()), ['active', 'loading', '']);
  state.curId = 'b'; state.loadingId = null;
  assert.equal(markQueueRows(), true);
  assert.deepEqual(rows.map(r => [...r.cls].join()), ['', 'active', '']);
  state.loadingId = 'zzz';
  assert.equal(markQueueRows(), false, 'row not on screen -> rebuild');
  assert.equal(new Function('$', 'state', grab('markQueueRows') + 'return markQueueRows;')(() => ({}), state)(), false, 'no DOM -> rebuild');
}

// prefetchOne: skips the open card and fresh copies, keeps at most PREFETCH_MAX.
{
  const calls = [];
  const state = { curId: 'cur', loadingId: null };
  const prefetched = new Map();
  const api = p => { calls.push(p); return Promise.resolve({}); };
  const queueCardUrl = id => '/api/model-review/cards/' + id;
  const prefetchOne = new Function('state', 'prefetched', 'api', 'PREFETCH_TTL', 'PREFETCH_MAX', 'queueCardUrl', grab('prefetchOne') + 'return prefetchOne;')(state, prefetched, api, 20000, 3, queueCardUrl);
  prefetchOne('cur'); prefetchOne('x'); prefetchOne('x');
  assert.deepEqual(calls, ['/api/model-review/cards/x'], 'open card skipped, fresh copy reused');
  for (const id of ['y', 'z', 'w']) prefetchOne(id);
  assert.deepEqual([...prefetched.keys()], ['y', 'z', 'w'], 'oldest dropped beyond the cap');
  prefetched.get('y').at = Date.now() - 30000;
  prefetchOne('v');
  assert.ok(!prefetched.has('y') && prefetched.has('v'), 'expired copies go first');
}

// Wiring.
assert.match(src, /if \(card\) \{ void openCard\(card\.dataset\.mrCard, \{ light: true \}\); return; \}/, 'row click = light switch');
assert.match(src, /const queue = \(\) => \{ if \(!light \|\| !markQueueRows\(\)\) renderQueue\(\{ followActive: true \}\); \};/);
assert.match(src, /if \(state\.loadingId === id\) state\.loadingId = null;\n      queue\(\); renderSide\(\); renderBanner\(\);/);
assert.match(src, /addEventListener\('pointerover', e => \{/, 'hover prefetch');
assert.match(src, /setTimeout\(\(\) => prefetchOne\(row\.dataset\.mrCard\), 80\)/);
assert.match(src, /return openCard\(openId\);/, 'deep link still rebuilds the queue (filters change)');
assert.match(src, /if \(state\.loadingId\) \{ if \(id !== state\.loadingId\) \{ pendingOpen = \{ id, light \}; markQueuePending\(id\); \} return false; \}/, 'a click during a load is kept');
assert.match(src, /if \(next && next\.id !== state\.curId\) setTimeout\(\(\) => \{ if \(state\.on\) void openCard\(next\.id, \{ light: next\.light \}\); \}, 0\);/, 'and opened right after');
assert.match(src, /取卡 \$\{f\(s\.card\)\} · 画 \$\{f\(s\.draw\)\}/, 'switch time readout');
const app = fs.readFileSync(path.join(__dirname, '..', 'static', 'app.js'), 'utf8');
assert.match(app, /if\(!opts\.keepRightPane&&\((?:state\.rightPane!=='current'\|\|state\.scanEvidence\|\|state\.reviewCaptureSession\|\|state\.savedBrowseOrigin)\)\)setRightPane\('current'\);renderTimeframes\(\);/, 'card switch skips the right-pane redraw when it is already on 当前');
console.log('model review switch tests passed');
