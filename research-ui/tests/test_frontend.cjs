const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const indexMarkup = fs.readFileSync('research-ui/static/index.html', 'utf8');
const styles = fs.readFileSync('research-ui/static/styles.css', 'utf8');
const appSource = fs.readFileSync('research-ui/static/app.js', 'utf8');
const contractPanel = indexMarkup.indexOf('id="contractsPanel"');
const marketPanel = indexMarkup.indexOf('class="market panel"');
const rightPanel = indexMarkup.indexOf('id="rightPanePanel"');
assert.ok(contractPanel >= 0 && marketPanel > contractPanel && rightPanel > marketPanel, 'workspace has contract, chart, and right panes in order');
assert.equal((indexMarkup.match(/id="newStrategyBtn"/g) || []).length, 1, 'new strategy has one top-level entry point');
assert.match(indexMarkup, /id="activeStrategySelect"[\s\S]*id="strategySettingsBtn"[\s\S]*data-work-mode="collect"[\s\S]*data-work-mode="review"/, 'top workflow has one strategy picker and two work modes');
assert.match(indexMarkup, /id="toggleContractsBtn"[^>]*aria-controls="contractsPanel"/);
assert.match(indexMarkup, /id="toggleStrategyResearchBtn"[^>]*aria-controls="rightPanePanel"/);
assert.match(indexMarkup, /id="rightPanePanel" class="research panel"/);
assert.match(indexMarkup, /id="currentSampleTab"[\s\S]*id="savedSamplesTab"/);
assert.match(indexMarkup, /id="savedSampleEditBtn"[^>]*>查看冻结行情/);
assert.match(indexMarkup, /id="trendContextBrushBtn"[^>]*>趋势背景高亮笔/);
assert.match(indexMarkup, /id="pullbackEndBrushBtn"[^>]*>回调结束判断高亮笔/);
assert.match(indexMarkup, /id="mainJudgmentPointBtn"[^>]*>回调结束判断点/);
assert.match(appSource, /status\.textContent='样本详情包含冻结行情与标注/);
assert.match(appSource, /\['回调结束判断点',s\.main_judgment_time==null\?'待完善':timeLabel\(s\.main_judgment_time\)\]/, 'saved judgment point uses the chart time formatter');
assert.doesNotMatch(appSource, /samples\/['\"]\+encodeURIComponent\(sampleId\)\+['\"]\/chart/, 'saved sample details do not request static chart generation');
assert.match(appSource, /state\.rightPane==='saved'&&state\.pendingSavedSample/,'opening a saved sample requires a manual current-tab action before editing');
assert.match(appSource, /function setMode\(m,opts=\{\}\)\{if\(m&&guardSavedViewMutation\(\)\)/, 'saved-view drawing modes are blocked');
assert.match(appSource, /if\(valid==='saved'&&state\.mode\)setMode\(null\)/, 'switching to saved view clears the active drawing mode');
assert.match(appSource, /clearBoxesBtn'\)\.addEventListener\('click',\(\)=>\{if\(guardSavedViewMutation\(\)\)/, 'clear-box mutation is blocked in saved view');
assert.match(appSource, /clearDraftBtn'\)\.addEventListener\('click',\(\)=>\{if\(guardSavedViewMutation\(\)\)/, 'clear-draft mutation is blocked in saved view');
assert.match(appSource, /clearMainJudgmentPointBtn'\)\?\.addEventListener\('click',\(\)=>\{if\(guardSavedViewMutation\(\)\)/, 'judgment-point mutation is blocked in saved view');
assert.match(appSource, /function saveSample\(asNew=false\)\{if\(guardSavedViewMutation\(\)\)/, 'sample save is blocked in saved view');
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
for (const id of ['directionField', 'categoryField', 'outcomeField', 'sampleNote', 'saveSampleBtn', 'saveAsBtn', 'clearDraftBtn']) assert.match(indexMarkup, new RegExp(`id="${id}"`), `${id} is present`);
assert.match(indexMarkup, /id="outcomeField"[\s\S]*value="success">成功（符合预期）[\s\S]*value="failure">失败（不符合预期）/);
for (const tool of ['entry_candles', 'exit_ma', 'exit_candles', 'entry-stop-loss', 'entry-point', 'add-position-point', 'exit-point', 'evolution-overall', 'evolution-stage']) assert.match(indexMarkup, new RegExp(`data-mode="${tool}"`));
assert.doesNotMatch(indexMarkup, /data-mode="add-position-stop-loss"/, 'supplemental stop is created with its point, not as a standalone case');
assert.match(indexMarkup, /id="dynamicMaPanel"/);
assert.ok(indexMarkup.indexOf('id="dynamicMaPanel"') > indexMarkup.indexOf('class="strategy-actions"'), 'dynamic MA chart is under the collapsed research materials entry');
assert.match(indexMarkup, /id="strategyDialog"[\s\S]*id="strategyPurpose"[\s\S]*id="researchObject"[\s\S]*id="focusMaOptions"/);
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
  addEventListener() {}, setAttribute(name, value) { this.attributes ||= {}; this.attributes[name] = value; }, observe() {}, showPicker() {}, querySelector() { return null; },
  get clientWidth() { return 800; }, get clientHeight() { return 500; }
} });
const splitterStyle = { '--research-min-width': '340px', '--market-min-width': '560px', '--layout-splitter-width': '10px', getPropertyValue(name) { return this[name] || ''; } };
const splitterLayout = { clientWidth: 1500, classList: { add() {}, remove() {} }, style: { setProperty() {}, removeProperty() {} } };
const splitterContracts = { getBoundingClientRect: () => ({ width: 226 }) };
const toolButtons = ['context','entry_ma','entry_candles','exit_ma','exit_candles','evolution-overall','ma-brush'].map(mode => ({ dataset: { mode, ...(mode==='entry_ma'||mode==='exit_ma'||mode==='ma-brush'?{toolObject:'ma'}:mode==='entry_candles'||mode==='exit_candles'?{toolObject:'candles'}:{}) }, hidden: false }));
const context = {
  CSS: { escape: value => String(value) },
  window: { LightweightCharts: null, addEventListener() {}, setInterval() { return 0; }, confirm() { return true; }, getComputedStyle: () => splitterStyle, ResearchUI: null },
  document: { getElementById: id => elements[id], querySelector: selector => selector === '.layout' ? splitterLayout : selector === '.contracts' ? splitterContracts : null, querySelectorAll: selector => selector === '[data-evolution-feedback-key]' ? (elements.evolutionFeedbackInputs || []) : selector === '#quickDrawingTools [data-mode]' ? toolButtons : [] },
  getComputedStyle: () => splitterStyle,
  fetch: async () => { throw new Error('test stub'); },
  AbortController,
  ResizeObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame: fn => fn(),
  console, setTimeout, clearTimeout, setInterval: () => 0
};
vm.createContext(context);
const startupTestSource = fs.readFileSync('research-ui/static/app.js', 'utf8').replace('window.__strategyFolderTest={getState:', 'window.__strategyFolderTest={selectStrategy,getState:');
vm.runInContext(startupTestSource, context);
const { sma, n, isPositiveGap, MAS, groupKey, chartTimeToSeconds, chartVisibleRange, normalizeLine, stopLossPrice, sampleToDraft, emptyDraft, canSaveDraft } = context.window.ResearchUI;
const scanUI = context.window.ResearchUI;
const toolState=context.window.__ruleMatchTest.getState();
const stateAfterInit={...toolState};
const restoreState=()=>{for(const key of Object.keys(toolState))delete toolState[key];Object.assign(toolState,stateAfterInit);};
const toolByMode=mode=>toolButtons.find(button=>button.dataset.mode===mode);
const originalPane=toolState.rightPane;toolState.rightPane='saved';toolState.reviewCaptureSession=null;assert.equal(context.window.ResearchUI.savedViewIsReadOnly(),true,'saved sample view is read-only');toolState.reviewCaptureSession={captureMode:true};assert.equal(context.window.ResearchUI.savedViewIsReadOnly(),false,'capture review mode keeps its existing editor workflow');toolState.reviewCaptureSession=null;assert.equal(context.window.ResearchUI.setMode('entry-point'),false,'saved view blocks ordinary drawing modes');toolState.rightPane=originalPane;
toolState.strategy={purpose:'entry',research_object:'ma'};toolState.rightPane='current';toolState.scanEvidence=null;context.window.ResearchUI.renderQuickDrawingTools();
assert.equal(toolByMode('context').hidden,true,'MA entry research hides only the manual background-box tool');
assert.equal(toolByMode('entry_ma').hidden,true,'MA entry research hides the old entry MA frame tool');
assert.equal(toolByMode('ma-brush').hidden,true,'entry MA research uses purpose-labeled pens instead of the generic pen');
assert.equal(elements.trendContextBrushBtn.hidden,false,'entry MA research exposes the trend-context pen');
assert.equal(elements.pullbackEndBrushBtn.hidden,false,'entry MA research exposes the pullback-end evidence pen');
assert.equal(elements.mainJudgmentPointBtn.hidden,false,'entry MA research exposes the independent main judgment point');
toolState.strategy={purpose:'exit',research_object:'ma'};scanUI.renderQuickDrawingTools();
assert.equal(toolByMode('context').hidden,true,'MA exit research also hides the background-box tool');
assert.equal(toolByMode('entry_ma').hidden,true,'MA exit research also hides the entry MA frame tool');
assert.equal(toolByMode('exit_ma').hidden,false,'the exit MA frame control keeps its existing purpose-specific behavior');
assert.equal(elements.maBrushModeBtn.hidden,false,'exit MA keeps its generic MA brush');
assert.equal(elements.trendContextBrushBtn.hidden,true,'semantic entry pens do not appear for exit studies');
assert.equal(elements.mainJudgmentPointBtn.hidden,true,'main judgment point does not appear for exit studies');
toolState.strategy={purpose:'entry',research_object:'candles'};context.window.ResearchUI.renderQuickDrawingTools();
assert.equal(toolByMode('context').hidden,false,'candlestick research retains the manual background-box tool');
assert.equal(toolByMode('entry_candles').hidden,false,'candlestick research retains its candle-combination frame');
assert.equal(toolByMode('entry_ma').hidden,true,'candlestick research continues to filter out the MA-only frame');
toolState.strategy={purpose:'evolution'};context.window.ResearchUI.renderQuickDrawingTools();
assert.equal(toolByMode('evolution-overall').hidden,false,'evolution keeps its overall-range tool');
assert.equal(toolByMode('context').hidden,true,'evolution does not expose trade background tools');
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
assert.equal(JSON.stringify(MAS.map(x => x.width)), '[2,2,2,2,2,2,2,2,2]');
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
assert.equal(context.window.ResearchUI.mainJudgmentAllowsSegment({semantic_role:'pullback_end_evidence',end_time:30}),false,'classified segment cannot extend after the judgment bar');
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
for(const key of Object.keys(renderState))delete renderState[key];Object.assign(renderState,stateBeforeRenderTests);
const sampleUI=context.window.__sampleFocusTest,sampleState=sampleUI.getState(),rafQueue=[],renderedCharts=[];
context.requestAnimationFrame=fn=>{rafQueue.push(fn);return rafQueue.length;};
context.window.LightweightCharts={CandlestickSeries:{},CrosshairMode:{Normal:0},createChart(){const calls=[];const scale={fitContent(){},subscribeVisibleTimeRangeChange(){},setVisibleRange(r){calls.push(r);},setVisibleLogicalRange(r){calls.push(r);}};const chart={calls,removed:false,timeScale(){return scale;},addSeries(){return {setData(){}};},subscribeCrosshairMove(){},remove(){this.removed=true;}};renderedCharts.push(chart);return chart;}};
sampleState.bars=focusBars;
sampleUI.renderChart({visibleRange:{from:focusBars[100].time,to:focusBars[120].time}});
sampleUI.renderChart({visibleRange:{from:focusBars[300].time,to:focusBars[330].time}});
assert.equal(rafQueue.length,2,'each chart render schedules only its post-render overlay callback');
assert.equal(renderedCharts[0].calls.length,1,'the first chart range is applied before its first overlay');
assert.equal(renderedCharts[1].calls.length,1,'the newer sample range is applied before its first overlay');
assert.equal(renderedCharts[1].calls[0].from,focusBars[300].time);
assert.equal(renderedCharts[1].calls[0].to,focusBars[330].time, 'MA overlay has the correct focus range before any post-render redraw');
const focusBarVisits=focusBars.filter(row=>row.time>=renderedCharts[1].calls[0].from&&row.time<=renderedCharts[1].calls[0].to).length;
assert.equal(focusBarVisits,31,'the initial MA overlay needs only 31 of 8,048 bars for this sample window');
assert.ok(focusBarVisits/focusBars.length<0.01,'the initial overlay visits less than one percent of the full frozen history');
rafQueue.shift()();
assert.equal(renderedCharts[0].calls.length,1,'obsolete chart callback cannot set a range');
assert.equal(renderedCharts[1].calls.length,1,'the first render callback does not reapply or widen the sample range');
rafQueue.shift()();
assert.equal(renderedCharts[1].calls.length,1,'the current render callback schedules overlays without resetting focus');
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
assert.equal(scanUI.sourceInfo(sameProductTianqin).label, '天勤指数 (TQIndex)');
assert.equal(scanUI.sourceInfo({ id: 'TQIndex:KQ.I@CZCE.SA', source: 'TQIndex' }).key, 'tianqin', 'TQIndex source spelling shares the Tianqin provider display key');
assert.equal(scanUI.sourceInfo({ id: 'local:ABC', source: 'tianqin' }).label, '天勤指数 (TQIndex)', 'lowercase source name is recognized without changing provider ID');
assert.equal(scanUI.sourceInfo({ id: 'wind:RETIRED', source: 'Wind' }).key, 'source:wind', 'retired source names receive only the generic fallback');
scanState.contracts = [sameProductTianqin, { id: 'mt4:EA:EURUSD', source: 'MT4 EA', symbol: 'EURUSD', name: 'EURUSD', timeframes: ['5m'] }];
scanState.collapsedGroups = new Set([JSON.stringify(['source', 'tianqin']), scanUI.contractGroupKey(sameProductTianqin)]);
scanUI.renderContracts('');
let contractMarkup = elements.contractList.innerHTML;
assert.doesNotMatch(contractMarkup, /Wind/, 'catalog contains no retired Wind source');
assert.match(contractMarkup, /MT4/, 'catalog renders MT4 source parent');
assert.match(contractMarkup, /天勤指数 \(TQIndex\)/, 'catalog renders TQIndex display label');
assert.equal((contractMarkup.match(/contract-subgroup-toggle/g)||[]).length, 0, 'Tianqin and MT4 use direct contract cards');
assert.match(contractMarkup, /source-group-items[^>]*hidden/, 'source collapse state is rendered');
assert.match(contractMarkup, /source-group-items[^>]*hidden/, 'source-level collapse state remains available');
scanUI.renderContracts('tianqin');
assert.match(elements.contractList.innerHTML, /P2701\.DCE/, 'searching by source name finds its contracts');
assert.doesNotMatch(elements.contractList.innerHTML, /source-group-items[^>]*hidden/, 'search temporarily expands matching groups');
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
  return { ok: expected.ok ?? true, status: expected.status ?? 200, statusText: expected.statusText ?? 'OK', async json() { return expected.bodyOut; } };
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
assert.match(elements.sampleList.innerHTML, /S-1[\s\S]*待判断[\s\S]*data-edit="S-1"[\s\S]*data-delete="S-1"[\s\S]*wind:AAA · 120m[\s\S]*持仓方向/,
  'saved rows show the independent outcome and place the instrument and direction on the next line');
assert.match(elements.sampleList.innerHTML, /S-2[\s\S]*符合预期/, 'outcome is rendered from its own field, regardless of legacy category');
assert.doesNotMatch(elements.sampleList.innerHTML, /无备注/, 'empty sample notes do not add placeholder text');
assert.equal((elements.sampleList.innerHTML.match(/class="sample-note"/g) || []).length, 1, 'only non-empty notes render as one-line notes');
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
responses.push({ url: '/api/bars?contract_id=vendor%3AXYZ1&timeframe=5m', bodyOut: { bars: [{ time: 600, open: 6, high: 7, low: 5, close: 6 }], dataset_id: 'D-MANUAL' } });
await scanUI.refreshCatalog();
assert.equal(scanState.datasetId, 'D-MANUAL', 'manual catalog refresh reloads the currently selected bars even when the catalog fingerprint is unchanged; requests: ' + requestedUrls.slice(-4).join(', '));
assert.equal(scanState.bars[0].time, 600, 'manual catalog refresh remains an explicit way to reload the current timeframe');
assert.equal(latestContract.id, scanState.contract.id);

scanState.contract = null;
scanState.contracts = [];
responses.push({ url: '/api/catalog', bodyOut: { contracts: [{ id: 'vendor:INIT', symbol: 'INIT', timeframes: ['1d'], versions: ['v1'] }], timeframes: [{ id: '1d' }] } });
responses.push({ url: '/api/bars?contract_id=vendor%3AINIT&timeframe=1d', bodyOut: { bars: [{ time: 700, open: 7, high: 8, low: 6, close: 7 }], dataset_id: 'D-INITIAL' } });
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
overlayState.savedAnnotations=Array.from({length:12},(_,i)=>({contract_id:'C-OVERLAY',timeframe:'1d',strategy_id:i%2?'STR-A':'STR-B',strategy_name:i%2?'MA策略':'K线策略',sample_id:i<2?'S0001':'S'+String(i+1).padStart(4,'0'),dataset_id:i===0?'':`D${i}`,time_basis:i===1?'unknown':'basis',context:{start_time:1,end_time:2,low:9,high:12},note:'fixture'})).concat([{contract_id:'OTHER',timeframe:'1d',strategy_id:'STR-X',sample_id:'OUT',context:{start_time:1,end_time:2,low:9,high:12}}]);
context.window.ResearchUI.drawSavedAnnotations();
assert.ok(overlayLayer.innerHTML.includes('saved-annotation-status'),'missing or unknown data versions render only a small unverifiable hint');
assert.doesNotMatch(overlayLayer.innerHTML,/saved-time-only|saved-frozen-box/,'unverified samples never paint stale chart geometry');
assert.doesNotMatch(overlayLayer.innerHTML,/data-saved-sample="OUT"/,'annotations from another contract are excluded');
assert.deepEqual(priceCalls,[],'unknown and missing versions never send old prices to chart coordinates');
const clusterMatch=overlayLayer.innerHTML.match(/data-saved-cluster="([^"]+)"/);
assert.ok(clusterMatch,'overlapping labels are presented as a selectable cluster');
const clusterMembers=clusterMatch[1].split(',');
assert.equal(clusterMembers.length,12,'dense cluster retains every sample, including entries beyond the first eight');
assert.ok(clusterMembers.includes('STR-A::S0001')&&clusterMembers.includes('STR-B::S0001'),'cluster keys combine strategy and sample identity');overlayState.datasetId='D-GOOD';overlayState.datasetMeta={time_basis:'utc-close'};priceCalls=[];
overlayState.savedAnnotations=[
  {contract_id:'C-OVERLAY',timeframe:'1d',strategy_id:'STR-A',sample_id:'MATCH',dataset_id:'D-GOOD',time_basis:'utc-close',context:{start_time:1,end_time:2,low:9,high:12}},
  {contract_id:'C-OVERLAY',timeframe:'1d',strategy_id:'STR-B',sample_id:'NULL-PRICE',dataset_id:'D-GOOD',time_basis:'utc-close',context:{start_time:1,end_time:2,low:null,high:null}}
];
context.window.ResearchUI.drawSavedAnnotations();
assert.deepEqual(priceCalls,[],'the lightweight sample list does not project old prices before geometry verification');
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
      dependencies:[{start_time:1,end_time:2,bars:[{...dependencyBars[0],close:999},dependencyBars[1]]}]
    })
  };
};
context.window.ResearchUI.drawSavedAnnotations();context.window.ResearchUI.drawSavedAnnotations();
await new Promise(resolve=>setImmediate(resolve));
context.window.ResearchUI.drawSavedAnnotations();
assert.equal(geometryFetches,1,'a dependency mismatch does not trigger an annotation request loop');
assert.match(overlayLayer.innerHTML,/历史行情有差异/,'a changed local window is reduced to the small original-chart hint');
overlayState.strategySelectionInFlight=true;
assert.equal(await context.window.ResearchUI.editSavedSampleFromDialog('STR-A','MATCH'),false,'sample edit is refused while strategy selection is in flight');
overlayState.strategySelectionInFlight=false;
// Saved detail is JSON-backed and never requests a static chart.
const savedDialog=elements.savedSampleDialog,savedImg=elements.savedSampleFrozenChart,savedStatus=elements.savedChartStatus,savedEdit=elements.savedSampleEditBtn;
savedDialog.dataset={};savedDialog.showModal=()=>{savedDialog.open=true;};savedImg.removeAttribute=function(name){if(name==='src')delete this.src;};
context.fetch=async()=>({ok:true,status:200,statusText:'OK',json:async()=>({sample:{id:'S-1',revision:1,contract_id:'X.CZC',timeframe:'1d',dataset_id:'fixture',main_judgment_time:20,ma_segments:[{period:5,semantic_role:'pullback_end_evidence'}]},strategy:{id:'STR-A',name:'fixture'}})});
await context.window.ResearchUI.openSavedSample('STR-A','S-1');
assert.equal(savedImg.hidden,true,'saved detail does not request or display a static chart');
assert.equal(savedImg.src,undefined,'saved detail never assigns a chart image URL');
assert.match(savedStatus.textContent,/冻结行情与标注/,'saved detail offers the frozen-data view');
assert.equal(savedEdit.disabled,false,'frozen-data view action remains enabled');
assert.equal(savedEdit.textContent,'查看冻结行情','the saved detail action is read-only view');
console.log('frontend pure tests passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
