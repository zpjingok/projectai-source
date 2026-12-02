/* 行情演变：一段行情在几个周期上各存一个样本，用同一个事件编号串起来（ZPJ 2026-11-10）。
 * - 事件编号 = 样本 research_meta.event_id；为空时就是样本自己的全称「策略编号/样本编号」。
 *   所以第一个周期的样本不用改，后来在其他周期接着画的样本 event_id 写成第一个样本的全称。
 * - 左侧「同一段行情」面板：已标的周期点开对应样本；未标的周期点一下，切过去并带上标题、
 *   人工方向和事件编号，图定位到同一段时间。每个周期的总阐述各写各的（不带过去）。
 * - 主图上用淡色底带标出同一事件在其他周期已标的时间范围（只读提示，不参与保存）。
 * - 不给周期打「大周期背景 / 本级 / 小周期执行」之类的固定身份（ZPJ：不同情况未必能套用）。
 * - 「其他研究里已有」：同品种同周期、时间与这段行情重叠的其他研究样本（好K、危险K、均线入场 / 离场…），
 *   「带入」= 把那边的笔复制进当前案例当草稿（可再改）+ 在 research_meta.linked_samples 记下来源全称（关联），
 *   AI 据此知道是同一笔、统计不重复算（ZPJ 2026-11-10）。K线框全部带入：第一个作主框，之后的加为
 *   extra_entry_candles / extra_exit_candles（完全相同的框不重复加）；保存同步时认得出是原样本，不在原研究另存副本。
 *   「全部带入」（ZPJ 2026-11-15）= 对列表里每个还没关联的样本各点一次「带入」，最后只提示一次合计。
 * app.js 只在 renderSamples / renderEvolutionTools / drawAnnotations / drawSavedAnnotations 处调用本文件，并通过
 * ResearchUI 暴露 state、selectTimeframe、openListedSample。右栏分组见 sample-batch.js。 */
