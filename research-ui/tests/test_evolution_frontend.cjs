const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('research-ui/static/app.js', 'utf8');
const markup = fs.readFileSync('research-ui/static/index.html', 'utf8');
const start = source.indexOf('(() => {');
const exportEnd = source.indexOf('window.ResearchUI=', start);
const bootstrapStart = source.indexOf('loadCollapsedGroups();renderLegend();', exportEnd);
assert.ok(start >= 0 && exportEnd > start && bootstrapStart > exportEnd, 'frontend pure API exists');
const harness = source.slice(start, bootstrapStart) + '\n})();';
const context = { window: {}, document: { getElementById() { return null; } }, console, setTimeout, clearTimeout };
vm.runInNewContext(harness, context);
const ui = context.window.ResearchUI;

const resetDraft = ui.emptyEvolutionEditorState();
assert.equal(resetDraft.evolutionRelationDraft.id, null, 'a fresh editor has no previous selected relation');
assert.equal(resetDraft.evolutionRelationDraft.note, '', 'a fresh editor has no stale relation note');
assert.equal(resetDraft.evolutionRelationDirty, false);

const overall = { start_time: 100, end_time: 900, low: 10, high: 100 };
const evolution = {
  title: '回调后的再次启动', narrative: '总体观察', overall_range: { ...overall },
  stages: [
    { id: 'A', name: '先行上涨', box: { start_time: 500, end_time: 700, low: 30, high: 80 }, note: 'A' },
    { id: 'B', name: '早期回调', box: { start_time: 200, end_time: 400, low: 20, high: 50 }, note: 'B' },
  ], relations: [],
};
assert.equal(ui.evolutionCanSave(evolution), true, 'complete case can be saved even when explanation order differs from time order');
assert.equal(ui.evolutionBoxInside({ start_time: 200, end_time: 300, low: 15, high: 90 }, overall), true, 'stage may overlap other stages while staying inside overall range');

const originalStageBox = evolution.stages[0].box;
const outside = ui.applyEvolutionBox(evolution, { start_time: 50, end_time: 80, low: 20, high: 40 }, 'A');
assert.deepEqual(JSON.parse(JSON.stringify(outside)), { ok: false, reason: 'outside_overall' });
assert.equal(evolution.stages[0].box, originalStageBox, 'rejected redraw keeps the prior stage geometry');
const shrink = ui.applyEvolutionBox(evolution, { start_time: 100, end_time: 450, low: 10, high: 100 });
assert.deepEqual(JSON.parse(JSON.stringify(shrink)), { ok: false, reason: 'would_exclude_stage' });
assert.deepEqual(JSON.parse(JSON.stringify(evolution.overall_range)), overall, 'rejected overall redraw keeps the prior range');
assert.equal(ui.applyEvolutionBox(evolution, { start_time: 100, end_time: 950, low: 10, high: 100 }, 'A').reason, 'outside_overall');

let nextId = 0;
const idFactory = () => `R${++nextId}`;
const created = ui.upsertEvolutionRelation(evolution, { from_stage_id: 'A', to_stage_id: 'B', note: '先涨后回调' }, idFactory);
assert.equal(created.id, 'R1');
const updated = ui.upsertEvolutionRelation(evolution, { id: 'R1', from_stage_id: 'B', to_stage_id: 'A', note: '回调后再启动' }, idFactory);
assert.equal(updated.id, 'R1', 'editing a relation preserves its stable ID');
assert.equal(evolution.relations.length, 1, 'editing updates the existing relation instead of appending a duplicate');
assert.equal(updated.from_stage_id, 'B');
assert.equal(ui.upsertEvolutionRelation(evolution, { from_stage_id: 'A', to_stage_id: 'A', note: 'invalid self-link' }, idFactory), null);
assert.equal(ui.upsertEvolutionRelation(evolution, { from_stage_id: 'A', to_stage_id: 'missing', note: 'missing stage' }, idFactory), null);
const extra = ui.upsertEvolutionRelation(evolution, { from_stage_id: 'A', to_stage_id: 'B', note: 'second relation' }, idFactory);
assert.equal(extra.id, 'R2');
assert.equal(ui.removeEvolutionStage(evolution, 'A'), 2, 'deleting a stage reports its cascade count');
assert.deepEqual(JSON.parse(JSON.stringify(evolution.stages.map(x => x.id))), ['B']);
assert.equal(evolution.relations.length, 0, 'deleting a stage cascades its relation records');
assert.equal(ui.removeEvolutionStage(evolution, 'missing'), 0);

