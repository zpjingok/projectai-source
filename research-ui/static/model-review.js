(function (root) {
  'use strict';

  // Model Review mode (模型复盘): live-monitor signals reviewed in the workbench's own chart, later bars and the model trade shown (no blind judging, ZPJ 2026-11-09).
  // The queue replaces the contract list, the judgment panel replaces the right pane. Cards, judgments and
  // filing live on the server (model_review.py). Pens and Esc are the workbench's own; filing (S) comes in P6.
  const POLL_MS = 30 * 1000;
  const DRAW_STRATEGY = 'STR-V2-0012';   // entry-MA strategy, so pens 1/2/3 are available while reviewing
  const LABELS = { question: ['Bookmark', '📌 标记有疑问'], clear: ['Clear', '✓ 清除疑问'], good: ['Good', '好'], bad: ['Bad', '差'], soso: ['So-so', '一般'] };
  // Question / hypothesis chips for AI follow-up; each names the run layer it most likely points at.
  const QUESTION_CHIPS = [
    ['Macro headwind', '🚫 大周期压制/为何入场', 'f0'],
    ['Missed re-entry', '❓ 止损后/漏单为何没再买', 'sync'],
    ['entry timing 入场过早/过晚问题', '', 's3'],
    ['Exit timing', '📉 离场过早/过晚疑问', null],
    ['MA interaction', '💡 大小均线联动新假设', 'm35_carrier'],
    ['Chop / false break', '🌊 震荡假突破诱多/诱空', 'f2'],
  ];
  const REASONS = {
    question: QUESTION_CHIPS,
    good: [['Multi-MA sync turn', '多均线同步拐头', 'sync'], ['Clean pullback', '回踩到位', 's1'], ['Macro with trend', '大周期顺势', 'f0'], ['Decisive bar', 'K线干脆', 'kbar'], ['Early position', '位置早', 's3']],
    bad: [['Long wicks', '影线毛刺多', 'kbar'], ['Prior high close', '前高压制', null], ['Sluggish', '拖沓', 'sync'], ['Too late', '位置太晚', 's3'], ['MAs tangled', '均线缠绕', 'f2'], ['Macro flattening', '大周期走平', 'f0']],
  };
  const EXIT_NAMES = {
    leg2_ma20_cross: '二仓破MA20止盈', stagnant_no2r_48: '48根未达2R清理', stagnant_no2r_36: '36根未达2R清理',
    leg2_ma10_cross_post48: '48根后破MA10止盈', leg2_decel_or_ma20: '减速或破MA20止盈',
    sl_normal: '止损/锁利线', sl_gap: '跳空止损', sl_intrabar_retrace: '柱内回撤', mfe_decel_exit: 'MFE 减速止盈',
    trailing_profit_stop: '移动锁利', time: '持满根数', open: '持仓中',
  };
  const state = { futureVisible: true, renderedFutureVisible: true, togglingFuture: false, nice: {}, on: false, inPlacePreview: false, queueTab: 'view', listCache: {}, curIncId: null, tabStrategies: { view: 'all', shadow: 'all', incubator: 'all' }, queueSource: 'live', researchQueues: [], list: null, error: null, filters: { win: '7d', track: 'all', dir: 'all', status: 'all', pnl: 'all', symbol: 'all', pos: 'all', q: '' },
    curId: null, card: null, loadingId: null, saving: false, timer: null, custom: loadCustom(),
    // Two charts: the main one (drawn on) and the small one. mainIsMicro=false after T swaps the macro TF into the main chart.
    macroIdx: 0, mainIsMicro: true, macroOpen: false, drafts: {},
    // P6: re-marked entry per card (R), filing choices per card, Esc backup for ⌘Z, help / ledger panels
    remark: {}, file: {}, escBackup: null, helpOpen: false, strategies: null, remarkArmed: false,
    ledgerRows: [], ledgerBySignal: {}, showPos: false, ledgerPage: false, ledgerData: null, ledgerError: null };
  const TF_SEC = { '1m': 60, '3m': 180, '5m': 300, '10m': 600, '15m': 900, '30m': 1800, '60m': 3600, '120m': 7200, '240m': 14400, '1d': 86400, '2d': 172800, '4d': 345600, '5d': 432000, '8d': 691200, '20d': 1728000, '1w': 604800, 's30m': 1800, 's60m': 3600, 's120m': 7200, 's240m': 14400 };

  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmtR = r => (r == null || !Number.isFinite(Number(r))) ? '—' : `${r >= 0 ? '+' : ''}${Number(r).toFixed(2)}R`;
  // return % of R: R x initial risk / entry price (the underlying's move, no leverage)
  const pctOfR = (R, risk, entry) => (R == null || !(Number(entry) > 0) || !(Number(risk) > 0)) ? null : Number(R) * Number(risk) / Number(entry) * 100;
  const rPct = (R, risk, entry) => { const p = pctOfR(R, risk, entry); return fmtR(R) + (p == null ? '' : ` · ${p >= 0 ? '+' : ''}${p.toFixed(2)}%`); };
  // Bar times are Beijing wall-clock stored as UTC seconds, so format them as UTC (no extra +8h).
  const fmtT = ts => { const d = new Date(Number(ts) * 1000), p = n => String(n).padStart(2, '0'); return `${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`; };
  const wallDt = ts => { if (ts == null) return ''; const d = new Date(Number(ts) * 1000); return Number.isNaN(d.getTime()) ? '' : d.toISOString().replace('T', ' ').slice(0, 16); };
  const shortName = s => String(s || '').replace('加权指数', '');
  const pairText = c => (c.pairs || []).map(p => p.macro_tf).join('·') + ' → ' + c.micro_tf;
  const dirTag = (d, long = '多', short = '空') => `<span class="mr-dir ${d === 'long' ? 'long' : 'short'}">${d === 'long' ? long : short}</span>`;

  function loadCustom() {
    try {
      const v = JSON.parse(root.localStorage?.getItem('model-review-custom-reasons') || 'null');
      if (v && typeof v === 'object') return { question: Array.isArray(v.question) ? v.question : [], good: Array.isArray(v.good) ? v.good : [], bad: Array.isArray(v.bad) ? v.bad : [] };
    } catch (_) {}
    return { question: [], good: [], bad: [] };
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

  // Big read-only lists (card list ~16 MB, ledger ~2.5 MB): keep the last reply with its ETag and ask
  // "changed since?" — the server answers 304 with no body when not, so nothing is downloaded or parsed again
  // (2026-11-15). The returned object is shared: callers must not modify it.
  const etagCache = new Map();
  async function apiCached(path) {
    const hit = etagCache.get(path), controller = new AbortController(), timer = setTimeout(() => controller.abort(), 30000);
    try {
      const r = await fetch(path, { cache: 'no-store', signal: controller.signal, headers: hit ? { 'If-None-Match': hit.etag } : {} });
      if (r.status === 304 && hit) return hit.body;
      let body = null; try { body = await r.json(); } catch (_) {}
      if (!r.ok) throw new Error(String(r.status) + (body?.error ? ': ' + body.error : ''));
      const etag = r.headers?.get?.('ETag');
      if (etag) etagCache.set(path, { etag, body }); else etagCache.delete(path);
      return body;
    } finally { clearTimeout(timer); }
  }

  const strategyCache = new WeakMap();
  const cardStrategies = c => {
    const cached = c && strategyCache.get(c);
    if (cached) return cached;
    const raw = c?.strategies || c?.event?.strategies || c?.model?.strategies || c?.result?.strategies
      || (c?.model?.strategy_tag ? [c.model.strategy_tag] : c?.strategy_tag ? [c.strategy_tag] : c?.event?.strategy_tag ? [c.event.strategy_tag] : []);
    const list = [...new Set((Array.isArray(raw) ? raw : [raw]).map(x => String(x || '').trim()).filter(Boolean))];
    const names = list.length ? list : ['Run48_Base'];
    if (c && typeof c === 'object') strategyCache.set(c, names);
    return names;
  };
  // ---- list & filters ----------------------------------------------------
  // search text: code, name, strategies, TF pairs, trigger TF, side, note
  const searchText = c => [c.symbol, String(c.symbol || '').replace('KQ.i@', ''), c.name, shortName(c.name),
    cardStrategies(c).join(' '), pairText(c), c.micro_tf, c.direction === 'long' ? 'long 多' : 'short 空',
    c.note || '', (c.reasons || []).join(' ')].join(' ').toLowerCase();
  const WIN_DAYS = { '3d': 3, '7d': 7, '14d': 14, '30d': 30, 'all': 0 };
  function maxCardTime(cards) {
    let m = 0;
    for (const c of cards || []) { const t = Number(c.signal_time || 0); if (t > m) m = t; }
    return m;
  }
  function inTimeWindow(c, winKey, maxTs) {
    const days = WIN_DAYS[winKey] || 0;
    if (!days || !maxTs) return true;
    if (c.id === state.curId || c.status === 'judged' || (state.filters.track === 'all' && position(c)?.status === 'open')) return true;
    return Number(c.signal_time || 0) >= maxTs - days * 86400;
  }
  const HIGH_RETURN_STRATS = [
    'Run48_Base',
    'NR-P1_B3B_X1d',
    'NR-P1_B3B_LC6',
    'P-G10m_Char1v2_R2',
    'P-G10m_Char1v1_R2',
    'P-G10m_StepBE_W25',
    'ZP-5m10m_Skip510',
    'ZP-5m10m_LC6',
    'P-G120_Tiered',
    'P-G120',
    'U3-Wave_Tiered',
    'S-B1_StepBE_W25',
    'F-SB1_StepBE',
    'P-H05',
    'WTA-E0_ZC3T_Slope',
    'WTA-Onset_ZC3T_Slope',
    'ZC510_All_NonCR_Wait3R',
    'ZC510_All_NonCR_BigA2_Wait3R',
  ];
  const HIGH_RETURN_SET = new Set(HIGH_RETURN_STRATS);
  const LEGACY_21_HIDDEN = new Set([
    'P-DRL', 'P-G10m', 'S-E2_2L3L', 'S-B1_Intra',
    'M-Fan_Onset', 'M-Chan_Turn', 'Run48_D6_ContFail', 'NR-P3_Big_120m2d',
  ]);
  function strategyNames() {
    if (state.queueSource && state.queueSource !== 'live') {
      return [...new Set((state.list?.cards || []).flatMap(cardStrategies).filter(Boolean))];
    }
    const shadow = state.shadow || {};
    if (!shadow.review_memberships) return [];
    const raw = [...new Set([...Object.values(shadow.scopes || {}).flat().map(x => x.name), ...Object.keys(shadow.review_memberships || {})].filter(Boolean))];
    if (raw.some(n => HIGH_RETURN_SET.has(n) && n !== 'P-G120' && n !== 'P-H05' && n !== 'Run48_Base')) {
      const kept = HIGH_RETURN_STRATS.filter(n => raw.includes(n));
      const custom = raw.filter(n => !HIGH_RETURN_SET.has(n) && !LEGACY_21_HIDDEN.has(n));
      return [...kept, ...custom];
    }
    return raw;
  }
  function matchTrack(c, trk) {
    if (!trk || trk === 'all') return true;
    return state.membershipSets?.get(trk)?.has(c.card_id || c.id) || cardStrategies(c).includes(trk);
  }
  function visible() {
    const f = state.filters, cards = state.list?.cards || [], q = String(f.q || '').trim().toLowerCase(), maxTs = maxCardTime(cards);
    const out = cards.filter(c => (!q || searchText(c).includes(q))
      && inTimeWindow(c, f.win, maxTs)
      && matchTrack(c, f.track)
      && (f.dir === 'all' || c.direction === f.dir)
      && matchesQueuePnl(c, f.pnl, false)
      && (f.status === 'all' || c.status === f.status || c.id === state.curId)
      && (f.symbol === 'all' || c.symbol === f.symbol)
      && (f.track !== 'all' || f.pos === 'all' || (f.pos === 'none' ? !position(c) : position(c)?.status === f.pos)));
    if (isResearchQueue()) {
      out.sort((a, b) => (Number(a.rank_index || 1e9) - Number(b.rank_index || 1e9)) || (Number(b.signal_time || 0) - Number(a.signal_time || 0)));
    }
    return out;
  }

  const normSym = s => String(s || '').replace(/^tianqin:/i, '').trim();
  // Called on every chart frame while panning; index the list once per download (15k+ cards) instead of filtering it.
  let liveSignalList = null;
  let sigIndex = { list: null, map: null };
  function signalsFor(symbol, tf) {
    const sym = normSym(symbol), t = String(tf || '').trim().toLowerCase();
    if (!sym || !t) return [];
    const cards = (liveSignalList || (!isResearchQueue() ? state.list : null))?.cards || [];
    if (sigIndex.list !== cards) {
      const map = new Map();
      for (const c of cards) { const k = normSym(c.symbol) + '|' + String(c.micro_tf || '').toLowerCase(); if (!map.has(k)) map.set(k, []); map.get(k).push(c); }
      sigIndex = { list: cards, map };
    }
    return sigIndex.map.get(sym + '|' + t) || [];
  }
  function findNearbySignal(symbol, tf, barTime, barTimes = []) {
    const target = Number(barTime);
    if (!Number.isFinite(target)) return null;
    const sigs = signalsFor(symbol, tf);
    if (!sigs.length) return null;
    const exact = sigs.find(c => Number(c.signal_time) === target);
    if (exact) return { signal: exact, offset: 0 };
    if (Array.isArray(barTimes) && barTimes.length) {
      const idx = barTimes.findIndex(t => Number(t) === target);
      if (idx >= 0) {
        const prevT = idx > 0 ? Number(barTimes[idx - 1]) : null;
        const nextT = idx + 1 < barTimes.length ? Number(barTimes[idx + 1]) : null;
        const near = sigs.find(c => Number(c.signal_time) === prevT || Number(c.signal_time) === nextT);
        if (near) return { signal: near, offset: Number(near.signal_time) === prevT ? -1 : 1 };
      }
    }
    return null;
  }

  // The card list is ~16 MB: concurrent callers share one download, and a list fetched in the last 15 s is
  // reused (page start + entering the mode used to download it twice). force: data changed, always ask the server
  // (an unchanged list still comes back as a body-less 304, see apiCached).
  let listInFlight = null, listAt = 0;
  const prefetched = new Map(), PREFETCH_TTL = 20000, PREFETCH_MAX = 6;  // next-card + hover prefetch (see fetchCard)
  async function refreshList({ silent = false, force = false } = {}) {
    if (state.favoriteOpening || clearingResearchQueues) return;
    if (force) prefetched.clear();  // a judgment / filing changed data: never reuse a copy fetched before it
    if (listInFlight) { await listInFlight; if (!force) return; }
    if (!force && state.list && loadedSource === state.queueSource && Date.now() - listAt < 15000) return;
    listInFlight = loadList({ silent }).finally(() => { listInFlight = null; });
    return listInFlight;
  }
  const isResearchQueue = () => !!(state.queueSource && state.queueSource !== 'live');
  const queueCardUrl = id => isResearchQueue()
    ? ('/api/research-queues/' + encodeURIComponent(state.queueSource) + '/cards/' + encodeURIComponent(id))
    : ('/api/model-review/cards/' + encodeURIComponent(id));
  let loadedSource = null, ledgerPayload = null;
  async function loadList({ silent = false } = {}) {
    const source = state.queueSource;
    const active = () => source === state.queueSource && !state.favoriteOpening;
    const redraw = () => { renderBadge(); if (state.on) renderQueue(); };
    const requests = [
      api('/api/research-queues').then(rq => {
        const queues = rq?.queues || [];
        const changed = JSON.stringify(queues) !== JSON.stringify(state.researchQueues);
        if (changed) {
          state.researchQueues = queues;
          if (state.on && state.queueTab === 'view') renderQueue();
        }
      }),
      apiCached('/api/live-monitor/ledger').then(led => {
        if (led === ledgerPayload) return;
        ledgerPayload = led;
        state.ledgerRows = led?.rows || [];
        state.ledgerBySignal = Object.fromEntries(state.ledgerRows.filter(r => r.signal_id).map(r => [r.signal_id, r]));
        redraw();
      }),
      apiCached('/api/live-monitor/shadow-ledgers').then(shadow => {
        if (shadow === state.shadow) return;
        state.shadow = shadow;
        state.membershipSets = new Map(Object.entries(shadow?.review_memberships || {}).map(([name, ids]) => [name, new Set(ids)]));
        if (state.on && state.queueTab === 'shadow') renderQueue();
      }),
    ];
    const ancillary = Promise.allSettled(requests);
    const updateLive = list => {
      if (liveSignalList === list) return;
      liveSignalList = list;
      state.listCache.live = list;
      root.ResearchUI?.redrawModelSignals?.();
    };
    const live = source !== 'live' && !liveSignalList
      ? apiCached('/api/model-review/cards').then(updateLive).catch(() => {})
      : null;
    try {
      const list = source === 'live' ? await apiCached('/api/model-review/cards')
        : await api('/api/research-queues/' + encodeURIComponent(source));
      state.listCache[source] = list;
      if (active()) {
        const changed = state.list !== list || state.error;
        state.list = list;
        state.error = null;
        loadedSource = source;
        listAt = Date.now();
        if (changed) redraw();
      }
      if (source === 'live') updateLive(list);
    } catch (err) {
      if (active()) {
        state.error = '模型复盘列表读取失败：' + err.message;
        if (!silent) toast(state.error);
        redraw();
      }
    }
    await Promise.all([ancillary, live]);
  }

  function renderBadge() {
    const badge = $('modelReviewBadge');
    if (!badge) return;
    const cards = state.list?.cards || [], maxTs = maxCardTime(cards);
    const todo = cards.filter(c => c.status === 'todo' && inTimeWindow(c, state.filters.win || '7d', maxTs)).length;
    badge.hidden = !todo; badge.textContent = String(todo);
    badge.className = 'live-monitor-badge' + (todo ? ' has-unreviewed' : '');
  }

  function incubatorPosition(sig) {
    if (sig.signal_kind && sig.signal_kind !== 'entry') return null;
    const status = sig.result?.status ?? sig.model?.status;
    if (status !== 'open' && status !== 'closed') return null;
    const net = sig.result?.net_2t_r ?? sig.model?.net_2t_r;
    const value = net ?? sig.result?.R ?? sig.model?.R;
    const R = value != null && value !== '' && Number.isFinite(Number(value)) ? Number(value) : null;
    return { status, R, net, pending: sig.model?.reason === 'pending_open' };
  }

  function matchesQueuePnl(signal, filter, isIncubator) {
    if (!filter || filter === 'all') return true;
    const pos = isIncubator ? incubatorPosition(signal) : position(signal);
    if (!pos || pos.stale || pos.pending || !['open', 'closed'].includes(pos.status)) return false;
    const value = !isIncubator && pos.status === 'open' ? pos.pct ?? pos.R : pos.R;
    if (value == null || value === '' || !Number.isFinite(Number(value))) return false;
    return filter === 'profit' ? Number(value) > 0 : Number(value) < 0;
  }

  function incubatorPnl(sig) {
    const pos = incubatorPosition(sig);
    if (!pos) return '';
    if (pos.pending || pos.R == null) return pos.status === 'open' ? '<span class="mr-pos open">持仓</span>' : '';
    const label = pos.status === 'open' ? '持 ' : '';
    return `<span class="mr-pos ${pos.status} ${pos.R >= 0 ? 'up' : 'down'}" title="${pos.net == null ? '账本毛R' : '账本净R（扣2跳）'}">${label}${fmtR(pos.R)}${pos.net == null ? ' 毛' : ''}</span>`;
  }

  const QUEUE_PAGE_SIZE = 120;
  let queueViewKey = '', queuePage = 0;
  let clearingResearchQueues = false;

  async function clearResearchQueueHistory() {
    if (clearingResearchQueues || state.favoriteOpening || state.loadingId || state.saving) return;
    if (!root.confirm('删除磁盘上所有研究清单？此操作无法撤销。')) return;
    clearingResearchQueues = true;
    viewQueueRequest++;
    renderQueue();
    try {
      if (listInFlight) await listInFlight;
      const result = await api('/api/research-queues', { method: 'DELETE' });
      state.researchQueues = result.queues;
      for (const source of Object.keys(state.listCache)) {
        if (source !== 'live') delete state.listCache[source];
      }
      clearingResearchQueues = false;
      if (isResearchQueue()) selectQueueSource('live');
      toast('已删除 ' + result.deleted + ' 份历史清单');
    } catch (err) {
      clearingResearchQueues = false;
      void refreshList({ force: true, silent: true });
      toast('清空历史列表失败：' + err.message);
    } finally {
      clearingResearchQueues = false;
      if (state.on) renderQueue();
    }
  }

  function renderQueue({ followActive = false } = {}) {
    const el = $('modelReviewQueue');
    if (!el) return;
    const f = state.filters, isInc = state.queueTab === 'incubator';
    const researchQueues = state.queueTab === 'view' ? state.researchQueues : [];
    const incAll = isInc ? (root.IncubatorSignalsUI?.state?.data?.signals || []) : [];
    const all = isInc ? incAll : (state.list?.cards || []);
    const incUI = root.IncubatorSignalsUI;
    const selectedInc = isInc ? incUI?.getSelectedStrategyIds?.() ?? null : null;
    const selectedIncSet = selectedInc === null ? null : new Set(selectedInc);
    const picker = el.querySelector?.('[data-mr-inc-picker]');
    const pickerOpen = picker?.open;
    const pickerScroll = picker?.querySelector('.mr-inc-options')?.scrollTop || 0;
    const focusedChoice = picker?.contains(root.document?.activeElement) && root.document.activeElement.type === 'checkbox'
      ? root.document.activeElement.value : null;
    const viewKey = JSON.stringify([state.queueTab, state.queueSource, f, selectedInc]);
    if (queueViewKey !== viewKey) {
      queueViewKey = viewKey;
      queuePage = 0;
    }
    const maxTs = maxCardTime(all);
    const matchItemTrack = (item, t) => isInc ? (selectedIncSet === null || selectedIncSet.has(item?.strategy_id)) : matchTrack(item, t);
    const winPool = all.filter(c => inTimeWindow(c, f.win, maxTs) && matchItemTrack(c, f.track));
    const count = fn => winPool.filter(fn).length;
    const countWin = w => all.filter(c => inTimeWindow(c, w, maxTs) && matchItemTrack(c, f.track)).length;
    const names = state.queueTab === 'shadow' ? strategyNames() : [];
    const trackCounts = new Map();
    if (isInc) {
      for (const sig of all) {
        if (inTimeWindow(sig, f.win, maxTs)) trackCounts.set(sig.strategy_id, (trackCounts.get(sig.strategy_id) || 0) + 1);
      }
    } else if (state.queueTab === 'shadow') {
      let total = 0;
      const counts = names.map(name => [name, state.membershipSets?.get(name), 0]);
      for (const card of all) {
        if (!inTimeWindow(card, f.win, maxTs)) continue;
        total++;
        const strategies = cardStrategies(card);
        const id = card.card_id || card.id;
        for (const entry of counts) {
          if (entry[1]?.has(id) || strategies.includes(entry[0])) entry[2]++;
        }
      }
      trackCounts.set('all', total);
      for (const [name,, count] of counts) trackCounts.set(name, count);
    }
    const countTrk = t => trackCounts.get(t) || 0;
    const seg = (key, val, label, n) => `<button type="button" class="${f[key] === val ? 'active' : ''}" data-mr-filter="${key}" data-mr-value="${val}">${label}${n == null ? '' : ` <span class="mr-n">${n}</span>`}</button>`;
    const symbols = [...new Set(winPool.map(c => c.symbol).filter(Boolean))].sort();
    let h = `<div class="mr-queue-head sidebar-nav-head">
        <nav class="contracts-view-switch" aria-label="左侧面板">
          <button type="button" data-mr-act="to-contracts">合约</button>
          <button type="button" data-mr-act="to-matrix">矩阵</button>
          <button type="button" class="active" aria-current="page">信号</button>
        </nav>
      </div>
      ${state.error ? `<div class="mr-error" role="alert">${esc(state.error)}</div>` : ''}
      <div class="mr-seg mr-queue-tab-switch" role="tablist" aria-label="信号队列模式">
        <button type="button" class="${state.queueTab === 'view' ? 'active' : ''}" data-mr-queue-tab="view">视图</button>
        <button type="button" class="${state.queueTab === 'shadow' ? 'active' : ''}" data-mr-queue-tab="shadow">影子</button>
        <button type="button" class="${state.queueTab === 'incubator' ? 'active' : ''}" data-mr-queue-tab="incubator">预备</button>
      </div>
      ${state.queueTab === 'view' ? `<div class="mr-seg">
        <button type="button" data-mr-act="clear-queue-history"${clearingResearchQueues || !researchQueues.length ? ' disabled' : ''}>${clearingResearchQueues ? '正在清空…' : '清空历史列表'}</button>
      </div>` : ''}
      ${state.queueTab === 'view' ? `<select id="mrQueueSelect" class="mr-queue-select" aria-label="队列来源" data-mr-queue><option value="live" ${!isResearchQueue() ? 'selected' : ''}>视图</option>${researchQueues.map(q => `<option value="${esc(q.id)}" ${state.queueSource === q.id ? 'selected' : ''}>🔬 ${esc(q.title || q.id)} (${q.count})</option>`).join('')}</select>` : ''}
      ${state.queueTab === 'shadow' ? `<select id="mrStrategyFilter" class="mr-queue-select" aria-label="选择策略" data-mr-select="track"><option value="all" ${f.track === 'all' ? 'selected' : ''}>全部策略 (${countTrk('all')})</option>${names.map(name => `<option value="${esc(name)}" ${f.track === name ? 'selected' : ''}>${esc(name)} (${countTrk(name)})</option>`).join('')}</select>` : ''}
      ${isInc ? `<details class="mr-inc-picker" data-mr-inc-picker${pickerOpen ? ' open' : ''}>
        <summary aria-label="选择预备役策略">预备役：${esc(incUI?.strategyFilterLabel?.() || '全部')}</summary>
        <div class="mr-inc-options">${incUI?.strategyFilterOptions?.(trackCounts) || ''}</div>
      </details>` : ''}
      <div class="mr-seg">${seg('win', '3d', '3d', countWin('3d'))}${seg('win', '7d', '7d', countWin('7d'))}${seg('win', '14d', '14d', countWin('14d'))}${seg('win', '30d', '30d', countWin('30d'))}${seg('win', 'all', '全部', countWin('all'))}</div>
      <div class="mr-seg">${seg('pnl', 'profit', '盈利', count(c => matchesQueuePnl(c, 'profit', isInc)))}${seg('pnl', 'loss', '亏损', count(c => matchesQueuePnl(c, 'loss', isInc)))}${seg('pnl', 'all', '全部', null)}</div>
      <div class="mr-filter-row">
        <div class="mr-seg mr-seg-compact">${seg('dir', 'all', 'All', null)}${seg('dir', 'long', '多', count(c => c.direction === 'long'))}${seg('dir', 'short', '空', count(c => c.direction === 'short'))}</div>
        <select data-mr-select="symbol" aria-label="筛选品种"><option value="all">全部品种</option>${symbols.map(s => `<option value="${esc(s)}" ${f.symbol === s ? 'selected' : ''}>${esc(s.replace('KQ.i@', ''))} ${esc(shortName(all.find(c => c.symbol === s)?.name))}</option>`).join('')}</select>
      </div>
      <input type="search" class="mr-search" data-mr-search value="${esc(f.q || '')}" placeholder="⌕ 搜索品种、代码、周期或备注" autocomplete="off">`;
    let day = '', list = '';
    const pageRows = (rows, activeId, idOf) => {
      const activeIndex = followActive && activeId ? rows.findIndex(row => idOf(row) === activeId) : -1;
      if (activeIndex >= 0) queuePage = Math.floor(activeIndex / QUEUE_PAGE_SIZE);
      const lastPage = Math.max(0, Math.ceil(rows.length / QUEUE_PAGE_SIZE) - 1);
      queuePage = Math.min(queuePage, lastPage);
      const start = queuePage * QUEUE_PAGE_SIZE;
      if (lastPage) list += `<div class="mr-seg" aria-label="信号分页">
        <button type="button" data-mr-act="prev-page" ${queuePage ? '' : 'disabled'}>上一页</button>
        <span>${queuePage+1}/${lastPage+1} · ${rows.length} 条</span>
        <button type="button" data-mr-act="next-page" ${queuePage < lastPage ? '' : 'disabled'}>下一页</button>
      </div>`;
      return rows.slice(start, start + QUEUE_PAGE_SIZE);
    };
    if (isInc) {
      const qLower = (f.q || '').trim().toLowerCase();
      const incRows = winPool.filter(sig => {
        if (!sig || !matchesQueuePnl(sig, f.pnl, true)) return false;
        if (f.dir !== 'all' && sig.direction !== f.dir) return false;
        if (f.symbol !== 'all' && sig.symbol !== f.symbol) return false;
        if (qLower) {
          const hay = [sig.symbol, sig.name, sig.micro_tf, sig.timeframe, sig.label, sig.strategy_id, sig.note].filter(Boolean).join(' ').toLowerCase();
          if (!hay.includes(qLower)) return false;
        }
        return true;
      }).sort((a, b) => (Number(a.rank_index || 1e9) - Number(b.rank_index || 1e9)) || Number(b.signal_time || 0) - Number(a.signal_time || 0));
      for (const sig of pageRows(incRows, state.curIncId, row => row.id)) {
        const d = wallDt(sig.signal_time).slice(0, 10);
        if (d !== day) { day = d; list += `<div class="mr-date">${esc(day)}</div>`; }
        const badge = sig.signal_kind === 'exit_alert' ? '⚠️ ' : '🧪 ';
        const tf = sig.micro_tf || sig.timeframe || '';
        const symLabel = shortName(sig.name) || String(sig.symbol || '').replace('KQ.i@', '');
        list += `<button type="button" class="mr-row ${sig.id === state.curIncId ? 'active' : ''} ${sig.id === state.loadingIncId ? 'loading' : ''}" data-mr-inc-sig="${esc(sig.id)}">
          <span class="mr-time">${esc(wallDt(sig.signal_time).slice(11))}</span>
          <span class="mr-name"><b>${esc(symLabel)}</b> ${dirTag(sig.direction)}<br><span class="mr-pair"><span class="mr-strat-tag" title="${esc(sig.label || '')}">${esc(badge + (sig.strategy_id || sig.label || '预备役'))}</span> <span class="mr-pair-tf">${esc(tf)}</span></span></span>
          <span class="mr-state">${incubatorPnl(sig)}</span></button>`;
      }
      if (!incRows.length) list += `<div class="empty-copy">${root.IncubatorSignalsUI?.state?.data ? '当前筛选下没有预备役信号' : '正在读取预备役信号…'}</div>`;
    } else {
      const rows = visible(), rankedRq = isResearchQueue() && rows.some(c => c.rank_index != null);
      for (const c of pageRows(rows, state.loadingId || state.curId, row => row.id)) {
        if (!rankedRq) {
          const d = wallDt(c.signal_time).slice(0, 10);
          if (d !== day) { day = d; list += `<div class="mr-date">${esc(day)}</div>`; }
        }
        const p = position(c);
        const res = p ? (p.status === 'open' ? `<span class="mr-pos open">持 ${fmtPct(p.pct)}</span>` : p.R != null ? `<span class="mr-pos closed ${Number(p.R) >= 0 ? 'up' : 'down'}">${fmtR(p.R)}</span>` : '') : '';
        const qBadge = c.status === 'judged' ? `<span title="已标记有疑问">📌</span>` : '';
        const strats = cardStrategies(c);
        const stratTags = strats.map(s => `<span class="mr-strat-tag">${esc(s)}</span>`).join(' ');
        const cap7Badge = (c.in_core3_cap7 || c.result?.in_core3_cap7) ? `<span class="mr-strat-tag cap7">🛡️Cap7</span> ` : '';
        const rankPrefix = c.rank_index != null ? `<span class="mr-rank">#${String(c.rank_index).padStart(2, '0')}</span> ` : '';
        const noteLine = c.note ? `<span class="mr-row-note" title="${esc(c.note)}">💬 ${esc(c.note)}</span>` : '';
        list += `<button type="button" class="mr-row ${c.id === state.curId ? 'active' : ''} ${c.id === state.loadingId ? 'loading' : ''}" data-mr-card="${esc(c.id)}">
          <span class="mr-time">${esc(rankedRq ? wallDt(c.signal_time).slice(5) : wallDt(c.signal_time).slice(11))}</span>
          <span class="mr-name">${rankPrefix}<b>${esc(shortName(c.name))}</b> ${dirTag(c.direction)}<br><span class="mr-pair">${cap7Badge}${stratTags} <span class="mr-pair-tf">${esc(pairText(c))}</span></span></span>
          <span class="mr-state">${qBadge}${c.entry_rating || c.exit_rating ? `<span class="mr-q-rate" title="入场 / 离场评价">入${ratingShort(c.entry_rating) || '–'}出${ratingShort(c.exit_rating) || '–'}</span>` : ''}${res ? '<br>' + res : ''}</span>
          ${noteLine}</button>`;
      }
      if (!rows.length) list += `<div class="empty-copy">${state.list ? '当前筛选下没有信号' : '正在读取…'}</div>`;
    }
    // while the search box has focus, only the rows change (keeps focus and IME composition)
    const searchBox = el.querySelector?.('[data-mr-search]'), rowsEl = el.querySelector?.('[data-mr-rows]');
    if (searchBox && rowsEl && root.document?.activeElement === searchBox) { rowsEl.innerHTML = list; root.FavoritesUI?.decorateSignals?.(); return; }
    el.innerHTML = h + `<div class="mr-rows" data-mr-rows>${list}</div>`;
    const options = el.querySelector?.('.mr-inc-options');
    if (options && pickerOpen) {
      options.scrollTop = pickerScroll;
      if (focusedChoice !== null) {
        [...options.querySelectorAll('input[type="checkbox"]')].find(box => box.value === focusedChoice)?.focus({ preventScroll: true });
      }
    }
    root.FavoritesUI?.decorateSignals?.();
  }

  // ---- card ----------------------------------------------------------------
  function restoreDraftMap(card) {
    const raw = card?.judgment?.draft_marks;
    const out = {};
    if (!raw || typeof raw !== 'object' || !root.ResearchUI?.sampleToDraft) return out;
    for (const [k, val] of Object.entries(raw)) {
      if (val && typeof val === 'object') out[k] = root.ResearchUI.sampleToDraft(val);
    }
    return out;
  }
  // The next cards down the queue are fetched in the background once a card is shown, so stepping through the
  // queue does not wait on the server. A prefetched copy is used once, only while fresh (20 s).
  function fetchCard(id) {
    const hit = prefetched.get(id);
    prefetched.delete(id);
    if (hit && Date.now() - hit.at < PREFETCH_TTL) return hit.promise;
    return api(queueCardUrl(id));
  }
  // Keeps at most PREFETCH_MAX copies (each card is ~1.3 MB); expired ones are dropped first.
  function prefetchOne(id) {
    if (!id || id === state.curId || id === state.loadingId) return;
    const hit = prefetched.get(id);
    if (hit && Date.now() - hit.at < PREFETCH_TTL) return;
    for (const [k, v] of prefetched) if (Date.now() - v.at >= PREFETCH_TTL) prefetched.delete(k);
    while (prefetched.size >= PREFETCH_MAX) prefetched.delete(prefetched.keys().next().value);
    const promise = api(queueCardUrl(id));
    promise.catch(() => { if (prefetched.get(id)?.promise === promise) prefetched.delete(id); });
    prefetched.set(id, { at: Date.now(), promise });
  }
  function prefetchAfter(id) {
    const rows = visible(), k = rows.findIndex(c => c.id === id);
    if (k < 0) return;
    for (const c of [rows[k + 1], rows[k + 2], rows[k - 1]]) if (c) prefetchOne(c.id);
  }
  // Switching cards only moves the highlight (rebuilding the ~100-row queue twice per click was a third of the lag,
  // ZPJ 2026-11-15). Returns false when a row is missing, so the caller rebuilds the queue instead.
  function markQueueRows() {
    const rows = $('modelReviewQueue')?.querySelectorAll?.('[data-mr-card]');
    if (!rows?.length) return false;
    let cur = !state.curId, loading = !state.loadingId;
    for (const b of rows) {
      const id = b.dataset?.mrCard;
      if (id === state.curId) cur = true;
      if (id === state.loadingId) loading = true;
      b.classList.toggle('active', id === state.curId);
      b.classList.toggle('loading', id === state.loadingId);
    }
    return cur && loading;
  }
  // light: the queue is already on screen with the same filters (row click, next / previous); just move the highlight.
  // A click while another card is still loading is not dropped: the last one clicked opens right after (ZPJ 2026-11-15
  // 「点了要等一下才换」). Each switch's time is shown beside the main TF title (取卡 = waiting for the card, 画 = drawing).
  let paintSeq = 0;
  function sliceCardDataset(card, wantFuture) {
    const ds = card.datasets.micro;
    return card.queue_id && !wantFuture
      ? { ...ds, bars: (ds.bars || []).filter(b => Number(b.time) <= Number(card.micro.trigger_time)) }
      : ds;
  }
  async function paintScoringCard(card, { reload = true, wantFuture = state.futureVisible } = {}) {
    if (!card?.queue_id) return false;
    const seq = ++paintSeq;
    const shown = sliceCardDataset(card, wantFuture);
    if (!shown.bars?.length) return false;
    if (reload) {
      const ok = await root.ResearchUI?.loadModelReviewCard?.(card, shown, { strategyId: DRAW_STRATEGY, keepRightPane: true, keepDraft: true, refitScoringRange: true });
      if (ok === false || seq !== paintSeq || state.curId !== card.card_id) return false;
    }
    state.renderedFutureVisible = Boolean(wantFuture);
    const chart = root.ResearchUI?.mainChart?.();
    const start = card.event?.scoring_window_start_ts;
    const lastTime = shown.bars[shown.bars.length - 1]?.time;
    const raf = root.requestAnimationFrame || (f => setTimeout(f, 0));
    if (chart && start != null && lastTime != null) {
      raf(() => {
        if (seq !== paintSeq || state.curId !== card.card_id) return;
        chart.timeScale?.()?.setVisibleRange?.({ from: Number(start), to: Number(lastTime) });
      });
    }
    return true;
  }
  async function toggleFutureBars() {
    if (!state.card?.queue_id || state.saving || state.togglingFuture || state.loadingId) return false;
    const prev = state.renderedFutureVisible;
    const want = !prev;
    state.togglingFuture = true;
    state.futureVisible = want;
    renderBanner();
    try {
      const ok = await paintScoringCard(state.card, { reload: true, wantFuture: want });
      if (!ok) {
        state.futureVisible = state.renderedFutureVisible;
        toast('切换后续K线失败，已恢复原显示状态');
      }
      return ok;
    } catch (err) {
      state.futureVisible = state.renderedFutureVisible;
      toast('切换后续K线失败：' + err.message);
      return false;
    } finally {
      state.togglingFuture = false;
      renderBanner();
    }
  }
  let pendingOpen = null;
  async function openCard(id, { light = false, guarded = false, keepRightPane = false } = {}) {
    if (!id || state.saving || state.togglingFuture || (state.favoriteOpening && !guarded)) return false;
    if (state.loadingId) { if (id !== state.loadingId) { pendingOpen = { id, light }; markQueuePending(id); } return false; }
    if (!guarded && id !== state.curId && root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
    const queue = () => { if (!light || !markQueueRows()) renderQueue({ followActive: true }); };
    const now = () => root.performance?.now?.() ?? Date.now(), t0 = now();
    let tCard = null;
    const signalHighlightEpoch = root.ResearchUI?.signalHighlightEpoch?.();
    state.loadingId = id; queue();
    try {
      const card = await fetchCard(id);
      tCard = now();
      if (state.loadingId !== id) return false;
      state.inPlacePreview = false;
      const savedDrafts = restoreDraftMap(card);
      const wantFuture = card.queue_id ? Boolean(state.futureVisible) : true;
      const shownDs = sliceCardDataset(card, wantFuture);
      const ok = await root.ResearchUI?.loadModelReviewCard?.(card, shownDs, { strategyId: DRAW_STRATEGY, draft: savedDrafts.micro || null, keepRightPane, signalHighlightEpoch });
      if (ok === false) throw new Error('图表载入失败');
      state.error = null; state.curId = id; state.card = card;
      state.renderedFutureVisible = wantFuture;
      if (card.queue_id) await paintScoringCard(card, { reload: false, wantFuture });
      Object.assign(state, { macroIdx: 0, mainIsMicro: true, drafts: savedDrafts, escBackup: null, remarkArmed: false });
      if (!Object.prototype.hasOwnProperty.call(state.remark, id) && card.judgment?.remark_entry_time != null) state.remark[id] = card.judgment.remark_entry_time;
      renderMacro(); applyMine();
      setTimeout(() => prefetchAfter(id), 0);
      const raf = root.requestAnimationFrame || (f => setTimeout(f, 16));
      raf(() => raf(() => {
        if (state.curId !== id) return;
        state.lastSwitch = { id, total: now() - t0, card: tCard - t0, draw: now() - tCard };
        (state.switchTimes ||= []).push(state.lastSwitch); if (state.switchTimes.length > 50) state.switchTimes.shift();
        renderSwitchTime();
      }));
      return true;
    } catch (err) { state.error = err.message; toast('打开卡片失败：' + err.message); renderQueue({ followActive: true }); return false; }
    finally {
      if (state.loadingId === id) state.loadingId = null;
      queue(); renderSide(); renderBanner();
      const next = pendingOpen; pendingOpen = null;
      if (next && next.id !== state.curId) setTimeout(() => { if (state.on) void openCard(next.id, { light: next.light }); }, 0);
    }
  }
  function markQueuePending(id) {
    for (const b of $('modelReviewQueue')?.querySelectorAll?.('[data-mr-card]') || []) b.classList.toggle('pending', b.dataset?.mrCard === id);
  }
  function switchTimeHtml() {
    const s = state.lastSwitch;
    if (!s || s.id !== state.curId) return '';
    const f = ms => (ms / 1000).toFixed(2);
    return ` <span class="mr-switch-time" title="切换耗时：取卡 = 等这张卡的数据（服务器 + 下载），画 = 画主图和副图。卡的话把这个数告诉 Claude">⏱ ${f(s.total)} s（取卡 ${f(s.card)} · 画 ${f(s.draw)}）</span>`;
  }
  function renderSwitchTime() {
    const tag = $('modelReviewMainTf');
    if (!tag || tag.hidden) return;
    tag.querySelector?.('.mr-switch-time')?.remove?.();
    const html = switchTimeHtml();
    if (html) tag.insertAdjacentHTML?.('beforeend', html);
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
    if (box) { box.hidden = true; box.innerHTML = ''; }
    root.MacroChartUI?.destroy?.();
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

  function serializeDraftMarks() {
    if (!state.card) return null;
    const out = {};
    const trigT = state.card.micro?.trigger_time ?? null;
    for (const v of tfDrafts()) {
      const d = v.draft;
      if (!d) continue;
      const segs = (d.ma_segments || []).map(s => ({ id: String(s.id), period: Number(s.period), start_time: s.start_time, end_time: s.end_time, semantic_role: s.semantic_role, annotation_role: s.annotation_role, note: String(s.note || '') }));
      const hasUserSeg = segs.some(s => !String(s.id).startsWith('model-'));
      const hasEntryBox = isBox(d.entry_candles);
      const hasExitBox = isBox(d.exit_candles);
      const hasCustomMainT = d.main_judgment_time != null && (v.key !== 'micro' || d.main_judgment_time !== trigT);
      if (hasUserSeg || hasEntryBox || hasExitBox || hasCustomMainT) {
        out[v.key] = {
          tf: v.tf,
          dataset_id: v.dataset?.dataset_id || null,
          ma_segments: segs,
          main_judgment_time: d.main_judgment_time ?? null,
          entry_candles: hasEntryBox ? { ...d.entry_candles } : null,
          exit_candles: hasExitBox ? { ...d.exit_candles } : null,
        };
      }
    }
    return Object.keys(out).length ? out : null;
  }

  async function postJudgment(label, extra = {}) {
    if (state.favoriteOpening || state.togglingFuture) return false;
    const card = state.card;
    if (!card || state.saving) return false;
    const prev = card.judgment || {};
    const liveNote = $('mrNote') ? $('mrNote').value : (prev.note ?? '');
    const liveHyp = $('mrHypothesis') ? ($('mrHypothesis').value || null) : (prev.hypothesis_id ?? null);
    const remark = Object.prototype.hasOwnProperty.call(state.remark, card.card_id) ? state.remark[card.card_id] : (prev.remark_entry_time ?? null);
    const draftMarks = serializeDraftMarks() || prev.draft_marks || null;
    const body = label === 'clear'
      ? { label: 'clear', reasons: [], note: '', hypothesis_id: null, remark_entry_time: remark, draft_marks: null,
          shape_label: null, entry_label: null, timing_label: null, diff_tags: [] }
      : { label, reasons: extra.reasons ?? (prev.reasons || []), note: extra.note ?? liveNote, hypothesis_id: extra.hypothesis_id !== undefined ? extra.hypothesis_id : liveHyp, remark_entry_time: remark, draft_marks: draftMarks,
          entry_rating: extra.entry_rating !== undefined ? extra.entry_rating : (prev.entry_rating ?? null), exit_rating: extra.exit_rating !== undefined ? extra.exit_rating : (prev.exit_rating ?? null) };
    if (label !== 'clear') {
      for (const key of ['shape_label','entry_label','timing_label','diff_tags']) body[key] = key in extra ? extra[key] : (prev[key] ?? null);
    }
    body.future_visible = Boolean(card.queue_id ? state.renderedFutureVisible : true);
    state.saving = true; renderSide(); renderBanner();
    try {
      const next = await api(queueCardUrl(card.card_id) + '/judgment', { method: 'POST', body: JSON.stringify(body) });
      if (state.card?.card_id !== card.card_id) return false;
      state.card = next;
      applyMine();
      void refreshList({ silent: true, force: true });
      if (next?.bridge_sync && next.bridge_sync.ok === false) {
        toast('评价已保存，但双账本同步失败：' + (next.bridge_sync.error || '未知错误'));
      }
      return true;
    } catch (err) { toast('保存判断失败：' + err.message); return false; }
    finally { state.saving = false; renderSide(); renderBanner(); }
  }

  // 📌 only from Q / Bookmark / a question tag (ZPJ 2026-11-16): notes, ratings and pens save without bookmarking.
  const keepLabel = () => (state.card?.judgment?.label === 'question' ? 'question' : 'note');
  // 💾 保存 (S): this card's notes, ratings and pens (the one save button of a card).
  async function saveCard() {
    if (!state.card) return false;
    const ok = await postJudgment(keepLabel(), { note: String($('mrNote')?.value || '').trim() });
    if (ok) { root.ResearchUI?.clearModelReviewDirty?.(); toast('✓ 已保存这张卡的评价、备注和画笔 · 可以切下一张'); }
    return ok;
  }
  function nextCard() {
    const rows = visible(), i = rows.findIndex(c => c.id === state.curId), next = rows[i + 1];
    if (next) void openCard(next.id, { light: true }); else toast('已是最后一张 · Last card');
  }
  function moveCard(step) {
    const rows = visible(), i = rows.findIndex(c => c.id === state.curId), next = rows[Math.max(0, Math.min(rows.length - 1, i + step))];
    if (next && next.id !== state.curId) void openCard(next.id, { light: true });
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
  // ---- entry / exit ratings (ZPJ 2026-11-16, D-44 revised): good = looks like the way I trade, the entry / exit I want;
  // not good = it does not (a counter-example); not sure = can't tell. Click again to unset. Saved at once.
  const ratingShort = v => ({ good: '✓', not_good: '✗', not_sure: '?' })[v] || '';

  // ---- 「转入 NiceTrend」(ZPJ 2026-11-16): the signals of one move (same symbol, TF and side, inside this card's bars),
  // each already noted on its own card, go together into one STR-V2-0015 case; a card already in a case updates it.
  // A card holds ~1200 bars (weeks): by default only NICE_BARS bars either side of its trigger; 「范围扩大」 = all its bars.
  // Cards already in this card's case are always listed.
  const NICE_BARS = 80;
  function sameMoveCards(c) {
    const bars = c.datasets?.micro?.bars || [], trig = Number(c.micro?.trigger_time ?? c.event?.signal_time);
    let k = bars.findIndex(b => Number(b.time) >= trig); if (k < 0) k = bars.length - 1;
    const wide = state.niceWide?.[c.card_id];
    const t0 = Number(bars[wide ? 0 : Math.max(0, k - NICE_BARS)]?.time), t1 = Number(bars[wide ? bars.length - 1 : Math.min(bars.length - 1, k + NICE_BARS)]?.time);
    const all = state.list?.cards || [], own = all.find(r => r.id === c.card_id)?.nicetrend;
    return all.filter(r => r.symbol === c.event.symbol && r.micro_tf === c.event.micro_tf && r.direction === c.event.direction
      && ((Number(r.signal_time) >= t0 && Number(r.signal_time) <= t1) || r.id === c.card_id || (own && r.nicetrend === own)))
      .sort((a, b) => Number(a.signal_time) - Number(b.signal_time));
  }
  const reviewed = r => Boolean(r.entry_rating || r.exit_rating || r.note || r.status === 'judged' || r.status === 'noted');
  function niceTicks(c) {
    if (!state.nice[c.card_id]) {
      const own = sameMoveCards(c).find(r => r.id === c.card_id)?.nicetrend;
      state.nice[c.card_id] = new Set([c.card_id, ...sameMoveCards(c).filter(r => r.id !== c.card_id && (own ? r.nicetrend === own : reviewed(r) && !r.nicetrend)).map(r => r.id)]);
    }
    return state.nice[c.card_id];
  }
  async function toNiceTrend() {
    const c = state.card;
    if (!c || state.saving) return false;
    const ids = [...niceTicks(c)];
    if (!(await postJudgment(keepLabel(), { note: String($('mrNote')?.value || '').trim() }))) return false;  // this card's latest marks first
    state.saving = true; renderSide();
    try {
      const res = await api('/api/model-review/cards/' + encodeURIComponent(c.card_id) + '/file', { method: 'POST', body: JSON.stringify({ nicetrend: { card_ids: ids } }) });
      if (state.card?.card_id === c.card_id && res.card) state.card = { ...state.card, filings: res.card.filings };
      root.ResearchUI?.clearModelReviewDirty?.();
      const s = res.saved?.[0], a = res.added || {}, sync = res.sync || {};
      const got = [a.pens ? a.pens + ' 条笔' : '', a.entry_candles ? a.entry_candles + ' 个入场框' : '', a.exit_candles ? a.exit_candles + ' 个离场框' : '', a.points ? a.points + ' 个回调结束点' : ''].filter(Boolean).join('、');
      const subs = (sync.created || []).length + (sync.updated || []).length;
      toast((res.updated ? '已更新 ' : '已转入 ') + s.strategy_id + '/' + s.sample_id + '（' + res.signals + ' 个信号' + (got ? '，新加 ' + got : '') + '）' +
        (subs ? '；同步子研究 ' + subs + ' 个样本' : '') + ((res.skipped || []).length ? '；' + res.skipped.length + ' 项不在案例K线范围内，没带上' : '') +
        ((sync.errors || []).length ? '；同步有 ' + sync.errors.length + ' 个错误' : ''));
      delete state.nice[c.card_id];
      void refreshList({ silent: true, force: true });
      return true;
    } catch (err) { toast('转入 NiceTrend 失败：' + err.message); return false; }
    finally { state.saving = false; renderSide(); }
  }

  async function fileSelected() {
    if (state.favoriteOpening) return false;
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
      const overlapNotes = [];
      for (const row of filingRows(c)) {
        if (row.kind !== 'ma' && row.kind !== 'kentry') continue;
        const t = row.draft?.main_judgment_time ?? row.draft?.entry_time ?? row.draft?.entry_candles?.end_time;
        const hit = findNearbySignal(c.event?.symbol, row.tf, t, (row.dataset?.bars || []).map(b => b.time));
        if (hit?.signal) overlapNotes.push(`⚠️ 该位置(${hit.signal.trigger_dt || fmtT(hit.signal.signal_time)})机器已出过信号，非漏单`);
      }
      f.on = {};
      root.ResearchUI?.clearModelReviewDirty?.();
      toast('已存入：' + res.saved.map(x => x.strategy_id + ' ' + x.sample_id).join('，') + (overlapNotes.length ? ' · ' + overlapNotes[0] : ''));
      void refreshList({ silent: true, force: true });
      return true;
    } catch (err) { toast('存入失败，草稿已保留：' + err.message); return false; }
    finally { state.saving = false; renderSide(); }
  }

  // ---- paper-ledger position of each card (shown on the queue rows; ZPJ 2026-11-09) ----
  // The ledger's own numbers: status, R and the % move from entry to exit (or to the last price while open).
  // The queue's filter counters call position() many times per card over 15k+ cards on every redraw: remember each
  // card's answer until the card list or the ledger is replaced (2026-11-15).
  let posCache = { list: null, led: null, map: new WeakMap() };
  function position(c) {
    if (!c || typeof c !== 'object') return positionUncached(c);
    if (posCache.list !== state.list || posCache.led !== state.ledgerBySignal) posCache = { list: state.list, led: state.ledgerBySignal, map: new WeakMap() };
    if (posCache.map.has(c)) return posCache.map.get(c);
    const v = positionUncached(c);
    posCache.map.set(c, v);
    return v;
  }
  function positionUncached(c) {
    // The server re-checks open ledger trades against the newest bars; a stale ledger's frozen profit is not shown.
    if (c?.result?.ledger_stale) return { status: c.result.status, pct: c.result.pct ?? null, R: c.result.R, reason: c.result.reason, stale: true };
    for (const p of c?.pairs || []) {
      const r = state.ledgerBySignal[p.signal_id];
      if (!r) continue;
      const side = r.direction === 'long' ? 1 : -1, entry = Number(r.entry_price);
      const price = Number(r.status === 'closed' ? r.exit_price : r.last_price);
      const pct = entry > 0 && Number.isFinite(price) ? side * (price - entry) / entry * 100 : null;
      return { status: r.status, pct, R: r.ret_r, reason: r.exit_reason };
    }
    if (c?.result) {
      return { status: c.result.status, pct: c.result.pct ?? null, R: c.result.R, reason: c.result.reason };
    }
    return null;
  }
  const fmtPct = v => (v == null || !Number.isFinite(Number(v))) ? '—' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}%`;
  function positionBadge(c) {
    const p = position(c);
    if (!p) return '<span class="mr-pos none">未入账</span>';
    if (p.status === 'stale') return '<span class="mr-pos stale" title="虚拟账本停在入场后不久，没有跟上最新行情；打开卡片会按同一套离场规则用最新K线重算">账本未更新</span>';
    const cls = p.pct == null ? '' : p.pct >= 0 ? 'up' : 'down';
    return p.status === 'open'
      ? `<span class="mr-pos open" title="持仓中 · 浮动 ${fmtR(p.R)}">持仓 <b class="${cls}">${fmtPct(p.pct)}</b></span>`
      : `<span class="mr-pos closed" title="已平仓 · ${esc(EXIT_NAMES[p.reason] || p.reason || '')} · ${fmtR(p.R)}">已平 <b class="${cls}">${fmtPct(p.pct)}</b></span>`;
  }
  // Full-page paper-ledger dashboard (like the mockup's Paper ledger tab) over the workspace; Esc / ✕ returns to the review.
  async function fetchLedgerData(forceRefresh = false) {
    const prevDetails = state.ledgerData?.strategyDetails;
    const prevShadowUpdated = state.ledgerData?.shadow?.updated_at;
    try {
      const led = forceRefresh ? await api('/api/live-monitor/ledger') : await apiCached('/api/live-monitor/ledger');
      const nextData = { ...led };
      state.ledgerError = null;
      try {
        nextData.shadow = forceRefresh ? await api('/api/live-monitor/shadow-ledgers') : await apiCached('/api/live-monitor/shadow-ledgers');
      } catch (_) { /* server not restarted yet: no shadow section */ }
      if ((!nextData.shadow || !nextData.shadow.portfolios) && state.list?.shadow_summary) {
        nextData.shadow = state.list.shadow_summary;
      }
      if (!forceRefresh && prevDetails && nextData.shadow?.updated_at && nextData.shadow.updated_at === prevShadowUpdated) {
        nextData.strategyDetails = prevDetails;
      }
      state.ledgerData = nextData;
    } catch (err) { state.ledgerError = err.message; }
  }
  async function openLedgerPage(forceRefresh = false) {
    if (root.IncubatorBoardUI?.isOpen?.()) {
      try { root.IncubatorBoardUI.close(); } catch (_) {}
    }
    state.ledgerPage = true; root.PaperLedgerUI?.selectStrategy?.(state.filters.track === 'all' ? '__main__' : state.filters.track); renderLedgerPage();
    await refreshLedgerPage(forceRefresh);
  }
  async function refreshLedgerPage(forceRefresh) {
    const inc = root.IncubatorSignalsUI;
    const pendingInc = (forceRefresh || !inc?.state?.data) && inc?.refresh
      ? inc.refresh({ silent: true, force: forceRefresh })
      : null;
    await fetchLedgerData(forceRefresh);
    if (state.ledgerPage) renderLedgerPage();
    if (pendingInc) {
      const data = await pendingInc;
      if (data && state.ledgerPage) renderLedgerPage();
    }
  }
  function closeLedgerPage() { state.ledgerPage = false; renderLedgerPage(); if (state.on) renderQueue(); }
  function renderLedgerPage() {
    const btn = $('modelReviewToggleBtn'); if (btn) { btn.classList.toggle('active', state.ledgerPage); btn.setAttribute('aria-pressed', String(state.ledgerPage)); }
    const box = $('modelReviewLedgerPage');
    if (!box) return;
    box.hidden = !state.ledgerPage;
    if (box.hidden) { box.innerHTML = ''; return; }
    box.innerHTML = `<div class="mr-ledger-head"><h2>📈 Paper ledger <span class="mr-zh">虚拟持仓</span></h2>
        <span class="mr-hint">账本自己的数字（R 不重算）</span>
        <div class="mr-ledger-actions">
          <button type="button" class="quiet-btn" data-mr-act="ledger-refresh" title="重新从服务端读取最新账本">↻ 刷新账本</button>
          <button type="button" class="secondary-btn" data-mr-act="ledger-close">✕ 返回工作台 (Esc)</button>
        </div></div>
      <div id="modelReviewLedgerBody" class="pl-root">${state.ledgerError ? '<div class="mr-error">虚拟持仓读取失败：' + esc(state.ledgerError) + '</div>' : ''}</div>`;
    if (state.ledgerError) return;
    const body = $('modelReviewLedgerBody');
    if (!root.PaperLedgerUI?.render) {
      body.textContent = '账本组件未加载，请刷新工作台后重试。';
      return;
    }
    const handlers = { loadStrategy: name => apiCached('/api/live-monitor/shadow-ledgers?strategy=' + encodeURIComponent(name)), onSelectStrategy: name => { state.filters.track = name === '__main__' ? 'all' : name; }, onOpen: async (sid, row) => {
      const card = (state.list?.cards || []).find(c => c.id === sid || c.card_id === sid || (c.pairs || []).some(p => p.signal_id === sid));
      if (!card) {
        const ui = root.ResearchUI || {}, symbol = row?.symbol, tf = row?.timeframe;
        const wall = String(row?.signal_source_time || row?.entry_dt || '').slice(0, 19).replace(' ', 'T');
        const parsed = wall ? Date.parse(wall + 'Z') / 1000 : NaN;
        const time = Number.isFinite(parsed) ? parsed : Number(row?.signal_time || row?.entry_time);
        if (!symbol || !tf || !Number.isFinite(time) || time <= 0) { toast('没有复盘卡，且缺少定位行情所需的品种、周期或时间'); return; }
        closeLedgerPage();
        if (state.on && !(await exit())) return;
        await ui.selectContract?.(symbol.startsWith('tianqin:') ? symbol : 'tianqin:' + symbol);
        await ui.selectTimeframe?.(tf); ui.jumpChartToTime?.(time);
        toast('该交易没有复盘卡，已定位到行情图'); return;
      }
      closeLedgerPage(); state.filters.win = 'all'; state.filters.status = 'all'; state.filters.pos = 'all';
      if (state.on) void openCard(card.id); else void enter(card.id);
    } };
    try {
      root.PaperLedgerUI.render(body, state.ledgerData || null, handlers);
    } catch (err) {
      body.textContent = '账本显示失败：' + (err?.message || String(err));
    }
  }
  const RATE_OPTS = [['good', '✓符合'], ['not_good', '✕不符'], ['not_sure', '?待定']];

  function formatSignalForAI(item) {
    if (typeof item === 'string') {
      const targetId = item;
      item = (state.curId === targetId && state.card) || (state.list?.cards || []).find(c => c && c.id === targetId) || (liveSignalList?.cards || []).find(c => c && c.id === targetId);
    }
    if (!item) return '';
    const isFull = Boolean(item.event && item.card_id);
    const id = isFull ? item.card_id : item.id;
    const ev = isFull ? item.event : item;
    const j = isFull ? (item.judgment || {}) : item;
    const m = isFull ? item.model : item.result;
    const liveNote = isFull && id === state.curId && $('mrNote') ? $('mrNote').value : (j.note ?? item.note ?? '');
    const note = String(liveNote || '').trim();
    const isQuestion = (j.label ?? item.label) === 'question' || item.status === 'judged';
    const rateText = v => ({ good: '符合', not_good: '不符合', not_sure: '拿不准' })[v] || '';
    const er = rateText(j.entry_rating ?? item.entry_rating);
    const xr = rateText(j.exit_rating ?? item.exit_rating);
    const tags = [
      isQuestion ? '📌有疑问' : null,
      er ? `入场:${er}` : null,
      xr ? `离场:${xr}` : null,
    ].filter(Boolean);
    const dir = ev.direction === 'long' ? '做多' : '做空';
    const strat = cardStrategies(item).join(', ');
    const trigDt = wallDt(ev.signal_time) || ev.trigger_dt || '';
    const exitReason = m?.status === 'open' ? '持仓中' : (EXIT_NAMES[m?.reason] || m?.reason || '已平');
    const resStr = m
      ? `${exitReason} ${rPct(m.R, m.risk ?? item.result?.risk, m.entry ?? item.result?.entry)}`
      : '无模型持仓';
    const lines = [
      `- [${id}] ${shortName(ev.name || ev.symbol)} ${ev.micro_tf} ${dir} · 触发 ${trigDt}`
      + `${strat ? ` · 策略 ${strat}` : ''}`
      + `${tags.length ? ` · ${tags.join(' / ')}` : ''}`,
      `  周期对: ${pairText(ev)} | 模型结果: ${resStr}`
      + `${m?.entry != null ? ` | 入: ${m.entry}` : ''}${m?.stop0 != null ? ` 止损: ${m.stop0}` : ''}`,
    ];
    if (note) lines.push(`  备注: ${note}`);
    return lines.join('\n');
  }

  function formatSignalRef(cardId) {
    if (!cardId) return '';
    const id = String(cardId);
    return isResearchQueue() ? `${state.queueSource}/${id}` : id;
  }

  async function copyText(text) {
    if (!text) return false;
    try {
      await root.navigator?.clipboard?.writeText?.(text);
      return true;
    } catch (_) {
      try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        const ok = Boolean(document.execCommand?.('copy'));
        ta.remove();
        return ok;
      } catch (__) {
        return false;
      }
    }
  }

  async function copySignalsForAI({ single = false } = {}) {
    let list = [];
    if (single) {
      if (!state.card) { toast('请先选择一条信号'); return false; }
      list = [state.card];
    } else {
      const hasReview = c => {
        if (!c) return false;
        const note = c.id === state.curId && $('mrNote') ? $('mrNote').value : c.note;
        return c.status === 'judged' || c.label === 'question' || Boolean(String(note || '').trim()) || Boolean(c.entry_rating || c.exit_rating);
      };
      list = visible().filter(hasReview);
      if (!list.length) list = (state.list?.cards || []).filter(hasReview);
      if (!list.length) { toast('当前没有带备注、评价或📌疑问的信号'); return false; }
    }
    const header = single ? '【单条信号复盘记录】' : `【信号复盘集中分析 · 共 ${list.length} 条】`;
    const body = list.map(c => (c.id === state.curId && state.card ? formatSignalForAI(state.card) : formatSignalForAI(c))).join('\n');
    const ok = await copyText(header + '\n' + body);
    toast(ok ? `已复制 ${list.length} 条信号复盘记录，可直接粘贴给 AI` : '复制失败，请手动复制');
    return ok;
  }

  async function copySignalCardId() {
    const id = state.card?.card_id || state.curId;
    if (!id) return false;
    const queue = state.queueSource || 'live';
    const ok = await copyText(`信号卡片：${queue}/${id}`);
    toast(ok ? '已复制信号卡片编号，可粘贴给 AI 定位' : '复制失败，请手动复制');
    return ok;
  }

  function renderBanner() {
    const el = $('modelReviewBanner'), tfTag = $('modelReviewMainTf'), wbBtn = $('modelReviewOpenWbBtn');
    if (!el) return;
    el.hidden = !state.card && !state.error;
    if (tfTag) { tfTag.hidden = true; tfTag.textContent = ''; }
    if (wbBtn) wbBtn.hidden = true;
    if (el.hidden) { el.innerHTML = ''; return; }
    if (!state.card) {
      el.innerHTML = `<div style="color:#ef4444" role="alert">${esc(state.error)}</div>`;
      return;
    }
    const c = state.card, ev = c.event, j = c.judgment || {}, m = c.model, ep = c.entry || {};
    const strats = cardStrategies(c);
    const stratBadges = strats.map(s => ` <span class="mr-badge mr-strat-badge">${esc(s)}</span>`).join('');
    const isCap7 = Boolean(c.in_core3_cap7 || c.result?.in_core3_cap7 || c.model?.in_core3_cap7);
    const cap7Banner = isCap7 ? ` <span class="mr-badge up" style="border:1px solid #3b82f6;color:#60a5fa;background:rgba(59,130,246,0.14)">🛡️Cap7</span>` : '';
    const isQuestion = j.label === 'question';
    const exitOpen = !m || m.status === 'open';
    const rateBtns = (key, off) => RATE_OPTS.map(([val, lbl]) =>
      `<button type="button" class="mr-banner-rate ${val} ${j[key] === val ? 'sel' : ''}" data-mr-rate="${key}" data-mr-value="${val}" ${off || state.saving ? 'disabled' : ''}>${lbl}</button>`
    ).join('');
    const entryVal = m?.entry ?? ep.price;
    const stopVal = m?.stop0 ?? ep.stop0;
    const tradeMeta = m
      ? `入 <b>${esc(entryVal ?? '—')}</b> · 止损 ${esc(stopVal ?? '—')} → ${m.status === 'open' ? '<span class="mr-pos open">持仓中</span>' : esc(EXIT_NAMES[m.reason] || m.reason || '已平')} <b class="${Number(m.R) >= 0 ? 'up' : 'down'}">${rPct(m.R, m.risk, entryVal)}</b>${m.xch3 ? ` · X-CH3 <b class="${Number(m.xch3.ret_r) >= 0 ? 'up' : 'down'}">${fmtR(m.xch3.ret_r)}</b>` : ''}`
      : (entryVal != null ? `入 <b>${esc(entryVal)}</b> · 止损 ${esc(stopVal ?? '—')} <span class="mr-zh">（未入账）</span>` : '<span class="mr-zh">无模型交易</span>');
    const busy = state.saving || state.togglingFuture;
    const choices = (key, vals) => vals.map(v => `<button type="button" data-mr-rate="${key}" data-mr-value="${v}" class="mr-banner-rate ${j[key] === v || (Array.isArray(j[key]) && j[key].includes(v)) ? 'sel' : ''}" ${busy ? 'disabled' : ''}>${v}</button>`).join('');
    const rankTag = ev.rank_index != null ? `#${String(ev.rank_index).padStart(2, '0')} · ` : '';
    el.innerHTML = `
      ${state.error ? `<div style="color:#ef4444" role="alert">${esc(state.error)}</div>` : ''}
      ${c.queue_id ? `<div class="mr-banner-row">形态 ${choices('shape_label',['MATCH','PARTIAL','MISMATCH','UNSURE'])} 入场 ${choices('entry_label',['TAKE','SKIP','UNSURE'])}</div>
      <div class="mr-banner-row">时机 ${choices('timing_label',['EARLY','ON_TIME','LATE','UNFORMED'])} 差异 ${choices('diff_tags',['bg_trend','ma_arc','deduction_fake','kline_choppy','space_wall','overextended'])}<button type="button" data-mr-act="toggle-future" ${busy ? 'disabled' : ''}>后续K线：${state.renderedFutureVisible ? '显示' : '隐藏'}${state.togglingFuture ? '…' : ''}</button></div>` : ''}
      <div class="mr-banner-row mr-banner-top">
        <div class="mr-banner-info" role="button" tabindex="0" data-mr-act="copy-id" title="点击复制信号卡片编号，供 AI 在项目中定位" aria-label="复制当前信号卡片编号">
          <strong>🧭 ${rankTag}${esc(shortName(ev.name))} · ${esc(ev.micro_tf)}</strong>
          ${dirTag(ev.direction, '做多', '做空')}${stratBadges}${cap7Banner}
          <span class="mr-banner-meta">触发 ${esc(wallDt(ev.signal_time))} · ${esc(pairText(ev))}</span>
          <span class="mr-banner-trade">${tradeMeta}</span>
        </div>
        <div class="mr-banner-nav"></div>
      </div>
      <div class="mr-banner-row mr-banner-edit">
        <button type="button" class="mr-banner-q ${isQuestion ? 'sel' : ''}" data-mr-act="toggle-question" ${state.saving ? 'disabled' : ''} title="标记或取消 📌 疑问 (快捷键 Q)">📌 疑问</button>
        <span class="mr-banner-rates"><span class="mr-zh">入场</span>${rateBtns('entry_rating', false)}</span>
        <span class="mr-banner-rates"><span class="mr-zh">离场</span>${rateBtns('exit_rating', exitOpen)}</span>
        <textarea id="mrNote" class="mr-banner-note" rows="1" placeholder="写信号复盘备注（回车或点保存；📌与备注可一键复制给 AI 分析）">${esc(j.note || '')}</textarea>
        <button type="button" class="secondary-btn mr-banner-save" data-mr-act="save-note" ${state.saving ? 'disabled' : ''} title="保存信号评价与备注">💾 保存</button>
      </div>`;
    root.FavoritesUI?.decorateBanner?.();
    root.TriagePoolUI?.decorateBanner?.(state.card);
  }

  function renderSide() {
    const el = $('modelReviewSide');
    if (el) { el.hidden = true; el.innerHTML = ''; }
  }

  // ---- mode on / off -------------------------------------------------------
  // The workbench selects its remembered strategy while starting; wait for that, or it would replace ours.
  async function waitReady() {
    for (let i = 0; i < 120 && root.ResearchUI?.isReady && !root.ResearchUI.isReady(); i++) await new Promise(r => setTimeout(r, 250));
  }

  // ---- gate strips retired (removed to keep the chart fast and uncluttered) ----
  function renderGates() { drawGates(); }
  function drawGates() {
    const box = $('modelReviewGates');
    if (box) { box.hidden = true; box.innerHTML = ''; }
  }

  function cardFromListRow(c) {
    if (!c) return null;
    const res = c.result || {};
    const entry = c.entry || { time: c.signal_time, price: res.entry ?? null, stop0: res.stop0 ?? null, risk: res.risk ?? null };
    const strats = cardStrategies(c);
    const model = c.result ? {
      status: res.status || 'open',
      R: res.R ?? null,
      reason: res.reason ?? null,
      entry: entry.price,
      stop0: entry.stop0,
      risk: entry.risk,
      exit_time: res.exit_time ?? null,
      exit_price: res.exit_price ?? null,
      bars_held: res.bars_held ?? null,
      strategy_tag: strats[0] || c.strategy_tag || res.strategy_tag || null,
      strategies: strats,
      in_core3_cap7: Boolean(c.in_core3_cap7 || res.in_core3_cap7),
      xch3: res.xch3_R != null ? { ret_r: res.xch3_R, exit_reason: res.xch3_reason, exit_time: res.xch3_exit_time, exit_price: res.xch3_exit_price } : null,
    } : null;
    return {
      card_id: c.id,
      id: c.id,
      strategies: strats,
      in_core3_cap7: Boolean(c.in_core3_cap7 || res.in_core3_cap7),
      event: {
        id: c.id,
        symbol: c.symbol,
        contract_id: c.contract_id || ('tianqin:' + normSym(c.symbol)),
        name: c.name || c.symbol,
        micro_tf: c.micro_tf,
        direction: c.direction,
        signal_time: c.signal_time,
        decision_time: c.decision_time,
        trigger_dt: c.trigger_dt,
        pairs: c.pairs || [],
        strategy_tag: c.strategy_tag || strats[0],
        strategies: strats,
      },
      micro: { tf: c.micro_tf, trigger_time: c.signal_time },
      entry,
      model,
      result: c.result,
      revealed: true,
      judgment: (c.label || c.note || c.entry_rating || c.exit_rating) ? {
        label: c.label || (c.status === 'judged' ? 'question' : 'note'),
        note: c.note || '',
        entry_rating: c.entry_rating || null,
        exit_rating: c.exit_rating || null,
        reasons: c.reasons || [],
        hypothesis_id: c.hypothesis_id || null,
      } : null,
    };
  }

  async function previewOnChart(cardId) {
    if (!cardId || state.saving) return false;
    if (!state.list) await refreshList({ silent: true });
    let row = (state.list?.cards || []).find(c => c.id === cardId);
    if (!row) {
      await refreshList({ silent: true, force: true });
      row = (state.list?.cards || []).find(c => c.id === cardId);
    }
    if (!row) return enter(cardId);
    if (state.curId === cardId && state.inPlacePreview && !state.on && root.ResearchUI?.modelReviewCard?.()?.card_id === cardId) {
      return closeCard();
    }
    const lite = cardFromListRow(row);
    state.inPlacePreview = true;
    state.curId = cardId;
    state.card = lite;
    root.ResearchUI?.showModelReviewOverlayInPlace?.(lite);
    if (state.on) markQueueRows();
    renderBanner();
    if (!lite.model || lite.entry?.price == null || lite.entry?.stop0 == null) {
      fetchCard(cardId).then(full => {
        if (!full || state.curId !== cardId || !state.inPlacePreview) return;
        const typing = root.document?.activeElement?.id === 'mrNote';
        const draftNote = typing ? root.document.activeElement.value : null;
        const merged = { ...full, strategies: cardStrategies(row).length >= (full.strategies?.length || 0) ? cardStrategies(row) : full.strategies };
        state.card = merged;
        root.ResearchUI?.showModelReviewOverlayInPlace?.(merged);
        if (!typing) renderBanner();
        else if ($('mrNote') && draftNote != null) $('mrNote').value = draftNote;
      }).catch(() => {});
    }
    return true;
  }

  async function enter(openId = null, { queueOnly = false } = {}) {
    // An explicit return from “在研究台打开” still reopens that same card.
    queueOnly = queueOnly && !state.returnTo;
    if (!queueOnly) await waitReady();
    if (!state.on) {
      if (root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
      state.on = true; applyMode();
      if (queueOnly) { void refreshList(); return true; }
      await refreshList();
      if (!state.on) return false;
    }
    if (queueOnly) return true;
    if (openId) {
      if ((state.list?.cards || []).some(c => c.id === openId)) { state.filters.status = 'all'; return openCard(openId); }
      toast('这个事件不在当前监控列表里（监控可能已换版本）：' + openId);
    }
    if (state.curId) return true;
    const back = state.returnTo; state.returnTo = null;
    if (back && (state.list?.cards || []).some(c => c.id === back)) return openCard(back);
    const first = visible().find(c => c.status === 'todo');
    if (first) await openCard(first.id); else { renderSide(); renderBanner(); }
    return true;
  }

  // Open a named queue and card only after the source has been verified.
  async function openFavoriteSignal(queueId, cardId) {
    queueId = String(queueId || 'live'); cardId = String(cardId || '');
    await waitReady();
    if (!cardId || state.loadingId || state.saving || listInFlight || state.favoriteOpening) { toast('当前操作尚未完成，请稍后再查看'); return false; }
    const note = $('mrNote')?.value;
    if (note != null && note !== String(state.card?.judgment?.note || '')) { toast('请先保存当前信号备注'); return false; }
    if (root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
    const before = { source:state.queueSource, card:state.curId, list:state.list, error:state.error, on:state.on, filters:{...state.filters}, stamp:root.ResearchUI?.liveMonitorContext?.().stamp, active:root.FavoritesUI?.state?.active };
    state.favoriteOpening = true;
    const banner = $('modelReviewBanner'); if (banner) banner.inert = true;
    try {
      // Favorites already contain the exact queue/card identity. Do not download
      // the live review list (often ~16 MB), enter signal mode, or rebuild the
      // review queue. Fetch one card and draw its lightweight overlay in place.
      const cardUrl = queueId === 'live'
        ? '/api/model-review/cards/' + encodeURIComponent(cardId)
        : '/api/research-queues/' + encodeURIComponent(queueId) + '/cards/' + encodeURIComponent(cardId);
      const response = await api(cardUrl);
      const favoriteCard = response?.card && !response.card.card_id ? response.card : response;
      if (!favoriteCard || String(favoriteCard.id || favoriteCard.card_id) !== cardId) throw new Error('来源队列中没有此信号');
      // Single-card endpoints use card_id, while the queue renderer uses id.
      // Keep both names so the card can be loaded without rebuilding the queue.
      if (!favoriteCard.id) favoriteCard.id = cardId;
      if (state.loadingId || state.saving || state.queueSource !== before.source || state.curId !== before.card || root.ResearchUI?.liveMonitorContext?.().stamp !== before.stamp || root.FavoritesUI?.state?.active !== before.active) throw new Error('工作区已变化，请重试');
      if (($('mrNote')?.value ?? note) !== note) throw new Error('当前备注已变化，请先保存');
      // Do not replace the full signal list with this one card. The chart uses
      // that list to draw all historical long/short markers after a sample is
      // opened from Favorites.
      state.queueSource = queueId; state.error = null;
      // Load the frozen micro dataset directly. This avoids the signal queue
      // mode and keeps the Favorites pane selected during the chart switch.
      state.on = false;
      const savedDrafts = restoreDraftMap(favoriteCard);
      const ok = await root.ResearchUI?.loadModelReviewCard?.(
        favoriteCard,
        favoriteCard.datasets?.micro,
        { strategyId: DRAW_STRATEGY, draft: savedDrafts.micro || null, keepRightPane: true }
      );
      if (ok) {
        state.curId = cardId; state.card = favoriteCard; state.drafts = savedDrafts;
        state.mainIsMicro = true; state.macroIdx = 0;
        // Match a click on the chart's signal card: show its entry/stop/exit
        // overlay in place, while leaving the sample and Favorites UI intact.
        state.inPlacePreview = true;
        root.ResearchUI?.showModelReviewOverlayInPlace?.(favoriteCard);
        applyMode();
      }
      if (ok) return true;
      state.queueSource = before.source; state.list = before.list; state.error = before.error; state.filters = before.filters; state.on = before.on;
      renderBanner(); if (note != null && $('mrNote')) $('mrNote').value = note; return false;
    } catch (err) { toast('收藏信号不可用：' + err.message); return false; }
    finally { state.favoriteOpening = false; if (banner) banner.inert = false; }
  }

  async function closeCard() {
    if (!state.card && !state.curId) return true;
    if (state.inPlacePreview && !state.on) {
      state.card = null; state.curId = null; state.inPlacePreview = false;
      renderBanner();
      root.ResearchUI?.clearModelReviewOverlayInPlace?.();
      return true;
    }
    if (root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
    state.card = null; state.curId = null; state.inPlacePreview = false; state.drafts = {}; state.mainIsMicro = true;
    renderQueue(); renderSide(); renderBanner();
    await root.ResearchUI?.exitModelReviewCard?.();
    return true;
  }

  async function openInWorkbench() {
    const c = state.card, ui = root.ResearchUI || {};
    if (!c) return false;
    const cid = c.event?.contract_id, tf = c.event?.micro_tf, t = c.micro?.trigger_time, back = c.card_id;
    if (!(await exit({ restoreChart: !cid }))) return false;
    state.returnTo = back;
    if (cid) {
      if (await ui.selectContract(cid, { timeframe: tf }) === false) return false;
    } else if (tf && await ui.selectTimeframe(tf) === false) return false;
    if (t != null) ui.jumpChartToTime?.(t);
    toast('已在研究台打开 ' + shortName(c.event?.name) + ' ' + (tf || '') + ' · 点左侧「信号」回到这张卡');
    return true;
  }

  async function exit({ restoreChart = true } = {}) {
    if (!state.on) return true;
    if (state.loadingId) { toast('信号正在载入，请稍候'); return false; }
    if (root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
    state.on = false; state.card = null; state.curId = null; state.inPlacePreview = false; state.drafts = {}; state.mainIsMicro = true; applyMode();
    await root.ResearchUI?.exitModelReviewCard?.({ restoreChart });
    return true;
  }

  function applyMode() {
    if (state.on) root.DynamicMatrixUI?.setPanelOpen?.(false);
    $('workspaceLayout')?.classList.toggle('model-review-mode', state.on);
    document.body?.classList?.toggle('model-review-active', state.on);
    const qEl = $('modelReviewQueue'); if (qEl) qEl.hidden = !state.on;
    const sEl = $('modelReviewSide'); if (sEl) sEl.hidden = true;
    if (state.on) renderQueue();
    renderSide(); renderBanner(); renderMacro(); renderGates();
  }

  function onKey(e) {
    if (state.favoriteOpening || e.target?.closest?.('[data-favorite-item]')) return;
    if (state.ledgerPage && e.key === 'Escape') { e.preventDefault?.(); e.stopImmediatePropagation?.(); closeLedgerPage(); return; }
    if (state.ledgerPage) return;
    if (e.target?.closest?.('[role=separator]')) return;
    if (!state.card || (!state.on && !state.inPlacePreview) || e.isComposing || e.keyCode === 229) return;
    if (e.target?.id === 'mrNote' && e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault?.(); e.stopImmediatePropagation?.(); void saveCard(); return;
    }
    const tag = String(e.target?.tagName || '').toLowerCase();
    if (['input', 'textarea', 'select'].includes(tag) || e.target?.isContentEditable) return;
    if (root.document?.querySelector?.('dialog[open]')) return;
    if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
    const k = String(e.key || '').toLowerCase(), stop = () => { e.preventDefault?.(); e.stopImmediatePropagation?.(); };
    if (k === 'q' && state.on) { stop(); const nextLabel = state.card?.judgment?.label === 'question' ? 'note' : 'question'; void postJudgment(nextLabel); return; }
    if (!state.on) return;
    if (e.key === ' ' || e.code === 'Space') { stop(); nextCard(); return; }
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { stop(); moveCard(1); return; }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { stop(); moveCard(-1); }
  }

  let viewQueueRequest = 0;

  function selectQueueSource(source) {
    state.queueSource = source;
    prefetched.clear();
    state.filters.track = 'all';
    state.filters.symbol = 'all';
    state.filters.win = isResearchQueue() ? 'all' : '7d';
    state.curId = null;
    state.card = null;
    state.list = state.listCache[source] || null;
    renderQueue();
    void refreshList({ force: true });
  }

  async function selectLatestViewQueue() {
    if (clearingResearchQueues) return;
    const request = ++viewQueueRequest;
    let queues = state.researchQueues;
    try {
      const response = await api('/api/research-queues');
      queues = response?.queues || [];
    } catch (_) { /* Keep the last known queue order if the list cannot be refreshed. */ }
    if (request !== viewQueueRequest || !state.on || state.queueTab !== 'view' ||
        state.favoriteOpening || state.loadingId || state.saving) return;
    state.researchQueues = queues;
    const newest = state.researchQueues[0]?.id || 'live';
    if (newest !== state.queueSource) selectQueueSource(newest);
    else renderQueue();
  }

  function bindEvents() {
    $('modelReviewToggleBtn')?.addEventListener('click', () => { void (state.ledgerPage ? closeLedgerPage() : openLedgerPage()); });
    $('switchToSignalsBtn')?.addEventListener('click', () => { void enter(null, { queueOnly: true }); });
    $('modelReviewOpenWbBtn')?.addEventListener('click', () => { void openInWorkbench(); });
    $('modelReviewQueue')?.addEventListener('click', e => {
      const incAction = e.target.closest('[data-inc-filter-act]');
      if (incAction) {
        root.IncubatorSignalsUI?.setStrategyFilter?.(incAction.dataset.incFilterAct === 'all' ? null : [], { syncToggle: true });
        return;
      }
      const tabBtn = e.target.closest('[data-mr-queue-tab]');
      if (tabBtn) {
        const nextTab = tabBtn.dataset.mrQueueTab;
        if (nextTab && nextTab !== state.queueTab) {
          state.tabStrategies[state.queueTab] = state.filters.track || 'all';
          viewQueueRequest++;
          state.queueTab = nextTab;
          state.filters.track = state.tabStrategies[nextTab] || 'all';
          state.filters.symbol = 'all';
          if (nextTab === 'shadow') {
            if (state.queueSource !== 'live') {
              state.queueSource = 'live';
              state.list = state.listCache.live || null;
              if (!state.list) void refreshList({ force: true });
            }
          } else if (nextTab === 'incubator') {
            if (!(root.IncubatorSignalsUI?.state?.data?.signals?.length)) {
              void root.IncubatorSignalsUI?.refresh?.({ silent: true })?.then?.(() => { if (state.queueTab === 'incubator') renderQueue(); });
            }
          }
          renderQueue();
        }
        if (nextTab === 'view') void selectLatestViewQueue();
        return;
      }
      const incRow = e.target.closest('[data-mr-inc-sig]');
      if (incRow) {
        const sigId = incRow.dataset.mrIncSig;
        const sig = (root.IncubatorSignalsUI?.state?.data?.signals || []).find(s => s && s.id === sigId);
        if (!sig || state.loadingIncId === sigId) return;
        const request = Symbol(sigId);
        const signalHighlightEpoch = root.ResearchUI?.signalHighlightEpoch?.();
        state.incChartRequest = request;
        state.loadingIncId = sigId;
        renderQueue();
        void (async () => {
          const ui = root.ResearchUI;
          const sym = String(sig.symbol || '').replace(/^tianqin:/i, '');
          const cid = sig.contract_id || (sym ? 'tianqin:' + sym : null);
          const tf = sig.micro_tf || sig.timeframe;
          const normalize = value => ui?.normalizeTimeframe?.(value) ?? value;
          const options = { incubatorSignalTime: sig.signal_time, jump: { time: sig.signal_time } };
          try {
            if (cid && ui?.currentContractId?.() !== cid && ui?.selectContract) {
              if (await ui.selectContract(cid, { ...options, timeframe: tf }) === false) return;
            } else if (tf && (normalize(ui?.currentTimeframe?.()) !== normalize(tf) || ui?.mainBars?.()?.length === 0) && ui?.selectTimeframe) {
              if (await ui.selectTimeframe(tf, options) === false) return;
            } else if (sig.signal_time != null) {
              const bars = ui?.mainBars?.();
              const older = bars?.length && sig.signal_time < Number(bars[0].time);
              const positioned = older && await ui?.loadHistoricalWindow?.(sig.signal_time);
              if (!positioned && state.incChartRequest === request) ui?.jumpChartToTime?.(sig.signal_time);
            }
            if (state.incChartRequest !== request || state.queueTab !== 'incubator' || !state.on) return;
            if (signalHighlightEpoch !== ui?.signalHighlightEpoch?.()) return;
            state.curIncId = sigId;
            root.IncubatorSignalsUI?.previewOnChart?.(sigId);
          } catch (err) {
            if (state.incChartRequest === request) toast('预备役信号行情读取失败：' + err.message);
          } finally {
            if (state.incChartRequest === request) {
              state.loadingIncId = null;
              if (state.on && state.queueTab === 'incubator') renderQueue();
            }
          }
        })();
        return;
      }
      const f = e.target.closest('[data-mr-filter]');
      if (f) { state.filters[f.dataset.mrFilter] = f.dataset.mrValue; renderBadge(); renderQueue(); return; }
      const card = e.target.closest('[data-mr-card]');
      if (card) { void openCard(card.dataset.mrCard, { light: true }); return; }
      const act = e.target.closest('[data-mr-act]')?.dataset.mrAct;
      if (act === 'clear-queue-history') {
        void clearResearchQueueHistory();
      } else if (act === 'prev-page' || act === 'next-page') {
        queuePage += act === 'next-page' ? 1 : -1;
        renderQueue();
      } else if (act === 'refresh') void refreshList({ force: true });
      else if (act === 'ledger-page') void openLedgerPage();
      else if (act === 'to-contracts') void exit();
      else if (act === 'to-matrix') void root.DynamicMatrixUI?.setPanelOpen?.(true);
      else if (act === 'copy-ai') void copySignalsForAI({ single: false });
    });
    $('modelReviewQueue')?.addEventListener('contextmenu', e => {
      const incRow = e.target.closest?.('[data-mr-inc-sig]');
      const cardRow = !incRow ? e.target.closest?.('[data-mr-card]') : null;
      const txt = incRow
        ? root.IncubatorSignalsUI?.formatSignalForAI?.(incRow.dataset.mrIncSig)
        : cardRow ? formatSignalRef(cardRow.dataset.mrCard) : '';
      if (!txt) return;
      e.preventDefault();
      e.stopPropagation();
      void copyText(txt).then(ok => toast(ok ? '已复制：' + txt : '复制失败，请手动复制'));
    });
    let hoverTimer = 0;
    $('modelReviewQueue')?.addEventListener('pointerover', e => {
      const row = e.target.closest?.('[data-mr-card]');
      clearTimeout(hoverTimer);
      if (row) hoverTimer = setTimeout(() => prefetchOne(row.dataset.mrCard), 80);
    });
    $('modelReviewQueue')?.addEventListener('input', e => {
      if (!e.target.hasAttribute?.('data-mr-search')) return;
      state.filters.q = e.target.value;
      if (!e.isComposing) renderQueue();
    });
    $('modelReviewQueue')?.addEventListener('compositionend', e => {
      if (e.target.hasAttribute?.('data-mr-search')) { state.filters.q = e.target.value; renderQueue(); }
    });
    $('modelReviewQueue')?.addEventListener('change', e => {
      const incPicker = e.target.closest('[data-mr-inc-picker]');
      if (incPicker && e.target.type === 'checkbox') {
        root.IncubatorSignalsUI?.updateStrategyFilterFromMenu?.(incPicker);
        return;
      }
      const qSel = e.target.closest('[data-mr-queue]');
      if (qSel) {
        if (state.favoriteOpening || state.loadingId || state.saving) { qSel.value = state.queueSource; toast('当前操作尚未完成，请稍后再切换'); return; }
        viewQueueRequest++;
        selectQueueSource(qSel.value || 'live');
        return;
      }
      const s = e.target.closest('[data-mr-select]');
      if (s) { state.filters[s.dataset.mrSelect] = s.value; if (s.dataset.mrSelect === 'track') state.tabStrategies[state.queueTab] = s.value; renderQueue(); return; }
      if (e.target.hasAttribute?.('data-mr-showpos')) { state.showPos = e.target.checked; renderQueue(); }
    });
    $('modelReviewBanner')?.addEventListener('click', e => {
      const rt = e.target.closest('[data-mr-rate]');
      if (rt && state.card) {
        const key = rt.dataset.mrRate, v = rt.dataset.mrValue;
        if (key === 'diff_tags') {
          const old = state.card.judgment?.diff_tags || [];
          void postJudgment(keepLabel(), { diff_tags: old.includes(v) ? old.filter(x => x !== v) : [...old, v] });
          return;
        }
        void postJudgment(keepLabel(), { [key]: state.card.judgment?.[key] === v ? null : v });
        return;
      }
      const act = e.target.closest('[data-mr-act]')?.dataset.mrAct;
      if (act === 'toggle-future') void toggleFutureBars();
      else if (act === 'exit') void exit();
      else if (act === 'close-card') void closeCard();
      else if (act === 'toggle-question' && state.card) {
        const nextLabel = state.card.judgment?.label === 'question' ? 'note' : 'question';
        void postJudgment(nextLabel);
      } else if (act === 'save-note' && state.card) void saveCard();
      else if (act === 'copy-one') void copySignalsForAI({ single: true });
      else if (act === 'copy-id') void copySignalCardId();
      else if (act === 'prev') moveCard(-1);
      else if (act === 'next') nextCard();
      else if (act === 'jump-entry' && state.card?.micro?.trigger_time != null) {
        const trigT = state.card.micro.trigger_time;
        const tf = state.card.micro.tf || state.card.event?.micro_tf;
        const curTf = root.ResearchUI?.currentTimeframe?.();
        if (tf && curTf && root.ResearchUI?.normalizeTimeframe?.(curTf) !== root.ResearchUI?.normalizeTimeframe?.(tf)) {
          if (state.inPlacePreview && !state.on && root.ResearchUI?.selectTimeframe) {
            void root.ResearchUI.selectTimeframe(tf, { liveSignalInternal: true }).then(ok => { if (ok) root.ResearchUI?.jumpChartToTime?.(trigT); });
          } else {
            void openCard(state.curId, { light: true });
          }
        } else {
          root.ResearchUI?.jumpChartToTime?.(trigT);
        }
      } else if (act === 'jump-exit' && state.card?.model?.exit_time != null) {
        const exitT = state.card.model.exit_time;
        const tf = state.card.micro?.tf || state.card.event?.micro_tf;
        const curTf = root.ResearchUI?.currentTimeframe?.();
        if (tf && curTf && root.ResearchUI?.normalizeTimeframe?.(curTf) !== root.ResearchUI?.normalizeTimeframe?.(tf)) {
          if (state.inPlacePreview && !state.on && root.ResearchUI?.selectTimeframe) {
            void root.ResearchUI.selectTimeframe(tf, { liveSignalInternal: true }).then(ok => { if (ok) root.ResearchUI?.jumpChartToTime?.(exitT); });
          } else {
            void openCard(state.curId, { light: true }).then(ok => { if (ok) root.ResearchUI?.jumpChartToTime?.(exitT); });
          }
        } else {
          root.ResearchUI?.jumpChartToTime?.(exitT);
        }
      }
    });
    $('modelReviewBanner')?.addEventListener('keydown', e => {
      if (e.target?.matches?.('.mr-banner-info') && (e.key === 'Enter' || e.key === ' ')) {
        e.preventDefault(); void copySignalCardId();
      }
    });
    $('modelReviewBanner')?.addEventListener('change', e => {
      if (e.target?.id === 'mrNote' && state.card && !state.saving) {
        const val = String(e.target.value || '');
        if (val !== String(state.card.judgment?.note || '')) {
          setTimeout(() => {
            if (state.card && !state.saving && String($('mrNote')?.value ?? val) !== String(state.card.judgment?.note || '')) {
              void postJudgment(keepLabel(), { note: String($('mrNote')?.value ?? val).trim() });
            }
          }, 80);
        }
      }
    });
    $('modelReviewLedgerPage')?.addEventListener('click', async e => {
      if (e.target.closest('[data-mr-act="ledger-close"]')) { closeLedgerPage(); return; }
      if (e.target.closest('[data-mr-act="ledger-refresh"]')) {
        await refreshLedgerPage(true);
        toast(state.ledgerError ? ('刷新失败：' + state.ledgerError) : '账本已刷新');
      }
    });
    root.addEventListener?.('keydown', onKey, true);   // capture: before the workbench's own key handlers
  }

  root.ModelReviewUI = {
    enter, exit, closeCard, openCard, openFavoriteSignal, previewOnChart, refreshList, visible, state, signalsFor, findNearbySignal, cardStrategies,
    // S inside the mode (when right pane has no unsaved edits): 💾 save this card's ratings and note.
    fileFromWorkbench() { void saveCard(); return false; },
    saveCard, toNiceTrend, sameMoveCards, niceTicks, formatSignalForAI, formatSignalRef, copySignalsForAI,
    fileSelected, armRemark, mineInfo, filingRows, samplePayload, tfDrafts, position, openLedgerPage, closeLedgerPage, markQueueRows, prefetchOne, switchTimes: () => state.switchTimes || [],
    refreshIncubatorQueue() { if (state.on && state.queueTab === 'incubator') renderQueue(); },
    onCardLeft() { state.card = null; state.curId = null; state.inPlacePreview = false; state.drafts = {}; state.mainIsMicro = true; renderQueue(); renderSide(); renderBanner(); renderMacro(); renderGates(); },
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
    // The card list (~16 MB) and the ledger are only needed for the badge and the chart's signal marks: fetch them
    // once the workbench has drawn its first chart, so they don't compete with it (2026-11-15).
    bindEvents();
    void waitReady().then(() => {
      void refreshList({ silent: true });
      clearInterval(state.timer);
      state.timer = setInterval(() => {
        if (typeof root.document === 'undefined' || !root.document.hidden) void refreshList({ silent: true });
      }, POLL_MS);
    });
    startFromHash();
    root.addEventListener?.('hashchange', () => startFromHash());
  }
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  }
})(typeof window === 'undefined' ? globalThis : window);
