'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert/strict');
const ROOT=path.join(__dirname,'..'),source=fs.readFileSync(path.join(ROOT,'research-ui/static/app.js'),'utf8');
function line(name,prefix='function '){const a=source.indexOf(prefix+name+'(');assert.ok(a>=0);return source.slice(a,source.indexOf('\n',a));}
const periods=[3,5,10,20,35,50,60,120,168],history=Array.from({length:520},(_,i)=>({time:100000+i*300,open:100+i,high:102+i,low:99+i,close:101+i,is_complete:true,gap_before:false}));
const bars=history.slice(-300),ma={};
for(const p of periods)ma['MA'+p]=history.slice(220).map((row,i)=>({time:row.time,value:history.slice(220+i-p+1,221+i).reduce((sum,b)=>sum+b.close,0)/p}));
const fixture={dataset_id:'live_snapshot_v2:fixture:012345678901234567890123',symbol:'fixture',contract_id:'test:fixture',timeframe:'5m',bars,ma,ma_meta:periods.map(period=>({key:'MA'+period,period,color:'#3699B5',width:2}))};
const state={bars:[],datasetId:null,datasetMeta:null,maCache:new Map(),activeMaConfig:[{period:3,color:'#000000',width:1}],contracts:[],strategy:{id:'TEST',purpose:'entry'},fetchSeq:0};
const nodes=new Map(),node=id=>{if(!nodes.has(id))nodes.set(id,{value:'',hidden:false,innerHTML:'',clientWidth:800,clientHeight:400});return nodes.get(id);};
const scale={fitContent(){},subscribeVisibleTimeRangeChange(){},setVisibleLogicalRange(){},setVisibleRange(){}};
const context={state,MAS:state.activeMaConfig,n:v=>v==null?null:Number.isFinite(Number(v))?Number(v):null,$:node,window:{LightweightCharts:{CandlestickSeries:{},CrosshairMode:{Normal:0},createChart:()=>({addSeries:()=>({setData(){}}),timeScale:()=>scale,subscribeCrosshairMove(){},resize(){}})}},
  clearChart:()=>state.maCache.clear(),chartVisibleRange:()=>null,scheduleOverlayRedraw(){},renderSamples(){},renderDynamicMaPanel(){},drawAnnotations(){},timeLabel:String,requestAnimationFrame(){},ResizeObserver:class{observe(){}},
  invalidateReviewCaptureSession:()=>true,captureChartDensity:()=>null,clearScanEvidence(){},normalizeTimeframe:x=>x,renderContracts(){},renderTimeframes(){},sampleFocusRange:()=>null,sampleFocusLogicalRange:()=>null,renderPeriodStatus(){},refreshSavedAnnotations(){}};
vm.createContext(context);
vm.runInContext(['activeMas','v2FrozenMaConfig','frozenV2MaSeries','displaySma','renderChart'].map(name=>line(name)).join('\n')+'\n'+line('loadSnapshot','async function '),context);
function verify(snapshot,label){
 state.bars=snapshot.bars;state.datasetMeta=snapshot;state.datasetId=snapshot.dataset_id;
 context.renderChart();
 for(const meta of snapshot.ma_meta){const points=snapshot.ma[meta.key],cache=state.maCache.get(meta.period);assert.equal(cache.size,300,label+' MA cache preserves 300 keys');for(const point of points)assert.equal(cache.get(point.time),point.value,label+' MA'+meta.period+' retains full-prefix value');assert.equal(context.displaySma(state.bars,meta.period)[0].value,points[0].value,label+' first visible point is available for snapping');}
 assert.equal(context.activeMas().length,9);
}
async function main(){
 const before=JSON.stringify(fixture);verify(fixture,'synthetic live');
 await context.loadSnapshot({id:'S-1',contract_id:fixture.contract_id,timeframe:fixture.timeframe,dataset_id:fixture.dataset_id,ma_config:[{period:5}]},{dataset_snapshot:JSON.parse(before)});
 for(const p of periods)assert.equal(state.maCache.get(p).get(bars[0].time),fixture.ma['MA'+p][0].value,'reopened snapshot retains its leading MA'+p);
 assert.equal(JSON.stringify(fixture),before,'frozen evidence is never mutated');
 state.datasetId='ordinary';assert.equal(context.displaySma(state.bars,168)[0].value,undefined,'ordinary datasets retain local warmup');
 state.datasetId='live_snapshot:v1:fixture';assert.equal(context.displaySma(state.bars,168)[0].value,undefined,'V1 retains original local MA calculation');
 // Read-only real-market comparison, when the local replay has such evidence.
 const index=path.join(__dirname,'state/signals_index.json');let real=false;
 if(fs.existsSync(index)){const signals=JSON.parse(fs.readFileSync(index,'utf8')).signals||[];for(const sig of signals.filter(s=>String(s.contract_id).includes('.ni'))){const filename=path.join(__dirname,'state',sig.snapshot_path);if(!fs.existsSync(filename))continue;const snap=JSON.parse(fs.readFileSync(filename,'utf8'));if(snap.bars?.length===300&&snap.ma_meta?.length===9&&snap.ma_meta.every(m=>snap.ma[m.key]?.length===300)){verify(snap,'real ni');real=true;console.log('PASS: real 沪镍 '+sig.timeframe+' all 9 MA arrays match all 300 cache/snapping values');break;}}}
 console.log('PASS: frozen full-prefix MAs, reopen, ma_meta, cache/snapping and ordinary/V1 boundaries'+(real?'':' (real ni fixture not present)'));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
