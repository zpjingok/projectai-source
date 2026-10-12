const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const handlers = new Map();
class FakeElement {
  constructor(id='') { this.id=id; this.innerHTML=''; this.textContent=''; this.value=''; this.disabled=false; this.hidden=false; this.open=false; this.dataset={}; this.attributes={}; this.listeners={}; this.checked=false; this.style={}; this.classList={toggle(){},add(){},remove(){}}; }
  addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
  dispatch(name, event={}) { const evt={target:this,defaultPrevented:false,preventDefault(){this.defaultPrevented=true;},stopPropagation(){},...event}; for (const fn of this.listeners[name] || []) fn(evt); if(name==='cancel'&&!evt.defaultPrevented)this.open=false; }
  setAttribute(name,value) { this.attributes[name]=value; }
  querySelector(sel) {
    if (this.id==='deleteStrategyDialog') {
      if (sel.includes(':checked')) return elements.permanentRadio.checked ? elements.permanentRadio : elements.keepRadio.checked ? elements.keepRadio : null;
      if (sel.includes('value="permanent"')) return elements.permanentRadio;
      if (sel.includes('value="keep"')) return elements.keepRadio;
    }
    return null;
  }
  querySelectorAll(sel) {
    if (this.id==='deleteStrategyDialog' && sel.includes('deleteStrategyPolicy')) return [elements.keepRadio,elements.permanentRadio];
    return [];
  }
  showModal() { this.open=true; }
  close() { this.open=false; this.dispatch('close'); }
  getBoundingClientRect() { return {width:800,height:500,left:0,top:0}; }
}
const elements = new Proxy({
  deleteStrategyDialog:new FakeElement('deleteStrategyDialog'),
  keepRadio:Object.assign(new FakeElement('keepRadio'),{value:'keep',checked:true}),
  permanentRadio:Object.assign(new FakeElement('permanentRadio'),{value:'permanent'}),
}, {get(target,key) { return target[key] ||= new FakeElement(String(key)); }});
const splitterStyle={ '--research-min-width':'340px','--market-min-width':'560px','--layout-splitter-width':'10px',getPropertyValue(name){return this[name]||'';} };
const doc={
  getElementById:id=>elements[id], querySelector:selector=>selector==='.layout'?{clientWidth:1500,classList:{add(){},remove(){}},style:{setProperty(){},removeProperty(){}}}:selector==='.contracts'?{getBoundingClientRect:()=>({width:226})}:null,
  querySelectorAll:()=>[], addEventListener(){}, body:{classList:{add(){},remove(){},toggle(){}}}
};
let requests=[]; let fetchImpl=async(path,options={})=>{requests.push({path,options});return {ok:true,status:200,statusText:'OK',json:async()=>({})};};
const context={window:{LightweightCharts:null,addEventListener(){},setInterval(){return 0;},confirm(){return true;},getComputedStyle:()=>splitterStyle,ResearchUI:null},document:doc,fetch:(...args)=>fetchImpl(...args),ResizeObserver:class{observe(){}disconnect(){}},requestAnimationFrame:fn=>fn(),getComputedStyle:()=>splitterStyle,console,setTimeout,clearTimeout,setInterval:()=>0};
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8'),context);
const api=context.window.__strategyFolderTest;
const state=api.getState();
const strategy=(id,name='QA strategy')=>({id,name,purpose:'entry',research_object:'ma',sample_count:0});
function active(id='STR-QA-1') { state.strategies=[strategy(id)]; state.strategy=state.strategies[0]; state.samples=[]; state.sampleSaveInFlight=null; state.strategyDeletionInFlight=false; api.renderStrategies(); }
const detailFor=id=>({strategy:{...strategy(id),folder_path:`E:\\QA\\${id}`},folder_delete_supported:true});

