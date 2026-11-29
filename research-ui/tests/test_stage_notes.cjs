const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
// Stage notes (ZPJ 2026-11-12): boxes named Stage 1, Stage 2 ... by start time; custom names kept; undrawn stages not saved.
const markup = fs.readFileSync('research-ui/static/index.html', 'utf8');
{ const q=markup.indexOf('id="quickDrawingTools"'), b=markup.indexOf('id="addStageBtn"'), end=markup.indexOf('id="drawingOptions"', q);
  assert.ok(q>0 && b>q && b<end, 'Add stage sits in the bottom drawing toolbar'); }
assert.match(markup, /id="processStageTools" class="stage-notes"[^>]*hidden/, 'no right-pane stage panel');
assert.doesNotMatch(markup.slice(markup.indexOf('id="researchMetaTools"'), markup.indexOf('</details>', markup.indexOf('id="researchMetaTools"'))), /processStageList/, 'stage list is no longer inside the hidden block');
const els = new Proxy({}, { get: (o,k) => o[k] ||= (() => {
  const classes = new Set(), listeners = {};
  return {innerHTML:'',textContent:'',value:'',hidden:false,disabled:false,checked:false,dataset:{},options:[],style:{},
    classList:{
      toggle(c,f){const on=f===undefined?!classes.has(c):Boolean(f);if(on)classes.add(c);else classes.delete(c);return on;},
      add(c){classes.add(c);},remove(c){classes.delete(c);},contains(c){return classes.has(c);}
    },
    previousElementSibling:{classList:{toggle(){}}},
    addEventListener(t,fn){(listeners[t]||=[]).push(fn);},
    dispatch(t,ev={}){for(const fn of listeners[t]||[])fn(ev);},
    setAttribute(){},showPicker(){},querySelector(){return null;},
    getBoundingClientRect(){return {left:0,top:0,width:800,height:400};},
    hasPointerCapture(){return false;},setPointerCapture(){},releasePointerCapture(){},
    get clientWidth(){return 800;},get clientHeight(){return 400;}};
})() });
const context={window:{LightweightCharts:null,addEventListener(){},setInterval(){return 0;},confirm(){return false;}},
  document:{getElementById:id=>els[id],querySelector:()=>null,querySelectorAll:()=>[]},fetch:async()=>{throw new Error('test stub');},
  ResizeObserver:class{observe(){}disconnect(){}},requestAnimationFrame:fn=>fn(),console,setTimeout,clearTimeout,setInterval:()=>0};
vm.createContext(context);
vm.runInContext(fs.readFileSync('research-ui/static/app.js','utf8'),context);
const T=context.window.__stageNotesTest, state=T.getState(), ui=context.window.ResearchUI;
const b=(a,z)=>({start_time:a,end_time:z,low:1,high:2});
state.draft.process_stages=[{id:'a',name:'Stage 1',box:b(50,60),note:'later'},{id:'b',name:'Stage 2',box:b(10,20),note:'earlier'},{id:'c',name:'我的名字',box:b(30,40),note:''},{id:'d',name:'Stage 4',box:null,note:'no box'}];
T.renumberProcessStages();
assert.deepEqual(state.draft.process_stages.map(x=>x.id),['b','c','a','d'],'sorted by start time, undrawn last');
assert.deepEqual(state.draft.process_stages.map(x=>x.name),['Stage 1','我的名字','Stage 3','Stage 4'],'auto names follow the order, custom names kept');
const p=T.researchMetadataPayload();
assert.deepEqual(p.process_stages.map(x=>x.id),['b','c','a'],'a stage without a box is not saved');
assert.equal(p.process_stages[0].note,'earlier');

