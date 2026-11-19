const assert = require('assert');
const DynamicMatrixUI = require('../static/dynamic-matrix.js');

function makeBars(closes, extra = {}) {
  return closes.map((c, idx) => ({
    time: 1794900000 + idx * 180,
    open: c - 2,
    high: c + 5,
    low: c - 5,
    close: c,
    is_complete: true,
    gap_before: extra.gapIndices?.includes(idx) || false,
  }));
}

// 1. Multi-phase synthetic series: strict causality + short-window (<150) + gap reset + mirror symmetry
const seq = [];
for (let i = 0; i < 60; i++) seq.push(10000 + (i % 2));
for (let i = 0; i < 25; i++) seq.push(10000 + i * 25);
for (let i = 0; i < 6; i++) seq.push(10600 - i * 18);
for (let i = 0; i < 8; i++) seq.push(10510 + i * 40);
for (let i = 0; i < 10; i++) seq.push(10790 - i * 15);

const bars = makeBars(seq);
assert.ok(bars.length < 150, 'Synthetic fixture tests short-window (<150) execution');
const tlFull = DynamicMatrixUI.analyzeSeriesTimeline(bars);
assert.strictEqual(tlFull.rows.length, bars.length, 'Timeline length must match bars');
assert.ok(tlFull.rows[45].triad.length === 3, 'Short window activates triad once >= s+15');

// Causal truncation check across all core v3 fields
for (const kTest of [10, 45, 80, 95]) {
  const tlTrunc = DynamicMatrixUI.analyzeSeriesTimeline(bars.slice(0, kTest + 1));
  const fullRow = tlFull.rows[kTest];
  const truncRow = tlTrunc.rows[kTest];
  assert.strictEqual(truncRow.kind, fullRow.kind, `Zero future leakage on kind at ${kTest}`);
  assert.strictEqual(truncRow.side, fullRow.side, `Zero future leakage on side at ${kTest}`);
  assert.strictEqual(truncRow.stage, fullRow.stage, `Zero future leakage on stage at ${kTest}`);
  assert.strictEqual(truncRow.cascadeState, fullRow.cascadeState, `Zero future leakage on cascade at ${kTest}`);
  assert.strictEqual(truncRow.waveDecayState, fullRow.waveDecayState, `Zero future leakage on waveDecayState at ${kTest}`);
  assert.strictEqual(truncRow.isStandalonePair, fullRow.isStandalonePair, `Zero future leakage on isStandalonePair at ${kTest}`);
  assert.strictEqual(truncRow.isParallelOrbit, fullRow.isParallelOrbit, `Zero future leakage on isParallelOrbit at ${kTest}`);
  assert.deepStrictEqual(truncRow.orbitPairs, fullRow.orbitPairs, `Zero future leakage on orbitPairs at ${kTest}`);
  assert.strictEqual(truncRow.highlightTriad, fullRow.highlightTriad, `Zero future leakage on highlightTriad at ${kTest}`);
  assert.strictEqual(truncRow.nStar, fullRow.nStar, `Zero future leakage on N* at ${kTest}`);
  assert.strictEqual(truncRow.maxBrokenCarrierDepth, fullRow.maxBrokenCarrierDepth, `Zero future leakage on maxBroken at ${kTest}`);
  assert.ok(Math.abs(truncRow.atr - fullRow.atr) < 1e-9, `Zero future ATR backfill at ${kTest}`);
  assert.deepStrictEqual(truncRow.triad, fullRow.triad, `Zero future leakage on triad at ${kTest}`);
  if (fullRow.proj && truncRow.proj) {
    for (const k of ['pKeep', 'pKeepSma', 'pKeepEma', 'pAboveSma', 'pExpand']) {
      assert.ok(Math.abs(truncRow.proj[k] - fullRow.proj[k]) < 1e-9, `Exact causal ${k} at ${kTest}`);
    }
  }
}

