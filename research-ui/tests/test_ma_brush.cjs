const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const markup = fs.readFileSync(path.join(__dirname, '..', 'static', 'index.html'), 'utf8');
const styles = fs.readFileSync(path.join(__dirname, '..', 'static', 'styles.css'), 'utf8');
const source = fs.readFileSync(path.join(__dirname, '..', 'static', 'app.js'), 'utf8');
assert.match(markup, /id="maBrushModeBtn"[^>]*>均线高亮笔/);
assert.match(markup, /id="undoMaHighlightBtn"[^>]*>撤销标注/);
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
  window: { LightweightCharts: null, listeners: [], addEventListener(type, handler, options) { this.listeners.push({ type, handler, capture: options === true || Boolean(options?.capture) }); }, setInterval() { return 0; }, confirm() { return false; } },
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
assert.equal(ui.maSegmentFromDrag(7, bars[0], bars[1], 'unsupported'), null,
  'only MA periods supported by the persisted v2 contract can be saved');
for (const period of [300, 600]) {
  state.maCache.set(period, new Map(bars.map(row => [row.time, 50])));
  assert.equal(ui.maSegmentFromDrag(period, bars[0], bars[1], `ma${period}`)?.period, period,
    `MA${period} shown on the chart can be highlighted (ZPJ 2026-11-07)`);
  state.maCache.delete(period);
}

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

