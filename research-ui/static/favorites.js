/* Independent bookmarks for saved samples and signal cards; server is the source of truth. */
(function (root) {
  'use strict';
  const $ = id => root.document?.getElementById(id);
  const state = { items: [], loaded: false, loading: false, exporting: false, error: '', active: false, filter: 'all', query: '', pending: new Set(), selected: new Set(), copyFallback: '' };
  const key = x => x.kind === 'sample' ? JSON.stringify(['sample', String(x.strategy_id), String(x.sample_id)]) : JSON.stringify(['signal', String(x.queue_id || 'live'), String(x.card_id)]);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const has = x => state.keys?.has(key(x)) || false;
  const setItems = items => { state.items = items; state.keys = new Set(items.map(key)); for (const k of state.selected) if (!state.keys.has(k)) state.selected.delete(k); };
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
  function contractName(contractId) {
    const contract = root.ResearchUI?.evolutionEventState?.()?.contracts?.find(x => String(x.id) === String(contractId));
    const named = String(contract?.name || '').replace(/加权指数$/, '').trim();
    if (named) return named;
    const raw = String(contract?.symbol || contractId || '').split(':').pop().replace(/^KQ\.i@/, '');
    return raw.split('.').pop() || raw;
  }
  function sampleItem(sample, strategy) {
    return {kind:'sample', strategy_id:String(strategy.id), sample_id:String(sample.id), title:String(sample.title || sample.id), strategy_name:String(strategy.name || strategy.id), contract_id:String(sample.contract_id || ''), contract_name:contractName(sample.contract_id), timeframe:String(sample.timeframe || ''), direction:String(sample.direction || '')};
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
  const signalRowsByList = new WeakMap();
  function decorateSignals() {
    const ui = root.ModelReviewUI?.state; if (!ui) return;
    const cards = ui.list?.cards;
    if (!cards) return;
    let byId = signalRowsByList.get(cards);
    if (!byId) {
      byId = new Map(cards.map(c => [String(c.id), c]));
      signalRowsByList.set(cards, byId);
    }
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
  function itemId(x) { return x.kind === 'sample' ? x.strategy_id + '/' + x.sample_id : (x.queue_id || 'live') + '/' + x.card_id; }
  function sortTime(x) {
    const values = [x.favorite_updated_at, x.source_updated_at].map(v => Date.parse(String(v || ''))).filter(Number.isFinite);
    return values.length ? Math.max(...values) : 0;
  }
  function visibleItems() {
    const q = state.query.toLowerCase().trim();
    return state.items.map((item,index)=>({item,index})).filter(({item:x}) => (state.filter === 'all' || x.kind === state.filter) && (!q || [...Object.values(x), dateText(x)].some(v => String(v ?? '').toLowerCase().includes(q)))).sort((a,b)=>sortTime(b.item)-sortTime(a.item)||b.index-a.index).map(x=>x.item);
  }
  function selectedIds() { return state.items.filter(x => state.selected.has(key(x))).map(itemId); }
  async function copyIds() {
    const ids = selectedIds(); if (!ids.length) return;
    const value = ids.join(', ');
    try { await root.navigator.clipboard.writeText(value); state.copyFallback = ''; state.error = '已复制 ' + ids.length + ' 个编号'; }
    catch (_) { state.copyFallback = value; state.error = '自动复制失败，请从下方文本框手动复制'; }
    render();
  }
  async function exportSamples(){
    const samples=state.items.filter(item=>item.kind==='sample'&&state.selected.has(key(item))).map(({strategy_id,sample_id})=>({strategy_id,sample_id}));
    const signals=state.items.filter(item=>item.kind==='signal'&&state.selected.has(key(item))).map(({queue_id,card_id})=>({queue_id,card_id}));
    const totalCount=samples.length+signals.length;
    if(!totalCount||state.exporting)return;
    state.exporting=true;state.error='正在打包 '+totalCount+' 项数据…';render();
    try{
      const response=await root.fetch('/api/favorites/export?format=json',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({samples,signals})});
      if(!response.ok){let body={};try{body=await response.json();}catch(_){}throw new Error(body.error||'HTTP '+response.status);}
      if (!response.headers.get('Content-Type')?.includes('application/json')) throw new Error('请重启工作台服务以启用 JSON 导出');
      const blob=await response.blob(),url=root.URL.createObjectURL(blob),link=root.document.createElement('a');
      link.href=url;link.download='favorite-export-'+new Date().toISOString().slice(0,10)+'.json';
      root.document.body.append(link);link.click();link.remove();root.setTimeout(()=>root.URL.revokeObjectURL(url),60000);
      state.error='已下载 '+totalCount+' 项数据的 JSON 文件';
    }catch(error){showError('导出失败：'+error.message);}
    finally{state.exporting=false;render();}
  }
  function render() {
    const el = $('favoritesPanel'); if (!el) return;
    const items = visibleItems();
    const search = el.querySelector('[data-fav-search]');
    if (!search) el.innerHTML = '<div class="favorites-head"><strong>收藏夹</strong><button type="button" data-fav-refresh>刷新</button></div><input type="search" data-fav-search placeholder="搜索标题、研究、品种、周期或日期" aria-label="搜索收藏"><div class="favorites-filters"><button type="button" data-fav-filter="all">全部</button><button type="button" data-fav-filter="sample">样本</button><button type="button" data-fav-filter="signal">信号</button></div><div class="favorites-batch"><button type="button" data-fav-select-all>全选</button><button type="button" data-fav-clear>清空</button><button type="button" data-fav-copy>复制编号</button><button type="button" data-fav-export>导出选中样本/信号</button></div><div data-fav-status role="status"></div><div data-fav-copy-fallback></div><div data-fav-list></div>';
    el.querySelectorAll('[data-fav-filter]').forEach(b => { b.classList.toggle('active', b.dataset.favFilter === state.filter); b.setAttribute('aria-pressed', String(b.dataset.favFilter === state.filter)); });
    el.querySelector('[data-fav-select-all]').disabled = !items.length;
    el.querySelector('[data-fav-clear]').disabled = !state.selected.size;
    el.querySelector('[data-fav-copy]').disabled = !state.selected.size;
    el.querySelector('[data-fav-export]').disabled = state.exporting||!state.selected.size;
    el.querySelector('[data-fav-status]').textContent = state.error || (state.loading ? '正在读取收藏夹…' : (!state.loaded ? '收藏夹尚未读取' : '共 ' + items.length + ' 条 · 已选 ' + state.selected.size + ' 条'));
    el.querySelector('[data-fav-copy-fallback]').innerHTML = state.copyFallback ? '<textarea readonly aria-label="手动复制编号">' + esc(state.copyFallback) + '</textarea>' : '';
    const list = el.querySelector('[data-fav-list]'); list.innerHTML = '';
    if (!items.length && state.loaded) list.innerHTML = '<div class="empty-copy">没有匹配的收藏。</div>';
    for (const item of items) {
      const row = root.document.createElement('div'); row.className = 'favorite-row' + (item.direction === 'long' ? ' sample-long' : item.direction === 'short' ? ' sample-short' : '');
      const pick = root.document.createElement('input'); pick.type = 'checkbox'; pick.className = 'favorite-pick'; pick.dataset.favPick = key(item); pick.checked = state.selected.has(key(item)); pick.setAttribute('aria-label', '选择 ' + itemId(item));
      const open = root.document.createElement('button'); open.type = 'button'; open.className = 'favorite-open'; open.dataset.favOpen = JSON.stringify(item);
      const id = itemId(item);
      const details = [item.strategy_name || item.strategies, item.symbol || item.contract_id, item.timeframe, dateText(item), item.direction].filter(Boolean).join(' · ');
      const heading = item.kind === 'sample' ? [item.title || item.sample_id || id, item.contract_name || contractName(item.contract_id), item.timeframe].filter(Boolean).join(' ') : (item.title || id);
      open.innerHTML = '<strong>' + esc(heading) + '</strong><small>' + esc(id) + '</small><small>' + esc(details) + '</small>';
      row.append(pick, open, button(item)); list.append(row);
    }
  }
  function onPane(pane) { if (!state.active || pane === 'saved') return; state.active = false; if ($('favoritesPanel')) $('favoritesPanel').hidden = true; if ($('favoritesTab')) { $('favoritesTab').classList.remove('active'); $('favoritesTab').setAttribute('aria-selected', 'false'); } }
  function show() {
    if (!root.ResearchUI?.setRightPane?.('saved')) return;
    root.ResearchUI?.dismissChartSignalSelection?.();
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
    const opened=await root.ResearchUI?.openSavedSample?.(item.strategy_id, item.sample_id);
    if(opened)await root.ResearchUI?.showFavoriteSampleContinuation?.(item.strategy_id,item.sample_id);
  }
  async function openIncubatorSignal(item) {
    const ui = root.ResearchUI, inc = root.IncubatorSignalsUI;
    if (!ui || !inc) return;
    if (ui.confirmLiveMonitorChange?.() === false) return;
    const stamp = ui.liveMonitorContext?.().stamp;
    const lookup = () => inc.state?.data?.signals?.find(row => row.id === item.card_id);
    try {
      if (!lookup()) await inc.refresh({ silent: true });
      const signal = lookup();
      if (!signal) { showError('预备役信号已不在当前信号列表'); return; }
      if (!state.active || ui.liveMonitorContext?.().stamp !== stamp) return;
      const cid = signal.contract_id || item.contract_id || 'tianqin:' + signal.symbol;
      const tf = signal.micro_tf || signal.timeframe || item.timeframe;
      const time = signal.signal_time;
      const options = { incubatorSignalTime: time, jump: {time}, confirmed: true };
      if (ui.currentContractId() !== cid) {
        if (!await ui.selectContract(cid, {...options, timeframe:tf})) return;
      } else if (ui.currentTimeframe() !== tf || !ui.mainBars()?.length) {
        if (!await ui.selectTimeframe(tf, options)) return;
      } else {
        const bars = ui.mainBars();
        if (time < Number(bars[0].time) || time > Number(bars.at(-1).time)) {
          if (!await ui.loadHistoricalWindow(time)) return;
        } else ui.jumpChartToTime(time);
      }
      if (state.active && ui.modelReviewCard?.()?.card_id !== signal.id) inc.previewOnChart(signal.id);
    } catch (err) { showError('打开预备役收藏失败：' + err.message); }
  }

  function start() {
    $('favoritesTab')?.addEventListener('click', show);
    root.document.addEventListener('click', e => {
      const star = e.target.closest?.('[data-favorite-item]');
      if (star) { e.preventDefault(); e.stopPropagation(); try { void toggle(JSON.parse(star.dataset.favoriteItem)); } catch (_) {} return; }
      const open = e.target.closest?.('[data-fav-open]');
      if (open) { const item = JSON.parse(open.dataset.favOpen); if (item.kind === 'sample') void openSample(item); else if (item.queue_id === 'incubator') void openIncubatorSignal(item); else void root.ModelReviewUI?.openFavoriteSignal?.(item.queue_id,item.card_id); return; }
      if (e.target.closest?.('#savedSamplesTab') && state.active) onPane('current');
      const filter = e.target.closest?.('[data-fav-filter]'); if (filter) { state.filter = filter.dataset.favFilter; render(); return; }
      if (e.target.closest?.('[data-fav-select-all]')) { for (const item of visibleItems()) state.selected.add(key(item)); state.error = ''; render(); return; }
      if (e.target.closest?.('[data-fav-clear]')) { state.selected.clear(); state.error = ''; state.copyFallback = ''; render(); return; }
      if (e.target.closest?.('[data-fav-copy]')) { void copyIds(); return; }
      if (e.target.closest?.('[data-fav-export]')) { void exportSamples(); return; }
      if (e.target.closest?.('[data-fav-refresh]')) void refresh();
    }, true);
    $('favoritesPanel')?.addEventListener('input', e => { if (e.target.matches('[data-fav-search]')) { state.query = e.target.value; render(); } });
    $('favoritesPanel')?.addEventListener('change', e => { if (!e.target.matches('[data-fav-pick]')) return; if (e.target.checked) state.selected.add(e.target.dataset.favPick); else state.selected.delete(e.target.dataset.favPick); state.error = ''; render(); });
    decorateSamples(); decorateSignals(); decorateBanner(); void refresh();
  }
  root.FavoritesUI = {state, key, has, refresh, toggle, onPane, decorateSamples, decorateSignals, decorateBanner, contractName, sampleItem, signalItem, dateText, itemId, sortTime, visibleItems, selectedIds, copyIds, exportSamples};
  if (root.document) { if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', start); else start(); }
})(typeof window === 'undefined' ? globalThis : window);
