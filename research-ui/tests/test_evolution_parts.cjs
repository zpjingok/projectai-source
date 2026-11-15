// 行情演变：多个K线框的放置规则、提交前的补位、同步预览计数、保存提示（evolution-parts.js）。
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const ui = path.join(__dirname, '..');
const index = fs.readFileSync(path.join(ui, 'static', 'index.html'), 'utf8');
const app = fs.readFileSync(path.join(ui, 'static', 'app.js'), 'utf8');
const server = fs.readFileSync(path.join(ui, 'server.py'), 'utf8');

assert.match(index, /evolution-event\.js(\?v=[^"]+)?"><\/script><script src="evolution-parts\.js(\?v=[^"]+)?"><\/script>/);
assert.match(index, /id="evolutionPartsPanel"/);
assert.match(index, /id="evolutionPullbackPointBtn"/);
assert.match(index, />好K框（4）</);
assert.match(server, /"\/evolution-parts\.js"/);
assert.match(app, /window\.EvolutionParts\.placeBox\('entry_candles'/);
assert.match(app, /window\.EvolutionParts\?\.promoteBoxes\?\.\(d\)/);
assert.match(app, /6:'evolutionPullbackPointBtn'/);

const state = { strategy: { purpose: 'evolution' }, draft: {}, evolution: {} };
globalThis.ResearchUI = { evolutionEventState: () => state };
const P = require(path.join(ui, 'static', 'evolution-parts.js'));
const b = (a, z) => ({ start_time: a, end_time: z, low: 1, high: 2 });

// First box -> primary.
state.draft.entry_candles = P.placeBox('entry_candles', b(10, 11));
const first = state.draft.entry_candles.id;
assert.ok(first);
// Non-overlapping -> previous primary kept as extra.
state.draft.entry_candles = P.placeBox('entry_candles', b(30, 31));
assert.strictEqual(state.draft.extra_entry_candles.length, 1);
assert.strictEqual(state.draft.extra_entry_candles[0].id, first);
// Mostly overlapping the extra -> that box is replaced (same id), nothing added.
state.draft.extra_entry_candles[0].note = '第一次';
state.draft.entry_candles = P.placeBox('entry_candles', b(10, 12));
assert.strictEqual(state.draft.entry_candles.id, first);
assert.strictEqual(state.draft.entry_candles.note, '第一次');
assert.strictEqual(P.boxesOf(state.draft, 'entry_candles').length, 2);
// Two good-K groups drawn next to each other (sharing one K) or overlapping a little are two boxes (ZPJ 2026-11-15).
state.draft.entry_candles = P.placeBox('entry_candles', b(12, 14));
assert.strictEqual(P.boxesOf(state.draft, 'entry_candles').length, 3, 'touching -> added');
state.draft.entry_candles = P.placeBox('entry_candles', b(40, 50));
state.draft.entry_candles = P.placeBox('entry_candles', b(48, 60));
assert.strictEqual(P.boxesOf(state.draft, 'entry_candles').length, 5, 'a small overlap (2 of 10) -> added');
state.draft.entry_candles = P.placeBox('entry_candles', b(44, 52));
assert.strictEqual(P.boxesOf(state.draft, 'entry_candles').length, 5, 'redrawing over most of a box -> that box is changed');
state.draft.entry_candles = P.placeBox('entry_candles', b(31, 31));
assert.strictEqual(P.boxesOf(state.draft, 'entry_candles').length, 6, 'a one-K box at the edge of another -> added');
state.draft.entry_candles = P.placeBox('entry_candles', b(31, 31));
assert.strictEqual(P.boxesOf(state.draft, 'entry_candles').length, 6, 'the same one K again -> changed, not added');

// Primary deleted -> first extra promoted.
state.draft.entry_candles = null;
P.promoteBoxes(state.draft);
assert.ok(state.draft.entry_candles && state.draft.extra_entry_candles.length === 4, "6 boxes, primary deleted -> 1 promoted + 4 extras");

// Preview counts follow the server grouping.
const H = 3600;
state.draft = {
  entry_candles: b(1, 2), extra_entry_candles: [{ ...b(5, 6), id: 'e2' }], exit_candles: b(9, 9),
  pullback_end_points: [{ id: 'p1', time: 20 * H }, { id: 'p2', time: 60 * H }],
  ma_segments: [{ semantic_role: 'evolution_entry_ma', start_time: 15 * H, end_time: 21 * H },
    { semantic_role: 'evolution_exit_ma', start_time: 22 * H, end_time: 40 * H }, { semantic_role: 'evolution_exit_ma', start_time: 62 * H, end_time: 70 * H }],
};
assert.deepStrictEqual(P.preview(state.draft), { good_k: 2, danger_k: 1, s_trend: 2, post_entry: 2 });

// Save toast.
assert.strictEqual(P.syncSummary({ sync: { created: [1, 2], updated: [1], deleted: [], errors: [] } }), '；子研究同步：新增 2、更新 1');
assert.strictEqual(P.syncSummary({ sync: { skipped: 'no_direction', created: [], updated: [], deleted: [], errors: [] } }), '；未定方向，没有同步到子研究');
assert.strictEqual(P.syncSummary({}), '');
console.log('ok test_evolution_parts');
