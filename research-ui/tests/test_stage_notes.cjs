const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
// Stage notes (ZPJ 2026-11-12): boxes named Stage 1, Stage 2 ... by start time; custom names kept; undrawn stages not saved.
const markup = fs.readFileSync('research-ui/static/index.html', 'utf8');
{ const q=markup.indexOf('id="quickDrawingTools"'), b=markup.indexOf('id="addStageBtn"'), end=markup.indexOf('id="drawingOptions"', q);
  assert.ok(q>0 && b>q && b<end, 'Add stage sits in the bottom drawing toolbar'); }
assert.match(markup, /id="processStageTools" class="stage-notes"[^>]*hidden/, 'no right-pane stage panel');
assert.doesNotMatch(markup.slice(markup.indexOf('id="researchMetaTools"'), markup.indexOf('</details>', markup.indexOf('id="researchMetaTools"'))), /processStageList/, 'stage list is no longer inside the hidden block');
const els = new Proxy({}, { get: (o,k) => o[k] ||= {innerHTML:'',textContent:'',value:'',hidden:false,disabled:false,checked:false,dataset:{},options:[],style:{},
  classList:{toggle(){},add(){},remove(){}},previousElementSibling:{classList:{toggle(){}}},addEventListener(){},setAttribute(){},showPicker(){},querySelector(){return null;},
  get clientWidth(){return 800;},get clientHeight(){return 400;}} });
const context={window:{LightweightCharts:null,addEventListener(){},setInterval(){return 0;},confirm(){return false;}},
  document:{getElementById:id=>els[id],querySelector:()=>null,querySelectorAll:()=>[]},fetch:async()=>{throw new Error('test stub');},
  ResizeObserver:class{observe(){}disconnect(){}},requestAnimationFrame:fn=>fn(),console,setTimeout,clearTimeout,setInterval:()=>0};
vm.createContext(context);
vm.runInContext(fs.readFileSync('research-ui/static/app.js','utf8'),context);
const T=context.window.__stageNotesTest, state=T.getState();
const b=(a,z)=>({start_time:a,end_time:z,low:1,high:2});
state.draft.process_stages=[{id:'a',name:'Stage 1',box:b(50,60),note:'later'},{id:'b',name:'Stage 2',box:b(10,20),note:'earlier'},{id:'c',name:'我的名字',box:b(30,40),note:''},{id:'d',name:'Stage 4',box:null,note:'no box'}];
T.renumberProcessStages();
assert.deepEqual(state.draft.process_stages.map(x=>x.id),['b','c','a','d'],'sorted by start time, undrawn last');
assert.deepEqual(state.draft.process_stages.map(x=>x.name),['Stage 1','我的名字','Stage 3','Stage 4'],'auto names follow the order, custom names kept');
const p=T.researchMetadataPayload();
assert.deepEqual(p.process_stages.map(x=>x.id),['b','c','a'],'a stage without a box is not saved');
assert.equal(p.process_stages[0].note,'earlier');
console.log('stage notes ok');
