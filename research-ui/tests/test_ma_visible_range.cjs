const assert=require('assert');
const fs=require('fs');
const source=fs.readFileSync('research-ui/static/app.js','utf8');
const line=name=>{const found=source.match(new RegExp('^function '+name+'\\(.*$','m'));assert(found,name);return found[0];};
const helper=line('barsInTimeRange');
const revised=line('drawMALayer');
const original=revised.replace(',visibleBars=vr?barsInTimeRange(state.bars,vr.from,vr.to):state.bars','').replace('points=visibleBars;','points=state.bars.filter(r=>!vr||(r.time>=vr.from&&r.time<=vr.to));').replace('points=barsInTimeRange(visibleBars,region.start_time,region.end_time);','points=state.bars.filter(row=>row.time>=region.start_time&&row.time<=region.end_time&&(!vr||(row.time>=vr.from&&row.time<=vr.to)));');
assert.notStrictEqual(original,revised);
const bars=Array.from({length:162200},(_,i)=>({time:i*60+1000,gap_before:i%137===0}));
const periods=[3,10,60,300,600];
const mas=periods.map(period=>({period,width:1,color:'#123456'}));
const caches=new Map(periods.map(p=>[p,new Map(bars.map((r,i)=>[r.time,i<p-1?undefined:100+Math.sin(i/50)]))]));
const state={bars,maCache:caches,hiddenMa:new Set(),candle:{},chart:{timeScale:()=>scale}};
const svg={clientWidth:1000,clientHeight:600,setAttribute(){},innerHTML:''};
let range=null;
const scale={width:()=>980,height:()=>20,getVisibleRange:()=>range};
const highlight={roles:new Map([[10,'primary']]),regions:[{id:'test',periods:new Set([10,60]),roles:new Map([[10,'primary']]),start_time:bars[80000].time,end_time:bars[80250].time}]};
const deps=['state','$','activeMas','currentMaHighlight','coord','isPositiveGap','esc','window','renderMaSegmentLayer'];
const vals=[state,()=>svg,()=>mas,()=>highlight,(t,v)=>({x:(t-(range?.from||0))/60,y:v}),x=>!!x,x=>String(x),{},()=> ''];
const make=code=>new Function(...deps,helper+'\n'+code+'\nreturn drawMALayer;')(...vals);
const before=make(original),after=make(revised);
for(const [a,b] of [[0,80],[79990,80010],[80000,80250],[80100,80100],[162000,162199]]){range={from:bars[a].time+1,to:bars[b].time};before();const expected=svg.innerHTML;after();assert.strictEqual(svg.innerHTML,expected,`range ${a}-${b}`);}
range={from:bars[80000].time,to:bars[80150].time};
for(let i=0;i<3;i++){before();after();}
function timed(fn){const t=performance.now();for(let i=0;i<20;i++)fn();return (performance.now()-t)/20;}
const oldMs=timed(before),newMs=timed(after);
console.log(JSON.stringify({bars:bars.length,visible:151,ma:periods.length,svg_cases:5,before_ms:oldMs,after_ms:newMs}));
const segmentNew=line('renderMaSegmentLayer');
const segmentOld=segmentNew.replace('const visibleBars=vr?barsInTimeRange(state.bars,vr.from,vr.to):state.bars,values=Array.isArray(seg.display_points)?seg.display_points:barsInTimeRange(visibleBars,seg.start_time,seg.end_time).map','const values=Array.isArray(seg.display_points)?seg.display_points:state.bars.filter(row=>row.time>=seg.start_time&&row.time<=seg.end_time).map');
assert.notStrictEqual(segmentNew,segmentOld);
state.rightPane='current';state.scanEvidence=null;state.draft={ma_segments:[{id:'cross',period:10,start_time:bars[70000].time,end_time:bars[90000].time},{id:'gap',period:60,start_time:bars[80000].time,end_time:bars[80200].time}]};
const makeSegment=code=>new Function(...deps,'savedEditingContextMatches',helper+'\n'+code+'\nreturn renderMaSegmentLayer;')(...vals,()=>false);
const oldSegment=makeSegment(segmentOld),newSegment=makeSegment(segmentNew);
for(const [a,b] of [[0,80],[79990,80010],[80000,80250],[80100,80100],[162000,162199]]){range={from:bars[a].time,to:bars[b].time};assert.strictEqual(newSegment(),oldSegment(),`segment ${a}-${b}`);}
const indexSource=source.match(/^let indexedBars=.*\nfunction liveBarIndex\(\).*$/m)[0];
const indexFn=new Function('state',indexSource+'\nreturn liveBarIndex;')(state);
let first=indexFn();assert.strictEqual(first,indexFn());assert.strictEqual(first.get(String(bars[80000].time)),80000);
state.bars=bars.slice(0,100);assert.notStrictEqual(indexFn(),first);assert.strictEqual(indexFn().size,100);
console.log('MA segment SVG equivalence and index invalidation passed');
// Saved MA labels must select the same bars even when ranges fall in gaps or outside history.
const select=new Function(helper+'\nreturn barsInTimeRange;')();
const uneven=[10,20,40,70,90].map(time=>({time}));
for(const [from,to] of [[0,5],[0,10],[11,39],[20,70],[21,69],[90,100],[100,200],[70,20]]){
  assert.deepStrictEqual(select(uneven,from,to),uneven.filter(b=>b.time>=from&&b.time<=to),`saved range ${from}-${to}`);
}
for(const logical of [{from:-8,to:-2},{from:-2,to:2.2},{from:1.1,to:3.9},{from:9,to:12}]){
  const old=uneven.flatMap((bar,i)=>i<logical.from||i>logical.to?[]:[bar]);
  const optimized=uneven.slice(Math.max(0,Math.ceil(logical.from)),Math.max(0,Math.min(uneven.length,Math.floor(logical.to)+1)));
  assert.deepStrictEqual(optimized,old,`logical ${JSON.stringify(logical)}`);
}
console.log('saved label range and viewport boundaries passed');