function makePointerEvent(type, pointerId, { target, x = 10, y = 150, pointerType = 'mouse', buttons = type === 'pointerup' ? 0 : 1 } = {}) {
  let stopped = false;
  return {
    type, target, pointerId, pointerType, buttons, key: arguments[2]?.key, button: 0,
    isPrimary: arguments[2]?.isPrimary !== false, clientX: x, clientY: y,
    preventDefault() {}, stopPropagation() { stopped = true; }, get propagationStopped() { return stopped; },
  };
}
function dispatchChart(type, pointerId, opts = {}) {
  const event = makePointerEvent(type, pointerId, { target: opts.target || elements.chart, ...opts });
  for (const item of context.window.listeners.filter(x => x.type === type && x.capture)) item.handler(event);
  if (event.propagationStopped) return event;
  const listeners = elements.chart.listeners.filter(item => item.type === type);
  for (const item of [...listeners.filter(x => x.capture), ...listeners.filter(x => !x.capture)]) {
    item.handler(event);
    if (event.propagationStopped) break;
  }
  return event;
}
function dispatchWindow(type, pointerId, opts = {}) {
  const event = makePointerEvent(type, pointerId, { target: opts.target || { id: 'outside-control', tagName: 'BUTTON' }, ...opts });
  const listeners = context.window.listeners.filter(item => item.type === type);
  for (const item of [...listeners.filter(x => x.capture), ...listeners.filter(x => !x.capture)]) {
    item.handler(event);
    if (event.propagationStopped) break;
  }
  return event;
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
state.maBrushRole = 'trend_context';
dispatchChart('pointerdown', 13, { x: 10, y: 150 });
dispatchWindow('pointercancel', 13);
assert.equal(state.draft.firstTrendStrokeCommitted, false, 'cancelling a trend-line preview does not consume the attempt');
dispatchChart('pointerdown', 14, { x: 10, y: 150 });
const validMaCache = state.maCache.get(5);
validMaCache.delete(10);
dispatchWindow('pointerup', 14, { x: 10, y: 150 });
state.maCache.set(5, validMaCache);
validMaCache.set(10, 50);
assert.equal(state.draft.ma_segments.length, 0, 'an invalid committed range is rejected');
assert.equal(state.draft.firstTrendStrokeCommitted, false, 'an invalid trend stroke does not consume the attempt');
dispatchChart('pointerdown', 7, { x: 10, y: 150 });
assert.equal(state.maBrushDrag?.id, 7, 'the chart pointerdown starts the MA brush drag');
dispatchWindow('pointercancel', 99);
assert.equal(state.maBrushDrag?.id, 7, 'an unrelated pointercancel does not cancel the MA brush drag');
assert.equal(state.mode, 'ma-brush', 'an unrelated pointercancel does not exit MA brush mode');
const childCanvas = { id: 'lw-canvas', tagName: 'CANVAS' };
dispatchChart('lostpointercapture', 7, { target: childCanvas });
assert.equal(state.maBrushDrag?.id, 7, 'a bubbled child-canvas lost capture does not cancel the chart-owned drag');
dispatchChart('lostpointercapture', 99);
assert.equal(state.maBrushDrag?.id, 7, 'a lost capture from another pointer does not cancel the MA brush drag');
dispatchChart('lostpointercapture', 7);
assert.equal(state.maBrushDrag?.id, 7, 'matching lost capture is logged but retains the in-progress preview');
dispatchWindow('pointermove', 7, { x: 20, y: 149, target: { id: 'outside-panel', tagName: 'DIV' } });
assert.ok(state.maBrushDrag?.end?.time === 20, 'window capture continues tracking after chart lost capture');
dispatchWindow('pointerup', 7, { x: 20, y: 149, target: { id: 'outside-panel', tagName: 'DIV' } });
assert.equal(state.draft.ma_segments.length, 1, 'window pointerup commits once after capture loss');
assert.equal(state.draft.ma_segments[0].semantic_role, 'trend_context', 'the stroke keeps the role chosen at pointerdown');
assert.equal(elements.directionField.value, 'long', 'the first rising trend-line stroke roughly selects long');
assert.equal(state.draft.firstTrendStrokeCommitted, true, 'a successful trend stroke consumes the one-time opportunity');
assert.equal(state.draft.directionManuallySelected, false, 'automatic direction selection does not mark a manual choice');
const storedPayload = ui.serializePayload();
assert.equal(Object.hasOwn(storedPayload, 'directionManuallySelected'), false, 'manual-selection state is not persisted');
assert.equal(Object.hasOwn(storedPayload, 'firstTrendStrokeCommitted'), false, 'the one-time flag is not persisted');
assert.equal(state.mode, 'ma-brush', 'the brush remains active after a successful commit');
dispatchChart('lostpointercapture', 7);
assert.equal(state.draft.ma_segments.length, 1, 'a late lost capture after pointerup cannot remove the committed segment');

state.maBrushRole = 'pullback_end_evidence';
dispatchChart('pointerdown', 9, { x: 10, y: 150 });
dispatchChart('lostpointercapture', 9);
assert.equal(state.maBrushDrag?.id, 9, 'lost capture alone does not submit or discard a second stroke');
dispatchWindow('pointercancel', 9);
assert.equal(state.maBrushDrag, null, 'matching window pointercancel cancels the active preview');
assert.equal(state.draft.ma_segments.length, 1, 'lost capture followed by pointercancel does not submit a segment');
assert.match(elements.toast.textContent, /本次高亮已取消，请重新划线/,
  'a matching cancellation explains that only the in-progress highlight was cancelled');

dispatchChart('pointerdown', 8, { x: 10, y: 150 });
dispatchChart('lostpointercapture', 8);
dispatchWindow('pointerup', 8, { x: 20, y: 149, target: { id: 'outside-panel', tagName: 'DIV' } });
assert.equal(state.draft.ma_segments.length, 2, 'a second lost-capture stroke commits only on matching pointerup');
assert.equal(state.draft.ma_segments[1].semantic_role, 'pullback_end_evidence', 'S-line role survives the capture-loss path');

// Normal pointerup also commits once; a later lost-capture event is informational only.
state.maBrushRole = 'unclassified';
dispatchChart('pointerdown', 10, { x: 10, y: 150 });
dispatchWindow('pointerup', 10, { x: 20, y: 149 });
assert.equal(state.draft.ma_segments.length, 3, 'normal window pointerup commits the stroke');
dispatchChart('lostpointercapture', 10);
assert.equal(state.draft.ma_segments.length, 3, 'late lost capture after normal pointerup does not duplicate or delete the segment');

dispatchChart('pointerdown', 12, { x: 10, y: 150, isPrimary: false });
assert.equal(state.maBrushDrag, null, 'non-primary pointers cannot start a brush gesture');

// A second pointer cannot replace the active stroke or commit it.
dispatchChart('pointerdown', 40, { x: 10, y: 150 });
dispatchChart('pointerdown', 41, { x: 20, y: 149 });
assert.equal(state.maBrushDrag?.id, 40, 'a new pointer cannot overwrite an active brush drag');
dispatchWindow('pointerup', 41, { x: 20, y: 149 });
assert.equal(state.maBrushDrag?.id, 40, 'an unrelated pointerup cannot finish the active brush drag');
dispatchWindow('pointercancel', 40);
assert.equal(state.draft.ma_segments.length, 3, 'the owning pointercancel leaves committed segments unchanged');

// Replacing the editor while a stroke is active cancels it instead of writing into the new draft.
dispatchChart('pointerdown', 50, { x: 10, y: 150 });
state.draft = ui.emptyDraft();
dispatchWindow('pointerup', 50, { x: 20, y: 149 });
assert.equal(state.draft.ma_segments.length, 0, 'a stale stroke cannot write into a replacement draft');
assert.equal(state.maBrushDrag, null, 'context change clears the stale gesture');
dispatchChart('pointerdown', 51, { x: 10, y: 150 });
state.draft = ui.emptyDraft();
dispatchWindow('pointercancel', 51);
assert.equal(state.maBrushDrag, null, 'a matching pointercancel clears stale drag state after the editor changes');

// Pointer capture is requested once, but its failure does not block window-capture completion.
const originalSetPointerCapture = elements.chart.setPointerCapture;
let captureAttempts = 0;
elements.chart.setPointerCapture = () => { captureAttempts++; throw new Error('capture unavailable'); };
state.maBrushRole = 'trend_context';
dispatchChart('pointerdown', 52, { x: 10, y: 150 });
assert.equal(state.maBrushDrag?.id, 52, 'a failed capture request keeps the brush preview active');
dispatchWindow('pointerup', 52, { x: 20, y: 149, target: { id: 'outside-panel', tagName: 'DIV' } });
elements.chart.setPointerCapture = originalSetPointerCapture;
assert.equal(captureAttempts, 1, 'the brush makes one best-effort capture request per stroke');
assert.equal(state.maBrushDrag, null, 'window pointerup clears the preview when capture was unavailable');
assert.equal(state.draft.ma_segments.length, 1, 'window pointerup commits after a failed capture request');
assert.equal(state.draft.ma_segments[0].semantic_role, 'trend_context', 'capture failure preserves the selected role');

// Escape only leaves the tool (ZPJ 2026-11-15): the MA preview is cancelled, drawn strokes and the edit context stay.
state.draft.ma_segments.push({ id: 'escape-clear-saved', period: 20, start_time: 1, end_time: 2 });
const strokesBeforeEscape = state.draft.ma_segments.length;
state.editingId = 'escape-clear-edit'; state.editingSampleRevision = 4;
state.savedEditingContext = { strategyId: state.strategy.id, sampleId: 'escape-clear-edit', datasetId: state.datasetId, revision: 4 };
dispatchChart('pointerdown', 60, { x: 10, y: 150 });
dispatchWindow('keydown', 0, { key: 'Escape', target: context.window });
assert.equal(state.maBrushDrag, null, 'Escape cancels the private MA pointer gesture');
assert.equal(state.mode, null, 'Escape exits the drawing tool');
assert.equal(state.draft.ma_segments.length, strokesBeforeEscape, 'Escape keeps the strokes already drawn');
assert.equal(state.editingId, 'escape-clear-edit', 'Escape keeps the local editing identity');
assert.equal(state.savedEditingContext?.sampleId, 'escape-clear-edit', 'Escape keeps the saved-edit context');
dispatchWindow('pointerup', 60, { x: 20, y: 149, target: context.window });
assert.equal(state.draft.ma_segments.length, strokesBeforeEscape, 'late MA pointerup cannot add the cancelled stroke after Escape');
state.draft.ma_segments = []; state.editingId = null; state.editingSampleRevision = null; state.savedEditingContext = null;
assert.equal(ui.setMode('ma-brush'), true);
// Recreate a separate draft before checking the independent blur cancellation path.
state.draft.ma_segments.push({ id: 'blur-preserved', period: 20, start_time: 1, end_time: 2 });
dispatchChart('pointerdown', 61, { x: 10, y: 150 });
dispatchWindow('blur', 0, { target: context.window });
assert.equal(state.maBrushDrag, null, 'window blur cancels an active preview');
assert.equal(state.draft.ma_segments.length, 1, 'window blur cancels only its preview');

// Direction selection uses only the normalized segment endpoints and preserves draft-local state.
const inferDirection = (segment, values, { editingId = null, reviewCaptureSession = null, manual = false } = {}) => {
  state.draft = ui.emptyDraft(); state.editingId = editingId; state.reviewCaptureSession = reviewCaptureSession;
  state.maCache.set(segment.period, new Map(values)); elements.directionField.value = 'long';
  if (manual) ui.markDirectionManual();
  return ui.inferDirectionFromFirstTrendStroke(segment);
};
const directionSegment = (start_time, end_time, semantic_role = 'trend_context') => ({ period: 5, start_time, end_time, semantic_role });
assert.equal(inferDirection(directionSegment(10, 20), [[10, 53], [20, 50], [30, 99]]), 'short',
  'a falling segment selects short and a later MA value cannot affect the comparison');
assert.equal(inferDirection(directionSegment(10, 20), [[10, 50], [20, 50]]), null,
  'a flat segment consumes the attempt without changing the current direction');
assert.equal(state.draft.firstTrendStrokeCommitted, true, 'flat trend segments still consume the first-trend opportunity');
assert.equal(elements.directionField.value, 'long');
assert.equal(inferDirection(directionSegment(10, 10), [[10, 50]]), null,
  'a one-point trend segment does not infer a direction');
assert.equal(state.draft.firstTrendStrokeCommitted, true, 'a one-point trend segment consumes the opportunity');
state.draft = ui.emptyDraft(); state.editingId = null; state.reviewCaptureSession = null;
assert.equal(ui.inferDirectionFromFirstTrendStroke(directionSegment(10, 20, 'pullback_end_evidence')), null,
  'an S-line stroke does not consume the trend-line opportunity');
assert.equal(state.draft.firstTrendStrokeCommitted, false);
assert.equal(ui.inferDirectionFromFirstTrendStroke(directionSegment(10, 20, 'unclassified')), null,
  'an unclassified stroke does not consume the trend-line opportunity');
assert.equal(state.draft.firstTrendStrokeCommitted, false);
assert.equal(inferDirection(directionSegment(10, 20), [[10, 50], [20, 51]], { manual: true }), null,
  'a manual direction choice takes priority over the first trend line');
assert.equal(state.draft.firstTrendStrokeCommitted, true, 'the successful first trend line is consumed after a manual choice');
assert.equal(state.draft.directionManuallySelected, true);
state.draft = ui.emptyDraft(); state.editingId = 'loaded-sample'; state.reviewCaptureSession = null;
assert.equal(ui.inferDirectionFromFirstTrendStroke(directionSegment(10, 20)), null,
  'editing an existing sample blocks automatic direction selection');
assert.equal(state.draft.firstTrendStrokeCommitted, false, 'editing a stored sample does not consume the new-draft opportunity');
state.editingId = null; state.reviewCaptureSession = { captureMode: true };
assert.equal(ui.inferDirectionFromFirstTrendStroke(directionSegment(10, 20)), null,
  'matching review capture blocks automatic direction selection');
assert.equal(state.draft.firstTrendStrokeCommitted, false);
state.reviewCaptureSession = null; state.draft = ui.emptyDraft(); elements.directionField.value = 'long'; state.dirty = false; elements.toast.textContent = '';
assert.equal(ui.handleDirectionShortcut({ key: 'w', repeat: false, isComposing: false, keyCode: 87, ctrlKey: false, altKey: false, metaKey: false, shiftKey: false, defaultPrevented: false, preventDefault() {} }), true,
  'W selection of the current direction is accepted');
assert.equal(state.draft.directionManuallySelected, true, 'same-value manual selection protects the draft from inference');
assert.equal(state.dirty, false, 'same-value W/E selection does not make the draft dirty');
assert.match(elements.toast.textContent, /手动选择多头方向/, 'same-value W/E selection explains that the choice is manual');
state.draft = ui.emptyDraft(); state.draft.add_position_points = [{ id: 'p', time: 10 }];
state.draft.add_position_stop_losses = [{ point_id: 'p', source: 'auto', price: 9, price_source: 'low' }];
state.bars = [{ time: 10, low: 8, high: 12, is_complete: true }]; elements.directionField.value = 'short'; state.dirty = false;
ui.applyManualDirectionChange();
assert.equal(state.draft.directionManuallySelected, true, 'a dropdown direction change marks a manual selection');
assert.equal(state.draft.add_position_stop_losses[0].price, 12, 'manual direction changes retain automatic-stop side effects');
assert.equal(state.dirty, true, 'a changed dropdown selection keeps the existing dirty behavior');

const lifecycleLogs = debugLogs.map(([message]) => JSON.parse(message.slice('[MA brush] '.length)));
assert.ok(lifecycleLogs.some(event => event.phase === 'start'), 'debug lifecycle includes a gesture start');
assert.ok(lifecycleLogs.some(event => event.phase === 'cancel' && event.reason === 'pointercancel'),
  'debug lifecycle records pointer cancellation reasons');
assert.ok(lifecycleLogs.some(event => event.phase === 'cancel' && event.reason === 'context-change' && event.pointerId === 51),
  'a matching pointercancel clears a stroke after its editor context changes');
assert.ok(lifecycleLogs.some(event => event.phase === 'capture-request-failed' && event.pointerId === 52),
  'debug lifecycle records a failed best-effort capture request');
assert.ok(lifecycleLogs.some(event => event.phase === 'commit' && event.segmentId),
  'debug lifecycle records the committed segment identity and draft count');
assert.ok(lifecycleLogs.some(event => event.phase === 'capture-lost' && event.pointerType === 'mouse' && event.target === 'chart'),
  'debug lifecycle records capture loss and its pointer target');
assert.ok(lifecycleLogs.some(event => event.phase === 'up' && event.buttons === 0 && event.target === 'outside-panel'),
  'debug lifecycle records release details outside the chart');
assert.ok(lifecycleLogs.every(event => !('price' in event) && !('value' in event) && !('bars' in event) && !('note' in event)),
  'debug lifecycle excludes bar prices, notes, and bar arrays');
assert.equal(ui.setMode('context'), true);
dispatchChart('pointerdown', 11, { x: 20, y: 150 });
assert.ok(state.mode === 'context', 'a generic annotation tool starts normally');
dispatchChart('pointercancel', 99);
assert.equal(state.mode, 'context', 'an unrelated pointercancel cannot cancel another tool drag');
dispatchChart('pointercancel', 11);
assert.equal(state.mode, null, 'the owning pointercancel still cancels a generic annotation drag');

console.log('MA brush tests passed');
