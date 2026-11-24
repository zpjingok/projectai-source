(function (root) {
  'use strict';

  const POLL_MS = 30 * 1000;
  const STORAGE_KEY = 'research:show-incubator-signals';
  const GOODK_STORAGE_KEY = 'research:show-goodk-on-chart';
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
    if (!filterId) return hits;
    return hits.filter(s => s && s.strategy_id === filterId);
  }

  function getStrategies() {
    return Array.isArray(state.data?.strategies) ? state.data.strategies : [];
  }

  function getStrategyFilter() {
    return state.selectedStrategyId || '';
  }

  function setStrategyFilter(strategyId, { persist = true, redraw = true } = {}) {
    const next = String(strategyId || '').trim();
    state.selectedStrategyId = next;
    const sel = $('incubatorStrategyFilter');
    if (sel && sel.value !== next) sel.value = next;
    if (persist) {
      try { root.localStorage?.setItem(FILTER_KEY, next); } catch (_) {}
    }
    if (redraw) root.ResearchUI?.redrawModelSignals?.();
    return next;
  }

  function renderStrategyFilter() {
    const sel = $('incubatorStrategyFilter');
    if (!sel) return;
    const strategies = getStrategies();
    if (typeof root.document?.createElement === 'function' && typeof sel.replaceChildren === 'function') {
      const opts = [];
      const allOpt = root.document.createElement('option');
      allOpt.value = '';
      allOpt.textContent = '全部预备役 (' + strategies.length + ')';
      opts.push(allOpt);
      for (const st of strategies) {
        if (!st || !st.id) continue;
        const opt = root.document.createElement('option');
        opt.value = st.id;
        opt.textContent = st.label || st.id;
        opts.push(opt);
      }
      sel.replaceChildren(...opts);
    }
    if (state.selectedStrategyId && strategies.length && !strategies.some(st => st && st.id === state.selectedStrategyId)) {
      state.selectedStrategyId = '';
    }
    sel.value = state.selectedStrategyId || '';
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
        root.ResearchUI?.redrawModelSignals?.();
      });
    }
    const goodkToggle = $('showGoodKOnChart');
    if (goodkToggle) {
      try {
        const savedGoodk = root.localStorage?.getItem(GOODK_STORAGE_KEY);
        if (savedGoodk === '0' || savedGoodk === 'false') goodkToggle.checked = false;
        else if (savedGoodk === '1' || savedGoodk === 'true') goodkToggle.checked = true;
      } catch (_) {}
      goodkToggle.addEventListener?.('change', () => {
        try { root.localStorage?.setItem(GOODK_STORAGE_KEY, goodkToggle.checked ? '1' : '0'); } catch (_) {}
        root.ResearchUI?.redrawModelSignals?.();
      });
    }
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
    if (!sig) return '';
    const dirTxt = sig.direction === 'long' ? '多' : sig.direction === 'short' ? '空' : String(sig.direction || '');
    const lbl = sig.box?.label || sig.label || sig.strategy_id;
    const tm = sig.trigger_dt || fmtUtcWall(sig.signal_time) || sig.signal_time;
    return [sig.id, `${lbl} ${dirTxt} ${tm}`, sig.note || sig.model?.reason || ''].filter(Boolean).join(' | ');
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
