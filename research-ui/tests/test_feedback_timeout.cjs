const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

class FakeTimers {
  constructor(){this.now=0;this.next=1;this.jobs=new Map();}
  setTimeout(fn,delay=0){const id=this.next++;this.jobs.set(id,{at:this.now+Number(delay||0),fn});return id;}
  clearTimeout(id){this.jobs.delete(id);}
  async advance(ms){const end=this.now+ms;for(;;){let choice=null;for(const [id,job] of this.jobs)if(job.at<=end&&(!choice||job.at<choice.job.at))choice={id,job};if(!choice)break;this.jobs.delete(choice.id);this.now=choice.job.at;choice.job.fn();await Promise.resolve();}this.now=end;await Promise.resolve();}
}
const timers=new FakeTimers();
const elements=new Proxy({}, {get:(target,key)=>target[key] ||= {innerHTML:'',textContent:'',value:'',hidden:false,disabled:false,dataset:{},options:[],style:{},classList:{toggle(){},add(){},remove(){}},previousElementSibling:{classList:{toggle(){}}},addEventListener(){},setAttribute(){},observe(){},showPicker(){},querySelector(){return null;},get clientWidth(){return 800;},get clientHeight(){return 500;}}});
const context={CSS:{escape:String},window:{LightweightCharts:null,addEventListener(){},setInterval(){return 0;},confirm(){return true;},getComputedStyle:()=>({getPropertyValue(){return '';} }),ResearchUI:null},document:{getElementById:id=>elements[id],querySelector:()=>null,querySelectorAll:()=>[]},fetch:async()=>({ok:true,status:200,statusText:'OK',json:async()=>({})}),AbortController,ResizeObserver:class{observe(){}disconnect(){}},requestAnimationFrame:fn=>fn(),console,setTimeout:(fn,delay)=>timers.setTimeout(fn,delay),clearTimeout:id=>timers.clearTimeout(id),setInterval:()=>0};
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.resolve(__dirname,'../static/app.js'),'utf8'),context);
const ui=context.window.__ruleMatchTest;
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
async function timeoutCall(promise,ms){let result,error;promise.then(x=>result=x,e=>error=e);await timers.advance(ms);await flush();assert.equal(result,undefined);assert.ok(error);assert.equal(error.code,'REQUEST_TIMEOUT');assert.equal(error.status,undefined,'timeout has no HTTP status');return error;}

