const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const appSource = fs.readFileSync(process.env.RANDOM_UNANNOTATED_APP_SOURCE || path.join(__dirname, '..', 'static', 'app.js'), 'utf8');
const indexMarkup = fs.readFileSync(path.join(__dirname, '..', 'static', 'index.html'), 'utf8');
assert.match(indexMarkup, /id="resetBtn"[^>]*title="[^"]*150根连续未标注K线[^"]*">随机150根/);

function makeElement() {
  return { innerHTML:'', textContent:'', value:'', hidden:false, disabled:false, checked:false, dataset:{}, options:[], style:{},
    clientWidth:900, clientHeight:400, listeners:[], classList:{add(){},remove(){},toggle(){}},
    previousElementSibling:{classList:{toggle(){}}}, addEventListener(type,handler){this.listeners.push({type,handler});},
    setAttribute(){}, getBoundingClientRect(){return{left:0,top:0,width:this.clientWidth,height:this.clientHeight};},
    querySelector(){return null;}, querySelectorAll(){return[];}, click(){for(const item of this.listeners.filter(x=>x.type==='click'))item.handler({preventDefault(){},stopPropagation(){}});},
  };
}
const elements=new Proxy({}, {get:(o,key)=>o[key]||=(makeElement())});
const context={window:{listeners:[],addEventListener(type,handler){this.listeners.push({type,handler});},setInterval(){return 0;},confirm(){return false;}},
  document:{getElementById:id=>elements[id],querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){}},
  fetch:async()=>({ok:true,status:200,statusText:'OK',json:async()=>({samples:[],errors:[]})}),
  ResizeObserver:class{observe(){}disconnect(){}},requestAnimationFrame(){},setTimeout,clearTimeout,setInterval(){return 0;},console};
vm.createContext(context);vm.runInContext(appSource,context);
const ui=context.window.ResearchUI,state=context.window.__sampleFocusTest.getState();
const bar=(time,extra={})=>({time,open:1,high:2,low:0,close:1,is_complete:true,...extra});
const bars=count=>Array.from({length:count},(_,i)=>bar(i+1));
const pick=(rows,samples=[],options={})=>ui.randomUnannotatedRange(rows,samples,[],{random:()=>0,...options});

assert.deepEqual(JSON.parse(JSON.stringify(pick(bars(150)))),{from:0,to:149,start_time:1,end_time:150},'150 candles form one exact 150-bar window');
assert.deepEqual(JSON.parse(JSON.stringify(pick(bars(149)))),{from:0,to:148,start_time:1,end_time:149},'149 candles use the full longest unannotated run');
assert.deepEqual(JSON.parse(JSON.stringify(pick(bars(1)))),{from:0,to:0,start_time:1,end_time:1},'one candle is centered on its actual logical index');
assert.equal(pick([]),null,'zero candles produce no destination');
assert.equal(pick(bars(150),[{context:{start_time:1,end_time:150,low:0,high:2}}]),null,'fully annotated candles provide no destination');

