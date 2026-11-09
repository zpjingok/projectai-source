const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('research-ui/static/app.js', 'utf8').replace('initialize();window.__ruleMatchTest=', 'window.__ruleMatchTest=');
const store = new Map(), feedbackBodies = [], elements = new Map();
function el(id) {
  if (elements.has(id)) return elements.get(id);
  const value = {id, value:'', textContent:'', innerHTML:'', hidden:false, disabled:false, checked:false, style:{}, dataset:{}, clientWidth:800, clientHeight:400,
    classList:{toggle(){},add(){},remove(){}}, addEventListener(){}, setAttribute(){}, getAttribute(){return null;}, removeAttribute(){}, click(){}, querySelector(){return null;}, querySelectorAll(){return[];}, getBoundingClientRect(){return{left:0,top:0,width:800,height:400};}};
  elements.set(id, value); return value;
}
const standard = [3,5,10,20,35,50,60,120,168].map(period=>({period,color:'#3699B5',width:2}));
const capture = {capture_ref:'cap-new', date:'2026-10-23', batch:4, candidate_id:'cand-1', item_id:'cand-1', revision:3, return_context:{date:'2026-10-23',batch:4,item_id:'cand-1'},
  dataset:{bars:Array.from({length:60},(_,i)=>({time:60*(i+1),open:1+i,high:3+i,low:i,close:2+i,is_complete:true})),dataset_id:'ds',contract_id:'contract',timeframe:'1m'},
  ma_config:{mas:[{period:10,color:'#000000'},{period:20,color:'#ff00ff'},{period:25,color:'#c45ad7'}]},
  display_ma_config:{mas:standard}, roles:{s_period:35,cross_period:10,trend_periods:[60,120]}, machine_annotations:{direction:'long'},
  machine_ma_points:[{period:35,points:[{time:60,value:1.2},{time:120,value:1.8}]}],
  k_match:{kind:'shape_similarity',similarity:.72,bars:4,template_id:'T-1',start_time:60,end_time:120,template_version:'k/v1'},
  annotations:{direction:'short',entry_time:120,ma_segments:[{id:'human-legacy',period:25,start_time:60,end_time:120,semantic_role:'unclassified',note:'legacy'}]},
  review_annotations:{entry_candles:{start_time:60,end_time:120,low:0,high:4}},
  review_feedback:{pattern_fit:null,explanation_fit:null,timing:null,note:''}};
let failedFeedback = true;
const charts = {CrosshairMode:{Normal:0},CandlestickSeries:{kind:'candle'},LineSeries:{kind:'line'},createChart(){return{
  addSeries(){return{setData(){},applyOptions(){},priceToCoordinate(price){return 200-Number(price);}};},removeSeries(){},remove(){},timeScale(){return{fitContent(){},getVisibleRange(){return null;},timeToCoordinate(time){return Number(time);},coordinateToTime(){return 60;},setVisibleLogicalRange(){},setVisibleRange(){},subscribeVisibleTimeRangeChange(){},options(){return{barSpacing:8};},width(){return 800;}};},subscribeClick(){},subscribeCrosshairMove(){},resize(){},remove(){}};}};
const win = {LightweightCharts:charts,sessionStorage:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)},localStorage:{getItem(){return null;},setItem(){},removeItem(){}},location:{assign(url){win.lastUrl=url;}},addEventListener(){},setInterval(){return 0;},confirm(){return true;}};
const document = {body:{classList:{add(){},remove(){},toggle(){}}},getElementById:el,querySelector(){return null;},querySelectorAll(sel){if(sel.startsWith('[data-capture-answer'))return[];if(sel==='[data-capture-timing]')return[];if(sel==='[data-mode]'||sel==='#quickDrawingTools [data-mode]')return[];return[];},addEventListener(){},createElement(){return el('created');}};
const context = {window:win,document,location:{search:''},history:{replaceState(){}},URLSearchParams,fetch:async(url,options={})=>{
  const path=String(url);let data={};
  if(path==='/api/aesthetic/captures/cap-new') data=capture;
  else if(path.endsWith('/feedback')) { const body=JSON.parse(options.body);feedbackBodies.push(body);if(failedFeedback){failedFeedback=false;return{ok:false,status:500,statusText:'fixture network failure',json:async()=>({error:'fixture network failure'})};}data={saved:true,review_saved:true,label_sync:'synced',training_status:'unavailable',review_event_id:'ev-1',revision:4,return_url:'/aesthetic.html?date=2026-10-23&batch=4&item=cand-1&resume=next'}; }
  return{ok:true,status:200,statusText:'OK',json:async()=>data};},ResizeObserver:class{observe(){}disconnect(){}},console,setTimeout,clearTimeout,requestAnimationFrame:fn=>fn()};
vm.createContext(context);vm.runInContext(source,context);const ui=win.ResearchUI;
(async()=>{
  await ui.activateAestheticCapture(capture,'cap-new');
  assert.equal(el('captureSaveBtn').textContent,'保存复核（S）','the capture action is explicitly named review save on entry');
  assert.equal(el('captureRevision').textContent,'复核版本 3','new identity shows its revision without an interpretation picker');
  assert.match(el('captureMachineRoles').textContent,/S MA35；交叉 MA10；趋势 MA60、MA120/,'machine roles are displayed from the candidate');
  assert.deepEqual(Array.from(ui.MAS,ma=>ma.period),[3,5,10,20,35,50,60,120,168,300,600],'capture rendering uses the standard MA periods (MA300/MA600 added 2026-11-07)');
  assert.equal(ui.captureAnnotations().ma_segments[0].id,'human-legacy','legacy human annotations remain editable and intact');
  assert.equal(ui.captureAnnotations().ma_config,undefined,'display MA config is never sent as editable annotation identity');
  ui.drawMALayer();assert.match(el('maLayer').innerHTML,/ma-role-primary/,'the machine S-line role gets a visible chart highlight');assert.equal(typeof ui.setCaptureMa,'undefined','fixed combination switching is removed');
  const first=await ui.setCaptureAnswer('pattern_fit','match');
  assert.equal(first,true,'choosing a pattern only updates the draft');
  assert.equal(el('captureSaveBtn').textContent,'保存复核（S）','choosing a pattern keeps the explicit review-save action');
  assert.match(el('captureStatus').textContent,/只更新草稿/,'the interface explains that choices do not submit automatically');
  assert.equal(feedbackBodies.length,0,'label selection does not auto-submit or navigate');
  assert.equal(await ui.submitAestheticCapture(),false,'a failed explicit save keeps the draft available');
  assert.equal(feedbackBodies.length,1);
  assert.equal(feedbackBodies[0].pattern_fit,'match');
  const requestId=feedbackBodies[0].request_id;
  assert.equal(await ui.submitAestheticCapture(),true,'retry succeeds after transient failure');
  assert.equal(feedbackBodies.length,2);
  assert.equal(feedbackBodies[1].request_id,requestId,'retry reuses its idempotency key');
  assert.deepEqual(feedbackBodies[1],feedbackBodies[0],'retry sends the exact original body');
  assert.equal(win.lastUrl,undefined,'training-unavailable feedback leaves the saved page available for an explicit return');
  assert.match(el('captureStatus').textContent,/训练暂不可用/,'unavailable training state is explicit after saving');
  assert.equal(ui.returnAestheticCapture(),true,'the saved feedback still provides an explicit return action');
  assert.match(win.lastUrl,/resume=next/,'the return action resumes after the source candidate');
  assert.ok([...store.keys()].every(key=>!key.endsWith('cap-new')),'successful save clears only its capture draft');
  console.log('Entry-upgrade capture behavior checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
