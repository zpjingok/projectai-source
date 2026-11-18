(function (root) {
  'use strict';

  // Model Review mode (模型复盘): live-monitor signals reviewed in the workbench's own chart, later bars and the model trade shown (no blind judging, ZPJ 2026-11-09).
  // The queue replaces the contract list, the judgment panel replaces the right pane. Cards, judgments and
  // filing live on the server (model_review.py). Pens and Esc are the workbench's own; filing (S) comes in P6.
  const POLL_MS = 5 * 60 * 1000;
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
  const state = { nice: {}, on: false, list: null, error: null, filters: { win: '7d', track: 'all', dir: 'all', status: 'all', symbol: 'all', pos: 'all', q: '' },
    curId: null, card: null, loadingId: null, saving: false, timer: null, custom: loadCustom(),
    // Two charts: the main one (drawn on) and the small one. mainIsMicro=false after T swaps the macro TF into the main chart.
    macroIdx: 0, mainIsMicro: true, macroOpen: true, drafts: {},
    // P6: re-marked entry per card (R), filing choices per card, Esc backup for ⌘Z, help / ledger panels
    remark: {}, file: {}, escBackup: null, helpOpen: false, strategies: null, remarkArmed: false,
    ledgerRows: [], ledgerBySignal: {}, showPos: true, ledgerPage: false, ledgerData: null, ledgerError: null };
  const TF_SEC = { '1m': 60, '3m': 180, '5m': 300, '10m': 600, '15m': 900, '30m': 1800, '60m': 3600, '120m': 7200, '240m': 14400, '1d': 86400, '2d': 172800, '4d': 345600, '5d': 432000, '8d': 691200, '20d': 1728000, '1w': 604800, 's30m': 1800, 's60m': 3600, 's120m': 7200 };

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

  // ---- list & filters ----------------------------------------------------
  // search text: code, name, TF pairs, trigger TF, side, gear label
  const searchText = c => [c.symbol, String(c.symbol || '').replace('KQ.i@', ''), c.name, shortName(c.name), pairText(c), c.micro_tf,
    c.gear_label || '', c.gear_branch || '', c.direction === 'long' ? 'long 多' : 'short 空'].join(' ').toLowerCase();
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
    'P-G10m_StepBE_W25',
    'ZP-5m10m_Skip510',
    'ZP-5m10m_LC6',
    'P-G120_Tiered',
    'P-G120',
    'U3-Wave_Tiered',
    'S-B1_StepBE_W25',
    'F-SB1_StepBE',
    'P-H05',
  ];
  const HIGH_RETURN_SET = new Set(HIGH_RETURN_STRATS);
  const LEGACY_21_HIDDEN = new Set([
    'P-DRL', 'P-G10m', 'S-E2_2L3L', 'S-B1_Intra',
    'M-Fan_Onset', 'M-Chan_Turn', 'Run48_D6_ContFail', 'NR-P3_Big_120m2d',
  ]);
  function strategyNames() {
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
    return (state.membershipSets?.get(trk) || new Set()).has(c.card_id || c.id);
  }
  function visible() {
    const f = state.filters, cards = state.list?.cards || [], q = String(f.q || '').trim().toLowerCase(), maxTs = maxCardTime(cards);
    return cards.filter(c => (!q || searchText(c).includes(q))
      && inTimeWindow(c, f.win, maxTs)
      && matchTrack(c, f.track)
      && (f.dir === 'all' || c.direction === f.dir)
      && (f.status === 'all' || c.status === f.status || c.id === state.curId)
      && (f.symbol === 'all' || c.symbol === f.symbol)
      && (f.track !== 'all' || f.pos === 'all' || (f.pos === 'none' ? !position(c) : position(c)?.status === f.pos)));
  }

  const normSym = s => String(s || '').replace(/^tianqin:/i, '').trim();
  // Called on every chart frame while panning; index the list once per download (15k+ cards) instead of filtering it.
  let sigIndex = { list: null, map: null };
  function signalsFor(symbol, tf) {
    const sym = normSym(symbol), t = String(tf || '').trim().toLowerCase();
    if (!sym || !t) return [];
    const cards = state.list?.cards || [];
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
    if (force) prefetched.clear();  // a judgment / filing changed data: never reuse a copy fetched before it
    if (listInFlight) { await listInFlight; if (!force) return; }
    if (!force && state.list && Date.now() - listAt < 15000) { renderBadge(); if (state.on) renderQueue(); return; }
    listInFlight = loadList({ silent }).finally(() => { listInFlight = null; });
    return listInFlight;
  }
  async function loadList({ silent = false } = {}) {
    try { state.list = await apiCached('/api/model-review/cards'); state.error = null; listAt = Date.now(); }
    catch (err) { state.error = '模型复盘列表读取失败：' + err.message; if (!silent) toast(state.error); }
    try {
      const led = await apiCached('/api/live-monitor/ledger');
      state.ledgerRows = led?.rows || [];
      state.ledgerBySignal = Object.fromEntries(state.ledgerRows.filter(r => r.signal_id).map(r => [r.signal_id, r]));
    } catch (_) { /* the queue still works without the ledger */ }
    try {
      state.shadow = await api('/api/live-monitor/shadow-ledgers');
      state.membershipSets = new Map(Object.entries(state.shadow?.review_memberships || {}).map(([name, ids]) => [name, new Set(ids)]));
    } catch (_) { state.shadow = null; state.membershipSets = new Map(); }
    renderBadge(); if (state.on) renderQueue();
    root.ResearchUI?.redrawModelSignals?.();
  }

  function renderBadge() {
    const badge = $('modelReviewBadge');
    if (!badge) return;
    const cards = state.list?.cards || [], maxTs = maxCardTime(cards);
    const todo = cards.filter(c => c.status === 'todo' && inTimeWindow(c, state.filters.win || '7d', maxTs)).length;
    badge.hidden = !todo; badge.textContent = String(todo);
    badge.className = 'live-monitor-badge' + (todo ? ' has-unreviewed' : '');
  }

  function renderQueue() {
    const el = $('modelReviewQueue');
    if (!el) return;
    const all = state.list?.cards || [], f = state.filters, maxTs = maxCardTime(all), rows = visible();
    const winPool = all.filter(c => inTimeWindow(c, f.win, maxTs) && matchTrack(c, f.track));
    const count = fn => winPool.filter(fn).length;
    const countWin = w => all.filter(c => inTimeWindow(c, w, maxTs) && matchTrack(c, f.track)).length;
    const countTrk = t => all.filter(c => inTimeWindow(c, f.win, maxTs) && matchTrack(c, t)).length;
    const seg = (key, val, en, zh, n) => `<button type="button" class="${f[key] === val ? 'active' : ''}" data-mr-filter="${key}" data-mr-value="${val}">${en}${zh ? ` <span class="mr-zh">${zh}</span>` : ''}${n == null ? '' : ` <span class="mr-n">${n}</span>`}</button>`;
    const symbols = [...new Set(winPool.map(c => c.symbol))].sort();
    let h = `<div class="mr-queue-head"><span class="mr-tabs"><button type="button" class="on">Review <span class="mr-zh">复盘</span></button><button type="button" data-mr-act="ledger-page" title="虚拟持仓整页看板">Paper ledger <span class="mr-zh">虚拟持仓</span></button></span><button type="button" class="quiet-btn" data-mr-act="refresh" title="刷新">↻</button></div>
      ${state.error ? `<div class="mr-error" role="alert">${esc(state.error)}</div>` : ''}
      ${f.track === 'all' ? ledgerSummary() : ''}
      ${intuitionSummary()}
      ${f.track === 'all' ? `<label class="mr-hint"><input type="checkbox" data-mr-showpos ${state.showPos ? 'checked' : ''}> 显示 Run48 虚拟持仓 / 盈亏（历史底池 ${all.length} 张供右侧统计，队列默认只看近7天 + 在途持仓）</label>` : ''}
      <div class="mr-seg">${seg('win', '3d', '3d', '近3天', countWin('3d'))}${seg('win', '7d', '7d', '近7天', countWin('7d'))}${seg('win', '14d', '14d', '近14天', countWin('14d'))}${seg('win', '30d', '30d', '近30天', countWin('30d'))}${seg('win', 'all', 'All', '', countWin('all'))}</div>
      <label class="mr-hint" for="mrStrategyFilter">选择策略</label><div class="mr-hint">${state.shadow?.review_memberships ? '按独立策略账本成员筛选现有复盘卡；卡片可能不覆盖全部交易，完整明细请打开虚拟持仓。不同策略可能包含同一事件。' : '策略成员数据不可用；请重启研究台服务后刷新。'}</div><select id="mrStrategyFilter" aria-label="选择策略" data-mr-select="track"><option value="all" ${f.track === 'all' ? 'selected' : ''}>全部事件 (${countTrk('all')})</option>${strategyNames().map(name => `<option value="${esc(name)}" ${f.track === name ? 'selected' : ''}>${esc(name)} (${countTrk(name)})</option>`).join('')}</select>
      ${f.track === 'all' ? `<div class="mr-seg">${seg('pos', 'all', 'All', '', null)}${seg('pos', 'open', 'Open', '持仓中', count(c => position(c)?.status === 'open'))}${seg('pos', 'closed', 'Closed', '已平', count(c => position(c)?.status === 'closed'))}${seg('pos', 'none', 'None', '未入账', count(c => !position(c)))}</div>` : ''}
      <div class="mr-seg">${seg('dir', 'all', 'All', '', winPool.length)}${seg('dir', 'long', 'Long', '多', count(c => c.direction === 'long'))}${seg('dir', 'short', 'Short', '空', count(c => c.direction === 'short'))}</div>
      <div class="mr-seg">${seg('status', 'todo', 'Unmarked', '未标', count(c => c.status === 'todo'))}${seg('status', 'noted', 'Noted', '已评/备注', count(c => c.status === 'noted'))}${seg('status', 'judged', 'Bookmarked', '📌有疑问', count(c => c.status === 'judged'))}${seg('status', 'all', 'All', '', null)}</div>
      <input type="search" class="mr-search" data-mr-search value="${esc(f.q || '')}" placeholder="⌕ 搜索品种、代码或周期 · search" autocomplete="off">
      <select data-mr-select="symbol"><option value="all">All</option>${symbols.map(s => `<option value="${esc(s)}" ${f.symbol === s ? 'selected' : ''}>${esc(s.replace('KQ.i@', ''))} ${esc(shortName(all.find(c => c.symbol === s)?.name))}</option>`).join('')}</select>
      <div class="mr-hint">One row = one event (same symbol + bar + side merged). <span class="mr-zh">一行 = 一个事件（同品种同K同方向合并）。</span></div>`;
    let day = '', list = '';
    for (const c of rows) {
      const d = wallDt(c.signal_time).slice(0, 10);
      if (d !== day) { day = d; list += `<div class="mr-date">${esc(day)}</div>`; }
      const res = state.showPos && f.track === 'all' ? positionBadge(c) : '';
      const tTag = c.timing === 'pre_exit' ? '⚡盘中 ' : (c.timing === 'post_exit' ? '📋盘后 ' : '');
      const hTag = c.hypothesis_id ? `[${c.hypothesis_id}] ` : '';
      const qTip = tTag + hTag + (c.note || (c.reasons || []).join(' · '));
      const qBadge = c.status === 'judged' ? `<span title="${esc(qTip || '已标记有疑问')}">${c.timing === 'pre_exit' ? '⚡📌' : '📌'}</span>` : '';
      const npBadge = c.is_climax_non_pouch ? `<span class="down" title="⚠️ 大开口非鼓包倒挂 (E_B1c)：前15根张口 ${c.recent_peak_g5_10 ?? ''}ATR ≥ 1.2，当前 MA5/10 倒挂 ${c.g5_10 ?? ''}ATR < -0.10 且无 MA20 次级鼓包">⚠️非鼓包</span> ` : '';
      const mcBadge = c.is_micro_ma20_35_counter ? `<span class="down" title="⚠️ 微观MA20/35逆势坚决 (H-08)：当前微观 d20_35=${c.micro_d20_35 ?? ''}ATR < -0.20, s20_5=${c.micro_s20_5 ?? ''}ATR < -0.20, s35_5=${c.micro_s35_5 ?? ''}ATR < -0.05">⚠️逆势20/35</span> ` : '';
      const wobBadge = c.is_terminal_char1_wobble ? `<span class="down" title="⚠️ 趋势末端快线退窗摇摆 (H-31 Char1)：B10=${c.bf_m10_atr ?? '—'}ATR · B5=${c.bf_m5_atr ?? '—'}ATR · 间距留存=${c.g10_20_ret_ratio ?? '—'}；单K即可翻转快线斜率，宜防末端震荡/先锁利等慢线S">⚠️末端摇摆</span> ` : '';
      const cap7Badge = (c.in_core3_cap7 || c.result?.in_core3_cap7) ? `<span class="up" style="color:#60a5fa" title="🛡️ 入选主组合 PORT_Core3_XCH3_Cap7">🛡️Cap7</span> ` : '';
      const h05Badge = c.is_h05_entry ? `<span class="up" style="color:#6ee7b7" title="🌿 P-H05 深扇区突破入场 (${c.h05_branch || 'H05'})">🌿H05</span> ` : '';
      const g10mBadge = c.is_g10m_entry ? `<span class="up" style="color:#fcd34d" title="⏱️ P-G10m 单图10m齿轮入场">⏱️10m</span> ` : '';
      const drlBadge = c.is_drl_entry ? `<span class="up" style="color:#c4b5fd" title="🎯 P-DRL 日线/2日下钻">🎯DRL</span> ` : '';
      const se2Badge = c.is_se2_entry ? `<span class="up" style="color:#38bdf8" title="📐 S-E2_2L3L D-61 严选">📐S-E2</span> ` : '';
      const sb1Badge = c.is_sb1_entry ? `<span class="up" style="color:#f472b6" title="⚡ S-B1 日内B1">⚡S-B1</span> ` : '';
      const mfanBadge = c.is_mfan_entry ? `<span class="up" style="color:#34d399" title="🌈 M-Fan_Onset 多均线扇形首根">🌈M1</span> ` : '';
      const mchanBadge = c.is_mchan_entry ? `<span class="up" style="color:#fbbf24" title="🛤️ M-Chan_Turn 多均线轨道拐头">🛤️M2</span> ` : '';
      const nrp1Badge = c.is_nrp1_entry ? `<span class="up" style="color:#f43f5e" title="🚀 NR-P1 Pool1 B3B 高收益超短">🚀NR-P1</span> ` : '';
      const zpBadge = c.is_zp_entry ? `<span class="up" style="color:#2dd4bf" title="🏔️ ZP-5m10m 零常数微谷恢复">🏔️ZP微谷</span> ` : '';
      const u3Badge = c.is_u3_entry ? `<span class="up" style="color:#38bdf8" title="🌊 U3-Wave_Tiered 脊线共振">🌊U3共振</span> ` : '';
      const gBadge = c.is_3gear_entry ? `<span class="up" title="⚙️ 单图10均线三档齿轮 (${c.gear_label || '三档'} · ${c.gear_branch || ''} · 距载体=${c.open_dist_c0 ?? '—'}ATR)">${esc(c.gear_label || '⚙️三档')}</span> ` : '';
      list += `<button type="button" class="mr-row ${c.id === state.curId ? 'active' : ''} ${c.id === state.loadingId ? 'loading' : ''}" data-mr-card="${esc(c.id)}">
        <span class="mr-time">${esc(wallDt(c.signal_time).slice(11))}</span>
        <span class="mr-name"><b>${esc(shortName(c.name))}</b> ${dirTag(c.direction)}<br><span class="mr-pair">${cap7Badge}${h05Badge}${g10mBadge}${drlBadge}${se2Badge}${sb1Badge}${mfanBadge}${mchanBadge}${nrp1Badge}${zpBadge}${u3Badge}${gBadge}${npBadge}${mcBadge}${wobBadge}${esc(pairText(c))}</span></span>
        <span class="mr-state">${qBadge}${c.entry_rating || c.exit_rating ? `<span class="mr-q-rate" title="入场 / 离场评价">入${ratingShort(c.entry_rating) || '–'}出${ratingShort(c.exit_rating) || '–'}</span>` : ''}${c.nicetrend ? `<span class="up" title="已在 ${esc(c.nicetrend)}"> ✓NT</span>` : ''}<span class="mr-dot ${c.label || ''}"></span>${c.status === 'filed' ? ' ✓' : ''}<br>${res}</span></button>`;
    }
    if (!rows.length) list += `<div class="empty-copy">${state.list ? '当前筛选下没有事件 · Nothing for this filter' : '正在读取…'}</div>`;
    // while the search box has focus, only the rows change (keeps focus and IME composition)
    const box = el.querySelector?.('[data-mr-search]'), rowsEl = el.querySelector?.('[data-mr-rows]');
    if (box && rowsEl && root.document?.activeElement === box) { rowsEl.innerHTML = list; return; }
    el.innerHTML = h + `<div class="mr-rows" data-mr-rows>${list}</div>`;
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
    return api('/api/model-review/cards/' + encodeURIComponent(id));
  }
  // Keeps at most PREFETCH_MAX copies (each card is ~1.3 MB); expired ones are dropped first.
  function prefetchOne(id) {
    if (!id || id === state.curId || id === state.loadingId) return;
    const hit = prefetched.get(id);
    if (hit && Date.now() - hit.at < PREFETCH_TTL) return;
    for (const [k, v] of prefetched) if (Date.now() - v.at >= PREFETCH_TTL) prefetched.delete(k);
    while (prefetched.size >= PREFETCH_MAX) prefetched.delete(prefetched.keys().next().value);
    const promise = api('/api/model-review/cards/' + encodeURIComponent(id));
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
  let pendingOpen = null;
  async function openCard(id, { light = false } = {}) {
    if (!id || state.saving) return false;
    if (state.loadingId) { if (id !== state.loadingId) { pendingOpen = { id, light }; markQueuePending(id); } return false; }
    if (id !== state.curId && root.ResearchUI?.confirmLiveMonitorChange?.() === false) return false;
    const queue = () => { if (!light || !markQueueRows()) renderQueue(); };
    const now = () => root.performance?.now?.() ?? Date.now(), t0 = now();
    let tCard = null;
    state.loadingId = id; queue();
    try {
      const card = await fetchCard(id);
      tCard = now();
      if (state.loadingId !== id) return false;
      const savedDrafts = restoreDraftMap(card);
      const ok = await root.ResearchUI?.loadModelReviewCard?.(card, card.datasets.micro, { strategyId: DRAW_STRATEGY, draft: savedDrafts.micro || null });
      if (ok === false) throw new Error('图表载入失败');
      state.curId = id; state.card = card;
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
    } catch (err) { toast('打开卡片失败：' + err.message); return false; }
    finally {
      if (state.loadingId === id) state.loadingId = null;
      queue(); renderSide(); renderBanner();
      const next = pendingOpen; pendingOpen = null;
      if (next && next.id !== state.curId) setTimeout(() => void openCard(next.id, { light: next.light }), 0);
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
    if (!box) return;
    const c = state.card;
    box.hidden = !state.on || !c || !(c.macros || []).length;
    if (box.hidden) { root.MacroChartUI?.destroy?.(); box.innerHTML = ''; return; }
    const small = smallView();
    const chips = c.macros.map((m, i) => `<button type="button" class="mr-chip ${i === state.macroIdx ? 'active' : ''}" data-mr-macro="${i}">${esc(m.tf)} ✓ <span class="mr-zh">触发</span></button>`).join('');
    box.innerHTML = `<div class="mr-macro-head">
        <strong class="mr-tf-title">${small.role === 'macro' ? 'Macro' : 'Micro'} ${esc(small.tf || '')} <span class="mr-zh">${small.role === 'macro' ? '大周期' : '小周期（操作周期）'}</span></strong>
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
    const card = state.card;
    if (!card || state.saving) return false;
    const prev = card.judgment || {};
    const liveNote = $('mrNote') ? $('mrNote').value : (prev.note ?? '');
    const liveHyp = $('mrHypothesis') ? ($('mrHypothesis').value || null) : (prev.hypothesis_id ?? null);
    const remark = Object.prototype.hasOwnProperty.call(state.remark, card.card_id) ? state.remark[card.card_id] : (prev.remark_entry_time ?? null);
    const draftMarks = serializeDraftMarks() || prev.draft_marks || null;
    const body = label === 'clear'
      ? { label: 'clear', reasons: [], note: '', hypothesis_id: null, remark_entry_time: remark, draft_marks: null }
      : { label, reasons: extra.reasons ?? (prev.reasons || []), note: extra.note ?? liveNote, hypothesis_id: extra.hypothesis_id !== undefined ? extra.hypothesis_id : liveHyp, remark_entry_time: remark, draft_marks: draftMarks,
          entry_rating: extra.entry_rating !== undefined ? extra.entry_rating : (prev.entry_rating ?? null), exit_rating: extra.exit_rating !== undefined ? extra.exit_rating : (prev.exit_rating ?? null) };
    state.saving = true; renderSide();
    try {
      const next = await api('/api/model-review/cards/' + encodeURIComponent(card.card_id) + '/judgment', { method: 'POST', body: JSON.stringify(body) });
      if (state.card?.card_id !== card.card_id) return false;
      state.card = next;
      applyMine();
      void refreshList({ silent: true, force: true });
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
    const mode = root.ResearchUI?.currentMode?.() || {};
    const penBtn = (pen, key, label, active) => `<button type="button" class="mr-chip ${active ? 'active' : ''}" data-mr-pen="${pen}"><kbd>${key}</kbd> ${label}</button>`;
    const pens = `<div class="mr-chips">${penBtn('entryk', '4', '入场K线框', mode.mode === 'entry-candles')}${penBtn('exitk', '5', '离场K线框', mode.mode === 'exit-candles')}
      ${penBtn('evo', '6', '入场后演变笔', mode.mode === 'ma-brush' && mode.role === 'post_entry_evolution')}</div>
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
        exitHtml = `<tr><td>你的离场 (${esc(fmtT(box.end_time))} 收盘)</td><td class="${r >= 0 ? 'up' : 'down'}">${rPct(r, ref.risk, ref.entry)}</td></tr>
          <tr><td>与${ref.label}的引擎离场相比</td><td>${ref.R == null ? '—' : fmtR(r - ref.R)}</td></tr>`;
      }
    }
    const mineHtml = mine && mine.R != null ? `<tr><td>你的入场 ${esc(fmtT(mine.time))} · 引擎离场 ${esc(EXIT_NAMES[mine.reason] || mine.reason || '')}</td><td class="${mine.R >= 0 ? 'up' : 'down'}">${rPct(mine.R, mine.risk, Number(bars.find(b => b.time === mine.time)?.close))}</td></tr>` : '';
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
  // ---- entry / exit ratings (ZPJ 2026-11-16, D-44 revised): good = looks like the way I trade, the entry / exit I want;
  // not good = it does not (a counter-example); not sure = can't tell. Click again to unset. Saved at once.
  const RATING_LABELS = [['good', 'Good', '符合', '✓'], ['not_good', 'Not good', '不符合', '✕'], ['not_sure', 'Not sure', '拿不准', '?']];
  const ratingShort = v => ({ good: '✓', not_good: '✗', not_sure: '?' })[v] || '';
  function ratingBlock(c) {
    const j = c.judgment || {}, exitOpen = c.model?.status === 'open';
    const row = (key, en, zh, off) => `<div class="mr-rate-row ${off ? 'off' : ''}"><div class="mr-rate-name"><b>${en}</b><small>${zh}</small></div>
      <div class="mr-rate-seg" role="group" aria-label="${en} ${zh}">${RATING_LABELS.map(([v, l, lz, ic]) =>
      `<button type="button" class="mr-rate ${v} ${j[key] === v ? 'sel' : ''}" data-mr-rate="${key}" data-mr-value="${v}" aria-pressed="${j[key] === v}" title="${j[key] === v ? '再点一次取消' : l + ' ' + lz}" ${off || state.saving ? 'disabled' : ''}><span class="mr-rate-ic">${ic}</span><span class="mr-rate-en">${l}</span><span class="mr-rate-zh">${lz}</span></button>`).join('')}</div>
      ${off ? '<div class="mr-rate-wait">还没平仓 · 平仓后再评</div>' : ''}</div>`;
    return `<div class="mr-block mr-ratings"><div class="mr-rate-head"><span class="mr-title">Rate <span class="mr-zh">评价</span></span><span class="mr-rate-tip">点了就存 · 再点取消</span></div>
      ${row('entry_rating', 'Entry', '入场', false)}${row('exit_rating', 'Exit', '离场', exitOpen)}</div>`;
  }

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
  function nicetrendBlock(c) {
    const rows = sameMoveCards(c), ticks = niceTicks(c), own = rows.find(r => r.id === c.card_id)?.nicetrend || null;
    const list = rows.map(r => {
      const cur = r.id === c.card_id, rate = `入${ratingShort(r.entry_rating) || '–'} 出${ratingShort(r.exit_rating) || '–'}`;
      const note = String(r.note || '').split('\n')[0].slice(0, 40);
      return `<label class="mr-nice-row ${cur ? 'cur' : ''}"><input type="checkbox" data-mr-nice="${esc(r.id)}" ${ticks.has(r.id) ? 'checked' : ''} ${cur ? 'disabled' : ''}>
        <span class="mr-time">${esc(wallDt(r.signal_time).slice(5, 16))}</span><span class="mr-nice-rate">${rate}</span>
        <span class="mr-nice-note">${cur ? '<b>这张</b> ' : ''}${esc(note)}${r.nicetrend ? ` <span class="up">已在 ${esc(r.nicetrend)}</span>` : ''}</span></label>`;
    }).join('');
    const n = [...ticks].length;
    return `<div class="mr-block mr-nice"><div class="mr-title">To NiceTrend <span class="mr-zh">同一段行情的信号 → 一起转入 STR-V2-0015 NiceTrend</span></div>
      <div class="mr-hint">同品种、同周期、同方向，触发在这张卡的K线范围里。每张先在自己的卡上评价、备注、画笔并保存，再勾选一起转入；画笔合并到一个案例，评价各归各的。</div>
      ${list || '<div class="mr-hint">没有同段的其他信号。</div>'}
      <button type="button" class="quiet-btn mr-nice-wide" data-mr-act="nice-wide">${state.niceWide?.[c.card_id] ? '只看触发前后 ' + NICE_BARS + ' 根' : '范围扩大（这张卡的全部K线）'}</button>
      <button type="button" class="mr-file-btn" data-mr-act="nicetrend" ${state.saving ? 'disabled' : ''}>${own ? 'Update case' : 'To NiceTrend'} <span class="mr-zh-block">${own ? '更新 ' + esc(own) : '转入 NiceTrend'}（${n} 个信号）</span></button>
      ${own ? `<div class="mr-hint up">这张卡已在 ${esc(own)}；再转入 = 更新这个案例（新的笔要在它的K线范围里）。</div>` : ''}</div>`;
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
    return `<div class="mr-block"><div class="mr-title">Save to strategy <span class="mr-zh">顺手存为独立策略样本（手动勾选，默认不存）</span></div>${h}
      ${negative ? '<div class="mr-hint down">这张卡判「差」且没标更好的入场：自动留作反例（不进入场策略）。</div>' : ''}
      <button type="button" class="mr-file-btn" data-mr-act="file" ${any && !state.saving ? '' : 'disabled'}>File selected <kbd>S</kbd><span class="mr-zh-block">存入所选</span></button>
      ${(c.filings || []).length ? `<div class="mr-hint up">已顺手存入策略库：${c.filings.flatMap(x => x.items).map(x => esc(x.strategy_id + ' ' + x.sample_id + ' (' + x.timeframe + ')')).join('，')}</div>` : ''}
      <div class="mr-hint">在图上画线存入对应策略库（如 STR-V2-0012），作为独立行情样本保存，不改变当前信号卡的未标/疑问状态。</div></div>`;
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
  async function openLedgerPage() {
    state.ledgerPage = true; root.PaperLedgerUI?.selectStrategy?.(state.filters.track === 'all' ? '__main__' : state.filters.track); renderLedgerPage();
    try { state.ledgerData = { ...(await apiCached('/api/live-monitor/ledger')) }; state.ledgerError = null;
      try { state.ledgerData.shadow = await api('/api/live-monitor/shadow-ledgers'); } catch (_) { /* server not restarted yet: no shadow section */ }
      if ((!state.ledgerData.shadow || !state.ledgerData.shadow.portfolios) && state.list?.shadow_summary) {
        state.ledgerData.shadow = state.list.shadow_summary;
      }
    }
    catch (err) { state.ledgerError = err.message; }
    if (state.ledgerPage) renderLedgerPage();
  }
  function closeLedgerPage() { state.ledgerPage = false; renderLedgerPage(); if (state.on) renderQueue(); }
  function renderLedgerPage() {
    const box = $('modelReviewLedgerPage');
    if (!box) return;
    box.hidden = !state.ledgerPage;
    if (box.hidden) { box.innerHTML = ''; return; }
    box.innerHTML = `<div class="mr-ledger-head"><span class="mr-tabs"><button type="button" data-mr-act="ledger-close">Review <span class="mr-zh">复盘</span></button><button type="button" class="on">Paper ledger <span class="mr-zh">虚拟持仓</span></button></span>
        <span class="mr-hint">账本自己的数字（R 不重算）</span>
        <button type="button" class="secondary-btn" data-mr-act="ledger-close">✕ 返回复盘 (Esc)</button></div>
      <div id="modelReviewLedgerBody" class="pl-root">${state.ledgerError ? '<div class="mr-error">虚拟持仓读取失败：' + esc(state.ledgerError) + '</div>' : ''}</div>`;
    if (state.ledgerError) return;
    root.PaperLedgerUI?.render?.($('modelReviewLedgerBody'), state.ledgerData || null, { loadStrategy: name => api('/api/live-monitor/shadow-ledgers?strategy=' + encodeURIComponent(name)), onSelectStrategy: name => { state.filters.track = name === '__main__' ? 'all' : name; }, onOpen: async (sid, row) => {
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
    } });
  }
  function ledgerSummary() {
    const rows = state.ledgerRows, closed = rows.filter(r => r.status === 'closed' && Number.isFinite(Number(r.ret_r)));
    if (!rows.length) return '';
    const wins = closed.filter(r => Number(r.ret_r) > 0).length, sum = closed.reduce((a, r) => a + Number(r.ret_r), 0);
    const pcts = closed.map(r => root.PaperLedgerUI?.pctOf?.(r, 'gross')).filter(Number.isFinite), sumPct = pcts.reduce((a, v) => a + v, 0);
    return `<div class="mr-hint">Run48 虚拟持仓 · ${rows.length - closed.length} 持 / ${closed.length} 平 · 胜率 ${closed.length ? (wins / closed.length * 100).toFixed(1) : '—'}% · 合计 ${fmtR(sum)}${pcts.length ? ` · ${fmtPct(sumPct)}` : ''}</div>`;
  }
  function intuitionSummary() {
    const st = state.list?.intuition_stats;
    if (!st) return '';
    const pre = st.pre_exit_marked || { n: 0, avg_r: 0, se_r: 0 }, unm = st.unmarked || { n: 0, avg_r: 0, se_r: 0 };
    return `<div class="mr-hint" title="${esc(st.verdict || '')}">⚡ 盘中直觉检验：出结果前打标 <b>${pre.n}/${st.min_required || 30}</b> 笔 (${fmtR(pre.avg_r)}±${Number(pre.se_r || 0).toFixed(2)}) vs 未打标 ${unm.n} 笔 (${fmtR(unm.avg_r)}±${Number(unm.se_r || 0).toFixed(2)})</div>`;
  }

  function renderBanner() {
    const el = $('modelReviewBanner'), tfTag = $('modelReviewMainTf'), wbBtn = $('modelReviewOpenWbBtn');
    if (!el) return;
    el.hidden = !state.on || !state.card;
    if (tfTag) tfTag.hidden = el.hidden;
    if (wbBtn) wbBtn.hidden = el.hidden;
    if (el.hidden) { el.innerHTML = ''; if (tfTag) tfTag.textContent = ''; return; }
    const c = state.card, ev = c.event;
    const mainTf = state.mainIsMicro ? ev.micro_tf : c.macros?.[state.macroIdx]?.tf;
    // the main chart's own TF label (ZPJ 2026-11-09: the trigger chart showed no timeframe)
    if (tfTag) tfTag.innerHTML = state.mainIsMicro
      ? `<strong class="mr-tf-title">Micro ${esc(mainTf)} <span class="mr-zh">小周期（操作周期）</span></strong><span class="mr-badge">Trigger 触发 K ${esc(wallDt(ev.signal_time))} · decide at close <span class="mr-zh">收盘决策</span></span>`
      : `<strong class="mr-tf-title">Macro ${esc(mainTf)} <span class="mr-zh">大周期（T 换回）</span></strong>`;
    renderSwitchTime();
    const fp = c.fingerprint || {};
    const isNonPouch = Boolean(fp.is_climax_non_pouch || ev.is_climax_non_pouch);
    const nonPouchBanner = isNonPouch
      ? ` <span class="mr-badge down" style="border:1px solid #e05252;color:#ff8080;background:rgba(224,82,82,0.14)" title="Run 55 E_B1c 候选风险标签：前15根最大张口 ${fp.recent_peak_g5_10 ?? ev.recent_peak_g5_10 ?? '≥1.2'} ATR，当前 MA5/MA10 倒挂 ${fp.g5_10 ?? ev.g5_10 ?? '<-0.10'} ATR 且无 MA20 次级鼓包（全历史 438 笔均值 -0.108R，合计净亏 -47.45R）">⚠️ 大开口非鼓包倒挂</span>`
      : '';
    const isMicroCounter = Boolean(fp.is_micro_ma20_35_counter || ev.is_micro_ma20_35_counter);
    const microCounterBanner = isMicroCounter
      ? ` <span class="mr-badge down" style="border:1px solid #e05252;color:#ff8080;background:rgba(224,82,82,0.14)" title="H-08 候选风险标签：微观 MA20/35 反向排列 d20_35=${fp.micro_d20_35 ?? ev.micro_d20_35 ?? '<-0.20'}ATR 且双线坚决逆行 s20_5=${fp.micro_s20_5 ?? ev.micro_s20_5 ?? '<-0.20'}ATR, s35_5=${fp.micro_s35_5 ?? ev.micro_s35_5 ?? '<-0.05'}ATR（全历史 243 笔净亏 -46.49R，S3 池 118 笔净亏 -20.02R，Ex-IM 净亏 -22.68R）">⚠️ 微观MA20/35逆势坚决</span>`
      : '';
    const isTermWobble = Boolean(fp.is_terminal_char1_wobble || ev.is_terminal_char1_wobble);
    const wobbleBanner = isTermWobble
      ? ` <span class="mr-badge down" style="border:1px solid #f59e0b;color:#fcd34d;background:rgba(245,158,11,0.16)" title="H-31 Char1 末端退窗缓冲耗尽：B10=${fp.bf_m10_atr ?? ev.bf_m10_atr ?? '—'}ATR · B5=${fp.bf_m5_atr ?? ev.bf_m5_atr ?? '—'}ATR · 间距留存=${fp.g10_20_ret_ratio ?? ev.g10_20_ret_ratio ?? '—'}（旧趋势极值追平退窗位，单K即可翻转快线斜率；前单遇1.5R~3.0R盲区宜收紧止损，空仓宜等慢线S或NR X1d）">⚠️ 末端单K摇摆 (Char1)</span>`
      : '';
    const is3Gear = Boolean(fp.is_3gear_entry || ev.is_3gear_entry);
    const gearBanner = is3Gear
      ? ` <span class="mr-badge up" style="border:1px solid #10b981;color:#6ee7b7;background:rgba(16,185,129,0.14)" title="Run 56 单图10均线三档齿轮算子 (${fp.gear_label || ev.gear_label || '⚙️三档'} · ${fp.gear_branch || ev.gear_branch || ''} · 距载体=${fp.open_dist_c0 ?? ev.open_dist_c0 ?? '—'}ATR)">${esc(fp.gear_label || ev.gear_label || '⚙️三档齿轮')}</span>`
      : '';
    const isH05 = Boolean(c.is_h05_entry || ev.is_h05_entry);
    const h05Banner = isH05
      ? ` <span class="mr-badge up" style="border:1px solid #10b981;color:#6ee7b7;background:rgba(16,185,129,0.14)" title="P-H05 深扇区突破候选入场 (${c.h05_branch || ev.h05_branch || 'H05'})">🌿H05深扇区</span>`
      : '';
    const isG10m = Boolean(c.is_g10m_entry || ev.is_g10m_entry);
    const g10mBanner = isG10m
      ? ` <span class="mr-badge up" style="border:1px solid #f59e0b;color:#fcd34d;background:rgba(245,158,11,0.14)" title="P-G10m 10m单图齿轮 (Stop>=14t)">⏱️10m齿轮</span>`
      : '';
    const isDrl = Boolean(c.is_drl_entry || ev.is_drl_entry);
    const drlBanner = isDrl
      ? ` <span class="mr-badge up" style="border:1px solid #a78bfa;color:#ddd6fe;background:rgba(167,139,250,0.14)" title="P-DRL 日线/2日下钻">🎯DRL下钻</span>`
      : '';
    const isSe2 = Boolean(c.is_se2_entry || ev.is_se2_entry);
    const se2Banner = isSe2
      ? ` <span class="mr-badge up" style="border:1px solid #38bdf8;color:#7dd3fc;background:rgba(56,189,248,0.14)" title="S-E2_2L3L D-61严选">📐S-E2严选</span>`
      : '';
    const isSb1 = Boolean(c.is_sb1_entry || ev.is_sb1_entry);
    const sb1Banner = isSb1
      ? ` <span class="mr-badge up" style="border:1px solid #f472b6;color:#f9a8d4;background:rgba(244,114,182,0.14)" title="S-B1_Intra 日内B1">⚡S-B1日内</span>`
      : '';
    const isMfan = Boolean(c.is_mfan_entry || ev.is_mfan_entry);
    const mfanBanner = isMfan
      ? ` <span class="mr-badge up" style="border:1px solid #34d399;color:#6ee7b7;background:rgba(52,211,153,0.14)" title="M-Fan_Onset 多均线扇形展开首根">🌈M1扇形</span>`
      : '';
    const isMchan = Boolean(c.is_mchan_entry || ev.is_mchan_entry);
    const mchanBanner = isMchan
      ? ` <span class="mr-badge up" style="border:1px solid #fbbf24;color:#fde68a;background:rgba(251,191,36,0.14)" title="M-Chan_Turn 多均线轨道回踩拐头">🛤️M2轨道</span>`
      : '';
    const isNrp1 = Boolean(c.is_nrp1_entry || ev.is_nrp1_entry);
    const nrp1Banner = isNrp1
      ? ` <span class="mr-badge up" style="border:1px solid #f43f5e;color:#fda4af;background:rgba(244,63,94,0.14)" title="NR-P1 Pool1 B3B 高收益超短">🚀NR-P1</span>`
      : '';
    const isZp = Boolean(c.is_zp_entry || ev.is_zp_entry);
    const zpBanner = isZp
      ? ` <span class="mr-badge up" style="border:1px solid #2dd4bf;color:#99f6e4;background:rgba(45,212,191,0.14)" title="ZP-5m10m 零常数微谷恢复">🏔️ZP微谷</span>`
      : '';
    const isU3 = Boolean(c.is_u3_entry || ev.is_u3_entry);
    const u3Banner = isU3
      ? ` <span class="mr-badge up" style="border:1px solid #38bdf8;color:#7dd3fc;background:rgba(56,189,248,0.14)" title="U3-Wave_Tiered 脊线共振">🌊U3共振</span>`
      : '';
    const isCap7 = Boolean(c.in_core3_cap7 || c.result?.in_core3_cap7 || c.model?.in_core3_cap7);
    const cap7Banner = isCap7
      ? ` <span class="mr-badge up" style="border:1px solid #3b82f6;color:#60a5fa;background:rgba(59,130,246,0.14)" title="入选主组合 PORT_Core3_XCH3_Cap7 (Run48 + P-G120 + P-H05 顶格7并发)">🛡️Cap7主组合</span>`
      : '';
    el.innerHTML = `<strong>🧭 ${esc(shortName(ev.name))} · ${esc(ev.micro_tf)}</strong>${state.mainIsMicro ? '' : ` <span class="mr-blind">Main chart 主图 = ${esc(mainTf)} (T 换回)</span>`}
      ${dirTag(ev.direction, 'Long 做多', 'Short 做空')}${gearBanner}${h05Banner}${g10mBanner}${drlBanner}${se2Banner}${sb1Banner}${mfanBanner}${mchanBanner}${nrp1Banner}${zpBanner}${u3Banner}${cap7Banner}${nonPouchBanner}${microCounterBanner}${wobbleBanner}
      <span>Trigger 触发 ${esc(wallDt(ev.signal_time))} · ${esc(pairText(ev))}</span>
      <button type="button" class="quiet-btn" data-mr-act="help" title="快捷键 ?">? 快捷键</button>
      <button type="button" class="quiet-btn" data-mr-act="exit">✕ Exit 退出模型复盘</button>${state.helpOpen ? HELP : ''}`;
  }

  function gateTable(c) {
    const m = c.micro || {}, names = c.gate_names || [], raw = m.raw_at || {};
    const RAW = { f0: ['macro_slope', 'macro_curv', 'fan', 'accel'], m35_carrier: ['macro_m35_slope5', 'macro_sp20_35'],
      f1: ['ma60_slope'], f2: ['fan', 'crosses_15'], s3: ['sweet_m20', 'sweet_m10'], conv: ['spread_ma3_10'], min3_5ma: ['sweet_m20'] };
    const branchBadge = m.active_branch ? ` · 命中分支 <b>${esc(m.active_branch)}</b>` : '';
    return `<details class="mr-block" ${c.revealed ? '' : 'open'}><summary>At the trigger bar <span class="mr-zh">触发柱各层条件${branchBadge}</span></summary>
      <div class="mr-hint">${m.gate_scope === 'run43_base_layers' ? 'run 43 base layers only; a later run may add its own. 仅 run 43 基础层；新版本可能另有入场层。' : `Run 48 D3_Strict 全层检验${branchBadge}`}
        ${m.gates_verified === false ? '<b>Not all base layers pass here — this signal came in through a newer layer.</b> 这里没有全部通过基础层，信号来自新版本加的层。' : ''}</div>
      <table class="lm-pos-table">${names.map(([k, en, zh, rule]) => { const v = (m.gates_at || {})[k]; const vals = (RAW[k] || []).filter(f => raw[f] != null).map(f => `${f} ${raw[f]}`).join(' · ');
        return `<tr title="${esc(rule)}"><td>${esc(en)} <span class="mr-zh">${esc(zh)}</span>${vals ? `<div class="mr-hint">${esc(vals)}</div>` : ''}</td><td>${v == null ? '—' : v ? '<span class="up">✓</span>' : '<span class="down">✗</span>'}</td></tr>`; }).join('')}</table></details>`;
  }

  function resultBlock(c) {
    if (!c.model) return '<div class="mr-wait">No model trade for this card. <span class="mr-zh">本卡没有模型交易。</span></div>';
    const m = c.model;
    const staleNote = m.ledger_stale ? `<div class="mr-hint mr-stale">The paper ledger stopped at ${esc(fmtT(m.ledger_last_time))} (it showed ${fmtR(m.ledger_R)}); this result is re-simulated with the same exit rules over the newest bars. <span class="mr-zh">虚拟账本停在 ${esc(fmtT(m.ledger_last_time))}（当时显示 ${fmtR(m.ledger_R)}），没跟上后面的行情；这里按同一套离场规则用最新K线重算。</span></div>` : '';
    const r = m.status === 'open'
      ? `<div class="mr-big">open <span class="mr-zh">持仓中</span> ${rPct(m.R, m.risk, m.entry)}</div><div class="mr-hint">The ledger has not closed it yet; the card refreshes once it does. 账本还没平仓，平仓后卡片会更新。</div>`
      : `<div class="mr-big ${Number(m.R) >= 0 ? 'up' : 'down'}">${rPct(m.R, m.risk, m.entry)}</div>`;
    const stratRow = m.strategy_tag ? `<tr><td>Strategy 所属策略</td><td><b>${esc(m.strategy_tag)}</b>${m.in_core3_cap7 ? ' <span class="up" style="color:#60a5fa">🛡️入选主组合 Cap7</span>' : ''}</td></tr>` : '';
    const xch3Row = m.xch3 ? `<tr><td>Strict X-CH3 因果离场</td><td>${esc(EXIT_NAMES[m.xch3.exit_reason] || m.xch3.exit_reason || '—')} · <b class="${m.xch3.ret_r >= 0 ? 'up' : 'down'}">${fmtR(m.xch3.ret_r)}</b> (vs X-0 ${fmtR(m.R)}${m.R != null && m.xch3.ret_r != null ? ` · 差值 ${fmtR(m.xch3.ret_r - m.R)}` : ''})</td></tr>` : '';
    return `<div class="mr-block"><div class="mr-title">Model trade <span class="mr-zh">模型交易</span> · ${esc(c.version?.label || '')}</div>${r}${staleNote}
      <table class="lm-pos-table">${stratRow}
      <tr><td>Exit 离场</td><td>${esc(EXIT_NAMES[m.reason] || m.reason || '—')}</td></tr>
      ${xch3Row}
      <tr><td>Entry → exit 进 → 出</td><td>${esc(m.entry)} → ${esc(m.exit_price ?? m.last_price ?? '—')}</td></tr>
      <tr><td>Stop 止损 (1R)</td><td>${esc(m.stop0)} (${esc(m.risk)})</td></tr><tr><td>Bars held 持仓根数</td><td>${esc(m.bars_held ?? '—')}${m.exit_time ? ` <button type="button" class="quiet-btn" data-mr-act="jump-exit" title="定位到离场K线">📍看离场</button>` : ''} <button type="button" class="quiet-btn" data-mr-act="jump-entry" title="定位到入场K线">📍看入场</button></td></tr></table>
      <div class="mr-hint">Source 来源: ${esc(m.source)}${m.exit_time ? ' · exit 平仓 ' + esc(fmtT(m.exit_time)) : ''}</div></div>`;
  }

  function cohortBlock(c) {
    const fp = c.fingerprint, cs = c.cohort_stats;
    if (!fp && !cs) return '';
    const fmtSt = s => !s || !s.n ? '0 笔' : `<b>${s.n}</b> 笔 · 胜率 ${s.win_rate}% · <b class="${s.avg_r >= 0 ? 'up' : 'down'}">${fmtR(s.avg_r)}±${Number(s.se_r || 0).toFixed(3)}</b> · 合计 ${fmtR(s.sum_r)} (含盈利单 ${s.winners_n}笔/${fmtR(s.winners_sum_r)})`;
    const rComp = cs?.river_comparison || {};
    const rRows = [
      ['🌊 顺大河共振', rComp.all_aligned_with_river],
      ['🌀 大均线穿插过渡', rComp.inside_river_tangle],
      ['🚫 逆大河压制 (合计)', rComp.counter_river_headwind],
      ['↳ 逆大河×急涨撞板 (is_surge=True)', rComp.counter_river_surge],
      ['↳ 逆大河×初拐空间 (is_surge=False)', rComp.counter_river_early],
      ['⚠️ 大开口非鼓包倒挂 (E_B1c)', rComp.climax_non_pouch],
      ['⚠️ 微观MA20/35逆势坚决 (H-08)', rComp.micro_ma20_35_counter],
      ['⚠️ 末端快线退窗摇摆 (H-31 Char1)', rComp.terminal_char1_wobble],
      ['⚙️ 单图/下钻三档齿轮 (Run 56)', rComp.three_gear_entry],
    ].map(([lbl, s]) => s ? `<tr><td>${lbl}</td><td>${s.n}</td><td>${s.win_rate}%</td><td class="${s.avg_r >= 0 ? 'up' : 'down'}">${fmtR(s.avg_r)}±${Number(s.se_r || 0).toFixed(2)}</td><td>${fmtR(s.sum_r)} (${s.winners_n}赢/${fmtR(s.winners_sum_r)})</td></tr>` : '').join('');
    const surgeBadge = fp?.is_surge != null ? ` · is_surge=<b>${fp.is_surge ? 'True(急涨)' : 'False(初拐)'}</b>` : '';
    const pouchBadge = fp?.is_climax_non_pouch
      ? ` · <b class="down">⚠️ 大开口非鼓包倒挂 (前张口=${esc(fp.recent_peak_g5_10)}ATR, 当前g5_10=${esc(fp.g5_10)}ATR)</b>`
      : (fp?.g5_10 != null ? ` · g5_10=${esc(fp.g5_10)}ATR (前峰=${esc(fp.recent_peak_g5_10)}ATR)` : '');
    const mcBadge = fp?.is_micro_ma20_35_counter
      ? ` · <b class="down">⚠️ 微观MA20/35逆势坚决 (d20_35=${esc(fp.micro_d20_35)}ATR, s20_5=${esc(fp.micro_s20_5)}ATR, s35_5=${esc(fp.micro_s35_5)}ATR)</b>`
      : (fp?.micro_d20_35 != null ? ` · micro_d20_35=${esc(fp.micro_d20_35)}ATR` : '');
    const wobFpBadge = fp?.is_terminal_char1_wobble
      ? ` · <b class="down" style="color:#f59e0b">⚠️ 末端单K摇摆 (Char1: B10=${esc(fp.bf_m10_atr ?? '—')}ATR, B5=${esc(fp.bf_m5_atr ?? '—')}ATR, 留存=${esc(fp.g10_20_ret_ratio ?? '—')})</b>`
      : (fp?.bf_m10_atr != null
        ? ` · B10=${esc(fp.bf_m10_atr)}ATR${fp.is_slow_s_spine_intact ? ' · <span class="up">🔄慢线S脊梁完整</span>' : ''}`
        : '');
    return `<details class="mr-block" open><summary>Cohort & Fingerprint <span class="mr-zh">同类结构指纹历史统计（截至 ${esc(cs?.cutoff_dt || '触发前')}）</span></summary>
      <div class="mr-hint">结构指纹：<b>${esc(fp?.river_label || fp?.river_state || '—')}</b>${surgeBadge}${pouchBadge}${mcBadge}${wobFpBadge} · 分支 <b>${esc(fp?.active_branch || '—')}</b> · sweet_m20=${esc(fp?.sweet_m20 ?? '—')}${fp?.dist_to_m120 != null ? ` · 距MA120=${esc(fp.dist_to_m120)}ATR` : ''}</div>
      ${cs ? `<table class="lm-pos-table">
        <tr><td>同河道 + 同分支</td><td>${fmtSt(cs.same_river_and_branch)}</td></tr>
        ${cs.same_river_and_surge ? `<tr><td>同河道 + 同is_surge</td><td>${fmtSt(cs.same_river_and_surge)}</td></tr>` : ''}
        <tr><td>同大河状态桶</td><td>${fmtSt(cs.same_river)}</td></tr>
        <tr><td>同入场子分支</td><td>${fmtSt(cs.same_branch)}</td></tr>
        <tr><td>触发前全部已平</td><td>${fmtSt(cs.all_prior)}</td></tr>
      </table>
      ${rRows ? `<div class="mr-hint" style="margin-top:4px">大周期 MA120/168/300 三态及逆大河×is_surge历史对照（不含当前及后续信号）：</div>
      <table class="lm-pos-table"><thead><tr><th>河道状态</th><th>N</th><th>胜率</th><th>AvgR±SE</th><th>合计(含赢单机会成本)</th></tr></thead><tbody>${rRows}</tbody></table>` : ''}` : ''}
    </details>`;
  }

  function nearMissBlock(c) {
    const nm = c.near_misses || [], opp = c.gate_opportunity_cost || {};
    const oppKeys = Object.keys(opp);
    if (!nm.length && !oppKeys.length) return '';
    const postStop = nm.filter(r => r.kind === 'post_stop');
    const oneMiss = nm.filter(r => r.kind === 'near_miss').slice(-12);
    const showRows = postStop.concat(oneMiss);
    const gateZh = k => (c.gate_names || []).find(x => x[0] === k)?.[2] || k;
    const rowHtml = showRows.map(r => {
      const kindBadge = r.kind === 'post_stop'
        ? `<span class="down">🛑止损后+${r.bars_after_stop}根</span>`
        : (r.in_position ? '<span class="mr-hint" title="模型持仓未达+2R保本期间，Safe_Pyramiding不允许加仓，不计入机会成本">🔒在场中</span>' : '<span class="mr-hint">🤏差一层(独立首根)</span>');
      return `<tr>
        <td>${esc(r.dt?.slice(5) || fmtT(r.time))}</td>
        <td>${kindBadge}</td>
        <td><b>${esc((r.failed_gates || []).map(gateZh).join(' + '))}</b></td>
        <td class="${Number(r.R) >= 0 ? 'up' : 'down'}">${fmtR(r.R)} (MFE ${fmtR(r.mfe_r)})</td>
      </tr>`;
    }).join('');
    const oppHtml = oppKeys.map(k => {
      const s = opp[k];
      return `<tr><td><b>${esc(k)}</b> (${esc(gateZh(k))})</td><td>${s.n} 笔 (${fmtR(s.sum_r)})</td><td>${esc(s.run49_verdict || '见 Run 49 全品种结论')}</td></tr>`;
    }).join('');
    return `<details class="mr-block" ${postStop.length ? 'open' : ''}><summary>Near-Miss & Post-Stop Ledger <span class="mr-zh">差一层与止损后拦截台账 (${postStop.length} 止损后 / ${nm.filter(r => r.kind === 'near_miss').length} 独立差一层)</span></summary>
      <div class="mr-hint">连续差一层仅取首根；模型持仓未推保本期间标为「🔒在场中」不计入机会成本；单卡样本少不显示 ±SE。</div>
      ${rowHtml ? `<table class="lm-pos-table"><thead><tr><th>K线时间</th><th>类型</th><th>拦截门控</th><th>虚拟入场R (MFE)</th></tr></thead><tbody>${rowHtml}</tbody></table>` : ''}
      ${oppHtml ? `<div class="mr-hint" style="margin-top:4px">本窗口独立差一层明细 vs Run 49 全品种门控机会成本结论：</div>
      <table class="lm-pos-table"><thead><tr><th>门控层</th><th>本卡独立N(合计)</th><th>Run 49 全品种机会成本结论</th></tr></thead><tbody>${oppHtml}</tbody></table>` : ''}
    </details>`;
  }

  function hypothesisBlock(c) {
    const hyps = c.hypotheses || state.list?.hypotheses || [];
    if (!hyps.length) return '';
    const j = c.judgment;
    const curId = j?.hypothesis_id || '';
    const matched = c.matched_hypotheses || hyps.filter(h => h.id === curId);
    const opts = `<option value="">— 关联假说生命周期（自动识别或手动选择）—</option>` + hyps.map(h =>
      `<option value="${esc(h.id)}" ${curId === h.id ? 'selected' : ''}>${esc(h.id)} · ${esc(h.status_cn)} · ${esc(h.title)}</option>`
    ).join('');
    const borderColor = s => s === 'falsified' ? '#e05252' : (s === 'candidate' ? '#f59e0b' : (s === 'merged' ? '#10b981' : '#3b82f6'));
    // Collapsed by default (ZPJ 2026-11-16: the long explanation pushed the buttons below out of view); one line =
    // id + short status + title; a callout opened on this card stays open while the panel re-renders.
    const shortStatus = s => String(s || '').split(/\s*[·（(]/)[0].trim();
    const callouts = matched.map(h => {
      const key = (c.card_id || '') + '|' + h.id;
      return `<details class="mr-hyp" data-mr-hyp="${esc(key)}" style="border-left-color:${borderColor(h.status)}" ${state.hypOpen?.[key] ? 'open' : ''}>
      <summary><b>${esc(h.id)}</b> ${esc(shortStatus(h.status_cn))}<span class="mr-hyp-title"> · ${esc(h.title)}</span></summary>
      <div class="mr-hyp-body"><b>${esc(h.id)} ${esc(h.status_cn)}</b> · ${esc(h.title)}${h.last_reviewed_at ? ` · 复核 ${esc(h.last_reviewed_at)}` : ''}<br>${esc(h.conclusion)}</div></details>`;
    }).join('');
    return `<div style="margin-top:6px"><select id="mrHypothesis" style="width:100%">${opts}</select>${callouts}</div>`;
  }

  function renderSide() {
    const el = $('modelReviewSide');
    if (!el) return;
    const c = state.card;
    if (!c) { el.innerHTML = '<div class="mr-wait">Pick an event on the left. <span class="mr-zh">在左边队列里选一个事件。</span></div>'; return; }
    const j = c.judgment, ev = c.event;
    const activeLabel = j?.label || 'question';
    const baseList = REASONS[activeLabel] || QUESTION_CHIPS;
    const baseKeys = new Set(baseList.map(x => x[0]));
    const mergedCustom = Array.from(new Set([...(state.custom[activeLabel] || []), ...(state.custom.question || []), ...(state.list?.saved_reasons || []), ...(j?.reasons || [])])).filter(t => t && !baseKeys.has(t));
    const customList = mergedCustom.map(t => [t, '', null]);
    const list = baseList.concat(customList);
    const timingSpan = j?.timing === 'pre_exit'
      ? ' · <span class="up">⚡ 出结果前打标 (pre_exit)</span>'
      : (j?.timing === 'post_exit' ? ' · <span class="mr-hint">📋 出结果后打标 (post_exit)</span>' : '');
    const titleHtml = activeLabel === 'bad'
      ? 'Why bad? <span class="mr-zh">疑问 / 差在哪（可选）</span>'
      : `Question / Hypothesis <span class="mr-zh">📌 复盘疑问类型${timingSpan}</span>`;
    const reasons = `<div class="mr-block"><div class="mr-title">${titleHtml}</div>
        <div class="mr-chips">${list.map(([en, zh, g]) => `<button type="button" class="mr-chip ${(j?.reasons || []).includes(en) ? 'active' : ''}" data-mr-reason="${esc(en)}">${esc(en)} ${zh ? `<span class="mr-zh">${esc(zh)}</span>` : ''}${g ? `<span class="mr-gate">→ ${esc((c.gate_names || []).find(x => x[0] === g)?.[2] || g)}</span>` : ''}</button>`).join('')}</div>
        <div class="mr-add"><input id="mrNewReason" type="text" placeholder="Add your own · 自定义疑问标签"><button type="button" class="quiet-btn" data-mr-act="add-reason">Add 添加</button></div>
        ${hypothesisBlock(c)}</div>`;
    // Next sits on the title line, right-aligned (ZPJ 2026-11-16: no scrolling to the bottom for it).
    el.innerHTML = `<div class="mr-side-top"><div class="mr-title-row"><div class="mr-card-title">${esc(ev.name || ev.symbol)}</div>
        <button type="button" class="mr-next-btn mr-next-top" data-mr-act="next" ${state.saving ? 'disabled' : ''} title="下一张（快捷键 Space）">Next → <kbd>Space</kbd> <span class="mr-zh">下一张</span></button></div>
        <div class="mr-qmeta">${esc(ev.symbol)} · ${dirTag(ev.direction, 'Long 做多', 'Short 做空')} · ${ev.source === 'live' || !ev.source ? 'Live signal <span class="mr-zh">实时信号</span>' : esc(ev.source)}</div>
        <div class="mr-qmeta">${(ev.pairs || []).map(p => `${esc(p.macro_tf)}→${esc(ev.micro_tf)}${p.pair_role ? ' ' + esc(p.pair_role) : ''}`).join(' · ')}</div>
        <div class="mr-hint">${esc(c.version?.label || '')}</div>
        <div class="mr-labels">
          <button type="button" class="mr-label question ${j?.label === 'question' ? 'sel' : ''}" data-mr-label="question" ${state.saving ? 'disabled' : ''}>Bookmark <kbd>Q</kbd><span class="mr-zh">📌 标记有疑问</span></button>
          ${j?.label === 'question' ? `<button type="button" class="mr-label clear" data-mr-label="note" ${state.saving ? 'disabled' : ''} title="只去掉 📌，评价、备注和画笔都保留">Unbookmark <span class="mr-zh">取消 📌</span></button>` : ''}
        </div></div>
      <div class="mr-side-mid">${ratingBlock(c)}${reasons}
        <textarea id="mrNote" rows="2" placeholder="直接写下你对这笔信号的疑问或假设（例如：120m中MA120/168/300向下压制是否不做？止损后为何没再次买入？）">${esc(j?.note || '')}</textarea>
        <div class="mr-note-actions"><button type="button" class="mr-file-btn" style="padding:5px 10px;font-size:9pt" data-mr-act="save-note" ${state.saving ? 'disabled' : ''} title="存这张卡的评价、备注和画笔（快捷键 S）；不会自动标 📌">💾 保存 <kbd>S</kbd></button></div>
        ${marksBlock()}
        ${nicetrendBlock(c)}
        ${resultBlock(c)}
        ${yourResults(c)}
        ${cohortBlock(c)}
        ${nearMissBlock(c)}
        ${gateTable(c)}</div>`;
    if (c.revealed && !state.strategies) void strategyIds().then(() => renderSide()).catch(() => {});
  }

  // ---- mode on / off -------------------------------------------------------
  // The workbench selects its remembered strategy while starting; wait for that, or it would replace ours.
  async function waitReady() {
    for (let i = 0; i < 120 && root.ResearchUI?.isReady && !root.ResearchUI.isReady(); i++) await new Promise(r => setTimeout(r, 250));
  }

  // ---- gate strips under the main chart (P5): one row per layer, covering both pre-trigger and post-trigger bars ----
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
    const maxLen = Math.max(0, ...names.map(n => (g[n[0]] || []).length));
    const times = bars.filter(r => r.time >= start).slice(0, maxLen || undefined).map(r => r.time);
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
        if (key === 'all') {
          if (g.min3_5ma || g.m35_carrier) {
            const envOk = g.env?.[k] === 1 && (g.f0?.[k] === 1 || g.m35_carrier?.[k] === 1) && g.f1?.[k] === 1 && g.f2?.[k] === 1 && g.s1?.[k] === 1;
            const trigOk = (g.s3?.[k] === 1 && g.conv?.[k] === 1 && g.sync?.[k] === 1 && g.kbar?.[k] === 1) || g.min3_5ma?.[k] === 1;
            v = g.env?.[k] == null ? null : (envOk && trigOk ? 1 : 0);
          } else {
            const vs = names.map(n => g[n[0]]?.[k]);
            v = vs.some(z => z == null) ? null : vs.every(z => z === 1) ? 1 : 0;
          }
        }
        else v = g[key]?.[k];
        const y = r * (ROW + GAP) + (key === 'all' ? 3 : 0);
        cells += `<rect x="${(x - spacing / 2 + 0.4).toFixed(1)}" y="${y}" width="${Math.max(0.8, spacing - 0.8).toFixed(1)}" height="${ROW}" class="${v == null ? 'na' : v ? 'pass' : 'fail'}"/>`;
      });
    });
    const labels = rows.map((key, r) => {
      const n = key === 'all' ? ['all', 'All layers', '全部通过', 'all active layers pass'] : names.find(x => x[0] === key);
      return `<text x="${plotW + 4}" y="${r * (ROW + GAP) + (key === 'all' ? 3 : 0) + 8}" class="${key === 'all' ? 'all' : ''}"><title>${esc(n[1])} · ${esc(n[3] || '')}</title>${esc(n[2])}</text>`;
    }).join('');
    const outline = trigX == null ? '' : `<rect x="${(trigX - spacing / 2).toFixed(1)}" y="-1" width="${spacing.toFixed(1)}" height="${H}" class="trig"/>`;
    box.innerHTML = `<div class="mr-gates-head">Gate strips 条件色条 · 覆盖触发前与触发后全部K线（蓝 = 通过，灰 = 不通过；直接看止损后哪层拦截了二次入场）${c.micro.gates_verified === false ? ' · <b>this signal entered through a newer layer 这条信号来自新版本加的层</b>' : ''}</div>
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
    const back = state.returnTo; state.returnTo = null;
    if (back && (state.list?.cards || []).some(c => c.id === back)) return openCard(back);
    const first = visible().find(c => c.status === 'todo');
    if (first) await openCard(first.id); else { renderSide(); renderBanner(); }
    return true;
  }

  async function openInWorkbench() {
    const c = state.card, ui = root.ResearchUI || {};
    if (!c) return false;
    const cid = c.event?.contract_id, tf = c.event?.micro_tf, t = c.micro?.trigger_time, back = c.card_id;
    if (!(await exit())) return false;
    state.returnTo = back;
    if (cid && ui.selectContract) await ui.selectContract(cid);
    if (tf && ui.selectTimeframe) await ui.selectTimeframe(tf);
    if (t != null) ui.jumpChartToTime?.(t);
    toast('已在研究台打开 ' + shortName(c.event?.name) + ' ' + (tf || '') + ' · 再点 🧭 模型复盘回到这张卡');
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
    if (k === 'q') { stop(); void postJudgment('question'); return; }
    if (k === 'r') { stop(); armRemark(); return; }
    if (PEN_KEYS[k]) {
      stop();
      root.ResearchUI?.startModelReviewPen?.(PEN_KEYS[k]);
      return;
    }
    if (k === 't' || e.code === 'KeyT') { stop(); if (e.shiftKey) { state.macroOpen = !state.macroOpen; renderMacro(); } else void swap(); return; }
    if (e.key === ' ' || e.code === 'Space') { stop(); nextCard(); return; }
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { stop(); moveCard(1); return; }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { stop(); moveCard(-1); return; }
    if (e.key === '?') { stop(); state.helpOpen = !state.helpOpen; renderBanner(); }
  }
  const HELP = `<div class="mr-help"><b>快捷键 Keys</b> · Q 📌标记有疑问 · 1 趋势线笔 · 2 S 线笔 · 3 回调结束点 · 4 入场K线框 ·
    5 离场K线框 · 6 入场后演变笔 · S 💾 保存这张卡 · ⌘Z 撤销（Esc 清空后也能找回）· Esc 清空草稿 · Tab 显示已标注 ·
    Space 下一张 · ← → 上一张 / 下一张 · T 对调主副图 · ⇧T 收起副图 · ? 本说明。直接点击疑问分类标签或写下问题即可保存，供与 AI 深度复盘。</div>`;

  function bindEvents() {
    $('modelReviewToggleBtn')?.addEventListener('click', () => { void (state.on ? exit() : enter()); });
    $('modelReviewOpenWbBtn')?.addEventListener('click', () => { void openInWorkbench(); });
    $('modelReviewQueue')?.addEventListener('click', e => {
      const f = e.target.closest('[data-mr-filter]');
      if (f) { state.filters[f.dataset.mrFilter] = f.dataset.mrValue; renderBadge(); renderQueue(); return; }
      const card = e.target.closest('[data-mr-card]');
      if (card) { void openCard(card.dataset.mrCard, { light: true }); return; }
      if (e.target.closest('[data-mr-act="refresh"]')) void refreshList({ force: true });
      else if (e.target.closest('[data-mr-act="ledger-page"]')) void openLedgerPage();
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
      const s = e.target.closest('[data-mr-select]');
      if (s) { state.filters[s.dataset.mrSelect] = s.value; renderQueue(); return; }
      if (e.target.hasAttribute?.('data-mr-showpos')) { state.showPos = e.target.checked; renderQueue(); }
    });
    $('modelReviewSide')?.addEventListener('click', e => {
      const l = e.target.closest('[data-mr-label]');
      if (l) { void postJudgment(l.dataset.mrLabel); return; }
      const rt = e.target.closest('[data-mr-rate]');
      if (rt && state.card) {
        const key = rt.dataset.mrRate, v = rt.dataset.mrValue;
        void postJudgment(keepLabel(), { [key]: state.card.judgment?.[key] === v ? null : v });
        return;
      }
      const r = e.target.closest('[data-mr-reason]');
      if (r && state.card) {
        const cur = state.card.judgment?.reasons || [], v = r.dataset.mrReason;
        void postJudgment(cur.includes(v) ? keepLabel() : 'question', { reasons: cur.includes(v) ? cur.filter(x => x !== v) : [...cur, v] });
        return;
      }
      const pen = e.target.closest('[data-mr-pen]')?.dataset.mrPen;
      if (pen) { if (pen === 'remark') armRemark(); else root.ResearchUI?.startModelReviewPen?.(pen); renderSide(); return; }
      const act = e.target.closest('[data-mr-act]')?.dataset.mrAct;
      if (act === 'next') nextCard();
      else if (act === 'file') void fileSelected();
      else if (act === 'nicetrend') void toNiceTrend();
      else if (act === 'nice-wide' && state.card) { (state.niceWide ||= {})[state.card.card_id] = !state.niceWide[state.card.card_id]; renderSide(); }
      else if (act === 'clear-remark') clearRemark();
      else if (act === 'jump-exit' && state.card?.model?.exit_time != null) root.ResearchUI?.jumpChartToTime?.(state.card.model.exit_time);
      else if (act === 'jump-entry' && state.card?.micro?.trigger_time != null) root.ResearchUI?.jumpChartToTime?.(state.card.micro.trigger_time);
      else if (act === 'save-note' && state.card) void saveCard();
      else if (act === 'add-reason' && state.card) {
        const v = String($('mrNewReason')?.value || '').trim();
        const label = state.card.judgment?.label || 'question';
        if (!v) return;
        if (!state.custom[label]) state.custom[label] = [];
        if (!state.custom[label].includes(v)) { state.custom[label].push(v); saveCustom(); }
        const cur = state.card.judgment?.reasons || [];
        void postJudgment(label, { reasons: cur.includes(v) ? cur : [...cur, v] });
      }
    });
    // remember which hypothesis callouts are open ('toggle' does not bubble: capture it)
    $('modelReviewSide')?.addEventListener('toggle', e => {
      const key = e.target?.dataset?.mrHyp;
      if (key) (state.hypOpen ||= {})[key] = Boolean(e.target.open);
    }, true);
    $('modelReviewSide')?.addEventListener('change', e => {
      if (e.target.id === 'mrNote' && state.card) {
        void postJudgment(keepLabel(), { note: e.target.value });
        return;
      }
      if (e.target.id === 'mrHypothesis' && state.card) {
        void postJudgment(keepLabel(), { hypothesis_id: e.target.value || null });
        return;
      }
      if (!state.card) return;
      if (e.target.dataset?.mrNice) { const t = niceTicks(state.card); if (e.target.checked) t.add(e.target.dataset.mrNice); else t.delete(e.target.dataset.mrNice); renderSide(); return; }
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
    enter, exit, openCard, refreshList, visible, state, signalsFor, findNearbySignal,
    // S inside the mode (the workbench's save shortcut hands over here): 💾 save this card (ratings, notes, pens).
    fileFromWorkbench() { void saveCard(); return false; },
    saveCard, toNiceTrend, sameMoveCards, niceTicks,
    fileSelected, armRemark, mineInfo, filingRows, samplePayload, tfDrafts, position, openLedgerPage, closeLedgerPage, markQueueRows, prefetchOne, switchTimes: () => state.switchTimes || [],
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
    // The card list (~16 MB) and the ledger are only needed for the badge and the chart's signal marks: fetch them
    // once the workbench has drawn its first chart, so they don't compete with it (2026-11-15).
    bindEvents(); void waitReady().then(() => refreshList({ silent: true })); startFromHash();
    root.addEventListener?.('hashchange', () => startFromHash());
  }
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  }
})(typeof window === 'undefined' ? globalThis : window);