const split178=bars(178),fragmented=pick(split178,[{entry_candles:{start_time:20,end_time:21,low:0,high:2},ma_segments:[{start_time:160,end_time:161,period:5}]}]);
assert.deepEqual(JSON.parse(JSON.stringify(fragmented)),{from:21,to:158,start_time:22,end_time:159},'fragmented annotations remain separate ranges instead of excluding their outer envelope');
const rangeFields={entry_time:8,exit_time:90,entry_ma:{start_time:30,end_time:35,low:1,high:2},exit_candles:{start_time:40,end_time:45,low:0,high:3},entry_region:{start_time:50,end_time:52,low:0,high:3},add_position_points:[{time:60,price:1}],add_position_stop_losses:[{start_time:65,end_time:67,price:0}],ma_segments:[{start_time:70,end_time:72,period:5}],process_stages:[{box:{start_time:75,end_time:77,low:0,high:4}}]};
const extracted=ui.randomSampleRanges(rangeFields);
for(const time of [8,30,35,40,45,50,52,60,65,67,70,72,75,77,90])assert.ok(extracted.some(range=>!range.invalid&&Number(range.start_time)<=time&&Number(range.end_time)>=time),`projection range at ${time} is included`);
assert.equal(pick(bars(150),[{ma_config:{segments:[{period:5,color:'#fff'}]}}])?.invalid,undefined,'MA configuration without a research time interval does not fail range validation');
const legacy=ui.randomSampleRanges({legacy_entry_region:{start_time:12,end_time:14,low:0,high:3}});
assert.ok(legacy.some(range=>range.field==='legacy_entry_region'&&range.start_time===12),'legacy entry region is included');
const evolutionRanges=ui.randomSampleRanges({overall_range:{start_time:80,end_time:85,low:0,high:3},stages:[{box:{start_time:88,end_time:92,low:0,high:4}}]});
assert.ok(evolutionRanges.some(range=>range.start_time===80&&range.end_time===85)&&evolutionRanges.some(range=>range.start_time===88&&range.end_time===92),'evolution overall and stage ranges are included');
const missingEndpoint=ui.randomUnannotatedRange(bars(30),[{entry_ma:{start_time:5,end_time:100,low:0,high:2}}]);
assert.deepEqual(JSON.parse(JSON.stringify(missingEndpoint)),{from:0,to:3,start_time:1,end_time:4},'a missing range endpoint still excludes the covered in-chart portion');
assert.equal(pick(bars(30),[{entry_ma:{start_time:5,low:0,high:2}}])?.invalid,true,'an annotation range with a missing end is rejected');
assert.equal(pick(bars(30),[{entry_ma:{end_time:10,low:0,high:2}}])?.invalid,true,'an annotation range with a missing start is rejected');
assert.equal(pick(bars(30),[{add_position_points:[{price:1}]}])?.invalid,true,'an additional point with no time is rejected');
assert.equal(pick(bars(30),[{entry_ma:{start_time:100,end_time:5,low:0,high:2}}])?.invalid,true,'an invalid annotation time range fails closed');

const broken=bars(12);broken[3]={...broken[3],is_complete:false};broken[7]={...broken[7],gap_before:' YES '};
const runs=pick(broken);assert.deepEqual(JSON.parse(JSON.stringify(runs)),{from:7,to:11,start_time:8,end_time:12},'incomplete bars and explicit gaps split runs without calendar-gap heuristics');
const invalidRender=bars(12);invalidRender[3]={...invalidRender[3],high:NaN};
const compressed=pick(invalidRender);assert.deepEqual(JSON.parse(JSON.stringify(compressed)),{from:3,to:10,start_time:5,end_time:12},'finite-OHLC render filtering and invalid source rows keep logical indices aligned and runs split');
const unordered=bars(5);unordered[2]={...unordered[2],time:1.5};assert.deepEqual(JSON.parse(JSON.stringify(pick(unordered))),{from:0,to:1,start_time:1,end_time:2},'a timestamp that breaks ordering is excluded and splits the candidate runs');
const calendarGap=[bar(1),bar(2),bar(86402),bar(86403)];assert.equal(pick(calendarGap).end_time,86403,'calendar spacing alone does not split overnight or weekend runs');
const sparseTimes=[bar(1),bar(3),bar(5)];const betweenPoint=pick(sparseTimes,[{entry_time:2}]);assert.deepEqual(JSON.parse(JSON.stringify(betweenPoint)),{from:1,to:2,start_time:3,end_time:5},'a point between two available candles breaks the continuous candidate range while retaining both candles');const betweenMa=pick(sparseTimes,[{entry_ma:{start_time:1.5,end_time:2.5,low:0,high:2}}]);assert.deepEqual(JSON.parse(JSON.stringify(betweenMa)),{from:1,to:2,start_time:3,end_time:5},'a MA interval between sparse candles cannot be crossed by a candidate');

const optionsBars=bars(300),prefer=pick(optionsBars,[],{visibleRange:{from:0,to:149.5},lastRange:{from:0,to:149.5},random:()=>0});
assert.deepEqual(JSON.parse(JSON.stringify(prefer)),{from:150,to:299,start_time:151,end_time:300},'the selector prefers a 150-bar window that overlaps neither the current nor previous view');
const repeated=pick(bars(150),[],{lastRange:{from:0,to:149},random:()=>0});assert.equal(repeated.repeatUnavoidable,true,'when the only candidate repeats the previous range, the selector reports the unavoidable repeat');
const largeRange=pick(bars(50000),[],{random:()=>0});assert.deepEqual(JSON.parse(JSON.stringify(largeRange)),{from:0,to:149,start_time:1,end_time:150},'a large logical candle series selects an exact 150-bar window');