(async()=>{
  let lateResolve,neverSignal;
  context.fetch=(_url,options)=>{neverSignal=options.signal;return new Promise(resolve=>{lateResolve=resolve;});};
  const neverFetch=ui.api('/never',{timeoutMs:25});
  await timeoutCall(neverFetch,25);
  if(neverSignal)assert.equal(neverSignal.aborted,true,'timeout aborts the active fetch when supported');
  lateResolve({ok:true,status:200,statusText:'OK',json:async()=>({late:true})});
  await flush();

  context.fetch=async()=>({ok:true,status:200,statusText:'OK',json:()=>new Promise(()=>{})});
  await timeoutCall(ui.api('/body-hangs',{timeoutMs:30}),30);

  const state=ui.getState();
  Object.assign(state,{strategy:{id:'s'},activeRun:{run_id:'r'},scanRequestSeq:6,activeMatchId:'m1',scanMatches:[{match_id:'m1',fingerprint:'fp1',review_revision:2,latest_feedback:{pattern_fit:'mismatch'}}],scanFeedback:[],scanSummary:{total:1},feedbackDirty:false,autoNextOutcome:false,scanEvidence:null});
  let latePostResolve;
  context.fetch=async(url,options={})=>{
    if(options.method==='POST')return new Promise(resolve=>{latePostResolve=resolve;});
    if(String(url).endsWith('/scans/r'))return {ok:true,status:200,statusText:'OK',json:async()=>({matches:[{match_id:'m1',fingerprint:'fp1',review_revision:2,latest_feedback:{pattern_fit:'mismatch'}}],effective_feedback:[]})};
    return {ok:true,status:200,statusText:'OK',json:async()=>({})};
  };
  const timedOutSave=ui.saveMatchFeedback({pattern_fit:'match'},{allowNext:false});
  await flush();await timers.advance(15000);await flush();
  assert.equal(await timedOutSave,false,'a POST timeout reports an uncertain result');
  assert.equal(state.feedbackSaveInFlight,null,'POST timeout releases the save lock');
  latePostResolve({ok:true,status:200,statusText:'OK',json:async()=>({feedback:{match_id:'m1',revision:3,pattern_fit:'match'}})});
  await flush();
  assert.equal(state.scanMatches.find(m=>m.match_id==='m1').latest_feedback.pattern_fit,'mismatch','a late POST response cannot overwrite state after timeout');

  Object.assign(state,{strategy:{id:'s'},activeRun:{run_id:'r'},scanRequestSeq:7,activeMatchId:'m1',scanMatches:[{match_id:'m1',fingerprint:'fp1',review_revision:2,latest_feedback:{pattern_fit:'mismatch'}}],scanFeedback:[],scanSummary:{total:1},feedbackDirty:true,autoNextOutcome:false,scanEvidence:null});
  elements.feedbackFit.value='pending';elements.feedbackNote.value='user typed note';state.feedbackFitDirty=false;
  let pendingPosts=0,pendingGets=0;
  context.fetch=(url,options={})=>{if(options.method==='POST'){pendingPosts++;return new Promise(()=>{});}if(String(url).endsWith('/scans/r')){pendingGets++;return new Promise(()=>{});}return Promise.resolve({ok:true,status:200,statusText:'OK',json:async()=>({})});};
  const unknownSave=ui.saveMatchFeedback(null,{allowNext:false,omitPatternFit:true});
  await flush();await timers.advance(15000);await flush();assert.equal(pendingGets,1,'POST timeout attempts one read-only refresh');
  await timers.advance(5000);await flush();
  assert.equal(await unknownSave,false,'POST and verification GET timeouts leave the result uncertain');
  assert.equal(pendingPosts,1,'uncertain POST is never retried');
  assert.equal(state.feedbackDirty,true,'unknown POST result preserves the dirty input state');
  assert.equal(elements.feedbackNote.value,'user typed note','unknown result preserves detailed text input');
  assert.equal(state.activeMatchId,'m1','unknown result does not navigate');
  assert.equal(state.feedbackSaveInFlight,null,'double timeout still unlocks the save button');

  Object.assign(state,{strategy:{id:'s'},activeRun:{run_id:'r'},scanRequestSeq:7,activeMatchId:'m1',scanMatches:[{match_id:'m1',fingerprint:'fp1',review_revision:2,latest_feedback:{pattern_fit:'mismatch'}}],scanFeedback:[],scanSummary:{total:1},feedbackDirty:false,autoNextOutcome:false,scanEvidence:null});
  elements.matchFilter.value='pending';
  let getStarted=false;
  context.fetch=async(url,options={})=>{
    if(options.method==='POST')return {ok:true,status:200,statusText:'OK',json:async()=>({feedback:{match_id:'m1',revision:3,pattern_fit:'match'},summary:{total:1,reviewed:1}})};
    if(String(url).endsWith('/scans/r')){getStarted=true;return new Promise(()=>{});}
    return {ok:true,status:200,statusText:'OK',json:async()=>({})};
  };
  const saved=ui.saveMatchFeedback({pattern_fit:'match'},{allowNext:true});
  await flush();assert.equal(getStarted,true,'success POST proceeds to the feedback refresh GET');
  await timers.advance(5000);await flush();
  assert.equal(await saved,true,'a timed out refresh keeps the confirmed POST result');
  assert.equal(state.scanMatches.find(m=>m.match_id==='m1').latest_feedback.pattern_fit,'match','fallback replaces the older latest_feedback');
  assert.equal(state.scanMatches.find(m=>m.match_id==='m1').review_revision,3,'fallback uses the POST feedback revision');
  assert.match(elements.toast.textContent,/复核已保存，但队列刷新失败/,'refresh timeout remains the visible toast');
  assert.equal(state.feedbackSaveInFlight,null,'save lock is always released after GET timeout');
  assert.equal(state.activeMatchId,'m1','a failed queue refresh does not auto-navigate');

  Object.assign(state,{activeMatchId:'m1',scanRequestSeq:8,scanMatches:[{match_id:'m1',fingerprint:'fp1',review_revision:3,latest_feedback:{pattern_fit:'match'}}],scanFeedback:[],feedbackDirty:false});
  elements.toast.textContent='';getStarted=false;
  context.fetch=async(url,options={})=>{
    if(options.method==='POST')return {ok:false,status:409,statusText:'Conflict',json:async()=>({error:'revision_conflict'})};
    if(String(url).endsWith('/scans/r')){getStarted=true;return new Promise(()=>{});}
    return {ok:true,status:200,statusText:'OK',json:async()=>({})};
  };
  const conflicted=ui.saveMatchFeedback({pattern_fit:'mismatch'},{allowNext:false});
  await flush();assert.equal(getStarted,true,'409 proceeds to latest-state refresh');
  await timers.advance(5000);await flush();
  assert.equal(await conflicted,false,'409 remains a failed save after the refresh timeout');
  assert.match(elements.toast.textContent,/复核版本已变化/,'409 keeps its conflict message');
  assert.equal(state.feedbackSaveInFlight,null,'save lock is released after 409 refresh timeout');
  console.log('feedback timeout tests passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
