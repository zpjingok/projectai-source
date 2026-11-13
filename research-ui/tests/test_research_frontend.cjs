const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const markup = fs.readFileSync('research-ui/static/index.html', 'utf8');
const styles = fs.readFileSync('research-ui/static/styles.css', 'utf8');
for (const id of ['researchMetaTools','metaFamily','metaGroups','metaMainMa','metaAuxMa','metaEventId','metaHypotheses','processStageList','processStageEditor','correctionReason','correctionSource','correctionHistoryView','researchProgressStatus','researchProgressArtifacts','dynamicMaPanel','dynamicMaSvg','scanDiagnostics']) {
  assert.match(markup, new RegExp(`id="${id}"`), `${id} is present in the interface`);
}
assert.doesNotMatch(markup,/id="sampleGroupFilter"|id="sampleGroupCount"/,'the 样本分组 filter row was removed (ZPJ 2026-11-09)');
assert.match(markup,/data-mode="observation-point"/,'observation anchor click mode is present');
assert.match(markup,/data-mode="confirmation-point"/,'confirmation anchor click mode is present');
assert.match(markup, /<script src="\/dynamic-ma\.js"><\/script><script>[\s\S]*ResearchMAUnderlay[\s\S]*<\/script>(?:<script src="bars-dataset-cache\.js(?:\?v=[^"]*)?"><\/script>)?<script src="app\.js(?:\?v=[^"]*)?"><\/script>/);
assert.match(styles, /\.research-meta-tools input,[\s\S]*width:\s*100%/);
assert.match(styles, /font:\s*9pt var\(--sans\)/);
assert.match(markup,/id="candidateRuleStatus"[\s\S]*id="refreshRulesBtn"[\s\S]*id="openRuleImportBtn"/,'research rules are discovered from the strategy, with manual JSON import under advanced controls');
assert.match(markup,/id="matchFilter"[\s\S]*<option value="pending">待处理<\/option><option value="reviewed">已评价<\/option><option value="skipped">已略过<\/option><option value="all">全部<\/option>/,'continuous review exposes the four queue states');
for (const id of ['skipMatchBtn','undoDispositionBtn','collectMatchBtn','queueCounts']) assert.match(markup,new RegExp(`id="${id}"`),`${id} is available in the review queue`);
assert.match(markup,/id="returnEarlierCaptureBtn"[^>]*>返回此前采集草稿/,'an earlier suspended manual draft can be reopened');

const els = new Proxy({}, { get: (o,k) => o[k] ||= {
  innerHTML:'',textContent:'',value:'',hidden:false,disabled:false,checked:false,dataset:{},options:[],style:{},
  classList:{toggle(){},add(){},remove(){}},previousElementSibling:{classList:{toggle(){}}},
  addEventListener(){},setAttribute(){},showPicker(){},querySelector(){return null;},
  get clientWidth(){return 800;},get clientHeight(){return 400;},
} });
const context={
  window:{LightweightCharts:null,addEventListener(){},setInterval(){return 0;},confirm(){return false;}},
  document:{getElementById:id=>els[id],querySelector:()=>null,querySelectorAll:()=>[]},
  fetch:async()=>{throw new Error('test stub');},ResizeObserver:class{observe(){}disconnect(){}},
  requestAnimationFrame:fn=>fn(),console,setTimeout,clearTimeout,setInterval:()=>0,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync('research-ui/static/app.js','utf8'),context);
const ui=context.window.ResearchUI, state=context.window.__sampleFocusTest.getState(), scanUI=context.window.__ruleMatchTest;

const sample=ui.sampleToDraft({
  direction:'short',entry_time:null,entry_price_mode:'open',
  research_meta:{family:'MA联动',groups:['A'],main_ma:[30],aux_ma:[5],event_id:'E-1',hypotheses:'待验证'},
  process_stages:[{id:'p1',name:'缓慢收敛',box:{start_time:20,end_time:40,low:8,high:10},note:'边界不确定',ma_periods:[30],boundary_uncertain:true}],
  observation_time:25,confirmation_time:40,
});
assert.equal(sample.entry_time,null,'metadata restore does not invent a trade entry point');
assert.equal(sample.research_meta.main_ma[0],30);
assert.equal(sample.process_stages[0].note,'边界不确定');
assert.equal(sample.observation_time,25);
assert.equal(ui.canSaveDraft(sample),true,'a process-stage box alone is a saveable research sample');
assert.equal(ui.canSaveDraft({...sample,process_stages:[{...sample.process_stages[0],box:null}]}),false,'an undrawn placeholder is not a sample frame');

const bars=Array.from({length:100},(_,i)=>({time:i*10,open:10,high:12,low:8,close:10,is_complete:true}));
const range=ui.sampleFocusRange({context:{start_time:100,end_time:200,low:8,high:12},process_stages:[{box:{start_time:700,end_time:800,low:7,high:13}}],confirmation_time:850},bars);
assert.ok(range.from<=100&&range.to>=850,'new process and confirmation anchors expand the saved chart window');
const contextOnly=ui.sampleFocusRange({context:{start_time:100,end_time:200,low:8,high:12}},bars);
assert.equal(contextOnly.from,100,'legacy context-only start remains stable');assert.equal(contextOnly.to,200,'legacy context-only end remains stable');

state.strategy={id:'STR-1',purpose:'entry'};state.contract={id:'wind:X'};state.timeframe='1d';state.datasetId='D-1';state.bars=bars;
state.draft=sample;
Object.assign(els.directionField,{value:'short'});
Object.assign(els.metaFamily,{value:'MA联动'});Object.assign(els.metaGroups,{value:'A'});Object.assign(els.metaMainMa,{value:'30'});Object.assign(els.metaAuxMa,{value:'5'});Object.assign(els.metaEventId,{value:'E-1'});Object.assign(els.metaHypotheses,{value:'待验证'});
const sent=ui.serializePayload();
assert.equal(sent.direction,'short');
assert.equal(sent.process_stages[0].id,'p1');
assert.equal(sent.research_meta.event_id,'E-1');
assert.equal(sent.observation_time,25);
assert.equal(sent.confirmation_time,40);
assert.equal(sent.entry_time,null,'process metadata remains separate from planned entry/exit values');

// Review to capture preserves the exact frozen chart and suspends prior editor revisions.
let logicalRange={from:12,to:47},rangeWrites=0;state.chart={remove(){},timeScale(){return{getVisibleLogicalRange(){return logicalRange;},setVisibleLogicalRange(r){logicalRange={...r};rangeWrites++;},getVisibleRange(){return null;}};}};
state.contract={id:'tianqin:IM'};state.timeframe='1d';state.datasetId='FROZEN-IM-2022';state.datasetMeta={dataset_id:state.datasetId};state.bars=bars;state.rightPane='match';state.scanTab='rule';const priorBars=bars.slice(0,10);state.scanEvidence={run:{run_id:'RUN-1'},match:{match_id:'M-1',contract_id:state.contract.id,timeframe:'1d'},dataset:{dataset_id:state.datasetId,contract_id:state.contract.id,timeframe:'1d',bars},previousView:{contract:{id:'wind:OLD'},timeframe:'5m',timeframes:['5m'],datasetId:'PRIOR-DATA',datasetMeta:{dataset_id:'PRIOR-DATA'},bars:priorBars,activeMaConfig:[],visibleRange:null}};state.draft=sample;state.dirty=true;state.editingId='S-7';state.editingSampleRevision=4;
let switchFetches=[];context.fetch=async url=>{switchFetches.push(String(url));if(String(url).includes('/api/saved-annotations?'))return{ok:true,status:200,statusText:'OK',async json(){return{samples:[],errors:[]};}};throw new Error('mode switching must not fetch chart data');};
assert.equal(scanUI.setRightPane('current'),true,'top collect mode opens a fresh manual capture');
assert.equal(state.contract.id,'tianqin:IM');assert.equal(state.timeframe,'1d');assert.equal(state.datasetId,'FROZEN-IM-2022');assert.equal(state.bars,bars,'frozen match bars are retained');assert.equal(state.dirty,false,'fresh capture starts clean');assert.equal(state.editingId,null,'fresh capture is independent of an earlier sample');assert.equal(state.draft.context,null,'machine annotations are not copied into the manual draft');assert.deepEqual(logicalRange,{from:12,to:47});assert.ok(switchFetches.every(url=>url.includes('/api/saved-annotations?')),'mode changes do not fetch chart bars');const manualPayload=ui.serializePayload();assert.deepEqual({...manualPayload.source_match_capture},{strategy_id:'STR-1',run_id:'RUN-1',match_id:'M-1',contract_id:'tianqin:IM',timeframe:'1d',dataset_id:'FROZEN-IM-2022'},'manual save carries only a trusted match identity pointer');state.strategy.purpose='evolution';const evolutionPayload=ui.serializePayload();assert.deepEqual({...evolutionPayload.source_match_capture},{...manualPayload.source_match_capture},'evolution manual captures carry the same frozen-source reference');state.strategy.purpose='entry';
assert.equal(scanUI.setRightPane('match'),true,'returning restores the same review match');assert.equal(state.scanEvidence.match.match_id,'M-1');assert.equal(state.datasetId,'FROZEN-IM-2022');assert.equal(state.dirty,false,'the temporary capture remains separate while the earlier manual draft stays suspended');
assert.equal(scanUI.setRightPane('current'),true,'returning again restores the clean capture draft');assert.equal(state.dirty,false);assert.equal(state.editingId,null);assert.equal(scanUI.setRightPane('saved'),true,'opening the saved-sample list does not discard the capture session');assert.ok(state.reviewCaptureSession,'the frozen capture source remains available while browsing saved samples');assert.equal(scanUI.setRightPane('current'),true,'returning from the saved list restores the capture view');assert.equal(ui.serializePayload().source_match_capture.dataset_id,'FROZEN-IM-2022','the frozen-source pointer remains attached after browsing saved samples');state.mode='ma-brush';els.modeText.textContent='已锁定 MA35';assert.equal(scanUI.returnToEarlierCapture(),true,'the earlier draft has an explicit return action');assert.equal(state.mode,null,'restoring a draft exits drawing mode');assert.equal(els.modeText.textContent,'浏览模式','restoring a draft synchronizes the drawing toolbar and scroll mode');assert.equal(state.contract.id,'wind:OLD');assert.equal(state.timeframe,'5m');assert.equal(state.datasetId,'PRIOR-DATA');assert.equal(state.bars,priorBars,'the earlier draft restores its own chart dataset');assert.equal(state.editingId,'S-7');assert.equal(state.editingSampleRevision,4);assert.equal(state.dirty,true);assert.equal(state.draft.process_stages[0].id,'p1');assert.ok(switchFetches.every(url=>url.includes('/api/saved-annotations?')),'mode changes do not fetch chart bars');
els.sampleNote.value='上一条备注';els.directionField.value='short';scanUI.resetSampleForm();assert.equal(els.sampleNote.value,'','a successful new capture starts without the previous sample note');assert.equal(els.directionField.value,'long','the new capture form resets to its default direction');
state.scanEvidence=null;state.reviewCaptureSession=null;state.chart=null;state.rightPane='current';state.draft=sample;state.editingId=null;state.editingSampleRevision=null;state.dirty=false;


const reviewState=scanUI.getState();
reviewState.scanMatches=[
  {match_id:'Q-P',fingerprint:'FP-P',queue_state:'pending'},
  {match_id:'Q-R',fingerprint:'FP-R',queue_state:'reviewed'},
  {match_id:'Q-S',fingerprint:'FP-S',queue_state:'skipped'},
];
els.matchFilter.value='pending';
assert.deepEqual(scanUI.visibleMatches().map(x=>x.match_id),['Q-P'],'pending is the initial continuous-review queue');
els.matchFilter.value='reviewed';
assert.deepEqual(scanUI.visibleMatches().map(x=>x.match_id),['Q-R'],'completed evaluation has its own queue state');
els.matchFilter.value='skipped';
assert.deepEqual(scanUI.visibleMatches().map(x=>x.match_id),['Q-S'],'skipped candidates are excluded from evaluation counts');
els.matchFilter.value='all';
assert.equal(scanUI.visibleMatches().length,3,'all shows pending, reviewed, and skipped matches together');
assert.match(fs.readFileSync('research-ui/static/app.js','utf8'),/storage_epoch/,'strategy storage epoch participates in restored review state');
assert.match(fs.readFileSync('research-ui/static/app.js','utf8'),/review-progress/,'queue position is saved through the strategy review-progress API');
assert.match(fs.readFileSync('research-ui/static/app.js','utf8'),/\/collect/,'machine hits can be idempotently collected into the sample library');

const source=fs.readFileSync('research-ui/static/app.js','utf8');
assert.match(source,/body\.expected_revision=state\.editingSampleRevision/,'sample edits send the revision they loaded');
assert.match(source,/body\.correction=\{reason,source\}/,'correction metadata is sent when supplied');
assert.match(source,/saving\?\(evolution\?'正在保存案例…':'正在保存标注…'\)/,'the save button exposes its in-flight state');
assert.match(source,/renderSamples\(\);toast\(token\.purpose==='evolution'\?'正在保存案例…':'正在保存标注…'\);try\{return await saveSampleCore/,'the pending save toast appears before the network request');
assert.match(source,/const savedSample=savedResult\?\.sample;if\(savedSample\)\{const savedIndex=state\.samples\.findIndex\(x=>x\.id===savedSample\.id\);if\(savedIndex>=0\)state\.samples\[savedIndex\]=savedSample;else state\.samples\.push\(savedSample\);\}/,'a confirmed save upserts the server-returned sample locally');
assert.doesNotMatch(source,/else await selectStrategy\(token\.sid,\{internal:true,saveCompletion:true\}\)/,'a confirmed save does not block on reloading the entire strategy');
assert.match(source,/correction_history/,'historical correction audit is shown as read-only text');
assert.match(source,/renderScanDiagnostics\(\)/,'scan quality diagnostics are rendered from run data');
assert.match(source,/component_results:match\.component_results/,'process match detail exposes evaluated component results');
assert.match(source,/xOffset/,'dynamic plot receives the chart-to-panel horizontal offset');
assert.match(source,/尚未画框，请完成阶段框或删除该阶段/,'saving cannot silently drop an unboxed process stage');
assert.ok(source.includes("if($('processStageTools'))$('processStageTools').hidden=true"),'the right-pane stage panel stays hidden; stages are added from the drawing toolbar (ZPJ 2026-11-12)');

const progress=context.window.__researchProgressTest, progressState=progress.getState();
progressState.strategy={id:'STR-P',research_progress:{status:'discussion',note:'server note',artifacts:[],history:[]}};
progress.render();
els.researchProgressStatus.value='candidate';els.researchProgressNote.value='unsaved progress';els.researchProgressArtifacts.value='draft | notes.md';
progress.capture();
els.processStageName.value='change sample annotation';progressState.dirty=true;
progress.render();
assert.equal(els.researchProgressStatus.value,'candidate','redrawing sample controls preserves the unsaved progress status');
assert.equal(els.researchProgressNote.value,'unsaved progress','redrawing sample controls preserves the unsaved progress note');
assert.equal(els.researchProgressArtifacts.value,'draft | notes.md','redrawing sample controls preserves unsaved artifact paths');
assert.equal(progress.confirmDiscard(),false,'switching away warns when either sample or research progress is dirty');

reviewState.strategy={id:'STR-A',purpose:'entry'};
reviewState.researchMeta={paths:{current_research:{relative_path:'research/current.md',absolute_path:'E:/private/research/current.md'}}};
reviewState.candidateStatus={state:'ready',current_rule_id:'R-NEW',current_rule_version:'3'};
reviewState.ruleList=[{rule_id:'R-OLD',version:'1'},{rule_id:'R-NEW',version:'3'}];
els.ruleVersionSelect.value='R-OLD@1';
scanUI.renderRuleVersions();
assert.equal(els.ruleVersionSelect.value,'R-NEW@3','new scans default to the current candidate rule');
scanUI.renderCandidateStatus();
assert.equal(els.candidateRuleStatus.title,'research/current.md','candidate status presents the relative current research path');

(async()=>{
  let resolveOldProgress;
  context.fetch=(_url,_options)=>new Promise(resolve=>{resolveOldProgress=()=>resolve({ok:true,status:200,statusText:'OK',async json(){return {review_progress:{run_id:'RUN-OLD',match_id:'M-OLD',filter:'pending'}};}});});
  const oldWrite=scanUI.persistReviewProgress({run_id:'RUN-OLD',match_id:'M-OLD'});
  await Promise.resolve();
  reviewState.strategy={id:'STR-B',purpose:'entry'};
  reviewState.reviewProgress={run_id:'RUN-B',match_id:null,filter:'pending'};
  resolveOldProgress();
  assert.equal(await oldWrite,false,'a late progress response from the previous strategy is ignored');
  assert.equal(reviewState.reviewProgress.run_id,'RUN-B','a previous strategy response cannot overwrite the active strategy position');

  context.fetch=async(url,options={})=>{
    assert.equal(url,'/api/strategies/STR-B/research/refresh');
    assert.equal(options.method,'POST');
    return {ok:true,status:200,statusText:'OK',async json(){return {refreshed:true,paths:{current_research:{relative_path:'research/now.md',absolute_path:'E:/private/research/now.md'}}};}};
  };
  reviewState.samples=[{id:'S-1'}];
  assert.equal(await scanUI.generateMarkdown({allowUnsavedDraft:true}),true,'refresh updates the current research entry');
  assert.match(els.mdResult.innerHTML,/research\/now\.md/,'refresh displays the path from the paths object');
  assert.doesNotMatch(els.mdResult.innerHTML,/\[object Object\]/,'path objects are never rendered as JavaScript object labels');
})().catch(error=>{console.error(error);process.exitCode=1;});
console.log('research metadata frontend tests passed');