const ordered = [
  { id: 'first', box: { start_time: 500 } },
  { id: 'second', box: { start_time: 100 } },
  { id: 'third', box: { start_time: 300 } },
];
assert.equal(ui.reorderEvolutionStage(ordered, 'first', -1), false, 'the first stage cannot move upward');
assert.equal(ui.reorderEvolutionStage(ordered, 'second', 1), true);
assert.deepEqual(ordered.map(x => x.id), ['first', 'third', 'second'], 'stage order is array order, independent of timestamps');
assert.equal(ui.reorderEvolutionStage(ordered, 'third', -1), true);
assert.deepEqual(ordered.map(x => x.id), ['third', 'first', 'second']);

assert.equal(ui.evolutionCanSave({ ...evolution, title: '  ' }), false, 'case title is required');
assert.equal(ui.hasResearchBatch({ latest_batch_id: 'B-1' }), true, 'research batch status uses the strategy latest batch ID');
assert.equal(ui.hasResearchBatch({ markdown_path: 'a.md' }), false, 'a legacy markdown path without a latest batch is not treated as a generated batch');
assert.equal(ui.evolutionCanSave({ ...evolution, stages: [{ id: 'blank', name: ' ', box: overall }] }), false, 'all persisted stages need a name');
assert.equal(ui.evolutionCanSave({ ...evolution, stages: [{ id: 'unboxed', name: 'named', box: null }] }), false, 'all persisted stages need an in-range box');
const payload = ui.serializeEvolutionPayload(evolution, { contract_id: 'C', timeframe: '1h', dataset_id: 'D', ma_config: [{ period: 2 }] });
assert.equal(payload.schema_version, 3);
assert.equal(payload.purpose, 'evolution');
assert.deepEqual(JSON.parse(JSON.stringify(payload.stages.map(x => x.id))), ['B']);
for (const forbidden of ['direction', 'category', 'entry_time', 'exit_time', 'entry_ma', 'exit_ma']) assert.equal(Object.hasOwn(payload, forbidden), false, `${forbidden} is omitted from evolution cases`);
assert.equal(payload.contract_id, 'C');
assert.equal(payload.dataset_id, 'D');
const feedbackNotes = ui.buildEvolutionFeedbackNotes(
  { stages: [{ id: 'pullback', name: '回调' }, { id: 'restart', name: '启动' }] },
  { legacy: 'preserved' },
  { overall_range: '总体依据', 'stage:pullback': '回调边界', 'stage:restart': '启动条件' },
);
assert.deepEqual(JSON.parse(JSON.stringify(feedbackNotes)), {
  legacy: 'preserved', overall_range: '总体依据', 'stage:pullback': '回调边界', 'stage:restart': '启动条件',
}, 'evolution feedback persists overall and per-stage notes under the backend contract keys');

