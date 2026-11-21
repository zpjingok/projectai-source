/* Independent bookmarks for saved samples and signal cards; server is the source of truth. */
(function (root) {
  'use strict';
  const $ = id => root.document?.getElementById(id);
  const state = { items: [], loaded: false, loading: false, error: '', active: false, filter: 'all', query: '', pending: new Set() };
  const key = x => x.kind === 'sample' ? JSON.stringify(['sample', String(x.strategy_id), String(x.sample_id)]) : JSON.stringify(['signal', String(x.queue_id || 'live'), String(x.card_id)]);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const has = x => state.keys?.has(key(x)) || false;
  const setItems = items => { state.items = items; state.keys = new Set(items.map(key)); };
  function showError(message) { state.error = message; const el = $('toast'); if (el) { el.textContent = message; el.classList.add('show'); clearTimeout(showError.timer); showError.timer = setTimeout(() => el.classList.remove('show'), 4500); } }
  function button(item) {
    const b = root.document.createElement('button'); b.type = 'button'; b.className = 'favorite-star';
    b.dataset.favoriteItem = JSON.stringify(item); updateButton(b); return b;
  }
  function updateButton(b) {
    let item; try { item = JSON.parse(b.dataset.favoriteItem); } catch (_) { return; }
    const selected = has(item), busy = state.loading || state.pending.size > 0;
    b.textContent = selected ? '★' : '☆'; b.disabled = busy || !state.loaded;
    b.setAttribute('aria-label', selected ? '取消收藏' : '收藏'); b.setAttribute('aria-pressed', String(selected));
    b.title = state.loaded ? (selected ? '取消收藏' : '收藏') : '正在读取收藏夹';
  }
  function update() {
    if ($('favoritesCount')) $('favoritesCount').textContent = String(state.items.length);
    root.document?.querySelectorAll('[data-favorite-item]').forEach(updateButton);
    render();
  }
  async function request(url, options) {
    const res = await root.fetch(url, options); let data;
    try { data = await res.json(); } catch (_) { throw new Error('服务器返回无效数据'); }
    if (!res.ok) throw new Error(data.error || data.message || ('HTTP ' + res.status));
    if (!Array.isArray(data.items)) throw new Error('收藏列表格式错误');
    return data.items;
  }
  async function refresh() {
    if (state.loading || state.pending.size) return;
    state.loading = true; state.error = ''; update();
    try { setItems(await request('/api/favorites')); state.loaded = true; }
    catch (e) { showError('读取收藏夹失败：' + e.message); }
    finally { state.loading = false; update(); }
  }
  async function toggle(item) {
    const k = key(item); if (!state.loaded || state.loading || state.pending.size) return;
    state.pending.add(k); state.error = ''; update();
    try {
      setItems(await request('/api/favorites', {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({favorite:!has(item), item})}));
    } catch (e) { showError('保存收藏失败：' + e.message); }
    finally { state.pending.delete(k); update(); }
  }
  function sampleItem(sample, strategy) {
    return {kind:'sample', strategy_id:String(strategy.id), sample_id:String(sample.id), title:String(sample.title || sample.id), strategy_name:String(strategy.name || strategy.id), contract_id:String(sample.contract_id || ''), timeframe:String(sample.timeframe || ''), direction:String(sample.direction || '')};
  }
  function signalItem(c, queue) {
    const e = c.event || c;
    return {kind:'signal', queue_id:String(queue || 'live'), card_id:String(c.card_id || c.id), title:String(e.name || c.name || c.card_id || c.id), contract_id:String(e.contract_id || ''), symbol:String(e.symbol || c.symbol || ''), timeframe:String(e.micro_tf || e.timeframe || c.timeframe || ''), signal_time:String(e.signal_time ?? c.signal_time ?? ''), direction:String(e.direction || c.direction || ''), strategies:(Array.isArray(c.strategies) ? c.strategies : []).join(' · ')};
  }
  function decorateSamples() {
    const ui = root.ResearchUI?.evolutionEventState?.(); if (!ui?.strategy) return;
    const byId = new Map(ui.samples.map(x => [String(x.id), x]));
    $('sampleList')?.querySelectorAll('.sample[data-sample]').forEach(row => {
      if (row.querySelector(':scope > .sample-top > .favorite-star')) return;
      const sample = byId.get(row.dataset.sample); if (!sample) return;
      row.querySelector('.sample-top')?.append(button(sampleItem(sample, ui.strategy)));
    });
  }
  function decorateSignals() {
    const ui = root.ModelReviewUI?.state; if (!ui) return;
    const byId = new Map((ui.list?.cards || []).map(c => [String(c.id), c]));
    $('modelReviewQueue')?.querySelectorAll('[data-mr-card]').forEach(row => {
      if (row.nextElementSibling?.classList.contains('favorite-queue-star')) return;
      const card = byId.get(row.dataset.mrCard); if (!card) return;
      const b = button(signalItem(card, ui.queueSource)); b.classList.add('favorite-queue-star'); row.insertAdjacentElement('afterend', b);
    });
  }
  function decorateBanner() {
    const ui = root.ModelReviewUI?.state, nav = $('modelReviewBanner')?.querySelector('.mr-banner-nav');
    if (ui?.card && nav && !nav.querySelector('.favorite-star')) nav.prepend(button(signalItem(ui.card, ui.queueSource)));
  }
  function dateText(x) { const n = Number(x.signal_time); return Number.isFinite(n) && n > 100000000 ? new Date(n * 1000).toISOString().replace('T', ' ').slice(0, 16) : String(x.signal_time || ''); }
  function render() {
    const el = $('favoritesPanel'); if (!el) return;
    const q = state.query.toLowerCase().trim();
    const items = state.items.filter(x => (state.filter === 'all' || x.kind === state.filter) && (!q || [...Object.values(x), dateText(x)].some(v => String(v ?? '').toLowerCase().includes(q))));
    const search = el.querySelector('[data-fav-search]');
    if (!search) el.innerHTML = '<div class="favorites-head"><strong>收藏夹</strong><button type="button" data-fav-refresh>刷新</button></div><input type="search" data-fav-search placeholder="搜索标题、研究、品种、周期或日期" aria-label="搜索收藏"><div class="favorites-filters"><button type="button" data-fav-filter="all">全部</button><button type="button" data-fav-filter="sample">样本</button><button type="button" data-fav-filter="signal">信号</button></div><div data-fav-status role="status"></div><div data-fav-list></div>';
    el.querySelectorAll('[data-fav-filter]').forEach(b => { b.classList.toggle('active', b.dataset.favFilter === state.filter); b.setAttribute('aria-pressed', String(b.dataset.favFilter === state.filter)); });
    el.querySelector('[data-fav-status]').textContent = state.error || (state.loading ? '正在读取收藏夹…' : (!state.loaded ? '收藏夹尚未读取' : '共 ' + items.length + ' 条'));
    const list = el.querySelector('[data-fav-list]'); list.innerHTML = '';
    if (!items.length && state.loaded) list.innerHTML = '<div class="empty-copy">没有匹配的收藏。</div>';
    for (const item of items) {
      const row = root.document.createElement('div'); row.className = 'favorite-row';
      const open = root.document.createElement('button'); open.type = 'button'; open.className = 'favorite-open'; open.dataset.favOpen = JSON.stringify(item);
      const id = item.kind === 'sample' ? item.strategy_id + '/' + item.sample_id : (item.queue_id || 'live') + '/' + item.card_id;
      const details = [item.strategy_name || item.strategies, item.symbol || item.contract_id, item.timeframe, dateText(item), item.direction].filter(Boolean).join(' · ');
      open.innerHTML = '<strong>' + esc(item.title || id) + '</strong><small>' + esc(id) + '</small><small>' + esc(details) + '</small>';
      row.append(open, button(item)); list.append(row);
    }
  }
  function onPane(pane) { if (!state.active || pane === 'saved') return; state.active = false; if ($('favoritesPanel')) $('favoritesPanel').hidden = true; if ($('favoritesTab')) { $('favoritesTab').classList.remove('active'); $('favoritesTab').setAttribute('aria-selected', 'false'); } }
  function show() {
    if (!root.ResearchUI?.setRightPane?.('saved')) return;
    root.ResearchUI?.prepareFavoriteBrowse?.();
    state.active = true; if ($('strategyResearchPanel')) $('strategyResearchPanel').hidden = true;
    if ($('favoritesPanel')) $('favoritesPanel').hidden = false;
    for (const id of ['currentSampleTab','savedSamplesTab']) { $(id)?.classList.remove('active'); $(id)?.setAttribute('aria-selected','false'); }
    $('favoritesTab')?.classList.add('active'); $('favoritesTab')?.setAttribute('aria-selected','true'); render();
    if (!state.loaded && !state.loading) void refresh();
  }
  async function openSample(item) {
    const mr = root.ModelReviewUI;
    if (mr?.state?.card || mr?.state?.on) {
      const note = $('mrNote')?.value;
      if (note != null && note !== String(mr.state.card?.judgment?.note || '')) { showError('请先保存当前信号备注'); update(); return; }
      const ok = mr.state.on ? await mr.exit() : await mr.closeCard();
      if (!ok) return;
    }
    await root.ResearchUI?.openSavedSample?.(item.strategy_id, item.sample_id);
  }
  function start() {
    $('favoritesTab')?.addEventListener('click', show);
    root.document.addEventListener('click', e => {
      const star = e.target.closest?.('[data-favorite-item]');
      if (star) { e.preventDefault(); e.stopPropagation(); try { void toggle(JSON.parse(star.dataset.favoriteItem)); } catch (_) {} return; }
      const open = e.target.closest?.('[data-fav-open]');
      if (open) { const item = JSON.parse(open.dataset.favOpen); if (item.kind === 'sample') void openSample(item); else void root.ModelReviewUI?.openFavoriteSignal?.(item.queue_id,item.card_id); return; }
      if (e.target.closest?.('#savedSamplesTab') && state.active) onPane('current');
      const filter = e.target.closest?.('[data-fav-filter]'); if (filter) { state.filter = filter.dataset.favFilter; render(); return; }
      if (e.target.closest?.('[data-fav-refresh]')) void refresh();
    }, true);
    $('favoritesPanel')?.addEventListener('input', e => { if (e.target.matches('[data-fav-search]')) { state.query = e.target.value; render(); } });
    decorateSamples(); decorateSignals(); decorateBanner(); void refresh();
  }
  root.FavoritesUI = {state, key, has, refresh, toggle, onPane, decorateSamples, decorateSignals, decorateBanner, sampleItem, signalItem, dateText};
  if (root.document) { if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', start); else start(); }
})(typeof window === 'undefined' ? globalThis : window);