(function (root) {
  'use strict';

  const TF_SEC = { '1m': 60, '3m': 180, '5m': 300, '10m': 600, '15m': 900, '30m': 1800, '60m': 3600, '120m': 7200, '240m': 14400,
    '1d': 86400, '2d': 172800, '4d': 345600, '5d': 432000, '8d': 691200, '20d': 1728000, '1w': 604800, '2w': 1209600, '1mo': 2592000, 's30m': 1800, 's60m': 3600, 's120m': 7200, 's240m': 14400 };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ui = () => root.ResearchUI;
  const st = () => ui()?.evolutionEventState?.();
  const tfSec = tf => TF_SEC[String(tf || '')] || 0;

  function eventKey(sample, strategyId) {
    const id = String(sample?.research_meta?.event_id || '').trim();
    return id || (strategyId && sample?.id ? String(strategyId) + '/' + String(sample.id) : '');
  }

  // Time span a sample marks: every pen, K box and legacy range/stage; the end is extended to that bar's close.
  function sampleRange(sample) {
    const starts = [], ends = [];
    const add = (a, b) => { const x = Number(a), y = Number(b ?? a); if (Number.isFinite(x) && Number.isFinite(y)) { starts.push(Math.min(x, y)); ends.push(Math.max(x, y)); } };
    for (const seg of sample?.ma_segments || []) add(seg?.start_time, seg?.end_time);
    for (const key of ['entry_candles', 'exit_candles', 'overall_range']) if (sample?.[key]) add(sample[key].start_time, sample[key].end_time);
    for (const key of ['extra_entry_candles', 'extra_exit_candles']) for (const b of sample?.[key] || []) add(b?.start_time, b?.end_time);
    for (const p of sample?.pullback_end_points || []) add(p?.time, p?.time);
    for (const stage of sample?.stages || []) if (stage?.box) add(stage.box.start_time, stage.box.end_time);
    if (!starts.length) return null;
    return { start: Math.min(...starts), end: Math.max(...ends) + tfSec(sample.timeframe) };
  }

  function members(samples, key, strategyId, contractId) {
    if (!key) return [];
    return (samples || []).filter(x => x && !x.deleted && eventKey(x, strategyId) === key && (!contractId || x.contract_id === contractId));
  }

  function groupRange(list) {
    const ranges = list.map(sampleRange).filter(Boolean);
    return ranges.length ? { start: Math.min(...ranges.map(r => r.start)), end: Math.max(...ranges.map(r => r.end)) } : null;
  }

  const savedMs = x => { const t = Date.parse(x?.updated_at || x?.created_at || ''); return Number.isFinite(t) ? t : 0; };

  // The event the editor is on: a continuation draft carries event_id; an opened saved sample has its own key.
  function currentKey(s = st()) {
    if (!s || s.strategy?.purpose !== 'evolution') return '';
    const draftKey = String(s.draft?.research_meta?.event_id || '').trim();
    if (draftKey) return draftKey;
    const editing = s.editingId && (s.samples || []).find(x => String(x.id) === String(s.editingId));
    return editing ? eventKey(editing, s.strategy.id) : '';
  }

  // After saving a new case the editor returns to a blank draft; until something new is drawn, the panel keeps
  // offering the other timeframes for the case just saved (a newly appeared sample in the list).
  // Only samples that appear after a save was seen in flight count (the list loading in is not a save).
  let seen = { strategy: null, ids: null }, justSaved = null, sawSaving = false;
  function trackSaves(s) {
    const sid = s?.strategy?.id || null, list = s?.samples || [];
    if (s?.sampleSaveInFlight) sawSaving = true;
    if (seen.strategy !== sid) { justSaved = null; sawSaving = Boolean(s?.sampleSaveInFlight); seen = { strategy: sid, ids: new Set(list.map(x => String(x.id))) }; return; }
    const fresh = list.filter(x => !seen.ids.has(String(x.id)));
    if (fresh.length && sawSaving) { justSaved = fresh.sort((a, b) => savedMs(b) - savedMs(a))[0]; sawSaving = false; }
    seen.ids = new Set(list.map(x => String(x.id)));
  }
  const draftEmpty = d => !(d?.ma_segments || []).length && !d?.entry_candles && !d?.exit_candles && !(d?.pullback_end_points || []).length;
  function activeKey(s = st()) {
    const key = currentKey(s);
    if (key || !s || s.strategy?.purpose !== 'evolution') return key;
    const latest = justSaved && (s.samples || []).find(x => String(x.id) === String(justSaved.id));
    return latest && latest.contract_id === s.contract?.id && draftEmpty(s.draft) ? eventKey(latest, s.strategy.id) : '';
  }

  // Only touch the DOM when the panel changes (it is refreshed with every overlay redraw).
  function setHtml(el, html) { if (el._evoHtml !== html) { el.innerHTML = html; el._evoHtml = html; } }

  function renderPanel() {
    const el = root.document?.getElementById('evolutionEventPanel');
    const s = st();
    if (!el || !s) return;
    root.EvolutionParts?.renderPanel?.();
    trackSaves(s);
    if (s.strategy?.purpose !== 'evolution' || !s.contract) { el.hidden = true; return; }
    el.hidden = false;
    const key = activeKey(s);
    if (!key) {
      setHtml(el, '<div class="tool-help">保存这个案例后，这里可以到同品种的其他周期接着标同一段行情。</div>' + relatedHtml(s));
      return;
    }
    const list = members(s.samples, key, s.strategy.id, s.contract.id);
    const byTf = new Map();
    for (const x of list) { const tf = String(x.timeframe); if (!byTf.has(tf) || savedMs(x) > savedMs(byTf.get(tf))) byTf.set(tf, x); }
    const tfs = (s.timeframes || []).slice().sort((a, b) => tfSec(b) - tfSec(a));
    const chips = tfs.map(tf => {
      const done = byTf.get(tf), cur = tf === s.timeframe;
      if (done) return '<button type="button" class="evo-tf done' + (cur ? ' current' : '') + '" data-evo-open="' + esc(done.id) + '" title="打开 ' + esc(done.id) + '（' + esc(tf) + '）">' + esc(tf) + ' ✓</button>';
      if (cur) return '<span class="evo-tf current" title="当前周期，保存后算作已标">' + esc(tf) + '</span>';
      return '<button type="button" class="evo-tf" data-evo-continue="' + esc(tf) + '" title="切到 ' + esc(tf) + '，接着标这段行情">' + esc(tf) + '</button>';
    }).join('');
    const needsPen = String(s.draft?.research_meta?.event_id || '').trim() && !s.editingId && draftEmpty(s.draft);
    setHtml(el, '<div class="evo-head"><strong>同一段行情</strong><span class="evo-key" title="事件编号（存在样本 research_meta.event_id）">' + esc(key) + '</span></div>' +
      (needsPen ? '<div class="evo-need">在这个周期上先画至少一笔（趋势 / 入场 / 离场均线笔，或入场 / 离场K线框），「保存当前案例」才能点。</div>' : '') +
      '<div class="evo-tfs">' + chips + '</div>' +
      '<div class="tool-help">✓ 已标，点开对应样本；其他周期点一下就切过去接着标（带上标题，图定位到同一段时间）。每个周期的总阐述各写各的。</div>' +
      relatedHtml(s));
  }

  // ---- 其他研究里已有：复制 + 关联 ----
  // Pen roles of the entry / exit studies → the three evolution pens (ZPJ 2026-11-10). Unlisted roles
  // (unclassified, exit_reference_leg) are not copied; the sample is still linked.
  const ROLE_MAP = {
    trend_context: 'evolution_trend_ma', entry_background: 'evolution_trend_ma',
    pullback_end_evidence: 'evolution_entry_ma',
    post_entry_evolution: 'evolution_exit_ma', exit_warning: 'evolution_exit_ma', exit_trigger: 'evolution_exit_ma',
  };
  const fullName = row => String(row.strategy_id) + '/' + String(row.sample_id);
  const studyType = row => root.SampleBatch?.strategyType?.({ purpose: row.strategy_purpose, research_object: row.research_object, name: row.strategy_name, id: row.strategy_id }) || String(row.strategy_name || row.strategy_id);
  const linkedOf = s => (Array.isArray(s?.draft?.research_meta?.linked_samples) ? s.draft.research_meta.linked_samples : []).map(String);

  // The span this case covers: its other timeframes (or the open case itself); before anything exists, the visible chart.
  function caseRange(s) {
    const key = activeKey(s);
    const range = key ? groupRange(members(s.samples, key, s.strategy.id, s.contract?.id)) : null;
    const own = sampleRange({ ...s.draft, timeframe: s.timeframe });
    const both = [range, own].filter(Boolean);
    if (both.length) return { start: Math.min(...both.map(r => r.start)), end: Math.max(...both.map(r => r.end)) };
    const vis = s.chart?.timeScale?.().getVisibleRange?.();
    return vis ? { start: Number(vis.from), end: Number(vis.to) } : null;
  }

  function relatedSamples(s = st()) {
    if (!s || s.strategy?.purpose !== 'evolution') return [];
    const range = caseRange(s);
    if (!range) return [];
    const mid = (range.start + range.end) / 2;
    return (s.savedAnnotations || []).filter(row => row && row.strategy_id !== s.strategy.id && row.strategy_purpose !== 'evolution' && !row.synced_from)
      .map(row => ({ row, r: sampleRange({ ...row, timeframe: s.timeframe }) }))
      .filter(x => x.r && x.r.start <= range.end && x.r.end >= range.start)
      .sort((a, b) => Math.abs((a.r.start + a.r.end) / 2 - mid) - Math.abs((b.r.start + b.r.end) / 2 - mid))
      .map(x => x.row);
  }

  function whatIsIn(row) {
    const pens = (row.ma_segments || []).filter(x => ROLE_MAP[x.semantic_role]).length;
    return [pens ? pens + ' 条均线笔' : '', row.entry_candles ? '入场K线框' : '', row.exit_candles ? '离场K线框' : ''].filter(Boolean).join(' + ') || '无可带入的笔';
  }

  function relatedHtml(s) {
    const list = relatedSamples(s);
    if (!list.length) return '';
    const linked = new Set(linkedOf(s));
    const todo = list.slice(0, 12).filter(row => !linked.has(fullName(row))).length;
    const all = todo > 1 ? '<button type="button" class="evo-tf evo-bring-all" data-evo-bring-all="1" title="把下面列出的、还没关联的 ' + todo + ' 个样本一次全部带入（同一个框、同一条笔不重复）">全部带入（' + todo + '）</button>' : '';
    return '<div class="evo-related"><div class="evo-related-head"><strong>其他研究里已有（按远近）</strong>' + all + '</div>' + list.slice(0, 12).map(row => {
      const name = fullName(row), on = linked.has(name);
      return '<div class="evo-rel-row"><span class="evo-rel-name" title="' + esc(row.strategy_name || '') + '">' + esc(name) + ' · ' + esc(studyType(row)) + '</span>' +
        '<span class="evo-rel-what">' + esc(whatIsIn(row)) + '</span>' +
        (on ? '<span class="evo-rel-done">已关联</span>' : '<button type="button" class="evo-tf" data-evo-bring="' + esc(name) + '" title="复制这些笔到当前案例（可再改），并记下关联">带入</button>') + '</div>';
    }).join('') + '</div>';
  }

  // Copy a related sample's pens into the open draft and record the link. Boxes are re-measured on these bars.
  function bringIn(name, opts = {}) {
    const s = st(), R = ui();
    if (!s || s.strategy?.purpose !== 'evolution') return false;
    if (s.rightPane && s.rightPane !== 'current' && R?.setRightPane && R.setRightPane('current') === false) return false;
    const row = (s.savedAnnotations || []).find(x => fullName(x) === name);
    if (!row) return false;
    const done = s.bars.filter(b => b.is_complete !== false), times = new Set(done.map(b => Number(b.time)));
    const d = s.draft;
    d.ma_segments = Array.isArray(d.ma_segments) ? d.ma_segments : [];
    let pens = 0, skipped = 0;
    for (const seg of row.ma_segments || []) {
      const role = ROLE_MAP[seg.semantic_role];
      if (!role || !times.has(Number(seg.start_time)) || !times.has(Number(seg.end_time))) { skipped++; continue; }
      if (d.ma_segments.some(x => Number(x.period) === Number(seg.period) && Number(x.start_time) === Number(seg.start_time) && Number(x.end_time) === Number(seg.end_time))) continue;
      d.ma_segments.push({ id: 'ma-segment-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8), period: Number(seg.period),
        start_time: Number(seg.start_time), end_time: Number(seg.end_time), semantic_role: role, note: String(seg.note || '') });
      pens++;
    }
    const boxes = [], keptOnly = [];
    for (const key of ['entry_candles', 'exit_candles']) {
      const b = row[key];
      if (!b) continue;
      const label = key === 'entry_candles' ? '入场K线框' : '离场K线框', extraKey = 'extra_' + key;
      const lo = Math.min(Number(b.start_time), Number(b.end_time)), hi = Math.max(Number(b.start_time), Number(b.end_time));
      const inside = done.filter(x => Number(x.time) >= lo && Number(x.time) <= hi);
      if (!inside.length || !times.has(lo) || !times.has(hi)) { keptOnly.push(label + '的K线不在当前行情里'); continue; }
      // A case holds several boxes (ZPJ 2026-11-10「全部带入」): the first becomes the main box, later ones are added beside it.
      const have = [d[key], ...(Array.isArray(d[extraKey]) ? d[extraKey] : [])].filter(Boolean);
      if (have.some(x => Number(x.start_time) === lo && Number(x.end_time) === hi)) { keptOnly.push(label + '已有同一个'); continue; }
      const nb = { start_time: lo, end_time: hi, low: Math.min(...inside.map(x => Number(x.low))), high: Math.max(...inside.map(x => Number(x.high))), note: String(b.note || ''),
        id: 'box-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8) };
      if (d[key]) d[extraKey] = [...(Array.isArray(d[extraKey]) ? d[extraKey] : []), nb]; else d[key] = nb;
      boxes.push(label);
    }
    const meta = d.research_meta = d.research_meta || {};
    meta.linked_samples = [...new Set([...linkedOf(s), name])];
    // Direction follows the brought-in sample unless one was picked by hand (ZPJ 2026-11-10); a conflict is only reported.
    let dirNote = '';
    const rowDir = ['long', 'short'].includes(row.direction) ? row.direction : null, e = s.evolution || {};
    if (rowDir && e.evolution_direction_source !== 'manual') {
      e.evolution_direction = rowDir; e.evolution_direction_source = 'manual';
      const f = root.document?.getElementById('directionField'); if (f) f.value = rowDir;
      dirNote = '；演变方向随它设为' + (rowDir === 'long' ? '多头' : '空头');
    } else if (rowDir && e.evolution_direction && e.evolution_direction !== rowDir) {
      dirNote = '；注意：它是' + (rowDir === 'long' ? '多头' : '空头') + '，和本案例方向不同';
    }
    R?.setDirty?.(true);
    if (opts.quiet) return { name, pens, boxes, keptOnly, skipped, dirNote };
    R?.drawAnnotations?.();
    renderPanel();
    const got = [pens ? pens + ' 条均线笔' : '', ...boxes].filter(Boolean).join('、');
    toast((got ? '已带入 ' + got + '；' : '没有可带入的笔；') + '已关联 ' + name + (keptOnly.length ? '（' + keptOnly.join('，') + '，只做关联）' : '') + (skipped ? '（' + skipped + ' 条笔未带入：角色未分类或K线不在当前行情）' : '') + dirNote);
    return true;
  }

  // 「全部带入」: every listed sample not yet linked, in list order (nearest first); one redraw and one summary.
  function bringAll() {
    const s = st();
    if (!s || s.strategy?.purpose !== 'evolution') return 0;
    const linked = new Set(linkedOf(s));
    const names = relatedSamples(s).slice(0, 12).map(fullName).filter(n => !linked.has(n));
    const done = [];
    for (const n of names) { const r = bringIn(n, { quiet: true }); if (r && typeof r === 'object') done.push(r); }
    if (!done.length) return 0;
    ui()?.drawAnnotations?.();
    renderPanel();
    const pens = done.reduce((a, r) => a + r.pens, 0), boxes = {};
    for (const r of done) for (const b of r.boxes) boxes[b] = (boxes[b] || 0) + 1;
    const got = [pens ? pens + ' 条均线笔' : '', ...Object.entries(boxes).map(([k, v]) => v + ' 个' + k)].filter(Boolean).join('、');
    const skipped = done.reduce((a, r) => a + r.skipped, 0), kept = done.reduce((a, r) => a + r.keptOnly.length, 0);
    const dir = done.map(r => r.dirNote).filter(Boolean);
    toast('全部带入：关联 ' + done.length + ' 个样本' + (got ? '，带入 ' + got : '') + (kept ? '；' + kept + ' 个框已有或不在当前行情，只做关联' : '') +
      (skipped ? '；' + skipped + ' 条笔未带入' : '') + (dir.length ? dir.join('') : ''));
    return done.length;
  }

  async function continueOn(tf) {
    const s = st(), R = ui();
    if (!s || !R?.selectTimeframe || s.strategy?.purpose !== 'evolution') return false;
    const key = activeKey(s);
    if (!key || tf === s.timeframe) return false;
    const list = members(s.samples, key, s.strategy.id, s.contract?.id).sort((a, b) => savedMs(b) - savedMs(a));
    const range = groupRange(list);
    const title = String(s.evolution?.title || list.find(x => x.title)?.title || '');
    // Direction defaults to the case's own (ZPJ 2026-11-10), whether it was picked by hand or suggested automatically.
    const dirOf = x => ['long', 'short'].includes(x?.evolution_direction) ? x.evolution_direction : null;
    const carriedDir = dirOf(s.evolution) || dirOf(list[0]);
    // Drawing from the 已存样本 view switches the pane and resets the editor (title lost); start in 当前样本.
    if (s.rightPane && s.rightPane !== 'current' && R.setRightPane && R.setRightPane('current') === false) return false;
    let jump = null;
    if (range) { const pad = Math.max((range.end - range.start) * 0.6, tfSec(tf) * 40); jump = { visibleRange: { from: range.start - pad, to: range.end + pad } }; }
    const ok = await R.selectTimeframe(tf, jump ? { jump } : {});
    if (!ok) return false;
    const now = st();
    now.evolution.title = title;
    // Kept as a manual choice so the automatic suggestion on this timeframe does not override it; change it in 演变方向.
    if (carriedDir) { now.evolution.evolution_direction = carriedDir; now.evolution.evolution_direction_source = 'manual'; }
    const dirField = root.document?.getElementById('directionField');
    if (dirField && carriedDir) dirField.value = carriedDir;
    now.draft.research_meta = { ...(now.draft.research_meta || {}), event_id: key };
    // app.js copies the 事件编号 form field back into the draft on every redraw (syncDraftFromForm), so fill it too.
    const field = root.document?.getElementById('metaEventId');
    if (field) field.value = key;
    R.renderEvolutionTools?.();
    R.renderSamples?.();
    R.drawAnnotations?.();
    toast('已切到 ' + tf + '：接着标「' + (title || key) + '」，保存后与其他周期归为同一段行情');
    return true;
  }

  // x for any time on the current chart (bars of another timeframe rarely start exactly on this one's bars).
  // Whole-bar coordinates only (this chart build returns 0 for fractional logical positions), interpolated here.
  function xAt(s, t) {
    const bars = s.bars || [], scale = s.chart?.timeScale?.();
    if (!bars.length || !scale?.timeToCoordinate) return null;
    const at = i => { const x = scale.timeToCoordinate(bars[i].time); return x == null ? null : Number(x); };
    const n = bars.length, x0 = at(0), xl = at(n - 1);
    const spacing = n > 1 && x0 != null && xl != null ? (xl - x0) / (n - 1) : 6;
    if (t < Number(bars[0].time)) return x0 == null ? null : x0 - spacing / 2;
    let lo = 0, hi = n - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (Number(bars[mid].time) <= t) lo = mid; else hi = mid - 1; }
    const xlo = at(lo);
    if (xlo == null) return null;
    const step = tfSec(s.timeframe) || 1, frac = Math.max(0, Math.min(1, (t - Number(bars[lo].time)) / step));
    return xlo - spacing / 2 + frac * spacing;
  }

  function drawBands() {
    root.EvolutionParts?.draw?.();
    const svg = root.document?.getElementById('evolutionEventLayer');
    if (!svg) return;
    const s = st();
    const key = activeKey(s);
    if (!s || !key || !s.chart || !s.bars?.length) { svg.innerHTML = ''; return; }
    const others = members(s.samples, key, s.strategy.id, s.contract?.id).filter(x => String(x.timeframe) !== String(s.timeframe));
    const w = svg.clientWidth, h = svg.clientHeight;
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
    const byTf = new Map();
    for (const x of others) { const r = sampleRange(x); if (!r) continue; const tf = String(x.timeframe); const o = byTf.get(tf); byTf.set(tf, o ? { start: Math.min(o.start, r.start), end: Math.max(o.end, r.end) } : r); }
    let html = '', row = 0;
    for (const [tf, r] of [...byTf.entries()].sort((a, b) => tfSec(b[0]) - tfSec(a[0]))) {
      const x1 = xAt(s, r.start), x2 = xAt(s, r.end);
      if (x1 == null || x2 == null) continue;
      const a = Math.max(-2, Math.min(x1, x2)), b = Math.min(w + 2, Math.max(x1, x2));
      if (b <= 0 || a >= w) continue;
      html += '<g class="evo-band"><rect x="' + a + '" y="0" width="' + Math.max(2, b - a) + '" height="' + h + '"></rect>' +
        '<text x="' + (Math.max(a, 0) + 4) + '" y="' + (16 + 14 * row) + '">' + esc(tf) + ' 已标</text></g>';
      row++;
    }
    svg.innerHTML = html;
  }

  function toast(msg) {
    const el = root.document?.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.remove('show'), 3500);
  }

  function onPanelClick(e) {
    if (e.target.closest?.('[data-evo-bring-all]')) { bringAll(); return; }
    const bring = e.target.closest?.('[data-evo-bring]');
    if (bring) { bringIn(bring.dataset.evoBring); return; }
    const open = e.target.closest?.('[data-evo-open]'), cont = e.target.closest?.('[data-evo-continue]');
    const s = st();
    if (open && s) {
      if (String(open.dataset.evoOpen) === String(s.editingId)) return;
      const sample = (s.samples || []).find(x => String(x.id) === open.dataset.evoOpen);
      if (sample) void ui()?.openListedSample?.(sample);
    } else if (cont) void continueOn(cont.dataset.evoContinue);
  }

  function bind() { root.document?.getElementById('evolutionEventPanel')?.addEventListener('click', onPanelClick); }
  if (root.document?.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', bind); else bind();

  // The other studies' samples arrive after the bars (saved-annotations request); refresh the list then.
  function onSavedAnnotations() { if (st()?.strategy?.purpose === 'evolution') renderPanel(); }

  const api = { eventKey, sampleRange, members, groupRange, currentKey, activeKey, renderPanel, continueOn, drawBands, xAt,
    relatedSamples, bringIn, bringAll, onSavedAnnotations, ROLE_MAP, TF_SEC };
  root.EvolutionEvent = api;
  if (typeof module !== 'undefined') module.exports = api;
})(typeof window === 'undefined' ? globalThis : window);
