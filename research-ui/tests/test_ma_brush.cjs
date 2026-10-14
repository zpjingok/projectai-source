const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const markup = fs.readFileSync(path.join(__dirname, '..', 'static', 'index.html'), 'utf8');
const styles = fs.readFileSync(path.join(__dirname, '..', 'static', 'styles.css'), 'utf8');
const source = fs.readFileSync(path.join(__dirname, '..', 'static', 'app.js'), 'utf8');
assert.match(markup, /id="maBrushModeBtn"[^>]*>均线高亮笔/);
assert.match(markup, /id="undoMaHighlightBtn"[^>]*>撤销高亮/);
assert.match(markup, /id="maSegmentList"/);
assert.match(styles, /\.ma-user-highlight-preview/);
assert.match(styles, /\.ma-segment-list\s*\{[^}]*gap:\s*3px/s,
  'the segment list keeps rows compact');
assert.doesNotMatch(styles, /\.ma-segment-list\s*\{[^}]*max-height:/s,
  'the segment list grows inside the annotation panel scroll area');
assert.match(markup, /id="sampleNote"[\s\S]*class="draft-actions"[\s\S]*id="maSegmentPanel"/,
  'save actions sit after the sample note and before the MA segment list');
assert.match(source, /ResearchMAUnderlay\?\.sync\(/, 'user MA strokes use the native underlay below candles');
assert.match(source, /state\.mode==='ma-brush'\|\|/,
  'the generic box handler must leave brush pointer input to its dedicated handler');
assert.match(source, /function setRightPane\([^]*?renderQuickDrawingTools\(\)/,
  'changing between current and saved panes refreshes brush availability');
assert.match(source, /finally\{state\.sampleSaveInFlight=null;[^]*?renderQuickDrawingTools\(\);if\(token\.keepEditor&&token\.savedIdentity\)drawAnnotations\(\);\}/,
  'a retained editor redraws after the save lock is released');

function makeElement() {
  return {
    innerHTML: '', textContent: '', value: '', hidden: false, disabled: false,
    checked: false, dataset: {}, options: [], style: {}, clientWidth: 1000, clientHeight: 400,
    listeners: [], capturedPointers: new Set(),
    classList: { toggle() {}, add() {}, remove() {} },
    previousElementSibling: { classList: { toggle() {} } },
    addEventListener(type, handler, options) { this.listeners.push({ type, handler, capture: options === true || Boolean(options?.capture) }); },
    setPointerCapture(id) { this.capturedPointers.add(id); },
    hasPointerCapture(id) { return this.capturedPointers.has(id); },
    releasePointerCapture(id) { this.capturedPointers.delete(id); },
    getBoundingClientRect() { return { left: 0, top: 0, width: this.clientWidth, height: this.clientHeight }; },
    setAttribute() {}, showPicker() {}, querySelector() { return null; },
  };
}
const elements = new Proxy({}, { get: (o, k) => o[k] ||= makeElement() });
const debugLogs = [];
const context = {
  window: { LightweightCharts: null, addEventListener() {}, setInterval() { return 0; }, confirm() { return false; } },
  document: { getElementById: id => elements[id], querySelector: () => null, querySelectorAll: () => [] },
  fetch: () => new Promise(() => {}),
  ResizeObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame: fn => fn(), console: { ...console, debug: (...args) => debugLogs.push(args) }, setTimeout, clearTimeout, setInterval: () => 0,
};
vm.createContext(context);
vm.runInContext(source, context);

const ui = context.window.ResearchUI;
const state = context.window.__sampleFocusTest.getState();
const bars = [
  { time: 10, close: 50, is_complete: true },
  { time: 20, close: 50, is_complete: true },
  { time: 30, close: 53, is_complete: false },
  { time: 40, close: 55, is_complete: true },
];
state.strategy = { id: 'STR-MA', purpose: 'entry', research_object: 'ma' };
state.rightPane = 'current';
state.scanEvidence = null;
state.bars = bars;
state.hiddenMa = new Set();
state.activeMaConfig = [{ period: 2, color: '#f00', width: 1 }, { period: 5, color: '#3699B5', width: 2 }, { period: 10, color: '#000000', width: 2 }];
state.maCache = new Map([
  [2, new Map([[10, 50], [20, 50], [30, 50], [40, 50]])],
  [5, new Map([[10, 50], [20, 50], [30, 53], [40, 55]])],
  [10, new Map([[10, 70], [20, 50], [30, 70], [40, 40]])],
]);
state.chart = { timeScale: () => ({ timeToCoordinate: t => Number(t), coordinateToLogical: x => Number(x) / 10 - 1, getVisibleRange: () => ({ from: 0, to: 100 }), getVisibleLogicalRange: () => ({ from: 0, to: 3 }), width: () => 1000, height: () => 360 }) };
state.candle = { priceToCoordinate: value => 200 - Number(value) };

assert.equal(ui.maBrushEligible(), true, 'the manual brush is available in an MA entry study');
assert.equal(ui.maBrushCandidateAt(20, 150).period, 5, 'unsupported visible periods are filtered at a crossing');
assert.equal(ui.maBrushCandidateAt(10, 130).period, 10, 'hover snapping follows the closest visible MA');
assert.equal(ui.maBrushCandidateAt(10, 137).period, 10, 'the snap tolerance includes a seven-pixel offset');
assert.equal(ui.maBrushCandidateAt(10, 139).period, 10, 'snap distance follows the visible MA segment, not only its nearest bar node');
assert.equal(ui.maBrushCandidateAt(10, 140, 3), null, 'the snap tolerance still rejects points too far from every stroke');
const priorMa5 = state.maCache.get(5);
state.hiddenMa.add(2); state.hiddenMa.add(10);
state.maCache.set(5, new Map([[10, 50], [20, 100], [30, 50], [40, 50]]));
assert.equal(ui.maBrushCandidateAt(15, 125)?.period, 5,
  'a visible MA segment can be selected between its bar nodes');
state.bars = bars.map((row, index) => index === 1 ? { ...row, gap_before: true } : row);
assert.equal(ui.maBrushCandidateAt(15, 125), null,
  'stroke hit testing does not interpolate across an explicit market gap');
state.bars = bars; state.maCache.set(5, priorMa5); state.hiddenMa.clear();
assert.equal(ui.closestMaRowAtX(20, 5).period, 5,
  'a drag that crosses another MA continues to use its locked period');
assert.equal(ui.closestMaRowAtX(30, 5), null,
  'the endpoint search will not jump across an incomplete bar to a distant completed bar');
assert.equal(ui.maBrushEndpointAtX(90, 5).row.time, 40,
  'a release in the empty space to the right reaches the last visible completed MA bar');
assert.equal(ui.maBrushEndpointAtX(-20, 5), null,
  'the right-edge fallback does not change drags into empty space on the left');
assert.equal(ui.maSegmentFromDrag(5, bars[3], ui.maBrushEndpointAtX(90, 5).row, 'right-edge').end_time, 40,
  'a right-edge release can commit at the last completed bar');
state.bars = [...bars.slice(0, 2), { ...bars[2], is_complete: false }];
state.chart = { timeScale: () => ({ timeToCoordinate: t => Number(t), coordinateToLogical: x => Number(x) / 10 - 1, getVisibleLogicalRange: () => ({ from: 0, to: 2 }), width: () => 1000 }) };
assert.equal(ui.maBrushEndpointAtX(90, 5).row.time, 20,
  'the fallback stops before an unfinished final bar');
state.bars = bars;
state.chart = { timeScale: () => ({ timeToCoordinate: t => Number(t), coordinateToLogical: x => Number(x) / 10 - 1, getVisibleRange: () => ({ from: 0, to: 100 }), getVisibleLogicalRange: () => ({ from: 0, to: 3 }), width: () => 1000, height: () => 360 }) };
state.hiddenMa.add(10);
assert.equal(ui.maBrushCandidateAt(10, 130), null, 'hidden MA lines are not eligible for snapping');
state.hiddenMa.clear();

const reversed = ui.maSegmentFromDrag(5, bars[1], bars[0], 'ma-segment-test');
assert.deepEqual(JSON.parse(JSON.stringify(reversed)), {
  id: 'ma-segment-test', period: 5, start_time: 10, end_time: 20, semantic_role: 'unclassified', note: '',
}, 'reverse drags are ordered by actual bar sequence');
assert.equal(ui.maSegmentFromDrag(5, bars[2], bars[3], 'bad'), null,
  'an incomplete bar cannot become a segment endpoint');
assert.equal(ui.maSegmentFromDrag(5, bars[0], bars[3], 'crosses-incomplete'), null,
  'a segment cannot silently span an incomplete bar');
assert.equal(ui.maSegmentFromDrag(300, bars[0], bars[1], 'unsupported'), null,
  'only MA periods supported by the persisted v2 contract can be saved');

const saved = ui.sampleToDraft({ ma_segments: [{
  id: 'frozen-1', period: 5, start_time: 10, end_time: 40, semantic_role: 'unclassified', note: 'recheck',
  annotation_role: 'ma_attention',
  display_points: [{ time: 10, value: 50 }, { time: 20, value: 51, gap_before: true }, { time: 40, value: 55 }],
  research_points: [{ time: 10, value: null }, { time: 20, value: 51 }],
  calculation: { version: 'test' }, quality: { status: 'warmup' },
}] });
assert.equal(saved.ma_segments[0].display_points.length, 3, 'frozen display values reopen for drawing');
assert.equal(saved.ma_segments[0].research_points[0].value, null, 'unknown research values stay null');
assert.equal(ui.canSaveDraft(saved), true, 'an MA brush segment alone is sufficient to save a sample');
assert.equal(ui.canSaveDraft(ui.emptyDraft()), false, 'an empty MA segment list does not enable save');

state.draft = saved;
state.sampleSaveInFlight = null;
state.rightPane = 'current';
ui.renderQuickDrawingTools();
assert.equal(elements.maBrushModeBtn.hidden, true, 'entry MA uses the two purpose-labeled pens');
assert.equal(elements.trendContextBrushBtn.hidden, false, 'trend-context pen is available in current-sample editing');
assert.equal(elements.pullbackEndBrushBtn.hidden, false, 'pullback-end pen is available in current-sample editing');
assert.equal(elements.mainJudgmentPointBtn.hidden, false, 'main judgment point is available in current-sample editing');
assert.equal(elements.maSegmentPanel.hidden, false, 'saved highlights reappear in the current-sample panel');
state.rightPane = 'saved';
ui.renderQuickDrawingTools();
assert.equal(elements.maBrushModeBtn.hidden, true, 'entry MA still uses the two purpose-labeled pens in the saved-samples pane');
assert.equal(elements.trendContextBrushBtn.hidden, false, 'the semantic pen can start a new sample from the saved-samples pane');
assert.equal(elements.mainJudgmentPointBtn.hidden, false, 'the judgment point can start a new sample from the saved-samples pane');
assert.equal(elements.maSegmentPanel.hidden, false, 'the brush controls stay available when saved view allows a new sample');
state.rightPane = 'current';
state.sampleSaveInFlight = {};
ui.renderQuickDrawingTools();
assert.equal(elements.pullbackEndBrushBtn.hidden, true, 'the semantic pen remains locked while a sample save is in flight');
state.sampleSaveInFlight = null;
ui.renderQuickDrawingTools();
assert.equal(elements.trendContextBrushBtn.hidden, false, 'the semantic pen returns after the save lock clears');

state.contract = { id: 'wind:TEST' };
state.timeframe = '1d';
state.datasetId = 'DATA-1';
state.draft = saved;
const payload = ui.serializePayload();
assert.deepEqual(JSON.parse(JSON.stringify(payload.ma_segments)), [{
  id: 'frozen-1', period: 5, start_time: 10, end_time: 40, semantic_role: 'unclassified', note: 'recheck',
}], 'POST/PATCH payloads retain the semantic role with the user-authored segment');

const range = ui.sampleFocusRange({ ma_segments: [{ start_time: 20, end_time: 40 }] }, bars);
assert.ok(range.from <= 20 && range.to >= 40, 'saved chart focus includes segment endpoints');

state.draft = { ...saved, context: { start_time: 10, end_time: 20, low: 45, high: 55 } };
state.maSegmentUndo = [];
ui.updateMaSegmentNote('frozen-1', 'edited note');
assert.equal(state.draft.ma_segments[0].note, 'edited note', 'note input updates the draft immediately');
assert.equal(state.maSegmentUndo.length, 0, 'typing alone does not create an undo step');
ui.commitMaSegmentNoteEdit();
assert.equal(state.maSegmentUndo.length, 1, 'committing the note creates one MA-only undo step');
assert.equal(ui.undoMaSegment(), true, 'the dedicated undo restores a committed MA note');
assert.equal(state.draft.ma_segments[0].note, 'recheck');
assert.deepEqual(JSON.parse(JSON.stringify(state.draft.context)), { start_time: 10, end_time: 20, low: 45, high: 55 },
  'undo leaves unrelated context annotations intact');

state.draft = saved;
state.maCache = new Map([[5, new Map([[10, 50], [20, 51], [40, 55]])], [10, new Map()]]);
elements.maLayer.innerHTML = '';
ui.drawMALayer();
assert.match(elements.maLayer.innerHTML, /ma-user-highlight/,
  'manual attention renders in its own layer class, separately from rule highlights');
assert.equal((elements.maLayer.innerHTML.match(/<circle class="ma-user-highlight/g) || []).length, 1,
  'a one-bar piece before a gap is visible as a dot');
assert.equal((elements.maLayer.innerHTML.match(/<path class="ma-user-highlight/g) || []).length, 1,
  'the post-gap display path is separate and cannot connect across the gap');
state.rightPane = 'match';
ui.drawMALayer();
assert.doesNotMatch(elements.maLayer.innerHTML, /ma-user-highlight/,
  'manual study attention clears when the chart enters match review');

function dispatchChart(type, pointerId, { target = elements.chart, x = 10, y = 150 } = {}) {
  const event = {
    type, target, pointerId, button: 0, isPrimary: true, clientX: x, clientY: y,
    preventDefault() {}, stopPropagation() {},
  };
  const listeners = elements.chart.listeners.filter(item => item.type === type);
  for (const item of [...listeners.filter(x => x.capture), ...listeners.filter(x => !x.capture)]) item.handler(event);
}
state.bars = bars.map(row => ({ ...row, is_complete: true }));
state.maCache.set(5, new Map([[10, 50], [20, 51], [30, 53], [40, 55]]));
state.hiddenMa.add(2); state.hiddenMa.add(10);
state.strategy = { id: 'STR-MA', purpose: 'entry', research_object: 'ma' };
state.rightPane = 'current';
state.scanEvidence = null;
state.draft = ui.emptyDraft();
state.sampleSaveInFlight = null;
assert.equal(ui.setMode('ma-brush'), true);
dispatchChart('pointerdown', 7, { x: 10, y: 150 });
assert.equal(state.maBrushDrag?.id, 7, 'the active pointer owns the MA brush drag');
dispatchChart('pointercancel', 99);
assert.equal(state.maBrushDrag?.id, 7, 'an unrelated pointercancel does not cancel the MA brush drag');
assert.equal(state.mode, 'ma-brush', 'an unrelated pointercancel does not exit MA brush mode');
const childCanvas = {};
dispatchChart('lostpointercapture', 7, { target: childCanvas });
assert.equal(state.maBrushDrag?.id, 7, 'a bubbled child-canvas lost capture does not cancel the chart-owned drag');
dispatchChart('lostpointercapture', 99);
assert.equal(state.maBrushDrag?.id, 7, 'a lost capture from another pointer does not cancel the MA brush drag');
dispatchChart('lostpointercapture', 7);
assert.equal(state.maBrushDrag, null, 'the matching chart lost capture cancels the active preview');
assert.equal(state.mode, 'ma-brush', 'cancelling one stroke leaves the brush ready for another stroke');
assert.match(elements.toast.textContent, /本次高亮已取消，请重新划线/,
  'a matching cancellation explains that only the in-progress highlight was cancelled');
dispatchChart('pointerdown', 9, { x: 10, y: 150 });
dispatchChart('pointercancel', 9);
assert.equal(state.maBrushDrag, null, 'the matching pointercancel cancels its in-progress preview');
assert.equal(state.mode, 'ma-brush', 'a pointercancel leaves the brush mode ready for another stroke');
dispatchChart('pointerdown', 8, { x: 10, y: 150 });
dispatchChart('pointerup', 8, { x: 20, y: 149 });
assert.equal(state.draft.ma_segments.length, 1, 'a matching pointerup commits the MA segment');
assert.equal(state.mode, 'ma-brush', 'the brush remains active after a successful commit');
dispatchChart('lostpointercapture', 8);
assert.equal(state.draft.ma_segments.length, 1, 'a late lost capture after pointerup cannot remove the committed segment');
const lifecycleLogs = debugLogs.map(([message]) => JSON.parse(message.slice('[MA brush] '.length)));
assert.ok(lifecycleLogs.some(event => event.type === 'start'), 'debug lifecycle includes a gesture start');
assert.ok(lifecycleLogs.some(event => event.type === 'cancel' && event.reason === 'pointercancel'),
  'debug lifecycle records pointer cancellation reasons');
assert.ok(lifecycleLogs.some(event => event.type === 'commit' && event.segmentCount === 1 && event.segmentId),
  'debug lifecycle records the committed segment identity and draft count');
assert.equal(ui.setMode('context'), true);
dispatchChart('pointerdown', 11, { x: 20, y: 150 });
assert.ok(state.mode === 'context', 'a generic annotation tool starts normally');
dispatchChart('pointercancel', 99);
assert.equal(state.mode, 'context', 'an unrelated pointercancel cannot cancel another tool drag');
dispatchChart('pointercancel', 11);
assert.equal(state.mode, null, 'the owning pointercancel still cancels a generic annotation drag');

console.log('MA brush tests passed');