// Mirror symmetry test: C' = 25000 - C
const mirroredBars = makeBars(seq.map(c => 25000 - c));
const tlMir = DynamicMatrixUI.analyzeSeriesTimeline(mirroredBars);
for (let i = 40; i < bars.length; i++) {
  assert.strictEqual(tlMir.rows[i].side, -tlFull.rows[i].side, `Mirror side flip at ${i}`);
  assert.strictEqual(tlMir.rows[i].stage, tlFull.rows[i].stage, `Mirror stage match at ${i}`);
  assert.strictEqual(tlMir.rows[i].cascadeState, tlFull.rows[i].cascadeState, `Mirror cascade match at ${i}`);
  assert.strictEqual(tlMir.rows[i].waveDecayState, tlFull.rows[i].waveDecayState, `Mirror waveDecayState match at ${i}`);
  assert.strictEqual(tlMir.rows[i].isStandalonePair, tlFull.rows[i].isStandalonePair, `Mirror isStandalonePair match at ${i}`);
  assert.strictEqual(tlMir.rows[i].isParallelOrbit, tlFull.rows[i].isParallelOrbit, `Mirror isParallelOrbit match at ${i}`);
  assert.deepStrictEqual(tlMir.rows[i].orbitPairs, tlFull.rows[i].orbitPairs, `Mirror orbitPairs match at ${i}`);
  assert.strictEqual(tlMir.rows[i].highlightTriad, tlFull.rows[i].highlightTriad, `Mirror highlightTriad match at ${i}`);
  assert.strictEqual(tlMir.rows[i].nStar, tlFull.rows[i].nStar, `Mirror nStar match at ${i}`);
  assert.strictEqual(tlMir.rows[i].maxBrokenCarrierDepth, tlFull.rows[i].maxBrokenCarrierDepth, `Mirror maxBroken match at ${i}`);
}

// Gap reset test: inserting gap_before at idx=75 resets SMA/EMA/ATR and invalidates triad immediately after gap
const gappedBars = makeBars(seq, { gapIndices: [75] });
const tlGap = DynamicMatrixUI.analyzeSeriesTimeline(gappedBars);
assert.strictEqual(tlGap.rows[76].stage, 'INSUFFICIENT', 'Gap resets warmup immediately after gap_before');
assert.strictEqual(tlGap.rows[76].waveDecayState, 'NONE', 'Gap resets waveDecayState after gap_before');
assert.strictEqual(tlGap.rows[76].isParallelOrbit, false, 'Gap resets isParallelOrbit after gap_before');
assert.strictEqual(tlGap.rows[76].isStandalonePair, false, 'Gap resets isStandalonePair after gap_before');
assert.ok(tlGap.rows[75].atr <= 10.1, 'ATR at gap bar uses only H-L, not prev close jump');

// 2. Mock DOM geometry tests: dual rails, reserved rect deconfliction, spacing 3/6/10, blind-hide, bar-keyed notes
const elements = {};
const reservedSaved = [
  { getAttribute: k => ({ x: '590', y: '330', width: '66', height: '30' }[k]) },
];
const reservedModel = [];
const mkEl = id => {
  const obj = {
    id,
    innerHTML: '',
    value: '',
    hidden: false,
    checked: true,
    clientWidth: 800,
    clientHeight: 400,
    attrs: {},
    classList: { toggle: () => {} },
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener() {},
  };
  elements[id] = obj;
  return obj;
};
for (const id of [
  'dynamicStateLayer', 'dynamicStateBanner', 'dynamicMatrixPanel',
  'showDynamicStateOnChart', 'modelReviewBanner', 'workspaceLayout',
  'switchToMatrixBtn', 'dynNoteInput', 'dynBlindHideToggle',
]) mkEl(id);
elements.modelReviewBanner.hidden = true;

global.document = {
  getElementById: id => elements[id] || null,
  querySelectorAll: sel => {
    if (sel.includes('saved-annotation-label')) return reservedSaved;
    if (sel.includes('mr-hist-card')) return reservedModel;
    return [];
  },
  readyState: 'complete',
  addEventListener() {},
};

let currentSpacing = 10;
const xForIdx = idx => 50 + (idx - 40) * currentSpacing;
const timeToIdx = new Map(bars.map((b, i) => [b.time, i]));

