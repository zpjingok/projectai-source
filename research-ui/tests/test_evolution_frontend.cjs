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


