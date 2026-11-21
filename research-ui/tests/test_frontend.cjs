const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const liveMonitorSource = fs.readFileSync('research-ui/static/live-monitor.js', 'utf8');
assert.ok(liveMonitorSource.length > 0, 'live-monitor.js is present');
vm.runInNewContext(liveMonitorSource, {
  window: {},
  document: { readyState: 'complete', addEventListener() {}, getElementById() { return null; } },
  localStorage: { getItem() { return null; } },
  setTimeout() {},
  clearTimeout() {},
  setInterval() {},
  clearInterval() {},
  fetch() {},
});


const indexMarkup = fs.readFileSync('research-ui/static/index.html', 'utf8');
const styles = fs.readFileSync('research-ui/static/styles.css', 'utf8');
const appSource = fs.readFileSync('research-ui/static/app.js', 'utf8');
const contractPanel = indexMarkup.indexOf('id="contractsPanel"');
const marketPanel = indexMarkup.indexOf('class="market panel"');
const rightPanel = indexMarkup.indexOf('id="rightPanePanel"');
assert.ok(contractPanel >= 0 && marketPanel > contractPanel && rightPanel > marketPanel, 'workspace has contract, chart, and right panes in order');
assert.equal((indexMarkup.match(/id="newStrategyBtn"/g) || []).length, 1, 'new strategy has one top-level entry point');
assert.match(indexMarkup,/class="market-head"[\s\S]*id="topStrategyShortcuts"/,'market header includes the strategy shortcut host');
assert.match(styles,/\.top-strategy-shortcuts[^}]*container-type:inline-size/,'shortcut host adapts to its remaining header width');
assert.match(styles,/@container strategy-shortcuts \(max-width:398px\)[^\n]*nth-child\(n\+4\)/,'narrow shortcut hosts hide trailing buttons instead of wrapping');
assert.match(indexMarkup, /id="activeStrategySelect"[\s\S]*id="strategySettingsBtn"[\s\S]*data-work-mode="collect"[\s\S]*data-work-mode="review"/, 'top workflow exposes strategy selection and two work modes');
assert.doesNotMatch(indexMarkup, /moveActiveStrategy|strategy-order-tools|strategy-order-buttons/, 'strategy sorting controls are removed');
assert.match(indexMarkup, /id="toggleContractsBtn"[^>]*aria-controls="contractsPanel"/);
assert.match(indexMarkup, /id="toggleStrategyResearchBtn"[^>]*aria-controls="rightPanePanel"/);
assert.match(indexMarkup, /id="rightPanePanel" class="research panel"/);
assert.match(indexMarkup, /id="currentSampleTab"[\s\S]*id="savedSamplesTab"/);
assert.match(indexMarkup, /id="savedSampleEditBtn"[^>]*>查看冻结行情/);
assert.match(indexMarkup, /id="trendContextBrushBtn"[^>]*>趋势线笔（1）/);
assert.match(indexMarkup, /id="pullbackEndBrushBtn"[^>]*>S 线笔（2）/);
assert.match(indexMarkup, /id="mainJudgmentPointBtn"[^>]*>回调结束点（3）/);
assert.match(indexMarkup, /data-mode="entry-candles"[^>]*>入场K线<\/button>[\s\S]*点击单柱[\s\S]*水平拖过多柱[\s\S]*最右端柱/,'entry candles use one activated tool for single and combined selection');assert.match(appSource,/if\(m==='entry-candles'\|\|m==='exit-candles'\)[\s\S]*commitExitCandleSelection\(selection\)/,'the shared pointer release commits separate entry and exit selections');assert.match(appSource,/if\(e\.button!==0\|\|!state\.mode\|\|!state\.chart/,'chart pointer input remains passive until a drawing tool is activated');assert.match(appSource,/const cancel=\(event=null\)=>\{const active=drag;if\(!active\|\|\(event&&active\.id!==event\.pointerId\)/,'cancelled chart events only affect their own active pointer');assert.match(appSource,/if\(!drag\|\|!state\.chart\)return;e\.preventDefault\(\)/,'a pointerup after drag cancellation cannot commit a stale selection');assert.match(appSource,/node\.addEventListener\('lostpointercapture',e=>cancel\(e\)\)/,'lost pointer capture is checked against the active chart gesture');assert.doesNotMatch(indexMarkup,/entry-candle-single|entry-candle-combo/,'separate single/combo modes are removed');
assert.match(appSource, /function openSavedSample\(strategyId,sampleId\)/);
assert.doesNotMatch(appSource.match(/async function openSavedSample\(strategyId,sampleId\)\{([\s\S]*?)\r?\nasync function enterPendingSavedSampleOnCurrent/)[1], /showModal\(/, 'choosing a saved sample loads it directly without opening a detail modal');
assert.match(appSource, /state\.savedPreviewSample/,'the explicitly selected frozen annotation remains visible independent of the history toggle');
assert.doesNotMatch(appSource, /function strategyOrder\(|function moveStrategy\(|STRATEGY_ORDER_STORAGE_KEY|data-reorder-strategy|strategy-order\.v1/, 'custom sorting and its storage key are no longer read or applied');
assert.doesNotMatch(appSource, /samples\/['\"]\+encodeURIComponent\(sampleId\)\+['\"]\/chart/, 'saved sample details do not request static chart generation');
assert.match(appSource, /state\.rightPane==='saved'&&state\.pendingSavedSample/,'chart-history preview retains its guarded current-tab action');
assert.match(appSource, /const opened=await editSavedSampleInPlace\(sid,sampleId\)/, 'saved list clicks use in-place editing instead of chart preview');
assert.match(appSource, /function startNewSampleFromSaved\(\)/, 'ordinary saved browsing has a guarded transition to a fresh draft');
assert.match(appSource, /if\(valid==='saved'&&state\.mode\)setMode\(null\)/, 'switching to saved view clears the active drawing mode');
assert.match(appSource, /clearBoxesBtn'\)\.addEventListener\('click',\(\)=>\{if\(guardSavedViewMutation\(\)\)/, 'clear-box mutation is blocked in saved view');
assert.match(appSource, /clearDraftBtn'\)\.addEventListener\('click',clearCurrentDraft\)/, 'the clear button resets the draft');assert.match(appSource, /function clearCurrentDraft\(\)\{if\(guardSavedViewMutation\(\)\|\|clearDraftBusy\(\)\)/, 'shared draft reset checks read-only and busy state');assert.match(indexMarkup, /title="清空当前所有未保存的画线（Esc 只退出当前工具，不清空）">清空草稿/, 'the clear-draft button says Esc does not clear (2026-11-15)');assert.doesNotMatch(indexMarkup, /Esc 清空/, 'no hint still says Esc clears');assert.match(indexMarkup, /快捷键：1 开关；Esc 退出/, 'candle tools show the toggle and exit shortcuts');
assert.match(appSource, /clearMainJudgmentPointBtn'\)\?\.addEventListener\('click',\(\)=>\{if\(guardSavedViewMutation\(\)\)/, 'judgment-point mutation is blocked in saved view');
assert.match(appSource, /async function saveSample\(asNew=false,options=\{\}\)\{if\(guardSavedViewMutation\(\)\)/, 'sample save requires an editable saved-sample identity');
// 2026-11-08: one save path for a loaded live signal (S and the banner button both link the sample back to the signal); V2 is gone.
assert.match(appSource, /async function saveSample\(asNew=false,options=\{\}\)\{if\(guardSavedViewMutation\(\)\)return false;if\(state\.modelReviewCard\)return window\.ModelReviewUI\?\.fileFromWorkbench\?\.\(\)\?\?false;if\(!asNew&&!options\.entryContinuation&&!state\.editingId&&state\.activeLiveSignal&&String\(state\.datasetId\|\|''\)\.startsWith\('live_snapshot:'\)&&window\.LiveMonitorUI\?\.saveReviewedSample\)return window\.LiveMonitorUI\.saveReviewedSample\(\);/, 'S on a new live-signal draft saves through the live monitor path');
assert.doesNotMatch(appSource + liveMonitorSource, /live_snapshot_v2|8781|saveCurrentV2|updateSavedV2Sample|switchBackend/, 'no V2 live-monitor code remains');
assert.match(appSource, /\$\('outcomeField'\)\.value='pending';/, 'a loaded live signal starts as pending, not success');
assert.match(appSource, /async function editSavedSampleInPlace\(strategyId,sampleId\)/, 'saved list selection directly enters the in-place editor');
assert.match(appSource,/const selected=await selectStrategy\(targetStrategy\)/,'label clicks await the existing guarded strategy switch before editing');
assert.ok(appSource.includes("if(state.rightPane!=='saved'&&!setRightPane('saved'))return false;")&&appSource.includes('await editSavedSampleOnCurrent(targetStrategy,targetSample)'),'label clicks route through the current-tab edit wrapper');
assert.ok(appSource.indexOf("const label=e.target.closest('[data-saved-label]')")<appSource.indexOf("const g=e.target.closest('[data-saved-sample]')"),'label clicks route to direct edit before the existing geometry preview route');
assert.ok(appSource.includes("if(dlg.dataset.labelOverflow){dlg.dataset.labelOverflow='';dlg.querySelector('h2').textContent='选择重叠样本';$('savedSampleEditBtn').hidden=false;}else state.savedPreviewSeq++;"),'closing the overflow chooser does not invalidate the direct-edit request');
assert.ok(appSource.includes('if(state.mode||state.maBrushDrag||state.feedbackSaveInFlight||state.loadingSampleId||state.sampleSaveInFlight||state.strategySelectionInFlight||state.savedEditInFlight||state.savedEditCommitting||state.strategyDeletionInFlight||state.loadingMatchId)'),'the overflow chooser is blocked during active drawing and sample operations');
assert.match(appSource, /async function loadSnapshot\(s,preloaded=null\)\{if\(!invalidateReviewCaptureSession\(\)\)return false;const priorDensity=captureChartDensity\(\)/, 'frozen sample loading captures current chart density before replacing its bars');
assert.match(appSource, /renderChart\(\{visibleRange:focus,preserveDensity:priorDensity,logicalRange\}\)/, 'saved sample loading uses a pan-only chart viewport when density is available');
assert.match(appSource, /savedIdentity:\{strategyId:state\.strategy\?\.id,sampleId:id,datasetId:state\.datasetId\},keepEditor:true,keepPane:true/, 'row save pins strategy, sample, and dataset identity while retaining the editor');
assert.match(appSource, /function updateMaSegmentNote\(id,value\)\{if\(guardSavedViewMutation\(\)\)/, 'segment note edits are blocked in saved view');
assert.match(indexMarkup, /id="ruleMatchPanel"/);
assert.match(indexMarkup, /id="quickReviewPanel"[\s\S]*data-quick-review-value="success"[\s\S]*data-quick-review-value="pending"/,'chart review panel exposes the outcome axis');
assert.equal((indexMarkup.match(/id="feedbackNote"/g) || []).length, 1, 'quick and detailed review share one feedback note field');
assert.ok(indexMarkup.indexOf('id="maSegmentPanel"') > indexMarkup.indexOf('id="sampleNote"'), 'MA segment editor follows the sample note in the right pane');
assert.match(indexMarkup, /id="quickReviewPanel"[\s\S]*id="feedbackNote"[\s\S]*id="saveQuickReviewNoteBtn"/,'quick review includes its editable note and save action');
assert.doesNotMatch(indexMarkup, /<summary>详细形态复核、备注与框备注/,'detailed review summary no longer advertises the moved note');
assert.match(indexMarkup, /data-quick-review-axis="pattern_fit"[\s\S]*data-quick-review-value="uncertain"/,'chart review panel exposes optional pattern fit');
assert.match(appSource, /return candidate\.match_id/,'auto-next helper returns an ID accepted by showScanMatch');
assert.match(appSource, /quickReviewContext/,'chart shortcut context identifies current match and outcome state');
assert.match(appSource, /error\.status=r\.status/,'HTTP failures retain status for conflict handling');
assert.match(appSource, /const dynamicInputs=document\.querySelectorAll/,'feedback inputs are locked while a save is in flight');
assert.match(appSource, /saveFeedbackBtn'\)\.addEventListener\('click',\(\)=>void saveMatchFeedback\(\)\)/,'detailed save button does not treat its click event as a patch');
assert.match(indexMarkup,/持仓方向（W 多 \/ E 空）/,'direction field shows the W/E mapping');
for (const id of ['directionField', 'categoryField', 'outcomeField', 'sampleNote', 'saveSampleBtn', 'saveAsBtn', 'clearDraftBtn', 'cancelEditSampleBtn']) assert.match(indexMarkup, new RegExp(`id="${id}"`), `${id} is present`);
assert.match(indexMarkup,/id="saveSampleBtn"[^>]*title="快捷键：S">保存当前标注（S）/,'save button exposes its S shortcut before the UI renders');
assert.match(indexMarkup, /id="outcomeField"[\s\S]*value="success"(?: selected)?>成功（符合预期）[\s\S]*value="failure">失败（不符合预期）/);
for (const tool of ['entry-candles', 'exit_ma', 'exit-candles', 'entry-stop-loss', 'entry-point', 'add-position-point', 'exit-point', 'evolution-overall', 'evolution-stage']) assert.match(indexMarkup, new RegExp(`data-mode="${tool}"`));
assert.doesNotMatch(indexMarkup, /data-mode="add-position-stop-loss"/, 'supplemental stop is created with its point, not as a standalone case');
assert.match(indexMarkup, /id="dynamicMaPanel"/);
assert.ok(indexMarkup.indexOf('id="dynamicMaPanel"') > indexMarkup.indexOf('class="strategy-actions"'), 'dynamic MA chart is under the collapsed research materials entry');
assert.match(indexMarkup, /id="strategyDialog"[\s\S]*id="strategyPurpose"[\s\S]*id="researchObject"/);
assert.doesNotMatch(indexMarkup, /focusMaOptions|重点关注均线/, "the 重点关注均线 setting was removed (ZPJ 2026-11-07)");
assert.match(indexMarkup, /id="maLegend"/);
assert.match(appSource, /function setRightPane\(pane\)/);
assert.match(appSource, /state\.rightPane=valid/);
assert.match(appSource, /function renderQuickDrawingTools\(\)/);
assert.match(indexMarkup, /data-mode="entry-point"[^>]*>入场判断点<\/button><button[^>]*data-mode="entry-stop-loss"[^>]*>止损线<\/button><button[^>]*data-mode="add-position-point"[^>]*>补充入场点 \+ 自动止损参考<\/button>/);
assert.match(indexMarkup, /id="boxAdjustStopPrice" type="number"/);
assert.match(appSource, /annotation_role:'supplemental_entry'.*source:'auto'/, 'new candidate point and automatic stop share a stable association');
assert.match(appSource, /syncAutomaticSupplementalStops\(\)/, 'automatic stop follows direction changes');
assert.doesNotMatch(appSource, /window\.prompt\(/, 'manual stop adjustment uses an inline field');
assert.doesNotMatch(appSource, /strategy-box-mark|boxMark\(/, 'strategy name no longer attaches to annotation boxes');
assert.match(appSource, /strategy-watermark-center[\s\S]*plotWidth\/2[\s\S]*plotHeight\/2[\s\S]*pointer-events=\"none\"/, 'one pointer-transparent strategy watermark is centered in the chart plot');
assert.match(appSource, /mode==='context'\|\|mode==='entry_ma'/, 'background and entry MA drawing tools stay hidden while legacy fields remain readable');
assert.match(indexMarkup, /data-mode=\"ma-brush\"[\s\S]*data-mode=\"context\"[\s\S]*data-mode=\"entry_ma\"/, 'MA highlight tool leads the toolbar, with scoped legacy drawing tools after it');
assert.match(styles, /#toast\s*\{[\s\S]*z-index:\s*1000[\s\S]*overflow-wrap:\s*anywhere/, 'toast stays above the right pane and wraps long messages');
assert.match(appSource, /nearestCompletedBarAtX[\s\S]*row\.is_complete===true/,'additional stop endpoints resolve only to completed candles');
assert.ok(appSource.includes("const previewLine=state.mode==='entry-stop-loss'&&validLine(state.draft.preview)?line("),'entry stop preview renders as a line');
assert.match(styles, /annotation-drawing \.annotation-layer \.add-position-marker[\s\S]*pointer-events: none/,'drawing mode lets pointer input pass through existing add-position marks');
assert.match(styles, /\.annotation-drawing \.saved-sample-layer\s*,\s*\.annotation-drawing \.saved-sample-layer \*\s*\{pointer-events:none\}/,'drawing mode disables pointer events on the saved overlay and every interactive child');
assert.match(appSource, /function resetSampleForm\(\)/);
assert.match(appSource, /state\.activeMaConfig=Array\.isArray\(s\.ma_config\)/, 'sample restore uses its frozen MA configuration');
assert.match(appSource, /category=state\.editingId\?\(state\.samples\.find\(x=>x\.id===state\.editingId\)\?\.category\|\|'pending'\):'pending'/);
assert.match(appSource, /outcome:\$\('outcomeField'\)\?\.value\|\|'pending'/);
assert.match(styles, /body\s*\{[\s\S]*overflow-x:\s*auto/);
assert.match(styles, /\.timeframes\s*\{[\s\S]*flex-wrap:\s*wrap/);
assert.match(styles, /\.layout-splitter\s*\{[\s\S]*cursor:\s*col-resize/);
assert.match(appSource, /function beginLayoutResize\(e\)/);
assert.match(appSource, /function beginStrategyResize\(e\)/);
assert.match(appSource, /function setContractsOpen\(open\)/);
assert.match(styles, /\.quick-drawing-tools/);
const elements = new Proxy({}, { get: (target, key) => target[key] ||= {
  innerHTML: '', textContent: '', value: '', hidden: false, disabled: false, dataset: {}, options: [], style: {},
  classList: { toggle() {}, add() {}, remove() {} }, previousElementSibling: { classList: { toggle() {} } },
  addEventListener(type, handler) { this._listeners ||= {}; (this._listeners[type] ||= []).push(handler); }, click() { for (const handler of this._listeners?.click || []) handler({ target: this, preventDefault() {} }); }, setAttribute(name, value) { this.attributes ||= {}; this.attributes[name] = value; }, removeAttribute(name) { if(this.attributes)delete this.attributes[name]; }, observe() {}, showPicker() {}, querySelector() { return null; }, querySelectorAll() { return []; },
  get clientWidth() { return 800; }, get clientHeight() { return 500; }
} });
elements.directionField.addEventListener=(type,handler)=>{if(type==='change')elements.directionField.onchange=handler;};
const splitterStyle = { '--research-min-width': '340px', '--market-min-width': '560px', '--layout-splitter-width': '10px', getPropertyValue(name) { return this[name] || ''; } };
const splitterLayout = { clientWidth: 1500, setAttribute() {}, removeAttribute() {}, classList: { add() {}, remove() {}, toggle() {} }, style: { setProperty(name, value) { splitterStyle[name] = value; }, removeProperty(name) { delete splitterStyle[name]; } } };
elements.workspaceLayout = splitterLayout;
const splitterContracts = { getBoundingClientRect: () => ({ width: 226 }) };
const toolButtons = ['context','entry_ma','entry-candles','entry-point','entry-stop-loss','add-position-point','exit_ma','exit-candles','evolution-overall','main-judgment-point','ma-brush'].map(mode => ({ click(){this.clickCount=(this.clickCount||0)+1;}, getClientRects(){return this.hidden?[]:[{width:90,height:24}];}, dataset: { mode, ...(mode==='entry_ma'||mode==='exit_ma'||mode==='ma-brush'?{toolObject:'ma'}:mode==='entry-candles'||mode==='exit-candles'?{toolObject:'candles'}:{}) }, hidden: false, classList: { toggle() {} }, addEventListener() {}, previousElementSibling: { classList: { toggle() {} } } }));
elements.mainJudgmentPointBtn.dataset.mode='main-judgment-point';toolButtons.push(elements.mainJudgmentPointBtn);elements.maBrushModeBtn.id='maBrushModeBtn';elements.maBrushModeBtn.dataset.mode='ma-brush';toolButtons.push(elements.maBrushModeBtn);
const windowEvents=[];
const context = {
  CSS: { escape: value => String(value) },
  window: { LightweightCharts: null, addEventListener(type,handler) { windowEvents.push({type,handler}); }, setInterval() { return 0; }, confirm() { return true; }, getComputedStyle: () => splitterStyle, ResearchUI: null, localStorage: { data: new Map(), getCalls: [], getItem(key) { this.getCalls.push(key); return this.data.get(key) ?? null; }, setItem(key,value) { if(this.fail)throw new Error('storage unavailable'); this.data.set(key,String(value)); }, removeItem(key) { this.data.delete(key); } } },
  document: { getElementById: id => elements[id], querySelector: selector => selector === '.layout' ? splitterLayout : selector === '.contracts' ? splitterContracts : null, querySelectorAll: selector => selector === '[data-evolution-feedback-key]' ? (elements.evolutionFeedbackInputs || []) : selector === '#quickDrawingTools button[data-mode], #quickDrawingTools button[data-brush-role]' || selector === '#quickDrawingTools [data-mode]' || selector === '[data-mode]' ? toolButtons : [] },
  getComputedStyle: () => splitterStyle,
  fetch: async () => { throw new Error('test stub'); },
  AbortController, Headers, URL, Event: class { constructor(type, options={}) { this.type=type; this.bubbles=Boolean(options.bubbles); } },
  ResizeObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame: fn => fn(),
  console, setTimeout, clearTimeout, setInterval: () => 0
};
vm.createContext(context);
vm.runInContext(fs.readFileSync('research-ui/static/bars-dataset-cache.js', 'utf8'), context);
context.window.BarsDatasetCache = context.BarsDatasetCache;
context.window.fetch = (...args) => context.fetch(...args);
const startupTestSource = fs.readFileSync('research-ui/static/app.js', 'utf8').replace('window.__strategyFolderTest={getState:', 'window.__strategyFolderTest={selectStrategy,renderStrategies,getState:').replace('overlayRedrawScheduled=false;drawAnnotations();renderDynamicMaPanel();', 'overlayRedrawScheduled=false;window.__overlayRedrawCalls=(window.__overlayRedrawCalls||0)+1;drawAnnotations();renderDynamicMaPanel();');
vm.runInContext(startupTestSource, context);
const { sma, n, isPositiveGap, MAS, groupKey, chartTimeToSeconds, chartVisibleRange, normalizeLine, stopLossPrice, sampleToDraft, emptyDraft, canSaveDraft } = context.window.ResearchUI;
const scanUI = context.window.ResearchUI;
const strategyFolderUI=context.window.__strategyFolderTest,strategyState=strategyFolderUI.getState();
strategyState.strategies=[{id:'A',name:'Alpha'},{id:'B',name:'Beta'},{id:'C',name:'Gamma'}];
context.window.localStorage.setItem('research-ui.strategy-order.v1',JSON.stringify(['C','A']));
strategyFolderUI.renderStrategies();
assert.deepEqual(JSON.parse(JSON.stringify(strategyState.strategies.map(x=>x.id))),['A','B','C'],'strategy order follows the backend response');
assert.deepEqual([...elements.activeStrategySelect.innerHTML.matchAll(/value=\"([^\"]+)\"/g)].map(match=>match[1]),['A','B','C'],'the strategy selector uses natural backend order');
assert.equal(context.window.localStorage.getCalls.includes('research-ui.strategy-order.v1'),false,'the retired custom-order key is not read');

assert.match(appSource, /LAST_STRATEGY_STORAGE_KEY='research-ui\.last-strategy\.v1'/, 'last successful strategy memory remains enabled');
const toolState=context.window.__ruleMatchTest.getState();
const stateAfterInit={...toolState};
const restoreState=()=>{for(const key of Object.keys(toolState))delete toolState[key];Object.assign(toolState,stateAfterInit);};
const toolByMode=mode=>toolButtons.find(button=>button.dataset.mode===mode);
const originalPane=toolState.rightPane;toolState.strategy={id:'SAVED-TOOL-TEST',purpose:'entry',research_object:'ma'};toolState.rightPane='saved';toolState.reviewCaptureSession=null;toolState.scanEvidence=null;toolState.strategySelectionInFlight=false;toolState.loadingSampleId=null;toolState.sampleSaveInFlight=null;toolState.savedEditInFlight=false;toolState.savedEditCommitting=false;toolState.savedEditingContext=null;toolState.editingId='old-sample';toolState.editingSampleRevision=4;toolState.datasetId='dataset-keep';toolState.bars=[{time:1,close:10}];toolState.chart=null;toolState.draft=context.window.ResearchUI.emptyDraft();toolState.dirty=true;const savedBarsRef=toolState.bars;context.window.ResearchUI.renderQuickDrawingTools();assert.equal(toolByMode('entry-point').disabled,true,'ordinary saved browsing disables the retired entry point');assert.equal(elements.trendContextBrushBtn.hidden,false,'saved MA browsing exposes the semantic trend pen');assert.equal(elements.pullbackEndBrushBtn.hidden,false,'saved MA browsing exposes the S-line pen');context.window.confirm=()=>false;assert.equal(context.window.ResearchUI.setMode('main-judgment-point'),false,'cancelling the discard guard leaves saved browsing unchanged');assert.equal(toolState.rightPane,'saved');assert.equal(toolState.editingId,'old-sample');assert.equal(toolState.dirty,true);context.window.confirm=()=>true;toolState.dirty=false;toolState.savedBrowseOrigin={editor:{dirty:true},chart:{logicalRange:{from:2,to:4}}};const savedOriginRef=toolState.savedBrowseOrigin;context.window.confirm=()=>false;assert.equal(context.window.ResearchUI.setMode('main-judgment-point'),false,'a hidden source draft also uses discard confirmation');assert.equal(toolState.savedBrowseOrigin,savedOriginRef,'declining keeps the saved-browse source snapshot intact');assert.equal(toolState.rightPane,'saved');context.window.confirm=()=>true;toolState.savedBrowseOrigin.editor.dirty=false;toolState.savedPreviewSample={id:'preview'};toolState.pendingSavedSample={sampleId:'pending'};toolState.maBrushRole='trend_context';const paneChart=toolState.chart,paneDataset=toolState.datasetId;assert.equal(context.window.ResearchUI.setMode('main-judgment-point'),true,'choosing a drawing tool from ordinary saved browsing starts a fresh sample');assert.equal(toolState.rightPane,'current');assert.equal(toolState.mode,'main-judgment-point');assert.equal(toolState.editingId,null,'fresh draft is not attached to a saved sample');assert.equal(toolState.editingSampleRevision,null);assert.equal(toolState.savedEditingContext,null);assert.equal(toolState.savedBrowseOrigin,null);assert.equal(toolState.savedPreviewSample,null);assert.equal(toolState.pendingSavedSample,null);assert.equal(toolState.draft.entry_time,null);assert.equal(toolState.bars,savedBarsRef,'fresh draft retains the currently browsed bars');assert.equal(toolState.chart,paneChart,'fresh draft retains the current chart/view');assert.equal(toolState.datasetId,paneDataset,'fresh draft retains the current dataset');toolState.rightPane='saved';toolState.editingId='loaded-sample';toolState.editingSampleRevision=3;toolState.datasetId='loaded-dataset';toolState.savedEditingContext={strategyId:'SAVED-TOOL-TEST',sampleId:'loaded-sample',datasetId:'loaded-dataset',revision:3};assert.equal(context.window.ResearchUI.setMode('main-judgment-point'),true,'an already loaded saved editor continues using the existing sample');assert.equal(toolState.rightPane,'saved');assert.equal(toolState.editingId,'loaded-sample');toolState.savedEditingContext=null;toolState.editingId=null;toolState.rightPane='saved';toolState.reviewCaptureSession={captureMode:true};assert.equal(context.window.ResearchUI.savedViewIsReadOnly(),false,'capture review mode keeps its existing editor workflow');toolState.reviewCaptureSession=null;toolState.rightPane=originalPane;
assert.equal(toolByMode('context').hidden,true,'MA entry research hides only the manual background-box tool');
assert.equal(toolByMode('entry_ma').hidden,true,'MA entry research hides the old entry MA frame tool');
assert.equal(toolByMode('ma-brush').hidden,true,'entry MA research uses purpose-labeled pens instead of the generic pen');
assert.equal(elements.trendContextBrushBtn.hidden,false,'entry MA research exposes the trend-context pen');
assert.equal(elements.pullbackEndBrushBtn.hidden,false,'entry MA research exposes the pullback-end evidence pen');
assert.equal(elements.mainJudgmentPointBtn.hidden,false,'entry MA research exposes the independent main judgment point');
// Retire only the regular entry-MA creation tools; keep old samples and dedicated review flows.
{
  const originalState={...toolState},ui=context.window.ResearchUI;
  const retiredModes=['entry-point','entry-stop-loss','add-position-point'];
  toolState.strategy={id:'ENTRY-MA-TOOLS',purpose:'entry',research_object:'ma'};
  toolState.aestheticCapture=null;toolState.activeLiveSignal=null;toolState.reviewCaptureSession=null;
  toolState.scanEvidence=null;toolState.savedEditingContext=null;toolState.sampleSaveInFlight=null;
  toolState.chart=null;toolState.dirty=true;toolState.mode=null;
  toolState.draft={...ui.emptyDraft(),entry_time:10,entry_stop_loss:{start_time:10,end_time:20,price:9},add_position_points:[{id:'legacy-entry',time:20,price:11}],add_position_stop_losses:[{id:'legacy-stop',point_id:'legacy-entry',start_time:20,end_time:30,price:10}]};
  const legacyDraft=toolState.draft,legacyContent=JSON.stringify(legacyDraft);
  for(const pane of ['current','saved']){
    toolState.rightPane=pane;toolState.editingId=null;toolState.datasetId='regular-dataset';
    ui.renderQuickDrawingTools();
    for(const mode of retiredModes){
      assert.equal(toolByMode(mode).hidden,true,mode+' is absent from regular '+pane+' entry MA tools');
      assert.equal(toolByMode(mode).disabled,true,mode+' cannot be focused or activated in regular '+pane+' entry MA tools');
      assert.equal(ui.setMode(mode),false,mode+' is rejected even through the shared hidden-button/programmatic route');
      assert.equal(toolState.rightPane,pane,'rejected tool does not start a new draft or change panes');
      assert.equal(toolState.draft,legacyDraft,'rejected tool retains the existing draft identity');
      assert.equal(JSON.stringify(toolState.draft),legacyContent,'old entry/stop/additional annotations are preserved');
    }
  }
  toolState.editingId='old-sample';toolState.editingSampleRevision=2;
  toolState.savedEditingContext={strategyId:'ENTRY-MA-TOOLS',sampleId:'old-sample',datasetId:'regular-dataset',revision:2};
  for(const mode of retiredModes)assert.equal(ui.setMode(mode),false,'regular saved-sample inline editing cannot reactivate '+mode);
  toolState.rightPane='current';toolState.savedEditingContext=null;toolState.editingId=null;
  // 2026-11-08: a loaded live signal no longer re-opens the retired entry/stop tools; only dedicated capture does.
  Object.assign(toolState,{reviewCaptureSession:null,activeLiveSignal:{id:'live-signal'},editingId:null,datasetId:'live_snapshot:sig:abc'});
  ui.renderQuickDrawingTools();
  for(const mode of retiredModes){
    assert.equal(toolByMode(mode).hidden,true,'live signal review keeps '+mode+' retired');
    assert.equal(ui.setMode(mode),false,'live signal review cannot activate '+mode);
  }
  toolState.activeLiveSignal=null;toolState.datasetId='regular-dataset';
  for(const exception of [{reviewCaptureSession:{captureMode:true}}]){
    Object.assign(toolState,{reviewCaptureSession:null,activeLiveSignal:null,editingId:null,datasetId:'regular-dataset'},exception);
    ui.renderQuickDrawingTools();
    for(const mode of retiredModes){
      assert.equal(toolByMode(mode).hidden,false,'dedicated review retains '+mode);
      assert.equal(toolByMode(mode).disabled,false,'dedicated review enables '+mode);
      assert.equal(ui.setMode(mode),true,'dedicated review can activate '+mode);
    }
    Object.assign(toolState,{reviewCaptureSession:null,activeLiveSignal:null,editingId:null});
    ui.renderQuickDrawingTools();
    assert.equal(toolState.mode,null,'returning to regular entry MA clears an active retired tool');
    assert.equal(elements.drawingOptions.hidden,true,'returning also hides stale entry/stop options');
  }
  toolState.rightPane='saved';toolState.editingId='stale-frozen-editor';toolState.datasetId='live_snapshot:frozen-dataset';
  const beforeNewDraft=toolState.draft;ui.renderQuickDrawingTools();
  for(const mode of retiredModes){
    assert.equal(toolByMode(mode).hidden,true,'saved frozen history offers only regular tools for a new draft');
    assert.equal(ui.setMode(mode),false,'saved frozen history cannot transfer a retired tool to a new draft');
    assert.equal(toolState.rightPane,'saved','rejected frozen-history tool retains the saved pane');
    assert.equal(toolState.draft,beforeNewDraft,'rejected frozen-history tool retains draft data');
  }
  toolState.rightPane='current';toolState.editingId=null;
  toolState.aestheticCapture={capture_ref:'test-only'};
  ui.renderQuickDrawingTools();
  assert.equal(toolByMode('entry-point').hidden,false,'aesthetic capture retains its original entry-point button');
  assert.equal(toolByMode('entry-stop-loss').hidden,true,'aesthetic capture does not gain a stop tool');
  assert.equal(toolByMode('add-position-point').hidden,true,'aesthetic capture does not gain a supplemental entry tool');
  assert.equal(ui.setMode('entry-point'),true,'aesthetic entry correction still activates');
  toolState.aestheticCapture=null;ui.renderQuickDrawingTools();
  toolState.activeLiveSignal={id:'live-signal'};assert.equal(ui.setMode('entry-point'),false,'a live signal does not re-open the retired entry-point tool');
  ui.clearActiveLiveSignal();
  assert.equal(toolByMode('entry-point').hidden,true,'closing a live signal refreshes the regular toolbar immediately');
  assert.equal(toolState.mode,null,'closing a live signal exits its retired drawing tool');
  Object.assign(toolState,originalState);ui.renderQuickDrawingTools();
}
const candleUI=context.window.ResearchUI,candleState=toolState;candleState.bars=[{time:10,open:2,high:5,low:1,close:4,is_complete:true},{time:20,open:4,high:8,low:3,close:7,is_complete:true},{time:30,open:7,high:9,low:2,close:5,is_complete:false},{time:40,open:5,high:6,low:4,close:5,is_complete:true}];candleState.chart={timeScale:()=>({timeToCoordinate:t=>({10:10,20:30,30:55,40:85}[Number(t)]),coordinateToTime:x=>x,options:()=>({barSpacing:6})})};candleState.candle={priceToCoordinate:p=>200-Number(p)};const candleSelection=candleUI.entryCandleSelectionBox(1,1);assert.deepEqual(JSON.parse(JSON.stringify(candleSelection.box)),{start_time:20,end_time:20,low:3,high:8},'single-candle selection stores equal endpoints and that candle high/low');assert.equal(candleSelection.entryTime,20,'single click uses that completed candle as entry time');const candleCombo=candleUI.entryCandleSelectionBox(0,1);assert.deepEqual(JSON.parse(JSON.stringify(candleCombo.box)),{start_time:10,end_time:20,low:1,high:8},'combination range uses extrema across selected candles');assert.deepEqual(JSON.parse(JSON.stringify(candleUI.entryCandleSelectionBox(1,0).box)),JSON.parse(JSON.stringify(candleCombo.box)),'reverse drag normalizes the selected candle range');assert.equal(candleUI.entryCandleSelectionBox(1,0).entryTime,20,'reverse drag still uses the rightmost selected candle for entry time');assert.equal(candleUI.entryCandleSelectionBox(1,2),null,'an incomplete endpoint is rejected rather than moved to another candle');const candleBounds=candleUI.candleBoxCoordinates(candleSelection.box);assert.deepEqual(JSON.parse(JSON.stringify(candleBounds)),{x:20,y:192,right:42.5,bottom:197},'single-candle drawing extends to adjacent-candle midpoint boundaries');candleState.draft.entry_time=777;candleState.dirty=false;assert.equal(candleUI.commitEntryCandleSelection(null),false);assert.equal(candleState.draft.entry_time,777,'a cancelled or invalid selection does not overwrite the prior entry time');candleState.strategy={id:'CANDLE-TEST',purpose:'entry',research_object:'candles'};candleState.rightPane='current';candleState.scanEvidence=null;candleState.draft=candleUI.emptyDraft();elements.entryPriceMode.value='open';assert.equal(candleUI.commitEntryCandleSelection(candleSelection),true,'valid single candle selection commits');assert.equal(candleState.draft.entry_time,20,'entry time automatically becomes the selected candle time');assert.equal(candleState.draft.entry_candles.start_time,candleState.draft.entry_candles.end_time,'a single candle saves with equal start and end times');assert.equal(candleState.draft.entry_price_mode,'close','new candle-pattern selection uses close as the cutoff mode');assert.equal(elements.entryPriceMode.value,'close','the visible entry cutoff control is synchronized');assert.equal(candleState.mode,'entry-candles','drawing one selection keeps the tool active for editing the same draft');const exitSelection=candleUI.exitCandleSelectionBox(1,0);assert.deepEqual(JSON.parse(JSON.stringify(exitSelection.box)),JSON.parse(JSON.stringify(candleCombo.box)),'exit selection shares normalized single/combo candle geometry');assert.equal(exitSelection.exitTime,20,'reverse exit drag uses the rightmost selected bar as exit time');assert.equal(candleUI.exitCandleSelectionBox(1,1).box.start_time,candleUI.exitCandleSelectionBox(1,1).box.end_time,'single exit selection retains equal start and end bars');assert.equal(candleUI.exitCandleSelectionBox(1,2),null,'exit selection rejects an incomplete endpoint');candleState.draft.entry_time=777;candleState.draft.entry_candles={start_time:40,end_time:40,low:4,high:6};candleState.draft.exit_time=888;candleState.strategy={id:'EXIT-CANDLE-TEST',purpose:'exit',research_object:'candles'};candleState.draft.exit_price_mode='open';elements.exitPriceMode.value='open';assert.equal(candleUI.commitExitCandleSelection(exitSelection),true,'valid exit candle selection commits');assert.deepEqual(JSON.parse(JSON.stringify(candleState.draft.exit_candles)),{start_time:10,end_time:20,low:1,high:8,note:''},'exit selection stores the selected high and low range');assert.equal(candleState.draft.exit_time,20,'exit time is set from the rightmost completed bar');assert.equal(candleState.draft.exit_price_mode,'close','exit candle selection uses close as its cutoff mode');assert.equal(elements.exitPriceMode.value,'close','visible exit cutoff mode is synchronized');assert.equal(candleState.draft.entry_time,777,'exit selection never writes entry_time');assert.deepEqual(JSON.parse(JSON.stringify(candleState.draft.entry_candles)),{start_time:40,end_time:40,low:4,high:6,note:''},'exit selection preserves old entry candle data');assert.equal(candleState.mode,'exit-candles','the exit tool stays active for replacing the same draft field');
toolState.strategy={purpose:'exit',research_object:'ma'};scanUI.renderQuickDrawingTools();
assert.equal(toolByMode('context').hidden,true,'MA exit research also hides the background-box tool');
assert.equal(toolByMode('entry_ma').hidden,true,'MA exit research also hides the entry MA frame tool');
assert.equal(toolByMode('exit_ma').hidden,false,'the exit MA frame control keeps its existing purpose-specific behavior');
assert.equal(elements.maBrushModeBtn.hidden,false,'exit MA keeps its generic MA brush');
assert.equal(elements.trendContextBrushBtn.hidden,true,'semantic entry pens do not appear for exit studies');
assert.equal(elements.mainJudgmentPointBtn.hidden,false,'exit MA exposes its independent position judgment point');
toolState.strategy={purpose:'entry',research_object:'candles'};context.window.ResearchUI.renderQuickDrawingTools();
assert.equal(toolByMode('context').hidden,true,'candlestick entry exposes only the two K-line selection tools');
assert.equal(toolByMode('entry-candles').hidden,false,'candlestick research exposes the unified single-or-combination tool');assert.equal(toolByMode('entry-candles').disabled,false,'the unified entry tool requires explicit activation before chart input');toolState.strategy={purpose:'exit',research_object:'candles'};context.window.ResearchUI.renderQuickDrawingTools();assert.equal(toolByMode('exit-candles').hidden,false,'exit candle research exposes the unified exit tool');assert.equal(toolByMode('exit-candles').disabled,false,'exit tool remains explicitly activated');assert.equal(toolByMode('entry-candles').hidden,true,'exit research hides the entry tool');toolState.strategy={purpose:'entry',research_object:'candles'};context.window.ResearchUI.renderQuickDrawingTools();
assert.equal(toolByMode('entry_ma').hidden,true,'candlestick research continues to filter out the MA-only frame');
for(const mode of ['context','entry-point','entry-stop-loss','add-position-point','entry_ma'])assert.equal(toolByMode(mode).hidden,true,`candlestick entry exposes no unrelated drawing mode: ${mode}`);
toolState.strategy={purpose:'evolution'};context.window.ResearchUI.renderQuickDrawingTools();
assert.equal(toolByMode('evolution-overall').hidden,true,'evolution moves the legacy overall-range tool out of the main toolbar');
assert.equal(toolByMode('context').hidden,true,'evolution does not expose trade background tools');
toolState.strategy={id:'SAVED-CANDLE-TEST',purpose:'entry',research_object:'candles'};toolState.rightPane='saved';toolState.savedEditingContext=null;toolState.savedBrowseOrigin=null;toolState.editingId=null;toolState.dirty=false;context.window.ResearchUI.renderQuickDrawingTools();assert.equal(toolByMode('entry-candles').hidden,false,'saved candle browsing exposes one unified entry tool');assert.equal(toolByMode('entry-candles').disabled,false,'saved candle tool is enabled for a fresh draft');assert.equal(context.window.ResearchUI.setMode('entry-candles'),true,'saved candle tool transfers into a fresh editable draft');assert.equal(toolState.rightPane,'current');assert.equal(toolState.editingId,null);toolState.strategy={id:'SAVED-EVOLUTION-TEST',purpose:'evolution'};toolState.rightPane='saved';toolState.savedEditingContext=null;toolState.savedBrowseOrigin=null;toolState.editingId=null;context.window.ResearchUI.renderQuickDrawingTools();assert.equal(toolByMode('evolution-overall').hidden,true,'saved evolution browsing keeps the legacy overall tool out of the main toolbar');assert.equal(toolByMode('evolution-overall').disabled,false,'saved evolution tool is enabled for a fresh case draft');
toolState.strategy={id:'DIRECTION-SHORTCUT-TEST',purpose:'entry',research_object:'ma'};toolState.rightPane='current';toolState.reviewCaptureSession=null;toolState.strategySelectionInFlight=false;toolState.loadingSampleId=null;toolState.sampleSaveInFlight=null;toolState.savedEditInFlight=false;toolState.savedEditCommitting=false;toolState.savedEditingContext=null;toolState.editingId=null;elements.directionField.value='short';const directionEvents=[];toolState.draft.add_position_points=[{id:'shortcut-point',time:50}];toolState.draft.add_position_stop_losses=[{source:'auto',point_id:'shortcut-point',price:0}];toolState.bars=[{time:50,low:95,high:105}];elements.directionField.dispatchEvent=event=>{directionEvents.push(event);elements.directionField.onchange?.(event);return true;};const directionKey=(key,extra={})=>({key,prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});let directionEvent=directionKey('w');assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionEvent),true,'W selects long direction in an editable draft');assert.equal(elements.directionField.value,'long');assert.equal(directionEvents.at(-1).type,'change','direction shortcut runs the existing change-event side effects');assert.equal(directionEvents.at(-1).bubbles,true);assert.equal(toolState.draft.add_position_stop_losses[0].price,95,'W runs the automatic long-side stop update');assert.equal(toolState.dirty,true,'changed direction runs the existing dirty side effect');assert.equal(directionEvent.prevented,true);directionEvent=directionKey('e');assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionEvent),true,'E selects short direction');assert.equal(elements.directionField.value,'short');assert.equal(toolState.draft.add_position_stop_losses[0].price,105,'E runs the automatic short-side stop update');const unchangedDirectionEvents=directionEvents.length,unchangedDirty=toolState.dirty;assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionKey('e')),true,'same-direction shortcut is handled');assert.equal(directionEvents.length,unchangedDirectionEvents,'same-direction shortcut does not fire duplicate changes');assert.equal(toolState.dirty,unchangedDirty,'same-direction shortcut does not mark the draft dirty');for(const blocked of [{target:{tagName:'INPUT'}},{target:{tagName:'TEXTAREA'}},{target:{tagName:'SELECT'}},{target:{tagName:'DIV',isContentEditable:true}},{target:{tagName:'DIV',closest:selector=>selector.includes('contenteditable')?{}:null}},{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{isComposing:true},{keyCode:229},{repeat:true}])assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionKey('w',blocked)),false,'typing, IME, repeat, and modified W/E shortcuts are ignored');const directionQuery=context.document.querySelector;context.document.querySelector=selector=>selector.includes('dialog[open]')?{}:directionQuery(selector);assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionKey('w')),false,'open dialogs block W/E shortcuts');context.document.querySelector=directionQuery;toolState.rightPane='saved';toolState.savedEditingContext=null;toolState.editingId=null;assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionKey('w')),false,'noneditable saved browsing does not change direction');toolState.rightPane='match';assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionKey('w')),false,'match review does not change direction');toolState.rightPane='saved';toolState.editingId='inline-direction';toolState.editingSampleRevision=3;toolState.datasetId='inline-direction-data';toolState.savedEditingContext={strategyId:'DIRECTION-SHORTCUT-TEST',sampleId:'inline-direction',datasetId:'inline-direction-data',revision:3};assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionKey('w')),true,'inline saved-sample editing keeps the direction shortcut');toolState.rightPane='current';toolState.savedEditingContext=null;toolState.editingId=null;for(const [name,value] of [['strategySelectionInFlight',true],['loadingSampleId','loading'],['sampleSaveInFlight',{}],['savedEditInFlight',true],['savedEditCommitting',true]]){toolState[name]=value;assert.equal(context.window.ResearchUI.handleDirectionShortcut(directionKey('e')),false,'busy state '+name+' blocks the shortcut');toolState[name]=name==='loadingSampleId'||name==='sampleSaveInFlight'?null:false;}assert.ok(appSource.includes("$('directionField')?.addEventListener('change',applyManualDirectionChange)"),'direction changes use the manual-selection handler');assert.ok(appSource.includes('markDirectionManual();syncAutomaticSupplementalStops();setDirty(true);drawAnnotations();}'),'manual direction changes preserve automatic-stop, dirty, and redraw side effects');
toolState.strategy={id:'SAVE-SHORTCUT-TEST',purpose:'entry',research_object:'ma'};toolState.rightPane='current';toolState.reviewCaptureSession=null;toolState.strategySelectionInFlight=false;toolState.loadingSampleId=null;toolState.sampleSaveInFlight=null;toolState.savedEditInFlight=false;toolState.savedEditCommitting=false;toolState.savedEditingContext=null;toolState.editingId=null;let saveClicks=0;elements.saveSampleBtn.disabled=false;elements.saveSampleBtn.click=()=>{saveClicks++;};const saveKey=(extra={})=>({key:'s',prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});let saveEvent=saveKey();assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveEvent),true,'bare S activates the enabled current save button');assert.equal(saveClicks,1,'S calls the existing save button exactly once');assert.equal(saveEvent.prevented,true,'the active shortcut prevents browser page behavior');saveEvent=saveKey();assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveEvent),true,'capture-mode current drafts can use the enabled save button');toolState.reviewCaptureSession={captureMode:true};assert.equal(saveClicks,2);toolState.reviewCaptureSession=null;for(const blocked of [{target:{tagName:'INPUT'}},{target:{tagName:'TEXTAREA'}},{target:{tagName:'SELECT'}},{target:{tagName:'DIV',isContentEditable:true}},{target:{tagName:'DIV',closest:selector=>selector.includes('contenteditable')?{}:null}},{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{isComposing:true},{keyCode:229},{repeat:true},{defaultPrevented:true}])assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveKey(blocked)),false,'typing, IME, repeat, modified, or previously handled S is ignored');assert.equal(saveClicks,2);toolState.rightPane='saved';toolState.savedEditingContext=null;toolState.editingId=null;assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveKey()),false,'ordinary saved browsing cannot invoke the current save button');toolState.rightPane='match';assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveKey()),false,'match review cannot invoke the current save button');toolState.rightPane='saved';toolState.editingId='inline-save';toolState.editingSampleRevision=3;toolState.datasetId='inline-save-data';toolState.savedEditingContext={strategyId:'SAVE-SHORTCUT-TEST',sampleId:'inline-save',datasetId:'inline-save-data',revision:3};assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveKey()),true,'S remains available for a matching inline saved-sample editor');assert.equal(saveClicks,3);toolState.rightPane='current';toolState.savedEditingContext=null;toolState.editingId=null;for(const [name,value] of [['strategySelectionInFlight',true],['loadingSampleId','loading'],['sampleSaveInFlight',{}],['savedEditInFlight',true],['savedEditCommitting',true]]){toolState[name]=value;assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveKey()),false,'busy state '+name+' blocks S');toolState[name]=name==='loadingSampleId'||name==='sampleSaveInFlight'?null:false;}elements.saveSampleBtn.disabled=true;assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveKey()),false,'a disabled save button blocks S');elements.saveSampleBtn.disabled=false;const getElementById=context.document.getElementById;context.document.getElementById=id=>id==='saveSampleBtn'?null:getElementById(id);assert.equal(context.window.ResearchUI.handleSaveSampleShortcut(saveKey()),false,'a missing save button blocks S');context.document.getElementById=getElementById;const saveLabelSource=appSource.match(/\$\('saveSampleBtn'\)\.textContent=saving[\s\S]*?;\$\('saveSampleBtn'\)\.setAttribute/);assert.ok(saveLabelSource&&saveLabelSource[0].includes('（S）'),'dynamic save labels retain the S hint for samples and cases');assert.ok(saveLabelSource&&!saveLabelSource[0].includes("$\('saveAsBtn'\)\.title=$\('saveSampleBtn'\)\.title"),'S hint remains scoped to the current-save button');assert.ok(appSource.includes("window.addEventListener('keydown',handleSaveSampleShortcut)"),'S shortcut is registered on keydown');
assert.equal(windowEvents.filter(item=>item.type==='keydown'&&item.handler===context.window.ResearchUI.handleSavedAnnotationsShortcut).length,1,'Tab toggle shortcut is registered once');assert.ok(appSource.includes("window.addEventListener('keydown',handleSavedAnnotationsShortcut)"),'Tab toggle shortcut is wired to keydown');assert.match(indexMarkup,/id="showSavedAnnotations"[^>]*type="checkbox"[^>]*checked[^>]*>显示已标注（Tab）/,'history toggle exposes its Tab shortcut');let toggleClicks=0;elements.showSavedAnnotations.click=()=>{toggleClicks++;elements.showSavedAnnotations.checked=!elements.showSavedAnnotations.checked;};const tabEvent=(extra={})=>({key:'Tab',prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});const registeredTab=windowEvents.find(item=>item.type==='keydown'&&item.handler===context.window.ResearchUI.handleSavedAnnotationsShortcut);let tab=tabEvent();assert.equal(registeredTab.handler(tab),true,'bare Tab activates the history toggle');assert.equal(toggleClicks,1,'Tab uses the checkbox click path exactly once');assert.equal(tab.prevented,true,'Tab shortcut prevents native focus traversal when active');for(const blocked of [{target:{tagName:'INPUT'}},{target:{tagName:'TEXTAREA'}},{target:{tagName:'SELECT'}},{target:{tagName:'DIV',isContentEditable:true}},{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{isComposing:true},{keyCode:229},{repeat:true},{defaultPrevented:true}])assert.equal(registeredTab.handler(tabEvent(blocked)),false,'protected Tab context is not intercepted');context.document.activeElement={tagName:'INPUT'};assert.equal(registeredTab.handler(tabEvent()),false,'focused input retains native Tab focus behavior');context.document.activeElement=null;const querySelector=context.document.querySelector;context.document.querySelector=selector=>selector.includes('dialog[open]')?{}:querySelector(selector);assert.equal(registeredTab.handler(tabEvent()),false,'an open dialog retains native Tab focus behavior');context.document.querySelector=selector=>selector.includes('.context-menu:not([hidden])')?{}:querySelector(selector);assert.equal(registeredTab.handler(tabEvent()),false,'an open menu retains native Tab focus behavior');context.document.querySelector=querySelector;
// Wheel zoom remains available with a selected annotation tool while pointer drags remain drawing-only.
{
  const ui=context.window.ResearchUI, options=[];
  const previousChart=toolState.chart, previousRaf=context.requestAnimationFrame;
  toolState.strategy={id:'WHEEL-TEST',purpose:'entry',research_object:'candles'};
  toolState.rightPane='current';toolState.sampleSaveInFlight=null;toolState.maBrushDrag=null;
  toolState.chart={applyOptions(value){options.push(value);}};
  assert.equal(ui.setMode('entry-candles'),true);
  assert.equal(options.at(-1).handleScale.mouseWheel,true,'selected drawing tools retain wheel zoom');
  assert.equal(options.at(-1).handleScroll.pressedMouseMove,true,'drag in empty chart space still pans with a tool on; drawing presses block it themselves');
  assert.equal(options.at(-1).handleScroll.mouseWheel,false,'drawing tools keep wheel scrolling disabled');
  const frames=[];context.requestAnimationFrame=fn=>frames.push(fn);
  const wheelHandlers=elements.chart._listeners.wheel;
  const fireWheel=()=>{const event={prevented:false,stopped:false,preventDefault(){this.prevented=true;},stopPropagation(){this.stopped=true;}};for(const handler of wheelHandlers)handler(event);return event;};
  assert.equal(fireWheel().prevented,false,'wheel zoom is not blocked while a tool is selected');
  assert.equal(frames.length,1,'wheel zoom schedules annotation redraw with a selected tool');
  for(const active of ['chartInteractionDrag','maBrushDrag','stopLossDrag']){toolState[active]={};const event=fireWheel();assert.equal(event.prevented,true,active+' blocks zoom during a drawing gesture');assert.equal(event.stopped,true,active+' prevents chart handling during the gesture');toolState[active]=null;}
  assert.equal(frames.length,1,'blocked gesture wheels do not schedule a redraw');
  const fireMove=buttons=>{for(const handler of elements.chart._listeners.pointermove||[])handler({buttons,clientX:0,clientY:0,pointerId:9,preventDefault(){},stopPropagation(){}});};
  const moveFrames=frames.length;fireMove(0);assert.equal(frames.length,moveFrames,'a hover move with a tool on does not redraw the overlays');
  fireMove(1);assert.equal(frames.length,moveFrames,'a pressed move shares the already scheduled full redraw');
  ui.setMode(null);assert.equal(options.at(-1).handleScale.mouseWheel,true);assert.equal(options.at(-1).handleScroll.pressedMouseMove,true,'browse mode restores drag panning');
  toolState.chart=previousChart;context.requestAnimationFrame=previousRaf;
  // Machine-signal cards (ZPJ 2026-11-09): one card at the foot of each signal line; a click opens that 模型复盘 card.
  {
    const ui=context.window.ResearchUI,st=toolState,prev={chart:st.chart,bars:st.bars,tf:st.timeframe,card:st.modelReviewCard,scan:st.scanEvidence,aes:st.aestheticCapture,mr:context.window.ModelReviewUI};
    const entered=[];
    context.window.ModelReviewUI={signalsFor:()=>[{id:'CARD-L',signal_time:200,direction:'long',result:{R:1.5}},{id:'CARD-S',signal_time:300,direction:'short',result:{status:'open'}},{id:'CARD-X',signal_time:999,direction:'long'}],enter:id=>{entered.push(id);return Promise.resolve(true);}};
    Object.assign(st,{chart:{timeScale:()=>({timeToCoordinate:x=>Number(x),width:()=>500,height:()=>20})},bars:[{time:100},{time:200},{time:300}],timeframe:'30m',modelReviewCard:null,scanEvidence:null,aestheticCapture:null});
    const svg={clientWidth:520,clientHeight:300,innerHTML:''};
    ui.appendModelSignalCards(svg);
    assert.match(svg.innerHTML,/data-mr-hist-card="CARD-L"[\s\S]*?⚡模型 <tspan class="mr-hist-dir">多<\/tspan>[\s\S]*?\+1\.50R/,'a long card shows its R');
    assert.match(svg.innerHTML,/data-mr-hist-card="CARD-S"[\s\S]*?空[\s\S]*?持仓中/,'an open trade says 持仓中');
    assert.doesNotMatch(svg.innerHTML,/CARD-X/,'a signal off this chart gets no card');
    assert.match(svg.innerHTML,/y="250\.0"/,'cards sit at the foot of the plot (300 - 20 axis - 30 card)');
    for(const handler of elements.annotationLayer._listeners?.click||[])handler({target:{closest:s=>s==='[data-mr-hist-card]'?{dataset:{mrHistCard:'CARD-L'}}:null},preventDefault(){},stopPropagation(){}});
    assert.deepEqual(entered,['CARD-L'],'clicking a card opens that 模型复盘 card');
    Object.assign(st,{chart:prev.chart,bars:prev.bars,timeframe:prev.tf,modelReviewCard:prev.card,scanEvidence:prev.scan,aestheticCapture:prev.aes});context.window.ModelReviewUI=prev.mr;
  }
}
toolState.strategy={id:'SHORTCUT-CANDLE-TEST',purpose:'entry',research_object:'candles'};toolState.rightPane='current';toolState.reviewCaptureSession=null;toolState.strategySelectionInFlight=false;toolState.loadingSampleId=null;toolState.sampleSaveInFlight=null;toolState.savedEditInFlight=false;toolState.savedEditCommitting=false;toolState.strategyDeletionInFlight=false;toolState.sampleDeleteInFlight=false;toolState.feedbackSaveInFlight=null;toolState.loadingMatchId=null;toolState.savedInPlaceEditSeq=0;toolState.layoutSplitterDrag=null;toolState.strategySplitterDrag=null;toolState.mode=null;const keyEvent=(extra={})=>({key:'1',prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});let shortcut=keyEvent();assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(shortcut),true,'bare 1 activates the entry candle tool');assert.equal(shortcut.prevented,true,'the active shortcut does not trigger browser page behavior');assert.equal(toolState.mode,'entry-candles');shortcut=keyEvent();assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(shortcut),true,'bare 1 toggles the active entry candle tool off');assert.equal(toolState.mode,null);toolState.mode='entry-point';assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(keyEvent()),true,'bare 1 switches to the entry candle tool');assert.equal(toolState.mode,'entry-candles');context.window.ResearchUI.setMode(null);toolState.rightPane='saved';toolState.savedBrowseOrigin={editor:{dirty:true},chart:null};toolState.savedEditingContext=null;toolState.editingId=null;toolState.dirty=false;context.window.confirm=()=>true;shortcut=keyEvent();assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(shortcut),true,'bare 1 uses the existing confirmed new-draft transition from saved browsing');assert.equal(toolState.rightPane,'current');assert.equal(toolState.mode,'entry-candles');assert.equal(toolState.editingId,null);context.window.ResearchUI.setMode(null);toolState.rightPane='saved';toolState.savedBrowseOrigin={editor:{dirty:true},chart:null};context.window.confirm=()=>false;shortcut=keyEvent();assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(shortcut),false,'cancelling the saved-browse confirmation keeps the shortcut from switching panes');assert.equal(toolState.rightPane,'saved');assert.equal(toolState.mode,null);toolState.rightPane='saved';toolState.editingId='inline-sample';toolState.editingSampleRevision=2;toolState.datasetId='inline-dataset';toolState.savedEditingContext={strategyId:'SHORTCUT-CANDLE-TEST',sampleId:'inline-sample',datasetId:'inline-dataset',revision:2};assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(keyEvent()),true,'bare 1 remains available in the loaded saved-sample editor');assert.equal(toolState.rightPane,'saved');assert.equal(toolState.editingId,'inline-sample');context.window.ResearchUI.setMode(null);toolState.rightPane='current';toolState.savedEditingContext=null;toolState.editingId=null;for(const blocked of [{target:{tagName:'INPUT'}},{target:{tagName:'TEXTAREA'}},{target:{tagName:'SELECT'}},{target:{tagName:'DIV',isContentEditable:true}},{target:{tagName:'DIV',closest:selector=>selector.includes('contenteditable')?{}:null}},{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{isComposing:true},{keyCode:229},{repeat:true}]){shortcut=keyEvent(blocked);assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(shortcut),false,'typing, IME, repeat, or modified shortcuts are ignored');assert.equal(toolState.mode,null);}toolState.loadingSampleId='loading';assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(keyEvent()),false,'the shortcut is disabled while a saved snapshot loads');toolState.loadingSampleId=null;toolState.sampleSaveInFlight={};assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(keyEvent()),false,'the shortcut is disabled while a sample saves');toolState.sampleSaveInFlight=null;const originalActiveElement=context.document.activeElement;context.document.activeElement={tagName:'TEXTAREA'};assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(keyEvent()),false,'focused text fields ignore the shortcut even when event target is body');context.document.activeElement=originalActiveElement;const originalQuerySelector=context.document.querySelector;context.document.querySelector=selector=>selector.includes('dialog[open]')?{}:originalQuerySelector(selector);assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(keyEvent()),false,'an open popup blocks the shortcut');context.document.querySelector=originalQuerySelector;toolState.strategy={purpose:'exit',research_object:'candles'};assert.equal(context.window.ResearchUI.handleEntryCandleShortcut(keyEvent()),true,'bare 1 activates the exit candle tool for exit candle studies');assert.equal(toolState.mode,'exit-candles','exit shortcut targets only the exit field');context.window.ResearchUI.setMode(null);
const clearUi=context.window.ResearchUI,clearState=toolState,escapeKey=(extra={})=>({key:'Escape',prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});clearState.strategy={id:'CLEAR-PARITY-TEST',purpose:'entry',research_object:'candles'};clearState.rightPane='current';clearState.reviewCaptureSession=null;clearState.strategySelectionInFlight=false;clearState.loadingSampleId=null;clearState.sampleSaveInFlight=null;clearState.savedEditInFlight=false;clearState.savedEditCommitting=false;clearState.strategyDeletionInFlight=false;clearState.sampleDeleteInFlight=false;clearState.feedbackSaveInFlight=null;clearState.loadingMatchId=null;clearState.savedInPlaceEditSeq=0;clearState.scanEvidence=null;clearState.feedbackDirty=false;clearState.layoutSplitterDrag=null;clearState.strategySplitterDrag=null;clearState.savedEditingContext=null;clearState.editingId='local-edit';clearState.draft=clearUi.emptyDraft();clearState.draft.entry_time=123;elements.clearDraftBtn.click();assert.equal(clearState.draft.entry_time,null,'the clear button resets the current annotation draft');assert.equal(clearState.editingId,null,'the clear button resets the local editing identity');clearState.draft.entry_time=456;clearState.mode='process-stage';clearState.draft.process_stages=[{id:'p-kept',name:'Stage 1',box:{start_time:1,end_time:2,low:1,high:2}},{id:'p-empty',name:'Stage 2',box:null}];clearState.draft.selectedProcessStageId='p-empty';const escapeExit=escapeKey();assert.equal(clearUi.handleEscapeShortcut(escapeExit),true,'Escape leaves the active tool (ZPJ 2026-11-15)');assert.equal(escapeExit.prevented,true,'handled Escape prevents browser page behavior');assert.equal(clearState.mode,null,'the tool is off');assert.equal(clearState.draft.entry_time,456,'Escape keeps the unsaved drawing');assert.equal(clearState.editingId,null);assert.deepEqual(clearState.draft.process_stages.map(x=>x.id),['p-kept'],'an Add stage that was never drawn is dropped, drawn stages stay');assert.equal(clearState.draft.selectedProcessStageId,'p-kept');const escapeIdle=escapeKey();assert.equal(clearUi.handleEscapeShortcut(escapeIdle),false,'with no tool on, Escape does nothing');assert.equal(escapeIdle.prevented,false);assert.equal(clearState.draft.entry_time,456,'and still keeps the drawing');clearState.reviewCaptureSession={captureMode:true};clearState.draft.entry_time=321;elements.clearDraftBtn.click();assert.equal(clearState.draft.entry_time,null,'the clear button still clears an editable review-capture draft');clearState.draft.entry_time=654;assert.equal(clearUi.handleEscapeShortcut(escapeKey()),false,'Escape is ignored during review capture');assert.equal(clearState.draft.entry_time,654,'ignored review-capture Escape preserves the draft');clearState.reviewCaptureSession=null;clearState.draft=clearUi.emptyDraft();for(const blocked of [{target:{tagName:'INPUT'}},{target:{tagName:'TEXTAREA'}},{target:{tagName:'SELECT'}},{target:{tagName:'DIV',isContentEditable:true}},{ctrlKey:true},{repeat:true},{isComposing:true},{keyCode:229},{defaultPrevented:true}])assert.equal(clearUi.handleEscapeShortcut(escapeKey(blocked)),false,'typing, repeat, IME, modifiers, and handled Escape events are ignored');clearState.draft.entry_time=789;clearState.layoutSplitterDrag={id:1};assert.equal(clearUi.handleEscapeShortcut(escapeKey()),false,'Escape is ignored during a layout drag');assert.equal(clearState.draft.entry_time,789,'ignored Escape preserves draft data');clearState.layoutSplitterDrag=null;clearState.rightPane='saved';clearState.savedEditingContext=null;assert.equal(clearUi.handleEscapeShortcut(escapeKey()),false,'ordinary saved browsing is not cleared or converted into a draft');assert.equal(clearState.draft.entry_time,789);clearState.rightPane='current';const dialogQuery=context.document.querySelector;context.document.querySelector=selector=>selector.includes('dialog[open]')?{}:dialogQuery(selector);const nativeDialogEscape=escapeKey();assert.equal(clearUi.handleEscapeShortcut(nativeDialogEscape),false,'Escape leaves an open dialog to its native close behavior');assert.equal(nativeDialogEscape.prevented,false,'the app does not prevent native dialog close');context.document.querySelector=dialogQuery;clearState.draft=clearUi.emptyDraft();
const semanticUi=context.window.ResearchUI,semanticState=toolState;assert.equal(windowEvents.filter(item=>item.type==='keydown'&&item.handler===semanticUi.handleSemanticMaShortcut).length,1,'semantic MA shortcut is registered exactly once');assert.ok(appSource.includes("window.addEventListener('keydown',handleSemanticMaShortcut)"),'semantic MA shortcut is wired to keydown');semanticState.strategy={id:'SEMANTIC-MA-KEYS',purpose:'entry',research_object:'ma'};semanticState.rightPane='current';semanticState.reviewCaptureSession=null;semanticState.strategySelectionInFlight=false;semanticState.loadingSampleId=null;semanticState.sampleSaveInFlight=null;semanticState.savedEditInFlight=false;semanticState.savedEditCommitting=false;semanticState.strategyDeletionInFlight=false;semanticState.sampleDeleteInFlight=false;semanticState.feedbackSaveInFlight=null;semanticState.loadingMatchId=null;semanticState.savedInPlaceEditSeq=0;semanticState.maBrushDrag=null;semanticState.chartInteractionDrag=null;semanticState.layoutSplitterDrag=null;semanticState.strategySplitterDrag=null;semanticState.scanEvidence=null;semanticState.mode=null;const semanticKey=(key,extra={})=>({key,prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});for(const [key,id,mode,role] of [['1','trendContextBrushBtn','ma-brush','trend_context'],['2','pullbackEndBrushBtn','ma-brush','pullback_end_evidence'],['3','mainJudgmentPointBtn','main-judgment-point',null]]){elements[id].hidden=false;elements[id].disabled=false;let ev=semanticKey(key);assert.equal(semanticUi.handleSemanticMaShortcut(ev),true,'key '+key+' activates its semantic MA tool');assert.equal(ev.prevented,true,'active semantic key prevents browser default');assert.equal(semanticState.mode,mode,'key '+key+' uses the existing button mode');if(role)assert.equal(semanticState.maBrushRole,role,'key '+key+' preserves the existing MA brush role');assert.equal(semanticState.draft.ma_segments.length,0,'key '+key+' does not create an annotation');}for(const blocked of [{target:{tagName:'INPUT'}},{target:{tagName:'TEXTAREA'}},{target:{tagName:'SELECT'}},{target:{tagName:'DIV',isContentEditable:true}},{target:{tagName:'DIV',closest:selector=>selector.includes('contenteditable')?{}:null}},{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{isComposing:true},{keyCode:229},{repeat:true},{defaultPrevented:true}])assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1',blocked)),false,'typing, IME, repeat, modifiers, and handled events block semantic keys');context.document.activeElement={tagName:'INPUT'};assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),false,'focused controls block semantic keys');context.document.activeElement=null;const semanticQuery=context.document.querySelector;context.document.querySelector=selector=>selector.includes('dialog[open]')||selector.includes('.context-menu:not([hidden])')?{}:semanticQuery(selector);assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),false,'dialogs and menus block semantic keys');context.document.querySelector=semanticQuery;for(const [name,value] of [['reviewCaptureSession',{captureMode:true}],['strategySelectionInFlight',true],['loadingSampleId','busy'],['sampleSaveInFlight',{}],['savedEditInFlight',true],['savedEditCommitting',true],['strategyDeletionInFlight',true],['sampleDeleteInFlight',true],['feedbackSaveInFlight',{}],['loadingMatchId','busy'],['savedInPlaceEditSeq',1],['maBrushDrag',{id:1}],['chartInteractionDrag',{id:1}],['layoutSplitterDrag',{id:1}],['strategySplitterDrag',{id:1}]]){semanticState[name]=value;semanticState.mode='entry-candles';assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('2')),false,'busy state or active gesture '+name+' blocks switching');assert.equal(semanticState.mode,'entry-candles','blocked key preserves active tool and stroke');semanticState[name]=name==='reviewCaptureSession'?null:name==='loadingSampleId'||name==='loadingMatchId'?null:name==='sampleSaveInFlight'||name==='feedbackSaveInFlight'?null:name==='savedInPlaceEditSeq'?0:false;}semanticState.strategy={purpose:'entry',research_object:'candles'};assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),false,'semantic keys are scoped away from candle studies');assert.equal(semanticUi.handleEntryCandleShortcut(semanticKey('1')),true,'existing candle 1 shortcut remains active');semanticUi.setMode(null);semanticState.strategy={purpose:'exit',research_object:'ma'};assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),false,'semantic keys are scoped away from exit MA studies');semanticState.strategy={purpose:'evolution',research_object:'ma'};assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),false,'semantic keys are scoped away from evolution studies');semanticState.strategy={purpose:'entry',research_object:'ma'};elements.trendContextBrushBtn.hidden=true;assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),false,'a hidden target button blocks its shortcut');elements.trendContextBrushBtn.hidden=false;elements.trendContextBrushBtn.disabled=true;assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),false,'a disabled target button blocks its shortcut');elements.trendContextBrushBtn.disabled=false;semanticState.rightPane='saved';semanticState.savedEditingContext=null;semanticState.editingId=null;semanticState.savedBrowseOrigin={editor:{dirty:true},chart:null};context.window.confirm=()=>false;assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),true,'shortcut routes saved-browse transition through the existing guarded button');assert.equal(semanticState.rightPane,'saved','cancelled saved-browse transition stays in saved view');semanticState.rightPane='current';semanticState.savedBrowseOrigin=null;semanticState.mode=null;const stopLossState=toolState,stopLossNode=elements.chart;stopLossState.strategy={id:'STOPLOSS-GESTURE-SHORTCUT',purpose:'entry',research_object:'ma'};stopLossState.rightPane='current';stopLossState.reviewCaptureSession=null;stopLossState.strategySelectionInFlight=false;stopLossState.loadingSampleId=null;stopLossState.sampleSaveInFlight=null;stopLossState.savedEditInFlight=false;stopLossState.savedEditCommitting=false;stopLossState.strategyDeletionInFlight=false;stopLossState.sampleDeleteInFlight=false;stopLossState.feedbackSaveInFlight=null;stopLossState.loadingMatchId=null;stopLossState.savedInPlaceEditSeq=0;stopLossState.maBrushDrag=null;stopLossState.chartInteractionDrag=null;stopLossState.layoutSplitterDrag=null;stopLossState.strategySplitterDrag=null;stopLossState.mode='entry-stop-loss';stopLossState.bars=[{time:10,open:10,high:12,low:9,close:11,is_complete:true},{time:20,open:11,high:13,low:10,close:12,is_complete:true}];stopLossState.chart={timeScale:()=>({coordinateToTime:x=>x<15?10:20,timeToCoordinate:time=>Number(time),getVisibleRange:()=>({from:10,to:20})})};stopLossState.candle={priceToCoordinate:price=>200-price};stopLossState.draft=semanticUi.emptyDraft();stopLossNode.getBoundingClientRect=()=>({left:0,top:0});stopLossNode.setPointerCapture=()=>{};stopLossNode.hasPointerCapture=()=>false;elements.stopLossSnapMode.value='close';const fireChart=(type,event)=>{for(const handler of stopLossNode._listeners?.[type]||[])handler({target:stopLossNode,preventDefault(){},stopPropagation(){},...event});};fireChart('pointerdown',{button:0,pointerId:77,clientX:10,clientY:100});assert.ok(stopLossState.stopLossDrag,'real stop-loss pointerdown publishes its active drag in shared state');assert.equal(semanticUi.handleSemanticMaShortcut(semanticKey('1')),false,'semantic shortcut is ignored during an active stop-loss drag');assert.equal(stopLossState.mode,'entry-stop-loss','blocked shortcut keeps the stop-loss tool active');fireChart('pointermove',{pointerId:77,clientX:20,clientY:100});fireChart('pointerup',{pointerId:77,clientX:20,clientY:100});assert.equal(stopLossState.stopLossDrag,null,'pointer release clears the shared stop-loss drag');assert.equal(stopLossState.mode,null,'original stop-loss release behavior exits the tool');assert.equal(stopLossState.draft.entry_stop_loss.start_time,10,'the active gesture commits the original stop-loss start');assert.equal(stopLossState.draft.entry_stop_loss.end_time,20,'the active gesture commits the original stop-loss end');stopLossState.mode='entry-stop-loss';stopLossState.draft=semanticUi.emptyDraft();fireChart('pointerdown',{button:0,pointerId:78,clientX:10,clientY:100});fireChart('pointermove',{pointerId:78,clientX:20,clientY:100});assert.equal(semanticUi.handleEscapeShortcut(semanticKey('Escape')),true,'Escape uses the shared clear action during a stop-loss drag');assert.equal(stopLossState.stopLossDrag,null,'Escape cancels the private stop-loss drag');fireChart('pointerup',{pointerId:78,clientX:20,clientY:100});assert.equal(stopLossState.draft.entry_stop_loss,null,'late stop-loss pointerup cannot restore a cleared annotation');stopLossState.mode='entry-candles';stopLossState.draft=semanticUi.emptyDraft();fireChart('pointerdown',{button:0,pointerId:79,clientX:10,clientY:100});assert.ok(stopLossState.chartInteractionDrag,'generic chart gesture is published while dragging');assert.equal(semanticUi.handleEscapeShortcut(semanticKey('Escape')),true,'Escape clears a generic chart drag');assert.equal(stopLossState.chartInteractionDrag,null,'Escape cancels the generic private chart drag');fireChart('pointerup',{pointerId:79,clientX:20,clientY:100});assert.equal(stopLossState.draft.entry_candles,null,'late generic pointerup cannot restore a cleared annotation');const prepareCandleDirection=(purpose='entry',direction='short')=>{candleState.strategy={id:'CANDLE-DIRECTION-TEST',purpose,research_object:'candles'};candleState.rightPane='current';candleState.reviewCaptureSession=null;candleState.editingId=null;candleState.scanEvidence=null;candleState.draft=candleUI.emptyDraft();candleState.mode=null;candleState.dirty=false;elements.directionField.value=direction;candleState.draft.add_position_points=[{id:'direction-auto',time:20},{id:'direction-manual',time:20}];candleState.draft.add_position_stop_losses=[{source:'auto',point_id:'direction-auto',price:0},{source:'manual',point_id:'direction-manual',price:123}];};
const directionBars=[{time:10,open:10,close:12,high:13,low:9,is_complete:true},{time:20,open:14,close:15,high:16,low:13,is_complete:true},{time:30,open:15,close:12,high:16,low:11,is_complete:true},{time:40,open:100,close:1,high:101,low:0,is_complete:true},{time:50,open:12,close:14,high:15,low:11,is_complete:false}];candleState.bars=directionBars;const directionSelection=candleUI.entryCandleSelectionBox(1,1),directionEventCount=directionEvents.length;prepareCandleDirection('entry','short');assert.equal(candleUI.commitEntryCandleSelection(directionSelection),true);assert.equal(elements.directionField.value,'long','single bullish candle automatically selects long');assert.equal(directionEvents.length,directionEventCount,'automatic direction does not dispatch a manual change event');assert.equal(candleState.draft.directionManuallySelected,false,'automatic direction does not mark the draft as manually selected');assert.equal(candleState.draft.add_position_stop_losses[0].price,13,'automatic direction refreshes the existing automatic stop reference');assert.equal(candleState.draft.add_position_stop_losses[1].price,123,'automatic direction preserves a manual stop price');assert.equal(candleState.draft.add_position_stop_losses[0].price_source,'low');
const comboDirection=candleUI.entryCandleSelectionBox(0,2),reverseComboDirection=candleUI.entryCandleSelectionBox(2,0);assert.equal(comboDirection.lastIndex,2);assert.equal(reverseComboDirection.lastIndex,2,'reverse drag resolves to the chronological last selected bar');prepareCandleDirection('entry','long');assert.equal(candleUI.commitEntryCandleSelection(comboDirection),true);assert.equal(elements.directionField.value,'short','the last bar body determines direction even when the full selection rose');prepareCandleDirection('entry','long');assert.equal(candleUI.commitEntryCandleSelection(reverseComboDirection),true);assert.equal(elements.directionField.value,'short','reverse selection infers the same direction');
directionBars[2]={...directionBars[2],open:11,close:13,high:16,low:10,is_complete:true};candleState.bars=directionBars;prepareCandleDirection('entry','short');assert.equal(candleUI.commitEntryCandleSelection(candleUI.entryCandleSelectionBox(0,2)),true);assert.equal(elements.directionField.value,'long','a later selection updates the automatic choice in the same draft');
prepareCandleDirection('exit','long');candleState.draft.entry_time=777;const exitDirectionSelection=candleUI.exitCandleSelectionBox(0,2);assert.equal(candleUI.commitExitCandleSelection(exitDirectionSelection),true);assert.equal(elements.directionField.value,'long','exit selection uses the selected last bar own bullish body');assert.equal(candleState.draft.entry_time,777,'exit selection does not change the independent entry time');assert.equal(candleState.draft.exit_time,30);assert.equal(exitDirectionSelection.firstIndex,0);assert.equal(exitDirectionSelection.lastIndex,2);const bearishMajorityExitBars=[{time:10,open:12,close:10,high:13,low:9,is_complete:true},{time:20,open:14,close:12,high:15,low:11,is_complete:true},{time:30,open:12,close:14,high:15,low:11,is_complete:true}];candleState.bars=bearishMajorityExitBars;const bullishSingleExitBars=[{time:10,open:1,close:2,high:3,low:0,is_complete:true}],bearishSingleExitBars=[{time:10,open:2,close:1,high:3,low:0,is_complete:true}];candleState.bars=bullishSingleExitBars;prepareCandleDirection('exit','long');assert.equal(candleUI.commitExitCandleSelection(candleUI.exitCandleSelectionBox(0,0)),true);assert.equal(elements.directionField.value,'short','a single bullish exit candle selects short');candleState.bars=bearishSingleExitBars;prepareCandleDirection('exit','short');assert.equal(candleUI.commitExitCandleSelection(candleUI.exitCandleSelectionBox(0,0)),true);assert.equal(elements.directionField.value,'long','a single bearish exit candle selects long');candleState.bars=bearishMajorityExitBars;prepareCandleDirection('exit','long');const bearishMajorityExitSelection=candleUI.exitCandleSelectionBox(0,2);assert.equal(candleUI.commitExitCandleSelection(bearishMajorityExitSelection),true);assert.equal(elements.directionField.value,'short','multi-bar exit uses a bearish majority even when the last bar is bullish');assert.equal(candleState.draft.exit_time,30,'multi-bar exit keeps the chronological last selected time');prepareCandleDirection('exit','long');assert.equal(candleUI.commitExitCandleSelection(candleUI.exitCandleSelectionBox(2,0)),true);assert.equal(elements.directionField.value,'short','reverse drag uses the normalized chronological selection');const dojiLastBars=[{time:10,open:10,close:8,high:11,low:7,is_complete:true},{time:20,open:9,close:9,high:10,low:8,is_complete:true}];candleState.bars=dojiLastBars;prepareCandleDirection('exit','long');const dojiLastSelection=candleUI.exitCandleSelectionBox(0,1);assert.equal(candleUI.commitExitCandleSelection(dojiLastSelection),true);assert.equal(elements.directionField.value,'short','dojis count as selected bars but do not vote');const tiedExitBars=[{time:10,open:1,close:2,high:3,low:0,is_complete:true},{time:20,open:2,close:1,high:3,low:0,is_complete:true}];candleState.bars=tiedExitBars;prepareCandleDirection('exit','long');assert.equal(candleUI.commitExitCandleSelection(candleUI.exitCandleSelectionBox(0,1)),true);assert.equal(elements.directionField.value,'long','tied bullish and bearish votes leave direction unchanged');const invalidInternalBars=[{time:10,open:1,close:2,high:3,low:0,is_complete:true},{time:20,open:' ',close:1,high:3,low:0,is_complete:true},{time:30,open:1,close:2,high:3,low:0,is_complete:true}];candleState.bars=invalidInternalBars;prepareCandleDirection('exit','short');assert.equal(candleUI.commitExitCandleSelection(candleUI.exitCandleSelectionBox(0,2)),true);assert.equal(elements.directionField.value,'short','invalid internal row leaves direction unchanged');candleState.bars=directionBars;for(const badSelection of [{...exitDirectionSelection,firstIndex:-1},{...exitDirectionSelection,firstIndex:2,lastIndex:1},{...exitDirectionSelection,lastIndex:directionBars.length},{...exitDirectionSelection,box:{...exitDirectionSelection.box,start_time:999}},{...exitDirectionSelection,box:{...exitDirectionSelection.box,end_time:999}}]){prepareCandleDirection('exit','long');assert.equal(candleUI.commitExitCandleSelection(badSelection),true,'malformed exit selection still commits annotation through existing path');assert.equal(elements.directionField.value,'long','malformed exit range leaves direction unchanged');}for(const exitGuard of [{directionManuallySelected:true},{aestheticCapture:{active:true}}]){prepareCandleDirection('exit','long');if(exitGuard.directionManuallySelected)candleState.draft.directionManuallySelected=true;if(exitGuard.aestheticCapture)candleState.aestheticCapture=exitGuard.aestheticCapture;assert.equal(candleUI.commitExitCandleSelection(exitDirectionSelection),true,'guarded exit annotation still commits');assert.equal(elements.directionField.value,'long','manual direction and aesthetic capture remain protected');candleState.aestheticCapture=null;}
const rejectedDirectionSelections=[{...directionSelection,lastIndex:3},{...directionSelection,lastIndex:4},{...directionSelection,lastIndex:1.5},{...directionSelection,box:{...directionSelection.box,end_time:10}}];for(const [label,bar] of [['doji',{time:20,open:2,close:2,is_complete:true}],['missing open',{time:20,close:3,is_complete:true}],['empty open',{time:20,open:'  ',close:3,is_complete:true}],['nonfinite close',{time:20,open:2,close:Infinity,is_complete:true}],['boolean close',{time:20,open:2,close:true,is_complete:true}],['array open',{time:20,open:[],close:3,is_complete:true}],['object close',{time:20,open:2,close:{value:3},is_complete:true}],['incomplete',{time:20,open:2,close:3,is_complete:false}]]){candleState.bars=[{time:10,open:1,close:2,high:3,low:0,is_complete:true},bar];prepareCandleDirection('entry','short');assert.equal(candleUI.commitEntryCandleSelection({...directionSelection,lastIndex:1,box:{...directionSelection.box,end_time:20}}),true,label+' selection still commits its box');assert.equal(elements.directionField.value,'short',label+' leaves direction unchanged');}candleState.bars=directionBars;for(const invalid of rejectedDirectionSelections){prepareCandleDirection('entry','short');assert.equal(candleUI.commitEntryCandleSelection(invalid),true,'selection with an invalid last-index reference still commits its existing geometry');assert.equal(elements.directionField.value,'short','invalid selection reference leaves direction unchanged');}
for(const contextGuard of [{editingId:'saved-candle-sample'},{reviewCaptureSession:{captureMode:true}},{research_object:'ma'},{manuallySelected:true}]){prepareCandleDirection('entry','short');if(contextGuard.editingId)candleState.editingId=contextGuard.editingId;if(contextGuard.reviewCaptureSession)candleState.reviewCaptureSession=contextGuard.reviewCaptureSession;if(contextGuard.research_object)candleState.strategy.research_object=contextGuard.research_object;if(contextGuard.manuallySelected)candleState.draft.directionManuallySelected=true;assert.equal(candleUI.commitEntryCandleSelection({...directionSelection,lastIndex:1,box:{...directionSelection.box,end_time:20}}),true,'guarded context still completes the candle selection');assert.equal(elements.directionField.value,'short','existing sample, review capture, non-candle strategy, and manual direction remain protected');}

restoreState();
const tightScanLabels = Array.from({ length: 3 }, (_, i) => ({ key: `stage-${i}`, tag: String(i + 1), title: `阶段 ${i + 1}`, anchorX: 160, anchorY: 90 }));
const signalReserve = [{ x: 145, y: 20, width: 160, height: 26 }];
const tightPlaced = scanUI.layoutScanLabels(tightScanLabels, 320, 180, signalReserve);
assert.equal(tightPlaced.length, 3, 'three overlapping scan stages each receive a badge');
assert.deepEqual(JSON.parse(JSON.stringify(scanUI.layoutScanLabels(tightScanLabels, 320, 180, signalReserve))), JSON.parse(JSON.stringify(tightPlaced)), 'scan label placement is deterministic');
for (let i = 0; i < tightPlaced.length; i++) {
  const a = tightPlaced[i];
  assert.ok(a.x >= 4 && a.y >= 4 && a.x + a.width <= 316 && a.y + a.height <= 176, 'scan badges remain inside viewport');
  assert.ok(!signalReserve.some(b => a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y), 'scan badges avoid reserved signal text');
  for (let j = i + 1; j < tightPlaced.length; j++) {
    const b = tightPlaced[j];
    assert.ok(!(a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y), 'scan badges do not overlap');
  }
}
const edgeLabels = [
  { key: 'left', tag: '1', title: 'left', anchorX: 0, anchorY: 40 },
  { key: 'right', tag: '2', title: 'right', anchorX: 320, anchorY: 60 },
  { key: 'top', tag: '3', title: 'top', anchorX: 100, anchorY: 1 },
  { key: 'bottom', tag: '4', title: 'bottom', anchorX: 220, anchorY: 179 }
];
const edgePlaced = scanUI.layoutScanLabels(edgeLabels, 320, 180);
assert.equal(edgePlaced.length, 4, 'labels near all viewport edges are placed');
for (const item of edgePlaced) assert.ok(item.x >= 4 && item.y >= 4 && item.x + item.width <= 316 && item.y + item.height <= 176, 'edge label stays within viewport');
const manyStages = Array.from({ length: 16 }, (_, i) => ({ key: `many-${i}`, tag: String(i + 1), title: `过程阶段 ${i + 1}`, anchorX: 300, anchorY: 200 }));
const manyPlaced = scanUI.layoutScanLabels(manyStages, 640, 460);
assert.equal(manyPlaced.length, 16, 'sixteen overlapping stages remain legible as separate badges');
for (let i = 0; i < manyPlaced.length; i++) for (let j = i + 1; j < manyPlaced.length; j++) {
  const a = manyPlaced[i], b = manyPlaced[j];
  assert.ok(!(a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y), 'sixteen-stage badge layout has no collisions');
}
const dedupedScan = scanUI.scanMatchBoxItems({
  overall_range: { start_time: 1, end_time: 10, low: 0, high: 10 },
  context: { start_time: 1, end_time: 10, low: 0, high: 10 },
  process_stages: [
    { id: 'p1', name: '<img src=x>', box: { start_time: 2, end_time: 5, low: 1, high: 8 } },
    { id: 'p2', name: '第二阶段', box: { start_time: 2, end_time: 5, low: 1, high: 8 } },
    { id: 'p3', name: '第三阶段', box: { start_time: 6, end_time: 9, low: 2, high: 9 } }
  ]
}, false);
assert.equal(dedupedScan.filter(x => x.key === 'scan_process_overall').length, 1, 'same-geometry context does not duplicate overall label');
assert.deepEqual(JSON.parse(JSON.stringify(dedupedScan.filter(x => x.kind === 'stage').map(x => x.number))), [1, 2, 3], 'stage numbering follows source order');
assert.match(scanUI.scanLegendMarkup(dedupedScan), /&lt;img src=x&gt;/, 'legend escapes stage names as HTML text');
assert.doesNotMatch(scanUI.scanLegendMarkup(dedupedScan), /<img src=x>/, 'legend never interprets names as markup');
const layoutUI = context.window.__layoutSplitterTest;
assert.equal(layoutUI.applySidebarWidth(20, true), 180, 'sidebar clamps to minimum');
assert.equal(context.window.localStorage.getItem('research:sidebar-width'), '180', 'sidebar width persists');
assert.equal(layoutUI.applySidebarWidth(900, true), 600, 'sidebar clamps to maximum');
assert.equal(layoutUI.splitterLimits().max, 330, 'right splitter reserves current sidebar width');
layoutUI.applySidebarWidth(226, true);
const sidebarHandle = elements.sidebarSplitter;
const fireSidebar = (type, extra = {}) => { for (const handler of sidebarHandle._listeners[type] || []) handler({ pointerId: 7, button: 0, isPrimary: true, clientX: 226, preventDefault() {}, stopPropagation() {}, ...extra }); };
fireSidebar('pointerdown');
assert.ok(layoutUI.getState().sidebarSplitterDrag, 'drag marks the layout busy');
fireSidebar('pointermove', { clientX: 400 });
assert.equal(layoutUI.currentSidebarWidth(), 400, 'pointer moves the sidebar boundary');
fireSidebar('pointercancel');
assert.equal(layoutUI.currentSidebarWidth(), 226, 'cancel restores the prior width');
assert.equal(layoutUI.getState().sidebarSplitterDrag, null);
fireSidebar('keydown', { key: 'End' });
assert.equal(layoutUI.currentSidebarWidth(), 600, 'End selects maximum width');
fireSidebar('keydown', { key: 'Home' });
assert.equal(layoutUI.currentSidebarWidth(), 180, 'Home selects minimum width');
fireSidebar('dblclick');
assert.equal(layoutUI.currentSidebarWidth(), 226, 'double click restores default');
assert.equal(context.window.localStorage.getItem('research:sidebar-width'), null, 'double click clears the saved preference');
const layoutBounds = layoutUI.splitterLimits();
assert.equal(layoutBounds.min, 340, 'base splitter minimum comes from the CSS research minimum');
assert.equal(layoutBounds.max, 704, 'maximum preserves the market minimum and uses the actual contracts and splitter widths');
const availableSplitterBounds = layoutUI.splitterBounds();
assert.equal(availableSplitterBounds.layout.clientWidth, 1500);
assert.equal(availableSplitterBounds.min, 340);
assert.equal(availableSplitterBounds.max, 704, 'available width produces a draggable range');
assert.equal(layoutUI.applySplitterWidth(1000), 704, 'a stale saved width is clamped to the current maximum');
assert.equal(elements.layoutSplitter.attributes['aria-valuenow'], '704');
layoutUI.getState().strategyResearchOpen = false;
splitterStyle['--research-min-width'] = '250px';
assert.equal(layoutUI.splitterBounds().min, 250, 'collapsed research uses its CSS minimum');
layoutUI.getState().strategyResearchOpen = true;
splitterStyle['--research-min-width'] = '520px';
splitterLayout.clientWidth = 1330;
assert.ok(layoutUI.splitterBounds(), 'the calculated layout minimum still leaves a nonzero range at its narrow edge');
splitterLayout.clientWidth = 1300;
assert.equal(layoutUI.splitterBounds(), null, 'divider is disabled when the research minimum cannot fit');
layoutUI.syncLayoutSplitter();
assert.equal(elements.layoutSplitter.attributes['aria-disabled'], 'true', 'separator announces when its range is unavailable');
splitterLayout.clientWidth = 1500;

assert.equal(n(null), null);
assert.equal(n(''), null);
assert.equal(n('  '), null);
assert.equal(n('12.5'), 12.5);
for (const value of [1, '1', ' 2 ', true, 'true', 'YES']) assert.equal(isPositiveGap(value), true);
assert.equal(isPositiveGap(0), false);
assert.equal(isPositiveGap('no'), false);

const rows = [
  { time: 1, close: 1 }, { time: 2, close: 2 }, { time: 3, close: 3 },
  { time: 4, close: null }, { time: 5, close: 10 }, { time: 6, close: 11 },
  { time: 7, close: 12, gap_before: 'yes' }, { time: 8, close: 13 }, { time: 9, close: 14 }
];
assert.deepEqual(Array.from(sma(rows, 3), x => x.value ?? null), [null, null, 2, null, null, null, null, null, 13]);
assert.deepEqual(Array.from(sma([{time: 1, close: 1}, {time: 2, close: 2, is_complete: false}, {time: 3, close: 3}, {time: 4, close: 4}, {time: 5, close: 5}], 3), x => x.value ?? null), [null, null, null, null, 4]);
assert.equal(JSON.stringify(MAS.map(x => x.width)), '[2,2,2,2,2,2,2,2,2,2,2]');
assert.equal(MAS.find(x => x.period === 120)?.color, '#D2D2F4');
assert.equal(MAS.find(x => x.period === 168)?.color, '#5252EA');
const appState = context.window.__sampleFocusTest.getState();
appState.strategy = { id: 'STR-V2-TEST', purpose: 'entry' };
appState.contract = { id: 'wind:AAA' };
appState.timeframe = '1d';
appState.datasetId = 'D-1';
appState.bars = [{ time: 1, open: 10, high: 11, low: 9, close: 10, is_complete: true }];
appState.samples = [{ id: 'S-OLD', category: 'positive' }];
appState.editingId = 'S-OLD';
elements.outcomeField.value = 'failure';
const revisedSamplePayload = context.window.ResearchUI.serializePayload();
assert.equal(revisedSamplePayload.category, 'positive', 'editing does not overwrite the legacy category field');
assert.equal(revisedSamplePayload.outcome, 'failure', 'the user outcome is sent independently from legacy category');
appState.editingId = null;
const newSamplePayload = context.window.ResearchUI.serializePayload();
assert.equal(newSamplePayload.category, 'pending', 'new samples retain the required legacy category placeholder');
assert.equal(newSamplePayload.outcome, 'failure', 'new sample outcome remains independent');
assert.equal(groupKey({ symbol: 'P2701.DCE' }), 'P.DCE');
assert.equal(groupKey({ symbol: 'OILUSD' }), 'OILUSD');
assert.equal(groupKey({ id: 'mt4:OILUSD' }), 'OILUSD');
assert.equal(chartTimeToSeconds(null), null);
const chartWallTimeToSeconds = context.window.ResearchUI.chartWallTimeToSeconds;
const originalTZ = process.env.TZ;
process.env.TZ = 'Asia/Shanghai';
assert.equal(chartWallTimeToSeconds('2025-03-14T11:15'), 1741950900, 'datetime-local uses chart wall-clock UTC components, not Shanghai local offset');
process.env.TZ = 'America/Los_Angeles';
assert.equal(chartWallTimeToSeconds('2025-03-14T11:15'), 1741950900, 'datetime-local parsing is independent of host timezone');
if (originalTZ == null) delete process.env.TZ; else process.env.TZ = originalTZ;
assert.equal(chartTimeToSeconds({ year: 2026, month: 9, day: 15 }), Date.UTC(2026, 8, 15) / 1000);
assert.equal(JSON.stringify(normalizeLine({ start_time: 10, end_time: 20, price: 123.4, note: 'stop' })), JSON.stringify({ start_time: 10, end_time: 20, price: 123.4, price_source: 'manual', note: 'stop' }));
assert.equal(JSON.stringify(normalizeLine({ start_time: 10, end_time: 20, price: 123.4, price_source: 'low', reference_time: 10 })), JSON.stringify({ start_time: 10, end_time: 20, price: 123.4, price_source: 'low', reference_time: 10 }));
assert.equal(normalizeLine({ start_time: 10, end_time: 20, low: 123.4 }), null);
const carriedRange = chartVisibleRange({ from: 1000, to: 1900 }, [{ time: 0 }, { time: 900 }, { time: 1200 }, { time: 1800 }, { time: 2100 }]);
assert.equal(carriedRange.from, 1000); assert.equal(carriedRange.to, 1900);
const narrowRange = chartVisibleRange({ from: 100, to: 100 }, [{ time: 0 }, { time: 300 }, { time: 600 }]);
assert.equal(narrowRange.from, 0); assert.equal(narrowRange.to, 600);
const focusBars=Array.from({length:8048},(_,i)=>({time:Date.UTC(2026,1,12)/1000-(771-i)*21600,open:1,high:2,low:0,close:1}));
const focusSample={context:null,entry_ma:{start_time:Date.UTC(2025,11,17)/1000,end_time:Date.UTC(2026,0,5)/1000,low:0,high:2},entry_stop_loss:{start_time:Date.UTC(2026,0,20)/1000,end_time:Date.UTC(2026,0,26)/1000,reference_time:Date.UTC(2026,0,26)/1000,price:1},entry_time:Date.UTC(2025,11,18)/1000,decision_time:Date.UTC(2025,11,18)/1000};
const sampleFocus=context.window.ResearchUI.sampleFocusRange(focusSample,focusBars,'entry');
assert.ok(sampleFocus.from<=focusSample.entry_ma.start_time,'no-context sample focus begins before the first annotation');
assert.ok(sampleFocus.to>=focusSample.entry_stop_loss.end_time,'no-context sample focus includes the stop-loss endpoint');
assert.ok(sampleFocus.from<focusBars[focusBars.length-150].time,'no-context sample focus moves away from the default latest 150 bars');
assert.deepEqual(JSON.parse(JSON.stringify(context.window.ResearchUI.sampleFocusRange({...focusSample,context:{start_time:focusBars[400].time,end_time:focusBars[420].time,low:0,high:2}},focusBars,'entry'))),{from:focusBars[400].time,to:focusBars[420].time},'valid context remains the preferred focus');
const savedFocusRange=context.window.ResearchUI.sampleFocusLogicalRange({context:{start_time:focusBars[400].time,end_time:focusBars[420].time,low:0,high:2}},focusBars,48,'entry');assert.equal(savedFocusRange.to-savedFocusRange.from,48,'saved sample navigation preserves the prior visible bar count');assert.equal((savedFocusRange.from+savedFocusRange.to)/2,410,'saved sample navigation centers on annotation anchors, not padded chart edges');
const exitFocus=context.window.ResearchUI.sampleFocusLogicalRange({exit_review:{judgment_time:focusBars[30].time}},focusBars,100,'exit');assert.equal((exitFocus.from+exitFocus.to)/2,30,'exit judgment-only sample focuses on its actual candle');assert.equal(exitFocus.to-exitFocus.from,100);
const edgeFocus=context.window.ResearchUI.sampleFocusLogicalRange({entry_time:focusBars[0].time},focusBars,20,'entry');assert.equal(edgeFocus.from,-10,'short or edge samples keep the full viewport width and allow blank space before the first bar');assert.equal(edgeFocus.to,10);
const judgmentFocus=context.window.ResearchUI.sampleFocusLogicalRange({main_judgment_time:focusBars[99].time},focusBars,20,'entry');assert.equal((judgmentFocus.from+judgmentFocus.to)/2,99,'a judgment-only sample focuses its actual judgment bar');
const densityState=context.window.__sampleFocusTest.getState(),previousDensityChart=densityState.chart;densityState.chart={timeScale:()=>({options:()=>({barSpacing:6.25}),getVisibleLogicalRange:()=>({from:4,to:52}),width:()=>800})};assert.deepEqual(JSON.parse(JSON.stringify(context.window.ResearchUI.captureChartDensity())),{barSpacing:6.25,logicalSpan:48},'viewport capture records pixels per bar and current logical span');densityState.chart=previousDensityChart;
assert.ok(context.window.ResearchUI.sampleFocusRange({overall_range:{start_time:focusBars[210].time,end_time:focusBars[240].time,low:0,high:2},stages:[]},focusBars,'evolution').from<=focusBars[210].time,'valid evolution overall range remains the preferred focus');
const snapRow = { open: 11, high: 14, low: 8, close: 12, is_complete: true };
const pixelForPrice = price => ({ 11: 20, 14: 10, 8: 30, 12: 40 })[price];
assert.deepEqual(JSON.parse(JSON.stringify(stopLossPrice(snapRow, 'auto', 10.2, pixelForPrice))), { price: 14, price_source: 'high' });
assert.deepEqual(JSON.parse(JSON.stringify(stopLossPrice(snapRow, 'auto', 20, pixelForPrice))), { price: 11, price_source: 'open' });
assert.deepEqual(JSON.parse(JSON.stringify(stopLossPrice(snapRow, 'auto', 30, pixelForPrice))), { price: 8, price_source: 'low' });
assert.deepEqual(JSON.parse(JSON.stringify(stopLossPrice(snapRow, 'auto', 40, pixelForPrice))), { price: 12, price_source: 'close' });
assert.equal(stopLossPrice({ ...snapRow, is_complete: false }, 'auto', 20, pixelForPrice), null, 'incomplete reference candles cannot snap');
const savedBars=appState.bars,savedChart=appState.chart;
appState.bars=[{time:1,is_complete:true},{time:2,is_complete:true},{time:3,is_complete:false}];
appState.chart={timeScale:()=>({coordinateToTime:()=>3,getVisibleRange:()=>({from:1,to:3})})};
assert.equal(context.window.ResearchUI.nearestCompletedBarAtX(300).time,2,'stop endpoint snaps to the nearest completed candle when the latest candle is incomplete');
assert.equal(context.window.ResearchUI.visibleLastBar().time,2,'default visible stop endpoint excludes an incomplete final candle');
appState.bars=savedBars;appState.chart=savedChart;
assert.equal(emptyDraft().entry_stop_loss_snap_mode, 'auto');
assert.equal(sampleToDraft({ entry_stop_loss: { start_time: 1, end_time: 2, price: 8, price_source: 'low', reference_time: 1 } }).entry_stop_loss_snap_mode, 'auto', 'editing an old line does not lock the next line to its old low source');
const legacyHiddenFrames=sampleToDraft({context:{start_time:10,end_time:20,low:1,high:3},entry_ma:{start_time:12,end_time:18,low:1.5,high:2.5}});
assert.deepEqual(JSON.parse(JSON.stringify(legacyHiddenFrames.context)),{start_time:10,end_time:20,low:1,high:3,note:''},'historical context frame remains available to the sample reader after its chart overlay is hidden');
assert.deepEqual(JSON.parse(JSON.stringify(legacyHiddenFrames.entry_ma)),{start_time:12,end_time:18,low:1.5,high:2.5},'historical entry MA frame remains available to the sample reader after its chart overlay is hidden');
assert.equal(canSaveDraft({ context: { start_time: 1, end_time: 1, low: 1, high: 2 } }), false, 'background-only annotation is not a research sample');
assert.equal(canSaveDraft({ entry_time: 1 }), true, 'an entry point can stand alone without context');
const semanticDraft=sampleToDraft({main_judgment_time:20,entry_time:10,decision_time:15,confirmation_time:18,ma_segments:[{id:'old-ma',period:5,start_time:1,end_time:2,note:'old'},{id:'trend-ma',period:5,start_time:1,end_time:10,semantic_role:'trend_context'},{id:'pullback-ma',period:5,start_time:11,end_time:20,semantic_role:'pullback_end_evidence'}]});
assert.equal(semanticDraft.entry_time,10,'main judgment remains independent of entry_time');
assert.equal(semanticDraft.main_judgment_time,20,'main judgment time round-trips independently');
assert.deepEqual(semanticDraft.ma_segments.map(x=>x.semantic_role),['unclassified','trend_context','pullback_end_evidence'],'legacy MA segments reopen as unclassified and current roles persist');
assert.equal(canSaveDraft({main_judgment_time:20}),true,'a judgment point alone can be saved while semantic details remain incomplete');
appState.bars=[{time:10,is_complete:true},{time:20,is_complete:true},{time:30,is_complete:true}];appState.draft={...emptyDraft(),main_judgment_time:20};
assert.equal(context.window.ResearchUI.mainJudgmentAllowsSegment({semantic_role:'trend_context',end_time:20}),true,'classified segment may end on the judgment bar');
assert.equal(context.window.ResearchUI.mainJudgmentAllowsSegment({semantic_role:'pullback_end_evidence',end_time:30}),true,'classified segment may extend after the judgment bar to record later MA movement');
assert.equal(context.window.ResearchUI.mainJudgmentAllowsSegment({semantic_role:'unclassified',end_time:30}),true,'unclassified history is not forced into entry semantics');
appState.draft={...emptyDraft(),main_judgment_time:null};
assert.equal(context.window.ResearchUI.mainJudgmentAllowsSegment({semantic_role:'pullback_end_evidence',end_time:30}),true,'classified annotations remain savable while the judgment point is pending');
appState.strategy={id:'STR-V2-TEST',purpose:'entry',research_object:'ma'};appState.rightPane='current';appState.contract={id:'wind:AAA'};appState.timeframe='1d';appState.datasetId='D-1';appState.draft=semanticDraft;
const semanticPayload=context.window.ResearchUI.serializePayload();
assert.equal(semanticPayload.main_judgment_time,20,'main judgment time is serialized as its own field');
assert.deepEqual(semanticPayload.ma_segments.map(x=>x.semantic_role),['unclassified','trend_context','pullback_end_evidence'],'every MA segment role is included in the payload');
assert.equal(JSON.stringify(sampleToDraft({ id: 'OLD-SAMPLE' }).add_position_points), '[]', 'legacy samples without additional-position fields normalize to empty arrays');
assert.equal(JSON.stringify(sampleToDraft({ id: 'OLD-SAMPLE' }).add_position_stop_losses), '[]', 'legacy samples without additional stop fields normalize to empty arrays');
assert.equal(Object.hasOwn(sampleToDraft({add_position_points:[{id:'legacy-p',time:1,price:2}]}).add_position_points[0],'annotation_role'),false,'legacy point without a role keeps its original semantics');
const longSupplement=context.window.ResearchUI.buildSupplementalEntryAnnotations({time:300,is_complete:true,open:10,high:12,low:8,close:11},'long',{price:11,price_source:'close'},330);
const shortSupplement=context.window.ResearchUI.buildSupplementalEntryAnnotations({time:300,is_complete:true,open:10,high:12,low:8,close:11},'short',{price:10,price_source:'open'},330);
assert.equal(longSupplement.point.annotation_role,'supplemental_entry');
assert.equal(longSupplement.stop.source,'auto');
assert.equal(longSupplement.stop.point_id,longSupplement.point.id);
assert.equal(longSupplement.stop.price_source,'low');
assert.equal(longSupplement.stop.price,8);
assert.equal(shortSupplement.stop.price_source,'high');
assert.equal(shortSupplement.stop.price,12);
assert.equal(context.window.ResearchUI.buildSupplementalEntryAnnotations({time:300,is_complete:false,open:10,high:12,low:8,close:11},'long',{price:11,price_source:'close'}),null,'incomplete candles cannot anchor a supplemental entry');
const multiAddDraft=sampleToDraft({add_position_points:[{id:'ap-1',time:110,price:12,price_source:'high',reference_time:110,note:'首加仓'},{id:'ap-2',time:120,price:11,price_source:'open',reference_time:120,note:'二次加仓'}],add_position_stop_losses:[{id:'as-1',start_time:110,end_time:130,price:10,price_source:'low',reference_time:110,note:'第一段保护'},{id:'as-2',start_time:120,end_time:140,price:9,price_source:'manual',reference_time:120,note:'第二段保护'}]});
assert.equal(canSaveDraft(multiAddDraft), true, 'additional position annotations can independently satisfy the save requirement');
assert.deepEqual(Array.from(multiAddDraft.add_position_points,x=>x.id),['ap-1','ap-2'],'multiple add-position points retain stable IDs');
assert.deepEqual(Array.from(multiAddDraft.add_position_stop_losses,x=>x.id),['as-1','as-2'],'multiple add-position stops retain stable IDs');
const previousDraft=appState.draft;appState.draft=multiAddDraft;appState.strategy={id:'STR-V2-TEST',purpose:'entry'};appState.contract={id:'wind:AAA'};
let multiPayload=context.window.ResearchUI.serializePayload();
assert.deepEqual(JSON.parse(JSON.stringify(multiPayload.add_position_points)),JSON.parse(JSON.stringify(multiAddDraft.add_position_points)),'schema v2 payload preserves all point IDs, OHLC anchors, and notes');
assert.deepEqual(JSON.parse(JSON.stringify(multiPayload.add_position_stop_losses)),JSON.parse(JSON.stringify(multiAddDraft.add_position_stop_losses)),'schema v2 payload preserves all stop IDs and notes');
const dynamicAnnotations=context.window.ResearchUI.interactiveAnnotationKeys();
assert.ok(dynamicAnnotations.includes('add-position:ap-1')&&dynamicAnnotations.includes('add-position:ap-2')&&dynamicAnnotations.includes('add-stop:as-1')&&dynamicAnnotations.includes('add-stop:as-2'),'added annotations join the existing selector/comment/delete route');
context.window.ResearchUI.setBoxNote('add-position:ap-1','备注已编辑');
assert.equal(context.window.ResearchUI.getBoxNote('add-position:ap-1'),'备注已编辑','dynamic-key annotation notes update the selected object');
multiPayload=context.window.ResearchUI.serializePayload();
assert.equal(multiPayload.add_position_points[0].note,'备注已编辑','edited point notes roundtrip into the payload');
assert.ok(context.window.ResearchUI.sampleFocusRange({add_position_points:[{time:focusBars[225].time}],add_position_stop_losses:[{start_time:focusBars[230].time,end_time:focusBars[235].time,reference_time:focusBars[230].time}]},focusBars,'entry').from<=focusBars[225].time,'sample focus range includes additional position annotations');
const contextWithOutsideAdd={context:{start_time:focusBars[400].time,end_time:focusBars[420].time,low:0,high:2},add_position_points:[{id:'outside-context',time:focusBars[210].time}]};
const expandedContextFocus=context.window.ResearchUI.sampleFocusRange(contextWithOutsideAdd,focusBars,'entry');
assert.ok(expandedContextFocus.from<=focusBars[210].time&&expandedContextFocus.to>=focusBars[420].time,'preserved context expands to show additional annotations anchored outside it');
appState.draft=previousDraft;

const { displaySma } = context.window.ResearchUI;
const displayRows=[{time:1,close:10},{time:2,close:20},{time:3,close:30,is_complete:false},{time:4,close:40,gap_before:true},{time:5,close:null},{time:6,close:50}];
const originalRows=JSON.stringify(displayRows);
assert.deepEqual(Array.from(displaySma(displayRows,3),x=>x.value??null),[null,null,20,30,null,40]);
assert.equal(JSON.stringify(displayRows),originalRows);
assert.deepEqual(Array.from(sma(displayRows,3),x=>x.value??null),[null,null,null,null,null,null]);
(async () => {
strategyState.strategies=[{id:'A',name:'Alpha long name',sample_count:2},{id:'B',name:'Beta',sample_count:5},{id:'C',name:'Gamma',sample_count:5},{id:'D',name:'Delta',sample_count:1},{id:'EMPTY',name:'Empty',sample_count:0}];
strategyState.strategy={id:'C'};strategyFolderUI.renderStrategies();
const topShortcutMarkup=elements.topStrategyShortcuts.innerHTML;
assert.deepEqual([...topShortcutMarkup.matchAll(/data-top-strategy=\"([^\"]+)\"/g)].map(match=>match[1]),['B','C','A','D','EMPTY'],'top shortcuts rank stably and include new zero-sample strategies');
assert.match(topShortcutMarkup,/class=\"top-strategy-shortcut active\" data-top-strategy=\"C\"[^>]*aria-pressed=\"true\"/,'the active strategy is visibly marked and exposed accessibly');
assert.match(topShortcutMarkup,/title=\"⌥3 \/ ⌘3 · Alpha long name · 2个样本\"/,'first four candidate shortcuts expose Cmd hints in their tooltip');assert.match(topShortcutMarkup,/aria-keyshortcuts=\"Alt[+]1 Meta[+]1\"/,'first shortcut exposes its keyboard equivalent accessibly');
assert.match(topShortcutMarkup,/<small>5<\/small>/,'shortcut shows each strategy sample count');
const topSeqBefore=strategyState.strategySelectSeq;assert.equal(await strategyFolderUI.selectTopStrategy('C'),false,'calling the selector without the activation option is a no-op for the active strategy');assert.equal(strategyState.strategySelectSeq,topSeqBefore,'raw selector no-op does not start a selection');
strategyState.dirty=true;context.window.confirm=()=>false;assert.equal(await strategyFolderUI.selectTopStrategy('B'),false,'shortcut switching uses the existing dirty-draft confirmation');assert.equal(strategyState.strategy.id,'C','declined shortcut switching preserves the active strategy');assert.equal(strategyState.strategySelectSeq,topSeqBefore,'declined shortcut switching does not start a selection');strategyState.dirty=false;context.window.confirm=()=>true;
strategyState.strategies=[{id:'EMPTY',name:'Empty',sample_count:0}];strategyFolderUI.renderStrategies();assert.match(elements.topStrategyShortcuts.innerHTML,/data-top-strategy="EMPTY"/,'zero-sample strategies remain accessible');strategyState.strategies=Array.from({length:8},(_,i)=>({id:'TOP'+i,name:'Strategy '+i,sample_count:8-i}));strategyFolderUI.renderStrategies();assert.equal((elements.topStrategyShortcuts.innerHTML.match(/data-top-strategy=/g)||[]).length,6,'shortcut list is capped at six');
const shortcutUI=context.window.ResearchUI,shortcutState=strategyState,shortcutHost=elements.topStrategyShortcuts;shortcutState.strategy={id:'TOP1'};shortcutState.dirty=false;shortcutState.reviewCaptureSession=null;shortcutState.chartInteractionDrag=null;shortcutState.maBrushDrag=null;shortcutState.stopLossDrag=null;shortcutState.captureSubmitting=false;shortcutState.captureSwitching=false;shortcutState.strategySelectionInFlight=false;shortcutState.loadingSampleId=null;shortcutState.sampleSaveInFlight=null;shortcutState.savedEditInFlight=false;shortcutState.savedEditCommitting=false;shortcutState.strategyDeletionInFlight=false;shortcutState.sampleDeleteInFlight=false;shortcutState.feedbackSaveInFlight=null;shortcutState.loadingMatchId=null;shortcutState.savedInPlaceEditSeq=0;shortcutState.scanRequestSeq=0;shortcutState.activeRun=null;shortcutState.strategyDeletionInFlight=false;shortcutState.sampleDeleteInFlight=false;shortcutState.feedbackSaveInFlight=null;shortcutState.loadingMatchId=null;shortcutState.layoutSplitterDrag=null;shortcutState.strategySplitterDrag=null;shortcutState.layoutSplitterDrag=null;shortcutState.strategySplitterDrag=null;const shortcutButtons=['TOP0','TOP1','TOP2','TOP3','TOP4'].map((id,index)=>({dataset:{topStrategy:id},hidden:false,disabled:false,parentElement:shortcutHost,getClientRects(){return this.hidden?[]:[{width:this.width??96,height:this.height??28}]},click(){this.clickCount=(this.clickCount||0)+1;}}));shortcutHost.querySelectorAll=()=>shortcutButtons;const cmdKey=(key='1',extra={})=>({key,metaKey:true,prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});let cmd=cmdKey('2');assert.equal(shortcutUI.handleTopStrategyShortcut(cmd),true,'Cmd+2 selects the second rendered visible strategy');assert.equal(cmd.prevented,true,'keyboard shortcut is consumed');assert.equal(cmd.prevented,true);shortcutButtons[0].width=0;cmd=cmdKey('1');assert.equal(shortcutUI.handleTopStrategyShortcut(cmd),true,'zero-area candidates are excluded from the visible order');assert.equal(cmd.prevented,true,'visible candidate after a zero-area button still consumes Cmd+1');shortcutButtons[0].width=96;shortcutButtons[0].hidden=true;shortcutButtons[2].hidden=true;cmd=cmdKey('2');assert.equal(shortcutUI.handleTopStrategyShortcut(cmd),true,'hidden first and middle buttons are skipped in visible DOM order');assert.equal(cmd.prevented,true,'visible-order candidate is handled');const fourVisible=[shortcutButtons[1],shortcutButtons[3],shortcutButtons[4]];shortcutHost.querySelectorAll=()=>fourVisible;cmd=cmdKey('4');assert.equal(shortcutUI.handleTopStrategyShortcut(cmd),false,'missing fourth visible target leaves Cmd+4 untouched');assert.equal(cmd.prevented,false);shortcutHost.querySelectorAll=()=>shortcutButtons;shortcutButtons[0].hidden=false;shortcutButtons[2].hidden=false;shortcutState.strategy={id:'TOP0'};shortcutState.draft={...context.window.ResearchUI.emptyDraft(),context:{start_time:1,end_time:2,low:3,high:4}};const sameDraft=shortcutState.draft;toolButtons[0].hidden=false;toolButtons[0].disabled=false;cmd=cmdKey('1');shortcutState.strategySelectionInFlight=false;shortcutState.scanRequestSeq=0;assert.equal(shortcutUI.handleTopStrategyShortcut(cmd),true,'active strategy shortcut is consumed to avoid native browser tab switching');assert.equal(cmd.prevented,true);await Promise.resolve();assert.equal(toolButtons[0].clickCount,1,'same-strategy keyboard shortcut activates the first visible drawing tool');assert.equal(shortcutState.draft,sameDraft,'same-strategy shortcut preserves the current draft');toolButtons[0].hidden=true;assert.equal(await strategyFolderUI.selectTopStrategy('TOP0',{activateFirstTool:true}),false,'hidden drawing tools are not activated');toolButtons[0].hidden=false;toolButtons[0].disabled=true;assert.equal(await strategyFolderUI.selectTopStrategy('TOP0',{activateFirstTool:true}),false,'disabled drawing tools are not activated');toolButtons[0].disabled=false;
// Exercise the registered delegated click handler with a child of the shortcut button.
const delegatedClick=shortcutHost._listeners.click[0];
const mouseClick=id=>delegatedClick({target:{closest(selector){assert.equal(selector,'[data-top-strategy]');return {dataset:{topStrategy:id}};}}});
const mouseDraft=shortcutState.draft, mouseClicksBefore=toolButtons[0].clickCount;
mouseClick('TOP0');
assert.equal(toolButtons[0].clickCount,mouseClicksBefore+1,'clicking a child of the current shortcut activates its first visible drawing tool');
assert.equal(shortcutState.draft,mouseDraft,'clicking the current shortcut preserves the draft');
const originalMouseFetch=context.fetch;
let resolveMouseFetch;
context.fetch=(url)=>String(url)==='/api/strategies/TOP1'?new Promise(resolve=>{resolveMouseFetch=resolve;}):Promise.resolve({ok:true,json:async()=>({})});
try {
  const countsBeforeSwitch=toolButtons.map(button=>button.clickCount||0);
  const beforeSwitch=countsBeforeSwitch.reduce((sum,count)=>sum+count,0);
  mouseClick('TOP1');
  assert.equal(toolButtons.reduce((sum,button)=>sum+(button.clickCount||0),0),beforeSwitch,'mouse selection waits for the new strategy before activating a tool');
  assert.equal(typeof resolveMouseFetch,'function','mouse click starts the strategy request');
  resolveMouseFetch({ok:true,json:async()=>({strategy:{id:'TOP1',purpose:'entry',research_object:'ma'},samples:[]})});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(shortcutState.strategy.id,'TOP1','mouse selection finishes for the requested strategy');
  const firstVisible=toolButtons.findIndex(button=>!button.hidden&&!button.disabled&&button.getClientRects().length);
  assert.ok(firstVisible>=0,'the loaded strategy exposes a drawing tool');
  assert.deepEqual(toolButtons.map((button,index)=>(button.clickCount||0)-countsBeforeSwitch[index]),toolButtons.map((_,index)=>index===firstVisible?1:0),'mouse selection activates only the first visible tool after the strategy finishes loading');
} finally { context.fetch=originalMouseFetch; }
shortcutState.strategy={id:'TOP0'};
const shortcutFunctions=appSource.split('\n'),functionLine=name=>shortcutFunctions.find(line=>line.startsWith('function '+name+'(')||line.startsWith('async function '+name+'('));
const isolatedSource=[functionLine('strategyShortcutBusy'),functionLine('activateFirstVisibleDrawingTool'),functionLine('selectTopStrategy')].join('\n');
assert.ok(isolatedSource.includes('async function selectTopStrategy'),'async strategy selection function is available for isolated branch tests');
const makeIsolatedSelector=()=>{const state={strategy:{id:'OLD'},strategySelectSeq:0,strategySelectionInFlight:false,busy:false},buttons=[],pending=new Map();const sandbox={state,buttons,pending,candleShortcutBusy:()=>false,strategyShortcutBusy:()=>state.busy,topStrategyShortcutIsVisible:b=>Boolean(b&&!b.hidden&&!b.disabled),document:{querySelectorAll:()=>buttons},selectStrategy(id){const seq=++state.strategySelectSeq;state.strategySelectionInFlight=true;return new Promise(resolve=>pending.set(id,{seq,resolve(ok){if(seq===state.strategySelectSeq){if(ok)state.strategy={id};state.strategySelectionInFlight=false;resolve(ok);}else resolve(false);}}));}};vm.runInNewContext(isolatedSource,sandbox);return sandbox;};
for(const [mode,kind] of [['ma-brush','MA'],['entry-candles','candle']]){const selector=makeIsolatedSelector(),button={dataset:{mode},hidden:false,disabled:false,click(){this.clickCount=(this.clickCount||0)+1;}};selector.buttons.push(button);const pending=selector.selectTopStrategy('TARGET',{activateFirstTool:true});assert.equal(button.clickCount||0,0,kind+' tool waits for strategy selection');selector.pending.get('TARGET').resolve(true);assert.equal(await pending,true,kind+' strategy selection succeeds');assert.equal(button.clickCount,1,kind+' tool activates after the awaited selection');}
{const selector=makeIsolatedSelector(),trend={dataset:{brushRole:'trend_context'},hidden:false,disabled:false,click(){this.clickCount=(this.clickCount||0)+1;}},hidden={dataset:{mode:'entry_ma'},hidden:true,disabled:false,click(){this.clickCount=(this.clickCount||0)+1;}};selector.buttons.push(hidden,trend);const pending=selector.selectTopStrategy('TARGET',{activateFirstTool:true});selector.pending.get('TARGET').resolve(true);assert.equal(await pending,true,'semantic-brush strategy switch succeeds');assert.equal(trend.clickCount,1,'visible semantic brush is eligible as the first drawing control');}
{const selector=makeIsolatedSelector(),button={hidden:false,disabled:false,click(){this.clickCount=(this.clickCount||0)+1;}};selector.buttons.push(button);const pending=selector.selectTopStrategy('TARGET');selector.pending.get('TARGET').resolve(true);assert.equal(await pending,true,'raw selector without the option succeeds');assert.equal(button.clickCount||0,0,'raw selector without the option does not auto-activate a drawing tool');}
{const selector=makeIsolatedSelector(),button={hidden:false,disabled:false,click(){this.clickCount=(this.clickCount||0)+1;}};selector.buttons.push(button);const cancelled=selector.selectTopStrategy('TARGET',{activateFirstTool:true});selector.pending.get('TARGET').resolve(false);assert.equal(await cancelled,false,'declined strategy selection reports false');assert.equal(button.clickCount||0,0,'declined strategy selection does not activate a drawing tool');}
{const selector=makeIsolatedSelector(),button={hidden:false,disabled:false,click(){this.clickCount=(this.clickCount||0)+1;}};selector.buttons.push(button);const failed=selector.selectTopStrategy('TARGET',{activateFirstTool:true});selector.pending.get('TARGET').resolve(false);assert.equal(await failed,false,'failed strategy selection reports false');assert.equal(button.clickCount||0,0,'failed strategy selection does not activate a drawing tool');}
{const selector=makeIsolatedSelector(),button={hidden:false,disabled:false,click(){this.clickCount=(this.clickCount||0)+1;}};selector.buttons.push(button);const stale=selector.selectTopStrategy('TARGET',{activateFirstTool:true});selector.state.strategySelectSeq++;selector.state.strategy={id:'NEWER'};selector.state.strategySelectionInFlight=false;selector.pending.get('TARGET').resolve(true);assert.equal(await stale,false,'stale strategy response reports false');assert.equal(button.clickCount||0,0,'stale response does not activate a drawing tool');}
{const selector=makeIsolatedSelector(),button={hidden:false,disabled:false,click(){this.clickCount=(this.clickCount||0)+1;}};selector.buttons.push(button);selector.state.chartInteractionDrag={active:true};const busy=selector.selectTopStrategy('TARGET',{activateFirstTool:true});selector.pending.get('TARGET').resolve(true);assert.equal(await busy,false,'a newly active gesture invalidates first-tool activation');assert.equal(button.clickCount||0,0,'active gesture guard blocks post-selection activation');}
const altKey=(key='1',extra={})=>({key,altKey:true,prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});
shortcutHost.querySelectorAll=()=>shortcutButtons;shortcutButtons.forEach(button=>{button.hidden=false;button.disabled=false;});toolButtons[0].hidden=false;toolButtons[0].disabled=false;
for(const [index,symbol] of ['¡','™','£','¢'].entries()){shortcutState.strategy={id:'TOP'+index};const before=toolButtons[0].clickCount||0,event=altKey(symbol,{code:'Digit'+(index+1)});assert.equal(shortcutUI.handleTopStrategyShortcut(event),true,'Option-produced character selects the matching physical digit');assert.equal(event.prevented,true);assert.equal(toolButtons[0].clickCount,before+1,'Option shortcut selects the corresponding strategy and activates its first tool');}
shortcutState.strategy={id:'TOP0'};let alt=altKey('1');assert.equal(shortcutUI.handleTopStrategyShortcut(alt),true,'Alt+1 with no code uses the plain key');assert.equal(alt.prevented,true);
for(const blocked of [{repeat:true},{shiftKey:true},{ctrlKey:true},{metaKey:true},{target:{tagName:'INPUT'}},{code:'Numpad1'},{code:'Unidentified'}]){alt=altKey('1',blocked);assert.equal(shortcutUI.handleTopStrategyShortcut(alt),false,'Alt shortcut honors modifier, context, repeat, and unknown-code guards');assert.equal(alt.prevented,false);}
for(const blocked of [{ctrlKey:true},{altKey:true},{shiftKey:true},{repeat:true},{isComposing:true},{keyCode:229},{defaultPrevented:true},{target:{tagName:'INPUT'}},{target:{tagName:'DIV',isContentEditable:true}}]){cmd=cmdKey('1',blocked);assert.equal(shortcutUI.handleTopStrategyShortcut(cmd),false,'modified, repeated, composing, handled, or text-context key is blocked');assert.equal(cmd.prevented,false,'blocked shortcut leaves browser behavior unchanged');}for(const busy of ['captureSubmitting','captureSwitching','chartInteractionDrag','maBrushDrag','stopLossDrag']){shortcutState[busy]=busy==='captureSubmitting'||busy==='captureSwitching'?true:{active:true};cmd=cmdKey('1');assert.equal(shortcutUI.handleTopStrategyShortcut(cmd),false,busy+' blocks strategy switching');assert.equal(cmd.prevented,false);shortcutState[busy]=busy==='captureSubmitting'||busy==='captureSwitching'?false:null;}
const renderState=context.window.__ruleMatchTest.getState(),annotationSvg=elements.annotationLayer,stateBeforeRenderTests={...renderState};
renderState.chart={timeScale:()=>({timeToCoordinate:t=>Number(t)*10,width:()=>700,height:()=>40}),remove(){}};renderState.candle={priceToCoordinate:p=>250-Number(p)*10};
renderState.bars=[10,20,30,40].map(time=>({time,open:2,high:3,low:1,close:2,is_complete:true}));renderState.mode=null;renderState.selectedBoxKey=null;
const frame={start_time:10,end_time:30,low:1,high:3};
renderState.strategy={id:'STR-TEST',name:'Trend Study',purpose:'entry',research_object:'candles'};renderState.scanEvidence=null;
renderState.draft=context.window.ResearchUI.emptyDraft();renderState.draft.context={...frame};renderState.draft.entry_ma={...frame};renderState.draft.entry_candles={...frame};renderState.draft.exit_ma={...frame};renderState.draft.exit_candles={...frame};
context.window.ResearchUI.drawAnnotations(false);
assert.match(annotationSvg.innerHTML,/class="anno context-box/,'candle research still renders its background frame');
assert.match(annotationSvg.innerHTML,/class="anno entry-ma-box/,'historical entry MA frames remain visible to the reader');
assert.match(annotationSvg.innerHTML,/class="anno entry-candles-box/,'candle-combination frames render normally');
renderState.rightPane='current';renderState.draft.entry_time=20;renderState.draft.entry_price_mode='close';renderState.draft.exit_time=20;renderState.draft.exit_price_mode='close';context.window.ResearchUI.drawAnnotations(false);assert.equal((annotationSvg.innerHTML.match(/class="decision-line entry-point"/g)||[]).length,0,'the current editor hides the main entry guide');assert.doesNotMatch(annotationSvg.innerHTML,/<text[^>]*>入场点<\/text>/,'the current editor hides the main entry label');assert.doesNotMatch(annotationSvg.innerHTML,/class="decision-dot entry-point"/,'a valid entry candle box replaces the redundant main entry marker');assert.equal((annotationSvg.innerHTML.match(/class="decision-line exit-point"/g)||[]).length,1,'the exit guide remains visible even at the same time');assert.match(annotationSvg.innerHTML,/<text[^>]*>离场点<\/text>/,'the exit label remains visible');assert.equal(renderState.draft.entry_time,20,'hiding the entry guide keeps entry_time data');const newEntrySelection=context.window.ResearchUI.entryCandleSelectionBox(1,1);assert.equal(context.window.ResearchUI.commitEntryCandleSelection(newEntrySelection),true,'a newly selected entry candle commits successfully');assert.equal(renderState.draft.entry_time,20,'new entry selection retains its selected bar time');assert.equal((annotationSvg.innerHTML.match(/class="decision-line entry-point"/g)||[]).length,0,'a newly selected entry still has no vertical guide');assert.doesNotMatch(annotationSvg.innerHTML,/class="decision-dot entry-point"/,'a newly selected entry candle box suppresses the redundant circle');assert.doesNotMatch(annotationSvg.innerHTML,/<text[^>]*>入场点<\/text>/,'a newly selected entry has no visible label');renderState.draft.entry_candles=null;context.window.ResearchUI.drawAnnotations(false);assert.match(annotationSvg.innerHTML,/class="decision-dot entry-point"/,'an entry point remains visible when no valid entry candle box exists');

assert.equal((annotationSvg.innerHTML.match(/class="strategy-watermark-center"/g)||[]).length,1,'chart renders one strategy watermark');
assert.match(annotationSvg.innerHTML,/x="350" y="36"[^>]*pointer-events="none"/,'strategy watermark is centered in the plot and does not capture pointer input');
renderState.strategy={id:'EV-TEST',name:'Evolution',purpose:'evolution'};renderState.evolution={overall_range:{...frame},stages:[{id:'stage-a',name:'Trend',box:{...frame}}]};
context.window.ResearchUI.drawAnnotations(false);
assert.match(annotationSvg.innerHTML,/class="anno evolution-overall-box/,'evolution overall range remains visible');
assert.match(annotationSvg.innerHTML,/class="anno evolution-stage-box/,'evolution stage frames remain visible');
renderState.strategy={id:'STR-TEST',name:'Trend Study',purpose:'entry',research_object:'ma'};
renderState.scanEvidence={match:{schema:'research.process-rule-match/v1',direction:'long',signal_time:20,confirmation_time:30,overall_range:{...frame},context:{...frame},entry_ma:{...frame},entry_candles:{...frame},exit_ma:{...frame},exit_candles:{...frame},process_stages:[{id:'trend',name:'Trend',box:{...frame}}]}};
context.window.ResearchUI.drawAnnotations(false);
for(const key of ['scan_process_overall','scan_context','scan_entry_ma','scan_entry_candles','scan_exit_ma','scan_exit_candles','scan_process_stage:trend']) assert.ok(annotationSvg.innerHTML.includes(key),`scan evidence renders ${key}`);
assert.equal((annotationSvg.innerHTML.match(/class="strategy-watermark-center"/g)||[]).length,1,'scan chart retains a single centered strategy watermark');
toolState.scanEvidence=renderState.scanEvidence;toolState.strategy=renderState.strategy;context.window.ResearchUI.renderQuickDrawingTools();
assert.ok(toolButtons.every(button=>button.hidden),'scan review hides manual drawing tools without hiding frozen scan boxes');
renderState.scanEvidence=null;renderState.draft.entry_candles={...frame};renderState.rightPane='saved';renderState.editingId='S-ENTRY';renderState.editingSampleRevision=1;renderState.savedEditingContext={strategyId:'STR-TEST',sampleId:'S-ENTRY',datasetId:'D-ENTRY',revision:1};renderState.datasetId='D-ENTRY';renderState.samples=[{id:'S-ENTRY',dataset_id:'D-ENTRY',revision:1}];renderState.savedAnnotations=[{id:'S-ENTRY',sample_id:'S-ENTRY',strategy_id:'STR-TEST',contract_id:'wind:AAA',timeframe:'1d',entry_time:20}];context.window.ResearchUI.drawAnnotations(false);assert.equal((annotationSvg.innerHTML.match(/class="decision-line entry-point"/g)||[]).length,0,'the saved-page inline editor also hides the main entry guide');assert.doesNotMatch(annotationSvg.innerHTML,/class="decision-dot entry-point"/,'the saved-page inline editor suppresses the point when its entry candle box exists');assert.doesNotMatch(elements.savedSampleLayer.innerHTML,/data-saved-sample="S-ENTRY"/,'the matching history item is not duplicated over its inline editor');
for(const key of Object.keys(renderState))delete renderState[key];Object.assign(renderState,stateBeforeRenderTests);
const sampleUI=context.window.__sampleFocusTest,sampleState=sampleUI.getState(),rafQueue=[],renderedCharts=[];
context.requestAnimationFrame=fn=>{rafQueue.push(fn);return rafQueue.length;};
context.window.LightweightCharts={CandlestickSeries:{},CrosshairMode:{Normal:0},createChart(_node,chartOptions){const calls=[],seriesOptions=[],scrolls=[],timeScaleOptions=[],fitCalls=[];let actualSpacing=6.25;const scale={fitContent(){fitCalls.push(true);},subscribeVisibleTimeRangeChange(){},applyOptions(options){timeScaleOptions.push(options);actualSpacing=options.barSpacing;},width(){return 300;},options(){return {barSpacing:actualSpacing};},setVisibleRange(r){calls.push(r);},scrollToPosition(offset,animated){scrolls.push({offset,animated});}};const chart={calls,seriesOptions,scrolls,timeScaleOptions,fitCalls,chartOptions,getSpacing(){return actualSpacing;},removed:false,timeScale(){return scale;},addSeries(_definition,options){seriesOptions.push(options);return {setData(){},setSeriesOrder(){},options(){return {priceFormat:{type:'price',precision:2,minMove:0.01}};}};},subscribeCrosshairMove(){},remove(){this.removed=true;}};chart.chartOptions=chartOptions;renderedCharts.push(chart);return chart;}};
sampleState.bars=focusBars;
sampleUI.renderChart({visibleRange:{from:focusBars[100].time,to:focusBars[120].time}});
sampleUI.renderChart({visibleRange:{from:focusBars[300].time,to:focusBars[330].time}});
{const tfBefore=sampleState.timeframe,barsBefore=sampleState.bars,fmt=renderedCharts[0].chartOptions.localization.timeFormatter;
sampleState.timeframe='5m';
assert.equal(fmt(Date.UTC(2026,4,11,13,5)/1000),'2026-05-11 13:05');
assert.equal(fmt({year:2026,month:1,day:2}),'2026-01-02 00:00');
sampleState.timeframe='1d';
assert.equal(fmt(Date.UTC(2026,10,4)/1000),'2026-11-04','daily bars drop the meaningless 00:00');
sampleState.timeframe='4d';sampleState.bars=[{time:Date.UTC(2026,10,4)/1000,trading_date:'2026-11-09'}];
assert.equal(fmt(Date.UTC(2026,10,4)/1000),'2026-11-04~11-09','multi-day bars show first day~last trading day');
sampleState.timeframe=tfBefore;sampleState.bars=barsBefore;}
assert.equal(rafQueue.length,2,'each chart render schedules only its post-render overlay callback');
assert.equal(renderedCharts[0].calls.length,1,'the first chart range is applied before its first overlay');
assert.equal(renderedCharts[1].calls.length,1,'the newer sample range is applied before its first overlay');
assert.equal(renderedCharts[1].calls[0].from,focusBars[300].time);
assert.equal(renderedCharts[1].calls[0].to,focusBars[330].time, 'MA overlay has the correct focus range before any post-render redraw');
assert.equal(renderedCharts[1].seriesOptions[0].upColor,'rgba(255,255,255,0)','bullish candle bodies are transparent so the MA underlay remains visible');
assert.equal(renderedCharts[1].seriesOptions[0].downColor,'#171b22','bearish candle bodies remain opaque');
assert.equal(renderedCharts[1].seriesOptions[0].borderUpColor,'#d64b4b','bullish candle borders remain readable');
assert.equal(renderedCharts[1].seriesOptions[0].wickUpColor,'#d64b4b','bullish candle wicks remain readable');
sampleUI.renderChart({preserveDensity:{barSpacing:6.25,logicalSpan:48},logicalRange:{from:386,to:434}});assert.equal(renderedCharts[2].fitCalls.length,0,'frozen sample navigation does not fit short data to the chart');assert.equal(renderedCharts[2].chartOptions.timeScale.barSpacing,6.25,'the current pixels-per-bar spacing is set at chart creation');assert.deepEqual(JSON.parse(JSON.stringify(renderedCharts[2].timeScaleOptions[0])),{barSpacing:6.25},'the current pixels-per-bar spacing is reapplied after data load');assert.equal(renderedCharts[2].scrolls[0].offset,410-8047+(300/6.25-1)/2,'scrollToPosition uses the new plot width and candle base index to center the focus');assert.equal(renderedCharts[2].scrolls[0].animated,false,'sample focus moves without an animated intermediate zoom');
const focusBarVisits=focusBars.filter(row=>row.time>=renderedCharts[1].calls[0].from&&row.time<=renderedCharts[1].calls[0].to).length;
assert.equal(focusBarVisits,31,'the initial MA overlay needs only 31 of 8,048 bars for this sample window');
assert.ok(focusBarVisits/focusBars.length<0.01,'the initial overlay visits less than one percent of the full frozen history');
rafQueue.shift()();
assert.equal(renderedCharts[0].calls.length,1,'obsolete chart callback cannot set a range');
assert.equal(renderedCharts[1].calls.length,1,'the first render callback does not reapply or widen the sample range');
rafQueue.shift()();
assert.equal(renderedCharts[1].calls.length,1,'the current render callback schedules overlays without resetting focus');
rafQueue.shift()();assert.equal(renderedCharts[2].scrolls.length,2,'the stable first frame recomputes right offset from the final plot width');assert.equal(renderedCharts[2].scrolls[1].offset,renderedCharts[2].scrolls[0].offset,'stable layout preserves the target center when plot width is unchanged');
context.window.LightweightCharts=null;
const scanUI = context.window.__ruleMatchTest;
const scanState = scanUI.getState();
const maRule = { rule_id: 'new-rule', version: 'v2', conditions: [{ feature: 'ma_slope', params: { period: 10, lookback: 6 } }] };
const maDeps = scanUI.maDependencyPeriods({
  conditions: [{ feature: 'ma_spread', params: { period: 5, other_period: 10, lookback: 7 } }],
  stages: [{ conditions: [{ feature: 'ma_slope_ols', params: { period: 35, lookback: 12 } }] }],
  confirmation_conditions: [{ feature: 'ma_curvature', params: { period: 10, lookback: 4 } }, { feature: 'candle_body_ratio', params: { period: 999 } }]
});
assert.deepEqual([...maDeps].sort((a, b) => a - b), [5, 10, 35], 'MA dependencies include all supported condition schemas and ignore lookback/candle params');
const evaluatedDeps = scanUI.maDependencyPeriods({
  conditions_evaluated: [{ feature: 'ma_spread', params: { period: 5, other_period: 35 } }],
  process_stages: [{ conditions_evaluated: [{ feature: 'close_ma_gap', params: { period: 10 } }] }],
  component_results: { confirmation_conditions: [{ feature: 'ma_slope', params: { period: 20 } }] }
});
assert.deepEqual([...evaluatedDeps].sort((a, b) => a - b), [5, 10, 20, 35], 'historical evaluated condition payloads retain MA dependencies, including confirmation');
scanState.strategy = { id: 'STR-MA', focus_ma_periods: [5, 10] };
scanState.rightPane = 'match';
scanState.ruleList = [maRule];
elements.ruleVersionSelect.value = 'new-rule@v2';
scanState.activeMaConfig = [{ period: 5, color: '#123456', width: 6 }, { period: 10, color: '#654321', width: 4 }, { period: 35, color: '#abcdef', width: 3 }];
scanState.hiddenMa = new Set([10]);
scanState.scanEvidence = { run: { rule_id: 'old-rule', rule_version: 'v1' }, match: { rule_id: 'old-rule', rule_version: 'v1', conditions_evaluated: [{ feature: 'ma_spread', params: { period: 5, other_period: 35, lookback: 9 } }] } };
const oldMatchHighlight = scanUI.currentMaHighlight();
assert.deepEqual([...oldMatchHighlight.dependencies].sort((a, b) => a - b), [5, 35], 'historical match uses its own evaluated evidence when the exact rule version is unavailable');
assert.equal(oldMatchHighlight.roles.get(5), 'primary', 'theme and rule dependency intersection is the primary highlight');
assert.equal(oldMatchHighlight.roles.get(35), 'secondary', 'other actual rule dependency receives only an auxiliary highlight');
const unavailableHighlight = scanUI.classifyMaDependencies(new Set([5, 55]), [5, 10], [5, 10, 35]);
assert.deepEqual([...unavailableHighlight.missing], [55], 'a rule dependency outside the currently drawn MA configuration is reported, not added to that configuration');
elements.ruleVersionSelect.value = 'new-rule@v2';
assert.deepEqual([...scanUI.currentMaHighlight().dependencies].sort((a, b) => a - b), [5, 35], 'changing the rule dropdown cannot replace the displayed historical match dependency');
scanUI.renderLegend();
assert.match(elements.maLegend.innerHTML, /background:#123456;height:6px/, 'legend uses the active custom MA color and width');
assert.match(elements.maLegend.innerHTML, /class="[^"]*muted[^"]*" data-ma-toggle="10"/, 'hidden MA remains hidden in the legend despite a theme focus');
assert.deepEqual([...scanState.hiddenMa], [10], 'rendering the MA role cue does not change the user hidden-MA set');
scanState.ruleList = [maRule, { rule_id: 'old-rule', version: 'v1', conditions: [{ feature: 'close_ma_gap', params: { period: 10 } }] }];
assert.deepEqual([...scanUI.currentMaHighlight().dependencies], [10], 'when loaded, exact historical rule ID and version win over the dropdown and match fallback');
scanState.rightPane = 'current';
assert.equal(scanUI.currentMaHighlight().dependencies.size, 0, 'leaving rule evidence clears rule-derived chart emphasis');
scanState.scanEvidence = null;
scanState.rightPane = 'match';
scanState.ruleList = [maRule];
assert.deepEqual([...scanUI.currentMaHighlight().dependencies], [10], 'without a selected match, the selected rule version drives the chart cue');
const stagedMaRule = { rule_id: 'stage-rule', version: 'v3', stages: [
  { id: 'trend', conditions: [{ feature: 'ma_spread', params: { period: 5, other_period: 10 } }] },
  { id: 'pullback', conditions: [{ feature: 'ma_slope', params: { period: 35 } }] },
  { id: 'resume', conditions: [{ feature: 'ma_slope', params: { period: 10 } }] }
] };
assert.deepEqual([...scanUI.maDependencyPeriods({ conditions: [{ feature: 'ma_pair_slope_min', params: { period: 5, other_period: 10, lookback: 2 } }] }).values()].sort((a, b) => a - b), [5, 10], 'the paired slope feature highlights both actual MA dependencies');
assert.deepEqual([...scanUI.maDependencyPeriods({ conditions: [
  { feature: 'ma_spread_change', params: { period: 5, other_period: 10, lookback: 3 } },
  { feature: 'ma_spread_window_min', params: { period: 10, other_period: 20, window: 8 } },
  { feature: 'ma_relative_slope', params: { period: 35, lookback: 4 } },
  { feature: 'ma_slope_window_min', params: { period: 60, lookback: 4, window: 8 } },
  { feature: 'ma_pair_relative_slope_min', params: { period: 120, other_period: 168, lookback: 4 } }
] })].sort((a, b) => a - b), [5, 10, 20, 35, 60, 120, 168], 'new spread and paired-relative-slope features highlight both MA periods, while relative-slope features highlight one period');
const stageEvidence = { process_stages: [
  { id: 'trend', box: { start_time: 10, end_time: 20, low: 1, high: 4 }, conditions_evaluated: [{ feature: 'ma_slope', params: { period: 5 } }] },
  { id: 'pullback', box: { start_time: 30, end_time: 40, low: 1, high: 4 }, conditions_evaluated: [] },
  { id: 'resume', box: { start_time: 50, end_time: 50, low: 1, high: 4 }, conditions_evaluated: [] }
] };
const stageRegions = scanUI.maHighlightRegions(stageEvidence, stagedMaRule);
assert.deepEqual(JSON.parse(JSON.stringify(stageRegions.map(region => [region.id, region.start_time, region.end_time, [...region.periods].sort((a, b) => a - b)]))), [
  ['trend', 10, 20, [5]], ['pullback', 30, 40, [35]], ['resume', 50, 50, [10]]
], 'each process stage uses evaluated conditions, falling back to exact rule stage IDs only when absent');
assert.equal(scanUI.maHighlightRegions({ process_stages: [{ id: 'unknown', box: { start_time: 10, end_time: 20, low: 1, high: 4 }, conditions_evaluated: [] }] }, stagedMaRule).length, 0, 'unknown historical stage conditions do not inherit another stage by position');
assert.equal(scanUI.maHighlightRegions({ process_stages: [{ box: { start_time: 10, end_time: 20, low: 1, high: 4 }, conditions_evaluated: [] }] }, stagedMaRule).length, 0, 'stages without a stable ID do not guess rule conditions from array order');
const windowStage = scanUI.maHighlightRegions({ process_stages: [{ id: 'trend', box: { start_time: 100, end_time: 108, low: 1, high: 4 }, conditions_evaluated: [{ feature: 'ma_spread_window_min', params: { period: 5, other_period: 10, window: 8 } }] }] }, stagedMaRule);
assert.deepEqual(JSON.parse(JSON.stringify(windowStage.map(region => [region.start_time, region.end_time, [...region.periods].sort((a, b) => a - b)]))), [[100, 108, [5, 10]]], 'window features keep the existing actual stage range and do not extend it for lookback or recovery bars');
scanState.bars = Array.from({ length: 20 }, (_, index) => ({ time: (index + 1) * 10 }));
const recoveryEvidence = { signal_time: 120, signal_index: 11, overall_range: { start_time: 40, end_time: 120, low: 1, high: 5 }, process_stages: [{ id: 'resume', box: { start_time: 110, end_time: 120, low: 1, high: 5 }, conditions_evaluated: [
  { feature: 'ma_slope_window_min', params: { period: 5, lookback: 3, window: 7 }, offset: 0 },
  { feature: 'ma_spread_window_min', params: { period: 5, other_period: 10, window: 7 }, offset: 0 },
  { feature: 'ma_slope', params: { period: 10, lookback: 7 }, offset: 0 },
  { feature: 'ma_spread_window_min', params: { period: 5, other_period: 10, window: 7 }, offset: -1 }
]}] };
const recoveryRegions = scanUI.maHighlightRegions(recoveryEvidence, { stages: [{ id: 'resume', conditions: [{ feature: 'ma_slope_window_min', params: { period: 35, window: 3 } }] }] });
const recoveryWindows = recoveryRegions.filter(region => region.id.startsWith('resume-window-'));
assert.deepEqual(JSON.parse(JSON.stringify(recoveryWindows.map(region => [region.id, region.start_time, region.end_time, [...region.periods].sort((a, b) => a - b)]))), [
  ['resume-window-0-0', 50, 110, [5]], ['resume-window-1-0', 60, 120, [5, 10]], ['resume-window-3--1', 50, 110, [5, 10]]
], 'window history follows evaluated offsets and the actual feature window, clips to the match range, and ignores ordinary slope lookback and conflicting selected-rule conditions');
assert.equal(scanUI.maHighlightRegions({ ...recoveryEvidence, signal_time: 999 }, null).some(region => region.id.startsWith('resume-window-')), false, 'unknown signal time does not use a stale evidence index to invent historical bars');
assert.equal(scanUI.maHighlightRegions({ ...recoveryEvidence, signal_time: undefined }, null).some(region => region.id.startsWith('resume-window-')), false, 'missing signal time does not use signal_index across an unverified dataset');
scanState.strategy = { id: 'STR-MA', focus_ma_periods: [5] };
scanState.rightPane = 'match';
scanState.ruleList = [stagedMaRule];
scanState.activeMaConfig = [{ period: 5, color: '#123456', width: 6 }, { period: 10, color: '#654321', width: 4 }];
scanState.hiddenMa = new Set();
scanState.bars = [10, 20, 30, 40, 50].map((time, index) => ({ time, gap_before: time === 30 ? 1 : 0, close: index + 1 }));
scanState.maCache = new Map([[5, new Map([[10, 1], [20, 2], [30, 3], [40, null], [50, 5]])], [10, new Map([[10, 2], [20, 3], [30, 4], [40, 5], [50, 6]])]]);
scanState.scanEvidence = { run: { rule_id: 'stage-rule', rule_version: 'v3' }, match: { rule_id: 'stage-rule', rule_version: 'v3', process_stages: [{ id: 'trend', box: { start_time: 10, end_time: 40, low: 1, high: 5 }, conditions_evaluated: [{ feature: 'ma_slope', params: { period: 5 } }] }] } };
scanState.chart = { timeScale: () => ({ width: () => 800, height: () => 500, getVisibleRange: () => null, timeToCoordinate: time => time * 2 }) };
scanState.candle = { priceToCoordinate: price => price * 3 };
scanUI.drawMALayer();
assert.match(elements.maLayer.innerHTML, /class="ma-highlight-overlay ma-highlight-primary" data-ma-period="5" data-start-time="10" data-end-time="40" data-stage-id="trend" d="M20\.0 3\.0L40\.0 6\.0" stroke="#123456" stroke-width="10"/, 'stage renders its dependency with the original color and greater configured line width');
assert.match(elements.maLayer.innerHTML, /class="ma-highlight-point ma-highlight-primary" data-ma-period="5" data-start-time="10" data-end-time="40" data-stage-id="trend" cx="60\.0" cy="9\.0"/, 'a market gap and missing value split the highlight and leave a single-bar point');
assert.doesNotMatch(elements.maLayer.innerHTML, /class="ma-highlight-overlay[^>]*d="[^"]*L80\.0/, 'highlight does not bridge an MA value gap');
scanState.hiddenMa = new Set([5]);
scanUI.drawMALayer();
assert.doesNotMatch(elements.maLayer.innerHTML, /class="ma-highlight[^>]*data-ma-period="5"/, 'manually hidden MAs remain hidden from regional highlighting');
scanState.chart = null;
scanState.candle = null;
scanState.bars = [];
scanState.maCache = new Map();
scanState.scanEvidence = null;
scanState.hiddenMa = new Set();
scanState.activeMaConfig = context.window.ResearchUI.MAS;
scanState.ruleList = [maRule];
scanUI.renderReviewedExport({batch_id:'B-X',markdown_path:'main.md',reviewed_json_path:'batches/B-X.reviewed-matches.json',reviewed_markdown_path:'batches/B-X.reviewed-matches.md',reviewed_json_url:'/export.json',reviewed_markdown_url:'/export.md',reviewed_count:3,unreviewed_count:43});
assert.match(elements.reviewedExportInfo.innerHTML,/B-X\.reviewed-matches\.json/,'persistent export panel shows the reviewed-only JSON path');
assert.match(elements.reviewedExportInfo.innerHTML,/B-X\.reviewed-matches\.md/,'persistent export panel shows the reviewed-only Markdown path');
assert.doesNotMatch(elements.reviewedExportInfo.innerHTML,/main\.md/,'the export panel does not confuse strategy Markdown with the dedicated export');
assert.match(elements.reviewedExportInfo.innerHTML,/3 条/,'export panel shows the frozen reviewed count');
scanUI.renderReviewedExport(null);
assert.equal(scanUI.nextUnreviewedOutcome([{match_id:'A'},{match_id:'B'},{match_id:'C'}],'A',[{match_id:'B',revision:1,outcome:'pending'}]),'C','auto-next returns a stable match ID and treats explicit pending as reviewed');
const sameProductTianqin = { id: 'tianqin:P2701.DCE', source: 'Tianqin', symbol: 'P2701.DCE', name: '棕榈油加权', timeframes: ['5m'] };
assert.equal(scanUI.sourceInfo(sameProductTianqin).label, '天勤行情');
assert.equal(scanUI.sourceInfo({ id: 'TQIndex:KQ.I@CZCE.SA', source: 'TQIndex' }).key, 'tianqin', 'TQIndex source spelling shares the Tianqin provider display key');
assert.equal(scanUI.sourceInfo({ id: 'local:ABC', source: 'tianqin' }).label, '天勤行情', 'lowercase source name is recognized without changing provider ID');
assert.equal(scanUI.sourceInfo({ id: 'wind:RETIRED', source: 'Wind' }).key, 'source:wind', 'retired source names receive only the generic fallback');
assert.equal(scanUI.tianqinSeriesKind({series_kind:'futures_contract',symbol:'KQ.i@CZCE.SA'}),'futures_contract','catalog series_kind takes precedence over symbol fallback');
assert.equal(scanUI.tianqinSeriesKind({symbol:'KQ.i@CZCE.SA'}),'weighted_index','KQ.i symbols identify weighted indexes');
assert.equal(scanUI.tianqinSeriesKind({symbol:'CZCE.SA701'}),'futures_contract','exchange plus contract digits identify futures when series_kind is absent');
assert.equal(scanUI.tianqinSeriesKind({symbol:'SSE.000852'}),'weighted_index','digit-bearing SSE index symbols stay in the index section');
assert.equal(scanUI.tianqinSeriesKind({series_kind:'option_contract',symbol:'SHFE.sn2612P350000'}),'option_contract','catalog option_contract is kept');
assert.equal(scanUI.tianqinSeriesKind({symbol:'SHFE.sn2612P350000'}),'option_contract','exchange + month + C/P + strike identifies an option without series_kind');
assert.equal(scanUI.tianqinSeriesKind({symbol:'DCE.m2701-C-3000'}),'option_contract','dashed option symbols are options too');
assert.equal(scanUI.contractSourceInfo({id:'tianqin:SHFE.sn2612P350000',source:'Tianqin',symbol:'SHFE.sn2612P350000',series_kind:'option_contract'}).label,'天勤期权','options get their own 天勤期权 section');
const fallbackTime=Date.UTC(2026,9,15)/1000;assert.ok(scanUI.compareContractsNewestFirst({symbol:'CZCE.SA701',versions:['legacy'],last:fallbackTime},{symbol:'CZCE.SH611',versions:['20261014_100000_77ec6abc-resolution'],last:Date.UTC(2026,9,16)/1000})<0,'last data time is used when collection version timestamps are unavailable');assert.ok(scanUI.compareContractsNewestFirst({symbol:'CZCE.SA701',versions:['20261014_100000_77ec6abc-agg-fb62e89beaa2'],last:Date.UTC(2026,9,16)/1000},{symbol:'CZCE.SH611',versions:['20261015_100000_resolution'],last:Date.UTC(2026,9,13)/1000})>0,'version timestamp prefix wins over later bar time and accepts generated version suffixes');
const tianqinCatalog=[
  {id:'tianqin:KQ.i@CZCE.SA',source:'Tianqin',symbol:'KQ.i@CZCE.SA',name:'SA 加权',versions:['20261014_090000']},
  {id:'tianqin:KQ.i@SSE.000852',source:'Tianqin',symbol:'SSE.000852',name:'中证1000',versions:['20261014_100000']},
  {id:'tianqin:CZCE.SA701',source:'Tianqin',symbol:'CZCE.SA701',name:'纯碱 701',versions:['20261013_090000']},
  {id:'tianqin:CZCE.SH611',source:'Tianqin',symbol:'CZCE.SH611',name:'烧碱 611',versions:['20261014_110000']},
  {id:'tianqin:SHFE.sn2612P350000',source:'Tianqin',symbol:'SHFE.sn2612P350000',name:'sn2612P350000',series_kind:'option_contract',versions:['20261109_snapshot']}
];
scanState.contracts = [...tianqinCatalog, sameProductTianqin, { id: 'mt4:EA:EURUSD', source: 'MT4 EA', symbol: 'EURUSD', name: 'EURUSD', timeframes: ['5m'] }];
scanState.collapsedGroups = new Set([JSON.stringify(['source', 'tianqin']), scanUI.contractGroupKey(sameProductTianqin)]);
scanUI.renderContracts('');
let contractMarkup = elements.contractList.innerHTML;
assert.doesNotMatch(contractMarkup, /Wind/, 'catalog contains no retired Wind source');
assert.match(contractMarkup, /MT4/, 'catalog renders MT4 source parent');
assert.equal(scanUI.sourceInfo(sameProductTianqin).label,'天勤行情','provider sourceInfo label remains stable');
assert.match(contractMarkup, /天勤指数/, 'catalog renders a separate weighted-index section');
assert.match(contractMarkup, /天勤合约/, 'catalog renders a separate futures-contract section');
assert.match(contractMarkup, /天勤期权/, 'catalog renders a separate option section (ZPJ 2026-11-09)');
assert.ok(['天勤合约','天勤指数','MT4'].every(label=>contractMarkup.lastIndexOf(label)<contractMarkup.indexOf('天勤期权')), 'the option section is the last one in the list');
assert.ok(contractMarkup.indexOf('天勤期权')<contractMarkup.indexOf('data-contract="tianqin:SHFE.sn2612P350000"'), 'the option sits under 天勤期权');
assert.equal((contractMarkup.match(/contract-subgroup-toggle/g)||[]).length, 0, 'Tianqin and MT4 use direct contract cards');
assert.equal((contractMarkup.match(/source-group-items[^>]*hidden/g)||[]).length, 0, 'new Tianqin section keys start expanded despite a legacy provider collapse key');
assert.ok(contractMarkup.indexOf('data-contract="tianqin:CZCE.SH611"') < contractMarkup.indexOf('data-contract="tianqin:CZCE.SA701"'), 'futures sort newest collection version first');
scanUI.renderContracts('天勤合约');
assert.match(elements.contractList.innerHTML, /CZCE\.SH611/, 'search by section label finds Tianqin futures');
assert.doesNotMatch(elements.contractList.innerHTML, /SSE\.000852|KQ\.i@/, 'section-label search excludes Tianqin indexes');
assert.doesNotMatch(elements.contractList.innerHTML, /source-group-items[^>]*hidden/, 'search temporarily expands matching groups');
scanUI.renderContracts('天勤指数');
assert.match(elements.contractList.innerHTML, /SSE\.000852/, 'index section label is searchable');
assert.doesNotMatch(elements.contractList.innerHTML, /CZCE\.SH611/, 'index search excludes futures');
scanState.collapsedGroups.add(JSON.stringify(['tianqin-series-v1','futures_contract']));
scanUI.renderContracts('');
assert.match(elements.contractList.innerHTML, /class="source-group-items" hidden><button[^>]*data-contract="tianqin:CZCE.SH611"/, 'the new futures group can be manually collapsed');
assert.doesNotMatch(elements.contractList.innerHTML, /class="source-group-items" hidden><button[^>]*data-contract="tianqin:KQ.i@/, 'manual futures collapse leaves the index group independent');
scanState.strategy = { id: 'STR-TEST', purpose: 'entry' };
scanState.contract = { id: 'vendor:ABC1', symbol: 'ABC1', timeframes: ['1m', '5m'] };
scanState.timeframe = '5m';
scanState.datasetMeta = { source: 'before-evidence' };
scanState.datasetId = 'D-LIVE';
scanState.bars = [{ time: 30, open: 1, high: 2, low: 0.5, close: 1 }];
scanState.dirty = true;
scanState.draft.context_note = 'keep this manual draft';
elements.contextNote.value = 'keep this manual draft';
scanState.contracts = [scanState.contract, { id: 'vendor:XYZ1', symbol: 'XYZ1', timeframes: ['5m'] }];
elements.scanScope.value = 'current';
assert.deepEqual(JSON.parse(JSON.stringify(scanUI.buildTargets())), [{ contract_id: 'vendor:ABC1', timeframe: '5m' }]);
elements.scanScope.value = 'contract_all';
assert.deepEqual(JSON.parse(JSON.stringify(scanUI.buildTargets())), [{ contract_id: 'vendor:ABC1', timeframe: '1m' }, { contract_id: 'vendor:ABC1', timeframe: '5m' }]);
elements.scanScope.value = 'all_contracts';
assert.equal(scanUI.buildTargets().length, 2, 'all-contract scope remains bounded to current timeframe');
elements.scanScope.value = 'current';

let responses = [];
const requestedUrls = [];
context.fetch = async (url, options = {}) => {
  requestedUrls.push(url);
  const expected = responses.shift();
  assert.ok(expected, `unexpected API request ${url}`);
  assert.equal(url, expected.url);
  if (expected.method) assert.equal(options.method, expected.method);
  if (expected.body) assert.deepEqual(JSON.parse(options.body), expected.body);
  let bodyOut = expected.bodyOut;
  if (url.startsWith('/api/bars?')) {
    const params = new URL(url, 'http://localhost').searchParams;
    bodyOut = { ...bodyOut, contract_id: params.get('contract_id'), timeframe: params.get('timeframe') };
  }
  const encoded = JSON.stringify(bodyOut);
  return { ok: expected.ok ?? true, status: expected.status ?? 200, statusText: expected.statusText ?? 'OK', headers: { get(name) { return name.toLowerCase() === 'etag' ? '"' + String(bodyOut?.dataset_id || 'test') + '"' : name.toLowerCase() === 'content-length' ? String(Buffer.byteLength(encoded)) : null; } }, async json() { return bodyOut; } };
};
context.window.confirm = () => { throw new Error('new rule-review flow must not use native confirm'); };
const currentBoundsUrl = '/api/scan-date-bounds?targets=' + encodeURIComponent(JSON.stringify([{ contract_id: 'vendor:ABC1', timeframe: '5m' }]));
responses.push({ url: currentBoundsUrl, bodyOut: { from_time: 1735689600, to_time: 1735776000, complete_bar_count: 2 } });
await scanUI.refreshScanDateBounds();
assert.equal(elements.scanFrom.value, '2025-01-01T00:00', 'earliest complete bar initializes the start');
assert.equal(elements.scanTo.value, '2025-01-02T00:00', 'latest complete bar initializes the end');
scanState.scanDateManual.from = true;
elements.scanFrom.value = '2025-01-01T12:00';
responses.push({ url: currentBoundsUrl, bodyOut: { from_time: 1735603200, to_time: 1735862400, complete_bar_count: 3 } });
await scanUI.refreshScanDateBounds();
assert.equal(elements.scanFrom.value, '2025-01-01T12:00', 'manual start survives a bounds refresh');
assert.equal(elements.scanTo.value, '2025-01-03T00:00', 'untouched end follows the newest complete bar');
elements.scanScope.value = 'contract_all';
const contractAllBoundsUrl = '/api/scan-date-bounds?targets=' + encodeURIComponent(JSON.stringify([
  { contract_id: 'vendor:ABC1', timeframe: '1m' }, { contract_id: 'vendor:ABC1', timeframe: '5m' }
]));
responses.push({ url: contractAllBoundsUrl, bodyOut: { from_time: 1735516800, to_time: 1735948800, complete_bar_count: 4 } });
await scanUI.refreshScanDateBounds();
assert.equal(elements.scanFrom.value, '2024-12-30T00:00', 'changing scan targets clears the old manual start and applies the new earliest date');
assert.equal(scanState.scanDateManual.from, false, 'manual overrides are scoped to the current target set');
elements.scanScope.value = 'current';
responses.push({ url: currentBoundsUrl, bodyOut: { from_time: 1735689600, to_time: 1735776000, complete_bar_count: 2 } });
await scanUI.refreshScanDateBounds();
elements.scanScope.value = 'all_contracts';
const everyContractBoundsUrl = '/api/scan-date-bounds?targets=' + encodeURIComponent(JSON.stringify([
  { contract_id: 'vendor:ABC1', timeframe: '5m' }, { contract_id: 'vendor:XYZ1', timeframe: '5m' }
]));
responses.push({ url: everyContractBoundsUrl, bodyOut: { from_time: null, to_time: null, complete_bar_count: 0 } });
await scanUI.refreshScanDateBounds();
assert.equal(elements.scanFrom.value, '', 'a target change with no complete data clears the stale start');
assert.equal(elements.scanTo.value, '', 'a target change with no complete data clears the stale end');
elements.scanScope.value = 'current';
responses.push({ url: currentBoundsUrl, bodyOut: { from_time: 1735689600, to_time: 1735776000, complete_bar_count: 2 } });
await scanUI.refreshScanDateBounds();
scanState.scanDateManual.from = false;
let releaseOldBounds;
context.fetch = () => new Promise(resolve => { releaseOldBounds = resolve; });
const staleBounds = scanUI.refreshScanDateBounds();
elements.scanScope.value = 'contract_all';
const allBoundsUrl = '/api/scan-date-bounds?targets=' + encodeURIComponent(JSON.stringify([
  { contract_id: 'vendor:ABC1', timeframe: '1m' }, { contract_id: 'vendor:ABC1', timeframe: '5m' }
]));
context.fetch = async url => {
  assert.equal(url, allBoundsUrl);
  return { ok: true, async json() { return { from_time: 1735516800, to_time: 1735948800, complete_bar_count: 4 }; } };
};
await scanUI.refreshScanDateBounds();
releaseOldBounds({ ok: true, async json() { return { from_time: 1704067200, to_time: 1704153600, complete_bar_count: 2 }; } });
await staleBounds;
assert.equal(elements.scanFrom.value, '2024-12-30T00:00', 'late results from an old scope cannot replace current bounds');
elements.scanScope.value = 'current';
context.fetch = async (url, options = {}) => {
  const expected = responses.shift();
  assert.ok(expected, `unexpected API request ${url}`);
  assert.equal(url, expected.url);
  if (expected.method) assert.equal(options.method, expected.method);
  if (expected.body) assert.deepEqual(JSON.parse(options.body), expected.body);
  return { ok: expected.ok ?? true, status: expected.status ?? 200, statusText: expected.statusText ?? 'OK', async json() { return expected.bodyOut; } };
};
scanState.strategy = { id: 'STR-TEST', purpose: 'entry', name: 'Compact samples' };
scanState.samples = [
  { id: 'S-1', category: 'positive', outcome: 'pending', contract_id: 'wind:AAA', timeframe: '120m', direction: 'long', note: '' },
  { id: 'S-2', category: 'failed', outcome: 'success', contract_id: 'mt4:BBB', timeframe: '5m', direction: 'short', note: 'a note worth keeping' }
];
scanUI.renderSamples();
assert.match(elements.sampleList.innerHTML, /S-1[\s\S]*待判断[\s\S]*data-edit="S-1"[\s\S]*data-delete="S-1"[\s\S]*class="sample-sub"><span class="sample-meta" title="wind:AAA">AAA 120m · 多<\/span>/,
  'saved rows show the outcome, then a short instrument + timeframe + direction on the second line (full id on hover)');
assert.match(elements.sampleList.innerHTML, /S-2[\s\S]*符合预期/, 'outcome is rendered from its own field, regardless of legacy category');
assert.doesNotMatch(elements.sampleList.innerHTML, /无备注/, 'empty sample notes do not add placeholder text');
assert.equal((elements.sampleList.innerHTML.match(/class="sample-note"/g) || []).length, 0, 'notes are no longer a line of their own (2026-11-15)');
assert.match(elements.sampleList.innerHTML, /data-sample="S-2" title="a note worth keeping"/, 'the note is the card hover tip');
assert.doesNotMatch(elements.sampleList.innerHTML, /data-sample="S-1" title=/, 'no tip without a note');
assert.match(styles, /\.scan-scope \.field-row \{ grid-template-columns:minmax\(0,1fr\); \}/, 'date inputs stack inside a narrow rule pane');
const base = '/api/strategies/STR-TEST';
const rule = { rule_id: 'R-1', version: '1', name: 'Candidate', status: 'candidate', conditions: [] };
responses.push({ url: `${base}/rules`, method: 'POST', body: { rule }, bodyOut: { rule } });
responses.push({ url: `${base}/rules`, bodyOut: { rules: [rule], inbox_path: 'rules/inbox', format_path: 'rules/RULE_FORMAT.md' } });
responses.push({ url: `${base}/scans`, bodyOut: { runs: [] } });
await scanUI.importRule(rule);
assert.equal(scanState.ruleList.length, 1, 'an imported rule appears in the selectable rule list');
assert.equal(scanState.ruleInboxPath, 'rules/inbox');
scanState.activeRun = null;
responses.push({ url: `${base}/rules`, bodyOut: { rules: [rule], inbox_path: 'rules/inbox', format_path: 'rules/RULE_FORMAT.md' } });
responses.push({ url: `${base}/scans`, bodyOut: { runs: [{ run_id: 'RUN-1', rule_id: 'R-1', rule_version: '1', status: 'completed' }] } });
await scanUI.loadStrategyRules();
assert.equal(scanState.activeRun, null, 'background rule loading only refreshes the rule and run lists');
assert.equal(scanState.scanRuns[0].run_id, 'RUN-1');
responses.push({ url: `${base}/rules`, bodyOut: { rules: [rule], inbox_path: 'rules/inbox', format_path: 'rules/RULE_FORMAT.md' } });
responses.push({ url: `${base}/scans`, bodyOut: { runs: [{ run_id: 'RUN-1', rule_id: 'R-1', rule_version: '1', status: 'completed' }] } });
responses.push({ url: `${base}/review-progress`, method: 'PUT', bodyOut: { review_progress: { run_id: 'RUN-1', match_id: null, filter: 'pending' } } });
responses.push({ url: `${base}/scans/RUN-1`, bodyOut: { run: { run_id: 'RUN-1', status: 'completed' }, matches: [], feedback: [], summary: { reviewed: 0, total: 0, pending: 0, match: 0, mismatch: 0, uncertain: 0, agreement_rate: null } } });
scanState.rightPane = 'match';
await scanUI.loadStrategyRules({ restoreItem: true });
assert.equal(scanState.activeRun.run_id, 'RUN-1', 'an explicit review entry restores the selected historical run');

scanState.scanMatches = [];
scanState.activeRun = { run_id: 'RUN-SKIP', status: 'completed', progress: { done: 18, total: 18 }, target_outcomes: { matched: 0, zero_match: 0, skipped: 18, failed: 0, unprocessed: 0 }, diagnostics: {}, coverage: [] };
scanUI.renderRunProgress(scanState.activeRun);
assert.match(elements.scanProgress.textContent, /实际扫描目标 0/);
assert.match(elements.scanProgress.textContent, /跳过 18/);
assert.match(elements.scanProgress.textContent, /已完成/, 'run status is shown in Chinese');
const legacyRun = { status: 'completed', progress: { done: 1, total: 1 }, coverage: [{ contract_id: 'old:C', timeframe: '1d', row_count: 10, scanned_row_count: 10 }] };
scanUI.renderRunProgress(legacyRun);
assert.match(elements.scanProgress.textContent, /旧记录未记录实际评估数量/, 'legacy runs do not fabricate zero evaluated outcomes');
scanState.activeRun = legacyRun;
scanState.scanMatches = [];
scanUI.renderMatches();
assert.match(elements.matchList.innerHTML, /旧记录未记录实际评估数量，无法据此认定已扫描无命中/);
legacyRun.errors = [{ reason: 'dataset_unavailable', contract_id: 'old:C', timeframe: '1d', error: 'raw error' }];
scanUI.renderRunProgress(legacyRun);
assert.match(elements.scanProgress.textContent, /目标行情不可用/);
assert.doesNotMatch(elements.scanProgress.textContent, /\{.*reason/, 'the progress bar does not expose raw error JSON');
legacyRun.errors = [{ type: 'research_admission_blocked', contract_id: 'old:C', timeframe: '1d' }, { type: 'dataset_error' }, { type: 'match_limit' }, { type: 'quality_metadata_missing' }];
legacyRun.coverage = [{ contract_id: 'old:C', timeframe: '1d', target_outcome: 'skipped', research_admission: { blocking_reasons: ['unapproved_review_flags', 'review_flags_missing_or_invalid', 'dataset_status_not_admitted', 'bars_not_readable_list', 'bars_empty', 'source_load_quality_errors', 'required_ohlc_invalid', 'gap_evidence_unlocated'] } }];
scanUI.renderRunProgress(legacyRun);
for (const label of ['研究质量准入未通过', '行情读取或检查失败', '已达到命中上限', '规则必要质量元数据缺失']) assert.ok(elements.scanProgress.textContent.includes(label), `progress maps ${label} in Chinese`);
scanUI.renderScanDiagnostics();
for (const label of ['包含尚未支持的质量事项', 'review_required 来源缺少有效质量说明', '数据状态不符合研究准入条件', '行情数据不可读取', '无K线', '源数据字段损坏', '缺口位置不明']) assert.ok(elements.scanDiagnostics.textContent.includes(label), `diagnostics explains ${label}`);
scanState.activeRun = { run_id: 'RUN-SKIP', status: 'completed', progress: { done: 18, total: 18 }, target_outcomes: { matched: 0, zero_match: 0, skipped: 18, failed: 0, unprocessed: 0 }, diagnostics: {}, coverage: [] };
scanUI.renderMatches();
assert.match(elements.matchList.innerHTML, /全部被跳过；实际扫描目标为 0/);
scanState.activeRun.target_outcomes = { matched: 0, zero_match: 2, skipped: 0, failed: 0, unprocessed: 0 };
scanState.activeRun.coverage = [{ contract_id: 'vendor:ZERO', timeframe: '1d', status: 'review_required', warning: 'review only', target_outcome: 'zero_match', row_count: 50, scanned_row_count: 50, evaluated_candidates: 100, excluded_candidates: 0, quality_gate: { warmup_basis: 'derived_from_rule_dependencies', unknown_count: 50, invalid_explicit_count: 0, false_count: 0 }, diagnostics: {} }];
scanUI.renderRunProgress(scanState.activeRun);
assert.match(elements.scanProgress.textContent, /零命中 2/);
scanUI.renderScanDiagnostics();
assert.match(elements.scanDiagnostics.textContent, /review_required/);
assert.match(elements.scanDiagnostics.textContent, /规则真实依赖窗口推导/);

const match = { match_id: 'M-1', run_id: 'RUN-1', rule_id: 'R-1', rule_version: '1', contract_id: 'vendor:ABC1', symbol: 'ABC1', timeframe: '5m', dataset_id: 'D-1', direction: 'long', signal_time: 120, signal_source_time: 121, fingerprint: 'FP-M1', review_revision: 2, features: [{ feature: 'ma_slope', value: 1 }], conditions_evaluated: [{ passed: true }], context: { start_time: 60, end_time: 240, low: 9, high: 11 }, entry_ma: { start_time: 120, end_time: 120, low: 9.5, high: 10.5 } };
const frozen = { dataset_id: 'D-1', source: 'frozen-source', bars: [{ time: 60, open: 9, high: 10, low: 8, close: 9 }, { time: 120, open: 10, high: 11, low: 9, close: 10 }, { time: 180, open: 10, high: 12, low: 9, close: 11 }, { time: 240, open: 11, high: 12, low: 10, close: 11 }] };
scanState.activeRun = { run_id: 'RUN-1', status: 'completed' };
scanState.scanMatches = [match];
scanState.scanFeedback = [{ match_id: 'M-1', revision: 1, pattern_fit: 'match', note: 'older note' }, { match_id: 'M-1', revision: 2, pattern_fit: 'mismatch', note: 'reviewed note', box_notes: { context: 'context note' } }];
responses.push({ url: `${base}/scans/RUN-1/matches/M-1/dataset`, bodyOut: { dataset: frozen, match, feedback: scanState.scanFeedback[1] } });
responses.push({ url: `${base}/review-progress`, method: 'PUT', bodyOut: { review_progress: { run_id: 'RUN-1', match_id: 'M-1', filter: 'pending' } } });
await scanUI.showScanMatch('M-1');
assert.match(elements.quickReviewContext.textContent,/1.*条/,'quick review identifies current match position and context');
assert.match(elements.quickReviewStatus.textContent,/未评价/,'legacy feedback without an outcome stays explicitly unreviewed');
assert.equal(elements.quickDrawingTools.hidden,true,'scan evidence hides manual drawing controls');
assert.equal(scanState.scanEvidence.dataset.dataset_id, 'D-1', 'jump view is bound to the frozen scan dataset');
elements.matchFilter.value = 'all';
scanUI.renderMatches();
assert.match(elements.matchList.innerHTML, /<button type="button" class="match-row active"[^>]*aria-pressed="true"/, 'selected result is a native keyboard reachable button');
assert.match(elements.matchList.innerHTML, /查看行情 \/ 跳转/, 'result has an explicit navigation action');
assert.match(elements.matchList.innerHTML, /规则 R-1 v1/, 'result shows its rule version');
assert.equal(elements.matchPosition.textContent, '1 / 1');
assert.equal(elements.matchCount.textContent, '当前筛选 1 条 / 本次扫描 1 条');
assert.equal(scanState.datasetMeta.source, 'frozen-source', 'jump does not substitute current /api/bars');
assert.equal(elements.feedbackFit.value, 'mismatch', 'saved human feedback is restored into the form');
assert.equal(elements.feedbackNote.value, 'reviewed note');
assert.equal(elements.feedbackContextNote.value, 'context note');
assert.equal(scanUI.scanFeedbackFor('M-1').revision, 2, 'latest feedback wins across revision history');
const reviewMatches=['A','B','C','D','E'].map(id=>({...match,match_id:'MATCH-'+id,symbol:'MATCH-'+id}));
scanState.scanMatches=reviewMatches;
scanState.scanFeedback=[
  {match_id:'MATCH-A',revision:1,pattern_fit:'match'},
  {match_id:'MATCH-B',revision:1,pattern_fit:'match'},
  {match_id:'MATCH-C',revision:1,pattern_fit:'pending',note:'notes only'},
  {match_id:'MATCH-D',revision:1,pattern_fit:'pending',outcome:'failure'},
  {match_id:'MATCH-E',revision:1,pattern_fit:'match'},
  {match_id:'MATCH-E',revision:2,pattern_fit:'pending'},
];
elements.matchFilter.value='reviewed';
assert.deepEqual(scanUI.visibleMatches().map(x=>x.match_id),['MATCH-A','MATCH-B','MATCH-D'],'either explicit axis marks the latest feedback as reviewed');
elements.matchFilter.value='unreviewed';
assert.deepEqual(scanUI.visibleMatches().map(x=>x.match_id),['MATCH-C','MATCH-E'],'notes-only and latest reset-to-pending are unreviewed');
assert.equal(scanUI.nextUnreviewedOutcome(reviewMatches,'MATCH-C',scanState.scanFeedback,new Set(scanUI.visibleMatches().map(x=>x.match_id))),'MATCH-E','auto-next keeps its outcome axis while respecting the combined unreviewed filter');
scanState.activeMatchId='MATCH-C';
scanState.scanFeedback.push({match_id:'MATCH-C',revision:2,pattern_fit:'uncertain'});
elements.matchFilter.value='all';
scanUI.renderMatches();
assert.match(elements.matchList.innerHTML,/match-review-badge reviewed/,'evaluated badge has the reviewed state class');
assert.match(elements.matchList.innerHTML,/match-review-badge pending/,'unevaluated badge has the pending queue state class');
elements.matchFilter.value='unreviewed';
assert.equal(scanUI.matchNavigationTarget(1),'MATCH-E','next navigation advances in original scan order after the active match disappears from the current filter');
elements.matchFilter.value='all';
scanState.scanMatches=[match];
scanState.scanFeedback=[{match_id:'M-1',revision:1,pattern_fit:'match',note:'older note'},{match_id:'M-1',revision:2,pattern_fit:'mismatch',note:'reviewed note',box_notes:{context:'context note'}}];
scanState.activeMatchId='M-1';
scanUI.renderMatches();
scanState.scanMatches.push({ ...match, match_id: 'M-2', symbol: 'FAIL' });
responses.push({ url: `${base}/scans/RUN-1/matches/M-2/dataset`, ok: false, status: 500, statusText: 'Server Error', bodyOut: { error: 'fixture failure' } });
await scanUI.showScanMatch('M-2');
assert.equal(scanState.activeMatchId, 'M-1', 'a failed jump preserves the prior selection');
assert.equal(scanState.datasetId, 'D-1', 'a failed jump preserves the prior frozen chart');
assert.equal(scanState.loadingMatchId, null, 'failed loading state is cleared');
assert.match(elements.toast.textContent, /冻结行情加载失败/, 'failed jump reports the load error');
assert.equal(scanState.dirty, true, 'manual draft remains marked dirty in evidence mode');
assert.equal(scanState.draft.context_note, 'keep this manual draft');
assert.equal(elements.saveSampleBtn.disabled, true, 'AI evidence cannot be silently saved as a manual sample');

elements.feedbackNote.value = 'temporary unsaved';
scanState.feedbackDirty = true;
assert.equal(scanUI.guardFeedback(), false, 'unsaved feedback blocks switching without a native modal');
assert.match(elements.toast.textContent, /请先保存复核，或放弃本次修改后再切换/);
assert.equal(scanUI.discardFeedbackEdits(), true, 'discard restores the latest persisted revision');
assert.equal(elements.feedbackNote.value, 'reviewed note');
assert.equal(scanState.feedbackDirty, false);
elements.feedbackFit.value = 'match';
elements.feedbackNote.value = 'carry revision';
elements.feedbackContextNote.value = 'rechecked context';
scanState.feedbackDirty = true;
responses.push({ url: `${base}/scans/RUN-1/matches/M-1/feedback`, method: 'POST', body: { pattern_fit: 'match', note: 'carry revision', box_notes: { context: 'rechecked context', entry_ma: '', entry_candles: '', exit_ma: '', exit_candles: '' }, expected_revision: 2 }, bodyOut: { feedback: { match_id: 'M-1', revision: 3, pattern_fit: 'match', note: 'carry revision', box_notes: { context: 'rechecked context' } }, summary: { reviewed: 1, total: 1, match: 1, mismatch: 0, uncertain: 0, pending: 0, agreement_rate: 1 } } });
responses.push({ url: `${base}/scans/RUN-1`, bodyOut: { run: scanState.activeRun, matches: [{ ...match, fingerprint: 'FP-M1', queue_state: 'reviewed', review_revision: 3 }], feedback: [...scanState.scanFeedback, { match_id: 'M-1', revision: 3, pattern_fit: 'match', note: 'carry revision', box_notes: { context: 'rechecked context' } }], summary: { reviewed: 1, total: 1, match: 1, mismatch: 0, uncertain: 0, pending: 0, queue_counts: { pending: 0, reviewed: 1, skipped: 0 }, agreement_rate: 1 } } });
await scanUI.saveMatchFeedback();
assert.equal(scanUI.scanFeedbackFor('M-1').revision, 3, 'feedback revision is retained in client state');
assert.equal(scanState.scanFeedback.filter(f=>f.match_id==='M-1').length, 3, 'earlier human feedback revisions remain available');
assert.equal(scanState.feedbackDirty, false);
elements.feedbackNote.value = '仅记录观察依据';
scanState.feedbackDirty = true;
scanState.feedbackFitDirty = false;
scanState.autoNextOutcome = true;
responses.push({ url: `${base}/scans/RUN-1/matches/M-1/feedback`, method: 'POST', body: { note: '仅记录观察依据', box_notes: { context: 'rechecked context', entry_ma: '', entry_candles: '', exit_ma: '', exit_candles: '' }, expected_revision: 3 }, bodyOut: { feedback: { match_id: 'M-1', revision: 4, note: '仅记录观察依据', box_notes: { context: 'rechecked context' } }, summary: { reviewed: 1, total: 1, match: 1, mismatch: 0, uncertain: 0, pending: 0, agreement_rate: 1 } } });
responses.push({ url: `${base}/scans/RUN-1`, bodyOut: { run: scanState.activeRun, matches: [{ ...match, fingerprint: 'FP-M1', queue_state: 'reviewed', review_revision: 4 }], feedback: [...scanState.scanFeedback, { match_id: 'M-1', revision: 4, note: '仅记录观察依据', box_notes: { context: 'rechecked context' } }], summary: { reviewed: 1, total: 1, match: 1, mismatch: 0, uncertain: 0, pending: 0, queue_counts: { pending: 0, reviewed: 1, skipped: 0 }, agreement_rate: 1 } } });
await scanUI.saveMatchFeedback(null, { allowNext: false, omitPatternFit: true });
assert.equal(scanUI.scanFeedbackFor('M-1').revision, 4, 'quick review notes save as a new feedback revision');
assert.equal(scanState.activeMatchId, 'M-1', 'saving a note never advances to another hit');
assert.equal(scanState.feedbackDirty, false);
scanUI.clearScanEvidence(true);
assert.equal(scanState.datasetMeta.source, 'before-evidence', 'leaving scan mode restores the previous chart dataset');
assert.equal(scanState.datasetId, 'D-LIVE');
assert.equal(scanState.draft.context_note, 'keep this manual draft', 'leaving scan mode restores the manual draft');

const evolutionMatch = {
  match_id: 'EVO-1', run_id: 'RUN-EVO', schema: 'research.evolution-rule/v1', rule_id: 'ER-1', rule_version: 'v1',
  contract_id: 'vendor:ABC1', symbol: 'ABC1', timeframe: '5m', dataset_id: 'D-EVO', orientation: 'down', confirmation_time: 180,
  overall_range: { start_time: 60, end_time: 240, low: 8, high: 12 },
  stages: [{ id: 'pullback', name: '回调', confirmation_time: 120, box: { start_time: 60, end_time: 120, low: 8, high: 11 } }, { id: 'restart', name: '再次启动', confirmation_time: 180, box: { start_time: 120, end_time: 240, low: 9, high: 12 } }],
};
scanState.strategy = { id: 'STR-TEST', purpose: 'evolution' };
scanState.activeRun = { run_id: 'RUN-EVO', status: 'completed' };
scanState.scanMatches = [evolutionMatch];
scanState.scanFeedback = [];
const frozenEvolution = { dataset_id: 'D-EVO', source: 'evolution-frozen', bars: frozen.bars };
responses.push({ url: `${base}/scans/RUN-EVO/matches/EVO-1/dataset`, bodyOut: { dataset: frozenEvolution, match: evolutionMatch } });
responses.push({ url: `${base}/review-progress`, method: 'PUT', bodyOut: { review_progress: { run_id: 'RUN-EVO', match_id: 'EVO-1', filter: 'pending' } } });
await scanUI.showScanMatch('EVO-1');
assert.match(elements.matchDetail.innerHTML, /<details class="match-machine-details"><summary>机器特征、条件、框坐标与质量细节（默认收起）<\/summary>[\s\S]*overall_range/,'machine detail remains available inside collapsed details');
assert.match(elements.evolutionFeedbackNotes.innerHTML, /data-evolution-feedback-key="stage:pullback"/);
assert.match(elements.evolutionFeedbackNotes.innerHTML, /data-evolution-feedback-key="stage:restart"/);
assert.match(elements.matchDetail.innerHTML, /最早确认时间/);
elements.evolutionFeedbackInputs = [
  { dataset: { evolutionFeedbackKey: 'overall_range' }, value: '总范围复核' },
  { dataset: { evolutionFeedbackKey: 'stage:pullback' }, value: '回调已确认' },
  { dataset: { evolutionFeedbackKey: 'stage:restart' }, value: '启动已确认' },
];
elements.feedbackFit.value = 'uncertain';
elements.feedbackNote.value = '阶段顺序合理，局部边界待确认';
responses.push({
  url: `${base}/scans/RUN-EVO/matches/EVO-1/feedback`, method: 'POST',
  body: { pattern_fit: 'uncertain', note: '阶段顺序合理，局部边界待确认', box_notes: { overall_range: '总范围复核', 'stage:pullback': '回调已确认', 'stage:restart': '启动已确认' }, expected_revision: 0 },
  bodyOut: { feedback: { match_id: 'EVO-1', revision: 1, pattern_fit: 'uncertain', note: '阶段顺序合理，局部边界待确认', box_notes: { overall_range: '总范围复核', 'stage:pullback': '回调已确认', 'stage:restart': '启动已确认' } }, summary: { reviewed: 1, total: 1, match: 0, mismatch: 0, uncertain: 1, pending: 0, agreement_rate: null } },
});
responses.push({ url: `${base}/scans/RUN-EVO`, bodyOut: { run: scanState.activeRun, matches: [{ ...evolutionMatch, fingerprint: 'FP-EVO1', queue_state: 'reviewed', review_revision: 1 }], feedback: [{ match_id: 'EVO-1', revision: 1, pattern_fit: 'uncertain', note: '阶段顺序合理，局部边界待确认', box_notes: { overall_range: '总范围复核', 'stage:pullback': '回调已确认', 'stage:restart': '启动已确认' } }], summary: { reviewed: 1, total: 1, match: 0, mismatch: 0, uncertain: 1, pending: 0, queue_counts: { pending: 0, reviewed: 1, skipped: 0 }, agreement_rate: null } } });
await scanUI.saveMatchFeedback();
assert.equal(scanUI.scanFeedbackFor('EVO-1').box_notes['stage:restart'], '启动已确认', 'evolution review saves notes against backend stage IDs');

scanState.contracts=tianqinCatalog.map(item=>({...item,series_kind:'weighted_index'}));scanState.knownGroups=new Set();scanState.collapsedGroups=new Set([JSON.stringify(['source','tianqin'])]);const reclassifiedCatalog=tianqinCatalog.map(item=>({...item,series_kind:item.symbol==='CZCE.SA701'?'futures_contract':'weighted_index'}));responses.push({url:'/api/catalog',bodyOut:{contracts:reclassifiedCatalog,timeframes:[]}});assert.equal(await scanUI.refreshCatalog({automatic:true}),true,'metadata-only series kind changes trigger automatic catalog refresh');assert.equal(scanUI.tianqinSeriesKind(scanState.contracts.find(item=>item.symbol==='CZCE.SA701')),'futures_contract');assert.ok(!elements.contractList.innerHTML.includes('source-group-items" hidden'),'metadata-only reclassification leaves new sections expanded');
scanState.contracts=[];scanState.knownGroups=new Set();scanState.collapsedGroups=new Set([JSON.stringify(['source','tianqin'])]);responses.push({url:'/api/catalog',bodyOut:{contracts:tianqinCatalog,timeframes:[]}});await scanUI.refreshCatalog({automatic:true});assert.equal((elements.contractList.innerHTML.match(/source-group-items[^>]*hidden/g)||[]).length,0,'catalog refresh initializes both versioned Tianqin groups expanded despite the legacy preference');
scanState.scanEvidence = { match, dataset: frozen };
scanState.datasetMeta = frozen;
scanState.contracts = [scanState.contract];
responses.push({ url: '/api/catalog', bodyOut: { contracts: [{ ...scanState.contract, versions: ['new'] }], timeframes: [{ id: '5m' }] } });
await scanUI.refreshCatalog({ automatic: true });
assert.equal(scanState.scanEvidence.dataset.dataset_id, 'D-1', 'periodic catalog refresh leaves frozen evidence selected');
assert.equal(scanState.datasetMeta.source, 'frozen-source');
const historyBars = [{ time: 100, open: 1, high: 2, low: 0.5, close: 1 }, { time: 200, open: 1, high: 3, low: 1, close: 2 }];
const historyChart = { marker: 'historical-chart', remove() {}, timeScale: () => ({ getVisibleLogicalRange: () => ({ from: 0, to: 1 }) }) };
const historyContract = { id: 'vendor:ABC1', symbol: 'ABC1', timeframes: ['1m', '5m'], versions: ['old'] };
scanState.scanEvidence = null;
scanState.contract = historyContract;
scanState.contracts = [historyContract, sameProductTianqin];
scanState.timeframes = ['1m', '5m'];
scanState.timeframe = '5m';
scanState.bars = historyBars;
scanState.chart = historyChart;
scanState.datasetMeta = { source: 'live-history', dataset_id: 'D-HISTORY' };
scanState.datasetId = 'D-HISTORY';
scanState.dirty = false;
scanState.editingId = null;
scanState.draft.context_note = '';
responses.push({ url: '/api/catalog', bodyOut: { contracts: [{ ...historyContract, versions: ['new'] }, sameProductTianqin], timeframes: [{ id: '1m' }, { id: '5m' }] } });
await scanUI.refreshCatalog({ automatic: true });
assert.equal(scanState.chart, historyChart, 'automatic catalog refresh preserves the current chart object');
assert.equal(scanState.bars, historyBars, 'automatic catalog refresh preserves the loaded historical bars');
assert.equal(scanState.contract, historyContract, 'automatic catalog refresh does not replace the current contract object');
assert.equal(scanState.timeframe, '5m', 'automatic catalog refresh preserves the selected timeframe');
assert.deepEqual(Array.from(scanState.timeframes), ['1m', '5m'], 'automatic catalog refresh preserves timeframe choices');
assert.equal(scanState.datasetMeta.dataset_id, 'D-HISTORY', 'automatic catalog refresh preserves the selected dataset metadata');
assert.deepEqual(responses, [], 'automatic catalog refresh performs no bars request');
scanState.dirty = true;
scanState.editingId = 'SAMPLE-EDIT';
scanState.draft.context_note = 'manual edits stay in progress';
const editingDraft = scanState.draft;
responses.push({ url: '/api/catalog', bodyOut: { contracts: [{ ...historyContract, versions: ['newer'] }, sameProductTianqin], timeframes: [{ id: '1m' }, { id: '5m' }] } });
await scanUI.refreshCatalog({ automatic: true });
assert.equal(scanState.dirty, true, 'automatic catalog refresh keeps dirty state');
assert.equal(scanState.editingId, 'SAMPLE-EDIT', 'automatic catalog refresh keeps the edited sample selected');
assert.equal(scanState.draft, editingDraft, 'automatic catalog refresh keeps the in-progress draft object');
scanState.dirty = false;
scanState.editingId = null;
scanState.draft.context_note = '';
scanState.sampleSaveInFlight = { sampleId: 'SAMPLE-SAVING' };
assert.equal(await scanUI.refreshCatalog({ automatic: true }), false, 'automatic catalog refresh is skipped while a sample save is already in flight');
scanState.sampleSaveInFlight = null;

let resolveCatalogDuringSave;
const regularFetchBeforeSaveRace = context.fetch;
const catalogBeforeSaveRace = scanState.contracts;
context.fetch = (url, options) => url === '/api/catalog'
  ? new Promise(resolve => { resolveCatalogDuringSave = resolve; })
  : regularFetchBeforeSaveRace(url, options);
const refreshDuringSave = scanUI.refreshCatalog({ automatic: true });
scanState.sampleSaveInFlight = { sampleId: 'SAMPLE-SAVE-STARTED-DURING-POLL' };
resolveCatalogDuringSave({ ok: true, status: 200, statusText: 'OK', async json() { return { contracts: [{ ...historyContract, versions: ['arrived-during-save'] }, sameProductTianqin], timeframes: [{ id: '1m' }, { id: '5m' }] }; } });
assert.equal(await refreshDuringSave, false, 'automatic catalog refresh checks save state again after its response arrives');
assert.equal(scanState.contracts, catalogBeforeSaveRace, 'a catalog response arriving during sample save does not update the visible contract list');
scanState.sampleSaveInFlight = null;
context.fetch = regularFetchBeforeSaveRace;

let resolveDelayedCatalog;
const regularFetch = context.fetch;
context.fetch = (url, options) => url === '/api/catalog'
  ? new Promise(resolve => { resolveDelayedCatalog = resolve; })
  : regularFetch(url, options);
scanState.contracts = [historyContract, sameProductTianqin, { id: 'vendor:XYZ1', symbol: 'XYZ1', timeframes: ['5m'], versions: ['v1'] }];
const delayedRefresh = scanUI.refreshCatalog({ automatic: true });
const chosenContract = scanState.contracts.find(x => x.id === 'vendor:XYZ1');
scanState.contract = chosenContract;
scanState.timeframes = ['5m'];
scanState.timeframe = '5m';
scanState.bars = [{ time: 500, open: 5, high: 6, low: 4, close: 5 }];
scanState.datasetId = 'D-XYZ';
scanState.dirty = true;
scanState.draft.context_note = 'drawn while catalog response was pending';
const delayedDraft = scanState.draft;
const delayedEvidence = { dataset: { dataset_id: 'D-FROZEN-LATE' } };
scanState.scanEvidence = delayedEvidence;
resolveDelayedCatalog({ ok: true, status: 200, statusText: 'OK', async json() { return { contracts: [historyContract, sameProductTianqin, { id: 'vendor:XYZ1', symbol: 'XYZ1', timeframes: ['5m'], versions: ['v2'] }], timeframes: [{ id: '5m' }] }; } });
await delayedRefresh;
context.fetch = regularFetch;
assert.equal(scanState.contract.id, 'vendor:XYZ1', 'a delayed catalog response does not switch away from the contract chosen while it was pending');
assert.equal(scanState.dirty, true, 'a delayed catalog response does not clear a draft started while it was pending');
assert.equal(scanState.draft, delayedDraft, 'a delayed catalog response preserves the in-progress draft');
assert.equal(scanState.scanEvidence, delayedEvidence, 'a delayed catalog response preserves frozen evidence');
assert.equal(scanState.datasetId, 'D-XYZ', 'a delayed catalog response leaves the selected contract dataset intact');
assert.deepEqual(responses, [], 'a delayed automatic catalog response does not request bars after the user changes contracts');

scanState.scanEvidence = null;
scanState.dirty = false;
scanState.editingId = null;
scanState.sampleSaveInFlight = null;
scanState.scanTab = 'samples';
const latestContract = scanState.contracts.find(x => x.id === scanState.contract.id);
responses.push({ url: '/api/catalog', bodyOut: { contracts: scanState.contracts, timeframes: [{ id: '5m' }] } });
responses.push({ url: '/api/bars?contract_id=vendor%3AXYZ1&timeframe=5m', bodyOut: { contract_id: 'vendor:XYZ1', timeframe: '5m', bars: [{ time: 600, open: 6, high: 7, low: 5, close: 6 }], dataset_id: 'D-MANUAL' } });
await scanUI.refreshCatalog();
assert.equal(scanState.datasetId, 'D-MANUAL', 'manual catalog refresh reloads the currently selected bars even when the catalog fingerprint is unchanged; requests: ' + requestedUrls.slice(-4).join(', '));
assert.equal(scanState.bars[0].time, 600, 'manual catalog refresh remains an explicit way to reload the current timeframe');
assert.equal(latestContract.id, scanState.contract.id);

scanState.contract = null;
scanState.contracts = [];
responses.push({ url: '/api/catalog', bodyOut: { contracts: [{ id: 'vendor:INIT', symbol: 'INIT', timeframes: ['1d'], versions: ['v1'] }], timeframes: [{ id: '1d' }] } });
responses.push({ url: '/api/bars?contract_id=vendor%3AINIT&timeframe=1d', bodyOut: { contract_id: 'vendor:INIT', timeframe: '1d', bars: [{ time: 700, open: 7, high: 8, low: 6, close: 7 }], dataset_id: 'D-INITIAL' } });
await scanUI.refreshCatalog();
assert.equal(scanState.contract.id, 'vendor:INIT', 'initial catalog loading still selects the first available contract');
assert.equal(scanState.datasetId, 'D-INITIAL', 'initial catalog loading still fetches its default timeframe');

scanState.strategy = { id: 'STR-TEST', purpose: 'entry' };
scanState.activeRun = { run_id: 'RUN-CURRENT', status: 'completed' };
scanState.scanMatches = [];
scanState.activeMatchId = null;
scanState.feedbackDirty = false;
scanState.reviewProgress = { run_id: 'RUN-CURRENT', match_id: null, filter: 'reviewed' };
scanState.lastReviewAction = { sid: 'STR-TEST', runId: 'RUN-OLD', matchId: 'M-UNDO', fingerprint: 'FP-UNDO', kind: 'feedback', expectedRevision: 10 };
elements.matchFilter.value = 'reviewed';
scanUI.renderMatches();
assert.equal(elements.undoDispositionBtn.disabled, false, 'undo remains enabled when there is no active queue item');
const undoFeedback = { match_id: 'M-UNDO', run_id: 'RUN-PRIOR', revision: 8, pattern_fit: 'mismatch', outcome: 'failure', note: 'restored two-axis review', box_notes: { context: 'prior context' } };
const undoMatch = { ...match, match_id: 'M-UNDO', run_id: 'RUN-OLD', fingerprint: 'FP-UNDO', review_revision: 11, queue_state: 'reviewed', latest_feedback: undoFeedback };
const undoBars = { dataset_id: 'D-UNDO', source: 'undo-frozen', bars: frozen.bars };
responses.push({ url: `${base}/review-progress`, method: 'PUT', body: { run_id: 'RUN-OLD', match_id: 'M-UNDO', filter: 'reviewed' }, bodyOut: { review_progress: { run_id: 'RUN-OLD', match_id: 'M-UNDO', filter: 'reviewed' } } });
responses.push({ url: `${base}/scans/RUN-OLD/matches/M-UNDO/disposition`, method: 'POST', body: { action: 'undo', expected_revision: 10 }, bodyOut: { disposition: { action: 'undo' } } });
responses.push({ url: `${base}/scans/RUN-OLD`, bodyOut: { run: { run_id: 'RUN-OLD', status: 'completed' }, matches: [undoMatch], effective_feedback: [undoFeedback], summary: { total: 1, queue_counts: { pending: 0, reviewed: 1, skipped: 0 } } } });
responses.push({ url: `${base}/scans/RUN-OLD/matches/M-UNDO/dataset`, bodyOut: { dataset: undoBars, match: undoMatch, feedback: undoFeedback } });
assert.equal(await scanUI.undoLastReviewAction(), true, 'undo uses its remembered match after the active match was cleared');
assert.equal(scanState.activeRun.run_id, 'RUN-OLD', 'undo reloads the originating scan');
assert.equal(scanState.activeMatchId, 'M-UNDO', 'undo jumps back to the action target; run=' + JSON.stringify(scanState.activeRun) + '; matches=' + JSON.stringify(scanState.scanMatches) + '; progress=' + JSON.stringify(scanState.reviewProgress) + '; responseQueue=' + JSON.stringify(responses.slice(0,2).map(x=>x.url)) + '; toast=' + elements.toast.textContent);
assert.equal(scanUI.scanFeedbackFor('M-UNDO').pattern_fit, 'mismatch', 'undo restores the prior shape axis');
assert.equal(scanUI.scanFeedbackFor('M-UNDO').outcome, 'failure', 'undo restores the prior outcome axis');
assert.equal(elements.feedbackFit.value, 'mismatch', 'the restored full feedback is shown in the form');
assert.equal(scanState.lastReviewAction, null, 'the undone action is no longer offered as the most recent action');

const firstPendingMatch = { ...match, match_id: 'M-FIRST-PENDING', fingerprint: 'FP-FIRST', review_revision: 0, queue_state: 'pending', latest_feedback: null };
scanState.reviewProgress = { run_id: 'RUN-FRESH', match_id: null, filter: 'pending' };
scanState.feedbackDirty = false;
elements.matchFilter.value = 'pending';
responses.push({ url: `${base}/scans/RUN-FRESH`, bodyOut: { run: { run_id: 'RUN-FRESH', status: 'completed' }, matches: [firstPendingMatch], effective_feedback: [], summary: { total: 1, queue_counts: { pending: 1, reviewed: 0, skipped: 0 } } } });
responses.push({ url: `${base}/scans/RUN-FRESH/matches/M-FIRST-PENDING/dataset`, bodyOut: { dataset: undoBars, match: firstPendingMatch, feedback: null } });
scanUI.setRightPane('match');
await scanUI.loadScanRun('RUN-FRESH', { restoreItem: true });
assert.equal(scanState.activeMatchId, 'M-FIRST-PENDING', 'a fresh pending queue opens its first item automatically');

// Leaving review between the frozen-dataset response and progress save must discard the late chart apply.
const raceMatch = { ...match, match_id: 'M-RACE', contract_id: 'tianqin:RACE', queue_state: 'pending', signal_time: undoBars.bars[0].time };
scanState.strategy = { id: 'STR-TEST', purpose: 'entry' };
scanState.activeRun = { run_id: 'RUN-RACE', status: 'completed' };
scanState.scanMatches = [raceMatch];
scanState.scanEvidence = null;
scanState.reviewCaptureSession = null;
scanState.activeMatchId = null;
scanState.rightPane = 'current';
scanState.feedbackDirty = false;
let resolveDatasetRace, resolveProgressRace;
const raceRequests = [];
context.fetch = url => new Promise(resolve => {
  raceRequests.push(url);
  if (url.endsWith('/matches/M-RACE/dataset')) resolveDatasetRace = () => resolve({ ok: true, status: 200, statusText: 'OK', async json() { return { dataset: { ...undoBars, dataset_id: 'D-RACE' }, match: raceMatch }; } });
  else if (url.endsWith('/review-progress')) resolveProgressRace = () => resolve({ ok: true, status: 200, statusText: 'OK', async json() { return { review_progress: { run_id: 'RUN-RACE', match_id: 'M-RACE', filter: 'pending' } }; } });
  else assert.fail(`unexpected delayed race request: ${url}`);
});
scanUI.setRightPane('match');
const pendingRaceMatch = scanUI.showScanMatch('M-RACE');
await Promise.resolve();
resolveDatasetRace();
await new Promise(resolve => setImmediate(resolve));
assert.equal(typeof resolveProgressRace, 'function', `the dataset response advances to the saved queue-position request; requests=${raceRequests.join(',')}; toast=${elements.toast.textContent}; mode=${scanState.rightPane}; loading=${scanState.loadingMatchId}`);
assert.equal(scanUI.setRightPane('current'), true, 'collect mode can cancel a match while its progress save is pending');
resolveProgressRace();
assert.equal(await pendingRaceMatch, false, 'a stale match response is rejected after returning to collect mode');
assert.equal(scanState.scanEvidence, null, 'the late response does not install frozen chart evidence');
assert.equal(scanState.rightPane, 'current');
assert.equal(scanState.loadingMatchId, null, 'cancelling a match clears the loading state');

// A paused poll cannot open a completed hit while collecting; explicit review entry then reloads it.
const pollMatch = { ...raceMatch, match_id: 'M-POLL', contract_id: 'tianqin:POLL', queue_state: 'pending' };
scanState.activeRun = { run_id: 'RUN-POLL', status: 'running' };
scanState.scanRuns = [{ run_id: 'RUN-POLL', status: 'running' }];
scanState.scanMatches = [];
scanState.scanEvidence = null;
scanState.reviewCaptureSession = null;
scanState.reviewProgress = { run_id: 'RUN-POLL', match_id: null, filter: 'pending' };
scanState.rightPane = 'match';
let resolvePoll;
context.fetch = url => new Promise(resolve => {
  if (url.endsWith('/scans/RUN-POLL')) resolvePoll = () => resolve({ ok: true, status: 200, statusText: 'OK', async json() { return { run: { run_id: 'RUN-POLL', status: 'completed' }, matches: [pollMatch], effective_feedback: [], summary: { total: 1 } }; } });
  else assert.fail(`unexpected poll request: ${url}`);
});
const pendingPoll = scanUI.pollScan('RUN-POLL', scanState.scanRequestSeq);
await Promise.resolve();
assert.equal(scanUI.setRightPane('current'), true, 'collect mode pauses an in-flight review poll');
resolvePoll();
await pendingPoll;
assert.equal(scanState.scanEvidence, null, 'a late poll response cannot open a frozen chart in collect mode');
scanState.scanRuns = [{ run_id: 'RUN-POLL', status: 'completed' }];
context.fetch = async url => {
  const bodyOut = url.endsWith('/rules') ? { rules: [] }
    : url.endsWith('/scans') ? { runs: [{ run_id: 'RUN-POLL', status: 'completed' }] }
    : url.endsWith('/scans/RUN-POLL/matches/M-POLL/dataset') ? { dataset: { ...undoBars, dataset_id: 'D-POLL' }, match: pollMatch }
    : url.endsWith('/scans/RUN-POLL') ? { run: { run_id: 'RUN-POLL', status: 'completed' }, matches: [pollMatch], effective_feedback: [], summary: { total: 1 } }
    : null;
  assert.ok(bodyOut, `unexpected review-entry request: ${url}`);
  return { ok: true, status: 200, statusText: 'OK', async json() { return bodyOut; } };
};
assert.equal(await scanUI.enterMatchReview(), true, 're-entering review reloads a run after polling paused in collect mode');
assert.equal(scanState.activeMatchId, 'M-POLL', 'explicit review entry restores the pending hit from the refreshed run');

const strategyA = { id: 'STR-A', name: '策略A', folder: 'strategies/a', purpose: 'entry', latest_batch_id: null };
const strategyB = { id: 'STR-B', name: '策略B', folder: 'strategies/b', purpose: 'entry', latest_batch_id: null };
scanState.strategy = strategyA;
scanState.strategies = [strategyA, strategyB];
scanState.samples = [];
scanState.scanRuns = [];
elements.reviewedExportInfo.innerHTML = '策略B现有导出入口';
elements.mdResult.innerHTML = '策略B当前消息';
let resolveBatchRequest;
 context.fetch = (url, options = {}) => new Promise(resolve => {
  assert.equal(url, '/api/strategies/STR-A/research/refresh', 'research refresh updates the fixed strategy entry instead of creating a batch');
  assert.equal(options.method, 'POST');
  resolveBatchRequest = () => resolve({ ok: true, status: 200, statusText: 'OK', async json() { return { strategy_id: 'STR-A', refreshed: true, paths: { current_research: { path: 'strategies/a/research.md' } } }; } });
});
const pendingGeneration = context.window.__ruleMatchTest.generateMarkdown({ fromScan: true });
await Promise.resolve();
scanState.strategy = strategyB;
resolveBatchRequest();
assert.equal(await pendingGeneration, false, 'late refresh response does not apply after the active strategy changes');
assert.equal(strategyA.latest_batch_id, null, 'refresh does not create a new batch identifier');
assert.equal(strategyB.latest_batch_id, null, 'completed batch never leaks its ID into the newly selected strategy');
assert.equal(elements.reviewedExportInfo.innerHTML, '策略B现有导出入口', 'late export response does not replace the new strategy panel');
assert.equal(elements.mdResult.innerHTML, '策略B当前消息', 'late export response does not show the old strategy main Markdown');
assert.doesNotMatch(elements.toast.textContent, /策略A/,'a stale response does not announce an update for a strategy that is no longer selected');
assert.match(appSource, /matchDetail/, 'machine details have a dedicated view');
assert.match(appSource.match(/async function startRuleScan\([\s\S]*?function guardFeedback/)[0], /buildTargets/);
assert.match(appSource, /async function refreshScanDateBounds\(\)/, 'scan date defaults come from a dedicated read-only lookup');
assert.match(appSource.match(/async function refreshScanDateBounds\([\s\S]*?async function startRuleScan/)[0], /api\('\/api\/scan-date-bounds\?targets='/, 'date bounds cover the full selected target set');
assert.match(appSource.match(/async function refreshScanDateBounds\([\s\S]*?async function startRuleScan/)[0], /scanDateManual\.from|scanDateManual\.to/, 'manual date overrides are kept');
assert.match(appSource, /function localDateInputValue\(seconds\)/, 'date defaults use backend bar timestamps');

assert.doesNotMatch(appSource.match(/async function startRuleScan\([\s\S]*?function guardFeedback/)[0], /confirmDiscard|window\.confirm/);
assert.doesNotMatch(appSource.match(/async function showScanMatch\([\s\S]*?function navigateMatch/)[0], /window\.confirm/);

// Out-of-order strategy detail responses must not replace the most recently selected strategy.
const strategyAForRace = { id: 'STR-A-RACE', name: 'A', purpose: 'entry' };
const strategyBForRace = { id: 'STR-B-RACE', name: 'B', purpose: 'entry' };
scanState.strategies = [strategyAForRace, strategyBForRace];
scanState.strategy = { id: 'STR-OLD', purpose: 'entry' };
scanState.rightPane = 'current';
let resolveStrategyA, resolveStrategyResearch;
context.fetch = url => {
  if (url === '/api/strategies/STR-A-RACE') return new Promise(resolve => { resolveStrategyA = () => resolve({ ok: true, status: 200, statusText: 'OK', async json() { return { strategy: strategyAForRace, samples: [] }; } }); });
  if (url === '/api/strategies/STR-B-RACE') return Promise.resolve({ ok: true, status: 200, statusText: 'OK', async json() { return { strategy: strategyBForRace, samples: [] }; } });
  if (url === '/api/strategies/STR-B-RACE/reviewed-export') return Promise.resolve({ ok: true, status: 200, statusText: 'OK', async json() { return {}; } });
  if (url === '/api/strategies/STR-B-RACE/research') return new Promise(resolve => { resolveStrategyResearch = () => resolve({ ok: true, status: 200, statusText: 'OK', async json() { return { storage_epoch: 'E-RACE', review_progress: { run_id: 'RUN-SAVED', match_id: 'M-SAVED', filter: 'reviewed' } }; } }); });
  return Promise.reject(new Error(`unexpected strategy-selection request: ${url}`));
};
assert.equal(typeof context.window.__strategyFolderTest.selectStrategy, 'function', 'strategy selection is available to the VM behavior test');
const delayedStrategyA = context.window.__strategyFolderTest.selectStrategy('STR-A-RACE', { internal: true });
await Promise.resolve();
await context.window.__strategyFolderTest.selectStrategy('STR-B-RACE', { internal: true });
assert.equal(scanState.strategy.id, 'STR-B-RACE', 'the faster strategy selection is applied first');
assert.equal(context.window.localStorage.getItem('research-ui.last-strategy.v1'),'STR-B-RACE','the last successful strategy selection is still remembered');
resolveStrategyA();
assert.equal(await delayedStrategyA, false, 'the stale strategy detail response is discarded');
assert.equal(scanState.strategy.id, 'STR-B-RACE', 'late strategy A data cannot overwrite strategy B');

// A pending research initializer gates saved-run restoration; leaving for collect cancels that restore.
const waitingEntry = scanUI.enterMatchReview();
await Promise.resolve();
assert.equal(scanState.rightPane, 'match', 'review entry presents the requested mode while initialization is pending');
assert.equal(scanState.activeRun, null, 'review does not restore a run before research state is ready');
assert.equal(scanUI.setRightPane('current'), true, 'the user can return to collection while initialization is pending');
resolveStrategyResearch();
await scanState.researchInitPromise;
assert.equal(await waitingEntry, false, 'a review request canceled by collection does not resume afterward');
assert.equal(scanState.activeRun, null, 'the canceled entry leaves the saved queue untouched');
assert.equal(scanState.reviewProgress.run_id, 'RUN-SAVED');
assert.equal(scanState.reviewProgress.filter, 'reviewed');

// Re-entering review after initialization completes restores the saved reviewed queue and match.
const savedQueueMatch = { match_id: 'M-SAVED', queue_state: 'reviewed', contract_id: 'tianqin:SAVED', timeframe: '1d', signal_time: 10, symbol: 'SAVED' };
context.fetch = async url => {
  const bodyOut = url.endsWith('/rules') ? { rules: [] }
    : url.endsWith('/scans') ? { runs: [{ run_id: 'RUN-SAVED', status: 'completed' }] }
    : url.endsWith('/scans/RUN-SAVED/matches/M-SAVED/dataset') ? { dataset: { ...undoBars, dataset_id: 'D-SAVED' }, match: savedQueueMatch }
    : url.endsWith('/scans/RUN-SAVED') ? { run: { run_id: 'RUN-SAVED', status: 'completed' }, matches: [savedQueueMatch], effective_feedback: [], summary: { total: 1 } }
    : null;
  assert.ok(bodyOut, `unexpected saved-queue restore request: ${url}`);
  return { ok: true, status: 200, statusText: 'OK', async json() { return bodyOut; } };
};
assert.equal(await scanUI.enterMatchReview(), true, 'a later explicit review entry restores after initialization');
assert.equal(scanState.activeRun.run_id, 'RUN-SAVED');
assert.equal(scanState.reviewProgress.filter, 'reviewed', 'the saved queue filter is retained');
assert.equal(scanState.activeMatchId, 'M-SAVED', 'the saved reviewed match is restored');
// Saved-overlay behavior: composite identities survive dense aggregation, scope filtering is strict,
// and unknown/missing versions never project stale prices onto the active chart.
const overlayState=scanState;
const overlayLayer=elements.savedSampleLayer, overlayToggle=elements.showSavedAnnotations;
overlayToggle.checked=true;
overlayState.contract={id:'C-OVERLAY'};overlayState.timeframe='1d';overlayState.datasetId=null;overlayState.datasetMeta={time_basis:'unknown'};
overlayState.bars=[{time:1,close:10},{time:2,close:11}];
let priceCalls=[];
overlayState.chart={timeScale:()=>({width:()=>800,height:()=>30,timeToCoordinate:t=>100+(Number(t)-1)*100})};
overlayState.candle={priceToCoordinate:v=>{priceCalls.push(v);return 200-v;}};
overlayState.strategy={id:'STR-A'};overlayState.editingId=null;
overlayState.savedAnnotations=Array.from({length:12},(_,i)=>({contract_id:'C-OVERLAY',timeframe:'1d',strategy_id:i%2?'STR-A':'STR-B',strategy_name:i%2?'MA策略':'K线策略',direction:i%2?'long':'short',sample_id:i<2?'S0001':'S'+String(i+1).padStart(4,'0'),dataset_id:i===0?'':`D${i}`,time_basis:i===1?'unknown':'basis',context:{start_time:1,end_time:2,low:9,high:12},note:'fixture'})).concat([{contract_id:'OTHER',timeframe:'1d',strategy_id:'STR-X',sample_id:'OUT',context:{start_time:1,end_time:2,low:9,high:12}}]);
context.window.ResearchUI.drawSavedAnnotations();
assert.doesNotMatch(overlayLayer.innerHTML,/saved-annotation-status|saved-time-only|saved-frozen-box/,'unmapped saved geometry is omitted without a warning label or invented coordinates');
assert.doesNotMatch(overlayLayer.innerHTML,/data-saved-sample="OUT"/,'annotations from another contract are excluded');assert.doesNotMatch(overlayLayer.innerHTML,/data-saved-label="OUT"/,'labels from another contract are excluded');
assert.deepEqual(priceCalls,[],'unknown and missing versions never send saved prices to chart coordinates');
assert.doesNotMatch(overlayLayer.innerHTML,/saved-cluster|data-saved-cluster/,'dense history no longer adds purple sample or count labels');
// Focus filters geometry by both strategy and sample, while leaving all labels available.
overlayState.savedPreviewSample={...overlayState.savedAnnotations[0],id:'S0001'};
overlayState.savedAnnotationFocus={strategyId:'STR-A',sampleId:'S0001'};
context.window.ResearchUI.drawSavedAnnotations();
assert.doesNotMatch(overlayLayer.innerHTML,/saved-frozen-box/,'same sample ID in another strategy is excluded');
assert.match(overlayLayer.innerHTML,/data-saved-label="S0001"/,'labels stay available while focused');
overlayState.savedAnnotationFocus={strategyId:'STR-B',sampleId:'S0001'};
context.window.ResearchUI.drawSavedAnnotations();
assert.match(overlayLayer.innerHTML,/saved-frozen-box/,'selected preview remains visible');
overlayToggle.checked=false;context.window.ResearchUI.drawSavedAnnotations();
assert.match(overlayLayer.innerHTML,/saved-frozen-box/,'focused preview remains visible with history disabled');
assert.match(overlayLayer.innerHTML,/data-saved-label="S0001"/,'labels remain visible with history disabled');
overlayToggle.checked=true;overlayState.savedPreviewSample=null;overlayState.savedAnnotationFocus=null;
context.window.ResearchUI.drawSavedAnnotations();
// A repeated label click only restores the display, retaining an unsaved editor.
overlayState.mode=null;overlayState.maBrushDrag=null;overlayState.feedbackSaveInFlight=null;overlayState.loadingSampleId=null;overlayState.sampleSaveInFlight=null;overlayState.strategySelectionInFlight=false;overlayState.savedEditInFlight=false;overlayState.savedEditCommitting=false;overlayState.strategyDeletionInFlight=false;overlayState.loadingMatchId=null;overlayState.savedInPlaceEditSeq=0;overlayState.feedbackDirty=false;overlayState.savedAnnotationFocus={strategyId:'STR-A',sampleId:'S0001'};overlayState.draft.note='unsaved';overlayState.dirty=true;
assert.equal(await context.window.ResearchUI.editSavedSampleFromLabel('STR-A','S0001'),true);
assert.equal(overlayState.savedAnnotationFocus,null);assert.equal(overlayState.draft.note,'unsaved');assert.equal(overlayState.dirty,true);
overlayState.dirty=false;
const labelMarkup=overlayLayer.innerHTML;assert.match(labelMarkup,/class="saved-annotation-label sample-long"/,'long history labels use the sample-list red direction class');assert.match(labelMarkup,/class="saved-annotation-label sample-short"/,'short history labels use the sample-list green direction class');assert.match(labelMarkup,/data-saved-label="S0001"/,'history labels carry the sample identity for direct editing');assert.match(labelMarkup,/K线策略/,'history labels retain the full strategy name in the title');const labelLayout=context.window.ResearchUI.savedAnnotationLabelLayout([{anchorX:0,text:'one'},{anchorX:1,text:'two'},{anchorX:147,text:'three'}],148,90,()=>70,30,4);assert.equal(labelLayout[0].x,52,'bottom-lane tags reserve the lower-left chart attribution area');assert.equal(labelLayout[1].x,0,'upper lanes can use the lower-left space');assert.equal(labelLayout[1].lane,1,'labels move upward when the logo reservation blocks the bottom lane');assert.equal(labelLayout[2].lane,1,'labels use another bottom-up lane when the current row has no free position');assert.ok(labelLayout.every(item=>item.x>=0&&item.x+item.width<=148),'labels clamp to the right plot edge');assert.ok(labelLayout.every(item=>item.y>=0&&item.y+item.height<=90),'label lanes stay inside the plot bottom');const denseLayout=context.window.ResearchUI.savedAnnotationLabelLayout([{sample:{id:'A'},anchorX:20,text:'A\nA'},{sample:{id:'B'},anchorX:20,text:'B\nB'},{sample:{id:'C'},anchorX:20,text:'C\nC'}],60,64,()=>58,30,4);assert.equal(denseLayout.length,1,'dense labels collapse into an overflow chooser when the reserved lane leaves no room');assert.equal(denseLayout[0].isOverflow,true,'dense labels expose an overflow chooser instead of overlapping');assert.equal(denseLayout[0].overflowSamples.length,3,'overflow retains every displaced sample identity');assert.ok(denseLayout.every(item=>item.y>=0&&item.y+item.height<=64),'dense labels stay within a short plot');assert.ok(denseLayout.every(item=>item.lane!==0||item.x>=48),'dense labels never cover the bottom-left attribution area');overlayToggle.checked=false;overlayState.savedAnnotations=Array.from({length:12},(_,i)=>({contract_id:'C-OVERLAY',timeframe:'1d',strategy_id:'STR-A',strategy_name:'MA策略',sample_id:'OFF-'+i,direction:'long',context:{start_time:1,end_time:2,low:9,high:12}}));overlayState.savedPreviewSample=null;overlayState.savedAnnotationGeometryCache.clear();const overlayChartBeforeOff=overlayState.chart;Object.defineProperty(overlayLayer,'clientHeight',{configurable:true,value:64});overlayState.chart={timeScale:()=>({width:()=>60,height:()=>0,timeToCoordinate:t=>Number(t)===1?5:50})};let offToggleRequests=0;const offToggleSavedFetch=context.fetch;context.fetch=async()=>{offToggleRequests++;throw new Error('unexpected geometry request while hidden');};context.window.ResearchUI.drawSavedAnnotations();assert.match(overlayLayer.innerHTML,/data-saved-overflow=/,'overflow remains available while history geometry is hidden');assert.equal(overlayState.savedLabelOverflowSamples.length,12,'overflow chooser retains every visible sample while history geometry is hidden');assert.match(overlayLayer.innerHTML,/data-saved-overflow=/,'unchecking history geometry keeps the visible sample labels in the overflow chooser');assert.doesNotMatch(overlayLayer.innerHTML,/saved-frozen-box/,'unchecking history geometry hides saved boxes');assert.equal(offToggleRequests,0,'unchecking history geometry does not request annotation geometry');assert.equal(overlayState.savedAnnotationGeometryCache.size,0,'hidden geometry does not populate the annotation cache');context.fetch=offToggleSavedFetch;Object.defineProperty(overlayLayer,'clientHeight',{configurable:true,value:500});overlayState.chart=overlayChartBeforeOff;overlayToggle.checked=true;overlayState.savedAnnotationGeometryCache.clear();overlayState.savedAnnotations=[{contract_id:'C-OVERLAY',timeframe:'1d',strategy_id:'STR-A',strategy_name:'策略😀ABC',sample_id:'EDITING',direction:'long',main_judgment_time:1}];overlayState.strategy={id:'STR-A'};overlayState.rightPane='saved';overlayState.editingId='EDITING';overlayToggle.checked=false;context.window.ResearchUI.drawSavedAnnotations();assert.match(overlayLayer.innerHTML,/策略😀AB<\/text>/,'labels truncate strategy names by Unicode code point');assert.match(overlayLayer.innerHTML,/data-saved-label="EDITING"/,'the sample being edited keeps its label while its saved geometry is skipped');overlayState.editingId=null;overlayToggle.checked=true;overlayState.datasetId='D-GOOD';overlayState.datasetMeta={time_basis:'utc-close'};priceCalls=[];
overlayState.savedAnnotations=[
  {contract_id:'C-OVERLAY',timeframe:'1d',strategy_id:'STR-A',sample_id:'MATCH',dataset_id:'D-GOOD',time_basis:'utc-close',context:{start_time:1,end_time:2,low:9,high:12}},
  {contract_id:'C-OVERLAY',timeframe:'1d',strategy_id:'STR-B',sample_id:'NULL-PRICE',dataset_id:'D-GOOD',time_basis:'utc-close',context:{start_time:1,end_time:2,low:null,high:null}}
];
context.window.ResearchUI.drawSavedAnnotations();
assert.deepEqual(priceCalls,[],'the lightweight sample list does not project saved prices before frozen geometry is fetched');
const verifySavedGeometry=context.window.ResearchUI.savedGeometryMatchesBars;
const geometrySample={sample_id:'MATCH',revision:1,updated_at:'now',contract_id:'C-OVERLAY',timeframe:'1d'};
const dependencyBars=overlayState.bars.map(bar=>({time:bar.time,open:null,high:null,low:null,close:bar.close,is_complete:null,gap_before:null}));
const verifiedGeometry={sample_id:'MATCH',revision:1,updated_at:'now',contract_id:'C-OVERLAY',timeframe:'1d',time_basis:'utc-close',dependencies:[{start_time:1,end_time:2,bars:dependencyBars}]};
assert.equal(verifySavedGeometry(verifiedGeometry,geometrySample,new Map(overlayState.bars.map((bar,index)=>[String(bar.time),index]))),true,'frozen local bars verify when all required values match');
const changedGeometry=structuredClone(verifiedGeometry);changedGeometry.dependencies[0].bars[0].close=999;
assert.equal(verifySavedGeometry(changedGeometry,geometrySample,new Map(overlayState.bars.map((bar,index)=>[String(bar.time),index]))),false,'a changed close invalidates frozen geometry');
const appendedBars=[...overlayState.bars,{time:3,close:12}];overlayState.bars=appendedBars;
assert.equal(verifySavedGeometry(verifiedGeometry,geometrySample,new Map(appendedBars.map((bar,index)=>[String(bar.time),index]))),true,'bars appended outside the local dependency window remain compatible');
const insertedBars=[overlayState.bars[0],{time:1.5,close:11},overlayState.bars[1],overlayState.bars[2]];
overlayState.bars=insertedBars;
assert.equal(verifySavedGeometry(verifiedGeometry,geometrySample,new Map(insertedBars.map((bar,index)=>[String(bar.time),index]))),false,'an inserted bar inside a frozen dependency window invalidates geometry');
// One mismatch is fetched once, cached by strategy/sample revision, and never retried on redraw.
overlayState.bars=[{time:1,close:10},{time:2,close:11}];overlayState.savedAnnotations=[{...geometrySample,strategy_id:'STR-A',dataset_id:'D-GOOD',time_basis:'utc-close',context:{start_time:1,end_time:2,low:9,high:12}}];
overlayState.savedAnnotationGeometryCache.clear();let geometryFetches=0;
context.fetch=async url=>{
  geometryFetches++;
  return {
    ok:true,status:200,statusText:'OK',
    json:async()=>({
      ...verifiedGeometry,sample_id:'MATCH',contract_id:'C-OVERLAY',timeframe:'1d',time_basis:'utc-close',
      geometry:{context:{start_time:1,end_time:2,low:9,high:12,note:'saved bounds'},main_judgment_time:2,ma_segments:[{id:'FROZEN-MA',period:3,start_time:1,end_time:3,semantic_role:'pullback_end_evidence',display_points:[{time:1,value:10,gap_before:false},{time:2,value:11,gap_before:false},{time:3,value:12,gap_before:false}]}]},
      dependencies:[{start_time:1,end_time:2,bars:[{...dependencyBars[0],close:999},{...dependencyBars[1],close:22}]}]
    })
  };
};
context.window.ResearchUI.drawSavedAnnotations();context.window.ResearchUI.drawSavedAnnotations();
await new Promise(resolve=>setImmediate(resolve));

context.window.ResearchUI.drawSavedAnnotations();
assert.equal(geometryFetches,1,'a dependency mismatch does not trigger an annotation request loop');
assert.doesNotMatch(overlayLayer.innerHTML,/历史行情不可核验|历史行情有差异|saved-cluster|data-saved-cluster/,'a data-window mismatch does not hide mapped saved geometry behind text labels');
assert.match(overlayLayer.innerHTML,/class="saved-frozen-box context-box"/,'saved K-box prices are projected from frozen annotation geometry even when dependency bars differ');
assert.match(overlayLayer.innerHTML,/class="saved-frozen-ma"[^>]*d="M 100 190 L 200 189/,'frozen MA display points map by their real timestamps and saved values');
assert.doesNotMatch(overlayLayer.innerHTML,/L 300(?:\s|$)/,'an MA point whose timestamp is absent from the live chart is not assigned a fabricated coordinate');
assert.ok(priceCalls.includes(10)&&priceCalls.includes(11),'frozen MA values, not recomputed live averages, reach chart coordinates');
assert.match(overlayLayer.innerHTML,/class="saved-main-judgment-point" cx="200" cy="178"/,'the judgment marker uses its frozen close, not a changed live close');
overlayState.strategySelectionInFlight=true;
assert.equal(await context.window.ResearchUI.editSavedSampleFromDialog('STR-A','MATCH'),false,'sample edit is refused while strategy selection is in flight');
overlayState.strategySelectionInFlight=false;
// Selecting a saved sample loads its frozen bars and full annotation record without a dialog.
const savedDialog=elements.savedSampleDialog,savedStatus=elements.savedChartStatus;
savedDialog.open=false;const savedState=strategyFolderUI.getState();savedState.rightPane='saved';savedState.strategy={id:'STR-A',purpose:'entry'};savedState.chart=null;savedState.strategySelectSeq=0;savedState.modeEpoch=0;savedState.savedBrowseOrigin=null;savedState.savedPreviewSample=null;savedState.pendingSavedSample=null;savedState.dirty=true;savedState.draft.context={start_time:1,end_time:2,low:1,high:2};
const draftBefore=JSON.stringify(savedState.draft);
const frozenSample={id:'S-1',revision:1,contract_id:'X.CZC',timeframe:'1d',dataset_id:'fixture',time_basis:'utc-close',main_judgment_time:20,entry_time:30,context:{start_time:10,end_time:30,low:1,high:4,note:'background'},entry_ma:{start_time:20,end_time:30,low:2,high:3,note:'MA box'},ma_segments:[{period:2,start_time:20,end_time:30,semantic_role:'pullback_end_evidence',note:'segment',display_points:[{time:20,value:2,gap_before:false},{time:30,value:3,gap_before:true}]},{period:2,start_time:10,end_time:20,semantic_role:'trend_context',note:'continuous',display_points:[{time:10,value:1,gap_before:false},{time:20,value:2,gap_before:false}]}],note:'sample note'};
context.fetch=async url=>({ok:true,status:200,statusText:'OK',json:async()=>url.includes('/dataset')?{dataset_snapshot:{dataset_id:'fixture',time_basis:'utc-close',bars:[{time:10,open:2,high:3,low:1,close:2},{time:20,open:2,high:4,low:1,close:3},{time:30,open:3,high:4,low:2,close:4}]}}:{sample:frozenSample,strategy:{id:'STR-A',name:'fixture'}}});
const loadedSaved=await context.window.ResearchUI.openSavedSample('STR-A','S-1');assert.equal(loadedSaved,true,'saved sample direct load succeeds: '+elements.toast.textContent);
assert.equal(savedDialog.open,false,'direct sample loading leaves the detail dialog closed');
assert.equal(savedState.datasetId,'fixture','frozen dataset replaces the chart data');
assert.equal(savedState.savedPreviewSample.context.note,'background','frozen boxes and their notes are retained');
assert.equal(savedState.savedPreviewSample.entry_ma.note,'MA box','non-MA annotations are retained');
assert.equal(savedState.savedPreviewSample.main_judgment_time,20,'judgment points remain available for the saved overlay');
assert.equal(savedState.savedPreviewSample.ma_segments[0].note,'segment','MA annotations are retained');
assert.equal(JSON.stringify(savedState.draft),draftBefore,'loading frozen samples preserves the unsaved editor draft');
assert.equal(savedState.pendingSavedSample.sample.id,'S-1','editing still requires the separate current-sample action');
const savedBarsBeforeCancel=JSON.stringify(savedState.bars),savedDraftBeforeCancel=JSON.stringify(savedState.draft),savedEditingBeforeCancel=savedState.editingId;elements.sampleNote.value='temporary unsaved note';savedState.dirty=true;savedState.editingId='DRAFT-1';savedState.pendingSavedSample={strategyId:'STR-A',sampleId:'S-1',sample:frozenSample,dataset:{dataset_snapshot:{bars:[{time:99,close:99}]}}};context.window.confirm=()=>false;assert.equal(await context.window.ResearchUI.enterPendingSavedSampleOnCurrent(),false,'declining the discard prompt blocks entering sample edit');assert.equal(savedState.rightPane,'saved','declined edit leaves the saved-sample view active');assert.equal(savedState.editingId,'DRAFT-1','declined edit preserves the current editor identity');assert.equal(elements.sampleNote.value,'temporary unsaved note','declined edit keeps the unsaved note');assert.equal(JSON.stringify(savedState.bars),savedBarsBeforeCancel,'declined edit keeps the browsed frozen chart');assert.equal(JSON.stringify(savedState.draft),savedDraftBeforeCancel,'declined edit keeps the current draft');context.window.confirm=()=>true;
elements.showSavedAnnotations.checked=false;savedState.savedPreviewSample={...frozenSample,strategy_id:'STR-A',contract_id:'X.CZC',timeframe:'1d'};savedState.chart={timeScale:()=>({width:()=>800,height:()=>30,timeToCoordinate:t=>100+(Number(t)-10)*10})};savedState.candle={priceToCoordinate:v=>200-Number(v)};context.window.ResearchUI.drawSavedAnnotations();assert.equal((elements.savedSampleLayer.innerHTML.match(/saved-frozen-ma-dot[^>]*data-ma-period="2"/g)||[]).length,2,'frozen display points split into visible single-point highlights at a data gap');assert.match(elements.savedSampleLayer.innerHTML,/class="saved-frozen-ma"[^>]*d="M 100\.0 199\.0 L 200\.0 198\.0"/,'a contiguous frozen MA segment keeps its exact path geometry');assert.doesNotMatch(elements.savedSampleLayer.innerHTML,/class="saved-frozen-ma"[^>]*d="[^"]*300\.0/,'a frozen MA path never crosses the flagged data gap');
elements.showSavedAnnotations.checked=true;savedState.savedAnnotations=[{...frozenSample,strategy_id:'STR-A',sample_id:'S-1',contract_id:'X.CZC',timeframe:'1d'}];context.window.ResearchUI.drawSavedAnnotations();assert.equal((elements.savedSampleLayer.innerHTML.match(/saved-frozen-ma-dot/g)||[]).length,2,'the selected sample is rendered once from its frozen overlay, without a duplicate label cluster');assert.doesNotMatch(elements.savedSampleLayer.innerHTML,/saved-cluster|data-saved-cluster/,'saved sample overlap never adds a purple label');
savedState.maCache.set(3,new Map([[10,1],[20,2],[30,3]]));context.window.ResearchUI.drawAnnotations();assert.match(elements.maLayer.innerHTML,/class="ma-overlay"/,'base moving averages remain visible in frozen sample browsing');
savedState.chart=null;const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return{promise,resolve,reject};},deferredFetches=new Map();
context.fetch=url=>{const key=url.includes('/samples/A')?'A':url.includes('/samples/B')?'B':url.includes('/samples/C')?'C':'D',slot=deferredFetches.get(key)||[];const item=deferred();slot.push({url,...item});deferredFetches.set(key,slot);return item.promise;};
const response=body=>({ok:true,status:200,statusText:'OK',json:async()=>body}),resolveSampleFetch=(key,id,datasetId)=>{const calls=deferredFetches.get(key)||[];for(const call of calls)call.resolve(response(call.url.includes('/dataset')?{dataset_snapshot:{dataset_id:datasetId,time_basis:'utc-close',bars:[{time:100,open:1,high:2,low:0,close:1},{time:200,open:1,high:3,low:0,close:2}]}}:{sample:{id,contract_id:'X.CZC',timeframe:'1d',dataset_id:datasetId,time_basis:'utc-close'},strategy:{id:'STR-A',name:'fixture'}}));};
const pendingA=context.window.ResearchUI.openSavedSample('STR-A','A'),pendingB=context.window.ResearchUI.openSavedSample('STR-A','B');resolveSampleFetch('B','B','D-B');assert.equal(await pendingB,true,'the faster second selection commits');resolveSampleFetch('A','A','D-A');assert.equal(await pendingA,false,'the stale first selection is ignored');assert.equal(savedState.datasetId,'D-B','A-to-B races keep the latest selected frozen dataset');assert.equal(savedState.savedPreviewSample.id,'B','the latest sample remains selected');
const barsBefore=JSON.stringify(savedState.bars),draftBeforeFailure=JSON.stringify(savedState.draft);context.fetch=url=>{if(url.includes('/samples/C')){const slot=deferredFetches.get('C')||[];const item=deferred();slot.push({url,...item});deferredFetches.set('C',slot);return item.promise;}return Promise.resolve(response({}));};const pendingC=context.window.ResearchUI.openSavedSample('STR-A','C');savedState.fetchSeq++;savedState.datasetId='USER-D';resolveSampleFetch('C','C','D-C');assert.equal(await pendingC,false,'a fetch-sequence change rejects a stale preview');assert.equal(savedState.datasetId,'USER-D','a new user-selected dataset is never rolled back');assert.equal(JSON.stringify(savedState.draft),draftBeforeFailure,'a stale preview never rewrites the editor draft');
context.fetch=async()=>({ok:false,status:503,statusText:'offline',json:async()=>({error:'offline'})});const barsBeforeFailure=JSON.stringify(savedState.bars);assert.equal(await context.window.ResearchUI.openSavedSample('STR-A','D'),false,'an API failure is reported without loading live bars');assert.equal(JSON.stringify(savedState.bars),barsBeforeFailure,'failed preview leaves the current bars in place');assert.equal(JSON.stringify(savedState.draft),draftBeforeFailure,'failed preview preserves the draft');

// Rapid list selection keeps the latest successful preflight, even when responses arrive out of order.
savedState.rightPane='saved';savedState.strategy={id:'STR-A',purpose:'entry',research_object:'candles'};savedState.samples=[{id:'A'},{id:'B'}];savedState.editingId=null;savedState.savedEditingContext=null;savedState.savedAnnotationFocus=null;savedState.dirty=false;savedState.savedInPlaceEditSeq=0;savedState.loadingSampleId=null;savedState.strategySelectionInFlight=false;savedState.scanEvidence=null;savedState.reviewCaptureSession=null;savedState.sampleSaveInFlight=null;savedState.savedEditInFlight=false;savedState.savedEditCommitting=false;
deferredFetches.clear();context.fetch=url=>{const key=url.includes('/samples/A')?'A':'B',slot=deferredFetches.get(key)||[],item=deferred();slot.push({url,...item});deferredFetches.set(key,slot);return item.promise;};
const rowClick=id=>elements.sampleList._listeners.click[0]({target:{closest:selector=>selector==='[data-sample]'?{dataset:{sample:id}}:null},preventDefault(){},stopPropagation(){}});
const rowA=rowClick('A'),rowB=rowClick('B');resolveSampleFetch('B','B','D-B');await rowB;resolveSampleFetch('A','A','D-A');await rowA;
assert.equal(savedState.editingId,'B','latest row selection remains in editor');assert.equal(savedState.savedAnnotationFocus.sampleId,'B','stale row cannot replace focus');
// Saved-list quick save is bound to the active composite identity and can PATCH repeatedly.
const editUI=context.window.ResearchUI;
savedState.rightPane='saved';savedState.strategy={id:'STR-EDIT',purpose:'entry',research_object:'candles'};savedState.contract={id:'C-EDIT'};savedState.timeframe='1d';savedState.datasetId='D-EDIT';savedState.datasetMeta={dataset_id:'D-EDIT',time_basis:'utc-close'};savedState.bars=[{time:10,open:1,high:3,low:0,close:2},{time:20,open:2,high:4,low:1,close:3}];savedState.samples=[{id:'A',revision:3,dataset_id:'D-EDIT',contract_id:'C-EDIT',timeframe:'1d'},{id:'B',revision:8,dataset_id:'D-EDIT',contract_id:'C-EDIT',timeframe:'1d'}];savedState.editingId='A';savedState.editingId='A';savedState.editingSampleRevision=3;savedState.savedEditingContext={strategyId:'STR-EDIT',sampleId:'A',datasetId:'D-EDIT',revision:3};savedState.loadingSampleId=null;savedState.sampleSaveInFlight=null;savedState.strategySelectionInFlight=false;savedState.scanEvidence=null;savedState.dirty=true;savedState.draft=editUI.emptyDraft();savedState.savedAnnotations=[];elements.sampleNote.value='first save';
assert.equal(editUI.canSaveDraft(savedState.draft),false,'note-only edit has no new drawing to satisfy create-sample validation');assert.equal(editUI.savedEditorCanSave(savedState.samples[0]),true,'only the matching loaded sample is enabled for row save even for a note-only update');assert.equal(editUI.savedEditorCanSave(savedState.samples[1]),false,'a different row is disabled while another sample is loaded');
const quickSaveCalls=[];context.fetch=async(url,options={})=>{quickSaveCalls.push({url:String(url),options});if(String(url).includes('/api/saved-annotations?'))return response({samples:[]});if(options.method==='PATCH'){const body=JSON.parse(options.body);return response({sample:{...savedState.samples[0],revision:body.expected_revision+1,note:body.note},strategy:savedState.strategy});}return response({});};
savedState.savedAnnotationFocus={strategyId:'STR-EDIT',sampleId:'A'};
// Exercise the installed list handler: a second click restores display without touching a dirty editor.
{
 const row={dataset:{sample:'A'}},target={closest:selector=>selector==='[data-sample]'?row:null};
 const beforeDraft=JSON.stringify(savedState.draft);await elements.sampleList._listeners.click[0]({target,preventDefault(){},stopPropagation(){}});
 assert.equal(savedState.savedAnnotationFocus,null,'repeated row click clears focus');assert.equal(JSON.stringify(savedState.draft),beforeDraft);assert.equal(savedState.dirty,true);
 savedState.savedAnnotationFocus={strategyId:'STR-EDIT',sampleId:'A'};
}
const beforeWrongRow=quickSaveCalls.length;assert.equal(await editUI.saveSample(false,{savedIdentity:{strategyId:'STR-EDIT',sampleId:'B',datasetId:'D-EDIT'},keepEditor:true,keepPane:true}),false,'saving a nonmatching row is rejected');assert.equal(quickSaveCalls.length,beforeWrongRow,'a nonmatching row sends no API request');
assert.equal(await editUI.saveSample(false,{savedIdentity:{strategyId:'STR-EDIT',sampleId:'A',datasetId:'D-EDIT'},keepEditor:true,keepPane:true}),true,'first row save succeeds');let patch=quickSaveCalls.find(call=>call.options.method==='PATCH');assert.ok(patch.url.endsWith('/samples/A'));assert.equal(JSON.parse(patch.options.body).expected_revision,3);assert.equal(savedState.editingId,'A','quick save keeps the same sample loaded');assert.equal(savedState.editingSampleRevision,4,'quick save adopts the returned revision');assert.equal(savedState.rightPane,'saved','quick save leaves the saved list visible');assert.equal(savedState.samples.length,2,'editing a row does not create another sample');
assert.equal(context.window.__ruleMatchTest.setRightPane('current'),true,'returning to Current only changes the pane');elements.sampleNote.value='edited note while current';savedState.dirty=true;assert.equal(context.window.__ruleMatchTest.setRightPane('saved'),true,'returning to Saved preserves the active editor');assert.equal(elements.sampleNote.value,'edited note while current','pane changes preserve the note field');assert.equal(editUI.savedEditorCanSave(savedState.samples.find(sample=>sample.id==='A')),true,'the active row save becomes enabled again after returning from Current');
savedState.dirty=true;elements.sampleNote.value='second save';const secondStart=quickSaveCalls.length;assert.equal(await editUI.saveSample(false,{savedIdentity:{strategyId:'STR-EDIT',sampleId:'A',datasetId:'D-EDIT'},keepEditor:true,keepPane:true}),true,'second row save succeeds');patch=quickSaveCalls.slice(secondStart).find(call=>call.options.method==='PATCH');assert.ok(patch);assert.equal(JSON.parse(patch.options.body).expected_revision,4,'the second save uses the revision returned by the first PATCH');assert.equal(savedState.editingSampleRevision,5);assert.equal(savedState.samples.length,2,'repeated saves remain updates, not duplicate creates');assert.equal(savedState.savedAnnotationFocus.sampleId,'A','in-place save retains focus');
const savedEditorDraft=JSON.stringify(savedState.draft),savedEditorBars=JSON.stringify(savedState.bars);elements.sampleNote.value='preserve this note';savedState.dirty=true;context.window.confirm=()=>false;const beforeCancelledEdit=quickSaveCalls.length;assert.equal(await editUI.editSavedSampleInPlace('STR-EDIT','B'),false,'declining discard blocks switching to another saved sample');assert.equal(quickSaveCalls.length,beforeCancelledEdit,'cancelled edit makes no request');assert.equal(JSON.stringify(savedState.draft),savedEditorDraft,'cancelled switch keeps the active draft');assert.equal(JSON.stringify(savedState.bars),savedEditorBars,'cancelled switch keeps the current frozen chart');assert.equal(elements.sampleNote.value,'preserve this note','cancelled switch keeps the note');
// Completing a normal save or Save As ends the editor and clears the old focus.
context.window.confirm=()=>true;savedState.rightPane='current';savedState.draft.entry_candles={start_time:10,end_time:20,low:0,high:4};savedState.dirty=true;
assert.equal(await editUI.saveSample(false),true,'normal save succeeds');assert.equal(savedState.savedAnnotationFocus,null,'normal save clears focus');
savedState.editingId='A';savedState.editingSampleRevision=6;savedState.savedAnnotationFocus={strategyId:'STR-EDIT',sampleId:'A'};savedState.draft.entry_candles={start_time:10,end_time:20,low:0,high:4};savedState.dirty=true;
context.fetch=async(url,options={})=>options.method==='POST'?response({sample:{id:'NEW',revision:1,dataset_id:'D-EDIT'},strategy:savedState.strategy}):response({samples:[]});
assert.equal(await editUI.saveSample(true),true,'Save As succeeds');assert.equal(savedState.savedAnnotationFocus,null,'Save As clears focus');
// Saved-sample deletion keeps the Saved pane and protects the active editor identity.
const deleteUI=context.window.ResearchUI,deleteState=savedState;
const deleteResponse=body=>({ok:true,status:200,statusText:'OK',json:async()=>body});
context.confirm=()=>true;deleteState.rightPane='saved';deleteState.strategy={id:'STR-DELETE',purpose:'entry',sample_count:2};deleteState.strategies=[{id:'STR-DELETE',sample_count:2}];deleteState.strategySelectSeq=41;deleteState.samples=[{id:'EDITING',revision:1},{id:'OTHER',revision:1}];deleteState.editingId='EDITING';deleteState.editingSampleRevision=1;deleteState.savedEditingContext={strategyId:'STR-DELETE',sampleId:'EDITING',datasetId:'D-DELETE'};deleteState.savedBrowseOrigin={editor:{draft:{context:{note:'prior'}}}};deleteState.datasetId='D-DELETE';deleteState.bars=[{time:55,close:9}];deleteState.draft=deleteUI.emptyDraft();deleteState.draft.context={note:'unsaved active draft'};deleteState.dirty=true;elements.sampleNote.value='active note';
const preservedBars=deleteState.bars,preservedDraft=JSON.stringify(deleteState.draft);let deleteCalls=[];context.fetch=async(url,options={})=>{deleteCalls.push({url:String(url),options});return deleteResponse({samples:[]});};
assert.equal(await deleteUI.deleteSavedSample('OTHER'),true,'deleting a non-current saved sample succeeds');assert.equal(deleteState.rightPane,'saved','deleting a non-current sample leaves the Saved pane active');assert.equal(deleteState.editingId,'EDITING','deleting a non-current sample preserves the editor identity');assert.equal(deleteState.savedEditingContext.sampleId,'EDITING','deleting a non-current sample preserves the composite editor identity');assert.equal(JSON.stringify(deleteState.draft),preservedDraft,'deleting a non-current sample preserves the active draft');assert.equal(elements.sampleNote.value,'active note','deleting a non-current sample preserves the note field');assert.equal(deleteState.bars,preservedBars,'deleting a non-current sample preserves the chart bars');assert.deepEqual(deleteState.samples.map(x=>x.id),['EDITING']);assert.equal(deleteState.strategy.sample_count,1,'the displayed strategy count follows the deleted row');
const retainedChartBars=deleteState.bars;deleteCalls=[];assert.equal(await deleteUI.deleteSavedSample('EDITING'),true,'deleting the currently edited sample succeeds');assert.equal(deleteState.rightPane,'saved','deleting the current sample does not switch to Current');assert.equal(deleteState.editingId,null,'deleting the current sample clears the editor identity');assert.equal(deleteState.savedEditingContext,null,'deleting the current sample clears its saved-editor identity');assert.equal(deleteState.dirty,false,'deleting the current sample clears its draft state');assert.equal(deleteState.samples.length,0,'the deleted sample is removed without selecting another row');assert.equal(deleteState.bars,retainedChartBars,'deleting the current sample retains the chart for browsing');
deleteState.samples=[{id:'FAIL',revision:1}];deleteState.strategy.sample_count=1;deleteState.editingId='FAIL';deleteState.savedEditingContext={strategyId:'STR-DELETE',sampleId:'FAIL',datasetId:'D-DELETE'};deleteState.draft.context={note:'failure draft'};deleteState.dirty=true;const failureDraft=JSON.stringify(deleteState.draft),failureBars=deleteState.bars;context.fetch=async()=>({ok:false,status:503,statusText:'offline',json:async()=>({error:'offline'})});assert.equal(await deleteUI.deleteSavedSample('FAIL'),false,'an API failure is reported');assert.deepEqual(deleteState.samples.map(x=>x.id),['FAIL'],'an API failure keeps the row');assert.equal(deleteState.editingId,'FAIL','an API failure keeps the editor identity');assert.equal(JSON.stringify(deleteState.draft),failureDraft,'an API failure keeps the draft');assert.equal(deleteState.bars,failureBars,'an API failure keeps the chart bars');assert.equal(deleteState.rightPane,'saved','an API failure keeps the Saved pane');
let cancelRequests=0;context.confirm=()=>false;context.fetch=async()=>{cancelRequests++;return deleteResponse({});};assert.equal(await deleteUI.deleteSavedSample('FAIL'),false,'confirm cancellation stops deletion');assert.equal(cancelRequests,0,'confirm cancellation sends no request');assert.equal(deleteState.samples.length,1,'confirm cancellation leaves the row');context.confirm=()=>true;deleteState.sampleSaveInFlight={sampleId:'FAIL'};assert.equal(await deleteUI.deleteSavedSample('FAIL'),false,'an active save blocks deletion');assert.equal(cancelRequests,0,'an active save does not send a delete request');deleteState.sampleSaveInFlight=null;
let resolveDelete;context.fetch=()=>new Promise(resolve=>{resolveDelete=resolve;});const staleDelete=deleteUI.deleteSavedSample('FAIL');deleteState.strategy={id:'STR-OTHER',purpose:'entry',sample_count:7};deleteState.strategySelectSeq++;deleteState.samples=[{id:'OTHER-STRATEGY'}];resolveDelete(deleteResponse({}));assert.equal(await staleDelete,false,'a deletion response from an old selection is ignored');assert.equal(deleteState.strategy.id,'STR-OTHER','a stale deletion cannot replace the newly selected strategy');assert.deepEqual(deleteState.samples.map(x=>x.id),['OTHER-STRATEGY'],'a stale deletion cannot mutate the newly selected strategy list');
// Entry points in saved overlays keep their marker but omit the vertical guide and label.
const overlayUI=context.window.ResearchUI,entryHistoryState=context.window.__sampleFocusTest.getState();entryHistoryState.bars=[{time:10,open:99,high:101,low:98,close:100},{time:20,open:100,high:102,low:99,close:101}];entryHistoryState.chart={timeScale:()=>({width:()=>800,height:()=>30,timeToCoordinate:t=>100+(Number(t)-10)*10})};entryHistoryState.candle={priceToCoordinate:value=>200-Number(value)};const geometryMarkup=overlayUI.savedGeometryBody({id:'P-1',entry_candles:{start_time:10,end_time:20,low:98,high:102}},{entry_time:10,entry_price:100,exit_time:10,exit_price:100});assert.equal((geometryMarkup.match(/class="saved-frozen-point"/g)||[]).length,1,'saved geometry falls back to the sample candle box and hides only its entry marker');assert.equal((geometryMarkup.match(/class="saved-frozen-guide"/g)||[]).length,1,'the coincident exit point keeps its guide');assert.doesNotMatch(geometryMarkup,/<text[^>]*>入场点<\/text>/,'the history overlay omits the entry-point label');assert.match(geometryMarkup,/<text[^>]*>离场点<\/text>/,'the history overlay retains the exit-point label');
const frozenMarkup=overlayUI.frozenSampleOverlayMarkup({id:'P-2',entry_time:10,entry_price:100,entry_candles:{start_time:10,end_time:20,low:98,high:102},exit_time:20,exit_price:101},800,400,360);assert.equal((frozenMarkup.match(/class="saved-frozen-guide"/g)||[]).length,1,'the frozen overlay keeps only the exit guide');assert.equal((frozenMarkup.match(/<circle /g)||[]).length,1,'the frozen overlay suppresses the entry marker and keeps exit');assert.doesNotMatch(frozenMarkup,/<text[^>]*>入场点<\/text>/,'the frozen overlay omits the entry-point label');assert.match(frozenMarkup,/<text[^>]*>离场点<\/text>/,'the frozen overlay retains the exit-point label');const pointOnlyFrozen=overlayUI.frozenSampleOverlayMarkup({id:'P-3',decision_time:10,entry_price:100},800,400,360);assert.equal((pointOnlyFrozen.match(/<circle /g)||[]).length,1,'legacy decision_time point-only samples retain their entry marker');
const oldAliasRanges=overlayUI.savedSampleRanges({decision_time:10});assert.equal(oldAliasRanges[0].role,'decision_time','legacy decision_time is identified as an entry-point alias');
context.window.__ruleMatchTest.resetSampleForm();assert.equal(elements.outcomeField.value,'success','a new sample form defaults to success');assert.match(indexMarkup,/id="outcomeField"><option value="pending">待判断<\/option><option value="success" selected>/,'the initial form selection defaults to success');assert.match(appSource,/\$\('outcomeField'\)\.value=\['success','failure','pending'\]\.includes\(s\.outcome\)\?s\.outcome:'pending'/,'editing a stored sample preserves its outcome and falls back to pending for legacy records');assert.match(appSource,/state\.draft=emptyDraft\(\);renderMaSegmentTools\(\);syncFormFromDraft\(\);if\(\$\('outcomeField'\)\)\$\('outcomeField'\)\.value='success'/,'timeframe changes reset the new draft outcome to success');
const geometryRefresh = appSource.match(/function requestSavedAnnotationGeometry\(sample\)\{([\s\S]*?)\n\}\nfunction savedMarkGroup/)[1];
assert.match(geometryRefresh,/state\.savedAnnotationGeometryCache\.set\(key,\{data\}\);\s*scheduleOverlayRedraw\(\)/,'geometry success shares the coalesced overlay redraw');
assert.doesNotMatch(geometryRefresh,/drawSavedAnnotations\(\);drawMALayer\(\)/,'geometry responses do not redraw overlays independently');
const scheduledUI=context.window.ResearchUI,schedulerState=scheduledUI===editUI?savedState:context.window.__sampleFocusTest.getState();
const savedSchedulerState={chart:schedulerState.chart,candle:schedulerState.candle,bars:schedulerState.bars,strategy:schedulerState.strategy,rightPane:schedulerState.rightPane};
schedulerState.chart=null;schedulerState.candle=null;schedulerState.bars=[];schedulerState.strategy=null;schedulerState.rightPane='current';
while(rafQueue.length)rafQueue.shift()();const overlayFrames=[];context.requestAnimationFrame=fn=>{overlayFrames.push(fn);return overlayFrames.length;};
const redrawsBefore=context.window.__overlayRedrawCalls||0;for(let i=0;i<12;i++)scheduledUI.scheduleOverlayRedraw();assert.equal(overlayFrames.length,1,'many range events queue one overlay frame');
overlayFrames.shift()();assert.equal(overlayFrames.length,1,'the second frame remains the only pending redraw');scheduledUI.scheduleOverlayRedraw();assert.equal(overlayFrames.length,1,'events during the two-frame wait are coalesced');overlayFrames.shift()();
assert.equal(context.window.__overlayRedrawCalls,redrawsBefore+1,'one coalesced batch runs one overlay redraw');
Object.assign(schedulerState,savedSchedulerState);
assert.match(appSource,/if\(edit\)\{void editSavedSampleOnCurrent\(state\.strategy\.id,s\.id\);return;\}/,'explicit saved-list edit uses the current-tab loader before row fallback');assert.match(appSource,/async function editSavedSampleOnCurrent\(strategyId,sampleId\)\{if\(state\.rightPane!=='saved'&&!setRightPane\('saved'\)\)return false;const opened=await editSavedSampleInPlace\(String\(strategyId\),String\(sampleId\)\);if\(!opened\|\|state\.strategy\?\.id!==String\(strategyId\)\|\|state\.editingId!==String\(sampleId\)\)return false;return setRightPane\('current'\);\}/,'saved edit switches to current only after the loader succeeds');assert.match(appSource,/await editSavedSampleOnCurrent\(targetStrategy,targetSample\)/,'chart labels and overflow choices use the current-tab edit route');assert.match(indexMarkup,/id="cancelEditSampleBtn"[^>]*hidden>取消编辑/,'cancel-edit action starts hidden until a saved sample is loaded');
const editCancelUI=context.window.ResearchUI,savedConfirm=context.window.confirm,savedFetch=context.fetch;let cancelApiCalls=0,confirmCalls=0;context.fetch=async()=>{cancelApiCalls++;throw new Error('cancel edit must not persist');};toolState.strategy={id:'EDIT-CANCEL-TEST',purpose:'entry',research_object:'ma'};toolState.samples=[{id:'inline-edit',dataset_id:'inline-data',revision:2}];toolState.rightPane='saved';toolState.datasetId='inline-data';toolState.editingId='inline-edit';toolState.editingSampleRevision=2;toolState.savedEditingContext={strategyId:'EDIT-CANCEL-TEST',sampleId:'inline-edit',datasetId:'inline-data',revision:2};toolState.savedInPlaceEditSeq=0;toolState.strategySelectionInFlight=false;toolState.loadingSampleId=null;toolState.sampleSaveInFlight=null;toolState.savedEditInFlight=false;toolState.savedEditCommitting=false;toolState.strategyDeletionInFlight=false;toolState.feedbackSaveInFlight=null;toolState.loadingMatchId=null;toolState.maBrushDrag=null;toolState.mode=null;toolState.scanEvidence=null;toolState.dirty=true;toolState.evolutionRelationDirty=false;elements.sampleNote.focus=()=>{};toolState.draft={...editCancelUI.emptyDraft(),context:{start_time:1,end_time:2,low:1,high:2}};const inlineDraft=toolState.draft;context.window.confirm=()=>{throw new Error('reselecting the same dirty sample must not ask to discard');};assert.equal(await editCancelUI.editSavedSampleOnCurrent('EDIT-CANCEL-TEST','inline-edit'),true,'editing the already loaded saved sample returns to the current tab');assert.equal(toolState.rightPane,'current');assert.equal(toolState.editingId,'inline-edit');assert.equal(toolState.draft,inlineDraft,'clicking edit on the active sample preserves its unsaved draft');assert.equal(toolState.dirty,true,'clicking edit on the active sample preserves dirty state');assert.equal(cancelApiCalls,0,'the already loaded edit does not fetch or persist');
context.window.confirm=()=>{confirmCalls++;return false;};toolState.rightPane='current';toolState.dirty=true;toolState.draft={...editCancelUI.emptyDraft(),ma_segments:[{id:'note-edit',period:20,start_time:1,end_time:2,note:'changed'}]};toolState.maSegmentNoteEdit={id:'note-edit',before:[],original:'before',changed:true};toolState.evolutionRelationDirty=false;const rejectedDraft=toolState.draft;toolState.savedPreviewSample={id:'preview'};toolState.pendingSavedSample={sampleId:'pending'};assert.equal(editCancelUI.cancelEditSample(),false,'declining cancel keeps the edit open');assert.equal(confirmCalls,1,'dirty sample edits require a sample-specific discard confirmation');assert.equal(toolState.editingId,'inline-edit');assert.equal(toolState.rightPane,'current');assert.equal(toolState.dirty,true);assert.equal(toolState.draft,rejectedDraft,'declining cancel preserves the visible sample draft');assert.equal(toolState.maSegmentNoteEdit,null,'cancel first commits the pending MA note edit into undo state');assert.ok(toolState.maSegmentUndo.length,'committed MA note edit remains undoable after declining cancel');assert.ok(toolState.savedPreviewSample&&toolState.pendingSavedSample,'declining cancel preserves preview state');
toolState.savedInPlaceEditSeq=7;context.window.__ruleMatchTest.renderSamples();assert.equal(elements.cancelEditSampleBtn.hidden,false,'cancel action is visible while a sample is loaded');assert.equal(elements.cancelEditSampleBtn.disabled,true,'pending saved-sample loads disable cancel');const pendingEditId=toolState.editingId;assert.equal(editCancelUI.cancelEditSample(),false,'pending saved-sample loads block cancel');assert.equal(toolState.editingId,pendingEditId);toolState.savedInPlaceEditSeq=0;
const cancelDialogQuery=context.document.querySelector;context.document.querySelector=selector=>selector.includes('dialog[open]')?{}:cancelDialogQuery(selector);context.window.__ruleMatchTest.renderSamples();assert.equal(elements.cancelEditSampleBtn.disabled,false,'an open dialog does not cache a disabled cancel-edit button');assert.equal(editCancelUI.cancelEditSample(),false,'the cancel handler still blocks while a dialog is open');assert.equal(toolState.editingId,'inline-edit','dialog guard leaves the active editor unchanged');context.document.querySelector=cancelDialogQuery;assert.equal(elements.cancelEditSampleBtn.disabled,false,'cancel remains enabled after the dialog closes without another render');
context.window.confirm=()=>{confirmCalls++;return false;};toolState.strategy.purpose='evolution';toolState.dirty=false;toolState.evolutionRelationDirty=true;toolState.evolution={title:'unsaved relation case',narrative:'',overall_range:null,stages:[],relations:[]};const relationEvolution=toolState.evolution;assert.equal(editCancelUI.cancelEditSample(),false,'dirty evolution relations also use discard confirmation');assert.equal(toolState.evolution,relationEvolution,'declining preserves the evolution case');assert.equal(confirmCalls,2);
context.window.confirm=()=>{confirmCalls++;return true;};toolState.strategy.purpose='entry';toolState.dirty=false;toolState.evolutionRelationDirty=false;toolState.researchProgressDirty=true;toolState.researchProgressDraft={status:'discussion',note:'keep this unrelated progress',artifacts:'',history:[]};toolState.savedPreviewSample={id:'preview'};toolState.pendingSavedSample={sampleId:'pending'};toolState.savedEditingContext={strategyId:'EDIT-CANCEL-TEST',sampleId:'inline-edit',datasetId:'inline-data',revision:2};toolState.editingId='inline-edit';toolState.editingSampleRevision=2;const retainedChart=toolState.chart,retainedBars=toolState.bars,retainedProgress=toolState.researchProgressDraft;const beforeCancelCalls=cancelApiCalls;assert.equal(editCancelUI.cancelEditSample(),true,'clean cancel returns to saved samples without confirmation');assert.equal(confirmCalls,2,'clean cancel does not ask to discard');assert.equal(toolState.rightPane,'saved');assert.equal(toolState.editingId,null);assert.equal(toolState.editingSampleRevision,null);assert.equal(toolState.savedEditingContext,null);assert.equal(toolState.dirty,false);assert.equal(toolState.draft.context,null);assert.deepEqual(JSON.parse(JSON.stringify(toolState.evolution)),{title:'',narrative:'',overall_range:null,stages:[],relations:[]});assert.equal(toolState.savedPreviewSample,null);assert.equal(toolState.pendingSavedSample,null);assert.equal(toolState.chart,retainedChart,'cancel keeps the visible chart and zoom');assert.equal(toolState.bars,retainedBars);assert.equal(toolState.researchProgressDirty,true,'cancel does not discard unrelated research-progress changes');assert.equal(toolState.researchProgressDraft,retainedProgress);assert.equal(cancelApiCalls,beforeCancelCalls,'cancel performs no save, delete, or other API write');assert.equal(elements.cancelEditSampleBtn.hidden,true,'cancel action hides after edit identity is cleared');context.window.confirm=savedConfirm;context.fetch=savedFetch;
const undoUI=context.window.ResearchUI,undoState=toolState;assert.equal(windowEvents.filter(item=>item.type==='keydown'&&item.handler===undoUI.handleMaUndoShortcut).length,1,'MA undo shortcut is registered exactly once');assert.ok(appSource.includes("window.addEventListener('keydown',handleMaUndoShortcut)"),'MA undo shortcut is wired to keydown');undoState.strategy={id:'MA-UNDO-SHORTCUT',purpose:'entry',research_object:'ma'};undoState.rightPane='current';undoState.scanEvidence=null;undoState.captureSubmitting=false;undoState.captureSwitching=false;undoState.reviewCaptureSession=null;undoState.strategySelectionInFlight=false;undoState.loadingSampleId=null;undoState.sampleSaveInFlight=null;undoState.savedEditInFlight=false;undoState.savedEditCommitting=false;undoState.strategyDeletionInFlight=false;undoState.sampleDeleteInFlight=false;undoState.feedbackSaveInFlight=null;undoState.loadingMatchId=null;undoState.savedInPlaceEditSeq=0;undoState.maBrushDrag=null;undoState.chartInteractionDrag=null;undoState.stopLossDrag=null;undoState.layoutSplitterDrag=null;undoState.strategySplitterDrag=null;undoState.activeRun=null;undoState.scanRequestSeq=0;undoState.aestheticCapture=null;undoState.draft=undoUI.emptyDraft();undoState.maSegmentUndo=[];undoState.selectedMaSegmentId=null;elements.undoMaHighlightBtn.hidden=false;elements.undoMaHighlightBtn.disabled=false;const undoKey=(key='z',extra={})=>({key,metaKey:true,prevented:false,preventDefault(){this.prevented=true;},target:{tagName:'BODY'},...extra});undoState.draft.ma_segments=[{id:'before-undo',period:20,start_time:1,end_time:2}];undoState.maSegmentUndo=[[{id:'after-undo',period:10,start_time:3,end_time:4}]];let metaUndo=undoKey('Z');assert.equal(undoUI.handleMaUndoShortcut(metaUndo),true,'case-insensitive Meta+Z invokes the existing undo button');assert.equal(metaUndo.prevented,true,'valid undo prevents the browser action');assert.deepEqual(JSON.parse(JSON.stringify(undoState.draft.ma_segments)),[{id:'after-undo',period:10,start_time:3,end_time:4}],'button click restores the prior MA highlight stack');assert.equal(undoState.maSegmentUndo.length,0,'undo consumes the existing history entry');assert.equal(undoState.dirty,true,'undo marks the draft dirty');for(const blocked of [{ctrlKey:true},{altKey:true},{shiftKey:true},{repeat:true},{isComposing:true},{keyCode:229},{defaultPrevented:true},{target:{tagName:'INPUT'}},{target:{tagName:'TEXTAREA'}},{target:{tagName:'SELECT'}},{target:{tagName:'DIV',isContentEditable:true}}]){const ev=undoKey('z',blocked);assert.equal(undoUI.handleMaUndoShortcut(ev),false,'modifier, repeat, IME, handled, or native text input blocks undo');assert.equal(ev.prevented,false,'blocked undo leaves the browser event untouched');}const plainZ={...undoKey(),metaKey:false};assert.equal(undoUI.handleMaUndoShortcut(plainZ),false,'plain Z does not trigger undo');assert.equal(plainZ.prevented,false,'plain Z retains its native behavior');elements.undoMaHighlightBtn.hidden=true;let hiddenButton=undoKey();assert.equal(undoUI.handleMaUndoShortcut(hiddenButton),false,'a hidden undo button blocks the shortcut');assert.equal(hiddenButton.prevented,false);elements.undoMaHighlightBtn.hidden=false;elements.undoMaHighlightBtn.disabled=true;let noHistory=undoKey();assert.equal(undoUI.handleMaUndoShortcut(noHistory),false,'disabled or empty undo history does not intercept Meta+Z');assert.equal(noHistory.prevented,false);elements.undoMaHighlightBtn.disabled=false;for(const [name,value] of [['maBrushDrag',{id:1}],['chartInteractionDrag',{id:1}],['stopLossDrag',{id:1}],['captureSubmitting',true],['captureSwitching',true],['sampleSaveInFlight',{}],['strategySelectionInFlight',true]]){undoState[name]=value;let ev=undoKey();assert.equal(undoUI.handleMaUndoShortcut(ev),false,'busy operation or active gesture '+name+' blocks undo');assert.equal(ev.prevented,false,'blocked busy shortcut does not intercept the browser event');undoState[name]=name==='sampleSaveInFlight'?null:false;}
const exitUI=context.window.ResearchUI,exitState=toolState;
exitState.strategy={id:'EXIT-TEST',purpose:'exit',research_object:'ma'};exitState.rightPane='current';exitState.savedEditingContext=null;exitState.editingId=null;exitState.reviewCaptureSession=null;exitState.scanEvidence=null;exitState.chart=null;exitState.strategySelectionInFlight=false;exitState.loadingSampleId=null;exitState.sampleSaveInFlight=null;exitState.savedEditInFlight=false;exitState.savedEditCommitting=false;exitState.strategyDeletionInFlight=false;exitState.sampleDeleteInFlight=false;exitState.feedbackSaveInFlight=false;exitState.loadingMatchId=null;exitState.savedInPlaceEditSeq=0;exitState.maBrushDrag=null;exitState.chartInteractionDrag=null;exitState.stopLossDrag=null;exitState.layoutSplitterDrag=null;exitState.strategySplitterDrag=null;
const exitBoxNode=elements.exitMaBoxBtn;elements.exitMaBoxHome.appendChild=node=>{node.parentElement=elements.exitMaBoxHome;};elements.exitMaBoxSlot.appendChild=node=>{node.parentElement=elements.exitMaBoxSlot;};exitBoxNode.parentElement=elements.exitMaBoxHome;exitUI.renderQuickDrawingTools();assert.equal(exitBoxNode.parentElement,elements.exitMaBoxSlot,'exit MA box moves into optional tools');assert.equal(exitBoxNode.hidden,false,'legacy box remains available');
const sampleNoteNode=elements.sampleNoteLabel;elements.sampleNoteHome.appendChild=node=>{node.parentElement=elements.sampleNoteHome;};elements.exitSampleNoteSlot.appendChild=node=>{node.parentElement=elements.exitSampleNoteSlot;};elements.sampleNote.value='原有备注';sampleNoteNode.parentElement=elements.sampleNoteHome;exitUI.renderQuickDrawingTools();assert.equal(sampleNoteNode.parentElement,elements.exitSampleNoteSlot,'exit MA moves the same note field to optional tools');assert.equal(elements.sampleNote.value,'原有备注','moving the field preserves its text');exitState.strategy={purpose:'entry',research_object:'ma'};exitUI.renderQuickDrawingTools();assert.equal(sampleNoteNode.parentElement,elements.sampleNoteHome,'entry restores the same note field');assert.equal(exitBoxNode.parentElement,elements.exitMaBoxHome,'leaving exit MA restores the legacy box location');exitState.draft=exitUI.emptyDraft();exitState.draft.ma_segments=[{id:'details-test',period:20,start_time:1,end_time:2,semantic_role:'unclassified',note:'保留备注'}];exitUI.renderMaSegmentTools();assert.doesNotMatch(elements.maSegmentList.innerHTML,/补充说明（可选）/,'entry segment editor remains unchanged');exitState.strategy={id:'EXIT-TEST',purpose:'exit',research_object:'ma'};exitUI.renderMaSegmentTools();assert.match(elements.maSegmentList.innerHTML,/<details class="ma-segment-details"[^>]*><summary>补充说明（可选）<\/summary>/,'exit segment details start closed');assert.match(elements.maSegmentList.innerHTML,/保留备注/,'existing segment note remains available');assert.match(styles,/grid-template-columns:repeat\(2, minmax\(0, 1fr\)\)/,'intent buttons use two columns');
exitState.draft=exitUI.sampleToDraft({exit_review:{judgment_time:12,intent:'reduce',note:'待核对'},ma_segments:[]});
assert.equal(exitState.draft.exit_review.judgment_time,12,'saved judgment restores into the draft');assert.equal(exitState.draft.exit_review.intent,'reduce');assert.equal(exitUI.canSaveDraft(),true,'a judgment point alone can be saved');
exitState.draft.exit_review.judgment_time=null;assert.equal(exitUI.canSaveDraft(),false,'intent and note alone do not create a signal');exitState.draft.exit_review.judgment_time=12;
const realExitBrushClick=elements.maBrushModeBtn.click;exitState.maBrushRole='exit_warning';elements.maBrushModeBtn.click();assert.equal(exitState.maBrushRole,'unclassified','neutral button clears prior warning role');exitState.maBrushRole='exit_trigger';elements.maBrushModeBtn.click();assert.equal(exitState.maBrushRole,'unclassified','neutral button clears prior trigger role');
let exitBrushClicks=0,exitPointClicks=0;elements.maBrushModeBtn.hidden=false;elements.maBrushModeBtn.disabled=false;elements.mainJudgmentPointBtn.hidden=false;elements.mainJudgmentPointBtn.disabled=false;elements.maBrushModeBtn.click=()=>exitBrushClicks++;elements.mainJudgmentPointBtn.click=()=>exitPointClicks++;
const exitKey=(key,extra={})=>({key,target:{tagName:'BODY'},preventDefault(){this.prevented=true;},...extra});
assert.equal(exitUI.handleExitMaShortcut(exitKey('1')),true);assert.equal(exitBrushClicks,1);assert.equal(exitUI.handleExitMaShortcut(exitKey('2')),true);assert.equal(exitPointClicks,1);
let exitWarningClicks=0,exitTriggerClicks=0,exitAnchorClicks=0;
elements.exitWarningBrushBtn.hidden=false;elements.exitWarningBrushBtn.disabled=false;elements.exitWarningBrushBtn.click=()=>exitWarningClicks++;
elements.exitTriggerBrushBtn.hidden=false;elements.exitTriggerBrushBtn.disabled=false;elements.exitTriggerBrushBtn.click=()=>exitTriggerClicks++;
elements.exitAnchorPointBtn.hidden=false;elements.exitAnchorPointBtn.disabled=false;elements.exitAnchorPointBtn.click=()=>exitAnchorClicks++;
assert.equal(exitUI.handleExitMaShortcut(exitKey('1')),true);assert.equal(exitBrushClicks,2);assert.equal(exitWarningClicks,0);
assert.equal(exitUI.handleExitMaShortcut(exitKey('3')),true);assert.equal(exitTriggerClicks,1);
assert.equal(exitUI.handleExitMaShortcut(exitKey('4')),true);assert.equal(exitAnchorClicks,1);
for(const blocked of [{target:{tagName:'INPUT'}},{target:{tagName:'TEXTAREA'}},{isComposing:true},{keyCode:229},{repeat:true},{metaKey:true}])assert.equal(exitUI.handleExitMaShortcut(exitKey('2',blocked)),false,'typing and IME do not activate judgment mode');
exitState.draft=exitUI.emptyDraft();assert.equal(exitState.draft.exit_review.intent,null,'new intent is unselected');
for(const [key,value] of [['5','hold'],['6','reduce'],['7','exit'],['8','unsure']]){assert.equal(exitUI.handleExitMaShortcut(exitKey(key)),true);assert.equal(exitState.draft.exit_review.intent,value);assert.equal(elements.exitReviewIntent.value,value);assert.equal(exitUI.handleExitMaShortcut(exitKey(key)),true);assert.equal(exitState.draft.exit_review.intent,null);assert.equal(elements.exitReviewIntent.value,'');assert.equal(exitUI.serializePayload().exit_review,undefined,'cancelled intent stays empty during serialization');}
for(const blocked of [{target:{tagName:'INPUT'}},{isComposing:true},{keyCode:229},{repeat:true},{metaKey:true}])assert.equal(exitUI.handleExitMaShortcut(exitKey('5',blocked)),false,'typing and IME block intent keys');
exitState.strategy={purpose:'entry',research_object:'ma'};assert.equal(exitUI.handleExitMaShortcut(exitKey('5')),false,'intent keys do not apply to entry');exitState.strategy={purpose:'exit',research_object:'ma'};exitState.draft=exitUI.sampleToDraft({exit_review:{judgment_time:12,intent:'reduce',note:'待核对'},ma_segments:[]});elements.exitReviewIntent.value='reduce';
assert.match(indexMarkup,/id="exitAdvancedTools"[\s\S]*id="exitWarningBrushBtn"[\s\S]*id="exitReviewWarningType"/,'advanced exit tools are inside the optional disclosure');assert.equal(elements.exitAdvancedTools.open,true,'advanced shortcut opens the disclosure');

exitState.maBrushDrag={};assert.equal(exitUI.handleExitMaShortcut(exitKey('2')),false,'active gestures block shortcuts');exitState.maBrushDrag=null;
elements.clearExitReviewPoint.click();assert.equal(exitState.draft.exit_review.judgment_time,null,'clear removes only the judgment point');assert.equal(exitState.draft.exit_review.intent,'reduce','clear keeps the user intent');
exitState.draft.exit_review.warning_type='slowdown';
exitState.draft.exit_review.s_anchor={time:10,s_period:20,source:'manual',linked_entry:null};
exitState.draft.exit_review.looked_at=['ma20.slope_mean','gap20_35.expand_rate'];
const exitPayload=exitUI.serializePayload();
assert.equal(exitPayload.exit_review.warning_type,'slowdown');
assert.deepEqual(exitPayload.exit_review.s_anchor,{time:10,s_period:20,source:'manual',linked_entry:null});
assert.deepEqual(exitPayload.exit_review.looked_at,['ma20.slope_mean','gap20_35.expand_rate']);
exitState.draft.exit_review.warning_type=null;exitState.draft.exit_review.s_anchor=null;exitState.draft.exit_review.looked_at=[];
if(process.env.EXIT_ROUNDTRIP_INPUT&&process.env.EXIT_ROUNDTRIP_OUTPUT){
  const saved=JSON.parse(fs.readFileSync(process.env.EXIT_ROUNDTRIP_INPUT,'utf8'));
  exitState.strategy={id:saved.strategy_id,purpose:'exit',research_object:'ma'};exitState.contract={id:saved.contract_id};exitState.timeframe=saved.timeframe;exitState.datasetId=saved.dataset_id;exitState.editingId=saved.id;exitState.samples=[saved];exitState.draft=exitUI.sampleToDraft(saved);exitState.activeMaConfig=Array.isArray(saved.ma_config)?saved.ma_config:(saved.ma_config?.mas||[]);
  elements.directionField.value=saved.direction;elements.outcomeField.value=saved.outcome||'pending';elements.sampleNote.value=saved.note||'';elements.contextNote.value=saved.context_note||'';elements.entryPriceMode.value=saved.entry_price_mode||'close';elements.exitPriceMode.value=saved.exit_price_mode||'close';
  for(const [id,value] of Object.entries({metaFamily:'',metaGroups:'',metaMainMa:'',metaAuxMa:'',metaEventId:'',metaHypotheses:''}))elements[id].value=value;
  const payload=exitUI.serializePayload();assert.equal(payload.ma_segments[0].semantic_role,'unclassified');fs.writeFileSync(process.env.EXIT_ROUNDTRIP_OUTPUT,JSON.stringify(payload));
}
// Post-entry observations remain causal and preserve historical exit samples.
assert.match(indexMarkup,/id="postEntryEvolutionBrushBtn"[^>]*data-post-entry-role="post_entry_evolution"/);
assert.match(indexMarkup,/id="postEntryBackgroundBrushBtn"[^>]*data-post-entry-role="entry_background"/);
assert.match(indexMarkup,/id="saveEntryAndContinueBtn"/);
const postUI=context.window.ResearchUI,postState=toolState;
postState.strategy={id:'STR-V2-0014',purpose:'exit',research_object:'ma'};postState.contract={id:'C-POST'};postState.timeframe='1d';postState.datasetId='D-POST';postState.editingId=null;postState.savedEditingContext=null;postState.rightPane='current';postState.scanEvidence=null;postState.samples=[];postState.activeMaConfig=[{period:3,color:'#000',width:2},{period:5,color:'#fff',width:2}];
postState.bars=Array.from({length:8},(_,i)=>({time:i+1,open:i+1,close:i+1,high:i+2,low:i,is_complete:true}));
postState.draft=postUI.emptyDraft();assert.equal(postUI.ensurePostEntryEvolution().state,'adverse','new standalone observation defaults to adverse');
for(const existing of [{state:'healthy'},{state:'uncertain'},{state:null},{}]){postState.draft.post_entry_evolution=existing;assert.equal(postUI.ensurePostEntryEvolution(),existing,'existing observation is preserved without filling a missing state');}
postState.draft=postUI.emptyDraft();postState.draft.post_entry_evolution={state:'healthy',direction_mode:'auto',linked_entry:null};postState.draft.ma_segments=[{id:'bg3',period:3,start_time:1,end_time:6,semantic_role:'entry_background'},{id:'bg5',period:5,start_time:1,end_time:6,semantic_role:'entry_background'},{id:'evo3',period:3,start_time:5,end_time:8,semantic_role:'post_entry_evolution'}];
postState.maCache=new Map([[3,new Map([[6,-999]])],[5,new Map([[6,999]])]]);
assert.equal(postUI.postEntryDirectionSuggestion().direction,'long','automatic direction uses strict frozen-bar SMA rather than the display cache');
assert.deepEqual(JSON.parse(JSON.stringify(postUI.postEntryRanges())),{background:{start_time:1,end_time:6},evolution:{start_time:5,end_time:8},overall:{start_time:1,end_time:8}});
postState.draft.exit_review.judgment_time=4;assert.equal(postUI.postEntryDirectionSuggestion().direction,'unknown','background direction cannot read the background endpoint after the decision');
postState.draft.exit_review.judgment_time=6;postState.bars[4].gap_before=true;assert.equal(postUI.postEntryDirectionSuggestion().direction,'unknown','gap resets research SMA warmup');delete postState.bars[4].gap_before;
postState.bars[4].is_complete=false;assert.equal(postUI.postEntryDirectionSuggestion().direction,'unknown','an incomplete bar resets research SMA');postState.bars[4].is_complete=true;
postState.draft.post_entry_evolution.linked_entry={strategy_id:'ENTRY',sample_id:'S-0001',revision:2,direction:'short'};assert.equal(postUI.postEntryDirectionSuggestion().direction,'short','trusted source entry direction takes priority');
postState.draft.post_entry_evolution.direction_mode='manual';elements.directionField.value='long';postUI.updatePostEntryDirection();assert.equal(elements.directionField.value,'long','manual direction survives later automatic suggestions');
postState.draft.post_entry_evolution.direction_mode='auto';postState.draft.exit_review.intent='hold';elements.exitReviewIntent.value='hold';elements.exitReviewWarningType.value='';elements.exitReviewNote.value='';elements.sampleNote.value='independent state and intent';
// Removing the modern sidebar must not mutate persisted historical fields.
postUI.renderQuickDrawingTools();
assert.equal(elements.exitReviewTools.hidden,true,'modern observations hide the whole exit review sidebar');
assert.equal(elements.exitAdvancedTools.hidden,true);
assert.equal(sampleNoteNode.parentElement,elements.exitSampleNoteSlot,'modern layout does not expose a new blank note form');
assert.equal(elements.mainJudgmentPointBtn.hidden,false,'the independent chart tool stays available');
assert.match(elements.mainJudgmentPointBtn.title,/点原柱取消/);
const postBeforeKeys=JSON.stringify(postState.draft),postBeforeDirty=postState.dirty;
for(const key of ['4','5','6','7','8']){const event=exitKey(key);assert.equal(postUI.handleExitMaShortcut(event),false,'modern removed shortcut '+key+' is ignored');assert.equal(event.prevented,undefined);}
assert.equal(postUI.setExitReviewIntent('reduce',true),false,'hidden intent controls cannot alter modern observations');
assert.equal(JSON.stringify(postState.draft),postBeforeKeys,'removed keys preserve all draft data, including saved intent');
assert.equal(postState.dirty,postBeforeDirty);
const postPointClicks=exitPointClicks;
assert.equal(postUI.handleExitMaShortcut(exitKey('3')),true,'modern key 3 retains the independent point tool');assert.equal(exitPointClicks,postPointClicks+1);
postState.samples=[{id:'POST-SUMMARY',post_entry_evolution:{state:'healthy'},exit_review:{intent:null}}];context.window.__ruleMatchTest.renderSamples();assert.doesNotMatch(elements.sampleList.innerHTML,/持仓意图未选/,'modern saved summaries do not imply a hidden intention step');postState.samples=[];
const postChart=postState.chart,postCandle=postState.candle,postSegments=JSON.stringify(postState.draft.ma_segments);
postState.chart={timeScale:()=>({coordinateToTime:x=>x,timeToCoordinate:x=>Number(x),getVisibleRange:()=>({from:1,to:8}),getVisibleLogicalRange:()=>({from:0,to:7})})};postState.candle={priceToCoordinate:p=>200-Number(p)};postState.activeLiveSignal=null;
const clickPostPoint=time=>{postUI.setMode('main-judgment-point');assert.match(elements.modeText.textContent,/点原柱取消/);fireChart('click',{clientX:time,clientY:100});};
clickPostPoint(5);assert.equal(postState.draft.exit_review.judgment_time,5,'clicking a different bar moves the optional point');assert.match(elements.postEntryEvidenceStatus.textContent,/1970/,'point move refreshes evidence cutoff');
elements.postEntryEvidenceStatus.textContent='stale cutoff';clickPostPoint(5);assert.equal(postState.draft.exit_review.judgment_time,null,'clicking the same completed bar removes only the optional point');assert.match(elements.postEntryEvidenceStatus.textContent,/证据截止：1970/,'removing the point refreshes the evidence cutoff from the remaining evolution');assert.equal(JSON.stringify(postState.draft.ma_segments),postSegments,'point cancellation preserves every line');assert.equal(postState.draft.exit_review.intent,'hold','point cancellation preserves historical intent');
postState.bars[6].is_complete=false;clickPostPoint(7);assert.equal(postState.draft.exit_review.judgment_time,null,'incomplete bars cannot create an optional point');postState.bars[6].is_complete=true;postUI.setMode(null);postState.chart=postChart;postState.candle=postCandle;
const postBody=postUI.serializePayload();assert.equal(postBody.direction,'short');assert.equal(postBody.post_entry_evolution.state,'healthy');assert.equal(postBody.exit_review.intent,'hold');assert.equal(postBody.ma_segments[0].semantic_role,'entry_background');assert.equal(postBody.ma_segments[2].semantic_role,'post_entry_evolution');assert.equal(postBody.client_request_id,postUI.serializePayload().client_request_id,'a retry reuses the same request identity');
elements.exitReviewIntent.value='reduce';elements.exitReviewWarningType.value='slowdown';elements.exitReviewNote.value='stale hidden note';const postWithStaleFields=postUI.serializePayload();assert.equal(postWithStaleFields.exit_review.intent,'hold','modern serialization takes preserved intention from the draft, not hidden controls');assert.equal(postWithStaleFields.exit_review.warning_type,undefined,'hidden legacy warning cannot create modern data');assert.ok(!postWithStaleFields.exit_review.note,'hidden legacy note cannot create modern data');elements.exitReviewIntent.value='';assert.equal(postUI.serializePayload().exit_review.intent,'hold','an empty hidden selection cannot erase a saved intention');
const modernBeforeFreshDraft=postState.draft;postState.draft={...postUI.emptyDraft(),post_entry_evolution:{state:'healthy',direction_mode:'auto',linked_entry:null}};elements.exitReviewIntent.value='exit';assert.equal(postUI.serializePayload().exit_review,undefined,'a fresh modern observation cannot inherit stale hidden intention');postState.draft=modernBeforeFreshDraft;postUI.renderQuickDrawingTools();
const restoredPost=postUI.sampleToDraft(postBody);assert.equal(restoredPost.post_entry_evolution.state,'healthy');assert.equal(restoredPost.exit_review.intent,'hold');assert.equal(restoredPost.ma_segments[2].semantic_role,'post_entry_evolution');assert.equal(restoredPost.post_entry_evolution.direction_mode,'auto');
const periodDraft=postUI.emptyDraft();periodDraft.post_entry_evolution={direction_mode:'auto',state:null,linked_entry:null};periodDraft.ma_segments=[{id:'stagger-3',period:3,start_time:5,end_time:8,semantic_role:'post_entry_evolution'},{id:'stagger-5',period:5,start_time:6,end_time:8,semantic_role:'post_entry_evolution'}];assert.equal(postUI.postEntryDirectionSuggestion(periodDraft).direction,'long','staggered drawing starts still use both selected periods with values frozen at evolution start');periodDraft.ma_segments[0].semantic_role='entry_background';periodDraft.ma_segments[0].start_time=1;periodDraft.ma_segments[0].end_time=6;periodDraft.ma_segments[1].start_time=7;assert.equal(postUI.postEntryDirectionSuggestion(periodDraft).direction,'long','one background period can pair with an evolution period selected by the cutoff');periodDraft.exit_review.judgment_time=6;assert.equal(postUI.postEntryDirectionSuggestion(periodDraft).direction,'unknown','a second line starting after the cutoff cannot complete the selected pair');
const sourceEntry={entry_time:5,entry_price_mode:'open',ma_segments:[{id:'entry-a',period:3,start_time:1,end_time:7,semantic_role:'trend_context',display_points:[{time:1,value:1},{time:6,value:6}]},{id:'entry-b',period:5,start_time:6,end_time:8,semantic_role:'pullback_end_evidence'}]};
const clipped=postUI.entryBackgroundSegments(sourceEntry);assert.equal(clipped.length,1);assert.equal(clipped[0].end_time,4,'open entry carries only pre-execution completed bars');assert.equal(clipped[0].display_points.length,1);assert.equal(sourceEntry.ma_segments[0].end_time,7,'background clipping cannot mutate the saved entry');assert.equal(postUI.entryBackgroundSegments({ma_segments:sourceEntry.ma_segments}).length,0,'without a source decision cutoff no background is silently inferred');
postState.editingId='S-OLD';postState.draft=postUI.sampleToDraft({direction:'short',ma_segments:[{id:'old-trigger',period:3,start_time:1,end_time:2,semantic_role:'exit_trigger'}]});elements.directionField.value='short';elements.exitReviewIntent.value='';const legacyPostBody=postUI.serializePayload();assert.equal(legacyPostBody.ma_segments[0].semantic_role,'exit_trigger','editing an older 0014 sample retains its historical semantic role');assert.equal(legacyPostBody.post_entry_evolution,undefined,'editing a legacy sample does not silently convert its schema');
postUI.renderQuickDrawingTools();assert.equal(elements.exitReviewTools.hidden,false,'an older 0014 sample restores its original sidebar');assert.equal(elements.exitAdvancedTools.hidden,false,'legacy optional tools remain available');assert.equal(elements.mainJudgmentPointBtn.title,'','legacy point tool has no modern toggle hint');assert.equal(postUI.handleExitMaShortcut(exitKey('5')),true,'legacy 0014 samples keep intention shortcuts');assert.equal(postState.draft.exit_review.intent,'hold');assert.equal(postUI.handleExitMaShortcut(exitKey('5')),true);assert.equal(postState.draft.exit_review.intent,null,'legacy repeated shortcut still cancels intention');
assert.doesNotMatch(indexMarkup,/状态与持仓意图分别记录|id="postEntryIntentLabel"/,'modern collection help contains no removed intention step');
assert.doesNotMatch(styles,/\.post-entry-evolution-mode \.exit-advanced-buttons\{display:none\}/,'legacy 0014 advanced buttons are not hidden by a strategy-wide rule');
const entryFlowSource=appSource.slice(appSource.indexOf('async function saveEntryAndContinueEvolution(){'),appSource.indexOf('async function continuePostEntryFromSaved('));
const beginSource=appSource.slice(appSource.indexOf('async function beginPostEntryEvolution('),appSource.indexOf('async function saveEntryAndContinueEvolution(){'));
const beginContext={state:{chart:{},bars:[],datasetId:'D-FLOW',activeMaConfig:[]},toast(){},async selectStrategy(){return true;},emptyDraft:()=>({}),entryBackgroundSegments:()=>[],clearMaSegmentUndo(){},resetSampleForm(){},syncFormFromDraft(){},renderLegend(){},renderSamples(){},renderQuickDrawingTools(){},setMode(){},drawAnnotations(){}};
vm.runInNewContext(beginSource,beginContext);assert.equal(await beginContext.beginPostEntryEvolution({id:'S-1',revision:1,dataset_id:'D-FLOW',direction:'short'},'ENTRY'),true);assert.equal(beginContext.state.draft.post_entry_evolution.state,'adverse','new linked observation defaults to adverse');
const entryFlowContext={state:{strategy:{id:'ENTRY-FLOW',purpose:'entry',research_object:'ma'},datasetId:'D-FLOW',draft:{}},confirmDiscard:()=>true,renderPostEntryTools(){},toast(){},saveCalls:0,openCalls:0,async saveSample(asNew,options){this.saveCalls++;options.onSaved({id:'S-0099',revision:1,dataset_id:'D-FLOW'});return true;},async beginPostEntryEvolution(){this.openCalls++;return this.openCalls>1;},async selectStrategy(){throw new Error('same frozen chart must not be replaced');},async loadSnapshot(){throw new Error('same frozen chart must not be reloaded');}};
// Bind stubs explicitly: the app calls lexical functions without an object receiver.
entryFlowContext.saveSample=async(asNew,options)=>{entryFlowContext.saveCalls++;options.onSaved({id:'S-0099',revision:1,dataset_id:'D-FLOW'});return true;};entryFlowContext.beginPostEntryEvolution=async()=>{entryFlowContext.openCalls++;return entryFlowContext.openCalls>1;};vm.runInNewContext(entryFlowSource,entryFlowContext);
assert.equal(await entryFlowContext.saveEntryAndContinueEvolution(),false,'a failed child opening reports failure after saving its entry');assert.equal(entryFlowContext.saveCalls,1);assert.ok(entryFlowContext.state.pendingEntryContinuation,'successful entry identity is retained for opening retry');assert.equal(await entryFlowContext.saveEntryAndContinueEvolution(),true);assert.equal(entryFlowContext.saveCalls,1,'retrying the child never posts a second entry');assert.equal(entryFlowContext.openCalls,2);assert.equal(entryFlowContext.state.pendingEntryContinuation,null);
assert.match(appSource,/if\(!id&&token.entryContinuation\)\{state\.draft\._entry_continuation_request_id/,'only the explicit save-and-continue entry path allocates the stable entry retry identity');
assert.match(appSource,/if\(!body.post_entry_evolution\?\.linked_entry\)body.copy_from_sample_id=state.editingId/,'linked observation copies retain one authoritative frozen entry source');

// Exercise the installed chart and clear-button handlers, not a mock undo stack.
{
 const u=context.window.ResearchUI, st=toolState;
 Object.assign(st,{strategy:{id:'POINT-UNDO',purpose:'entry',research_object:'ma'},rightPane:'current',scanEvidence:null,aestheticCapture:null,reviewCaptureSession:null,activeLiveSignal:{},draft:u.emptyDraft(),maSegmentUndo:[],maSegmentNoteEdit:null,maBrushDrag:null,chartInteractionDrag:null,stopLossDrag:null,layoutSplitterDrag:null,strategySplitterDrag:null,activeRun:null,scanRequestSeq:0,sampleSaveInFlight:null,loadingSampleId:null,strategySelectionInFlight:false,savedEditInFlight:false,savedEditCommitting:false,strategyDeletionInFlight:false,sampleDeleteInFlight:false,feedbackSaveInFlight:null,loadingMatchId:null,savedInPlaceEditSeq:0,captureSubmitting:false,captureSwitching:false});
 st.bars=[10,20,40].map(time=>({time,open:50,high:55,low:45,close:50,is_complete:true}));
 st.chart={timeScale:()=>({coordinateToTime:x=>x,timeToCoordinate:x=>Number(x),getVisibleRange:()=>({from:0,to:50}),getVisibleLogicalRange:()=>({from:0,to:2})})};st.candle={priceToCoordinate:p=>200-Number(p)};
 const point=(mode,time)=>{u.setMode(mode);fireChart('click',{clientX:time,clientY:100});};
 u.setMode('main-judgment-point');fireChart('pointerdown',{button:0,clientX:10,clientY:100,pointerId:3});fireChart('click',{clientX:40,clientY:100});assert.equal(st.draft.main_judgment_time??null,null,'a press that turns into a chart pan does not also drop a point');
 st.draft.ma_segments=[{id:'live',period:20,start_time:10,end_time:40,display_points:[{time:10,value:1},{time:40,value:2}],note:'original'}];st.draft.entry_time=40;
 point('main-judgment-point',20);assert.equal(st.draft.main_judgment_time,20);assert.equal(st.draft.ma_segments[0].end_time,20);assert.equal(st.draft.ma_segments[0].display_points.length,1);
 st.draft.ma_segments[0].note='later note';assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.main_judgment_time,null);assert.equal(st.draft.entry_time,40);assert.equal(st.draft.ma_segments[0].end_time,40);assert.equal(st.draft.ma_segments[0].display_points.length,2);assert.equal(st.draft.ma_segments[0].note,'later note');
 st.activeLiveSignal=null;point('main-judgment-point',10);point('main-judgment-point',10);assert.equal(st.maSegmentUndo.length,1,'same point is a no-op');point('main-judgment-point',20);elements.clearMainJudgmentPointBtn.click();assert.equal(st.draft.main_judgment_time,null);assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.main_judgment_time,20);assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.main_judgment_time,10);assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.main_judgment_time,null);
 st.strategy={id:'EXIT-POINT',purpose:'exit',research_object:'candles'};st.maSegmentUndo=[];point('exit-point',10);point('exit-point',20);assert.equal(elements.undoMaHighlightBtn.disabled,false,'non-MA exit point enables undo');assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.exit_time,10);assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.exit_time,null);
 point('exit-point',10);u.commitExitCandleSelection({box:{start_time:10,end_time:20,low:45,high:55},exitTime:20,firstIndex:0,lastIndex:1});assert.equal(u.undoMaSegment(),true,'⌘Z undoes the candle box itself (ZPJ 2026-11-16)');assert.equal(st.draft.exit_time,10);
 st.strategy={id:'STR-V2-0014',purpose:'exit',research_object:'ma'};st.draft=u.emptyDraft();st.draft.post_entry_evolution={state:'adverse',direction_mode:'auto',linked_entry:null};st.maSegmentUndo=[];point('main-judgment-point',10);point('main-judgment-point',20);point('main-judgment-point',20);assert.equal(st.draft.exit_review.judgment_time,null);assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.exit_review.judgment_time,20);assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.exit_review.judgment_time,10);elements.clearExitReviewPoint.click();assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.exit_review.judgment_time,10);
 st.draft=u.emptyDraft();st.maSegmentUndo=[];st.strategy={id:'MIXED',purpose:'entry',research_object:'ma'};st.draft.ma_segments=[{id:'a',period:20,start_time:10,end_time:20,note:'old'}];u.updateMaSegmentNote('a','first');point('main-judgment-point',20);u.updateMaSegmentNote('a','second');u.commitMaSegmentNoteEdit();assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.ma_segments[0].note,'first');assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.main_judgment_time,null);assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.ma_segments[0].note,'old');
 st.activeLiveSignal={};st.draft=u.emptyDraft();st.maSegmentUndo=[];st.draft.entry_time=40;point('main-judgment-point',20);point('entry-point',10);assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.entry_time,40,'live mode no longer places the retired entry point; undoing the judgment keeps the prefilled entry time');
 st.draft=u.emptyDraft();st.maSegmentUndo=[];st.draft.entry_time=40;point('main-judgment-point',20);u.commitEntryCandleSelection({box:{start_time:10,end_time:10,low:45,high:55},entryTime:10,firstIndex:0,lastIndex:0});assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.entry_time,10,'later candle entry remains after undo');
 st.draft=u.emptyDraft();st.maSegmentUndo=[];st.draft.entry_time=40;point('main-judgment-point',20);elements.clearBoxesBtn.click();assert.equal(u.undoMaSegment(),true);assert.equal(st.draft.entry_time,null,'cleared entry is not resurrected');st.activeLiveSignal=null;
 st.draft=u.emptyDraft();st.maSegmentUndo=[];point('main-judgment-point',10);st.rightPane='saved';st.savedEditingContext=null;st.editingId=null;u.renderQuickDrawingTools();assert.equal(elements.undoMaHighlightBtn.disabled,true,'read-only saved view disables undo');const readOnlyKey={key:'z',metaKey:true,target:{tagName:'BODY'},preventDefault(){this.prevented=true;}};assert.equal(u.handleMaUndoShortcut(readOnlyKey),false);assert.equal(readOnlyKey.prevented,undefined);st.rightPane='current';st.reviewCaptureSession={captureMode:true};u.renderQuickDrawingTools();assert.equal(u.undoMaSegment(),true,'undo button remains available in editable review capture');st.reviewCaptureSession=null;
 point('main-judgment-point',10);assert.equal(st.maSegmentUndo.length,1);assert.equal(u.clearCurrentDraft(),true);assert.equal(st.maSegmentUndo.length,0,'clearing the draft drops point undo history');assert.equal(u.undoMaSegment(),false);
}
// Creating a post-entry draft from an older sample also drops the old focus.
{
 const st=toolState;st.strategy={id:'STR-V2-0014',purpose:'exit',research_object:'ma'};st.rightPane='current';st.scanEvidence=null;st.reviewCaptureSession=null;st.editingId='OLD';st.savedAnnotationFocus={strategyId:'STR-V2-0014',sampleId:'OLD'};st.dirty=false;st.maBrushDrag=null;context.window.confirm=()=>true;
 elements.newPostEntryFromLegacyBtn.click();assert.equal(st.savedAnnotationFocus,null,'new post-entry draft clears prior focus');assert.equal(st.editingId,null,'new post-entry draft exits old editor');
}
// Model Review overlay (2026-11-08): dashed model highlights + entry + initial stop while blind; exit + R only once revealed.
{
 const st=toolState,u=context.window.ResearchUI,prev={chart:st.chart,candle:st.candle,bars:st.bars,maCache:st.maCache,card:st.modelReviewCard};
 st.bars=[10,20,30,40].map(time=>({time,open:5,high:6,low:4,close:5,is_complete:true}));
 st.chart={timeScale:()=>({timeToCoordinate:t=>Number(t)*10})};st.candle={priceToCoordinate:p=>300-Number(p)*10};
 st.maCache=new Map([[5,new Map([[10,5],[20,5.2],[30,5.4],[40,5.6]])]]);
 const svg={clientHeight:300,clientWidth:500};
 st.modelReviewCard={card_id:'c',direction:'long',entry:{time:20,price:5,stop0:4,risk:1},model:null};
 let out=u.modelReviewOverlay(svg);
 assert.doesNotMatch(out,/mr-machine-pen/,'model highlights are draft pens now (like 实时信号复盘), not an overlay');
 // The model's prefilled pens become an ordinary draft: workbench colors, editable, plus 回调结束点 at the trigger.
 const pre=u.modelReviewPrefill({micro:{trigger_time:20},event:{machine_pens:[{period:5,start_time:10,end_time:20,role:'pullback_end_evidence'},{period:20,start_time:10,end_time:20,role:'trend_context'}]}});
 assert.deepEqual(pre.ma_segments.map(s=>[s.period,s.semantic_role]),[[5,'pullback_end_evidence'],[20,'trend_context']]);
 assert.equal(pre.main_judgment_time,20);
 assert.match(out,/⚡ 模型入场 @ 5/,'entry is shown while blind');
 assert.match(out,/class="mr-stop-line"[^>]*x2="500"/,'the initial stop runs to the right edge while the exit is unknown');
 assert.doesNotMatch(out,/离场/,'no exit before judging');
 st.modelReviewCard={...st.modelReviewCard,revealed:true,model:{status:'closed',exit_time:40,exit_price:6,R:1,reason:'mfe_decel_exit'}};
 out=u.modelReviewOverlay(svg);
 assert.match(out,/🏁 离场 MFE 减速止盈 \+1\.00R/,'exit with its reason and R after judging');
 assert.match(out,/class="mr-stop-line"[^>]*x2="400"/,'the stop line ends at the exit');
 st.modelReviewCard={card_id:'c',direction:'long',entry:{time:40,price:5,stop0:4,risk:1},model:null};
 assert.match(u.modelReviewOverlay(svg),/x="392" y="62" text-anchor="end">⚡ 模型入场/,'near the right edge the label flips to the left of the line');
 st.modelReviewCard=null;assert.equal(u.modelReviewOverlay(svg),'','nothing drawn outside the mode');
 // ZPJ 2026-11-09: a press on the price scale (right of the pane) goes to the chart even while drawing, so the axis can be stretched
 st.chart={timeScale:()=>({timeToCoordinate:t=>Number(t)*10,width:()=>1000})};const chartNode={getBoundingClientRect:()=>({left:20,top:0,height:400})};
 assert.equal(u.overChartAxis({clientX:1030,clientY:100},chartNode),true,'price scale');
 assert.equal(u.overChartAxis({clientX:500,clientY:100},chartNode),false,'plot area stays a drawing area');
 Object.assign(st,{chart:prev.chart,candle:prev.candle,bars:prev.bars,maCache:prev.maCache,modelReviewCard:prev.card});
}
console.log('frontend pure tests passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
