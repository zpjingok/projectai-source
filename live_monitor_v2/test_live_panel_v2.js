'use strict';
// Deterministic network/DOM execution of the actual research workbench panel.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert/strict');
const ROOT=path.join(__dirname,'..');
class Element{constructor(){this.value='';this.textContent='';this.innerHTML='';this.hidden=false;this.disabled=false;this.dataset={};this.events={};this.style={};this.classList={add(){},remove(){},toggle(){}};}addEventListener(n,f){this.events[n]=f;}setAttribute(){}removeAttribute(){}}
const defer=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
const tick=async()=>{for(let i=0;i<10;i++)await new Promise(r=>setImmediate(r));};
const response=v=>({ok:true,status:200,json:async()=>v});
const signal=id=>({signal_id:id,dataset_id:'live_snapshot_v2:'+id+':fixture',name:id,symbol:id,timeframe:'60m',direction:'long',backend_version:'v2',engine_source:'e08_adaptive',tier:'tier1_action',signal_time:1,signal_dt:'fixture',entry_price:100,prefilled_sample_draft:{}});
const detail=id=>({signal:signal(id),dataset:{dataset_id:signal(id).dataset_id,bars:[]},enriched_draft:{outcome:'pending'}});
async function main(){
  const els=new Map(),el=id=>{if(!els.has(id))els.set(id,new Element());return els.get(id);};
  let editor={datasetId:'ordinary',stamp:'original',busy:false},allowLeave=true,saved=0,offline=false;
  const reads={A:defer(),B:defer(),C:defer()},write=defer(),requests=[],storage=new Map(),loads=[];
  const summary={signals:['A','B','C'].map(signal),counts:{total_signals:3,tier1_count:3,unreviewed_count:3,e08_adaptive:3},pagination:{page:1,pages:1},heartbeat:{},target_strategy_id:'STR-V2-0012',csrf_token:'fixture-token'};
  const root={localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},ResearchUI:{
    liveMonitorContext:()=>({...editor}),confirmLiveMonitorChange:()=>allowLeave,
    clearLiveMonitorSelection:()=>{editor={datasetId:editor.datasetId,stamp:'cleared',busy:false};},
    loadLiveSignalSnapshot:async(s,d,draft)=>{loads.push(s.signal_id);assert.equal(draft.outcome,'pending');editor={datasetId:d.dataset_id,stamp:'loaded-'+s.signal_id,busy:false};return true;},
    serializePayload:()=>({dataset_id:editor.datasetId,note:editor.stamp}),liveMonitorSampleSaved:()=>saved++}};
  const context={window:root,document:{getElementById:el,readyState:'complete'},setInterval:()=>0,setTimeout:()=>0,clearTimeout(){},AbortController,console,
    fetch:async(url,opts={})=>{requests.push({url,...opts});if(url.includes('/summary')){if(offline&&url.startsWith('http:'))throw new Error('offline fixture');return response(summary);}if(opts.method==='POST')return write.promise;return reads[url.split('/').at(-1)].promise;}};
  vm.runInNewContext(fs.readFileSync(path.join(ROOT,'research-ui/static/live-monitor.js'),'utf8'),context);
  await tick();assert.ok(requests[0].url.startsWith('http://127.0.0.1:8781/api/live-monitor-v2/summary'));
  summary.heartbeat={mode:'live_tianqin_5m_daemon',status:'ok',cycle:7,slots_count:90,expected_slots_count:90,updated_at:'2026-11-02T18:14:32Z'};
  el('liveMonitorToggleBtn').events.click();await tick();
  assert.ok(el('liveMonitorPanel').innerHTML.includes('天勤实时 · 每5分钟 · 第7轮 · 90/90槽'));
  assert.ok(el('liveMonitorPanel').innerHTML.includes('2026-11-03 02:14:32（北京时间）'));
  assert.ok(!el('liveMonitorPanel').innerHTML.includes('监控 27 个周期槽位'));
  summary.heartbeat={mode:'replay_local_in_progress',status:'in_progress',completed_slots_count:12,slots_count:6,expected_slots_count:90,updated_at:'2026-11-02T18:14:32Z'};
  await root.LiveMonitorUI.refreshSummary();assert.ok(el('liveMonitorPanel').innerHTML.includes('本地回放 · 12/90槽 · 处理中'));
  const openA=root.LiveMonitorUI.openLiveSignal('A');reads.A.resolve(response(detail('A')));await openA;
  assert.deepEqual(loads,['A']);
  const openB=root.LiveMonitorUI.openLiveSignal('B');await tick();
  await root.LiveMonitorUI.saveReviewedSample();assert.equal(requests.filter(r=>r.method==='POST').length,0,'loading B must not save A under B');
  reads.B.resolve(response(detail('B')));await openB;assert.deepEqual(loads,['A','B']);
  editor.stamp='B manual edit';const save=root.LiveMonitorUI.saveCurrentV2(editor.datasetId);await tick();
  const posted=requests.find(r=>r.method==='POST');assert.ok(posted.url.includes('/B/save-reviewed-sample'));assert.equal(posted.headers['X-Live-Monitor-V2-Token'],'fixture-token');
  assert.equal(await root.LiveMonitorUI.switchBackend('v1'),false,'storage busy blocks backend switch');
  assert.equal(await root.LiveMonitorUI.openLiveSignal('C'),false,'storage busy blocks opening another signal');
  editor.stamp='new edit during save';write.resolve(response({signal:signal('B'),sample:{id:'S-1',dataset_id:editor.datasetId},strategy:{id:'STR-V2-0012'}}));await save;
  assert.equal(saved,0,'response must not clear new edits');
  const openC=root.LiveMonitorUI.openLiveSignal('C');await tick();allowLeave=false;
  assert.equal(await root.LiveMonitorUI.switchBackend('v1'),false,'dirty guard prevents switch');allowLeave=true;
  assert.equal(await root.LiveMonitorUI.switchBackend('v1'),true);reads.C.resolve(response(detail('C')));await openC;
  assert.deepEqual(loads,['A','B'],'old V2 response ignored after switch');assert.equal(storage.get('research-live-monitor-backend'),'v1');
  assert.ok(requests.some(r=>r.url==='/api/live-monitor/summary'),'V1 stays same origin');
  offline=true;await root.LiveMonitorUI.switchBackend('v2');await tick();
  assert.ok(el('liveMonitorPanel').innerHTML.includes('V2 离线'));assert.ok(el('liveMonitorPanel').innerHTML.includes('data-lm-backend="v1"'),'offline V2 keeps V1 switch');
  // Execute the real app save-entry hooks. A residual V2 dataset cannot fall
  // through to ordinary /api/strategies save, even after its banner closes.
  const app=fs.readFileSync(path.join(ROOT,'research-ui/static/app.js'),'utf8');
  const saveFn=app.slice(app.indexOf('async function saveSample('),app.indexOf('\n',app.indexOf('async function saveSample(')));
  const continueFn=app.slice(app.indexOf('async function saveEntryAndContinueEvolution(){'),app.indexOf('async function continuePostEntryFromSaved'));
  let routed=0;const messages=[];const hooks={guardSavedViewMutation:()=>false,state:{datasetId:'live_snapshot_v2:residual:fixture',editingId:null},window:{LiveMonitorUI:{saveCurrentV2:()=>{routed++;return false;}}},toast:t=>messages.push(t)};
  vm.runInNewContext(saveFn+'\n'+continueFn+'\nthis.testSave=saveSample;this.testContinue=saveEntryAndContinueEvolution;',hooks);
  assert.equal(await hooks.testSave(false),false);assert.equal(routed,1);
  assert.equal(await hooks.testSave(true),false);assert.equal(await hooks.testSave(false,{entryContinuation:true}),false);assert.equal(await hooks.testContinue(),false);assert.equal(routed,1);
  assert.ok(messages.length>=3);
  hooks.guardSavedViewMutation=()=>true;assert.equal(await hooks.testSave(false),false);assert.equal(routed,1,'read-only guard runs before V2 routing');hooks.guardSavedViewMutation=()=>false;
  let updated=null;hooks.payload=()=>({dataset_id:hooks.state.datasetId,note:'saved edit'});hooks.state.strategy={id:'STR-V2-0012'};hooks.state.editingId='S-0001';hooks.state.editingSampleRevision=2;hooks.window.LiveMonitorUI.updateSavedV2Sample=(...args)=>{updated=args;return true;};assert.equal(await hooks.testSave(false),true);assert.equal(updated[1],'STR-V2-0012');assert.equal(updated[2],'S-0001');assert.equal(updated[3],2,'saved V2 editing routes its expected revision through dedicated API');
  console.log('PASS: actual panel V2/V1 routing, offline switch, dirty/busy/epoch guards and ordinary save hooks');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
