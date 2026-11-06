const assert = require('node:assert/strict');
const fs = require('node:fs');

const indexMarkup = fs.readFileSync('research-ui/static/index.html', 'utf8');
const styles = fs.readFileSync('research-ui/static/styles.css', 'utf8');
const appSource = fs.readFileSync('research-ui/static/app.js', 'utf8');

// 1. Static markup checks
assert.match(indexMarkup, /id="liveAutoRefreshToggle"[^>]*type="checkbox"/, 'index.html contains liveAutoRefreshToggle');
assert.match(indexMarkup, /id="liveRefreshToggleLabel"/, 'index.html contains liveRefreshToggleLabel');
assert.match(styles, /\.live-refresh-toggle/, 'styles.css defines .live-refresh-toggle');
assert.match(styles, /\.dot\.green/, 'styles.css defines .dot.green pulse');

// 2. app.js logic presence checks
assert.match(appSource, /function isLiveContract\(contract\)/, 'isLiveContract is defined');
assert.match(appSource, /function syncLiveRefreshToggle\(\)/, 'syncLiveRefreshToggle is defined');
assert.match(appSource, /function applyLiveBarsUpdate\(dataset/, 'applyLiveBarsUpdate is defined');
assert.match(appSource, /async function checkAndRefreshLiveBars\(\)/, 'checkAndRefreshLiveBars is defined');
assert.match(appSource, /window\.setInterval\(\(\)=>checkAndRefreshLiveBars\(\)\.catch\(\(\)=>\{\}\),3000\)/, 'app.js sets 3s polling timer');

// 3. Logic functional simulation
// Test isLiveContract
function isLiveContract(contract) {
  if (!contract) return false;
  const cid = String(contract.id || '');
  const sym = String(contract.symbol || '');
  return cid.startsWith('tianqin:') || contract.source === 'Tianqin' || cid.startsWith('KQ.i@') || sym.startsWith('KQ.i@');
}

assert.equal(isLiveContract({ id: 'tianqin:KQ.i@DCE.p', source: 'Tianqin' }), true);
assert.equal(isLiveContract({ id: 'KQ.i@DCE.p' }), true);
assert.equal(isLiveContract({ symbol: 'KQ.i@CFFEX.IM' }), true);
assert.equal(isLiveContract({ id: 'mt4:EURUSD', source: 'MT4' }), false);
assert.equal(isLiveContract(null), false);

console.log('Live auto-refresh tests passed successfully.');

// Exercise the actual live refresh implementation, including a response that
// arrives after a frozen sample has been opened.
(async()=>{
  const vm=require('node:vm');
  const start=appSource.indexOf('(() => {'),end=appSource.indexOf('loadCollapsedGroups();renderLegend();',start);
  assert.ok(start>=0&&end>start);
  let resolveFetch,requests=0;
  const toggle={checked:true};
  const context={window:{fetch:async()=>{},BarsDatasetCache:{fetchBarsDataset(){requests++;return new Promise(resolve=>{resolveFetch=resolve;});}}},document:{hidden:false,getElementById(id){return id==='liveAutoRefreshToggle'?toggle:null;}},console,setTimeout,clearTimeout};
  vm.runInNewContext(appSource.slice(start,end)+'\nglobalThis.__liveState=state;globalThis.__toggleChanged=()=>liveRefreshToggleEpoch++; updateHeader=()=>{};renderPeriodStatus=()=>{};scheduleOverlayRedraw=()=>{globalThis.__redraws=(globalThis.__redraws||0)+1};indicateLiveBarUpdated=()=>{};\n})();',context);
  const ui=context.window.ResearchUI,state=context.__liveState;
  const frozenBars=[{time:100,open:1,high:3,low:1,close:2}],incoming={contract_id:'tianqin:X',timeframe:'1h',dataset_id:'new-live-dataset',bars:[...frozenBars,{time:200,open:2,high:4,low:2,close:3}]};
  Object.assign(state,{contract:{id:'tianqin:X'},timeframe:'1h',datasetId:'frozen-dataset',bars:frozenBars,editingId:'S-1'});
  assert.equal(ui.applyLiveBarsUpdate(incoming),false,'applying a refresh cannot replace an active frozen editor');
  assert.equal(state.datasetId,'frozen-dataset');assert.equal(state.bars,frozenBars);
  assert.equal(await ui.checkAndRefreshLiveBars(),false,'a frozen editor does not start a refresh');assert.equal(requests,0);
  state.editingId=null;state.chart={};state.candle={};
  const pending=ui.checkAndRefreshLiveBars();assert.equal(requests,1,'normal live polling can start');
  state.editingId='S-1';resolveFetch(incoming);
  assert.equal(await pending,false,'a request started earlier cannot replace the newly opened frozen editor');
  assert.equal(state.datasetId,'frozen-dataset');assert.equal(state.bars,frozenBars);
  state.editingId=null;state.loadingSampleId='S-2';
  assert.equal(ui.applyLiveBarsUpdate(incoming),false,'the frozen-load transition is protected too');
  state.loadingSampleId=null;
  let calls=[], range={from:0,to:4};
  const scale={getVisibleLogicalRange:()=>({...range}),setVisibleLogicalRange:r=>{range={...r};calls.push(['range',range]);}};
  const candle={setData:rows=>calls.push(['setData',rows]),update:row=>calls.push(['update',row])};
  Object.assign(state,{chart:{timeScale:()=>scale},candle,editingId:null,bars:frozenBars,datasetId:'old',datasetMeta:{dataset_id:'old'}});
  const data=(bars,id='new')=>({contract_id:'tianqin:X',timeframe:'1h',dataset_id:id,bars});
  assert.equal(ui.applyLiveBarsUpdate(data(frozenBars.map(x=>({...x})))),true);
  assert.equal(state.datasetId,'new');assert.deepEqual(calls,[],'metadata-only does not redraw or change range');
  for(const bad of [[],[{...frozenBars[0],high:0}],[{...frozenBars[0],time:NaN}],[frozenBars[0],frozenBars[0]],[{...frozenBars[0],close:Infinity}]]){
    const prior=state.bars,meta=state.datasetMeta;
    assert.equal(ui.applyLiveBarsUpdate(data(bad)),false);assert.equal(state.bars,prior);assert.equal(state.datasetMeta,meta);assert.deepEqual(calls,[]);
  }
  const tail={...frozenBars[0],close:2.5};ui.applyLiveBarsUpdate(data([tail]));
  assert.equal(calls[0][0],'update');assert.equal(calls.length,1,'tail update keeps viewport');calls=[];
  const next={time:200,open:2,high:4,low:2,close:3};ui.applyLiveBarsUpdate(data([tail,next]));
  assert.equal(calls[0][0],'update');assert.deepEqual(range,{from:1,to:5},'append shifts both edges equally');calls=[];
  ui.applyLiveBarsUpdate(data([{...tail,open:1.5},next]));assert.equal(calls[0][0],'setData','historical changes require a full update');assert.equal(calls.length,1);calls=[];
  range={from:0,to:.5};const prepended={time:50,open:1,high:2,low:1,close:1};ui.applyLiveBarsUpdate(data([prepended,{...tail,open:1.5},next]));
  assert.deepEqual(range,{from:1,to:1.5},'prepend preserves visible anchors');calls=[];
  const before=state.bars,beforeMeta=state.datasetMeta;let failures=0;candle.setData=rows=>{calls.push(['setData',rows]);if(!failures++)throw Error('simulated');};
  assert.equal(ui.applyLiveBarsUpdate(data([prepended,{...tail,open:1.6},next])),false);assert.equal(state.bars,before);assert.equal(state.datasetMeta,beforeMeta);assert.equal(calls.filter(x=>x[0]==='setData').length,2,'failed write rolls back');
  candle.setData=rows=>calls.push(['setData',rows]);calls=[];
  const sameMeta=state.datasetMeta;assert.equal(ui.applyLiveBarsUpdate(sameMeta),false,'304 identity is a no-op');
  const startRedraw=context.__redraws||0;const flagged=before.map((row,i)=>i===0?{...row,is_complete:true,gap_before:1}:row);
  assert.equal(ui.applyLiveBarsUpdate({...data(flagged),time_basis:'local'}),true);assert.equal(context.__redraws,startRedraw+1,'metadata affecting overlay redraws');assert.deepEqual(calls,[]);
  const priorState=state.bars,priorMeta=state.datasetMeta;
  assert.equal(ui.applyLiveBarsUpdate(data(flagged.slice(0,-1))),false,'short fallback cannot truncate the live tail');
  assert.equal(ui.applyLiveBarsUpdate(data([{time:300,open:1,high:2,low:1,close:2}])),false,'nonoverlapping future data rejected');
  assert.equal(state.bars,priorState);assert.equal(state.datasetMeta,priorMeta);
  const bar=t=>({time:t,open:1,high:2,low:1,close:2});const old=[100,200,300,400,500].map(bar);
  Object.assign(state,{bars:old,datasetMeta:data(old)});range={from:2.5,to:3.5};calls=[];
  ui.applyLiveBarsUpdate(data([100,150,200,300,350,400,500].map(bar)));
  assert.deepEqual(range,{from:4,to:5},'fractional historical anchor maps through an insertion and preserves span');
  const withHistory=state.bars;range={from:3,to:8};calls=[];
  const revised=withHistory.map((r,i)=>i===0?{...r,close:1.5}:r).concat(bar(600));
  ui.applyLiveBarsUpdate(data(revised));assert.deepEqual(range,{from:4,to:9},'tail follows with historical revision and fixed span');assert.equal(calls[0][0],'setData');
  const large=Array.from({length:1000},(_,i)=>bar(i+1)),small=large.slice(-50);
  Object.assign(state,{bars:large,datasetMeta:data(large)});range={from:100,to:250};calls=[];
  assert.equal(ui.applyLiveBarsUpdate(data(small)),false,'short fallback missing historical visible bars is rejected');assert.equal(state.bars,large);assert.deepEqual(calls,[]);
  range={from:900,to:1003};assert.equal(ui.applyLiveBarsUpdate(data(small)),true,'right-edge window permits a truncation containing its visible bars');assert.deepEqual(range,{from:-50,to:53});
  Object.assign(state,{bars:old,datasetMeta:data(old)});range={from:1,to:8};calls=[];
  ui.applyLiveBarsUpdate(data([100,150,200,300,400,500].map(bar)));assert.deepEqual(range,{from:2,to:9},'right-edge window follows history insertion when tail is unchanged');
  let rolling=Array.from({length:100},(_,i)=>bar(i+1));Object.assign(state,{bars:rolling,datasetMeta:data(rolling)});range={from:80,to:103};calls=[];
  for(let i=0;i<6;i++){rolling=rolling.slice(1).concat(bar(101+i));assert.equal(ui.applyLiveBarsUpdate(data(rolling)),true);assert.deepEqual(range,{from:80,to:103},'fixed-length rolling data keeps the right edge and span');}
  for(const key of ['chartInteractionDrag','layoutSplitterDrag','strategySplitterDrag']){state[key]={};assert.equal(ui.applyLiveBarsUpdate(data(revised)),false,key);assert.equal(await ui.checkAndRefreshLiveBars(),false,key);state[key]=null;}
  state.chart=null;assert.equal(await ui.checkAndRefreshLiveBars(),false,'no poll without chart');state.chart={timeScale:()=>scale};
  for(const key of ['aestheticCapture','reviewCaptureSession','activeLiveSignal','scanEvidence','savedPreviewSample']){state[key]={};assert.equal(ui.applyLiveBarsUpdate(data(before)),false,key);state[key]=null;}
  let pending2=ui.checkAndRefreshLiveBars();toggle.checked=false;resolveFetch(data(before));assert.equal(await pending2,false,'disabled after fetch');toggle.checked=true;
  pending2=ui.checkAndRefreshLiveBars();state.fetchSeq++;resolveFetch(data(before));assert.equal(await pending2,false,'A-B-A fetch sequence');
  pending2=ui.checkAndRefreshLiveBars();state.chart={timeScale:()=>scale};resolveFetch(data(before));assert.equal(await pending2,false,'chart replacement');
  pending2=ui.checkAndRefreshLiveBars();context.__toggleChanged();resolveFetch(data(before));assert.equal(await pending2,false,'off-on toggle invalidates pending response');
  for(const key of ['aestheticCapture','reviewCaptureSession','activeLiveSignal','scanEvidence','savedPreviewSample','chartInteractionDrag']){pending2=ui.checkAndRefreshLiveBars();state[key]={};resolveFetch(data(before));assert.equal(await pending2,false,'late '+key);state[key]=null;}

  console.log('Frozen editor live-refresh guard tests passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
