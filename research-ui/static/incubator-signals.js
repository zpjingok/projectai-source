(function (root) {
  'use strict';

  const POLL_MS = 30 * 1000;
  const STORAGE_KEY = 'research:show-incubator-signals';
  const FILTER_KEY = 'research:incubator-strategy-filter';
  const API_PATH = '/api/incubator/signals';

  const state = {
    data: null,
    etag: null,
    error: null,
    timer: null,
    selectedStrategyIds: null, // null = all, [] = none, string[] = multi-select
  };

  let inFlight = null;
  let sigIndex = { list: null, map: null };

  const $ = id => root.document?.getElementById?.(id) || null;
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const normSym = s => String(s || '').replace(/^tianqin:/i, '').trim();

  function inferHighlightMas(sig) {
    if (!sig) return null;
    if (Array.isArray(sig.highlight_mas) && sig.highlight_mas.length) {
      const nums = sig.highlight_mas.map(Number).filter(Number.isFinite);
      if (nums.length) return nums;
    }
    const text = [sig.strategy_id, sig.label, sig.note].filter(Boolean).join(' ');
    if (/5[_-]10[_-]20/.test(text)) return [5, 10, 20];
    if (/10[_-]20[_-]35/.test(text)) return [5, 10, 20, 35];
    if (/20[_-]35[_-]60/.test(text)) return [10, 20, 35, 60];
    if (/spoon|ts_ma5|ma5|goodk|好K/i.test(text)) return [3, 5, 10, 20];
    return null;
  }

  function signalsFor(symbol, tf) {
    const sym = normSym(symbol);
    const t = String(tf || '').trim().toLowerCase();
    if (!sym || !t) return [];
    const list = state.data?.signals || [];
    if (sigIndex.list !== list) {
      const map = new Map();
      for (const s of list) {
        if (!s || !s.symbol || !s.micro_tf) continue;
        const k = normSym(s.symbol) + '|' + String(s.micro_tf).trim().toLowerCase();
        if (!map.has(k)) map.set(k, []);
        map.get(k).push(s);
      }
      sigIndex = { list, map };
    }
    const hits = sigIndex.map.get(sym + '|' + t) || [];
    const selIds = state.selectedStrategyIds;
    if (selIds === null) return hits;
    if (selIds.length === 0) return [];
    const set = new Set(selIds);
    return hits.filter(s => s && set.has(s.strategy_id));
  }

  function getStrategies() {
    return Array.isArray(state.data?.strategies) ? state.data.strategies : [];
  }

  function getSelectedStrategyIds() {
    return state.selectedStrategyIds === null ? null : [...state.selectedStrategyIds];
  }

  function getStrategyFilter() {
    if (state.selectedStrategyIds === null) return '';
    if (state.selectedStrategyIds.length === 0) return '__none__';
    return state.selectedStrategyIds.join(',');
  }

  function normalizeSelection(val) {
    if (val == null || val === '') return null;
    if (val === '__none__') return [];
    if (Array.isArray(val)) {
      const list = [...new Set(val.map(x => String(x || '').trim()).filter(Boolean))];
      return list;
    }
    const raw = String(val).trim();
    if (!raw) return null;
    if (raw === '__none__') return [];
    if (raw.startsWith('[')) {
      try {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) return [...new Set(parsed.map(x => String(x || '').trim()).filter(Boolean))];
      } catch (_) {}
    }
    return [...new Set(raw.split(',').map(x => x.trim()).filter(Boolean))];
  }

  function syncPickerDom() {
    const selIds = state.selectedStrategyIds;
    const isAll = selIds === null;
    const isNone = Array.isArray(selIds) && selIds.length === 0;
    const isFiltered = Array.isArray(selIds) && selIds.length > 0;
    const picker = $('topbarIncubatorPicker');
    if (picker?.classList) {
      picker.classList.toggle('is-filtered', isFiltered);
      picker.classList.toggle('is-off', isNone);
    }
    const lbl = $('incubatorFilterLabel');
    if (lbl) lbl.textContent = strategyFilterLabel();
    const menu = $('incubatorFilterMenu');
    if (menu?.querySelectorAll) {
      const set = isFiltered ? new Set(selIds) : null;
      menu.querySelectorAll('input[type="checkbox"]').forEach(cb => {
        cb.checked = isAll ? true : isNone ? false : set.has(cb.value);
      });
    }
  }

  function setStrategyFilter(strategyVal, { persist = true, redraw = true, syncToggle = false } = {}) {
    const next = normalizeSelection(strategyVal);
    state.selectedStrategyIds = next;
    syncPickerDom();
    if (persist) {
      try {
        const stored = next === null ? '' : next.length === 0 ? '__none__' : JSON.stringify(next);
        root.localStorage?.setItem(FILTER_KEY, stored);
      } catch (_) {}
    }
    if (syncToggle) {
      const toggle = $('showIncubatorSignalsOnChart');
      if (toggle) {
        const shouldCheck = !(Array.isArray(next) && next.length === 0);
        if (toggle.checked !== shouldCheck) {
          toggle.checked = shouldCheck;
          try { root.localStorage?.setItem(STORAGE_KEY, shouldCheck ? '1' : '0'); } catch (_) {}
        }
      }
    }
    if (redraw) root.ResearchUI?.redrawModelSignals?.();
    root.ModelReviewUI?.refreshIncubatorQueue?.();
    return getStrategyFilter();
  }

  function strategyFilterLabel() {
    const ids = state.selectedStrategyIds;
    return ids === null ? '全部' : ids.length === 0 ? '不显示' : ids.length === 1 ? ids[0] : `已选 ${ids.length} 个`;
  }

  function strategyFilterOptions(counts) {
    const strategies = getStrategies();
    const selected = state.selectedStrategyIds === null ? null : new Set(state.selectedStrategyIds);
    const groups = [
      ['入场策略', st => st.signal_kind !== 'exit_alert' && st.signal_kind !== 'pattern_box'],
      ['离场 / 状态警示', st => st.signal_kind === 'exit_alert'],
      ['好K / K线识别', st => st.signal_kind === 'pattern_box'],
    ];
    let html = `<div class="topbar-inc-actions"><button type="button" class="quiet-btn" data-inc-filter-act="all">全选 (${strategies.length})</button><button type="button" class="quiet-btn" data-inc-filter-act="none">不显示</button></div>`;
    for (const [label, matches] of groups) {
      const items = strategies.filter(st => st?.id && matches(st));
      if (!items.length) continue;
      html += `<div class="topbar-inc-group">${esc(label)}</div>`;
      for (const st of items) {
        const checked = selected === null || selected.has(st.id);
        const count = counts ? ` (${counts.get(st.id) || 0})` : '';
        html += `<label class="topbar-inc-opt" title="${esc(st.label || st.id)}"><input type="checkbox" value="${esc(st.id)}"${checked ? ' checked' : ''}><span>${esc(st.id)}${count}</span></label>`;
      }
    }
    return html;
  }

  function updateStrategyFilterFromMenu(menu) {
    const boxes = [...(menu.querySelectorAll?.('input[type="checkbox"]') || [])];
    if (!boxes.length) return;
    const checked = boxes.filter(box => box.checked).map(box => box.value);
    setStrategyFilter(checked.length === boxes.length ? null : checked, { syncToggle: true });
  }

  function renderStrategyFilter() {
    const menu = $('incubatorFilterMenu');
    const strategies = getStrategies();
    if (state.selectedStrategyIds?.length && strategies.length) {
      const validSet = new Set(strategies.map(st => st?.id).filter(Boolean));
      const kept = state.selectedStrategyIds.filter(id => validSet.has(id));
      state.selectedStrategyIds = kept.length ? kept : null;
    }
    if (menu) menu.innerHTML = strategyFilterOptions();
    syncPickerDom();
  }

  async function fetchSignals({ force = false } = {}) {
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = controller ? setTimeout(() => controller.abort(), 30000) : null;
    try {
      const headers = (!force && state.etag) ? { 'If-None-Match': state.etag } : {};
      const opts = { cache: 'no-store', headers };
      if (controller) opts.signal = controller.signal;
      const r = await root.fetch(API_PATH, opts);
      if (r.status === 304 && state.data) return { changed: false, data: state.data };
      let body = null;
      try { body = await r.json(); } catch (_) {}
      if (!r.ok) throw new Error(String(r.status) + (body?.error ? ': ' + body.error : ''));
      const etag = r.headers?.get?.('ETag') || null;
      const prevUpdated = state.data?.updated_at;
      const prevCount = state.data?.signals?.length;
      state.data = body && typeof body === 'object' ? body : { strategies: [], signals: [] };
      state.etag = etag;
      state.error = null;
      sigIndex = { list: null, map: null };
      const changed = force || prevUpdated !== state.data.updated_at || prevCount !== (state.data.signals?.length || 0);
      return { changed, data: state.data };
    } finally {
      if (timer != null) clearTimeout(timer);
    }
  }

  async function refresh({ silent = true, force = false } = {}) {
    if (inFlight && !force) return inFlight;
    const task = fetchSignals({ force })
      .then(res => {
        renderStrategyFilter();
        if (res.changed) {
          root.ResearchUI?.redrawModelSignals?.();
          root.ModelReviewUI?.refreshIncubatorQueue?.();
        }
        return res.data;
      })
      .catch(err => {
        state.error = String(err?.message || err);
        if (!silent) console.warn('Incubator signals refresh failed:', state.error);
        return state.data;
      })
      .finally(() => {
        if (inFlight === task) inFlight = null;
      });
    inFlight = task;
    return task;
  }

  function previewOnChart(sigId) {
    if (!sigId) return false;
    const list = state.data?.signals || [];
    const sig = list.find(s => s && s.id === sigId);
    if (!sig) return false;

    const cur = root.ResearchUI?.modelReviewCard?.();
    if (cur && cur.in_place && cur.card_id === sigId) {
      root.TriagePoolUI?.setPreviewCard?.(null);
      return Boolean(root.ResearchUI?.clearModelReviewOverlayInPlace?.());
    }

    if (root.ModelReviewUI?.state?.inPlacePreview && !root.ModelReviewUI?.state?.on) {
      root.ModelReviewUI?.onCardLeft?.();
    }

    const isExitAlert = sig.signal_kind === 'exit_alert';
    const badgePrefix = isExitAlert ? '⚠️ ' : '🧪 ';
    const card = {
      card_id: sig.id,
      id: sig.id,
      signal_kind: sig.signal_kind || 'entry',
      note: sig.note || '',
      signal_time: sig.signal_time,
      trigger_time: sig.signal_time,
      micro_tf: sig.micro_tf,
      direction: sig.direction,
      strategies: [badgePrefix + (sig.strategy_id || sig.label || (isExitAlert ? '预备离场' : '预备役'))],
      event: {
        id: sig.id,
        symbol: sig.symbol,
        micro_tf: sig.micro_tf,
        direction: sig.direction,
        signal_time: sig.signal_time,
        trigger_dt: sig.trigger_dt,
      },
      micro: { tf: sig.micro_tf, trigger_time: sig.signal_time },
      entry: sig.entry || null,
      box: sig.box || null,
      model: sig.model || sig.result || null,
      result: sig.result || null,
      highlight_mas: inferHighlightMas(sig),
      strategy_id: sig.strategy_id || '',
      _triage_source: 'incubator',
    };
    const shown = Boolean(root.ResearchUI?.showModelReviewOverlayInPlace?.(card));
    if (shown) root.TriagePoolUI?.setPreviewCard?.(card);
    return shown;
  }

  function restoreTogglePreference() {
    const toggle = $('showIncubatorSignalsOnChart');
    if (toggle) {
      try {
        const saved = root.localStorage?.getItem(STORAGE_KEY);
        if (saved === '0' || saved === 'false') toggle.checked = false;
        else if (saved === '1' || saved === 'true') toggle.checked = true;
      } catch (_) {}
      toggle.addEventListener?.('change', () => {
        try { root.localStorage?.setItem(STORAGE_KEY, toggle.checked ? '1' : '0'); } catch (_) {}
        if (toggle.checked && Array.isArray(state.selectedStrategyIds) && state.selectedStrategyIds.length === 0) {
          setStrategyFilter(null, { persist: true, redraw: false, syncToggle: false });
        }
        root.ResearchUI?.redrawModelSignals?.();
      });
    }
    try {
      const savedFilter = root.localStorage?.getItem(FILTER_KEY);
      if (savedFilter != null) state.selectedStrategyIds = normalizeSelection(savedFilter);
    } catch (_) {}

    const btn = $('incubatorFilterBtn');
    const menu = $('incubatorFilterMenu');
    const closeMenu = () => {
      if (menu) menu.hidden = true;
      btn?.setAttribute?.('aria-expanded', 'false');
    };
    btn?.addEventListener?.('click', e => {
      e?.stopPropagation?.();
      if (!menu) return;
      const nextHidden = !menu.hidden;
      menu.hidden = nextHidden;
      btn.setAttribute?.('aria-expanded', String(!nextHidden));
    });
    menu?.addEventListener?.('click', e => {
      const act = e.target?.closest?.('[data-inc-filter-act]')?.dataset?.incFilterAct;
      if (act === 'all') {
        setStrategyFilter(null, { persist: true, redraw: true, syncToggle: true });
      } else if (act === 'none') {
        setStrategyFilter([], { persist: true, redraw: true, syncToggle: true });
        closeMenu();
      }
    });
    menu?.addEventListener?.('change', e => {
      if (e.target?.type !== 'checkbox') return;
      updateStrategyFilterFromMenu(menu);
    });
    root.document?.addEventListener?.('pointerdown', e => {
      if (menu && !menu.hidden && !e.target?.closest?.('#topbarIncubatorPicker')) closeMenu();
    });
    root.document?.addEventListener?.('keydown', e => {
      if (e.key === 'Escape' && menu && !menu.hidden) closeMenu();
    });
    renderStrategyFilter();
  }

  async function waitReady() {
    for (let i = 0; i < 120 && root.ResearchUI?.isReady && !root.ResearchUI.isReady(); i++) {
      await new Promise(r => setTimeout(r, 250));
    }
  }

  function start() {
    restoreTogglePreference();
    void waitReady().then(() => {
      void refresh({ silent: true });
      clearInterval(state.timer);
      state.timer = setInterval(() => {
        if (typeof root.document === 'undefined' || !root.document.hidden) {
          void refresh({ silent: true });
        }
      }, POLL_MS);
    });
  }

  function fmtUtcWall(ts) {
    const n = Number(ts);
    if (!Number.isFinite(n) || n <= 0) return '';
    const d = new Date(n * 1000);
    const p = v => String(v).padStart(2, '0');
    return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
  }

  function formatSignalForAI(sigId) {
    if (!sigId) return '';
    const list = state.data?.signals || [];
    const sig = list.find(s => s && s.id === sigId);
    return sig?.id ? String(sig.id) : '';
  }

  root.IncubatorSignalsUI = {
    refresh,
    signalsFor,
    previewOnChart,
    formatSignalForAI,
    getStrategies,
    getStrategyFilter,
    getSelectedStrategyIds,
    strategyFilterLabel,
    strategyFilterOptions,
    updateStrategyFilterFromMenu,
    setStrategyFilter,
    inferHighlightMas,
    state,
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
  }
})(typeof window === 'undefined' ? globalThis : window);
