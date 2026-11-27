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
    selectedStrategyId: '',
  };

  let inFlight = null;
  let sigIndex = { list: null, map: null };

  const $ = id => root.document?.getElementById?.(id) || null;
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
    const filterId = state.selectedStrategyId;
    if (filterId === '__none__') return [];
    if (!filterId) return hits;
    return hits.filter(s => s && s.strategy_id === filterId);
  }

  function getStrategies() {
    return Array.isArray(state.data?.strategies) ? state.data.strategies : [];
  }

  function getStrategyFilter() {
    return state.selectedStrategyId || '';
  }

  function syncPickerDom() {
    const id = state.selectedStrategyId || '';
    const sel = $('incubatorStrategyFilter');
    if (sel && sel.value !== id) sel.value = id;
    const picker = $('topbarIncubatorPicker');
    if (picker?.classList) {
      picker.classList.toggle('is-filtered', Boolean(id && id !== '__none__'));
      picker.classList.toggle('is-off', id === '__none__');
    }
  }

  function setStrategyFilter(strategyId, { persist = true, redraw = true, syncToggle = false } = {}) {
    const next = String(strategyId || '').trim();
    state.selectedStrategyId = next;
    syncPickerDom();
    if (persist) {
      try { root.localStorage?.setItem(FILTER_KEY, next); } catch (_) {}
    }
    if (syncToggle) {
      const toggle = $('showIncubatorSignalsOnChart');
      if (toggle) {
        const shouldCheck = next !== '__none__';
        if (toggle.checked !== shouldCheck) {
          toggle.checked = shouldCheck;
          try { root.localStorage?.setItem(STORAGE_KEY, shouldCheck ? '1' : '0'); } catch (_) {}
        }
      }
    }
    if (redraw) root.ResearchUI?.redrawModelSignals?.();
    return next;
  }

  function renderStrategyFilter() {
    const sel = $('incubatorStrategyFilter');
    const strategies = getStrategies();
    if (
      state.selectedStrategyId &&
      state.selectedStrategyId !== '__none__' &&
      strategies.length &&
      !strategies.some(st => st && st.id === state.selectedStrategyId)
    ) {
      state.selectedStrategyId = '';
    }
    if (sel && typeof root.document?.createElement === 'function' && typeof sel.replaceChildren === 'function') {
      const nodes = [];
      const mkOpt = (value, text) => {
        const opt = root.document.createElement('option');
        opt.value = value;
        opt.textContent = text;
        return opt;
      };
      nodes.push(mkOpt('', '全部预备役 (' + strategies.length + ')'));
      nodes.push(mkOpt('__none__', '不显示'));
      const groups = [
        ['入场策略', st => st.signal_kind !== 'exit_alert' && st.signal_kind !== 'pattern_box'],
        ['离场 / 状态警示', st => st.signal_kind === 'exit_alert'],
        ['好K / K线识别', st => st.signal_kind === 'pattern_box'],
      ];
      for (const [label, pred] of groups) {
        const items = strategies.filter(st => st && st.id && pred(st));
        if (!items.length) continue;
        const og = root.document.createElement('optgroup');
        og.label = label;
        for (const st of items) og.appendChild(mkOpt(st.id, st.label || st.id));
        nodes.push(og);
      }
      sel.replaceChildren(...nodes);
    }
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
        if (res.changed) root.ResearchUI?.redrawModelSignals?.();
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
      strategies: [badgePrefix + (sig.label || sig.strategy_id || (isExitAlert ? '预备离场' : '预备役'))],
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
    };
    return Boolean(root.ResearchUI?.showModelReviewOverlayInPlace?.(card));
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
        if (toggle.checked && state.selectedStrategyId === '__none__') {
          setStrategyFilter('', { persist: true, redraw: false, syncToggle: false });
        }
        root.ResearchUI?.redrawModelSignals?.();
      });
    }
    const sel = $('incubatorStrategyFilter');
    try {
      const savedFilter = root.localStorage?.getItem(FILTER_KEY);
      if (savedFilter != null) state.selectedStrategyId = String(savedFilter).trim();
    } catch (_) {}
    if (sel) {
      sel.addEventListener?.('change', () => {
        setStrategyFilter(sel.value, { persist: true, redraw: true, syncToggle: true });
      });
    }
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
    setStrategyFilter,
    inferHighlightMas,
    state,
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
  }
})(typeof window === 'undefined' ? globalThis : window);
