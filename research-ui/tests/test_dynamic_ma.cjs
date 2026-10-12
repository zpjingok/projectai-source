const assert = require('node:assert/strict');
const api = require('../static/dynamic-ma.js');

function bars(closes, extra = {}) {
  return closes.map((close, i) => ({time:i+1, open:close, high:close+1, low:close-1, close, is_complete:true, ...extra[i], ...extra.default}));
}

const linear = bars([1,2,3,4,5]);
const diff1 = api.compute({bars:linear, metric:'diff1', mainPeriod:2});
assert.deepEqual(diff1.points.map(x=>x.value), [null,null,1,1,1]);
const diff2 = api.compute({bars:linear, metric:'diff2', mainPeriod:2});
assert.deepEqual(diff2.points.map(x=>x.value), [null,null,null,0,0]);
const spread = api.compute({bars:linear, metric:'spread', mainPeriod:2, auxPeriod:3});
assert.equal(spread.points[2].value, 0.5);
const spreadChange = api.compute({bars:linear, metric:'spread_change', mainPeriod:2, auxPeriod:3});
assert.equal(spreadChange.points[3].value, 0);

const gapBars = bars([1,2,3,4,5,6], {2:{gap_before:'1'}});
const gap = api.compute({bars:gapBars,metric:'diff1',mainPeriod:2});
assert.equal(gap.points[2].value, null);
assert.equal(gap.points[3].value, null, 'the first new MA after a gap has no cross-gap slope');
assert.equal(gap.points[4].value, null);
assert.equal(gap.points[5].value, 1);
assert.equal(gap.reasons.gap, 1);
const conflict = bars([1,2,3], {1:{source_conflict:'unknown'}});
assert.equal(api.compute({bars:conflict,metric:'spread',mainPeriod:1,auxPeriod:1}).points[1].reason,'unknown_quality');
const warmup = bars([1,2,3,4], {2:{warmup_sufficient:false}});
const warmed = api.compute({bars:warmup,metric:'diff1',mainPeriod:1});
assert.equal(warmed.points[2].reason,'warmup_false');
assert.equal(warmed.points[3].value,null);
const badOhlc=bars([1,2,3],{1:{high:0}});
assert.equal(api.compute({bars:badOhlc,metric:'diff1',mainPeriod:1}).points[1].reason,'invalid_ohlc_shape');

const prefix = api.compute({bars:linear.slice(0,4),metric:'diff1',mainPeriod:2});
const futureChanged = bars([1,2,3,4,900]);
assert.deepEqual(api.compute({bars:futureChanged,metric:'diff1',mainPeriod:2}).points.slice(0,4),prefix.points);
const svg={clientWidth:500,clientHeight:140,style:{},setAttribute(k,v){this[k]=v;},parentElement:null,innerHTML:''};
const status={textContent:''}; let requested=[];
const chart={timeScale(){return {getVisibleRange(){return {from:2,to:5};},timeToCoordinate(t){requested.push(t);return t*10;}};}};
api.render({bars:linear,chart,metric:'diff1',mainPeriod:2,auxPeriod:3,direction:'short',svg,statusNode:status,hoverTime:3,xOffset:11});
assert.ok(svg.innerHTML.includes('x1="41.00"'), 'hover marker applies the same panel alignment offset');
assert.ok(svg.innerHTML.includes('M41.00 '), 'series points apply the panel alignment offset');
assert.ok(status.textContent.includes('方向参考：short'));
assert.ok(requested.includes(3));
assert.deepEqual(api.render({bars:linear,chart,metric:'diff1',mainPeriod:1.2,svg,statusNode:status}).error !== undefined,true,'invalid UI periods clear the chart and return a friendly status instead of throwing');
console.log('dynamic MA tests passed');