(async()=>{
  state.strategies=[];state.strategy=null;api.renderStrategies();assert.equal(elements.topOpenStrategyFolderBtn.disabled,true,'top folder action is disabled without an active strategy');
  active();
  let before=requests.length;state.sampleSaveInFlight={};assert.equal(await api.strategyContextAction('open-folder','STR-QA-1'),false,'folder context actions stop during sample save');assert.equal(requests.length,before);state.sampleSaveInFlight=null;
  fetchImpl=async(path,options={})=>{requests.push({path,options});if(path.endsWith('/open-folder'))return {ok:true,json:async()=>({opened:true})};if(options.method==='DELETE')return {ok:true,json:async()=>({deleted:true,folder_deleted:false})};return {ok:true,json:async()=>detailFor('STR-QA-1')};};
  await api.strategyContextAction('open-folder','STR-QA-1');assert.ok(requests.some(r=>r.path==='/api/strategies/STR-QA-1/open-folder'),'top, old materials and context entry share the same context action route');
  await api.openStrategyDeleteDialog('STR-QA-1');assert.equal(elements.deleteStrategyFolderPath.textContent,'E:\\QA\\STR-QA-1');assert.equal(elements.keepRadio.checked,true);assert.equal(elements.permanentRadio.disabled,false);assert.equal(elements.confirmDeleteStrategyBtn.textContent,'移除策略');
  const cancelBefore=requests.length;elements.deleteStrategyDialog.dispatch('cancel');assert.equal(requests.length,cancelBefore,'Escape cancellation sends no request');assert.equal(elements.deleteStrategyDialog.open,false);
  active('STR-QA-1');const openAgain=await api.openStrategyDeleteDialog('STR-QA-1');assert.equal(openAgain,true,'dialog can reopen after cancellation');state.sampleSaveInFlight={};const noSaveDelete=await api.submitStrategyDeletion();assert.equal(noSaveDelete,false);assert.equal(requests.filter(r=>r.options.method==='DELETE').length,0,'confirm rechecks sample-save state before DELETE');state.sampleSaveInFlight=null;
  active('STR-QA-SOFT');fetchImpl=async(path,options={})=>{requests.push({path,options});if(options.method==='DELETE')return {ok:true,json:async()=>({deleted:true,folder_deleted:false})};return {ok:true,json:async()=>({strategy:{...strategy('STR-QA-SOFT'),folder_path:'E:\\QA\\SOFT'},folder_delete_supported:true})};};
  await api.openStrategyDeleteDialog('STR-QA-SOFT');assert.equal(elements.keepRadio.checked,true,'safe keep-folder choice is selected by default');const softStart=requests.length;await api.submitStrategyDeletion();const softRequest=requests.slice(softStart).find(r=>r.options.method==='DELETE');assert.deepEqual(JSON.parse(softRequest.options.body),{delete_folder:false,expected_folder_path:'E:\\QA\\SOFT'});
  active('STR-QA-1');fetchImpl=async(path,options={})=>{requests.push({path,options});if(options.method==='DELETE')return {ok:true,json:async()=>({deleted:true,folder_deleted:true})};return {ok:true,json:async()=>detailFor('STR-QA-1')};};await api.openStrategyDeleteDialog('STR-QA-1');elements.keepRadio.checked=false;elements.permanentRadio.checked=true;api.updateStrategyDeleteButton();assert.equal(elements.confirmDeleteStrategyBtn.textContent,'永久删除策略和文件夹');
  const deleteBefore=requests.length;const deleteResult=await api.submitStrategyDeletion();assert.equal(deleteResult,true);assert.equal(requests.filter(r=>r.options.method==='DELETE').length,2);assert.deepEqual(JSON.parse(requests.at(-1).options.body),{delete_folder:true,expected_folder_path:'E:\\QA\\STR-QA-1'});assert.equal(state.strategy,null,'successful removal clears the active strategy');
  active('STR-QA-REPEAT');let finishDelete;fetchImpl=async(path,options={})=>{requests.push({path,options});if(options.method==='DELETE')return await new Promise(resolve=>{finishDelete=()=>resolve({ok:true,json:async()=>({deleted:true,folder_deleted:false})});});return {ok:true,json:async()=>({strategy:{...strategy('STR-QA-REPEAT'),folder_path:'E:\\QA\\REPEAT'},folder_delete_supported:true})};};await api.openStrategyDeleteDialog('STR-QA-REPEAT');const pending=api.submitStrategyDeletion();const duplicate=await api.submitStrategyDeletion();assert.equal(duplicate,false,'in-flight delete blocks duplicate submissions');finishDelete();assert.equal(await pending,true);  active('STR-QA-2');fetchImpl=async(path,options={})=>{requests.push({path,options});if(options.method==='DELETE')return {ok:false,status:409,statusText:'Conflict',json:async()=>({error:'scan is running'})};return {ok:true,json:async()=>detailFor('STR-QA-2')};};
  await api.openStrategyDeleteDialog('STR-QA-2');const strategyBefore=state.strategies[0];const failed=await api.submitStrategyDeletion();assert.equal(failed,false);assert.equal(elements.deleteStrategyDialog.open,true,'failed deletion leaves the dialog open');assert.equal(state.strategies[0],strategyBefore,'failed deletion keeps the strategy');assert.equal(state.strategy.id,'STR-QA-2');
  active('STR-QA-3');fetchImpl=async(path,options={})=>{requests.push({path,options});return {ok:true,json:async()=>({strategy:{...strategy('STR-QA-3'),folder_path:'E:\\QA\\3'},folder_delete_supported:false})};};
  await api.openStrategyDeleteDialog('STR-QA-3');assert.equal(elements.permanentRadio.disabled,true,'hard delete is hidden from action when old service lacks capability marker');
  console.log('strategy folder frontend behavior tests passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