let syncUnderlayCalls = 0;
global.window = global;
global.ResearchUI = {
  MAS: [{ period: 5, color: '#3699B5', width: 2 }, { period: 10, color: '#000', width: 2 }],
  mainBars: () => bars,
  currentContractId: () => 'tianqin:KQ.i@SHFE.ni',
  currentTimeframe: () => '3m',
  timeLabel: t => `T${t}`,
  syncMAUnderlay: () => { syncUnderlayCalls += 1; },
  refreshSavedAnnotations: () => {},
  evolutionEventState: () => ({
    contract: { id: 'tianqin:KQ.i@SHFE.ni' },
    timeframe: '3m',
    datasetId: 'ds-test-1',
    editingId: 'S-9999',
    strategy: { id: 'STR-V2-0015', purpose: 'evolution' },
    dirty: true,
  }),
  mainChart: () => ({
    timeScale: () => ({
      width: () => 800,
      height: () => 26,
      options: () => ({ barSpacing: currentSpacing }),
      timeToCoordinate: t => {
        const idx = timeToIdx.get(t);
        return idx == null ? null : xForIdx(idx);
      },
    }),
  }),
  mainCandle: () => ({
    priceToCoordinate: p => 300 - (p - 10000) * 0.2,
  }),
};

// Verify t+1 tick width strictly < barSpacing across 3 / 6 / 10
const hoverIdx = 65;
for (const sp of [3, 6, 10]) {
  currentSpacing = sp;
  DynamicMatrixUI.onBarsChanged();
  DynamicMatrixUI.onCrosshair(bars[hoverIdx].time);
  const svgHtml = elements.dynamicStateLayer.innerHTML;
  assert.ok(svgHtml.includes('dyn-ribbon-stage') && svgHtml.includes('y="369"'), 'Stage ribbon at plotH-5=369');
  assert.ok(!svgHtml.includes('<path '), 'No custom SVG <path> in #dynamicStateLayer');
  const tickMatches = [...svgHtml.matchAll(/class="dyn-tick-[^"]*" x1="([0-9.]+)" x2="([0-9.]+)"/g)];
  assert.ok(tickMatches.length >= 1, `t+1 ticks drawn at barSpacing=${sp}`);
  for (const m of tickMatches) {
    const tickW = Number(m[2]) - Number(m[1]);
    assert.ok(tickW > 0 && tickW < sp, `Tick width ${tickW} must be strictly < barSpacing=${sp}`);
  }
  const pillMatches = [...svgHtml.matchAll(/<g class="dyn-pill[^"]*"[^>]*>.*?<rect x="([0-9.]+)" y="([0-9.]+)" width="([0-9.]+)" height="([0-9.]+)"/g)];
  const guideMatches = [...svgHtml.matchAll(/<line class="dyn-pill-guide" x1="([0-9.]+)" x2="([0-9.]+)" y1="10" y2="([0-9.]+)" stroke="#60a5fa" stroke-width="1" stroke-dasharray="3 3"/g)];
  assert.strictEqual(guideMatches.length, pillMatches.length, `Each pill must have a light-blue dashed guide line at spacing=${sp}`);
  for (let gi = 0; gi < guideMatches.length; gi++) {
    assert.strictEqual(guideMatches[gi][1], guideMatches[gi][2], 'Guide line must be strictly vertical at pill xCenter');
  }
  for (const pm of pillMatches) {
    const pb = [Number(pm[1]), Number(pm[2]), Number(pm[3]), Number(pm[4])];
    const overlapsSaved = pb[0] < 590 + 66 + 3 && pb[0] + pb[2] + 3 > 590 && pb[1] < 330 + 30 + 3 && pb[1] + pb[3] + 3 > 330;
    assert.strictEqual(overlapsSaved, false, 'Pill must not overlap .saved-annotation-label rect');
  }
}

// Verify STATE_A emits no standalone bottom pill and ARC_BUILD highlights [10,20,35]
assert.ok(tlFull.rows.every(r => !(r.cascadeState === 'STATE_A_FAST_SLOW_UP' && !r.hasStage3 && r.badge !== '')), 'STATE_A must not emit standalone bottom pill');
const arcSeq = [];
for (let i = 0; i < 60; i++) arcSeq.push(1000 + i * 2);
for (let i = 0; i < 12; i++) arcSeq.push(1120 - i * 4);
const tlArc = DynamicMatrixUI.analyzeSeriesTimeline(makeBars(arcSeq));
const arcRows = tlArc.rows.filter(r => r.kind === 'ARC_BUILD');
assert.ok(arcRows.length >= 1 && arcRows.every(r => r.badge === '🟣成弧' && r.triad.join('-') === '10-20-35'), 'ARC_BUILD detects 10x20 curving toward 35 and highlights 10-20-35');

// Verify top banner omits '下一根: 保SMA...', includes symbol label, and locking a pill hides other guide lines
assert.ok(!elements.dynamicStateBanner.innerHTML.includes('下一根:'), 'Banner must not show 下一根: 保SMA line');
assert.ok(elements.dynamicStateBanner.innerHTML.includes('SHFE.ni 3m '), 'Banner must include symbol and timeframe before timestamp');
const unlockedPillTimes = [...elements.dynamicStateLayer.innerHTML.matchAll(/data-dyn-pill-time="(\d+)"/g)].map(m => Number(m[1]));
if (unlockedPillTimes.length >= 2) {
  DynamicMatrixUI.setLockedTime(unlockedPillTimes[0]);
  const lockedGuides = [...elements.dynamicStateLayer.innerHTML.matchAll(/class="dyn-pill-guide"/g)];
  assert.strictEqual(lockedGuides.length, 1, 'Locking a pill must show only that pill guide line');
  DynamicMatrixUI.setLockedTime(null);
  const restoredGuides = [...elements.dynamicStateLayer.innerHTML.matchAll(/class="dyn-pill-guide"/g)];
  assert.strictEqual(restoredGuides.length, unlockedPillTimes.length, 'Unlocking restores all pill guide lines');
}

// Verify blind-hide mode hides all >t ribbons, capsules, and t+1 ticks
currentSpacing = 10;
DynamicMatrixUI.setLockedTime(bars[hoverIdx].time);
DynamicMatrixUI.setBlindHideFuture(true);
const blindSvg = elements.dynamicStateLayer.innerHTML;
const ribbonTimes = [...blindSvg.matchAll(/class="dyn-ribbon-(?:stage|cascade)" data-bar-time="(\d+)"/g)].map(m => Number(m[1]));
assert.ok(ribbonTimes.length > 0 && ribbonTimes.every(t => t <= bars[hoverIdx].time), 'Blind mode renders 0 ribbons > lockedTime');
const pillTimes = [...blindSvg.matchAll(/data-dyn-pill-time="(\d+)"/g)].map(m => Number(m[1]));
assert.ok(pillTimes.every(t => t <= bars[hoverIdx].time), 'Blind mode renders 0 pills > lockedTime');
assert.ok(!blindSvg.includes('class="dyn-tick-'), 'Blind mode hides t+1 ticks after locked bar');
DynamicMatrixUI.setBlindHideFuture(false);

// Verify bar-keyed note persistence across bar switches
const barA = tlFull.rows[hoverIdx];
const barB = tlFull.rows[hoverIdx + 5];
DynamicMatrixUI.setLockedTime(barA.time);
const dynState = DynamicMatrixUI.getState();
dynState.notesByBar[`tianqin:KQ.i@SHFE.ni|3m|${barA.time}`] = { tag: 'exhaust', note: 'note-at-A', dirOverride: '' };
elements.dynNoteInput.value = 'note-at-A';
DynamicMatrixUI.setLockedTime(barB.time);
dynState.notesByBar[`tianqin:KQ.i@SHFE.ni|3m|${barB.time}`] = { tag: 'continue', note: 'note-at-B', dirOverride: '' };
elements.dynNoteInput.value = 'note-at-B';
DynamicMatrixUI.setLockedTime(barA.time);
assert.ok(elements.dynamicStateBanner.innerHTML.includes('note-at-A'), 'Bar A note restored cleanly');
DynamicMatrixUI.setLockedTime(barB.time);
assert.ok(elements.dynamicStateBanner.innerHTML.includes('note-at-B'), 'Bar B note restored cleanly');

// Verify independent STR-V2-0012 quick observation save & side=0 guard
const flatRow = { ...barA, side: 0 };
const refuse = DynamicMatrixUI.buildQuickSamplePayload({
  act: flatRow,
  contractId: 'tianqin:KQ.i@SHFE.ni',
  timeframe: '3m',
  datasetId: 'ds-1',
  maConfig: global.ResearchUI.MAS,
  noteRec: { tag: 'unknown', note: 'flat note', dirOverride: '' },
});
assert.strictEqual(refuse.ok, false, 'Must refuse saving when side===0 without explicit direction choice');

const okBuilt = DynamicMatrixUI.buildQuickSamplePayload({
  act: barA,
  contractId: 'tianqin:KQ.i@SHFE.ni',
  timeframe: '3m',
  datasetId: 'ds-1',
  maConfig: global.ResearchUI.MAS,
  noteRec: { tag: 'exhaust', note: '22:21尾涨警戒', dirOverride: '' },
});
assert.strictEqual(okBuilt.ok, true);
assert.strictEqual(okBuilt.payload.outcome, 'pending', 'Outcome must remain pending (not trading result)');
assert.strictEqual(okBuilt.payload.category, 'pending');
assert.strictEqual(okBuilt.payload.schema_version, 2);
assert.strictEqual(okBuilt.payload.main_judgment_time, barA.time);

let postedUrl = null;
let postedBody = null;
global.fetch = async (url, init) => {
  postedUrl = url;
  postedBody = JSON.parse(init.body);
  return { ok: true, status: 201, json: async () => ({ sample: { id: 'S-9001' } }) };
};
(async () => {
  global.ModelReviewUI = { state: { on: true }, exit: async () => false };
  elements.dynamicMatrixPanel.hidden = true;
  assert.strictEqual(await DynamicMatrixUI.setPanelOpen(true), false, 'refused signal exit must block matrix navigation');
  assert.strictEqual(elements.dynamicMatrixPanel.hidden, true, 'matrix stays hidden when exit is refused');
  global.ModelReviewUI.exit = async () => { global.ModelReviewUI.state.on = false; return true; };
  // Avoid a network refresh in this navigation check.
  global.fetch = async () => ({ ok: false, status: 404, json: async () => ({}) });
  assert.strictEqual(await DynamicMatrixUI.setPanelOpen(true), true, 'successful exit opens matrix');
  assert.strictEqual(elements.dynamicMatrixPanel.hidden, false);
  await DynamicMatrixUI.setPanelOpen(false);
  global.fetch = async (url, init) => { postedUrl = url; postedBody = JSON.parse(init.body); return { ok: true, status: 201, json: async () => ({ sample: { id: 'S-9001' } }) }; };
  const res = await DynamicMatrixUI.saveQuickSample();
  assert.ok(res && res.sample.id === 'S-9001');
  assert.strictEqual(postedUrl, '/api/strategies/STR-V2-0012/samples', 'Must POST independently to STR-V2-0012');
  assert.strictEqual(postedBody.outcome, 'pending');
  assert.strictEqual(global.ResearchUI.evolutionEventState().editingId, 'S-9999', 'Right pane editingId must stay untouched');
  assert.strictEqual(global.ResearchUI.evolutionEventState().strategy.id, 'STR-V2-0015', 'Right pane STR-V2-0015 must stay untouched');

  // Verify Stage4_ParallelOrbit (1-pair & overlap 2/3-pair boost) and Stage4_CruiseOrbit UI display (never '均线纠缠')
  const orbitBar = tlFull.rows.find(r => r.stage === 'Stage4_ParallelOrbit' && !r.hasStage3 && r.cascadeState === 'NEUTRAL' && r.waveDecayState === 'NONE');
  assert.ok(orbitBar, 'Synthetic fixture contains pure neutral Stage4_ParallelOrbit bar');
  assert.strictEqual(orbitBar.kind, 'ORBIT', 'Pure Stage4_ParallelOrbit maps to kind=ORBIT');
  assert.ok(orbitBar.badge.startsWith('🟦轨'), `Pure Stage4_ParallelOrbit emits 🟦轨 badge, got ${orbitBar.badge}`);
  DynamicMatrixUI.setLockedTime(orbitBar.time);
  assert.ok(elements.dynamicStateBanner.innerHTML.includes('平行轨道'), 'Banner describes Stage4_ParallelOrbit as 平行轨道');
  assert.ok(!elements.dynamicStateBanner.innerHTML.includes('均线纠缠'), 'Banner must not mislabel Stage4_ParallelOrbit as 均线纠缠');
  DynamicMatrixUI.setLockedTime(null);

  const linearRamp = makeBars(Array.from({ length: 85 }, (_, idx) => 10000 + idx * 20));
  const tlRamp = DynamicMatrixUI.analyzeSeriesTimeline(linearRamp);
  const orb1 = tlRamp.rows.find(r => r.isParallelOrbit && !r.hasStage3 && r.orbitPairs.length === 1);
  const orb2 = tlRamp.rows.find(r => r.isParallelOrbit && !r.hasStage3 && r.orbitPairs.length >= 2 && r.orbitPairs.includes('20-35') && r.orbitPairs.includes('35-50'));
  assert.ok(orb1 && orb1.badge === '🟦轨道' && orb1.highlightPeriods.join('-') === '20-35', 'Single 20-35 orbit highlights [20, 35] with 🟦轨道');
  assert.ok(orb2 && orb2.badge === `🟦轨·${orb2.overlapCount}重` && orb2.highlightPeriods.includes(20) && orb2.highlightPeriods.includes(35) && orb2.highlightPeriods.includes(50), 'Multi-rail overlap (20-35 + 35-50) boosts pill and highlights [20, 35, 50]');

  const s3Orbit = tlFull.rows.find(r => r.isParallelOrbit && r.hasStage3 && r.waveDecayState === 'NONE');
  assert.ok(s3Orbit && s3Orbit.badge.includes('🟦轨') && s3Orbit.badge.includes('🚀S3'), 'Option A merges orbit floor with on-rail S3 resume');

  const cruiseBars = Array.from({ length: 70 }, (_, idx) => {
    const c = 10000 + idx * 20;
    return { time: 1794920000 + idx * 180, open: c - 2, high: c + 400, low: c - 400, close: c, is_complete: true, gap_before: false };
  });
  const tlCruise = DynamicMatrixUI.analyzeSeriesTimeline(cruiseBars);
  const cruiseRow = tlCruise.rows.find(r => r.stage === 'Stage4_CruiseOrbit' && r.cascadeState === 'NEUTRAL');
  assert.ok(cruiseRow && cruiseRow.kind === 'CRUISE', 'Stage4_CruiseOrbit maps to kind=CRUISE');
  global.ResearchUI.mainBars = () => cruiseBars;
  DynamicMatrixUI.onBarsChanged();
  DynamicMatrixUI.setLockedTime(cruiseRow.time);
  assert.ok(elements.dynamicStateBanner.innerHTML.includes('过渡巡航'), 'Banner describes Stage4_CruiseOrbit as 过渡巡航');
  assert.ok(!elements.dynamicStateBanner.innerHTML.includes('均线纠缠'), 'Banner must not mislabel Stage4_CruiseOrbit as 均线纠缠');
  DynamicMatrixUI.setLockedTime(null);
  global.ResearchUI.mainBars = () => bars;
  DynamicMatrixUI.onBarsChanged();

  // Toggle off clears everything
  elements.showDynamicStateOnChart.checked = false;
  DynamicMatrixUI.drawOverlay();
  assert.strictEqual(elements.dynamicStateLayer.innerHTML, '', 'Overlay cleared when toggled off');
  assert.strictEqual(DynamicMatrixUI.underlaySegments().length, 0, 'Underlay segments cleared when toggled off');
  assert.strictEqual(elements.dynamicStateBanner.hidden, true, 'Banner hidden when toggled off');
  console.log('test_dynamic_matrix.cjs: ALL PASSED');
})().catch(err => {
  console.error(err);
  process.exit(1);
});
