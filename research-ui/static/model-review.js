(function (root) {
  'use strict';

  // Model Review mode (模型复盘): live-monitor signals reviewed blind in the workbench's own chart.
  // The queue replaces the contract list, the judgment panel replaces the right pane. Cards, judgments and
  // filing live on the server (model_review.py). Pens and Esc are the workbench's own; filing (S) comes in P6.
  const POLL_MS = 5 * 60 * 1000;
  const DRAW_STRATEGY = 'STR-V2-0012';   // entry-MA strategy, so pens 1/2/3 are available while reviewing
  const LABELS = { good: ['Good', '好'], bad: ['Bad', '差'], soso: ['So-so', '一般'] };
  // Reason chips; each names the run layer it most likely points at.
  const REASONS = {
    good: [['Multi-MA sync turn', '多均线同步拐头', 'sync'], ['Clean pullback', '回踩到位', 's1'], ['Macro with trend', '大周期顺势', 'f0'], ['Decisive bar', 'K线干脆', 'kbar'], ['Early position', '位置早', 's3']],
    bad: [['Long wicks', '影线毛刺多', 'kbar'], ['Prior high close', '前高压制', null], ['Sluggish', '拖沓', 'sync'], ['Too late', '位置太晚', 's3'], ['MAs tangled', '均线缠绕', 'f2'], ['Macro flattening', '大周期走平', 'f0']],
  };
  const EXIT_NAMES = { sl_normal: '止损/锁利线', sl_gap: '跳空止损', sl_intrabar_retrace: '柱内回撤', mfe_decel_exit: 'MFE 减速止盈',
    trailing_profit_stop: '移动锁利', time: '持满根数', open: '持仓中' };
  const state = { on: false, list: null, error: null, filters: { dir: 'all', status: 'todo', symbol: 'all', pair: 'all', pos: 'all' },
    curId: null, card: null, loadingId: null, saving: false, timer: null, custom: loadCustom(),
    // Two charts: the main one (drawn on) and the small one. mainIsMicro=false after T swaps the macro TF into the main chart.
    macroIdx: 0, mainIsMicro: true, macroOpen: true, drafts: {},
    // P6: re-marked entry per card (R), filing choices per card, Esc backup for ⌘Z, help / ledger panels
    remark: {}, file: {}, escBackup: null, helpOpen: false, strategies: null, remarkArmed: false,
    ledgerRows: [], ledgerBySignal: {}, showPos: true, ledgerPage: false, ledgerData: null, ledgerError: null };
  const TF_SEC = { '1m': 60, '3m': 180, '5m': 300, '10m': 600, '15m': 900, '30m': 1800, '60m': 3600, '120m': 7200, '240m': 14400, '1d': 86400 };

  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmtR = r => (r == null || !Number.isFinite(Number(r))) ? '—' : `${r >= 0 ? '+' : ''}${Number(r).toFixed(2)}R`;
  // Bar times are Beijing wall-clock stored as UTC seconds, so format them as UTC (no extra +8h).
  const fmtT = ts => { const d = new Date(Number(ts) * 1000), p = n => String(n).padStart(2, '0'); return `${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`; };
  const wallDt = ts => { if (ts == null) return ''; const d = new Date(Number(ts) * 1000); return Number.isNaN(d.getTime()) ? '' : d.toISOString().replace('T', ' ').slice(0, 16); };
  const shortName = s => String(s || '').replace('加权指数', '');
  const pairText = c => (c.pairs || []).map(p => p.macro_tf).join('·') + ' → ' + c.micro_tf;

  function loadCustom() {
    try { const v = JSON.parse(root.localStorage?.getItem('model-review-custom-reasons') || 'null'); if (v && Array.isArray(v.good) && Array.isArray(v.bad)) return v; } catch (_) {}
    return { good: [], bad: [] };
  }
  function saveCustom() { try { root.localStorage?.setItem('model-review-custom-reasons', JSON.stringify(state.custom)); } catch (_) {} }
  function toast(msg) { const el = $('toast'); if (!el) return; el.textContent = msg; el.classList.add('show'); clearTimeout(toast.timer); toast.timer = setTimeout(() => el.classList.remove('show'), 3200); }

  async function api(path, options = {}) {
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 30000);
    try {
      const r = await fetch(path, { ...options, signal: controller.signal, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } });
      let body = null; try { body = await r.json(); } catch (_) {}
      if (!r.ok) throw new Error(String(r.status) + (body?.error ? ': ' + body.error : ''));
      return body;
    } finally { clearTimeout(timer); }
  }

  // ---- list & filters ----------------------------------------------------
  function visible() {
    const f = state.filters, cards = state.list?.cards || [];
    return cards.filter(c => (f.dir === 'all' || c.direction === f.dir)
      && (f.status === 'all' || c.status === f.status || c.id === state.curId)
      && (f.symbol === 'all' || c.symbol === f.symbol)
      && (f.pair === 'all' || (c.pairs || []).some(p => p.macro_tf + '→' + c.micro_tf === f.pair))
      && (f.pos === 'all' || (f.pos === 'none' ? !position(c) : position(c)?.status === f.pos)));
  }

  async function refreshList({ silent = false } = {}) {
    try { state.list = await api('/api/model-review/cards'); state.error = null; }
    catch (err) { state.error = '模型复盘列表读取失败：' + err.message; if (!silent) toast(state.error); }
    try {
      const led = await api('/api/live-monitor/ledger');
      state.ledgerRows = led?.rows || [];
      state.ledgerBySignal = Object.fromEntries(state.ledgerRows.filter(r => r.signal_id).map(r => [r.signal_id, r]));
    } catch (_) { /* the queue still works without the ledger */ }
    renderBadge(); if (state.on) renderQueue();
  }

  function renderBadge() {
    const badge = $('modelReviewBadge');
    if (!badge) return;
    const todo = (state.list?.cards || []).filter(c => c.status === 'todo').length;
    badge.hidden = !todo; badge.textContent = String(todo);
    badge.className = 'live-monitor-badge' + (todo ? ' has-unreviewed' : '');
  }

  function renderQueue() {
    const el = $('modelReviewQueue');
    if (!el) return;
    const all = state.list?.cards || [], f = state.filters, rows = visible();
    const count = fn => all.filter(fn).length;
    const seg = (key, val, en, zh, n) => `<button type="button" class="${f[key] === val ? 'active' : ''}" data-mr-filter="${key}" data-mr-value="${val}">${en} <span class="mr-zh">${zh}</span>${n == null ? '' : ` <span class="mr-n">${n}</span>`}</button>`;
    const symbols = [...new Set(all.map(c => c.symbol))].sort(), pairs = [...new Set(all.flatMap(c => (c.pairs || []).map(p => p.macro_tf + '→' + c.micro_tf)))].sort();
    let h = `<div class="mr-queue-head"><strong>Queue <span class="mr-zh">队列</span></strong><span><button type="button" class="quiet-btn" data-mr-act="ledger-page" title="虚拟持仓整页看板">📈 虚拟持仓</button><button type="button" class="quiet-btn" data-mr-act="refresh" title="刷新">↻</button></span></div>
      ${state.error ? `<div class="mr-error" role="alert">${esc(state.error)}</div>` : ''}
      ${ledgerSummary()}
      <label class="mr-hint"><input type="checkbox" data-mr-showpos ${state.showPos ? 'checked' : ''}> 显示虚拟持仓 / 盈亏 <span class="mr-zh">（会提前看到结果，想盲判就关掉）</span></label>
      <div class="mr-seg">${seg('pos', 'all', 'All', '全部', null)}${seg('pos', 'open', 'Open', '持仓中', count(c => position(c)?.status === 'open'))}${seg('pos', 'closed', 'Closed', '已平', count(c => position(c)?.status === 'closed'))}${seg('pos', 'none', 'None', '未入账', count(c => !position(c)))}</div>
      <div class="mr-seg">${seg('dir', 'all', 'All', '全部', all.length)}${seg('dir', 'long', 'Long', '多', count(c => c.direction === 'long'))}${seg('dir', 'short', 'Short', '空', count(c => c.direction === 'short'))}</div>
      <div class="mr-seg">${seg('status', 'todo', 'To judge', '未判', count(c => c.status === 'todo'))}${seg('status', 'judged', 'Judged', '已判', count(c => c.status === 'judged'))}${seg('status', 'filed', 'Filed', '已存', count(c => c.status === 'filed'))}${seg('status', 'all', 'All', '全部', null)}</div>
      <select data-mr-select="symbol"><option value="all">All symbols 全部品种</option>${symbols.map(s => `<option value="${esc(s)}" ${f.symbol === s ? 'selected' : ''}>${esc(s.replace('KQ.i@', ''))} ${esc(shortName(all.find(c => c.symbol === s)?.name))}</option>`).join('')}</select>
      <select data-mr-select="pair"><option value="all">All TF pairs 全部周期对</option>${pairs.map(p => `<option value="${esc(p)}" ${f.pair === p ? 'selected' : ''}>${esc(p)}</option>`).join('')}</select>
      <div class="mr-hint">One row = one event (same symbol + bar + side merged). <span class="mr-zh">一行 = 一个事件（同品种同K同方向合并）。</span></div>`;
    let day = '';
    for (const c of rows) {
      const d = wallDt(c.signal_time).slice(0, 10);
      if (d !== day) { day = d; h += `<div class="mr-date">${esc(day)}</div>`; }
      const res = state.showPos ? positionBadge(c) : '';
      h += `<button type="button" class="mr-row ${c.id === state.curId ? 'active' : ''} ${c.id === state.loadingId ? 'loading' : ''}" data-mr-card="${esc(c.id)}">
        <span class="mr-time">${esc(wallDt(c.signal_time).slice(11))}</span>
        <span class="mr-name"><b>${esc(shortName(c.name))}</b> <span class="lm-tag ${c.direction === 'long' ? 'lm-long' : 'lm-short'}">${c.direction === 'long' ? '多' : '空'}</span><br><span class="mr-pair">${esc(pairText(c))}</span></span>
        <span class="mr-state"><span class="mr-dot ${c.label || ''}"></span>${c.status === 'filed' ? ' ✓' : ''}<br>${res}</span></button>`;
    }
    if (!rows.length) h += `<div class="empty-copy">${state.list ? '当前筛选下没有事件 · Nothing for this filter' : '正在读取…'}</div>`;
    el.innerHTML = h;
  }

  // ---- card ----------------------------------------------------------------
  async function openCard(id) {
    if (!id || state.loadingId || state.saving) return false;
    if (id !== state.curId && root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
    state.loadingId = id; renderQueue();
    try {
      const card = await api('/api/model-review/cards/' + encodeURIComponent(id));
      if (state.loadingId !== id) return false;
      const ok = await root.ResearchUI?.loadModelReviewCard?.(card, card.datasets.micro, { strategyId: DRAW_STRATEGY });
      if (ok === false) throw new Error('图表载入失败');
      state.curId = id; state.card = card;
      Object.assign(state, { macroIdx: 0, mainIsMicro: true, drafts: {}, escBackup: null, remarkArmed: false });
      if (!Object.prototype.hasOwnProperty.call(state.remark, id) && card.judgment?.remark_entry_time != null) state.remark[id] = card.judgment.remark_entry_time;
      renderMacro(); applyMine();
      return true;
    } catch (err) { toast('打开卡片失败：' + err.message); return false; }
    finally { if (state.loadingId === id) state.loadingId = null; renderQueue(); renderSide(); renderBanner(); }
  }

  // ---- the two charts: main (drawn on) + small (view only); T swaps them ----
  const macroKey = () => 'macro:' + (state.card?.macros?.[state.macroIdx]?.tf || '');
  function mainView() {
    const c = state.card, k = state.macroIdx;
    return state.mainIsMicro
      ? { key: 'micro', dataset: c.datasets.micro, overlay: true }
      : { key: macroKey(), dataset: c.datasets.macros[k], overlay: false };
  }
  function smallView() {
    const c = state.card, ev = c.event, k = state.macroIdx, m = c.macros[k];
    return state.mainIsMicro
      ? { tf: m?.tf, role: 'macro', dataset: c.datasets.macros[k], decisionTime: ev.decision_time, lastClosedTime: m?.last_closed_time, sec: TF_SEC[m?.tf], triggerTime: ev.signal_time }
      : { tf: ev.micro_tf, role: 'micro', dataset: c.datasets.micro, decisionTime: ev.decision_time, lastClosedTime: c.micro.trigger_time, sec: TF_SEC[ev.micro_tf], triggerTime: ev.signal_time };
  }

  function renderMacro() {
    const box = $('modelReviewMacro');
    if (!box) return;
    const c = state.card;
    box.hidden = !state.on || !c || !(c.macros || []).length;
    if (box.hidden) { root.MacroChartUI?.destroy?.(); box.innerHTML = ''; return; }
    const small = smallView();
    const chips = c.macros.map((m, i) => `<button type="button" class="mr-chip ${i === state.macroIdx ? 'active' : ''}" data-mr-macro="${i}">${esc(m.tf)} ✓ <span class="mr-zh">触发</span></button>`).join('');
    box.innerHTML = `<div class="mr-macro-head">
        <strong>${small.role === 'macro' ? 'Macro 大周期' : 'Micro 小周期（触发周期）'} ${esc(small.tf || '')}</strong>
        <span class="mr-chips">${chips}</span>
        <span class="mr-hint">Main chart 主图: ${esc(state.mainIsMicro ? c.event.micro_tf : c.macros[state.macroIdx].tf)} · pens draw on the main chart 画笔画在主图</span>
        <button type="button" class="quiet-btn" data-mr-act="swap" title="快捷键 T">⇅ Swap 对调 (T)</button>
        <button type="button" class="quiet-btn" data-mr-act="macro-toggle" title="快捷键 ⇧T">${state.macroOpen ? 'Collapse 收起' : 'Show 展开'} (⇧T)</button>
      </div><div id="modelReviewMacroChart" class="mr-macro-chart" ${state.macroOpen ? '' : 'hidden'}></div>`;
    if (!state.macroOpen) { root.MacroChartUI?.destroy?.(); return; }
    const node = $('modelReviewMacroChart');
    if (root.MacroChartUI?.create?.(node)) root.MacroChartUI.setData(small.dataset, small);
  }

  // T: the small chart's TF becomes the main chart (to draw on it); each TF keeps its own draft.
  async function swap() {
    if (!state.card || !(state.card.macros || []).length || state.loadingId || state.saving) return false;
    state.drafts[mainView().key] = root.ResearchUI?.modelReviewDraft?.();
    state.mainIsMicro = !state.mainIsMicro;
    const v = mainView();
    const ok = await root.ResearchUI?.loadModelReviewCard?.(state.card, v.dataset, { draft: state.drafts[v.key] || null, overlay: v.overlay });
    if (ok === false) { state.mainIsMicro = !state.mainIsMicro; toast('对调失败'); return false; }
    renderMacro(); renderBanner(); renderGates(); applyMine();
    return true;
  }

  async function selectMacro(i) {
    if (!state.card || i === state.macroIdx || !state.card.macros[i]) return;
    if (!state.mainIsMicro) {  // the macro TF is on the main chart: switch which macro is drawn on
      state.drafts[mainView().key] = root.ResearchUI?.modelReviewDraft?.();
      state.macroIdx = i;
      const v = mainView();
      await root.ResearchUI?.loadModelReviewCard?.(state.card, v.dataset, { draft: state.drafts[v.key] || null, overlay: false });
    } else state.macroIdx = i;
    renderMacro(); renderBanner(); renderGates(); applyMine();
  }

  async function postJudgment(label, extra = {}) {
    const card = state.card;
    if (!card || state.saving) return false;
    const prev = card.judgment || {};
    const remark = Object.prototype.hasOwnProperty.call(state.remark, card.card_id) ? state.remark[card.card_id] : (prev.remark_entry_time ?? null);
    const body = { label, reasons: extra.reasons ?? (prev.label === label ? prev.reasons || [] : []), note: extra.note ?? prev.note ?? '', remark_entry_time: remark };
    state.saving = true; renderSide();
    try {
      const next = await api('/api/model-review/cards/' + encodeURIComponent(card.card_id) + '/judgment', { method: 'POST', body: JSON.stringify(body) });
      if (state.card?.card_id !== card.card_id) return false;
      const wasBlind = !card.revealed;
      state.card = next;
      // Reveal: same frozen datasets, now with the later bars; the pens drawn before judging stay (on both TFs).
      if (wasBlind) {
        const v = mainView();
        await root.ResearchUI?.loadModelReviewCard?.(next, v.dataset, { keepDraft: true, overlay: v.overlay });
        renderMacro();
      }
      applyMine();
      void refreshList({ silent: true });
      return true;
    } catch (err) { toast('保存判断失败：' + err.message); return false; }
    finally { state.saving = false; renderSide(); renderBanner(); }
  }

  function nextCard() {
    const rows = visible().filter(c => c.id !== state.curId && c.status === 'todo');
    if (rows.length) void openCard(rows[0].id); else toast('没有未判断的事件了 · All judged');
  }
  function moveCard(step) {
    const rows = visible(), i = rows.findIndex(c => c.id === state.curId), next = rows[Math.max(0, Math.min(rows.length - 1, i + step))];
    if (next && next.id !== state.curId) void openCard(next.id);
  }

  // ---- R: re-mark the entry (a click on the trigger-TF chart); its result comes from the run's own exit table ----
  function remarkRow(c, time) { return (c?.remark?.rows || []).find(r => r[0] === time) || null; }
  function mineInfo() {
    const c = state.card, t = c ? state.remark[c.card_id] : null;
    if (t == null) return null;
    const row = c.revealed ? remarkRow(c, t) : null;
    return row ? { time: t, exit_time: row[1], exit_price: row[2], R: row[3], reason: row[4], stop0: row[5], risk: row[6] } : { time: t };
  }
  function applyMine() { if (state.card && state.mainIsMicro) root.ResearchUI?.setModelReviewMine?.(mineInfo()); }
  function armRemark() {
    const chart = root.ResearchUI?.mainChart?.();
    if (!state.card || !chart?.subscribeClick) return;
    if (!state.mainIsMicro) { toast('请在触发周期主图上标入场（先按 T 换回）'); return; }
    if (state.remarkArmed) { state.remarkArmed = false; toast('已取消重新标入场'); return; }
    state.remarkArmed = true; toast('R：在主图上点一根K线作为你的入场 · click a bar');
    const handler = p => {
      chart.unsubscribeClick?.(handler);
      if (!state.remarkArmed || !state.card) return;
      state.remarkArmed = false;
      const t = root.ResearchUI?.chartTimeToSeconds ? root.ResearchUI.chartTimeToSeconds(p?.time) : p?.time;
      const c = state.card;
      if (t == null) return;
      if (c.revealed ? !remarkRow(c, t) : t > c.micro.trigger_time) { toast('这根K线不在可重新标的范围内（触发前 100 根到触发后 48 根）'); return; }
      state.remark[c.card_id] = t; applyMine(); renderSide();
      if (c.judgment) void postJudgment(c.judgment.label);
    };
    chart.subscribeClick(handler);
  }
  function clearRemark() { if (!state.card) return; state.remark[state.card.card_id] = null; applyMine(); renderSide(); if (state.card.judgment) void postJudgment(state.card.judgment.label); }

  // ---- drafts per TF (the main chart's live draft + the swapped-out ones) ----
  function tfDrafts() {
    const c = state.card, main = mainView().key, out = [];
    const views = [{ key: 'micro', tf: c.micro.tf, dataset: c.datasets.micro }].concat((c.macros || []).map((m, i) => ({ key: 'macro:' + m.tf, tf: m.tf, dataset: c.datasets.macros[i] })));
    for (const v of views) {
      const d = v.key === main ? root.ResearchUI?.modelReviewDraft?.() : state.drafts[v.key];
      if (d) out.push({ ...v, draft: d });
    }
    return out;
  }
  const isBox = b => b && b.start_time != null && b.end_time != null && Number.isFinite(Number(b.low)) && Number.isFinite(Number(b.high));
  const segsOf = (d, roles) => (d?.ma_segments || []).filter(s => roles.includes(s.semantic_role));

  function marksBlock() {
    const rows = [];
    for (const v of tfDrafts()) {
      const d = v.draft, parts = [];
      const n = (roles, label) => { const k = segsOf(d, roles).length; if (k) parts.push(`${label} ${k}`); };
      n(['trend_context'], '趋势线笔'); n(['pullback_end_evidence'], 'S 线笔'); n(['post_entry_evolution'], '入场后演变笔');
      if (d.main_judgment_time != null) parts.push('回调结束点 ' + fmtT(d.main_judgment_time));
      if (isBox(d.entry_candles)) parts.push('入场K线框');
      if (isBox(d.exit_candles)) parts.push('离场K线框');
      if (parts.length) rows.push(`<div><b>${esc(v.tf)}</b> · ${parts.map(esc).join(' · ')}</div>`);
    }
    const mine = state.card ? state.remark[state.card.card_id] : null;
    if (mine != null) rows.push(`<div><b>你的入场</b> · ${esc(fmtT(mine))} <button type="button" class="quiet-btn" data-mr-act="clear-remark">清除</button></div>`);
    const revealed = Boolean(state.card?.revealed), mode = root.ResearchUI?.currentMode?.() || {};
    const penBtn = (pen, key, label, enabled, active) => `<button type="button" class="mr-chip ${active ? 'active' : ''}" data-mr-pen="${pen}" ${enabled ? '' : 'disabled title="判断后可用"'}><kbd>${key}</kbd> ${label}</button>`;
    const pens = `<div class="mr-chips">${penBtn('entryk', '4', '入场K线框', true, mode.mode === 'entry-candles')}${penBtn('exitk', '5', '离场K线框', revealed, mode.mode === 'exit-candles')}
      ${penBtn('evo', '6', '入场后演变笔', revealed, mode.mode === 'ma-brush' && mode.role === 'post_entry_evolution')}${penBtn('remark', 'R', '重新标入场', true, state.remarkArmed)}</div>
      <div class="mr-hint">1 趋势线笔 · 2 S 线笔 · 3 回调结束点 用图下方的工作台按钮或数字键。</div>`;
    return `<div class="mr-block"><div class="mr-title">Your marks <span class="mr-zh">你的画笔（按周期）</span></div>${rows.join('') || '<div class="mr-hint">还没有画笔。</div>'}${pens}</div>`;
  }

  // your entry (R) and your exit (exit K box on the trigger TF, close of its last bar), in R, next to the model's
  function yourResults(c) {
    if (!c.revealed || !c.model) return '';
    const side = c.event.direction === 'long' ? 1 : -1, mine = mineInfo(), bars = c.datasets.micro.bars || [];
    const ref = mine && mine.R != null
      ? { entry: Number(bars.find(b => b.time === mine.time)?.close), risk: Number(mine.risk), R: Number(mine.R), label: '你的入场' }
      : { entry: Number(c.model.entry), risk: Number(c.model.risk), R: c.model.R == null ? null : Number(c.model.R), label: '模型入场' };
    const micro = tfDrafts().find(v => v.key === 'micro')?.draft, box = micro?.exit_candles;
    let exitHtml = '';
    if (isBox(box) && ref.risk > 0) {
      const last = bars.find(b => b.time === box.end_time);
      if (last && box.end_time > (mine?.time ?? c.micro.trigger_time)) {
        const r = side * (Number(last.close) - ref.entry) / ref.risk;
        exitHtml = `<tr><td>你的离场 (${esc(fmtT(box.end_time))} 收盘)</td><td class="${r >= 0 ? 'up' : 'down'}">${fmtR(r)}</td></tr>
          <tr><td>与${ref.label}的引擎离场相比</td><td>${ref.R == null ? '—' : fmtR(r - ref.R)}</td></tr>`;
      }
    }
    const mineHtml = mine && mine.R != null ? `<tr><td>你的入场 ${esc(fmtT(mine.time))} · 引擎离场 ${esc(EXIT_NAMES[mine.reason] || mine.reason || '')}</td><td class="${mine.R >= 0 ? 'up' : 'down'}">${fmtR(mine.R)}</td></tr>` : '';
    if (!mineHtml && !exitHtml) return '';
    return `<div class="mr-block"><div class="mr-title">Yours <span class="mr-zh">你的入场 / 离场</span></div><table class="lm-pos-table">${mineHtml}${exitHtml}</table></div>`;
  }

  // ---- filing (S): each TF draft is split into the samples each strategy expects ----
  async function strategyIds() {
    if (state.strategies) return state.strategies;
    const list = (await api('/api/strategies')).strategies || [];
    const pick = (pref, fn) => list.find(s => s.id === pref && fn(s)) || list.find(fn) || null;
    state.strategies = {
      ma: pick('STR-V2-0012', s => s.purpose === 'entry' && s.research_object === 'ma')?.id || null,
      kentry: pick('STR-V2-0010', s => s.purpose === 'entry' && s.research_object === 'candles')?.id || null,
      kexit: pick('STR-V2-0013', s => s.purpose === 'exit' && s.research_object === 'candles')?.id || null,
      evo: list.find(s => s.id === 'STR-V2-0014') ? 'STR-V2-0014' : null,   // post-entry evolution is only accepted by 0014
    };
    return state.strategies;
  }
  const KIND_LABEL = { ma: ['入场样本（均线）', 'STR-V2-0012 入场·均线'], kentry: ['入场K线', 'STR-V2-0010 好K'], kexit: ['离场K线', 'STR-V2-0013 危险K'], evo: ['入场后演变', 'STR-V2-0014 均线离场'] };
  function filingRows(c) {
    const rows = [];
    for (const v of tfDrafts()) {
      const d = v.draft;
      if (segsOf(d, ['trend_context', 'pullback_end_evidence']).length) rows.push({ kind: 'ma', ...v });
      if (isBox(d.entry_candles)) rows.push({ kind: 'kentry', ...v });
      if (isBox(d.exit_candles)) rows.push({ kind: 'kexit', ...v });
      if (segsOf(d, ['post_entry_evolution']).length) rows.push({ kind: 'evo', ...v });
    }
    return rows;
  }
  const fileState = c => state.file[c.card_id] || (state.file[c.card_id] = { on: {}, evoState: '', evoBg: true });
  function samplePayload(c, row, f) {
    const d = row.draft, seg = s => ({ id: String(s.id), period: Number(s.period), start_time: s.start_time, end_time: s.end_time, semantic_role: s.semantic_role, note: String(s.note || '') });
    const base = { schema_version: 2, contract_id: c.event.contract_id, timeframe: row.tf, dataset_id: row.dataset.dataset_id, direction: c.event.direction,
      category: 'pending', outcome: 'pending', entry_price_mode: 'close', exit_price_mode: 'close', note: String(c.judgment?.note || '') };
    if (row.kind === 'ma') return { ...base, ma_segments: segsOf(d, ['trend_context', 'pullback_end_evidence']).map(seg), main_judgment_time: d.main_judgment_time ?? null };
    if (row.kind === 'kentry') return { ...base, entry_candles: { ...d.entry_candles }, entry_time: d.entry_time ?? d.entry_candles.end_time };
    if (row.kind === 'kexit') return { ...base, exit_candles: { ...d.exit_candles }, exit_time: d.exit_time ?? d.exit_candles.end_time };
    const bg = f.evoBg ? segsOf(d, ['trend_context']).map(s => ({ ...seg(s), id: 'bg-' + s.id, semantic_role: 'entry_background' })) : [];
    return { ...base, post_entry_evolution: { state: f.evoState, direction_mode: 'auto', linked_entry: null },
      ma_segments: segsOf(d, ['post_entry_evolution']).map(seg).concat(bg) };
  }
  function filingBlock(c) {
    if (!c.revealed) return '';
    const j = c.judgment, f = fileState(c), rows = filingRows(c), ids = state.strategies || {};
    const negative = j?.label === 'bad' && state.remark[c.card_id] == null;
    let h = '';
    for (const row of rows) {
      const key = row.kind + '|' + row.key, blocked = (negative && (row.kind === 'ma' || row.kind === 'kentry')) || !ids[row.kind];
      if (blocked) f.on[key] = false;
      const [what, where] = KIND_LABEL[row.kind];
      h += `<label class="mr-file-row ${blocked ? 'off' : ''}"><input type="checkbox" data-mr-file="${esc(key)}" ${f.on[key] ? 'checked' : ''} ${blocked ? 'disabled' : ''}>
        <span>${what} · ${esc(row.tf)} → ${where}${!ids[row.kind] ? ' <span class="down">（找不到这个策略）</span>' : ''}${negative && (row.kind === 'ma' || row.kind === 'kentry') ? '<span class="mr-hint"> 判差且没标更好入场 → 只留作反例</span>' : ''}</span></label>`;
      if (row.kind === 'evo') h += `<div class="mr-radios">演变状态（必选）：${[['healthy', '良性'], ['adverse', '劣性'], ['uncertain', '暂不确定']].map(([k, zh]) => `<label><input type="radio" name="mrEvoState" value="${k}" ${f.evoState === k ? 'checked' : ''}> ${zh}</label>`).join(' ')}
        <label><input type="checkbox" data-mr-evo-bg ${f.evoBg ? 'checked' : ''}> 带上趋势线笔当入场背景</label></div>`;
    }
    if (!rows.length) h = '<div class="mr-hint">还没有可存的画笔：画入场（1/2/3 或 4）、离场K线框（5）或入场后演变（6）后会出现在这里。</div>';
    const any = rows.some(r => f.on[r.kind + '|' + r.key]);
    return `<div class="mr-block"><div class="mr-title">File to strategies <span class="mr-zh">存入策略（手动勾选，默认不存）</span></div>${h}
      ${negative ? '<div class="mr-hint down">这张卡判「差」且没标更好的入场：自动留作反例（不进入场策略）。</div>' : ''}
      <button type="button" class="primary-btn" data-mr-act="file" ${any && !state.saving ? '' : 'disabled'}>存入所选 (S)</button>
      ${(c.filings || []).length ? `<div class="mr-hint up">已存：${c.filings.flatMap(x => x.items).map(x => esc(x.strategy_id + ' ' + x.sample_id + ' (' + x.timeframe + ')')).join('，')}</div>` : ''}
      <div class="mr-hint">存入的样本带「来自模型复盘」标记（卡片、版本、信号、你的判断），后续走势默认待判断。</div></div>`;
  }
  async function fileSelected() {
    const c = state.card;
    if (!c) return false;
    if (!c.revealed) { toast('先判断（Q / W / E），再存入策略'); return false; }
    await strategyIds();
    const f = fileState(c), ids = state.strategies, items = [];
    const negative = c.judgment?.label === 'bad' && state.remark[c.card_id] == null;   // kept as a negative, never an entry sample
    for (const row of filingRows(c)) {
      if (!f.on[row.kind + '|' + row.key] || !ids[row.kind]) continue;
      if (negative && (row.kind === 'ma' || row.kind === 'kentry')) continue;
      if (row.kind === 'evo' && !f.evoState) { toast('入场后演变要先选演变状态（良性 / 劣性 / 暂不确定）'); return false; }
      items.push({ strategy_id: ids[row.kind], sample: samplePayload(c, row, f) });
    }
    if (!items.length) { toast('先在右侧勾选要存入的策略'); renderSide(); return false; }
    state.saving = true; renderSide();
    try {
      const res = await api('/api/model-review/cards/' + encodeURIComponent(c.card_id) + '/file', { method: 'POST', body: JSON.stringify({ items }) });
      if (state.card?.card_id === c.card_id) state.card = { ...state.card, filings: res.card?.filings || state.card.filings };
      f.on = {};
      toast('已存入：' + res.saved.map(x => x.strategy_id + ' ' + x.sample_id).join('，'));
      void refreshList({ silent: true });
      return true;
    } catch (err) { toast('存入失败，草稿已保留：' + err.message); return false; }
    finally { state.saving = false; renderSide(); }
  }

  // ---- paper-ledger position of each card (shown on the queue rows; ZPJ 2026-11-09) ----
  // The ledger's own numbers: status, R and the % move from entry to exit (or to the last price while open).
  function position(c) {
    for (const p of c?.pairs || []) {
      const r = state.ledgerBySignal[p.signal_id];
      if (!r) continue;
      const side = r.direction === 'long' ? 1 : -1, entry = Number(r.entry_price);
      const price = Number(r.status === 'closed' ? r.exit_price : r.last_price);
      const pct = entry > 0 && Number.isFinite(price) ? side * (price - entry) / entry * 100 : null;
      return { status: r.status, pct, R: r.ret_r, reason: r.exit_reason };
    }
    return null;
  }
  const fmtPct = v => (v == null || !Number.isFinite(Number(v))) ? '—' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}%`;
  function positionBadge(c) {
    const p = position(c);
    if (!p) return '<span class="mr-pos none">未入账</span>';
    const cls = p.pct == null ? '' : p.pct >= 0 ? 'up' : 'down';
    return p.status === 'open'
      ? `<span class="mr-pos open" title="持仓中 · 浮动 ${fmtR(p.R)}">持仓 <b class="${cls}">${fmtPct(p.pct)}</b></span>`
      : `<span class="mr-pos closed" title="已平仓 · ${esc(EXIT_NAMES[p.reason] || p.reason || '')} · ${fmtR(p.R)}">已平 <b class="${cls}">${fmtPct(p.pct)}</b></span>`;
  }
  // Full-page paper-ledger dashboard (like the mockup's Paper ledger tab) over the workspace; Esc / ✕ returns to the review.
  async function openLedgerPage() {
    state.ledgerPage = true; renderLedgerPage();
    try { state.ledgerData = await api('/api/live-monitor/ledger'); state.ledgerError = null; }
    catch (err) { state.ledgerError = err.message; }
    if (state.ledgerPage) renderLedgerPage();
  }
  function closeLedgerPage() { state.ledgerPage = false; renderLedgerPage(); }
  function renderLedgerPage() {
    const box = $('modelReviewLedgerPage');
    if (!box) return;
    box.hidden = !state.ledgerPage;
    if (box.hidden) { box.innerHTML = ''; return; }
    box.innerHTML = `<div class="mr-ledger-head"><h2>📈 Paper ledger <span class="mr-zh">虚拟持仓看板</span></h2>
        <span class="mr-hint">账本自己的数字（R 不重算）· 这一页能看到结果，想盲判就先在复盘里判断</span>
        <button type="button" class="secondary-btn" data-mr-act="ledger-close">✕ 返回复盘 (Esc)</button></div>
      <div id="modelReviewLedgerBody" class="pl-root">${state.ledgerError ? '<div class="mr-error">虚拟持仓读取失败：' + esc(state.ledgerError) + '</div>' : ''}</div>`;
    if (state.ledgerError) return;
    root.PaperLedgerUI?.render?.($('modelReviewLedgerBody'), state.ledgerData || null, { onOpen: sid => {
      const card = (state.list?.cards || []).find(c => (c.pairs || []).some(p => p.signal_id === sid));
      if (!card) { toast('这笔交易的信号不在当前列表里'); return; }
      closeLedgerPage(); state.filters.status = 'all'; state.filters.pos = 'all';
      if (state.on) void openCard(card.id); else void enter(card.id);
    } });
  }
  function ledgerSummary() {
    const rows = state.ledgerRows, closed = rows.filter(r => r.status === 'closed' && Number.isFinite(Number(r.ret_r)));
    if (!rows.length) return '';
    const wins = closed.filter(r => Number(r.ret_r) > 0).length, sum = closed.reduce((a, r) => a + Number(r.ret_r), 0);
    return `<div class="mr-hint">虚拟持仓 · ${rows.length - closed.length} 持 / ${closed.length} 平 · 胜率 ${closed.length ? (wins / closed.length * 100).toFixed(1) : '—'}% · 合计 ${fmtR(sum)}</div>`;
  }

  function renderBanner() {
    const el = $('modelReviewBanner');
    if (!el) return;
    el.hidden = !state.on || !state.card;
    if (el.hidden) { el.innerHTML = ''; return; }
    const c = state.card, ev = c.event;
    const mainTf = state.mainIsMicro ? ev.micro_tf : c.macros?.[state.macroIdx]?.tf;
    el.innerHTML = `<strong>🧭 ${esc(shortName(ev.name))} · ${esc(ev.micro_tf)}</strong>${state.mainIsMicro ? '' : ` <span class="mr-blind">Main chart 主图 = ${esc(mainTf)} (T 换回)</span>`}
      <span class="lm-tag ${ev.direction === 'long' ? 'lm-long' : 'lm-short'}">${ev.direction === 'long' ? '做多 Long' : '做空 Short'}</span>
      <span>Trigger 触发 ${esc(wallDt(ev.signal_time))} · ${esc(pairText(ev))}</span>
      <span class="${c.revealed ? 'mr-revealed' : 'mr-blind'}">${c.revealed ? 'Revealed 已揭晓' : 'Blind — later bars hidden 盲判中（后续K线已遮住）'}</span>
      <button type="button" class="quiet-btn" data-mr-act="help" title="快捷键 ?">? 快捷键</button>
      <button type="button" class="quiet-btn" data-mr-act="exit">✕ Exit 退出模型复盘</button>${state.helpOpen ? HELP : ''}`;
  }

  function gateTable(c) {
    const m = c.micro || {}, names = c.gate_names || [], raw = m.raw_at || {};
    const RAW = { f0: ['macro_slope', 'macro_curv', 'fan', 'accel'], f1: ['ma60_slope'], f2: ['fan', 'crosses_15'], s3: ['sweet_m20', 'sweet_m10'], conv: ['spread_ma3_10'] };
    return `<details class="mr-block" ${c.revealed ? '' : 'open'}><summary>At the trigger bar <span class="mr-zh">触发柱各层条件</span></summary>
      <div class="mr-hint">${m.gate_scope === 'run43_base_layers' ? 'run 43 base layers only; a later run may add its own. 仅 run 43 基础层；新版本可能另有入场层。' : ''}
        ${m.gates_verified === false ? '<b>Not all base layers pass here — this signal came in through a newer layer.</b> 这里没有全部通过基础层，信号来自新版本加的层。' : ''}</div>
      <table class="lm-pos-table">${names.map(([k, en, zh, rule]) => { const v = (m.gates_at || {})[k]; const vals = (RAW[k] || []).filter(f => raw[f] != null).map(f => `${f} ${raw[f]}`).join(' · ');
        return `<tr title="${esc(rule)}"><td>${esc(en)} <span class="mr-zh">${esc(zh)}</span>${vals ? `<div class="mr-hint">${esc(vals)}</div>` : ''}</td><td>${v == null ? '—' : v ? '<span class="up">✓</span>' : '<span class="down">✗</span>'}</td></tr>`; }).join('')}</table></details>`;
  }

  function resultBlock(c) {
    if (!c.revealed || !c.model) return '<div class="mr-wait">Judge first — then the later bars and the model trade appear. <span class="mr-zh">先判断，之后显示后续K线和模型交易结果。</span></div>';
    const m = c.model;
    const r = m.status === 'open'
      ? `<div class="mr-big">open <span class="mr-zh">持仓中</span> ${fmtR(m.R)}</div><div class="mr-hint">The ledger has not closed it yet; the card refreshes once it does. 账本还没平仓，平仓后卡片会更新。</div>`
      : `<div class="mr-big ${Number(m.R) >= 0 ? 'up' : 'down'}">${fmtR(m.R)}</div>`;
    return `<div class="mr-block"><div class="mr-title">Model trade <span class="mr-zh">模型交易</span> · ${esc(c.version?.label || '')}</div>${r}
      <table class="lm-pos-table"><tr><td>Exit 离场</td><td>${esc(EXIT_NAMES[m.reason] || m.reason || '—')}</td></tr>
      <tr><td>Entry → exit 进 → 出</td><td>${esc(m.entry)} → ${esc(m.exit_price ?? m.last_price ?? '—')}</td></tr>
      <tr><td>Stop 止损 (1R)</td><td>${esc(m.stop0)} (${esc(m.risk)})</td></tr><tr><td>Bars held 持仓根数</td><td>${esc(m.bars_held ?? '—')}</td></tr></table>
      <div class="mr-hint">Source 来源: ${esc(m.source)}${m.exit_time ? ' · exit 平仓 ' + esc(fmtT(m.exit_time)) : ''}</div></div>`;
  }

  function renderSide() {
    const el = $('modelReviewSide');
    if (!el) return;
    const c = state.card;
    if (!c) { el.innerHTML = '<div class="mr-wait">Pick an event on the left. <span class="mr-zh">在左边队列里选一个事件。</span></div>'; return; }
    const j = c.judgment, ev = c.event;
    const KEY = { good: 'Q', bad: 'W', soso: 'E' };
    const btn = k => `<button type="button" class="mr-label ${k} ${j?.label === k ? 'sel' : ''}" data-mr-label="${k}" ${state.saving ? 'disabled' : ''}>${LABELS[k][0]} <kbd>${KEY[k]}</kbd><span class="mr-zh">${LABELS[k][1]}</span></button>`;
    let reasons = '';
    if (j && j.label !== 'soso') {
      const list = REASONS[j.label].concat(state.custom[j.label].map(t => [t, '', null]));
      reasons = `<div class="mr-block"><div class="mr-title">${j.label === 'good' ? 'Why good? <span class="mr-zh">好在哪（可选）</span>' : 'Why bad? <span class="mr-zh">差在哪（可选）</span>'}</div>
        <div class="mr-chips">${list.map(([en, zh, g]) => `<button type="button" class="mr-chip ${(j.reasons || []).includes(en) ? 'active' : ''}" data-mr-reason="${esc(en)}">${esc(en)} ${zh ? `<span class="mr-zh">${esc(zh)}</span>` : ''}${g ? `<span class="mr-gate">→ ${esc((c.gate_names || []).find(x => x[0] === g)?.[2] || g)}</span>` : ''}</button>`).join('')}</div>
        <div class="mr-add"><input id="mrNewReason" type="text" placeholder="Add your own · 自己加一个理由"><button type="button" class="quiet-btn" data-mr-act="add-reason">Add 添加</button></div></div>`;
    }
    el.innerHTML = `<div class="mr-side-top"><div class="mr-card-title">${esc(shortName(ev.name))} <span class="mr-zh">${esc(ev.symbol)}</span></div>
        <div class="mr-hint">${esc(ev.micro_tf)} · ${ev.direction === 'long' ? 'Long 做多' : 'Short 做空'} · ${esc(pairText(ev))} · ${esc(c.version?.label || '')}</div>
        <div class="mr-labels">${btn('good')}${btn('bad')}${btn('soso')}</div></div>
      <div class="mr-side-mid">${reasons}
        <textarea id="mrNote" rows="2" placeholder="Card note (optional) · 本卡备注（可选）" ${j ? '' : 'disabled title="先判断再写备注"'}>${esc(j?.note || '')}</textarea>
        ${marksBlock()}
        ${gateTable(c)}</div>
      <div class="mr-side-bot">${resultBlock(c)}${yourResults(c)}${filingBlock(c)}
        <button type="button" class="primary-btn" data-mr-act="next" ${state.saving ? 'disabled' : ''}>Next → <kbd>Space</kbd> <span class="mr-zh">下一张未判断</span></button></div>`;
    if (c.revealed && !state.strategies) void strategyIds().then(() => renderSide()).catch(() => {});
  }

  // ---- mode on / off -------------------------------------------------------
  // The workbench selects its remembered strategy while starting; wait for that, or it would replace ours.
  async function waitReady() {
    for (let i = 0; i < 120 && root.ResearchUI?.isReady && !root.ResearchUI.isReady(); i++) await new Promise(r => setTimeout(r, 250));
  }

  // ---- gate strips under the main chart (P5): one row per run 43 base layer, one cell per micro bar up to the trigger ----
  let gatesFrame = 0;
  function renderGates() {
    if (gatesFrame) return;
    const raf = root.requestAnimationFrame || (f => setTimeout(f, 16));
    gatesFrame = raf(() => { gatesFrame = 0; drawGates(); syncSideWithDrafts(); });
  }
  // Drawing goes through the workbench; refresh the marks / filing list when the drafts change (not while typing there).
  let draftSig = '';
  function syncSideWithDrafts() {
    if (!state.on || !state.card) return;
    const sig = JSON.stringify(tfDrafts().map(v => [v.key, (v.draft.ma_segments || []).map(s => [s.semantic_role, s.period, s.start_time, s.end_time]),
      v.draft.main_judgment_time, v.draft.entry_candles?.end_time, v.draft.exit_candles?.end_time]));
    if (sig === draftSig) return;
    draftSig = sig;
    if (!$('modelReviewSide')?.contains?.(document.activeElement)) renderSide();
  }
  function drawGates() {
    const box = $('modelReviewGates');
    if (!box) return;
    const c = state.card, chart = root.ResearchUI?.mainChart?.(), bars = root.ResearchUI?.mainBars?.() || [];
    const show = Boolean(state.on && c && state.mainIsMicro && chart && c.micro?.gates);
    box.hidden = !show;
    if (!show) { box.innerHTML = ''; return; }
    const names = c.gate_names || [], g = c.micro.gates, start = c.micro.gate_start_time, trig = c.micro.trigger_time;
    const times = bars.filter(r => r.time >= start && r.time <= trig).map(r => r.time);
    const ts = chart.timeScale(), spacing = Number(ts.options?.().barSpacing) || 6;
    const W = box.clientWidth || 800, priceW = Number(chart.priceScale?.('right')?.width?.()) || 64, plotW = W - priceW;
    const ROW = 9, GAP = 2, rows = names.map(n => n[0]).concat(['all']), H = rows.length * (ROW + GAP) + 4;
    let cells = '', trigX = null;
    times.forEach((time, k) => {
      const x = ts.timeToCoordinate(time);
      if (x == null || !Number.isFinite(Number(x)) || x < -spacing || x > plotW + spacing) return;
      if (time === trig) trigX = Number(x);
      rows.forEach((key, r) => {
        let v;
        if (key === 'all') { const vs = names.map(n => g[n[0]]?.[k]); v = vs.some(z => z == null) ? null : vs.every(z => z === 1) ? 1 : 0; }
        else v = g[key]?.[k];
        const y = r * (ROW + GAP) + (key === 'all' ? 3 : 0);
        cells += `<rect x="${(x - spacing / 2 + 0.4).toFixed(1)}" y="${y}" width="${Math.max(0.8, spacing - 0.8).toFixed(1)}" height="${ROW}" class="${v == null ? 'na' : v ? 'pass' : 'fail'}"/>`;
      });
    });
    const labels = rows.map((key, r) => {
      const n = key === 'all' ? ['all', 'All layers', '全部通过', 'all base layers pass'] : names.find(x => x[0] === key);
      return `<text x="${plotW + 4}" y="${r * (ROW + GAP) + (key === 'all' ? 3 : 0) + 8}" class="${key === 'all' ? 'all' : ''}"><title>${esc(n[1])} · ${esc(n[3] || '')}</title>${esc(n[2])}</text>`;
    }).join('');
    const outline = trigX == null ? '' : `<rect x="${(trigX - spacing / 2).toFixed(1)}" y="-1" width="${spacing.toFixed(1)}" height="${H}" class="trig"/>`;
    box.innerHTML = `<div class="mr-gates-head">Gate strips 条件色条 · run 43 base layers on each bar up to the trigger 每根K线的 run 43 基础层（蓝 = 通过，灰 = 不通过）${c.micro.gates_verified === false ? ' · <b>this signal entered through a newer layer 这条信号来自新版本加的层</b>' : ''}</div>
      <svg class="mr-gates-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><clipPath id="mrGatesClip"><rect x="0" y="-2" width="${plotW}" height="${H + 4}"/></clipPath><g clip-path="url(#mrGatesClip)">${cells}${outline}</g>${labels}</svg>`;
  }

  async function enter(openId = null) {
    await waitReady();
    if (!state.on) {
      if (root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
      state.on = true; applyMode();
      await refreshList();
      clearInterval(state.timer); state.timer = setInterval(() => { if (state.on) void refreshList({ silent: true }); }, POLL_MS);
    }
    if (openId) {
      if ((state.list?.cards || []).some(c => c.id === openId)) { state.filters.status = 'all'; return openCard(openId); }
      toast('这个事件不在当前监控列表里（监控可能已换版本）：' + openId);
    }
    if (state.curId) return true;
    const first = visible().find(c => c.status === 'todo');
    if (first) await openCard(first.id); else { renderSide(); renderBanner(); }
    return true;
  }

  async function exit() {
    if (!state.on) return true;
    if (root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
    clearInterval(state.timer); state.timer = null;
    state.on = false; state.card = null; state.curId = null; state.drafts = {}; state.mainIsMicro = true; applyMode();
    await root.ResearchUI?.exitModelReviewCard?.();
    return true;
  }

  function applyMode() {
    $('workspaceLayout')?.classList.toggle('model-review-mode', state.on);
    document.body?.classList?.toggle('model-review-active', state.on);
    for (const id of ['modelReviewQueue', 'modelReviewSide']) { const el = $(id); if (el) el.hidden = !state.on; }
    const btn = $('modelReviewToggleBtn'); if (btn) { btn.classList.toggle('active', state.on); btn.setAttribute('aria-pressed', String(state.on)); }
    renderQueue(); renderSide(); renderBanner(); renderMacro(); renderGates();
  }

  // Keymap v3 (locked 2026-11-08), only in the mode, never while typing. Registered in the capture phase so keys that mean
  // something else in the workbench (W / E = long / short) are handled here first. 1/2/3, S, Tab, Esc and ⌘Z stay the
  // workbench's own; Esc is backed up so ⌘Z can bring the cleared draft back.
  const PEN_KEYS = { '4': 'entryk', '5': 'exitk', '6': 'evo' };
  function onKey(e) {
    if (state.ledgerPage && e.key === 'Escape') { e.preventDefault?.(); e.stopImmediatePropagation?.(); closeLedgerPage(); return; }
    if (state.ledgerPage) return;
    if (!state.on || !state.card || e.isComposing || e.keyCode === 229) return;
    const tag = String(e.target?.tagName || '').toLowerCase();
    if (['input', 'textarea', 'select'].includes(tag) || e.target?.isContentEditable) return;
    const k = String(e.key || '').toLowerCase(), stop = () => { e.preventDefault?.(); e.stopImmediatePropagation?.(); };
    if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && k === 'z') {
      const d = root.ResearchUI?.modelReviewDraft?.();
      if (state.escBackup && d && !root.ResearchUI?.draftHasAnnotations?.(d)) {
        stop(); root.ResearchUI?.restoreModelReviewDraft?.(state.escBackup); state.escBackup = null;
        toast('已找回 Esc 清空前的画笔 · restored'); renderSide();
      }
      return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
    if (k === 'escape') {
      const d = root.ResearchUI?.modelReviewDraft?.();
      if (d && root.ResearchUI?.draftHasAnnotations?.(d)) state.escBackup = d;   // the workbench then clears; ⌘Z restores
      return;
    }
    if (k === 'q' || k === 'w' || k === 'e') { stop(); void postJudgment({ q: 'good', w: 'bad', e: 'soso' }[k]); return; }
    if (k === 'r') { stop(); armRemark(); return; }
    if (PEN_KEYS[k]) {
      stop();
      if (k !== '4' && !state.card.revealed) { toast('判断后才能用 5 / 6 号笔'); return; }
      root.ResearchUI?.startModelReviewPen?.(PEN_KEYS[k]);
      return;
    }
    if (k === 't' || e.code === 'KeyT') { stop(); if (e.shiftKey) { state.macroOpen = !state.macroOpen; renderMacro(); } else void swap(); return; }
    if (e.key === ' ' || e.code === 'Space') { stop(); nextCard(); return; }
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { stop(); moveCard(1); return; }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { stop(); moveCard(-1); return; }
    if (e.key === '?') { stop(); state.helpOpen = !state.helpOpen; renderBanner(); }
  }
  const HELP = `<div class="mr-help"><b>快捷键 Keys</b> · Q 好 · W 差 · E 一般 · 1 趋势线笔 · 2 S 线笔 · 3 回调结束点 · 4 入场K线框 · R 重新标入场（点一根K线）·
    判断后：5 离场K线框 · 6 入场后演变笔 · S 存入所选 · ⌘Z 撤销（Esc 清空后也能找回）· Esc 清空草稿 · Tab 显示已标注 ·
    Space 下一张未判断 · ← → 上一张 / 下一张 · T 对调主副图 · ⇧T 收起副图 · ? 本说明。多空自动判断，没有方向键。</div>`;

  function bindEvents() {
    $('modelReviewToggleBtn')?.addEventListener('click', () => { void (state.on ? exit() : enter()); });
    $('modelReviewQueue')?.addEventListener('click', e => {
      const f = e.target.closest('[data-mr-filter]');
      if (f) { state.filters[f.dataset.mrFilter] = f.dataset.mrValue; renderQueue(); return; }
      const card = e.target.closest('[data-mr-card]');
      if (card) { void openCard(card.dataset.mrCard); return; }
      if (e.target.closest('[data-mr-act="refresh"]')) void refreshList();
      else if (e.target.closest('[data-mr-act="ledger-page"]')) void openLedgerPage();
    });
    $('modelReviewQueue')?.addEventListener('change', e => {
      const s = e.target.closest('[data-mr-select]');
      if (s) { state.filters[s.dataset.mrSelect] = s.value; renderQueue(); return; }
      if (e.target.hasAttribute?.('data-mr-showpos')) { state.showPos = e.target.checked; renderQueue(); }
    });
    $('modelReviewSide')?.addEventListener('click', e => {
      const l = e.target.closest('[data-mr-label]');
      if (l) { void postJudgment(l.dataset.mrLabel); return; }
      const r = e.target.closest('[data-mr-reason]');
      if (r && state.card?.judgment) {
        const cur = state.card.judgment.reasons || [], v = r.dataset.mrReason;
        void postJudgment(state.card.judgment.label, { reasons: cur.includes(v) ? cur.filter(x => x !== v) : [...cur, v] });
        return;
      }
      const pen = e.target.closest('[data-mr-pen]')?.dataset.mrPen;
      if (pen) { if (pen === 'remark') armRemark(); else root.ResearchUI?.startModelReviewPen?.(pen); renderSide(); return; }
      const act = e.target.closest('[data-mr-act]')?.dataset.mrAct;
      if (act === 'next') nextCard();
      else if (act === 'file') void fileSelected();
      else if (act === 'clear-remark') clearRemark();
      else if (act === 'add-reason' && state.card?.judgment) {
        const v = String($('mrNewReason')?.value || '').trim(), label = state.card.judgment.label;
        if (!v || label === 'soso') return;
        if (!state.custom[label].includes(v)) { state.custom[label].push(v); saveCustom(); }
        const cur = state.card.judgment.reasons || [];
        void postJudgment(label, { reasons: cur.includes(v) ? cur : [...cur, v] });
      }
    });
    $('modelReviewSide')?.addEventListener('change', e => {
      if (e.target.id === 'mrNote' && state.card?.judgment) { void postJudgment(state.card.judgment.label, { note: e.target.value }); return; }
      if (!state.card) return;
      const f = fileState(state.card);
      if (e.target.dataset?.mrFile) { f.on[e.target.dataset.mrFile] = e.target.checked; renderSide(); }
      else if (e.target.name === 'mrEvoState') { f.evoState = e.target.value; renderSide(); }
      else if (e.target.hasAttribute?.('data-mr-evo-bg')) { f.evoBg = e.target.checked; }
    });
    $('modelReviewBanner')?.addEventListener('click', e => {
      if (e.target.closest('[data-mr-act="exit"]')) void exit();
      else if (e.target.closest('[data-mr-act="help"]')) { state.helpOpen = !state.helpOpen; renderBanner(); }
    });
    $('modelReviewMacro')?.addEventListener('click', e => {
      const chip = e.target.closest('[data-mr-macro]');
      if (chip) { void selectMacro(Number(chip.dataset.mrMacro)); return; }
      const act = e.target.closest('[data-mr-act]')?.dataset.mrAct;
      if (act === 'swap') void swap();
      else if (act === 'macro-toggle') { state.macroOpen = !state.macroOpen; renderMacro(); }
    });
    $('modelReviewLedgerPage')?.addEventListener('click', e => { if (e.target.closest('[data-mr-act="ledger-close"]')) closeLedgerPage(); });
    root.addEventListener?.('keydown', onKey, true);   // capture: before the workbench's own key handlers
  }

  root.ModelReviewUI = {
    enter, exit, openCard, refreshList, visible, state,
    // S inside the mode (the workbench's save shortcut hands over here): file the selected samples of this card.
    fileFromWorkbench() { void fileSelected(); return false; },
    fileSelected, armRemark, mineInfo, filingRows, samplePayload, tfDrafts, position, openLedgerPage, closeLedgerPage,
    onCardLeft() { state.card = null; state.curId = null; state.drafts = {}; state.mainIsMicro = true; renderQueue(); renderSide(); renderBanner(); renderMacro(); renderGates(); },
    swap, selectMacro, onKey, renderGates, drawGates,
  };

  // http://127.0.0.1:8780/#model-review opens the mode; #model-review/<card id> also opens that card
  // (the mockup links here). Waits until the workbench has loaded its contracts.
  function hashTarget() {
    const m = /^#model-review(?:\/([A-Za-z0-9_]+))?$/.exec(root.location?.hash || '');
    return m ? { id: m[1] || null } : null;
  }
  function startFromHash() {
    if (root.location?.hash === '#paper-ledger') { void waitReady().then(() => { void refreshList({ silent: true }); void openLedgerPage(); }); return; }
    const target = hashTarget();
    if (target) void enter(target.id);   // enter() waits until the workbench has finished starting
  }
  function start() {
    bindEvents(); void refreshList({ silent: true }); startFromHash();
    root.addEventListener?.('hashchange', () => startFromHash());
  }
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  }
})(typeof window === 'undefined' ? globalThis : window);