function setupAsync({rowCount=160,editingId=null,revision=null}={}){
  state.contract={id:'C-1'};state.timeframe='1d';state.datasetId='FROZEN-1';state.datasetMeta={time_basis:'utc-close'};state.bars=bars(rowCount);state.strategy={id:'STR-1',purpose:'entry'};state.editingId=editingId;state.editingSampleRevision=revision;state.draft=ui.emptyDraft();state.dirty=Boolean(editingId);state.chart={range:{from:0,to:149},appliedOptions:null,priceScaleApplied:[],priceScale(axis){return{applyOptions:value=>{thisChart.priceScaleApplied.push({axis,...value});}};},timeScale(){return{getVisibleLogicalRange:()=>thisChart.range,setVisibleLogicalRange:value=>{thisChart.range=value;},width:()=>700,options:()=>({maxBarSpacing:100}),applyOptions:value=>{thisChart.appliedOptions=value;}};}};const thisChart=state.chart;state.sampleSaveInFlight=null;state.sampleDeleteInFlight=false;state.loadingSampleId=null;state.savedEditInFlight=false;state.savedEditCommitting=false;state.strategySelectionInFlight=false;state.strategyDeletionInFlight=false;state.loadingMatchId=null;state.scanEvidence=null;state.reviewCaptureSession=null;state.feedbackSaveInFlight=null;state.maBrushDrag=null;state.chartInteractionDrag=null;state.drawingInteractionSeq=0;state.layoutSplitterDrag=null;state.strategySplitterDrag=null;state.scanRequestSeq=0;state.activeRun=null;state.fetchSeq=12;state.savedAnnotationsSeq=6;state.modeEpoch=2;state.savedPreviewSeq=3;state.savedInPlaceEditSeq=0;state.savedEditingContext=null;state.savedBrowseOrigin=null;state.rightPane='current';elements.resetBtn.disabled=false;return thisChart;
}
const response=data=>({ok:true,status:200,statusText:'OK',json:async()=>data});
const project=samples=>({samples,errors:[]});
(async()=>{
  // Full strategy projection is independent of the history checkbox and includes every returned strategy.
  const liveChart=setupAsync({rowCount:160,editingId:'S-8',revision:4}),draftRef=state.draft,barsRef=state.bars;
  elements.toast.textContent='';
  elements.showSavedAnnotations.checked=false;
  const calls=[];context.fetch=async url=>{calls.push(String(url));return response(project([{strategy_id:'OTHER-STRATEGY',sample_id:'S-9',contract_id:'C-1',timeframe:'1d',time_basis:'utc-close',context:{start_time:1,end_time:10,low:0,high:2}}]));};
  assert.equal(await ui.jumpToRandomUnannotated(),true,'a complete all-strategy projection allows the random jump');
  assert.equal(liveChart.range.from,10,'the latest projection excludes its annotated interval');
  assert.equal(liveChart.range.to,159,'the selector preserves the 150-bar width');assert.deepEqual(JSON.parse(JSON.stringify(liveChart.priceScaleApplied)),[{axis:'right',autoScale:true}],'successful 150-bar navigation restores right-axis autoscaling');
  assert.equal(state.chart,liveChart);assert.equal(state.bars,barsRef);assert.equal(state.draft,draftRef);assert.equal(state.editingId,'S-8');assert.equal(state.editingSampleRevision,4,'random navigation does not change frozen editor identity');
  assert.match(calls[0],/contract_id=C-1&timeframe=1d/,'the endpoint is scoped to the loaded contract and timeframe');assert.match(elements.toast.textContent,/随机150根/,'the success toast states the selected bar count');
  const fullChart=setupAsync({rowCount:160});context.fetch=async()=>response(project([{contract_id:'C-1',timeframe:'1d',context:{start_time:1,end_time:160,low:0,high:2}}]));const fullBefore=JSON.stringify(fullChart.range);assert.equal(await ui.jumpToRandomUnannotated(),false,'a fully annotated chart has no random destination');assert.equal(JSON.stringify(fullChart.range),fullBefore,'a fully annotated chart keeps its viewport');assert.equal(fullChart.priceScaleApplied.length,0,'a fully annotated chart does not change price-axis scaling');assert.match(elements.toast.textContent,/没有可跳转的未标注区间/,'a fully annotated chart explains why it did not move');
const singleChart=setupAsync({rowCount:1});context.fetch=async()=>response(project([]));assert.equal(await ui.jumpToRandomUnannotated(),true,'one remaining candle is navigable');assert.deepEqual(JSON.parse(JSON.stringify(singleChart.range)),{from:0,to:0},'the public range is exactly the selected logical candle');assert.deepEqual(JSON.parse(JSON.stringify(singleChart.appliedOptions)),{maxBarSpacing:700},'single-candle navigation raises max spacing so the chart can show one candle');assert.deepEqual(JSON.parse(JSON.stringify(singleChart.priceScaleApplied)),[{axis:'right',autoScale:true}],'single-candle navigation restores right-axis autoscaling');
  const shortChart=setupAsync({rowCount:159});context.fetch=async()=>response(project([{contract_id:'C-1',timeframe:'1d',entry_ma:{start_time:1,end_time:10,low:0,high:2}}]));assert.equal(await ui.jumpToRandomUnannotated(),true,'a 149-bar available run is still navigable');assert.match(elements.toast.textContent,/没有连续150根未标注行情，已跳转到最长可用的 149 根/,'short-run feedback reports the actual selected count');assert.equal(shortChart.range.to-shortChart.range.from+1,149,'short-run viewport contains only the longest available run');assert.deepEqual(JSON.parse(JSON.stringify(shortChart.priceScaleApplied)),[{axis:'right',autoScale:true}],'short-run navigation restores right-axis autoscaling');

  const preflightChart=setupAsync();state.savedInPlaceEditSeq=22;let preflightCalls=0;context.fetch=async()=>{preflightCalls++;return response(project([]));};assert.equal(await ui.jumpToRandomUnannotated(),false,'saved-sample preflight loading blocks random navigation');assert.equal(preflightCalls,0,'busy preflight state prevents the projection request');assert.deepEqual(JSON.parse(JSON.stringify(preflightChart.range)),{from:0,to:149},'busy preflight state leaves the active viewport unchanged');state.savedInPlaceEditSeq=0;
  const draftChart=setupAsync();state.draft.entry_ma={start_time:1,end_time:10,low:0,high:2};context.fetch=async()=>response(project([]));assert.equal(await ui.jumpToRandomUnannotated(),true,'the chart-bound current draft is included in exclusions');assert.equal(draftChart.range.from,10,'the current draft range is excluded');
  const originChart=setupAsync();state.rightPane='saved';state.draft=ui.emptyDraft();state.savedBrowseOrigin={chart:{contract:{id:'C-1'},timeframe:'1d'},editor:{draft:{entry_candles:{start_time:1,end_time:10,low:0,high:2}},evolution:{overall_range:{start_time:1,end_time:10,low:0,high:2}}}};assert.equal(await ui.jumpToRandomUnannotated(),true,'the suspended chart-bound draft is included while browsing saved samples');assert.equal(originChart.range.from,10,'the matching saved-browse origin range is excluded');
  const unrelatedOriginChart=setupAsync({rowCount:150});state.rightPane='saved';state.draft=ui.emptyDraft();state.savedBrowseOrigin={chart:{contract:{id:'OTHER'},timeframe:'1d'},editor:{draft:{entry_candles:{start_time:1,end_time:10,low:0,high:2}}}};assert.equal(await ui.jumpToRandomUnannotated(),true,'a suspended draft from another contract is not applied to the current chart');assert.equal(unrelatedOriginChart.range.from,0,'a mismatched saved-browse origin cannot exclude bars in this chart');

  for(const bad of [{samples:[],errors:[{strategy_id:'broken'}]},{samples:[],errors:[],partial:true},{samples:[{contract_id:'C-1',timeframe:'1d',context:{start_time:'bad',end_time:4}}],errors:[]}]){
    const activeChart=state.chart,before=JSON.stringify(activeChart.range),priceScaleBefore=activeChart.priceScaleApplied.length;context.fetch=async()=>response(bad);assert.equal(await ui.jumpToRandomUnannotated(),false);assert.equal(state.chart,activeChart,'a rejected projection does not replace the active chart');assert.equal(JSON.stringify(state.chart.range),before,'partial or invalid projections leave the active viewport unchanged');assert.equal(activeChart.priceScaleApplied.length,priceScaleBefore,'a rejected projection does not change price-axis scaling');
  }
  context.fetch=async()=>response(project([{contract_id:'C-1',timeframe:'1d',time_basis:'exchange-local',context:{start_time:2,end_time:4,low:0,high:2}}]));
  const basisChart=state.chart,beforeBasis=JSON.stringify(basisChart.range),basisScaleBefore=basisChart.priceScaleApplied.length;assert.equal(await ui.jumpToRandomUnannotated(),false);assert.equal(state.chart,basisChart,'a time-basis conflict does not replace the active chart');assert.equal(JSON.stringify(state.chart.range),beforeBasis,'a known time-basis conflict fails closed on the active viewport');assert.equal(basisChart.priceScaleApplied.length,basisScaleBefore,'a time-basis conflict does not change price-axis scaling');
  const networkChart=state.chart,beforeNetwork=JSON.stringify(networkChart.range),networkScaleBefore=networkChart.priceScaleApplied.length;context.fetch=async()=>{throw new Error('offline');};assert.equal(await ui.jumpToRandomUnannotated(),false);assert.equal(state.chart,networkChart,'a network failure does not replace the active chart');assert.equal(JSON.stringify(state.chart.range),beforeNetwork,'network failure leaves the active viewport unchanged');assert.equal(networkChart.priceScaleApplied.length,networkScaleBefore,'a network failure does not change price-axis scaling');

  let releaseViewChange;context.fetch=()=>new Promise(resolve=>{releaseViewChange=resolve;});const movedChart=setupAsync();const movedPromise=ui.jumpToRandomUnannotated();movedChart.range={from:7,to:156};releaseViewChange(response(project([])));assert.equal(await movedPromise,false,'a user viewport move during projection loading cancels the pending jump');assert.deepEqual(JSON.parse(JSON.stringify(movedChart.range)),{from:7,to:156},'the user-selected viewport is preserved after the delayed response');assert.equal(movedChart.priceScaleApplied.length,0,'a user viewport move during projection loading does not change price-axis scaling');

  let release;context.fetch=()=>new Promise(resolve=>{release=resolve;});const staleChart=setupAsync();const stalePromise=ui.jumpToRandomUnannotated();assert.equal(elements.resetBtn.disabled,true,'the jump button is disabled while the projection is pending');assert.equal(await ui.jumpToRandomUnannotated(),false,'a second click cannot start a duplicate request');state.fetchSeq++;release(response(project([])));assert.equal(await stalePromise,false,'an expired chart fetch identity cancels the request');assert.equal(staleChart.range.from,0,'an expired request cannot move the chart');assert.equal(staleChart.priceScaleApplied.length,0,'an expired request does not change price-axis scaling');assert.equal(elements.resetBtn.disabled,false,'the button is restored after an expired response');

  let releaseDrag;context.fetch=()=>new Promise(resolve=>{releaseDrag=resolve;});const dragChart=setupAsync();const dragPromise=ui.jumpToRandomUnannotated();state.maBrushDrag={id:1};releaseDrag(response(project([])));assert.equal(await dragPromise,false,'an active stroke during projection loading blocks viewport movement');assert.equal(dragChart.range.from,0,'the request does not take the viewport from an active stroke');assert.equal(elements.resetBtn.disabled,false,'the button is restored after an active-stroke guard');
  let releaseFinishedStroke;context.fetch=()=>new Promise(resolve=>{releaseFinishedStroke=resolve;});const finishedStrokeChart=setupAsync();const finishedStrokePromise=ui.jumpToRandomUnannotated();state.drawingInteractionSeq++;releaseFinishedStroke(response(project([])));assert.equal(await finishedStrokePromise,false,'a drawing stroke completed during projection loading invalidates the pending jump');assert.equal(finishedStrokeChart.range.from,0,'the pending request cannot move the chart after the user finishes a new stroke');
  setupAsync();state.sampleDeleteInFlight=true;assert.equal(await ui.jumpToRandomUnannotated(),false,'an in-progress sample deletion blocks random navigation');state.sampleDeleteInFlight=false;
  console.log('random unannotated range tests passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
