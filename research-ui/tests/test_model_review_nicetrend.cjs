// Model Review: entry / exit ratings, one 💾 save, signals of one move → one NiceTrend case (ZPJ 2026-11-16, static/model-review.js).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'model-review.js'), 'utf8');
const css = fs.readFileSync(path.join(__dirname, '..', 'static', 'styles.css'), 'utf8');
const grab = name => { const i = src.indexOf('  function ' + name + '('); assert.ok(i >= 0, name); return src.slice(i, src.indexOf('\n  }\n', i) + 4); };

// sameMoveCards: same symbol / TF / side, inside this card's bars, by time; niceTicks: this card + reviewed, not yet transferred.
{
  const state = { nice: {}, list: { cards: [
    { id: 'a', symbol: 'X', micro_tf: '10m', direction: 'long', signal_time: 120, entry_rating: 'good' },
    { id: 'cur', symbol: 'X', micro_tf: '10m', direction: 'long', signal_time: 150 },
    { id: 'b', symbol: 'X', micro_tf: '10m', direction: 'long', signal_time: 130 },
    { id: 'old', symbol: 'X', micro_tf: '10m', direction: 'long', signal_time: 140, note: 'x', nicetrend: 'STR-V2-0015/S-1' },
    { id: 'short', symbol: 'X', micro_tf: '10m', direction: 'short', signal_time: 125, note: 'x' },
    { id: '15m', symbol: 'X', micro_tf: '15m', direction: 'long', signal_time: 125, note: 'x' },
    { id: 'far', symbol: 'X', micro_tf: '10m', direction: 'long', signal_time: 999, note: 'x' }] } };
  const c = { card_id: 'cur', micro: { trigger_time: 150 }, event: { symbol: 'X', micro_tf: '10m', direction: 'long' }, datasets: { micro: { bars: Array.from({ length: 101 }, (_, i) => ({ time: 100 + i })) } } };
  const f = new Function('state', 'const NICE_BARS = 80;' + grab('sameMoveCards') + 'const reviewed = r => Boolean(r.entry_rating || r.exit_rating || r.note || r.status === "judged" || r.status === "noted");' + grab('niceTicks') + 'return { sameMoveCards, niceTicks };')(state);
  assert.deepEqual(f.sameMoveCards(c).map(r => r.id), ['a', 'b', 'old', 'cur']);
  state.list.cards.push({ id: 'early', symbol: 'X', micro_tf: '10m', direction: 'long', signal_time: 101 });
  const narrow = new Function('state', 'const NICE_BARS = 10;' + grab('sameMoveCards') + 'return sameMoveCards;')(state);
  assert.deepEqual(narrow(c).map(r => r.id), ['old', 'cur'], 'only bars near the trigger by default');
  state.niceWide = { cur: true };
  assert.deepEqual(narrow(c).map(r => r.id), ['early', 'a', 'b', 'old', 'cur'], '范围扩大 = all the card\'s bars');
  state.niceWide = {}; state.list.cards.pop();
  assert.deepEqual([...f.niceTicks(c)].sort(), ['a', 'cur'], 'pre-ticked: this card + reviewed ones not yet in a case');
  state.list.cards[1].nicetrend = 'STR-V2-0015/S-1'; state.nice = {};
  assert.deepEqual([...f.niceTicks(c)].sort(), ['cur', 'old'], 'a card already in a case ticks that case\'s cards');
}

// Wiring.
assert.match(src, /const keepLabel = \(\) => \(state\.card\?\.judgment\?\.label === 'question' \? 'question' : 'note'\);/, '📌 only stays, never added by a save');
assert.match(src, /entry_rating: extra\.entry_rating !== undefined \? extra\.entry_rating : \(prev\.entry_rating \?\? null\)/);
assert.match(src, /void postJudgment\(keepLabel\(\), \{ \[key\]: state\.card\.judgment\?\.\[key\] === v \? null : v \}\);/, 'click a rating = save; again = unset');
assert.match(src, /void postJudgment\(cur\.includes\(v\) \? keepLabel\(\) : 'question',/, 'adding a question tag bookmarks');
assert.match(src, /data-mr-label="note"[^>]*>Unbookmark/, 'unbookmark keeps notes and ratings');
assert.match(src, /\$\{row\('entry_rating', 'Entry', '入场', false\)\}\$\{row\('exit_rating', 'Exit', '离场', exitOpen\)\}/, 'entry and exit rated separately; exit waits for the close');
assert.match(src, /fileFromWorkbench\(\) \{ void saveCard\(\); return false; \}/, 'S = 💾 save');
assert.match(src, /body: JSON\.stringify\(\{ nicetrend: \{ card_ids: ids \} \}\)/, 'To NiceTrend posts the ticked cards');
assert.match(src, /if \(!\(await postJudgment\(keepLabel\(\)/, 'the current card is saved before the transfer');
assert.doesNotMatch(src, /\$\{filingBlock\(c\)\}/, 'the old File selected block is gone from the panel');
assert.match(src, /seg\('status', 'noted', 'Noted', '已评\/备注'/, 'queue filter for noted cards');
assert.match(css, /\.mr-ratings \.mr-rate\.good\.sel[,{]/);
assert.match(src, /class="mr-rate-seg" role="group"/, "segmented rating buttons");
assert.match(src, /<details class="mr-hyp" data-mr-hyp="\$\{esc\(key\)\}"[^>]*\$\{state\.hypOpen\?\.\[key\] \? 'open' : ''\}>/, 'hypothesis callouts collapsed by default, remembered when opened');
assert.match(src, /addEventListener\('toggle', e => \{/, 'open state is remembered across re-renders');
assert.match(src, /data-mr-act="nice-wide"/, 'range toggle');
console.log('model review nicetrend tests passed');