// Continuous "+ Add stage" drawing until Esc or button toggle (ZPJ 2026-11-23).
state.strategy={id:'STR-TEST',purpose:'entry',research_object:'ma'};
state.rightPane='current';
state.bars=[{time:100,open:10,high:15,low:5,close:12},{time:200,open:12,high:18,low:8,close:16},{time:300,open:16,high:20,low:10,close:18},{time:400,open:14,high:19,low:9,close:15}];
state.chart={timeScale:()=>({coordinateToTime:x=>x*10,timeToCoordinate:t=>t/10,width:()=>750,getVisibleRange:()=>({from:0,to:1000})}),applyOptions(){},remove(){}};
state.candle={coordinateToPrice:y=>100-y*0.1,priceToCoordinate:p=>(100-p)*10};
state.draft.process_stages=[];
state.draft.selectedProcessStageId=null;

els.addStageBtn.dispatch('click');
assert.equal(state.mode,'process-stage','clicking Add stage enters process-stage mode');
assert.equal(els.addStageBtn.classList.contains('active'),true,'Add stage button has .active while active');
assert.equal(state.draft.process_stages.length,1);

const drag=(x1,y1,x2,y2)=>{
  const mk=x=>({button:0,pointerId:1,clientX:x,clientY:y1,preventDefault(){},stopPropagation(){}});
  els.chart.dispatch('pointerdown',mk(x1));
  els.chart.dispatch('pointerup',{...mk(x2),clientY:y2});
};
drag(10,50,20,100);
assert.equal(state.mode,'process-stage','mode stays process-stage after drawing first stage');
assert.equal(els.addStageBtn.classList.contains('active'),true,'Add stage button stays .active');
assert.equal(state.draft.process_stages.length,2,'next placeholder stage is created automatically');
assert.ok(state.draft.process_stages[0].box,'first stage box saved');
assert.equal(state.draft.process_stages[1].box,null,'second stage placeholder ready');

drag(30,50,30,50);
assert.equal(state.mode,'process-stage','single-bar click does not exit process-stage mode');
assert.equal(state.draft.process_stages.length,3,'single-bar click creates a 1-bar stage and next placeholder');
assert.equal(state.draft.process_stages[1].box.end_time,300,'single-bar stage end_time matches clicked bar');
assert.equal(state.draft.process_stages[1].box.high,20,'single-bar stage high matches clicked bar high');

drag(35,60,40,120);
assert.equal(state.mode,'process-stage','mode stays process-stage after drawing next stage');
assert.equal(state.draft.process_stages.length,4,'fourth placeholder stage is created');
assert.ok(state.draft.process_stages[2].box,'third stage box saved');
assert.equal(state.draft.process_stages[2].box.low,5,'stage low adapts to existing stages (5 < 9)');

assert.equal(ui.handleEscapeShortcut({key:'Escape',preventDefault(){},target:{tagName:'BODY'}}),true,'Esc exits process-stage');
assert.equal(state.mode,null,'mode cleared on Esc');
assert.equal(els.addStageBtn.classList.contains('active'),false,'Add stage button .active cleared on Esc');
assert.equal(state.draft.process_stages.length,3,'trailing undrawn stage dropped on Esc');

els.addStageBtn.dispatch('click');
assert.equal(state.mode,'process-stage','re-entering Add stage works');
assert.equal(state.draft.process_stages.length,4);
els.addStageBtn.dispatch('click');
assert.equal(state.mode,null,'clicking Add stage again exits mode');
assert.equal(els.addStageBtn.classList.contains('active'),false,'.active cleared when toggled off');
assert.equal(state.draft.process_stages.length,3,'trailing undrawn stage dropped when toggled off');

els.addStageBtn.dispatch('click');
assert.equal(state.draft.process_stages.length,4);
drag(50,60,60,120);
assert.equal(state.draft.process_stages.length,5,'auto placeholder created after drawing fourth stage');
assert.equal(state.draft.process_stages[4]._autoPlaceholder,true,'auto placeholder is marked');
ui.setMode('main-judgment-point');
assert.equal(state.mode,'main-judgment-point','switching to another tool succeeds');
assert.equal(state.draft.process_stages.length,4,'switching away from process-stage drops trailing undrawn placeholder');

console.log('stage notes ok');