assert.match(markup, /<option value="evolution">行情演变<\/option>/, 'evolution is a first-class research purpose');
assert.match(markup, /id="evolutionRuleNotice"[^>]*hidden/, 'the UI explicitly explains that an evolution case does not automatically create an importable rule');
assert.match(markup, /id="evolutionFeedbackNotes"/, 'evolution match review has a dedicated dynamic stage-note area');
assert.doesNotMatch(source, /\$\('ruleMatchTab'\)\.hidden=true/, 'evolution strategies retain access to rule matching');
assert.match(source, /api\/rule-template'\+\(isEvolutionRuleResearch\(\)\?'\?purpose=evolution'/, 'evolution import requests its own versioned schema template');
assert.match(source, /matchList'\)\.addEventListener\('click',[\s\S]*?showScanMatch\(row\.dataset\.matchId\)/, 'selecting a match row opens its frozen evidence');
assert.match(source, /encodeURIComponent\(mid\)\+'\/feedback'/, 'human review still saves through the scan feedback endpoint');
assert.match(source, /data-evolution-feedback-key/, 'evolution feedback input keys align with the overall and stage IDs');
assert.match(markup, /id="newEvolutionRelation"[\s\S]*id="saveEvolutionRelation"/, 'relationship editing has separate new and save actions');
assert.match(source, /document\.activeElement!==\$\('evolutionRelationNote'\)/, 'rerender preserves an active relationship note input');
assert.match(source, /evolutionRelationFrom'\)\.addEventListener\('change'/, 'relationship source selection updates its draft');
assert.match(source, /evolutionRelationTo'\)\.addEventListener\('change'/, 'relationship target selection updates its draft');
assert.match(source, /state\.selectedEvolutionStageId=String\(key\)\.slice\(6\)/, 'selecting a chart stage synchronizes the active stage editor');
assert.match(source, /Object\.assign\(state,emptyEvolutionEditorState\(\)\)/, 'case save and theme switches clear relation editor state');
assert.ok(source.includes('async function selectTimeframe(v,opts={}){if(state.feedbackSaveInFlight||state.loadingMatchId||state.feedbackDirty)'), 'timeframe changes are guarded during feedback save or edits');
assert.ok(source.includes('if(state.sampleSaveInFlight&&!opts.saveCompletion)'), 'timeframe changes retain the sample-save completion guard');
assert.ok(source.includes('if(state.loadingSampleId)'), 'timeframe changes retain the frozen-sample load guard');
const styles = fs.readFileSync('research-ui/static/styles.css', 'utf8');
assert.doesNotMatch(styles, /evolution-mode\s+#ruleMatchPanel\s*\{\s*display:\s*none/, 'evolution styling does not suppress rule matching');
assert.match(styles, /\.strategy-detail\s*\{[^}]*overflow:\s*auto/s, 'strategy detail remains scrollable at short viewports');
assert.match(styles, /\.sample-list\s*\{[^}]*min-height:\s*96px/s, 'case list cannot collapse to zero height');
assert.match(styles, /\.strategy-actions\s*\{[^}]*position:\s*relative/s, 'strategy footer stays in document flow instead of covering case actions');
assert.match(source, /function renderSamples\(\)\{[\s\S]*?categories=\{success:'符合预期',failure:'未符合预期',pending:'待判断'\}/, 'sample rows show the independent follow-up outcome');
assert.match(markup, /id="evolutionTools" class="evolution-tools"[^>]*hidden/, 'the established evolution editor remains in the interface');
assert.match(source, /const evolution=state\.strategy\?\.purpose==='evolution';\$\('evolutionTools'\)\.hidden=!evolution/, 'evolution editor is available only for evolution-purpose research');
assert.match(source, /const currentStatus=state\.researchMeta\?\.status\|\|\{\},hasCurrent=Boolean\(currentStatus\.has_study_note\|\|currentStatus\.has_validation_record\|\|currentStatus\.candidate_rule_present\)/, 'visible status comes from current research materials');
assert.match(source, /\/research\/refresh/, 'research material generation updates the fixed research entry');
assert.match(source, /paths\.current_research/, 'refresh reports the current research path');
assert.doesNotMatch(source, /\/batches['"]\s*,\s*\{method:'POST'/, 'refresh does not create a new research batch');
assert.match(source, /研究资料已按当前复核更新：/, 'scan review refresh reports the ongoing research update');

const renderSvg = { clientWidth: 1041, clientHeight: 300, innerHTML: '', setAttribute() {} };
const renderContext = {
  window: {},
  document: { getElementById(id) { return id === 'annotationLayer' ? renderSvg : null; } },
  console, setTimeout, clearTimeout,
};
vm.runInNewContext(source.slice(start, bootstrapStart) + '\nglobalThis.__renderState = state;\n})();', renderContext);
renderContext.__renderState.strategy = { purpose: 'evolution' };
renderContext.__renderState.evolution = {
  title: '价格边界外仍应可见', narrative: '',
  overall_range: { start_time: 100, end_time: 900, low: 129823, high: 160736 },
  stages: [{ id: 'stage-outside-price', name: '低点落在视口下方', note: '', box: { start_time: 200, end_time: 700, low: 129823, high: 160736 } }],
  relations: [],
};
renderContext.__renderState.chart = { timeScale: () => ({ timeToCoordinate: t => t }) };
renderContext.__renderState.candle = { priceToCoordinate: p => (164000 - p) / 100 };
renderContext.window.ResearchUI.drawAnnotations(false);
assert.match(renderSvg.innerHTML, /data-box-key="evolution:overall"/, 'real drawAnnotations renders an overall range with price coordinates outside the viewport');
assert.match(renderSvg.innerHTML, /data-box-key="stage:stage-outside-price"/, 'real drawAnnotations renders a stage with price coordinates outside the viewport');
assert.match(renderSvg.innerHTML, />1\. 低点落在视口下方</, 'stage label remains present while the box extends beyond the chart price range');

renderContext.__renderState.scanEvidence = {
  match: {
    schema: 'research.evolution-rule/v1', orientation: 'down', confirmation_time: 500,
    overall_range: { start_time: 100, end_time: 900, low: 129823, high: 160736 },
    stages: [
      { id: 'pullback', name: '回调', box: { start_time: 200, end_time: 450, low: 130000, high: 150000 } },
      { id: 'restart', name: '再次启动', box: { start_time: 451, end_time: 700, low: 135000, high: 160000 } },
    ],
  },
};
renderContext.__renderState.bars = [{ time: 500, close: 145000 }];
renderContext.window.ResearchUI.drawAnnotations(false);
assert.match(renderSvg.innerHTML, /data-box-key="scan_evolution_overall"/, 'evolution scan evidence renders its overall range');
assert.match(renderSvg.innerHTML, /data-box-key="scan_evolution_stage:pullback"/, 'evolution scan evidence renders stage boxes with stable IDs');
assert.match(renderSvg.innerHTML, /data-box-key="scan_evolution_stage:restart"/, 'all matched stages are visible over frozen evidence');
assert.match(renderSvg.innerHTML, /最早确认 · 向下/, 'the confirmation marker identifies the mirrored orientation');

console.log('evolution frontend behavior tests passed');



// New evolution annotations are optional additions, and do not change legacy cases.
const fiveTools = ['evolutionTrendBrushBtn','evolutionEntryBrushBtn','evolutionExitBrushBtn','evolutionEntryCandlesBtn','evolutionExitCandlesBtn'];
for (const id of fiveTools) assert.match(markup, new RegExp('id="'+id+'"'), `${id} is present`);
const allFive = { title:'', stages:[], relations:[], ma_segments: [
  {id:'trend',period:5,start_time:100,end_time:200,semantic_role:'evolution_trend_ma',note:'trend'},
  {id:'entry',period:10,start_time:100,end_time:200,semantic_role:'evolution_entry_ma',note:''},
  {id:'exit',period:20,start_time:100,end_time:200,semantic_role:'evolution_exit_ma',note:''},
], entry_candles:{start_time:100,end_time:200,low:9,high:12},exit_candles:{start_time:200,end_time:300,low:10,high:13}, evolution_direction:'short', evolution_direction_source:'manual' };
assert.equal(ui.evolutionCanSave(allFive),true,'annotation-only case does not require a legacy stage');
const normalizedNew=ui.normalizeEvolution(allFive), newPayload=ui.serializeEvolutionPayload(normalizedNew);
assert.deepEqual(JSON.parse(JSON.stringify(newPayload.ma_segments.map(x=>x.semantic_role))),['evolution_trend_ma','evolution_entry_ma','evolution_exit_ma']);
assert.equal(newPayload.entry_candles.start_time,100);assert.equal(newPayload.exit_candles.end_time,300);
assert.equal(newPayload.evolution_direction,'short');assert.equal(newPayload.evolution_direction_source,'manual');
for(const key of ['direction','entry_time','exit_time','entry_price','exit_price'])assert.equal(Object.hasOwn(newPayload,key),false);
const restored=ui.sampleToDraft(newPayload);assert.equal(restored.ma_segments.length,3);assert.equal(restored.entry_candles.start_time,100);assert.equal(restored.exit_candles.end_time,300);
const legacyNormalized=ui.normalizeEvolution({title:'old',overall_range:overall,stages:[],relations:[]});
for(const key of ['ma_segments','entry_candles','exit_candles','evolution_direction','evolution_direction_source'])assert.equal(Object.hasOwn(legacyNormalized,key),false,'legacy case does not gain empty new fields');
const rows=[{time:100,open:10,close:11,is_complete:true},{time:200,open:11,close:10,is_complete:true},{time:300,open:10,close:9,is_complete:true}];
const cache=new Map([[5,new Map([[100,3],[200,5]])]]);
const infer=(d)=>JSON.parse(JSON.stringify(ui.evolutionDirectionSuggestion(d,rows,cache)));
assert.deepEqual(infer(restored),{direction:'long',source:'auto_trend_ma'},'trend takes priority');
assert.deepEqual(infer({...restored,ma_segments:restored.ma_segments.slice(1)}),{direction:'short',source:'auto_entry_candles'},'entry and exit MA roles do not infer direction');
assert.deepEqual(infer({ma_segments:[],exit_candles:{start_time:100,end_time:100,low:9,high:12}}),{direction:'short',source:'auto_exit_candles'},'single exit candle is inverted');
assert.deepEqual(infer({ma_segments:[],exit_candles:{start_time:100,end_time:200,low:9,high:12}}),{direction:null,source:null},'equal exit candle counts are unknown');
assert.deepEqual(infer({ma_segments:[],exit_candles:{start_time:100,end_time:300,low:9,high:12}}),{direction:'short',source:'auto_exit_candles'},'multiple exit candles use majority');
renderContext.__renderState.draft=renderContext.window.ResearchUI.sampleToDraft(allFive);
renderContext.__renderState.evolution=renderContext.window.ResearchUI.normalizeEvolution(allFive);
renderContext.__renderState.scanEvidence=null;
renderContext.__renderState.bars=rows;
renderContext.window.ResearchUI.drawAnnotations(false);
assert.match(renderSvg.innerHTML,/data-box-key="entry_candles"/);assert.match(renderSvg.innerHTML,/data-box-key="exit_candles"/);
renderContext.__renderState.maCache=new Map([[5,new Map([[100,3],[200,5]])]]);
renderContext.__renderState.evolution.evolution_direction='short';renderContext.__renderState.evolution.evolution_direction_source='manual';
renderContext.window.ResearchUI.syncEvolutionAnnotations();
assert.equal(renderContext.__renderState.evolution.evolution_direction,'short','manual direction is protected from inference');
renderContext.__renderState.editingId='S-1';renderContext.__renderState.evolution.evolution_direction='short';renderContext.__renderState.evolution.evolution_direction_source='auto_entry_candles';
renderContext.window.ResearchUI.syncEvolutionAnnotations();
assert.equal(renderContext.__renderState.evolution.evolution_direction,'short','saved direction survives editing and reopening');
console.log('five-tool evolution tests passed');

// PATCH merges fields with the persisted case: deletions must be explicit.
const savedFive=ui.serializeEvolutionPayload(allFive,{title:'已存案例'});
const editedFive=ui.rememberEvolutionOriginalFields(ui.normalizeEvolution(savedFive),savedFive);
const editDraft=ui.sampleToDraft(savedFive);
editDraft.ma_segments=[];editDraft.entry_candles=null;
editedFive.ma_segments=editDraft.ma_segments;editedFive.entry_candles=editDraft.entry_candles;
editedFive.evolution_direction=null;editedFive.evolution_direction_source='manual';
const clearedPatch=ui.serializeEvolutionPayload(editedFive);
assert.deepEqual(JSON.parse(JSON.stringify(clearedPatch.ma_segments)),[],'clearing all MA segments sends an explicit empty list');
assert.equal(clearedPatch.entry_candles,null,'clearing an existing candle box sends explicit null');
assert.equal(clearedPatch.evolution_direction,null,'manually unknown direction clears the previously saved direction');
assert.equal(clearedPatch.evolution_direction_source,'manual','manual unknown remains protected from inference');
assert.ok(clearedPatch.exit_candles,'the remaining exit candle box is retained');
const mergedAfterPatch={...savedFive,...JSON.parse(JSON.stringify(clearedPatch))};
const frozenReload=ui.sampleToDraft(mergedAfterPatch);
assert.equal(frozenReload.ma_segments.length,0);assert.equal(frozenReload.entry_candles,null);
assert.ok(frozenReload.exit_candles);assert.equal(mergedAfterPatch.evolution_direction,null);
assert.equal(mergedAfterPatch.evolution_direction_source,'manual');
const untouchedLegacy=ui.rememberEvolutionOriginalFields(ui.normalizeEvolution({title:'旧案例',overall_range:overall,stages:[],relations:[]}),{title:'旧案例',overall_range:overall,stages:[],relations:[]});
const legacyPatch=ui.serializeEvolutionPayload(untouchedLegacy);
for(const key of ['ma_segments','entry_candles','exit_candles','evolution_direction','evolution_direction_source'])assert.equal(Object.hasOwn(legacyPatch,key),false,'editing legacy case does not introduce absent fields');
const newlySaved={...savedFive,ma_segments:[savedFive.ma_segments[0]]};
const legacyEditor=ui.rememberEvolutionOriginalFields(ui.normalizeEvolution(legacyPatch),legacyPatch);
ui.rememberEvolutionOriginalFields(legacyEditor,newlySaved);
legacyEditor.ma_segments=[];
assert.deepEqual(JSON.parse(JSON.stringify(ui.serializeEvolutionPayload(legacyEditor).ma_segments)),[],'later saves track newly persisted fields too');
const directionField={value:'unknown',disabled:false};
const manualContext={window:{},document:{getElementById(id){return id==='directionField'?directionField:null;}},console,setTimeout,clearTimeout};
vm.runInNewContext(source.slice(start,bootstrapStart)+'\nglobalThis.__manualState=state;\n})();',manualContext);
manualContext.__manualState.strategy={purpose:'evolution'};manualContext.__manualState.draft=manualContext.window.ResearchUI.sampleToDraft(allFive);
manualContext.__manualState.evolution=manualContext.window.ResearchUI.normalizeEvolution(allFive);
manualContext.__manualState.bars=rows;manualContext.__manualState.maCache=cache;
manualContext.window.ResearchUI.markDirectionManual();manualContext.window.ResearchUI.syncEvolutionAnnotations();
assert.equal(manualContext.__manualState.evolution.evolution_direction,null);
assert.equal(manualContext.__manualState.evolution.evolution_direction_source,'manual','manual unknown is not replaced by the trend suggestion');
console.log('evolution explicit clear and manual unknown tests passed');

const focusBars=Array.from({length:900},(_,i)=>({time:i+1}));
const ordinaryFocus={context:{start_time:101,end_time:200,low:1,high:2},entry_candles:{start_time:800,end_time:805,low:1,high:2}};
const ordinaryRange=ui.sampleFocusRange(ordinaryFocus,focusBars,'entry');
assert.deepEqual(JSON.parse(JSON.stringify(ordinaryRange)),{from:101,to:200},'ordinary context still takes precedence over distant candle annotations');
const mixedEvolution={overall_range:{start_time:101,end_time:200,low:1,high:2},entry_candles:{start_time:800,end_time:805,low:1,high:2}};
const mixedRange=ui.sampleFocusRange(mixedEvolution,focusBars,'evolution');
assert.ok(mixedRange.from<=101&&mixedRange.to>=805,'evolution includes both legacy and new annotation anchors');
// "+ Add stage" in an evolution case (ZPJ 2026-11-15, STR-V2-0015/S-0400): the boxes and the drag preview are drawn and
// selectable there too, and a case whose last stage was removed sends an empty list (the server merges updates).
assert.match(source, /box\(state\.draft\.exit_candles,'exit_candles','exit-candles-box','离场K线'\)\+\(state\.draft\.process_stages\|\|\[\]\)\.map\(\(x,i\)=>box\(x\.box,'process:'/, 'evolution branch draws Add-stage boxes');
assert.match(source, /'evolution-overall','evolution-stage','entry-candles','exit-candles','process-stage'\]\.includes\(state\.mode\)/, 'and the drag preview');
assert.match(source, /'entry_candles','exit_candles',\.\.\.\(state\.draft\.process_stages\|\|\[\]\)\.map\(x=>'process:'\+x\.id\)\]/, 'evolution stage boxes are selectable');
assert.match(source, /rmp\.process_stages\.length\|\|editingSampleHadProcessStages\(\)\?\{process_stages:rmp\.process_stages\}/, 'removing the last stage is saved');
// "+ Add stage" box (ZPJ 2026-11-15, revised 2026-11-16): x = time * 10 px in this fake chart. The box always spans the
// highest high .. lowest low of its bars; next to another stage it starts on the bar after / ends on the bar before.
{
  const fnSrc = source.match(/function snapProcessStageBox\(b,skipId\)\{.*?\n/s)[0];
  const bars = [[20, 50, 30], [21, 58, 33], [22, 55, 31], [23, 60, 35], [24, 70, 40], [25, 66, 44], [26, 61, 45], [27, 63, 46], [28, 64, 47]].map(([time, high, low]) => ({ time, high, low }));
  const st = { chart: { timeScale: () => ({ timeToCoordinate: t => t * 10 }) }, bars,
    draft: { process_stages: [{ id: 'one', box: { start_time: 10, end_time: 20, low: 0, high: 100 } }, { id: 'me', box: null }] } };
  const validBox = b => Boolean(b && b.start_time != null && b.end_time != null && b.low != null && b.high != null);
  const snap = new Function('state', 'validBox', fnSrc + 'return snapProcessStageBox;')(st, validBox);
  assert.deepEqual(snap({ start_time: 20, end_time: 22, low: 28, high: 62 }, 'me'), { start_time: 21, end_time: 22, low: 31, high: 58 },
    'started on Stage 1\'s last bar -> starts on the bar after it (one shared boundary, no shared bar); top / bottom = highest high / lowest low inside');
  assert.deepEqual(snap({ start_time: 24, end_time: 25, low: 0, high: 1 }, 'me'), { start_time: 24, end_time: 25, low: 40, high: 70 },
    'far from other stages: times stay, prices always wrap the bars');
  assert.deepEqual(snap({ start_time: 1, end_time: 2, low: 5, high: 9 }, 'me'), { start_time: 1, end_time: 2, low: 5, high: 9 }, 'no bars inside: left as dragged');
  assert.deepEqual(snap({ start_time: 9, end_time: 21, low: 0, high: 100 }, 'one'), { start_time: 9, end_time: 21, low: 30, high: 58 }, 'a stage does not snap to itself');
  st.draft.process_stages = [{ id: 'late', box: { start_time: 27, end_time: 28, low: 0, high: 1 } }, { id: 'me', box: null }];
  assert.deepEqual(snap({ start_time: 21, end_time: 27, low: 0, high: 1 }, 'me'), { start_time: 21, end_time: 26, low: 31, high: 70 },
    'ended on the next stage\'s first bar -> ends on the bar before it');
}
assert.match(source, /const stageBox=key\.startsWith\('process:'\)\|\|key\.startsWith\('scan_process_stage:'\)\|\|\(key==='preview'&&state\.mode==='process-stage'\),geometry=stageBox\|\|/, 'stage boxes are drawn from gap to gap between bars, like the K-line boxes');
// NiceTrend「正在画 … ✓ 画完了」chip (ZPJ 2026-11-16): only while a tool is on in a 行情演变 study; done = exitCurrentTool (keeps the draft).
{
  const grab = name => source.match(new RegExp('(?:const|function) ' + name + '[=(].*?\\n', 's'))[0];
  const st = { mode: 'entry-candles', strategy: { purpose: 'evolution' }, maBrushRole: null };
  const f = new Function('state', grab('TOOL_CHIP_NAMES') + grab('TOOL_CHIP_BRUSH') + grab('activeToolChipText') + 'return activeToolChipText;')(st);
  assert.equal(f().name, '好K框'); assert.match(f().tip, /可以接着画下一个/);
  st.mode = 'exit-candles'; assert.equal(f().name, '危险K框');
  st.mode = 'process-stage'; assert.equal(f().name, 'Stage 框'); assert.doesNotMatch(f().tip, /接着画/);
  st.mode = 'ma-brush'; st.maBrushRole = 'evolution_entry_ma'; assert.equal(f().name, 'S线笔');
  st.mode = null; assert.equal(f(), null, 'no tool, no chip');
  st.mode = 'entry-candles'; st.strategy.purpose = 'entry'; assert.equal(f(), null, 'single studies keep their own save flow');
  assert.match(source, /renderBoxToolbar\(\);renderQuickDrawingTools\(\);renderActiveToolChip\(\);return true;\}/, 'setMode keeps the chip in step');
  assert.match(source, /if\(e\.target\.closest\?\.\('\[data-tool-done\]'\)\)\{e\.preventDefault\(\);e\.stopPropagation\(\);exitCurrentTool\(\);\}/, '✓ 画完了 = exit the tool, nothing cleared');
  assert.match(source, /好K框已画好（共 '\+\(1\+\(state\.draft\.extra_entry_candles\|\|\[\]\)\.length\)\+' 个）/, 'each box says it is kept and how many there are');
}
// ⌘Z also undoes boxes, points, Stage boxes, deletions and 「清空演变框线」 in a 行情演变 case (ZPJ 2026-11-16).
{
  const grab = name => source.match(new RegExp('(?:const|function) ' + name + '[=(].*?\\n', 's'))[0];
  const stack = [], toasts = [];
  const st = { strategy: { purpose: 'evolution' }, evolution: { overall_range: null, stages: [], relations: [] },
    draft: { entry_candles: { id: 'a', start_time: 1, end_time: 2 }, extra_entry_candles: [{ id: 'b', start_time: 5, end_time: 6 }], exit_candles: null, pullback_end_points: [{ id: 'p', time: 3 }], process_stages: [], ma_segments: [{ id: 'pen' }] } };
  const f = new Function('state', 'cloneDraftValue', 'pushMaSegmentUndo', 'hideBoxSelection', 'renderProcessStages', 'renderEvolutionTools', 'toast', 'syncFormFromDraft', 'isPostEntryEvolution',
    grab('UNDO_DRAFT_KEYS') + grab('candleStudyActive') + grab('pushDraftUndo') + grab('restoreDraftUndo') + 'return { pushDraftUndo, restoreDraftUndo };')(
    st, v => (v == null ? v : JSON.parse(JSON.stringify(v))), e => stack.push(e), () => {}, () => {}, () => {}, m => toasts.push(m), () => {}, () => st.strategy.id === 'STR-V2-0014');
  assert.equal(f.pushDraftUndo('清空演变框线'), true);
  st.draft.entry_candles = null; st.draft.extra_entry_candles = []; st.draft.pullback_end_points.push({ id: 'q', time: 9 });
  f.restoreDraftUndo(stack.pop());
  assert.deepEqual(st.draft.entry_candles, { id: 'a', start_time: 1, end_time: 2 });
  assert.deepEqual(st.draft.extra_entry_candles.map(b => b.id), ['b']);
  assert.deepEqual(st.draft.pullback_end_points.map(p => p.id), ['p'], 'everything stored comes back as it was');
  assert.deepEqual(st.draft.ma_segments, [{ id: 'pen' }], 'MA pens keep their own undo snapshots');
  assert.equal(toasts.at(-1), '已撤销：清空演变框线');
  st.strategy.purpose = 'entry';
  assert.equal(f.pushDraftUndo('x'), false, 'single studies keep their own undo rules');
  assert.equal(stack.length, 0);
  st.strategy = { id: 'STR-V2-0014', purpose: 'exit', research_object: 'ma' };
  st.draft.process_stages = [{ id: 'stage', box: { start_time: 1, end_time: 2 }, note: 'keep' }];
  assert.equal(f.pushDraftUndo('Stage 框'), true);
  st.draft.process_stages[0].box = null;
  f.restoreDraftUndo(stack.pop());
  assert.deepEqual(st.draft.process_stages[0].box, { start_time: 1, end_time: 2 });
  assert.equal(st.draft.process_stages[0].note, 'keep');
  assert.match(source, /clearBoxesBtn'\)\.hidden=candleStudyActive\(\)\|\|isPostEntryEvolution\(\)/);
  for (const hook of [/commitEntryCandleSelection\(selection\)\{if\(!selection\)\{[^}]*\}pushDraftUndo\('好K框'\);/, /commitExitCandleSelection\(selection\)\{if\(!selection\)\{[^}]*\}pushDraftUndo\('危险K框'\);/,
    /pushDraftUndo\(stage\.name\|\|'Stage 框',/, /if\(key\)pushDraftUndo\('删除 '\+\(label\|\|'标注'\)\);/, /\{pushDraftUndo\('清空演变框线'\);state\.evolution\.overall_range=null;/,
    /else if\(entry\.kind==='draft_parts'\)restoreDraftUndo\(entry\);/, /state\.draft\.extra_entry_candles=\[\];state\.draft\.extra_exit_candles=\[\];setMode\(null\)/])
    assert.match(source, hook);
  const parts = fs.readFileSync('research-ui/static/evolution-parts.js', 'utf8');
  assert.match(parts, /ui\(\)\?\.pushDraftUndo\?\.\('回调结束点'\);/, 'a pullback-end point can be undone');
  assert.match(parts, /ui\(\)\?\.pushDraftUndo\?\.\(kind === 'point' \? '删除回调结束点' : '删除K线框'\);/, 'so can a deletion in the panel');
}
console.log('evolution and ordinary focus regression tests passed');
