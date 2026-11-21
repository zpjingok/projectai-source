const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const src = fs.readFileSync(path.join(__dirname, '../static/favorites.js'), 'utf8');
const mr = fs.readFileSync(path.join(__dirname, '../static/model-review.js'), 'utf8');
(async () => {
  let resolveGet, resolvePut, requests = [];
  const ctx = { console, setTimeout, clearTimeout, fetch: (url, opts) => { requests.push([url,opts]); return new Promise(r => { if (opts) resolvePut = r; else resolveGet = r; }); } };
  vm.runInNewContext(src, ctx);
  const f = ctx.FavoritesUI;
  const a = {kind:'sample', strategy_id:'STR-V2-0001', sample_id:'S-0001'};
  const b = {...a, strategy_id:'STR-V2-0002'};
  const x = {kind:'signal', queue_id:'live', card_id:'same'};
  const y = {...x, queue_id:'research'};
  assert.notEqual(f.key(a), f.key(b)); assert.notEqual(f.key(x), f.key(y));
  const get = f.refresh(); await f.toggle(a); assert.equal(requests.length,1, 'no write during refresh');
  resolveGet({ok:true,json:async()=>({items:[]})}); await get;
  const put = f.toggle(a); await f.toggle(b); await f.refresh(); assert.equal(requests.length,2, 'operations are serialized');
  assert.equal(JSON.parse(requests[1][1].body).favorite,true);
  resolvePut({ok:true,json:async()=>({items:[a]})}); await put; assert.equal(f.has(a),true); assert.equal(f.has(b),false);
  const fail = f.toggle(a); resolvePut({ok:false,json:async()=>({error:'disk error'})}); await fail;
  assert.equal(f.has(a),true, 'failed write must preserve server-confirmed state'); assert.match(f.state.error,/disk error/);
  const i = f.signalItem({id:'c', signal_time:1700000000}, 'research'); assert.equal(typeof i.signal_time,'string');
  assert.equal(f.contractName('tianqin:KQ.i@GFEX.lc'), 'lc', 'unknown contracts fall back to an English symbol');
  const named = f.sampleItem({id:'S-0584',contract_id:'tianqin:KQ.i@GFEX.lc',timeframe:'s60m',direction:'long'},{id:'STR-V2-0012',name:'S-Trend'});
  assert.equal(named.contract_name, 'lc'); assert.equal(named.timeframe, 's60m'); assert.equal(named.direction, 'long');
  assert.equal(f.dateText({signal_time:'1792573200'}), '2026-10-21 09:00');
  assert.equal(f.dateText({signal_time:'1792621800'}), '2026-10-21 22:30');
  f.state.items = [a, x, y];
  f.state.filter = 'signal';
  assert.equal(f.visibleItems().length, 2);
  f.state.query = 'same';
  assert.equal(f.visibleItems().length, 2);
  f.state.filter = 'all'; f.state.query = '';
  f.state.items = [
    {...a, sample_id:'S-old', source_updated_at:'2026-11-19T00:00:00Z'},
    {...a, sample_id:'S-new-favorite', favorite_updated_at:'2026-11-21T02:00:00Z'},
    {...a, sample_id:'S-new-edit', source_updated_at:'2026-11-21T03:00:00Z'},
    {...a, sample_id:'S-legacy'}
  ];
  assert.deepEqual(Array.from(f.visibleItems().map(x=>x.sample_id)), ['S-new-edit','S-new-favorite','S-old','S-legacy']);
  assert.equal(f.sortTime({favorite_updated_at:'2026-11-20T00:00:00Z',source_updated_at:'2026-11-21T00:00:00Z'}),Date.parse('2026-11-21T00:00:00Z'));
  f.state.items = [a, x, y];
  f.state.selected.add(f.key(a)); f.state.selected.add(f.key(x));
  assert.deepEqual(Array.from(f.selectedIds()), ['STR-V2-0001/S-0001', 'live/same']);
  let copied = '';
  ctx.navigator = {clipboard:{writeText:async value => { copied = value; }}};
  await f.copyIds();
  assert.equal(copied, 'STR-V2-0001/S-0001, live/same');
  const open = mr.slice(mr.indexOf('  async function openFavoriteSignal('), mr.indexOf('\n  async function closeCard()',mr.indexOf('  async function openFavoriteSignal(')));
  assert.match(open,/api\(cardUrl\)/); assert.doesNotMatch(open,/setRightPane\?\.\('current'\)/); assert.match(open,/loadModelReviewCard/); assert.match(open,/keepRightPane: true/); assert.match(open,/applyMode\(\)/); assert.doesNotMatch(open,/enter\(/);
  console.log('favorites tests passed');
})().catch(e => { console.error(e); process.exitCode = 1; });
