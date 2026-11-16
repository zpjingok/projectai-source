/* 行情演变：一处画、多处存（ZPJ 2026-11-10）。
 * - 一个案例可以有多个入场K线框 / 离场K线框（同一段行情多次进场）：第一个存在 entry_candles / exit_candles，
 *   其余存在 extra_entry_candles / extra_exit_candles。新画的框和已有框大半重叠（≥ 较短那个的一半）= 改那个框；只挨着 / 共用一根K / 少量重叠 = 再加一个（ZPJ 2026-11-15：两组好K挨着画不能互相替换）。
 * - 回调结束点 pullback_end_points（≈ 几条均线同步拐头，不是好K；每个点 = 一个 S-Trend 样本）。
 * - 保存案例时服务端 evolution_sync.py 把各部分同步落档到子研究（好K / 危险K / S-Trend / 入场后演变），
 *   本文件显示「保存时会同步」的预览和保存后的结果。位置信息以行情演变为准；成功 / 失败、备注以子研究为准。
 * app.js 调用：placeBox（画K线框时）、promoteBoxes（同步草稿时）、syncSummary（保存后）；
 * evolution-event.js 调用：renderPanel、draw。 */
(function (root) {
  'use strict';

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ui = () => root.ResearchUI;
  const st = () => ui()?.evolutionEventState?.();
  const EXTRA = { entry_candles: 'extra_entry_candles', exit_candles: 'extra_exit_candles' };
  const NAMES = { entry_candles: '入场K线框（= 好K）', exit_candles: '离场K线框（= 危险K）' };
  const KIND_LABELS = { good_k: '好K', danger_k: '危险K', s_trend: 'S-Trend', post_entry: '入场后演变' };
  const newId = p => p + '-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8);
  const valid = b => b && b.start_time != null && b.end_time != null && b.low != null && b.high != null;
  // "Mostly the same box": the shared time is at least half of the shorter box. Boxes that only touch (share one K) or
  // overlap a little are separate groups; a one-K box is "the same" only as the same K.
  const sameBox = (a, b) => {
    const a1 = Number(a.start_time), a2 = Number(a.end_time), b1 = Number(b.start_time), b2 = Number(b.end_time);
    const shared = Math.min(a2, b2) - Math.max(a1, b1), shorter = Math.min(a2 - a1, b2 - b1);
    if (shorter <= 0) return a1 === b1 && a2 === b2;
    return shared > 0 && shared >= shorter / 2;
  };
  const isEvo = s => s?.strategy?.purpose === 'evolution';

  // A new K-line box: replaces the box it overlaps in time (same id and note), otherwise is added beside the others.
  // Returns the box to store as the primary; the previous primary moves into the extras list.
  function placeBox(key, box, note) {
    const s = st(), d = s?.draft;
    const clean = { start_time: box.start_time, end_time: box.end_time, low: box.low, high: box.high };
    if (!d || !EXTRA[key]) return { ...clean, ...(note ? { note } : {}) };
    const extras = (Array.isArray(d[EXTRA[key]]) ? d[EXTRA[key]] : []).filter(valid);
    const all = [...(valid(d[key]) ? [d[key]] : []), ...extras];
    const hit = all.find(b => sameBox(b, clean));
    const rest = all.filter(b => b !== hit);
    d[EXTRA[key]] = rest.map(b => ({ ...b, id: b.id || newId('box') }));
    return { ...clean, id: hit?.id || newId('box'), note: hit ? String(hit.note || '') : '' };
  }

  // After the primary box was deleted (box toolbar), the first extra takes its place.
  function promoteBoxes(d) {
    if (!d) return;
    for (const [key, extra] of Object.entries(EXTRA)) {
      const list = (Array.isArray(d[extra]) ? d[extra] : []).filter(valid);
      if (!valid(d[key]) && list.length) d[key] = list.shift();
      d[extra] = list;
    }
    if (!Array.isArray(d.pullback_end_points)) d.pullback_end_points = [];
  }

  const boxesOf = (d, key) => [...(valid(d?.[key]) ? [d[key]] : []), ...((d?.[EXTRA[key]]) || []).filter(valid)];
  const points = d => (Array.isArray(d?.pullback_end_points) ? d.pullback_end_points : []).slice().sort((a, b) => Number(a.time) - Number(b.time));

  // Same grouping as evolution_sync.plan (server is the authority; this is only the preview count).
  function preview(d) {
    const segs = d?.ma_segments || [], pts = points(d);
    const trend = segs.filter(x => x.semantic_role === 'evolution_trend_ma').length;
    const sLine = segs.filter(x => x.semantic_role === 'evolution_entry_ma').length;
    const exits = segs.filter(x => x.semantic_role === 'evolution_exit_ma');
    const post = new Set(exits.map(x => { const before = pts.filter(p => Number(p.time) <= Number(x.start_time)); return before.length ? before.at(-1).id : 'none'; }));
    return { good_k: boxesOf(d, 'entry_candles').length, danger_k: boxesOf(d, 'exit_candles').length,
      s_trend: pts.length || (trend || sLine ? 1 : 0), post_entry: post.size };
  }

  // ---- 回调结束点：点一下按钮，再在图上点一根已完成K线 ----
  let pointMode = false, boundChart = null;
  function setPointMode(on) {
    const s = st();
    if (on && s?.rightPane && s.rightPane !== 'current') { toast('先切到「当前样本」再标回调结束点'); on = false; }
    pointMode = Boolean(on) && isEvo(s);
    if (pointMode && s.mode) ui()?.setMode?.(null);
    const btn = root.document?.getElementById('evolutionPullbackPointBtn');
    if (btn) { btn.classList.toggle('active', pointMode); btn.setAttribute('aria-pressed', String(pointMode)); }
    if (pointMode) toast('在图上点回调结束的那根K线（均线同步拐头处）；再按一次按钮或 Esc 结束');
    bindChart();
  }
  function bindChart() {
    const chart = st()?.chart;
    if (!chart || chart === boundChart || !chart.subscribeClick) return;
    boundChart = chart;
    chart.subscribeClick(p => {
      const s = st();
      if (!pointMode || s?.chart !== chart || !isEvo(s)) return;
      if (s.mode) { setPointMode(false); return; }   // another tool took over
      if (p?.time == null) return;
      const bar = (s.bars || []).find(b => Number(b.time) === Number(p.time));
      if (!bar || bar.is_complete !== true) { toast('请点已完成的K线'); return; }
      const d = s.draft;
      d.pullback_end_points = points(d);
      if (d.pullback_end_points.some(x => Number(x.time) === Number(bar.time))) { toast('这根K线已经标了回调结束点'); return; }
      ui()?.pushDraftUndo?.('回调结束点');   // ⌘Z takes it back (ZPJ 2026-11-16)
      d.pullback_end_points.push({ id: newId('pullback'), time: bar.time, note: '' });
      d.pullback_end_points.sort((a, b) => Number(a.time) - Number(b.time));
      ui()?.setDirty?.(true);
      ui()?.drawAnnotations?.();
      ui()?.renderEvolutionTools?.();
      toast('已标回调结束点 ' + (ui()?.timeLabel?.(bar.time) || ''));
    });
  }

  function removePart(kind, id) {
    const s = st(), d = s?.draft;
    if (!d) return;
    ui()?.pushDraftUndo?.(kind === 'point' ? '删除回调结束点' : '删除K线框');
    if (kind === 'point') d.pullback_end_points = points(d).filter(x => String(x.id) !== String(id));
    else {
      const key = kind;
      if (valid(d[key]) && String(d[key].id || 'primary') === String(id)) d[key] = null;
      else d[EXTRA[key]] = (d[EXTRA[key]] || []).filter(x => String(x.id) !== String(id));
      promoteBoxes(d);
    }
    ui()?.setDirty?.(true);
    ui()?.drawAnnotations?.();
    ui()?.renderEvolutionTools?.();
  }

  function setHtml(el, html) { if (el._evoHtml !== html) { el.innerHTML = html; el._evoHtml = html; } }

  function renderPanel() {
    const el = root.document?.getElementById('evolutionPartsPanel');
    const s = st();
    if (!el) return;
    if (!isEvo(s) || !s.contract) { el.hidden = true; return; }
    el.hidden = false;
    const d = s.draft || {}, label = t => esc(ui()?.timeLabel?.(t) || t);
    const list = (key) => boxesOf(d, key).map((b, i) => '<span class="evo-part">' + (i + 1) + '. ' + label(b.start_time) +
      (String(b.start_time) !== String(b.end_time) ? ' ~ ' + label(b.end_time) : '') +
      '<button type="button" data-evo-del="' + key + '" data-id="' + esc(b.id || 'primary') + '" title="删除这个框">✕</button></span>').join('');
    const pts = points(d).map((p, i) => '<span class="evo-part">' + (i + 1) + '. ' + label(p.time) +
      '<button type="button" data-evo-del="point" data-id="' + esc(p.id) + '" title="删除这个点">✕</button></span>').join('');
    const pv = preview(d), dir = s.evolution?.evolution_direction;
    const counts = Object.entries(pv).filter(([, n]) => n).map(([k, n]) => KIND_LABELS[k] + ' ' + n).join(' · ');
    const syncLine = !counts ? '<span class="tool-help">画了框、笔或回调结束点后，保存时会同步到对应的子研究。</span>'
      : dir ? '<span class="evo-sync">保存时同步到子研究：' + esc(counts) + '</span>'
        : '<span class="evo-need">还没定演变方向（多 / 空），保存时不会同步到子研究。</span>';
    setHtml(el, '<div class="evo-head"><strong>本案例的框和点</strong></div>' +
      (boxesOf(d, 'entry_candles').length ? '<div class="evo-parts"><b>' + NAMES.entry_candles + '</b>' + list('entry_candles') + '</div>' : '') +
      (boxesOf(d, 'exit_candles').length ? '<div class="evo-parts"><b>' + NAMES.exit_candles + '</b>' + list('exit_candles') + '</div>' : '') +
      (pts ? '<div class="evo-parts"><b>回调结束点（= S-Trend）</b>' + pts + '</div>' : '') +
      '<div class="tool-help">K线框：新画的和已有框大半重叠 = 改那个框；挨着画 / 少量重叠 = 再加一个。</div>' + syncLine);
  }

  // Extra boxes and pullback points on the chart (the primary boxes are drawn by app.js).
  function draw() {
    const svg = root.document?.getElementById('evolutionPartsLayer');
    if (!svg) return;
    const s = st();
    if (!isEvo(s) || !s.chart || !s.candle || (s.rightPane && s.rightPane !== 'current')) { svg.innerHTML = ''; return; }
    bindChart();
    const w = svg.clientWidth, h = svg.clientHeight, scale = s.chart.timeScale();
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
    const xOf = t => { const x = scale.timeToCoordinate(t); return x == null ? null : Number(x); };
    const half = (() => { const b = s.bars || []; if (b.length < 2) return 4; const a = xOf(b.at(-2).time), z = xOf(b.at(-1).time); return a == null || z == null ? 4 : Math.max(2, (z - a) / 2); })();
    let html = '';
    for (const [key, cls, name] of [['entry_candles', 'entry', '入场K'], ['exit_candles', 'exit', '离场K']]) {
      boxesOf(s.draft, key).forEach((b, i) => {
        if (i === 0) return;   // primary: app.js
        const x1 = xOf(b.start_time), x2 = xOf(b.end_time), y1 = s.candle.priceToCoordinate(Number(b.high)), y2 = s.candle.priceToCoordinate(Number(b.low));
        if (x1 == null || x2 == null || y1 == null || y2 == null) return;
        const a = Math.min(x1, x2) - half, z = Math.max(x1, x2) + half;
        html += '<g class="evo-xbox ' + cls + '"><rect x="' + a + '" y="' + Math.min(y1, y2) + '" width="' + (z - a) + '" height="' + Math.max(2, Math.abs(y2 - y1)) + '"></rect>' +
          '<text x="' + a + '" y="' + (Math.min(y1, y2) - 3) + '">' + name + (i + 1) + '</text></g>';
      });
    }
    points(s.draft).forEach((p, i) => {
      const x = xOf(p.time);
      if (x == null || x < 0 || x > w) return;
      html += '<g class="evo-point"><line x1="' + x + '" x2="' + x + '" y1="0" y2="' + h + '"></line><text x="' + (x + 3) + '" y="' + (h - 40) + '">回调结束' + (i + 1) + '</text></g>';
    });
    svg.innerHTML = html;
  }

  // Appended to the save toast: what was filed into the sub-studies.
  function syncSummary(result) {
    const r = result?.sync;
    if (!r) return '';
    if (r.skipped === 'no_direction') return '；未定方向，没有同步到子研究';
    const n = k => (r[k] || []).length;
    const parts = [n('created') && '新增 ' + n('created'), n('updated') && '更新 ' + n('updated'), n('deleted') && '删除 ' + n('deleted'), n('linked') && n('linked') + ' 处已是带入的原样本、不另存'].filter(Boolean);
    const err = (r.errors || []).length;
    if (err) console.warn('[行情演变同步]', r.errors);
    return (parts.length ? '；子研究同步：' + parts.join('、') : '') + (err ? '；' + err + ' 处同步失败（详情见浏览器控制台）' : '');
  }

  function toast(msg) {
    const el = root.document?.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.remove('show'), 3500);
  }

  function bind() {
    const doc = root.document;
    doc?.getElementById('evolutionPartsPanel')?.addEventListener('click', e => {
      const del = e.target.closest?.('[data-evo-del]');
      if (del) removePart(del.dataset.evoDel, del.dataset.id);
    });
    doc?.getElementById('evolutionPullbackPointBtn')?.addEventListener('click', () => setPointMode(!pointMode));
    doc?.addEventListener('keydown', e => { if (e.key === 'Escape' && pointMode) setPointMode(false); });
  }
  if (root.document?.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', bind); else if (root.document) bind();

  const api = { placeBox, promoteBoxes, preview, renderPanel, draw, syncSummary, setPointMode, removePart, boxesOf, isPointMode: () => pointMode };
  root.EvolutionParts = api;
  if (typeof module !== 'undefined') module.exports = api;
})(typeof window === 'undefined' ? globalThis : window);
